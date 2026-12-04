"""Local password recovery. Credentials and capabilities stay outside audit data."""
import hashlib
import html
import logging
import os
import re
import secrets
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.routing import APIRoute
from psycopg.rows import dict_row, tuple_row
from pydantic import EmailStr, Field, SecretStr

from .admin_audit import system_connect as connect
from .account_mail import mail_enabled, send_account_link, send_account_message
from .auth_repository import _context
from .client_report import report_logo
from .domain_contracts import Contract
from .email_transport import capture_email_in_mailpit
from .models import LocalEmailCaptureRequest
from .passwords import hash_password, verify_password
from .rate_limit import client_identifier, rate_limit
from .runtime_config import is_local_environment, operator_password_login_enabled, tracking_base_url
from .verify_repository import content_hash

STATIC = Path(__file__).with_name('static')
PANEL = Literal['partner','operator','account']
PUBLIC_EMAIL_ISSUER = 'hooklight-self-service-email'
OPERATOR_ROLES = {'platform_admin','campaign_manager','approver','analyst'}
PARTNER_ROLES = {'partner_admin','partner_manager','partner_analyst','platform_admin'}
CONFIRMATION = 'Si existe una cuenta asociada a ese correo, vas a recibir un enlace para crear una contraseña nueva.'
INVALID = 'El enlace venció o ya fue usado. Pedí uno nuevo.'
SUPPORT = 'Ante cualquier duda o consulta, respondé este correo y te responderemos en un plazo menor a 24 hs.'
HEADERS = {'Cache-Control':'no-store','Referrer-Policy':'no-referrer'}


class PrivateInputRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def validated(request):
            try:
                return await handler(request)
            except RequestValidationError as exc:
                raise HTTPException(422,'Revisá los datos ingresados.',headers=HEADERS) from exc
        return validated


router = APIRouter(route_class=PrivateInputRoute)
limit_reset = rate_limit(namespace='password-recovery-submit',limit=25,window_seconds=600)
logger = logging.getLogger(__name__)


class RecoveryAccessFilter(logging.Filter):
    def filter(self, record):
        if isinstance(record.args, tuple) and len(record.args) == 5:
            address, method, path, protocol, status = record.args
            path = re.sub(r'/(partner|operator)/recupero/[^?\s]+',r'/\1/recupero/[oculto]',path)
            path = re.sub(r'(/v1/auth/account/oauth/[^/?\s]+/callback)\?[^\s]+',r'\1?[oculto]',path)
            record.args = (address,method,path,protocol,status)
        return True


logging.getLogger('uvicorn.access').addFilter(RecoveryAccessFilter())


class RequestInput(Contract):
    email: EmailStr


class TokenInput(Contract):
    token: str = Field(pattern=r'^[A-Za-z0-9_-]{43}$', repr=False)


class ChangeInput(TokenInput):
    new_password: SecretStr = Field(max_length=128)
    confirmation: SecretStr = Field(max_length=128)


def database():
    return connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row)


def digest(token):
    return hashlib.sha256(token.encode('ascii')).digest()


def enabled(panel):
    # Operativo y Partner comparten la regla: contraseña habilitada y, en el servidor, correo transaccional.
    available = mail_enabled() if panel == 'account' else operator_password_login_enabled()
    if panel != 'account' and not is_local_environment():
        available = available and mail_enabled()
    if not available:
        raise HTTPException(404,'Recupero no disponible en este entorno.')


def eligible(c, user, panel):
    if panel == 'account':
        from .entitlements import personal_membership_in_connection
        return personal_membership_in_connection(c,user['id'],user['email'])
    # Identity resolution shares the authentication context, including current
    # memberships. It expects tuple rows; the other SQL uses named fields.
    c.row_factory, previous = tuple_row, c.row_factory
    try:
        membership = _context(c,user['id'],user['email'],'auto')
    finally:
        c.row_factory = previous
    if not membership:
        return None
    if panel == 'operator':
        return membership if membership.role in OPERATOR_ROLES else None
    if membership.role not in PARTNER_ROLES:
        return None
    c.execute("""SELECT set_config('hooklight.organization_id',%s,true),
      set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind','user',true)""",
      (membership.organization_id or '',str(user['id'])))
    c.execute('SET LOCAL ROLE hooklight_rls_runtime')
    valid = c.execute('SELECT 1 FROM hooklight_partner_portfolios() LIMIT 1').fetchone()
    c.execute('RESET ROLE')
    return membership if valid else None


