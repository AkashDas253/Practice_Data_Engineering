import random
import time
from pathlib import Path

from .registry import REGISTRY
from .runner import build_jobs, resolve_workers, run_jobs
from .scanner import find_configs


def run_directory(
    directory: str,
    seed: int | None = None,
    workers: int | None = None,
    registry: dict[str, str] | None = None,
) -> dict:
    return run_files(find_configs(directory), seed, workers, registry)


def run_files(
    configs: list,
    seed: int | None = None,
    workers: int | None = None,
    registry: dict[str, str] | None = None,
) -> dict:
    started = time.perf_counter()
    used_seed = seed if seed is not None else random.SystemRandom().randrange(2**32)
    jobs = build_jobs([Path(config) for config in configs], REGISTRY if registry is None else registry, used_seed)
    results = run_jobs(jobs, resolve_workers(workers, len(jobs)))
    return _summary(results, used_seed, started)


def _summary(results: list[dict], seed: int, started: float) -> dict:
    failed = sum(1 for result in results if result["status"] != "success")
    return {
        "status": "success" if results and failed == 0 else "error",
        "seed": seed,
        "total": len(results),
        "succeeded": len(results) - failed,
        "failed": failed,
        "seconds": round(time.perf_counter() - started, 3),
        "error": None if results else "no config files to run",
        "results": results,
    }
