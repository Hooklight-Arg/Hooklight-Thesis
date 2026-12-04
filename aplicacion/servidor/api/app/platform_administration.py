"""Platform staff identity, optional client scope, and immutable human audit."""
from contextlib import contextmanager
from datetime import date
import hashlib,json,os,re,time
from typing import Literal
from uuid import UUID,uuid4
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,ConfigDict,EmailStr,Field,SecretStr
from .auth import require_authenticated_user
from .admin_audit import system_connect as connect
from .passwords import hash_password_for_request
from .organization_directory import _sign,_verify

router=APIRouter(prefix='/v1/platform',tags=['Administración'])
ROLES={
 'platform_admin':dict(label='Administrador',description='Administrador · dueño de la plataforma'),
 'campaign_manager':dict(label='Gerente de campañas',description='Gestiona clientes y campañas según su alcance. No aprueba ni administra la plataforma.'),
 'approver':dict(label='Aprobador',description='Revisa y aprueba campañas y referencias según su alcance.'),
 'analyst':dict(label='Analista',description='Consulta resultados e informes según su alcance. No modifica campañas.')}
PARTNER_ROLES={'partner_admin':'Administrador partner','partner_manager':'Gestor partner','partner_analyst':'Analista partner'}
Role=Literal['platform_admin','campaign_manager','approver','analyst']

def admin(principal=Depends(require_authenticated_user)):
    if principal.role!='platform_admin' or principal.token_kind!='user':raise HTTPException(403,'Para acceder a Administración, iniciá una sesión personal con el rol Administrador.')
    return principal

@contextmanager
def cursor(principal,write=False):
    from psycopg.rows import dict_row
    try:
        with connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
            if not write:c.read_only=True
            if write:c.execute("SELECT pg_advisory_xact_lock(hashtextextended('platform-operator-administration',0))")
            if not c.execute("SELECT 1 FROM app_users WHERE id=%s AND lower(email)=lower(%s) AND hooklight_platform_role(id)='platform_admin'",(principal.user_id,principal.email)).fetchone():raise HTTPException(403,'Se revocó el acceso de Administrador.')
            yield c
    except HTTPException:raise
    except Exception as e:
        if getattr(e,'sqlstate',None)=='23505':raise HTTPException(409,'Ya existe una cuenta con ese correo.') from e
        if getattr(e,'sqlstate',None)=='23514':raise HTTPException(409,'Debe quedar al menos un Administrador activo.') from e
        raise HTTPException(503,'No se pudo completar la operación en PostgreSQL; no se confirmó ningún cambio.') from e

def operator(c,uid):
    if c.execute('SELECT 1 FROM platform_operator_removals WHERE user_id=%s',(uid,)).fetchone():raise HTTPException(404,'El operador fue eliminado; su historial se conserva.')
    row=c.execute('''SELECT id::text,email,display_name,is_active,platform_role,platform_operator_active,operator_scope_restricted,
      unlimited_product_usage,
      EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') AS legacy_admin
      FROM app_users u WHERE id=%s''',(uid,)).fetchone()
    if not row or not (row['platform_role'] or row['legacy_admin']):raise HTTPException(404,'La cuenta no tiene puesto de plataforma.')
    row['role']='platform_admin' if row['legacy_admin'] else row['platform_role']
    row['scope_restricted']=row['operator_scope_restricted'] and row['role']!='platform_admin'
    row['scopes']=list(c.execute('''SELECT s.organization_id::text,o.name AS organization_name FROM operator_scopes s
      JOIN organizations o ON o.id=s.organization_id WHERE s.user_id=%s ORDER BY lower(o.name),o.id''',(uid,)).fetchall())
    # Compatibility projection only; never materialized as company membership.
    row['memberships']=[dict(s,role=row['role'],is_active=row['platform_operator_active']) for s in row['scopes']]
    row['version']=hashlib.sha256(json.dumps(row,sort_keys=True,default=str).encode()).hexdigest()
    return row

