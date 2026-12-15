"""Tests for the text catalogue.

The interesting failures here are not mistranslations, which no test can
catch, but structural ones: a key that exists in one language and not the
other, or a placeholder renamed in the translation so that the sentence raises
``KeyError`` the first time a Portuguese user reaches it. Those are caught by
walking the catalogue rather than by listing cases, so a key added later is
covered without anyone remembering to add a test for it.
"""

from __future__ import annotations

import string

import pytest

from si_toolkit.i18n import _TEXT, DEFAULT_LANGUAGE, LANGUAGES, translate


def placeholders(template: str) -> set[str]:
    """Return the named fields a template substitutes."""
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


@pytest.mark.parametrize("key", sorted(_TEXT))
def test_every_key_exists_in_every_language(key: str) -> None:
    """A key present in one language and absent in another is a hole."""
    assert set(_TEXT[key]) == set(LANGUAGES), f"{key} is missing a language"


@pytest.mark.parametrize("key", sorted(_TEXT))
def test_every_key_has_text_in_every_language(key: str) -> None:
    """An empty string renders as a blank label, which reads as a bug."""
    for language, text in _TEXT[key].items():
        assert text.strip(), f"{key} is empty in {language}"


@pytest.mark.parametrize("key", sorted(_TEXT))
def test_translations_substitute_the_same_values(key: str) -> None:
    """A renamed placeholder raises only when a Portuguese user reaches it.

    Word order differs between the two languages, so the placeholders move
    around; what must not change is which ones the template asks for.
    """
    expected = placeholders(_TEXT[key][DEFAULT_LANGUAGE])
    for language, text in _TEXT[key].items():
        assert placeholders(text) == expected, f"{key} in {language} asks for different values"


@pytest.mark.parametrize("key", sorted(_TEXT))
def test_every_template_renders_in_every_language(key: str) -> None:
    """Formatting each template proves no stray brace survived editing."""
    values = dict.fromkeys(placeholders(_TEXT[key][DEFAULT_LANGUAGE]), "1")
    for language in LANGUAGES:
        assert translate(key, language, **values)


def test_an_unknown_key_returns_itself() -> None:
    """Better a visible key than a blank label with nothing to search for."""
    assert translate("no.such.key", "pt") == "no.such.key"


def test_translation_defaults_to_english() -> None:
    """The default language is the one the catalogue is written against."""
    assert translate("tab.analyze") == translate("tab.analyze", DEFAULT_LANGUAGE) == "Analyze"


def test_values_are_substituted() -> None:
    """A template with values renders them, in the order that language wants."""
    assert translate("obs.match.evidence", "en", reflected="14.8").startswith("14.8%")
    assert "14.8%" in translate("obs.match.evidence", "pt", reflected="14.8")


def test_a_template_without_values_is_returned_untouched() -> None:
    """Formatting is skipped when nothing is passed, so a brace cannot raise."""
    assert translate("app.conventions", "pt") == _TEXT["app.conventions"]["pt"]


@pytest.mark.parametrize(
    "key",
    [
        "control.group_delay",
        "summary.group_delay",
        "table.z0",
        "obs.reciprocity.evidence",
    ],
)
def test_engineering_vocabulary_is_not_translated(key: str) -> None:
    """The deliberate line: terms written in English in practice stay English.

    Translating "group delay" would make the interface harder to read for the
    people who use it, not easier, because that is not what it is called on a
    Portuguese-language datasheet either.
    """
    assert _TEXT[key]["pt"] == _TEXT[key]["en"]


def test_portuguese_actually_differs_where_it_should() -> None:
    """A guard against a catalogue that quietly ships English under both flags."""
    translated = [key for key in _TEXT if _TEXT[key]["pt"] != _TEXT[key]["en"]]

    assert len(translated) > 0.8 * len(_TEXT), "most of the catalogue should be translated"
