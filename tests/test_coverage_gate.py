"""The coverage gate that runs before export.

For each league's current week, projections and rosters must exist and the feeds behind them must
have been fetched in this build. A stale archive can satisfy the first test and not the second,
which is the case the gate exists for. `problems` returns one line per failure naming the feed, so
the build log says which source to look at.
"""

from src.export.gate import problems

SLEEPER = {"league_key": "sleeper", "season": 2026, "week": 15}
ESPN = {"league_key": "espn", "season": 2026, "week": 15}
ALL_FEEDS = {"sleeper_projections", "sleeper_rosters", "espn_rosters", "espn_player_pool"}


def check(entries=(SLEEPER, ESPN), projection_weeks=None, roster_weeks=None, fetched=ALL_FEEDS):
    return problems(
        list(entries),
        {(2026, 15)} if projection_weeks is None else projection_weeks,
        {("sleeper", 2026, 15), ("espn", 2026, 15)} if roster_weeks is None else roster_weeks,
        set(fetched),
    )


# 1. Everything present and fetched this run: nothing to report.
def test_complete_current_week_passes():
    assert check() == []


# 2. Projections exist for week 14 only: the missing week 15 is named, with the Sleeper feed.
def test_missing_current_week_projection_is_named():
    found = check(projection_weeks={(2026, 14)})
    assert any("projections" in line and "week 15" in line for line in found)


# 3. A league with no roster rows for its current week is named by league.
def test_missing_roster_week_names_the_league():
    found = check(roster_weeks={("sleeper", 2026, 15)})
    assert len(found) == 1 and "espn" in found[0] and "rosters" in found[0]


# 4. Rows are present but the Sleeper projections fetch did not run this build: stale data.
def test_projections_not_fetched_this_run_is_named():
    found = check(fetched=ALL_FEEDS - {"sleeper_projections"})
    assert any("sleeper_projections" in line for line in found)


# 5. ESPN's own feeds only matter to the ESPN league.
def test_espn_feeds_are_not_required_without_an_espn_league():
    assert check(entries=[SLEEPER], fetched={"sleeper_projections", "sleeper_rosters"}) == []
