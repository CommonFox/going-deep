"""Locks around the export folder and the publish step.

`snapshot_lock` is on one export folder, shared by the build that writes it and the publish that
uploads it. A publish must see one complete snapshot: a rebuild rewriting files (or replacing the
manifest) while they upload would publish mixed data under a manifest that no longer describes
them. The build holds it from before it clears the old manifest until it has written the new one; a
publish holds it from before it reads the manifest until cleanup is done.

`publish_lock` is one lock per computer, outside any worktree, so publishes from different
worktrees of the same computer take turns instead of sweeping each other's generations. Reach
beyond one computer comes from the designated publisher recorded in the store (see
`scripts/publish_export.py`), not from either lock: `flock` knows nothing of other machines.
"""

import fcntl
import tempfile
from contextlib import contextmanager
from pathlib import Path

PUBLISH_LOCK_PATH = Path(tempfile.gettempdir()) / "going-deep-publish.lock"


@contextmanager
def _flock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def snapshot_lock(export_path: Path):
    return _flock(export_path / ".snapshot.lock")


def publish_lock():
    return _flock(PUBLISH_LOCK_PATH)
