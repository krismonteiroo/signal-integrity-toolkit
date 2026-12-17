# INDEX — signal-integrity-toolkit

File registry for this repository. The naming convention itself is defined once
in `~/repos/_kris-hub/CLAUDE.md` — do not restate it here.

**Scope note:** the numbering convention applies to generated work-unit files
(standalone scripts and the documents they produce). The importable package
source under `src/si_toolkit/` uses ordinary module names, as in
`selex-translate/logic/`, because numbered module names are not valid Python
imports.

| N | Files | Folder | Date | Description |
|---|---|---|---|---|
| 01 | `01__generate_datasets.py`, `01_datasets.md`, `data/synthetic/*.s1p .s2p .s4p` | root, `data/synthetic/` | 2026-12-10 | Generator for the eight synthetic Touchstone datasets (incl. the TDR staircase pair), plus the documentation of their assumptions. The script rewrites the document from the same constants it feeds to the models, so the two cannot drift apart. |
| 02 | `02__generate_docs_figures.py`, `docs/images/*.png` | root, `docs/images/` | 2026-12-10 | Generates the six example figures used by `README.md`, from the shipped datasets through the public API, so the documentation cannot show a plot the library does not produce. |
| 03 | `03_tdr_plan.md` | root | 2026-12-15 | Implementation plan for the TDR mode: signal path, the three known traps (DC extrapolation, resolution/range, windowing), verification-first order of work, open questions. |
| 04 | `04__generate_screenshots.py`, `docs/images/app-*.png` | root, `docs/images/` | 2026-12-17 | Takes the four browser-interface screenshots used by `README.md`, by driving the real application with Playwright. Opens only the shipped synthetic datasets and runs against a scratch `SI_TOOLKIT_HOME`, so no local measurement and no saved analysis from the machine can reach a published image. |

**Next free number: `05`**

## Unnumbered meta files

| File | Purpose |
|---|---|
| `INDEX.md` | this registry |
| `LOG.md` | session continuation log |
| `README.md` | project documentation (public-facing) |
| `REFERENCES.md` | signal/power integrity literature backing each formula |

The browser interface lives in `src/si_toolkit/gui/` and is installed by the
optional `[gui]` extra; like the rest of the package source it uses ordinary
module names rather than the work-unit numbering.
