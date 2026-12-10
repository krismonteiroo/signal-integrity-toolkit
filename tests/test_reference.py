"""Tests for the analytical reference networks.

These are the foundation of every later numerical test, so they are checked two
ways: against closed-form expectations derived by hand, and against scikit-rf's
own transmission-line media, which is an independent implementation of the same
physics.
"""

from __future__ import annotations

import numpy as np
import pytest
import skrf

from si_toolkit.core.reference import (
    SPEED_OF_LIGHT,
    coupled_pair_network,
    propagation_constant,
    shunt_stub_network,
    termination_network,
    uniform_line_network,
    uniform_line_s,
)

EPS_EFF = 3.6
LENGTH_M = 0.010
F_HZ = np.linspace(50e6, 20e9, 400)


def phase_velocity(eps_eff: float = EPS_EFF) -> float:
    """Return the phase velocity of the reference dielectric, in m/s."""
    return float(SPEED_OF_LIGHT / np.sqrt(eps_eff))


# ------------------------------------------------------- propagation constant


def test_lossless_propagation_constant_is_purely_imaginary() -> None:
    gamma = propagation_constant(F_HZ, eps_eff=EPS_EFF)

    assert np.allclose(gamma.real, 0.0)
    assert gamma.imag == pytest.approx(2 * np.pi * F_HZ * np.sqrt(EPS_EFF) / SPEED_OF_LIGHT)


def test_dielectric_loss_is_half_beta_times_tan_delta() -> None:
    tan_delta = 0.02
    gamma = propagation_constant(F_HZ, eps_eff=EPS_EFF, tan_delta=tan_delta)

    assert gamma.real == pytest.approx(gamma.imag * tan_delta / 2.0)


def test_conductor_loss_follows_the_square_root_of_frequency() -> None:
    gamma = propagation_constant(F_HZ, eps_eff=EPS_EFF, conductor_loss=3.0e-5)

    # Quadrupling the frequency must double the attenuation.
    low = np.argmin(np.abs(F_HZ - 1e9))
    high = np.argmin(np.abs(F_HZ - 4e9))
    assert gamma.real[high] / gamma.real[low] == pytest.approx(2.0, rel=1e-3)


# ----------------------------------------------------------- matched line


def test_matched_lossless_line_has_no_reflection_and_unit_transmission() -> None:
    network = uniform_line_network(F_HZ, length_m=LENGTH_M, eps_eff=EPS_EFF, z_c=50.0)

    assert np.allclose(network.s[:, 0, 0], 0.0, atol=1e-15)
    assert np.allclose(np.abs(network.s[:, 1, 0]), 1.0, atol=1e-12)


def test_matched_lossless_line_has_the_phase_of_a_pure_delay() -> None:
    """S21 must equal exp(-j*beta*l) exactly, the case with a known group delay."""
    network = uniform_line_network(F_HZ, length_m=LENGTH_M, eps_eff=EPS_EFF, z_c=50.0)
    beta_l = 2 * np.pi * F_HZ * np.sqrt(EPS_EFF) / SPEED_OF_LIGHT * LENGTH_M

    assert np.allclose(network.s[:, 1, 0], np.exp(-1j * beta_l), atol=1e-12)


def test_matched_lossy_line_attenuation_matches_the_closed_form() -> None:
    """For a matched line, |S21| in dB is exactly -8.686 * alpha * l."""
    tan_delta = 0.02
    conductor_loss = 3.256e-5
    network = uniform_line_network(
        F_HZ,
        length_m=LENGTH_M,
        eps_eff=EPS_EFF,
        z_c=50.0,
        tan_delta=tan_delta,
        conductor_loss=conductor_loss,
    )
    alpha = propagation_constant(
        F_HZ, eps_eff=EPS_EFF, tan_delta=tan_delta, conductor_loss=conductor_loss
    ).real

    expected_db = -20.0 * np.log10(np.e) * alpha * LENGTH_M
    assert 20.0 * np.log10(np.abs(network.s[:, 1, 0])) == pytest.approx(expected_db, abs=1e-9)


def test_line_is_reciprocal_and_symmetric() -> None:
    network = uniform_line_network(F_HZ, length_m=LENGTH_M, eps_eff=EPS_EFF, z_c=75.0)

    assert np.allclose(network.s[:, 1, 0], network.s[:, 0, 1])
    assert np.allclose(network.s[:, 0, 0], network.s[:, 1, 1])


