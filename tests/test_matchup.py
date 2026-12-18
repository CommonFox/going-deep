"""The Matchup page's numbers — my projected optimal lineup total against my opponent's, weeks 16
and 17 (the captain's ask, filed as GOD-54's matchup-page part).

Written before `src/gold/matchup.py`. Every fixture is hand-built so each expected value can be
added up by eye, as in `test_optimal_lineup.py`. The three intents tested here are the ask's own:
each total equals the sum of that side's optimal lineup; bye and elimination states; an
unprojected starter is flagged.
"""

import pandas as pd

from src.gold.matchup import (
    espn_pairings,
    lost_playoff_week,
    matchup_row,
    sleeper_pairings,
    sleeper_seeds,
    team_projection,
    week_state,
)
from src.gold.optimal_lineup import apply_specialist_projections

SLOTS = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "K": 1, "DST": 1, "P": 0}


def roster(*rows: tuple) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["player_id", "player_name", "position"])


def points(**by_id: float) -> pd.DataFrame:
    return pd.DataFrame({"player_id": list(by_id), "points": list(by_id.values())})


# --- each total equals the sum of that side's optimal lineup --------------------------------------

def test_total_is_the_sum_of_the_filled_lineup_and_leaves_the_bench_out():
    team = roster(
        ("q1", "Quinn", "QB"), ("r1", "Rex", "RB"), ("r2", "Ray", "RB"), ("r3", "Ron", "RB"),
        ("w1", "Wes", "WR"), ("w2", "Walt", "WR"), ("t1", "Tom", "TE"),
        ("k1", "Kip", "K"), ("d1", "Dee", "DEF"),
    )
    pts = points(q1=20.0, r1=15.0, r2=10.0, r3=4.0, w1=12.0, w2=9.0, t1=8.0, k1=7.0, d1=6.0)
    result = team_projection(team, pts, SLOTS, flex=1, superflex=0)
    # QB 20 + RB 15 + 10 + WR 12 + 9 + TE 8 + FLEX (best leftover, Ron) 4 + K 7 + DST 6; the
    # sleeper label DEF seats the defence slot rather than leaving it empty.
    assert result["total"] == 91.0
    assert result["open_slots"] == 0
    assert result["unprojected"] == []


def test_a_second_team_is_filled_by_the_same_rules_in_superflex():
    team = roster(("q1", "Quinn", "QB"), ("q2", "Quill", "QB"), ("r1", "Rex", "RB"))
    pts = points(q1=20.0, q2=18.0, r1=5.0)
    slots = {"QB": 1, "RB": 1, "WR": 0, "TE": 0, "K": 0, "DST": 0, "P": 0}
    result = team_projection(team, pts, slots, flex=0, superflex=1)
    assert result["total"] == 20.0 + 5.0 + 18.0


def test_kickers_and_punters_use_the_in_house_model_where_it_covers_the_week():
    weekly = pd.DataFrame({
        "player_id": ["k1", "k2"], "week": [16, 16], "position": ["K", "K"],
        "sleeper_points": [11.0, 3.0],
    })
    model = pd.DataFrame({
        "player_id": ["k2"], "week": [16], "position": ["K"], "projected_points": [8.5],
    })
    covered = apply_specialist_projections(weekly, model)
    team = roster(("k1", "Kip", "K"), ("k2", "Kai", "K"))
    slots = {"QB": 0, "RB": 0, "WR": 0, "TE": 0, "K": 1, "DST": 0, "P": 0}
    result = team_projection(team, covered[["player_id", "points"]], slots, flex=0, superflex=0)
    # Sleeper's 11.0 for Kip is dropped because the model prices the week, so Kai starts on the
    # model's 8.5; Kip sits unprojected on the bench and is not a flagged starter.
    assert result["total"] == 8.5
    assert result["unprojected"] == []


# --- an unprojected starter is flagged -----------------------------------------------------------

def test_a_punter_with_no_projection_is_named_and_adds_nothing():
    team = roster(("q1", "Quinn", "QB"), ("p1", "Pat", "P"))
    pts = points(q1=20.0)
    slots = {"QB": 1, "RB": 0, "WR": 0, "TE": 0, "K": 0, "DST": 0, "P": 1}
    result = team_projection(team, pts, slots, flex=0, superflex=0)
    assert result["total"] == 20.0
    assert result["unprojected"] == ["Pat"]
    assert result["open_slots"] == 0


def test_a_slot_with_nobody_eligible_is_counted_open():
    team = roster(("q1", "Quinn", "QB"))
    slots = {"QB": 1, "RB": 1, "WR": 0, "TE": 0, "K": 0, "DST": 0, "P": 0}
    result = team_projection(team, points(q1=20.0), slots, flex=0, superflex=0)
    assert result["total"] == 20.0
    assert result["open_slots"] == 1
    assert result["unprojected"] == []


