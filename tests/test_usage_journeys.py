"""Whole sessions, driven the way somebody actually uses the page.

The other GUI tests check one control at a time. These walk a task from
opening the page to getting an answer out of it, because the defects that
survive unit tests are the ones that only appear in sequence: a selection
that is correct until you visit another tab and come back, a language switch
that silently empties the session, a set that forgets what it was showing.

Every journey asserts on what is on the screen at each step, not only at the
end, so a failure names the step that broke rather than the last one.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("streamlit", reason="needs the optional [gui] extra")

from streamlit.testing.v1 import AppTest

from si_toolkit.gui.launch import app_path

pytestmark = pytest.mark.gui

IDEAL = "line_ideal_10mm.s2p"
LOSSY = "line_lossy_10mm.s2p"
MISMATCHED = "line_mismatched_50mm.s2p"
COUPLED = "coupled_pair_30mm.s4p"
TERMINATION = "termination_60ohm.s1p"
STUB = "resonator_stub_10ghz.s2p"


def open_app(*names: str) -> AppTest:
    """Open the page and load the named example datasets, as a user would."""
    app = AppTest.from_file(str(app_path()), default_timeout=120).run()
    picker = app.sidebar.multiselect[0]
    for name in names:
        picker = picker.select(name)
    return picker.run()


def ticked(app: AppTest, prefix: str) -> list[str]:
    """Return the parameter names ticked under one checkbox group."""
    return sorted(
        str(widget.key).removeprefix(f"{prefix}_")
        for widget in app.checkbox
        if str(widget.key).startswith(prefix) and widget.value
    )


def traces(app: AppTest, index: int = -1) -> list[str]:
    """Return the legend names on a rendered chart."""
    spec = json.loads(str(getattr(app.get("plotly_chart")[index], "spec", "{}")))
    return [str(item.get("name", "")) for item in spec.get("data", [])]


def loaded_files(app: AppTest) -> list[str]:
    """Return the labels in the sidebar's one list of loaded files."""
    return [
        str(widget.key).removeprefix("unload_")
        for widget in app.button
        if str(widget.key).startswith("unload_")
    ]


def downloads(app: AppTest) -> list[str]:
    """Return the labels of every download button on the page."""
    return [str(getattr(button, "label", "")) for button in app.get("download_button")]


# ------------------------------------------------- the reported defect


def comparison_tabs(app: AppTest) -> list[str]:
    """Return the labels of the comparison tabs inside Compare."""
    return [tab.label for tab in app.tabs][2:]


def test_two_comparisons_are_configured_independently() -> None:
    """The journey behind "it keeps refreshing the data when I switch".

    Two things were wrong. The comparisons were a strip of radio buttons, so
    changing which one was shown cost a round trip and redrew the page; and
    Streamlit collects the state of every widget it did not draw during a
    run, so the set that was not on screen lost its files, its parameters and
    its interpolation choice and came back at its defaults.

    They are tabs now - the browser does the switching, and every set's
    widgets exist on every run - and each set's configuration is kept in
    ordinary session state besides.
    """
    app = open_app(IDEAL, LOSSY, MISMATCHED)

    # The first comparison: S11 instead of S21, interpolating.
    app = app.checkbox("compare_param_1_S11").set_value(True).run()
    app = app.checkbox("compare_param_1_S21").set_value(False).run()
    app = app.checkbox("compare_interpolate_1").set_value(True).run()

    # A second one, pointed at a different pair of files.
    app = app.button("set_add").click().run()
    assert comparison_tabs(app) == ["Comparison 1", "Comparison 2"]
    app = app.multiselect("compare_files_2").unselect("line_ideal_10mm").run()
    app = app.multiselect("compare_files_2").select("line_mismatched_50mm").run()

    # Neither has disturbed the other, and both are on the page at once.
    assert ticked(app, "compare_param_1") == ["S11"]
    assert app.checkbox("compare_interpolate_1").value is True
    assert app.multiselect("compare_files_1").value == ["line_ideal_10mm", "line_lossy_10mm"]

    assert ticked(app, "compare_param_2") == ["S21"]
    assert app.checkbox("compare_interpolate_2").value is False
    assert app.multiselect("compare_files_2").value == [
        "line_lossy_10mm",
        "line_mismatched_50mm",
    ]


def test_a_set_survives_a_rerun_it_did_not_cause() -> None:
    """Any interaction anywhere reruns the whole script. Nothing may be lost."""
    app = open_app(IDEAL, LOSSY)
    app = app.button("set_add").click().run()
    app = app.checkbox("compare_param_2_S12").set_value(True).run()

    # A change in a completely unrelated part of the page.
    app = app.radio("analyze_kind").set_value("Phase").run()

    assert ticked(app, "compare_param_2") == ["S12", "S21"]
    assert app.session_state["comparison_config"]["2"]["params"] == ["S21", "S12"]


def test_closing_a_comparison_leaves_the_survivor_untouched() -> None:
    """Removing one must not disturb the configuration of another."""
    app = open_app(IDEAL, LOSSY)
    app = app.checkbox("compare_param_1_S12").set_value(True).run()
    app = app.button("set_add").click().run()

    app = app.button("set_close_2").click().run()

    assert comparison_tabs(app) == ["Comparison 1"]
    assert ticked(app, "compare_param_1") == ["S12", "S21"]
    assert "2" not in app.session_state.get("comparison_config", {})


