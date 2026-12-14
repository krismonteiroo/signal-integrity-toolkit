"""The Streamlit page.

Widgets and layout only. Every value shown comes from :mod:`si_toolkit.gui.state`,
which in turn calls the tested core, so there is no arithmetic and no error
interpretation in this file. If something here looks like a calculation, it
belongs in ``state`` instead.

Charts are Plotly, so they can be zoomed, panned and read off by hovering. The
PNG download buttons still go through matplotlib, because a file wants a fixed
image rather than a web widget; both draw the same traces.

Streamlit reruns this script top to bottom on every interaction, so loading is
cached and everything else is cheap.
"""

from __future__ import annotations

import io
import json
import zipfile
from typing import TYPE_CHECKING, Any

import pandas as pd
import streamlit as st

from si_toolkit import __version__
from si_toolkit.errors import SIToolkitError
from si_toolkit.gui import state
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
    from matplotlib.figure import Figure

    from si_toolkit.core.compare import Comparison
    from si_toolkit.core.models import NetworkFile
    from si_toolkit.parsing import ParameterSpec

CONVENTIONS = (
    "Return loss and insertion loss are **positive** for a passive device, so a "
    "larger return loss is a better match. Insertion loss includes mismatch "
    "loss, not only dissipation. Group delay is -(1/2π)·dφ/df. Frequencies are "
    "read in hertz whatever unit the file declares."
)

#: Chart width as a fraction of the page. A chart spanning a wide monitor is
#: often harder to read than a narrower one, so the choice is offered.
WIDTH_CHOICES: dict[str, float] = {"Full": 1.0, "Wide": 0.75, "Medium": 0.55}

_MIN_FILES_TO_COMPARE = 2
_MIN_PAIR_PORTS = 2


# --------------------------------------------------------------- caching


@st.cache_resource(show_spinner=False)
def _load_sample(path: str) -> state.LoadOutcome:
    """Load a shipped dataset, cached across reruns."""
    return state.load_path(path)


@st.cache_resource(show_spinner=False)
def _load_upload(name: str, data: bytes) -> state.LoadOutcome:
    """Load an uploaded file, cached on its name and contents."""
    return state.load_bytes(name, data)


# --------------------------------------------------------------- sidebar


def _sidebar() -> tuple[list[NetworkFile], int, float]:
    """Render the file panel and the chart size controls."""
    st.sidebar.title("Signal Integrity Toolkit")
    st.sidebar.caption(f"version {__version__}")

    outcomes: list[state.LoadOutcome] = []

    samples = state.sample_datasets()
    if samples:
        chosen = st.sidebar.multiselect(
            "Example datasets",
            options=[path.name for path in samples],
            default=[],
            help="Synthetic files shipped with the project, so the tool is usable "
            "straight away. Their assumptions are documented in 01_datasets.md.",
        )
        by_name = {path.name: path for path in samples}
        outcomes += [_load_sample(str(by_name[name])) for name in chosen]
    else:
        st.sidebar.caption("Example datasets are not available in this installation.")

    uploaded = st.sidebar.file_uploader(
        "Touchstone files",
        type=["s1p", "s2p", "s3p", "s4p"],
        accept_multiple_files=True,
        help="The file extension declares the port count, so keep the original name.",
    )
    for item in uploaded or []:
        outcomes.append(_load_upload(item.name, item.getvalue()))

    for outcome in outcomes:
        if outcome.error is not None:
            st.sidebar.error(f"**{outcome.name}**\n\n{outcome.error}")

    networks = [outcome.network for outcome in outcomes if outcome.network is not None]

    if networks:
        st.sidebar.divider()
        st.sidebar.subheader("Loaded")
        st.sidebar.dataframe(
            pd.DataFrame([state.describe(network) for network in networks]),
            hide_index=True,
            width="stretch",
        )

    height, width = _size_controls()
    return networks, height, width


