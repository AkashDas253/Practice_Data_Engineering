from pathlib import Path

import pytest

from coordinator.registry import REGISTRY
from coordinator.scanner import find_configs, match_datatype


def test_find_configs_returns_sorted_yaml_files_only(tmp_path):
    for name in ["b_csv_batch.yaml", "a_json_batch.yml", "notes.txt", "c_csv_batch.yaml", ".hidden_csv_batch.yaml"]:
        (tmp_path / name).write_text("x: 1")
    (tmp_path / "folder_csv_batch.yaml").mkdir()

    found = find_configs(str(tmp_path))

    assert [path.name for path in found] == ["a_json_batch.yml", "b_csv_batch.yaml", "c_csv_batch.yaml"]


def test_find_configs_on_an_empty_folder_returns_nothing(tmp_path):
    assert find_configs(str(tmp_path)) == []


def test_find_configs_rejects_a_missing_folder(tmp_path):
    with pytest.raises(NotADirectoryError):
        find_configs(str(tmp_path / "missing"))


def test_find_configs_rejects_a_file(tmp_path):
    file = tmp_path / "a_csv_batch.yaml"
    file.write_text("x: 1")

    with pytest.raises(NotADirectoryError):
        find_configs(str(file))


@pytest.mark.parametrize(
    "name, expected",
    [
        ("orders_csv_batch.yaml", "csv_batch"),
        ("orders_json_batch.yml", "json_batch"),
        ("clicks_json_stream.yaml", "json_stream"),
        ("clicks_kafka_stream.yaml", "kafka_stream"),
        ("clicks_parquet_stream.yaml", "parquet_stream"),
        ("my_big_orders_sqlite_batch.yaml", "sqlite_batch"),
        ("events_file_stream.yaml", "file_stream"),
        ("orders_duckdb_batch.yaml", "duckdb_batch"),
    ],
)
def test_match_datatype_uses_the_name_suffix(name, expected):
    assert match_datatype(Path(name), REGISTRY) == expected


@pytest.mark.parametrize(
    "name",
    [
        "orders.yaml",
        "orders_csv.yaml",
        "orders_orc_batch.yaml",
        "csv_batch.yaml",
        "orderscsv_batch.yaml",
        "csv_batch_orders.yaml",
    ],
)
def test_match_datatype_returns_none_when_nothing_fits(name):
    assert match_datatype(Path(name), REGISTRY) is None


def test_match_datatype_prefers_the_longest_type():
    registry = {"batch": "a.api", "csv_batch": "b.api"}

    assert match_datatype(Path("orders_csv_batch.yaml"), registry) == "csv_batch"
    assert match_datatype(Path("orders_batch.yaml"), registry) == "batch"
