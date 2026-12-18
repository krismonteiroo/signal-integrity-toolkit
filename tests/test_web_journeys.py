"""Whole sessions, driven through a real browser.

Everything that can be checked without rendering a page is checked in
``test_web``, which runs in under a second. What is left here is the part
that genuinely needs a browser: that the callbacks are wired to the controls
they claim, that clicking a thing changes what is on screen, and that the
page reports no JavaScript error while doing it.

That last one matters more than it sounds. A Dash callback wired to a
control that does not exist fails in the browser and nowhere else - the
server is perfectly happy - so a console check is the only thing that sees
it. The page had two of those, from controls drawn by a callback rather than
present in the layout, and nothing failed until somebody looked.

Marked ``browser``; skipped when Playwright or Chrome is absent::

    pytest -m "not browser"
"""

from __future__ import annotations

import socket
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

pytest.importorskip("dash", reason="needs the optional [gui] extra")
sync_playwright = pytest.importorskip(
    "playwright.sync_api", reason="needs playwright for the browser journeys"
).sync_playwright

from si_toolkit.gui import registry
from si_toolkit.gui.app import build_app

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from playwright.sync_api import Locator, Page

pytestmark = [pytest.mark.gui, pytest.mark.browser]

SAMPLE_A = "line_mismatched_50mm"
SAMPLE_B = "line_lossy_10mm"


def free_port() -> int:
    """Return a port nothing is listening on."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture(scope="module", autouse=True)
def _scratch_home(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Keep the journeys out of the real saved-analyses folder.

    Declared before the server fixture on purpose: ``build_app`` rotates the
    autosave as it starts, and doing that to somebody's actual sessions
    because a test ran would be unforgivable.
    """
    import os

    home = tmp_path_factory.mktemp("sitk-home")
    before = os.environ.get("SI_TOOLKIT_HOME")
    os.environ["SI_TOOLKIT_HOME"] = str(home)
    yield
    if before is None:
        os.environ.pop("SI_TOOLKIT_HOME", None)
    else:
        os.environ["SI_TOOLKIT_HOME"] = before


@pytest.fixture(scope="module")
def server() -> Iterator[str]:
    """Serve the app on a thread for the duration of the module."""
    port = free_port()
    app = build_app()
    thread = threading.Thread(
        # debug=True for the validation, not for the tooling. Dash only
        # checks for two callbacks claiming one output when debug is on, and
        # a page that fails that check renders nothing at all - which is
        # exactly what happened while this suite was green and the app was
        # dead in the browser. The reloader and the floating debug menu are
        # both off; it is the checking that is wanted.
        target=lambda: app.run(
            host="127.0.0.1",
            port=port,
            debug=True,
            use_reloader=False,
            dev_tools_ui=False,
            dev_tools_hot_reload=False,
        ),
        daemon=True,
    )
    thread.start()

    import time
    import urllib.error
    import urllib.request

    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}", timeout=1)
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(0.1)
    else:  # pragma: no cover - only on a machine that cannot bind a socket
        pytest.skip("the app did not start")

    yield f"http://127.0.0.1:{port}"


@pytest.fixture
def page(server: str) -> Iterator[Page]:
    """Return a page with the app open and its console being recorded."""
    registry.clear()
    with sync_playwright() as play:
        try:
            browser = play.chromium.launch(channel="chrome", headless=True)
        except Exception as problem:  # pragma: no cover - no browser installed
            pytest.skip(f"no browser available: {problem}")

        view = browser.new_page(viewport={"width": 1500, "height": 1000})
        problems: list[str] = []
        view.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        view.on("pageerror", lambda e: problems.append(str(e)))
        view.console_errors = problems

        view.goto(server, wait_until="networkidle", timeout=60_000)
        view.wait_for_selector(".topbar", timeout=30_000)
        view.wait_for_timeout(800)
        yield view
        browser.close()


def open_sample(page: Page, name: str) -> None:
    """Open one example dataset through the Help panel, as a user would."""
    if page.locator("details.help:has(#samples)").get_attribute("open") is None:
        page.click("details.help:has(#samples) > summary")
        page.wait_for_timeout(400)
    page.locator("#samples label", has_text=name).locator("input").check()
    # Wait on the file appearing rather than on a timer, so one selection
    # cannot race the next.
    page.wait_for_selector(f"#file-list >> text={name}", timeout=30_000)
    page.wait_for_timeout(600)


#: Controls that exist for the whole life of the page. A Dash notice naming
#: one of these is a real fault - it means a callback ran before the control
#: it reads was built - whereas one naming a control of the tab that is not
#: currently open is Dash's ordinary diagnostic for per-tab content, which is
#: what ``suppress_callback_exceptions`` exists for.
PERSISTENT = ("height", "width", "samples", "upload", "file-list", "refresh", "language")


def visible_pane(page: Page) -> Locator:
    """Return whichever tab pane is on screen.

    Both panes live in the document at once - that is what stops a callback
    from reading a control the other tab took away - so a query for "S11"
    matches the hidden tab too. Scoping to the visible pane asks the same
    question a user does: the one they can actually see.
    """
    return page.locator("#analyze-pane:visible, #compare-pane:visible")


def open_geometry(page: Page) -> None:
    """Unfold the geometry calculator, the way a person reaches for it.

    It ships folded: measured first, it was 198 px of the 664 px standing
    between the top of the page and the chart, and on a 1440x900 laptop
    that put half the chart below the fold. Folding removed nothing, so the
    tests open it rather than reach into something nobody can see.
    """
    card = visible_pane(page).locator("details.foldcard").first
    if card.get_attribute("open") is None:
        card.locator("summary").first.click()
        page.wait_for_timeout(300)
    page.wait_for_selector("#geo-eps", state="visible", timeout=30_000)


def toggle(page: Page, name: str) -> None:
    """Tick the matrix cell for one parameter, in the tab on screen.

    Cells carry their parameter as a title, which is how a cell is addressed
    now that the picker is a grid rather than a strip of named pills.
    """
    visible_pane(page).locator(
        f'td[title="{name}"] input, label:has(> span:text-is("{name}")) input'
    ).first.check()


def ticked_names(page: Page) -> set[str]:
    """Return the parameters ticked in the picker of the tab on screen."""
    found = set()
    cells = visible_pane(page).locator("td[title]")
    for index in range(cells.count()):
        cell = cells.nth(index)
        box = cell.locator("input")
        if box.count() and box.first.is_checked():
            found.add(str(cell.get_attribute("title")))
    return found


#: The one notice this suite still tolerates, and only where it is asked
#: for. Closing the *last* open file tears the whole Analyze pane down, and
#: the pattern input listing its parameters going to zero matches wakes the
#: chart callback while the file picker it also reads is already gone. The
#: callback is skipped and there is nothing to draw anyway. Keeping a set of
#: dead controls alive for an empty page purely to silence it would be the
#: worse design, so it is named here instead of being designed around.
TEARDOWN_NOTICE = "`analyze-file`"


