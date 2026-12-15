"""Tests for the browser interface, without a browser.

The page is Dash now, and Dash divides into parts that can each be called
directly: pure functions that turn results into components, pure functions
that decide what a click meant, and thin callbacks that connect the two. So
almost all of this runs in milliseconds against ordinary Python objects,
and only the handful of things that genuinely need a rendered page are left
to ``test_web_journeys``.

That is a real gain over what came before. Under Streamlit the only way to
ask what a control did was to re-run the whole script with ``AppTest`` and
read the element tree back.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("dash", reason="needs the optional [gui] extra")

from si_toolkit.gui import registry, state, views
from si_toolkit.gui.app import (
    CHART_KINDS,
    build_app,
    layout,
    next_comparisons,
    next_open_files,
)
from si_toolkit.gui.flags import flag_src
from si_toolkit.io.loader import load_network

pytestmark = pytest.mark.gui

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"
IDEAL = DATA_DIR / "line_ideal_10mm.s2p"
LOSSY = DATA_DIR / "line_lossy_10mm.s2p"
MISMATCHED = DATA_DIR / "line_mismatched_50mm.s2p"
COUPLED = DATA_DIR / "coupled_pair_30mm.s4p"


@pytest.fixture(autouse=True)
def _empty_registry() -> None:
    """Start every test with nothing open, since the registry is process-wide."""
    registry.clear()


def text_of(component: object) -> str:
    """Return every string anywhere inside a component tree."""
    found: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, str):
            found.append(node)
            return
        if isinstance(node, (list, tuple)):
            for item in node:
                walk(item)
            return
        children = getattr(node, "children", None)
        if children is not None:
            walk(children)
        for attribute in ("label", "title", "placeholder"):
            value = getattr(node, attribute, None)
            if isinstance(value, str):
                found.append(value)

    walk(component)
    return " ".join(found)


def ids_in(component: object) -> list[object]:
    """Return every component id in a tree, dictionary ids included."""
    found: list[object] = []

    def walk(node: object) -> None:
        if isinstance(node, (list, tuple)):
            for item in node:
                walk(item)
            return
        marker = getattr(node, "id", None)
        if marker is not None:
            found.append(marker)
        children = getattr(node, "children", None)
        if children is not None:
            walk(children)

    walk(component)
    return found


# ------------------------------------------------------------- the registry


def test_opening_the_same_sample_twice_parses_it_once() -> None:
    """Moving a slider must not re-read a file that is already open."""
    first = registry.open_sample(LOSSY)
    second = registry.open_sample(LOSSY)

    assert first == second
    assert registry.outcome(first) is registry.outcome(second)


def test_an_upload_is_keyed_by_its_contents() -> None:
    """Re-uploading a changed file of the same name must open the new one."""
    original = registry.open_upload("probe.s2p", LOSSY.read_bytes())
    edited = registry.open_upload("probe.s2p", IDEAL.read_bytes())

    assert original != edited
    assert registry.outcome(original) is not registry.outcome(edited)


def test_closing_a_file_frees_it() -> None:
    key = registry.open_sample(LOSSY)

    registry.forget(key)

    assert registry.outcome(key) is None
    assert registry.networks([key]) == []


def test_a_file_that_will_not_parse_is_remembered_as_a_failure() -> None:
    """The list has to be able to show why something did not open."""
    key = registry.open_upload("broken.s2p", b"this is not a touchstone file")
    loaded = registry.outcome(key)

    assert loaded is not None
    assert loaded.network is None
    assert loaded.error


# ------------------------------------------------- what a click actually means


def test_picking_samples_opens_them() -> None:
    keys = next_open_files(
        "samples", chosen=[str(LOSSY), str(IDEAL)], contents=None, names=None, current=[]
    )

    assert keys == ["line_lossy_10mm", "line_ideal_10mm"]


def test_deselecting_a_sample_closes_it() -> None:
    """The picker owns the samples it listed."""
    keys = next_open_files(
        "samples",
        chosen=[str(LOSSY)],
        contents=None,
        names=None,
        current=["line_lossy_10mm", "line_ideal_10mm"],
    )

    assert keys == ["line_lossy_10mm"]


def test_the_sample_picker_does_not_close_an_upload() -> None:
    """Uploads are not the picker's business, and used to be swept away."""
    uploaded = registry.open_upload("measured.s2p", LOSSY.read_bytes())

    keys = next_open_files(
        "samples", chosen=[str(IDEAL)], contents=None, names=None, current=[uploaded]
    )

    assert uploaded in keys
    assert "line_ideal_10mm" in keys


def test_closing_one_file_leaves_the_others() -> None:
    keys = next_open_files(
        {"kind": "close-file", "key": "line_ideal_10mm"},
        chosen=[str(LOSSY), str(IDEAL)],
        contents=None,
        names=None,
        current=["line_lossy_10mm", "line_ideal_10mm"],
        clicks=1,
    )

    assert keys == ["line_lossy_10mm"]


