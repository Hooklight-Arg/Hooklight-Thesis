import psycopg
import base64
import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from fastapi import Header, HTTPException, status
from .internal_workspace import ROLES, is_internal

from .auth_repository import (
    AuthRepositoryError,
    Membership,
    find_active_membership,
    find_local_membership,
    list_accessible_organizations,
    switch_active_organization,
    resolve_global_membership,
)
from .models import (
    AuthCapabilitiesResponse,
    AuthenticatedUserResponse,
    LocalLoginRequest,
    OIDCAuthConfigResponse,
    OIDCExchangeRequest,
    OIDCExchangeResponse,
    OperatorOrganizationSwitchRequest,
)
from .runtime_config import (
    auth_signing_secret,
    is_local_environment,
    local_login_enabled,
    operator_password_login_enabled,
    oidc_client_secret,
    oidc_is_configured,
    technical_token_enabled,
)


CHROME_REDIRECT_RE = re.compile(r"^https://([a-p]{32})\.chromiumapp\.org/oidc/?$")
ALLOWED_ROLES = {
    "platform_admin", "campaign_manager", "approver", "analyst", "member",
    "partner_admin", "partner_manager", "partner_analyst",
}
PARTNER_PANEL_ROLES = {"platform_admin", "partner_admin", "partner_manager", "partner_analyst"}


def partner_redirect_uri() -> str:
    return os.getenv("HOOKLIGHT_PARTNER_REDIRECT_URI", "").strip()


@dataclass(frozen=True)
class AuthPrincipal:
    user_id: str
    email: str
    organization_id: str | None
    organization_name: str | None
    role: str
    analysis_enabled: bool
    token_kind: str = 'user'
    support: bool = False
    # Solo la pone el servidor en los endpoints de campañas de Partner (090); nunca viene del token.
    partner_delegation: bool = False


def configured_extension_origins() -> list[str]:
    extension_ids = {
        value.strip().lower()
        for value in os.getenv("HOOKLIGHT_EXTENSION_IDS", "").split(",")
        if value.strip()
    }
    return [f"chrome-extension://{extension_id}" for extension_id in sorted(extension_ids) if re.fullmatch(r"[a-p]{32}", extension_id)]


def configured_cors_origins() -> list[str]:
    from .account_mail import site_origin

    origins = set(configured_extension_origins())
    origin = site_origin()
    if origin:
        origins.add(origin)
    origins.update(value.strip() for value in os.getenv("HOOKLIGHT_WEB_ORIGINS", "").split(",") if value.strip())
    if is_local_environment():
        origins.update({"http://127.0.0.1:8765", "http://localhost:8765"})
    return sorted(origins)


def public_oidc_config() -> OIDCAuthConfigResponse:
    authorization_endpoint = _required_setting("HOOKLIGHT_OIDC_AUTHORIZATION_ENDPOINT")
    client_id = _required_setting("HOOKLIGHT_OIDC_CLIENT_ID")
    scope = os.getenv("HOOKLIGHT_OIDC_SCOPE", "openid email profile").strip()
    return OIDCAuthConfigResponse(
        authorization_endpoint=authorization_endpoint,
        client_id=client_id,
        scope=scope,
        operator_redirect_uri=os.getenv("HOOKLIGHT_OPERATOR_REDIRECT_URI", "").strip() or None,
        partner_redirect_uri=partner_redirect_uri() or None,
    )


def public_auth_capabilities() -> AuthCapabilitiesResponse:
    from .account_mail import mail_enabled
    issuer = urllib.parse.urlsplit(os.getenv('HOOKLIGHT_OIDC_ISSUER', '')).hostname
    provider = {'accounts.google.com': 'google', 'login.microsoftonline.com': 'microsoft', 'appleid.apple.com': 'apple'}.get(issuer)
    password = operator_password_login_enabled()
    recovery = password and (is_local_environment() or mail_enabled())
    return AuthCapabilitiesResponse(
        environment="local" if is_local_environment() else "production",
        oidc_enabled=oidc_is_configured(),
        local_login_enabled=local_login_enabled(),
        technical_token_enabled=technical_token_enabled(),
        operator_password_login_enabled=password,
        operator_password_recovery_enabled=recovery,
        operator_identity_provider=provider,
        # Partner usa las mismas llaves que Operativo; Google solo si tiene su propia vuelta configurada.
        partner_password_login_enabled=password,
        partner_password_recovery_enabled=recovery,
        partner_oidc_enabled=oidc_is_configured() and bool(partner_redirect_uri()),
    )


