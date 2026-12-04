"""Real report SQL against temporary tables in an explicitly disposable server."""
import json
import os
from types import SimpleNamespace
from uuid import uuid4

import pytest


@pytest.fixture
def db():
    if os.getenv('HOOKLIGHT_REPORT_TEST_POSTGRES') != '1':
        pytest.skip('Report SQL requires an explicitly disposable PostgreSQL server')
    import psycopg
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
        with conn.transaction(force_rollback=True):
            yield conn


def test_campaign_score_uses_consolidated_counts_not_rounded_area_scores(db):
    from app.final_report import _load_client_metrics
    org, other = uuid4(), uuid4()
    db.execute('''CREATE TEMP TABLE human_risk_score(organization_id uuid,campaign_id text,
        sent_users integer,open_users integer,click_users integer,difficulty text);
        CREATE TEMP TABLE anonymized_area_metrics(organization_id uuid,campaign_id text,area text,sent_users integer,click_users integer);
        CREATE TEMP TABLE anonymized_age_metrics(organization_id uuid,campaign_id text,age_band text,sent_users integer,click_users integer)''')
    for scope,n,opens,clicks in [(org,2,2,2),(org,8,6,4),(other,10,0,0)]:
        db.execute("INSERT INTO human_risk_score VALUES(%s,'campaign',%s,%s,%s,'media')",(scope,n,opens,clicks))
    db.execute("INSERT INTO anonymized_area_metrics VALUES(%s,'campaign','Ventas',2,2)",(org,))
    db.execute("INSERT INTO anonymized_age_metrics VALUES(%s,'campaign','26-35',10,6)",(org,))
    with db.cursor() as cursor:
        score,areas,ages = _load_client_metrics(cursor,SimpleNamespace(organization_id=str(org)),'campaign')
        assert score == 63  # (8/10)*25 + (6/10)*55 + 10, not an average of area scores.
        assert areas[0]['unavailable_reason']=='Sin datos · menos de 5 personas' and ages[0]['click_users']==6
        missing,areas,ages = _load_client_metrics(cursor,SimpleNamespace(organization_id=str(uuid4())),'campaign')
        assert missing is None and areas==ages==()
        db.execute('DELETE FROM human_risk_score WHERE organization_id=%s',(org,))
        db.execute("INSERT INTO human_risk_score VALUES(%s,'campaign',10,0,0,'media')",(org,))
        assert _load_client_metrics(cursor,SimpleNamespace(organization_id=str(org)),'campaign')[0]==10