# ------------------------------------------------- everyday analysis


def test_reading_one_file_from_opening_the_page_to_a_download() -> None:
    """The commonest session there is: open a file, read it, take it away."""
    app = open_app(MISMATCHED)

    assert not app.exception
    assert [tab.label for tab in app.tabs] == ["Analyze", "Compare"]

    table = next(frame.value for frame in app.dataframe if "Quantity" in frame.value.columns)
    worst = table[table["Quantity"].str.contains("Worst return loss, port 1")]
    assert "8.30 dB" in worst["Value"].to_numpy()[0]

    # The written reading agrees with the table rather than restating it.
    assert any("8.3 dB" in str(item.value) for item in app.markdown)

    labels = downloads(app)
    assert any("S-parameters (CSV)" in label for label in labels)
    assert any("Summary (JSON)" in label for label in labels)
    assert any("Full report (ZIP)" in label for label in labels)


def test_narrowing_the_band_narrows_the_answer_not_just_the_picture() -> None:
    """A worst case quoted under a band must be the worst case inside it."""
    app = open_app(MISMATCHED)

    def worst_return_loss(page: AppTest) -> str:
        table = next(frame.value for frame in page.dataframe if "Quantity" in frame.value.columns)
        row = table[table["Quantity"].str.contains("Worst return loss, port 1")]
        return str(row["Value"].to_numpy()[0])

    before = worst_return_loss(app)
    after = worst_return_loss(app.slider("analyze_band").set_value((10.0, 20.0)).run())

    assert before != after, "the band did not reach the numbers"


def test_walking_every_chart_kind_on_one_file() -> None:
    """Magnitude, phase and group delay in turn, as when hunting a resonance."""
    app = open_app(STUB)

    for kind in ("Magnitude", "Phase", "Group delay"):
        app = app.radio("analyze_kind").set_value(kind).run()
        assert not app.exception, f"{kind} raised"
        assert app.get("plotly_chart"), f"{kind} drew nothing"


def test_a_one_port_offers_only_what_it_has() -> None:
    """A termination has no transmission, and the page must not pretend it does."""
    app = open_app(TERMINATION)

    assert not app.exception
    assert ticked(app, "analyze_param") == ["S11"]
    assert not any(str(widget.key).endswith("S21") for widget in app.checkbox)


def test_a_four_port_reaches_its_mixed_mode_parameters() -> None:
    """The one advanced feature, driven the way it is actually used."""
    app = open_app(COUPLED)

    app = app.checkbox("analyze_param_Sdd21").set_value(True).run()

    assert not app.exception
    assert any("Sdd21" in name for name in traces(app, index=0))
    assert app.text_input("analyze_pairs").value == "1,2 3,4"


# ------------------------------------------------- across the two languages


def test_a_whole_session_survives_a_change_of_language() -> None:
    """Switching flags mid-task must not cost the user their work."""
    app = open_app(IDEAL, LOSSY)
    app = app.checkbox("compare_param_1_S11").set_value(True).run()
    before = sorted(traces(app))

    app = app.button("language_pt").click().run()

    # The comparison tabs live inside Compare, so the first two are the page's own.
    assert [tab.label for tab in app.tabs][:2] == ["Analisar", "Comparar"]
    assert len(loaded_files(app)) == 2, "files were unloaded"
    assert ticked(app, "compare_param_1") == ["S11", "S21"], "selection was lost"
    assert sorted(traces(app)) == before, "the chart changed with the language"


def test_comparing_in_portuguese_reads_in_portuguese() -> None:
    """The Compare tab's written reading follows the flag like everything else."""
    app = open_app(IDEAL, LOSSY).button("language_pt").click().run()

    text = " ".join(str(item.value) for item in app.markdown)

    assert "Diferença" in text
    assert "Difference" not in text


# ------------------------------------------- several parameters at once


def test_every_ticked_parameter_reaches_the_chart_and_the_reading() -> None:
    """Ticking two used to draw two and then describe only one of them."""
    app = open_app(IDEAL, LOSSY)
    app = app.checkbox("compare_param_1_S11").set_value(True).run()

    names = traces(app)
    assert any(name.startswith("S11") for name in names)
    assert any(name.startswith("S21") for name in names)

    topics = [str(item.value) for item in app.markdown if "Difference" in str(item.value)]
    assert any("S11" in topic for topic in topics), "S11 was compared but not described"
    assert any("S21" in topic for topic in topics), "S21 was compared but not described"


def test_the_download_names_the_parameter_it_carries() -> None:
    """One CSV holds one parameter, so which one must not be left to chance."""
    app = open_app(IDEAL, LOSSY)
    assert any("S21" in label for label in downloads(app))

    app = app.checkbox("compare_param_1_S11").set_value(True).run()
    chooser = app.selectbox("compare_download_for_1")
    # Listed in the order the checkboxes are laid out - reflections before
    # transmissions - rather than in the order they happened to be ticked.
    assert chooser.options == ["S11", "S21"]

    app = chooser.set_value("S11").run()

    assert any(label.endswith("S11") for label in downloads(app))
    assert not any(label.endswith("S21") for label in downloads(app))
