"""Run only inside the F3 clone: metrics, hashes, idempotence and exact rollback."""
import argparse
import csv
import json
import os
from dataclasses import replace, asdict
from pathlib import Path
from types import SimpleNamespace

import psycopg
from psycopg.rows import dict_row, tuple_row

from app.auth import AuthPrincipal
from app.final_report import load_campaign_final_report, build_campaign_final_report_pdf, build_campaign_final_report_html
from app.campaign_metrics import load_metrics
from app.local_tracking import render_local_delivery_html
from app.domain_contracts import Artifact, document_hash, Revision, ExecutionSelection
from app.campaign_manifest_schedule import schedule_hash
from app.campaign_validator import validate_campaign
from app.models import GeneratedCampaign
from app.educational_templates import validate_safe_email
from content_v2 import BATCH, SCENARIOS, generate
from upgrade_v2 import IDS, snapshot, structure, invariant, digest, normalized, run, target_allowed, frozen_configuration, seed_context, seed_request

ROOT=Path(os.environ.get('F3_EVIDENCE_ROOT','/evidencia'))
DB=os.environ['HOOKLIGHT_DATABASE_URL']
assert target_allowed(DB)


def dump(name,value):
    ROOT.joinpath(name).write_text(json.dumps(normalized(value),ensure_ascii=False,indent=2),encoding='utf-8')


def principal(c,organization):
    user=c.execute("SELECT id,email FROM app_users WHERE email='operador.defensa@example.com'").fetchone()
    return AuthPrincipal(user_id=str(user['id']),email=user['email'],organization_id=str(organization),
        organization_name=None,role='platform_admin',analysis_enabled=True)


def numerical_metrics(c):
    result={}
    for campaign in c.execute('SELECT * FROM campaigns WHERE id=ANY(%s) ORDER BY id',(IDS,)).fetchall():
        p=principal(c,campaign['organization_id'])
        with c.cursor(row_factory=tuple_row) as cursor:
            cursor.execute("SELECT set_config('hooklight.organization_id',%s,true)",(p.organization_id,))
            metrics=load_metrics(cursor,p,campaign['id'])
        total=metrics['total']
        # Attribution labels and email/revision dimensions intentionally change;
        # every numerical rate (including numerator/denominator) remains exact.
        total['rates']=[{k:v for k,v in rate.items() if k not in ('attribution','email_id','revision_id','period_end')} for rate in total['rates']]
        result[campaign['id']]={'total':total,'reaction_time':metrics.get('reaction_time')}
        if campaign['status']=='completed':
            report=load_campaign_final_report(campaign['id'],p)
            result[campaign['id']]['report']={k:v for k,v in asdict(report).items() if k not in
                ('generated_at','metrics','sent_emails','generation_modes')}
    return normalized(result)


def capture_before():
    with psycopg.connect(DB,row_factory=dict_row) as c:
        dump('metricas-antes.json',numerical_metrics(c))
        dump('integridad-antes.json',dict(structure=structure(c),protected=invariant(c)))
        dump('huellas-v1.json',{'version':'defense-seed-20261106-v1','campaigns':{
            campaign['id']:digest(campaign) for campaign in snapshot(c)['campaigns']}})
        state=snapshot(c)
        dump('huellas-contenido-v1.json',{cid:digest({t:[r for r in rs if r.get('campaign_id',r.get('id'))==cid]
            for t,rs in state.items()}) for cid in IDS})


