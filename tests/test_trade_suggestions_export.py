"""The `trade_suggestions` export payload — trade-finder part of the trade-tool epic (#113).

Intent, from the task's words: export per (league_key, season, week) the top packages per
opponent and list, capped by the export payload budget rather than by a value threshold, each with
both sides' regular-season and playoff-week changes, drops and roster-total change in trade_value.
"""

import gzip
import json
import random

import numpy as np
import pandas as pd
import pytest

from src.export.trade_suggestions import payload_at_depth, render, trade_suggestions_payload


def _frame(opponents=3, per_opponent=40, seed=7) -> pd.DataFrame:
    """Realistic-sized packages: warehouse-style ids, random changes, ranks by the stated rules."""
    rng = random.Random(seed)
    rows = []
    for opp in range(1, opponents + 1):
        packages = []
        for i in range(per_opponent):
            mine = round(rng.uniform(0.5, 60), 2)
            theirs = round(rng.uniform(-30, 40), 2)
            packages.append({
                "league_key": "sleeper", "season": 2026, "week": 5,
                "opponent_team_id": opp, "opponent_team_name": f"Team {opp}",
                "give_ids": [f"00-00{rng.randint(10000, 39999)}" for _ in range(rng.randint(1, 2))],
                "get_ids": [f"00-00{rng.randint(10000, 39999)}" for _ in range(rng.randint(1, 2))],
                "my_regular_change": mine * 0.7, "my_playoff_change": mine * 0.3,
                "my_trade_value_change": round(rng.uniform(-20, 20), 1), "my_dropped": [],
                "their_regular_change": theirs * 0.7, "their_playoff_change": theirs * 0.3,
                "their_trade_value_change": round(rng.uniform(-20, 20), 1),
                "their_dropped": [f"00-00{rng.randint(10000, 39999)}"] if i % 5 == 0 else [],
                "both_gain": theirs > 0,
            })
        both = sorted(
            (p for p in packages if p["both_gain"]),
            key=lambda p: -min(
                p["my_regular_change"] + p["my_playoff_change"],
                p["their_regular_change"] + p["their_playoff_change"],
            ),
        )
        best = sorted(packages, key=lambda p: -(p["my_regular_change"] + p["my_playoff_change"]))
        for rank, package in enumerate(both, 1):
            package["both_gain_rank"] = rank
        for rank, package in enumerate(best, 1):
            package["best_for_me_rank"] = rank
        rows += packages
    frame = pd.DataFrame(rows)
    frame["both_gain_rank"] = frame["both_gain_rank"].astype("Int64")
    # DuckDB hands VARCHAR[] columns back as numpy arrays, which json.dumps refuses.
    for column in ("give_ids", "get_ids", "my_dropped", "their_dropped"):
        frame[column] = frame[column].apply(lambda ids: np.array(ids, dtype=object))
    return frame


def test_payload_groups_by_opponent_with_both_sides_fields_in_rank_order():
    frame = _frame(opponents=2, per_opponent=6)
    payload = trade_suggestions_payload("sleeper", 2026, 5, frame, max_gzip_bytes=1_000_000)
    assert [o["team_id"] for o in payload["opponents"]] == [1, 2]
    first = payload["opponents"][0]
    assert first["team_name"] == "Team 1"
    best = first["best_for_me"]
    assert [p["rank"] for p in best] == list(range(1, 7))
    source = frame[(frame["opponent_team_id"] == 1) & (frame["best_for_me_rank"] == 1)].iloc[0]
    package = best[0]
    assert package["give"] == list(source["give_ids"]) and package["get"] == list(source["get_ids"])
    assert package["mine"] == {
        "regular_change": round(source["my_regular_change"], 2),
        "playoff_change": round(source["my_playoff_change"], 2),
        "trade_value_change": source["my_trade_value_change"], "dropped": list(source["my_dropped"]),
    }
    assert package["theirs"]["regular_change"] == round(source["their_regular_change"], 2)
    assert package["theirs"]["dropped"] == list(source["their_dropped"])
    both = first["both_gain"]
    assert all(p["theirs"]["regular_change"] + p["theirs"]["playoff_change"] > 0 for p in both)
    assert [p["rank"] for p in both] == list(range(1, len(both) + 1))
    assert first["best_for_me_total"] == 6
    assert first["both_gain_total"] == int(frame[frame["opponent_team_id"] == 1]["both_gain"].sum())


def test_payload_is_plain_json():
    payload = trade_suggestions_payload("sleeper", 2026, 5, _frame(2, 6), max_gzip_bytes=1_000_000)
    assert json.loads(render(payload)) == payload


def test_loose_budget_keeps_every_package():
    payload = trade_suggestions_payload("sleeper", 2026, 5, _frame(), max_gzip_bytes=10_000_000)
    assert payload["depth"] == 40
    assert all(len(o["best_for_me"]) == o["best_for_me_total"] for o in payload["opponents"])


def test_tight_budget_caps_depth_to_the_most_that_fits():
    frame = _frame()
    budget = 3_000
    payload = trade_suggestions_payload("sleeper", 2026, 5, frame, max_gzip_bytes=budget)
    assert 0 < payload["depth"] < 40
    assert len(gzip.compress(render(payload).encode())) <= budget
    one_deeper = payload_at_depth("sleeper", 2026, 5, frame, payload["depth"] + 1)
    assert len(gzip.compress(render(one_deeper).encode())) > budget
    for opponent in payload["opponents"]:
        assert [p["rank"] for p in opponent["best_for_me"]] == list(range(1, payload["depth"] + 1))


def test_budget_too_small_for_one_package_per_list_raises():
    with pytest.raises(ValueError, match="budget"):
        trade_suggestions_payload("sleeper", 2026, 5, _frame(), max_gzip_bytes=50)


def test_input_row_order_does_not_change_the_bytes():
    frame = _frame()
    a = render(trade_suggestions_payload("sleeper", 2026, 5, frame, max_gzip_bytes=3_000))
    shuffled = frame.sample(frac=1, random_state=1)
    b = render(trade_suggestions_payload("sleeper", 2026, 5, shuffled, max_gzip_bytes=3_000))
    assert a == b
