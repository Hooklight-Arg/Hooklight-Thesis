"""Identity and one-client contexts; tenant reads still run under FORCE RLS."""
import os
from dataclasses import dataclass
from .admin_audit import system_connect as audited_connect
from .passwords import verify_password

class AuthRepositoryError(RuntimeError):
    pass

@dataclass(frozen=True)
class Membership:
    user_id: str
    email: str
    organization_id: str | None
    organization_name: str | None
    role: str
    analysis_enabled: bool
    support: bool = False

def _organization(c, user_id, email, organization_id):
    # The definer returns authorized IDs/names only. No tenant data query precedes this check.
    row=c.execute('''SELECT organization_id::text,organization_name FROM hooklight_operator_organizations(%s::uuid,true)
      WHERE organization_id=%s::uuid''',(user_id,organization_id)).fetchone()
    if row is None:return None
    role=c.execute('SELECT hooklight_platform_role(%s::uuid)',(user_id,)).fetchone()[0]
    if role is None:
        member=c.execute("""SELECT role FROM organization_memberships WHERE user_id=%s AND organization_id=%s
          AND is_active AND role IN ('member','partner_admin','partner_manager','partner_analyst')""",(user_id,organization_id)).fetchone()
        if not member:return None
        role=member[0]
    c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(organization_id),))
    c.execute('SET LOCAL ROLE hooklight_rls_runtime')
    entitlement=c.execute('SELECT email_analysis_enabled FROM organization_entitlements WHERE organization_id=%s',(organization_id,)).fetchone()
    c.execute('RESET ROLE')
    return Membership(str(user_id),email,row[0],row[1],role,bool(entitlement[0]) if entitlement else False)

def _context(c,user_id,email,context,organization_id=None):
    role=c.execute('SELECT hooklight_platform_role(%s::uuid)',(user_id,)).fetchone()[0]
    if context=='products':
        from .internal_workspace import ROLES,membership
        if role in ROLES:
            return membership(c,user_id,email)
    if context in {'global','auto'} and organization_id is None:
        if role=='platform_admin':return Membership(str(user_id),email,None,None,role,False)
        if context=='global':return None
    if organization_id is None:
        row=c.execute('SELECT organization_id FROM hooklight_operator_organizations(%s::uuid) LIMIT 1',(user_id,)).fetchone()
        if row is None:
            return None
        organization_id=row[0]
    return _organization(c,user_id,email,str(organization_id))

def find_local_membership(*,email,password,context='organization',report=None):
    try:
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
            row=c.execute("""SELECT id::text,email,local_password_hash FROM app_users WHERE is_active
              AND oidc_issuer='hooklight-local' AND lower(email)=lower(%s) FOR UPDATE""",(email,)).fetchone()
            credentials_ok=bool(row is not None and row[2] and verify_password(password,row[2]))
            if report is not None:report['credentials_ok']=credentials_ok
            if not credentials_ok:return None
            membership=_context(c,row[0],row[1],context)
            if membership is None and context in {'organization','products'}:
                from psycopg.rows import dict_row
                from .entitlements import personal_membership_in_connection
                with c.cursor(row_factory=dict_row) as entitlements:
                    membership=personal_membership_in_connection(entitlements,row[0],row[1])
            if membership:c.execute('UPDATE app_users SET last_login_at=now() WHERE id=%s',(row[0],))
            if membership and context=='products':
                from .internal_workspace import audit,is_internal
                if is_internal(membership.organization_id): audit(c,membership,'operator_entered_internal_workspace')
            return membership
    except Exception as exc:raise AuthRepositoryError('No pudimos verificar la identidad. Volvé a intentar.') from exc

def find_local_membership_by_email(email):
    try:
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
            row=c.execute("SELECT id::text,email FROM app_users WHERE is_active AND oidc_issuer='hooklight-local' AND lower(email)=lower(%s)",(email,)).fetchone()
            return _context(c,*row,'organization') if row else None
    except Exception as exc:raise AuthRepositoryError('No pudimos verificar la identidad. Volvé a intentar.') from exc

def find_active_membership(*,issuer,subject,email,organization_id=None,context='organization'):
    try:
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
            row=c.execute('''SELECT id::text,email FROM app_users WHERE is_active AND oidc_issuer=%s
              AND (oidc_subject=%s OR (oidc_subject IS NULL AND lower(email)=lower(%s))) FOR UPDATE''',(issuer,subject,email)).fetchone()
            if not row:return None
            if context in {'global','auto','products'} and organization_id is not None:return None
            membership=_context(c,*row,context,organization_id)
            if membership:c.execute('UPDATE app_users SET oidc_subject=%s,last_login_at=now() WHERE id=%s',(subject,row[0]))
            if membership and context=='products':
                from .internal_workspace import audit,is_internal
                if is_internal(membership.organization_id): audit(c,membership,'operator_entered_internal_workspace')
            return membership
    except Exception as exc:raise AuthRepositoryError('No pudimos verificar la identidad. Volvé a intentar.') from exc

def resolve_global_membership(*,user_id,email):
    try:
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
            row=c.execute('''SELECT id::text,email FROM app_users WHERE id=%s AND lower(email)=lower(%s)
              AND hooklight_platform_role(id)='platform_admin' ''',(user_id,email)).fetchone()
            return Membership(*row,None,None,'platform_admin',False) if row else None
    except Exception as exc:raise AuthRepositoryError('No pudimos verificar el permiso global.') from exc

def list_accessible_organizations(user_id):
    try:
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
            return [dict(organization_id=r[0],organization_name=r[1]) for r in c.execute(
              'SELECT organization_id::text,organization_name FROM hooklight_operator_organizations(%s::uuid)',(user_id,))]
    except Exception as exc:raise AuthRepositoryError('No pudimos listar las organizaciones.') from exc

def switch_active_organization(*,user_id,email,organization_id):
    try:
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
            if not c.execute('SELECT 1 FROM app_users WHERE id=%s AND is_active AND lower(email)=lower(%s)',(user_id,email)).fetchone():return None
            return _organization(c,user_id,email,organization_id)
    except Exception as exc:raise AuthRepositoryError('No pudimos cambiar de organización.') from exc


def record_organization_entry(membership):
    try:
        import json
        from uuid import uuid4
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
            # Recheck immediately before recording the selected client.
            current=_organization(c,membership.user_id,membership.email,membership.organization_id)
            if current is None or current.role!=membership.role:raise AuthRepositoryError('Organization access changed')
            c.execute('SET LOCAL ROLE hooklight_rls_runtime')
            c.execute("""INSERT INTO security_audit_logs(id,organization_id,actor_user_id,actor_email,actor_role,action,resource_type,resource_id,details)
              VALUES(%s,%s,%s,%s,%s,'operator_entered_client','organization',%s,%s::jsonb)""",
              (uuid4(),current.organization_id,current.user_id,current.email,current.role,current.organization_id,json.dumps({'one_client_context':True})))
    except Exception as exc:raise AuthRepositoryError('No pudimos registrar el ingreso a la vista cliente.') from exc
