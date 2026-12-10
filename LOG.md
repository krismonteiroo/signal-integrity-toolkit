# LOG — signal-integrity-toolkit

Session continuation log. Newest entries at the top.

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
