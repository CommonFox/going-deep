"""Build `schedule_strength`: for every NFL team and position, how much the defenses on its remaining
schedule have allowed that position — rest of season and playoff weeks apart. One row per
(league_key, season, week, team, position, horizon), where `week` is the as-of week the page shows
(games from that week on are "remaining").

Pure warehouse-to-warehouse Python/SQL — no fetch step, no network. Part of the FFA-style pages
plan (GOD-9); the page is `frontend/src/routes/ScheduleStrength.tsx`.

## Display only, not a forecast

`defense_vs_position` was ruled display-only by its #132 verdict: a defense's points allowed carry
a small signal about the next game, but it has not beaten the vendors' own weekly projection. This
table inherits that status. Its figure is what the remaining opponents *have allowed*, and the page
says so; nothing here weights a projection or issues a start/sit verdict.

## How it is built

Each defense's per-game points allowed to a position come from the same functions
`defense_vs_position` is built from (`_points_allowed_by_game`, `league_points`), so the two tables
can never disagree about scoring. They are re-averaged here rather than read back from
`defense_vs_position` because that table's row for week W deliberately leaves out week W's own game;
a schedule-strength figure as of the current week needs every game *through* the last one played,
even though `defense_vs_position` now also has rows for scheduled games.

A team's figure is the mean, over its remaining games in the window, of each opponent's
season-to-date points allowed per game to that position. `rank` 1 is the highest figure — the
softest remaining schedule — the direction `defense_vs_position.rank` already uses. An opponent
with no figure yet (no game observed) is left out of the mean rather than counted as zero;
`games_rated` says how many of `games` had one.

## Horizons

`horizon` rather than `window` because `window` is a reserved word in DuckDB SQL.

The league's own playoff start splits the remaining weeks: **ros** runs from the as-of week to the
week before it, **playoffs** from it through the last fantasy week (17 on both platforms; NFL week
18 is never a fantasy week). The two horizons never share a game. From the playoff start on no
rest-of-season weeks remain, so that horizon has no rows.

## K and D/ST

K is scored with `kicker_points`, the kicking path `kicker_punter_weekly` already uses, from
kicker lines in `weekly_stats` grouped by the opposing defense. D/ST is deliberately absent: no
league scoring for team defense exists in `league_settings`, and building one is a separate piece
of work. The page shows its column as unavailable.
"""

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from src import console
from src.gold.defense_vs_position import _points_allowed_by_game
from src.gold.kicker_punter_weekly import kicker_points
from src.gold.league_scoring import STAT_COLUMNS
from src.silver.teams import normalize_team

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

_SKILL_POSITIONS = ("QB", "RB", "WR", "TE")
_KICK_COLUMNS = (
    "fg_made_0_19", "fg_made_20_29", "fg_made_30_39", "fg_made_40_49", "fg_made_50_59",
    "fg_made_60_", "fg_missed", "fg_blocked", "pat_made", "pat_missed",
)

# Both leagues' fantasy seasons end with NFL week 17 (ESPN `finalScoringPeriod` 17, Sleeper's
# playoffs run three one-week rounds from its start week); regular-season week 18 is never played
# for fantasy points.
LAST_FANTASY_WEEK = 17

_OUTPUT_COLUMNS = [
    "league_key", "season", "week", "team", "position", "horizon", "first_week", "last_week",
    "games", "games_rated", "avg_points_allowed", "vs_league_avg_ratio", "rank",
]


def playoff_start_week(league_key: str, settings) -> int:
    """First fantasy playoff week, from the platform's own setting. `settings` is a mapping with
    Sleeper's `playoff_week_start` or ESPN's `matchupPeriodCount` (its regular-season length, so
    the playoffs start the week after)."""
    if league_key == "sleeper":
        return int(settings["playoff_week_start"])
    return int(settings["matchupPeriodCount"]) + 1


def team_games(schedule: pd.DataFrame, season: int) -> pd.DataFrame:
    """One (week, team, opponent) row per team per regular-season game of `season`."""
    games = schedule[(schedule["season"] == season) & (schedule["game_type"] == "REG")]
    away = games.rename(columns={"away_team": "team", "home_team": "opponent"})
    home = games.rename(columns={"home_team": "team", "away_team": "opponent"})
    both = pd.concat([away[["week", "team", "opponent"]], home[["week", "team", "opponent"]]])
    return both.assign(
        team=both["team"].map(normalize_team), opponent=both["opponent"].map(normalize_team)
    ).reset_index(drop=True)


def kicker_allowed_by_game(lines: pd.DataFrame, league: pd.Series) -> pd.DataFrame:
    """Kicker points scored against each defense per game in `league`'s scoring — the K row of
    the same per-game series `_points_allowed_by_game` builds for the skill positions."""
    scored = lines.assign(points_allowed=kicker_points(lines, league))
    grouped = scored.groupby(["season", "week", "opponent_team"], as_index=False)["points_allowed"].sum()
    return grouped.rename(columns={"opponent_team": "defense_team"}).assign(position="K")[
        ["season", "week", "defense_team", "position", "points_allowed"]
    ]


def season_to_date_allowed(by_game: pd.DataFrame, season: int, as_of_week: int) -> pd.DataFrame:
    """Each defense's mean points allowed per game to each position over `season`'s games strictly
    before `as_of_week`, with `games_observed` and the ratio to the all-defense mean at the same
    position. A defense that has a game this season but none before `as_of_week` is kept, with a
    null figure and zero games, so "not played yet" is never read as "allowed nothing"."""
    in_season = by_game[by_game["season"] == season]
    universe = in_season[["defense_team", "position"]].drop_duplicates()
    played = in_season[in_season["week"] < as_of_week]
    summary = played.groupby(["defense_team", "position"], as_index=False).agg(
        games_observed=("points_allowed", "count"),
        points_allowed_per_game=("points_allowed", "mean"),
    )
    out = universe.merge(summary, on=["defense_team", "position"], how="left")
    out["games_observed"] = out["games_observed"].fillna(0).astype(int)
    league_mean = out.groupby("position")["points_allowed_per_game"].transform("mean")
    out["vs_league_avg_ratio"] = out["points_allowed_per_game"] / league_mean
    return out.reset_index(drop=True)


