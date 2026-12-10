"""Exception hierarchy for the toolkit.

Every error raised deliberately by this package derives from
:class:`SIToolkitError`, so an application embedding the toolkit can catch all
of them with a single ``except`` clause while still being able to distinguish
the specific failure modes.

The distinction that matters most to a user is between a *file* problem
(something is wrong with the Touchstone input) and an *analysis* problem
(the file is fine but the requested operation is not valid for it).
"""

from __future__ import annotations

__all__ = [
    "AnalysisError",
    "IncompatibleGridError",
    "MalformedTouchstoneError",
    "PortIndexError",
    "SIToolkitError",
    "TouchstoneError",
    "TouchstoneNotFoundError",
    "UnsupportedFormatError",
]


class SIToolkitError(Exception):
    """Base class for every error raised by the signal integrity toolkit."""


class TouchstoneError(SIToolkitError):
    """Base class for problems with a Touchstone input file."""


class TouchstoneNotFoundError(TouchstoneError):
    """The requested Touchstone file does not exist or is not a regular file."""


class UnsupportedFormatError(TouchstoneError):
    """The file name does not follow a Touchstone extension this toolkit reads.

    Raised before any parsing is attempted, based on the file extension alone.
    """


class MalformedTouchstoneError(TouchstoneError):
    """The file has a Touchstone extension but cannot be read as a valid network.

    This covers unparsable content, an empty frequency axis, non-finite
    S-parameter entries, and a port count that contradicts the file extension.
    """


class AnalysisError(SIToolkitError):
    """Base class for problems with an otherwise valid analysis request."""


class PortIndexError(AnalysisError):
    """A port index is outside the range available in the network.

    Port indices in the public API are one-based, matching the engineering
    notation ``S21`` rather than the zero-based NumPy indexing used internally.
    """


class IncompatibleGridError(AnalysisError):
    """Two networks cannot be compared because their frequency grids differ.

    Raised instead of silently resampling. Interpolation onto a common grid is
    available, but only when the caller asks for it explicitly.
    """
