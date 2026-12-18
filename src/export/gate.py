"""Coverage gate: runs before the export and stops the build if a league's current week is bare.

`src/export/build.py` stamps `built_at` on every export and the site's freshness banner reads only
that stamp, so an export of a warehouse holding last week's projections would look fresh. For each
league's current week this checks that projections and rosters exist for it and that the feeds
behind them were fetched in this build (see `src/silver/fetch_log.py`), and names each feed that
fails. `problems` is pure; `main` is the edge that reads the warehouse and the ledger.

Set GOING_DEEP_AS_OF_WEEK (the same override `league_rosters` honors) and that week is checked
instead of the calendar's.
"""

import os
import sys

from src import console
from src.silver import fetch_log

# Feeds a league's own current-week data comes from; every league also needs Sleeper's projections,
# which `weekly_projections` is built on.
_LEAGUE_FEEDS = {
    "sleeper": ["sleeper_rosters"],
    "espn": ["espn_rosters", "espn_player_pool"],
}
_SHARED_FEEDS = ["sleeper_projections"]


def problems(
    entries: list[dict],
    projection_weeks: set[tuple[int, int]],
    roster_weeks: set[tuple[str, int, int]],
    fetched: set[str],
) -> list[str]:
    """One line per failure, each naming the feed. `entries` are `{league_key, season, week}`;
    `projection_weeks` the `(season, week)` pairs in `weekly_projections`; `roster_weeks` the
    `(league_key, season, week)` triples in `league_rosters`; `fetched` the feeds fetched this build.
    """
    found = []
    for entry in entries:
        league, season, week = entry["league_key"], entry["season"], entry["week"]
        if (season, week) not in projection_weeks:
            found.append(f"{league}: no weekly projections for {season} week {week}")
        if (league, season, week) not in roster_weeks:
            found.append(f"{league}: no rosters for {season} week {week} (league_rosters)")
        for feed in [*_SHARED_FEEDS, *_LEAGUE_FEEDS.get(league, [])]:
            line = f"{league}: {feed} was not fetched in this build"
            if feed not in fetched and line not in found:
                found.append(line)
    return found


def main() -> None:
    from src.export.build import _current_week_entries
    from datetime import UTC, datetime
    from src.query import q

    entries = _current_week_entries(datetime.now(UTC).date().isoformat())
    override = os.environ.get("GOING_DEEP_AS_OF_WEEK")
    if override:
        entries = [{**entry, "week": int(override)} for entry in entries]

    projections = q("SELECT DISTINCT season, week FROM weekly_projections")
    rosters = q("SELECT DISTINCT league_key, season, week FROM league_rosters")
    build = fetch_log.current_build_id()
    fetched = fetch_log.fetched_in(fetch_log.LOG_PATH, build) if build else set()

    found = problems(
        entries,
        {(int(r.season), int(r.week)) for r in projections.itertuples()},
        {(r.league_key, int(r.season), int(r.week)) for r in rosters.itertuples()},
        fetched,
    )
    if found:
        for line in found:
            console.note(f"coverage gate: {line}")
        sys.exit("coverage gate failed: export and publish skipped so the site keeps its last release")
    console.table("coverage_gate", len(entries), detail="current week covered")


if __name__ == "__main__":
    main()
