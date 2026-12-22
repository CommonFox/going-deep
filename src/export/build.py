"""`src/export/`'s runnable edge — issue #126, under the front-end-rebuild epic (#111).

The only module in this package that touches the world: it reads the finished warehouse read-only
through `src.query.q()` (never `duckdb.connect()` directly — the file-lock reason `src/query.py`
documents applies here exactly as it does to a notebook, and matters more inside a build script,
where taking a write-blocking lock would be actively bad) and writes the JSON files the SPA reads
statically. Everything else in this package (`shape.py`, `manifest.py`, `current_week.py`,
`trade_inputs.py`, `trade_suggestions.py`) is pure — a frame or a list of keys in, a JSON-ready
structure out.

Runs as the tail of `scripts/build_warehouse.sh`, after every gold table it reads from has already
been rebuilt, so the export can never drift from the warehouse that produced it.

Only exports the tables an existing page actually reads for its rendered data today — see #125's
spike and #126's own scope rule. `my_roster` and `weekly_projections` go in a follow-up once a page
needs them, not preemptively. `ros_points` now reaches the SPA as columns of `trade_value`, which
the Rest-of-Season Rankings page reads. Two exceptions: `current_week.json` is not a
warehouse table, but a value the lineup-optimizer page (#128) needs and `schedules` alone can't
give it without a live query — see `current_week.py`; and the trade-tool exports (`league_rosters`,
`team_positional_strength`, `trade_inputs`, `trade_suggestions`, #113) are written ahead of the Trades page that will
read them, because the trade epic's plan builds the data first.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

from src import console
from src.export.current_week import resolve_current_week
from src.export.manifest import build_manifest
from src.export.waiver_pairs import best_drops
from src.export.shape import partition_by_key, to_json_rows
from src.export.trade_inputs import (
    check_budget, espn_limits, player_bye_weeks, sleeper_limits, trade_inputs_payload,
)
from src.export.trade_suggestions import render, trade_suggestions_payload
from src.gold.draft_board import _scoring_basis
from src.query import q

EXPORT_PATH = Path("data/export")

# Bumped on any breaking shape change, so the SPA can refuse to render a mismatch rather than
# silently showing blanks — the #125 spike's freshness-contract answer.
SCHEMA_VERSION = 1

_KEY_COLUMNS = ["league_key", "season", "week"]

# Table -> the columns its export files are sorted by within one (league_key, season, week) file.
# `player_id` first for the roster-shaped tables (nullable, so `player_name` breaks ties for the
# unresolved rows the docstrings in optimal_lineup.py/waiver_rankings.py both call out, and for
# weekly_player_context, which has no natural row order the way optimal_lineup has `slot`); `slot`
# for optimal_lineup, since a starting lineup's own slot ("QB", "RB1", ...) is already the row
# identity within a single (league, week) — no player_id collision to break a tie on.
_TABLE_SORT_BY = {
    "optimal_lineup": ["slot"],
    "optimal_lineup_bench": ["player_id", "player_name"],
    "waiver_rankings": ["player_id", "player_name"],
    "waiver_bid_history": ["player_id", "player_name"],
    # Waiver page add/drop pairs: the few best drops per free agent (src/export/waiver_pairs.py),
    # `drop_rank` keeping each free agent's drops best first.
    "waiver_pairs": ["add_player_id", "drop_rank"],
    "weekly_player_context": ["player_id", "player_name"],
    # Broadcast-window grouping and per-window ordering both happen client-side (#169), not from
    # file order — this is just a stable base order, kickoff first since that's the one dimension
    # every window itself is ordered by.
    "viewing_guide": ["kickoff", "game_id"],
    # Slot order here, unlike optimal_lineup's own file, so each game's starters read in the same
    # per-game grouping the lineup page already uses.
    "viewing_guide_starters": ["game_id", "slot"],
    # Trade tool (#113): every team's roster, and each team's starting-lineup points by position.
    # `team_id` first so a team's rows sit together, which is how the Trades page reads them.
    "league_rosters": ["team_id", "platform_player_id"],
    "team_positional_strength": ["team_id", "position"],
    # Schedule strength: one file per (league, season, as-of week); the grid is teams by positions,
    # so team first keeps a team's cells together and `horizon` keeps its two views adjacent.
    "schedule_strength": ["team", "position", "horizon"],
    # Stat Projections page: one row per player-week, `player_id` first like the other
    # player-shaped tables.
    "weekly_stat_projections": ["player_id", "player_name"],
    # Rest-of-Season Rankings page; carries `ros_points` alongside `trade_value`. `player_id` is
    # never null here (it comes from `ros_points`), `player_name` breaks no ties but keeps the
    # shape the other player tables use.
    "trade_value": ["player_id", "player_name"],
    # Streamers page: one file per as-of week, every target week of every K/DST/P inside it.
    "streamer_projections": ["position", "player_id", "target_week"],
    # Matchup page: one row per (league, week) for weeks 16 and 17, so a file is one row; `week`
    # only names the sort the way every table here must.
    "matchup_projection": ["week"],
    # Projection accuracy page: one row per (source, position), a source's own rows first.
    "projection_accuracy": ["source", "position"],
}

# Tables whose files are keyed by something other than the (league_key, season, week) default.
# `streamer_projections` has no `week` column: its `as_of_week` is the file's week, so the file
# name and manifest entry read like every other table's while `target_week` stays a row field.
_TABLE_KEY_COLUMNS = {
    "streamer_projections": ["league_key", "season", "as_of_week"],
    # Scored over every week that has a kickoff snapshot, so the file is named for the latest one.
    "projection_accuracy": ["league_key", "season", "as_of_week"],
}


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True))


def _bye_weeks(season: int) -> dict[str, set[int]]:
    """player_id -> the weeks his team has no game: `draft_board.bye_week` is the validated bye of
    each team (read from a complete schedule, one per team), and a player is given the bye of the
    team `weekly_projections` says he is on that week, so a mid-season mover is not given his old
    team's bye. A player with no team or no bye week has none."""
    team_byes = q(
        "SELECT team, ANY_VALUE(bye_week) AS bye_week FROM draft_board "
        "WHERE season = ? AND team IS NOT NULL AND bye_week IS NOT NULL GROUP BY team",
        [season],
    )
    weekly = q(
        "SELECT DISTINCT player_id, week, team FROM weekly_projections "
        "WHERE season = ? AND team IS NOT NULL",
        [season],
    )
    return player_bye_weeks(
        weekly, {row.team: int(row.bye_week) for row in team_byes.itertuples()}
    )


