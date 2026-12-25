import json
import socket
import sqlite3
import threading
import time
import urllib.request
from pathlib import Path

import pytest
import yaml

from coordinator.api import run_directory, run_files
from coordinator.cli import main
from coordinator.report import format_report
from coordinator.tests.helpers import COLUMNS, batch_config, real_configs, write_configs

FAKE_REGISTRY = {"fake_ok": "coordinator.tests.fakes_ok", "fake_raise": "coordinator.tests.fakes_raise"}


def by_name(summary: dict) -> dict[str, dict]:
    return {Path(result["config"]).name: result for result in summary["results"]}


@pytest.fixture
def configs_dir(tmp_path) -> Path:
    return write_configs(tmp_path / "configs", real_configs())


def test_run_directory_runs_every_real_generator(configs_dir):
    summary = run_directory(str(configs_dir), seed=1)

    assert summary["status"] == "success"
    assert summary["total"] == 5
    assert summary["succeeded"] == 5
    assert summary["failed"] == 0
    assert summary["error"] is None
    results = by_name(summary)
    assert {name: result["datatype"] for name, result in results.items()} == {
        "clicks_file_stream.yaml": "file_stream",
        "clicks_json_stream.yaml": "json_stream",
        "orders_csv_batch.yaml": "csv_batch",
        "orders_json_batch.yaml": "json_batch",
        "orders_sqlite_batch.yaml": "sqlite_batch",
    }
    assert all(result["status"] == "success" for result in results.values())


def test_outputs_land_next_to_each_yaml(configs_dir):
    run_directory(str(configs_dir), seed=1)

    assert len((configs_dir / "orders.csv").read_text().splitlines()) == 21
    assert len(json.loads((configs_dir / "orders.json").read_text())) == 20
    assert len((configs_dir / "clicks.ndjson").read_text().splitlines()) == 10
    assert len(list((configs_dir / "clicks_files").glob("part_*.csv"))) == 1
    connection = sqlite3.connect(str(configs_dir / "shop.db"))
    assert connection.execute("SELECT count(*) FROM orders").fetchone() == (20,)
    connection.close()


def test_every_generator_gets_the_same_shared_seed(configs_dir):
    summary = run_directory(str(configs_dir), seed=77)

    assert summary["seed"] == 77
    assert {result["seed"] for result in summary["results"]} == {77}


def test_a_random_shared_seed_is_reported_and_reproducible(tmp_path):
    first_dir = write_configs(tmp_path / "first", real_configs())
    second_dir = write_configs(tmp_path / "second", real_configs())

    first = run_directory(str(first_dir))
    second = run_directory(str(second_dir), seed=first["seed"])

    assert isinstance(first["seed"], int)
    assert {result["seed"] for result in first["results"]} == {first["seed"]}
    assert (first_dir / "orders.csv").read_text() == (second_dir / "orders.csv").read_text()
    assert (first_dir / "orders.json").read_text() == (second_dir / "orders.json").read_text()


def test_a_seed_in_a_yaml_beats_the_shared_seed(tmp_path):
    configs = real_configs()
    configs["orders_csv_batch.yaml"]["seed"] = 5
    folder = write_configs(tmp_path / "configs", configs)

    summary = run_directory(str(folder), seed=77)

    results = by_name(summary)
    assert results["orders_csv_batch.yaml"]["seed"] == 5
    assert results["orders_json_batch.yaml"]["seed"] == 77


@pytest.mark.parametrize("workers", [1, 2])
def test_worker_count_does_not_change_the_outcome(tmp_path, workers):
    folder = write_configs(tmp_path / "configs", real_configs())

    summary = run_directory(str(folder), seed=1, workers=workers)

    assert summary["succeeded"] == 5
    assert (folder / "orders.csv").exists()


def test_one_failing_generator_does_not_stop_the_others(tmp_path):
    configs = real_configs()
    configs["broken_csv_batch.yaml"] = {"output": {"path": "broken.csv"}, "rows": 0, "columns": []}
    folder = write_configs(tmp_path / "configs", configs)

    summary = run_directory(str(folder), seed=1)

    assert summary["status"] == "error"
    assert summary["total"] == 6
    assert summary["succeeded"] == 5
    assert summary["failed"] == 1
    results = by_name(summary)
    assert results["broken_csv_batch.yaml"]["status"] == "error"
    assert "'rows'" in results["broken_csv_batch.yaml"]["error"]
    assert results["orders_csv_batch.yaml"]["status"] == "success"
    assert (folder / "orders.csv").exists()


