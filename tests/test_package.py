"""Smoke tests for the package itself."""

import si_toolkit


def test_version_is_exposed() -> None:
    assert isinstance(si_toolkit.__version__, str)
    assert si_toolkit.__version__.count(".") == 2
