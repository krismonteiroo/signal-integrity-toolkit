<h1 align="center">Signal Integrity Toolkit</h1>

<p align="center">
  <b>Read a Touchstone file the way an engineer would — and get the same answer twice.</b><br>
  Return and insertion loss, group delay, mixed-mode conversion, impedance profiles and<br>
  build-to-build comparison, from a scriptable library, a CLI, and a browser interface.
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white">
  <img alt="Tests" src="https://img.shields.io/badge/tests-1664%20passing-1f7a3f">
  <img alt="Typing" src="https://img.shields.io/badge/mypy-strict-0b5fa5">
  <img alt="Lint" src="https://img.shields.io/badge/ruff-clean-7c3aed">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-444">
  <a href="https://github.com/krismonteiroo/signal-integrity-toolkit/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/krismonteiroo/signal-integrity-toolkit/actions/workflows/ci.yml/badge.svg"></a>
</p>

<p align="center">
  <img alt="The Analyze tab: a four-port file, its S-matrix picker and a magnitude chart" src="docs/images/app-analyze.png" width="900">
</p>

---

Touchstone files arrive from solvers and vector network analyzers in large
numbers, and the questions asked of them are nearly always the same: how much
insertion loss does this channel have, where does return loss become
unacceptable, is the group delay flat, how does this build compare against the
reference. Answering those by clicking through a solver GUI is slow, not
reproducible, and leaves no record of which convention a number was read under.

This makes those answers scriptable, versionable and testable — and then puts
the same engine behind a browser interface, so the exploratory pass and the
automated one cannot disagree.

|  | |
|---|---|
| 📐 **Conventions stated, not assumed** | Return loss is positive, insertion loss includes mismatch, group delay is `−dφ/dω`. Every number says which convention produced it. |
| 🔬 **Checked against closed form** | A synthetic 50/75/50 staircase comes back at 50/75/50 within 0.5 Ω, and the TDR and the frequency-domain ripple agree on the round trip to 0.03%. |
| 🔁 **One engine, two front ends** | The CLI and the browser call the same functions. A chart and a report of the same file cannot say different things. |
| 📊 **Up to forty ports** | Mixed-mode conversion, port-pair selection, and a picker that stays two rows tall whether the file has two ports or forty. |

## How it works

### 1 — Pick what to plot, from the matrix itself

The parameter picker **is** the S-matrix: cell (m, n) is Sₘₙ and the diagonal
is the reflections. A button at the head of each row and foot of each column
takes a whole line at once, and the line underneath spells out what is on the
chart, so a selection can be read back without scanning the grid for ticks.

<p align="center">
  <img alt="The S-matrix picker with per-row and per-column select-all buttons" src="docs/images/app-picker.png" width="820">
</p>

Above eight ports the full matrix is not offered — forty ports would be 1600
cells — so the grid turns on its side: the reflections and the paths driven
from port 1 become two rows, the ports run along the columns, and the overflow
it needs is sideways rather than down the page.

### 2 — Read impedance against distance

The TDR view synthesises the DC point, windows the band, and transforms to a
step response, then reports impedance against distance for an effective
permittivity you set. Window family, Kaiser β, edge roll-off and connector
de-embedding by time gating are all exposed, because the answer depends on
them and a tool that hides them is quoting a number it will not defend.

<p align="center">
  <img alt="A TDR impedance profile showing a 50-75-50 ohm staircase" src="docs/images/app-tdr.png" width="900">
</p>

The profile above is the shipped `line_stepped_z` dataset, built from an exact
ABCD cascade: 50 Ω, then 75 Ω, then 50 Ω again. Reading those plateaus back is
how the transform is tested — the answer is known before the code runs.

That εeff is not a guess you have to make twice. One relation — ℓ = c·τg/√εeff
— ties the measured group delay, the permittivity and the physical length
together; pin whichever of the three you know and editing either of the others
recomputes the third. It lives in a fold under the chart controls, with the
measured delay on its heading, so the number is one click away and the chart
is not pushed down the page by a calculator most visits do not open.

### 3 — Compare builds, including across different sweeps

Two or more files overlaid, with their difference underneath. Files swept over
different ranges or point counts can be interpolated onto a shared axis, and
the comparison says so rather than silently resampling.

<p align="center">
  <img alt="Comparing the same line with and without a connector, with the difference below" src="docs/images/app-compare.png" width="900">
</p>

### 4 — Keep the analysis, not just the files

An analysis — the open files, the chart, the parameters, the band, the TDR
settings, every comparison tab — saves under a name and opens again later. The
session that was never saved is offered back the next time the toolkit starts,
because the one worth recovering is the one that was interrupted.

Uploaded files are cached by a digest of their contents, which is what makes
this work at all: a browser never tells the server where a dropped file came
from, so a path is not something a saved session *can* record.

## Install

