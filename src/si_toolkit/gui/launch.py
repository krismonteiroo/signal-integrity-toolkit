"""Starting the browser interface.

Dash serves an ordinary WSGI application, so there is no first-run prompt to
suppress, no telemetry handshake and no health check to answer: the server is
listening as soon as it binds. The Streamlit launcher had to deal with all
three.
"""

from __future__ import annotations

import argparse
import webbrowser

__all__ = ["main"]

DEFAULT_PORT = 8501


def main(argv: list[str] | None = None) -> int:
    """Run the browser interface.

    Bound to localhost by default. The networks a session opens are held in a
    process-wide registry, which is right for one person on one machine and
    wrong for anything else, so serving this to a network is not offered.
    """
    parser = argparse.ArgumentParser(description="Open the Signal Integrity Toolkit interface.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    parser.add_argument("--debug", action="store_true", help="reload the page when a file is saved")
    parser.add_argument(
        "--devtools",
        action="store_true",
        help="also show Dash's debug menu (error count, callback graph)",
    )
    args = parser.parse_args(argv)

    from si_toolkit.gui.app import build_app

    app = build_app()
    url = f"http://localhost:{args.port}"
    if not args.no_browser and not args.debug:
        webbrowser.open(url)

    print(f"Signal Integrity Toolkit: {url}")
    app.run(
        host="127.0.0.1",
        port=args.port,
        debug=args.debug or args.devtools,
        # Reloading on save and wearing Dash's debug menu are two different
        # wishes, and only the first is one you want while using the tool:
        # the menu floats over the bottom-right corner of the page and its
        # first panel advertises a Plotly subscription. --debug reloads
        # quietly; --devtools brings the menu back when a callback needs it.
        dev_tools_ui=args.devtools,
        dev_tools_hot_reload=args.debug or args.devtools,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
