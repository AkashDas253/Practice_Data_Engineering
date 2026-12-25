from pathlib import Path

import yaml

COLUMNS = [
    {"name": "id", "type": "sequence"},
    {"name": "amount", "type": "float", "min": 1, "max": 100},
    {"name": "city", "type": "category", "values": ["Kolkata", "Delhi", "Mumbai"]},
]


def batch_config(output: dict, rows: int = 20) -> dict:
    return {"output": output, "rows": rows, "columns": COLUMNS}


def stream_config(output: dict, events: int = 10) -> dict:
    return {"output": output, "rate": 0, "events": events, "columns": COLUMNS}


def real_configs() -> dict[str, dict]:
    return {
        "orders_csv_batch.yaml": batch_config({"path": "orders.csv"}),
        "orders_json_batch.yaml": batch_config({"path": "orders.json"}),
        "orders_sqlite_batch.yaml": batch_config({"path": "shop.db", "table": "orders"}),
        "clicks_json_stream.yaml": stream_config({"type": "file", "path": "clicks.ndjson"}),
        "clicks_file_stream.yaml": stream_config({"directory": "clicks_files", "format": "csv"}),
    }


def write_configs(folder: Path, configs: dict[str, dict]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, config in configs.items():
        (folder / name).write_text(yaml.safe_dump(config))
    return folder
