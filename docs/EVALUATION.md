# Evaluation

## Correctness

| Check | Recorded result | Evidence |
|---|---|---|
| Page acceptance | 12 / 12 passed | tests/acceptance_results.json |
| Behavioral regression | 20 / 20 passed | tests/regression_results.json |
| Source-data verification | 32 / 32 passed | tests/query_validation.json |
| Rebuilt database | All five tables identical to the included database | tests/release_checks.json |
| Rebuilt-database page checks | Eight page requests returned HTTP 200 | tests/release_checks.json |
| Direct-connection verification | 82 forward/reversed endpoint cases passed | tests/release_checks.json |

Full source verification covers 2,349 route branches and 55,852 stop occurrences. The independent connection check enumerates ordered occurrences from the source RSTOP workbook rather than reusing the production SQL join. Integrity checks return `ok`; foreign-key checks return no violations.

Page checks use the Flask test client and inspect rendered HTML and response behavior. These checks do not measure browser rendering or user-experience outcomes.

## Index benchmark

Recorded on 2026-12-03 with Python 3.12.14 and SQLite 3.53.1 on Windows 11. The benchmark copies the same snapshot into two databases and toggles only the explicit `RouteStop(stop_id)` index. Primary-key indexes remain present. Both variants run ANALYZE and execute the production `stop_routes` query with the same parameters. Returned rows are checked for equality.

Each case is warmed up and timed 30 times. Values below are median query durations in milliseconds, including result fetching.

| Stop ID | With index | Without index | Returned rows |
|---|---:|---:|---:|
| 911 | 1.5839 | 8.4130 | 114 |
| 4001 | 0.1303 | 6.4569 | 10 |
| 4002 | 0.1081 | 6.1850 | 8 |
| 1074 | 0.2831 | 14.0110 | 6 |
| 793 | 0.1324 | 6.6279 | 9 |

The explicit index reduces lookup time for these cases. Full SQL, environment information, execution plans, minimum/maximum/mean timings and equality assertions are recorded in `tests/index_benchmark_results.json`.

These measurements describe the current dataset and query on one machine. They are not end-to-end page latency, concurrent-load measurements or evidence of scalability across dataset sizes. Running the benchmark updates the JSON; timings may vary.

## Statistical definitions

Operator route counts use distinct route IDs; coverage counts use distinct stop IDs. A jointly operated route contributes to each participating operator. Consequently, operator route counts sum to 1,736, exceeding the 1,607 distinct routes by 129 associations.

Busy stops are ranked by distinct route count. Route/branch combinations are counted separately. Repeated stop occurrences within the same branch do not duplicate a stop's reverse-lookup result.
