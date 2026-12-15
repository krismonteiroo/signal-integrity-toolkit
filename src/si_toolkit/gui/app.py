"""The Streamlit page.

Widgets and layout only. Every value shown comes from :mod:`si_toolkit.gui.state`,
which in turn calls the tested core, so there is no arithmetic and no error
interpretation in this file. If something here looks like a calculation, it
belongs in ``state`` instead.

Charts are Plotly, so they can be zoomed, panned and read off by hovering. The
PNG download buttons still go through matplotlib, because a file wants a fixed
image rather than a web widget; both draw the same traces.

Interface text comes from :mod:`si_toolkit.gui.i18n`. Engineering vocabulary
stays in English in both languages, because that is how it is written in
practice.
"""

from __future__ import annotations

import io
import json
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd
import streamlit as st

from si_toolkit import __author__, __repository__, __version__
from si_toolkit.errors import SIToolkitError
from si_toolkit.gui import state
from si_toolkit.gui.i18n import DEFAULT_LANGUAGE, LANGUAGES, Language, translate
from si_toolkit.gui.styling import PAGE_CSS
from si_toolkit.parsing import parse_pairs
from si_toolkit.report.exporters import (
    comparison_to_dataframe,
    network_to_dataframe,
    traces_to_dataframe,
)
from si_toolkit.report.summary import worst_case_table
from si_toolkit.viz import interactive
from si_toolkit.viz.plots import plot_comparison, plot_group_delay, plot_magnitude, plot_phase

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Callable

    from matplotlib.figure import Figure

    from si_toolkit.core.compare import Comparison
    from si_toolkit.core.models import NetworkFile
    from si_toolkit.parsing import ParameterSpec

#: Chart width as a fraction of the page. A chart spanning a wide monitor is
#: often harder to read than a narrower one, so the choice is offered. Keyed
#: by a stable token, with the label looked up as ``size.<token>`` only when
#: the control is drawn.
WIDTH_CHOICES: dict[str, float] = {"full": 1.0, "wide": 0.75, "medium": 0.55}

_VERDICT_MARK = {"good": "✅", "watch": "⚠️", "poor": "🔴", "info": "•"}

#: Chart kinds, keyed by a stable value so the selection survives a change of
#: language, with the label looked up only when it is displayed.
_CHART_KINDS: dict[str, str] = {
    "magnitude": "control.magnitude",
    "phase": "control.phase",
    "groupdelay": "control.group_delay",
}

_MIN_FILES_TO_COMPARE = 2
_MIN_PAIR_PORTS = 2


def _language() -> Language:
    """Return the language currently chosen."""
    chosen = str(st.session_state.get("language", DEFAULT_LANGUAGE))
    return chosen if chosen in LANGUAGES else DEFAULT_LANGUAGE


def _chart_kind_label() -> Callable[[str], str]:
    """Return the labeller for the chart-kind radio.

    Separate from :func:`_labeller` only because the chart kinds map to
    catalogue keys rather than sharing a prefix; the reason for capturing the
    language is the same.
    """
    language = _language()
    return lambda value: translate(_CHART_KINDS[value], language)


def _labeller(prefix: str) -> Callable[[str], str]:
    """Return a function that names an option, in the language of this render.

    The language is captured here rather than read inside the returned
    function. Streamlit calls a ``format_func`` outside the script run as well
    as inside it - when rebuilding widget state after a rerun, for instance -
    and at that moment the ambient session state may already describe the
    *next* render. A function that reads it then labels the options of the old
    page with the words of the new one, and the selection is lost. Closing
    over the value makes the labelling a pure function of its argument.
    """
    language = _language()
    return lambda token: translate(f"{prefix}.{token}", language)


def _t(key: str, **values: object) -> str:
    """Return interface text in the current language.

    Any ``values`` are substituted into the template, so a label carrying a
    number is still one catalogue entry rather than an f-string assembled
    around a translated fragment.
    """
    return translate(key, _language(), **values)


# --------------------------------------------------------------- caching


@st.cache_resource(show_spinner=False)
def _load_sample(path: str) -> state.LoadOutcome:
    """Load a shipped dataset, cached across reruns."""
    return state.load_path(path)