def test_a_file_with_no_matching_generator_is_reported_as_an_error(tmp_path):
    configs = real_configs()
    configs["orders_orc_batch.yaml"] = {"x": 1}
    folder = write_configs(tmp_path / "configs", configs)

    summary = run_directory(str(folder), seed=1)

    result = by_name(summary)["orders_orc_batch.yaml"]
    assert summary["failed"] == 1
    assert result["status"] == "error"
    assert result["datatype"] is None
    assert "no generator matches" in result["error"]
    assert by_name(summary)["orders_csv_batch.yaml"]["status"] == "success"


def test_an_empty_folder_is_an_error(tmp_path):
    summary = run_directory(str(tmp_path), seed=1)

    assert summary["status"] == "error"
    assert summary["total"] == 0
    assert "no config files" in summary["error"]


def test_run_directory_rejects_a_missing_folder(tmp_path):
    with pytest.raises(NotADirectoryError):
        run_directory(str(tmp_path / "missing"))


def test_run_files_runs_only_the_named_files(configs_dir):
    summary = run_files([configs_dir / "orders_csv_batch.yaml"], seed=1)

    assert summary["total"] == 1
    assert (configs_dir / "orders.csv").exists()
    assert not (configs_dir / "orders.json").exists()


def test_a_custom_registry_replaces_the_default(tmp_path):
    folder = write_configs(tmp_path / "configs", {"a_fake_ok.yaml": {}, "b_fake_raise.yaml": {}})

    summary = run_directory(str(folder), seed=3, registry=FAKE_REGISTRY)

    results = by_name(summary)
    assert results["a_fake_ok.yaml"]["status"] == "success"
    assert results["a_fake_ok.yaml"]["seed"] == 3
    assert results["b_fake_raise.yaml"]["status"] == "error"


def test_the_default_registry_lists_every_generator():
    from coordinator.registry import REGISTRY

    root = Path(__file__).resolve().parents[2]
    generators = {path.name for path in root.iterdir() if (path / "api.py").exists() and path.name != "coordinator"}

    assert set(REGISTRY) == generators
    assert all(module == f"{name}.api" for name, module in REGISTRY.items())


def test_format_report_lists_each_job_and_the_totals(configs_dir):
    configs = real_configs()
    configs["broken_csv_batch.yaml"] = {"output": {"path": "broken.csv"}, "rows": 0, "columns": []}
    folder = write_configs(configs_dir.parent / "mixed", configs)

    text = format_report(run_directory(str(folder), seed=4))

    lines = text.splitlines()
    assert lines[0].startswith("seed 4 | 6 jobs | 5 succeeded | 1 failed")
    assert len(lines) == 7
    assert any(line.startswith("ok") and "orders_csv_batch.yaml" in line and "20 rows" in line for line in lines)
    assert any(line.startswith("FAIL") and "broken_csv_batch.yaml" in line for line in lines)


def test_format_report_for_an_empty_run_shows_the_reason(tmp_path):
    text = format_report(run_directory(str(tmp_path), seed=1))

    assert "0 jobs" in text
    assert "no config files" in text


def test_cli_runs_a_folder_and_prints_the_report(configs_dir, capsys):
    code = main(["--configs-dir", str(configs_dir), "--seed", "8"])

    out = capsys.readouterr().out
    assert code == 0
    assert out.splitlines()[0].startswith("seed 8 | 5 jobs | 5 succeeded | 0 failed")


def test_cli_exits_with_1_when_a_job_fails(tmp_path, capsys):
    configs = real_configs()
    configs["broken_csv_batch.yaml"] = {"output": {"path": "broken.csv"}, "rows": 0, "columns": []}
    folder = write_configs(tmp_path / "configs", configs)

    code = main(["--configs-dir", str(folder), "--seed", "1"])

    assert code == 1
    assert "FAIL" in capsys.readouterr().out


