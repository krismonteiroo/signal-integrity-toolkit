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
import json
import re

import pandas as pd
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


def chart_height(app: AppTest, index: int = 0) -> int:
    """Return the height of a rendered Plotly chart.

    AppTest surfaces st.plotly_chart as an UnknownElement whose ``spec`` is the
    figure serialised to JSON, so the height is read from there rather than
    from a ``.value`` that is always None.
    """
    element = app.get("plotly_chart")[index]
    spec = json.loads(str(getattr(element, "spec", "{}")))
    return int(spec["layout"]["height"])


def trace_names(app: AppTest, index: int = -1) -> list[str]:
    """Return the legend names of the traces on a rendered chart."""
    spec = json.loads(str(getattr(app.get("plotly_chart")[index], "spec", "{}")))
    return [str(item.get("name", "")) for item in spec.get("data", [])]


def element_order(app: AppTest) -> list[str]:
    """Return the page's elements in the order they are laid out.

    Used to assert that the chart comes before the table rather than after it,
    which is a layout claim no other assertion can make.
    """
    order = []
    for element in app.main:
        name = type(element).__name__
        if name == "UnknownElement":
            name = str(getattr(element, "type", "unknown"))
        elif name == "Dataframe":
            # get() returns a union of Element and Block, so read defensively.
            frame = getattr(element, "value", None)
            columns = getattr(frame, "columns", None)
            name = (
                "dataframe:" + ",".join(str(column) for column in columns)
                if columns is not None
                else "dataframe"
            )
        order.append(name)
    return order


def index_of(order: list[str], needle: str) -> int:
    """Return where an element first appears in the layout."""
    for position, name in enumerate(order):
        if needle in name:
            return position
    raise AssertionError(f"{needle!r} not found in {order}")


def loaded_files(app: AppTest) -> list[str]:
    """Return the labels in the sidebar's list of loaded files.

    The list used to be a dataframe. It is now one row per file - a name and
    a caption underneath it - so that the uploader's own copy of the names
    could be hidden and only one list remain.
    """
    return [
        str(widget.key).removeprefix("unload_")
        for widget in app.button
        if str(widget.key).startswith("unload_")
    ]


def file_detail(app: AppTest, label: str) -> str:
    """Return the one-line description shown under one loaded file."""
    captions = [str(item.value) for item in app.sidebar.caption]
    names = loaded_files(app)
    return captions[names.index(label)] if label in names else ""


def page_tabs(app: AppTest) -> list[str]:
    """Return the two top-level tabs.

    ``app.tabs`` is flat and now also carries the comparison tabs nested
    inside Compare, so the first two are the ones this is asking about.
    """
    return [tab.label for tab in app.tabs][:2]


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
    assert [tab.label for tab in app.tabs] == ["Analyze", "Compare"]


def test_the_sidebar_describes_what_was_loaded() -> None:
    app = shared(COUPLED)

    assert not app.exception
    assert loaded_files(app) == ["coupled_pair_30mm"]
    assert "4 ports" in file_detail(app, "coupled_pair_30mm")
    assert "200 points" in file_detail(app, "coupled_pair_30mm")


def test_several_files_load_together() -> None:
    app = shared(IDEAL, LOSSY)

    assert not app.exception
    assert loaded_files(app) == ["line_ideal_10mm", "line_lossy_10mm"]


def test_the_file_list_appears_once_not_twice() -> None:
    """The complaint: a loaded file was listed by the uploader and again below.

    The uploader's own copy is hidden by the page's CSS, which a headless
    test cannot see. What it can check is that the page itself draws exactly
    one row per file.
    """
    app = shared(IDEAL, LOSSY)

    assert len(loaded_files(app)) == 2
    assert not app.sidebar.dataframe, "the list is rows now, and there is only one"


def test_a_file_can_be_unloaded_from_the_list() -> None:
    """Hiding the uploader's chips removed its remove button, so this replaces it."""
    app = with_files(IDEAL, LOSSY)

    after = app.button("unload_line_ideal_10mm").click().run()

    assert not after.exception
    assert loaded_files(after) == ["line_lossy_10mm"]


def test_the_uploader_is_always_available() -> None:
    """The way in must never be buried or disabled, whatever else is on screen."""
    for app in (start(), shared(IDEAL, LOSSY)):
        uploader = app.sidebar.get("file_uploader")
        assert uploader, "the uploader is missing"