def test_refresh_closes_everything() -> None:
    registry.open_sample(LOSSY)

    keys = next_open_files("refresh", chosen=[], contents=None, names=None, current=["x"], clicks=1)

    assert keys == []
    assert registry.outcome("line_lossy_10mm") is None


def test_an_upload_is_opened_from_its_payload() -> None:
    import base64

    payload = (
        "data:application/octet-stream;base64," + base64.b64encode(LOSSY.read_bytes()).decode()
    )

    keys = next_open_files(
        "upload", chosen=[], contents=[payload], names=["measured.s2p"], current=[]
    )

    assert len(keys) == 1
    loaded = registry.outcome(keys[0])
    assert loaded is not None
    assert loaded.network is not None
    assert loaded.network.n_ports == 2


# ------------------------------------------------------ the comparison tabs


def test_a_new_comparison_is_the_one_you_land_on() -> None:
    """The limitation Dash removes.

    Streamlit reopened a rebuilt tab strip on its first tab, so adding a
    comparison took the view back to the beginning. Here the page says which
    tab is open.
    """
    after = next_comparisons("cmp-add", {"ids": ["1"], "active": "1", "config": {}}, 1)

    assert after == {"ids": ["1", "2"], "active": "2", "config": {}}


def test_closing_the_open_comparison_falls_back_to_the_first() -> None:
    after = next_comparisons(
        {"kind": "cmp-close", "id": "2"},
        {"ids": ["1", "2"], "active": "2", "config": {"2": {"params": ["S11"]}}},
        1,
    )

    assert after is not None
    assert after["ids"] == ["1"]
    assert after["active"] == "1"
    assert "2" not in after["config"], "a closed comparison must not leave its settings"


def test_closing_one_that_is_not_open_keeps_your_place() -> None:
    after = next_comparisons(
        {"kind": "cmp-close", "id": "1"}, {"ids": ["1", "2"], "active": "2", "config": {}}, 1
    )

    assert after is not None
    assert after["active"] == "2"


def test_the_last_comparison_cannot_be_closed() -> None:
    """Closing the only one would leave the tab with nothing in it."""
    held = {"ids": ["1"], "active": "1"}

    assert next_comparisons({"kind": "cmp-close", "id": "1"}, held, 1) is None


def test_clicking_a_comparison_opens_it() -> None:
    after = next_comparisons(
        {"kind": "cmp-open", "id": "1"}, {"ids": ["1", "2"], "active": "2", "config": {}}, 1
    )

    assert after is not None
    assert after["active"] == "1"


def test_an_unknown_trigger_changes_nothing() -> None:
    assert next_comparisons("something-else", {"ids": ["1"], "active": "1"}, 1) is None


# ------------------------------------------------------------ the fragments


def test_the_file_row_says_what_the_file_holds() -> None:
    key = registry.open_sample(COUPLED)
    loaded = registry.outcome(key)
    assert loaded is not None

    row = views.file_row(key, loaded, "en")
    shown = text_of(row)

    assert "coupled_pair_30mm" in shown
    assert "4 ports" in shown
    assert "200 points" in shown


def test_the_file_row_offers_a_way_to_close_it() -> None:
    """Hiding the uploader's own list removed its remove button; this is it."""
    key = registry.open_sample(LOSSY)
    loaded = registry.outcome(key)
    assert loaded is not None

    assert {"kind": "close-file", "key": key} in ids_in(views.file_row(key, loaded, "en"))


def test_a_file_that_failed_shows_why_in_its_row() -> None:
    key = registry.open_upload("broken.s2p", b"nonsense")
    loaded = registry.outcome(key)
    assert loaded is not None

    assert "broken.s2p" in text_of(views.file_row(key, loaded, "en"))


def test_every_parameter_is_offered_on_one_strip() -> None:
    """S11 S22 S21 S12 read as one group rather than as four spread cells."""
    network = load_network(LOSSY)
    specs = state.available_parameters(network)

    strip = views.parameter_toggles(network, specs, ["S21"], group="analyze")
    names = [marker["name"] for marker in ids_in(strip) if isinstance(marker, dict)]

    assert names[:4] == ["S11", "S22", "S21", "S12"]
    assert strip.className == "params"


def test_the_summary_table_shortens_the_path() -> None:
    """The source path is long, repeats for every file and is never the answer."""
    from si_toolkit.report.summary import worst_case_table

    network = load_network(MISMATCHED)
    rows = worst_case_table(state.summarize_network(network))

    table = views.summary_table(rows, "en")
    body = table.children[1]
    cells = [row.children[1] for row in body.children]
    displayed = [cell.children for cell in cells if isinstance(cell.children, str)]

    assert "line_mismatched_50mm.s2p" in displayed
    # The whole path stays reachable as the cell's tooltip - it is context,
    # not clutter - but it is not what the column is made to hold.
    assert not any("data" in str(item) and "synthetic" in str(item) for item in displayed)
    assert any(
        str(getattr(cell, "title", "")).endswith("line_mismatched_50mm.s2p") for cell in cells
    )


