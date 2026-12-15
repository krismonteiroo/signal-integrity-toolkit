"""Tests for the written reading of a device.

The loss decomposition is the only real inference this module makes, so it is
tested against a dataset whose coefficients are known exactly: the shipped
lossy line was generated from a specific skin-effect coefficient and loss
tangent, and the fit has to recover them. That is a closed-form check, not a
comparison against another implementation of the same guess.

The rest of the tests are about restraint: that a model which does not fit is
reported as not fitting, that a split which cannot be separated is not stated
as though it could, and that the dB floor is never read out as a measurement.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from si_toolkit.core.compare import compare
from si_toolkit.core.interpret import (
    Observation,
    describe_comparison,
    describe_network,
    fit_loss_mechanisms,
    ripple_period_hz,
)
from si_toolkit.core.metrics import (
    check_passivity,
    check_reciprocity,
    fit_attenuation,
    loss_at_nyquist,
)
from si_toolkit.core.models import NetworkFile
from si_toolkit.core.reference import SPEED_OF_LIGHT, uniform_line_network
from si_toolkit.core.sparam import insertion_loss_db, magnitude_db
from si_toolkit.errors import AnalysisError
from si_toolkit.io.loader import load_network

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"

# The exact parameters 01__generate_datasets.py used for the lossy line.
EPS_EFF = 3.6
CONDUCTOR_LOSS = 3.256e-5  # Np / (m sqrt(Hz))
TAN_DELTA = 0.02
LENGTH_M = 0.010
NEPER_TO_DB = 8.685889638


def expected_coefficients() -> tuple[float, float]:
    """Return the a and b the lossy dataset was built from.

    ``IL_dB = 8.686 * (kc*sqrt(f) + beta*tand/2) * l`` with
    ``beta = 2*pi*f*sqrt(eps_eff)/c``, so the two terms are exactly
    ``a*sqrt(f)`` and ``b*f``.
    """
    a = NEPER_TO_DB * CONDUCTOR_LOSS * LENGTH_M
    beta_per_hz = 2 * np.pi * np.sqrt(EPS_EFF) / SPEED_OF_LIGHT
    b = NEPER_TO_DB * beta_per_hz * (TAN_DELTA / 2) * LENGTH_M
    return (a, b)


def topics(observations: Sequence[Observation]) -> list[str]:
    """Return the topics present, for asserting what was and was not said."""
    return [item.topic for item in observations]


def finding_for(observations: Sequence[Observation], topic: str) -> str:
    """Return the sentence written about one topic."""
    for item in observations:
        if item.topic == topic:
            return item.finding
    raise AssertionError(f"no observation about {topic!r} in {topics(observations)}")


# ------------------------------------------- the loss decomposition


def test_the_fit_recovers_the_coefficients_the_data_was_built_from() -> None:
    """The anchor: both terms are known exactly, so the fit must find them."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    a_true, b_true = expected_coefficients()

    fit = fit_loss_mechanisms(
        network.frequency.hz, insertion_loss_db(network, output=2, input_port=1)
    )

    assert fit.conductor == pytest.approx(a_true, rel=1e-3)
    assert fit.dielectric == pytest.approx(b_true, rel=1e-3)
    assert fit.quality > 0.999


