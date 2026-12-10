"""Reading and validating Touchstone files.

Parsing is delegated to :mod:`skrf`, which implements the Touchstone format
correctly, including the detail that catches people out most often: in a
version 1.0 two-port file the data columns are ordered ``S11 S21 S12 S22``,
whereas for every other port count the entries are listed row by row. None of
that is reimplemented here.

What this module adds is the layer scikit-rf deliberately leaves to the
application. Its reader is permissive by design, and three of its behaviours
are silent enough to corrupt an analysis without anyone noticing. Each was
confirmed experimentally against scikit-rf 2.3.0 before the corresponding guard
was written:

Missing option line
    A file without the mandatory ``#`` option line still parses, but the
    frequency unit falls back to the scikit-rf default of GHz. A column reading
    ``1e9`` is then interpreted as 1e9 GHz, i.e. 1e18 Hz, and every subsequent
    result is wrong by nine orders of magnitude.

Header without data
    A file containing only comments and an option line parses into a network
    with zero frequency points instead of raising.

Non-monotonic frequencies
    Rows that do not increase in frequency are discarded during parsing. A
    two-row file comes back as a one-point network, and the warning is not
    observable from the caller.

Supported formats
-----------------
Touchstone version 1.0 files with an ``.sNp`` extension. Any port count
scikit-rf accepts is parsed; one-, two- and four-port files are covered by the
test suite and are what this toolkit claims support for. Touchstone version 2
(``.ts``) is rejected up front rather than half-supported.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import skrf

from si_toolkit.core.models import FrequencyGrid, NetworkFile
from si_toolkit.errors import (
    MalformedTouchstoneError,
    TouchstoneNotFoundError,
    UnsupportedFormatError,
)

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Iterable, Sequence

__all__ = ["TESTED_PORT_COUNTS", "load_network", "load_networks"]

#: A Touchstone version 1.0 extension: ``.s1p``, ``.s2p``, ``.s4p``, ...
_EXTENSION_PATTERN = re.compile(r"^\.s(?P<ports>\d+)p$", re.IGNORECASE)

#: Port counts whose round trip through the reader is covered by the test suite.
TESTED_PORT_COUNTS = frozenset({1, 2, 4})

#: Beyond two ports a Touchstone record is split over several lines, so the
#: dropped-record check cannot count records by counting lines.
_MAX_PORTS_FOR_RECORD_COUNTING = 2


def load_network(path: str | Path, *, label: str | None = None) -> NetworkFile:
    """Read one Touchstone file into a validated network.

    Parameters
    ----------
    path
        Path to a Touchstone version 1.0 file (``.s1p``, ``.s2p``, ``.s4p``, ...).
    label
        Short name for plots and reports. Defaults to the file stem.

    Returns
    -------
    NetworkFile
        The parsed network, with a frequency axis validated to be non-empty,
        finite, non-negative and strictly increasing, and an S-matrix validated
        to be finite.

    Raises
    ------
    TouchstoneNotFoundError
        If the path does not exist or is not a regular file.
    UnsupportedFormatError
        If the extension is not an ``.sNp`` Touchstone version 1.0 extension.
    MalformedTouchstoneError
        If the file has no option line, cannot be parsed, contains no frequency
        points, has frequencies the parser discarded, or holds non-finite or
        invalidly ordered values.
    """
    file_path = Path(path)
    n_ports = _validate_extension(file_path)
    _require_option_line(file_path)
    network = _parse(file_path)
    _validate_contents(file_path, network, n_ports)

    return NetworkFile(network=network, path=file_path, label=label or "")


def load_networks(
    paths: Iterable[str | Path], *, labels: Sequence[str] | None = None
) -> list[NetworkFile]:
    """Read several Touchstone files, preserving the order given.

    Parameters
    ----------
    paths
        Paths to Touchstone files.
    labels
        Optional labels, one per path. When omitted each network is labelled
        with its file stem.

    Returns
    -------
    list[NetworkFile]
        One validated network per input path.

    Raises
    ------
    ValueError
        If ``labels`` is given but its length does not match ``paths``.

    Notes
    -----
    Loading is eager and fails on the first invalid file, so a comparison never
    begins against a partially loaded set of networks.
    """
    path_list = [Path(p) for p in paths]
    if labels is not None and len(labels) != len(path_list):
        msg = f"got {len(labels)} label(s) for {len(path_list)} path(s); they must match"
        raise ValueError(msg)

    if labels is None:
        return [load_network(p) for p in path_list]
    return [load_network(p, label=label) for p, label in zip(path_list, labels, strict=True)]


def _validate_extension(path: Path) -> int:
    """Return the port count declared by the file extension.

    Raises
    ------
    TouchstoneNotFoundError
        If the path is missing or is not a regular file.
    UnsupportedFormatError
        If the extension is not of the form ``.sNp`` with at least one port.
    """
    if not path.exists():
        msg = f"Touchstone file not found: {path}"
        raise TouchstoneNotFoundError(msg)
    if not path.is_file():
        msg = f"not a regular file: {path}"
        raise TouchstoneNotFoundError(msg)

    match = _EXTENSION_PATTERN.match(path.suffix)
    if match is None:
        detail = (
            "Touchstone version 2 ('.ts') is not supported"
            if path.suffix.lower() == ".ts"
            else "expected a Touchstone version 1.0 extension such as .s1p, .s2p or .s4p"
        )
        msg = f"unsupported file extension '{path.suffix}' on {path.name}: {detail}"
        raise UnsupportedFormatError(msg)

    n_ports = int(match.group("ports"))
    if n_ports < 1:
        msg = f"file extension '{path.suffix}' on {path.name} declares {n_ports} ports"
        raise UnsupportedFormatError(msg)
    return n_ports


def _require_option_line(path: Path) -> None:
    """Reject a file that has no ``#`` option line.

    The option line is mandatory in the Touchstone specification because it
    declares the frequency unit, the parameter type, the number format and the
    reference impedance. scikit-rf tolerates its absence and falls back to GHz,
    which turns a file written in hertz into one reading 1e9 times too high.
    Failing loudly is the only safe response.

    Raises
    ------
    MalformedTouchstoneError
        If no line beginning with ``#`` is present, or the file cannot be read
        as text.
    """
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for raw_line in handle:
                if raw_line.lstrip().startswith("#"):
                    return
    except OSError as exc:
        msg = f"could not read {path.name}: {exc}"
        raise MalformedTouchstoneError(msg) from exc

    msg = (
        f"{path.name} has no '#' option line. It is mandatory in the Touchstone "
        f"specification and declares the frequency unit; without it the unit would "
        f"silently default to GHz and every frequency would be wrong."
    )
    raise MalformedTouchstoneError(msg)


def _parse(path: Path) -> skrf.Network:
    """Parse a Touchstone file, converting any parser failure into our own error.

    scikit-rf raises a variety of exception types depending on how a file is
    malformed: ``ValueError`` for a row with the wrong number of columns,
    ``EOFError`` for an empty file, and others. They are collapsed into a single
    :class:`~si_toolkit.errors.MalformedTouchstoneError` that carries the
    original message, so callers have one exception to catch and still see the
    underlying cause.
    """
    try:
        return skrf.Network(str(path))
    except Exception as exc:  # deliberately broad: narrowed to one error type for callers
        msg = f"could not parse {path.name} as a Touchstone file: {exc}"
        raise MalformedTouchstoneError(msg) from exc


def _validate_contents(path: Path, network: skrf.Network, n_ports: int) -> None:
    """Check that a parsed network is usable before it reaches any analysis.

    Raises
    ------
    MalformedTouchstoneError
        If the network has no frequency points, if the parser discarded
        frequency records, if any S-parameter is non-finite, or if the
        frequency axis is negative or not strictly increasing.
    """
    frequency = np.asarray(network.f, dtype=np.float64)
    if frequency.size == 0:
        msg = (
            f"{path.name} contains an option line but no frequency data; "
            f"the file parses into an empty network"
        )
        raise MalformedTouchstoneError(msg)

    _check_no_records_dropped(path, n_ports, parsed_points=int(frequency.size))

    s_matrix = np.asarray(network.s, dtype=np.complex128)
    if not np.all(np.isfinite(s_matrix)):
        msg = f"{path.name} contains non-finite S-parameter values"
        raise MalformedTouchstoneError(msg)

    # Delegated so the frequency-axis rules live in exactly one place.
    try:
        FrequencyGrid(frequency)
    except ValueError as exc:
        msg = f"{path.name} has an invalid frequency axis: {exc}"
        raise MalformedTouchstoneError(msg) from exc


def _check_no_records_dropped(path: Path, n_ports: int, *, parsed_points: int) -> None:
    """Detect frequency records that the parser silently discarded.

    scikit-rf drops rows whose frequency does not increase, without raising and
    without a warning the caller can observe, so a sweep can lose points
    between the file and the network. Counting the records present in the file
    and comparing against the parsed point count surfaces that loss.

    For one- and two-port files a record occupies a single line, so records can
    be counted by counting lines that carry exactly ``1 + 2 * n_ports**2``
    numeric fields. Two-port noise-parameter rows carry five fields and are
    therefore excluded automatically. Beyond two ports a record is split over
    several lines and the check is skipped; the specification also permits
    wrapping shorter records, which would undercount. Undercounting is the safe
    direction: the check only ever fires when the file demonstrably holds more
    records than the network has points.

    Raises
    ------
    MalformedTouchstoneError
        If the file holds more complete records than the parsed network has
        frequency points.
    """
    if n_ports > _MAX_PORTS_FOR_RECORD_COUNTING:
        return

    fields_per_record = 1 + 2 * n_ports**2
    records = 0
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for raw_line in handle:
            line = raw_line.split("!", 1)[0].strip()
            if not line or line.startswith(("#", "[")):
                continue
            fields = line.split()
            if len(fields) == fields_per_record and _all_numeric(fields):
                records += 1

    if records > parsed_points:
        msg = (
            f"{path.name} holds {records} frequency records but only {parsed_points} "
            f"were parsed: {records - parsed_points} were discarded, which happens when "
            f"frequencies do not increase monotonically"
        )
        raise MalformedTouchstoneError(msg)


def _all_numeric(fields: list[str]) -> bool:
    """Return whether every field parses as a floating-point number."""
    for field in fields:
        try:
            float(field)
        except ValueError:
            return False
    return True
