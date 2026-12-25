import csv
import json
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from file_stream.api import run
from file_stream.cli import main
from file_stream.config import load_config
from file_stream.engine import build_row_maker
from file_stream.pacing import pace

SAMPLE_YAML = Path(__file__).parent / "test_clicks_file_stream.yaml"
HEADER = ["event_id", "event_time", "user_id", "page", "duration_ms", "is_new_session", "session_id"]


def sample_config() -> dict:
    return yaml.safe_load(SAMPLE_YAML.read_text())


def write_yaml(folder: Path, config: dict, name: str = "custom_file_stream.yaml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_text(yaml.safe_dump(config))
    return target


def ndjson_config() -> dict:
    config = sample_config()
    config["output"]["format"] = "ndjson"
    return config


def part_files(directory: str, extension: str = "csv") -> list[Path]:
    return sorted(Path(directory).glob(f"part_*.{extension}"))


def read_csv_rows(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.reader(handle))


def read_ndjson(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def all_data_rows(directory: str) -> list[list[str]]:
    rows = []
    for path in part_files(directory):
        rows.extend(read_csv_rows(path)[1:])
    return rows


def without_time(rows: list[list[str]]) -> list[list[str]]:
    return [row[:1] + row[2:] for row in rows]


class FakeClock:
    def __init__(self):
        self.time = 0.0
        self.sleeps = []

    def now(self) -> float:
        return self.time

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.time += seconds


def test_csv_run_writes_numbered_part_files(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)

    assert result["status"] == "success"
    assert result["rows"] == 50
    assert result["files"] == 3
    assert result["error"] is None
    files = part_files(result["output"])
    assert [path.name for path in files] == [
        "part_000001.csv", "part_000002.csv", "part_000003.csv",
    ]
    assert [len(read_csv_rows(path)) - 1 for path in files] == [20, 20, 10]


def test_every_csv_file_has_its_own_header(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)

    assert all(read_csv_rows(path)[0] == HEADER for path in part_files(result["output"]))


def test_csv_header_can_be_turned_off(tmp_path):
    config = sample_config()
    config["output"]["header"] = False
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert read_csv_rows(part_files(result["output"])[0])[0][0] == "1"


def test_csv_custom_delimiter(tmp_path):
    config = sample_config()
    config["output"]["delimiter"] = "|"
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)
    first_line = part_files(result["output"])[0].read_text().splitlines()[0]

    assert first_line == "|".join(HEADER)


def test_events_are_numbered_in_order_across_files(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)

    assert [int(row[0]) for row in all_data_rows(result["output"])] == list(range(1, 51))


def test_ndjson_run_writes_one_record_per_line(tmp_path):
    config_path = write_yaml(tmp_path, ndjson_config())

    result = run(str(config_path), seed=1)

    files = part_files(result["output"], "ndjson")
    assert [path.name for path in files] == [
        "part_000001.ndjson", "part_000002.ndjson", "part_000003.ndjson",
    ]
    records = [record for path in files for record in read_ndjson(path)]
    assert len(records) == 50
    assert list(records[0]) == HEADER
    assert [record["event_id"] for record in records] == list(range(1, 51))


def test_ndjson_nulls_are_json_null(tmp_path):
    config = ndjson_config()
    config["columns"][-1]["null_rate"] = 1.0
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    records = [r for path in part_files(result["output"], "ndjson") for r in read_ndjson(path)]
    assert all(record["session_id"] is None for record in records)


def test_csv_nulls_are_empty_fields(tmp_path):
    config = sample_config()
    config["columns"][-1]["null_rate"] = 1.0
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert all(row[-1] == "" for row in all_data_rows(result["output"]))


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
    assert names[-1] == "part_000006.csv"


def test_formats_number_their_files_independently(tmp_path):
    csv_path = write_yaml(tmp_path, sample_config(), "a_file_stream.yaml")
    json_path = write_yaml(tmp_path, ndjson_config(), "b_file_stream.yaml")

    run(str(csv_path), seed=1)
    result = run(str(json_path), seed=1)

    assert part_files(result["output"], "ndjson")[0].name == "part_000001.ndjson"


def test_no_temp_files_are_left_behind(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)

    assert list(Path(result["output"]).glob(".*")) == []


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
    assert result["rows"] == len(all_data_rows(result["output"]))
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
    times = [datetime.fromisoformat(row[1]) for row in all_data_rows(result["output"])]

    assert times[0].tzinfo is not None
    assert times[0] < times[1] < times[2]
    assert (times[2] - times[0]).total_seconds() >= 0.15


def test_same_caller_seed_gives_same_data_apart_from_event_time(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first), seed=42)
    second_result = run(str(second), seed=42)

    assert first_result["seed"] == second_result["seed"] == 42
    assert without_time(all_data_rows(first_result["output"])) == without_time(
        all_data_rows(second_result["output"])
    )


