import time
from itertools import count
from typing import Callable, Iterator


def pace(
    limit: int | None,
    rate: float,
    duration: float | None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[int]:
    start = clock()
    interval = 1 / rate if rate else 0.0
    indexes = range(limit) if limit is not None else count()

    for index in indexes:
        due = start + index * interval
        if duration is not None and max(due, clock()) - start >= duration:
            return
        wait = due - clock()
        if wait > 0:
            sleep(wait)
        yield index
