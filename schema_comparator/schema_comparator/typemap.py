import re

_INTEGER = {"integer", "int", "tinyint", "smallint", "mediumint", "bigint", "serial", "bigserial"}
_FLOAT = {"float", "double", "real"}
_DECIMAL = {"decimal", "numeric", "number", "money"}
_TEXT = {
    "char", "nchar", "varchar", "nvarchar", "character", "text", "tinytext",
    "mediumtext", "longtext", "clob", "string", "enum", "set", "uuid",
}
_BINARY = {"blob", "tinyblob", "mediumblob", "longblob", "binary", "varbinary", "bytea"}
_BOOLEAN = {"bool", "boolean"}
_DATETIME = {"datetime", "timestamp", "timestamptz"}


def normalize_type(raw: str) -> str:
    """Map a dialect-specific type name to a common type family."""
    base = re.split(r"[\s(]", raw.strip().lower(), maxsplit=1)[0]
    if not base:
        return "unknown"
    if base in _INTEGER or re.fullmatch(r"int\d+", base):
        return "integer"
    if base in _FLOAT or re.fullmatch(r"float\d+", base):
        return "float"
    if base in _DECIMAL:
        return "decimal"
    if base in _TEXT:
        return "text"
    if base in _BINARY:
        return "binary"
    if base in _BOOLEAN:
        return "boolean"
    if base in _DATETIME:
        return "datetime"
    if base in {"date", "time"}:
        return base
    if base in {"json", "jsonb"}:
        return "json"
    return "other"


_PARAMS = re.compile(r"\(([\d\s,]+)\)")
_SIZED_FAMILIES = {"text", "decimal", "binary"}


def is_narrowing(old_raw: str, new_raw: str) -> bool:
    """True when a sized type (varchar, decimal, binary) can now hold less than before."""
    if normalize_type(new_raw) not in _SIZED_FAMILIES:
        return False
    old, new = _params(old_raw), _params(new_raw)
    if not old or len(old) != len(new):
        return False
    if len(old) == 2:
        return new[1] < old[1] or new[0] - new[1] < old[0] - old[1]
    return new[0] < old[0]


def _params(raw: str) -> tuple[int, ...]:
    match = _PARAMS.search(raw)
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split(",") if part.strip())
