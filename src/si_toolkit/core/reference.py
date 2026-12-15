r"""Analytical reference networks used to generate and validate datasets.

Every network produced here comes from a closed-form expression, so the
expected magnitude, phase and group delay of the result are known before any
analysis code runs. That is what keeps the test suite free of circular checks:
the analyses are compared against these formulas, not against themselves.

Transmission-line model
-----------------------
A uniform line of physical length :math:`l`, characteristic impedance
:math:`Z_c` and complex propagation constant :math:`\gamma = \alpha + j\beta`
embedded in a system of reference impedance :math:`Z_0` has the ABCD matrix
:math:`A = D = \cosh(\gamma l)`, :math:`B = Z_c \sinh(\gamma l)`,
:math:`C = \sinh(\gamma l) / Z_c`. Converting that to S-parameters gives

.. math::

    \Delta   &= 2\cosh(\gamma l)
                 + \left(\frac{Z_c}{Z_0} + \frac{Z_0}{Z_c}\right)\sinh(\gamma l) \\
    S_{11}   &= \frac{\left(\frac{Z_c}{Z_0}
                 - \frac{Z_0}{Z_c}\right)\sinh(\gamma l)}{\Delta} \\
    S_{21}   &= \frac{2}{\Delta}

with :math:`S_{22} = S_{11}` and :math:`S_{12} = S_{21}` because the line is
symmetric and reciprocal. For a matched lossless line (:math:`Z_c = Z_0`,
:math:`\alpha = 0`) this collapses to :math:`S_{11} = 0` and
:math:`S_{21} = e^{-j\beta l}`, the case with an exactly known group delay of
:math:`l / v_p`.

Loss model
----------
Two mechanisms are included, both standard in the signal integrity
literature (Hall & Heck, *Advanced Signal Integrity for High-Speed Digital
Designs*, ch. 5; Bogatin, *Signal and Power Integrity - Simplified*, ch. 9):

* conductor loss rising with the square root of frequency, from the skin
  effect, :math:`\alpha_c = k_c \sqrt{f}`;
* dielectric loss rising linearly with frequency,
  :math:`\alpha_d = \beta \tan\delta / 2`.

The model is deliberately non-causal: a constant ``tan_delta`` and a constant
``eps_eff`` do not satisfy the Kramers-Kronig relations. That is acceptable for
frequency-domain reference data and is stated plainly in the dataset
documentation, but it is the reason these networks must not be used to
validate a future time-domain transform.

Coupled pair
------------
A symmetric coupled pair is built by even/odd mode decomposition (Pozar,
*Microwave Engineering*, ch. 8). Each mode is a uniform line of impedance
:math:`Z_{0e}` or :math:`Z_{0o}` whose reflection and transmission
coefficients are the two-port formulas above, and superposition gives the
four-port:

.. math::

    S_{11} = \frac{\Gamma_e + \Gamma_o}{2}, \quad
    S_{21} = \frac{\Gamma_e - \Gamma_o}{2}, \quad
    S_{31} = \frac{T_e + T_o}{2}, \quad
    S_{41} = \frac{T_e - T_o}{2}

The port numbering this implies is documented on
:func:`coupled_pair_network`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import skrf

from si_toolkit.core.models import ComplexArray, FloatArray

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Sequence

__all__ = [
    "SPEED_OF_LIGHT",
    "coupled_pair_network",
    "propagation_constant",
    "shunt_stub_network",
    "stepped_line_network",
    "termination_network",
    "uniform_line_network",
    "uniform_line_s",
]

SPEED_OF_LIGHT = 299_792_458.0
"""Speed of light in vacuum, in metres per second (exact, SI definition)."""


def propagation_constant(
    f_hz: FloatArray,
    *,
    eps_eff: float,
    tan_delta: float = 0.0,
    conductor_loss: float = 0.0,
) -> ComplexArray:
    """Return the complex propagation constant in nepers and radians per metre.

    Parameters
    ----------
    f_hz
        Frequency axis in hertz.
    eps_eff
        Effective relative permittivity seen by the propagating mode. The phase
        velocity is ``c / sqrt(eps_eff)``.
    tan_delta
        Dielectric loss tangent, giving ``alpha_d = beta * tan_delta / 2``.
    conductor_loss
        Skin-effect coefficient in Np / (m * sqrt(Hz)), giving
        ``alpha_c = conductor_loss * sqrt(f)``.

    Returns
    -------
    ComplexArray
        ``gamma = alpha + 1j * beta`` at every frequency, in 1/m.
    """
    frequency = np.asarray(f_hz, dtype=np.float64)
    beta = 2.0 * np.pi * frequency * np.sqrt(eps_eff) / SPEED_OF_LIGHT
    alpha = conductor_loss * np.sqrt(frequency) + beta * tan_delta / 2.0
    return np.asarray(alpha + 1j * beta, dtype=np.complex128)


def uniform_line_s(
    gamma_l: ComplexArray, *, z_c: complex, z_0: complex = 50.0
) -> tuple[ComplexArray, ComplexArray]:
    """Return the reflection and transmission coefficients of a uniform line.

    Parameters
    ----------
    gamma_l
        Complex propagation constant times physical length, dimensionless.
    z_c
        Characteristic impedance of the line, in ohms.
    z_0
        Reference impedance of the system the line is embedded in, in ohms.

    Returns
    -------
    tuple[ComplexArray, ComplexArray]
        ``(S11, S21)``. For a symmetric reciprocal line ``S22 == S11`` and
        ``S12 == S21``.

    Notes
    -----
    Derived from the line ABCD matrix; see the module docstring. When
    ``z_c == z_0`` the reflection term vanishes identically, giving
    ``S21 = exp(-gamma_l)``.
    """
    ratio = z_c / z_0
    sinh = np.sinh(gamma_l)
    cosh = np.cosh(gamma_l)

    denominator = 2.0 * cosh + (ratio + 1.0 / ratio) * sinh
    s11 = (ratio - 1.0 / ratio) * sinh / denominator
    s21 = 2.0 / denominator
    return (
        np.asarray(s11, dtype=np.complex128),
        np.asarray(s21, dtype=np.complex128),
    )


def uniform_line_network(
    f_hz: FloatArray,
    *,
    length_m: float,
    eps_eff: float,
    z_c: complex = 50.0,
    z_0: float = 50.0,
    tan_delta: float = 0.0,
    conductor_loss: float = 0.0,
    name: str = "line",
) -> skrf.Network:
    """Build the two-port network of a uniform transmission line.

    Parameters
    ----------
    f_hz
        Frequency axis in hertz.
    length_m
        Physical length of the line, in metres.
    eps_eff
        Effective relative permittivity of the mode.
    z_c
        Characteristic impedance of the line, in ohms.
    z_0
        Port reference impedance, in ohms.
    tan_delta
        Dielectric loss tangent.
    conductor_loss
        Skin-effect coefficient in Np / (m * sqrt(Hz)).
    name
        Network name, written into the Touchstone comment header.

    Returns
    -------
    skrf.Network
        A two-port network sampled on ``f_hz``.
    """
    gamma = propagation_constant(
        f_hz, eps_eff=eps_eff, tan_delta=tan_delta, conductor_loss=conductor_loss
    )
    s11, s21 = uniform_line_s(gamma * length_m, z_c=z_c, z_0=z_0)

    s = np.empty((len(f_hz), 2, 2), dtype=np.complex128)
    s[:, 0, 0] = s11
    s[:, 1, 1] = s11
    s[:, 1, 0] = s21
    s[:, 0, 1] = s21
    return _network(f_hz, s, z_0=z_0, name=name)


def coupled_pair_network(
    f_hz: FloatArray,
    *,
    length_m: float,
    eps_eff: float,
    z_even: float,
    z_odd: float,
    z_0: float = 50.0,
    tan_delta: float = 0.0,
    conductor_loss: float = 0.0,
    name: str = "coupled_pair",
) -> skrf.Network:
    """Build the four-port network of a symmetric coupled transmission line pair.

    Port numbering
    --------------
    ===== ====================================
    Port  Location
    ===== ====================================
    1     line A, near end
    2     line B, near end
    3     line A, far end
    4     line B, far end
    ===== ====================================

    So ``S31`` is the through path, ``S21`` is near-end crosstalk, ``S41`` is
    far-end crosstalk, and ports ``(1, 2)`` and ``(3, 4)`` form the two
    differential pairs. This grouping is what the mixed-mode conversion
    expects, and it makes ``Sdd21`` the differential insertion loss.

    Parameters
    ----------
    f_hz
        Frequency axis in hertz.
    length_m
        Coupled length, in metres.
    eps_eff
        Effective permittivity, applied to both modes. Giving the even and odd
        modes the same phase velocity is the homogeneous-dielectric assumption;
        it is exact for stripline and approximate for microstrip.
    z_even, z_odd
        Even- and odd-mode characteristic impedances, in ohms. The differential
        impedance is ``2 * z_odd`` and the common-mode impedance ``z_even / 2``.
    z_0
        Single-ended port reference impedance, in ohms.
    tan_delta, conductor_loss
        Loss parameters, applied identically to both modes.
    name
        Network name.

    Returns
    -------
    skrf.Network
        A four-port network sampled on ``f_hz``.

    Notes
    -----
    Because both modes share one propagation constant, the differential and
    common transmissions are exactly the odd- and even-mode transmission
    coefficients. That identity is the independent reference the mixed-mode
    conversion is validated against.
    """
    gamma_l = (
        propagation_constant(
            f_hz, eps_eff=eps_eff, tan_delta=tan_delta, conductor_loss=conductor_loss
        )
        * length_m
    )
    refl_e, trans_e = uniform_line_s(gamma_l, z_c=z_even, z_0=z_0)
    refl_o, trans_o = uniform_line_s(gamma_l, z_c=z_odd, z_0=z_0)

    self_reflection = (refl_e + refl_o) / 2.0
    near_end_crosstalk = (refl_e - refl_o) / 2.0
    through = (trans_e + trans_o) / 2.0
    far_end_crosstalk = (trans_e - trans_o) / 2.0

    s = np.empty((len(f_hz), 4, 4), dtype=np.complex128)
    # Rows and columns follow the port table above; the pair is symmetric, so
    # every entry is one of the four coefficients computed here.
    pattern: Sequence[Sequence[ComplexArray]] = (
        (self_reflection, near_end_crosstalk, through, far_end_crosstalk),
        (near_end_crosstalk, self_reflection, far_end_crosstalk, through),
        (through, far_end_crosstalk, self_reflection, near_end_crosstalk),
        (far_end_crosstalk, through, near_end_crosstalk, self_reflection),
    )
    for row, entries in enumerate(pattern):
        for column, entry in enumerate(entries):
            s[:, row, column] = entry

    return _network(f_hz, s, z_0=z_0, name=name)


def termination_network(
    f_hz: FloatArray,
    *,
    z_load: complex,
    z_0: float = 50.0,
    name: str = "termination",
) -> skrf.Network:
    """Build the one-port network of a frequency-independent lumped termination.

    The reflection coefficient is the textbook
    ``Gamma = (z_load - z_0) / (z_load + z_0)``, constant over frequency, which
    makes the expected return loss a single number.

    Parameters
    ----------
    f_hz
        Frequency axis in hertz.
    z_load
        Load impedance, in ohms.
    z_0
        Port reference impedance, in ohms.
    name
        Network name.

    Returns
    -------
    skrf.Network
        A one-port network sampled on ``f_hz``.
    """
    gamma = (z_load - z_0) / (z_load + z_0)
    s = np.full((len(f_hz), 1, 1), gamma, dtype=np.complex128)
    return _network(f_hz, s, z_0=z_0, name=name)


def stepped_line_network(
    f_hz: FloatArray,
    sections: Sequence[tuple[float, float]],
    *,
    eps_eff: float,
    z_0: float = 50.0,
    tan_delta: float = 0.0,
    name: str = "stepped",
) -> skrf.Network:
    r"""Build a cascade of uniform line sections of differing impedance.

    The reference structure for TDR: each ``(z_c, length_m)`` section is an
    ideal line, cascaded by multiplying ABCD matrices, so the impedance
    profile a correct TDR must recover is exactly the list of sections. The
    ABCD of one lossless-dielectric section is the textbook

    .. math::

        egin{pmatrix} \cosh\gamma\ell & Z_c\sinh\gamma\ell \
        \sinh(\gamma\ell)/Z_c & \cosh\gamma\ell \end{pmatrix}

    (Pozar ch. 4), and the cascade is their ordered product.

    Parameters
    ----------
    f_hz
        Frequency axis in hertz.
    sections
        Ordered ``(characteristic impedance ohm, length m)`` pairs, port 1
        first.
    eps_eff
        Effective permittivity, shared by every section so the distance axis
        of a TDR stays linear.
    z_0
        Port reference impedance.
    tan_delta
        Dielectric loss tangent applied to every section.
    name
        Network name, which becomes the Touchstone stem.
    """
    frequency = np.asarray(f_hz, dtype=np.float64)
    gamma = propagation_constant(frequency, eps_eff=eps_eff, tan_delta=tan_delta)

    # Running ABCD product, one matrix per frequency.
    a = np.ones_like(gamma)
    b = np.zeros_like(gamma)
    c = np.zeros_like(gamma)
    d = np.ones_like(gamma)

    for z_c, length_m in sections:
        gl = gamma * length_m
        cosh, sinh = np.cosh(gl), np.sinh(gl)
        a2, b2, c2, d2 = cosh, z_c * sinh, sinh / z_c, cosh
        a, b, c, d = (
            a * a2 + b * c2,
            a * b2 + b * d2,
            c * a2 + d * c2,
            c * b2 + d * d2,
        )

    # ABCD to S for a real reference impedance (Pozar table 4.2).
    denominator = a + b / z_0 + c * z_0 + d
    s = np.empty((frequency.size, 2, 2), dtype=np.complex128)
    s[:, 0, 0] = (a + b / z_0 - c * z_0 - d) / denominator
    s[:, 0, 1] = 2.0 * (a * d - b * c) / denominator
    s[:, 1, 0] = 2.0 / denominator
    s[:, 1, 1] = (-a + b / z_0 - c * z_0 + d) / denominator
    return _network(frequency, s, z_0=z_0, name=name)


def _network(f_hz: FloatArray, s: ComplexArray, *, z_0: float, name: str) -> skrf.Network:
    """Wrap an S-matrix and a frequency axis into a scikit-rf network."""
    frequency = skrf.Frequency.from_f(np.asarray(f_hz, dtype=np.float64), unit="hz")
    return skrf.Network(frequency=frequency, s=s, z0=z_0, name=name)


def shunt_stub_network(
    f_hz: FloatArray,
    *,
    stub_length_m: float,
    eps_eff: float,
    z_stub: float = 50.0,
    z_0: float = 50.0,
    tan_delta: float = 0.0,
    conductor_loss: float = 0.0,
    name: str = "shunt_stub",
) -> skrf.Network:
    r"""Build a two-port with an open-circuited stub shunted across the through path.

    An open stub a quarter wavelength long presents a short circuit at its
    junction, which forces the transmission to a null. That makes this the
    reference case for behaviour near a null, where the magnitude collapses and
    the phase, along with the group delay derived from it, stops carrying
    information.

    The open-circuited stub has input admittance

    .. math:: Y_{in} = \frac{\tanh(\gamma l)}{Z_s}

    and a shunt admittance :math:`y = Y_{in} Z_0` in an otherwise ideal
    two-port gives

    .. math:: S_{11} = \frac{-y}{2 + y}, \qquad S_{21} = \frac{2}{2 + y}

    which are exact (Pozar, *Microwave Engineering*, ch. 4). The first null
    falls at :math:`v_p / (4 l)`, and further nulls at every odd multiple.

    Parameters
    ----------
    f_hz
        Frequency axis in hertz.
    stub_length_m
        Physical length of the stub, in metres.
    eps_eff
        Effective relative permittivity of the stub.
    z_stub
        Characteristic impedance of the stub, in ohms.
    z_0
        Port reference impedance, in ohms.
    tan_delta, conductor_loss
        Loss parameters for the stub. Without loss the null is infinitely
        deep; any loss at all makes it finite, as a real one is.
    name
        Network name.

    Returns
    -------
    skrf.Network
        A two-port network sampled on ``f_hz``.
    """
    gamma_l = (
        propagation_constant(
            f_hz, eps_eff=eps_eff, tan_delta=tan_delta, conductor_loss=conductor_loss
        )
        * stub_length_m
    )
    normalized = np.tanh(gamma_l) / z_stub * z_0

    s11 = -normalized / (2.0 + normalized)
    s21 = 2.0 / (2.0 + normalized)

    s = np.empty((len(f_hz), 2, 2), dtype=np.complex128)
    s[:, 0, 0] = s11
    s[:, 1, 1] = s11
    s[:, 1, 0] = s21
    s[:, 0, 1] = s21
    return _network(f_hz, s, z_0=z_0, name=name)
