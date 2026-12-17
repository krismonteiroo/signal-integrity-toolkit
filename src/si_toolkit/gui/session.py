"""What a saved analysis is, as plain data.

A session is everything the page is showing that a person chose: which files
are open, what the Analyze tab is plotting over which band, the geometry
pins, the TDR settings, and every comparison tab. It is deliberately small
and deliberately JSON - the measured data itself is not in here, only a
digest naming it, because a forty-port file is three megabytes and belongs
in the content cache rather than in a settings file.

Nothing in this module touches the disk or Dash. It decides the *shape* of a
saved analysis and whether one that came back is still readable, which is the
part worth testing on its own.
"""

from __future__ import annotations

from typing import Any

from si_toolkit.errors import SIToolkitError

__all__ = [
    "VERSION",
    "capture",
    "describe",
    "validate",
]

#: Bumped when a payload written by an older build can no longer be read.
#: A saved analysis names the version it was written with and is refused
#: rather than half-understood, because a silently misread session restores
#: the wrong parameters onto the right-looking page.
VERSION = 1


def _as_list(value: Any) -> list[Any]:
    """Return a list whatever arrived, so a malformed field cannot crash."""
    if isinstance(value, list):
        return list(value)
    if value is None:
        return []
    return [value]


def capture(
    *,
    files: list[dict[str, Any]],
    language: str,
    analyze: dict[str, Any] | None = None,
    comparisons: dict[str, Any] | None = None,
    comparison_config: dict[str, Any] | None = None,
    chart: dict[str, Any] | None = None,
    eps_eff: float | None = None,
    saved_at: str = "",
) -> dict[str, Any]:
    """Return the payload for the state handed in.

    ``files`` carries one entry per open file: its registry key, the label
    shown, whether it came from the shipped datasets or from the dropzone,
    and the digest under which its bytes are cached. That digest is what
    makes an upload restorable at all - the browser never tells the server
    where an uploaded file lives, so there is no path to write down.
    """
    return {
        "version": VERSION,
        "saved_at": saved_at,
        "language": str(language or "en"),
        "files": [dict(item) for item in files],
        "analyze": dict(analyze or {}),
        "comparisons": dict(comparisons or {}),
        "comparison_config": dict(comparison_config or {}),
        "chart": dict(chart or {}),
        "eps_eff": float(eps_eff) if eps_eff else None,
    }


def validate(payload: Any) -> dict[str, Any]:
    """Return a payload normalised for use, or raise.

    Forgiving about missing fields and unforgiving about the version: a
    session written by a build that stored something different is refused by
    name rather than restored into a page that cannot mean the same thing.
    """
    if not isinstance(payload, dict):
        raise SIToolkitError("This is not a saved analysis.")

    version = payload.get("version")
    if version != VERSION:
        raise SIToolkitError(
            f"This analysis was saved by another version of the toolkit "
            f"(format {version!r}, this build reads {VERSION})."
        )

    files = [item for item in _as_list(payload.get("files")) if isinstance(item, dict)]
    if not files:
        raise SIToolkitError("This saved analysis has no files in it.")

    return {
        "version": VERSION,
        "saved_at": str(payload.get("saved_at") or ""),
        "language": str(payload.get("language") or "en"),
        "files": files,
        "analyze": dict(payload.get("analyze") or {}),
        "comparisons": dict(payload.get("comparisons") or {}),
        "comparison_config": dict(payload.get("comparison_config") or {}),
        "chart": dict(payload.get("chart") or {}),
        "eps_eff": payload.get("eps_eff"),
    }


def describe(payload: dict[str, Any]) -> str:
    """Return a one-line summary of a saved analysis, for the list.

    What a person recognises a session by is the files in it, so that is what
    the line says, with the rest counted rather than spelled out.
    """
    files = _as_list(payload.get("files"))
    labels = [str(item.get("label") or item.get("key") or "?") for item in files]
    if not labels:
        return "empty"
    shown = ", ".join(labels[:2])
    if len(labels) > 2:
        shown = f"{shown} +{len(labels) - 2}"
    tabs = len(_as_list((payload.get("comparisons") or {}).get("ids")))
    if tabs > 1:
        return f"{shown} · {tabs} comparisons"
    return shown
