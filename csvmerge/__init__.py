"""csvmerge — Power-Query-quality CSV merging, stdlib-only."""

__version__ = "0.1.0"
__all__ = ["merge", "MergeResult", "__version__"]

from .merger import MergeResult, merge
