"""Build `projection_accuracy`: how far each weekly projection source landed from what players
actually scored, by position — the data behind the Stats section's Projection accuracy page
(GOD-54's accuracy feature).

Pure warehouse-to-warehouse — no fetch step, no network. Built from `sleeper_projection_stats_snapshots`,
`espn_weekly_projections_snapshots`, `weekly_stats`, `schedules`, `ids` and `league_settings`.

## Only what a manager could have known at kickoff

Both weekly feeds accumulate one snapshot per capture (#117), and a snapshot taken after a game has
started, or days earlier than the week, is not the number anyone started a lineup on. Each player-
week is scored against the newest snapshot of each source captured strictly before *that player's
own* kickoff, and only when it is no older than `MAX_SNAPSHOT_AGE`. A week with no such snapshot is
left out of the source entirely rather than scored against a stale number. Today that is a small
set of weeks (the feeds were captured on few days), and every row lists the weeks it covers so a
reader never mistakes four weeks for a season.

Sources are compared on the same player-weeks: a player only one source projected at kickoff is in
neither's figures, so a gap between sources is never a gap in who they cover.

## Actuals in the league's own scoring

Actual points are `weekly_stats` rescored with `league_scoring.league_points` under each league's
coefficients, the same way `weekly_outcome_rates` does, so the two leagues differ where their
scoring differs. Sleeper's projected stat line is rescored the same way. ESPN publishes one number
in full-PPR scoring (checked against Sleeper's PPR column: 10.7 vs 9.8 for RBs, same ordering), so
for a league paying less per reception its projected receptions (Sleeper's, the only projected
reception count here) are charged back. ESPN's other scoring differences are not adjusted.

## Scope

QB, RB, WR and TE who played that week: a projected player who never took the field has no
`weekly_stats` row and is not in the sample, so every figure reads "given he played". K, P and DST
are not here — their actuals are not computed in league scoring anywhere in this warehouse. FantasyPros
publishes ranks, not points, so it is not a source.

Bias is projected minus actual, so a positive number is a source that over-projects. Rank
correlation is Spearman within each week, averaged over the weeks with at least `_MIN_WEEK_ROWS`
players at the position — the same clustering `weekly_backtest` uses.
"""

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

from src import console
from src.gold.league_scoring import STAT_COLUMNS, league_points
from src.query import q

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

# A snapshot older than this before kickoff is last week's view of the game, not the kickoff one.
# Chosen to include the Tuesday-to-Thursday capture of a week's first game and nothing earlier than
# the previous Sunday night.
MAX_SNAPSHOT_AGE = pd.Timedelta(days=4)

POSITIONS = ("QB", "RB", "WR", "TE")
_MIN_WEEK_ROWS = 5
_CAPTURED_AT_FORMAT = "%Y%m%dT%H%M%S%f"

# Sleeper projected stat column -> the `league_scoring.STAT_COLUMNS` name it scores as. Sleeper
# projects no two-point conversions and one combined fumbles-lost figure.
_SLEEPER_STAT_COLUMNS = {
    "pass_yd": "passing_yards", "pass_td": "passing_tds", "pass_int": "passing_interceptions",
    "rush_yd": "rushing_yards", "rush_td": "rushing_tds", "rec": "receptions",
    "rec_yd": "receiving_yards", "rec_td": "receiving_tds", "fum_lost": "rushing_fumbles_lost",
}

_COLUMNS = [
    "league_key", "season", "as_of_week", "source", "position", "n", "weeks", "mae", "rmse",
    "bias", "rank_corr",
]

_DDL = """
CREATE OR REPLACE TABLE projection_accuracy (
    league_key VARCHAR, season INTEGER, as_of_week INTEGER, source VARCHAR, position VARCHAR,
    n INTEGER, weeks VARCHAR, mae DOUBLE, rmse DOUBLE, bias DOUBLE, rank_corr DOUBLE
)
"""


def rescore_sleeper(projected: pd.DataFrame, league: pd.Series) -> pd.Series:
    """Each row's projected points in `league`'s scoring, from Sleeper's projected stat line.
    A stat the player is not projected for (NaN) counts as zero."""
    totals = pd.DataFrame(0.0, index=projected.index, columns=list(STAT_COLUMNS))
    for sleeper_column, stat in _SLEEPER_STAT_COLUMNS.items():
        totals[stat] = projected[sleeper_column].fillna(0.0)
    return league_points(totals, league)


