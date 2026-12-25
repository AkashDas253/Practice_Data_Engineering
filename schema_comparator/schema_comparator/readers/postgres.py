from schema_comparator.models import Column, Schema
from schema_comparator.readers.base import BaseReader
from schema_comparator.readers.dburl import parse_database_url
from schema_comparator.typemap import normalize_type

QUERY = """
SELECT c.table_schema, c.table_name, c.column_name, c.ordinal_position, c.data_type,
       c.character_maximum_length, c.numeric_precision, c.numeric_scale, c.is_nullable,
       EXISTS (
           SELECT 1
           FROM information_schema.table_constraints tc
           JOIN information_schema.key_column_usage k
             ON k.constraint_name = tc.constraint_name
            AND k.table_schema = tc.table_schema
            AND k.table_name = tc.table_name
           WHERE tc.constraint_type = 'PRIMARY KEY'
             AND tc.table_schema = c.table_schema
             AND tc.table_name = c.table_name
             AND k.column_name = c.column_name
       ) AS is_key
FROM information_schema.columns c
WHERE c.table_schema NOT IN ('pg_catalog', 'information_schema')
ORDER BY c.table_schema, c.table_name, c.ordinal_position
"""


def full_type(data_type: str, length, precision, scale) -> str:
    """Rebuild a readable type such as numeric(10,2) or character varying(50)."""
    if data_type in ("character varying", "character") and length:
        return f"{data_type}({length})"
    if data_type == "numeric" and precision:
        return f"numeric({precision},{scale or 0})"
    return data_type


class PostgresReader(BaseReader):
    """Reads a PostgreSQL database; source is postgresql://user:pass@host:port/database."""

    def __init__(self, source: str):
        super().__init__(source)
        self.url = parse_database_url(source, 5432, "postgresql://user:password@host/database")

    @property
    def name(self) -> str:
        return f"postgresql://{self.url.host}:{self.url.port}/{self.url.database}"

    def _fetch_rows(self) -> list[tuple]:
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("PostgreSQL support needs: pip install 'schema-comparator[postgres]'") from exc

        with psycopg.connect(self.source) as conn:
            return list(conn.execute(QUERY).fetchall())

    def read_schema(self) -> Schema:
        schema: Schema = {}
        for schema_name, table, column, position, data_type, length, precision, scale, nullable, key in self._fetch_rows():
            label = table if schema_name == "public" else f"{schema_name}.{table}"
            raw = full_type(data_type, length, precision, scale)
            schema.setdefault(label, []).append(
                Column(label, column, int(position), raw, normalize_type(raw), str(nullable).upper() == "YES", bool(key))
            )
        return schema
