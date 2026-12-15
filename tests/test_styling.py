"""Tests for the page's CSS and the two flags it draws.

CSS is the one part of the interface the headless tests cannot see. ``AppTest``
renders the element tree, not a browser, so a rule that silently matches
nothing looks exactly like a rule that works. Two of them did match nothing
when this was written - ``stFileUploaderFile`` and ``stAppViewBlockContainer``
are not test ids this version of Streamlit emits - and nothing failed.

So the check is made against the installed Streamlit itself: every hook the
stylesheet reaches for has to appear in the shipped front-end bundle. That
turns "this selector was right for the version I happened to have" into
something a dependency bump will fail on.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("streamlit", reason="needs the optional [gui] extra")

import streamlit

from si_toolkit.gui.styling import (
    BRAZIL_FLAG_SVG,
    PAGE_CSS,
    USA_FLAG_SVG,
    flag_button_css,
)

pytestmark = pytest.mark.gui


def streamlit_bundle() -> str:
    """Return the shipped front-end as one string, for substring checks."""
    static = Path(streamlit.__file__).parent / "static"
    chunks = [
        path.read_text(encoding="utf-8", errors="ignore")
        for path in static.rglob("*")
        if path.is_file() and path.suffix in {".js", ".html", ".css"}
    ]
    return "\n".join(chunks)


def referenced_test_ids() -> set[str]:
    """Return every ``data-testid`` the stylesheet addresses."""
    return set(re.findall(r'data-testid="([A-Za-z]+)"', PAGE_CSS))


def test_the_stylesheet_reaches_for_something() -> None:
    """A guard on the guard: an empty set would make the next test vacuous."""
    assert len(referenced_test_ids()) >= 5


def test_every_selector_exists_in_the_installed_streamlit() -> None:
    """A rule that matches nothing is invisible until somebody looks at the page.

    This is the test that would have caught both original mistakes, and the
    one that will fail when a Streamlit upgrade renames a hook rather than
    letting the layout quietly fall apart.
    """
    bundle = streamlit_bundle()

    missing = sorted(name for name in referenced_test_ids() if name not in bundle)

    assert not missing, f"the page styles elements Streamlit no longer emits: {missing}"


def test_the_widget_key_hook_is_still_supported() -> None:
    """The flags and the tab controls are addressed by their widget key."""
    assert "st-key-" in streamlit_bundle()


@pytest.mark.parametrize("key", ["language_en", "language_pt", "set_add"])
def test_each_keyed_control_is_styled(key: str) -> None:
    """Every control the page restyles must actually be named in the CSS."""
    assert f"st-key-{key}" in PAGE_CSS


def test_the_flags_are_images_rather_than_emoji() -> None:
    """The whole reason this module exists.

    Windows ships no flag glyphs, so it draws the regional indicator pair as
    the two letters it is built from: "US" and "BR". An image is the only
    thing that puts a flag on the screen there.
    """
    for key in ("language_en", "language_pt"):
        rule = PAGE_CSS[PAGE_CSS.index(f".st-key-{key} button {{") :]
        assert "data:image/svg+xml," in rule[:600]


@pytest.mark.parametrize("svg", [USA_FLAG_SVG, BRAZIL_FLAG_SVG])
def test_each_flag_is_well_formed_svg(svg: str) -> None:
    """A malformed data URI fails silently as a blank button."""
    from xml.etree import ElementTree

    root = ElementTree.fromstring(svg.strip())

    assert root.tag.endswith("svg")
    assert root.get("viewBox")


def test_the_data_uri_escapes_what_css_cannot_hold() -> None:
    """An unescaped ``#`` ends the URI and the flag never appears."""
    css = flag_button_css("probe", BRAZIL_FLAG_SVG)
    uri = css[css.index("data:image/svg+xml,") : css.index('")')]

    assert "#" not in uri, "a raw # truncates the data URI"
    assert '"' not in uri, "a raw double quote closes the url()"
    assert "%23009b3a" in uri, "the colours should survive escaping"


def test_the_deploy_button_is_hidden_rather_than_moved() -> None:
    """Asked for: Refresh and the flags in that corner, Deploy out of the way.

    There is no supported way to put a widget into Streamlit's own toolbar,
    so the page takes the corner by hiding what was in it.
    """
    assert '[data-testid="stAppDeployButton"]' in PAGE_CSS
    assert "display: none" in PAGE_CSS[PAGE_CSS.index("stAppDeployButton") :][:120]


def test_hiding_the_uploader_list_can_never_hide_the_dropzone() -> None:
    """The rule must fail safe: worst case it does nothing.

    This version of Streamlit gives the uploaded-file rows no test id of
    their own, so they are addressed as the siblings after the drop zone.
    Written that way the drop zone is the subject of the selector and cannot
    be the thing hidden, which keeps the way in working even if the rule
    stops matching.
    """
    rule = PAGE_CSS[PAGE_CSS.index("stFileUploaderDropzone") :][:200]

    assert "~ *" in rule, "the dropzone must be the anchor, not the target"
    assert not rule.lstrip().startswith('stFileUploaderDropzone"] {')
