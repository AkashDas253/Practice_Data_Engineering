from pathlib import Path
from typing import Iterable

YAML_SUFFIXES = (".yaml", ".yml")


def find_configs(directory: str) -> list[Path]:
    folder = Path(directory)
    if not folder.is_dir():
        raise NotADirectoryError(f"not a folder: {folder}")
    return sorted(
        path
        for path in folder.iterdir()
        if path.is_file() and path.suffix in YAML_SUFFIXES and not path.name.startswith(".")
    )


def match_datatype(path: Path, datatypes: Iterable[str]) -> str | None:
    matches = [
        datatype
        for datatype in datatypes
        if path.stem.endswith("_" + datatype) and len(path.stem) > len(datatype) + 1
    ]
    return max(matches, key=len, default=None)
