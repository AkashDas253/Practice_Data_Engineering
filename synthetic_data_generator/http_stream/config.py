from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_HOST = "127.0.0.1"


@dataclass(frozen=True)
class ColumnConfig:
    name: str
    type: str
    null_rate: float = 0.0
    options: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ServerConfig:
    host: str = DEFAULT_HOST
    port: int | None = None
    port_file: Path | None = None


@dataclass(frozen=True)
class StreamConfig:
    server: ServerConfig
    rate: float
    duration: float
    events: int | None
    stop_after_clients: int | None
    seed: int | None
    columns: list[ColumnConfig]


def load_config(yaml_path: str) -> StreamConfig:
    source = Path(yaml_path)
    with source.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    if not isinstance(raw, dict):
        raise ValueError("config must be a YAML mapping")

    duration = _optional_positive_number(raw, "duration")
    if duration is None:
        raise ValueError("'duration' is required: how many seconds the server stays up")

    return StreamConfig(
        server=_parse_server(raw.get("server"), source),
        rate=_rate(raw),
        duration=duration,
        events=_optional_positive_int(raw, "events"),
        stop_after_clients=_optional_positive_int(raw, "stop_after_clients"),
        seed=_optional_seed(raw),
        columns=_parse_columns(raw.get("columns")),
    )


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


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
    if not _is_int(value) or value < 1:
        raise ValueError(f"'{key}' must be a positive integer")
    return value


def _optional_seed(raw: dict) -> int | None:
    seed = raw.get("seed")
    if seed is not None and not _is_int(seed):
        raise ValueError("'seed' must be an integer")
    return seed


def _parse_server(section, source: Path) -> ServerConfig:
    if section is None:
        return ServerConfig()
    if not isinstance(section, dict):
        raise ValueError("'server' must be a mapping")

    host = section.get("host", DEFAULT_HOST)
    if not isinstance(host, str) or not host:
        raise ValueError("'server.host' must be a non-empty string")

    port = section.get("port")
    if port is not None and (not _is_int(port) or not 1 <= port <= 65535):
        raise ValueError("'server.port' must be an integer from 1 to 65535")

    return ServerConfig(host, port, _port_file(section, source))


def _port_file(section: dict, source: Path) -> Path | None:
    value = section.get("port_file")
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ValueError("'server.port_file' must be a file path")
    path = Path(value)
    return path if path.is_absolute() else source.resolve().parent / path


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
