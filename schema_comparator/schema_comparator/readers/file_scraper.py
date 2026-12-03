import json
from pathlib import Path, PurePosixPath, PureWindowsPath

from schema_comparator.models import Column, Schema
from schema_comparator.readers.base import BaseReader
from schema_comparator.typemap import normalize_type

MASTER_GLOB = "*/master/master_*.schema.json"


class FileScraperReader(BaseReader):
    """Reads the output folder of File Schema Scraper; each scanned file with fields becomes a table.

    Nullability is observed from sample data, not declared, so every field is treated as nullable.
    """

    @property
    def name(self) -> str:
        return str(Path(self.source).resolve())

    def read_schema(self) -> Schema:
        folder = Path(self.source)
        if not folder.is_dir():
            raise FileNotFoundError(f"Folder not found: {self.source}")

        masters = [load_master(path) for path in sorted(folder.glob(MASTER_GLOB))]
        if not masters:
            raise ValueError(
                f"No File Schema Scraper master contracts found in {folder.name}. "
                "Run the scraper's scan and aggregate commands first."
            )

        entries = [
            (file["file_path"], master["fields"])
            for master in masters
            for file in master["files"]
            if master["fields"]
        ]
        names = table_names([path for path, _ in entries])

        schema: Schema = {}
        for table, (_, fields) in zip(names, entries):
            if table in schema:
                raise ValueError(f"Two scanned files map to the table `{table}`")
            schema[table] = [
                Column(table, field["name"], position, field["type"], normalize_type(field["type"]), True)
                for position, field in enumerate(fields, start=1)
            ]
        return schema


def load_master(path: Path) -> dict:
    try:
        master = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path.name}: {exc}") from exc
    if not isinstance(master, dict) or not isinstance(master.get("fields"), list) or not isinstance(
        master.get("files"), list
    ):
        raise ValueError(f"{path.name} is not a File Schema Scraper master contract")
    return master


def table_names(paths: list[str]) -> list[str]:
    """Use file names as table names; fall back to paths relative to the shared folder when names repeat."""
    pure = [PureWindowsPath(p) if "\\" in p else PurePosixPath(p) for p in paths]
    names = [p.name for p in pure]
    if len(set(names)) == len(names):
        return names

    shared = 0
    for group in zip(*(p.parent.parts for p in pure)):
        if len(set(group)) != 1:
            break
        shared += 1
    return ["/".join(p.parts[shared:]) for p in pure]
