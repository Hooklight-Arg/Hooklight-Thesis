"""Self-service account for the four operator roles. No administration authority."""
import os
from contextlib import contextmanager
from fastapi import APIRouter,Depends,HTTPException,Request
from psycopg.rows import dict_row
from .auth import require_operator_read_access
from .admin_audit import system_connect as connect
from .admin_configuration import PasswordInput,password_limit
from .passwords import verify_password,hash_password_for_request
from .runtime_config import is_local_environment, operator_password_login_enabled
from .password_recovery import PrivateInputRoute

router=APIRouter(prefix='/v1/operator/account',tags=['Mi cuenta'],route_class=PrivateInputRoute)

def personal(p=Depends(require_operator_read_access)):
    if p.token_kind!='user':raise HTTPException(403,'Mi cuenta requiere una sesión personal.')
    return p

@contextmanager
def own(p,write=False):
    with connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
        if not write:c.read_only=True
        row=c.execute('''SELECT id,email,display_name,oidc_issuer,local_password_hash,local_password_changed_at
          FROM app_users WHERE id=%s AND lower(email)=lower(%s) AND is_active'''+(' FOR UPDATE' if write else ''),(p.user_id,p.email)).fetchone()
        if not row:raise HTTPException(403,'La cuenta dejó de estar activa.')
        # Revalidate current authority after acquiring the identity row lock.
        if not c.execute('''SELECT 1 WHERE hooklight_platform_role(%s::uuid)=%s AND (%s::uuid IS NULL OR hooklight_operator_can_access(%s::uuid,%s::uuid,ARRAY[%s]))''',(p.user_id,p.role,p.organization_id,p.user_id,p.organization_id,p.role)).fetchone():
            raise HTTPException(403,'Tu acceso cambió. Iniciá sesión nuevamente.')
        yield c,row

@router.get('')
def account(p=Depends(personal)):
    with own(p) as (c,u):
        return dict(name=u['display_name'] or u['email'],email=u['email'],role=p.role,
          password_editable=operator_password_login_enabled() and u['oidc_issuer']=='hooklight-local',
          password_changed_at=u['local_password_changed_at'],
          session=dict(current=True,maximum_minutes=20 if is_local_environment() else 15,
            revocation='Cambiar la contraseña invalida todas las sesiones anteriores.'))

@router.post('/password')
def password(payload:PasswordInput,request:Request,p=Depends(personal)):
    password_limit(request)
    new=payload.new_password.get_secret_value()
    if new!=payload.confirmation.get_secret_value():raise HTTPException(422,'Las contraseñas nuevas no coinciden.')
    if new==payload.current_password.get_secret_value():raise HTTPException(422,'Elegí una contraseña diferente.')
    with own(p,True) as (c,u):
        if not operator_password_login_enabled() or u['oidc_issuer']!='hooklight-local':raise HTTPException(409,'La contraseña se administra en tu proveedor de identidad.')
        if not u['local_password_hash'] or not verify_password(payload.current_password.get_secret_value(),u['local_password_hash']):
            raise HTTPException(403,'La contraseña actual no es correcta.')
        c.execute('UPDATE app_users SET local_password_hash=%s,local_password_changed_at=clock_timestamp() WHERE id=%s',(hash_password_for_request(new),p.user_id))
    return dict(changed=True,reauthenticate=True)
