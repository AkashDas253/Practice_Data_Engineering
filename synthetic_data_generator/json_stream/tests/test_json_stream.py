import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

from json_stream.api import run
from json_stream.cli import main
from json_stream.pacing import pace

SAMPLE_YAML = Path(__file__).parent / "test_clicks_json_stream.yaml"


def sample_config() -> dict:
    return yaml.safe_load(SAMPLE_YAML.read_text())


def write_yaml(folder: Path, config: dict, name: str = "custom_json_stream.yaml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_text(yaml.safe_dump(config))
    return target


def read_events(path: str) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


def without_time(events: list[dict]) -> list[dict]:
    return [{key: value for key, value in event.items() if key != "event_time"} for event in events]


class FakeClock:
    def __init__(self):
        self.time = 0.0
        self.sleeps = []

    def now(self) -> float:
        return self.time

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.time += seconds


class Collector(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers["Content-Length"])
        self.server.bodies.append(self.rfile.read(length).decode())
        self.send_response(self.server.status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def http_server(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Collector)
    server.bodies = []
    server.status = 200
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def server_url(server) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}/events"


def test_file_sink_writes_one_json_event_per_line(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)

    assert result["status"] == "success"
    assert result["rows"] == 50
    assert result["error"] is None
    events = read_events(result["output"])
    assert len(events) == 50
    assert list(events[0]) == [
        "event_id", "event_time", "user_id", "page",
        "duration_ms", "is_new_session", "session_id",
    ]
    assert [event["event_id"] for event in events] == list(range(1, 51))


def test_relative_file_path_resolves_next_to_yaml(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)

    assert Path(result["output"]) == tmp_path / "clicks_out.ndjson"


def test_file_sink_appends_across_runs(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    run(str(config_path), seed=1)
    result = run(str(config_path), seed=1)

    assert len(read_events(result["output"])) == 100


def test_stdout_sink_prints_events(tmp_path, capsys):
    config = sample_config()
    config.update(output={"type": "stdout"}, events=3)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)
    lines = capsys.readouterr().out.splitlines()

    assert result["output"] == "stdout"
    assert len(lines) == 3
    assert json.loads(lines[0])["event_id"] == 1


def test_http_sink_posts_each_event(tmp_path, http_server):
    config = sample_config()
    config.update(output={"type": "http", "url": server_url(http_server)}, events=5)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "success"
    assert result["rows"] == 5
    assert result["output"] == server_url(http_server)
    assert [json.loads(body)["event_id"] for body in http_server.bodies] == [1, 2, 3, 4, 5]


def test_http_failure_returns_error(tmp_path, http_server):
    http_server.status = 500
    config = sample_config()
    config.update(output={"type": "http", "url": server_url(http_server)}, events=5)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert result["rows"] == 0
    assert "HTTPError" in result["error"]


def test_same_seed_gives_same_events_apart_from_event_time(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first), seed=42)
    second_result = run(str(second), seed=42)

    assert without_time(read_events(first_result["output"])) == without_time(
        read_events(second_result["output"])
    )


def test_different_seeds_give_different_events(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first), seed=1)
    second_result = run(str(second), seed=2)

    assert without_time(read_events(first_result["output"])) != without_time(
        read_events(second_result["output"])
    )


def test_random_seed_is_reported_and_reproducible(tmp_path):
    first = write_yaml(tmp_path / "first", sample_config())
    second = write_yaml(tmp_path / "second", sample_config())

    first_result = run(str(first))
    second_result = run(str(second), seed=first_result["seed"])

    assert isinstance(first_result["seed"], int)
    assert without_time(read_events(first_result["output"])) == without_time(
        read_events(second_result["output"])
    )


def test_yaml_seed_beats_caller_seed(tmp_path):
    config = sample_config()
    config["seed"] = 7
    first = write_yaml(tmp_path / "first", config)
    second = write_yaml(tmp_path / "second", config)

    first_result = run(str(first), seed=1)
    second_result = run(str(second), seed=2)

    assert first_result["seed"] == second_result["seed"] == 7
    assert without_time(read_events(first_result["output"])) == without_time(
        read_events(second_result["output"])
    )


def test_event_time_is_a_utc_timestamp(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)
    parsed = datetime.fromisoformat(read_events(result["output"])[0]["event_time"])

    assert parsed.tzinfo is not None
    assert parsed.utcoffset().total_seconds() == 0


def test_event_time_is_stamped_at_emission_not_before_the_wait(tmp_path):
    config = sample_config()
    config.update(rate=10, events=3)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)
    times = [datetime.fromisoformat(event["event_time"]) for event in read_events(result["output"])]

    assert times[0] < times[1] < times[2]
    assert (times[2] - times[0]).total_seconds() >= 0.15


def test_null_rate_one_gives_json_null(tmp_path):
    config = sample_config()
    config["columns"][-1]["null_rate"] = 1.0
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert all(event["session_id"] is None for event in read_events(result["output"]))


def test_events_limit_stops_before_duration(tmp_path):
    config = sample_config()
    config.update(events=5, duration=100)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["rows"] == 5


def test_duration_alone_stops_the_stream(tmp_path):
    config = sample_config()
    del config["events"]
    config["duration"] = 0.05
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "success"
    assert result["rows"] > 0
    assert result["seconds"] < 2


def test_rate_slows_the_stream(tmp_path):
    config = sample_config()
    config.update(rate=100, events=20)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["rows"] == 20
    assert result["seconds"] >= 0.15


def test_missing_stop_condition_is_rejected(tmp_path):
    config = sample_config()
    del config["events"]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "stops" in result["error"]


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"output": {"type": "kafka"}}, "'output.type'"),
        ({"output": {"type": "file"}}, "'output.path'"),
        ({"output": {"type": "http"}}, "'output.url'"),
        ({"rate": -1}, "'rate'"),
        ({"events": 0}, "'events'"),
        ({"seed": "abc"}, "'seed'"),
    ],
)
def test_invalid_config_is_rejected(tmp_path, change, expected):
    config = sample_config()
    config.update(change)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert expected in result["error"]


def test_unknown_column_type_returns_error_and_writes_nothing(tmp_path):
    config = sample_config()
    config["columns"].append({"name": "bad", "type": "nonsense"})
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "unknown type" in result["error"]
    assert not (tmp_path / "clicks_out.ndjson").exists()


def test_missing_column_option_returns_error(tmp_path):
    config = sample_config()
    config["columns"] = [{"name": "age", "type": "int", "min": 1}]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "'max'" in result["error"]


def test_missing_config_returns_error(tmp_path):
    result = run(str(tmp_path / "missing_json_stream.yaml"), seed=1)

    assert result["status"] == "error"
    assert "FileNotFoundError" in result["error"]
    assert result["seed"] == 1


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


def test_cli_prints_result_to_stderr_and_returns_exit_codes(tmp_path, capsys):
    config_path = write_yaml(tmp_path, sample_config())

    assert main(["--config", str(config_path), "--seed", "9"]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err)["seed"] == 9

    assert main(["--config", str(tmp_path / "missing_json_stream.yaml")]) == 1
