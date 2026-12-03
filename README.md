# HK Transit Explorer

A database-backed web application for exploring Hong Kong bus routes, stops and direct connections. Built with Flask, Jinja and SQLite.

![Homepage](docs/screenshots/column/home.jpg)

## Features

- Search route numbers with exact or prefix matching and an optional operator filter.
- View each route branch and its ordered stops.
- Find stops by ID or multilingual name, including alternative names.
- Look up routes serving a stop, deduplicated by route and branch.
- Find direct connections between two stops on the same branch.
- Compare operator coverage and the busiest stops.
- Switch between English, Traditional Chinese and Simplified Chinese.

## Quick start

Requires Python 3.10+ and SQLite 3.25+. A populated database is included.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe app.py
```

**macOS / Linux**

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-lock.txt
python app.py
```

Open http://127.0.0.1:5083/ . Stop the server with Ctrl+C. On Windows, use `.\.venv\Scripts\python.exe` in place of `python` for the commands below.

`requirements.txt` specifies supported dependency ranges. `requirements-lock.txt` pins the versions used for the recorded tests. An optional `SECRET_KEY` environment variable provides a persistent Flask session key; otherwise a random key is generated at startup.

## Example queries

| Page | Example |
|---|---|
| Route search | `/routes?q=1&operator=KMB` |
| Ordered stops | `/routes/1001?seq=1` |
| Alternate branch | `/routes/1001?seq=2` |
| Stop search | `/stops?q=Central` |
| Stop details | `/stops/4001` |
| Direct connections | `/journey?from_id=4001&to_id=4010` |
| Statistics | `/stats` |

## Architecture

![System architecture](docs/architecture.svg)

Flask validates request parameters and executes bound SQL queries against SQLite. Jinja renders the results as HTML. Database connections are scoped to requests and enable foreign-key enforcement. The application uses server-side rendering and requires no frontend build step.

## Database

![Entity relationships](design/database_er.svg)

| Table | Records | Purpose |
|---|---:|---|
| Operator | 8 | Independent operators |
| Route | 1,607 | Route metadata and full fares |
| Stop | 4,484 | Stop identifiers and source coordinates |
| RouteStop | 55,852 | Ordered stop occurrences within route branches |
| RouteOperator | 1,736 | Route-to-operator associations |

See [database design](design/database_design.txt), [schema](schema.sql) and [SQL reference](docs/QUERIES.md).

The four source files in `data/raw/` have `.csv` extensions but contain XLSX workbooks. The importer reads them using openpyxl. Snapshot export date: 2026-09-24. See [data sources](SOURCES.md).

To build a separate database:

```sh
python import_data.py --raw-dir data/raw --db rebuilt.sqlite --report rebuilt_import_report.json
python tests/verify_core_queries.py --raw-dir data/raw --db rebuilt.sqlite --output-dir rebuilt_checks
python tests/verify_release.py
```

The importer rejects an existing target unless `--overwrite` is specified. `verify_release.py` expects `rebuilt.sqlite` in the project root; it compares all five tables with the included database, checks page responses and independently validates direct connections against the source records. The application normally reads `hk_transit.sqlite`.

## Tests and benchmarks

```sh
python tests/acceptance_tests.py
python tests/regression_tests.py
python tests/verify_core_queries.py --raw-dir data/raw --db hk_transit.sqlite
python tests/index_benchmark.py
```

Recorded results: 12 acceptance checks, 20 regression tests and 32 source-data checks passed. Source validation includes all 2,349 branches and 55,852 stop occurrences. An additional 82 direct-connection cases match independently computed source expectations.

The index benchmark compares the production stop-lookup query with and without the explicit `RouteStop(stop_id)` index. It preserves primary-key indexes and records execution plans, identical-result checks and median timings over 30 repetitions. See [evaluation](docs/EVALUATION.md).

## Project structure

```text
app.py                         Flask routes and request handling
templates/                     Jinja templates
static/                        Stylesheets and favicon
i18n.py, ui_strings.py          Localized interface text
query_runner.py                Named SQL query execution
core_queries.sql               Parameterized application queries
search_helpers.py              Search, ordering and pagination
network_view.py                Source-coordinate visualization
schema.sql, import_data.py      Database schema and importer
data/raw/                      Source workbooks
hk_transit.sqlite              Populated SQLite database
design/                        ER diagram and database documentation
tests/                         Tests, benchmarks and recorded results
docs/                          Architecture, query reference and evaluation
```

## Scope and limitations

- Data represents a static snapshot, not live arrivals or current service availability.
- Fares are route full fares, not prices for the selected boarding/alighting segment. Sectional FARE data is not imported.
- Direct connections require the same route branch and an increasing stop sequence. Boarding/alighting restrictions and timetables are not applied.
- The coordinate plot uses source X/Y values proportionally; it is not a navigation map.
- Search pagination is performed after retrieving matching records. Benchmarks cover the current snapshot rather than concurrent or large-scale workloads.
- Journey duration is currently displayed in minutes; its source unit has not been independently verified.
