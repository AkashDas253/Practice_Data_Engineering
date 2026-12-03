import pytest

from file_schema_scraper.detection import (
    FormatDetector,
    detect_text_structure,
    rows_are_key_value,
)


@pytest.mark.parametrize(
    "name, fmt, structure_type, delimiter",
    [
        ("users_v1.csv", "csv", "delimited", ","),
        ("employees_pipe.txt", "txt", "delimited", "|"),
        ("products_semicolon.txt", "txt", "delimited", ";"),
        ("inventory.tsv", "txt", "delimited", "\t"),
        ("system_config.txt", "txt", "key_value", None),
        ("accounts_fixed.txt", "txt", "fixed_width", None),
        ("application_log.txt", "txt", "plain_text", None),
        ("events_v1.json", "json", None, None),
        ("events_stream.ndjson", "ndjson", None, None),
    ],
)
def test_detects_scenario_files(scenario_dir, name, fmt, structure_type, delimiter):
    result = FormatDetector().execute(str(scenario_dir / name))

    assert result["format"] == fmt

    if structure_type is None:
        assert "text_structure" not in result
        return

    structure = result["text_structure"]
    assert structure["structure_type"] == structure_type
    assert structure.get("delimiter") == delimiter


def test_json_content_wins_over_misleading_extension(write_file):
    path = write_file("data.txt", '{"id": 1, "name": "alpha"}')

    assert FormatDetector().execute(str(path))["format"] == "json"


def test_line_delimited_json_in_txt_file_is_ndjson(write_file):
    path = write_file("records.txt", '{"id": 1}\n{"id": 2}\n')

    assert FormatDetector().execute(str(path))["format"] == "ndjson"


def test_detection_rejects_undecodable_files(tmp_path):
    path = tmp_path / "broken.txt"
    path.write_bytes(b"\xff\xfe\x00broken\x80")

    with pytest.raises(UnicodeDecodeError):
        FormatDetector().execute(str(path))


def test_key_value_pairs_are_not_mistaken_for_delimited_records():
    text = "service=payment;port=8080;enabled=true\nservice=notification;port=9090;enabled=false\n"

    assert detect_text_structure(text)["structure_type"] == "key_value"


def test_colon_separated_pairs_are_key_value():
    assert detect_text_structure("host: localhost\nport: 8080\n")["structure_type"] == "key_value"


def test_regular_csv_stays_delimited():
    result = detect_text_structure("id,name\n1,a\n2,b\n")

    assert result["structure_type"] == "delimited"
    assert result["delimiter"] == ","


def test_empty_text_is_plain_text_with_zero_confidence():
    result = detect_text_structure("\n  \n")

    assert result["structure_type"] == "plain_text"
    assert result["confidence"] == 0.0


def test_rows_are_key_value_needs_every_cell_to_match():
    assert rows_are_key_value([["a=1", "b=2"], ["a=3", "b=4"]])
    assert not rows_are_key_value([["id", "name"], ["1", "x=y"]])
