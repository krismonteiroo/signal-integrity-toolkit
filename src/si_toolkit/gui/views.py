"""Turning results into page fragments.

Pure functions from data to Dash components: nothing here reads global state,
touches the registry or registers a callback, so every one of them can be
called straight from a test and asserted on without a browser.

The division of labour mirrors the one the Streamlit page had and kept: the
numbers come from :mod:`si_toolkit.gui.state`, which calls the tested core.
Nothing in this module calculates anything.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from dash import dcc, html

from si_toolkit.gui.flags import flag_src
from si_toolkit.i18n import DEFAULT_LANGUAGE, Language, translate

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from si_toolkit.core.models import NetworkFile
    from si_toolkit.gui import state

__all__ = [
    "CLOSE_GLYPH",
    "VERDICT_MARK",
    "comparison_download_row",
    "download_row",
    "file_row",
    "observation_list",
    "parameter_toggles",
    "summary_table",
    "topbar",
    "topbar_labels",
]

#: The close control's glyph. U+00D7, not the letter x: it is symmetrical and
#: reads as a cross rather than as a word.
CLOSE_GLYPH = "×"  # noqa: RUF001 - deliberately not the letter x

#: How a verdict is shown at a glance. The key is a stable English token the
#: core produces; only the symbol and its colour live here.
VERDICT_MARK: dict[str, tuple[str, str]] = {
    "good": ("●", "mark-good"),
    "watch": ("▲", "mark-watch"),
    "poor": ("■", "mark-poor"),
    "info": ("•", "mark-info"),
}


def topbar(language: Language = DEFAULT_LANGUAGE) -> html.Div:
    """Return the bar across the top of the page.

    Built once and never replaced. Re-rendering it would mint a new Refresh
    button with ``n_clicks`` back at zero, and Dash fires a callback when one
    of its inputs is newly created - so changing the language pressed Refresh,
    which cleared every open file. Only the words and the highlight change
    afterwards, through :func:`topbar_labels`.

    Refresh and the two flags sit in the top right corner because that is
    where they were asked for. Under Dash the page owns that corner outright,
    so nothing has to be hidden to put them there.
    """
    return html.Div(
        className="topbar",
        children=[
            html.Span(translate("app.title", language), className="brand"),
            html.Span(translate("app.tagline", language), id="tagline", className="tagline"),
            html.Div(className="spacer"),
            html.Button(translate("app.refresh", language), id="refresh", n_clicks=0),
            *[
                html.Button(
                    html.Img(src=flag_src(code), alt=code.upper()),
                    id=f"lang-{code}",
                    n_clicks=0,
                    className="flagbtn on" if language == code else "flagbtn",
                    title=translate("app.language_help", language),
                )
                for code in ("en", "pt")
            ],
        ],
    )


def topbar_labels(language: Language) -> tuple[str, str, str, str]:
    """Return the tagline, the Refresh label and the two flag classes."""
    return (
        translate("app.tagline", language),
        translate("app.refresh", language),
        "flagbtn on" if language == "en" else "flagbtn",
        "flagbtn on" if language == "pt" else "flagbtn",
    )


def file_row(key: str, loaded: state.LoadOutcome, language: Language) -> html.Div:
    """Return one line of the loaded-file list.

    One list, one row per file, and a close control the size of a close
    control. The name, what the file holds, and a way to drop it.
    """
    if loaded.network is None:
        return html.Div(
            className="filerow",
            children=[
                html.Button(
                    CLOSE_GLYPH,
                    id={"kind": "close-file", "key": key},
                    className="xbtn",
                    n_clicks=0,
                    title=translate("sidebar.unload", language),
                ),
                html.Div(
                    className="body",
                    children=[
                        html.Div(loaded.name, className="name"),
                        html.Div(
                            str(loaded.error),
                            className="meta",
                            style={"color": "var(--bad)", "whiteSpace": "normal"},
                        ),
                    ],
                ),
            ],
        )

    network = loaded.network
    frequency = network.frequency
    return html.Div(
        className="filerow",
        children=[
            html.Button(
                CLOSE_GLYPH,
                id={"kind": "close-file", "key": key},
                className="xbtn",
                n_clicks=0,
                title=translate("sidebar.unload", language),
            ),
            html.Div(
                className="body",
                children=[
                    html.Div(network.label, className="name", title=network.label),
                    html.Div(
                        translate(
                            "sidebar.file_summary",
                            language,
                            ports=network.n_ports,
                            points=frequency.n_points,
                            start=f"{frequency.start_hz / 1e9:g}",
                            stop=f"{frequency.stop_hz / 1e9:g}",
                            z0=f"{network.reference_impedance.flat[0].real:g}",
                        ),
                        className="meta",
                    ),
                ],
            ),
        ],
    )


def parameter_toggles(
    network: NetworkFile,
    specs: list[Any],
    chosen: list[str],
    *,
    group: str,
) -> html.Div:
    """Return the parameter checkboxes as one wrapping strip.

    All of them on one line, wrapping when they run out of room. They were
    split across a Reflection block and a Transmission block with separate
    grids, which spread four boxes across the width of the panel; they are
    all parameters of the same network and now read as one group.
    """
    return html.Div(
        className="params",
        children=[
            html.Label(
                [
                    dcc.Checklist(
                        options=[{"label": "", "value": spec.label}],
                        value=[spec.label] if spec.label in chosen else [],
                        id={"kind": f"{group}-param", "name": spec.label},
                        style={"display": "inline-block"},
                        inputStyle={"marginRight": "0"},
                    ),
                    html.Span(spec.label),
                ],
            )
            for spec in specs
        ],
    )


def summary_table(rows: list[tuple[str, str]], language: Language) -> html.Table:
    """Return the headline numbers as a table.

    The file path is shown small and allowed to wrap: it is long, it is not
    the number anyone came for, and letting it set the column width pushed
    everything else off the side of the page.
    """
    return html.Table(
        className="grid",
        children=[
            html.Thead(
                html.Tr(
                    [
                        html.Th(translate("summary.quantity", language)),
                        html.Th(translate("summary.value", language)),
                    ]
                )
            ),
            html.Tbody(
                [
                    html.Tr(
                        [
                            html.Td(name),
                            _value_cell(name, value, language),
                        ]
                    )
                    for name, value in rows
                ]
            ),
        ],
    )


def _value_cell(name: str, value: str, language: Language) -> html.Td:
    """Return one value cell, shortening the one that is a file path.

    The source path is long, is usually the same for every file in a session
    and is never the figure being looked for, so the cell shows the file name
    and keeps the path where hovering will find it.
    """
    if name != translate("summary.file", language):
        return html.Td(value, className="num")

    tail = value.replace("\\", "/").rsplit("/", 1)[-1]
    return html.Td(tail, className="path", title=value)


def observation_list(observations: list[Any], language: Language) -> html.Div:
    """Return the written reading, one statement per row."""
    if not observations:
        return html.Div()

    rows = []
    for item in observations:
        mark, css = VERDICT_MARK.get(item.verdict, VERDICT_MARK["info"])
        rows.append(
            html.Div(
                className="obs",
                children=[
                    html.Div(
                        className="head",
                        children=[
                            html.Span(f"{mark} ", className=css),
                            html.Span(f"{item.topic}", className="topic"),
                            html.Span(f" — {item.finding}"),
                        ],
                    ),
                    html.Div(item.evidence, className="evidence"),
                    html.Div(item.basis, className="basis"),
                ],
            )
        )
    rows.append(
        html.Div(
            translate("reading.disclaimer", language),
            className="basis",
            style={"paddingTop": "8px"},
        )
    )
    return html.Div(rows)


def download_row(group: str, language: Language, has_transmission: bool) -> html.Div:
    """Return the downloads offered beside the data they describe.

    Beside it rather than in a tab of their own: an export is the end of
    reading a file, not a separate activity.
    """
    offered = [
        ("png", translate("export.chart", language)),
        ("csv", translate("export.sparameters", language)),
        ("json", translate("export.summary", language)),
        ("zip", translate("export.report", language)),
    ]
    return html.Div(
        className="card",
        children=[
            html.H3(translate("export.heading", language)),
            html.Div(
                className="downloads",
                children=[
                    html.Button(
                        label,
                        id={"kind": group, "what": what},
                        className="plain",
                        n_clicks=0,
                    )
                    for what, label in offered
                ],
            ),
            html.Div(translate("export.same_as_cli", language), className="hint"),
        ],
    )


def comparison_download_row(names: list[str], language: Language) -> html.Div:
    """Return the downloads for a comparison, naming the parameter they carry.

    A CSV and a PNG each hold one parameter. When several are on the chart
    the one being taken is chosen rather than silently taken to be the first,
    which is what the page used to do with nothing on the buttons to say so.
    """
    # One dropdown always, hidden when there is nothing to choose between:
    # the callback reads its value either way, and two components may not
    # share an id.
    chooser = html.Div(
        [
            html.Label(translate("compare.download_for", language)),
            dcc.Dropdown(
                id="cmp-download-for",
                options=[{"label": name, "value": name} for name in names],
                value=names[0] if names else None,
                clearable=False,
                style={"minWidth": "150px"},
            ),
        ],
        style={} if len(names) > 1 else {"display": "none"},
    )

    return html.Div(
        className="card",
        children=[
            html.H3(translate("export.heading", language)),
            html.Div(
                className="downloads",
                style={"alignItems": "flex-end"},
                children=[
                    chooser,
                    html.Button(
                        translate("compare.csv", language),
                        id={"kind": "cmp-dl", "what": "csv"},
                        className="plain",
                        n_clicks=0,
                    ),
                    html.Button(
                        translate("export.chart", language),
                        id={"kind": "cmp-dl", "what": "png"},
                        className="plain",
                        n_clicks=0,
                    ),
                ],
            ),
            html.Div(translate("compare.csv_help", language), className="hint"),
        ],
    )


def message(text: str, kind: str = "note") -> html.Div:
    """Return a boxed sentence: a note, a warning or an error."""
    return html.Div(text, className={"note": "note", "warn": "warnbox", "error": "errbox"}[kind])


def help_panel(language: Language = DEFAULT_LANGUAGE) -> html.Details:
    """Return the folded panel holding the examples, conventions and credits."""
    from si_toolkit import __author__, __repository__, __version__

    return html.Details(
        className="help",
        children=[
            html.Summary(translate("sidebar.help", language)),
            html.Div(
                className="inner",
                children=[
                    html.Div(translate("sidebar.samples", language), className="field"),
                    dcc.Dropdown(
                        id="samples",
                        options=[],
                        value=[],
                        multi=True,
                        placeholder=translate("sidebar.samples", language),
                    ),
                    html.Div(translate("sidebar.samples_help", language), className="hint"),
                    html.Hr(style={"border": "none", "borderTop": "1px solid var(--line)"}),
                    dcc.Markdown(translate("app.conventions", language)),
                    html.Hr(style={"border": "none", "borderTop": "1px solid var(--line)"}),
                    html.Div(translate("about.heading", language), style={"fontWeight": 700}),
                    html.Div(translate("about.purpose", language)),
                    html.Div(
                        translate("about.author", language, author=__author__),
                        style={"marginTop": "6px"},
                    ),
                    html.Div(
                        [
                            html.A(
                                translate("about.repository", language),
                                href=__repository__,
                                target="_blank",
                            ),
                            html.Span(
                                f" · {translate('app.version', language, version=__version__)}"
                            ),
                        ]
                    ),
                ],
            ),
        ],
    )
