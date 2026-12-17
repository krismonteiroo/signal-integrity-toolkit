"""Where saved analyses and their measured data live on disk.

Outside the repository, in the place the operating system keeps application
data. Two reasons: a saved analysis should survive the checkout being moved
or re-cloned, and the cache holds copies of whatever Touchstone files were
open - which may be measurements that are nobody's to redistribute and must
never find their way into a commit.

Two things are stored:

``files/``
    The bytes of every file that has been open, named by a digest of the
    contents. The browser never tells the server where an uploaded file came
    from, so a path is not something a session *can* write down; the digest
    is. Re-opening the same file twice costs one copy, and a file that is
    renamed on disk is still the same entry here.

``saved/``
    One small JSON per named analysis, plus ``autosave.json`` and
    ``previous.json`` for the session that was never named.

The rotation at startup is the part that makes recovery work at all: the
autosave of the session that just ended becomes ``previous.json`` *before*
the new session starts writing, so opening the toolkit cannot destroy the
thing you opened it to recover.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from si_toolkit.errors import SIToolkitError

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Iterator

__all__ = [
    "CACHE_LIMIT_BYTES",
    "SavedAnalysis",
    "autosave",
    "cache_bytes",
    "delete",
    "forget_cache",
    "home",
    "open_saved",
    "previous",
    "read_file",
    "remember_file",
    "saved_list",
    "start_session",
    "write",
]

#: How much measured data the cache may hold before the least recently used
#: entries are dropped. Generous on purpose: a whole working set of measured
#: two-ports is a few megabytes and a forty-port is three, so this is room
#: for many sessions and still small enough to never be a surprise.
CACHE_LIMIT_BYTES = 512 * 1024 * 1024

_ENV_HOME = "SI_TOOLKIT_HOME"


class SavedAnalysis(NamedTuple):
    """One entry in the list of saved analyses."""

    slug: str
    name: str
    saved_at: str
    summary: str


def home() -> Path:
    """Return the directory holding saved analyses and the file cache.

    ``SI_TOOLKIT_HOME`` overrides it, which is how the tests get a directory
    of their own rather than writing into the real one.
    """
    override = os.environ.get(_ENV_HOME)
    if override:
        return Path(override)

    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "si-toolkit"
    return Path.home() / ".local" / "share" / "si-toolkit"


def _files_dir() -> Path:
    """Return the content cache directory, creating it if needed."""
    path = home() / "files"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _saved_dir() -> Path:
    """Return the saved-analyses directory, creating it if needed."""
    path = home() / "saved"
    path.mkdir(parents=True, exist_ok=True)
    return path


# --------------------------------------------------------------- the cache


def remember_file(digest: str, name: str, data: bytes) -> str:
    """Keep one file's bytes under its digest and return the digest.

    The extension is kept so a cached file is still recognisable by eye, and
    so the loader sees the port count it expects in the suffix.
    """
    suffix = Path(name).suffix or ".s2p"
    target = _files_dir() / f"{digest}{suffix}"
    if not target.exists():
        target.write_bytes(data)
    _trim_cache()
    return digest


def read_file(digest: str) -> bytes | None:
    """Return the cached bytes for a digest, or ``None`` if they are gone."""
    for path in _files_dir().glob(f"{digest}.*"):
        try:
            return path.read_bytes()
        except OSError:  # pragma: no cover - unreadable file is a miss
            return None
    return None


def cache_bytes() -> int:
    """Return how much disk the cached measured data is using."""
    return sum(path.stat().st_size for path in _cached_files())


def forget_cache() -> int:
    """Delete every cached file and return how many bytes were freed."""
    freed = cache_bytes()
    shutil.rmtree(_files_dir(), ignore_errors=True)
    return freed


def _cached_files() -> Iterator[Path]:
    """Yield every file in the content cache."""
    for path in _files_dir().iterdir():
        if path.is_file():
            yield path


def _trim_cache(limit: int = CACHE_LIMIT_BYTES) -> None:
    """Drop the least recently used entries until the cache fits.

    A dropped entry is not a lost analysis: the saved JSON still names the
    file, and restoring says which ones it could not find rather than
    pretending the session was never there.
    """
    files = sorted(_cached_files(), key=lambda path: path.stat().st_mtime)
    total = sum(path.stat().st_size for path in files)
    while total > limit and files:
        oldest = files.pop(0)
        total -= oldest.stat().st_size
        oldest.unlink(missing_ok=True)


# ------------------------------------------------------- saved analyses


def _slug(name: str) -> str:
    """Return a filename-safe slug for an analysis name."""
    cleaned = re.sub(r"[^\w\- ]+", "", str(name), flags=re.UNICODE).strip()
    cleaned = re.sub(r"\s+", "-", cleaned).lower()
    return cleaned[:60] or "analysis"


def write(name: str, payload: dict[str, Any]) -> str:
    """Save one analysis under a name and return its slug.

    Saving twice under the same name replaces it, which is what a person
    means by saving again.
    """
    slug = _slug(name)
    body = dict(payload)
    body["name"] = str(name)
    (_saved_dir() / f"{slug}.json").write_text(
        json.dumps(body, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return slug


def _read_json(path: Path) -> dict[str, Any] | None:
    """Return the object in one JSON file, or ``None`` if it is unusable."""
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return loaded if isinstance(loaded, dict) else None


def open_saved(slug: str) -> dict[str, Any]:
    """Return one saved analysis by slug, or raise if it is not there."""
    payload = _read_json(_saved_dir() / f"{_slug(slug)}.json")
    if payload is None:
        raise SIToolkitError(f"Saved analysis {slug!r} could not be read.")
    return payload


def delete(slug: str) -> None:
    """Remove one saved analysis. Its cached files are left alone."""
    (_saved_dir() / f"{_slug(slug)}.json").unlink(missing_ok=True)


def saved_list() -> list[SavedAnalysis]:
    """Return every saved analysis, most recently saved first.

    Unreadable files are skipped rather than raised: one corrupt entry must
    not take the whole list with it.
    """
    from si_toolkit.gui import session

    found: list[SavedAnalysis] = []
    for path in _saved_dir().glob("*.json"):
        if path.name in {"autosave.json", "previous.json"}:
            continue
        payload = _read_json(path)
        if payload is None:
            continue
        found.append(
            SavedAnalysis(
                slug=path.stem,
                name=str(payload.get("name") or path.stem),
                saved_at=str(payload.get("saved_at") or ""),
                summary=session.describe(payload),
            )
        )
    return sorted(found, key=lambda item: item.saved_at, reverse=True)


# ------------------------------------------------- the unnamed session


def start_session() -> None:
    """Rotate the last autosave out of the way of the new one.

    Called once as the server starts. Without it the first autosave of a new
    session overwrites the session a person opened the toolkit to recover,
    which turns the recovery offer into a trap.
    """
    folder = _saved_dir()
    last = folder / "autosave.json"
    if last.exists():
        last.replace(folder / "previous.json")


def autosave(payload: dict[str, Any]) -> None:
    """Record the current session, replacing the previous autosave."""
    (_saved_dir() / "autosave.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def previous() -> dict[str, Any] | None:
    """Return the session that was open when the toolkit last closed."""
    return _read_json(_saved_dir() / "previous.json")
