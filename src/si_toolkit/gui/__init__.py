"""Browser interface, built on Streamlit.

This package is an adapter, not an application. Every number it shows comes
from :mod:`si_toolkit.core` and every figure from :mod:`si_toolkit.viz`, both
already covered by the test suite. Nothing here computes anything.

The split inside the package is deliberate:

``state``
    Session-independent logic, with no Streamlit import anywhere in it:
    loading files, turning a toolkit error into a sentence worth showing, and
    deciding which parameters a network offers. Ordinary Python, tested like
    any other module.

``app``
    Widgets and layout only. It calls ``state`` and renders what comes back.

Keeping the logic out of the page is what makes the behaviour testable rather
than merely smoke-tested, and it means the same logic would serve a different
front end unchanged.

Streamlit is an optional dependency. Importing :mod:`si_toolkit` or using the
command line never pulls it in; install it with ``pip install -e ".[gui]"``.
"""
