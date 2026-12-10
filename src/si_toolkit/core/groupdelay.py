r"""Group delay from phase versus frequency.

Definition
----------
Group delay is the negative derivative of the transmission phase with respect
to angular frequency:

.. math:: \tau_g(f) = -\frac{d\phi}{d\omega} = -\frac{1}{2\pi}\frac{d\phi}{df}

with :math:`\phi` in **radians** and :math:`f` in **hertz**, giving
:math:`\tau_g` in **seconds**. It is the time a narrowband group of frequencies
takes to traverse the device, and for an ideal delay line of length :math:`l`
it is the constant :math:`l / v_p`.

The factor of :math:`2\pi` is where unit errors creep in. Differentiating a
phase expressed in degrees, or against a frequency axis in GHz, gives a number
that looks plausible and is wrong by a constant factor. Everything here works
in radians and hertz, and the picosecond views are conversions applied at the
very end.

Implementation
--------------
Three choices matter:

**Unwrap before differentiating.** :func:`numpy.angle` returns the phase folded
into :math:`(-\pi, \pi]`. Differentiating that produces a spike of roughly
:math:`2\pi` at every fold, which turns into an enormous spurious delay. The
phase is unwrapped in radians first.

**Differentiate with central differences against the frequency coordinate.**
:func:`numpy.gradient` is given the frequency array rather than a scalar step,
so it is second-order accurate in the interior, first-order at the two
endpoints, and correct on a non-uniform sweep. A logarithmic frequency axis,
which a one-sided difference would get wrong, is handled properly.

**Flag a sweep that is too coarse, without pretending to detect aliasing.**
Recovering the phase requires it to change by less than :math:`\pi` between
adjacent points. Beyond that the true change is unknowable from the data: a
step of :math:`+0.1\pi` and one of :math:`+2.1\pi` are the same samples. No
algorithm can distinguish them after the fact, so this module does not claim
to. What it does is measure how close the wrapped steps come to the limit and
refuse to return a number when they approach it, because a result there is
unreliable whether or not aliasing has actually occurred.

Why not scikit-rf
-----------------
``skrf.Network.group_delay`` exists and is cross-checked against this
implementation in the test suite. This module is kept because the unit
handling, the non-uniform-grid behaviour, and the undersampling check are
precisely the things an engineer needs to be able to see and control, and
because the result carries its frequency axis for reporting.

Where the result is meaningful
------------------------------
Group delay is derived from phase, and phase is meaningless where there is no
signal. Near a transmission null the phase is dominated by noise, and the
delay derived from it swings wildly. That is a property of the measurement, not
a defect of the calculation: read the delay where the magnitude is well above
the noise floor.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np

from si_toolkit.core.models import ComplexArray, FloatArray, FrequencyGrid, NetworkFile
from si_toolkit.errors import AnalysisError

__all__ = [
    "PHASE_STEP_WARNING_FRACTION",
    "GroupDelayResult",
    "group_delay",
    "group_delay_from_phase",
    "max_phase_step_rad",
]

PHASE_STEP_WARNING_FRACTION = 0.9
"""Fraction of pi at which the frequency sweep is considered too coarse.

