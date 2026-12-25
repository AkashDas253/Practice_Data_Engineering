from datetime import date, datetime
from pathlib import Path

import pytest
import yaml

from parquet_batch.config import load_config
from parquet_batch.engine import generate_batches

SAMPLE_YAML = Path(__file__).parent / "test_orders_parquet_batch.yaml"


def sample_config() -> dict:
    return yaml.safe_load(SAMPLE_YAML.read_text())


def write_yaml(folder: Path, config: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "custom_parquet_batch.yaml"
    target.write_text(yaml.safe_dump(config))
    return target


def load_changed(tmp_path: Path, **changes):
    config = sample_config()
    config.update(changes)
    return load_config(str(write_yaml(tmp_path, config)))


def all_rows(config, seed: int) -> list[list]:
    return [row for batch in generate_batches(config, seed) for row in batch]


def test_load_config_reads_the_sample():
    config = load_config(str(SAMPLE_YAML))

    assert config.rows == 250
    assert config.batch_size == 100
    assert config.compression == "snappy"
    assert config.seed is None
    assert [column.name for column in config.columns][:2] == ["order_id", "customer_id"]


def test_relative_output_path_resolves_next_to_yaml():
    config = load_config(str(SAMPLE_YAML))

    assert config.path == SAMPLE_YAML.parent / "orders_out.parquet"


def test_compression_defaults_to_snappy(tmp_path):
    config = sample_config()
    del config["output"]["compression"]

    assert load_config(str(write_yaml(tmp_path, config))).compression == "snappy"


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"output": {"path": "x.parquet", "compression": "lz77"}}, "'output.compression'"),
        ({"output": {"compression": "snappy"}}, "'output.path'"),
        ({"rows": 0}, "'rows'"),
        ({"batch_size": -5}, "'batch_size'"),
        ({"seed": "abc"}, "'seed'"),
        ({"columns": []}, "'columns'"),
        ({"columns": [{"name": "id", "type": "sequence"}, {"name": "id", "type": "int"}]}, "duplicate"),
        ({"columns": [{"name": "x", "type": "int", "null_rate": 2}]}, "null_rate"),
    ],
)
def test_invalid_config_is_rejected(tmp_path, change, expected):
    config = sample_config()
    config.update(change)

    with pytest.raises(ValueError, match=expected):
        load_config(str(write_yaml(tmp_path, config)))


def test_missing_config_file_raises():
    with pytest.raises(FileNotFoundError):
        load_config("/nonexistent/orders_parquet_batch.yaml")


def test_engine_produces_native_python_types():
    config = load_config(str(SAMPLE_YAML))

    row = all_rows(config, 1)[0]

    assert row[0] == 1000
    assert isinstance(row[1], int)
    assert row[2] in {"Kolkata", "Delhi", "Mumbai", "Chennai"}
    assert isinstance(row[3], float)
    assert isinstance(row[4], bool)
    assert type(row[5]) is date
    assert type(row[6]) is datetime and row[6].tzinfo is None
    assert row[7] is None or isinstance(row[7], str)


def test_batches_cover_all_rows(tmp_path):
    config = load_changed(tmp_path, rows=250, batch_size=100)

    sizes = [len(batch) for batch in generate_batches(config, 1)]

    assert sizes == [100, 100, 50]


def test_same_seed_gives_same_rows_and_other_seed_differs():
    config = load_config(str(SAMPLE_YAML))

    assert all_rows(config, 42) == all_rows(config, 42)
    assert all_rows(config, 1) != all_rows(config, 2)


def test_null_rate_one_gives_none(tmp_path):
    config = sample_config()
    config["columns"][-1]["null_rate"] = 1.0
    loaded = load_config(str(write_yaml(tmp_path, config)))

    assert all(row[-1] is None for row in all_rows(loaded, 1))


def test_unknown_column_type_fails_before_any_batch(tmp_path):
    config = sample_config()
    config["columns"].append({"name": "bad", "type": "nonsense"})
    loaded = load_config(str(write_yaml(tmp_path, config)))

    with pytest.raises(ValueError, match="unknown type"):
        generate_batches(loaded, 1)


def test_missing_column_option_fails_before_any_batch(tmp_path):
    config = sample_config()
    config["columns"] = [{"name": "age", "type": "int", "min": 1}]
    loaded = load_config(str(write_yaml(tmp_path, config)))

    with pytest.raises(ValueError, match="'max'"):
        generate_batches(loaded, 1)