def test_cli_runs_single_files_and_repeats(configs_dir, capsys):
    code = main([
        "--config", str(configs_dir / "orders_csv_batch.yaml"),
        "--config", str(configs_dir / "orders_json_batch.yaml"),
        "--seed", "2",
    ])

    assert code == 0
    assert "2 jobs" in capsys.readouterr().out
    assert (configs_dir / "orders.csv").exists()
    assert (configs_dir / "orders.json").exists()
    assert not (configs_dir / "shop.db").exists()


def test_cli_json_output_is_parseable(configs_dir, capsys):
    code = main(["--configs-dir", str(configs_dir), "--seed", "6", "--json"])

    summary = json.loads(capsys.readouterr().out)
    assert code == 0
    assert summary["seed"] == 6
    assert summary["total"] == 5
    assert len(summary["results"]) == 5


def test_cli_exits_with_2_for_a_missing_folder(tmp_path, capsys):
    code = main(["--configs-dir", str(tmp_path / "missing")])

    assert code == 2
    assert "NotADirectoryError" in capsys.readouterr().out


def test_cli_exits_with_2_for_an_empty_folder(tmp_path, capsys):
    code = main(["--configs-dir", str(tmp_path)])

    assert code == 2
    assert "no config files" in capsys.readouterr().out


def test_cli_exits_with_2_for_invalid_workers(configs_dir, capsys):
    code = main(["--configs-dir", str(configs_dir), "--workers", "0"])

    assert code == 2
    assert "workers" in capsys.readouterr().out


def test_cli_needs_exactly_one_source(configs_dir):
    with pytest.raises(SystemExit) as none_given:
        main([])
    with pytest.raises(SystemExit) as both_given:
        main(["--configs-dir", str(configs_dir), "--config", str(configs_dir / "orders_csv_batch.yaml")])

    assert none_given.value.code == 2
    assert both_given.value.code == 2


def test_a_batch_config_written_by_the_helper_is_a_valid_yaml_mapping(tmp_path):
    folder = write_configs(tmp_path, {"x_csv_batch.yaml": batch_config({"path": "x.csv"})})

    assert yaml.safe_load((folder / "x_csv_batch.yaml").read_text())["rows"] == 20


def http_config(port_file: str) -> dict:
    return {
        "server": {"port_file": port_file},
        "rate": 0,
        "events": 7,
        "duration": 20,
        "stop_after_clients": 1,
        "columns": COLUMNS,
    }


def wait_for_port(port_file: Path) -> int:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if port_file.exists():
            return int(port_file.read_text())
        time.sleep(0.02)
    raise TimeoutError(f"{port_file} was never written")


def test_http_streams_serve_clients_while_the_coordinator_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    configs = {
        "alpha_http_stream.yaml": http_config("alpha.port"),
        "beta_http_stream.yaml": http_config("beta.port"),
        "orders_csv_batch.yaml": batch_config({"path": "orders.csv"}),
    }
    folder = write_configs(tmp_path / "configs", configs)
    summary = {}
    thread = threading.Thread(
        target=lambda: summary.update(run_directory(str(folder), seed=3, workers=3))
    )
    thread.start()

    ports = [wait_for_port(folder / "alpha.port"), wait_for_port(folder / "beta.port")]
    bodies = []
    for port in ports:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/events", timeout=5) as response:
            bodies.append(response.read().decode().splitlines())
    thread.join(timeout=20)

    assert ports[0] != ports[1]
    assert [len(lines) for lines in bodies] == [7, 7]
    assert summary["status"] == "success"
    results = by_name(summary)
    assert results["alpha_http_stream.yaml"]["rows"] == 7
    assert results["beta_http_stream.yaml"]["rows"] == 7
    assert results["orders_csv_batch.yaml"]["status"] == "success"


def test_a_busy_configured_port_fails_only_that_job(tmp_path):
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        busy = holder.getsockname()[1]
        configs = {
            "busy_http_stream.yaml": {**http_config("busy.port"), "server": {"port": busy}},
            "orders_csv_batch.yaml": batch_config({"path": "orders.csv"}),
        }
        folder = write_configs(tmp_path / "configs", configs)

        summary = run_directory(str(folder), seed=3)

    results = by_name(summary)
    assert results["busy_http_stream.yaml"]["status"] == "error"
    assert f"port {busy} is already in use" in results["busy_http_stream.yaml"]["error"]
    assert results["orders_csv_batch.yaml"]["status"] == "success"
    assert summary["failed"] == 1
