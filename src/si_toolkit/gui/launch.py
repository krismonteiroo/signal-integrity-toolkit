"""Starting the browser interface.

Dash serves an ordinary WSGI application, so there is no first-run prompt to
suppress, no telemetry handshake and no health check to answer: the server is
listening as soon as it binds. The Streamlit launcher had to deal with all
three.
"""

from __future__ import annotations

import argparse
import os
import webbrowser

__all__ = ["main"]

DEFAULT_PORT = 8501

#: Set once by the process that starts the server, and inherited by every
#: process the reloader spawns after it. The session rotation must happen on
#: a real start and not on every code reload, or editing a file twice throws
#: away the session somebody was about to recover.
_STARTED = "SI_TOOLKIT_SESSION_STARTED"


def main(argv: list[str] | None = None) -> int:
    """Run the browser interface.

    Bound to localhost by default. The networks a session opens are held in a
    process-wide registry, which is right for one person on one machine and
    wrong for anything else, so serving this to a network is not offered.
    """
    parser = argparse.ArgumentParser(description="Open the Signal Integrity Toolkit interface.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="run Dash's checks (duplicate callbacks, missing components)",
    )
    parser.add_argument(
        "--devtools",
        action="store_true",
        help="also show Dash's debug menu (error count, callback graph)",
    )
    args = parser.parse_args(argv)

    from si_toolkit.gui.app import build_app

    app = build_app()
    os.environ[_STARTED] = "1"
    url = f"http://localhost:{args.port}"
    if not args.no_browser and not args.debug:
        webbrowser.open(url)

    print(f"Signal Integrity Toolkit: {url}")
    app.run(
        host="127.0.0.1",
        port=args.port,
        debug=args.debug or args.devtools,
        # Dash's own hot reload refreshes the browser and re-serves assets;
        # it does not re-import Python, so a changed callback stays the old
        # callback. Restarting the process is what actually picks an edit
        # up, and it is what --debug is for.
        # Measured, not assumed: neither Dash's hot reload nor Flask's
        # reloader picks up a changed callback here. Dash's replaces the
        # Flask one and only refreshes the browser and re-serves assets; it
        # never re-imports Python. So an edit needs the server started
        # again, and this flag does not pretend otherwise.
        use_reloader=False,
        dev_tools_hot_reload=False,
        # What --debug is actually for: the checks. Dash validates duplicate
        # callback outputs only in debug mode, and a page that fails that
        # check renders nothing at all. The floating debug menu is a
        # separate wish - its first panel advertises a Plotly subscription -
        # so --devtools is what brings that.
        dev_tools_ui=args.devtools,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