def authenticate_local_user(payload: LocalLoginRequest) -> OIDCExchangeResponse:
    if not local_login_enabled():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="El ingreso con correo y contraseña no está disponible.")
    return _authenticate_password_user(payload)


def authenticate_operator_password(payload: LocalLoginRequest) -> OIDCExchangeResponse:
    if not operator_password_login_enabled():
        raise HTTPException(404, "El ingreso con correo y contraseña no está disponible.")
    if payload.context not in {'auto', 'global', 'organization'}:
        raise HTTPException(422, "Elegí un contexto del panel operativo.")
    return _authenticate_password_user(payload, operator=True)


def authenticate_partner_password(payload: LocalLoginRequest) -> OIDCExchangeResponse:
    """Entrada con contraseña del panel Partner: misma llave que Operativo, solo roles de Partner."""
    if not operator_password_login_enabled():
        raise HTTPException(404, "El ingreso con correo y contraseña no está disponible.")
    if payload.context != 'auto':
        raise HTTPException(422, "El panel de Partner elige la cartera después del ingreso.")
    return _authenticate_password_user(payload, partner=True)


def _authenticate_password_user(payload: LocalLoginRequest, *, operator=False, partner=False) -> OIDCExchangeResponse:
    from .login_lockout import ensure_unlocked, register_failure, register_success, locked_error
    email = str(payload.email).lower()
    # Bloqueo temporal por cuenta (además del freno por IP): se revisa antes de mirar la contraseña.
    ensure_unlocked('panel', email)
    report = {}
    try:
        options = {'context': payload.context} if payload.context in {'global', 'auto', 'products'} else {}
        membership = find_local_membership(email=email, password=payload.password, report=report, **options)
    except AuthRepositoryError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="No pudimos verificar el acceso. Volvé a intentar.") from exc
    try:
        if not report.get('credentials_ok'):
            seconds = register_failure('panel', email)
            if seconds:
                raise locked_error(seconds)
        else:
            register_success('panel', email)
    except psycopg.Error as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="No pudimos verificar el acceso. Volvé a intentar.") from exc
    if membership is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Correo o contraseña incorrectos.")
    if operator and membership.role not in ROLES:
        raise HTTPException(403, "Tu cuenta no tiene acceso al panel operativo.")
    if partner and membership.role not in PARTNER_PANEL_ROLES:
        raise HTTPException(403, "Tu cuenta no tiene acceso al panel de Partner.")
    if membership.role not in {
        "platform_admin", "campaign_manager", "approver", "analyst",
        "partner_admin", "partner_manager", "partner_analyst", "member",
    }:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tu cuenta no tiene acceso a este panel.")
    lifetime = _token_lifetime_seconds()
    return OIDCExchangeResponse(
        access_token=issue_access_token(membership, lifetime=lifetime),
        expires_in=lifetime,
        user=_membership_response(membership),
    )