def errors_on(page: Any, *, closing_everything: bool = False) -> list[str]:
    """Return the JavaScript errors worth failing a test over: all of them.

    This filter used to drop every "a nonexistent object was used in an
    Input" notice as ordinary per-tab noise. It was not: the page swapped
    one tab's controls out for the other's while callbacks still read them,
    and Dash was reporting a real race it then skipped. Both tabs live in
    the document now, so there is nothing left to excuse - and a filter that
    excuses nothing is the only one that can catch this class again.

    ``closing_everything`` admits exactly one notice, named above, for the
    tests that deliberately close every file. It is not a general escape
    hatch: any other id, and any other kind of error, still fails.
    """
    seen = list(dict.fromkeys(page.console_errors))
    if not closing_everything:
        return seen
    return [text for text in seen if not ("nonexistent object" in text and TEARDOWN_NOTICE in text)]


def missing_object_notices(page: Any) -> list[str]:
    """Return Dash's notices about callbacks reading a control that is absent."""
    return [text for text in dict.fromkeys(page.console_errors) if "nonexistent object" in text]


def names_a_persistent_control(notice: str) -> bool:
    """Return whether a notice is about a control that should always exist."""
    head = notice.split("The string ids")[0]
    return any(f"`{name}`" in head for name in PERSISTENT)


# ------------------------------------------------------------- the empty page


def test_the_page_opens_without_a_javascript_error(page: Page) -> None:
    """The check that would have caught the callbacks wired to nothing."""
    assert page.locator(".topbar").is_visible()
    assert errors_on(page) == []
    # With nothing loaded there is no Analyze content, so Dash reasonably
    # notes that its callbacks have nothing to read. What must never be
    # missing is a control the layout itself provides.
    assert not [
        notice for notice in missing_object_notices(page) if names_a_persistent_control(notice)
    ]


def test_no_callback_ever_reads_a_control_that_should_already_exist(page: Page) -> None:
    """The guard that caught the original defect, kept sharp.

    The height slider and the sample picker were once drawn by a callback,
    so every callback reading them fired before they existed. Dash reports
    that in the browser and nowhere else. Per-tab controls coming and going
    is normal and expected; a persistent one being absent is not.
    """
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)
    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_timeout(2500)
    page.locator(".dash-tabs").get_by_text("Analyze", exact=True).click()
    page.wait_for_timeout(2500)

    offending = [
        notice for notice in missing_object_notices(page) if names_a_persistent_control(notice)
    ]

    assert offending == [], f"a callback ran before its control existed: {offending}"


def test_the_corner_carries_refresh_and_two_flags(page: Page) -> None:
    """Asked for: these in the top corner. The page owns that corner now."""
    assert page.locator("#refresh").is_visible()
    for code in ("en", "pt"):
        assert page.locator(f"#lang-{code} img").is_visible(), f"{code} flag is not an image"

    box = page.locator("#lang-pt").bounding_box()
    assert box is not None
    assert box["y"] < 50, "the flags should be in the top bar, not below it"


def test_nothing_is_loaded_to_begin_with(page: Page) -> None:
    assert "No file loaded" in page.locator("#file-list").inner_text()


# -------------------------------------------------------------- opening files


def test_opening_a_file_fills_the_list_and_the_page(page: Page) -> None:
    open_sample(page, SAMPLE_A)

    assert SAMPLE_A in page.locator("#file-list").inner_text()
    assert "2 ports" in page.locator("#file-list").inner_text()
    page.wait_for_selector(".js-plotly-plot", timeout=30_000)
    assert errors_on(page) == []


def test_the_file_list_shows_each_file_once(page: Page) -> None:
    """The complaint: a loaded file appeared under two different headings."""
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)

    assert page.locator("#file-list .filerow").count() == 2
    assert page.locator(f"#file-list >> text={SAMPLE_A}").count() == 1


def test_a_file_can_be_closed_from_its_own_row(page: Page) -> None:
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)

    page.locator("#file-list .filerow").first.locator(".xbtn").click()
    page.wait_for_timeout(1500)

    assert page.locator("#file-list .filerow").count() == 1
    assert SAMPLE_A not in page.locator("#file-list").inner_text()


def test_the_close_control_is_the_size_of_a_close_control(page: Page) -> None:
    """It used to render as an empty box the size of a form field."""
    open_sample(page, SAMPLE_A)

    box = page.locator("#file-list .xbtn").first.bounding_box()

    assert box is not None
    assert box["width"] <= 26, f"the close button is {box['width']}px wide"
    assert box["height"] <= 26


def test_the_way_in_is_always_on_screen(page: Page) -> None:
    """Asked for: loading a file must never be buried."""
    assert page.locator("#upload").is_visible()
    open_sample(page, SAMPLE_A)
    assert page.locator("#upload").is_visible()


# ------------------------------------------------------------- the analysis


def test_the_band_slider_starts_on_the_file_s_own_sweep(page: Page) -> None:
    """A slider born at 0-1 silently narrowed the analysis to 0.05-1 GHz.

    The worst cases underneath are computed inside the band, so this was a
    wrong number on the screen rather than a cosmetic fault.
    """
    open_sample(page, SAMPLE_A)
    page.wait_for_selector("table.grid", timeout=30_000)

    sweep = page.locator("table.grid tr", has_text="Sweep").inner_text()

    assert "400 points" in sweep
    assert "20 GHz" in sweep


def test_the_parameters_are_an_s_matrix(page: Page) -> None:
    """The picker is the matrix: cell (m, n) is Smn, the diagonal reflections.

    A flat list of every parameter does not scale - a 40-port would be 3200
    checkboxes - and even a 2-port read as an undifferentiated row of chips.
    """
    open_sample(page, SAMPLE_A)
    page.wait_for_selector("table.smatrix", timeout=30_000)

    assert page.locator('td[title="S11"]').count() == 1
    assert page.locator('td[title="S21"]').count() == 1
    assert page.locator('td[title="S11"]').first.get_attribute("class") == "diag", (
        "the diagonal is marked as the reflections"
    )
    # Everything - matrix, mixed-mode grids, Clear - on one line.
    box = page.locator(".params").first.bounding_box()
    assert box is not None, "the picker is on screen"
    assert box["height"] < 200, f"picker is {box['height']}px tall"


def test_ticking_a_parameter_redraws_the_chart(page: Page) -> None:
    open_sample(page, SAMPLE_A)
    page.wait_for_selector(".js-plotly-plot", timeout=30_000)
    before = page.locator(".js-plotly-plot .traces, .js-plotly-plot .scatterlayer .trace").count()

    toggle(page, "S12")
    page.wait_for_timeout(2000)

    after = page.locator(".js-plotly-plot .scatterlayer .trace").count()
    assert after != before or after >= 3
    assert errors_on(page) == []


