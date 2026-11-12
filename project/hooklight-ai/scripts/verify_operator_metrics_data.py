"""Run inside LOCAL API: actual data parity, current authority, no writes."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import os
import re
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, '/app')
from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.campaign_metrics import load_metrics
from app.canonical_reads import read_cursor
from app.final_report import load_campaign_final_report, client_report_summary, FinalReportError
from app.operator_metrics import load_dashboard
from app.operator_repository import OperatorRepositoryError


def normalized(sql, start, end, **values):
    sql = sql.replace('$__timeFrom()', "'"+start.isoformat()+"'").replace('$__timeTo()', "'"+end.isoformat()+"'")
    return re.sub(r'\$\{(\w+):sqlstring\}', lambda m: "'"+str(values.get(m[1], '__all')).replace("'", "''")+"'", sql)


def counts(document):
    return tuple(int(document.get(k) or 0) for k in ('sent', 'opened', 'clicked'))


def main():
    assert os.environ['HOOKLIGHT_ENVIRONMENT'] == 'local'
    payload = json.load(sys.stdin)
    as_of = datetime.fromisoformat(payload['as_of'])
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as conn:
        conn.read_only = True
        user = conn.execute("""SELECT u.id::text,u.email FROM app_users u JOIN organization_memberships m
            ON m.user_id=u.id WHERE u.is_active AND m.is_active AND m.role='platform_admin' LIMIT 1""").fetchone()
        assert user, 'No active real platform administrator'
        memberships = conn.execute('''SELECT u.id::text,u.email,m.organization_id::text,o.name,m.role
            FROM app_users u JOIN organization_memberships m ON m.user_id=u.id
            JOIN organizations o ON o.id=m.organization_id WHERE u.is_active AND m.is_active
            AND m.role IN ('analyst','campaign_manager','approver')''').fetchall()
    actor = AuthPrincipal(user['id'], user['email'], None, None, 'platform_admin', False)
    evidence = {'periods': [], 'canonical_campaigns': [], 'reports': [], 'rls': [], 'pending': []}
    documents = {}
    for period in ('90', 'full'):
        start = as_of-timedelta(days=90) if period == '90' else datetime(1970,1,1,tzinfo=timezone.utc)
        doc = load_dashboard(actor, scope='global', period=period, start=start, end=as_of, details=True)
        documents[period] = doc
        def private_keys(value):
            if isinstance(value,dict):
                assert not set(value).intersection({'recipient_key','participant_id','user_id','email','ip','user_agent'})
                for item in value.values():private_keys(item)
            elif isinstance(value,list):
                for item in value:private_keys(item)
        private_keys(doc)
        gf = payload['grafana'][period]
        by_name = {}
        for row in gf['history']:
            key = (row['Organización'], row['Campaña'])
            old = by_name.setdefault(key, [0,0,0])
            for i, k in enumerate(('Con envío', 'Con apertura', 'Con clic')):
                old[i] += int(row[k] or 0)
        api_by_name = {}
        for c in doc['campaigns']:
            old = api_by_name.setdefault((c['organization_name'],c['name']),[0,0,0])
            for i, value in enumerate(counts(c)):
                old[i] += value
        for key, values in api_by_name.items():
            assert values == by_name.get(key), (period,key,values,by_name.get(key))
        funnel = tuple(sum(int(v or 0) for k,v in r.items() if k!='Etapa') for r in gf['funnel'])
        assert counts(doc['totals']) == funnel, (period, counts(doc['totals']), funnel)
        assert counts(doc['totals']) == tuple(sum(c[k] for c in doc['campaigns']) for k in ('sent','opened','clicked'))
        evidence['periods'].append({'period':period,'totals':doc['totals'], 'grafana_funnel':funnel,
                                    'campaign_rows':len(doc['campaigns']), 'grafana_http_match':True})
    for c in documents['full']['campaigns']:
        tenant = replace(actor, organization_id=c['organization_id'], organization_name=c['organization_name'])
        with read_cursor(tenant, 'organization') as cur:
            canonical = load_metrics(cur, tenant, c['id'])
        canonical_rates = {r['metric']:r for r in canonical['total']['rates']
                           if r['population']=='accepted' and r['unit']=='unique_recipients'}
        if canonical_rates:
            opened, clicked = canonical_rates['opened_unique'], canonical_rates['clicked_unique']
            assert counts(c) == (opened['denominator'],opened['numerator'],clicked['numerator']), c['name']
            assert (c['open_percent'],c['click_percent']) == (opened['percent'],clicked['percent']), c['name']
        else:
            assert c['click_percent'] is None
        evidence['canonical_campaigns'].append({'campaign':c['name'],'organization':c['organization_name'],
            'counts':counts(c),'click_percent':c['click_percent'],'match':True})
        if c['status']=='completed':
            try:
                report = load_campaign_final_report(c['id'], tenant)
                summary = client_report_summary(report)
            except FinalReportError as exc:
                evidence['pending'].append({'campaign':c['name'],'report':str(exc),
                    'cause_type':type(exc.__cause__).__name__, 'cause':str(exc.__cause__)[:500]})
                continue
            # A final report uses its full effective results period.
            assert (summary.get('recipients',0),summary.get('opened',0),summary.get('clicked',0)) == counts(c), (c['name'],summary)
            assert (summary.get('open_percent'),summary.get('click_percent')) == (c['open_percent'],c['click_percent'])
            evidence['reports'].append({'campaign':c['name'],'organization':c['organization_name'],
                'counts':counts(c),'open_percent':c['open_percent'],'click_percent':c['click_percent'],'match':True})
            if c['name']=='Ensayo validado ficticio Mailpit':
                from pathlib import Path
                from app.final_report import build_campaign_final_report_pdf
                pdf=build_campaign_final_report_pdf(report)
                assert pdf.startswith(b'%PDF-')
                Path('/tmp/hooklight-metrics-faro-review.pdf').write_bytes(pdf)
                evidence['report_pdf_generated']=True
    # Validate site results against actual served Grafana organization dashboard SQL.
    for org in documents['full']['organizations']:
        if not org['sent']:
            continue
        selected = load_dashboard(actor, scope='global', organization_id=org['id'], period='full', end=as_of)
        tenant = replace(actor, organization_id=org['id'], organization_name=org['name'])
        with read_cursor(tenant, 'organization') as cur:
            sql = normalized(payload['site_sql'], datetime(1970,1,1,tzinfo=timezone.utc), as_of, organization=org['id'])
            cur.execute(sql)
            gf_sites=cur.fetchall()
        for site in selected['sites']:
            match=next((s for s in gf_sites if s['Sede']==site['name']),None)
            if match:
                assert (site['sent'],site['clicked'])==(int(match['Con envío']),int(match['Con clic'])),site
        evidence.setdefault('sites',[]).append({'organization':org['name'],'sites':len(selected['sites']),'match':True})
        # Every filter is applied before aggregation, including cross-filter combinations.
        combos = [{'recipient_type':t} for t in ('individual','shared_mailbox')]
        combos += [{'site_id':s['id']} for s in selected['sites'] if s['id']!='unassigned']
        combos += [{'area':a['value']} for a in selected['options']['area']['items']]
        combos += [{'campaign_id':c['id']} for c in selected['campaigns']]
        if selected['sites'] and selected['sites'][0]['id']!='unassigned':
            combos.append({'site_id':selected['sites'][0]['id'],'recipient_type':'individual'})
        for combo in combos:
            filtered=load_dashboard(actor,scope='global',organization_id=org['id'],period='full',end=as_of,**combo)
            assert 0<=filtered['totals']['clicked']<=filtered['totals']['opened']<=filtered['totals']['sent']
            assert filtered['totals']['sent']<=selected['totals']['sent']
            evidence.setdefault('filter_checks',[]).append({'organization':org['name'],'filter':combo,'counts':counts(filtered['totals'])})
    for member in memberships:
        principal=AuthPrincipal(member['id'],member['email'],member['organization_id'],member['name'],member['role'],False)
        scoped=load_dashboard(principal,scope='organization',period='full',end=as_of)
        assert all(c['organization_id']==member['organization_id'] for c in scoped['campaigns'])
        other=next(o['id'] for o in documents['full']['organizations'] if o['id']!=member['organization_id'])
        for kw in ({'scope':'global'},{'organization_id':other}):
            try:load_dashboard(principal,**kw)
            except OperatorRepositoryError as exc:assert exc.status_code==403
            else:raise AssertionError('RLS escaped')
        evidence['rls'].append({'role':member['role'],'scope_isolated':True})
    for invalid in [replace(actor,token_kind='technical'),replace(actor,user_id='00000000-0000-4000-8000-000000000000')]:
        try:load_dashboard(invalid,scope='global')
        except OperatorRepositoryError as exc:assert exc.status_code==403
        else:raise AssertionError('Revoked/non-human global authority admitted')
    evidence['rls'].append({'technical_and_nonexistent_actor_denied':True})
    if not memberships:
        evidence['pending'].append('No hay membresías activas de rol organizacional para verificar ese caso con identidad real; cubierto por pruebas unitarias.')
    if not any(len([s for s in documents['full']['sites'] if s['organization_id']==o['id']])>=2 for o in documents['full']['organizations']):
        evidence['pending'].append('No hay organización real con 2+ sedes. Multisede se valida con fixtures SELECT, sin inventar registros.')
    token=issue_access_token(Membership(actor.user_id,actor.email,None,None,'platform_admin',False),lifetime=120)
    request=Request('http://127.0.0.1:8010/v1/operator/metrics?'+urlencode({'scope':'global','period':'full','to':as_of.isoformat()}),headers={'Authorization':'Bearer '+token})
    with urlopen(request,timeout=60) as response:
        http=json.load(response)
    assert http['totals']==documents['full']['totals']
    evidence['http_api_match']=True
    evidence['status']='PASS_WITH_PENDING_REAL_MULTI_SITE'
    print(json.dumps({'evidence':evidence,'review':documents},default=str,ensure_ascii=False))


if __name__=='__main__':main()
