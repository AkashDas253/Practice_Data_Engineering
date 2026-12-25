from typing import Callable

import pyarrow as pa

from .config import ColumnConfig


def build_schema(columns: list[ColumnConfig]) -> pa.Schema:
    return pa.schema([pa.field(column.name, _arrow_type(column)) for column in columns])


def _arrow_type(column: ColumnConfig) -> pa.DataType:
    builder = ARROW_TYPES.get(column.type)
    if builder is None:
        raise ValueError(f"column '{column.name}': unknown type '{column.type}'")
    try:
        return builder(column.options)
    except ValueError as error:
        raise ValueError(f"column '{column.name}': {error}") from None


def _sequence_type(options: dict) -> pa.DataType:
    is_float = isinstance(options.get("start", 1), float) or isinstance(options.get("step", 1), float)
    return pa.float64() if is_float else pa.int64()


def _category_type(options: dict) -> pa.DataType:
    kinds = {type(value) for value in options["values"]}
    if kinds == {str}:
        return pa.string()
    if kinds == {bool}:
        return pa.bool_()
    if kinds == {int}:
        return pa.int64()
    if kinds <= {int, float}:
        return pa.float64()
    raise ValueError("category values must be all text, all booleans or all numbers")


ARROW_TYPES: dict[str, Callable[[dict], pa.DataType]] = {
    "sequence": _sequence_type,
    "int": lambda options: pa.int64(),
    "float": lambda options: pa.float64(),
    "category": _category_type,
    "bool": lambda options: pa.bool_(),
    "uuid": lambda options: pa.string(),
    "date": lambda options: pa.date32(),
    "timestamp": lambda options: pa.timestamp("us"),
    "event_time": lambda options: pa.timestamp("us", tz="UTC"),
}
