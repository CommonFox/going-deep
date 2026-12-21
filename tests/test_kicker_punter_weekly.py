"""The weekly kicker/punter projection: ranked on the Vegas line, lowered for a cold outdoor game,
and blind to the player's recent form. That is the stated intent these cases pin down.
"""

import pandas as pd
import pytest

from src.gold.kicker_punter_weekly import (
    add_cold,
    apply_forecasts,
    current_specialists,
    resolve_week_teams,
    kicker_points,
    walk_forward,
)

# ESPN's real kicker settings (statIds 80/77/198/201/85/86; no missed-PAT item).
ESPN = pd.Series({
    "k_fg_0_39_pts": 3.0, "k_fg_40_49_pts": 4.0, "k_fg_50_59_pts": 5.0, "k_fg_60_pts": 6.0,
    "k_fg_miss_pts": -1.0, "k_pat_pts": 1.0, "k_pat_miss_pts": 0.0,
})
# The Sleeper league differs only in charging for a missed extra point (`xpmiss`).
SLEEPER = pd.concat([ESPN.drop("k_pat_miss_pts"), pd.Series({"k_pat_miss_pts": -1.0})])


def kick_line(**made) -> pd.DataFrame:
    columns = ["fg_made_0_19", "fg_made_20_29", "fg_made_30_39", "fg_made_40_49", "fg_made_50_59",
               "fg_made_60_", "fg_missed", "fg_blocked", "pat_made", "pat_missed"]
    return pd.DataFrame([{column: made.get(column, 0) for column in columns}])


def test_field_goals_score_by_distance_and_a_miss_costs_a_point():
    line = kick_line(fg_made_30_39=1, fg_made_40_49=1, fg_made_50_59=1, fg_missed=1, pat_made=2)
    # 3 + 4 + 5 - 1 + 2
    assert kicker_points(line, ESPN).tolist() == [13.0]


def test_missed_extra_point_costs_only_in_the_league_that_scores_it():
    line = kick_line(pat_made=3, pat_missed=1)
    assert kicker_points(line, ESPN).tolist() == [3.0]
    assert kicker_points(line, SLEEPER).tolist() == [2.0]


@pytest.mark.parametrize("roof, temp, cold", [
    ("outdoors", 39.0, 1),
    ("outdoors", 40.0, 0),
    ("open", 25.0, 1),
    ("dome", 10.0, 0),
    ("closed", 10.0, 0),
    (None, 10.0, 0),
    ("outdoors", None, 0),
])
def test_cold_means_under_40_degrees_with_the_weather_getting_in(roof, temp, cold):
    games = pd.DataFrame([{"roof": roof, "temp": temp}])
    assert add_cold(games)["cold"].tolist() == [cold]


def test_forecast_fills_an_unplayed_game_and_never_overwrites_an_observed_temperature():
    games = pd.DataFrame([
        {"game_id": "2026_15_PIT_BAL", "kickoff": "2026-12-20 13:00", "roof": "outdoors", "temp": None},
        {"game_id": "2026_14_BAL_PIT", "kickoff": "2026-12-13 13:00", "roof": "outdoors", "temp": 51.0},
    ])
    forecasts = pd.DataFrame([
        {"game_id": "2026_15_PIT_BAL", "kickoff": "2026-12-20 13:00", "temp": 33.5},
        {"game_id": "2026_14_BAL_PIT", "kickoff": "2026-12-13 13:00", "temp": 20.0},
    ])
    assert apply_forecasts(games, forecasts)["temp"].tolist() == [33.5, 51.0]


def test_forecast_rejects_rescheduled_and_closed_roof_games():
    games = pd.DataFrame([
        {"game_id": "2026_15_PIT_BAL", "kickoff": "2026-12-20 13:00", "roof": "outdoors", "temp": None},
        {"game_id": "2026_15_ARI_NO", "kickoff": "2026-12-20 13:00", "roof": "dome", "temp": None},
    ])
    forecasts = pd.DataFrame([
        {"game_id": "2026_15_PIT_BAL", "kickoff": "2026-12-20 16:00", "temp": 20.0},
        {"game_id": "2026_15_ARI_NO", "kickoff": "2026-12-20 13:00", "temp": 20.0},
    ])
    assert apply_forecasts(games, forecasts)["temp"].isna().all()


