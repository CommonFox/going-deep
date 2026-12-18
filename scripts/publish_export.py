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

import fcntl
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import console  # noqa: E402
from src.export.build import EXPORT_PATH  # noqa: E402

load_dotenv()

BLOB_READ_WRITE_TOKEN = os.environ.get("BLOB_READ_WRITE_TOKEN")


MANIFEST = "manifest.json"
GENERATIONS = "generations/"


class VercelStore:
    """The four blob operations a publish needs, over the Vercel Blob SDK."""

    def __init__(self, token: str):
        self.token = token

    def put(self, pathname: str, data: bytes) -> None:
        from vercel.blob import put

        # Only the pointer is ever replaced; a generation file is written once, never overwritten.
        put(pathname, data, access="private", content_type="application/json",
            overwrite=pathname == MANIFEST, token=self.token)

    def size(self, pathname: str) -> int | None:
        from vercel.blob import head

        try:
            return head(pathname, token=self.token).size
        except Exception as error:  # the SDK raises its own not-found type, which differs by version
            if "not" in type(error).__name__.lower() and "found" in type(error).__name__.lower():
                return None
            raise

    def read(self, pathname: str) -> bytes | None:
        from vercel.blob import get

        # The pointer is overwritten in place, so a cached read can return the generation before last.
        result = get(pathname, access="private", token=self.token, use_cache=False)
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


def _listed_files(export_path: Path, manifest_bytes: bytes) -> dict[str, Path]:
    """Relative pathname -> local file for every file the manifest's `available` lists. Raises,
    naming every missing one, so a pointer is never built over a file that does not exist."""
    entries = json.loads(manifest_bytes).get("available", [])
    listed = {
        f"{entry['table']}/{entry['league_key']}/{entry['season']}-{entry['week']}.json"
        for entry in entries
    }
    missing = sorted(name for name in listed if not (export_path / name).is_file())
    if missing:
        raise RuntimeError(
            f"the manifest lists files missing from {export_path}: {', '.join(missing[:5])} — "
            "rebuild with `python -m src.export.build` before publishing."
        )
    return {name: export_path / name for name in sorted(listed)}


def publish_export(export_path: Path = EXPORT_PATH, store=None) -> int:
    """Publishes the export as one generation and returns the number of files written."""
    if store is None:
        if not BLOB_READ_WRITE_TOKEN:
            raise RuntimeError(
                "BLOB_READ_WRITE_TOKEN must be set to publish the export — see .env.example and "
                "the Vercel Blob store setup in README.md."
            )
        store = VercelStore(BLOB_READ_WRITE_TOKEN)
    manifest_path = export_path / MANIFEST
    if not manifest_path.exists():
        raise RuntimeError(f"{manifest_path} does not exist — run `python -m src.export.build` first.")

    manifest_bytes = manifest_path.read_bytes()
    generation = _generation_of(manifest_bytes)
    if not generation:
        raise RuntimeError(f"{manifest_path} names no generation — rebuild with `python -m src.export.build`.")
    files = _listed_files(export_path, manifest_bytes)

    # One publisher at a time on this machine, held through cleanup: an overlapping publish would
    # otherwise delete the other's verified files, or read a pointer that is about to move.
    with open(export_path / ".publish.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _publish_locked(store, generation, manifest_bytes, files)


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

    store.put(MANIFEST, manifest_bytes)

    keep = {generation, previous}
    stale = [
        name for name in store.list(GENERATIONS)
        if name[len(GENERATIONS):].split("/", 1)[0] not in keep
    ]
    if stale:
        try:
            store.delete(stale)
        except Exception as error:
            # The pointer has already moved; leftovers are removed by the next publish.
            console.note(f"published, but deleting {len(stale)} old generation files failed: {error}")

    console.table("blob_export", len(uploaded), detail=f"files in generation {generation}")
    return written


if __name__ == "__main__":
    publish_export()
