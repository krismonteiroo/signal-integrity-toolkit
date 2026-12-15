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

Two languages
-------------
The sentences come from :mod:`si_toolkit.i18n` rather than being written
inline, so the same reading can be rendered in English or Portuguese. Only
the connecting prose moves: "return loss", "group delay" and the parameter
names stay in English in both, because that is how they are written on a
Portuguese-language datasheet too.

Numbers are formatted here and substituted into the template, not formatted by
it. The decision to quote a return loss to one decimal and a frequency to
three belongs with the physics, not with the wording.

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
from si_toolkit.core.length import estimate_length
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
from si_toolkit.i18n import DEFAULT_LANGUAGE, Language, translate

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
    "describe_length",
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
#: them says so. The third element names the phrase in the text catalogue
#: rather than holding it, so the band reads in whichever language is asked
#: for.
_RETURN_LOSS_BANDS: tuple[tuple[float, Verdict, str], ...] = (
    (20.0, "good", "obs.match.band.good"),
    (15.0, "watch", "obs.match.band.acceptable"),
    (10.0, "watch", "obs.match.band.visible"),
    (0.0, "poor", "obs.match.band.severe"),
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
        What the statement is about: ``"Match"``, ``"Loss"``, and so on,
        already rendered in the language it was asked for.
    finding
        The sentence itself, in the terms an engineer would use.
    evidence
        The numbers it was derived from, so the reader can check it.
    basis
        The criterion or reference behind it, named so a convention is never
        mistaken for a measurement.
    verdict
        How it should be read at a glance. A stable English token, not display
        text: the page maps it to an icon.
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
    network: NetworkFile,
    *,
    output: int = 2,
    input_port: int = 1,
    language: Language = DEFAULT_LANGUAGE,
) -> list[Observation]:
    """Describe one network in the terms an engineer would use.

    Parameters
    ----------
    network
        The network to describe.
    output, input_port
        The transmission path to analyse, one-based. Ignored for a one-port.
    language
        Which language to write the sentences in.

    Returns
    -------
    list[Observation]
        Statements about the match, the loss, its mechanisms, any periodic
        structure and the delay. Empty topics are simply absent rather than
        reported as "none found".
    """
    observations: list[Observation] = []

    # Whether the file can be trusted comes before anything read from it.
    for check in (
        describe_passivity(network, language=language),
        describe_reciprocity(network, language=language),
    ):
        if check is not None:
            observations.append(check)

    observations.append(_describe_match(network, language))

    if network.n_ports > 1:
        observations += _describe_transmission(network, output, input_port, language)
        for extra in (
            describe_loss_per_delay(network, output, input_port, language=language),
            describe_data_rates(network, output, input_port, language=language),
            describe_deviation(network, output, input_port, language=language),
        ):
            if extra is not None:
                observations.append(extra)

    reflection_period = ripple_period_hz(network.frequency.hz, magnitude_db(network.s(1, 1)))
    if reflection_period is not None:
        observations.append(_describe_ripple(reflection_period, language))

    return observations


def _match_band(worst_db: float) -> tuple[Verdict, str]:
    """Return the working-convention band a return loss falls into."""
    for threshold, verdict, meaning_key in _RETURN_LOSS_BANDS:
        if worst_db >= threshold:
            return verdict, meaning_key
    return _RETURN_LOSS_BANDS[-1][1], _RETURN_LOSS_BANDS[-1][2]


def _describe_match(network: NetworkFile, language: Language) -> Observation:
    """Judge the worst return loss against the usual working conventions."""
    values = return_loss_db(network, 1)
    worst_index = int(np.argmin(values))
    worst = float(values[worst_index])
    at_ghz = float(network.frequency.hz[worst_index] / 1e9)

    if worst >= -DEFAULT_DB_FLOOR:
        return Observation(
            topic=translate("obs.topic.match", language),
            finding=translate("obs.match.zero.finding", language),
            evidence=translate("obs.match.zero.evidence", language),
            basis=translate("obs.match.zero.basis", language),
            verdict="good",
        )

    verdict, meaning_key = _match_band(worst)
    reflected = 100.0 * 10.0 ** (-worst / 10.0)
    return Observation(
        topic=translate("obs.topic.match", language),
        finding=translate(
            "obs.match.finding",
            language,
            worst=f"{worst:.1f}",
            at_ghz=f"{at_ghz:.3f}",
            meaning=translate(meaning_key, language),
        ),
        evidence=translate("obs.match.evidence", language, reflected=f"{reflected:.1f}"),
        basis=translate("obs.match.basis", language),
        verdict=verdict,
    )