def test_the_crossover_matches_the_closed_form() -> None:
    """The two mechanisms are equal at (a/b)^2, which is 6.70 GHz here."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    a_true, b_true = expected_coefficients()

    fit = fit_loss_mechanisms(
        network.frequency.hz, insertion_loss_db(network, output=2, input_port=1)
    )

    assert fit.crossover_hz is not None
    assert fit.crossover_hz == pytest.approx((a_true / b_true) ** 2, rel=1e-3)
    assert fit.crossover_hz == pytest.approx(6.70e9, rel=0.01)


def test_the_two_contributions_sum_to_the_measured_loss() -> None:
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    loss = insertion_loss_db(network, output=2, input_port=1)

    fit = fit_loss_mechanisms(network.frequency.hz, loss)

    assert fit.conductor_db_at_stop + fit.dielectric_db_at_stop == pytest.approx(loss[-1], rel=1e-3)


def test_coefficients_are_never_negative() -> None:
    """Neither mechanism can return energy, so the fit is constrained."""
    f_hz = np.linspace(1e9, 20e9, 200)
    falling = np.linspace(5.0, 1.0, 200)  # physically impossible for a passive line

    fit = fit_loss_mechanisms(f_hz, falling)

    assert fit.conductor >= 0.0
    assert fit.dielectric >= 0.0


def test_a_resonator_is_reported_as_not_fitting_the_model() -> None:
    """Report the misfit rather than quoting coefficients from a bad model.

    A number from a model that does not describe the data is worse than no
    number, because it looks like a measurement.
    """
    network = load_network(DATA_DIR / "resonator_stub_10ghz.s2p")

    fit = fit_loss_mechanisms(
        network.frequency.hz, insertion_loss_db(network, output=2, input_port=1)
    )

    assert not fit.describes_a_line
    assert "does not follow the loss shape" in finding_for(
        describe_network(network), "Loss mechanism"
    )


def test_a_fit_needs_more_points_than_coefficients() -> None:
    with pytest.raises(AnalysisError, match="at least 3 points"):
        fit_loss_mechanisms(np.array([1e9, 2e9]), np.array([0.1, 0.2]))


def test_a_lopsided_split_is_not_claimed_as_an_absence() -> None:
    """sqrt(f) and f are collinear over a band, so one term can hide the other.

    A purely dielectric line must not be reported as having exactly zero
    conductor loss, because the fit cannot establish that.
    """
    f_hz = np.arange(1, 401, dtype=np.float64) * 50e6
    network = NetworkFile(
        uniform_line_network(f_hz, length_m=0.05, eps_eff=EPS_EFF, tan_delta=0.02),
        Path("dielectric_only.s2p"),
        label="dielectric_only",
    )

    finding = finding_for(describe_network(network), "Loss mechanism")

    assert "consistent with dielectric loss alone" in finding
    assert "could not be distinguished" in finding


# ---------------------------------------------------- ripple and structure


def test_the_ripple_period_gives_the_round_trip_time() -> None:
    """A 50 mm line ripples at vp/2l, so the round trip is 2l/vp."""
    network = load_network(DATA_DIR / "line_mismatched_50mm.s2p")
    phase_velocity = SPEED_OF_LIGHT / np.sqrt(EPS_EFF)
    expected_round_trip = 2 * 0.050 / phase_velocity

    period = ripple_period_hz(network.frequency.hz, magnitude_db(network.s(1, 1)))

    assert period is not None
    assert 1.0 / period == pytest.approx(expected_round_trip, rel=0.02)
    assert "633 ps apart round trip" in finding_for(describe_network(network), "Structure")


def test_a_smooth_response_has_no_ripple_to_report() -> None:
    """Inventing a period for a curve without one would invent a structure."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    assert ripple_period_hz(network.frequency.hz, magnitude_db(network.s(2, 1))) is None
    assert "Structure" not in topics(describe_network(network))


def test_a_deep_null_is_reported_where_it_is() -> None:
    """A resonator is defined by where it stops transmitting."""
    network = load_network(DATA_DIR / "resonator_stub_10ghz.s2p")

    finding = finding_for(describe_network(network), "Resonance")

    assert "10.000 GHz" in finding
    assert "collapses" in finding


def test_a_plain_line_has_no_resonance_to_report() -> None:
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    assert "Resonance" not in topics(describe_network(network))


# ------------------------------------------------------------ the match


def test_a_mismatch_is_judged_against_a_named_convention() -> None:
    network = load_network(DATA_DIR / "line_mismatched_50mm.s2p")
    observations = describe_network(network)

    finding = finding_for(observations, "Match")
    basis = next(item for item in observations if item.topic == "Match").basis

    assert "8.3 dB" in finding
    assert "severe mismatch" in finding
    assert "convention, not an applied standard" in basis


