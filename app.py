"""HK Transit Explorer — Flask app for route search, stop lookup, and stats."""
from __future__ import annotations

import re
import sqlite3
import os
import secrets
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from flask import Flask, g, redirect, render_template, request, session, url_for

from i18n import (
    DEFAULT_LANG,
    HTML_LANG,
    LANG_LABELS,
    LANGS,
    normalize_lang,
    pick_field,
    t,
)
from query_runner import execute_query
from network_view import station_distribution
from search_helpers import route_prefix_search, stop_candidates, paginate, enrich_stops

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "hk_transit.sqlite"

app = Flask(__name__)
app.config["DATABASE"] = str(DB_PATH)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")


def positive_id(value):
    """Accept only positive IDs representable by SQLite's signed 64-bit integer."""
    value = str(value).strip() if value is not None else ""
    if not re.fullmatch(r"[0-9]{1,19}", value):
        return None
    number = int(value)
    return number if 0 < number <= 9223372036854775807 else None


def local_return_path(value):
    if not value or not value.startswith("/") or value.startswith("//"):
        return url_for("index")
    if "\\" in value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        return url_for("index")
    try:
        parsed = urlsplit(value)
    except ValueError:
        return url_for("index")
    return value if not parsed.scheme and not parsed.netloc else url_for("index")

# Visual identity only — not official logos.
OPERATOR_COLORS = {
    "KMB": "#ED1D24",
    "CTB": "#F5C400",
    "LWB": "#FF6B00",
    "NLB": "#FFD100",
    "DB": "#00A3E0",
    "PI": "#6B4C9A",
    "XB": "#2F6B3A",
    "LRTFeeder": "#007A53",
}


def primary_operator(codes: str | None) -> str:
    if not codes:
        return ""
    return str(codes).split("+")[0].strip()


