"""The kickoff-hour temperature behind the cold-weather adjustment."""

from src.silver.weather import kickoff_temperature, outdoor_upcoming_games

import pandas as pd

# The shape Open-Meteo returns with temperature_unit=fahrenheit, timezone=America/New_York.
RESPONSE = {
    "hourly": {
        "time": ["2026-12-20T12:00", "2026-12-20T13:00", "2026-12-20T14:00"],
        "temperature_2m": [36.1, 38.4, 40.2],
    }
}


def test_temperature_is_read_at_the_kickoff_hour():
    assert kickoff_temperature(RESPONSE, "2026-12-20", "13:00") == 38.4


def test_kickoff_outside_the_forecast_has_no_temperature():
    assert kickoff_temperature(RESPONSE, "2026-12-27", "13:00") is None


def game(game_id, roof, gameday, result=None, stadium_id="CIN00"):
    return {"game_id": game_id, "roof": roof, "gameday": gameday, "gametime": "13:00",
            "result": result, "stadium_id": stadium_id}


def test_only_unplayed_outdoor_games_inside_the_forecast_window_are_asked_about():
    games = pd.DataFrame([
        game("upcoming_outdoor", "outdoors", "2026-12-20"),
        game("upcoming_dome", "dome", "2026-12-20", stadium_id="DET00"),
        game("retractable_undecided", None, "2026-12-20", stadium_id="HOU00"),
        game("played", "outdoors", "2026-12-13", result=3.0),
        game("too_far_out", "outdoors", "2027-01-10"),
    ])
    assert outdoor_upcoming_games(games, "2026-12-17")["game_id"].tolist() == ["upcoming_outdoor"]


# A failed forecast fetch must blank the game's temperature, not leave an older forecast to be
# loaded later: weather_forecasts reads each game's latest snapshot.
import json

import requests

from src.silver import weather


def _down(*args, **kwargs):
    raise requests.ConnectionError("down")


def test_failed_fetch_supersedes_an_older_forecast_with_a_blank(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(weather, "RAW_DIR", tmp_path)
    old = tmp_path / "forecast_g1_20261215T120000000000.json"
    old.write_text(json.dumps([{"game_id": "g1", "kickoff": "2026-12-20 13:00", "temp": 18.0}]))
    monkeypatch.setattr(requests, "get", _down)
    game = type("Game", (), {"game_id": "g1", "gameday": "2026-12-20", "gametime": "13:00",
                              "stadium_id": "CIN00"})()

    weather.archive_forecast(game, 39.0955, -84.516)

    assert weather.latest_forecasts(tmp_path)["g1"]["temp"] is None
    assert "g1" in capsys.readouterr().out


def test_kickoff_forecast_includes_wind_in_miles_per_hour():
    from src.silver.weather import kickoff_wind
    response = {"hourly": {"time": ["2026-12-20T13:00"], "wind_speed_10m": [12.5]}}
    assert kickoff_wind(response, "2026-12-20", "13:00") == 12.5
