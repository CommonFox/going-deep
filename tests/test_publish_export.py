"""Publishing one complete generation — GOD-54 complete-export part.

Readers must only ever see one complete build: every export file goes up under
`generations/<id>/`, every upload is confirmed, and only then does the root `manifest.json`
(the pointer) change. The blob store is a small in-memory stand-in for the four calls the real
store adapter makes, with a switch to fail the Nth upload.
"""

from __future__ import annotations

import importlib
import json
import sys

import pytest

sys.path.insert(0, "scripts")
publish = importlib.import_module("publish_export")


@pytest.fixture(autouse=True)
def _designated_name(monkeypatch):
    monkeypatch.setenv("GOING_DEEP_PUBLISHER", "mac-a")


class FakeStore:
    def __init__(self, fail_on_put: int | None = None, drop: str | None = None):
        self.blobs: dict[str, bytes] = {}
        self.put_log: list[str] = []
        self.fail_on_put = fail_on_put
        self.drop = drop

    def create(self, pathname: str, data: bytes) -> bool:
        if pathname in self.blobs:
            return False
        self.put(pathname, data)
        return True

    def put(self, pathname: str, data: bytes) -> None:
        counted = [n for n in self.put_log if n != "publisher.json"]
        if pathname != "publisher.json" and self.fail_on_put is not None and len(counted) + 1 == self.fail_on_put:
            raise ConnectionError("upload failed")
        self.put_log.append(pathname)
        if pathname != self.drop:
            self.blobs[pathname] = data

    def size(self, pathname: str) -> int | None:
        return len(self.blobs[pathname]) if pathname in self.blobs else None

    def read(self, pathname: str) -> bytes | None:
        return self.blobs.get(pathname)

    def list(self, prefix: str) -> list[str]:
        return sorted(name for name in self.blobs if name.startswith(prefix))

    def delete(self, pathnames: list[str]) -> None:
        for name in pathnames:
            self.blobs.pop(name, None)


LISTED = [
    {"table": "optimal_lineup", "league_key": "sleeper", "season": 2026, "week": 15},
    {"table": "optimal_lineup_bench", "league_key": "sleeper", "season": 2026, "week": 15},
    {"table": "trade_inputs", "league_key": "espn", "season": 2026, "week": 15},
]


