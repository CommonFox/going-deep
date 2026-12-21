"""`weekly_player_context` (#124): one row per (league_key, season, week, player), joining the four
weekly tables this epic (#108) built plus `game_environment`, flat and unblended.

Full test list (see the PR body for the same list with rationale):
 1. A `weekly_projections` row whose `scoring` matches a league's own basis produces exactly one
    `weekly_player_context` row for that league
 2. Two leagues with different scoring bases split a player's two `weekly_projections` rows
    (one `ppr`, one `half_ppr`) one-to-one, so the total row count is 2, not 4
 3. `game_environment`'s `implied_team_total`, `gamescript_lean`, `roof` and `opponent` join onto
    the row via the player's own team, resolved through `draft_board`
 4. `defense_vs_position` joins on the opponent read off `game_environment` crossed with the
    player's own position — a QB and a WR facing the same defense the same week get that
    defense's QB-specific and WR-specific figures, never each other's
 5. `player_role_trend` uses the last earlier game without a league key, so both leagues' rows
    for the same player-week carry identical pregame role figures
 6. `weekly_outcome_rates` joins on (league_key, player_id, season, week), so the two leagues can
    carry different figures for the same player-week
 7. A player with no Sleeper weekly projection (`sleeper_points` null) gets a null
    `weekly_position_rank` and `weekly_position_tier`, rather than displacing the ranks of players
    who do have one
 8. `weekly_position_rank` ranks players within (league_key, season, week, position) by
    `sleeper_points` descending, and a tie shares the lower rank number
 9. `weekly_position_tier` buckets `weekly_position_rank` into groups of the league's own
    `team_count` — a 12-team league's 13th-ranked WR lands in tier 2, the 12th in tier 1
10. A player missing from one of the joined tables (no `defense_vs_position` row yet) still ships
    with every other table's columns intact, rather than being dropped by the join
11. The table's total row count matches `weekly_projections`' own row count exactly — the
    correctness check that would catch a fan-out on the team or position join
13. `weekly_position_rank` is the vendor order; `lineup_position_rank` follows the in-house kicker
    model in a week it covers (null for a kicker the model skipped), else the vendor order
14. `injury_status` joins on (league_key, player_id, season, week)
15. A projection only ESPN has still earns a position rank, on ESPN's number
16. A position the league starts no slot for is left out of that league's rows
17. `game_is_bye` is true only in the team's validated bye week (`draft_board.bye_week`)
12. A DST row (out of scope for `defense_vs_position`/`player_role_trend`/`weekly_outcome_rates`,
    all three scoped to skill positions) still gets its own `game_environment` context from its
    own team's game
14. (GOD-54, current team) A player whose `weekly_projections.team` differs from the preseason
    draft board's gets the new team's opponent, kickoff and implied total
15. With no `weekly_projections.team` the row falls back to the draft board's team
"""

import duckdb
import pandas as pd
import pytest

from src.gold.weekly_player_context import _build_sql

_WP_DEFAULTS = dict(
    player_id="P1", player_name="Player One", position="WR", season=2026, week=3,
    scoring="half_ppr", sleeper_points=10.0, espn_points=None,
    fantasypros_rank_ecr=None, fantasypros_pos_rank=None, num_sources=1,
    points_gap=None, points_gap_pct=None, team=None,
)
_DB_DEFAULTS = dict(
    league_key="sleeper", player_id="P1", team="BAL", scoring="half_ppr", bye_week=None,
)
_LS_DEFAULTS = dict(
    league_key="sleeper", team_count=12, k_slots=1, p_slots=1, dst_slots=1,
)
_PIS_DEFAULTS = dict(
    league_key="sleeper", season=2026, week=3, player_id="P1", injury_status="IR",
    injury_status_source="sleeper",
)
_GE_DEFAULTS = dict(
    season=2026, week=3, team="BAL", opponent="CLE", kickoff=None,
    implied_team_total=None, gamescript_lean=None, roof="outdoors", temp=None, wind=None,
)
_DVP_DEFAULTS = dict(
    league_key="sleeper", season=2026, week=3, defense_team="CLE", position="WR",
    points_allowed_per_game_season_to_date=None, points_allowed_per_game_last3=None,
    points_allowed_per_game_last5=None, games_observed=None,
    league_avg_points_allowed=None, vs_league_avg_ratio=None, vs_league_avg_zscore=None, rank=None,
)
_RT_DEFAULTS = dict(
    player_id="P1", season=2026, week=3, games_observed=None,
    snap_share=None, snap_share_delta=None, target_share=None, target_share_delta=None,
    air_yards_share=None, air_yards_share_delta=None, wopr=None, wopr_delta=None,
    carries_share=None, carries_share_delta=None, depth_rank=None, depth_rank_delta=None,
    is_starter=None, is_starter_delta=None,
)
_OR_DEFAULTS = dict(
    league_key="sleeper", player_id="P1", season=2026, week=3, games_observed=None,
    median=None, floor=None, ceiling=None, ceiling_rate=None, floor_rate=None,
    position_ceiling_threshold=None, position_floor_threshold=None,
)


