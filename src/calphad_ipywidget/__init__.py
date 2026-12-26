"""Widgets that make pycalphad easier to use in notebooks.

This ``__init__`` is deliberately light (imports on demand): pycalphad treats every
package starting with ``pycalphad_`` as a plugin and imports it from inside its own
``import pycalphad``. Importing anything heavy here would create a cycle.
"""

from importlib import import_module

_EXPORTS = {
    "CalphadWidget": ".widget",
    "BinaryAnalysis": ".core.analysis",
    "CalculationCancelled": ".jobs",
    "CalculationRequest": ".core.analysis",
    "DatabaseCatalog": ".core.catalog",
    "DatabaseSource": ".core.catalog",
    "DiagramResult": ".core.diagram",
    "IsoplethAnalysis": ".core.analysis",
    "IsoplethResult": ".core.isopleth",
    "OneAxisAnalysis": ".core.analysis",
    "ScheilAnalysis": ".core.analysis",
    "ScheilResult": ".core.solidification",
    "StepResult": ".core.results",
    "SystemDefinition": ".core.system",
    "TernaryAnalysis": ".core.analysis",
    "ValidationError": ".core.system",
}

__all__ = [
    "BinaryAnalysis",
    "CalculationCancelled",
    "CalculationRequest",
    "CalphadWidget",
    "DatabaseCatalog",
    "DatabaseSource",
    "DiagramResult",
    "IsoplethAnalysis",
    "IsoplethResult",
    "OneAxisAnalysis",
    "ScheilAnalysis",
    "ScheilResult",
    "StepResult",
    "SystemDefinition",
    "TernaryAnalysis",
    "ValidationError",
]


def __getattr__(name: str):
    if name in _EXPORTS:
        return getattr(import_module(_EXPORTS[name], __name__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return __all__
