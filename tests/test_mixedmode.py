"""Tests for mixed-mode conversion.

The reference is deliberately not scikit-rf. The coupled pair is built so both
modes share one phase velocity, which makes the differential and common
transmissions *exactly* the odd- and even-mode transmission coefficients of a
single line. Those come from the closed-form two-port formula, so the primary
check is against physics rather than against another implementation.
scikit-rf's se2gmm is then used as a second, independent opinion.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from si_toolkit.core.mixedmode import mixed_mode_matrix, to_mixed_mode
from si_toolkit.core.models import NetworkFile
from si_toolkit.core.reference import (
    coupled_pair_network,
    propagation_constant,
    uniform_line_s,
)
from si_toolkit.errors import AnalysisError, PortIndexError
from si_toolkit.io.loader import load_network

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"

EPS_EFF = 3.6
LENGTH_M = 0.030
Z_EVEN = 60.0
Z_ODD = 40.0
F_HZ = np.arange(1, 201, dtype=np.float64) * 100e6


@pytest.fixture
def coupled() -> NetworkFile:
    """Return the shipped coupled pair: ports 1-2 near end, 3-4 far end."""
    return load_network(DATA_DIR / "coupled_pair_30mm.s4p")


def mode_transmission() -> tuple[np.ndarray, np.ndarray]:
    """Return the analytic even- and odd-mode transmission coefficients."""
    gamma_l = propagation_constant(F_HZ, eps_eff=EPS_EFF) * LENGTH_M
    _, even = uniform_line_s(gamma_l, z_c=Z_EVEN)
    _, odd = uniform_line_s(gamma_l, z_c=Z_ODD)
    return even, odd


# ------------------------------------------- the closed-form anchor


def test_differential_transmission_is_the_odd_mode_coefficient(coupled: NetworkFile) -> None:
    """Sdd21 must equal the odd-mode transmission of a single line, exactly.

    This is the whole reason the dataset is built the way it is: the expected
    answer comes from the two-port line formula, not from any mixed-mode code.
    """
    _, odd = mode_transmission()

    assert to_mixed_mode(coupled).s("dd", 2, 1) == pytest.approx(odd, abs=1e-12)


def test_common_transmission_is_the_even_mode_coefficient(coupled: NetworkFile) -> None:
    even, _ = mode_transmission()

    assert to_mixed_mode(coupled).s("cc", 2, 1) == pytest.approx(even, abs=1e-12)


def test_a_symmetric_pair_converts_no_energy_between_modes(coupled: NetworkFile) -> None:
    """Scd and Sdc measure asymmetry, and this structure is perfectly symmetric."""
    result = to_mixed_mode(coupled)

    assert np.allclose(result.scd, 0.0, atol=1e-12)
    assert np.allclose(result.sdc, 0.0, atol=1e-12)
    assert result.is_balanced


# ------------------------------------------- independent cross-check


def test_conversion_agrees_with_scikit_rf(coupled: NetworkFile) -> None:
    """Second opinion from an independent implementation of the same transform."""
    expected = coupled.network.copy()
    expected.se2gmm(p=2)

    assert to_mixed_mode(coupled).s_mm == pytest.approx(expected.s, abs=1e-12)


def test_reference_impedances_match_scikit_rf(coupled: NetworkFile) -> None:
    """Differential ports are referenced to 2*Z0 and common-mode ports to Z0/2."""
    expected = coupled.network.copy()
    expected.se2gmm(p=2)
    result = to_mixed_mode(coupled)

    assert result.z_differential == pytest.approx(100.0)
    assert result.z_common == pytest.approx(25.0)
    assert expected.z0[0] == pytest.approx([100.0, 100.0, 25.0, 25.0])


# ------------------------------------------------------ the transform


def test_the_transformation_matrix_is_orthogonal() -> None:
    """Orthogonality is what makes the transform conserve power."""
    matrix = mixed_mode_matrix([(1, 2), (3, 4)], 4)

    assert matrix @ matrix.T == pytest.approx(np.eye(4))


def test_the_matrix_differences_then_sums_the_pairs() -> None:
    matrix = mixed_mode_matrix([(1, 2)], 2)
    scale = 1.0 / np.sqrt(2.0)

    assert matrix[0] == pytest.approx([scale, -scale])
    assert matrix[1] == pytest.approx([scale, scale])


def test_conversion_preserves_power_for_a_lossless_network(coupled: NetworkFile) -> None:
    """A lossless network must stay lossless in any basis."""
    s_mm = to_mixed_mode(coupled).s_mm

    assert np.sum(np.abs(s_mm) ** 2, axis=2) == pytest.approx(1.0, abs=1e-9)


def test_conversion_preserves_reciprocity(coupled: NetworkFile) -> None:
    s_mm = to_mixed_mode(coupled).s_mm

    assert np.allclose(s_mm, np.transpose(s_mm, (0, 2, 1)), atol=1e-12)


# ---------------------------------------------------------- pairings


def test_an_alternative_port_order_is_supported() -> None:
    """A file whose through paths run 1-2 and 3-4 needs pairs=[(1, 3), (2, 4)].

    The same physical structure is renumbered, and the correct pairing must
    recover the same differential result.
    """
    network = coupled_pair_network(
        F_HZ, length_m=LENGTH_M, eps_eff=EPS_EFF, z_even=Z_EVEN, z_odd=Z_ODD
    )
    renumbered = network.copy()
    renumbered.renumber([0, 1, 2, 3], [0, 2, 1, 3])

    default = to_mixed_mode(NetworkFile(network, Path("original.s4p")))
    remapped = to_mixed_mode(
        NetworkFile(renumbered, Path("renumbered.s4p")), pairs=[(1, 3), (2, 4)]
    )

    assert remapped.s("dd", 2, 1) == pytest.approx(default.s("dd", 2, 1), abs=1e-12)


def test_the_wrong_pairing_silently_changes_the_answer(coupled: NetworkFile) -> None:
    """Documented hazard: a bad pairing does not raise, it returns a different network.

    Pairing (1,3) and (2,4) on this file joins each line to itself end to end
    instead of joining the two lines of the pair. The result is not the
    differential response at all, yet nothing about it looks wrong: because
    the two lines are identical, the structure stays symmetric under the
    relabelling and the mode-conversion terms remain at the floor. A
    well-behaved, entirely incorrect answer is exactly why the port map has to
    be read off the file rather than assumed.
    """
    _, odd = mode_transmission()
    correct = to_mixed_mode(coupled, pairs=[(1, 2), (3, 4)])
    wrong = to_mixed_mode(coupled, pairs=[(1, 3), (2, 4)])

    assert correct.s("dd", 2, 1) == pytest.approx(odd, abs=1e-12)
    assert not np.allclose(wrong.s("dd", 2, 1), odd, atol=1e-6)
    assert wrong.is_balanced, "and it still looks perfectly balanced"


def test_pairs_must_cover_every_port_exactly_once(coupled: NetworkFile) -> None:
    with pytest.raises(AnalysisError, match="exactly once"):
        to_mixed_mode(coupled, pairs=[(1, 2), (1, 2)])


def test_pairs_cannot_name_a_missing_port(coupled: NetworkFile) -> None:
    with pytest.raises(PortIndexError, match="port 5"):
        to_mixed_mode(coupled, pairs=[(1, 2), (3, 5)])


def test_an_odd_port_count_is_refused() -> None:
    network = load_network(DATA_DIR / "termination_60ohm.s1p")

    with pytest.raises(AnalysisError, match="even number"):
        to_mixed_mode(network)


def test_a_two_port_has_one_pair() -> None:
    """Two single-ended ports make one differential and one common-mode port."""
    network = load_network(DATA_DIR / "line_ideal_10mm.s2p")

    result = to_mixed_mode(network)

    assert result.n_pairs == 1
    assert result.s_mm.shape == (400, 2, 2)


# --------------------------------------------------- derived quantities


def test_differential_insertion_loss_is_positive_and_small(coupled: NetworkFile) -> None:
    """The pair is lossless, so what little loss appears is mismatch."""
    result = to_mixed_mode(coupled)
    loss = result.insertion_loss_db(2, 1)

    assert np.all(loss >= 0)
    assert np.max(loss) < 1.0


def test_differential_return_loss_reflects_the_impedance_mismatch(
    coupled: NetworkFile,
) -> None:
    """80 ohm differential against a 100 ohm reference must show visible reflection."""
    result = to_mixed_mode(coupled)

    assert result.z_differential == pytest.approx(100.0)
    assert np.min(result.return_loss_db(1)) < 25.0


def test_mode_conversion_of_a_symmetric_pair_hits_the_floor(coupled: NetworkFile) -> None:
    assert np.all(to_mixed_mode(coupled).mode_conversion_db(2, 1) < -100.0)


def test_traces_are_named_by_their_mode(coupled: NetworkFile) -> None:
    result = to_mixed_mode(coupled)

    assert result.trace("dd", 2, 1).name == "Sdd21"
    assert result.trace("cd", 2, 1).name == "Scd21"
    assert result.trace("dd", 2, 1).network_label == "coupled_pair_30mm"


def test_pair_indices_are_validated(coupled: NetworkFile) -> None:
    result = to_mixed_mode(coupled)

    with pytest.raises(PortIndexError, match=r"valid indices are 1\.\.2"):
        result.s("dd", 3, 1)


def test_repr_names_the_pairs_and_impedances(coupled: NetworkFile) -> None:
    text = repr(to_mixed_mode(coupled))

    assert "(1,2)" in text
    assert "100/25 ohm" in text