def exchange_oidc_code(payload: OIDCExchangeRequest) -> OIDCExchangeResponse:
    if payload.context in {'global', 'auto', 'products'} and payload.organization_id is not None:
        raise HTTPException(status_code=422,detail='El contexto global no acepta una organización.')
    extension_match = CHROME_REDIRECT_RE.fullmatch(payload.redirect_uri)
    operator_redirect_uri = os.getenv("HOOKLIGHT_OPERATOR_REDIRECT_URI", "").strip()
    if extension_match:
        if extension_match.group(1) not in _configured_extension_ids():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La redirección de la extensión no está permitida.")
    elif not any(allowed and hmac.compare_digest(payload.redirect_uri, allowed)
                 for allowed in (operator_redirect_uri, partner_redirect_uri())):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La redirección del panel no está permitida.")

    issuer = _required_setting("HOOKLIGHT_OIDC_ISSUER").rstrip("/")
    token_endpoint = _required_setting("HOOKLIGHT_OIDC_TOKEN_ENDPOINT")
    userinfo_endpoint = _required_setting("HOOKLIGHT_OIDC_USERINFO_ENDPOINT")
    client_id = _required_setting("HOOKLIGHT_OIDC_CLIENT_ID")

    token_form = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "code": payload.code,
        "code_verifier": payload.code_verifier,
        "redirect_uri": payload.redirect_uri,
    }
    client_secret = oidc_client_secret()
    if client_secret:
        token_form["client_secret"] = client_secret

    token_payload = _post_form_json(token_endpoint, token_form)
    provider_access_token = str(token_payload.get("access_token", "")).strip()
    if not provider_access_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="El proveedor de identidad no devolvió un acceso válido.")

    identity = _get_json(
        userinfo_endpoint,
        headers={"Authorization": f"Bearer {provider_access_token}", "Accept": "application/json"},
    )
    subject = str(identity.get("sub", "")).strip()
    email = str(identity.get("email", "")).strip().lower()
    email_verified = identity.get("email_verified", False)
    if not subject or not email or email_verified not in {True, "true", "True", 1}:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Se requiere un correo verificado por el proveedor de identidad.")

    try:
        membership = find_active_membership(
            issuer=issuer,
            subject=subject,
            email=email,
            organization_id=str(payload.organization_id) if payload.organization_id else None,
            **({'context': payload.context} if payload.context in {'global', 'auto', 'products'} else {}),
        )
    except AuthRepositoryError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tu usuario no tiene acceso a Hooklight.")
    if membership.role not in ALLOWED_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="El rol de Hooklight no es válido.")

    lifetime = _token_lifetime_seconds()
    token = issue_access_token(membership, lifetime=lifetime)
    return OIDCExchangeResponse(
        access_token=token,
        expires_in=lifetime,
        user=_membership_response(membership),
    )


def require_authenticated_user(authorization: str | None = Header(default=None)) -> AuthPrincipal:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Tenés que iniciar sesión.")
    principal = verify_access_token(authorization.removeprefix("Bearer ").strip())
    try:
        membership = resolve_session_membership(principal)
    except AuthRepositoryError as exc:
        raise HTTPException(status_code=503, detail="No se pudo verificar la sesion.") from exc
    if membership is None or membership.role != principal.role:
        raise HTTPException(status_code=401, detail="La sesion fue revocada o sus permisos cambiaron.")
    return AuthPrincipal(membership.user_id, membership.email, membership.organization_id,
                         membership.organization_name, membership.role, membership.analysis_enabled,principal.token_kind,principal.support)


def resolve_session_membership(principal: AuthPrincipal) -> Membership | None:
    """Read current membership on every request, including entitlement revocations."""
    if principal.partner_delegation:
        # Admin o gestor de un partner actuando en una empresa de su cartera: la base confirma la regla de la 090.
        from .partner_campaigns import delegated_membership
        return delegated_membership(principal)
    if is_internal(principal.organization_id):
        from .internal_workspace import resolve
        return resolve(principal.user_id,principal.email) if principal.token_kind=='user' and principal.role in ROLES else None
    if principal.organization_id is None:
        if principal.role=='member':
            from .entitlements import personal_membership
            return personal_membership(principal.user_id,principal.email)
        return resolve_global_membership(user_id=principal.user_id,email=principal.email)
    if principal.support:
        from .auth_repository import list_accessible_organizations
        if not any(r['organization_id']==principal.organization_id for r in list_accessible_organizations(principal.user_id)):
            return None
    return switch_active_organization(user_id=principal.user_id, email=principal.email,
                                      organization_id=principal.organization_id)


def require_organization_context(principal: AuthPrincipal):
    if principal.organization_id is None:
        raise HTTPException(status_code=403,detail='Esta operación requiere contexto de organización explícito.')


def global_operator_context(principal: AuthPrincipal) -> OIDCExchangeResponse:
    if principal.role != 'platform_admin' or principal.token_kind != 'user':
        raise HTTPException(status_code=403,detail='Global requiere platform_admin humano autenticado.')
    try:
        membership = resolve_global_membership(user_id=principal.user_id,email=principal.email)
    except AuthRepositoryError as exc:
        raise HTTPException(status_code=503,detail='No se pudo verificar autoridad global.') from exc
    if membership is None:
        raise HTTPException(status_code=403,detail='Global requiere platform_admin.')
    lifetime = _token_lifetime_seconds()
    return OIDCExchangeResponse(access_token=issue_access_token(membership,lifetime=lifetime),
        expires_in=lifetime,user=_membership_response(membership))


