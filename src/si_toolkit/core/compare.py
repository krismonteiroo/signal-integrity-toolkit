"""Comparing several networks, including ones swept over different ranges.

Two files measured over different bands, or with different step sizes, are a
normal thing to want to compare: a simulation against a measurement, a vendor
reference against your own build, an old sweep against a new one. This module
makes that possible without ever inventing data.

How it works
------------
**Overlaying never resamples.** Each trace keeps its own frequency axis and is
drawn exactly where it was sampled. Two files sharing no frequencies at all can
still be overlaid and read against each other, because nothing needs to line up
for that.

**A numeric difference is a different matter.** Subtracting one curve from
another requires both to have a value at the same frequency, and that cannot be
conjured. So the difference is reported on the union of the two axes and is
**blank** wherever it is not defined: outside the shared range, and at any
frequency where only one of the files has a sample. Blank is the honest answer.
A tool that fills those cells has guessed.

**Interpolation is an option, not a precondition.** Asking for it resamples
onto the coarsest shared axis, restricted to the overlapping range, and then
the difference exists across that range. It is never applied unless requested,
and the result records that it was used.

In practice the distinction matters more than it sounds. Two instruments
stepping 12.498 MHz and 40.600 MHz over the same band share *no* frequency
points at all, so the difference between them is blank everywhere until
somebody chooses to interpolate. The overlay, meanwhile, works perfectly.

What is still refused
---------------------
Networks normalized to different reference impedances. Those are not
commensurable quantities, however well their axes line up, and overlaying them
would be meaningless rather than merely imprecise.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Literal

import numpy as np
import skrf

from si_toolkit.core.models import (
    DEFAULT_GRID_RTOL,
    FloatArray,
    FrequencyGrid,
    NetworkFile,
)
from si_toolkit.core.sparam import ParameterTrace, trace
from si_toolkit.errors import AnalysisError, IncompatibleGridError

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Sequence

__all__ = [
    "AlignMode",
    "Comparison",
    "GridReport",
    "InterpolationCoords",
    "InterpolationKind",
    "check_grids",
    "compare",
    "magnitude_difference_db",
    "resample_to_common_grid",
    "union_grid",
]

AlignMode = Literal["none", "interpolate"]
InterpolationCoords = Literal["polar", "cart"]
InterpolationKind = Literal["linear", "quadratic", "cubic"]

_MIN_NETWORKS = 2
_MIN_TARGET_POINTS = 2


@dataclass(frozen=True)
class GridReport:
    """The outcome of comparing the frequency axes of several networks."""

    identical: bool
    overlap_hz: tuple[float, float] | None
    detail: str

    @property
    def comparable(self) -> bool:
        """Return whether the networks share any frequency range at all.

        Overlaying does not need this to be true; a numeric difference does.
        """
        return self.identical or self.overlap_hz is not None


def check_grids(networks: Sequence[NetworkFile], *, rtol: float = DEFAULT_GRID_RTOL) -> GridReport:
    """Report how the frequency axes of several networks relate.

    Parameters
    ----------
    networks
        Two or more networks.
    rtol
        Relative tolerance for treating two axes as the same.

    Returns
    -------
    GridReport
        Whether the axes are identical, what range they share, and a sentence
        describing it.

    Raises
    ------
    AnalysisError
        If fewer than two networks are given.
    """
    _require_several(networks)

    reference = networks[0]
    if all(network.frequency.matches(reference.frequency, rtol=rtol) for network in networks[1:]):
        return GridReport(
            identical=True,
            overlap_hz=(reference.frequency.start_hz, reference.frequency.stop_hz),
            detail=(
                f"all {len(networks)} networks share one axis: "
                f"{reference.frequency.start_hz / 1e9:g} to "
                f"{reference.frequency.stop_hz / 1e9:g} GHz, "
                f"{reference.frequency.n_points} points"
            ),
        )

    low = max(network.frequency.start_hz for network in networks)
    high = min(network.frequency.stop_hz for network in networks)
    spans = "; ".join(
        f"'{network.label}': {network.frequency.n_points} points, "
        f"{network.frequency.start_hz / 1e9:g} to {network.frequency.stop_hz / 1e9:g} GHz"
        for network in networks
    )

    if low > high:
        return GridReport(
            identical=False,
            overlap_hz=None,
            detail=(
                f"the networks do not overlap in frequency ({spans}), so they can be "
                f"overlaid but no difference between them is defined anywhere"
            ),
        )

    return GridReport(
        identical=False,
        overlap_hz=(low, high),
        detail=(
            f"the networks have different frequency axes ({spans}) and share only "
            f"{low / 1e9:g} to {high / 1e9:g} GHz"
        ),
    )


def union_grid(grids: Sequence[FrequencyGrid], *, rtol: float = DEFAULT_GRID_RTOL) -> FrequencyGrid:
    """Return every frequency any of the grids samples, each appearing once.

    Points closer together than ``rtol`` are treated as the same frequency, so
    two files nominally swept over the same points do not produce a doubled
    axis because of decimal rounding in the files.

    Parameters
    ----------
    grids
        The axes to merge.
    rtol
        Relative tolerance for treating two frequencies as equal.

    Returns
    -------
    FrequencyGrid
        The merged, strictly increasing axis.
    """
    merged = np.sort(np.concatenate([grid.hz for grid in grids]))
    if merged.size <= 1:
        return FrequencyGrid(merged)

    keep = np.empty(merged.size, dtype=bool)
    keep[0] = True
    keep[1:] = np.abs(np.diff(merged)) > rtol * np.maximum(np.abs(merged[1:]), 1.0)
    return FrequencyGrid(merged[keep])


def _sampled_on(
    target: FloatArray, grid: FloatArray, values: FloatArray, *, rtol: float
) -> FloatArray:
    """Place ``values`` onto ``target``, leaving NaN where the grid has no sample.

    This is the opposite of interpolation: a target frequency takes a value
    only if the source actually measured at that frequency. Everything else
    stays NaN, which is what makes "blank where it is not defined" true rather
    than aspirational.
    """
    placed = np.full(target.size, np.nan, dtype=np.float64)
    if grid.size == 0:
        return placed

    position = np.clip(np.searchsorted(grid, target), 0, grid.size - 1)
    for candidate in (position, np.clip(position - 1, 0, grid.size - 1)):
        matches = np.isclose(grid[candidate], target, rtol=rtol, atol=0.0)
        placed[matches] = values[candidate][matches]
    return placed


@dataclass(frozen=True, eq=False)
class Comparison:
    """Several networks' traces of one parameter, each on its own axis.

    Parameters
    ----------
    traces
        One trace per network, in the order given. The first is the reference
        that differences are measured against. They need not share an axis.
    aligned
        Whether interpolation was applied to put them on a common axis.
    method
        Description of the interpolation used, or ``None`` if there was none.
    overlap_hz
        The frequency range every network covers, or ``None`` if they do not
        all overlap.
    rtol
        Tolerance used when deciding two frequencies are the same point.
    """

    traces: list[ParameterTrace]
    aligned: bool = False
    method: str | None = None
    overlap_hz: tuple[float, float] | None = None
    rtol: float = DEFAULT_GRID_RTOL

    @property
    def reference(self) -> ParameterTrace:
        """Return the trace the others are compared against."""
        return self.traces[0]

    @property
    def labels(self) -> list[str]:
        """Return the network labels, in order."""
        return [item.network_label for item in self.traces]

    @cached_property
    def frequency(self) -> FrequencyGrid:
        """Return every frequency any of the traces samples.

        Tabular output is laid out on this axis, with blanks where a given
        file has no sample.
        """
        return union_grid([item.frequency for item in self.traces], rtol=self.rtol)

    @cached_property
    def magnitude_db(self) -> dict[str, FloatArray]:
        """Return each trace's magnitude on the union axis, NaN where unsampled."""
        target = self.frequency.hz
        return {
            item.network_label: _sampled_on(
                target, item.frequency.hz, item.magnitude_db, rtol=self.rtol
            )
            for item in self.traces
        }

    def difference_db(self) -> dict[str, FloatArray]:
        """Return each non-reference trace minus the reference, in dB.

        Returns
        -------
        dict[str, FloatArray]
            Keyed by network label, on the union frequency axis. An entry is
            ``NaN`` at every frequency where either the reference or the other
            trace has no sample, which includes everything outside the shared
            range. A positive value means that network has the larger
            magnitude there.
        """
        on_union = self.magnitude_db
        baseline = on_union[self.reference.network_label]
        return {
            item.network_label: np.asarray(
                on_union[item.network_label] - baseline, dtype=np.float64
            )
            for item in self.traces[1:]
        }

    @cached_property
    def defined_points(self) -> int:
        """Return how many frequencies the difference is actually defined at.

        Zero is a normal outcome, not a failure: two instruments stepping
        12.498 MHz and 40.600 MHz share no frequency points, so nothing can be
        subtracted until somebody opts into interpolation.
        """
        differences = self.difference_db()
        if not differences:
            return 0
        defined = np.ones(len(self.frequency), dtype=bool)
        for values in differences.values():
            defined &= np.isfinite(values)
        return int(np.count_nonzero(defined))

    @property
    def has_numeric_difference(self) -> bool:
        """Return whether any frequency admits a difference between all traces."""
        return self.defined_points > 0

    def worst_difference_db(self) -> dict[str, float | None]:
        """Return the largest absolute deviation from the reference, in dB.

        An entry is ``None`` when that trace shares no sampled frequency with
        the reference, rather than a number computed from nothing.
        """
        return {
            label: _largest_finite_magnitude(values)
            for label, values in self.difference_db().items()
        }

    def rms_difference_db(self) -> dict[str, float | None]:
        """Return the root-mean-square deviation over the frequencies it is defined at."""
        result: dict[str, float | None] = {}
        for label, values in self.difference_db().items():
            finite = values[np.isfinite(values)]
            result[label] = float(np.sqrt(np.mean(finite**2))) if finite.size else None
        return result

    def __len__(self) -> int:
        """Return the number of networks compared."""
        return len(self.traces)

    def __repr__(self) -> str:
        """Return a compact summary of what was compared and how."""
        how = f"interpolated ({self.method})" if self.aligned else "own axes"
        return (
            f"Comparison({self.reference.name} across {len(self)} networks, {how}, "
            f"difference defined at {self.defined_points} of {len(self.frequency)} points)"
        )


