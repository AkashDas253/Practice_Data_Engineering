from datetime import date, datetime
from pathlib import Path

import pytest
import yaml

from parquet_stream.config import load_config
from parquet_stream.engine import build_row_maker
from parquet_stream.pacing import pace

SAMPLE_YAML = Path(__file__).parent / "test_clicks_parquet_stream.yaml"


def sample_config() -> dict:
    return yaml.safe_load(SAMPLE_YAML.read_text())


def write_yaml(folder: Path, config: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "custom_parquet_stream.yaml"
    target.write_text(yaml.safe_dump(config))
    return target


class FakeClock:
    def __init__(self):
        self.time = 0.0
        self.sleeps = []

    def now(self) -> float:
        return self.time

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.time += seconds


def test_load_config_reads_the_sample():
    config = load_config(str(SAMPLE_YAML))

    assert config.events == 50
    assert config.rows_per_file == 20
    assert config.rate == 0
    assert config.duration is None
    assert config.compression == "snappy"
    assert config.seed is None


def test_relative_directory_resolves_next_to_yaml():
    config = load_config(str(SAMPLE_YAML))

    assert config.directory == SAMPLE_YAML.parent / "clicks_out"


def test_defaults_for_rate_and_rows_per_file(tmp_path):
    config = sample_config()
    del config["rate"]
    del config["rows_per_file"]

    loaded = load_config(str(write_yaml(tmp_path, config)))

    assert loaded.rate == 10
    assert loaded.rows_per_file == 1000


def test_duration_alone_is_a_valid_stop_condition(tmp_path):
    config = sample_config()
    del config["events"]
    config["duration"] = 5

    loaded = load_config(str(write_yaml(tmp_path, config)))

    assert loaded.duration == 5
    assert loaded.events is None


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"output": {"compression": "snappy"}}, "'output.directory'"),
        ({"output": {"directory": "x", "compression": "lz77"}}, "'output.compression'"),
        ({"rate": -1}, "'rate'"),
        ({"events": 0}, "'events'"),
        ({"duration": -2}, "'duration'"),
        ({"rows_per_file": 0}, "'rows_per_file'"),
        ({"seed": "abc"}, "'seed'"),
        ({"columns": []}, "'columns'"),
        ({"columns": [{"name": "id", "type": "sequence"}, {"name": "id", "type": "int"}]}, "duplicate"),
    ],
)
def test_invalid_config_is_rejected(tmp_path, change, expected):
    config = sample_config()
    config.update(change)

    with pytest.raises(ValueError, match=expected):
        load_config(str(write_yaml(tmp_path, config)))


def test_missing_stop_condition_is_rejected(tmp_path):
    config = sample_config()
    del config["events"]

    with pytest.raises(ValueError, match="stops"):
        load_config(str(write_yaml(tmp_path, config)))


def test_missing_config_file_raises():
    with pytest.raises(FileNotFoundError):
        load_config("/nonexistent/clicks_parquet_stream.yaml")


def test_row_maker_produces_native_python_types():
    config = load_config(str(SAMPLE_YAML))

    row = build_row_maker(config, 1)(0)

    assert row[0] == 1
    assert type(row[1]) is datetime and row[1].tzinfo is not None
    assert isinstance(row[2], int)
    assert row[3] in {"home", "search", "product", "cart", "checkout"}
    assert isinstance(row[4], float)
    assert isinstance(row[5], bool)
    assert row[6] is None or isinstance(row[6], str)


def test_date_and_timestamp_columns_are_native(tmp_path):
    config = sample_config()
    config["columns"] = [
        {"name": "d", "type": "date", "start": date(2024, 1, 1), "end": date(2024, 12, 31)},
        {"name": "t", "type": "timestamp", "start": "2024-01-01 00:00:00", "end": "2024-12-31 23:59:59"},
    ]
    loaded = load_config(str(write_yaml(tmp_path, config)))

    day, stamp = build_row_maker(loaded, 1)(0)

    assert type(day) is date
    assert type(stamp) is datetime and stamp.tzinfo is None


def test_same_seed_gives_same_rows_apart_from_event_time():
    config = load_config(str(SAMPLE_YAML))

    first = [build_row_maker(config, 42)(index) for index in range(20)]
    second = [build_row_maker(config, 42)(index) for index in range(20)]

    assert [row[:1] + row[2:] for row in first] == [row[:1] + row[2:] for row in second]


def test_different_seeds_give_different_rows():
    config = load_config(str(SAMPLE_YAML))

    first = build_row_maker(config, 1)
    second = build_row_maker(config, 2)

    assert [first(i)[2:] for i in range(10)] != [second(i)[2:] for i in range(10)]


def test_null_rate_one_gives_none(tmp_path):
    config = sample_config()
    config["columns"][-1]["null_rate"] = 1.0
    loaded = load_config(str(write_yaml(tmp_path, config)))

    make_row = build_row_maker(loaded, 1)

    assert all(make_row(index)[-1] is None for index in range(20))


def test_unknown_column_type_fails_when_building(tmp_path):
    config = sample_config()
    config["columns"].append({"name": "bad", "type": "nonsense"})
    loaded = load_config(str(write_yaml(tmp_path, config)))

    with pytest.raises(ValueError, match="unknown type"):
        build_row_maker(loaded, 1)


def test_missing_column_option_fails_when_building(tmp_path):
    config = sample_config()
    config["columns"] = [{"name": "age", "type": "int", "min": 1}]
    loaded = load_config(str(write_yaml(tmp_path, config)))

    with pytest.raises(ValueError, match="'max'"):
        build_row_maker(loaded, 1)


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
