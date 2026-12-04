from file_schema_scraper.validators import (
    CSVValidator,
    JSONValidator,
    NDJSONValidator,
    SchemaStructureValidator,
    TXTValidator,
)


def rules(result):
    return {issue["rule"] for issue in result["issues"]}


def test_schema_validator_detects_duplicate_fields():
    result = SchemaStructureValidator().execute({
        "format": "csv",
        "structure_type": "delimited",
        "fields": [
            {"name": "id", "type": "int64"},
            {"name": "id", "type": "string"},
        ],
    })

    assert result["status"] == "failed"
    assert "SCHEMA_DUPLICATE_FIELDS" in rules(result)


def test_csv_validator_detects_inconsistent_rows():
    result = CSVValidator().execute({
        "num_rows": 2,
        "structure": {
            "row_width_errors": 1,
            "duplicate_headers": False,
        },
    })

    assert result["status"] == "warning"


def test_json_validator_accepts_object_records():
    result = JSONValidator().execute({
        "num_rows": 2,
        "structure": {"root_kind": "array"},
    })

    assert result["status"] == "passed"


def test_ndjson_validator_detects_invalid_lines():
    result = NDJSONValidator().execute({
        "structure": {
            "invalid_lines": [{"line": 2, "message": "Invalid JSON"}],
            "non_object_records": 0,
        },
    })

    assert result["status"] == "failed"
    assert "NDJSON_INVALID_LINES" in rules(result)


def test_ndjson_validator_warns_about_non_object_records():
    result = NDJSONValidator().execute({
        "structure": {"invalid_lines": [], "non_object_records": 2},
    })

    assert result["status"] == "warning"
    assert "NDJSON_NON_OBJECT_RECORDS" in rules(result)


def test_txt_validator_reports_unresolved_structure(write_file):
    path = write_file("notes.txt", "Plain text\n")

    result = TXTValidator().execute({
        "file_path": str(path),
        "structure_type": "plain_text",
        "structure": {},
    })

    assert "TXT_SCHEMA_UNRESOLVED" in rules(result)
    assert result["status"] == "passed"


def test_txt_validator_reports_unresolved_fixed_width(write_file):
    path = write_file("accounts.txt", "1001 Alice 00025\n1002 Bob   00030\n")

    result = TXTValidator().execute({
        "file_path": str(path),
        "structure_type": "fixed_width",
        "structure": {},
    })

    assert "TXT_SCHEMA_UNRESOLVED" in rules(result)
    assert result["status"] == "passed"


def test_txt_validator_warns_about_empty_file(write_file):
    path = write_file("empty.txt", "")

    result = TXTValidator().execute({
        "file_path": str(path),
        "structure_type": "plain_text",
        "structure": {},
    })

    assert result["status"] == "warning"
    assert "TXT_EMPTY_FILE" in rules(result)


def test_txt_validator_warns_about_irregular_rows(write_file):
    path = write_file("rows.txt", "a|b\n1|2|3\n")

    result = TXTValidator().execute({
        "file_path": str(path),
        "structure_type": "delimited",
        "structure": {"row_width_errors": 1},
    })

    assert result["status"] == "warning"
    assert "TXT_ROW_WIDTH" in rules(result)