def test_different_seeds_give_different_data(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first), seed=1)
    second_result = run(str(second), seed=2)

    assert without_time(all_data_rows(first_result["output"])) != without_time(
        all_data_rows(second_result["output"])
    )


def test_random_seed_is_reported_and_reproducible(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first))
    second_result = run(str(second), seed=first_result["seed"])

    assert isinstance(first_result["seed"], int)
    assert without_time(all_data_rows(first_result["output"])) == without_time(
        all_data_rows(second_result["output"])
    )


def test_yaml_seed_beats_caller_seed(tmp_path):
    config = sample_config()
    config["seed"] = 7
    first = write_yaml(tmp_path / "first", config)
    second = write_yaml(tmp_path / "second", config)

    first_result = run(str(first), seed=1)
    second_result = run(str(second), seed=2)

    assert first_result["seed"] == second_result["seed"] == 7
    assert without_time(all_data_rows(first_result["output"])) == without_time(
        all_data_rows(second_result["output"])
    )


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"output": {"format": "csv"}}, "'output.directory'"),
        ({"output": {"directory": "x", "format": "xml"}}, "'output.format'"),
        ({"output": {"directory": "x", "delimiter": "ab"}}, "'output.delimiter'"),
        ({"rate": -1}, "'rate'"),
        ({"events": 0}, "'events'"),
        ({"duration": -2}, "'duration'"),
        ({"rows_per_file": 0}, "'rows_per_file'"),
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


def test_missing_stop_condition_is_rejected(tmp_path):
    config = sample_config()
    del config["events"]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "stops" in result["error"]


def test_defaults_for_format_rate_and_rows_per_file(tmp_path):
    config = sample_config()
    del config["rate"]
    del config["rows_per_file"]
    del config["output"]["format"]
    config_path = write_yaml(tmp_path, config)

    loaded = load_config(str(config_path))

    assert loaded.format == "csv"
    assert loaded.rate == 10
    assert loaded.rows_per_file == 1000


def test_unknown_column_type_returns_error_and_writes_nothing(tmp_path):
    config = sample_config()
    config["columns"].append({"name": "bad", "type": "nonsense"})
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "unknown type" in result["error"]
    assert not (tmp_path / "clicks_out").exists()


def test_missing_column_option_returns_error(tmp_path):
    config = sample_config()
    config["columns"] = [{"name": "age", "type": "int", "min": 1}]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "'max'" in result["error"]


def test_missing_config_returns_error(tmp_path):
    result = run(str(tmp_path / "missing_file_stream.yaml"), seed=1)

    assert result["status"] == "error"
    assert "FileNotFoundError" in result["error"]
    assert result["seed"] == 1
    assert result["files"] == 0


def test_row_maker_values_for_each_column_type():
    config = load_config(str(SAMPLE_YAML))

    row = build_row_maker(config, 1)(0)

    assert row[0] == 1
    assert datetime.fromisoformat(row[1]).tzinfo is not None
    assert isinstance(row[2], int)
    assert row[3] in {"home", "search", "product", "cart", "checkout"}
    assert isinstance(row[4], float)
    assert isinstance(row[5], bool)
    assert row[6] is None or isinstance(row[6], str)


def test_pace_spaces_events_by_rate():
    clock = FakeClock()

    indexes = list(pace(5, rate=10, duration=None, clock=clock.now, sleep=clock.sleep))

    assert indexes == [0, 1, 2, 3, 4]
    assert clock.time == pytest.approx(0.4)


def test_pace_stops_at_duration():
    clock = FakeClock()

    indexes = list(pace(None, rate=10, duration=1, clock=clock.now, sleep=clock.sleep))

    assert len(indexes) == 10


def test_pace_without_rate_does_not_sleep():
    clock = FakeClock()

    indexes = list(pace(5, rate=0, duration=None, clock=clock.now, sleep=clock.sleep))

    assert indexes == [0, 1, 2, 3, 4]
    assert clock.sleeps == []


def test_cli_passes_seed_and_returns_exit_codes(tmp_path, capsys):
    config_path = write_yaml(tmp_path, sample_config())

    assert main(["--config", str(config_path), "--seed", "9"]) == 0
    output = capsys.readouterr().out
    assert '"status": "success"' in output
    assert '"seed": 9' in output

    assert main(["--config", str(tmp_path / "missing_file_stream.yaml")]) == 1
