"""Trade finder (GOD-18 part trade-finder, under the trade-tool epic #113).

Every expected number is worked out by hand from the case's own rosters, and each comment says how.
Intents, from the task's words: score every 1-for-1, 2-for-1, 1-for-2 and 2-for-2 package of
skill players against each opponent; keep a package when my lineup change summed over the
remaining weeks is above zero and mark it both-gain when the opponent's is too; rank both-gain by
the smaller of the two changes and best-for-me by my change; collapse a package whose extra player
changes neither lineup into the smaller package.
"""

import pandas as pd
import pytest

from src.gold.trade_suggestions import rank_packages, scan_opponent, suggestions_for_league

WEEKS = [10, 11, 15]  # two regular-season weeks and one playoff week


def _flat(points_by_player: dict[str, float], weeks=WEEKS) -> dict[str, dict[str, float]]:
    return {pid: {str(w): pts for w in weeks} for pid, pts in points_by_player.items()}


def _find(packages, give, get):
    found = [p for p in packages if p["give"] == give and p["get"] == get]
    return found[0] if found else None


# Slots: one RB, one WR. Mine: rbA 10, rbB 9 (bench), wrC 5. Theirs: rbD 4, wrE 12, wrF 11 (bench).
BOTH = dict(
    mine={"roster": ["rbA", "rbB", "wrC"], "limit": 10},
    theirs={"roster": ["rbD", "wrE", "wrF"], "limit": 10},
    players={
        "rbA": {"position": "RB", "trade_value": 50.0}, "rbB": {"position": "RB", "trade_value": 20.0},
        "wrC": {"position": "WR", "trade_value": 5.0}, "rbD": {"position": "RB", "trade_value": 3.0},
        "wrE": {"position": "WR", "trade_value": 40.0}, "wrF": {"position": "WR", "trade_value": 15.0},
    },
    projections=_flat({"rbA": 10, "rbB": 9, "wrC": 5, "rbD": 4, "wrE": 12, "wrF": 11}),
    weeks=WEEKS, slots={"RB": 1, "WR": 1}, flex=0, superflex=0,
)


def test_package_helping_both_lineups_is_marked_both_gain_with_both_sides_numbers():
    # rbB for wrF. Me: WR slot 5 -> 11 = +6 a week; 2 regular weeks = 12, 1 playoff week = 6.
    # Them: RB slot 4 -> 9 = +5 a week; 10 regular, 5 playoff. Value: I lose 20 and gain 15.
    package = _find(scan_opponent(**BOTH)["packages"], ["rbB"], ["wrF"])
    assert package["both_gain"] is True
    assert package["my_regular_change"] == pytest.approx(12)
    assert package["my_playoff_change"] == pytest.approx(6)
    assert package["their_regular_change"] == pytest.approx(10)
    assert package["their_playoff_change"] == pytest.approx(5)
    assert package["my_trade_value_change"] == pytest.approx(-5)
    assert package["their_trade_value_change"] == pytest.approx(5)
    assert package["my_dropped"] == [] and package["their_dropped"] == []


def test_package_that_only_helps_me_is_kept_without_both_gain_and_shows_their_loss():
    # wrC for wrE. Me: WR 5 -> 12 = +7 a week (14 regular, 7 playoff).
    # Them: WR 12 -> 11 (wrF) with wrC on the bench = -1 a week, 3 weeks in all.
    package = _find(scan_opponent(**BOTH)["packages"], ["wrC"], ["wrE"])
    assert package["both_gain"] is False
    assert package["my_regular_change"] == pytest.approx(14)
    assert package["their_regular_change"] == pytest.approx(-2)
    assert package["their_playoff_change"] == pytest.approx(-1)


def test_package_that_costs_my_lineup_is_dropped():
    # rbA for rbD: my RB slot 10 -> 4, a loss; nothing kept may leave my total at or below zero.
    packages = scan_opponent(**BOTH)["packages"]
    assert _find(packages, ["rbA"], ["rbD"]) is None
    assert all(p["my_regular_change"] + p["my_playoff_change"] > 0 for p in packages)


