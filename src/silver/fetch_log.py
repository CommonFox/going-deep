"""A ledger of which weekly feeds were fetched successfully during the current build.

Snapshot archives skip writing when a fetch returns nothing new, so a snapshot's filename cannot
show whether this build's fetch worked; the coverage gate (`src/export/gate.py`) reads this instead.
`scripts/build_warehouse.sh` sets GOING_DEEP_BUILD_ID once per build. Outside a build there is no id
and nothing is recorded.
"""

import json
import os
from pathlib import Path

LOG_PATH = Path("data/raw/fetch_log.jsonl")


def current_build_id() -> str | None:
    return os.environ.get("GOING_DEEP_BUILD_ID") or None


def record(feed: str, build_id: str | None = None, path: Path | None = None) -> None:
    build_id = build_id or current_build_id()
    if build_id is None:
        return
    path = path or LOG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as log:
        log.write(json.dumps({"feed": feed, "build": build_id}) + "\n")


def fetched_in(path: Path, build_id: str) -> set[str]:
    if not path.exists():
        return set()
    entries = (json.loads(line) for line in path.read_text().splitlines() if line.strip())
    return {entry["feed"] for entry in entries if entry["build"] == build_id}
