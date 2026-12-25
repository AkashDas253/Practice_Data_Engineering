import shutil
from pathlib import Path

import pytest
import yaml

duckdb = pytest.importorskip("duckdb")

from duckdb_batch.api import run
from duckdb_batch.cli import main

SAMPLE_YAML = Path(__file__).parent / "test_orders_duckdb_batch.yaml"


def sample_config() -> dict:
    return yaml.safe_load(SAMPLE_YAML.read_text())


def write_yaml(folder: Path, config: dict, name: str = "custom_duckdb_batch.yaml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_text(yaml.safe_dump(config))
    return target


def query(path: str, sql: str) -> list[tuple]:
    connection = duckdb.connect(path, read_only=True)
    try:
        return connection.execute(sql).fetchall()
    finally:
        connection.close()


def all_rows(path: str, table: str = "orders") -> list[tuple]:
    return query(path, f'SELECT * FROM "{table}" ORDER BY order_id')


@pytest.fixture
def sample_yaml(tmp_path) -> Path:
    target = tmp_path / "orders_duckdb_batch.yaml"
    shutil.copy(SAMPLE_YAML, target)
    return target


def test_run_creates_the_table_with_declared_types(sample_yaml):
    result = run(str(sample_yaml), seed=1)

    assert result["status"] == "success"
    assert result["rows"] == 250
    assert result["table"] == "orders"
    assert result["error"] is None
    columns = query(
        result["output"],
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_name = 'orders' ORDER BY ordinal_position",
    )
    assert columns == [
        ("order_id", "BIGINT"),
        ("customer_id", "BIGINT"),
        ("city", "VARCHAR"),
        ("amount", "DOUBLE"),
        ("is_prepaid", "BOOLEAN"),
        ("order_date", "DATE"),
        ("created_at", "TIMESTAMP"),
        ("tracking_id", "VARCHAR"),
    ]


def test_rows_are_stored_with_native_values(sample_yaml):
    result = run(str(sample_yaml), seed=1)

    rows = all_rows(result["output"])

    assert len(rows) == 250
    assert [row[0] for row in rows[:3]] == [1000, 1001, 1002]
    assert all(row[2] in {"Kolkata", "Delhi", "Mumbai", "Chennai"} for row in rows)
    assert all(isinstance(row[4], bool) for row in rows)
    assert all(row[5].year in (2024, 2025) for row in rows)
    assert all(row[6].year in (2024, 2025) for row in rows)


def test_row_count_is_independent_of_batch_size(tmp_path):
    config = sample_config()
    config.update(rows=95, batch_size=10)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["rows"] == 95
    assert query(result["output"], "SELECT count(*) FROM orders") == [(95,)]


def test_relative_path_resolves_next_to_yaml(sample_yaml):
    result = run(str(sample_yaml), seed=1)

    assert Path(result["output"]) == sample_yaml.parent / "shop.duckdb"


def test_fail_is_the_default_when_the_table_exists(tmp_path):
    config = sample_config()
    del config["output"]["if_exists"]
    config_path = write_yaml(tmp_path, config)

    run(str(config_path), seed=1)
    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "already exists" in result["error"]
    assert query(result["output"], "SELECT count(*) FROM orders") == [(250,)]


def test_replace_recreates_the_table(tmp_path):
    config = sample_config()
    config["output"]["if_exists"] = "replace"
    config["rows"] = 40
    config_path = write_yaml(tmp_path, config)

    run(str(config_path), seed=1)
    result = run(str(config_path), seed=2)

    assert result["status"] == "success"
    assert query(result["output"], "SELECT count(*) FROM orders") == [(40,)]


def test_append_adds_rows_to_the_existing_table(tmp_path):
    config = sample_config()
    config["output"]["if_exists"] = "append"
    config["rows"] = 40
    config_path = write_yaml(tmp_path, config)

    run(str(config_path), seed=1)
    result = run(str(config_path), seed=2)

    assert result["status"] == "success"
    assert query(result["output"], "SELECT count(*) FROM orders") == [(80,)]


def test_append_creates_the_table_when_missing(tmp_path):
    config = sample_config()
    config["output"]["if_exists"] = "append"
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["rows"] == 250
    assert query(result["output"], "SELECT count(*) FROM orders") == [(250,)]


def test_other_tables_in_the_database_are_left_alone(tmp_path):
    config = sample_config()
    config["output"]["if_exists"] = "replace"
    config_path = write_yaml(tmp_path, config)
    connection = duckdb.connect(str(tmp_path / "shop.duckdb"))
    connection.execute("CREATE TABLE keep_me (id INTEGER)")
    connection.execute("INSERT INTO keep_me VALUES (1)")
    connection.close()

    result = run(str(config_path), seed=1)

    assert result["status"] == "success"
    assert query(result["output"], "SELECT * FROM keep_me") == [(1,)]


def test_failed_replace_keeps_the_old_data(tmp_path):
    config = sample_config()
    config["output"]["if_exists"] = "replace"
    config["rows"] = 40
    config_path = write_yaml(tmp_path, config)
    run(str(config_path), seed=1)

    config["columns"][0] = {"name": "order_id", "type": "sequence", "start": 2**70}
    write_yaml(tmp_path, config)
    result = run(str(config_path), seed=1)

    database = str(tmp_path / "shop.duckdb")
    assert result["status"] == "error"
    assert query(database, "SELECT count(*), min(order_id) FROM orders") == [(40, 1000)]


def test_failed_run_does_not_leave_a_new_database_file(tmp_path):
    config = sample_config()
    config["columns"][0] = {"name": "order_id", "type": "sequence", "start": 2**70}
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert list(tmp_path.glob("shop.duckdb*")) == []


def test_unknown_column_type_returns_error_and_writes_nothing(tmp_path):
    config = sample_config()
    config["columns"].append({"name": "bad", "type": "nonsense"})
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "unknown type" in result["error"]
    assert list(tmp_path.glob("shop.duckdb*")) == []


def test_nulls_are_stored_as_sql_null(tmp_path):
    config = sample_config()
    config["columns"][-1]["null_rate"] = 1.0
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert query(result["output"], "SELECT count(*) FROM orders WHERE tracking_id IS NULL") == [(250,)]


def test_same_caller_seed_gives_same_rows(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first), seed=42)
    second_result = run(str(second), seed=42)

    assert first_result["seed"] == second_result["seed"] == 42
    assert all_rows(first_result["output"]) == all_rows(second_result["output"])