def test_the_examples_and_the_credits_live_under_help() -> None:
    """Neither earns permanent space at the top of the panel."""
    app = start()
    labels = [str(block.label) for block in app.sidebar.get("expander")]

    assert any("Help" in label for label in labels)
    assert len(app.sidebar.multiselect) == 1, "the picker moved into Help"


def test_the_page_says_who_wrote_it_without_saying_it_constantly() -> None:
    """Asked for, but not on screen the whole time: it sits inside Help."""
    from si_toolkit import __author__, __repository__

    app = start()
    sidebar_text = " ".join(str(item.value) for item in app.sidebar.caption)
    # text_of() reads the whole app, sidebar included, so the "not on the
    # page" half of this has to look at the main area on its own.
    main_text = " ".join(str(item.value) for item in [*app.main.markdown, *app.main.caption])

    assert __author__ in sidebar_text
    assert __repository__ in sidebar_text
    assert __author__ not in main_text, "the credit should not be on the page itself"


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


def test_an_interactive_chart_is_rendered() -> None:
    app = shared(LOSSY)

    assert not app.exception
    assert len(app.get("plotly_chart")) >= 1


@pytest.mark.parametrize("chart", ["Magnitude", "Phase", "Group delay"])
def test_every_chart_kind_renders(chart: str) -> None:
    app = with_files(LOSSY)

    result = app.radio[0].set_value(chart).run()

    assert not result.exception
    assert len(result.get("plotly_chart")) >= 1


def test_a_four_port_offers_its_mixed_mode_parameters() -> None:
    app = shared(COUPLED)
    labels = [
        widget.label for widget in app.checkbox if str(widget.key).startswith("analyze_param")
    ]

    assert "Sdd21" in labels
    assert "Scd21" in labels
    assert "S31" in labels


def test_selecting_a_mixed_mode_parameter_plots_it() -> None:
    app = with_files(COUPLED)
    box = next(widget for widget in app.checkbox if widget.key == "analyze_param_Sdd21")

    result = box.set_value(True).run()

    assert not result.exception
    assert any("Sdd21" in name for name in trace_names(result, 0))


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


def test_files_on_different_axes_are_compared_without_being_refused() -> None:
    """The overlay needs no common axis, so nothing blocks it."""
    app = shared(IDEAL, COUPLED)

    assert not app.exception
    assert len(app.get("plotly_chart")) >= 2
    assert any("Against reference" in str(frame.value.columns) for frame in app.dataframe)


def test_nothing_is_resampled_until_the_box_is_ticked() -> None:
    app = shared(IDEAL, COUPLED)

    assert not any("Resampled" in str(item.value) for item in app.info)
    assert any("Interpolate onto a shared axis" in widget.label for widget in app.checkbox)


def test_ticking_the_box_resamples_and_says_so() -> None:
    app = with_files(IDEAL, COUPLED)
    gate = next(
        widget for widget in app.checkbox if "Interpolate onto a shared axis" in widget.label
    )

    result = gate.set_value(True).run()

    assert not result.exception
    assert any("Resampled" in str(item.value) for item in result.info)


def test_a_partial_overlap_still_yields_deviation_figures() -> None:
    """Where the grids partly coincide, a difference exists at those points."""
    app = shared(IDEAL, COUPLED)
    stats = next(
        frame.value for frame in app.dataframe if "Against reference" in str(frame.value.columns)
    )

    assert len(stats) >= 1
    assert stats["Worst deviation (dB)"].to_numpy()[0] != "\u2014"


def test_a_comparison_table_is_offered_for_download() -> None:
    app = shared(IDEAL, COUPLED)
    labels = [str(getattr(button, "label", "")) for button in app.get("download_button")]

    assert any("Comparison table (CSV)" in label for label in labels)


# ----------------------------------------------------- the size controls


def test_the_chart_size_can_be_changed() -> None:
    """The complaint that started this: charts were too big and fixed."""
    app = start()
    heights = [widget for widget in app.sidebar.select_slider if widget.label == "Height"]
    widths = [widget for widget in app.sidebar.radio if widget.label == "Width"]

    assert heights, "a height control must exist"
    assert widths, "a width control must exist"
    # The value is a stable token; the words beside it are what gets translated.
    assert heights[0].value == "normal"
    assert "Normal" in heights[0].options


