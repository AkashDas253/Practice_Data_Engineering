import csv
import os
from typing import Iterable

from .config import CsvConfig


def write_csv(config: CsvConfig, batches: Iterable[list[list]]) -> int:
    config.path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = config.path.with_name(config.path.name + ".tmp")
    rows_written = 0

    try:
        with temp_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, delimiter=config.delimiter)
            if config.header:
                writer.writerow([column.name for column in config.columns])
            for batch in batches:
                writer.writerows(batch)
                rows_written += len(batch)
        os.replace(temp_path, config.path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise

    return rows_written
