from typing import Callable

from .config import ColumnConfig, SqliteConfig


def build_create_table(config: SqliteConfig) -> str:
    definitions = ", ".join(
        f"{_quote(column.name)} {_sql_type(column)}" for column in config.columns
    )
    guard = "IF NOT EXISTS " if config.if_exists == "append" else ""
    return f"CREATE TABLE {guard}{_quote(config.table)} ({definitions})"


def build_drop_table(config: SqliteConfig) -> str:
    return f"DROP TABLE IF EXISTS {_quote(config.table)}"


def build_insert(config: SqliteConfig) -> str:
    names = ", ".join(_quote(column.name) for column in config.columns)
    marks = ", ".join("?" for _ in config.columns)
    return f"INSERT INTO {_quote(config.table)} ({names}) VALUES ({marks})"


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _sql_type(column: ColumnConfig) -> str:
    builder = SQL_TYPES.get(column.type)
    if builder is None:
        raise ValueError(f"column '{column.name}': unknown type '{column.type}'")
    try:
        return builder(column.options)
    except ValueError as error:
        raise ValueError(f"column '{column.name}': {error}") from None


def _sequence_type(options: dict) -> str:
    is_float = isinstance(options.get("start", 1), float) or isinstance(options.get("step", 1), float)
    return "REAL" if is_float else "INTEGER"


def _category_type(options: dict) -> str:
    kinds = {type(value) for value in options["values"]}
    if kinds == {str}:
        return "TEXT"
    if kinds == {bool}:
        return "BOOLEAN"
    if kinds == {int}:
        return "INTEGER"
    if kinds <= {int, float}:
        return "REAL"
    raise ValueError("category values must be all text, all booleans or all numbers")


SQL_TYPES: dict[str, Callable[[dict], str]] = {
    "sequence": _sequence_type,
    "int": lambda options: "INTEGER",
    "float": lambda options: "REAL",
    "category": _category_type,
    "bool": lambda options: "BOOLEAN",
    "uuid": lambda options: "TEXT",
    "date": lambda options: "DATE",
    "timestamp": lambda options: "TIMESTAMP",
}
