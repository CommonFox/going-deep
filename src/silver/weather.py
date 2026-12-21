"""Fetch and load kickoff-hour temperature and wind forecasts for upcoming outdoor games.

Schedules may omit temperature and wind, so upcoming games need forecasts. Open-Meteo is free and
needs no key; all it is sent is a stadium's coordinates and a date.

Forecasts are archived as snapshots (see `snapshots.py`): a forecast is only ever true of the moment
it was fetched, and `weather_forecasts` is each game's most recent one.
"""

import json
import math
from numbers import Real
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd
import requests

from src import console
from src.silver import snapshots

RAW_DIR = Path("data/raw/weather")
WAREHOUSE_PATH = Path("data/warehouse.duckdb")
_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# Open-Meteo's longest horizon is 16 days counting today.
_HORIZON_DAYS = 15

# Weather reaches the field. An undecided retractable roof (`roof` null) is left out: those
# stadiums close it in the cold.
EXPOSED_ROOFS = ("outdoors", "open")

# nflverse `stadium_id` -> (latitude, longitude), for every stadium that plays outdoors.
_STADIUMS = {
    "BAL00": (39.278, -76.623), "BOS00": (42.091, -71.264), "BUF00": (42.774, -78.787),
    "CAR00": (35.226, -80.853), "CHI98": (41.862, -87.617), "CIN00": (39.095, -84.516),
    "CLE00": (41.506, -81.699), "DEN00": (39.744, -105.020), "GNB00": (44.501, -88.062),
    "JAX00": (30.324, -81.637), "KAN00": (39.049, -94.484), "LON00": (51.556, -0.280),
    "LON02": (51.604, -0.066), "MEX00": (19.303, -99.150), "MIA00": (25.958, -80.239),
    "NAS00": (36.166, -86.771), "NYC01": (40.814, -74.074), "PHI00": (39.901, -75.168),
    "PIT00": (40.447, -80.016), "SEA00": (47.595, -122.332), "SFO01": (37.403, -121.970),
    "TAM00": (27.976, -82.503), "WAS00": (38.908, -76.864),
}

_COLUMNS = ["game_id", "kickoff", "temp", "wind"]


def outdoor_upcoming_games(games: pd.DataFrame, today: str) -> pd.DataFrame:
    """The unplayed, weather-exposed games close enough to `today` to have a forecast."""
    last = (date.fromisoformat(today) + timedelta(days=_HORIZON_DAYS)).isoformat()
    return games[
        games["result"].isna()
        & games["roof"].isin(EXPOSED_ROOFS)
        & (games["gameday"] >= today)
        & (games["gameday"] <= last)
    ]


def _kickoff_value(response: dict, gameday: str, gametime: str, field: str) -> float | None:
    hourly = response.get("hourly") if isinstance(response, dict) else None
    if not isinstance(hourly, dict):
        return None
    times, values = hourly.get("time"), hourly.get(field)
    if not isinstance(times, list) or not isinstance(values, list):
        return None
    hour = f"{gameday}T{gametime[:2]}:00"
    for timestamp, value in zip(times, values):
        if timestamp == hour and isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value):
            return float(value)
    return None


def kickoff_temperature(response: dict, gameday: str, gametime: str) -> float | None:
    """The forecast temperature for the hour the game kicks off, or None if it isn't covered."""
    return _kickoff_value(response, gameday, gametime, "temperature_2m")


def kickoff_wind(response: dict, gameday: str, gametime: str) -> float | None:
    return _kickoff_value(response, gameday, gametime, "wind_speed_10m")


def fetch_forecasts(today: str | None = None) -> None:
    """Archive a forecast for every upcoming outdoor game. Reads `schedules`.

    A failed request leaves that game without a new forecast and says so, rather than failing the
    build: the projection then treats it as not cold.
    """
    today = today or date.today().isoformat()
    con = duckdb.connect(str(WAREHOUSE_PATH), read_only=True)
    schedules = con.sql(
        "SELECT game_id, gameday, gametime, roof, stadium_id, result FROM schedules"
    ).df()
    con.close()

    for game in outdoor_upcoming_games(schedules, today).itertuples():
        if game.stadium_id not in _STADIUMS:
            console.note(f"weather: no coordinates for {game.stadium_id} ({game.game_id})")
            continue
        archive_forecast(game, *_STADIUMS[game.stadium_id])


def archive_forecast(game, latitude: float, longitude: float) -> None:
    """Archive one game's forecast. A failed request archives blank conditions instead.

    `load_forecasts` takes each game's newest snapshot, so skipping a failed game would leave an
    older forecast standing in for today's. The blank supersedes it, and the projection treats the
    game as not cold.
    """
    try:
        response = requests.get(
            _FORECAST_URL,
            params={
                "latitude": latitude,
                "longitude": longitude,
                "hourly": "temperature_2m,wind_speed_10m",
                "temperature_unit": "fahrenheit",
                "wind_speed_unit": "mph",
                # `gametime` is Eastern, so ask for the hours in Eastern too.
                "timezone": "America/New_York",
                "start_date": game.gameday,
                "end_date": game.gameday,
            },
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as error:
        console.note(f"weather: no forecast for {game.game_id}, conditions left blank: {error}")
        temp = wind = None
    else:
        temp = kickoff_temperature(payload, game.gameday, game.gametime)
        wind = kickoff_wind(payload, game.gameday, game.gametime)
    snapshots.save_json_snapshot(
        RAW_DIR, f"forecast_{game.game_id}",
        [{"game_id": game.game_id, "kickoff": f"{game.gameday} {game.gametime}", "temp": temp, "wind": wind}],
    )


def latest_forecasts(raw_dir: Path) -> dict[str, dict]:
    """Each game's most recently archived forecast row, with its `captured_at`."""
    latest = {}
    # Sorted by name, which within one game is capture order.
    for path in sorted(raw_dir.glob("forecast_*.json")):
        for row in json.loads(path.read_text()):
            latest[row["game_id"]] = {**row, "captured_at": snapshots.captured_at_of(path)}
    return latest


def load_forecasts() -> None:
    """Load each game's most recent archived forecast. Never touches the network."""
    latest = latest_forecasts(RAW_DIR)
    frame = pd.DataFrame(list(latest.values()), columns=[*_COLUMNS, "captured_at"]).astype(
        {"game_id": str, "kickoff": str, "temp": float, "wind": float, "captured_at": str}
    )

    con = duckdb.connect(str(WAREHOUSE_PATH))
    con.execute("CREATE OR REPLACE TABLE weather_forecasts AS SELECT * FROM frame")
    con.close()
    console.table("weather_forecasts", len(frame))


if __name__ == "__main__":
    fetch_forecasts()
    load_forecasts()