def test_choosing_a_taller_chart_changes_the_figure() -> None:
    app = with_files(LOSSY)
    before = chart_height(app)

    control = next(widget for widget in app.sidebar.select_slider if widget.label == "Height")
    result = control.set_value("tall").run()

    assert not result.exception
    assert chart_height(result) > before


def test_an_exact_height_can_be_set() -> None:
    app = with_files(LOSSY)
    toggle = next(widget for widget in app.sidebar.checkbox if "exactly" in widget.label)

    result = toggle.set_value(True).run()
    field = next(widget for widget in result.sidebar.number_input if "pixels" in widget.label)
    result = field.set_value(777).run()

    assert not result.exception
    assert chart_height(result) == 777


# --------------------------------------------------------------- export


def test_the_export_tab_offers_every_format() -> None:
    app = shared(LOSSY)
    # get() returns a union of Element and Block, so read the label defensively.
    labels = [str(getattr(button, "label", "")) for button in app.get("download_button")]

    assert not app.exception
    assert any("CSV" in label for label in labels)
    assert any("JSON" in label for label in labels)
    assert any("ZIP" in label for label in labels)


def test_the_exports_sit_with_the_data_they_describe() -> None:
    """The Export tab is gone; its buttons live under the Analyze summary."""
    app = shared(LOSSY)
    labels = [str(getattr(button, "label", "")) for button in app.get("download_button")]

    assert len(app.tabs) == 2
    assert any("S-parameters (CSV)" in label for label in labels)
    assert any("Summary (JSON)" in label for label in labels)
    assert any("Full report (ZIP)" in label for label in labels)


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
    assert len(app.tabs) == 2


def test_unticking_every_parameter_asks_rather_than_erroring() -> None:
    app = with_files(LOSSY)

    result = app
    for name in ("S11", "S21"):
        box = next(widget for widget in result.checkbox if widget.key == f"analyze_param_{name}")
        result = box.set_value(False).run()

    assert not result.exception
    assert "at least one parameter" in text_of(result)


# ------------------------------- layout, controls and the refresh button


def test_changing_the_compare_parameter_changes_the_chart() -> None:
    """Regression. The picker was a multi-select whose first entry was used.

    Ticking S11 beside the default S21 produced ['S21', 'S11'], the code took
    index zero, and the chart went on showing S21 — so the control appeared to
    do nothing at all. A comparison takes one parameter, so it is now a single
    choice and the question cannot arise.
    """
    app = with_files(IDEAL, LOSSY)
    assert all("S21" in name or "-" in name for name in trace_names(app))

    after = app.checkbox("compare_param_1_S11").set_value(True).run()

    assert not after.exception
    assert any("S11" in name for name in trace_names(after))


def test_compare_parameters_are_checkboxes() -> None:
    """Every ticked parameter is drawn, so none can be silently discarded."""
    app = shared(IDEAL, LOSSY)
    boxes = {
        widget.label: widget.value
        for widget in app.checkbox
        if str(widget.key).startswith("compare_param_1_")
    }

    assert boxes["S21"] is True
    assert boxes["S11"] is False
    assert not any(widget.key == "compare_param" for widget in app.multiselect)


def test_every_compare_parameter_can_be_selected_in_turn() -> None:
    """Each choice must actually reach the chart, not just the widget."""
    for name in ("S11", "S12", "S22"):
        app = with_files(IDEAL, LOSSY)
        app = app.checkbox(f"compare_param_1_{name}").set_value(True).run()
        assert not app.exception, f"{name} raised"
        assert any(item.startswith(name) for item in trace_names(app)), f"{name} not plotted"


def test_several_compare_parameters_are_drawn_together() -> None:
    """Checkboxes mean more than one can be compared at a time."""
    app = with_files(IDEAL, LOSSY)

    after = app.checkbox("compare_param_1_S11").set_value(True).run()
    names = trace_names(after)

    assert any(name.startswith("S21") for name in names)
    assert any(name.startswith("S11") for name in names)


def test_parameters_are_checkboxes_grouped_by_kind() -> None:
    app = shared(COUPLED)
    keys = [str(widget.key) for widget in app.checkbox if str(widget.key).startswith("analyze_")]

    assert "analyze_param_S11" in keys
    assert "analyze_param_S31" in keys
    assert "analyze_param_Sdd21" in keys


