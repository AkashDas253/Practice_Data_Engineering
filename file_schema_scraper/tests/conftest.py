import importlib.util
import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from file_schema_scraper.core import SchemaScraperEngine

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def sample_data_dir(tmp_path) -> Path:
    data_dir = tmp_path / "data"
    data_dir.mkdir()

    (data_dir / "test.csv").write_text(
        "id,name,amount\n"
        "1,alpha,10.5\n"
        "2,beta,20.0\n",
        encoding="utf-8",
    )

    (data_dir / "test.json").write_text(
        json.dumps([
            {"item_id": 1, "status": "active"},
            {"item_id": 2, "status": "pending", "extra": True},
        ]),
        encoding="utf-8",
    )

    (data_dir / "test.ndjson").write_text(
        '{"item_id":1,"status":"active"}\n'
        '{"item_id":2,"status":"pending","extra":true}\n',
        encoding="utf-8",
    )

    (data_dir / "test_pipe.txt").write_text(
        "id|name|amount\n"
        "1|alpha|10.5\n"
        "2|beta|20.0\n",
        encoding="utf-8",
    )

    (data_dir / "test_semicolon.txt").write_text(
        "id;name;amount\n"
        "1;alpha;10.5\n"
        "2;beta;20.0\n",
        encoding="utf-8",
    )

    (data_dir / "test_key_value.txt").write_text(
        "id=1;name=alpha;active=true\n"
        "id=2;name=beta;active=false\n",
        encoding="utf-8",
    )

    (data_dir / "test_plain.txt").write_text(
        "Application started.\n"
        "Loading configuration.\n"
        "Application ready.\n",
        encoding="utf-8",
    )

    (data_dir / "test_empty.txt").write_text(
        "",
        encoding="utf-8",
    )

    (data_dir / "test_invalid.ndjson").write_text(
        '{"id":1}\n'
        'invalid-json\n'
        '{"id":2}\n',
        encoding="utf-8",
    )

    return data_dir


@pytest.fixture
def scenario_dir(tmp_path) -> Path:
    spec = importlib.util.spec_from_file_location(
        "generate_files", ROOT / "examples" / "generate_files.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    target = tmp_path / "scenarios"
    module.generate_multi_scenario_files(target)
    return target


@pytest.fixture
def variant_dir(tmp_path) -> Path:
    data_dir = tmp_path / "raw_data"
    data_dir.mkdir()

    (data_dir / "users_v1.csv").write_text(
        "user_id,username,score\n"
        "1,alice,95.5\n",
        encoding="utf-8",
    )

    (data_dir / "users_v2.csv").write_text(
        "user_id,username,score,country\n"
        "2,bob,82.0,USA\n",
        encoding="utf-8",
    )

    return data_dir


@pytest.fixture
def write_file(tmp_path):
    def write(name: str, content: str) -> Path:
        path = tmp_path / name
        path.write_text(content, encoding="utf-8")
        return path

    return write


@pytest.fixture
def run_engine(tmp_path):
    def run(input_dir, aggregate=False):
        output_dir = tmp_path / "out"
        engine = SchemaScraperEngine(str(input_dir), str(output_dir))
        variants = engine.run_scan()
        masters = engine.run_aggregation() if aggregate else []
        return output_dir, variants, masters

    return run


@pytest.fixture
def load_json():
    def load(path: Path) -> dict:
        return json.loads(Path(path).read_text(encoding="utf-8"))

    return load


@pytest.fixture
def file_schema():
    def build(name: str, fields: list, num_rows: int = 1) -> dict:
        return {
            "file_name": name,
            "file_path": name,
            "fields": [
                {"name": field[0], "type": field[1], **(field[2] if len(field) > 2 else {})}
                for field in fields
            ],
            "num_rows": num_rows,
        }

    return build


@pytest.fixture
def make_payload():
    def build(fmt, variant_id, file_schemas, structure_type="tabular"):
        return {
            "format": fmt,
            "structure_type": structure_type,
            "variant_id": variant_id,
            "schema_signature": "test-signature",
            "total_files": len(file_schemas),
            "file_schemas": file_schemas,
        }

    return build


@pytest.fixture
def cli_runner() -> CliRunner:
    return CliRunner()
