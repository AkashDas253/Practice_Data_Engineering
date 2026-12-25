import os
from typing import Iterable

import pyarrow as pa
import pyarrow.parquet as pq

from .config import ParquetConfig


def write_parquet(config: ParquetConfig, schema: pa.Schema, batches: Iterable[list[list]]) -> int:
    config.path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = config.path.with_name(config.path.name + ".tmp")
    rows_written = 0

    try:
        with pq.ParquetWriter(str(temp_path), schema, compression=config.compression) as writer:
            for batch in batches:
                writer.write_table(_to_table(batch, schema))
                rows_written += len(batch)
        os.replace(temp_path, config.path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise

    return rows_written


def _to_table(batch: list[list], schema: pa.Schema) -> pa.Table:
    columns = [
        pa.array(list(values), type=schema.field(index).type)
        for index, values in enumerate(zip(*batch))
    ]
    return pa.Table.from_arrays(columns, schema=schema)
