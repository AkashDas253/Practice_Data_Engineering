# SchemaComparator

`schema_comparator` is a local tool that records the schema of a database over time, tells you what changed between captures, and compares the schemas of any two sources. It needs no server, no cloud account and only one dependency, `click`.

File schemas are not discovered here. A separate project, File Schema Scraper, scans the files, and this tool reads its output (see below). Schemas can also be supplied as a schema contract.

---

## Key Features

- **Schema History:** Each capture stores a snapshot in a local SQLite file. A capture with no change adds nothing, so running it on a schedule is safe.
- **Change Detection:** Added, dropped and renamed tables and columns, type changes, nullability changes and primary key changes.
- **Breaking vs Safe:** Every change is tagged breaking or non-breaking, and `--fail-on-breaking` makes the command exit with code 1 for use in scripts and CI.
- **Point-in-Time Schema:** Show the schema a source had on any past date.
- **Two-Source Comparison:** Compare any two sources directly, for example a live database against an expected contract.
- **Plain-Language Reports:** Markdown output such as "Column `employees.salary` changed type from REAL to TEXT", or `--format json` for scripts and other tools.
- **Extensible Readers:** Each source type is one small class behind `BaseReader`.

---

## Supported Sources

| Source | Example | Reader | Notes |
| --- | --- | --- | --- |
| SQLite | `hr.db`, `.sqlite`, `.sqlite3` | `SQLiteReader` | Tables and views, read-only |
| MySQL | `mysql://user:pass@host:3306/db` | `MySQLReader` | Reads `information_schema`; needs the `mysql` extra |
| PostgreSQL | `postgresql://user:pass@host:5432/db` | `PostgresReader` | All non-system schemas; tables outside `public` are named `schema.table`; needs the `postgres` extra |
| File Schema Scraper output | `scraped/` | `FileScraperReader` | The scraper's output folder; each scanned file with fields becomes a table |
| Schema contract | `people.schema.json` | `ContractReader` | A schema supplied by another tool or written by hand |

Credentials are never stored. Database sources are recorded as `scheme://host:port/db`.

---

## Using with File Schema Scraper

File Schema Scraper is a separate project that discovers schemas in CSV, JSON, NDJSON and TXT files. This tool reads its output folder and imports none of its code.

```
python -m file_schema_scraper.cli run --input-dir raw --output-dir scraped
schema-comparator capture scraped
```

After the files change, run the scraper again and capture again. The comparator reports what changed:

```
- **BREAKING** Column `orders.json.total` changed type from float64 to string
- Column `users.csv.country` (string) was added
```

How the scraper's output is read:

- The master contracts under `<format>/master/` are used. Run `scan` and `aggregate`, or `run`, before capturing.
- Each scanned file becomes a table named after the file, for example `users.csv`. If two files share a name, the path relative to their shared folder is used. Variant numbers are never used, because the scraper can renumber them between runs.
- Files with no extractable fields, such as plain-text logs and fixed-width files, are skipped.
- Nullability is not compared. The scraper observes it from sample data instead of declaring it, so every field is treated as nullable and adding a column to a file is not flagged as breaking.
- Types are kept as the scraper writes them (`int64`, `float64`, `string`, `boolean`, `union[...]`).

---

## Schema Contract

A contract is a JSON file ending in `.schema.json`:

```json
{
  "tables": {
    "people": [
      {"name": "id", "type": "integer", "nullable": false, "is_key": true},
      {"name": "email", "type": "string"}
    ]
  }
}
```

Only `name` is required. `type` defaults to empty (unknown), `nullable` to `true` and `is_key` to `false`. Type names are normalized, so `string`, `varchar(50)` and `TEXT` all count as text. Column order is the order in the list.

This is the hand-off point for other tools. A tool that discovers schemas from CSV, JSON or Excel files can write this format, and every command here then works on those files. `asof --format json` writes the same format, so a recorded schema can be saved and compared later.

A contract can also describe the schema you expect, and `diff` then shows how a live database differs from it.

---

## Project Structure

```
schema_comparator/
├── schema_comparator/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py            # capture, diff, history, asof commands
│   ├── models.py         # Column, Schema, fingerprint
│   ├── typemap.py        # type families and narrowing detection
│   ├── contract.py       # contract document <-> Schema
│   ├── diff.py           # change detection and breaking classification
│   ├── store.py          # SQLite history store
│   ├── tracker.py        # capture logic
│   ├── report.py         # Markdown and JSON rendering
│   └── readers/
│       ├── __init__.py   # picks a reader for a source
│       ├── base.py       # BaseReader interface
│       ├── dburl.py      # shared database URL parsing
│       ├── sqlite.py
│       ├── mysql.py
│       ├── postgres.py
│       ├── file_scraper.py
│       └── contract.py
├── tests/
├── examples/
│   ├── make_sample_data.py
│   └── quickstart.py
├── pyproject.toml
└── README.md
```

