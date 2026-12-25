from schema_comparator import diff
from schema_comparator.diff import diff_schemas
from schema_comparator.models import Column, fingerprint
from schema_comparator.typemap import normalize_type


def col(table, name, position=1, raw="TEXT", nullable=True, key=False):
    return Column(table, name, position, raw, normalize_type(raw), nullable, key)


def kinds(changes):
    return [c.kind for c in changes]


def test_identical_schemas_have_no_changes():
    schema = {"t": [col("t", "a")]}
    assert diff_schemas(schema, schema) == []


def test_table_added_and_dropped():
    changes = diff_schemas({"old": [col("old", "a")]}, {"new": [col("new", "a")]})
    assert kinds(changes) == [diff.TABLE_DROPPED, diff.TABLE_ADDED]
    assert [c.breaking for c in changes] == [True, False]


def test_column_added_is_breaking_only_when_required():
    old = {"t": [col("t", "a")]}
    new = {"t": [col("t", "a"), col("t", "b", 2, nullable=True), col("t", "c", 3, nullable=False)]}
    changes = diff_schemas(old, new)
    assert kinds(changes) == [diff.COLUMN_ADDED, diff.COLUMN_ADDED]
    assert [c.breaking for c in changes] == [False, True]


def test_column_dropped_is_breaking():
    changes = diff_schemas({"t": [col("t", "a"), col("t", "zzz", 2, "INTEGER")]}, {"t": [col("t", "a")]})
    assert kinds(changes) == [diff.COLUMN_DROPPED]
    assert changes[0].breaking


def test_rename_detected_when_names_are_similar_and_types_match():
    old = {"t": [col("t", "emp_name")]}
    new = {"t": [col("t", "employee_name")]}
    changes = diff_schemas(old, new)
    assert kinds(changes) == [diff.COLUMN_RENAMED]
    assert changes[0].old == "emp_name" and changes[0].new == "employee_name"


def test_no_rename_when_types_differ_or_names_unrelated():
    changes = diff_schemas({"t": [col("t", "salary", raw="REAL")]}, {"t": [col("t", "pay", raw="TEXT")]})
    assert sorted(kinds(changes)) == [diff.COLUMN_ADDED, diff.COLUMN_DROPPED]


def test_rename_also_reports_type_detail_change():
    old = {"t": [col("t", "emp_name", raw="VARCHAR(50)")]}
    new = {"t": [col("t", "employee_name", raw="VARCHAR(100)")]}
    assert kinds(diff_schemas(old, new)) == [diff.COLUMN_RENAMED, diff.TYPE_DETAIL_CHANGED]


def test_type_family_change_is_breaking_but_detail_change_is_not():
    family = diff_schemas({"t": [col("t", "a", raw="REAL")]}, {"t": [col("t", "a", raw="TEXT")]})
    assert kinds(family) == [diff.TYPE_CHANGED] and family[0].breaking
    detail = diff_schemas({"t": [col("t", "a", raw="VARCHAR(50)")]}, {"t": [col("t", "a", raw="VARCHAR(100)")]})
    assert kinds(detail) == [diff.TYPE_DETAIL_CHANGED] and not detail[0].breaking


def test_nullability_change_direction():
    required = diff_schemas({"t": [col("t", "a", nullable=True)]}, {"t": [col("t", "a", nullable=False)]})
    relaxed = diff_schemas({"t": [col("t", "a", nullable=False)]}, {"t": [col("t", "a", nullable=True)]})
    assert required[0].kind == diff.NULLABILITY_CHANGED and required[0].breaking
    assert relaxed[0].kind == diff.NULLABILITY_CHANGED and not relaxed[0].breaking


def test_key_change_is_breaking():
    changes = diff_schemas({"t": [col("t", "a", key=False)]}, {"t": [col("t", "a", key=True)]})
    assert kinds(changes) == [diff.KEY_CHANGED] and changes[0].breaking


