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
from si_toolkit.core.sparam import (
    DEFAULT_DB_FLOOR,
    insertion_loss_db,
    magnitude_db,
    return_loss_db,
)
from si_toolkit.errors import AnalysisError
from si_toolkit.i18n import DEFAULT_LANGUAGE, Language, translate

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from si_toolkit.core.models import NetworkFile

__all__ = ["NetworkSummary", "PathSummary", "PortSummary", "summarize", "worst_case_table"]

_MAX_PORTS_TO_SUMMARIZE = 8

_WEAK_TRANSMISSION_DB = -20.0
"""Below this magnitude a transmission path is treated as carrying no signal.

Phase, and therefore group delay, is meaningless where the magnitude is down in
the noise. Twenty dB of transmission loss is a generous threshold: it keeps
every point an engineer would actually read off the plot and excludes only the
nulls.
"""

_RIPPLE_DOMINANCE = 2.0
"""How much larger the full ripple must be than the strong-signal ripple to warn."""

_MIN_POINTS_FOR_RIPPLE = 2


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
    group_delay_ripple_strong_s: float | None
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
            "group_delay_ripple_strong_signal_ps": (
                None
                if self.group_delay_ripple_strong_s is None
                else round(self.group_delay_ripple_strong_s * 1e12, 4)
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


def summarize(
    network: NetworkFile,
    *,
    max_ports: int = _MAX_PORTS_TO_SUMMARIZE,
    language: Language = DEFAULT_LANGUAGE,
) -> NetworkSummary:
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
    language
        Which language to write the notes in. It reaches nothing else:
        every other field is a number or a parameter name. Leave it at the
        default for anything written to a file, so an export does not
        change its wording with a browser setting.

    Returns
    -------
    NetworkSummary
        The reduced view, ready to serialize.
    """
    frequency = network.frequency
    notes: list[str] = []

    if not frequency.is_uniform:
        notes.append(translate("summary.note_non_uniform", language))

    ports = [_summarize_port(network, port) for port in range(1, network.n_ports + 1)]

    if network.n_ports > max_ports:
        notes.append(translate("summary.note_many_ports", language, ports=network.n_ports))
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

    delay = _delay_or_reason(network, m, n)

    return PathSummary(
        output=m,
        input=n,
        insertion_loss_at_stop_db=float(values[-1]),
        worst_insertion_loss_db=float(values[worst_index]),
        worst_at_hz=float(network.frequency.hz[worst_index]),
        mean_group_delay_s=delay.mean_s,
        group_delay_ripple_s=delay.ripple_s,
        group_delay_ripple_strong_s=delay.ripple_strong_s,
        group_delay_note=delay.note,
    )


@dataclass(frozen=True)
class _DelaySummary:
    """Group delay reduced for reporting, or the reason it is unavailable."""

    mean_s: float | None = None
    ripple_s: float | None = None
    ripple_strong_s: float | None = None
    note: str | None = None


def _delay_or_reason(network: NetworkFile, m: int, n: int) -> _DelaySummary:
    """Return the group delay, or the reason it could not be computed.

    A summary should not fail because one path of one file has a sweep too
    coarse to resolve its phase, so the reason is recorded in place of the
    number and the report says what happened.

    Where the path has deep transmission nulls, the ripple over the whole sweep
    is also qualified. Group delay is derived from phase, and phase carries no
    information where there is no signal: at a null the delay swings by
    nanoseconds and can even come out negative. Those points are not removed
    from the reported figure, because quietly dropping data is how a tool
    becomes untrustworthy. Instead the ripple over the points with real signal
    is computed alongside it, and a note names both.
    """
    try:
        result = group_delay(network, m, n)
    except AnalysisError as exc:
        return _DelaySummary(note=str(exc))

    magnitude = magnitude_db(network.s(m, n))
    strong = magnitude > _WEAK_TRANSMISSION_DB

    if int(np.count_nonzero(strong)) < _MIN_POINTS_FOR_RIPPLE or bool(np.all(strong)):
        return _DelaySummary(mean_s=result.mean_s, ripple_s=result.ripple_s)

    strong_delays = result.seconds[strong]
    ripple_strong = float(np.max(strong_delays) - np.min(strong_delays))

    note = None
    if result.ripple_s > _RIPPLE_DOMINANCE * ripple_strong:
        weak_count = int(np.count_nonzero(~strong))
        note = (
            f"the {result.ripple_s * 1e12:.0f} ps of ripple is dominated by "
            f"{weak_count} point(s) where |S{m}{n}| falls below "
            f"{_WEAK_TRANSMISSION_DB:.0f} dB, at which phase carries no usable "
            f"information and the delay derived from it is meaningless. Over the "
            f"{int(np.count_nonzero(strong))} point(s) with real signal the ripple is "
            f"{ripple_strong * 1e12:.0f} ps."
        )

    return _DelaySummary(
        mean_s=result.mean_s,
        ripple_s=result.ripple_s,
        ripple_strong_s=ripple_strong,
        note=note,
    )


def _format_return_loss(port: PortSummary, language: Language) -> str:
    """Render a return loss, naming the dB floor instead of printing it.

    A port that does not reflect at all - exact in synthetic data, and produced
    by some solvers - gives an S-parameter of zero, which the dB floor turns
    into 300 dB. Printing that invites an engineer to read a real number where
    there is none, so the floor is reported as what it means. The JSON export
    keeps the numeric value, since a machine consumer can compare against the
    documented floor.
    """
    if port.worst_return_loss_db >= -DEFAULT_DB_FLOOR:
        return translate("summary.no_reflection", language)
    return translate(
        "summary.return_loss_value",
        language,
        value=f"{port.worst_return_loss_db:.2f}",
        at_ghz=f"{port.worst_at_hz / 1e9:.3f}",
    )


def worst_case_table(
    summary: NetworkSummary, *, language: Language = DEFAULT_LANGUAGE
) -> list[tuple[str, str]]:
    """Return the summary as label and value pairs, for printing or display.

    Parameters
    ----------
    summary
        The summary to lay out.
    language
        Which language to label the rows in. The values are numbers and
        parameter names, so only the labels and the two sentences among them
        actually move.

    Returns
    -------
    list[tuple[str, str]]
        Rows of ``(name, formatted value)`` in the order they should be shown.
    """
    rows: list[tuple[str, str]] = [
        (translate("summary.file", language), summary.path),
        (translate("summary.ports", language), str(summary.n_ports)),
        (
            translate("summary.sweep", language),
            translate(
                "summary.sweep_value",
                language,
                start=f"{summary.start_hz / 1e9:g}",
                stop=f"{summary.stop_hz / 1e9:g}",
                points=summary.n_points,
                qualifier=(
                    ""
                    if summary.uniform_sweep
                    else translate("summary.sweep_non_uniform", language)
                ),
            ),
        ),
        (
            translate("summary.reference_impedance", language),
            translate("summary.ohm", language, value=f"{summary.reference_impedance_ohm:g}"),
        ),
    ]

    for port in summary.ports:
        rows.append(
            (
                translate("summary.worst_return_loss", language, port=port.port),
                _format_return_loss(port, language),
            )
        )

    for path in summary.paths:
        name = f"S{path.output}{path.input}"
        rows.append(
            (
                translate(
                    "summary.insertion_loss_at",
                    language,
                    stop_ghz=f"{summary.stop_hz / 1e9:g}",
                    name=name,
                ),
                # Adding zero turns IEEE-754 negative zero into plain zero, so a
                # lossless line reports "0.000 dB" rather than "-0.000 dB".
                f"{round(path.insertion_loss_at_stop_db, 3) + 0.0:.3f} dB",
            )
        )
        label = translate("summary.group_delay", language, name=name)
        if path.mean_group_delay_s is not None:
            ripple = (path.group_delay_ripple_s or 0.0) * 1e12
            mean_ps = round(path.mean_group_delay_s * 1e12, 3) + 0.0  # kill negative zero
            text = translate(
                "summary.delay_value", language, mean=f"{mean_ps:.3f}", ripple=f"{ripple:.3f}"
            )
            if path.group_delay_note is not None and path.group_delay_ripple_strong_s is not None:
                text += translate(
                    "summary.delay_strong",
                    language,
                    ripple=f"{path.group_delay_ripple_strong_s * 1e12:.0f}",
                    name=name,
                    threshold=f"{_WEAK_TRANSMISSION_DB:.0f}",
                )
            rows.append((label, text))
        elif path.group_delay_note is not None:
            rows.append((label, translate("summary.not_computed", language)))

    return rows
