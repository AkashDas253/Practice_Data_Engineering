import sqlite3
from pathlib import Path

from schema_comparator.models import Column, Schema
from schema_comparator.readers.base import BaseReader
from schema_comparator.typemap import normalize_type


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


class SQLiteReader(BaseReader):
    """Reads tables and views from a SQLite database file."""

    @property
    def name(self) -> str:
        return str(Path(self.source).resolve())

    def read_schema(self) -> Schema:
        path = Path(self.source)
        if not path.is_file():
            raise FileNotFoundError(f"SQLite file not found: {self.source}")

        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            tables = [
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            schema: Schema = {}
            for table in tables:
                info = conn.execute(f"PRAGMA table_info({_quote(table)})").fetchall()
                schema[table] = [
                    Column(table, name, cid + 1, declared or "", normalize_type(declared or ""), not notnull and pk == 0, pk > 0)
                    for cid, name, declared, notnull, _default, pk in info
                ]
            return schema
        finally:
            conn.close()
