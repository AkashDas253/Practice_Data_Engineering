import sqlite3
from datetime import datetime, timezone

from schema_comparator.diff import Change
from schema_comparator.models import Column, Schema

DDL = """
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    fingerprint TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS snapshot_columns (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    table_name TEXT NOT NULL,
    column_name TEXT NOT NULL,
    position INTEGER NOT NULL,
    raw_type TEXT NOT NULL,
    norm_type TEXT NOT NULL,
    nullable INTEGER NOT NULL,
    is_key INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    kind TEXT NOT NULL,
    table_name TEXT NOT NULL,
    column_name TEXT,
    old_value TEXT,
    new_value TEXT,
    breaking INTEGER NOT NULL,
    message TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snapshots_source ON snapshots(source, captured_at, id);
CREATE INDEX IF NOT EXISTS idx_columns_snapshot ON snapshot_columns(snapshot_id);
CREATE INDEX IF NOT EXISTS idx_changes_snapshot ON changes(snapshot_id);
"""


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0).isoformat()


def normalize_timestamp(value: str, end_of_day: bool = False) -> str:
    """Parse an ISO date or datetime into a naive UTC ISO string."""
    text = value.strip()
    if len(text) == 10:
        text += "T23:59:59" if end_of_day else "T00:00:00"
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed.replace(microsecond=0).isoformat()


class HistoryStore:
    """SQLite file holding schema snapshots and the changes between them."""

    def __init__(self, path: str):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(DDL)

    def __enter__(self) -> "HistoryStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self.conn.close()

    def latest_snapshot(self, source: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM snapshots WHERE source = ? ORDER BY captured_at DESC, id DESC LIMIT 1", (source,)
        ).fetchone()

    def snapshot_at(self, source: str, at: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM snapshots WHERE source = ? AND captured_at <= ? ORDER BY captured_at DESC, id DESC LIMIT 1",
            (source, at),
        ).fetchone()

    def load_schema(self, snapshot_id: int) -> Schema:
        rows = self.conn.execute(
            "SELECT * FROM snapshot_columns WHERE snapshot_id = ? ORDER BY table_name, position", (snapshot_id,)
        )
        schema: Schema = {}
        for row in rows:
            schema.setdefault(row["table_name"], []).append(
                Column(
                    row["table_name"], row["column_name"], row["position"], row["raw_type"],
                    row["norm_type"], bool(row["nullable"]), bool(row["is_key"]),
                )
            )
        return schema

    def save_snapshot(
        self, source: str, schema: Schema, fingerprint: str, changes: list[Change], captured_at: str
    ) -> int:
        with self.conn:
            cursor = self.conn.execute(
                "INSERT INTO snapshots (source, captured_at, fingerprint) VALUES (?, ?, ?)",
                (source, captured_at, fingerprint),
            )
            snapshot_id = cursor.lastrowid
            self.conn.executemany(
                "INSERT INTO snapshot_columns VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (snapshot_id, c.table, c.name, c.position, c.raw_type, c.norm_type, int(c.nullable), int(c.is_key))
                    for columns in schema.values()
                    for c in columns
                ],
            )
            self.conn.executemany(
                "INSERT INTO changes (snapshot_id, kind, table_name, column_name, old_value, new_value, breaking, message) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (snapshot_id, c.kind, c.table, c.column, c.old, c.new, int(c.breaking), c.message)
                    for c in changes
                ],
            )
        return snapshot_id

    def list_changes(self, source: str, breaking_only: bool = False) -> list[tuple[str, Change]]:
        query = (
            "SELECT s.captured_at, c.* FROM changes c JOIN snapshots s ON s.id = c.snapshot_id "
            "WHERE s.source = ?"
        )
        if breaking_only:
            query += " AND c.breaking = 1"
        query += " ORDER BY s.captured_at, s.id, c.id"
        return [
            (
                row["captured_at"],
                Change(
                    row["kind"], row["table_name"], row["column_name"], row["old_value"],
                    row["new_value"], bool(row["breaking"]), row["message"],
                ),
            )
            for row in self.conn.execute(query, (source,))
        ]
