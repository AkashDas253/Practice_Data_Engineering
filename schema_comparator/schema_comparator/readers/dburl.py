from dataclasses import dataclass
from urllib.parse import unquote, urlparse


@dataclass(frozen=True)
class DatabaseUrl:
    host: str
    port: int
    user: str
    password: str
    database: str


def parse_database_url(source: str, default_port: int, example: str) -> DatabaseUrl:
    """Split a database URL into parts; `example` is shown when the database name is missing."""
    url = urlparse(source)
    database = url.path.lstrip("/")
    if not database:
        raise ValueError(f"Source needs a database name, for example: {example}")
    return DatabaseUrl(
        host=url.hostname or "localhost",
        port=url.port or default_port,
        user=unquote(url.username or ""),
        password=unquote(url.password or ""),
        database=database,
    )
