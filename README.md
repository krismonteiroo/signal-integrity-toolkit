# Signal Integrity Toolkit

Automated analysis of Touchstone files for high-frequency interconnect
characterization: S-parameters, return and insertion loss, group delay,
mixed-mode conversion, and comparison between networks.

```bash
si-tool analyze measurement.s2p
si-tool compare reference.s2p measured.s2p --interpolate
si-tool plot channel.s4p --parameter Sdd21
si-tool report measurement.s2p --output-dir out
si-tool-gui                                  # browser interface
```

[![CI](https://github.com/krismonteiroo/signal-integrity-toolkit/actions/workflows/ci.yml/badge.svg)](https://github.com/krismonteiroo/signal-integrity-toolkit/actions/workflows/ci.yml)

---

## Engineering motivation

Touchstone files arrive from electromagnetic solvers and vector network
analyzers in large numbers, and the questions asked of them are nearly always
the same: how much insertion loss does this channel have, where is the return
loss unacceptable, is the group delay flat, how does this build compare against
the reference. Answering those by clicking through a solver GUI is slow, not
reproducible, and leaves no record of what convention a number was read under.

This toolkit makes those answers scriptable, versionable and testable. Two
principles shape it:

**Every number states its convention.** Return loss is reported positive, and
the tool says so next to the number. Insertion loss is reported under the name
every instrument uses, with an explicit note that it includes mismatch loss.
A value that cannot be read back wrongly is worth more than one that is merely
correct.

**It refuses to guess, without refusing to work.** Two files swept over
different ranges are overlaid exactly as they were measured, with nothing
resampled; what cannot be computed from them — a point-by-point difference at
frequencies only one of them sampled — comes back **blank** rather than
invented. A sweep too coarse to resolve its own phase does not get a group
delay. A file without a Touchstone option line is rejected, because reading it
would silently scale every frequency by a billion. Each of these exists
because the alternative produces a plausible, wrong answer.

## Supported file formats

Touchstone version 1.0 (`.sNp`), in real/imaginary, magnitude/angle and
dB/angle formats, with the frequency axis declared in Hz, kHz, MHz or GHz and
normalized to hertz on import.

| Port count | Status |
|---|---|
| `.s1p`, `.s2p`, `.s4p` | covered by the test suite; this is what support is claimed for |
| other `.sNp` | parsed, since nothing in the reader is specific to a port count, but not claimed as tested |
| Touchstone v2 (`.ts`) | rejected up front rather than half-supported |

Parsing is delegated to [scikit-rf](https://scikit-rf.org/). What this toolkit
adds is the validation layer scikit-rf deliberately leaves to the application.
Its reader is permissive by design, and three of its behaviours were confirmed
experimentally against scikit-rf 2.3.0 before the corresponding guard was
written:

| File problem | What happens without a guard |
|---|---|
| No `#` option line | Parses. The frequency unit falls back to GHz, so a file written in hertz reads 10⁹ times too high. |
| Header but no data | Parses into a network with zero frequency points. |
| Non-monotonic frequencies | Rows are discarded silently; a two-row file comes back as one point, and the warning is not observable from the caller. |

All three are now errors with a sentence explaining them. Dropped rows are
detected by counting records in the file against the parsed point count.

## Supported analyses

- **S-parameters** — magnitude in dB, phase in degrees (wrapped or continuous),
  for any `S(m,n)` of any port count.
- **Return loss** and **insertion loss**, with the two kept structurally
  distinct rather than differing by a sign flag.
- **Mismatch loss**, so the part of the insertion loss that is reflection
  rather than dissipation can be separated.
- **Group delay**, with an explicit guard against sweeps too coarse to resolve
  the phase, and correct handling of non-uniform frequency axes.
- **Mixed-mode conversion** — Sdd, Scc, Scd and Sdc, with configurable port
  pairing.
- **Comparison** across several networks, including ones swept over different
  ranges or step sizes, with interpolation offered as an option rather than
  required.
- **Export** to CSV, JSON and PNG, and a one-command report folder.

## Mathematical definitions

| Quantity | Definition | Units |
|---|---|---|
| Magnitude | $20 \log_{10}\lvert S_{mn}\rvert$ | dB, negative for a passive device |
| Phase | $\arg S_{mn}$ | degrees, wrapped to $(-180, 180]$ unless unwrapped |
| Return loss | $-20 \log_{10}\lvert S_{mm}\rvert$ | dB, **positive**, larger is a better match |
| Insertion loss | $-20 \log_{10}\lvert S_{mn}\rvert,\; m \neq n$ | dB, **positive** |
| Mismatch loss | $-10 \log_{10}(1 - \lvert S_{mm}\rvert^2)$ | dB, positive |
| Group delay | $\tau_g = -\dfrac{d\phi}{d\omega} = -\dfrac{1}{2\pi}\dfrac{d\phi}{df}$ | seconds, reported in ps |
| Mixed-mode | $S_{mm} = M S M^{T}$, with $v_d = \frac{v_a - v_b}{\sqrt 2}$, $v_c = \frac{v_a + v_b}{\sqrt 2}$ | linear |

## Sign conventions and units

These are the places a number gets misread, so they are stated explicitly and
asserted in the test suite.

**Return loss is positive.** A well-matched port is "25 dB return loss", and
its S11 is "−25 dB". Writing "return loss = −25 dB" describes a port returning
more power than arrived at it. The convention here follows T. S. Bird,
*Definition and Misuse of Return Loss* (2009).

**Insertion loss is not dissipation.** `−20 log|S21|` equals the power lost in
the device only when both ports are matched. In general it also contains
mismatch loss: energy that never entered the device. The shipped 75 Ω line
reports 0.55 dB of insertion loss at 20 GHz while dissipating nothing at all,
and `mismatch_loss_db` separates the two.

**Frequencies are hertz, everywhere.** Whatever the file declares, the axis is
normalized to Hz on import. GHz appears only on plot axes and in report fields
explicitly named `_ghz`.

**Group delay is in seconds**, derived from phase in **radians** against
frequency in **hertz**. Differentiating degrees, or differentiating against a
GHz axis, yields a plausible number wrong by a constant factor.

**Port indices are one-based.** `network.s(2, 1)` is the S21 an engineer
writes. Mixed-mode indices count *pairs*, so `Sdd21` on a four-port is pair 2
from pair 1.

**A dB floor of −300 dB** is applied before every logarithm, so an S-parameter
of exactly zero stays finite instead of poisoning plots and exports with
`-inf`. The reports name this floor rather than printing it as a measurement.

## Architecture

```mermaid
flowchart TD
    F[Touchstone file] --> L[io.loader<br/>parse + validate]
    L --> M[core.models<br/>NetworkFile, FrequencyGrid]

    M --> SP[core.sparam<br/>magnitude, phase, losses]
    M --> GD[core.groupdelay<br/>dphase/df]
    M --> MM[core.mixedmode<br/>Sdd, Scc, Scd, Sdc]
    M --> CP[core.compare<br/>grid checks, interpolation]

    SP --> V[viz.plots matplotlib<br/>viz.interactive plotly]
    GD --> V
    MM --> V
    CP --> V

    SP --> R[report.summary<br/>report.exporters]
    GD --> R
    CP --> R

    V --> CLI[cli<br/>si-tool]
    R --> CLI
    V --> G[gui.state + gui.app<br/>si-tool-gui]
    R --> G

    REF[core.reference<br/>analytical networks] -.generates.-> D[data/synthetic]
    D -.validates.-> SP
    D -.validates.-> GD
    D -.validates.-> MM

    style REF fill:#eef,stroke:#88a
    style D fill:#eef,stroke:#88a
```

The organizing rule: **numerics never import matplotlib, and no front end does
arithmetic.** The command line and the browser are two adapters over one core;
neither computes anything the other does not. Every analysis takes arrays or
domain objects and returns the same, which is what lets them be validated
against closed-form expressions with no display attached. `core.reference`
builds networks whose answers are known analytically; those are the yardstick
the analyses are measured against.

## Installation

Requires Python 3.12 or newer.

```bash
git clone https://github.com/krismonteiroo/signal-integrity-toolkit
cd signal-integrity-toolkit

python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux / macOS

pip install -e ".[dev]"          # library, CLI and the test tooling
pip install -e ".[dev,gui]"      # ...and the browser interface
```

Dependencies: scikit-rf, NumPy, SciPy, pandas, Matplotlib. Development adds
pytest, Ruff and MyPy. The browser interface adds Dash and is **optional**:
installing without `[gui]` gives you the full library and command line, and CI
has a dedicated job that proves it.

## CLI usage

### `analyze` — the headline numbers

```console
$ si-tool analyze data/synthetic/line_mismatched_50mm.s2p

Analysis of line_mismatched_50mm
--------------------------------
  File                                  data/synthetic/line_mismatched_50mm.s2p
  Ports                                 2
  Sweep                                 0.05 to 20 GHz, 400 points
  Reference impedance                   50 ohm
  Worst return loss, port 1             8.30 dB at 3.950 GHz
  Worst return loss, port 2             8.30 dB at 3.950 GHz
  Insertion loss at 20 GHz, S21         0.547 dB
  Group delay, S21                      316.132 ps mean, 50.375 ps ripple
  ...

  Conventions: return loss and insertion loss are positive for a passive
  device (larger return loss is a better match). Insertion loss includes
  mismatch loss, not only dissipation. Group delay is -(1/2pi) dphase/df.
```

Add `--json summary.json` to write the same content as structured data, with
the conventions recorded alongside the numbers.

### `compare` — against a reference

```console
$ si-tool compare data/synthetic/line_ideal_10mm.s2p data/synthetic/line_lossy_10mm.s2p

Comparison of S21 across 2 networks
-----------------------------------
  Reference                             line_ideal_10mm
  Frequency axis                        0.05 to 20 GHz, 400 points
  Resampling                            none, the axes already matched

  Deviation from the reference:
    line_lossy_10mm                         1.091 dB worst,  0.679 dB rms
```

Files swept over different ranges or step sizes are compared without being
refused and without being resampled. Only the *numeric difference* is limited,
and the tool says exactly how far:

```console
$ si-tool compare reference.s2p measured.s2p

Comparison of S21 across 2 networks
-----------------------------------
  Reference                             reference
  Frequency axis                        0.01 to 65 GHz, 5602 points
  Resampling                            none, every trace on its own axis
  Difference defined at                 0 of 5602 frequencies

  These files share no sampled frequency, so no difference between
  them is defined anywhere. The overlay is still valid: every trace is
  drawn where it was actually measured. Pass --interpolate to resample
  onto the coarsest shared axis and obtain a difference.
```

Zero is a normal answer rather than a failure: two instruments stepping
12.498 MHz and 40.600 MHz across the same band share no frequency point at
all, so nothing can be subtracted until somebody asks for interpolation. Where
the grids partly coincide the difference exists at those points and is blank
between them, and everything outside the shared range is blank too — in the
chart, the table and the CSV alike.

With `--interpolate`, the target is the **coarsest** of the input grids clipped
to the shared range, so no network is upsampled past its own resolution and the
network that supplied the grid carries no interpolation error at all.

### `plot` — one or more parameters

```bash
si-tool plot measurement.s2p --parameter S11 --parameter S21
si-tool plot measurement.s2p --kind groupdelay
si-tool plot channel.s4p --parameter Sdd21 --pair 1,3 --pair 2,4
```

A mixed-mode parameter name triggers the conversion automatically.

### `report` — everything at once

```bash
si-tool report measurement.s2p --output-dir out
si-tool-gui                                  # browser interface
```

Writes `summary.json`, `sparameters.csv` and the standard plots into
`out/<label>/`.

## Browser interface

```bash
pip install -e ".[gui]"
si-tool-gui
```

Opens a local page with the same analyses the command line performs, and the
same refusals. It is an adapter: `gui/state.py` holds the logic and imports no
web framework at all, `gui/app.py` holds the layout and does no arithmetic.
Nothing in the browser computes a number the core does not already produce.

Built with Dash. It was Streamlit first, and the move was not a matter of
taste: a tab strip with a close control on each tab, flags on the language
buttons and controls in the top corner all had to be written as CSS against
undocumented class names, two of which silently matched nothing. Dash lays the
page out explicitly and the toolkit owns `gui/assets/style.css` outright.

**Sidebar** — load the shipped synthetic datasets, or upload your own files.
An upload is staged to a temporary file keeping its original name and read
through exactly the same path as any other file, because the extension is what
declares the port count and the text is what reveals a missing option line. The
browser gets no weaker validation than the terminal, and a malformed file shows
the reader's own sentence rather than a traceback.

**Analyze** — the worst-case table, the conventions beside it, and
magnitude, phase or group-delay charts. The parameter list is built from the
port count actually present, so a one-port offers only `S11` and a four-port
also offers `Sdd21` and `Scd21`. Choosing a mixed-mode name performs the
conversion; the port pairing is editable, because it cannot be inferred.

**Frequency band** — the slider narrows *the analysis*, not just the view, so a
worst case read off the page is the worst case in that band. Reading a number
off a zoomed plot and reporting it as a band figure is a routine way to be
wrong, and making the band part of the computation closes the gap.

**Compare** — files on different ranges are overlaid immediately, each on its
own axis. The difference panel is blank wherever the files share no sample,
and the page states at how many of the frequencies it is defined. A checkbox
offers interpolation when that would supply one; nothing is resampled until it
is ticked, and the result says so once it has been.

**Charts are interactive** — zoom, pan, hover for values, click the legend to
isolate a trace. Their size is yours to set: a height preset or an exact pixel
count, and a page width of full, wide or medium. A gap in a line is never
bridged, so a blank stretch means "nothing is known here" rather than a
rendering artefact.

**Export** — CSV, JSON and a zipped report, written by the same functions
`si-tool report` uses, so a file downloaded here is identical to one produced
from the terminal.

Charts on screen are Plotly; the PNG download buttons still render through
matplotlib, because a file wants a fixed image rather than a web widget. Both
draw the same traces, so there is no second implementation of anything.

Tested on two levels. The page divides into pure functions - ones that turn a
result into components, and ones that decide what a click meant - so most of
it is checked by calling them directly, in about a second. The rest is driven
through a real browser with Playwright, which is the only thing that sees a
callback wired to a control that does not exist: Dash fails those in the
browser and nowhere else, and the page had two.

Run the browser journeys with `pytest -m browser`, or skip them with
`pytest -m "not browser"`.

## Example outputs

Every figure below is produced by `02__generate_docs_figures.py` from the
shipped synthetic datasets through the public API.

### Comparing two builds

![Comparison of a lossless and a lossy line](docs/images/comparison.png)

The upper panel overlays the traces, the lower one shows the difference. A
0.2 dB gap cannot be read reliably off two overlaid curves, so it gets its own
axis. Here the difference is exactly the loss of the second line, rising to
1.09 dB at 20 GHz.

### Mismatch, and why insertion loss is not dissipation

![Return loss ripple of a 75 ohm line](docs/images/mismatch.png)

A lossless 75 Ω line in a 50 Ω system. The ripple repeats every
$v_p / 2\ell = 1.58$ GHz, and S21 dips wherever S11 peaks: this device shows
half a dB of "insertion loss" while dissipating nothing whatsoever.

### Group delay

![Group delay of an ideal and a mismatched line](docs/images/group_delay.png)

A matched lossless line is a pure delay, flat at 63.289 ps, which is exactly
$\ell / v_p$. The mismatched line ripples around its own 316 ps as energy
bounces between the two interfaces.

### Mixed-mode

![Mixed-mode parameters of a coupled pair](docs/images/mixed_mode.png)

A symmetric coupled pair. The differential through is nearly flat; the
differential and common reflections show the resonances of an 80 Ω differential
line against a 100 Ω reference, spaced $v_p / 2\ell = 2.63$ GHz apart. The
mode-conversion terms Scd and Sdc are not plotted because they sit on the dB
floor: the structure is perfectly symmetric, and mode conversion is caused by
asymmetry.

### Where a result stops meaning anything

![Transmission null of a quarter-wave stub](docs/images/resonator_magnitude.png)

![Group delay through the same null](docs/images/resonator_group_delay.png)

An open-circuited quarter-wave stub shorts the through path at 10 GHz. Group
delay is derived from phase, and phase carries no information where there is no
signal, so the delay dives to −800 ps at the null — negative, for a passive
structure. Away from the null it reads a sensible 20 ps.

The toolkit neither hides this nor silently drops the points. It reports the
full ripple and qualifies it:

```
Group delay, S21    0.000 ps mean, 837.389 ps ripple (225 ps where |S21| > -20 dB)
```

## Synthetic datasets

Six datasets in `data/synthetic/`, generated by `01__generate_datasets.py` from
closed-form models. Nothing was measured, and nothing is proprietary. The
assumptions behind each are in [`01_datasets.md`](01_datasets.md), which the
generator rewrites from the same constants it feeds to the models, so the
documentation cannot drift from the data.

| File | What it is for |
|---|---|
| `line_ideal_10mm.s2p` | A pure delay. Group delay must come out at exactly 63.289 ps. |
| `line_lossy_10mm.s2p` | Skin-effect and dielectric loss; 1.091 dB at 20 GHz. |
| `line_mismatched_50mm.s2p` | 75 Ω in 50 Ω: known ripple period and depth. |
| `coupled_pair_30mm.s4p` | Symmetric coupled pair for crosstalk and mixed-mode. |
| `resonator_stub_10ghz.s2p` | A deep transmission null, for behaviour near one. |
| `termination_60ohm.s1p` | A constant reflection; the simplest return-loss case. |

## Testing

```bash
pytest                 # 389 tests
pytest -m "not gui"    # 339, the suite without the optional browser interface
ruff check .           # lint
ruff format .          # format
mypy                   # strict type checking
```

The suite is built to avoid two failure modes common in numerical code.

**No circular tests.** Analyses are checked against closed-form expressions
derived independently, not against themselves. The ideal line's group delay is
compared with $\ell / v_p$; a matched line's attenuation with
$-8.686\,\alpha\ell$; a mismatched line's peak reflection with
$2|\Gamma| / (1 + |\Gamma|^2)$ and its ripple period with $v_p / 2\ell$.

**Independent cross-checks.** Where scikit-rf implements the same quantity, the
two are compared: the transmission-line model against `media.DefinedGammaZ0`
(agreeing to 1e-10), group delay against `Network.group_delay`, dB conversion
against `s_db`, and mixed-mode against `se2gmm`.

The mixed-mode case is deliberately anchored twice. The coupled pair is built
so both modes share one phase velocity, which makes Sdd21 and Scc21 *exactly*
the odd- and even-mode transmission coefficients of a single line. The primary
assertion is against those closed forms; scikit-rf is only the second opinion.

## Limitations

- **Touchstone v1 only.** Version 2 (`.ts`) is rejected rather than partly
  supported. Port counts other than 1, 2 and 4 are parsed but untested.
- **Loss models in the datasets are not causal.** A constant loss tangent with
  a constant permittivity violates the Kramers-Kronig relations. The files are
  valid frequency-domain references and must not be used to validate a future
  time-domain transform.
- **No time domain.** TDR, impulse response and eye diagrams are not
  implemented. Doing them honestly needs windowing, DC extrapolation and
  causality enforcement, and a half-done version would be worse than none.
- **Mixed-mode assumes one real reference impedance** shared by all ports. The
  generalized formulation for complex or unequal impedances is refused, not
  approximated.
- **Port pairing cannot be inferred.** A wrong `--pair` does not raise; on a
  symmetric structure it returns a well-behaved and entirely incorrect answer.
  The port map has to be read off the file.
- **Dropped-record detection covers one- and two-port files.** Beyond two ports
  a record spans several lines and the check is skipped.
- **Phase aliasing cannot be detected after the fact.** A step of 0.1π and one
  of 2.1π are the same samples. The toolkit measures proximity to the limit and
  refuses near it; it does not claim to detect aliasing that has occurred.
- **No calibration, de-embedding or fixture removal.**

## Future improvements

- Time-domain transformation and TDR, with explicit windowing and a causality
  check, built on a dataset generated from a causal dielectric model.
- Passivity, reciprocity and causality quality metrics along the lines of
  IEEE Std 370-2020, reported as part of `analyze`.
- Channel operating margin or a simpler eye-opening estimate.
- Impedance and admittance views, and a Smith chart.
- Band-limited analysis on the command line (`--band 1GHz,10GHz`). The browser
  interface already has it; the terminal still quotes the whole sweep.
- Editable per-file labels in the browser, for comparing two files that happen
  to share a name. Labels currently come from the file name.

## References

Formulas and conventions are attributed in [`REFERENCES.md`](REFERENCES.md) and
in the docstring of each module.

## License

MIT — see [LICENSE](LICENSE).