def _describe_transmission(
    network: NetworkFile, output: int, input_port: int, language: Language
) -> list[Observation]:
    """Describe the loss on one path, and what it is made of."""
    try:
        loss = insertion_loss_db(network, output=output, input_port=input_port)
    except SIToolkitError:
        return []

    frequency = network.frequency
    name = f"S{output}{input_port}"
    topic = translate("obs.topic.loss", language)
    mechanism = translate("obs.topic.loss_mechanism", language)

    observations = [
        Observation(
            topic=topic,
            finding=translate(
                "obs.loss.finding",
                language,
                name=name,
                stop_db=f"{loss[-1]:.2f}",
                stop_ghz=f"{frequency.stop_hz / 1e9:g}",
            ),
            evidence=translate(
                "obs.loss.evidence",
                language,
                start_db=f"{loss[0]:.2f}",
                start_ghz=f"{frequency.start_hz / 1e9:g}",
                stop_db=f"{loss[-1]:.2f}",
            ),
            basis=translate("obs.loss.basis", language),
        )
    ]

    observations.append(_describe_loss_split(network, frequency.hz, loss, name, language))

    mismatch = mismatch_loss_db(network, 1)
    dissipated = float(loss[-1] - mismatch[-1])
    if abs(dissipated) < 0.05:
        observations.append(
            Observation(
                topic=mechanism,
                finding=translate("obs.lossless.finding", language),
                evidence=translate(
                    "obs.lossless.evidence",
                    language,
                    mismatch=f"{mismatch[-1]:.2f}",
                    total=f"{loss[-1]:.2f}",
                ),
                basis=translate("obs.lossless.basis", language),
            )
        )
    elif mismatch[-1] > 0.05:
        observations.append(
            Observation(
                topic=mechanism,
                finding=translate(
                    "obs.mismatch.finding",
                    language,
                    total=f"{loss[-1]:.2f}",
                    mismatch=f"{mismatch[-1]:.2f}",
                    dissipated=f"{dissipated:.2f}",
                ),
                evidence=translate(
                    "obs.mismatch.evidence", language, mismatch=f"{mismatch[-1]:.2f}"
                ),
                basis=translate("obs.mismatch.basis", language),
            )
        )

    null = _describe_null(network, output, input_port, language)
    if null is not None:
        observations.append(null)

    delay = _describe_delay(network, output, input_port, language)
    if delay is not None:
        observations.append(delay)
    return observations


def _describe_null(
    network: NetworkFile, output: int, input_port: int, language: Language
) -> Observation | None:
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
        topic=translate("obs.topic.resonance", language),
        finding=translate(
            "obs.null.finding", language, at_ghz=f"{at_ghz:.3f}", depth=f"{depth:.1f}"
        ),
        evidence=translate(
            "obs.null.evidence",
            language,
            name=f"S{output}{input_port}",
            value=f"{magnitude[deepest]:.1f}",
            at_ghz=f"{at_ghz:.3f}",
            median=f"{np.median(magnitude):.1f}",
        ),
        basis=translate("obs.null.basis", language, depth=f"{_NULL_DEPTH_DB:.0f}"),
        verdict="watch",
    )


