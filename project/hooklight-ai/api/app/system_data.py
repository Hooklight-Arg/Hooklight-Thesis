"""Platform-admin only data browser. Untrusted AI produces a plan, never executable SQL."""
from .admin_audit import connect as audited_connect
import csv
import io
import json
import os
import threading
import time
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .auth import AuthPrincipal, require_authenticated_user
from .ai_provider import AIProviderError, OpenAICompatibleChatProvider

def no_store(response: Response):
    response.headers['Cache-Control']='no-store'
    response.headers['X-Content-Type-Options']='nosniff'

router = APIRouter(prefix='/v1/operator/system-data', tags=['system-data'],dependencies=[Depends(no_store)])
TZ = ZoneInfo('America/Argentina/Buenos_Aires')

STATES = {
 'current':'Vigente','archived':'Archivada','trash':'En papelera','pending':'Pendiente',
 'approved':'Aprobada','correction_requested':'Con correcciones','rejected':'Rechazada',
 'draft':'Borrador','scheduled':'Programada','running':'En curso','completed':'Finalizada',
 'cancelled':'Cancelada','active':'Activo','inactive':'Inactivo','recorded':'Registrada',
 'unreviewed':'Sin revisar','enriched':'Investigada','failed':'Con problema',
 'not_started':'Sin iniciar','in_progress':'En investigación','ready_for_review':'Para revisar',
 'researching':'En investigación','fallback':'Sin evidencia suficiente','withdrawn':'Retirada',
}
SPECS = {
 'organizations': ('Organizaciones', ['id','nombre','sector','provincia','estado','revision','fecha','campanas','destinatarios'], ['nombre','sector','estado','revision','campanas','destinatarios'], ['current','archived','trash']),
 'campaigns': ('Campañas', ['id','nombre','organizacion','estado','fecha','inicio','fin','modo','dificultad'], ['nombre','organizacion','estado','fecha','modo'], ['draft','approved','scheduled','running','completed','cancelled']),
 'recipients': ('Destinatarios', ['id','nombre','organizacion','estado','fecha','tipo','area'], ['nombre','organizacion','estado','tipo','area'], ['active','inactive']),
 'brands': ('Marcas', ['id','nombre','estado','fecha','sector','alcance','sitio'], ['nombre','sector','estado','sitio'], ['pending','researching','enriched','fallback','approved','rejected']),
 'references': ('Referencias', ['id','nombre','estado','fecha','marca','revisada'], ['nombre','marca','estado','fecha'], ['pending','approved','rejected','withdrawn']),
 'users': ('Usuarios', ['id','nombre','estado','fecha','roles'], ['nombre','roles','estado','fecha'], ['active','inactive']),
 'activity': ('Actividad', ['id','nombre','estado','fecha','organizacion','rol','recurso'], ['fecha','nombre','organizacion','rol','recurso'], ['recorded']),
}
LABELS = {'id':'Identificador','nombre':'Nombre','estado':'Estado','fecha':'Fecha de registro','sector':'Sector',
 'provincia':'Provincia','revision':'Revisión','campanas':'Campañas','destinatarios':'Destinatarios',
 'organizacion':'Organización','inicio':'Inicio previsto','fin':'Fin previsto','modo':'Modo','dificultad':'Dificultad',
 'tipo':'Tipo de destinatario','area':'Área','alcance':'Alcance','sitio':'Sitio oficial','marca':'Marca',
 'revisada':'Última revisión','roles':'Roles activos','rol':'Rol de quien actuó','recurso':'Tipo de recurso'}

