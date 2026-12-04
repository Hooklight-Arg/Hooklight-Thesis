"""Product workspace and isolated client support for platform operators."""
import json
import os
import re
from contextlib import contextmanager
from uuid import UUID, uuid4

from .admin_audit import system_connect as connect

ORGANIZATION_ID = '5241b34f-8cf7-5b66-8066-86ea741e0280'
ROLES = {'platform_admin':'Administrador','campaign_manager':'Gerente de campañas',
         'approver':'Aprobador','analyst':'Analista'}
PRODUCTS = ('academy', 'guard', 'verify')


def name(role):
    return f'Equipo Hooklight · {ROLES[role]}'


def is_internal(organization_id):
    return organization_id is not None and str(organization_id) == ORGANIZATION_ID


def allows(method, path):
    if method in {'GET','HEAD'}:
        return path in {'/v1/auth/me','/v1/entitlements/me',
                        '/v1/subscriber/contexts','/v1/guard/status','/v1/verify/quota','/v1/subscriber/academy/path'}
    return method=='POST' and (path in {'/v1/auth/context/internal-products','/v1/auth/context/team-support',
        '/v1/emails/analyze','/v1/verify/consultations'} or
        re.fullmatch(r'/v1/subscriber/academy/lessons/[a-z0-9-]+/attempts',path) is not None)


def membership(connection, user_id, email):
    from .auth_repository import Membership

    row = connection.execute('SELECT hooklight_internal_product_organization(%s::uuid), hooklight_platform_role(%s::uuid)', (user_id,user_id)).fetchone()
    if row[0] is None:
        return None
    return Membership(str(user_id), email, str(row[0]), name(row[1]), row[1], True)


def resolve(user_id, email):
    with connect(os.environ['HOOKLIGHT_DATABASE_URL']) as connection:
        connection.read_only = True
        return membership(connection, user_id, email)


def audit(connection, actor, action, product=None):
    if actor.role not in ROLES or not actor.organization_id:
        return
    details = {'scope': 'internal' if is_internal(actor.organization_id) else 'client_support'}
    if product:
        details['product'] = product
    connection.execute('''INSERT INTO platform_operation_audit
      (actor_user_id,actor_email,actor_name,actor_role,actor_kind,action,category,
       resource_type,resource_id,organization_id,organization_name_snapshot,details)
      SELECT u.id,u.email,coalesce(u.display_name,u.email),%s,'user',%s,'operations',
       'organization',o.id::text,o.id,CASE WHEN %s THEN %s ELSE o.name END,%s::jsonb
      FROM app_users u CROSS JOIN organizations o WHERE u.id=%s AND o.id=%s''',
      (actor.role,action, is_internal(actor.organization_id), name(actor.role), json.dumps(details), UUID(actor.user_id), UUID(actor.organization_id)))


def support_event(principal, product, metadata):
    with connect(os.environ['HOOKLIGHT_DATABASE_URL']) as connection:
        with verify_cursor(connection,principal) as cursor:
            cursor.execute('''INSERT INTO team_support_activity(id,organization_id,actor_id,actor_role,product,metadata)
              VALUES (%s,%s,%s,%s,%s,%s::jsonb)''',
              (uuid4(),principal.organization_id,principal.user_id,principal.role,product,json.dumps(metadata)))
        audit(connection,principal,'operator_used_product',product)


@contextmanager
def verify_cursor(connection, principal):
    with connection.cursor() as cursor:
        cursor.execute('SELECT set_config(\'hooklight.organization_id\',%s,true),'
                       'set_config(\'hooklight.actor_user_id\',%s,true)',
                       (principal.organization_id, principal.user_id))
        cursor.execute('SET LOCAL ROLE hooklight_rls_runtime')
        try:
            yield cursor
        except Exception:
            raise  # The transaction owner rolls back on failure.
        else:
            cursor.execute('RESET ROLE')


def verify_signals(connection, principal):
    with verify_cursor(connection, principal) as cursor:
        return cursor.execute('''SELECT signal_codes FROM internal_verify_consultations
           WHERE created_at>=now()-interval '180 days' ORDER BY created_at DESC LIMIT 200''').fetchall()