def test_the_db_floor_is_never_read_out_as_a_measurement() -> None:
    """S11 of exactly zero must not become "300 dB of return loss"."""
    network = load_network(DATA_DIR / "line_ideal_10mm.s2p")

    finding = finding_for(describe_network(network), "Match")

    assert "300" not in finding
    assert "does not reflect at all" in finding


def test_a_lossless_mismatch_is_named_as_reflection_not_dissipation() -> None:
    network = load_network(DATA_DIR / "line_mismatched_50mm.s2p")

    findings = " ".join(
        item.finding for item in describe_network(network) if item.topic == "Loss mechanism"
    )

    assert "what is missing was reflected" in findings


# ------------------------------------------------------------- the delay


def test_a_pure_delay_is_called_non_dispersive() -> None:
    network = load_network(DATA_DIR / "line_ideal_10mm.s2p")

    assert "non-dispersive" in finding_for(describe_network(network), "Delay")


def test_a_rippled_delay_is_called_dispersive() -> None:
    network = load_network(DATA_DIR / "line_mismatched_50mm.s2p")

    assert "dispersive" in finding_for(describe_network(network), "Delay")


def test_a_delay_ripple_made_of_nulls_says_so() -> None:
    """Calling a resonator dispersive would blame the path for the null."""
    network = load_network(DATA_DIR / "resonator_stub_10ghz.s2p")

    finding = finding_for(describe_network(network), "Delay")

    assert "no signal to measure a phase from" in finding
    assert "Where the magnitude is usable" in finding


# -------------------------------------------------------- comparisons


def test_a_comparison_without_shared_frequencies_says_so() -> None:
    fine = NetworkFile(
        uniform_line_network(
            np.arange(1, 401, dtype=np.float64) * 50e6, length_m=0.01, eps_eff=EPS_EFF
        ),
        Path("fine.s2p"),
        label="fine",
    )
    offset = NetworkFile(
        uniform_line_network(
            np.arange(1, 301, dtype=np.float64) * 50e6 + 25e6, length_m=0.01, eps_eff=EPS_EFF
        ),
        Path("offset.s2p"),
        label="offset",
    )

    finding = finding_for(describe_comparison(compare([fine, offset], 2, 1)), "Comparability")

    assert "overlaid but not subtracted" in finding


def test_a_loss_difference_is_named_as_one() -> None:
    """A gap that widens with frequency is the signature of a loss difference."""
    ideal = load_network(DATA_DIR / "line_ideal_10mm.s2p")
    lossy = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    finding = finding_for(describe_comparison(compare([ideal, lossy], 2, 1)), "Difference")

    assert "weaker" in finding
    assert "gap widens with frequency" in finding


def test_an_identical_pair_shows_no_difference() -> None:
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    finding = finding_for(describe_comparison(compare([network, network], 2, 1)), "Difference")

    assert "0.00 dB" in finding
    assert "no consistent trend" in finding


# ------------------------------------------------- the shape of the output


def test_every_observation_carries_its_evidence_and_basis() -> None:
    """A sentence without the numbers behind it is an opinion."""
    network = load_network(DATA_DIR / "line_mismatched_50mm.s2p")

    for item in describe_network(network):
        assert item.topic
        assert item.finding
        assert item.evidence, f"{item.topic} has no evidence"
        assert item.basis, f"{item.topic} has no basis"
        assert item.verdict in {"good", "watch", "poor", "info"}


def test_a_one_port_is_described_without_a_transmission() -> None:
    network = load_network(DATA_DIR / "termination_60ohm.s1p")

    observations = describe_network(network)

    assert "Match" in topics(observations)
    assert "Loss" not in topics(observations)


# ----------------------------------------------- is the file trustworthy


