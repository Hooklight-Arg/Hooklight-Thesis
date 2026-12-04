"""Data-only candidate. Refuses every database except the isolated defense clone.

No DELETE/TRUNCATE/DDL, provider calls, campaign execution or HTTP mutations.
All writes are one transaction. Existing triggers remain enabled.
"""
import os,json,hashlib,socket
from pathlib import Path
from datetime import datetime,timedelta,time,timezone
from zoneinfo import ZoneInfo
from uuid import UUID,uuid5,NAMESPACE_URL
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.passwords import hash_password
from app.domain_contracts import Recipient,RecipientSet,Content,Artifact,Revision
from app.domain_contracts import document_hash
from app.academy_repository import learning_subject_hash
from app.verify_repository import content_hash
from app.academy_service import LESSONS
from app.academy_personalization import extra_lessons
from app.models import EmailAnalysisResponse,RiskReason
from app.risk_engine import score_to_level,level_to_action

ROOT=Path(os.environ.get('DEFENSE_SEED_ROOT','/seed')); BATCH='defense-seed-20261106-v1'
DB=os.environ['HOOKLIGHT_DATABASE_URL']
from urllib.parse import urlsplit
LOCAL_APPLY=os.environ.get('DEFENSE_SEED_APPLY')=='APPROVED_LOCAL_20261107'
target=urlsplit(DB)
assert (LOCAL_APPLY and target.hostname=='postgres' and target.path=='/hooklight_app') or (not LOCAL_APPLY and target.hostname=='hooklight-defense-db' and target.path=='/hooklight_defense_install_rehearsal'), 'Wrong database target'
approval=json.loads((ROOT/'approved-preview.json').read_text())
assert approval['batch']==BATCH and approval['approved_local_date']=='2026-11-07'
assert approval['backup_sha256']==hashlib.sha256((ROOT/'before.dump').read_bytes()).hexdigest(),'Backup mismatch'
from install_checks import capture,validate,block_seed_notifications
assert os.environ['HOOKLIGHT_MODE']=='local_safe' and os.environ['HOOKLIGHT_EMAIL_TRANSPORT']=='mailpit'
assert not any(os.environ.get(k) for k in ['GROQ_API_KEY','BRAVE_SEARCH_API_KEY','OPENAI_API_KEY'])
NOW=datetime.now(timezone.utc); TZ=ZoneInfo('America/Argentina/Buenos_Aires'); TODAY=NOW.astimezone(TZ).date()
def uid(key):return uuid5(NAMESPACE_URL,'hooklight:'+BATCH+':'+key)
def at(days,h=10,m=0):return datetime.combine(TODAY+timedelta(days=days),time(h,m),TZ)
def workday(days):
 d=TODAY+timedelta(days=days)
 while d.weekday()>4:d+=timedelta(days=1)
 return (d-TODAY).days
def interaction_offsets(state,suffix,p):
 opened=5+(p*7)%80 if state=='running' else 5+(p*17)%240
 clicked=opened+(5+(p*3)%25 if state=='running' else 15+(p*23)%180 if suffix=='mejora' else 3+(p*11)%80)
 return opened,clicked
def js(x):return Jsonb(json.loads(json.dumps(x,default=str,ensure_ascii=False)))
stats={}; manifest={'batch':BATCH,'candidate_only':not LOCAL_APPLY,'reference_time':NOW.isoformat(),'companies':[],'partners':[],'people':[],'campaigns':[],'showcases':{},'archive':{},'synthetic':True}
users={}; members={}; participants={}; orgs={}; plans={}

def ins(c,table,**row):
 c.execute('INSERT INTO '+table+'('+','.join(row)+') VALUES('+','.join(['%s']*len(row))+')',list(row.values()))
 stats[table]=stats.get(table,0)+1

def user(c,key,name,*,org=None,role='analyst',plan=None):
 ident=uid('user:'+key); email=key+'@example.com'
 ins(c,'app_users',id=ident,oidc_issuer='hooklight-local',email=email,display_name=name,local_password_hash=hash_password(os.environ['DEFENSE_SEED_ACCOUNT_PASSWORD'],enforce_policy=False))
 users[key]={'id':str(ident),'email':email,'name':name,'organization_id':str(org) if org else None,'role':role}
 if org:
  ins(c,'organization_memberships',id=uid('membership:'+key),user_id=ident,organization_id=org,role=role)
 if plan:
  sid=uid('subscriber:'+key);ins(c,'entitlement_subscribers',id=sid,kind='person',user_id=ident,plan_code=plan)
  users[key]['subscriber_id']=str(sid);users[key]['plan']=plan
 return ident

