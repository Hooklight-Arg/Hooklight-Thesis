from .platform_settings import runtime_value
"""Persisted LOCAL recipient permission. Permission never authorizes delivery."""
from .admin_audit import system_connect as audited_connect
import os
from contextlib import contextmanager
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import EmailStr, Field

from .auth import AuthPrincipal, require_authenticated_user
from .domain_contracts import Contract, document_hash
from .operator_repository import OperatorRepositoryError
from .runtime_config import is_local_environment, campaign_runtime_enabled


class AuthorizationInput(Contract):
    email: EmailStr
    active: bool
    expected_version: int = Field(ge=0, strict=True)
    idempotency_key: UUID
    notes: str = Field(min_length=1, max_length=1000)


def require_local_admin(principal: AuthPrincipal = Depends(require_authenticated_user)):
    if not campaign_runtime_enabled():
        raise OperatorRepositoryError('Disponible sólo en LOCAL.', status_code=404)
    if principal.token_kind != 'user' or principal.role != 'platform_admin':
        raise OperatorRepositoryError('Se requiere un platform_admin humano.', status_code=403)
    return principal


@contextmanager
def registry_cursor(principal=None):
    if not campaign_runtime_enabled():
        raise OperatorRepositoryError('Disponible sólo en LOCAL.', status_code=404)
    import psycopg
    from psycopg.rows import dict_row
    try:
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as conn:
            conn.execute('SET LOCAL ROLE hooklight_rls_runtime')
            if principal:
                conn.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind','user',true),set_config('hooklight.read_scope','global',true)", (principal.user_id,))
            yield conn.cursor()
    except OperatorRepositoryError:
        raise
    except Exception as exc:
        status = {'42501':403, '40001':409, '23505':409, '22023':422}.get(getattr(exc, 'sqlstate', None), 503)
        raise OperatorRepositoryError('No se confirmó la autorización LOCAL. Actualizá el estado y reintentá.', status_code=status) from exc


def require_authorized_address(cursor, email):
    cursor.execute('SELECT hooklight_local_address_authorized(%s) AS allowed', (str(email).strip().lower(),))
    if not cursor.fetchone()['allowed']:
        raise OperatorRepositoryError('Correo no autorizado para pruebas LOCAL: '+str(email)+'. Autorizalo en Administración → Configuración.', status_code=422)


def is_fictional_address(email):
    domain = str(email).rsplit('@', 1)[-1].lower()
    return any(domain == root or domain.endswith('.'+root) for root in ('example.org','example.com','example.net'))


def authorize_request_addresses(cursor, payload):
    emails = [str(payload.contact_email), *[str(p.email) for p in payload.participants], *[str(p.email) for p in payload.shared_mailboxes]]
    for email in sorted(set(emails)):
        if not is_fictional_address(email):
            require_authorized_address(cursor, email)
    # A real corporate domain is metadata, never permission for all its addresses.
    real_domains = {email.rsplit('@',1)[1].lower() for email in emails if not is_fictional_address(email)}
    for domain in payload.organization_domains:
        if not is_fictional_address('test@'+domain) and domain.lower() not in real_domains:
            raise OperatorRepositoryError('El dominio real debe corresponder a una dirección autorizada de esta solicitud.', status_code=422)


def list_authorizations(principal, limit=30, offset=0):
    require_local_admin(principal)
    with registry_cursor(principal) as cur:
        cur.execute('SELECT count(*) AS n FROM local_test_email_authorizations')
        total = cur.fetchone()['n']
        cur.execute('SELECT email,active,version,updated_at FROM local_test_email_authorizations ORDER BY email LIMIT %s OFFSET %s', (limit,offset))
        items = cur.fetchall()
        cur.execute('SELECT email,active,notes,actor_user_id::text,created_at FROM local_test_email_authorization_events ORDER BY created_at DESC,id DESC LIMIT 50')
        history = cur.fetchall()
    from .runtime_config import hooklight_mode
    return {'items':items,'history':history,'total':total,'has_more':offset+limit<total,
        'runtime_mode':hooklight_mode(),'real_send_enabled':runtime_value('HOOKLIGHT_LIVE_TEST_SEND_ENABLED')=='true'}


def change_authorization(principal, payload):
    require_local_admin(principal)
    normalized = payload.model_copy(update={'email':str(payload.email).strip().lower(),'notes':payload.notes.strip()})
    if not normalized.notes:
        raise OperatorRepositoryError('Indicá el motivo de la autorización o desactivación.',status_code=422)
    with registry_cursor(principal) as cur:
        cur.execute('SELECT hooklight_change_local_test_authorization(%s,%s,%s,%s,%s,%s,%s,%s) AS result',
            (principal.user_id,normalized.email,normalized.active,normalized.expected_version,normalized.idempotency_key,
             document_hash('local_test_authorization',normalized),normalized.notes,'local'))
        return cur.fetchone()['result']


router = APIRouter(prefix='/v1/operator/local/authorized-tests',tags=['LOCAL authorized tests'])


@router.get('')
def read_authorizations(limit: int=Query(30,ge=1,le=100),offset: int=Query(0,ge=0),principal: AuthPrincipal=Depends(require_authenticated_user)):
    from .main import _operator_result
    return _operator_result(lambda:list_authorizations(principal,limit,offset))


@router.put('')
def update_authorization(payload: AuthorizationInput,principal: AuthPrincipal=Depends(require_authenticated_user)):
    from .main import _operator_result
    return _operator_result(lambda:change_authorization(principal,payload))