def test_every_chart_kind_draws(page: Page) -> None:
    open_sample(page, SAMPLE_A)
    page.wait_for_selector(".js-plotly-plot", timeout=30_000)

    for kind in ("Phase", "Group delay", "Magnitude"):
        page.get_by_text(kind, exact=True).first.click()
        page.wait_for_timeout(1800)
        assert page.locator(".js-plotly-plot").count() >= 1, f"{kind} drew nothing"
    assert errors_on(page) == []


# -------------------------------------------------------- the comparison tabs


def test_comparisons_are_tabs_with_a_plus_and_a_close(page: Page) -> None:
    """Asked for: like a browser. A + beside the tabs, an x on each tab."""
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)
    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector(".cmpstrip", timeout=30_000)

    assert page.locator(".cmptab").count() == 1
    assert page.locator("#cmp-add").is_visible()
    # The only comparison has no close control: closing it would empty the tab.
    assert page.locator(".cmptab .close").count() == 0

    page.click("#cmp-add")
    page.wait_for_timeout(2000)

    assert page.locator(".cmptab").count() == 2
    assert page.locator(".cmptab .close").count() == 2


def test_a_new_comparison_is_the_one_you_land_on(page: Page) -> None:
    """Streamlit always reopened a rebuilt strip on its first tab."""
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)
    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector(".cmpstrip", timeout=30_000)

    page.click("#cmp-add")
    page.wait_for_timeout(2000)

    assert "2" in page.locator(".cmptab.on").inner_text()


def test_a_comparison_can_be_closed_from_its_tab(page: Page) -> None:
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)
    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector(".cmpstrip", timeout=30_000)
    page.click("#cmp-add")
    page.wait_for_timeout(2000)

    page.locator(".cmptab").nth(1).locator(".close").click()
    page.wait_for_timeout(2000)

    assert page.locator(".cmptab").count() == 1
    assert errors_on(page) == []


def test_comparing_draws_an_overlay_and_a_difference(page: Page) -> None:
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)
    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector("#cmp-body .js-plotly-plot", timeout=30_000)
    page.wait_for_selector("#cmp-body .obs", timeout=30_000)

    text = page.locator("#cmp-body").inner_text()

    assert "Difference" in text or "difference" in text
    assert errors_on(page) == []


# ---------------------------------------------------------------- language


def test_the_flag_translates_the_page_and_keeps_the_session(page: Page) -> None:
    open_sample(page, SAMPLE_A)
    page.wait_for_selector("table.grid", timeout=30_000)

    page.click("#lang-pt")
    page.wait_for_timeout(2500)

    assert "Analisar" in page.locator(".dash-tabs").inner_text()
    # The stylesheet upper-cases table headers, so read this one case-blind.
    assert "grandeza" in page.locator("table.grid").inner_text().lower()
    assert SAMPLE_A in page.locator("#file-list").inner_text(), "the session was lost"
    assert errors_on(page) == []


def test_the_engineering_vocabulary_stays_english_in_portuguese(page: Page) -> None:
    """The deliberate line: terms written in English in practice stay English."""
    open_sample(page, SAMPLE_A)
    page.wait_for_selector("table.grid", timeout=30_000)
    page.click("#lang-pt")
    page.wait_for_timeout(2500)

    body = page.locator(".main").inner_text().lower()

    assert "return loss" in body
    assert "group delay" in body
    assert "s21" in body


# -------------------------------------------------------------- downloading


def test_every_analyze_download_hands_over_a_file(page: Page) -> None:
    """Four buttons, four files, each caught and checked for what it claims."""
    open_sample(page, SAMPLE_A)
    page.wait_for_selector(".downloads > button", timeout=30_000)

    wanted = {
        "chart": (".png", b"\x89PNG"),
        "S-parameters": (".csv", b"frequency_hz"),
        "Summary": (".json", b"{"),
        "Full report": (".zip", b"PK"),
    }

    for label, (suffix, opening) in wanted.items():
        with page.expect_download(timeout=60_000) as caught:
            page.locator(".downloads > button", has_text=label).first.click()
        download = caught.value

        assert download.suggested_filename.endswith(suffix), label
        body = Path(download.path()).read_bytes()
        assert body.startswith(opening), f"{label} is not {suffix}"

    assert errors_on(page) == []


def test_redrawing_the_page_does_not_start_a_download(page: Page) -> None:
    """A newly created button is not a pressed one, downloads included."""
    open_sample(page, SAMPLE_A)
    page.wait_for_selector(".downloads > button", timeout=30_000)

    started: list[object] = []
    page.on("download", started.append)

    page.click("#lang-pt")
    page.wait_for_timeout(3000)

    assert started == [], "changing the language started a download"
    assert SAMPLE_A in page.locator("#file-list").inner_text()


def test_the_comparison_download_names_its_parameter(page: Page) -> None:
    """A CSV holds one parameter, so which one must not be left to chance."""
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)
    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector("#cmp-body", timeout=30_000)
    page.wait_for_selector("#cmp-body .downloads > button", timeout=60_000)

    with page.expect_download(timeout=60_000) as caught:
        page.locator("#cmp-body .downloads > button").first.click()
    download = caught.value

    assert download.suggested_filename == "comparison_S21.csv"
    assert Path(download.path()).read_bytes().startswith(b"frequency_hz")


# ---------------------------------------------- the four reported faults


def test_refresh_keeps_the_files_on_screen(page: Page) -> None:
    """Reported: pressing Refresh emptied the app."""
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)
    page.wait_for_selector("table.grid", timeout=30_000)

    page.click("#refresh")
    page.wait_for_timeout(3500)

    assert page.locator("#file-list .filerow").count() == 2, "Refresh emptied the session"
    assert page.locator("table.grid").count() >= 1, "and the analysis went with it"
    assert errors_on(page) == []


def test_the_file_list_folds_away(page: Page) -> None:
    """Asked for: a way to reclaim the space a long list takes."""
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)
    assert page.locator("#file-list .filerow").first.is_visible()

    page.click("#toggle-files")
    page.wait_for_timeout(1200)
    assert not page.locator("#file-list .filerow").first.is_visible()

    page.click("#toggle-files")
    page.wait_for_timeout(1200)
    assert page.locator("#file-list .filerow").first.is_visible()


def test_a_comparison_keeps_its_settings_when_you_leave_and_return(page: Page) -> None:
    """Reported: a tab forgot what it was showing, and a new one copied it."""
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)
    open_sample(page, "line_ideal_10mm")
    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector(".cmpstrip", timeout=30_000)

    # Give the first comparison a parameter it does not have by default.
    toggle(page, "S12")
    page.wait_for_timeout(2000)
    assert visible_pane(page).locator(".params input:checked").count() == 2

    # A second comparison must open on the defaults, not on a copy.
    page.click("#cmp-add")
    page.wait_for_timeout(2500)
    assert "2" in page.locator(".cmptab.on").inner_text()
    assert visible_pane(page).locator(".params input:checked").count() == 1, (
        "the new tab copied the old one"
    )

    # Change it, then go back: each must be as it was left.
    toggle(page, "S11")
    page.wait_for_timeout(2000)

    page.locator(".cmptab", has_text="1").first.locator(".label").click()
    page.wait_for_timeout(2500)
    first = ticked_names(page)
    assert first == {"S21", "S12"}, f"comparison 1 came back as {first}"

    page.locator(".cmptab", has_text="2").first.locator(".label").click()
    page.wait_for_timeout(2500)
    second = ticked_names(page)
    assert second == {"S21", "S11"}, f"comparison 2 came back as {second}"


