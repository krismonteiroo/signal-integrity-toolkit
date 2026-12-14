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