def _largest_finite_magnitude(values: FloatArray) -> float | None:
    """Return the largest absolute defined value, or ``None`` if none are defined."""
    finite = np.abs(values)[np.isfinite(values)]
    if finite.size == 0:
        return None
    return float(np.max(finite))


def compare(
    networks: Sequence[NetworkFile],
    m: int = 2,
    n: int = 1,
    *,
    align: AlignMode = "none",
    coords: InterpolationCoords = "polar",
    kind: InterpolationKind = "linear",
    rtol: float = DEFAULT_GRID_RTOL,
) -> Comparison:
    """Compare one S-parameter across several networks.

    Parameters
    ----------
    networks
        Two or more networks. The first is the reference.
    m, n
        One-based output and input port indices of the parameter to compare.
    align
        ``"none"``, the default, leaves every trace on the axis it was
        measured on and reports the difference only where both have samples.
        ``"interpolate"`` resamples onto the coarsest shared axis first.
    coords, kind
        Interpolation settings, used only when ``align`` is ``"interpolate"``.
    rtol
        Tolerance for treating two frequencies as the same point.

    Returns
    -------
    Comparison
        One trace per network. Always usable as an overlay; the numeric
        difference may be blank, in part or entirely.

    Raises
    ------
    AnalysisError
        If fewer than two networks are given, or their reference impedances
        differ.
    IncompatibleGridError
        Only when ``align="interpolate"`` is impossible, because the networks
        share no frequency range to interpolate onto.
    PortIndexError
        If the requested ports are outside any of the networks.
    """
    _require_several(networks)
    _require_same_reference_impedance(networks)

    report = check_grids(networks, rtol=rtol)

    if align == "interpolate" and not report.identical:
        resampled, _ = resample_to_common_grid(networks, coords=coords, kind=kind, rtol=rtol)
        return Comparison(
            traces=[trace(network, m, n) for network in resampled],
            aligned=True,
            method=f"{kind} in {coords} coordinates onto the coarsest shared axis",
            overlap_hz=report.overlap_hz,
            rtol=rtol,
        )

    return Comparison(
        traces=[trace(network, m, n) for network in networks],
        aligned=False,
        method=None,
        overlap_hz=report.overlap_hz,
        rtol=rtol,
    )


