"""Reducing a network to the handful of numbers an engineer actually quotes.

A Touchstone file holds thousands of values. The questions asked of it are
almost always the same few: how bad is the worst match, how much loss is there
at the top of the band, is the delay flat, where exactly does it go wrong. This
module answers those and nothing else, in a form that serializes cleanly to
JSON.

Every worst case carries the frequency it happened at. A report saying "worst
return loss 8.3 dB" is half a result; "8.3 dB at 11.06 GHz" tells you where to
look.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

from si_toolkit.core.groupdelay import group_delay
from si_toolkit.core.sparam import DEFAULT_DB_FLOOR, insertion_loss_db, return_loss_db
from si_toolkit.errors import AnalysisError

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from si_toolkit.core.models import NetworkFile

__all__ = ["NetworkSummary", "PathSummary", "PortSummary", "summarize", "worst_case_table"]

_MAX_PORTS_TO_SUMMARIZE = 8


@dataclass(frozen=True)
class PortSummary:
    """The match at one port, reduced to its worst point."""

    port: int
    worst_return_loss_db: float
    worst_at_hz: float
    mean_return_loss_db: float

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view."""
        return {
            "port": self.port,
            "worst_return_loss_db": round(self.worst_return_loss_db, 4),
            "worst_at_hz": self.worst_at_hz,
            "worst_at_ghz": round(self.worst_at_hz / 1e9, 6),
            "mean_return_loss_db": round(self.mean_return_loss_db, 4),
        }


@dataclass(frozen=True)
class PathSummary:
    """One transmission path, reduced to its loss and its delay."""

    output: int
    input: int
    insertion_loss_at_stop_db: float
    worst_insertion_loss_db: float
    worst_at_hz: float
    mean_group_delay_s: float | None
    group_delay_ripple_s: float | None
    group_delay_note: str | None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view, with delays in picoseconds."""
        return {
            "parameter": f"S{self.output}{self.input}",
            "insertion_loss_at_stop_db": round(self.insertion_loss_at_stop_db, 4),
            "worst_insertion_loss_db": round(self.worst_insertion_loss_db, 4),
            "worst_at_hz": self.worst_at_hz,
            "worst_at_ghz": round(self.worst_at_hz / 1e9, 6),
            "mean_group_delay_ps": (
                None
                if self.mean_group_delay_s is None
                else round(self.mean_group_delay_s * 1e12, 4)
            ),
            "group_delay_ripple_ps": (
                None
                if self.group_delay_ripple_s is None
                else round(self.group_delay_ripple_s * 1e12, 4)
            ),
            "group_delay_note": self.group_delay_note,
        }


@dataclass(frozen=True)
class NetworkSummary:
    """Everything a one-page report on a single network needs."""

    label: str
    path: str
    n_ports: int
    n_points: int
    start_hz: float
    stop_hz: float
    uniform_sweep: bool
    reference_impedance_ohm: float
    ports: list[PortSummary] = field(default_factory=list)
    paths: list[PathSummary] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable view of the whole summary."""
        return {
            "label": self.label,
            "source_file": self.path,
            "ports": self.n_ports,
            "frequency": {
                "points": self.n_points,
                "start_hz": self.start_hz,
                "stop_hz": self.stop_hz,
                "start_ghz": round(self.start_hz / 1e9, 6),
                "stop_ghz": round(self.stop_hz / 1e9, 6),
                "uniform": self.uniform_sweep,
            },
            "reference_impedance_ohm": self.reference_impedance_ohm,
            "reflection": [port.to_dict() for port in self.ports],
            "transmission": [path.to_dict() for path in self.paths],
            "notes": self.notes,
            "conventions": {
                "return_loss_db": "-20*log10(|Smm|), positive for a passive device",
                "insertion_loss_db": (
                    "-20*log10(|Smn|), positive for a passive device; includes "
                    "mismatch loss as well as dissipation"
                ),
                "group_delay": "-(1/2pi) d(phase)/df, reported in picoseconds",
                "frequency": "hertz internally; GHz fields are a convenience",
            },
        }


def summarize(network: NetworkFile, *, max_ports: int = _MAX_PORTS_TO_SUMMARIZE) -> NetworkSummary:
    """Reduce a network to its headline numbers.

    Parameters
    ----------
    network
        The network to summarize.
    max_ports
        Guard against combinatorial blow-up on a large network: with N ports
        there are N reflection coefficients and N*(N-1) transmission paths, so
        a 16-port file would produce 240 path entries. Above this limit only
        the reflection coefficients and the paths driven from port 1 are
        reported, and a note says so.

    Returns
    -------
    NetworkSummary
        The reduced view, ready to serialize.
    """
    frequency = network.frequency
    notes: list[str] = []

    if not frequency.is_uniform:
        notes.append(
            "the frequency sweep is not uniformly spaced; group delay handles this "
            "correctly, but any future FFT-based analysis would not"
        )

    ports = [_summarize_port(network, port) for port in range(1, network.n_ports + 1)]

    if network.n_ports > max_ports:
        notes.append(
            f"the network has {network.n_ports} ports, so only the paths driven from "
            f"port 1 are reported; the full matrix is in the CSV export"
        )
        pairs = [(m, 1) for m in range(2, network.n_ports + 1)]
    else:
        pairs = [
            (m, n)
            for n in range(1, network.n_ports + 1)
            for m in range(1, network.n_ports + 1)
            if m != n
        ]

    return NetworkSummary(
        label=network.label,
        path=str(network.path),
        n_ports=network.n_ports,
        n_points=frequency.n_points,
        start_hz=frequency.start_hz,
        stop_hz=frequency.stop_hz,
        uniform_sweep=frequency.is_uniform,
        reference_impedance_ohm=float(network.reference_impedance.flat[0].real),
        ports=ports,
        paths=[_summarize_path(network, m, n) for m, n in pairs],
        notes=notes,
    )


