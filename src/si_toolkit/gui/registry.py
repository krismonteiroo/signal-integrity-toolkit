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
from typing import TYPE_CHECKING

from si_toolkit.gui import state

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from pathlib import Path

    from si_toolkit.core.models import NetworkFile

__all__ = [
    "clear",
    "forget",
    "networks",
    "open_sample",
    "open_upload",
    "outcome",
]

_LOCK = threading.Lock()
_OPEN: dict[str, state.LoadOutcome] = {}


def _store(key: str, loaded: state.LoadOutcome) -> str:
    """Record one outcome under a key and return the key."""
    with _LOCK:
        _OPEN[key] = loaded
    return key


def open_sample(path: Path) -> str:
    """Open one of the shipped datasets and return its key."""
    key = path.stem
    with _LOCK:
        if key in _OPEN:
            return key
    return _store(key, state.load_path(path))


def open_upload(name: str, data: bytes) -> str:
    """Open an uploaded file and return its key.

    The key carries a digest of the contents, so re-uploading a changed file
    of the same name opens the new one rather than silently showing the old.
    """
    digest = hashlib.sha256(data).hexdigest()[:8]
    stem = name.rsplit(".", 1)[0]
    key = f"{stem}#{digest}"

    with _LOCK:
        if key in _OPEN:
            return key
    return _store(key, state.load_bytes(name, data, label=stem))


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


def clear() -> None:
    """Drop everything. Used by Refresh, and by the tests between cases."""
    with _LOCK:
        _OPEN.clear()
