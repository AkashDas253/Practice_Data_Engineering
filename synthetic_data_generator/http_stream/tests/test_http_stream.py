import json
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
import yaml

from http_stream.api import run
from http_stream.cli import main
from http_stream.config import load_config

SAMPLE_YAML = Path(__file__).parent / "test_clicks_http_stream.yaml"


def sample_config() -> dict:
    return yaml.safe_load(SAMPLE_YAML.read_text())


def write_yaml(folder: Path, config: dict, name: str = "custom_http_stream.yaml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_text(yaml.safe_dump(config))
    return target


@pytest.fixture(autouse=True)
def local_requests(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")


class RunningServer:
    def __init__(self, folder: Path, config: dict, seed: int | None = 1):
        config = dict(config)
        config["server"] = {**config.get("server", {}), "port_file": "port.txt"}
        self.port_file = folder / "port.txt"
        self.config_path = write_yaml(folder, config)
        self.result: dict = {}
        self._thread = threading.Thread(
            target=lambda: self.result.update(run(str(self.config_path), seed))
        )

    def start(self) -> "RunningServer":
        self._thread.start()
        deadline = time.monotonic() + 5
        while not self.port_file.exists() and self._thread.is_alive():
            if time.monotonic() > deadline:
                raise TimeoutError("server did not start")
            time.sleep(0.01)
        return self

    @property
    def port(self) -> int:
        return int(self.port_file.read_text())

    def get(self, path: str) -> bytes:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as response:
            return response.read()

    def events(self) -> list[dict]:
        return [json.loads(line) for line in self.get("/events").decode().splitlines()]

    def finish(self) -> dict:
        self._thread.join(timeout=10)
        assert not self._thread.is_alive()
        return self.result


def serve(folder: Path, **changes) -> RunningServer:
    config = sample_config()
    config.update(changes)
    return RunningServer(folder, config).start()


def without_time(events: list[dict]) -> list[dict]:
    return [{key: value for key, value in event.items() if key != "event_time"} for event in events]


def test_client_receives_events_as_ndjson(tmp_path):
    server = serve(tmp_path, stop_after_clients=1)

    events = server.events()
    result = server.finish()

    assert len(events) == 20
    assert list(events[0]) == [
        "event_id", "event_time", "user_id", "page",
        "duration_ms", "is_new_session", "session_id",
    ]
    assert [event["event_id"] for event in events] == list(range(1, 21))
    assert result["status"] == "success"
    assert result["rows"] == 20
    assert result["clients"] == 1
    assert result["error"] is None


def test_response_declares_ndjson(tmp_path):
    server = serve(tmp_path, stop_after_clients=1)

    with urllib.request.urlopen(f"http://127.0.0.1:{server.port}/events", timeout=5) as response:
        content_type = response.headers["Content-Type"]
        response.read()
    server.finish()

    assert content_type == "application/x-ndjson"


def test_health_and_unknown_paths(tmp_path):
    server = serve(tmp_path, stop_after_clients=1)

    assert json.loads(server.get("/health")) == {"status": "ok"}
    with pytest.raises(urllib.error.HTTPError) as missing:
        server.get("/nope")
    assert missing.value.code == 404
    server.events()
    server.finish()


def test_every_client_gets_the_same_events_for_a_seed(tmp_path):
    server = serve(tmp_path, stop_after_clients=2)

    first = without_time(server.events())
    second = without_time(server.events())
    result = server.finish()

    assert first == second
    assert result["rows"] == 40
    assert result["clients"] == 2


def test_different_seeds_give_different_events(tmp_path):
    first = serve(tmp_path / "one", stop_after_clients=1)
    first_events = without_time(first.events())
    first.finish()
    second_server = RunningServer(
        tmp_path / "two", {**sample_config(), "stop_after_clients": 1}, seed=2
    ).start()
    second_events = without_time(second_server.events())
    second_server.finish()

    assert first_events != second_events


def test_concurrent_clients_are_served(tmp_path):
    server = serve(tmp_path, stop_after_clients=3, rate=200, events=10)
    results = []

    def fetch():
        results.append(len(server.events()))

    threads = [threading.Thread(target=fetch) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    result = server.finish()

    assert results == [10, 10, 10]
    assert result["rows"] == 30
    assert result["clients"] == 3


def test_stream_is_paced_by_rate(tmp_path):
    server = serve(tmp_path, stop_after_clients=1, rate=20, events=5)

    started = time.perf_counter()
    events = server.events()
    elapsed = time.perf_counter() - started
    server.finish()

    assert len(events) == 5
    assert elapsed >= 0.15


def test_server_stops_when_duration_ends(tmp_path):
    server = serve(tmp_path, duration=0.5)

    result = server.finish()

    assert result["status"] == "success"
    assert result["rows"] == 0
    assert result["clients"] == 0
    assert 0.4 <= result["seconds"] < 3


def test_duration_cuts_a_stream_that_has_no_event_limit(tmp_path):
    config = sample_config()
    config.pop("events")
    config.update(rate=50, duration=0.6)
    server = RunningServer(tmp_path, config).start()

    events = server.events()
    result = server.finish()

    assert 0 < len(events) < 100
    assert result["rows"] == len(events)


def test_client_leaving_early_is_counted_and_server_keeps_going(tmp_path):
    server = serve(tmp_path, stop_after_clients=2, rate=100, events=1000)

    with socket.create_connection(("127.0.0.1", server.port), timeout=5) as connection:
        connection.sendall(b"GET /events HTTP/1.0\r\n\r\n")
        connection.recv(256)
    time.sleep(0.2)
    with socket.create_connection(("127.0.0.1", server.port), timeout=5) as connection:
        connection.sendall(b"GET /events HTTP/1.0\r\n\r\n")
        connection.recv(256)
    result = server.finish()

    assert result["status"] == "success"
    assert result["clients"] == 2
    assert result["rows"] < 2000


def test_port_is_chosen_when_not_configured(tmp_path):
    server = serve(tmp_path, stop_after_clients=1)

    port = server.port
    server.events()
    result = server.finish()

    assert port > 0
    assert result["port"] == port
    assert result["output"] == f"http://127.0.0.1:{port}/events"


def test_two_servers_without_a_port_get_different_ports(tmp_path):
    first = serve(tmp_path / "one", stop_after_clients=1)
    second = serve(tmp_path / "two", stop_after_clients=1)

    assert first.port != second.port
    first.events()
    second.events()
    first.finish()
    second.finish()


def test_configured_port_is_used(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
    config = sample_config()
    config.update(server={"port": free_port}, stop_after_clients=1)
    server = RunningServer(tmp_path, config).start()

    assert server.port == free_port
    server.events()
    assert server.finish()["port"] == free_port


def test_busy_port_is_an_error_and_run_stops(tmp_path):
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        busy_port = holder.getsockname()[1]
        config = sample_config()
        config.update(server={"port": busy_port})
        config_path = write_yaml(tmp_path, config)

        started = time.perf_counter()
        result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert f"port {busy_port} is already in use" in result["error"]
    assert result["rows"] == 0
    assert result["port"] is None
    assert time.perf_counter() - started < 3


def test_port_file_is_removed_when_the_run_ends(tmp_path):
    server = serve(tmp_path, stop_after_clients=1)
    assert server.port_file.exists()

    server.events()
    server.finish()

    assert not server.port_file.exists()


def test_busy_port_run_leaves_the_other_servers_port_file(tmp_path):
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        busy_port = holder.getsockname()[1]
        config = sample_config()
        config.update(server={"port": busy_port, "port_file": "port.txt"})
        config_path = write_yaml(tmp_path, config)
        (tmp_path / "port.txt").write_text("1234")

        run(str(config_path), seed=1)

    assert (tmp_path / "port.txt").read_text() == "1234"


def test_listening_address_is_printed_to_stderr(tmp_path, capsys):
    server = serve(tmp_path, stop_after_clients=1)
    port = server.port

    server.events()
    server.finish()

    assert f"listening on http://127.0.0.1:{port}/events" in capsys.readouterr().err


def test_yaml_seed_beats_caller_seed(tmp_path):
    server = serve(tmp_path, seed=9, stop_after_clients=1)
    server.events()

    assert server.finish()["seed"] == 9


def test_caller_seed_is_used_without_a_yaml_seed(tmp_path):
    server = serve(tmp_path, stop_after_clients=1)
    server.events()

    assert server.finish()["seed"] == 1


def test_random_seed_is_chosen_when_none_given(tmp_path):
    config = {**sample_config(), "stop_after_clients": 1}
    server = RunningServer(tmp_path, config, seed=None).start()
    server.events()

    assert isinstance(server.finish()["seed"], int)


def test_cli_reports_result_and_exit_code(tmp_path, capsys):
    config = {**sample_config(), "duration": 0.3}
    config_path = write_yaml(tmp_path, config)

    code = main(["--config", str(config_path), "--seed", "5"])
    result = json.loads(capsys.readouterr().err.splitlines()[-1])

    assert code == 0
    assert result["status"] == "success"
    assert result["seed"] == 5


def test_cli_exit_code_is_one_on_error(tmp_path, capsys):
    code = main(["--config", str(tmp_path / "missing_http_stream.yaml")])

    assert code == 1
    assert json.loads(capsys.readouterr().err.splitlines()[-1])["status"] == "error"


def test_missing_config_file_returns_error_result(tmp_path):
    result = run(str(tmp_path / "missing_http_stream.yaml"))

    assert result["status"] == "error"
    assert result["rows"] == 0
    assert result["output"] == ""


def test_unknown_column_type_fails_before_the_server_starts(tmp_path):
    config = sample_config()
    config["columns"] = [{"name": "x", "type": "nope"}]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "unknown type 'nope'" in result["error"]
    assert result["port"] is None


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"duration": None}, "'duration' is required"),
        ({"duration": 0}, "'duration' must be a positive number"),
        ({"events": 0}, "'events' must be a positive integer"),
        ({"stop_after_clients": 0}, "'stop_after_clients' must be a positive integer"),
        ({"rate": -1}, "'rate'"),
        ({"seed": "abc"}, "'seed' must be an integer"),
        ({"server": {"port": 0}}, "'server.port'"),
        ({"server": {"port": 70000}}, "'server.port'"),
        ({"server": {"port": "80"}}, "'server.port'"),
        ({"server": {"host": ""}}, "'server.host'"),
        ({"server": {"port_file": 5}}, "'server.port_file'"),
        ({"server": "x"}, "'server' must be a mapping"),
        ({"columns": []}, "'columns' must be a non-empty list"),
        ({"columns": [{"name": "a", "type": "int"}, {"name": "a", "type": "int"}]}, "duplicate"),
    ],
)
def test_invalid_config_is_reported(tmp_path, changes, message):
    config = {**sample_config(), **changes}
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert message in result["error"]


def test_server_section_is_optional(tmp_path):
    config = sample_config()
    config.pop("server")
    config_path = write_yaml(tmp_path, config)

    loaded = load_config(str(config_path))

    assert loaded.server.host == "127.0.0.1"
    assert loaded.server.port is None
    assert loaded.stop_after_clients is None


def test_relative_port_file_resolves_next_to_yaml(tmp_path):
    config = {**sample_config(), "server": {"port_file": "run/port.txt"}}
    config_path = write_yaml(tmp_path, config)

    loaded = load_config(str(config_path))

    assert loaded.server.port_file == tmp_path.resolve() / "run" / "port.txt"
