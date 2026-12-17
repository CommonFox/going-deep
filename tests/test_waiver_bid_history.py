"""What this Sleeper league has paid in FAAB on comparable claims — the faab-history part of the
waiver epic (#110): facts only (median and range of winning bids, count of failed claims), never a
suggested amount.

Fixtures are hand-built and small, like `test_waiver_transaction_activity.py`: Sleeper's wide
`adds.<player>` shape and `settings.waiver_bid` column, no warehouse. Expected values are worked out
by hand in each test's comment.
"""

import pandas as pd

from src.gold.waiver_bid_history import summarize_comparable_bids, unpivot_sleeper_claims

BAND = 0.25


def _claims(*rows):
    return pd.DataFrame(rows, columns=["position", "ros_points", "status", "bid"])


def _candidate(position="RB", ros_points=100.0):
    return pd.DataFrame([{"position": position, "ros_points": ros_points}])


def _summary(candidate, claims):
    return summarize_comparable_bids(candidate, claims, BAND).iloc[0]


# 1. A claim names its player through its own `adds.<id>` column and carries the bid from
#    `settings.waiver_bid` and the outcome from `status`.
def test_unpivot_claim_carries_player_bid_and_status():
    transactions = pd.DataFrame([{
        "transaction_id": "t1", "type": "waiver", "status": "complete",
        "settings.waiver_bid": 12.0, "adds.11256": 5.0, "adds.9999": None,
    }])

    claims = unpivot_sleeper_claims(transactions)

    assert claims.to_dict("records") == [
        {"transaction_id": "t1", "status": "complete", "bid": 12.0, "platform_player_id": "11256"},
    ]


# 2. A failed claim is kept (it is counted), but a free-agent add, a trade, or a claim with no bid
#    recorded is not a bid at all.
def test_unpivot_keeps_failed_waiver_claims_and_drops_non_bids():
    transactions = pd.DataFrame([
        {"transaction_id": "won", "type": "waiver", "status": "complete", "settings.waiver_bid": 3.0, "adds.1": 1.0},
        {"transaction_id": "lost", "type": "waiver", "status": "failed", "settings.waiver_bid": 7.0, "adds.2": 1.0},
        {"transaction_id": "fa", "type": "free_agent", "status": "complete", "settings.waiver_bid": None, "adds.3": 1.0},
        {"transaction_id": "trade", "type": "trade", "status": "complete", "settings.waiver_bid": None, "adds.4": 1.0},
        {"transaction_id": "nobid", "type": "waiver", "status": "complete", "settings.waiver_bid": None, "adds.5": 1.0},
    ])

    claims = unpivot_sleeper_claims(transactions)

    assert sorted(claims["transaction_id"]) == ["lost", "won"]


# 3. A claim's drop does not make the dropped player a bid target.
def test_unpivot_ignores_drops():
    transactions = pd.DataFrame([{
        "transaction_id": "t1", "type": "waiver", "status": "complete",
        "settings.waiver_bid": 4.0, "adds.11256": 5.0, "drops.PIT": 5.0,
    }])

    assert unpivot_sleeper_claims(transactions)["platform_player_id"].tolist() == ["11256"]


# 4. Winning bids 4, 10, 20 on same-position claims inside the band: median 10, range 4-20, 3 wins.
def test_median_and_range_of_winning_bids():
    claims = _claims(
        ("RB", 100.0, "complete", 4.0), ("RB", 90.0, "complete", 10.0), ("RB", 110.0, "complete", 20.0),
    )

    row = _summary(_candidate("RB", 100.0), claims)

    assert (row["won_count"], row["bid_median"], row["bid_min"], row["bid_max"]) == (3, 10.0, 4.0, 20.0)


# 5. With an even number of winning bids the median is the mean of the middle two: [5, 10] -> 7.5.
def test_even_count_median_is_mean_of_middle_two():
    claims = _claims(("WR", 100.0, "complete", 5.0), ("WR", 100.0, "complete", 10.0))

    assert _summary(_candidate("WR"), claims)["bid_median"] == 7.5


# 6. A claim at another position is not comparable, however close its points.
def test_other_position_is_not_comparable():
    claims = _claims(("WR", 100.0, "complete", 30.0))

    row = _summary(_candidate("RB", 100.0), claims)

    assert row["won_count"] == 0


