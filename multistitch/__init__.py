"""multistitch — Power-Query-quality CSV merging, stdlib-only."""

__version__ = "0.1.0"
__all__ = ["__version__"]

# Public API is re-exported lazily once submodules exist (avoids circular imports
# during incremental TDD-driven development).
def __getattr__(name):
    if name in ("merge", "MergeResult"):
        from . import merger
        return getattr(merger, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
