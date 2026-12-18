"""The Stats explorer's season files — `src/export/stats.py`, part of the stats-explorer plan.

Pure: weekly_stats-shaped frames in, one row per player-season / team-season out. Hand-written
frames, not warehouse extracts. The agreed cases, written before the code:

Player season (`player_season_frame`):
 1. Totals and per game: a player's fantasy points sum over regular-season weeks; half-PPR is the
    mean of standard and PPR; per game divides by games played.
 2. Postseason rows are ignored.
 3. A player on two teams counts both games and reports the team of his latest week.
 4. target_share / air_yards_share / wopr are the mean over weeks that have a value, so a week with
    no value neither counts as zero nor shrinks the mean.
 5. Snap share is the mean of offense_pct over his snap rows and offense_snaps their sum; no snap
    rows -> null, never zero.
 6. Ratios (catch rate, yards per reception/target/carry/attempt, aDOT from air yards per target) are null when the
    denominator is zero, never NaN or an error.
 7. Positions outside QB/RB/WR/TE are dropped.
 8. Next Gen and PFR columns join on (player_id, season); another season's row never leaks and a
    missing row gives null.
 9. Bio: age is whole-and-fractional years on Sept 1 of that season to one decimal; experience is
    season minus rookie season.
10. `qualifies`: QB 15 attempts a game, RB 8 carries plus targets a game, WR/TE 3 targets a game,
    all with at least 3 games, boundaries inclusive.
11. The emitted columns are exactly the shared contract in tests/fixtures/stats_export_columns.json.

Team offense (`team_offense_frame`):
12. Team passing/rushing totals sum every player on the team; games are the distinct weeks; pass
    rate is attempts over attempts plus carries; per-game figures divide by games.
13. Offensive-line grades and the skill-position grades (pivoted by position) join on (team,
    season); a team with no grade rows gets nulls.

Team defense (`team_defense_frame`):
14. Fantasy points allowed to a position per game: each game's opponent points at that position are
    summed first, then averaged over the defense's games, in all three scoring bases.
15. Yards and touchdowns allowed come from the opposing offense's rows; sacks, hits, takeaways and
    the like from the defense's own players' rows.
16. Games are the distinct weeks the team appeared as a defense.
"""

import json
from pathlib import Path

import pandas as pd
import pytest

from src.export.stats import (
    player_season_frame, qualifies, team_defense_frame, team_offense_frame,
)

COLUMNS = json.loads((Path(__file__).parent / "fixtures" / "stats_export_columns.json").read_text())

WEEKLY_DEFAULTS = {
    "player_id": "p1", "player_display_name": "Player One", "position": "WR", "season": 2024,
    "week": 1, "season_type": "REG", "team": "AAA", "opponent_team": "BBB",
    "completions": 0, "attempts": 0, "passing_yards": 0, "passing_tds": 0,
    "passing_interceptions": 0, "sacks_suffered": 0, "passing_air_yards": 0,
    "passing_first_downs": 0, "passing_epa": None, "passing_cpoe": None, "pacr": None,
    "carries": 0, "rushing_yards": 0, "rushing_tds": 0, "rushing_fumbles_lost": 0,
    "rushing_first_downs": 0, "rushing_epa": None,
    "receptions": 0, "targets": 0, "receiving_yards": 0, "receiving_tds": 0,
    "receiving_air_yards": 0, "receiving_yards_after_catch": 0, "receiving_first_downs": 0,
    "receiving_epa": None, "racr": None, "target_share": None, "air_yards_share": None,
    "wopr": None, "fantasy_points": 0.0, "fantasy_points_ppr": 0.0,
    "def_sacks": 0, "def_qb_hits": 0, "def_tackles_for_loss": 0, "def_interceptions": 0,
    "def_fumbles_forced": 0, "def_pass_defended": 0, "def_tds": 0,
}


def weekly(*rows):
    return pd.DataFrame([{**WEEKLY_DEFAULTS, **row} for row in rows])


EMPTY_SNAPS = pd.DataFrame(columns=["player_id", "season", "offense_snaps", "offense_pct"])
EMPTY_NGS = pd.DataFrame(columns=[
    "player_id", "season", "ngs_cpoe", "rush_yoe_per_att", "yac_above_exp", "separation",
    "time_to_throw",
])
EMPTY_PFR = pd.DataFrame(columns=[
    "player_id", "season", "pfr_drops", "pfr_rec_broken_tackles",
    "pfr_rush_broken_tackles", "pfr_rush_yac_per_att", "pfr_pressure_pct", "pfr_bad_throw_pct",
])
EMPTY_BIO = pd.DataFrame(columns=[
    "player_id", "birth_date", "height", "weight", "college_name", "draft_year", "draft_round",
    "draft_pick", "rookie_season",
])


