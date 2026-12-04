"""Private LOCAL intake drafts. Identity is an index; the emailed code grants access."""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
from datetime import datetime, timezone
from email.message import EmailMessage
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import EmailStr, Field, field_validator, model_validator

from .administrative_notifications import connection
from .domain_contracts import Contract
from .rate_limit import rate_limit
from .runtime_config import (is_local_environment, campaign_runtime_enabled,
                             production_campaigns_enabled, production_tracking_origin_ready)

def retention_days():
    value=int(os.getenv('HOOKLIGHT_DRAFT_RETENTION_DAYS','14'))
    if not 1<=value<=36500:raise ValueError('HOOKLIGHT_DRAFT_RETENTION_DAYS debe estar entre 1 y 36500 días.')
    return value
COOKIE = 'hooklight_intake_draft'
logger = logging.getLogger(__name__)
limited = rate_limit(namespace='intake-draft', limit=30, window_seconds=300)
email_limited = rate_limit(namespace='intake-draft-email', limit=5, window_seconds=900)
FIELDS = {'organization_cuit','organization_locality','multiple_sites','organization_name','organization_sector','organization_country','organization_province',
          'organization_department','contact_name','contact_role','contact_email','contact_phone',
          'email_setup_type','recipient_mode','participant_source','allowed_start_date','allowed_end_date','campaign_goal','campaign_difficulty'}


class Snapshot(Contract):
    version: int = Field(default=1, ge=1, le=2)
    sites: list[dict] = Field(default_factory=list, max_length=100)
    multipleSites: bool = False
    savedAt: str = Field(default='', max_length=50)
    fields: dict[str, str]
    sector: str = Field(default='', max_length=200)
    otherSector: str = Field(default='', max_length=200)
    participants: list[dict] = Field(default_factory=list, max_length=1000)
    mailboxes: list[dict] = Field(default_factory=list, max_length=1000)
    domains: list[str] = Field(default_factory=list, max_length=100)
    importedParticipants: list[dict] = Field(default_factory=list, max_length=1000)
    selectedBrands: list[str] = Field(default_factory=list, max_length=500)
    customSystems: list[str] = Field(default_factory=list, max_length=500)
    organizationLogo: str | None = Field(default=None, max_length=96000)
    customSystemName: str = Field(default='', max_length=200)
    systemSearch: str = Field(default='', max_length=200)
    # Invitación de empresa (B2): viaja con el borrador para no perder a quien invitó
    # si se retoma desde otro dispositivo. El código del borrador ya protege su acceso.
    invitation: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{43}$')

    @field_validator('fields')
    @classmethod
    def fields_only(cls, values):
        if not set(values) <= FIELDS or any(len(v)>2000 for v in values.values()):
            raise ValueError('El borrador contiene campos no admitidos. No se guardan firmas ni consentimiento.')
        return values

    @field_validator('organizationLogo')
    @classmethod
    def logo(cls, value):
        from .organization_logos import normalize_logo
        return normalize_logo(value)

    @model_validator(mode='after')
    def bounded_values(self):
        # Partial rows are intentional: a draft may be incomplete, never signed.
        groups = [(self.sites, {'id','name','country','province','department','locality'}),
                  (self.participants, {'first_name','last_name','email','area','role','age','location','site_id'}),
                  (self.importedParticipants, {'first_name','last_name','email','area','role','age','location','site_id','site_name','source_row','source_file'}),
                  (self.mailboxes, {'label','email','area','usage_scope','estimated_users','location','site_id'})]
        for rows, keys in groups:
            for row in rows:
                if not row.keys() <= keys or any(v is not None and (type(v) not in (str,int) or len(str(v))>2000) for v in row.values()):
                    raise ValueError('El borrador contiene una fila no admitida.')
        if any(len(v)>253 for v in self.domains) or any(len(v)>200 for v in self.selectedBrands+self.customSystems):
            raise ValueError('El borrador excede el tamaño permitido.')
        if len(self.model_dump_json().encode())>2_900_000:
            raise ValueError('El borrador excede el tamaño permitido.')
        return self


class Identity(Contract):
    organization: str = Field(min_length=1, max_length=200)
    email: EmailStr

    @field_validator('organization')
    @classmethod
    def organization_name(cls, value):
        value=' '.join(value.split())
        if not value:raise ValueError('Complete la organización.')
        return value


class SaveDraft(Identity):
    snapshot: Snapshot
    expected_version: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def same_identity(self):
        fields=self.snapshot.fields
        if identity_key(fields.get('organization_name',''))!=identity_key(self.organization) or fields.get('contact_email','').strip().lower()!=str(self.email).lower():
            raise ValueError('La organización y el responsable deben coincidir con el formulario.')
        return self


class ResumeDraft(Contract):
    code: str = Field(min_length=20, max_length=150)


def identity_key(value):
    return ' '.join(value.split()).lower()


def require_local():
    if not campaign_runtime_enabled():raise HTTPException(404)


