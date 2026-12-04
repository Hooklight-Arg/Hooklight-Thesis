"""Delivery-attributed research only. Public learning never exposes tenant identities."""
from .admin_audit import system_connect as audited_connect
import os
from html import escape
from .research_contracts import RevisionResearchEvidence,evidence_hash
from .research_v2 import parse_evidence

QUERY='''SELECT DISTINCT b.document,b.evidence_hash,
 r.generation_info->'artifacts'->b.artifact_id::text AS metadata,
 d.email_name,d.revision_number,d.email_id::text,d.revision_id::text
 FROM campaign_delivery_attribution d
 JOIN campaign_deliveries cd ON (cd.organization_id,cd.campaign_id,cd.id)=(d.organization_id,d.campaign_id,d.delivery_id)
 JOIN ai_campaign_drafts draft ON (draft.organization_id,draft.campaign_id,draft.id)=(cd.organization_id,cd.campaign_id,cd.draft_id)
 JOIN campaign_revision_reference_bindings b ON (b.organization_id,b.campaign_id,b.email_id,b.revision_id,b.artifact_id)
  =(d.organization_id,d.campaign_id,d.email_id,d.revision_id,draft.artifact_id)
 JOIN campaign_email_revisions r ON (r.organization_id,r.campaign_id,r.email_id,r.id)
  =(b.organization_id,b.campaign_id,b.email_id,b.revision_id)
 WHERE d.campaign_id=%s AND d.attribution='explicit' AND d.status='sent'
'''


def checked_evidence(row):
    evidence=parse_evidence(row['document'])
    metadata=row['metadata']
    if (evidence_hash(evidence)!=row['evidence_hash'] or metadata.get('research_evidence_hash')!=row['evidence_hash']
            or metadata.get('research_evidence')!=evidence.model_dump(mode='json')):
        raise ValueError('Evidencia de entrega incoherente.')
    return evidence


def public_learning(evidence,metadata):
    """Explicit allowlist: no recipient, organization, rendered personalized text or internal IDs."""
    reference=evidence.reference_snapshot
    return {'basis':evidence.basis,'brand':evidence.brand_name,'documented_brand':reference.documented_brand if reference else None,
        'title':reference.title if reference else None,'summary':reference.summary if reference else None,
        'verification':reference.verification if reference else None,'country':reference.country if reference else None,
        'risk_signals':metadata.get('risk_signals',[])[:8],
        'features':[{'description':f.description,'kind':f.kind} for f in reference.features
            if any(a.feature_key==f.key and a.action=='recreated' for a in evidence.adaptations)] if reference else [],
        'neutralized_features':[{'description':f.description,'explanation':a.explanation} for f in reference.features
            for a in evidence.adaptations if a.feature_key==f.key and a.action=='neutralized'] if reference else [],
        'sources':[{'title':s.title,'publisher':s.publisher,'url':s.final_url,'published_on':s.published_on.isoformat() if s.published_on else None}
            for s in reference.sources] if reference else [],
        'neutralization':'En esta simulación, las acciones se sustituyeron por enlaces educativos de Hooklight. No hay adjuntos, pagos ni captura de credenciales.'}


def load_delivery_learning(delivery_id,campaign_id):
    import psycopg
    from psycopg.rows import dict_row
    with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as connection:
        connection.read_only=True
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.campaign_revision_reference_bindings') AS installed")
            if not cursor.fetchone()['installed']:return None
            cursor.execute(QUERY+' AND d.delivery_id=%s',(campaign_id,delivery_id))
            row=cursor.fetchone()
            if row is None:return None
            return public_learning(checked_evidence(row),row['metadata'])


def learning_section(learning):
    E=escape
    label='Basado en caso documentado' if learning['basis']=='documented_case' else 'Escenario educativo genérico'
    signals=''.join('<li>'+E(str(value))+'</li>' for value in learning['risk_signals'])
    features=''.join('<li>'+E(f['description'])+'</li>' for f in learning['features'])
    neutralized=''.join('<li>'+E(f['description'])+'<br>'+E(f['explanation'])+'</li>' for f in learning.get('neutralized_features',[]))
    sources=''.join('<p>'+E(s['publisher']+' · '+s['title'])+'<br>Publicación: '+E(s['published_on'] or 'Fecha no publicada')+
        '<br><span style="overflow-wrap:anywhere">'+E(s['url'])+'</span></p>' for s in learning['sources'])
    case=''
    if learning['basis']=='documented_case':
        case=('<h3>'+E(learning['title'])+'</h3><p>'+E(learning['summary'])+'</p><p>Marca documentada: '+E(learning['documented_brand'])+
            ' · '+E(learning['country'])+'</p><h3>Características recreadas</h3><ul>'+features+'</ul>'+('<h3>Rasgos peligrosos del caso neutralizados</h3><ul>'+neutralized+'</ul>' if neutralized else '')+'<details><summary>Publicaciones del caso documentado</summary>'+sources+'</details>')
    return ('<section class="learn" id="documented-case"><h2>El correo que recibiste</h2><p><strong>'+label+
        '</strong></p>'+case+'<h3>Señales presentes en esta simulación</h3><ul>'+signals+'</ul><p>'+E(learning['neutralization'])+'</p></section>')


def report_references(cursor,principal,campaign_id):
    from .campaign_metrics import _rows
    installed=_rows(cursor,"SELECT to_regclass('public.campaign_revision_reference_bindings') AS installed",())
    if not installed or not installed[0]['installed']:return []
    rows=_rows(cursor,QUERY+' AND d.organization_id=%s::uuid ORDER BY d.email_id::text,d.revision_id::text',(campaign_id,principal.organization_id))
    references={}
    for row in rows:
        evidence=checked_evidence(row)
        key=(row['email_id'],row['revision_id'],evidence.basis,evidence.reference_hash)
        if key in references:
            entry=references[key];entry['artifact_count']+=1
            entry['risk_signals']=list(dict.fromkeys(entry['risk_signals']+row['metadata'].get('risk_signals',[])))[:8]
            continue
        references[key]={'email_id':row['email_id'],'email_name':row['email_name'],'revision_id':row['revision_id'],
            'revision_number':row['revision_number'],'evidence_hash':row['evidence_hash'],
            'reference_hash':evidence.reference_hash,'artifact_count':1,**public_learning(evidence,row['metadata'])}
    return list(references.values())