Phase can only be unwrapped while it changes by less than pi per step. This
threshold sits just below that, so a sweep is rejected as it approaches the
limit rather than once it has quietly passed it.
"""

_MIN_POINTS = 2


def max_phase_step_rad(s: ComplexArray) -> float:
    """Return the largest phase change between adjacent points, in radians.

    Parameters
    ----------
    s
        Complex S-parameter values along frequency.

    Returns
    -------
    float
        The largest absolute step of the wrapped phase difference, in radians,
        which lies in ``[0, pi]``. A value approaching pi means the sweep is
        barely able to track the phase.

    Notes
    -----
    The difference is taken on the raw angles and folded back into
    ``(-pi, pi]``, which is what unwrapping itself assumes. A value close to pi
    is evidence the sweep is too coarse; it is not proof that aliasing has
    occurred, and a small value is not proof that it has not.
    """
    values = np.asarray(s, dtype=np.complex128)
    if values.size < _MIN_POINTS:
        return 0.0
    steps = np.diff(np.angle(values))
    folded = (steps + np.pi) % (2.0 * np.pi) - np.pi
    return float(np.max(np.abs(folded)))


def group_delay_from_phase(f_hz: FloatArray, phase_rad: FloatArray) -> FloatArray:
    """Differentiate an unwrapped phase to get group delay in seconds.

    Parameters
    ----------
    f_hz
        Frequency axis in hertz.
    phase_rad
        Phase in radians, already unwrapped.

    Returns
    -------
    FloatArray
        ``-(1 / 2pi) * dphase/df`` in seconds, one value per frequency point.

    Raises
    ------
    AnalysisError
        If fewer than two points are supplied, since a derivative needs at
        least two.
    """
    frequency = np.asarray(f_hz, dtype=np.float64)
    phase = np.asarray(phase_rad, dtype=np.float64)

    if frequency.size < _MIN_POINTS:
        msg = f"group delay needs at least {_MIN_POINTS} frequency points, got {frequency.size}"
        raise AnalysisError(msg)

    derivative = np.gradient(phase, frequency)
    return np.asarray(-derivative / (2.0 * np.pi), dtype=np.float64)


@dataclass(frozen=True, eq=False)
class GroupDelayResult:
    """Group delay of one S-parameter, with the axis it was computed on.

    Parameters
    ----------
    network_label
        Label of the network the delay came from.
    m, n
        One-based output and input port indices.
    frequency
        The frequency axis.
    seconds
        Group delay in seconds, one value per frequency point.
    max_phase_step_rad
        Largest wrapped phase step found in the source data, in radians. Kept
        so a report can state how close the sweep came to the unwrapping limit.
    """

    network_label: str
    m: int
    n: int
    frequency: FrequencyGrid
    seconds: FloatArray
    max_phase_step_rad: float

    @property
    def picoseconds(self) -> FloatArray:
        """Return the group delay in picoseconds."""
        return np.asarray(self.seconds * 1e12, dtype=np.float64)

    @property
    def nanoseconds(self) -> FloatArray:
        """Return the group delay in nanoseconds."""
        return np.asarray(self.seconds * 1e9, dtype=np.float64)

    @cached_property
    def mean_s(self) -> float:
        """Return the mean group delay over the sweep, in seconds."""
        return float(np.mean(self.seconds))

    @cached_property
    def ripple_s(self) -> float:
        """Return the peak-to-peak variation of the group delay, in seconds.

        For an ideal delay line this is zero. For a mismatched line it is the
        signature of the energy bouncing between the two interfaces, and for a
        channel it is what distorts a pulse.
        """
        return float(np.max(self.seconds) - np.min(self.seconds))

    @property
    def is_flat(self) -> bool:
        """Return whether the delay varies by less than 1 per mille of its mean."""
        if self.mean_s == 0.0:
            return self.ripple_s == 0.0
        return abs(self.ripple_s / self.mean_s) < 1e-3

    def __len__(self) -> int:
        """Return the number of frequency points."""
        return len(self.frequency)

    def __repr__(self) -> str:
        """Return a compact summary with the mean delay in picoseconds."""
        return (
            f"GroupDelayResult(S{self.m}{self.n} of '{self.network_label}', "
            f"mean {self.mean_s * 1e12:.3f} ps, ripple {self.ripple_s * 1e12:.3f} ps)"
        )


def group_delay(
    network: NetworkFile,
    m: int = 2,
    n: int = 1,
    *,
    strict: bool = True,
) -> GroupDelayResult:
    """Compute the group delay of one S-parameter of a network.

    Parameters
    ----------
    network
        The network to analyse.
    m, n
        One-based output and input port indices. The default is S21, the
        forward transmission, which is what group delay usually refers to.
    strict
        When ``True``, refuse to return a result if the phase approaches the
        unwrapping limit of pi radians per step. Set it to ``False`` only when
        the delay is known independently and the risk is understood.

    Returns
    -------
    GroupDelayResult
        The delay in seconds along the network's frequency axis.

    Raises
    ------
    AnalysisError
        If the sweep has fewer than two points, or, in strict mode, if the
        phase steps approach pi radians.
    PortIndexError
        If either port index is outside the network.

    Notes
    -----
    Reflection parameters are permitted: the group delay of S11 is a legitimate
    quantity, related to the distance to a discontinuity.
    """
    values = network.s(m, n)
    step = max_phase_step_rad(values)

    if strict and step > PHASE_STEP_WARNING_FRACTION * np.pi:
        implied_delay_s = step / (2.0 * np.pi * _median_step_hz(network.frequency))
        msg = (
            f"the frequency sweep of '{network.label}' is too coarse to resolve the "
            f"phase of S{m}{n}: the phase moves up to {step:.3f} rad per step, close "
            f"to the limit of pi where unwrapping becomes ambiguous. The delay is at "
            f"least {implied_delay_s * 1e12:.1f} ps and may be any value larger by a "
            f"multiple of the alias period. Resweep with a finer frequency step, or "
            f"pass strict=False to compute it anyway."
        )
        raise AnalysisError(msg)

    phase = np.unwrap(np.angle(values))
    seconds = group_delay_from_phase(network.frequency.hz, phase)

    return GroupDelayResult(
        network_label=network.label,
        m=m,
        n=n,
        frequency=network.frequency,
        seconds=seconds,
        max_phase_step_rad=step,
    )


def _median_step_hz(frequency: FrequencyGrid) -> float:
    """Return a representative frequency step, in hertz.

    The median is used rather than the mean so that one unusual gap in a sweep
    does not distort the estimate quoted in the error message.
    """
    return float(np.median(np.diff(frequency.hz)))
