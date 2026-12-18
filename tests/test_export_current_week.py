"""One current week for the export — GOD-54 complete-export part. The manifest's per-league current
week and the warehouse models keyed on `sleeper_nfl_state` (waiver_rankings, streamers,
trade_value, league_rosters, ros_points) must read the same value, so the export takes
`sleeper_nfl_state.week` instead of working its own out from a UTC date and `schedules`.
"""

import pandas as pd

from src.export.current_week import current_week_entries

LEAGUES = pd.DataFrame({
    "league_key": ["sleeper", "espn"],
    "season": [2026, 2026],
})


# 1. Every league gets the state's week, with its own league_key and season.
def test_every_league_gets_the_nfl_state_week():
    assert current_week_entries(LEAGUES, state_week=15) == [
        {"league_key": "espn", "season": 2026, "week": 15},
        {"league_key": "sleeper", "season": 2026, "week": 15},
    ]


# 2. Monday night after 5 PM Mountain is already Tuesday in UTC. The old rule (earliest week whose
#    last game date has not passed a UTC date) moved to week 16 at that moment while the
#    sleeper_nfl_state-keyed models stayed on week 15. The entries take no date at all, so they
#    stay on the state's week 15 however late it is.
def test_monday_night_agrees_with_the_state_week_the_models_use():
    entries = current_week_entries(LEAGUES, state_week=15)

    assert {entry["week"] for entry in entries} == {15}


# 3. numpy values straight from a DataFrame come out as plain ints, so json.dumps accepts them.
def test_values_are_plain_ints():
    entries = current_week_entries(LEAGUES, state_week=pd.Series([15]).iloc[0])

    assert all(type(entry["week"]) is int and type(entry["season"]) is int for entry in entries)