def _describe_loss_split(
    network: NetworkFile,
    f_hz: FloatArray,
    loss_db: FloatArray,
    name: str,
    language: Language,
) -> Observation:
    """Report how much of the loss is conductor and how much dielectric."""
    fit = fit_loss_mechanisms(f_hz, loss_db)
    topic = translate("obs.topic.loss_mechanism", language)

    if not fit.describes_a_line:
        return Observation(
            topic=topic,
            finding=translate("obs.split.nofit.finding", language, name=name),
            evidence=(
                translate("obs.split.nofit.evidence_none", language)
                if fit.quality <= 0
                else translate(
                    "obs.split.nofit.evidence_some",
                    language,
                    quality=f"{100 * fit.quality:.0f}",
                )
            ),
            basis=translate(
                "obs.split.nofit.basis", language, minimum=f"{100 * _MIN_FIT_QUALITY:.0f}"
            ),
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
        alone = translate(
            "obs.split.dielectric" if dielectric > conductor else "obs.split.conductor",
            language,
        )
        return Observation(
            topic=topic,
            finding=translate("obs.split.lopsided.finding", language, alone=alone),
            evidence=translate(
                "obs.split.lopsided.evidence",
                language,
                quality=f"{100 * fit.quality:.1f}",
                share=f"{max(share, 100 - share):.0f}",
                alone=alone,
            ),
            basis=translate("obs.split.lopsided.basis", language),
        )

    crossover = fit.crossover_hz
    where = (
        translate("obs.split.where", language, crossover=f"{crossover / 1e9:.2f}")
        if crossover is not None and f_hz[0] < crossover < f_hz[-1]
        else ""
    )
    dominant = translate(
        "obs.split.conductor" if conductor >= dielectric else "obs.split.dielectric",
        language,
    )

    return Observation(
        topic=topic,
        finding=translate(
            "obs.split.finding",
            language,
            dominant=dominant,
            conductor=f"{conductor:.2f}",
            dielectric=f"{dielectric:.2f}",
            where=where,
        ),
        evidence=translate(
            "obs.split.evidence",
            language,
            quality=f"{100 * fit.quality:.1f}",
            share=f"{share:.0f}",
        ),
        basis=translate("obs.split.basis", language),
    )


def _describe_delay(
    network: NetworkFile, output: int, input_port: int, language: Language
) -> Observation | None:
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
        finding = translate("obs.delay.flat", language, mean=f"{mean_ps:.1f}")
    elif strong_ripple_ps is not None and ripple_ps > 2 * strong_ripple_ps:
        finding = translate(
            "obs.delay.null_dominated",
            language,
            ripple=f"{ripple_ps:.1f}",
            strong=f"{strong_ripple_ps:.1f}",
        )
    else:
        finding = translate(
            "obs.delay.dispersive",
            language,
            mean=f"{mean_ps:.1f}",
            ripple=f"{ripple_ps:.1f}",
        )

    return Observation(
        topic=translate("obs.topic.delay", language),
        finding=finding,
        evidence=translate(
            "obs.delay.evidence", language, mean=f"{mean_ps:.1f}", ripple=f"{ripple_ps:.1f}"
        ),
        basis=translate("obs.delay.basis", language, fraction=f"{100 * _FLAT_DELAY_FRACTION:.0f}"),
        verdict="info" if flat else "watch",
    )


def _describe_ripple(period_hz: float, language: Language) -> Observation:
    """Turn a reflection ripple period into a round-trip time."""
    round_trip_ps = 1e12 / period_hz
    return Observation(
        topic=translate("obs.topic.structure", language),
        finding=translate(
            "obs.ripple.finding",
            language,
            period=f"{period_hz / 1e9:.3f}",
            round_trip=f"{round_trip_ps:.0f}",
        ),
        evidence=translate("obs.ripple.evidence", language, period=f"{period_hz / 1e9:.3f}"),
        basis=translate("obs.ripple.basis", language),
    )


def describe_comparison(
    comparison: Comparison, *, language: Language = DEFAULT_LANGUAGE
) -> list[Observation]:
    """Describe how several networks differ, where that can be established.

    Parameters
    ----------
    comparison
        The comparison to read.
    language
        Which language to write the sentences in.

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
                topic=translate("obs.topic.comparability", language),
                finding=translate("obs.incomparable.finding", language),
                evidence=translate(
                    "obs.incomparable.evidence", language, points=len(comparison.frequency)
                ),
                basis=translate("obs.incomparable.basis", language),
                verdict="watch",
            )
        )
        return observations

    hz = comparison.frequency.hz
    for label, difference in comparison.difference_db().items():
        defined = np.isfinite(difference)
        if not defined.any():
            continue
        observations.append(
            _describe_one_difference(label, reference, hz, difference, defined, language)
        )
    return observations


def _describe_one_difference(
    label: str,
    reference: str,
    hz: FloatArray,
    difference: FloatArray,
    defined: np.ndarray,
    language: Language,
) -> Observation:
    """Describe how one network differs from the reference."""
    values = difference[defined]
    frequencies = hz[defined]
    mean = float(np.mean(values))
    worst_index = int(np.argmax(np.abs(values)))

    direction = translate(
        "obs.difference.weaker" if mean < 0 else "obs.difference.stronger", language
    )
    # A gap that grows with frequency is a loss difference; one that oscillates
    # about zero is a length or impedance difference.
    slope = float(np.polyfit(frequencies, values, 1)[0]) * 1e9
    widens = abs(slope) > 0.01 and np.sign(slope) == np.sign(mean) and abs(mean) > 0.05
    trend = translate(
        "obs.difference.trend_widens" if widens else "obs.difference.trend_none", language
    )

    return Observation(
        topic=translate("obs.topic.difference", language),
        finding=translate(
            "obs.difference.finding",
            language,
            label=label,
            mean=f"{abs(mean):.2f}",
            direction=direction,
            reference=reference,
            trend=trend,
        ),
        evidence=translate(
            "obs.difference.evidence",
            language,
            worst=f"{values[worst_index]:+.2f}",
            at_ghz=f"{frequencies[worst_index] / 1e9:.3f}",
            points=int(np.count_nonzero(defined)),
            slope=f"{slope:+.3f}",
        ),
        basis=translate("obs.difference.basis", language),
        verdict="info",
    )


# --------------------------------------------------- is the file trustworthy


def describe_passivity(
    network: NetworkFile, *, language: Language = DEFAULT_LANGUAGE
) -> Observation | None:
    """Report whether the file ever delivers more power than it receives.

    Returns ``None`` when the file is passive throughout: a clean result is
    not worth a line, and a report that lists everything that is fine buries
    the one thing that is not.
    """
    report = check_passivity(network.s_matrix, network.frequency.hz)
    if report.is_passive:
        return None

    return Observation(
        topic=translate("obs.topic.file_quality", language),
        finding=translate(
            "obs.passivity.finding",
            language,
            offending=report.offending_points,
            total=report.total_points,
            excess=f"{report.excess_power_percent:.2f}",
            at_ghz=f"{report.worst_at_hz / 1e9:.3f}",
        ),
        evidence=translate("obs.passivity.evidence", language, worst=f"{report.worst:.4f}"),
        basis=translate("obs.passivity.basis", language),
        verdict="watch",
    )


def describe_reciprocity(
    network: NetworkFile, *, language: Language = DEFAULT_LANGUAGE
) -> Observation | None:
    """Report whether the file transmits differently in each direction."""
    if network.n_ports < 2:
        return None

    report = check_reciprocity(network.s_matrix, network.frequency.hz)
    if report.is_reciprocal:
        return None

    return Observation(
        topic=translate("obs.topic.file_quality", language),
        finding=translate(
            "obs.reciprocity.finding",
            language,
            worst=f"{report.worst:.4f}",
            at_ghz=f"{report.worst_at_hz / 1e9:.3f}",
        ),
        evidence=translate(
            "obs.reciprocity.evidence",
            language,
            worst=f"{report.worst:.4f}",
            worst_db=f"{report.worst_db:.1f}",
        ),
        basis=translate("obs.reciprocity.basis", language),
        verdict="watch",
    )


# ------------------------------------------- normalizing and framing the loss


def describe_loss_per_delay(
    network: NetworkFile,
    output: int = 2,
    input_port: int = 1,
    *,
    language: Language = DEFAULT_LANGUAGE,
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
        topic=translate("obs.topic.loss_normalized", language),
        finding=translate(
            "obs.per_delay.finding",
            language,
            per_ns=f"{per_ns:.2f}",
            stop_ghz=f"{stop_ghz:g}",
        ),
        evidence=translate(
            "obs.per_delay.evidence",
            language,
            loss=f"{loss[-1]:.2f}",
            delay=f"{mean_delay_ns:.3f}",
        ),
        basis=translate("obs.per_delay.basis", language),
    )


def describe_data_rates(
    network: NetworkFile,
    output: int = 2,
    input_port: int = 1,
    *,
    language: Language = DEFAULT_LANGUAGE,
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
        topic=translate("obs.topic.usable_rate", language),
        finding=translate("obs.rates.finding", language, parts=parts),
        evidence=translate(
            "obs.rates.evidence",
            language,
            stop_ghz=f"{network.frequency.stop_hz / 1e9:g}",
        ),
        basis=translate("obs.rates.basis", language),
    )


def describe_length(
    network: NetworkFile,
    eps_eff: float,
    known_length_m: float | None = None,
    output: int = 2,
    input_port: int = 1,
    *,
    language: Language = DEFAULT_LANGUAGE,
) -> Observation | None:
    """Say what the group delay implies about the structure's geometry.

    Not part of :func:`describe_network`, because it cannot be: a length
    needs a permittivity to be assumed and the file does not carry one. The
    page asks for it and calls this.
    """
    try:
        delay = group_delay(network, output, input_port, strict=False)
        estimate = estimate_length(delay.mean_s, eps_eff, known_length_m)
    except SIToolkitError:
        return None

    implied_mm = estimate.implied_length_m * 1e3

    if estimate.implied_eps_eff is None:
        return Observation(
            topic=translate("obs.topic.length", language),
            finding=translate(
                "obs.length.finding",
                language,
                length=f"{implied_mm:.2f}",
                eps=f"{eps_eff:g}",
            ),
            evidence=translate(
                "obs.length.evidence",
                language,
                delay=f"{delay.mean_s * 1e12:.1f}",
                velocity=f"{100 / eps_eff**0.5:.1f}",
            ),
            basis=translate("obs.length.basis", language),
        )

    gap = estimate.discrepancy or 0.0
    return Observation(
        topic=translate("obs.topic.length", language),
        finding=translate(
            "obs.length.compared",
            language,
            length=f"{implied_mm:.2f}",
            known=f"{(known_length_m or 0.0) * 1e3:.2f}",
            gap=f"{100 * gap:+.1f}",
            eps=f"{estimate.implied_eps_eff:.2f}",
        ),
        evidence=translate(
            "obs.length.compared_evidence",
            language,
            delay=f"{delay.mean_s * 1e12:.1f}",
            assumed=f"{eps_eff:g}",
        ),
        basis=translate("obs.length.compared_basis", language),
        verdict="good" if estimate.agrees else "watch",
    )


def describe_deviation(
    network: NetworkFile,
    output: int = 2,
    input_port: int = 1,
    *,
    language: Language = DEFAULT_LANGUAGE,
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
    judgement = translate("obs.deviation.clean" if clean else "obs.deviation.structured", language)

    return Observation(
        topic=translate("obs.topic.loss_deviation", language),
        finding=translate(
            "obs.deviation.finding",
            language,
            rms=f"{fit.rms_db:.3f}",
            peak=f"{fit.peak_db:.2f}",
            at_ghz=f"{at_ghz:.2f}",
            judgement=judgement,
        ),
        evidence=translate(
            "obs.deviation.evidence",
            language,
            formula=fit.formula(),
            quality=f"{100 * fit.quality:.1f}",
        ),
        basis=translate("obs.deviation.basis", language),
        verdict="info" if clean else "watch",
    )
