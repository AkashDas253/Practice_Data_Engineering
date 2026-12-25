import importlib
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import NamedTuple

from .scanner import match_datatype


class Job(NamedTuple):
    config: str
    datatype: str | None
    module: str | None
    seed: int
    error: str | None = None


def build_jobs(configs: list[Path], registry: dict[str, str], seed: int) -> list[Job]:
    jobs = []
    for config in configs:
        datatype = match_datatype(config, registry)
        if datatype is None:
            known = ", ".join(sorted(registry))
            error = f"no generator matches the file name; it must end with _<type>, known types: {known}"
            jobs.append(Job(str(config), None, None, seed, error))
        else:
            jobs.append(Job(str(config), datatype, registry[datatype], seed))
    return jobs


def resolve_workers(workers: int | None, job_count: int) -> int:
    if workers is None:
        return max(1, min(job_count, os.cpu_count() or 1))
    if not isinstance(workers, int) or isinstance(workers, bool) or workers < 1:
        raise ValueError("workers must be a positive integer")
    return workers


def execute_job(job: Job) -> dict:
    base = {"config": job.config, "datatype": job.datatype}
    if job.module is None:
        return {**base, **_failure(job.seed, job.error)}

    started = time.perf_counter()
    try:
        result = importlib.import_module(job.module).run(job.config, job.seed)
        if not isinstance(result, dict) or "status" not in result:
            raise TypeError("generator did not return a result dict with a status")
    except Exception as error:
        message = f"{type(error).__name__}: {error}"
        return {**base, **_failure(job.seed, message, time.perf_counter() - started)}
    return {**base, **result}


def run_jobs(jobs: list[Job], workers: int) -> list[dict]:
    if workers == 1 or len(jobs) <= 1:
        return [execute_job(job) for job in jobs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(execute_job, jobs))


def _failure(seed: int, message: str, seconds: float = 0.0) -> dict:
    return {
        "status": "error",
        "rows": 0,
        "output": "",
        "seed": seed,
        "seconds": round(seconds, 3),
        "error": message,
    }
