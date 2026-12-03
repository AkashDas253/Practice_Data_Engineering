import pytest

from schema_comparator.typemap import is_narrowing, normalize_type


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("INTEGER", "integer"),
        ("bigint(20) unsigned", "integer"),
        ("INT8", "integer"),
        ("VARCHAR(255)", "text"),
        ("character varying", "text"),
        ("longtext", "text"),
        ("string", "text"),
        ("DOUBLE PRECISION", "float"),
        ("decimal(10,2)", "decimal"),
        ("NUMERIC", "decimal"),
        ("timestamp with time zone", "datetime"),
        ("DATE", "date"),
        ("BLOB", "binary"),
        ("BOOLEAN", "boolean"),
        ("jsonb", "json"),
        ("JSON", "json"),
        ("", "unknown"),
        ("point", "other"),
    ],
)
def test_normalize_type(raw, expected):
    assert normalize_type(raw) == expected


@pytest.mark.parametrize(
    "old, new, expected",
    [
        ("VARCHAR(100)", "VARCHAR(50)", True),
        ("VARCHAR(50)", "VARCHAR(100)", False),
        ("decimal(10,2)", "decimal(8,2)", True),
        ("decimal(10,2)", "decimal(10,4)", True),
        ("decimal(10,2)", "decimal(12,2)", False),
        ("int(11)", "int(10)", False),
        ("TEXT", "VARCHAR(10)", False),
        ("VARCHAR(10)", "VARCHAR(10)", False),
        ("varbinary(64)", "varbinary(16)", True),
    ],
)
def test_is_narrowing(old, new, expected):
    assert is_narrowing(old, new) is expected
