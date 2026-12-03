import sqlite3

import pytest

from schema_comparator.readers import get_reader
from schema_comparator.store import HistoryStore, normalize_timestamp
from schema_comparator.tracker import capture


@pytest.fixture
def store(tmp_path):
    with HistoryStore(str(tmp_path / "history.db")) as opened:
        yield opened


def alter(path, *statements):
    conn = sqlite3.connect(path)
    for statement in statements:
        conn.execute(statement)
    conn.commit()
    conn.close()


def test_first_capture_is_baseline_without_changes(store, hr_v1):
    result = capture(get_reader(hr_v1), store, "2026-01-01")
    assert result.baseline and not result.changes
    assert store.list_changes(get_reader(hr_v1).name) == []


def test_capture_is_idempotent(store, hr_v1):
    reader = get_reader(hr_v1)
    first = capture(reader, store, "2026-01-01")
    second = capture(reader, store, "2026-01-02")
    assert second.unchanged and second.snapshot_id == first.snapshot_id
    assert store.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 1


def test_capture_records_changes_between_snapshots(store, hr_v1):
    reader = get_reader(hr_v1)
    capture(reader, store, "2026-01-01")
    alter(hr_v1, "ALTER TABLE employees ADD COLUMN hired DATE", "ALTER TABLE employees DROP COLUMN legacy_code")
    result = capture(reader, store, "2026-01-05")
    assert sorted(c.kind for c in result.changes) == ["COLUMN_ADDED", "COLUMN_DROPPED"]

    entries = store.list_changes(reader.name)
    assert {captured for captured, _ in entries} == {"2026-01-05T00:00:00"}
    assert [c.kind for _, c in store.list_changes(reader.name, breaking_only=True)] == ["COLUMN_DROPPED"]


def test_asof_returns_schema_at_that_time(store, hr_v1):
    reader = get_reader(hr_v1)
    capture(reader, store, "2026-01-01")
    alter(hr_v1, "ALTER TABLE employees ADD COLUMN hired DATE")
    capture(reader, store, "2026-02-01")

    before = store.snapshot_at(reader.name, normalize_timestamp("2026-01-15", end_of_day=True))
    after = store.snapshot_at(reader.name, normalize_timestamp("2026-02-01", end_of_day=True))
    assert "hired" not in {c.name for c in store.load_schema(before["id"])["employees"]}
    assert "hired" in {c.name for c in store.load_schema(after["id"])["employees"]}
    assert store.snapshot_at(reader.name, "2025-12-31T23:59:59") is None


def test_capture_rejects_time_before_latest_snapshot(store, hr_v1):
    reader = get_reader(hr_v1)
    capture(reader, store, "2026-02-01")
    alter(hr_v1, "ALTER TABLE employees ADD COLUMN hired DATE")
    with pytest.raises(ValueError):
        capture(reader, store, "2026-01-01")


def test_sources_are_tracked_independently(store, hr_v1, hr_v2):
    capture(get_reader(hr_v1), store, "2026-01-01")
    capture(get_reader(hr_v2), store, "2026-01-01")
    assert store.latest_snapshot(get_reader(hr_v1).name)["id"] != store.latest_snapshot(get_reader(hr_v2).name)["id"]


def test_loaded_schema_round_trips(store, hr_v1):
    reader = get_reader(hr_v1)
    result = capture(reader, store, "2026-01-01")
    assert store.load_schema(result.snapshot_id) == reader.read_schema()


def test_normalize_timestamp():
    assert normalize_timestamp("2026-01-15") == "2026-01-15T00:00:00"
    assert normalize_timestamp("2026-01-15", end_of_day=True) == "2026-01-15T23:59:59"
    assert normalize_timestamp("2026-01-15T10:00:00+05:30") == "2026-01-15T04:30:00"
    assert normalize_timestamp("2026-01-15T10:00:00Z") == "2026-01-15T10:00:00"
    with pytest.raises(ValueError):
        normalize_timestamp("not a date")
