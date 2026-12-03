"""Rebuild the HK Transit Explorer database from the supplied XLSX/CSV-named workbooks."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import tempfile
from openpyxl import load_workbook

MAPS = {
 'Operator': [('operator_code','COMPANY_CODE'),('name_tc','COMPANY_NAMEC'),('name_sc','COMPANY_NAMES'),('name_en','COMPANY_NAMEE'),('description','DESCRIPTION')],
 'Route': [('route_id','ROUTE_ID'),('source_company_code','COMPANY_CODE'),('route_name_tc','ROUTE_NAMEC'),('route_name_sc','ROUTE_NAMES'),('route_name_en','ROUTE_NAMEE'),('route_type','ROUTE_TYPE'),('service_mode','SERVICE_MODE'),('special_type','SPECIAL_TYPE'),('journey_time','JOURNEY_TIME'),('start_name_tc','LOC_START_NAMEC'),('start_name_sc','LOC_START_NAMES'),('start_name_en','LOC_START_NAMEE'),('end_name_tc','LOC_END_NAMEC'),('end_name_sc','LOC_END_NAMES'),('end_name_en','LOC_END_NAMEE'),('full_fare','FULL_FARE'),('hyperlink_tc','HYPERLINK_C'),('hyperlink_sc','HYPERLINK_S'),('hyperlink_en','HYPERLINK_E'),('last_update_date','LAST_UPDATE_DATE')],
 'Stop': [('stop_id','STOP_ID'),('stop_type','STOP_TYPE'),('x','X'),('y','Y'),('last_update_date','LAST_UPDATE_DATE')],
 'RouteStop': [('route_id','ROUTE_ID'),('route_seq','ROUTE_SEQ'),('stop_seq','STOP_SEQ'),('stop_id','STOP_ID'),('stop_pick_drop','STOP_PICK_DROP'),('stop_name_tc','STOP_NAMEC'),('stop_name_sc','STOP_NAMES'),('stop_name_en','STOP_NAMEE'),('last_update_date','LAST_UPDATE_DATE')]
}
KEYS={'COMPANY_CODE':('COMPANY_CODE',),'ROUTE':('ROUTE_ID',),'STOP':('STOP_ID',),'RSTOP':('ROUTE_ID','ROUTE_SEQ','STOP_SEQ')}
INTS={'route_id','route_type','special_type','journey_time','stop_id','stop_type','route_seq','stop_seq','stop_pick_drop'}
NUMBERS={'x','y','full_fare'}

def convert(field, value):
 if value is None or value == '': return None
 if field in INTS:
  number=float(value)
  if not math.isfinite(number) or not number.is_integer(): raise ValueError(f'Invalid integer {field}: {value!r}')
  return int(number)
 if field in NUMBERS:
  number=float(value)
  if not math.isfinite(number): raise ValueError(f'Invalid number {field}: {value!r}')
  return number
 return str(value)

def read_source(directory, name):
 candidates=[directory/(name+ext) for ext in ('.xlsx','.csv')]
 path=next((p for p in candidates if p.exists()),None)
 if path is None: raise FileNotFoundError(f'Missing {name}.xlsx or {name}.csv in {directory}')
 # A file object allows openpyxl to read XLSX content even when named .csv.
 with path.open('rb') as stream:
  if stream.read(4)!=b'PK\x03\x04': raise ValueError(f'{path}: expected XLSX workbook content')
  stream.seek(0)
  book=load_workbook(stream,read_only=True,data_only=True)
  try:
   if len(book.worksheets)!=1: raise ValueError(f'{path}: expected one worksheet')
   iterator=book.active.iter_rows(values_only=True)
   preamble=[next(iterator) for _ in range(3)]
   headers=list(next(iterator))
   if not preamble[0] or preamble[0][0]!=name: raise ValueError(f'{path}: unexpected table label')
   if any(not h for h in headers) or len(set(headers))!=len(headers): raise ValueError(f'{path}: invalid headers')
   rows=[];seen=set()
   for line,values in enumerate(iterator,5):
    if all(v is None for v in values): continue
    row=dict(zip(headers,values))
    key=tuple(row[k] for k in KEYS[name])
    if any(v is None or v=='' for v in key) or key in seen:
     raise ValueError(f'{path}:{line}: missing or duplicate key {key}')
    seen.add(key);rows.append(row)
  finally: book.close()
 return rows, {'filename':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'export_metadata':list(preamble[1]),'source_rows':len(rows),'missing_values':{h:sum(r.get(h) in (None,'') for r in rows) for h in headers if any(r.get(h) in (None,'') for r in rows)}}

def insert(conn, table, rows):
 mapping=MAPS[table]
 columns=','.join(x for x,_ in mapping)
 placeholders=','.join('?' for _ in mapping)
 conn.executemany(f'INSERT INTO {table} ({columns}) VALUES ({placeholders})',
  (tuple(convert(dest,row[src]) for dest,src in mapping) for row in rows))

def build(raw, target, schema):
 sources={}; report={'sources':{},'scope':'All supplied routes; split-fare workbook FARE is not imported.'}
 for name in KEYS:
  sources[name],report['sources'][name]=read_source(raw,name)
 if any(r['ROUTE_TYPE']!=1 for r in sources['ROUTE']):
  raise ValueError('Unexpected route type: re-evaluate scope before import')
 if any(r['DISTRICT'] not in (None,'') for r in sources['ROUTE']) or any(r['STOP_CODE'] not in (None,'') for r in sources['STOP']):
  raise ValueError('Previously empty omitted fields now contain data; update schema before import')
 dictionary={r['COMPANY_CODE']:r for r in sources['COMPANY_CODE']}
 links=[];used=set()
 for r in sources['ROUTE']:
  codes=r['COMPANY_CODE'].split('+')
  if len(set(codes))!=len(codes): raise ValueError('Duplicate operator within route')
  for code in codes:
   if code not in dictionary or '+' in code: raise ValueError(f'Unknown independent operator {code}')
   used.add(code);links.append((r['ROUTE_ID'],code))
 route_ids={r['ROUTE_ID'] for r in sources['ROUTE']}
 selected_rs=[r for r in sources['RSTOP'] if r['ROUTE_ID'] in route_ids]
 stop_ids={r['STOP_ID'] for r in selected_rs}
 selected_stops=[r for r in sources['STOP'] if r['STOP_ID'] in stop_ids]
 report['row_accounting']={
  'COMPANY_CODE':{'source':len(dictionary),'retained':len(used),'excluded':len(dictionary)-len(used),'excluded_codes':sorted(set(dictionary)-used),'reason':'Exclude combined labels and unreferenced operators; retain independent referenced operators'},
  'ROUTE':{'source':len(sources['ROUTE']),'retained':len(route_ids),'excluded':0},
  'STOP':{'source':len(sources['STOP']),'retained':len(selected_stops),'excluded':len(sources['STOP'])-len(selected_stops)},
  'RSTOP':{'source':len(sources['RSTOP']),'retained':len(selected_rs),'excluded':len(sources['RSTOP'])-len(selected_rs)},
  'RouteOperator':{'generated':len(links),'additional_joint_links':len(links)-len(route_ids)}}
 report['cleaning_rules']=['Empty strings become SQL NULL; required fields fail rather than silently drop records.','Route numbers/operator codes are text; sequence fields are integers.','Raw station names, including markup-like text, remain unchanged.','Omit entirely empty DISTRICT and STOP_CODE; fail if future input contains values.','Dates and original combined operator codes retained as source text.','FARE excluded from first-version scope; full fare comes from ROUTE.FULL_FARE.']
 conn=sqlite3.connect(target)
 try:
  conn.executescript(schema.read_text(encoding='utf-8'))
  with conn:
   insert(conn,'Operator',[dictionary[c] for c in sorted(used)])
   insert(conn,'Route',sources['ROUTE']);insert(conn,'Stop',selected_stops)
   insert(conn,'RouteStop',selected_rs)
   conn.executemany('INSERT INTO RouteOperator VALUES (?,?)',links)
   violations=conn.execute('PRAGMA foreign_key_check').fetchall()
   integrity=conn.execute('PRAGMA integrity_check').fetchall()
   if violations or integrity!=[('ok',)]: raise ValueError(f'Database validation failed: {violations}, {integrity}')
  report['validation']={'foreign_key_violations':violations,'integrity_check':'ok','sqlite_version':sqlite3.sqlite_version,'table_counts':{t:conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in (*MAPS,'RouteOperator')}}
  report['sample']={'route':conn.execute('SELECT route_id,route_name_en,source_company_code,full_fare FROM Route WHERE route_id=1001').fetchall(),'first_two_stops':conn.execute('SELECT stop_seq,stop_id,stop_name_tc FROM RouteStop WHERE route_id=1001 AND route_seq=1 ORDER BY stop_seq LIMIT 2').fetchall()}
 finally: conn.close()
 return report

def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--raw-dir',type=Path,required=True)
 parser.add_argument('--db',type=Path,default=Path('hk_transit.sqlite'))
 parser.add_argument('--schema',type=Path,default=Path(__file__).with_name('schema.sql'))
 parser.add_argument('--report',type=Path)
 parser.add_argument('--overwrite',action='store_true',help='Replace an existing database only after the new import passes checks')
 args=parser.parse_args()
 if args.db.exists() and not args.overwrite: parser.error('Database already exists. Choose a new path or use --overwrite.')
 args.db.parent.mkdir(parents=True,exist_ok=True)
 report_path=args.report or args.db.with_suffix('.import_report.json')
 if report_path.resolve() in {args.db.resolve(),args.schema.resolve()}: parser.error('Report path must differ from database and schema')
 handle,tempname=tempfile.mkstemp(prefix='transit_import_',suffix='.sqlite',dir=args.db.parent);os.close(handle)
 temp=Path(tempname)
 try:
  report=build(args.raw_dir,temp,args.schema)
  report_path.parent.mkdir(parents=True,exist_ok=True)
  # Write the report before replacing a pre-existing database.
  report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
  os.replace(temp,args.db)
 finally:
  temp.unlink(missing_ok=True)
 print(json.dumps({'database':str(args.db),'report':str(report_path),**report['validation']},ensure_ascii=False,indent=2))

if __name__=='__main__': main()
