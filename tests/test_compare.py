"""Tests for network comparison and explicit interpolation.

The behaviour being pinned down is mostly about refusal: mismatched axes,
disjoint sweeps, incompatible reference impedances and extrapolation all have
to fail loudly. The interpolation tests then measure the error it introduces
against an analytically known line, rather than merely checking that it runs.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from si_toolkit.core.compare import (
    check_grids,
    compare,
    magnitude_difference_db,
    resample_to_common_grid,
)
from si_toolkit.core.models import FloatArray, FrequencyGrid, NetworkFile
from si_toolkit.core.reference import uniform_line_network
from si_toolkit.core.sparam import trace
from si_toolkit.errors import AnalysisError, IncompatibleGridError, PortIndexError
from si_toolkit.io.loader import load_network

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"
EPS_EFF = 3.6


def line_on(
    f_hz: FloatArray, *, length_m: float = 0.010, z_c: float = 50.0, label: str = "line"
) -> NetworkFile:
    """Build a named line network on a given frequency axis."""
    network = uniform_line_network(f_hz, length_m=length_m, eps_eff=EPS_EFF, z_c=z_c)
    return NetworkFile(network, Path(f"{label}.s2p"), label=label)


FINE = np.arange(1, 401, dtype=np.float64) * 50e6  # 50 MHz .. 20 GHz
COARSE = np.arange(1, 201, dtype=np.float64) * 100e6  # 100 MHz .. 20 GHz
OFFSET = np.arange(1, 301, dtype=np.float64) * 40e6  # 40 MHz .. 12 GHz


@pytest.fixture
def ideal_line() -> NetworkFile:
    """Return the lossless matched 10 mm line."""
    return load_network(DATA_DIR / "line_ideal_10mm.s2p")


@pytest.fixture
def lossy_line() -> NetworkFile:
    """Return the lossy 10 mm line, on the same axis as the ideal one."""
    return load_network(DATA_DIR / "line_lossy_10mm.s2p")


# ----------------------------------------------------------- grid checking


def test_identical_axes_are_recognized(ideal_line: NetworkFile, lossy_line: NetworkFile) -> None:
    report = check_grids([ideal_line, lossy_line])

    assert report.identical
    assert report.comparable
    assert report.overlap_hz == pytest.approx((50e6, 20e9))
    assert "share one axis" in report.detail


def test_different_axes_are_reported_with_their_overlap() -> None:
    report = check_grids([line_on(FINE, label="fine"), line_on(OFFSET, label="offset")])

    assert not report.identical
    assert report.comparable
    assert report.overlap_hz == pytest.approx((50e6, 12e9))
    assert "different frequency axes" in report.detail
    assert "fine" in report.detail


def test_disjoint_sweeps_have_no_overlap() -> None:
    low = line_on(np.linspace(1e9, 2e9, 50), label="low")
    high = line_on(np.linspace(10e9, 20e9, 50), label="high")

    report = check_grids([low, high])

    assert not report.comparable
    assert report.overlap_hz is None
    assert "do not overlap" in report.detail


def test_comparison_needs_at_least_two_networks(ideal_line: NetworkFile) -> None:
    with pytest.raises(AnalysisError, match="at least 2 networks"):
        check_grids([ideal_line])


# ------------------------------------------------------- refusing to guess


def test_mismatched_axes_are_refused_by_default() -> None:
    networks = [line_on(FINE, label="simulated"), line_on(OFFSET, label="measured")]

    with pytest.raises(IncompatibleGridError, match="different frequency axes"):
        compare(networks, 2, 1)


def test_the_refusal_says_how_to_proceed() -> None:
    networks = [line_on(FINE, label="simulated"), line_on(OFFSET, label="measured")]

    with pytest.raises(IncompatibleGridError, match="--interpolate"):
        compare(networks, 2, 1)


def test_disjoint_sweeps_cannot_be_rescued_by_interpolation() -> None:
    low = line_on(np.linspace(1e9, 2e9, 50), label="low")
    high = line_on(np.linspace(10e9, 20e9, 50), label="high")

    with pytest.raises(IncompatibleGridError, match="do not overlap"):
        compare([low, high], 2, 1, interpolate=True)


def test_different_reference_impedances_are_refused() -> None:
    """S-parameters normalized to different impedances are not comparable."""
    fifty = line_on(FINE, label="fifty")
    seventy_five = NetworkFile(
        uniform_line_network(FINE, length_m=0.010, eps_eff=EPS_EFF, z_0=75.0),
        Path("seventy_five.s2p"),
        label="seventy_five",
    )

    with pytest.raises(AnalysisError, match="Renormalize"):
        compare([fifty, seventy_five], 2, 1)


def test_extrapolation_is_never_performed() -> None:
    """A target axis wider than an input must fail, not be filled in."""
    networks = [line_on(FINE, label="fine"), line_on(OFFSET, label="offset")]
    too_wide = FrequencyGrid(np.linspace(50e6, 20e9, 100))

    with pytest.raises(IncompatibleGridError, match="extrapolating"):
        resample_to_common_grid(networks, target=too_wide)


def test_a_sliver_of_overlap_is_refused() -> None:
    """Two sweeps meeting at a single point cannot support a comparison."""
    low = line_on(np.linspace(1e9, 5e9, 41), label="low")
    high = line_on(np.linspace(5e9, 10e9, 51), label="high")

    with pytest.raises(AnalysisError, match="too few to compare"):
        resample_to_common_grid([low, high])


# ----------------------------------------------------- comparing directly


def test_networks_on_one_axis_are_compared_without_interpolation(
    ideal_line: NetworkFile, lossy_line: NetworkFile
) -> None:
    result = compare([ideal_line, lossy_line], 2, 1)

    assert not result.interpolated
    assert result.method is None
    assert len(result) == 2
    assert result.labels == ["line_ideal_10mm", "line_lossy_10mm"]
    assert len(result.frequency) == 400


def test_the_difference_against_the_ideal_line_is_the_loss(
    ideal_line: NetworkFile, lossy_line: NetworkFile
) -> None:
    """The ideal line has 0 dB of loss, so the difference is the lossy line's loss."""
    result = compare([ideal_line, lossy_line], 2, 1)
    difference = result.difference_db()["line_lossy_10mm"]

    assert np.all(difference < 0), "the lossy line must always be the weaker one"
    assert difference[-1] == pytest.approx(-1.091, abs=1e-3)
    assert result.worst_difference_db()["line_lossy_10mm"] == pytest.approx(1.091, abs=1e-3)


