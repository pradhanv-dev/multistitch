"""Header normalization and fuzzy reconciliation for CSV merge.

Power Query's "Append Queries" requires identical headers across files. We do
better: we normalize headers (lowercase, strip punctuation, collapse whitespace)
and then fuzzy-match across files. The first file's header order is canonical;
later files contribute headers that don't fuzzy-match an existing canonical key.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Dict, List, Set, Tuple


# Match anything that's not a word character (letter/digit/underscore) or whitespace.
_PUNCT_RE = __import__("re").compile(r"[^\w\s]")
# Collapse runs of whitespace into a single underscore boundary.
_WS_RE = __import__("re").compile(r"\s+")


def normalize(header: str) -> str:
    """Reduce a header to a canonical lowercase, underscore-delimited key.

    Examples:
        "Customer Name"  -> "customer_name"
        "  EMAIL "       -> "email"
        "phone-number!"  -> "phone_number"
    """
    h = header.strip().lower()
    h = _PUNCT_RE.sub(" ", h)        # punctuation -> space
    h = _WS_RE.sub("_", h).strip("_")  # whitespace runs -> single underscore
    return h


def _tokens(key: str) -> Set[str]:
    """Split a normalized header into tokens. Empty -> empty set."""
    return set(t for t in key.split("_") if t)


def _jaccard(a: str, b: str) -> float:
    """Token-level Jaccard similarity.

    Why Jaccard over SequenceMatcher:
      SequenceMatcher treats "email" and "e_mail" as 91% similar (because the
      characters mostly overlap) — but they are different words to a human.
      Jaccard on underscore-split tokens treats them as 0% similar.

      SequenceMatcher scores "customer_name" vs "name" at ~0.47 (chars overlap).
      Jaccard on tokens scores them at 0.50 (one shared token "name" in a union
      of {"customer","name"}).

      SequenceMatcher scores "city" vs "country" at ~0.55 (some chars in common).
      Jaccard on tokens scores them at 0.00 (no shared tokens).

    Token Jaccard is the right metric for CSV headers.
    """
    sa, sb = _tokens(a), _tokens(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def reconcile_headers(
    files_headers: List[List[str]],
    threshold: float = 0.34,
) -> Tuple[List[str], Dict[str, List[str]]]:
    """Produce a canonical column order and a grouping of original headers.

    Args:
        files_headers: A list of header rows, one per input file.
        threshold: Minimum token-Jaccard similarity to consider two normalized
            headers as the same column. Default 0.34 — chosen so that
            "customer_name" ↔ "name" (Jaccard 0.50) merge while
            "city" ↔ "country" (Jaccard 0.00) stay apart. Tune via
            --threshold on the CLI.

    Returns:
        (canonical_order, groups) where:
          - canonical_order: canonical keys in first-seen order.
          - groups: dict mapping canonical key -> deduped list of original
            header strings from any file that mapped to that key.
    """
    canonical_order: List[str] = []
    groups: "OrderedDict[str, List[str]]" = OrderedDict()

    for headers in files_headers:
        for original in headers:
            key = normalize(original)

            # 1. Exact match after normalize: trivially the same column.
            if key in groups:
                if original not in groups[key]:
                    groups[key].append(original)
                continue

            # 2. Fuzzy match against existing canonicals (highest score wins).
            best_key: str | None = None
            best_score = -1.0  # ensure any real Jaccard beats the initial value
            for existing in groups:
                score = _jaccard(key, existing)
                if score > best_score:
                    best_key, best_score = existing, score

            if best_key is not None and best_score >= threshold:
                if original not in groups[best_key]:
                    groups[best_key].append(original)
            else:
                groups[key] = [original]
                canonical_order.append(key)

    return canonical_order, dict(groups)

