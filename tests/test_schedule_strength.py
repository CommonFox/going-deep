"""Schedule strength: for each NFL team and position, how much the defenses on its remaining
schedule have allowed that position, rest of season and playoff weeks apart — the schedule-strength
part of the FFA-style pages plan (GOD-9).

The figure is display-only, like `defense_vs_position` (#132): it is what opponents have allowed,
never a forecast. Rank 1 is the softest remaining schedule (most allowed), the same direction
`defense_vs_position.rank` uses.

Full test list (agreed before any code was written):
 1. `season_to_date_allowed` averages only games strictly before `as_of_week` — the week's own game
    never reaches its own figure
 2. a bye (a missing week) simply produces no game: the mean is over games actually played
 3. a defense with no game before `as_of_week` (every team in week 1) has a null figure and
    `games_observed` 0, not zero points allowed
 4. positions stay separate series for the same defense
 5. `season_to_date_allowed`'s ratio is the defense's figure over the mean of every defense's
    figure at that position — a league-average defense is exactly 1.0
 6. `team_games` turns one schedule row into one row per team (away and home), keeps only the
    regular season and only the asked season
 7. `schedule_strength`'s figure for a team is the mean of its remaining opponents' figures
 8. a game before `as_of_week` is not remaining and does not count
 9. rest of season is `as_of_week` through the week before the playoffs; playoffs is the playoff
    start through the last fantasy week — the two windows never share a game
10. a bye inside a window lowers that window's game count; the mean is over real games
11. rank 1 is the highest figure (most allowed); equal figures share the lowest rank
12. an opponent with no figure yet is left out of the mean (and out of `games_rated`); a team
    whose every opponent has none gets null, never 0
13. a team with no game in a window still gets a row for it (games 0, figure and rank null), so the
    grid has no hole
14. `vs_league_avg_ratio` is the mean of its opponents' ratios
15. output carries `league_key`, `season`, `week`, the keys the export partitions on, and survives
    `to_json_rows` (no NaN, no numpy scalar)
16. `kicker_allowed_by_game` scores kicker lines against the opposing defense with the league's own
    kicking coefficients, summing two kickers who faced the same defense; two leagues that score
    kicks differently disagree
17. `playoff_start_week` reads Sleeper's `playoff_week_start` and, for ESPN, the week after its
    regular-season matchup periods
18. once the as-of week is at or past the playoff start no rest-of-season weeks remain: that
    horizon has no rows (never a backwards span) and playoffs starts at the as-of week
"""

import json

import numpy as np
import pandas as pd
import pytest

from src.export.shape import to_json_rows
from src.gold.schedule_strength import (
    kicker_allowed_by_game,
    playoff_start_week,
    schedule_strength,
    season_to_date_allowed,
    team_games,
)


def by_game(*rows: tuple) -> pd.DataFrame:
    """(season, week, defense_team, position, points_allowed)"""
    return pd.DataFrame(
        rows, columns=["season", "week", "defense_team", "position", "points_allowed"]
    )


def allowed(*rows: tuple) -> pd.DataFrame:
    """(defense_team, position, points_allowed_per_game, ratio) — what `season_to_date_allowed`
    returns, built by hand so `schedule_strength` is tested apart from it."""
    return pd.DataFrame(
        [
            {
                "defense_team": team, "position": position, "games_observed": 3,
                "points_allowed_per_game": ppg, "vs_league_avg_ratio": ratio,
            }
            for team, position, ppg, ratio in rows
        ]
    )


def games(*rows: tuple) -> pd.DataFrame:
    """(week, team, opponent)"""
    return pd.DataFrame(rows, columns=["week", "team", "opponent"])


def run(allowed_frame, games_frame, as_of_week=4, playoff_start=15, last_week=17):
    return schedule_strength(
        allowed_frame, games_frame, league_key="sleeper", season=2026, as_of_week=as_of_week,
        playoff_start=playoff_start, last_week=last_week,
    )


def cell(result: pd.DataFrame, team: str, position: str, horizon: str) -> pd.Series:
    row = result[
        (result["team"] == team) & (result["position"] == position) & (result["horizon"] == horizon)
    ]
    assert len(row) == 1
    return row.iloc[0]


