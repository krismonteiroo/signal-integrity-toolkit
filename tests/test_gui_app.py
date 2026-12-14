"""Tests that drive the real Streamlit page, headless.

``AppTest`` runs the app in-process, sets widget values and exposes what was
rendered. No browser, no screenshots, no pixel comparison. What this catches
that ``test_gui_state`` cannot is wiring: a control that exists but feeds
nothing, a tab that raises once a four-port is selected, a refusal that the
page swallows instead of showing.

These are marked ``gui`` so the suite can be run without the optional extra
installed, which is how CI proves the library and command line do not depend
on Streamlit.
"""

from __future__ import annotations

import functools

import pytest

pytest.importorskip("streamlit", reason="needs the optional [gui] extra")

from streamlit.testing.v1 import AppTest

from si_toolkit.gui.launch import app_path

pytestmark = pytest.mark.gui

IDEAL = "line_ideal_10mm.s2p"
LOSSY = "line_lossy_10mm.s2p"
MISMATCHED = "line_mismatched_50mm.s2p"
COUPLED = "coupled_pair_30mm.s4p"
STUB = "resonator_stub_10ghz.s2p"


@functools.cache
def _shared(names: tuple[str, ...]) -> AppTest:
    """Return a cached app for read-only assertions.

    Building one costs a few seconds, and most tests only read what was
    rendered. Any test that calls set_value().run() must use with_files()
    instead, because that mutates the instance in place.
    """
    return with_files(*names)


def shared(*names: str) -> AppTest:
    """Return a cached, already-rendered app with the named datasets loaded."""
    return _shared(tuple(names))


def start() -> AppTest:
    """Return the app, run once, with nothing loaded."""
    return AppTest.from_file(str(app_path()), default_timeout=90).run()


def with_files(*names: str) -> AppTest:
    """Return the app with the named example datasets selected."""
    app = start()
    picker = app.sidebar.multiselect[0]
    for name in names:
        picker = picker.select(name)
    return picker.run()


def text_of(app: AppTest) -> str:
    """Return everything the page rendered as text, for coarse assertions."""
    parts = [element.value for element in app.markdown]
    parts += [element.value for element in app.caption]
    parts += [element.value for element in app.info]
    parts += [element.value for element in app.warning]
    parts += [element.value for element in app.error]
    parts += [element.value for element in app.subheader]
    return "\n".join(str(part) for part in parts)


# ------------------------------------------------------------ empty state


def test_the_app_starts_with_nothing_loaded() -> None:
    app = start()

    assert not app.exception
    assert app.title[0].value == "Signal Integrity Toolkit"
    assert "upload a Touchstone file" in text_of(app)


def test_the_empty_state_already_states_the_conventions() -> None:
    """A user should not have to load a file to learn which way loss is signed."""
    assert "positive" in text_of(start())


def test_the_example_datasets_are_offered() -> None:
    options = start().sidebar.multiselect[0].options

    assert IDEAL in options
    assert COUPLED in options
    assert len(options) == 6


def test_no_tabs_appear_until_a_file_is_loaded() -> None:
    assert len(start().tabs) == 0


# -------------------------------------------------------------- loading


def test_selecting_a_dataset_opens_the_tabs() -> None:
    app = shared(IDEAL)

    assert not app.exception
    assert len(app.tabs) == 3


def test_the_sidebar_describes_what_was_loaded() -> None:
    app = shared(COUPLED)
    described = app.sidebar.dataframe[0].value

    assert not app.exception
    assert described["Ports"].tolist() == ["4"]
    assert described["Points"].tolist() == ["200"]


def test_several_files_load_together() -> None:
    app = shared(IDEAL, LOSSY)

    assert not app.exception
    assert len(app.sidebar.dataframe[0].value) == 2


# -------------------------------------------------------------- analyze


def test_the_analyze_tab_shows_the_worst_case_table() -> None:
    app = shared(MISMATCHED)
    table = app.dataframe[0].value

    assert not app.exception
    assert "Quantity" in table.columns
    quantities = table["Quantity"].tolist()
    assert any("Worst return loss" in name for name in quantities)
    assert any("Insertion loss" in name for name in quantities)


def test_the_analyze_table_matches_the_command_line_numbers() -> None:
    """The page must not quietly compute its own version of a published number."""
    app = shared(MISMATCHED)
    table = app.dataframe[0].value
    row = table[table["Quantity"].str.contains("Worst return loss, port 1")]

    assert "8.30 dB" in row["Value"].to_numpy()[0]


def test_the_conventions_are_shown_beside_the_numbers() -> None:
    assert "mismatch loss" in text_of(shared(LOSSY))


def test_a_chart_is_rendered() -> None:
    app = shared(LOSSY)

    assert not app.exception
    assert len(app.get("image")) >= 1


@pytest.mark.parametrize("chart", ["Magnitude", "Phase", "Group delay"])
def test_every_chart_kind_renders(chart: str) -> None:
    app = with_files(LOSSY)

    result = app.radio[0].set_value(chart).run()

    assert not result.exception
    assert len(result.get("image")) >= 1


