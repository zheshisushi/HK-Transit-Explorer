"""Compare RouteStop(stop_id) index on / off for stop reverse-lookup SQL.

Uses two in-memory / temp copies of the same snapshot, same SQL and parameters.
Reports median wall time, row counts, SQLite version, and EXPLAIN QUERY PLAN.

Run from project root:
  python tests/index_benchmark.py
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import statistics
import tempfile
import time
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from query_runner import load_queries
SRC_DB = ROOT / "hk_transit.sqlite"
REPEATS = 30

# Include a busy interchange alongside the handbook and repeated-stop examples.
STOP_IDS = [911, 4001, 4002, 1074, 793]


STOP_ROUTES_SQL = load_queries()["stop_routes"]


def median_ms(conn: sqlite3.Connection, stop_id: int, repeats: int = REPEATS) -> dict:
    # warmup
    conn.execute(STOP_ROUTES_SQL, {"stop_id": stop_id}).fetchall()
    times = []
    rows = 0
    for _ in range(repeats):
        t0 = time.perf_counter()
        cur = conn.execute(STOP_ROUTES_SQL, {"stop_id": stop_id})
        data = cur.fetchall()
        t1 = time.perf_counter()
        rows = len(data)
        times.append((t1 - t0) * 1000)
    return {
        "median_ms": round(statistics.median(times), 4),
        "mean_ms": round(statistics.mean(times), 4),
        "min_ms": round(min(times), 4),
        "max_ms": round(max(times), 4),
        "rows": rows,
        "repeats": repeats,
    }


def explain_plan(conn: sqlite3.Connection, stop_id: int) -> list[str]:
    rows = conn.execute(
        "EXPLAIN QUERY PLAN " + STOP_ROUTES_SQL, {"stop_id": stop_id}
    ).fetchall()
    return [" | ".join(str(c) for c in row) for row in rows]


def open_variant(path: Path, with_index: bool) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys=ON")
    # Keep primary key; only toggle the explicit stop_id index.
    if with_index:
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_routestop_stop_id ON RouteStop(stop_id)"
        )
    else:
        conn.execute("DROP INDEX IF EXISTS idx_routestop_stop_id")
    conn.execute("ANALYZE")
    return conn


def main() -> int:
    if not SRC_DB.exists():
        print(f"Missing database: {SRC_DB}")
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        with_idx = tmp_path / "with_index.sqlite"
        no_idx = tmp_path / "no_index.sqlite"
        shutil.copy2(SRC_DB, with_idx)
        shutil.copy2(SRC_DB, no_idx)

        conn_on = open_variant(with_idx, with_index=True)
        conn_off = open_variant(no_idx, with_index=False)

        results = {
            "measured_at_utc": datetime.now(timezone.utc).isoformat(),
            "environment": {"python": platform.python_version(), "platform": platform.platform(),
                            "machine": platform.machine(), "processor": platform.processor()},
            "sqlite_version": sqlite3.sqlite_version,
            "source_db": str(SRC_DB),
            "query": "Production stop_routes query from core_queries.sql, including translated endpoints",
            "sql": STOP_ROUTES_SQL,
            "index": "RouteStop(stop_id) explicit index vs dropped",
            "note": (
                "Primary key on RouteStop(route_id, route_seq, stop_seq) remains. "
                "Times are wall-clock on this machine; small ms gaps are reported as-is."
            ),
            "repeats_per_stop": REPEATS,
            "stops": {},
        }

        for stop_id in STOP_IDS:
            assert conn_on.execute(STOP_ROUTES_SQL, {"stop_id":stop_id}).fetchall() == conn_off.execute(
                STOP_ROUTES_SQL, {"stop_id":stop_id}).fetchall(), "Index variants returned different rows"
            on = median_ms(conn_on, stop_id)
            off = median_ms(conn_off, stop_id)
            plan_on = explain_plan(conn_on, stop_id)
            plan_off = explain_plan(conn_off, stop_id)
            results["stops"][str(stop_id)] = {
                "with_index": on,
                "without_index": off,
                "median_delta_ms": round(off["median_ms"] - on["median_ms"], 4),
                "explain_with_index": plan_on,
                "explain_without_index": plan_off,
                "results_equal": True,
            }
            print(
                f"stop {stop_id}: with={on['median_ms']} ms  "
                f"without={off['median_ms']} ms  "
                f"delta={off['median_ms'] - on['median_ms']:.4f} ms  "
                f"rows={on['rows']}"
            )

        results["route_order_plan"] = [list(row) for row in conn_on.execute(
            "EXPLAIN QUERY PLAN " + load_queries()["route_stops"], {"route_id":1001,"route_seq":1})]
        conn_on.close()
        conn_off.close()

    out = Path(__file__).with_name("index_benchmark_results.json")
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