_KP_DEFAULTS = dict(
    league_key="sleeper", player_id="P1", season=2026, week=3, projected_points=8.0,
)


def _rows(defaults: dict, *overrides: dict) -> list[dict]:
    return [{**defaults, **override} for override in overrides]


def _table(con: duckdb.DuckDBPyConnection, name: str, columns: list[str], rows: list[dict]) -> None:
    data = {column: [row.get(column) for row in rows] for column in columns}
    df = pd.DataFrame(data, columns=columns)
    # Null-only identifiers otherwise get a numeric type unlike the warehouse.
    for column in ("team", "player_id", "opponent"):
        if column in df and df[column].isna().all():
            df[column] = df[column].astype("string")
    con.register("_src", df)
    con.execute(f"CREATE TABLE {name} AS SELECT * FROM _src")
    con.unregister("_src")


def _con(
    weekly_projections: list[dict] = (),
    draft_board: list[dict] = (),
    league_settings: list[dict] = (),
    game_environment: list[dict] = (),
    defense_vs_position: list[dict] = (),
    player_role_trend: list[dict] = (),
    weekly_outcome_rates: list[dict] = (),
    kicker_punter_weekly: list[dict] = (),
    player_injury_status: list[dict] = (),
) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    _table(con, "weekly_projections", list(_WP_DEFAULTS), list(weekly_projections))
    _table(con, "draft_board", list(_DB_DEFAULTS), list(draft_board))
    _table(con, "league_settings", list(_LS_DEFAULTS), list(league_settings))
    _table(con, "game_environment", list(_GE_DEFAULTS), list(game_environment))
    _table(con, "defense_vs_position", list(_DVP_DEFAULTS), list(defense_vs_position))
    _table(con, "player_role_trend", list(_RT_DEFAULTS), list(player_role_trend))
    _table(con, "weekly_outcome_rates", list(_OR_DEFAULTS), list(weekly_outcome_rates))
    _table(con, "kicker_punter_weekly", list(_KP_DEFAULTS), list(kicker_punter_weekly))
    _table(con, "player_injury_status", list(_PIS_DEFAULTS), list(player_injury_status))
    con.execute(_build_sql())
    return con


def _out(con: duckdb.DuckDBPyConnection) -> list[dict]:
    return con.sql("SELECT * FROM weekly_player_context ORDER BY league_key, player_id").df().to_dict(
        "records"
    )


# 1. A weekly_projections row matches the one league whose scoring basis agrees with it.
def test_a_wp_row_produces_exactly_one_row_for_the_matching_league():
    con = _con(
        weekly_projections=_rows(_WP_DEFAULTS, {}),
        draft_board=_rows(_DB_DEFAULTS, {}, {"league_key": "espn", "scoring": "ppr"}),
        league_settings=_rows(_LS_DEFAULTS, {}, {"league_key": "espn", "team_count": 14}),
    )

    out = _out(con)

    assert len(out) == 1
    assert out[0]["league_key"] == "sleeper"


# 2. Two leagues, two scoring bases: the player's two weekly_projections rows split one-to-one.
def test_two_scoring_bases_split_one_to_one_across_leagues():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS, {"scoring": "half_ppr", "sleeper_points": 10.0},
            {"scoring": "ppr", "sleeper_points": 12.0},
        ),
        draft_board=_rows(
            _DB_DEFAULTS, {"scoring": "half_ppr"}, {"league_key": "espn", "scoring": "ppr"},
        ),
        league_settings=_rows(_LS_DEFAULTS, {}, {"league_key": "espn", "team_count": 14}),
    )

    out = _out(con)

    assert len(out) == 2
    by_league = {row["league_key"]: row for row in out}
    assert by_league["sleeper"]["sleeper_points"] == 10.0
    assert by_league["espn"]["sleeper_points"] == 12.0