def schedule_strength(
    allowed: pd.DataFrame,
    games: pd.DataFrame,
    league_key: str,
    season: int,
    as_of_week: int,
    playoff_start: int,
    last_week: int = LAST_FANTASY_WEEK,
) -> pd.DataFrame:
    """The schedule-strength rows for one (league, season, as-of week).

    `allowed` is `season_to_date_allowed`'s output and `games` is `team_games`'s; every team that
    appears in `games` gets a row for every position in `allowed` and every horizon that has
    weeks left, so the grid has no holes even for a team with no game in a horizon.
    """
    horizons = {
        "ros": (as_of_week, playoff_start - 1),
        "playoffs": (max(as_of_week, playoff_start), last_week),
    }
    positions = sorted(allowed["position"].unique())
    teams = sorted(games["team"].unique())
    frames = []
    for horizon, (first_week, last_in_horizon) in horizons.items():
        # Once the as-of week reaches the playoffs no rest-of-season weeks remain; writing the
        # backwards span (15 to 14) would show a grid of empty rows instead of an empty state.
        if first_week > last_in_horizon:
            continue
        in_horizon = games[(games["week"] >= first_week) & (games["week"] <= last_in_horizon)]
        base = pd.DataFrame(
            [(team, position) for team in teams for position in positions],
            columns=["team", "position"],
        )
        faced = in_horizon.merge(
            allowed, left_on="opponent", right_on="defense_team", how="left"
        )
        stats = faced.groupby(["team", "position"], as_index=False).agg(
            games_rated=("points_allowed_per_game", "count"),
            avg_points_allowed=("points_allowed_per_game", "mean"),
            vs_league_avg_ratio=("vs_league_avg_ratio", "mean"),
        )
        counts = in_horizon.groupby("team").size().rename("games").reset_index()
        frame = (
            base.merge(counts, on="team", how="left")
            .merge(stats, on=["team", "position"], how="left")
            .assign(horizon=horizon, first_week=first_week, last_week=last_in_horizon)
        )
        frame["games"] = frame["games"].fillna(0).astype(int)
        frame["games_rated"] = frame["games_rated"].fillna(0).astype(int)
        frame["rank"] = (
            frame.groupby("position")["avg_points_allowed"]
            .rank(ascending=False, method="min")
            .astype("Int64")
        )
        frames.append(frame)
    out = pd.concat(frames, ignore_index=True)
    out["league_key"] = league_key
    out["season"] = season
    out["week"] = as_of_week
    return out[_OUTPUT_COLUMNS]


def _league_playoff_start(con: duckdb.DuckDBPyConnection, league_key: str) -> int:
    if league_key == "sleeper":
        value = con.sql('SELECT "settings.playoff_week_start" AS v FROM sleeper_league').fetchone()[0]
        return playoff_start_week("sleeper", {"playoff_week_start": value})
    value = con.sql(
        'SELECT "settings.scheduleSettings.matchupPeriodCount" AS v FROM espn_league'
    ).fetchone()[0]
    return playoff_start_week("espn", {"matchupPeriodCount": value})


def build_schedule_strength() -> None:
    con = duckdb.connect(str(WAREHOUSE_PATH))
    stats = con.sql(f"""
        SELECT season, week, opponent_team, position, {", ".join(STAT_COLUMNS)}
        FROM weekly_stats
        WHERE season_type = 'REG' AND position IN {_SKILL_POSITIONS}
    """).df()
    kickers = con.sql(f"""
        SELECT season, week, opponent_team, {", ".join(_KICK_COLUMNS)}
        FROM weekly_stats WHERE season_type = 'REG' AND position = 'K'
    """).df()
    schedule = con.sql("SELECT season, game_type, week, away_team, home_team FROM schedules").df()
    leagues = con.sql("SELECT * FROM league_settings").df()

    frames = []
    for _, league in leagues.iterrows():
        season = int(league["season"])
        playoff_start = _league_playoff_start(con, league["league_key"])
        by_game = pd.concat(
            [_points_allowed_by_game(stats, league), kicker_allowed_by_game(kickers, league)],
            ignore_index=True,
        )
        by_game["defense_team"] = by_game["defense_team"].map(normalize_team)
        games = team_games(schedule, season)
        played = by_game.loc[by_game["season"] == season, "week"]
        # A week-1 view has nothing played to show, so views start at week 2 and run through the
        # week after the last one with results — the "current" week the rest of the app shows.
        current = min(int(played.max()) + 1, LAST_FANTASY_WEEK) if len(played) else 1
        for as_of_week in range(2, current + 1):
            allowed = season_to_date_allowed(by_game, season, as_of_week)
            frames.append(schedule_strength(
                allowed, games, league["league_key"], season, as_of_week, playoff_start,
            ))

    result = (
        pd.concat(frames, ignore_index=True) if frames
        else pd.DataFrame(columns=_OUTPUT_COLUMNS)
    )
    con.execute("CREATE OR REPLACE TABLE schedule_strength AS SELECT * FROM result")
    (count,) = con.execute("SELECT COUNT(*) FROM schedule_strength").fetchone()
    con.close()

    console.table("schedule_strength", count)


if __name__ == "__main__":
    build_schedule_strength()
