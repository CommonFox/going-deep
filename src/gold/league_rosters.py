"""Every team's roster in both leagues, and how strong each team is at each skill position —
the opponent-rosters child of the trade-tool epic (#113).

Pure warehouse-to-warehouse Python/SQL — no fetch step, no network. `my_roster` resolves one team
per league; a trade needs the other teams too, so this resolves the same two identity paths for
all of them and marks which team is mine. `my_roster.py` is left exactly as it was: the one fact
the two share — my team's rows here are `my_roster`'s rows — is pinned by a test, not by sharing
code that the waiver tables already depend on.

## Two platforms, two identity paths

Sleeper: `sleeper_rosters.owner_id` names a `sleeper_users.user_id`, whose `metadata.team_name`
(falling back to `display_name`, then to the roster id for an unowned roster) is the team's name.
`co_owners` is not matched, as in `my_roster`. A player listed in `reserve` is `reserve`; every
other player on `players` is `active`.

ESPN: a player is rostered when `espn_player_ownership.status` is `ONTEAM` (`onTeamId` alone is
`0` for both free agents and waivers). `espn_teams.owners` carries the SWIDs that own a team and
is scanned, not indexed, because teams can be co-owned. Ownership has no lineup slot, so active
versus reserve comes from `espn_rosters.roster.entries` (`lineupSlotId` 21 is IR).

A league with no rostered player anywhere refuses, for the reason `my_roster` documents: it is a
wrong league or a build taken before the draft, never an empty league. One empty team in an
otherwise full league is just an empty team.

## Identity and position

`platform_player_id` is each platform's own id, resolved to the warehouse `player_id` through the
`draft_board` crosswalk `drop_candidates` and `waiver_rankings` use. A player the crosswalk misses
keeps his row with a null `player_id`. Sleeper's raw `DEF` is `DST` here, as `waiver_pairs`
normalizes it for `fill_lineup`.

## Positional strength is shown, never weighted

`team_positional_strength` runs `lineup_fill.fill_lineup` on a team's active skill players for each
remaining week, from the as-of week through 17, on `weekly_projections` in the league's own scoring
basis, and adds each starter's points under his own position (a flex or superflex starter counts
at his position). A player with no projection that week — a bye — is not in that week's pool, and
a reserve player never starts. Teams are ranked within their league at each position, 1 = most
points, ties sharing the better rank. Nothing here feeds a score.

## As-of week

Every table here carries `season` and `week`, the week the roster snapshot and the remaining weeks
are read as of. It is `sleeper_nfl_state`'s current week unless overridden — by the
`GOING_DEEP_AS_OF_WEEK` environment variable or `--as-of-week` — so the tables can be checked in
the offseason against 2026 data at, say, week 10. Rosters are a single current snapshot; the
override moves only which weeks count as remaining.
"""

import argparse
import ast
import os
from pathlib import Path

import duckdb
import pandas as pd

from src import console
from src.draft.live import USERNAME
from src.gold.draft_board import _scoring_basis
from src.gold.lineup_fill import fill_lineup
from src.query import q
from src.silver.espn import POSITION_IDS, SWID

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

AS_OF_ENV = "GOING_DEEP_AS_OF_WEEK"
LAST_WEEK = 17

_SKILL_POSITIONS = ("QB", "RB", "WR", "TE")
_ESPN_IR_SLOT = 21

_ROSTER_COLUMNS = [
    "league_key", "team_id", "team_name", "is_mine",
    "platform_player_id", "player_name", "position", "status",
]
_STRENGTH_COLUMNS = ["team_id", "team_name", "is_mine", "position", "points", "rank"]


def as_of_week(state_week: int, override: str | int | None) -> int | None:
    """The week to read as of: `override` if given, else the warehouse's current week.

    An override must be a regular-season week (1-17) or it refuses. Without one, a current week
    outside the season (18 in January, or the offseason) returns `None`: there is nothing left to
    sum, and refusing would stop `build_warehouse.sh` and the export behind it every offseason.
    """
    if override is None or str(override).strip() == "":
        if not 1 <= state_week <= LAST_WEEK:
            return None
        week, source = state_week, "current NFL week"
    else:
        try:
            week = int(str(override).strip())
        except ValueError:
            raise ValueError(f"as-of week must be a whole week number, got {override!r}") from None
        source = "override"
    if not 1 <= week <= LAST_WEEK:
        raise ValueError(
            f"as-of week {week} ({source}) is outside the regular season (1-{LAST_WEEK}); "
            f"set {AS_OF_ENV} or pass --as-of-week to read as of a week in it"
        )
    return week


