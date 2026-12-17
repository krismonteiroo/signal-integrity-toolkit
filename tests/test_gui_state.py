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

    assert len(samples) == 8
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


@pytest.mark.gui
def test_the_launcher_offers_a_port_and_a_browser_switch() -> None:
    """The whole launcher now. Dash has no first-run prompt to disarm.

    Streamlit blocked on an "Email:" question before it would serve, so the
    launcher had to write a credentials file first and four tests guarded
    that. Dash is an ordinary WSGI application: it is listening as soon as it
    binds.
    """
    import argparse
    from unittest.mock import patch

    from si_toolkit.gui import launch

    # The launcher imports build_app inside main() so that --help does not
    # pull Dash in, which is why this patches it where it is defined.
    with (
        patch("si_toolkit.gui.app.build_app") as build,
        patch("webbrowser.open") as browser,
    ):
        launch.main(["--port", "9999", "--no-browser"])

    build.assert_called_once()
    build.return_value.run.assert_called_once()
    assert build.return_value.run.call_args.kwargs["port"] == 9999
    browser.assert_not_called()
    assert isinstance(launch.DEFAULT_PORT, int)
    assert argparse  # the launcher parses its own arguments


@pytest.mark.gui
def test_debug_runs_the_checks_without_pretending_to_reload() -> None:
    """--debug is the checks, and nothing here claims otherwise.

    Three ways of asking for a reload were measured against a real server
    and a real edit, and none picked up a changed callback: Dash's hot
    reload replaces Flask's reloader with one that refreshes the browser
    and re-serves assets but never re-imports Python. A flag whose help
    promises something it cannot do is worse than no flag.
    """
    from unittest.mock import patch

    from si_toolkit.gui import launch

    with patch("si_toolkit.gui.app.build_app") as build, patch("webbrowser.open"):
        launch.main(["--no-browser", "--debug"])

    quiet = build.return_value.run.call_args.kwargs
    assert quiet["debug"] is True, "the duplicate-callback check runs"
    assert quiet["use_reloader"] is False
    assert quiet["dev_tools_hot_reload"] is False
    assert quiet["dev_tools_ui"] is False, "the menu is a separate wish"


@pytest.mark.gui
def test_the_debug_menu_is_still_reachable_when_it_is_asked_for() -> None:
    """A callback that misbehaves is exactly when the menu earns its place."""
    from unittest.mock import patch

    from si_toolkit.gui import launch

    with patch("si_toolkit.gui.app.build_app") as build, patch("webbrowser.open"):
        launch.main(["--no-browser", "--devtools"])

    asked = build.return_value.run.call_args.kwargs
    assert asked["debug"] is True
    assert asked["dev_tools_ui"] is True


@pytest.mark.gui
def test_a_plain_run_reloads_nothing_and_shows_nothing() -> None:
    """The way the tool is actually used: no reloader, no menu."""
    from unittest.mock import patch

    from si_toolkit.gui import launch

    with patch("si_toolkit.gui.app.build_app") as build, patch("webbrowser.open"):
        launch.main(["--no-browser"])

    plain = build.return_value.run.call_args.kwargs
    assert plain["debug"] is False
    assert plain["dev_tools_ui"] is False
    assert plain["dev_tools_hot_reload"] is False


def many_port_network(n_ports: int) -> NetworkFile:
    """Build a small sweep with many ports, for the offer-cap tests."""
    import skrf

    hz = np.arange(1, 21, dtype=np.float64) * 100e6
    s = np.zeros((hz.size, n_ports, n_ports), dtype=np.complex128)
    for k in range(n_ports):
        s[:, k, k] = 0.1
    for k in range(n_ports - 1):
        s[:, k, k + 1] = s[:, k + 1, k] = 0.8
    raw = skrf.Network(frequency=skrf.Frequency.from_f(hz, unit="Hz"), s=s, z0=50)
    return NetworkFile(raw, Path(f"probe{n_ports}.s{n_ports}p"), label=f"probe{n_ports}")


def test_a_small_network_offers_its_whole_matrix() -> None:
    """Below the cap nothing changes: a 4-port offers all 32 parameters."""
    network = many_port_network(4)

    specs = state.available_parameters(network)

    assert not state.parameters_capped(network)
    assert len(specs) == 4 + 12 + 16


