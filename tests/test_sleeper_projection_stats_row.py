"""Mapping one Sleeper weekly-projection API row into its stat-line warehouse row (stat projections
page, part of GOD-9's plan).

`load_projections` used to keep only the `pts_*` buckets and `rec`; the archive's `stats` object
holds the whole projected stat line. The stat line goes to its own table so `sleeper_projections`
keeps the exact columns every existing reader sees (that mapping is `test_sleeper_projection_row.py`,
untouched). The row below is a real archived 2026 week-1 row (Sam Darnold), trimmed of stats that
are not part of the page's line.
"""

from src.silver.sleeper import STAT_LINE_COLUMNS, _projection_stats_row

DARNOLD_WEEK_1 = {
    "player_id": "4943",
    "player": {"first_name": "Sam", "last_name": "Darnold", "position": "QB"},
    "team": "SEA",
    "opponent": "NE",
    "season": "2026",
    "week": 1,
    "stats": {
        "pass_att": 32.56, "pass_yd": 243.94, "pass_td": 1.71, "pass_int": 0.9,
        "rush_att": 2.92, "rush_yd": 9.79, "rush_td": 0.1, "fum_lost": 0.19,
        "pts_ppr": 17.11, "adp_dd_ppr": 114.0,
    },
}


# 1. The normal case: every counting stat comes from `stats` under the column name the page shows.
def test_maps_a_passer_stat_line():
    result = _projection_stats_row(DARNOLD_WEEK_1)

    assert result == {
        "sleeper_id": "4943", "season": "2026", "week": 1, "team": "SEA", "opponent": "NE",
        "pass_att": 32.56, "pass_yd": 243.94, "pass_td": 1.71, "pass_int": 0.9,
        "rush_att": 2.92, "rush_yd": 9.79, "rush_td": 0.1,
        "rec_tgt": None, "rec": None, "rec_yd": None, "rec_td": None,
        "fum_lost": 0.19,
    }


# 2. A stat Sleeper did not publish for the player stays None, never 0: a WR with no pass_att key
#    is "not projected to throw", which a sort must not rank as a real projected zero.
def test_absent_stat_is_none_not_zero():
    row = {**DARNOLD_WEEK_1, "stats": {"rec_tgt": 8.1, "rec": 5.4, "rec_yd": 66.0, "rec_td": 0.4}}

    result = _projection_stats_row(row)

    assert result["pass_att"] is None
    assert result["rec_tgt"] == 8.1
    assert result["fum_lost"] is None


# 3. A missing `stats` object (a player projected for zero involvement) leaves every stat None
#    rather than raising, and keeps the row's identity so the load stays rectangular.
def test_missing_stats_object_leaves_every_stat_none():
    result = _projection_stats_row({**DARNOLD_WEEK_1, "stats": None})

    assert result["sleeper_id"] == "4943"
    assert all(result[column] is None for column in STAT_LINE_COLUMNS)


# 4. The stat line is exactly the page's columns: no points bucket or ADP leaks in.
def test_stat_line_columns_are_the_pages_columns():
    assert STAT_LINE_COLUMNS == [
        "pass_att", "pass_yd", "pass_td", "pass_int",
        "rush_att", "rush_yd", "rush_td",
        "rec_tgt", "rec", "rec_yd", "rec_td",
        "fum_lost",
    ]
