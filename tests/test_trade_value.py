"""Trade value (GOD-9 part ros-rankings, first child of trade-tool epic #113).

`trade_value` is `ros_points` minus the position's replacement level, the level coming from
`points_over_replacement._replacement_levels` fed with ROS points. Fixtures are hand-built; every
expected number was worked out from the frame by hand.

League used throughout: 2 teams, one dedicated slot each at QB/RB/WR/TE, no flex or superflex, so
each position's replacement level is its third-ranked player (two starters filled).
"""

import pandas as pd
import pytest

from src.gold.trade_value import games_for_players, games_remaining, trade_value_frame

_LEAGUE = pd.Series({
    "league_key": "sleeper", "team_count": 2,
    "qb_slots": 1, "rb_slots": 1, "wr_slots": 1, "te_slots": 1,
    "flex_slots": 0, "superflex_slots": 0,
})


def _ros(rows):
    return pd.DataFrame(
        rows, columns=["player_id", "player_name", "position", "ros_points", "games_remaining"],
    )


_POOL = _ros([
    ("q1", "Qb One", "QB", 300.0, 10), ("q2", "Qb Two", "QB", 250.0, 10), ("q3", "Qb Three", "QB", 200.0, 10),
    ("r1", "Rb One", "RB", 220.0, 10), ("r2", "Rb Two", "RB", 210.0, 10), ("r3", "Rb Three", "RB", 180.0, 10),
    ("w1", "Wr One", "WR", 200.0, 10), ("w2", "Wr Two", "WR", 190.0, 10), ("w3", "Wr Three", "WR", 150.0, 10),
    ("t1", "Te One", "TE", 120.0, 10), ("t2", "Te Two", "TE", 100.0, 10), ("t3", "Te Three", "TE", 60.0, 10),
])


def _by_id(frame):
    return frame.set_index("player_id")


# 1. Value is ros_points minus the position's replacement level (QB 200, RB 180, WR 150, TE 60).
def test_value_is_ros_points_over_position_replacement():
    got = _by_id(trade_value_frame(_POOL, _LEAGUE))

    assert got.loc["q1", "trade_value"] == pytest.approx(100.0)
    assert got.loc["r1", "trade_value"] == pytest.approx(40.0)
    assert got.loc["w2", "trade_value"] == pytest.approx(40.0)
    assert got.loc["t1", "trade_value"] == pytest.approx(60.0)
    assert got.loc["q1", "replacement_level_points"] == 200.0


# 2. The first player left off is exactly replacement: zero, not positive.
def test_replacement_player_is_worth_zero():
    got = _by_id(trade_value_frame(_POOL, _LEAGUE))

    assert got.loc["q3", "trade_value"] == 0.0
    assert got.loc["t3", "trade_value"] == 0.0


# 3. Below replacement is negative, not floored: the trade evaluator sums roster values.
def test_below_replacement_is_negative():
    pool = pd.concat([_POOL, _ros([("r4", "Rb Four", "RB", 150.0, 10)])], ignore_index=True)

    assert _by_id(trade_value_frame(pool, _LEAGUE)).loc["r4", "trade_value"] == pytest.approx(-30.0)


# 4. Equal ros_points at different positions get different values (positions are not comparable
#    in raw points): QB q3 and WR w1 both project 200, against levels 200 and 150.
def test_equal_points_differ_across_positions():
    got = _by_id(trade_value_frame(_POOL, _LEAGUE))

    assert got.loc["q3", "ros_points"] == got.loc["w1", "ros_points"] == 200.0
    assert got.loc["q3", "trade_value"] == pytest.approx(0.0)
    assert got.loc["w1", "trade_value"] == pytest.approx(50.0)


# 5. A superflex league pulls leftover quarterbacks into a slot, so the QB replacement level is
#    deeper than in the same league without one. With one superflex slot per team (2 slots) the
#    two best leftover of QB/RB/WR/TE after dedicated slots are q3 (200) and r3 (180) -> QB gets
#    one extra starter, so QB replacement is the 4th QB.
def test_superflex_deepens_quarterback_replacement():
    pool = pd.concat([_POOL, _ros([("q4", "Qb Four", "QB", 120.0, 10)])], ignore_index=True)
    superflex = _LEAGUE.copy()
    superflex["superflex_slots"] = 1

    one_qb = _by_id(trade_value_frame(pool, _LEAGUE))
    sf = _by_id(trade_value_frame(pool, superflex))

    assert one_qb.loc["q1", "replacement_level_points"] == 200.0
    assert sf.loc["q1", "replacement_level_points"] == 120.0
    assert sf.loc["q1", "trade_value"] == pytest.approx(180.0)


# 6. Position rank is within the position by ros_points, 1 = best.
def test_position_rank():
    got = _by_id(trade_value_frame(_POOL, _LEAGUE))

    assert [got.loc[i, "position_rank"] for i in ("q1", "q2", "q3")] == [1, 2, 3]
    assert got.loc["t1", "position_rank"] == 1


