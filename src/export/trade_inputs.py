"""The `trade_inputs` export payload and each league's roster limits and trade deadline —
the opponent-rosters child of the trade-tool epic (#113).

Pure: frames and a `league_settings`-style raw row in, a JSON-ready dict out. `src/export/build.py`
is the edge that reads the warehouse and writes the file.

One file per (league_key, season, week). It holds every rostered skill player (QB/RB/WR/TE, active
or reserve) and every `waiver_rankings` free agent that has a warehouse `player_id`, each with one
weekly projection per remaining week — as-of week through 17, in `weeks` order, `null` on a bye or
where no projection exists — so the trade evaluator (part 2) never needs another file. A free
agent with no `player_id` has no projection to hold and is left out; a rostered player with none
is kept with every week `null`, since being on a roster is itself the information.

Limits come from the raw league settings the warehouse already loaded from the two raw league
files: Sleeper's `roster_positions` length is its active size (starters and `BN`), with
`reserve_slots` on top and `trade_deadline` a week number; ESPN's active size is every
`lineupSlotCounts` entry except slot 21 (IR), IR is that slot's count, and its deadline is an
epoch-millisecond date.
"""

import gzip
from datetime import UTC, datetime

import pandas as pd

from src.gold.injury_status import UNAVAILABLE

LAST_WEEK = 17
_SKILL_POSITIONS = ("QB", "RB", "WR", "TE")
_ESPN_IR_SLOT = 21

# Gzipped bytes per exported file. docs/export-format-spike.md measured a whole waiver board at
# ~52 KB gzipped and called anything near ~600 KB for the whole export comfortable; one trade file
# holds a league's rosters plus its free agents with a dozen weeks each, so this is the line past
# which a file is no longer the same kind of payload.
MAX_GZIP_BYTES = 150_000


def sleeper_limits(league: pd.Series) -> dict:
    return {
        "active_slots": len(league["roster_positions"]),
        "reserve_slots": int(league["settings.reserve_slots"]),
        "trade_deadline_week": int(league["settings.trade_deadline"]),
        "trade_deadline_date": None,
    }


