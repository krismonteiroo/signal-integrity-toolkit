"""Signal Integrity Toolkit.

Automated analysis of Touchstone files for high-frequency interconnect
characterization: S-parameter magnitude and phase, return and insertion loss,
group delay, mixed-mode conversion, and comparison between networks.

All numerical conventions (units, signs, and mathematical definitions) are
documented in ``README.md`` and the literature references in ``REFERENCES.md``.
"""

__version__ = "0.1.0"

#: Kept here rather than read back from the installed metadata, so the
#: credit line works the same whether the package was installed or is being
#: run straight out of a checkout. It matches ``pyproject.toml``.
__author__ = "Kristoffer Monteiro"
__repository__ = "https://github.com/krismonteiroo/signal-integrity-toolkit"

__all__ = ["__author__", "__repository__", "__version__"]
