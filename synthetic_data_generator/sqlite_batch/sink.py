import sqlite3
from typing import Iterable

from .config import SqliteConfig
from .schema import build_create_table, build_drop_table, build_insert


def write_table(config: SqliteConfig, batches: Iterable[list[list]]) -> int:
    create_sql = build_create_table(config)
    insert_sql = build_insert(config)
    config.path.parent.mkdir(parents=True, exist_ok=True)
    existed = config.path.exists()
    connection = sqlite3.connect(str(config.path), isolation_level=None)
    rows_written = 0

    try:
        connection.execute("BEGIN")
        if config.if_exists == "replace":
            connection.execute(build_drop_table(config))
        connection.execute(create_sql)
        for batch in batches:
            connection.executemany(insert_sql, batch)
            rows_written += len(batch)
        connection.execute("COMMIT")
    except BaseException:
        _rollback(connection)
        connection.close()
        if not existed:
            config.path.unlink(missing_ok=True)
        raise

    connection.close()
    return rows_written


def _rollback(connection: sqlite3.Connection) -> None:
    try:
        connection.execute("ROLLBACK")
    except sqlite3.Error:
        pass