# 3. game_environment's context columns join on the player's own team.
def test_game_environment_joins_on_the_players_own_team():
    con = _con(
        weekly_projections=_rows(_WP_DEFAULTS, {}),
        draft_board=_rows(_DB_DEFAULTS, {}),
        league_settings=_rows(_LS_DEFAULTS, {}),
        game_environment=_rows(
            _GE_DEFAULTS,
            {"team": "BAL", "opponent": "CLE", "implied_team_total": 24.5,
             "gamescript_lean": "favorite", "roof": "dome"},
        ),
    )

    (row,) = _out(con)

    assert row["game_opponent"] == "CLE"
    assert row["game_implied_team_total"] == 24.5
    assert row["game_gamescript_lean"] == "favorite"
    assert row["game_roof"] == "dome"


# 4. defense_vs_position joins on the opponent (from game_environment) crossed with position, so a
#    QB and a WR facing the same defense get their own position's figure, not each other's.
def test_defense_vs_position_joins_on_opponent_and_the_players_own_position():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS,
            {"player_id": "Q1", "position": "QB"},
            {"player_id": "W1", "position": "WR"},
        ),
        draft_board=_rows(
            _DB_DEFAULTS, {"player_id": "Q1", "team": "BAL"}, {"player_id": "W1", "team": "BAL"},
        ),
        league_settings=_rows(_LS_DEFAULTS, {}),
        game_environment=_rows(_GE_DEFAULTS, {"team": "BAL", "opponent": "CLE"}),
        defense_vs_position=_rows(
            _DVP_DEFAULTS,
            {"position": "QB", "points_allowed_per_game_season_to_date": 20.0},
            {"position": "WR", "points_allowed_per_game_season_to_date": 15.0},
        ),
    )

    out = {row["player_id"]: row for row in _out(con)}

    assert out["Q1"]["dvp_points_allowed_per_game_season_to_date"] == 20.0
    assert out["W1"]["dvp_points_allowed_per_game_season_to_date"] == 15.0


def test_player_role_trend_is_shared_across_leagues():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS, {"scoring": "half_ppr"}, {"scoring": "ppr"},
        ),
        draft_board=_rows(
            _DB_DEFAULTS, {"scoring": "half_ppr"}, {"league_key": "espn", "scoring": "ppr"},
        ),
        league_settings=_rows(_LS_DEFAULTS, {}, {"league_key": "espn", "team_count": 14}),
        game_environment=_rows(_GE_DEFAULTS, {}),
        player_role_trend=_rows(_RT_DEFAULTS, {"week": 2, "snap_share": 0.75}),
    )

    out = _out(con)

    assert len(out) == 2
    assert all(row["role_snap_share"] == 0.75 for row in out)


def test_pregame_role_uses_the_latest_earlier_game_even_when_target_game_was_played():
    con = _con(
        weekly_projections=_rows(_WP_DEFAULTS, {}),
        draft_board=_rows(_DB_DEFAULTS, {}),
        league_settings=_rows(_LS_DEFAULTS, {}),
        game_environment=_rows(_GE_DEFAULTS, {}),
        player_role_trend=_rows(_RT_DEFAULTS, {"week": 1, "snap_share": 0.4},
                                {"week": 2, "snap_share": 0.75},
                                {"week": 3, "snap_share": 0.95}),
    )
    (row,) = _out(con)
    assert row["role_snap_share"] == 0.75


def test_pregame_role_delta_uses_the_last_three_earlier_games():
    con = _con(
        weekly_projections=_rows(_WP_DEFAULTS, {"week": 5}),
        draft_board=_rows(_DB_DEFAULTS, {}),
        league_settings=_rows(_LS_DEFAULTS, {}),
        game_environment=_rows(_GE_DEFAULTS, {"week": 5}),
        player_role_trend=_rows(_RT_DEFAULTS,
            {"week": 1, "snap_share": 0.2}, {"week": 2, "snap_share": 0.4},
            {"week": 3, "snap_share": 0.6}, {"week": 4, "snap_share": 0.8},
            {"week": 5, "snap_share": 0.99}),
    )
    (row,) = _out(con)
    assert row["role_snap_share"] == 0.8
    assert row["role_snap_share_delta"] == pytest.approx(0.1)


