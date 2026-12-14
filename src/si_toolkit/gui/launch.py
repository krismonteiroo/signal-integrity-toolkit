"""The ``si-tool-gui`` entry point.

Streamlit is designed to be started by its own command line rather than
imported and called, so this launches it as a subprocess against the app
module. That is more robust across Streamlit versions than reaching into its
internals, which are private and have moved more than once.

The point of the entry point is that a user never has to know where the app
file lives, or that Streamlit is involved at all: ``si-tool-gui`` opens the
browser and that is the whole interface.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

__all__ = ["app_path", "main"]

_MISSING_STREAMLIT = (
    "si-tool-gui needs the optional browser interface, which is not installed.\n"
    "Install it with:\n\n"
    '    pip install "signal-integrity-toolkit[gui]"\n\n'
    "The library and the si-tool command line work without it."
)


def app_path() -> Path:
    """Return the path to the Streamlit application module."""
    return Path(__file__).with_name("app.py")


def main(argv: list[str] | None = None) -> int:
    """Launch the browser interface.

    Parameters
    ----------
    argv
        Extra arguments passed through to ``streamlit run``, for example
        ``["--server.port", "8502"]``. Defaults to ``sys.argv[1:]``.

    Returns
    -------
    int
        The exit code Streamlit returned, or 1 if it is not installed.
    """
    extra = sys.argv[1:] if argv is None else argv

    if not _streamlit_available():
        print(_MISSING_STREAMLIT, file=sys.stderr)
        return 1

    command = [sys.executable, "-m", "streamlit", "run", str(app_path()), *extra]
    try:
        return subprocess.call(command)
    except KeyboardInterrupt:  # pragma: no cover - interactive only
        return 0


def _streamlit_available() -> bool:
    """Return whether Streamlit can be launched from this interpreter."""
    if shutil.which("streamlit") is not None:
        return True
    try:
        import streamlit  # noqa: F401 - probing availability on purpose
    except ImportError:
        return False
    return True


if __name__ == "__main__":  # pragma: no cover - exercised through the console script
    raise SystemExit(main())