def test_every_one_two_size_combination_is_scored():
    # 3 players a side: 3x3 1-for-1, 3x3 2-for-1, 3x3 1-for-2, 3x3 2-for-2 = 36.
    assert scan_opponent(**BOTH)["counts"]["scored"] == 36


def test_package_padded_with_my_bench_player_collapses_into_the_smaller_package():
    # rbB+wrC for wrF: wrC is on my bench after the trade (wrF 11 beats 5) and on theirs, so
    # neither lineup differs from rbB for wrF, which stays.
    packages = scan_opponent(**BOTH)["packages"]
    assert _find(packages, ["rbB"], ["wrF"]) is not None
    assert _find(packages, ["rbB", "wrC"], ["wrF"]) is None


def test_package_padded_with_a_bench_player_i_receive_collapses_too():
    # rbB for wrF+rbD: rbD (4) sits behind rbA for me, and they never start him once they hold rbB.
    packages = scan_opponent(**BOTH)["packages"]
    assert _find(packages, ["rbB"], ["rbD", "wrF"]) is None


def test_scan_counts_match_the_hand_enumeration_of_the_both_case():
    # Positive for me: 26. Of those, 12 are a smaller trade plus a bench player and collapse:
    # all four 2-for-1 (give a starter and a bench player for one WR), rbA or rbB for two players
    # where the extra one never starts (4), and rbA+wrC or rbB+wrC for rbD plus a WR (4).
    # Kept 14: six 1-for-1, five 1-for-2, three 2-for-2; both-gain 5: rbA or rbB for wrE or wrF,
    # and rbA+rbB for rbD+wrE (me +1 a week, them +5).
    counts = scan_opponent(**BOTH)["counts"]
    assert (counts["positive"], counts["collapsed"], counts["kept"], counts["both_gain"]) == (26, 12, 14, 5)


# Slots: two WR. Mine: w1 6, w2 5, roster limit 2. Theirs: x 10, y 9, z 1, limit 3.
SQUEEZE = dict(
    mine={"roster": ["w1", "w2"], "limit": 2},
    theirs={"roster": ["x", "y", "z"], "limit": 3},
    players={
        "w1": {"position": "WR", "trade_value": 20.0}, "w2": {"position": "WR", "trade_value": 10.0},
        "x": {"position": "WR", "trade_value": 30.0}, "y": {"position": "WR", "trade_value": 25.0},
        "z": {"position": "WR", "trade_value": 2.0},
    },
    projections=_flat({"w1": 6, "w2": 5, "x": 10, "y": 9, "z": 1}),
    weeks=WEEKS, slots={"WR": 2}, flex=0, superflex=0,
)


def test_one_for_two_whose_extra_player_starts_for_me_is_kept():
    # w1 for x+y: my WRs 6+5 = 11 -> 10+9 = 19, +8 a week. The smaller w1 for x is only +4, so y
    # matters and the package stays. Receiving a second player puts me at 3 of 2, so the lowest
    # trade_value player outside the trade (w2) is dropped: value -20 -10 +30 +25 = +25.
    package = _find(scan_opponent(**SQUEEZE)["packages"], ["w1"], ["x", "y"])
    assert package["my_regular_change"] == pytest.approx(16)
    assert package["my_playoff_change"] == pytest.approx(8)
    assert package["my_dropped"] == ["w2"]
    assert package["my_trade_value_change"] == pytest.approx(25)
    assert package["their_dropped"] == []


def test_kept_packages_are_exactly_those_that_raise_my_lineup():
    # Hand-enumerated: 1-for-1 w1<->x +4, w1<->y +3, w2<->x +5, w2<->y +4; 1-for-2 (roster limit 2
    # leaves me the two I receive) w1->x+y and w2->x+y +8; 2-for-2 w1+w2->x+y +8. Anything with z
    # leaves me at or below 11, and giving two for one leaves one WR starting.
    result = scan_opponent(**SQUEEZE)
    kept = {(tuple(p["give"]), tuple(p["get"])) for p in result["packages"]}
    assert kept == {
        (("w1",), ("x",)), (("w1",), ("y",)), (("w2",), ("x",)), (("w2",), ("y",)),
        (("w1",), ("x", "y")), (("w2",), ("x", "y")), (("w1", "w2"), ("x", "y")),
    }
    assert result["counts"]["scored"] == 18
    assert result["counts"]["kept"] == 7
    assert result["counts"]["both_gain"] == 0