def test_a_four_port_offers_its_mixed_mode_parameters() -> None:
    app = shared(COUPLED)
    options = [widget.options for widget in app.multiselect if widget.label == "Parameters"]

    assert options
    assert "Sdd21" in options[0]
    assert "Scd21" in options[0]


def test_selecting_a_mixed_mode_parameter_plots_it() -> None:
    app = with_files(COUPLED)
    picker = next(widget for widget in app.multiselect if widget.label == "Parameters")

    result = picker.set_value(["Sdd21"]).run()

    assert not result.exception
    assert len(result.get("image")) >= 1


def test_the_pairing_control_appears_only_for_even_port_counts() -> None:
    four_port = shared(COUPLED)
    one_port = shared("termination_60ohm.s1p")

    assert any(widget.label == "Differential pairs" for widget in four_port.text_input)
    assert not any(widget.label == "Differential pairs" for widget in one_port.text_input)


def test_a_malformed_pairing_warns_and_falls_back() -> None:
    """A typo in the pairing must not blank the page."""
    app = with_files(COUPLED)
    pairing = next(widget for widget in app.text_input if widget.label == "Differential pairs")

    result = pairing.set_value("1-2 3-4").run()

    assert not result.exception
    assert any("port pair" in str(item.value) for item in result.warning)


# ------------------------------------------------------- the band control


def test_the_band_control_spans_the_sweep() -> None:
    app = shared(LOSSY)
    band = next(widget for widget in app.slider if "Frequency band" in widget.label)

    assert band.value == (pytest.approx(0.05), pytest.approx(20.0))


def test_narrowing_the_band_changes_the_reported_numbers() -> None:
    """The band limits the analysis, so the headline figures must follow it."""
    app = with_files(MISMATCHED)
    before = app.subheader[0].value

    band = next(widget for widget in app.slider if "Frequency band" in widget.label)
    result = band.set_value((0.05, 5.0)).run()

    assert not result.exception
    assert result.subheader[0].value != before
    assert "400 points" not in result.subheader[0].value


# -------------------------------------------------------------- compare


def test_compare_asks_for_a_second_file() -> None:
    app = shared(IDEAL)

    assert "at least two files" in text_of(app)


def test_two_files_on_one_axis_compare_straight_away() -> None:
    app = shared(IDEAL, LOSSY)
    values = [frame.value for frame in app.dataframe]

    assert not app.exception
    assert any("Worst deviation (dB)" in frame.columns for frame in values)


def test_mismatched_axes_are_refused_with_an_opt_in_offered() -> None:
    """The refusal and the way past it must both be visible."""
    app = shared(IDEAL, COUPLED)

    assert not app.exception
    assert any("different frequency axes" in str(item.value) for item in app.warning)
    assert any("coarsest shared axis" in widget.label for widget in app.checkbox)


def test_nothing_is_resampled_until_the_box_is_ticked() -> None:
    app = shared(IDEAL, COUPLED)

    assert not any("Resampled" in str(item.value) for item in app.info)


def test_ticking_the_box_performs_the_comparison_and_says_so() -> None:
    app = with_files(IDEAL, COUPLED)
    gate = next(widget for widget in app.checkbox if "coarsest shared axis" in widget.label)

    result = gate.set_value(True).run()

    assert not result.exception
    assert any("Resampled" in str(item.value) for item in result.info)


# --------------------------------------------------------------- export


def test_the_export_tab_offers_every_format() -> None:
    app = shared(LOSSY)
    # get() returns a union of Element and Block, so read the label defensively.
    labels = [str(getattr(button, "label", "")) for button in app.get("download_button")]

    assert not app.exception
    assert any("CSV" in label for label in labels)
    assert any("JSON" in label for label in labels)
    assert any("ZIP" in label for label in labels)


def test_the_export_tab_previews_the_data() -> None:
    app = shared(LOSSY)
    previews = [frame.value for frame in app.dataframe]

    assert any("frequency_hz" in frame.columns for frame in previews)


# --------------------------------------------------- awkward inputs


def test_a_file_whose_delay_is_dominated_by_a_null_still_renders() -> None:
    """The qualified ripple must reach the page, not just the terminal."""
    app = shared(STUB)
    table = app.dataframe[0].value
    delay_rows = table[table["Quantity"].str.contains("Group delay")]

    assert not app.exception
    assert "where |S21| > -20 dB" in delay_rows["Value"].to_numpy()[0]


def test_a_one_port_does_not_break_any_tab() -> None:
    """A one-port has no transmission, no delay and nothing to compare."""
    app = shared("termination_60ohm.s1p")

    assert not app.exception
    assert len(app.tabs) == 3


def test_deselecting_every_parameter_asks_rather_than_erroring() -> None:
    app = with_files(LOSSY)
    picker = next(widget for widget in app.multiselect if widget.label == "Parameters")

    result = picker.set_value([]).run()

    assert not result.exception
    assert "at least one parameter" in text_of(result)
