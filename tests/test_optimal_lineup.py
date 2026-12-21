"""Combining the roster, the slot-filler and weekly projections into one lineup — issue #89, under
the lineup-optimizer epic (#86).

Every fixture is hand-built and small, in the same spirit as `test_lineup_fill.py` and
`test_my_roster.py`: no warehouse, no DataFrame read from disk, so each expected value can be
checked by hand.
"""

import pandas as pd

from src.gold.lineup_fill import fill_lineup
from src.gold.optimal_lineup import (
    apply_specialist_projections,
    backfill_unprojected,
    bench_rows,
    flag_close_calls,
    resolve_player_ids,
    split_by_projection,
)


def roster(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["league_key", "platform_player_id", "player_name", "position"])


def identity(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["player_id", "sleeper_id", "espn_id"])


def roster_ids(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(
        rows,
        columns=["league_key", "platform_player_id", "player_name", "position", "player_id"],
    )


def projections(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["player_id", "points"])


def missing(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["player_id", "player_name", "position"])


# 1. A Sleeper roster row resolves to the warehouse-wide player_id through draft_board's sleeper_id
#    column, not through its own platform ID directly.
def test_sleeper_roster_resolves_via_sleeper_id():
    resolved = resolve_player_ids(
        roster({"league_key": "sleeper", "platform_player_id": "100", "player_name": "A Back",
                "position": "RB"}),
        identity({"player_id": "00-1111", "sleeper_id": "100", "espn_id": "900"}),
    )

    assert resolved["player_id"].tolist() == ["00-1111"]


# 2. An ESPN roster row resolves the same way, through espn_id instead.
def test_espn_roster_resolves_via_espn_id():
    resolved = resolve_player_ids(
        roster({"league_key": "espn", "platform_player_id": "900", "player_name": "A Back",
                "position": "RB"}),
        identity({"player_id": "00-1111", "sleeper_id": "100", "espn_id": "900"}),
    )

    assert resolved["player_id"].tolist() == ["00-1111"]


# 3. A platform ID the identity crosswalk doesn't cover resolves to a null player_id rather than
#    being dropped — it still needs to reach the "missing a projection" report downstream.
def test_unmatched_platform_id_resolves_to_null_player_id():
    resolved = resolve_player_ids(
        roster({"league_key": "sleeper", "platform_player_id": "999", "player_name": "Deep Bench",
                "position": "WR"}),
        identity({"player_id": "00-1111", "sleeper_id": "100", "espn_id": "900"}),
    )

    assert pd.isna(resolved["player_id"].iloc[0])


# 4. A resolved player with a projection this week becomes a fill_lineup candidate.
def test_player_with_a_projection_becomes_a_candidate():
    candidates, missing = split_by_projection(
        roster_ids({"league_key": "sleeper", "platform_player_id": "100", "player_name": "A Back",
                    "position": "RB", "player_id": "00-1111"}),
        projections({"player_id": "00-1111", "points": 12.5}),
    )

    assert candidates == [("00-1111", "RB", 12.5)]
    assert missing.empty


# 5. A resolved player with no weekly_projections row this week (a bye, or a position no weekly
#    source prices) is reported by name, not handed to fill_lineup as a 0. His player_id is carried
#    through too, so backfill_unprojected can still seat him if he's the only candidate for his slot.
def test_player_with_no_projection_row_is_reported_not_zeroed():
    candidates, missing = split_by_projection(
        roster_ids({"league_key": "sleeper", "platform_player_id": "100", "player_name": "On Bye",
                    "position": "RB", "player_id": "00-1111"}),
        projections(),
    )

    assert candidates == []
    assert missing["player_name"].tolist() == ["On Bye"]
    assert missing["player_id"].tolist() == ["00-1111"]


# 6. A roster row the identity crosswalk never resolved is reported the same way, by the name
#    already carried on the roster — it never had a player_id to look a projection up with.
def test_player_with_unresolved_id_is_reported_not_zeroed():
    candidates, missing = split_by_projection(
        roster_ids({"league_key": "sleeper", "platform_player_id": "999",
                    "player_name": "Deep Bench", "position": "WR", "player_id": None}),
        projections(),
    )

    assert candidates == []
    assert missing["player_name"].tolist() == ["Deep Bench"]
    assert pd.isna(missing["player_id"].iloc[0])


# Sleeper's own label for a team defense, 'DEF', rides through my_roster unchanged, while every
# league's defense slot is keyed 'DST' (league_settings.dst_slots). A projected Sleeper defense
# still starts in DST1, as the ESPN league's D/ST does.
def test_sleeper_def_roster_row_starts_in_the_dst_slot():
    candidates, _ = split_by_projection(
        roster_ids({"league_key": "sleeper", "platform_player_id": "NO", "player_name": "NO",
                    "position": "DEF", "player_id": "NO"}),
        projections({"player_id": "NO", "points": 5.52}),
    )

    assignment, total = fill_lineup(candidates, {"DST": 1}, 0, 0)

    assert assignment == {"DST1": "NO"}
    assert total == 5.52


# The same defense with no projection this week is the only candidate for DST1, so it is backfilled
# there exactly as the ESPN league's unprojected D/ST would be.
def test_unprojected_sleeper_def_is_backfilled_into_the_dst_slot():
    _, missing = split_by_projection(
        roster_ids({"league_key": "sleeper", "platform_player_id": "NO", "player_name": "NO",
                    "position": "DEF", "player_id": "NO"}),
        projections(),
    )

    assignment = backfill_unprojected({"DST1": None}, {"DST": 1}, missing)

    assert assignment == {"DST1": "NO"}


# 7. A starter with no bench player eligible for his slot at all is never a close call.
def test_no_bench_alternative_is_not_a_close_call():
    rows = flag_close_calls({"RB1": "rb1"}, [("rb1", "RB", 20.0)])

    row = rows.iloc[0]
    assert not row["is_close_call"]
    assert pd.isna(row["bench_player_id"])


# 8. A benched player within the margin (a field goal's worth of points) is a close call, and both
#    players are named on the row.
def test_bench_player_within_margin_flags_close_call_naming_both():
    rows = flag_close_calls(
        {"RB1": "rb1"}, [("rb1", "RB", 20.0), ("rb2", "RB", 18.0)],
    )

    row = rows.iloc[0]
    assert row["is_close_call"]
    assert row["bench_player_id"] == "rb2"
    assert row["bench_projected_points"] == 18.0


# 9. A benched player beyond the margin is not flagged.
def test_bench_player_beyond_margin_is_not_flagged():
    rows = flag_close_calls(
        {"RB1": "rb1"}, [("rb1", "RB", 20.0), ("rb2", "RB", 16.0)],
    )

    assert not rows.iloc[0]["is_close_call"]


# 10. A FLEX slot's bench comparison pool is RB/WR/TE leftover only — a benched QB doesn't count,
#     mirroring fill_lineup's own FLEX eligibility.
def test_flex_bench_pool_excludes_non_flex_positions():
    rows = flag_close_calls(
        {"FLEX1": "rb1"}, [("rb1", "RB", 10.0), ("qb1", "QB", 9.0)],
    )

    assert not rows.iloc[0]["is_close_call"]


# 11. A SUPERFLEX slot's bench pool includes leftover QB, mirroring fill_lineup's own superflex
#     eligibility.
def test_superflex_bench_pool_includes_leftover_qb():
    rows = flag_close_calls(
        {"SUPERFLEX1": "qb1"}, [("qb1", "QB", 25.0), ("qb2", "QB", 23.0)],
    )

    row = rows.iloc[0]
    assert row["is_close_call"]
    assert row["bench_player_id"] == "qb2"


# 12. A slot fill_lineup left empty (too few eligible players) is never a close call — nothing to
#     compare a bench player against.
def test_empty_slot_is_never_a_close_call():
    rows = flag_close_calls({"WR1": None}, [("rb1", "RB", 10.0)])

    row = rows.iloc[0]
    assert not row["is_close_call"]
    assert row["player_id"] is None


# 13. A candidate fill_lineup started is never listed on the bench — the same `assignment` that
#     seats him is what excludes him here.
def test_started_candidate_is_not_on_the_bench():
    rows = bench_rows(
        [("rb1", "RB", 20.0)], {"RB1": "rb1"}, missing(), {"rb1": "A Back"},
    )

    assert rows.empty


# 14. A candidate fill_lineup passed over shows up on the bench with his own projected points, so
#     "by how much" is visible next to a starter at the same position.
def test_unstarted_candidate_is_on_the_bench_with_his_points():
    rows = bench_rows(
        [("rb1", "RB", 20.0), ("rb2", "RB", 14.0)], {"RB1": "rb1"}, missing(),
        {"rb1": "A Back", "rb2": "Backup Back"},
    )

    row = rows.iloc[0]
    assert row["player_id"] == "rb2"
    assert row["player_name"] == "Backup Back"
    assert row["position"] == "RB"
    assert row["projected_points"] == 14.0


# 15. A roster player `split_by_projection` pulled out for missing a projection lands on the bench
#     too, with a null `projected_points` rather than vanishing or reading as a real 0.
def test_missing_projection_player_is_on_the_bench_with_null_points():
    rows = bench_rows(
        [], {}, missing({"player_id": "rb9", "player_name": "On Bye", "position": "RB"}), {},
    )

    row = rows.iloc[0]
    assert row["player_id"] is None
    assert row["player_name"] == "On Bye"
    assert row["position"] == "RB"
    assert pd.isna(row["projected_points"])


# 16. A dedicated slot fill_lineup left completely empty is seated by the one unprojected roster
#     player at that position — the ESPN league's punter, who no weekly source ever prices.
def test_backfill_seats_the_only_unprojected_player_at_the_position():
    assignment = backfill_unprojected(
        {"P1": None}, {"P": 1},
        missing({"player_id": "punter1", "player_name": "A Punter", "position": "P"}),
    )

    assert assignment == {"P1": "punter1"}


# 17. A slot fill_lineup already filled from a real projection is never overwritten by an
#     unprojected player at the same position, even if one is sitting on the bench.
def test_backfill_never_overwrites_an_already_filled_slot():
    assignment = backfill_unprojected(
        {"RB1": "rb1"}, {"RB": 1},
        missing({"player_id": "rb2", "player_name": "Backup Back", "position": "RB"}),
    )

    assert assignment == {"RB1": "rb1"}


# 18. A missing row with no resolved player_id (the identity crosswalk never caught up) can't seat
#     anyone — there's no real identity to put in the slot.
def test_backfill_skips_a_row_with_no_resolved_player_id():
    assignment = backfill_unprojected(
        {"P1": None}, {"P": 1},
        missing({"player_id": None, "player_name": "Unresolved Punter", "position": "P"}),
    )

    assert assignment == {"P1": None}


# 19. Backfill only ever considers positions named in `slots` (the dedicated ones) — an empty FLEX
#     slot is never filled from an unprojected RB, since more than one position could fill FLEX and
#     picking one would be a guess, not "there was no one else."
def test_backfill_does_not_touch_flex_slots():
    assignment = backfill_unprojected(
        {"FLEX1": None}, {"RB": 0},
        missing({"player_id": "rb1", "player_name": "A Back", "position": "RB"}),
    )

    assert assignment == {"FLEX1": None}


# 20. Two open slots at the same position with two unprojected candidates both get filled, in
#     deterministic (player_id) order — the same tiebreak fill_lineup itself uses.
def test_backfill_fills_multiple_open_slots_deterministically():
    assignment = backfill_unprojected(
        {"P1": None, "P2": None}, {"P": 2},
        missing(
            {"player_id": "punter2", "player_name": "B Punter", "position": "P"},
            {"player_id": "punter1", "player_name": "A Punter", "position": "P"},
        ),
    )

    assert assignment == {"P1": "punter1", "P2": "punter2"}


# 21. A missing row backfill_unprojected seated into the lineup is not also listed as an unresolved
#     bench player — he's a starter now, not a starter *and* a bench mystery.
def test_backfilled_starter_is_not_also_listed_as_unresolved_bench():
    rows = bench_rows(
        [], {"P1": "punter1"},
        missing({"player_id": "punter1", "player_name": "A Punter", "position": "P"}),
        {"punter1": "A Punter"},
    )

    assert rows.empty


def weekly(*rows) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["player_id", "week", "position", "sleeper_points"])


