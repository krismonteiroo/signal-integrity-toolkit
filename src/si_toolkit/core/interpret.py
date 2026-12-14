r"""Turning curves into sentences an engineer would write.

A plot shows what a device does; this module says what that *means*, in the
vocabulary of the signal-integrity literature. It is the difference between
"here is S21" and "insertion loss rises as the square root of frequency below
7 GHz and linearly above it, which is a conductor-dominated line crossing into
dielectric-dominated".

Rules, not rhetoric
-------------------
Every sentence produced here is derived from a measured number and carries
both the evidence it came from and the criterion it was judged by. Nothing is
generated from a template that was not computed, and nothing claims a cause.
The module will say that the reflection repeats every 1.58 GHz, implying two
discontinuities 633 ps apart round trip; it will not say which discontinuities,
because the S-parameters do not know.

Thresholds are conventions, and are labelled as such. "20 dB return loss is
good" is a working rule in interconnect design, not a law of physics, and the
report says so rather than implying a standard that is not being applied.

The loss decomposition
----------------------
The one genuine inference here. A uniform lossy line has

.. math:: \mathrm{IL}_{\mathrm{dB}}(f) = a\sqrt{f} + b f

where the first term is conductor loss from the skin effect and the second is
dielectric loss, both standard (Hall & Heck, *Advanced Signal Integrity for
High-Speed Digital Designs*, ch. 5; Bogatin, *Signal and Power Integrity —
Simplified*, ch. 9). Fitting those two coefficients by non-negative least
squares recovers how much of the loss each mechanism contributes, and the
frequency :math:`(a/b)^2` where they cross over.

The fit is reported with its coefficient of determination, and when that is
poor the module says the device does not behave like a uniform lossy line
instead of quoting coefficients from a model that does not describe it. A
resonator is the obvious case: it has loss, but not loss of this shape.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import numpy as np
from scipy.optimize import nnls

from si_toolkit.core.groupdelay import group_delay
from si_toolkit.core.metrics import (
    check_passivity,
    check_reciprocity,
    fit_attenuation,
    loss_at_nyquist,
)
from si_toolkit.core.sparam import (
    DEFAULT_DB_FLOOR,
    insertion_loss_db,
    magnitude_db,
    mismatch_loss_db,
    return_loss_db,
)
from si_toolkit.errors import AnalysisError, SIToolkitError

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from si_toolkit.core.compare import Comparison
    from si_toolkit.core.models import FloatArray, NetworkFile

__all__ = [
    "LossFit",
    "Observation",
    "Verdict",
    "describe_comparison",
    "describe_data_rates",
    "describe_deviation",
    "describe_loss_per_delay",
    "describe_network",
    "describe_passivity",
    "describe_reciprocity",
    "fit_loss_mechanisms",
    "ripple_period_hz",
]

Verdict = Literal["good", "watch", "poor", "info"]

#: Working conventions for interconnect return loss, in dB. These are design
#: rules of thumb, not a standard being applied, and every report that uses
#: them says so.
_RETURN_LOSS_BANDS: tuple[tuple[float, Verdict, str], ...] = (
    (20.0, "good", "a well-matched port by the usual interconnect convention"),
    (15.0, "watch", "acceptable for many links, marginal for a demanding one"),
    (10.0, "watch", "a visible discontinuity; worth locating"),
    (0.0, "poor", "a severe mismatch: more than a tenth of the power comes back"),
)

#: Below this coefficient of determination the two-term loss model is not
#: describing the device, and its coefficients are not worth quoting.
_MIN_FIT_QUALITY = 0.90

#: A transmission dip at least this far below the local trend counts as a null.
_NULL_DEPTH_DB = 10.0

#: Group delay flatter than this fraction of its mean reads as non-dispersive.
_FLAT_DELAY_FRACTION = 0.05

#: Below this magnitude a transmission carries no usable phase, so a group
#: delay derived from it says nothing about the path.
_WEAK_SIGNAL_DB = -20.0

#: Below this share of the total, a loss term cannot be told apart from the
#: other one, because sqrt(f) and f are nearly collinear over a finite band.
_SEPARABLE_SHARE = 0.05

#: Below this delay the loss-per-nanosecond figure would divide by noise.
_MIN_DELAY_NS = 1e-3

#: Insertion loss deviation below this reads as a clean structure.
_CLEAN_DEVIATION_DB = 0.2

_MIN_PEAKS_FOR_PERIOD = 3
_MAX_PERIOD_SCATTER = 0.25


@dataclass(frozen=True)
class Observation:
    """One statement about a device, with what it rests on.

    Parameters
    ----------
    topic
        What the statement is about: ``"Match"``, ``"Loss"``, and so on.
    finding
        The sentence itself, in the terms an engineer would use.
    evidence
        The numbers it was derived from, so the reader can check it.
    basis
        The criterion or reference behind it, named so a convention is never
        mistaken for a measurement.
    verdict
        How it should be read at a glance.
    """

    topic: str
    finding: str
    evidence: str
    basis: str
    verdict: Verdict = "info"

    def as_row(self) -> dict[str, str]:
        """Return the observation as a table row."""
        return {
            "Topic": self.topic,
            "Finding": self.finding,
            "Evidence": self.evidence,
            "Basis": self.basis,
        }


@dataclass(frozen=True)
class LossFit:
    """A two-term fit of insertion loss against frequency.

    Parameters
    ----------
    conductor
        Coefficient of the square-root term, in dB per root hertz.
    dielectric
        Coefficient of the linear term, in dB per hertz.
    quality
        Coefficient of determination of the fit, between 0 and 1.
    stop_hz
        Top of the band fitted, used to report each term's contribution there.
    """

    conductor: float
    dielectric: float
    quality: float
    stop_hz: float

    @property
    def describes_a_line(self) -> bool:
        """Return whether the two-term model actually fits the data."""
        return self.quality >= _MIN_FIT_QUALITY

    @property
    def conductor_db_at_stop(self) -> float:
        """Return the conductor contribution at the top of the band, in dB."""
        return float(self.conductor * np.sqrt(self.stop_hz))

    @property
    def dielectric_db_at_stop(self) -> float:
        """Return the dielectric contribution at the top of the band, in dB."""
        return float(self.dielectric * self.stop_hz)

    @property
    def crossover_hz(self) -> float | None:
        """Return where the two mechanisms contribute equally, in hertz.

        ``None`` when one of them is absent, in which case they never cross.
        """
        if self.conductor <= 0.0 or self.dielectric <= 0.0:
            return None
        return float((self.conductor / self.dielectric) ** 2)


def fit_loss_mechanisms(f_hz: FloatArray, loss_db: FloatArray) -> LossFit:
    """Split insertion loss into conductor and dielectric contributions.

    Fits ``loss = a*sqrt(f) + b*f`` by non-negative least squares. Negative
    coefficients are physically meaningless here - neither mechanism can
    return energy - so the fit is constrained rather than clamped afterwards.

    Parameters
    ----------
    f_hz
        Frequency axis in hertz.
    loss_db
        Insertion loss in dB, positive for a passive device.

    Returns
    -------
    LossFit
        The two coefficients and how well they describe the data.

    Raises
    ------
    AnalysisError
        If fewer than three points are supplied, which cannot constrain two
        coefficients with anything left over to judge the fit by.
    """
    frequency = np.asarray(f_hz, dtype=np.float64)
    observed = np.asarray(loss_db, dtype=np.float64)

    if frequency.size < 3:
        msg = f"fitting two loss terms needs at least 3 points, got {frequency.size}"
        raise AnalysisError(msg)

    design = np.column_stack([np.sqrt(frequency), frequency])
    coefficients, _ = nnls(design, observed)

    predicted = design @ coefficients
    spread = float(np.sum((observed - np.mean(observed)) ** 2))
    residual = float(np.sum((observed - predicted) ** 2))
    quality = 1.0 - residual / spread if spread > 0 else 0.0

    return LossFit(
        conductor=float(coefficients[0]),
        dielectric=float(coefficients[1]),
        quality=float(quality),
        stop_hz=float(frequency[-1]),
    )


def ripple_period_hz(f_hz: FloatArray, values_db: FloatArray) -> float | None:
    """Return the period of a regular ripple, in hertz, or ``None``.

    Reflection from two discontinuities interferes periodically, and the
    period carries the round-trip time between them: 1 / period. That needs no
    assumption about the dielectric, which is what makes it worth reporting.

    Returns ``None`` unless at least three peaks are found and their spacing is
    consistent, because an irregular pattern is not a ripple and quoting a
    period for it would invent a structure that is not there.
    """
    frequency = np.asarray(f_hz, dtype=np.float64)
    values = np.asarray(values_db, dtype=np.float64)
    if values.size < 5:
        return None

    interior = np.arange(1, values.size - 1)
    peaks = interior[(values[1:-1] > values[:-2]) & (values[1:-1] > values[2:])]
    if peaks.size < _MIN_PEAKS_FOR_PERIOD:
        return None

    spacing = np.diff(frequency[peaks])
    if spacing.size == 0:
        return None

    mean_spacing = float(np.mean(spacing))
    if mean_spacing <= 0:
        return None
    if float(np.std(spacing)) / mean_spacing > _MAX_PERIOD_SCATTER:
        return None
    return mean_spacing


def describe_network(
    network: NetworkFile, *, output: int = 2, input_port: int = 1
) -> list[Observation]:
    """Describe one network in the terms an engineer would use.

    Parameters
    ----------
    network
        The network to describe.
    output, input_port
        The transmission path to analyse, one-based. Ignored for a one-port.

    Returns
    -------
    list[Observation]
        Statements about the match, the loss, its mechanisms, any periodic
        structure and the delay. Empty topics are simply absent rather than
        reported as "none found".
    """
    observations: list[Observation] = []

    # Whether the file can be trusted comes before anything read from it.
    for check in (describe_passivity(network), describe_reciprocity(network)):
        if check is not None:
            observations.append(check)

    observations.append(_describe_match(network))

    if network.n_ports > 1:
        observations += _describe_transmission(network, output, input_port)
        for extra in (
            describe_loss_per_delay(network, output, input_port),
            describe_data_rates(network, output, input_port),
            describe_deviation(network, output, input_port),
        ):
            if extra is not None:
                observations.append(extra)

    reflection_period = ripple_period_hz(network.frequency.hz, magnitude_db(network.s(1, 1)))
    if reflection_period is not None:
        observations.append(_describe_ripple(reflection_period))

    return observations


def _match_band(worst_db: float) -> tuple[Verdict, str]:
    """Return the working-convention band a return loss falls into."""
    for threshold, verdict, meaning in _RETURN_LOSS_BANDS:
        if worst_db >= threshold:
            return verdict, meaning
    return _RETURN_LOSS_BANDS[-1][1], _RETURN_LOSS_BANDS[-1][2]


def _describe_match(network: NetworkFile) -> Observation:
    """Judge the worst return loss against the usual working conventions."""
    values = return_loss_db(network, 1)
    worst_index = int(np.argmin(values))
    worst = float(values[worst_index])
    at_ghz = float(network.frequency.hz[worst_index] / 1e9)

    if worst >= -DEFAULT_DB_FLOOR:
        return Observation(
            topic="Match",
            finding="The port does not reflect at all: S11 is identically zero.",
            evidence="Return loss sits on the dB floor, which means an exact zero "
            "rather than a very good match.",
            basis="A floor is applied before the logarithm so an exact zero stays "
            "finite; it is not a measurement.",
            verdict="good",
        )

    verdict, meaning = _match_band(worst)
    reflected = 100.0 * 10.0 ** (-worst / 10.0)
    return Observation(
        topic="Match",
        finding=f"Worst return loss is {worst:.1f} dB at {at_ghz:.3f} GHz, {meaning}.",
        evidence=f"{reflected:.1f}% of the incident power is reflected there.",
        basis="Return loss as the match figure of merit; the 20/15/10 dB bands "
        "are a working interconnect convention, not an applied standard.",
        verdict=verdict,
    )


def _describe_transmission(network: NetworkFile, output: int, input_port: int) -> list[Observation]:
    """Describe the loss on one path, and what it is made of."""
    try:
        loss = insertion_loss_db(network, output=output, input_port=input_port)
    except SIToolkitError:
        return []

    frequency = network.frequency
    name = f"S{output}{input_port}"
    observations = [
        Observation(
            topic="Loss",
            finding=(
                f"Insertion loss on {name} reaches {loss[-1]:.2f} dB at "
                f"{frequency.stop_hz / 1e9:g} GHz."
            ),
            evidence=f"{loss[0]:.2f} dB at {frequency.start_hz / 1e9:g} GHz, rising to "
            f"{loss[-1]:.2f} dB.",
            basis="Insertion loss as -20log10|Smn|, which includes mismatch loss.",
        )
    ]

    observations.append(_describe_loss_split(network, frequency.hz, loss, name))

    mismatch = mismatch_loss_db(network, 1)
    dissipated = float(loss[-1] - mismatch[-1])
    if abs(dissipated) < 0.05:
        observations.append(
            Observation(
                topic="Loss mechanism",
                finding="Essentially none of that loss is dissipation: the device "
                "is lossless and what is missing was reflected.",
                evidence=f"Mismatch loss accounts for {mismatch[-1]:.2f} dB of the "
                f"{loss[-1]:.2f} dB.",
                basis="|S11|^2 + |S21|^2 = 1 for a lossless two-port (Pozar ch. 4).",
            )
        )
    elif mismatch[-1] > 0.05:
        observations.append(
            Observation(
                topic="Loss mechanism",
                finding=f"Of the {loss[-1]:.2f} dB, about {mismatch[-1]:.2f} dB is "
                f"mismatch and {dissipated:.2f} dB is dissipated.",
                evidence=f"Mismatch loss -10log10(1-|S11|^2) = {mismatch[-1]:.2f} dB "
                f"at the top of the band.",
                basis="Separating reflection from dissipation (Pozar ch. 4).",
            )
        )

    null = _describe_null(network, output, input_port)
    if null is not None:
        observations.append(null)

    delay = _describe_delay(network, output, input_port)
    if delay is not None:
        observations.append(delay)
    return observations


def _describe_null(network: NetworkFile, output: int, input_port: int) -> Observation | None:
    """Report a deep transmission null, which is usually the point of the plot.

    A resonant structure is defined by where it stops transmitting, so a
    description that lists average loss and omits a 25 dB notch has missed
    what the device does. Judged against the median rather than the band
    edges, so a line that simply rolls off does not read as a null.
    """
    magnitude = magnitude_db(network.s(output, input_port))
    if magnitude.size < 3:
        return None

    deepest = int(np.argmin(magnitude))
    depth = float(np.median(magnitude) - magnitude[deepest])
    if depth < _NULL_DEPTH_DB:
        return None

    at_ghz = float(network.frequency.hz[deepest] / 1e9)
    return Observation(
        topic="Resonance",
        finding=f"Transmission collapses at {at_ghz:.3f} GHz, {depth:.1f} dB below "
        f"the rest of the band: the structure resonates there.",
        evidence=f"|S{output}{input_port}| reaches {magnitude[deepest]:.1f} dB at "
        f"{at_ghz:.3f} GHz against a median of {np.median(magnitude):.1f} dB.",
        basis=f"A dip more than {_NULL_DEPTH_DB:.0f} dB below the median counts as "
        f"a null. Phase, and so group delay, carries no information there.",
        verdict="watch",
    )


def _describe_loss_split(
    network: NetworkFile, f_hz: FloatArray, loss_db: FloatArray, name: str
) -> Observation:
    """Report how much of the loss is conductor and how much dielectric."""
    fit = fit_loss_mechanisms(f_hz, loss_db)

    if not fit.describes_a_line:
        return Observation(
            topic="Loss mechanism",
            finding=f"{name} does not follow the loss shape of a uniform line, so "
            f"the conductor and dielectric split is not meaningful here.",
            evidence=(
                "A a*sqrt(f) + b*f fit explains none of the variation."
                if fit.quality <= 0
                else f"A a*sqrt(f) + b*f fit explains only {100 * fit.quality:.0f}% "
                f"of the variation."
            ),
            basis=f"Two-term loss model (Hall & Heck ch. 5); reported only above "
            f"{100 * _MIN_FIT_QUALITY:.0f}% fit quality.",
            verdict="info",
        )

    conductor = fit.conductor_db_at_stop
    dielectric = fit.dielectric_db_at_stop
    total = conductor + dielectric
    share = 100.0 * conductor / total if total > 0 else 0.0

    # sqrt(f) and f are strongly collinear over a finite band, so when the fit
    # puts almost everything on one term it has not proved the other is absent,
    # only that it cannot be resolved. Saying "0.00 dB from the conductor"
    # would claim far more than the data supports.
    if total > 0 and min(conductor, dielectric) / total < _SEPARABLE_SHARE:
        alone = "dielectric" if dielectric > conductor else "conductor"
        return Observation(
            topic="Loss mechanism",
            finding=f"The loss is consistent with {alone} loss alone over this "
            f"band, though a small contribution from the other mechanism could "
            f"not be distinguished from it.",
            evidence=f"Fit of a*sqrt(f) + b*f explains {100 * fit.quality:.1f}% of "
            f"the variation and puts {max(share, 100 - share):.0f}% on the "
            f"{alone} term.",
            basis="sqrt(f) and f are strongly correlated over a finite band, so a "
            "split this lopsided is not evidence that the smaller term is absent.",
        )

    crossover = fit.crossover_hz
    where = (
        f" The two contribute equally at {crossover / 1e9:.2f} GHz."
        if crossover is not None and f_hz[0] < crossover < f_hz[-1]
        else ""
    )
    dominant = "conductor" if conductor >= dielectric else "dielectric"

    return Observation(
        topic="Loss mechanism",
        finding=f"The loss is {dominant}-dominated at the top of the band: "
        f"{conductor:.2f} dB from the conductor and {dielectric:.2f} dB from the "
        f"dielectric.{where}",
        evidence=f"Fit of a*sqrt(f) + b*f explains {100 * fit.quality:.1f}% of the "
        f"variation; conductor takes {share:.0f}% of the total.",
        basis="Skin-effect loss rises as sqrt(f) and dielectric loss linearly "
        "(Hall & Heck ch. 5; Bogatin ch. 9).",
    )


def _describe_delay(network: NetworkFile, output: int, input_port: int) -> Observation | None:
    """Describe the group delay, if the sweep can resolve it."""
    try:
        result = group_delay(network, output, input_port)
    except SIToolkitError:
        return None

    mean_ps = round(result.mean_s * 1e12, 1) + 0.0  # kill IEEE-754 negative zero
    ripple_ps = result.ripple_s * 1e12
    flat = abs(result.ripple_s) < _FLAT_DELAY_FRACTION * abs(result.mean_s or 1.0)

    # Where the magnitude collapses the phase carries nothing, so a ripple made
    # of those points is a property of the null rather than of the path.
    strong = magnitude_db(network.s(output, input_port)) > _WEAK_SIGNAL_DB
    strong_ripple_ps: float | None = None
    if np.count_nonzero(strong) >= 2 and not np.all(strong):
        kept = result.seconds[strong]
        strong_ripple_ps = float(np.max(kept) - np.min(kept)) * 1e12

    if flat:
        finding = (
            f"Group delay is flat at {mean_ps:.1f} ps, so the path is "
            f"non-dispersive over this band."
        )
    elif strong_ripple_ps is not None and ripple_ps > 2 * strong_ripple_ps:
        finding = (
            f"Group delay varies by {ripple_ps:.1f} ps, but that is dominated by "
            f"frequencies where there is no signal to measure a phase from. Where "
            f"the magnitude is usable it varies by {strong_ripple_ps:.1f} ps."
        )
    else:
        finding = (
            f"Group delay averages {mean_ps:.1f} ps and varies by {ripple_ps:.1f} ps, "
            f"so the path is dispersive: different frequencies arrive at different times."
        )

    return Observation(
        topic="Delay",
        finding=finding,
        evidence=f"Mean {mean_ps:.1f} ps, peak-to-peak {ripple_ps:.1f} ps.",
        basis="Group delay as -(1/2pi) dphase/df (Pozar ch. 4); flatness judged "
        f"against {100 * _FLAT_DELAY_FRACTION:.0f}% of the mean.",
        verdict="info" if flat else "watch",
    )


def _describe_ripple(period_hz: float) -> Observation:
    """Turn a reflection ripple period into a round-trip time."""
    round_trip_ps = 1e12 / period_hz
    return Observation(
        topic="Structure",
        finding=f"The reflection repeats every {period_hz / 1e9:.3f} GHz, which means "
        f"two discontinuities {round_trip_ps:.0f} ps apart round trip.",
        evidence=f"Period {period_hz / 1e9:.3f} GHz; round trip = 1 / period.",
        basis="Periodic interference between two reflections; the time follows "
        "without assuming a propagation velocity.",
    )


def describe_comparison(comparison: Comparison) -> list[Observation]:
    """Describe how several networks differ, where that can be established.

    Returns
    -------
    list[Observation]
        Statements about which network is lossier, whether the gap grows with
        frequency, and whether the two can be compared numerically at all.
    """
    reference = comparison.reference.network_label
    observations: list[Observation] = []

    if not comparison.has_numeric_difference:
        observations.append(
            Observation(
                topic="Comparability",
                finding="These files share no sampled frequency, so they can be "
                "overlaid but not subtracted.",
                evidence=f"The difference is defined at 0 of "
                f"{len(comparison.frequency)} frequencies.",
                basis="A difference needs both curves to have a value at the same "
                "frequency; interpolation would supply one at the cost of "
                "inventing the points between those measured.",
                verdict="watch",
            )
        )
        return observations

    hz = comparison.frequency.hz
    for label, difference in comparison.difference_db().items():
        defined = np.isfinite(difference)
        if not defined.any():
            continue
        observations.append(_describe_one_difference(label, reference, hz, difference, defined))
    return observations


def _describe_one_difference(
    label: str,
    reference: str,
    hz: FloatArray,
    difference: FloatArray,
    defined: np.ndarray,
) -> Observation:
    """Describe how one network differs from the reference."""
    values = difference[defined]
    frequencies = hz[defined]
    mean = float(np.mean(values))
    worst_index = int(np.argmax(np.abs(values)))

    direction = "weaker" if mean < 0 else "stronger"
    # A gap that grows with frequency is a loss difference; one that oscillates
    # about zero is a length or impedance difference.
    slope = float(np.polyfit(frequencies, values, 1)[0]) * 1e9
    trend = (
        "and the gap widens with frequency, the signature of a loss difference"
        if abs(slope) > 0.01 and np.sign(slope) == np.sign(mean) and abs(mean) > 0.05
        else "with no consistent trend across the band"
    )

    return Observation(
        topic="Difference",
        finding=f"'{label}' is on average {abs(mean):.2f} dB {direction} than "
        f"'{reference}' {trend}.",
        evidence=f"Largest deviation {values[worst_index]:+.2f} dB at "
        f"{frequencies[worst_index] / 1e9:.3f} GHz, over "
        f"{int(np.count_nonzero(defined))} shared frequencies; "
        f"trend {slope:+.3f} dB/GHz.",
        basis="Difference of the two magnitudes in dB, at frequencies both files sampled.",
        verdict="info",
    )


# --------------------------------------------------- is the file trustworthy


def describe_passivity(network: NetworkFile) -> Observation | None:
    """Report whether the file ever delivers more power than it receives.

    Returns ``None`` when the file is passive throughout: a clean result is
    not worth a line, and a report that lists everything that is fine buries
    the one thing that is not.
    """
    report = check_passivity(network.s_matrix, network.frequency.hz)
    if report.is_passive:
        return None

    return Observation(
        topic="File quality",
        finding=f"The data is not passive at {report.offending_points} of "
        f"{report.total_points} points: it delivers up to "
        f"{report.excess_power_percent:.2f}% more power than it receives, worst "
        f"at {report.worst_at_hz / 1e9:.3f} GHz.",
        evidence=f"Largest singular value of S is {report.worst:.4f}, where a "
        f"passive network cannot exceed 1.",
        basis="Passivity as a quality check on measured or de-embedded data "
        "(IEEE Std 370-2020). Reading the frequency domain is unaffected; a "
        "time-domain simulation built on it can be unstable.",
        verdict="watch",
    )


def describe_reciprocity(network: NetworkFile) -> Observation | None:
    """Report whether the file transmits differently in each direction."""
    if network.n_ports < 2:
        return None

    report = check_reciprocity(network.s_matrix, network.frequency.hz)
    if report.is_reciprocal:
        return None

    return Observation(
        topic="File quality",
        finding=f"Transmission differs between the two directions by up to "
        f"{report.worst:.4f} in linear magnitude, worst at "
        f"{report.worst_at_hz / 1e9:.3f} GHz, which a passive structure cannot do.",
        evidence=f"max|Smn - Snm| = {report.worst:.4f} ({report.worst_db:.1f} dB).",
        basis="Reciprocity holds for any structure of ordinary passive materials, "
        "so a gap is a property of the measurement: calibration, connector "
        "repeatability, or drift between the two sweeps.",
        verdict="watch",
    )


# ------------------------------------------- normalizing and framing the loss


def describe_loss_per_delay(
    network: NetworkFile, output: int = 2, input_port: int = 1
) -> Observation | None:
    """Express the loss per nanosecond of delay, which transfers between boards."""
    try:
        delay = group_delay(network, output, input_port, strict=False)
        loss = insertion_loss_db(network, output=output, input_port=input_port)
    except SIToolkitError:
        return None

    mean_delay_ns = delay.mean_s * 1e9
    if mean_delay_ns <= _MIN_DELAY_NS:
        return None

    stop_ghz = network.frequency.stop_hz / 1e9
    per_ns = float(loss[-1]) / mean_delay_ns

    return Observation(
        topic="Loss, normalized",
        finding=f"That is {per_ns:.2f} dB per nanosecond of delay at "
        f"{stop_ghz:g} GHz, which can be held against any other interconnect "
        f"regardless of how long it is.",
        evidence=f"{loss[-1]:.2f} dB over {mean_delay_ns:.3f} ns of propagation delay.",
        basis="Normalizing by delay removes the length without requiring it to be known.",
    )


def describe_data_rates(
    network: NetworkFile, output: int = 2, input_port: int = 1
) -> Observation | None:
    """State the loss at the Nyquist frequency of common NRZ rates."""
    try:
        loss = insertion_loss_db(network, output=output, input_port=input_port)
    except SIToolkitError:
        return None

    quoted = loss_at_nyquist(network.frequency.hz, loss)
    if not quoted:
        return None

    parts = ", ".join(f"{rate} Gbps {value:.1f} dB" for rate, value in quoted)
    return Observation(
        topic="Usable rate",
        finding=f"At the Nyquist frequency of common NRZ rates the channel costs {parts}.",
        evidence=f"Insertion loss read at half each bit rate, within the "
        f"{network.frequency.stop_hz / 1e9:g} GHz the file covers.",
        basis="NRZ signalling puts its fundamental at half the bit rate, so that "
        "is where a link budget is spent. Raw channel figures, with no "
        "equalization assumed.",
    )


def describe_deviation(
    network: NetworkFile, output: int = 2, input_port: int = 1
) -> Observation | None:
    """Report how much of the loss is structure rather than smooth attenuation."""
    try:
        loss = insertion_loss_db(network, output=output, input_port=input_port)
        fit = fit_attenuation(network.frequency.hz, loss)
    except SIToolkitError:
        return None

    ghz = network.frequency.ghz
    at_ghz = float(ghz[int(np.argmax(np.abs(fit.deviation_db)))])
    clean = fit.rms_db < _CLEAN_DEVIATION_DB
    judgement = (
        "so the loss is almost entirely smooth attenuation and the structure is clean"
        if clean
        else "so a noticeable part of the loss is structure rather than attenuation"
    )

    return Observation(
        topic="Loss deviation",
        finding=f"Insertion loss departs from its fitted trend by "
        f"{fit.rms_db:.3f} dB rms, peaking at {fit.peak_db:.2f} dB near "
        f"{at_ghz:.2f} GHz, {judgement}.",
        evidence=f"Fitted attenuation {fit.formula()} with f in GHz, explaining "
        f"{100 * fit.quality:.1f}% of the variation.",
        basis="Insertion loss deviation against the four-term fitted attenuation "
        "of IEEE Std 802.3, which separates resonances and reflections from the "
        "smooth loss trend.",
        verdict="info" if clean else "watch",
    )
