"""The streamers table: what a kicker, defense or punter is projected to score in each remaining
week, per league. These cases are agreed before the implementation and assert only what comes out
of `streamer_rows` for a given set of inputs.

The fixture is a four-team season rather than a slice of the real one so every bye and opponent can
be read off the schedule by hand: KC and SF rest in week 6, LA and BUF in week 7.
(Weeks the fixture gives no game to anyone, such as 9-14, are not byes.)
"""

import pandas as pd

from src.gold.streamer_projections import streamer_rows

SCHEDULE = pd.DataFrame(
    [
        {"week": 5, "home_team": "KC", "away_team": "SF"},
        {"week": 5, "home_team": "LA", "away_team": "BUF"},
        {"week": 6, "home_team": "LA", "away_team": "BUF"},
        {"week": 7, "home_team": "KC", "away_team": "SF"},
        {"week": 8, "home_team": "SF", "away_team": "LA"},
        {"week": 8, "home_team": "BUF", "away_team": "KC"},
        {"week": 15, "home_team": "KC", "away_team": "LA"},
        {"week": 16, "home_team": "SF", "away_team": "BUF"},
        {"week": 17, "home_team": "KC", "away_team": "BUF"},
        {"week": 18, "home_team": "SF", "away_team": "LA"},
    ]
)


def players(*rows: tuple[str, str, str, str | None]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["player_id", "player_name", "position", "team"])


def sleeper(*rows: tuple[str, int, float | None]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["player_id", "week", "sleeper_points"])


def inhouse(*rows: tuple[str, int, float]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["player_id", "week", "projected_points"])


def run(players_, sleeper_, inhouse_=None, as_of_week=5):
    if inhouse_ is None:
        inhouse_ = inhouse()
    return streamer_rows(
        players_, sleeper_, inhouse_, SCHEDULE,
        league_key="sleeper", season=2026, as_of_week=as_of_week,
    )


def cell(frame, player_id, week):
    return frame[(frame["player_id"] == player_id) & (frame["target_week"] == week)].iloc[0]


KICKER = ("K1", "Kay Icker", "K", "KC")
DEFENSE = ("SF", "San Francisco 49ers", "DST", "SF")
PUNTER = ("P1", "Pat Unter", "P", "LA")


def test_one_row_per_player_per_week_from_the_as_of_week_through_week_17():
    out = run(players(KICKER), sleeper(("K1", 5, 8.0)))
    assert out["target_week"].tolist() == list(range(5, 18))


def test_weeks_before_the_as_of_week_and_week_18_are_not_rows():
    out = run(players(KICKER), sleeper(("K1", 3, 9.0), ("K1", 18, 9.0)), as_of_week=6)
    assert out["target_week"].min() == 6
    assert out["target_week"].max() == 17
    assert out["sleeper_points"].isna().all()


def test_only_kickers_defenses_and_punters_get_rows():
    out = run(players(KICKER, ("Q1", "A Quarterback", "QB", "KC")), sleeper(("Q1", 5, 20.0)))
    assert set(out["position"]) == {"K"}


def test_rows_carry_league_season_and_as_of_week():
    out = run(players(KICKER), sleeper(), as_of_week=6)
    assert set(out["league_key"]) == {"sleeper"}
    assert set(out["season"]) == {2026}
    assert set(out["as_of_week"]) == {6}


def test_sleeper_points_land_on_their_own_week():
    out = run(players(KICKER), sleeper(("K1", 5, 8.5), ("K1", 8, 7.25)))
    assert cell(out, "K1", 5)["sleeper_points"] == 8.5
    assert cell(out, "K1", 8)["sleeper_points"] == 7.25


def test_a_week_with_no_sleeper_number_is_unknown_never_zero():
    # The punter case: Sleeper publishes a punter's current week only, so later weeks have no row.
    out = run(players(PUNTER), sleeper(("P1", 5, 6.0)))
    assert cell(out, "P1", 5)["sleeper_points"] == 6.0
    assert pd.isna(cell(out, "P1", 8)["sleeper_points"])
    assert not (out["sleeper_points"] == 0).any()


