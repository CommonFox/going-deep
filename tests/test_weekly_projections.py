"""`weekly_projections`: how many sources priced a player-week, and whether they disagree.

Intent (the captain's words for this part): ESPN's 0 is missing, not a source — it does not count
toward `num_sources` or make a source gap (Quinn Ewers at 12.29 read a false gap).

Cases:
 1. An ESPN 0 beside a Sleeper number: `espn_points` is null, `num_sources` is 1, there is no gap.
 2. A real ESPN number beside a Sleeper number still counts: `num_sources` 2, a gap of the
    difference — the fix must not swallow a genuine disagreement.
 3. An ESPN 0 with no Sleeper number: `num_sources` 0, so a row nobody priced says so.
"""

import duckdb

from src.gold.weekly_projections import _build_sql
from src.silver.players import merge_name
from src.silver.teams import normalize_team


def _con(sleeper_points, espn_points) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.create_function("to_merge_name", merge_name, ["VARCHAR"], "VARCHAR")
    con.create_function("normalize_team", normalize_team, ["VARCHAR"], "VARCHAR")
    con.execute("CREATE TABLE sleeper_nfl_state (week BIGINT)")
    con.execute("INSERT INTO sleeper_nfl_state VALUES (15)")
    con.execute("""CREATE TABLE draft_board (player_id VARCHAR, player_name VARCHAR,
        position VARCHAR, team VARCHAR, sleeper_id VARCHAR, espn_id VARCHAR)""")
    con.execute("INSERT INTO draft_board VALUES ('00-EWERS', 'Quinn Ewers', 'QB', 'MIA', '9001', '4567')")
    con.execute("CREATE TABLE ids (gsis_id VARCHAR, sleeper_id VARCHAR, name VARCHAR, merge_name VARCHAR, position VARCHAR, db_season BIGINT)")
    for table in ("qb", "rb", "wr", "te", "k", "dst"):
        con.execute(f"""CREATE TABLE fantasypros_weekly_rankings_{table} (player_name VARCHAR,
            player_team_id VARCHAR, week BIGINT, rank_ecr BIGINT, pos_rank VARCHAR)""")
    con.execute("""CREATE TABLE sleeper_projections (sleeper_id VARCHAR, season VARCHAR,
        week BIGINT, team VARCHAR, position VARCHAR, pts_ppr DOUBLE, pts_half_ppr DOUBLE)""")
    con.execute("CREATE TABLE sleeper_players (player_id VARCHAR, team VARCHAR)")
    con.execute("INSERT INTO sleeper_projections VALUES ('9001', '2026', 15, 'MIA', 'QB', ?, ?)",
                [sleeper_points, sleeper_points])
    con.execute("""CREATE TABLE espn_weekly_projections (espn_id BIGINT, position VARCHAR,
        season BIGINT, week BIGINT, projected_points DOUBLE)""")
    con.execute("INSERT INTO espn_weekly_projections VALUES (4567, 'QB', 2026, 15, ?)", [espn_points])
    con.execute(_build_sql())
    return con


def _row(con):
    return con.execute(
        "SELECT sleeper_points, espn_points, num_sources, points_gap FROM weekly_projections "
        "WHERE scoring = 'ppr'"
    ).fetchall()[0]


def test_an_espn_zero_is_not_a_source_and_makes_no_gap():
    assert _row(_con(12.29, 0.0)) == (12.29, None, 1, None)


def test_a_real_espn_number_still_counts_and_gaps():
    sleeper, espn, sources, gap = _row(_con(12.29, 10.0))
    assert (sleeper, espn, sources) == (12.29, 10.0, 2)
    assert abs(gap - 2.29) < 1e-9


def test_an_espn_zero_with_no_sleeper_number_leaves_no_source():
    assert _row(_con(None, 0.0)) == (None, None, 0, None)
