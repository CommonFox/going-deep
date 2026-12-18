"""Build `weekly_stat_projections`: one row per (league_key, player, season, week) with Sleeper's
projected passing, rushing and receiving stat line and the team's implied total.

Pure warehouse-to-warehouse SQL — no fetch step, no network. Built from `sleeper_projection_stats`
(the archived stat line `sleeper.load_projections` keeps), `draft_board` for identity and
`game_environment` for the implied total.

Identity goes through `draft_board.sleeper_id`, the same crosswalk `weekly_projections` uses, so a
player Sleeper projects but no season-total source covers has no row here either. The table is
per `league_key` only because the export partitions every table that way; the stat line itself is
the same in both leagues, so it is not rescored.

Only QB/RB/WR/TE: a kicker's or defense's stats are other columns the page does not show. A
player-week with no stat line at all (Sleeper leaves about 40% without one) has no row, and a
stat Sleeper left out of a line stays null rather than 0. `opponent` goes through `normalize_team`
so it spells teams the way `team` does (Sleeper's LAR is draft_board's LA). `implied_team_total` is null where no
betting line exists yet, as in `game_environment`.
"""

from pathlib import Path

import duckdb

from src import console
from src.silver.sleeper import STAT_LINE_COLUMNS
from src.silver.teams import normalize_team

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

_STAT_SELECT = ", ".join(f"s.{column}" for column in STAT_LINE_COLUMNS)
_ANY_STAT = " OR ".join(f"s.{column} IS NOT NULL" for column in STAT_LINE_COLUMNS)

_BUILD_SQL = f"""
CREATE OR REPLACE TABLE weekly_stat_projections AS
SELECT
    db.league_key, db.player_id, db.player_name, db.position, db.team,
    CAST(s.season AS BIGINT) AS season, s.week, normalize_team(s.opponent) AS opponent,
    ge.implied_team_total,
    {_STAT_SELECT}
FROM sleeper_projection_stats s
JOIN draft_board db ON db.sleeper_id = s.sleeper_id
LEFT JOIN game_environment ge
    ON ge.season = CAST(s.season AS BIGINT) AND ge.week = s.week AND ge.team = db.team
WHERE db.position IN ('QB', 'RB', 'WR', 'TE') AND ({_ANY_STAT})
"""


def build_weekly_stat_projections() -> None:
    con = duckdb.connect(str(WAREHOUSE_PATH))
    con.create_function("normalize_team", normalize_team, ["VARCHAR"], "VARCHAR")
    con.execute(_BUILD_SQL)
    (count,) = con.execute("SELECT COUNT(*) FROM weekly_stat_projections").fetchone()
    con.close()

    console.table("weekly_stat_projections", count)


if __name__ == "__main__":
    build_weekly_stat_projections()