@router.get('/users')
def users(principal=Depends(admin)):
    with cursor(principal) as c:
        ids=c.execute('''SELECT u.id::text AS user_id FROM app_users u WHERE (u.platform_role IS NOT NULL OR EXISTS(
          SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin'))
          AND NOT EXISTS(SELECT 1 FROM platform_operator_removals r WHERE r.user_id=u.id)''').fetchall()
        operators=[operator(c,r['user_id']) for r in ids]
        partners=list(c.execute("""WITH partner_orgs AS (
          SELECT organization_id AS id FROM organization_memberships WHERE role LIKE 'partner_%'
          UNION SELECT partner_organization_id FROM partner_team_members UNION SELECT partner_organization_id FROM partner_clients)
          SELECT o.id::text,o.name FROM organizations o JOIN partner_orgs p ON p.id=o.id
          WHERE hooklight_client_visible(o.id) ORDER BY lower(o.name),o.id""").fetchall())
        for p in partners:
            p['members']=list(c.execute("""SELECT coalesce(u.id::text,t.app_user_id::text) AS user_id,
             coalesce(u.email,t.email) AS email,coalesce(u.display_name,t.display_name,u.email,t.email) AS display_name,
             CASE WHEN m.role LIKE 'partner_%%' THEN m.role ELSE t.role END AS role,CASE WHEN m.user_id IS NOT NULL THEN
              CASE WHEN m.is_active AND coalesce(u.is_active,false) AND m.role LIKE 'partner_%%' THEN 'active' ELSE 'suspended' END ELSE t.status END AS status,
             %s::text AS scope FROM organization_memberships m FULL JOIN partner_team_members t
              ON t.app_user_id=m.user_id AND t.partner_organization_id=m.organization_id
             LEFT JOIN app_users u ON u.id=coalesce(m.user_id,t.app_user_id)
             WHERE (m.organization_id=%s AND m.role LIKE 'partner_%%') OR t.partner_organization_id=%s
             ORDER BY lower(coalesce(u.email,t.email))""",(p['name'],p['id'],p['id'])).fetchall())
        organizations=list(c.execute('SELECT id::text,name FROM organizations WHERE hooklight_client_visible(id) ORDER BY lower(name),id').fetchall())
    return dict(current_user_id=principal.user_id,review_copy=os.getenv('HOOKLIGHT_AUDIT_QA')=='true',operators=sorted(operators,key=lambda u:(u['display_name'] or u['email']).lower()),partners=partners,roles=ROLES,partner_roles=PARTNER_ROLES,organizations=organizations)

class CreateOperator(BaseModel):
    model_config=ConfigDict(extra='forbid')
    display_name:str=Field(min_length=2,max_length=120)
    email:EmailStr
    role:Role
    password:SecretStr=Field(min_length=8,max_length=128)
    organization_ids:list[UUID]=Field(default_factory=list,max_length=100)
    scope_restricted:bool=False

def scopes(c,role,orgs,restricted):
    orgs=list(dict.fromkeys(str(x) for x in orgs))
    if role=='platform_admin' and (restricted or orgs):raise HTTPException(422,'El rol Administrador tiene alcance general en toda la plataforma.')
    if not restricted and orgs:raise HTTPException(422,'El alcance general no lleva restricciones.')
    if restricted and not orgs:raise HTTPException(422,'Elegí al menos un cliente para restringir el alcance.')
    if c.execute('SELECT count(*) AS n FROM organizations WHERE id=ANY(%s::uuid[]) AND hooklight_client_visible(id)',(orgs,)).fetchone()['n']!=len(orgs):raise HTTPException(422,'Un cliente no está disponible.')
    return orgs

def access_audit(c,p,uid,before,after,action='operator_access_changed'):
    safe=lambda v: {k:v.get(k) for k in ('role','platform_role','platform_operator_active','scope_restricted','scopes','unlimited_product_usage')} if v else {}
    c.execute('''INSERT INTO platform_operation_audit(actor_user_id,actor_email,actor_name,actor_role,actor_kind,action,category,resource_type,resource_id,details)
      SELECT id,email,coalesce(display_name,email),'platform_admin','user',%s,'users','platform_operator',%s,%s::jsonb FROM app_users WHERE id=%s''',
      (action,str(uid),json.dumps(dict(before=safe(before),after=safe(after),
          target_name=(after or before or {}).get('display_name'),target_email=(after or before or {}).get('email'))),p.user_id))