COMPANIES=[
 ('clinica','Clínica Los Arrayanes del Sur','Salud',180,60,'Mendoza','Capital'),
 ('fintech','Río Claro Pagos','Servicios financieros',85,40,'Buenos Aires','La Plata'),
 ('escuela','Instituto Horizonte del Valle','Educación',75,24,'Córdoba','Capital'),
 ('software','Vértice Sur Software','Tecnología',38,18,'Mendoza','Godoy Cruz'),
 ('cooperativa','Cooperativa Nueva Acequia','Servicios públicos',230,48,'Mendoza','Maipú'),
 ('contable','Estudio Contable Prado y Asociados','Servicios profesionales',16,10,'Santa Fe','Rosario'),
 ('retail','Almacenes Puente Andino','Comercio minorista',320,80,'Mendoza','Guaymallén'),
 ('logistica','Logística Senda del Oeste','Transporte y logística',110,32,'San Juan','Capital'),
 ('nueva','Fundación Semillas del Mañana','Organización social',22,0,'Mendoza','Luján de Cuyo')]
DEFENSE_CUITS = {
    'clinica': '30987543015',
    'fintech': '30987543023',
    'escuela': '30987543031',
    'software': '30987543511',
    'cooperativa': '30987543058',
    'contable': '30987543066',
    'retail': '30987543074',
    'logistica': '30987543082',
    'nueva': '30987543090',
    'nexo': '30987543104',
    'trama': '30987543112',
}

CONFIG={
 'clinica':[('baseline','completed','Diagnóstico inicial · credenciales',.82,.46,0),('mejora','completed','Segunda medición · después de capacitar',.90,.08,0),('aprobacion','pending','Actualización de cobertura · revisar contenido',0,0,0),('borrador','draft','Próximo ciclo · diseño preventivo',0,0,0)],
 'fintech':[('activa','running','Accesos corporativos · medición en curso',.75,.30,0),('previa','completed','Validación de pagos · primera medición',.78,.25,1),('agenda','scheduled','Aviso de seguridad · agenda confirmada',0,0,0)],
 'escuela':[('aprobacion','pending','Cambio de contraseña · revisión del aprobador',0,0,0),('previa','completed','Documentación académica · resultados',.78,.12,0),('borrador','draft','Ciclo docente · preparación',0,0,0)],
 'software':[('activa','running','Acceso al repositorio · en curso',.88,.06,0),('previa','completed','Herramientas de trabajo · resultados',.89,.06,0),('borrador','draft','Buenas prácticas · preparación',0,0,0)],
 'cooperativa':[('agenda','scheduled','Facturación de servicios · programada',0,0,0),('previa','completed','Avisos administrativos · resultados',.65,.32,2),('aprobacion','pending','Adjuntos de facturación · revisión',0,0,0)],
 'contable':[('previa','completed','Temporada fiscal · resultados',.90,.10,0),('borrador','draft','Pedidos de documentación · preparación',0,0,0),('agenda','scheduled','Novedades impositivas · programada',0,0,0)],
 'retail':[('activa','running','Cuentas de proveedores · en curso',.70,.40,0),('rebotes','completed','Calidad del padrón · direcciones con errores',.65,.25,24),('aprobacion','pending','Actualización de precios · revisión',0,0,0)],
 'logistica':[('activa','running','Documentación de entregas · en curso',.80,.22,0),('previa','completed','Planillas de ruta · resultados',.83,.16,1),('agenda','scheduled','Comprobantes operativos · programada',0,0,0)]}

def email_content(name):
 return Content(subject='Revisá el aviso de tu cuenta de trabajo',sender_name='Mesa de ayuda',sender_email='avisos@simulacion.example.com',html_body='<p>Hola, hay un aviso para revisar en tu cuenta de trabajo.</p><p><a href="http://127.0.0.1:8010/local/awareness">Revisar aviso</a></p><p>Simulación educativa: no ingreses datos reales.</p>',landing_html='<h1>Ejercicio educativo de Hooklight</h1><p>Esta es una simulación. No se solicitan contraseñas ni datos personales.</p>',public_origin='http://127.0.0.1:8010')

