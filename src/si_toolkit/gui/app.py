"""The browser interface, built with Dash.

Why Dash and not Streamlit
--------------------------
This page was Streamlit first. Everything asked of the layout - a tab strip
with a close control on each tab, flags on the language buttons, the controls
in the top corner, the parameters on one line, one list of open files - had to
be done by writing CSS against undocumented class names, and two of those
selectors turned out to match nothing at all without anything failing. That is
the wrong tool for an interface somebody has opinions about.

Under Dash the page is laid out explicitly and styled by
``assets/style.css``, which the toolkit owns outright. Nothing here is a
workaround for a framework's defaults.

How state is held
-----------------
Dash keeps page state in the browser as JSON, and a parsed network is not
JSON. So the browser holds short keys and the networks themselves live in
:mod:`si_toolkit.gui.registry`, on the server, for the life of the process.

Everything shown still comes from :mod:`si_toolkit.gui.state`, which calls the
tested core. There is no arithmetic in this file.
"""

from __future__ import annotations

import base64
import contextlib
import os
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import dash
import numpy as np
from dash import ALL, Input, Output, State, callback_context, dcc, html

from si_toolkit.errors import SIToolkitError
from si_toolkit.gui import exports, registry, saved, session, state, views
from si_toolkit.gui.views import CLOSE_GLYPH
from si_toolkit.i18n import DEFAULT_LANGUAGE, LANGUAGES, Language, translate
from si_toolkit.report.summary import worst_case_table
from si_toolkit.viz import interactive

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from si_toolkit.core.models import NetworkFile

__all__ = [
    "build_app",
    "layout",
    "matrix_selection",
    "next_comparisons",
    "next_open_files",
    "tdr_parameters",
]

_MIN_FILES_TO_COMPARE = 2

#: The style that takes a block off the screen without taking it out of the
#: document. Controls a callback reads as an Input have to keep existing even
#: when they are not on show, or Dash reports the callback against a
#: nonexistent object and skips it.
HIDDEN: dict[str, str] = {"display": "none"}

#: Chart kinds, keyed by a stable token so a change of language cannot change
#: which one is selected.
CHART_KINDS: tuple[str, ...] = ("magnitude", "phase", "groupdelay", "tdr")

_CHART_KEYS = {
    "magnitude": "control.magnitude",
    "phase": "control.phase",
    "groupdelay": "control.group_delay",
    "tdr": "control.tdr",
}


def _clicks_behind() -> Any:
    """Return the ``n_clicks`` of whatever fired the running callback.

    Dash fires a callback when one of its inputs is newly created as well as
    when it changes, and a button arrives with ``n_clicks`` of 0 or ``None``.
    Without this every redraw of the file list or the tab strip would read as
    somebody pressing every button in it.
    """
    triggered = callback_context.triggered
    return triggered[0].get("value") if triggered else None


def _language(value: Any) -> Language:
    """Return a language token, defaulting rather than failing on anything odd."""
    return value if value in LANGUAGES else DEFAULT_LANGUAGE


# ---------------------------------------------- what a click actually means
#
# These two hold every decision the page makes about which files are open and
# which comparisons exist. They are module-level and pure - a trigger and the
# current state in, the new state out - so each can be called from a test
# without a browser, a server or a callback context. The bugs this interface
# has actually had were all in logic of exactly this shape.


def next_open_files(
    trigger: Any,
    *,
    chosen: Any,
    contents: Any,
    names: Any,
    current: Any,
    clicks: Any = None,
) -> list[str]:
    """Return the keys that should be open after one interaction.

    Parameters
    ----------
    trigger
        What the user touched: an id string, or the dictionary id of one of
        the per-file close buttons.
    chosen
        The sample picker's current selection, as paths.
    contents, names
        An upload's base64 payloads and their file names.
    current
        The keys open before this interaction.
    clicks
        How many times the button that fired this has been pressed. Dash
        reports a *newly created* button as firing with ``n_clicks`` of 0 or
        ``None``, so a button that has merely appeared is indistinguishable
        from one that was pressed unless this is checked - and the file list
        re-creates its close buttons whenever it is redrawn, which happens on
        every change of language. The page was closing files by itself.
    """
    keys = list(current or [])
    pressed = bool(clicks)

    if trigger == "refresh":
        if not pressed:
            return keys
        # Re-read, do not discard. A button called Refresh that empties the
        # session is a button that does the opposite of what it says.
        return registry.reload(keys)

    if isinstance(trigger, dict) and trigger.get("kind") == "close-file":
        if not pressed:
            return keys
        gone = str(trigger["key"])
        registry.forget(gone)
        return [key for key in keys if key != gone]

    if trigger == "upload" and contents:
        for name, blob in zip(names or [], contents, strict=False):
            _, _, payload = str(blob).partition(",")
            key = registry.open_upload(str(name), base64.b64decode(payload))
            if key not in keys:
                keys.append(key)
        return keys

    # The sample picker owns the samples: anything it no longer lists has been
    # deselected and should close. Uploads are not its business and stay.
    picked = [Path(item) for item in (chosen or [])]
    wanted = {path.stem for path in picked}
    sample_keys = {path.stem for path in state.sample_datasets()}

    keys = [key for key in keys if key not in sample_keys or key in wanted]
    for path in picked:
        key = registry.open_sample(path)
        if key not in keys:
            keys.append(key)
    return keys