@st.cache_resource(show_spinner=False)
def _load_upload(name: str, data: bytes) -> state.LoadOutcome:
    """Load an uploaded file, cached on its name and contents."""
    return state.load_bytes(name, data)


# ------------------------------------------------------------ top controls


def _top_controls() -> None:
    """Render Refresh and the language flags at the top right of the page.

    Streamlit's own toolbar, the one carrying Deploy, is application chrome
    rather than part of the page, and there is no supported way to put a
    widget inside it. These therefore sit in the first row of the page, which
    places them in the same corner, directly beneath it.
    """
    _, refresh, english, portuguese = st.columns([8, 1.6, 0.7, 0.7])

    with refresh:
        if st.button(
            _t("app.refresh"),
            key="force_refresh",
            width="stretch",
            help=_t("app.refresh_help"),
        ):
            st.cache_resource.clear()
            st.rerun()

    for column, code in ((english, "en"), (portuguese, "pt")):
        with column:
            if st.button(
                LANGUAGES[code],  # type: ignore[index]
                key=f"language_{code}",
                width="stretch",
                help=_t("app.language_help"),
                type="primary" if _language() == code else "secondary",
            ):
                st.session_state["language"] = code
                st.rerun()


# --------------------------------------------------------------- sidebar


def _unload_file(label: str) -> None:
    """Drop one file from the session, whichever way it got there.

    A sample is unloaded by taking it out of the picker's own selection. An
    upload cannot be taken out of the uploader - Streamlit owns that widget's
    value - so its identity is remembered as dismissed instead, and the
    loader skips it. The identity is name *and* size, so uploading a changed
    file of the same name brings it back rather than silently staying hidden.
    """
    samples = list(st.session_state.get("sample_files", []))
    remaining = [name for name in samples if Path(name).stem != label]
    if len(remaining) != len(samples):
        st.session_state["sample_files"] = remaining
        return

    dismissed = set(st.session_state.get("dismissed_uploads", set()))
    dismissed.add(label)
    st.session_state["dismissed_uploads"] = dismissed


def _loaded_files() -> list[state.LoadOutcome]:
    """Load everything the session asks for, samples and uploads alike."""
    outcomes: list[state.LoadOutcome] = []

    samples = state.sample_datasets()
    by_name = {path.name: path for path in samples}
    for name in st.session_state.get("sample_files", []):
        if name in by_name:
            outcomes.append(_load_sample(str(by_name[name])))

    dismissed = set(st.session_state.get("dismissed_uploads", set()))
    for item in st.session_state.get("uploaded_files", None) or []:
        if f"{item.name}:{item.size}" in dismissed:
            continue
        outcomes.append(_load_upload(item.name, item.getvalue()))
    return outcomes


def _file_list(outcomes: list[state.LoadOutcome]) -> None:
    """Show one list of what is loaded, with a way to unload each entry.

    One list, not two. The uploader draws its own copy of the file names it
    is holding; that copy is hidden by the page's CSS, because this list says
    everything it said and also says how many ports, how many points and over
    what span - and because seeing the same file twice under two headings was
    the thing being complained about.
    """
    if not outcomes:
        st.sidebar.caption(_t("sidebar.loaded_empty"))
        return

    for outcome in outcomes:
        network = outcome.network
        if network is None:
            continue

        remove, detail = st.sidebar.columns([0.13, 1])
        with remove:
            # Uploads are dismissed by name and size; samples by their stem.
            handle = (
                network.label
                if any(Path(name).stem == network.label for name in _sample_names())
                else f"{network.path.name}:{_upload_size(network.label)}"
            )
            st.button(
                "✕",
                key=f"unload_{network.label}",
                help=_t("sidebar.unload"),
                on_click=_unload_file,
                args=(handle,),
            )
        with detail:
            frequency = network.frequency
            st.markdown(f"**{network.label}**")
            st.caption(
                _t(
                    "sidebar.file_summary",
                    ports=network.n_ports,
                    points=frequency.n_points,
                    start=f"{frequency.start_hz / 1e9:g}",
                    stop=f"{frequency.stop_hz / 1e9:g}",
                    z0=f"{network.reference_impedance.flat[0].real:g}",
                )
            )


