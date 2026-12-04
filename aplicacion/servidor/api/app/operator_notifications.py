"""News are global admin reads; read status belongs to one human user."""
from .admin_audit import system_connect as audited_connect
from contextlib import contextmanager
from uuid import UUID
import os
from fastapi import APIRouter,Depends,Query
from .auth import AuthPrincipal,require_authenticated_user
from .operator_repository import OperatorRepositoryError
from .institutional_requests import _admin


@contextmanager
def cursor(principal):
    _admin(principal)
    import psycopg
    from psycopg.rows import dict_row
    with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as conn:
        conn.execute('SET LOCAL ROLE hooklight_rls_runtime')
        conn.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind','user',true)",(principal.user_id,))
        conn.execute("SELECT set_config('hooklight.read_scope','global',true),set_config('hooklight.organization_id','',true)")
        if not conn.execute("SELECT hooklight_read_authority(NULL,'platform_admin') AS allowed").fetchone()['allowed']:
            raise OperatorRepositoryError('El permiso de administrador fue revocado.',status_code=403)
        yield conn.cursor()


def unread_count(cur,uid):
    cur.execute('''SELECT count(*) AS n FROM operator_notifications n WHERE NOT EXISTS
        (SELECT 1 FROM operator_notification_reads r WHERE r.notification_id=n.id AND r.user_id=%s)''',(uid,))
    return cur.fetchone()['n']


def list_notifications(principal,limit=20,offset=0):
    with cursor(principal) as cur:
        count=unread_count(cur,principal.user_id)
        cur.execute('''SELECT n.id::text,n.title,n.kind,n.created_at,n.request_id::text,
            CASE WHEN n.kind IN ('campaign_started','campaign_completed') THEN 'simulator'
                 WHEN n.kind IN ('partner_request_approved','partner_campaign_launched','partner_enrollment_submitted') THEN 'partner'
                 WHEN i.payload ? '_partner_campaign' THEN 'simulator'
                 WHEN i.payload ? '_partner_plan' AND i.payload->>'product' IN ('simulator','guard','verify','academy')
                     THEN i.payload->>'product'
                 ELSE 'system' END AS product,
            COALESCE(i.payload->>'organization_name',o.name) AS resource_name,r.read_at,
            CASE WHEN n.kind='partner_enrollment_submitted' THEN '#/administration/partners' WHEN n.campaign_id IS NOT NULL THEN '#/campaigns/'||n.campaign_id ELSE '#/requests/'||n.request_id::text END AS href
            FROM operator_notifications n LEFT JOIN institutional_requests i ON i.id=n.request_id
            LEFT JOIN campaigns c ON c.id=n.campaign_id LEFT JOIN organizations o ON o.id=c.organization_id
            LEFT JOIN operator_notification_reads r ON r.notification_id=n.id AND r.user_id=%s
            ORDER BY n.created_at DESC,n.id DESC LIMIT %s OFFSET %s''',(principal.user_id,limit+1,offset))
        rows=cur.fetchall()
        return {'items':rows[:limit],'unread_count':count,'has_more':len(rows)>limit}


def mark_read(principal,identity):
    with cursor(principal) as cur:
        cur.execute('SELECT id FROM operator_notifications WHERE id=%s',(identity,))
        if cur.fetchone() is None:raise OperatorRepositoryError('Notificación no disponible.',status_code=404)
        cur.execute('INSERT INTO operator_notification_reads(notification_id,user_id) VALUES(%s,%s) ON CONFLICT DO NOTHING',(identity,principal.user_id))
        return {'id':str(identity),'read':True,'unread_count':unread_count(cur,principal.user_id)}


router=APIRouter(prefix='/v1/operator/notifications')


@router.get('')
def get_notifications(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0),principal:AuthPrincipal=Depends(require_authenticated_user)):
    from .main import _operator_result
    return _operator_result(lambda:list_notifications(principal,limit,offset))


@router.post('/{identity}/read')
def read_notification(identity:UUID,principal:AuthPrincipal=Depends(require_authenticated_user)):
    from .main import _operator_result
    return _operator_result(lambda:mark_read(principal,identity))
