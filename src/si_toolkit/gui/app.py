"""The Streamlit page.

Widgets and layout only. Every value shown comes from :mod:`si_toolkit.gui.state`,
which in turn calls the tested core, so there is no arithmetic and no error
interpretation in this file. If something here looks like a calculation, it
belongs in ``state`` instead.

Streamlit reruns this script top to bottom on every interaction, so loading is
cached and everything else is cheap. Nothing is stored between runs except the
widget values Streamlit keeps itself, which keeps the page stateless enough to
reason about.
"""

from __future__ import annotations

import io
import json
import zipfile
from typing import TYPE_CHECKING

import pandas as pd
import streamlit as st

from si_toolkit import __version__
from si_toolkit.errors import SIToolkitError
from si_toolkit.gui import state
from si_toolkit.report.exporters import network_to_dataframe, traces_to_dataframe
from si_toolkit.report.summary import worst_case_table
from si_toolkit.viz.plots import plot_comparison, plot_group_delay, plot_magnitude, plot_phase

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from matplotlib.figure import Figure

    from si_toolkit.core.models import NetworkFile
    from si_toolkit.parsing import ParameterSpec

CONVENTIONS = (
    "Return loss and insertion loss are **positive** for a passive device, so a "
    "larger return loss is a better match. Insertion loss includes mismatch "
    "loss, not only dissipation. Group delay is -(1/2π)·dφ/df. Frequencies are "
    "read in hertz whatever unit the file declares."
)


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


def _sidebar() -> list[NetworkFile]:
    """Render the file panel and return the networks the user selected."""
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
    return networks


# ------------------------------------------------------------- utilities


def _parameter_picker(
    network: NetworkFile, *, key: str, default: list[str] | None = None
) -> list[ParameterSpec]:
    """Let the user pick parameters, offering only ones this network has."""
    specs = state.available_parameters(network)
    by_label = {spec.label: spec for spec in specs}
    preset = [label for label in (default or ["S21"]) if label in by_label]

    chosen = st.multiselect(
        "Parameters",
        options=list(by_label),
        default=preset or list(by_label)[:1],
        key=key,
        help="Mixed-mode names such as Sdd21 convert the network automatically.",
    )
    return [by_label[label] for label in chosen]


def _pairing_control(network: NetworkFile, *, key: str) -> list[tuple[int, int]] | None:
    """Offer the differential pairing, defaulting to consecutive ports."""
    if network.n_ports % 2 != 0 or network.n_ports < 2:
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
        from si_toolkit.parsing import parse_pairs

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


def _figure_bytes(figure: Figure) -> bytes:
    """Render a figure to PNG bytes for a download button."""
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", bbox_inches="tight")
    return buffer.getvalue()


def _select_network(networks: list[NetworkFile], *, key: str) -> NetworkFile:
    """Let the user choose one of the loaded networks."""
    labels = [network.label for network in networks]
    chosen = st.selectbox("File", options=labels, key=key)
    return networks[labels.index(chosen)]


# ------------------------------------------------------------- analyse tab


def _analyze_tab(networks: list[NetworkFile]) -> None:
    """Show the headline numbers and the charts for one file."""
    left, right = st.columns([1, 2])

    with left:
        network = _select_network(networks, key="analyze_file")
        banded = _band_control(network, key="analyze_band")
        specs = _parameter_picker(banded, key="analyze_params", default=["S11", "S21"])
        pairs = _pairing_control(banded, key="analyze_pairs")
        kind = st.radio("Chart", options=["Magnitude", "Phase", "Group delay"], horizontal=True)
        as_loss = st.checkbox("Plot as positive loss") if kind == "Magnitude" else False
        unwrap = st.checkbox("Unwrap phase") if kind == "Phase" else False

    with right:
        summary = state.summarize_network(banded)
        st.subheader(f"{banded.label} — {banded.frequency.n_points} points")
        st.dataframe(
            pd.DataFrame(worst_case_table(summary), columns=["Quantity", "Value"]),
            hide_index=True,
            width="stretch",
        )
        st.caption(CONVENTIONS)
        for note in summary.notes:
            st.info(note)

    if not specs:
        st.info("Choose at least one parameter to plot.")
        return

    figure = _build_chart(banded, specs, pairs, kind=kind, as_loss=as_loss, unwrap=unwrap)
    if figure is not None:
        st.pyplot(figure)
        st.download_button(
            "Download this chart (PNG)",
            data=_figure_bytes(figure),
            file_name=f"{banded.label}_{kind.lower().replace(' ', '_')}.png",
            mime="image/png",
        )


