"""Starting-lineup points by position, per team, over the weeks still to play — the opponent-rosters child of the trade-tool epic (#113).

League shapes are hand-sized so each expected total is worked out on paper from the fixture:
projections are small round numbers, and slots are the real leagues' own shapes cut down.
"""

import pandas as pd
import pytest

from src.gold.league_rosters import team_positional_strength

ONE_QB = dict(slots={"QB": 1, "RB": 2, "WR": 2, "TE": 1}, flex=1, superflex=0)
SUPERFLEX = dict(slots={"QB": 1, "RB": 2, "WR": 2, "TE": 1}, flex=1, superflex=1)


def roster(*rows: tuple) -> pd.DataFrame:
    """(team_id, team_name, is_mine, player_id, position, status)"""
    return pd.DataFrame(
        rows, columns=["team_id", "team_name", "is_mine", "player_id", "position", "status"]
    )


def weekly(**by_player: dict[int, float]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"player_id": player_id, "week": week, "points": points}
            for player_id, weeks in by_player.items()
            for week, points in weeks.items()
        ],
        columns=["player_id", "week", "points"],
    )


def points(result: pd.DataFrame, team_id: int, position: str) -> float:
    row = result[(result["team_id"] == team_id) & (result["position"] == position)]
    return float(row["points"].iloc[0])


def rank(result: pd.DataFrame, team_id: int, position: str) -> int:
    row = result[(result["team_id"] == team_id) & (result["position"] == position)]
    return int(row["rank"].iloc[0])


# 1. A starter's points count under his own position, flex starters included: RB3 who lands in
#    FLEX adds to RB, not to a separate flex bucket. Weeks 10-17 are 8 weeks of 10/8/6/4 points.
def test_flex_starter_counts_at_his_own_position():
    r = roster(
        (1, "A", True, "rb1", "RB", "active"), (1, "A", True, "rb2", "RB", "active"),
        (1, "A", True, "rb3", "RB", "active"), (1, "A", True, "wr1", "WR", "active"),
    )
    proj = weekly(
        rb1={w: 10.0 for w in range(10, 18)}, rb2={w: 8.0 for w in range(10, 18)},
        rb3={w: 6.0 for w in range(10, 18)}, wr1={w: 4.0 for w in range(10, 18)},
    )

    result = team_positional_strength(r, proj, as_of_week=10, **ONE_QB)

    # RB1+RB2 start (18), RB3 (6) beats WR1 (4) for FLEX: 8 weeks x 24 / x 4.
    assert points(result, 1, "RB") == 8 * 24.0
    assert points(result, 1, "WR") == 8 * 4.0  # WR1 starts at WR; FLEX goes to RB3


# 2. Only weeks from the as-of week through 17 count: earlier weeks are played, week 18 is not
#    fantasy.
def test_only_remaining_weeks_through_17_count():
    r = roster((1, "A", True, "qb1", "QB", "active"))
    proj = weekly(qb1={9: 100.0, 10: 20.0, 17: 30.0, 18: 50.0})

    result = team_positional_strength(r, proj, as_of_week=10, **ONE_QB)

    assert points(result, 1, "QB") == 50.0


# 3. A bye week (no projection row) puts the next man in; a player with no row at all never starts.
def test_bye_week_starts_the_next_player_and_unprojected_never_starts():
    r = roster(
        (1, "A", True, "qb1", "QB", "active"), (1, "A", True, "qb2", "QB", "active"),
        (1, "A", True, "qb3", "QB", "active"),
    )
    proj = weekly(qb1={10: 20.0, 12: 20.0}, qb2={10: 5.0, 11: 5.0, 12: 5.0})

    result = team_positional_strength(r, proj, as_of_week=10, **ONE_QB)

    # wk10 qb1 20; wk11 qb1 on bye so qb2 5; wk12 qb1 20; qb3 never has a number.
    assert points(result, 1, "QB") == 45.0


# 4. Reserve players cannot start however good they are.
def test_reserve_players_never_start():
    r = roster(
        (1, "A", True, "te1", "TE", "active"), (1, "A", True, "te2", "TE", "reserve"),
    )
    proj = weekly(te1={10: 3.0}, te2={10: 15.0})

    result = team_positional_strength(r, proj, as_of_week=10, **ONE_QB)

    assert points(result, 1, "TE") == 3.0


# 5. Kickers, defenses and punters are outside the table and do not take a skill player's slot.
def test_non_skill_players_are_ignored():
    r = roster(
        (1, "A", True, "qb1", "QB", "active"), (1, "A", True, "k1", "K", "active"),
        (1, "A", True, "d1", "DST", "active"),
    )
    proj = weekly(qb1={10: 18.0}, k1={10: 99.0}, d1={10: 99.0})

    result = team_positional_strength(r, proj, as_of_week=10, **ONE_QB)

    assert sorted(result["position"].unique()) == ["QB", "RB", "TE", "WR"]
    assert points(result, 1, "QB") == 18.0


# 6. Superflex seats a second QB, whose points count under QB.
def test_superflex_second_quarterback_counts_as_qb():
    r = roster((1, "A", True, "qb1", "QB", "active"), (1, "A", True, "qb2", "QB", "active"))
    proj = weekly(qb1={10: 20.0}, qb2={10: 15.0})

    result = team_positional_strength(r, proj, as_of_week=10, **SUPERFLEX)

    assert points(result, 1, "QB") == 35.0


# 7. Rank 1 is the most points at the position within the league; ties share the better rank; every
#    team has all four positions, zero where it starts nobody.
def test_rank_one_is_most_ties_share_and_empty_positions_are_zero():
    r = roster(
        (1, "A", True, "qb1", "QB", "active"),
        (2, "B", False, "qb2", "QB", "active"),
        (3, "C", False, "qb3", "QB", "active"),
        (3, "C", False, "te3", "TE", "active"),
    )
    proj = weekly(qb1={10: 20.0}, qb2={10: 25.0}, qb3={10: 20.0}, te3={10: 7.0})

    result = team_positional_strength(r, proj, as_of_week=10, **ONE_QB)

    assert len(result) == 12
    assert [rank(result, t, "QB") for t in (1, 2, 3)] == [2, 1, 2]
    assert [rank(result, t, "TE") for t in (1, 2, 3)] == [2, 2, 1]
    assert points(result, 1, "RB") == 0.0


# 8. The result carries each team's name and my flag unchanged.
def test_team_name_and_is_mine_ride_along():
    r = roster((7, "Fox Den", True, "qb1", "QB", "active"), (8, "Rival", False, "qb2", "QB", "active"))
    proj = weekly(qb1={10: 1.0}, qb2={10: 2.0})

    result = team_positional_strength(r, proj, as_of_week=10, **ONE_QB)

    mine = result[result["is_mine"]]
    assert set(mine["team_name"]) == {"Fox Den"}
    assert set(mine["team_id"]) == {7}


# 9. As-of week beyond the season has no remaining weeks and refuses.
def test_as_of_week_after_week_17_refuses():
    r = roster((1, "A", True, "qb1", "QB", "active"))
    with pytest.raises(ValueError, match="17"):
        team_positional_strength(r, weekly(qb1={18: 1.0}), as_of_week=18, **ONE_QB)
