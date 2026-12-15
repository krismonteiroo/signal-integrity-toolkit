"""Generate the synthetic Touchstone datasets shipped with the toolkit.

Run from the repository root::

    python 01__generate_datasets.py

The physics lives in :mod:`si_toolkit.core.reference`, which is covered by the
test suite and cross-checked against scikit-rf's own transmission-line media.
This script only declares the parameters of each dataset, writes the Touchstone
files, and regenerates ``01_datasets.md`` so the documented assumptions and the
data can never drift apart.

Everything here is deterministic: no random numbers are involved, so rerunning
the script reproduces identical content. Line endings are the one thing that
varies, because scikit-rf writes the files in text mode and so emits CRLF on
Windows and LF on Linux; ``.gitattributes`` declares these files ``eol=lf``, so
git stores and checks out the same bytes either way and a regenerated file
hashes identically to the committed one.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import skrf

from si_toolkit.core.reference import (
    SPEED_OF_LIGHT,
    coupled_pair_network,
    propagation_constant,
    shunt_stub_network,
    stepped_line_network,
    termination_network,
    uniform_line_network,
)

OUTPUT_DIR = Path("data/synthetic")
DOC_PATH = Path("01_datasets.md")

# --------------------------------------------------------------------------
# Common assumptions
#
# A package or printed-circuit interconnect operating to 20 GHz. The effective
# permittivity corresponds to a stripline in a mid-loss organic laminate; the
# same value is used for every dataset so the results can be compared.
# --------------------------------------------------------------------------
EPS_EFF = 3.6
REFERENCE_IMPEDANCE = 50.0
TAN_DELTA = 0.02
CONDUCTOR_LOSS = 3.256e-5  # Np / (m * sqrt(Hz))

#: Two-port sweep: 50 MHz to 20 GHz in 50 MHz steps.
F_TWO_PORT = np.arange(1, 401, dtype=np.float64) * 50e6
#: Four-port sweep: half the density, to keep the .s4p file small.
F_FOUR_PORT = np.arange(1, 201, dtype=np.float64) * 100e6


@dataclass(frozen=True)
class Dataset:
    """One generated Touchstone file and the sentence that explains it."""

    filename: str
    network: skrf.Network
    purpose: str
    assumptions: tuple[str, ...]
    expectations: tuple[tuple[str, str], ...]


def phase_velocity(eps_eff: float = EPS_EFF) -> float:
    """Return the phase velocity in m/s for the common dielectric."""
    return SPEED_OF_LIGHT / float(np.sqrt(eps_eff))


def delay_ps(length_m: float) -> float:
    """Return the one-way propagation delay of a line, in picoseconds."""
    return length_m / phase_velocity() * 1e12


def build_datasets() -> list[Dataset]:
    """Build every dataset together with its documented expectations."""
    vp = phase_velocity()

    ideal_length = 0.010
    ideal = uniform_line_network(
        F_TWO_PORT,
        length_m=ideal_length,
        eps_eff=EPS_EFF,
        z_c=REFERENCE_IMPEDANCE,
        name="line_ideal_10mm",
    )

    lossy = uniform_line_network(
        F_TWO_PORT,
        length_m=ideal_length,
        eps_eff=EPS_EFF,
        z_c=REFERENCE_IMPEDANCE,
        tan_delta=TAN_DELTA,
        conductor_loss=CONDUCTOR_LOSS,
        name="line_lossy_10mm",
    )
    alpha_top = propagation_constant(
        np.array([F_TWO_PORT[-1]]),
        eps_eff=EPS_EFF,
        tan_delta=TAN_DELTA,
        conductor_loss=CONDUCTOR_LOSS,
    ).real[0]

    mismatch_length = 0.050
    mismatch_z = 75.0
    mismatched = uniform_line_network(
        F_TWO_PORT,
        length_m=mismatch_length,
        eps_eff=EPS_EFF,
        z_c=mismatch_z,
        name="line_mismatched_50mm",
    )
    reflection = (mismatch_z - REFERENCE_IMPEDANCE) / (mismatch_z + REFERENCE_IMPEDANCE)
    peak_reflection = 2 * reflection / (1 + reflection**2)

    coupled_length = 0.030
    z_even, z_odd = 60.0, 40.0
    coupled = coupled_pair_network(
        F_FOUR_PORT,
        length_m=coupled_length,
        eps_eff=EPS_EFF,
        z_even=z_even,
        z_odd=z_odd,
        name="coupled_pair_30mm",
    )

    null_hz = 10e9
    stub_length = vp / (4 * null_hz)
    stub = shunt_stub_network(
        F_TWO_PORT,
        stub_length_m=stub_length,
        eps_eff=EPS_EFF,
        z_stub=REFERENCE_IMPEDANCE,
        tan_delta=TAN_DELTA,
        conductor_loss=CONDUCTOR_LOSS,
        name="resonator_stub_10ghz",
    )

    load_z = 60.0
    termination = termination_network(F_TWO_PORT, z_load=load_z, name="termination_60ohm")
    load_reflection = (load_z - REFERENCE_IMPEDANCE) / (load_z + REFERENCE_IMPEDANCE)

    # The TDR reference pair. Lossless on purpose: the plateau impedances and
    # the step positions then have exact closed forms for the tests to pin.
    stair_sections = [(50.0, 0.010), (75.0, 0.015), (50.0, 0.010)]
    stepped = stepped_line_network(
        F_TWO_PORT, stair_sections, eps_eff=EPS_EFF, name="line_stepped_z"
    )
    connector_sections = [(40.0, 0.0015), (50.0, 0.0085), (75.0, 0.015), (50.0, 0.010)]
    stepped_connector = stepped_line_network(
        F_TWO_PORT,
        connector_sections,
        eps_eff=EPS_EFF,
        name="line_stepped_z_connector",
    )

    return [
        Dataset(
            filename="line_ideal_10mm.s2p",
            network=ideal,
            purpose=(
                "A lossless, perfectly matched 10 mm line. The reference case with an "
                "exactly known answer: it is a pure delay, so group delay must come out "
                "flat and insertion loss must be zero at every frequency."
            ),
            assumptions=(
                f"Characteristic impedance {REFERENCE_IMPEDANCE:.0f} ohm, equal to the "
                f"port reference impedance, so there is no reflection at all.",
                "Lossless: no conductor loss and no dielectric loss.",
                f"Effective permittivity {EPS_EFF}, constant with frequency.",
            ),
            expectations=(
                ("S11", "identically zero"),
                ("Insertion loss", "0.000 dB at every frequency"),
                ("Group delay", f"{delay_ps(ideal_length):.3f} ps, flat"),
                ("S21 phase slope", f"-360 deg per {vp / ideal_length / 1e9:.3f} GHz"),
            ),
        ),
        Dataset(
            filename="line_lossy_10mm.s2p",
            network=lossy,
            purpose=(
                "The same matched 10 mm line with realistic loss. Used to exercise "
                "insertion loss against a closed form, and as the 'measured' side of "
                "the comparison example against the ideal line."
            ),
            assumptions=(
                f"Dielectric loss tangent {TAN_DELTA}, giving attenuation proportional "
                f"to frequency.",
                f"Skin-effect coefficient {CONDUCTOR_LOSS:.3e} Np/(m*sqrt(Hz)), giving "
                f"attenuation proportional to the square root of frequency.",
                "Still perfectly matched, so loss appears only in S21 and S11 stays "
                "zero. This isolates dissipation from mismatch.",
                "The loss model is not causality-corrected: a constant loss tangent "
                "and a constant permittivity do not satisfy the Kramers-Kronig "
                "relations, so this file is not a valid reference for a time-domain "
                "transform.",
            ),
            expectations=(
                ("S11", "identically zero"),
                (
                    "Insertion loss at 20 GHz",
                    f"{8.6858896 * alpha_top * ideal_length:.3f} dB",
                ),
                ("Group delay", f"{delay_ps(ideal_length):.3f} ps, flat"),
            ),
        ),
        Dataset(
            filename="line_mismatched_50mm.s2p",
            network=mismatched,
            purpose=(
                "A lossless 50 mm line of the wrong impedance in a 50 ohm system. "
                "Produces the periodic return-loss ripple every engineer recognizes, "
                "with an analytically known period and depth."
            ),
            assumptions=(
                f"Characteristic impedance {mismatch_z:.0f} ohm against a "
                f"{REFERENCE_IMPEDANCE:.0f} ohm reference.",
                "Lossless, so all insertion loss is mismatch loss rather than "
                "dissipation. This is the case that shows why -|S21| in dB is not a "
                "measure of loss in the material.",
            ),
            expectations=(
                ("Interface reflection", f"{reflection:.4f}"),
                ("Peak magnitude of S11", f"{peak_reflection:.4f}"),
                ("Return loss at the worst point", f"{-20 * np.log10(peak_reflection):.3f} dB"),
                ("Ripple period", f"{vp / (2 * mismatch_length) / 1e9:.3f} GHz"),
                ("Group delay", f"{delay_ps(mismatch_length):.3f} ps, rippled"),
            ),
        ),
        Dataset(
            filename="coupled_pair_30mm.s4p",
            network=coupled,
            purpose=(
                "A symmetric coupled pair, 30 mm long. The four-port example, used for "
                "crosstalk and for the mixed-mode conversion."
            ),
            assumptions=(
                f"Even-mode impedance {z_even:.0f} ohm and odd-mode impedance "
                f"{z_odd:.0f} ohm, a coupling coefficient of "
                f"{(z_even - z_odd) / (z_even + z_odd):.2f}.",
                f"Differential impedance {2 * z_odd:.0f} ohm, common-mode impedance "
                f"{z_even / 2:.0f} ohm.",
                "Both modes share one phase velocity, which is the homogeneous "
                "dielectric assumption: exact for stripline, approximate for "
                "microstrip. Real microstrip has unequal mode velocities, which is the "
                "dominant source of far-end crosstalk, so this file understates FEXT.",
                "Lossless, so the mixed-mode result has a closed form.",
                "Ports 1 and 2 are the near-end pair, ports 3 and 4 the far-end pair. "
                "S31 is the through path, S21 near-end crosstalk, S41 far-end "
                "crosstalk.",
            ),
            expectations=(
                ("Geometric mean impedance", f"{np.sqrt(z_even * z_odd):.2f} ohm"),
                ("Sdd21", "equal to the odd-mode transmission coefficient"),
                ("Scc21", "equal to the even-mode transmission coefficient"),
                ("Scd21", "zero: a symmetric pair does not convert between modes"),
                ("Group delay", f"{delay_ps(coupled_length):.3f} ps"),
            ),
        ),
        Dataset(
            filename="resonator_stub_10ghz.s2p",
            network=stub,
            purpose=(
                "An open-circuited quarter-wave stub shunted across a through path, "
                "which forces a deep transmission null at 10 GHz. This is the case "
                "that shows what group delay does where there is no signal: the "
                "phase stops carrying information and the delay derived from it "
                "swings wildly, and can even come out negative."
            ),
            assumptions=(
                f"Stub {stub_length * 1000:.3f} mm long, a quarter wavelength at "
                f"{null_hz / 1e9:.0f} GHz, of {REFERENCE_IMPEDANCE:.0f} ohm impedance.",
                "The through path either side of the junction is ideal and lossless; "
                "only the stub has loss. This isolates the null from everything else.",
                "Stub loss uses the same tangent and skin-effect coefficient as the "
                "lossy line. Without any loss the null would be infinitely deep.",
            ),
            expectations=(
                ("Transmission null", f"{null_hz / 1e9:.0f} GHz"),
                ("Depth of the null", "about -25 dB"),
                (
                    "Return loss at the null",
                    "about 0.5 dB: the stub reflects nearly everything, and "
                    "dissipates the remaining tenth of the power in itself",
                ),
                (
                    "Group delay",
                    "meaningful away from the null, meaningless at it",
                ),
            ),
        ),
        Dataset(
            filename="termination_60ohm.s1p",
            network=termination,
            purpose=(
                "A one-port: a 60 ohm lumped termination measured in a 50 ohm system. "
                "The simplest possible return-loss case, constant with frequency."
            ),
            assumptions=(
                f"Ideal frequency-independent {load_z:.0f} ohm load, no parasitics.",
                "No connecting line, so there is no phase rotation.",
            ),
            expectations=(
                ("Reflection coefficient", f"{load_reflection:.6f}, constant"),
                ("Return loss", f"{-20 * np.log10(abs(load_reflection)):.3f} dB, flat"),
            ),
        ),
        Dataset(
            filename="line_stepped_z.s2p",
            network=stepped,
            purpose=(
                "The TDR reference: 10 mm of 50 ohm, 15 mm of 75 ohm, 10 mm of "
                "50 ohm, cascaded as ideal-line ABCD matrices. A correct impedance "
                "profile must recover those plateaus at those positions, which is "
                "what tests/test_tdr.py holds it to."
            ),
            assumptions=(
                "Lossless sections sharing eps_eff, so the distance axis is linear "
                "and the plateaus have closed forms.",
                f"Sections (z_c ohm, length m): {stair_sections}.",
                "The profile behind a discontinuity is biased by masking; the plain "
                "(non-peeled) TDR this validates reports that bias rather than "
                "correcting it.",
            ),
            expectations=(
                ("Plateaus", "50, 75, 50 ohm in order"),
                (
                    "Step positions",
                    f"{1e3 * stair_sections[0][1]:g} mm and "
                    f"{1e3 * (stair_sections[0][1] + stair_sections[1][1]):g} mm",
                ),
                (
                    "Step delays (one-way)",
                    f"{delay_ps(stair_sections[0][1]):.1f} ps and "
                    f"{delay_ps(stair_sections[0][1] + stair_sections[1][1]):.1f} ps",
                ),
            ),
        ),
        Dataset(
            filename="line_stepped_z_connector.s2p",
            network=stepped_connector,
            purpose=(
                "The gating reference: the same staircase behind a connector-like "
                "40 ohm, 1.5 mm launch discontinuity. Reject-gating the launch must "
                "recover the 75 ohm plateau the raw profile misreads, and gating a "
                "region with nothing in it must change nothing."
            ),
            assumptions=(
                f"Sections (z_c ohm, length m): {connector_sections}.",
                "The connector is mild on purpose: a strong one dominates the "
                "profile with masking, which gating removes a reflection but does "
                "not undo.",
            ),
            expectations=(
                ("Raw middle plateau", "biased above 75 ohm by the launch"),
                ("Gated middle plateau", "within ~1 ohm of 75"),
                ("Gate over empty time", "changes the profile by nothing"),
            ),
        ),
    ]


def write_datasets(datasets: list[Dataset], output_dir: Path) -> None:
    """Write every dataset to a Touchstone file in ``output_dir``."""
    output_dir.mkdir(parents=True, exist_ok=True)
    for dataset in datasets:
        stem = Path(dataset.filename).stem
        dataset.network.write_touchstone(stem, dir=str(output_dir), form="ri")
        written = output_dir / dataset.filename
        size_kb = written.stat().st_size / 1024
        print(f"  {written}  ({dataset.network.frequency.npoints} points, {size_kb:.0f} kB)")


def render_documentation(datasets: list[Dataset]) -> str:
    """Render the dataset documentation from the same values used to generate it."""
    vp = phase_velocity()
    lines = [
        "# Synthetic Touchstone datasets",
        "",
        "Generated by: `01__generate_datasets.py`",
        "",
        "Every file in `data/synthetic/` is produced from a closed-form model, not",
        "from a measurement and not from an electromagnetic solver. Nothing here is",
        "proprietary and nothing here was measured on real hardware.",
        "",
        "They exist so that each analysis in the toolkit can be checked against an",
        "answer that is known in advance. Where an expectation below is a number, the",
        "test suite asserts it.",
        "",
        "## Shared assumptions",
        "",
        f"- Effective relative permittivity: **{EPS_EFF}**, constant with frequency.",
        f"- Phase velocity: **{vp / 1e6:.1f} x 10^6 m/s** ({vp / SPEED_OF_LIGHT:.4f} c).",
        f"- Port reference impedance: **{REFERENCE_IMPEDANCE:.0f} ohm**, real.",
        f"- Two-port sweep: **{F_TWO_PORT[0] / 1e6:.0f} MHz to "
        f"{F_TWO_PORT[-1] / 1e9:.0f} GHz**, {len(F_TWO_PORT)} uniform points "
        f"({np.diff(F_TWO_PORT)[0] / 1e6:.0f} MHz step).",
        f"- Four-port sweep: **{F_FOUR_PORT[0] / 1e6:.0f} MHz to "
        f"{F_FOUR_PORT[-1] / 1e9:.0f} GHz**, {len(F_FOUR_PORT)} uniform points "
        f"({np.diff(F_FOUR_PORT)[0] / 1e6:.0f} MHz step).",
        "- Touchstone version 1.0, real/imaginary format.",
        "",
        "## Limits of these models",
        "",
        "- The dielectric is non-dispersive and the loss model is not causal. A",
        "  constant loss tangent with a constant permittivity violates the",
        "  Kramers-Kronig relations, so these files must not be used to validate a",
        "  time-domain transform.",
        "- Conductor loss uses the square-root-of-frequency skin-effect",
        "  approximation only. Surface roughness and the low-frequency transition to",
        "  the DC resistance are not modelled.",
        "- Connectors, launches, vias and fixtures are absent. These are bare lines.",
        "",
    ]

    for dataset in datasets:
        lines += [
            f"## `{dataset.filename}`",
            "",
            dataset.purpose,
            "",
            "**Assumptions**",
            "",
        ]
        lines += [f"- {item}" for item in dataset.assumptions]
        lines += ["", "**Expected behaviour**", "", "| Quantity | Value |", "|---|---|"]
        lines += [f"| {name} | {value} |" for name, value in dataset.expectations]
        lines += [""]

    return "\n".join(lines) + "\n"


def main() -> int:
    """Generate the datasets and their documentation."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=OUTPUT_DIR,
        help=f"where to write the Touchstone files (default: {OUTPUT_DIR})",
    )
    args = parser.parse_args()

    datasets = build_datasets()
    print(f"Writing {len(datasets)} synthetic datasets:")
    write_datasets(datasets, args.output_dir)

    DOC_PATH.write_text(render_documentation(datasets), encoding="utf-8")
    print(f"Wrote {DOC_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
