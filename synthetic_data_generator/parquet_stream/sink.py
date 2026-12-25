import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


def next_part_number(directory: Path) -> int:
    numbers = []
    for path in directory.glob("part_*.parquet"):
        suffix = path.stem.split("_", 1)[1]
        if suffix.isdigit():
            numbers.append(int(suffix))
    return max(numbers, default=0) + 1


def write_part(
    directory: Path, number: int, rows: list[list], schema: pa.Schema, compression: str
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    final_path = directory / f"part_{number:06d}.parquet"
    temp_path = directory / f".{final_path.name}.tmp"

    try:
        pq.write_table(_to_table(rows, schema), str(temp_path), compression=compression)
        os.replace(temp_path, final_path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise

    return final_path


def _to_table(rows: list[list], schema: pa.Schema) -> pa.Table:
    columns = [
        pa.array(list(values), type=schema.field(index).type)
        for index, values in enumerate(zip(*rows))
    ]
    return pa.Table.from_arrays(columns, schema=schema)