def _as_list(value) -> list:
    # DuckDB VARCHAR[] arrives as a numpy array, whose truth value is ambiguous, and a null one as
    # None or pd.NA depending on the column's dtype.
    return [] if value is None or value is pd.NA else list(value)


def resolve_sleeper_teams(
    users: pd.DataFrame, rosters: pd.DataFrame, players: pd.DataFrame, username: str
) -> pd.DataFrame:
    """Every Sleeper roster's players, `is_mine` set for `username`'s team.

    `users` is `sleeper_users` (`user_id`, `display_name`, `metadata.team_name`), `rosters` is
    `sleeper_rosters` (`roster_id`, `owner_id`, `co_owners`, `players`, `reserve`) and `players`
    `sleeper_players` cut to `player_id`/`full_name`/`position`.
    """
    mine = users.loc[users["display_name"] == username, "user_id"]
    if mine.empty:
        raise ValueError(
            f"No Sleeper user named {username!r} in sleeper_users. Check the configured username "
            "against the league that was actually loaded."
        )
    my_user_id = mine.iloc[0]
    user_by_id = users.set_index("user_id")
    info = {
        row.player_id: (row.full_name, row.position) for row in players.itertuples()
    }

    rows = []
    for roster in rosters.itertuples():
        owner = roster.owner_id
        name = None
        if owner is not None and not pd.isna(owner) and owner in user_by_id.index:
            user = user_by_id.loc[owner]
            name = user["metadata.team_name"]
            if name is None or pd.isna(name) or not name:
                name = user["display_name"]
        if name is None or pd.isna(name):
            name = f"Team {roster.roster_id}"
        reserve = set(_as_list(roster.reserve))
        for player_id in _as_list(roster.players):
            full_name, position = info.get(player_id, (None, None))
            rows.append({
                "league_key": "sleeper", "team_id": int(roster.roster_id), "team_name": name,
                "is_mine": owner == my_user_id, "platform_player_id": player_id,
                # A team defense has no full_name in sleeper_players; its id is its abbreviation.
                "player_name": full_name or player_id,
                "position": "DST" if position == "DEF" else position,
                "status": "reserve" if player_id in reserve else "active",
            })
    if not rows:
        raise ValueError(
            "Sleeper league has no players on any roster. Either the wrong league was loaded, or this "
            "build predates the draft."
        )
    return pd.DataFrame(rows, columns=_ROSTER_COLUMNS)


def espn_lineup_slots(rosters: pd.DataFrame) -> pd.DataFrame:
    """`(team_id, platform_player_id, lineup_slot_id)` for every entry in `espn_rosters`.

    `roster.entries` is loaded as the Python repr of ESPN's entry list, so it is parsed with
    `ast.literal_eval`; an already-parsed list is accepted too.
    """
    rows = []
    for team_id, entries in zip(rosters["id"], rosters["roster.entries"]):
        parsed = ast.literal_eval(entries) if isinstance(entries, str) else (entries or [])
        for entry in parsed:
            rows.append({
                "team_id": int(team_id), "platform_player_id": str(entry["playerId"]),
                "lineup_slot_id": entry["lineupSlotId"],
            })
    return pd.DataFrame(rows, columns=["team_id", "platform_player_id", "lineup_slot_id"])


def resolve_espn_teams(
    teams: pd.DataFrame, ownership: pd.DataFrame, lineup_slots: pd.DataFrame, swid: str
) -> pd.DataFrame:
    """Every ESPN team's rostered players, `is_mine` set for the team `swid` owns."""
    owned = teams.loc[teams["owners"].apply(lambda owners: owners is not None and swid in owners)]
    if owned.empty:
        raise ValueError(
            "The configured ESPN SWID owns no team in espn_teams. Check ESPN_S2/SWID in .env against the "
            "account that's actually in this league."
        )
    my_team_id = int(owned.iloc[0]["id"])
    names = {int(row.id): row.name for row in teams.itertuples()}
    slot_of = {
        (int(row.team_id), row.platform_player_id): row.lineup_slot_id
        for row in lineup_slots.itertuples()
    }

    rostered = ownership.loc[ownership["status"] == "ONTEAM"]
    if rostered.empty:
        raise ValueError(
            "ESPN league has no players on any team in espn_player_ownership. Either the wrong league was "
            "loaded, or this build predates the draft."
        )

    rows = []
    for on_team, raw_id, full_name, position_id in zip(
        rostered["onTeamId"], rostered["id"], rostered["player.fullName"],
        rostered["player.defaultPositionId"],
    ):
        team_id = int(on_team)
        player_id = str(raw_id)
        name = names.get(team_id)
        rows.append({
            "league_key": "espn", "team_id": team_id,
            "team_name": name if name else f"Team {team_id}", "is_mine": team_id == my_team_id,
            "platform_player_id": player_id,
            "player_name": full_name, "position": POSITION_IDS.get(position_id),
            "status": "reserve" if slot_of.get((team_id, player_id)) == _ESPN_IR_SLOT else "active",
        })
    return pd.DataFrame(rows, columns=_ROSTER_COLUMNS)


