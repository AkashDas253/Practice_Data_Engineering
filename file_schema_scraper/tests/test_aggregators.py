from file_schema_scraper.aggregators import (
    CSVAggregator,
    JSONAggregator,
    NDJSONAggregator,
    TXTAggregator,
)


def fields_by_name(master):
    return {field["name"]: field for field in master["fields"]}


def test_aggregator_tracks_subset_fields(make_payload, file_schema):
    payload = make_payload(
        "csv",
        "csv_variant_1",
        [
            file_schema("f1.csv", [("id", "int64"), ("name", "string")], 2),
            file_schema(
                "f2.csv",
                [("id", "int64"), ("name", "string"), ("country", "string")],
                2,
            ),
        ],
    )

    master = CSVAggregator().execute(payload)
    fields = fields_by_name(master)

    assert master["total_source_files"] == 2
    assert master["total_rows"] == 4
    assert fields["id"]["file_coverage_count"] == 2
    assert fields["id"]["nullable"] is False
    assert fields["country"]["file_coverage_count"] == 1
    assert fields["country"]["nullable"] is True
    assert fields["country"]["file_coverage_ratio"] == 0.5


def test_aggregator_promotes_numeric_types(make_payload, file_schema):
    payload = make_payload(
        "csv",
        "csv_variant_2",
        [
            file_schema("f1.csv", [("amount", "int64")]),
            file_schema("f2.csv", [("amount", "float64")]),
        ],
    )

    amount = fields_by_name(CSVAggregator().execute(payload))["amount"]

    assert amount["type"] == "float64"
    assert amount["observed_types"] == ["float64", "int64"]


def test_aggregator_preserves_incompatible_types(make_payload, file_schema):
    payload = make_payload(
        "json",
        "json_variant_1",
        [
            file_schema("a.json", [("value", "int64")]),
            file_schema("b.json", [("value", "boolean")]),
        ],
        structure_type="json_document",
    )

    value = fields_by_name(JSONAggregator().execute(payload))["value"]

    assert value["type"] == "union[boolean,int64]"


def test_aggregator_keeps_field_nullable_when_a_file_marks_it_optional(
    make_payload, file_schema
):
    payload = make_payload(
        "json",
        "json_variant_2",
        [
            file_schema(
                "a.json",
                [("id", "int64"), ("discount", "boolean", {"nullable": True})],
                2,
            )
        ],
        structure_type="json_document",
    )

    fields = fields_by_name(JSONAggregator().execute(payload))

    assert fields["discount"]["nullable"] is True
    assert fields["discount"]["file_coverage_ratio"] == 1.0
    assert fields["id"]["nullable"] is False


def test_aggregator_treats_null_observation_as_nullable(make_payload, file_schema):
    payload = make_payload(
        "csv",
        "csv_variant_3",
        [file_schema("a.csv", [("age", "int64", {"observed_types": ["int64", "null"]})])],
    )

    assert fields_by_name(CSVAggregator().execute(payload))["age"]["nullable"] is True


def test_aggregator_lists_source_files(make_payload, file_schema):
    schemas = [
        {**file_schema("a.csv", [("id", "int64")]), "validation_status": "warning"},
        file_schema("b.csv", [("id", "int64")]),
    ]

    master = CSVAggregator().execute(make_payload("csv", "csv_variant_4", schemas))

    assert [(item["file_name"], item["validation_status"]) for item in master["files"]] == [
        ("a.csv", "warning"),
        ("b.csv", "unknown"),
    ]


def test_aggregator_handles_payload_without_files(make_payload):
    master = CSVAggregator().execute(make_payload("csv", "csv_variant_5", []))

    assert master["total_source_files"] == 0
    assert master["total_rows"] == 0
    assert master["fields"] == []


def test_txt_aggregator_keeps_structure_metadata(make_payload, file_schema):
    schema = {
        **file_schema("a.txt", [("id", "int64")]),
        "structure": {"delimiter": "|"},
    }

    master = TXTAggregator().execute(make_payload("txt", "txt_variant_1", [schema], "delimited"))

    assert master["structure_metadata"] == [
        {"file_name": "a.txt", "structure": {"delimiter": "|"}}
    ]


def test_format_specific_aggregators():
    assert NDJSONAggregator().type == "ndjson"
    assert TXTAggregator().type == "txt"
