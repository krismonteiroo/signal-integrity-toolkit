"""Tests for the interactive chart layer.

These assert structure, not pixels: how many traces a figure carries, what the
axes are called, that the height asked for is the height set, and above all
that gaps are preserved rather than bridged. A chart that silently joins a
line across a region where no comparison exists would undo the whole point of
reporting blanks.

Marked ``gui`` because Plotly arrives with the optional extra.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("plotly", reason="needs the optional [gui] extra")

from si_toolkit.core.compare import compare
from si_toolkit.core.groupdelay import group_delay
from si_toolkit.core.models import NetworkFile
from si_toolkit.core.reference import uniform_line_network
from si_toolkit.core.sparam import trace
from si_toolkit.errors import AnalysisError
from si_toolkit.io.loader import load_network
from si_toolkit.viz import interactive

pytestmark = pytest.mark.gui

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"


@pytest.fixture
def ideal() -> NetworkFile:
    """Return the lossless matched 10 mm line."""
    return load_network(DATA_DIR / "line_ideal_10mm.s2p")


@pytest.fixture
def lossy() -> NetworkFile:
    """Return the lossy 10 mm line."""
    return load_network(DATA_DIR / "line_lossy_10mm.s2p")


# ------------------------------------------------------------- magnitude


def test_one_line_per_trace(ideal: NetworkFile, lossy: NetworkFile) -> None:
    figure = interactive.magnitude_figure([trace(ideal, 2, 1), trace(lossy, 2, 1)])

    assert len(figure.data) == 2
    assert figure.layout.yaxis.title.text == "Magnitude (dB)"
    assert figure.layout.xaxis.title.text == "Frequency (GHz)"


def test_each_trace_is_drawn_on_its_own_frequencies(ideal: NetworkFile) -> None:
    """The x values must be the file's own, not a resampled axis."""
    figure = interactive.magnitude_figure([trace(ideal, 2, 1)])

    assert figure.data[0].x == pytest.approx(ideal.frequency.ghz)


def test_loss_mode_relabels_and_reverses_the_axis(lossy: NetworkFile) -> None:
    figure = interactive.magnitude_figure([trace(lossy, 2, 1)], as_loss=True)

    assert figure.layout.yaxis.title.text == "Loss (dB)"
    assert figure.layout.yaxis.autorange == "reversed"


def test_height_is_what_was_asked_for(lossy: NetworkFile) -> None:
    """The size control only works if the figure honours it."""
    figure = interactive.magnitude_figure([trace(lossy, 2, 1)], height=640)

    assert figure.layout.height == 640


def test_the_default_height_is_modest() -> None:
    """A chart that fills the screen pushes the numbers off the bottom of it."""
    assert interactive.DEFAULT_HEIGHT <= 500
    assert set(interactive.HEIGHT_PRESETS) >= {"compact", "normal", "tall"}
    assert interactive.HEIGHT_PRESETS["compact"] < interactive.HEIGHT_PRESETS["tall"]


def test_plotting_nothing_is_an_error() -> None:
    with pytest.raises(AnalysisError, match="no traces"):
        interactive.magnitude_figure([])
    with pytest.raises(AnalysisError, match="no group delay"):
        interactive.group_delay_figure([])


# ----------------------------------------------------------------- phase


def test_wrapped_phase_pins_the_axis(lossy: NetworkFile) -> None:
    figure = interactive.phase_figure([trace(lossy, 2, 1)])

    assert list(figure.layout.yaxis.tickvals) == [-180, -90, 0, 90, 180]


def test_unwrapped_phase_lets_the_axis_run(lossy: NetworkFile) -> None:
    figure = interactive.phase_figure([trace(lossy, 2, 1)], unwrap=True)

    assert "unwrapped" in figure.layout.yaxis.title.text
    assert figure.layout.yaxis.tickvals is None


# ----------------------------------------------------------- group delay