def test_random_seed_is_reported_and_reproducible(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first))
    second_result = run(str(second), seed=first_result["seed"])

    assert isinstance(first_result["seed"], int)
    assert all_rows(first_result["output"]) == all_rows(second_result["output"])


def test_yaml_seed_beats_caller_seed(tmp_path):
    config = sample_config()
    config["seed"] = 7
    first = write_yaml(tmp_path / "first", config)
    second = write_yaml(tmp_path / "second", config)

    first_result = run(str(first), seed=1)
    second_result = run(str(second), seed=2)

    assert first_result["seed"] == second_result["seed"] == 7
    assert all_rows(first_result["output"]) == all_rows(second_result["output"])


def test_missing_config_returns_error(tmp_path):
    result = run(str(tmp_path / "missing_duckdb_batch.yaml"), seed=1)

    assert result["status"] == "error"
    assert "FileNotFoundError" in result["error"]
    assert result["seed"] == 1


def test_cli_passes_seed_and_returns_exit_codes(sample_yaml, tmp_path, capsys):
    assert main(["--config", str(sample_yaml), "--seed", "9"]) == 0
    output = capsys.readouterr().out
    assert '"status": "success"' in output
    assert '"seed": 9' in output

    assert main(["--config", str(tmp_path / "missing_duckdb_batch.yaml")]) == 1
