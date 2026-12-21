"""The Matchup page's numbers — my projected optimal lineup total against my opponent's, weeks 16
and 17 (the captain's ask, filed as GOD-54's matchup-page part).

Written before `src/gold/matchup.py`. Every fixture is hand-built so each expected value can be
added up by eye, as in `test_optimal_lineup.py`. The three intents tested here are the ask's own:
each total equals the sum of that side's optimal lineup; bye and elimination states; an
unprojected starter is flagged.
"""

import json

import pandas as pd
import pytest

from src.export.shape import to_json_rows
from src.gold.matchup import (
    bracket_field,
    bracket_losers,
    bracket_pairings,
    espn_losers,
    espn_pairings,
    league_rows,
    lineup_summary,
    lost_playoff_week,
    matchup_row,
    team_projection,
    week_state,
)
from src.gold.optimal_lineup import apply_specialist_projections
from src.silver.sleeper import flatten_bracket

SLOTS = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "K": 1, "DST": 1, "P": 0}


def roster(*rows: tuple) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["player_id", "player_name", "position"])


def points(**by_id: float) -> pd.DataFrame:
    return pd.DataFrame({"player_id": list(by_id), "points": list(by_id.values())})


# --- each total equals the sum of that side's optimal lineup --------------------------------------

def test_total_is_the_sum_of_the_filled_lineup_and_leaves_the_bench_out():
    team = roster(
        ("q1", "Quinn", "QB"), ("r1", "Rex", "RB"), ("r2", "Ray", "RB"), ("r3", "Ron", "RB"),
        ("w1", "Wes", "WR"), ("w2", "Walt", "WR"), ("t1", "Tom", "TE"),
        ("k1", "Kip", "K"), ("d1", "Dee", "DEF"),
    )
    pts = points(q1=20.0, r1=15.0, r2=10.0, r3=4.0, w1=12.0, w2=9.0, t1=8.0, k1=7.0, d1=6.0)
    result = team_projection(team, pts, SLOTS, flex=1, superflex=0)
    # QB 20 + RB 15 + 10 + WR 12 + 9 + TE 8 + FLEX (best leftover, Ron) 4 + K 7 + DST 6; the
    # sleeper label DEF seats the defence slot rather than leaving it empty.
    assert result["total"] == 91.0
    assert result["open_slots"] == 0
    assert result["unprojected"] == []


def test_a_second_team_is_filled_by_the_same_rules_in_superflex():
    team = roster(("q1", "Quinn", "QB"), ("q2", "Quill", "QB"), ("r1", "Rex", "RB"))
    pts = points(q1=20.0, q2=18.0, r1=5.0)
    slots = {"QB": 1, "RB": 1, "WR": 0, "TE": 0, "K": 0, "DST": 0, "P": 0}
    result = team_projection(team, pts, slots, flex=0, superflex=1)
    assert result["total"] == 20.0 + 5.0 + 18.0


def test_kickers_and_punters_use_the_in_house_model_where_it_covers_the_week():
    weekly = pd.DataFrame({
        "player_id": ["k1", "k2"], "week": [16, 16], "position": ["K", "K"],
        "sleeper_points": [11.0, 3.0],
    })
    model = pd.DataFrame({
        "player_id": ["k2"], "week": [16], "position": ["K"], "projected_points": [8.5],
    })
    covered = apply_specialist_projections(weekly, model)
    team = roster(("k1", "Kip", "K"), ("k2", "Kai", "K"))
    slots = {"QB": 0, "RB": 0, "WR": 0, "TE": 0, "K": 1, "DST": 0, "P": 0}
    result = team_projection(team, covered[["player_id", "points"]], slots, flex=0, superflex=0)
    # Sleeper's 11.0 for Kip is dropped because the model prices the week, so Kai starts on the
    # model's 8.5; Kip sits unprojected on the bench and is not a flagged starter.
    assert result["total"] == 8.5
    assert result["unprojected"] == []


# --- an unprojected starter is flagged -----------------------------------------------------------