def espn_in_league_scoring(
    espn_points: pd.Series, projected_receptions: pd.Series, league_rec_pts: float
) -> pd.Series:
    """ESPN's full-PPR points restated for a league paying `league_rec_pts` per reception. A row
    with no projected receptions is left as published."""
    return espn_points - (1.0 - league_rec_pts) * projected_receptions.fillna(0.0)


def at_kickoff(
    projections: pd.DataFrame, games: pd.DataFrame, max_age: pd.Timedelta = MAX_SNAPSHOT_AGE
) -> pd.DataFrame:
    """Each game joined to the newest projection of the same player and week captured strictly
    before its kickoff and no more than `max_age` earlier. A game with none is absent.

    `projections` needs player_id, week, captured_at (UTC timestamps); `games` needs player_id,
    week, kickoff (UTC). Other columns of either side pass through.
    """
    joined = projections.merge(games, on=["player_id", "week"])
    age = joined["kickoff"] - joined["captured_at"]
    joined = joined[(age > pd.Timedelta(0)) & (age <= max_age)]
    return (
        joined.sort_values("captured_at")
        .drop_duplicates(["player_id", "week", "kickoff"], keep="last")
        .reset_index(drop=True)
    )


def _rank_corr(group: pd.DataFrame) -> float:
    weekly = []
    for _, week in group.groupby("week"):
        if len(week) < _MIN_WEEK_ROWS or week["projected"].nunique() < 2 or week["actual"].nunique() < 2:
            continue
        weekly.append(stats.spearmanr(week["projected"], week["actual"]).statistic)
    return float(np.mean(weekly)) if weekly else float("nan")


def _summary(group: pd.DataFrame) -> dict:
    error = group["projected"] - group["actual"]
    return {
        "n": len(group),
        "weeks": ",".join(str(int(week)) for week in sorted(group["week"].unique())),
        "mae": error.abs().mean(),
        "rmse": float(np.sqrt((error**2).mean())),
        "bias": error.mean(),
        "rank_corr": _rank_corr(group),
    }


def accuracy_by_source_position(scored: pd.DataFrame) -> pd.DataFrame:
    """One row per (source, position) plus a pooled ALL row per source, from `scored`: one row per
    player-week with source, position, week, projected and actual (both in league scoring)."""
    rows = []
    for source, by_source in scored.groupby("source"):
        for position, group in by_source.groupby("position"):
            rows.append({"source": source, "position": position, **_summary(group)})
        rows.append({"source": source, "position": "ALL", **_summary(by_source)})
    return pd.DataFrame(
        rows, columns=["source", "position", "n", "weeks", "mae", "rmse", "bias", "rank_corr"]
    )


def _utc(captured_at: pd.Series) -> pd.Series:
    return pd.to_datetime(captured_at, format=_CAPTURED_AT_FORMAT, utc=True)


def _actual_games(league: pd.Series) -> pd.DataFrame:
    """Every QB/RB/WR/TE game played this season: identity, week, kickoff (UTC) and actual points
    in `league`'s scoring."""
    columns = ", ".join(f"SUM({stat}) AS {stat}" for stat in STAT_COLUMNS)
    played = q(
        f"SELECT player_id, ANY_VALUE(position) AS position, week, game_id, {columns} "
        "FROM weekly_stats WHERE season = ? AND season_type = 'REG' "
        "AND position IN ('QB', 'RB', 'WR', 'TE') GROUP BY player_id, week, game_id",
        [int(league["season"])],
    )
    schedule = q(
        "SELECT game_id, gameday, gametime FROM schedules WHERE season = ? AND gametime IS NOT NULL",
        [int(league["season"])],
    )
    played = played.merge(schedule, on="game_id")
    # Schedules are in US Eastern time; snapshots are stamped UTC.
    played["kickoff"] = (
        pd.to_datetime(played["gameday"] + " " + played["gametime"])
        .dt.tz_localize("America/New_York")
        .dt.tz_convert("UTC")
    )
    played["actual"] = league_points(played.fillna({stat: 0.0 for stat in STAT_COLUMNS}), league)
    return played[["player_id", "position", "week", "kickoff", "actual"]]


