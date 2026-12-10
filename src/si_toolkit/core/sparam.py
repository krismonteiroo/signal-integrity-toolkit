r"""S-parameter magnitude, phase, return loss and insertion loss.

Sign conventions
----------------
This is where most confusion about S-parameter reports comes from, so the two
quantities are kept structurally distinct rather than merely differing by a
sign.

**Magnitude in dB** is the signed logarithm of the linear magnitude:

.. math:: |S_{mn}|_{\mathrm{dB}} = 20 \log_{10} |S_{mn}|

For a passive device it is negative or zero. A well-matched port shows an
:math:`S_{11}` of, say, -25 dB.

**Return loss** is the *loss* a reflected wave suffers, so it is the negation
of that, and is positive for a passive device:

.. math:: \mathrm{RL}_{\mathrm{dB}} = -20 \log_{10} |S_{mm}|

The same port is then reported as a return loss of +25 dB. Writing "return loss
= -25 dB" is the common error; it describes a port that reflects more power
than was incident on it. The convention used here is the one in T. S. Bird,
"Definition and Misuse of Return Loss", *IEEE Antennas and Propagation
Magazine*, 51(2), 2009, and the larger the number, the better the match.

**Insertion loss** is the same idea applied to a transmission path:

.. math:: \mathrm{IL}_{\mathrm{dB}} = -20 \log_{10} |S_{mn}|, \quad m \neq n

and is likewise positive for a passive device.

What insertion loss is not
--------------------------
``-|S21|`` in dB is only equal to the power *dissipated* in the device when
both ports are matched. In general it also contains mismatch loss: energy that
never entered the device because it was reflected at the input. For a lossless
two-port, :math:`|S_{11}|^2 + |S_{21}|^2 = 1`, so a 75 ohm line in a 50 ohm
system reports several dB of "insertion loss" while dissipating nothing at all.
The toolkit reports the quantity under the name every instrument uses, and
:func:`mismatch_loss_db` is provided so the two parts can be separated when
that distinction matters.

Return loss and insertion loss are deliberately separate functions taking a
network and port numbers, rather than one function taking a sign flag: a
reflection parameter has equal indices and a transmission parameter does not,
and asking for the "return loss of S21" is a mistake worth catching.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np

from si_toolkit.core.models import ComplexArray, FloatArray, FrequencyGrid, NetworkFile
from si_toolkit.errors import AnalysisError

__all__ = [
    "DEFAULT_DB_FLOOR",
    "ParameterTrace",
    "insertion_loss_db",
    "magnitude_db",
    "mismatch_loss_db",
    "phase_deg",
    "return_loss_db",
    "trace",
]

_MAX_SINGLE_DIGIT_PORT = 9
"""Above this, S-parameter subscripts become ambiguous and need a comma."""

DEFAULT_DB_FLOOR = -300.0
"""Floor applied before taking a logarithm, in dB.

