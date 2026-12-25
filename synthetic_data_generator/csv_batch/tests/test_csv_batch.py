import csv
import shutil
from pathlib import Path

import pytest
import yaml

from csv_batch.api import run
from csv_batch.cli import main

SAMPLE_YAML = Path(__file__).parent / "test_orders_csv_batch.yaml"


def sample_config() -> dict:
    return yaml.safe_load(SAMPLE_YAML.read_text())


def write_yaml(folder: Path, config: dict, name: str = "custom_csv_batch.yaml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_text(yaml.safe_dump(config))
    return target


def read_rows(path: str) -> list[list[str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.reader(handle))


@pytest.fixture
def sample_yaml(tmp_path) -> Path:
    target = tmp_path / "orders_csv_batch.yaml"
    shutil.copy(SAMPLE_YAML, target)
    return target


def test_run_writes_expected_file(sample_yaml):
    result = run(str(sample_yaml), seed=1)

    assert result["status"] == "success"
    assert result["rows"] == 250
    assert result["error"] is None

    rows = read_rows(result["output"])
    assert rows[0] == [
        "order_id", "customer_id", "city", "amount",
        "is_prepaid", "order_date", "created_at", "tracking_id",
    ]
    assert len(rows) == 251
    assert rows[1][0] == "1000"


def test_relative_output_path_resolves_next_to_yaml(sample_yaml):
    result = run(str(sample_yaml), seed=1)

    assert Path(result["output"]) == sample_yaml.parent / "orders_out.csv"


def test_same_caller_seed_gives_same_output(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first), seed=42)
    second_result = run(str(second), seed=42)

    assert first_result["seed"] == second_result["seed"] == 42
    assert read_rows(first_result["output"]) == read_rows(second_result["output"])


def test_different_seeds_give_different_output(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first), seed=1)
    second_result = run(str(second), seed=2)

    assert read_rows(first_result["output"]) != read_rows(second_result["output"])


def test_random_seed_is_reported_and_reproducible(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first))
    second_result = run(str(second), seed=first_result["seed"])

    assert isinstance(first_result["seed"], int)
    assert read_rows(first_result["output"]) == read_rows(second_result["output"])


def test_yaml_seed_beats_caller_seed(tmp_path):
    config = sample_config()
    config["seed"] = 7
    first = write_yaml(tmp_path / "first", config)
    second = write_yaml(tmp_path / "second", config)

    first_result = run(str(first), seed=1)
    second_result = run(str(second), seed=2)

    assert first_result["seed"] == second_result["seed"] == 7
    assert read_rows(first_result["output"]) == read_rows(second_result["output"])


def test_non_integer_yaml_seed_is_rejected(tmp_path):
    config = sample_config()
    config["seed"] = "abc"
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path))

    assert result["status"] == "error"
    assert "'seed'" in result["error"]


def test_row_count_is_independent_of_batch_size(tmp_path):
    config = sample_config()
    config.update(rows=95, batch_size=10)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["rows"] == 95
    assert len(read_rows(result["output"])) == 96


def test_null_rate_one_gives_empty_values(tmp_path):
    config = sample_config()
    config["columns"][-1]["null_rate"] = 1.0
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert all(row[-1] == "" for row in read_rows(result["output"])[1:])


def test_custom_delimiter_and_no_header(tmp_path):
    config = sample_config()
    config["output"].update(delimiter="|", header=False)
    config["rows"] = 5
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)
    first_line = Path(result["output"]).read_text().splitlines()[0]

    assert result["rows"] == 5
    assert first_line.startswith("1000|")


def test_missing_config_returns_error(tmp_path):
    result = run(str(tmp_path / "missing_csv_batch.yaml"), seed=1)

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
    assert not (tmp_path / "orders_out.csv").exists()


def test_missing_column_option_returns_error(tmp_path):
    config = sample_config()
    config["columns"] = [{"name": "age", "type": "int", "min": 1}]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "'max'" in result["error"]


def test_duplicate_column_names_are_rejected(tmp_path):
    config = sample_config()
    config["columns"] = [
        {"name": "id", "type": "sequence"},
        {"name": "id", "type": "sequence"},
    ]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "duplicate" in result["error"]


def test_cli_passes_seed_and_returns_exit_codes(sample_yaml, tmp_path, capsys):
    assert main(["--config", str(sample_yaml), "--seed", "9"]) == 0
    output = capsys.readouterr().out
    assert '"status": "success"' in output
    assert '"seed": 9' in output

    assert main(["--config", str(tmp_path / "missing_csv_batch.yaml")]) == 1
