r"""How long the structure is, read from how long the signal takes.

A signal on a uniform line travels at :math:`c/\sqrt{\varepsilon_{eff}}`, so
the group delay through it and its physical length are two views of the same
number:

.. math:: \tau_g = \frac{\ell \sqrt{\varepsilon_{eff}}}{c}

Knowing two of the three gives the third. That is useful in both directions
and this module offers both:

* **length from delay**, given a permittivity. What a measured delay implies
  the structure physically is - worth having when the file is all you were
  sent and you want to know whether it is the 10 mm coupon or the 50 mm one.
* **permittivity from delay**, given a length. The far more interesting
  direction in practice: the length is on the drawing and is not in doubt, so
  the number that falls out is the effective permittivity the board actually
  achieved, which can be held against what the stack-up promised.

What this is not
----------------
Neither result is a measurement of the quantity it names. Both rest on the
line being uniform and on the delay being the delay of propagation and
nothing else. A structure with a connector at each end carries that
launch delay too, and it is counted here as though it were line, which makes
the length come out long and the permittivity high. A resonant structure has
no single propagation delay at all, and the figure for it means nothing.

So the result is reported with its assumption stated, as an implication
rather than as a measurement, and the caller is given the fractional
discrepancy rather than a verdict.
"""

from __future__ import annotations

from dataclasses import dataclass

from si_toolkit.errors import AnalysisError

__all__ = [
    "SPEED_OF_LIGHT",
    "LengthEstimate",
    "effective_permittivity",
    "estimate_length",
    "physical_length_m",
]

#: Metres per second, exact by definition of the metre.
SPEED_OF_LIGHT = 299_792_458.0

#: Below this delay the division is dominated by whatever the phase fit did
#: at the band edges rather than by propagation.
_MIN_DELAY_S = 1e-15

#: A permittivity below one would mean a signal faster than light in vacuum.
_MIN_PERMITTIVITY = 1.0


def physical_length_m(delay_s: float, eps_eff: float) -> float:
    """Return the line length a delay implies, in metres.

    Parameters
    ----------
    delay_s
        Group delay through the structure, in seconds.
    eps_eff
        Effective relative permittivity the signal sees.

    Returns
    -------
    float
        ``c * delay / sqrt(eps_eff)``.

    Raises
    ------
    AnalysisError
        If the delay is not positive, or the permittivity is below 1 - a
        signal cannot outrun light in vacuum, so such a value is a typo
        rather than a measurement.
    """
    if delay_s <= _MIN_DELAY_S:
        msg = f"a length needs a positive propagation delay, got {delay_s:g} s"
        raise AnalysisError(msg)
    if eps_eff < _MIN_PERMITTIVITY:
        msg = f"effective permittivity cannot be below 1, got {eps_eff:g}"
        raise AnalysisError(msg)
    return float(SPEED_OF_LIGHT * delay_s / eps_eff**0.5)


def effective_permittivity(delay_s: float, length_m: float) -> float:
    """Return the effective permittivity a delay over a known length implies.

    The direction that is usually worth more: the length is on the drawing,
    so what falls out is what the board achieved rather than what the
    stack-up promised.

    Raises
    ------
    AnalysisError
        If either argument is not positive.
    """
    if delay_s <= _MIN_DELAY_S:
        msg = f"a permittivity needs a positive propagation delay, got {delay_s:g} s"
        raise AnalysisError(msg)
    if length_m <= 0:
        msg = f"a permittivity needs a positive length, got {length_m:g} m"
        raise AnalysisError(msg)
    return float((SPEED_OF_LIGHT * delay_s / length_m) ** 2)


@dataclass(frozen=True)
class LengthEstimate:
    """What a group delay implies about a structure's geometry.

    Parameters
    ----------
    delay_s
        The group delay the estimate rests on.
    eps_eff
        The permittivity assumed when turning delay into length.
    implied_length_m
        The length that delay and permittivity imply.
    known_length_m
        The length the user says it is, if they said.
    implied_eps_eff
        The permittivity the delay and the known length imply. ``None`` when
        no length was given.
    """

    delay_s: float
    eps_eff: float
    implied_length_m: float
    known_length_m: float | None = None
    implied_eps_eff: float | None = None

    @property
    def discrepancy(self) -> float | None:
        """Return how far the implied length is from the stated one.

        A signed fraction: ``+0.1`` means the delay implies a structure ten
        per cent longer than it is said to be, which is what a pair of
        connectors looks like on a short coupon.
        """
        if self.known_length_m is None or self.known_length_m <= 0:
            return None
        return self.implied_length_m / self.known_length_m - 1.0

    @property
    def agrees(self) -> bool:
        """Return whether the two lengths agree to within five per cent.

        Five per cent is a working tolerance, not a standard: it is about
        what the permittivity of an ordinary laminate is known to in the
        first place, so agreeing more closely than that would be claiming
        more than the input supports.
        """
        gap = self.discrepancy
        return gap is not None and abs(gap) <= 0.05


def estimate_length(
    delay_s: float, eps_eff: float, known_length_m: float | None = None
) -> LengthEstimate:
    """Return what a delay implies about a structure, both ways round.

    Parameters
    ----------
    delay_s
        Group delay through the structure, in seconds.
    eps_eff
        Effective permittivity to assume for the length calculation.
    known_length_m
        The physical length, if it is known. Supplying it adds the
        permittivity the delay implies over that length, which is the figure
        worth comparing against a stack-up.
    """
    implied = physical_length_m(delay_s, eps_eff)
    found = (
        effective_permittivity(delay_s, known_length_m)
        if known_length_m is not None and known_length_m > 0
        else None
    )
    return LengthEstimate(
        delay_s=delay_s,
        eps_eff=eps_eff,
        implied_length_m=implied,
        known_length_m=known_length_m,
        implied_eps_eff=found,
    )