def test_group_delay_is_in_picoseconds(ideal: NetworkFile) -> None:
    figure = interactive.group_delay_figure([group_delay(ideal, 2, 1)])

    assert figure.layout.yaxis.title.text == "Group delay (ps)"
    assert figure.data[0].y[0] == pytest.approx(63.289, abs=1e-3)


# ------------------------------------------------------------ comparison


def test_comparison_has_an_overlay_and_a_difference_panel(
    ideal: NetworkFile, lossy: NetworkFile
) -> None:
    figure = interactive.comparison_figure(compare([ideal, lossy], 2, 1))

    assert len(figure.data) == 3  # two overlays plus one difference
    assert figure.layout.yaxis.title.text == "Magnitude (dB)"
    assert figure.layout.yaxis2.title.text == "Difference (dB)"


def test_gaps_are_never_bridged(ideal: NetworkFile, lossy: NetworkFile) -> None:
    """Joining a line across a blank region would hide that nothing is known there."""
    figure = interactive.comparison_figure(compare([ideal, lossy], 2, 1))

    assert all(item.connectgaps is False for item in figure.data)


def test_an_undefined_difference_leaves_the_panel_out_entirely() -> None:
    """An empty panel occupies the space a reader is looking at and says nothing."""
    fine = NetworkFile(
        uniform_line_network(
            np.arange(1, 401, dtype=np.float64) * 50e6, length_m=0.01, eps_eff=3.6
        ),
        Path("fine.s2p"),
        label="fine",
    )
    offset = NetworkFile(
        uniform_line_network(
            np.arange(1, 301, dtype=np.float64) * 50e6 + 25e6, length_m=0.01, eps_eff=3.6
        ),
        Path("offset.s2p"),
        label="offset",
    )
    comparison = compare([fine, offset], 2, 1)

    figure = interactive.comparison_figure(comparison)

    assert not comparison.has_numeric_difference
    # One panel, not two: there is no second axis to put a difference on.
    assert len(figure.data) == 2, "only the two overlays, no difference trace"
    assert figure.layout.yaxis.title.text == "Magnitude (dB)"


def test_the_difference_carries_its_blanks_onto_the_chart(
    ideal: NetworkFile, lossy: NetworkFile
) -> None:
    half = NetworkFile(lossy.network[::2], Path("half.s2p"), label="half")
    comparison = compare([ideal, half], 2, 1)

    figure = interactive.comparison_figure(comparison)
    difference = np.asarray(figure.data[-1].y, dtype=float)

    assert np.isnan(difference).any()
    assert np.isfinite(difference).any()


def test_the_title_says_when_interpolation_was_used(ideal: NetworkFile, lossy: NetworkFile) -> None:
    half = NetworkFile(lossy.network[::2], Path("half.s2p"), label="half")

    figure = interactive.comparison_figure(compare([ideal, half], 2, 1, align="interpolate"))

    assert "interpolated" in figure.layout.title.text


def test_the_shared_range_can_be_shaded(ideal: NetworkFile, lossy: NetworkFile) -> None:
    figure = interactive.comparison_figure(compare([ideal, lossy], 2, 1))

    interactive.shaded_band(figure, 5.0, 10.0)

    assert len(figure.layout.shapes) >= 1


def test_the_shared_frequency_axis_is_labelled_once(ideal: NetworkFile, lossy: NetworkFile) -> None:
    """Two panels, one axis: a second title lands in the gap between them.

    ``_layout`` names the x axis for the single-panel case. When a difference
    panel is added the axis is shared and belongs to the lower panel, so the
    upper one must give its title up.
    """
    figure = interactive.comparison_figure(compare([ideal, lossy], 2, 1))

    titled = [
        figure.layout[name].title.text
        for name in figure.layout.to_plotly_json()
        if name.startswith("xaxis") and figure.layout[name].title.text
    ]

    assert titled == ["Frequency (GHz)"], f"the axis is titled {len(titled)} times"
