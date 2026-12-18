"""My projected lineup total against my opponent's for the last two weeks — the data behind the
Matchup page (GOD-54's matchup-page part, under the in-season roadmap #136).

Pure warehouse-to-warehouse Python/SQL — no fetch step, no network. Writes `matchup_projection`:
one row per (league, season, week) for weeks 16 and 17, which the export carries to the SPA as one
file each.

"Matchup" is the head-to-head pairing, as `CONTEXT.md` defines it; this table is built from
`sleeper_matchups`/`espn_matchups`, never from `defense_vs_position`.

## One lineup rule for both sides

My side is read straight from `optimal_lineup`, the table the lineup page shows, so the two pages
can never disagree. The opponent is seated by exactly the code that built it: `split_by_projection`
pulls out rostered players with no weekly number, `fill_lineup` seats the rest,
`backfill_unprojected` puts an unprojected player into a dedicated slot with no other candidate, and
the points come from `apply_specialist_projections`, so kickers and punters are priced by the
in-house model in every week it covers. Totals stay unrounded here; the page rounds for display, so
a total always equals the sum of its slots.

A side with no projected starter has no total (null), never 0.00, which would read as a real score.

A starter with no projection (a backfilled slot) adds nothing to the total and is flagged: by name
on my side, as a count only on the opponent's. A slot nobody eligible could fill is counted too, so
a total that is short a player is never presented as complete.

## Totals only

The opponent's lineup is never exported (roadmap #136 keeps rival rosters out of sight), and no
win probability or verdict is computed (#114's house style): the page puts two totals side by side
and leaves the reading to the drafter.

## Which state a week is in

Neither platform lists a playoff pairing until the previous round is decided — Sleeper's rows for a
week carry no `matchup_id` and ESPN's schedule simply stops — so "I don't know my opponent yet" is
the ordinary state for week 16 now and week 17 until week 16 settles. States, in precedence order:

- `eliminated`: outside the playoff field (seed worse than the field size), or lost a decided
  playoff round before this week — by ESPN's declared winner, or for Sleeper by the higher score in
  a week its `last_scored_leg` has passed. Sleeper has no seed field, so seeds are ranked here from wins,
  then points scored — the order the regular season sets the bracket by. ESPN's own `playoffSeed`
  is used as is.
- `matchup`: paired.
- `bye`: the platform lists pairings for the week and lists me with no opponent.
- `pending`: no pairing for me yet. Totals for my own lineup are still shown.

Rosters are the single current snapshot `league_rosters` carries; a week-16 pairing is projected
from today's rosters, the same assumption every other forward-looking table makes.
"""

from pathlib import Path

import duckdb
import pandas as pd

from src import console
from src.gold.draft_board import _scoring_basis
from src.gold.lineup_fill import fill_lineup
from src.gold.optimal_lineup import (
    _DEDICATED_POSITIONS,
    apply_specialist_projections,
    backfill_unprojected,
    split_by_projection,
)
from src.query import q

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

MATCHUP_WEEKS = (16, 17)

Pairings = dict[int, list[tuple[int, int | None]]]

_COLUMNS = [
    "league_key", "season", "week", "state", "opponent_name", "my_total", "opponent_total",
    "my_unprojected", "my_open_slots", "opponent_unprojected_count", "opponent_open_slots",
]


def team_projection(
    team: pd.DataFrame, points: pd.DataFrame, slots: dict[str, int], flex: int, superflex: int,
) -> dict:
    """One roster's optimal lineup total for one week.

    `team` is `player_id`, `player_name`, `position` (`league_rosters`' columns); `points` is
    `player_id`/`points` for the week. Returns the summed points of every slot a projected player
    fills (`None` when none does), the names seated without a projection, and how many slots are still open.
    """
    candidates, missing = split_by_projection(team, points)
    assignment, total = fill_lineup(candidates, slots, flex, superflex)
    assignment = backfill_unprojected(assignment, slots, missing)

    seated = {player_id for player_id in assignment.values() if player_id}
    projected = {player_id for player_id, _, _ in candidates} & seated
    unprojected = sorted(
        row.player_name for row in missing.itertuples()
        if pd.notna(row.player_id) and row.player_id in seated
    )
    return {
        "total": total if projected else None,
        "unprojected": unprojected,
        "open_slots": sum(1 for player_id in assignment.values() if player_id is None),
    }