@router.post('/users',status_code=201)
def create_user(payload:CreateOperator,principal=Depends(admin)):
    if os.getenv('HOOKLIGHT_ENVIRONMENT','').lower()!='local':raise HTTPException(409,'El alta en servidor requiere el proveedor de identidad.')
    uid=uuid4();email=str(payload.email).lower();password_hash=hash_password_for_request(payload.password.get_secret_value())
    with cursor(principal,True) as c:
        if c.execute('SELECT 1 FROM app_users WHERE lower(email)=lower(%s)',(email,)).fetchone():raise HTTPException(409,'Ya existe una identidad con ese correo.')
        restricted=payload.scope_restricted if 'scope_restricted' in payload.model_fields_set else bool(payload.organization_ids)
        orgs=scopes(c,payload.role,payload.organization_ids,restricted)
        c.execute('''INSERT INTO app_users(id,oidc_issuer,email,display_name,is_active,local_password_hash,local_password_changed_at,
          platform_role,platform_operator_active,operator_scope_restricted) VALUES(%s,'hooklight-local',%s,%s,true,%s,now(),%s,true,%s)''',
          (uid,email,payload.display_name.strip(),password_hash,payload.role,restricted))
        for oid in orgs:c.execute('INSERT INTO operator_scopes VALUES(%s,%s)',(uid,oid))
        result=operator(c,uid);access_audit(c,principal,uid,None,result,'operator_created')
    return result

