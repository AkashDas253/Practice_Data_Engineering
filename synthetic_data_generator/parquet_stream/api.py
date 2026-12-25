import random
import time

from .config import load_config
from .engine import build_row_maker
from .pacing import pace


def run(yaml_path: str, seed: int | None = None) -> dict:
    started = time.perf_counter()
    used_seed = seed
    output = ""
    rows_written = 0
    files = 0
    try:
        from .schema import build_schema
        from .sink import next_part_number, write_part

        config = load_config(yaml_path)
        output = str(config.directory)
        used_seed = _resolve_seed(config.seed, seed)
        make_row = build_row_maker(config, used_seed)
        schema = build_schema(config.columns)
        first_number = next_part_number(config.directory)

        buffer = []
        for index in pace(config.events, config.rate, config.duration):
            buffer.append(make_row(index))
            if len(buffer) == config.rows_per_file:
                write_part(config.directory, first_number + files, buffer, schema, config.compression)
                rows_written += len(buffer)
                files += 1
                buffer = []
        if buffer:
            write_part(config.directory, first_number + files, buffer, schema, config.compression)
            rows_written += len(buffer)
            files += 1
    except Exception as error:
        return _result(
            "error", rows_written, files, output, used_seed, started, f"{type(error).__name__}: {error}"
        )
    return _result("success", rows_written, files, output, used_seed, started, None)


def _resolve_seed(yaml_seed: int | None, caller_seed: int | None) -> int:
    if yaml_seed is not None:
        return yaml_seed
    if caller_seed is not None:
        return caller_seed
    return random.SystemRandom().randrange(2**32)


def _result(
    status: str,
    rows: int,
    files: int,
    output: str,
    seed: int | None,
    started: float,
    error: str | None,
) -> dict:
    return {
        "status": status,
        "rows": rows,
        "files": files,
        "output": output,
        "seed": seed,
        "seconds": round(time.perf_counter() - started, 3),
        "error": error,
    }
