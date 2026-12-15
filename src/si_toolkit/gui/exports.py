"""Building the files the page offers for download.

Pure functions from a network to bytes. Nothing here knows about Dash, which
is what lets every one of them be called from a test and the result opened,
parsed or compared.

These are the same writers ``si-tool report`` uses, so a file taken from the
browser is byte-for-byte a file produced from the terminal. That is the point
of the module existing rather than the page assembling exports itself.

Everything written here is in English whatever language the page is in. An
export is archive-facing: it gets mailed, committed and opened a year later
on somebody else's machine, and wording that changed with a browser setting
would be a defect rather than a courtesy. The page passes the default
language explicitly on this path for that reason.
"""

from __future__ import annotations

import base64
import io
import json
import zipfile
from typing import TYPE_CHECKING, Any

from si_toolkit.gui import state
from si_toolkit.report.exporters import (
    comparison_to_dataframe,
    network_to_dataframe,
    traces_to_dataframe,
)
from si_toolkit.viz.plots import (
    plot_comparison,
    plot_group_delay,
    plot_magnitude,
    plot_phase,
)

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from matplotlib.figure import Figure

    from si_toolkit.core.compare import Comparison
    from si_toolkit.core.models import NetworkFile
    from si_toolkit.parsing import ParameterSpec

__all__ = [
    "FLOAT_FORMAT",
    "as_download",
    "chart_png",
    "comparison_csv",
    "comparison_png",
    "report_zip",
    "sparameters_csv",
    "summary_json",
]

#: Nine significant figures: enough that a round trip through the CSV does
#: not move a dB value in its third decimal, without printing noise.
FLOAT_FORMAT = "%.9g"


def as_download(payload: bytes | str, filename: str) -> dict[str, Any]:
    """Return a payload in the shape ``dcc.Download`` expects.

    Built here rather than through ``dcc.send_bytes`` so the whole path is
    typed: the helper carries no annotations and makes every caller return
    ``Any``. The shape is the documented one - content, a file name, and
    whether the content is base64.
    """
    if isinstance(payload, bytes):
        return {
            "content": base64.b64encode(payload).decode("ascii"),
            "filename": filename,
            "base64": True,
        }
    return {"content": payload, "filename": filename, "base64": False}


def figure_bytes(figure: Figure) -> bytes:
    """Render a matplotlib figure to PNG bytes."""
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", bbox_inches="tight", dpi=150)
    return buffer.getvalue()


def chart_png(network: NetworkFile, specs: list[ParameterSpec], kind: str) -> bytes:
    """Return the chart on screen as a fixed image.

    Rendered through matplotlib rather than by exporting the Plotly figure:
    a file wants a printable image at a known size, and the two draw the same
    traces, so there is no second implementation of anything.
    """
    if kind == "groupdelay":
        results = []
        for spec in specs:
            result, _ = state.delay_outcome(network, spec)
            if result is not None:
                results.append(result)
        return figure_bytes(plot_group_delay(results, title=f"Group delay - {network.label}"))

    traces = state.build_traces(network, specs)
    if kind == "phase":
        return figure_bytes(plot_phase(traces, title=f"Phase - {network.label}"))
    return figure_bytes(plot_magnitude(traces, title=f"Magnitude - {network.label}"))


def sparameters_csv(network: NetworkFile) -> str:
    """Return every S-parameter of a network, one row per frequency."""
    return str(network_to_dataframe(network).to_csv(index=False, float_format=FLOAT_FORMAT))


def summary_json(network: NetworkFile) -> str:
    """Return the headline numbers, in the shape ``si-tool report`` writes."""
    return json.dumps(state.summarize_network(network).to_dict(), indent=2)


def report_zip(network: NetworkFile) -> bytes:
    """Return the whole report folder, in memory, as a zip.

    The same contents ``si-tool report`` writes to disk: the summary, the
    full S-parameter table, and a figure for the reflections and one for the
    transmissions. A one-port has no transmissions and gets neither.
    """
    summary = state.summarize_network(network)
    reflections = state.build_traces(
        network,
        [spec for spec in state.available_parameters(network) if spec.m == spec.n][:4],
    )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("summary.json", json.dumps(summary.to_dict(), indent=2))
        archive.writestr("sparameters.csv", sparameters_csv(network))
        archive.writestr(
            "reflection.png",
            figure_bytes(plot_magnitude(reflections, title=f"Reflection - {network.label}")),
        )

        if network.n_ports > 1:
            driven = [
                spec
                for spec in state.available_parameters(network)
                if spec.n == 1 and spec.m != 1 and spec.mode is None
            ]
            transmissions = state.build_traces(network, driven)
            archive.writestr(
                "transmission.png",
                figure_bytes(
                    plot_magnitude(transmissions, title=f"Transmission - {network.label}")
                ),
            )
            archive.writestr(
                "sparameters_selected.csv",
                traces_to_dataframe(transmissions).to_csv(index=False, float_format=FLOAT_FORMAT),
            )
    return buffer.getvalue()


def comparison_csv(comparison: Comparison) -> str:
    """Return a comparison as a table.

    One row per frequency any file sampled, with empty cells where a file has
    no sample there. The blanks are the message: they are exactly where no
    comparison exists.
    """
    return str(comparison_to_dataframe(comparison).to_csv(index=False, float_format=FLOAT_FORMAT))


def comparison_png(comparison: Comparison) -> bytes:
    """Return a comparison as a fixed image: the overlay and the difference."""
    return figure_bytes(plot_comparison(comparison))