def _sample_names() -> list[str]:
    """Return the example datasets currently selected."""
    return [str(name) for name in st.session_state.get("sample_files", [])]


def _upload_size(label: str) -> int:
    """Return the byte size of a loaded upload, for identifying it later."""
    for item in st.session_state.get("uploaded_files", None) or []:
        if Path(item.name).stem == label:
            return int(item.size)
    return 0


def _help_panel() -> None:
    """Offer the example datasets, the conventions and the credits, folded away.

    All three are things a user wants once and then stops wanting, so none of
    them earns permanent space at the top of a panel whose job is to show
    what is loaded.
    """
    with st.sidebar.expander(_t("sidebar.help"), expanded=False):
        samples = state.sample_datasets()
        if samples:
            st.multiselect(
                _t("sidebar.samples"),
                options=[path.name for path in samples],
                default=[],
                # Without a key the widget is identified by its label, so
                # changing language would discard everything already loaded.
                key="sample_files",
                help=_t("sidebar.samples_help"),
            )
        else:
            st.caption(_t("sidebar.samples_missing"))

        st.divider()
        st.caption(_t("app.conventions"))

        st.divider()
        st.markdown(f"**{_t('about.heading')}**")
        st.caption(_t("about.purpose"))
        st.caption(_t("about.author", author=__author__))
        st.caption(
            f"[{_t('about.repository')}]({__repository__})"
            f" · {_t('app.version', version=__version__)}"
        )


def _sidebar() -> tuple[list[NetworkFile], int, float]:
    """Render the file panel and the chart size controls.

    Order matters here. The way in - the uploader - is first and is never
    disabled, so opening another file is always one click away whatever else
    is on screen. Then what is loaded. Then how it is drawn. The examples and
    the credits are folded into Help at the bottom.
    """
    st.sidebar.title(_t("app.title"))

    st.sidebar.file_uploader(
        _t("sidebar.upload"),
        type=["s1p", "s2p", "s3p", "s4p"],
        accept_multiple_files=True,
        key="uploaded_files",
        help=_t("sidebar.upload_help"),
    )

    outcomes = _loaded_files()
    for outcome in outcomes:
        if outcome.error is not None:
            st.sidebar.error(f"**{outcome.name}**\n\n{outcome.error}")

    networks = [outcome.network for outcome in outcomes if outcome.network is not None]

    st.sidebar.subheader(_t("sidebar.loaded"))
    _file_list(outcomes)

    height, width = _size_controls()
    _help_panel()
    return networks, height, width


def _size_controls() -> tuple[int, float]:
    """Offer chart height and width, since no single size suits every screen."""
    st.sidebar.divider()
    st.sidebar.subheader(_t("sidebar.chart_size"))

    preset = st.sidebar.select_slider(
        _t("sidebar.height"),
        options=list(interactive.HEIGHT_PRESETS),
        value="normal",
        format_func=_labeller("size"),
        key="chart_height_preset",
    )
    height = interactive.HEIGHT_PRESETS[str(preset)]

    if st.sidebar.checkbox(_t("sidebar.height_exact"), key="chart_height_custom"):
        height = int(
            st.sidebar.number_input(
                _t("sidebar.height_px"),
                min_value=200,
                max_value=1400,
                value=height,
                step=20,
                key="chart_height_px",
            )
        )

    width_name = st.sidebar.radio(
        _t("sidebar.width"),
        options=list(WIDTH_CHOICES),
        index=0,
        horizontal=True,
        format_func=_labeller("size"),
        key="chart_width",
    )
    return height, WIDTH_CHOICES[str(width_name)]


# ------------------------------------------------------------- utilities


def _show_chart(figure: Any, width: float, *, key: str) -> None:
    """Draw a Plotly figure, honouring the chosen page width."""
    if width >= 1.0:
        st.plotly_chart(figure, width="stretch", key=key)
        return
    left, _ = st.columns([width, 1.0 - width])
    with left:
        st.plotly_chart(figure, width="stretch", key=key)


