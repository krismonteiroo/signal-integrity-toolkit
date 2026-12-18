"""The two flags, as pictures.

The language buttons were always written with the correct emoji - U+1F1FA
U+1F1F8 and U+1F1E7 U+1F1F7, the regional indicator pairs for the two flags.
On macOS, Linux and Android they render as flags. Windows ships no flag
glyphs in Segoe UI Emoji, by a deliberate decision at Microsoft, and draws
the two letters the pair is built from instead: "US" and "BR". No choice of
character fixes that, so the buttons carry an image.

Inline SVG rather than a file, so the page has no asset to lose and the
colours live in the source where they can be read.
"""

from __future__ import annotations

from si_toolkit.i18n import Language

__all__ = ["BRAZIL_FLAG_SVG", "GITHUB_MARK_SVG", "USA_FLAG_SVG", "flag_src", "mark_src"]


def _data_uri(svg: str) -> str:
    """Return an SVG as a CSS-safe data URI.

    Percent-encoded rather than base64 so the markup stays readable in the
    source, which matters more here than the handful of bytes saved.
    """
    compact = " ".join(svg.split())
    for character, replacement in (
        ("%", "%25"),
        ("#", "%23"),
        ("<", "%3C"),
        (">", "%3E"),
        ('"', "'"),
    ):
        compact = compact.replace(character, replacement)
    return f"data:image/svg+xml,{compact}"


USA_FLAG_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 26 14">
  <rect width="26" height="14" fill="#ffffff"/>
  <g fill="#b22234">
    <rect y="0" width="26" height="1.08"/>
    <rect y="2.15" width="26" height="1.08"/>
    <rect y="4.31" width="26" height="1.08"/>
    <rect y="6.46" width="26" height="1.08"/>
    <rect y="8.62" width="26" height="1.08"/>
    <rect y="10.77" width="26" height="1.08"/>
    <rect y="12.92" width="26" height="1.08"/>
  </g>
  <rect width="10.4" height="7.54" fill="#3c3b6e"/>
  <g fill="#ffffff">
    <circle cx="1.7" cy="1.3" r="0.45"/><circle cx="4.2" cy="1.3" r="0.45"/>
    <circle cx="6.7" cy="1.3" r="0.45"/><circle cx="9.2" cy="1.3" r="0.45"/>
    <circle cx="2.95" cy="2.6" r="0.45"/><circle cx="5.45" cy="2.6" r="0.45"/>
    <circle cx="7.95" cy="2.6" r="0.45"/>
    <circle cx="1.7" cy="3.9" r="0.45"/><circle cx="4.2" cy="3.9" r="0.45"/>
    <circle cx="6.7" cy="3.9" r="0.45"/><circle cx="9.2" cy="3.9" r="0.45"/>
    <circle cx="2.95" cy="5.2" r="0.45"/><circle cx="5.45" cy="5.2" r="0.45"/>
    <circle cx="7.95" cy="5.2" r="0.45"/>
    <circle cx="1.7" cy="6.5" r="0.45"/><circle cx="4.2" cy="6.5" r="0.45"/>
    <circle cx="6.7" cy="6.5" r="0.45"/><circle cx="9.2" cy="6.5" r="0.45"/>
  </g>
</svg>
"""

#: Green field, yellow rhombus, blue globe.
BRAZIL_FLAG_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 14">
  <rect width="20" height="14" fill="#009b3a"/>
  <path d="M10 1.4 L18.6 7 L10 12.6 L1.4 7 Z" fill="#ffdf00"/>
  <circle cx="10" cy="7" r="3.1" fill="#002776"/>
  <path d="M7.1 5.9 A6 6 0 0 1 12.9 5.6 L12.5 6.6 A5 5 0 0 0 7.3 6.8 Z"
        fill="#ffffff"/>
</svg>
"""


def flag_src(language: Language) -> str:
    """Return the data URI of the flag standing for one language."""
    return _data_uri(USA_FLAG_SVG if language == "en" else BRAZIL_FLAG_SVG)


#: The GitHub mark, drawn in one path. Used to link to the project's own
#: repository, which is what the mark is for; it inherits the bar's text
#: colour rather than carrying its own, so it sits with the other controls
#: instead of shouting over them.
GITHUB_MARK_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16"
     fill="%23ffffff">
  <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38
  0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01
  1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95
  0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27
  2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08
  2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54
  1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.012 8.012 0 0 0 16 8c0-4.42-3.58-8-8-8z"/>
</svg>
"""


def mark_src() -> str:
    """Return the GitHub mark as a data URI, for an image in the top bar."""
    return _data_uri(GITHUB_MARK_SVG)