def lineup_summary(optimal: pd.DataFrame) -> dict:
    """My side of one (league, week) from `optimal_lineup`'s rows (`slot`, `player_id`,
    `player_name`, `projected_points`): the same total, unprojected names and open slots
    `team_projection` returns for the opponent."""
    points = optimal["projected_points"].dropna()
    return {
        "total": float(points.sum()) if len(points) else None,
        "unprojected": sorted(
            optimal[optimal["player_id"].notna() & optimal["projected_points"].isna()]["player_name"]
        ),
        "open_slots": int(optimal["player_id"].isna().sum()),
    }


def sleeper_pairings(rows: pd.DataFrame) -> Pairings:
    """`week -> [(roster, opponent)]` from `sleeper_matchups` rows (`week`, `roster_id`,
    `matchup_id`). A roster with a blank id is a bye only in a week where somebody has an id; in a
    week where nobody does the platform has not set the pairings, and the week is an empty list."""
    pairings: Pairings = {}
    for week, group in rows.groupby("week"):
        paired = group[group["matchup_id"].notna()]
        if paired.empty:
            pairings[int(week)] = []
            continue
        entries: list[tuple[int, int | None]] = []
        for _, pair in paired.groupby("matchup_id"):
            ids = sorted(int(roster) for roster in pair["roster_id"])
            entries.append((ids[0], ids[1] if len(ids) > 1 else None))
        entries += [(int(roster), None) for roster in group[group["matchup_id"].isna()]["roster_id"]]
        pairings[int(week)] = sorted(entries, key=lambda pair: pair[0])
    return pairings


def espn_pairings(rows: pd.DataFrame) -> Pairings:
    """`week -> [(away, home)]` from `espn_matchups` rows (`matchupPeriodId`, `away_team`,
    `home_team`). A row with no away team is a bye for its home team."""
    pairings: Pairings = {}
    for row in rows.itertuples():
        away = None if pd.isna(row.away_team) else int(row.away_team)
        entry = (away, int(row.home_team)) if away is not None else (int(row.home_team), None)
        pairings.setdefault(int(row.matchupPeriodId), []).append(entry)
    return pairings


def sleeper_seeds(rosters: pd.DataFrame) -> dict[int, int]:
    """`roster_id -> seed` from `wins` then `fpts` (points scored, decimals folded in)."""
    ranked = rosters.sort_values(["wins", "fpts"], ascending=False, kind="stable")
    return {int(roster): seed for seed, roster in enumerate(ranked["roster_id"], start=1)}


def sleeper_losers(
    pairings: Pairings, scores: dict[int, dict[int, float]], decided: set[int],
) -> dict[int, set[int]]:
    """`week -> teams that lost` for each decided week, the lower score of a pair; a tie names
    nobody, since Sleeper declares no winner to break it."""
    losers: dict[int, set[int]] = {}
    for week in decided:
        for first, second in pairings.get(week, []):
            if second is None:
                continue
            week_scores = scores.get(week, {})
            a, b = week_scores.get(first, 0.0), week_scores.get(second, 0.0)
            if a != b:
                losers.setdefault(week, set()).add(first if a < b else second)
    return losers


def espn_losers(rows: pd.DataFrame) -> dict[int, set[int]]:
    """`week -> teams that lost` from ESPN's own declared `winner` (`HOME` or `AWAY`), so a
    tiebreak loss on equal points still counts. `UNDECIDED` rows name nobody."""
    losers: dict[int, set[int]] = {}
    for row in rows.itertuples():
        if row.winner not in ("HOME", "AWAY") or pd.isna(row.away_team):
            continue
        loser = row.away_team if row.winner == "HOME" else row.home_team
        losers.setdefault(int(row.matchupPeriodId), set()).add(int(loser))
    return losers


def lost_playoff_week(
    team: int, losers: dict[int, set[int]], playoff_start: int, before: int,
) -> int | None:
    """The first playoff week before `before` in which `team` lost a decided round, else `None`.
    A round still being played, or before the playoffs, decides nothing."""
    for week in range(playoff_start, before):
        if team in losers.get(week, set()):
            return week
    return None


