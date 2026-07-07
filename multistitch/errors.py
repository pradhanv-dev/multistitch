"""Error types for multistitch.

- `MergeError`: a problem with the overall merge (config, missing files).
- `RowError`: a problem with one specific row (wrong field count, etc.).
"""

from dataclasses import dataclass
from typing import Any, List, Optional


class MergeError(Exception):
    """A problem affecting the merge as a whole (not a single row).

    Attributes:
        source: Optional path to the input file that triggered the error.
                None for pre-file errors (e.g. bad CLI arguments).
    """

    def __init__(self, message: str, *, source: Optional[str] = None) -> None:
        super().__init__(message)
        self.source = source


@dataclass
class RowError:
    """A problem with one specific data row.

    Attributes:
        message: Human-readable description of what went wrong.
        source: Path to the input file containing the bad row.
        row_number: 1-indexed line number in the source file (header = 1,
                    first data row = 2).
        data: The raw fields from the bad row (so the caller can write
              them to an error-report CSV).
    """

    message: str
    source: str
    row_number: int
    data: List[Any]

    def __str__(self) -> str:
        return f"{self.source}:{self.row_number}: {self.message}"