def test_a_punter_with_no_projection_is_named_and_adds_nothing():
    team = roster(("q1", "Quinn", "QB"), ("p1", "Pat", "P"))
    pts = points(q1=20.0)
    slots = {"QB": 1, "RB": 0, "WR": 0, "TE": 0, "K": 0, "DST": 0, "P": 1}
    result = team_projection(team, pts, slots, flex=0, superflex=0)
    assert result["total"] == 20.0
    assert result["unprojected"] == ["Pat"]
    assert result["open_slots"] == 0


def test_a_slot_with_nobody_eligible_is_counted_open():
    team = roster(("q1", "Quinn", "QB"))
    slots = {"QB": 1, "RB": 1, "WR": 0, "TE": 0, "K": 0, "DST": 0, "P": 0}
    result = team_projection(team, points(q1=20.0), slots, flex=0, superflex=0)
    assert result["total"] == 20.0
    assert result["open_slots"] == 1
    assert result["unprojected"] == []


def test_a_bye_week_bench_player_is_not_a_flagged_starter():
    team = roster(("r1", "Rex", "RB"), ("r2", "Ray", "RB"), ("r3", "Ron", "RB"))
    slots = {"QB": 0, "RB": 2, "WR": 0, "TE": 0, "K": 0, "DST": 0, "P": 0}
    result = team_projection(team, points(r1=9.0, r2=8.0), slots, flex=0, superflex=0)
    assert result["unprojected"] == []


# --- who plays whom, as each platform lists it ---------------------------------------------------

def test_espn_home_only_rows_are_byes():
    rows = pd.DataFrame({
        "matchupPeriodId": [15, 15], "away_team": [6.0, None], "home_team": [2, 10],
    })
    assert espn_pairings(rows)[15] == [(6, 2), (10, None)]


def bracket(*rows: dict) -> pd.DataFrame:
    """Sleeper's winners_bracket as `flatten_bracket` loads it: a side is a roster id (`t1`) or the
    winner (`t1_w`) or loser (`t1_l`) of an earlier match."""
    columns = ["r", "m", "t1", "t1_w", "t1_l", "t2", "t2_w", "t2_l", "w", "l"]
    return pd.DataFrame(rows, columns=columns)


# An invented six-team bracket in the shape Sleeper documents, week 15 = round 1: `t1`/`t2` are null
# until the earlier match fills them in, and `t1_from`/`t2_from` name that match. Seeds 1 and 2
# (rosters 1, 2) have the round-1 bye; 3 beat 6; 4 v 5 is still being played. Match 3's second
# side is the decided match 1's winner that Sleeper has not filled in yet — the live week-16 case.
BRACKET = flatten_bracket([
    {"r": 1, "m": 1, "t1": 3, "t2": 6, "w": 3, "l": 6},
    {"r": 1, "m": 2, "t1": 4, "t2": 5, "w": None, "l": None},
    {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 1}, "w": None, "l": None},
    {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 2}, "w": None, "l": None},
    {"r": 3, "m": 5, "t1": None, "t1_from": {"w": 3}, "t2": None, "t2_from": {"w": 4},
     "w": None, "l": None, "p": 1},
    {"r": 3, "m": 6, "t1": None, "t1_from": {"l": 3}, "t2": None, "t2_from": {"l": 4},
     "w": None, "l": None, "p": 3},
])


def test_bracket_pairs_only_sides_the_platform_has_resolved_and_lists_round_one_byes():
    pairings = bracket_pairings(BRACKET, playoff_start=15)
    assert sorted(pairings[15]) == [(1, None), (2, None), (3, 6), (4, 5)]
    # Match 3's second side is the winner of match 1, which is decided (roster 3); match 4's is
    # the winner of the undecided match 2, so that pairing stays unlisted. Round 3 names nobody.
    assert pairings[16] == [(1, 3)]
    assert pairings.get(17, []) == []


def test_bracket_losers_are_the_platforms_recorded_losers_by_week():
    assert bracket_losers(BRACKET, playoff_start=15) == {15: {6}}


