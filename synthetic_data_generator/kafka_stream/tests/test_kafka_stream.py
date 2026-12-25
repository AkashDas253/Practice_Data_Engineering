import importlib.util
import json
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from kafka_stream.api import run
from kafka_stream.cli import main
from kafka_stream.config import load_config
from kafka_stream.pacing import pace
from kafka_stream.sink import Delivery, build_producer_config

SAMPLE_YAML = Path(__file__).parent / "test_clicks_kafka_stream.yaml"
FIELDS = ["event_id", "event_time", "user_id", "page", "duration_ms", "is_new_session", "session_id"]


class FakeProducer:
    def __init__(self, fail_indexes=(), buffer_errors=0, leftover=0):
        self.fail_indexes = set(fail_indexes)
        self.buffer_errors = buffer_errors
        self.leftover = leftover
        self.sent = []
        self.pending = []
        self.flush_timeouts = []
        self.accepted = 0

    def produce(self, topic, value=None, key=None, on_delivery=None):
        if self.buffer_errors > 0:
            self.buffer_errors -= 1
            raise BufferError("local queue is full")
        self.pending.append((self.accepted, topic, key, value, on_delivery))
        self.accepted += 1

    def poll(self, timeout=0):
        while self.pending:
            index, topic, key, value, on_delivery = self.pending.pop(0)
            error = "Local: Message timed out" if index in self.fail_indexes else None
            if error is None:
                self.sent.append({"topic": topic, "key": key, "value": value})
            if on_delivery:
                on_delivery(error, None)
        return 0

    def flush(self, timeout=None):
        self.flush_timeouts.append(timeout)
        self.poll()
        return self.leftover


@pytest.fixture
def producer(monkeypatch):
    fake = FakeProducer()
    monkeypatch.setattr("kafka_stream.api.create_producer", lambda config: fake)
    return fake


def use_producer(monkeypatch, fake):
    monkeypatch.setattr("kafka_stream.api.create_producer", lambda config: fake)
    return fake


def sample_config() -> dict:
    return yaml.safe_load(SAMPLE_YAML.read_text())


def write_yaml(folder: Path, config: dict, name: str = "custom_kafka_stream.yaml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_text(yaml.safe_dump(config))
    return target


def values(fake: FakeProducer) -> list[dict]:
    return [json.loads(message["value"]) for message in fake.sent]


def without_time(records: list[dict]) -> list[dict]:
    return [{key: value for key, value in record.items() if key != "event_time"} for record in records]


class FakeClock:
    def __init__(self):
        self.time = 0.0
        self.sleeps = []

    def now(self) -> float:
        return self.time

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.time += seconds


def test_sends_one_json_message_per_event_to_the_topic(tmp_path, producer):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)

    assert result["status"] == "success"
    assert result["rows"] == 50
    assert result["error"] is None
    assert result["output"] == "kafka://localhost:9092/clicks"
    assert len(producer.sent) == 50
    assert {message["topic"] for message in producer.sent} == {"clicks"}
    records = values(producer)
    assert list(records[0]) == FIELDS
    assert [record["event_id"] for record in records] == list(range(1, 51))


def test_values_are_compact_json_with_native_types(tmp_path, producer):
    config_path = write_yaml(tmp_path, sample_config())

    run(str(config_path), seed=1)

    raw = producer.sent[0]["value"]
    assert ", " not in raw and ": " not in raw
    record = json.loads(raw)
    assert isinstance(record["user_id"], int)
    assert record["page"] in {"home", "search", "product", "cart", "checkout"}
    assert isinstance(record["duration_ms"], float)
    assert isinstance(record["is_new_session"], bool)
    assert datetime.fromisoformat(record["event_time"]).tzinfo is not None


def test_key_column_becomes_the_message_key_as_text(tmp_path, producer):
    config_path = write_yaml(tmp_path, sample_config())

    run(str(config_path), seed=1)

    for message in producer.sent:
        assert message["key"] == str(json.loads(message["value"])["user_id"])


def test_no_key_column_sends_messages_without_a_key(tmp_path, producer):
    config = sample_config()
    del config["output"]["key_column"]
    config_path = write_yaml(tmp_path, config)

    run(str(config_path), seed=1)

    assert {message["key"] for message in producer.sent} == {None}


