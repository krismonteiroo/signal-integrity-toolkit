"""What each subcommand actually does.

Each function takes already-parsed arguments and a stream to write to, and
returns a process exit code. Nothing here calls :func:`sys.exit` or touches
``sys.stdout`` directly, which is what makes the commands testable by calling
them rather than by spawning a subprocess, and what lets the output be captured
and asserted on.

Errors are not caught here. Every analysis raises a
:class:`~si_toolkit.errors.SIToolkitError` carrying a sentence about what went
wrong, and :mod:`si_toolkit.cli.main` turns that into a message and an exit
code in one place.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from si_toolkit.core.compare import compare
from si_toolkit.core.groupdelay import GroupDelayResult, group_delay
from si_toolkit.core.mixedmode import to_mixed_mode
from si_toolkit.core.sparam import ParameterTrace, trace
from si_toolkit.errors import AnalysisError
from si_toolkit.io.loader import load_network, load_networks
from si_toolkit.report.exporters import (
    comparison_to_dataframe,
    network_to_dataframe,
    write_csv,
    write_json,
)
from si_toolkit.report.summary import summarize, worst_case_table
from si_toolkit.viz.plots import (
    plot_comparison,
    plot_group_delay,
    plot_magnitude,
    plot_phase,
    save_figure,
)

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    import argparse
    from typing import TextIO

    from si_toolkit.core.models import NetworkFile
    from si_toolkit.parsing import ParameterSpec

__all__ = ["run_analyze", "run_compare", "run_plot", "run_report"]

_LABEL_WIDTH = 38


def run_analyze(args: argparse.Namespace, out: TextIO) -> int:
    """Summarize one file and print its headline numbers.

    Writes the same summary as JSON when ``--json`` is given.
    """
    network = load_network(args.file)
    summary = summarize(network)

    _print_heading(out, f"Analysis of {network.label}")
    for name, value in worst_case_table(summary):
        out.write(f"  {name:<{_LABEL_WIDTH}}{value}\n")

    for note in summary.notes:
        out.write(f"\n  Note: {note}\n")

    _print_conventions(out)

    if args.json is not None:
        written = write_json(summary.to_dict(), args.json)
        out.write(f"\n  Wrote {written}\n")

    return 0


def run_compare(args: argparse.Namespace, out: TextIO) -> int:
    """Compare one parameter across several files."""
    networks = load_networks(args.files)
    spec: ParameterSpec = args.parameter

    if spec.is_mixed_mode:
        msg = (
            f"'compare' works on single-ended parameters; {spec.label} is mixed-mode. "
            f"Use 'si-tool plot --parameter {spec.label}' on each file instead."
        )
        raise AnalysisError(msg)

    result = compare(
        networks,
        spec.m,
        spec.n,
        align="interpolate" if args.interpolate else "none",
        coords=args.coords,
        kind=args.kind,
    )

    _print_heading(out, f"Comparison of {spec.label} across {len(result)} networks")
    out.write(f"  Reference{'':<{_LABEL_WIDTH - 9}}{result.reference.network_label}\n")
    out.write(
        f"  {'Frequency axis':<{_LABEL_WIDTH}}"
        f"{result.frequency.start_hz / 1e9:g} to {result.frequency.stop_hz / 1e9:g} GHz, "
        f"{len(result.frequency)} points\n"
    )
    out.write(
        f"  {'Resampling':<{_LABEL_WIDTH}}"
        f"{result.method if result.aligned else 'none, every trace on its own axis'}\n"
    )
    out.write(
        f"  {'Difference defined at':<{_LABEL_WIDTH}}"
        f"{result.defined_points} of {len(result.frequency)} frequencies\n"
    )

    if not result.has_numeric_difference:
        out.write(
            "\n  These files share no sampled frequency, so no difference between\n"
            "  them is defined anywhere. The overlay is still valid: every trace is\n"
            "  drawn where it was actually measured. Pass --interpolate to resample\n"
            "  onto the coarsest shared axis and obtain a difference.\n"
        )
    else:
        out.write("\n  Deviation from the reference, where it is defined:\n")
        worst = result.worst_difference_db()
        rms = result.rms_difference_db()
        for label in worst:
            peak, mean = worst[label], rms[label]
            if peak is None or mean is None:
                out.write(f"    {label:<{_LABEL_WIDTH}}no frequency shared with the reference\n")
            else:
                out.write(f"    {label:<{_LABEL_WIDTH}}{peak:7.3f} dB worst, {mean:6.3f} dB rms\n")

    if args.csv is not None:
        # The union-grid export, so files on different axes still produce a
        # table, with empty cells wherever a file has no sample.
        out.write(f"\n  Wrote {write_csv(comparison_to_dataframe(result), args.csv)}\n")
    if args.plot is not None:
        out.write(f"  Wrote {save_figure(plot_comparison(result), args.plot)}\n")

    return 0


def run_plot(args: argparse.Namespace, out: TextIO) -> int:
    """Plot one or more parameters of one file."""
    network = load_network(args.file)
    specs: list[ParameterSpec] = args.parameters
    destination = Path(args.output) if args.output else Path(f"{network.label}_{args.kind}.png")

    if args.kind == "groupdelay":
        results = [_group_delay_for(network, spec, strict=not args.allow_coarse) for spec in specs]
        figure = plot_group_delay(results, title=f"Group delay - {network.label}")
    else:
        traces = [_trace_for(network, spec, args) for spec in specs]
        if args.kind == "phase":
            figure = plot_phase(traces, title=f"Phase - {network.label}", unwrap=args.unwrap)
        else:
            figure = plot_magnitude(traces, title=f"Magnitude - {network.label}", as_loss=args.loss)

    written = save_figure(figure, destination)
    out.write(f"Wrote {written}\n")
    return 0


def run_report(args: argparse.Namespace, out: TextIO) -> int:
    """Produce a folder holding the summary, the full data and the standard plots."""
    network = load_network(args.file)
    output_dir = Path(args.output_dir) / network.label
    summary = summarize(network)

    written: list[Path] = [
        write_json(summary.to_dict(), output_dir / "summary.json"),
        write_csv(network_to_dataframe(network), output_dir / "sparameters.csv"),
    ]

    reflections = [trace(network, port, port) for port in range(1, network.n_ports + 1)]
    written.append(
        save_figure(
            plot_magnitude(reflections, title=f"Reflection - {network.label}"),
            output_dir / "reflection.png",
        )
    )

    if network.n_ports > 1:
        transmissions = [trace(network, m, 1) for m in range(2, network.n_ports + 1)]
        written.append(
            save_figure(
                plot_magnitude(transmissions, title=f"Transmission - {network.label}"),
                output_dir / "transmission.png",
            )
        )
        written.append(
            save_figure(
                plot_phase(transmissions, title=f"Transmission phase - {network.label}"),
                output_dir / "phase.png",
            )
        )

        delays = _delays_for_report(network)
        if delays:
            written.append(
                save_figure(
                    plot_group_delay(delays, title=f"Group delay - {network.label}"),
                    output_dir / "group_delay.png",
                )
            )
        else:
            summary.notes.append(
                "no group delay plot: the sweep is too coarse to resolve the phase"
            )

    _print_heading(out, f"Report for {network.label}")
    for name, value in worst_case_table(summary):
        out.write(f"  {name:<{_LABEL_WIDTH}}{value}\n")

    out.write(f"\n  Wrote {len(written)} files to {output_dir}{chr(10)}")
    for path in written:
        out.write(f"    {path.name}\n")

    for note in summary.notes:
        out.write(f"\n  Note: {note}\n")

    return 0


def _trace_for(
    network: NetworkFile, spec: ParameterSpec, args: argparse.Namespace
) -> ParameterTrace:
    """Extract one trace, converting to mixed-mode first when the name asks for it."""
    if spec.mode is not None:
        mixed = to_mixed_mode(network, pairs=args.pairs)
        return mixed.trace(spec.mode, spec.m, spec.n)
    return trace(network, spec.m, spec.n)


def _group_delay_for(
    network: NetworkFile, spec: ParameterSpec, *, strict: bool
) -> GroupDelayResult:
    """Compute group delay for one requested parameter."""
    if spec.is_mixed_mode:
        msg = (
            f"group delay of {spec.label} is not available: mixed-mode results are not "
            f"networks, so convert and export them instead"
        )
        raise AnalysisError(msg)
    return group_delay(network, spec.m, spec.n, strict=strict)


def _delays_for_report(network: NetworkFile) -> list[GroupDelayResult]:
    """Return the delays a report can show, skipping paths that cannot be resolved."""
    delays: list[GroupDelayResult] = []
    for m in range(2, network.n_ports + 1):
        try:
            delays.append(group_delay(network, m, 1))
        except AnalysisError:
            continue
    return delays


def _print_heading(out: TextIO, text: str) -> None:
    """Write a underlined heading."""
    out.write(f"\n{text}\n{'-' * len(text)}\n")


def _print_conventions(out: TextIO) -> None:
    """State the sign conventions alongside any number that depends on them."""
    out.write(
        "\n  Conventions: return loss and insertion loss are positive for a passive\n"
        "  device (larger return loss is a better match). Insertion loss includes\n"
        "  mismatch loss, not only dissipation. Group delay is -(1/2pi) dphase/df.\n"
    )