def test_bracket_field_is_every_roster_the_bracket_names():
    assert bracket_field(BRACKET) == {1, 2, 3, 4, 5, 6}
    assert bracket_field(bracket()) is None


# --- bye and elimination states -------------------------------------------------------------------

def test_state_is_pending_until_the_platform_lists_the_pairing():
    assert week_state(6, 16, {16: []}, in_field=True, lost_week=None) == "pending"
    assert week_state(6, 17, {}, in_field=True, lost_week=None) == "pending"


def test_state_is_matchup_when_paired_and_bye_when_listed_without_an_opponent():
    pairings = {16: [(6, 2), (1, None)]}
    assert week_state(6, 16, pairings, in_field=True, lost_week=None) == "matchup"
    assert week_state(1, 16, pairings, in_field=True, lost_week=None) == "bye"


def test_a_team_outside_the_playoff_field_is_eliminated_even_when_paired():
    pairings = {16: [(6, 2)]}
    assert week_state(6, 16, pairings, in_field=False, lost_week=None) == "eliminated"


def test_a_lost_playoff_round_eliminates_every_later_week_but_not_its_own():
    pairings = {15: [(6, 2)], 16: [(6, 9)]}
    assert week_state(6, 16, pairings, in_field=True, lost_week=15) == "eliminated"
    assert week_state(6, 15, pairings, in_field=True, lost_week=15) == "matchup"


def test_lost_playoff_week_is_the_first_decided_playoff_round_the_team_lost():
    losers = {15: {6}}
    assert lost_playoff_week(6, losers, playoff_start=15, before=16) == 15
    assert lost_playoff_week(2, losers, playoff_start=15, before=16) is None
    # A loss before the playoffs began is a regular-season game.
    assert lost_playoff_week(6, {14: {6}}, playoff_start=15, before=16) is None
    # A loss in the week asked about is not "before" it.
    assert lost_playoff_week(6, {16: {6}}, playoff_start=15, before=16) is None


def test_espn_declared_winner_decides_even_when_the_points_tie():
    rows = pd.DataFrame({
        "matchupPeriodId": [15, 15, 15],
        "away_team": [6.0, 4.0, None],
        "home_team": [2, 5, 10],
        "winner": ["HOME", "UNDECIDED", "UNDECIDED"],
    })
    # Team 6 lost at home-team 2's tiebreak on equal points; the undecided round and the bye name nobody.
    assert espn_losers(rows) == {15: {6}}


def test_a_declared_tiebreak_loss_eliminates_and_a_confirmed_bye_is_not_pending():
    losers = espn_losers(pd.DataFrame({
        "matchupPeriodId": [15], "away_team": [6.0], "home_team": [2], "winner": ["HOME"],
    }))
    lost = lost_playoff_week(6, losers, playoff_start=15, before=16)
    assert week_state(6, 16, {16: [(2, 9)]}, in_field=True, lost_week=lost) == "eliminated"
    # Pairings exist for the week and list me without an opponent: a bye, not an unassigned opponent.
    assert week_state(3, 16, {16: [(2, 9), (3, None)]}, in_field=True, lost_week=None) == "bye"
    assert week_state(3, 16, {16: []}, in_field=True, lost_week=None) == "pending"


# --- the row the export carries ------------------------------------------------------------------

def test_a_matchup_row_carries_totals_and_counts_never_the_opponents_players():
    mine = {"total": 101.5, "unprojected": ["Pat"], "open_slots": 0}
    theirs = {"total": 99.25, "unprojected": ["Secret Player"], "open_slots": 1}
    row = matchup_row("sleeper", 2026, 16, "matchup", "Rivals", mine, theirs)
    assert row == {
        "league_key": "sleeper", "season": 2026, "week": 16, "state": "matchup",
        "opponent_name": "Rivals", "my_total": 101.5, "opponent_total": 99.25,
        "my_unprojected": ["Pat"], "my_open_slots": 0,
        "opponent_unprojected_count": 1, "opponent_open_slots": 1,
    }