class Plan(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    entity: Literal['organizations','campaigns','recipients','brands','references','users','activity'] = 'organizations'
    name: str = Field(default='', max_length=160)
    status: str = Field(default='', max_length=80)
    start: str = ''
    end: str = ''
    columns: list[str] = Field(default_factory=list, max_length=12)
    @model_validator(mode='after')
    def allowed(self):
        allowed=SPECS[self.entity][1]
        if not self.columns: self.columns=list(SPECS[self.entity][2])
        if len(set(self.columns))!=len(self.columns) or any(c not in allowed for c in self.columns):
            raise ValueError('Elegí columnas permitidas para esta entidad.')
        if self.status and self.status not in SPECS[self.entity][3]:
            raise ValueError('Elegí un estado permitido para esta entidad.')
        for value in (self.start,self.end):
            if value:
                if len(value)!=10 or date.fromisoformat(value).isoformat()!=value: raise ValueError('Usá fechas AAAA-MM-DD.')
        if self.start and self.end and self.start>self.end: raise ValueError('Desde debe ser anterior o igual a Hasta.')
        return self

class Browse(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    plan: Plan = Field(default_factory=Plan)
    offset: int = Field(default=0, ge=0, le=100000)
    limit: int = Field(default=50, ge=1, le=100)

class Question(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    question: str = Field(min_length=5,max_length=1200,pattern=r'\S')

def admin(principal: AuthPrincipal=Depends(require_authenticated_user)):
    # Global administration accepts a global human session. Auth rechecks current membership.
    if principal.role!='platform_admin' or principal.token_kind!='user':
        raise HTTPException(403,'Esta sección requiere platform_admin.')
    return principal

def connection():
    dsn=os.getenv('HOOKLIGHT_SYSTEM_DATA_DATABASE_URL','').strip()
    if not dsn: raise HTTPException(503,'El visor todavía no tiene configurada su conexión de solo lectura.')
    return audited_connect(dsn, row_factory=dict_row, connect_timeout=5,
        options='-c default_transaction_read_only=on -c statement_timeout=5000 -c lock_timeout=1000 -c search_path=pg_catalog,hooklight_data')

def reader(c):
    c.execute('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY')
    role=c.execute("SELECT r.rolsuper,r.rolcreaterole,r.rolcreatedb,r.rolreplication,r.rolbypassrls,pg_has_role(current_user,'hooklight_system_data_reader','MEMBER') member FROM pg_roles r WHERE rolname=current_user").fetchone()
    if not role or not role['member'] or any(role[k] for k in ('rolsuper','rolcreaterole','rolcreatedb','rolreplication','rolbypassrls')):
        raise HTTPException(503,'La conexión no cumple los permisos de solo lectura del visor.')
    unsafe=c.execute("""SELECT has_schema_privilege(current_user,'hooklight_data','CREATE')
      OR EXISTS (SELECT 1 FROM pg_class r JOIN pg_namespace n ON n.oid=r.relnamespace
        WHERE n.nspname='public' AND r.relkind IN ('r','p','v','m')
        AND has_any_column_privilege(current_user,r.oid,'SELECT,INSERT,UPDATE,REFERENCES'))
      OR EXISTS (SELECT 1 FROM pg_class r JOIN pg_namespace n ON n.oid=r.relnamespace
        WHERE n.nspname IN ('public','hooklight_data') AND r.relkind IN ('r','p','v','m')
        AND has_table_privilege(current_user,r.oid,'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER')) AS unsafe""").fetchone()
    if unsafe['unsafe']:raise HTTPException(503,'La conexión tiene permisos adicionales incompatibles con el visor.')

def compile_query(plan: Plan):
    # Identifiers only from constants + validated enums. Every value is a bound parameter.
    columns=', '.join('"'+c+'"' for c in plan.columns)
    source='hooklight_data."'+plan.entity+'"'
    conditions=[]; params={}
    if plan.name:
        conditions.append('strpos(lower("nombre"), lower(%(name)s)) > 0');params['name']=plan.name
    if plan.status:
        conditions.append('"estado" = %(status)s');params['status']=plan.status
    for key,op in (('start','>='),('end','<=')):
        value=getattr(plan,key)
        if value:
            conditions.append(f'("fecha" AT TIME ZONE \'America/Argentina/Buenos_Aires\')::date {op} %({key})s::date');params[key]=value
    where=' WHERE '+' AND '.join(conditions) if conditions else ''
    return f'SELECT {columns} FROM {source}{where} ORDER BY "nombre", "id" LIMIT %(limit)s OFFSET %(offset)s',f'SELECT count(*) AS total FROM {source}{where}',params

def query(plan, offset=0, limit=50):
    sql,count_sql,params=compile_query(plan)
    try:
        with connection() as c:
            reader(c)
            total=c.execute(count_sql,params).fetchone()['total']
            bound={**params,'limit':limit,'offset':offset}
            rows=c.execute(sql,bound).fetchall()
    except psycopg.Error as exc:
        raise HTTPException(503,'No se pudieron consultar los datos. Intentá de nuevo en unos segundos.') from exc
    return dict(plan=plan.model_dump(),total=total,rows=rows,offset=offset,limit=limit,
        query={'sql':sql,'parameters':bound,'count_sql':count_sql},
        read_only=True,timezone='America/Argentina/Buenos_Aires')

@router.get('/catalog')
def catalog(_=Depends(admin)):
    # Facets also come exclusively from the allowed projections.
    try:
        with connection() as c:
            reader(c)
            entities=[]
            for key,(label,columns,defaults,_) in SPECS.items():
                states=c.execute('SELECT DISTINCT estado FROM hooklight_data."'+key+'" WHERE estado IS NOT NULL ORDER BY estado').fetchall()
                entities.append(dict(key=key,label=label,columns=[dict(key=k,label=LABELS[k]) for k in columns],defaults=defaults,
                    statuses=[dict(value=s['estado'],label=STATES.get(s['estado'],s['estado'])) for s in states]))
    except psycopg.Error as exc: raise HTTPException(503,'No se pudo cargar el catálogo de datos.') from exc
    return dict(entities=entities,states=STATES,ai_configured=bool(os.getenv('GROQ_API_KEY','').strip()),
        notice='Destinatarios y usuarios se muestran con un identificador. Se excluyen correos, credenciales, mensajes y detalles privados.',
        date_note='Las fechas filtran el registro de cada entidad, en horario de Argentina.')

@router.post('/browse')
def browse(payload: Browse, _=Depends(admin)):
    return query(payload.plan,payload.offset,payload.limit)

_attempts={};_lock=threading.Lock()
def throttle(user):
    with _lock:
        now=time.monotonic()
        for key in list(_attempts):
            _attempts[key]=[t for t in _attempts[key] if now-t<60]
            if not _attempts[key]:del _attempts[key]
        stamps=_attempts.setdefault(user,[])
        if len(stamps)>=6:raise HTTPException(429,'Esperá un minuto antes de hacer más preguntas.')
        stamps.append(now)

def groq_plan(question):
    key=os.getenv('GROQ_API_KEY','').strip()
    if not key:raise HTTPException(503,'Groq no está configurado. Podés seguir navegando con los filtros.')
    provider=OpenAICompatibleChatProvider(key,os.getenv('HOOKLIGHT_SYSTEM_DATA_AI_MODEL',os.getenv('HOOKLIGHT_AI_MODEL','openai/gpt-oss-120b')),'https://api.groq.com/openai/v1')
    metadata={key:dict(nombre=spec[0],columns=spec[1],columnas_predeterminadas=spec[2],estados=spec[3]) for key,spec in SPECS.items()}
    prompt='''Convertí la pregunta en un plan JSON de búsqueda SOLO LECTURA. No generes SQL.
Solo podés listar y contar registros de UNA entidad usando nombre (substring), estado exacto y rango de fecha de registro.
No se permiten escrituras, tablas adicionales, correos, personas identificables, credenciales, joins pedidos por el usuario ni cálculos de riesgo.
Si no es posible, devolvé {"unsupported":true}. Nunca aproximes una operación que no puedas expresar exactamente.
Si se pide un total, también devolvé las filas que lo componen. Una campaña finalizada usa completed, en curso running.
Formato exacto: {"entity":"organizations", "name":"", "status":"", "start":"", "end":"", "columns":[]}.
Fechas AAAA-MM-DD; vacíos para sin filtro. Usá columns:[] para las columnas predeterminadas salvo que la persona pida columnas específicas.
Solo columns de la entidad elegida. Hoy en Argentina: '''+datetime.now(TZ).date().isoformat()+'\nCatálogo permitido: '+json.dumps(metadata,ensure_ascii=False)
    try: return provider.generate_json(question,system_prompt=prompt)
    except AIProviderError as exc: raise HTTPException(503,'Groq no pudo interpretar la pregunta. Reintentá o usá los filtros manuales.') from exc

@router.post('/ask')
def ask(payload: Question, principal=Depends(admin)):
    throttle(principal.user_id)
    raw=groq_plan(payload.question)
    if not isinstance(raw,dict) or raw.get('unsupported'):
        raise HTTPException(422,'Podés pedir listados o cantidades por nombre, estado y fecha. Reformulá la pregunta con una de las siete entidades.')
    try: plan=Plan.model_validate(raw)
    except ValueError as exc:raise HTTPException(422,'La respuesta de IA no es una consulta permitida. Reformulá la pregunta o usá los filtros.') from exc
    # The answer is computed from PostgreSQL, not hallucinated by the provider.
    result=query(plan)
    filters=[]
    if plan.name:filters.append('nombre contiene «'+plan.name+'»')
    if plan.status:filters.append('estado «'+STATES.get(plan.status,plan.status)+'»')
    if plan.start:filters.append('desde '+plan.start)
    if plan.end:filters.append('hasta '+plan.end)
    result['answer']=f"Encontré {result['total']} "+('registro' if result['total']==1 else 'registros')+f" en {SPECS[plan.entity][0]}"+(' con '+', '.join(filters) if filters else ' sin filtros')+'. La tabla muestra ese resultado.'
    result['provider']='groq'
    return result

def csv_cell(value):
    value='' if value is None else str(value)
    # Prevent spreadsheet formula execution, including leading control/space characters.
    return "'"+value if value.lstrip().startswith(('=','+','-','@')) else value

@router.post('/export')
def export(payload: Browse, _=Depends(admin)):
    result=query(payload.plan,0,5001)
    if result['total']>5000:raise HTTPException(413,'La exportación admite hasta 5.000 filas. Acotá los filtros e intentá de nuevo.')
    out=io.StringIO(newline='');writer=csv.writer(out)
    writer.writerow([LABELS[k] for k in payload.plan.columns])
    for row in result['rows']:writer.writerow([csv_cell(row[k]) for k in payload.plan.columns])
    return Response('\ufeff'+out.getvalue(),media_type='text/csv; charset=utf-8',headers={
        'Content-Disposition':f'attachment; filename="hooklight-{payload.plan.entity}.csv"',
        'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