def players(frame, snaps=EMPTY_SNAPS, ngs=EMPTY_NGS, pfr=EMPTY_PFR, bio=EMPTY_BIO):
    return player_season_frame(frame, snaps, ngs, pfr, bio)


def one(frame):
    assert len(frame) == 1
    return frame.iloc[0]


# 1
def test_fantasy_totals_and_per_game():
    row = one(players(weekly(
        {"week": 1, "fantasy_points": 8.0, "fantasy_points_ppr": 13.0},
        {"week": 2, "fantasy_points": 12.0, "fantasy_points_ppr": 17.0},
    )))

    assert (row["fp_std"], row["fp_half"], row["fp_ppr"]) == (20.0, 25.0, 30.0)
    assert (row["ppg_std"], row["ppg_half"], row["ppg_ppr"]) == (10.0, 12.5, 15.0)
    assert row["games"] == 2


# 2
def test_postseason_rows_are_ignored():
    row = one(players(weekly(
        {"week": 1, "fantasy_points_ppr": 10.0},
        {"week": 19, "season_type": "POST", "fantasy_points_ppr": 40.0},
    )))

    assert row["games"] == 1
    assert row["fp_ppr"] == 10.0


# 3
def test_a_traded_player_counts_both_games_and_reports_his_latest_team():
    row = one(players(weekly(
        {"week": 1, "team": "AAA"}, {"week": 2, "team": "AAA"}, {"week": 3, "team": "CCC"},
    )))

    assert row["games"] == 3
    assert row["team"] == "CCC"


# 4
def test_share_columns_average_only_the_weeks_that_have_a_value():
    row = one(players(weekly(
        {"week": 1, "target_share": 0.2, "wopr": 0.5},
        {"week": 2, "target_share": None, "wopr": None},
        {"week": 3, "target_share": 0.4, "wopr": 0.7},
    )))

    assert row["target_share"] == pytest.approx(0.3)
    assert row["wopr"] == pytest.approx(0.6)
    assert pd.isna(row["air_yards_share"])


# 5
def test_snap_share_is_the_mean_of_snap_rows_and_missing_snaps_are_null():
    snaps = pd.DataFrame([
        {"player_id": "p1", "season": 2024, "offense_snaps": 40, "offense_pct": 0.8},
        {"player_id": "p1", "season": 2024, "offense_snaps": 30, "offense_pct": 0.5},
        {"player_id": "p1", "season": 2023, "offense_snaps": 99, "offense_pct": 1.0},
    ])
    frame = weekly({"week": 1}, {"week": 2}, {"player_id": "p2", "week": 1})

    result = players(frame, snaps=snaps).set_index("player_id")

    assert result.loc["p1", "offense_snaps"] == 70
    assert result.loc["p1", "snap_share"] == pytest.approx(0.65)
    assert pd.isna(result.loc["p2", "snap_share"])
    assert pd.isna(result.loc["p2", "offense_snaps"])


# 6
def test_ratios_are_null_without_a_denominator():
    empty = one(players(weekly({"week": 1})))
    assert pd.isna(empty["catch_pct"]) and pd.isna(empty["yards_per_carry"])
    assert pd.isna(empty["comp_pct"]) and pd.isna(empty["adot"])

    row = one(players(weekly({
        "targets": 10, "receptions": 7, "receiving_yards": 70, "receiving_air_yards": 80,
        "carries": 4, "rushing_yards": 18, "completions": 20, "attempts": 30,
        "passing_yards": 240, "passing_interceptions": 3,
    })))
    assert row["catch_pct"] == 0.7
    assert row["yards_per_rec"] == 10.0
    assert row["yards_per_target"] == 7.0
    assert row["adot"] == 8.0
    assert row["yards_per_carry"] == 4.5
    assert row["comp_pct"] == 0.667
    assert row["yards_per_att"] == 8.0
    assert row["int_pct"] == 0.1


# 7
def test_non_skill_positions_are_dropped():
    frame = weekly({"player_id": "k1", "position": "K"}, {"player_id": "l1", "position": "LB"},
                   {"player_id": "q1", "position": "QB"})

    assert list(players(frame)["player_id"]) == ["q1"]