def write_export(root, generation: str, lineup_marker: str = "x", available=LISTED) -> dict[str, bytes]:
    files = {
        "manifest.json": json.dumps(
            {
                "generation": generation, "schema_version": 2, "available": available,
                "tables": [], "current_week": [], "built_at": "2026-12-18T00:00:00+00:00",
            }
        ),
        "optimal_lineup/sleeper/2026-15.json": json.dumps([{"marker": lineup_marker}]),
        "optimal_lineup_bench/sleeper/2026-15.json": json.dumps([{"marker": lineup_marker}]),
        "trade_inputs/espn/2026-15.json": json.dumps({"marker": lineup_marker}),
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return {name: text.encode() for name, text in files.items()}


def seed(store: FakeStore, generation: str) -> None:
    store.blobs[f"generations/{generation}/optimal_lineup/sleeper/2026-15.json"] = b"old"
    store.blobs["manifest.json"] = json.dumps({"generation": generation}).encode()


def generations_in(store: FakeStore) -> set[str]:
    return {name.split("/")[1] for name in store.blobs if name.startswith("generations/")}


# 1. Every file goes up under the generation path and the root manifest is written last, so the
#    pointer never names files that have not landed.
def test_uploads_under_generation_path_and_writes_manifest_last(tmp_path):
    files = write_export(tmp_path, "G2")
    store = FakeStore()

    count = publish.publish_export(tmp_path, store)

    assert count == 3
    writes = [name for name in store.put_log if name != "publisher.json"]
    assert writes[-1] == "manifest.json"
    assert sorted(writes[:-1]) == [
        "generations/G2/optimal_lineup/sleeper/2026-15.json",
        "generations/G2/optimal_lineup_bench/sleeper/2026-15.json",
        "generations/G2/trade_inputs/espn/2026-15.json",
    ]
    assert store.blobs["manifest.json"] == files["manifest.json"]


# 2. A failure partway through the uploads leaves the root pointer on the old generation, and the
#    old generation's files are untouched, so readers stay on the last complete build.
def test_failed_upload_partway_leaves_pointer_on_old_generation(tmp_path):
    write_export(tmp_path, "G2")
    store = FakeStore(fail_on_put=2)
    seed(store, "G1")
    old_manifest = store.blobs["manifest.json"]

    with pytest.raises(ConnectionError):
        publish.publish_export(tmp_path, store)

    assert any(name.startswith("generations/G2/") for name in store.blobs), "no new file landed first"
    assert store.blobs["manifest.json"] == old_manifest
    assert store.blobs["generations/G1/optimal_lineup/sleeper/2026-15.json"] == b"old"


# 3. An upload that reports success but is not in the store afterwards stops the publish before
#    the pointer moves.
def test_upload_that_did_not_land_stops_before_the_pointer_moves(tmp_path):
    write_export(tmp_path, "G2")
    store = FakeStore(drop="generations/G2/trade_inputs/espn/2026-15.json")
    seed(store, "G1")
    old_manifest = store.blobs["manifest.json"]

    with pytest.raises(RuntimeError, match="trade_inputs"):
        publish.publish_export(tmp_path, store)

    assert store.blobs["manifest.json"] == old_manifest


# 4. After a switch the previous generation stays and anything older, including the leftovers of
#    an earlier failed publish, is deleted.
def test_keeps_previous_generation_and_deletes_older_ones(tmp_path):
    write_export(tmp_path, "G3")
    store = FakeStore()
    seed(store, "G2")
    store.blobs["generations/G1/optimal_lineup/sleeper/2026-15.json"] = b"older"
    store.blobs["generations/G0-orphan/optimal_lineup/sleeper/2026-15.json"] = b"orphan"

    publish.publish_export(tmp_path, store)

    assert generations_in(store) == {"G2", "G3"}


# 5. With no pointer in the store yet, only the new generation is kept.
def test_first_publish_keeps_only_the_new_generation(tmp_path):
    write_export(tmp_path, "G1")
    store = FakeStore()
    store.blobs["generations/stray/x.json"] = b"stray"

    publish.publish_export(tmp_path, store)

    assert generations_in(store) == {"G1"}


# 6. Publishing a generation that is already the pointer deletes nothing it still serves.
def test_republishing_the_current_generation_keeps_it(tmp_path):
    write_export(tmp_path, "G2")
    store = FakeStore()
    seed(store, "G2")

    publish.publish_export(tmp_path, store)

    assert generations_in(store) == {"G2"}


# 7. Files outside the generation, such as blobs the previous flat layout left at the root, are
#    never deleted: a deployed page of the older build still reads them until it is replaced.
def test_flat_layout_blobs_are_left_alone(tmp_path):
    write_export(tmp_path, "G2")
    store = FakeStore()
    store.blobs["optimal_lineup/sleeper/2026-15.json"] = b"flat"

    publish.publish_export(tmp_path, store)

    assert store.blobs["optimal_lineup/sleeper/2026-15.json"] == b"flat"


# 8. The manifest's own inventory is what gets published and verified: a listed file missing from
#    the local export stops the publish before anything is uploaded, so a rebuild that failed
#    partway can never produce a live pointer to a file that does not exist.
def test_a_listed_file_missing_locally_stops_before_any_upload(tmp_path):
    write_export(tmp_path, "G2")
    (tmp_path / "optimal_lineup_bench/sleeper/2026-15.json").unlink()
    store = FakeStore()
    seed(store, "G1")

    with pytest.raises(RuntimeError, match="optimal_lineup_bench"):
        publish.publish_export(tmp_path, store)

    assert store.put_log == []


# 9. A file on disk that the manifest does not list (left by an earlier build) is not uploaded.
def test_an_unlisted_file_on_disk_is_not_uploaded(tmp_path):
    write_export(tmp_path, "G2")
    (tmp_path / "waiver_rankings/espn").mkdir(parents=True)
    (tmp_path / "waiver_rankings/espn/2026-9.json").write_text("[]")
    store = FakeStore()

    publish.publish_export(tmp_path, store)

    assert not any("waiver_rankings" in name for name in store.blobs)


# 10. Retrying the same export after a failed publish finishes it: files already stored at their
#     size are not written again, and the pointer then moves, with the previous generation kept.
def test_retry_after_a_partial_failure_completes_without_rewriting_stored_files(tmp_path):
    write_export(tmp_path, "G2")
    store = FakeStore(fail_on_put=3)
    seed(store, "G1")
    with pytest.raises(ConnectionError):
        publish.publish_export(tmp_path, store)
    stored = set(store.put_log) - {"publisher.json"}
    store.fail_on_put = None
    store.put_log.clear()

    publish.publish_export(tmp_path, store)

    assert not stored & set(store.put_log)
    assert json.loads(store.blobs["manifest.json"])["generation"] == "G2"
    assert generations_in(store) == {"G1", "G2"}


# 11. Publishing the generation the pointer already names writes nothing: readers are using those
#     files, so they are never overwritten.
def test_republishing_the_current_generation_writes_nothing(tmp_path):
    write_export(tmp_path, "G2")
    store = FakeStore()
    seed(store, "G2")

    assert publish.publish_export(tmp_path, store) == 0
    assert [name for name in store.put_log if name != "publisher.json"] == []


# 12. Listing the old generations fails before the switch: the pointer has not moved, so the
#     publish fails visibly instead of leaving an operator unsure which export is live.
def test_a_cleanup_listing_failure_stops_before_the_pointer_moves(tmp_path):
    write_export(tmp_path, "G2")
    store = FakeStore()
    seed(store, "G1")
    old_manifest = store.blobs["manifest.json"]
    store.list = lambda prefix: (_ for _ in ()).throw(ConnectionError("list failed"))

    with pytest.raises(ConnectionError):
        publish.publish_export(tmp_path, store)

    assert store.blobs["manifest.json"] == old_manifest


# 13. A deletion failure after the switch is a successful publish with cleanup pending: readers
#     are on the new generation and the next publish removes the leftovers.
def test_a_deletion_failure_after_the_switch_still_succeeds(tmp_path):
    write_export(tmp_path, "G3")
    store = FakeStore()
    seed(store, "G2")
    store.blobs["generations/G1/optimal_lineup/sleeper/2026-15.json"] = b"older"
    store.delete = lambda names: (_ for _ in ()).throw(ConnectionError("delete failed"))

    publish.publish_export(tmp_path, store)

    assert json.loads(store.blobs["manifest.json"])["generation"] == "G3"
    assert "generations/G1/optimal_lineup/sleeper/2026-15.json" in store.blobs


# 14. A manifest the app would refuse is refused before anything is uploaded.
@pytest.mark.parametrize("field", ["generation", "tables", "current_week", "available", "built_at"])
def test_a_manifest_missing_a_pointer_field_is_refused_before_upload(tmp_path, field):
    write_export(tmp_path, "G2")
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    manifest.update({"tables": [], "current_week": [], "built_at": "2026-12-18T00:00:00+00:00"})
    del manifest[field]
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    store = FakeStore()

    with pytest.raises(RuntimeError, match=field):
        publish.publish_export(tmp_path, store)

    assert store.put_log == []


# 15. A publish that starts while the export build is running waits for it: the build clears the
#     old manifest and rewrites files, and the publish must neither fail on the missing manifest
#     nor upload half of a rebuild. It publishes what the finished build wrote.
def test_a_publish_started_during_a_build_waits_and_publishes_the_finished_build(tmp_path, monkeypatch):
    import threading

    import pandas as pd

    from src.export import build

    write_export(tmp_path, "OLD")
    in_build, release = threading.Event(), threading.Event()

    def blocking_q(sql, params=None):
        in_build.set()
        assert release.wait(5)
        if "FROM sleeper_nfl_state" in sql:
            return pd.DataFrame({"week": [15]})
        if "FROM league_settings" in sql:
            return pd.DataFrame({"league_key": ["sleeper"], "season": [2026]})
        return pd.DataFrame({"league_key": [], "season": [], "week": [], "as_of_week": []})

    monkeypatch.setattr(build, "q", blocking_q)
    monkeypatch.setattr(build, "EXPORT_PATH", tmp_path)
    monkeypatch.setattr(build, "_trade_inputs_files", lambda: [])
    monkeypatch.setattr(build, "_trade_suggestions_files", lambda: [])
    store = FakeStore()
    outcome, started = {}, threading.Event()

    def run_publish():
        started.set()
        try:
            outcome["count"] = publish.publish_export(tmp_path, store)
        except Exception as error:
            outcome["error"] = error

    builder = threading.Thread(target=build.build_export)
    builder.start()
    assert in_build.wait(5)
    publisher = threading.Thread(target=run_publish)
    publisher.start()
    assert started.wait(5)
    publisher.join(0.5)
    assert publisher.is_alive(), "the publish did not wait for the running build"
    release.set()
    builder.join(5)
    publisher.join(5)

    assert "error" not in outcome, outcome.get("error")
    assert json.loads(store.blobs["manifest.json"])["current_week"] == [
        {"league_key": "sleeper", "season": 2026, "week": 15}
    ]


def rewrite_manifest(root, change):
    manifest = json.loads((root / "manifest.json").read_text())
    change(manifest)
    (root / "manifest.json").write_text(json.dumps(manifest))


# 16. Whatever the app's parseManifest would refuse is refused here first, so a publish can never
#     replace the last readable pointer with one the app cannot use.
@pytest.mark.parametrize("change", [
    lambda m: m.update(schema_version=1),
    lambda m: m.update(built_at="not a date"),
    lambda m: m.update(current_week=[None]),
    lambda m: m.update(current_week=[{"league_key": "sleeper", "season": "2026", "week": 2}]),
    lambda m: m.update(available=[None]),
    lambda m: m.update(tables=[1]),
    lambda m: m["available"].append(
        {"table": "../manifest", "league_key": "x", "season": 1, "week": 1}),
    lambda m: m["available"].append(
        {"table": "optimal_lineup", "league_key": "a/b", "season": 1, "week": 1}),
], ids=["schema", "date", "null-week", "string-season", "null-entry", "table-type",
        "path-escape-table", "path-escape-league"])
def test_a_manifest_the_app_would_reject_leaves_the_old_pointer_intact(tmp_path, change):
    write_export(tmp_path, "G2")
    rewrite_manifest(tmp_path, change)
    store = FakeStore()
    seed(store, "G1")
    old_manifest = store.blobs["manifest.json"]

    with pytest.raises(RuntimeError):
        publish.publish_export(tmp_path, store)

    assert store.put_log == []
    assert store.blobs["manifest.json"] == old_manifest


# 17. One designated publisher per store. The first publish names itself in the store; a publish
#     from any other computer is refused before anything is written, so two machines cannot delete
#     each other's generations.
def test_the_first_publish_designates_its_computer_and_another_one_is_refused(tmp_path, monkeypatch):
    write_export(tmp_path, "G2")
    store = FakeStore()
    monkeypatch.setenv("GOING_DEEP_PUBLISHER", "mac-a")
    publish.publish_export(tmp_path, store)
    assert json.loads(store.blobs["publisher.json"])["publisher"] == "mac-a"

    write_export(tmp_path, "G3")
    monkeypatch.setenv("GOING_DEEP_PUBLISHER", "mac-b")
    store.put_log.clear()
    with pytest.raises(RuntimeError, match="mac-a"):
        publish.publish_export(tmp_path, store)
    assert store.put_log == []
    assert json.loads(store.blobs["manifest.json"])["generation"] == "G2"


# 18. The designated computer publishes again, from any worktree on it, and a deliberate handover
#     (designate=True) from another computer takes the role.
def test_the_designated_computer_publishes_again_and_a_handover_replaces_it(tmp_path, monkeypatch):
    write_export(tmp_path, "G2")
    store = FakeStore()
    monkeypatch.setenv("GOING_DEEP_PUBLISHER", "mac-a")
    publish.publish_export(tmp_path, store)
    write_export(tmp_path, "G3")
    publish.publish_export(tmp_path, store)
    assert json.loads(store.blobs["manifest.json"])["generation"] == "G3"

    write_export(tmp_path, "G4")
    monkeypatch.setenv("GOING_DEEP_PUBLISHER", "mac-b")
    publish.publish_export(tmp_path, store, designate=True)
    assert json.loads(store.blobs["publisher.json"])["publisher"] == "mac-b"
    assert json.loads(store.blobs["manifest.json"])["generation"] == "G4"


# 19. Two worktrees on one computer have different export folders but take the same publish lock:
#     two real publishes started together never interleave their uploads or sweeps.
def test_publishes_from_two_export_folders_on_one_computer_never_interleave(tmp_path, monkeypatch):
    import threading
    import time

    from src.export import lock

    monkeypatch.setattr(lock, "PUBLISH_LOCK_PATH", tmp_path / "publish.lock")
    first, second = tmp_path / "wt1", tmp_path / "wt2"
    write_export(first, "G2")
    write_export(second, "G3")
    store = FakeStore()
    slow_put = store.put
    store.put = lambda name, data: (time.sleep(0.02), slow_put(name, data))[1]
    gate = threading.Barrier(2)

    def run(folder):
        gate.wait()
        publish.publish_export(folder, store)

    threads = [threading.Thread(target=run, args=(folder,)) for folder in (first, second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)

    owners = [name.split("/")[1] for name in store.put_log if name.startswith("generations/")]
    switches = [i for i, name in enumerate(owners) if i and owners[i - 1] != name]
    assert len(set(owners)) == 2 and len(switches) == 1, f"uploads interleaved: {owners}"


# 20. The first claim of the designation is create-only: when another computer claims the store
#     between this one's read and write, this publish fails closed instead of overwriting it.
def test_a_competing_first_claim_fails_closed(tmp_path, monkeypatch):
    write_export(tmp_path, "G2")
    store = FakeStore()
    monkeypatch.setenv("GOING_DEEP_PUBLISHER", "mac-a")
    real_read = store.read
    store.read = lambda name: (
        store.blobs.update({"publisher.json": b'{"publisher": "mac-b"}'}) or None
        if name == "publisher.json" else real_read(name)
    )

    with pytest.raises(RuntimeError, match="claim"):
        publish.publish_export(tmp_path, store)

    assert json.loads(store.blobs["publisher.json"]) == {"publisher": "mac-b"}
    assert not any(name.startswith("generations/") for name in store.blobs)


# 21. A handover is refused while the holder is mid-publish (its marker is recent), and allowed
#     once the holder has finished.
def test_a_handover_waits_for_the_holder_to_finish_publishing(tmp_path, monkeypatch):
    from datetime import datetime, timezone

    write_export(tmp_path, "G2")
    store = FakeStore()
    now = datetime.now(timezone.utc).isoformat()
    store.blobs["publisher.json"] = json.dumps({"publisher": "mac-a", "publishing_since": now}).encode()
    monkeypatch.setenv("GOING_DEEP_PUBLISHER", "mac-b")

    with pytest.raises(RuntimeError, match="publishing"):
        publish.publish_export(tmp_path, store, designate=True)
    assert store.put_log == []

    store.blobs["publisher.json"] = json.dumps({"publisher": "mac-a", "publishing_since": None}).encode()
    publish.publish_export(tmp_path, store, designate=True)
    assert json.loads(store.blobs["publisher.json"])["publisher"] == "mac-b"


# 22. A publish marks itself in progress and clears the mark afterwards, even when it fails.
def test_the_publishing_mark_is_cleared_after_a_failed_publish(tmp_path, monkeypatch):
    write_export(tmp_path, "G2")
    store = FakeStore(fail_on_put=1)
    monkeypatch.setenv("GOING_DEEP_PUBLISHER", "mac-a")

    with pytest.raises(ConnectionError):
        publish.publish_export(tmp_path, store)

    assert json.loads(store.blobs["publisher.json"])["publishing_since"] is None


# 23. The Blob SDK raises a typed error for a missing blob; only that means "absent". Any other
#     service error still stops the publish.
def test_the_blob_adapter_reads_a_missing_blob_as_absent_but_not_other_errors(monkeypatch):
    errors = pytest.importorskip("vercel.blob.errors")
    blob = pytest.importorskip("vercel.blob")
    store = publish.VercelStore("token")

    monkeypatch.setattr(blob, "get", lambda *a, **k: (_ for _ in ()).throw(errors.BlobNotFoundError()))
    monkeypatch.setattr(blob, "head", lambda *a, **k: (_ for _ in ()).throw(errors.BlobNotFoundError()))
    assert store.read("publisher.json") is None
    assert store.size("x.json") is None

    monkeypatch.setattr(blob, "get", lambda *a, **k: (_ for _ in ()).throw(errors.BlobAccessError()))
    with pytest.raises(errors.BlobAccessError):
        store.read("publisher.json")


# 24. The date the app cannot parse in a browser (compact ISO) is refused at publish time.
def test_a_compact_iso_timestamp_is_refused(tmp_path):
    write_export(tmp_path, "G2")
    rewrite_manifest(tmp_path, lambda m: m.update(built_at="20261218T120000Z"))

    with pytest.raises(RuntimeError, match="built_at"):
        publish.publish_export(tmp_path, FakeStore())


def test_publisher_name_unset_is_refused_before_any_write(tmp_path, monkeypatch):
    """The designation must not depend on the hostname, which macOS changes with the network
    (GOD-69 publisher-name-stable)."""
    monkeypatch.delenv("GOING_DEEP_PUBLISHER")
    write_export(tmp_path, "G1")
    store = FakeStore()
    with pytest.raises(RuntimeError, match="GOING_DEEP_PUBLISHER"):
        publish.publish_export(tmp_path, store=store)
    assert store.put_log == []
