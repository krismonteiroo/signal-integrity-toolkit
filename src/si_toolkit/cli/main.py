"""The ``si-tool`` command-line entry point.

This module only builds the argument parser, dispatches to a command, and
turns an exception into a message. Keeping error handling in one place is what
lets every analysis in the package raise a descriptive
:class:`~si_toolkit.errors.SIToolkitError` and trust it will reach the user as
a sentence rather than a traceback.

Exit codes follow the usual convention: ``0`` on success, ``1`` when the
toolkit refuses to do something or cannot read a file, and ``2`` when argparse
rejects the command line itself.
"""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from si_toolkit import __version__
from si_toolkit.cli.commands import run_analyze, run_compare, run_plot, run_report
from si_toolkit.errors import SIToolkitError
from si_toolkit.parsing import ArgumentError, ParameterSpec, parse_pairs, parse_parameter

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Sequence
    from typing import TextIO

__all__ = ["build_parser", "main"]

_EPILOG = """
examples:
  si-tool analyze data/synthetic/line_lossy_10mm.s2p
  si-tool compare data/synthetic/line_ideal_10mm.s2p data/synthetic/line_lossy_10mm.s2p
  si-tool plot data/synthetic/line_mismatched_50mm.s2p --parameter S11 --kind magnitude
  si-tool plot data/synthetic/coupled_pair_30mm.s4p --parameter Sdd21
  si-tool report data/synthetic/line_lossy_10mm.s2p --output-dir out

conventions:
  Return loss and insertion loss are reported positive for a passive device, so
  a larger return loss is a better match. Insertion loss includes mismatch loss
  as well as dissipation. Group delay is -(1/2pi) d(phase)/df, in picoseconds.
  Frequencies are read and stored in hertz whatever unit the file declares.
"""


