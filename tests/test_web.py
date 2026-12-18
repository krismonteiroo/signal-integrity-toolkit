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
import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("dash", reason="needs the optional [gui] extra")

from si_toolkit.gui import registry, state, views
from si_toolkit.gui.app import (
    CHART_KINDS,
    build_app,
    layout,
    matrix_selection,
    next_comparisons,
    next_open_files,
    saved_comparison,
    tdr_parameters,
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


def test_refresh_keeps_the_files_it_refreshes() -> None:
    """Reported: Refresh emptied the session.

    A button called Refresh that throws away the files being analysed does
    the opposite of what it says. It re-reads them instead.
    """
    key = registry.open_sample(LOSSY)
    before = registry.outcome(key)

    keys = next_open_files("refresh", chosen=[], contents=None, names=None, current=[key], clicks=1)

    assert keys == [key], "Refresh must not close anything"
    after = registry.outcome(key)
    assert after is not None
    assert after is not before, "and must actually re-read it"
    assert after.network is not None
    assert after.network.n_ports == 2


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


HELD = {"ids": ["1", "2"], "active": "2"}


def test_a_new_comparison_is_the_one_you_land_on() -> None:
    """The limitation Dash removes.

    Streamlit reopened a rebuilt tab strip on its first tab, so adding a
    comparison took the view back to the beginning. Here the page says which
    tab is open.
    """
    outcome = next_comparisons("cmp-add", {"ids": ["1"], "active": "1"}, {}, 1)

    assert outcome is not None, "adding a comparison changes something"
    tabs, _ = outcome
    assert tabs == {"ids": ["1", "2"], "active": "2"}


def test_a_new_comparison_does_not_inherit_the_last_one() -> None:
    """Reported: opening a tab showed a copy of the one before it."""
    outcome = next_comparisons("cmp-add", HELD, {"2": {"params": ["S11"]}}, 1)

    assert outcome is not None
    _, config = outcome
    assert "3" not in config, "the new comparison must start on the defaults"
    assert config["2"] == {"params": ["S11"]}, "and must not disturb the old one"


def test_closing_the_open_comparison_falls_back_to_the_first() -> None:
    outcome = next_comparisons(
        {"kind": "cmp-close", "id": "2"}, HELD, {"2": {"params": ["S11"]}}, 1
    )

    assert outcome is not None
    tabs, config = outcome
    assert tabs == {"ids": ["1"], "active": "1"}
    assert "2" not in config, "a closed comparison must not leave its settings"


def test_closing_one_that_is_not_open_keeps_your_place() -> None:
    outcome = next_comparisons({"kind": "cmp-close", "id": "1"}, HELD, {}, 1)

    assert outcome is not None
    tabs, _ = outcome
    assert tabs["active"] == "2"


def test_the_last_comparison_cannot_be_closed() -> None:
    """Closing the only one would leave the tab with nothing in it."""
    held = {"ids": ["1"], "active": "1"}

    assert next_comparisons({"kind": "cmp-close", "id": "1"}, held, {}, 1) is None


def test_clicking_a_comparison_opens_it() -> None:
    outcome = next_comparisons({"kind": "cmp-open", "id": "1"}, HELD, {}, 1)

    assert outcome is not None
    tabs, _ = outcome
    assert tabs["active"] == "1"


def test_an_unknown_trigger_changes_nothing() -> None:
    assert next_comparisons("something-else", HELD, {}, 1) is None


# ----------------------------------------- a comparison remembers its settings


def test_a_comparison_records_what_it_is_showing() -> None:
    """Nothing wrote this before, which is why every tab opened on defaults."""
    config = saved_comparison(
        {},
        "1",
        files=["a", "b"],
        params=[["S11"], [], ["S21"]],
        interpolate=["on"],
    )

    assert config["1"] == {
        "files": ["a", "b"],
        "params": ["S11", "S21"],
        "interpolate": True,
        "mode": "frequency",
        "tdr_window": "kaiser",
        "tdr_resample": False,
    }


def test_a_comparison_records_its_tdr_mode() -> None:
    """The view mode and its TDR settings survive a tab switch like the rest."""
    config = saved_comparison(
        {},
        "2",
        files=["a", "b"],
        params=[["S11"]],
        interpolate=[],
        mode="tdr",
        tdr_window="hamming",
        tdr_resample=["on"],
    )

    assert config["2"]["mode"] == "tdr"
    assert config["2"]["tdr_window"] == "hamming"
    assert config["2"]["tdr_resample"] is True


def test_recording_one_comparison_leaves_the_others_alone() -> None:
    """Two comparisons side by side is the whole point of having two."""
    before = {"1": {"files": ["a", "b"], "params": ["S12"], "interpolate": False}}

    after = saved_comparison(before, "2", files=["c", "d"], params=[["S21"]], interpolate=[])

    assert after["1"] == before["1"]
    assert after["2"]["files"] == ["c", "d"]


def test_an_emptied_selection_is_recorded_as_empty() -> None:
    """Clearing every box must not read as "no preference" and spring back."""
    config = saved_comparison({}, "1", files=[], params=[[], []], interpolate=[])

    assert config["1"]["params"] == []
    assert config["1"]["interpolate"] is False


def test_a_saved_comparison_survives_a_round_trip_through_the_page() -> None:
    """What the store holds has to be what the page puts back on screen."""
    from si_toolkit.gui.app import _compare_page

    registry.open_sample(IDEAL)
    registry.open_sample(LOSSY)
    registry.open_sample(MISMATCHED)
    networks = registry.networks(["line_ideal_10mm", "line_lossy_10mm", "line_mismatched_50mm"])

    config = saved_comparison(
        {},
        "1",
        files=["line_lossy_10mm", "line_mismatched_50mm"],
        params=[["S12"]],
        interpolate=["on"],
    )
    page = _compare_page(networks, "en", 430, {"ids": ["1"], "active": "1"}, config)

    rendered = {str(marker): marker for marker in ids_in(page)}
    assert "cmp-files" in rendered
    chosen = _find(page, "cmp-files")
    assert chosen.value == ["line_lossy_10mm", "line_mismatched_50mm"]
    assert _find(page, "cmp-interpolate").value == ["on"]
    ticked = [
        marker["name"]
        for marker in ids_in(page)
        if isinstance(marker, dict) and marker.get("kind") == "cmp-param"
    ]
    assert "S12" in ticked


def _find(tree: object, marker: str) -> Any:
    """Return the component in a tree carrying one id."""
    found: list[Any] = []

    def walk(node: object) -> None:
        if isinstance(node, (list, tuple)):
            for item in node:
                walk(item)
            return
        if getattr(node, "id", None) == marker:
            found.append(node)
        children = getattr(node, "children", None)
        if children is not None:
            walk(children)

    walk(tree)
    if not found:
        raise AssertionError(f"{marker} is not in the page")
    return found[0]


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

    grid = views.parameter_matrix(network, specs, ["S21"], group="analyze", capped=False)
    names = [
        marker["name"]
        for marker in ids_in(grid)
        if isinstance(marker, dict) and marker.get("kind") == "analyze-param"
    ]

    assert set(names[:4]) == {"S11", "S12", "S21", "S22"}, "the matrix, row by row"
    assert grid.className == "paramblock"  # type: ignore[attr-defined]
    strip, readback = grid.children
    assert strip.className == "params"
    # The line under the matrix is empty at build time and filled by callback,
    # so what matters here is only that the callback has somewhere to write,
    # and that Clear sits on the same line.
    assert readback.children[0].id == "analyze-selected"
    assert readback.children[1].id == "analyze-clear"


def test_the_line_under_the_matrix_names_the_selection() -> None:
    """The grid is quick to set and slow to read; the line closes that gap."""
    line = views.selected_line(["S11", "S21", "Sdd11"], "en")

    assert "S11, S21, Sdd11" in text_of(line)
    assert "3" in text_of(line), "the count says how many traces to expect"


def test_an_empty_selection_says_so_rather_than_showing_a_blank() -> None:
    assert "Nothing selected" in text_of(views.selected_line([], "en"))
    assert "Nada selecionado" in text_of(views.selected_line([], "pt"))


def test_the_matrix_cells_carry_their_own_names() -> None:
    """A cell read off a row and a column index is one step too many."""
    network = load_network(LOSSY)
    specs = state.available_parameters(network)

    grid = views.parameter_matrix(network, specs, [], group="analyze", capped=False)

    shown = text_of(grid)
    for name in ("S11", "S12", "S21", "S22"):
        assert name in shown, f"{name} is written in its own cell"


def test_the_capped_rows_are_named_in_words() -> None:
    """Smm and Sm1 are notation; a row heading says what is in the row."""
    network = load_network(COUPLED)
    specs = state.available_parameters(network)

    grid = views.parameter_matrix(network, specs, [], group="analyze", capped=True)

    assert "Reflection" in text_of(grid)
    assert "From port 1" in text_of(grid)
    assert "Smm" not in text_of(grid)


def test_the_capped_grid_lies_down_rather_than_growing_tall() -> None:
    """Forty ports must not become forty rows: the page would scroll past it.

    Turned on its side the two offered families are the rows and the ports
    run along the columns, so the control is two rows deep whatever the port
    count and the overflow it needs is sideways.
    """
    network = load_network(COUPLED)
    specs = state.available_parameters(network)

    grid = views.parameter_matrix(network, specs, [], group="analyze", capped=True)
    table = grid.children[0].children[0].children
    rows = table.children[1].children

    assert len(rows) == 2, "reflections and the paths from port 1, and nothing else"
    assert len(rows[0].children) == 1 + network.n_ports, "a heading, then one cell per port"


def test_tdr_offers_every_reflection_the_file_has() -> None:
    """A four-port reflects at four ports, so the TDR box offers four.

    The box reads a reflection and nothing else, so it is the diagonal plus
    the differential and common-mode reflections - never the through paths,
    which have no impedance profile to show.
    """
    network = load_network(COUPLED)

    labels, first = tdr_parameters(network)

    assert [name for name in labels if name.startswith("S") and name[1:].isdigit()] == [
        "S11",
        "S22",
        "S33",
        "S44",
    ]
    assert "Sdd11" in labels and "Scc11" in labels
    assert "Scd11" not in labels, "a mode conversion is not a reflection"
    assert "S21" not in labels, "a through path has no impedance profile"
    assert first == "S11"


def test_tdr_keeps_the_chosen_port_across_a_file_change() -> None:
    """Comparing the same port on two boards must not snap back to S11."""
    network = load_network(COUPLED)

    assert tdr_parameters(network, "S33")[1] == "S33"


def test_tdr_drops_a_parameter_the_new_file_does_not_have() -> None:
    """S33 means nothing on a two-port, so it cannot survive the move."""
    two_port = load_network(LOSSY)

    labels, value = tdr_parameters(two_port, "S33")

    assert "S33" not in labels
    assert value == "S11"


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
    assert CHART_KINDS == ("magnitude", "phase", "groupdelay", "tdr")


def test_the_stylesheet_ships_with_the_package() -> None:
    """Dash serves assets/ automatically; if it is missing the page is naked."""
    from si_toolkit.gui import app as web

    stylesheet = Path(web.__file__).parent / "assets" / "style.css"

    assert stylesheet.is_file()
    assert ".topbar" in stylesheet.read_text(encoding="utf-8")


def test_the_layout_is_serialisable() -> None:
    """Dash sends the layout to the browser as JSON; anything else is a 500."""
    from dash._utils import to_json

    assert json.loads(to_json(layout()))  # type: ignore[no-untyped-call]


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


def test_refresh_rereads_an_edited_file(tmp_path: Path) -> None:
    """Re-reading is the point: an edited Touchstone must show its new self."""
    staged = tmp_path / "probe.s2p"
    staged.write_bytes(LOSSY.read_bytes())
    key = registry.open_sample(staged)
    loaded = registry.outcome(key)
    assert loaded is not None and loaded.network is not None
    assert loaded.network.frequency.n_points == 400

    staged.write_bytes(COUPLED.read_bytes())
    next_open_files("refresh", chosen=[], contents=None, names=None, current=[key], clicks=1)

    reread = registry.outcome(key)
    assert reread is not None
    assert reread.network is None, "a 4-port written to an .s2p cannot be read as one"
    assert reread.error, "and the list has to be able to say why"


def test_refresh_keeps_an_upload_whose_staging_has_gone() -> None:
    """The browser cannot hand the same bytes over twice.

    Dropping the file would be worse than showing the one already parsed, so
    an upload with no file left behind it is kept exactly as it is.
    """
    key = registry.open_upload("measured.s2p", LOSSY.read_bytes())
    loaded = registry.outcome(key)
    assert loaded is not None and loaded.network is not None
    loaded.network.path.unlink(missing_ok=True)

    keys = next_open_files("refresh", chosen=[], contents=None, names=None, current=[key], clicks=1)

    assert keys == [key]
    assert registry.outcome(key) is loaded


def test_a_newly_created_tab_control_does_not_add_or_close_a_comparison() -> None:
    """The tab strip re-creates its + and x every time it is redrawn."""
    held = {"ids": ["1", "2"], "active": "2"}

    assert next_comparisons("cmp-add", held, {}, 0) is None
    assert next_comparisons({"kind": "cmp-close", "id": "2"}, held, {}, None) is None
    assert next_comparisons({"kind": "cmp-open", "id": "1"}, held, {}, 0) is None


# ------------------------------------------------------------- the downloads


def test_the_sparameter_csv_holds_every_point() -> None:
    from si_toolkit.gui import exports

    network = load_network(LOSSY)
    text = exports.sparameters_csv(network)
    lines = text.strip().splitlines()

    assert lines[0].startswith("frequency_hz")
    assert len(lines) == network.frequency.n_points + 1


def test_the_summary_json_parses_and_carries_the_numbers() -> None:
    from si_toolkit.gui import exports

    payload = json.loads(exports.summary_json(load_network(MISMATCHED)))

    assert payload["ports"] == 2
    assert payload["frequency"]["points"] == 400
    assert payload["reflection"][0]["worst_return_loss_db"] == pytest.approx(8.3, abs=0.05)


def test_the_summary_json_is_english_whatever_the_page_shows() -> None:
    """An export is archive-facing: its wording must not follow a browser."""
    from si_toolkit.gui import exports

    payload = json.loads(exports.summary_json(load_network(LOSSY)))

    assert "positive for a passive device" in payload["conventions"]["return_loss_db"]


def test_the_report_zip_contains_the_whole_folder() -> None:
    import io
    import zipfile

    from si_toolkit.gui import exports

    archive = zipfile.ZipFile(io.BytesIO(exports.report_zip(load_network(LOSSY))))

    assert set(archive.namelist()) == {
        "summary.json",
        "sparameters.csv",
        "reflection.png",
        "transmission.png",
        "sparameters_selected.csv",
    }
    assert archive.read("reflection.png").startswith(b"\x89PNG")
    assert json.loads(archive.read("summary.json"))["ports"] == 2


def test_a_one_port_report_leaves_out_the_transmission() -> None:
    """A termination has no transmission, so the zip must not claim one."""
    import io
    import zipfile

    from si_toolkit.gui import exports

    network = load_network(DATA_DIR / "termination_60ohm.s1p")
    archive = zipfile.ZipFile(io.BytesIO(exports.report_zip(network)))

    assert "transmission.png" not in archive.namelist()
    assert "reflection.png" in archive.namelist()


@pytest.mark.parametrize("kind", ["magnitude", "phase", "groupdelay"])
def test_every_chart_kind_exports_a_png(kind: str) -> None:
    from si_toolkit.gui import exports

    network = load_network(LOSSY)
    specs = [spec for spec in state.available_parameters(network) if spec.label == "S21"]

    assert exports.chart_png(network, specs, kind).startswith(b"\x89PNG")


def test_the_comparison_csv_keeps_a_row_per_sampled_frequency() -> None:
    from si_toolkit.core.compare import compare
    from si_toolkit.gui import exports

    comparison = compare([load_network(IDEAL), load_network(LOSSY)], 2, 1)
    lines = exports.comparison_csv(comparison).strip().splitlines()

    assert "frequency_hz" in lines[0]
    assert len(lines) == len(comparison.frequency) + 1


def test_the_comparison_png_is_a_png() -> None:
    from si_toolkit.core.compare import compare
    from si_toolkit.gui import exports

    comparison = compare([load_network(IDEAL), load_network(LOSSY)], 2, 1)

    assert exports.comparison_png(comparison).startswith(b"\x89PNG")


def test_binary_payloads_are_handed_over_as_base64() -> None:
    """Dash sends a file as JSON, so bytes have to be encoded to reach it."""
    import base64

    from si_toolkit.gui import exports

    payload = exports.as_download(b"\x89PNG\r\n", "probe.png")

    assert payload["base64"] is True
    assert base64.b64decode(payload["content"]) == b"\x89PNG\r\n"
    assert payload["filename"] == "probe.png"


def test_text_payloads_are_handed_over_as_text() -> None:
    from si_toolkit.gui import exports

    payload = exports.as_download("a,b\n1,2\n", "probe.csv")

    assert payload["base64"] is False
    assert payload["content"] == "a,b\n1,2\n"


def test_the_browser_and_the_command_line_write_the_same_file(tmp_path: Path) -> None:
    """The point of routing exports through the same writers.

    A figure read in the browser and a figure written from a script have to
    be the same number, and the simplest way to guarantee that is for the two
    to call one function.
    """
    from si_toolkit.gui import exports
    from si_toolkit.report.exporters import write_summary_json

    network = load_network(MISMATCHED)
    written = tmp_path / "summary.json"
    write_summary_json(network, written)

    assert json.loads(exports.summary_json(network)) == json.loads(
        written.read_text(encoding="utf-8")
    )


# --------------------------------------------------- the geometry calculator


def test_the_calculator_starts_settled_from_the_file() -> None:
    """Functional before anything is typed: delay read, length computed."""
    network = load_network(LOSSY)
    measured = state.path_delay_s(network)
    assert measured is not None
    assert measured == pytest.approx(63.3e-12, rel=0.01)

    settled = state.solve_geometry(
        fixed="delay",
        edited="eps",
        delay_ps=measured * 1e12,
        eps_eff=state.DEFAULT_EPS_EFF,
        length_mm=None,
    )

    assert settled.eps_eff == state.DEFAULT_EPS_EFF
    assert settled.length_mm == pytest.approx(9.49, rel=0.01), "c*63.3ps/sqrt(4)"


def test_pin_delay_edit_eps_gives_the_length() -> None:
    """The 10 mm line at its true permittivity reads back as 10 mm."""
    settled = state.solve_geometry(
        fixed="delay", edited="eps", delay_ps=63.289, eps_eff=3.6, length_mm=5.0
    )

    assert settled.length_mm == pytest.approx(10.0, rel=0.01)
    assert settled.eps_eff == 3.6


def test_pin_delay_edit_length_gives_the_permittivity() -> None:
    """The known 10 mm gives back the eps the board achieved."""
    settled = state.solve_geometry(
        fixed="delay", edited="length", delay_ps=63.289, eps_eff=4.0, length_mm=10.0
    )

    assert settled.eps_eff == pytest.approx(3.6, rel=0.02)
    assert settled.length_mm == 10.0


def test_pin_length_edit_delay_gives_the_permittivity() -> None:
    """The delay became editable; pinning the length makes eps the result.

    100 ps over 10 mm is (c*t/l)^2 = 8.988, the closed form.
    """
    settled = state.solve_geometry(
        fixed="length", edited="delay", delay_ps=100.0, eps_eff=4.0, length_mm=10.0
    )

    assert settled.eps_eff == pytest.approx(8.988, rel=0.001)
    assert settled.delay_ps == 100.0
    assert settled.length_mm == 10.0


def test_pin_eps_edit_length_gives_the_delay() -> None:
    """The relation read the third way: delay = length * sqrt(eps) / c."""
    settled = state.solve_geometry(
        fixed="eps", edited="length", delay_ps=63.0, eps_eff=3.6, length_mm=20.0
    )

    assert settled.delay_ps == pytest.approx(126.58, rel=0.001)
    assert settled.eps_eff == 3.6


def test_every_pin_and_edit_round_trips() -> None:
    """Whatever is pinned, editing one side and then the other returns home."""
    for fixed, first, second in (
        ("delay", "eps", "length"),
        ("eps", "delay", "length"),
        ("length", "delay", "eps"),
    ):
        one = state.solve_geometry(
            fixed=fixed, edited=first, delay_ps=80.0, eps_eff=3.0, length_mm=12.0
        )
        back = state.solve_geometry(
            fixed=fixed,
            edited=second,
            delay_ps=one.delay_ps,
            eps_eff=one.eps_eff,
            length_mm=one.length_mm,
        )
        # The fields are rounded to three decimals for display, so the round
        # trip is exact to that rounding, not to the bit.
        assert back.delay_ps == pytest.approx(one.delay_ps, abs=0.01), f"pin {fixed}"
        assert back.eps_eff == pytest.approx(one.eps_eff, abs=0.01), f"pin {fixed}"
        assert back.length_mm == pytest.approx(one.length_mm, abs=0.01), f"pin {fixed}"


def test_half_typed_nonsense_falls_back_rather_than_raising() -> None:
    """The sync runs on every keystroke; a cleared field is normal, not an error."""
    for eps, length in ((None, None), (0.3, None), (None, 0.0), (4.0, -5.0)):
        settled = state.solve_geometry(
            fixed="delay",
            edited="length",
            delay_ps=None,
            eps_eff=eps,
            length_mm=length,
            fallback_delay_ps=63.3,
        )
        assert settled.eps_eff >= 1.0
        assert settled.length_mm > 0
        assert settled.delay_ps == pytest.approx(63.3)


def test_an_unknown_pin_falls_back_to_the_measured_delay() -> None:
    """A corrupted store must degrade into the default, not into an error."""
    settled = state.solve_geometry(
        fixed="nonsense", edited="eps", delay_ps=63.3, eps_eff=4.0, length_mm=None
    )

    assert settled.length_mm > 0


def test_a_path_without_usable_delay_offers_no_geometry() -> None:
    """A one-port has no transmission to have a delay."""
    assert state.path_delay_s(load_network(DATA_DIR / "termination_60ohm.s1p")) is None


# ------------------------------------------------- the S-matrix picker


def matrix_names(grid: object, group: str = "analyze") -> list[str]:
    """Return the parameters the grid rendered a cell for."""
    return [
        marker["name"]
        for marker in ids_in(grid)
        if isinstance(marker, dict) and marker.get("kind") == f"{group}-param"
    ]


@pytest.mark.parametrize("ports", [2, 4, 8, 12, 40])
def test_the_matrix_renders_every_offered_parameter_exactly_once(ports: int) -> None:
    """A dropped cell hides a parameter; a repeated one is a duplicate id.

    Both happened: the capped grid repeated S11 in its two columns, and above
    nine ports it built names like S101 for a parameter spelled S(10,1), so
    most of a 40-port's cells silently became gaps.
    """
    network = many_ports(ports)
    specs = state.available_parameters(network)

    grid = views.parameter_matrix(
        network,
        specs,
        ["S11"],
        group="analyze",
        capped=state.parameters_capped(network),
    )
    names = matrix_names(grid)

    assert len(names) == len(set(names)), "a repeated cell is a duplicate component id"
    assert set(names) == {spec.label for spec in specs}


def test_the_diagonal_is_marked_as_the_reflections() -> None:
    network = many_ports(4)
    grid = views.parameter_matrix(
        network, state.available_parameters(network), [], group="analyze", capped=False
    )

    diagonal = [
        cell
        for cell in _cells(grid)
        if getattr(cell, "className", "") == "diag"
        and str(getattr(cell, "title", ""))[1:2].isdigit()
    ]

    assert {str(cell.title) for cell in diagonal} == {"S11", "S22", "S33", "S44"}


def test_the_capped_matrix_offers_two_columns_per_port() -> None:
    """40 ports is a row per port, not a 1600-cell grid."""
    network = many_ports(40)
    grid = views.parameter_matrix(
        network,
        state.available_parameters(network),
        [],
        group="analyze",
        capped=True,
    )
    names = matrix_names(grid)

    assert "S(40,40)" in names and "S(40,1)" in names
    assert "S(40,2)" not in names


def _cells(node: object, found: list[Any] | None = None) -> list[Any]:
    """Return every table cell in a component tree."""
    found = [] if found is None else found
    if isinstance(node, (list, tuple)):
        for item in node:
            _cells(item, found)
        return found
    if type(node).__name__ == "Td":
        found.append(node)
    children = getattr(node, "children", None)
    if children is not None:
        _cells(children, found)
    return found


def many_ports(n_ports: int) -> Any:
    """Build a tiny network with the given port count."""
    import skrf

    from si_toolkit.core.models import NetworkFile

    hz = np.arange(1, 11, dtype=np.float64) * 1e9
    s = np.zeros((hz.size, n_ports, n_ports), dtype=np.complex128)
    for k in range(n_ports):
        s[:, k, k] = 0.1
    for k in range(n_ports - 1):
        s[:, k, k + 1] = s[:, k + 1, k] = 0.5
    raw = skrf.Network(frequency=skrf.Frequency.from_f(hz, unit="Hz"), s=s, z0=50)
    return NetworkFile(raw, Path(f"p{n_ports}.s{n_ports}p"), label=f"p{n_ports}")


# -------------------------------------------- taking a row, column or group


NAMES = ["S11", "S12", "S21", "S22", "Sdd11"]
NOTHING: list[list[str]] = [[], [], [], [], []]


def test_a_row_button_takes_its_whole_row() -> None:
    result = matrix_selection({"kind": "analyze-row", "port": 2}, NAMES, NOTHING)

    assert result == [[], [], ["S21"], ["S22"], []]


def test_a_column_button_takes_its_whole_column() -> None:
    result = matrix_selection({"kind": "analyze-col", "port": 1}, NAMES, NOTHING)

    assert result == [["S11"], [], ["S21"], [], []]


def test_the_diagonal_button_takes_the_reflections() -> None:
    result = matrix_selection({"kind": "analyze-diag", "port": 0}, NAMES, NOTHING)

    assert result == [["S11"], [], [], ["S22"], []]


def test_the_mixed_button_takes_only_the_mixed_modes() -> None:
    result = matrix_selection({"kind": "analyze-mixed", "port": 0}, NAMES, NOTHING)

    assert result == [[], [], [], [], ["Sdd11"]]


def test_a_row_button_adds_rather_than_replaces() -> None:
    """The buttons build a selection; Clear is what takes things away."""
    current = [["S11"], [], [], [], ["Sdd11"]]

    result = matrix_selection({"kind": "analyze-row", "port": 2}, NAMES, current)

    assert result == [["S11"], [], ["S21"], ["S22"], ["Sdd11"]]


def test_a_full_row_turns_itself_off() -> None:
    """All is one button, so pressing it twice has to undo itself."""
    full = [[], [], ["S21"], ["S22"], []]

    assert matrix_selection({"kind": "analyze-row", "port": 2}, NAMES, full) == NOTHING


def test_a_partly_filled_row_fills_up_before_it_empties() -> None:
    """Filling is the common intent, so a half-row fills rather than clears."""
    half = [[], [], [], ["S22"], []]

    filled = matrix_selection({"kind": "analyze-row", "port": 2}, NAMES, half)
    assert filled == [[], [], ["S21"], ["S22"], []]

    assert matrix_selection({"kind": "analyze-row", "port": 2}, NAMES, filled) == NOTHING


def test_turning_a_row_off_leaves_the_rest_alone() -> None:
    """Row 2 off must not take S11 with it - rows cross, selections do not."""
    current = [["S11"], [], ["S21"], ["S22"], ["Sdd11"]]

    result = matrix_selection({"kind": "analyze-row", "port": 2}, NAMES, current)

    assert result == [["S11"], [], [], [], ["Sdd11"]]


def test_clear_empties_everything() -> None:
    current = [["S11"], ["S12"], ["S21"], ["S22"], ["Sdd11"]]

    assert matrix_selection({"kind": "analyze-clear", "port": 0}, NAMES, current) == NOTHING


def test_the_buttons_read_names_above_nine_ports() -> None:
    """S(10,1) is a parameter; S101 is an ambiguity the page does not create."""
    names = ["S(10,10)", "S(10,1)", "S(11,1)", "S11"]

    row = matrix_selection({"kind": "analyze-row", "port": 10}, names, [[], [], [], []])
    column = matrix_selection({"kind": "analyze-col", "port": 1}, names, [[], [], [], []])

    assert row == [["S(10,10)"], ["S(10,1)"], [], []]
    assert column == [[], ["S(10,1)"], ["S(11,1)"], ["S11"]]


def test_every_inline_svg_survives_being_turned_into_a_data_uri() -> None:
    """The GitHub mark came out black because its colour was escaped twice.

    _data_uri owns the escaping. Writing a pre-escaped "%23ffffff" in the
    markup made it escape the escape - "%2523ffffff" - which is not a
    colour, so the browser fell back to black on a dark bar and the symbol
    read as a smudge. Nothing failed; it just looked wrong, which is the
    kind of fault a test has to be asked for.
    """
    import urllib.parse
    import xml.etree.ElementTree as ElementTree

    from si_toolkit.gui.flags import flag_src, mark_src

    for name, uri in (("en", flag_src("en")), ("pt", flag_src("pt")), ("mark", mark_src())):
        assert "%2523" not in uri, f"{name}: an escape was escaped again"
        payload = urllib.parse.unquote(uri.split(",", 1)[1])
        ElementTree.fromstring(payload)  # raises if the browser could not parse it either

        for colour in re.findall(r"fill='([^']*)'", payload):
            assert re.fullmatch(r"#[0-9a-f]{6}", colour), f"{name}: {colour!r} is not a colour"
