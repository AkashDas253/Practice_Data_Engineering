import random
import sys
import time
from pathlib import Path

from .config import load_config
from .engine import build_event_maker
from .server import StreamServer


def run(yaml_path: str, seed: int | None = None) -> dict:
    started = time.perf_counter()
    used_seed = seed
    server = None
    port_file = None
    try:
        config = load_config(yaml_path)
        used_seed = _resolve_seed(config.seed, seed)
        build_event_maker(config, used_seed)
        server = StreamServer(config, used_seed)
        port_file = config.server.port_file
        _announce(server, port_file)
        server.serve()
    except Exception as error:
        return _result("error", server, used_seed, started, f"{type(error).__name__}: {error}")
    finally:
        if port_file is not None:
            port_file.unlink(missing_ok=True)
    return _result("success", server, used_seed, started, None)


def _announce(server: StreamServer, port_file: Path | None) -> None:
    print(f"listening on {server.url}", file=sys.stderr, flush=True)
    if port_file is not None:
        port_file.parent.mkdir(parents=True, exist_ok=True)
        pending = port_file.with_name(port_file.name + ".tmp")
        pending.write_text(str(server.port), encoding="utf-8")
        pending.replace(port_file)


def _resolve_seed(yaml_seed: int | None, caller_seed: int | None) -> int:
    if yaml_seed is not None:
        return yaml_seed
    if caller_seed is not None:
        return caller_seed
    return random.SystemRandom().randrange(2**32)


def _result(
    status: str, server: StreamServer | None, seed: int | None, started: float, error: str | None
) -> dict:
    return {
        "status": status,
        "rows": server.events_sent if server else 0,
        "output": server.url if server else "",
        "seed": seed,
        "seconds": round(time.perf_counter() - started, 3),
        "error": error,
        "port": server.port if server else None,
        "clients": server.clients_served if server else 0,
    }