def _opponent(team: int, week_pairings: list[tuple[int, int | None]]) -> int | None:
    for first, second in week_pairings:
        if second is not None and team in (first, second):
            return second if team == first else first
    return None


def week_state(
    team: int, week: int, pairings: Pairings, seed: int | None, playoff_teams: int,
    lost_week: int | None,
) -> str:
    """`eliminated`, `matchup`, `bye` or `pending` — see the module docstring for the order."""
    if (seed is not None and seed > playoff_teams) or (lost_week is not None and lost_week < week):
        return "eliminated"
    week_pairings = pairings.get(week, [])
    if _opponent(team, week_pairings) is not None:
        return "matchup"
    if any(first == team and second is None for first, second in week_pairings):
        return "bye"
    return "pending"


def matchup_row(
    league_key: str, season: int, week: int, state: str, opponent_name: str | None,
    mine: dict | None, theirs: dict | None,
) -> dict:
    """One export row. Eliminated carries no totals; the opponent's side is a total, a count of
    unprojected starters and a count of open slots — never who they are."""
    if state == "eliminated":
        mine = theirs = None
    return {
        "league_key": league_key, "season": season, "week": week, "state": state,
        "opponent_name": opponent_name,
        "my_total": mine["total"] if mine else None,
        "opponent_total": theirs["total"] if theirs else None,
        "my_unprojected": list(mine["unprojected"]) if mine else [],
        "my_open_slots": mine["open_slots"] if mine else None,
        "opponent_unprojected_count": len(theirs["unprojected"]) if theirs else None,
        "opponent_open_slots": theirs["open_slots"] if theirs else None,
    }


def _league_inputs(league_key: str) -> tuple[Pairings, dict[int, set[int]], dict, int, int]:
    """`(pairings, losers by week, seeds, playoff field size, first playoff week)` for one
    league, read from its raw matchup, roster and settings tables."""
    if league_key == "sleeper":
        rows = q("SELECT week, roster_id, matchup_id, points FROM sleeper_matchups")
        league = q("SELECT * FROM sleeper_league").iloc[0]
        rosters = q(
            'SELECT roster_id, "settings.wins" AS wins, '
            '"settings.fpts" + "settings.fpts_decimal" / 100.0 AS fpts FROM sleeper_rosters'
        )
        scores: dict = {}
        for row in rows.itertuples():
            scores.setdefault(int(row.week), {})[int(row.roster_id)] = float(row.points)
        decided = set(range(1, int(league["settings.last_scored_leg"]) + 1))
        pairings = sleeper_pairings(rows)
        return (
            pairings, sleeper_losers(pairings, scores, decided), sleeper_seeds(rosters),
            int(league["settings.playoff_teams"]), int(league["settings.playoff_week_start"]),
        )
    rows = q(
        'SELECT matchupPeriodId, "away.teamId" AS away_team, "home.teamId" AS home_team, '
        "winner FROM espn_matchups"
    )
    league = q("SELECT * FROM espn_league").iloc[0]
    teams = q("SELECT id, playoffSeed FROM espn_teams")
    seeds = {int(r.id): int(r.playoffSeed) for r in teams.itertuples() if r.playoffSeed > 0}
    return (
        espn_pairings(rows), espn_losers(rows), seeds,
        int(league["settings.scheduleSettings.playoffTeamCount"]),
        int(league["settings.scheduleSettings.matchupPeriodCount"]) + 1,
    )


