"""Preparation-only diagnostics. Never approves, activates, reserves or sends."""
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from uuid import uuid4
import psycopg
from psycopg import sql


def snapshot():
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        c.read_only=True
        tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename NOT IN ('simulation_workbook_sync','hooklight_schema_migrations') ORDER BY tablename")]
        preserved={}
        for table in tables:
            rows=c.execute(sql.SQL('SELECT to_jsonb(t)::text FROM {} t ORDER BY 1').format(sql.Identifier(table))).fetchall()
            preserved[table]={'count':len(rows),'sha256':hashlib.sha256('\n'.join(r[0] for r in rows).encode()).hexdigest()}
        authorized=c.execute('SELECT email,version FROM local_test_email_authorizations WHERE active ORDER BY email').fetchall()
        pending=c.execute("SELECT campaign_id,state FROM campaign_execution_units WHERE payload->'configuration'->>'transport'='mailgun' AND state IN ('claimed','dispatching','uncertain')").fetchall()
    from app.runtime_config import mailgun_webhook_signing_key
    return {'tables':preserved,'authorized':authorized,'pending_real':pending,
        'runtime':{k:os.getenv(k) for k in ['HOOKLIGHT_MODE','HOOKLIGHT_EMAIL_TRANSPORT','HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','HOOKLIGHT_LIVE_TEST_SEND_ENABLED','HOOKLIGHT_PUBLIC_BASE_URL','HOOKLIGHT_AI_PROVIDER','HOOKLIGHT_AI_MODEL']},
        'groq_configured':bool(os.getenv('GROQ_API_KEY')),'mailgun_signing_configured':len(mailgun_webhook_signing_key())>=16}


def main():
    mode=sys.argv[1];directory=Path(sys.argv[2]);directory.mkdir(parents=True,exist_ok=True)
    if mode=='baseline':
        report=snapshot()
        (directory/'domain-baseline.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps({k:v for k,v in report.items() if k!='tables'}));return
    if mode=='groq':
        from app.ai_provider import get_ai_provider
        provider=get_ai_provider();assert provider,'Groq not configured'
        result=provider.generate_json('Prueba técnica LOCAL sin datos personales: devolvé exactamente un objeto JSON con ready=true. No redactes un correo.')
        assert result.get('ready') is True
        report={'provider':'groq','model':provider.model,'real_generation_probe':'PASS','PII':False,'campaign_writes':0,'email_sends':0}
        (directory/'groq-preflight.json').write_text(json.dumps(report,indent=2));print(json.dumps(report));return
    if mode=='public-audit':
        from concurrent.futures import ThreadPoolExecutor
        origin=sys.argv[3]
        assert origin.startswith('https://') and origin.endswith('.trycloudflare.com')
        paths=['/','/operator/','/operator/operator.js','/v1/auth/local-login','/v1/auth/me','/v1/auth/organizations',
            '/v1/operator/resources/organizations','/v1/operator/local/authorized-tests','/v1/operator/campaigns',
            '/internal/n8n/manifest-live/prepare','/internal/n8n/manifest-live/complete','/internal/n8n/manifest-execute',
            '/internal/n8n/intake','/intake/','/partner/','/local/','/docs','/redoc','/openapi.json','/health','/health/ready',
            '/metrics','/.env','/.git/config','/secrets','/webhook/hooklight-local-generate','/webhook/hooklight-manifest-live',
            '/%2e%2e/operator/','/%2e%2e/internal/n8n/manifest-live/prepare']
        def status(path):
            try:
                with urlopen(origin+path,timeout=15) as response:code=response.status
            except HTTPError as exc:code=exc.code
            return {'path':path,'status':code}
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(status,paths))
        assert all(r['status'] in {400,404} for r in results),results
        destination=directory
        report={'origin':origin,'blocked_routes':results,'public_panel_or_internal_API':False,'email_sends':0}
        (destination/'public-audit.json').write_text(json.dumps(report,indent=2));print(json.dumps(report));return
    if mode=='negative-webhooks':
        reference={'schema_version':'hooklight.execution.v1','organization_id':str(uuid4()),'campaign_id':'preparation-nonexistent',
            'schedule_id':str(uuid4()),'schedule_version':2,'intention_id':str(uuid4()),'execution_id':str(uuid4()),
            'delivery_id':str(uuid4()),'payload_hash':'0'*64}
        results=[]
        for name,body in [('hooklight-manifest-live',reference),('hooklight-local-generate',{'campaign_id':'preparation-nonexistent'})]:
            request=Request('http://n8n:5678/webhook/'+name,data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
            try:
                with urlopen(request,timeout=15) as response:code=response.status
            except HTTPError as exc:code=exc.code
            assert code in {401,403,422,500},(name,code)
            results.append({'webhook':name,'unsigned_request_rejected':code})
        (directory/'negative-webhook-http.json').write_text(json.dumps(results,indent=2));print(json.dumps(results));return
    if mode=='postflight':
        expected=json.loads((directory/'domain-baseline.json').read_text())
        current=snapshot()
        assert current['tables']==expected['tables'],[t for t in expected['tables'] if current['tables'][t]!=expected['tables'][t]]
        assert current['runtime']['HOOKLIGHT_MODE']=='local_live_test'
        assert current['runtime']['HOOKLIGHT_EMAIL_TRANSPORT']=='mailgun'
        assert current['runtime']['HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED']=='false'
        assert current['runtime']['HOOKLIGHT_LIVE_TEST_SEND_ENABLED']=='true'
        assert not current['pending_real']
        from app.live_test import verify_public_tracking_origin
        verify_public_tracking_origin()
        from app.campaign_execution import configuration
        config=configuration()
        report={'result':'PASS','domain_tables_preserved':len(expected['tables']),'real_sends':0,'new_approvals_selections_schedules_activations':0,
            'runtime':current['runtime'],'authorized_count':len(current['authorized']),'public_signed_origin':'PASS','transport_configuration':config}
        (directory/'prepared-evidence.json').write_text(json.dumps(report,indent=2));print(json.dumps(report));return
    raise ValueError('Unknown diagnostic mode')


if __name__=='__main__':main()