def prepare_modern(c,key,cid,title,oid,rows,approver):
 from app.campaign_recipients import insert_set,bind_revision
 from app.campaign_revisions import _insert_revision
 eid=uid('email:'+cid);rid=uid('revision:'+cid)
 ins(c,'campaign_emails',id=eid,organization_id=oid,campaign_id=cid,name=title,scenario='Aviso de cuenta · contenido sintético para revisión',origin='explicit')
 recs=tuple(Recipient(participant_id=p['id'],address=p['email'],site=p['site']) for p in rows)
 doc=RecipientSet(organization_id=oid,campaign_id=cid,email_id=eid,recipient_set_id=uid('recipients:'+cid),version=1,basis='all_authorized_snapshot',recipients=recs)
 sh=insert_set(c.cursor(),doc,actor=approver)
 artifacts=tuple(Artifact(artifact_id=uid('artifact:'+cid+':'+str(i)),recipient=r,content=email_content(title)) for i,r in enumerate(recs))
 rev=Revision(organization_id=oid,campaign_id=cid,email_id=eid,revision_id=rid,number=1,origin='manual',artifacts=artifacts)
 info={'seed_batch':BATCH,'synthetic':True,'artifacts':{str(a.artifact_id):{'scenario':title,'risk_signals':['urgent_language','action_link'],'ethical_notes':['Contenido sintético; ningún correo fue enviado.'],'generation_mode':'manual','requires_human_approval':True} for a in artifacts}}
 _insert_revision(c.cursor(),rev,info=info,actor=approver)
 bind_revision(c.cursor(),rev,{'document':doc.model_dump(mode='json'),'content_hash':sh})
 return str(eid),str(rid)

def analysis(variant,brand):
 # Explicit synthetic evidence, not a provider verdict. Scores equal capped weights.
 common={
 'urgent_language':('El texto sintético presiona para actuar de inmediato.',15,{}),
 'sensitive_request':('El mensaje simulado solicita contraseña o código de acceso.',25,{}),
 'dangerous_attachment':('El adjunto de ejemplo es HTML/ZIP; requiere verificación adicional.',20,{'attachment_type':'html'}),
 'brand_sender_mismatch':('El nombre visible imita a '+brand['canonical_name']+' y el remitente usa otro dominio.',25,{'brand_id':str(brand['id']),'brand_name':brand['canonical_name'],'official_domain':brand['domain'],'observed_domain':brand['typo']}),
 'lookalike_domain':('El dominio de ejemplo se parece visualmente al dominio oficial de '+brand['canonical_name']+'.',20,{'brand_id':str(brand['id']),'brand_name':brand['canonical_name'],'official_domain':brand['domain'],'observed_domain':brand['typo']}),
 'brand_link_mismatch':('El enlace de la muestra no pertenece al dominio oficial de '+brand['canonical_name']+'.',20,{'brand_id':str(brand['id']),'brand_name':brand['canonical_name'],'observed_domain':'acceso.example.test'}),
 'links_present':('El correo contiene un enlace que conviene comprobar antes de abrir.',5,{})}
 codes=[['links_present'],['urgent_language','dangerous_attachment'],['sensitive_request','urgent_language','brand_link_mismatch'],['brand_sender_mismatch','lookalike_domain','sensitive_request','urgent_language','dangerous_attachment']][variant%4]
 reasons=[RiskReason(code=k,description=common[k][0],weight=common[k][1],evidence={**common[k][2],'synthetic':True,'seed_batch':BATCH}) for k in codes]
 score=min(100,sum(r.weight for r in reasons));level=score_to_level(score)
 return EmailAnalysisResponse(engine_version='synthetic-defense-seed-v1',rules_score=score,catalog_status='available',ai_status='disabled',risk_level=level,risk_score=score,reasons=reasons,suggested_action=level_to_action(level),preventive_advice=['Verificá la dirección por un canal oficial.','No entregues contraseñas ni abras adjuntos inesperados.'])

