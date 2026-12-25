import json
import random
import time

from .config import StreamConfig, load_config
from .engine import build_event_maker
from .pacing import pace
from .sink import Delivery, create_producer, send


def run(yaml_path: str, seed: int | None = None) -> dict:
    started = time.perf_counter()
    used_seed = seed
    output = ""
    delivery = Delivery()
    try:
        config = load_config(yaml_path)
        output = f"kafka://{config.bootstrap_servers}/{config.topic}"
        used_seed = _resolve_seed(config.seed, seed)
        make_event = build_event_maker(config, used_seed)
        producer = create_producer(config)

        for index in pace(config.events, config.rate, config.duration):
            event = make_event(index)
            value = json.dumps(event, separators=(",", ":"))
            send(producer, config.topic, _key(config, event), value, delivery.callback)
        undelivered = producer.flush(config.flush_timeout)
    except Exception as error:
        message = f"{type(error).__name__}: {error}"
        return _result("error", delivery.delivered, output, used_seed, started, message)

    problem = delivery.problem(undelivered, config.flush_timeout)
    if problem:
        return _result("error", delivery.delivered, output, used_seed, started, problem)
    return _result("success", delivery.delivered, output, used_seed, started, None)


def _key(config: StreamConfig, event: dict) -> str | None:
    if config.key_column is None or event[config.key_column] is None:
        return None
    return str(event[config.key_column])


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
