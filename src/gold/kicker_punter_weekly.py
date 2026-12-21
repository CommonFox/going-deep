"""Build `kicker_punter_weekly`: one week's projected points for each team's kicker and punter, in
each league's own scoring. This is what the lineup page ranks K and P on.

Pure warehouse-to-warehouse Python/SQL — no fetch step, no network.

## Three inputs, and what is deliberately not one

A kicker is projected from his team's Vegas implied total; a punter from the game total and his
team's implied total. Both take one adjustment for a cold game (under 40°F with the weather getting
in). Nothing about the player himself enters: a kicker's points correlate only 0.06 game to game,
and a team's field-goal attempts so far 0.07 with its next game's, so form and volume are noise that
a ranking would otherwise chase. Two players in the same spot get the same number.

Each is a linear fit on every game before the week being projected, so a week's own results never
reach its own projection. Expect little: walk-forward 2019-2025, the higher of two kickers is right
about 56% of the time.

## Temperature

Played games use `schedules.temp`; upcoming ones use `weather_forecasts` (`src/silver/weather.py`).
A game with neither is treated as not cold.

## Who gets a row

The players a team's roster lists as active at K or P that week (the latest roster for a week not
yet published). A bye, or a game with no betting line yet, produces no row — never a zero. The game priced is the one
for the team `weekly_projections` has the player on that week, since the roster lags a move.
"""

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from src import console
from src.gold.punters import _weekly_sql
from src.silver.teams import normalize_team
from src.silver.weather import EXPOSED_ROOFS

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

_COLD_BELOW_F = 40

FEATURES = {
    "K": ["implied_team_total", "cold"],
    "P": ["total_line", "implied_team_total", "cold"],
}

_FIRST_REPORT_SEASON = 2019

_OUTPUT_COLUMNS = [
    "league_key", "season", "week", "player_id", "player_name", "position", "team", "opponent",
    "implied_team_total", "total_line", "temp", "cold", "projected_points",
]


def kicker_points(lines: pd.DataFrame, league: pd.Series) -> pd.Series:
    """Each weekly kicking line's points under one league's scoring."""
    stats = lines.fillna(0)
    return (
        (stats["fg_made_0_19"] + stats["fg_made_20_29"] + stats["fg_made_30_39"])
        * league["k_fg_0_39_pts"]
        + stats["fg_made_40_49"] * league["k_fg_40_49_pts"]
        + stats["fg_made_50_59"] * league["k_fg_50_59_pts"]
        + stats["fg_made_60_"] * league["k_fg_60_pts"]
        + (stats["fg_missed"] + stats["fg_blocked"]) * league["k_fg_miss_pts"]
        + stats["pat_made"] * league["k_pat_pts"]
        + stats["pat_missed"] * league["k_pat_miss_pts"]
    )


def apply_forecasts(games: pd.DataFrame, forecasts: pd.DataFrame) -> pd.DataFrame:
    """`games` with a forecast temperature wherever no observed one exists yet."""
    by_game = forecasts.set_index("game_id")
    forecast_temp = pd.to_numeric(games["game_id"].map(by_game["temp"]))
    forecast_kickoff = pd.to_datetime(games["game_id"].map(by_game["kickoff"]))
    valid = games["roof"].isin(EXPOSED_ROOFS) & (pd.to_datetime(games["kickoff"]) == forecast_kickoff)
    return games.assign(temp=pd.to_numeric(games["temp"]).fillna(forecast_temp.where(valid)))


def add_cold(games: pd.DataFrame) -> pd.DataFrame:
    """`games` with `cold`: 1 for an exposed game under 40°F, else 0 (including unknown)."""
    cold = games["roof"].isin(EXPOSED_ROOFS) & (pd.to_numeric(games["temp"]) < _COLD_BELOW_F)
    return games.assign(cold=cold.astype(int))


