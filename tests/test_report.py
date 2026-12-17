"""Tests for summaries, exporters and plots.

Plot tests check that a figure is produced with the structure asked for and
that it lands on disk as a real PNG. They do not compare images: a pixel
comparison breaks on every matplotlib release without ever catching a wrong
number, and the numbers are tested where they are computed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure

from si_toolkit.core.compare import compare
from si_toolkit.core.groupdelay import group_delay
from si_toolkit.core.models import NetworkFile
from si_toolkit.core.reference import uniform_line_network
from si_toolkit.core.sparam import trace
from si_toolkit.errors import AnalysisError
from si_toolkit.io.loader import load_network
from si_toolkit.report.exporters import (
    network_to_dataframe,
    traces_to_dataframe,
    write_csv,
    write_json,
    write_summary_json,
)
from si_toolkit.report.summary import summarize, worst_case_table
from si_toolkit.viz.plots import (
    plot_comparison,
    plot_group_delay,
    plot_magnitude,
    plot_phase,
    save_figure,
)

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"


@pytest.fixture
def ideal_line() -> NetworkFile:
    """Return the lossless matched 10 mm line."""
    return load_network(DATA_DIR / "line_ideal_10mm.s2p")


@pytest.fixture
def lossy_line() -> NetworkFile:
    """Return the lossy 10 mm line."""
    return load_network(DATA_DIR / "line_lossy_10mm.s2p")


@pytest.fixture
def mismatched_line() -> NetworkFile:
    """Return the rippled 75 ohm 50 mm line."""
    return load_network(DATA_DIR / "line_mismatched_50mm.s2p")


# ------------------------------------------------------------- summary


def test_summary_reports_the_sweep(lossy_line: NetworkFile) -> None:
    result = summarize(lossy_line)

    assert result.label == "line_lossy_10mm"
    assert result.n_ports == 2
    assert result.n_points == 400
    assert result.uniform_sweep
    assert result.reference_impedance_ohm == pytest.approx(50.0)


def test_summary_finds_the_worst_match_and_where_it_happens(
    mismatched_line: NetworkFile,
) -> None:
    """The worst return loss is the smallest one, and its frequency is reported."""
    port = summarize(mismatched_line).ports[0]

    assert port.worst_return_loss_db == pytest.approx(8.299, abs=1e-2)
    assert 0.5e9 < port.worst_at_hz < 20e9
    assert port.mean_return_loss_db > port.worst_return_loss_db


def test_summary_reports_loss_at_the_top_of_the_band(lossy_line: NetworkFile) -> None:
    path = summarize(lossy_line).paths[0]

    assert path.insertion_loss_at_stop_db == pytest.approx(1.091, abs=1e-3)
    assert path.worst_insertion_loss_db == pytest.approx(1.091, abs=1e-3)


def test_summary_includes_group_delay(ideal_line: NetworkFile) -> None:
    path = summarize(ideal_line).paths[0]

    assert path.mean_group_delay_s is not None
    assert path.mean_group_delay_s == pytest.approx(63.289e-12, abs=1e-15)
    assert path.group_delay_note is None


def test_summary_covers_every_path_of_a_two_port(lossy_line: NetworkFile) -> None:
    result = summarize(lossy_line)

    assert len(result.ports) == 2
    assert {(p.output, p.input) for p in result.paths} == {(2, 1), (1, 2)}


def test_summary_of_a_four_port_covers_all_twelve_paths() -> None:
    result = summarize(load_network(DATA_DIR / "coupled_pair_30mm.s4p"))

    assert len(result.ports) == 4
    assert len(result.paths) == 12


def test_a_large_network_is_summarized_partially_and_says_so(lossy_line: NetworkFile) -> None:
    """The guard against combinatorial blow-up must announce itself, not hide."""
    result = summarize(lossy_line, max_ports=1)

    assert any("only the paths driven from port 1" in note for note in result.notes)
    assert len(result.paths) == 1


def test_a_path_whose_delay_cannot_be_computed_records_the_reason() -> None:
    """A coarse sweep must not make the whole summary fail."""
    f_hz = np.arange(1, 40, dtype=np.float64) * 1e9
    coarse = NetworkFile(
        uniform_line_network(f_hz, length_m=0.080, eps_eff=3.6), Path("coarse.s2p")
    )

    path = summarize(coarse).paths[0]

    assert path.mean_group_delay_s is None
    assert path.group_delay_note is not None
    assert "too coarse" in path.group_delay_note


def test_summary_serializes_with_its_conventions(lossy_line: NetworkFile) -> None:
    """A number without its sign convention can be read backwards."""
    payload = summarize(lossy_line).to_dict()

    assert payload["conventions"]["return_loss_db"].startswith("-20*log10")
    assert "mismatch loss" in payload["conventions"]["insertion_loss_db"]
    assert payload["frequency"]["points"] == 400


def test_worst_case_table_is_printable(mismatched_line: NetworkFile) -> None:
    rows = worst_case_table(summarize(mismatched_line))
    rendered = dict(rows)

    assert "File" in rendered
    assert "Ports" in rendered
    assert any("Worst return loss" in name for name, _ in rows)
    assert all(isinstance(value, str) for _, value in rows)


# ----------------------------------------------------------- exporters


def test_traces_export_four_columns_each(lossy_line: NetworkFile) -> None:
    frame = traces_to_dataframe([trace(lossy_line, 2, 1), trace(lossy_line, 1, 1)])

    assert list(frame.columns)[:2] == ["frequency_hz", "frequency_ghz"]
    assert {"S21_db", "S21_deg", "S21_re", "S21_im"} <= set(frame.columns)
    assert {"S11_db", "S11_deg", "S11_re", "S11_im"} <= set(frame.columns)
    assert len(frame) == 400


def test_columns_are_prefixed_when_several_networks_are_exported(
    ideal_line: NetworkFile, lossy_line: NetworkFile
) -> None:
    """Two networks in one table would otherwise both claim the column S21_db."""
    frame = traces_to_dataframe([trace(ideal_line, 2, 1), trace(lossy_line, 2, 1)])

    assert "line_ideal_10mm_S21_db" in frame.columns
    assert "line_lossy_10mm_S21_db" in frame.columns


def test_exported_values_match_the_source(lossy_line: NetworkFile) -> None:
    frame = traces_to_dataframe([trace(lossy_line, 2, 1)])
    values = lossy_line.s(2, 1)

    assert frame["S21_re"].to_numpy() == pytest.approx(np.real(values))
    assert frame["S21_im"].to_numpy() == pytest.approx(np.imag(values))
    assert frame["frequency_ghz"].to_numpy() == pytest.approx(lossy_line.frequency.hz / 1e9)


def test_a_whole_network_exports_every_parameter(lossy_line: NetworkFile) -> None:
    frame = network_to_dataframe(lossy_line)

    assert len(frame.columns) == 2 + 4 * 4  # frequency pair plus four parameters
    assert len(frame) == 400


def test_traces_on_different_axes_cannot_share_a_table(lossy_line: NetworkFile) -> None:
    coupled = load_network(DATA_DIR / "coupled_pair_30mm.s4p")

    with pytest.raises(AnalysisError, match="not on the same frequency axis"):
        traces_to_dataframe([trace(lossy_line, 2, 1), trace(coupled, 2, 1)])


def test_exporting_nothing_is_an_error() -> None:
    with pytest.raises(AnalysisError, match="no traces"):
        traces_to_dataframe([])


def test_csv_round_trips(tmp_path: Path, lossy_line: NetworkFile) -> None:
    """The file on disk must reproduce the numbers, not just exist."""
    frame = traces_to_dataframe([trace(lossy_line, 2, 1)])

    written = write_csv(frame, tmp_path / "nested" / "out.csv")
    reloaded = pd.read_csv(written)

    assert written.exists()
    assert list(reloaded.columns) == list(frame.columns)
    assert reloaded["S21_db"].to_numpy() == pytest.approx(frame["S21_db"].to_numpy(), rel=1e-8)


def test_json_round_trips(tmp_path: Path) -> None:
    written = write_json({"value": np.float64(1.5), "count": np.int64(3)}, tmp_path / "x.json")

    assert json.loads(written.read_text(encoding="utf-8")) == {"value": 1.5, "count": 3}


def test_json_refuses_what_it_cannot_encode(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="not JSON serializable"):
        write_json({"bad": object()}, tmp_path / "x.json")


def test_summary_json_is_written_and_returned(tmp_path: Path, lossy_line: NetworkFile) -> None:
    written, summary = write_summary_json(lossy_line, tmp_path / "summary.json")
    payload = json.loads(written.read_text(encoding="utf-8"))

    assert summary.label == "line_lossy_10mm"
    assert payload["label"] == "line_lossy_10mm"
    assert payload["transmission"][0]["parameter"] in {"S21", "S12"}


# --------------------------------------------------------------- plots


def test_magnitude_plot_draws_one_line_per_trace(
    ideal_line: NetworkFile, lossy_line: NetworkFile
) -> None:
    figure = plot_magnitude([trace(ideal_line, 2, 1), trace(lossy_line, 2, 1)])
    axes = figure.axes[0]

    assert isinstance(figure, Figure)
    assert len(axes.lines) == 2
    assert axes.get_xlabel() == "Frequency (GHz)"
    assert axes.get_ylabel() == "Magnitude (dB)"


def test_loss_plot_relabels_and_inverts_the_axis(lossy_line: NetworkFile) -> None:
    """Plotting positive loss must say so, and read downwards like an IL plot."""
    axes = plot_magnitude([trace(lossy_line, 2, 1)], as_loss=True).axes[0]
    low, high = axes.get_ylim()

    assert axes.get_ylabel() == "Loss (dB)"
    assert low > high


def test_phase_plot_pins_the_axis_when_wrapped(lossy_line: NetworkFile) -> None:
    axes = plot_phase([trace(lossy_line, 2, 1)]).axes[0]

    assert list(axes.get_yticks()) == [-180, -90, 0, 90, 180]
    assert axes.get_ylabel() == "Phase (deg)"


def test_unwrapped_phase_plot_lets_the_axis_run(lossy_line: NetworkFile) -> None:
    axes = plot_phase([trace(lossy_line, 2, 1)], unwrap=True).axes[0]

    assert "unwrapped" in axes.get_ylabel()
    assert axes.get_ylim()[0] < -360


def test_group_delay_plot_uses_picoseconds(ideal_line: NetworkFile) -> None:
    axes = plot_group_delay([group_delay(ideal_line, 2, 1)]).axes[0]

    assert axes.get_ylabel() == "Group delay (ps)"
    delay_ps = np.asarray(axes.lines[0].get_ydata(), dtype=float)
    assert delay_ps[0] == pytest.approx(63.289, abs=1e-3)


def test_comparison_plot_has_an_overlay_and_a_difference_panel(
    ideal_line: NetworkFile, lossy_line: NetworkFile
) -> None:
    figure = plot_comparison(compare([ideal_line, lossy_line], 2, 1))
    top, bottom = figure.axes

    assert len(top.lines) == 2
    assert bottom.get_ylabel() == "Difference (dB)"
    assert len(bottom.lines) == 2  # one difference plus the zero reference line


def test_comparison_plot_says_when_it_interpolated() -> None:
    fine = NetworkFile(
        uniform_line_network(
            np.arange(1, 401, dtype=np.float64) * 50e6, length_m=0.01, eps_eff=3.6
        ),
        Path("fine.s2p"),
        label="fine",
    )
    offset = NetworkFile(
        uniform_line_network(
            np.arange(1, 301, dtype=np.float64) * 40e6, length_m=0.01, eps_eff=3.6
        ),
        Path("offset.s2p"),
        label="offset",
    )

    figure = plot_comparison(compare([fine, offset], 2, 1, align="interpolate"))

    assert "interpolated" in figure.axes[0].get_title()


def test_plotting_nothing_is_an_error() -> None:
    with pytest.raises(AnalysisError, match="no traces"):
        plot_magnitude([])
    with pytest.raises(AnalysisError, match="no group delay"):
        plot_group_delay([])


def test_figures_save_as_real_png_files(tmp_path: Path, lossy_line: NetworkFile) -> None:
    """Headless saving must work without a display or an MPLBACKEND setting."""
    figure = plot_magnitude([trace(lossy_line, 2, 1)])

    written = save_figure(figure, tmp_path / "plots" / "magnitude.png")

    assert written.exists()
    assert written.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert written.stat().st_size > 10_000


# -------------------------------------------- group delay near a null


def test_ripple_dominated_by_a_null_is_qualified_not_hidden() -> None:
    """Group delay goes wild at a transmission null; the summary must say so.

    The headline ripple is still reported, because silently discarding points
    is how a tool stops being trustworthy. Alongside it the summary gives the
    ripple over the points that carry real signal, and names the difference.
    """
    network = load_network(DATA_DIR / "resonator_stub_10ghz.s2p")

    path = summarize(network).paths[0]

    assert path.group_delay_ripple_s is not None
    assert path.group_delay_ripple_strong_s is not None
    assert path.group_delay_ripple_strong_s < path.group_delay_ripple_s
    assert path.group_delay_note is not None
    assert "carries no usable information" in path.group_delay_note


def test_a_clean_path_is_not_qualified(lossy_line: NetworkFile) -> None:
    """A line with no null must not collect a warning it does not deserve."""
    path = summarize(lossy_line).paths[0]

    assert path.group_delay_note is None
    assert path.group_delay_ripple_strong_s is None


def test_the_qualified_ripple_reaches_the_printed_table() -> None:
    network = load_network(DATA_DIR / "resonator_stub_10ghz.s2p")
    rows = dict(worst_case_table(summarize(network)))

    assert "where |S21| > -20 dB" in rows["Group delay, S21"]


def test_the_qualified_ripple_reaches_the_json() -> None:
    network = load_network(DATA_DIR / "resonator_stub_10ghz.s2p")
    payload = summarize(network).to_dict()

    assert payload["transmission"][0]["group_delay_ripple_strong_signal_ps"] is not None


# ------------------------------- exporting a comparison with blanks


def test_a_comparison_exports_on_the_union_axis(
    ideal_line: NetworkFile, lossy_line: NetworkFile
) -> None:
    from si_toolkit.report.exporters import comparison_to_dataframe

    frame = comparison_to_dataframe(compare([ideal_line, lossy_line], 2, 1))

    assert list(frame.columns)[:2] == ["frequency_hz", "frequency_ghz"]
    assert "line_ideal_10mm_db" in frame.columns
    assert "line_lossy_10mm_db" in frame.columns
    assert "line_lossy_10mm_minus_line_ideal_10mm_db" in frame.columns
    assert len(frame) == 400


def test_cells_are_empty_where_a_file_has_no_sample(ideal_line: NetworkFile) -> None:
    """The gaps must survive into the file, not be filled or dropped."""
    from si_toolkit.report.exporters import comparison_to_dataframe

    half = NetworkFile(ideal_line.network[::2], Path("half.s2p"), label="half")
    frame = comparison_to_dataframe(compare([ideal_line, half], 2, 1))

    assert frame["line_ideal_10mm_db"].notna().all()
    assert frame["half_db"].isna().sum() == 200
    assert frame["half_minus_line_ideal_10mm_db"].isna().sum() == 200


def test_the_csv_writes_blanks_rather_than_zeros(tmp_path: Path, ideal_line: NetworkFile) -> None:
    """A zero would read as a measured value; an empty field cannot."""
    from si_toolkit.report.exporters import comparison_to_dataframe

    half = NetworkFile(ideal_line.network[::2], Path("half.s2p"), label="half")
    written = write_csv(
        comparison_to_dataframe(compare([ideal_line, half], 2, 1)), tmp_path / "c.csv"
    )

    lines = written.read_text(encoding="utf-8").splitlines()

    # Slicing [::2] keeps the first point, so row 1 is shared and row 2 is not.
    shared_row = lines[1].split(",")
    unshared_row = lines[2].split(",")

    assert "" not in shared_row, "both files sampled this frequency"
    assert "" in unshared_row, "only one file sampled this frequency"

    empty_fields = sum(line.split(",").count("") for line in lines[1:])
    assert empty_fields == 400, "200 blank magnitudes plus 200 blank differences"

    reloaded = pd.read_csv(written)
    assert reloaded["half_db"].isna().sum() == 200


# --------------------------------------------------- the table in Portuguese


def test_the_worst_case_table_is_labelled_in_the_language_asked_for(
    mismatched_line: NetworkFile,
) -> None:
    """The headline table is the first thing read, so its labels must move."""
    rendered = dict(worst_case_table(summarize(mismatched_line), language="pt"))

    assert "Arquivo" in rendered
    assert "Portas" in rendered
    assert "Impedância de referência" in rendered
    assert "File" not in rendered


def test_the_table_keeps_its_values_across_languages(
    mismatched_line: NetworkFile,
) -> None:
    """Only the labels move. A number that changed with the flag would be a bug."""
    summary = summarize(mismatched_line)

    english = worst_case_table(summary, language="en")
    portuguese = worst_case_table(summary, language="pt")

    assert len(english) == len(portuguese)
    for (_, left), (_, right) in zip(english, portuguese, strict=True):
        assert re.findall(r"[-+]?\d+(?:\.\d+)?", left) == re.findall(r"[-+]?\d+(?:\.\d+)?", right)


def test_parameter_names_are_not_translated(mismatched_line: NetworkFile) -> None:
    """S21 is S21 in both languages, and so is group delay."""
    names = [name for name, _ in worst_case_table(summarize(mismatched_line), language="pt")]

    assert any("S21" in name for name in names)
    assert any(name.startswith("Group delay") for name in names)
    assert any("Insertion loss" in name for name in names)


def test_the_table_defaults_to_english(mismatched_line: NetworkFile) -> None:
    """The command line prints this, and must keep printing what it printed."""
    summary = summarize(mismatched_line)

    assert worst_case_table(summary) == worst_case_table(summary, language="en")


def test_a_summary_written_to_json_stays_english() -> None:
    """An export is archive-facing: its wording must not follow a browser setting.

    The notes are the only prose in the summary, so they are the only thing a
    language could leak into. Asking for Portuguese explicitly proves the
    default path is not merely untested but actually separate.
    """
    # A sweep that steps unevenly is the simplest way to earn a note.
    # Spelled out: newer numpy infers floating[Any] here, and the readers
    # take float64. CI runs a newer numpy than this machine, which is how
    # the difference surfaced.
    hz = np.concatenate([np.arange(1, 51) * 50e6, np.arange(26, 51) * 200e6], dtype=np.float64)
    uneven = NetworkFile(
        uniform_line_network(hz, length_m=0.01, eps_eff=3.6),
        Path("uneven.s2p"),
        label="uneven",
    )

    english = summarize(uneven)
    portuguese = summarize(uneven, language="pt")

    assert english.notes, "this fixture is meant to produce a note"
    assert portuguese.notes != english.notes
    assert "não" in " ".join(portuguese.notes)
    assert summarize(uneven).to_dict()["notes"] == english.notes
