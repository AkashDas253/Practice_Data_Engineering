from abc import ABC, abstractmethod

from schema_comparator.models import Schema


class BaseReader(ABC):
    """Reads the schema of one source into the common Schema model."""

    def __init__(self, source: str):
        self.source = source

    @property
    @abstractmethod
    def name(self) -> str:
        """Stable identifier used to key snapshots; never contains credentials."""

    @abstractmethod
    def read_schema(self) -> Schema:
        """Return every table (or sheet) of the source with its columns."""
