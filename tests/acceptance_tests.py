"""Flask acceptance checks for the four core features + A→B + stats.

Run from project root:
  python tests/acceptance_tests.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import app  # noqa: E402


CASES = []


def check(name: str, cond: bool, evidence=None) -> None:
    CASES.append(
        {
            "case": name,
            "status": "PASS" if cond else "FAIL",
            "evidence": evidence,
        }
    )
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name}")
    if evidence is not None and not cond:
        print("       ", evidence)


def main() -> int:
    client = app.test_client()

    # 1) Route search: same number, multiple operators
    with client.session_transaction() as sess:
        sess["lang"] = "zh-Hant"

    r = client.get("/routes?q=1")
    body = r.get_data(as_text=True)
    check(
        "路线搜索：路线号 1 返回多条",
        r.status_code == 200 and "找到 8 條路線" in body,
        {"status": r.status_code},
    )

    r = client.get("/routes?q=1&operator=KMB")
    body = r.get_data(as_text=True)
    check(
        "路线搜索：KMB 筛选只剩九巴 1",
        r.status_code == 200 and "KMB" in body and "竹園邨" in body and "找到 1 條路線" in body,
        {"has_kmb": "KMB" in body},
    )

    r = client.get("/routes?q=")
    check(
        "路线搜索：空输入提示",
        r.status_code == 200 and "請輸入路線號" in r.get_data(as_text=True),
    )

    # 2) Route detail + ordered stops
    r = client.get("/routes/1001?seq=1")
    body = r.get_data(as_text=True)
    check(
        "路线详情：1001 方向1 前两站与票价",
        r.status_code == 200
        and "竹園邨總站" in body
        and "天虹小學" in body
        and "HK$6.70" in body,
    )

    r = client.get("/routes/1001?seq=2")
    body = r.get_data(as_text=True)
    check(
        "路线详情：方向切换",
        r.status_code == 200 and "尖沙咀碼頭" in body and "竹園邨總站" in body,
    )

    r = client.get("/routes/999999")
    check("路线详情：无效 ID", r.status_code == 404)

    # 3) Stop reverse lookup
    r = client.get("/stops?q=竹園邨")
    body = r.get_data(as_text=True)
    check(
        "站点搜索：竹園邨有多个候选",
        r.status_code == 200 and "找到 2 個候選站點" in body,
    )

    r = client.get("/stops/4001")
    body = r.get_data(as_text=True)
    check(
        "站点反查：4001 含路线 1001 且约 10 组",
        r.status_code == 200 and "1001" in body and "共 10 個路線與方向組合" in body,
    )

    # 4) Stats
    r = client.get("/stats")
    body = r.get_data(as_text=True)
    check(
        "统计页：运营商与热门站点",
        r.status_code == 200
        and "KMB" in body
        and "911" in body
        and "途經路線最多的站點" in body,
    )

    # 5) A → B direct
    r = client.get("/journey?from_id=4001&to_id=4010")
    body = r.get_data(as_text=True)
    check(
        "直达查询：4001→4010 含九巴 1",
        r.status_code == 200 and "1001" in body and "KMB" in body and "HK$6.70" in body,
    )

    r = client.get("/journey?from_id=4001&to_id=4001")
    body = r.get_data(as_text=True)
    check(
        "直达查询：同一站点提示",
        r.status_code == 200 and ("不能相同" in body or "must differ" in body),
    )

    # Language switch
    with client.session_transaction() as sess:
        sess["lang"] = "en"
    r = client.get("/")
    check("语言切换：英文首页", r.status_code == 200 and b"Hong Kong bus" in r.data)

    passed = sum(1 for c in CASES if c["status"] == "PASS")
    failed = sum(1 for c in CASES if c["status"] == "FAIL")
    out = {
        "passed": passed,
        "failed": failed,
        "total": len(CASES),
        "checks": CASES,
    }
    out_path = Path(__file__).with_name("acceptance_results.json")
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSummary: {passed}/{len(CASES)} passed → {out_path}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