# 1. Week 3's own game is outside week 3's figure: 10 and 20 are weeks 1-2, the 40 of week 3 is not.
def test_figure_uses_only_games_before_the_as_of_week():
    frame = by_game(
        (2026, 1, "NE", "QB", 10.0), (2026, 2, "NE", "QB", 20.0), (2026, 3, "NE", "QB", 40.0),
    )

    result = season_to_date_allowed(frame, season=2026, as_of_week=3)

    row = result[(result["defense_team"] == "NE") & (result["position"] == "QB")].iloc[0]
    assert row["points_allowed_per_game"] == 15.0
    assert row["games_observed"] == 2


# 2. Weeks 1 and 3 only (bye in 2): the mean of the two games played is 15, not 10 over three weeks.
def test_bye_week_is_skipped_not_counted_as_zero():
    frame = by_game((2026, 1, "NE", "RB", 10.0), (2026, 3, "NE", "RB", 20.0))

    result = season_to_date_allowed(frame, season=2026, as_of_week=5)

    assert result.iloc[0]["points_allowed_per_game"] == 15.0
    assert result.iloc[0]["games_observed"] == 2


# 3. Week 1: nothing has been played, so there is no figure to show.
def test_no_prior_game_gives_null_figure_and_zero_games():
    frame = by_game((2026, 1, "NE", "QB", 10.0))

    result = season_to_date_allowed(frame, season=2026, as_of_week=1)

    assert result.iloc[0]["games_observed"] == 0
    assert pd.isna(result.iloc[0]["points_allowed_per_game"])


# 4. QB and RB points against the same defense are two series.
def test_positions_are_separate_series():
    frame = by_game((2026, 1, "NE", "QB", 18.0), (2026, 1, "NE", "RB", 9.0))

    result = season_to_date_allowed(frame, season=2026, as_of_week=2).set_index("position")

    assert result.loc["QB", "points_allowed_per_game"] == 18.0
    assert result.loc["RB", "points_allowed_per_game"] == 9.0


# 5. Three defenses allow 20 / 40 / 60 to QBs: the mean is 40, so the ratios are 0.5 / 1.0 / 1.5.
def test_ratio_is_figure_over_the_league_mean_of_the_position():
    frame = by_game(
        (2026, 1, "AAA", "QB", 20.0), (2026, 1, "BBB", "QB", 40.0), (2026, 1, "CCC", "QB", 60.0),
    )

    result = season_to_date_allowed(frame, season=2026, as_of_week=2).set_index("defense_team")

    assert result.loc["AAA", "vs_league_avg_ratio"] == 0.5
    assert result.loc["BBB", "vs_league_avg_ratio"] == 1.0
    assert result.loc["CCC", "vs_league_avg_ratio"] == 1.5


# 6. One schedule row is two team-games; a postseason game and another season's game are dropped.
def test_team_games_has_one_row_per_team_for_regular_season_of_the_season():
    schedule = pd.DataFrame(
        [
            {"season": 2026, "game_type": "REG", "week": 4, "away_team": "PIT", "home_team": "NE"},
            {"season": 2026, "game_type": "WC", "week": 19, "away_team": "PIT", "home_team": "NE"},
            {"season": 2025, "game_type": "REG", "week": 4, "away_team": "PIT", "home_team": "NE"},
        ]
    )

    result = team_games(schedule, season=2026)

    assert sorted(zip(result["team"], result["opponent"], result["week"])) == [
        ("NE", "PIT", 4), ("PIT", "NE", 4),
    ]


# 7. Opponents allow 10 (week 4) and 20 (week 5) to QBs: the schedule's figure is their mean, 15.
def test_team_figure_is_mean_of_remaining_opponents():
    result = run(
        allowed(("AAA", "QB", 10.0, 1.0), ("BBB", "QB", 20.0, 1.0)),
        games((4, "HOME", "AAA"), (5, "HOME", "BBB")),
    )

    assert cell(result, "HOME", "QB", "ros")["avg_points_allowed"] == 15.0
    assert cell(result, "HOME", "QB", "ros")["games"] == 2


# 8. The week-2 game against the 90-point defense was already played at week 4.
def test_games_before_the_as_of_week_are_not_remaining():
    result = run(
        allowed(("AAA", "QB", 10.0, 1.0), ("OLD", "QB", 90.0, 1.0)),
        games((2, "HOME", "OLD"), (4, "HOME", "AAA")),
    )

    assert cell(result, "HOME", "QB", "ros")["avg_points_allowed"] == 10.0


