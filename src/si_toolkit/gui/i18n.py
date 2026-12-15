"""Interface text, re-exported for the page that renders it.

The catalogue itself lives in :mod:`si_toolkit.i18n`, one level up, because
the written reading of a device comes out of ``core`` and the headline table
out of ``report``, and neither may import from ``gui``. This module exists so
that the page keeps importing its text from beside itself.
"""

from __future__ import annotations

from si_toolkit.i18n import DEFAULT_LANGUAGE, LANGUAGES, Language, translate

__all__ = ["DEFAULT_LANGUAGE", "LANGUAGES", "Language", "translate"]
