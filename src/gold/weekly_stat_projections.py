"""Build `weekly_stat_projections`: one row per (league_key, player, season, week) with Sleeper's
projected passing, rushing and receiving stat line and the team's implied total.

Pure warehouse-to-warehouse SQL — no fetch step, no network. Built from `sleeper_projection_stats`
(the archived stat line `sleeper.load_projections` keeps), `weekly_projections` for identity and
the week's own team, and `game_environment` for the implied total.

Identity and `team` come from `weekly_projections.sleeper_id`, which resolves a player through the
draft board, then the nflverse crosswalk, so a player who moved after the draft shows his new team
and that team's implied total. The table is per `league_key` (`draft_board`'s leagues) only because the export partitions every table that way; the stat line itself is
the same in both leagues, so it is not rescored.

Only QB/RB/WR/TE: a kicker's or defense's stats are other columns the page does not show. A
player-week with no stat line at all (Sleeper leaves about 40% without one) has no row, and a
stat Sleeper left out of a line stays null rather than 0. `opponent` goes through `normalize_team`
so it spells teams the way `team` does (Sleeper's LAR is draft_board's LA). `implied_team_total` is null where no
betting line exists yet, as in `game_environment`. `is_bye` is true only in the week
the validated bye week (`draft_board.bye_week`) of the team the row carries; an empty `opponent` or a
team missing from `game_environment` never says bye.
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
WITH leagues AS (
    SELECT DISTINCT league_key FROM draft_board
),
-- `weekly_projections` holds a player-week once per scoring basis with the same identity and team on
-- both, so one basis is enough to read them.
weekly AS (
    SELECT player_id, player_name, position, team, sleeper_id, season, week
    FROM weekly_projections WHERE scoring = 'ppr'
),
team_byes AS (
    -- The validated bye week of each team, looked up by the team the row carries.
    SELECT team, ANY_VALUE(bye_week) AS bye_week FROM draft_board
    WHERE team IS NOT NULL AND bye_week IS NOT NULL GROUP BY team
)
SELECT
    leagues.league_key, wp.player_id, wp.player_name, wp.position, wp.team,
    CAST(s.season AS BIGINT) AS season, s.week, normalize_team(s.opponent) AS opponent,
    ge.implied_team_total,
    COALESCE(s.week = tb.bye_week, FALSE) AS is_bye,
    {_STAT_SELECT}
FROM sleeper_projection_stats s
JOIN weekly wp
    ON wp.sleeper_id = s.sleeper_id AND wp.season = CAST(s.season AS BIGINT) AND wp.week = s.week
CROSS JOIN leagues
LEFT JOIN team_byes tb ON tb.team = wp.team
LEFT JOIN game_environment ge
    ON ge.season = wp.season AND ge.week = wp.week AND ge.team = wp.team
WHERE wp.position IN ('QB', 'RB', 'WR', 'TE') AND ({_ANY_STAT})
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
