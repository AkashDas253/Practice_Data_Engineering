from schema_comparator.models import Column, Schema
from schema_comparator.typemap import normalize_type


def to_contract(schema: Schema) -> dict:
    """Convert a Schema into the contract document format."""
    return {
        "tables": {
            table: [
                {"name": c.name, "type": c.raw_type, "nullable": c.nullable, "is_key": c.is_key}
                for c in sorted(columns, key=lambda col: col.position)
            ]
            for table, columns in sorted(schema.items())
        }
    }


def from_contract(document) -> Schema:
    """Build a Schema from a contract document, rejecting malformed input with a clear message."""
    if isinstance(document, dict) and "variant_id" in document:
        raise ValueError("This is a File Schema Scraper file; pass the scraper's output folder instead")
    if not isinstance(document, dict) or not isinstance(document.get("tables"), dict):
        raise ValueError("Contract must be a JSON object with a `tables` object")

    schema: Schema = {}
    for table, columns in document["tables"].items():
        if not isinstance(columns, list):
            raise ValueError(f"Table `{table}` must be a list of columns")
        seen: set[str] = set()
        parsed = []
        for position, entry in enumerate(columns, start=1):
            parsed.append(_column(table, position, entry, seen))
        schema[table] = parsed
    return schema


def _column(table: str, position: int, entry, seen: set[str]) -> Column:
    where = f"column {position} of table `{table}`"
    if not isinstance(entry, dict):
        raise ValueError(f"The {where} must be an object")
    name = entry.get("name")
    if not isinstance(name, str) or not name:
        raise ValueError(f"The {where} needs a non-empty `name`")
    if name in seen:
        raise ValueError(f"Duplicate column `{name}` in table `{table}`")
    seen.add(name)

    raw_type = entry.get("type", "")
    if not isinstance(raw_type, str):
        raise ValueError(f"`type` of `{table}.{name}` must be a string")
    flags = {}
    for key, default in (("nullable", True), ("is_key", False)):
        value = entry.get(key, default)
        if not isinstance(value, bool):
            raise ValueError(f"`{key}` of `{table}.{name}` must be true or false")
        flags[key] = value
    return Column(table, name, position, raw_type, normalize_type(raw_type), flags["nullable"], flags["is_key"])
