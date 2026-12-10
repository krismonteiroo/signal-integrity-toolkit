"""Tests for group delay.

The ideal line is the anchor: it is a pure delay of exactly l / vp, so the
computed value can be checked against a closed form rather than against
another implementation. scikit-rf's own group_delay is then used as an
independent cross-check, and the undersampling guard is tested on a sweep
deliberately made too coarse.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from si_toolkit.core.groupdelay import (
    PHASE_STEP_WARNING_FRACTION,
    group_delay,
    group_delay_from_phase,
    max_phase_step_rad,
)
from si_toolkit.core.models import NetworkFile
from si_toolkit.core.reference import SPEED_OF_LIGHT, uniform_line_network
from si_toolkit.errors import AnalysisError, PortIndexError
from si_toolkit.io.loader import load_network

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"

EPS_EFF = 3.6
PHASE_VELOCITY = SPEED_OF_LIGHT / np.sqrt(EPS_EFF)
IDEAL_DELAY_S = 0.010 / PHASE_VELOCITY  # 63.289 ps


@pytest.fixture
def ideal_line() -> NetworkFile:
    """Return the lossless matched 10 mm line, a pure 63.289 ps delay."""
    return load_network(DATA_DIR / "line_ideal_10mm.s2p")


@pytest.fixture
def mismatched_line() -> NetworkFile:
    """Return the 75 ohm 50 mm line, whose delay ripples around 316.447 ps."""
    return load_network(DATA_DIR / "line_mismatched_50mm.s2p")


# ------------------------------------------------- the closed-form anchor


def test_ideal_line_delay_equals_length_over_phase_velocity(ideal_line: NetworkFile) -> None:
    """The one case where the right answer is known exactly, to 1e-12 relative."""
    result = group_delay(ideal_line, 2, 1)

    assert result.seconds == pytest.approx(IDEAL_DELAY_S, rel=1e-12)
    assert result.mean_s == pytest.approx(63.289e-12, abs=1e-15)


def test_ideal_line_delay_is_flat(ideal_line: NetworkFile) -> None:
    """Any residual ripple must be floating-point noise, not physics.

    The absolute number is meaningless on its own, so the ripple is judged
    relative to the delay itself: a pure delay line must be flat to within
    roughly machine epsilon.
    """
    result = group_delay(ideal_line, 2, 1)

    assert result.is_flat
    assert result.ripple_s / result.mean_s < 1e-12


def test_group_delay_is_positive_for_a_causal_device(ideal_line: NetworkFile) -> None:
    """A sign error here would make a delay line appear to advance the signal."""
    assert np.all(group_delay(ideal_line, 2, 1).seconds > 0)


def test_delay_scales_with_length() -> None:
    """Doubling the line must double the delay, with no constant offset."""
    f_hz = np.arange(1, 401, dtype=np.float64) * 50e6
    short = uniform_line_network(f_hz, length_m=0.010, eps_eff=EPS_EFF, name="short")
    long = uniform_line_network(f_hz, length_m=0.020, eps_eff=EPS_EFF, name="long")

    short_delay = group_delay(NetworkFile(short, Path("short.s2p")), 2, 1).mean_s
    long_delay = group_delay(NetworkFile(long, Path("long.s2p")), 2, 1).mean_s

    assert long_delay == pytest.approx(2.0 * short_delay, rel=1e-12)


# ---------------------------------------------- independent cross-checks


def test_group_delay_agrees_with_scikit_rf(ideal_line: NetworkFile) -> None:
    """Cross-check against scikit-rf's own implementation of the same quantity."""
    expected = ideal_line.network.group_delay[:, 1, 0].real

    assert group_delay(ideal_line, 2, 1).seconds == pytest.approx(expected, rel=1e-6)


def test_group_delay_agrees_with_scikit_rf_on_a_rippled_line(
    mismatched_line: NetworkFile,
) -> None:
    """The ripple is the hard part: a flat delay would hide a differencing bug."""
    expected = mismatched_line.network.group_delay[:, 1, 0].real
    actual = group_delay(mismatched_line, 2, 1).seconds

    # Endpoints use a one-sided difference, where the two implementations may
    # legitimately differ; the interior is what must agree.
    assert actual[1:-1] == pytest.approx(expected[1:-1], rel=1e-3)


def test_mismatched_line_delay_ripples_around_the_line_delay(
    mismatched_line: NetworkFile,
) -> None:
    """Energy bouncing between the two interfaces makes the delay vary."""
    result = group_delay(mismatched_line, 2, 1)
    expected_mean = 0.050 / PHASE_VELOCITY

    assert result.mean_s == pytest.approx(expected_mean, rel=1e-3)
    assert not result.is_flat
    assert result.ripple_s > 0.0