def test_a_null_key_value_sends_a_message_without_a_key(tmp_path, producer):
    config = sample_config()
    config["output"]["key_column"] = "session_id"
    config["columns"][-1]["null_rate"] = 1.0
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "success"
    assert {message["key"] for message in producer.sent} == {None}
    assert all(record["session_id"] is None for record in values(producer))


def test_flush_is_called_once_with_the_configured_timeout(tmp_path, producer):
    config = sample_config()
    config["output"]["flush_timeout"] = 12
    config_path = write_yaml(tmp_path, config)

    run(str(config_path), seed=1)

    assert producer.flush_timeouts == [12.0]


def test_the_producer_is_created_from_the_loaded_config(tmp_path, monkeypatch):
    seen = []

    def factory(config):
        seen.append(config)
        return FakeProducer()

    monkeypatch.setattr("kafka_stream.api.create_producer", factory)
    config_path = write_yaml(tmp_path, sample_config())

    run(str(config_path), seed=1)

    assert len(seen) == 1
    assert seen[0].topic == "clicks"
    assert seen[0].bootstrap_servers == "localhost:9092"


def test_failed_deliveries_make_the_run_an_error_with_the_delivered_count(tmp_path, monkeypatch):
    fake = use_producer(monkeypatch, FakeProducer(fail_indexes={3, 7}))
    config = sample_config()
    config["events"] = 10
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert result["rows"] == 8
    assert "2 messages failed to deliver" in result["error"]
    assert "Message timed out" in result["error"]
    assert len(fake.sent) == 8


def test_unflushed_messages_make_the_run_an_error(tmp_path, monkeypatch):
    use_producer(monkeypatch, FakeProducer(leftover=4))
    config = sample_config()
    config.update(events=10)
    config["output"]["flush_timeout"] = 5
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "4 messages were not acknowledged within 5.0s" in result["error"]


def test_both_problems_are_reported_together(tmp_path, monkeypatch):
    use_producer(monkeypatch, FakeProducer(fail_indexes={0}, leftover=2))
    config = sample_config()
    config["events"] = 5
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert "1 messages failed to deliver" in result["error"]
    assert "2 messages were not acknowledged" in result["error"]


def test_a_full_queue_is_retried_until_it_drains(tmp_path, monkeypatch):
    fake = use_producer(monkeypatch, FakeProducer(buffer_errors=3))
    config = sample_config()
    config["events"] = 5
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "success"
    assert result["rows"] == 5
    assert [record["event_id"] for record in values(fake)] == [1, 2, 3, 4, 5]


def test_a_queue_that_never_drains_returns_an_error(tmp_path, monkeypatch):
    use_producer(monkeypatch, FakeProducer(buffer_errors=10_000))
    config = sample_config()
    config["events"] = 5
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert result["rows"] == 0
    assert "BufferError" in result["error"]


def test_a_producer_that_cannot_be_created_returns_an_error(tmp_path, monkeypatch):
    def broken(config):
        raise ConnectionError("no brokers")

    monkeypatch.setattr("kafka_stream.api.create_producer", broken)
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "ConnectionError: no brokers" in result["error"]
    assert result["rows"] == 0


@pytest.mark.skipif(importlib.util.find_spec("confluent_kafka") is not None, reason="confluent-kafka is installed")
def test_a_missing_client_library_returns_a_clear_error(tmp_path):
    config_path = write_yaml(tmp_path, sample_config())

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "confluent_kafka" in result["error"]
    assert result["output"] == "kafka://localhost:9092/clicks"


def test_events_limit_stops_before_duration(tmp_path, producer):
    config = sample_config()
    config.update(events=5, duration=100)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["rows"] == 5


def test_duration_alone_stops_the_stream(tmp_path, producer):
    config = sample_config()
    del config["events"]
    config["duration"] = 0.05
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "success"
    assert result["rows"] > 0
    assert result["seconds"] < 5


def test_rate_slows_the_stream(tmp_path, producer):
    config = sample_config()
    config.update(rate=100, events=20)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["rows"] == 20
    assert result["seconds"] >= 0.15


def test_event_time_is_stamped_at_emission(tmp_path, producer):
    config = sample_config()
    config.update(rate=10, events=3)
    config_path = write_yaml(tmp_path, config)

    run(str(config_path), seed=1)
    times = [datetime.fromisoformat(record["event_time"]) for record in values(producer)]

    assert times[0] < times[1] < times[2]
    assert (times[2] - times[0]).total_seconds() >= 0.15


