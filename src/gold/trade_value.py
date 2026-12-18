"""Rest-of-season value per (league, player) on one cross-position scale — the first child of the
trade-tool epic (#113), and the number the Rest-of-Season Rankings page sorts by.

Pure warehouse-to-warehouse Python/SQL — no fetch step, no network. Built from `ros_points` (what
each player is still projected to score, in his league's own scoring), `league_settings`,
`draft_board` (for each player's team) and `game_environment` (for how many games that team has
left).

`trade_value = ros_points - replacement_level_points`. Raw points are not comparable across
positions: a 180-point QB and a 180-point RB are not equal assets, and `CONTEXT.md` names the only
unit in which they are — points over replacement.

## The replacement level is `points_over_replacement`'s, not a restatement of it

Each position's level comes from `points_over_replacement._replacement_levels`, called with
rest-of-season points standing in for season points, so the combined flex pool, the superflex
rule and the dedicated-starter counts are one definition shared by the realised, projected and
rest-of-season sides — the same guard `draft_value.py` applies, and for the same reason.

The level is therefore "the first player left off once every starter slot is filled *by
rest-of-season points*", not last season's. It moves as the season does, which is the point of a
rest-of-season value.

## Signed, not floored

`draft_value` floors value at zero because nobody has to draft a bust. A trade evaluator sums
values across a whole roster (`trade_eval.py`'s `trade_value_change`), where a below-replacement
player really does cost his slot, so this keeps the sign: replacement-level is exactly 0 and a
player worth less than the waiver wire is negative.

## Scope and gaps

QB/RB/WR/TE only, because `ros_points` carries nothing else (`weekly_stats` has no K/DST/P rows).
A player with no `ros_points` keeps his row with null values and takes no part in the replacement
level. `games_remaining` counts the games `ros_points` still projects: the team's games after the last week
`weekly_stats` holds (never past the as-of week), through week 18. A bye is no game. A player whose
team did not resolve has a null count, and one with none left has a null `ros_points_per_game`
rather than an infinite one.

As-of week is `sleeper_nfl_state.week`. It is not quite the same moment as `ros_points`: that table
nets out only the weeks `weekly_stats` actually holds, so the as-of week's own game is still inside
`ros_points` until its stats land, and a 17-game season projection runs through NFL week 18. The
game count below follows `ros_points`, not the as-of week.
"""

from pathlib import Path

import duckdb
import pandas as pd

from src import console
from src.gold.points_over_replacement import _replacement_levels

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

# The 17-game season projection `ros_points` subtracts from spans NFL weeks 1-18 (one bye).
LAST_PROJECTED_WEEK = 18

_OUTPUT_COLUMNS = [
    "league_key", "season", "week", "player_id", "player_name", "position", "team",
    "ros_points", "games_remaining", "ros_points_per_game", "position_rank",
    "replacement_level_points", "starters_at_position", "trade_value",
]


def games_remaining(team_games: pd.DataFrame, scored_through: int) -> dict[str, int]:
    """Games each team plays after `scored_through`, through the last projected week.

    `team_games`: one row per team per game, columns `team` and `week` (the shape of
    `game_environment`). A team on bye in a week simply has no row for it.
    """
    left = team_games[(team_games["week"] > scored_through) & (team_games["week"] <= LAST_PROJECTED_WEEK)]
    return left.groupby("team").size().to_dict()


def trade_value_frame(ros: pd.DataFrame, league: pd.Series) -> pd.DataFrame:
    """One league's players with value over replacement.

    `ros`: `player_id`, `player_name`, `position`, `ros_points` and `games_remaining` for the
    league's skill players. `league`: its `league_settings` row.
    """
    df = ros.copy()
    if not df["ros_points"].notna().any():
        # `_replacement_levels` has no level to compute from an empty pool and raises.
        for column in ("position_rank", "replacement_level_points", "starters_at_position", "trade_value"):
            df[column] = pd.Series(dtype="float64")
        df["ros_points_per_game"] = pd.Series(dtype="float64")
        return df
    projected = df[df["ros_points"].notna()].rename(columns={"ros_points": "league_points"})

    df["position_rank"] = (
        projected.groupby("position")["league_points"].rank(ascending=False, method="first")
        .reindex(df.index).astype("Int64")
    )
    df = df.merge(_replacement_levels(projected, league), on="position", how="left")
    df["trade_value"] = df["ros_points"] - df["replacement_level_points"]
    # A player with no ros_points has no value; his position's level is still defined.
    df.loc[df["ros_points"].isna(), ["replacement_level_points", "starters_at_position"]] = None
    df["ros_points_per_game"] = (df["ros_points"] / df["games_remaining"]).where(df["games_remaining"] > 0)
    return df


def build_trade_value() -> None:
    con = duckdb.connect(str(WAREHOUSE_PATH))
    season, week = con.execute("SELECT CAST(season AS BIGINT), week FROM sleeper_nfl_state").fetchone()
    leagues = con.sql("SELECT * FROM league_settings").df()
    team_games = con.sql(f"SELECT team, week FROM game_environment WHERE season = {season}").df()
    (last_scored,) = con.execute(
        "SELECT COALESCE(MAX(week), 0) FROM weekly_stats WHERE season = ? AND season_type = 'REG' "
        "AND week <= ?", [season, week],
    ).fetchone()
    left = games_remaining(team_games, last_scored)
    teams = con.sql("SELECT league_key, player_id, team FROM draft_board").df().drop_duplicates(
        ["league_key", "player_id"]
    )
    ros = con.sql(f"SELECT * FROM ros_points WHERE season = {season}").df()
    con.close()

    frames = []
    for _, league in leagues.iterrows():
        league_ros = ros[ros["league_key"] == league["league_key"]].merge(
            teams, on=["league_key", "player_id"], how="left",
        )
        # A resolved team with no games left is 0; an unresolved team stays null.
        league_ros["games_remaining"] = league_ros["team"].map(
            lambda team: None if pd.isna(team) else left.get(team, 0)
        ).astype("Int64")
        frame = trade_value_frame(league_ros, league)
        frame["week"] = week
        frames.append(frame)

    result = pd.concat(frames, ignore_index=True)[_OUTPUT_COLUMNS]
    con = duckdb.connect(str(WAREHOUSE_PATH))
    con.execute("CREATE OR REPLACE TABLE trade_value AS SELECT * FROM result")
    (count,) = con.execute("SELECT COUNT(*) FROM trade_value").fetchone()
    con.close()

    console.table("trade_value", count)


if __name__ == "__main__":
    build_trade_value()
