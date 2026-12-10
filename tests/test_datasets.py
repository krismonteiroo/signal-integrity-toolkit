"""Tests for the synthetic datasets shipped in ``data/synthetic``.

These assert the numbers printed in ``01_datasets.md`` against the committed
files rather than against the generator, so they fail if a file is regenerated
with different parameters, truncated, or corrupted in transit.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from si_toolkit.core.reference import SPEED_OF_LIGHT
from si_toolkit.io.loader import load_network

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"

EPS_EFF = 3.6
PHASE_VELOCITY = SPEED_OF_LIGHT / np.sqrt(EPS_EFF)

DATASETS = [
    "line_ideal_10mm.s2p",
    "line_lossy_10mm.s2p",
    "line_mismatched_50mm.s2p",
    "coupled_pair_30mm.s4p",
    "resonator_stub_10ghz.s2p",
    "termination_60ohm.s1p",
]


@pytest.mark.parametrize("filename", DATASETS)
def test_every_dataset_is_present_and_loads(filename: str) -> None:
    network = load_network(DATA_DIR / filename)

    assert network.frequency.is_uniform
    assert network.has_uniform_reference_impedance
    assert network.reference_impedance[0, 0] == pytest.approx(50.0)


@pytest.mark.parametrize(
    ("filename", "n_ports", "n_points", "stop_ghz"),
    [
        ("line_ideal_10mm.s2p", 2, 400, 20.0),
        ("line_lossy_10mm.s2p", 2, 400, 20.0),
        ("line_mismatched_50mm.s2p", 2, 400, 20.0),
        ("coupled_pair_30mm.s4p", 4, 200, 20.0),
        ("resonator_stub_10ghz.s2p", 2, 400, 20.0),
        ("termination_60ohm.s1p", 1, 400, 20.0),
    ],
)
def test_dataset_sweeps_match_the_documentation(
    filename: str, n_ports: int, n_points: int, stop_ghz: float
) -> None:
    network = load_network(DATA_DIR / filename)

    assert network.n_ports == n_ports
    assert network.frequency.n_points == n_points
    assert network.frequency.stop_hz == pytest.approx(stop_ghz * 1e9)


def test_ideal_line_is_a_pure_delay() -> None:
    """Documented: S11 identically zero, insertion loss 0.000 dB everywhere."""
    network = load_network(DATA_DIR / "line_ideal_10mm.s2p")

    assert np.allclose(network.s(1, 1), 0.0, atol=1e-15)
    assert np.abs(network.s(2, 1)) == pytest.approx(1.0, abs=1e-9)


def test_ideal_line_phase_advances_by_the_documented_delay() -> None:
    """Documented: 63.289 ps of flat delay, i.e. -360 deg per 15.800 GHz."""
    network = load_network(DATA_DIR / "line_ideal_10mm.s2p")
    expected_delay_s = 0.010 / PHASE_VELOCITY

    phase = np.unwrap(np.angle(network.s(2, 1)))
    slope = np.polyfit(network.frequency.hz, phase, 1)[0]

    assert expected_delay_s * 1e12 == pytest.approx(63.289, abs=1e-3)
    assert -slope / (2 * np.pi) == pytest.approx(expected_delay_s, rel=1e-9)


def test_lossy_line_insertion_loss_matches_the_documentation() -> None:
    """Documented: 1.091 dB of insertion loss at 20 GHz, and no reflection."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")

    insertion_loss_db = -20 * np.log10(np.abs(network.s(2, 1)))

    assert np.allclose(network.s(1, 1), 0.0, atol=1e-15)
    assert insertion_loss_db[-1] == pytest.approx(1.091, abs=1e-3)
    assert np.all(np.diff(insertion_loss_db) > 0), "loss must rise monotonically"