def _trade_inputs_files() -> list[tuple[Path, str, dict]]:
    """One `trade_inputs` payload per (league, season, week) that `league_rosters` carries.

    Keyed off `league_rosters` rather than the current week so an as-of override (see
    `src/gold/league_rosters.py`) names its own file. Raises if a file passes the payload budget.
    """
    settings = q("SELECT * FROM league_settings")
    limits_of = {
        "sleeper": lambda: sleeper_limits(q("SELECT * FROM sleeper_league").iloc[0]),
        "espn": lambda: espn_limits(q("SELECT * FROM espn_league").iloc[0]),
    }
    files = []
    for _, league in settings.iterrows():
        league_key = league["league_key"]
        rosters = q(
            "SELECT season, week, team_id, platform_player_id, player_id, player_name, position, "
            "status FROM league_rosters WHERE league_key = ?", [league_key],
        )
        for (season, week), group in partition_by_key(rosters, ["season", "week"]).items():
            projections = q(
                "SELECT player_id, week, sleeper_points AS points FROM weekly_projections "
                "WHERE season = ? AND scoring = ? AND week BETWEEN ? AND 17 "
                "AND sleeper_points IS NOT NULL",
                [int(season), _scoring_basis(league), int(week)],
            ).drop_duplicates(["player_id", "week"])
            free_agents = q(
                "SELECT player_id, player_name, position FROM waiver_rankings "
                "WHERE league_key = ?", [league_key],
            )
            injuries = q(
                "SELECT player_id, injury_status, injury_status_source, reported FROM player_injury_status "
                "WHERE league_key = ? AND season = ? AND week = ?",
                [league_key, int(season), int(week)],
            )
            payload = trade_inputs_payload(
                league_key, int(season), int(week), group, free_agents, projections,
                limits_of[league_key](), injuries, _bye_weeks(int(season)),
            )
            path = EXPORT_PATH / "trade_inputs" / league_key / f"{int(season)}-{int(week)}.json"
            files.append((path, league_key, payload))
    return files


