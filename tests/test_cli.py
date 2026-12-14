"""Tests for the command-line interface.

``main`` takes the argument list and the output stream as parameters, so these
call it directly instead of spawning a process. That keeps the suite fast and
lets a failure point at the line that produced the wrong output rather than at
a subprocess whose stdout did not match.

The four invocations documented in the README are each exercised end to end,
so the documentation cannot drift away from what the tool does.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pytest

from si_toolkit import __version__
from si_toolkit.cli.main import build_parser, main
from si_toolkit.core.reference import uniform_line_network
from si_toolkit.parsing import ArgumentError, ParameterSpec, parse_pairs, parse_parameter

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"
IDEAL = str(DATA_DIR / "line_ideal_10mm.s2p")
LOSSY = str(DATA_DIR / "line_lossy_10mm.s2p")
MISMATCHED = str(DATA_DIR / "line_mismatched_50mm.s2p")
COUPLED = str(DATA_DIR / "coupled_pair_30mm.s4p")


def run(*argv: str) -> tuple[int, str]:
    """Run the CLI and return its exit code and captured output."""
    stream = io.StringIO()
    code = main(list(argv), out=stream)
    return code, stream.getvalue()


# -------------------------------------------------------------- parsing


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("S21", ParameterSpec(2, 1)),
        ("s21", ParameterSpec(2, 1)),
        (" S11 ", ParameterSpec(1, 1)),
        ("S43", ParameterSpec(4, 3)),
        ("Sdd21", ParameterSpec(2, 1, "dd")),
        ("SCD21", ParameterSpec(2, 1, "cd")),
        ("Sdc11", ParameterSpec(1, 1, "dc")),
        ("S(10,1)", ParameterSpec(10, 1)),
        ("S10,1", ParameterSpec(10, 1)),
    ],
)
def test_parameter_names_are_parsed(text: str, expected: ParameterSpec) -> None:
    assert parse_parameter(text) == expected


@pytest.mark.parametrize("text", ["", "S", "Sxy21", "S1", "S211", "hello", "S0,1"])
def test_bad_parameter_names_are_rejected(text: str) -> None:
    with pytest.raises(ArgumentError):
        parse_parameter(text)


def test_parameter_labels_round_trip() -> None:
    for text in ("S21", "Sdd21", "S(10,1)"):
        assert parse_parameter(text).label == text


def test_mixed_mode_is_flagged() -> None:
    assert parse_parameter("Sdd21").is_mixed_mode
    assert not parse_parameter("S21").is_mixed_mode


def test_pairs_are_parsed() -> None:
    assert parse_pairs(["1,2", "3,4"]) == [(1, 2), (3, 4)]
    assert parse_pairs(None) is None
    assert parse_pairs([]) is None


@pytest.mark.parametrize("text", ["1", "1,2,3", "a,b", "0,1"])
def test_bad_pairs_are_rejected(text: str) -> None:
    with pytest.raises(ArgumentError):
        parse_pairs([text])


# --------------------------------------------------------------- shape


def test_help_lists_every_command() -> None:
    text = build_parser().format_help()

    for command in ("analyze", "compare", "plot", "report"):
        assert command in text


def test_help_states_the_sign_conventions() -> None:
    """A tool that reports loss must say which way it signs it."""
    text = build_parser().format_help()

    assert "positive for a passive device" in text
    assert "mismatch loss" in text


def test_version_is_reported() -> None:
    with pytest.raises(SystemExit) as caught:
        main(["--version"])

    assert caught.value.code == 0
    assert __version__


def test_no_command_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as caught:
        main([])

    assert caught.value.code == 2


# ------------------------------------------------------------- analyze


def test_analyze_prints_the_headline_numbers() -> None:
    code, text = run("analyze", MISMATCHED)

    assert code == 0
    assert "line_mismatched_50mm" in text
    assert "8.30 dB" in text
    assert "400 points" in text


def test_analyze_states_its_conventions() -> None:
    _, text = run("analyze", LOSSY)

    assert "positive for a passive" in text
    assert "mismatch loss" in text


def test_analyze_names_the_db_floor_rather_than_printing_it() -> None:
    """A perfectly matched port must not be reported as 300 dB of return loss."""
    _, text = run("analyze", IDEAL)

    assert "300" not in text
    assert "no reflection at all" in text


def test_analyze_writes_json_when_asked(tmp_path: Path) -> None:
    destination = tmp_path / "summary.json"

    code, text = run("analyze", LOSSY, "--json", str(destination))
    payload = json.loads(destination.read_text(encoding="utf-8"))

    assert code == 0
    assert str(destination) in text
    assert payload["label"] == "line_lossy_10mm"
    assert payload["transmission"][0]["insertion_loss_at_stop_db"] == pytest.approx(
        1.0908, abs=1e-3
    )


def test_analyze_reports_a_missing_file_without_a_traceback(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, _ = run("analyze", "no_such_file.s2p")
    errors = capsys.readouterr().err  # read once: a second call returns nothing

    assert code == 1
    assert "not found" in errors
    assert "Traceback" not in errors


# ------------------------------------------------------------- compare


def test_compare_reports_the_deviation() -> None:
    code, text = run("compare", IDEAL, LOSSY)

    assert code == 0
    assert "line_ideal_10mm" in text
    assert "1.091 dB worst" in text
    assert "none, every trace on its own axis" in text


def test_compare_handles_mismatched_axes_without_refusing() -> None:
    """Different sweeps are overlaid; only the numeric difference is limited."""
    code, text = run("compare", IDEAL, COUPLED)

    assert code == 0
    assert "none, every trace on its own axis" in text
    assert "Difference defined at" in text


def test_compare_says_when_no_difference_is_definable(tmp_path: Path) -> None:
    """Two sweeps sharing no sampled frequency produce a blank difference.

    The step sizes here are chosen so the grids never coincide, which is the
    normal situation between two instruments and the reason the difference has
    to be allowed to be empty.
    """
    offset = _write_offset_sweep(tmp_path)

    code, text = run("compare", IDEAL, str(offset))

    assert code == 0
    assert "share no sampled frequency" in text
    assert "--interpolate" in text


def test_compare_can_still_interpolate_on_request(tmp_path: Path) -> None:
    offset = _write_offset_sweep(tmp_path)

    code, text = run("compare", IDEAL, str(offset), "--interpolate")

    assert code == 0
    assert "coarsest shared axis" in text
    assert "dB worst" in text


def _write_offset_sweep(tmp_path: Path) -> Path:
    """Write a line swept on a grid that shares no frequency with the shipped ones."""
    # Offset by half of the shipped 50 MHz step, so the two grids interleave
    # and never land on the same frequency, which is the usual situation
    # between two instruments.
    f_hz = np.arange(1, 301, dtype=np.float64) * 50e6 + 25e6
    network = uniform_line_network(f_hz, length_m=0.010, eps_eff=3.6, name="offset")
    network.write_touchstone("offset", dir=str(tmp_path), form="ri")
    return tmp_path / "offset.s2p"


def test_compare_interpolates_when_told_to() -> None:
    code, text = run("compare", IDEAL, COUPLED, "--parameter", "S21", "--interpolate")

    assert code == 0
    assert "coarsest" in text


def test_compare_writes_csv_and_plot(tmp_path: Path) -> None:
    csv_path = tmp_path / "compare.csv"
    png_path = tmp_path / "compare.png"

    code, text = run("compare", IDEAL, LOSSY, "--csv", str(csv_path), "--plot", str(png_path))

    assert code == 0
    assert csv_path.exists()
    assert png_path.read_bytes()[:4] == b"\x89PNG"
    assert "Wrote" in text


def test_compare_rejects_a_mixed_mode_parameter(capsys: pytest.CaptureFixture[str]) -> None:
    """Mixed-mode results are not networks, so the message points at 'plot'."""
    code, _ = run("compare", COUPLED, COUPLED, "--parameter", "Sdd21")

    assert code == 1
    assert "si-tool plot" in capsys.readouterr().err


# ---------------------------------------------------------------- plot


def test_plot_writes_a_png(tmp_path: Path) -> None:
    destination = tmp_path / "s11.png"

    code, text = run("plot", MISMATCHED, "--parameter", "S11", "--output", str(destination))

    assert code == 0
    assert destination.read_bytes()[:4] == b"\x89PNG"
    assert str(destination) in text


def test_plot_overlays_repeated_parameters(tmp_path: Path) -> None:
    destination = tmp_path / "both.png"

    code, _ = run(
        "plot", MISMATCHED, "--parameter", "S11", "--parameter", "S21", "--output", str(destination)
    )

    assert code == 0
    assert destination.exists()


def test_plot_defaults_to_s21(tmp_path: Path) -> None:
    destination = tmp_path / "default.png"

    code, _ = run("plot", LOSSY, "--output", str(destination))

    assert code == 0
    assert destination.exists()


@pytest.mark.parametrize("kind", ["magnitude", "phase", "groupdelay"])
def test_every_plot_kind_works(tmp_path: Path, kind: str) -> None:
    destination = tmp_path / f"{kind}.png"

    code, _ = run("plot", LOSSY, "--kind", kind, "--output", str(destination))

    assert code == 0
    assert destination.exists()


def test_plot_converts_to_mixed_mode_when_the_name_asks(tmp_path: Path) -> None:
    destination = tmp_path / "sdd21.png"

    code, _ = run("plot", COUPLED, "--parameter", "Sdd21", "--output", str(destination))

    assert code == 0
    assert destination.exists()


def test_plot_accepts_an_explicit_pairing(tmp_path: Path) -> None:
    destination = tmp_path / "paired.png"

    code, _ = run(
        "plot",
        COUPLED,
        "--parameter",
        "Sdd21",
        "--pair",
        "1,3",
        "--pair",
        "2,4",
        "--output",
        str(destination),
    )

    assert code == 0
    assert destination.exists()


def test_plot_reports_a_bad_pairing(capsys: pytest.CaptureFixture[str]) -> None:
    code, _ = run("plot", COUPLED, "--parameter", "Sdd21", "--pair", "1-3")

    assert code == 1
    assert "port pair" in capsys.readouterr().err


def test_group_delay_of_a_mixed_mode_parameter_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, _ = run("plot", COUPLED, "--parameter", "Sdd21", "--kind", "groupdelay")

    assert code == 1
    assert "not available" in capsys.readouterr().err


# -------------------------------------------------------------- report


def test_report_writes_a_complete_folder(tmp_path: Path) -> None:
    code, text = run("report", LOSSY, "--output-dir", str(tmp_path))
    folder = tmp_path / "line_lossy_10mm"

    assert code == 0
    assert (folder / "summary.json").exists()
    assert (folder / "sparameters.csv").exists()
    assert (folder / "reflection.png").exists()
    assert (folder / "transmission.png").exists()
    assert (folder / "group_delay.png").exists()
    assert "Wrote 6 files" in text


def test_report_of_a_one_port_skips_transmission_plots(tmp_path: Path) -> None:
    """A one-port has nothing to transmit, so those plots must not be attempted."""
    code, _ = run("report", str(DATA_DIR / "termination_60ohm.s1p"), "--output-dir", str(tmp_path))
    folder = tmp_path / "termination_60ohm"

    assert code == 0
    assert (folder / "reflection.png").exists()
    assert not (folder / "transmission.png").exists()


def test_report_of_a_four_port_covers_every_port(tmp_path: Path) -> None:
    code, text = run("report", COUPLED, "--output-dir", str(tmp_path))

    assert code == 0
    assert "Worst return loss, port 4" in text
    assert (tmp_path / "coupled_pair_30mm" / "sparameters.csv").exists()
