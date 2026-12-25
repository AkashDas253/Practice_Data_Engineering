import json

import pytest

from schema_comparator.readers import get_reader
from schema_comparator.readers.mysql import MySQLReader
from schema_comparator.readers.postgres import PostgresReader


def by_name(columns):
    return {c.name: c for c in columns}


def test_sqlite_reader(hr_v1):
    schema = get_reader(hr_v1).read_schema()
    assert sorted(schema) == ["departments", "employees"]
    employees = by_name(schema["employees"])
    assert employees["id"].is_key and not employees["id"].nullable
    assert not employees["emp_name"].nullable
    assert employees["salary"].nullable
    assert employees["salary"].norm_type == "float"
    assert employees["emp_name"].raw_type == "VARCHAR(50)"
    assert employees["emp_name"].norm_type == "text"


def test_sqlite_reader_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        get_reader(str(tmp_path / "nope.db")).read_schema()


def test_mysql_reader_maps_information_schema_rows(monkeypatch):
    rows = [
        ("employees", "id", 1, "int(11)", "NO", "PRI"),
        ("employees", "name", 2, "varchar(50)", "YES", ""),
        ("departments", "id", 1, "bigint(20)", "NO", "PRI"),
    ]
    monkeypatch.setattr(MySQLReader, "_fetch_rows", lambda self: rows)
    reader = get_reader("mysql://root:s3cret@db.local:3307/hr")
    schema = reader.read_schema()
    assert sorted(schema) == ["departments", "employees"]
    employees = by_name(schema["employees"])
    assert employees["id"].is_key and not employees["id"].nullable
    assert employees["id"].norm_type == "integer"
    assert employees["name"].nullable
    assert employees["name"].norm_type == "text"


def test_mysql_name_hides_credentials():
    reader = get_reader("mysql+pymysql://root:s3cret@db.local/hr")
    assert reader.name == "mysql://db.local:3306/hr"
    assert "s3cret" not in reader.name


def test_mysql_requires_database():
    with pytest.raises(ValueError):
        get_reader("mysql://root@localhost")


def test_postgres_reader_maps_information_schema_rows(monkeypatch):
    rows = [
        ("public", "employees", "id", 1, "integer", None, 32, 0, "NO", True),
        ("public", "employees", "name", 2, "character varying", 50, None, None, "YES", False),
        ("public", "employees", "pay", 3, "numeric", None, 10, 2, "YES", False),
        ("public", "employees", "at", 4, "timestamp without time zone", None, None, None, "YES", False),
        ("hr", "offices", "meta", 1, "jsonb", None, None, None, "YES", False),
    ]
    monkeypatch.setattr(PostgresReader, "_fetch_rows", lambda self: rows)
    schema = get_reader("postgresql://app:pw@db.local/hr").read_schema()
    assert sorted(schema) == ["employees", "hr.offices"]
    columns = by_name(schema["employees"])
    assert columns["id"].is_key and not columns["id"].nullable and columns["id"].raw_type == "integer"
    assert columns["name"].raw_type == "character varying(50)" and columns["name"].norm_type == "text"
    assert columns["pay"].raw_type == "numeric(10,2)" and columns["pay"].norm_type == "decimal"
    assert columns["at"].norm_type == "datetime"
    assert schema["hr.offices"][0].norm_type == "json"


def test_postgres_name_hides_credentials_and_accepts_both_schemes():
    for scheme in ("postgresql", "postgres"):
        reader = get_reader(f"{scheme}://app:s3cret@db.local/hr")
        assert reader.name == "postgresql://db.local:5432/hr"
    with pytest.raises(ValueError):
        get_reader("postgresql://app@db.local")


def test_contract_reader(tmp_path):
    path = tmp_path / "people.schema.json"
    path.write_text(
        json.dumps(
            {
                "tables": {
                    "people": [
                        {"name": "id", "type": "integer", "nullable": False, "is_key": True},
                        {"name": "email", "type": "string"},
                        {"name": "meta"},
                    ]
                }
            }
        )
    )
    reader = get_reader(str(path))
    columns = by_name(reader.read_schema()["people"])
    assert reader.name == str(path.resolve())
    assert columns["id"].is_key and not columns["id"].nullable and columns["id"].position == 1
    assert columns["email"].norm_type == "text" and columns["email"].nullable and not columns["email"].is_key
    assert columns["meta"].raw_type == "" and columns["meta"].norm_type == "unknown"


def test_contract_reader_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        get_reader(str(tmp_path / "missing.schema.json")).read_schema()
    broken = tmp_path / "broken.schema.json"
    broken.write_text("{not json")
    with pytest.raises(ValueError, match="Invalid JSON"):
        get_reader(str(broken)).read_schema()


@pytest.mark.parametrize(
    "document, message",
    [
        ([], "`tables` object"),
        ({"tables": []}, "`tables` object"),
        ({"tables": {"t": {}}}, "list of columns"),
        ({"tables": {"t": ["id"]}}, "must be an object"),
        ({"tables": {"t": [{"type": "int"}]}}, "non-empty `name`"),
        ({"tables": {"t": [{"name": "a"}, {"name": "a"}]}}, "Duplicate column"),
        ({"tables": {"t": [{"name": "a", "type": 5}]}}, "must be a string"),
        ({"tables": {"t": [{"name": "a", "nullable": "no"}]}}, "true or false"),
    ],
)
def test_contract_reader_rejects_malformed_documents(tmp_path, document, message):
    path = tmp_path / "bad.schema.json"
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match=message):
        get_reader(str(path)).read_schema()


@pytest.mark.parametrize("source", ["data.parquet", "people.csv", "events.json", "hr.xlsx"])
def test_unsupported_sources_point_to_contracts(source):
    with pytest.raises(ValueError, match=r"\.schema\.json"):
        get_reader(source)
