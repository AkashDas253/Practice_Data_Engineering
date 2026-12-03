import json
import sqlite3

import pytest


def make_sqlite(path, statements):
    conn = sqlite3.connect(path)
    for statement in statements:
        conn.execute(statement)
    conn.commit()
    conn.close()
    return str(path)


@pytest.fixture
def hr_v1(tmp_path):
    return make_sqlite(
        tmp_path / "hr_v1.db",
        [
            "CREATE TABLE employees (id INTEGER PRIMARY KEY, emp_name VARCHAR(50) NOT NULL, salary REAL, legacy_code TEXT)",
            "CREATE TABLE departments (id INTEGER PRIMARY KEY, title TEXT)",
        ],
    )


@pytest.fixture
def hr_v2(tmp_path):
    return make_sqlite(
        tmp_path / "hr_v2.db",
        [
            "CREATE TABLE employees (id INTEGER PRIMARY KEY, employee_name VARCHAR(100) NOT NULL, salary TEXT, hired DATE)",
            "CREATE TABLE offices (id INTEGER PRIMARY KEY, city TEXT)",
        ],
    )


@pytest.fixture
def write_scraper_output(tmp_path):
    def write(variants, name="scraper_out"):
        out = tmp_path / name
        for number, (fmt, files, fields) in enumerate(variants, start=1):
            variant_id = f"{fmt}_delimited_variant_{number:03d}"
            master = {
                "schema_version": "1.0",
                "format": fmt,
                "structure_type": "delimited",
                "variant_id": variant_id,
                "schema_signature": "signature",
                "total_source_files": len(files),
                "total_rows": 1,
                "fields": [
                    {
                        "name": field_name,
                        "type": field_type,
                        "observed_types": [field_type],
                        "nullable": nullable,
                        "file_coverage_count": len(files),
                        "file_coverage_ratio": 1.0,
                    }
                    for field_name, field_type, nullable in fields
                ],
                "files": [
                    {
                        "file_name": path.replace("\\", "/").rsplit("/", 1)[-1],
                        "file_path": path,
                        "validation_status": "passed",
                    }
                    for path in files
                ],
            }
            target = out / fmt / "master" / f"master_{variant_id}.schema.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(master), encoding="utf-8")
        (out / "master_manifest.schema.json").write_text('{"master_schema_count": 0}', encoding="utf-8")
        return out

    return write
