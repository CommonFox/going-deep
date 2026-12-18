"""Current-week entries for the export manifest — GOD-54 complete-export part (earlier: #128).

`waiver_rankings`, `streamer_projections`, `trade_value`, `league_rosters` and `ros_points` all
read their week from `sleeper_nfl_state`. The manifest's per-league current week reads it too, so a
page and the table it opens never disagree. An earlier rule worked the week out from `schedules`
and a UTC date, which moved to the next week on Monday evening after 5 PM Mountain while those
models stayed on the old one.

Pure: a frame of leagues and the state's week in, entries out. The warehouse read belongs to
`src/export/build.py`.
"""

import pandas as pd


def current_week_entries(leagues: pd.DataFrame, state_week: int) -> list[dict]:
    """One `{league_key, season, week}` per row of `leagues` (`league_key`, `season` columns),
    every one at `state_week`, sorted by league and season."""
    entries = [
        {"league_key": row["league_key"], "season": int(row["season"]), "week": int(state_week)}
        for _, row in leagues.iterrows()
    ]
    return sorted(entries, key=lambda entry: (entry["league_key"], entry["season"]))