def test_same_caller_seed_gives_same_events_apart_from_event_time(tmp_path, monkeypatch):
    first = use_producer(monkeypatch, FakeProducer())
    first_result = run(str(write_yaml(tmp_path / "first", sample_config())), seed=42)
    second = use_producer(monkeypatch, FakeProducer())
    second_result = run(str(write_yaml(tmp_path / "second", sample_config())), seed=42)

    assert first_result["seed"] == second_result["seed"] == 42
    assert without_time(values(first)) == without_time(values(second))


def test_different_seeds_give_different_events(tmp_path, monkeypatch):
    first = use_producer(monkeypatch, FakeProducer())
    run(str(write_yaml(tmp_path / "first", sample_config())), seed=1)
    second = use_producer(monkeypatch, FakeProducer())
    run(str(write_yaml(tmp_path / "second", sample_config())), seed=2)

    assert without_time(values(first)) != without_time(values(second))


def test_random_seed_is_reported_and_reproducible(tmp_path, monkeypatch):
    first = use_producer(monkeypatch, FakeProducer())
    first_result = run(str(write_yaml(tmp_path / "first", sample_config())))
    second = use_producer(monkeypatch, FakeProducer())
    run(str(write_yaml(tmp_path / "second", sample_config())), seed=first_result["seed"])

    assert isinstance(first_result["seed"], int)
    assert without_time(values(first)) == without_time(values(second))


def test_yaml_seed_beats_caller_seed(tmp_path, monkeypatch):
    config = sample_config()
    config["seed"] = 7
    first = use_producer(monkeypatch, FakeProducer())
    first_result = run(str(write_yaml(tmp_path / "first", config)), seed=1)
    second = use_producer(monkeypatch, FakeProducer())
    second_result = run(str(write_yaml(tmp_path / "second", config)), seed=2)

    assert first_result["seed"] == second_result["seed"] == 7
    assert without_time(values(first)) == without_time(values(second))


def test_producer_settings_have_a_short_message_timeout_by_default(tmp_path):
    loaded = load_config(str(write_yaml(tmp_path, sample_config())))

    settings = build_producer_config(loaded)

    assert settings == {
        "message.timeout.ms": 10_000,
        "bootstrap.servers": "localhost:9092",
        "acks": "all",
    }


def test_client_config_is_merged_and_can_override_the_timeout(tmp_path):
    config = sample_config()
    config["output"]["client_config"] = {
        "security.protocol": "SASL_SSL",
        "sasl.mechanism": "PLAIN",
        "message.timeout.ms": 60000,
        "linger.ms": 5,
        "enable.idempotence": True,
    }
    loaded = load_config(str(write_yaml(tmp_path, config)))

    settings = build_producer_config(loaded)

    assert settings["security.protocol"] == "SASL_SSL"
    assert settings["message.timeout.ms"] == 60000
    assert settings["linger.ms"] == 5
    assert settings["enable.idempotence"] is True
    assert settings["bootstrap.servers"] == "localhost:9092"


@pytest.mark.parametrize("acks, expected", [("all", "all"), (1, "1"), ("1", "1"), (0, "0")])
def test_acks_is_normalised_to_text(tmp_path, acks, expected):
    config = sample_config()
    config["output"]["acks"] = acks
    loaded = load_config(str(write_yaml(tmp_path, config)))

    assert loaded.acks == expected
    assert build_producer_config(loaded)["acks"] == expected


