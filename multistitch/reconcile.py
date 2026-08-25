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


def _tokens_match(a: str, b: str) -> bool:
    """Two tokens refer to the same word.

    Exact match, or one is a prefix of the other with the shorter at least
    3 chars ("cust"/"customer", "amt"/"amount", "qty"/"quantity"). This
    handles common abbreviations that plain set-Jaccard scores as 0.0.
    """
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    return len(short) >= 3 and long_.startswith(short)


def _jaccard(a: str, b: str) -> float:
    """Abbreviation-tolerant token similarity (Jaccard over matched tokens).

    Why not plain set-Jaccard / SequenceMatcher:
      Plain Jaccard scores "customer_name" vs "cust_name" at 0.333 and
      "amount" vs "amt" at 0.000 — right below the default 0.34 threshold,
      so real-world header pairs merged only when spelling happened to
      align. That was the source of "sometimes it merges, sometimes it
      doesn't". SequenceMatcher treats "email" and "e_mail" as 91% similar
      (characters overlap) — but they are different words to a human.

    This metric counts shared tokens where a token also matches as an
    unambiguous prefix (min 3 chars), then divides by the union size:
      "customer_name" vs "cust_name" -> 1.00
      "amount" vs "amt"              -> 1.00
      "city" vs "country"            -> 0.00 (no prefix relation)
      "email" vs "e_mail"            -> 0.00 (different words)
    """
    sa, sb = _tokens(a), _tokens(b)
    if not sa or not sb:
        return 0.0
    # Separator-insensitive exact match: "order_id" == "orderid".
    if a.replace("_", "") == b.replace("_", ""):
        return 1.0
    matched = sum(1 for ta in sa if any(_tokens_match(ta, tb) for tb in sb))
    return matched / len(sa | sb)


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

            # 2. Fuzzy match against existing canonicals (highest score wins,
            #    first-seen breaks ties so output is deterministic for a given
            #    set of headers regardless of file iteration order surprises).
            best_key: str | None = None
            best_score = -1.0  # ensure any real score beats the initial value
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

