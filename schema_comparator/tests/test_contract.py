import json

from schema_comparator.contract import from_contract, to_contract
from schema_comparator.diff import diff_schemas
from schema_comparator.readers import get_reader


def test_contract_round_trips_a_real_schema(hr_v1):
    schema = get_reader(hr_v1).read_schema()
    assert from_contract(json.loads(json.dumps(to_contract(schema)))) == schema


def test_contract_keeps_column_order(hr_v1):
    document = to_contract(get_reader(hr_v1).read_schema())
    assert [c["name"] for c in document["tables"]["employees"]] == ["id", "emp_name", "salary", "legacy_code"]


def test_database_can_be_diffed_against_a_contract(hr_v1, tmp_path):
    contract = tmp_path / "expected.schema.json"
    contract.write_text(
        json.dumps(
            {
                "tables": {
                    "employees": [
                        {"name": "id", "type": "INTEGER", "nullable": False, "is_key": True},
                        {"name": "emp_name", "type": "VARCHAR(50)", "nullable": False},
                        {"name": "salary", "type": "REAL"},
                    ],
                    "departments": [
                        {"name": "id", "type": "INTEGER", "nullable": False, "is_key": True},
                        {"name": "title", "type": "TEXT"},
                    ],
                }
            }
        )
    )
    changes = diff_schemas(get_reader(str(contract)).read_schema(), get_reader(hr_v1).read_schema())
    assert [(c.kind, c.column) for c in changes] == [("COLUMN_ADDED", "legacy_code")]