def _size_controls() -> tuple[int, float]:
    """Offer chart height and width, since no single size suits every screen."""
    st.sidebar.divider()
    st.sidebar.subheader("Chart size")

    preset = st.sidebar.select_slider(
        "Height",
        options=list(interactive.HEIGHT_PRESETS),
        value="Normal",
        key="chart_height_preset",
    )
    height = interactive.HEIGHT_PRESETS[str(preset)]

    if st.sidebar.checkbox("Set height exactly", key="chart_height_custom"):
        height = int(
            st.sidebar.number_input(
                "Height in pixels",
                min_value=200,
                max_value=1400,
                value=height,
                step=20,
                key="chart_height_px",
            )
        )

    width_name = st.sidebar.radio(
        "Width",
        options=list(WIDTH_CHOICES),
        index=0,
        horizontal=True,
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


def _download_png(figure: Figure, *, name: str, label: str = "Download chart (PNG)") -> None:
    """Offer a matplotlib rendering of the same data as a file."""
    st.download_button(label, data=_figure_bytes(figure), file_name=name, mime="image/png")


def _group_parameters(
    specs: list[ParameterSpec],
) -> list[tuple[str, list[ParameterSpec], bool]]:
    """Split parameters into the groups an engineer thinks in.

    Returns ``(title, specs, collapsed)``. Mixed-mode starts collapsed because
    a four-port offers sixteen of them, which would bury the sixteen
    single-ended ones underneath.
    """
    reflection = [spec for spec in specs if spec.mode is None and spec.m == spec.n]
    transmission = [spec for spec in specs if spec.mode is None and spec.m != spec.n]
    mixed = [spec for spec in specs if spec.mode is not None]
    return [
        ("Reflection", reflection, False),
        ("Transmission", transmission, False),
        ("Mixed-mode", mixed, True),
    ]


def _parameter_checkboxes(
    network: NetworkFile, *, key: str, default: list[str] | None = None, columns: int = 2
) -> list[ParameterSpec]:
    """Offer every parameter as a checkbox, grouped by kind.

    Checkboxes rather than a multi-select: each one is a single click that
    toggles exactly what it says, and the whole selection is visible at once
    without opening a dropdown. Streamlit reruns the script on every click, so
    the chart follows immediately.

    Selections are keyed by parameter name, so switching between two files
    keeps whatever is still offered and quietly drops whatever is not.
    """
    specs = state.available_parameters(network)
    preset = set(default or ["S21"])
    chosen: list[ParameterSpec] = []

    for title, group, collapsed in _group_parameters(specs):
        if not group:
            continue
        container = st.expander(title, expanded=False) if collapsed else st.container()
        with container:
            if not collapsed:
                st.caption(title)
            cells = st.columns(min(columns, len(group)))
            for index, spec in enumerate(group):
                with cells[index % len(cells)]:
                    if st.checkbox(
                        spec.label,
                        value=spec.label in preset,
                        key=f"{key}_{spec.label}",
                    ):
                        chosen.append(spec)
    return chosen


def _single_parameter_picker(
    network: NetworkFile, *, key: str, default: str = "S21"
) -> ParameterSpec | None:
    """Choose exactly one parameter.

    A comparison takes one parameter at a time, so this is a single-select. It
    replaced a multi-select that returned a list and silently used its first
    entry: ticking S11 alongside S21 left the chart showing S21, which looked
    like the control did nothing at all.
    """
    specs = state.available_parameters(network)
    if not specs:
        return None

    by_label = {spec.label: spec for spec in specs}
    labels = list(by_label)
    index = labels.index(default) if default in by_label else 0

    chosen = st.selectbox(
        "Parameter",
        options=labels,
        index=index,
        key=key,
        help="One at a time: a comparison plots a single parameter across files.",
    )
    return by_label[str(chosen)]


def _pairing_control(network: NetworkFile, *, key: str) -> list[tuple[int, int]] | None:
    """Offer the differential pairing, defaulting to consecutive ports."""
    if network.n_ports % 2 != 0 or network.n_ports < _MIN_PAIR_PORTS:
        return None

    default = state.default_pairs(network)
    text = st.text_input(
        "Differential pairs",
        value=" ".join(f"{a},{b}" for a, b in default),
        key=key,
        help="Which single-ended ports form each pair. This cannot be inferred "
        "from the file: a wrong pairing does not raise, it returns a "
        "well-behaved and incorrect answer.",
    )
    try:
        return parse_pairs(text.split())
    except SIToolkitError as exc:
        st.warning(f"{exc} Using the default pairing instead.")
        return default


def _band_control(network: NetworkFile, *, key: str) -> NetworkFile:
    """Offer a frequency band, narrowing the data rather than only the view."""
    frequency = network.frequency
    low_ghz = float(frequency.start_hz / 1e9)
    high_ghz = float(frequency.stop_hz / 1e9)

    if low_ghz >= high_ghz:
        return network

    selected = st.slider(
        "Frequency band (GHz)",
        min_value=low_ghz,
        max_value=high_ghz,
        value=(low_ghz, high_ghz),
        key=key,
        help="Narrows the analysis, not just the plot, so any worst case quoted "
        "below is the worst case inside this band.",
    )
    try:
        return state.band_limited(network, selected[0] * 1e9, selected[1] * 1e9)
    except SIToolkitError as exc:
        st.warning(str(exc))
        return network


def _select_network(networks: list[NetworkFile], *, key: str) -> NetworkFile:
    """Let the user choose one of the loaded networks."""
    labels = [network.label for network in networks]
    chosen = st.selectbox("File", options=labels, key=key)
    return networks[labels.index(str(chosen))]


_VERDICT_MARK = {"good": "✅", "watch": "⚠️", "poor": "🔴", "info": "•"}


def _observations_panel(observations: list[Any], *, title: str, key: str) -> None:
    """Render the written reading of the data beneath the chart it describes.

    Each line carries the sentence, the numbers behind it and the criterion it
    was judged by, so nothing has to be taken on trust.
    """
    if not observations:
        return

    with st.expander(title, expanded=True):
        for item in observations:
            mark = _VERDICT_MARK.get(item.verdict, "•")
            st.markdown(f"**{mark} {item.topic}** — {item.finding}")
            st.caption(f"{item.evidence}  ·  _{item.basis}_")
    st.caption(
        "Every sentence above is derived from the measured numbers beside it. "
        "Thresholds are working conventions, named where they are used, not an "
        "applied standard."
    )


# ------------------------------------------------------------- analyse tab


def _analyze_tab(networks: list[NetworkFile], height: int, width: float) -> None:
    """Show the charts for one file, with its headline numbers underneath.

    The chart sits beside the controls and the table goes below it: the plot
    is what an engineer reads first, and the worst-case figures are what they
    check afterwards.
    """
    # The width setting resizes this row rather than nesting another column
    # inside the chart one: nesting would shrink the plot twice over.
    controls, chart = st.columns([1, 1.0 + width])

    with controls:
        network = _select_network(networks, key="analyze_file")
        banded = _band_control(network, key="analyze_band")
        kind = str(
            st.radio("Chart", options=["Magnitude", "Phase", "Group delay"], horizontal=True)
        )
        as_loss = st.checkbox("Plot as positive loss") if kind == "Magnitude" else False
        unwrap = st.checkbox("Unwrap phase") if kind == "Phase" else False
        pairs = _pairing_control(banded, key="analyze_pairs")
        specs = _parameter_checkboxes(banded, key="analyze_param", default=["S11", "S21"])

    with chart:
        st.subheader(f"{banded.label} — {banded.frequency.n_points} points")
        if specs:
            _render_analysis_chart(
                banded,
                specs,
                pairs,
                kind=kind,
                as_loss=as_loss,
                unwrap=unwrap,
                height=height,
                width=1.0,
            )
        else:
            st.info("Tick at least one parameter on the left to plot it.")

    summary = state.summarize_network(banded)
    st.dataframe(
        pd.DataFrame(worst_case_table(summary), columns=["Quantity", "Value"]),
        hide_index=True,
        width="stretch",
    )
    st.caption(CONVENTIONS)
    for note in summary.notes:
        st.info(note)

    _observations_panel(
        state.interpret_network(banded),
        title="Reading of this device",
        key="analyze_reading",
    )


def _render_analysis_chart(
    network: NetworkFile,
    specs: list[ParameterSpec],
    pairs: list[tuple[int, int]] | None,
    *,
    kind: str,
    as_loss: bool,
    unwrap: bool,
    height: int,
    width: float,
) -> None:
    """Draw the requested chart, reporting any refusal in place of it."""
    try:
        if kind == "Group delay":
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
            if kind == "Phase":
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

    _show_chart(figure, width, key=f"analyze_chart_{kind}")
    _download_png(printable, name=f"{network.label}_{kind.lower().replace(' ', '_')}.png")


# ------------------------------------------------------------- compare tab


def _compare_tab(networks: list[NetworkFile], height: int, width: float) -> None:
    """Overlay one parameter across files, with interpolation offered, not demanded."""
    if len(networks) < _MIN_FILES_TO_COMPARE:
        st.info("Load at least two files to compare them.")
        return

    labels = [network.label for network in networks]

    files, parameter, option = st.columns([2, 1, 1])
    with files:
        chosen = st.multiselect(
            "Files to compare (the first is the reference)",
            options=labels,
            default=labels[:2],
            key="compare_files",
        )
    if len(chosen) < _MIN_FILES_TO_COMPARE:
        st.info("Choose at least two files.")
        return

    selected = [networks[labels.index(label)] for label in chosen]

    with parameter:
        spec = _single_parameter_picker(selected[0], key="compare_param")
    if spec is None:
        return

    with option:
        st.write("")  # drop the checkbox to the baseline of the controls beside it
        interpolate = bool(
            st.checkbox(
                "Interpolate onto a shared axis",
                key="compare_interpolate",
                help="Off by default. The overlay never needs it. Turn it on only "
                "to obtain a numeric difference where the files do not share "
                "frequencies, accepting that the points between the measured "
                "ones are then computed rather than measured.",
            )
        )

    outcome = state.compare_networks(selected, spec, interpolate=interpolate)
    if outcome.error is not None:
        st.error(outcome.error)
        return

    comparison = outcome.comparison
    if comparison is None:  # pragma: no cover - guarded by outcome.error above
        return

    # The chart leads: it is the thing being read, and the statistics below
    # are what confirm what it shows.
    figure = interactive.comparison_figure(comparison, height=height)
    if comparison.overlap_hz is not None and not comparison.aligned:
        interactive.shaded_band(
            figure, comparison.overlap_hz[0] / 1e9, comparison.overlap_hz[1] / 1e9
        )
    _show_chart(figure, width, key="compare_chart")

    _compare_status(comparison, offer_interpolation=outcome.interpolation_would_help)

    _observations_panel(
        state.interpret_comparison(comparison),
        title="Reading of this comparison",
        key="compare_reading",
    )

    frame = comparison_to_dataframe(comparison)
    first, second = st.columns(2)
    with first:
        st.download_button(
            "Comparison table (CSV)",
            data=frame.to_csv(index=False, float_format="%.9g").encode("utf-8"),
            file_name=f"comparison_{spec.label}.csv",
            mime="text/csv",
            help="One row per frequency any file sampled, with empty cells where "
            "that file has no sample.",
        )
    with second:
        _download_png(
            plot_comparison(comparison),
            name=f"comparison_{spec.label}.png",
            label="Comparison chart (PNG)",
        )

    with st.expander("Table, with blanks where a file has no sample"):
        st.dataframe(frame.head(200), hide_index=True, width="stretch")


def _compare_status(comparison: Comparison, *, offer_interpolation: bool) -> None:
    """Say plainly what the comparison could and could not establish."""
    if comparison.aligned:
        st.info(f"Resampled: {comparison.method}")

    worst = comparison.worst_difference_db()
    rms = comparison.rms_difference_db()
    rows = [
        {
            "Against reference": label,
            "Worst deviation (dB)": "—" if worst[label] is None else round(worst[label] or 0.0, 3),
            "RMS deviation (dB)": "—" if rms[label] is None else round(rms[label] or 0.0, 3),
        }
        for label in worst
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    st.caption(
        f"The difference is defined at {comparison.defined_points} of "
        f"{len(comparison.frequency)} frequencies: only where both files have a "
        f"sample. Everywhere else it is blank, in the chart, the table and the export."
    )

    if offer_interpolation:
        st.warning(
            "These files share a frequency range but no sampled frequencies, so no "
            "difference between them is defined anywhere. The overlay above is "
            "unaffected. Tick **Interpolate onto a shared axis** to resample and "
            "obtain one."
        )


# -------------------------------------------------------------- export tab


def _export_tab(networks: list[NetworkFile]) -> None:
    """Offer the same exports the command line writes."""
    network = _select_network(networks, key="export_file")
    banded = _band_control(network, key="export_band")
    summary = state.summarize_network(banded)

    st.caption(
        "These are the same writers `si-tool report` uses, so a file downloaded "
        "here is identical to one produced from the terminal."
    )

    frame = network_to_dataframe(banded)
    payload = json.dumps(summary.to_dict(), indent=2)

    first, second, third = st.columns(3)
    with first:
        st.download_button(
            "S-parameters (CSV)",
            data=frame.to_csv(index=False, float_format="%.9g").encode("utf-8"),
            file_name=f"{banded.label}_sparameters.csv",
            mime="text/csv",
        )
    with second:
        st.download_button(
            "Summary (JSON)",
            data=payload.encode("utf-8"),
            file_name=f"{banded.label}_summary.json",
            mime="application/json",
        )
    with third:
        st.download_button(
            "Full report (ZIP)",
            data=_report_archive(banded),
            file_name=f"{banded.label}_report.zip",
            mime="application/zip",
        )

    st.subheader("Summary")
    st.json(summary.to_dict(), expanded=False)
    st.subheader("Data preview")
    st.dataframe(frame.head(20), hide_index=True, width="stretch")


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


def _page_header() -> None:
    """Offer a control that forces the page to redraw.

    Streamlit reruns the script on every click, so the page is normally
    current without being asked. The button exists for the case where it does
    not look current: it drops the cached file loads and reruns, which is the
    only state that survives a rerun on its own.

    Nothing describes the loaded files here. The sidebar already lists them
    with their port count and sweep, which is more than a caption could carry
    and in the place the files are chosen.
    """
    _, refresh = st.columns([5, 1])

    with refresh:
        if st.button(
            "Refresh",
            key="force_refresh",
            width="stretch",
            help="Reload the files from disk and redraw everything. Use it if "
            "the page looks stale.",
        ):
            st.cache_resource.clear()
            st.rerun()


def main() -> None:
    """Render the whole page."""
    st.set_page_config(page_title="Signal Integrity Toolkit", page_icon="〜", layout="wide")

    networks, height, width = _sidebar()

    if not networks:
        st.title("Signal Integrity Toolkit")
        st.markdown(
            "Analyse Touchstone files: S-parameters, return and insertion loss, "
            "group delay, mixed-mode conversion, and comparison between networks."
        )
        st.info("Choose an example dataset or upload a Touchstone file in the sidebar to begin.")
        st.caption(CONVENTIONS)
        return

    _page_header()

    analyze, compare, export = st.tabs(["Analyze", "Compare", "Export"])
    with analyze:
        _analyze_tab(networks, height, width)
    with compare:
        _compare_tab(networks, height, width)
    with export:
        _export_tab(networks)


main()
