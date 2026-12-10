# LOG — signal-integrity-toolkit

Session continuation log. Newest entries at the top.

---

## 2026-12-10 — Stages 1 and 2: reader and datasets

**Status:** Stages 0-2 complete, 91 tests passing, ruff and mypy --strict
clean. Nothing pushed to any remote.

**Stage 1 — domain models and the Touchstone reader.** Parsing is delegated to
scikit-rf; what was built is the validation layer it leaves to the
application. The guards were written only after confirming experimentally that
each failure mode is real in scikit-rf 2.3.0:

- a file with no `#` option line parses, and the frequency unit falls back to
  GHz, so a file written in hertz reads 1e9 times too high (verified: `1e9`
  became 1e18 Hz);
- a file with only a header parses into a network with zero frequency points;
- rows whose frequency does not increase are discarded silently, and the
  warning is not observable from the caller (verified: a two-row file came back
  as a one-point network).

Dropped rows are detected by counting records in the file and comparing against
the parsed point count. For one- and two-port files a record is one line, and
two-port noise rows carry five fields so they are excluded automatically.
Beyond two ports a record spans several lines and the check is skipped;
undercounting is the safe direction, since the check only fires when the file
demonstrably holds more records than the network has points.

Two conventions were fixed here and are relied on everywhere else: frequencies
are stored in hertz, normalized on import, and port indices in the public API
are one-based so `network.s(2, 1)` is the S21 an engineer would write.

**Stage 2 — analytical reference networks and the datasets.** One verified
primitive generates everything. A uniform line of impedance `Zc` embedded in
`Z0` has a closed-form S-matrix derived from its ABCD matrix; the same formula
produces the matched line, the lossy line, the mismatched line, and — applied
twice, to the even and odd modes — the coupled four-port via superposition.

That primitive is cross-checked against `skrf.media.DefinedGammaZ0`, an
independent implementation of the same physics, agreeing to 1e-10. Everything
else is checked against expectations derived by hand: a closed-form attenuation
of `-8.686 * alpha * l`, a peak reflection of `2|G|/(1+|G|^2)`, a ripple period
of `vp/(2l)`.

The coupled pair earns its place: because both modes share one phase velocity,
the differential and common transmissions are *exactly* the odd- and even-mode
transmission coefficients. That gives Stage 6 a mixed-mode reference that does
not come from scikit-rf, so the validation will not be circular.

Five datasets, about 310 kB total: an ideal 10 mm line, the same line with
loss, a 75 ohm 50 mm line in a 50 ohm system, a 30 mm coupled pair, and a 60
ohm termination. `01__generate_datasets.py` rewrites `01_datasets.md` from the
same constants it feeds to the models, so the documented assumptions cannot
drift from the data. `tests/test_datasets.py` asserts the documented numbers
against the committed files rather than against the generator.

**Known limitation, documented rather than hidden.** The loss model is not
causal: a constant loss tangent with a constant permittivity violates the
Kramers-Kronig relations. These files are valid frequency-domain references and
must not be used to validate a future time-domain transform.

**Next:** Stage 3 — S-parameter analysis (magnitude in dB, phase, return loss,
insertion loss) with the sign conventions stated explicitly.

---

## 2026-12-10 — Stage 0: repository scaffold

**Status:** Stage 0 in progress. Nothing pushed to any remote.

**Goal.** Portfolio Project 2 of three, specified in
`~/repos/engineering_portfolio_prompts.md`: a Python toolkit for automated
Touchstone analysis and high-frequency interconnect characterization, targeting
Signal Integrity / Power Integrity / scientific-Python roles.

**Decisions taken (2026-12-10).**

- **MIT license** — chosen by Kris. Shortest permissive license, carries the
  "AS IS" warranty disclaimer that matters when publishing numerical
  engineering code.
- **v1 scope: core + mixed-mode only.** Core = S-parameters, group delay,
  network comparison. The one advanced feature is single-ended to
  differential/common-mode conversion, because it is textbook-defined,
  independently verifiable against scikit-rf `se2gmm`, and the most relevant
  analysis for SI/package work. TDR and impedance analysis are deferred rather
  than shipped on unverified formulas.
- **MyPy over Pyright** — pure-pip, no Node runtime needed in CI.
- **argparse over Click/Typer** — four subcommands do not justify a dependency.
- **Own group-delay implementation despite `skrf.Network.group_delay`** — the
  unwrapping strategy, explicit units and non-uniform-grid handling are the
  point of the module. It is validated against a closed-form delay line *and*
  cross-checked against scikit-rf. Documented openly in the README.
- **Formulas cite SI/PI literature** (Pozar, Bogatin, Hall & Heck, Bockelman &
  Eisenstadt, IEEE Std 370) in `REFERENCES.md` and in docstrings. Citations
  only — no text or figures reproduced into a public repository.
- **Dataset scope:** package/PCB-level interconnect, 10 MHz – 20 GHz, ~10 mm
  channel, fully synthetic. No proprietary or employer data, per the portfolio
  rules.

**Environment.** Local `.venv` on Python 3.13.15 (global interpreter untouched):
scikit-rf 2.3.0, numpy 2.5.5, scipy 1.18.1, pandas 3.1.2, matplotlib 3.11.2,
pytest 9.2.0, ruff 0.17.7, mypy 2.4.1.

**How to resume.** Stages are tracked as tasks; the plan is the ten-stage table
in the session that created this file. Next after Stage 0: Stage 1 — domain
models, Touchstone loader and error types.
