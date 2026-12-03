import hashlib
import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Column:
    table: str
    name: str
    position: int
    raw_type: str
    norm_type: str
    nullable: bool
    is_key: bool = False


Schema = dict[str, list[Column]]


def fingerprint(schema: Schema) -> str:
    """Stable hash of a schema; column order is ignored."""
    rows = [
        [c.table, c.name, c.raw_type, c.norm_type, c.nullable, c.is_key]
        for table in sorted(schema)
        for c in sorted(schema[table], key=lambda col: col.name)
    ]
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()