def _figure_bytes(figure: Figure) -> bytes:
    """Render a matplotlib figure to PNG bytes."""
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", bbox_inches="tight")
    return buffer.getvalue()


def _download_png(figure: Figure, *, name: str, key: str) -> None:
    """Offer a matplotlib rendering of the same data as a file."""
    st.download_button(
        _t("export.chart"),
        data=_figure_bytes(figure),
        file_name=name,
        mime="image/png",
        key=key,
    )


def _parameter_checkboxes(
    network: NetworkFile, *, key: str, default: list[str] | None = None, columns: int = 4
) -> list[ParameterSpec]:
    """Offer every parameter as a checkbox, on as few rows as possible.

    The single-ended parameters - S11, S22, S21, S12 - go on one row. They
    used to be split into a "Reflection" block and a "Transmission" block
    with their own captions and their own column grids, which pushed four
    boxes across four widely spaced cells and made the group hard to read at
    a glance. They are all S-parameters of the same two-port; one row says so.

    Mixed-mode stays folded away, because a four-port offers sixteen of them
    and they would bury the four that are wanted most of the time.
    """
    specs = state.available_parameters(network)
    # ``[]`` means the user cleared every box; only ``None`` means "no
    # preference expressed", so the two cannot collapse into one.
    preset = set(["S21"] if default is None else default)
    chosen: list[ParameterSpec] = []

    single = [spec for spec in specs if spec.mode is None]
    mixed = [spec for spec in specs if spec.mode is not None]

    with st.container(key=f"siparams_{key}"):
        chosen += _checkbox_grid(single, key=key, preset=preset, columns=columns)

        if mixed:
            with st.expander(_t("control.mixed_mode"), expanded=False):
                chosen += _checkbox_grid(mixed, key=key, preset=preset, columns=columns)

    # Returned in the order the parameters are offered, so a chart's legend
    # and the list of downloads read in the same order as the boxes above.
    order = [spec.label for spec in specs]
    return sorted(chosen, key=lambda spec: order.index(spec.label))


def _checkbox_grid(
    specs: list[ParameterSpec], *, key: str, preset: set[str], columns: int
) -> list[ParameterSpec]:
    """Lay a group of parameters out in rows of ``columns`` checkboxes."""
    chosen: list[ParameterSpec] = []
    if not specs:
        return chosen

    for row_start in range(0, len(specs), columns):
        row = specs[row_start : row_start + columns]
        cells = st.columns(columns)
        for cell, spec in zip(cells, row, strict=False):
            with cell:
                if st.checkbox(spec.label, value=spec.label in preset, key=f"{key}_{spec.label}"):
                    chosen.append(spec)
    return chosen


def _pairing_control(network: NetworkFile, *, key: str) -> list[tuple[int, int]] | None:
    """Offer the differential pairing, defaulting to consecutive ports."""
    if network.n_ports % 2 != 0 or network.n_ports < _MIN_PAIR_PORTS:
        return None

    default = state.default_pairs(network)
    text = st.text_input(
        _t("control.pairs"),
        value=" ".join(f"{a},{b}" for a, b in default),
        key=key,
        help=_t("control.pairs_help"),
    )
    try:
        return parse_pairs(text.split())
    except SIToolkitError as exc:
        st.warning(str(exc))
        return default


def _band_control(network: NetworkFile, *, key: str) -> NetworkFile:
    """Offer a frequency band, narrowing the data rather than only the view."""
    frequency = network.frequency
    low_ghz = float(frequency.start_hz / 1e9)
    high_ghz = float(frequency.stop_hz / 1e9)

    if low_ghz >= high_ghz:
        return network

    selected = st.slider(
        _t("control.band"),
        min_value=low_ghz,
        max_value=high_ghz,
        value=(low_ghz, high_ghz),
        key=key,
        help=_t("control.band_help"),
    )
    try:
        return state.band_limited(network, selected[0] * 1e9, selected[1] * 1e9)
    except SIToolkitError as exc:
        st.warning(str(exc))
        return network