def test_a_forty_port_is_offered_a_cut_not_three_thousand_checkboxes() -> None:
    """The page question: what happens on a 40-port file.

    The loader reads it and the report already cuts to the paths driven from
    port 1; without the same cut here the page would render 3200 checkboxes,
    each a live callback input. The offer is now every reflection, the
    port-1-driven transmissions and the first pair's mixed-mode parameters.
    """
    network = many_port_network(40)

    specs = state.available_parameters(network)

    assert state.parameters_capped(network)
    assert len(specs) == 40 + 39 + 4
    labels = [spec.label for spec in specs]
    assert "S21" in labels and "S11" in labels and "Sdd11" in labels
    assert "S23" not in labels, "paths not driven from port 1 are cut"
    assert "Sdd22" not in labels, "pairs beyond the first are cut"


def test_the_cap_threshold_matches_the_report_s() -> None:
    """One threshold, one story.

    The page and the summary must agree about what "too many to list" means.
    """
    from si_toolkit.report.summary import _MAX_PORTS_TO_SUMMARIZE

    assert state.MAX_PORTS_TO_OFFER == _MAX_PORTS_TO_SUMMARIZE


def test_every_capped_offer_still_computes() -> None:
    """Each offered parameter must actually work, cap or no cap."""
    network = many_port_network(12)

    for spec in state.available_parameters(network):
        traces = state.build_traces(network, [spec])
        assert traces[0].values.shape[0] == 20


@pytest.mark.gui
def test_no_two_callbacks_claim_the_same_output() -> None:
    """Dash refuses the whole page over this, and only when it is checked.

    ``allow_duplicate`` derives its hash from a callback's *inputs*, so two
    callbacks that write the same property and are woken by the same control
    collide even though both are marked. The front end then reports
    "Duplicate callback outputs" and renders nothing at all.

    This went unnoticed because the validation runs in debug mode, and every
    test here started the server without it: the app was dead in the browser
    while the suite was green. Reading the callback map directly is cheaper
    than a browser and catches it before anyone opens the page.
    """
    import os
    from collections import Counter

    from si_toolkit.gui.app import build_app

    before = os.environ.get("SI_TOOLKIT_HOME")
    os.environ["SI_TOOLKIT_HOME"] = str(Path(__file__).resolve().parent / "_scratch_home")
    try:
        app = build_app()
    finally:
        if before is None:
            os.environ.pop("SI_TOOLKIT_HOME", None)
        else:
            os.environ["SI_TOOLKIT_HOME"] = before

    # The hashed form, which is what Dash itself compares: an
    # allow_duplicate output carries a digest of its callback's inputs, so
    # two legitimate duplicates differ here and two colliding ones do not.
    # app.callback_map is the wrong source - it drops the digest, and every
    # legitimate duplicate would read as a clash.
    claimed: Counter[str] = Counter()
    for entry in app._callback_list:
        for spec in str(entry["output"]).strip(".").split("..."):
            if spec:
                claimed[spec] += 1

    clashes = {spec: count for spec, count in claimed.items() if count > 1}

    assert not clashes, f"two callbacks write the same property: {clashes}"


@pytest.mark.gui
def test_every_button_on_the_page_is_wired_to_something() -> None:
    """A button with no callback behind it is furniture, and looks like a tool.

    The Clear-cache button shipped like that: it rendered, it had a label,
    it took the click and did nothing at all. Nothing caught it because
    nothing was looking - so this looks, at every button that lives in the
    permanent layout, for its id among the inputs Dash will actually fire
    on.
    """
    import os

    from si_toolkit.gui.app import build_app, layout

    before = os.environ.get("SI_TOOLKIT_HOME")
    os.environ["SI_TOOLKIT_HOME"] = str(Path(__file__).resolve().parent / "_scratch_home")
    try:
        app = build_app()
    finally:
        if before is None:
            os.environ.pop("SI_TOOLKIT_HOME", None)
        else:
            os.environ["SI_TOOLKIT_HOME"] = before

    listened: set[str] = set()
    for entry in app._callback_list:
        for spec in entry.get("inputs", []):
            found = spec.get("id")
            if isinstance(found, str):
                listened.add(found)

    def buttons(node: object) -> list[str]:
        """Return the id of every Button reachable from this node."""
        found = []
        marker = getattr(node, "id", None)
        if type(node).__name__ == "Button" and isinstance(marker, str):
            found.append(marker)
        children = getattr(node, "children", None)
        for child in children if isinstance(children, list) else [children]:
            if child is not None and not isinstance(child, str):
                found.extend(buttons(child))
        return found

    dead = sorted(set(buttons(layout())) - listened)

    assert not dead, f"buttons nothing listens to: {dead}"