def test_column_reorder_changes_nothing():
    old = {"t": [col("t", "a", 1), col("t", "b", 2)]}
    new = {"t": [col("t", "b", 1), col("t", "a", 2)]}
    assert diff_schemas(old, new) == []
    assert fingerprint(old) == fingerprint(new)


def test_fingerprint_changes_exactly_when_diff_finds_changes():
    base = {"t": [col("t", "a", raw="VARCHAR(50)", nullable=True, key=False)]}
    variants = [
        {"t": [col("t", "a", raw="VARCHAR(60)", nullable=True, key=False)]},
        {"t": [col("t", "a", raw="VARCHAR(50)", nullable=False, key=False)]},
        {"t": [col("t", "a", raw="VARCHAR(50)", nullable=True, key=True)]},
        {"t": [col("t", "b", raw="VARCHAR(50)", nullable=True, key=False)]},
        {"u": [col("u", "a", raw="VARCHAR(50)", nullable=True, key=False)]},
    ]
    for variant in variants:
        assert fingerprint(variant) != fingerprint(base)
        assert diff_schemas(base, variant)


def test_table_rename_detected_when_columns_match():
    old = {"users_2025": [col("users_2025", "id", raw="INTEGER"), col("users_2025", "name"), col("users_2025", "email")]}
    new = {"users_2026": [col("users_2026", "id", raw="INTEGER"), col("users_2026", "name"), col("users_2026", "email")]}
    changes = diff_schemas(old, new)
    assert kinds(changes) == [diff.TABLE_RENAMED]
    assert changes[0].old == "users_2025" and changes[0].new == "users_2026" and changes[0].breaking


def test_table_rename_still_reports_column_changes():
    old = {"a": [col("a", "id", raw="INTEGER"), col("a", "name"), col("a", "email"), col("a", "phone")]}
    new = {"b": [col("b", "id", raw="INTEGER"), col("b", "name"), col("b", "email"), col("b", "phone"), col("b", "city", 5)]}
    assert kinds(diff_schemas(old, new)) == [diff.TABLE_RENAMED, diff.COLUMN_ADDED]


def test_no_table_rename_for_unrelated_or_tiny_tables():
    unrelated = diff_schemas(
        {"a": [col("a", "id", raw="INTEGER"), col("a", "title")]},
        {"b": [col("b", "id", raw="INTEGER"), col("b", "city")]},
    )
    assert kinds(unrelated) == [diff.TABLE_DROPPED, diff.TABLE_ADDED]
    tiny = diff_schemas({"a": [col("a", "id")]}, {"b": [col("b", "id")]})
    assert kinds(tiny) == [diff.TABLE_DROPPED, diff.TABLE_ADDED]


def test_best_table_rename_pairing_wins():
    cols = lambda t: [col(t, "id", raw="INTEGER"), col(t, "name"), col(t, "email")]
    old = {"a": cols("a"), "b": [col("b", "x"), col("b", "y")]}
    new = {"a2": cols("a2"), "b2": [col("b2", "x"), col("b2", "y")]}
    renames = [(c.old, c.new) for c in diff_schemas(old, new) if c.kind == diff.TABLE_RENAMED]
    assert sorted(renames) == [("a", "a2"), ("b", "b2")]


def test_narrowing_a_sized_type_is_breaking():
    narrowed = diff_schemas({"t": [col("t", "a", raw="VARCHAR(100)")]}, {"t": [col("t", "a", raw="VARCHAR(50)")]})
    assert kinds(narrowed) == [diff.TYPE_DETAIL_CHANGED] and narrowed[0].breaking
    assert "narrowed" in narrowed[0].message
    widened = diff_schemas({"t": [col("t", "a", raw="VARCHAR(50)")]}, {"t": [col("t", "a", raw="VARCHAR(100)")]})
    assert not widened[0].breaking and "narrowed" not in widened[0].message
