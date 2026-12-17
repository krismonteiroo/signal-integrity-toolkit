"""Saving an analysis, and getting it back.

The disk layer is exercised against a directory of its own - ``saved.home()``
reads ``SI_TOOLKIT_HOME`` - so none of this touches the real one.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from si_toolkit.errors import SIToolkitError
from si_toolkit.gui import saved, session


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point the store at a directory this test owns."""
    monkeypatch.setenv("SI_TOOLKIT_HOME", str(tmp_path / "home"))


def a_session(**over: Any) -> dict[str, Any]:
    """Return a payload with one file in it."""
    fields: dict[str, Any] = {
        "files": [
            {
                "key": "board#1a2b3c4d",
                "label": "board",
                "origin": "upload",
                "name": "board.s2p",
                "digest": "1a2b3c4d",
            }
        ],
        "language": "pt",
        "analyze": {"label": "board", "kind": "tdr", "params": ["S11"]},
        "saved_at": "2026-12-17T10:00:00",
    }
    fields.update(over)
    return session.capture(**fields)


# --------------------------------------------------------- the payload


def test_a_saved_analysis_carries_no_measured_data() -> None:
    """A forty-port file is three megabytes; a settings file is not.

    What the payload holds is a digest naming the bytes, which live in the
    content cache. Putting the data in here would make every saved analysis
    as heavy as the measurement it describes.
    """
    payload = a_session()

    text = str(payload)
    assert "1a2b3c4d" in text, "the digest is how the bytes are found again"
    assert payload["files"][0].get("data") is None
    assert len(text) < 1000, "a session is small enough to read"


def test_a_payload_from_another_format_is_refused_by_name() -> None:
    """Half-understanding a session restores the wrong thing onto the right page."""
    stale = a_session()
    stale["version"] = 99

    with pytest.raises(SIToolkitError, match="another version"):
        session.validate(stale)


def test_a_payload_with_no_files_is_not_an_analysis() -> None:
    with pytest.raises(SIToolkitError, match="no files"):
        session.validate(session.capture(files=[], language="en"))


def test_validate_fills_in_what_an_older_save_left_out() -> None:
    """Missing fields are defaults, not failures - only the version is strict."""
    thin = {"version": session.VERSION, "files": [{"key": "a", "label": "a"}]}

    settled = session.validate(thin)

    assert settled["language"] == "en"
    assert settled["comparisons"] == {}
    assert settled["analyze"] == {}


def test_the_summary_names_the_files_a_person_would_recognise() -> None:
    """A list of sessions is useless if every line says "analysis"."""
    payload = a_session(
        files=[
            {"key": "a", "label": "thru_1in"},
            {"key": "b", "label": "thru_2in"},
            {"key": "c", "label": "stub"},
        ],
        comparisons={"ids": ["1", "2"], "active": "1"},
    )

    line = session.describe(payload)

    assert "thru_1in" in line and "thru_2in" in line
    assert "+1" in line, "the third is counted rather than spelled out"
    assert "2 comparisons" in line


# ----------------------------------------------------------- the cache


def test_the_cache_keeps_bytes_under_their_digest(tmp_path: Path) -> None:
    """An upload has no path, so the digest is the only name it has."""
    saved.remember_file("abc123", "board.s2p", b"! touchstone\n1 2 3\n")

    assert saved.read_file("abc123") == b"! touchstone\n1 2 3\n"
    assert saved.read_file("nothinghere") is None


def test_the_same_file_twice_costs_one_copy() -> None:
    for _ in range(3):
        saved.remember_file("abc123", "board.s2p", b"x" * 1000)

    assert saved.cache_bytes() == 1000


def test_the_extension_survives_so_the_loader_still_sees_the_port_count() -> None:
    """A .s4p read back as .s2p is a different network, or no network."""
    saved.remember_file("deadbeef", "coupled.s4p", b"data")

    kept = list((saved.home() / "files").iterdir())

    assert [path.name for path in kept] == ["deadbeef.s4p"]


def test_the_cache_drops_its_oldest_when_it_outgrows_the_limit() -> None:
    """Bounded on purpose: a cache that only grows is a disk leak."""
    import time

    for index in range(4):
        saved.remember_file(f"d{index}", f"f{index}.s2p", b"y" * 400)
        time.sleep(0.01)

    saved._trim_cache(limit=1000)

    left = sorted(path.stem for path in (saved.home() / "files").iterdir())
    assert left == ["d2", "d3"], "the two most recently written survive"


def test_clearing_the_cache_reports_what_it_freed() -> None:
    saved.remember_file("one", "a.s2p", b"z" * 2048)

    assert saved.forget_cache() == 2048
    assert saved.cache_bytes() == 0