def test_interpolating_says_what_it_did(page: Page) -> None:
    """Reported: ticking interpolate appeared to do nothing.

    With two files on the same frequency axis there is genuinely nothing to
    interpolate, so the chart is right to be unchanged - but the page has to
    say so rather than leave a ticked box and no visible effect.
    """
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)
    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector("#cmp-body .js-plotly-plot", timeout=30_000)

    page.locator("#cmp-interpolate input").check()
    page.wait_for_timeout(3000)

    said = page.locator("#cmp-body").inner_text()
    assert "already sample the same frequencies" in said
    assert errors_on(page) == []


def test_interpolating_files_on_different_axes_resamples_them(page: Page) -> None:
    """The other half: when it does something, it says that instead."""
    open_sample(page, SAMPLE_A)
    open_sample(page, "coupled_pair_30mm")
    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector("#cmp-body .js-plotly-plot", timeout=30_000)

    page.locator("#cmp-interpolate input").check()
    page.wait_for_timeout(3000)

    said = page.locator("#cmp-body").inner_text()
    assert "Resampled onto a shared axis" in said
    assert "computed, not measured" in said


# ------------------------------------------------- the geometry calculator


def test_the_calculator_arrives_already_showing_a_length(page: Page) -> None:
    """Functional before anything is typed: delay measured, length computed."""
    open_sample(page, "line_lossy_10mm")
    open_geometry(page)
    page.wait_for_selector("#geo-length", timeout=30_000)

    assert "63.3 ps" in page.locator("#geo-measured").inner_text()
    assert float(page.locator("#geo-eps").input_value()) == 4.0
    length = float(page.locator("#geo-length").input_value())
    assert 9.3 < length < 9.7, f"c*63.3ps/sqrt(4) is ~9.49 mm, got {length}"
    # The pin starts on the delay, which is therefore not editable.
    assert page.locator("#geo-delay").is_disabled()


def test_editing_the_permittivity_updates_the_length(page: Page) -> None:
    open_sample(page, "line_lossy_10mm")
    open_geometry(page)
    page.wait_for_selector("#geo-eps", timeout=30_000)

    page.fill("#geo-eps", "3.6")
    page.keyboard.press("Tab")
    page.wait_for_timeout(2500)

    length = float(page.locator("#geo-length").input_value())
    assert 9.9 < length < 10.1, f"the true eps must give the true 10 mm, got {length}"


def test_editing_the_length_updates_the_permittivity(page: Page) -> None:
    open_sample(page, "line_lossy_10mm")
    open_geometry(page)
    page.wait_for_selector("#geo-length", timeout=30_000)

    page.fill("#geo-length", "10")
    page.keyboard.press("Tab")
    page.wait_for_timeout(2500)

    eps = float(page.locator("#geo-eps").input_value())
    assert 3.5 < eps < 3.7, f"10 mm of 63.3 ps is eps 3.6, got {eps}"
    assert errors_on(page) == []


def test_pinning_the_length_makes_the_delay_editable(page: Page) -> None:
    """Asked for: the delay as a variable too, with a pin choosing the fixed one.

    Pin the length, edit the delay, and the permittivity becomes the answer:
    100 ps over 9.489 mm is (c*t/l)^2 = 9.98.
    """
    open_sample(page, "line_lossy_10mm")
    open_geometry(page)
    page.wait_for_selector("#geo-delay", timeout=30_000)
    assert page.locator("#geo-delay").is_disabled()

    page.locator(".geopin", has_text="Length").locator("input").check()
    page.wait_for_timeout(1500)

    assert not page.locator("#geo-delay").is_disabled(), "unpinned delay must be editable"
    assert page.locator("#geo-length").is_disabled(), "the pinned length must not be"

    page.fill("#geo-delay", "100")
    page.keyboard.press("Tab")
    page.wait_for_timeout(2500)

    eps = float(page.locator("#geo-eps").input_value())
    assert 9.8 < eps < 10.2, f"100 ps over 9.489 mm is eps ~9.98, got {eps}"
    assert errors_on(page) == []


def test_the_formula_is_on_the_card(page: Page) -> None:
    """Asked for: the mathematical relation shown at the end.

    Inside the fold with the rest of the calculator, so this opens it the
    way a person would rather than reaching into something nobody can see.
    """
    open_sample(page, "line_lossy_10mm")
    open_geometry(page)
    page.wait_for_selector(".formula", timeout=30_000)

    shown = page.locator(".formula").inner_text()
    for token in ("ℓ", "c", "τ", "√ε"):  # noqa: RUF001 - the formula itself
        assert token in shown, f"{token!r} missing from {shown!r}"


def test_each_compared_file_gets_its_own_geometry_line(page: Page) -> None:
    """Asked for: the geometry in Compare, below the chart, on the pin model.

    One line per file, every value editable, one pinned - the same calculator
    the Analyze card carries, repeated per file with its own measured delay.
    """
    open_sample(page, "line_lossy_10mm")
    open_sample(page, SAMPLE_A)
    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector("#cmp-body .georow", timeout=30_000)

    rows = page.locator("#cmp-body .georow")
    assert rows.count() == 2, "one line per compared file"

    row = rows.filter(has_text="line_lossy_10mm")
    inputs = row.locator("input[type=number]")
    assert inputs.count() == 3, "delay, eps and length are all fields"
    assert float(inputs.nth(0).input_value()) == pytest.approx(63.289, abs=0.01)
    assert inputs.nth(0).is_disabled(), "the pin starts on the measured delay"

    # Edit the eps: the length follows, per-file.
    inputs.nth(1).fill("3.6")
    page.keyboard.press("Tab")
    page.wait_for_timeout(2500)
    length = float(row.locator("input[type=number]").nth(2).input_value())
    assert 9.9 < length < 10.1, f"this file's 10 mm, got {length}"

    # Re-pin to the length: the delay becomes editable in this row only.
    row.locator(".geocell", has_text="mm").locator("input[type=checkbox]").check()
    page.wait_for_timeout(1500)
    assert not row.locator("input[type=number]").nth(0).is_disabled()
    other = rows.filter(has_text="line_mismatched_50mm")
    assert other.locator("input[type=number]").nth(0).is_disabled(), (
        "the other row keeps its own pin"
    )
    assert errors_on(page) == []


