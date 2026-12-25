from pathlib import Path

import pytest

from coordinator.runner import Job, build_jobs, execute_job, resolve_workers, run_jobs

OK = "coordinator.tests.fakes_ok"
RAISE = "coordinator.tests.fakes_raise"
INVALID = "coordinator.tests.fakes_invalid"
REGISTRY = {"fake_ok": OK, "fake_raise": RAISE, "fake_invalid": INVALID}


def test_build_jobs_maps_each_file_to_its_generator():
    configs = [Path("/x/a_fake_ok.yaml"), Path("/x/b_fake_raise.yaml")]

    jobs = build_jobs(configs, REGISTRY, seed=5)

    assert jobs == [
        Job(str(configs[0]), "fake_ok", OK, 5),
        Job(str(configs[1]), "fake_raise", RAISE, 5),
    ]


def test_build_jobs_marks_unmatched_files_with_an_error():
    jobs = build_jobs([Path("/x/stray.yaml")], REGISTRY, seed=5)

    assert jobs[0].module is None
    assert jobs[0].datatype is None
    assert "no generator matches" in jobs[0].error
    assert "fake_ok" in jobs[0].error


def test_execute_job_merges_the_generator_result_and_passes_the_seed():
    result = execute_job(Job("/x/a_fake_ok.yaml", "fake_ok", OK, 42))

    assert result["config"] == "/x/a_fake_ok.yaml"
    assert result["datatype"] == "fake_ok"
    assert result["status"] == "success"
    assert result["seed"] == 42
    assert result["rows"] == 7


def test_execute_job_reports_an_unmatched_file_as_an_error():
    job = build_jobs([Path("/x/stray.yaml")], REGISTRY, seed=9)[0]

    result = execute_job(job)

    assert result["status"] == "error"
    assert result["datatype"] is None
    assert result["seed"] == 9
    assert "no generator matches" in result["error"]


def test_execute_job_catches_a_generator_that_raises():
    result = execute_job(Job("/x/a_fake_raise.yaml", "fake_raise", RAISE, 1))

    assert result["status"] == "error"
    assert "RuntimeError: generator exploded" in result["error"]
    assert result["datatype"] == "fake_raise"


def test_execute_job_rejects_a_result_that_is_not_a_dict():
    result = execute_job(Job("/x/a_fake_invalid.yaml", "fake_invalid", INVALID, 1))

    assert result["status"] == "error"
    assert "did not return a result dict" in result["error"]


def test_execute_job_catches_a_module_that_cannot_be_imported():
    result = execute_job(Job("/x/a_ghost.yaml", "ghost", "no_such_module.api", 1))

    assert result["status"] == "error"
    assert "ModuleNotFoundError" in result["error"]


@pytest.mark.parametrize("workers", [1, 2, 4])
def test_run_jobs_keeps_the_input_order_for_any_worker_count(workers):
    jobs = [Job(f"/x/{index}_fake_ok.yaml", "fake_ok", OK, index) for index in range(6)]

    results = run_jobs(jobs, workers)

    assert [result["config"] for result in results] == [job.config for job in jobs]
    assert [result["seed"] for result in results] == list(range(6))


def test_run_jobs_with_a_failing_job_still_runs_the_others_in_parallel():
    jobs = [
        Job("/x/a_fake_ok.yaml", "fake_ok", OK, 1),
        Job("/x/b_fake_raise.yaml", "fake_raise", RAISE, 1),
        Job("/x/c_fake_ok.yaml", "fake_ok", OK, 1),
    ]

    results = run_jobs(jobs, 3)

    assert [result["status"] for result in results] == ["success", "error", "success"]


def test_run_jobs_with_no_jobs_returns_nothing():
    assert run_jobs([], 4) == []


def test_resolve_workers_defaults_to_one_per_job_up_to_the_cpu_count():
    assert resolve_workers(None, 0) == 1
    assert 1 <= resolve_workers(None, 3) <= 3


def test_resolve_workers_accepts_an_explicit_count():
    assert resolve_workers(6, 2) == 6


@pytest.mark.parametrize("workers", [0, -1, "2", True, 1.5])
def test_resolve_workers_rejects_invalid_counts(workers):
    with pytest.raises(ValueError, match="workers"):
        resolve_workers(workers, 3)
