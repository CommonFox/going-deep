"""Publishes `data/export/` to the private Vercel Blob store the deployed SPA reads from (#130).

Deliberately not part of `src/export/`: that package's own contract (see `build.py`'s docstring)
is that nothing in it touches the network. Publishing is a distinct step for the same reason the
ticket treats it as one — the warehouse rebuild and the export write are local and reproducible
from the raw archive alone; handing the result to Vercel is a separate, network-dependent action
that can fail or be skipped without threatening that guarantee.

Readers must only ever see one complete build, so a publish is two phases. Every file goes up
under `generations/<id>/<relative path>` (the id comes from the manifest's `built_at` and commit),
each upload is confirmed present, and only then is the root `manifest.json` replaced. That manifest
is the pointer: the SPA reads it once and builds every other path from the generation it names. A
failed or unconfirmed upload raises before the pointer moves, so readers stay on the last complete
generation. After the switch the previous generation is kept (a page already open may still be
fetching from it) and every older one, failed publishes' leftovers included, is deleted.
Blobs outside `generations/` are never touched.

Requires `BLOB_READ_WRITE_TOKEN` (see `.env.example`) because this runs off Vercel, on whichever
machine just rebuilt the warehouse.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import console  # noqa: E402
from src.export.build import EXPORT_PATH, SCHEMA_VERSION  # noqa: E402
from src.export.lock import publish_lock, snapshot_lock  # noqa: E402

load_dotenv()

BLOB_READ_WRITE_TOKEN = os.environ.get("BLOB_READ_WRITE_TOKEN")


MANIFEST = "manifest.json"
PUBLISHER = "publisher.json"
GENERATIONS = "generations/"


class VercelStore:
    """The four blob operations a publish needs, over the Vercel Blob SDK."""

    def __init__(self, token: str):
        self.token = token

    def put(self, pathname: str, data: bytes) -> None:
        from vercel.blob import put

        # Only the pointer is ever replaced; a generation file is written once, never overwritten.
        put(pathname, data, access="private", content_type="application/json",
            overwrite=pathname in (MANIFEST, PUBLISHER), token=self.token)

    def create(self, pathname: str, data: bytes) -> bool:
        """Writes only if nothing is there; False when another writer got there first."""
        from vercel.blob import put
        from vercel.blob.errors import BlobError

        try:
            put(pathname, data, access="private", content_type="application/json",
                overwrite=False, token=self.token)
        except BlobError as error:
            if "already exists" in str(error).lower():
                return False
            raise
        return True

    def size(self, pathname: str) -> int | None:
        from vercel.blob import head
        from vercel.blob.errors import BlobNotFoundError

        try:
            return head(pathname, token=self.token).size
        except BlobNotFoundError:
            return None

    def read(self, pathname: str) -> bytes | None:
        from vercel.blob import get
        from vercel.blob.errors import BlobNotFoundError

        try:
            # The pointer is overwritten in place, so a cached read can return the generation before last.
            result = get(pathname, access="private", token=self.token, use_cache=False)
        except BlobNotFoundError:
            return None
        return result.content if result is not None and result.status_code == 200 else None

    def list(self, prefix: str) -> list[str]:
        from vercel.blob import iter_objects

        return [item.pathname for item in iter_objects(prefix=prefix, token=self.token)]

    def delete(self, pathnames: list[str]) -> None:
        from vercel.blob import delete

        delete(pathnames, token=self.token)


def _generation_of(manifest_bytes: bytes | None) -> str | None:
    if manifest_bytes is None:
        return None
    try:
        return json.loads(manifest_bytes).get("generation")
    except (ValueError, AttributeError):
        return None


_SAFE_PART = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*$")


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_key(entry) -> bool:
    return (
        isinstance(entry, dict) and isinstance(entry.get("league_key"), str)
        and _is_int(entry.get("season")) and _is_int(entry.get("week"))
    )


_BROWSER_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")


def _is_date(value) -> bool:
    """A timestamp the browser's Date.parse reads too: Python also accepts compact forms like
    20261218T120000Z, which the app would reject."""
    return isinstance(value, str) and _BROWSER_DATE.match(value) is not None


def _validated_manifest(manifest_bytes: bytes) -> dict:
    """The manifest as a dict, or a RuntimeError naming what the app would refuse: the same rules
    as `parseManifest` (frontend/src/lib/manifest.ts), plus path-safe table and league names, since
    they become blob pathnames."""
    manifest = json.loads(manifest_bytes)
    if not isinstance(manifest, dict):
        raise RuntimeError("manifest.json is not a JSON object.")
    available = manifest.get("available")
    checks = {
        "schema_version": manifest.get("schema_version") == SCHEMA_VERSION,
        "built_at": _is_date(manifest.get("built_at")),
        "generation": isinstance(manifest.get("generation"), str)
        and _SAFE_PART.match(manifest["generation"]) is not None,
        "tables": isinstance(manifest.get("tables"), list)
        and all(isinstance(item, str) for item in manifest["tables"]),
        "current_week": isinstance(manifest.get("current_week"), list)
        and all(_is_key(item) for item in manifest["current_week"]),
        "available": isinstance(available, list)
        and all(
            _is_key(item) and isinstance(item.get("table"), str)
            and _SAFE_PART.match(item["table"]) is not None
            and _SAFE_PART.match(item["league_key"]) is not None
            for item in available
        ),
    }
    bad = [name for name, ok in checks.items() if not ok]
    if bad:
        raise RuntimeError(
            f"manifest.json is missing or has malformed {', '.join(bad)} — rebuild with "
            "`python -m src.export.build`."
        )
    return manifest


def _listed_files(export_path: Path, manifest: dict) -> dict[str, Path]:
    """Relative pathname -> local file for every file the manifest's `available` lists. Raises,
    naming every missing one, so a pointer is never built over a file that does not exist."""
    try:
        listed = {
            f"{entry['table']}/{entry['league_key']}/{entry['season']}-{entry['week']}.json"
            for entry in manifest["available"]
        }
    except (KeyError, TypeError) as error:
        raise RuntimeError(f"manifest.json has a malformed available entry ({error!r}).") from error
    missing = sorted(name for name in listed if not (export_path / name).is_file())
    if missing:
        raise RuntimeError(
            f"the manifest lists files missing from {export_path}: {', '.join(missing[:5])} — "
            "rebuild with `python -m src.export.build` before publishing."
        )
    return {name: export_path / name for name in sorted(listed)}


def publisher_name() -> str:
    """Read only from the environment: a hostname changes with the network on a Mac without a
    fixed HostName, which would refuse the designated computer on itself."""
    name = os.environ.get("GOING_DEEP_PUBLISHER")
    if not name:
        raise RuntimeError("set GOING_DEEP_PUBLISHER (see .env.example) to name this publisher.")
    return name


HANDOVER_GRACE = timedelta(hours=1)


def _state(name: str, publishing: bool) -> bytes:
    since = datetime.now(timezone.utc).isoformat() if publishing else None
    return json.dumps({"publisher": name, "publishing_since": since}).encode()


def _check_designated(store, designate: bool) -> None:
    """One designated publisher per store, claimed create-only so two first publishes cannot both
    win. A handover (`designate`) is refused while the holder's in-progress mark is recent, so the
    old publisher has drained before the new one writes; a mark older than the grace is a crash.
    Another computer's publish would sweep generations this one is uploading, which no lock on
    this machine can prevent."""
    name = publisher_name()
    current = store.read(PUBLISHER)
    if current is None:
        if not store.create(PUBLISHER, _state(name, False)):
            raise RuntimeError("another publisher claimed this store first; re-run to see who holds it.")
        return
    held = json.loads(current)
    holder = held.get("publisher")
    if holder == name:
        return
    if not designate:
        raise RuntimeError(
            f"this store's designated publisher is {holder!r}, not {name!r}; publish from there, "
            "or hand over deliberately with `python scripts/publish_export.py --designate`."
        )
    since = held.get("publishing_since")
    if since and datetime.now(timezone.utc) - datetime.fromisoformat(since) < HANDOVER_GRACE:
        raise RuntimeError(
            f"{holder!r} is still publishing (since {since}); hand over after it finishes."
        )
    store.put(PUBLISHER, _state(name, False))


def publish_export(export_path: Path = EXPORT_PATH, store=None, designate: bool = False) -> int:
    """Publishes the export as one generation and returns the number of files written."""
    if store is None:
        if not BLOB_READ_WRITE_TOKEN:
            raise RuntimeError(
                "BLOB_READ_WRITE_TOKEN must be set to publish the export — see .env.example and "
                "the Vercel Blob store setup in README.md."
            )
        store = VercelStore(BLOB_READ_WRITE_TOKEN)
    manifest_path = export_path / MANIFEST
    # The build's lock, held from before the manifest is read through cleanup: the files and the
    # manifest cannot change while they upload, and one publisher at a time on this machine.
    with publish_lock(), snapshot_lock(export_path):
        if not manifest_path.exists():
            raise RuntimeError(f"{manifest_path} does not exist — run `python -m src.export.build` first.")
        manifest_bytes = manifest_path.read_bytes()
        manifest = _validated_manifest(manifest_bytes)
        files = _listed_files(export_path, manifest)
        _check_designated(store, designate)
        store.put(PUBLISHER, _state(publisher_name(), True))
        try:
            return _publish_locked(store, manifest["generation"], manifest_bytes, files)
        finally:
            store.put(PUBLISHER, _state(publisher_name(), False))


def _publish_locked(store, generation: str, manifest_bytes: bytes, files: dict[str, Path]) -> int:
    previous = _generation_of(store.read(MANIFEST))
    if previous == generation:
        # Readers are on these files; a generation is never rewritten once it is the pointer.
        console.note(f"generation {generation} is already published; nothing to do")
        return 0

    written = 0
    uploaded: dict[str, int] = {}
    for relative, file_path in files.items():
        data = file_path.read_bytes()
        pathname = f"{GENERATIONS}{generation}/{relative}"
        uploaded[pathname] = len(data)
        # A retry of the same build finds its earlier files already stored; they are not rewritten.
        if store.size(pathname) == len(data):
            continue
        store.put(pathname, data)
        written += 1
        console.archived(Path(pathname))

    for pathname, size in uploaded.items():
        if store.size(pathname) != size:
            raise RuntimeError(
                f"{pathname} is not in the store at its uploaded size — not switching the "
                "manifest, readers stay on the previous generation."
            )

    # Listed before the switch so a listing failure leaves the pointer where it was; only the
    # deletion, which cannot undo the switch, is allowed to fail afterwards.
    keep = {generation, previous}
    stale = [
        name for name in store.list(GENERATIONS)
        if name[len(GENERATIONS):].split("/", 1)[0] not in keep
    ]

    store.put(MANIFEST, manifest_bytes)

    if stale:
        try:
            store.delete(stale)
        except Exception as error:
            # The pointer has already moved; leftovers are removed by the next publish.
            console.note(
                f"generation {generation} is live; cleanup of {len(stale)} old files is pending ({error})"
            )

    console.table("blob_export", len(uploaded), detail=f"files in generation {generation}")
    return written


if __name__ == "__main__":
    publish_export(designate="--designate" in sys.argv[1:])