def require_email_analysis_access(authorization: str | None = Header(default=None)) -> AuthPrincipal:
    principal = require_authenticated_user(authorization)
    require_organization_context(principal)
    if not principal.analysis_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El análisis de correos no está habilitado para esta organización.",
        )
    return principal


def require_campaign_management_access(authorization: str | None = Header(default=None)) -> AuthPrincipal:
    principal = require_authenticated_user(authorization)
    require_organization_context(principal)
    if principal.role not in {"platform_admin", "campaign_manager", "approver"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tu rol no permite gestionar campañas.",
        )
    return principal


def require_operator_read_access(authorization: str | None = Header(default=None)) -> AuthPrincipal:
    principal = require_authenticated_user(authorization)
    if principal.role not in {"platform_admin", "campaign_manager", "approver", "analyst"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tu cuenta no tiene acceso a este panel.",
        )
    return principal


def require_operator_manage_access(authorization: str | None = Header(default=None)) -> AuthPrincipal:
    principal = require_authenticated_user(authorization)
    require_organization_context(principal)
    if principal.role not in {"platform_admin", "campaign_manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tu rol no permite hacer cambios en el panel operativo.",
        )
    return principal


def require_operator_internal_access(authorization: str | None = Header(default=None)) -> AuthPrincipal:
    principal = require_operator_read_access(authorization)
    if principal.role == 'analyst':
        raise HTTPException(status_code=403, detail='La vista cliente solo permite resultados e informes.')
    return principal


def require_operator_approval_access(authorization: str | None = Header(default=None)) -> AuthPrincipal:
    principal = require_authenticated_user(authorization)
    require_organization_context(principal)
    if principal.role not in {"platform_admin", "approver"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tu rol no permite aprobar.",
        )
    return principal


def require_partner_read_access(authorization: str | None = Header(default=None)) -> AuthPrincipal:
    principal = require_authenticated_user(authorization)
    if principal.role not in {"platform_admin", "partner_admin", "partner_manager", "partner_analyst"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tu cuenta no tiene acceso al panel de Partner.",
        )
    return principal


def require_partner_manage_access(authorization: str | None = Header(default=None)) -> AuthPrincipal:
    principal = require_authenticated_user(authorization)
    require_organization_context(principal)
    if principal.role not in {"platform_admin", "partner_admin", "partner_manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tu rol no permite hacer cambios en el panel de Partner.",
        )
    return principal


def require_partner_admin_access(authorization: str | None = Header(default=None)) -> AuthPrincipal:
    principal = require_authenticated_user(authorization)
    require_organization_context(principal)
    if principal.role not in {"platform_admin", "partner_admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Esta acción la puede hacer solo el administrador del Partner.",
        )
    return principal


def require_platform_admin_access(authorization: str | None = Header(default=None)) -> AuthPrincipal:
    principal = require_authenticated_user(authorization)
    if principal.role != "platform_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Esta acción la puede hacer solo un administrador de Hooklight.",
        )
    return principal


