"""`weekly_projections` team and identity (GOD-54, part current-team).

Test list, agreed before the code:
 1. A player who changed teams midseason carries each week's own Sleeper team, not the preseason
    draft board's.
 2. Sleeper's own spelling of a team (`LAR`) is normalized to the warehouse's (`LA`).
 3. With no team on that week's Sleeper projection the row takes `sleeper_players.team`, and with
    neither it takes the draft board's.
 4. A Sleeper id absent from `draft_board` resolves through the nflverse `ids` crosswalk, with its
    position spelled the way the board spells it (`PK` -> `K`, `PN` -> `P`).
 5. A crosswalk id Sleeper gives no points to adds no row. A crosswalk row for a player the board already carries under another Sleeper id adds no second
    row for that player-week; nor does a sleeper id the crosswalk lists twice.
 6. An id that nothing resolves is reported by name and never becomes a row; defensive players
    and ids with no points are not reported.

Fixtures are hand-written; the shapes (`sleeper_id` a string in Sleeper's tables and a DOUBLE in
`ids`, `PK` for kickers in `ids`) are the ones the real warehouse holds.
"""

import duckdb
import pandas as pd

from src.gold.weekly_projections import (
    _build_sql,
    register_functions,
    report_unresolved,
    unresolved_projections,
)

_SLEEPER_PROJECTION = dict(
    sleeper_id="1", player_name="Player One", position="WR", team="BAL", season="2026",
    week=15, pts_std=9.0, pts_half_ppr=10.0, pts_ppr=11.0, rec=None,
)
_DRAFT_BOARD = dict(
    league_key="sleeper", player_id="00-0000001", player_name="Player One", position="WR",
    team="BAL", sleeper_id="1", espn_id=None,
)
_IDS = dict(
    gsis_id="00-0000002", sleeper_id=2.0, name="Player Two", position="WR", db_season=2026,
    merge_name="playertwo",
)
_SLEEPER_PLAYER = dict(player_id="1", team="BAL")
_FP = dict(player_name="Nobody", player_team_id=None, week=1, rank_ecr=None, pos_rank=None)
_ESPN = dict(espn_id="0", season=2026, week=15, projected_points=None)


_NUMERIC = {"projected_points", "rank_ecr", "rec", "pts_std", "pts_half_ppr", "pts_ppr"}


def _table(con, name, defaults, rows):
    frame = pd.DataFrame([{**defaults, **row} for row in rows], columns=list(defaults))
    # A column with no value anywhere would be typed INTEGER; the warehouse's are text.
    for column in frame.columns[frame.isna().all()]:
        frame[column] = frame[column].astype("float64" if column in _NUMERIC else "string")
    con.register("_src", frame)
    con.execute(f"CREATE TABLE {name} AS SELECT * FROM _src")
    con.unregister("_src")


def _build(sleeper_projections=(), draft_board=(), ids=(), sleeper_players=(), overrides=None):
    con = duckdb.connect()
    register_functions(con)
    _table(con, "sleeper_projections", _SLEEPER_PROJECTION, sleeper_projections)
    _table(con, "draft_board", _DRAFT_BOARD, draft_board)
    _table(con, "ids", _IDS, ids)
    _table(con, "sleeper_players", _SLEEPER_PLAYER, sleeper_players)
    _table(con, "espn_weekly_projections", _ESPN, [])
    con.execute("CREATE TABLE sleeper_nfl_state AS SELECT 15 AS week")
    for table in ("qb", "rb", "wr", "te", "k", "dst"):
        _table(con, f"fantasypros_weekly_rankings_{table}", _FP, [])
    con.execute(_build_sql() if overrides is None else _build_sql(overrides))
    return con


def _rows(con):
    return con.sql(
        "SELECT player_id, week, scoring, team FROM weekly_projections ORDER BY player_id, week, scoring"
    ).df().to_dict("records")


# 1.
def test_a_player_who_changed_teams_carries_each_weeks_own_team():
    con = _build(
        sleeper_projections=[
            {"week": 3, "team": "BAL"},
            {"week": 4, "team": "MIN"},
        ],
        draft_board=[{"team": "BAL"}],
    )

    teams = {(row["week"], row["scoring"]): row["team"] for row in _rows(con)}

    assert teams[(3, "ppr")] == "BAL"
    assert teams[(4, "ppr")] == "MIN"
    assert teams[(4, "half_ppr")] == "MIN"


# 2.
def test_sleepers_spelling_of_a_team_is_normalized():
    con = _build(sleeper_projections=[{"team": "LAR"}], draft_board=[{"team": "BAL"}])

    assert {row["team"] for row in _rows(con)} == {"LA"}


# 3.
def test_team_falls_back_to_sleeper_players_then_the_draft_board():
    con = _build(
        sleeper_projections=[
            {"sleeper_id": "1", "team": None},
            {"sleeper_id": "3", "team": None},
        ],
        draft_board=[
            {"sleeper_id": "1", "player_id": "00-0000001", "team": "BAL"},
            {"sleeper_id": "3", "player_id": "00-0000003", "team": "CHI"},
        ],
        sleeper_players=[{"player_id": "1", "team": "SF"}],
    )

    teams = {row["player_id"]: row["team"] for row in _rows(con)}

    assert teams == {"00-0000001": "SF", "00-0000003": "CHI"}