# 7. Points per remaining game: ros_points over games left; none left is null, never inf or zero.
def test_points_per_game():
    pool = _ros([
        ("q1", "Qb One", "QB", 300.0, 10), ("q2", "Qb Two", "QB", 250.0, 10), ("q3", "Qb Three", "QB", 200.0, 0),
        ("r1", "Rb One", "RB", 220.0, 11), ("r2", "Rb Two", "RB", 210.0, 11), ("r3", "Rb Three", "RB", 180.0, 11),
        ("w1", "Wr One", "WR", 200.0, 10), ("w2", "Wr Two", "WR", 190.0, 10), ("w3", "Wr Three", "WR", 150.0, 10),
        ("t1", "Te One", "TE", 120.0, 10), ("t2", "Te Two", "TE", 100.0, 10), ("t3", "Te Three", "TE", 60.0, 10),
    ])
    got = _by_id(trade_value_frame(pool, _LEAGUE))

    assert got.loc["q1", "ros_points_per_game"] == pytest.approx(30.0)
    assert got.loc["r1", "ros_points_per_game"] == pytest.approx(20.0)
    assert pd.isna(got.loc["q3", "ros_points_per_game"])


# 8. A player with no ros_points (unprojected) keeps a row with null value and does not move
#    anyone else's replacement level.
def test_unprojected_player_has_null_value_and_moves_nothing():
    pool = pd.concat([_POOL, _ros([("r9", "Rb Nine", "RB", None, 10)])], ignore_index=True)
    got = _by_id(trade_value_frame(pool, _LEAGUE))

    assert pd.isna(got.loc["r9", "trade_value"])
    assert got.loc["r1", "trade_value"] == pytest.approx(40.0)


# games_remaining: each team's games after the last week of its OWN `weekly_stats` rows (capped at
# the as-of week), through week 18 — ros_points nets out a team's played games player by player, so
# a team whose as-of-week game has no stats yet still has it remaining even when another team's game
# that week has already landed (Thursday night's game, on a Sunday-morning build). One
# `game_environment`-shaped row per team per game; a bye is simply no row. This replaces an earlier
# test that stopped at week 17 and started after the as-of week, which undercounted.
_GAMES = pd.DataFrame({
    "team": ["KC", "KC", "KC", "KC", "DEN", "DEN", "DEN", "KC"],
    "week": [3, 4, 5, 18, 3, 4, 5, 19],
})


def _stats(rows):
    return pd.DataFrame(rows, columns=["team", "week"])


def test_team_whose_as_of_week_game_has_stats_loses_it_from_the_count():
    stats = _stats([("KC", 3), ("KC", 4), ("DEN", 3)])  # KC played Thursday week 4, DEN not yet

    got = games_remaining(_GAMES, stats, as_of_week=4)

    assert got["KC"] == 2    # week 5 and week 18; week 19 is a playoff game
    assert got["DEN"] == 2   # week 4 (no stats yet) and week 5


def test_stats_past_the_as_of_week_are_ignored():
    stats = _stats([("KC", 3), ("KC", 5)])

    assert games_remaining(_GAMES, stats, as_of_week=4)["KC"] == 3  # weeks 4, 5, 18


def test_team_with_no_stats_has_every_game_through_18_remaining_and_a_bye_is_no_game():
    got = games_remaining(_GAMES, _stats([]), as_of_week=4)

    assert got["DEN"] == 3   # weeks 3, 4, 5: no row for any other week
    assert got["KC"] == 4    # weeks 3, 4, 5, 18


def test_team_abbreviations_are_normalized_before_matching():
    stats = _stats([("OAK", 3)])  # an old abbreviation for LV
    games = pd.DataFrame({"team": ["LV", "LV"], "week": [3, 4]})

    assert games_remaining(games, stats, as_of_week=4)["LV"] == 1


# A player whose team did not resolve has a null count; a resolved team with none left is 0.
def test_player_without_a_resolved_team_gets_null_games_and_no_games_left_is_zero():
    teams = pd.Series(["KC", None, "NYJ"])

    got = games_for_players(teams, {"KC": 2})

    assert got.iloc[0] == 2
    assert pd.isna(got.iloc[1])
    assert got.iloc[2] == 0


# A league with no projected players (a season mismatch at the rollover) keeps its rows with null
# values instead of raising, so the rest of the build and export still run.
def test_league_with_no_projections_gets_null_values_not_an_error():
    pool = _ros([("r1", "Rb One", "RB", None, 10)])

    got = _by_id(trade_value_frame(pool, _LEAGUE))

    assert pd.isna(got.loc["r1", "trade_value"])
    assert pd.isna(got.loc["r1", "position_rank"])
    assert len(trade_value_frame(_ros([]), _LEAGUE)) == 0
