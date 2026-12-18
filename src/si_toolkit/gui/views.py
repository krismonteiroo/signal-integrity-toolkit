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

from si_toolkit import __repository__
from si_toolkit.gui.flags import flag_src, mark_src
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
    "parameter_matrix",
    "saved_rows",
    "selected_line",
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
            # The two ways out of the page, kept together at the right end:
            # the repository, then Help, which is the first thing a hand
            # reaches coming in from that side.
            #
            # A link, not a button: it leaves the page, and a middle click
            # or a long press should offer what a link offers.
            html.A(
                html.Img(src=mark_src(), alt="GitHub"),
                href=__repository__,
                target="_blank",
                rel="noopener noreferrer",
                className="markbtn",
                title=translate("about.repository", language),
                id="repo-link",
            ),
            html.Button(
                "?",
                id="help-btn",
                className="helpbtn",
                n_clicks=0,
                title=translate("sidebar.help", language),
            ),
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


def _row_head(label: str, button: html.Button) -> html.Th:
    """Return a row heading with its All beside it.

    All belongs at the near end of the line it takes. At forty ports the row
    runs off the right of the screen, so an All parked at the far end is a
    button you have to scroll to reach - which is the work it was there to
    save.
    """
    return html.Th([html.Span(label), button], className="rowhead")


def _gap() -> html.Td:
    """Return the cell that stands where no parameter is offered."""
    return html.Td("—", className="void")


def _cell(name: str, chosen: list[str], group: str, *, diagonal: bool) -> html.Td:
    """Return one matrix cell: the toggle for one S-parameter.

    The cell carries its own name. Reading a parameter off a row index and a
    column index is one mental step too many - "não dá pra entender nada com
    1 e 2 somente" - and the name is the thing being chosen, so it is the
    thing written down.
    """
    return html.Td(
        dcc.Checklist(
            options=[{"label": f" {name}", "value": name}],
            value=[name] if name in chosen else [],
            id={"kind": f"{group}-param", "name": name},
        ),
        className="diag" if diagonal else "",
        title=name,
    )


def _all_button(group: str, kind: str, port: int, label: str) -> html.Button:
    """Return a select-all button for one row or column of the matrix."""
    return html.Button(
        label,
        id={"kind": f"{group}-{kind}", "port": port},
        className="allbtn",
        n_clicks=0,
        title=f"{label} · {kind} {port}",
    )