def _select_network(networks: list[NetworkFile], *, key: str) -> NetworkFile:
    """Let the user choose one of the loaded networks."""
    labels = [network.label for network in networks]
    chosen = st.selectbox(_t("control.file"), options=labels, key=key)
    return networks[labels.index(str(chosen))]


def _observations_panel(observations: list[Any], *, title: str) -> None:
    """Render the written reading of the data beneath the chart it describes."""
    if not observations:
        return

    with st.expander(title, expanded=True):
        for item in observations:
            mark = _VERDICT_MARK.get(item.verdict, "•")
            st.markdown(f"**{mark} {item.topic}** — {item.finding}")
            st.caption(f"{item.evidence}  ·  _{item.basis}_")
        st.caption(_t("reading.disclaimer"))


# ------------------------------------------------------------- analyse tab


def _analyze_tab(networks: list[NetworkFile], height: int, width: float) -> None:
    """Show the charts for one file, with its headline numbers underneath."""
    controls, chart = st.columns([1, 1.0 + width])

    with controls:
        network = _select_network(networks, key="analyze_file")
        banded = _band_control(network, key="analyze_band")
        kind = str(
            st.radio(
                _t("control.chart"),
                options=list(_CHART_KINDS),
                format_func=_chart_kind_label(),
                horizontal=True,
                key="analyze_kind",
            )
        )
        as_loss = st.checkbox(_t("control.as_loss")) if kind == "magnitude" else False
        unwrap = st.checkbox(_t("control.unwrap")) if kind == "phase" else False
        pairs = _pairing_control(banded, key="analyze_pairs")
        specs = _parameter_checkboxes(banded, key="analyze_param", default=["S11", "S21"])

    with chart:
        st.subheader(_t("control.points", label=banded.label, points=banded.frequency.n_points))
        if specs:
            _render_analysis_chart(
                banded,
                specs,
                pairs,
                kind=kind,
                as_loss=as_loss,
                unwrap=unwrap,
                height=height,
            )
        else:
            st.info(_t("control.pick_one"))

    # Shown, not exported, so this one follows the flag. The copies built for
    # download below ask for the default language instead.
    summary = state.summarize_network(banded, language=_language())
    st.dataframe(
        pd.DataFrame(
            worst_case_table(summary, language=_language()),
            columns=[_t("summary.quantity"), _t("summary.value")],
        ),
        hide_index=True,
        width="stretch",
    )
    st.caption(_t("app.conventions"))
    for note in summary.notes:
        st.info(note)

    _observations_panel(
        state.interpret_network(banded, language=_language()), title=_t("reading.device")
    )
    _export_row(banded)


def _render_analysis_chart(
    network: NetworkFile,
    specs: list[ParameterSpec],
    pairs: list[tuple[int, int]] | None,
    *,
    kind: str,
    as_loss: bool,
    unwrap: bool,
    height: int,
) -> None:
    """Draw the requested chart, reporting any refusal in place of it."""
    try:
        if kind == "groupdelay":
            results = []
            for spec in specs:
                result, reason = state.delay_outcome(network, spec)
                if reason is not None:
                    st.warning(f"**{spec.label}**: {reason}")
                elif result is not None:
                    results.append(result)
            if not results:
                return
            figure = interactive.group_delay_figure(results, height=height)
            printable = plot_group_delay(results, title=f"Group delay - {network.label}")
        else:
            traces = state.build_traces(network, specs, pairs=pairs)
            if kind == "phase":
                figure = interactive.phase_figure(traces, unwrap=unwrap, height=height)
                printable = plot_phase(traces, title=f"Phase - {network.label}", unwrap=unwrap)
            else:
                figure = interactive.magnitude_figure(traces, as_loss=as_loss, height=height)
                printable = plot_magnitude(
                    traces, title=f"Magnitude - {network.label}", as_loss=as_loss
                )
    except SIToolkitError as exc:
        st.error(str(exc))
        return

    _show_chart(figure, 1.0, key="analyze_chart")
    _download_png(printable, name=f"{network.label}_chart.png", key="analyze_png")


