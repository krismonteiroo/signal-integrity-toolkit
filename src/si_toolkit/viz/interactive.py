"""Interactive charts for the browser, built with Plotly.

This sits alongside :mod:`si_toolkit.viz.plots` rather than replacing it. The
two have different jobs: matplotlib renders the PNGs that go into reports and
files, where a fixed, printable image is what is wanted; Plotly renders what
appears on screen, where being able to zoom into a resonance and read values
off a hover label is worth far more than typographic control.

Both consume the same :class:`~si_toolkit.core.sparam.ParameterTrace` objects,
so there is no duplicated arithmetic between them. Only the drawing differs.

Plotly is an optional dependency, pulled in by the ``[gui]`` extra. Nothing in
the library or the command line imports this module, so the core is unaffected
by its absence.

Gaps are meaningful
-------------------
A comparison between files swept over different ranges is ``NaN`` wherever it
is not defined. Plotly is told not to connect across those gaps, so the line
simply stops: a blank stretch on the chart means "no comparison exists here",
which is exactly what it should look like.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from si_toolkit.core.compare import Comparison
from si_toolkit.errors import AnalysisError

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Sequence

    from si_toolkit.core.groupdelay import GroupDelayResult
    from si_toolkit.core.sparam import ParameterTrace

__all__ = [
    "DEFAULT_HEIGHT",
    "HEIGHT_PRESETS",
    "comparison_figure",
    "group_delay_figure",
    "magnitude_figure",
    "phase_figure",
    "shaded_band",
    "tdr_figure",
]

DEFAULT_HEIGHT = 420
"""Chart height in pixels. Deliberately modest: a chart that fills the screen
pushes the numbers it is supposed to be read against off the bottom of it."""

HEIGHT_PRESETS: dict[str, int] = {
    "compact": 300,
    "normal": 420,
    "tall": 620,
    "very_tall": 820,
}
"""Named heights offered in the interface, so a size can be chosen without
typing a pixel count.