An S-parameter that is exactly zero, which happens in synthetic data and in
solver output, would give ``-inf``. That propagates through plots, statistics
and CSV exports as a value nothing can be done with. Clamping the linear
magnitude at ``10 ** (floor / 20)`` keeps every result finite and sortable.
The default is far below the dynamic range of any real instrument, so it can
never be mistaken for a measurement.
"""


def magnitude_db(s: ComplexArray, *, floor_db: float = DEFAULT_DB_FLOOR) -> FloatArray:
    """Return the magnitude of an S-parameter in decibels.

    Parameters
    ----------
    s
        Complex, linear S-parameter values.
    floor_db
        Lower bound in dB, applied before the logarithm so that an exactly
        zero entry gives this value instead of negative infinity.

    Returns
    -------
    FloatArray
        ``20 * log10(|s|)``, negative or zero for a passive device.
    """
    linear_floor = 10.0 ** (floor_db / 20.0)
    magnitude = np.maximum(np.abs(np.asarray(s, dtype=np.complex128)), linear_floor)
    return np.asarray(20.0 * np.log10(magnitude), dtype=np.float64)


def phase_deg(s: ComplexArray, *, unwrap: bool = False) -> FloatArray:
    """Return the phase of an S-parameter in degrees.

    Parameters
    ----------
    s
        Complex, linear S-parameter values.
    unwrap
        When ``True``, remove the 360 degree discontinuities so the phase is
        continuous across frequency. Unwrapping is performed in radians, which
        is what :func:`numpy.unwrap` expects, and converted afterwards.

    Returns
    -------
    FloatArray
        Phase in degrees. Wrapped output lies in ``(-180, 180]``; unwrapped
        output is unbounded and, for a delay line, decreases monotonically.

    Notes
    -----
    Unwrapping assumes the phase changes by less than 180 degrees between
    adjacent frequency points. A sweep too coarse for the delay of the device
    breaks that assumption, and the unwrapped phase, along with any group delay
    derived from it, will be wrong. :func:`si_toolkit.core.groupdelay` checks
    for this explicitly.
    """
    values = np.asarray(s, dtype=np.complex128)
    radians = np.angle(values)
    if unwrap:
        radians = np.unwrap(radians)
    return np.asarray(np.rad2deg(radians), dtype=np.float64)


def return_loss_db(
    network: NetworkFile, port: int = 1, *, floor_db: float = DEFAULT_DB_FLOOR
) -> FloatArray:
    """Return the return loss at one port, positive for a passive device.

    Parameters
    ----------
    network
        The network to analyse.
    port
        One-based port index. Return loss is defined on a reflection
        coefficient, so the same index is used for both subscripts.
    floor_db
        Magnitude floor; a perfectly matched port reports ``-floor_db``.

    Returns
    -------
    FloatArray
        ``-20 * log10(|S(port, port)|)`` in dB. Larger is better: 20 dB is a
        good match, 6 dB is a poor one.

    Raises
    ------
    PortIndexError
        If the port index is outside the network.
    """
    return -magnitude_db(network.s(port, port), floor_db=floor_db)


def insertion_loss_db(
    network: NetworkFile,
    *,
    output: int = 2,
    input_port: int = 1,
    floor_db: float = DEFAULT_DB_FLOOR,
) -> FloatArray:
    """Return the insertion loss of a transmission path, positive for a passive device.

    Parameters
    ----------
    network
        The network to analyse.
    output
        One-based index of the responding port.
    input_port
        One-based index of the driven port.
    floor_db
        Magnitude floor, so a path with no transmission at all reports
        ``-floor_db`` rather than infinity.

    Returns
    -------
    FloatArray
        ``-20 * log10(|S(output, input_port)|)`` in dB.

    Raises
    ------
    AnalysisError
        If the two port indices are equal. That is a reflection coefficient,
        and its loss is return loss, not insertion loss.
    PortIndexError
        If either port index is outside the network.

    Notes
    -----
    This includes mismatch loss as well as dissipation; see the module
    docstring and :func:`mismatch_loss_db`.
    """
    if output == input_port:
        msg = (
            f"insertion loss needs two different ports, got S({output},{input_port}). "
            f"The loss of a reflection coefficient is return loss; "
            f"use return_loss_db(network, {output})."
        )
        raise AnalysisError(msg)
    return -magnitude_db(network.s(output, input_port), floor_db=floor_db)


def mismatch_loss_db(
    network: NetworkFile, port: int = 1, *, floor_db: float = DEFAULT_DB_FLOOR
) -> FloatArray:
    r"""Return the power lost to reflection at one port, in dB.

    The fraction of incident power that enters the device is
    :math:`1 - |S_{mm}|^2`, so

    .. math:: \mathrm{ML}_{\mathrm{dB}} = -10 \log_{10}(1 - |S_{mm}|^2)

    Parameters
    ----------
    network
        The network to analyse.
    port
        One-based port index.
    floor_db
        Floor applied to the transmitted power fraction, to keep a total
        reflection finite.

    Returns
    -------
    FloatArray
        Mismatch loss in dB, positive, and zero for a perfectly matched port.

    Notes
    -----
    For a lossless two-port this accounts for the entire insertion loss. The
    difference between insertion loss and mismatch loss is what the device
    actually dissipates.
    """
    reflected = np.abs(network.s(port, port)) ** 2
    transmitted = np.maximum(1.0 - reflected, 10.0 ** (floor_db / 10.0))
    return np.asarray(-10.0 * np.log10(transmitted), dtype=np.float64)


@dataclass(frozen=True, eq=False)
class ParameterTrace:
    """One S-parameter of one network, over frequency, with its derived views.

    Holding the complex values alongside the frequency axis keeps plotting and
    reporting free of index arithmetic, and the derived views are computed once
    and cached.

    Parameters
    ----------
    network_label
        Label of the network the trace came from.
    m, n
        One-based output and input port indices.
    frequency
        The frequency axis.
    values
        Complex, linear S-parameter values.
    """

    network_label: str
    m: int
    n: int
    frequency: FrequencyGrid
    values: ComplexArray
    prefix: str = "S"

    @property
    def name(self) -> str:
        """Return the conventional name of this parameter, such as ``S21``.

        The prefix carries the mode for mixed-mode results, giving names like
        ``Sdd21``. Beyond nine ports the subscripts become ambiguous, so they
        are separated by a comma, as ``S(10,1)``.
        """
        if self.m <= _MAX_SINGLE_DIGIT_PORT and self.n <= _MAX_SINGLE_DIGIT_PORT:
            return f"{self.prefix}{self.m}{self.n}"
        return f"{self.prefix}({self.m},{self.n})"

    @property
    def is_reflection(self) -> bool:
        """Return whether this trace is a reflection coefficient."""
        return self.m == self.n

    @cached_property
    def magnitude_db(self) -> FloatArray:
        """Return the magnitude in dB, negative for a passive device."""
        return magnitude_db(self.values)

    @cached_property
    def phase_deg(self) -> FloatArray:
        """Return the wrapped phase in degrees, in ``(-180, 180]``."""
        return phase_deg(self.values)

    @cached_property
    def unwrapped_phase_deg(self) -> FloatArray:
        """Return the continuous phase in degrees."""
        return phase_deg(self.values, unwrap=True)

    @cached_property
    def loss_db(self) -> FloatArray:
        """Return the loss in dB, positive for a passive device.

        This is return loss when the trace is a reflection coefficient and
        insertion loss when it is a transmission coefficient. The distinction
        is in :attr:`is_reflection`, and the number is the same either way:
        the negated magnitude in dB.
        """
        return -self.magnitude_db

    def __len__(self) -> int:
        """Return the number of frequency points."""
        return len(self.frequency)

    def __repr__(self) -> str:
        """Return a compact summary naming the parameter and its network."""
        return f"ParameterTrace({self.name} of '{self.network_label}', {len(self)} points)"


def trace(network: NetworkFile, m: int, n: int) -> ParameterTrace:
    """Extract one S-parameter of a network as a :class:`ParameterTrace`.

    Parameters
    ----------
    network
        The network to read from.
    m, n
        One-based output and input port indices, so ``trace(net, 2, 1)`` is S21.

    Returns
    -------
    ParameterTrace
        The complex values together with the frequency axis.

    Raises
    ------
    PortIndexError
        If either index is outside the network.
    """
    return ParameterTrace(
        network_label=network.label,
        m=m,
        n=n,
        frequency=network.frequency,
        values=network.s(m, n),
    )
