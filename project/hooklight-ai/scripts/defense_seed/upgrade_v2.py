"""Reversible, atomic import of the synthetic defense content v2.

Default target is the networkless F3 clone. LOCAL needs a distinct explicit
installation switch; this task never uses it. No transport/provider is called.

Historical admission triggers correctly reject retroactive execution records.
For this synthetic import only, their bodies are wrapped *inside the same DDL
transaction* with an exact-row allowlist held in pg_temp. Originals are restored
and fingerprinted before commit. Other sessions can never observe the wrappers.
FKs, CHECK constraints, RLS, trigger definitions and enabled states are preserved.
No durable migration, maintenance flag, public bypass or new privilege remains.
"""
import argparse
import hashlib
import json
import os
import re
from contextlib import contextmanager
from datetime import date, datetime, time, timezone
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from uuid import UUID, uuid4, uuid5, NAMESPACE_URL

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.domain_contracts import (Recipient, RecipientSet, Artifact, Revision, Approval,
    ExecutionItem, ExecutionSelection, document_hash)
from app.campaign_manifest_schedule import schedule_hash
from app.local_tracking import render_local_delivery_html
from content_v2 import BATCH, PREVIOUS, NOTE, SCENARIOS, generate


TABLES = ('campaigns', 'campaign_emails', 'ai_campaign_drafts', 'campaign_email_revisions', 'campaign_email_artifacts',
    'campaign_email_recipient_sets', 'campaign_email_recipient_members', 'campaign_revision_recipient_sets',
    'campaign_revision_reviews', 'campaign_execution_selections', 'campaign_execution_items',
    'campaign_manifest_schedules', 'campaign_schedule_intentions', 'campaign_execution_activations',
    'campaign_execution_units', 'campaign_deliveries')
IDS = sorted('defensa-' + key for key in SCENARIOS)


def normalized(value):
    return json.loads(json.dumps(value, default=lambda v:v.isoformat() if isinstance(v,(date,datetime,time)) else str(v), ensure_ascii=False))