def attach_player_ids(
    frame: pd.DataFrame, sleeper_ids: pd.DataFrame, espn_ids: pd.DataFrame
) -> pd.DataFrame:
    """`frame` with the warehouse `player_id` beside each platform id; unresolved rows stay, null.

    `sleeper_ids` is `(sleeper_id, player_id)` and `espn_ids` `(espn_id, player_id)`, the
    `draft_board` crosswalk `drop_candidates` and `waiver_rankings` use.
    """
    by_league = {
        "sleeper": dict(zip(sleeper_ids["sleeper_id"], sleeper_ids["player_id"])),
        "espn": dict(zip(espn_ids["espn_id"], espn_ids["player_id"])),
    }
    ids = [
        by_league[league].get(platform_id)
        for league, platform_id in zip(frame["league_key"], frame["platform_player_id"])
    ]
    out = frame.copy()
    out["player_id"] = pd.Series(ids, index=frame.index, dtype=object)
    return out


def team_positional_strength(
    rosters: pd.DataFrame, projections: pd.DataFrame, slots: dict[str, int], flex: int,
    superflex: int, as_of_week: int, last_week: int = LAST_WEEK,
) -> pd.DataFrame:
    """One league's starting-lineup points at QB/RB/WR/TE per team, ranked, weeks as-of..last.

    `rosters` is the league's `league_rosters` rows (`team_id`, `team_name`, `is_mine`,
    `player_id`, `position`, `status`), `projections` is `(player_id, week, points)` in the
    league's scoring basis. See the module docstring for what counts and how ties rank.
    """
    if as_of_week > last_week:
        raise ValueError(f"as-of week {as_of_week} leaves no week through {last_week} to sum")
    skill_slots = {position: slots.get(position, 0) for position in _SKILL_POSITIONS}
    points_by = {
        (row.player_id, int(row.week)): float(row.points)
        for row in projections.itertuples() if pd.notna(row.points)
    }

    rows = []
    for team_id, team in rosters.groupby("team_id", sort=True):
        # Only the first row's name/flag is read: they are constant within a team.
        head = team.iloc[0]
        candidates = team[
            (team["status"] == "active") & team["position"].isin(_SKILL_POSITIONS)
            & team["player_id"].notna()
        ]
        position_of = dict(zip(candidates["player_id"], candidates["position"]))
        totals = {position: 0.0 for position in _SKILL_POSITIONS}
        for week in range(as_of_week, last_week + 1):
            pool = [
                (player_id, position, points_by[(player_id, week)])
                for player_id, position in position_of.items()
                if (player_id, week) in points_by
            ]
            assignment, _ = fill_lineup(pool, skill_slots, flex, superflex)
            for player_id in assignment.values():
                if player_id:
                    totals[position_of[player_id]] += points_by[(player_id, week)]
        for position in _SKILL_POSITIONS:
            rows.append({
                "team_id": int(team_id), "team_name": head["team_name"],
                "is_mine": bool(head["is_mine"]), "position": position,
                "points": totals[position],
            })

    result = pd.DataFrame(rows, columns=_STRENGTH_COLUMNS[:-1])
    result["rank"] = (
        result.groupby("position")["points"].rank(method="min", ascending=False).astype(int)
    )
    return result[_STRENGTH_COLUMNS]