def _build_chart(
    network: NetworkFile,
    specs: list[ParameterSpec],
    pairs: list[tuple[int, int]] | None,
    *,
    kind: str,
    as_loss: bool,
    unwrap: bool,
) -> Figure | None:
    """Build the requested chart, reporting any refusal in place of it."""
    try:
        if kind == "Group delay":
            results = []
            for spec in specs:
                result, reason = state.delay_outcome(network, spec)
                if reason is not None:
                    st.warning(f"**{spec.label}**: {reason}")
                else:
                    results.append(result)
            if not results:
                return None
            return plot_group_delay(
                [item for item in results if item is not None],
                title=f"Group delay — {network.label}",
            )

        traces = state.build_traces(network, specs, pairs=pairs)
        if kind == "Phase":
            return plot_phase(traces, title=f"Phase — {network.label}", unwrap=unwrap)
        return plot_magnitude(traces, title=f"Magnitude — {network.label}", as_loss=as_loss)
    except SIToolkitError as exc:
        st.error(str(exc))
        return None


# ------------------------------------------------------------- compare tab


def _compare_tab(networks: list[NetworkFile]) -> None:
    """Overlay one parameter across files, asking before resampling."""
    if len(networks) < 2:
        st.info("Load at least two files to compare them.")
        return

    labels = [network.label for network in networks]
    chosen = st.multiselect(
        "Files to compare (the first is the reference)",
        options=labels,
        default=labels[:2],
        key="compare_files",
    )
    if len(chosen) < 2:
        st.info("Choose at least two files.")
        return

    selected = [networks[labels.index(label)] for label in chosen]
    specs = _parameter_picker(selected[0], key="compare_param", default=["S21"])
    if not specs:
        return
    spec = specs[0]
    if len(specs) > 1:
        st.caption(f"Comparing {spec.label}; a comparison takes one parameter at a time.")

    interpolate = st.session_state.get("compare_interpolate", False)
    outcome = state.compare_networks(selected, spec, interpolate=interpolate)

    if outcome.needs_interpolation:
        st.warning(outcome.error)
        st.checkbox(
            "Resample onto the coarsest shared axis",
            key="compare_interpolate",
            help="Off by default on purpose. Interpolating invents the points "
            "between the ones that were measured, so it is something you ask "
            "for rather than something that happens quietly.",
        )
        return
    if outcome.error is not None:
        st.error(outcome.error)
        return

    comparison = outcome.comparison
    if comparison is None:  # pragma: no cover - guarded by outcome.error above
        return

    if comparison.interpolated:
        st.info(f"Resampled: {comparison.method}")

    worst = comparison.worst_difference_db()
    rms = comparison.rms_difference_db()
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Against reference": label,
                    "Worst deviation (dB)": round(worst[label], 3),
                    "RMS deviation (dB)": round(rms[label], 3),
                }
                for label in worst
            ]
        ),
        hide_index=True,
        width="stretch",
    )

    figure = plot_comparison(comparison)
    st.pyplot(figure)
    st.download_button(
        "Download this comparison (PNG)",
        data=_figure_bytes(figure),
        file_name=f"comparison_{spec.label}.png",
        mime="image/png",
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
        network, [spec for spec in state.available_parameters(network) if spec.m == spec.n][:4]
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
            _figure_bytes(plot_magnitude(reflections, title=f"Reflection — {network.label}")),
        )
        if network.n_ports > 1:
            transmissions = state.build_traces(
                network,
                [
                    spec
                    for spec in state.available_parameters(network)
                    if spec.n == 1 and spec.m != 1
                ],
            )
            archive.writestr(
                "transmission.png",
                _figure_bytes(
                    plot_magnitude(transmissions, title=f"Transmission — {network.label}")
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
    st.set_page_config(
        page_title="Signal Integrity Toolkit",
        page_icon="〜",
        layout="wide",
    )

    networks = _sidebar()

    if not networks:
        st.title("Signal Integrity Toolkit")
        st.markdown(
            "Analyse Touchstone files: S-parameters, return and insertion loss, "
            "group delay, mixed-mode conversion, and comparison between networks."
        )
        st.info("Choose an example dataset or upload a Touchstone file in the sidebar to begin.")
        st.caption(CONVENTIONS)
        return

    analyze, compare, export = st.tabs(["Analyze", "Compare", "Export"])
    with analyze:
        _analyze_tab(networks)
    with compare:
        _compare_tab(networks)
    with export:
        _export_tab(networks)


main()