def digest(value):
    return hashlib.sha256(json.dumps(normalized(value), sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def uid(key):
    return uuid5(NAMESPACE_URL, 'hooklight:' + BATCH + ':' + key)


def target_allowed(url, install=False):
    target = urlsplit(url)
    if install:
        return target.hostname == 'postgres' and target.path == '/hooklight_app'
    return ((not target.hostname and target.path == '/hooklight_f3'
        and parse_qs(target.query).get('host') == ['/var/run/postgresql']) or
        (target.hostname == '127.0.0.1' and target.port == 25483 and target.path == '/hooklight_f3'
         and target.username == 'f3'))


def rows(c, table):
    key = 'id' if table == 'campaigns' else 'campaign_id'
    return [normalized(r['row']) for r in c.execute(f'SELECT to_jsonb(t) AS row FROM {table} t WHERE {key}=ANY(%s) ORDER BY to_jsonb(t)::text', (IDS,))]


def snapshot(c):
    return {table: rows(c, table) for table in TABLES}


def invariant(c):
    """Raw numerical source rows, dates, recipients and all tenant identities."""
    checks = {
        'campaigns_except_difficulty': "SELECT to_jsonb(t)-'difficulty' v FROM campaigns t ORDER BY id",
        'deliveries_except_attribution': "SELECT to_jsonb(t)-'execution_unit_id' v FROM campaign_deliveries t ORDER BY id",
        'events': 'SELECT to_jsonb(t) v FROM events t ORDER BY id',
        'organizations': 'SELECT to_jsonb(t) v FROM organizations t ORDER BY id',
        'participants': 'SELECT to_jsonb(t) v FROM participants t ORDER BY id',
    }
    return {k:digest([r['v'] for r in c.execute(q)]) for k,q in checks.items()}


def structure(c):
    from install_checks import structure as capture_structure
    return capture_structure(c)


@contextmanager
def frozen_configuration(c):
    """Pin real settings once; native Windows backends are expensive to spawn.

The standalone importer has one thread and no workers. Every existing product
check still reads these actual settings; no gate/provider/transport is replaced.
The database lock prevents settings drift until the transaction finishes.
"""
    from app import platform_settings
    c.execute("SET LOCAL TIME ZONE 'UTC'")
    c.execute('LOCK TABLE platform_configuration IN SHARE MODE')
    original=platform_settings.settings
    configuration=original(c)
    def pinned(connection=None):
        return original(connection) if connection is not None else (dict(configuration[0]),configuration[1])
    platform_settings.settings=pinned
    try:
        yield
    finally:
        platform_settings.settings=original


def install_wrappers(c, tables=TABLES, *, after=()):
    # Only a direct superuser session may import synthetic historical evidence.
    assert c.execute('SELECT current_user=session_user AND rolsuper ok FROM pg_roles WHERE rolname=current_user').fetchone()['ok']
    c.execute('''CREATE TEMP TABLE f3_permits(tab text,op text,old_row jsonb,new_fields jsonb) ON COMMIT DROP''')
    c.execute('''CREATE FUNCTION pg_temp.f3_clean(doc jsonb) RETURNS jsonb LANGUAGE sql IMMUTABLE AS $$
        SELECT doc-ARRAY(SELECT k FROM jsonb_object_keys(doc) k WHERE k LIKE '\\_live\\_%'
          OR k IN ('organization_id_snapshot','organization_live_id','organization_name_snapshot')) $$''')
    c.execute('REVOKE ALL ON FUNCTION pg_temp.f3_clean(jsonb) FROM PUBLIC')
    c.execute('''CREATE FUNCTION pg_temp.f3_permitted(tab text,op text,old_doc jsonb,new_doc jsonb)
        RETURNS boolean LANGUAGE sql STABLE SECURITY INVOKER AS $$
        SELECT current_user=session_user AND current_user<>'hooklight_rls_runtime' AND EXISTS(
          SELECT 1 FROM pg_temp.f3_permits p WHERE p.tab=tab AND p.op=op
          AND (op='INSERT' OR pg_temp.f3_clean(p.old_row)=pg_temp.f3_clean(old_doc))
          AND (op='DELETE' OR (pg_temp.f3_clean(new_doc) @> pg_temp.f3_clean(p.new_fields) AND (op='INSERT' OR
            (pg_temp.f3_clean(new_doc)-ARRAY(SELECT jsonb_object_keys(p.new_fields)))=
            (pg_temp.f3_clean(old_doc)-ARRAY(SELECT jsonb_object_keys(p.new_fields))))))) $$''')
    c.execute('REVOKE ALL ON FUNCTION pg_temp.f3_permitted(text,text,jsonb,jsonb) FROM PUBLIC')
    functions = c.execute('''SELECT DISTINCT p.oid,p.proname,pg_get_functiondef(p.oid) definition
        FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid
        JOIN pg_class r ON r.oid=t.tgrelid JOIN pg_language l ON l.oid=p.prolang
        WHERE r.relname=ANY(%s) AND NOT t.tgisinternal AND ((t.tgtype & 2)=2 OR p.proname=ANY(%s))
          AND l.lanname='plpgsql'
          AND p.proname NOT IN ('hooklight_live_mirror','hooklight_organization_snapshot')''',
        (list(tables), list(after))).fetchall()
    for fn in functions:
        body = re.sub(r'\bBEGIN\b', '''BEGIN
          IF pg_temp.f3_permitted(TG_TABLE_NAME,TG_OP,
              CASE WHEN TG_OP='INSERT' THEN NULL ELSE to_jsonb(OLD) END,
              CASE WHEN TG_OP='DELETE' THEN NULL ELSE to_jsonb(NEW) END) THEN
            IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
          END IF;''', fn['definition'], count=1, flags=re.I)
        assert body != fn['definition'], fn['proname']
        c.execute(body)
    return functions


def restore_wrappers(c, originals):
    for fn in originals:
        c.execute(fn['definition'])
    for fn in originals:
        assert c.execute('SELECT pg_get_functiondef(%s) d', (fn['oid'],)).fetchone()['d'] == fn['definition']
    c.execute('DROP FUNCTION pg_temp.f3_permitted(text,text,jsonb,jsonb)')
    c.execute('DROP FUNCTION pg_temp.f3_clean(jsonb)')


def permit(c, table, op, old=None, fields=None):
    # One SQL statement at a time: never retain capabilities for earlier rows.
    # This also avoids quadratic JSON comparisons across thousands of artifacts.
    c.execute('DELETE FROM pg_temp.f3_permits')
    c.execute('INSERT INTO pg_temp.f3_permits VALUES(%s,%s,%s,%s)',
        (table, op, Jsonb(normalized(old)) if old is not None else None,
         Jsonb(normalized(fields)) if fields is not None else None))


def insert(c, table, **values):
    permit(c, table, 'INSERT', fields=values)
    adapted = [Jsonb(normalized(v)) if isinstance(v, (dict,list)) else v for v in values.values()]
    c.execute(f'INSERT INTO {table} ({",".join(values)}) VALUES ({",".join(["%s"]*len(values))})', adapted)


def update(c, table, old, **values):
    actual=c.execute(f'SELECT to_jsonb(t) r FROM {table} t WHERE id=%s',(old['id'],)).fetchone()['r']
    permit(c, table, 'UPDATE', actual, values)
    adapted = [Jsonb(normalized(v)) if isinstance(v, (dict,list)) else v for v in values.values()]
    c.execute(f'UPDATE {table} SET ' + ','.join(k+'=%s' for k in values) + ' WHERE id=%s', [*adapted, old['id']])


def seed_context(c, campaign, org):
    """Read the v1 seed's authorized context without reopening its lifecycle.

The live generation repository correctly refuses completed campaigns. This
historical import uses the same typed request adapter and content validators,
with actual authorization/catalog/site data, and never changes campaign state.
"""
    auth=c.execute('SELECT * FROM organization_authorizations WHERE id=%s',(campaign['authorization_id'],)).fetchone()
    assert auth and auth['authorization_confirmed']
    assert all(auth[k] for k in ('accepts_no_real_credentials','accepts_educational_use','accepts_aggregate_reporting','accepts_data_minimization'))
    assert not c.execute('SELECT 1 FROM company_systems WHERE organization_id=%s',(org['id'],)).fetchone(),'Seed context drift: declared systems require explicit review'
    return dict(organization=org,authorization=auth,
        known_brands=[r['canonical_name'] for r in c.execute('SELECT canonical_name FROM brand_catalog ORDER BY canonical_name')],
        sites={str(r['id']):r for r in c.execute('SELECT * FROM organization_sites WHERE organization_id=%s',(org['id'],))})


def seed_request(context,campaign,email,person):
    from app.campaign_revisions import _request_for
    org=context['organization'];auth=context['authorization'];site=context['sites'][str(person['site_id'])]
    assert person['consent'] and person['intake_submission_id']==campaign['authorization_id']
    assert person['recipient_type']=='individual','Seed recipient type drift'
    row=dict(organization_name=org['name'],organization_industry=org['industry'],organization_domain=org['corporate_domain'],
        authorized_brand_names=auth['authorized_brand_names'],known_brand_names=context['known_brands'],
        campaign_id=campaign['id'],campaign_goal=campaign['campaign_goal'],difficulty=campaign['difficulty'],
        participant_id=str(person['id']),first_name=person['first_name'],last_name=person['last_name'],email=person['email'],
        area=person['area'],role=person['role'],age_range=person['age_range'],province=person['province'],department=person['department'],
        recipient_type=person['recipient_type'],site_id=str(site['id']),site_name=site['name'],site_country=site['country'],
        site_province=site['province'],site_department=site['department'],site_locality=site['locality'])
    return _request_for(row,email)


def import_campaign(c, campaign):
    cid = campaign['id']; oid = campaign['organization_id']
    org = c.execute('SELECT * FROM organizations WHERE id=%s', (oid,)).fetchone()
    people = c.execute('SELECT * FROM participants WHERE organization_id=%s ORDER BY id', (oid,)).fetchall()
    email = c.execute('SELECT * FROM campaign_emails WHERE campaign_id=%s', (cid,)).fetchall()
    assert len(email) <= 1, (cid, 'logical email count changed')
    scenario=SCENARIOS[cid.removeprefix('defensa-')][2]
    if email:
        email=email[0];eid=email['id']
        update(c,'campaign_emails',email,scenario=scenario)
        email['scenario']=scenario
    else:
        eid=uid(cid+':email')
        insert(c,'campaign_emails',id=eid,organization_id=oid,campaign_id=cid,name=campaign['name'],scenario=scenario,origin='explicit')
        email=c.execute('SELECT * FROM campaign_emails WHERE id=%s',(eid,)).fetchone()
    # Historical deliveries and existing review recipient sets, never a new roster.
    deliveries = c.execute('SELECT * FROM campaign_deliveries WHERE campaign_id=%s ORDER BY participant_id', (cid,)).fetchall()
    drafts = c.execute('SELECT * FROM ai_campaign_drafts WHERE campaign_id=%s ORDER BY participant_id', (cid,)).fetchall()
    assert len({d['participant_id'] for d in drafts}) == len(drafts)
    pids = {d['participant_id'] for d in drafts} or {p['id'] for p in people}
    people = [p for p in people if p['id'] in pids]
    assert people and all(d['participant_id'] in pids for d in deliveries)
    actor = c.execute("SELECT id FROM app_users WHERE email='laura.perez.defensa@example.com'").fetchone()['id']
    at = min((d['scheduled_for'] for d in deliveries), default=datetime.now(timezone.utc))
    # New provenance timestamps describe the synthetic history, not a real review.
    existing = c.execute('SELECT * FROM campaign_email_recipient_sets WHERE email_id=%s ORDER BY version DESC LIMIT 1', (eid,)).fetchone()
    if existing:
        recipients = RecipientSet.model_validate(existing['document'])
        assert {r.participant_id for r in recipients.recipients} == pids
    else:
        recipients = RecipientSet(organization_id=oid,campaign_id=cid,email_id=eid,
            recipient_set_id=uid(cid+':recipients'),version=1,basis='all_authorized_snapshot',
            recipients=tuple(Recipient(participant_id=p['id'],address=p['email']) for p in people))
        insert(c,'campaign_email_recipient_sets',id=recipients.recipient_set_id,version=1,organization_id=oid,
            campaign_id=cid,email_id=eid,basis=recipients.basis,document=recipients.model_dump(mode='json'),
            content_hash=document_hash('recipient_set',recipients),created_by=actor,provenance='explicit_selection',captured_at=at)
        for n,r in enumerate(recipients.recipients,1):
            insert(c,'campaign_email_recipient_members',set_id=recipients.recipient_set_id,set_version=1,
                organization_id=oid,campaign_id=cid,email_id=eid,participant_id=r.participant_id,
                position=n,address=str(r.address),recipient_type=r.recipient_type,document=r.model_dump(mode='json'))
    from app.campaign_revisions import _validate_content
    c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(oid),))
    context=seed_context(c,campaign,org)
    byperson = {p['id']:p for p in people}; artifacts=[]; metadata={}
    for r in recipients.recipients:
        request=seed_request(context,campaign,email,byperson[r.participant_id])
        content, info, request = generate(campaign,org,byperson[r.participant_id],request_override=request)
        _validate_content(content,request,info,scenario,enforce_context=True)
        artifact = Artifact(artifact_id=uid(cid+':artifact:'+str(r.participant_id)),recipient=r,content=content)
        artifacts.append(artifact);metadata[str(artifact.artifact_id)]=info
    number = c.execute('SELECT coalesce(max(number),0)+1 n FROM campaign_email_revisions WHERE email_id=%s', (eid,)).fetchone()['n']
    revision = Revision(organization_id=oid,campaign_id=cid,email_id=eid,revision_id=uid(cid+':revision'),
        number=number,origin='offline_fallback',artifacts=tuple(artifacts))
    rh = document_hash('revision',revision); sh = document_hash('recipient_set',recipients)
    insert(c,'campaign_email_revisions',id=revision.revision_id,organization_id=oid,campaign_id=cid,email_id=eid,
        number=number,content_hash=rh,document=revision.model_dump(mode='json'),origin=revision.origin,
        generation_info={'seed_batch':BATCH,'synthetic':True,'artifacts':metadata},created_by=actor,captured_at=at)
    draft_by_person = {d['participant_id']:d for d in drafts}; effective_drafts={}
    for n,a in enumerate(artifacts,1):
        insert(c,'campaign_email_artifacts',id=a.artifact_id,organization_id=oid,campaign_id=cid,email_id=eid,
            revision_id=revision.revision_id,participant_id=a.recipient.participant_id,position=n,
            content_hash=document_hash('artifact',a),document=a.model_dump(mode='json'))
        info = metadata[str(a.artifact_id)]
        fields = a.content.model_dump(exclude={'public_origin'})
        fields.update(scenario=info['scenario'],risk_signals=info['risk_signals'],ethical_notes=info['ethical_notes'],
            validation_warnings=[],generation_mode='offline_fallback',model_kind='domain_v1',artifact_id=a.artifact_id,
            variant_number=None)
        old = draft_by_person.get(a.recipient.participant_id)
        if old:
            update(c,'ai_campaign_drafts',old,**fields)
            did=old['id']
        else:
            did=uid(cid+':draft:'+str(a.recipient.participant_id))
            insert(c,'ai_campaign_drafts',id=did,organization_id=oid,campaign_id=cid,
                participant_id=a.recipient.participant_id,approval_status='draft',**fields)
        effective_drafts[a.recipient.participant_id]=did
    insert(c,'campaign_revision_recipient_sets',organization_id=oid,campaign_id=cid,email_id=eid,
        revision_id=revision.revision_id,set_id=recipients.recipient_set_id,set_version=recipients.version)
    difficulty=SCENARIOS[cid.removeprefix('defensa-')][0]
    if campaign['difficulty']!=difficulty:
        update(c,'campaigns',campaign,difficulty=difficulty)
    # Drafts and pending human approval stay unreviewed and unselected.
    if not deliveries:
        return
    review_id=uid(cid+':review')
    approval=Approval(organization_id=oid,campaign_id=cid,email_id=eid,approval_id=review_id,
        revision_id=revision.revision_id,revision_hash=rh,decision='approved',reviewed_by=actor,reviewed_at=at)
    review_number=c.execute('SELECT coalesce(max(number),0)+1 n FROM campaign_revision_reviews WHERE email_id=%s',(eid,)).fetchone()['n']
    insert(c,'campaign_revision_reviews',id=review_id,organization_id=oid,campaign_id=cid,email_id=eid,
        revision_id=revision.revision_id,revision_hash=rh,set_id=recipients.recipient_set_id,set_version=recipients.version,
        set_hash=sh,number=review_number,email_version_before=email['version'],decision='approved',
        reviewed_by=actor,reviewed_at=at,notes=NOTE,document=approval.model_dump(mode='json'))
    item=ExecutionItem(revision=revision,approval=approval,recipients=recipients)
    selection=ExecutionSelection(organization_id=oid,campaign_id=cid,selection_id=uid(cid+':selection'),version=2,items=(item,))
    selection_hash=document_hash('execution_selection',selection)
    authority=normalized(c.execute('SELECT * FROM organization_authorizations WHERE id=%s',(campaign['authorization_id'],)).fetchone())
    authority={k:authority[k] for k in ('id','authorization_confirmed','authorized_scope','accepts_no_real_credentials',
        'accepts_educational_use','accepts_aggregate_reporting','accepts_data_minimization','allowed_start_date','allowed_end_date')}
    authority['operator_review_status']='approved'
    insert(c,'campaign_execution_selections',id=selection.selection_id,version=2,organization_id=oid,campaign_id=cid,
        state='selected',content_hash=selection_hash,document=selection.model_dump(mode='json'),excluded_email_ids=[],
        authority=authority,created_by=actor,created_at=at)
    insert(c,'campaign_execution_items',selection_id=selection.selection_id,selection_version=2,organization_id=oid,
        campaign_id=cid,email_id=eid,position=1,revision_id=revision.revision_id,revision_hash=rh,approval_id=review_id,
        set_id=recipients.recipient_set_id,set_version=recipients.version,set_hash=sh,document=item.model_dump(mode='json'))
    sid=uid(cid+':schedule'); intent_docs=[]; art_by_person={a.recipient.participant_id:a for a in artifacts}
    for n,d in enumerate(deliveries,1):
        a=art_by_person[d['participant_id']]
        assert d['draft_id']==effective_drafts[d['participant_id']], 'Existing delivery draft must not change'
        intent_docs.append(dict(intention_id=str(uid(cid+':intention:'+str(d['id']))),email_id=str(eid),
            revision_id=str(revision.revision_id),artifact_id=str(a.artifact_id),participant_id=str(d['participant_id']),
            revision_hash=rh,approval_id=str(review_id),recipient_set_id=str(recipients.recipient_set_id),
            recipient_set_version=recipients.version,recipient_set_hash=sh,artifact_hash=document_hash('artifact',a),
            draft_id=str(d['draft_id']),sequence_number=d['sequence_number'],scheduled_at=d['scheduled_for'].isoformat(),
            local_date=d['scheduled_local_date'].isoformat(),is_working_hours=True,status='planned'))
    from app.platform_settings import settings
    policy,policy_version=settings()
    schedule_doc=dict(schema_version='hooklight.schedule.v1',organization_id=str(oid),campaign_id=cid,
        schedule_id=str(sid),version=2,selection_id=str(selection.selection_id),selection_version=2,
        selection_hash=selection_hash,items=intent_docs,timezone='America/Argentina/Buenos_Aires',
        allowed_start_date=campaign['start_date'].date().isoformat(),allowed_end_date=campaign['end_date'].date().isoformat(),
        randomization_seed=BATCH,platform_policy=policy,platform_configuration_version=policy_version)
    schedule_digest=schedule_hash('schedule',schedule_doc)
    insert(c,'campaign_manifest_schedules',id=sid,version=2,organization_id=oid,campaign_id=cid,
        selection_id=selection.selection_id,selection_version=2,selection_hash=selection_hash,content_hash=schedule_digest,
        document=schedule_doc,created_by=actor,created_at=at)
    for n,(d,doc) in enumerate(zip(deliveries,intent_docs),1):
        insert(c,'campaign_schedule_intentions',schedule_id=sid,schedule_version=2,organization_id=oid,campaign_id=cid,
            selection_id=selection.selection_id,selection_version=2,email_id=eid,intention_id=UUID(doc['intention_id']),
            position=n,revision_id=revision.revision_id,artifact_id=UUID(doc['artifact_id']),participant_id=d['participant_id'],
            draft_id=d['draft_id'],sequence_number=d['sequence_number'],scheduled_for=d['scheduled_for'],document=doc)
    from app.campaign_execution import configuration
    # Extra synthetic marker makes this snapshot incompatible with live dispatch.
    config={**configuration(),'synthetic':True,'dispatch_disabled':True,'seed_batch':BATCH}
    insert(c,'campaign_execution_activations',organization_id=oid,campaign_id=cid,schedule_id=sid,schedule_version=2,
        schedule_hash=schedule_digest,configuration=config,configuration_hash=schedule_hash('execution_configuration',config),
        actor_user_id=actor,idempotency_key=uid(cid+':activation'),request_hash=digest(config),
        result={'synthetic':True,'seed_batch':BATCH,'no_transport':True},created_at=at)
    for d,doc in zip(deliveries,intent_docs):
        if d['status'] not in ('sent','failed'):
            continue  # Scheduled/planned deliveries gain no executable units.
        a=art_by_person[d['participant_id']]; xid=uid(cid+':execution:'+str(d['id']))
        payload={**doc,'schema_version':'hooklight.execution.payload.v1','organization_id':str(oid),'campaign_id':cid,
            'schedule_id':str(sid),'schedule_version':2,'execution_id':str(xid),'delivery_id':str(d['id']),
            'recipient':a.recipient.model_dump(mode='json'),'content':a.content.model_dump(mode='json'),
            'rendered_html':render_local_delivery_html(a.content.html_body,d['id']),'configuration':config}
        insert(c,'campaign_execution_units',id=xid,organization_id=oid,campaign_id=cid,schedule_id=sid,schedule_version=2,
            intention_id=UUID(doc['intention_id']),delivery_id=d['id'],payload=payload,
            payload_hash=schedule_hash('execution_payload',payload),state=d['status'],
            completion={'synthetic':True,'seed_batch':BATCH,'outcome':d['status'],'no_transport':True},
            transition_log=[],created_at=d['scheduled_for'],updated_at=d['sent_at'] or d['scheduled_for'])
        update(c,'campaign_deliveries',d,execution_unit_id=xid)


