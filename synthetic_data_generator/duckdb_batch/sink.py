from typing import Iterable

import duckdb

from .config import DuckdbConfig
from .schema import build_create_table, build_insert


def write_table(config: DuckdbConfig, batches: Iterable[list[list]]) -> int:
    create_sql = build_create_table(config)
    insert_sql = build_insert(config)
    config.path.parent.mkdir(parents=True, exist_ok=True)
    existed = config.path.exists()
    connection = duckdb.connect(str(config.path))
    rows_written = 0

    try:
        connection.execute("BEGIN TRANSACTION")
        connection.execute(create_sql)
        for batch in batches:
            connection.executemany(insert_sql, batch)
            rows_written += len(batch)
        connection.execute("COMMIT")
    except BaseException:
        _rollback(connection)
        connection.close()
        if not existed:
            _remove(config)
        raise

    connection.close()
    return rows_written


def _rollback(connection) -> None:
    try:
        connection.execute("ROLLBACK")
    except duckdb.Error:
        pass


def _remove(config: DuckdbConfig) -> None:
    config.path.unlink(missing_ok=True)
    config.path.with_name(config.path.name + ".wal").unlink(missing_ok=True)