# 9. Week 14 is the last rest-of-season week and week 15 the first playoff week; 18 is past the
#    fantasy season. Each window sees only its own opponent.
def test_windows_split_at_the_playoff_start_and_never_share_a_game():
    result = run(
        allowed(("R", "QB", 10.0, 1.0), ("P1", "QB", 30.0, 1.0), ("P2", "QB", 50.0, 1.0),
                ("X", "QB", 99.0, 1.0)),
        games((14, "HOME", "R"), (15, "HOME", "P1"), (17, "HOME", "P2"), (18, "HOME", "X")),
    )

    ros = cell(result, "HOME", "QB", "ros")
    playoffs = cell(result, "HOME", "QB", "playoffs")
    assert (ros["avg_points_allowed"], ros["games"], ros["first_week"], ros["last_week"]) == (10.0, 1, 4, 14)
    assert (playoffs["avg_points_allowed"], playoffs["games"], playoffs["first_week"], playoffs["last_week"]) == (40.0, 2, 15, 17)


# 10. Bye in week 5: three weeks in the window (4, 6, 7) is three games, mean over those.
def test_a_bye_in_the_window_lowers_the_game_count():
    result = run(
        allowed(("A", "QB", 10.0, 1.0), ("B", "QB", 20.0, 1.0), ("C", "QB", 30.0, 1.0)),
        games((4, "HOME", "A"), (6, "HOME", "B"), (7, "HOME", "C")),
    )

    assert cell(result, "HOME", "QB", "ros")["games"] == 3
    assert cell(result, "HOME", "QB", "ros")["avg_points_allowed"] == 20.0


# 11. Three teams at 30 / 20 / 20: the 30 is rank 1 and both 20s share rank 2.
def test_rank_one_is_most_allowed_and_ties_share_the_lowest_rank():
    result = run(
        allowed(("S", "QB", 30.0, 1.5), ("M", "QB", 20.0, 1.0)),
        games((4, "SOFT", "S"), (4, "MID1", "M"), (4, "MID2", "M")),
    )

    ranks = {team: cell(result, team, "QB", "ros")["rank"] for team in ("SOFT", "MID1", "MID2")}
    assert ranks == {"SOFT": 1, "MID1": 2, "MID2": 2}


# 12. NEW has no figure yet: HOME's mean is the one rated opponent (10), games 2, games_rated 1;
#     LONELY faces only NEW, so null rather than 0, and no rank.
def test_opponent_without_a_figure_is_left_out_not_zeroed():
    result = run(
        allowed(("A", "QB", 10.0, 1.0)).pipe(
            lambda f: pd.concat(
                [f, pd.DataFrame([{"defense_team": "NEW", "position": "QB", "games_observed": 0,
                                   "points_allowed_per_game": np.nan, "vs_league_avg_ratio": np.nan}])]
            )
        ),
        games((4, "HOME", "A"), (5, "HOME", "NEW"), (4, "LONELY", "NEW")),
    )

    home = cell(result, "HOME", "QB", "ros")
    lonely = cell(result, "LONELY", "QB", "ros")
    assert (home["avg_points_allowed"], home["games"], home["games_rated"]) == (10.0, 2, 1)
    assert pd.isna(lonely["avg_points_allowed"]) and pd.isna(lonely["rank"])


# 13. HOME has no playoff game (eliminated schedule gap): still a row, empty, so the grid is whole.
def test_team_with_no_game_in_a_window_still_gets_an_empty_row():
    result = run(allowed(("A", "QB", 10.0, 1.0)), games((4, "HOME", "A"), (4, "OTHER", "A"), (15, "OTHER", "A")))

    playoffs = cell(result, "HOME", "QB", "playoffs")
    assert playoffs["games"] == 0
    assert pd.isna(playoffs["avg_points_allowed"]) and pd.isna(playoffs["rank"])


# 14. Opponents at ratio 0.8 and 1.2 average 1.0.
def test_ratio_is_mean_of_opponent_ratios():
    result = run(
        allowed(("A", "QB", 16.0, 0.8), ("B", "QB", 24.0, 1.2)),
        games((4, "HOME", "A"), (5, "HOME", "B")),
    )

    assert cell(result, "HOME", "QB", "ros")["vs_league_avg_ratio"] == pytest.approx(1.0)