def test_sent_content_query_uses_exact_executed_revision_and_redacts_before_export(db):
    from app.domain_contracts import Artifact,document_hash
    from app.campaign_manifest_schedule import schedule_hash
    from app.report_email_projection import load_sent_report_emails
    org=uuid4(); delivery,unit,draft,aid,rid,eid,pid=[uuid4() for _ in range(7)]
    artifact=Artifact(artifact_id=aid,recipient=dict(participant_id=pid,address='ana@example.org'),content=dict(
        subject='Aviso para Ana Privada',sender_name='Soporte',sender_email='soporte@portal.example',
        html_body='<p>Hola Ana Privada, verificá el aviso urgente.</p>',landing_html='<p>Educación</p>',public_origin='https://portal.example'))
    payload={'content':artifact.content.model_dump(mode='json')}
    db.execute('''CREATE TEMP TABLE campaign_delivery_attribution(organization_id uuid,campaign_id text,delivery_id uuid,
        email_id uuid,revision_number integer,revision_id uuid,status text,attribution text);
        CREATE TEMP TABLE campaign_deliveries(organization_id uuid,campaign_id text,id uuid,execution_unit_id uuid,draft_id uuid);
        CREATE TEMP TABLE campaign_execution_units(organization_id uuid,campaign_id text,id uuid,delivery_id uuid,payload jsonb,payload_hash text,state text);
        CREATE TEMP TABLE ai_campaign_drafts(organization_id uuid,campaign_id text,id uuid,artifact_id uuid);
        CREATE TEMP TABLE campaign_email_artifacts(organization_id uuid,campaign_id text,revision_id uuid,id uuid,document jsonb,content_hash text);
        CREATE TEMP TABLE campaign_email_revisions(organization_id uuid,campaign_id text,email_id uuid,id uuid,generation_info jsonb);
        CREATE TEMP TABLE participants(organization_id uuid,name text,first_name text,last_name text,email text);
        CREATE TEMP TABLE campaigns(id text,organization_id uuid,results_closed_at timestamptz,results_close_at timestamptz);
        CREATE TEMP TABLE campaign_event_attribution(organization_id uuid,campaign_id text,email_id uuid,revision_id uuid,user_id uuid,event_type text,event_at timestamptz)''')
    db.execute("INSERT INTO campaigns VALUES('campaign',%s,now(),now())",(org,))
    db.execute("INSERT INTO campaign_delivery_attribution VALUES(%s,'campaign',%s,%s,2,%s,'sent','explicit')",(org,delivery,eid,rid))
    db.execute("INSERT INTO campaign_deliveries VALUES(%s,'campaign',%s,%s,%s)",(org,delivery,unit,draft))
    db.execute("INSERT INTO campaign_execution_units VALUES(%s,'campaign',%s,%s,%s::jsonb,%s,'sent')",(org,unit,delivery,json.dumps(payload),schedule_hash('execution_payload',payload)))
    db.execute("INSERT INTO ai_campaign_drafts VALUES(%s,'campaign',%s,%s)",(org,draft,aid))
    db.execute("INSERT INTO campaign_email_artifacts VALUES(%s,'campaign',%s,%s,%s::jsonb,%s)",(org,rid,aid,artifact.model_dump_json(),document_hash('artifact',artifact)))
    info={'artifacts':{str(aid):{'signal_codes':['urgent_language']}}}
    db.execute("INSERT INTO campaign_email_revisions VALUES(%s,'campaign',%s,%s,%s::jsonb)",(org,eid,rid,json.dumps(info)))
    db.execute("INSERT INTO participants VALUES(%s,'Ana Privada','Ana','Privada','ana@example.org')",(org,))
    with db.cursor() as cursor:
        actor=SimpleNamespace(organization_id=str(org))
        result=load_sent_report_emails(cursor,actor,'campaign')
        assert len(result)==1 and result[0]['label']=='Ejemplo del correo enviado' and result[0]['subject_mark']
        exported=json.dumps(result,ensure_ascii=False)
        assert 'Ana' not in exported and 'Privada' not in exported and 'ana@example.org' not in exported
        assert load_sent_report_emails(cursor,SimpleNamespace(organization_id=str(uuid4())),'campaign')==()
        # A second valid executed variant has more unique clicks. Repeated clicks
        # and events after the close must not change which example is selected.
        delivery2,unit2,draft2,aid2,rid2,eid2=[uuid4() for _ in range(6)]
        artifact2=artifact.model_copy(update={'artifact_id':aid2})
        payload2={'content':artifact2.content.model_dump(mode='json')}
        db.execute("INSERT INTO campaign_delivery_attribution VALUES(%s,'campaign',%s,%s,3,%s,'sent','explicit')",(org,delivery2,eid2,rid2))
        db.execute("INSERT INTO campaign_deliveries VALUES(%s,'campaign',%s,%s,%s)",(org,delivery2,unit2,draft2))
        db.execute("INSERT INTO campaign_execution_units VALUES(%s,'campaign',%s,%s,%s::jsonb,%s,'sent')",(org,unit2,delivery2,json.dumps(payload2),schedule_hash('execution_payload',payload2)))
        db.execute("INSERT INTO ai_campaign_drafts VALUES(%s,'campaign',%s,%s)",(org,draft2,aid2))
        db.execute("INSERT INTO campaign_email_artifacts VALUES(%s,'campaign',%s,%s,%s::jsonb,%s)",(org,rid2,aid2,artifact2.model_dump_json(),document_hash('artifact',artifact2)))
        db.execute("INSERT INTO campaign_email_revisions VALUES(%s,'campaign',%s,%s,%s::jsonb)",(org,eid2,rid2,'{}'))
        for _ in range(3):
            person=uuid4()
            db.execute("INSERT INTO campaign_event_attribution VALUES(%s,'campaign',%s,%s,%s,'click',now())",(org,eid2,rid2,person))
            db.execute("INSERT INTO campaign_event_attribution VALUES(%s,'campaign',%s,%s,%s,'click',now())",(org,eid2,rid2,person))
        for _ in range(5):
            db.execute("INSERT INTO campaign_event_attribution VALUES(%s,'campaign',%s,%s,%s,'click',now()+interval '1 day')",(org,eid,rid,uuid4()))
        selected=load_sent_report_emails(cursor,actor,'campaign')
        assert len(selected)==1 and selected[0]['variant_count']==2 and selected[0]['click_users']==3
        db.execute('UPDATE campaign_email_artifacts SET content_hash=%s WHERE id=%s',('0'*64,aid2))
        assert load_sent_report_emails(cursor,actor,'campaign')==()  # Cannot substitute a lesser variant.
        db.execute("UPDATE campaign_execution_units SET state='approved'")
        assert load_sent_report_emails(cursor,actor,'campaign')==()
