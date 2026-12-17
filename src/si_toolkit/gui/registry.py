"""The networks a browser session has open, held on the server.

Dash keeps a page's state in the browser, as JSON. A
:class:`~si_toolkit.core.models.NetworkFile` is a parsed scikit-rf network of
several hundred complex points and is not JSON, so what travels to the
browser is a list of short keys and the networks themselves stay here.

This is a module-level dictionary on purpose. The toolkit runs as a local
application - one person, one machine, ``si-tool-gui`` on localhost - so a
process-wide registry is exactly the right lifetime and nothing is gained by
making it more elaborate. It is not safe to serve to several users at once,
and the launcher does not offer to.

Loading is memoised on the key, so moving a slider does not re-parse a file
that is already open.
"""

from __future__ import annotations

import hashlib
import threading
from typing import TYPE_CHECKING, NamedTuple

from si_toolkit.gui import saved, state

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from pathlib import Path

    from si_toolkit.core.models import NetworkFile

__all__ = [
    "Source",
    "clear",
    "forget",
    "networks",
    "open_sample",
    "open_upload",
    "outcome",
    "reload",
    "reopen",
    "source",
]


class Source(NamedTuple):
    """Where one open file came from, and how to find it again.

    A saved analysis has to be able to re-open what was on screen, and the
    two origins need different answers for that. A shipped dataset has a
    path that will still be there. An upload does not have a path at all -
    the browser hands over bytes and never says where they live - so the
    only durable name it has is a digest of its contents, which is what the
    cache files it under.
    """

    origin: str
    name: str
    digest: str


_LOCK = threading.Lock()
_OPEN: dict[str, state.LoadOutcome] = {}
_SOURCE: dict[str, Source] = {}


def _store(key: str, loaded: state.LoadOutcome) -> str:
    """Record one outcome under a key and return the key."""
    with _LOCK:
        _OPEN[key] = loaded
    return key


def open_sample(path: Path) -> str:
    """Open one of the shipped datasets and return its key."""
    key = path.stem
    with _LOCK:
        _SOURCE[key] = Source(origin="sample", name=path.name, digest="")
        if key in _OPEN:
            return key
    return _store(key, state.load_path(path))


def open_upload(name: str, data: bytes) -> str:
    """Open an uploaded file and return its key.

    The key carries a digest of the contents, so re-uploading a changed file
    of the same name opens the new one rather than silently showing the old.
    """
    full = hashlib.sha256(data).hexdigest()
    digest = full[:8]
    stem = name.rsplit(".", 1)[0]
    key = f"{stem}#{digest}"

    # Kept whether or not this session is ever saved: recovering a session
    # that was *not* saved is the case that needs the bytes most, and by
    # then the browser is long past being able to hand them over again.
    saved.remember_file(full, name, data)

    with _LOCK:
        _SOURCE[key] = Source(origin="upload", name=name, digest=full)
        if key in _OPEN:
            return key
    return _store(key, state.load_bytes(name, data, label=stem))


def source(key: str) -> Source | None:
    """Return where one open file came from, or ``None`` if unknown."""
    with _LOCK:
        return _SOURCE.get(key)


def reopen(entry: dict[str, str]) -> str | None:
    """Re-open one file a saved analysis named, or return ``None``.

    ``None`` is a real answer, not a failure: a shipped dataset can be
    missing from an installation without the repository, and a cached
    upload can have been trimmed. The caller says which files did not come
    back rather than refusing to restore the rest.
    """
    if str(entry.get("origin")) == "sample":
        stem = str(entry.get("label") or entry.get("key") or "")
        for path in state.sample_datasets():
            if path.stem == stem:
                return open_sample(path)
        return None

    digest = str(entry.get("digest") or "")
    data = saved.read_file(digest) if digest else None
    if data is None:
        return None
    return open_upload(str(entry.get("name") or "upload.s2p"), data)


def outcome(key: str) -> state.LoadOutcome | None:
    """Return what happened when a key was opened, or ``None`` if unknown."""
    with _LOCK:
        return _OPEN.get(key)


def networks(keys: list[str]) -> list[NetworkFile]:
    """Return the networks behind these keys, skipping any that failed."""
    found = []
    for key in keys:
        loaded = outcome(key)
        if loaded is not None and loaded.network is not None:
            found.append(loaded.network)
    return found


def forget(key: str) -> None:
    """Drop one network, so closing a file actually frees it."""
    with _LOCK:
        _OPEN.pop(key, None)


def reload(keys: list[str]) -> list[str]:
    """Re-read what is open from disk, keeping it open.

    This is what Refresh does. It used to call :func:`clear`, which emptied
    the session - so pressing a button labelled "Refresh" threw away the
    files being analysed, which is the opposite of refreshing them.

    A file still on disk is parsed again, so an edited Touchstone shows its
    new contents. An upload whose staged copy has gone is kept as it is
    rather than being dropped: the browser cannot hand the bytes over twice,
    and losing the file would again be worse than showing the old one.
    """
    kept: list[str] = []
    for key in keys:
        loaded = outcome(key)
        if loaded is None:
            continue

        network = loaded.network
        if network is not None and network.path.is_file():
            forget(key)
            _store(key, state.load_path(network.path, label=network.label))
        kept.append(key)
    return kept


def clear() -> None:
    """Drop everything. Used by the tests between cases; Refresh reloads."""
    with _LOCK:
        _OPEN.clear()
        _SOURCE.clear()
