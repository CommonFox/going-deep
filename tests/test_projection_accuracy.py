"""Projection accuracy by source and position — GOD-54's accuracy feature: how far each weekly
projection source landed from what a player actually scored in a league's own scoring, using only
the snapshot of that source taken just before each player's own kickoff.

Every fixture is hand-built and small, so each expected value can be worked out by hand.
"""

import math

import pandas as pd
import pytest

from src.gold.projection_accuracy import (
    accuracy_by_source_position,
    at_kickoff,
    both_sources,
    espn_in_league_scoring,
    rescore_sleeper,
)

KICKOFF = pd.Timestamp("2026-09-24 00:15", tz="UTC")


def projections(*rows):
    return pd.DataFrame(rows, columns=["player_id", "week", "captured_at", "points"])


def games(*rows):
    return pd.DataFrame(rows, columns=["player_id", "week", "kickoff", "actual"])


def stamp(text):
    return pd.Timestamp(text, tz="UTC")


# 1. Of several snapshots taken before kickoff, the newest one is the kickoff snapshot.
def test_the_newest_snapshot_before_kickoff_is_used():
    chosen = at_kickoff(
        projections(
            ("a", 3, stamp("2026-09-22 20:00"), 10.0),
            ("a", 3, stamp("2026-09-23 20:00"), 12.0),
        ),
        games(("a", 3, KICKOFF, 15.0)),
        max_age=pd.Timedelta(days=4),
    )

    assert chosen["points"].tolist() == [12.0]


# 2. A snapshot taken after kickoff has seen the game and is never used.
def test_a_snapshot_after_kickoff_is_ignored():
    chosen = at_kickoff(
        projections(
            ("a", 3, stamp("2026-09-23 20:00"), 12.0),
            ("a", 3, stamp("2026-09-24 03:00"), 30.0),
        ),
        games(("a", 3, KICKOFF, 15.0)),
        max_age=pd.Timedelta(days=4),
    )

    assert chosen["points"].tolist() == [12.0]


# 3. A snapshot taken at the very instant of kickoff is not "before" it.
def test_a_snapshot_at_the_instant_of_kickoff_is_ignored():
    chosen = at_kickoff(
        projections(("a", 3, KICKOFF, 12.0)),
        games(("a", 3, KICKOFF, 15.0)),
        max_age=pd.Timedelta(days=4),
    )

    assert chosen.empty


# 4. A snapshot older than the window is a stale preseason-style number, not a kickoff one: the
#    player-week is left out rather than scored against it.
def test_a_snapshot_older_than_the_window_leaves_the_week_out():
    chosen = at_kickoff(
        projections(("a", 3, stamp("2026-09-17 20:00"), 12.0)),
        games(("a", 3, KICKOFF, 15.0)),
        max_age=pd.Timedelta(days=4),
    )

    assert chosen.empty


# 5. Each player's own kickoff picks his own snapshot: a Thursday player and a Sunday player in one
#    week can be scored against different captures.
def test_each_players_own_kickoff_picks_his_own_snapshot():
    sunday = stamp("2026-09-27 17:00")
    chosen = at_kickoff(
        projections(
            ("thu", 3, stamp("2026-09-23 20:00"), 10.0),
            ("sun", 3, stamp("2026-09-23 20:00"), 20.0),
            ("sun", 3, stamp("2026-09-26 20:00"), 25.0),
        ),
        games(("thu", 3, KICKOFF, 8.0), ("sun", 3, sunday, 22.0)),
        max_age=pd.Timedelta(days=4),
    ).sort_values("player_id")

    assert chosen["player_id"].tolist() == ["sun", "thu"]
    assert chosen["points"].tolist() == [25.0, 10.0]


# 6. Snapshots of a different week or player never leak into a row.
def test_other_weeks_and_players_snapshots_do_not_match():
    chosen = at_kickoff(
        projections(
            ("a", 4, stamp("2026-09-23 20:00"), 99.0),
            ("b", 3, stamp("2026-09-23 20:00"), 98.0),
        ),
        games(("a", 3, KICKOFF, 15.0)),
        max_age=pd.Timedelta(days=4),
    )

    assert chosen.empty