def test_a_bye_or_pending_week_still_shows_my_own_total_and_eliminated_shows_none():
    mine = {"total": 80.0, "unprojected": [], "open_slots": 0}
    bye = matchup_row("espn", 2026, 16, "bye", None, mine, None)
    assert bye["my_total"] == 80.0
    assert bye["opponent_total"] is None
    gone = matchup_row("espn", 2026, 16, "eliminated", None, mine, None)
    assert gone["my_total"] is None
    assert gone["my_unprojected"] == []


# --- my side comes from optimal_lineup; no projection means no total ------------------------------

def test_my_side_is_summed_unrounded_from_the_lineup_table():
    optimal = pd.DataFrame({
        "slot": ["QB1", "K1", "P1", "DST1"],
        "player_id": ["q1", "k1", "p1", None],
        "player_name": ["Quinn", "Kip", "Pat", None],
        "projected_points": [20.123456, 8.654321, None, None],
    })
    result = lineup_summary(optimal)
    assert result["total"] == pytest.approx(20.123456 + 8.654321, abs=1e-12)
    assert result["unprojected"] == ["Pat"]
    assert result["open_slots"] == 1


def test_a_side_with_no_projected_starter_has_no_total_rather_than_zero():
    optimal = pd.DataFrame({
        "slot": ["P1"], "player_id": ["p1"], "player_name": ["Pat"], "projected_points": [None],
    })
    assert lineup_summary(optimal)["total"] is None
    punter_only = roster(("p1", "Pat", "P"))
    slots = {"QB": 0, "RB": 0, "WR": 0, "TE": 0, "K": 0, "DST": 0, "P": 1}
    result = team_projection(punter_only, points(), slots, flex=0, superflex=0)
    assert result["total"] is None
    assert result["unprojected"] == ["Pat"]


# --- build to export: the contract the page reads ------------------------------------------------

def _league_fixture():
    """Team 1 is mine, team 2 the opponent. Week 16: the opponent's kicker is priced by the
    in-house model (8.5) over Sleeper's 11.0, so a build that skips the model, or reads the wrong
    week or team, lands on a different number."""
    slots = {"QB": 1, "RB": 0, "WR": 0, "TE": 0, "K": 1, "DST": 0, "P": 1}
    rosters = pd.DataFrame({
        "team_id": [1, 1, 2, 2, 2, 3],
        "team_name": ["Me", "Me", "Rivals ", "Rivals ", "Rivals ", "Other"],
        "player_id": ["mq", "mk", "oq", "ok", "op", "xq"],
        "player_name": ["My Quinn", "My Kip", "Secret Quinn", "Secret Kai", "Secret Pat", "Xavier"],
        "position": ["QB", "K", "QB", "K", "P", "QB"],
    })
    weekly = pd.DataFrame({
        "player_id": ["mq", "oq", "ok", "xq", "mq", "oq"],
        "week": [16, 16, 16, 16, 17, 17],
        "position": ["QB", "QB", "K", "QB", "QB", "QB"],
        "sleeper_points": [20.0, 18.0, 11.0, 99.0, 21.0, 19.0],
    })
    model = pd.DataFrame({
        "player_id": ["ok"], "week": [16], "position": ["K"], "projected_points": [8.5],
    })
    optimal = pd.DataFrame({
        "week": [16, 16, 16, 17, 17, 17],
        "slot": ["QB1", "K1", "P1"] * 2,
        "player_id": ["mq", "mk", None, "mq", "mk", None],
        "player_name": ["My Quinn", "My Kip", None, "My Quinn", "My Kip", None],
        "projected_points": [20.0, 7.25, None, 21.0, 6.5, None],
    })
    return slots, rosters, apply_specialist_projections(weekly, model), optimal