def test_bye_has_no_pregame_role():
    con = _con(
        weekly_projections=_rows(_WP_DEFAULTS, {}),
        draft_board=_rows(_DB_DEFAULTS, {}),
        league_settings=_rows(_LS_DEFAULTS, {}),
        player_role_trend=_rows(_RT_DEFAULTS, {"week": 2, "snap_share": 0.75}),
    )
    (row,) = _out(con)
    assert pd.isna(row["role_snap_share"])


def test_opening_week_has_no_pregame_role():
    con = _con(
        weekly_projections=_rows(_WP_DEFAULTS, {"week": 1}),
        draft_board=_rows(_DB_DEFAULTS, {}),
        league_settings=_rows(_LS_DEFAULTS, {}),
        game_environment=_rows(_GE_DEFAULTS, {"week": 1}),
        player_role_trend=_rows(_RT_DEFAULTS, {"week": 1, "snap_share": 0.75}),
    )
    (row,) = _out(con)
    assert pd.isna(row["role_snap_share"])


# 6. weekly_outcome_rates joins per league, so the two leagues can disagree.
def test_weekly_outcome_rates_can_differ_by_league():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS, {"scoring": "half_ppr"}, {"scoring": "ppr"},
        ),
        draft_board=_rows(
            _DB_DEFAULTS, {"scoring": "half_ppr"}, {"league_key": "espn", "scoring": "ppr"},
        ),
        league_settings=_rows(_LS_DEFAULTS, {}, {"league_key": "espn", "team_count": 14}),
        game_environment=_rows(_GE_DEFAULTS, {}),
        weekly_outcome_rates=_rows(
            _OR_DEFAULTS, {"median": 12.0}, {"league_key": "espn", "median": 15.0},
        ),
    )

    out = {row["league_key"]: row for row in _out(con)}

    assert out["sleeper"]["outcome_median"] == 12.0
    assert out["espn"]["outcome_median"] == 15.0


# 7. A missing Sleeper projection gets a null rank/tier without disturbing the real ranks.
def test_a_null_sleeper_points_gets_a_null_rank_and_tier():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS,
            {"player_id": "W1", "sleeper_points": 20.0},
            {"player_id": "W2", "sleeper_points": None},
        ),
        draft_board=_rows(_DB_DEFAULTS, {"player_id": "W1"}, {"player_id": "W2"}),
        league_settings=_rows(_LS_DEFAULTS, {}),
    )

    out = {row["player_id"]: row for row in _out(con)}

    assert out["W1"]["weekly_position_rank"] == 1
    assert pd.isna(out["W2"]["weekly_position_rank"])
    assert pd.isna(out["W2"]["weekly_position_tier"])


# 8. Ranking is within (league_key, season, week, position), by sleeper_points descending, with
#    ties sharing the lower rank number.
def test_weekly_position_rank_orders_by_sleeper_points_with_ties():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS,
            {"player_id": "W1", "sleeper_points": 20.0},
            {"player_id": "W2", "sleeper_points": 15.0},
            {"player_id": "W3", "sleeper_points": 15.0},
        ),
        draft_board=_rows(
            _DB_DEFAULTS, {"player_id": "W1"}, {"player_id": "W2"}, {"player_id": "W3"},
        ),
        league_settings=_rows(_LS_DEFAULTS, {}),
    )

    out = {row["player_id"]: row for row in _out(con)}

    assert out["W1"]["weekly_position_rank"] == 1
    assert out["W2"]["weekly_position_rank"] == 2
    assert out["W3"]["weekly_position_rank"] == 2