def test_the_reading_carries_its_evidence() -> None:
    network = load_network(MISMATCHED)
    reading = state.interpret_network(network)

    shown = text_of(views.observation_list(reading, "en"))

    assert "Match" in shown
    assert "8.3 dB" in shown
    assert "working conventions" in shown


def test_the_topbar_carries_refresh_and_both_flags() -> None:
    markers = ids_in(views.topbar("en"))

    assert "refresh" in markers
    assert "lang-en" in markers
    assert "lang-pt" in markers


def test_the_flags_are_pictures_not_characters() -> None:
    """Windows ships no flag glyphs; only an image shows a flag there."""
    for code in ("en", "pt"):
        assert flag_src(code).startswith("data:image/svg+xml,")
        assert "#" not in flag_src(code), "a raw # truncates the data URI"


# ------------------------------------------------------------ the whole page


def test_the_app_builds_with_every_callback_attached() -> None:
    app = build_app()

    assert len(app.callback_map) >= 10


def test_the_persistent_controls_exist_before_any_callback_runs() -> None:
    """A control that only appears after a callback is one others can race.

    The height slider and the sample picker were drawn by a callback, so
    every callback reading them fired first and the browser logged a
    ReferenceError for each.
    """
    markers = ids_in(layout())

    for required in ("upload", "samples", "height", "width", "file-list", "page"):
        assert required in markers, f"{required} is not in the static layout"


def test_the_chart_kinds_are_stable_tokens() -> None:
    """A change of language must not change which chart is selected."""
    assert CHART_KINDS == ("magnitude", "phase", "groupdelay")


def test_the_stylesheet_ships_with_the_package() -> None:
    """Dash serves assets/ automatically; if it is missing the page is naked."""
    from si_toolkit.gui import app as web

    stylesheet = Path(web.__file__).parent / "assets" / "style.css"

    assert stylesheet.is_file()
    assert ".topbar" in stylesheet.read_text(encoding="utf-8")


def test_the_layout_is_serialisable() -> None:
    """Dash sends the layout to the browser as JSON; anything else is a 500."""
    from dash._utils import to_json

    assert json.loads(to_json(layout()))


# ------------------------------------- a button that merely appeared is not a click


def test_a_newly_created_close_button_does_not_close_anything() -> None:
    """The bug that closed files whenever the language changed.

    Dash fires a callback when one of its inputs is newly *created* as well
    as when it changes, and a button arrives with ``n_clicks`` of 0. The file
    list re-creates its close buttons every time it is redrawn - which it is
    on every change of language - so each redraw read as somebody pressing
    every close button in the list.
    """
    keys = next_open_files(
        {"kind": "close-file", "key": "line_lossy_10mm"},
        chosen=[],
        contents=None,
        names=None,
        current=["line_lossy_10mm"],
        clicks=0,
    )

    assert keys == ["line_lossy_10mm"], "an unpressed button closed a file"


def test_a_pressed_close_button_does_close() -> None:
    """The other half: the guard must not disable the control."""
    keys = next_open_files(
        {"kind": "close-file", "key": "line_lossy_10mm"},
        chosen=[],
        contents=None,
        names=None,
        current=["line_lossy_10mm"],
        clicks=1,
    )

    assert keys == []


def test_a_newly_created_refresh_button_does_not_wipe_the_session() -> None:
    """Refresh clears the registry, so this one cost every open file."""
    registry.open_sample(LOSSY)

    keys = next_open_files(
        "refresh", chosen=[], contents=None, names=None, current=["line_lossy_10mm"], clicks=None
    )

    assert keys == ["line_lossy_10mm"]
    assert registry.outcome("line_lossy_10mm") is not None


def test_a_pressed_refresh_button_still_clears_everything() -> None:
    registry.open_sample(LOSSY)

    keys = next_open_files(
        "refresh", chosen=[], contents=None, names=None, current=["line_lossy_10mm"], clicks=1
    )

    assert keys == []
    assert registry.outcome("line_lossy_10mm") is None


def test_a_newly_created_tab_control_does_not_add_or_close_a_comparison() -> None:
    """The tab strip re-creates its + and x every time it is redrawn."""
    held = {"ids": ["1", "2"], "active": "2", "config": {}}

    assert next_comparisons("cmp-add", held, 0) is None
    assert next_comparisons({"kind": "cmp-close", "id": "2"}, held, None) is None
    assert next_comparisons({"kind": "cmp-open", "id": "1"}, held, 0) is None