def test_best_for_me_ranks_by_my_change_then_theirs_then_ids():
    # My totals over 3 weeks: +8 -> 24 (three packages), w2<->x 15, then two at 12, then 9.
    # Their totals break ties: w1+w2->x+y -24, w1->x+y -36, w2->x+y -39; w1<->x and w2<->y both -12.
    ranked = scan_opponent(**SQUEEZE)["packages"]
    order = [
        (tuple(p["give"]), tuple(p["get"]))
        for p in sorted(ranked, key=lambda p: p["best_for_me_rank"])
    ]
    assert order == [
        (("w1", "w2"), ("x", "y")), (("w1",), ("x", "y")), (("w2",), ("x", "y")),
        (("w2",), ("x",)), (("w1",), ("x",)), (("w2",), ("y",)), (("w1",), ("y",)),
    ]
    assert sorted(p["best_for_me_rank"] for p in ranked) == list(range(1, 8))


def _pkg(name, mine, theirs):
    return {
        "give": [name], "get": ["t_" + name],
        "my_regular_change": float(mine), "my_playoff_change": 0.0,
        "their_regular_change": float(theirs), "their_playoff_change": 0.0,
        "both_gain": mine > 0 and theirs > 0,
    }


def test_both_gain_ranks_by_the_smaller_change_and_best_for_me_by_mine():
    # (mine, theirs): a (10, 3), b (6, 8), c (9, 9), d (12, -4), e (4, 4), f (9, 10).
    # Both-gain by the smaller of the two: c 9, f 9, b 6, e 4, a 3; c and f tie on 9 and on my 9,
    # so their larger change puts f first. d is not both-gain.
    # Best for me by my change: d 12, a 10, then c and f at 9 (f first, theirs 10 > 9), b 6, e 4.
    packages = [
        _pkg("a", 10, 3), _pkg("b", 6, 8), _pkg("c", 9, 9), _pkg("d", 12, -4),
        _pkg("e", 4, 4), _pkg("f", 9, 10),
    ]
    ranked = {p["give"][0]: p for p in rank_packages(packages)}
    assert {k: v["both_gain_rank"] for k, v in ranked.items()} == {
        "f": 1, "c": 2, "b": 3, "e": 4, "a": 5, "d": None,
    }
    assert {k: v["best_for_me_rank"] for k, v in ranked.items()} == {
        "d": 1, "a": 2, "f": 3, "c": 4, "b": 5, "e": 6,
    }


def test_both_gain_tie_on_smaller_and_my_change_goes_to_the_larger_change_for_them():
    ranked = {p["give"][0]: p for p in rank_packages([_pkg("g", 9, 9), _pkg("h", 9, 20)])}
    assert ranked["h"]["both_gain_rank"] == 1 and ranked["g"]["both_gain_rank"] == 2


# --- the league-level step: frames in, one row per kept package out -------------------------

def _roster(team_id, name, mine, rows):
    return [
        {"team_id": team_id, "team_name": name, "is_mine": mine, "player_id": pid,
         "position": pos, "status": status}
        for pid, pos, status in rows
    ]


def _league(extra_mine=(), extra_theirs=()):
    rosters = pd.DataFrame(
        _roster(1, "Me", True, [("w1", "WR", "active"), ("w2", "WR", "active"), *extra_mine])
        + _roster(2, "Them", False, [
            ("x", "WR", "active"), ("y", "WR", "active"), ("z", "WR", "active"), *extra_theirs,
        ])
        + _roster(3, "Third", False, [("u", "WR", "active"), ("v", "WR", "active")])
    )
    points = {"w1": 6, "w2": 5, "x": 10, "y": 9, "z": 1, "u": 8, "v": 7, "star": 99, "k1": 1}
    projections = pd.DataFrame(
        [{"player_id": pid, "week": w, "points": pts} for pid, pts in points.items() for w in WEEKS]
    )
    trade_values = pd.DataFrame({
        "player_id": ["w1", "w2", "x", "y", "z", "u", "v", "star"],
        "trade_value": [20.0, 10.0, 30.0, 25.0, 2.0, 12.0, 11.0, 90.0],
    })
    return dict(
        rosters=rosters, projections=projections, trade_values=trade_values, active_slots=2,
        slots={"WR": 2}, flex=0, superflex=0, as_of_week=10,
    )