def test_league_rows_price_the_opponent_by_the_model_and_leave_their_players_out_of_the_export():
    slots, rosters, priced, optimal = _league_fixture()
    rows = league_rows(
        "espn", 2026, slots, 0, 0, rosters, priced, optimal,
        pairings={16: [(1, 2), (3, None)]}, losers={}, mine_id=1, in_field=True, playoff_start=15,
    )
    week16, week17 = rows
    assert week16["state"] == "matchup"
    assert week16["opponent_name"] == "Rivals"
    assert week16["my_total"] == 27.25
    # QB 18.0 + model-priced K 8.5; the punter has no projection and is counted, not named.
    assert week16["opponent_total"] == 26.5
    assert week16["opponent_unprojected_count"] == 1
    assert week16["my_unprojected"] == []
    assert week16["my_open_slots"] == 1
    # Week 17 has no pairing listed yet.
    assert week17["state"] == "pending"
    assert week17["my_total"] == 27.5
    assert week17["opponent_total"] is None

    exported = json.dumps(to_json_rows(pd.DataFrame(rows), ["week"]))
    for player_id in ("oq", "ok", "op"):
        assert f'"{player_id}"' not in exported
    assert "Secret" not in exported
    assert '"opponent_unprojected_count": 1' in exported


def test_league_rows_for_an_eliminated_team_carry_no_totals():
    slots, rosters, priced, optimal = _league_fixture()
    rows = league_rows(
        "espn", 2026, slots, 0, 0, rosters, priced, optimal,
        pairings={16: [(1, 2)]}, losers={15: {1}}, mine_id=1, in_field=True, playoff_start=15,
    )
    assert [row["state"] for row in rows] == ["eliminated", "eliminated"]
    assert all(row["my_total"] is None for row in rows)


# --- the refresh's own entry points, down to the published files ----------------------------------

def _stand_in_tables(with_model: bool = True) -> dict:
    """The warehouse tables `matchup_frame` reads, as one ESPN league: the same teams, points and
    model-priced opponent kicker as `_league_fixture`, plus the platform's own pairing rows."""
    slots, rosters, _, optimal = _league_fixture()
    weekly = pd.DataFrame({
        "player_id": ["mq", "oq", "ok", "xq", "mq", "oq"],
        "season": 2026, "scoring": "half_ppr",
        "week": [16, 16, 16, 16, 17, 17],
        "position": ["QB", "QB", "K", "QB", "QB", "QB"],
        "sleeper_points": [20.0, 18.0, 11.0, 99.0, 21.0, 19.0],
    })
    model = pd.DataFrame({
        "league_key": ["espn"] if with_model else [], "player_id": ["ok"] if with_model else [],
        "season": [2026] if with_model else [], "week": [16] if with_model else [],
        "position": ["K"] if with_model else [], "projected_points": [8.5] if with_model else [],
    })
    settings = {f"{pos.lower()}_slots": n for pos, n in slots.items()}
    return {
        "league_settings": pd.DataFrame([{
            "league_key": "espn", "season": 2026, "rec_pts": 0.5, "flex_slots": 0,
            "superflex_slots": 0, **settings,
        }]),
        "league_rosters": rosters.assign(league_key="espn", is_mine=rosters["team_id"] == 1),
        "weekly_projections": weekly,
        "kicker_punter_weekly": model,
        "optimal_lineup": optimal.assign(league_key="espn", season=2026),
        "espn_matchups": pd.DataFrame({
            "matchupPeriodId": [16, 16], "away_team": [1.0, 3.0], "home_team": [2, 4],
            "winner": ["UNDECIDED", "UNDECIDED"],
        }),
        "espn_league": pd.DataFrame([{
            "settings.scheduleSettings.playoffTeamCount": 6,
            "settings.scheduleSettings.matchupPeriodCount": 14,
        }]),
        "espn_teams": pd.DataFrame({"id": [1, 2, 3, 4], "playoffSeed": [1, 2, 3, 4]}),
    }