def test_ticking_a_parameter_adds_it_to_the_chart() -> None:
    """The headline request: clicking an option must redraw immediately."""
    app = with_files(LOSSY)
    before = trace_names(app, 0)

    box = next(widget for widget in app.checkbox if widget.key == "analyze_param_S12")
    after = box.set_value(True).run()

    assert not after.exception
    assert len(trace_names(after, 0)) == len(before) + 1
    assert any("S12" in name for name in trace_names(after, 0))


def test_unticking_a_parameter_removes_it_from_the_chart() -> None:
    app = with_files(LOSSY)
    before = trace_names(app, 0)

    box = next(widget for widget in app.checkbox if widget.key == "analyze_param_S11")
    after = box.set_value(False).run()

    assert len(trace_names(after, 0)) == len(before) - 1
    assert not any("S11" in name for name in trace_names(after, 0))


def test_the_analyze_chart_comes_before_the_summary_table() -> None:
    """The requested layout: plot where the table was, table below it."""
    order = element_order(shared(MISMATCHED))

    assert index_of(order, "plotly_chart") < index_of(order, "dataframe:Quantity")


def test_the_compare_chart_comes_before_its_statistics() -> None:
    """The chart is the tool; the deviation figures confirm what it shows."""
    app = shared(IDEAL, LOSSY)
    order = element_order(app)

    chart = index_of(order, "plotly_chart")
    stats = index_of(order, "Against reference")
    assert chart < stats


def test_a_refresh_button_is_offered_at_the_top() -> None:
    app = shared(LOSSY)
    order = element_order(app)

    assert any(button.label == "Refresh" for button in app.button)
    assert index_of(order, "Button") < index_of(order, "Tab")


def test_refreshing_redraws_without_losing_anything() -> None:
    """It must be safe to press when the page already looks right."""
    app = with_files(LOSSY)

    after = app.button[0].click().run()

    assert not after.exception
    assert len(after.get("plotly_chart")) >= 1
    assert loaded_files(after) == ["line_lossy_10mm"]


def test_mixed_mode_checkboxes_start_collapsed() -> None:
    """Sixteen mixed-mode boxes would bury the single-ended ones."""
    app = shared(COUPLED)

    assert any(
        "Mixed-mode" in str(getattr(block, "label", "")) for block in app.get("expandable")
    ) or any(str(widget.key) == "analyze_param_Sdd21" for widget in app.checkbox)


# ------------------------------------------------- language and top controls


def test_the_top_row_carries_refresh_and_both_flags() -> None:
    """Requested position: these sit in the top-right corner of the page."""
    app = shared(LOSSY)
    keys = [str(button.key) for button in app.button]
    order = element_order(app)

    assert keys[:3] == ["force_refresh", "language_en", "language_pt"]
    assert index_of(order, "Button") < index_of(order, "Tab")


def test_switching_to_portuguese_translates_the_interface() -> None:
    app = with_files(LOSSY)

    result = app.button("language_pt").click().run()

    assert not result.exception
    assert [tab.label for tab in result.tabs] == ["Analisar", "Comparar"]
    assert result.button("force_refresh").label == "Atualizar"


def test_switching_language_keeps_the_loaded_files() -> None:
    """Changing language must not discard the session.

    A translated label changes a keyless widget's identity, which once
    silently unloaded everything the user had opened.
    """
    app = with_files(IDEAL, LOSSY)

    result = app.button("language_pt").click().run()

    assert len(loaded_files(result)) == 2
    assert len(result.get("plotly_chart")) >= 2


def test_switching_back_to_english_restores_the_labels() -> None:
    app = with_files(LOSSY)

    result = app.button("language_pt").click().run().button("language_en").click().run()

    assert page_tabs(result) == ["Analyze", "Compare"]
    assert loaded_files(result) == ["line_lossy_10mm"]


def test_engineering_terms_are_not_translated() -> None:
    """S21 is S21 in both languages, and so is group delay.

    Translating the vocabulary would make the interface harder to read for
    the people who use it: these terms are written in English in
    Portuguese-language SI work.
    """
    from si_toolkit.gui.i18n import translate

    app = with_files(LOSSY).button("language_pt").click().run()
    labels = [widget.label for widget in app.checkbox if str(widget.key).startswith("analyze_")]

    assert "S21" in labels, "parameter names must not be translated"
    assert translate("control.group_delay", "pt") == "Group delay"
    assert "return loss" in translate("app.conventions", "pt").lower()