def test_a_network_compared_against_itself_shows_no_difference(
    ideal_line: NetworkFile,
) -> None:
    result = compare([ideal_line, ideal_line], 2, 1)

    assert result.worst_difference_db()[ideal_line.label] == pytest.approx(0.0)
    assert result.rms_difference_db()[ideal_line.label] == pytest.approx(0.0)


def test_rms_difference_is_smaller_than_the_worst_case(
    ideal_line: NetworkFile, lossy_line: NetworkFile
) -> None:
    result = compare([ideal_line, lossy_line], 2, 1)
    label = "line_lossy_10mm"

    assert result.rms_difference_db()[label] < result.worst_difference_db()[label]


def test_comparison_rejects_a_port_the_networks_do_not_have(
    ideal_line: NetworkFile, lossy_line: NetworkFile
) -> None:
    with pytest.raises(PortIndexError):
        compare([ideal_line, lossy_line], 4, 1)


def test_comparison_repr_states_how_it_was_done(
    ideal_line: NetworkFile, lossy_line: NetworkFile
) -> None:
    assert "same axis" in repr(compare([ideal_line, lossy_line], 2, 1))


# --------------------------------------------------- explicit interpolation


def test_interpolation_targets_the_coarsest_axis() -> None:
    """Resampling must never invent resolution the coarser sweep never had."""
    fine = line_on(FINE, label="fine")
    coarse = line_on(COARSE, label="coarse")

    resampled, grid = resample_to_common_grid([fine, coarse])

    assert len(grid) == len(coarse.frequency)
    assert grid.matches(coarse.frequency)
    assert len(resampled[0].frequency) == len(coarse.frequency)