def test_lossless_line_is_passive_and_conserves_power() -> None:
    network = uniform_line_network(F_HZ, length_m=LENGTH_M, eps_eff=EPS_EFF, z_c=75.0)
    power = np.abs(network.s[:, 0, 0]) ** 2 + np.abs(network.s[:, 1, 0]) ** 2

    assert power == pytest.approx(1.0, abs=1e-12)


# ------------------------------------------------------- mismatched line


def test_mismatched_line_peak_reflection_matches_the_closed_form() -> None:
    """Peak |S11| of a lossless mismatched line is 2|G| / (1 + |G|^2)."""
    z_c = 75.0
    length = 0.050
    reflection = (z_c - 50.0) / (z_c + 50.0)
    expected_peak = 2 * reflection / (1 + reflection**2)

    network = uniform_line_network(F_HZ, length_m=length, eps_eff=EPS_EFF, z_c=z_c)

    assert np.max(np.abs(network.s[:, 0, 0])) == pytest.approx(expected_peak, rel=1e-3)


def test_mismatched_line_ripple_period_matches_the_round_trip_delay() -> None:
    """Reflection peaks repeat every vp / (2 * l) in frequency.

    Individual peak positions are quantized by the frequency step, so the mean
    spacing is compared rather than each gap: on this grid consecutive gaps
    alternate between 1.55 and 1.60 GHz around the true 1.580 GHz period.
    """
    length = 0.050
    network = uniform_line_network(F_HZ, length_m=length, eps_eff=EPS_EFF, z_c=75.0)
    magnitude = np.abs(network.s[:, 0, 0])

    interior = np.arange(1, len(F_HZ) - 1)
    peaks = interior[(magnitude[1:-1] > magnitude[:-2]) & (magnitude[1:-1] > magnitude[2:])]
    mean_spacing = float(np.mean(np.diff(F_HZ[peaks])))

    assert len(peaks) > 5
    assert mean_spacing == pytest.approx(phase_velocity() / (2 * length), rel=5e-3)


def test_uniform_line_agrees_with_the_scikit_rf_media() -> None:
    """Cross-check against an independent implementation of the same physics."""
    z_c = 75.0
    length = 0.020
    gamma = propagation_constant(F_HZ, eps_eff=EPS_EFF, tan_delta=0.01)
    frequency = skrf.Frequency.from_f(F_HZ, unit="hz")

    # With z0_port set, scikit-rf renormalizes the line to the port impedance,
    # which is exactly the embedded mismatched line our formula describes.
    media = skrf.media.DefinedGammaZ0(frequency=frequency, z0_port=50.0, z0=z_c, gamma=gamma)
    expected = media.line(length, unit="m")
    actual = uniform_line_network(F_HZ, length_m=length, eps_eff=EPS_EFF, z_c=z_c, tan_delta=0.01)

    assert np.allclose(actual.s, expected.s, atol=1e-10)


# --------------------------------------------------------------- termination


def test_termination_reflection_is_the_textbook_coefficient() -> None:
    network = termination_network(F_HZ, z_load=60.0)

    assert network.s.shape == (len(F_HZ), 1, 1)
    assert network.s[:, 0, 0] == pytest.approx((60.0 - 50.0) / (60.0 + 50.0))


def test_matched_termination_does_not_reflect() -> None:
    network = termination_network(F_HZ, z_load=50.0)

    assert np.allclose(network.s, 0.0)


# -------------------------------------------------------------- coupled pair


def _coupled() -> skrf.Network:
    return coupled_pair_network(F_HZ, length_m=0.030, eps_eff=EPS_EFF, z_even=60.0, z_odd=40.0)


def test_coupled_pair_is_reciprocal() -> None:
    s = _coupled().s

    assert np.allclose(s, np.transpose(s, (0, 2, 1)))


def test_coupled_pair_is_passive() -> None:
    """No row of a lossless S-matrix may deliver more power than was injected."""
    s = _coupled().s
    row_power = np.sum(np.abs(s) ** 2, axis=2)

    assert np.all(row_power <= 1.0 + 1e-9)
    assert row_power == pytest.approx(1.0, abs=1e-9)


