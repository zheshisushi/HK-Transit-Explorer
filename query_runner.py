"""Load and run one named, parameterized query from core_queries.sql."""
import argparse
import json
from pathlib import Path
import re
import sqlite3


def load_queries(path=None):
 path=Path(path) if path else Path(__file__).with_name('core_queries.sql')
 parts=re.split(r'^-- name: ([a-z_]+)\s*$',path.read_text(encoding='utf-8'),flags=re.MULTILINE)
 return {parts[i]:parts[i+1].strip() for i in range(1,len(parts),2)}


def execute_query(connection, name, parameters=None):
 sql=load_queries()[name]
 cursor=connection.execute(sql,parameters or {})
 columns=[column[0] for column in cursor.description]
 return [dict(zip(columns,row)) for row in cursor.fetchall()]


def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('query',choices=sorted(load_queries()))
 parser.add_argument('--db',type=Path,default=Path(__file__).with_name('hk_transit.sqlite'))
 parser.add_argument('--params',default='{}',help='JSON object of named parameters')
 args=parser.parse_args()
 params=json.loads(args.params)
 if not isinstance(params,dict):parser.error('--params must be a JSON object')
 connection=sqlite3.connect(args.db.resolve().as_uri()+'?mode=ro',uri=True)
 try:
  connection.execute('PRAGMA foreign_keys=ON')
  print(json.dumps(execute_query(connection,args.query,params),ensure_ascii=False,indent=2))
 finally:connection.close()

if __name__=='__main__': main()
