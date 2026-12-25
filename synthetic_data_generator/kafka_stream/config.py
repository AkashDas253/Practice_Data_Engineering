import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

TOPIC = re.compile(r"^[A-Za-z0-9._-]{1,249}$")
ACKS = {"0": "0", "1": "1", "all": "all"}
RESERVED_SETTINGS = ("bootstrap.servers", "acks")


@dataclass(frozen=True)
class ColumnConfig:
    name: str
    type: str
    null_rate: float = 0.0
    options: dict = field(default_factory=dict)


@dataclass(frozen=True)
class StreamConfig:
    bootstrap_servers: str
    topic: str
    key_column: str | None
    acks: str
    client_config: dict
    flush_timeout: float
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
    columns = _parse_columns(raw.get("columns"))

    return StreamConfig(
        bootstrap_servers=_bootstrap_servers(output),
        topic=_topic(output),
        key_column=_key_column(output, columns),
        acks=_acks(output),
        client_config=_client_config(output),
        flush_timeout=_flush_timeout(output),
        rate=_rate(raw),
        duration=duration,
        events=events,
        seed=_optional_seed(raw),
        columns=columns,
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


def _bootstrap_servers(output: dict) -> str:
    servers = output.get("bootstrap_servers")
    if not isinstance(servers, str) or not servers.strip():
        raise ValueError("'output.bootstrap_servers' is required, for example localhost:9092")
    return servers.strip()


def _topic(output: dict) -> str:
    topic = output.get("topic")
    if not isinstance(topic, str) or not TOPIC.match(topic) or topic in (".", ".."):
        raise ValueError("'output.topic' must use letters, digits, '.', '_' and '-' only")
    return topic


def _key_column(output: dict, columns: list[ColumnConfig]) -> str | None:
    key = output.get("key_column")
    if key is None:
        return None
    if key not in {column.name for column in columns}:
        raise ValueError(f"'output.key_column' must name one of the columns, got '{key}'")
    return key


def _acks(output: dict) -> str:
    acks = str(output.get("acks", "all"))
    if acks not in ACKS:
        raise ValueError("'output.acks' must be 0, 1 or all")
    return ACKS[acks]


def _client_config(output: dict) -> dict:
    settings = output.get("client_config", {})
    if not isinstance(settings, dict):
        raise ValueError("'output.client_config' must be a mapping of Kafka client settings")
    for name, value in settings.items():
        if not isinstance(name, str) or not name:
            raise ValueError("'output.client_config' keys must be setting names")
        if name in RESERVED_SETTINGS:
            raise ValueError(f"'output.client_config' cannot set '{name}', use the output field instead")
        if not isinstance(value, (str, int, float, bool)):
            raise ValueError(f"'output.client_config.{name}' must be a text, number or boolean")
    return dict(settings)


def _flush_timeout(output: dict) -> float:
    timeout = output.get("flush_timeout", 30)
    if not _is_number(timeout) or timeout <= 0:
        raise ValueError("'output.flush_timeout' must be a positive number of seconds")
    return float(timeout)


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