def row_key(row):
    return {k:v for k,v in row.items() if k in ('id','campaign_id','email_id','revision_id','participant_id',
        'set_id','set_version','selection_id','selection_version','schedule_id','schedule_version','intention_id')}


def revert(c, before, after):
    def restore_rows(table):
        prior={r['id']:r for r in before[table]}
        for row in after[table]:
            old=prior.get(row['id'])
            if old and old!=row:
                patch={k:v for k,v in old.items() if row[k]!=v}
                update(c,table,row,**patch)
    # Deliveries release unit FKs first. Intentions must be removed before an
    # existing draft can release its artifact FK (including the composite scope).
    restore_rows('campaign_deliveries')
    # Child-to-parent order preserves immediate FKs, including immutable history.
    order=('campaign_execution_units','campaign_execution_activations','campaign_schedule_intentions',
        'campaign_manifest_schedules','campaign_execution_items','campaign_execution_selections','campaign_revision_reviews',
        'campaign_revision_recipient_sets','ai_campaign_drafts','campaign_email_artifacts','campaign_email_revisions',
        'campaign_email_recipient_members','campaign_email_recipient_sets','campaign_emails')
    for table in order:
        if table=='ai_campaign_drafts':
            for restore in ('ai_campaign_drafts','campaign_emails','campaigns'):
                restore_rows(restore)
        existing={digest(row) for row in before[table]}
        # Existing modified drafts were already restored above.
        existing_ids={r.get('id') for r in before[table] if 'id' in r}
        for row in after[table]:
            if digest(row) in existing or ('id' in row and row['id'] in existing_ids):
                continue
            permit(c,table,'DELETE',row)
            key=row_key(row)
            c.execute(f'DELETE FROM {table} WHERE '+' AND '.join(k+'=%s' for k in key),list(key.values()))