def history() -> pd.DataFrame:
    """Past kicker games in which points rise with the implied total and fall in the cold."""
    rows = []
    for week, (total, points) in enumerate([(17.0, 6.0), (21.0, 7.0), (25.0, 8.0), (29.0, 9.0)], 1):
        rows.append({"season": 2025, "week": week, "implied_team_total": total,
                     "total_line": 44.0, "cold": 0, "points": points})
        rows.append({"season": 2025, "week": week, "implied_team_total": total,
                     "total_line": 44.0, "cold": 1, "points": points - 1})
    return pd.DataFrame(rows)


def upcoming(*rows) -> pd.DataFrame:
    base = {"season": 2026, "week": 15, "total_line": 44.0, "cold": 0}
    return pd.DataFrame([{**base, **row} for row in rows])


def test_kicker_with_the_higher_implied_total_is_projected_higher():
    games = upcoming({"team": "CIN", "implied_team_total": 29.5},
                     {"team": "WAS", "implied_team_total": 23.5})
    out = walk_forward(history(), games, ["implied_team_total", "cold"]).set_index("team")
    # The history is exactly 6.0 at 17 and +1 per 4 points of implied total.
    assert out.loc["CIN", "projected_points"] == pytest.approx(9.125)
    assert out.loc["WAS", "projected_points"] == pytest.approx(7.625)


def test_cold_game_is_projected_lower():
    games = upcoming({"team": "PIT", "implied_team_total": 21.0},
                     {"team": "BAL", "implied_team_total": 21.0, "cold": 1})
    out = walk_forward(history(), games, ["implied_team_total", "cold"]).set_index("team")
    assert out.loc["PIT", "projected_points"] - out.loc["BAL", "projected_points"] == pytest.approx(1.0)


def test_a_weeks_own_and_later_results_never_reach_its_projection():
    games = upcoming({"team": "CIN", "implied_team_total": 29.0})
    same_week = history().assign(season=2026, week=15, points=40.0)
    later = history().assign(season=2026, week=16, points=40.0)
    out = walk_forward(pd.concat([history(), same_week, later]), games,
                       ["implied_team_total", "cold"])
    assert out["projected_points"].tolist() == pytest.approx([9.0])


def test_no_projection_without_a_betting_line():
    games = upcoming({"team": "CIN", "implied_team_total": None})
    assert walk_forward(history(), games, ["implied_team_total", "cold"]).empty


def rosters(*rows) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["week", "team", "position", "status", "player_id", "player_name"])


def test_only_the_active_kickers_and_punters_of_that_week_are_projected():
    frame = rosters(
        (15, "BAL", "K", "RES", "00-0039000", "Tyler Loop"),
        (15, "BAL", "K", "ACT", "00-0036000", "Riley Patterson"),
        (15, "SEA", "P", "ACT", "00-0034160", "Michael Dickson"),
        (15, "SEA", "WR", "ACT", "00-0039999", "A Receiver"),
    )
    assert current_specialists(frame, 15)["player_name"].tolist() == [
        "Riley Patterson", "Michael Dickson",
    ]


def test_a_week_with_no_roster_yet_uses_the_latest_one():
    frame = rosters(
        (14, "WAS", "K", "ACT", "00-0000001", "Old Kicker"),
        (15, "WAS", "K", "ACT", "00-0041182", "Drew Stevens"),
    )
    assert current_specialists(frame, 16)["player_name"].tolist() == ["Drew Stevens"]


# (GOD-54, current team) A roster feed that lags a move still names the old team; the week's
# resolved team prices the game. A player with no resolved team keeps the roster's.
def test_a_lagging_roster_team_is_replaced_by_the_weeks_resolved_team():
    roster = pd.DataFrame(
        {"team": ["NO", "NYG"], "position": ["K", "K"], "player_id": ["c", "s"],
         "player_name": ["Carlson", "Sauls"]}
    )
    resolved = pd.DataFrame({"player_id": ["c"], "week": [15], "team": ["MIA"]})

    out = resolve_week_teams(roster, 15, resolved)

    assert out["team"].tolist() == ["MIA", "NYG"]
