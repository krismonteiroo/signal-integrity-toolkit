r"""Time-domain reflectometry computed from the measured S-parameters.

Turn a reflection coefficient :math:`\Gamma(f)` into its step response in
time and read it as an impedance profile along the line,

.. math::

    Z(t) = Z_0\,\frac{1 + \Gamma_{step}(t)}{1 - \Gamma_{step}(t)},

which says *where* the discontinuities the frequency domain only hints at
actually sit. The distance axis needs a propagation velocity the file does
not carry, so it is a separate function taking the effective permittivity:
the same assumption the geometry calculator already owns.

The signal path (03_tdr_plan.md, followed stage by stage)
---------------------------------------------------------
DC synthesis → window → zero-pad → real IFFT → cumulative sum → impedance.
Each stage is a pure function here, so each is testable alone.

The three traps, and how this module handles them
-------------------------------------------------
**DC.** The IFFT needs :math:`\Gamma` from DC and every real file starts
above it. The step's final level is set by :math:`\Gamma(0)`, so the DC
point is synthesised: a low-order polynomial fit over the lowest part of the
band, forced real (a reflection at DC has no phase to have), clamped to
:math:`|\Gamma(0)| \le 1`, and reported in the result rather than hidden.
When the gap below the first point is too large a fraction of the band the
fit is guesswork, and the module refuses instead of guessing.

**Resolution and range** are properties of the sweep, not of the algorithm:
resolution :math:`\approx c/(2\,BW\sqrt{\varepsilon}})` and alias-free range
:math:`\approx c/(2\,\Delta f\sqrt{\varepsilon})`. Both are computed here so
the chart can print them; a band-limited TDR silently smooths a small
discontinuity into invisibility, and the reader must know what the
instrument cannot see.

**Windowing** trades ringing for blur. The window families are offered, the
default is Kaiser with β = 6, and the result carries the window's name so no
plot of it can omit saying which was used. The one-sided half of the
symmetric window is applied, pinned to 1 at DC, so the step's settled level
is the DC value and not a windowed copy of it.

Time gating
-----------
A gate removes the reflection inside (or keeps only the reflection inside) a
time interval - the connector de-embed: gate out the launch, read the line
behind it. The gate's edges are raised cosines over a configurable roll-off,
because a hard gate rings like the rectangular window it is. Gating edits
the data, so the result keeps raw and gated side by side rather than
replacing one with the other. A gate removes a reflection; it does not undo
the masking that reflection causes further along the line - that correction
(peeling) is deliberately out of scope.

Grid preconditions, enforced rather than assumed
------------------------------------------------
The low-pass transform needs the samples to sit on a harmonic grid,
:math:`f_k = k\,\Delta f`: the Hermitian extension that makes the time
response real assumes it. A uniform sweep that starts off-grid, or a
non-uniform one, is refused with the reason, not resampled silently.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from si_toolkit.errors import AnalysisError

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from si_toolkit.core.models import ComplexArray, FloatArray

__all__ = [
    "DEFAULT_KAISER_BETA",
    "DEFAULT_PAD_FACTOR",
    "WINDOWS",
    "TdrProfile",
    "alias_free_range_m",
    "distance_m",
    "harmonic_resample",
    "largest_steps",
    "spatial_resolution_m",
    "spectral_window",
    "tdr_profile",
    "time_gate",
]

SPEED_OF_LIGHT = 299_792_458.0

#: The window families offered. One surface, so the GUI, the CLI and the
#: tests all draw from the same list.
WINDOWS: tuple[str, ...] = ("rectangular", "hann", "hamming", "blackman", "kaiser")

DEFAULT_KAISER_BETA = 6.0

#: Zero-padding factor. Padding interpolates the time curve - it adds no
#: information - and eightfold makes the plotted profile smooth without
#: noticeable cost at these sweep sizes.
DEFAULT_PAD_FACTOR = 8

#: Refuse DC synthesis when the first sample sits above this fraction of the
#: band: the step level would rest on an extrapolation over a gap larger
#: than the data below it.
_MAX_DC_GAP_FRACTION = 0.05

#: The DC fit uses samples up to this multiple of the first frequency,
#: capped at a tenth of the band.
_DC_FIT_SPAN = 10.0

_MIN_DC_FIT_POINTS = 3

#: How close to k*df a sample must sit to count as on the harmonic grid.
_GRID_RTOL = 1e-4

#: |step| is kept this far away from 1 so the impedance stays finite; a
#: measured reflection at the limit is a short or an open, not a number.
_GAMMA_CEILING = 0.999


@dataclass(frozen=True)
class TdrProfile:
    """One computed TDR, with everything a reader needs to trust it.

    Parameters
    ----------
    time_s
        Two-way time axis, starting at zero.
    gamma_impulse
        Impulse response of the reflection coefficient, per sample.
    gamma_step
        Step response: the running sum of the impulse response.
    z_ohm
        The impedance profile ``z0 * (1 + step) / (1 - step)``.
    z0_ohm
        Port reference impedance the profile is read against.
    dc_gamma
        The synthesised DC reflection the step settles toward.
    dc_fit_span_fraction
        How much of the band the DC fit used, as a fraction.
    window
        The window family applied, named so no plot can omit it.
    beta
        Kaiser β, carried even when another window was chosen so a report of
        the settings round-trips.
    gated
        Whether a time gate has been applied to this profile.
    bandwidth_hz
        The sweep's bandwidth, carried because the impulse blob width - and
        so everything that reads features off the profile - is 1/BW of time,
        a property of the sweep and not of the array holding it.
    resampled
        Whether the sweep was resampled onto the harmonic grid first - which
        means the points between the measured ones were computed, and any
        report of this profile should say so.
    """

    time_s: FloatArray
    gamma_impulse: FloatArray
    gamma_step: FloatArray
    z_ohm: FloatArray
    z0_ohm: float
    dc_gamma: float
    dc_fit_span_fraction: float
    window: str
    beta: float
    bandwidth_hz: float = 0.0
    gated: bool = False
    resampled: bool = False


def spectral_window(kind: str, n: int, beta: float = DEFAULT_KAISER_BETA) -> FloatArray:
    """Return the one-sided window for ``n`` bins from DC, pinned to 1 at DC.

    The half of a symmetric window of length ``2n - 1``: the spectrum being
    windowed is one-sided (DC to f_max) and its negative side is the
    Hermitian mirror, so the window must be the matching half or the time
    response stops being real. Pinned to 1 at DC so the step settles to the
    DC value itself rather than to a scaled copy.
    """
    if kind not in WINDOWS:
        msg = f"unknown window {kind!r}; offered: {', '.join(WINDOWS)}"
        raise AnalysisError(msg)
    if n < 2:
        msg = f"a window needs at least 2 bins, got {n}"
        raise AnalysisError(msg)

    full = 2 * n - 1
    if kind == "rectangular":
        symmetric = np.ones(full)
    elif kind == "hann":
        symmetric = np.hanning(full)
    elif kind == "hamming":
        symmetric = np.hamming(full)
    elif kind == "blackman":
        symmetric = np.blackman(full)
    else:
        symmetric = np.kaiser(full, beta)

    half = symmetric[n - 1 :].astype(np.float64)
    peak = float(half[0])
    if peak <= 0:  # pragma: no cover - no offered window peaks at zero
        msg = f"window {kind!r} vanishes at DC and cannot be normalised"
        raise AnalysisError(msg)
    return np.asarray(half / peak, dtype=np.float64)


def harmonic_resample(f_hz: FloatArray, gamma: ComplexArray) -> tuple[FloatArray, ComplexArray]:
    """Resample a sweep onto the harmonic grid k*Δf it does not sit on.

    The standard escape for real VNA sweeps, which are usually uniform but
    start off-grid (10 MHz start, 12.4975 MHz step is the classic shape).
    Linear interpolation of the real and imaginary parts, strictly inside
    the measured span - nothing is extrapolated; the DC gap is the DC
    synthesis's job and stays its job.

    Deliberately not automatic: the points between the measured ones are
    computed, so the caller opts in and the result says it happened.
    """
    frequency = np.asarray(f_hz, dtype=np.float64)
    reflection = np.asarray(gamma, dtype=np.complex128)
    if frequency.size < 8:
        msg = f"a TDR needs a real sweep; got {frequency.size} points"
        raise AnalysisError(msg)
    if np.any(np.diff(frequency) <= 0):
        msg = "resampling needs a strictly increasing sweep"
        raise AnalysisError(msg)

    step = float(np.median(np.diff(frequency)))
    first = int(np.ceil(frequency[0] / step - _GRID_RTOL))
    last = int(np.floor(frequency[-1] / step + _GRID_RTOL))
    if last - first < 8:
        msg = "resampling this sweep leaves too few points on the harmonic grid"
        raise AnalysisError(msg)

    grid = np.arange(max(first, 1), last + 1, dtype=np.float64) * step
    real = np.interp(grid, frequency, np.real(reflection))
    imag = np.interp(grid, frequency, np.imag(reflection))
    return grid, np.asarray(real + 1j * imag, dtype=np.complex128)


def _harmonic_step_hz(f_hz: FloatArray) -> float:
    """Return Δf after checking the samples sit on the harmonic grid k*Δf.

    Raises
    ------
    AnalysisError
        If the sweep is non-uniform, or uniform but starting off-grid. The
        Hermitian extension behind the real IFFT assumes f_k = k*Δf, and
        resampling silently would put computed numbers where measured ones
        are claimed.
    """
    frequency = np.asarray(f_hz, dtype=np.float64)
    if frequency.size < 8:
        msg = f"a TDR needs a real sweep; got {frequency.size} points"
        raise AnalysisError(msg)

    steps = np.diff(frequency)
    step = float(np.mean(steps))
    if step <= 0 or float(np.max(np.abs(steps - step))) > _GRID_RTOL * step:
        msg = "TDR needs a uniformly spaced sweep; this one is non-uniform"
        raise AnalysisError(msg)

    indices = frequency / step
    if float(np.max(np.abs(indices - np.round(indices)))) > _GRID_RTOL:
        msg = (
            f"TDR needs samples on the harmonic grid k*{step / 1e6:g} MHz; this sweep "
            f"starts at {frequency[0] / 1e6:g} MHz, which is off it. Resampling onto "
            f"the grid is offered as an explicit option, because the points between "
            f"the measured ones are then computed"
        )
        raise AnalysisError(msg)
    return step


def _synthesise_dc(f_hz: FloatArray, gamma: ComplexArray) -> tuple[float, float]:
    """Return the DC reflection the data implies, and the fit span used.

    A low-order polynomial fit on the lowest part of the band, read at zero
    and forced real: a reflection at DC has no phase to have. Clamped to
    |Γ| ≤ 1 because beyond that is gain, which the extrapolation of a
    passive measurement must not invent.
    """
    frequency = np.asarray(f_hz, dtype=np.float64)
    gap_fraction = float(frequency[0] / frequency[-1])
    if gap_fraction > _MAX_DC_GAP_FRACTION:
        msg = (
            f"the sweep starts at {100 * gap_fraction:.1f}% of the band; synthesising "
            f"DC across that gap would be guesswork (limit "
            f"{100 * _MAX_DC_GAP_FRACTION:.0f}%)"
        )
        raise AnalysisError(msg)

    span = min(_DC_FIT_SPAN * frequency[0], 0.1 * frequency[-1])
    keep = frequency <= span
    if int(np.count_nonzero(keep)) < _MIN_DC_FIT_POINTS:
        keep = np.zeros_like(frequency, dtype=bool)
        keep[:_MIN_DC_FIT_POINTS] = True
        span = float(frequency[_MIN_DC_FIT_POINTS - 1])

    coefficients = np.polyfit(frequency[keep], np.real(np.asarray(gamma))[keep], deg=2)
    dc = float(np.clip(np.polyval(coefficients, 0.0), -1.0, 1.0))
    return dc, float(span / frequency[-1])


def tdr_profile(
    f_hz: FloatArray,
    gamma: ComplexArray,
    *,
    z0_ohm: float = 50.0,
    window: str = "kaiser",
    beta: float = DEFAULT_KAISER_BETA,
    pad_factor: int = DEFAULT_PAD_FACTOR,
    resample: bool = False,
) -> TdrProfile:
    """Compute the impedance profile of one reflection coefficient.

    Parameters
    ----------
    f_hz
        Frequency axis in hertz, on the harmonic grid ``k * Δf``.
    gamma
        The complex reflection coefficient at those frequencies.
    z0_ohm
        Reference impedance the profile is read against.
    window
        One of :data:`WINDOWS`.
    beta
        Kaiser β; ignored by the other windows but carried in the result.
    pad_factor
        Zero-padding factor; interpolates the curve, adds no information.
    resample
        Opt in to resampling a sweep that is off the harmonic grid - the
        usual shape of a real VNA sweep. Off by default, because the points
        between the measured ones are then computed; the profile records
        that it happened.

    Raises
    ------
    AnalysisError
        For a non-uniform or off-grid sweep, an unknown window, or a DC gap
        too large to synthesise across.
    """
    frequency = np.asarray(f_hz, dtype=np.float64)
    reflection = np.asarray(gamma, dtype=np.complex128)
    resampled = False
    if resample:
        try:
            _harmonic_step_hz(frequency)
        except AnalysisError:
            frequency, reflection = harmonic_resample(frequency, reflection)
            resampled = True
    step_hz = _harmonic_step_hz(frequency)
    dc_gamma, dc_span = _synthesise_dc(frequency, reflection)

    # One-sided spectrum from DC: the synthesised point, then the data on its
    # grid positions (the grid check guarantees k is exact to _GRID_RTOL).
    bins = round(float(frequency[-1]) / step_hz) + 1
    spectrum = np.zeros(bins, dtype=np.complex128)
    spectrum[0] = dc_gamma
    indices = np.round(frequency / step_hz).astype(int)
    spectrum[indices] = reflection

    taper = spectral_window(window, bins, beta)
    spectrum *= taper

    padded_bins = pad_factor * bins
    # irfft zero-pads internally to n//2 + 1 bins. No scaling: the inverse of
    # S_0 = sum(x) means the impulse samples already sum to the DC value, so
    # the step settles exactly there whatever the padding - a property the
    # tests pin, because a wrong factor here multiplies every impedance.
    impulse = np.fft.irfft(spectrum, n=2 * (padded_bins - 1))

    dt = 1.0 / (impulse.size * step_hz)
    # Keep the causal half: the alias-free range in time is 1/Δf two-way,
    # and the second half of the IFFT frame is the t<0 mirror.
    keep = impulse.size // 2
    time_s = np.arange(keep) * dt
    impulse = impulse[:keep]

    step = np.clip(np.cumsum(impulse), -_GAMMA_CEILING, _GAMMA_CEILING)
    z_ohm = z0_ohm * (1.0 + step) / (1.0 - step)

    return TdrProfile(
        time_s=np.asarray(time_s, dtype=np.float64),
        gamma_impulse=np.asarray(impulse, dtype=np.float64),
        gamma_step=np.asarray(step, dtype=np.float64),
        z_ohm=np.asarray(z_ohm, dtype=np.float64),
        z0_ohm=float(z0_ohm),
        dc_gamma=dc_gamma,
        dc_fit_span_fraction=dc_span,
        window=window,
        beta=float(beta),
        bandwidth_hz=float(frequency[-1]),
        resampled=resampled,
    )


def time_gate(
    profile: TdrProfile,
    *,
    start_s: float,
    stop_s: float,
    mode: str = "reject",
    rolloff_s: float = 25e-12,
) -> TdrProfile:
    """Return the profile with the reflections in a time interval gated.

    ``reject`` removes what is inside the gate - the connector de-embed:
    gate out the launch, read the line behind it. ``keep`` removes
    everything outside instead. The edges are raised cosines over
    ``rolloff_s`` because a hard gate rings like the rectangular window it
    is.

    A gate removes a reflection; it does not undo the masking that
    reflection causes further along the line. That correction is out of
    scope and the chart says so.
    """
    if mode not in ("reject", "keep"):
        msg = f"gate mode must be 'reject' or 'keep', got {mode!r}"
        raise AnalysisError(msg)
    if stop_s <= start_s:
        msg = f"an empty gate: start {start_s:g} s is not before stop {stop_s:g} s"
        raise AnalysisError(msg)

    time = profile.time_s
    inside = np.ones_like(time)

    # Raised-cosine edges: 0 outside [start, stop], 1 well inside, half-cosine
    # ramps over the roll-off at each edge.
    ramp = max(float(rolloff_s), 0.0)
    if ramp > 0:
        rising = np.clip((time - start_s) / ramp, 0.0, 1.0)
        falling = np.clip((stop_s - time) / ramp, 0.0, 1.0)
        inside = 0.5 * (1 - np.cos(np.pi * rising)) * 0.5 * (1 - np.cos(np.pi * falling))
    else:
        inside = ((time >= start_s) & (time <= stop_s)).astype(np.float64)

    mask = (1.0 - inside) if mode == "reject" else inside
    impulse = profile.gamma_impulse * mask

    step = np.clip(np.cumsum(impulse), -_GAMMA_CEILING, _GAMMA_CEILING)
    z_ohm = profile.z0_ohm * (1.0 + step) / (1.0 - step)

    return TdrProfile(
        time_s=profile.time_s,
        gamma_impulse=np.asarray(impulse, dtype=np.float64),
        gamma_step=np.asarray(step, dtype=np.float64),
        z_ohm=np.asarray(z_ohm, dtype=np.float64),
        z0_ohm=profile.z0_ohm,
        dc_gamma=profile.dc_gamma,
        dc_fit_span_fraction=profile.dc_fit_span_fraction,
        window=profile.window,
        beta=profile.beta,
        bandwidth_hz=profile.bandwidth_hz,
        gated=True,
        resampled=profile.resampled,
    )


# ------------------------------------------------- reading distance off time


def distance_m(time_s: FloatArray, eps_eff: float) -> FloatArray:
    """Return one-way distance for a two-way time, ``t * c / (2 * sqrt(eps))``."""
    if eps_eff < 1.0:
        msg = f"effective permittivity cannot be below 1, got {eps_eff:g}"
        raise AnalysisError(msg)
    return np.asarray(
        np.asarray(time_s, dtype=np.float64) * SPEED_OF_LIGHT / (2.0 * eps_eff**0.5),
        dtype=np.float64,
    )


def spatial_resolution_m(bandwidth_hz: float, eps_eff: float) -> float:
    """Return what the sweep can resolve: ``c / (2 * BW * sqrt(eps))``.

    A property of the sweep, not of the algorithm. Two discontinuities
    closer than this merge into one blob, and no window brings them back.
    """
    return float(SPEED_OF_LIGHT / (2.0 * bandwidth_hz * eps_eff**0.5))


def alias_free_range_m(step_hz: float, eps_eff: float) -> float:
    """Return how far the sweep can see: ``c / (2 * Δf * sqrt(eps))``.

    Anything longer folds back on top of the profile.
    """
    return float(SPEED_OF_LIGHT / (2.0 * step_hz * eps_eff**0.5))


def largest_steps(
    profile: TdrProfile, *, count: int = 3, min_step_ohm: float = 2.0
) -> list[tuple[float, float]]:
    """Return the biggest impedance steps as ``(time_s, delta_z_ohm)`` pairs.

    Where the discontinuities sit. The impulse response is the derivative of
    the step, so its extrema are the steps' centres; each is quoted with the
    impedance change across it, measured a resolution away on either side so
    the window's smearing does not halve the figure.
    """
    impulse = profile.gamma_impulse
    if impulse.size < 8:
        return []

    # One blob per discontinuity: walk extrema of |impulse| in descending
    # order and suppress neighbours closer than the blob width. The width is
    # physics, not array size: the impulse main lobe spans about 1/BW of
    # two-way time whatever the padding, and sizing it off the array length
    # made an 80 ns alias range (a fine VNA Δf) swallow a 35 mm structure.
    magnitude = np.abs(impulse)
    dt = float(profile.time_s[1] - profile.time_s[0]) if profile.time_s.size > 1 else 0.0
    if profile.bandwidth_hz > 0 and dt > 0:
        width = max(round((1.0 / profile.bandwidth_hz) / dt), 3)
    else:  # pragma: no cover - profiles are always built with a bandwidth
        width = max(int(impulse.size * 0.005), 3)
    order = np.argsort(magnitude)[::-1]

    found: list[tuple[float, float]] = []
    taken: list[int] = []
    for index in order:
        if len(found) >= count:
            break
        if any(abs(index - other) < 3 * width for other in taken):
            continue
        low = max(int(index) - 2 * width, 0)
        high = min(int(index) + 2 * width, impulse.size - 1)
        delta = float(profile.z_ohm[high] - profile.z_ohm[low])
        if abs(delta) < min_step_ohm:
            continue
        taken.append(int(index))
        found.append((float(profile.time_s[index]), delta))

    return sorted(found)
