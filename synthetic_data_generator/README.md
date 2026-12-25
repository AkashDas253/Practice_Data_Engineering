# synthetic_data_generator

YAML-driven synthetic data generators for data engineering practice. Each generator turns one YAML file into one kind of output: a CSV, JSON or Parquet file, a SQLite or DuckDB table, a stream of events to a file, a folder of files, a Kafka topic, or an HTTP server. A coordinator runs a whole folder of YAML files at once with one shared seed.

Every generator is a separate folder with no shared code. You can run it, test it or delete it on its own, and adding a new one touches nothing that exists.

## Documentation

| File | Read it for |
|---|---|
| `README.md` (this file) | What the project does, how to install and run it, samples, the coordinator, tests |
| [GENERATORS.md](GENERATORS.md) | The YAML reference for every generator, column types and how each target stores them |
| [ARCHITECTURE.md](ARCHITECTURE.md) | How it is built, why it is built that way, and how to extend it. Read this before changing the design |

## Features

- **Ten generators** across batch and stream, all driven by a YAML file and all callable from a CLI or from Python with only the YAML path.
- **Nine column types** shared by all of them: `sequence`, `int`, `float`, `category`, `bool`, `uuid`, `date`, `timestamp` and (streams) `event_time`, each with an optional `null_rate`.
- **Reproducible**: the same seed gives the same data. The seed comes from the YAML, else the caller, else it is random and reported back so the run can be repeated.
- **Safe writes**: files are written to a temporary name and renamed, databases load in one transaction with rollback, and stream part files appear only when complete.
- **A coordinator** that matches `<name>_<type>.yaml` files to generators, shares one seed, runs them in parallel and prints one report. A failing generator never stops the others.
- **One result contract**: `run()` never raises and always returns the same dict, so any caller can check `status`, `rows`, `output`, `seed`, `seconds` and `error`.
- **Light on resources**: batch output is generated in batches, so memory does not grow with the row count, and nothing needs Docker except the optional Kafka check.
- **Tested**: about 410 unit tests, with the optional-package ones skipped automatically when the package is not installed.

## Generators

| Folder | Output | Needs |
|---|---|---|
| `csv_batch` | one CSV file | `pyyaml` |
| `json_batch` | one JSON file, array or NDJSON | `pyyaml` |
| `sqlite_batch` | a table in a SQLite database | `pyyaml` |
| `parquet_batch` | one typed Parquet file | `pyarrow` |
| `duckdb_batch` | a table in a DuckDB database | `duckdb` |
| `json_stream` | JSON events at a set rate to a file, stdout or an HTTP endpoint (pushes) | `pyyaml` |
| `file_stream` | CSV or NDJSON files dropped into a folder at a set rate | `pyyaml` |
| `parquet_stream` | Parquet files dropped into a folder at a set rate | `pyarrow` |
| `kafka_stream` | JSON events to a Kafka topic at a set rate | `confluent-kafka` |
| `http_stream` | a local HTTP server that streams JSON events to each client that connects (pulls) | `pyyaml` |

Batch generators write a fixed number of `rows`. Stream generators run until `events` or `duration` is reached, at `rate` events per second. `http_stream` serves clients, so its `duration` is how long the server stays up and `events` is how many each client gets. Every field is in [GENERATORS.md](GENERATORS.md).

## Install

Python 3.10 or newer.

```
pip install -r requirements.txt
```

| Package | Used by |
|---|---|
| `pyyaml` | everything |
| `pyarrow` | `parquet_batch`, `parquet_stream` |
| `duckdb` | `duckdb_batch` |
| `pytest` | the tests |
| `tzdata` | Windows only, installed automatically. `pyarrow` needs it to read timezone-aware timestamps |
| `confluent-kafka` | `kafka_stream` only. Not in `requirements.txt`, install it with `pip install confluent-kafka` if you need it |

Only `pyyaml` is needed for CSV, JSON, SQLite, `json_stream`, `file_stream` and `http_stream`. A generator whose package is missing returns an error result and does not stop the others. Everything is free and open source.

## Quick start

Run everything from the project root (the folder that holds this file).

Run one generator on a sample config:

```
python -m csv_batch.cli --config csv_batch/tests/test_orders_csv_batch.yaml --seed 42
```

