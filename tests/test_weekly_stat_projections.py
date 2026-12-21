"""`weekly_stat_projections`: each player's projected stat line for a week, one row per league_key,
with the team's implied total beside it.

Every fixture is a hand-built in-memory stand-in for the tables the SQL reads, per `conftest.py`.
Names and numbers follow the archived 2026 week-1 projections.
"""

import duckdb
import pandas as pd

from src.gold.weekly_stat_projections import _BUILD_SQL
from src.silver.teams import normalize_team


def _con(draft_board, stats, environment, weekly_teams=None) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.create_function("normalize_team", normalize_team, ["VARCHAR"], "VARCHAR")
    con.execute("""
        CREATE TABLE draft_board (league_key VARCHAR, player_id VARCHAR, player_name VARCHAR,
                                  position VARCHAR, team VARCHAR, sleeper_id VARCHAR,
                                  bye_week BIGINT)
    """)
    con.execute("""
        CREATE TABLE weekly_projections (player_id VARCHAR, player_name VARCHAR, position VARCHAR,
                                         team VARCHAR, sleeper_id VARCHAR, season BIGINT,
                                         week BIGINT, scoring VARCHAR)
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
        con.execute("INSERT INTO draft_board VALUES (?, ?, ?, ?, ?, ?, ?)", (*row, None)[:7])
    # One weekly_projections row per player-week and scoring basis, as the real table has. Its
    # team is the week's own; a test overrides it by passing `weekly_teams` {(sleeper_id, week): team}.
    for scoring in ("ppr", "half_ppr"):
        for sleeper_id, player_id, name, position, board_team in {
            (r[5], r[1], r[2], r[3], r[4]) for r in draft_board
        }:
            for stat in stats:
                if stat[0] == sleeper_id:
                    team = (weekly_teams or {}).get((sleeper_id, stat[2]), stat[3])
                    con.execute(
                        "INSERT INTO weekly_projections VALUES (?,?,?,?,?,?,?,?)",
                        [player_id, name, position, normalize_team(team), sleeper_id,
                         int(stat[1]), stat[2], scoring],
                    )
    for row in stats:
        con.execute("INSERT INTO sleeper_projection_stats VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", row)
    for row in environment:
        con.execute("INSERT INTO game_environment VALUES (?, ?, ?, ?)", row)
    con.execute(_BUILD_SQL)
    return con


DARNOLD = ("sea", "00-0034855", "Sam Darnold", "QB", "SEA", "4943", 3)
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


# 9. (GOD-54, current team) A player who moved after the draft shows the team Sleeper projects him
#    for that week, with that team's implied total, not draft_board's preseason team.
def test_team_and_implied_total_follow_the_weeks_own_team():
    moved = ("4943", "2026", 1, "NE", "SEA") + DARNOLD_LINE[5:]
    con = _con(
        [("sleeper", *DARNOLD[1:])], [moved], [(2026, 1, "SEA", 23.25), (2026, 1, "NE", 10.0)],
    )

    [row] = _rows(con)

    assert (row["team"], row["implied_team_total"]) == ("NE", 10.0)


# 10. (GOD-54) A Sleeper id the draft board never mapped still has a row when weekly_projections
#     resolved it, through the weekly table's own player identity.
def test_a_player_only_weekly_projections_resolved_has_a_row():
    other = [("sleeper", "00-1", "On Board", "QB", "SEA", "zzz"),
             ("espn", "00-1", "On Board", "QB", "SEA", "zzz")]
    con = _con(other, [DARNOLD_LINE], [(2026, 1, "SEA", 23.25)])
    con.execute(
        "INSERT INTO weekly_projections VALUES ('00-9', 'Late Add', 'QB', 'SEA', '4943', 2026, 1, 'ppr')"
    )
    con.execute(_BUILD_SQL)

    rows = _rows(con)

    assert [(r["league_key"], r["player_name"]) for r in rows] == [
        ("espn", "Late Add"), ("sleeper", "Late Add"),
    ]


# Bye is the validated bye week (`draft_board.bye_week`, read from a complete schedule), never a
# schedule miss: the team's own bye week is a bye; a week the team has no game in for any other
# reason (Sleeper's empty opponent, a week with no schedule yet) is not.
def test_is_bye_only_in_the_teams_validated_bye_week():
    no_opponent = ("4943", "2026", 2, "SEA", None, 1.0, 2.0, 0.1, 0.0, 0.0, 0.0, 0.0,
                   None, None, None, None, 0.0)
    bye_week = ("4943", "2026", 3, "SEA", None, 1.0, 2.0, 0.1, 0.0, 0.0, 0.0, 0.0,
                None, None, None, None, 0.0)
    unscheduled = ("4943", "2026", 4, "SEA", None, 1.0, 2.0, 0.1, 0.0, 0.0, 0.0, 0.0,
                   None, None, None, None, 0.0)
    con = _con(
        [("sleeper", *DARNOLD[1:])], [no_opponent, bye_week, unscheduled],
        [(2026, 2, "NE", 23.0), (2026, 4, "SEA", 20.0)],
    )

    assert {row["week"]: row["is_bye"] for row in _rows(con)} == {2: False, 3: True, 4: False}


def test_unknown_bye_week_is_not_a_bye():
    unknown_bye = ("sleeper", "00-0034855", "Sam Darnold", "QB", None, "4943", None)
    line = ("4943", "2026", 3, "SEA", None, 1.0, 2.0, 0.1, 0.0, 0.0, 0.0, 0.0,
            None, None, None, None, 0.0)
    con = _con([unknown_bye], [line], [(2026, 3, "NE", 23.0)])

    assert [row["is_bye"] for row in _rows(con)] == [False]


# The bye follows the team the week's projection carries: Darnold is on the board with SEA (bye
# week 5) but a week-3 line says NE, whose bye is week 3, so week 3 is a bye and SEA's week 5 is not.
def test_is_bye_follows_the_team_the_week_carries_not_the_boards():
    board = [("sleeper", "00-0034855", "Sam Darnold", "QB", "SEA", "4943", 5),
             ("sleeper", "00-NE", "A Patriot", "WR", "NE", "9999", 3)]
    line = ("4943", "2026", 3, "NE", None, 1.0, 2.0, 0.1, 0.0, 0.0, 0.0, 0.0,
            None, None, None, None, 0.0)
    con = _con(board, [line], [(2026, 3, "NE", 23.0)], weekly_teams={("4943", 3): "NE"})

    assert [(row["team"], row["is_bye"]) for row in _rows(con)] == [("NE", True)]