def main():
 with psycopg.connect(DB,row_factory=dict_row) as c:
  c.execute('BEGIN ISOLATION LEVEL REPEATABLE READ')
  tables=[r['tablename'] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")]
  c.execute('LOCK TABLE '+','.join(tables)+' IN SHARE ROW EXCLUSIVE MODE')
  before_snapshot=capture(c)
  (ROOT/'baseline.private.json').write_text(json.dumps(before_snapshot,indent=2))
  c.execute("SELECT pg_advisory_xact_lock(611062026)")
  if c.execute('SELECT 1 FROM platform_operation_audit WHERE source_key=%s',(BATCH,)).fetchone():raise RuntimeError('Seed already exists; no duplicate inserts')
  baseline={r['tablename']:c.execute('SELECT count(*) n FROM '+r['tablename']).fetchone()['n'] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'").fetchall()}
  c.execute("SELECT set_config('hooklight.audit_kind','system',true),set_config('hooklight.audit_role','system',true),set_config('hooklight.audit_action',%s,true),set_config('hooklight.audit_request_id',%s,true)",(BATCH,str(uid('process'))))
  anchor='5241b34f-8cf7-5b66-8066-86ea741e0280';ambiguous=['5d465fbb-a23e-4a06-82d9-8489b524fc4b','729ea20a-4bc2-4d47-8a38-cbc9c77ea4e8']
  approved_targets={o['id']:o['name'] for o in approval['archive_organizations']}
  targets=c.execute('SELECT id,name FROM organizations WHERE id=ANY(%s::uuid[]) ORDER BY name',(list(approved_targets),)).fetchall()
  assert {str(o['id']):o['name'] for o in targets}==approved_targets,'Archive targets drifted'
  manifest['archive']={'organizations':[dict(r) for r in targets],'unscoped_campaigns':['mvp-local-20260820','mvp-controlado-20260820'],'method':'archived=true + reversible deleted_at (logical trash), no physical deletion'}
  before_archive=[]
  for row in targets:
   oid=row['id'];before_archive.append(c.execute('SELECT * FROM organization_classifications WHERE organization_id=%s',(oid,)).fetchone())
   # Stop only unfinished active test campaigns before the organization becomes read-only.
   c.execute("UPDATE campaigns SET is_active=false,deactivation_reason='Archivo lógico de pruebas previo a defensa; evidencia conservada',deactivated_at=now() WHERE organization_id=%s AND is_active AND results_closed_at IS NULL AND status NOT IN ('completed','cancelled')",(oid,))
   c.execute("UPDATE organization_classifications SET archived=true,deleted_at=coalesce(deleted_at,now()),reason='Archivo lógico de datos de prueba para defensa; sin borrado físico',source='admin_review',version=version+1,updated_at=now() WHERE organization_id=%s",(oid,))
  # The two legacy orphan campaigns are absent from all organization-joined
  # directories. One has a stale active flag, without deliveries/authorization.
  # Their NOT VALID ownership constraint
  # rejects even status-only updates; preserve them without inventing an owner.
  manifest['archive']['unscoped_action']='Preserved and hidden: ownership NOT VALID prevents updates; one stale active flag has no authorization or deliveries'
  admin=user(c,'operador.defensa','Operador de defensa')
  approver=user(c,'laura.perez.defensa','Laura Pérez')
  for index,(key,name,industry,size,n,province,department) in enumerate(COMPANIES):
   oid=uid('org:'+key);orgs[key]=oid;auth=uid('authorization:'+key);sid=uid('subscriber:org:'+key)
   ins(c,'organizations',id=oid,name=name,cuit=DEFENSE_CUITS[key],industry=industry,country='Argentina',province=province,department=department,corporate_domain=key+'.example.com',employee_count_estimate=size,organization_domains=js([key+'.example.com']),email_setup_type='corporate',created_at=at(-90+index))
   site=c.execute('SELECT * FROM organization_sites WHERE organization_id=%s ORDER BY is_default DESC LIMIT 1',(oid,)).fetchone()
   if site:
    siteid=site['id'];c.execute("UPDATE organization_sites SET name='Casa central',country='Argentina',province=%s,department=%s,locality=%s,legacy_incomplete=false WHERE id=%s",(province,department,department,siteid))
   else:
    siteid=uid('site:'+key);ins(c,'organization_sites',id=siteid,organization_id=oid,name='Casa central',country='Argentina',province=province,department=department,locality=department,is_default=True,location_source='operator')
   c.execute("INSERT INTO organization_classifications(organization_id,classification,source,reason) VALUES(%s,'operational','admin_review','Organización sintética del lote de defensa') ON CONFLICT(organization_id) DO UPDATE SET classification='operational',source='admin_review',reason='Organización sintética del lote de defensa'",(oid,))
   c.execute("INSERT INTO organization_reviews(organization_id,state,reviewed_by,reviewed_by_name,reviewed_at,reason) VALUES(%s,'approved',%s,'Operador de defensa',now(),'Datos sintéticos revisados para la muestra; sin autorización de envíos reales') ON CONFLICT(organization_id) DO UPDATE SET state='approved',reviewed_by=EXCLUDED.reviewed_by,reviewed_by_name=EXCLUDED.reviewed_by_name,reviewed_at=EXCLUDED.reviewed_at,reason=EXCLUDED.reason",(oid,admin))
   ins(c,'entitlement_subscribers',id=sid,kind='company',organization_id=oid,plan_code='pro')
   ins(c,'organization_entitlements',organization_id=oid,subscription_id=sid,email_analysis_enabled=True,notes='Seed sintético de defensa, plan Pro')
   ins(c,'organization_memberships',id=uid('admin:'+key),user_id=admin,organization_id=oid,role='platform_admin')
   ins(c,'organization_memberships',id=uid('approver:'+key),user_id=approver,organization_id=oid,role='approver')
   manager=user(c,'gestion.'+key,'Ana García',org=oid,role='campaign_manager')
   learner=user(c,'aprendiz.'+key,'Lucía López',org=oid,role='analyst');members[key]=str(learner)
   orgs[key+'_auth']=auth;orgs[key+'_subscriber']=sid
   # No-activity company intentionally has no roster, consultations, progress or campaigns.
   if n:
    ins(c,'organization_authorizations',id=auth,organization_id=oid,authority_first_name='María',authority_last_name='Pérez',authority_role='Dirección',authority_email='contacto.'+key+'@example.com',authorized_scope='simulacion_controlada_de_phishing',allowed_start_date=at(-100,0),allowed_end_date=at(120,23,59),authorized_brand_names='Microsoft, ARCA',notes='Autorización sintética del seed; no habilita correo real ni ejecución externa.')
    ins(c,'intake_submissions',id=auth,organization_id=oid,contact_name='María Pérez',contact_role='Dirección',contact_email='contacto.'+key+'@example.com',payload=js({'_seed_batch':BATCH,'synthetic':True,'organization_name':name,'systems':[],'participants':[]}),processing_status='completed',processed_at=at(-80),operator_review_status='approved',operator_reviewed_by=approver,operator_reviewed_at=at(-80),operator_review_notes='Ingreso sintético para defensa')
   rows=[]
   for p in range(n):
    pid=uid('person:'+key+':'+str(p));email=users['aprendiz.'+key]['email'] if p==0 else 'persona.'+key+'.'+str(p+1)+'@example.com'
    first=['Lucía','Juan','Ana','Diego','Sofía','Pablo','Carla','Mateo'][p%8];last=['López','Pérez','García','Fernández'][p%4]
    ins(c,'participants',id=pid,name=first+' '+last,first_name=first,last_name=last,email=email,consent=True,organization_id=oid,province=province,department=department,area=['Administración','Operaciones','Atención al público','Tecnología'][p%4],role='Analista' if p%3 else 'Coordinación',age_range=['18-25','26-35','36-45','46-55'][p%4],site_id=siteid,intake_submission_id=auth)
    rows.append({'id':pid,'email':email,'site':{'id':siteid,'name':'Casa central','country':'Argentina','province':province,'department':department,'locality':department}})
   participants[key]=rows
   for p in range(1,min(4,n)):
    user(c,'persona.'+key+'.'+str(p+1),['Juan Pérez','Ana García','Diego Fernández'][p-1],org=oid,role='analyst')
   manifest['companies'].append(dict(key=key,id=str(oid),name=name,sector=industry,employees=size,participants=n,plan='pro',managed_by=None))
  # Two partner organizations and explicit access to three existing client companies each.
  for j,(key,name,clients) in enumerate([('nexo','Nexo Austral Consultores',['clinica','escuela','cooperativa']),('trama','Trama Cuyo Tecnología',['fintech','retail','logistica'])]):
   oid=uid('org:'+key);orgs[key]=oid;sid=uid('subscriber:org:'+key)
   ins(c,'organizations',id=oid,name=name,cuit=DEFENSE_CUITS[key],industry='Consultoría tecnológica',country='Argentina',province='Mendoza',department='Capital',corporate_domain=key+'.example.com',employee_count_estimate=12+j*8)
   ins(c,'entitlement_subscribers',id=sid,kind='partner',organization_id=oid,plan_code='clients')
   ins(c,'organization_entitlements',organization_id=oid,subscription_id=sid,email_analysis_enabled=True)
   c.execute("INSERT INTO organization_classifications(organization_id,classification,source,reason) VALUES(%s,'operational','admin_review','Partner sintético del seed') ON CONFLICT(organization_id) DO UPDATE SET classification='operational'",(oid,))
   c.execute("UPDATE organization_reviews SET state='approved',reviewed_by=%s,reviewed_by_name='Operador de defensa',reviewed_at=now(),reason='Partner sintético revisado para la defensa, sin envíos reales' WHERE organization_id=%s",(admin,oid))
   ins(c,'organization_memberships',id=uid('admin:'+key),user_id=admin,organization_id=oid,role='platform_admin')
   partner=user(c,'partner.'+key,'Diego Fernández' if j==0 else 'Carla López',org=oid,role='partner_admin')
   ins(c,'partner_team_members',id=uid('team:'+key),partner_organization_id=oid,app_user_id=partner,email='partner.'+key+'@example.com',display_name=users['partner.'+key]['name'],role='partner_admin',status='active',invited_by=admin)
   for client in clients:
    item=next(o for o in manifest['companies'] if o['key']==client);item['managed_by']=name
    ins(c,'partner_clients',id=uid('client:'+client),partner_organization_id=oid,legal_name=item['name'],trade_name=item['name'],industry=item['sector'],size_band='small' if item['employees']<50 else 'medium' if item['employees']<250 else 'large',contact_name='María Pérez',contact_email='contacto.'+client+'@example.com',onboarding_status='active',notes='Cliente sintético de defensa',created_by=partner,operational_organization_id=orgs[client])
    ins(c,'organization_memberships',id=uid('partner-client:'+client),user_id=partner,organization_id=orgs[client],role='campaign_manager')
    for product in ['simulator','guard','verify','academy']:
     ins(c,'partner_client_products',id=uid('client-product:'+client+':'+product),partner_organization_id=oid,client_id=uid('client:'+client),product_code=product,status='active',commercial_reference='Lote sintético de defensa',starts_at=at(-80))
     ins(c,'partner_client_authorizations',id=uid('client-authorization:'+client+':'+product),partner_organization_id=oid,client_id=uid('client:'+client),product_code=product,authority_name='María Pérez',authority_role='Dirección',authority_email='contacto.'+client+'@example.com',authorized_scope='Datos sintéticos de defensa; no autoriza ejecución ni envíos reales',status='approved',valid_from=TODAY-timedelta(days=90),valid_until=TODAY+timedelta(days=120),evidence_reference='seed:'+BATCH+':synthetic-only',recorded_by=partner)
   manifest['partners'].append(dict(key=key,id=str(oid),name=name,plan='clients',clients=clients))
  for key,name,plan in [('gratis.agotada','María González','free'),('gratis.disponible','Juan Rodríguez','free'),('plus.ana','Ana Martínez','plus'),('plus.diego','Diego Gómez','plus'),('plus.sofia','Sofía Torres','plus')]:
   user(c,key,name,plan=plan);manifest['people'].append(dict(key=key,name=name,plan=plan,user_id=users[key]['id']))
  for key,configs in CONFIG.items():
   oid=orgs[key];rows=participants[key]
   for suffix,state,title,openrate,clickrate,bounces in configs:
    cid='defensa-'+key+'-'+suffix;domain=state in ('draft','pending')
    day=workday(-60 if suffix=='baseline' else -25 if state=='completed' else 14)
    if state=='running':
     day=-1
     while (TODAY+timedelta(days=day)).weekday()>4:day-=1
    start=at(day,9);end=at(workday(3) if state=='running' else day+1,18)
    ins(c,'campaigns',id=cid,name=title,description='Datos sintéticos de defensa. No se ejecutó esta campaña ni se enviaron correos. '+('Historia central: comparar las dos mediciones de la clínica.' if key=='clinica' and state=='completed' else ''),organization_id=oid,authorization_id=orgs[key+'_auth'],campaign_goal='Concientización preventiva y evaluación educativa de phishing',difficulty='media',is_active=False,status='draft',start_date=start,end_date=end,emails_per_participant=1,created_at=at(-85).replace(tzinfo=None),execution_mode='local_safe')
    record=dict(id=cid,organization=key,name=title,showcase_state=state,status='draft' if domain else state,participants=len(rows),attempts=0,bounces=0,sent=0,opens=0,clicks=0)
    if domain:
     if state=='pending':record['email_id'],record['revision_id']=prepare_modern(c,key,cid,title,oid,rows,approver)
     else:ins(c,'campaign_emails',id=uid('email:'+cid),organization_id=oid,campaign_id=cid,name=title,scenario='Contenido todavía en preparación',origin='explicit')
    else:
     sent_count=len(rows)//2 if state=='running' else 0 if state=='scheduled' else len(rows)-bounces
     opened=round(sent_count*openrate);clicked=min(opened,round(sent_count*clickrate));record.update(attempts=len(rows),bounces=bounces,sent=sent_count,opens=opened,clicks=clicked)
     for p,row in enumerate(rows):
      did=uid('delivery:'+cid+':'+str(p));draft=uid('draft:'+cid+':'+str(p))
      content=email_content(title)
      ins(c,'ai_campaign_drafts',id=draft,organization_id=oid,campaign_id=cid,participant_id=row['id'],scenario=title,subject=content.subject,sender_name=content.sender_name,sender_email=str(content.sender_email),html_body=content.html_body,landing_html=content.landing_html,risk_signals=js(['urgent_language','action_link']),ethical_notes=js(['Historial sintético: no representa correos realmente enviados.']),generation_mode='manual',approval_status='approved',approved_by='Aprobación sintética del seed',approved_at=at(day-2),reviewed_by=approver,reviewed_at=at(day-2),review_notes='Evidencia sintética de defensa, sin aprobación para envíos reales.')
      sendtime=at(day,10)+timedelta(minutes=p)
      status='sent' if p<sent_count else 'failed' if state=='completed' else 'planned'
      if state=='running' and status=='planned':sendtime=at(workday(3),10)+timedelta(minutes=p)
      sentat=sendtime if status=='sent' else None
      ins(c,'campaign_deliveries',id=did,organization_id=oid,campaign_id=cid,participant_id=row['id'],draft_id=draft,sequence_number=1,scheduled_for=sendtime,scheduled_local_date=sendtime.date(),scheduled_local_time=sendtime.timetz().replace(tzinfo=None),scheduled_minute=sendtime.hour*60+sendtime.minute,status=status,sent_at=sentat,transport='mailpit',provider_message_id='synthetic-'+str(did) if sentat else None,failure_reason='Dirección sintética inexistente (rebote del seed)' if status=='failed' else None,site_snapshot=js(row['site']))
      for event,dt in ([('sent',sendtime)] if status=='sent' else [('bounce',sendtime)] if status=='failed' else []):
       ins(c,'events',user_id=row['id'],campaign_id=cid,event_type=event,event_time=dt.astimezone(timezone.utc).replace(tzinfo=None),delivery_id=did,country='Argentina',user_agent='Hooklight Synthetic Seed / Desktop')
      open_after,click_after=interaction_offsets(state,suffix,p)
      for event,count,minutes in [('open',opened,open_after),('click',clicked,click_after)]:
       if p<count:
        ins(c,'events',user_id=row['id'],campaign_id=cid,event_type=event,event_time=(sendtime+timedelta(minutes=minutes)).astimezone(timezone.utc).replace(tzinfo=None),delivery_id=did,country='Argentina',user_agent='Hooklight Synthetic Seed / Desktop')
     if state=='completed':
      c.execute("UPDATE campaigns SET status='completed',is_active=false,started_at=%s,completed_at=%s,results_closed_at=%s,tracking_status='closed',results_close_reason='Cierre de medición sintética para defensa',results_close_mode='automatic' WHERE id=%s",(start,end,end+timedelta(days=3),cid))
     else:
      c.execute("UPDATE campaigns SET status=%s,is_active=%s,started_at=%s,tracking_status=%s,activation_status='authorized',activation_approved_by=%s,activation_approved_at=%s WHERE id=%s",(state,state=='running',start if state=='running' else None,'open' if state=='running' else 'pending',approver,at(day-2),cid))
    manifest['campaigns'].append(record)
  manifest['blocked_synthetic_notifications']=block_seed_notifications(c,ins,uid,BATCH,manifest['campaigns'],NOW)
  from urllib.parse import urlsplit
  brand=c.execute("SELECT id,canonical_name,official_website FROM brand_catalog WHERE official_website LIKE 'https://%' ORDER BY CASE WHEN canonical_name ILIKE '%mercado%' THEN 0 ELSE 1 END,canonical_name LIMIT 1").fetchone()
  brand['domain']=urlsplit(brand['official_website']).hostname.removeprefix('www.');brand['typo']=brand['domain'].replace('o','0',1)+'.example.test'
  manifest['brand_showcase']={k:str(v) for k,v in brand.items()}
  # Organizational Guard history predates active Simulator periods.
  for key in CONFIG:
   for n in range(20):
    a=analysis(n,brand)
    ins(c,'email_ai_analyses',id=uid('guard:'+key+':'+str(n)),organization_id=orgs[key],analyzed_by=members[key],body_hash=content_hash(BATCH,key,str(n)),risk_level=a.risk_level,risk_score=a.risk_score,suggested_action=a.suggested_action,reasons=js([r.model_dump() for r in a.reasons]),analysis_details=js(a.model_dump()),created_at=at(-8)+timedelta(minutes=n))
  for key in ['plus.ana','plus.diego','plus.sofia']:
   for n in range(12):
    a=analysis(n,brand);ins(c,'personal_guard_analyses',id=uid('guard:'+key+':'+str(n)),subscriber_id=users[key]['subscriber_id'],content_hash=content_hash(BATCH,key,'guard',str(n)),risk_level=a.risk_level,risk_score=a.risk_score,analysis_details=js(a.model_dump()),created_at=NOW-timedelta(hours=2,minutes=n))
  usage={**{k:n for k,n in zip(CONFIG,[18,27,9,12,21,7,15,11])},'nexo':5,'trama':8,'gratis.agotada':1,'gratis.disponible':0,'plus.ana':18,'plus.diego':32,'plus.sofia':44}
  manifest['verify_usage']=usage
  for key,count in usage.items():
   personal=key in users and users[key].get('plan')
   sid=users[key]['subscriber_id'] if personal else str(orgs.get(key+'_subscriber') or uid('subscriber:org:'+key))
   learner=users[key]['id'] if personal else members.get(key)
   ins(c,'verify_accounts',visitor_hash=content_hash('subscriber',sid))
   for n in range(count):
    a=analysis(n%3,brand)
    ins(c,'verify_consultations',id=uid('verify:'+key+':'+str(n)),visitor_hash=content_hash('subscriber',sid),consultation_type=['email','message','link'][n%3],risk_level=a.risk_level,risk_score=a.risk_score,signal_codes=js([r.code for r in a.reasons]),content_hash=content_hash(BATCH,key,'verify',str(n)),analysis_details=js(a.model_dump()),learning_subject_hash=learning_subject_hash(learner) if learner else None,created_at=NOW-timedelta(minutes=10+n*2))
  lessons=(*LESSONS,*extra_lessons());manifest['academy_lessons']=len(lessons)
  for key in CONFIG:
   # First identity is the authenticated learner; others correspond to roster participants.
   for p in range(4):
    learner_id=members[key] if p==0 else users['persona.'+key+'.'+str(p+1)]['id']
    subject=learning_subject_hash(str(orgs[key])+':'+learner_id)
    for j,lesson in enumerate(lessons[:3]):
     complete=j<2;attempts=1 if complete else 2
     ins(c,'academy_organization_progress',id=uid('academy:'+key+':'+str(p)+':'+str(j)),organization_id=orgs[key],learning_subject_hash=subject,subject_type='member',lesson_slug=lesson['slug'],exercise_id=lesson['exercise']['id'],attempts=attempts,completed=complete,first_attempt_at=at(-12),last_attempt_at=at(-10),completed_at=at(-10) if complete else None,last_correct=complete)
  manifest['showcases']={'8_pending_approval':'defensa-clinica-aprobacion','9_improvement':['defensa-clinica-baseline','defensa-clinica-mejora'],'10_brand_impersonation':'clinica','11_free_quota_exhausted':'gratis.agotada','12_guard_blocked_by_simulator':'fintech','13_no_activity':'nueva','14_closed_report':'defensa-clinica-mejora','15_bounces':'defensa-retail-rebotes'}
  after={t:c.execute('SELECT count(*) n FROM '+t).fetchone()['n'] for t in baseline}
  assert all(after[t]>=baseline[t] for t in baseline),'A table lost rows'
  manifest['table_count_delta']={t:after[t]-baseline[t] for t in baseline if after[t]!=baseline[t]}
  manifest['users']=users;manifest['baseline_counts']=baseline
  ins(c,'platform_operation_audit',actor_email='Sistema',actor_name='Seed sintético de defensa',actor_role='system',actor_kind='system',action='defense_seed_applied' if LOCAL_APPLY else 'defense_seed_install_rehearsed',category='operations',resource_type='defense_seed',resource_id=BATCH,source_key=BATCH,details=js({'seed_batch':BATCH,'synthetic':True,'requires_review':True,'candidate_only':not LOCAL_APPLY,'requires_local_approval':False,'approved_local_date':'2026-11-07','approval':'explicit_user_ok','backup_sha256':approval['backup_sha256'],'blocked_synthetic_notifications':manifest['blocked_synthetic_notifications'],'summary':{'companies':9,'personal_free':2,'personal_plus':3,'partners':2,'campaigns':25},'archived_organizations':len(targets),'no_physical_deletes':True,'schema_changed':False,'row_traces_preserved':True,'no_real_mail':True,'no_external_ai':True}))
  # Force deferred scope checks before commit, without weakening any constraints.
  c.execute('SET CONSTRAINTS ALL IMMEDIATE')
  validate(c,before_snapshot,manifest,ROOT)
  ROOT.joinpath('archive-before.private.json').write_text(json.dumps(before_archive,default=str,indent=2))
 # Only publish manifest after a successful transaction commit.
 ROOT.joinpath('manifest.private.json').write_text(json.dumps(manifest,default=str,ensure_ascii=False,indent=2))
 print(json.dumps({'status':'SEEDED_LOCAL_APPROVED' if LOCAL_APPLY else 'REHEARSED_INSTALL','companies':9,'partners':2,'persons':5,'campaigns':25,'live_applied':LOCAL_APPLY,'physical_deletes':0,'source_code_changed':False}))

if __name__=='__main__':main()
