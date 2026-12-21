"""Flattening Sleeper's `winners_bracket` payload for the warehouse. The payload below is invented
but in the shape Sleeper documents: a side is a roster id, or `{"w": match}` / `{"l": match}` for
the winner or loser of an earlier match, and `w`/`l` stay null until the match is decided."""

import pandas as pd

from src.silver.sleeper import flatten_bracket

PAYLOAD = [
    {"r": 1, "m": 1, "t1": 3, "t2": 6, "w": 3, "l": 6},
    {"r": 2, "m": 3, "t1": 1, "t2": {"w": 1}, "w": None, "l": None},
    {"r": 3, "m": 5, "t1": {"w": 3}, "t2": {"l": 4}, "w": None, "l": None, "p": 1},
]


def test_a_side_is_a_roster_id_or_a_reference_to_an_earlier_match():
    frame = flatten_bracket(PAYLOAD)
    first, second, third = frame.to_dict(orient="records")
    assert (first["t1"], first["t2"], first["w"], first["l"]) == (3, 6, 3, 6)
    assert second["t1"] == 1 and pd.isna(second["t2"]) and second["t2_w"] == 1
    assert pd.isna(second["w"]) and pd.isna(second["l"])
    assert third["t1_w"] == 3 and third["t2_l"] == 4 and third["p"] == 1


def test_an_empty_payload_still_has_every_column():
    assert list(flatten_bracket([]).columns) == [
        "r", "m", "t1", "t1_w", "t1_l", "t2", "t2_w", "t2_l", "w", "l", "p",
    ]
