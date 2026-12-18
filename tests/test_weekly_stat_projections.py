"""`weekly_stat_projections`: each player's projected stat line for a week, one row per league_key,
with the team's implied total beside it.

Every fixture is a hand-built in-memory stand-in for the tables the SQL reads, per `conftest.py`.
Names and numbers follow the archived 2026 week-1 projections.
"""

import duckdb
import pandas as pd

from src.gold.weekly_stat_projections import _BUILD_SQL
from src.silver.teams import normalize_team


def _con(draft_board, stats, environment) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.create_function("normalize_team", normalize_team, ["VARCHAR"], "VARCHAR")
    con.execute("""
        CREATE TABLE draft_board (league_key VARCHAR, player_id VARCHAR, player_name VARCHAR,
                                  position VARCHAR, team VARCHAR, sleeper_id VARCHAR)
    """)
    con.execute("""
        CREATE TABLE sleeper_projection_stats (
            sleeper_id VARCHAR, season VARCHAR, week BIGINT, team VARCHAR, opponent VARCHAR,
            pass_att DOUBLE, pass_yd DOUBLE, pass_td DOUBLE, pass_int DOUBLE,
            rush_att DOUBLE, rush_yd DOUBLE, rush_td DOUBLE,
            rec_tgt DOUBLE, rec DOUBLE, rec_yd DOUBLE, rec_td DOUBLE, fum_lost DOUBLE
        )
    """)
    con.execute("""
        CREATE TABLE game_environment (season BIGINT, week BIGINT, team VARCHAR,
                                       implied_team_total DOUBLE)
    """)
    for row in draft_board:
        con.execute("INSERT INTO draft_board VALUES (?, ?, ?, ?, ?, ?)", row)
    for row in stats:
        con.execute("INSERT INTO sleeper_projection_stats VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", row)
    for row in environment:
        con.execute("INSERT INTO game_environment VALUES (?, ?, ?, ?)", row)
    con.execute(_BUILD_SQL)
    return con


DARNOLD = ("sea", "00-0034855", "Sam Darnold", "QB", "SEA", "4943")
DARNOLD_LINE = ("4943", "2026", 1, "SEA", "NE", 32.56, 243.94, 1.71, 0.9, 2.92, 9.79, 0.1,
                None, None, None, None, 0.19)


def _rows(con):
    return con.execute(
        "SELECT * FROM weekly_stat_projections ORDER BY league_key, player_id, week"
    ).fetchdf().to_dict(orient="records")


# 1. The normal case: identity from draft_board, the stat line as projected, and the team's
#    implied total from game_environment on (season, week, team).
def test_one_row_carries_identity_stat_line_and_implied_total():
    con = _con([("sleeper", *DARNOLD[1:])], [DARNOLD_LINE], [(2026, 1, "SEA", 23.25)])

    [row] = _rows(con)

    assert (row["league_key"], row["player_name"], row["position"], row["team"]) == (
        "sleeper", "Sam Darnold", "QB", "SEA")
    assert (row["season"], row["week"], row["opponent"]) == (2026, 1, "NE")
    assert (row["pass_att"], row["pass_yd"], row["rush_att"], row["fum_lost"]) == (
        32.56, 243.94, 2.92, 0.19)
    assert row["implied_team_total"] == 23.25


# 2. A player both leagues carry gets one row per league_key, so the export can partition by it.
def test_one_row_per_league_for_a_shared_player():
    board = [("sleeper", *DARNOLD[1:]), ("espn", *DARNOLD[1:])]
    con = _con(board, [DARNOLD_LINE], [(2026, 1, "SEA", 23.25)])

    assert [row["league_key"] for row in _rows(con)] == ["espn", "sleeper"]


# 3. Only the positions with a passing/rushing/receiving line: a kicker's or defense's stats are
#    other columns this page does not show.
def test_kickers_and_defenses_are_left_out():
    board = [("sleeper", "00-1", "A Kicker", "K", "SEA", "k1"), ("sleeper", "SEA", "Seattle", "DST", "SEA", "SEA")]
    stats = [("k1", "2026", 1, "SEA", "NE") + (None,) * 12, ("SEA", "2026", 1, "SEA", "NE") + (1.0,) * 12]
    con = _con(board, stats, [])

    assert _rows(con) == []


# 4. A player Sleeper listed with no stat line at all (about 40% of player-weeks) has no row.
def test_a_player_with_no_stat_line_has_no_row():
    empty = ("4943", "2026", 1, "SEA", "NE") + (None,) * 12
    con = _con([("sleeper", *DARNOLD[1:])], [empty], [(2026, 1, "SEA", 23.25)])

    assert _rows(con) == []


# 5. No game_environment row (no betting line yet for a later week) keeps the player with a null
#    implied total, rather than dropping the stat line or inventing a total.
def test_missing_implied_total_stays_null():
    con = _con([("sleeper", *DARNOLD[1:])], [DARNOLD_LINE], [])

    [row] = _rows(con)

    assert pd.isna(row["implied_team_total"])  # fetchdf renders SQL NULL as NaN
    assert row["pass_att"] == 32.56


# 6. A Sleeper id no draft_board row resolves has no home here, the same tradeoff
#    weekly_projections makes.
def test_unresolved_sleeper_id_is_dropped():
    con = _con([("sleeper", "00-9", "Someone Else", "QB", "SEA", "9999")], [DARNOLD_LINE], [])

    assert _rows(con) == []


# 7. The implied total is that week's own: another week's game does not leak in.
def test_implied_total_is_matched_on_week():
    env = [(2026, 2, "SEA", 30.0), (2026, 1, "SEA", 23.25)]
    con = _con([("sleeper", *DARNOLD[1:])], [DARNOLD_LINE], env)

    [row] = _rows(con)

    assert row["implied_team_total"] == 23.25


# 8. Sleeper spells the Rams LAR while draft_board (and so Team and the implied-total join) says
#    LA: the opponent column uses the same code, so a Rams opponent reads LA beside a Rams team.
def test_opponent_uses_the_same_team_codes_as_team():
    rams_opponent = ("4943", "2026", 1, "SEA", "LAR") + DARNOLD_LINE[5:]
    con = _con([("sleeper", *DARNOLD[1:])], [rams_opponent], [])

    [row] = _rows(con)

    assert row["opponent"] == "LA"


# 9. The row's team and implied total come from draft_board's team (the season's most common
#    roster team, the same source Weekly Rankings uses), not the team Sleeper's projection row
#    names, which for a mid-season trade can differ in either direction.
def test_team_and_implied_total_follow_draft_board_team():
    sleeper_team = ("4943", "2026", 1, "OLD", "NE") + DARNOLD_LINE[5:]
    con = _con([("sleeper", *DARNOLD[1:])], [sleeper_team], [(2026, 1, "SEA", 23.25), (2026, 1, "OLD", 10.0)])

    [row] = _rows(con)

    assert (row["team"], row["implied_team_total"]) == ("SEA", 23.25)