def next_comparisons(
    trigger: Any, data: Any, config: Any = None, clicks: Any = None
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Return the tab list and the surviving configuration, or ``None``.

    Adding a comparison makes it the open one. Dash lets the page say which
    tab is open, which ``st.tabs`` could not: there, a rebuilt strip always
    reopened on its first tab, so adding one took you back to the beginning.

    ``clicks`` guards the same trap as :func:`next_open_files`: the tab strip
    re-creates its controls whenever it is redrawn, and a button that has just
    appeared fires with ``n_clicks`` of 0.
    """
    if not clicks:
        return None

    held = dict(data or {"ids": ["1"], "active": "1"})
    ids = list(held.get("ids") or ["1"])
    settings = dict(config or {})

    if trigger == "cmp-add":
        fresh = str(max((int(item) for item in ids), default=0) + 1)
        # Deliberately no entry for the new one: an unconfigured comparison
        # opens on the defaults rather than inheriting whatever the previous
        # tab happened to be showing.
        return {"ids": [*ids, fresh], "active": fresh}, settings

    if isinstance(trigger, dict):
        set_id = str(trigger.get("id"))
        if trigger.get("kind") == "cmp-open" and set_id in ids:
            return {"ids": ids, "active": set_id}, settings
        if trigger.get("kind") == "cmp-close" and len(ids) > 1 and set_id in ids:
            remaining = [item for item in ids if item != set_id]
            settings.pop(set_id, None)
            active = str(held.get("active"))
            return (
                {"ids": remaining, "active": remaining[0] if active == set_id else active},
                settings,
            )
    return None


def saved_comparison(
    config: Any,
    set_id: str,
    *,
    files: Any,
    params: Any,
    interpolate: Any,
    mode: Any = "frequency",
    tdr_window: Any = "kaiser",
    tdr_resample: Any = None,
) -> dict[str, Any]:
    """Return the configuration with one comparison's settings recorded.

    Nothing wrote this before, which is why every tab opened on the defaults
    and why a tab forgot what it was showing the moment another was opened.
    """
    settings = dict(config or {})
    settings[set_id] = {
        "files": list(files or []),
        "params": [name for group in (params or []) for name in (group or [])],
        "interpolate": bool(interpolate),
        "mode": str(mode or "frequency"),
        "tdr_window": str(tdr_window or "kaiser"),
        "tdr_resample": bool(tdr_resample),
    }
    return settings


def matrix_selection(trigger: Any, names: list[str], current: list[Any]) -> list[list[str]]:
    """Return every cell's value after one row, column or clear press.

    Pure: the button that fired, the parameter each output stands for, and
    what is currently ticked in - the new values out, positional in the
    order Dash will write them back.

    An All button *toggles* its line: a line that is entirely off turns on, a
    line that is entirely on turns off, and a partly-filled line fills up
    first. One button therefore both selects and deselects, which is what a
    control called All should do.
    """
    chosen = {name for name, value in zip(names, current, strict=False) if (value or [])}

    kind = str(trigger.get("kind", "")) if isinstance(trigger, dict) else str(trigger)
    port = int(trigger.get("port", 0) or 0) if isinstance(trigger, dict) else 0

    if kind.endswith("-clear"):
        return [[] for _ in names]

    if kind.endswith("-row"):
        line = {name for name in names if _row_of(name) == port}
    elif kind.endswith("-col"):
        line = {name for name in names if _column_of(name) == port}
    elif kind.endswith("-diag"):
        line = {name for name in names if _row_of(name) and _row_of(name) == _column_of(name)}
    elif kind.endswith("-mixed"):
        line = {name for name in names if _row_of(name) == 0}
    else:
        line = set()

    if line and line <= chosen:
        chosen -= line
    else:
        chosen |= line

    return [[name] if name in chosen else [] for name in names]


def _sort_key(name: str) -> tuple[int, int, int, str]:
    """Order names the way an engineer reads them: reflections, then paths.

    S11, S22 ... then S21, S12 ... then the mixed-mode labels. Without this
    the line follows the order the cells happen to sit in, which is the
    matrix order - the thing the line exists to avoid having to read.
    """
    m, n = _indices(name)
    if m == 0:
        return (2, 0, 0, name)
    return (0 if m == n else 1, m, n, name)


def _indices(name: str) -> tuple[int, int]:
    """Return the (m, n) a single-ended parameter name carries, or (0, 0).

    ``S21`` is unambiguous; ``S1012`` would not be, which is why
    :class:`~si_toolkit.parsing.ParameterSpec` spells it ``S(10,12)`` above
    nine ports. Both forms are read here, and a mixed-mode name returns
    zeros so callers can tell it apart without a second test.
    """
    body = name[1:]
    if body.startswith("(") and body.endswith(")") and "," in body:
        left, _, right = body[1:-1].partition(",")
        if left.isdigit() and right.isdigit():
            return int(left), int(right)
        return 0, 0
    if body.isdigit() and len(body) == 2:
        return int(body[0]), int(body[1])
    return 0, 0


def _row_of(name: str) -> int:
    """Return the output port of a parameter name, or 0 for mixed-mode."""
    return _indices(name)[0]


def _column_of(name: str) -> int:
    """Return the input port of a parameter name, or 0 for mixed-mode."""
    return _indices(name)[1]


def layout(resume: dict[str, Any] | None = None) -> html.Div:
    """Return the whole page.

    Built once; everything that changes is filled in by a callback, so the
    structure here is the structure on screen.
    """
    return html.Div(
        [
            dcc.Store(id="language", data=DEFAULT_LANGUAGE),
            dcc.Store(id="open-files", data=[]),
            dcc.Store(id="comparisons", data={"ids": ["1"], "active": "1"}),
            # Each comparison's own files, parameters and interpolation
            # choice. A separate store from the tab list on purpose: saving a
            # setting must not redraw the page that is being edited, and the
            # page is rebuilt whenever the tab list changes.
            dcc.Store(id="comparison-config", data={}),
            # What Analyze is currently showing, kept where it is always
            # reachable. The download used to read the controls directly,
            # which the browser reported as an error whenever Compare was the
            # open tab and those controls did not exist.
            dcc.Store(id="analyze-selection", data={}),
            # The one effective permittivity, written by the geometry card and
            # read by the TDR distance axis: the assumption is entered once.
            dcc.Store(id="eps-share", data=4.0),
            # Which parameter a comparison CSV should carry. The dropdown
            # that sets it is rebuilt whenever the comparison is redrawn;
            # the answer it gave has to outlive that, or the download
            # callback reads a control that is briefly not there.
            dcc.Store(id="cmp-download-choice"),
            # Bumped whenever the list of saved analyses changes, so the list
            # is rebuilt by one callback rather than by each of the three
            # that can change it.
            dcc.Store(id="saved-at", data=0),
            # Where the autosave callback puts its result. Dash needs an
            # output; the disk is the real one.
            dcc.Store(id="autosaved", data=0),
            # The session recovered from last time, held until it is taken
            # up or dismissed. Read once at startup; never written to disk
            # from here.
            dcc.Store(id="resume-offer", data=resume),
            # The language, chart size and permittivity a restored analysis
            # asked for, held until the Analyze pane exists to receive them.
            # See _apply_chrome: writing them any earlier means the chart
            # callback is woken by them while the file picker it also reads
            # has not been rebuilt yet.
            dcc.Store(id="restore-chrome", data=None),
            # The help dialog. Born with the page and hidden by style, like
            # everything else a callback has to be able to reach: a control
            # that only sometimes exists is one some callback will read
            # while it is gone.
            html.Div(
                id="help-modal",
                className="modal",
                style=HIDDEN,
                children=[
                    # The backdrop is clickable, because clicking away from
                    # a dialog is how people close dialogs.
                    html.Div(id="help-backdrop", className="backdrop", n_clicks=0),
                    html.Div(
                        className="dialog",
                        children=[
                            html.Div(
                                className="dialoghead",
                                children=[
                                    html.H3(id="help-dialog-title"),
                                    html.Button(
                                        views.CLOSE_GLYPH,
                                        id="help-close",
                                        className="plain dialogclose",
                                        n_clicks=0,
                                    ),
                                ],
                            ),
                            html.Div(id="help-dialog-body", className="dialogbody"),
                        ],
                    ),
                ],
            ),
            dcc.Download(id="download"),
            views.topbar(),
            html.Div(
                className="frame",
                children=[
                    html.Div(
                        className="rail",
                        children=[
                            # These live in the layout rather than being drawn
                            # by a callback. A control that only exists once
                            # some other callback has run is a control every
                            # other callback can fire before it exists, which
                            # is where the ReferenceErrors came from.
                            html.H2(id="lbl-upload"),
                            dcc.Upload(id="upload", className="dropzone", multiple=True),
                            html.Div(
                                className="railhead",
                                children=[
                                    html.Button(
                                        "▾",
                                        id="toggle-files",
                                        className="caret",
                                        n_clicks=0,
                                    ),
                                    html.H2(id="lbl-loaded"),
                                ],
                            ),
                            dcc.Store(id="files-open", data=True),
                            # Above the list, hidden until something is
                            # actually being read. The bar is deliberately
                            # indeterminate: dcc.Upload reports nothing
                            # until it has everything, and the parse is one
                            # atomic call, so a percentage here would be an
                            # animation rather than a measurement.
                            html.Div(
                                id="loading-row",
                                className="loadingrow",
                                style=HIDDEN,
                                children=[
                                    html.Div(
                                        className="loadbar",
                                        children=html.Div(className="loadbarfill"),
                                    ),
                                    html.Div(id="loading-what", className="loadingwhat"),
                                    html.Div(id="loading-note", className="loadingnote"),
                                ],
                            ),
                            dcc.Store(id="loading-words", data={}),
                            html.Div(id="file-list"),
                            html.H2(id="lbl-saved"),
                            html.Div(
                                className="field savebox",
                                children=[
                                    dcc.Input(
                                        id="save-name",
                                        type="text",
                                        debounce=False,
                                        className="savename",
                                    ),
                                    html.Button(id="save-now", className="primary", n_clicks=0),
                                ],
                            ),
                            html.Div(id="save-said", className="savesaid"),
                            html.Div(id="saved-list"),
                            html.Div(
                                className="cacheline",
                                children=[
                                    html.Span(id="cache-line", className="meta"),
                                    html.Button(id="clear-cache", className="plain", n_clicks=0),
                                ],
                            ),
                            html.H2(id="lbl-size"),
                            html.Div(
                                className="field",
                                children=[
                                    html.Label(id="lbl-height"),
                                    dcc.Slider(
                                        id="height",
                                        min=260,
                                        max=900,
                                        step=20,
                                        value=430,
                                        marks=None,
                                        tooltip={"placement": "bottom"},
                                    ),
                                ],
                            ),
                            html.Div(
                                className="field",
                                children=[
                                    html.Label(id="lbl-width"),
                                    dcc.RadioItems(
                                        id="width",
                                        value="full",
                                        inline=True,
                                        inputStyle={
                                            "marginRight": "4px",
                                            "marginLeft": "10px",
                                        },
                                    ),
                                ],
                            ),
                            html.Details(
                                className="help",
                                # Named so the button in the top bar can open
                                # it. The panel itself stays exactly where it
                                # was: the button is a second way in, not a
                                # second copy of the text.
                                id="help-panel",
                                children=[
                                    html.Summary(id="lbl-help"),
                                    html.Div(
                                        className="inner",
                                        children=[
                                            # A checklist, not a searchable
                                            # dropdown: there are six example
                                            # files and they never change, so
                                            # a list you can read at a glance
                                            # beats a box you have to type
                                            # into.
                                            dcc.Checklist(
                                                id="samples",
                                                options=[
                                                    {
                                                        "label": f" {path.stem}",
                                                        "value": str(path),
                                                    }
                                                    for path in state.sample_datasets()
                                                ],
                                                value=[],
                                                className="samplelist",
                                            ),
                                            html.Div(id="help-body"),
                                        ],
                                    ),
                                ],
                            ),
                        ],
                    ),
                    html.Div(
                        className="main",
                        children=[
                            dcc.Tabs(
                                id="tab",
                                value="analyze",
                                className="dash-tabs",
                                children=[
                                    dcc.Tab(
                                        label="Analyze",
                                        value="analyze",
                                        className="tab",
                                        selected_className="tab--selected",
                                    ),
                                    dcc.Tab(
                                        label="Compare",
                                        value="compare",
                                        className="tab",
                                        selected_className="tab--selected",
                                    ),
                                ],
                            ),
                            # Built here, hidden by style, for the reason
                            # the whole page is: a button that only exists
                            # sometimes is a button some callback will read
                            # while it is gone.
                            html.Div(
                                id="resume-row",
                                className="resume",
                                style=HIDDEN,
                                children=[
                                    html.Span(id="resume-text"),
                                    html.Span(id="resume-what", className="savedwhat"),
                                    html.Button(id="resume-yes", className="primary", n_clicks=0),
                                    html.Button(id="resume-no", className="plain", n_clicks=0),
                                ],
                            ),
                            html.Div(
                                id="page",
                                children=[
                                    # Both panes are born with the page and
                                    # never leave it. A callback fills each
                                    # one; the tab only decides which is
                                    # shown. See _show_tab.
                                    html.Div(id="analyze-pane"),
                                    html.Div(id="compare-pane", style=HIDDEN),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
        ]
    )


# ------------------------------------------------------------------ chrome


def register(app: dash.Dash) -> None:
    """Attach every callback to an app."""

    @app.callback(
        Output("tagline", "children"),
        Output("refresh", "children"),
        Output("lang-en", "className"),
        Output("lang-pt", "className"),
        Input("language", "data"),
    )
    def _relabel_topbar(language: Any) -> Any:
        return views.topbar_labels(_language(language))

    @app.callback(
        Output("language", "data"),
        Input("lang-en", "n_clicks"),
        Input("lang-pt", "n_clicks"),
        prevent_initial_call=True,
    )
    def _switch_language(_english: int, _portuguese: int) -> str:
        triggered = callback_context.triggered_id
        return "pt" if triggered == "lang-pt" else "en"

    @app.callback(
        Output("tab", "children"),
        Input("language", "data"),
    )
    def _name_tabs(language: Any) -> Any:
        code = _language(language)
        return [
            dcc.Tab(
                label=translate("tab.analyze", code),
                value="analyze",
                className="tab",
                selected_className="tab--selected",
            ),
            dcc.Tab(
                label=translate("tab.compare", code),
                value="compare",
                className="tab",
                selected_className="tab--selected",
            ),
        ]

    # --------------------------------------------------------- the rail

    @app.callback(
        Output("lbl-upload", "children"),
        Output("lbl-loaded", "children"),
        Output("lbl-size", "children"),
        Output("lbl-height", "children"),
        Output("lbl-width", "children"),
        Output("lbl-help", "children"),
        Output("loading-words", "data"),
        Output("loading-note", "children"),
        Output("lbl-saved", "children"),
        Output("save-name", "placeholder"),
        Output("save-now", "children"),
        Output("upload", "children"),
        Output("width", "options"),
        Output("help-body", "children"),
        Output("help-dialog-body", "children"),
        Output("help-dialog-title", "children"),
        Input("language", "data"),
    )
    def _label_rail(language: Any) -> Any:
        """Put the current language's words on the controls that never move.

        The sample checklist is deliberately not among them. Its labels are
        file names, which do not translate, and rewriting a checklist's
        options clears its value - which emptied the whole session every time
        somebody clicked a flag.
        """
        code = _language(language)
        return (
            translate("sidebar.upload", code),
            translate("sidebar.loaded", code),
            translate("sidebar.chart_size", code),
            translate("sidebar.height", code),
            translate("sidebar.width", code),
            translate("sidebar.help", code),
            {
                "one": translate("sidebar.loading_one", code, name="{name}"),
                "many": translate("sidebar.loading_many", code, count="{count}", name="{name}"),
            },
            translate("sidebar.loading_note", code),
            translate("saved.heading", code),
            translate("saved.name", code),
            translate("saved.save", code),
            html.Div(translate("sidebar.upload_hint", code)),
            [
                {"label": translate(f"size.{token}", code), "value": token}
                for token in ("full", "wide", "medium")
            ],
            html.Div(help_content(code)),
            html.Div(help_content(code)),
            translate("sidebar.help", code),
        )

    @app.callback(
        Output("files-open", "data"),
        Output("toggle-files", "children"),
        Input("toggle-files", "n_clicks"),
        State("files-open", "data"),
        prevent_initial_call=True,
    )
    def _toggle_files(_clicks: Any, shown: Any) -> tuple[bool, str]:
        """Fold the file list away, for when the list is longer than the screen."""
        now = not bool(shown)
        return now, "▾" if now else "▸"

    @app.callback(
        Output("file-list", "style"),
        Input("files-open", "data"),
    )
    def _show_files(shown: Any) -> dict[str, str]:
        return {} if shown else HIDDEN

    # Runs in the browser, which is the whole point: the names are known the
    # moment the files are read (0.03 s for three and a half megabytes) while
    # getting them to the server and parsed takes nearly two seconds. A
    # server callback could not paint anything until that was over, which is
    # exactly the silence being complained about.
    app.clientside_callback(  # type: ignore[no-untyped-call]
        """
        function (names, words) {
            const hidden = {display: "none"};
            if (!names || !names.length) { return [hidden, ""]; }
            const first = names[0];
            const text = names.length === 1
                ? String((words && words.one) || "{name}").replace("{name}", first)
                : String((words && words.many) || "{count}: {name}")
                    .replace("{count}", names.length)
                    .replace("{name}", names.join(", "));
            return [{}, text];
        }
        """,
        Output("loading-row", "style"),
        Output("loading-what", "children"),
        Input("upload", "filename"),
        State("loading-words", "data"),
        prevent_initial_call=True,
    )

    @app.callback(
        Output("help-modal", "style"),
        Input("help-btn", "n_clicks"),
        Input("help-close", "n_clicks"),
        Input("help-backdrop", "n_clicks"),
        prevent_initial_call=True,
    )
    def _help_dialog(_open: Any, _close: Any, _away: Any) -> dict[str, str]:
        """Show the help dialog, or put it away.

        Three ways out on purpose - the close button, the backdrop, and
        Escape, which lives in assets/keys.js because a key press is not a
        Dash input. A dialog with one exit is one people feel trapped by.
        """
        if not _clicks_behind():
            raise dash.exceptions.PreventUpdate
        return {} if callback_context.triggered_id == "help-btn" else HIDDEN

    @app.callback(
        Output("loading-row", "style", allow_duplicate=True),
        Input("open-files", "data"),
        prevent_initial_call=True,
    )
    def _done_loading(_keys: Any) -> dict[str, str]:
        """Put the bar away once the files are open.

        Keyed on the open-file list rather than on the upload finishing,
        because that list changing is the thing the person was waiting to
        see.
        """
        return HIDDEN

    @app.callback(
        Output("file-list", "children"),
        Input("open-files", "data"),
        Input("language", "data"),
    )
    def _draw_files(keys: Any, language: Any) -> Any:
        code = _language(language)
        rows = []
        for key in list(keys or []):
            loaded = registry.outcome(key)
            if loaded is not None:
                rows.append(views.file_row(key, loaded, code))
        if not rows:
            return html.Div(translate("sidebar.loaded_empty", code), className="empty")
        return rows

    # ------------------------------------------------------ opening files

    @app.callback(
        Output("open-files", "data"),
        Input("samples", "value"),
        Input("upload", "contents"),
        Input({"kind": "close-file", "key": ALL}, "n_clicks"),
        Input("refresh", "n_clicks"),
        State("upload", "filename"),
        State("open-files", "data"),
        prevent_initial_call=True,
    )
    def _open_files(
        chosen: Any,
        contents: Any,
        _closes: Any,
        _refresh: Any,
        names: Any,
        current: Any,
    ) -> list[str]:
        return next_open_files(
            callback_context.triggered_id,
            chosen=chosen,
            contents=contents,
            names=names,
            current=current,
            clicks=_clicks_behind(),
        )

    # ------------------------------------------------------------ the page

    @app.callback(
        Output("page", "style"),
        Input("width", "value"),
    )
    def _set_width(width: Any) -> dict[str, str]:
        """Apply the chosen reading width.

        A chart spanning a very wide monitor is harder to read than a
        narrower one, which is why the choice exists; it caps the column the
        page is drawn in rather than scaling anything.
        """
        return {
            "maxWidth": {"full": "100%", "wide": "1180px", "medium": "880px"}[str(width or "full")]
        }

    @app.callback(
        Output("analyze-pane", "children"),
        Input("open-files", "data"),
        Input("language", "data"),
        # State, not Input: the pane must not rebuild itself every time the
        # chart redraws. It is read when the pane is built so a restored
        # session comes back as the analysis it was.
        State("analyze-selection", "data"),
    )
    def _draw_analyze(keys: Any, language: Any, showing: Any) -> Any:
        """Fill the Analyze pane, and only when something about it changed.

        Swapping one tab's controls out for the other's used to destroy ids
        that other callbacks read as Inputs, and Dash reports exactly that:
        "a nonexistent object was used in an Input". It then skips the
        callback, so nothing visibly breaks - but it is a real complaint
        about a real race, and in debug mode it is a red badge on the page.

        The inputs here are deliberately narrow. Adding a comparison, moving
        the chart-height slider or changing the reading width are not events
        about this pane, and rebuilding it for them would tear down controls
        that callbacks are reading - which is the same fault in a new place.
        """
        code = _language(language)
        networks = registry.networks(list(keys or []))
        if not networks:
            return views.message(translate("app.empty", code))
        return _analyze_page(networks, code, dict(showing or {}))

    @app.callback(
        Output("compare-pane", "children"),
        Input("open-files", "data"),
        Input("language", "data"),
        Input("height", "value"),
        Input("comparisons", "data"),
        # State, not Input: saving a setting must not redraw the page the
        # setting was just typed into.
        State("comparison-config", "data"),
    )
    def _draw_compare(keys: Any, language: Any, height: Any, comparisons: Any, config: Any) -> Any:
        """Fill the Compare pane. Same bargain, its own set of reasons."""
        code = _language(language)
        networks = registry.networks(list(keys or []))
        if not networks:
            return views.message(translate("app.empty", code))
        return _compare_page(networks, code, int(height or 430), comparisons, config)

    @app.callback(
        Output("analyze-pane", "style"),
        Output("compare-pane", "style"),
        Input("tab", "value"),
    )
    def _show_tab(tab: Any) -> tuple[dict[str, str], dict[str, str]]:
        """Reveal one pane and hide the other, without rebuilding either.

        This is the whole point of building both: switching tabs is now a
        style change, so no control a callback reads ever stops existing.
        """
        if tab == "compare":
            return HIDDEN, {}
        return {}, HIDDEN

    @app.callback(
        Output("download", "data"),
        Input({"kind": "dl", "what": ALL}, "n_clicks"),
        State("analyze-selection", "data"),
        State("open-files", "data"),
        prevent_initial_call=True,
    )
    def _download(_clicks: Any, selection: Any, keys: Any) -> Any:
        trigger = callback_context.triggered_id
        # A button that has merely been redrawn is not a button that was
        # pressed; without this every redraw would start four downloads.
        if not isinstance(trigger, dict) or not _clicks_behind():
            raise dash.exceptions.PreventUpdate

        showing = selection or {}
        networks = registry.networks(list(keys or []))
        chosen = next((item for item in networks if item.label == showing.get("label")), None)
        if chosen is None:
            raise dash.exceptions.PreventUpdate

        names = list(showing.get("params") or [])
        kind = showing.get("kind", "magnitude")
        specs = [spec for spec in state.available_parameters(chosen) if spec.label in names]

        if kind == "tdr":
            try:
                return _tdr_download(chosen, dict(showing.get("tdr") or {}), str(trigger["what"]))
            except SIToolkitError:
                raise dash.exceptions.PreventUpdate from None

        try:
            return _analyze_download(chosen, specs, str(kind or "magnitude"), str(trigger["what"]))
        except SIToolkitError:
            raise dash.exceptions.PreventUpdate from None

    @app.callback(
        Output("tdr-row", "style"),
        Output("analyze-params", "style"),
        Output("analyze-params-note", "style"),
        Input("analyze-kind", "value"),
    )
    def _show_tdr_row(kind: Any) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
        """Swap the matrix for the TDR settings when the TDR chart is chosen.

        A TDR reads one reflection at a time and the settings row already
        names which; leaving the matrix beside it offers a second, silently
        contradicting way to choose the same thing.
        """
        hidden = HIDDEN
        if kind == "tdr":
            return {}, hidden, hidden
        return hidden, {}, {}

    @app.callback(
        Output("geo-fixed", "data"),
        Output({"kind": "geo-pin", "var": ALL}, "value"),
        Output("geo-delay", "disabled"),
        Output("geo-eps", "disabled"),
        Output("geo-length", "disabled"),
        Input({"kind": "geo-pin", "var": ALL}, "value"),
        State("geo-fixed", "data"),
        prevent_initial_call=True,
    )
    def _pin_geometry(_values: Any, fixed: Any) -> Any:
        """Keep exactly one variable pinned.

        Checking a pin moves it there; unchecking the only pin puts it back,
        because zero pinned variables would leave the relation with two
        unknowns and nothing to solve.
        """
        held = str(fixed or "delay")
        trigger = callback_context.triggered_id
        if isinstance(trigger, dict):
            touched = str(trigger.get("var"))
            if _clicks_behind():
                held = touched
            elif touched != held:
                pass  # unchecking a non-pin is a no-op
        order = [item["id"]["var"] for item in callback_context.inputs_list[0]]
        checks = [["pin"] if name == held else [] for name in order]
        return (
            held,
            checks,
            held == "delay",
            held == "eps",
            held == "length",
        )

    @app.callback(
        Output("geo-delay", "value"),
        Output("geo-eps", "value"),
        Output("geo-length", "value"),
        Output("geo-measured", "children"),
        Output("eps-share", "data"),
        Input("geo-delay", "value"),
        Input("geo-eps", "value"),
        Input("geo-length", "value"),
        State("analyze-file", "value"),
        State("geo-fixed", "data"),
        State("language", "data"),
        State("open-files", "data"),
        prevent_initial_call=True,
    )
    def _sync_geometry(
        delay_ps: Any, eps: Any, length_mm: Any, label: Any, fixed: Any, language: Any, keys: Any
    ) -> Any:
        """Keep the three sides of the calculator agreeing.

        A circular callback on purpose, in the documented synchronized-
        components shape: the fields are inputs and outputs of this one
        callback, and the side the user edited gets ``no_update`` back so the
        loop cannot chase its own tail.
        """
        code = _language(language)
        networks = registry.networks(list(keys or []))
        chosen = next((item for item in networks if item.label == label), None)
        if chosen is None:
            raise dash.exceptions.PreventUpdate

        measured = state.path_delay_s(chosen)
        if measured is None:
            raise dash.exceptions.PreventUpdate
        shown = translate("geometry.measured", code, path="S21", delay=f"{measured * 1e12:.1f}")

        trigger = callback_context.triggered_id
        edited = {"geo-delay": "delay", "geo-eps": "eps", "geo-length": "length"}.get(str(trigger))
        if edited is None:
            raise dash.exceptions.PreventUpdate

        settled = state.solve_geometry(
            fixed=str(fixed or "delay"),
            edited=edited,
            delay_ps=float(delay_ps) if delay_ps else None,
            eps_eff=float(eps) if eps else None,
            length_mm=float(length_mm) if length_mm else None,
            fallback_delay_ps=measured * 1e12,
        )
        return (
            dash.no_update if edited == "delay" else settled.delay_ps,
            dash.no_update if edited == "eps" else settled.eps_eff,
            dash.no_update if edited == "length" else settled.length_mm,
            shown,
            settled.eps_eff,
        )

    @app.callback(
        Output({"kind": "cmpgeo-fixed", "label": dash.MATCH}, "data"),
        Output({"kind": "cmpgeo-pin", "label": dash.MATCH, "var": ALL}, "value"),
        Output({"kind": "cmpgeo", "label": dash.MATCH, "var": ALL}, "disabled"),
        Input({"kind": "cmpgeo-pin", "label": dash.MATCH, "var": ALL}, "value"),
        State({"kind": "cmpgeo-fixed", "label": dash.MATCH}, "data"),
        prevent_initial_call=True,
    )
    def _pin_comparison_geometry(_values: Any, fixed: Any) -> Any:
        """Keep exactly one variable pinned per compared file."""
        held = str(fixed or "delay")
        trigger = callback_context.triggered_id
        if isinstance(trigger, dict) and _clicks_behind():
            held = str(trigger.get("var"))
        order = [item["id"]["var"] for item in callback_context.inputs_list[0]]
        return (
            held,
            [["pin"] if name == held else [] for name in order],
            [name == held for name in order],
        )

    @app.callback(
        Output({"kind": "cmpgeo", "label": dash.MATCH, "var": ALL}, "value"),
        Input({"kind": "cmpgeo", "label": dash.MATCH, "var": ALL}, "value"),
        State({"kind": "cmpgeo-fixed", "label": dash.MATCH}, "data"),
        State("open-files", "data"),
        prevent_initial_call=True,
    )
    def _sync_comparison_geometry(values: Any, fixed: Any, keys: Any) -> Any:
        """One full calculator per compared file, same rules as Analyze's."""
        trigger = callback_context.triggered_id
        if not isinstance(trigger, dict):
            raise dash.exceptions.PreventUpdate

        label = str(trigger.get("label"))
        edited = str(trigger.get("var"))
        networks = registry.networks(list(keys or []))
        chosen = next((item for item in networks if item.label == label), None)
        measured = state.path_delay_s(chosen) if chosen is not None else None
        if measured is None:
            raise dash.exceptions.PreventUpdate

        order = [item["id"]["var"] for item in callback_context.inputs_list[0]]
        current = dict(zip(order, list(values or []), strict=False))
        settled = state.solve_geometry(
            fixed=str(fixed or "delay"),
            edited=edited,
            delay_ps=float(current["delay"]) if current.get("delay") else None,
            eps_eff=float(current["eps"]) if current.get("eps") else None,
            length_mm=float(current["length"]) if current.get("length") else None,
            fallback_delay_ps=measured * 1e12,
        )
        by_name = {
            "delay": settled.delay_ps,
            "eps": settled.eps_eff,
            "length": settled.length_mm,
        }
        return [dash.no_update if name == edited else by_name[name] for name in order]

    for group in ("analyze", "cmp"):

        @app.callback(
            Output({"kind": f"{group}-param", "name": ALL}, "value"),
            Input({"kind": f"{group}-row", "port": ALL}, "n_clicks"),
            Input({"kind": f"{group}-col", "port": ALL}, "n_clicks"),
            Input({"kind": f"{group}-diag", "port": ALL}, "n_clicks"),
            Input({"kind": f"{group}-mixed", "port": ALL}, "n_clicks"),
            Input(f"{group}-clear", "n_clicks"),
            State({"kind": f"{group}-param", "name": ALL}, "value"),
            prevent_initial_call=True,
        )
        def _take_a_line(
            _rows: Any,
            _cols: Any,
            _diag: Any,
            _mixed: Any,
            _clear: Any,
            current: Any,
            group: str = group,
        ) -> Any:
            """Take a whole row, column or group of the matrix at once."""
            if not _clicks_behind():
                raise dash.exceptions.PreventUpdate

            trigger = callback_context.triggered_id
            if trigger == f"{group}-clear":
                trigger = {"kind": f"{group}-clear", "port": 0}
            if not isinstance(trigger, dict):
                raise dash.exceptions.PreventUpdate

            names = [item["id"]["name"] for item in callback_context.outputs_list]
            return matrix_selection(trigger, names, list(current or []))

        @app.callback(
            Output(f"{group}-selected", "children"),
            Input({"kind": f"{group}-param", "name": ALL}, "value"),
            Input("language", "data"),
        )
        def _read_back(current: Any, language: Any) -> Any:
            """Write the selection out in words under the matrix.

            A grid of ticks is quick to *set* and slow to *read*: the eye has
            to walk it. One line naming what is on the chart closes that gap,
            and it is the same list the legend will carry.
            """
            names = [
                item["id"]["name"]
                for item, value in zip(callback_context.inputs_list[0], current or [], strict=False)
                if value
            ]
            return views.selected_line(sorted(names, key=_sort_key), _language(language))

    _register_saving(app)
    _register_analysis(app)
    _register_comparison(app)


def help_content(language: Language) -> list[Any]:
    """Return the help text, as the one source both places draw from.

    It is shown twice - folded into the sidebar and in the dialog the top
    bar opens - and two copies of a paragraph drift until one of them is
    wrong. Built here, rendered twice: there is nothing to keep in step.
    """
    return [
        html.Div(translate("sidebar.samples_help", language), className="hint"),
        html.Div(style={"height": "8px"}),
        # Said plainly, because the cache holds copies of whatever was
        # opened - which may be measurements that are nobody's to
        # redistribute.
        html.Div(
            [
                translate("saved.where", language),
                html.Code(str(saved.home()), className="wherepath"),
            ],
            className="hint",
        ),
        html.Div(style={"height": "10px"}),
        dcc.Markdown(translate("app.conventions", language)),
        html.Div(translate("about.heading", language), style={"fontWeight": 700}),
        html.Div(translate("about.purpose", language)),
        _credits(language),
    ]


def _credits(language: Language) -> html.Div:
    """Return the author line for the Help panel."""
    from si_toolkit import __author__, __repository__, __version__

    return html.Div(
        [
            html.Div(translate("about.author", language, author=__author__)),
            html.A(translate("about.repository", language), href=__repository__, target="_blank"),
            html.Span(f" · {translate('app.version', language, version=__version__)}"),
        ],
        style={"marginTop": "6px"},
    )


# ------------------------------------------------------------- analyse tab


def _number(value: Any, fallback: float) -> float:
    """Return a saved number, or the control's own default if it is unusable."""
    if isinstance(value, (int, float, str)):
        try:
            return float(value)
        except ValueError:
            return fallback
    return fallback


def _as_names(value: Any) -> list[str]:
    """Return a list of parameter names, whatever shape arrived."""
    if isinstance(value, list):
        return [str(item) for item in value]
    return []


def _seeded_band(value: Any, low: float, high: float) -> list[float]:
    """Return a saved band clamped into what this file actually sweeps.

    A band restored from another file would narrow the analysis to a range
    the sweep does not cover, and the worst cases underneath would be quoted
    for it without saying so.
    """
    if isinstance(value, list) and len(value) == 2:
        try:
            start, stop = float(value[0]), float(value[1])
        except (TypeError, ValueError):
            return [low, high]
        start, stop = max(low, min(start, high)), max(low, min(stop, high))
        if stop > start:
            return [round(start, 4), round(stop, 4)]
    return [low, high]


def _analyze_page(
    networks: list[NetworkFile], language: Language, showing: dict[str, Any] | None = None
) -> Any:
    """Return the Analyze tab, whose controls live in a row above the chart.

    ``showing`` is the selection store: the file, chart, parameters, band
    and TDR settings the tab was last on. The Compare tab has always rebuilt
    itself from a store like this, which is how its tabs keep their
    contents; doing the same here is what lets a saved analysis come back as
    the analysis it was rather than as the file it happened to open.

    An empty ``showing`` means the defaults, which is every case but a
    restore.
    """
    labels = [network.label for network in networks]
    seed = dict(showing or {})
    first = next((item for item in networks if item.label == seed.get("label")), networks[0])

    # Born with the file's own band rather than with 0-1. A slider that
    # starts wrong does not merely look wrong: the band narrows the analysis,
    # so the worst cases underneath were being quoted for 0.05-1 GHz.
    low = round(first.frequency.start_hz / 1e9, 4)
    high = round(first.frequency.stop_hz / 1e9, 4)
    band = _seeded_band(seed.get("band"), low, high)

    offered = {spec.label for spec in state.available_parameters(first)}
    wanted = [name for name in _as_names(seed.get("params")) if name in offered]
    chosen = wanted or [name for name in ("S11", "S21") if name in offered]

    kind = str(seed.get("kind") or "magnitude")
    if kind not in CHART_KINDS:
        kind = "magnitude"

    return html.Div(
        [
            html.Div(
                className="toolrow",
                children=[
                    html.Div(
                        className="field",
                        style={"minWidth": "230px"},
                        children=[
                            html.Label(translate("control.file", language)),
                            dcc.Dropdown(
                                id="analyze-file",
                                options=[{"label": name, "value": name} for name in labels],
                                value=first.label,
                                clearable=False,
                            ),
                        ],
                    ),
                    html.Div(
                        className="field",
                        children=[
                            html.Label(translate("control.chart", language)),
                            dcc.RadioItems(
                                id="analyze-kind",
                                options=[
                                    {"label": translate(_CHART_KEYS[item], language), "value": item}
                                    for item in CHART_KINDS
                                ],
                                value=kind,
                                inline=True,
                                inputStyle={"marginRight": "4px", "marginLeft": "10px"},
                            ),
                        ],
                    ),
                    html.Div(
                        className="field",
                        # Half the width it used to claim: it stretched to
                        # fill the whole remaining row, which let one small
                        # control dominate the toolbar.
                        style={"flex": "0 1 340px", "minWidth": "240px"},
                        children=[
                            html.Label(translate("control.band", language)),
                            dcc.RangeSlider(
                                id="analyze-band",
                                min=low,
                                max=high,
                                value=band,
                                marks=None,
                                tooltip={"placement": "bottom"},
                            ),
                        ],
                    ),
                ],
            ),
            html.Div(
                views.parameter_matrix(
                    first,
                    state.available_parameters(first),
                    chosen,
                    group="analyze",
                    capped=state.parameters_capped(first),
                    language=language,
                ),
                id="analyze-params",
                className="field",
            ),
            # Built here *and* refreshed by the callback that rebuilds the
            # matrix: the callback alone left it empty on the first render,
            # and the page alone left it describing the file the page was
            # built with rather than the one on screen.
            html.Div(
                [views.message(translate("control.params_capped", language, ports=first.n_ports))]
                if state.parameters_capped(first)
                else [],
                id="analyze-params-note",
            ),
            html.Div(_geometry_card(first, language, seed.get("eps")), id="geo-card"),
            _tdr_settings(first, language, dict(seed.get("tdr") or {})),
            dcc.Loading(
                # Measured: a forty-port lands in the file list in
                # 1.8 s and takes another 4.4 s to become a chart.
                # The reading bar covers the first stretch; this
                # covers the longer one, which is the one that felt
                # like the application had hung.
                type="default",
                delay_show=300,
                children=html.Div(id="analyze-body"),
            ),
        ]
    )


def _human_size(count: int) -> str:
    """Return a byte count the way a person would say it."""
    if count < 1024:
        return f"{count} B"
    if count < 1024 * 1024:
        return f"{count / 1024:.0f} kB"
    return f"{count / (1024 * 1024):.1f} MB"


def open_file_entries(keys: list[str]) -> list[dict[str, Any]]:
    """Describe the open files well enough to open them again later.

    A shipped dataset is found by its name; an upload has no name on disk at
    all, only the digest its bytes are cached under. Both are written down
    here so restoring never has to guess which kind it is looking at.
    """
    entries: list[dict[str, Any]] = []
    for key in keys:
        loaded = registry.outcome(key)
        origin = registry.source(key)
        if loaded is None or loaded.network is None or origin is None:
            continue
        entries.append(
            {
                "key": key,
                "label": loaded.network.label,
                "origin": origin.origin,
                "name": origin.name,
                "digest": origin.digest,
            }
        )
    return entries


def reopen_entries(entries: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Re-open what a saved analysis named: the keys back, and what is gone.

    A missing file is reported rather than fatal. A session of six files
    with one trimmed from the cache is still five sixths of an analysis, and
    refusing the whole thing would be the worse answer.
    """
    keys: list[str] = []
    missing: list[str] = []
    for entry in entries:
        found = registry.reopen({str(k): str(v) for k, v in entry.items() if v is not None})
        if found is None:
            missing.append(str(entry.get("label") or entry.get("name") or "?"))
            continue
        if found not in keys:
            keys.append(found)
    return keys, missing


def _register_saving(app: dash.Dash) -> None:
    """Register saving an analysis, opening one back, and resuming last time."""

    @app.callback(
        Output("saved-list", "children"),
        Output("cache-line", "children"),
        Output("clear-cache", "children"),
        Input("saved-at", "data"),
        Input("language", "data"),
        # Opening a file is what *grows* the cache, so it is what the size
        # beside the Clear button has to follow. Without this the line
        # reported whatever was there when the page was built and never
        # moved, which made a working Clear button look like a dead one.
        Input("open-files", "data"),
    )
    def _list_saved(_bump: Any, language: Any, _keys: Any) -> Any:
        """Rebuild the list and the cache line whenever something changed them."""
        code = _language(language)
        return (
            views.saved_rows(list(saved.saved_list()), code),
            translate("saved.cache", code, size=_human_size(saved.cache_bytes())),
            translate("saved.clear_cache", code),
        )

    @app.callback(
        Output("saved-at", "data"),
        Output("save-said", "children"),
        Input("save-now", "n_clicks"),
        State("save-name", "value"),
        State("open-files", "data"),
        State("language", "data"),
        State("analyze-selection", "data"),
        State("comparisons", "data"),
        State("comparison-config", "data"),
        State("height", "value"),
        State("width", "value"),
        State("eps-share", "data"),
        State("saved-at", "data"),
        prevent_initial_call=True,
    )
    def _save(
        _clicks: Any,
        name: Any,
        keys: Any,
        language: Any,
        showing: Any,
        comparisons: Any,
        config: Any,
        height: Any,
        width: Any,
        eps: Any,
        bump: Any,
    ) -> Any:
        """Write what is on screen to disk, under the name given."""
        if not _clicks_behind():
            raise dash.exceptions.PreventUpdate

        code = _language(language)
        wanted = str(name or "").strip()
        if not wanted:
            return dash.no_update, views.message(translate("saved.needs_name", code), "warn")

        entries = open_file_entries(list(keys or []))
        if not entries:
            return dash.no_update, views.message(translate("saved.needs_files", code), "warn")

        saved.write(
            wanted,
            session.capture(
                files=entries,
                language=str(code),
                analyze=dict(showing or {}),
                comparisons=dict(comparisons or {}),
                comparison_config=dict(config or {}),
                chart={"height": height, "width": width},
                eps_eff=float(eps) if eps else None,
                saved_at=datetime.now().isoformat(timespec="seconds"),
            ),
        )
        return int(bump or 0) + 1, views.message(
            translate("saved.stored", code, name=wanted), "note"
        )

    @app.callback(
        Output("cache-line", "children", allow_duplicate=True),
        Input("clear-cache", "n_clicks"),
        State("language", "data"),
        prevent_initial_call=True,
    )
    def _clear_cache(_clicks: Any, language: Any) -> Any:
        """Throw away the cached measurements, saying what that freed.

        The saved analyses are left alone. They name their files by digest,
        so one whose bytes have gone now opens with the rest of its files
        and says which it could not find - the same answer as a cache that
        trimmed itself, and a better one than refusing to open.
        """
        if not _clicks_behind():
            raise dash.exceptions.PreventUpdate
        freed = saved.forget_cache()
        return translate("saved.cache_cleared", _language(language), size=_human_size(freed))

    @app.callback(
        Output("saved-at", "data", allow_duplicate=True),
        Input({"kind": "saved-delete", "slug": ALL}, "n_clicks"),
        State("saved-at", "data"),
        prevent_initial_call=True,
    )
    def _delete(_clicks: Any, bump: Any) -> Any:
        """Remove one saved analysis. Its cached files stay, being shared."""
        trigger = callback_context.triggered_id
        if not isinstance(trigger, dict) or not _clicks_behind():
            raise dash.exceptions.PreventUpdate
        saved.delete(str(trigger["slug"]))
        return int(bump or 0) + 1

    @app.callback(
        Output("open-files", "data", allow_duplicate=True),
        Output("comparisons", "data", allow_duplicate=True),
        Output("comparison-config", "data", allow_duplicate=True),
        Output("analyze-selection", "data", allow_duplicate=True),
        Output("restore-chrome", "data", allow_duplicate=True),
        Output("save-said", "children", allow_duplicate=True),
        Output("resume-offer", "data", allow_duplicate=True),
        Input({"kind": "saved-open", "slug": ALL}, "n_clicks"),
        Input("resume-yes", "n_clicks"),
        State("resume-offer", "data"),
        State("language", "data"),
        prevent_initial_call=True,
    )
    def _open(_clicks: Any, _resume: Any, offer: Any, language: Any) -> Any:
        """Put a saved analysis back on screen.

        Every store is written in one go, because the panes read them as
        State when they rebuild: writing them one at a time would rebuild a
        pane against a half-applied mixture of the old session and the new.
        """
        if not _clicks_behind():
            raise dash.exceptions.PreventUpdate

        trigger = callback_context.triggered_id
        code = _language(language)
        held: tuple[Any, ...] = (dash.no_update,) * 5

        if trigger == "resume-yes":
            raw, name = offer, ""
        elif isinstance(trigger, dict):
            raw = saved.open_saved(str(trigger["slug"]))
            name = str((raw or {}).get("name") or "")
        else:
            raise dash.exceptions.PreventUpdate

        try:
            payload = session.validate(raw)
        except SIToolkitError as problem:
            return (*held, views.message(str(problem), "error"), None)

        keys, missing = reopen_entries(list(payload["files"]))
        gone = translate("saved.missing", code, count=len(missing), names=", ".join(missing))
        if not keys:
            return (*held, views.message(gone, "error"), None)

        restored = _language(str(payload.get("language") or code))
        said = (
            views.message(gone, "warn")
            if missing
            else views.message(translate("saved.opened", restored, name=name or "..."), "note")
        )
        chart = payload.get("chart") or {}

        return (
            keys,
            payload.get("comparisons") or {"ids": ["1"], "active": "1"},
            payload.get("comparison_config") or {},
            payload.get("analyze") or {},
            {
                "language": restored,
                "height": chart.get("height"),
                "width": chart.get("width"),
                "eps": payload.get("eps_eff") or state.DEFAULT_EPS_EFF,
            },
            said,
            None,
        )

    @app.callback(
        Output("language", "data", allow_duplicate=True),
        Output("height", "value", allow_duplicate=True),
        Output("width", "value", allow_duplicate=True),
        Output("restore-chrome", "data", allow_duplicate=True),
        # The geometry card arriving, not the file picker: it proves the
        # pane was rebuilt, and it differs from _retune's trigger. Two
        # callbacks with the same output *and* the same trigger collide -
        # the duplicate-output hash is derived from the inputs - and Dash
        # then refuses the whole page.
        #
        # The permittivity is deliberately not written here. Whoever
        # rebuilds the card seeds it, from the selection store, so there is
        # one writer and nothing to race.
        Input("geo-card", "children"),
        State("restore-chrome", "data"),
        prevent_initial_call=True,
    )
    def _apply_chrome(_card: Any, held: Any) -> Any:
        """Apply a restored session's language, chart size and permittivity.

        Late on purpose. These are read by the callback that draws the chart,
        alongside the file picker - so writing them while the Analyze pane is
        still being rebuilt wakes that callback with half its inputs missing.
        Waiting for the geometry card is waiting for the pane, and it lands
        after _retune has reseeded the calculator for the new file, so the
        permittivity restored here is the one that survives.
        """
        if not isinstance(held, dict):
            raise dash.exceptions.PreventUpdate
        return (
            held.get("language") or dash.no_update,
            held.get("height") or dash.no_update,
            held.get("width") or dash.no_update,
            None,
        )

    @app.callback(
        Output("resume-row", "style"),
        Output("resume-text", "children"),
        Output("resume-what", "children"),
        Output("resume-yes", "children"),
        Output("resume-no", "children"),
        Input("resume-offer", "data"),
        Input("language", "data"),
    )
    def _show_resume(offer: Any, language: Any) -> Any:
        """Offer last time's session, naming the files it would bring back.

        An offer to restore "a session" is not something anyone can accept
        with any confidence about what they are about to get, so the files
        are named in the offer itself.
        """
        code = _language(language)
        words = (
            translate("saved.previous", code),
            translate("saved.resume", code),
            translate("saved.dismiss", code),
        )
        if not isinstance(offer, dict):
            return HIDDEN, words[0], "", words[1], words[2]
        return {}, words[0], session.describe(offer), words[1], words[2]

    @app.callback(
        Output("resume-offer", "data", allow_duplicate=True),
        Input("resume-no", "n_clicks"),
        prevent_initial_call=True,
    )
    def _dismiss(_clicks: Any) -> Any:
        """Put the offer away. The file on disk is left exactly where it is."""
        if not _clicks_behind():
            raise dash.exceptions.PreventUpdate
        return None

    @app.callback(
        Output("autosaved", "data"),
        Input("open-files", "data"),
        Input("analyze-selection", "data"),
        Input("comparisons", "data"),
        Input("comparison-config", "data"),
        Input("language", "data"),
        Input("eps-share", "data"),
        State("height", "value"),
        State("width", "value"),
        prevent_initial_call=True,
    )
    def _autosave(
        keys: Any,
        showing: Any,
        comparisons: Any,
        config: Any,
        language: Any,
        eps: Any,
        height: Any,
        width: Any,
    ) -> Any:
        """Keep a copy of the unnamed session, for next time.

        Written on every change rather than on a timer. The session worth
        recovering is the one that was interrupted, and an interruption does
        not wait for the timer to come round.
        """
        entries = open_file_entries(list(keys or []))
        if not entries:
            raise dash.exceptions.PreventUpdate

        saved.autosave(
            session.capture(
                files=entries,
                language=str(_language(language)),
                analyze=dict(showing or {}),
                comparisons=dict(comparisons or {}),
                comparison_config=dict(config or {}),
                chart={"height": height, "width": width},
                eps_eff=float(eps) if eps else None,
                saved_at=datetime.now().isoformat(timespec="seconds"),
            )
        )
        return len(entries)


def _register_analysis(app: dash.Dash) -> None:
    """Attach the Analyze tab's callbacks."""

    @app.callback(
        Output("analyze-band", "min"),
        Output("analyze-band", "max"),
        Output("analyze-band", "value"),
        Output("analyze-params", "children"),
        Output("analyze-params-note", "children"),
        # Rebuilt here rather than written field by field. A file change
        # reseeds the whole calculator - measured delay, pin, the lot - and
        # replacing the card does that in one move, in the callback that
        # already owns "the file changed".
        Output("geo-card", "children"),
        Output("eps-share", "data", allow_duplicate=True),
        Input("analyze-file", "value"),
        State("language", "data"),
        State("open-files", "data"),
        # The permittivity the page is already working with. Two paths
        # rebuild this card - the pane builder and this callback - and if
        # they seed it differently then whichever lands last wins. That is a
        # race, and a race over a number that scales every length and every
        # TDR distance is not one to leave running.
        State("analyze-selection", "data"),
        prevent_initial_call=True,
    )
    def _retune(label: Any, language: Any, keys: Any, showing: Any) -> Any:
        networks = registry.networks(list(keys or []))
        chosen = next((item for item in networks if item.label == label), None)
        if chosen is None:
            raise dash.exceptions.PreventUpdate

        low = round(chosen.frequency.start_hz / 1e9, 4)
        high = round(chosen.frequency.stop_hz / 1e9, 4)
        specs = state.available_parameters(chosen)
        code = _language(language)
        # Carried across a change of file on purpose: the permittivity is a
        # property of the stackup somebody typed in, not of the file.
        seeded = dict(showing or {})
        eps = float(seeded["eps"]) if seeded.get("eps") else state.DEFAULT_EPS_EFF
        return (
            low,
            high,
            [low, high],
            views.parameter_matrix(
                chosen,
                specs,
                ["S11", "S21"],
                group="analyze",
                capped=state.parameters_capped(chosen),
                language=code,
            ),
            [views.message(translate("control.params_capped", code, ports=chosen.n_ports))]
            if state.parameters_capped(chosen)
            else [],
            _geometry_card(chosen, code, eps),
            eps,
        )

    @app.callback(
        Output("tdr-param", "options"),
        Output("tdr-param", "value"),
        Input("analyze-file", "value"),
        State("tdr-param", "value"),
        State("open-files", "data"),
        prevent_initial_call=True,
    )
    def _retune_tdr(label: Any, current: Any, keys: Any) -> Any:
        """Point the TDR parameter box at the file that is actually selected.

        The TDR row is built once, with the page, from whichever file was
        open first - it has to be, because a control drawn by the callback
        that reads it loses its value on every redraw. The cost of that is
        this callback: without it the box kept offering the first file's
        reflections, so a forty-port opened after a two-port was still being
        asked for S11 or S22.
        """
        networks = registry.networks(list(keys or []))
        chosen = next((item for item in networks if item.label == label), None)
        if chosen is None:
            raise dash.exceptions.PreventUpdate

        labels, value = tdr_parameters(chosen, current)
        return [{"label": name, "value": name} for name in labels], value

    @app.callback(
        Output("analyze-body", "children"),
        Output("analyze-selection", "data"),
        Input("analyze-file", "value"),
        Input("analyze-kind", "value"),
        Input("analyze-band", "value"),
        Input({"kind": "analyze-param", "name": ALL}, "value"),
        Input("language", "data"),
        Input("height", "value"),
        Input("tdr-param", "value"),
        Input("tdr-window", "value"),
        Input("tdr-beta", "value"),
        Input("tdr-gate", "value"),
        Input("tdr-gate-start", "value"),
        Input("tdr-gate-stop", "value"),
        Input("tdr-rolloff", "value"),
        Input("tdr-resample", "value"),
        Input("eps-share", "data"),
        State("open-files", "data"),
        # The page it draws into does not exist until a file is open, and
        # a callback that fires before its own inputs exist is the complaint
        # Dash reports and then skips.
        prevent_initial_call=True,
    )
    def _draw(
        label: Any,
        kind: Any,
        band: Any,
        ticked: Any,
        language: Any,
        height: Any,
        tdr_param: Any,
        tdr_window: Any,
        tdr_beta: Any,
        tdr_gate: Any,
        tdr_start: Any,
        tdr_stop: Any,
        tdr_rolloff: Any,
        tdr_resample: Any,
        eps_share: Any,
        keys: Any,
    ) -> Any:
        code = _language(language)
        networks = registry.networks(list(keys or []))
        chosen = next((item for item in networks if item.label == label), None)
        if chosen is None:
            chosen = networks[0] if networks else None
        if chosen is None:
            raise dash.exceptions.PreventUpdate

        if band and len(band) == 2:
            # A band the file cannot honour is not worth an error message in
            # the middle of a chart; the full sweep is the honest fallback.
            with contextlib.suppress(SIToolkitError):
                chosen = state.band_limited(chosen, band[0] * 1e9, band[1] * 1e9)

        names = [name for group in (ticked or []) for name in (group or [])]
        specs = [spec for spec in state.available_parameters(chosen) if spec.label in names]

        settings = {
            "param": str(tdr_param or "S11"),
            "window": str(tdr_window or "kaiser"),
            "beta": float(tdr_beta) if tdr_beta else 6.0,
            "gate": str(tdr_gate or "off"),
            "start_mm": float(tdr_start) if tdr_start is not None else None,
            "stop_mm": float(tdr_stop) if tdr_stop is not None else None,
            "rolloff_ps": float(tdr_rolloff) if tdr_rolloff else 25.0,
            "resample": bool(tdr_resample),
            "eps": float(eps_share) if eps_share else 4.0,
        }

        if str(kind) == "tdr":
            chart: Any = _tdr_chart(chosen, settings, int(height or 430), code)
        else:
            chart = _chart(chosen, specs, str(kind or "magnitude"), int(height or 430), code)

        blocks: list[Any] = [
            html.Div(className="card chartcard", children=chart),
            html.Div(
                className="card",
                children=[
                    html.H3(translate("summary.heading", code)),
                    views.summary_table(
                        worst_case_table(
                            state.summarize_network(chosen, language=code), language=code
                        ),
                        code,
                    ),
                ],
            ),
        ]

        blocks.append(views.download_row("dl", code, chosen.n_ports > 1))

        reading = state.interpret_network(chosen, language=code)
        if reading:
            blocks.append(
                html.Div(
                    className="card",
                    children=[
                        html.H3(translate("reading.device", code)),
                        views.observation_list(reading, code),
                    ],
                )
            )
        return blocks, {
            "label": chosen.label,
            "kind": str(kind or "magnitude"),
            "params": names,
            # The band narrows the analysis, so a saved analysis that left
            # it out would come back quoting worst cases for a range the
            # person never chose.
            "band": list(band or []),
            "eps": float(eps_share) if eps_share else state.DEFAULT_EPS_EFF,
            "tdr": settings,
        }


def tdr_parameters(network: NetworkFile, current: Any = None) -> tuple[list[str], Any]:
    """Return the reflections a file offers for TDR, and which stays chosen.

    TDR reads a reflection, so the box offers the diagonal - every Smm the
    file exposes, plus the differential and common-mode reflections where
    they exist. A forty-port offers forty of them.

    ``current`` survives the move when the new file also has it: switching
    between two boards to compare the same port should not silently drop you
    back to S11.
    """
    labels = [
        spec.label
        for spec in state.available_parameters(network)
        if spec.m == spec.n and spec.mode in (None, "dd", "cc")
    ]
    if current in labels:
        return labels, current
    return labels, labels[0] if labels else None


def _tdr_settings(
    network: NetworkFile, language: Language, seed: dict[str, Any] | None = None
) -> html.Div:
    """Return the TDR settings row, hidden until the TDR chart is chosen.

    In the page rather than drawn by the chart callback: a control created by
    the callback that reads it loses its value on every redraw, and one that
    only sometimes exists fires reference errors in the browser. Hidden by
    style instead.
    """
    held = dict(seed or {})
    reflections, first = tdr_parameters(network, held.get("param"))
    return html.Div(
        id="tdr-row",
        className="toolrow",
        style={"display": "none"},
        children=[
            html.Div(
                className="field",
                children=[
                    html.Label(translate("tdr.parameter", language)),
                    dcc.Dropdown(
                        id="tdr-param",
                        options=[{"label": name, "value": name} for name in reflections],
                        value=first,
                        # Wide enough for S(40,40), which is what a forty-port
                        # names its last reflection.
                        style={"width": "132px"},
                        clearable=False,
                    ),
                ],
            ),
            html.Div(
                className="field",
                children=[
                    html.Label(translate("tdr.window", language)),
                    dcc.Dropdown(
                        id="tdr-window",
                        options=[{"label": name, "value": name} for name in tdr_windows()],
                        value=str(held.get("window") or "kaiser"),
                        clearable=False,
                        style={"width": "140px"},
                    ),
                ],
            ),
            html.Div(
                className="field",
                children=[
                    html.Label(translate("tdr.beta", language)),
                    dcc.Input(
                        id="tdr-beta",
                        type="number",
                        value=_number(held.get("beta"), 6.0),
                        min=0,
                        step="any",
                        debounce=True,
                        style={"width": "80px"},
                    ),
                ],
            ),
            html.Div(
                className="field",
                children=[
                    html.Label(translate("tdr.gate", language)),
                    dcc.Dropdown(
                        id="tdr-gate",
                        options=[
                            {"label": translate("tdr.gate_off", language), "value": "off"},
                            {
                                "label": translate("tdr.gate_reject", language),
                                "value": "reject",
                            },
                            {"label": translate("tdr.gate_keep", language), "value": "keep"},
                        ],
                        value=str(held.get("gate") or "off"),
                        clearable=False,
                        style={"width": "150px"},
                    ),
                ],
            ),
            html.Div(
                className="field",
                children=[
                    html.Label(translate("tdr.gate_start", language)),
                    dcc.Input(
                        id="tdr-gate-start",
                        type="number",
                        value=_number(held.get("start_mm"), 0.0),
                        min=0,
                        step="any",
                        debounce=True,
                        style={"width": "100px"},
                    ),
                ],
            ),
            html.Div(
                className="field",
                children=[
                    html.Label(translate("tdr.gate_stop", language)),
                    dcc.Input(
                        id="tdr-gate-stop",
                        type="number",
                        value=_number(held.get("stop_mm"), 4.0),
                        min=0,
                        step="any",
                        debounce=True,
                        style={"width": "100px"},
                    ),
                ],
            ),
            html.Div(
                className="field",
                children=[
                    dcc.Checklist(
                        id="tdr-resample",
                        options=[
                            {
                                "label": f" {translate('tdr.resample', language)}",
                                "value": "on",
                            }
                        ],
                        value=["on"] if held.get("resample") else [],
                    ),
                ],
            ),
            html.Div(
                className="field",
                children=[
                    html.Label(translate("tdr.rolloff", language)),
                    dcc.Input(
                        id="tdr-rolloff",
                        type="number",
                        value=_number(held.get("rolloff_ps"), 25.0),
                        min=0,
                        step="any",
                        debounce=True,
                        style={"width": "90px"},
                    ),
                ],
            ),
        ],
    )


def tdr_windows() -> tuple[str, ...]:
    """Return the window families the core offers."""
    from si_toolkit.core.tdr import WINDOWS

    return WINDOWS


def _geometry_variable(
    name: str,
    label: str,
    value: float,
    *,
    fixed: bool,
    pin_title: str,
    minimum: float,
    width: str,
) -> html.Div:
    """Return one variable of the geometry card: a pin, a label, a field.

    The pin marks the variable held fixed. Exactly one is pinned at a time -
    the relation has one equation, so a consistent state needs exactly one
    variable taken as given alongside the one being edited.
    """
    return html.Div(
        className="field geovar",
        children=[
            html.Div(
                className="geopin",
                # The tooltip sits on the wrapper: dcc.Checklist takes no title.
                title=pin_title,
                children=[
                    dcc.Checklist(
                        options=[{"label": "", "value": "pin"}],
                        value=["pin"] if fixed else [],
                        id={"kind": "geo-pin", "var": name},
                        style={"display": "inline-block"},
                    ),
                    html.Label(label),
                ],
            ),
            dcc.Input(
                id=f"geo-{name}",
                type="number",
                value=value,
                min=minimum,
                # step="any", never a numeric step: min and step define a
                # lattice, and a typed value off it is :invalid - which Dash
                # delivers as null. 63.289 off a 0.1 lattice was null.
                step="any",
                debounce=True,
                disabled=fixed,
                style={"width": width},
            ),
        ],
    )


def _geometry_card(network: NetworkFile, language: Language, eps: float | None = None) -> Any:
    """Return the delay-permittivity-length calculator, seeded from the file.

    One relation, three variables, one pin: the pinned variable is held
    fixed, and editing either of the other two recomputes the third. The pin
    starts on the delay, because that is the one the file actually measured.
    """
    if network.n_ports < 2:
        return html.Div()

    measured = state.path_delay_s(network)
    if measured is None:
        return html.Div(
            className="card",
            children=[
                html.H3(translate("geometry.heading", language)),
                html.Div(translate("geometry.unavailable", language), className="hint"),
            ],
        )

    settled = state.solve_geometry(
        fixed="delay",
        edited="eps",
        delay_ps=measured * 1e12,
        # A restored analysis brings its own permittivity. It is a property
        # of the stackup somebody typed in, not of the file, and coming back
        # at the default would scale every length and every TDR distance by
        # the square root of the ratio - wrong numbers, presented as right.
        eps_eff=float(eps) if eps else state.DEFAULT_EPS_EFF,
        length_mm=None,
    )
    pin_title = translate("geometry.pin", language)

    # Folded shut by default. Measured before deciding: the chart used to
    # begin 664 px down the page and this card was 198 px of it, so on a
    # 1440x900 laptop half the chart sat below the fold. The calculator is
    # a secondary tool, and the heading still carries the measured delay -
    # the number most visits want from it - so folding costs one click and
    # removes nothing.
    return html.Details(
        className="foldcard",
        children=[
            html.Summary(
                [
                    translate("geometry.heading", language),
                    html.Span(
                        translate(
                            "geometry.measured",
                            language,
                            path="S21",
                            delay=f"{measured * 1e12:.1f}",
                        ),
                        id="geo-measured",
                        className="foldnote",
                    ),
                ]
            ),
            dcc.Store(id="geo-fixed", data="delay"),
            html.Div(
                className="foldbody",
                children=[
                    html.Div(
                        className="toolrow",
                        children=[
                            _geometry_variable(
                                "delay",
                                translate("geometry.delay_field", language),
                                settled.delay_ps,
                                fixed=True,
                                pin_title=pin_title,
                                minimum=0,
                                width="120px",
                            ),
                            _geometry_variable(
                                "eps",
                                translate("geometry.eps", language),
                                settled.eps_eff,
                                fixed=False,
                                pin_title=pin_title,
                                minimum=1.0,
                                width="110px",
                            ),
                            _geometry_variable(
                                "length",
                                translate("geometry.length", language),
                                settled.length_mm,
                                fixed=False,
                                pin_title=pin_title,
                                minimum=0,
                                width="130px",
                            ),
                            html.Div(
                                translate("geometry.relation", language),
                                className="hint",
                                style={"flex": "1", "minWidth": "220px"},
                            ),
                        ],
                    ),
                    html.Div(
                        [
                            "\u2113 = c \u00b7 \u03c4",
                            html.Sub("g"),
                            " / \u221a\u03b5",
                            html.Sub("eff"),
                        ],
                        className="formula",
                    ),
                    html.Div(translate("geometry.assumption", language), className="hint"),
                ],
            ),
        ],
    )


def _comparison_geometry(networks: list[NetworkFile], language: Language) -> Any:
    """Return one geometry line per compared file, on the Analyze pin model.

    Each row is the full three-variable calculator: a pin beside each
    variable marks the one held fixed, and editing either free one recomputes
    the third. One line per file, directly under the chart, folded open
    because that is where the eye goes after reading the curves.
    """
    rows: list[Any] = []
    for network in networks:
        measured = state.path_delay_s(network)
        if measured is None:
            continue
        settled = state.solve_geometry(
            fixed="delay",
            edited="eps",
            delay_ps=measured * 1e12,
            eps_eff=state.DEFAULT_EPS_EFF,
            length_mm=None,
        )
        label = network.label
        values = {
            "delay": (settled.delay_ps, "\u03c4g (ps)"),
            "eps": (settled.eps_eff, "\u03b5eff"),
            "length": (settled.length_mm, "mm"),
        }
        cells: list[Any] = [
            html.Span(label, className="name", title=label),
            dcc.Store(id={"kind": "cmpgeo-fixed", "label": label}, data="delay"),
        ]
        for name, (value, caption) in values.items():
            cells.append(
                html.Span(
                    className="geocell",
                    children=[
                        dcc.Checklist(
                            options=[{"label": "", "value": "pin"}],
                            value=["pin"] if name == "delay" else [],
                            id={"kind": "cmpgeo-pin", "label": label, "var": name},
                            style={"display": "inline-block"},
                        ),
                        html.Span(caption, className="meta"),
                        dcc.Input(
                            id={"kind": "cmpgeo", "label": label, "var": name},
                            type="number",
                            value=value,
                            min=1.0 if name == "eps" else 0,
                            step="any",
                            debounce=True,
                            disabled=name == "delay",
                            style={"width": "96px"},
                        ),
                    ],
                )
            )
        rows.append(html.Div(className="georow", children=cells))

    if not rows:
        return html.Div()

    return html.Details(
        className="help",
        open=True,
        children=[
            html.Summary(translate("geometry.heading", language)),
            html.Div(className="inner", children=rows),
        ],
    )


def _tdr_chart(
    network: NetworkFile, settings: dict[str, Any], height: int, language: Language
) -> Any:
    """Return the TDR chart with its captions, or the reason there is not one."""
    from si_toolkit.core import tdr as tdr_core

    spec = next(
        (item for item in state.available_parameters(network) if item.label == settings["param"]),
        None,
    )
    if spec is None:
        return views.message(translate("control.pick_one", language), "warn")

    outcome = state.tdr_outcome(
        network,
        spec,
        eps_eff=settings["eps"],
        window=settings["window"],
        beta=settings["beta"],
        gate_mode=settings["gate"],
        gate_start_mm=settings["start_mm"],
        gate_stop_mm=settings["stop_mm"],
        rolloff_ps=settings["rolloff_ps"],
        resample=bool(settings.get("resample")),
    )
    if outcome.raw is None:
        failed: list[Any] = [views.message(str(outcome.error), "error")]
        if "harmonic grid" in str(outcome.error):
            failed.append(views.message(translate("tdr.resample_hint", language), "note"))
        return failed

    profiles: list[tuple[str, Any]] = [
        (f"{spec.label} · {translate('tdr.raw', language)}", outcome.raw)
    ]
    if outcome.gated is not None:
        profiles.append((f"{spec.label} · {translate('tdr.gated', language)}", outcome.gated))

    # Frame the view on the structure: a bit past the farthest step found,
    # or a default window when nothing stands out.
    found = tdr_core.largest_steps(outcome.raw)
    farthest_mm = (
        1e3 * tdr_core.distance_m(np.array([found[-1][0]]), settings["eps"])[0] if found else 50.0
    )
    figure = interactive.tdr_figure(
        profiles,
        eps_eff=settings["eps"],
        height=height,
        x_max_mm=max(1.6 * farthest_mm, 10.0),
    )

    frequency = network.frequency
    raw = outcome.raw
    beta_text = f" (β {raw.beta:g})" if raw.window == "kaiser" else ""
    caption = translate(
        "tdr.caption",
        language,
        window=raw.window,
        beta=beta_text,
        dc=f"{raw.dc_gamma:+.4f}",
        span=f"{100 * raw.dc_fit_span_fraction:.1f}",
        resolution=(
            f"{1e3 * tdr_core.spatial_resolution_m(frequency.stop_hz, settings['eps']):.2f}"
        ),
        range=(
            f"{tdr_core.alias_free_range_m(frequency.hz[1] - frequency.hz[0], settings['eps']):.2f}"
        ),
        eps=f"{settings['eps']:g}",
    )

    shown = outcome.gated if outcome.gated is not None else raw
    steps = tdr_core.largest_steps(shown)
    parts = ", ".join(
        f"{1e3 * tdr_core.distance_m(np.array([t]), settings['eps'])[0]:.1f} mm ({dz:+.1f} Ω)"
        for t, dz in steps
    )

    children: list[Any] = [
        dcc.Graph(figure=figure, config={"displaylogo": False}),
        html.Div(caption, className="hint"),
    ]
    if parts:
        children.append(html.Div(translate("tdr.steps", language, steps=parts), className="hint"))
    if raw.resampled:
        children.append(html.Div(translate("tdr.resampled_note", language), className="hint"))
    if outcome.gated is not None:
        children.append(html.Div(translate("tdr.gate_note", language), className="hint"))
    if outcome.error:
        children.insert(0, views.message(str(outcome.error), "warn"))
    return children


def _compare_tdr(
    networks: list[NetworkFile],
    specs: list[Any],
    language: Language,
    *,
    height: int,
    window: str,
    resample: bool,
    eps: float,
) -> Any:
    """Overlay the impedance profiles of the compared files.

    One reflection parameter, every file: the comparison TDR answers "do
    these boards have the same structure in the same places", which is a
    question about files, not about parameters. The gate stays on Analyze -
    gating is per-structure surgery, and a gate that fits one file misleads
    on the next.
    """
    from si_toolkit.core import tdr as tdr_core

    spec = next((s for s in specs if s.m == s.n and s.mode in (None, "dd", "cc")), None)
    if spec is None:
        return views.message(translate("compare.pick_reflection", language), "warn")

    profiles: list[tuple[str, Any]] = []
    notes: list[Any] = []
    problems: list[Any] = []
    farthest_mm = 10.0
    hinted = False

    for network in networks:
        outcome = state.tdr_outcome(network, spec, eps_eff=eps, window=window, resample=resample)
        if outcome.raw is None:
            problems.append(views.message(f"{network.label}: {outcome.error}", "error"))
            if "harmonic grid" in str(outcome.error) and not hinted:
                problems.append(views.message(translate("tdr.resample_hint", language), "note"))
                hinted = True
            continue

        raw = outcome.raw
        profiles.append((network.label, raw))
        found = tdr_core.largest_steps(raw)
        if found:
            farthest_mm = max(
                farthest_mm,
                1e3 * tdr_core.distance_m(np.array([found[-1][0]]), eps)[0],
            )
        frequency = network.frequency
        notes.append(
            html.Div(
                translate(
                    "compare.tdr_file_line",
                    language,
                    label=network.label,
                    dc=f"{raw.dc_gamma:+.3f}",
                    res=f"{1e3 * tdr_core.spatial_resolution_m(frequency.stop_hz, eps):.2f}",
                    rng=(
                        f"{tdr_core.alias_free_range_m(frequency.hz[1] - frequency.hz[0], eps):.2f}"
                    ),
                    resampled=(
                        translate("compare.tdr_resampled_mark", language) if raw.resampled else ""
                    ),
                ),
                className="hint",
            )
        )

    if not profiles:
        return problems or views.message(translate("compare.pick_reflection", language), "warn")

    figure = interactive.tdr_figure(
        profiles, eps_eff=eps, height=height, x_max_mm=max(1.6 * farthest_mm, 10.0)
    )
    beta_text = f" (β {profiles[0][1].beta:g})" if window == "kaiser" else ""

    return [
        *problems,
        html.Div(
            className="card chartcard",
            children=[
                dcc.Graph(figure=figure, config={"displaylogo": False}),
                html.Div(
                    translate(
                        "compare.tdr_window_line",
                        language,
                        window=window,
                        beta=beta_text,
                        eps=f"{eps:g}",
                    ),
                    className="hint",
                ),
                *notes,
            ],
        ),
        _comparison_geometry(networks, language),
    ]


def _chart(
    network: NetworkFile, specs: list[Any], kind: str, height: int, language: Language
) -> Any:
    """Return the chart for one file, or the reason there is not one."""
    if not specs:
        return views.message(translate("control.pick_one", language), "warn")

    try:
        if kind == "groupdelay":
            results = []
            warnings = []
            for spec in specs:
                result, reason = state.delay_outcome(network, spec)
                if reason is not None:
                    warnings.append(views.message(f"{spec.label}: {reason}", "warn"))
                elif result is not None:
                    results.append(result)
            if not results:
                return warnings or views.message(translate("control.pick_one", language), "warn")
            figure = interactive.group_delay_figure(results, height=height)
            return [*warnings, dcc.Graph(figure=figure, config={"displaylogo": False})]

        traces = state.build_traces(network, specs)
        figure = (
            interactive.phase_figure(traces, height=height)
            if kind == "phase"
            else interactive.magnitude_figure(traces, height=height)
        )
    except SIToolkitError as error:
        return views.message(str(error), "error")

    return dcc.Graph(figure=figure, config={"displaylogo": False})


# ------------------------------------------------------------- compare tab


def _compare_page(
    networks: list[NetworkFile],
    language: Language,
    height: int,
    comparisons: Any,
    config: Any = None,
) -> Any:
    """Return the Compare tab: a browser-style strip of comparisons."""
    if len(networks) < _MIN_FILES_TO_COMPARE:
        return views.message(translate("compare.need_two_files", language), "warn")

    data = comparisons or {"ids": ["1"], "active": "1"}
    ids = list(data.get("ids") or ["1"])
    active = str(data.get("active") or ids[0])

    strip: list[Any] = [
        html.Div(
            className="cmptab on" if set_id == active else "cmptab",
            children=[
                html.Span(
                    f"{translate('sets.default_name', language)} {set_id}",
                    className="label",
                    id={"kind": "cmp-open", "id": set_id},
                    n_clicks=0,
                ),
                *(
                    [
                        html.Button(
                            CLOSE_GLYPH,
                            className="close",
                            id={"kind": "cmp-close", "id": set_id},
                            n_clicks=0,
                            title=translate("sets.close_help", language),
                        )
                    ]
                    if len(ids) > 1
                    else []
                ),
            ],
        )
        for set_id in ids
    ]
    strip.append(
        html.Button(
            "+",
            className="cmpadd",
            id="cmp-add",
            n_clicks=0,
            title=translate("sets.add_help", language),
        )
    )

    labels = [network.label for network in networks]
    # A comparison with nothing saved opens on the defaults; one that has
    # been used opens on what it was last showing.
    saved = (config or {}).get(active, {})
    files = [name for name in saved.get("files", labels[:2]) if name in labels] or labels[:2]
    params = saved.get("params", ["S21"])

    return html.Div(
        [
            html.Div(strip, className="cmpstrip"),
            html.Div(
                className="toolrow",
                children=[
                    html.Div(
                        className="field",
                        style={"flex": "1", "minWidth": "300px"},
                        children=[
                            html.Label(translate("compare.files", language)),
                            dcc.Dropdown(
                                id="cmp-files",
                                options=[{"label": name, "value": name} for name in labels],
                                value=files,
                                multi=True,
                            ),
                        ],
                    ),
                    html.Div(
                        className="field",
                        children=[
                            html.Label(translate("compare.mode", language)),
                            dcc.RadioItems(
                                id="cmp-mode",
                                options=[
                                    {
                                        "label": translate("control.magnitude", language),
                                        "value": "frequency",
                                    },
                                    {
                                        "label": translate("control.tdr", language),
                                        "value": "tdr",
                                    },
                                ],
                                value=str(saved.get("mode", "frequency")),
                                inline=True,
                                inputStyle={"marginRight": "4px", "marginLeft": "10px"},
                            ),
                        ],
                    ),
                    html.Div(
                        id="cmp-tdr-row",
                        className="field",
                        style={} if saved.get("mode") == "tdr" else {"display": "none"},
                        children=[
                            html.Label(translate("tdr.window", language)),
                            dcc.Dropdown(
                                id="cmp-tdr-window",
                                options=[{"label": name, "value": name} for name in tdr_windows()],
                                value=str(saved.get("tdr_window", "kaiser")),
                                clearable=False,
                                style={"width": "130px"},
                            ),
                            dcc.Checklist(
                                id="cmp-tdr-resample",
                                options=[
                                    {
                                        "label": f" {translate('tdr.resample', language)}",
                                        "value": "on",
                                    }
                                ],
                                value=["on"] if saved.get("tdr_resample") else [],
                            ),
                        ],
                    ),
                    html.Div(
                        className="field",
                        children=[
                            dcc.Checklist(
                                id="cmp-interpolate",
                                options=[
                                    {
                                        "label": f" {translate('compare.interpolate', language)}",
                                        "value": "on",
                                    }
                                ],
                                value=["on"] if saved.get("interpolate") else [],
                            ),
                        ],
                    ),
                ],
            ),
            html.Div(
                views.parameter_matrix(
                    networks[labels.index(files[0])],
                    state.available_parameters(networks[labels.index(files[0])]),
                    params,
                    group="cmp",
                    capped=state.parameters_capped(networks[labels.index(files[0])]),
                    language=language,
                ),
                id="cmp-params",
                className="field",
            ),
            dcc.Store(id="cmp-defaults", data={"params": params}),
            dcc.Loading(
                # Measured: a forty-port lands in the file list in
                # 1.8 s and takes another 4.4 s to become a chart.
                # The reading bar covers the first stretch; this
                # covers the longer one, which is the one that felt
                # like the application had hung.
                type="default",
                delay_show=300,
                children=html.Div(id="cmp-body"),
            ),
        ]
    )


def _register_comparison(app: dash.Dash) -> None:
    """Attach the Compare tab's callbacks."""

    @app.callback(
        Output("comparisons", "data"),
        Output("comparison-config", "data"),
        Input("cmp-add", "n_clicks"),
        Input({"kind": "cmp-close", "id": ALL}, "n_clicks"),
        Input({"kind": "cmp-open", "id": ALL}, "n_clicks"),
        State("comparisons", "data"),
        State("comparison-config", "data"),
        prevent_initial_call=True,
    )
    def _manage(_add: Any, _close: Any, _open: Any, data: Any, config: Any) -> Any:
        changed = next_comparisons(callback_context.triggered_id, data, config, _clicks_behind())
        if changed is None:
            raise dash.exceptions.PreventUpdate
        return changed

    @app.callback(
        Output("comparison-config", "data", allow_duplicate=True),
        Input("cmp-files", "value"),
        Input("cmp-interpolate", "value"),
        Input({"kind": "cmp-param", "name": ALL}, "value"),
        Input("cmp-mode", "value"),
        Input("cmp-tdr-window", "value"),
        Input("cmp-tdr-resample", "value"),
        State("comparisons", "data"),
        State("comparison-config", "data"),
        prevent_initial_call=True,
    )
    def _remember(
        files: Any,
        interpolate: Any,
        params: Any,
        mode: Any,
        tdr_window: Any,
        tdr_resample: Any,
        data: Any,
        config: Any,
    ) -> Any:
        """Record what the open comparison is showing, so it survives a switch."""
        active = str((data or {}).get("active") or "1")
        return saved_comparison(
            config,
            active,
            files=files,
            params=params,
            interpolate=interpolate,
            mode=mode,
            tdr_window=tdr_window,
            tdr_resample=tdr_resample,
        )

    @app.callback(
        Output("cmp-tdr-row", "style"),
        Input("cmp-mode", "value"),
    )
    def _show_cmp_tdr_row(mode: Any) -> dict[str, str]:
        return {} if mode == "tdr" else HIDDEN

    @app.callback(
        Output("cmp-params", "children"),
        Input("cmp-files", "value"),
        Input("cmp-defaults", "data"),
        Input("language", "data"),
        State("open-files", "data"),
    )
    def _offer(chosen: Any, defaults: Any, language: Any, keys: Any) -> Any:
        networks = registry.networks(list(keys or []))
        picked = [item for item in networks if item.label in (chosen or [])]
        if not picked:
            raise dash.exceptions.PreventUpdate
        specs = state.available_parameters(picked[0])
        wanted = (defaults or {}).get("params", ["S21"])
        return views.parameter_matrix(
            picked[0],
            specs,
            wanted,
            group="cmp",
            capped=state.parameters_capped(picked[0]),
            language=_language(language),
        )

    @app.callback(
        Output("cmp-body", "children"),
        Input("cmp-files", "value"),
        Input("cmp-interpolate", "value"),
        Input({"kind": "cmp-param", "name": ALL}, "value"),
        Input("cmp-mode", "value"),
        Input("cmp-tdr-window", "value"),
        Input("cmp-tdr-resample", "value"),
        Input("language", "data"),
        Input("height", "value"),
        Input("eps-share", "data"),
        State("open-files", "data"),
        # The page it draws into does not exist until a file is open, and
        # a callback that fires before its own inputs exist is the complaint
        # Dash reports and then skips.
        prevent_initial_call=True,
    )
    def _draw(
        chosen: Any,
        interpolate: Any,
        ticked: Any,
        mode: Any,
        tdr_window: Any,
        tdr_resample: Any,
        language: Any,
        height: Any,
        eps_share: Any,
        keys: Any,
    ) -> Any:
        code = _language(language)
        networks = registry.networks(list(keys or []))
        picked = [item for item in networks if item.label in (chosen or [])]
        if len(picked) < _MIN_FILES_TO_COMPARE:
            return views.message(translate("compare.choose_two", code), "warn")

        names = [name for group in (ticked or []) for name in (group or [])]
        specs = [spec for spec in state.available_parameters(picked[0]) if spec.label in names]
        if not specs:
            return views.message(translate("control.pick_one", code), "warn")

        if str(mode) == "tdr":
            return _compare_tdr(
                picked,
                specs,
                code,
                height=int(height or 430),
                window=str(tdr_window or "kaiser"),
                resample=bool(tdr_resample),
                eps=float(eps_share) if eps_share else 4.0,
            )

        comparisons = []
        problems = []
        for spec in specs:
            result = state.compare_networks(picked, spec, interpolate=bool(interpolate))
            if result.error is not None:
                problems.append(views.message(f"{spec.label}: {result.error}", "error"))
            elif result.comparison is not None:
                comparisons.append(result.comparison)

        if not comparisons:
            return problems or views.message(translate("compare.choose_two", code), "warn")

        figure = interactive.comparison_figure(comparisons, height=int(height or 430))
        blocks: list[Any] = [*problems]
        geometry = _comparison_geometry(picked, code)

        # Interpolation that changed nothing is not a failure, but saying
        # nothing about it looks like one: the box is ticked and the chart is
        # identical. Which of the two happened is worth a sentence.
        if interpolate:
            resampled = next((item for item in comparisons if item.aligned), None)
            blocks.append(
                views.message(
                    translate("compare.interpolated", code, method=resampled.method)
                    if resampled is not None
                    else translate("compare.already_shared", code),
                    "note" if resampled is not None else "warn",
                )
            )

        blocks.append(
            html.Div(
                className="card chartcard",
                children=dcc.Graph(figure=figure, config={"displaylogo": False}),
            )
        )
        blocks.append(geometry)

        reading: list[Any] = []
        for comparison in comparisons:
            found = state.interpret_comparison(comparison, language=code)
            if len(comparisons) > 1:
                from dataclasses import replace

                found = [
                    replace(item, topic=f"{item.topic} · {comparison.reference.name}")
                    for item in found
                ]
            reading += found

        if reading:
            blocks.append(
                html.Div(
                    className="card",
                    children=[
                        html.H3(translate("reading.comparison", code)),
                        views.observation_list(reading, code),
                    ],
                )
            )

        blocks.append(
            views.comparison_download_row([item.reference.name for item in comparisons], code)
        )
        return blocks

    @app.callback(
        Output("cmp-download-choice", "data"),
        Input("cmp-download-for", "value"),
    )
    def _remember_download_choice(wanted: Any) -> Any:
        """Park the chosen CSV parameter somewhere that outlives a redraw."""
        return wanted

    @app.callback(
        Output("download", "data", allow_duplicate=True),
        Input({"kind": "cmp-dl", "what": ALL}, "n_clicks"),
        State("cmp-download-choice", "data"),
        State("cmp-files", "value"),
        State("cmp-interpolate", "value"),
        State({"kind": "cmp-param", "name": ALL}, "value"),
        State("open-files", "data"),
        prevent_initial_call=True,
    )
    def _download_comparison(
        _clicks: Any, wanted: Any, chosen: Any, interpolate: Any, ticked: Any, keys: Any
    ) -> Any:
        trigger = callback_context.triggered_id
        if not isinstance(trigger, dict) or not _clicks_behind():
            raise dash.exceptions.PreventUpdate

        networks = registry.networks(list(keys or []))
        picked = [item for item in networks if item.label in (chosen or [])]
        if len(picked) < _MIN_FILES_TO_COMPARE:
            raise dash.exceptions.PreventUpdate

        names = [name for group in (ticked or []) for name in (group or [])]
        specs = [spec for spec in state.available_parameters(picked[0]) if spec.label in names]
        # Which parameter the file holds is chosen rather than assumed: a CSV
        # carries one, and handing over whichever happened to be first with
        # nothing to say so was a defect of the previous page.
        spec = next((item for item in specs if item.label == wanted), None) or (
            specs[0] if specs else None
        )
        if spec is None:
            raise dash.exceptions.PreventUpdate

        result = state.compare_networks(picked, spec, interpolate=bool(interpolate))
        if result.comparison is None:
            raise dash.exceptions.PreventUpdate

        if trigger["what"] == "png":
            return exports.as_download(
                exports.comparison_png(result.comparison), f"comparison_{spec.label}.png"
            )
        return exports.as_download(
            exports.comparison_csv(result.comparison), f"comparison_{spec.label}.csv"
        )


def _tdr_download(network: NetworkFile, settings: dict[str, Any], what: str) -> dict[str, Any]:
    """Return the TDR chart as a file; the data downloads stay as they are."""
    from si_toolkit.viz.plots import plot_tdr

    if what != "png":
        # The CSV/JSON/ZIP of the network are chart-independent.
        return _analyze_download(network, [], "magnitude", what)

    spec = next(
        (
            item
            for item in state.available_parameters(network)
            if item.label == settings.get("param", "S11")
        ),
        None,
    )
    if spec is None:
        raise dash.exceptions.PreventUpdate

    outcome = state.tdr_outcome(
        network,
        spec,
        eps_eff=float(settings.get("eps", 4.0)),
        window=str(settings.get("window", "kaiser")),
        beta=float(settings.get("beta", 6.0)),
        gate_mode=str(settings.get("gate", "off")),
        gate_start_mm=settings.get("start_mm"),
        gate_stop_mm=settings.get("stop_mm"),
        rolloff_ps=float(settings.get("rolloff_ps", 25.0)),
        resample=bool(settings.get("resample")),
    )
    if outcome.raw is None:
        raise dash.exceptions.PreventUpdate

    profiles: list[tuple[str, Any]] = [(f"{spec.label} raw", outcome.raw)]
    if outcome.gated is not None:
        profiles.append((f"{spec.label} gated", outcome.gated))
    figure = plot_tdr(
        profiles, eps_eff=float(settings.get("eps", 4.0)), title=f"TDR - {network.label}"
    )
    return exports.as_download(exports.figure_bytes(figure), f"{network.label}_tdr.png")


def _analyze_download(
    network: NetworkFile, specs: list[Any], kind: str, what: str
) -> dict[str, Any]:
    """Return the Dash payload for one of the Analyze downloads."""
    if what == "png":
        return exports.as_download(
            exports.chart_png(network, specs, kind), f"{network.label}_chart.png"
        )
    if what == "zip":
        return exports.as_download(exports.report_zip(network), f"{network.label}_report.zip")
    if what == "json":
        return exports.as_download(exports.summary_json(network), f"{network.label}_summary.json")
    return exports.as_download(exports.sparameters_csv(network), f"{network.label}_sparameters.csv")


def build_app() -> dash.Dash:
    """Return the configured Dash application.

    The rotation happens here, once, before the page exists: the autosave of
    the session that just ended becomes the one on offer, so the new
    session's first autosave cannot overwrite the thing somebody opened the
    toolkit to recover.
    """
    # Once per real start, not once per code reload: the reloader spawns a
    # fresh process on every edit, and rotating there would throw away the
    # session somebody opened the toolkit to recover.
    if not os.environ.get("SI_TOOLKIT_SESSION_STARTED"):
        saved.start_session()
    offer = saved.previous()

    app = dash.Dash(
        __name__,
        title="Signal Integrity Toolkit",
        update_title=None,
        suppress_callback_exceptions=True,
    )
    app.layout = layout(resume=offer)
    register(app)
    return app
