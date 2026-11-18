"""Restore lock. Godot writes `.restore.lock` into a state directory while a checkpoint restore
rewrites it. Python writers check for the lock and refuse, so a write cannot be lost to the restore.
A lock older than tuning.current("world.lock_stale_seconds") is ignored, so a crash cannot block writes forever.
"""
from __future__ import annotations

import time
from pathlib import Path
import tuning

LOCK_NAME = ".restore.lock"
EPOCH_NAME = ".restore.epoch"
_seen: dict[str, str] = {}


class RestoreInProgress(RuntimeError):
    pass


class StaleState(RuntimeError):
    """A restore completed after this process read the state. Read again, then retry the write."""


def _epoch(path: Path, levels: int = 4) -> str:
    for parent in list(Path(path).parents)[:levels]:
        try:
            return (parent / EPOCH_NAME).read_text().strip()
        except OSError:
            continue
    return ""


def note_read(path: Path) -> None:
    """Record the restore epoch seen when state at `path` was read."""
    _seen[str(path)] = _epoch(path)


def check_path(path: Path, levels: int = 4) -> None:
    """Raise RestoreInProgress while a fresh lock exists. Raise StaleState if a restore finished
    after this process read `path`. The next read refreshes the epoch, so a retry succeeds."""
    for parent in list(Path(path).parents)[:levels]:
        lock = parent / LOCK_NAME
        try:
            age = time.time() - lock.stat().st_mtime
        except OSError:
            continue
        if age < tuning.current("world.lock_stale_seconds"):
            raise RestoreInProgress(f"A checkpoint restore is rewriting {parent}. Retry in a moment.")
    current = _epoch(path)
    key = str(path)
    seen = _seen.get(key)
    _seen[key] = current
    if seen is not None and seen != current:
        raise StaleState(f"A checkpoint restore finished after {Path(path).name} was read. Read it again and retry.")
