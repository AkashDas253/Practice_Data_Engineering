from schema_comparator.models import Column, Schema
from schema_comparator.readers.base import BaseReader
from schema_comparator.readers.dburl import parse_database_url
from schema_comparator.typemap import normalize_type

QUERY = """
SELECT table_name, column_name, ordinal_position, column_type, is_nullable, column_key
FROM information_schema.columns
WHERE table_schema = %s
ORDER BY table_name, ordinal_position
"""


class MySQLReader(BaseReader):
    """Reads a MySQL database via information_schema; source is mysql://user:pass@host:port/database."""

    def __init__(self, source: str):
        super().__init__(source)
        self.url = parse_database_url(source, 3306, "mysql://user:password@host/database")

    @property
    def name(self) -> str:
        return f"mysql://{self.url.host}:{self.url.port}/{self.url.database}"

    def _fetch_rows(self) -> list[tuple]:
        try:
            import pymysql
        except ImportError as exc:
            raise RuntimeError("MySQL support needs: pip install 'schema-comparator[mysql]'") from exc

        conn = pymysql.connect(
            host=self.url.host, port=self.url.port, user=self.url.user,
            password=self.url.password, database=self.url.database,
        )
        try:
            with conn.cursor() as cursor:
                cursor.execute(QUERY, (self.url.database,))
                return list(cursor.fetchall())
        finally:
            conn.close()

    def read_schema(self) -> Schema:
        schema: Schema = {}
        for table, column, position, column_type, nullable, key in self._fetch_rows():
            schema.setdefault(table, []).append(
                Column(
                    table, column, int(position), column_type, normalize_type(column_type),
                    str(nullable).upper() == "YES", str(key).upper() == "PRI",
                )
            )
        return schema
