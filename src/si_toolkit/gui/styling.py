"""The page's own CSS, and the two flags Windows refuses to draw.

Why there are flags in here at all
----------------------------------
The language buttons were written with the correct emoji - U+1F1FA U+1F1F8
and U+1F1E7 U+1F1F7, the regional indicator pairs that mean 🇺🇸 and 🇧🇷. On
macOS, Linux and Android those render as flags. Windows ships no flag glyphs
in Segoe UI Emoji at all, by a deliberate decision at Microsoft, and falls
back to drawing the two letters: "US" and "BR". No choice of emoji fixes
that, because there is no flag character Windows will draw.

So the flags are SVG, inlined as data URIs and painted onto the buttons by
CSS. The buttons themselves stay ordinary ``st.button`` widgets: the styling
is a layer over the top, which keeps every one of them clickable from the
headless tests and leaves the page working, if plainer, should a future
Streamlit release rename the class this hooks onto.

How the hooks work
------------------
Streamlit stamps a ``st-key-<key>`` class onto the container of any widget
given a ``key``, which is a supported way to address one specific widget from
CSS. Everything else here is addressed by ``data-testid``, which is less
stable; each such rule is cosmetic only, so losing one costs appearance and
never function.
"""

from __future__ import annotations

__all__ = ["BRAZIL_FLAG_SVG", "PAGE_CSS", "USA_FLAG_SVG", "flag_button_css"]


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


#: Thirteen stripes and a canton. Simplified - the stars are dots, because at
#: the size this is drawn no amount of geometry would survive anyway.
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

#: Green field, yellow rhombus, blue globe. The banda and the stars are left
#: out for the same reason the stars above are dots.
BRAZIL_FLAG_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 14">
  <rect width="20" height="14" fill="#009b3a"/>
  <path d="M10 1.4 L18.6 7 L10 12.6 L1.4 7 Z" fill="#ffdf00"/>
  <circle cx="10" cy="7" r="3.1" fill="#002776"/>
  <path d="M7.1 5.9 A6 6 0 0 1 12.9 5.6 L12.5 6.6 A5 5 0 0 0 7.3 6.8 Z"
        fill="#ffffff"/>
</svg>
"""


def flag_button_css(key: str, svg: str) -> str:
    """Return the CSS that paints one flag over one button.

    The label is hidden rather than removed: the button keeps its accessible
    text, so a screen reader and the headless tests both still find "🇧🇷"
    where they expect it, while the eye gets a flag.
    """
    return f"""
    .st-key-{key} button {{
        background-image: url("{_data_uri(svg)}");
        background-size: 1.45rem auto;
        background-repeat: no-repeat;
        background-position: center;
        min-height: 2.3rem;
        padding: 0;
    }}
    .st-key-{key} button p,
    .st-key-{key} button div[data-testid="stMarkdownContainer"] {{
        opacity: 0;
        font-size: 0.1rem;
    }}
    """


PAGE_CSS = f"""
<style>
/* ------------------------------------------------ the top of the page */

/* The Deploy button is Streamlit Cloud's, not this application's, and it
   occupies the corner the user wants Refresh and the flags to sit in. */
[data-testid="stAppDeployButton"] {{ display: none; }}

/* Pull the first row up into the space Deploy was holding, so Refresh and
   the flags sit level with the toolbar rather than below it. */
[data-testid="stMainBlockContainer"] {{ padding-top: 2.2rem; }}

{flag_button_css("language_en", USA_FLAG_SVG)}
{flag_button_css("language_pt", BRAZIL_FLAG_SVG)}

/* ----------------------------------------------------- the sidebar */

/* One list of loaded files, not two. The uploader keeps its label and its
   drop zone - it must stay usable at all times - but its own copy of the
   names it is holding is hidden, because the list underneath says the same
   thing and also says how many ports and over what span.

   Written as "everything after the drop zone" rather than against a test id
   for the file rows, because this version of Streamlit does not give those
   rows one. The drop zone is the subject of the selector and so can never
   itself be hidden, and the label precedes it; if a future version moves the
   rows elsewhere this rule matches nothing and the only cost is seeing the
   names twice again. */
[data-testid="stSidebar"]
    [data-testid="stFileUploader"]
    [data-testid="stFileUploaderDropzone"]
    ~ * {{
    display: none;
}}

/* A compact file list: smaller type, tighter rows, so eight files can be
   read without scrolling. */
[data-testid="stSidebar"] [data-testid="stDataFrame"] {{ font-size: 0.74rem; }}
[data-testid="stSidebar"] [data-testid="stElementContainer"] {{
    margin-bottom: 0.15rem;
}}
[data-testid="stSidebar"] [data-testid="stExpander"] summary p {{
    font-size: 0.82rem;
}}

/* ------------------------------------------- the parameter checkboxes */

/* Reflection and transmission sit on one row; this closes the gap between
   the columns so S11 S22 S21 S12 read as one group rather than four. */
div[class*="st-key-siparams_"] [data-testid="stHorizontalBlock"] {{ gap: 0.2rem; }}
div[class*="st-key-siparams_"] [data-testid="stCheckbox"] {{ margin-bottom: -0.35rem; }}
div[class*="st-key-siparams_"] [data-testid="stCheckbox"] label {{ gap: 0.25rem; }}

/* ------------------------------------------------ the comparison tabs */

/* The "+" that opens another comparison is a button made to sit on the tab
   strip, so it reads as the new-tab control of a browser rather than as a
   form button that happens to be nearby. */
.st-key-set_add button {{
    min-height: 1.9rem;
    padding: 0 0.6rem;
    border: none;
    background: transparent;
    font-size: 1.15rem;
    line-height: 1;
}}
.st-key-set_add button:hover {{ background: rgba(128, 128, 128, 0.16); }}

/* The close control on each comparison. Small, quiet, and to the right. */
div[class*="st-key-set_close_"] button {{
    min-height: 1.6rem;
    padding: 0 0.45rem;
    border: none;
    background: transparent;
    color: rgba(128, 128, 128, 0.9);
}}
div[class*="st-key-set_close_"] button:hover {{
    background: rgba(200, 60, 60, 0.18);
    color: inherit;
}}
</style>
"""