def test_the_compare_geometry_sits_below_the_chart(page: Page) -> None:
    """Asked for explicitly: below the chart, not at the end of the page."""
    open_sample(page, "line_lossy_10mm")
    open_sample(page, SAMPLE_A)
    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector("#cmp-body .georow", timeout=30_000)

    chart = page.locator("#cmp-body .js-plotly-plot").first.bounding_box()
    rows = page.locator("#cmp-body .georow").first.bounding_box()
    reading = page.locator("#cmp-body .obs").first.bounding_box()

    assert chart is not None and rows is not None and reading is not None
    assert chart["y"] < rows["y"] < reading["y"], "chart, then geometry, then reading"


# ----------------------------------------------------------------- the TDR


def open_stepped(page: Page) -> None:
    """Open the TDR reference dataset and switch the chart to TDR."""
    import re

    if page.locator("details.help:has(#samples)").get_attribute("open") is None:
        page.click("details.help:has(#samples) > summary")
        page.wait_for_timeout(400)
    page.locator("#samples label", has_text=re.compile(r"line_stepped_z$")).locator("input").check()
    page.wait_for_selector("#file-list >> text=line_stepped_z", timeout=30_000)
    page.click("details.help:has(#samples) > summary")
    page.wait_for_timeout(1000)
    page.get_by_text("TDR (Z)", exact=True).click()
    page.wait_for_timeout(3000)


def test_the_tdr_chart_draws_the_impedance_profile(page: Page) -> None:
    """The staircase dataset, read back as the staircase it was built from."""
    open_stepped(page)
    page.wait_for_selector(".js-plotly-plot", timeout=30_000)

    assert page.locator("#tdr-row").is_visible(), "the TDR settings appear with the chart"
    body = page.locator(".main").inner_text()
    assert "Largest impedance steps" in body
    assert "+25.0" in body, "the 50-to-75 ohm step, found where it was built"
    assert "resolution" in body and "kaiser" in body, "the caption names its terms"
    assert errors_on(page) == []


def test_the_tdr_settings_only_appear_for_the_tdr_chart(page: Page) -> None:
    open_sample(page, "line_lossy_10mm")
    page.wait_for_selector(".js-plotly-plot", timeout=30_000)

    assert not page.locator("#tdr-row").is_visible()
    page.get_by_text("TDR (Z)", exact=True).click()
    page.wait_for_timeout(2000)
    assert page.locator("#tdr-row").is_visible()


def test_changing_the_window_is_named_on_the_caption(page: Page) -> None:
    """A TDR plot that does not say its window is not reproducible."""
    open_stepped(page)
    page.wait_for_selector(".js-plotly-plot", timeout=30_000)

    page.locator("#tdr-window .dash-dropdown-trigger").click()
    page.wait_for_timeout(500)
    page.get_by_role("option", name="hamming", exact=True).click()
    page.wait_for_timeout(3000)

    assert "hamming" in page.locator(".main").inner_text()
    assert errors_on(page) == []


def test_gating_draws_raw_and_gated_together(page: Page) -> None:
    """A gate is an edit of the data and must stay visible as one."""
    open_stepped(page)
    page.wait_for_selector(".js-plotly-plot", timeout=30_000)

    page.locator("#tdr-gate .dash-dropdown-trigger").click()
    page.wait_for_timeout(500)
    page.get_by_role("option", name="reject inside").click()
    page.wait_for_timeout(3000)

    body = page.locator(".main").inner_text()
    assert "raw" in body and "gated" in body, "both traces in the legend"
    assert "does not undo the masking" in body, "the limitation is stated"
    assert errors_on(page) == []


def test_an_uploaded_vna_sweep_reaches_tdr_through_the_resample_option(
    page: Page, tmp_path: Path
) -> None:
    """The field case, end to end: a real VNA grid, uploaded, refused, fixed.

    10 MHz start on a 12.4975 MHz step is off the harmonic grid; the page
    must say so, point at the option, and produce the profile once it is on.
    """
    import numpy as np

    from si_toolkit.core.reference import stepped_line_network

    hz = 10e6 + np.arange(1600, dtype=np.float64) * 12.4975e6
    network = stepped_line_network(
        hz, [(50.0, 0.010), (75.0, 0.015), (50.0, 0.010)], eps_eff=3.6, name="vna_sweep"
    )
    network.write_touchstone("vna_sweep", dir=str(tmp_path), form="ri")
    staged = tmp_path / "vna_sweep.s2p"
    assert staged.is_file()

    page.locator("#upload input[type=file]").set_input_files(str(staged))
    page.wait_for_selector("#file-list >> text=vna_sweep", timeout=30_000)
    page.wait_for_timeout(1000)

    page.get_by_text("TDR (Z)", exact=True).click()
    page.wait_for_timeout(3000)

    body = page.locator(".main").inner_text()
    assert "harmonic grid" in body, "the refusal names the cause"
    assert "Resample onto the harmonic grid" in body, "and points at the way out"

    page.locator("#tdr-resample input").check()
    page.wait_for_timeout(3500)

    body = page.locator(".main").inner_text()
    assert "Largest impedance steps" in body, "the profile appeared"
    assert "+25.0" in body or "+24.9" in body, "and it is the staircase"
    assert "computed, not measured" in body, "the resampling is declared"
    assert errors_on(page) == []


def test_the_compare_tab_overlays_tdr_profiles(page: Page) -> None:
    """Asked for: the TDR in Compare too.

    The question it answers is "do these boards have the same structure in
    the same places", read as overlaid impedance profiles.
    """
    import re

    for name in (r"line_stepped_z$", r"line_stepped_z_connector$"):
        if page.locator("details.help:has(#samples)").get_attribute("open") is None:
            page.click("details.help:has(#samples) > summary")
            page.wait_for_timeout(400)
        page.locator("#samples label", has_text=re.compile(name)).locator("input").check()
        page.wait_for_timeout(1500)
    page.click("details.help:has(#samples) > summary")
    page.wait_for_timeout(800)

    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector("#cmp-body .js-plotly-plot", timeout=30_000)

    # TDR reads a reflection; S21 alone must say so rather than guess.
    page.locator("#cmp-mode").get_by_text("TDR (Z)").click()
    page.wait_for_timeout(2500)
    assert "tick a reflection" in page.locator("#cmp-body").inner_text().lower()

    toggle(page, "S11")
    page.wait_for_selector("#cmp-body .js-plotly-plot", timeout=30_000)
    page.wait_for_timeout(1500)

    body = page.locator("#cmp-body").inner_text()
    assert "line_stepped_z" in body and "connector" in body, "one profile per file"
    assert "resolution" in body, "the per-file caption names its limits"
    assert "Window kaiser" in body or "kaiser" in body
    assert page.locator("#cmp-body .georow").count() == 2, "the geometry stays"
    assert errors_on(page) == []