def parameter_matrix(
    network: NetworkFile,
    specs: list[Any],
    chosen: list[str],
    *,
    group: str,
    capped: bool,
    language: Language = DEFAULT_LANGUAGE,
) -> html.Div:
    """Return the S-matrix selector.

    The matrix is how an engineer already thinks about S-parameters, so the
    control is the matrix: cell (m, n) toggles Smn and the diagonal is the
    reflections. A button at the head of each row and foot of each column
    takes the whole row or column at once, which is what makes a 4-port or
    an 8-port one click rather than sixteen.

    Above the port cap the full matrix is not offered - 40 ports would be
    1600 cells - so the grid degrades to the two columns that *are* offered,
    the reflections and the paths driven from port 1, one row per port. The
    shape changes; the idea of a row per port does not.
    """
    single = [spec for spec in specs if spec.mode is None]
    mixed = [spec for spec in specs if spec.mode is not None]
    # Addressed by (m, n) rather than by a formatted name: above nine ports a
    # parameter is spelled S(10,1), not S101, and building the string here
    # silently produced cells for names that do not exist.
    by_index = {(spec.m, spec.n): spec.label for spec in single}
    ports = range(1, network.n_ports + 1)
    all_text = translate("params.all", language)

    def cell_or_gap(m: int, n: int, *, diagonal: bool) -> html.Td:
        """Return the toggle for (m, n), or a gap where it is not offered."""
        label = by_index.get((m, n))
        if label is None:
            return html.Td("\u2014", className="void")
        return _cell(label, chosen, group, diagonal=diagonal)

    if capped:
        header = html.Tr(
            [
                html.Th(),
                *[html.Th(str(n), className="colhead") for n in ports],
            ]
        )
        body = [
            # Named in words, not as index formulas: Smm and Sm1 are notation,
            # and a row heading should say what is in the row.
            html.Tr(
                [
                    _row_head(
                        translate("params.reflection", language),
                        _all_button(group, "diag", 0, all_text),
                    ),
                    *[cell_or_gap(m, m, diagonal=True) for m in ports],
                ]
            ),
            html.Tr(
                [
                    _row_head(
                        translate("params.from_port_one", language),
                        _all_button(group, "col", 1, all_text),
                    ),
                    *[
                        # m == 1 would repeat S11, and two components may not
                        # share an id: the reflection row already holds it.
                        cell_or_gap(m, 1, diagonal=False) if m != 1 else _gap()
                        for m in ports
                    ],
                ]
            ),
        ]
        footer = None
    else:
        header = html.Tr(
            [
                html.Th(),
                *[html.Th(str(n), className="colhead") for n in ports],
            ]
        )
        body = [
            html.Tr(
                [
                    _row_head(str(m), _all_button(group, "row", m, all_text)),
                    *[cell_or_gap(m, n, diagonal=m == n) for n in ports],
                ]
            )
            for m in ports
        ]
        footer = html.Tr(
            [
                html.Th(),
                *[html.Td(_all_button(group, "col", n, all_text)) for n in ports],
            ]
        )

    blocks: list[Any] = [
        html.Div(
            className="matrixwrap",
            children=html.Table(
                className="smatrix",
                children=[html.Thead(header), html.Tbody(body), html.Tfoot(footer)],
            ),
        )
    ]

    if mixed:
        # Mixed-mode is four matrices, not sixteen pills: one small grid per
        # mode, pair against pair. A four-port differential pair is then four
        # 2x2 grids on one line instead of two rows of chips, which is both
        # less space and closer to how the conversion is written down.
        modes = [mode for mode in ("dd", "cc", "cd", "dc") if any(s.mode == mode for s in mixed)]
        pair_count = max((spec.m for spec in mixed), default=1)
        pairs = range(1, pair_count + 1)
        grids: list[Any] = []
        for mode in modes:
            # By index, like the single-ended grid, so a pair number above
            # nine cannot produce a name that does not exist.
            available = {(spec.m, spec.n): spec.label for spec in mixed if spec.mode == mode}
            grids.append(
                html.Div(
                    className="modegrid",
                    children=[
                        html.Div(f"S{mode}", className="modename"),
                        html.Table(
                            className="smatrix",
                            children=[
                                html.Thead(
                                    html.Tr(
                                        [
                                            html.Th(),
                                            *[html.Th(str(n), className="colhead") for n in pairs],
                                        ]
                                    )
                                ),
                                html.Tbody(
                                    [
                                        html.Tr(
                                            [
                                                html.Th(str(m), className="rowhead"),
                                                *[
                                                    _cell(
                                                        available[(m, n)],
                                                        chosen,
                                                        group,
                                                        diagonal=m == n,
                                                    )
                                                    if (m, n) in available
                                                    else html.Td("—", className="void")
                                                    for n in pairs
                                                ],
                                            ]
                                        )
                                        for m in pairs
                                    ]
                                ),
                            ],
                        ),
                    ],
                )
            )

        blocks.append(
            html.Div(
                className="mixedrow",
                children=[
                    # The button sits with the label that names what it takes,
                    # not adrift at the far end of four separate grids.
                    html.Div(
                        className="modehead",
                        children=[
                            html.Span(
                                translate("control.mixed_mode", language), className="modelabel"
                            ),
                            _all_button(group, "mixed", 0, all_text),
                        ],
                    ),
                    *grids,
                ],
            )
        )

    return html.Div(
        [
            html.Div(blocks, className="params"),
            html.Div(
                className="chosen",
                children=[
                    html.Div(id=f"{group}-selected", className="chosentext"),
                    # Clear lives on the read-back line because that line is
                    # what it clears; on its own row it was a button with no
                    # subject next to it.
                    html.Button(
                        translate("params.clear", language),
                        id=f"{group}-clear",
                        className="plain clearbtn",
                        n_clicks=0,
                    ),
                ],
            ),
        ],
        className="paramblock",
    )


def selected_line(names: list[str], language: Language = DEFAULT_LANGUAGE) -> Any:
    """Return the one line that says what is on the chart.

    The matrix says what *can* be chosen; this says what *is*. Without it the
    only way to read a selection back is to scan the grid for ticks, which is
    the same work the grid was meant to save.
    """
    if not names:
        return html.Span(translate("params.none", language), className="meta")
    return [
        html.Span(translate("params.plotting", language, count=len(names)), className="meta"),
        html.Span(", ".join(names), className="chosennames"),
    ]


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


def saved_rows(entries: list[Any], language: Language = DEFAULT_LANGUAGE) -> Any:
    """Return the list of saved analyses, each with Open and Delete.

    The line under each name is the files it holds. That is what a person
    recognises a session by - "placa rev B" means nothing a week later, and
    "thru_1in, thru_2in +3" means everything.
    """
    if not entries:
        return html.Div(translate("saved.none", language), className="meta")

    return html.Div(
        className="savedlist",
        children=[
            html.Div(
                className="savedrow",
                children=[
                    html.Button(
                        [
                            html.Span(entry.name, className="savedname"),
                            html.Span(entry.summary, className="savedwhat"),
                        ],
                        id={"kind": "saved-open", "slug": entry.slug},
                        className="plain savedopen",
                        n_clicks=0,
                        title=translate("saved.open", language),
                    ),
                    html.Button(
                        CLOSE_GLYPH,
                        id={"kind": "saved-delete", "slug": entry.slug},
                        className="xbtn",
                        n_clicks=0,
                        title=translate("saved.delete", language),
                    ),
                ],
            )
            for entry in entries
        ],
    )