def operator_color(codes: str | None) -> str:
    return OPERATOR_COLORS.get(primary_operator(codes), "#B00020")


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        database = Path(app.config["DATABASE"])
        if not database.exists():
            raise FileNotFoundError(
                f"Database not found: {database}. Run import_data.py first."
            )
        conn = sqlite3.connect(database)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(_exc=None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def current_lang() -> str:
    return normalize_lang(session.get("lang", DEFAULT_LANG))


def format_fare(value, lang: str | None = None) -> str:
    lang = lang or current_lang()
    if value is None:
        return t(lang, "fare_missing")
    return f"HK${float(value):.2f}"


def clean_stop_name(name: str | None) -> str:
    """Show /<br> markup as readable text; Jinja still auto-escapes."""
    if not name:
        return ""
    return re.sub(r"/?<br\s*/?>", " / ", name, flags=re.IGNORECASE)


def localized_name(row, base: str, lang: str | None = None) -> str:
    lang = lang or current_lang()
    return clean_stop_name(pick_field(row, base, lang))


def list_operators(lang: str | None = None):
    lang = lang or current_lang()
    rows = get_db().execute(
        "SELECT operator_code, name_tc, name_sc, name_en FROM Operator "
        "ORDER BY operator_code"
    ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["display_name"] = localized_name(item, "name", lang)
        out.append(item)
    return out


def lang_switch_urls():
    """Preserve current path/query when switching language."""
    args = request.args.to_dict(flat=True)
    query = urlencode(args)
    nxt = request.path + (f"?{query}" if query else "")
    return {
        code: url_for("set_language", lang=code, next=nxt)
        for code in LANGS
    }


def page_links(pager, parameter='page'):
    args = request.args.to_dict(flat=True)
    for key, number in [('previous', pager['page'] - 1), ('next', pager['page'] + 1)]:
        pager[key] = (request.path + '?' + urlencode(dict(args, **{parameter: number}))) if 1 <= number <= pager['pages'] else None
    return pager


def candidate_page(rows, parameter='page'):
    lang = current_lang()
    rows = sorted(rows, key=lambda row: (localized_name(row, 'stop_name', lang).casefold(), row['stop_id']))
    visible, pager = paginate(rows, request.args.get(parameter))
    return enrich_stops(get_db(), visible), page_links(pager, parameter)


@app.context_processor
def inject_helpers():
    lang = current_lang()
    return {
        "lang": lang,
        "html_lang": HTML_LANG[lang],
        "langs": LANGS,
        "lang_labels": LANG_LABELS,
        "lang_urls": lang_switch_urls(),
        "t": lambda key, **kw: t(lang, key, **kw),
        "format_fare": lambda value: format_fare(value, lang),
        "clean_stop_name": clean_stop_name,
        "name": lambda row, base: localized_name(row, base, lang),
        "operator_color": operator_color,
        "primary_operator": primary_operator,
        "max_route_count": 0,
    }


@app.route("/set-language/<lang>")
def set_language(lang: str):
    session["lang"] = normalize_lang(lang)
    nxt = local_return_path(request.args.get("next"))
    return redirect(nxt)


@app.route("/")
def index():
    lang = current_lang()
    return render_template(
        "index.html",
        operators=list_operators(lang),
        network=station_distribution(get_db()),
        featured_route=next(iter(execute_query(get_db(), 'route_detail', {'route_id':1001})), None),
        totals={table: get_db().execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("Route", "Stop", "Operator")},
        active="home",
    )


@app.route("/routes")
def route_search():
    lang = current_lang()
    q = (request.args.get("q") or "").strip()
    operator = (request.args.get("operator") or "").strip() or None
    searched = "q" in request.args
    mode = 'prefix' if request.args.get('mode') == 'prefix' else 'exact'
    results = []
    message = None

    if searched and not q:
        message = t(lang, "msg_need_route")
    elif q:
        results = route_prefix_search(get_db(), q, operator) if mode == 'prefix' else execute_query(
            get_db(),
            "route_search",
            {"route_number": q, "operator_code": operator},
        )
        if not results:
            op = t(lang, "msg_op_suffix", op=operator) if operator else ""
            message = t(lang, "msg_no_route", q=q, op=op)

    results, pager = paginate(results, request.args.get('page'))
    return render_template(
        "routes.html",
        mode=mode,
        pager=page_links(pager),
        q=q,
        operator=operator or "",
        operators=list_operators(lang),
        results=results,
        message=message,
        searched=searched,
        active="routes",
    )


@app.route("/routes/<route_id>")
def route_detail(route_id):
    lang = current_lang()
    route_id = positive_id(route_id)
    detail_rows = execute_query(get_db(), "route_detail", {"route_id": route_id}) if route_id else []
    if not detail_rows:
        return render_template(
            "route_detail.html",
            route=None,
            branches=[],
            stops=[],
            selected_seq=None,
            error=t(lang, "err_bad_route"),
            active="routes",
        ), 404

    route = detail_rows[0]
    branches = execute_query(get_db(), "route_branches", {"route_id": route_id})
    if not branches:
        return render_template(
            "route_detail.html",
            route=route,
            branches=[],
            stops=[],
            selected_seq=None,
            error=t(lang, "err_no_stops"),
            active="routes",
        )

    seq_arg = request.args.get("seq")
    selected_seq = None
    branch_error = None

    if seq_arg is not None and seq_arg != "":
        try:
            if len(seq_arg) > 19:
                raise ValueError("Sequence is too long")
            selected_seq = int(seq_arg)
        except ValueError:
            branch_error = t(lang, "err_seq_int")
            selected_seq = branches[0]["route_seq"]
        else:
            valid = {b["route_seq"] for b in branches}
            if selected_seq not in valid:
                branch_error = t(lang, "err_bad_seq", id=route_id, seq=selected_seq)
                selected_seq = branches[0]["route_seq"]
    else:
        selected_seq = branches[0]["route_seq"]

    stops = execute_query(
        get_db(),
        "route_stops",
        {"route_id": route_id, "route_seq": selected_seq},
    )

    return render_template(
        "route_detail.html",
        route=route,
        branches=branches,
        stops=stops,
        selected_seq=selected_seq,
        selected_branch=next(b for b in branches if b["route_seq"] == selected_seq),
        error=branch_error,
        active="routes",
    )


@app.route("/stops")
def stop_search():
    lang = current_lang()
    q = (request.args.get("q") or "").strip()
    searched = "q" in request.args
    candidates = []
    message = None

    if searched and not q:
        message = t(lang, "msg_need_stop")
    elif q:
        candidates = stop_candidates(get_db(), q)
        if not candidates:
            message = t(lang, "msg_no_stop", q=q)

    candidates, pager = candidate_page(candidates)
    return render_template(
        "stops.html",
        pager=pager,
        q=q,
        candidates=candidates,
        message=message,
        searched=searched,
        active="stops",
    )


@app.route("/stops/<stop_id>")
def stop_detail(stop_id):
    lang = current_lang()
    stop_id = positive_id(stop_id)
    detail_rows = execute_query(get_db(), "stop_detail", {"stop_id": stop_id}) if stop_id else []
    if not detail_rows:
        return render_template(
            "stop_detail.html",
            stop=None,
            aliases=[],
            routes=[],
            error=t(lang, "err_bad_stop"),
            active="stops",
        ), 404

    stop = detail_rows[0]
    aliases = execute_query(get_db(), "stop_aliases", {"stop_id": stop_id})
    routes = execute_query(get_db(), "stop_routes", {"stop_id": stop_id})
    if aliases:
        display_name = localized_name(aliases[0], "stop_name", lang)
    else:
        display_name = str(stop_id)

    return render_template(
        "stop_detail.html",
        stop=stop,
        aliases=aliases,
        routes=routes,
        display_name=display_name,
        error=None,
        active="stops",
    )


def stop_label(stop_id: int, lang: str) -> str:
    aliases = execute_query(get_db(), "stop_aliases", {"stop_id": stop_id})
    if aliases:
        return localized_name(aliases[0], "stop_name", lang)
    detail = execute_query(get_db(), "stop_detail", {"stop_id": stop_id})
    return str(stop_id) if detail else ""


@app.route("/journey")
def journey():
    lang = current_lang()
    from_q = (request.args.get("from_q") or "").strip()
    to_q = (request.args.get("to_q") or "").strip()
    from_id_raw = (request.args.get("from_id") or "").strip()
    to_id_raw = (request.args.get("to_id") or "").strip()

    from_id = positive_id(from_id_raw)
    to_id = positive_id(to_id_raw)
    invalid_id = bool((from_id_raw and from_id is None) or (to_id_raw and to_id is None))

    from_candidates = (
        stop_candidates(get_db(), from_q)
        if from_q and from_id is None
        else []
    )
    to_candidates = (
        stop_candidates(get_db(), to_q)
        if to_q and to_id is None
        else []
    )

    # Auto-pick when keyword yields exactly one stop.
    if from_id is None and len(from_candidates) == 1:
        from_id = from_candidates[0]["stop_id"]
        from_candidates = []
    if to_id is None and len(to_candidates) == 1:
        to_id = to_candidates[0]["stop_id"]
        to_candidates = []

    from_name = stop_label(from_id, lang) if from_id is not None else ""
    to_name = stop_label(to_id, lang) if to_id is not None else ""

    results = []
    message = None
    searched = any(key in request.args for key in ("from_id", "to_id", "from_q", "to_q"))
    sort = request.args.get('sort', 'route')
    if sort not in ('route', 'stops', 'fare'):
        sort = 'route'

    if invalid_id:
        message = t(lang, "journey_invalid_id")
    elif (from_id is not None and not from_name) or (to_id is not None and not to_name):
        message = t(lang, "err_bad_stop")
    elif from_id is not None and to_id is not None:
        if from_id == to_id:
            message = t(lang, "journey_same_stop")
        elif not from_name:
            message = t(lang, "err_bad_stop")
        elif not to_name:
            message = t(lang, "err_bad_stop")
        else:
            results = execute_query(
                get_db(),
                "direct_routes",
                {"from_stop_id": from_id, "to_stop_id": to_id},
            )
            if not results:
                message = t(lang, "journey_none")
    elif searched:
        if (from_q and from_id is None and not from_candidates) or (to_q and to_id is None and not to_candidates):
            message = t(lang, "journey_no_stop")
        elif not from_candidates and not to_candidates:
            message = t(lang, "journey_need_both")

    if sort == 'stops':
        results.sort(key=lambda r: (r['stop_span'], r['route_id'], r['route_seq'], r['from_stop_seq'], r['to_stop_seq']))
    elif sort == 'fare':
        results.sort(key=lambda r: (r['full_fare'] is None, r['full_fare'] or 0, r['stop_span'], r['route_id']))
    from_candidates, from_pager = candidate_page(from_candidates, 'from_page')
    to_candidates, to_pager = candidate_page(to_candidates, 'to_page')
    return render_template(
        "journey.html",
        sort=sort,
        from_pager=from_pager,
        to_pager=to_pager,
        from_q=from_q,
        to_q=to_q,
        from_id=from_id,
        to_id=to_id,
        from_name=from_name,
        to_name=to_name,
        from_candidates=from_candidates,
        to_candidates=to_candidates,
        results=results,
        message=message,
        active="journey",
    )


@app.route("/stats")
def stats():
    lang = current_lang()
    rows = execute_query(get_db(), "operator_stats")
    # operator_stats returns name_tc only; enrich for display
    enriched = []
    ops = {
        r["operator_code"]: r
        for r in get_db().execute(
            "SELECT operator_code, name_tc, name_sc, name_en FROM Operator"
        )
    }
    for row in rows:
        item = dict(row)
        op = ops.get(row["operator_code"], {})
        item.update(op)
        item["display_name"] = localized_name(item, "name", lang) if op else row.get("name_tc", "")
        enriched.append(item)

    total_routes = get_db().execute("SELECT COUNT(*) AS n FROM Route").fetchone()["n"]
    total_stops = get_db().execute("SELECT COUNT(*) AS n FROM Stop").fetchone()["n"]
    sum_routes = sum(r["route_count"] for r in enriched)
    joint_extra = sum_routes - total_routes
    busy_stops = execute_query(get_db(), "busy_stops", {"limit_n": 10})
    max_route_count = max((r["route_count"] for r in enriched), default=1) or 1
    return render_template(
        "stats.html",
        rows=enriched,
        busy_stops=busy_stops,
        total_routes=total_routes,
        total_stops=total_stops,
        sum_routes=sum_routes,
        joint_extra=joint_extra,
        max_route_count=max_route_count,
        active="stats",
    )


@app.errorhandler(404)
def page_not_found(_error):
    return render_template("error.html", active="", error=t(current_lang(), "page_missing")), 404


if __name__ == "__main__":
    app.run(debug=False, port=5083)