# 9. Tier buckets the rank into groups of the league's own team_count.
def test_weekly_position_tier_buckets_by_team_count():
    players = [{"player_id": f"W{i}", "sleeper_points": float(20 - i)} for i in range(13)]
    con = _con(
        weekly_projections=_rows(_WP_DEFAULTS, *players),
        draft_board=_rows(_DB_DEFAULTS, *[{"player_id": p["player_id"]} for p in players]),
        league_settings=_rows(_LS_DEFAULTS, {"team_count": 12}),
    )

    out = {row["player_id"]: row for row in _out(con)}

    assert out["W11"]["weekly_position_rank"] == 12
    assert out["W11"]["weekly_position_tier"] == 1
    assert out["W12"]["weekly_position_rank"] == 13
    assert out["W12"]["weekly_position_tier"] == 2


# 10. A gap in one joined table (no defense_vs_position row) doesn't drop the player or poison the
#     other tables' columns on the same row.
def test_a_missing_join_ships_the_row_with_other_columns_intact():
    con = _con(
        weekly_projections=_rows(_WP_DEFAULTS, {}),
        draft_board=_rows(_DB_DEFAULTS, {}),
        league_settings=_rows(_LS_DEFAULTS, {}),
        game_environment=_rows(_GE_DEFAULTS, {}),
        player_role_trend=_rows(_RT_DEFAULTS, {"week": 2, "snap_share": 0.6}),
        # defense_vs_position left empty: no row anywhere matches.
    )

    (row,) = _out(con)

    assert row["sleeper_points"] == 10.0
    assert row["role_snap_share"] == 0.6
    assert pd.isna(row["dvp_points_allowed_per_game_season_to_date"])


# 11. Total row count matches weekly_projections' own row count exactly.
def test_row_count_reconciles_against_weekly_projections():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS,
            {"player_id": "W1", "scoring": "half_ppr"},
            {"player_id": "W1", "scoring": "ppr"},
            {"player_id": "W2", "scoring": "half_ppr"},
        ),
        draft_board=_rows(
            _DB_DEFAULTS,
            {"player_id": "W1", "scoring": "half_ppr"},
            {"player_id": "W1", "league_key": "espn", "scoring": "ppr"},
            {"player_id": "W2", "scoring": "half_ppr"},
        ),
        league_settings=_rows(_LS_DEFAULTS, {}, {"league_key": "espn", "team_count": 14}),
    )

    (wpc_count,) = con.execute("SELECT COUNT(*) FROM weekly_player_context").fetchone()
    (wp_count,) = con.execute("SELECT COUNT(*) FROM weekly_projections").fetchone()

    assert wpc_count == wp_count == 3


# 12. A DST row still gets its own team's game_environment context, with no coverage from the
#     three tables scoped to skill positions.
def test_a_dst_row_still_gets_game_environment_context():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS, {"player_id": "BAL", "player_name": "Baltimore Ravens", "position": "DST"},
        ),
        draft_board=_rows(_DB_DEFAULTS, {"player_id": "BAL", "team": "BAL"}),
        league_settings=_rows(_LS_DEFAULTS, {}),
        game_environment=_rows(
            _GE_DEFAULTS, {"team": "BAL", "opponent": "CLE", "implied_team_total": 20.0},
        ),
    )

    (row,) = _out(con)

    assert row["game_implied_team_total"] == 20.0
    assert pd.isna(row["dvp_points_allowed_per_game_season_to_date"])
    assert pd.isna(row["role_snap_share"])
    assert pd.isna(row["outcome_median"])


# 13. Two rank bases, one per page (the captain chose "Use vendor projections in Weekly Rankings;
#     keep Lineup's model"): `weekly_position_rank` is always the vendor order (Sleeper, else
#     ESPN), `lineup_position_rank` follows the in-house kicker model in a week it covers. Here
#     Sleeper prefers Boswell and the model prefers Stevens.
@pytest.mark.parametrize("model, lineup_expected", [
    ([{"player_id": "boswell", "projected_points": 7.6},
      {"player_id": "stevens", "projected_points": 8.4}], {"stevens": 1, "boswell": 2}),
    ([], {"boswell": 1, "stevens": 2}),
])
def test_weekly_rank_is_vendor_and_lineup_rank_follows_the_kicker_model(model, lineup_expected):
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS,
            {"player_id": "boswell", "position": "K", "sleeper_points": 9.0},
            {"player_id": "stevens", "position": "K", "sleeper_points": 8.0},
        ),
        draft_board=_rows(_DB_DEFAULTS, {"player_id": "boswell"}, {"player_id": "stevens"}),
        league_settings=_rows(_LS_DEFAULTS, {}),
        kicker_punter_weekly=_rows(_KP_DEFAULTS, *model),
    )
    rows = _out(con)

    assert {r["player_id"]: r["weekly_position_rank"] for r in rows} == {"boswell": 1, "stevens": 2}
    assert {r["player_id"]: r["lineup_position_rank"] for r in rows} == lineup_expected