def resample_to_common_grid(
    networks: Sequence[NetworkFile],
    *,
    target: FrequencyGrid | None = None,
    coords: InterpolationCoords = "polar",
    kind: InterpolationKind = "linear",
    rtol: float = DEFAULT_GRID_RTOL,
) -> tuple[list[NetworkFile], FrequencyGrid]:
    """Put several networks onto one frequency axis by interpolation.

    Only ever called when a caller has asked for it. Three guarantees hold:
    the target never extends beyond the range the networks share, so nothing
    is extrapolated; the target is the *coarsest* input grid, so no network is
    upsampled past its own resolution; and a network already on the target is
    returned untouched, so it carries no interpolation error at all.

    Interpolating in polar coordinates, the default, follows the arc of a
    rotating phasor instead of cutting the chord across it, which on a long
    line is worth more than a decibel of magnitude.

    Parameters
    ----------
    networks
        Two or more networks.
    target
        Axis to resample onto. Defaults to the coarsest input grid, clipped to
        the shared range.
    coords
        ``"polar"`` interpolates magnitude and unwrapped phase; ``"cart"`` the
        real and imaginary parts.
    kind
        Interpolation order passed to scipy through scikit-rf.
    rtol
        Tolerance for deciding a network already sits on the target axis.

    Returns
    -------
    tuple[list[NetworkFile], FrequencyGrid]
        The resampled networks, in order, and the axis they now share.

    Raises
    ------
    IncompatibleGridError
        If the networks share no frequency range, or the target would require
        extrapolating one of them.
    AnalysisError
        If fewer than two networks are given, or too few points fall inside
        the shared range.
    """
    _require_several(networks)
    report = check_grids(networks, rtol=rtol)

    if report.overlap_hz is None:
        msg = (
            f"{report.detail}. Interpolation cannot bridge sweeps that share no "
            f"frequencies; overlay them instead."
        )
        raise IncompatibleGridError(msg)

    grid = target if target is not None else _coarsest_grid(networks, report.overlap_hz)
    _require_within_range(networks, grid)

    resampled = [
        network
        if network.frequency.matches(grid, rtol=rtol)
        else _interpolate(network, grid, coords=coords, kind=kind)
        for network in networks
    ]
    return resampled, grid