def test_defaults_for_acks_flush_timeout_and_rate(tmp_path):
    config = sample_config()
    for key in ("acks", "key_column"):
        del config["output"][key]
    del config["rate"]
    loaded = load_config(str(write_yaml(tmp_path, config)))

    assert loaded.acks == "all"
    assert loaded.flush_timeout == 30
    assert loaded.key_column is None
    assert loaded.rate == 10


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"output": {"topic": "t"}}, "'output.bootstrap_servers'"),
        ({"output": {"bootstrap_servers": "  ", "topic": "t"}}, "'output.bootstrap_servers'"),
        ({"output": {"bootstrap_servers": "h:9092"}}, "'output.topic'"),
        ({"output": {"bootstrap_servers": "h:9092", "topic": "bad topic"}}, "'output.topic'"),
        ({"output": {"bootstrap_servers": "h:9092", "topic": ".."}}, "'output.topic'"),
        ({"output": {"bootstrap_servers": "h:9092", "topic": "t", "key_column": "nope"}}, "'output.key_column'"),
        ({"output": {"bootstrap_servers": "h:9092", "topic": "t", "acks": 2}}, "'output.acks'"),
        ({"output": {"bootstrap_servers": "h:9092", "topic": "t", "flush_timeout": 0}}, "'output.flush_timeout'"),
        ({"output": {"bootstrap_servers": "h:9092", "topic": "t", "client_config": "x"}}, "'output.client_config'"),
        ({"output": {"bootstrap_servers": "h:9092", "topic": "t", "client_config": {"acks": 1}}}, "cannot set 'acks'"),
        (
            {"output": {"bootstrap_servers": "h:9092", "topic": "t", "client_config": {"bootstrap.servers": "x"}}},
            "cannot set 'bootstrap.servers'",
        ),
        ({"output": {"bootstrap_servers": "h:9092", "topic": "t", "client_config": {"a": [1]}}}, "'output.client_config.a'"),
        ({"rate": -1}, "'rate'"),
        ({"events": 0}, "'events'"),
        ({"duration": -2}, "'duration'"),
        ({"seed": "abc"}, "'seed'"),
        ({"columns": []}, "'columns'"),
        ({"columns": [{"name": "id", "type": "sequence"}, {"name": "id", "type": "int"}]}, "duplicate"),
        ({"columns": [{"name": "x", "type": "int", "null_rate": 2}]}, "null_rate"),
    ],
)
def test_invalid_config_is_rejected_before_any_producer_is_created(tmp_path, monkeypatch, change, expected):
    created = []
    monkeypatch.setattr("kafka_stream.api.create_producer", lambda config: created.append(config))
    config = sample_config()
    config.update(change)
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert expected in result["error"]
    assert created == []


def test_missing_stop_condition_is_rejected(tmp_path, producer):
    config = sample_config()
    del config["events"]
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "stops" in result["error"]


def test_unknown_column_type_returns_error_and_sends_nothing(tmp_path, producer):
    config = sample_config()
    config["columns"].append({"name": "bad", "type": "nonsense"})
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "unknown type" in result["error"]
    assert producer.sent == []


def test_missing_column_option_returns_error(tmp_path, producer):
    config = sample_config()
    config["columns"] = [{"name": "age", "type": "int", "min": 1}]
    config["output"].pop("key_column")
    config_path = write_yaml(tmp_path, config)

    result = run(str(config_path), seed=1)

    assert result["status"] == "error"
    assert "'max'" in result["error"]


def test_missing_config_returns_error(tmp_path, producer):
    result = run(str(tmp_path / "missing_kafka_stream.yaml"), seed=1)

    assert result["status"] == "error"
    assert "FileNotFoundError" in result["error"]
    assert result["seed"] == 1
    assert result["output"] == ""


def test_delivery_counts_successes_and_remembers_errors():
    delivery = Delivery()

    delivery.callback(None, None)
    delivery.callback("boom", None)
    delivery.callback(None, None)

    assert delivery.delivered == 2
    assert delivery.errors == ["boom"]
    assert Delivery().problem(0, 30) is None


def test_pace_spaces_events_by_rate():
    clock = FakeClock()

    indexes = list(pace(5, rate=10, duration=None, clock=clock.now, sleep=clock.sleep))

    assert indexes == [0, 1, 2, 3, 4]
    assert clock.time == pytest.approx(0.4)


def test_pace_stops_at_duration():
    clock = FakeClock()

    indexes = list(pace(None, rate=10, duration=1, clock=clock.now, sleep=clock.sleep))

    assert len(indexes) == 10


def test_cli_passes_seed_and_returns_exit_codes(tmp_path, producer, capsys):
    config_path = write_yaml(tmp_path, sample_config())

    assert main(["--config", str(config_path), "--seed", "9"]) == 0
    output = capsys.readouterr().out
    assert '"status": "success"' in output
    assert '"seed": 9' in output

    assert main(["--config", str(tmp_path / "missing_kafka_stream.yaml")]) == 1
