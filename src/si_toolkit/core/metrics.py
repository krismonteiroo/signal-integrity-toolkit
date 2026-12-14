"""Figures of merit that judge a file, or compare one channel against another.

Everything here returns numbers. :mod:`si_toolkit.core.interpret` turns them
into sentences; keeping the two apart means a metric can be tested against a
closed form without going through prose, and the prose can be rewritten
without touching the arithmetic.

Three kinds of thing live here.

**Is the file trustworthy.** Passivity and reciprocity are properties any
ordinary passive structure must have, so a file that violates them is telling
you about the measurement rather than the device. Along the lines of the
quality checks in IEEE Std 370-2020.

**Loss in units that transfer.** Raw decibels depend on how long the trace
happened to be. Dividing by the propagation delay removes the length without
needing to know it, which makes the figure comparable against any other
interconnect.

**Loss where the decision is made.** NRZ signalling puts its fundamental at
half the bit rate, so the loss at that frequency is the number a link budget
is actually spent on. And IEEE Std 802.3 separates the smooth attenuation
trend from what is left over: a large smooth loss is a material or length
problem, while a large residue on a small loss is a structure problem, and
they have different fixes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from si_toolkit.errors import AnalysisError

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Sequence

    from si_toolkit.core.models import ComplexArray, FloatArray

__all__ = [
    "ATTENUATION_TERMS",
    "NRZ_RATES_GBPS",
    "AttenuationFit",
    "PassivityReport",
    "ReciprocityReport",
    "check_passivity",
    "check_reciprocity",
    "fit_attenuation",
    "loss_at_nyquist",
]

#: A singular value may exceed one by this much before the data is called
#: non-passive, so numerical noise is not reported as a defect.
PASSIVITY_TOLERANCE = 1e-6

#: A reciprocity gap in linear magnitude worth remarking on.
RECIPROCITY_TOLERANCE = 1e-3

#: NRZ bit rates worth quoting, in Gbps. The Nyquist frequency is half of each.
NRZ_RATES_GBPS: tuple[int, ...] = (10, 16, 25, 28, 56)

#: Terms in the IEEE 802.3 fitted attenuation.
ATTENUATION_TERMS = 4


@dataclass(frozen=True)
class PassivityReport:
    """How far, if at all, a network exceeds unit power gain.

    Parameters
    ----------
    worst
        Largest singular value of the S-matrix anywhere in the sweep. A
        passive network cannot exceed one.
    worst_at_hz
        Where that happened.
    offending_points
        How many frequency points exceed the tolerance.
    total_points
        How many points there are in all.
    """

    worst: float
    worst_at_hz: float
    offending_points: int
    total_points: int

    @property
    def is_passive(self) -> bool:
        """Return whether the file is passive everywhere, within tolerance."""
        return self.offending_points == 0

    @property
    def excess_power_percent(self) -> float:
        """Return how much more power than unity the worst point delivers."""
        return 100.0 * (self.worst**2 - 1.0)


@dataclass(frozen=True)
class ReciprocityReport:
    """How far a network transmits differently in each direction."""

    worst: float
    worst_at_hz: float

    @property
    def is_reciprocal(self) -> bool:
        """Return whether the gap is within measurement tolerance."""
        return self.worst <= RECIPROCITY_TOLERANCE

    @property
    def worst_db(self) -> float:
        """Return the worst gap expressed in dB."""
        return float(20.0 * np.log10(max(self.worst, 1e-15)))


@dataclass(frozen=True)
class AttenuationFit:
    """A four-term fit of insertion loss, in the form IEEE 802.3 defines.

    Parameters
    ----------
    coefficients
        ``a0``, ``a1``, ``a2``, ``a4`` of ``a0 + a1*sqrt(f) + a2*f + a4*f**2``
        with ``f`` in GHz.
    deviation_db
        Measured loss minus the fitted trend, point by point. This is the
        insertion loss deviation: the part of the loss that is not a smooth
        trend, which is to say resonances, reflections and discontinuities.
    quality
        Coefficient of determination of the fitted trend.
    """

    coefficients: tuple[float, float, float, float]
    deviation_db: FloatArray
    quality: float

    @property
    def peak_db(self) -> float:
        """Return the largest absolute deviation, in dB."""
        return float(np.max(np.abs(self.deviation_db)))

    @property
    def rms_db(self) -> float:
        """Return the root-mean-square deviation, in dB."""
        return float(np.sqrt(np.mean(self.deviation_db**2)))

    def formula(self) -> str:
        """Return the fitted trend as a readable formula, with f in GHz."""
        a0, a1, a2, a4 = self.coefficients
        return f"{a0:+.3f} {a1:+.3f}*sqrt(f) {a2:+.3f}*f {a4:+.4f}*f^2"


def check_passivity(s_matrix: ComplexArray, f_hz: FloatArray) -> PassivityReport:
    """Measure how far a network exceeds unit power gain, if at all.

    The singular values of the scattering matrix are the gains of its
    independent input combinations, so none may exceed one for a passive
    structure. A file that does is not describing something physical: it is
    usually calibration residue, or de-embedding that removed slightly more
    than was there.

    Parameters
    ----------
    s_matrix
        S-parameters shaped ``(frequencies, ports, ports)``.
    f_hz
        The frequency axis, used only to say where the worst point is.

    Returns
    -------
    PassivityReport
        The worst singular value and how widespread the problem is.
    """
    singular = np.linalg.svd(np.asarray(s_matrix, dtype=np.complex128), compute_uv=False)
    worst_per_point = np.max(singular, axis=1)
    index = int(np.argmax(worst_per_point))

    return PassivityReport(
        worst=float(worst_per_point[index]),
        worst_at_hz=float(np.asarray(f_hz)[index]),
        offending_points=int(np.count_nonzero(worst_per_point > 1.0 + PASSIVITY_TOLERANCE)),
        total_points=int(worst_per_point.size),
    )


def check_reciprocity(s_matrix: ComplexArray, f_hz: FloatArray) -> ReciprocityReport:
    """Measure how differently a network transmits in each direction.

    Any structure built from ordinary passive materials is reciprocal, so a
    gap between ``Smn`` and ``Snm`` is a property of the measurement rather
    than of the device: port calibration, connector repeatability, or drift
    between the two sweeps.

    Parameters
    ----------
    s_matrix
        S-parameters shaped ``(frequencies, ports, ports)``.
    f_hz
        The frequency axis.

    Returns
    -------
    ReciprocityReport
        The worst gap in linear magnitude and where it occurs.
    """
    s = np.asarray(s_matrix, dtype=np.complex128)
    difference = np.abs(s - np.transpose(s, (0, 2, 1)))
    flat_index = int(np.argmax(difference))
    point = int(np.unravel_index(flat_index, difference.shape)[0])

    return ReciprocityReport(
        worst=float(difference.flat[flat_index]),
        worst_at_hz=float(np.asarray(f_hz)[point]),
    )


def loss_at_nyquist(
    f_hz: FloatArray, loss_db: FloatArray, rates_gbps: Sequence[int] = NRZ_RATES_GBPS
) -> list[tuple[int, float]]:
    """Return the insertion loss at the Nyquist frequency of each NRZ rate.

    NRZ signalling concentrates its fundamental at half the bit rate, so that
    is the frequency a link budget is spent at. Rates whose Nyquist falls
    outside the measured band are left out rather than extrapolated.

    Parameters
    ----------
    f_hz
        Frequency axis in hertz.
    loss_db
        Insertion loss in dB.
    rates_gbps
        Bit rates to quote.

    Returns
    -------
    list[tuple[int, float]]
        ``(rate, loss_db)`` for every rate the file actually covers.
    """
    frequency = np.asarray(f_hz, dtype=np.float64)
    values = np.asarray(loss_db, dtype=np.float64)
    if frequency.size == 0:
        return []

    return [
        (rate, float(np.interp(rate * 1e9 / 2.0, frequency, values)))
        for rate in rates_gbps
        if rate * 1e9 / 2.0 <= frequency[-1]
    ]


def fit_attenuation(f_hz: FloatArray, loss_db: FloatArray) -> AttenuationFit:
    """Fit the smooth loss trend and return what is left over.

    IEEE Std 802.3 models channel attenuation as
    ``a0 + a1*sqrt(f) + a2*f + a4*f**2``: a constant, the skin effect,
    dielectric loss, and a term absorbing higher-order behaviour. Subtracting
    it leaves the insertion loss deviation, which is the part of the loss that
    is not a smooth trend.

    The separation is worth making because the two have different causes and
    different remedies. A large smooth loss is a material or length problem; a
    large deviation sitting on a small loss is a structure problem.

    Parameters
    ----------
    f_hz
        Frequency axis in hertz.
    loss_db
        Insertion loss in dB.

    Returns
    -------
    AttenuationFit
        The coefficients, the residual and how well the trend fits.

    Raises
    ------
    AnalysisError
        If there are fewer points than coefficients to determine.
    """
    frequency = np.asarray(f_hz, dtype=np.float64)
    observed = np.asarray(loss_db, dtype=np.float64)

    if frequency.size < ATTENUATION_TERMS + 1:
        msg = (
            f"fitting {ATTENUATION_TERMS} attenuation terms needs at least "
            f"{ATTENUATION_TERMS + 1} points, got {frequency.size}"
        )
        raise AnalysisError(msg)

    ghz = frequency / 1e9
    design = np.column_stack([np.ones_like(ghz), np.sqrt(ghz), ghz, ghz**2])
    coefficients, *_ = np.linalg.lstsq(design, observed, rcond=None)

    deviation = observed - design @ coefficients
    spread = float(np.sum((observed - np.mean(observed)) ** 2))
    quality = 1.0 - float(np.sum(deviation**2)) / spread if spread > 0 else 0.0

    return AttenuationFit(
        coefficients=(
            float(coefficients[0]),
            float(coefficients[1]),
            float(coefficients[2]),
            float(coefficients[3]),
        ),
        deviation_db=np.asarray(deviation, dtype=np.float64),
        quality=float(quality),
    )