def check_after():
    with psycopg.connect(DB,row_factory=dict_row) as c, frozen_configuration(c):
        after=numerical_metrics(c)
        before=json.loads((ROOT/'metricas-antes.json').read_text(encoding='utf-8'))
        dump('metricas-despues.json',after)
        assert after==before,'Numerical metrics changed'
        integrity=json.loads((ROOT/'integridad-antes.json').read_text(encoding='utf-8'))
        assert dict(structure=structure(c),protected=invariant(c))==integrity
        dump('integridad-despues.json',integrity)
        state=snapshot(c)
        old=json.loads((ROOT/'huellas-v1.json').read_text(encoding='utf-8'))['campaigns']
        old_content=json.loads((ROOT/'huellas-contenido-v1.json').read_text(encoding='utf-8'))
        changes=[]
        for campaign in state['campaigns']:
            cid=campaign['id']
            changes.append(dict(campaign_id=cid,v1=old[cid],v2=digest(campaign),
                full_scope_v1=old_content[cid],full_scope_v2=digest({t:[r for r in rs if r.get('campaign_id',r.get('id'))==cid] for t,rs in state.items()}),
                changed_campaign_fields=['difficulty'] if SCENARIOS[cid.removeprefix('defensa-')][0]!='media' else [],
                content_hash=digest([d for d in state['ai_campaign_drafts'] if d['campaign_id']==cid]),
                attribution_hash=digest({t:[r for r in rs if r.get('campaign_id')==cid] for t,rs in state.items() if t not in ('campaigns','ai_campaign_drafts')})))
        dump('huellas-v1-v2.json',{'batch':BATCH,'algorithm':'sha256-canonical-json-utf8','campaigns':changes,
            'note':'Huellas numéricas/identidades aparte; v2 incorpora contenido y atribución. Algunas filas campaigns no cambian.'})
        content_dir=ROOT/'correos';content_dir.mkdir(exist_ok=True)
        if os.environ.get('F3_RENDERER')!='chromium':
            from weasyprint import HTML
        unique=set(); validated=0
        for campaign in c.execute('SELECT * FROM campaigns WHERE id=ANY(%s) ORDER BY id',(IDS,)).fetchall():
            org=c.execute('SELECT * FROM organizations WHERE id=%s',(campaign['organization_id'],)).fetchone()
            email=c.execute('SELECT id::text AS email_id,* FROM campaign_emails WHERE campaign_id=%s',(campaign['id'],)).fetchone()
            from app.campaign_revisions import _validate_content
            context=seed_context(c,campaign,org)
            drafts=c.execute('SELECT * FROM ai_campaign_drafts WHERE campaign_id=%s ORDER BY participant_id',(campaign['id'],)).fetchall()
            people={p['id']:p for p in c.execute('SELECT * FROM participants WHERE organization_id=%s',(campaign['organization_id'],))}
            stored={r['id']:r for r in c.execute('''SELECT a.id,a.document,a.content_hash,
                r.generation_info->'artifacts'->a.id::text metadata
                FROM campaign_email_artifacts a JOIN campaign_email_revisions r ON r.id=a.revision_id
                WHERE a.campaign_id=%s AND r.generation_info->>'seed_batch'=%s''',(campaign['id'],BATCH))}
            assert drafts
            for draft in drafts:
                person=people[draft['participant_id']]
                live_request=seed_request(context,campaign,email,person)
                persisted=stored[draft['artifact_id']]
                artifact=Artifact.model_validate(persisted['document'])
                assert document_hash('artifact',artifact)==persisted['content_hash']
                assert artifact.recipient.participant_id==person['id'] and str(artifact.recipient.address)==person['email']
                content=artifact.content;metadata=persisted['metadata']
                assert content.subject==SCENARIOS[campaign['id'].removeprefix('defensa-')][2]
                assert all(draft[k]==v for k,v in content.model_dump(exclude={'public_origin'}).items())
                assert draft['risk_signals']==metadata['risk_signals'] and draft['ethical_notes']==metadata['ethical_notes']
                assert validate_safe_email(draft['html_body'])
                _validate_content(content,live_request,metadata,email['scenario'],enforce_context=True)
                validated+=1
            first=drafts[0]
            signature=(first['subject'],first['html_body'])
            assert signature not in unique
            unique.add(signature)
            # No live pixel request: PDF fetcher admits only embedded resources.
            preview=first['html_body'].replace('{{TRACKING_LINK}}','http://127.0.0.1:8010/simulacion/'+campaign['id']).replace('{{OPEN_PIXEL}}','data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==')
            (content_dir/(campaign['id']+'.html')).write_text(preview,encoding='utf-8')
            if os.environ.get('F3_RENDERER')!='chromium':
                HTML(string=preview).write_pdf(content_dir/(campaign['id']+'.pdf'))
        reports=[]
        for cid in ('defensa-clinica-baseline','defensa-clinica-mejora','defensa-retail-rebotes'):
            campaign=c.execute('SELECT organization_id FROM campaigns WHERE id=%s',(cid,)).fetchone()
            report=load_campaign_final_report(cid,principal(c,campaign['organization_id']))
            assert len(report.sent_emails)==1 and report.sent_emails[0]['signals']
            directory=ROOT/'informes';directory.mkdir(exist_ok=True)
            html=build_campaign_final_report_html(report)
            from app.client_report import report_logo, report_watermark
            from base64 import b64encode
            for uri,data in (report_logo(),report_watermark()):
                html=html.replace(uri,'data:image/png;base64,'+b64encode(data).decode())
            (directory/(cid+'.html')).write_text(html,encoding='utf-8')
            if os.environ.get('F3_RENDERER')!='chromium':
                (directory/(cid+'.pdf')).write_bytes(build_campaign_final_report_pdf(report))
            reports.append(dict(campaign_id=cid,sent_emails=report.sent_emails))
        # All nine closed campaigns must project a real immutable synthetic unit.
        for campaign in c.execute("SELECT id,organization_id FROM campaigns WHERE id=ANY(%s) AND status='completed'",(IDS,)).fetchall():
            assert len(load_campaign_final_report(campaign['id'],principal(c,campaign['organization_id'])).sent_emails)==1
        for revision in c.execute('SELECT document,content_hash FROM campaign_email_revisions WHERE generation_info->>\'seed_batch\'=%s',(BATCH,)):
            assert document_hash('revision',Revision.model_validate(revision['document']))==revision['content_hash']
        for selection in c.execute('SELECT document,content_hash FROM campaign_execution_selections WHERE campaign_id=ANY(%s)',(IDS,)):
            assert document_hash('execution_selection',ExecutionSelection.model_validate(selection['document']))==selection['content_hash']
        dump('evidencia.json',dict(validated_drafts=validated,distinct_campaigns=len(unique),closed_reports_with_email=9,
            examples=reports,metrics_identical=True,structure_identical=True,protected_rows_identical=True))
        with (ROOT/'metricas-antes-despues.csv').open('w',newline='',encoding='utf-8-sig') as stream:
            def values(item):
                total=item['total'];events=total['events'];reaction=item.get('reaction_time') or {}
                rate=next((r for r in total['rates'] if r['population']=='accepted' and r['unit']=='unique_recipients' and r['metric']=='clicked_unique'),{})
                return [total['unique_recipients'],total['delivery_count'],total['accepted_deliveries'],
                    events.get('open',{}).get('events',0),events.get('click',{}).get('events',0),
                    events.get('bounce',{}).get('events',0),rate.get('numerator'),rate.get('denominator'),rate.get('percent'),
                    reaction.get('median_open_to_click_seconds'),reaction.get('first_hour_click_percent'),
                    item.get('report',{}).get('hooklight_risk_score')]
            names=('destinatarios','intentos','aceptados','aperturas_eventos','clics_eventos','rebotes_eventos',
                'clics_unicos','base_aceptada','porcentaje_clic','mediana_segundos','primera_hora_porcentaje','indice_informe_final')
            writer=csv.writer(stream)
            writer.writerow(['campaign_id',*[n+'_'+phase for n in names for phase in ('antes','despues')],'identical','before_sha256','after_sha256'])
            for cid in IDS:
                writer.writerow([cid,*[v for pair in zip(values(before[cid]),values(after[cid])) for v in pair],
                    before[cid]==after[cid],digest(before[cid]),digest(after[cid])])