---

## Installation

```
python -m venv venv
source venv/bin/activate  # On Windows: .\venv\Scripts\activate

pip install -e .
pip install -e ".[mysql]"     # MySQL support
pip install -e ".[postgres]"  # PostgreSQL support
pip install -e ".[dev]"       # tests
```

---

## Quickstart

### 1. Generate sample data

```
python examples/make_sample_data.py
```

### 2. Compare two sources

```
schema-comparator diff examples/data/hr_v1.db examples/data/hr_v2.db --report output/diff.md
```

```
# Old vs new

7 change(s), 4 breaking

- **BREAKING** Table `departments` was removed
- Table `offices` was added
- **BREAKING** Column `employees.emp_name` was probably renamed to `employee_name`
- Column `employees.employee_name` type definition changed from VARCHAR(50) to VARCHAR(100)
- **BREAKING** Column `employees.legacy_code` was removed
- Column `employees.hired` (DATE) was added
- **BREAKING** Column `employees.salary` changed type from REAL to TEXT
```

### 3. Track one source over time

```
schema-comparator capture hr.db
schema-comparator capture hr.db --fail-on-breaking
schema-comparator history hr.db --breaking --report output/history.md
schema-comparator asof hr.db --at 2026-01-15
```

Any source type works the same way:

```
schema-comparator capture postgresql://user:password@localhost/hr --format json
schema-comparator capture people.schema.json
```

The history is kept in `schema_history.db` in the current folder. Use `--db` to choose another file. `python -m schema_comparator` works as an alternative to the `schema-comparator` command.

---

## Commands

| Command | Purpose |
| --- | --- |
| `capture SOURCE` | Record the current schema and print what changed since the last capture. `--at` sets the capture time. |
| `diff SOURCE_A SOURCE_B` | Compare two sources directly. A is treated as old, B as new. |
| `history SOURCE` | List every recorded change. `--breaking` filters. |
| `asof SOURCE --at DATE` | Show the schema at a point in time. A bare date means the end of that day. |

Shared options: `--format markdown|json` on every command, `--report FILE` to also write the output to a file (`capture`, `diff`, `history`), `--fail-on-breaking` on `capture` and `diff`, and `--db FILE` to choose the history file. All times are UTC.

---

## Python API

```python
from schema_comparator.diff import diff_schemas
from schema_comparator.readers import get_reader
from schema_comparator.store import HistoryStore
from schema_comparator.tracker import capture

changes = diff_schemas(
    get_reader("examples/data/hr_v1.db").read_schema(),
    get_reader("examples/data/hr_v2.db").read_schema(),
)

with HistoryStore("schema_history.db") as store:
    result = capture(get_reader("examples/data/hr_v1.db"), store)
```

---

## Adding a Reader

Subclass `BaseReader`, implement `name` and `read_schema()`, and register the URL prefix or file name in `readers/__init__.py`. The diff engine, store and CLI need no changes.

---

## How Changes Are Classified

| Change | Breaking |
| --- | --- |
| Table or column removed | Yes |
| Table or column probably renamed | Yes |
| Type family changed (for example `REAL` to `TEXT`) | Yes |
| Column became required (`NOT NULL`) | Yes |
| Primary key changed | Yes |
| Required column added | Yes |
| Nullable column added, table added | No |
| Sized type narrowed (`VARCHAR(100)` to `VARCHAR(50)`, `decimal(10,2)` to `decimal(8,2)`) | Yes |
| Type definition widened or otherwise changed within a family (`VARCHAR(50)` to `VARCHAR(100)`) | No |
| Column now allows empty values | No |

Renames are heuristics. A dropped and an added column in the same table are paired when their types match and their names are at least 60% similar. A dropped and an added table are paired when they have at least two columns and share at least 80% of their (name, type) pairs. Column changes inside a renamed table are still reported. Column order changes are ignored.

---

## Limitations

- The MySQL and PostgreSQL readers are tested against mocked `information_schema` rows, not live servers.
- File schemas come from the scraper's sample-based inference. A nested JSON object appears as one field, and a column that looks numeric in the sample can still hold text later.
- Each scanned file is its own table, so a new file in a series, such as a new month's export, is reported as a table added.
- Contracts are only as accurate as the tool that wrote them. A contract that leaves out `nullable` is treated as nullable, so adding a column to it is not flagged as breaking.
- Table renames inside a database are detected by column similarity only.

---

## Testing

```
python -m pytest
python -m pytest --cov=schema_comparator
```
