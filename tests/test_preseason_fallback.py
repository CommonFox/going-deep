"""A preseason-only source that fails to fetch in season falls back to its archived raw file.

FFToday, CBS, FantasyFootballCalculator past-season ADP and FantasyPros draft rankings publish
before the season and have nothing new in it, so an outage there must not stop a build. Their
archived raw file is the same data, so loading it loses nothing. A source with no archive has
nothing to fall back to and still fails: a missing file is not an outage, it is a missing source.

Weekly decision feeds are the opposite — see `test_weekly_feeds_do_not_fall_back.py`.
"""

import pytest
import requests

from src.silver import archive_fallback, cbs, fantasyfootballcalculator as ffc, fantasypros, fftoday


@pytest.fixture(autouse=True)
def fresh_notes():
    archive_fallback._noted.clear()


def _offline(*args, **kwargs):
    raise requests.ConnectionError("network is down")


def _server_error(*args, **kwargs):
    response = requests.Response()
    response.status_code = 503
    response.url = "https://example.test/"
    response._content = b"unavailable"
    return response


# 1. FFToday: the archived page comes back and the build is told why.
def test_fftoday_failure_returns_the_archived_page_and_says_so(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(fftoday, "RAW_DIR", tmp_path)
    monkeypatch.setattr(fftoday, "REQUEST_DELAY_SECONDS", 0)
    monkeypatch.setattr(requests, "get", _offline)
    archived = tmp_path / "proj_qb_ppr_2026.html"
    archived.write_text("<table>archived</table>")

    assert fftoday.fetch_season_projections("QB", "ppr", 2026) == archived

    note = capsys.readouterr().out
    assert "fftoday" in note and "proj_qb_ppr_2026.html" in note


# 2. CBS: an HTTP 503 (raise_for_status) falls back the same way a dropped connection does.
def test_cbs_http_error_returns_the_archived_page_and_says_so(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cbs, "RAW_DIR", tmp_path)
    monkeypatch.setattr(requests, "get", _server_error)
    archived = tmp_path / "proj_wr_ppr_2026.html"
    archived.write_text("<table>archived</table>")

    assert cbs.fetch_season_projections("WR", "ppr", 2026) == archived

    assert "cbs" in capsys.readouterr().out


# 3. FFC: a past season's ADP file is reused when the API is down.
def test_ffc_failure_returns_the_archived_adp_and_says_so(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ffc, "RAW_DIR", tmp_path)
    monkeypatch.setattr(requests, "get", _offline)
    archived = tmp_path / "adp_ppr_2019.json"
    archived.write_text('{"players": []}')

    assert ffc.fetch_adp("ppr", 2019) == archived

    assert "fantasyfootballcalculator" in capsys.readouterr().out


# 4. FantasyPros draft rankings: same, keyed on the scoring format.
def test_fantasypros_draft_failure_returns_the_archived_rankings_and_says_so(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(fantasypros, "RAW_DIR", tmp_path)
    monkeypatch.setattr(requests, "get", _offline)
    archived = tmp_path / "draft_half-ppr.json"
    archived.write_text("[]")

    assert fantasypros.fetch_draft_rankings("half-ppr") == archived

    assert "fantasypros" in capsys.readouterr().out


# 5. No archive means nothing to fall back on: the original error surfaces and the build stops.
def test_failure_without_an_archive_still_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(fftoday, "RAW_DIR", tmp_path)
    monkeypatch.setattr(fftoday, "REQUEST_DELAY_SECONDS", 0)
    monkeypatch.setattr(requests, "get", _offline)

    with pytest.raises(requests.ConnectionError):
        fftoday.fetch_season_projections("QB", "ppr", 2026)


# 6. A fetch that works is used and overwrites the archive — the fallback is only for failures.
def test_success_writes_the_fresh_page(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cbs, "RAW_DIR", tmp_path)
    (tmp_path / "proj_qb_ppr_2026.html").write_text("old")

    def fresh(*args, **kwargs):
        response = requests.Response()
        response.status_code = 200
        response._content = b"new"
        return response

    monkeypatch.setattr(requests, "get", fresh)

    path = cbs.fetch_season_projections("QB", "ppr", 2026)

    assert path.read_text() == "new"


# 7. An outage fails every file of a source alike; the note is printed once, not once per file.
def test_a_source_outage_is_noted_once(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ffc, "RAW_DIR", tmp_path)
    monkeypatch.setattr(requests, "get", _offline)
    for season in (2018, 2019, 2020):
        (tmp_path / f"adp_ppr_{season}.json").write_text('{"players": []}')

    for season in (2018, 2019, 2020):
        ffc.fetch_adp("ppr", season)

    assert capsys.readouterr().out.count("fantasyfootballcalculator") == 1
