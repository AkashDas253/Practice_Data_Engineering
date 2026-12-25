import importlib
import shutil
from pathlib import Path

import pytest

from coordinator.api import run_files
from coordinator.registry import REGISTRY
from coordinator.scanner import match_datatype

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
ALL_SAMPLES = sorted(SAMPLES.rglob("*.yaml"))
STDLIB_BATCH = ["orders_csv_batch.yaml", "customers_json_batch.yaml", "bank_sqlite_batch.yaml"]


def test_every_generator_has_a_sample():
    matched = {match_datatype(path, REGISTRY) for path in ALL_SAMPLES}

    assert matched == set(REGISTRY)


def test_samples_that_need_something_running_are_kept_out_of_the_main_folder():
    top_level = {match_datatype(path, REGISTRY) for path in SAMPLES.glob("*.yaml")}

    assert top_level == set(REGISTRY) - {"kafka_stream", "http_stream"}
    assert [path.name for path in (SAMPLES / "needs_broker").glob("*.yaml")] == ["clicks_kafka_stream.yaml"]
    assert [path.name for path in (SAMPLES / "needs_client").glob("*.yaml")] == ["clicks_http_stream.yaml"]


@pytest.mark.parametrize("path", ALL_SAMPLES, ids=lambda path: path.name)
def test_sample_loads_with_its_generators_config_reader(path):
    datatype = match_datatype(path, REGISTRY)

    config = importlib.import_module(f"{datatype}.config").load_config(str(path))

    assert config.columns


@pytest.mark.parametrize("path", ALL_SAMPLES, ids=lambda path: path.name)
def test_sample_has_a_stop_or_size_limit_and_relative_output(path):
    text = path.read_text()

    assert "rows:" in text or "events:" in text or "duration:" in text
    assert "output/" in text or "bootstrap_servers" in text or "server:" in text


def test_the_stdlib_batch_samples_run_and_can_be_rerun(tmp_path):
    configs = []
    for name in STDLIB_BATCH:
        target = tmp_path / name
        shutil.copy(SAMPLES / name, target)
        configs.append(target)

    first = run_files(configs, seed=42)
    second = run_files(configs, seed=42)

    assert first["status"] == "success"
    assert second["status"] == "success"
    assert {result["rows"] for result in first["results"]} == {1000, 500, 2000}
    assert (tmp_path / "output" / "orders.csv").exists()
    assert (tmp_path / "output" / "customers.json").exists()
    assert (tmp_path / "output" / "bank.db").exists()
