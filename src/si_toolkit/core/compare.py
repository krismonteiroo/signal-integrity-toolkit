"""Comparing several networks on a common frequency axis.

The rule this module exists to enforce: **networks swept over different
frequency grids are never silently resampled.** Comparing a simulation stepped
every 50 MHz against a measurement stepped every 40.6 MHz is a routine thing to
want, and a toolkit that quietly interpolates one onto the other produces a
plot that looks authoritative and hides the fact that most of its points were
invented. Here the mismatch is an error, and interpolation is something the
caller asks for in so many words.

When interpolation is requested
-------------------------------
Three guarantees:

**Never extrapolate.** The target axis is restricted to the frequency range the
networks actually share. If they do not overlap at all, no amount of
interpolation can make them comparable and the attempt fails.

**Never invent resolution.** The target is the *coarsest* of the input grids,
not the finest. Resampling a 200-point sweep onto a 2000-point axis produces a
curve that appears to resolve detail that was never measured. A network whose
grid already matches the target is passed through untouched, so the coarsest
network, usually the one setting the limit, carries no interpolation error at
all.

**Interpolate in polar coordinates.** An S-parameter on a long line rotates in
phase much faster than its magnitude changes. Interpolating the real and
imaginary parts linearly cuts the chord across that rotation and
systematically under-estimates the magnitude, by about 1 - cos(dphi/2) per
step. Interpolating magnitude and unwrapped phase separately follows the arc
instead. Both are available; polar is the default, and the test suite measures
the difference between them on a known line rather than asserting it.

Interpolation is still an approximation. On a resonant structure, where the
response moves significantly between adjacent points, no interpolation scheme
recovers what was not sampled.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import numpy as np
import skrf

from si_toolkit.core.models import (
    DEFAULT_GRID_RTOL,
    FloatArray,
    FrequencyGrid,
    NetworkFile,
)
from si_toolkit.core.sparam import ParameterTrace, magnitude_db, trace
from si_toolkit.errors import AnalysisError, IncompatibleGridError

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Sequence

__all__ = [
    "Comparison",
    "GridReport",
    "InterpolationCoords",
    "InterpolationKind",
    "check_grids",
    "compare",
    "magnitude_difference_db",
    "resample_to_common_grid",
]

InterpolationCoords = Literal["polar", "cart"]
InterpolationKind = Literal["linear", "quadratic", "cubic"]

_MIN_NETWORKS = 2
_MIN_TARGET_POINTS = 2


@dataclass(frozen=True)
class GridReport:
    """The outcome of comparing the frequency axes of several networks.

    Parameters
    ----------
    identical
        Whether every network shares one frequency axis within tolerance, so
        they can be compared with no resampling at all.
    overlap_hz
        The frequency range common to every network, or ``None`` if they do
        not all overlap.
    detail
        A sentence describing the situation, suitable for an error message or
        a report.
    """

    identical: bool
    overlap_hz: tuple[float, float] | None
    detail: str

    @property
    def comparable(self) -> bool:
        """Return whether a comparison is possible at all, with or without resampling."""
        return self.identical or self.overlap_hz is not None


def check_grids(networks: Sequence[NetworkFile], *, rtol: float = DEFAULT_GRID_RTOL) -> GridReport:
    """Report whether several networks share a frequency axis.

    Parameters
    ----------
    networks
        Two or more networks.
    rtol
        Relative tolerance for treating two axes as the same.

    Returns
    -------
    GridReport
        Whether the axes are identical, what they have in common, and why.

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
    if low > high:
        return GridReport(
            identical=False,
            overlap_hz=None,
            detail=(
                "the networks do not overlap in frequency: "
                + ", ".join(
                    f"'{network.label}' covers {network.frequency.start_hz / 1e9:g} to "
                    f"{network.frequency.stop_hz / 1e9:g} GHz"
                    for network in networks
                )
            ),
        )

    return GridReport(
        identical=False,
        overlap_hz=(low, high),
        detail=(
            "the networks have different frequency axes ("
            + "; ".join(
                f"'{network.label}': {network.frequency.n_points} points, "
                f"{network.frequency.start_hz / 1e9:g} to "
                f"{network.frequency.stop_hz / 1e9:g} GHz"
                for network in networks
            )
            + f") and overlap only between {low / 1e9:g} and {high / 1e9:g} GHz"
        ),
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

    Parameters
    ----------
    networks
        Two or more networks.
    target
        Axis to resample onto. When omitted, the coarsest input grid is used,
        restricted to the range the networks share.
    coords
        ``"polar"`` interpolates magnitude and unwrapped phase; ``"cart"``
        interpolates the real and imaginary parts. See the module docstring.
    kind
        Interpolation order passed to scipy through scikit-rf.
    rtol
        Tolerance for deciding a network already sits on the target axis, in
        which case it is returned untouched.

    Returns
    -------
    tuple[list[NetworkFile], FrequencyGrid]
        The resampled networks, in the order given, and the axis they now
        share.

    Raises
    ------
    IncompatibleGridError
        If the networks do not overlap, or the target axis falls outside the
        range of some network, which would require extrapolation.
    AnalysisError
        If fewer than two networks are given, or the overlap contains too few
        points to interpolate onto.
    """
    _require_several(networks)
    report = check_grids(networks, rtol=rtol)

    if report.overlap_hz is None:
        raise IncompatibleGridError(report.detail)

    grid = target if target is not None else _coarsest_grid(networks, report.overlap_hz)
    _require_within_range(networks, grid)

    resampled = [
        network
        if network.frequency.matches(grid, rtol=rtol)
        else _interpolate(network, grid, coords=coords, kind=kind)
        for network in networks
    ]
    return resampled, grid


@dataclass(frozen=True, eq=False)
class Comparison:
    """Several networks' traces of one S-parameter on a shared axis.

    Parameters
    ----------
    traces
        One trace per network, in the order given. The first is the reference
        that differences are measured against.
    frequency
        The axis every trace sits on.
    interpolated
        Whether any trace had to be resampled to get here.
    method
        A description of the interpolation used, or ``None`` if there was none.
    """

    traces: list[ParameterTrace]
    frequency: FrequencyGrid
    interpolated: bool
    method: str | None

    @property
    def reference(self) -> ParameterTrace:
        """Return the trace the others are compared against."""
        return self.traces[0]

    @property
    def labels(self) -> list[str]:
        """Return the network labels, in order."""
        return [item.network_label for item in self.traces]

    def difference_db(self) -> dict[str, FloatArray]:
        """Return each non-reference trace minus the reference, in dB.

        Returns
        -------
        dict[str, FloatArray]
            Keyed by network label. A positive value means that network has
            the larger magnitude at that frequency.
        """
        baseline = self.reference.magnitude_db
        return {
            item.network_label: np.asarray(item.magnitude_db - baseline, dtype=np.float64)
            for item in self.traces[1:]
        }

    def worst_difference_db(self) -> dict[str, float]:
        """Return the largest absolute deviation from the reference, in dB."""
        return {
            label: float(np.max(np.abs(values))) for label, values in self.difference_db().items()
        }

    def rms_difference_db(self) -> dict[str, float]:
        """Return the root-mean-square deviation from the reference, in dB.

        Less sensitive than the worst case to a single bad point, which makes
        it the better number for judging overall agreement.
        """
        return {
            label: float(np.sqrt(np.mean(values**2)))
            for label, values in self.difference_db().items()
        }

    def __len__(self) -> int:
        """Return the number of networks compared."""
        return len(self.traces)

    def __repr__(self) -> str:
        """Return a compact summary of what was compared and how."""
        how = f"interpolated ({self.method})" if self.interpolated else "same axis"
        return (
            f"Comparison({self.reference.name} across {len(self)} networks, "
            f"{len(self.frequency)} points, {how})"
        )


def compare(
    networks: Sequence[NetworkFile],
    m: int = 2,
    n: int = 1,
    *,
    interpolate: bool = False,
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
    interpolate
        Whether to resample onto a common axis when the grids differ. Left
        ``False``, a mismatch is an error.
    coords, kind
        Interpolation settings, used only when ``interpolate`` is ``True``.
    rtol
        Tolerance for treating two axes as the same.

    Returns
    -------
    Comparison
        One trace per network on a shared axis.

    Raises
    ------
    IncompatibleGridError
        If the axes differ and ``interpolate`` is ``False``, or if the
        networks do not overlap in frequency at all.
    AnalysisError
        If fewer than two networks are given, or their reference impedances
        differ, which would make the S-parameters incommensurable.
    PortIndexError
        If the requested ports are outside any of the networks.
    """
    _require_several(networks)
    _require_same_reference_impedance(networks)

    report = check_grids(networks, rtol=rtol)
    if report.identical:
        return Comparison(
            traces=[trace(network, m, n) for network in networks],
            frequency=networks[0].frequency,
            interpolated=False,
            method=None,
        )

    if not interpolate:
        msg = (
            f"{report.detail}. Interpolating would invent most of the points, so it is "
            f"not done implicitly: pass interpolate=True (or --interpolate on the "
            f"command line) to resample onto the coarsest shared axis."
        )
        raise IncompatibleGridError(msg)

    resampled, grid = resample_to_common_grid(networks, coords=coords, kind=kind, rtol=rtol)
    return Comparison(
        traces=[trace(network, m, n) for network in resampled],
        frequency=grid,
        interpolated=True,
        method=f"{kind} in {coords} coordinates onto the coarsest shared axis",
    )


def _require_several(networks: Sequence[NetworkFile]) -> None:
    """Raise unless at least two networks were supplied."""
    if len(networks) < _MIN_NETWORKS:
        msg = f"comparison needs at least {_MIN_NETWORKS} networks, got {len(networks)}"
        raise AnalysisError(msg)


def _require_same_reference_impedance(networks: Sequence[NetworkFile]) -> None:
    """Raise if the networks are referenced to different port impedances.

    S-parameters only mean anything relative to a reference impedance. Two
    files normalized to 50 and 75 ohms describe incompatible quantities, and
    overlaying them would be meaningless however well their axes line up.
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
    """Return the coarsest input axis, cropped to the shared frequency range.

    Choosing the coarsest grid means no network is ever upsampled past its own
    resolution, and the network that supplied the grid needs no interpolation.
    """
    low, high = overlap_hz
    coarsest = max(networks, key=lambda network: _median_step_hz(network.frequency))

    points = coarsest.frequency.hz
    cropped = points[(points >= low) & (points <= high)]

    if cropped.size < _MIN_TARGET_POINTS:
        msg = (
            f"the networks overlap only between {low / 1e9:g} and {high / 1e9:g} GHz, "
            f"which contains {cropped.size} point(s) of the coarsest sweep "
            f"('{coarsest.label}'): too few to compare."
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
    """Return ``other`` minus ``reference``, in dB, point by point.

    Parameters
    ----------
    reference, other
        Traces that must already sit on the same frequency axis.

    Returns
    -------
    FloatArray
        The difference in dB.

    Raises
    ------
    IncompatibleGridError
        If the two traces are not on the same axis.
    """
    if not reference.frequency.matches(other.frequency):
        msg = (
            f"'{reference.network_label}' and '{other.network_label}' are not on the "
            f"same frequency axis; resample them first"
        )
        raise IncompatibleGridError(msg)
    return np.asarray(magnitude_db(other.values) - magnitude_db(reference.values), dtype=np.float64)
