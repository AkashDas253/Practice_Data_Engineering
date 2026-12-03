from file_schema_scraper.scanners import (
    CSVScanner,
    JSONScanner,
    NDJSONScanner,
    TXTScanner,
    UniversalScanner,
)

def test_universal_scanner_detects_csv(sample_data_dir):
    result = UniversalScanner().execute(
        str(sample_data_dir / "test.csv")
    )

    assert result["format"] == "csv"
    assert len(result["fields"]) == 3
    assert result["num_rows"] == 2
    assert result["fields"][0]["name"] == "id"

def test_universal_scanner_detects_json(sample_data_dir):
    result = UniversalScanner().execute(
        str(sample_data_dir / "test.json")
    )

    assert result["format"] == "json"
    assert result["num_rows"] == 2

    field_names = {field["name"] for field in result["fields"]}
    assert {"item_id", "status", "extra"} <= field_names

def test_csv_type_inference(sample_data_dir):
    result = CSVScanner().execute(
        str(sample_data_dir / "test.csv")
    )

    fields = {field["name"]: field for field in result["fields"]}

    assert fields["id"]["type"] == "int64"
    assert fields["amount"]["type"] == "float64"

def test_json_optional_fields(sample_data_dir):
    result = JSONScanner().execute(
        str(sample_data_dir / "test.json")
    )

    fields = {field["name"]: field for field in result["fields"]}

    assert "extra" in fields
    assert fields["extra"]["nullable"] is True

def test_ndjson_scanner(sample_data_dir):
    result = NDJSONScanner().execute(
        str(sample_data_dir / "test.ndjson")
    )

    assert result["format"] == "ndjson"
    assert result["num_rows"] == 2

    field_names = {field["name"] for field in result["fields"]}
    assert "item_id" in field_names
    assert "extra" in field_names

def test_ndjson_invalid_lines_are_reported(sample_data_dir):
    result = NDJSONScanner().execute(
        str(sample_data_dir / "test_invalid.ndjson")
    )

    assert result["num_rows"] == 2
    assert len(result["structure"]["invalid_lines"]) == 1

def test_pipe_delimited_txt(sample_data_dir):
    result = UniversalScanner().execute(
        str(sample_data_dir / "test_pipe.txt")
    )

    assert result["format"] == "txt"
    assert result["structure_type"] == "delimited"
    assert result["structure"]["delimiter"] == "|"

def test_semicolon_delimited_txt(sample_data_dir):
    result = UniversalScanner().execute(
        str(sample_data_dir / "test_semicolon.txt")
    )

    assert result["structure_type"] == "delimited"
    assert result["structure"]["delimiter"] == ";"

def test_key_value_txt(sample_data_dir):
    result = UniversalScanner().execute(
        str(sample_data_dir / "test_key_value.txt")
    )

    assert result["structure_type"] == "key_value"

    field_names = {field["name"] for field in result["fields"]}
    assert {"id", "name", "active"} <= field_names

def test_plain_txt_has_no_structured_fields(sample_data_dir):
    result = UniversalScanner().execute(
        str(sample_data_dir / "test_plain.txt")
    )

    assert result["format"] == "txt"
    assert result["structure_type"] == "plain_text"
    assert result["fields"] == []

def test_empty_txt_has_no_fields(sample_data_dir):
    result = UniversalScanner().execute(
        str(sample_data_dir / "test_empty.txt")
    )

    assert result["format"] == "txt"
    assert result["structure_type"] == "plain_text"
    assert result["fields"] == []


def test_csv_missing_values_make_fields_nullable(scenario_dir):
    result = CSVScanner().execute(str(scenario_dir / "users_nullable.csv"))

    fields = {field["name"]: field for field in result["fields"]}

    assert fields["user_id"]["nullable"] is False
    assert fields["age"]["nullable"] is True
    assert fields["city"]["nullable"] is True
    assert fields["age"]["type"] == "int64"


def test_csv_inconsistent_row_widths_are_counted(scenario_dir):
    result = CSVScanner().execute(
        str(scenario_dir / "transactions_inconsistent.csv")
    )

    fields = {field["name"]: field for field in result["fields"]}

    assert result["structure"]["row_width_errors"] == 2
    assert fields["status"]["nullable"] is True
    assert fields["amount"]["type"] == "float64"


def test_tsv_is_read_through_the_csv_scanner(scenario_dir):
    result = UniversalScanner().execute(str(scenario_dir / "inventory.tsv"))

    assert result["format"] == "csv"
    assert result["structure"]["delimiter"] == "\t"
    assert [field["name"] for field in result["fields"]] == [
        "item_id", "item_name", "quantity",
    ]


def test_nested_json_keeps_top_level_fields(scenario_dir):
    result = JSONScanner().execute(str(scenario_dir / "orders_nested.json"))

    fields = {field["name"]: field for field in result["fields"]}

    assert set(fields) == {"order_id", "customer", "total", "discount"}
    assert fields["discount"]["nullable"] is True
    assert fields["order_id"]["nullable"] is False


def test_ndjson_optional_field_is_nullable(scenario_dir):
    result = NDJSONScanner().execute(str(scenario_dir / "events_stream.ndjson"))

    fields = {field["name"]: field for field in result["fields"]}

    assert result["num_rows"] == 3
    assert fields["amount"]["nullable"] is True
    assert fields["event_id"]["nullable"] is False
