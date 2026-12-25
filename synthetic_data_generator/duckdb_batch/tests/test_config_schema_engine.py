from datetime import date, datetime
from pathlib import Path

import pytest
import yaml

from duckdb_batch.config import load_config
from duckdb_batch.engine import generate_batches
from duckdb_batch.schema import build_create_table, build_insert

SAMPLE_YAML = Path(__file__).parent / "test_orders_duckdb_batch.yaml"


def sample_config() -> dict:
    return yaml.safe_load(SAMPLE_YAML.read_text())


def write_yaml(folder: Path, config: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "custom_duckdb_batch.yaml"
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

    assert config.table == "orders"
    assert config.if_exists == "fail"
    assert config.rows == 250
    assert config.batch_size == 100
    assert config.seed is None
    assert config.path == SAMPLE_YAML.parent / "shop.duckdb"


def test_if_exists_defaults_to_fail(tmp_path):
    config = sample_config()
    del config["output"]["if_exists"]

    assert load_config(str(write_yaml(tmp_path, config))).if_exists == "fail"


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"output": {"path": "x.duckdb", "table": "t", "if_exists": "merge"}}, "'output.if_exists'"),
        ({"output": {"table": "t"}}, "'output.path'"),
        ({"output": {"path": "x.duckdb"}}, "'output.table'"),
        ({"output": {"path": "x.duckdb", "table": "drop table;--"}}, "'output.table'"),
        ({"output": {"path": "x.duckdb", "table": "1abc"}}, "'output.table'"),
        ({"rows": 0}, "'rows'"),
        ({"batch_size": 0}, "'batch_size'"),
        ({"seed": "abc"}, "'seed'"),
        ({"columns": []}, "'columns'"),
        ({"columns": [{"name": "id", "type": "sequence"}, {"name": "ID", "type": "int"}]}, "duplicate"),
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
        load_config("/nonexistent/orders_duckdb_batch.yaml")


def test_create_table_statement_for_the_sample():
    config = load_config(str(SAMPLE_YAML))

    assert build_create_table(config) == (
        'CREATE TABLE "orders" ("order_id" BIGINT, "customer_id" BIGINT, "city" VARCHAR, '
        '"amount" DOUBLE, "is_prepaid" BOOLEAN, "order_date" DATE, "created_at" TIMESTAMP, '
        '"tracking_id" VARCHAR)'
    )


@pytest.mark.parametrize(
    "if_exists, prefix",
    [
        ("fail", "CREATE TABLE "),
        ("replace", "CREATE OR REPLACE TABLE "),
        ("append", "CREATE TABLE IF NOT EXISTS "),
    ],
)
def test_if_exists_picks_the_create_statement(tmp_path, if_exists, prefix):
    config = sample_config()
    config["output"]["if_exists"] = if_exists
    loaded = load_config(str(write_yaml(tmp_path, config)))

    assert build_create_table(loaded).startswith(prefix)


def test_insert_statement_has_one_placeholder_per_column():
    config = load_config(str(SAMPLE_YAML))

    sql = build_insert(config)

    assert sql.startswith('INSERT INTO "orders" ("order_id", "customer_id"')
    assert sql.endswith("VALUES (?, ?, ?, ?, ?, ?, ?, ?)")


def test_awkward_names_are_quoted(tmp_path):
    config = sample_config()
    config["columns"] = [
        {"name": "order", "type": "sequence"},
        {"name": 'say "hi"', "type": "int", "min": 1, "max": 3},
    ]
    loaded = load_config(str(write_yaml(tmp_path, config)))

    assert build_create_table(loaded) == 'CREATE TABLE "orders" ("order" BIGINT, "say ""hi""" BIGINT)'


@pytest.mark.parametrize(
    "column, declared",
    [
        ({"name": "a", "type": "sequence", "start": 1}, "BIGINT"),
        ({"name": "a", "type": "sequence", "start": 0.5, "step": 0.5}, "DOUBLE"),
        ({"name": "a", "type": "category", "values": [1, 2, 3]}, "BIGINT"),
        ({"name": "a", "type": "category", "values": [1, 2.5]}, "DOUBLE"),
        ({"name": "a", "type": "category", "values": [True, False]}, "BOOLEAN"),
        ({"name": "a", "type": "category", "values": ["x", "y"]}, "VARCHAR"),
    ],
)
def test_declared_types_follow_the_column_options(tmp_path, column, declared):
    config = sample_config()
    config["columns"] = [column]
    loaded = load_config(str(write_yaml(tmp_path, config)))

    assert build_create_table(loaded) == f'CREATE TABLE "orders" ("a" {declared})'


def test_mixed_category_values_raise_when_building_sql(tmp_path):
    config = sample_config()
    config["columns"] = [{"name": "mixed", "type": "category", "values": ["a", 1]}]
    loaded = load_config(str(write_yaml(tmp_path, config)))

    with pytest.raises(ValueError, match="category values"):
        build_create_table(loaded)


def test_unknown_column_type_raises_when_building_sql(tmp_path):
    config = sample_config()
    config["columns"].append({"name": "bad", "type": "nonsense"})
    loaded = load_config(str(write_yaml(tmp_path, config)))

    with pytest.raises(ValueError, match="unknown type"):
        build_create_table(loaded)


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

    assert [len(batch) for batch in generate_batches(config, 1)] == [100, 100, 50]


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