def scored_rows(source, position, week, pairs):
    return [
        {"source": source, "position": position, "week": week, "projected": p, "actual": a}
        for p, a in pairs
    ]


def metrics_of(frame, **key):
    mask = pd.Series(True, index=frame.index)
    for column, value in key.items():
        mask &= frame[column] == value
    assert mask.sum() == 1, key
    return frame[mask].iloc[0]


# 7. Mean absolute error, root mean squared error and bias, worked by hand:
#    errors (projected - actual) = +2, -4, +3 -> MAE 3, RMSE sqrt((4+16+9)/3), bias +1/3.
def test_error_metrics_over_one_position():
    scored = pd.DataFrame(scored_rows("sleeper", "WR", 3, [(12, 10), (6, 10), (13, 10)]))

    row = metrics_of(accuracy_by_source_position(scored), source="sleeper", position="WR")

    assert row["n"] == 3
    assert row["mae"] == pytest.approx(3.0)
    assert row["rmse"] == pytest.approx(math.sqrt(29 / 3))
    assert row["bias"] == pytest.approx(1 / 3)


# 8. Sources and positions are scored apart, and a pooled ALL row per source sits beside them.
def test_each_source_and_position_is_its_own_row_plus_a_pooled_row():
    scored = pd.DataFrame(
        scored_rows("sleeper", "WR", 3, [(12, 10)])
        + scored_rows("sleeper", "RB", 3, [(8, 10)])
        + scored_rows("espn", "WR", 3, [(10, 10)])
    )

    frame = accuracy_by_source_position(scored)

    assert set(zip(frame["source"], frame["position"])) == {
        ("sleeper", "WR"), ("sleeper", "RB"), ("sleeper", "ALL"), ("espn", "WR"), ("espn", "ALL"),
    }
    pooled = metrics_of(frame, source="sleeper", position="ALL")
    assert pooled["n"] == 2
    assert pooled["mae"] == pytest.approx(2.0)
    assert pooled["bias"] == pytest.approx(0.0)


# 9. Rank correlation is taken inside each week and averaged, so a week-wide shift in scoring
#    cannot fake skill. Week 3 ranks perfectly (+1), week 4 exactly reversed (-1): mean 0.
def test_rank_correlation_is_the_mean_of_per_week_correlations():
    ascending = [(1, 1), (2, 2), (3, 3), (4, 4), (5, 5)]
    reversed_ = [(1, 5), (2, 4), (3, 3), (4, 2), (5, 1)]
    scored = pd.DataFrame(
        scored_rows("sleeper", "RB", 3, ascending) + scored_rows("sleeper", "RB", 4, reversed_)
    )

    row = metrics_of(accuracy_by_source_position(scored), source="sleeper", position="RB")

    assert row["rank_corr"] == pytest.approx(0.0)
    assert row["weeks"] == "3,4"


# 10. A week with fewer than five players at a position has no meaningful rank correlation: it is
#     left out of that average but its errors still count.
def test_a_thin_week_adds_errors_but_no_rank_correlation():
    full = [(1, 1), (2, 2), (3, 3), (4, 4), (5, 5)]
    scored = pd.DataFrame(
        scored_rows("sleeper", "QB", 3, full) + scored_rows("sleeper", "QB", 4, [(9, 1), (1, 9)])
    )

    row = metrics_of(accuracy_by_source_position(scored), source="sleeper", position="QB")

    assert row["n"] == 7
    assert row["rank_corr"] == pytest.approx(1.0)


# 11. A position with no week thick enough reports no rank correlation rather than a number.
def test_no_thick_week_means_no_rank_correlation():
    scored = pd.DataFrame(scored_rows("espn", "TE", 3, [(5, 4), (6, 7)]))

    row = metrics_of(accuracy_by_source_position(scored), source="espn", position="TE")

    assert math.isnan(row["rank_corr"])