# 4.
def test_an_id_absent_from_the_draft_board_resolves_through_the_crosswalk():
    con = _build(
        sleeper_projections=[
            {"sleeper_id": "2", "player_name": "Player Two", "position": "K", "team": "NO"},
        ],
        ids=[{"gsis_id": "00-0000002", "sleeper_id": 2.0, "position": "PK"}],
    )

    out = con.sql("SELECT player_id, player_name, position, team FROM weekly_projections").df()

    assert set(out["player_id"]) == {"00-0000002"}
    assert set(out["position"]) == {"K"}
    assert set(out["team"]) == {"NO"}


# 5.
def test_the_crosswalk_adds_no_second_row_for_a_player_the_board_already_has():
    # The board knows gsis 00-0000001 as Sleeper id 1; the crosswalk also lists him under a
    # stale Sleeper id 9 that Sleeper still projects. Id 2 is listed twice in the crosswalk.
    con = _build(
        sleeper_projections=[
            {"sleeper_id": "1"},
            {"sleeper_id": "9"},
            {"sleeper_id": "2", "player_name": "Player Two"},
        ],
        draft_board=[{"sleeper_id": "1"}, {"league_key": "espn", "sleeper_id": "1"}],
        ids=[
            {"gsis_id": "00-0000001", "sleeper_id": 9.0},
            {"gsis_id": "00-0000002", "sleeper_id": 2.0, "db_season": 2025},
            {"gsis_id": "00-0000002", "sleeper_id": 2.0, "db_season": 2026},
        ],
    )

    out = con.sql(
        "SELECT player_id, week, scoring, COUNT(*) n FROM weekly_projections GROUP BY ALL"
    ).df()

    assert set(out["n"]) == {1}
    assert sorted(set(out["player_id"])) == ["00-0000001", "00-0000002"]


# 6.
def test_an_id_nothing_resolves_is_reported_and_not_a_row(capsys):
    con = _build(
        sleeper_projections=[
            {"sleeper_id": "7", "player_name": "Ghost Kicker", "position": "K", "team": "NYG"},
            {"sleeper_id": "8", "player_name": "Some Linebacker", "position": "LB"},
            {"sleeper_id": "10", "player_name": "No Points", "position": "WR",
             "pts_std": None, "pts_half_ppr": None, "pts_ppr": None},
        ],
    )

    report_unresolved(con)
    printed = capsys.readouterr().out

    assert _rows(con) == []
    assert unresolved_projections(con)["sleeper_id"].tolist() == ["7"]
    assert "Ghost Kicker" in printed
    assert "Some Linebacker" not in printed
    assert "No Points" not in printed


def test_a_crosswalk_id_with_no_points_adds_no_empty_row():
    con = _build(
        sleeper_projections=[
            {"sleeper_id": "2", "player_name": "Player Two", "pts_std": None,
             "pts_half_ppr": None, "pts_ppr": None},
        ],
        ids=[{"gsis_id": "00-0000002", "sleeper_id": 2.0}],
    )

    assert _rows(con) == []


def test_the_override_resolves_charlie_smyth_with_no_board_or_crosswalk_row():
    # Smyth: nflverse's `ids` has no Sleeper id for him and the preseason board never priced him.
    con = _build(
        sleeper_projections=[
            {"sleeper_id": "11653", "player_name": "Charlie Smyth", "position": "K", "team": "NO"},
        ],
        ids=[{"gsis_id": "00-0039229", "sleeper_id": None, "name": "Charlie Smyth"}],
    )

    out = con.sql("SELECT player_id, position, team, sleeper_id FROM weekly_projections").df()

    assert set(out["player_id"]) == {"00-0039229"}
    assert set(out["sleeper_id"]) == {"11653"}
    assert set(out["team"]) == {"NO"}


def test_two_sleeper_ids_for_one_unboarded_player_make_one_row_per_week():
    con = _build(
        sleeper_projections=[{"sleeper_id": "2"}, {"sleeper_id": "22"}],
        ids=[
            {"gsis_id": "00-0000002", "sleeper_id": 2.0},
            {"gsis_id": "00-0000002", "sleeper_id": 22.0},
        ],
    )

    out = con.sql(
        "SELECT player_id, week, scoring, COUNT(*) n FROM weekly_projections GROUP BY ALL"
    ).df()

    assert out["n"].tolist() == [1, 1]


def test_duplicate_crosswalk_names_do_not_fan_out_a_fantasypros_rank():
    # Two `ids` rows share a merge_name and position, so a FantasyPros row matches both.
    con = _build(
        sleeper_projections=[{"week": 15}],
        draft_board=[{"player_name": "Player One"}],
        ids=[
            {"gsis_id": "00-0000001", "sleeper_id": None, "merge_name": "player one", "position": "WR"},
            {"gsis_id": "00-0000001", "sleeper_id": None, "merge_name": "player one", "position": "WR",
             "db_season": 2025},
        ],
    )
    con.execute("DELETE FROM fantasypros_weekly_rankings_wr")
    con.execute(
        "INSERT INTO fantasypros_weekly_rankings_wr VALUES ('Player One', 'BAL', 15, 12.0, 'WR5')"
    )
    con.execute("DROP TABLE weekly_projections")
    con.execute(_build_sql())

    out = con.sql("SELECT scoring, COUNT(*) n, MIN(fantasypros_rank_ecr) r FROM weekly_projections GROUP BY 1").df()

    assert out["n"].tolist() == [1, 1] and out["r"].tolist() == [12, 12]


def test_the_build_survives_the_overrides_being_pruned_to_nothing():
    # Intent: the override list is meant to be emptied once the crosswalk catches up.
    con = _build(sleeper_projections=[{}], draft_board=[{}], overrides={})

    assert [row["player_id"] for row in _rows(con)] == ["00-0000001", "00-0000001"]