def walk_forward(history: pd.DataFrame, games: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    """`games` with `projected_points`, each week fit on `history` strictly before it.

    `history` carries `season`, `week`, `points` and the features; `games` the same minus `points`.
    A game missing a feature (no betting line) is dropped, as is a week with no earlier history.
    """
    history = history.dropna(subset=[*features, "points"])
    games = games.dropna(subset=features)
    projected = []
    for (season, week), group in games.groupby(["season", "week"]):
        train = history[
            (history["season"] < season)
            | ((history["season"] == season) & (history["week"] < week))
        ]
        if train.empty:
            continue
        design = np.column_stack([np.ones(len(train)), train[features].to_numpy(float)])
        coefficients, *_ = np.linalg.lstsq(design, train["points"].to_numpy(float), rcond=None)
        target = np.column_stack([np.ones(len(group)), group[features].to_numpy(float)])
        projected.append(group.assign(projected_points=target @ coefficients))
    if not projected:
        return games.assign(projected_points=pd.Series(dtype=float)).iloc[0:0]
    return pd.concat(projected, ignore_index=True)


def current_specialists(rosters: pd.DataFrame, week: int) -> pd.DataFrame:
    """The active kickers and punters on `week`'s roster, or the latest earlier one."""
    weeks = rosters.loc[rosters["week"] <= week, "week"]
    latest = rosters[rosters["week"] == weeks.max()]
    active = latest[latest["position"].isin(FEATURES) & (latest["status"] == "ACT")]
    return active[["team", "position", "player_id", "player_name"]].reset_index(drop=True)


def resolve_week_teams(players: pd.DataFrame, week: int, weekly_teams: pd.DataFrame) -> pd.DataFrame:
    """`players` with `team` replaced by the team `weekly_projections` puts each on in `week`.

    The roster feed decides who is eligible but lags a move: the latest earlier roster still names
    the old team, whose game would then be priced. A player `weekly_projections` has no team for
    keeps the roster's.
    """
    resolved = dict(
        zip(
            weekly_teams.loc[weekly_teams["week"] == week, "player_id"],
            weekly_teams.loc[weekly_teams["week"] == week, "team"],
        )
    )
    teams = players["player_id"].map(resolved)
    return players.assign(team=teams.where(teams.notna(), players["team"]))


def _team_games(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    games = con.sql("""
        SELECT game_id, season, week, team, opponent, roof, temp, kickoff, total_line, implied_team_total
        FROM game_environment
    """).df()
    forecasts = con.sql("SELECT game_id, kickoff, temp FROM weather_forecasts").df()
    games = add_cold(apply_forecasts(games, forecasts))
    return games.assign(team=games["team"].map(normalize_team))


def _scored_lines(con: duckdb.DuckDBPyConnection, league: pd.Series, position: str) -> pd.DataFrame:
    """Every past regular-season kicker or punter game, with `points` in `league`'s scoring."""
    if position == "K":
        lines = con.sql(
            "SELECT * FROM weekly_stats WHERE season_type = 'REG' AND position = 'K'"
        ).df()
        lines = lines.assign(points=kicker_points(lines, league))
    else:
        lines = con.sql(_weekly_sql(league)).df()
    lines = lines[["season", "week", "team", "points"]]
    return lines.assign(team=lines["team"].map(normalize_team))


def _season_projections(
    con: duckdb.DuckDBPyConnection, league: pd.Series, position: str, games: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(history with each line's game, `games` of the league's season with projected points)."""
    history = _scored_lines(con, league, position).merge(games, on=["season", "week", "team"])
    upcoming = games[games["season"] == int(league["season"])]
    return history, walk_forward(history, upcoming, FEATURES[position])


def _pairwise_hit_rate(frame: pd.DataFrame) -> float:
    """Of every pair who played in the same week, the share where the higher projection scored more."""
    hits = pairs = 0
    for _, week in frame.groupby(["season", "week"]):
        first, second = np.triu_indices(len(week), 1)
        predicted = np.sign(week["projected_points"].to_numpy()[first]
                            - week["projected_points"].to_numpy()[second])
        actual = np.sign(week["points"].to_numpy()[first] - week["points"].to_numpy()[second])
        decided = (predicted != 0) & (actual != 0)
        hits += (predicted[decided] == actual[decided]).sum()
        pairs += decided.sum()
    return hits / pairs


@console.analysis
def _report(league_key: str, position: str, history: pd.DataFrame, table: pd.DataFrame) -> None:
    past = history[history["season"] >= _FIRST_REPORT_SEASON]
    backtest = walk_forward(history, past, FEATURES[position])
    print(f"\n  {league_key} {position}: walk-forward pairwise hit rate")
    for season, group in backtest.groupby("season"):
        print(f"    {season}  {_pairwise_hit_rate(group):.3f}  ({len(group)} games)")
    print(f"    all   {_pairwise_hit_rate(backtest):.3f}  ({len(backtest)} games)")

    rows = table[(table["league_key"] == league_key) & (table["position"] == position)]
    played = history.loc[history["season"] == rows["season"].max(), "week"]
    week = played.max() + 1 if not played.empty else 1
    upcoming = rows[rows["week"] == week].sort_values("projected_points", ascending=False)
    print(f"\n  {league_key} {position}, week {week}")
    print(upcoming[["player_name", "team", "opponent", "implied_team_total", "total_line", "temp",
                    "projected_points"]].to_string(index=False))


def build_kicker_punter_weekly() -> None:
    con = duckdb.connect(str(WAREHOUSE_PATH))
    leagues = con.sql("SELECT * FROM league_settings").df()
    games = _team_games(con)
    weekly_teams = con.sql(
        "SELECT DISTINCT player_id, week, team FROM weekly_projections WHERE team IS NOT NULL"
    ).df()

    frames = []
    reports = []
    for _, league in leagues.iterrows():
        season = int(league["season"])
        rosters = con.execute(
            "SELECT week, team, position, status, player_id, player_name FROM rosters "
            "WHERE season = ?", [season],
        ).df()
        rosters = rosters.assign(team=rosters["team"].map(normalize_team))
        for position in FEATURES:
            if league[f"{position.lower()}_slots"] == 0:
                continue
            history, projected = _season_projections(con, league, position, games)
            for week, group in projected.groupby("week"):
                players = current_specialists(rosters, week)
                players = resolve_week_teams(
                    players[players["position"] == position], week, weekly_teams
                )
                frames.append(group.merge(players, on="team").assign(league_key=league["league_key"]))
            reports.append((league["league_key"], position, history))

    projections = pd.concat(frames, ignore_index=True)[_OUTPUT_COLUMNS]
    con.execute("CREATE OR REPLACE TABLE kicker_punter_weekly AS SELECT * FROM projections")
    con.close()

    console.table("kicker_punter_weekly", len(projections))
    for league_key, position, history in reports:
        _report(league_key, position, history, projections)


if __name__ == "__main__":
    build_kicker_punter_weekly()