# 7. Band is +/-25% of the candidate's ROS points: 100 -> 75..125, ends inclusive. 75 and 125 count,
#    74.9 and 125.1 do not.
def test_band_is_inclusive_at_both_ends_and_excludes_outside():
    claims = _claims(
        ("TE", 75.0, "complete", 1.0), ("TE", 125.0, "complete", 2.0),
        ("TE", 74.9, "complete", 50.0), ("TE", 125.1, "complete", 60.0),
    )

    row = _summary(_candidate("TE", 100.0), claims)

    assert (row["band_low"], row["band_high"]) == (75.0, 125.0)
    assert (row["won_count"], row["bid_min"], row["bid_max"]) == (2, 1.0, 2.0)


# 8. Failed claims are counted on their own and never enter the winning-bid median.
def test_failed_claims_are_counted_not_priced():
    claims = _claims(
        ("RB", 100.0, "complete", 10.0), ("RB", 100.0, "failed", 40.0), ("RB", 100.0, "failed", 2.0),
    )

    row = _summary(_candidate(), claims)

    assert row["failed_count"] == 2
    assert (row["won_count"], row["bid_median"], row["bid_max"]) == (1, 10.0, 10.0)


# 9. With no winning claim in the band, the bid figures are null (unknown), never 0 — but the failed
#    count is still reported.
def test_no_comparable_win_leaves_bids_null_but_keeps_failed_count():
    claims = _claims(("RB", 100.0, "failed", 15.0))

    row = _summary(_candidate(), claims)

    assert row["won_count"] == 0 and row["failed_count"] == 1
    assert pd.isna(row["bid_median"]) and pd.isna(row["bid_min"]) and pd.isna(row["bid_max"])


# 10. A $0 winning bid is a real price, not a missing one.
def test_zero_dollar_win_counts():
    claims = _claims(("RB", 100.0, "complete", 0.0), ("RB", 100.0, "complete", 6.0))

    row = _summary(_candidate(), claims)

    assert (row["won_count"], row["bid_min"], row["bid_median"]) == (2, 0.0, 3.0)


# 11. A candidate with no ROS number has no band, so nothing is comparable: counts and bids are all
#     null, not 0.
def test_candidate_without_ros_points_has_no_comparison():
    claims = _claims(("RB", 100.0, "complete", 10.0))

    row = _summary(_candidate("RB", None), claims)

    assert pd.isna(row["won_count"]) and pd.isna(row["failed_count"]) and pd.isna(row["band_low"])
    assert pd.isna(row["bid_median"])


# 12. A claim on a player with no ROS number can't be placed in any band and is left out.
def test_claim_without_ros_points_is_left_out():
    claims = _claims(("RB", None, "complete", 99.0), ("RB", 100.0, "complete", 5.0))

    row = _summary(_candidate(), claims)

    assert (row["won_count"], row["bid_max"]) == (1, 5.0)


# 13. A season of free-agent adds only (before the first waiver run) has no `settings.waiver_bid`
#     column at all — json_normalize only makes it when some transaction has a settings object. That
#     is "no claims", not an error that stops the rest of the build.
def test_unpivot_without_a_bid_column_yields_no_claims():
    transactions = pd.DataFrame([
        {"transaction_id": "fa1", "type": "free_agent", "status": "complete", "adds.11256": 5.0},
    ])

    claims = unpivot_sleeper_claims(transactions)

    assert claims.empty
    assert list(claims.columns) == ["transaction_id", "status", "bid", "platform_player_id"]


# 14. ROS points are a projection minus points already scored, so they go negative for a player who
#     has outscored his projection. Band for -4 is +/-25% of its size: -5.0 to -3.0 (low below high),
#     so a claim at -3.5 is comparable and one at -2.9 is not.
def test_negative_ros_points_make_a_band_that_still_matches():
    claims = _claims(("RB", -3.5, "complete", 8.0), ("RB", -2.9, "complete", 50.0))

    row = _summary(_candidate("RB", -4.0), claims)

    assert (row["band_low"], row["band_high"]) == (-5.0, -3.0)
    assert (row["won_count"], row["bid_median"]) == (1, 8.0)
