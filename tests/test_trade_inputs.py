"""The `trade_inputs` export payload and each league's roster limits and trade deadline — the trade-tool epic (#113). Pure: frames and a league settings row in, a JSON-ready dict out.

Limit expectations are the two real leagues' own raw settings: Sleeper's roster_positions has 15
entries (10 starters + 5 BN) with one reserve slot and `trade_deadline` 11; ESPN's lineupSlotCounts
sum to 17 outside slot 21 (IR), IR holds 2, and the deadline is an epoch-millisecond date.
"""

import gzip
import json
import random

import pandas as pd
import pytest

from src.export.trade_inputs import (
    player_bye_weeks,
    scoring_projections,
    check_budget,
    espn_limits,
    sleeper_limits,
    trade_inputs_payload,
)

SLEEPER_LEAGUE = pd.Series({
    "roster_positions": ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "SUPER_FLEX", "K", "DEF",
                         "BN", "BN", "BN", "BN", "BN"],
    "settings.reserve_slots": 1,
    "settings.trade_deadline": 11,
})
ESPN_LEAGUE = pd.Series({
    **{f"settings.rosterSettings.lineupSlotCounts.{slot}": count for slot, count in {
        0: 1, 1: 0, 2: 2, 3: 0, 4: 2, 5: 0, 6: 1, 7: 0, 8: 0, 9: 0, 10: 0, 11: 0, 12: 0, 13: 0,
        14: 0, 15: 0, 16: 1, 17: 1, 18: 1, 19: 0, 20: 7, 21: 2, 22: 0, 23: 1, 24: 0}.items()},
    "settings.tradeSettings.deadlineDate": 1796230800000,
})


# 1. Sleeper: 15 active plus 1 reserve, deadline is a week.
def test_sleeper_limits():
    assert sleeper_limits(SLEEPER_LEAGUE) == {
        "active_slots": 15, "reserve_slots": 1,
        "trade_deadline_week": 11, "trade_deadline_date": None,
    }


# 2. ESPN: 17 active plus 2 IR, deadline is a date (UTC, from epoch milliseconds).
def test_espn_limits():
    assert espn_limits(ESPN_LEAGUE) == {
        "active_slots": 17, "reserve_slots": 2,
        "trade_deadline_week": None, "trade_deadline_date": "2026-12-02T17:00:00Z",
    }


def rostered(*rows: tuple) -> pd.DataFrame:
    """(team_id, platform_player_id, player_id, player_name, position, status)"""
    return pd.DataFrame(rows, columns=[
        "team_id", "platform_player_id", "player_id", "player_name", "position", "status",
    ])


def free(*rows: tuple) -> pd.DataFrame:
    """(player_id, player_name, position)"""
    return pd.DataFrame(rows, columns=["player_id", "player_name", "position"])


def proj(**by_player: dict[int, float]) -> pd.DataFrame:
    return pd.DataFrame(
        [{"player_id": p, "week": w, "points": v} for p, ws in by_player.items() for w, v in ws.items()],
        columns=["player_id", "week", "points"],
    )


LIMITS = {"active_slots": 15, "reserve_slots": 1,
          "trade_deadline_week": 11, "trade_deadline_date": None}


# 3. Each player carries one number per remaining week, as-of through 17, null on a bye; weeks
#    outside that range are not carried.
def test_players_carry_a_projection_per_remaining_week():
    payload = trade_inputs_payload(
        "sleeper", 2026, 15,
        rostered((1, "100", "00-A", "A Back", "RB", "active")),
        free(),
        proj(**{"00-A": {14: 9.0, 15: 10.0, 17: 12.0, 18: 99.0}}),
        LIMITS,
    )

    assert payload["weeks"] == [15, 16, 17]
    assert payload["players"][0]["points"] == [10.0, None, 12.0]


# 4. Rostered skill players are in with their team and status; kickers and defenses are not.
def test_rostered_skill_players_only():
    payload = trade_inputs_payload(
        "sleeper", 2026, 10,
        rostered(
            (1, "100", "00-A", "A Back", "RB", "active"),
            (1, "300", "00-C", "Hurt Back", "RB", "reserve"),
            (1, "HOU", "HOU", "HOU", "DST", "active"),
            (2, "K9", "00-K", "A Kicker", "K", "active"),
        ),
        free(), proj(), LIMITS,
    )

    got = [(p["player_name"], p["team_id"], p["status"]) for p in payload["players"]]
    assert got == [("A Back", 1, "active"), ("Hurt Back", 1, "reserve")]


# 5. A rostered player with no resolved player_id is still listed, with every week null — he is
#    on a roster and cannot be projected, which is information, not an omission.
def test_unresolved_rostered_player_is_listed_with_null_weeks():
    payload = trade_inputs_payload(
        "espn", 2026, 16,
        rostered((1, "555", None, "Mystery Man", "WR", "active")),
        free(), proj(), LIMITS,
    )

    only = payload["players"][0]
    assert only["player_id"] is None
    assert only["points"] == [None, None]


