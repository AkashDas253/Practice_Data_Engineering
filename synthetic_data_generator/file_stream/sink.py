import csv
import json
import os
from pathlib import Path

from .config import StreamConfig

EXTENSIONS = {"csv": "csv", "ndjson": "ndjson"}


def next_part_number(config: StreamConfig) -> int:
    extension = EXTENSIONS[config.format]
    numbers = []
    for path in config.directory.glob(f"part_*.{extension}"):
        suffix = path.stem.split("_", 1)[1]
        if suffix.isdigit():
            numbers.append(int(suffix))
    return max(numbers, default=0) + 1


def write_part(config: StreamConfig, number: int, rows: list[list]) -> Path:
    config.directory.mkdir(parents=True, exist_ok=True)
    final_path = config.directory / f"part_{number:06d}.{EXTENSIONS[config.format]}"
    temp_path = config.directory / f".{final_path.name}.tmp"

    try:
        with temp_path.open("w", newline="", encoding="utf-8") as handle:
            if config.format == "csv":
                _write_csv(handle, config, rows)
            else:
                _write_ndjson(handle, config, rows)
        os.replace(temp_path, final_path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise

    return final_path


def _write_csv(handle, config: StreamConfig, rows: list[list]) -> None:
    writer = csv.writer(handle, delimiter=config.delimiter)
    if config.header:
        writer.writerow([column.name for column in config.columns])
    writer.writerows(rows)


def _write_ndjson(handle, config: StreamConfig, rows: list[list]) -> None:
    names = [column.name for column in config.columns]
    for row in rows:
        handle.write(json.dumps(dict(zip(names, row)), separators=(",", ":")) + "\n")
