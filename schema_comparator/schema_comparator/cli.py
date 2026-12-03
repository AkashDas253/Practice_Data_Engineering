import sqlite3
from contextlib import contextmanager
from pathlib import Path

import click

from schema_comparator.diff import diff_schemas
from schema_comparator.readers import get_reader
from schema_comparator.report import capture_json, changes_json, changes_markdown, schema_json, schema_markdown
from schema_comparator.store import HistoryStore, normalize_timestamp
from schema_comparator.tracker import capture as capture_schema

db_option = click.option(
    "--db", default="schema_history.db", show_default=True, type=click.Path(dir_okay=False), help="History database file."
)
format_option = click.option(
    "--format", "fmt", type=click.Choice(["markdown", "json"]), default="markdown", show_default=True,
    help="Output format.",
)
report_option = click.option("--report", type=click.Path(dir_okay=False), help="Also write the output to this file.")
fail_option = click.option("--fail-on-breaking", is_flag=True, help="Exit with code 1 if a breaking change is found.")


@contextmanager
def friendly_errors():
    try:
        yield
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        raise click.ClickException(str(exc)) from exc


def emit(text: str, report: str | None) -> None:
    click.echo(text)
    if report:
        target = Path(report)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        click.echo(f"Output written to {report}", err=True)


def render_changes(fmt: str, title: str, entries: list) -> str:
    return changes_json(entries) if fmt == "json" else changes_markdown(title, entries)


@click.group()
def main():
    """Track and compare database schemas and schema contracts."""


@main.command()
@click.argument("source")
@db_option
@click.option("--at", help="Capture time (ISO date or datetime, UTC). Defaults to now.")
@format_option
@report_option
@fail_option
def capture(source: str, db: str, at: str | None, fmt: str, report: str | None, fail_on_breaking: bool):
    """Record the current schema of SOURCE and report what changed since the last capture."""
    with friendly_errors(), HistoryStore(db) as store:
        reader = get_reader(source)
        result = capture_schema(reader, store, at)

    status = "baseline" if result.baseline else "unchanged" if result.unchanged else "changed"
    if fmt == "json":
        text = capture_json(result.snapshot_id, status, result.changes)
    elif result.baseline:
        text = f"Baseline snapshot {result.snapshot_id} captured for {reader.name}\n"
    elif result.unchanged:
        text = f"No schema changes since snapshot {result.snapshot_id}\n"
    else:
        text = f"Snapshot {result.snapshot_id} captured\n\n" + changes_markdown(
            "Changes", [(None, c) for c in result.changes]
        )
    emit(text.rstrip("\n"), report)

    if fail_on_breaking and any(c.breaking for c in result.changes):
        raise SystemExit(1)


@main.command()
@click.argument("source_a")
@click.argument("source_b")
@format_option
@report_option
@fail_option
def diff(source_a: str, source_b: str, fmt: str, report: str | None, fail_on_breaking: bool):
    """Compare the schema of SOURCE_A (old) with SOURCE_B (new)."""
    with friendly_errors():
        changes = diff_schemas(get_reader(source_a).read_schema(), get_reader(source_b).read_schema())
    entries = [(None, c) for c in changes]
    emit(render_changes(fmt, f"Schema diff: {source_a} -> {source_b}", entries).rstrip("\n"), report)
    if fail_on_breaking and any(c.breaking for c in changes):
        raise SystemExit(1)


@main.command()
@click.argument("source")
@db_option
@click.option("--breaking", is_flag=True, help="Show only breaking changes.")
@format_option
@report_option
def history(source: str, db: str, breaking: bool, fmt: str, report: str | None):
    """Show every recorded schema change for SOURCE."""
    with friendly_errors(), HistoryStore(db) as store:
        name = get_reader(source).name
        entries = store.list_changes(name, breaking_only=breaking)
    emit(render_changes(fmt, f"Schema history: {name}", entries).rstrip("\n"), report)


@main.command()
@click.argument("source")
@click.option("--at", required=True, help="ISO date or datetime (UTC). A bare date means end of that day.")
@db_option
@format_option
def asof(source: str, at: str, db: str, fmt: str):
    """Show the schema SOURCE had at a point in time."""
    with friendly_errors(), HistoryStore(db) as store:
        name = get_reader(source).name
        moment = normalize_timestamp(at, end_of_day=True)
        snapshot = store.snapshot_at(name, moment)
        if snapshot is None:
            raise click.ClickException(f"No snapshot of {name} at or before {moment}")
        schema = store.load_schema(snapshot["id"])
    if fmt == "json":
        click.echo(schema_json(schema).rstrip("\n"))
    else:
        click.echo(schema_markdown(f"Schema of {name} as of {snapshot['captured_at']}", schema).rstrip("\n"))


if __name__ == "__main__":
    main()