It prints one JSON line with the status, rows written, output path and the seed used. The CSV is written next to the YAML file. Each generator has a sample like this in its `tests/` folder.

Call it from Python:

```python
from csv_batch.api import run

result = run("/abs/path/orders_csv_batch.yaml", seed=42)
```

Run several at once with the coordinator. Put configs named `<name>_<type>.yaml` in a folder:

```
mkdir my_configs
cp csv_batch/tests/test_orders_csv_batch.yaml my_configs/orders_csv_batch.yaml
cp json_batch/tests/test_orders_json_batch.yaml my_configs/orders_json_batch.yaml
cp sqlite_batch/tests/test_orders_sqlite_batch.yaml my_configs/shop_sqlite_batch.yaml
python -m coordinator.cli --configs-dir my_configs --seed 42
```

A minimal config looks like this:

```yaml
output:
  path: orders.csv

rows: 1000

columns:
  - name: order_id
    type: sequence
    start: 1000
  - name: amount
    type: float
    min: 5
    max: 500
  - name: city
    type: category
    values: [Kolkata, Delhi, Mumbai]
    weights: [3, 2, 2]
  - name: coupon
    type: category
    values: [SAVE10, FREESHIP]
    null_rate: 0.7
```

## Seeds

The seed decides the data, so the same seed gives the same values. Highest precedence first:

1. `seed` in the YAML file
2. the seed passed by the caller (`--seed`, or the argument to `run()`)
3. a random seed

The seed used is always in the result, so a random run can be repeated by passing that number back. The coordinator passes one seed to every generator, so a whole folder is reproducible from a single number. `event_time` is the real clock, so it is the one value that always differs between runs.

## Coordinator

Runs a folder of YAML files. It matches each file to a generator by the end of its name, gives every generator the same seed, runs them in parallel processes and prints one summary. It contains no generation logic: it only calls each generator's `run(yaml_path, seed)`.

```
python -m coordinator.cli --configs-dir /abs/path/configs
python -m coordinator.cli --configs-dir /abs/path/configs --seed 42 --workers 4
python -m coordinator.cli --config /abs/path/orders_csv_batch.yaml --config /abs/path/clicks_json_stream.yaml
python -m coordinator.cli --configs-dir /abs/path/configs --json
```

| Option | Meaning |
|---|---|
| `--configs-dir` | Run every YAML file in the folder (not sub-folders) |
| `--config` | Run one file. Repeat it for several. Use either this or `--configs-dir`, not both |
| `--seed` | Seed shared by every generator. If missing, one random seed is picked and shared |
| `--workers` | How many generators run at once. Default is one per job, up to the CPU count |
| `--json` | Print the summary as JSON instead of the text report |

Exit codes: `0` all jobs succeeded, `1` at least one job failed, `2` nothing ran (missing folder, empty folder or invalid options).

### File names

A file is named `<name>_<type>.yaml` (or `.yml`), where `<type>` is a generator in the registry:

```
orders_csv_batch.yaml      -> csv_batch
orders_json_batch.yaml     -> json_batch
shop_sqlite_batch.yaml     -> sqlite_batch
shop_duckdb_batch.yaml     -> duckdb_batch
events_parquet_batch.yaml  -> parquet_batch
clicks_json_stream.yaml    -> json_stream
drops_file_stream.yaml     -> file_stream
clicks_parquet_stream.yaml -> parquet_stream
clicks_kafka_stream.yaml   -> kafka_stream
clicks_http_stream.yaml    -> http_stream
```

The longest matching type wins, a name part is required (`csv_batch.yaml` alone matches nothing), and files starting with `.` are ignored. A YAML file that matches no type is reported as an error and the rest still run, so a typo in a name is never silently skipped.

### Report

```
seed 42 | 3 jobs | 2 succeeded | 1 failed | 0.31s
ok    csv_batch       orders_csv_batch.yaml     250 rows  0.01s  /abs/path/orders.csv
ok    json_stream     clicks_json_stream.yaml   10 rows   0.0s   /abs/path/clicks.ndjson
FAIL  sqlite_batch    shop_sqlite_batch.yaml    OperationalError: table "orders" already exists
```

### From Python

```python
from coordinator.api import run_directory, run_files

summary = run_directory("/abs/path/configs", seed=42, workers=4)
summary = run_files(["/abs/path/orders_csv_batch.yaml"], seed=42)
```