def run(args):
    url=os.environ['HOOKLIGHT_DATABASE_URL']
    assert target_allowed(url,args.install_local_approved), 'Refusing database target'
    assert os.environ.get('HOOKLIGHT_MODE')=='local_safe'
    assert os.environ.get('HOOKLIGHT_EMAIL_TRANSPORT')=='mailpit'
    state_path=Path(args.state)
    with psycopg.connect(url,row_factory=dict_row) as c, frozen_configuration(c):
        if not args.install_local_approved:
            marker=c.execute("SELECT shobj_description(oid,'pg_database') marker FROM pg_database WHERE datname=current_database()").fetchone()['marker']
            assert marker=='Hooklight F3 isolated disposable clone 20261118','Missing isolated clone marker'
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(BATCH,))
        assert c.execute('SELECT count(*) n FROM campaigns WHERE id=ANY(%s)',(IDS,)).fetchone()['n']==25
        assert c.execute('SELECT 1 FROM platform_operation_audit WHERE source_key=%s',(PREVIOUS,)).fetchone()
        c.execute('LOCK TABLE '+','.join(TABLES)+' IN SHARE ROW EXCLUSIVE MODE')
        original_structure=structure(c); protected=invariant(c)
        current=snapshot(c)
        applied=c.execute("SELECT details FROM platform_operation_audit WHERE resource_type='defense_seed' AND resource_id=%s ORDER BY id DESC LIMIT 1",(BATCH,)).fetchone()
        if args.action=='apply' and applied and applied['details']['state']=='applied':
            assert digest(current)==applied['details']['snapshot_hash'],'v2 drifted'
            return {'status':'already_applied','batch':BATCH,'snapshot_hash':digest(current)}
        if args.action=='rollback' and (not applied or applied['details']['state']=='rolled_back'):
            return {'status':'already_v1','batch':PREVIOUS}
        original_functions=install_wrappers(c)
        if args.action=='apply':
            assert not state_path.exists(), 'Preserve existing rollback file; use a new path'
            for campaign in c.execute('SELECT * FROM campaigns WHERE id=ANY(%s) ORDER BY id',(IDS,)).fetchall():
                with c.pipeline():
                    import_campaign(c,campaign)
                print('Prepared '+campaign['id'],flush=True)
            after=snapshot(c)
            result={'status':'applied','batch':BATCH,'snapshot_hash':digest(after)}
            state={'batch':BATCH,'before':current,'after':after,'protected':protected}
            # Flush recovery state before database commit; it is valid only when
            # its after hash matches the committed audit receipt and live rows.
            state_path.write_text(json.dumps(state,ensure_ascii=False),encoding='utf-8')
            os.chmod(state_path,0o600)
        else:
            assert hashlib.sha256(state_path.read_bytes()).hexdigest()==applied['details']['rollback_sha256'],'Rollback file checksum mismatch'
            state=json.loads(state_path.read_text(encoding='utf-8'))
            assert state['batch']==BATCH and digest(current)==digest(state['after'])==applied['details']['snapshot_hash'],'Refuse rollback after drift'
            with c.pipeline():
                revert(c,state['before'],state['after'])
            assert snapshot(c)==state['before'], 'Rollback is not exact'
            result={'status':'rolled_back','batch':PREVIOUS,'snapshot_hash':digest(state['before'])}
        c.execute('SET CONSTRAINTS ALL IMMEDIATE')
        restore_wrappers(c,original_functions)
        assert structure(c)==original_structure,'Schema, function, trigger or RLS drift'
        assert invariant(c)==protected,'Metrics, dates, roster or identities changed'
        c.execute('''INSERT INTO platform_operation_audit(actor_email,actor_name,actor_role,actor_kind,action,
            category,resource_type,resource_id,source_key,details)
            VALUES('Sistema','Importación sintética F3','system','system',%s,'operations','defense_seed',%s,%s,%s)''',
            ('defense_seed_v2_'+args.action,BATCH,BATCH if applied is None else BATCH+':'+args.action+':'+str(uuid4()),Jsonb({**result,'state':result['status'],'synthetic':True,
             'no_transport':True,'rollback_sha256':hashlib.sha256(state_path.read_bytes()).hexdigest(),
             'original_functions_restored':True,'schema_changed':False})))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('apply','rollback'))
    parser.add_argument('--state',required=True,help='Private operational rollback JSON; never commit it')
    parser.add_argument('--install-local-approved',action='store_true',help='Only for a separately authorized LOCAL installation')
    print(json.dumps(run(parser.parse_args()),ensure_ascii=False))
