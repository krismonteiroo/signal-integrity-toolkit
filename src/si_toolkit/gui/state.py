"""Logic behind the browser interface, with no Streamlit in it.

Nothing in this module imports Streamlit, touches session state, or renders
anything. It turns the things a user does — open a file, choose a parameter,
narrow the band, ask for a comparison — into calls on the tested core, and
turns whatever comes back, including failures, into values a page can display.

That boundary is the point. A GUI whose behaviour lives inside callbacks can
only be tested by driving the GUI; this one can be tested by calling
functions. It also means the rules the command line enforces are enforced here
too, from the same code: a mismatched frequency grid is refused in the browser
for exactly the reason it is refused in the terminal.

Failures are returned, not raised. A page that renders a list of files cannot
abort because the third one is malformed, so loading yields an outcome
carrying either a network or the sentence explaining why there isn't one.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import skrf

from si_toolkit.core.compare import Comparison, compare
from si_toolkit.core.groupdelay import GroupDelayResult, group_delay
from si_toolkit.core.interpret import Observation, describe_comparison, describe_network
from si_toolkit.core.length import effective_permittivity, physical_length_m
from si_toolkit.core.mixedmode import to_mixed_mode
from si_toolkit.core.models import NetworkFile
from si_toolkit.core.sparam import ParameterTrace, trace
from si_toolkit.core.tdr import TdrProfile, tdr_profile, time_gate
from si_toolkit.errors import AnalysisError, SIToolkitError
from si_toolkit.i18n import DEFAULT_LANGUAGE, Language, translate
from si_toolkit.io.loader import load_network
from si_toolkit.parsing import ParameterSpec
from si_toolkit.report.summary import NetworkSummary, summarize

if TYPE_CHECKING:  # pragma: no cover - imported for type checking only
    from collections.abc import Sequence

__all__ = [
    "ComparisonOutcome",
    "LoadOutcome",
    "available_parameters",
    "band_limited",
    "build_traces",
    "compare_networks",
    "default_pairs",
    "delay_outcome",
    "describe",
    "interpret_comparison",
    "interpret_network",
    "load_bytes",
    "load_path",
    "sample_datasets",
    "summarize_network",
]

_MIN_BAND_POINTS = 2
_SAMPLE_DIR = Path(__file__).resolve().parents[3] / "data" / "synthetic"


@dataclass(frozen=True)
class LoadOutcome:
    """The result of trying to open one file.

    Parameters
    ----------
    name
        The file name as the user knows it, present whether or not it loaded.
    network
        The network, or ``None`` if it could not be read.
    error
        The sentence explaining the failure, or ``None`` on success.
    """

    name: str
    network: NetworkFile | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        """Return whether the file loaded."""
        return self.network is not None


@dataclass(frozen=True)
class ComparisonOutcome:
    """The result of trying to compare several networks.

    An overlay almost always succeeds, since it needs no common axis. What may
    be missing is the *numeric difference*, which exists only at frequencies
    both files sampled. ``interpolation_would_help`` tells the page when
    offering to resample would turn a blank difference into a real one, so the
    choice can be presented rather than demanded.
    """

    comparison: Comparison | None = None
    error: str | None = None
    interpolation_would_help: bool = False

    @property
    def ok(self) -> bool:
        """Return whether a comparison was produced."""
        return self.comparison is not None


def sample_datasets() -> list[Path]:
    """Return the synthetic datasets shipped with the project, if present.

    These let the interface be useful the moment it opens, with no file to
    hand. The list is empty when the package is installed without the
    repository around it, which the page handles by saying so.
    """
    if not _SAMPLE_DIR.is_dir():
        return []
    return sorted(path for path in _SAMPLE_DIR.iterdir() if path.suffix.lower().startswith(".s"))


def load_path(path: str | Path, *, label: str | None = None) -> LoadOutcome:
    """Open a Touchstone file from disk, returning the failure instead of raising."""
    name = Path(path).name
    try:
        return LoadOutcome(name=name, network=load_network(path, label=label))
    except SIToolkitError as exc:
        return LoadOutcome(name=name, error=str(exc))


def load_bytes(name: str, data: bytes, *, label: str | None = None) -> LoadOutcome:
    """Open a Touchstone file the user uploaded.

    The reader works on paths rather than buffers, deliberately: it inspects
    the extension to learn the port count, and re-reads the text to detect the
    option line and records the parser discarded. None of that is possible
    from an in-memory stream alone, so the upload is written to a temporary
    file keeping its original name, and read back through exactly the same
    path as any other file. The browser gets no weaker validation than the
    command line.

    Parameters
    ----------
    name
        Original file name. Its extension is what determines the port count,
        so it has to be preserved.
    data
        Raw bytes of the file.
    label
        Label for plots and reports. Defaults to the file stem.

    Returns
    -------
    LoadOutcome
        The network, or the sentence explaining why there isn't one.
    """
    with tempfile.TemporaryDirectory() as folder:
        staged = Path(folder) / Path(name).name
        try:
            staged.write_bytes(data)
        except OSError as exc:  # pragma: no cover - filesystem failure
            return LoadOutcome(name=name, error=f"could not stage {name}: {exc}")
        outcome = load_path(staged, label=label or Path(name).stem)

    # The temporary file is gone by now, so repoint the network at the name the
    # user recognizes rather than a path under /tmp that no longer exists.
    if outcome.network is not None:
        restored = NetworkFile(
            network=outcome.network.network,
            path=Path(name),
            label=outcome.network.label,
        )
        return LoadOutcome(name=name, network=restored)
    return outcome


def describe(network: NetworkFile, *, language: Language = DEFAULT_LANGUAGE) -> dict[str, str]:
    """Return a short description of a network, for a file list.

    The keys become the column headers of the sidebar table, so they are
    translated; the values are numbers, a label and a unit, so they are not,
    except for the one word that says whether the sweep steps evenly.
    """
    frequency = network.frequency
    return {
        translate("table.label", language): network.label,
        translate("table.ports", language): str(network.n_ports),
        translate("table.points", language): str(frequency.n_points),
        translate("table.start", language): f"{frequency.start_hz / 1e9:g} GHz",
        translate("table.stop", language): f"{frequency.stop_hz / 1e9:g} GHz",
        translate("table.spacing", language): translate(
            "table.uniform" if frequency.is_uniform else "table.non_uniform", language
        ),
        translate("table.z0", language): f"{network.reference_impedance.flat[0].real:g} ohm",
    }


#: Above this port count the full parameter list is not offered. With N ports
#: there are N^2 single-ended parameters and another (N/2)^2 per mixed mode -
#: a 40-port would put 3200 checkboxes on the page - so a large network gets
#: the same cut the report already makes: everything driven from port 1.
#: Deliberately the same threshold as the report's, so the page and the
#: summary tell one story about what "too many to list" means.
MAX_PORTS_TO_OFFER = 8


def parameters_capped(network: NetworkFile) -> bool:
    """Return whether the offered parameter list is a cut, not the matrix."""
    return network.n_ports > MAX_PORTS_TO_OFFER


def available_parameters(network: NetworkFile) -> list[ParameterSpec]:
    """Return the parameters this network can offer, in a sensible order.

    Reflections first, then transmissions, then the mixed-mode parameters
    when the port count is even. Listing what the file actually has avoids
    the commonest GUI failure, which is offering a control that errors when
    used.

    Above :data:`MAX_PORTS_TO_OFFER` ports the list is cut rather than the
    page flooded: every reflection, the transmissions driven from port 1,
    and the first pair's mixed-mode parameters. The full matrix stays
    reachable through the CSV export, and :func:`parameters_capped` tells
    the page to say so.
    """
    ports = range(1, network.n_ports + 1)
    specs = [ParameterSpec(m, m) for m in ports]

    if parameters_capped(network):
        specs += [ParameterSpec(m, 1) for m in ports if m != 1]
    else:
        specs += [ParameterSpec(m, n) for n in ports for m in ports if m != n]

    if network.n_ports >= _MIN_BAND_POINTS and network.n_ports % 2 == 0:
        last_pair = 1 if parameters_capped(network) else network.n_ports // 2
        pairs = range(1, last_pair + 1)
        for mode in ("dd", "cc", "cd", "dc"):
            specs += [ParameterSpec(m, n, mode) for n in pairs for m in pairs]
    return specs


def default_pairs(network: NetworkFile) -> list[tuple[int, int]]:
    """Return the default differential pairing: consecutive ports."""
    return [(i, i + 1) for i in range(1, network.n_ports, 2)]


def band_limited(network: NetworkFile, low_hz: float, high_hz: float) -> NetworkFile:
    """Return the network restricted to a frequency band.

    This narrows the data itself, not merely the view, so a worst case quoted
    afterwards is the worst case *in that band*. Reading a number off a zoomed
    plot and reporting it as a band figure is a common way to be wrong; making
    the band part of the analysis removes the gap.

    Parameters
    ----------
    network
        The network to restrict.
    low_hz, high_hz
        Inclusive band edges in hertz.

    Returns
    -------
    NetworkFile
        A new network holding only the points inside the band. The original is
        returned unchanged when the band already covers it.

    Raises
    ------
    AnalysisError
        If fewer than two points fall inside the band.
    """
    frequency = network.frequency
    inside = (frequency.hz >= low_hz) & (frequency.hz <= high_hz)
    kept = int(np.count_nonzero(inside))

    if kept == frequency.n_points:
        return network
    if kept < _MIN_BAND_POINTS:
        msg = (
            f"{low_hz / 1e9:g} to {high_hz / 1e9:g} GHz contains {kept} point(s) of "
            f"'{network.label}', which needs at least {_MIN_BAND_POINTS} to analyse"
        )
        raise AnalysisError(msg)

    sliced = skrf.Network(
        frequency=skrf.Frequency.from_f(frequency.hz[inside], unit="hz"),
        s=network.s_matrix[inside],
        z0=network.reference_impedance[inside],
        name=network.label,
    )
    return NetworkFile(network=sliced, path=network.path, label=network.label)


def summarize_network(
    network: NetworkFile, *, language: Language = DEFAULT_LANGUAGE
) -> NetworkSummary:
    """Return the same summary the command line prints.

    ``language`` reaches only the notes. Leave it at the default when the
    summary is on its way into a file, so an export reads the same wherever
    it ends up.
    """
    return summarize(network, language=language)


def build_traces(
    network: NetworkFile,
    specs: Sequence[ParameterSpec],
    *,
    pairs: Sequence[tuple[int, int]] | None = None,
) -> list[ParameterTrace]:
    """Turn chosen parameters into traces, converting to mixed-mode as needed.

    The conversion happens once even when several mixed-mode parameters are
    requested, which matters on a page that redraws on every interaction.

    Raises
    ------
    AnalysisError
        If a mixed-mode parameter is asked of a network that cannot provide
        one, or the pairing is invalid.
    PortIndexError
        If a parameter names a port or pair the network does not have.
    """
    traces: list[ParameterTrace] = []
    mixed = None

    for spec in specs:
        if spec.mode is None:
            traces.append(trace(network, spec.m, spec.n))
            continue
        if mixed is None:
            mixed = to_mixed_mode(network, pairs=pairs)
        traces.append(mixed.trace(spec.mode, spec.m, spec.n))
    return traces


def delay_outcome(
    network: NetworkFile, spec: ParameterSpec, *, strict: bool = True
) -> tuple[GroupDelayResult | None, str | None]:
    """Return the group delay of one parameter, or the reason there isn't one.

    Mixed-mode parameters are refused: the conversion produces a set of
    parameters rather than a network, and group delay is defined here on a
    network's S-parameter.
    """
    if spec.mode is not None:
        return (None, f"group delay is not available for {spec.label}")
    try:
        return (group_delay(network, spec.m, spec.n, strict=strict), None)
    except SIToolkitError as exc:
        return (None, str(exc))


def compare_networks(
    networks: Sequence[NetworkFile],
    spec: ParameterSpec,
    *,
    interpolate: bool = False,
) -> ComparisonOutcome:
    """Compare one parameter across networks.

    The overlay does not need a common axis, so this succeeds for files swept
    over different ranges or with different step sizes. The numeric difference
    may still be blank, in part or entirely, and when resampling would supply
    one the outcome says so instead of the page demanding it up front.
    """
    if spec.mode is not None:
        return ComparisonOutcome(
            error=(
                f"comparison works on single-ended parameters; {spec.label} is "
                f"mixed-mode. Compare the single-ended parameters, or view the "
                f"mixed-mode response one file at a time."
            )
        )

    try:
        result = compare(networks, spec.m, spec.n, align="interpolate" if interpolate else "none")
    except SIToolkitError as exc:
        return ComparisonOutcome(error=str(exc))

    return ComparisonOutcome(
        comparison=result,
        interpolation_would_help=(
            not result.aligned
            and not result.has_numeric_difference
            and result.overlap_hz is not None
        ),
    )


def interpret_network(
    network: NetworkFile,
    *,
    output: int = 2,
    input_port: int = 1,
    language: Language = DEFAULT_LANGUAGE,
) -> list[Observation]:
    """Return the written reading of one network, or nothing if it fails.

    A description is a convenience, not a result. If some part of it cannot be
    produced the page should still show the chart and the numbers, so a
    failure here returns an empty list rather than propagating.
    """
    try:
        return describe_network(network, output=output, input_port=input_port, language=language)
    except SIToolkitError:
        return []


@dataclass(frozen=True)
class GeometryValues:
    """One settled state of the delay-permittivity-length triangle.

    The three are bound by one relation, length = c * delay / sqrt(eps), so
    only two are ever independent; this holds a triple that satisfies it.
    """

    delay_ps: float
    eps_eff: float
    length_mm: float


#: What the permittivity field shows before anybody has typed in it: FR-4
#: territory, and visibly a guess rather than a measurement.
DEFAULT_EPS_EFF = 4.0

#: The variables of the geometry relation, in the order the card shows them.
GEOMETRY_VARIABLES = ("delay", "eps", "length")


def path_delay_s(network: NetworkFile, output: int = 2, input_port: int = 1) -> float | None:
    """Return the mean group delay of one path, or ``None`` if unusable.

    ``None`` covers both a one-port (no transmission to have a delay) and a
    path whose "delay" is an artefact of its nulls rather than a propagation.
    """
    try:
        delay = group_delay(network, output, input_port, strict=False).mean_s
    except SIToolkitError:
        return None
    return delay if delay > 0 else None


def solve_geometry(
    *,
    fixed: str,
    edited: str | None,
    delay_ps: float | None,
    eps_eff: float | None,
    length_mm: float | None,
    fallback_delay_ps: float | None = None,
) -> GeometryValues:
    """Settle the triangle after one edit, holding one variable fixed.

    One relation binds three variables, so a consistent state needs one of
    them pinned: the pinned one and the edited one are taken as given, and
    the remaining one is recomputed. ``edited`` of ``None`` means "nothing
    was typed, re-settle" - after a change of file, for instance - in which
    case the conventional free variable is treated as the given one.

    Nonsense input falls back rather than raising: this runs on every
    keystroke of a number field, and a half-typed value is the normal case.
    """
    if fixed not in GEOMETRY_VARIABLES:
        fixed = "delay"
    if edited not in GEOMETRY_VARIABLES or edited == fixed:
        edited = "eps" if fixed != "eps" else "delay"

    # Sanitize: a cleared or impossible field counts as absent.
    delay = float(delay_ps) if delay_ps is not None and delay_ps > 0 else None
    eps = float(eps_eff) if eps_eff is not None and eps_eff >= 1.0 else None
    length = float(length_mm) if length_mm is not None and length_mm > 0 else None

    if delay is None:
        delay = fallback_delay_ps if fallback_delay_ps and fallback_delay_ps > 0 else 100.0
    if eps is None:
        eps = DEFAULT_EPS_EFF

    unknown = next(name for name in GEOMETRY_VARIABLES if name not in (fixed, edited))

    if unknown == "length" or length is None:
        # Either length is the one to find, or it is needed but absent -
        # in both cases deriving it from delay and eps is the sound move.
        length = physical_length_m(delay * 1e-12, eps) * 1e3

    if unknown == "eps":
        eps = effective_permittivity(delay * 1e-12, length / 1e3)
    elif unknown == "delay":
        # delay = length * sqrt(eps) / c, the relation read the third way.
        delay = (length / 1e3) * eps**0.5 / 299_792_458.0 * 1e12

    return GeometryValues(
        delay_ps=round(delay, 3), eps_eff=round(eps, 3), length_mm=round(length, 3)
    )


@dataclass(frozen=True)
class TdrOutcome:
    """A computed TDR, or the reason there is not one."""

    raw: TdrProfile | None = None
    gated: TdrProfile | None = None
    error: str | None = None


def tdr_outcome(
    network: NetworkFile,
    spec: ParameterSpec,
    *,
    eps_eff: float,
    window: str = "kaiser",
    beta: float = 6.0,
    gate_mode: str = "off",
    gate_start_mm: float | None = None,
    gate_stop_mm: float | None = None,
    rolloff_ps: float = 25.0,
    resample: bool = False,
) -> TdrOutcome:
    """Compute the impedance profile the TDR chart shows.

    The gate is given in millimetres - what the chart's axis shows - and
    converted to two-way time with the same permittivity the axis uses.
    Raw and gated are both returned when a gate is on, because a gate is an
    edit of the data and the page draws them together.
    """
    try:
        traces = build_traces(network, [spec])
        profile = tdr_profile(
            network.frequency.hz,
            traces[0].values,
            z0_ohm=float(network.reference_impedance.flat[0].real),
            window=window,
            beta=beta,
            resample=resample,
        )
    except SIToolkitError as error:
        return TdrOutcome(error=str(error))

    if gate_mode not in ("reject", "keep"):
        return TdrOutcome(raw=profile)
    if gate_start_mm is None or gate_stop_mm is None or gate_stop_mm <= gate_start_mm:
        return TdrOutcome(raw=profile)

    try:
        to_seconds = 2.0 * eps_eff**0.5 / 299_792_458.0 / 1e3  # mm -> two-way s
        gated = time_gate(
            profile,
            start_s=float(gate_start_mm) * to_seconds,
            stop_s=float(gate_stop_mm) * to_seconds,
            mode=gate_mode,
            rolloff_s=max(float(rolloff_ps), 0.0) * 1e-12,
        )
    except SIToolkitError as error:
        return TdrOutcome(raw=profile, error=str(error))
    return TdrOutcome(raw=profile, gated=gated)


def interpret_comparison(
    comparison: Comparison, *, language: Language = DEFAULT_LANGUAGE
) -> list[Observation]:
    """Return the written reading of a comparison, or nothing if it fails."""
    try:
        return describe_comparison(comparison, language=language)
    except SIToolkitError:
        return []
