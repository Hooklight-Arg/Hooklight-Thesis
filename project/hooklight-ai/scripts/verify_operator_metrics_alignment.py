"""Compare real LOCAL API, canonical report and live Grafana datasource responses."""
import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'outputs/operator-metrics-review'


def docker(*args, code=None):
    r=subprocess.run(['docker',*args],cwd=ROOT,input=code,capture_output=True,encoding='utf-8')
    if r.returncode:raise RuntimeError(r.stderr)
    return r.stdout


def rows(result):
    assert not result.get('error'),result.get('error')
    out=[]
    for frame in result.get('frames',[]):
        fields=[f['name'] for f in frame['schema']['fields']]
        out.extend(dict(zip(fields,v)) for v in zip(*frame['data']['values']))
    return out


def main():
    obj=json.loads(docker('inspect','grafana'))[0]
    assert obj['State']['Running']
    env=dict(v.split('=',1) for v in obj['Config']['Env'])
    auth=base64.b64encode((env['GF_SECURITY_ADMIN_USER']+':'+env['GF_SECURITY_ADMIN_PASSWORD']).encode()).decode()
    def gf(path,data=None):
        req=Request('http://127.0.0.1:3000'+path,headers={'Authorization':'Basic '+auth,'Content-Type':'application/json'},data=json.dumps(data).encode() if data is not None else None)
        with urlopen(req,timeout=60) as response:return json.load(response)
    dashboard=gf('/api/dashboards/uid/dashboard')['dashboard']
    org_dashboard=gf('/api/dashboards/uid/hooklight-organization-single')['dashboard']
    panels={p['id']:p for p in dashboard['panels'] if p.get('targets')}
    site=next(p for p in org_dashboard['panels'] if p['id']==201)
    as_of=datetime.now(timezone.utc)
    payload={'as_of':as_of.isoformat(),'grafana':{},'site_sql':site['targets'][0]['rawSql']}
    for period in ('90','full'):
        start=as_of-timedelta(days=90) if period=='90' else datetime(1970,1,1,tzinfo=timezone.utc)
        queries=[]
        for pid,key in [(21,'history'),(32,'funnel')]:
            sql=panels[pid]['targets'][0]['rawSql']
            sql=sql.replace('$__timeFrom()',"'"+start.isoformat()+"'").replace('$__timeTo()',"'"+as_of.isoformat()+"'")
            sql=re.sub(r'\$\{\w+:sqlstring\}',"'__all'",sql)
            queries.append({**panels[pid]['targets'][0],'refId':key,'datasource':panels[pid]['datasource'],'rawSql':sql})
        response=gf('/api/ds/query',{'queries':queries,'from':str(int(start.timestamp()*1000)),'to':str(int(as_of.timestamp()*1000))})
        payload['grafana'][period]={key:rows(response['results'][key]) for key in ('history','funnel')}
    docker('cp',str(Path(__file__).with_name('verify_operator_metrics_data.py')),'hooklight-ai:/tmp/verify_operator_metrics_data.py')
    data=json.loads(docker('compose','exec','-T','hooklight-ai','python','/tmp/verify_operator_metrics_data.py',code=json.dumps(payload)))
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/'alignment.json').write_text(json.dumps(data['evidence'],indent=2,ensure_ascii=False),encoding='utf-8')
    (OUT/'real-data.json').write_text(json.dumps(data['review'],indent=2,ensure_ascii=False),encoding='utf-8')
    if data['evidence'].get('report_pdf_generated'):
        docker('cp','hooklight-ai:/tmp/hooklight-metrics-faro-review.pdf',str(OUT/'faro-report-review.pdf'))
    e=data['evidence']
    print(json.dumps({'status':e['status'],'periods':e['periods'],'canonical_campaigns':len(e['canonical_campaigns']),
        'reports':e['reports'],'rls_checks':len(e['rls']),'filter_checks':len(e.get('filter_checks',[])),
        'pending':e['pending']},indent=2,ensure_ascii=False))


if __name__=='__main__':main()
