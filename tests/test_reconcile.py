"""Tests for multistitch.reconcile — header normalization + fuzzy matching."""

from multistitch.reconcile import normalize, reconcile_headers


# ---------- normalize() ----------


def test_normalize_lowercases():
    assert normalize("Email") == "email"


def test_normalize_strips_whitespace():
    assert normalize("  name  ") == "name"


def test_normalize_collapses_punctuation_to_underscore():
    # "Customer Name" -> "customer_name"
    assert normalize("Customer Name") == "customer_name"


def test_normalize_drops_trailing_underscore():
    assert normalize("name!") == "name"


def test_normalize_collapses_internal_punctuation_runs():
    # Multiple non-word chars in a row collapse to one underscore
    assert normalize("a!!b") == "a_b"
    assert normalize("a  b") == "a_b"


# ---------- reconcile_headers() ----------


def test_reconcile_single_file_passes_through_headers():
    canon, groups = reconcile_headers([["Customer Name", "Email"]])
    assert canon == ["customer_name", "email"]
    assert groups == {"customer_name": ["Customer Name"], "email": ["Email"]}


def test_reconcile_exact_match_after_normalize_returns_same_canonical():
    # "Email" and "email" normalize identically → one canonical key
    canon, groups = reconcile_headers([["Email", "Amount"], ["email", "Amount"]])
    assert canon == ["email", "amount"]
    assert groups == {"email": ["Email", "email"], "amount": ["Amount"]}


def test_reconcile_preserves_order_from_first_file():
    # Order from the first file's headers drives the canonical column order.
    canon, _ = reconcile_headers([["c", "a", "b"], ["a", "b"]])
    assert canon == ["c", "a", "b"]


def test_reconcile_unknown_threshold_separates_dissimilar_columns():
    # "city" and "country" should NOT merge.
    canon, groups = reconcile_headers([["city"], ["country"]])
    assert canon == ["city", "country"]
    assert groups == {"city": ["city"], "country": ["country"]}


def test_reconcile_appends_new_columns_from_later_files():
    # Second file introduces "phone" — must appear in canonical output.
    canon, _ = reconcile_headers([["name", "email"], ["name", "phone"]])
    assert canon == ["name", "email", "phone"]


def test_reconcile_customer_name_and_name_fuzzy_match():
    """This is the canonical use case: same logical column, different names."""
    canon, groups = reconcile_headers(
        [["Customer Name", "Email"], ["name", "Email"]]
    )
    # Both columns from the first file appear, in order. The second file's
    # "name" gets folded into the first file's "customer_name" canonical key.
    assert "customer_name" in canon
    canonical_key = "customer_name"
    assert sorted(groups[canonical_key]) == ["Customer Name", "name"]
    # No duplicate "name" canonical key
    assert "name" not in canon


def test_reconcile_token_order_does_not_matter():
    """Jaccard is set-based, so "first_name" and "name_first" must merge."""
    canon, groups = reconcile_headers([["first_name"], ["name_first"]])
    assert len(canon) == 1
    canonical_key = canon[0]
    assert sorted(groups[canonical_key]) == ["first_name", "name_first"]


def test_reconcile_threshold_above_max_score_keeps_separate_columns():
    """threshold above 1.0 forces strict-only mode (exact normalize match)."""
    # "customer_name" vs "name" have Jaccard 0.5; threshold=0.99 forces them apart
    canon, _ = reconcile_headers(
        [["Customer Name"], ["name"]], threshold=0.99
    )
    assert canon == ["customer_name", "name"]


def test_reconcile_threshold_one_requires_full_token_overlap():
    """threshold=1.0 only merges identical token sets (order-independent)."""
    # "first_name" and "name_first" have identical token sets -> merge at threshold 1
    canon, _ = reconcile_headers(
        [["first_name"], ["name_first"]], threshold=1.0
    )
    assert len(canon) == 1
    # "customer_name" vs "name" share only one token -> don't merge at threshold 1
    canon2, _ = reconcile_headers(
        [["Customer Name"], ["name"]], threshold=1.0
    )
    assert canon2 == ["customer_name", "name"]


def test_reconcile_zero_threshold_is_maximally_permissive():
    """Documented behavior: threshold=0 collapses every column to the first
    file's first column. (Use threshold > 0.5 for sane behavior.)"""
    canon, _ = reconcile_headers([["a"], ["b"]], threshold=0.0)
    assert canon == ["a"]
    canon, _ = reconcile_headers([["alpha"], ["beta"]], threshold=0.0)
    assert canon == ["alpha"]


def test_reconcile_low_threshold_rejects_zero_score_candidates():
    """Threshold > 0 forces minimum one shared token (Jaccard > 0)."""
    # alpha vs beta share no tokens -> Jaccard 0 -> rejected at threshold 0.01
    canon, _ = reconcile_headers([["alpha"], ["beta"]], threshold=0.01)
    assert canon == ["alpha", "beta"]


def test_normalize_handles_non_ascii():
    """Unicode letters survive normalization as word chars (\\w)."""
    assert normalize("naïve") == "naïve"
    assert normalize("café") == "café"
    # Punctuation still collapses
    assert normalize("año!") == "año"


# --- Regression: flaky merges (threshold hairline + order dependence) ---

def test_abbreviated_header_variants_merge():
    """customer_name vs cust_name scored 0.333 vs 0.34 threshold -> dropped."""
    co, groups = reconcile_headers(
        [["Customer Name", "amount"], ["cust_name", "amount"]]
    )
    assert len(co) == 2
    assert sorted(groups["customer_name"]) == ["Customer Name", "cust_name"]


def test_reconciliation_is_order_independent():
    """Same header set in different file order must give same grouping."""
    a = [["customer_name", "amount"], ["cust_name", "amount"]]
    b = [["cust_name", "amount"], ["customer_name", "amount"]]
    co1, g1 = reconcile_headers(a)
    co2, g2 = reconcile_headers(b)
    assert len(co1) == len(co2) == 2
    # Canonical key spelling differs (first file's spelling wins by design);
    # the PARTITION of original headers into columns must be identical.
    parts1 = sorted(sorted(members) for members in g1.values())
    parts2 = sorted(sorted(members) for members in g2.values())
    assert parts1 == parts2
    assert parts1 == [["amount"], ["cust_name", "customer_name"]]


def test_prefix_match_does_not_overreach():
    """Distinct words sharing a prefix must stay separate columns."""
    co, _ = reconcile_headers([["name"], ["username"]])
    assert co == ["name", "username"]
