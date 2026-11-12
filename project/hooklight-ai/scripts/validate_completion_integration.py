"""Fresh-database LOCAL verification. Creates and drops only its UUID-named QA DB.

Run inside the LOCAL API container with /tmp/hooklight-completion-sql containing
the repository SQL directory. No real email, external provider or user data.
"""
import json
import os
import sys
from pathlib import Path
from uuid import uuid4
from datetime import date, timedelta

sys.path.insert(0, '/app')
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from fastapi.testclient import TestClient
from app.main import app
from app.auth import issue_access_token
from app.auth_repository import Membership
from app.passwords import hash_password
from app.verify_repository import visitor_hash
from app.academy_service import LESSONS


def main():
    source = os.environ['HOOKLIGHT_DATABASE_URL']
    config = conninfo_to_dict(source)
    name = 'hooklight_qa_completion_' + uuid4().hex[:12]
    admin = make_conninfo(**{**config, 'dbname':'postgres'})
    target = make_conninfo(**{**config, 'dbname':name})
    created = False
    try:
        with psycopg.connect(admin,autocommit=True) as conn:
            conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
            created = True
        os.environ['HOOKLIGHT_DATABASE_URL'] = target
        os.environ['HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED'] = 'false'
        with psycopg.connect(target) as conn:
            root=Path('/tmp/hooklight-completion-sql')
            assert len(list((root/'schema').glob('*.sql'))) >= 30
            for kind in ('schema','views'):
                for path in sorted((root/kind).glob('*.sql')):
                    conn.execute(path.read_text(encoding='utf-8'))
        print('fresh_schema_and_views=ok',flush=True)
        a,b,partner = str(uuid4()),str(uuid4()),str(uuid4())
        accounts={}
        with psycopg.connect(target) as conn:
            for org,title in ((a,'QA Alpha'),(b,'QA Beta'),(partner,'QA Partner')):
                conn.execute("INSERT INTO organizations(id,name,industry) VALUES (%s,%s,'QA')",(org,title))
            for key,org,role in [('manager',a,'campaign_manager'),('member',a,'member'),('foreign',b,'analyst'),('platform',partner,'platform_admin'),('partner',partner,'partner_admin')]:
                uid=str(uuid4()); email=key+'@example.com'
                conn.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name,local_password_hash) VALUES (%s,'hooklight-local',%s,%s,%s)",(uid,email,key,hash_password('Temporary-QA-only-2026!')))
                conn.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES (%s,%s,%s,%s)',(str(uuid4()),uid,org,role))
                accounts[key]=Membership(uid,email,org,'QA',role,False)
            conn.execute("INSERT INTO campaigns(id,name,organization_id,status,is_active) VALUES ('qa-alpha','QA',%s,'draft',false)",(a,))
            conn.execute("INSERT INTO participants(id,email,organization_id,consent) VALUES (%s,'person@example.com',%s,true)",(str(uuid4()),a))
        api=TestClient(app)
        def call(method,path,body=None,who=None,headers=None,expected=200):
            h=dict(headers or {})
            if who:h['Authorization']='Bearer '+issue_access_token(accounts[who],lifetime=300)
            response=api.request(method,path,json=body,headers=h)
            assert response.status_code==expected,(method,path,response.status_code,response.text[:400])
            return response.json()
        with psycopg.connect(target) as conn:
            conn.execute('SET LOCAL ROLE hooklight_rls_runtime')
            conn.execute("SELECT set_config('hooklight.organization_id',%s,true)",(b,))
            for relation in ('campaigns','participants','events','campaign_metrics','campaign_unique_metrics','event_facts','human_risk_score','recipient_metrics'):
                assert conn.execute(sql.SQL('SELECT COUNT(*) FROM {}').format(sql.Identifier(relation))).fetchone()[0]==0,relation
            assert not conn.execute("UPDATE campaigns SET name='forbidden' WHERE id='qa-alpha' RETURNING id").fetchone()
        print('tenant_reads_views_and_cross_update=blocked',flush=True)
        call('GET','/v1/operator/campaigns/qa-alpha/monitoring',who='foreign',expected=404)
        login=call('POST','/v1/auth/local-login',{'email':'member@example.com','password':'Temporary-QA-only-2026!'})
        assert login['user']['role']=='member'
        with psycopg.connect(target) as conn:
            conn.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES (%s,%s,%s,%s)',
                         (str(uuid4()),accounts['member'].user_id,b,'member'))
        multi=call('POST','/v1/auth/local-login',{'email':'member@example.com','password':'Temporary-QA-only-2026!'})
        assert multi['user']['organization_id']==a
        guard={'enabled':True,'confirmation':'HABILITAR','reason':'Permiso explícito de QA para correo seleccionado.'}
        call('POST','/v1/operator/guard/authorization',guard,who='member',expected=403)
        call('POST','/v1/operator/guard/authorization',guard,who='manager')
        message={'sender':'soporte@example.com','subject':'Urgente verifique su cuenta','body':'Actúe ahora para evitar bloqueo','links':['http://example.com/verify'],'attachments':['factura.exe']}
        call('POST','/v1/emails/analyze',message,who='member')
        with psycopg.connect(target) as conn:
            assert conn.execute('SELECT sender IS NULL AND subject IS NULL AND length(body_hash)=64 FROM email_ai_analyses').fetchone()[0]
            stored=conn.execute('SELECT reasons FROM email_ai_analyses').fetchone()[0]
            assert stored and all(set(reason)=={'code','weight'} for reason in stored)
            assert 'example.com' not in json.dumps(stored)
            conn.execute("UPDATE campaigns SET status='running',is_active=true,activation_status='authorized',activation_approved_at=NOW(),activation_approved_by=%s WHERE id='qa-alpha'",(accounts["platform"].user_id,))
        call('POST','/v1/emails/analyze',message,who='member',expected=409)
        call('POST','/v1/operator/guard/authorization',guard,who='manager',expected=409)
        with psycopg.connect(target) as conn:conn.execute("UPDATE campaigns SET status='completed',is_active=false WHERE id='qa-alpha'")
        print('guard_local_member_login_authorization_active_campaign_privacy=ok',flush=True)
        visitor=uuid4();vh={'X-Hooklight-Verify-Visitor':str(visitor)}
        consultation={'consultation_type':'message','content':'Urgente: abra http://example.com/verify para verificar su cuenta','voluntary_submission':True}
        call('POST','/v1/verify/consultations',consultation,headers=vh)
        call('POST','/v1/verify/consultations',consultation,headers=vh,expected=429)
        plan={'visitor_id':str(visitor),'action':'activate_plus','confirmation':'ACTIVAR_PLUS','commercial_reference':'QA-SIN-COBRO'}
        first=call('POST','/v1/operator/verify/plan',plan,who='platform')
        second=call('POST','/v1/operator/verify/plan',plan,who='platform')
        assert second['quota']['plus_expires_at']>first['quota']['plus_expires_at']
        call('POST','/v1/verify/consultations',consultation,headers=vh)
        with psycopg.connect(target) as conn:conn.execute("UPDATE verify_accounts SET plus_expires_at=NOW()-INTERVAL '1 second' WHERE visitor_hash=%s",(visitor_hash(visitor),))
        assert call('GET','/v1/verify/quota',headers=vh)['plan']=='free'
        ah={'X-Hooklight-Academy-Learner':str(visitor)}
        path=call('GET','/v1/academy/path',headers=ah)
        assert path['recommendations']
        for lesson in LESSONS:
            exercise=lesson['exercise']
            call('POST',f"/v1/academy/lessons/{lesson['slug']}/attempts",{'exercise_id':exercise['id'],'answer':exercise['answer']},headers=ah)
        assert call('GET','/v1/academy/path',headers=ah)['completed_lessons']==len(LESSONS)
        assert call('GET','/v1/academy/path',headers={'X-Hooklight-Academy-Learner':str(uuid4())})['completed_lessons']==0
        print('verify_quota_plus_renewal_expiry_academy_recommendation_persistence=ok',flush=True)
        customer=call('POST','/v1/partner/organizations',{'legal_name':'Cliente QA','industry':'Servicios','size_band':'small','contact_name':'Responsable QA','contact_email':'contact@example.com'},who='partner',expected=201)
        cid=customer['id']
        call('PUT',f'/v1/partner/organizations/{cid}/products',{'product_code':'guard','status':'active'},who='partner',expected=409)
        call('POST',f'/v1/partner/organizations/{cid}/link',{'organization_id':a,'confirmation':'VINCULAR'},who='platform')
        call('POST',f'/v1/partner/organizations/{cid}/authorizations',{'product_code':'guard','authority_name':'Responsable QA','authority_role':'Titular','authority_email':'contact@example.com','authorized_scope':'Correo elegido por la persona','status':'approved','valid_from':date.today().isoformat(),'valid_until':(date.today()+timedelta(days=10)).isoformat()},who='partner',expected=201)
        call('PUT',f'/v1/partner/organizations/{cid}/products',{'product_code':'guard','status':'active'},who='partner')
        team={'email':'new-partner@example.com','display_name':'QA Temporal','role':'partner_analyst','status':'active'}
        call('PUT','/v1/partner/team',team,who='partner',expected=409)
        call('PUT','/v1/partner/team',{**team,'initial_password':'Temporary-QA-only-2026!'},who='partner')
        logged=call('POST','/v1/auth/local-login',{'email':team['email'],'password':'Temporary-QA-only-2026!'})
        token=logged['access_token']
        call('PUT','/v1/partner/team',{**team,'status':'suspended'},who='partner')
        call('GET','/v1/partner/overview',headers={'Authorization':'Bearer '+token},expected=401)
        print('partner_link_valid_authorization_local_team_and_immediate_revocation=ok',flush=True)
        platform_token = issue_access_token(accounts['platform'], lifetime=300)
        protected = {'email': accounts['platform'].email, 'display_name': 'QA platform',
                     'role': 'partner_analyst', 'status': 'suspended'}
        call('PUT', '/v1/partner/team', protected, who='partner', expected=403)
        with psycopg.connect(target) as conn:
            assert conn.execute('SELECT role,is_active FROM organization_memberships WHERE user_id=%s AND organization_id=%s',
                                (accounts['platform'].user_id, partner)).fetchone() == ('platform_admin', True)
            assert conn.execute('SELECT count(*) FROM partner_team_members WHERE email=%s',
                                (accounts['platform'].email,)).fetchone()[0] == 0
            for role in ('campaign_manager', 'approver', 'analyst', 'member'):
                uid = str(uuid4()); email = role + '-protected@example.com'
                conn.execute("INSERT INTO app_users(id,oidc_issuer,email) VALUES (%s,'hooklight-local',%s)", (uid,email))
                conn.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES (%s,%s,%s,%s)',
                             (str(uuid4()),uid,partner,role))
        for role in ('campaign_manager', 'approver', 'analyst', 'member'):
            call('PUT', '/v1/partner/team', {**protected,'email':role+'-protected@example.com'}, who='partner', expected=403)
        assert call('GET', '/v1/auth/me', headers={'Authorization':'Bearer '+platform_token})['role'] == 'platform_admin'
        call('PUT', '/v1/partner/team', {**team,'role':'partner_manager'}, who='platform')
        assert call('POST','/v1/auth/local-login',{'email':team['email'],'password':'Temporary-QA-only-2026!'})['user']['role'] == 'partner_manager'
        # A Partner admin cannot acquire authority merely by changing SQL tenant context.
        try:
            with psycopg.connect(target) as conn:
                conn.execute('SET LOCAL ROLE hooklight_rls_runtime')
                conn.execute("SELECT set_config('hooklight.organization_id',%s,true)",(b,))
                conn.execute('SELECT hooklight_partner_provision_member(%s,%s,%s,%s,%s,%s,%s,%s)',
                    (accounts['partner'].user_id,uuid4(),uuid4(),'forbidden@example.com','QA','hooklight-local','partner_analyst',True))
        except psycopg.errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError('Cross-org Partner provisioning succeeded')
        with psycopg.connect(target) as conn:
            uid = str(uuid4())
            conn.execute("INSERT INTO app_users(id,oidc_issuer,email) VALUES (%s,'hooklight-local','foreign-partner@example.com')",(uid,))
            conn.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES (%s,%s,%s,'partner_admin')",(uuid4(),uid,b))
            accounts['foreign_partner']=Membership(uid,'foreign-partner@example.com',b,'QA Beta','partner_admin',False)
        call('PATCH',f'/v1/partner/organizations/{cid}/onboarding',{'status':'suspended'},who='foreign_partner',expected=404)
        print('partner_protected_roles_403_rollback_platform_token_and_cross_org=ok',flush=True)
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=source
        if created:
            assert name.startswith('hooklight_qa_completion_') and name != config['dbname']
            with psycopg.connect(admin,autocommit=True) as conn:
                conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
            print('exclusive_fresh_database_cleanup=ok',flush=True)


if __name__=='__main__': main()
