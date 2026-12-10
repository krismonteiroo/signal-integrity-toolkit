"""Generate the example figures shown in README.md.

Run from the repository root::

    python 02__generate_docs_figures.py

Every figure comes from the shipped synthetic datasets through the toolkit's
own public API, so the README cannot show a plot the library does not actually
produce. Regenerating is deterministic.

The figures are written at a lower resolution than the toolkit's default, since
they only need to be legible on a web page and the repository should stay
small.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from si_toolkit.core.compare import compare
from si_toolkit.core.groupdelay import group_delay
from si_toolkit.core.mixedmode import to_mixed_mode
from si_toolkit.core.sparam import trace
from si_toolkit.io.loader import load_network
from si_toolkit.viz.plots import (
    plot_comparison,
    plot_group_delay,
    plot_magnitude,
    save_figure,
)

DATA_DIR = Path("data/synthetic")
OUTPUT_DIR = Path("docs/images")

#: Lower than the toolkit default: these are web images, not report plates.
DOCS_DPI = 90


def main() -> int:
    """Write every README figure and report what was produced."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()

    ideal = load_network(DATA_DIR / "line_ideal_10mm.s2p")
    lossy = load_network(DATA_DIR / "line_lossy_10mm.s2p")
    mismatched = load_network(DATA_DIR / "line_mismatched_50mm.s2p")
    coupled = load_network(DATA_DIR / "coupled_pair_30mm.s4p")
    stub = load_network(DATA_DIR / "resonator_stub_10ghz.s2p")

    written: list[Path] = []

    # 1. Two networks on one axis, with the difference called out underneath.
    written.append(
        save_figure(
            plot_comparison(
                compare([ideal, lossy], 2, 1),
                title="S21: lossless reference against the same line with loss",
            ),
            args.output_dir / "comparison.png",
            dpi=DOCS_DPI,
        )
    )

    # 2. The return-loss ripple of a line of the wrong impedance.
    written.append(
        save_figure(
            plot_magnitude(
                [trace(mismatched, 1, 1), trace(mismatched, 2, 1)],
                title="75 ohm line in a 50 ohm system: ripple every 1.58 GHz",
            ),
            args.output_dir / "mismatch.png",
            dpi=DOCS_DPI,
        )
    )

    # 3. Group delay: flat for a pure delay, rippled once energy bounces.
    written.append(
        save_figure(
            plot_group_delay(
                [group_delay(ideal, 2, 1), group_delay(mismatched, 2, 1)],
                title="Group delay: a pure delay is flat, a mismatched line is not",
            ),
            args.output_dir / "group_delay.png",
            dpi=DOCS_DPI,
        )
    )

    # 4. Mixed-mode. Sdd11 and Scc11 are plotted rather than the mode-conversion
    # term: this pair is perfectly symmetric, so Scd sits on the dB floor and
    # would flatten everything else off the top of the axis. The reflections
    # carry the real structure, since 80 ohm differential against a 100 ohm
    # reference is a genuine mismatch, and so does the differential through.
    mixed = to_mixed_mode(coupled)
    written.append(
        save_figure(
            plot_magnitude(
                [
                    mixed.trace("dd", 2, 1),
                    mixed.trace("dd", 1, 1),
                    mixed.trace("cc", 1, 1),
                ],
                title="Mixed-mode: differential through, and the two reflections",
            ),
            args.output_dir / "mixed_mode.png",
            dpi=DOCS_DPI,
        )
    )

    # 5. The null, and what it does to the delay derived from the phase there.
    written.append(
        save_figure(
            plot_magnitude(
                [trace(stub, 2, 1), trace(stub, 1, 1)],
                title="Quarter-wave stub: a transmission null at 10 GHz",
            ),
            args.output_dir / "resonator_magnitude.png",
            dpi=DOCS_DPI,
        )
    )
    written.append(
        save_figure(
            plot_group_delay(
                [group_delay(stub, 2, 1)],
                title="The same null in group delay: meaningless where there is no signal",
            ),
            args.output_dir / "resonator_group_delay.png",
            dpi=DOCS_DPI,
        )
    )

    print(f"Wrote {len(written)} figures:")
    for path in written:
        print(f"  {path}  ({path.stat().st_size / 1024:.0f} kB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
