"""Plotting, kept separate from every numerical calculation.

Nothing in this module computes a result. It receives traces and delay results
that have already been calculated and tested, and draws them. That separation
is what lets the numerics be validated against closed forms without a display,
and it is why no other module in the package imports matplotlib.

Two implementation choices worth knowing about:

**pyplot is not used.** Figures are built from :class:`matplotlib.figure.Figure`
directly, with an Agg canvas attached explicitly. ``pyplot`` keeps a global
registry of open figures, which leaks memory in a batch job and is not safe to
call from more than one thread. Building the figure object directly avoids both
and needs no ``matplotlib.use()`` call or ``MPLBACKEND`` environment variable to
run headless, in CI or over SSH.

**Frequency is plotted in GHz.** An axis labelled 1e10 helps nobody. The
underlying data stays in hertz throughout; the conversion happens here, at the
last possible moment.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from si_toolkit.errors import AnalysisError

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Sequence

    from matplotlib.axes import Axes

    from si_toolkit.core.compare import Comparison
    from si_toolkit.core.groupdelay import GroupDelayResult
    from si_toolkit.core.sparam import ParameterTrace

__all__ = [
    "plot_comparison",
    "plot_group_delay",
    "plot_magnitude",
    "plot_phase",
    "plot_tdr",
    "save_figure",
]

_FIGURE_SIZE = (10.0, 6.0)
_DPI = 130


def _new_figure(height_ratio: float = 1.0) -> Figure:
    """Create a figure with an Agg canvas attached, ready to save headless."""
    figure = Figure(figsize=(_FIGURE_SIZE[0], _FIGURE_SIZE[1] * height_ratio), dpi=_DPI)
    FigureCanvasAgg(figure)
    return figure


def _finish(axes: Axes, *, title: str, xlabel: str, ylabel: str, legend: bool) -> None:
    """Apply the shared styling every plot in the toolkit uses."""
    axes.set_title(title)
    axes.set_xlabel(xlabel)
    axes.set_ylabel(ylabel)
    axes.grid(visible=True, which="both", linestyle=":", linewidth=0.6, alpha=0.7)
    if legend:
        axes.legend(loc="best", fontsize="small")


def _require_traces(traces: Sequence[ParameterTrace]) -> None:
    """Raise if there is nothing to draw."""
    if not traces:
        msg = "nothing to plot: no traces were given"
        raise AnalysisError(msg)


def _trace_label(trace: ParameterTrace) -> str:
    """Return a legend entry naming both the parameter and its network."""
    return f"{trace.name}  {trace.network_label}"


def plot_magnitude(
    traces: Sequence[ParameterTrace],
    *,
    title: str = "S-parameter magnitude",
    as_loss: bool = False,
) -> Figure:
    """Plot the magnitude of one or more traces against frequency.

    Parameters
    ----------
    traces
        Traces to overlay. They need not share a frequency axis; each is drawn
        against its own, which is appropriate for a plot even though it is not
        appropriate for a numerical comparison.
    title
        Title for the figure.
    as_loss
        When ``True``, plot positive loss (return or insertion loss) instead of
        the negative magnitude in dB. The axis label changes to match, so the
        two conventions are never confused on the page.

    Returns
    -------
    Figure
        A figure ready to save.

    Raises
    ------
    AnalysisError
        If no traces are given.
    """
    _require_traces(traces)
    figure = _new_figure()
    axes = figure.subplots()

    for trace in traces:
        values = trace.loss_db if as_loss else trace.magnitude_db
        axes.plot(trace.frequency.ghz, values, label=_trace_label(trace), linewidth=1.4)

    _finish(
        axes,
        title=title,
        xlabel="Frequency (GHz)",
        ylabel="Loss (dB)" if as_loss else "Magnitude (dB)",
        legend=True,
    )
    if as_loss:
        axes.invert_yaxis()  # more loss downward, as on an insertion-loss plot
    figure.tight_layout()
    return figure


def plot_phase(
    traces: Sequence[ParameterTrace],
    *,
    title: str = "S-parameter phase",
    unwrap: bool = False,
) -> Figure:
    """Plot the phase of one or more traces against frequency.

    Parameters
    ----------
    traces
        Traces to overlay.
    title
        Title for the figure.
    unwrap
        When ``True``, plot the continuous phase rather than the wrapped one.
        A long line produces a steep straight ramp; the wrapped version is
        usually the more readable of the two.

    Returns
    -------
    Figure
        A figure ready to save.
    """
    _require_traces(traces)
    figure = _new_figure()
    axes = figure.subplots()

    for trace in traces:
        values = trace.unwrapped_phase_deg if unwrap else trace.phase_deg
        axes.plot(trace.frequency.ghz, values, label=_trace_label(trace), linewidth=1.4)

    if not unwrap:
        axes.set_yticks([-180, -90, 0, 90, 180])
        axes.set_ylim(-190, 190)

    _finish(
        axes,
        title=title,
        xlabel="Frequency (GHz)",
        ylabel="Phase, unwrapped (deg)" if unwrap else "Phase (deg)",
        legend=True,
    )
    figure.tight_layout()
    return figure


def plot_group_delay(
    results: Sequence[GroupDelayResult],
    *,
    title: str = "Group delay",
) -> Figure:
    """Plot group delay in picoseconds against frequency.

    Parameters
    ----------
    results
        Group delay results to overlay.
    title
        Title for the figure.

    Returns
    -------
    Figure
        A figure ready to save.

    Raises
    ------
    AnalysisError
        If no results are given.
    """
    if not results:
        msg = "nothing to plot: no group delay results were given"
        raise AnalysisError(msg)

    figure = _new_figure()
    axes = figure.subplots()

    for result in results:
        axes.plot(
            result.frequency.ghz,
            result.picoseconds,
            label=f"S{result.m}{result.n}  {result.network_label}",
            linewidth=1.4,
        )

    _finish(
        axes,
        title=title,
        xlabel="Frequency (GHz)",
        ylabel="Group delay (ps)",
        legend=True,
    )
    figure.tight_layout()
    return figure


def plot_comparison(comparison: Comparison, *, title: str | None = None) -> Figure:
    """Plot several networks' magnitudes with their difference underneath.

    The upper panel overlays the traces; the lower one shows each non-reference
    trace minus the reference, in dB. Reading a 0.2 dB difference off two
    overlaid curves is unreliable, so it gets its own axis.

    Parameters
    ----------
    comparison
        The result of :func:`si_toolkit.core.compare.compare`.
    title
        Title for the figure. Defaults to naming the parameter and saying
        whether interpolation was involved, which belongs on any plot whose
        points were partly computed rather than measured.

    Returns
    -------
    Figure
        A figure with two stacked panels sharing a frequency axis.
    """
    figure = _new_figure(height_ratio=1.25)
    top, bottom = figure.subplots(2, 1, sharex=True, height_ratios=[2, 1])

    for trace in comparison.traces:
        top.plot(
            trace.frequency.ghz,
            trace.magnitude_db,
            label=_trace_label(trace),
            linewidth=1.4,
        )

    heading = title
    if heading is None:
        how = " (interpolated)" if comparison.aligned else ""
        heading = f"{comparison.reference.name} comparison{how}"

    _finish(top, title=heading, xlabel="", ylabel="Magnitude (dB)", legend=True)

    # Differences sit on the union axis and are NaN wherever they are not
    # defined. Matplotlib breaks the line at a NaN, so the gaps draw
    # themselves: no line appears where no comparison exists.
    ghz = comparison.frequency.ghz
    for label, difference in comparison.difference_db().items():
        bottom.plot(ghz, difference, label=f"{label} - {comparison.reference.network_label}")
    bottom.axhline(0.0, color="black", linewidth=0.8, alpha=0.5)

    if not comparison.has_numeric_difference:
        bottom.text(
            0.5,
            0.5,
            "no shared frequency points: a difference needs interpolation",
            transform=bottom.transAxes,
            ha="center",
            va="center",
            fontsize="small",
        )

    _finish(
        bottom,
        title="",
        xlabel="Frequency (GHz)",
        ylabel="Difference (dB)",
        legend=True,
    )
    figure.tight_layout()
    return figure


def plot_tdr(
    profiles: Sequence[tuple[str, object]],
    *,
    eps_eff: float,
    title: str | None = None,
) -> Figure:
    """Plot impedance profiles over distance, for the PNG export.

    The same traces the interactive chart draws; a file wants a fixed image.
    """
    from si_toolkit.core.tdr import TdrProfile, distance_m

    figure = _new_figure()
    axes = figure.subplots()
    z0 = 50.0
    for label, profile in profiles:
        assert isinstance(profile, TdrProfile)
        z0 = profile.z0_ohm
        axes.plot(
            distance_m(profile.time_s, eps_eff) * 1e3,
            profile.z_ohm,
            linestyle="--" if profile.gated else "-",
            label=label,
        )
    axes.axhline(z0, linewidth=0.8, color="0.4", linestyle=":")
    axes.set_xlabel("Distance (mm)")
    axes.set_ylabel("Impedance (ohm)")
    if title:
        axes.set_title(title)
    axes.grid(True, alpha=0.3)
    axes.legend(loc="best", fontsize=8)
    figure.tight_layout()
    return figure


def save_figure(figure: Figure, path: str | Path, *, dpi: float | None = None) -> Path:
    """Write a figure to disk as PNG, creating the parent directory if needed.

    Parameters
    ----------
    figure
        The figure to write.
    path
        Destination path. The format follows the file extension.
    dpi
        Resolution override for this file only, leaving the figure untouched.
        Useful for writing a smaller copy for the web than for a report.

    Returns
    -------
    Path
        The path written.
    """
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(destination, bbox_inches="tight", dpi=dpi)
    return destination