def _trade_suggestions_files() -> list[tuple[Path, str, dict]]:
    """One `trade_suggestions` payload per (league, season, week) the gold table carries, each
    cut to the deepest list its gzipped size allows (see `src/export/trade_suggestions.py`)."""
    frame = q("SELECT * FROM trade_suggestions")
    files = []
    for (league_key, season, week), group in partition_by_key(frame, _KEY_COLUMNS).items():
        payload = trade_suggestions_payload(league_key, int(season), int(week), group)
        path = EXPORT_PATH / "trade_suggestions" / league_key / f"{int(season)}-{int(week)}.json"
        files.append((path, league_key, payload))
    return files


def _current_week_entries(today: str) -> list[dict]:
    """One `{league_key, season, week}` entry per league in `league_settings`, `week` resolved by
    `resolve_current_week` against that league's own season. UTC rather than local time, matching
    every other build-time value in this module — the freshness contract is already build-relative,
    not clock-relative, so this doesn't introduce a new notion of "now"."""
    league_settings = q("SELECT DISTINCT league_key, season FROM league_settings")
    entries = []
    for _, row in league_settings.iterrows():
        league_key, season = row["league_key"], int(row["season"])
        weeks = q(
            "SELECT week, MAX(gameday) AS ends FROM schedules WHERE season = ? GROUP BY week",
            [season],
        )
        week = resolve_current_week(weeks, today)
        entries.append({"league_key": league_key, "season": season, "week": week})
    return sorted(entries, key=lambda entry: (entry["league_key"], entry["season"]))


def write_table(table: str, frame) -> list[dict]:
    """Write one table's export files, one per key combination, and return their manifest
    `available` entries."""
    available = []
    sort_by = _TABLE_SORT_BY[table]
    table_rows = 0
    file_count = 0
    key_columns = _TABLE_KEY_COLUMNS.get(table, _KEY_COLUMNS)
    for (league_key, season, week), group in partition_by_key(frame, key_columns).items():
        rows = to_json_rows(group, sort_by)
        path = EXPORT_PATH / table / league_key / f"{season}-{week}.json"
        _write_json(path, rows)
        console.archived(path, len(rows))
        available.append({
            "table": table, "league_key": league_key, "season": season, "week": week,
        })
        table_rows += len(rows)
        file_count += 1
    # One always-shown line per table, same guarantee every silver/gold step gets — the
    # per-file console.archived calls above are exactly the archive chatter GOING_DEEP_QUIET
    # is documented to suppress, so without this line a quiet build would print nothing at
    # all for a table this step wrote.
    console.table(table, table_rows, detail=f"across {file_count} files")
    return available


def build_export() -> None:
    available = []

    for table in _TABLE_SORT_BY:
        if table == "waiver_pairs":
            frame = best_drops(q("SELECT * FROM waiver_pairs"))
        else:
            frame = q(f"SELECT * FROM {table}")
        available += write_table(table, frame)

    trade_rows = 0
    trade_files = _trade_inputs_files()
    for path, league_key, payload in trade_files:
        text = json.dumps(payload, indent=2, sort_keys=True)
        check_budget(str(path), text)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        console.archived(path, len(payload["players"]))
        available.append({
            "table": "trade_inputs", "league_key": league_key,
            "season": payload["season"], "week": payload["week"],
        })
        trade_rows += len(payload["players"])
    console.table("trade_inputs", trade_rows, detail=f"across {len(trade_files)} files")

    suggestion_packages = 0
    suggestion_files = _trade_suggestions_files()
    for path, league_key, payload in suggestion_files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render(payload))
        console.archived(path, len(payload["opponents"]))
        available.append({
            "table": "trade_suggestions", "league_key": league_key,
            "season": payload["season"], "week": payload["week"],
        })
        suggestion_packages += sum(len(o["best_for_me"]) for o in payload["opponents"])
    console.table(
        "trade_suggestions", suggestion_packages, detail=f"across {len(suggestion_files)} files",
    )

    manifest = build_manifest(
        available, SCHEMA_VERSION, datetime.now(UTC).isoformat(timespec="seconds"),
    )
    manifest_path = EXPORT_PATH / "manifest.json"
    _write_json(manifest_path, manifest)
    console.archived(manifest_path, len(available))
    console.table("export_manifest", len(available))

    current_week = _current_week_entries(datetime.now(UTC).date().isoformat())
    current_week_path = EXPORT_PATH / "current_week.json"
    _write_json(current_week_path, current_week)
    console.archived(current_week_path, len(current_week))
    console.table("current_week", len(current_week))


if __name__ == "__main__":
    build_export()