# ------------------------------------------------------- non-uniform axis


def test_delay_is_correct_on_a_logarithmically_spaced_sweep() -> None:
    """numpy.gradient is given the axis, not a step, so a log sweep still works."""
    f_hz = np.logspace(np.log10(50e6), np.log10(5e9), 300)
    network = uniform_line_network(f_hz, length_m=0.010, eps_eff=EPS_EFF, name="log")

    result = group_delay(NetworkFile(network, Path("log.s2p")), 2, 1)

    assert not result.frequency.is_uniform
    assert result.seconds == pytest.approx(IDEAL_DELAY_S, rel=1e-9)


# ------------------------------------------------------- phase step guard


def test_a_fine_sweep_has_small_phase_steps(ideal_line: NetworkFile) -> None:
    assert max_phase_step_rad(ideal_line.s(2, 1)) < 0.5


def test_phase_step_of_a_constant_parameter_is_zero() -> None:
    assert max_phase_step_rad(np.full(10, 0.5 + 0j)) == pytest.approx(0.0)


def test_phase_step_of_a_single_point_is_zero() -> None:
    assert max_phase_step_rad(np.array([0.5 + 0j])) == 0.0


def _undersampled_line() -> NetworkFile:
    """Return a long line swept so coarsely that the phase barely tracks."""
    f_hz = np.arange(1, 40, dtype=np.float64) * 1e9
    network = uniform_line_network(f_hz, length_m=0.080, eps_eff=EPS_EFF, name="coarse")
    return NetworkFile(network, Path("coarse.s2p"))


def test_a_sweep_too_coarse_for_the_delay_is_refused() -> None:
    """Returning a plausible but unknowable number here would be the worst outcome."""
    network = _undersampled_line()

    assert max_phase_step_rad(network.s(2, 1)) > PHASE_STEP_WARNING_FRACTION * np.pi
    with pytest.raises(AnalysisError, match="too coarse"):
        group_delay(network, 2, 1)


def test_the_refusal_explains_what_can_and_cannot_be_known() -> None:
    with pytest.raises(AnalysisError, match="may be any value larger"):
        group_delay(_undersampled_line(), 2, 1)


def test_the_guard_can_be_overridden_deliberately() -> None:
    result = group_delay(_undersampled_line(), 2, 1, strict=False)

    assert len(result) == 39
    assert result.max_phase_step_rad > PHASE_STEP_WARNING_FRACTION * np.pi


# -------------------------------------------------------------- mechanics


def test_unwrapping_happens_before_differentiation(ideal_line: NetworkFile) -> None:
    """Differentiating the wrapped phase would put a huge spike at every fold."""
    wrapped = np.angle(ideal_line.s(2, 1))
    naive = group_delay_from_phase(ideal_line.frequency.hz, wrapped)
    correct = group_delay(ideal_line, 2, 1).seconds

    assert np.max(np.abs(naive)) > 100 * np.max(np.abs(correct))
    assert correct == pytest.approx(IDEAL_DELAY_S, rel=1e-12)


def test_a_linear_phase_gives_exactly_its_slope() -> None:
    """The textbook case, checked without any network in the way."""
    f_hz = np.linspace(1e9, 10e9, 101)
    delay_s = 250e-12
    phase = -2.0 * np.pi * f_hz * delay_s

    assert group_delay_from_phase(f_hz, phase) == pytest.approx(delay_s, rel=1e-12)


def test_fewer_than_two_points_cannot_be_differentiated() -> None:
    with pytest.raises(AnalysisError, match="at least 2 frequency points"):
        group_delay_from_phase(np.array([1e9]), np.array([0.0]))


def test_reflection_group_delay_is_allowed(mismatched_line: NetworkFile) -> None:
    """The delay of S11 is a real quantity: it locates a discontinuity."""
    result = group_delay(mismatched_line, 1, 1, strict=False)

    assert len(result) == 400
    assert result.m == 1


def test_invalid_port_is_rejected(ideal_line: NetworkFile) -> None:
    with pytest.raises(PortIndexError):
        group_delay(ideal_line, 3, 1)


def test_result_exposes_convenient_units(ideal_line: NetworkFile) -> None:
    result = group_delay(ideal_line, 2, 1)

    assert result.picoseconds == pytest.approx(result.seconds * 1e12)
    assert result.nanoseconds == pytest.approx(result.seconds * 1e9)
    assert result.picoseconds[0] == pytest.approx(63.289, abs=1e-3)


def test_result_repr_quotes_the_mean_delay(ideal_line: NetworkFile) -> None:
    text = repr(group_delay(ideal_line, 2, 1))

    assert "63.289 ps" in text
    assert "S21" in text