# 15. The export partitions on league_key/season/week and json.dumps rejects NaN-as-NaN / numpy ints.
def test_output_carries_export_keys_and_is_json_safe():
    result = run(allowed(("A", "QB", 10.0, 1.0)), games((4, "HOME", "A"), (4, "LONELY", "NEW")))

    assert set(result[["league_key", "season", "week"]].drop_duplicates().itertuples(index=False)) == {
        ("sleeper", 2026, 4)
    }
    rows = to_json_rows(result, ["team", "position", "horizon"])
    text = json.dumps(rows, allow_nan=False)
    assert "NaN" not in text
    assert all(row["rank"] is None or type(row["rank"]) is int for row in rows)


_KICK_COLUMNS = [
    "fg_made_0_19", "fg_made_20_29", "fg_made_30_39", "fg_made_40_49", "fg_made_50_59",
    "fg_made_60_", "fg_missed", "fg_blocked", "pat_made", "pat_missed",
]


def kick_line(week: int, opponent: str, **stats) -> dict:
    return {
        "season": 2026, "week": week, "opponent_team": opponent,
        **{column: 0 for column in _KICK_COLUMNS}, **stats,
    }


# 16. Two kickers against DEF: (2 x 30-39 FGs + 1 PAT) and (1 x 50-59 FG, 1 miss). Sleeper-like:
#     3 per short FG, 5 per 50+, -1 per miss, 1 per PAT -> 7 + (5 - 1) = 11. A league paying 4 per
#     short FG and 6 per 50+ -> 9 + (6 - 1) = 14.
def test_kicker_points_against_a_defense_use_the_leagues_own_scoring():
    lines = pd.DataFrame(
        [
            kick_line(1, "DEF", fg_made_30_39=2, pat_made=1),
            kick_line(1, "DEF", fg_made_50_59=1, fg_missed=1),
        ]
    )

    def league(short, long_):
        return pd.Series({
            "k_fg_0_39_pts": short, "k_fg_40_49_pts": 4.0, "k_fg_50_59_pts": long_,
            "k_fg_60_pts": 6.0, "k_fg_miss_pts": -1.0, "k_pat_pts": 1.0, "k_pat_miss_pts": -1.0,
        })

    low = kicker_allowed_by_game(lines, league(3.0, 5.0))
    high = kicker_allowed_by_game(lines, league(4.0, 6.0))

    assert low.to_dict("records") == [
        {"season": 2026, "week": 1, "defense_team": "DEF", "position": "K", "points_allowed": 11.0}
    ]
    assert high.iloc[0]["points_allowed"] == 14.0


# 17. Sleeper starts playoffs in week 15 by its own setting; ESPN's 14 regular-season periods end
#     in week 14, so its playoffs start in week 15.
def test_playoff_start_week_reads_each_platforms_own_setting():
    assert playoff_start_week("sleeper", {"playoff_week_start": 15}) == 15
    assert playoff_start_week("sleeper", {"playoff_week_start": 14}) == 14
    assert playoff_start_week("espn", {"matchupPeriodCount": 14}) == 15


# 18. As of week 15 (the playoff start) nothing of the rest of season remains: no `ros` rows, not a
#     week 15-to-14 span of empty cells. Playoffs runs 15-17; as of 16 it starts at 16.
def test_no_rest_of_season_rows_once_the_playoffs_have_started():
    allowed_frame = allowed(("A", "QB", 10.0, 1.0))
    schedule = games((15, "HOME", "A"), (16, "HOME", "A"), (17, "HOME", "A"))

    at_start = run(allowed_frame, schedule, as_of_week=15)
    during = run(allowed_frame, schedule, as_of_week=16)

    assert set(at_start["horizon"]) == {"playoffs"}
    assert (cell(at_start, "HOME", "QB", "playoffs")[["first_week", "last_week", "games"]].tolist()) == [15, 17, 3]
    assert set(during["horizon"]) == {"playoffs"}
    assert cell(during, "HOME", "QB", "playoffs")["first_week"] == 16
    assert cell(during, "HOME", "QB", "playoffs")["games"] == 2
