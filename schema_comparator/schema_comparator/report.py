import json
from dataclasses import asdict

from schema_comparator.contract import to_contract
from schema_comparator.diff import Change
from schema_comparator.models import Schema


def _summary(changes: list[Change]) -> str:
    breaking = sum(1 for c in changes if c.breaking)
    return f"{len(changes)} change(s), {breaking} breaking"


def _line(change: Change) -> str:
    return f"- **BREAKING** {change.message}" if change.breaking else f"- {change.message}"


def changes_markdown(title: str, entries: list[tuple[str | None, Change]]) -> str:
    """Render changes as Markdown, grouped by capture time when one is given."""
    if not entries:
        return f"# {title}\n\nNo schema changes.\n"

    lines = [f"# {title}", "", _summary([c for _, c in entries]), ""]
    current = object()
    for captured_at, change in entries:
        if captured_at != current and captured_at is not None:
            lines += [f"## {captured_at}", ""]
        current = captured_at
        lines.append(_line(change))
    return "\n".join(lines) + "\n"


def schema_markdown(title: str, schema: Schema) -> str:
    """Render a schema as one Markdown table per source table."""
    lines = [f"# {title}", ""]
    if not schema:
        lines.append("No tables.")
    for table in sorted(schema):
        lines += [f"## {table}", "", "| Column | Type | Nullable | Key |", "| --- | --- | --- | --- |"]
        for c in sorted(schema[table], key=lambda col: col.position):
            lines.append(f"| {c.name} | {c.raw_type or 'untyped'} | {'yes' if c.nullable else 'no'} | {'yes' if c.is_key else ''} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def changes_json(entries: list[tuple[str | None, Change]]) -> str:
    """Render changes as a JSON list, with the capture time when one is known."""
    return json.dumps([{"captured_at": at, **asdict(change)} for at, change in entries], indent=2) + "\n"


def capture_json(snapshot_id: int, status: str, changes: list[Change]) -> str:
    return json.dumps({"snapshot_id": snapshot_id, "status": status, "changes": [asdict(c) for c in changes]}, indent=2) + "\n"


def schema_json(schema: Schema) -> str:
    """Render a schema as a contract document that can be read back as a .schema.json source."""
    return json.dumps(to_contract(schema), indent=2) + "\n"