# 8
def test_next_gen_and_pfr_join_on_player_and_season():
    ngs = pd.DataFrame([
        {"player_id": "p1", "season": 2024, "ngs_cpoe": 2.5, "rush_yoe_per_att": None,
         "yac_above_exp": 1.1, "separation": 3.2, "time_to_throw": None},
        {"player_id": "p1", "season": 2023, "ngs_cpoe": 9.9, "rush_yoe_per_att": None,
         "yac_above_exp": 9.9, "separation": 9.9, "time_to_throw": None},
    ])
    pfr = pd.DataFrame([{
        "player_id": "p1", "season": 2024, "pfr_drops": 3,
        "pfr_rec_broken_tackles": 5, "pfr_rush_broken_tackles": None,
        "pfr_rush_yac_per_att": None, "pfr_pressure_pct": None, "pfr_bad_throw_pct": None,
    }])
    frame = weekly({"week": 1}, {"player_id": "p2", "week": 1})

    result = players(frame, ngs=ngs, pfr=pfr).set_index("player_id")

    assert result.loc["p1", "cpoe"] == 2.5
    assert result.loc["p1", "separation"] == 3.2
    assert result.loc["p1", "drops"] == 3
    assert pd.isna(result.loc["p2", "cpoe"]) and pd.isna(result.loc["p2", "drops"])


# 9
def test_bio_age_is_on_september_first_and_experience_counts_from_the_rookie_season():
    bio = pd.DataFrame([{
        "player_id": "p1", "birth_date": "2000-03-15", "height": "6-1", "weight": 205,
        "college_name": "Ohio State", "draft_year": 2022, "draft_round": 1, "draft_pick": 11,
        "rookie_season": 2022,
    }])

    row = one(players(weekly({"week": 1}), bio=bio))

    assert row["age"] == 24.5
    assert row["experience"] == 2
    assert (row["height"], row["weight"], row["college"]) == ("6-1", 205, "Ohio State")
    assert (row["draft_round"], row["draft_pick"]) == (1, 11)


# 9b. One unparseable upstream birth_date gives that player a null age; it never stops the export.
def test_an_unparseable_birth_date_gives_a_null_age_and_does_not_raise():
    bio = pd.DataFrame([{
        "player_id": "p1", "birth_date": "not a date", "height": 73, "weight": 205,
        "college_name": "Ohio State", "draft_year": 2022, "draft_round": 1, "draft_pick": 11,
        "rookie_season": 2022,
    }])

    row = one(players(weekly({"week": 1}), bio=bio))

    assert pd.isna(row["age"])
    assert row["experience"] == 2


# 10
@pytest.mark.parametrize("position, games, attempts, carries, targets, expected", [
    ("QB", 3, 45, 0, 0, True),
    ("QB", 3, 44, 0, 0, False),
    ("QB", 2, 60, 0, 0, False),
    ("RB", 4, 0, 24, 8, True),
    ("RB", 4, 0, 24, 7, False),
    ("WR", 3, 0, 0, 9, True),
    ("WR", 3, 0, 0, 8, False),
    ("TE", 10, 0, 0, 30, True),
])
def test_qualifying_minimums(position, games, attempts, carries, targets, expected):
    assert qualifies(position, games, attempts, carries, targets) is expected


# 11
def test_player_columns_match_the_shared_contract():
    assert set(players(weekly({"week": 1})).columns) == set(COLUMNS["stats_player"])


GRADE_LINE = pd.DataFrame([{
    "season": 2024, "team": "AAA", "pressure_rate_allowed": 0.2, "run_block_ybc_per_att": 2.1,
    "pass_block_grade": 80.0, "run_block_grade": 60.0, "ol_grade": 70.0,
}])
GRADE_SKILL = pd.DataFrame([
    {"season": 2024, "team": "AAA", "position": "WR", "separation": 3.1,
     "yac_over_expected": 0.4, "rush_yards_over_expected_per_att": None, "grade": 55.0},
    {"season": 2024, "team": "AAA", "position": "TE", "separation": 2.6,
     "yac_over_expected": -0.2, "rush_yards_over_expected_per_att": None, "grade": 45.0},
    {"season": 2024, "team": "AAA", "position": "RB", "separation": None,
     "yac_over_expected": None, "rush_yards_over_expected_per_att": 0.3, "grade": 90.0},
])


# 12
def test_team_offense_sums_every_player_and_derives_rates():
    frame = weekly(
        {"player_id": "q", "position": "QB", "week": 1, "attempts": 30, "passing_yards": 240,
         "passing_tds": 2, "passing_interceptions": 1, "sacks_suffered": 2, "passing_epa": 4.0},
        {"player_id": "r", "position": "RB", "week": 1, "carries": 20, "rushing_yards": 90,
         "rushing_tds": 1, "rushing_epa": -1.0},
        {"player_id": "q", "position": "QB", "week": 2, "attempts": 20, "passing_yards": 160,
         "passing_tds": 0, "passing_epa": 1.0},
        {"player_id": "x", "position": "WR", "team": "ZZZ", "week": 1, "attempts": 99},
    )

    row = one(team_offense_frame(frame, GRADE_LINE, GRADE_SKILL).query("team == 'AAA'"))

    assert row["games"] == 2
    assert (row["pass_att"], row["pass_yards"], row["pass_tds"], row["ints"], row["sacks"]) == (50, 400, 2, 1, 2)
    assert (row["rush_att"], row["rush_yards"], row["rush_tds"]) == (20, 90, 1)
    assert row["pass_rate"] == pytest.approx(50 / 70, abs=1e-3)
    assert row["yards_per_att"] == 8.0
    assert row["yards_per_carry"] == 4.5
    assert (row["pass_yards_pg"], row["rush_yards_pg"]) == (200.0, 45.0)
    assert (row["pass_epa"], row["rush_epa"]) == (5.0, -1.0)


