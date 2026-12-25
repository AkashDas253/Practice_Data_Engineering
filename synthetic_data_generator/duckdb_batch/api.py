import random
import time

from .config import load_config
from .engine import generate_batches


def run(yaml_path: str, seed: int | None = None) -> dict:
    started = time.perf_counter()
    used_seed = seed
    output = ""
    table = ""
    try:
        config = load_config(yaml_path)
        output, table = str(config.path), config.table
        used_seed = _resolve_seed(config.seed, seed)

        from .sink import write_table

        rows = write_table(config, generate_batches(config, used_seed))
    except Exception as error:
        return _result("error", 0, output, table, used_seed, started, f"{type(error).__name__}: {error}")
    return _result("success", rows, output, table, used_seed, started, None)


def _resolve_seed(yaml_seed: int | None, caller_seed: int | None) -> int:
    if yaml_seed is not None:
        return yaml_seed
    if caller_seed is not None:
        return caller_seed
    return random.SystemRandom().randrange(2**32)


def _result(
    status: str,
    rows: int,
    output: str,
    table: str,
    seed: int | None,
    started: float,
    error: str | None,
) -> dict:
    return {
        "status": status,
        "rows": rows,
        "output": output,
        "table": table,
        "seed": seed,
        "seconds": round(time.perf_counter() - started, 3),
        "error": error,
    }
