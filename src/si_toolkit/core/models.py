"""Domain models shared by every analysis in the toolkit.

Two conventions are fixed here and relied upon everywhere else:

Frequencies are always stored in **hertz**
    Touchstone files may declare their axis in Hz, kHz, MHz or GHz. The reader
    normalizes to hertz on import, so no analysis function has to carry a unit
    flag. Convenience views such as :attr:`FrequencyGrid.ghz` exist for
    plotting and reporting only.

Port indices in the public API are **one-based**
    Engineers write ``S21`` for the transmission from port 1 to port 2, so
    :meth:`NetworkFile.s` takes ``(2, 1)``. The zero-based NumPy indexing of
    the underlying scikit-rf array is an implementation detail and never leaks
    into the public API, the CLI, or the reports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import numpy.typing as npt

from si_toolkit.errors import PortIndexError

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    import skrf

__all__ = [
    "DEFAULT_GRID_RTOL",
    "ComplexArray",
    "FloatArray",
    "FrequencyGrid",
    "NetworkFile",
]

FloatArray = npt.NDArray[np.float64]
ComplexArray = npt.NDArray[np.complex128]

DEFAULT_GRID_RTOL = 1e-9
"""Relative tolerance for deciding whether two frequency grids are the same axis.

Touchstone files store frequencies as decimal text, so two files swept over an
identical range can differ in the last significant digits after the round trip
through the file format. This tolerance absorbs that without accepting two
genuinely different sweeps as equal.
"""


@dataclass(frozen=True, eq=False)
class FrequencyGrid:
    """An immutable, strictly increasing frequency axis in hertz.

    Parameters
    ----------
    hz
        Frequency points in hertz. The values are copied and the copy is made
        read-only, so a grid shared between several analyses cannot be mutated
        by one of them.

    Raises
    ------
    ValueError
        If the axis is not one-dimensional, is empty, contains non-finite or
        negative values, or is not strictly increasing.
    """

    hz: FloatArray

    def __post_init__(self) -> None:
        """Validate the axis and store an immutable copy of it."""
        axis = np.array(self.hz, dtype=np.float64, copy=True)

        if axis.ndim != 1:
            msg = f"frequency axis must be one-dimensional, got {axis.ndim} dimensions"
            raise ValueError(msg)
        if axis.size == 0:
            msg = "frequency axis is empty"
            raise ValueError(msg)
        if not np.all(np.isfinite(axis)):
            msg = "frequency axis contains non-finite values"
            raise ValueError(msg)
        if np.any(axis < 0.0):
            msg = "frequency axis contains negative values"
            raise ValueError(msg)
        if axis.size > 1 and not np.all(np.diff(axis) > 0.0):
            msg = "frequency axis must be strictly increasing"
            raise ValueError(msg)

        axis.setflags(write=False)
        object.__setattr__(self, "hz", axis)

    @property
    def ghz(self) -> FloatArray:
        """Return the axis in gigahertz, for plotting and reporting only."""
        return np.asarray(self.hz / 1e9, dtype=np.float64)

    @property
    def start_hz(self) -> float:
        """Return the lowest frequency of the axis, in hertz."""
        return float(self.hz[0])

    @property
    def stop_hz(self) -> float:
        """Return the highest frequency of the axis, in hertz."""
        return float(self.hz[-1])

    @property
    def n_points(self) -> int:
        """Return the number of frequency points."""
        return int(self.hz.size)

    @property
    def is_uniform(self) -> bool:
        """Return whether the axis is uniformly spaced.

        An axis with fewer than three points is treated as uniform. Uniformity
        matters because any FFT-based transform requires it, while group delay
        computed with :func:`numpy.gradient` does not.
        """
        if self.n_points < 3:
            return True
        steps = np.diff(self.hz)
        return bool(np.allclose(steps, steps[0], rtol=1e-6, atol=0.0))

    @property
    def step_hz(self) -> float | None:
        """Return the frequency step in hertz, or ``None`` if the axis is not uniform."""
        if self.n_points < 2 or not self.is_uniform:
            return None
        return float(self.hz[1] - self.hz[0])

    def matches(self, other: FrequencyGrid, *, rtol: float = DEFAULT_GRID_RTOL) -> bool:
        """Return whether this grid and ``other`` describe the same axis.

        Parameters
        ----------
        other
            The grid to compare against.
        rtol
            Relative tolerance applied point by point.
        """
        if self.n_points != other.n_points:
            return False
        return bool(np.allclose(self.hz, other.hz, rtol=rtol, atol=0.0))

    def overlap_hz(self, other: FrequencyGrid) -> tuple[float, float] | None:
        """Return the frequency range shared with ``other``, or ``None``.

        The returned tuple is ``(low, high)`` in hertz. ``None`` means the two
        sweeps do not overlap at all, in which case no amount of interpolation
        can make them comparable.
        """
        low = max(self.start_hz, other.start_hz)
        high = min(self.stop_hz, other.stop_hz)
        if low > high:
            return None
        return (low, high)

    def __len__(self) -> int:
        """Return the number of frequency points."""
        return self.n_points

    def __repr__(self) -> str:
        """Return a compact, engineer-readable summary of the axis."""
        spacing = "uniform" if self.is_uniform else "non-uniform"
        return (
            f"FrequencyGrid({self.start_hz / 1e9:g}-{self.stop_hz / 1e9:g} GHz, "
            f"{self.n_points} points, {spacing})"
        )


@dataclass(frozen=True, eq=False)
class NetworkFile:
    """A Touchstone file that has been read and validated.

    This wraps a :class:`skrf.Network` rather than replacing it. scikit-rf
    already models an N-port network correctly; what is added here is a
    validated frequency axis, a stable label for plots and reports, and
    one-based port access.

    Parameters
    ----------
    network
        The parsed scikit-rf network.
    path
        The file the network was read from, kept for error messages and for
        report provenance.
    label
        Short name used in plots, tables and reports. Defaults to the file stem.
    """

    network: skrf.Network
    path: Path
    label: str = field(default="")

    def __post_init__(self) -> None:
        """Default the label to the file stem when none was supplied."""
        if not self.label:
            object.__setattr__(self, "label", self.path.stem)

    @cached_property
    def frequency(self) -> FrequencyGrid:
        """Return the validated frequency axis, in hertz."""
        return FrequencyGrid(np.asarray(self.network.f, dtype=np.float64))

    @property
    def n_ports(self) -> int:
        """Return the number of ports of the network."""
        return int(self.network.nports)

    @property
    def s_matrix(self) -> ComplexArray:
        """Return the full S-matrix, shaped ``(n_frequencies, n_ports, n_ports)``."""
        return np.asarray(self.network.s, dtype=np.complex128)

    @property
    def reference_impedance(self) -> ComplexArray:
        """Return the port reference impedance, shaped ``(n_frequencies, n_ports)``.

        S-parameters are only meaningful relative to a reference impedance.
        Touchstone version 1 declares a single real value on the option line,
        but scikit-rf stores it per port and per frequency, so the general
        array shape is preserved here rather than collapsed to a scalar.
        """
        return np.asarray(self.network.z0, dtype=np.complex128)

    @property
    def has_uniform_reference_impedance(self) -> bool:
        """Return whether every port shares one frequency-independent impedance."""
        z0 = self.reference_impedance
        return bool(np.allclose(z0, z0.flat[0], rtol=1e-12, atol=0.0))

    def s(self, m: int, n: int) -> ComplexArray:
        """Return the complex S-parameter ``S(m, n)`` over frequency.

        Parameters
        ----------
        m
            Output (responding) port, one-based.
        n
            Input (driven) port, one-based.

        Returns
        -------
        ComplexArray
            The linear, complex S-parameter at every frequency point.

        Raises
        ------
        PortIndexError
            If either index falls outside ``1 .. n_ports``.

        Examples
        --------
        ``network.s(2, 1)`` is the forward transmission usually written S21.
        """
        self._check_port(m, "output")
        self._check_port(n, "input")
        return np.asarray(self.s_matrix[:, m - 1, n - 1], dtype=np.complex128)

    def _check_port(self, index: int, role: str) -> None:
        """Raise :class:`PortIndexError` if a one-based port index is invalid."""
        if not 1 <= index <= self.n_ports:
            msg = (
                f"{role} port {index} is out of range for '{self.label}': the network "
                f"has {self.n_ports} port(s), valid indices are 1..{self.n_ports}"
            )
            raise PortIndexError(msg)

    def __repr__(self) -> str:
        """Return a compact, engineer-readable summary of the network."""
        return f"NetworkFile('{self.label}', {self.n_ports}-port, {self.frequency!r})"