def _export_row(network: NetworkFile) -> None:
    """Offer the exports beside the data they describe, rather than in a tab."""
    summary = state.summarize_network(network)
    frame = network_to_dataframe(network)

    st.caption(_t("export.same_as_cli"))
    first, second, third = st.columns(3)
    with first:
        st.download_button(
            _t("export.sparameters"),
            data=frame.to_csv(index=False, float_format="%.9g").encode("utf-8"),
            file_name=f"{network.label}_sparameters.csv",
            mime="text/csv",
            key="export_csv",
        )
    with second:
        st.download_button(
            _t("export.summary"),
            data=json.dumps(summary.to_dict(), indent=2).encode("utf-8"),
            file_name=f"{network.label}_summary.json",
            mime="application/json",
            key="export_json",
        )
    with third:
        st.download_button(
            _t("export.report"),
            data=_report_archive(network),
            file_name=f"{network.label}_report.zip",
            mime="application/zip",
            key="export_zip",
        )


# ------------------------------------------------------------- compare tab


def _comparison_sets() -> list[str]:
    """Return the ids of the comparison sets, creating the first on demand.

    Sets are identified by a number, never by the words on their tab. A name
    stored at creation keeps the language it was created in, which is how
    "Comparison 1" used to survive a switch to Portuguese; an id does not say
    anything in any language, so the label can be built fresh on every render.
    """
    return list(st.session_state.setdefault("comparison_sets", ["1"]))


def _set_label(set_id: str, language: Language) -> str:
    """Return the words shown on one set's tab."""
    return f"{translate('sets.default_name', language)} {set_id}"


def _add_comparison_set() -> None:
    """Open another comparison.

    Run as a button callback rather than inline, so the new set exists
    before the tab strip that has to show it is built.
    """
    ids = list(st.session_state.get("comparison_sets", []))
    fresh = str(max((int(item) for item in ids), default=0) + 1)
    ids.append(fresh)
    st.session_state["comparison_sets"] = ids


def _set_config(set_id: str) -> dict[str, Any]:
    """Return one comparison set's stored configuration, creating it on demand.

    Held in ordinary session state rather than left to the widgets. Streamlit
    discards the state of any widget it did not instantiate during a run, so
    the moment a set stops being the one on screen its files, parameters and
    interpolation choice are collected - and the set reverts to its defaults
    the next time it is opened. Keeping a plain dict beside the widgets and
    seeding them from it on every render is what makes a set a place you can
    leave and come back to.
    """
    configs: dict[str, dict[str, Any]] = st.session_state.setdefault("comparison_config", {})
    return configs.setdefault(set_id, {})


def _close_comparison_set(set_id: str) -> None:
    """Close one comparison, keeping at least one open."""
    ids = list(st.session_state.get("comparison_sets", []))
    if len(ids) <= 1:
        return

    remaining = [item for item in ids if item != set_id]
    if not remaining:
        return

    st.session_state.get("comparison_config", {}).pop(set_id, None)
    st.session_state["comparison_sets"] = remaining


def _compare_tab(networks: list[NetworkFile], height: int, width: float) -> None:
    """Overlay parameters across files, with interpolation offered, not demanded.

    The comparisons are real tabs now rather than a strip of radio buttons.
    Streamlit renders every tab's body and lets the browser do the switching,
    which has two consequences worth having: moving between comparisons costs
    no round trip at all, and every set's widgets exist on every run, so none
    of them can have its state collected while it is out of sight.

    One quirk comes with that. Streamlit rebuilds the tab strip whenever the
    number of tabs changes, and a rebuilt strip opens on its first tab - so
    adding or closing a comparison returns the view to the first one. There
    is no supported way to set the open tab from Python.
    """
    if len(networks) < _MIN_FILES_TO_COMPARE:
        st.info(_t("compare.need_two_files"))
        return

    ids = _comparison_sets()
    language = _language()

    strip, add = st.columns([10, 1])
    with strip:
        tabs = st.tabs([_set_label(set_id, language) for set_id in ids])
    with add:
        st.button(
            _t("sets.add"),
            key="set_add",
            help=_t("sets.add_help"),
            on_click=_add_comparison_set,
        )

    for set_id, tab in zip(ids, tabs, strict=True):
        with tab:
            _compare_set(networks, height, width, set_id=set_id)


