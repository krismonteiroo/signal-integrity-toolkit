r"""Single-ended to mixed-mode S-parameter conversion.

A differential channel is physically two coupled single-ended lines, and a
four-port measurement describes it that way. But a differential receiver does
not respond to either line on its own: it responds to the difference between
them, and it is disturbed by what they have in common. Mixed-mode parameters
re-express the same network in those terms, which is why a differential channel
is specified in Sdd21 and Scd21 rather than in S31 and S41.

The transformation
------------------
For each pair of single-ended ports :math:`(a, b)` the differential and common
waves are

.. math::

    v_d = \frac{v_a - v_b}{\sqrt{2}}, \qquad v_c = \frac{v_a + v_b}{\sqrt{2}}

Collecting those definitions into a matrix :math:`M`, with the differential
rows first and the common rows after, gives

.. math:: S_{mm} = M \, S \, M^{T}

The :math:`1/\sqrt{2}` makes :math:`M` orthogonal, so its inverse is its
transpose and the transformation conserves power. This is the formulation of
Bockelman and Eisenstadt, "Combined differential and common mode scattering
parameters: theory and simulation", *IEEE Transactions on Microwave Theory and
Techniques*, 43(7), 1995.

Reading the result
------------------
The result is four blocks, and the order of the two subscript letters is the
part everyone gets wrong. **The first letter is the output mode, the second is
the input mode:**

=========  ==========================================================
Block      Meaning
=========  ==========================================================
``Sdd``    differential out, differential in. ``Sdd21`` is the
           differential insertion loss: the number that matters.
``Scc``    common out, common in.
``Scd``    common out, differential in. Differential energy converted
           to common mode, which is what radiates.
``Sdc``    differential out, common in. Common-mode noise converted
           into differential, where the receiver cannot reject it.
=========  ==========================================================

Mode conversion is caused by asymmetry: a length mismatch between the two
sides of the pair, or anything else that makes one line see something the
other does not. A perfectly symmetric structure has ``Scd`` and ``Sdc``
identically zero, which makes them a direct measure of how well balanced a
real channel is.

Reference impedances
--------------------
Differential ports come out referenced to :math:`2 Z_0` and common-mode ports
to :math:`Z_0 / 2`: a 50 ohm single-ended measurement gives a 100 ohm
differential and a 25 ohm common-mode reference. This matters when comparing
against a differential impedance target.

Limitations
-----------
Only the case of a single, real, uniform single-ended reference impedance is
implemented, and anything else is refused rather than approximated. The
generalized mixed-mode formulation that admits complex or unequal port
impedances exists, but it is not implemented here and so is not claimed.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Literal

import numpy as np

from si_toolkit.core.models import ComplexArray, FloatArray, FrequencyGrid, NetworkFile
from si_toolkit.core.sparam import ParameterTrace, magnitude_db
from si_toolkit.errors import AnalysisError, PortIndexError

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Sequence

__all__ = ["MixedModeNetwork", "Mode", "mixed_mode_matrix", "to_mixed_mode"]

Mode = Literal["dd", "dc", "cd", "cc"]

_PORTS_PER_PAIR = 2


def mixed_mode_matrix(pairs: Sequence[tuple[int, int]], n_ports: int) -> FloatArray:
    """Build the orthogonal transformation from single-ended to mixed-mode waves.

    Parameters
    ----------
    pairs
        The single-ended port pairs, one-based, in the order the differential
        ports should appear. ``[(1, 2), (3, 4)]`` makes ports 1 and 2 the first
        differential pair.
    n_ports
        Number of single-ended ports.

    Returns
    -------
    FloatArray
        A ``(2p, n_ports)`` matrix whose first ``p`` rows are the differential
        combinations and whose last ``p`` rows are the common ones.

    Notes
    -----
    With the ``1/sqrt(2)`` scaling the matrix is orthogonal, so the inverse
    transformation is simply its transpose.
    """
    p = len(pairs)
    matrix = np.zeros((2 * p, n_ports), dtype=np.float64)
    scale = 1.0 / np.sqrt(2.0)

    for index, (a, b) in enumerate(pairs):
        matrix[index, a - 1] = scale
        matrix[index, b - 1] = -scale
        matrix[p + index, a - 1] = scale
        matrix[p + index, b - 1] = scale
    return matrix


@dataclass(frozen=True, eq=False)
class MixedModeNetwork:
    """A network re-expressed in differential and common-mode terms.

    Parameters
    ----------
    label
        Label of the network this came from.
    frequency
        The frequency axis, unchanged by the transformation.
    s_mm
        The full mixed-mode matrix, shaped ``(n_frequencies, 2p, 2p)``, with
        the differential ports first and the common-mode ports after.
    pairs
        The single-ended port pairs that were combined, one-based.
    z_differential, z_common
        Reference impedances of the differential and common-mode ports, in
        ohms.
    """

    label: str
    frequency: FrequencyGrid
    s_mm: ComplexArray
    pairs: tuple[tuple[int, int], ...]
    z_differential: float
    z_common: float

    @property
    def n_pairs(self) -> int:
        """Return the number of differential pairs."""
        return len(self.pairs)

    @cached_property
    def sdd(self) -> ComplexArray:
        """Return the differential-to-differential block."""
        return self._block(0, 0)

    @cached_property
    def sdc(self) -> ComplexArray:
        """Return the common-to-differential block: noise the receiver cannot reject."""
        return self._block(0, 1)

    @cached_property
    def scd(self) -> ComplexArray:
        """Return the differential-to-common block: the part that radiates."""
        return self._block(1, 0)

    @cached_property
    def scc(self) -> ComplexArray:
        """Return the common-to-common block."""
        return self._block(1, 1)

    def _block(self, row_half: int, column_half: int) -> ComplexArray:
        """Return one quadrant of the mixed-mode matrix."""
        p = self.n_pairs
        rows = slice(row_half * p, (row_half + 1) * p)
        columns = slice(column_half * p, (column_half + 1) * p)
        return np.asarray(self.s_mm[:, rows, columns], dtype=np.complex128)

    def s(self, mode: Mode, m: int = 2, n: int = 1) -> ComplexArray:
        """Return one mixed-mode parameter over frequency.

        Parameters
        ----------
        mode
            Two letters: the output mode then the input mode. ``"dd"`` is
            differential to differential, ``"cd"`` is differential in and
            common out.
        m, n
            One-based *pair* indices, not single-ended port indices. For a
            four-port there are two pairs, so ``s("dd", 2, 1)`` is Sdd21.

        Returns
        -------
        ComplexArray
            The complex, linear parameter at every frequency.

        Raises
        ------
        PortIndexError
            If a pair index is outside ``1 .. n_pairs``.
        """
        self._check_pair(m)
        self._check_pair(n)
        block = {"dd": self.sdd, "dc": self.sdc, "cd": self.scd, "cc": self.scc}[mode]
        return np.asarray(block[:, m - 1, n - 1], dtype=np.complex128)

    def trace(self, mode: Mode, m: int = 2, n: int = 1) -> ParameterTrace:
        """Return one mixed-mode parameter as a named trace for plots and reports."""
        return ParameterTrace(
            network_label=self.label,
            m=m,
            n=n,
            frequency=self.frequency,
            values=self.s(mode, m, n),
            prefix=f"S{mode}",
        )

    def insertion_loss_db(self, m: int = 2, n: int = 1) -> FloatArray:
        """Return the differential insertion loss in dB, positive for a passive channel."""
        return -magnitude_db(self.s("dd", m, n))

    def return_loss_db(self, pair: int = 1) -> FloatArray:
        """Return the differential return loss in dB, positive for a passive channel."""
        return -magnitude_db(self.s("dd", pair, pair))

    def mode_conversion_db(self, m: int = 2, n: int = 1) -> FloatArray:
        """Return Scd in dB: differential energy converted to common mode.

        This is negative for a passive device and the more negative the better,
        since it is the part of the signal that leaves the pair as common-mode
        current. A perfectly symmetric structure sends it to the dB floor.
        """
        return magnitude_db(self.s("cd", m, n))

    @property
    def is_balanced(self) -> bool:
        """Return whether mode conversion is negligible, below -100 dB."""
        return bool(np.all(magnitude_db(self.scd) < -100.0))

    def _check_pair(self, index: int) -> None:
        """Raise :class:`PortIndexError` if a one-based pair index is invalid."""
        if not 1 <= index <= self.n_pairs:
            msg = (
                f"pair {index} is out of range for '{self.label}': the network has "
                f"{self.n_pairs} differential pair(s), valid indices are 1..{self.n_pairs}"
            )
            raise PortIndexError(msg)

    def __repr__(self) -> str:
        """Return a compact summary naming the pairs and impedances."""
        pairs = ", ".join(f"({a},{b})" for a, b in self.pairs)
        return (
            f"MixedModeNetwork('{self.label}', pairs {pairs}, "
            f"{self.z_differential:g}/{self.z_common:g} ohm, {len(self.frequency)} points)"
        )


def to_mixed_mode(
    network: NetworkFile, *, pairs: Sequence[tuple[int, int]] | None = None
) -> MixedModeNetwork:
    """Convert a single-ended network to mixed-mode parameters.

    Parameters
    ----------
    network
        A network with an even number of ports.
    pairs
        Which single-ended ports form each differential pair, one-based. The
        default pairs them in order: ``[(1, 2), (3, 4), ...]``.

        The default is not universal. Touchstone files are written with
        different port orders depending on the tool and the fixture, and a
        four-port whose through paths run 1-2 and 3-4 needs
        ``pairs=[(1, 3), (2, 4)]`` instead. Getting this wrong does not raise;
        it silently swaps the differential and common results, so check the
        port map of the file.

    Returns
    -------
    MixedModeNetwork
        The same network in differential and common-mode terms.

    Raises
    ------
    AnalysisError
        If the network has an odd number of ports, if the pairing does not use
        each port exactly once, or if the reference impedance is not a single
        real value shared by every port.
    PortIndexError
        If a pair names a port the network does not have.
    """
    chosen = tuple(pairs) if pairs is not None else _default_pairs(network.n_ports)
    _validate_pairs(network, chosen)
    z0 = _uniform_real_impedance(network)

    matrix = mixed_mode_matrix(chosen, network.n_ports)
    s_mm = np.einsum("ij,fjk,lk->fil", matrix, network.s_matrix, matrix)

    return MixedModeNetwork(
        label=network.label,
        frequency=network.frequency,
        s_mm=np.asarray(s_mm, dtype=np.complex128),
        pairs=chosen,
        z_differential=2.0 * z0,
        z_common=z0 / 2.0,
    )


def _default_pairs(n_ports: int) -> tuple[tuple[int, int], ...]:
    """Pair consecutive ports: 1 with 2, 3 with 4, and so on."""
    return tuple((i, i + 1) for i in range(1, n_ports, 2))


def _validate_pairs(network: NetworkFile, pairs: Sequence[tuple[int, int]]) -> None:
    """Check that the pairing covers every port of the network exactly once."""
    if network.n_ports % _PORTS_PER_PAIR != 0:
        msg = (
            f"'{network.label}' has {network.n_ports} ports; mixed-mode conversion "
            f"needs an even number so every port belongs to a pair"
        )
        raise AnalysisError(msg)

    flat = [port for pair in pairs for port in pair]
    for port in flat:
        if not 1 <= port <= network.n_ports:
            msg = f"pairing names port {port}, but '{network.label}' has {network.n_ports} port(s)"
            raise PortIndexError(msg)

    if sorted(flat) != list(range(1, network.n_ports + 1)):
        msg = (
            f"the pairing {list(pairs)} must use each of the {network.n_ports} ports of "
            f"'{network.label}' exactly once, and it does not"
        )
        raise AnalysisError(msg)


def _uniform_real_impedance(network: NetworkFile) -> float:
    """Return the single real reference impedance, or refuse the conversion.

    The orthogonal transformation used here assumes every single-ended port
    shares one real reference impedance. Generalized mixed-mode parameters
    relax that, but are not implemented, so the case is refused rather than
    silently mishandled.
    """
    z0 = network.reference_impedance
    if not network.has_uniform_reference_impedance:
        msg = (
            f"'{network.label}' does not have one reference impedance across all ports "
            f"and frequencies; mixed-mode conversion here assumes it does"
        )
        raise AnalysisError(msg)

    value = complex(z0.flat[0])
    if abs(value.imag) > 1e-12:
        msg = (
            f"'{network.label}' has a complex reference impedance ({value}); only real "
            f"reference impedances are supported by this conversion"
        )
        raise AnalysisError(msg)
    return float(value.real)