Keyed by a stable token rather than by the words shown. The page looks the
label up in :mod:`si_toolkit.i18n` as ``size.<token>`` when it draws the
control, so switching language renames the options without changing which one
is selected."""

_LINE_WIDTH = 1.8


def _layout(figure: go.Figure, *, title: str, xaxis: str, yaxis: str, height: int) -> go.Figure:
    """Apply the styling every chart in the toolkit shares."""
    figure.update_layout(
        title=title or None,
        height=height,
        margin={"l": 70, "r": 25, "t": 50 if title else 20, "b": 80},
        hovermode="x unified",
        # Below the plot, not above it: a horizontal legend at y=1.02 sits in
        # the same strip as the title and the two overlap as soon as there is
        # more than one trace.
        legend={
            "orientation": "h",
            "yanchor": "top",
            "y": -0.18,
            "xanchor": "left",
            "x": 0,
        },
        template="plotly_white",
        dragmode="zoom",
    )
    figure.update_xaxes(
        title_text=xaxis,
        showspikes=True,
        spikemode="across",
        spikethickness=1,
        gridcolor="rgba(0,0,0,0.08)",
    )
    figure.update_yaxes(title_text=yaxis, gridcolor="rgba(0,0,0,0.08)")
    return figure


def _trace_name(trace: ParameterTrace) -> str:
    """Return a legend entry naming both the parameter and its network."""
    return f"{trace.name} · {trace.network_label}"


def _require(items: Sequence[object], what: str) -> None:
    """Raise if there is nothing to draw."""
    if not items:
        msg = f"nothing to plot: no {what} were given"
        raise AnalysisError(msg)


def magnitude_figure(
    traces: Sequence[ParameterTrace],
    *,
    title: str = "",
    as_loss: bool = False,
    height: int = DEFAULT_HEIGHT,
) -> go.Figure:
    """Plot magnitude against frequency, one line per trace.

    Parameters
    ----------
    traces
        Traces to overlay. They need not share a frequency axis: each is drawn
        against its own, which is exactly what makes two files swept over
        different ranges comparable by eye.
    title
        Chart title. Empty leaves it off, which suits a page that already has
        a heading.
    as_loss
        Plot positive loss instead of the negative magnitude in dB, with the
        axis reversed and relabelled so the two conventions cannot be confused.
    height
        Height in pixels.

    Returns
    -------
    plotly.graph_objects.Figure
        A figure ready to hand to Streamlit.

    Raises
    ------
    AnalysisError
        If no traces are given.
    """
    _require(traces, "traces")
    figure = go.Figure()

    for item in traces:
        values = item.loss_db if as_loss else item.magnitude_db
        figure.add_trace(
            go.Scatter(
                x=item.frequency.ghz,
                y=values,
                name=_trace_name(item),
                mode="lines",
                line={"width": _LINE_WIDTH},
                connectgaps=False,
                hovertemplate="%{y:.3f} dB<extra>" + _trace_name(item) + "</extra>",
            )
        )

    _layout(
        figure,
        title=title,
        xaxis="Frequency (GHz)",
        yaxis="Loss (dB)" if as_loss else "Magnitude (dB)",
        height=height,
    )
    if as_loss:
        figure.update_yaxes(autorange="reversed")
    return figure


def phase_figure(
    traces: Sequence[ParameterTrace],
    *,
    title: str = "",
    unwrap: bool = False,
    height: int = DEFAULT_HEIGHT,
) -> go.Figure:
    """Plot phase against frequency.

    Parameters
    ----------
    traces
        Traces to overlay.
    title
        Chart title.
    unwrap
        Plot the continuous phase rather than the wrapped one.
    height
        Height in pixels.

    Returns
    -------
    plotly.graph_objects.Figure
        A figure ready to hand to Streamlit.
    """
    _require(traces, "traces")
    figure = go.Figure()

    for item in traces:
        values = item.unwrapped_phase_deg if unwrap else item.phase_deg
        figure.add_trace(
            go.Scatter(
                x=item.frequency.ghz,
                y=values,
                name=_trace_name(item),
                mode="lines",
                line={"width": _LINE_WIDTH},
                connectgaps=False,
                hovertemplate="%{y:.2f}°<extra>" + _trace_name(item) + "</extra>",
            )
        )

    _layout(
        figure,
        title=title,
        xaxis="Frequency (GHz)",
        yaxis="Phase, unwrapped (deg)" if unwrap else "Phase (deg)",
        height=height,
    )
    if not unwrap:
        figure.update_yaxes(tickvals=[-180, -90, 0, 90, 180], range=[-195, 195])
    return figure


def group_delay_figure(
    results: Sequence[GroupDelayResult],
    *,
    title: str = "",
    height: int = DEFAULT_HEIGHT,
) -> go.Figure:
    """Plot group delay in picoseconds against frequency.

    Parameters
    ----------
    results
        Group delay results to overlay.
    title
        Chart title.
    height
        Height in pixels.

    Returns
    -------
    plotly.graph_objects.Figure
        A figure ready to hand to Streamlit.

    Raises
    ------
    AnalysisError
        If no results are given.
    """
    _require(results, "group delay results")
    figure = go.Figure()

    for result in results:
        name = f"S{result.m}{result.n} · {result.network_label}"
        figure.add_trace(
            go.Scatter(
                x=result.frequency.ghz,
                y=result.picoseconds,
                name=name,
                mode="lines",
                line={"width": _LINE_WIDTH},
                connectgaps=False,
                hovertemplate="%{y:.1f} ps<extra>" + name + "</extra>",
            )
        )

    return _layout(
        figure,
        title=title,
        xaxis="Frequency (GHz)",
        yaxis="Group delay (ps)",
        height=height,
    )


def comparison_figure(
    comparisons: Comparison | Sequence[Comparison],
    *,
    title: str = "",
    height: int = DEFAULT_HEIGHT,
) -> go.Figure:
    """Overlay one or more comparisons, with their differences underneath.

    The upper panel draws every trace on the axis it was measured on, so files
    swept over different ranges sit side by side with nothing resampled.

    The lower panel appears **only when a difference actually exists**. Two
    files that share no sampled frequency have no difference to draw, and an
    empty panel with a caption explaining why is worse than no panel: it
    occupies the space a reader is looking at and says nothing. In that case
    the chart is a single panel and the page says why beside it.

    Parameters
    ----------
    comparisons
        One comparison, or several - one per parameter being compared.
    title
        Chart title. Defaults to naming the parameters and whether
        interpolation was involved.
    height
        Total height in pixels.

    Returns
    -------
    plotly.graph_objects.Figure
        One panel, or two when there is a difference to show.
    """
    items = [comparisons] if isinstance(comparisons, Comparison) else list(comparisons)
    if not items:
        msg = "nothing to plot: no comparisons were given"
        raise AnalysisError(msg)

    show_difference = any(item.has_numeric_difference for item in items)

    if show_difference:
        figure = make_subplots(
            rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.09, row_heights=[0.65, 0.35]
        )
    else:
        figure = go.Figure()

    for item in items:
        for trace in item.traces:
            scatter = go.Scatter(
                x=trace.frequency.ghz,
                y=trace.magnitude_db,
                name=_trace_name(trace),
                mode="lines",
                line={"width": _LINE_WIDTH},
                connectgaps=False,
                hovertemplate="%{y:.3f} dB<extra>" + _trace_name(trace) + "</extra>",
            )
            if show_difference:
                figure.add_trace(scatter, row=1, col=1)
            else:
                figure.add_trace(scatter)

    if show_difference:
        for item in items:
            reference = item.reference.network_label
            union_ghz = item.frequency.ghz
            for label, difference in item.difference_db().items():
                name = f"{item.reference.name}: {label} - {reference}"
                figure.add_trace(
                    go.Scatter(
                        x=union_ghz,
                        y=difference,
                        name=name,
                        mode="lines",
                        line={"width": _LINE_WIDTH},
                        # The gaps are the message: no line, no comparison.
                        connectgaps=False,
                        hovertemplate="%{y:+.3f} dB<extra>" + name + "</extra>",
                    ),
                    row=2,
                    col=1,
                )

    heading = title
    if not heading:
        names = ", ".join(sorted({item.reference.name for item in items}))
        how = " (interpolated)" if any(item.aligned for item in items) else ""
        heading = f"{names} comparison{how}"

    _layout(figure, title=heading, xaxis="Frequency (GHz)", yaxis="Magnitude (dB)", height=height)

    if show_difference:
        figure.update_yaxes(title_text="Magnitude (dB)", row=1, col=1)
        figure.update_yaxes(title_text="Difference (dB)", row=2, col=1)
        figure.update_xaxes(title_text="Frequency (GHz)", row=2, col=1)
        # The two panels share one frequency axis, so it is labelled once, at
        # the bottom. _layout titles the first axis for the single-panel case;
        # left alone it strands a second "Frequency (GHz)" in the gap between
        # the overlay and the difference.
        figure.update_xaxes(title_text=None, row=1, col=1)
        figure.add_hline(y=0.0, line_width=1, line_color="rgba(0,0,0,0.35)", row=2, col=1)
    return figure


def tdr_figure(
    profiles: Sequence[tuple[str, object]],
    *,
    eps_eff: float,
    height: int = DEFAULT_HEIGHT,
    x_max_mm: float | None = None,
) -> go.Figure:
    """Plot impedance profiles over distance.

    ``profiles`` are ``(label, TdrProfile)`` pairs - raw and gated drawn
    together when a gate is on, because a gate is an edit of the data and
    must stay visible as one. The reference impedance is drawn as a quiet
    horizontal line so "matched" has a visual anchor.
    """
    from si_toolkit.core.tdr import TdrProfile, distance_m

    figure = go.Figure()
    z0 = 50.0
    for label, profile in profiles:
        assert isinstance(profile, TdrProfile)
        z0 = profile.z0_ohm
        figure.add_trace(
            go.Scatter(
                x=distance_m(profile.time_s, eps_eff) * 1e3,
                y=profile.z_ohm,
                name=label,
                mode="lines",
                line={"width": _LINE_WIDTH, "dash": "dash" if profile.gated else "solid"},
                hovertemplate="%{x:.2f} mm · %{y:.2f} Ω<extra>" + label + "</extra>",
            )
        )

    _layout(
        figure,
        title="",
        xaxis="Distance (mm)",
        yaxis="Impedance (Ω)",
        height=height,
    )
    figure.add_hline(y=z0, line_width=1, line_color="rgba(0,0,0,0.3)", line_dash="dot")
    if x_max_mm is not None and x_max_mm > 0:
        # Open framed on the structure rather than on the alias-free range,
        # which is metres long and squeezes everything against the axis. The
        # whole profile is still there - zooming out reaches it.
        figure.update_xaxes(range=[0.0, x_max_mm])
    return figure


def shaded_band(figure: go.Figure, low_ghz: float, high_ghz: float) -> go.Figure:
    """Shade the frequency range the files share, on any figure.

    Makes the boundary between "both files measured here" and "only one did"
    visible at a glance, which is otherwise only inferable from where a line
    stops.
    """
    figure.add_vrect(
        x0=low_ghz,
        x1=high_ghz,
        fillcolor="rgba(70,130,180,0.07)",
        line_width=0,
        layer="below",
        annotation_text="shared range",
        annotation_position="top left",
        annotation_font_size=11,
    )
    return figure