def espn_limits(league: pd.Series) -> dict:
    prefix = "settings.rosterSettings.lineupSlotCounts."
    counts = {
        int(column.removeprefix(prefix)): int(value)
        for column, value in league.items()
        if column.startswith(prefix) and pd.notna(value)
    }
    deadline = datetime.fromtimestamp(
        int(league["settings.tradeSettings.deadlineDate"]) / 1000, UTC
    )
    return {
        "active_slots": sum(n for slot, n in counts.items() if slot != _ESPN_IR_SLOT),
        "reserve_slots": counts.get(_ESPN_IR_SLOT, 0),
        "trade_deadline_week": None,
        "trade_deadline_date": deadline.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def player_bye_weeks(weekly_teams: pd.DataFrame, team_byes: dict[str, int]) -> dict[str, set[int]]:
    """player_id -> the weeks his team has no game, from the team he is on each week.

    `weekly_teams` is `(player_id, week, team)` from `weekly_projections`, `team_byes` the validated
    bye week of each team. A team's bye week counts for a player only when his team that week is
    established: a row that week, else the nearest rows either side agreeing on one team (or one
    side alone). Rows either side that name different teams leave the week unknown, since he may
    already have moved, so no bye is given and the missing projection stays flagged. A player with no
    team or a team without a validated bye has none."""
    byes: dict[str, set[int]] = {}
    bye_weeks = sorted(set(team_byes.values()))
    rows = weekly_teams.dropna(subset=["team"]).sort_values("week")
    for player_id, group in rows.groupby("player_id"):
        weeks = group["week"].tolist()
        teams = group["team"].tolist()
        for bye in bye_weeks:
            exact = [t for w, t in zip(weeks, teams) if w == bye]
            before = [t for w, t in zip(weeks, teams) if w < bye][-1:]
            after = [t for w, t in zip(weeks, teams) if w > bye][:1]
            known = set(exact) if exact else set(before + after)
            if len(known) == 1 and team_byes.get(next(iter(known))) == bye:
                byes.setdefault(player_id, set()).add(bye)
    return byes


def reported_unavailable(injuries: pd.DataFrame | None) -> set:
    """player_ids whose Out/IR-type status is a report for the as-of week itself, not a label
    carried forward from an earlier week (`reported` false)."""
    if injuries is None or injuries.empty:
        return set()
    reported = injuries["reported"] if "reported" in injuries else True
    mask = injuries["injury_status"].isin(UNAVAILABLE) & reported
    return set(injuries.loc[mask, "player_id"])


def scoring_projections(
    projections: pd.DataFrame, injuries: pd.DataFrame | None, week: int,
) -> pd.DataFrame:
    """`projections` (`player_id`, `week`, `points`) less the as-of week's number for each player
    reported Out/IR that week: he does not start, so the calculator and the suggestions scan score
    the same package from the same numbers."""
    out = reported_unavailable(injuries)
    return projections[~(projections["player_id"].isin(out) & (projections["week"] == week))]


def trade_inputs_payload(
    league_key: str, season: int, week: int, rostered: pd.DataFrame, free_agents: pd.DataFrame,
    projections: pd.DataFrame, limits: dict, injuries: pd.DataFrame | None = None,
    bye_weeks: dict[str, set[int]] | None = None,
) -> dict:
    """The file for one (league, season, week).

    `rostered`: `team_id`, `platform_player_id`, `player_id`, `player_name`, `position`, `status`
    for the league's `league_rosters` rows. `free_agents`: `player_id`, `player_name`, `position`
    from `waiver_rankings`. `projections`: `(player_id, week, points)` in the league's scoring.
    `injuries`: `(player_id, injury_status, injury_status_source, reported)`, one row per player, from
    `player_injury_status`; a player with no row, or no `player_id`, carries null for both.
    `bye_weeks`: player_id -> weeks his team has no game.

    An Out/IR-type status (`UNAVAILABLE`) reported for the first week removes that week's number (he
    does not start, so scores nothing and takes no slot); a label only carried forward (`reported`
    false) is a badge and changes no number; later weeks are unknown. Each player's `unprojected_weeks` are the remaining weeks with
    no projection that are not a bye: a number nobody published, which the trade evaluator flags
    (where a starting slot is open) instead of scoring as 0.
    """
    byes = bye_weeks or {}
    status_by, source_by = {}, {}
    if injuries is not None:
        status_by = dict(zip(injuries["player_id"], injuries["injury_status"]))
        source_by = dict(zip(injuries["player_id"], injuries["injury_status_source"]))
    weeks = list(range(week, LAST_WEEK + 1))
    # The one filter Suggested Trades also scores from: a reported Out/IR player's first week has
    # no number, so the calculator cannot disagree with the scan about the same package.
    points_by = {
        (row.player_id, int(row.week)): float(row.points)
        for row in scoring_projections(projections, injuries, week).itertuples()
        if pd.notna(row.points)
    }

    def injury(player_id):
        status = status_by.get(player_id)
        return None if status is None or pd.isna(status) else status

    def source(player_id):
        return None if injury(player_id) is None else source_by.get(player_id)

    out = reported_unavailable(injuries)  # only to explain a missing first week, never to score

    def unavailable(player_id) -> bool:
        return player_id is not None and player_id in out

    def points(player_id) -> list:
        if player_id is None or pd.isna(player_id):
            return [None] * len(weeks)
        return [points_by.get((player_id, w)) for w in weeks]

    def unprojected(player_id, projected: list) -> list[int]:
        skip = byes.get(player_id, set()) if player_id is not None else set()
        confirmed_out = {weeks[0]} if unavailable(player_id) else set()
        return [
            w for w, p in zip(weeks, projected) if p is None and w not in skip | confirmed_out
        ]

    players = []
    for row in rostered[rostered["position"].isin(_SKILL_POSITIONS)].itertuples():
        player_id = None if pd.isna(row.player_id) else row.player_id
        players.append({
            "player_id": player_id, "platform_player_id": row.platform_player_id,
            "player_name": row.player_name, "position": row.position,
            "team_id": int(row.team_id), "status": row.status, "points": points(player_id),
            "injury_status": injury(player_id), "injury_status_source": source(player_id),
            "unprojected_weeks": unprojected(player_id, points(player_id)),
        })
    for row in free_agents[free_agents["player_id"].notna()].itertuples():
        players.append({
            "player_id": row.player_id, "platform_player_id": None,
            "player_name": row.player_name, "position": row.position,
            "team_id": None, "status": "free_agent", "points": points(row.player_id),
            "injury_status": injury(row.player_id),
            "injury_status_source": source(row.player_id),
            "unprojected_weeks": unprojected(row.player_id, points(row.player_id)),
        })
    players.sort(key=lambda p: (p["team_id"] is None, p["team_id"] or 0, p["player_name"] or ""))

    return {
        "league_key": league_key, "season": season, "week": week, "weeks": weeks,
        "limits": limits, "players": players,
    }


def check_budget(name: str, text: str, max_gzip_bytes: int = MAX_GZIP_BYTES) -> int:
    """The gzipped size of `text`, raising `ValueError` naming `name` if it is past the budget."""
    size = len(gzip.compress(text.encode()))
    if size > max_gzip_bytes:
        raise ValueError(
            f"{name} is {size:,} bytes gzipped, past the {max_gzip_bytes:,} byte budget in "
            "docs/export-format-spike.md; trim the payload before shipping it"
        )
    return size
