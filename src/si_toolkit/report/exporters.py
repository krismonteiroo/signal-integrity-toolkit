"""Writing results out as CSV, JSON and complete report folders.

The CSV layout is tall-and-wide rather than tidy: one row per frequency, one
group of columns per trace. That is what opens cleanly in a spreadsheet and
what a colleague expects when told "here is the data", which matters more here
than normalized form. Each trace contributes four columns, because which one is
wanted depends on the question: magnitude in dB for a plot, real and imaginary
for further computation, phase for a delay.

JSON holds the summary rather than the raw sweep. A JSON file with 400 points
times 16 parameters is not something anyone reads, and the CSV already carries
it. The JSON answers "how did this part do" and records the sign conventions
alongside the numbers, so a value can never be read under the wrong one.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from si_toolkit.core.sparam import trace
from si_toolkit.errors import AnalysisError
from si_toolkit.report.summary import NetworkSummary, summarize

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Sequence

    from si_toolkit.core.compare import Comparison
    from si_toolkit.core.models import NetworkFile
    from si_toolkit.core.sparam import ParameterTrace

__all__ = [
    "comparison_to_dataframe",
    "network_to_dataframe",
    "traces_to_dataframe",
    "write_csv",
    "write_json",
    "write_summary_json",
]


def traces_to_dataframe(traces: Sequence[ParameterTrace]) -> pd.DataFrame:
    """Lay several traces out as a table, one row per frequency.

    Parameters
    ----------
    traces
        Traces to export. They must all share one frequency axis, since a
        single table has one frequency column.

    Returns
    -------
    pandas.DataFrame
        Columns are ``frequency_hz``, ``frequency_ghz``, then four per trace:
        ``<name>_db``, ``<name>_deg``, ``<name>_re`` and ``<name>_im``. Trace
        names are prefixed with the network label when more than one network is
        present, so an export comparing two files has unambiguous columns.

    Raises
    ------
    AnalysisError
        If no traces are given, or if they do not share a frequency axis.
    """
    if not traces:
        msg = "nothing to export: no traces were given"
        raise AnalysisError(msg)

    reference = traces[0].frequency
    for item in traces[1:]:
        if not item.frequency.matches(reference):
            msg = (
                f"'{item.network_label}' is not on the same frequency axis as "
                f"'{traces[0].network_label}'; resample before exporting them together"
            )
            raise AnalysisError(msg)

    labels = {item.network_label for item in traces}
    columns: dict[str, Any] = {
        "frequency_hz": reference.hz,
        "frequency_ghz": reference.ghz,
    }

    for item in traces:
        stem = item.name if len(labels) == 1 else f"{item.network_label}_{item.name}"
        columns[f"{stem}_db"] = item.magnitude_db
        columns[f"{stem}_deg"] = item.phase_deg
        columns[f"{stem}_re"] = np.real(item.values)
        columns[f"{stem}_im"] = np.imag(item.values)

    return pd.DataFrame(columns)


def network_to_dataframe(network: NetworkFile) -> pd.DataFrame:
    """Lay out every S-parameter of one network, one row per frequency.

    Parameters
    ----------
    network
        The network to export in full.

    Returns
    -------
    pandas.DataFrame
        All ``n_ports ** 2`` parameters, ordered by input port then output
        port, which is the order a Touchstone file lists them in.
    """
    traces = [
        trace(network, m, n)
        for n in range(1, network.n_ports + 1)
        for m in range(1, network.n_ports + 1)
    ]
    return traces_to_dataframe(traces)


def comparison_to_dataframe(comparison: Comparison) -> pd.DataFrame:
    """Lay a comparison out on the union of every file's frequency axis.

    One row per frequency that *any* of the files sampled, one magnitude
    column per file, and one difference column per non-reference file. A cell
    is **empty** wherever that file has no sample at that frequency, and the
    difference columns are empty wherever either side is.

    Empty is the point. Forward-filling, zero-filling or silently dropping the
    rows would each produce a table that reads as though the files had been
    measured together. They were not, and the gaps say so.

    Parameters
    ----------
    comparison
        The result of :func:`si_toolkit.core.compare.compare`.

    Returns
    -------
    pandas.DataFrame
        Columns are ``frequency_hz``, ``frequency_ghz``, then ``<label>_db``
        per file, then ``<label>_minus_<reference>_db`` per comparison.
        Written to CSV, the empty cells come out as empty fields.
    """
    frequency = comparison.frequency
    columns: dict[str, Any] = {
        "frequency_hz": frequency.hz,
        "frequency_ghz": frequency.ghz,
    }

    for label, values in comparison.magnitude_db.items():
        columns[f"{label}_db"] = values

    reference = comparison.reference.network_label
    for label, values in comparison.difference_db().items():
        columns[f"{label}_minus_{reference}_db"] = values

    return pd.DataFrame(columns)


def write_csv(frame: pd.DataFrame, path: str | Path, *, float_format: str = "%.9g") -> Path:
    """Write a dataframe to CSV, creating the parent directory if needed.

    Parameters
    ----------
    frame
        The table to write.
    path
        Destination path.
    float_format
        Printf-style format for floating-point values. The default keeps nine
        significant digits, enough that a round trip through the file does not
        move a dB value in its fourth decimal, without filling the file with
        meaningless precision.

    Returns
    -------
    Path
        The path written.
    """
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(destination, index=False, float_format=float_format)
    return destination


def write_json(payload: dict[str, Any], path: str | Path) -> Path:
    """Write a dictionary to a UTF-8 JSON file, creating directories as needed.

    Parameters
    ----------
    payload
        A JSON-serializable mapping.
    path
        Destination path.

    Returns
    -------
    Path
        The path written.

    Raises
    ------
    TypeError
        If the payload contains something not serializable. NumPy scalars are
        converted; anything else is a programming error worth surfacing rather
        than coercing to a string.
    """
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, default=_json_default, ensure_ascii=False)
    destination.write_text(text + "\n", encoding="utf-8")
    return destination


def write_summary_json(network: NetworkFile, path: str | Path) -> tuple[Path, NetworkSummary]:
    """Summarize a network and write the result as JSON.

    Parameters
    ----------
    network
        The network to summarize.
    path
        Destination path.

    Returns
    -------
    tuple[Path, NetworkSummary]
        The path written and the summary that was written to it.
    """
    summary = summarize(network)
    return (write_json(summary.to_dict(), path), summary)


def _json_default(value: object) -> Any:
    """Convert NumPy scalars and arrays that ``json`` cannot encode by itself."""
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    msg = f"object of type {type(value).__name__} is not JSON serializable"
    raise TypeError(msg)