def exercise(resume=False):
    prefix=os.environ.get('F3_STATE_PREFIX','estado-reversion')
    state=str(ROOT/(prefix+'.json'))
    apply=SimpleNamespace(action='apply',state=state,install_local_approved=False)
    rollback=SimpleNamespace(action='rollback',state=state,install_local_approved=False)
    if resume:
        with psycopg.connect(DB,row_factory=dict_row) as c:
            receipt=c.execute("SELECT details FROM platform_operation_audit WHERE resource_type='defense_seed' AND resource_id=%s ORDER BY id DESC LIMIT 1",(BATCH,)).fetchone()
            assert receipt and receipt['details']['state']=='applied'
            first={k:receipt['details'][k] for k in ('status','batch','snapshot_hash')}
    else:
        first=run(apply)
    second=run(apply)
    assert first['status']=='applied' and second['status']=='already_applied'
    check_after()
    reverted=run(rollback);again=run(rollback)
    assert reverted['status']=='rolled_back' and again['status']=='already_v1'
    with psycopg.connect(DB,row_factory=dict_row) as c:
        assert numerical_metrics(c)==json.loads((ROOT/'metricas-antes.json').read_text(encoding='utf-8'))
    apply.state=str(ROOT/(prefix+'-final.json'))
    final=run(apply)
    check_after()
    dump('idempotencia-rollback.json',dict(first=first,replay=second,rollback=reverted,rollback_replay=again,final=final))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=('before','after','exercise','resume'))
    {'before':capture_before,'after':check_after,'exercise':exercise,'resume':lambda:exercise(resume=True)}[parser.parse_args().action]()
