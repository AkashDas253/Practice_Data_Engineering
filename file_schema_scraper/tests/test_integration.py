def test_end_to_end_engine_pipeline(sample_data_dir, run_engine, load_json):
    output_dir, intermediate_files, aggregated_outputs = run_engine(
        sample_data_dir, aggregate=True
    )

    assert intermediate_files
    assert aggregated_outputs

    formats_found = set()

    for path in aggregated_outputs:
        contract = load_json(path)

        formats_found.add(contract["format"])

        assert contract["total_source_files"] >= 1
        assert isinstance(contract["fields"], list)

    assert {"csv", "json", "ndjson", "txt"} <= formats_found

    manifest = load_json(output_dir / "master_manifest.schema.json")

    assert manifest["master_schema_count"] == len(aggregated_outputs)


def test_end_to_end_on_every_scenario(scenario_dir, run_engine, load_json):
    output_dir, variants, masters = run_engine(scenario_dir, aggregate=True)

    assert len(masters) == len(variants) == 14

    total_files = sum(load_json(path)["total_source_files"] for path in masters)

    assert total_files == len(list(scenario_dir.iterdir()))
