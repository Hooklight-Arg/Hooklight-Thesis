"""Own-account password changes for personal Partner identities."""
import os

from fastapi import APIRouter, Depends, HTTPException, Request

from .admin_audit import system_connect as connect
from .admin_configuration import PasswordInput, password_limit
from .auth import require_partner_read_access
from .passwords import hash_password, verify_password
from .password_recovery import PrivateInputRoute
from .runtime_config import local_login_enabled

router = APIRouter(prefix='/v1/partner/account',route_class=PrivateInputRoute)


def personal(principal=Depends(require_partner_read_access)):
    if principal.token_kind != 'user' or principal.role == 'platform_admin':
        raise HTTPException(403,'Mi cuenta requiere una sesión personal de Partner.')
    return principal


@router.get('')
def account(principal=Depends(personal)):
    with connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        row = c.execute("""SELECT display_name,email,oidc_issuer FROM app_users
          WHERE id=%s AND is_active""",(principal.user_id,)).fetchone()
    if not row:
        raise HTTPException(403,'La cuenta dejó de estar activa.')
    return dict(name=row[0] or row[1],email=row[1],
                password_editable=local_login_enabled() and row[2]=='hooklight-local')


@router.post('/password')
def change_password(payload: PasswordInput, request: Request, principal=Depends(personal)):
    password_limit(request)
    current = payload.current_password.get_secret_value()
    new = payload.new_password.get_secret_value()
    if new != payload.confirmation.get_secret_value() or current == new:
        raise HTTPException(422,'Revisá que la nueva contraseña coincida y sea diferente de la actual.')
    with connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        row = c.execute("""SELECT local_password_hash,oidc_issuer FROM app_users WHERE id=%s
          AND is_active AND EXISTS(SELECT 1 FROM organization_memberships WHERE user_id=app_users.id
            AND organization_id=%s AND role=%s AND is_active) FOR UPDATE""",
          (principal.user_id,principal.organization_id,principal.role)).fetchone()
        if not row:
            raise HTTPException(403,'La cuenta dejó de estar activa en esta cartera.')
        if not local_login_enabled() or row[1] != 'hooklight-local':
            raise HTTPException(409,'La contraseña se administra en tu proveedor de identidad.')
        if not row[0] or not verify_password(current,row[0]):
            raise HTTPException(403,'La contraseña actual no es correcta.')
        try:
            encoded = hash_password(new)
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc
        c.execute('UPDATE app_users SET local_password_hash=%s,local_password_changed_at=clock_timestamp() WHERE id=%s',
                  (encoded,principal.user_id))
    return {'changed':True,'reauthenticate':True}