# 13b. A kicker the model skipped in a week it covers has no Lineup rank (that page leaves him out)
#      but keeps his vendor rank on Weekly Rankings.
def test_a_kicker_the_model_skipped_has_a_weekly_rank_but_no_lineup_rank():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS,
            {"player_id": "boswell", "position": "K", "sleeper_points": 9.0},
            {"player_id": "stevens", "position": "K", "sleeper_points": 8.0},
        ),
        draft_board=_rows(_DB_DEFAULTS, {"player_id": "boswell"}, {"player_id": "stevens"}),
        league_settings=_rows(_LS_DEFAULTS, {}),
        kicker_punter_weekly=_rows(_KP_DEFAULTS, {"player_id": "stevens", "projected_points": 8.4}),
    )
    rows = {r["player_id"]: r for r in _out(con)}

    assert rows["boswell"]["weekly_position_rank"] == 1
    assert pd.isna(rows["boswell"]["lineup_position_rank"])
    assert rows["stevens"]["lineup_position_rank"] == 1
    assert rows["stevens"]["lineup_position_tier"] == 1


_NEW_TEAM_GAME = dict(
    team="MIN", opponent="DET", kickoff="2026-12-20 13:00", implied_team_total=24.5,
)


# 14. Cousins-style move: the draft board still says ATL, Sleeper's week says MIN. Two leagues and
#     two scoring bases still give one row per league, with the new team's game on each.
def test_a_player_who_changed_teams_gets_the_new_teams_game():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS,
            {"team": "MIN", "scoring": "half_ppr"}, {"team": "MIN", "scoring": "ppr"},
        ),
        draft_board=_rows(
            _DB_DEFAULTS, {"team": "ATL"}, {"league_key": "espn", "scoring": "ppr", "team": "ATL"},
        ),
        league_settings=_rows(_LS_DEFAULTS, {}, {"league_key": "espn"}),
        game_environment=_rows(
            _GE_DEFAULTS, {"team": "ATL", "opponent": "TB", "implied_team_total": 17.0},
            _NEW_TEAM_GAME,
        ),
    )

    out = _out(con)

    assert [(r["league_key"], r["team"], r["game_opponent"], r["game_kickoff"],
             r["game_implied_team_total"]) for r in out] == [
        ("espn", "MIN", "DET", "2026-12-20 13:00", 24.5),
        ("sleeper", "MIN", "DET", "2026-12-20 13:00", 24.5),
    ]


# 15.
def test_with_no_weekly_team_the_row_falls_back_to_the_draft_board_team():
    con = _con(
        weekly_projections=_rows(_WP_DEFAULTS, {"team": None}),
        draft_board=_rows(_DB_DEFAULTS, {"team": "BAL"}),
        league_settings=_rows(_LS_DEFAULTS, {}),
        game_environment=_rows(_GE_DEFAULTS, {}),
    )

    (row,) = _out(con)

    assert row["team"] == "BAL"
    assert row["game_opponent"] == "CLE"
# 14. The injury label joins on (league_key, player_id, season, week), so one player carries
#     different labels in different weeks and leagues, and null where nothing is reported.
def test_injury_status_joins_on_league_player_and_week():
    con = _con(
        weekly_projections=_rows(_WP_DEFAULTS, {"week": 3}, {"week": 4}),
        draft_board=_rows(_DB_DEFAULTS, {}),
        league_settings=_rows(_LS_DEFAULTS, {}),
        player_injury_status=_rows(_PIS_DEFAULTS, {"week": 3}),
    )

    got = {r["week"]: (r["injury_status"], r["injury_status_source"]) for r in _out(con)}

    assert got[3] == ("IR", "sleeper")
    assert got[4] == (None, None)


