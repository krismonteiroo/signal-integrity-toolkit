"""Tests for the browser interface's logic layer.

These are ordinary pytest functions, with no Streamlit involved, because
``gui.state`` deliberately contains no Streamlit. That is the payoff of the
split: the behaviour behind every control is tested by calling a function
rather than by driving a page.

The emphasis is on the rules holding here as firmly as they do on the command
line. A browser is where a user most expects a tool to be helpfully permissive,
and helpfully permissive is how a wrong number reaches a report.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from si_toolkit.core.models import NetworkFile
from si_toolkit.core.reference import uniform_line_network
from si_toolkit.errors import AnalysisError, PortIndexError
from si_toolkit.gui import state
from si_toolkit.parsing import ParameterSpec

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"
IDEAL = DATA_DIR / "line_ideal_10mm.s2p"
LOSSY = DATA_DIR / "line_lossy_10mm.s2p"
COUPLED = DATA_DIR / "coupled_pair_30mm.s4p"
TERMINATION = DATA_DIR / "termination_60ohm.s1p"


def load(path: Path) -> NetworkFile:
    """Load a shipped dataset, failing the test if it cannot be read."""
    outcome = state.load_path(path)
    assert outcome.network is not None, outcome.error
    return outcome.network


# ------------------------------------------------------------- sample data


def test_shipped_datasets_are_discoverable() -> None:
    """The app must be useful with no file to hand."""
    samples = state.sample_datasets()

    assert len(samples) == 6
    assert all(path.suffix.lower().startswith(".s") for path in samples)
    assert any(path.name == "line_ideal_10mm.s2p" for path in samples)


# ------------------------------------------------------------- loading


def test_a_file_on_disk_loads() -> None:
    outcome = state.load_path(IDEAL)

    assert outcome.ok
    assert outcome.error is None
    assert outcome.name == "line_ideal_10mm.s2p"
    assert outcome.network is not None
    assert outcome.network.n_ports == 2


def test_a_missing_file_returns_a_sentence_rather_than_raising() -> None:
    """A list of files cannot abort because one of them is bad."""
    outcome = state.load_path("absent.s2p")

    assert not outcome.ok
    assert outcome.network is None
    assert outcome.error is not None
    assert "not found" in outcome.error


def test_an_upload_loads_from_its_bytes() -> None:
    outcome = state.load_bytes("line_ideal_10mm.s2p", IDEAL.read_bytes())

    assert outcome.ok
    assert outcome.network is not None
    assert outcome.network.n_ports == 2
    assert outcome.network.frequency.n_points == 400


def test_an_upload_keeps_the_name_the_user_recognizes() -> None:
    """The staged temporary path must not leak into labels or reports."""
    outcome = state.load_bytes("my_measurement.s2p", IDEAL.read_bytes())

    assert outcome.network is not None
    assert outcome.network.label == "my_measurement"
    assert str(outcome.network.path) == "my_measurement.s2p"
    assert "Temp" not in str(outcome.network.path)
    assert "tmp" not in str(outcome.network.path).lower()


def test_an_uploaded_four_port_keeps_its_port_count() -> None:
    """Port count comes from the extension, so the staged name must preserve it."""
    outcome = state.load_bytes("quad.s4p", COUPLED.read_bytes())

    assert outcome.network is not None
    assert outcome.network.n_ports == 4


def test_an_upload_gets_the_same_validation_as_the_command_line() -> None:
    """The browser must not be the permissive door into the toolkit."""
    no_option_line = b"1e9 0.1 0.0 0.9 0.0 0.9 0.0 0.1 0.0\n2e9 0.2 0.0 0.8 0.0 0.8 0.0 0.2 0.0\n"

    outcome = state.load_bytes("bad.s2p", no_option_line)

    assert not outcome.ok
    assert outcome.error is not None
    assert "option line" in outcome.error


def test_an_upload_with_an_unsupported_extension_is_refused() -> None:
    outcome = state.load_bytes("data.txt", IDEAL.read_bytes())

    assert not outcome.ok
    assert outcome.error is not None
    assert "extension" in outcome.error


def test_describe_reports_the_sweep() -> None:
    described = state.describe(load(IDEAL))

    assert described["Ports"] == "2"
    assert described["Points"] == "400"
    assert described["Stop"] == "20 GHz"
    assert described["Spacing"] == "uniform"
    assert described["Z0"] == "50 ohm"


# ------------------------------------------------------ parameter listing


def test_a_one_port_offers_only_its_reflection() -> None:
    """Offering a control that errors when used is the commonest GUI defect."""
    specs = state.available_parameters(load(TERMINATION))

    assert [spec.label for spec in specs] == ["S11"]


def test_a_two_port_offers_four_single_ended_and_four_mixed_mode() -> None:
    labels = [spec.label for spec in state.available_parameters(load(LOSSY))]

    assert labels[:4] == ["S11", "S22", "S21", "S12"]
    assert set(labels[4:]) == {"Sdd11", "Scc11", "Scd11", "Sdc11"}


def test_a_four_port_offers_every_parameter_and_both_pairs() -> None:
    specs = state.available_parameters(load(COUPLED))
    labels = [spec.label for spec in specs]

    assert len(specs) == 32  # 16 single-ended, 16 mixed-mode
    assert "S31" in labels
    assert "Sdd21" in labels
    assert "Scd21" in labels


def test_reflections_are_listed_first() -> None:
    """A user opening a file usually wants the match first."""
    specs = state.available_parameters(load(COUPLED))

    assert [spec.label for spec in specs[:4]] == ["S11", "S22", "S33", "S44"]


def test_default_pairing_is_consecutive_ports() -> None:
    assert state.default_pairs(load(COUPLED)) == [(1, 2), (3, 4)]
    assert state.default_pairs(load(LOSSY)) == [(1, 2)]


# ------------------------------------------------------------ band limits


def test_a_band_narrows_the_data_not_just_the_view() -> None:
    """A worst case quoted after narrowing must be the worst case in the band."""
    full = load(COUPLED)

    limited = state.band_limited(full, 5e9, 10e9)

    assert limited.frequency.n_points < full.frequency.n_points
    assert limited.frequency.start_hz >= 5e9
    assert limited.frequency.stop_hz <= 10e9
    assert limited.n_ports == full.n_ports


def test_band_limiting_preserves_the_values_it_keeps() -> None:
    full = load(LOSSY)
    limited = state.band_limited(full, 5e9, 10e9)

    inside = (full.frequency.hz >= 5e9) & (full.frequency.hz <= 10e9)
    assert limited.s(2, 1) == pytest.approx(full.s(2, 1)[inside])
    assert limited.reference_impedance[0, 0] == pytest.approx(50.0)


def test_a_band_covering_everything_returns_the_same_network() -> None:
    """No copy, no resampling, nothing to go wrong when the band is the sweep."""
    full = load(LOSSY)

    assert state.band_limited(full, 0.0, 1e12) is full


def test_a_band_too_narrow_to_analyse_is_refused() -> None:
    full = load(LOSSY)

    with pytest.raises(AnalysisError, match="at least 2"):
        state.band_limited(full, 5.01e9, 5.02e9)


def test_a_narrowed_summary_reports_the_band_not_the_sweep() -> None:
    """The reason band limiting exists: the quoted worst case must follow."""
    full = load(DATA_DIR / "line_mismatched_50mm.s2p")
    worst_overall = state.summarize_network(full).ports[0].worst_return_loss_db

    quiet_band = state.band_limited(full, 0.05e9, 0.5e9)
    worst_in_band = state.summarize_network(quiet_band).ports[0].worst_return_loss_db

    assert worst_in_band > worst_overall


# ---------------------------------------------------------------- traces


def test_single_ended_traces_are_built() -> None:
    traces = state.build_traces(load(LOSSY), [ParameterSpec(2, 1), ParameterSpec(1, 1)])

    assert [item.name for item in traces] == ["S21", "S11"]


def test_mixed_mode_traces_are_converted_on_demand() -> None:
    traces = state.build_traces(load(COUPLED), [ParameterSpec(2, 1, "dd")])

    assert traces[0].name == "Sdd21"
    assert len(traces[0]) == 200


def test_single_ended_and_mixed_mode_can_be_mixed_in_one_request() -> None:
    specs = [ParameterSpec(3, 1), ParameterSpec(2, 1, "dd"), ParameterSpec(2, 1, "cc")]

    traces = state.build_traces(load(COUPLED), specs)

    assert [item.name for item in traces] == ["S31", "Sdd21", "Scc21"]


def test_an_explicit_pairing_is_honoured() -> None:
    coupled = load(COUPLED)

    default = state.build_traces(coupled, [ParameterSpec(2, 1, "dd")])
    remapped = state.build_traces(coupled, [ParameterSpec(2, 1, "dd")], pairs=[(1, 3), (2, 4)])

    assert not np.allclose(default[0].values, remapped[0].values)


def test_a_parameter_the_network_lacks_is_rejected() -> None:
    with pytest.raises(PortIndexError):
        state.build_traces(load(LOSSY), [ParameterSpec(4, 1)])


# ----------------------------------------------------------- group delay


def test_group_delay_is_returned_for_a_single_ended_parameter() -> None:
    result, reason = state.delay_outcome(load(IDEAL), ParameterSpec(2, 1))

    assert reason is None
    assert result is not None
    assert result.mean_s == pytest.approx(63.289e-12, abs=1e-15)


def test_group_delay_of_a_mixed_mode_parameter_is_declined_with_a_reason() -> None:
    result, reason = state.delay_outcome(load(COUPLED), ParameterSpec(2, 1, "dd"))

    assert result is None
    assert reason is not None
    assert "Sdd21" in reason


def test_a_sweep_too_coarse_returns_the_refusal_rather_than_raising() -> None:
    """The page must be able to show the reason and offer the override."""
    f_hz = np.arange(1, 40, dtype=np.float64) * 1e9
    coarse = NetworkFile(
        uniform_line_network(f_hz, length_m=0.080, eps_eff=3.6), Path("coarse.s2p")
    )

    result, reason = state.delay_outcome(coarse, ParameterSpec(2, 1))

    assert result is None
    assert reason is not None
    assert "too coarse" in reason

    overridden, reason_again = state.delay_outcome(coarse, ParameterSpec(2, 1), strict=False)
    assert overridden is not None
    assert reason_again is None


# ------------------------------------------------------------ comparison


def test_networks_on_one_axis_compare_without_asking() -> None:
    outcome = state.compare_networks([load(IDEAL), load(LOSSY)], ParameterSpec(2, 1))

    assert outcome.ok
    assert outcome.comparison is not None
    assert not outcome.comparison.aligned
    assert not outcome.interpolation_would_help


def test_mismatched_axes_still_produce_an_overlay() -> None:
    """Different sweeps no longer block a comparison; they only limit the difference."""
    outcome = state.compare_networks([load(IDEAL), load(COUPLED)], ParameterSpec(2, 1))

    assert outcome.ok
    assert outcome.error is None
    assert outcome.comparison is not None
    assert not outcome.comparison.aligned
    assert [len(item.frequency) for item in outcome.comparison.traces] == [400, 200]


def test_accepting_interpolation_produces_the_comparison() -> None:
    outcome = state.compare_networks(
        [load(IDEAL), load(COUPLED)], ParameterSpec(2, 1), interpolate=True
    )

    assert outcome.ok
    assert outcome.comparison is not None
    assert outcome.comparison.aligned


def test_sweeps_that_do_not_overlap_are_not_offered_interpolation() -> None:
    """Offering a choice that cannot work is worse than not offering it."""
    low = NetworkFile(
        uniform_line_network(np.linspace(1e9, 2e9, 50), length_m=0.01, eps_eff=3.6),
        Path("low.s2p"),
        label="low",
    )
    high = NetworkFile(
        uniform_line_network(np.linspace(10e9, 20e9, 50), length_m=0.01, eps_eff=3.6),
        Path("high.s2p"),
        label="high",
    )

    outcome = state.compare_networks([low, high], ParameterSpec(2, 1))

    assert outcome.ok, "an overlay of two disjoint sweeps is still a valid picture"
    assert not outcome.interpolation_would_help, "nothing can bridge sweeps that never meet"
    assert outcome.comparison is not None
    assert not outcome.comparison.has_numeric_difference
    assert outcome.comparison.overlap_hz is None


def test_comparing_a_mixed_mode_parameter_is_declined_with_guidance() -> None:
    outcome = state.compare_networks([load(COUPLED), load(COUPLED)], ParameterSpec(2, 1, "dd"))

    assert not outcome.ok
    assert outcome.error is not None
    assert "mixed-mode" in outcome.error


# ----------------------------------------------- the launcher's first run


def test_the_first_run_prompt_is_disarmed(tmp_path: Path) -> None:
    """Without this, Streamlit waits on an Email: prompt and never serves.

    Verified against Streamlit 1.68: the welcome prompt blocks startup
    entirely, so the port never opens and the command looks like it hung.
    """
    from si_toolkit.gui.launch import ensure_no_first_run_prompt

    target = tmp_path / ".streamlit" / "credentials.toml"

    assert ensure_no_first_run_prompt(target) is True
    assert target.exists()
    assert 'email = ""' in target.read_text(encoding="utf-8")


def test_an_existing_credentials_file_is_left_alone(tmp_path: Path) -> None:
    """The user's own Streamlit settings must not be overwritten."""
    from si_toolkit.gui.launch import ensure_no_first_run_prompt

    target = tmp_path / ".streamlit" / "credentials.toml"
    target.parent.mkdir(parents=True)
    target.write_text('[general]\nemail = "someone@example.com"\n', encoding="utf-8")

    assert ensure_no_first_run_prompt(target) is False
    assert "someone@example.com" in target.read_text(encoding="utf-8")


def test_an_unwritable_location_is_not_fatal(tmp_path: Path) -> None:
    """Failing to write the file is worth a prompt, not a crash."""
    from si_toolkit.gui.launch import ensure_no_first_run_prompt

    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")

    assert ensure_no_first_run_prompt(blocker / "credentials.toml") is False


def test_the_credentials_path_is_the_one_streamlit_reads() -> None:
    from si_toolkit.gui.launch import credentials_path

    path = credentials_path()

    assert path.name == "credentials.toml"
    assert path.parent.name == ".streamlit"
