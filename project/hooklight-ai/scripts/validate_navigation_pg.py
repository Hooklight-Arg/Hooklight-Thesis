"""B13 auto entrance + unchanged B10/B11/B12 on a disposable PostgreSQL DB."""
import sys
import os
from unittest.mock import patch
import psycopg
import validate_campaign_metrics as fixture
import validate_campaign_metrics_checks as metrics
import validate_canonical_reads as canonical

previous=metrics.run_b11
def run(ctx):
    previous(ctx)
    with patch('urllib.request.urlopen',side_effect=AssertionError('no external calls')):
        canonical.run_b12(ctx)
    from app.passwords import hash_password
    from app.rate_limit import _REQUESTS
    client=ctx['client']; password='Synthetic-local-password-B13'
    with psycopg.connect(ctx['target']) as c:
        for role in ['platform_admin','campaign_manager','approver','analyst']:
            c.execute('UPDATE app_users SET local_password_hash=%s WHERE id=%s',(hash_password(password),ctx['users'][role]))
    for role in ['platform_admin','campaign_manager','approver','analyst']:
        _REQUESTS.clear()
        response=client.post('/v1/auth/local-login',json={'email':role+'@example.com','password':password,'context':'auto'})
        assert response.status_code==200,response.text
        result=response.json();user=result['user']
        assert user['role']==role
        assert (user['organization_id'] is None)==(role=='platform_admin')
        header={'Authorization':'Bearer '+result['access_token']}
        assert client.get('/v1/auth/me',headers=header).json()['organization_id']==user['organization_id']
        if role!='platform_admin':assert client.post('/v1/auth/context/global',headers=header).status_code==403
        ctx['checks'].append('B13_real_auto_login_'+role+'_scope_preserved')
    from app.auth import issue_access_token, verify_access_token
    from app.auth_repository import Membership
    technical=issue_access_token(Membership(str(ctx['users']['platform_admin']),'platform_admin@example.com',str(ctx['org_a']),'Synthetic','platform_admin',False),token_kind='technical')
    with patch.dict(os.environ,{'HOOKLIGHT_TECHNICAL_TOKEN_ENABLED':'true'}):
        switched=client.post('/v1/auth/organization',headers={'Authorization':'Bearer '+technical},json={'organization_id':str(ctx['org_b'])})
        assert switched.status_code==200,switched.text
        token=switched.json()['access_token']
        assert verify_access_token(token).token_kind=='technical'
        assert client.post('/v1/auth/context/global',headers={'Authorization':'Bearer '+token}).status_code==403
    ctx['checks'].append('B13_technical_org_switch_never_acquires_GLOBAL')

metrics.run_b11=run
if __name__=='__main__':fixture.main()
