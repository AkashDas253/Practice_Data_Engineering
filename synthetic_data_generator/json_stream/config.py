from dataclasses import dataclass, field
from pathlib import Path

import yaml

OUTPUT_TYPES = ("file", "stdout", "http")


@dataclass(frozen=True)
class ColumnConfig:
    name: str
    type: str
    null_rate: float = 0.0
    options: dict = field(default_factory=dict)


@dataclass(frozen=True)
class OutputConfig:
    type: str
    path: Path | None = None
    url: str | None = None


@dataclass(frozen=True)
class StreamConfig:
    output: OutputConfig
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

    return StreamConfig(
        output=_parse_output(_require_mapping(raw, "output"), source),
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


def _parse_output(output: dict, source: Path) -> OutputConfig:
    kind = output.get("type")
    if kind not in OUTPUT_TYPES:
        raise ValueError(f"'output.type' must be one of: {', '.join(OUTPUT_TYPES)}")
    if kind == "file":
        return OutputConfig(kind, path=_resolve_path(output, source))
    if kind == "http":
        return OutputConfig(kind, url=_http_url(output))
    return OutputConfig(kind)


def _resolve_path(output: dict, source: Path) -> Path:
    if not output.get("path"):
        raise ValueError("'output.path' is required for a file output")
    path = Path(output["path"])
    return path if path.is_absolute() else source.resolve().parent / path


def _http_url(output: dict) -> str:
    url = output.get("url")
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        raise ValueError("'output.url' must start with http:// or https://")
    return url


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
