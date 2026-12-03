from pathlib import Path

from schema_comparator.readers.base import BaseReader
from schema_comparator.readers.contract import SUFFIX, ContractReader
from schema_comparator.readers.file_scraper import FileScraperReader
from schema_comparator.readers.mysql import MySQLReader
from schema_comparator.readers.postgres import PostgresReader
from schema_comparator.readers.sqlite import SQLiteReader

_SQLITE_SUFFIXES = {".db", ".sqlite", ".sqlite3"}


def get_reader(source: str) -> BaseReader:
    """Pick a reader from a database URL, a scraper output folder, or a file name."""
    lowered = source.lower()
    if lowered.startswith(("mysql://", "mysql+pymysql://")):
        return MySQLReader(source)
    if lowered.startswith(("postgresql://", "postgres://")):
        return PostgresReader(source)
    if Path(source).is_dir():
        return FileScraperReader(source)
    if lowered.endswith(SUFFIX):
        return ContractReader(source)
    if Path(lowered).suffix in _SQLITE_SUFFIXES:
        return SQLiteReader(source)
    raise ValueError(
        f"Unsupported source: {source}. Pass a database, a File Schema Scraper output folder, or a {SUFFIX} contract."
    )
