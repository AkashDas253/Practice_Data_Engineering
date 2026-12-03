import sqlite3

from click.testing import CliRunner

from schema_comparator.cli import main


def run(*args):
    return CliRunner().invoke(main, [str(a) for a in args])


def test_diff_command_compares_two_databases(hr_v1, hr_v2, tmp_path):
    report = tmp_path / "out" / "diff.md"
    result = run("diff", hr_v1, hr_v2, "--report", report)
    assert result.exit_code == 0
    assert "Table `departments` was removed" in result.output
    assert "Table `offices` was added" in result.output
    assert "probably renamed to `employee_name`" in result.output
    assert "changed type from REAL to TEXT" in result.output
    assert report.exists() and "BREAKING" in report.read_text()


def test_diff_fail_on_breaking(hr_v1, hr_v2):
    assert run("diff", hr_v1, hr_v2, "--fail-on-breaking").exit_code == 1
    assert run("diff", hr_v1, hr_v1, "--fail-on-breaking").exit_code == 0


def test_capture_history_asof_flow(hr_v1, tmp_path):
    db = tmp_path / "history.db"

    first = run("capture", hr_v1, "--db", db, "--at", "2026-01-01")
    assert first.exit_code == 0 and "Baseline snapshot" in first.output

    again = run("capture", hr_v1, "--db", db, "--at", "2026-01-02")
    assert "No schema changes" in again.output

    conn = sqlite3.connect(hr_v1)
    conn.execute("ALTER TABLE employees DROP COLUMN legacy_code")
    conn.commit()
    conn.close()

    changed = run("capture", hr_v1, "--db", db, "--at", "2026-01-10", "--fail-on-breaking")
    assert changed.exit_code == 1
    assert "Column `employees.legacy_code` was removed" in changed.output

    report = tmp_path / "history.md"
    history = run("history", hr_v1, "--db", db, "--breaking", "--report", report)
    assert history.exit_code == 0
    assert "## 2026-01-10T00:00:00" in history.output
    assert report.exists()

    old = run("asof", hr_v1, "--db", db, "--at", "2026-01-05")
    new = run("asof", hr_v1, "--db", db, "--at", "2026-01-10")
    assert "legacy_code" in old.output
    assert "legacy_code" not in new.output

    assert run("asof", hr_v1, "--db", db, "--at", "2025-01-01").exit_code != 0


def test_history_with_no_changes(hr_v1, tmp_path):
    db = tmp_path / "history.db"
    run("capture", hr_v1, "--db", db)
    result = run("history", hr_v1, "--db", db)
    assert result.exit_code == 0 and "No schema changes" in result.output


def test_errors_are_friendly(tmp_path):
    missing = run("capture", tmp_path / "missing.db", "--db", tmp_path / "h.db")
    assert missing.exit_code == 1 and "not found" in missing.output
    unsupported = run("diff", "a.parquet", "b.parquet")
    assert unsupported.exit_code == 1 and "Unsupported source" in unsupported.output
    bad_time = run("asof", tmp_path / "x.db", "--at", "garbage", "--db", tmp_path / "h.db")
    assert bad_time.exit_code == 1


def test_json_output_for_diff_and_history(hr_v1, hr_v2, tmp_path):
    import json

    diff_out = run("diff", hr_v1, hr_v2, "--format", "json")
    entries = json.loads(diff_out.output)
    assert {"kind", "table", "breaking", "message", "captured_at"} <= set(entries[0])
    assert any(e["kind"] == "COLUMN_RENAMED" for e in entries)

    db = tmp_path / "history.db"
    captured = json.loads(run("capture", hr_v1, "--db", db, "--at", "2026-01-01", "--format", "json").output)
    assert captured["status"] == "baseline" and captured["changes"] == []
    unchanged = json.loads(run("capture", hr_v1, "--db", db, "--format", "json").output)
    assert unchanged["status"] == "unchanged"
    assert json.loads(run("history", hr_v1, "--db", db, "--format", "json").output) == []

    schema = json.loads(run("asof", hr_v1, "--db", db, "--at", "2026-01-02", "--format", "json").output)
    assert {c["name"] for c in schema["tables"]["employees"]} == {"id", "emp_name", "salary", "legacy_code"}


def test_contract_source_tracks_changes_over_time(tmp_path):
    contract = tmp_path / "people.schema.json"
    contract.write_text('{"tables": {"people": [{"name": "id", "type": "integer"}, {"name": "name", "type": "string"}]}}')
    db = tmp_path / "history.db"
    assert "Baseline" in run("capture", contract, "--db", db, "--at", "2026-01-01").output

    contract.write_text(
        '{"tables": {"people": [{"name": "id", "type": "integer"}, {"name": "name", "type": "string"},'
        ' {"name": "email", "type": "string"}], "orders": [{"name": "id", "type": "integer"}]}}'
    )
    result = run("capture", contract, "--db", db, "--at", "2026-02-01", "--fail-on-breaking")
    assert result.exit_code == 0
    assert "Column `people.email` (string) was added" in result.output
    assert "Table `orders` was added" in result.output
    assert "BREAKING" not in result.output


def test_asof_json_output_is_a_readable_contract(hr_v1, tmp_path):
    db = tmp_path / "history.db"
    run("capture", hr_v1, "--db", db, "--at", "2026-01-01")
    exported = tmp_path / "hr.schema.json"
    exported.write_text(run("asof", hr_v1, "--db", db, "--at", "2026-01-02", "--format", "json").output)
    result = run("diff", exported, hr_v1, "--fail-on-breaking")
    assert result.exit_code == 0 and "No schema changes" in result.output