def issue_access_token(
    membership: Membership, *, lifetime: int | None = None, token_kind: str = "user"
) -> str:
    if token_kind not in {"user", "technical"}:
        raise ValueError("Unsupported token kind")
    if (is_internal(membership.organization_id) or membership.support) and (membership.role not in ROLES or token_kind!='user'):
        raise ValueError('El espacio de Equipo Hooklight requiere una sesión de operador.')
    if membership.organization_id is None and (membership.role not in {'platform_admin','member'} or token_kind != 'user'
            or membership.organization_name is not None):
        raise ValueError('Global requires a platform administrator user')
    now = int(time.time())
    claims = {
        "iss": "hooklight-auth",
        "aud": "hooklight-api",
        "sub": membership.user_id,
        "email": membership.email,
        "organization_id": membership.organization_id,
        "organization_name": membership.organization_name,
        "role": membership.role,
        "analysis_enabled": membership.analysis_enabled,
        "token_kind": token_kind,
        "context": 'internal_products' if is_internal(membership.organization_id) else 'team_support' if membership.support else (
            ('personal' if membership.role=='member' else 'global') if membership.organization_id is None else 'organization'),
        "iat": now,
        "exp": now + (lifetime or _token_lifetime_seconds(token_kind=token_kind)),
    }
    if token_kind == 'user' and (is_local_environment() or claims['context'] == 'personal' or operator_password_login_enabled()):
        claims['credential_stamp']=_credential_stamp(membership.user_id)
    header = {"alg": "HS256", "typ": "JWT"}
    encoded_header = _base64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    encoded_claims = _base64url(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{encoded_header}.{encoded_claims}".encode("ascii")
    signature = hmac.new(_signing_secret(), signing_input, hashlib.sha256).digest()
    return f"{encoded_header}.{encoded_claims}.{_base64url(signature)}"


def verify_access_token(token: str, *, check_credential_stamp: bool = True) -> AuthPrincipal:
    try:
        encoded_header, encoded_claims, encoded_signature = token.split(".")
        signing_input = f"{encoded_header}.{encoded_claims}".encode("ascii")
        expected = hmac.new(_signing_secret(), signing_input, hashlib.sha256).digest()
        supplied = _base64url_decode(encoded_signature)
        if not hmac.compare_digest(expected, supplied):
            raise ValueError("invalid signature")
        header = json.loads(_base64url_decode(encoded_header))
        claims = json.loads(_base64url_decode(encoded_claims))
    except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="La sesión no es válida. Volvé a ingresar.") from exc

    now = int(time.time())
    if header.get("alg") != "HS256" or claims.get("iss") != "hooklight-auth" or claims.get("aud") != "hooklight-api":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="La sesión no es válida. Volvé a ingresar.")
    if not isinstance(claims.get("exp"), int) or claims["exp"] <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="La sesión venció. Volvé a ingresar.")
    if claims.get("role") not in ALLOWED_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="El rol de Hooklight no es válido.")
    token_kind = claims.get("token_kind", "user")
    if token_kind not in {"user", "technical"}:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="La sesión no es válida. Volvé a ingresar.")
    if token_kind == "technical" and not technical_token_enabled():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Los accesos técnicos solo están disponibles en LOCAL.")

    personal_context = claims.get('context') == 'personal'
    if personal_context and (claims.get('role')!='member' or token_kind!='user'
            or claims.get('organization_id') is not None or claims.get('organization_name') is not None):
        raise HTTPException(401,detail='El espacio personal no es válido.')
    global_context = claims.get('context') == 'global'
    if global_context and (claims.get('role') != 'platform_admin' or token_kind != 'user'
            or 'organization_id' not in claims or 'organization_name' not in claims
            or claims.get('organization_id') is not None or claims.get('organization_name') is not None):
        raise HTTPException(status_code=401,detail='El espacio global no es válido.')
    internal = is_internal(claims.get('organization_id'))
    support = claims.get('context')=='team_support'
    if internal != (claims.get('context')=='internal_products') or ((internal or support) and (claims.get('role') not in ROLES or token_kind!='user')):
        raise HTTPException(401,detail='Contexto interno inválido.')
    required_claims = ('sub','email') if global_context or personal_context else ("sub", "email", "organization_id", "organization_name")
    if any(not isinstance(claims.get(name), str) or not claims[name] for name in required_claims):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="La sesión no es válida. Volvé a ingresar.")

    if check_credential_stamp and token_kind == 'user' and (is_local_environment() or personal_context or 'credential_stamp' in claims or operator_password_login_enabled()):
        stamp=_credential_stamp(claims['sub'])
        if claims.get('credential_stamp')!=stamp:
            # Legacy sessions are allowed only if issued after the credential's last change.
            from datetime import datetime
            if 'credential_stamp' in claims or (stamp and datetime.fromisoformat(stamp).timestamp()>claims.get('iat',0)):
                raise HTTPException(401,'La contraseña cambió. Iniciá sesión nuevamente.')
    return AuthPrincipal(
        user_id=claims["sub"],
        email=claims["email"],
        organization_id=claims["organization_id"],
        organization_name=claims["organization_name"],
        role=claims["role"],
        analysis_enabled=claims.get("analysis_enabled") is True,
        token_kind=token_kind,
        support=support,
    )