def specialists(*rows) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["player_id", "week", "position", "projected_points"])


def test_model_replaces_sleepers_kicker_number_in_the_weeks_it_covers():
    out = apply_specialist_projections(
        weekly(("boswell", 15, "K", 7.78), ("boswell", 17, "K", 7.5), ("qb", 15, "QB", 18.0)),
        specialists(("boswell", 15, "K", 7.9), ("stevens", 15, "K", 8.4), ("dickson", 15, "P", 10.5)),
    )
    rows = {(r.player_id, r.week): (r.points, r.projection_source) for r in out.itertuples()}
    assert rows == {
        ("boswell", 15): (7.9, "vegas_model"),
        ("stevens", 15): (8.4, "vegas_model"),
        ("dickson", 15): (10.5, "vegas_model"),
        ("boswell", 17): (7.5, "sleeper"),
        ("qb", 15): (18.0, "sleeper"),
    }


def test_kicker_the_model_skips_does_not_fall_back_to_sleepers_number():
    # Mixing the two scales inside one week would rank them against each other.
    out = apply_specialist_projections(
        weekly(("bye_kicker", 15, "K", 8.0)),
        specialists(("stevens", 15, "K", 8.4)),
    )
    assert out["player_id"].tolist() == ["stevens"]


# The lineup and bench rows carry the player's injury label for that league and week (the captain:
# a status badge on Lineup, and a warning for an Out or IR starter), null for an empty slot or a
# player nobody reports on.
def test_rows_carry_the_injury_label_for_their_league_and_week():
    import pandas as pd

    from src.gold.optimal_lineup import attach_injury_status

    rows = pd.DataFrame({
        "league_key": ["sleeper", "sleeper", "espn", "sleeper"],
        "week": [15, 15, 15, 16],
        "player_id": ["00-A", None, "00-A", "00-A"],
    })
    status = pd.DataFrame({
        "league_key": ["sleeper"], "season": [2026], "week": [15], "player_id": ["00-A"],
        "injury_status": ["IR"], "injury_status_source": ["sleeper"],
    })

    out = attach_injury_status(rows.assign(season=2026), status)

    assert out["injury_status"].fillna("none").tolist() == ["IR", "none", "none", "none"]
    assert out["injury_status_source"].fillna("none").tolist() == ["sleeper", "none", "none", "none"]


# A missing-projection bench row keeps a blank `player_id` but its injury label still joins through
# the resolved id, so an IR player with no projection shows why.
def test_a_missing_projection_bench_row_still_carries_the_injury_label():
    from src.gold.optimal_lineup import attach_injury_status

    bench = bench_rows(
        [], {}, missing({"player_id": "rb9", "player_name": "Hurt Back", "position": "RB"}), {},
    ).assign(league_key="sleeper", season=2026, week=15)
    status = pd.DataFrame({
        "league_key": ["sleeper"], "season": [2026], "week": [15], "player_id": ["rb9"],
        "injury_status": ["IR"], "injury_status_source": ["sleeper"],
    })

    row = attach_injury_status(bench, status, "status_player_id").iloc[0]

    assert row["player_id"] is None
    assert (row["injury_status"], row["injury_status_source"]) == ("IR", "sleeper")
