"""The per-build ledger of feeds that were fetched successfully.

A snapshot archive skips writing when a fetch returns nothing new, so a snapshot's filename cannot
say whether this build's fetch worked. The ledger can.
"""

from src.silver import fetch_log


# 1. A feed recorded under this build's id is reported for that build and not for another.
def test_recorded_feed_is_reported_for_its_own_build_only(tmp_path):
    path = tmp_path / "fetch_log.jsonl"
    fetch_log.record("sleeper_projections", build_id="b1", path=path)
    fetch_log.record("sleeper_rosters", build_id="b0", path=path)

    assert fetch_log.fetched_in(path, "b1") == {"sleeper_projections"}


# 2. No ledger yet means nothing was fetched.
def test_missing_ledger_means_nothing_fetched(tmp_path):
    assert fetch_log.fetched_in(tmp_path / "none.jsonl", "b1") == set()


# 3. Outside a build (no id) a record is a no-op rather than a stray unmatchable line.
def test_record_without_a_build_id_writes_nothing(tmp_path):
    path = tmp_path / "fetch_log.jsonl"
    fetch_log.record("sleeper_projections", build_id=None, path=path)
    assert not path.exists()
