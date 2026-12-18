"""`src/export/`'s runnable edge — issue #126, under the front-end-rebuild epic (#111).

The only module in this package that touches the world: it reads the finished warehouse read-only
through `src.query.q()` (never `duckdb.connect()` directly — the file-lock reason `src/query.py`
documents applies here exactly as it does to a notebook, and matters more inside a build script,
where taking a write-blocking lock would be actively bad) and writes the JSON files the SPA reads
statically. Everything else in this package (`shape.py`, `manifest.py`, `current_week.py`,
`trade_inputs.py`, `stats.py`) is pure — a frame or a list of keys in, a JSON-ready structure out.

Runs as the tail of `scripts/build_warehouse.sh`, after every gold table it reads from has already
been rebuilt, so the export can never drift from the warehouse that produced it.

Only exports the tables an existing page actually reads for its rendered data today — see #125's
spike and #126's own scope rule. `my_roster` and `weekly_projections` go in a follow-up once a page
needs them, not preemptively. `ros_points` now reaches the SPA as columns of `trade_value`, which
the Rest-of-Season Rankings page reads. Two exceptions: `current_week.json` is not a
warehouse table, but a value the lineup-optimizer page (#128) needs and `schedules` alone can't
give it without a live query — see `current_week.py`; and the trade-tool exports (`league_rosters`,
`team_positional_strength`, `trade_inputs`, #113) are written ahead of the Trades page that will
read them, because the trade epic's plan builds the data first.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

from src import console
from src.export.current_week import resolve_current_week
from src.export.manifest import build_manifest
from src.export.shape import partition_by_key, to_json_rows
from src.export.stats import (
    FIRST_SEASON, player_season_frame, team_defense_frame, team_offense_frame,
)
from src.export.trade_inputs import (
    check_budget, espn_limits, sleeper_limits, trade_inputs_payload,
)
from src.gold.draft_board import _scoring_basis
from src.query import q

EXPORT_PATH = Path("data/export")

# Bumped on any breaking shape change, so the SPA can refuse to render a mismatch rather than
# silently showing blanks — the #125 spike's freshness-contract answer. 2: the manifest gained
# `available_seasons`, the key shape of the season-keyed Stats files.
SCHEMA_VERSION = 2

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
}

# Tables whose files are keyed by something other than the (league_key, season, week) default.
# `streamer_projections` has no `week` column: its `as_of_week` is the file's week, so the file
# name and manifest entry read like every other table's while `target_week` stays a row field.
_TABLE_KEY_COLUMNS = {"streamer_projections": ["league_key", "season", "as_of_week"]}


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True))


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
            payload = trade_inputs_payload(
                league_key, int(season), int(week), group, free_agents, projections,
                limits_of[league_key](),
            )
            path = EXPORT_PATH / "trade_inputs" / league_key / f"{int(season)}-{int(week)}.json"
            files.append((path, league_key, payload))
    return files


_WEEKLY_STATS_COLUMNS = [
    "player_id", "player_display_name", "position", "season", "week", "season_type", "team",
    "opponent_team", "completions", "attempts", "passing_yards", "passing_tds",
    "passing_interceptions", "sacks_suffered", "passing_air_yards", "passing_first_downs",
    "passing_epa", "carries", "rushing_yards", "rushing_tds", "rushing_fumbles_lost",
    "rushing_first_downs", "rushing_epa", "receptions", "targets", "receiving_yards",
    "receiving_tds", "receiving_air_yards", "receiving_yards_after_catch",
    "receiving_first_downs", "receiving_epa", "target_share", "air_yards_share", "wopr",
    "fantasy_points", "fantasy_points_ppr", "def_sacks", "def_qb_hits", "def_tackles_for_loss",
    "def_interceptions", "def_fumbles_forced", "def_pass_defended", "def_tds",
]

# snap_counts and PFR key players by PFR's id, so both reach gsis_id through `ids`. `ids` can hold
# more than one row per pfr_id; collapsing it first keeps the join from fanning a player out.
_PFR_TO_GSIS = (
    "(SELECT pfr_id, ANY_VALUE(gsis_id) AS gsis_id FROM ids "
    "WHERE pfr_id IS NOT NULL AND gsis_id IS NOT NULL GROUP BY pfr_id)"
)


def _stats_files() -> list[tuple[str, int, list[dict]]]:
    """(table, season, rows) for every Stats explorer file, one season at a time from
    `FIRST_SEASON`. Reads the warehouse only; the caller writes."""
    weekly = q(
        f"SELECT {', '.join(_WEEKLY_STATS_COLUMNS)} FROM weekly_stats "
        f"WHERE season >= {FIRST_SEASON} AND season_type = 'REG'"
    )
    snaps = q(
        "SELECT i.gsis_id AS player_id, sc.season, sc.offense_snaps, sc.offense_pct "
        f"FROM snap_counts sc JOIN {_PFR_TO_GSIS} i ON i.pfr_id = sc.pfr_player_id "
        f"WHERE sc.game_type = 'REG' AND sc.season >= {FIRST_SEASON}"
    )
    # Week 0 is NGS's own season-aggregate row.
    ngs = q(
        "SELECT player_gsis_id AS player_id, season, "
        "MAX(CASE WHEN stat_type = 'passing' THEN completion_percentage_above_expectation END) AS ngs_cpoe, "
        "MAX(CASE WHEN stat_type = 'passing' THEN avg_time_to_throw END) AS time_to_throw, "
        "MAX(CASE WHEN stat_type = 'rushing' THEN rush_yards_over_expected_per_att END) AS rush_yoe_per_att, "
        "MAX(CASE WHEN stat_type = 'receiving' THEN avg_yac_above_expectation END) AS yac_above_exp, "
        "MAX(CASE WHEN stat_type = 'receiving' THEN avg_separation END) AS separation "
        f"FROM ngs_data WHERE week = 0 AND season_type = 'REG' AND season >= {FIRST_SEASON} "
        "AND player_gsis_id IS NOT NULL GROUP BY player_gsis_id, season"
    )
    pfr = q(
        f"""
        -- A traded player has a 2TM/3TM total row beside his per-team rows. Rates (pressure %,
        -- YAC per attempt) cannot be combined across rows, so the total row is the one used;
        -- a player with a single team has just that row.
        WITH rec AS (
            SELECT pfr_id, season, "drop" AS pfr_drops, brk_tkl AS pfr_rec_broken_tackles
            FROM pfr_advstats_rec
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY pfr_id, season
                ORDER BY CASE WHEN regexp_matches(tm, '^[0-9]TM$') THEN 0 ELSE 1 END, tm
            ) = 1
        ), rush AS (
            SELECT pfr_id, season, brk_tkl AS pfr_rush_broken_tackles,
                   yac_att AS pfr_rush_yac_per_att
            FROM pfr_advstats_rush
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY pfr_id, season
                ORDER BY CASE WHEN regexp_matches(tm, '^[0-9]TM$') THEN 0 ELSE 1 END, tm
            ) = 1
        ), pass AS (
            SELECT pfr_id, season, pressure_pct AS pfr_pressure_pct,
                   bad_throw_pct AS pfr_bad_throw_pct
            FROM pfr_advstats_pass
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY pfr_id, season
                ORDER BY CASE WHEN regexp_matches(team, '^[0-9]TM$') THEN 0 ELSE 1 END, team
            ) = 1
        ), keys AS (
            SELECT pfr_id, season FROM rec UNION SELECT pfr_id, season FROM rush
            UNION SELECT pfr_id, season FROM pass
        )
        SELECT i.gsis_id AS player_id, k.season, rec.pfr_drops, rec.pfr_rec_broken_tackles,
               rush.pfr_rush_broken_tackles, rush.pfr_rush_yac_per_att,
               pass.pfr_pressure_pct, pass.pfr_bad_throw_pct
        FROM keys k
        JOIN {_PFR_TO_GSIS} i ON i.pfr_id = k.pfr_id
        LEFT JOIN rec ON rec.pfr_id = k.pfr_id AND rec.season = k.season
        LEFT JOIN rush ON rush.pfr_id = k.pfr_id AND rush.season = k.season
        LEFT JOIN pass ON pass.pfr_id = k.pfr_id AND pass.season = k.season
        WHERE k.season >= {FIRST_SEASON}
        """
    )
    bio = q(
        "SELECT gsis_id AS player_id, ANY_VALUE(birth_date) AS birth_date, "
        "ANY_VALUE(height) AS height, ANY_VALUE(weight) AS weight, "
        "ANY_VALUE(college_name) AS college_name, ANY_VALUE(draft_year) AS draft_year, "
        "ANY_VALUE(draft_round) AS draft_round, ANY_VALUE(draft_pick) AS draft_pick, "
        "ANY_VALUE(rookie_season) AS rookie_season FROM players "
        "WHERE gsis_id IS NOT NULL GROUP BY gsis_id"
    )
    line = q(f"SELECT * FROM offensive_line_grades WHERE season >= {FIRST_SEASON}")
    skill = q(f"SELECT * FROM skill_position_grades WHERE season >= {FIRST_SEASON}")

    frames = {
        "stats_player": (player_season_frame(weekly, snaps, ngs, pfr, bio), ["player_id"]),
        "stats_team_offense": (team_offense_frame(weekly, line, skill), ["team"]),
        "stats_team_defense": (team_defense_frame(weekly), ["team"]),
    }
    files = []
    for table, (frame, sort_by) in frames.items():
        for season, group in frame.groupby("season", sort=True):
            files.append((table, int(season), to_json_rows(group, sort_by)))
    return files


def _write_stats_files() -> list[dict]:
    """Write every Stats explorer file and return its `available_seasons` manifest entries."""
    entries = []
    row_counts: dict[str, int] = {}
    for table, season, rows in _stats_files():
        path = EXPORT_PATH / table / f"{season}.json"
        _write_json(path, rows)
        console.archived(path, len(rows))
        entries.append({"table": table, "season": season})
        row_counts[table] = row_counts.get(table, 0) + len(rows)
    for table, row_count in row_counts.items():
        console.table(table, row_count, detail="across seasons")
    return entries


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


def build_export() -> None:
    available = []

    for table, sort_by in _TABLE_SORT_BY.items():
        frame = q(f"SELECT * FROM {table}")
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

    available_seasons = _write_stats_files()

    manifest = build_manifest(
        available, SCHEMA_VERSION, datetime.now(UTC).isoformat(timespec="seconds"),
        available_seasons,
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