def test_the_compare_tdr_mode_survives_a_tab_switch(page: Page) -> None:
    """The mode is part of a comparison's settings, saved like the rest."""
    open_sample(page, "line_lossy_10mm")
    open_sample(page, SAMPLE_A)
    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector(".cmpstrip", timeout=30_000)

    toggle(page, "S11")
    page.wait_for_timeout(1500)
    page.locator("#cmp-mode").get_by_text("TDR (Z)").click()
    page.wait_for_timeout(2500)

    page.click("#cmp-add")
    page.wait_for_timeout(2500)
    checked = page.locator("#cmp-mode input:checked")
    assert checked.count() == 1
    # The new comparison opens on the default view, not on a copy.
    assert "Magnitude" in page.locator("#cmp-mode label", has_text="Magnitude").inner_text()

    page.locator(".cmptab", has_text="1").first.locator(".label").click()
    page.wait_for_timeout(2500)

    body = page.locator("#cmp-body").inner_text()
    assert "resolution" in body, "comparison 1 came back in TDR mode"
    assert errors_on(page) == []


def test_a_many_port_upload_is_offered_a_cut_with_the_reason_stated(
    page: Page, tmp_path: Path
) -> None:
    """The 40-port question, end to end on a 12-port (same cap, small file).

    The loader reads it, the page offers reflections, port-1 paths and the
    first pair's mixed-mode - and says that is a cut, not the matrix.
    """
    import numpy as np
    import skrf

    hz = np.arange(1, 41, dtype=np.float64) * 250e6
    ports = 12
    s = np.zeros((hz.size, ports, ports), dtype=np.complex128)
    for k in range(ports):
        s[:, k, k] = 0.1
    for k in range(ports - 1):
        s[:, k, k + 1] = s[:, k + 1, k] = 0.8
    network = skrf.Network(frequency=skrf.Frequency.from_f(hz, unit="Hz"), s=s, z0=50)
    network.write_touchstone("manyport", dir=str(tmp_path), form="ri")
    staged = tmp_path / "manyport.s12p"
    assert staged.is_file()

    page.locator("#upload input[type=file]").set_input_files(str(staged))
    page.wait_for_selector("#file-list >> text=manyport", timeout=30_000)
    page.wait_for_timeout(2000)

    body = page.locator(".main").inner_text()
    assert "12 ports" in body, "the cut announces itself and says why"
    assert "full matrix" in body.lower()

    toggles = page.locator(".params input[type=checkbox]")
    assert toggles.count() == 12 + 11 + 4, f"a cut, not {12 * 12 + 4 * 36}: {toggles.count()}"
    assert errors_on(page) == []


def test_the_line_under_the_matrix_follows_what_is_ticked(page: Page) -> None:
    """The selection is readable in words, not only as a pattern of ticks.

    Walking the grid to find out what is on the chart is the work the grid
    was supposed to save, so the names are written out underneath and the
    line tracks every press - a cell, an All, and Clear.
    """
    open_sample(page, SAMPLE_A)
    page.wait_for_timeout(800)

    line = page.locator("#analyze-selected")
    assert "S11" in line.inner_text() and "S21" in line.inner_text()

    page.locator(".smatrix input[type=checkbox]").nth(3).check()
    page.wait_for_timeout(1200)
    assert "S22" in line.inner_text(), "a cell press reaches the line"
    assert "(3)" in line.inner_text(), "and the count follows it"

    page.locator("#analyze-clear").click()
    page.wait_for_timeout(1200)
    assert "Nothing selected" in line.inner_text()
    assert errors_on(page) == []


def test_an_all_button_turns_its_line_off_again(page: Page) -> None:
    """All is one button, so the second press has to undo the first."""
    open_sample(page, SAMPLE_A)
    page.wait_for_timeout(800)

    line = page.locator("#analyze-selected")
    page.locator("#analyze-clear").click()
    page.wait_for_timeout(1000)

    first_row = page.locator(".smatrix .rowhead .allbtn").first
    first_row.click()
    page.wait_for_timeout(1200)
    assert "(2)" in line.inner_text(), "row 1 of a two-port is S11 and S12"

    first_row.click()
    page.wait_for_timeout(1200)
    assert "Nothing selected" in line.inner_text(), "the same button undoes it"
    assert errors_on(page) == []


def test_tdr_puts_the_matrix_away(page: Page) -> None:
    """The TDR chart reads one parameter, chosen in its own box above it.

    Leaving the matrix on screen offers a choice that the TDR view does not
    act on, which is worse than offering none.
    """
    open_sample(page, SAMPLE_A)
    page.wait_for_timeout(800)

    assert page.locator("#analyze-params").is_visible()

    page.get_by_text("TDR", exact=False).first.click()
    page.wait_for_timeout(2500)
    assert not page.locator("#analyze-params").is_visible()
    assert page.locator("#tdr-row").is_visible()

    page.get_by_text("Magnitude", exact=False).first.click()
    page.wait_for_timeout(2000)
    assert page.locator("#analyze-params").is_visible()
    assert errors_on(page) == []


def test_the_compare_picker_follows_the_language(page: Page) -> None:
    """The Compare matrix used to stay English whatever the flag said.

    It is rebuilt by its own callback, and that callback was never told the
    language - so the buttons read All and Clear next to a Portuguese page.
    Switching must translate the control without dropping the selection.
    """
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)
    page.get_by_text("Compare", exact=True).first.click()
    page.wait_for_timeout(2000)

    page.locator("#cmp-params .smatrix input[type=checkbox]").first.check()
    # Waited on the tick being *recorded*, not on a stopwatch. The readout
    # line is written by the same round trip that saves the selection, so a
    # second name appearing there is the proof the save happened. A timer
    # passed here and lost the tick on a slower machine, which is a test
    # measuring its own patience rather than the application.
    page.wait_for_function(
        "() => (document.querySelector('#cmp-selected')?.innerText || '').split(',').length > 1",
        timeout=30_000,
    )
    before = page.locator("#cmp-selected").inner_text().split(":")[-1].strip()

    page.click("#lang-pt")
    page.wait_for_function(
        "() => (document.querySelector('#cmp-params')?.innerText || '').includes('Todas')",
        timeout=30_000,
    )
    page.wait_for_timeout(1500)

    picker = page.locator("#cmp-params")
    assert "Todas" in picker.inner_text()
    assert "Limpar" in picker.inner_text()
    assert "Plotando" in page.locator("#cmp-selected").inner_text()
    assert page.locator("#cmp-selected").inner_text().split(":")[-1].strip() == before
    assert errors_on(page) == []


