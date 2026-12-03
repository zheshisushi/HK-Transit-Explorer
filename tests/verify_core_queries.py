"""Verify query results against independent expectations read from original workbooks."""
import argparse
from collections import defaultdict, Counter
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from openpyxl import load_workbook
from query_runner import execute_query


def read_workbook(directory, name):
 path=next((directory/(name+ext) for ext in ('.xlsx','.csv') if (directory/(name+ext)).exists()),None)
 if path is None:raise FileNotFoundError(name)
 with path.open('rb') as f:
  book=load_workbook(f,read_only=True,data_only=True)
  try:
   rows=book.active.iter_rows(values_only=True)
   for _ in range(3):next(rows)
   headers=next(rows)
   return [dict(zip(headers,row)) for row in rows if any(v is not None for v in row)]
  finally:book.close()


def verify(raw, database):
 route_rows=read_workbook(raw,'ROUTE');stop_rows=read_workbook(raw,'RSTOP')
 routes={r['ROUTE_ID']:r for r in route_rows}
 branches=defaultdict(list);visits=defaultdict(set);names=defaultdict(set)
 for r in stop_rows:
  branches[r['ROUTE_ID'],r['ROUTE_SEQ']].append(r)
  visits[r['STOP_ID']].add((r['ROUTE_ID'],r['ROUTE_SEQ']))
  names[r['STOP_ID']].add((r['STOP_NAMEC'],r['STOP_NAMES'],r['STOP_NAMEE']))
 for rows in branches.values():rows.sort(key=lambda r:r['STOP_SEQ'])
 conn=sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True)
 checks=[];examples={}
 def check(title, condition, evidence):
  if not condition:raise AssertionError(title)
  checks.append({'case':title,'status':'PASS','evidence':evidence})
 def q(name,**params):return execute_query(conn,name,params)
 try:
  actual=q('route_search',route_number='1',operator_code=None)
  expected=sorted(r['ROUTE_ID'] for r in route_rows if str(r['ROUTE_NAMEE'])=='1')
  check('正常路线号及同号多条', [r['route_id'] for r in actual]==expected,{'route_number':'1','route_ids':expected})
  examples['route_search_1']=actual
  actual=q('route_search',route_number=' 1 ',operator_code='KMB')
  check('去除输入两端空格并按运营商筛选',[r['route_id'] for r in actual]==[1001],actual)
  joint=next(r for r in route_rows if r['COMPANY_CODE']=='KMB+CTB')
  for operator in ['KMB','CTB']:
   actual=q('route_search',route_number=str(joint['ROUTE_NAMEE']),operator_code=operator)
   expected=sorted(r['ROUTE_ID'] for r in route_rows if str(r['ROUTE_NAMEE'])==str(joint['ROUTE_NAMEE']) and operator in r['COMPANY_CODE'].split('+'))
   check(f'联营路线可由 {operator} 筛选',[r['route_id'] for r in actual]==expected,{'sample_joint_route':joint['ROUTE_ID'],'matching_ids':expected})
  for value in ['','   ','NO_SUCH_ROUTE_987654',"1' OR 1=1 --"]:
   check('空输入/未知路线/特殊字符输入',q('route_search',route_number=value,operator_code=None)==[],{'input':value,'returned':0})
  detail=q('route_detail',route_id=1001)
  check('路线详情及全程票价',len(detail)==1 and detail[0]['full_fare']==routes[1001]['FULL_FARE'] and detail[0]['route_name_en']=='1',{'route_id':1001,'full_fare':detail[0]['full_fare']})
  actual=q('route_branches',route_id=1001)
  expected=[{'route_seq':seq,'stop_count':len(rows),'first_stop_name_tc':rows[0]['STOP_NAMEC'],'last_stop_name_tc':rows[-1]['STOP_NAMEC']} for (rid,seq),rows in sorted(branches.items()) if rid==1001]
  for item in expected:
   rows=branches[1001,item['route_seq']]
   for suffix,source in [('sc','STOP_NAMES'),('en','STOP_NAMEE')]:
    item['first_stop_name_'+suffix]=rows[0][source]
    item['last_stop_name_'+suffix]=rows[-1][source]
  check('分支列表及实际首末站',actual==expected,actual);examples['route_1001_branches']=actual
  # Compare every branch with original rows: catches order, missing rows, names and fare mismatches.
  for (rid,seq),rows in branches.items():
   actual=q('route_stops',route_id=rid,route_seq=seq)
   expected=[(r['STOP_SEQ'],r['STOP_ID'],r['STOP_NAMEC'],r['STOP_NAMES'],r['STOP_NAMEE'],r['STOP_PICK_DROP'],routes[rid]['FULL_FARE']) for r in rows]
   assert [(r['stop_seq'],r['stop_id'],r['stop_name_tc'],r['stop_name_sc'],r['stop_name_en'],r['stop_pick_drop'],r['full_fare']) for r in actual]==expected,(rid,seq)
  check('全量路线分支站序、站名和票价对照原表',True,{'branches_checked':len(branches),'rows_checked':len(stop_rows)})
  examples['route_1001_seq_1_first_three']=q('route_stops',route_id=1001,route_seq=1)[:3]
  repeated=next((key for key,rows in branches.items() if len({r['STOP_ID'] for r in rows})<len(rows)))
  frequency=Counter(r['STOP_ID'] for r in branches[repeated]);repeat_stop=next(sid for sid,n in frequency.items() if n>1)
  for sid in [4001,repeat_stop]:
   actual=q('stop_routes',stop_id=sid)
   check('站点反查及重复途经去重',[(r['route_id'],r['route_seq']) for r in actual]==sorted(visits[sid]),{'stop_id':sid,'unique_route_branches':len(actual)})
  examples['stop_4001_routes']=q('stop_routes',stop_id=4001)
  examples['stop_4001_aliases']=q('stop_aliases',stop_id=4001)
  check('站名别名原样保留', {(r['stop_name_tc'],r['stop_name_sc'],r['stop_name_en']) for r in examples['stop_4001_aliases']}==names[4001],examples['stop_4001_aliases'])
  by_name=defaultdict(set)
  for sid,aliases in names.items():
   for tc,sc,en in aliases:by_name[tc].add(sid)
  same_name=next(name for name,ids in sorted(by_name.items()) if len(ids)>1 and '<br' not in name.lower())
  for keyword in ['竹園邨','浸信會天虹小學','CHUK YUEN','竹园邨',same_name,'','  ','%','_',"' OR 1=1 --"]:
   needle=keyword.strip().lower()
   expected={sid for sid,aliases in names.items() if needle and any(needle in value.lower() for alias in aliases for value in alias)}
   actual=q('stop_candidates',keyword=keyword)
   ids=[r['stop_id'] for r in actual]
   check('站名候选按 ID 去重并匹配任意语言别名',set(ids)==expected and len(ids)==len(set(ids)),{'keyword':keyword,'candidate_ids':sorted(expected)})
   if keyword in ['竹園邨','浸信會天虹小學',same_name]:examples['stop_search_'+keyword]=actual
  for query,params in [('route_detail',{'route_id':-1}),('route_branches',{'route_id':-1}),('route_stops',{'route_id':1001,'route_seq':999}),('stop_detail',{'stop_id':-1}),('stop_aliases',{'stop_id':-1}),('stop_routes',{'stop_id':-1})]:
   check('无效路线/分支/站点返回空结果',q(query,**params)==[],{'query':query,'params':params})
  actual=q('operator_stats');expected={}
  for r in route_rows:
   for operator in r['COMPANY_CODE'].split('+'):
    expected.setdefault(operator,{'routes':set(),'stops':set()})['routes'].add(r['ROUTE_ID'])
  for r in stop_rows:
   for operator in routes[r['ROUTE_ID']]['COMPANY_CODE'].split('+'):
    expected[operator]['stops'].add(r['STOP_ID'])
  check('运营商统计与原始数据独立计数一致', {r['operator_code']:(r['route_count'],r['stop_count']) for r in actual}=={k:(len(v['routes']),len(v['stops'])) for k,v in expected.items()},actual)
  examples['operator_stats']=actual
  # Source contains no missing full fares: test NULL behavior only in an isolated in-memory copy.
  scratch=sqlite3.connect(':memory:')
  try:
   conn.backup(scratch);scratch.execute('UPDATE Route SET full_fare=NULL WHERE route_id=1001')
   check('缺失票价模拟（仅内存副本）',execute_query(scratch,'route_detail',{'route_id':1001})[0]['full_fare'] is None and all(r['full_fare'] is None for r in execute_query(scratch,'route_stops',{'route_id':1001,'route_seq':1})),{'source_has_missing_fares':False,'simulation':'memory copy only','result':'NULL preserved; display message remains a webpage responsibility'})
  finally:scratch.close()
 finally:conn.close()
 return {'scope':'Database SQL verification only, not browser/Flask acceptance or index benchmark.','passed':len(checks),'failed':0,'checks':checks},examples


def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--raw-dir',type=Path,required=True)
 parser.add_argument('--db',type=Path,default=ROOT / 'hk_transit.sqlite')
 parser.add_argument('--output-dir',type=Path,default=Path(__file__).parent)
 args=parser.parse_args()
 report,examples=verify(args.raw_dir,args.db)
 args.output_dir.mkdir(parents=True,exist_ok=True)
 for name,data in [('query_validation.json',report),('query_examples.json',examples)]:
  (args.output_dir/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({'passed':report['passed'],'failed':report['failed'],'output_directory':str(args.output_dir)},ensure_ascii=False))

if __name__=='__main__':main()
