"""Durable institutional receipts and portfolio-bound intake links."""
import hashlib
import os
import re
import secrets

from fastapi import HTTPException, Response
from psycopg.rows import dict_row

from .admin_audit import system_connect as connect
from .partner_portfolio import resolve_portfolio
from .partner_repository import PartnerRepositoryError


def store_receipt(connection, identity, document):
    connection.execute("""INSERT INTO institutional_receipt_files(request_id,document)
      VALUES(%s,%s) ON CONFLICT(request_id) DO NOTHING""",(identity,document))
    return connection.execute("SELECT document FROM institutional_receipt_files WHERE request_id=%s",
                              (identity,)).fetchone()['document']


def document_response(document, identity):
    return Response(document,media_type='application/pdf',headers={
        'Content-Disposition': f'attachment; filename="autorizacion-{identity}.pdf"',
        'Cache-Control': 'private, no-store',
    })


def has_receipt(identity):
    return str(identity) in archived_receipt_ids([identity])


def archived_receipt_ids(scoped_ids):
    """Check existence for request IDs already admitted by the caller's scope."""
    if not scoped_ids:
        return set()
    with connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        return {row[0] for row in c.execute(
            'SELECT request_id::text FROM institutional_receipt_files WHERE request_id=ANY(%s::uuid[])',
            ([str(identity) for identity in scoped_ids],),
        )}


def operator_receipt(principal, identity):
    from .institutional_requests import request_detail

    request_detail(principal, identity)
    with connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
        row = c.execute('SELECT document FROM institutional_receipt_files WHERE request_id=%s',(identity,)).fetchone()
    if not row:
        raise HTTPException(404,'Esta autorización no tiene un PDF archivado.')
    return document_response(row['document'],identity)


def issue_link(principal, client_id):
    from .runtime_config import is_local_environment
    if not is_local_environment():
        raise PartnerRepositoryError('El formulario privado de Partner está disponible en LOCAL.',404)
    principal = resolve_portfolio(principal)
    token = secrets.token_urlsafe(32)
    with connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
        c.execute("""SELECT set_config('hooklight.organization_id',%s,true),
                 set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind','user',true)""",
                  (principal.organization_id,principal.user_id))
        c.execute('SET LOCAL ROLE hooklight_rls_runtime')
        row = c.execute('SELECT organization_id FROM hooklight_partner_client_scope(%s)',(client_id,)).fetchone()
        if not row:
            raise PartnerRepositoryError('Vinculá primero la organización cliente.',409)
        c.execute('RESET ROLE')
        c.execute("""INSERT INTO partner_consent_links(token_hash,portfolio_id,client_id,organization_id)
          VALUES(%s,%s,%s,%s)""",(hashlib.sha256(token.encode()).digest(),principal.organization_id,client_id,row['organization_id']))
    return {'path':'/intake/#partner=' + token}


def lock_link(c, token, key, payload):
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):
        raise HTTPException(404,'Este enlace no está disponible.')
    c.execute('RESET ROLE')
    row = c.execute("""SELECT l.*,o.cuit,o.name FROM partner_consent_links l
      JOIN organizations o ON o.id=l.organization_id JOIN partner_clients p ON p.id=l.client_id
        AND p.partner_organization_id=l.portfolio_id AND p.operational_organization_id=l.organization_id
      WHERE l.token_hash=%s AND l.expires_at>now() AND hooklight_client_visible(o.id,false) FOR UPDATE OF l""",
      (hashlib.sha256(token.encode()).digest(),)).fetchone()
    c.execute('SET LOCAL ROLE hooklight_rls_runtime')
    if not row or row['request_id'] not in (None,key):
        raise HTTPException(404,'Este enlace no está disponible.')
    if row['cuit'] and row['cuit'] != payload.organization_cuit:
        raise HTTPException(409,'El CUIT no coincide con el de la organización vinculada.')
    if not row['cuit'] and ' '.join(row['name'].casefold().split()) != ' '.join(payload.organization_name.casefold().split()):
        raise HTTPException(409,'La denominación no coincide con la de la organización vinculada.')
    return row


def finish_receipt(c, identity, document, linked=None):
    c.execute('RESET ROLE')
    archived = store_receipt(c,identity,document)
    if linked:
        c.execute('UPDATE partner_consent_links SET request_id=%s WHERE token_hash=%s',
                  (identity,linked['token_hash']))
    c.execute('SET LOCAL ROLE hooklight_rls_runtime')
    return archived


def partner_receipt(principal, identity, portfolio_id=None):
    if principal.role == 'partner_analyst':
        raise PartnerRepositoryError('Tu rol no puede acceder a autorizaciones.',403)
    principal = resolve_portfolio(principal,portfolio_id)
    with connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
        c.execute("""SELECT set_config('hooklight.organization_id',%s,true),
          set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind',%s,true)""",
          (principal.organization_id,principal.user_id,principal.token_kind))
        c.execute('SET LOCAL ROLE hooklight_rls_runtime')
        row = c.execute("""SELECT a.institutional_request_id FROM partner_client_authorizations a
          JOIN LATERAL hooklight_partner_client_scope(a.client_id) s ON true
          WHERE a.id=%s AND a.partner_organization_id=%s""",(identity,principal.organization_id)).fetchone()
        if not row or not row['institutional_request_id']:
            raise PartnerRepositoryError('Esta autorización no tiene un PDF archivado.',404)
        c.execute('RESET ROLE')
        receipt = c.execute("SELECT document FROM institutional_receipt_files WHERE request_id=%s",
                            (row['institutional_request_id'],)).fetchone()
    if not receipt:
        raise PartnerRepositoryError('Esta autorización no tiene un PDF archivado.',404)
    return document_response(receipt['document'],identity)


def link_authorization(c, identity, organization_id, payload):
    c.execute('RESET ROLE')
    inserted = c.execute("""INSERT INTO partner_client_authorizations(
        id,partner_organization_id,client_id,product_code,authority_name,authority_role,
        authority_email,authorized_scope,status,valid_from,valid_until,institutional_request_id)
      SELECT %s,l.portfolio_id,l.client_id,'simulator',%s,%s,%s,
        'simulacion_controlada_de_phishing','approved',%s,%s,%s
      FROM partner_consent_links l JOIN partner_clients p ON p.id=l.client_id
        AND p.partner_organization_id=l.portfolio_id AND p.operational_organization_id=l.organization_id
      WHERE l.request_id=%s AND l.organization_id=%s""",
      (identity,payload['contact_name'],payload['contact_role'],payload['contact_email'],
       payload['allowed_start_date'],payload['allowed_end_date'],identity,identity,organization_id))
    if not inserted.rowcount:
        raise HTTPException(409,'La vinculación del cliente cambió desde el envío del formulario.')
    c.execute("""INSERT INTO partner_audit_logs(id,partner_organization_id,actor_email,actor_role,action,resource_type,resource_id,details)
      SELECT gen_random_uuid(),portfolio_id,'sistema','platform_admin','partner.authorization.linked','partner_authorization',%s,
        jsonb_build_object('client_id',client_id) FROM partner_consent_links WHERE request_id=%s""",
      (identity,identity))
    c.execute('SET LOCAL ROLE hooklight_rls_runtime')
