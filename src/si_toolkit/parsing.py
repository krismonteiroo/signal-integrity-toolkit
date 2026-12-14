"""Turning user-supplied text into the toolkit's domain types.

Lives at package level rather than inside a front end because both of them
need it: the command line parses what was typed, and the browser interface
builds the same objects from its dropdowns and renders their labels. Keeping it
apart from either also means a malformed value produces a sentence about that
value rather than a traceback from somewhere inside an analysis.

Parameter names follow what engineers type: ``S21``, ``s11``, ``Sdd21`` for the
differential response, and ``S(10,1)`` or ``S10,1`` when a port number reaches
two digits and the subscripts would otherwise be ambiguous.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, get_args

from si_toolkit.core.mixedmode import Mode
from si_toolkit.errors import SIToolkitError

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Sequence

__all__ = ["ArgumentError", "ParameterSpec", "parse_pairs", "parse_parameter"]

_MODES: tuple[str, ...] = get_args(Mode)
_SUBSCRIPT_DIGITS = 2
_MAX_SINGLE_DIGIT = 9
_PAIR_SIZE = 2


class ArgumentError(SIToolkitError):
    """A command-line argument could not be understood."""


@dataclass(frozen=True)
class ParameterSpec:
    """Which parameter the user asked for.

    Parameters
    ----------
    m, n
        One-based output and input indices. For a mixed-mode request these
        index differential *pairs* rather than single-ended ports.
    mode
        ``None`` for an ordinary S-parameter, or the two-letter mixed-mode
        code, where the first letter is the output mode and the second the
        input mode.
    """

    m: int
    n: int
    mode: Mode | None = None

    @property
    def is_mixed_mode(self) -> bool:
        """Return whether this asks for a mixed-mode parameter."""
        return self.mode is not None

    @property
    def label(self) -> str:
        """Return the canonical name, such as ``S21`` or ``Sdd21``."""
        prefix = f"S{self.mode}" if self.mode else "S"
        if self.m <= _MAX_SINGLE_DIGIT and self.n <= _MAX_SINGLE_DIGIT:
            return f"{prefix}{self.m}{self.n}"
        return f"{prefix}({self.m},{self.n})"

    def __str__(self) -> str:
        """Return the canonical name."""
        return self.label


def parse_parameter(text: str) -> ParameterSpec:
    """Parse a parameter name such as ``S21``, ``Sdd21`` or ``S(10,1)``.

    Parameters
    ----------
    text
        The name as typed. Case is ignored and surrounding spaces are stripped.

    Returns
    -------
    ParameterSpec
        The indices and, for a mixed-mode request, the mode.

    Raises
    ------
    ArgumentError
        If the name cannot be read, with a message showing accepted forms.

    Examples
    --------
    ``S21`` gives ``m=2, n=1``; ``Sdd21`` the same indices with
    ``mode="dd"``; ``S(10,1)`` the indices 10 and 1.
    """
    raw = text.strip()
    body = raw[1:] if raw[:1].lower() == "s" else raw

    mode: Mode | None = None
    if body[:2].lower() in _MODES:
        mode = body[:2].lower()  # type: ignore[assignment]
        body = body[2:]

    body = body.strip()
    if body.startswith("(") and body.endswith(")"):
        body = body[1:-1]

    try:
        m, n = _split_subscripts(body)
    except ValueError as exc:
        msg = (
            f"could not read '{text}' as an S-parameter. Use a form like S21, S11, "
            f"Sdd21 for the differential response, or S(10,1) when a port number has "
            f"more than one digit."
        )
        raise ArgumentError(msg) from exc

    if m < 1 or n < 1:
        msg = f"'{text}' names port {min(m, n)}; port numbering starts at 1"
        raise ArgumentError(msg)

    return ParameterSpec(m=m, n=n, mode=mode)


def _split_subscripts(body: str) -> tuple[int, int]:
    """Split the numeric part of a parameter name into its two indices."""
    if "," in body:
        left, _, right = body.partition(",")
        return (int(left), int(right))

    if len(body) == _SUBSCRIPT_DIGITS and body.isdigit():
        return (int(body[0]), int(body[1]))

    msg = f"ambiguous subscripts {body!r}"
    raise ValueError(msg)


def parse_pairs(values: Sequence[str] | None) -> list[tuple[int, int]] | None:
    """Parse differential pair definitions such as ``1,2 3,4``.

    Parameters
    ----------
    values
        One ``"a,b"`` string per pair, or ``None`` to accept the default
        pairing of consecutive ports.

    Returns
    -------
    list[tuple[int, int]] | None
        The pairs, one-based, or ``None`` when no pairing was given.

    Raises
    ------
    ArgumentError
        If an entry is not two positive integers separated by a comma.
    """
    if not values:
        return None

    pairs: list[tuple[int, int]] = []
    for value in values:
        parts = value.split(",")
        if len(parts) != _PAIR_SIZE:
            msg = f"'{value}' is not a port pair; write each pair as two numbers, as in 1,2"
            raise ArgumentError(msg)
        try:
            a, b = (int(part) for part in parts)
        except ValueError as exc:
            msg = f"'{value}' is not a port pair; both entries must be whole numbers"
            raise ArgumentError(msg) from exc
        if a < 1 or b < 1:
            msg = f"'{value}' names a port below 1; port numbering starts at 1"
            raise ArgumentError(msg)
        pairs.append((a, b))
    return pairs