# 13
def test_team_offense_joins_line_and_skill_grades_and_nulls_a_team_without_them():
    frame = weekly({"team": "AAA", "week": 1}, {"player_id": "o", "team": "NNN", "week": 1})

    result = team_offense_frame(frame, GRADE_LINE, GRADE_SKILL).set_index("team")

    assert result.loc["AAA", "ol_grade"] == 70.0
    assert result.loc["AAA", "pressure_rate_allowed"] == 0.2
    assert (result.loc["AAA", "wr_grade"], result.loc["AAA", "te_grade"], result.loc["AAA", "rb_grade"]) == (55.0, 45.0, 90.0)
    assert result.loc["AAA", "wr_separation"] == 3.1
    assert result.loc["AAA", "rb_yoe_per_att"] == 0.3
    assert pd.isna(result.loc["NNN", "ol_grade"]) and pd.isna(result.loc["NNN", "wr_grade"])
    assert set(result.reset_index().columns) == set(COLUMNS["stats_team_offense"])


# 14, 16
def test_team_defense_points_allowed_sum_each_game_then_average_over_games():
    frame = weekly(
        {"player_id": "a", "week": 1, "team": "AAA", "opponent_team": "DEN", "position": "WR",
         "fantasy_points": 6.0, "fantasy_points_ppr": 10.0},
        {"player_id": "b", "week": 1, "team": "AAA", "opponent_team": "DEN", "position": "WR",
         "fantasy_points": 14.0, "fantasy_points_ppr": 20.0},
        {"player_id": "a", "week": 2, "team": "AAA", "opponent_team": "DEN", "position": "WR",
         "fantasy_points": 3.0, "fantasy_points_ppr": 5.0},
        {"player_id": "q", "week": 2, "team": "AAA", "opponent_team": "DEN", "position": "QB",
         "fantasy_points": 18.0, "fantasy_points_ppr": 18.0},
        {"player_id": "o", "week": 1, "team": "AAA", "opponent_team": "CCC", "position": "WR",
         "fantasy_points": 50.0, "fantasy_points_ppr": 50.0},
    )

    row = one(team_defense_frame(frame).query("team == 'DEN'"))

    assert row["games"] == 2
    assert row["wr_ppg_ppr"] == 17.5
    assert row["wr_ppg_std"] == 11.5
    assert row["wr_ppg_half"] == 14.5
    assert row["qb_ppg_ppr"] == 9.0
    assert row["rb_ppg_ppr"] == 0.0


# 15
def test_team_defense_yards_from_the_offense_and_takeaways_from_its_own_players():
    frame = weekly(
        {"player_id": "q", "position": "QB", "week": 1, "team": "AAA", "opponent_team": "DEN",
         "passing_yards": 250, "passing_tds": 2, "passing_interceptions": 1},
        {"player_id": "r", "position": "RB", "week": 1, "team": "AAA", "opponent_team": "DEN",
         "rushing_yards": 70, "rushing_tds": 1},
        {"player_id": "d1", "position": "LB", "week": 1, "team": "DEN", "opponent_team": "AAA",
         "def_sacks": 1.5, "def_qb_hits": 2, "def_tackles_for_loss": 1, "def_fumbles_forced": 1,
         "def_pass_defended": 2, "def_tds": 1},
        {"player_id": "d2", "position": "CB", "week": 1, "team": "DEN", "opponent_team": "AAA",
         "def_interceptions": 1, "def_sacks": 0.5},
    )

    result = team_defense_frame(frame).set_index("team")
    row = result.loc["DEN"]

    assert (row["pass_yards_allowed_pg"], row["rush_yards_allowed_pg"]) == (250.0, 70.0)
    assert (row["pass_tds_allowed"], row["rush_tds_allowed"]) == (2, 1)
    assert row["takeaway_ints"] == 1
    assert (row["sacks"], row["qb_hits"], row["tackles_for_loss"]) == (2.0, 2, 1)
    assert (row["forced_fumbles"], row["passes_defended"], row["defensive_tds"]) == (1, 2, 1)
    assert set(result.reset_index().columns) == set(COLUMNS["stats_team_defense"])
