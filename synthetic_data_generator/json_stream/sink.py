import urllib.request
from contextlib import contextmanager
from typing import Callable, Iterator

from .config import OutputConfig

Emit = Callable[[str], None]


@contextmanager
def open_sink(output: OutputConfig) -> Iterator[Emit]:
    if output.type == "file":
        output.path.parent.mkdir(parents=True, exist_ok=True)
        with output.path.open("a", encoding="utf-8") as handle:
            yield lambda line: _write_line(handle, line)
    elif output.type == "http":
        yield lambda line: _post(output.url, line)
    else:
        yield _print_line


def _write_line(handle, line: str) -> None:
    handle.write(line + "\n")
    handle.flush()


def _print_line(line: str) -> None:
    print(line, flush=True)


def _post(url: str, line: str) -> None:
    request = urllib.request.Request(
        url,
        data=line.encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        response.read()
