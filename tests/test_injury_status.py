"""`player_injury_status`: one injury label per (league, season, week, player), from Sleeper's own
`sleeper_players` status, ESPN's roster status, or the nflverse weekly report as the fallback.

Intent (the captain's words for this part): carry Sleeper's status and ESPN's injury status, with
nflverse as the fallback, so a blank says why. Every fixture is a hand-built in-memory stand-in for
the tables the SQL reads (`conftest.py`), with real column types: `ids` carries platform ids as
doubles, `draft_board` as text.

Cases:
 1. A Sleeper IR status reaches the Sleeper league as `IR`, sourced `sleeper`, for the current week
    and every later week through 17 — and for no earlier week.
 2. Each league reads its own platform first: Sleeper's `Out` and ESPN's `QUESTIONABLE` for one
    player give the Sleeper league `Out` and the ESPN league `Questionable`.
 3. A player only the other platform reports still gets that report in either league.
 4. With neither platform reporting, the nflverse report for the current week fills in, sourced
    `nflverse`.
 5. ESPN's `ACTIVE` and Sleeper's `NA` are not statuses: they never mask a real report.
 6. Spellings collapse to one set: INJURY_RESERVE -> IR, SUSPENSION and Sus -> Suspended, COV -> Out.
 7. A past week reads that week's own nflverse report, the latest `date_modified` winning.
 8. A Sleeper player with no `draft_board` row resolves through `sleeper_players.gsis_id`, then
    through the `ids` crosswalk; one resolving nowhere has no row.
"""

import duckdb

from src.gold.injury_status import _build_sql


def _table(con, name, columns, rows):
    """`columns` is `(name, duckdb type)` pairs, so an empty table keeps the real column types."""
    names = ", ".join(f'"{column}" {kind}' for column, kind in columns)
    con.execute(f"CREATE TABLE {name} ({names})")
    for row in rows:
        con.execute(f"INSERT INTO {name} VALUES ({', '.join('?' for _ in columns)})", list(row))


def _con(sleeper=(), espn=(), nflverse=(), board=(), ids=(), current=(2026, 15)):
    con = duckdb.connect()
    _table(con, "sleeper_nfl_state", [("season", "VARCHAR"), ("week", "BIGINT")],
           [(str(current[0]), current[1])])
    _table(con, "league_settings", [("league_key", "VARCHAR")], [("sleeper",), ("espn",)])
    _table(con, "sleeper_players",
           [("player_id", "VARCHAR"), ("gsis_id", "VARCHAR"), ("injury_status", "VARCHAR")], sleeper)
    _table(con, "espn_player_ownership",
           [("id", "BIGINT"), ("player.injuryStatus", "VARCHAR")], espn)
    _table(con, "injuries",
           [("season", "DOUBLE"), ("week", "DOUBLE"), ("gsis_id", "VARCHAR"),
            ("report_status", "VARCHAR"), ("date_modified", "VARCHAR")], nflverse)
    _table(con, "draft_board",
           [("league_key", "VARCHAR"), ("player_id", "VARCHAR"), ("sleeper_id", "VARCHAR"),
            ("espn_id", "VARCHAR")], board)
    _table(con, "ids",
           [("gsis_id", "VARCHAR"), ("sleeper_id", "DOUBLE"), ("espn_id", "DOUBLE")], ids)
    con.execute(_build_sql())
    return con


def _status(con, league, player, week=15):
    rows = con.execute(
        "SELECT injury_status, injury_status_source FROM player_injury_status "
        "WHERE league_key = ? AND player_id = ? AND week = ?", [league, player, week],
    ).fetchall()
    return rows[0] if rows else None


ADAMS = ("00-0027942", "4034")  # (gsis, sleeper id)
BOARD = [
    ("sleeper", "00-0027942", "4034", "1111"),
    ("espn", "00-0027942", "4034", "1111"),
]


# 1. Sleeper's IR reaches the Sleeper league for the current week through week 17, never earlier.
def test_sleeper_ir_covers_the_current_week_through_week_17_and_nothing_before():
    con = _con(sleeper=[("4034", "00-0027942", "IR")], board=BOARD)

    assert _status(con, "sleeper", "00-0027942", 15) == ("IR", "sleeper")
    assert _status(con, "sleeper", "00-0027942", 17) == ("IR", "sleeper")
    assert _status(con, "sleeper", "00-0027942", 14) is None
    assert _status(con, "sleeper", "00-0027942", 18) is None


# 1b. The label is a badge for every week it covers, but only the current week (and any earlier
#     week's own report) is a report for that week: a carried-forward label is `reported` false, so
#     scoring cannot treat a week-15 Out as news about week 16.
def test_only_the_current_week_is_reported_not_the_weeks_it_is_carried_to():
    con = _con(sleeper=[("4034", "00-0027942", "IR")], board=BOARD)

    got = dict(con.execute(
        "SELECT week, reported FROM player_injury_status WHERE league_key = 'sleeper'"
    ).fetchall())

    assert got == {15: True, 16: False, 17: False}


