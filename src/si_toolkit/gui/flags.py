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

__all__ = ["BRAZIL_FLAG_SVG", "USA_FLAG_SVG", "flag_src"]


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
