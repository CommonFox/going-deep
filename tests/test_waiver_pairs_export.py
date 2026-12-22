"""The waiver add/drop pairs a page can show — GOD-54's waiver_pairs feature.

`waiver_pairs` holds every (drop, add) combination, which is far too many rows to ship to the
browser. `best_drops` keeps, for each free agent, the few drops that gain the lineup the most.
Fixtures are hand-built; each expected value is worked out by hand.
"""

import pandas as pd

from src.export.waiver_pairs import best_drops


def _pair(add, drop, gain, por=0.0, baseline=100.0):
    return {
        "league_key": "sleeper", "season": 2026, "week": 15,
        "add_player_id": add, "add_player_name": f"add-{add}", "add_position": "WR",
        "drop_player_id": drop, "drop_player_name": f"drop-{drop}", "drop_position": "WR",
        "drop_points_over_replacement": por, "drop_injury_status": None,
        "baseline_lineup_points": baseline,
        "swapped_lineup_points": None if gain is None else baseline + gain,
        "net_lineup_gain": gain,
    }


# 1. Each free agent keeps only his best drops, best first, numbered from 1.
def test_keeps_top_drops_per_add_best_first():
    frame = pd.DataFrame([
        _pair("a", "x", 0.0), _pair("a", "y", 2.5), _pair("a", "z", -1.0), _pair("a", "w", 1.0),
    ])

    out = best_drops(frame, per_add=2)

    assert list(out["drop_player_id"]) == ["y", "w"]
    assert list(out["drop_rank"]) == [1, 2]


# 2. A pair with no lineup number (free agent with no weekly points) is not shipped as a zero.
def test_unsimulated_pairs_are_left_out():
    frame = pd.DataFrame([_pair("a", "x", None), _pair("b", "x", 1.0)])

    out = best_drops(frame, per_add=3)

    assert list(out["add_player_id"]) == ["b"]


# 3. Equal gains order by the more droppable player (lower points over replacement) first, so the
#    "best drop" is the player the roster can most easily spare.
def test_tie_prefers_more_droppable_player():
    frame = pd.DataFrame([_pair("a", "keep", 0.0, por=5.0), _pair("a", "spare", 0.0, por=-3.0)])

    out = best_drops(frame, per_add=1)

    assert list(out["drop_player_id"]) == ["spare"]


# 4. Different leagues are separate: the same add in two leagues keeps drops for each.
def test_leagues_are_kept_apart():
    sleeper = _pair("a", "x", 1.0)
    espn = {**_pair("a", "y", 2.0), "league_key": "espn"}

    out = best_drops(pd.DataFrame([sleeper, espn]), per_add=1)

    assert sorted(out["league_key"]) == ["espn", "sleeper"]


# 5. Empty input returns an empty frame that still has the columns.
def test_empty_input():
    out = best_drops(pd.DataFrame(columns=list(_pair("a", "x", 1.0)) ), per_add=3)

    assert out.empty
    assert "drop_rank" in out.columns