def increment(c, namespace, key):
    fingerprint = bytes.fromhex(content_hash('password-recovery',namespace,key))
    return c.execute("""INSERT INTO password_recovery_limits(key,window_start,attempts)
      VALUES(%s,clock_timestamp(),1) ON CONFLICT(key) DO UPDATE SET
      attempts=CASE WHEN password_recovery_limits.window_start<=clock_timestamp()-interval '1 hour'
                    THEN 1 ELSE password_recovery_limits.attempts+1 END,
      window_start=CASE WHEN password_recovery_limits.window_start<=clock_timestamp()-interval '1 hour'
                        THEN excluded.window_start ELSE password_recovery_limits.window_start END
      RETURNING attempts""",(fingerprint,)).fetchone()['attempts']


def audit(c, user, membership, panel, action):
    organization_id = membership.organization_id
    if not organization_id and panel != 'account':
        organization_id = c.execute(
            'SELECT organization_id FROM hooklight_operator_organizations(%s,true) LIMIT 1',
            (user['id'],)).fetchone()
    if isinstance(organization_id,dict):
        organization_id = organization_id['organization_id']
    import json
    details = json.dumps({'panel':panel})
    if organization_id and membership.role.startswith('partner_'):
        c.execute("""INSERT INTO partner_audit_logs(id,partner_organization_id,actor_user_id,actor_email,
          actor_role,action,resource_type,resource_id,details)
          VALUES(%s,%s,%s,%s,%s,%s,'user',%s,%s::jsonb)""",
          (uuid4(),organization_id,user['id'],user['email'],membership.role,action,user['id'],details))
    c.execute("""INSERT INTO security_audit_logs(id,organization_id,actor_user_id,actor_email,
      actor_role,action,resource_type,resource_id,details)
      VALUES(%s,%s,%s,%s,%s,%s,'user',%s,%s::jsonb)""",
      (uuid4(),organization_id,user['id'],user['email'],membership.role,action,str(user['id']),details))


def send(panel, email, token):
    if panel == 'account':
        send_account_link(email, fragment='account-reset', token=token, subject='Recuperá tu contraseña de Hooklight',
                          instruction='Abrí este enlace para crear una contraseña nueva.')
        return
    if panel in ('operator', 'partner') and not is_local_environment():
        origin = tracking_base_url().rstrip('/')
        from urllib.parse import urlsplit
        parsed = urlsplit(origin)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
            raise ValueError('Panel password recovery requires a public HTTPS origin')
        send_account_message(email, subject='Recuperá tu contraseña de Hooklight',
            text=f'Abrí este enlace para crear una contraseña nueva.\n\n{origin}/{panel}/recupero#token={token}\n\n'
                 'El enlace vence en 1 hora y sirve una sola vez.\nSi no lo pediste, ignoralo.\n')
        return
    url = html.escape(f'{tracking_base_url()}/{panel}/recupero#token={token}',quote=True)
    name = 'Partner' if panel == 'partner' else 'Panel operativo'
    logo, _ = report_logo()
    logo_svg = f'<img src="{logo}" alt="Hooklight" width="145">' if logo else '<strong>Hooklight</strong>'
    message = f"""<div style="font-family:Arial,sans-serif;max-width:520px;margin:auto;padding:24px">
      {logo_svg}<p><strong>{name}</strong></p><h1>Recuperá tu contraseña</h1>
      <p>Usá este enlace para crear una contraseña nueva.</p>
      <p><a href="{url}" style="background:#086e61;color:white;padding:12px 18px;border-radius:6px;display:inline-block">
      Crear nueva contraseña</a></p><p>El enlace vence en 1 hora y sirve una sola vez.</p>
      <p>Si no lo pediste, ignoralo.</p><p>{SUPPORT}</p></div>"""
    capture_email_in_mailpit(LocalEmailCaptureRequest(delivery_id=uuid4(),from_name='Hooklight',
        from_email='soporte@hooklight.org',to_email=email,subject='Recuperá tu contraseña de Hooklight',
        html_body=message),os.environ.get('HOOKLIGHT_LOCAL_TRANSPORT_TOKEN'))


def issuer_for(panel):
    return PUBLIC_EMAIL_ISSUER if panel == 'account' else 'hooklight-local'