def test_a_clean_file_raises_no_quality_complaint() -> None:
    """A report that lists everything that is fine buries what is not."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    assert "File quality" not in topics(describe_network(network))


def test_a_file_that_gains_power_is_reported() -> None:
    """A passive structure cannot deliver more power than it receives."""
    base = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    hot = base.network.copy()
    hot.s = hot.s * 1.05  # 5% too much everywhere
    network = NetworkFile(hot, Path("hot.s2p"), label="hot")

    report = check_passivity(network.s_matrix, network.frequency.hz)
    finding = finding_for(describe_network(network), "File quality")

    assert not report.is_passive
    assert report.worst > 1.0
    assert "not passive" in finding


def test_a_file_that_transmits_differently_each_way_is_reported() -> None:
    """Reciprocity holds for passive materials, so a gap is a measurement issue."""
    base = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    skewed = base.network.copy()
    # Scaled down, not up: scaling up would also break passivity and the
    # passivity complaint would mask the one being tested.
    skewed.s[:, 0, 1] = skewed.s[:, 0, 1] * 0.98
    network = NetworkFile(skewed, Path("skewed.s2p"), label="skewed")

    report = check_reciprocity(network.s_matrix, network.frequency.hz)
    quality = [item.finding for item in describe_network(network) if item.topic == "File quality"]

    assert not report.is_reciprocal
    assert check_passivity(network.s_matrix, network.frequency.hz).is_passive
    assert any("differs between the two directions" in finding for finding in quality)


def test_a_synthetic_line_is_passive_and_reciprocal() -> None:
    network = load_network(DATA_DIR / "line_mismatched_50mm.s2p")

    assert check_passivity(network.s_matrix, network.frequency.hz).is_passive
    assert check_reciprocity(network.s_matrix, network.frequency.hz).is_reciprocal


# ------------------------------------------ normalized and framed loss


def test_loss_is_also_reported_per_nanosecond_of_delay() -> None:
    """The lossy line is 1.091 dB over 63.289 ps, so 17.24 dB/ns."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    finding = finding_for(describe_network(network), "Loss, normalized")

    assert "dB per nanosecond" in finding
    assert "17.2" in finding


def test_the_loss_is_quoted_at_nyquist_of_common_rates() -> None:
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    pairs = loss_at_nyquist(
        network.frequency.hz, insertion_loss_db(network, output=2, input_port=1)
    )
    rates = [rate for rate, _ in pairs]

    assert rates == [10, 16, 25, 28]  # 56 Gbps needs 28 GHz, beyond this file
    assert all(0.0 < value < 2.0 for _, value in pairs)


def test_rates_beyond_the_measured_band_are_not_extrapolated() -> None:
    """Quoting a loss the file does not cover would be inventing it."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    pairs = loss_at_nyquist(
        network.frequency.hz, insertion_loss_db(network, output=2, input_port=1)
    )

    assert 56 not in [rate for rate, _ in pairs]
    assert network.frequency.stop_hz < 56e9 / 2


# ------------------------------------------------ insertion loss deviation


def test_a_smooth_line_has_almost_no_deviation() -> None:
    """The lossy line is pure attenuation, so nothing should be left over."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    fit = fit_attenuation(network.frequency.hz, insertion_loss_db(network, output=2, input_port=1))

    assert fit.quality > 0.999
    assert fit.rms_db < 0.01
    assert "structure is clean" in finding_for(describe_network(network), "Loss deviation")


def test_a_resonator_leaves_a_large_deviation() -> None:
    """A null is exactly the kind of structure the fitted trend cannot absorb."""
    smooth = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    resonant = load_network(DATA_DIR / "resonator_stub_10ghz.s2p")

    clean = fit_attenuation(smooth.frequency.hz, insertion_loss_db(smooth, output=2, input_port=1))
    rough = fit_attenuation(
        resonant.frequency.hz, insertion_loss_db(resonant, output=2, input_port=1)
    )

    assert rough.rms_db > 10 * clean.rms_db
    assert "structure rather than attenuation" in finding_for(
        describe_network(resonant), "Loss deviation"
    )


