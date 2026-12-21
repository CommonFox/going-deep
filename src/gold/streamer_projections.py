"""Build `streamer_projections`: what each kicker, team defense and punter is projected to score
in every remaining week of the season, per league — the data behind the Streamers page.

Pure warehouse-to-warehouse Python/SQL — no fetch step, no network.

## Grain: league, season, as-of week, player, target week

`as_of_week` is the week the table was built for (Sleeper's current week, the same one
`weekly_projections` pins its FantasyPros join to); `target_week` runs from it through week 17, the
last fantasy week. One long table rather than three fixed columns, so the page can average the next
three weeks or the playoff weeks (15-17) without this table knowing either window. Week 18 is
published by Sleeper but is not a fantasy week in either league.

## Two projections, kept in their own columns

- `sleeper_points` — Sleeper's weekly number from `weekly_projections`, already in the bucket
  closest to the league's scoring. Sleeper publishes every week up front for kickers and defenses;
  for punters it often publishes none, or the current week only. Those weeks are null — unknown,
  never zero.
- `inhouse_points` — `kicker_punter_weekly`, the model the Lineup page ranks K and P on. It is
  shown only on the as-of week, because that is the week Lineup uses it for, and it is never
  averaged into `sleeper_points`. A defense has none.

## Byes

A team with no game in a target week is on bye: `is_bye` is true and `sleeper_points` is null even
if Sleeper lists a number (it lists 0 for byes), since a zero would read as a bad week rather than
no game. A player with no team is not assumed to be on bye.
"""

from pathlib import Path

import duckdb
import pandas as pd

from src import console
from src.gold.draft_board import _scoring_basis
from src.silver.teams import normalize_team

WAREHOUSE_PATH = Path("data/warehouse.duckdb")

STREAMER_POSITIONS = ("K", "DST", "P")
LAST_FANTASY_WEEK = 17

OUTPUT_COLUMNS = [
    "league_key", "season", "as_of_week", "player_id", "player_name", "position", "team",
    "target_week", "opponent", "is_bye", "sleeper_points", "inhouse_points",
]


def _opponents(schedule: pd.DataFrame) -> dict[tuple[str, int], str]:
    """(team, week) -> that week's opponent, both sides of every game, abbreviations canonical."""
    opponents = {}
    for home, away, week in zip(schedule["home_team"], schedule["away_team"], schedule["week"]):
        home, away = normalize_team(home), normalize_team(away)
        opponents[(home, int(week))] = away
        opponents[(away, int(week))] = home
    return opponents


def streamer_rows(
    players: pd.DataFrame,
    sleeper: pd.DataFrame,
    inhouse: pd.DataFrame,
    schedule: pd.DataFrame,
    *,
    league_key: str,
    season: int,
    as_of_week: int,
) -> pd.DataFrame:
    """One league's streamer rows.

    `players` is the league's K, DST and P identities (`player_id`, `player_name`, `position`,
    `team`, the fallback for a week `sleeper` has no team for); `sleeper` is `weekly_projections`
    already narrowed to the league's scoring basis (`player_id`, `week`, `sleeper_points`, and
    optionally `team`, the team that week's projection puts him on); `inhouse` is the league's `kicker_punter_weekly`
    (`player_id`, `week`, `projected_points`); `schedule` is the season's `week`/`home_team`/
    `away_team`.
    """
    opponents = _opponents(schedule)
    played_weeks = {week for _, week in opponents}
    sleeper_by = {
        (player, int(week)): points
        for player, week, points in zip(
            sleeper["player_id"], sleeper["week"], sleeper["sleeper_points"]
        )
    }
    team_by = (
        {
            (player, int(week)): team
            for player, week, team in zip(sleeper["player_id"], sleeper["week"], sleeper["team"])
            if team is not None and not pd.isna(team)
        }
        if "team" in sleeper else {}
    )
    inhouse_by = {
        (player, int(week)): points
        for player, week, points in zip(
            inhouse["player_id"], inhouse["week"], inhouse["projected_points"]
        )
    }

    rows = []
    for player in players[players["position"].isin(STREAMER_POSITIONS)].itertuples():
        fallback = normalize_team(player.team) if player.team is not None and not pd.isna(player.team) else None
        for week in range(as_of_week, LAST_FANTASY_WEEK + 1):
            team = team_by.get((player.player_id, week), fallback)
            opponent = opponents.get((team, week))
            # A week nobody plays at all (schedule not published yet) is not a bye for anyone.
            is_bye = team is not None and week in played_weeks and opponent is None
            sleeper_points = None if is_bye else sleeper_by.get((player.player_id, week))
            in_house = None
            if week == as_of_week and player.position in ("K", "P"):
                in_house = inhouse_by.get((player.player_id, week))
            rows.append({
                "league_key": league_key, "season": season, "as_of_week": as_of_week,
                "player_id": player.player_id, "player_name": player.player_name,
                "position": player.position, "team": team, "target_week": week,
                "opponent": opponent, "is_bye": is_bye,
                "sleeper_points": sleeper_points, "inhouse_points": in_house,
            })
    frame = pd.DataFrame(rows, columns=OUTPUT_COLUMNS)
    for column in ("sleeper_points", "inhouse_points"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame


def build_streamer_projections() -> None:
    con = duckdb.connect(str(WAREHOUSE_PATH))
    leagues = con.sql("SELECT * FROM league_settings").df()
    (as_of_week,) = con.execute("SELECT week FROM sleeper_nfl_state").fetchone()

    frames = []
    for _, league in leagues.iterrows():
        season = int(league["season"])
        league_key = league["league_key"]
        scoring = _scoring_basis(league)
        players = con.execute(
            "SELECT player_id, ANY_VALUE(player_name) AS player_name, position, "
            "ANY_VALUE(team) AS team FROM ("
            "  SELECT player_id, player_name, position, team FROM draft_board "
            "  WHERE league_key = ? "
            "  UNION ALL "
            "  SELECT player_id, player_name, position, team FROM weekly_projections "
            "  WHERE season = ? AND week = ? "
            "    AND player_id NOT IN (SELECT player_id FROM draft_board WHERE league_key = ?) "
            # A league that starts no punter has none on its board; adding every weekly punter would
            # put a page of rows on it that it can never use.
            "    AND position IN (SELECT position FROM draft_board WHERE league_key = ?)"
            ") WHERE position IN ('K', 'DST', 'P') GROUP BY player_id, position",
            [league_key, season, int(as_of_week), league_key, league_key],
        ).df()
        sleeper = con.execute(
            "SELECT player_id, week, sleeper_points, team FROM weekly_projections "
            "WHERE season = ? AND scoring = ? AND position IN ('K', 'DST', 'P')",
            [season, scoring],
        ).df().drop_duplicates(["player_id", "week"])
        inhouse = con.execute(
            "SELECT player_id, week, projected_points FROM kicker_punter_weekly "
            "WHERE league_key = ? AND season = ?", [league_key, season],
        ).df()
        schedule = con.execute(
            "SELECT week, home_team, away_team FROM schedules "
            "WHERE season = ? AND game_type = 'REG'", [season],
        ).df()
        frames.append(streamer_rows(
            players, sleeper, inhouse, schedule,
            league_key=league_key, season=season, as_of_week=int(as_of_week),
        ))

    streamers = pd.concat(frames, ignore_index=True)
    con.execute("CREATE OR REPLACE TABLE streamer_projections AS SELECT * FROM streamers")
    con.close()
    console.table("streamer_projections", len(streamers))


if __name__ == "__main__":
    build_streamer_projections()
