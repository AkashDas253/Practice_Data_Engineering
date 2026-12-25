from pathlib import Path

import pytest
import yaml

pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")

from parquet_stream.api import run
from parquet_stream.cli import main

SAMPLE_YAML = Path(__file__).parent / "test_clicks_parquet_stream.yaml"


def sample_config() -> dict:
    return yaml.safe_load(SAMPLE_YAML.read_text())


def write_yaml(folder: Path, config: dict, name: str = "custom_parquet_stream.yaml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_text(yaml.safe_dump(config))
    return target


def part_files(directory: str) -> list[Path]:
    return sorted(Path(directory).glob("part_*.parquet"))


def read_all(directory: str):
    return pa.concat_tables([pq.read_table(path) for path in part_files(directory)])


def without_time(table):
    names = [name for name in table.column_names if name != "event_time"]
    return table.select(names)


def test_run_writes_numbered_part_files(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)

    assert result["status"] == "success"
    assert result["rows"] == 50
    assert result["files"] == 3
    assert result["error"] is None
    files = part_files(result["output"])
    assert [path.name for path in files] == [
        "part_000001.parquet", "part_000002.parquet", "part_000003.parquet",
    ]
    assert [pq.read_table(path).num_rows for path in files] == [20, 20, 10]


def test_rows_are_typed_and_in_order(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)
    table = read_all(result["output"])

    assert table["event_id"].to_pylist() == list(range(1, 51))
    types = {field.name: field.type for field in table.schema}
    assert types["event_id"] == pa.int64()
    assert types["event_time"] == pa.timestamp("us", tz="UTC")
    assert types["page"] == pa.string()
    assert types["duration_ms"] == pa.float64()
    assert types["is_new_session"] == pa.bool_()


def test_relative_directory_resolves_next_to_yaml(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)

    assert Path(result["output"]) == tmp_path / "clicks_out"


def test_second_run_continues_the_numbering(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    run(str(config_path), seed=1)
    result = run(str(config_path), seed=2)

    names = [path.name for path in part_files(result["output"])]
    assert len(names) == 6
    assert names[-1] == "part_000006.parquet"


def test_no_temp_files_are_left_behind(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)

    assert list(Path(result["output"]).glob(".*")) == []
    assert list(Path(result["output"]).glob("*.tmp")) == []


def test_events_limit_stops_before_duration(tmp_path):
    config = sample_config()
    config.update(events=5, duration=100, rows_per_file=10)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["rows"] == 5
    assert result["files"] == 1


def test_duration_alone_stops_the_stream(tmp_path):
    config = sample_config()
    del config["events"]
    config["duration"] = 0.05
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "success"
    assert result["rows"] > 0
    assert result["rows"] == read_all(result["output"]).num_rows
    assert result["seconds"] < 5


def test_rate_slows_the_stream(tmp_path):
    config = sample_config()
    config.update(rate=100, events=20, rows_per_file=10)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["rows"] == 20
    assert result["seconds"] >= 0.15


def test_event_time_is_stamped_at_emission(tmp_path):
    config = sample_config()
    config.update(rate=10, events=3, rows_per_file=1)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)
    microseconds = [pq.read_table(path)["event_time"][0].value for path in part_files(result["output"])]

    assert len(microseconds) == 3
    assert microseconds[0] < microseconds[1] < microseconds[2]
    assert microseconds[2] - microseconds[0] >= 150_000


@pytest.mark.parametrize(
    "compression, codec",
    [("snappy", "SNAPPY"), ("gzip", "GZIP"), ("none", "UNCOMPRESSED")],
)
def test_compression_is_applied(tmp_path, compression, codec):
    config = sample_config()
    config["output"]["compression"] = compression
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)
    metadata = pq.ParquetFile(part_files(result["output"])[0]).metadata

    assert metadata.row_group(0).column(0).compression == codec


def test_nulls_are_written_as_parquet_nulls(tmp_path):
    config = sample_config()
    config["columns"][-1]["null_rate"] = 1.0
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert read_all(result["output"])["session_id"].null_count == 50


def test_same_caller_seed_gives_same_data_apart_from_event_time(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first), seed=42)
    second_result = run(str(second), seed=42)

    assert first_result["seed"] == second_result["seed"] == 42
    assert without_time(read_all(first_result["output"])).equals(
        without_time(read_all(second_result["output"]))
    )


def test_random_seed_is_reported_and_reproducible(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first))
    second_result = run(str(second), seed=first_result["seed"])

    assert isinstance(first_result["seed"], int)
    assert without_time(read_all(first_result["output"])).equals(
        without_time(read_all(second_result["output"]))
    )


def test_yaml_seed_beats_caller_seed(tmp_path):
    config = sample_config()
    config["seed"] = 7
    first = write_yaml(tmp_path / "first", config)
    second = write_yaml(tmp_path / "second", config)

    first_result = run(str(first), seed=1)
    second_result = run(str(second), seed=2)

    assert first_result["seed"] == second_result["seed"] == 7
    assert without_time(read_all(first_result["output"])).equals(
        without_time(read_all(second_result["output"]))
    )


def test_missing_config_returns_error(tmp_path):
    result = run(str(tmp_path / "missing_parquet_stream.yaml"), seed=1)

    assert result["status"] == "error"
    assert "FileNotFoundError" in result["error"]
    assert result["seed"] == 1
    assert result["files"] == 0


def test_invalid_config_returns_error(tmp_path):
    config = sample_config()
    del config["events"]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "stops" in result["error"]


def test_unknown_column_type_returns_error_and_writes_nothing(tmp_path):
    config = sample_config()
    config["columns"].append({"name": "bad", "type": "nonsense"})
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "unknown type" in result["error"]
    assert not (tmp_path / "clicks_out").exists()


def test_mixed_category_values_return_error_and_write_nothing(tmp_path):
    config = sample_config()
    config["columns"] = [{"name": "mixed", "type": "category", "values": ["a", 1]}]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "category values" in result["error"]
    assert not (tmp_path / "clicks_out").exists()


def test_cli_passes_seed_and_returns_exit_codes(tmp_path, capsys):
    config_path = write_yaml(tmp_path, sample_config())

    assert main(["--config", str(config_path), "--seed", "9"]) == 0
    output = capsys.readouterr().out
    assert '"status": "success"' in output
    assert '"seed": 9' in output

    assert main(["--config", str(tmp_path / "missing_parquet_stream.yaml")]) == 1
