from dataclasses import dataclass, field
from pathlib import Path

import yaml

FORMATS = ("csv", "ndjson")


@dataclass(frozen=True)
class ColumnConfig:
    name: str
    type: str
    null_rate: float = 0.0
    options: dict = field(default_factory=dict)


@dataclass(frozen=True)
class StreamConfig:
    directory: Path
    format: str
    delimiter: str
    header: bool
    rows_per_file: int
    rate: float
    duration: float | None
    events: int | None
    seed: int | None
    columns: list[ColumnConfig]


def load_config(yaml_path: str) -> StreamConfig:
    source = Path(yaml_path)
    with source.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    if not isinstance(raw, dict):
        raise ValueError("config must be a YAML mapping")

    duration = _optional_positive_number(raw, "duration")
    events = _optional_positive_int(raw, "events")
    if duration is None and events is None:
        raise ValueError("set 'events' or 'duration' so the stream stops")
    output = _require_mapping(raw, "output")

    return StreamConfig(
        directory=_resolve_directory(output, source),
        format=_format(output),
        delimiter=_delimiter(output),
        header=bool(output.get("header", True)),
        rows_per_file=_positive_int(raw, "rows_per_file", default=1000),
        rate=_rate(raw),
        duration=duration,
        events=events,
        seed=_optional_seed(raw),
        columns=_parse_columns(raw.get("columns")),
    )


def _require_mapping(raw: dict, key: str) -> dict:
    value = raw.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"'{key}' section is required")
    return value


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _positive_int(raw: dict, key: str, default: int) -> int:
    value = raw.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"'{key}' must be a positive integer")
    return value


def _rate(raw: dict) -> float:
    rate = raw.get("rate", 10)
    if not _is_number(rate) or rate < 0:
        raise ValueError("'rate' must be a number of events per second, 0 or more")
    return float(rate)


def _optional_positive_number(raw: dict, key: str) -> float | None:
    value = raw.get(key)
    if value is None:
        return None
    if not _is_number(value) or value <= 0:
        raise ValueError(f"'{key}' must be a positive number")
    return float(value)


def _optional_positive_int(raw: dict, key: str) -> int | None:
    value = raw.get(key)
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"'{key}' must be a positive integer")
    return value


def _optional_seed(raw: dict) -> int | None:
    seed = raw.get("seed")
    if seed is not None and (not isinstance(seed, int) or isinstance(seed, bool)):
        raise ValueError("'seed' must be an integer")
    return seed


def _format(output: dict) -> str:
    value = output.get("format", "csv")
    if value not in FORMATS:
        raise ValueError(f"'output.format' must be one of: {', '.join(FORMATS)}")
    return value


def _delimiter(output: dict) -> str:
    delimiter = output.get("delimiter", ",")
    if not isinstance(delimiter, str) or len(delimiter) != 1:
        raise ValueError("'output.delimiter' must be a single character")
    return delimiter


def _resolve_directory(output: dict, source: Path) -> Path:
    if not output.get("directory"):
        raise ValueError("'output.directory' is required")
    directory = Path(output["directory"])
    return directory if directory.is_absolute() else source.resolve().parent / directory


def _parse_columns(raw_columns) -> list[ColumnConfig]:
    if not isinstance(raw_columns, list) or not raw_columns:
        raise ValueError("'columns' must be a non-empty list")

    columns = []
    names = set()
    for item in raw_columns:
        column = _parse_column(item)
        if column.name in names:
            raise ValueError(f"duplicate column name '{column.name}'")
        names.add(column.name)
        columns.append(column)
    return columns


def _parse_column(item) -> ColumnConfig:
    if not isinstance(item, dict) or "name" not in item or "type" not in item:
        raise ValueError("each column needs 'name' and 'type'")

    options = dict(item)
    name = str(options.pop("name"))
    column_type = str(options.pop("type"))
    null_rate = options.pop("null_rate", 0.0)
    if not _is_number(null_rate) or not 0 <= null_rate <= 1:
        raise ValueError(f"column '{name}': null_rate must be between 0 and 1")
    return ColumnConfig(name, column_type, float(null_rate), options)