# 15. One rank basis: a player ESPN projects and Sleeper does not has an overall rank on the
#     page, so he also gets a position rank, on ESPN's number.
def test_an_espn_only_projection_still_gets_a_position_rank():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS,
            {"player_id": "P1", "sleeper_points": 10.0},
            {"player_id": "P2", "sleeper_points": None, "espn_points": 12.0},
            {"player_id": "P3", "sleeper_points": None, "espn_points": None},
        ),
        draft_board=_rows(
            _DB_DEFAULTS, {}, {"player_id": "P2"}, {"player_id": "P3"},
        ),
        league_settings=_rows(_LS_DEFAULTS, {}),
    )

    ranks = {r["player_id"]: r["weekly_position_rank"] for r in _out(con)}

    assert ranks["P2"] == 1
    assert ranks["P1"] == 2
    assert pd.isna(ranks["P3"])


# 16. A position the league does not start is not in that league's rows: no punters in the Sleeper
#     league (p_slots 0), but the ESPN league (p_slots 1) keeps its own.
def test_a_position_the_league_does_not_start_is_hidden():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS,
            {"player_id": "PUNT", "position": "P", "scoring": "half_ppr"},
            {"player_id": "PUNT", "position": "P", "scoring": "ppr"},
        ),
        draft_board=_rows(
            _DB_DEFAULTS,
            {"player_id": "PUNT", "scoring": "half_ppr"},
            {"league_key": "espn", "player_id": "PUNT", "scoring": "ppr"},
        ),
        league_settings=_rows(
            _LS_DEFAULTS, {"p_slots": 0}, {"league_key": "espn", "p_slots": 1},
        ),
    )

    assert [(r["league_key"], r["position"]) for r in _out(con)] == [("espn", "P")]


# 17. `game_is_bye` is the warehouse's validated bye week (`draft_board.bye_week`, read from a
#     complete schedule), never a missing schedule row: a player whose team is unknown or absent
#     from game_environment is not a bye, and a week with no schedule is only a bye when it is his
#     team's bye week. The bye is looked up by the row's team (P4 shares BAL with P1 and carries no
#     bye of its own), so a team rule that changes which team a row carries moves the bye with it.
def test_game_is_bye_is_the_teams_validated_bye_week_only():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS,
            {"player_id": "P1", "week": 3}, {"player_id": "P1", "week": 4},
            {"player_id": "P2", "week": 4}, {"player_id": "P3", "week": 4},
            {"player_id": "P4", "week": 4},
        ),
        draft_board=_rows(
            _DB_DEFAULTS,
            {"bye_week": 4},
            {"player_id": "P2", "team": "XXX", "bye_week": 9},
            {"player_id": "P3", "team": None, "bye_week": None},
            {"player_id": "P4", "team": "BAL", "bye_week": None},
        ),
        league_settings=_rows(_LS_DEFAULTS, {}),
        game_environment=_rows(
            _GE_DEFAULTS,
            {"week": 3, "team": "BAL", "opponent": "CLE"},
            {"week": 4, "team": "CLE", "opponent": "PIT"},
        ),
    )

    got = {(r["player_id"], r["week"]): r["game_is_bye"] for r in _out(con)}

    assert got == {("P1", 3): False, ("P1", 4): True, ("P2", 4): False, ("P3", 4): False,
                   ("P4", 4): True}


# 18. The bye follows the team the week's projection carries, not the board's preseason team: P1 is
#     on the board with BAL (bye week 4) but moved to CLE (bye week 9), so week 4 is no bye for him
#     and week 9 is. Captain's choice on the bye-label review.
def test_game_is_bye_follows_the_team_a_player_is_on_that_week():
    con = _con(
        weekly_projections=_rows(
            _WP_DEFAULTS,
            {"player_id": "P1", "week": 4, "team": "CLE"},
            {"player_id": "P1", "week": 9, "team": "CLE"},
        ),
        draft_board=_rows(
            _DB_DEFAULTS,
            {"bye_week": 4},
            {"player_id": "P5", "team": "CLE", "bye_week": 9},
        ),
        league_settings=_rows(_LS_DEFAULTS, {}),
        game_environment=_rows(_GE_DEFAULTS, {"week": 5, "team": "CLE", "opponent": "PIT"}),
    )

    got = {(r["player_id"], r["week"]): (r["team"], r["game_is_bye"]) for r in _out(con)}

    assert got == {("P1", 4): ("CLE", False), ("P1", 9): ("CLE", True)}
