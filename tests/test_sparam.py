"""Tests for S-parameter magnitude, phase, return loss and insertion loss.

The sign conventions are the point of this module, so they are asserted
directly: return loss and insertion loss come out positive for passive devices,
and magnitude in dB comes out negative. Numerical values are checked against
closed forms and against scikit-rf's own dB conversion.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from si_toolkit.core.models import FrequencyGrid, NetworkFile
from si_toolkit.core.sparam import (
    DEFAULT_DB_FLOOR,
    ParameterTrace,
    insertion_loss_db,
    magnitude_db,
    mismatch_loss_db,
    phase_deg,
    return_loss_db,
    trace,
)
from si_toolkit.errors import AnalysisError, PortIndexError
from si_toolkit.io.loader import load_network

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"


@pytest.fixture
def ideal_line() -> NetworkFile:
    """Return a lossless matched line: no reflection, no loss, pure delay."""
    return load_network(DATA_DIR / "line_ideal_10mm.s2p")


@pytest.fixture
def lossy_line() -> NetworkFile:
    """Return a matched line with 1.091 dB of real loss at 20 GHz."""
    return load_network(DATA_DIR / "line_lossy_10mm.s2p")


@pytest.fixture
def mismatched_line() -> NetworkFile:
    """Return a lossless 75 ohm line: all of its apparent loss is mismatch."""
    return load_network(DATA_DIR / "line_mismatched_50mm.s2p")


@pytest.fixture
def termination() -> NetworkFile:
    """Return a 60 ohm load: constant 20.828 dB return loss."""
    return load_network(DATA_DIR / "termination_60ohm.s1p")


# ------------------------------------------------------------- magnitude


@pytest.mark.parametrize(
    ("linear", "expected_db"),
    [
        (1.0, 0.0),
        (0.5, -6.020599913),
        (0.1, -20.0),
        (0.001, -60.0),
        (1j, 0.0),
        (-1.0, 0.0),
    ],
)
def test_magnitude_in_db_matches_the_definition(linear: complex, expected_db: float) -> None:
    assert magnitude_db(np.array([linear])) == pytest.approx(expected_db)


def test_zero_magnitude_is_floored_rather_than_infinite() -> None:
    """An exactly zero S-parameter must stay finite so plots and exports work."""
    result = magnitude_db(np.array([0.0 + 0.0j]))

    assert np.isfinite(result).all()
    assert result == pytest.approx(DEFAULT_DB_FLOOR)


def test_the_floor_is_configurable() -> None:
    assert magnitude_db(np.array([0.0 + 0.0j]), floor_db=-120.0) == pytest.approx(-120.0)


@pytest.mark.filterwarnings("ignore:divide by zero encountered in log10")
def test_magnitude_agrees_with_scikit_rf(lossy_line: NetworkFile) -> None:
    """Cross-check the dB conversion against an independent implementation.

    The warning filter is the point of our dB floor in miniature: this line has
    S11 exactly zero, and scikit-rf's own s_db returns -inf for it. We only
    compare S21 here, but computing the full matrix is enough to raise the
    warning.
    """
    expected = lossy_line.network.s_db[:, 1, 0]

    assert magnitude_db(lossy_line.s(2, 1)) == pytest.approx(expected)


# ----------------------------------------------------------------- phase


@pytest.mark.parametrize(
    ("linear", "expected_deg"),
    [
        (1.0, 0.0),
        (1j, 90.0),
        (-1j, -90.0),
        (-1.0, 180.0),
        (1 + 1j, 45.0),
    ],
)
def test_phase_in_degrees_matches_the_definition(linear: complex, expected_deg: float) -> None:
    assert phase_deg(np.array([linear])) == pytest.approx(expected_deg)


def test_wrapped_phase_stays_within_one_turn(ideal_line: NetworkFile) -> None:
    wrapped = phase_deg(ideal_line.s(2, 1))

    assert np.all(wrapped > -180.0)
    assert np.all(wrapped <= 180.0)


def test_unwrapped_phase_of_a_delay_line_decreases_without_jumps(ideal_line: NetworkFile) -> None:
    """A pure delay has a phase that falls linearly; wrapping hides that."""
    wrapped = phase_deg(ideal_line.s(2, 1))
    unwrapped = phase_deg(ideal_line.s(2, 1), unwrap=True)

    assert np.any(np.diff(wrapped) > 0), "the wrapped phase must contain jumps"
    assert np.all(np.diff(unwrapped) < 0), "the unwrapped phase must fall monotonically"


def test_unwrapping_preserves_the_phase_modulo_one_turn(ideal_line: NetworkFile) -> None:
    """Unwrapping may only add whole turns; it must never change the phase itself."""
    wrapped = phase_deg(ideal_line.s(2, 1))
    unwrapped = phase_deg(ideal_line.s(2, 1), unwrap=True)

    turns = (unwrapped - wrapped) / 360.0
    assert np.allclose(turns, np.round(turns), atol=1e-9)


# --------------------------------------------------------- return loss


def test_return_loss_is_positive_for_a_passive_device(termination: NetworkFile) -> None:
    """A 60 ohm load in a 50 ohm system: 20.828 dB, and positive."""
    result = return_loss_db(termination, 1)

    assert np.all(result > 0)
    assert result == pytest.approx(20.828, abs=1e-3)


def test_return_loss_is_the_negated_magnitude(mismatched_line: NetworkFile) -> None:
    """The two differ by a sign and nothing else; only the naming differs."""
    assert return_loss_db(mismatched_line, 1) == pytest.approx(
        -magnitude_db(mismatched_line.s(1, 1))
    )


def test_a_perfect_match_reports_a_finite_return_loss(ideal_line: NetworkFile) -> None:
    """S11 is exactly zero here, which must not become an infinity."""
    result = return_loss_db(ideal_line, 1)

    assert np.isfinite(result).all()
    assert result == pytest.approx(-DEFAULT_DB_FLOOR)


def test_worst_return_loss_of_the_mismatched_line(mismatched_line: NetworkFile) -> None:
    """The worst match is the smallest return loss: 8.299 dB at the ripple peaks."""
    assert np.min(return_loss_db(mismatched_line, 1)) == pytest.approx(8.299, abs=1e-2)


def test_return_loss_rejects_a_port_the_network_does_not_have(termination: NetworkFile) -> None:
    with pytest.raises(PortIndexError):
        return_loss_db(termination, 2)


# ------------------------------------------------------ insertion loss


def test_insertion_loss_is_positive_and_matches_the_closed_form(lossy_line: NetworkFile) -> None:
    result = insertion_loss_db(lossy_line, output=2, input_port=1)

    assert np.all(result > 0)
    assert result[-1] == pytest.approx(1.091, abs=1e-3)


def test_a_lossless_matched_line_has_no_insertion_loss(ideal_line: NetworkFile) -> None:
    result = insertion_loss_db(ideal_line, output=2, input_port=1)

    assert result == pytest.approx(0.0, abs=1e-9)


def test_insertion_loss_refuses_a_reflection_coefficient(lossy_line: NetworkFile) -> None:
    """Asking for the insertion loss of S11 is a category error, not a sign flip."""
    with pytest.raises(AnalysisError, match="two different ports"):
        insertion_loss_db(lossy_line, output=1, input_port=1)


def test_insertion_loss_error_points_at_the_right_function(lossy_line: NetworkFile) -> None:
    with pytest.raises(AnalysisError, match=r"return_loss_db\(network, 1\)"):
        insertion_loss_db(lossy_line, output=1, input_port=1)


def test_insertion_loss_is_reciprocal_for_a_reciprocal_device(lossy_line: NetworkFile) -> None:
    forward = insertion_loss_db(lossy_line, output=2, input_port=1)
    reverse = insertion_loss_db(lossy_line, output=1, input_port=2)

    assert forward == pytest.approx(reverse)


# ------------------------------------------------------- mismatch loss


def test_a_matched_port_has_no_mismatch_loss(ideal_line: NetworkFile) -> None:
    assert mismatch_loss_db(ideal_line, 1) == pytest.approx(0.0, abs=1e-12)


def test_lossless_line_insertion_loss_is_entirely_mismatch(mismatched_line: NetworkFile) -> None:
    """The independent identity that separates mismatch from dissipation.

    For a lossless two-port, |S11|^2 + |S21|^2 = 1, so -20log|S21| must equal
    -10log(1 - |S11|^2) exactly. A device reporting insertion loss while
    dissipating nothing is the whole reason the two are reported separately.
    """
    insertion = insertion_loss_db(mismatched_line, output=2, input_port=1)
    mismatch = mismatch_loss_db(mismatched_line, 1)

    assert insertion == pytest.approx(mismatch, abs=1e-9)
    assert np.max(insertion) == pytest.approx(0.7, abs=0.1)


def test_a_matched_lossy_line_dissipates_all_of_its_insertion_loss(lossy_line: NetworkFile) -> None:
    """The complement of the previous test: no mismatch, so loss is dissipation."""
    insertion = insertion_loss_db(lossy_line, output=2, input_port=1)
    mismatch = mismatch_loss_db(lossy_line, 1)

    assert mismatch == pytest.approx(0.0, abs=1e-12)
    assert np.all(insertion - mismatch > 0)


# ------------------------------------------------------ ParameterTrace


def test_trace_carries_the_values_and_the_axis(lossy_line: NetworkFile) -> None:
    result = trace(lossy_line, 2, 1)

    assert result.name == "S21"
    assert result.network_label == "line_lossy_10mm"
    assert len(result) == 400
    assert result.values == pytest.approx(lossy_line.s(2, 1))
    assert result.frequency.matches(lossy_line.frequency)


@pytest.mark.parametrize(
    ("m", "n", "expected"),
    [(1, 1, "S11"), (2, 1, "S21"), (4, 3, "S43"), (10, 1, "S(10,1)"), (1, 12, "S(1,12)")],
)
def test_trace_names_follow_engineering_notation(m: int, n: int, expected: str) -> None:
    result = ParameterTrace(
        network_label="dut",
        m=m,
        n=n,
        frequency=FrequencyGrid(np.array([1e9, 2e9])),
        values=np.array([0.5 + 0j, 0.5 + 0j]),
    )

    assert result.name == expected


def test_trace_knows_whether_it_is_a_reflection(lossy_line: NetworkFile) -> None:
    assert trace(lossy_line, 1, 1).is_reflection
    assert not trace(lossy_line, 2, 1).is_reflection


def test_trace_loss_matches_the_standalone_functions(mismatched_line: NetworkFile) -> None:
    reflection = trace(mismatched_line, 1, 1)
    transmission = trace(mismatched_line, 2, 1)

    assert reflection.loss_db == pytest.approx(return_loss_db(mismatched_line, 1))
    assert transmission.loss_db == pytest.approx(
        insertion_loss_db(mismatched_line, output=2, input_port=1)
    )


def test_trace_derived_views_are_cached(lossy_line: NetworkFile) -> None:
    result = trace(lossy_line, 2, 1)

    assert result.magnitude_db is result.magnitude_db
    assert result.unwrapped_phase_deg is result.unwrapped_phase_deg


def test_trace_repr_is_readable(lossy_line: NetworkFile) -> None:
    text = repr(trace(lossy_line, 2, 1))

    assert "S21" in text
    assert "line_lossy_10mm" in text