class UpdateOperator(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_version:str=Field(pattern='^[a-f0-9]{64}$')
    role:Role|None=None
    active:bool|None=None
    organization_ids:list[UUID]|None=Field(default=None,max_length=100)
    scope_restricted:bool|None=None
    unlimited_product_usage:bool|None=None
    confirmation_token:str|None=Field(default=None,max_length=5000)

class RemoveOperator(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_version:str=Field(pattern='^[a-f0-9]{64}$')
    confirmation:str=Field(min_length=10,max_length=350)
    reason:str=Field(min_length=5,max_length=500)
    confirmation_token:str|None=Field(default=None,max_length=5000)

def digest(payload):return hashlib.sha256(payload.model_dump_json(exclude={'confirmation_token'}).encode()).hexdigest()
def prove(payload,p,uid,kind):
    if not payload.confirmation_token:raise HTTPException(422,'Mantené presionado para confirmar el cambio sensible.')
    try:signed=_verify(payload.confirmation_token,p)
    except Exception as e:raise HTTPException(422,'La confirmación no es válida.') from e
    if signed.get('action')!=kind or signed.get('user_id')!=str(uid) or signed.get('digest')!=digest(payload) or not signed.get('not_before',time.time()+1)<=time.time()<=signed.get('expires',0):raise HTTPException(422,'La confirmación venció o el cambio se modificó. Volvé a mantener presionado.')

@router.post('/users/{user_id}/prepare-access-change')
def prepare_change(user_id:UUID,payload:UpdateOperator|RemoveOperator,principal=Depends(admin)):
    with cursor(principal) as c:
        old=operator(c,user_id)
        if old['version']!=payload.expected_version:raise HTTPException(409,'El acceso cambió. Actualizá antes de guardar.')
    return dict(hold_seconds=2,confirmation_token=_sign(dict(version=1,actor=principal.user_id,action='remove' if isinstance(payload,RemoveOperator) else 'update',user_id=str(user_id),digest=digest(payload),not_before=time.time()+2,expires=time.time()+300)))

def guard(c,p,uid,old,role,active):
    if str(uid)==p.user_id and (not active or role!='platform_admin'):raise HTTPException(409,'No podés quitar tu propio acceso de Administrador.')
    if old['legacy_admin'] and role!='platform_admin':raise HTTPException(409,'Durante la transición se conserva la autoridad administrativa heredada. Podés suspender el acceso operador; cambiar este puesto requiere cerrar la transición.')
    if old['role']=='platform_admin' and (not active or role!='platform_admin'):
        if not c.execute("SELECT 1 FROM app_users WHERE id<>%s AND hooklight_platform_role(id)='platform_admin' LIMIT 1",(uid,)).fetchone():raise HTTPException(409,'Debe quedar al menos un Administrador activo.')

@router.patch('/users/{user_id}')
def update_user(user_id:UUID,payload:UpdateOperator,principal=Depends(admin)):
    prove(payload,principal,user_id,'update')
    with cursor(principal,True) as c:
        old=operator(c,user_id)
        if old['version']!=payload.expected_version:raise HTTPException(409,'El acceso cambió. Actualizá antes de guardar.')
        if all(getattr(payload,k) is None for k in ('role','active','organization_ids','scope_restricted','unlimited_product_usage')):raise HTTPException(422,'No hay cambios solicitados.')
        role=payload.role or old['role'];active=payload.active if payload.active is not None else old['platform_operator_active']
        guard(c,principal,user_id,old,role,active)
        restricted=payload.scope_restricted if payload.scope_restricted is not None else old['scope_restricted']
        # Empty legacy organization_ids is the compatible spelling of general scope.
        if payload.organization_ids is not None and payload.scope_restricted is None:restricted=bool(payload.organization_ids)
        orgs=payload.organization_ids if payload.organization_ids is not None else [s['organization_id'] for s in old['scopes']]
        if not restricted:orgs=[]
        orgs=scopes(c,role,orgs,restricted)
        unlimited=old['unlimited_product_usage'] if payload.unlimited_product_usage is None else payload.unlimited_product_usage
        c.execute('''UPDATE app_users SET platform_role=%s,platform_operator_active=%s,operator_scope_restricted=%s,
            unlimited_product_usage=%s WHERE id=%s''',(role,active,restricted,unlimited and role!='platform_admin',user_id))
        if payload.organization_ids is not None or payload.scope_restricted is not None:
            c.execute('DELETE FROM operator_scopes WHERE user_id=%s',(user_id,))
            for oid in orgs:c.execute('INSERT INTO operator_scopes VALUES(%s,%s)',(user_id,oid))
        result=operator(c,user_id);access_audit(c,principal,user_id,old,result)
    return result

@router.delete('/users/{user_id}')
def remove_user(user_id:UUID,payload:RemoveOperator,principal=Depends(admin)):
    prove(payload,principal,user_id,'remove')
    with cursor(principal,True) as c:
        old=operator(c,user_id)
        if old['version']!=payload.expected_version:raise HTTPException(409,'El acceso cambió. Actualizá antes de eliminar.')
        guard(c,principal,user_id,old,old['role'],False)
        if payload.confirmation!='ELIMINAR '+old['email']:raise HTTPException(422,'Escribí ELIMINAR seguido del correo exacto.')
        if len(payload.reason.strip())<5:raise HTTPException(422,'Indicá el motivo de la eliminación.')
        c.execute('UPDATE app_users SET platform_operator_active=false WHERE id=%s',(user_id,))
        other_access=c.execute("SELECT 1 FROM organization_memberships WHERE user_id=%s AND is_active AND role IN ('member','partner_admin','partner_manager','partner_analyst') LIMIT 1",(user_id,)).fetchone()
        if not other_access:c.execute('UPDATE app_users SET is_active=false,local_password_hash=NULL,local_password_changed_at=now() WHERE id=%s',(user_id,))
        c.execute('INSERT INTO platform_operator_removals(user_id,removed_by,email,reason) VALUES(%s,%s,%s,%s)',(user_id,principal.user_id,old['email'],payload.reason.strip()))
        access_audit(c,principal,user_id,old,dict(old,platform_operator_active=False),'operator_revoked')
    return dict(deleted=True,user_id=str(user_id),history_preserved=True,independent_access_preserved=bool(other_access))

HISTORY="""WITH history AS (
 SELECT 'operation:'||id::text AS id,occurred_at,actor_user_id,actor_email,actor_name,actor_role,actor_kind,
 action,category,resource_type,resource_id,coalesce(organization_id_snapshot,organization_id) AS organization_id,
 organization_name_snapshot,details,request_id::text AS operation_request_id FROM platform_operation_audit
 UNION ALL
 SELECT 'security:'||s.id::text,s.occurred_at,s.actor_user_id,s.actor_email,
 coalesce(nullif(u.display_name,''),s.actor_email),s.actor_role,
 CASE WHEN s.actor_user_id IS NULL THEN 'historical' ELSE 'user' END,s.action,
 CASE WHEN s.action~*'role|user|member' THEN 'users' WHEN s.action~*'reference|brand' THEN 'references'
 WHEN s.action~*'plan|entitlement|product' THEN 'plans' WHEN s.action~*'config|setting' THEN 'configuration' ELSE 'operations' END,
 s.resource_type,s.resource_id,s.organization_id_snapshot,s.organization_name_snapshot,s.details,NULL::text FROM security_audit_logs s LEFT JOIN app_users u ON u.id=s.actor_user_id
 UNION ALL
 SELECT 'partner:'||s.id::text,s.occurred_at,s.actor_user_id,s.actor_email,
 coalesce(nullif(u.display_name,''),s.actor_email),s.actor_role,
 CASE WHEN s.actor_user_id IS NULL THEN 'historical' ELSE 'user' END,s.action,'partners',
 s.resource_type,s.resource_id::text,s.organization_id_snapshot,s.organization_name_snapshot,s.details,NULL::text FROM partner_audit_logs s LEFT JOIN app_users u ON u.id=s.actor_user_id
 UNION ALL
 SELECT 'entitlement:'||a.id::text,a.occurred_at,a.actor_user_id,
 CASE WHEN a.actor_kind='system' THEN 'Sistema' ELSE coalesce(u.email,'Identidad histórica') END,
 CASE WHEN a.actor_kind='system' THEN 'Migración automática P2' ELSE coalesce(nullif(u.display_name,''),u.email) END,
 CASE WHEN a.actor_kind='system' THEN 'system' ELSE 'platform_admin' END,a.actor_kind,
 a.action,'plans','entitlement_subscribers',a.resource,a.organization_id_snapshot,a.organization_name_snapshot,
 jsonb_build_object('before',a.before_value,'after',a.after_value,'reason',a.reason,'migration_key',a.migration_key),NULL::text
 FROM entitlement_audit a LEFT JOIN app_users u ON u.id=a.actor_user_id
 UNION ALL
 SELECT 'catalog:'||a.id::text,a.occurred_at,a.actor_user_id,a.actor_email,
 coalesce(nullif(u.display_name,''),a.actor_email),'platform_admin','user',a.action,'references',
 a.resource_type,a.resource_id,NULL::uuid,NULL::text,a.details,NULL::text
 FROM brand_catalog_events a LEFT JOIN app_users u ON u.id=a.actor_user_id
)"""

def redact(value):
    if isinstance(value,dict):return {k:redact(v) for k,v in value.items() if not re.search(r'password|secret|token|api.?key|authorization',k,re.I)}
    if isinstance(value,list):return [redact(v) for v in value]
    return value

@router.get('/audit')
def audit(category:Literal['all','users','partners','references','plans','configuration','operations']='all',
          user_id:UUID|None=None,limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0),principal=Depends(admin),
          include_automatic:bool=False,actor_kind:Literal['all','user','system','technical','historical']='all',
          date_from:date|None=None,date_to:date|None=None,q:str=Query('',max_length=160),
          grouped:bool=False,role:str|None=Query(None,max_length=80),order:Literal['newest','oldest']='newest'):
    if date_from and date_to and date_from>date_to:
        raise HTTPException(422,'La fecha inicial debe ser anterior o igual a la fecha final.')
    if grouped:
        from .audit_presentation import grouped_audit
        from .canonical_reads import read_cursor
        from .organization_reviews import administrator
        with read_cursor(administrator(principal),'global') as c:
            result=grouped_audit(c,HISTORY,category=category,user_id=user_id,limit=limit,offset=offset,
                include_automatic=include_automatic,actor_kind=actor_kind,date_from=date_from,date_to=date_to,
                q=q,role=role,order=order,redact=redact)
        return dict(result,review_copy=os.getenv('HOOKLIGHT_AUDIT_QA')=='true')

    where=' WHERE (%s=\'all\' OR category=%s) AND (%s::uuid IS NULL OR actor_user_id=%s::uuid)'
    args=[category,category,user_id,user_id]
    # Filtering changes the read projection only. Immutable history and its writers stay intact.
    # An absent historical identity is not assumed to be an automatic process.
    automatic="(coalesce(actor_kind,'') IN ('system','technical') OR coalesce(actor_role,'')='system' OR lower(coalesce(actor_email,'')) IN ('sistema','system'))"
    attention="""(
      details->>'requires_review'='true' OR details->>'requires_attention'='true' OR details->>'needs_review'='true'
      OR details->'after'->>'requires_review'='true' OR details->'after'->>'requires_attention'='true'
      OR details->'after'->>'needs_review'='true'
      OR ARRAY[details->>'state',details->>'status',details->'after'->>'state',details->'after'->>'status']
         && ARRAY['pending_review','review_required','requires_review','requires_attention','attention_required',
                  'failed','failed_or_uncertain','accepted_unconfirmed']
      OR action IN ('live_test_attention','local_real_execution_failed','campaign_automation_failed',
                    'campaign_activation_blocked','workbook_sync_conflict')
      OR action='subscription_migration_auto_assigned'
    )"""
    if not include_automatic:where+=f' AND (NOT {automatic} OR coalesce({attention},false))'
    if actor_kind!='all':where+=' AND actor_kind=%s';args.append(actor_kind)
    if date_from:
        where+=" AND occurred_at >= (%s::date::timestamp AT TIME ZONE 'America/Argentina/Buenos_Aires')";args.append(date_from)
    if date_to:
        where+=" AND occurred_at < ((%s::date+1)::timestamp AT TIME ZONE 'America/Argentina/Buenos_Aires')";args.append(date_to)
    if q.strip():
        # Only searchable display fields: never expose a match against redacted secrets.
        where+=""" AND concat_ws(' ',actor_name,actor_email,action,category,resource_type,resource_id,
          CASE category WHEN 'users' THEN 'Usuarios y roles' WHEN 'partners' THEN 'Partners'
          WHEN 'references' THEN 'Referencias' WHEN 'plans' THEN 'Planes y productos'
          WHEN 'configuration' THEN 'Configuración' ELSE 'Operaciones' END,
          CASE WHEN action='subscription_migration_auto_assigned' THEN 'Asignación automática de plan por migración'
          WHEN resource_type='platform_operator_removals' THEN 'Eliminó un operador'
          WHEN details->'after'->>'decision'='approved' THEN 'Aprobó una referencia'
          WHEN details->'after'->>'decision'='rejected' THEN 'Rechazó una referencia'
          WHEN resource_type='organization_memberships' AND details->'after'->>'is_active'='false' THEN 'Desactivó un acceso'
          WHEN resource_type='organization_memberships' AND details->'before'->>'role' IS NOT NULL
               AND details->'after'->>'role' IS NOT NULL AND details->'before'->>'role'<>details->'after'->>'role' THEN 'Cambió un rol'
          WHEN resource_type='organization_memberships' THEN 'Actualizó un acceso'
          WHEN resource_type='app_users' AND details->>'operation'='INSERT' THEN 'Creó una cuenta'
          WHEN category='plans' THEN 'Actualizó un plan o producto'
          WHEN category='configuration' THEN 'Actualizó configuración' ELSE action END,
          organization_name_snapshot,organization_id::text,details->>'reason',details->'after'->>'reason',details->'after'->>'name',
          details->'after'->>'display_name',details->'after'->>'email',details->'after'->>'role',
          details->'before'->>'name',details->'before'->>'display_name',details->'before'->>'email') ILIKE %s"""
        needle=q.strip().replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
        args.append('%'+needle+'%')
    from .canonical_reads import read_cursor
    from .organization_reviews import administrator
    with read_cursor(administrator(principal),'global') as c:
        total=c.execute(HISTORY+' SELECT count(*) AS n FROM history'+where,args).fetchone()['n']
        rows=list(c.execute(HISTORY+' SELECT history.*,NOT EXISTS(SELECT 1 FROM organizations o WHERE o.id=history.organization_id) AND organization_id IS NOT NULL AS organization_deleted FROM history'+where+' ORDER BY occurred_at DESC,id DESC LIMIT %s OFFSET %s',(*args,limit,offset)).fetchall())
        actors=list(c.execute(HISTORY+''' SELECT actor_user_id::text AS id,max(actor_name) AS name,max(actor_email) AS email
          FROM history WHERE actor_user_id IS NOT NULL GROUP BY actor_user_id ORDER BY max(actor_email)''').fetchall())
    for row in rows:
        row.pop('operation_request_id')
        row['details']=redact(row['details'])
    return dict(review_copy=os.getenv('HOOKLIGHT_AUDIT_QA')=='true',items=rows,total=total,limit=limit,offset=offset,has_more=offset+len(rows)<total,users=actors,
      historical_note='El historial previo conserva la identidad registrada en origen. Los procesos automáticos se identifican como Sistema; una identidad histórica ausente no se atribuye a una persona.')