`summary` has `status`, `seed`, `total`, `succeeded`, `failed`, `seconds`, `error` (`no config files to run` when nothing was found) and `results`, one entry per file in file name order. Each entry is the generator's own result plus `config` (the YAML path) and `datatype` (the matched type, `None` if nothing matched). `run_directory` raises `NotADirectoryError` for a bad folder. A generator that raises, or returns something unexpected, is reported as an error entry.

### Things to know

- A `seed` written in a YAML file still wins for that file only, and its entry shows the seed it used.
- Generators run in separate processes, so one cannot affect another.
- Do not use `output.type: stdout` in a `json_stream` config under the coordinator: the events would mix into the report. Use a file output.
- Stream generators run for their full `duration` or `events`, so a folder that includes them takes at least as long as the slowest one.
- `http_stream` serves clients for its whole `duration` (or until `stop_after_clients`), so keep that short in a folder you run often. Give each one its own `server.port_file`, or leave the port out so they do not clash.

## Sample configs

`samples/` has a ready-to-run config for every generator, with finance and commerce data. Output goes to `samples/output/`, which is created on the first run and ignored by git. Run everything from the project root.

| File | Generator | What it makes |
|---|---|---|
| `orders_csv_batch.yaml` | `csv_batch` | 1,000 e-commerce orders |
| `customers_json_batch.yaml` | `json_batch` | 500 customers as one JSON array |
| `bank_sqlite_batch.yaml` | `sqlite_batch` | 2,000 bank transactions in a SQLite table |
| `trades_parquet_batch.yaml` | `parquet_batch` | 5,000 stock trades, 5 row groups |
| `sales_duckdb_batch.yaml` | `duckdb_batch` | 3,000 sales rows in a DuckDB table |
| `clicks_json_stream.yaml` | `json_stream` | 100 click events at 20 per second |
| `payments_file_stream.yaml` | `file_stream` | 100 payments as 4 NDJSON files at 25 per second |
| `ticks_parquet_stream.yaml` | `parquet_stream` | 100 price ticks as 4 Parquet files at 25 per second |
| `needs_broker/clicks_kafka_stream.yaml` | `kafka_stream` | 50 click events to a Kafka topic |
| `needs_client/clicks_http_stream.yaml` | `http_stream` | a local server that streams 100 click events to each client that connects |

```
python -m coordinator.cli --configs-dir samples --seed 42
python -m coordinator.cli --config samples/bank_sqlite_batch.yaml --seed 42
```

The streams take about 4 to 5 seconds, and the batch ones run beside them. Add `--json` for machine-readable output, or `--workers 1` to run one at a time. The Kafka and HTTP samples are in their own folders so they do not fail or hold up the whole-folder run when no broker or client is there.

### What re-running does

- CSV, JSON and Parquet batch files are overwritten on each run.
- The SQLite and DuckDB samples use `if_exists: replace`, so you can run them again. Change it to `append` to keep adding rows, or `fail` to refuse when the table exists.
- The stream samples add to what is already there: `clicks.ndjson` gets 100 more lines, and the file and Parquet streams continue the `part_NNNNNN` numbering. Delete `samples/output/` to start clean.

### Check the results by hand

Run the same seed twice and the batch files come out identical. Leave `--seed` off and a random one is chosen and printed.

```
python -c "import sqlite3; c = sqlite3.connect('samples/output/bank.db'); print(c.execute('select txn_type, count(*), round(sum(amount),2) from transactions group by 1').fetchall())"
python -c "import duckdb; print(duckdb.connect('samples/output/sales.duckdb').execute('select region, count(*) from sales group by 1').fetchall())"
python -c "import pyarrow.parquet as pq; print(pq.read_table('samples/output/trades.parquet').slice(0, 3).to_pylist())"
```

Expected sizes: `orders.csv` has 1,000 data rows, `customers.json` 500 records, `bank.db` 2,000 rows, `trades.parquet` 5,000 rows in 5 row groups, `sales.duckdb` 3,000 rows, `clicks.ndjson` 100 lines per run, and `payments/` and `ticks/` 4 part files each.

To check seeds, run the same generator twice with the same `--seed` and compare file hashes: they match. A different seed gives a different hash.

