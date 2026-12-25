# Architecture

How `synthetic_data_generator` is built, why it is built that way, and how to extend it. This is the document to read before changing the design. For running it see [README.md](README.md), and for every YAML field see [GENERATORS.md](GENERATORS.md).

- [Goals](#goals)
- [Overview](#overview)
- [The result contract](#the-result-contract)
- [Anatomy of a generator](#anatomy-of-a-generator)
- [How data is generated](#how-data-is-generated)
- [Seeds and reproducibility](#seeds-and-reproducibility)
- [Writing safely: sinks](#writing-safely-sinks)
- [Streams and pacing](#streams-and-pacing)
- [http_stream: the server](#http_stream-the-server)
- [The coordinator](#the-coordinator)
- [Design decisions](#design-decisions)
- [Invariants to keep](#invariants-to-keep)
- [Testing](#testing)
- [Platform notes](#platform-notes)
- [Extending the project](#extending-the-project)
- [Known limits and upgrade ideas](#known-limits-and-upgrade-ideas)
- [Verification status](#verification-status)

## Goals

The project exists to give a data engineer realistic-enough, reproducible data in many shapes (files, databases, streams) without writing a script each time, and to be a practice project that is simple enough to read end to end.

It is built around these goals:

1. **One YAML in, one output out.** Everything a run needs is in a YAML file. The only other inputs are an optional seed.
2. **Independent generators.** Each generator can be run, tested, understood and deleted on its own. Adding one never edits an existing one.
3. **One thin contract.** Anything that needs to run a generator (the CLI, the coordinator, a test, a notebook) calls `run(yaml_path, seed)` and reads one dict.
4. **Reproducible.** The same YAML and seed give the same data.
5. **Safe.** A failed run does not leave half-written files or half-loaded tables, and a failure in one generator never affects another.
6. **Simple code.** Small modules with one job each, plain Python, comments only where the code cannot say it.

Non-goals: realistic fake personal data (names, emails), nested documents, relationships between tables, very large scale (millions of rows into a database one batch at a time is as far as it is meant to go), and production security (the HTTP server has no TLS or authentication).

## Overview

```
                       ┌────────────────────────────────────────────┐
  folder of YAML ────► │ coordinator                                │
  <name>_<type>.yaml   │  scanner ─► registry ─► runner (processes) │ ──► one report
                       └───────────────┬────────────────────────────┘
                                       │ run(yaml_path, seed)
        ┌──────────────┬───────────────┼───────────────┬─────────────┐
        ▼              ▼               ▼               ▼             ▼
   csv_batch      sqlite_batch    json_stream     kafka_stream   http_stream ...
   (10 generators, same shape, no shared code)
```

Inside one generator:

```
 CLI ──► api.run(yaml_path, seed) ──► config.load_config ──► typed config object
                  │                              (validates, resolves paths)
                  │
                  ├─► resolve seed (YAML > caller > random)
                  ├─► engine ──► values (rows in batches, or events one by one)
                  └─► sink   ──► file / database / folder / Kafka / HTTP
                  │
                  └─► result dict  (status, rows, output, seed, seconds, error)
```

Control flow of a normal run:

1. The CLI parses `--config` and `--seed` and calls `run()`. It prints the result and turns `status` into the exit code. It does nothing else.
2. `run()` loads and validates the YAML, picks the seed, builds the engine, hands the engine's output to the sink, and builds the result. Every exception is caught here and turned into an error result.
3. The engine produces values and never touches the outside world. The sink writes them and never decides what a value is.

Dependency direction is one way: `cli → api → config, engine, sink`. `config`, `engine` and `sink` do not import `api` or `cli`, and generators do not import each other or the coordinator. The coordinator knows generators only by the module name in its registry.

## The result contract

This is the only coupling between the coordinator and the generators, and the reason a generator can be replaced freely.

```python
def run(yaml_path: str, seed: int | None = None) -> dict
```

It **never raises**. It returns:

| Key | Meaning |
|---|---|
| `status` | `success` or `error` |
| `rows` | rows or events written (for partial failures, what was finished) |
| `output` | where the data went, empty if the config could not be read |
| `seed` | the seed actually used |
| `seconds` | run time |
| `error` | `"<ExceptionType>: <message>"` or `None` |

Generators may add keys (`table`, `files`, `port`, `clients`). Callers must not depend on extras, and the coordinator passes them through untouched.

Why a dict and not an exception or an object: it is trivially picklable across processes, printable as JSON by every CLI, comparable in tests, and impossible to forget to handle (a caller that ignores it gets no crash and no data, and the exit code still tells the story). Why never raise: the coordinator can run ten generators and report all ten even when three have bad configs, a missing package or an unreachable broker.

Failure inside `run()` is therefore reported with `status: error`, a message containing the exception type, and `rows` and `output` filled in as far as they are known. The coordinator also defends itself: if a generator raises anyway, or returns something that is not a dict with a `status`, the job is reported as an error entry.

## Anatomy of a generator

All ten generators follow the same file layout. A new generator is made by copying the closest one.

| File | Job | Must not |
|---|---|---|
| `api.py` | `run()`: load config, resolve seed, call engine and sink, build the result. Holds the only `try/except` | contain generation or writing logic |
| `cli.py` | Parse `--config` and `--seed`, call `run()`, print the result as JSON, return the exit code | contain logic |
| `config.py` | Read the YAML and validate it into frozen dataclasses. Resolve relative paths against the YAML's folder. Raise `ValueError` with a message naming the bad field | write anything, or generate anything |
| `engine.py` | Turn the config and a seed into values: batches of rows, or an event maker | import a sink, or do I/O |
| `sink.py` | Write to the target: file, folder, database, Kafka, HTTP | decide what values are |
| `schema.py` | Databases and Parquet only: map column types to SQL or Arrow types and build the statements or schema | do I/O |
| `pacing.py` | Streams only: yield event indexes at the requested rate | produce data |
| `server.py` | `http_stream` only: the HTTP server | |
| `tests/` | Unit tests plus a sample config `test_<name>_<generator>.yaml` | |

Config objects are frozen dataclasses (`ColumnConfig`, `StreamConfig`, `SqliteConfig`, ...), so the engine and sink cannot mutate them and tests can build them directly.

Validation happens in `config.py` before anything is created, so a bad YAML never leaves a partial output. A few checks have to wait for the engine (an unknown column type, a missing option such as `min`): the engine raises `ValueError` while it is being built, which is still before any write, and `http_stream` builds the engine once before it opens a port for the same reason.

## How data is generated

The engine builds one small function per column and combines them.

```python
COLUMN_TYPES = {"sequence": _sequence, "int": _integer, ...}
```

Each builder takes `(options, rng)` and returns `maker(index) -> value`. `_with_nulls` wraps a maker so it returns `None` with probability `null_rate`.

- **Batch engines** (`generate_batches`) return a lazy iterator of batches: lists of rows, each row a list of values in column order. The sink consumes the iterator, so memory depends on `batch_size`, not on `rows`.
- **Stream engines** (`build_event_maker`) return `make_event(index) -> dict`, which is called once per event as the pacing loop releases it.
- `sequence` is a pure function of the index (`start + index * step`). Everything else draws from the shared random generator.
- `event_time` (streams only) calls the real UTC clock when the event is made, after the pacing wait, so it reflects emission time. It is the only value that is not reproducible.

The engine code is **copied** into each generator (see [Design decisions](#design-decisions)). The batch copies differ from the stream copies in the entry point, and the database and Parquet generators add the type mapping in `schema.py`.

## Seeds and reproducibility

```
seed = YAML seed  >  caller seed (--seed, or run(..., seed))  >  random (SystemRandom, 32 bits)
```

`_resolve_seed` in each `api.py` implements this. The seed in effect is always put in the result so a random run can be repeated. The coordinator creates one seed (or takes `--seed`) and passes it to every generator, which makes a whole folder reproducible from one number, while a `seed` inside a YAML still wins for that file.

How reproducibility actually works:

- Every engine creates one `random.Random(seed)` and shares it between all columns. Values are drawn in column order, row by row.
- Therefore the same YAML and seed always give the same data, but **changing a column, its options, its `null_rate` or the column order changes the values of later columns**, because the draws shift. That is expected: reproducibility is per YAML, not per column.
- A `null_rate` of 0 takes no draw, so adding `null_rate: 0` to a column changes nothing, while any positive rate adds one draw per value.
- `http_stream` builds a fresh `Random(seed)` for every connection, so every client sees the same sequence.
- Parallel runs do not break this because each generator runs in its own process with its own random generator.

## Writing safely: sinks

Each sink follows the same rule: **the target is either fully updated or untouched.**

| Target | Mechanism |
|---|---|
| CSV, JSON, Parquet file | Write to `<name>.tmp` in the same folder, then `os.replace` onto the final name. On failure the temporary file is removed. An existing file is never left half-written |
| SQLite, DuckDB | One transaction around `CREATE` (or drop and create for `replace`) and every insert. Any exception rolls back, so a failed `replace` keeps the old table. If the run created the database file, it is deleted on failure (plus DuckDB's `.wal`). `if_exists` is `fail` by default, so a rerun never destroys data unless asked |
| `file_stream`, `parquet_stream` | Each part is written as hidden `.part_NNNNNN.<ext>.tmp` and renamed when complete, so a watcher that globs `part_*` never sees a partial file. Numbering continues from the highest existing part, so earlier files are never overwritten |
| `json_stream` file | Append mode with a flush after every event, so `tail -f` works. A rerun appends |
| `json_stream` HTTP | One `POST` per event, timeout 10 s, any non-2xx or connection error ends the run with an error |
| `kafka_stream` | `confluent-kafka` producer. `rows` counts only messages with a successful delivery callback. A full local queue is retried up to 20 times with a poll, then fails. At the end it flushes for `flush_timeout`, and anything failed or unacknowledged makes the run an error. `message.timeout.ms` defaults to 10 s so an unreachable broker fails fast |
| `http_stream` | See the next sections |

Optional packages are imported inside the code path that needs them (`pyarrow` in Parquet sinks and schemas, `duckdb` in the DuckDB sink, `confluent_kafka` in `create_producer`), and `api.py` imports those modules inside `run()`'s `try`. A missing package therefore becomes an error result for that generator only, and the other generators and the coordinator import fine without it.

## Streams and pacing

`pacing.pace(limit, rate, duration, clock, sleep)` is a generator of event indexes:

- It keeps an **absolute schedule**: event `i` is due at `start + i / rate` on `time.monotonic`. If one wait overshoots, the next waits less, so the average rate stays correct and drift does not accumulate. The side effect is that a single gap can be shorter than `1 / rate`; tests therefore assert strictly increasing times and a minimum total span, never a minimum single gap.
- It yields the index **after** the wait, so the event is built (and `event_time` stamped) at emission time.
- `rate: 0` means no waiting (as fast as possible).
- It stops at `limit` events or when the next event would fall at or beyond `duration`, whichever comes first.
- `clock` and `sleep` are injectable, so the pacing tests run on a fake clock without sleeping.

Part-file streams collect `rows_per_file` events (or whatever remains), write the part, and continue. Their `rows` counts finished files only, which is why an error result can show fewer rows than were generated.

## http_stream: the server

The one generator that does not follow "run, write, finish". It is a server whose lifetime is the run.

Lifecycle of `run()`:

1. Load the config and resolve the seed, then build the engine once to catch bad columns **before** a port is opened.
2. `StreamServer.__init__` binds the socket. With no `server.port` it binds port `0` and the operating system picks a free port, which is race-free (the port is held from the moment it is chosen) and lets several servers run side by side. With a configured port a busy port raises `PortInUseError`, which becomes `error: "PortInUseError: port N is already in use on HOST"` and nothing is served.
3. The address is printed to stderr (`listening on http://host:port/events`), and `server.port_file`, if set, is written atomically (temporary file and rename).
4. `serve()` starts `serve_forever` in a thread and waits on a stop event for `duration` seconds. The event is also set when `stop_after_clients` connections have finished. Ctrl+C is caught here and treated as a normal stop.
5. Shutdown: set the stop event, `shutdown()`, `server_close()`. Handler threads are non-daemon, so `server_close()` joins them, and each streaming loop checks the stop event on every event, so streams end within one event interval.
6. `run()` removes the port file in a `finally` (only if this run created it) and returns the result with `rows` (all events sent), `clients`, `port`.

Details that matter:

- `allow_reuse_address = False`. The standard `HTTPServer` sets it to true, which on Windows lets a second process bind a port that is already listening, so a busy port would not be detected. Turning it off gives `WSAEADDRINUSE` on Windows and `EADDRINUSE` on Linux, both mapped to the port-in-use error (plus Windows `WSAEACCES` 10013, which exclusive-bind conflicts can produce). Other `OSError`s, such as a permission error on a low port, are re-raised as they are, not mislabelled as "in use".
- Responses are HTTP/1.0 style: no `Content-Length` for `/events`, `Connection: close`, and the end of the body is the end of the connection. Any client, `curl` and `urllib` included, can read it line by line.
- Handlers have a 10 s socket timeout so one stalled client cannot hold shutdown for long. A client that disconnects mid-stream (`ConnectionError`, `TimeoutError`, `OSError`) is counted, and its events sent so far are added to `rows`.
- Counters (`events_sent`, `clients_served`) are updated under a lock when a connection finishes.
- Port discovery for the coordinator case: because the coordinator runs generators in child processes with no channel back until they finish, a consumer finds an automatic port through the `port_file`, the stderr line, or by fixing the port in the YAML.

## The coordinator

`coordinator/` contains no generation logic.

| Module | Job |
|---|---|
| `registry.py` | `REGISTRY`, an explicit dict from type suffix to generator module (`"csv_batch": "csv_batch.api"`). The only place that knows which generators exist |
| `scanner.py` | `find_configs(folder)`: the `.yaml` and `.yml` files in a folder (not sub-folders, no dot-files), sorted. `match_datatype(path, types)`: the longest type such that the file stem ends with `_<type>` and has a name part in front |
| `runner.py` | `Job` (a `NamedTuple` of config path, type, module, seed, error), `build_jobs`, `resolve_workers`, `execute_job`, `run_jobs` |
| `api.py` | `run_directory` and `run_files`: pick the shared seed, build jobs, run them, build the summary |
| `report.py` | The text report |
| `cli.py` | `--configs-dir` or repeatable `--config`, `--seed`, `--workers`, `--json`, and the exit codes |

Flow: scan files, match each to a type (a file that matches nothing becomes a failed `Job` with a message listing the known types, so a typo is never silently skipped), then run the jobs and aggregate.

- **Parallelism.** `ProcessPoolExecutor`, one job per process, default workers = number of jobs up to the CPU count. With `workers == 1`, or a single job, it runs serially in the same process, which is easier to debug. `execute_job` and `Job` are module-level and picklable, which Windows' `spawn` start method requires. Processes isolate generators: a crash, a changed global or a slow job cannot affect another.
- **Late import.** `execute_job` imports the generator module by name inside the worker. A generator with a missing optional package fails only its own jobs.
- **Seed.** One seed for the run (`--seed`, or random and reported) goes into every `Job`. A YAML seed overrides it for that file, and the entry shows the seed used.
- **Result handling.** The entry for each file is the generator's dict plus `config` and `datatype`. Exceptions and malformed returns are converted into an error entry. The summary status is `success` only if at least one job ran and none failed.
- **Exit codes.** 0 all succeeded, 1 any failure, 2 nothing ran (missing or empty folder, bad options).
- **Testability.** `run_files` accepts a `registry` argument, so tests inject fake generators (`fakes_ok`, `fakes_raise`, `fakes_invalid`) to test the plumbing without real generation, and `test_coordinator.py` also runs the real generators end to end.

## Design decisions

The decisions below were made deliberately, most of them in discussion with the project owner. Revisit them knowingly.

| Decision | Alternatives considered | Why |
|---|---|---|
| **No shared package.** Every generator carries its own `config.py`, `engine.py` and `pacing.py` copies | A shared `core` or `common` package | The owner wants each generator to be independently runnable, testable and removable, and wants future extensions to be add-only, never edit-shared. A shared module is a hidden coupling: a change to it can break all ten generators. The cost is duplication, see below |
| **Generators at the top level beside the coordinator**, no `generators/` folder | Nest them | Flat is simpler, and each is plainly a project of its own |
| **Batch and stream are separate generators** per format (`csv_batch`, `json_stream`, ...) | One generator per format with a `mode` switch | The output behaviour differs (atomic file vs. paced append, transactions vs. part files), so combinations stay small and each stays easy to read |
| **Registry is an explicit dict** | Discover generators by scanning folders | Explicit is greppable and safe: nothing is loaded by accident, and adding a generator is one visible line |
| **File name decides the generator** (`<name>_<type>.yaml`) | A `type:` field in the YAML | The coordinator can route a file without parsing it, and a mis-named file is reported rather than guessed |
| **`run()` returns a dict and never raises** | Exceptions, result classes | See [The result contract](#the-result-contract) |
| **Seed precedence YAML > caller > random** | Always random, or always CLI | Lets a config pin its own data, lets a caller (the coordinator) share one seed, and always reports what was used |
| **Absolute pacing schedule** | Sleep `1 / rate` between events | A fixed sleep drifts and compounds overshoot, so the average rate would be wrong |
| **Output paths relative to the YAML's folder** | Relative to the working directory | The same YAML works no matter where it is run from |
| **Atomic writes and transactions** | Write in place | A failed run must not leave a corrupt file that looks valid |
| **`if_exists` defaults to `fail`** | Default `replace` | A rerun must not silently destroy a table |
| **Process pool in the coordinator** | Threads | Generators are CPU-bound Python (the GIL would serialise them) and isolation is wanted |
| **Plain `http.server` for `http_stream`** | Flask, FastAPI, aiohttp | No dependency, no heavy install on a small machine, and the needs (one streaming endpoint) are tiny |
| **`http_stream` binds port 0 when no port is given** | Scan for a free port first | Scanning then binding has a race where another process takes the port in between. Binding 0 cannot race |
| **A bounded run for `http_stream`** (`duration` required) | Serve until killed | Keeps the "run finishes and returns a result" contract, so the coordinator never hangs |
| **Flat records only** | Nested JSON, arrays | Flat covers CSV, SQL and Parquet equally. Nesting is a feature of its own, see upgrade ideas |
| **Comments only where needed** | Docstrings everywhere | The owner's rule. The code is kept simple and named clearly instead |

### The cost of "no shared code"

The duplication is real and it is the main thing to manage:

- `engine.py` (column types) is copied, with small variations, into every generator. `config.py` has copied helpers for numbers, seeds and columns. `pacing.py` is copied into the five stream generators.
- A **bug fix or new column type must be applied to every copy.** There is no compiler to remind you, so after a change run `grep -rn "def _timestamp" */engine.py` (or the function you changed) and check each hit.
- Copies can drift. If drift starts to hurt, the cheap first step is not a shared package but a test that imports every generator's `COLUMN_TYPES` and asserts the key sets are equal (apart from `event_time` in streams). A shared package is the second step, and the owner's goal of "future extension never touches shared code" should be weighed again before taking it.

## Invariants to keep

Breaking one of these breaks something elsewhere, usually quietly.

1. `run(yaml_path, seed=None)` never raises and returns the six keys. New generators must do the same, since the coordinator and the tests rely on it.
2. The seed in the result is the seed actually used, with the precedence above.
3. Nothing is written before the config and engine have been validated.
4. A failed run leaves the target as it was (atomic rename, transaction, no stray `.tmp`, no stray new database file).
5. Part-file streams never overwrite an existing part and never expose a partial one.
6. Relative paths resolve against the YAML file's folder.
7. Optional packages are imported lazily, inside `run()`'s `try`, never at the top of `api.py` or `config.py`.
8. The CLI prints the result as one JSON line, on stderr for `json_stream` (stdout may carry its events) and `http_stream`, on stdout for the rest, and the exit code is 0 only for `success`.
9. The coordinator imports generators by registry name only, never by a hard import.
10. A new column type goes into every generator that should offer it, and into `schema.py` where there is one.
11. Comments only where the code cannot say it, and no "fix" or history comments.
12. Do not use `output.type: stdout` for `json_stream` under the coordinator.

## Testing

`python -m pytest -q` runs everything (about 410 tests, 3 modules skipped without `pyarrow` and `duckdb`).

| Layer | What is tested | How |
|---|---|---|
| Config | Required fields, defaults, ranges, path resolution, error messages | Direct calls to `load_config` and parametrised bad configs through `run()` |
| Engine | Every column type, nulls, weights, seed determinism | Direct calls, fixed seeds |
| Schema | The SQL and Arrow types and statements | Pure string and type checks, which is why database and Parquet generators have a config-and-schema test module that runs without the package |
| Sinks and `run()` | Files and databases written correctly, rollback, `if_exists`, atomic rename, part numbering | `tmp_path`, real SQLite, real Parquet and DuckDB when installed (skipped otherwise) |
| Pacing | Rate, `duration`, `events`, absolute schedule | Injected fake clock and sleep, no real waiting |
| Stream timing | Events really are spread over time | Real clock, but with wide margins: assert strictly increasing times and a total span of at least 0.15 s at 10 events per second, never a minimum single gap |
| `json_stream` HTTP | Each event posted, failure is an error | A local `ThreadingHTTPServer` receiver on port 0 |
| `kafka_stream` | Messages, keys, delivery errors, full queue, flush timeout | A `FakeProducer` injected by monkeypatching `kafka_stream.api.create_producer`. This proves the logic, not the broker |
| `http_stream` | Streaming, concurrency, seeds, port selection, busy port, port file, shutdown, bad configs | Real servers on `127.0.0.1`, ports chosen by the OS and discovered through `port_file` |
| Coordinator | Matching, seed sharing, parallel and serial, failure isolation, exit codes, real generators end to end, `http_stream` under the coordinator | Fake generators for plumbing, real ones for end to end |
| Samples | Every generator has a sample, every sample loads, the batch samples run and can be rerun | `coordinator/tests/test_samples.py` |

Each generator's `tests/` folder also holds the sample config its tests use (`test_<name>_<generator>.yaml`), which doubles as a starting point for users.

## Platform notes

Found while running the tests on Windows. They explain several details in the code.

- **Paths.** `str(Path("/x/a.yaml"))` becomes `\x\a.yaml`. Tests build expected values with `str(path)`, never a hand-written string.
- **Time zones.** Reading a time-zone-aware Arrow timestamp with `as_py()` needs the `tzdata` package on Windows. It is in `requirements.txt` for `win32`, and the Parquet stream test reads the raw `.value` instead.
- **Sleep granularity.** `time.sleep` overshoots by about 15 ms on Windows. That is why the pacing uses an absolute schedule and why the timing tests have wide margins.
- **Process start.** Windows starts worker processes with `spawn`, so everything crossing the process boundary (`Job`, `execute_job`) is a module-level, picklable object. On Linux, pytest prints a `fork()` in a multi-threaded process warning for the coordinator test that runs a server thread; it is harmless there and does not happen on Windows.
- **Port reuse.** See [http_stream: the server](#http_stream-the-server): `allow_reuse_address` is off so a busy port is detected on Windows.

## Extending the project

### Add a column type

1. In each generator that should offer it, write a function in `engine.py` that takes `(options, rng)` and returns a function of the row or event index.
2. Add it to that engine's `COLUMN_TYPES` dict.
3. Where there is a `schema.py`, add the type: `SQL_TYPES` (SQLite, DuckDB) or `ARROW_TYPES` (Parquet). Types that produce a value whose type depends on its options (as `sequence` and `category` do) are handled in the schema builder, not just the dict.
4. Add the type to the tables in [GENERATORS.md](GENERATORS.md) and a test in each generator's tests.
5. Check the copies match: `grep -n "<name>" */engine.py`.

### Add a generator

1. Copy the closest existing folder (a batch one for a new file format, a stream one for a new transport) and rename it, for example `orc_batch`.
2. Change `sink.py` (and `schema.py`) for the new target, and the output fields in `config.py`.
3. Keep `run(yaml_path, seed=None)` returning the six-key result, never raising, with optional packages imported inside `run()`.
4. Add one line to `coordinator/registry.py`: `"orc_batch": "orc_batch.api",`.
5. Add tests, with a sample config in the generator's `tests/`, and a sample in `samples/` (in its own subfolder if it needs something running). `test_samples.py` fails until every generator has a sample.
6. Add a section to [GENERATORS.md](GENERATORS.md), a row to the tables in [README.md](README.md), and update this file if the generator introduces a new pattern.
7. If it needs a package, add it to `requirements.txt` (or, if it is heavy and optional like `confluent-kafka`, document the install instead).

### Add a sink option or a YAML field

Add it to `config.py` with a default and validation, thread it through the config object into the sink, add a row to the field table in [GENERATORS.md](GENERATORS.md), and test both the default and an invalid value.

### Change the coordinator

New behaviour that applies to all generators (retries, ordering, timeouts) belongs in `runner.py`. Keep it ignorant of what a generator produces; it may only read the result contract.

## Known limits and upgrade ideas

Limits that exist today:

- Flat records only. No nested objects or arrays.
- Values are generic random draws. There are no realistic names, emails or addresses, and columns cannot depend on each other (a `total` that equals `quantity * price`, a `country` that decides a `city`).
- No relationships between files. The coordinator runs jobs in parallel, so it cannot create `customers` before `orders` or keep foreign keys valid.
- The database generators insert one batch at a time with prepared statements, so they are meant for up to a few hundred thousand rows.
- `http_stream` serves plain HTTP with no TLS, no authentication, one endpoint and no resume.
- The coordinator report appears only when every job has finished, and a long-lived `http_stream` delays it.
- Config validation is hand-written per generator, so error wording can differ slightly between copies.

Upgrade ideas, roughly from cheap to large:

1. A test that asserts all generators' `COLUMN_TYPES` stay in sync (catches drift, see the cost of "no shared code").
2. New column types: `string` patterns, `normal` and `lognormal` numbers, `choice` from a file, `expression` (a column computed from other columns of the same row, which also enables derived totals).
3. `faker`-style realistic values as an optional type, imported lazily like the other optional packages.
4. A `depends_on` or ordered groups in the coordinator for dependent files, plus a way for one generator to read keys another produced.
5. Nested JSON support (`object` and `array` column types) in the JSON generators and Kafka.
6. A server-sent-events or websocket mode, or a `since` offset, for `http_stream`.
7. More sinks as new folders: `orc_batch`, `avro_batch`, `postgres_batch`, S3 or object-store file drops, MQTT or a webhook stream.
8. Schema export: a command that writes the SQL DDL or an Arrow schema for a YAML, for practising schema comparison between systems.
9. Only if duplication starts to hurt: a shared engine package. Weigh it against goal 2.

## Verification status

Honest record of what has been checked, as of 2026-12-12.

| Area | Status |
|---|---|
| Unit tests on Linux, Python 3.13 | 412 passed, 3 skipped (the skips are `pyarrow` and `duckdb` modules, not installed there) |
| Unit tests on Windows with real `pyarrow` and `duckdb` | Run by the owner earlier: 427 passed, with two stream timing assertions that were too strict (since relaxed). Not yet re-run since that fix, and not run since `http_stream` and these docs were added |
| CSV, JSON, SQLite, `json_stream`, `file_stream`, `http_stream` real runs | Run by hand on Linux, including reruns, seeds and the coordinator |
| Parquet and DuckDB generators with real packages | Verified through the owner's Windows test run, not by hand runs on Linux |
| `kafka_stream` against a real broker | **Not verified.** Only the fake-producer tests have run |
| `http_stream` busy-port detection on Windows | **Not verified.** The behaviour is by design (`allow_reuse_address` off) and is tested on Linux |
| Whole `samples/` folder through the coordinator with all packages installed | Run on Linux with missing packages (those jobs fail cleanly), and on the owner's machine not yet |
