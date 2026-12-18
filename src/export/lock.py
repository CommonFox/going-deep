"""One lock on the export folder, shared by the build that writes it and the publish that uploads it.

A publish must see one complete snapshot: a rebuild rewriting files (or replacing the manifest)
while they upload would publish mixed data under a manifest that no longer describes them. The
build holds this lock from before it clears the old manifest until it has written the new one; a
publish holds it from before it reads the manifest until cleanup is done. `flock` is per machine,
so it covers one export folder, not two machines publishing to one store.
"""

import fcntl
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def snapshot_lock(export_path: Path):
    export_path.mkdir(parents=True, exist_ok=True)
    with open(export_path / ".snapshot.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