def _unambiguous_ids(column: str) -> pd.DataFrame:
    """player_id (gsis) -> `column` from the nflverse crosswalk, dropping any id that maps to more
    than one player, since a wrong join would score one player on another's projection."""
    ids = q(
        f"SELECT gsis_id AS player_id, CAST(CAST({column} AS BIGINT) AS VARCHAR) AS {column} "
        f"FROM ids WHERE gsis_id IS NOT NULL AND {column} IS NOT NULL"
    )
    ids = ids[~ids.duplicated(column, keep=False) & ~ids.duplicated("player_id", keep=False)]
    return ids


def both_sources(sleeper: pd.DataFrame, espn: pd.DataFrame) -> pd.DataFrame:
    """The player-weeks both sources projected at kickoff, one row per source each, so the two
    are always compared on the same players and never on whoever one of them happens to cover."""
    keys = sleeper[["player_id", "week"]].merge(espn[["player_id", "week"]])
    frames = [
        frame.merge(keys).assign(source=source).rename(columns={"points": "projected"})
        for source, frame in (("sleeper", sleeper), ("espn", espn))
    ]
    return pd.concat(frames)[["source", "position", "week", "projected", "actual"]]


def scored_frame(league: pd.Series) -> pd.DataFrame:
    """The kickoff-scored player-weeks of both sources in `league`'s scoring."""
    season = int(league["season"])
    games = _actual_games(league)

    sleeper = q(
        "SELECT sleeper_id, week, pass_yd, pass_td, pass_int, rush_yd, rush_td, rec, rec_yd, "
        "rec_td, fum_lost, captured_at FROM sleeper_projection_stats_snapshots WHERE season = ?",
        [str(season)],
    )
    sleeper["points"] = rescore_sleeper(sleeper, league)
    sleeper["captured_at"] = _utc(sleeper["captured_at"])
    sleeper = sleeper.merge(_unambiguous_ids("sleeper_id"), on="sleeper_id")
    sleeper_scored = at_kickoff(sleeper[["player_id", "week", "captured_at", "points", "rec"]], games)

    espn = q(
        "SELECT espn_id, week, projected_points AS points, captured_at "
        "FROM espn_weekly_projections_snapshots WHERE season = ?",
        [season],
    )
    espn["captured_at"] = _utc(espn["captured_at"])
    espn["espn_id"] = espn["espn_id"].astype("int64").astype(str)
    espn = espn.merge(_unambiguous_ids("espn_id"), on="espn_id")
    espn_scored = at_kickoff(espn[["player_id", "week", "captured_at", "points"]], games)
    # Sleeper's reception count from the kickoff snapshot nearest this game, for the ESPN scoring
    # restatement; a player Sleeper does not project keeps ESPN's published number.
    receptions = sleeper_scored[["player_id", "week", "rec"]]
    espn_scored = espn_scored.merge(receptions, on=["player_id", "week"], how="left")
    espn_scored["points"] = espn_in_league_scoring(
        espn_scored["points"], espn_scored["rec"], float(league["rec_pts"]),
    )

    return both_sources(sleeper_scored, espn_scored)


def accuracy_frame() -> pd.DataFrame:
    """Every league's `projection_accuracy` rows — the whole of the build except the write."""
    rows = []
    for _, league in q("SELECT * FROM league_settings").iterrows():
        scored = scored_frame(league)
        if scored.empty:
            console.note(f"projection_accuracy: no kickoff snapshots scored for {league['league_key']}")
            continue
        summary = accuracy_by_source_position(scored)
        summary.insert(0, "as_of_week", int(scored["week"].max()))
        summary.insert(0, "season", int(league["season"]))
        summary.insert(0, "league_key", league["league_key"])
        rows.append(summary)
    if not rows:
        return pd.DataFrame(columns=_COLUMNS)
    return pd.concat(rows)[_COLUMNS].reset_index(drop=True)


def build_projection_accuracy() -> None:
    frame = accuracy_frame()
    con = duckdb.connect(str(WAREHOUSE_PATH))
    con.execute(_DDL)
    con.execute("INSERT INTO projection_accuracy SELECT * FROM frame")
    con.close()
    console.table("projection_accuracy", len(frame))


if __name__ == "__main__":
    build_projection_accuracy()