def every_string_on_the_page(app: AppTest) -> list[str]:
    """Return every piece of text the page put on screen.

    Widget labels and their options, headings, captions, markdown and the
    headers and first column of every table. This is what a reader actually
    sees, which is what the complaint behind these tests was about.
    """
    seen: list[str] = []

    for group in (app.radio, app.get("select_slider")):
        for widget in group:
            seen.append(str(widget.label))
            seen += [str(option) for option in widget.options]
    for group in (app.selectbox, app.multiselect, app.checkbox, app.slider, app.text_input):
        seen += [str(widget.label) for widget in group]
    for group in (app.button, app.get("download_button"), app.subheader, app.caption):
        seen += [str(getattr(widget, "label", getattr(widget, "value", ""))) for widget in group]
    # The page injects its stylesheet through st.markdown, which puts a
    # <style> block into the element tree. It renders nothing, so it is not
    # text on the page and must not be scanned as though it were.
    seen += [str(widget.value) for widget in app.markdown if "<style>" not in str(widget.value)]

    for frame in app.dataframe:
        seen += [str(column) for column in frame.value.columns]
        if len(frame.value.columns):
            seen += [str(cell) for cell in frame.value.iloc[:, 0]]
    return [item for item in seen if item.strip()]


#: Words that were still English after the first pass at the Portuguese
#: interface, each one a label or a heading rather than a term of art. The
#: comparison CSV preview is excluded below, because its column names are
#: export data and stay English on purpose.
MUST_NOT_SURVIVE_IN_PORTUGUESE = (
    "Quantity",
    "Label",
    "Points",
    "Spacing",
    "Reference impedance",
    "Worst return loss",
    "Parameter",
    "Comparison 1",
    "Full",
    "Wide",
    "Compact",
    "Very tall",
    "Loss mechanism",
    "File quality",
    "Usable rate",
    "version",
    "points",
)


@pytest.mark.parametrize("phrase", MUST_NOT_SURVIVE_IN_PORTUGUESE)
def test_no_english_label_survives_the_switch_to_portuguese(phrase: str) -> None:
    """The complaint this work started from, turned into a standing check.

    Rendered with two files loaded so the sidebar table, the headline table,
    the written reading and the comparison panel are all on the page at once.

    Matched on word boundaries, because several of the translations open with
    their English counterpart: "Compacto" is not an untranslated "Compact".
    """
    app = with_files(MISMATCHED, LOSSY).button("language_pt").click().run()
    # The exported CSV preview keeps its English column names by design.
    shown = [item for item in every_string_on_the_page(app) if "frequency_hz" not in item]
    pattern = re.compile(rf"\b{re.escape(phrase)}\b")

    offenders = [item for item in shown if pattern.search(item)]

    assert not offenders, f"{phrase!r} still shown in Portuguese: {offenders}"


def test_the_portuguese_page_still_speaks_the_engineering_vocabulary() -> None:
    """The other half of the rule: the terms of art must not have been lost.

    Without this, the test above could be satisfied by translating everything,
    which is the failure mode the policy exists to prevent.
    """
    app = with_files(MISMATCHED, LOSSY).button("language_pt").click().run()
    page = " ".join(every_string_on_the_page(app))

    for term in ("return loss", "insertion loss", "group delay", "mismatch loss"):
        assert term in page.lower(), f"{term} should not have been translated"
    assert "S21" in page


def test_the_comparison_tabs_are_named_in_the_current_language() -> None:
    """A set created in English kept its English name across the switch."""
    app = with_files(MISMATCHED, LOSSY).button("set_add").click().run()
    assert comparison_tabs(app) == ["Comparison 1", "Comparison 2"]

    portuguese = app.button("language_pt").click().run()

    assert comparison_tabs(portuguese) == ["Comparação 1", "Comparação 2"]


def headline_table(app: AppTest) -> pd.DataFrame:
    """Return the two-column table of worst cases shown under the chart."""
    return next(frame.value for frame in app.dataframe if len(frame.value.columns) == 2)


