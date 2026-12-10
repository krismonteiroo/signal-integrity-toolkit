# Signal Integrity Toolkit

Automated analysis of Touchstone files for high-frequency interconnect
characterization.

> **Status: under construction.** This README is filled in progressively as the
> toolkit is implemented. Nothing below claims a capability that has not been
> executed and tested.

## Project overview

`signal-integrity-toolkit` is a Python package and command-line tool for
engineers working on RF, PCB, package and semiconductor interconnect. It reads
Touchstone files, computes the standard frequency-domain figures of merit, and
produces reproducible plots, CSV/JSON exports and reports.

## Engineering motivation

Touchstone files arrive from electromagnetic solvers and from vector network
analyzers in large numbers, and the routine questions asked of them are always
the same: how much insertion loss does this channel have, where is the return
loss acceptable, is the group delay flat, how does this build compare against
the reference. Doing that interactively in a solver GUI is slow and not
reproducible. This toolkit makes those answers scriptable, versionable and
testable, with every numerical convention written down instead of implied.

## Installation

```bash
git clone <repository-url>
cd signal-integrity-toolkit
python -m venv .venv
.venv/Scripts/activate      # Windows
# source .venv/bin/activate # Linux / macOS
pip install -e ".[dev]"
```

Requires Python 3.12 or newer.

## Development

```bash
ruff check .          # lint
ruff format .         # format
mypy                  # static type checking (strict)
pytest                # test suite
```

## License

MIT — see [LICENSE](LICENSE).