def league_rows(
    league_key: str, season: int, slots: dict[str, int], flex: int, superflex: int,
    rosters: pd.DataFrame, priced: pd.DataFrame, optimal: pd.DataFrame, pairings: Pairings,
    losers: dict[int, set[int]], mine_id: int, seed: int | None, playoff_teams: int,
    playoff_start: int,
) -> list[dict]:
    """One league's `matchup_projection` rows, one per week in `MATCHUP_WEEKS`.

    `rosters` is that league's `league_rosters` (every team); `priced` is
    `apply_specialist_projections`' output for its season and scoring; `optimal` is that league's
    `optimal_lineup` rows, where my side is read from.
    """
    names = {
        team_id: str(name).strip() for team_id, name in zip(rosters["team_id"], rosters["team_name"])
    }
    rows = []
    for week in MATCHUP_WEEKS:
        lost = lost_playoff_week(mine_id, losers, playoff_start, week)
        state = week_state(mine_id, week, pairings, seed, playoff_teams, lost)
        opponent_id = _opponent(mine_id, pairings.get(week, [])) if state == "matchup" else None
        theirs = None
        if opponent_id is not None:
            week_points = priced[priced["week"] == week][["player_id", "points"]]
            theirs = team_projection(
                rosters[rosters["team_id"] == opponent_id], week_points, slots, flex, superflex,
            )
        mine = lineup_summary(optimal[optimal["week"] == week])
        rows.append(matchup_row(
            league_key, season, week, state,
            names.get(opponent_id) if opponent_id is not None else None, mine, theirs,
        ))
    return rows


# Explicit types, so a table with no rows (offseason) or an all-null column still has the shape
# the export reads.
_DDL = """
CREATE OR REPLACE TABLE matchup_projection (
    league_key VARCHAR, season INTEGER, week INTEGER, state VARCHAR, opponent_name VARCHAR,
    my_total DOUBLE, opponent_total DOUBLE, my_unprojected VARCHAR[], my_open_slots INTEGER,
    opponent_unprojected_count INTEGER, opponent_open_slots INTEGER
)
"""


def matchup_frame() -> pd.DataFrame:
    """Every league's `matchup_projection` rows, read through `q` — the whole of the build except
    the write, so a test can drive it end to end over stand-in tables."""
    league_settings = q("SELECT * FROM league_settings")
    rosters = q(
        "SELECT league_key, team_id, team_name, is_mine, player_id, player_name, position "
        "FROM league_rosters"
    )
    projections = q(
        "SELECT player_id, season, week, scoring, position, sleeper_points FROM weekly_projections"
    )
    specialists = q(
        "SELECT league_key, player_id, season, week, position, projected_points "
        "FROM kicker_punter_weekly"
    )
    optimal = q(
        "SELECT league_key, season, week, slot, player_id, player_name, projected_points "
        "FROM optimal_lineup"
    )

    rows = []
    for _, league in league_settings.iterrows():
        league_key, season = league["league_key"], int(league["season"])
        league_rosters = rosters[rosters["league_key"] == league_key]
        mine = league_rosters[league_rosters["is_mine"]]
        if mine.empty:
            # `league_rosters` is deliberately empty outside the regular season; skipping here
            # keeps the offseason refresh running, as `trade_suggestions` does.
            console.note(f"matchup_projection: no roster of mine in {league_key}; no rows")
            continue
        mine_id = int(mine["team_id"].iloc[0])
        pairings, losers, seeds, playoff_teams, playoff_start = _league_inputs(league_key)
        priced = apply_specialist_projections(
            projections[
                (projections["season"] == season) & (projections["scoring"] == _scoring_basis(league))
            ],
            specialists[(specialists["season"] == season) & (specialists["league_key"] == league_key)],
        )
        rows += league_rows(
            league_key, season,
            {pos: int(league[f"{pos.lower()}_slots"]) for pos in _DEDICATED_POSITIONS},
            int(league["flex_slots"]), int(league["superflex_slots"]),
            league_rosters, priced,
            optimal[(optimal["league_key"] == league_key) & (optimal["season"] == season)],
            pairings, losers, mine_id, seeds.get(mine_id), playoff_teams, playoff_start,
        )

    # object dtype: this DuckDB cannot read pandas 3's `str` dtype in a replacement scan.
    return pd.DataFrame(rows, columns=_COLUMNS).astype(object)


def build_matchup() -> None:
    frame = matchup_frame()
    con = duckdb.connect(str(WAREHOUSE_PATH))
    con.execute(_DDL)
    con.execute("INSERT INTO matchup_projection SELECT * FROM frame")
    con.close()

    for row in frame.to_dict(orient="records"):
        detail = (
            f", me {row['my_total']} vs {row['opponent_name']} {row['opponent_total']}"
            if row["state"] == "matchup" else ""
        )
        console.note(f"{row['league_key']} week {row['week']}: {row['state']}{detail}")
    console.table("matchup_projection", len(frame))


if __name__ == "__main__":
    build_matchup()