def test_the_network_that_supplied_the_grid_is_not_interpolated() -> None:
    """The coarsest network already sits on the target, so it passes through."""
    fine = line_on(FINE, label="fine")
    coarse = line_on(COARSE, label="coarse")

    resampled, _ = resample_to_common_grid([fine, coarse])

    assert resampled[1] is coarse


def test_the_target_axis_stays_inside_the_shared_range() -> None:
    fine = line_on(FINE, label="fine")
    offset = line_on(OFFSET, label="offset")

    _, grid = resample_to_common_grid([fine, offset])

    assert grid.start_hz >= 50e6
    assert grid.stop_hz <= 12e9


def test_comparison_records_that_it_interpolated() -> None:
    networks = [line_on(FINE, label="simulated"), line_on(OFFSET, label="measured")]

    result = compare(networks, 2, 1, interpolate=True)

    assert result.interpolated
    assert result.method is not None
    assert "coarsest" in result.method
    assert "interpolated" in repr(result)


def _inner_grid(outer: FloatArray, sampled: FloatArray) -> FloatArray:
    """Return the points of ``outer`` that ``sampled`` can cover without extrapolating."""
    inside = (outer >= sampled[0]) & (outer <= sampled[-1])
    return np.asarray(outer[inside], dtype=np.float64)


def test_interpolating_a_well_sampled_line_is_accurate() -> None:
    """Measure the error against the analytic truth rather than assuming it is small."""
    sampled = FINE[::4]
    inner = _inner_grid(FINE, sampled)
    truth = line_on(inner, length_m=0.010, label="truth")
    decimated = line_on(sampled, length_m=0.010, label="decimated")

    resampled, _ = resample_to_common_grid([decimated, truth], target=truth.frequency)
    error_db = np.abs(magnitude_difference_db(trace(truth, 2, 1), trace(resampled[0], 2, 1)))

    assert np.max(error_db) < 0.01


def test_polar_interpolation_beats_cartesian_on_a_fast_rotating_phase() -> None:
    """A long line rotates in phase quickly; the chord across that arc loses magnitude.

    This is the reason polar is the default. The numbers are measured here, not
    assumed: cartesian interpolation of a 200 mm line sampled every 400 MHz
    under-estimates |S21| by a visible amount, while polar stays near exact.
    """
    sampled = FINE[::8]
    inner = _inner_grid(FINE, sampled)
    truth = line_on(inner, length_m=0.200, label="truth")
    sparse = line_on(sampled, length_m=0.200, label="sparse")

    polar, _ = resample_to_common_grid([sparse, truth], target=truth.frequency, coords="polar")
    cartesian, _ = resample_to_common_grid([sparse, truth], target=truth.frequency, coords="cart")

    reference = trace(truth, 2, 1)
    polar_error = np.max(np.abs(magnitude_difference_db(reference, trace(polar[0], 2, 1))))
    cartesian_error = np.max(np.abs(magnitude_difference_db(reference, trace(cartesian[0], 2, 1))))

    assert polar_error < 1e-9, "a lossless line has constant magnitude; polar must keep it"
    assert cartesian_error > 1.0, "cartesian must visibly lose magnitude across the arc"
    assert polar_error < cartesian_error


def test_difference_requires_a_shared_axis() -> None:
    fine = trace(line_on(FINE, label="fine"), 2, 1)
    coarse = trace(line_on(COARSE, label="coarse"), 2, 1)

    with pytest.raises(IncompatibleGridError, match="not on the same frequency axis"):
        magnitude_difference_db(fine, coarse)