def _compare_set(networks: list[NetworkFile], height: int, width: float, *, set_id: str) -> None:
    """Render one comparison set.

    Each widget carries the set id in its key, so two sets never share one,
    and each is seeded from - and writes back to - the set's stored
    configuration. The widget keys alone are not enough: Streamlit collects
    the state of every widget it did not draw this run, which is all of them
    for the set the user just left.
    """
    config = _set_config(set_id)
    labels = [network.label for network in networks]

    if len(_comparison_sets()) > 1:
        _, closer = st.columns([14, 1])
        with closer:
            st.button(
                _t("sets.close"),
                key=f"set_close_{set_id}",
                help=_t("sets.close_help"),
                on_click=_close_comparison_set,
                args=(set_id,),
            )

    files, options = st.columns([3, 1])

    with files:
        # A file that has since been unloaded cannot be offered again, so the
        # stored choice is filtered against what is actually present.
        remembered = [label for label in config.get("files", labels[:2]) if label in labels]
        chosen = st.multiselect(
            _t("compare.files"),
            options=labels,
            default=remembered or labels[:2],
            key=f"compare_files_{set_id}",
        )
    config["files"] = list(chosen)

    with options:
        interpolate = bool(
            st.checkbox(
                _t("compare.interpolate"),
                value=bool(config.get("interpolate", False)),
                key=f"compare_interpolate_{set_id}",
                help=_t("compare.interpolate_help"),
            )
        )
    config["interpolate"] = interpolate

    if len(chosen) < _MIN_FILES_TO_COMPARE:
        st.info(_t("compare.choose_two"))
        return

    selected = [networks[labels.index(label)] for label in chosen]

    specs = _parameter_checkboxes(
        selected[0],
        key=f"compare_param_{set_id}",
        default=config.get("params", ["S21"]),
        columns=4,
    )
    config["params"] = [spec.label for spec in specs]

    if not specs:
        st.info(_t("control.pick_one"))
        return

    comparisons: list[Comparison] = []
    for spec in specs:
        outcome = state.compare_networks(selected, spec, interpolate=interpolate)
        if outcome.error is not None:
            st.error(f"**{spec.label}**: {outcome.error}")
        elif outcome.comparison is not None:
            comparisons.append(outcome.comparison)

    if not comparisons:
        return

    figure = interactive.comparison_figure(comparisons, height=height)
    # The overlap is a property of the frequency grids, not of the parameter,
    # so any of the comparisons answers for all of them.
    overlap = comparisons[0].overlap_hz
    if overlap is not None and not comparisons[0].aligned:
        interactive.shaded_band(figure, overlap[0] / 1e9, overlap[1] / 1e9)
    _show_chart(figure, width, key=f"compare_chart_{set_id}")

    _compare_status(comparisons)
    _observations_panel(_compare_reading(comparisons), title=_t("reading.comparison"))
    _compare_downloads(comparisons, set_id=set_id)


def _compare_reading(comparisons: list[Comparison]) -> list[Any]:
    """Return the written reading of every parameter being compared.

    Reading only the first one used to leave the chart showing S11 and S21
    while the sentences underneath discussed one of them without saying
    which. When more than one is on the chart the topic names the parameter,
    so two findings about two parameters cannot be read as one about both.
    """
    language = _language()
    reading: list[Any] = []

    for comparison in comparisons:
        observations = state.interpret_comparison(comparison, language=language)
        if len(comparisons) > 1:
            name = comparison.reference.name
            observations = [replace(item, topic=f"{item.topic} · {name}") for item in observations]
        reading += observations
    return reading