def test_a_bye_week_bench_player_is_not_a_flagged_starter():
    team = roster(("r1", "Rex", "RB"), ("r2", "Ray", "RB"), ("r3", "Ron", "RB"))
    slots = {"QB": 0, "RB": 2, "WR": 0, "TE": 0, "K": 0, "DST": 0, "P": 0}
    result = team_projection(team, points(r1=9.0, r2=8.0), slots, flex=0, superflex=0)
    assert result["unprojected"] == []


# --- who plays whom, as each platform lists it ---------------------------------------------------

def test_sleeper_rosters_sharing_a_matchup_id_are_paired_and_a_blank_id_beside_pairs_is_a_bye():
    rows = pd.DataFrame({
        "week": [15, 15, 15, 15, 16, 16],
        "roster_id": [1, 2, 3, 4, 1, 2],
        "matchup_id": [1.0, 1.0, 2.0, None, None, None],
    })
    pairings = sleeper_pairings(rows)
    assert pairings[15] == [(1, 2), (3, None), (4, None)]
    # Nobody has a matchup id in week 16: the platform has not set it, which is not a bye.
    assert pairings[16] == []


def test_espn_home_only_rows_are_byes():
    rows = pd.DataFrame({
        "matchupPeriodId": [15, 15], "away_team": [6.0, None], "home_team": [2, 10],
    })
    assert espn_pairings(rows)[15] == [(6, 2), (10, None)]


def test_sleeper_seeds_rank_by_wins_then_points():
    rosters = pd.DataFrame({
        "roster_id": [1, 2, 3], "wins": [10, 12, 10], "fpts": [1500.5, 1400.0, 1600.25],
    })
    assert sleeper_seeds(rosters) == {2: 1, 3: 2, 1: 3}


# --- bye and elimination states -------------------------------------------------------------------

def test_state_is_pending_until_the_platform_lists_the_pairing():
    assert week_state(6, 16, {16: []}, seed=1, playoff_teams=6, lost_week=None) == "pending"
    assert week_state(6, 17, {}, seed=1, playoff_teams=6, lost_week=None) == "pending"


def test_state_is_matchup_when_paired_and_bye_when_listed_without_an_opponent():
    pairings = {16: [(6, 2), (1, None)]}
    assert week_state(6, 16, pairings, seed=1, playoff_teams=6, lost_week=None) == "matchup"
    assert week_state(1, 16, pairings, seed=2, playoff_teams=6, lost_week=None) == "bye"


def test_a_team_outside_the_playoff_field_is_eliminated_even_when_paired():
    pairings = {16: [(6, 2)]}
    assert week_state(6, 16, pairings, seed=7, playoff_teams=6, lost_week=None) == "eliminated"


def test_a_lost_playoff_round_eliminates_every_later_week_but_not_its_own():
    pairings = {15: [(6, 2)], 16: [(6, 9)]}
    assert week_state(6, 16, pairings, seed=5, playoff_teams=6, lost_week=15) == "eliminated"
    assert week_state(6, 15, pairings, seed=5, playoff_teams=6, lost_week=15) == "matchup"


def test_lost_playoff_week_needs_a_decided_round_that_the_team_lost():
    pairings = {15: [(6, 2)]}
    scores = {15: {6: 100.0, 2: 120.0}}
    assert lost_playoff_week(6, pairings, scores, decided={15}, playoff_start=15, before=16) == 15
    assert lost_playoff_week(2, pairings, scores, decided={15}, playoff_start=15, before=16) is None
    # The same scores in a round still being played decide nothing.
    assert lost_playoff_week(6, pairings, scores, decided=set(), playoff_start=15, before=16) is None
    # A loss before the playoffs began is a regular-season game.
    assert lost_playoff_week(6, {14: [(6, 2)]}, {14: {6: 1.0, 2: 2.0}}, decided={14},
                             playoff_start=15, before=16) is None


# --- the row the export carries ------------------------------------------------------------------

def test_a_matchup_row_carries_totals_and_counts_never_the_opponents_players():
    mine = {"total": 101.5, "unprojected": ["Pat"], "open_slots": 0}
    theirs = {"total": 99.25, "unprojected": ["Secret Player"], "open_slots": 1}
    row = matchup_row("sleeper", 2026, 16, "matchup", "Rivals", mine, theirs)
    assert row == {
        "league_key": "sleeper", "season": 2026, "week": 16, "state": "matchup",
        "opponent_name": "Rivals", "my_total": 101.5, "opponent_total": 99.25,
        "my_unprojected": ["Pat"], "my_open_slots": 0,
        "opponent_unprojected_count": 1, "opponent_open_slots": 1,
    }


def test_bye_keeps_my_total_and_eliminated_keeps_none():
    mine = {"total": 80.0, "unprojected": [], "open_slots": 0}
    bye = matchup_row("espn", 2026, 16, "bye", None, mine, None)
    assert bye["my_total"] == 80.0
    assert bye["opponent_total"] is None
    gone = matchup_row("espn", 2026, 16, "eliminated", None, mine, None)
    assert gone["my_total"] is None
    assert gone["my_unprojected"] == []
