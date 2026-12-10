"""Fixtures shared by the test suite.

Touchstone fixtures are written as literal text rather than produced by
scikit-rf, so the reader is exercised against the file format itself instead of
against the library that will parse it. The four-port fixture is the exception:
hand-writing a 32-column record adds no coverage of our code, so scikit-rf
writes that one.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
import skrf

#: A well-formed two-port file in real/imaginary form, frequencies in hertz.
#: The S-matrix is deliberately asymmetric so that a test can tell S21 from S12.
VALID_S2P = """! Synthetic two-port fixture
! S21 and S12 differ on purpose so transposition bugs are visible.
# HZ S RI R 50
1e9 0.10 0.00 0.90 0.00 0.50 0.00 0.20 0.00
2e9 0.11 0.00 0.80 0.00 0.40 0.00 0.21 0.00
3e9 0.12 0.00 0.70 0.00 0.30 0.00 0.22 0.00
"""

#: The same sweep declared in gigahertz, to prove the reader normalizes to hertz.
VALID_S2P_GHZ = """# GHZ S RI R 50
1.0 0.10 0.00 0.90 0.00 0.50 0.00 0.20 0.00
2.0 0.11 0.00 0.80 0.00 0.40 0.00 0.21 0.00
3.0 0.12 0.00 0.70 0.00 0.30 0.00 0.22 0.00
"""

#: A one-port file: a reflection coefficient of 0.5 at two frequencies.
VALID_S1P = """# HZ S RI R 50
1e9 0.5 0.0
2e9 0.5 0.0
"""


@pytest.fixture
def write_touchstone(tmp_path: Path) -> Callable[[str, str], Path]:
    """Return a factory writing ``content`` to ``name`` inside the temp directory."""

    def _write(name: str, content: str) -> Path:
        path = tmp_path / name
        path.write_text(content, encoding="utf-8")
        return path

    return _write


@pytest.fixture
def s2p_path(write_touchstone: Callable[[str, str], Path]) -> Path:
    """Return the path to a well-formed two-port Touchstone file."""
    return write_touchstone("thru.s2p", VALID_S2P)


@pytest.fixture
def s1p_path(write_touchstone: Callable[[str, str], Path]) -> Path:
    """Return the path to a well-formed one-port Touchstone file."""
    return write_touchstone("load.s1p", VALID_S1P)


@pytest.fixture
def s4p_path(tmp_path: Path) -> Path:
    """Return the path to a four-port file written by scikit-rf.

    The network is two uncoupled through paths: ports 1-2 and ports 3-4. That
    makes it a known reference for the mixed-mode stage, where an uncoupled
    pair must give a differential insertion loss equal to the single-ended one.
    """
    frequency = skrf.Frequency(1, 5, 5, unit="ghz")
    s = np.zeros((frequency.npoints, 4, 4), dtype=complex)
    for a, b in ((0, 1), (2, 3)):
        s[:, a, b] = 0.9
        s[:, b, a] = 0.9
    network = skrf.Network(frequency=frequency, s=s, z0=50, name="uncoupled_pair")
    network.write_touchstone("uncoupled_pair", dir=str(tmp_path), form="ri")
    return tmp_path / "uncoupled_pair.s4p"


def make_network(
    s: np.ndarray,
    *,
    f_hz: np.ndarray | None = None,
    z0: float = 50.0,
) -> skrf.Network:
    """Build an in-memory scikit-rf network from an S-matrix.

    Used by model tests that need a network without touching the file system.
    """
    n_points = s.shape[0]
    hz = np.linspace(1e9, 3e9, n_points) if f_hz is None else f_hz
    frequency = skrf.Frequency.from_f(hz, unit="hz")
    return skrf.Network(frequency=frequency, s=s, z0=z0)
