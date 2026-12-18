"""Trade evaluator (GOD-18 part trade-evaluator, under the trade-tool epic #113).

Every case lives in `tests/fixtures/trade_eval_cases.json`, which `frontend/src/lib/tradeEval.test.ts`
reads too, so the Python function and its TypeScript twin are held to the same hand-typed numbers.
Expected values were worked out by hand from the case's own rosters and projections, never produced
by running the code.

Flagging (the captain: "flag starters with no projection instead of counting them as zero; zero
stays for Out and IR"): a player whose `unprojected_weeks` meet the scored weeks is reported per
side as `unprojected`, one entry per player with the weeks missing; an Out or IR player arrives
with no `unprojected_weeks`, so his zero stands and nothing is flagged.
"""

import json
from pathlib import Path

import pytest

from src.gold.trade_eval import evaluate_trade

_CASES = json.loads((Path(__file__).parent / "fixtures" / "trade_eval_cases.json").read_text())["cases"]


def _run(case):
    return evaluate_trade(
        teams=case["teams"], players=case["players"], projections=case["projections"],
        weeks=case["weeks"], slots=case["slots"], flex=case["flex"], superflex=case["superflex"],
        package=case["package"],
    )


@pytest.mark.parametrize("case", [c for c in _CASES if "expected" in c], ids=lambda c: c["name"])
def test_shared_case_matches_hand_typed_values(case):
    result = _run(case)
    for side, want in case["expected"].items():
        got = result[side]
        assert got["before"] == pytest.approx({int(w): v for w, v in want["before"].items()})
        assert got["after"] == pytest.approx({int(w): v for w, v in want["after"].items()})
        assert got["regular_change"] == pytest.approx(want["regular_change"])
        assert got["playoff_change"] == pytest.approx(want["playoff_change"])
        assert got["trade_value_change"] == pytest.approx(want["trade_value_change"])
        assert got["dropped"] == want["dropped"]
        assert got["unprojected"] == want.get("unprojected", [])


@pytest.mark.parametrize("case", [c for c in _CASES if c.get("expect_error")], ids=lambda c: c["name"])
def test_shared_error_case_raises(case):
    with pytest.raises(ValueError):
        _run(case)