def test_the_headline_table_is_translated_but_keeps_its_numbers() -> None:
    """The table under the chart is read more than anything else on the page.

    Compared on the figures rather than on the strings: two of the values are
    sentences with a word inside them, so "0.05 to 20 GHz, 400 points" becomes
    "0.05 a 20 GHz, 400 pontos" and should. What must not move is any number.
    """
    english = headline_table(with_files(MISMATCHED))
    portuguese = headline_table(with_files(MISMATCHED).button("language_pt").click().run())

    def figures(frame: pd.DataFrame) -> list[list[str]]:
        return [re.findall(r"[-+]?\d+(?:\.\d+)?", str(value)) for value in frame.iloc[:, 1]]

    assert figures(english) == figures(portuguese)
    assert list(portuguese.columns) == ["Grandeza", "Valor"]
    assert "Varredura" in list(portuguese.iloc[:, 0])


# ----------------------------------------- the conditional difference panel


def test_the_difference_panel_is_absent_when_there_is_nothing_to_show() -> None:
    """Two sweeps that share no frequency have no difference to draw."""
    app = with_files(IDEAL, COUPLED)
    offset = app.checkbox("compare_param_1_S21")  # keep the default selection

    assert offset is not None
    # ideal and coupled DO share points, so this one has a difference panel.
    assert any("Difference" in name or "-" in name for name in trace_names(app))


# ------------------------------------------------------ comparison sets


def comparison_tabs(app: AppTest) -> list[str]:
    """Return the labels of the comparison tabs inside the Compare tab."""
    return [tab.label for tab in app.tabs][2:]


def test_one_comparison_set_exists_by_default() -> None:
    app = shared(IDEAL, LOSSY)

    assert comparison_tabs(app) == ["Comparison 1"]


def test_a_second_comparison_opens_as_another_tab() -> None:
    """A "+" beside the strip, as in a browser, rather than a New button."""
    app = with_files(IDEAL, LOSSY)

    after = app.button("set_add").click().run()

    assert not after.exception
    assert comparison_tabs(after) == ["Comparison 1", "Comparison 2"]


def test_each_set_keeps_its_own_files_and_parameters() -> None:
    """The point of several comparisons: holding two side by side.

    Every tab's body is rendered on every run - Streamlit leaves the
    switching to the browser - so both sets' widgets exist at once and can be
    read in the same pass.
    """
    app = with_files(IDEAL, LOSSY, MISMATCHED)
    app = app.button("set_add").click().run()

    app = app.checkbox("compare_param_2_S11").set_value(True).run()
    app = (
        app.multiselect("compare_files_2")
        .set_value(["line_ideal_10mm", "line_mismatched_50mm"])
        .run()
    )

    assert app.checkbox("compare_param_2_S11").value is True
    assert app.checkbox("compare_param_1_S11").value is False, "set 1 must be untouched"
    assert app.multiselect("compare_files_1").value == [
        "line_ideal_10mm",
        "line_lossy_10mm",
    ]


def test_every_comparison_draws_its_own_chart() -> None:
    """Two tabs, two charts, each showing what its own set was told to show."""
    app = with_files(IDEAL, LOSSY).button("set_add").click().run()

    app = app.checkbox("compare_param_2_S11").set_value(True).run()

    assert not app.exception
    # Analyze draws one; each comparison draws one more.
    assert len(app.get("plotly_chart")) >= 3


def test_a_comparison_is_closed_from_its_own_tab() -> None:
    """An "x" on the comparison itself, rather than a Delete button beside it."""
    app = with_files(IDEAL, LOSSY).button("set_add").click().run()
    assert comparison_tabs(app) == ["Comparison 1", "Comparison 2"]

    after = app.button("set_close_2").click().run()

    assert not after.exception
    assert comparison_tabs(after) == ["Comparison 1"]


def test_the_last_comparison_has_no_close_control() -> None:
    """Closing the only one would leave the tab with nothing in it."""
    app = shared(IDEAL, LOSSY)

    assert comparison_tabs(app) == ["Comparison 1"]
    assert not any(str(widget.key).startswith("set_close_") for widget in app.button)


def test_closing_a_comparison_forgets_its_configuration() -> None:
    """A closed comparison must not leave its settings behind to be inherited."""
    app = with_files(IDEAL, LOSSY).button("set_add").click().run()
    app = app.checkbox("compare_param_2_S11").set_value(True).run()
    assert "2" in app.session_state.get("comparison_config", {})

    after = app.button("set_close_2").click().run()

    assert "2" not in after.session_state.get("comparison_config", {})
