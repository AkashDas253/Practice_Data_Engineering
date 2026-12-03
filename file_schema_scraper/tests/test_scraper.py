import pytest

from file_schema_scraper.core import SchemaScraperEngine, schema_fingerprint


def variants_by_structure(variants, load_json, structure_type):
    payloads = [load_json(path) for path in variants]
    return [p for p in payloads if p["structure_type"] == structure_type]


def test_multi_variant_scan_and_aggregation(variant_dir, run_engine, load_json):
    output_dir, variants, masters = run_engine(variant_dir, aggregate=True)

    assert len(variants) == 2
    assert len(masters) == 2

    for output_file in masters:
        assert output_file.exists()

        contract = load_json(output_file)

        assert contract["total_source_files"] >= 1
        assert "fields" in contract
        assert contract["format"] == "csv"


def test_variants_keep_field_differences(variant_dir, run_engine, load_json):
    _, _, masters = run_engine(variant_dir, aggregate=True)

    field_sets = sorted(
        tuple(field["name"] for field in load_json(path)["fields"])
        for path in masters
    )

    assert field_sets == [
        ("country", "score", "user_id", "username"),
        ("score", "user_id", "username"),
    ]


def test_files_with_the_same_structure_share_a_variant(tmp_path, run_engine, load_json):
    data_dir = tmp_path / "same"
    data_dir.mkdir()
    for name, row in (("a.csv", "1,x"), ("b.csv", "2,y")):
        (data_dir / name).write_text(f"id,name\n{row}\n", encoding="utf-8")

    _, variants, masters = run_engine(data_dir, aggregate=True)

    assert len(variants) == 1
    assert load_json(masters[0])["total_source_files"] == 2


def test_scenario_scan_has_no_failures(scenario_dir, run_engine, load_json):
    output_dir, variants, _ = run_engine(scenario_dir)

    manifest = load_json(output_dir / "manifest.schema.json")

    assert len(variants) == 14
    assert manifest["variant_count"] == 14
    assert manifest["failed_files"] == []
    assert manifest["formats"] == ["csv", "json", "ndjson", "txt"]


def test_key_value_files_expose_their_keys(scenario_dir, run_engine, load_json):
    _, variants, _ = run_engine(scenario_dir)

    (payload,) = variants_by_structure(variants, load_json, "key_value")
    fields = {f["name"] for f in payload["file_schemas"][0]["fields"]}

    assert payload["file_schemas"][0]["file_name"] == "system_config.txt"
    assert fields == {"service", "port", "enabled"}


def test_fixed_width_files_are_flagged_unresolved(scenario_dir, run_engine, load_json):
    _, variants, _ = run_engine(scenario_dir)

    (payload,) = variants_by_structure(variants, load_json, "fixed_width")
    schema = payload["file_schemas"][0]
    issues = schema["validation"]["txt_validation"]["issues"]

    assert schema["fields"] == []
    assert [issue["rule"] for issue in issues] == ["TXT_SCHEMA_UNRESOLVED"]


def test_optional_json_fields_stay_nullable_in_master_contracts(
    scenario_dir, run_engine, load_json
):
    _, _, masters = run_engine(scenario_dir, aggregate=True)

    nullable = {}
    for path in masters:
        contract = load_json(path)
        for field in contract["fields"]:
            nullable[(contract["format"], field["name"])] = field["nullable"]

    assert nullable[("json", "discount")] is True
    assert nullable[("ndjson", "amount")] is True
    assert nullable[("json", "order_id")] is False
    assert nullable[("csv", "age")] is True


def test_validation_reports_count_failed_files(sample_data_dir, run_engine, load_json):
    output_dir, _, _ = run_engine(sample_data_dir)

    report = load_json(output_dir / "ndjson" / "reports" / "validation_report.json")
    statuses = {item["file_name"]: item["validation_status"] for item in report["files"]}

    assert statuses["test_invalid.ndjson"] == "failed"
    assert statuses["test.ndjson"] == "passed"
    assert report["failed_files"] == 1


def test_empty_file_is_scanned_with_a_warning(sample_data_dir, run_engine, load_json):
    output_dir, _, _ = run_engine(sample_data_dir)

    report = load_json(output_dir / "txt" / "reports" / "validation_report.json")
    statuses = {item["file_name"]: item["validation_status"] for item in report["files"]}

    assert statuses["test_empty.txt"] == "warning"


def test_unreadable_files_are_recorded_and_do_not_stop_the_scan(
    variant_dir, run_engine, load_json
):
    (variant_dir / "broken.txt").write_bytes(b"\xff\xfe\x00broken\x80")

    output_dir, variants, _ = run_engine(variant_dir)

    manifest = load_json(output_dir / "manifest.schema.json")

    assert len(variants) == 2
    assert [item["file_name"] for item in manifest["failed_files"]] == ["broken.txt"]
    assert (output_dir / "unclassified" / "reports" / "validation_report.json").exists()


def test_hidden_files_are_skipped(variant_dir, run_engine):
    (variant_dir / ".hidden.csv").write_text("x\n1\n", encoding="utf-8")

    _, variants, _ = run_engine(variant_dir)

    assert len(variants) == 2


def test_engine_ignores_its_own_output_inside_the_input_folder(variant_dir, load_json):
    output_dir = variant_dir / "schemas"
    engine = SchemaScraperEngine(str(variant_dir), str(output_dir))

    first = engine.run_scan()
    second = engine.run_scan()

    assert len(first) == len(second) == 2
    assert load_json(output_dir / "manifest.schema.json")["failed_files"] == []


def test_aggregation_without_scan_produces_empty_manifest(tmp_path, load_json):
    output_dir = tmp_path / "empty_out"

    masters = SchemaScraperEngine(str(tmp_path), str(output_dir)).run_aggregation()

    assert masters == []
    assert load_json(output_dir / "master_manifest.schema.json")["master_schema_count"] == 0


def test_engine_rejects_missing_input_directory(tmp_path):
    with pytest.raises(NotADirectoryError):
        SchemaScraperEngine(str(tmp_path / "missing"), str(tmp_path / "out"))


def test_fingerprint_ignores_field_order_but_not_types():
    base = {"format": "csv", "fields": [{"name": "a", "type": "int64"}, {"name": "b", "type": "string"}]}
    reordered = {"format": "csv", "fields": [{"name": "b", "type": "string"}, {"name": "a", "type": "int64"}]}
    retyped = {"format": "csv", "fields": [{"name": "a", "type": "float64"}, {"name": "b", "type": "string"}]}

    assert schema_fingerprint(base) == schema_fingerprint(reordered)
    assert schema_fingerprint(base) != schema_fingerprint(retyped)