def _require_several(networks: Sequence[NetworkFile]) -> None:
    """Raise unless at least two networks were supplied."""
    if len(networks) < _MIN_NETWORKS:
        msg = f"comparison needs at least {_MIN_NETWORKS} networks, got {len(networks)}"
        raise AnalysisError(msg)


def _require_same_reference_impedance(networks: Sequence[NetworkFile]) -> None:
    """Raise if the networks are referenced to different port impedances.

    S-parameters only mean anything relative to a reference impedance. Two
    files normalized to 50 and 75 ohms describe incompatible quantities, and
    overlaying them would be meaningless rather than merely imprecise.
    """
    reference = networks[0].reference_impedance.flat[0]
    for network in networks[1:]:
        if not np.isclose(network.reference_impedance.flat[0], reference, rtol=1e-9):
            msg = (
                f"'{networks[0].label}' is referenced to {reference.real:g} ohm but "
                f"'{network.label}' to {network.reference_impedance.flat[0].real:g} ohm. "
                f"Renormalize one of them before comparing."
            )
            raise AnalysisError(msg)


def _coarsest_grid(
    networks: Sequence[NetworkFile], overlap_hz: tuple[float, float]
) -> FrequencyGrid:
    """Return the coarsest input axis, cropped to the shared frequency range."""
    low, high = overlap_hz
    coarsest = max(networks, key=lambda network: _median_step_hz(network.frequency))

    points = coarsest.frequency.hz
    cropped = points[(points >= low) & (points <= high)]

    if cropped.size < _MIN_TARGET_POINTS:
        msg = (
            f"the networks share only {low / 1e9:g} to {high / 1e9:g} GHz, which "
            f"contains {cropped.size} point(s) of the coarsest sweep "
            f"('{coarsest.label}'): too few to interpolate onto."
        )
        raise AnalysisError(msg)
    return FrequencyGrid(cropped)


def _median_step_hz(frequency: FrequencyGrid) -> float:
    """Return a representative frequency step, robust to one unusual gap."""
    if frequency.n_points < _MIN_TARGET_POINTS:
        return float("inf")
    return float(np.median(np.diff(frequency.hz)))


def _require_within_range(networks: Sequence[NetworkFile], grid: FrequencyGrid) -> None:
    """Raise if the target axis would require extrapolating any network."""
    for network in networks:
        source = network.frequency
        if grid.start_hz < source.start_hz or grid.stop_hz > source.stop_hz:
            msg = (
                f"the target axis spans {grid.start_hz / 1e9:g} to "
                f"{grid.stop_hz / 1e9:g} GHz but '{network.label}' only covers "
                f"{source.start_hz / 1e9:g} to {source.stop_hz / 1e9:g} GHz. "
                f"Resampling it would mean extrapolating, which is never done."
            )
            raise IncompatibleGridError(msg)


def _interpolate(
    network: NetworkFile,
    grid: FrequencyGrid,
    *,
    coords: InterpolationCoords,
    kind: InterpolationKind,
) -> NetworkFile:
    """Resample one network onto ``grid`` using scikit-rf."""
    target = skrf.Frequency.from_f(grid.hz, unit="hz")
    resampled = network.network.interpolate(target, coords=coords, kind=kind)
    return NetworkFile(network=resampled, path=network.path, label=network.label)


def magnitude_difference_db(reference: ParameterTrace, other: ParameterTrace) -> FloatArray:
    """Return ``other`` minus ``reference`` in dB, on the union of their axes.

    Parameters
    ----------
    reference, other
        Traces to subtract. They need not share an axis.

    Returns
    -------
    FloatArray
        The difference on the union axis, ``NaN`` at every frequency where
        either trace has no sample.
    """
    comparison = Comparison(traces=[reference, other])
    return comparison.difference_db()[other.network_label]
