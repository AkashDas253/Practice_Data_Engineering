import json

import pytest

from schema_comparator.readers import get_reader
from schema_comparator.readers.file_scraper import FileScraperReader, table_names

USERS = [("user_id", "int64", False), ("username", "string", False), ("score", "float64", True)]
ORDERS = [("order_id", "int64", False), ("discount", "boolean", True)]


def by_name(columns):
    return {c.name: c for c in columns}


def test_each_scanned_file_becomes_a_table(write_scraper_output):
    out = write_scraper_output(
        [("csv", ["/data/users_v1.csv"], USERS), ("json", ["/data/orders.json"], ORDERS)]
    )
    reader = get_reader(str(out))
    schema = reader.read_schema()

    assert isinstance(reader, FileScraperReader)
    assert reader.name == str(out.resolve())
    assert sorted(schema) == ["orders.json", "users_v1.csv"]

    users = by_name(schema["users_v1.csv"])
    assert users["user_id"].norm_type == "integer"
    assert users["score"].norm_type == "float"
    assert all(c.nullable for c in schema["users_v1.csv"] + schema["orders.json"])
    assert users["username"].raw_type == "string" and users["username"].norm_type == "text"
    assert [c.position for c in schema["users_v1.csv"]] == [1, 2, 3]
    assert by_name(schema["orders.json"])["discount"].norm_type == "boolean"


def test_files_sharing_a_variant_get_the_same_columns(write_scraper_output):
    out = write_scraper_output([("csv", ["/data/a.csv", "/data/b.csv"], USERS)])
    schema = get_reader(str(out)).read_schema()

    assert sorted(schema) == ["a.csv", "b.csv"]
    assert [c.name for c in schema["a.csv"]] == [c.name for c in schema["b.csv"]]
    assert {c.table for c in schema["b.csv"]} == {"b.csv"}


def test_files_without_fields_are_skipped(write_scraper_output):
    out = write_scraper_output([("csv", ["/data/users.csv"], USERS), ("txt", ["/data/app.log.txt"], [])])

    assert list(get_reader(str(out)).read_schema()) == ["users.csv"]


def test_table_names_do_not_depend_on_variant_numbering(write_scraper_output):
    first = write_scraper_output(
        [("csv", ["/data/users.csv"], USERS), ("csv", ["/data/accounts.csv"], ORDERS)], name="first"
    )
    renumbered = write_scraper_output(
        [("csv", ["/data/accounts.csv"], ORDERS), ("csv", ["/data/users.csv"], USERS)], name="second"
    )

    assert get_reader(str(first)).read_schema() == get_reader(str(renumbered)).read_schema()


def test_repeated_file_names_use_relative_paths(write_scraper_output):
    out = write_scraper_output(
        [("csv", ["/data/2025/sales.csv", "/data/2026/sales.csv", "/data/2026/other.csv"], USERS)]
    )

    assert sorted(get_reader(str(out)).read_schema()) == ["2025/sales.csv", "2026/other.csv", "2026/sales.csv"]


@pytest.mark.parametrize(
    "paths, expected",
    [
        (["/data/users.csv"], ["users.csv"]),
        (["users.csv"], ["users.csv"]),
        (["C:\\data\\users.csv", "C:\\data\\orders.csv"], ["users.csv", "orders.csv"]),
        (["C:\\data\\a\\x.csv", "C:\\data\\b\\x.csv"], ["a/x.csv", "b/x.csv"]),
        (["/d/x.csv", "/d/sub/y.csv", "/d/sub/x.csv"], ["x.csv", "sub/y.csv", "sub/x.csv"]),
        ([], []),
    ],
)
def test_table_names(paths, expected):
    assert table_names(paths) == expected


def test_union_types_are_kept_as_written(write_scraper_output):
    out = write_scraper_output([("json", ["/data/e.json"], [("value", "union[boolean,int64]", False)])])
    value = get_reader(str(out)).read_schema()["e.json"][0]

    assert value.raw_type == "union[boolean,int64]" and value.norm_type == "other"


def test_folder_without_master_contracts_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="aggregate"):
        get_reader(str(tmp_path)).read_schema()


def test_malformed_master_is_rejected(write_scraper_output):
    out = write_scraper_output([("csv", ["/data/users.csv"], USERS)])
    (out / "csv" / "master" / "master_csv_delimited_variant_001.schema.json").write_text('{"fields": 1}')
    with pytest.raises(ValueError, match="not a File Schema Scraper master contract"):
        get_reader(str(out)).read_schema()

    (out / "csv" / "master" / "master_csv_delimited_variant_001.schema.json").write_text("{broken")
    with pytest.raises(ValueError, match="Invalid JSON"):
        get_reader(str(out)).read_schema()


def test_two_files_cannot_share_a_table_name(write_scraper_output):
    out = write_scraper_output([("csv", ["/a/x.csv", "/a/x.csv"], USERS)])

    with pytest.raises(ValueError, match="Two scanned files"):
        get_reader(str(out)).read_schema()


def test_a_raw_scraper_file_points_to_the_output_folder(write_scraper_output):
    out = write_scraper_output([("csv", ["/data/users.csv"], USERS)])
    master = out / "csv" / "master" / "master_csv_delimited_variant_001.schema.json"

    with pytest.raises(ValueError, match="output folder"):
        get_reader(str(master)).read_schema()


def test_unsupported_source_message_mentions_scraper_folder():
    with pytest.raises(ValueError, match="File Schema Scraper output folder"):
        get_reader("data.csv")


def test_scraper_output_changes_are_tracked_over_time(write_scraper_output, tmp_path):
    from click.testing import CliRunner

    from schema_comparator.cli import main

    db = str(tmp_path / "history.db")
    out = write_scraper_output([("csv", ["/data/users.csv"], USERS)])

    def run(*args):
        return CliRunner().invoke(main, [*args, "--db", db])

    assert "Baseline" in run("capture", str(out), "--at", "2026-01-01").output

    write_scraper_output(
        [
            (
                "csv",
                ["/data/users.csv"],
                [("user_id", "int64", False), ("username", "string", False), ("score", "string", True),
                 ("country", "string", True)],
            ),
            ("json", ["/data/orders.json"], ORDERS),
        ]
    )
    result = run("capture", str(out), "--at", "2026-02-01", "--fail-on-breaking")

    assert result.exit_code == 1
    assert "Column `users.csv.score` changed type from float64 to string" in result.output
    assert "Column `users.csv.country` (string) was added" in result.output
    assert "Column `users.csv.country` (string) was added and is required" not in result.output
    assert "Table `orders.json` was added" in result.output


def test_two_scraper_runs_can_be_compared_directly(write_scraper_output):
    from click.testing import CliRunner

    from schema_comparator.cli import main

    old = write_scraper_output([("csv", ["/data/users.csv"], USERS)], name="old")
    new = write_scraper_output([("csv", ["/data/users.csv"], USERS[:2])], name="new")
    result = CliRunner().invoke(main, ["diff", str(old), str(new), "--format", "json"])

    changes = json.loads(result.output)
    assert [(c["kind"], c["column"]) for c in changes] == [("COLUMN_DROPPED", "score")]