def _parameter(text: str) -> ParameterSpec:
    """Adapt :func:`parse_parameter` to argparse's error reporting."""
    try:
        return parse_parameter(text)
    except ArgumentError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    """Build the full command-line parser.

    Returns
    -------
    argparse.ArgumentParser
        The parser, with one subcommand per analysis.
    """
    parser = argparse.ArgumentParser(
        prog="si-tool",
        description=(
            "Analyse Touchstone files: S-parameters, return and insertion loss, "
            "group delay, mixed-mode conversion, and comparison between networks."
        ),
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"si-tool {__version__}")

    subcommands = parser.add_subparsers(dest="command", metavar="command", required=True)

    analyze = subcommands.add_parser(
        "analyze",
        help="summarize one file: worst match, loss and delay",
        description="Reduce one Touchstone file to the numbers usually quoted about it.",
    )
    analyze.add_argument("file", help="path to a Touchstone file")
    analyze.add_argument("--json", metavar="PATH", help="also write the summary as JSON")
    analyze.set_defaults(handler=run_analyze)

    compare = subcommands.add_parser(
        "compare",
        help="overlay one parameter across several files",
        description=(
            "Compare one S-parameter across several files. Files swept over "
            "different ranges or step sizes are overlaid as they are, each on its "
            "own axis, with nothing resampled. The numeric difference is reported "
            "only at frequencies both files actually sampled, and is blank "
            "elsewhere. Use --interpolate to resample onto a shared axis when a "
            "difference is wanted and the sweeps do not line up."
        ),
    )
    compare.add_argument(
        "files", nargs="+", help="two or more Touchstone files; the first is the reference"
    )
    compare.add_argument(
        "--parameter",
        type=_parameter,
        default=ParameterSpec(2, 1),
        metavar="NAME",
        help="parameter to compare, such as S21 or S11 (default: S21)",
    )
    compare.add_argument(
        "--interpolate",
        action="store_true",
        help=(
            "resample onto the coarsest shared axis so a difference can be computed "
            "where the sweeps do not share frequencies; off by default, since it "
            "invents the points between the ones that were measured"
        ),
    )
    compare.add_argument(
        "--coords",
        choices=["polar", "cart"],
        default="polar",
        help=(
            "interpolate magnitude and unwrapped phase (polar, the default) or the "
            "real and imaginary parts (cart)"
        ),
    )
    compare.add_argument(
        "--kind",
        choices=["linear", "quadratic", "cubic"],
        default="linear",
        help="interpolation order (default: linear)",
    )
    compare.add_argument("--csv", metavar="PATH", help="write the compared traces as CSV")
    compare.add_argument("--plot", metavar="PATH", help="write an overlay plot as PNG")
    compare.set_defaults(handler=run_compare)

    plot = subcommands.add_parser(
        "plot",
        help="plot parameters of one file",
        description="Plot magnitude, phase or group delay of one or more parameters.",
    )
    plot.add_argument("file", help="path to a Touchstone file")
    plot.add_argument(
        "--parameter",
        dest="parameters",
        type=_parameter,
        action="append",
        metavar="NAME",
        help=(
            "parameter to plot; repeat to overlay several. Mixed-mode names such as "
            "Sdd21 trigger the conversion automatically (default: S21)"
        ),
    )
    plot.add_argument(
        "--kind",
        choices=["magnitude", "phase", "groupdelay"],
        default="magnitude",
        help="what to plot (default: magnitude)",
    )
    plot.add_argument(
        "--output", metavar="PATH", help="destination PNG (default: alongside the label)"
    )
    plot.add_argument(
        "--loss",
        action="store_true",
        help="plot positive loss instead of negative magnitude in dB",
    )
    plot.add_argument("--unwrap", action="store_true", help="plot continuous phase")
    plot.add_argument(
        "--pair",
        dest="pair_text",
        action="append",
        metavar="A,B",
        help=(
            "port pair for mixed-mode conversion, repeated once per pair, as in "
            "--pair 1,2 --pair 3,4 (default: consecutive ports)"
        ),
    )
    plot.add_argument(
        "--allow-coarse",
        action="store_true",
        help="compute group delay even when the sweep is too coarse to resolve the phase",
    )
    plot.set_defaults(handler=run_plot)

    report = subcommands.add_parser(
        "report",
        help="write a folder of summary, data and plots",
        description="Produce a complete report folder for one file.",
    )
    report.add_argument("file", help="path to a Touchstone file")
    report.add_argument(
        "--output-dir",
        default="out",
        metavar="DIR",
        help="where to write the report folder (default: out)",
    )
    report.set_defaults(handler=run_report)

    return parser


def main(argv: Sequence[str] | None = None, out: TextIO | None = None) -> int:
    """Run the command line.

    Parameters
    ----------
    argv
        Arguments to parse. Defaults to ``sys.argv[1:]``.
    out
        Stream to write results to. Defaults to ``sys.stdout``. Supplying one
        is what lets the tests assert on output without capturing a process.

    Returns
    -------
    int
        The process exit code: 0 on success, 1 on a refused or failed
        analysis.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    stream = out if out is not None else sys.stdout

    try:
        # Inside the guard: a malformed --pair is an ArgumentError like any other.
        _apply_defaults(args)
        exit_code: int = args.handler(args, stream)
    except SIToolkitError as exc:
        print(f"si-tool: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"si-tool: could not write output: {exc}", file=sys.stderr)
        return 1
    return exit_code


def _apply_defaults(args: argparse.Namespace) -> None:
    """Fill in the defaults argparse cannot express directly.

    ``--parameter`` uses ``append``, which cannot carry a default without that
    default surviving alongside anything the user supplies, so it is applied
    here instead. The port pairing is converted from text at the same point so
    a malformed value is reported before any file is read.
    """
    if hasattr(args, "parameters") and not args.parameters:
        args.parameters = [ParameterSpec(2, 1)]
    if hasattr(args, "pair_text"):
        args.pairs = parse_pairs(args.pair_text)


if __name__ == "__main__":  # pragma: no cover - exercised through the console script
    raise SystemExit(main())
