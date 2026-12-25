import json
import shutil
from pathlib import Path

import pytest
import yaml

from json_batch.api import run
from json_batch.cli import main

SAMPLE_YAML = Path(__file__).parent / "test_orders_json_batch.yaml"


def sample_config() -> dict:
    return yaml.safe_load(SAMPLE_YAML.read_text())


def write_yaml(folder: Path, config: dict, name: str = "custom_json_batch.yaml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_text(yaml.safe_dump(config))
    return target


def read_records(path: str) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_lines(path: str) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def sample_yaml(tmp_path) -> Path:
    target = tmp_path / "orders_json_batch.yaml"
    shutil.copy(SAMPLE_YAML, target)
    return target


def test_array_format_is_one_valid_json_array(sample_yaml):
    result = run(str(sample_yaml), seed=1)

    assert result["status"] == "success"
    assert result["rows"] == 250
    assert result["error"] is None
    records = read_records(result["output"])
    assert len(records) == 250
    assert list(records[0]) == [
        "order_id", "customer_id", "city", "amount",
        "is_prepaid", "order_date", "created_at", "tracking_id",
    ]
    assert [record["order_id"] for record in records[:3]] == [1000, 1001, 1002]


def test_values_have_json_types(sample_yaml):
    result = run(str(sample_yaml), seed=1)

    record = read_records(result["output"])[0]

    assert isinstance(record["customer_id"], int)
    assert record["city"] in {"Kolkata", "Delhi", "Mumbai", "Chennai"}
    assert isinstance(record["amount"], float)
    assert isinstance(record["is_prepaid"], bool)
    assert len(record["order_date"]) == 10
    assert len(record["created_at"]) == 19


def test_ndjson_format_is_one_record_per_line(tmp_path):
    config = sample_config()
    config["output"]["format"] = "ndjson"
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)
    text = Path(result["output"]).read_text()

    assert result["rows"] == 250
    assert not text.startswith("[")
    assert len(read_lines(result["output"])) == 250


def test_array_and_ndjson_hold_the_same_records(tmp_path):
    array_config = sample_config()
    ndjson_config = sample_config()
    ndjson_config["output"]["format"] = "ndjson"
    array_path = write_yaml(tmp_path / "array", array_config)
    ndjson_path = write_yaml(tmp_path / "ndjson", ndjson_config)

    array_result = run(str(array_path), seed=5)
    ndjson_result = run(str(ndjson_path), seed=5)

    assert read_records(array_result["output"]) == read_lines(ndjson_result["output"])


def test_format_defaults_to_array(tmp_path):
    config = sample_config()
    del config["output"]["format"]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert isinstance(read_records(result["output"]), list)


def test_relative_output_path_resolves_next_to_yaml(sample_yaml):
    result = run(str(sample_yaml), seed=1)

    assert Path(result["output"]) == sample_yaml.parent / "orders_out.json"


def test_no_temp_file_is_left_behind(sample_yaml):
    run(str(sample_yaml), seed=1)

    assert list(sample_yaml.parent.glob("*.tmp")) == []


def test_same_caller_seed_gives_same_output(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first), seed=42)
    second_result = run(str(second), seed=42)

    assert first_result["seed"] == second_result["seed"] == 42
    assert Path(first_result["output"]).read_text() == Path(second_result["output"]).read_text()


def test_different_seeds_give_different_output(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first), seed=1)
    second_result = run(str(second), seed=2)

    assert read_records(first_result["output"]) != read_records(second_result["output"])


def test_random_seed_is_reported_and_reproducible(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first))
    second_result = run(str(second), seed=first_result["seed"])

    assert isinstance(first_result["seed"], int)
    assert read_records(first_result["output"]) == read_records(second_result["output"])


def test_yaml_seed_beats_caller_seed(tmp_path):
    config = sample_config()
    config["seed"] = 7
    first = write_yaml(tmp_path / "first", config)
    second = write_yaml(tmp_path / "second", config)

    first_result = run(str(first), seed=1)
    second_result = run(str(second), seed=2)

    assert first_result["seed"] == second_result["seed"] == 7
    assert read_records(first_result["output"]) == read_records(second_result["output"])


def test_row_count_is_independent_of_batch_size(tmp_path):
    config = sample_config()
    config.update(rows=95, batch_size=10)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["rows"] == 95
    assert len(read_records(result["output"])) == 95


def test_single_row_array_is_valid(tmp_path):
    config = sample_config()
    config.update(rows=1)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert len(read_records(result["output"])) == 1


def test_null_rate_one_gives_json_null(tmp_path):
    config = sample_config()
    config["columns"][-1]["null_rate"] = 1.0
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert all(record["tracking_id"] is None for record in read_records(result["output"]))


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"output": {"path": "x.json", "format": "xml"}}, "'output.format'"),
        ({"output": {"format": "array"}}, "'output.path'"),
        ({"rows": 0}, "'rows'"),
        ({"batch_size": 0}, "'batch_size'"),
        ({"seed": "abc"}, "'seed'"),
        ({"columns": []}, "'columns'"),
        ({"columns": [{"name": "id", "type": "sequence"}, {"name": "id", "type": "int"}]}, "duplicate"),
        ({"columns": [{"name": "x", "type": "int", "null_rate": 2}]}, "null_rate"),
    ],
)
def test_invalid_config_is_rejected(tmp_path, change, expected):
    config = sample_config()
    config.update(change)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert expected in result["error"]


def test_missing_config_returns_error(tmp_path):
    result = run(str(tmp_path / "missing_json_batch.yaml"), seed=1)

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
    assert list(tmp_path.glob("*.json*")) == []


def test_missing_column_option_returns_error(tmp_path):
    config = sample_config()
    config["columns"] = [{"name": "age", "type": "int", "min": 1}]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "'max'" in result["error"]


def test_cli_passes_seed_and_returns_exit_codes(sample_yaml, tmp_path, capsys):
    assert main(["--config", str(sample_yaml), "--seed", "9"]) == 0
    output = capsys.readouterr().out
    assert '"status": "success"' in output
    assert '"seed": 9' in output

    assert main(["--config", str(tmp_path / "missing_json_batch.yaml")]) == 1
