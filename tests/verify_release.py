import collections
import json
import pathlib
import random
import sqlite3
import sys

project = pathlib.Path(__file__).resolve().parents[1]
root = project
sys.path.insert(0, str(project))
from app import app
from query_runner import execute_query
from import_data import read_source

original = sqlite3.connect(project / 'hk_transit.sqlite')
rebuilt = sqlite3.connect(root / 'rebuilt.sqlite')
report = {'table_comparison': {}, 'rebuilt_pages': {}, 'direct_source_comparison': {}}
for table in ('Operator', 'Route', 'Stop', 'RouteStop', 'RouteOperator'):
    order = '1,2' if table == 'RouteOperator' else '1,2,3'
    a = original.execute(f'SELECT * FROM {table} ORDER BY {order}').fetchall()
    b = rebuilt.execute(f'SELECT * FROM {table} ORDER BY {order}').fetchall()
    assert a == b, table
    report['table_comparison'][table] = {'rows': len(a), 'identical': True}
app.config.update(TESTING=True, DATABASE=str(root / 'rebuilt.sqlite'))
client = app.test_client()
for path in ('/', '/routes?q=1&operator=KMB', '/routes/1001?seq=1',
             '/routes/1001?seq=2', '/stops?q=Central', '/stops/4001',
             '/journey?from_id=4001&to_id=4010', '/stats'):
    response = client.get(path)
    assert response.status_code == 200, path
    report['rebuilt_pages'][path] = response.status_code

rows, _ = read_source(project / 'data/raw', 'RSTOP')
visits = collections.defaultdict(list)
branches = collections.defaultdict(list)
for row in rows:
    visit = (int(row['ROUTE_ID']), int(row['ROUTE_SEQ']), int(row['STOP_SEQ']))
    visits[int(row['STOP_ID'])].append(visit)
    branches[visit[:2]].append(row)
rng = random.Random(5003)
pairs = {(4001, 4010), (4010, 4001)}
for key in rng.sample(sorted(branches), 40):
    stops = sorted(branches[key], key=lambda r: r['STOP_SEQ'])
    if len(stops) >= 2:
        a, b = stops[0]['STOP_ID'], stops[-1]['STOP_ID']
        if a != b:
            pairs.update(((a, b), (b, a)))
for a, b in sorted(pairs):
    expected = sorted((ra, da, sa, sb) for ra, da, sa in visits[a]
                      for rb, db, sb in visits[b] if ra == rb and da == db and sa < sb)
    actual = execute_query(original, 'direct_routes', {'from_stop_id': a, 'to_stop_id': b})
    actual = sorted((r['route_id'], r['route_seq'], r['from_stop_seq'], r['to_stop_seq']) for r in actual)
    assert actual == expected, (a, b)
report['direct_source_comparison'] = {'pairs': len(pairs), 'all_passed': True,
    'method': 'Python enumeration of original RSTOP visits, including reversed endpoints; no production JOIN reused.'}
report['integrity_check'] = original.execute('PRAGMA integrity_check').fetchone()[0]
report['foreign_key_violations'] = original.execute('PRAGMA foreign_key_check').fetchall()
original.close()
rebuilt.close()
(root / 'tests/release_checks.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(report, ensure_ascii=False, indent=2))