def _publish(monkeypatch, tmp_path, tables: dict) -> tuple[dict, dict]:
    """Run `matchup_frame` over `tables`, write it with the export's own `write_table`, and read
    back the manifest entries and the week-16 file."""
    import src.export.build as export
    from src.export.manifest import build_manifest
    from src.gold import matchup

    def fake_q(sql, params=None):
        return tables[sql.split("FROM ")[1].split()[0]].copy()

    monkeypatch.setattr(matchup, "q", fake_q)
    monkeypatch.setattr(export, "EXPORT_PATH", tmp_path)
    available = export.write_table("matchup_projection", matchup.matchup_frame())
    manifest = build_manifest(
        available, 2, "now", commit="abc1234", tables=["matchup_projection"], current_week=[],
    )
    week16 = json.loads((tmp_path / "matchup_projection" / "espn" / "2026-16.json").read_text())
    return manifest, week16[0]


def test_the_refresh_publishes_model_priced_totals_under_the_right_league_and_weeks(
    monkeypatch, tmp_path,
):
    manifest, week16 = _publish(monkeypatch, tmp_path, _stand_in_tables())
    assert [(e["table"], e["league_key"], e["season"], e["week"]) for e in manifest["available"]] == [
        ("matchup_projection", "espn", 2026, 16), ("matchup_projection", "espn", 2026, 17),
    ]
    assert week16["state"] == "matchup"
    assert week16["opponent_name"] == "Rivals"
    assert week16["my_total"] == 27.25
    # QB 18.0 + the in-house kicker 8.5, not Sleeper's 11.0 for him.
    assert week16["opponent_total"] == 26.5


def test_without_the_model_the_published_opponent_total_changes(monkeypatch, tmp_path):
    _, week16 = _publish(monkeypatch, tmp_path, _stand_in_tables(with_model=False))
    assert week16["opponent_total"] == 29.0


def test_a_sleeper_league_is_published_from_its_winners_bracket(monkeypatch, tmp_path):
    tables = {k: v for k, v in _stand_in_tables().items() if not k.startswith("espn")}
    for name in ("league_settings", "league_rosters", "kicker_punter_weekly", "optimal_lineup"):
        tables[name] = tables[name].assign(league_key="sleeper")
    tables["sleeper_league"] = pd.DataFrame([{"settings.playoff_week_start": 15}])
    tables["sleeper_winners_bracket"] = BRACKET

    import src.export.build as export
    from src.gold import matchup

    monkeypatch.setattr(matchup, "q", lambda sql, params=None: tables[sql.split("FROM ")[1].split()[0]].copy())
    monkeypatch.setattr(export, "EXPORT_PATH", tmp_path)
    export.write_table("matchup_projection", matchup.matchup_frame())
    week16 = json.loads((tmp_path / "matchup_projection" / "sleeper" / "2026-16.json").read_text())[0]
    week17 = json.loads((tmp_path / "matchup_projection" / "sleeper" / "2026-17.json").read_text())[0]

    assert week16["state"] == "matchup"
    assert week16["opponent_name"] == "Other"
    assert week16["opponent_total"] == 99.0
    assert week17["state"] == "pending"


def test_a_sleeper_team_the_bracket_never_names_is_eliminated(monkeypatch, tmp_path):
    tables = {k: v for k, v in _stand_in_tables().items() if not k.startswith("espn")}
    for name in ("league_settings", "league_rosters", "kicker_punter_weekly", "optimal_lineup"):
        tables[name] = tables[name].assign(league_key="sleeper")
    tables["sleeper_league"] = pd.DataFrame([{"settings.playoff_week_start": 15}])
    tables["sleeper_winners_bracket"] = bracket(
        {"r": 1, "m": 1, "t1": 7, "t2": 8, "w": 7, "l": 8}, {"r": 2, "m": 2, "t1": 9, "t2_w": 1},
    )
    from src.gold import matchup

    monkeypatch.setattr(matchup, "q", lambda sql, params=None: tables[sql.split("FROM ")[1].split()[0]].copy())
    states = matchup.matchup_frame()["state"].tolist()
    assert states == ["eliminated", "eliminated"]
