"""Flattening Sleeper's `winners_bracket` payload for the warehouse. The payload below is invented
but in the shape Sleeper documents ("Getting the playoff bracket"): `t1`/`t2` are roster ids, null
until the earlier match is decided, and `t1_from`/`t2_from` hold `{"w": match}` / `{"l": match}`,
the winner or loser of that match. `w`/`l` stay null until the match is decided."""

import pandas as pd

from src.silver.sleeper import flatten_bracket

PAYLOAD = [
    {"r": 1, "m": 1, "t1": 3, "t2": 6, "w": 3, "l": 6},
    {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 1}, "w": None, "l": None},
    {"r": 3, "m": 5, "t1": None, "t1_from": {"w": 3}, "t2": None, "t2_from": {"l": 4},
     "w": None, "l": None, "p": 1},
    {"r": 2, "m": 4, "t1": 2, "t2": 3, "t2_from": {"w": 1}, "w": None, "l": None},
]


def test_a_side_is_a_roster_id_or_a_reference_to_an_earlier_match():
    frame = flatten_bracket(PAYLOAD)
    first, second, third, filled = frame.to_dict(orient="records")
    assert (first["t1"], first["t2"], first["w"], first["l"]) == (3, 6, 3, 6)
    assert second["t1"] == 1 and pd.isna(second["t2"]) and second["t2_w"] == 1
    assert pd.isna(second["w"]) and pd.isna(second["l"])
    assert third["t1_w"] == 3 and third["t2_l"] == 4 and third["p"] == 1
    # Once Sleeper fills the side in, the roster id is what counts and the reference stays too.
    assert filled["t2"] == 3 and filled["t2_w"] == 1


def test_an_empty_payload_still_has_every_column():
    assert list(flatten_bracket([]).columns) == [
        "r", "m", "t1", "t1_w", "t1_l", "t2", "t2_w", "t2_l", "w", "l", "p",
    ]
