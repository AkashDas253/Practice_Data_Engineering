import json
import os
from typing import Iterable

from .config import JsonConfig


def write_json(config: JsonConfig, batches: Iterable[list[dict]]) -> int:
    config.path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = config.path.with_name(config.path.name + ".tmp")
    rows_written = 0

    try:
        with temp_path.open("w", encoding="utf-8") as handle:
            if config.format == "array":
                rows_written = _write_array(handle, batches)
            else:
                rows_written = _write_ndjson(handle, batches)
        os.replace(temp_path, config.path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise

    return rows_written


def _write_array(handle, batches: Iterable[list[dict]]) -> int:
    rows_written = 0
    handle.write("[")
    for batch in batches:
        for record in batch:
            handle.write(",\n" if rows_written else "\n")
            handle.write(_dump(record))
            rows_written += 1
    handle.write("\n]\n")
    return rows_written


def _write_ndjson(handle, batches: Iterable[list[dict]]) -> int:
    rows_written = 0
    for batch in batches:
        for record in batch:
            handle.write(_dump(record) + "\n")
            rows_written += 1
    return rows_written


def _dump(record: dict) -> str:
    return json.dumps(record, separators=(",", ":"))
