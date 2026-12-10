"""Tests for the domain models.

These cover the two invariants the rest of the toolkit depends on: a frequency
axis is always validated and immutable, and port indices are one-based.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from si_toolkit.core.models import FrequencyGrid, NetworkFile
from si_toolkit.errors import PortIndexError
from tests.conftest import make_network

# --------------------------------------------------------------- FrequencyGrid


def test_grid_exposes_range_and_point_count() -> None:
    grid = FrequencyGrid(np.array([1e9, 2e9, 3e9]))

    assert grid.n_points == 3
    assert len(grid) == 3
    assert grid.start_hz == pytest.approx(1e9)
    assert grid.stop_hz == pytest.approx(3e9)
    assert grid.ghz == pytest.approx([1.0, 2.0, 3.0])


def test_grid_copies_its_input_and_is_read_only() -> None:
    source = np.array([1e9, 2e9, 3e9])
    grid = FrequencyGrid(source)

    source[0] = 42.0  # must not reach the grid

    assert grid.start_hz == pytest.approx(1e9)
    with pytest.raises(ValueError, match="read-only"):
        grid.hz[0] = 99.0


def test_uniform_grid_reports_its_step() -> None:
    grid = FrequencyGrid(np.linspace(1e9, 10e9, 10))

    assert grid.is_uniform
    assert grid.step_hz == pytest.approx(1e9)


def test_logarithmic_grid_is_not_uniform_and_has_no_step() -> None:
    grid = FrequencyGrid(np.logspace(6, 10, 50))

    assert not grid.is_uniform
    assert grid.step_hz is None


def test_single_point_grid_is_treated_as_uniform() -> None:
    grid = FrequencyGrid(np.array([1e9]))

    assert grid.is_uniform
    assert grid.step_hz is None


@pytest.mark.parametrize(
    ("axis", "message"),
    [
        (np.array([]), "empty"),
        (np.array([[1e9, 2e9]]), "one-dimensional"),
        (np.array([1e9, np.nan]), "non-finite"),
        (np.array([1e9, np.inf]), "non-finite"),
        (np.array([-1e9, 1e9]), "negative"),
        (np.array([2e9, 1e9]), "strictly increasing"),
        (np.array([1e9, 1e9]), "strictly increasing"),
    ],
)
def test_invalid_axis_is_rejected(axis: np.ndarray, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        FrequencyGrid(axis)


def test_identical_grids_match() -> None:
    a = FrequencyGrid(np.linspace(1e9, 10e9, 101))
    b = FrequencyGrid(np.linspace(1e9, 10e9, 101))

    assert a.matches(b)


def test_grids_of_different_length_do_not_match() -> None:
    a = FrequencyGrid(np.linspace(1e9, 10e9, 101))
    b = FrequencyGrid(np.linspace(1e9, 10e9, 201))

    assert not a.matches(b)


def test_matching_absorbs_decimal_round_trip_but_not_a_different_sweep() -> None:
    reference = np.linspace(1e9, 10e9, 101)
    rounded = FrequencyGrid(reference * (1.0 + 1e-12))
    shifted = FrequencyGrid(reference * 1.01)

    assert FrequencyGrid(reference).matches(rounded)
    assert not FrequencyGrid(reference).matches(shifted)


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ((1e9, 10e9), (5e9, 20e9), (5e9, 10e9)),
        ((1e9, 10e9), (2e9, 3e9), (2e9, 3e9)),
        ((1e9, 2e9), (2e9, 3e9), (2e9, 2e9)),
        ((1e9, 2e9), (5e9, 6e9), None),
    ],
)
def test_overlap_reports_the_shared_range(
    first: tuple[float, float],
    second: tuple[float, float],
    expected: tuple[float, float] | None,
) -> None:
    a = FrequencyGrid(np.linspace(*first, 11))
    b = FrequencyGrid(np.linspace(*second, 11))

    assert a.overlap_hz(b) == (pytest.approx(expected) if expected else None)


def test_grid_repr_is_readable() -> None:
    text = repr(FrequencyGrid(np.linspace(1e9, 10e9, 10)))

    assert "GHz" in text
    assert "10 points" in text
    assert "uniform" in text


# ----------------------------------------------------------------- NetworkFile


def _asymmetric_two_port() -> np.ndarray:
    """Return a 3-point S-matrix where every entry is distinguishable."""
    s = np.zeros((3, 2, 2), dtype=complex)
    s[:, 0, 0] = 0.10
    s[:, 1, 0] = 0.90  # S21
    s[:, 0, 1] = 0.50  # S12
    s[:, 1, 1] = 0.20
    return s


def test_port_indices_are_one_based_and_not_transposed() -> None:
    network = NetworkFile(make_network(_asymmetric_two_port()), Path("dut.s2p"))

    assert network.s(1, 1) == pytest.approx(0.10)
    assert network.s(2, 1) == pytest.approx(0.90)
    assert network.s(1, 2) == pytest.approx(0.50)
    assert network.s(2, 2) == pytest.approx(0.20)


@pytest.mark.parametrize("bad_index", [0, 3, -1])
def test_out_of_range_port_is_rejected(bad_index: int) -> None:
    network = NetworkFile(make_network(_asymmetric_two_port()), Path("dut.s2p"))

    with pytest.raises(PortIndexError, match=r"valid indices are 1\.\.2"):
        network.s(bad_index, 1)
    with pytest.raises(PortIndexError, match=r"valid indices are 1\.\.2"):
        network.s(1, bad_index)


def test_label_defaults_to_the_file_stem_and_can_be_overridden() -> None:
    s = _asymmetric_two_port()

    assert NetworkFile(make_network(s), Path("/tmp/line_10mm.s2p")).label == "line_10mm"
    assert NetworkFile(make_network(s), Path("x.s2p"), label="Reference").label == "Reference"


def test_network_exposes_shape_and_reference_impedance() -> None:
    network = NetworkFile(make_network(_asymmetric_two_port()), Path("dut.s2p"))

    assert network.n_ports == 2
    assert network.s_matrix.shape == (3, 2, 2)
    assert network.reference_impedance.shape == (3, 2)
    assert network.has_uniform_reference_impedance
    assert network.reference_impedance[0, 0] == pytest.approx(50.0)


def test_non_uniform_reference_impedance_is_detected() -> None:
    network = make_network(_asymmetric_two_port())
    network.z0 = np.tile(np.array([50.0, 75.0]), (3, 1))

    assert not NetworkFile(network, Path("dut.s2p")).has_uniform_reference_impedance


def test_frequency_grid_is_computed_once() -> None:
    network = NetworkFile(make_network(_asymmetric_two_port()), Path("dut.s2p"))

    assert network.frequency is network.frequency
    assert network.frequency.n_points == 3


def test_network_repr_is_readable() -> None:
    text = repr(NetworkFile(make_network(_asymmetric_two_port()), Path("dut.s2p")))

    assert "dut" in text
    assert "2-port" in text