def principal_response(principal: AuthPrincipal) -> AuthenticatedUserResponse:
    return AuthenticatedUserResponse(
        email=principal.email,
        organization_id=principal.organization_id,
        organization_name=principal.organization_name,
        role=principal.role,
        analysis_enabled=principal.analysis_enabled,
        support=principal.support,
    )


def operator_organizations(principal: AuthPrincipal) -> list[dict[str, str]]:
    try:
        return list_accessible_organizations(principal.user_id)
    except AuthRepositoryError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


def switch_operator_organization(
    principal: AuthPrincipal,
    payload: OperatorOrganizationSwitchRequest,
) -> OIDCExchangeResponse:
    try:
        membership = switch_active_organization(
            user_id=principal.user_id,
            email=principal.email,
            organization_id=str(payload.organization_id),
        )
    except AuthRepositoryError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No tenés acceso a esta organización.")
    from .auth_repository import record_organization_entry
    try:
        record_organization_entry(membership)
    except AuthRepositoryError as exc:
        raise HTTPException(status_code=503, detail='No se pudo registrar la entrada al cliente.') from exc
    lifetime = _token_lifetime_seconds(token_kind=principal.token_kind)
    return OIDCExchangeResponse(
        access_token=issue_access_token(membership, lifetime=lifetime, token_kind=principal.token_kind),
        expires_in=lifetime,
        user=_membership_response(membership),
    )


def _membership_response(membership: Membership) -> AuthenticatedUserResponse:
    return AuthenticatedUserResponse(
        email=membership.email,
        organization_id=membership.organization_id,
        organization_name=membership.organization_name,
        role=membership.role,
        analysis_enabled=membership.analysis_enabled,
        support=membership.support,
    )


def _configured_extension_ids() -> set[str]:
    return {
        value.strip().lower()
        for value in os.getenv("HOOKLIGHT_EXTENSION_IDS", "").split(",")
        if re.fullmatch(r"[a-p]{32}", value.strip().lower())
    }


def _validate_redirect_uri(redirect_uri: str) -> str:
    match = CHROME_REDIRECT_RE.fullmatch(redirect_uri)
    if not match:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La dirección de retorno de la extensión no es válida.")
    return match.group(1)


def _required_setting(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="El inicio de sesión no está configurado.")
    return value


def _signing_secret() -> bytes:
    value = auth_signing_secret().encode("utf-8")
    if len(value) < 32:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="El inicio de sesión no está configurado.")
    return value


def _token_lifetime_seconds(*, token_kind: str = "user") -> int:
    # Local human sessions last 20 minutes; production and technical tokens
    # retain their short lifetime. Membership is still checked on every request.
    local_session = is_local_environment() and token_kind == "user"
    setting = "HOOKLIGHT_LOCAL_SESSION_SECONDS" if local_session else "HOOKLIGHT_ACCESS_TOKEN_SECONDS"
    default = 1200 if local_session else 300
    maximum = 1200 if local_session else 900
    try:
        requested = int(os.getenv(setting, str(default)))
    except ValueError:
        requested = default
    return min(maximum, max(60, requested))


def _post_form_json(url: str, values: dict[str, str]) -> dict:
    request = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(values).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    return _open_json(request)


def _get_json(url: str, *, headers: dict[str, str]) -> dict:
    return _open_json(urllib.request.Request(url, headers=headers, method="GET"))


def _open_json(request: urllib.request.Request) -> dict:
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="No pudimos comunicarnos con el proveedor de identidad.") from exc


def _base64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _base64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)

def _credential_stamp(user_id):
    from .admin_audit import system_connect as connect
    try:
        with connect(os.environ['HOOKLIGHT_DATABASE_URL'],connect_timeout=3) as c:
            c.read_only=True
            row=c.execute('SELECT local_password_changed_at FROM app_users WHERE id=%s AND is_active',(user_id,)).fetchone()
            if not row:raise HTTPException(401,'Cuenta inactiva.')
            return row[0].isoformat() if row[0] else ''
    except HTTPException:raise
    except Exception as exc:raise HTTPException(503,'No se pudo verificar la sesión.') from exc