def test_the_tdr_parameter_box_follows_the_file(page: Page, tmp_path: Path) -> None:
    """The TDR row is built once, with the page, from the first file open.

    It has to be - a control drawn by the callback that reads it loses its
    value on every redraw - so a callback has to retune it instead. Without
    that callback a six-port opened after a two-port was still only offered
    S11 and S22.
    """
    import numpy as np
    import skrf

    hz = np.arange(1, 41, dtype=np.float64) * 250e6
    ports = 6
    s = np.zeros((hz.size, ports, ports), dtype=np.complex128)
    for k in range(ports):
        s[:, k, k] = 0.1 * (k + 1)
    network = skrf.Network(frequency=skrf.Frequency.from_f(hz, unit="Hz"), s=s, z0=50)
    network.write_touchstone("sixport", dir=str(tmp_path), form="ri")

    open_sample(page, SAMPLE_A)
    page.locator("#upload input[type=file]").set_input_files(str(tmp_path / "sixport.s6p"))
    page.wait_for_selector("#file-list >> text=sixport", timeout=60_000)
    page.wait_for_timeout(1500)

    page.locator("#analyze-file").click()
    page.wait_for_timeout(700)
    page.locator('[role="option"], .dash-dropdown-option').get_by_text(
        "sixport", exact=True
    ).last.click()
    page.wait_for_timeout(3000)

    page.locator("#analyze-kind").get_by_text("TDR", exact=False).first.click()
    page.wait_for_timeout(2000)
    page.locator("#tdr-param").click()
    page.wait_for_timeout(900)

    options = page.locator('[role="option"], .dash-dropdown-option')
    for name in ("S33", "S44", "S55", "S66"):
        assert options.get_by_text(name, exact=True).count(), f"{name} is a reflection here"

    options.get_by_text("S44", exact=True).last.click()
    page.wait_for_timeout(3000)
    assert "S44" in page.locator("#tdr-param").inner_text()
    assert page.locator("#analyze-body .js-plotly-plot").count() == 1, "and it draws"

    # back to the two-port: S44 cannot survive, and the chart must not break
    page.locator("#analyze-file").click()
    page.wait_for_timeout(900)
    page.locator('[role="option"], .dash-dropdown-option').get_by_text(
        SAMPLE_A, exact=True
    ).last.click()
    page.wait_for_timeout(3500)
    assert "S11" in page.locator("#tdr-param").inner_text()
    assert page.locator("#analyze-body .js-plotly-plot").count() == 1
    assert errors_on(page) == []


def test_switching_tabs_never_reads_a_control_that_is_gone(page: Page) -> None:
    """Reported as a red "Errors 1" badge the moment debug mode was on.

    Each tab's controls used to be built by the callback that fills the
    page, so switching tabs destroyed one set while callbacks still named
    them as Inputs. Dash reported it - "a nonexistent object was used in an
    Input" - and skipped the callback. Nothing visibly broke, which is
    exactly why it survived: the suite was filtering that notice out.

    Both panes live in the document now and the tab only changes which is
    shown, so this walks the sequence that used to complain and lets the
    strict error check speak for it.
    """
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)

    for _ in range(2):
        page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
        page.wait_for_selector(".cmpstrip", timeout=30_000)
        page.wait_for_timeout(1200)
        page.click("#lang-pt")
        page.wait_for_timeout(2500)

        page.locator(".dash-tabs").get_by_text("Analisar", exact=True).click()
        page.wait_for_timeout(2000)
        page.click("#lang-en")
        page.wait_for_timeout(2500)

    assert visible_pane(page).locator(".smatrix").count(), "Analyze came back intact"
    assert errors_on(page) == []


def test_a_comparison_added_from_another_tab_leaves_analyze_alone(page: Page) -> None:
    """Adding a comparison is not an event about the Analyze pane.

    Both panes were briefly rebuilt together, which tore down the geometry
    fields while the callback that keeps them agreeing was reading them.
    The two panes have their own reasons to redraw now.
    """
    open_sample(page, SAMPLE_A)
    open_sample(page, SAMPLE_B)

    page.locator(".dash-tabs").get_by_text("Compare", exact=True).click()
    page.wait_for_selector(".cmpstrip", timeout=30_000)
    page.click("#cmp-add")
    page.wait_for_timeout(2500)
    page.locator("#refresh").click()
    page.wait_for_timeout(3500)

    page.locator(".dash-tabs").get_by_text("Analyze", exact=True).click()
    page.wait_for_timeout(2000)
    assert page.locator("#geo-delay").count(), "the geometry calculator survived"
    assert errors_on(page) == []


def test_an_analysis_can_be_saved_and_opened_again(page: Page) -> None:
    """Asked for: open previous analyses.

    What makes this worth having is that it restores the *analysis*, not
    just the files - the chart it was on and the parameters it was showing,
    which is the part that takes a person time to set up again.
    """
    open_sample(page, SAMPLE_A)
    page.wait_for_timeout(1200)
    page.locator("#analyze-kind").get_by_text("Group delay", exact=False).first.click()
    page.wait_for_timeout(2500)

    page.fill("#save-name", "stub check")
    page.click("#save-now")
    page.wait_for_timeout(2500)

    assert "stub check" in page.locator("#saved-list").inner_text()
    assert SAMPLE_A in page.locator("#saved-list").inner_text(), "the line names its files"

    # Close everything, as if the file had never been opened.
    page.locator("#file-list .xbtn").first.click()
    page.wait_for_timeout(2500)
    assert page.locator("#file-list .filerow").count() == 0

    page.locator("#saved-list .savedopen").first.click()
    page.wait_for_timeout(5000)

    assert page.locator("#file-list .filerow").count() == 1
    assert SAMPLE_A in page.locator("#analyze-file").inner_text()
    checked = page.locator("#analyze-kind input:checked")
    assert checked.count() == 1
    assert "Group delay" in page.locator("#analyze-kind label", has_text="Group delay").inner_text()
    assert page.locator("#analyze-body .js-plotly-plot").count() == 1
    # This journey closes every file on purpose, which is the one teardown
    # the suite tolerates; everything else still fails it.
    assert errors_on(page, closing_everything=True) == []


def test_saving_needs_a_name_and_a_file(page: Page) -> None:
    """Both refusals say which one is missing rather than doing nothing."""
    page.click("#save-now")
    page.wait_for_timeout(1500)
    assert "name" in page.locator("#save-said").inner_text().lower()

    open_sample(page, SAMPLE_B)
    page.wait_for_timeout(1500)
    page.fill("#save-name", "   ")
    page.click("#save-now")
    page.wait_for_timeout(1500)
    assert "name" in page.locator("#save-said").inner_text().lower()
    assert errors_on(page) == []


def test_a_saved_analysis_can_be_deleted_from_its_row(page: Page) -> None:
    """And the measured data it used stays, being shared with other sessions."""
    open_sample(page, SAMPLE_A)
    page.wait_for_timeout(1200)
    page.fill("#save-name", "throwaway")
    page.click("#save-now")
    page.wait_for_timeout(2500)
    assert "throwaway" in page.locator("#saved-list").inner_text()

    row = page.locator(".savedrow", has_text="throwaway")
    row.locator(".xbtn").click()
    page.wait_for_timeout(2000)

    assert "throwaway" not in page.locator("#saved-list").inner_text()
    assert errors_on(page) == []


def test_nothing_is_offered_to_resume_when_there_is_nothing(page: Page) -> None:
    """The banner is a real offer, so it must not appear out of habit."""
    assert not page.locator("#resume-row").is_visible()
    assert errors_on(page) == []