# -------------------------------------------------- named analyses


def test_an_analysis_can_be_saved_and_opened_by_name() -> None:
    slug = saved.write("Placa rev B", a_session())

    assert saved.open_saved(slug)["language"] == "pt"
    assert saved.open_saved(slug)["name"] == "Placa rev B"


def test_saving_the_same_name_twice_replaces_it() -> None:
    """Which is what a person means by saving again."""
    saved.write("run", a_session(language="en"))
    saved.write("run", a_session(language="pt"))

    assert len(saved.saved_list()) == 1
    assert saved.saved_list()[0].name == "run"


def test_a_name_with_awkward_characters_still_becomes_a_file() -> None:
    slug = saved.write('placa 50 Ω / rev "B"', a_session())

    assert saved.open_saved(slug)
    assert "/" not in slug and '"' not in slug


def test_opening_something_that_was_never_saved_says_so() -> None:
    with pytest.raises(SIToolkitError, match="could not be read"):
        saved.open_saved("ghost")


def test_the_list_is_newest_first_and_survives_a_corrupt_entry() -> None:
    """One unreadable file must not take the whole list with it."""
    saved.write("older", a_session(saved_at="2026-01-01T00:00:00"))
    saved.write("newer", a_session(saved_at="2026-12-01T00:00:00"))
    (saved.home() / "saved" / "broken.json").write_text("{not json", encoding="utf-8")

    names = [item.name for item in saved.saved_list()]

    assert names == ["newer", "older"]


def test_deleting_an_analysis_leaves_its_files_cached() -> None:
    """The bytes are shared with every other session that used them."""
    saved.remember_file("1a2b3c4d", "board.s2p", b"data")
    slug = saved.write("gone", a_session())

    saved.delete(slug)

    assert saved.saved_list() == []
    assert saved.read_file("1a2b3c4d") == b"data"


# --------------------------------------------- the unnamed session


def test_the_previous_session_survives_the_next_one_starting() -> None:
    """The whole point. Autosaving over it would make the offer a trap.

    The toolkit is opened precisely *because* the last session was not
    saved, so the first thing the new session does cannot be to overwrite
    it.
    """
    saved.autosave(a_session(language="pt"))

    saved.start_session()
    saved.autosave(a_session(language="en"))

    recovered = saved.previous()
    assert recovered is not None
    assert recovered["language"] == "pt", "the session that ended, not the one running"


def test_there_is_nothing_to_recover_on_a_first_ever_run() -> None:
    saved.start_session()

    assert saved.previous() is None


def test_the_autosave_is_not_offered_as_a_saved_analysis() -> None:
    """It is the recovery slot, not something a person named."""
    saved.autosave(a_session())
    saved.start_session()
    saved.autosave(a_session())

    assert saved.saved_list() == []


# ------------------------------------------- the round trip through the registry


def test_an_upload_comes_back_after_the_browser_is_long_gone() -> None:
    """The case the whole cache exists for.

    A dropzone upload has no path - the browser hands over bytes and never
    says where they live - so without the cache a restored session could
    only ever recover the shipped samples, which is not how the tool is
    used.
    """
    from si_toolkit.gui import registry

    registry.clear()
    data = (Path(__file__).resolve().parents[1] / "data/synthetic/line_lossy_10mm.s2p").read_bytes()
    key = registry.open_upload("board.s2p", data)
    entry = registry.source(key)
    assert entry is not None and entry.origin == "upload"

    # The session ends: the process forgets everything it had open.
    registry.clear()
    assert registry.outcome(key) is None

    back = registry.reopen(
        {"origin": "upload", "name": entry.name, "digest": entry.digest, "key": key}
    )

    assert back == key, "the same bytes produce the same key"
    assert registry.networks([back])[0].n_ports == 2


def test_a_shipped_dataset_comes_back_by_name_without_a_copy() -> None:
    """Samples ship with the repository, so caching them would be a duplicate."""
    from si_toolkit.gui import registry, state

    registry.clear()
    sample = next(path for path in state.sample_datasets() if path.stem == "line_ideal_10mm")
    key = registry.open_sample(sample)

    registry.clear()
    back = registry.reopen({"origin": "sample", "label": "line_ideal_10mm", "key": key})

    assert back == key
    assert saved.cache_bytes() == 0, "nothing was copied for a file already on disk"


def test_a_file_that_cannot_be_found_is_a_miss_not_a_crash() -> None:
    """Restoring says which files did not come back and opens the rest."""
    from si_toolkit.gui import registry

    assert registry.reopen({"origin": "upload", "name": "x.s2p", "digest": "deadbeef"}) is None
    assert registry.reopen({"origin": "sample", "label": "never_shipped"}) is None