def test_coupled_pair_has_the_documented_port_ordering() -> None:
    """Ports 1-2 are the near-end pair and 3-4 the far-end pair."""
    s = _coupled().s

    # The through path 1->3 must dominate the two crosstalk paths.
    assert np.mean(np.abs(s[:, 2, 0])) > np.mean(np.abs(s[:, 1, 0]))
    assert np.mean(np.abs(s[:, 2, 0])) > np.mean(np.abs(s[:, 3, 0]))


def test_coupled_pair_near_end_crosstalk_is_the_mode_difference() -> None:
    """S21 must equal (Gamma_even - Gamma_odd) / 2 by even/odd superposition."""
    length = 0.030
    gamma_l = propagation_constant(F_HZ, eps_eff=EPS_EFF) * length
    refl_e, _ = uniform_line_s(gamma_l, z_c=60.0)
    refl_o, _ = uniform_line_s(gamma_l, z_c=40.0)

    assert np.allclose(_coupled().s[:, 1, 0], (refl_e - refl_o) / 2.0)


def test_uncoupled_pair_has_no_crosstalk() -> None:
    """Equal even and odd impedances mean no coupling, hence no crosstalk at all."""
    network = coupled_pair_network(F_HZ, length_m=0.030, eps_eff=EPS_EFF, z_even=50.0, z_odd=50.0)

    assert np.allclose(network.s[:, 1, 0], 0.0, atol=1e-15)
    assert np.allclose(network.s[:, 3, 0], 0.0, atol=1e-15)
    assert np.allclose(np.abs(network.s[:, 2, 0]), 1.0, atol=1e-12)


# --------------------------------------------------------------- shunt stub


def test_stub_forces_a_null_at_the_quarter_wave_frequency() -> None:
    """An open stub a quarter wavelength long shorts the junction: vp / (4 l)."""
    null_hz = 10e9
    length = phase_velocity() / (4 * null_hz)
    network = shunt_stub_network(
        F_HZ, stub_length_m=length, eps_eff=EPS_EFF, tan_delta=0.02, conductor_loss=3.256e-5
    )

    magnitude = np.abs(network.s[:, 1, 0])

    assert F_HZ[np.argmin(magnitude)] == pytest.approx(null_hz, rel=5e-3)
    assert 20 * np.log10(np.min(magnitude)) < -20.0


def test_a_lossless_stub_null_is_far_deeper_than_a_lossy_one() -> None:
    """Loss is what makes a real null finite; without it the stub shorts completely."""
    length = phase_velocity() / (4 * 10e9)
    lossless = shunt_stub_network(F_HZ, stub_length_m=length, eps_eff=EPS_EFF)
    lossy = shunt_stub_network(
        F_HZ, stub_length_m=length, eps_eff=EPS_EFF, tan_delta=0.02, conductor_loss=3.256e-5
    )

    assert np.min(np.abs(lossless.s[:, 1, 0])) < np.min(np.abs(lossy.s[:, 1, 0]))


def test_stub_reflects_everything_at_the_null() -> None:
    """What does not pass must come back: the stub is a short circuit there."""
    length = phase_velocity() / (4 * 10e9)
    network = shunt_stub_network(F_HZ, stub_length_m=length, eps_eff=EPS_EFF)
    null_index = int(np.argmin(np.abs(network.s[:, 1, 0])))

    assert np.abs(network.s[null_index, 0, 0]) == pytest.approx(1.0, abs=1e-3)


def test_stub_away_from_the_null_passes_nearly_everything() -> None:
    """At low frequency the stub is an open circuit and does nothing."""
    length = phase_velocity() / (4 * 10e9)
    network = shunt_stub_network(F_HZ, stub_length_m=length, eps_eff=EPS_EFF)

    assert np.abs(network.s[0, 1, 0]) == pytest.approx(1.0, abs=0.02)


def test_stub_network_is_passive_and_reciprocal() -> None:
    length = phase_velocity() / (4 * 10e9)
    network = shunt_stub_network(
        F_HZ, stub_length_m=length, eps_eff=EPS_EFF, tan_delta=0.02, conductor_loss=3.256e-5
    )
    row_power = np.sum(np.abs(network.s) ** 2, axis=2)

    assert np.all(row_power <= 1.0 + 1e-12)
    assert np.allclose(network.s[:, 1, 0], network.s[:, 0, 1])