```
python -m csv_batch.cli --config samples/orders_csv_batch.yaml --seed 42
python -c "import hashlib; print(hashlib.sha256(open('samples/output/orders.csv','rb').read()).hexdigest())"
```

To watch a stream arrive, run `json_stream` on `samples/clicks_json_stream.yaml` and, in a second terminal, follow the file (`Get-Content samples\output\clicks.ndjson -Wait -Tail 3` in PowerShell, `tail -f samples/output/clicks.ndjson` elsewhere).

### The HTTP sample

```
python -m http_stream.cli --config samples/needs_client/clicks_http_stream.yaml --seed 42
```

It prints `listening on http://127.0.0.1:<port>/events`, with the port chosen automatically. In a second terminal fetch it with `curl http://127.0.0.1:<port>/events` and you get 100 events over about 5 seconds. Press Ctrl+C to stop the server, or wait for its 60 seconds. To fix the port, add `port: 8765` under `server:`; if something else is using it the run stops straight away with a port in use error.

### The Kafka sample

```
python -m kafka_stream.cli --config samples/needs_broker/clicks_kafka_stream.yaml --seed 42
```

It needs a running broker; see the Kafka section of [GENERATORS.md](GENERATORS.md) for a local recipe. Without `confluent-kafka` it fails with a clear error, and with it but no broker it fails after about 10 seconds instead of hanging.

### Make your own

Copy a sample and keep the name ending in `_<generator>.yaml`. The coordinator uses that ending to pick the generator, for example `loans_csv_batch.yaml`.

## Tests

```
python -m pytest -q
```

Or one generator: `python -m pytest sqlite_batch/tests -q`. Or the coordinator: `python -m pytest coordinator/tests -q`.

The tests that write real Parquet and DuckDB files are skipped when `pyarrow` or `duckdb` is not installed, and the config, SQL and value tests for those generators still run. `kafka_stream` is tested with a fake producer, so its tests need no broker. The `http_stream` tests start real servers on `127.0.0.1` with automatically chosen ports, and the `json_stream` HTTP tests start a local receiver. The stream timing tests use wide margins so they are stable on a slow or busy machine.

Each generator's `tests/` folder also holds a sample config, named `test_<name>_<generator>.yaml`, that you can copy as a starting point. `coordinator/tests/test_samples.py` checks that every generator has a sample in `samples/` and that the sample loads.

## Project layout

```
synthetic_data_generator/
├── README.md  GENERATORS.md  ARCHITECTURE.md
├── requirements.txt  .gitignore
├── coordinator/        registry, scanner, runner, report, api, cli, tests
├── csv_batch/          api, cli, config, engine, sink, tests
├── json_batch/         api, cli, config, engine, sink, tests
├── sqlite_batch/       api, cli, config, engine, schema, sink, tests
├── parquet_batch/      api, cli, config, engine, schema, sink, tests
├── duckdb_batch/       api, cli, config, engine, schema, sink, tests
├── json_stream/        api, cli, config, engine, pacing, sink, tests
├── file_stream/        api, cli, config, engine, pacing, sink, tests
├── parquet_stream/     api, cli, config, engine, pacing, schema, sink, tests
├── kafka_stream/       api, cli, config, engine, pacing, sink, tests
├── http_stream/        api, cli, config, engine, pacing, server, tests
└── samples/            ready-to-run configs, output/ is created on use
```

Generators sit at the same level as the coordinator, with no shared folder and no `generators/` folder. See [ARCHITECTURE.md](ARCHITECTURE.md) for why.

## Limits

- Records are flat. Nested JSON objects and arrays are not supported.
- There are no realistic fake names or emails, only the column types above.
- The coordinator runs jobs in parallel and cannot order dependent ones, such as customers before orders.
- `duckdb_batch` inserts rows one batch at a time, which is fine for up to a few hundred thousand rows. For millions, write Parquet and load it with DuckDB.
- `http_stream` serves plain HTTP with no TLS or authentication, and every client gets the same sequence for a seed.
- `kafka_stream` is covered by fake-producer tests only. Run it against a real broker before relying on it.
- Stream pacing is accurate to about 15 ms on Windows, because of the operating system's sleep granularity.

More known limits and ideas for upgrades are in [ARCHITECTURE.md](ARCHITECTURE.md).
