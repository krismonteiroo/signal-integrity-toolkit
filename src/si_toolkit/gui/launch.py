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

__all__ = ["app_path", "credentials_path", "ensure_no_first_run_prompt", "main"]

_MISSING_STREAMLIT = (
    "si-tool-gui needs the optional browser interface, which is not installed.\n"
    "Install it with:\n\n"
    '    pip install "signal-integrity-toolkit[gui]"\n\n'
    "The library and the si-tool command line work without it."
)

_EMPTY_CREDENTIALS = '[general]\nemail = ""\n'


def app_path() -> Path:
    """Return the path to the Streamlit application module."""
    return Path(__file__).with_name("app.py")


def credentials_path() -> Path:
    """Return where Streamlit keeps the file that governs its first-run prompt."""
    return Path.home() / ".streamlit" / "credentials.toml"


def ensure_no_first_run_prompt(path: Path | None = None) -> bool:
    """Make sure Streamlit will not stop and ask for an e-mail address.

    On a machine that has never run Streamlit, it prints a welcome banner and
    waits on an ``Email:`` prompt before serving anything. From the outside
    that is indistinguishable from a hang: no browser opens, no port listens,
    and the command appears stuck. The behaviour is governed by
    ``~/.streamlit/credentials.toml``, not by anything in this project's
    config, so the only way to avoid it is to put the file there.

    Writing an empty address is exactly what Streamlit itself stores when the
    prompt is answered with a blank line, so this skips a question rather than
    deciding anything on the user's behalf.

    Parameters
    ----------
    path
        Where to write. Defaults to the real location; overridden in tests.

    Returns
    -------
    bool
        ``True`` if a file was created, ``False`` if one already existed or
        could not be written. A failure here is not fatal: the worst case is
        the prompt the user would have seen anyway.
    """
    target = credentials_path() if path is None else path
    if target.exists():
        return False
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_EMPTY_CREDENTIALS, encoding="utf-8")
    except OSError:
        return False
    return True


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

    if ensure_no_first_run_prompt():
        print(f"Created {credentials_path()} to skip Streamlit's first-run prompt.")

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