def request_in_background(panel, email, ip):
    try:
        with database() as c:
            c.execute("DELETE FROM password_recovery_tokens WHERE expires_at<now()-interval '1 day'")
            c.execute("DELETE FROM password_recovery_limits WHERE window_start<now()-interval '1 day'")
            namespace = 'account-' if panel == 'account' else ''
            if increment(c,namespace+'ip',ip)>8 or increment(c,namespace+'email',email)>3:
                return
            user = c.execute("""SELECT id,email,local_password_changed_at FROM app_users WHERE lower(email)=%s
              AND is_active AND oidc_issuer=%s AND local_password_hash IS NOT NULL FOR UPDATE""",(email,issuer_for(panel))).fetchone()
            membership = eligible(c,user,panel) if user else None
            if not membership:
                return
            token = secrets.token_urlsafe(32)
            c.execute("""INSERT INTO password_recovery_tokens(digest,user_id,panel,credential_stamp)
              VALUES(%s,%s,%s,%s)""",(digest(token),user['id'],panel,user['local_password_changed_at']))
            audit(c,user,membership,panel,'password_recovery_requested')
        send(panel,user['email'],token)
    except Exception as exc:
        logger.error('No se pudo completar el pedido de recupero (%s).',type(exc).__name__)


@router.post('/v1/password-recovery/{panel}/request')
def request_link(panel: PANEL, payload: RequestInput, request: Request, response: Response, tasks: BackgroundTasks):
    enabled(panel)
    response.headers.update(HEADERS)
    tasks.add_task(request_in_background,panel,str(payload.email).lower(),client_identifier(request))
    return {'message':CONFIRMATION}


def active_token(c, panel, token):
    return c.execute("""SELECT u.id,u.email,u.local_password_hash FROM password_recovery_tokens r
      JOIN app_users u ON u.id=r.user_id
      WHERE r.digest=%s AND r.panel=%s AND r.used_at IS NULL AND r.expires_at>clock_timestamp()
        AND u.is_active AND u.oidc_issuer=%s AND u.local_password_hash IS NOT NULL
        AND u.local_password_changed_at IS NOT DISTINCT FROM r.credential_stamp""",(digest(token),panel,issuer_for(panel))).fetchone()


@router.post('/v1/password-recovery/{panel}/check')
def check(panel: PANEL, payload: TokenInput, response: Response):
    enabled(panel)
    response.headers.update(HEADERS)
    with database() as c:
        if not active_token(c,panel,payload.token):
            raise HTTPException(410,INVALID,headers=HEADERS)
    return {'available':True}


@router.post('/v1/password-recovery/{panel}/change')
def change(panel: PANEL, payload: ChangeInput, request: Request, response: Response):
    enabled(panel)
    limit_reset(request)
    response.headers.update(HEADERS)
    new = payload.new_password.get_secret_value()
    if new != payload.confirmation.get_secret_value():
        raise HTTPException(422,'Las contraseñas nuevas no coinciden.')
    with database() as c:
        user = active_token(c,panel,payload.token)
        if not user:
            raise HTTPException(410,INVALID,headers=HEADERS)
        c.execute('SELECT id FROM app_users WHERE id=%s FOR UPDATE',(user['id'],))
        user = active_token(c,panel,payload.token)
        membership = eligible(c,user,panel) if user else None
        if not membership:
            raise HTTPException(410,INVALID,headers=HEADERS)
        if verify_password(new,user['local_password_hash']):
            raise HTTPException(422,'Elegí una contraseña diferente.')
        try:
            new_hash = hash_password(new)
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc
        c.execute('UPDATE password_recovery_tokens SET used_at=clock_timestamp() WHERE user_id=%s AND used_at IS NULL',(user['id'],))
        c.execute('UPDATE app_users SET local_password_hash=%s,local_password_changed_at=clock_timestamp() WHERE id=%s',
                  (new_hash,user['id']))
        audit(c,user,membership,panel,'password_recovery_changed')
    return {'changed':True}


@router.get('/{panel}/recupero',include_in_schema=False)
@router.get('/{panel}/recupero/{token}',include_in_schema=False)
def recovery_page(panel: PANEL, token: str | None = None):
    if panel == 'account':
        raise HTTPException(404)
    enabled(panel)
    return FileResponse(STATIC/'password-recovery.html',headers=HEADERS)


@router.get('/assets/password-recovery.js',include_in_schema=False)
def recovery_script():
    return FileResponse(STATIC/'password-recovery.js',media_type='text/javascript')


@router.get('/assets/password-recovery.css', include_in_schema=False)
def recovery_styles():
    return FileResponse(STATIC/'password-recovery.css', media_type='text/css')