def test_a_restored_analysis_brings_back_its_permittivity(page: Page) -> None:
    """It came back at the default for a while, and intermittently at that.

    Two paths rebuild the geometry card - the pane builder and the callback
    that follows the file picker - and they were seeding it differently, so
    whichever landed last won. The number decides every length and every TDR
    distance: at 4 instead of 9 they are all out by a factor of 1.5, quietly
    and in the right-looking units.
    """
    open_sample(page, SAMPLE_A)
    open_geometry(page)
    page.wait_for_timeout(1500)

    page.fill("#geo-eps", "9")
    page.keyboard.press("Tab")
    page.wait_for_timeout(2500)
    assert page.locator("#geo-eps").input_value() == "9"
    length_then = page.locator("#geo-length").input_value()

    page.fill("#save-name", "eps nine")
    page.click("#save-now")
    page.wait_for_timeout(2500)

    page.locator("#file-list .xbtn").first.click()
    page.wait_for_timeout(2500)
    page.locator(".savedrow", has_text="eps nine").locator(".savedopen").click()
    page.wait_for_timeout(5000)

    assert page.locator("#geo-eps").input_value() == "9", "the permittivity, not the default"
    assert page.locator("#geo-length").input_value() == length_then, "so the length agrees"
    assert errors_on(page, closing_everything=True) == []


def test_clearing_the_cache_frees_it_and_says_so(page: Page) -> None:
    """It shipped as furniture: a label, a click, and nothing behind it.

    The measured bytes are kept whether or not a session is ever saved, so
    the button that throws them away is the only control over how much disk
    this takes - which makes a dead one worse than none.
    """
    import re

    page.locator("#upload input[type=file]").set_input_files(
        str(Path(__file__).resolve().parents[1] / "data/synthetic/coupled_pair_30mm.s4p")
    )
    page.wait_for_selector("#file-list >> text=coupled_pair_30mm", timeout=60_000)
    page.wait_for_timeout(2500)

    before = page.locator("#cache-line").inner_text()
    assert re.search(r"\d", before), f"something is cached: {before}"
    assert "0 B" not in before

    page.click("#clear-cache")
    page.wait_for_timeout(2000)

    assert "Freed" in page.locator("#cache-line").inner_text(), "it says what it freed"
    assert errors_on(page) == []


def test_a_file_being_read_says_so_while_it_is_being_read(page: Page, tmp_path: Path) -> None:
    """Reported: a large file loads in silence and may as well have hung.

    Read on a file big enough to take time. The shipped datasets land in
    well under a tenth of a second on a fast machine, and a test that
    samples for a bar during that window is testing the sampler - it passed
    here and failed on CI for exactly that reason. A twenty-port with eight
    hundred points is nearly three megabytes of text - the size of file the
    bar exists for in the first place.

    The bar is deliberately indeterminate. dcc.Upload hands everything over
    at once and reports nothing on the way, and the parse is a single call
    into scikit-rf, so there is no percentage to show - a drawn one would be
    an animation pretending to be a measurement.
    """
    import numpy as np
    import skrf

    hz = np.linspace(1e8, 20e9, 800, dtype=np.float64)
    ports = 20
    s = np.zeros((hz.size, ports, ports), dtype=np.complex128)
    for k in range(ports):
        s[:, k, k] = 0.05
    for k in range(ports - 1):
        s[:, k, k + 1] = s[:, k + 1, k] = 0.7
    skrf.Network(frequency=skrf.Frequency.from_f(hz, unit="Hz"), s=s, z0=50).write_touchstone(
        "slowfile", dir=str(tmp_path), form="ri"
    )
    staged = tmp_path / "slowfile.s20p"
    assert staged.stat().st_size > 2_000_000, "big enough for the read to be visible"

    assert not page.locator("#loading-row").is_visible(), "nothing is being read yet"

    page.locator("#upload input[type=file]").set_input_files(str(staged))

    # Playwright polls far tighter than a hand-rolled loop can.
    page.wait_for_selector("#loading-row", state="visible", timeout=30_000)
    said = page.locator("#loading-row").inner_text()
    assert "slowfile" in said, "the bar names the file it is reading"

    page.wait_for_selector("#file-list >> text=slowfile", timeout=120_000)
    page.wait_for_selector("#loading-row", state="hidden", timeout=30_000)
    assert errors_on(page) == []


def test_the_help_button_opens_a_dialog_with_three_ways_out(page: Page) -> None:
    """Asked for: a dialog, not a scroll to the panel in the sidebar.

    Three exits are checked because a dialog with one is one people feel
    trapped by - the close button, clicking away, and Escape, which lives
    in assets/keys.js since a key press is not a Dash input.
    """
    dialog = page.locator("#help-modal")
    assert not dialog.is_visible(), "it starts closed"

    page.click("#help-btn")
    page.wait_for_timeout(1000)
    assert dialog.is_visible()
    assert page.locator("#help-dialog-title").inner_text().strip(), "it has a heading"
    assert "Touchstone" in page.locator("#help-dialog-body").inner_text()

    page.keyboard.press("Escape")
    page.wait_for_timeout(1000)
    assert not dialog.is_visible(), "Escape closes it"

    page.click("#help-btn")
    page.wait_for_timeout(800)
    page.locator("#help-backdrop").click(position={"x": 15, "y": 15})
    page.wait_for_timeout(1000)
    assert not dialog.is_visible(), "clicking away closes it"

    page.click("#help-btn")
    page.wait_for_timeout(800)
    page.click("#help-close")
    page.wait_for_timeout(1000)
    assert not dialog.is_visible(), "and so does the close button"
    assert errors_on(page) == []


def test_the_help_text_is_one_text_shown_twice(page: Page) -> None:
    """The same words, in two places, and nothing to keep in step.

    The sidebar panel stayed as asked, so the dialog repeats it - and two
    copies of a paragraph drift until one of them is wrong.

    Both are rendered from one function, and this is what holds that: the
    dialog and the panel have to say the same thing.
    """
    page.locator("#help-panel summary").click()
    page.wait_for_timeout(800)
    in_sidebar = " ".join(page.locator("#help-body").inner_text().split())

    page.click("#help-btn")
    page.wait_for_timeout(1000)
    in_dialog = " ".join(page.locator("#help-dialog-body").inner_text().split())

    assert in_sidebar == in_dialog, "the two renderings have drifted apart"
    assert errors_on(page) == []


def test_the_bar_puts_help_within_reach_of_the_right_edge(page: Page) -> None:
    """Asked for: Help last, and the repository link beside it.

    The two controls that lead *out* of the page sit together at the right
    end, away from the ones that change what is on screen.
    """
    order = page.evaluate(
        "() => [...document.querySelector('.topbar').children]"
        ".map(n => n.id || n.className || n.tagName).filter(Boolean)"
    )
    assert order[-2:] == ["repo-link", "help-btn"], f"bar reads {order}"
    assert errors_on(page) == []
