"""Tests for the TDR: closed forms first, the cross-check second.

The staircase dataset was generated from exact section impedances at exact
positions, so the profile has a known right answer: this is verification
against the physics the data was built from, not against another
implementation of the same guess. scikit-rf's ``step_response`` is then the
independent implementation the result is held against, the same pattern the
group delay used.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from si_toolkit.core import tdr
from si_toolkit.core.interpret import ripple_period_hz
from si_toolkit.core.reference import stepped_line_network
from si_toolkit.core.sparam import magnitude_db
from si_toolkit.errors import AnalysisError
from si_toolkit.io.loader import load_network

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"

#: The parameters every synthetic dataset shares (01__generate_datasets.py).
EPS_EFF = 3.6
F_HZ = np.arange(1, 401, dtype=np.float64) * 50e6

#: The staircase the dataset was generated from: (z_c ohm, length m).
STAIR = ((50.0, 0.010), (75.0, 0.015), (50.0, 0.010))


def profile_of(name: str, **kwargs: object) -> tdr.TdrProfile:
    """Return the S11 profile of one shipped dataset."""
    network = load_network(DATA_DIR / name)
    return tdr.tdr_profile(network.frequency.hz, network.s(1, 1), **kwargs)  # type: ignore[arg-type]


def plateau(profile: tdr.TdrProfile, low_mm: float, high_mm: float) -> float:
    """Return the median impedance between two distances."""
    distance = tdr.distance_m(profile.time_s, EPS_EFF) * 1e3
    keep = (distance > low_mm) & (distance < high_mm)
    return float(np.median(profile.z_ohm[keep]))


# ------------------------------------------------------------- closed forms


def test_a_matched_line_reads_flat_at_the_reference_impedance() -> None:
    """The null case: no discontinuity anywhere, 50 ohm everywhere."""
    network = stepped_line_network(F_HZ, [(50.0, 0.03)], eps_eff=EPS_EFF)
    profile = tdr.tdr_profile(F_HZ, network.s[:, 0, 0])

    distance = tdr.distance_m(profile.time_s, EPS_EFF) * 1e3
    zone = profile.z_ohm[(distance > 2) & (distance < 60)]

    assert float(np.max(np.abs(zone - 50.0))) < 0.01
    assert profile.dc_gamma == pytest.approx(0.0, abs=1e-6)


def test_the_staircase_recovers_its_plateaus() -> None:
    """The dataset was built from 50/75/50 ohm; the profile must say so."""
    profile = profile_of("line_stepped_z.s2p")

    assert plateau(profile, 4, 8) == pytest.approx(50.0, abs=0.5)
    assert plateau(profile, 13, 21) == pytest.approx(75.0, abs=0.5)
    # The third plateau is reached through two discontinuities, and a plain
    # (non-peeled) TDR carries their masking bias. The tolerance states the
    # bias rather than hiding it.
    assert plateau(profile, 28, 33) == pytest.approx(50.0, abs=1.5)


def test_the_steps_sit_where_the_sections_end() -> None:
    """10 mm and 25 mm, by construction of the dataset."""
    profile = profile_of("line_stepped_z.s2p")

    steps = tdr.largest_steps(profile)
    positions_mm = [tdr.distance_m(np.array([t]), EPS_EFF)[0] * 1e3 for t, _ in steps]

    assert len(steps) == 2
    assert positions_mm[0] == pytest.approx(10.0, abs=0.3)
    assert positions_mm[1] == pytest.approx(25.0, abs=1.0)
    assert steps[0][1] == pytest.approx(+25.0, abs=1.0), "50 to 75 ohm"
    assert steps[1][1] == pytest.approx(-25.0, abs=1.5), "75 back to 50 ohm"


def test_the_mismatched_line_ends_at_its_known_length() -> None:
    """The shipped 50 mm line: its far end must appear at 50 mm."""
    profile = profile_of("line_mismatched_50mm.s2p")

    steps = tdr.largest_steps(profile)
    far_end_mm = tdr.distance_m(np.array([steps[-1][0]]), EPS_EFF)[0] * 1e3

    assert far_end_mm == pytest.approx(50.0, abs=0.5)


def test_tdr_and_the_ripple_period_name_the_same_round_trip() -> None:
    """Two independent code paths, one physical quantity.

    ``ripple_period_hz`` reads the round-trip time between two reflections
    from the frequency domain; the TDR reads the same two reflections in
    time. They must agree, and neither knows about the other.
    """
    network = load_network(DATA_DIR / "line_mismatched_50mm.s2p")
    period = ripple_period_hz(network.frequency.hz, magnitude_db(network.s(1, 1)))
    assert period is not None

    profile = tdr.tdr_profile(network.frequency.hz, network.s(1, 1))
    steps = tdr.largest_steps(profile)
    # The TDR time axis is already two-way, so the gap between the two steps
    # IS the round trip - no factor of two on top.
    tdr_round_trip = steps[-1][0] - steps[0][0]

    assert tdr_round_trip == pytest.approx(1.0 / period, rel=0.01)


# ------------------------------------------------------------- the windows


@pytest.mark.parametrize("window", tdr.WINDOWS)
def test_every_window_still_recovers_the_middle_plateau(window: str) -> None:
    """The window moves the ringing, never the plateau level."""
    profile = profile_of("line_stepped_z.s2p", window=window)

    assert plateau(profile, 14, 21) == pytest.approx(75.0, abs=0.5)
    assert profile.window == window


def test_the_rectangular_window_rings_more_than_kaiser() -> None:
    """The trade the window exists to make, measured rather than asserted."""
    bare = profile_of("line_stepped_z.s2p", window="rectangular")
    tapered = profile_of("line_stepped_z.s2p", window="kaiser")

    def ripple(profile: tdr.TdrProfile) -> float:
        distance = tdr.distance_m(profile.time_s, EPS_EFF) * 1e3
        keep = (distance > 13) & (distance < 22)
        return float(np.max(np.abs(profile.z_ohm[keep] - 75.0)))

    assert ripple(bare) > 2 * ripple(tapered)


def test_every_window_is_pinned_to_one_at_dc() -> None:
    """Otherwise the step settles to a windowed copy of the DC value."""
    for kind in tdr.WINDOWS:
        taper = tdr.spectral_window(kind, 64)
        assert taper[0] == pytest.approx(1.0)
        assert taper.size == 64


def test_an_unknown_window_is_refused_by_name() -> None:
    with pytest.raises(AnalysisError, match="unknown window"):
        tdr.spectral_window("tukey", 64)


# ------------------------------------------------------- the scikit-rf check


def test_the_step_response_agrees_with_scikit_rf() -> None:
    """The independent implementation, same pattern as the group delay.

    scikit-rf's ``step_response`` uses its own windowing and padding, so the
    curves are not sample-identical; what must agree is the physics: the
    plateau levels of the reflection step response.
    """
    import skrf

    network = skrf.Network(str(DATA_DIR / "line_stepped_z.s2p"))
    t_ref, step_ref = network.s11.step_response(window="hamming", pad=2000)

    ours = profile_of("line_stepped_z.s2p", window="hamming")

    # Compare the step level on the middle plateau (75 ohm -> gamma 0.2).
    def level(time: np.ndarray, step: np.ndarray) -> float:
        # the plateau spans the two-way times of 10..25 mm
        low = 2 * 0.013 * EPS_EFF**0.5 / tdr.SPEED_OF_LIGHT
        high = 2 * 0.021 * EPS_EFF**0.5 / tdr.SPEED_OF_LIGHT
        return float(np.median(step[(time > low) & (time < high)]))

    ours_level = level(ours.time_s, ours.gamma_step)
    skrf_level = level(t_ref, step_ref)

    assert ours_level == pytest.approx(0.2, abs=0.005)
    # scikit-rf windows without pinning DC to 1, which scales its settled
    # levels by a few percent; its answer is the same physics to that
    # convention. Held loosely on purpose, and the gap itself is bounded so
    # a real disagreement cannot hide inside the allowance.
    assert skrf_level == pytest.approx(0.2, abs=0.02)
    assert abs(ours_level - skrf_level) < 0.02


# ------------------------------------------------------------------ gating


def test_reject_gating_the_connector_recovers_the_plateau() -> None:
    """The point of the gate: read the line behind the launch."""
    raw = profile_of("line_stepped_z_connector.s2p")
    stop_s = 2 * 0.004 * EPS_EFF**0.5 / tdr.SPEED_OF_LIGHT
    gated = tdr.time_gate(raw, start_s=0.0, stop_s=stop_s, mode="reject", rolloff_s=15e-12)

    assert plateau(raw, 14, 22) > 79.0, "the raw profile must actually be biased"
    assert plateau(gated, 14, 22) == pytest.approx(75.0, abs=1.5)
    assert gated.gated and not raw.gated


def test_gating_an_empty_region_changes_nothing() -> None:
    """The negative control: a gate over nothing is a no-op."""
    raw = profile_of("line_stepped_z_connector.s2p")
    start_s = 2 * 0.040 * EPS_EFF**0.5 / tdr.SPEED_OF_LIGHT
    stop_s = 2 * 0.045 * EPS_EFF**0.5 / tdr.SPEED_OF_LIGHT
    gated = tdr.time_gate(raw, start_s=start_s, stop_s=stop_s, mode="reject")

    distance = tdr.distance_m(raw.time_s, EPS_EFF) * 1e3
    inside = distance < 35

    assert float(np.max(np.abs(gated.z_ohm[inside] - raw.z_ohm[inside]))) < 0.01


def test_keep_gating_flattens_everything_outside() -> None:
    raw = profile_of("line_stepped_z_connector.s2p")
    stop_s = 2 * 0.012 * EPS_EFF**0.5 / tdr.SPEED_OF_LIGHT
    gated = tdr.time_gate(raw, start_s=0.0, stop_s=stop_s, mode="keep")

    distance = tdr.distance_m(raw.time_s, EPS_EFF) * 1e3
    tail = gated.z_ohm[(distance > 30) & (distance < 45)]

    assert float(np.max(tail) - np.min(tail)) < 0.5, "nothing may move beyond the gate"


def test_an_empty_gate_is_refused() -> None:
    raw = profile_of("line_stepped_z.s2p")
    with pytest.raises(AnalysisError, match="empty gate"):
        tdr.time_gate(raw, start_s=1e-10, stop_s=1e-10)


def test_an_unknown_gate_mode_is_refused() -> None:
    raw = profile_of("line_stepped_z.s2p")
    with pytest.raises(AnalysisError, match="gate mode"):
        tdr.time_gate(raw, start_s=0, stop_s=1e-10, mode="bandpass")


# ------------------------------------------------------------- the refusals


def test_a_non_uniform_sweep_is_refused() -> None:
    # Spelled out: newer numpy infers floating[Any] here, and the readers
    # take float64. CI runs a newer numpy than this machine, which is how
    # the difference surfaced.
    hz = np.concatenate([np.arange(1, 51) * 50e6, np.arange(26, 51) * 200e6], dtype=np.float64)
    network = stepped_line_network(hz, [(75.0, 0.02)], eps_eff=EPS_EFF)

    with pytest.raises(AnalysisError, match="non-uniform"):
        tdr.tdr_profile(hz, network.s[:, 0, 0])


def test_an_off_grid_sweep_is_refused() -> None:
    """Uniform but not harmonic: f_k = 25 MHz + k*50 MHz is off the k*df grid."""
    hz = np.arange(1, 401, dtype=np.float64) * 50e6 + 25e6
    network = stepped_line_network(hz, [(75.0, 0.02)], eps_eff=EPS_EFF)

    with pytest.raises(AnalysisError, match="harmonic grid"):
        tdr.tdr_profile(hz, network.s[:, 0, 0])


def test_a_sweep_starting_too_high_for_dc_is_refused() -> None:
    """Synthesising DC across a 10% gap would be guesswork, and says so."""
    hz = np.arange(40, 401, dtype=np.float64) * 50e6  # starts at 2 GHz of 20
    network = stepped_line_network(hz, [(75.0, 0.02)], eps_eff=EPS_EFF)

    with pytest.raises(AnalysisError, match="guesswork"):
        tdr.tdr_profile(hz, network.s[:, 0, 0])


def test_a_tiny_sweep_is_refused() -> None:
    hz = np.arange(1, 5, dtype=np.float64) * 50e6
    with pytest.raises(AnalysisError, match="real sweep"):
        tdr.tdr_profile(hz, np.zeros(4, dtype=np.complex128))


# ---------------------------------------------------- the printed figures


def test_resolution_and_range_match_their_closed_forms() -> None:
    """c/(2*BW*sqrt(eps)) and c/(2*df*sqrt(eps)), the figures on the chart."""
    assert tdr.spatial_resolution_m(20e9, 4.0) == pytest.approx(3.7475e-3, rel=1e-4)
    assert tdr.alias_free_range_m(50e6, 4.0) == pytest.approx(1.499, rel=1e-3)


def test_distance_runs_at_the_reduced_speed_of_light() -> None:
    """One nanosecond two-way at eps 4 is 74.9 mm one-way."""
    d = tdr.distance_m(np.array([1e-9]), 4.0)

    assert d[0] == pytest.approx(0.0749481145)


def test_distance_refuses_a_permittivity_below_one() -> None:
    with pytest.raises(AnalysisError, match="below 1"):
        tdr.distance_m(np.array([1e-9]), 0.5)


def test_the_dc_fit_is_reported_not_hidden() -> None:
    profile = profile_of("line_stepped_z.s2p")

    assert 0.0 < profile.dc_fit_span_fraction <= 0.1
    assert -1.0 <= profile.dc_gamma <= 1.0


# ------------------------------------------- the real-VNA-grid escape hatch


def off_grid_staircase() -> tuple[np.ndarray, np.ndarray]:
    """Return the staircase swept the way a real VNA sweeps.

    10 MHz start, 12.4975 MHz step - uniform, off the harmonic grid. The
    exact shape that produced the first field refusal.
    """
    hz = 10e6 + np.arange(1600, dtype=np.float64) * 12.4975e6
    network = stepped_line_network(hz, list(STAIR), eps_eff=EPS_EFF)
    return hz, network.s[:, 0, 0]


def test_an_off_grid_sweep_is_refused_by_default_with_the_way_out_named() -> None:
    """The refusal stands - resampling computes points - but names the option."""
    hz, gamma = off_grid_staircase()

    with pytest.raises(AnalysisError, match="explicit option"):
        tdr.tdr_profile(hz, gamma)


def test_resampling_recovers_the_plateaus_on_a_real_vna_grid() -> None:
    """Opting in, the off-grid staircase reads back as the staircase."""
    hz, gamma = off_grid_staircase()

    profile = tdr.tdr_profile(hz, gamma, resample=True)

    assert profile.resampled is True
    assert plateau(profile, 4, 8) == pytest.approx(50.0, abs=0.5)
    assert plateau(profile, 13, 21) == pytest.approx(75.0, abs=0.5)


def test_resampling_an_already_harmonic_sweep_changes_nothing() -> None:
    """The option is a no-op where there is nothing to fix, and says so."""
    allowed = profile_of("line_stepped_z.s2p", resample=True)
    plain = profile_of("line_stepped_z.s2p")

    assert allowed.resampled is False
    assert np.array_equal(allowed.z_ohm, plain.z_ohm)


def test_resampling_stays_inside_the_measured_span() -> None:
    """Interpolation only: no grid point below the first measured frequency."""
    hz, gamma = off_grid_staircase()

    grid, _ = tdr.harmonic_resample(hz, gamma)

    assert grid[0] >= hz[0] - 1e-3
    assert grid[-1] <= hz[-1] + 1e-3
    step = float(np.median(np.diff(grid)))
    indices = grid / step
    assert float(np.max(np.abs(indices - np.round(indices)))) < 1e-6


def test_a_gated_profile_remembers_it_was_resampled() -> None:
    hz, gamma = off_grid_staircase()
    profile = tdr.tdr_profile(hz, gamma, resample=True)

    gated = tdr.time_gate(profile, start_s=0.0, stop_s=50e-12)

    assert gated.resampled is True
