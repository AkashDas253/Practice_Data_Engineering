import json
from pathlib import Path

from schema_comparator.contract import from_contract
from schema_comparator.models import Schema
from schema_comparator.readers.base import BaseReader

SUFFIX = ".schema.json"


class ContractReader(BaseReader):
    """Reads a schema supplied as a .schema.json contract, for example one produced by another tool."""

    @property
    def name(self) -> str:
        return str(Path(self.source).resolve())

    def read_schema(self) -> Schema:
        path = Path(self.source)
        if not path.is_file():
            raise FileNotFoundError(f"Contract file not found: {self.source}")
        try:
            document = json.loads(path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in {path.name}: {exc}") from exc
        return from_contract(document)
