from pathlib import Path

from schema_comparator.diff import diff_schemas
from schema_comparator.readers import get_reader
from schema_comparator.report import changes_markdown, schema_markdown
from schema_comparator.store import HistoryStore
from schema_comparator.tracker import capture

DATA = Path(__file__).parent / "data"
OLD, NEW = str(DATA / "hr_v1.db"), str(DATA / "hr_v2.db")

changes = diff_schemas(get_reader(OLD).read_schema(), get_reader(NEW).read_schema())
print(changes_markdown("Old vs new", [(None, c) for c in changes]))

with HistoryStore(":memory:") as store:
    reader = get_reader(OLD)
    capture(reader, store, "2026-01-01")
    snapshot = store.latest_snapshot(reader.name)
    print(schema_markdown("Captured schema", store.load_schema(snapshot["id"])))
