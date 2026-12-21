"""`waiver_rankings` and `drop_candidates`: the injury label and the ESPN-zero rule on the waiver
side.

Intent (the captain's words for this part): carry injury status through waiver_rankings and
drop_candidates; ESPN's 0 is missing, not a projection.

Cases:
 1. A free agent carries the current week's injury label and its source; one with no report, or no
    resolved player id, carries null.
 2. ESPN's 0 does not stand in as the weekly number: `weekly_points` and its source stay null, so
    the page says "Not projected" instead of "0.00 pts (ESPN proj)".
 3. A real ESPN number still fills in where Sleeper has none.
 4. A rostered player in `drop_candidates` carries the same label and source, including a status
    only ESPN or Sleeper knows, which the nflverse-only column it replaces missed.
"""

import duckdb

from src.gold.drop_candidates import _BUILD_SQL as DROP_SQL
from src.gold.waiver_rankings import _BUILD_SQL as WAIVER_SQL


def _base() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("CREATE TABLE sleeper_nfl_state (season VARCHAR, week BIGINT)")
    con.execute("INSERT INTO sleeper_nfl_state VALUES ('2026', 15)")
    con.execute("""CREATE TABLE draft_board (league_key VARCHAR, player_id VARCHAR, scoring VARCHAR,
        sleeper_id VARCHAR, espn_id VARCHAR, position VARCHAR, replacement_level_points DOUBLE,
        starters_at_position BIGINT)""")
    con.execute("INSERT INTO draft_board VALUES ('espn', '00-A', 'ppr', NULL, '11', 'WR', 90, 20)")
    con.execute("INSERT INTO draft_board VALUES ('espn', '00-B', 'ppr', NULL, '12', 'WR', 90, 20)")
    con.execute("""CREATE TABLE weekly_projections (player_id VARCHAR, sleeper_id VARCHAR, season BIGINT, week BIGINT,
        scoring VARCHAR, sleeper_points DOUBLE, fantasypros_rank_ecr BIGINT,
        fantasypros_pos_rank VARCHAR)""")
    con.execute("""CREATE TABLE espn_weekly_projections (espn_id BIGINT, season BIGINT,
        week BIGINT, projected_points DOUBLE)""")
    con.execute("""CREATE TABLE ros_points (league_key VARCHAR, player_id VARCHAR,
        ros_points DOUBLE)""")
    con.execute("""CREATE TABLE player_injury_status (league_key VARCHAR, season BIGINT,
        week BIGINT, player_id VARCHAR, injury_status VARCHAR, injury_status_source VARCHAR)""")
    con.execute("INSERT INTO player_injury_status VALUES ('espn', 2026, 15, '00-A', 'IR', 'espn')")
    con.execute("INSERT INTO player_injury_status VALUES ('espn', 2026, 14, '00-B', 'Out', 'nflverse')")
    return con


def _waiver(espn_points_for_b=None, espn_points_for_a=None):
    con = _base()
    con.execute("""CREATE TABLE free_agents (league_key VARCHAR, platform_player_id VARCHAR,
        player_name VARCHAR, position VARCHAR, availability VARCHAR)""")
    for pid, name in (("11", "A Receiver"), ("12", "B Receiver"), ("99", "Unknown Guy")):
        con.execute("INSERT INTO free_agents VALUES ('espn', ?, ?, 'WR', 'free_agent')", [pid, name])
    for pid, points in ((11, espn_points_for_a), (12, espn_points_for_b)):
        con.execute("INSERT INTO espn_weekly_projections VALUES (?, 2026, 15, ?)", [pid, points])
    con.execute(WAIVER_SQL)
    return {
        r[0]: r[1:] for r in con.execute(
            "SELECT player_name, injury_status, injury_status_source, weekly_points, "
            "weekly_points_source FROM waiver_rankings"
        ).fetchall()
    }


def test_a_free_agent_carries_the_current_weeks_label_and_source():
    got = _waiver()

    assert got["A Receiver"][:2] == ("IR", "espn")
    assert got["B Receiver"][:2] == (None, None)
    assert got["Unknown Guy"][:2] == (None, None)


def test_an_espn_zero_is_not_a_weekly_projection():
    got = _waiver(espn_points_for_b=0.0)

    assert got["B Receiver"][2:] == (None, None)


def test_a_real_espn_number_still_fills_in_where_sleeper_has_none():
    got = _waiver(espn_points_for_a=7.5)

    assert got["A Receiver"][2:] == (7.5, "espn")


def test_a_rostered_player_in_drop_candidates_carries_label_and_source():
    con = _base()
    con.execute("""CREATE TABLE my_roster (league_key VARCHAR, platform_player_id VARCHAR,
        player_name VARCHAR, position VARCHAR)""")
    con.execute("INSERT INTO my_roster VALUES ('espn', '11', 'A Receiver', 'WR')")
    con.execute("INSERT INTO my_roster VALUES ('espn', '12', 'B Receiver', 'WR')")
    con.execute("""CREATE TABLE player_role_trend (player_id VARCHAR, season BIGINT, week BIGINT,
        snap_share_delta DOUBLE, target_share_delta DOUBLE, air_yards_share_delta DOUBLE,
        wopr_delta DOUBLE, carries_share_delta DOUBLE, depth_rank_delta DOUBLE,
        is_starter_delta DOUBLE)""")
    con.execute(DROP_SQL)

    got = {
        r[0]: r[1:] for r in con.execute(
            "SELECT player_name, injury_status, injury_status_source FROM drop_candidates"
        ).fetchall()
    }

    assert got["A Receiver"] == ("IR", "espn")
    assert got["B Receiver"] == (None, None)