def _row(frame, opponent, give, get):
    rows = [
        row for _, row in frame.iterrows()
        if row["opponent_team_id"] == opponent
        and list(row["give_ids"]) == give and list(row["get_ids"]) == get
    ]
    return rows[0] if rows else None


def test_league_rows_carry_the_package_both_sides_changes_drops_and_value():
    frame, _ = suggestions_for_league(**_league())
    row = _row(frame, 2, ["w1"], ["x", "y"])
    assert row["opponent_team_name"] == "Them"
    assert row["my_regular_change"] == pytest.approx(16) and row["my_playoff_change"] == pytest.approx(8)
    assert list(row["my_dropped"]) == ["w2"]
    assert row["my_trade_value_change"] == pytest.approx(25)
    # Them: x+y 19 -> z+w1 = 1+6 = 7, -12 a week; they hold 3 of a limit of 3 and end at 2.
    assert row["their_regular_change"] == pytest.approx(-24)
    assert row["their_playoff_change"] == pytest.approx(-12)
    assert list(row["their_dropped"]) == []
    assert row["their_trade_value_change"] == pytest.approx(-35)  # -30 -25 +20
    assert not row["both_gain"] and pd.isna(row["both_gain_rank"])
    assert (frame["my_regular_change"] + frame["my_playoff_change"] > 0).all()


def test_each_opponent_is_scanned_and_ranked_on_its_own():
    # Third (u 8, v 7): w1+w2 -> u+v is +4 a week for me and the least bad for them (-4 a week).
    frame, _ = suggestions_for_league(**_league())
    assert set(frame["opponent_team_id"]) == {2, 3}
    third = frame[frame["opponent_team_id"] == 3].sort_values("best_for_me_rank")
    assert list(third["best_for_me_rank"]) == list(range(1, len(third) + 1))
    assert list(third.iloc[0]["give_ids"]) == ["w1", "w2"] and list(third.iloc[0]["get_ids"]) == ["u", "v"]
    assert third.iloc[0]["opponent_team_name"] == "Third"
    assert frame[frame["opponent_team_id"] == 2]["best_for_me_rank"].min() == 1


def test_reserve_and_unresolved_players_never_appear_in_a_package():
    league = _league(extra_theirs=[("star", "WR", "reserve"), (None, "WR", "active")])
    frame, _ = suggestions_for_league(**league)
    named = {pid for ids in frame["get_ids"] for pid in ids} | {pid for ids in frame["give_ids"] for pid in ids}
    assert "star" not in named and None not in named


def test_active_kicker_counts_against_the_skill_roster_limit():
    # active_slots 3 with one active kicker leaves 2 for skill players, so receiving two for one
    # still forces the drop of w2, exactly as when the league had 2 active slots and no kicker.
    league = _league(extra_mine=[("k1", "K", "active")])
    league["active_slots"] = 3
    frame, _ = suggestions_for_league(**league)
    row = _row(frame, 2, ["w1"], ["x", "y"])
    assert list(row["my_dropped"]) == ["w2"]


def test_league_without_my_team_refuses():
    league = _league()
    league["rosters"]["is_mine"] = False
    with pytest.raises(ValueError, match="my team"):
        suggestions_for_league(**league)


def test_league_counts_sum_every_opponent_scan():
    # Them, 2 players against 3: 6 one-for-one, 3 two-for-one, 6 one-for-two, 3 two-for-two = 18.
    # Third, 2 against 2: 4 + 2 + 2 + 1 = 9.
    _, counts = suggestions_for_league(**_league())
    assert counts["scored"] == 27
