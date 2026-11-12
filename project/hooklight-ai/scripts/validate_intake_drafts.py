"""Disposable PostgreSQL + real LOCAL SMTP; never submit to the current application DB."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from email import policy
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import http.cookiejar
import socket
import sys
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request,urlopen,build_opener,HTTPCookieProcessor
from uuid import uuid4
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict,make_conninfo


class Client:
    def __init__(self,base):
        self.base=base;self.opener=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def request(self,method,path,**kwargs):
        from types import SimpleNamespace
        headers={'Content-Type':'application/json',**kwargs.get('headers',{})}
        data=json.dumps(kwargs['json']).encode() if 'json' in kwargs else None
        request=Request(self.base+path,data=data,method=method,headers=headers)
        try:response=self.opener.open(request,timeout=15)
        except HTTPError as exc:response=exc
        with response:
            text=response.read().decode()
            return SimpleNamespace(status_code=response.status,headers=response.headers,text=text,json=lambda:json.loads(text))
    def get(self,path,**kwargs):return self.request('GET',path,**kwargs)
    def post(self,path,**kwargs):return self.request('POST',path,**kwargs)
    def delete(self,path,**kwargs):return self.request('DELETE',path,**kwargs)


def digest_tables(conn):
    tables=[r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")]
    return {t:conn.execute(sql.SQL("SELECT count(*),md5(COALESCE(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text)::text,'')) FROM {} t").format(sql.Identifier(t))).fetchone() for t in tables}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--schema',type=Path);parser.add_argument('--migration',type=Path,required=True)
    parser.add_argument('--output',type=Path);parser.add_argument('--apply-local',action='store_true')
    parser.add_argument('--code-root',type=Path,default=Path('/app'));args=parser.parse_args()
    assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
    source=os.environ['HOOKLIGHT_DATABASE_URL'];config=conninfo_to_dict(source)
    migration=args.migration.read_text(encoding='utf-8-sig')
    if args.apply_local:
        assert config['dbname']=='hooklight_app'
        with psycopg.connect(source) as conn:
            conn.execute("SET LOCAL lock_timeout='5s'");conn.execute('SELECT pg_advisory_xact_lock(742391)')
            before=digest_tables(conn);conn.execute(migration);conn.execute(migration)
            after=digest_tables(conn);assert all(after[t]==value for t,value in before.items())
            name='schema/057_create_intake_drafts.sql';digest=hashlib.sha256(migration.encode()).hexdigest()
            prior=conn.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
            assert prior is None or prior[0]==digest
            if not prior:conn.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,digest))
        print(json.dumps({'status':'PASS','existing_tables_preserved':len(before),'drafts_created':0}));return
    assert args.schema and args.output
    args.output.mkdir(parents=True,exist_ok=True)
    database='hooklight_qa_drafts_'+uuid4().hex[:12]
    admin=make_conninfo(**{**config,'dbname':'postgres'});target=make_conninfo(**{**config,'dbname':database})
    created=False;recipient='draft.'+uuid4().hex[:12]+'@example.org';mail_ids=[];server=None;thread=None
    try:
        with psycopg.connect(admin,autocommit=True) as conn:conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)));created=True
        with psycopg.connect(target) as conn:
            schema='\n'.join(line for line in args.schema.read_text(encoding='utf-8-sig').splitlines() if not line.startswith(('\\restrict ','\\unrestrict ')))
            conn.execute(schema);conn.execute('SET search_path=public');conn.execute(migration);conn.execute(migration)
        os.environ['HOOKLIGHT_DATABASE_URL']=target
        sys.path.insert(0,str(args.code_root))
        from fastapi import FastAPI
        import uvicorn
        from app.intake_drafts import router,COOKIE,expire
        from app.rate_limit import _REQUESTS
        from app.institutional_requests import receive_request
        from app.models import IntakeSubmissionRequest
        from types import SimpleNamespace
        app=FastAPI();app.include_router(router)
        sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,log_level='error',access_log=False))
        thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
        for _ in range(100):
            if server.started:break
            time.sleep(.05)
        assert server.started
        base='http://127.0.0.1:'+str(port);first=Client(base);other=Client(base)
        snapshot={'version':1,'fields':{'organization_name':'Cooperativa Sintética','contact_email':recipient,
          'email_setup_type':'external_service','recipient_mode':'individual','participant_source':'xlsx'},
          'participants':[{'first_name':'Eva','email':'eva@example.org','age':'26-35'}],
          'importedParticipants':[{'first_name':'Eva','email':'eva@example.org','age':'26-35','source_row':6,'source_file':'personal.xlsx'}],
          'mailboxes':[{'label':'Soporte','email':'soporte@example.org','estimated_users':3}],
          'domains':['example.org'],'customSystems':['Portal sintético'],'selectedBrands':['Moodle']}
        body={'organization':'Cooperativa Sintética','email':recipient,'snapshot':snapshot}
        assert first.get('/intake/drafts').json()=={'exists':False}
        saved=first.post('/intake/drafts',json=body);assert saved.status_code==200,saved.text
        saved_body=saved.json();assert saved_body['email_state']=='sent',saved_body
        assert 'HttpOnly' in saved.headers['set-cookie'] and 'SameSite=strict' in saved.headers['set-cookie']
        assert first.get('/intake/drafts').json()['exists']
        assert 'snapshot' not in first.get('/intake/drafts').json()
        assert other.get('/intake/drafts?load=true').json()=={'exists':False}
        assert other.post('/intake/drafts',json=body).status_code==409
        code=saved_body['resume_code']
        # Explicit signed-token reads are isolated from unrelated browser cookies.
        header={'X-Hooklight-Draft-Code':code}
        metadata=other.get('/intake/drafts',headers=header).json()
        assert metadata['exists'] and 'snapshot' not in metadata
        referenced=other.get('/intake/drafts?load=true',headers=header).json()['snapshot']
        assert all(referenced[key]==value for key,value in snapshot.items())
        assert first.get('/intake/drafts?load=true',headers={'X-Hooklight-Draft-Code':str(uuid4())}).json()=={'exists':False}
        assert first.get('/intake/drafts?load=true',headers={'X-Hooklight-Draft-Code':code[:-1]+('A' if code[-1]!='A' else 'B')}).json()=={'exists':False}
        assert other.post('/intake/drafts/resume',json={'code':code[:-1]+('A' if code[-1]!='A' else 'B')}).status_code==404
        # The same private link grants access in a browser with no local or session storage.
        assert other.post('/intake/drafts/resume',json={'code':code}).status_code==200
        loaded=other.get('/intake/drafts?load=true').json();assert loaded['snapshot']['importedParticipants']==snapshot['importedParticipants']
        assert loaded['snapshot']['mailboxes']==snapshot['mailboxes'] and loaded['snapshot']['customSystems']==snapshot['customSystems']
        assert first.post('/intake/drafts',json={**body,'expected_version':1}).json()['version']==2
        assert other.post('/intake/drafts',json={**body,'expected_version':1}).status_code==409
        assert other.post('/intake/drafts',json={**body,'expected_version':2}).json()['version']==3
        with ThreadPoolExecutor(max_workers=2) as pool:
            concurrent=list(pool.map(lambda client:client.post('/intake/drafts',json={**body,'expected_version':3}).status_code,[first,other]))
        assert sorted(concurrent)==[200,409],concurrent
        assert first.post('/intake/drafts',json=body,headers={'Origin':'https://evil.example.org'}).status_code==403
        # A guessed identity cannot reveal a roster or overwrite it, and resend is generic.
        stranger=Client(base)
        existing=stranger.post('/intake/drafts/recover',json={'organization':body['organization'],'email':recipient}).json()
        missing=stranger.post('/intake/drafts/recover',json={'organization':'Unknown','email':'unknown@example.org'}).json()
        assert existing==missing
        with psycopg.connect(target) as conn:
            flags=conn.execute("SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname IN ('intake_drafts','intake_draft_keys')").fetchall()
            assert len(flags)==2 and all(a and b for _,a,b in flags)
            conn.execute('SET LOCAL ROLE hooklight_rls_runtime')
            assert not conn.execute("SELECT has_table_privilege(current_user,'intake_drafts','SELECT')").fetchone()[0]
        with urlopen('http://mailpit:8025/api/v1/messages',timeout=10) as response:messages=json.load(response)['messages']
        captures=[m for m in messages if any(to.get('Address','').lower()==recipient for to in m.get('To',[]))]
        assert len(captures)==1,captures
        mail_ids=[m['ID'] for m in captures]
        with urlopen('http://mailpit:8025/api/v1/message/'+mail_ids[0]+'/raw',timeout=10) as response:raw=response.read()
        message=BytesParser(policy=policy.default).parsebytes(raw)
        assert code in message.get_content() and 'eva@example.org' not in message.get_content()
        # Never persist a live code into the test evidence file.
        args.output.joinpath('mail-structure.txt').write_text(message.get_content().replace(code,'[PRIVATE CODE REDACTED]'),encoding='utf-8')
        # A rejected institutional submission must preserve the draft.
        bad=SimpleNamespace(accepts_no_real_credentials=False,accepts_educational_use=True,accepts_aggregate_reporting=True,accepts_data_minimization=True)
        try:receive_request(bad,uuid4());raise AssertionError('Missing consent accepted')
        except Exception as exc:assert getattr(exc,'status_code',None)==422
        assert first.get('/intake/drafts').json()['exists']
        # Exercise the real acceptance transaction with complete, synthetic data.
        from datetime import datetime,timedelta
        from zoneinfo import ZoneInfo
        start=(datetime.now(ZoneInfo('America/Argentina/Buenos_Aires')).date()+timedelta(days=3)).isoformat()
        payload=IntakeSubmissionRequest.model_validate({'organization_name':body['organization'],'organization_sector':'Educación',
          'organization_country':'Argentina','organization_province':'Mendoza','organization_department':'Capital',
          'contact_name':'Ana Ejemplo','contact_email':recipient,'contact_role':'Directora','email_setup_type':'external_service',
          'recipient_mode':'individual','organization_domains':[],'participants':[{'first_name':'Eva','last_name':'Ejemplo','email':'eva@example.org','area':'Soporte','role':'Analista','age':'26-35'}],
          'shared_mailboxes':[],'systems':[{'name':'Portal sintético','sector':'Educación','visibility':'custom_internal','declared_usage':'internal'}],
          'allowed_start_date':start,'allowed_end_date':start,'authorization_confirmed':True,
          'detailed_information_opened':True,'information_acknowledged':True,
          'accepts_no_real_credentials':True,'accepts_educational_use':True,'accepts_aggregate_reporting':True,'accepts_data_minimization':True})
        key=uuid4();accepted=receive_request(payload,key);assert accepted['replayed'] is False
        assert first.get('/intake/drafts').json()=={'exists':False}
        assert other.post('/intake/drafts/resume',json={'code':code}).status_code==404
        # Replaying a previous receipt must not delete a newer draft.
        _REQUESTS.clear();created_again=first.post('/intake/drafts',json=body);assert created_again.status_code==200
        assert receive_request(payload,key)['replayed'] is True
        assert first.get('/intake/drafts').json()['exists']
        # Expiry hard-deletes all recipient data and invalidates access, including after worker restart.
        with psycopg.connect(target) as conn:conn.execute("UPDATE intake_drafts SET expires_at=now()-interval '1 second'")
        expire()
        assert first.get('/intake/drafts?load=true').json()=={'exists':False}
        with psycopg.connect(target) as conn:assert conn.execute('SELECT count(*) FROM intake_drafts').fetchone()[0]==0
        assert first.post('/intake/drafts',json=body).status_code==200
        assert first.delete('/intake/drafts').json()['deleted'] is True
        assert first.get('/intake/drafts').json()=={'exists':False}
        # An error after durable saving must still return the cookie and code.
        import app.intake_drafts as drafts_module
        real_delivery=drafts_module.deliver_code
        def broken_delivery(_):raise RuntimeError('synthetic notification failure')
        drafts_module.deliver_code=broken_delivery
        try:
            _REQUESTS.clear()
            failed_mail=first.post('/intake/drafts',json=body)
            assert failed_mail.status_code==200 and failed_mail.json()['email_state']=='uncertain'
            assert failed_mail.json()['resume_code'] and first.get('/intake/drafts').json()['exists']
        finally:drafts_module.deliver_code=real_delivery
        assert first.delete('/intake/drafts').status_code==200
        checks={'status':'PASS','disposable_database':True,'actual_smtp_capture':True,'cross_browser_resume':True,
          'metadata_only_until_resume':True,'no_identity_only_read_or_overwrite':True,'optimistic_concurrency':True,
          'private_rls':True,'no_roster_in_email':True,'rejection_preserves_draft':True,
          'acceptance_deletes_atomically':True,'replay_preserves_new_draft':True,'expiry_hard_delete':True,'discard_hard_delete':True,
          'parallel_updates_no_lost_change':True,'notification_failure_keeps_save_and_code':True,
          'explicit_token_metadata_without_snapshot':True,'explicit_token_load_without_cookie':True,'forged_reference_no_cookie_fallback':True}
        args.output.joinpath('checks.json').write_text(json.dumps(checks,indent=2),encoding='utf-8');print(json.dumps(checks))
    finally:
        if server:server.should_exit=True
        if thread:thread.join(timeout=10)
        with urlopen('http://mailpit:8025/api/v1/messages',timeout=10) as response:messages=json.load(response)['messages']
        mail_ids.extend(m['ID'] for m in messages if any(to.get('Address','').lower()==recipient for to in m.get('To',[])))
        for identity in set(mail_ids):
            request=Request('http://mailpit:8025/api/v1/messages',data=json.dumps({'IDs':[identity]}).encode(),headers={'Content-Type':'application/json'},method='DELETE')
            with urlopen(request,timeout=10):pass
        if created:
            with psycopg.connect(admin,autocommit=True) as conn:
                conn.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()',(database,))
                conn.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(database)))


if __name__=='__main__':main()
