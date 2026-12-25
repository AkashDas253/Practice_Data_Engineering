import random
import time

from .config import load_config
from .engine import generate_batches
from .sink import write_json


def run(yaml_path: str, seed: int | None = None) -> dict:
    started = time.perf_counter()
    used_seed = seed
    try:
        config = load_config(yaml_path)
        used_seed = _resolve_seed(config.seed, seed)
        rows = write_json(config, generate_batches(config, used_seed))
    except Exception as error:
        return _result("error", 0, "", used_seed, started, f"{type(error).__name__}: {error}")
    return _result("success", rows, str(config.path), used_seed, started, None)


def _resolve_seed(yaml_seed: int | None, caller_seed: int | None) -> int:
    if yaml_seed is not None:
        return yaml_seed
    if caller_seed is not None:
        return caller_seed
    return random.SystemRandom().randrange(2**32)


def _result(
    status: str, rows: int, output: str, seed: int | None, started: float, error: str | None
) -> dict:
    return {
        "status": status,
        "rows": rows,
        "output": output,
        "seed": seed,
        "seconds": round(time.perf_counter() - started, 3),
        "error": error,
    }
