from dataclasses import dataclass, field

from schema_comparator.diff import Change, diff_schemas
from schema_comparator.models import fingerprint
from schema_comparator.readers.base import BaseReader
from schema_comparator.store import HistoryStore, normalize_timestamp, now_utc


@dataclass
class CaptureResult:
    snapshot_id: int
    baseline: bool = False
    unchanged: bool = False
    changes: list[Change] = field(default_factory=list)


def capture(reader: BaseReader, store: HistoryStore, at: str | None = None) -> CaptureResult:
    """Record the current schema of a source; does nothing when it has not changed."""
    captured_at = normalize_timestamp(at) if at else now_utc()
    schema = reader.read_schema()
    digest = fingerprint(schema)
    latest = store.latest_snapshot(reader.name)

    if latest is None:
        snapshot_id = store.save_snapshot(reader.name, schema, digest, [], captured_at)
        return CaptureResult(snapshot_id, baseline=True)

    if latest["fingerprint"] == digest:
        return CaptureResult(latest["id"], unchanged=True)

    if captured_at < latest["captured_at"]:
        raise ValueError(f"Snapshot time {captured_at} is earlier than the latest snapshot ({latest['captured_at']})")

    changes = diff_schemas(store.load_schema(latest["id"]), schema)
    snapshot_id = store.save_snapshot(reader.name, schema, digest, changes, captured_at)
    return CaptureResult(snapshot_id, changes=changes)
