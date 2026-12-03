# SQL reference

`core_queries.sql` defines named queries. `query_runner.execute_query(connection, name, parameters)` binds parameters and returns a list of dictionaries. User input is not concatenated into SQL.

| Query | Parameters | Result |
|---|---|---|
| route_search | route_number, operator_code | Exact route-number matches; optional independent operator filter |
| route_detail | route_id | Route metadata and operator codes |
| route_branches | route_id | Branch identifiers, stop counts and actual endpoints |
| route_stops | route_id, route_seq | Stop occurrences ordered numerically by stop_seq |
| stop_candidates | keyword | Stops matching any supported-language alias, deduplicated by stop_id |
| stop_detail | stop_id | Stop identifier, type and source coordinates |
| stop_aliases | stop_id | Distinct multilingual alias combinations |
| stop_routes | stop_id | Serving routes, deduplicated by (route_id, route_seq) |
| operator_stats | None | Distinct route and stop counts by independent operator |
| busy_stops | limit_n | Stops ranked by distinct route count, with branch counts |
| direct_routes | from_stop_id, to_stop_id | Same-branch stop occurrences with boarding before alighting |

`operator_code=None` disables the operator filter. Stop-name matching treats `%` and `_` literally. Representative names prefer names without `<br`, followed by Traditional Chinese name length and lexical ordering. Original aliases remain available separately.

Branch endpoints come from their actual first and last stop occurrences. Branch identifiers are not assigned fixed outbound/inbound meanings. Repeated visits to the same stop are preserved in the route sequence; a direct connection may therefore have multiple valid boarding/alighting occurrence pairs.

Route-prefix matching, numeric stop-ID lookup and result pagination are implemented in `search_helpers.py`. Candidate service summaries are fetched in a batch for the displayed page.

## Command-line examples

```sh
python query_runner.py operator_stats
python query_runner.py route_stops --params '{"route_id":1001,"route_seq":1}'
python query_runner.py direct_routes --params '{"from_stop_id":4001,"to_stop_id":4010}'
```

The examples use POSIX-style argument quoting. Python callers can pass dictionaries directly:

```python
import sqlite3
from query_runner import execute_query

with sqlite3.connect("hk_transit.sqlite") as connection:
    rows = execute_query(connection, "route_search", {
        "route_number": "1",
        "operator_code": "KMB",
    })
```

Recorded examples are in `tests/query_examples.json`. Query correctness is checked against independent expectations read from the original workbooks by `tests/verify_core_queries.py`.