```bash
git clone https://github.com/krismonteiroo/signal-integrity-toolkit
cd signal-integrity-toolkit

py -3.12 -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux / macOS

pip install -e ".[gui,dev]"
```

The `gui` extra pulls in Dash and Plotly; without it the library and CLI work
unchanged. Python 3.12 or newer.

## Use it

```bash
si-tool-gui                                   # the browser interface

si-tool analyze measurement.s2p               # the headline numbers
si-tool compare reference.s2p built.s2p --interpolate
si-tool plot channel.s4p --parameter Sdd21
si-tool report measurement.s2p --output-dir out
```

The interface opens at **`http://si-toolkit.localhost:8501`**. Browsers
resolve anything under `.localhost` to the loopback address themselves, so
that address needs no hosts file and no administrator; the server binds
`127.0.0.1` and is not reachable from anywhere else. `http://localhost:8501`
works just as well.

Or call the library directly — the CLI and the interface are thin layers over
these:

```python
from si_toolkit.io.loader import load_network
from si_toolkit.core.metrics import worst_return_loss, insertion_loss_at
from si_toolkit.core.tdr import tdr_profile

network = load_network("channel.s4p")

worst = worst_return_loss(network, port=1)
print(f"{worst.decibels:.1f} dB at {worst.frequency_hz / 1e9:.2f} GHz")

profile = tdr_profile(network, m=1, n=1, window="kaiser", beta=6.0)
```

## What it computes, and under which convention

A number without its convention is not an answer. These are stated once here
and enforced in the tests.

| Quantity | Definition | Sign |
|---|---|---|
| Return loss | −20·log₁₀\|Sₘₘ\| | Positive. A well-matched port has *more* return loss. |
| Insertion loss | −20·log₁₀\|Sₘₙ\| | Positive, and it **includes mismatch** — it is not dissipation. |
| Group delay | −(1/2π)·dφ/d*f*, phase unwrapped | Positive for a causal, delaying structure. |
| Mixed-mode | Sdd, Scc, Scd, Sdc per Bockelman & Eisenstadt | Port pairing is stated, never guessed. |
| Impedance (TDR) | Z₀·(1+Γstep)/(1−Γstep) | Distance uses the εeff you set, and the figure says which. |

Loss is decomposed into a conductor term (∝√f) and a dielectric term (∝f) by
non-negative least squares, so neither can come back negative to flatter the
fit. Insertion loss deviation follows IEEE 802.3; passivity and reciprocity
checks follow IEEE 370. `REFERENCES.md` carries the literature behind each.

## How it is checked

**1664 tests.** Not a count worth boasting about on its own — what they do
matters more:

- **Against closed form.** The staircase line is built from an exact ABCD
  cascade, so its plateaus and step positions are known before the transform
  runs. The TDR and the frequency-domain ripple period agree on a 633 ps round
  trip to 0.03%.
- **Against scikit-rf.** Where an independent implementation exists, results
  are compared to it rather than to a value this code produced earlier.
- **Through a real browser.** 56 journeys drive Chrome against a live server:
  files opened, tabs switched, analyses saved and reopened, charts drawn. Any
  JavaScript error at all fails them — a filter that excuses nothing is the
  only one that catches a page Dash has refused to render.
- **Structurally.** Separate guards assert that no two callbacks claim the
  same output and that every button on the page has something listening to it.
  Both were written after a fault got past the suite, and both were verified
  by reintroducing that fault and watching them fail.

```bash
pytest                       # everything
pytest -m "not browser"      # skip the Playwright journeys
ruff check . && mypy --strict src
```

## Datasets

Eight synthetic Touchstone files ship in `data/synthetic/` — an ideal line, a
lossy line, a mismatched line, a coupled pair, a resonator, a 60 Ω
termination, and the stepped-impedance pair with and without a connector.
`01__generate_datasets.py` builds them from stated models and rewrites
`01_datasets.md` from the same constants it feeds the generator, so the
documentation cannot drift from the data. Everything in this README was
produced from those files by `04__generate_screenshots.py`.

## Status

Version 0.1.0, and honest about it:

- The library, CLI and interface are complete for the analyses listed above.
- CI is configured but **has not run yet** — the repository has no remote.
  Nothing here claims a green pipeline until there is one.
- `src/si_toolkit/gui/app.py` is close to three thousand lines and is the
  next thing to split. (Said in words on purpose: an exact count in a README
  is wrong again by the following commit, and it was already wrong once.)
- Closing the last open file still raises one Dash notice during teardown. It
  is harmless, it is named in one place in the test helper rather than hidden
  by a blanket filter, and keeping dead controls alive on an empty page to
  silence it would be the worse design.

## License

MIT. See `LICENSE`.

<p align="center">
  <sub>Built by <a href="https://github.com/krismonteiroo">krismonteiroo</a> — RF and signal integrity engineering.<br>
  Written with AI assistance; the physics, the conventions and every
  engineering decision are the author's, and the tests are what settle them.</sub>
</p>
