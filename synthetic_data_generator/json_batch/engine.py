import random
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Callable, Iterator

from .config import ColumnConfig, JsonConfig

ValueMaker = Callable[[int], Any]


def generate_batches(config: JsonConfig, seed: int) -> Iterator[list[dict]]:
    rng = random.Random(seed)
    makers = [(column.name, _build_column(column, rng)) for column in config.columns]
    return _batches(config, makers)


def _batches(config: JsonConfig, makers: list[tuple[str, ValueMaker]]) -> Iterator[list[dict]]:
    for start in range(0, config.rows, config.batch_size):
        stop = min(start + config.batch_size, config.rows)
        yield [{name: make(index) for name, make in makers} for index in range(start, stop)]


def _build_column(column: ColumnConfig, rng: random.Random) -> ValueMaker:
    builder = COLUMN_TYPES.get(column.type)
    if builder is None:
        raise ValueError(f"column '{column.name}': unknown type '{column.type}'")
    try:
        maker = builder(column.options, rng)
    except KeyError as missing:
        raise ValueError(f"column '{column.name}': missing option {missing}") from None
    return _with_nulls(maker, column.null_rate, rng)


def _with_nulls(maker: ValueMaker, null_rate: float, rng: random.Random) -> ValueMaker:
    if null_rate == 0:
        return maker
    return lambda index: None if rng.random() < null_rate else maker(index)


def _sequence(options: dict, rng: random.Random) -> ValueMaker:
    start = options.get("start", 1)
    step = options.get("step", 1)
    return lambda index: start + index * step


def _integer(options: dict, rng: random.Random) -> ValueMaker:
    low, high = options["min"], options["max"]
    return lambda index: rng.randint(low, high)


def _float(options: dict, rng: random.Random) -> ValueMaker:
    low, high = options["min"], options["max"]
    decimals = options.get("decimals", 2)
    return lambda index: round(rng.uniform(low, high), decimals)


def _category(options: dict, rng: random.Random) -> ValueMaker:
    values = options["values"]
    weights = options.get("weights")
    return lambda index: rng.choices(values, weights=weights)[0]


def _boolean(options: dict, rng: random.Random) -> ValueMaker:
    true_rate = options.get("true_rate", 0.5)
    return lambda index: rng.random() < true_rate


def _uuid(options: dict, rng: random.Random) -> ValueMaker:
    return lambda index: str(uuid.UUID(int=rng.getrandbits(128), version=4))


def _date(options: dict, rng: random.Random) -> ValueMaker:
    start = _to_datetime(options["start"]).date()
    days = (_to_datetime(options["end"]).date() - start).days
    return lambda index: (start + timedelta(days=rng.randint(0, days))).isoformat()


def _timestamp(options: dict, rng: random.Random) -> ValueMaker:
    start = _to_datetime(options["start"])
    seconds = int((_to_datetime(options["end"]) - start).total_seconds())
    return lambda index: (start + timedelta(seconds=rng.randint(0, seconds))).isoformat(sep=" ")


def _to_datetime(value) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    return datetime.fromisoformat(str(value))


COLUMN_TYPES: dict[str, Callable[[dict, random.Random], ValueMaker]] = {
    "sequence": _sequence,
    "int": _integer,
    "float": _float,
    "category": _category,
    "bool": _boolean,
    "uuid": _uuid,
    "date": _date,
    "timestamp": _timestamp,
}
