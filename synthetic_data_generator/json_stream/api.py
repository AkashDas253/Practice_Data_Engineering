import json
import random
import time

from .config import OutputConfig, load_config
from .engine import build_event_maker
from .pacing import pace
from .sink import open_sink


def run(yaml_path: str, seed: int | None = None) -> dict:
    started = time.perf_counter()
    used_seed = seed
    output = ""
    sent = 0
    try:
        config = load_config(yaml_path)
        output = _describe(config.output)
        used_seed = _resolve_seed(config.seed, seed)
        make_event = build_event_maker(config, used_seed)
        with open_sink(config.output) as emit:
            for index in pace(config.events, config.rate, config.duration):
                emit(json.dumps(make_event(index), separators=(",", ":")))
                sent += 1
    except Exception as error:
        return _result("error", sent, output, used_seed, started, f"{type(error).__name__}: {error}")
    return _result("success", sent, output, used_seed, started, None)


def _describe(output: OutputConfig) -> str:
    if output.type == "file":
        return str(output.path)
    if output.type == "http":
        return output.url
    return "stdout"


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