def _compare_status(comparisons: list[Comparison]) -> None:
    """Say plainly what the comparison could and could not establish."""
    if any(item.aligned for item in comparisons):
        st.info(f"{_t('compare.resampled')}: {comparisons[0].method}")

    rows = []
    for item in comparisons:
        worst = item.worst_difference_db()
        rms = item.rms_difference_db()
        rows += [
            {
                _t("compare.parameter"): item.reference.name,
                _t("compare.against"): label,
                _t("compare.worst"): "—" if worst[label] is None else round(worst[label] or 0.0, 3),
                _t("compare.rms"): "—" if rms[label] is None else round(rms[label] or 0.0, 3),
            }
            for label in worst
        ]
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    if not any(item.has_numeric_difference for item in comparisons):
        st.warning(_t("compare.no_difference"))


def _compare_downloads(comparisons: list[Comparison], *, set_id: str) -> None:
    """Offer one comparison as data and as a fixed image.

    A CSV and a PNG each hold a single parameter, so when several are on the
    chart the one being downloaded is named and chosen rather than silently
    taken to be the first. Previously the buttons handed over whichever
    parameter happened to come first with nothing on them to say so.
    """
    names = [item.reference.name for item in comparisons]

    if len(comparisons) > 1:
        picked = str(
            st.selectbox(
                _t("compare.download_for"),
                options=names,
                key=f"compare_download_for_{set_id}",
            )
        )
    else:
        picked = names[0]

    comparison = comparisons[names.index(picked)]
    frame = comparison_to_dataframe(comparison)

    first, second = st.columns(2)
    with first:
        st.download_button(
            f"{_t('compare.csv')} — {picked}",
            data=frame.to_csv(index=False, float_format="%.9g").encode("utf-8"),
            file_name=f"comparison_{picked}.csv",
            mime="text/csv",
            help=_t("compare.csv_help"),
            key=f"compare_csv_{set_id}",
        )
    with second:
        st.download_button(
            f"{_t('export.chart')} — {picked}",
            data=_figure_bytes(plot_comparison(comparison)),
            file_name=f"comparison_{picked}.png",
            mime="image/png",
            key=f"compare_png_{set_id}",
        )

    with st.expander(_t("compare.table")):
        st.dataframe(frame.head(200), hide_index=True, width="stretch")


def _report_archive(network: NetworkFile) -> bytes:
    """Build the report folder in memory, as a zip."""
    summary = state.summarize_network(network)
    reflections = state.build_traces(
        network,
        [spec for spec in state.available_parameters(network) if spec.m == spec.n][:4],
    )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("summary.json", json.dumps(summary.to_dict(), indent=2))
        archive.writestr(
            "sparameters.csv",
            network_to_dataframe(network).to_csv(index=False, float_format="%.9g"),
        )
        archive.writestr(
            "reflection.png",
            _figure_bytes(plot_magnitude(reflections, title=f"Reflection - {network.label}")),
        )
        if network.n_ports > 1:
            transmissions = state.build_traces(
                network,
                [
                    spec
                    for spec in state.available_parameters(network)
                    if spec.n == 1 and spec.m != 1 and spec.mode is None
                ],
            )
            archive.writestr(
                "transmission.png",
                _figure_bytes(
                    plot_magnitude(transmissions, title=f"Transmission - {network.label}")
                ),
            )
            archive.writestr(
                "sparameters_selected.csv",
                traces_to_dataframe(transmissions).to_csv(index=False, float_format="%.9g"),
            )
    return buffer.getvalue()


# -------------------------------------------------------------------- main


def main() -> None:
    """Render the whole page."""
    st.set_page_config(page_title="Signal Integrity Toolkit", page_icon="〜", layout="wide")
    # Cosmetics only, and deliberately so: every rule in here changes how
    # the page looks and none of them changes what it does, so a selector
    # that a future Streamlit release renames costs appearance, not function.
    st.markdown(PAGE_CSS, unsafe_allow_html=True)

    _top_controls()
    networks, height, width = _sidebar()

    if not networks:
        st.title(_t("app.title"))
        st.markdown(_t("app.intro"))
        st.info(_t("app.empty"))
        st.caption(_t("app.conventions"))
        return

    analyze, compare = st.tabs([_t("tab.analyze"), _t("tab.compare")])
    with analyze:
        _analyze_tab(networks, height, width)
    with compare:
        _compare_tab(networks, height, width)


main()