# 2. Each league reads its own platform first.
def test_each_league_prefers_its_own_platform():
    con = _con(
        sleeper=[("4034", None, "Out")], espn=[(1111, "QUESTIONABLE")], board=BOARD,
    )

    assert _status(con, "sleeper", "00-0027942") == ("Out", "sleeper")
    assert _status(con, "espn", "00-0027942") == ("Questionable", "espn")


# 3. A report only the other platform has still reaches both leagues.
def test_the_other_platforms_report_fills_in_when_a_league_has_none():
    con = _con(espn=[(1111, "OUT")], board=BOARD)

    assert _status(con, "sleeper", "00-0027942") == ("Out", "espn")
    assert _status(con, "espn", "00-0027942") == ("Out", "espn")


# 4. The nflverse report for the current week is the last resort.
def test_nflverse_is_the_fallback_for_the_current_week():
    con = _con(
        nflverse=[(2026, 15, "00-0027942", "Doubtful", "2026-12-17T20:00:00Z")], board=BOARD,
    )

    assert _status(con, "sleeper", "00-0027942") == ("Doubtful", "nflverse")
    assert _status(con, "espn", "00-0027942") == ("Doubtful", "nflverse")


# 5. A healthy label on one platform does not hide a real report on the other, or the fallback.
def test_active_and_na_are_not_statuses():
    con = _con(
        sleeper=[("4034", None, "Out")], espn=[(1111, "ACTIVE")],
        nflverse=[(2026, 15, "00-0099999", "Questionable", "2026-12-17T20:00:00Z")],
        board=BOARD + [("espn", "00-0099999", "7", "2222")],
    )

    assert _status(con, "espn", "00-0027942") == ("Out", "sleeper")
    con = _con(
        sleeper=[("7", None, "NA")], nflverse=[(2026, 15, "00-0099999", "Questionable", "x")],
        board=[("sleeper", "00-0099999", "7", None)],
    )
    assert _status(con, "sleeper", "00-0099999") == ("Questionable", "nflverse")


# 6. Platform spellings collapse into one set of labels.
def test_spellings_collapse_to_one_set():
    con = _con(
        sleeper=[("1", "g1", "Sus"), ("2", "g2", "COV"), ("3", "g3", "PUP")],
        espn=[(40, "INJURY_RESERVE"), (50, "SUSPENSION")],
        board=[
            ("sleeper", "g1", "1", None), ("sleeper", "g2", "2", None), ("sleeper", "g3", "3", None),
            ("espn", "g4", None, "40"), ("espn", "g5", None, "50"),
        ],
    )

    assert _status(con, "sleeper", "g1")[0] == "Suspended"
    assert _status(con, "sleeper", "g2")[0] == "Out"
    assert _status(con, "sleeper", "g3")[0] == "PUP"
    assert _status(con, "espn", "g4")[0] == "IR"
    assert _status(con, "espn", "g5")[0] == "Suspended"


# 7. A past week reads its own nflverse report; the latest report that week wins.
def test_a_past_week_reads_its_own_report_latest_first():
    con = _con(
        nflverse=[
            (2026, 12, "g1", "Questionable", "2026-11-25T20:00:00Z"),
            (2026, 12, "g1", "Out", "2026-11-27T20:00:00Z"),
            (2026, 13, "g1", "Doubtful", "2026-12-04T20:00:00Z"),
        ],
        board=[("sleeper", "g1", "1", None)],
    )

    assert _status(con, "sleeper", "g1", 12) == ("Out", "nflverse")
    assert _status(con, "sleeper", "g1", 13) == ("Doubtful", "nflverse")
    assert _status(con, "sleeper", "g1", 14) is None


# 8. Identity: draft_board, then the player's own gsis_id, then the ids crosswalk.
def test_sleeper_players_resolve_through_board_then_gsis_then_ids():
    con = _con(
        sleeper=[
            ("1", None, "Out"), ("2", "g-own", "IR"), ("3", None, "Doubtful"),
            ("4", None, "Out"),
        ],
        board=[("sleeper", "g-board", "1", None)],
        ids=[("g-ids", 3.0, None)],
    )

    assert _status(con, "sleeper", "g-board") == ("Out", "sleeper")
    assert _status(con, "sleeper", "g-own") == ("IR", "sleeper")
    assert _status(con, "sleeper", "g-ids") == ("Doubtful", "sleeper")
    assert con.execute("SELECT COUNT(DISTINCT player_id) FROM player_injury_status").fetchone() == (3,)