def test_the_fitted_trend_is_reported_as_a_formula() -> None:
    """The reader must be able to check the fit, not just trust it."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    observations = describe_network(network)
    evidence = next(item for item in observations if item.topic == "Loss deviation").evidence

    assert "sqrt(f)" in evidence
    assert "f^2" in evidence
    assert "GHz" in evidence


def test_the_attenuation_fit_needs_enough_points() -> None:
    with pytest.raises(AnalysisError, match="at least 5 points"):
        fit_attenuation(np.array([1e9, 2e9, 3e9]), np.array([0.1, 0.2, 0.3]))


# ------------------------------------------------------ the second language


def numbers_in(text: str) -> list[str]:
    """Return every number a sentence quotes, in the order it quotes them."""
    return re.findall(r"[-+]?\d+(?:\.\d+)?", text)


def rendered(observations: Sequence[Observation]) -> str:
    """Return everything an observation list would put on screen."""
    return " ".join(
        f"{item.topic} {item.finding} {item.evidence} {item.basis}" for item in observations
    )


def test_the_reading_is_written_in_the_language_asked_for() -> None:
    """The whole point: a Portuguese reader gets Portuguese sentences."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    portuguese = rendered(describe_network(network, language="pt"))

    assert "Mecanismo de perda" in portuguese
    assert "Loss mechanism" not in portuguese


def test_the_reading_defaults_to_english() -> None:
    """Asking for nothing must not quietly change what the CLI has always said."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    assert rendered(describe_network(network)) == rendered(describe_network(network, language="en"))


@pytest.mark.parametrize(
    "name",
    [
        "line_lossy_10mm.s2p",
        "line_ideal_10mm.s2p",
        "line_mismatched_50mm.s2p",
        "resonator_stub_10ghz.s2p",
    ],
)
def test_translation_never_changes_a_number(name: str) -> None:
    """Language is presentation. A figure that moved between the two would be a bug.

    This is the test that matters: the templates carry the words and the
    module carries the physics, so every quantity must survive the switch
    untouched, in the same order, to the same precision.
    """
    network = load_network(DATA_DIR / name)

    english = describe_network(network, language="en")
    portuguese = describe_network(network, language="pt")

    assert len(english) == len(portuguese)
    for left, right in zip(english, portuguese, strict=True):
        assert numbers_in(left.finding) == numbers_in(right.finding), left.finding
        assert numbers_in(left.evidence) == numbers_in(right.evidence), left.evidence
        assert left.verdict == right.verdict


@pytest.mark.parametrize(
    "name", ["line_lossy_10mm.s2p", "resonator_stub_10ghz.s2p", "line_mismatched_50mm.s2p"]
)
def test_no_placeholder_survives_into_the_text(name: str) -> None:
    """An unsubstituted ``{value}`` is the classic way a catalogue breaks."""
    network = load_network(DATA_DIR / name)

    for language in ("en", "pt"):
        text = rendered(describe_network(network, language=language))
        assert "{" not in text and "}" not in text, f"{language}: {text}"


def test_engineering_vocabulary_stays_english_in_portuguese() -> None:
    """The deliberate line, checked on real output rather than on the catalogue."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    text = rendered(describe_network(network, language="pt"))

    assert "insertion loss" in text.lower()
    assert "group delay" in text.lower()
    assert "S21" in text


def test_a_named_convention_is_translated_with_its_judgement() -> None:
    """The band a return loss falls into is prose, so it moves with the rest."""
    network = load_network(DATA_DIR / "line_mismatched_50mm.s2p")

    finding = finding_for(describe_network(network, language="pt"), "Casamento")

    assert "descasamento severo" in finding
    assert "return loss" in finding  # the term itself does not move


def test_a_comparison_is_read_in_portuguese_too() -> None:
    """The Compare tab shows the same panel and must follow the same flag."""
    ideal = load_network(DATA_DIR / "line_ideal_10mm.s2p")
    lossy = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    comparison = compare([ideal, lossy], 2, 1)

    finding = finding_for(describe_comparison(comparison, language="pt"), "Diferença")

    assert "em média" in finding
    assert numbers_in(finding) == numbers_in(
        finding_for(describe_comparison(comparison, language="en"), "Difference")
    )
