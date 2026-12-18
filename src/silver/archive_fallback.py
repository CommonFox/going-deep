"""Reuse a preseason-only source's archived raw file when its fetch fails.

Only for sources that publish before the season and have nothing new in it (FFToday, CBS, FFC's
past-season ADP, FantasyPros draft rankings). Weekly decision feeds must never use this: the export
stamps `built_at` on every run, so an archived weekly feed loaded after a failed fetch would be
published under a fresh date.
"""

from pathlib import Path

from src import console

# A source fetches dozens of files (FFC: 72), and an outage fails all of them the same way, so only
# the first failure per source is printed in full.
_noted: set[str] = set()


def archived_or_raise(archived: Path, label: str, error: Exception) -> Path:
    """The archived raw file when it exists, with a note naming the source and the failure;
    otherwise `error`, since a source with no archive has nothing to fall back to."""
    if not archived.exists():
        raise error
    if label not in _noted:
        _noted.add(label)
        console.note(
            f"{label}: fetch failed ({error}); using archived raw files, starting with {archived}"
            " (later failures for this source are not repeated)"
        )
    return archived
