# Generators reference

The YAML reference for every generator, and the rules they all share. For installing and running, see [README.md](README.md). For how they are built, see [ARCHITECTURE.md](ARCHITECTURE.md).

- [Shared rules](#shared-rules)
- [Column types](#column-types)
- Batch generators: [csv_batch](#csv_batch), [json_batch](#json_batch), [sqlite_batch](#sqlite_batch), [parquet_batch](#parquet_batch), [duckdb_batch](#duckdb_batch)
- Stream generators: [json_stream](#json_stream), [file_stream](#file_stream), [parquet_stream](#parquet_stream), [kafka_stream](#kafka_stream), [http_stream](#http_stream)

## Shared rules

### Running one generator

Every generator has a command line and a Python function that behave the same way. From the project root (the folder that holds the generator folders):

```
python -m <generator>.cli --config /abs/path/<name>_<generator>.yaml [--seed 42]
```

```python
from <generator>.api import run

result = run("/abs/path/<name>_<generator>.yaml", seed=42)
```

The CLI prints the result as one JSON line on stdout and exits with 0 on success and 1 on error. The exceptions are `json_stream`, which prints it on **stderr** so stdout stays free for events when `output.type` is `stdout`, and `http_stream`, which does the same so it sits beside the `listening on` line.

### The result

`run(yaml_path, seed=None)` never raises, even when a package is missing or the target is unreachable. It always returns a dict:

| Key | Meaning |
|---|---|
| `status` | `success` or `error` |
| `rows` | rows or events written. On an error it counts what was finished before the failure |
| `output` | where the data went: a file path, folder, URL or `kafka://servers/topic`. Empty if the config could not be read |
| `seed` | the seed that was actually used |
| `seconds` | run time |
| `error` | the error message, or `None` |

Extra keys: `table` (`sqlite_batch`, `duckdb_batch`), `files` (`file_stream`, `parquet_stream`), `port` and `clients` (`http_stream`).

### Seed

Highest precedence first:

1. `seed` in the YAML
2. the `seed` argument or `--seed` flag
3. a random seed

The seed used is always returned in the result, so a random run can be repeated by passing that number back. The same seed gives the same values in the same order. `event_time` is the real clock, so it is the one value that always differs between runs.

### Paths

Every output path in a YAML file is either absolute or relative to **the folder that holds the YAML file**, not to where you run the command. A relative path therefore lands next to its config.

### Batch fields

Used by the five batch generators.

| Field | Required | Default | Notes |
|---|---|---|---|
| `rows` | yes | | Positive integer |
| `batch_size` | no | `10000` | Rows generated and written per batch. Memory use depends on this, not on `rows` |
| `seed` | no | | Integer |
| `columns` | yes | | Non-empty list. Names must be unique (ignoring case for the database generators) |

### Stream fields

Used by `json_stream`, `file_stream`, `parquet_stream` and `kafka_stream`. `http_stream` reads them slightly differently, see its section.

| Field | Required | Default | Notes |
|---|---|---|---|
| `rate` | no | `10` | Events per second. `0` means as fast as possible |
| `duration` | one of the two | | Stop after this many seconds |
| `events` | one of the two | | Stop after this many events |
| `seed` | no | | Integer |
| `columns` | yes | | Non-empty list. Names must be unique |

At least one of `duration` and `events` is required so a stream always ends. If both are set, whichever is reached first stops it.

## Column types

All generators share the same column types. Every column has `name`, `type` and an optional `null_rate` between 0 and 1 (the share of rows that get a null). A new type is added once in each generator's `engine.py`.

| Type | Options | Value |
|---|---|---|
| `sequence` | `start` (1), `step` (1) | `start + index * step` |
| `int` | `min`, `max` | random integer in the range |
| `float` | `min`, `max`, `decimals` (2) | random float in the range |
| `category` | `values`, `weights` (optional) | one of the values |
| `bool` | `true_rate` (0.5) | true or false |
| `uuid` | | version 4 UUID, repeatable with a seed |
| `date` | `start`, `end` | a date between the two |
| `timestamp` | `start`, `end` | a date and time between the two |
| `event_time` | | streams only: current UTC time when the event is produced, ISO 8601 with milliseconds |

`start` and `end` accept `2024-01-31` or `2024-01-31 08:30:00`.

How each type is stored by each target:

| Type | CSV | JSON and streams | SQLite | DuckDB | Parquet |
|---|---|---|---|---|---|
| `sequence` | number | number | `INTEGER`, `REAL` if `start` or `step` is a float | `BIGINT`, `DOUBLE` if float | `int64`, `double` if float |
| `int` | number | number | `INTEGER` | `BIGINT` | `int64` |
| `float` | number | number | `REAL` | `DOUBLE` | `double` |
| `category` | text | the value | from the values: `TEXT`, `BOOLEAN`, `INTEGER` or `REAL` | `VARCHAR`, `BOOLEAN`, `BIGINT` or `DOUBLE` | `string`, `bool`, `int64` or `double` |
| `bool` | `True` or `False` | `true` or `false` | `BOOLEAN` holding 0 or 1 | `BOOLEAN` | `bool` |
| `uuid` | text | string | `TEXT` | `VARCHAR` | `string` |
| `date` | `YYYY-MM-DD` | `YYYY-MM-DD` | `DATE` holding text | `DATE` | `date32` |
| `timestamp` | `YYYY-MM-DD HH:MM:SS` | `YYYY-MM-DD HH:MM:SS` | `TIMESTAMP` holding text | `TIMESTAMP`, no time zone | `timestamp[us]`, no time zone |
| `event_time` | text | ISO 8601 text | | | `timestamp[us]` in UTC |
| null | empty field | `null` | `NULL` | `NULL` | real Parquet null |

For database and Parquet targets a `category` takes its type from its values. Mixing text and numbers in one `category` is an error. SQLite has no separate boolean, date or timestamp storage, so those declared types hold integers and text. Column names are quoted in the database generators, so spaces and reserved words are fine.

---

# Batch generators

## csv_batch

Writes a synthetic CSV file. Needs only `pyyaml`.

```yaml
output:
  path: orders_out.csv
  delimiter: ","
  header: true

rows: 1000
batch_size: 10000
seed: 42

columns:
  - name: order_id
    type: sequence
    start: 1000
```

| Field | Required | Default | Notes |
|---|---|---|---|
| `output.path` | yes | | Absolute, or relative to the YAML file's folder |
| `output.delimiter` | no | `,` | Single character |
| `output.header` | no | `true` | Write the column names as the first line |

Plus the [batch fields](#batch-fields). Missing values are written as empty fields. The file is written to a temporary file and renamed at the end.

## json_batch

Writes a synthetic JSON file, either as one JSON array or as line-delimited JSON. Needs only `pyyaml`.

```yaml
output:
  path: orders_out.json
  format: array

rows: 1000
batch_size: 10000
seed: 42
```

| Field | Required | Default | Notes |
|---|---|---|---|
| `output.path` | yes | | Absolute, or relative to the YAML file's folder |
| `output.format` | no | `array` | `array` or `ndjson` |

| Format | File content |
|---|---|
| `array` | One valid JSON array with one record per line. Loads with a single `json.load` |
| `ndjson` | One JSON record per line and no brackets. Suited to streaming readers and bulk loaders |

Both are written record by record, so memory stays flat for large row counts. The file is written to a temporary file and renamed at the end, so a failed run never leaves a half-written file. Records are flat; nested objects and arrays are not supported.

## sqlite_batch

Loads a synthetic table into a SQLite database file that any SQLite reader can open. Needs only `pyyaml`, since `sqlite3` is in the standard library. Result also has `table`.

```yaml
output:
  path: shop.db
  table: orders
  if_exists: fail

rows: 1000
batch_size: 10000
seed: 42
```

| Field | Required | Default | Notes |
|---|---|---|---|
| `output.path` | yes | | Absolute, or relative to the YAML file's folder. The file is created if missing |
| `output.table` | yes | | Letters, digits and underscores, not starting with a digit |
| `output.if_exists` | no | `fail` | What to do when the table already exists, see below |

| `if_exists` | Behaviour |
|---|---|
| `fail` | The run fails with an error and the table is untouched |
| `replace` | Drops the table and creates it again. Other tables in the file are left alone |
| `append` | Adds rows to the existing table, and creates it if missing. The columns must match |

The whole load runs in one transaction. If anything fails it is rolled back, so a failed `replace` keeps the old data. If the run created the database file and then failed, the file is removed.

## parquet_batch

Writes a typed synthetic Parquet file. Needs `pyyaml` and `pyarrow`.

```yaml
output:
  path: orders_out.parquet
  compression: snappy

rows: 1000000
batch_size: 100000
seed: 42
```

| Field | Required | Default | Notes |
|---|---|---|---|
| `output.path` | yes | | Absolute, or relative to the YAML file's folder |
| `output.compression` | no | `snappy` | `snappy`, `gzip`, `zstd` or `none` |

Each batch becomes one row group. The file is written to a temporary file and renamed at the end. `run()` returns an error result, and does not raise, when `pyarrow` is missing.

## duckdb_batch

Loads a synthetic table into a DuckDB database file. Needs `pyyaml` and `duckdb`. Result also has `table`.

```yaml
output:
  path: shop.duckdb
  table: orders
  if_exists: fail

rows: 1000
batch_size: 10000
seed: 42
```

| Field | Required | Default | Notes |
|---|---|---|---|
| `output.path` | yes | | Absolute, or relative to the YAML file's folder. The file is created if missing |
| `output.table` | yes | | Letters, digits and underscores, not starting with a digit |
| `output.if_exists` | no | `fail` | `fail`, `replace` or `append`, same meaning as `sqlite_batch` |

The whole load runs in one transaction, with the same rollback and cleanup rules as `sqlite_batch` (a leftover `.wal` file is removed too). `run()` returns an error result when `duckdb` is missing.

Rows are inserted with a prepared statement, which is fine for up to a few hundred thousand rows. For millions of rows, write a file with `parquet_batch` or `csv_batch` and load it with DuckDB's `COPY` or `read_parquet`.

---

# Stream generators

## json_stream

Sends JSON events, one per line, to a file, stdout or an HTTP endpoint at a set rate. Needs only `pyyaml`. It pushes: the generator is the client.

```yaml
output:
  type: file
  path: clicks_out.ndjson

rate: 100
duration: 30
events: 5000
seed: 42
```

| Field | Required | Default | Notes |
|---|---|---|---|
| `output.type` | yes | | `file`, `stdout` or `http` |
| `output.path` | for `file` | | Absolute, or relative to the YAML file's folder |
| `output.url` | for `http` | | Must start with `http://` or `https://` |

Plus the [stream fields](#stream-fields).

| Output | Behaviour |
|---|---|
| `file` | Appends one JSON event per line and flushes after each event, so `tail -f` works. Running again adds to the same file |
| `stdout` | Prints one JSON event per line |
| `http` | Sends one `POST` per event with `Content-Type: application/json`. Any non-2xx response or connection failure ends the run with an error. The request timeout is 10 seconds |

Do not use `stdout` under the coordinator: the events would mix into its report.

## file_stream

Drops CSV or NDJSON files into a folder at a set rate. Each file appears when its rows have been produced, so a downstream job can treat the folder like a micro-batch source (an auto-loader, a file watcher, a scheduled ingest). Needs only `pyyaml`. Result also has `files`.

```yaml
output:
  directory: clicks_out
  format: csv
  delimiter: ","
  header: true

rate: 100
duration: 60
events: 5000
rows_per_file: 500
seed: 42
```

| Field | Required | Default | Notes |
|---|---|---|---|
| `output.directory` | yes | | Absolute, or relative to the YAML file's folder. Created if missing |
| `output.format` | no | `csv` | `csv` or `ndjson` |
| `output.delimiter` | no | `,` | CSV only. Single character |
| `output.header` | no | `true` | CSV only. Every file gets its own header line |
| `rows_per_file` | no | `1000` | Events per file. A file lands every `rows_per_file / rate` seconds |

Plus the [stream fields](#stream-fields). The last file holds whatever rows are left, so it can be smaller than `rows_per_file`.

Files:

- Named `part_000001.csv` or `part_000001.ndjson`, and so on.
- A new run continues after the highest number already in the folder for that format. It never overwrites earlier files.
- Each file is written as a hidden `.part_NNNNNN.<ext>.tmp` file and renamed when complete, so a reader that lists `part_*.csv` never sees a half-written file.
- `sequence` restarts at `start` on every new run, even though file numbering continues. Within a run it continues across files.
- `rows` counts only events in finished files.

## parquet_stream

Streams events into a folder as small Parquet files at a set rate, with the same file rules as `file_stream`. Needs `pyyaml` and `pyarrow`. Result also has `files`.

```yaml
output:
  directory: clicks_out
  compression: snappy

rate: 100
duration: 60
events: 5000
rows_per_file: 500
seed: 42
```

| Field | Required | Default | Notes |
|---|---|---|---|
| `output.directory` | yes | | Absolute, or relative to the YAML file's folder. Created if missing |
| `output.compression` | no | `snappy` | `snappy`, `gzip`, `zstd` or `none` |
| `rows_per_file` | no | `1000` | Events per Parquet file |

Plus the [stream fields](#stream-fields). Files are named `part_000001.parquet` and so on, continue the numbering of earlier runs, and appear through a hidden `.part_NNNNNN.parquet.tmp` rename. `event_time` is stored as `timestamp[us]` in UTC.

## kafka_stream

Sends JSON events to a Kafka topic at a set rate. Needs `pyyaml` and `confluent-kafka` (`pip install confluent-kafka`, not in `requirements.txt`).

```yaml
output:
  bootstrap_servers: localhost:9092
  topic: clicks
  key_column: user_id
  acks: all
  flush_timeout: 30
  client_config:
    linger.ms: 5

rate: 100
duration: 60
events: 5000
seed: 42
```

| Field | Required | Default | Notes |
|---|---|---|---|
| `output.bootstrap_servers` | yes | | Broker list, for example `localhost:9092` or `a:9092,b:9092` |
| `output.topic` | yes | | Letters, digits, `.`, `_` and `-`. The topic must exist, or the broker must auto-create topics |
| `output.key_column` | no | none | A column whose value (as text) becomes the message key. The same key goes to the same partition. A null value sends no key |
| `output.acks` | no | `all` | `all`, `1` or `0` |
| `output.flush_timeout` | no | `30` | Seconds to wait at the end for the broker to acknowledge everything |
| `output.client_config` | no | none | Extra producer settings such as `security.protocol` or `sasl.mechanism` |

Plus the [stream fields](#stream-fields).

- `rows` counts only messages the broker acknowledged. A run is a success only when every message was acknowledged. Failed deliveries, and messages still unacknowledged after `flush_timeout`, make it an error that says how many.
- Each message value is one compact JSON object with the columns in the order you listed them. Nulls are JSON `null`.
- `client_config` goes straight to the producer. `bootstrap.servers` and `acks` cannot be set there because they have their own fields. Values must be text, numbers or booleans.
- `message.timeout.ms` defaults to `10000`, so an unreachable broker fails in about ten seconds instead of the library's five minutes. Set it in `client_config` to change that.
- If the producer queue is full the generator polls and retries, up to 20 times, then fails with a clear message.
- For a secured cluster, put the credentials in `client_config`, and do not commit a YAML file with real passwords.
- The result `output` is `kafka://<bootstrap_servers>/<topic>`.

Trying it against a local broker (**not run**, treat it as a starting point). With Docker:

```
docker run -d --name kafka -p 9092:9092 apache/kafka:3.9.0
docker exec kafka /opt/kafka/bin/kafka-topics.sh --create --topic clicks --bootstrap-server localhost:9092
python -m kafka_stream.cli --config /abs/path/clicks_kafka_stream.yaml --seed 42
docker exec kafka /opt/kafka/bin/kafka-console-consumer.sh --topic clicks --from-beginning --bootstrap-server localhost:9092
```

Check that `rows` matches the number of messages the consumer shows, that messages with the same `user_id` arrive in order on one partition, and that pointing `bootstrap_servers` at a closed port ends in an error after about ten seconds instead of hanging. A broker is heavy for a small laptop; the unit tests use a fake producer and need neither a broker nor `confluent-kafka`.

## http_stream

Runs a small HTTP server that streams events to each client that connects. It is the pull-style counterpart of `json_stream`: here the client asks for data. Needs only `pyyaml`. Result also has `port` and `clients`.

```yaml
server:
  host: 127.0.0.1
  port: 8765
  port_file: clicks.port

rate: 20
events: 100
duration: 60
stop_after_clients: 1
seed: 42
```

| Field | Required | Default | Notes |
|---|---|---|---|
| `server` | no | | The whole section can be left out |
| `server.host` | no | `127.0.0.1` | Use `0.0.0.0` to accept connections from other machines |
| `server.port` | no | automatic | Integer from 1 to 65535, see below |
| `server.port_file` | no | | Absolute, or relative to the YAML file's folder |
| `rate` | no | `10` | Events per second for each client. `0` means as fast as possible |
| `events` | no | unlimited | Events sent to each client before its response ends |
| `duration` | **yes** | | Seconds the server stays up |
| `stop_after_clients` | no | | Stop once this many connections have finished. Connections still streaming at that moment are cut |
| `seed` | no | | Integer |
| `columns` | yes | | Non-empty list, names must be unique |

Endpoints:

| Request | Response |
|---|---|
| `GET /events` | One JSON event per line (`application/x-ndjson`) at `rate`, ending after `events` events. Without `events` it streams until the client leaves or the server stops |
| `GET /health` | `{"status": "ok"}` |
| anything else | 404 |

Behaviour:

- Several clients can connect at once. Each connection gets its own stream from event 1, and with the same seed every client sees the same values.
- The server stays up for `duration` seconds, or until `stop_after_clients` connections have finished, whichever comes first. A client that leaves early is counted and does not stop the server. Ctrl+C stops it early and still counts as a success.
- `rows` is the events sent to all clients together, and `clients` the connections served.

Port:

| `server.port` | What happens |
|---|---|
| not set | The operating system picks a free port, so several `http_stream` configs can run together without clashing. Find it in the `listening on` line on stderr, in the result's `port`, or in `server.port_file` |
| set | That exact port is used. If it is taken, the run stops at once with `error: "PortInUseError: port 8765 is already in use on 127.0.0.1"` and nothing is served |

`server.port_file` is written, as plain text, once the server is listening, and removed when the run ends. It is the easiest way for a script or a test to find an automatically chosen port.

Try it from the project root:

```
python -m http_stream.cli --config samples/needs_client/clicks_http_stream.yaml --seed 42
```

It prints `listening on http://127.0.0.1:<port>/events`. In a second terminal:

```
curl http://127.0.0.1:<port>/events
```

Without `curl`:

```
python -c "import urllib.request as u; [print(l.decode(), end='') for l in u.urlopen('http://127.0.0.1:PORT/events')]"
```

Limits: plain HTTP only (no TLS, no authentication), so keep the host on `127.0.0.1` unless you mean to share it. One endpoint for events, with no query string, no resume from an offset, and no websocket or server-sent events. Under the coordinator it holds the run open for its full `duration`.
