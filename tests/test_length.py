"""Tests for turning a group delay into a geometry.

The synthetic datasets were generated from an exact permittivity and an exact
length, so this is a closed-form check rather than a comparison against
another implementation of the same guess: the delay the toolkit measures from
the file has to give those numbers back.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from si_toolkit.core.groupdelay import group_delay
from si_toolkit.core.length import (
    SPEED_OF_LIGHT,
    effective_permittivity,
    estimate_length,
    physical_length_m,
)
from si_toolkit.errors import AnalysisError
from si_toolkit.io.loader import load_network

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"

# The exact parameters 01__generate_datasets.py used.
EPS_EFF = 3.6
LOSSY_LENGTH_M = 0.010


def test_the_two_directions_are_inverses() -> None:
    """Length from permittivity and permittivity from length must agree."""
    delay = 316.0e-12

    length = physical_length_m(delay, EPS_EFF)

    assert effective_permittivity(delay, length) == pytest.approx(EPS_EFF)


def test_a_known_line_gives_its_length_back() -> None:
    """The closed-form check, from the file rather than from the formula.

    The shipped lossy line is 10 mm of eps_eff 3.6. Measuring its group delay
    and dividing by the velocity has to return 10 mm.
    """
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    delay = group_delay(network, 2, 1)

    length = physical_length_m(delay.mean_s, EPS_EFF)

    assert length == pytest.approx(LOSSY_LENGTH_M, rel=0.01)


def test_a_known_line_gives_its_permittivity_back() -> None:
    """The direction that matters in practice: what the board actually achieved."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    delay = group_delay(network, 2, 1)

    found = effective_permittivity(delay.mean_s, LOSSY_LENGTH_M)

    assert found == pytest.approx(EPS_EFF, rel=0.02)


def test_the_longer_line_is_measured_as_longer() -> None:
    """A 50 mm line must not come out the same length as a 10 mm one."""
    short = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    long = load_network(DATA_DIR / "line_mismatched_50mm.s2p")

    short_m = physical_length_m(group_delay(short, 2, 1).mean_s, EPS_EFF)
    long_m = physical_length_m(group_delay(long, 2, 1).mean_s, EPS_EFF)

    assert long_m > 4 * short_m


def test_the_speed_of_light_is_the_defined_value() -> None:
    """Exact by the definition of the metre, so it is not an approximation."""
    assert SPEED_OF_LIGHT == 299_792_458.0


def test_vacuum_gives_the_speed_of_light() -> None:
    """A sanity anchor: one nanosecond in vacuum is 299.8 mm."""
    assert physical_length_m(1e-9, 1.0) == pytest.approx(0.299792458)


# -------------------------------------------------------- what it refuses


def test_a_zero_delay_has_no_length() -> None:
    with pytest.raises(AnalysisError, match="positive propagation delay"):
        physical_length_m(0.0, EPS_EFF)


def test_a_negative_delay_has_no_length() -> None:
    """Group delay comes out negative at a null; a length from it is nonsense."""
    with pytest.raises(AnalysisError, match="positive propagation delay"):
        physical_length_m(-1e-10, EPS_EFF)


def test_a_permittivity_below_one_is_refused() -> None:
    """It would mean a signal outrunning light in vacuum: a typo, not a result."""
    with pytest.raises(AnalysisError, match="cannot be below 1"):
        physical_length_m(1e-10, 0.5)


def test_a_zero_length_has_no_permittivity() -> None:
    with pytest.raises(AnalysisError, match="positive length"):
        effective_permittivity(1e-10, 0.0)


# ------------------------------------------------------------ the estimate


def test_an_estimate_without_a_length_offers_no_permittivity() -> None:
    """Nothing to compare against means nothing is claimed."""
    estimate = estimate_length(316e-12, EPS_EFF)

    assert estimate.implied_eps_eff is None
    assert estimate.discrepancy is None
    assert estimate.agrees is False


def test_an_estimate_with_the_right_length_agrees() -> None:
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    delay = group_delay(network, 2, 1)

    estimate = estimate_length(delay.mean_s, EPS_EFF, LOSSY_LENGTH_M)

    assert estimate.agrees
    assert estimate.discrepancy == pytest.approx(0.0, abs=0.02)
    assert estimate.implied_eps_eff == pytest.approx(EPS_EFF, rel=0.02)


def test_an_estimate_with_the_wrong_length_disagrees_and_says_by_how_much() -> None:
    """A verdict alone would hide whether it is out by a hair or by double."""
    network = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    delay = group_delay(network, 2, 1)

    estimate = estimate_length(delay.mean_s, EPS_EFF, 0.005)

    assert not estimate.agrees
    assert estimate.discrepancy == pytest.approx(1.0, rel=0.05), "10 mm is twice 5 mm"


def test_the_tolerance_is_five_per_cent() -> None:
    """Named because it is a working convention, not a standard."""
    delay = 316e-12
    length = physical_length_m(delay, EPS_EFF)

    assert estimate_length(delay, EPS_EFF, length * 1.04).agrees
    assert not estimate_length(delay, EPS_EFF, length * 1.10).agrees