# 6. Free agents come from waiver_rankings with no team and status free_agent; one without a
#    player_id has no projection to hold and is left out.
def test_free_agents_with_ids_only():
    payload = trade_inputs_payload(
        "sleeper", 2026, 17,
        rostered(),
        free(("00-F", "Free Agent", "WR"), (None, "Nobody Knows", "WR")),
        proj(**{"00-F": {17: 6.5}}),
        LIMITS,
    )

    assert [(p["player_name"], p["team_id"], p["status"], p["points"]) for p in payload["players"]] == [
        ("Free Agent", None, "free_agent", [6.5]),
    ]


# 7. The file names its own key and carries the league's limits as given.
def test_payload_names_its_key_and_limits():
    payload = trade_inputs_payload("espn", 2026, 10, rostered(), free(), proj(), LIMITS)

    assert (payload["league_key"], payload["season"], payload["week"]) == ("espn", 2026, 10)
    assert payload["limits"] == LIMITS


# 8. The payload budget: a file whose gzip size passes the limit is refused with its name, so a
#    page that fits today cannot quietly stop fitting (docs/export-format-spike.md).
def test_budget_refuses_an_oversized_file():
    small = json.dumps({"a": 1})
    check_budget("trade_inputs/sleeper/2026-10.json", small)

    rng = random.Random(7)
    noise = json.dumps([[rng.random() for _ in range(50)] for _ in range(4000)])
    assert len(gzip.compress(noise.encode())) > 100_000
    with pytest.raises(ValueError, match="2026-10"):
        check_budget("trade_inputs/sleeper/2026-10.json", noise, max_gzip_bytes=100_000)


def injuries(*rows: tuple) -> pd.DataFrame:
    """(player_id, injury_status, injury_status_source[, reported]); reported defaults to true."""
    return pd.DataFrame(
        [(*row, True) if len(row) == 3 else row for row in rows],
        columns=["player_id", "injury_status", "injury_status_source", "reported"],
    )


# 8. The Trades page shows each player's injury status: rostered players and free agents carry
#    the label and its source from `player_injury_status`, and a player with none carries null.
def test_players_carry_their_injury_status_and_source():
    payload = trade_inputs_payload(
        "sleeper", 2026, 10,
        rostered(
            (1, "100", "00-A", "A Back", "RB", "active"),
            (1, "200", "00-B", "B Back", "RB", "active"),
            (1, "555", None, "Mystery Man", "WR", "active"),
        ),
        free(("00-F", "Free Agent", "WR")), proj(), LIMITS,
        injuries(("00-A", "IR", "sleeper"), ("00-F", "Out", "espn")),
    )

    got = {p["player_name"]: (p["injury_status"], p["injury_status_source"]) for p in payload["players"]}
    assert got == {
        "A Back": ("IR", "sleeper"), "B Back": (None, None), "Mystery Man": (None, None),
        "Free Agent": ("Out", "espn"),
    }


# 9. `unprojected_weeks`: the remaining weeks a player has no projection for that the page cannot
#    explain — not a bye (`bye_weeks`), and not the week a *reported* Out/IR status covers. That
#    week he is simply not a starter (no number, so he seats nowhere and cannot hide a teammate's
#    missing projection), whatever stale number a source still carries; later weeks stay unknown.
#    A status carried forward from an earlier week (`reported` false, as in an as-of override of a
#    later week) is only a badge: the projection stands. A player with no resolved id has no
#    projection to find, so every remaining week is unprojected.
def test_unprojected_weeks_exclude_byes_and_the_reported_unavailable_week():
    payload = trade_inputs_payload(
        "sleeper", 2026, 15,
        rostered(
            (1, "100", "00-A", "A Back", "RB", "active"),
            (1, "200", "00-B", "B Back", "RB", "active"),
            (1, "300", "00-C", "C Back", "RB", "active"),
            (1, "400", "00-D", "D Back", "RB", "active"),
            (1, "500", "00-E", "E Back", "RB", "active"),
            (1, "555", None, "Mystery Man", "WR", "active"),
        ),
        free(), pd.DataFrame(
            [("00-A", 15, 9.0), ("00-A", 17, 8.0), ("00-C", 15, 7.5), ("00-D", 15, 6.0),
             ("00-D", 17, 5.0), ("00-E", 15, 4.0), ("00-E", 16, 3.0)],
            columns=["player_id", "week", "points"],
        ),
        LIMITS,
        injuries(("00-C", "IR", "sleeper"), ("00-D", "Questionable", "espn"),
                 ("00-E", "Out", "sleeper", False)),
        bye_weeks={"00-A": {16}},
    )

    by_name = {p["player_name"]: p for p in payload["players"]}
    assert {n: p["unprojected_weeks"] for n, p in by_name.items()} == {
        "A Back": [],
        "B Back": [15, 16, 17],
        "C Back": [16, 17],
        "D Back": [16],
        "E Back": [17],
        "Mystery Man": [15, 16, 17],
    }
    assert by_name["C Back"]["points"] == [None, None, None]
    assert by_name["D Back"]["points"] == [6.0, None, 5.0]
    assert by_name["A Back"]["points"] == [9.0, None, 8.0]
    assert by_name["E Back"]["points"] == [4.0, 3.0, None]
    assert by_name["E Back"]["injury_status"] == "Out"


