from dataclasses import dataclass, field
from pathlib import Path

import yaml

COMPRESSIONS = ("snappy", "gzip", "zstd", "none")


@dataclass(frozen=True)
class ColumnConfig:
    name: str
    type: str
    null_rate: float = 0.0
    options: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ParquetConfig:
    path: Path
    rows: int
    batch_size: int
    seed: int | None
    compression: str
    columns: list[ColumnConfig]


def load_config(yaml_path: str) -> ParquetConfig:
    source = Path(yaml_path)
    with source.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    if not isinstance(raw, dict):
        raise ValueError("config must be a YAML mapping")

    output = _require_mapping(raw, "output")

    return ParquetConfig(
        path=_resolve_path(output, source),
        rows=_positive_int(raw, "rows"),
        batch_size=_positive_int(raw, "batch_size", default=10_000),
        seed=_optional_seed(raw),
        compression=_compression(output),
        columns=_parse_columns(raw.get("columns")),
    )


def _require_mapping(raw: dict, key: str) -> dict:
    value = raw.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"'{key}' section is required")
    return value


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _positive_int(raw: dict, key: str, default: int | None = None) -> int:
    value = raw.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"'{key}' must be a positive integer")
    return value


def _optional_seed(raw: dict) -> int | None:
    seed = raw.get("seed")
    if seed is not None and (not isinstance(seed, int) or isinstance(seed, bool)):
        raise ValueError("'seed' must be an integer")
    return seed


def _compression(output: dict) -> str:
    compression = output.get("compression", "snappy")
    if compression not in COMPRESSIONS:
        raise ValueError(f"'output.compression' must be one of: {', '.join(COMPRESSIONS)}")
    return compression


def _resolve_path(output: dict, source: Path) -> Path:
    if not output.get("path"):
        raise ValueError("'output.path' is required")
    path = Path(output["path"])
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
