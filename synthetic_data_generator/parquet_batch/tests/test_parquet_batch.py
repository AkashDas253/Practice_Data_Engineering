import shutil
from pathlib import Path

import pytest
import yaml

pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")

from parquet_batch.api import run
from parquet_batch.cli import main
from parquet_batch.config import ColumnConfig
from parquet_batch.schema import build_schema

SAMPLE_YAML = Path(__file__).parent / "test_orders_parquet_batch.yaml"


def sample_config() -> dict:
    return yaml.safe_load(SAMPLE_YAML.read_text())


def write_yaml(folder: Path, config: dict, name: str = "custom_parquet_batch.yaml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_text(yaml.safe_dump(config))
    return target


@pytest.fixture
def sample_yaml(tmp_path) -> Path:
    target = tmp_path / "orders_parquet_batch.yaml"
    shutil.copy(SAMPLE_YAML, target)
    return target


def test_run_writes_a_typed_parquet_file(sample_yaml):
    result = run(str(sample_yaml), seed=1)

    assert result["status"] == "success"
    assert result["rows"] == 250
    assert result["error"] is None

    table = pq.read_table(result["output"])
    assert table.num_rows == 250
    assert table.column_names == [
        "order_id", "customer_id", "city", "amount",
        "is_prepaid", "order_date", "created_at", "tracking_id",
    ]
    types = {field.name: field.type for field in table.schema}
    assert types["order_id"] == pa.int64()
    assert types["customer_id"] == pa.int64()
    assert types["city"] == pa.string()
    assert types["amount"] == pa.float64()
    assert types["is_prepaid"] == pa.bool_()
    assert types["order_date"] == pa.date32()
    assert types["created_at"] == pa.timestamp("us")
    assert types["tracking_id"] == pa.string()
    assert table["order_id"][0].as_py() == 1000


def test_row_groups_follow_batch_size(sample_yaml):
    result = run(str(sample_yaml), seed=1)

    metadata = pq.ParquetFile(result["output"]).metadata

    assert metadata.num_row_groups == 3


@pytest.mark.parametrize(
    "compression, codec",
    [("snappy", "SNAPPY"), ("gzip", "GZIP"), ("none", "UNCOMPRESSED")],
)
def test_compression_is_applied(tmp_path, compression, codec):
    config = sample_config()
    config["output"]["compression"] = compression
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)
    metadata = pq.ParquetFile(result["output"]).metadata

    assert metadata.row_group(0).column(0).compression == codec


def test_nulls_are_written_as_parquet_nulls(tmp_path):
    config = sample_config()
    config["columns"][-1]["null_rate"] = 1.0
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert pq.read_table(result["output"])["tracking_id"].null_count == 250


def test_relative_output_path_resolves_next_to_yaml(sample_yaml):
    result = run(str(sample_yaml), seed=1)

    assert Path(result["output"]) == sample_yaml.parent / "orders_out.parquet"


def test_no_temp_file_is_left_behind(sample_yaml):
    run(str(sample_yaml), seed=1)

    assert list(sample_yaml.parent.glob("*.tmp")) == []


def test_same_caller_seed_gives_same_table(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first), seed=42)
    second_result = run(str(second), seed=42)

    assert first_result["seed"] == second_result["seed"] == 42
    assert pq.read_table(first_result["output"]).equals(pq.read_table(second_result["output"]))


def test_different_seeds_give_different_tables(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first), seed=1)
    second_result = run(str(second), seed=2)

    assert not pq.read_table(first_result["output"]).equals(pq.read_table(second_result["output"]))


def test_random_seed_is_reported_and_reproducible(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first))
    second_result = run(str(second), seed=first_result["seed"])

    assert isinstance(first_result["seed"], int)
    assert pq.read_table(first_result["output"]).equals(pq.read_table(second_result["output"]))


def test_yaml_seed_beats_caller_seed(tmp_path):
    config = sample_config()
    config["seed"] = 7
    first = write_yaml(tmp_path / "first", config)
    second = write_yaml(tmp_path / "second", config)

    first_result = run(str(first), seed=1)
    second_result = run(str(second), seed=2)

    assert first_result["seed"] == second_result["seed"] == 7
    assert pq.read_table(first_result["output"]).equals(pq.read_table(second_result["output"]))


def test_missing_config_returns_error(tmp_path):
    result = run(str(tmp_path / "missing_parquet_batch.yaml"), seed=1)

    assert result["status"] == "error"
    assert "FileNotFoundError" in result["error"]
    assert result["seed"] == 1


def test_unknown_column_type_returns_error_and_writes_nothing(tmp_path):
    config = sample_config()
    config["columns"].append({"name": "bad", "type": "nonsense"})
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "unknown type" in result["error"]
    assert list(tmp_path.glob("*.parquet*")) == []


def test_mixed_category_values_return_error_and_write_nothing(tmp_path):
    config = sample_config()
    config["columns"] = [{"name": "mixed", "type": "category", "values": ["a", 1]}]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "category values" in result["error"]
    assert list(tmp_path.glob("*.parquet*")) == []


@pytest.mark.parametrize(
    "column, expected",
    [
        ({"name": "a", "type": "sequence", "start": 1}, pa.int64()),
        ({"name": "a", "type": "sequence", "start": 0.5, "step": 0.5}, pa.float64()),
        ({"name": "a", "type": "category", "values": [1, 2, 3]}, pa.int64()),
        ({"name": "a", "type": "category", "values": [1, 2.5]}, pa.float64()),
        ({"name": "a", "type": "category", "values": [True, False]}, pa.bool_()),
        ({"name": "a", "type": "category", "values": ["x", "y"]}, pa.string()),
    ],
)
def test_schema_types_follow_the_column_options(column, expected):
    options = {key: value for key, value in column.items() if key not in ("name", "type")}

    schema = build_schema([ColumnConfig(column["name"], column["type"], 0.0, options)])

    assert schema.field("a").type == expected


def test_cli_passes_seed_and_returns_exit_codes(sample_yaml, tmp_path, capsys):
    assert main(["--config", str(sample_yaml), "--seed", "9"]) == 0
    output = capsys.readouterr().out
    assert '"status": "success"' in output
    assert '"seed": 9' in output

    assert main(["--config", str(tmp_path / "missing_parquet_batch.yaml")]) == 1
