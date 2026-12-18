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

        put(pathname, data, access="private", content_type="application/json",
            overwrite=True, token=self.token)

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

        result = get(pathname, access="private", token=self.token)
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


def publish_export(export_path: Path = EXPORT_PATH, store=None) -> int:
    """Publishes the export as one generation and returns the number of data files uploaded."""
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
    previous = _generation_of(store.read(MANIFEST))

    uploaded: dict[str, int] = {}
    for file_path in sorted(export_path.rglob("*.json")):
        relative = file_path.relative_to(export_path).as_posix()
        if relative == MANIFEST:
            continue
        data = file_path.read_bytes()
        pathname = f"{GENERATIONS}{generation}/{relative}"
        store.put(pathname, data)
        uploaded[pathname] = len(data)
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

    console.table("blob_export", len(uploaded), detail=f"files published as generation {generation}")
    return len(uploaded)


if __name__ == "__main__":
    publish_export()