def _summarize_port(network: NetworkFile, port: int) -> PortSummary:
    """Reduce one reflection coefficient to its worst and mean return loss."""
    values = return_loss_db(network, port)
    worst_index = int(np.argmin(values))  # worst match is the smallest return loss
    return PortSummary(
        port=port,
        worst_return_loss_db=float(values[worst_index]),
        worst_at_hz=float(network.frequency.hz[worst_index]),
        mean_return_loss_db=float(np.mean(values)),
    )


def _summarize_path(network: NetworkFile, m: int, n: int) -> PathSummary:
    """Reduce one transmission path to its loss and, where possible, its delay."""
    values = insertion_loss_db(network, output=m, input_port=n)
    worst_index = int(np.argmax(values))  # worst transmission is the largest loss

    mean_delay, ripple, note = _delay_or_reason(network, m, n)

    return PathSummary(
        output=m,
        input=n,
        insertion_loss_at_stop_db=float(values[-1]),
        worst_insertion_loss_db=float(values[worst_index]),
        worst_at_hz=float(network.frequency.hz[worst_index]),
        mean_group_delay_s=mean_delay,
        group_delay_ripple_s=ripple,
        group_delay_note=note,
    )


def _delay_or_reason(
    network: NetworkFile, m: int, n: int
) -> tuple[float | None, float | None, str | None]:
    """Return the group delay, or ``None`` with the reason it could not be computed.

    A summary should not fail because one path of one file has a sweep too
    coarse to resolve its phase. The reason is recorded in place of the number
    so the report says what happened instead of quietly omitting a row.
    """
    try:
        result = group_delay(network, m, n)
    except AnalysisError as exc:
        return (None, None, str(exc))
    return (result.mean_s, result.ripple_s, None)


def _format_return_loss(port: PortSummary) -> str:
    """Render a return loss, naming the dB floor instead of printing it.

    A port that does not reflect at all - exact in synthetic data, and produced
    by some solvers - gives an S-parameter of zero, which the dB floor turns
    into 300 dB. Printing that invites an engineer to read a real number where
    there is none, so the floor is reported as what it means. The JSON export
    keeps the numeric value, since a machine consumer can compare against the
    documented floor.
    """
    if port.worst_return_loss_db >= -DEFAULT_DB_FLOOR:
        return "no reflection at all (S-parameter is identically zero)"
    return f"{port.worst_return_loss_db:.2f} dB at {port.worst_at_hz / 1e9:.3f} GHz"


def worst_case_table(summary: NetworkSummary) -> list[tuple[str, str]]:
    """Return the summary as label and value pairs, for printing to a terminal.

    Returns
    -------
    list[tuple[str, str]]
        Rows of ``(name, formatted value)`` in the order they should be shown.
    """
    rows: list[tuple[str, str]] = [
        ("File", summary.path),
        ("Ports", str(summary.n_ports)),
        (
            "Sweep",
            f"{summary.start_hz / 1e9:g} to {summary.stop_hz / 1e9:g} GHz, "
            f"{summary.n_points} points"
            f"{'' if summary.uniform_sweep else ', non-uniform'}",
        ),
        ("Reference impedance", f"{summary.reference_impedance_ohm:g} ohm"),
    ]

    for port in summary.ports:
        rows.append(
            (
                f"Worst return loss, port {port.port}",
                _format_return_loss(port),
            )
        )

    for path in summary.paths:
        name = f"S{path.output}{path.input}"
        rows.append(
            (
                f"Insertion loss at {summary.stop_hz / 1e9:g} GHz, {name}",
                # Adding zero turns IEEE-754 negative zero into plain zero, so a
                # lossless line reports "0.000 dB" rather than "-0.000 dB".
                f"{round(path.insertion_loss_at_stop_db, 3) + 0.0:.3f} dB",
            )
        )
        if path.mean_group_delay_s is not None:
            ripple = (path.group_delay_ripple_s or 0.0) * 1e12
            rows.append(
                (
                    f"Group delay, {name}",
                    f"{path.mean_group_delay_s * 1e12:.3f} ps mean, {ripple:.3f} ps ripple",
                )
            )
        elif path.group_delay_note is not None:
            rows.append((f"Group delay, {name}", "not computed"))

    return rows