def test_a_team_with_no_game_that_week_is_on_bye_with_no_points_even_if_sleeper_lists_zero():
    out = run(players(DEFENSE), sleeper(("SF", 6, 0.0)))
    bye = cell(out, "SF", 6)
    assert bool(bye["is_bye"]) is True
    assert pd.isna(bye["sleeper_points"])
    assert pd.isna(bye["opponent"])
    # SF plays weeks 5, 7, 8, 16 and 18; it is idle in 6, 15 and 17, when other teams play.
    # Weeks 9-14 have no game for anyone in this fixture, so they are not byes.
    assert out[out["is_bye"]]["target_week"].tolist() == [6, 15, 17]


def test_opponent_is_read_off_the_schedule_from_either_side():
    out = run(players(KICKER, PUNTER), sleeper())
    assert cell(out, "K1", 5)["opponent"] == "SF"  # KC at home
    assert cell(out, "K1", 8)["opponent"] == "BUF"  # KC away
    assert cell(out, "P1", 5)["opponent"] == "BUF"


def test_team_abbreviations_are_normalized_before_matching_the_schedule():
    spelled_differently = pd.DataFrame(
        [{"week": 5, "home_team": "ARI", "away_team": "LAR"}]
    )
    out = streamer_rows(
        players(("D1", "Arizona Cardinals", "DST", "AZ")), sleeper(), inhouse(), spelled_differently,
        league_key="espn", season=2026, as_of_week=5,
    )
    first = cell(out, "D1", 5)
    assert bool(first["is_bye"]) is False
    assert first["opponent"] == "LA"  # the canonical spelling, as rosters and draft_board use


def test_a_player_with_no_team_is_not_assumed_to_be_on_bye():
    out = run(players(("K9", "Free Kicker", "K", None)), sleeper(("K9", 5, 4.0)))
    assert not out["is_bye"].any()
    assert cell(out, "K9", 5)["sleeper_points"] == 4.0


def test_inhouse_projection_appears_on_the_as_of_week_only_for_kickers_and_punters():
    out = run(
        players(KICKER, PUNTER, DEFENSE), sleeper(),
        inhouse(("K1", 5, 7.1), ("K1", 8, 7.9), ("P1", 5, 3.3), ("SF", 5, 9.9)),
    )
    assert cell(out, "K1", 5)["inhouse_points"] == 7.1
    assert pd.isna(cell(out, "K1", 8)["inhouse_points"])
    assert cell(out, "P1", 5)["inhouse_points"] == 3.3
    assert out[out["player_id"] == "SF"]["inhouse_points"].isna().all()


def test_inhouse_projection_is_never_blended_into_the_sleeper_column():
    out = run(players(KICKER), sleeper(("K1", 5, 8.0)), inhouse(("K1", 5, 6.0)))
    row = cell(out, "K1", 5)
    assert row["sleeper_points"] == 8.0
    assert row["inhouse_points"] == 6.0


def test_a_kicker_the_model_skips_has_unknown_inhouse_points_not_zero():
    out = run(players(KICKER), sleeper(("K1", 5, 8.0)), inhouse())
    assert pd.isna(cell(out, "K1", 5)["inhouse_points"])


def test_no_players_gives_an_empty_table_with_the_full_column_set():
    out = run(players(), sleeper())
    assert out.empty
    assert list(out.columns) == [
        "league_key", "season", "as_of_week", "player_id", "player_name", "position", "team",
        "target_week", "opponent", "is_bye", "sleeper_points", "inhouse_points",
    ]


# (GOD-54, current team) A kicker who changes teams after the as-of week has each target week
# looked up under that week's own team: week 16 is SF's game against BUF, not a KC bye.
def test_each_target_week_uses_the_team_the_player_is_on_that_week():
    board = players(("k1", "A Kicker", "K", "KC"))
    weekly = pd.DataFrame(
        [("k1", 15, 9.0, "KC"), ("k1", 16, 7.5, "SF")],
        columns=["player_id", "week", "sleeper_points", "team"],
    )

    rows = run(board, weekly, as_of_week=15).set_index("target_week")

    assert (rows.loc[15, "opponent"], rows.loc[15, "team"]) == ("LA", "KC")
    assert (rows.loc[16, "opponent"], rows.loc[16, "team"]) == ("BUF", "SF")
    assert not rows.loc[16, "is_bye"] and rows.loc[16, "sleeper_points"] == 7.5
