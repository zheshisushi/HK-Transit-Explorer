"""Search and presentation helpers; the source database is never modified."""
import math
import re

from query_runner import execute_query


def natural_key(value):
    return tuple((0, int(p)) if p.isdigit() else (1, p.casefold())
                 for p in re.split(r'(\d+)', str(value)))


def route_prefix_search(conn, keyword, operator):
    rows = conn.execute('''
        SELECT r.*, (SELECT group_concat(operator_code, '+') FROM
            (SELECT operator_code FROM RouteOperator WHERE route_id=r.route_id
             ORDER BY operator_code)) AS operator_codes
        FROM Route r
        WHERE ? <> '' AND substr(lower(r.route_name_en),1,length(?))=lower(?)
          AND (? IS NULL OR EXISTS (SELECT 1 FROM RouteOperator ro
               WHERE ro.route_id=r.route_id AND ro.operator_code=?))
    ''', (keyword, keyword, keyword, operator, operator)).fetchall()
    return sorted((dict(row) for row in rows), key=lambda r: (natural_key(r['route_name_en']), r['route_id']))


def stop_candidates(conn, keyword):
    # IDs identify physical stops; numeric name searches still work when no ID exists.
    if re.fullmatch(r'[0-9]{1,19}', keyword) and 0 < int(keyword) <= 9223372036854775807:
        stop_id = int(keyword)
        aliases = execute_query(conn, 'stop_aliases', {'stop_id': stop_id})
        if aliases:
            return [aliases[0]]
    return execute_query(conn, 'stop_candidates', {'keyword': keyword})


def paginate(rows, raw_page, size=24):
    pages = max(1, math.ceil(len(rows) / size))
    text = str(raw_page or '1')
    page = int(text) if re.fullmatch(r'[0-9]{1,9}', text) else 1
    page = max(1, min(page, pages))
    start = (page - 1) * size
    return rows[start:start + size], {'page': page, 'pages': pages, 'total': len(rows),
                                    'start': start + 1 if rows else 0, 'end': min(start + size, len(rows))}


def enrich_stops(conn, rows):
    """One query per displayed page, rather than one query per candidate."""
    if not rows:
        return []
    placeholders = ','.join('?' for _ in rows)
    services = conn.execute(f'''
        SELECT DISTINCT rs.stop_id, r.route_id, r.route_name_en, ro.operator_code
        FROM RouteStop rs JOIN Route r ON r.route_id=rs.route_id
        JOIN RouteOperator ro ON ro.route_id=r.route_id
        WHERE rs.stop_id IN ({placeholders})
    ''', [r['stop_id'] for r in rows]).fetchall()
    grouped = {r['stop_id']: {'ids': set(), 'numbers': set(), 'operators': set()} for r in rows}
    for service in services:
        item = grouped[service['stop_id']]
        item['ids'].add(service['route_id'])
        item['numbers'].add(service['route_name_en'])
        item['operators'].add(service['operator_code'])
    return [dict(row, route_count=len(grouped[row['stop_id']]['ids']),
                 route_numbers=sorted(grouped[row['stop_id']]['numbers'], key=natural_key)[:6],
                 more_numbers=max(0, len(grouped[row['stop_id']]['numbers']) - 6),
                 operators=' · '.join(sorted(grouped[row['stop_id']]['operators']))) for row in rows]