def require_same_origin(request: Request):
    # Cookies are HttpOnly + SameSite=strict; reject cross-origin writes as well.
    origin=request.headers.get('origin')
    expected=str(request.base_url).rstrip('/')
    if production_campaigns_enabled():
        # Caddy terminates TLS; Uvicorn intentionally ignores proxy headers.
        # Trust the configured, validated origin rather than client-supplied headers.
        if not production_tracking_origin_ready():raise HTTPException(403)
        expected=os.environ['HOOKLIGHT_PUBLIC_BASE_URL'].strip().rstrip('/')
    if origin and origin.rstrip('/')!=expected:
        raise HTTPException(403,'Abra el formulario desde el mismo servidor.')


def code_for(conn, identity):
    secret=bytes(conn.execute('SELECT secret FROM intake_draft_keys WHERE id').fetchone()['secret'])
    value=UUID(str(identity)).hex
    signature=base64.urlsafe_b64encode(hmac.new(secret,('intake-draft:'+value).encode(),hashlib.sha256).digest()).decode().rstrip('=')
    return value+'.'+signature


def authorized(conn, code, *, lock=False):
    if not code or not re.fullmatch(r'[a-f0-9]{32}\.[A-Za-z0-9_-]{43}',code):return None
    identity=UUID(hex=code[:32])
    if not hmac.compare_digest(code_for(conn,identity),code):return None
    return conn.execute('SELECT * FROM intake_drafts WHERE id=%s AND expires_at>now()'+(' FOR UPDATE' if lock else ''),(identity,)).fetchone()


def purge(conn):
    # This table contains unsigned drafts only. Signed requests, approved content,
    # schedules and simulation deliveries live in other tables.
    return conn.execute("DELETE FROM intake_drafts WHERE expires_at<=now() OR updated_at<=now()-%s*interval '1 day'",(retention_days(),)).rowcount


def metadata(row):
    return {'exists':True,'updated_at':row['updated_at'].isoformat(),'expires_at':row['expires_at'].isoformat(),
            'version':row['version'],'retention_days':retention_days()}


def cookie(response, request, code):
    response.set_cookie(COOKIE,code,max_age=retention_days()*86400,httponly=True,
                        secure=request.url.scheme=='https',samesite='strict',path='/intake')


def draft_message(row, code):
    # The code works on any device that can reach the same LOCAL backend. No roster in mail.
    base=os.getenv('HOOKLIGHT_LOCAL_BASE_URL','http://127.0.0.1:8010').rstrip('/')
    msg=EmailMessage()
    msg['From']='Equipo de Hooklight <no-reply@mg.hooklight.org>'
    msg['To']=row['responsible_email']
    msg['Subject']='Continuar el formulario de autorización de Hooklight'
    msg.set_content('Guardó un borrador del formulario de autorización.\n\n'
        f'Para continuar: {base}/intake/#draft={code}\n\n'
        f'Código privado: {code}\n\n'
        'También puede abrir /intake/resume en el servidor de Hooklight e ingresar el código desde otro navegador o dispositivo con acceso a ese servidor.\n'
        'El borrador incluye los destinatarios y no es una autorización válida hasta revisarse, firmarse y enviarse. '
        f'Se elimina al enviar la autorización o tras {retention_days()} días sin guardar cambios. '
        'No comparta este enlace ni el código: permiten acceder al borrador.\n\nEquipo de Hooklight')
    return msg


def deliver_code(identity):
    """LOCAL capture transport, separate from campaign mode; no external provider traffic."""
    import smtplib
    # This feature does not inherit the current campaign Mailgun transport.
    host=os.getenv('HOOKLIGHT_MAILPIT_HOST','mailpit').strip()
    if not is_local_environment() or host not in {'mailpit','localhost','127.0.0.1','::1'}:return 'unavailable'
    try:
        with smtplib.SMTP(host,int(os.getenv('HOOKLIGHT_MAILPIT_PORT','1025')),timeout=10) as smtp:
            smtp.ehlo_or_helo_if_needed()
            if smtp.noop()[0]!=250:return 'unavailable'
            with connection() as conn:
                row=conn.execute('SELECT * FROM intake_drafts WHERE id=%s AND expires_at>now() FOR UPDATE',(identity,)).fetchone()
                if not row:return 'unavailable'
                if row['last_email_at'] and (datetime.now(timezone.utc)-row['last_email_at']).total_seconds()<300:
                    return row['email_state'] or 'unavailable'
                msg=draft_message(row,code_for(conn,identity))
                conn.execute("UPDATE intake_drafts SET last_email_at=now(),email_state='sending' WHERE id=%s",(identity,))
            try:
                rejected=smtp.send_message(msg)
                state='uncertain' if rejected else 'sent'
            except Exception:state='uncertain'
    except Exception:
        state='unavailable'
    with connection() as conn:
        conn.execute('UPDATE intake_drafts SET email_state=%s WHERE id=%s',(state,identity))
    return state


