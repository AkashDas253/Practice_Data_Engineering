from file_schema_scraper.cli import cli


def test_scan_command_writes_variants_and_manifest(cli_runner, variant_dir, tmp_path):
    output_dir = tmp_path / "schemas"

    result = cli_runner.invoke(
        cli, ["scan", "--input-dir", str(variant_dir), "--output-dir", str(output_dir)]
    )

    assert result.exit_code == 0
    assert "[COMPLETE] 2 variants" in result.output
    assert (output_dir / "manifest.schema.json").exists()
    assert len(list(output_dir.glob("csv/variants/*.schema.json"))) == 2


def test_aggregate_command_reads_the_scan_output(cli_runner, variant_dir, tmp_path):
    output_dir = tmp_path / "schemas"
    cli_runner.invoke(
        cli, ["scan", "--input-dir", str(variant_dir), "--output-dir", str(output_dir)]
    )

    result = cli_runner.invoke(cli, ["aggregate", "--output-dir", str(output_dir)])

    assert result.exit_code == 0
    assert len(list(output_dir.glob("csv/master/*.schema.json"))) == 2
    assert (output_dir / "master_manifest.schema.json").exists()


def test_run_command_scans_and_aggregates(cli_runner, scenario_dir, tmp_path):
    output_dir = tmp_path / "schemas"

    result = cli_runner.invoke(
        cli, ["run", "--input-dir", str(scenario_dir), "--output-dir", str(output_dir)]
    )

    assert result.exit_code == 0
    assert len(list(output_dir.glob("*/master/*.schema.json"))) == 14


def test_components_command_lists_every_stage(cli_runner):
    result = cli_runner.invoke(cli, ["components"])

    assert result.exit_code == 0
    for component in ("detector:universal", "scanner:csv", "validator:txt_validation", "aggregator:json"):
        assert component in result.output


def test_scan_rejects_a_missing_input_directory(cli_runner, tmp_path):
    result = cli_runner.invoke(
        cli,
        ["scan", "--input-dir", str(tmp_path / "missing"), "--output-dir", str(tmp_path / "out")],
    )

    assert result.exit_code == 2
    assert "does not exist" in result.output


def test_scan_requires_both_options(cli_runner, variant_dir):
    result = cli_runner.invoke(cli, ["scan", "--input-dir", str(variant_dir)])

    assert result.exit_code == 2
    assert "--output-dir" in result.output