# 10. Suggested Trades and Trade Targets score from `scoring_projections`, so a reported Out/IR
#     player's as-of week is dropped there exactly as in the calculator's payload, and nothing
#     else is: another week, a carried-forward label and a healthy player keep their numbers.
def test_scoring_projections_drops_only_a_reported_unavailable_players_as_of_week():
    projections = pd.DataFrame(
        [("00-C", 15, 7.5), ("00-C", 16, 6.0), ("00-E", 15, 4.0), ("00-F", 15, 3.0)],
        columns=["player_id", "week", "points"],
    )
    status = injuries(("00-C", "IR", "sleeper"), ("00-E", "Out", "sleeper", False))

    got = scoring_projections(projections, status, 15)

    assert sorted(zip(got["player_id"], got["week"])) == [
        ("00-C", 16), ("00-E", 15), ("00-F", 15),
    ]


# 8. A player's bye is the bye of the team he is on that week (`weekly_projections.team`), not the
#    team the preseason board carried: a player who moved from a team with a week-7 bye to one with
#    a week-10 bye has week 10, never week 7. Captain's choice on the bye-label review.
def weekly_teams(*rows: tuple) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["player_id", "week", "team"])


TEAM_BYES = {"BUF": 7, "KC": 10, "DAL": 7}


def test_a_moved_player_gets_the_bye_of_the_team_he_is_on_that_week():
    weekly = weekly_teams(
        ("00-M", 2, "BUF"), ("00-M", 3, "BUF"), ("00-M", 6, "KC"), ("00-M", 8, "KC"),
        ("00-S", 2, "BUF"), ("00-S", 8, "BUF"),
    )

    assert player_bye_weeks(weekly, TEAM_BYES) == {"00-M": {10}, "00-S": {7}}


def test_a_player_who_moves_after_a_bye_keeps_that_bye_and_not_the_new_teams_earlier_one():
    weekly = weekly_teams(("00-L", 5, "BUF"), ("00-L", 8, "BUF"), ("00-L", 11, "KC"))

    assert player_bye_weeks(weekly, TEAM_BYES) == {"00-L": {7}}


def test_a_bye_is_not_guessed_across_a_team_change_with_no_row_that_week():
    weekly = weekly_teams(("00-G", 6, "BUF"), ("00-G", 8, "KC"), ("00-H", 6, "BUF"), ("00-H", 8, "BUF"))

    assert player_bye_weeks(weekly, TEAM_BYES) == {"00-G": {10}, "00-H": {7}}


def test_exported_unprojected_weeks_keep_the_warning_where_the_weekly_team_is_unknown():
    # G has BUF in week 6 and KC in week 8 and nothing in week 7 (BUF's bye): his team that week
    # is unknown, so week 7 stays unprojected. H is on BUF either side, so week 7 is a confirmed bye.
    weekly = weekly_teams(("00-G", 6, "BUF"), ("00-G", 8, "KC"), ("00-H", 6, "BUF"), ("00-H", 8, "BUF"))
    payload = trade_inputs_payload(
        "sleeper", 2026, 6,
        rostered(
            (1, "100", "00-G", "G Back", "RB", "active"),
            (1, "200", "00-H", "H Back", "RB", "active"),
        ),
        free(),
        pd.DataFrame(
            [("00-G", 6, 5.0), ("00-G", 8, 5.0), ("00-H", 6, 5.0), ("00-H", 8, 5.0)],
            columns=["player_id", "week", "points"],
        ),
        LIMITS, None, bye_weeks=player_bye_weeks(weekly, TEAM_BYES),
    )

    by_name = {p["player_name"]: p["unprojected_weeks"] for p in payload["players"]}
    assert 7 in by_name["G Back"] and 7 not in by_name["H Back"]


def test_a_player_with_no_team_or_an_unknown_team_has_no_bye():
    weekly = weekly_teams(("00-N", 3, None), ("00-U", 3, "XXX"))

    assert player_bye_weeks(weekly, TEAM_BYES) == {}