# 12. Sleeper's projected stat line is rescored with the league's own coefficients:
#     250 pass yd (10) + 2 pass TD (8) + 1 INT (-1) + 20 rush yd (2) = 19 in the Sleeper league.
def test_sleeper_stat_line_is_rescored_in_the_leagues_coefficients():
    stats = pd.DataFrame([{
        "pass_yd": 250.0, "pass_td": 2.0, "pass_int": 1.0, "rush_yd": 20.0, "rush_td": 0.0,
        "rec": 0.0, "rec_yd": 0.0, "rec_td": 0.0, "fum_lost": 0.0,
    }])
    league = pd.Series({
        "pass_yd_pts": 0.04, "pass_td_pts": 4.0, "pass_2pt_pts": 2.0, "pass_int_pts": -1.0,
        "rush_yd_pts": 0.1, "rush_td_pts": 6.0, "rush_2pt_pts": 2.0, "rec_pts": 0.5,
        "rec_yd_pts": 0.1, "rec_td_pts": 6.0, "rec_2pt_pts": 2.0, "fum_lost_pts": -2.0,
    })

    assert rescore_sleeper(stats, league).tolist() == pytest.approx([19.0])


# 13. Missing projected stats (a receiver has no passing line) count as zero, not as a missing
#     projection: 5 rec * 0.5 + 60 yd * 0.1 + 1 TD * 6 + 1 fumble lost * -2 = 12.5.
def test_missing_stat_columns_count_as_zero():
    stats = pd.DataFrame([{
        "pass_yd": None, "pass_td": None, "pass_int": None, "rush_yd": None, "rush_td": None,
        "rec": 5.0, "rec_yd": 60.0, "rec_td": 1.0, "fum_lost": 1.0,
    }])
    league = pd.Series({
        "pass_yd_pts": 0.04, "pass_td_pts": 4.0, "pass_2pt_pts": 2.0, "pass_int_pts": -1.0,
        "rush_yd_pts": 0.1, "rush_td_pts": 6.0, "rush_2pt_pts": 2.0, "rec_pts": 0.5,
        "rec_yd_pts": 0.1, "rec_td_pts": 6.0, "rec_2pt_pts": 2.0, "fum_lost_pts": -2.0,
    })

    assert rescore_sleeper(stats, league).tolist() == pytest.approx([12.5])


# 14. ESPN publishes full-PPR points. In a half-PPR league each projected reception is worth half a
#     point less: 15 published points with 6 projected receptions is 12 in a 0.5 league.
def test_espn_points_lose_the_reception_difference_in_a_half_ppr_league():
    adjusted = espn_in_league_scoring(
        pd.Series([15.0]), pd.Series([6.0]), league_rec_pts=0.5,
    )

    assert adjusted.tolist() == pytest.approx([12.0])


# 15. In a full-PPR league ESPN's number is already in league scoring, and a player with no Sleeper
#     reception projection is left as published.
def test_espn_points_are_unchanged_when_nothing_differs():
    assert espn_in_league_scoring(
        pd.Series([15.0]), pd.Series([6.0]), league_rec_pts=1.0,
    ).tolist() == [15.0]
    assert espn_in_league_scoring(
        pd.Series([15.0]), pd.Series([float("nan")]), league_rec_pts=0.5,
    ).tolist() == [15.0]


# 16. Two sources are scored on the same player-weeks: a player only one of them projected at
#     kickoff is in neither's figures.
def test_sources_are_compared_on_the_players_both_projected():
    row = {"position": "WR", "actual": 10.0, "kickoff": KICKOFF, "captured_at": KICKOFF}
    sleeper = pd.DataFrame([
        {**row, "player_id": "a", "week": 3, "points": 12.0},
        {**row, "player_id": "b", "week": 3, "points": 8.0},
    ])
    espn = pd.DataFrame([
        {**row, "player_id": "a", "week": 3, "points": 11.0},
        {**row, "player_id": "c", "week": 3, "points": 9.0},
    ])

    frame = both_sources(sleeper, espn)

    assert sorted(zip(frame["source"], frame["projected"])) == [("espn", 11.0), ("sleeper", 12.0)]
