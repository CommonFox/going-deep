"""A weekly decision feed that fails must raise, even with an older copy sitting in the archive.

`src/export/build.py` stamps `built_at` on every export, and the site's freshness banner reads only
that stamp. Loading last week's projections after a failed fetch would therefore publish stale
numbers under a fresh date, which is worse than no new release at all.
"""

import pytest
import requests

from src.silver import espn, sleeper


def _offline(*args, **kwargs):
    raise requests.ConnectionError("network is down")


# 1. Sleeper projections: an archived snapshot exists and is still not used.
def test_sleeper_projections_failure_raises_despite_an_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(sleeper, "RAW_DIR", tmp_path)
    (tmp_path / "projections_2026_20261211T120000000000.json").write_text("[]")
    monkeypatch.setattr(requests, "get", _offline)

    with pytest.raises(requests.ConnectionError):
        sleeper.fetch_projections(2026, [15])


# 2. Sleeper rosters.
def test_sleeper_rosters_failure_raises_despite_an_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(sleeper, "RAW_DIR", tmp_path)
    (tmp_path / "rosters_1.json").write_text("[]")
    monkeypatch.setattr(requests, "get", _offline)

    with pytest.raises(requests.ConnectionError):
        sleeper.fetch_rosters("1")


# 3. ESPN rosters.
def test_espn_rosters_failure_raises_despite_an_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(espn, "RAW_DIR", tmp_path)
    monkeypatch.setattr(espn, "ESPN_S2", "s2")
    monkeypatch.setattr(espn, "SWID", "{swid}")
    (tmp_path / "rosters_1_2026.json").write_text("[]")
    monkeypatch.setattr(requests, "get", _offline)

    with pytest.raises(requests.ConnectionError):
        espn.fetch_rosters("1", 2026)
