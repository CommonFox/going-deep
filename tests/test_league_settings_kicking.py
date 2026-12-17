"""The league's own kicker scoring, which the weekly kicker projection is scored in."""

import duckdb

from src.gold.league_settings import _espn_settings

# The kicking entries of the ESPN league's real `scoringItems`; no missed-PAT item (88) exists.
ITEMS = [
    {"statId": 80, "points": 3.0}, {"statId": 77, "points": 4.0}, {"statId": 198, "points": 5.0},
    {"statId": 201, "points": 6.0}, {"statId": 85, "points": -1.0}, {"statId": 86, "points": 1.0},
]


def test_espn_kicker_scoring_is_read_from_the_leagues_own_settings():
    con = duckdb.connect()
    slots = ", ".join(
        f'1 AS "settings.rosterSettings.lineupSlotCounts.{slot}"'
        for slot in ("0", "2", "4", "6", "23", "7", "17", "18", "16", "20", "21")
    )
    # The warehouse holds the list as the text of its Python form.
    con.execute(f"""
        CREATE TABLE espn_league AS SELECT 96973123 AS "id", 2026 AS "seasonId",
        10 AS "settings.size", ? AS "settings.scoringSettings.scoringItems", {slots}
    """, [str(ITEMS)])

    settings = _espn_settings(con)

    assert {key: value for key, value in settings.items() if key.startswith("k_") and key.endswith("pts")} == {
        "k_fg_0_39_pts": 3.0, "k_fg_40_49_pts": 4.0, "k_fg_50_59_pts": 5.0, "k_fg_60_pts": 6.0,
        "k_fg_miss_pts": -1.0, "k_pat_pts": 1.0, "k_pat_miss_pts": 0.0,
    }