router=APIRouter(prefix='/intake/drafts',dependencies=[Depends(require_local)],include_in_schema=False)


@router.get('')
def current(request:Request,response:Response,load:bool=False,x_hooklight_draft_code:str|None=Header(default=None)):
    response.headers['Cache-Control']='no-store'
    with connection() as conn:
        purge(conn)
        # Bind an explicit browser reference to its signed token. Never fall back
        # to a different tab's cookie when an explicit token was rejected.
        row=authorized(conn,x_hooklight_draft_code if x_hooklight_draft_code is not None else request.cookies.get(COOKIE))
        if not row:return {'exists':False}
        return {**metadata(row),**({'snapshot':row['snapshot']} if load else {})}


@router.post('',dependencies=[Depends(limited),Depends(require_same_origin)])
def save(payload:SaveDraft,request:Request,response:Response):
    response.headers['Cache-Control']='no-store'
    key,email=identity_key(payload.organization),str(payload.email).lower()
    with connection() as conn:
        purge(conn)
        # Serialize creation/update by identity, including requests from different devices.
        conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(key+'\n'+email,))
        existing=conn.execute('SELECT * FROM intake_drafts WHERE organization_key=%s AND responsible_email=%s FOR UPDATE',(key,email)).fetchone()
        active=authorized(conn,request.cookies.get(COOKIE),lock=True)
        if existing:
            if not active or active['id']!=existing['id']:
                raise HTTPException(409,'Para continuar con esta organización y responsable, recupere el enlace privado enviado por correo. No se reemplazaron los datos guardados.')
            if payload.expected_version!=existing['version']:
                raise HTTPException(409,'El borrador cambió en otra pestaña o dispositivo. Retómelo antes de guardar para evitar perder esos cambios.')
            row=conn.execute("UPDATE intake_drafts SET snapshot=%s::jsonb,version=version+1,updated_at=now(),expires_at=now()+%s*interval '1 day' WHERE id=%s RETURNING *",
                (payload.snapshot.model_dump_json(),retention_days(),existing['id'])).fetchone()
        else:
            row=conn.execute("INSERT INTO intake_drafts(organization_key,responsible_email,snapshot,expires_at) VALUES(%s,%s,%s::jsonb,now()+%s*interval '1 day') RETURNING *",
                (key,email,payload.snapshot.model_dump_json(),retention_days())).fetchone()
        code=code_for(conn,row['id'])
    cookie(response,request,code)
    try:state=deliver_code(row['id'])
    except Exception:
        # Saving is already durable: always return the private recovery code.
        # A notification failure must not turn this into an unconfirmed save.
        logger.warning('Borrador guardado; no se pudo confirmar el correo de recuperación.')
        state='uncertain'
    return {**metadata(row),'email_state':state,'email_transport':'mailpit','resume_code':code}


@router.post('/recover',dependencies=[Depends(email_limited),Depends(require_same_origin)])
def recover(payload:Identity,response:Response):
    response.headers['Cache-Control']='no-store'
    with connection() as conn:
        purge(conn)
        row=conn.execute('SELECT id FROM intake_drafts WHERE organization_key=%s AND responsible_email=%s',
                         (identity_key(payload.organization),str(payload.email).lower())).fetchone()
    if row:
        try:deliver_code(row['id'])
        except Exception:logger.warning('No se pudo confirmar el correo de recuperación solicitado.')
    # Do not disclose existence, date, roster or access code to an unverified caller.
    return {'message':'Si hay un borrador vigente, enviaremos su enlace y código privados al correo del responsable.'}


@router.post('/resume',dependencies=[Depends(limited),Depends(require_same_origin)])
def resume(payload:ResumeDraft,request:Request,response:Response):
    response.headers['Cache-Control']='no-store'
    with connection() as conn:
        purge(conn)
        row=authorized(conn,payload.code)
        if not row:raise HTTPException(404,'El borrador no está disponible: el código es incorrecto, venció o ya fue enviado o descartado.')
    cookie(response,request,payload.code)
    return metadata(row)


@router.delete('',dependencies=[Depends(limited),Depends(require_same_origin)])
def discard(request:Request,response:Response,x_hooklight_draft_code:str|None=Header(default=None)):
    with connection() as conn:
        purge(conn)
        row=authorized(conn,x_hooklight_draft_code if x_hooklight_draft_code is not None else request.cookies.get(COOKIE),lock=True)
        if row:conn.execute('DELETE FROM intake_drafts WHERE id=%s',(row['id'],))
    response.delete_cookie(COOKIE,path='/intake')
    response.headers['Cache-Control']='no-store'
    return {'deleted':True}


async def run_expiry_worker(stop):
    while not stop.is_set():
        try:
            await asyncio.to_thread(expire)
        except Exception:logger.warning('No se pudo ejecutar la limpieza de borradores; se reintentará sin enviar correos.')
        try:await asyncio.wait_for(stop.wait(),timeout=300)
        except asyncio.TimeoutError:pass


def expire():
    with connection() as conn:purge(conn)