def test_mismatched_line_ripple_matches_the_documentation() -> None:
    """Documented: peak |S11| 0.3846, worst return loss 8.299 dB, period 1.580 GHz."""
    network = load_network(DATA_DIR / "line_mismatched_50mm.s2p")
    magnitude = np.abs(network.s(1, 1))

    assert np.max(magnitude) == pytest.approx(0.3846, abs=1e-3)
    assert -20 * np.log10(np.max(magnitude)) == pytest.approx(8.299, abs=1e-2)

    hz = network.frequency.hz
    interior = np.arange(1, len(hz) - 1)
    peaks = interior[(magnitude[1:-1] > magnitude[:-2]) & (magnitude[1:-1] > magnitude[2:])]
    assert float(np.mean(np.diff(hz[peaks]))) == pytest.approx(1.580e9, rel=5e-3)


def test_mismatched_line_is_lossless_so_its_loss_is_pure_mismatch() -> None:
    """All of the transmitted power that is missing was reflected, none dissipated."""
    network = load_network(DATA_DIR / "line_mismatched_50mm.s2p")
    power = np.abs(network.s(1, 1)) ** 2 + np.abs(network.s(2, 1)) ** 2

    assert power == pytest.approx(1.0, abs=1e-9)


def test_coupled_pair_port_ordering_matches_the_documentation() -> None:
    """Documented: S31 through, S21 near-end crosstalk, S41 far-end crosstalk."""
    network = load_network(DATA_DIR / "coupled_pair_30mm.s4p")

    through = np.abs(network.s(3, 1))
    next_xt = np.abs(network.s(2, 1))
    fext = np.abs(network.s(4, 1))

    assert np.mean(through) > 0.9
    assert np.max(next_xt) > 0.1, "a coupling coefficient of 0.2 must give visible NEXT"
    assert np.max(fext) < np.max(next_xt)


def test_coupled_pair_is_reciprocal_and_lossless() -> None:
    network = load_network(DATA_DIR / "coupled_pair_30mm.s4p")
    s = network.s_matrix

    assert np.allclose(s, np.transpose(s, (0, 2, 1)), atol=1e-9)
    assert np.sum(np.abs(s) ** 2, axis=2) == pytest.approx(1.0, abs=1e-9)


def test_termination_reflection_matches_the_documentation() -> None:
    """Documented: constant reflection of 0.090909, return loss 20.828 dB."""
    network = load_network(DATA_DIR / "termination_60ohm.s1p")
    reflection = network.s(1, 1)

    assert reflection == pytest.approx(0.090909, abs=1e-6)
    assert -20 * np.log10(np.abs(reflection[0])) == pytest.approx(20.828, abs=1e-3)


def test_resonator_stub_has_its_null_where_documented() -> None:
    """Documented: a transmission null at 10 GHz, about 25 dB deep."""
    network = load_network(DATA_DIR / "resonator_stub_10ghz.s2p")
    magnitude = np.abs(network.s(2, 1))
    null_index = int(np.argmin(magnitude))

    assert network.frequency.hz[null_index] == pytest.approx(10e9, rel=5e-3)
    assert 20 * np.log10(magnitude[null_index]) == pytest.approx(-25.0, abs=2.0)


def test_resonator_stub_reflects_most_of_what_it_does_not_pass() -> None:
    """Documented: about 0.5 dB of return loss at the null.

    Not zero: the stub is lossy, so roughly a tenth of the incident power is
    dissipated inside it at resonance rather than reflected. A lossless stub
    would return all of it, which is asserted separately in test_reference.
    """
    network = load_network(DATA_DIR / "resonator_stub_10ghz.s2p")
    null_index = int(np.argmin(np.abs(network.s(2, 1))))
    reflected = np.abs(network.s(1, 1)[null_index])
    transmitted = np.abs(network.s(2, 1)[null_index])

    assert -20 * np.log10(reflected) == pytest.approx(0.5, abs=0.2)
    assert reflected**2 + transmitted**2 == pytest.approx(0.9, abs=0.05)
