"""Read-only LOCAL checks of every panel, filters, canonical parity and SQL scope.

Writes only aggregate QA evidence under outputs/grafana-alignment. Credentials
stay in memory; no authentication bypass, new sessions, mail, or DB writes.
"""
import base64
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT/'outputs/grafana-alignment'
OUT.mkdir(parents=True, exist_ok=True)


def docker(args, **kwargs):
    return subprocess.run(['docker','compose',*args], cwd=ROOT, capture_output=True,
                          text=True, encoding='utf-8', check=True, **kwargs).stdout


def app(code):
    return json.loads(docker(['exec','-T','hooklight-ai','python','-'], input=code))


def substitute(sql, **values):
    sql=sql.replace('$__timeFrom()',"'"+values.pop('from_ts','1970-01-01T00:00:00Z')+"'")
    sql=sql.replace('$__timeTo()',"'"+values.pop('to_ts',datetime.now(timezone.utc).isoformat())+"'")
    return re.sub(r'\$\{(\w+):sqlstring\}',lambda m:"'"+str(values.get(m[1],'__all')).replace("'","''")+"'",sql)


def snapshot():
    result=app('''import os,json,psycopg
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
 c.read_only=True
 out={}
 for table in ['campaigns','campaign_deliveries','events']:
  out[table]=c.execute("SELECT count(*),md5(string_agg(row_to_json(t)::text,'|' ORDER BY row_to_json(t)::text)) FROM "+table+' t').fetchone()
 print(json.dumps(out))
''')
    return result


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot-only',action='store_true')
    parser.add_argument('--sql-only',action='store_true')
    args=parser.parse_args()
    if args.snapshot_only:
        (OUT/'business-before.json').write_text(json.dumps(snapshot(),indent=2),encoding='utf-8')
        print('Business snapshot saved (counts and hashes only)')
        return
    d=json.loads((ROOT/'project/grafana/dashboards/Hooklight-Dashboard.json').read_text(encoding='utf-8'))
    panels={p['id']:p for p in d['panels'] if 'targets' in p}
    queries={str(i):substitute(p['targets'][0]['rawSql']) for i,p in panels.items()}
    queries['annotation']=substitute(d['annotations']['list'][0]['rawSql'])
    for v in d['templating']['list']:queries['var_'+v['name']]=substitute(v['query'])
    code='''import os,json,psycopg
from psycopg.rows import dict_row
queries=QUERIES
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row,autocommit=True) as c:
 c.execute('SET default_transaction_read_only=on')
 out={}
 for key,sql in queries.items():
  try:out[key]={'rows':c.execute(sql).fetchall()}
  except Exception as e:out[key]={'error':str(e)}
 print(json.dumps(out,default=str,ensure_ascii=False))
'''.replace('QUERIES',repr(queries))
    direct=app(code)
    errors={k:v['error'] for k,v in direct.items() if 'error' in v}
    assert not errors,errors
    if args.sql_only:
        print(json.dumps({'status':'PASS','read_only_queries_checked':len(direct)}))
        return
    # Match canonical total by combining the explicitly separated populations.
    history=direct['21']['rows']
    completed={r['Campaña'] for r in history if r['Estado']=='Terminada'}
    assert len(completed)==5,completed
    assert len(history)==2*len({r['Campaña'] for r in history})
    for r in history:
        assert 0<=r['Con clic']<=r['Con apertura']<=r['Con envío'],r
        assert r['Tasa de clic (%)'] is None or 0<=float(r['Tasa de clic (%)'])<=100,r
    # Build campaign-specific full-period history queries and risk reader checks.
    parity_code='''import os,json,psycopg
from psycopg.rows import dict_row
from types import SimpleNamespace
from app.campaign_metrics import load_metrics
from app.final_report import _load_client_metrics
history_sql=HISTORY
risk_sql=RISK
out=[]
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
 c.read_only=True
 campaigns=c.execute("SELECT id,name,organization_id FROM campaigns WHERE status IN ('completed','running') ORDER BY id").fetchall()
 for campaign in campaigns:
  principal=SimpleNamespace(role='platform_admin',organization_id=str(campaign['organization_id']))
  cur=c.cursor()
  metrics=load_metrics(cur,principal,campaign['id'])['total']
  rows=c.execute(history_sql.replace("'__campaign__'", "'"+campaign['id'].replace("'","''")+"'")).fetchall()
  total={key:sum(r[key] for r in rows) for key in ['Con envío','Con apertura','Con clic']}
  for metric,column in [('opened_unique','Con apertura'),('clicked_unique','Con clic')]:
   rate=next(r for r in metrics['rates'] if r['population']=='accepted' and r['unit']=='unique_recipients' and r['metric']==metric)
   assert total[column]==rate['numerator'] and total['Con envío']==rate['denominator'],(campaign['name'],total,rate)
  # Report helper expects tuple rows, like its production caller.
  with c.cursor(row_factory=psycopg.rows.tuple_row) as report_cursor:
   report_score=_load_client_metrics(report_cursor,principal,campaign['id'])[0]
  risk_rows=c.execute(risk_sql.replace("'__campaign__'", "'"+campaign['id'].replace("'","''")+"'")).fetchall()
  assert len(risk_rows)==1 and risk_rows[0]['Índice (0–100)']==report_score
  out.append({'campaign':campaign['name'],'counts':total,'risk':report_score,'canonical_match':True})
print(json.dumps(out,default=str,ensure_ascii=False))
'''.replace('HISTORY',repr(substitute(panels[21]['targets'][0]['rawSql'],campaign='__campaign__'))).replace('RISK',repr(substitute(panels[20]['targets'][0]['rawSql'],campaign='__campaign__')))
    parity=app(parity_code)
    # Queries actually served through Grafana, with explicit All selection.
    user=docker(['exec','-T','grafana','printenv','GF_SECURITY_ADMIN_USER']).strip()
    password=docker(['exec','-T','grafana','printenv','GF_SECURITY_ADMIN_PASSWORD']).strip()
    headers={'Authorization':'Basic '+base64.b64encode((user+':'+password).encode()).decode(),'Content-Type':'application/json'}
    def api(path,body=None):
        with urlopen(Request('http://127.0.0.1:3000'+path,headers=headers,
                            data=json.dumps(body).encode() if body is not None else None),timeout=90) as response:
            return json.load(response)
    deadline=time.monotonic()+35
    while True:
        served=api('/api/dashboards/uid/dashboard')['dashboard']
        served_panels={p['id']:p for p in served['panels'] if 'targets' in p}
        if all(served_panels.get(i,{}).get('targets',[{}])[0].get('rawSql')==p['targets'][0]['rawSql'] for i,p in panels.items()):break
        assert time.monotonic()<deadline,'Provisioning has not refreshed'
        time.sleep(0.5)
    targets=[{**p['targets'][0],'refId':'P'+str(i),'datasource':p['datasource'],'rawSql':queries[str(i)]} for i,p in panels.items()]
    grafana=api('/api/ds/query',{'queries':targets,'from':'0','to':'now'})
    assert not {k:v.get('error') for k,v in grafana['results'].items() if v.get('error')},grafana
    # Exact previously failing interval: no clicks from deliveries sent before it.
    cut_sql=substitute(panels[21]['targets'][0]['rawSql'],campaign='193a509f-7753-58b2-85d2-b26919e01ca1',
                       from_ts='2026-10-07T15:25:01.608422Z',to_ts='2026-10-07T15:25:01.904520Z')
    cut=app("import os,json,psycopg\nfrom psycopg.rows import dict_row\nwith psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:\n c.read_only=True\n print(json.dumps(c.execute("+repr(cut_sql)+").fetchall(),default=str))")
    assert all(r['Tasa de clic (%)'] is None or float(r['Tasa de clic (%)'])<=100 for r in cut)
    assert any(r['Con envío']==0 and r['Tasa de clic (%)'] is None for r in cut)
    after=snapshot()
    before_path=OUT/'business-before.json'
    if before_path.exists():assert json.loads(before_path.read_text())==after,'Business data changed; investigate before completion'
    evidence={'status':'PASS','completed_campaigns':sorted(completed),'history_population_rows':len(history),
              'canonical_parity':parity,'previous_200_window':cut,'grafana_panels_checked':len(targets),
              'variables_checked':len(d['templating']['list']),'business_unchanged':before_path.exists(),
              'all_queries_read_only':True}
    (OUT/'verification.json').write_text(json.dumps(evidence,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(evidence,ensure_ascii=False))


if __name__=='__main__':main()