def empty_tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Both tables with no rows, in the columns a populated build writes."""
    league_columns = (
        ["league_key", "season", "week"] + _ROSTER_COLUMNS[1:] + ["player_id"]
    )
    strength_columns = ["league_key", "season", "week"] + _STRENGTH_COLUMNS
    return pd.DataFrame(columns=league_columns), pd.DataFrame(columns=strength_columns)


def _league_slots(league: pd.Series) -> tuple[dict[str, int], int, int]:
    slots = {p: int(league[f"{p.lower()}_slots"]) for p in _SKILL_POSITIONS}
    return slots, int(league["flex_slots"]), int(league["superflex_slots"])


def _write_tables(league: pd.DataFrame, strength: pd.DataFrame) -> None:
    con = duckdb.connect(str(WAREHOUSE_PATH))
    con.execute("CREATE OR REPLACE TABLE league_rosters AS SELECT * FROM league")
    con.execute("CREATE OR REPLACE TABLE team_positional_strength AS SELECT * FROM strength")
    con.close()
    console.table("league_rosters", len(league))
    console.table("team_positional_strength", len(strength))


def build_league_rosters(as_of_override: str | int | None = None) -> None:
    state_week = int(q("SELECT week FROM sleeper_nfl_state").iloc[0, 0])
    week = as_of_week(state_week, as_of_override or os.environ.get(AS_OF_ENV))
    if week is None:
        console.note(
            f"league_rosters: NFL week {state_week} is outside the regular season (1-{LAST_WEEK}); "
            f"writing empty tables. Set {AS_OF_ENV} to read as of a week in it."
        )
        league, strength = empty_tables()
        _write_tables(league, strength)
        return

    espn_rosters = q('SELECT id, "roster.entries" FROM espn_rosters')
    league = pd.concat(
        [
            resolve_sleeper_teams(
                q("SELECT user_id, display_name, \"metadata.team_name\" FROM sleeper_users"),
                q("SELECT roster_id, owner_id, co_owners, players, reserve FROM sleeper_rosters"),
                q("SELECT player_id, full_name, position FROM sleeper_players"),
                USERNAME,
            ),
            resolve_espn_teams(
                q("SELECT id, name, owners FROM espn_teams"),
                q(
                    'SELECT id, "onTeamId", status, "player.fullName", '
                    '"player.defaultPositionId" FROM espn_player_ownership'
                ),
                espn_lineup_slots(espn_rosters),
                SWID,
            ),
        ],
        ignore_index=True,
    )
    league = attach_player_ids(
        league,
        q("SELECT sleeper_id, ANY_VALUE(player_id) AS player_id FROM ("
          "SELECT sleeper_id, player_id FROM draft_board UNION ALL "
          "SELECT sleeper_id, player_id FROM weekly_projections) "
          "WHERE sleeper_id IS NOT NULL GROUP BY sleeper_id"),
        q("SELECT espn_id, ANY_VALUE(player_id) AS player_id FROM draft_board "
          "WHERE espn_id IS NOT NULL GROUP BY espn_id"),
    )

    settings = q("SELECT * FROM league_settings")
    seasons = dict(zip(settings["league_key"], settings["season"].astype(int)))
    league["season"] = league["league_key"].map(seasons)
    league["week"] = week
    league = league[["league_key", "season", "week"] + _ROSTER_COLUMNS[1:] + ["player_id"]]

    strength_frames = []
    for _, row in settings.iterrows():
        league_key, season = row["league_key"], int(row["season"])
        projections = q(
            "SELECT player_id, week, sleeper_points AS points FROM weekly_projections "
            "WHERE season = ? AND scoring = ? AND week BETWEEN ? AND ? "
            "AND sleeper_points IS NOT NULL",
            [season, _scoring_basis(row), week, LAST_WEEK],
        ).drop_duplicates(["player_id", "week"])
        slots, flex, superflex = _league_slots(row)
        strength = team_positional_strength(
            league[league["league_key"] == league_key], projections, slots, flex, superflex, week,
        )
        strength.insert(0, "week", week)
        strength.insert(0, "season", season)
        strength.insert(0, "league_key", league_key)
        strength_frames.append(strength)
    strength = pd.concat(strength_frames, ignore_index=True)

    unresolved = int(league["player_id"].isna().sum())
    if unresolved:
        console.note(f"league_rosters: {unresolved} rostered players have no player_id crosswalk")

    _write_tables(league, strength)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--as-of-week", help=f"read as of this week; defaults to ${AS_OF_ENV}")
    build_league_rosters(parser.parse_args().as_of_week)
