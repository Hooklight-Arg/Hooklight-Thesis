"""Public personal accounts. Organization and operator provisioning stay separate."""
import hmac
import logging
import os
import re
import secrets
from contextlib import contextmanager
from typing import Literal
from urllib.parse import parse_qs, parse_qsl, urlsplit
from uuid import uuid4

import jwt
import psycopg
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import EmailStr, Field, SecretStr
from starlette.concurrency import run_in_threadpool

from . import account_oidc
from .account_mail import mail_enabled, send_account_link, site_origin
from .auth import (CHROME_REDIRECT_RE, AuthPrincipal, _configured_extension_ids, _membership_response,
                   _token_lifetime_seconds, issue_access_token, require_authenticated_user, verify_access_token)
from .domain_contracts import Contract
from .entitlements import personal_membership_in_connection
from .password_recovery import (
    HEADERS, PUBLIC_EMAIL_ISSUER, PrivateInputRoute, RequestInput, TokenInput, database, digest, increment,
)
from .passwords import hash_password_for_request, verify_password
from .rate_limit import client_identifier, limit_local_login, rate_limit
from .partner_commercial import ReferralFields, resolve_code, bind_client
from .runtime_config import RuntimeConfigurationError

router = APIRouter(prefix="/v1/auth/account", route_class=PrivateInputRoute)
logger = logging.getLogger(__name__)
ProviderName = Literal["google", "microsoft", "apple"]
ISSUER_PREFIX = "hooklight-self-service-"
INVALID = "El enlace venció o ya fue usado. Pedí uno nuevo."
CHECK_INBOX = "Si el correo puede recibir mensajes de Hooklight, te llegará un enlace para continuar."
MAIL_LIMIT = rate_limit(namespace="account-mail", limit=10, window_seconds=3600, private=True)
OAUTH_LIMIT = rate_limit(namespace="account-oauth-start", limit=15, window_seconds=600, private=True)
CONFIRM_LIMIT = rate_limit(namespace="account-confirm", limit=25, window_seconds=600, private=True)
RETURN_TO = re.compile(
    r"/(?:(?:index|privacidad|terminos|404)\.html|soluciones/[a-z-]+\.html|guias/[a-z-]+\.html|planes/?)?"
    r"(?:#[a-z0-9_-]{1,80})?", re.ASCII,
)
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)


class RegisterInput(RequestInput, ReferralFields):
    return_to: str = Field(default="/", max_length=160)


class VerifyInput(TokenInput):
    browser_verifier: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)


class ConfirmInput(VerifyInput):
    password: SecretStr | None = Field(default=None, max_length=128)
    confirmation: SecretStr | None = Field(default=None, max_length=128)


class LoginInput(RequestInput):
    password: SecretStr = Field(min_length=1, max_length=128)


class OAuthStart(ReferralFields):
    browser_challenge: str = Field(pattern=r"^[a-f0-9]{64}$")
    intent: Literal["signup", "login"]
    return_to: str = Field(default="/", max_length=160)


class OAuthFinish(TokenInput):
    verifier: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)
    email: EmailStr | None = None


class GuardConnect(Contract):
    redirect_uri: str = Field(max_length=100)
    browser_challenge: str = Field(pattern=r"^[a-f0-9]{64}$")


class GuardRedeem(TokenInput):
    verifier: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)
    redirect_uri: str = Field(max_length=100)


@contextmanager
def account_database():
    try:
        with database() as connection:
            yield connection
    except (psycopg.Error, KeyError) as exc:
        raise HTTPException(503, "No pudimos acceder a las cuentas. Volvé a intentar.", headers=HEADERS) from exc


def return_target(value: str) -> str:
    if RETURN_TO.fullmatch(value):
        return value
    if any(ord(char) < 32 for char in value):
        return '/'
    try:
        target = urlsplit(value)
    except ValueError:
        return '/'
    if target.scheme or target.netloc or target.path not in {'/planes', '/planes/'}:
        return '/'
    if target.fragment and not re.fullmatch(r'[a-z0-9_-]{1,80}', target.fragment, re.ASCII):
        return '/'
    try:
        pairs = parse_qsl(target.query, strict_parsing=True)
    except ValueError:
        return '/'
    params = dict(pairs)
    if len(params) != len(pairs) or set(params) - {'aud', 'plan', 'tramo', 'productos'}:
        return '/'
    allowed = {'persona': {'free', 'plus', 'sueltos'}, 'empresa': {'pro', 'sueltos'}, 'partner': {'referred', 'reseller'}}
    audience = params.get('aud')
    if audience not in allowed or ('plan' in params and params['plan'] not in allowed[audience]):
        return '/'
    if 'tramo' in params and (audience != 'empresa' or not re.fullmatch(r'[1-9][0-9]{0,6}', params['tramo']) or int(params['tramo']) > 1000000):
        return '/'
    if 'productos' in params:
        products = params['productos'].split(',')
        available = {'verify', 'guard'} if audience == 'persona' else {'verify', 'guard', 'academy', 'simulator'} if audience == 'empresa' else set()
        if len(set(products)) != len(products) or not set(products) <= available or params.get('plan', 'sueltos') != 'sueltos':
            return '/'
    elif params.get('plan') == 'sueltos':
        return '/'
    return value


def email_required():
    if not mail_enabled():
        raise HTTPException(404, "El alta por correo no está disponible.", headers=HEADERS)


def provider_config(provider):
    try:
        return account_oidc.credentials(provider)
    except RuntimeConfigurationError:
        logger.error("No se pudo leer la configuración de acceso para %s.", provider)
        return None


@router.get("/capabilities")
def capabilities(response: Response):
    response.headers.update(HEADERS)
    return {"email_signup": mail_enabled(), "email_login": bool(site_origin()),
            "providers": {name: bool(provider_config(name)) for name in account_oidc.PROVIDERS},
            "guard_web_origin": site_origin() if _configured_extension_ids() else None,
            "guard_install_url": guard_install_url()}


def guard_install_url():
    value = os.getenv("HOOKLIGHT_GUARD_INSTALL_URL", "").strip()
    match = re.fullmatch(r"https://chromewebstore\.google\.com/detail/(?:[a-z0-9-]+/)?([a-p]{32})/?", value)
    return value if match and match[1] in _configured_extension_ids() else None


def email_owners(c, email):
    return c.execute(
        "SELECT id, oidc_issuer, oidc_subject, is_active, local_password_hash FROM app_users "
        "WHERE lower(email)=%s ORDER BY is_active DESC, created_at, id", (email,),
    ).fetchall()


def lock_email(c, email):
    c.execute("SELECT pg_advisory_xact_lock(hashtextextended('self-service-email:' || %s, 0))", (email,))


def collision(users, attempted_provider):
    user = users[0]
    if not user["is_active"]:
        return {"status": "unavailable"}
    issuer = user["oidc_issuer"]
    if issuer.startswith(ISSUER_PREFIX):
        method = issuer.removeprefix(ISSUER_PREFIX)
    elif issuer == "hooklight-local" and user["local_password_hash"]:
        method = "email"
    else:
        method = "original"
    return {"status": "collision", "method": method, "different_account": (
        attempted_provider != "email" and method == attempted_provider
    )}


def membership_for(c, user_id, email):
    membership = personal_membership_in_connection(c, user_id, email)
    if not membership:
        raise HTTPException(403, "Esta cuenta no tiene acceso personal habilitado.", headers=HEADERS)
    return membership


def session_result(membership, destination):
    lifetime = _token_lifetime_seconds()
    return {"status": "signed_in", "access_token": issue_access_token(membership, lifetime=lifetime),
            "token_type": "bearer", "expires_in": lifetime, "user": _membership_response(membership),
            "return_to": destination}


def create_account(c, *, email, provider, subject=None, password_hash=None):
    user = uuid4()
    c.execute("""INSERT INTO app_users(id, oidc_issuer, oidc_subject, email, local_password_hash, last_login_at)
        VALUES (%s,%s,%s,%s,%s,now())""", (user, ISSUER_PREFIX + provider, subject, email, password_hash))
    c.execute("INSERT INTO entitlement_subscribers(id,kind,user_id,plan_code) VALUES (%s,'person',%s,'free')",
              (uuid4(), user))
    return membership_for(c, user, email)


def queue_verification(c, email, destination, ip, *, provider="email", subject=None, challenge=None, referral_code=None):
    if referral_code:
        referral_code = resolve_code(c, referral_code)['referral_code']
    if increment(c, "account-verify-ip", ip) > 10 or increment(c, "account-verify-email", email) > 3:
        return None
    c.execute("DELETE FROM account_email_verifications WHERE expires_at < clock_timestamp()")
    c.execute("DELETE FROM password_recovery_limits WHERE window_start < now() - interval '1 day'")
    token = secrets.token_urlsafe(32)
    c.execute("""INSERT INTO account_email_verifications(digest,email,provider,subject,return_to,browser_challenge,referral_code)
              VALUES (%s,%s,%s,%s,%s,%s,%s)""", (digest(token), email, provider, subject, destination, challenge,referral_code))
    return token


def deliver_verification(email, token, oauth_state=None):
    try:
        token_fragment = f"{token}&account-proof={oauth_state}" if oauth_state else token
        send_account_link(email, fragment="account-verify", token=token_fragment,
                          subject="Confirmá tu correo de Hooklight",
                          instruction="Abrí este enlace para confirmar tu dirección y terminar de crear tu cuenta.")
    except Exception as exc:
        logger.error("No se pudo enviar la verificación de cuenta (%s).", type(exc).__name__)


@router.post("/register", status_code=202, dependencies=[Depends(MAIL_LIMIT)])
def register(payload: RegisterInput, request: Request, response: Response, tasks: BackgroundTasks):
    email_required()
    response.headers.update(HEADERS)
    email = str(payload.email).lower()
    with account_database() as c:
        token = queue_verification(c, email, return_target(payload.return_to), client_identifier(request), referral_code=payload.referral_code)
    if token:
        tasks.add_task(deliver_verification, email, token)
    return {"message": CHECK_INBOX}


def verification(c, payload, *, consume=False):
    sql = """SELECT * FROM account_email_verifications
             WHERE digest=%s AND expires_at > clock_timestamp()"""
    row = c.execute(sql + (" FOR UPDATE" if consume else ""), (digest(payload.token),)).fetchone()
    if not row:
        raise HTTPException(410, INVALID, headers=HEADERS)
    if row["browser_challenge"] and (not payload.browser_verifier or not hmac.compare_digest(
        bytes(row["browser_challenge"]), digest(payload.browser_verifier)
    )):
        raise HTTPException(403, "Abrí este enlace en el navegador donde elegiste el proveedor.", headers=HEADERS)
    return row


@router.post("/verify/check", dependencies=[Depends(CONFIRM_LIMIT)])
def check_verification(payload: VerifyInput, response: Response):
    email_required()
    response.headers.update(HEADERS)
    with account_database() as c:
        row = verification(c, payload)
        users = email_owners(c, row["email"])
        if users:
            return {**collision(users, row["provider"]), "return_to": row["return_to"]}
    return {"status": "verified", "email": row["email"], "provider": row["provider"]}


@router.post("/verify/confirm", dependencies=[Depends(CONFIRM_LIMIT)])
def confirm(payload: ConfirmInput, response: Response):
    email_required()
    response.headers.update(HEADERS)
    with account_database() as c:
        row = verification(c, payload, consume=True)
        email, provider, destination = row["email"], row["provider"], row["return_to"]
        subject = row["subject"]
        if subject:
            lock_subject(c, provider, subject)
            if linked_user(c, provider, subject):
                c.execute("DELETE FROM account_email_verifications WHERE digest=%s", (digest(payload.token),))
                return {"status": "use_login", "return_to": destination}
        lock_email(c, email)
        users = email_owners(c, email)
        if users:
            c.execute("DELETE FROM account_email_verifications WHERE digest=%s", (digest(payload.token),))
            return {**collision(users, provider), "return_to": destination}
        password_hash = None
        if provider == "email":
            if not payload.password or not payload.confirmation:
                raise HTTPException(422, "Ingresá la contraseña y su confirmación.", headers=HEADERS)
            password = payload.password.get_secret_value()
            if password != payload.confirmation.get_secret_value():
                raise HTTPException(422, "Las contraseñas no coinciden.", headers=HEADERS)
            password_hash = hash_password_for_request(password)
        membership = create_account(c, email=email, provider=provider, subject=subject, password_hash=password_hash)
        if row.get('referral_code'):
            bind_client(c,membership.user_id,row['referral_code'],provider)
        c.execute("DELETE FROM account_email_verifications WHERE digest=%s", (digest(payload.token),))
    return session_result(membership, destination)


@router.post("/login", dependencies=[Depends(limit_local_login)])
def login(payload: LoginInput, response: Response):
    if not site_origin():
        raise HTTPException(404, "El acceso por correo no está disponible.", headers=HEADERS)
    response.headers.update(HEADERS)
    email = str(payload.email).lower()
    from .login_lockout import ensure_unlocked, register_failure, register_success, locked_error
    # Bloqueo temporal y escalonado por cuenta (además del freno por IP y del tope diario por correo).
    ensure_unlocked("cuenta", email, headers=HEADERS)
    with account_database() as c:
        c.execute("DELETE FROM password_recovery_limits WHERE window_start < now() - interval '1 day'")
        attempts = increment(c, "account-login-email", email)
    if attempts > 20:
        raise HTTPException(429, "Demasiados intentos. Volvé a intentar más tarde.", headers=HEADERS)
    with account_database() as c:
        user = c.execute("""SELECT id,email,local_password_hash FROM app_users WHERE is_active
            AND oidc_issuer=%s AND lower(email)=%s FOR UPDATE""", (PUBLIC_EMAIL_ISSUER, email)).fetchone()
        if not user or not verify_password(payload.password.get_secret_value(), user["local_password_hash"]):
            seconds = register_failure("cuenta", email)
            if seconds:
                raise locked_error(seconds, HEADERS)
            raise HTTPException(401, "Correo o contraseña incorrectos.", headers=HEADERS)
        register_success("cuenta", email)
        membership = membership_for(c, user["id"], user["email"])
        c.execute("UPDATE app_users SET last_login_at=now() WHERE id=%s", (user["id"],))
        return session_result(membership, "/")


@router.post("/oauth/{provider}/start", dependencies=[Depends(OAUTH_LIMIT)])
def start(provider: ProviderName, payload: OAuthStart, response: Response):
    config = provider_config(provider)
    if not config:
        raise HTTPException(404, "Este método de acceso no está disponible.", headers=HEADERS)
    response.headers.update(HEADERS)
    verifier, state, nonce = (secrets.token_urlsafe(32) for _ in range(3))
    with account_database() as c:
        c.execute("DELETE FROM account_oauth_attempts WHERE expires_at < clock_timestamp()")
        referral_code = payload.referral_code if payload.intent == 'signup' else None
        if referral_code:
            referral_code = resolve_code(c,referral_code)['referral_code']
        c.execute("""INSERT INTO account_oauth_attempts
            (digest,browser_challenge,provider,signup,return_to,pkce_verifier,nonce,referral_code) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (digest(state), bytes.fromhex(payload.browser_challenge), provider, payload.intent == "signup",
             return_target(payload.return_to), verifier, nonce,referral_code))
    return {"authorization_url": account_oidc.authorization_url(provider, state, verifier, nonce, config)}


def provider_callback(provider, state, code):
    origin = site_origin()
    if not origin:
        raise HTTPException(404, "El acceso no está disponible.", headers=HEADERS)
    if not TOKEN.fullmatch(state):
        return RedirectResponse(f"{origin}/#account-sso-error=1", 303, headers=HEADERS)
    with account_database() as c:
        attempt = c.execute("""UPDATE account_oauth_attempts SET callback_received=true
            WHERE digest=%s AND provider=%s AND NOT callback_received AND expires_at > clock_timestamp()
            RETURNING pkce_verifier,nonce""", (digest(state), provider)).fetchone()
    if attempt and code and len(code) <= 4096:
        try:
            identity = account_oidc.exchange(provider, code, attempt["pkce_verifier"], attempt["nonce"])
        except (HTTPException, RuntimeConfigurationError, jwt.PyJWTError, ValueError, TypeError, KeyError):
            logger.warning("No se pudo verificar la respuesta de %s.", provider)
        else:
            with account_database() as c:
                c.execute("""UPDATE account_oauth_attempts SET subject=%s,email=%s,trusted_email=%s
                    WHERE digest=%s""", (identity.subject, identity.email, identity.trusted_email, digest(state)))
    return RedirectResponse(f"{origin}/#account-sso={state}", 303, headers=HEADERS)


@router.get("/oauth/{provider}/callback", include_in_schema=False)
def callback(provider: Literal["google", "microsoft"], state: str = "", code: str = ""):
    return provider_callback(provider, state, code)


@router.post("/oauth/apple/callback", include_in_schema=False)
async def apple_callback(request: Request):
    if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 16_384:
            raise HTTPException(413)
        body.extend(chunk)
    try:
        fields = parse_qs(body.decode("utf-8"), max_num_fields=12)
    except ValueError as exc:
        raise HTTPException(400) from exc
    return await run_in_threadpool(provider_callback, "apple", fields.get("state", [""])[0],
                                   fields.get("code", [""])[0])


def lock_subject(c, provider, subject):
    c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
              (f"self-service-subject:{provider}:{subject}",))


def linked_user(c, provider, subject):
    return c.execute("SELECT id,email,is_active FROM app_users WHERE oidc_issuer=%s AND oidc_subject=%s",
                     (ISSUER_PREFIX + provider, subject)).fetchone()


def existing_google_membership(c, provider, subject):
    if provider != 'google':
        return None
    # The original operator login and public Google login share a verified
    # Google subject. Reuse that identity without joining accounts by email.
    user = c.execute("SELECT id,email,is_active FROM app_users WHERE oidc_issuer=%s AND oidc_subject=%s",
                     (account_oidc.PROVIDERS['google'].issuer, subject)).fetchone()
    if not user:
        return None
    if not user['is_active']:
        return {'status': 'unavailable'}
    from psycopg.rows import tuple_row
    from .auth_repository import _context
    with c.cursor(row_factory=tuple_row) as cursor:
        membership = _context(cursor, user['id'], user['email'], 'products')
    if not membership:
        membership = personal_membership_in_connection(c, user['id'], user['email'])
    if not membership:
        return {'status': 'unavailable'}
    c.execute("UPDATE app_users SET last_login_at=now() WHERE id=%s", (user['id'],))
    return membership


def finish_attempt(c, attempt, payload, ip):
    provider, subject, destination = attempt["provider"], attempt["subject"], attempt["return_to"]
    if not subject:
        return {"status": "provider_error"}, None
    lock_subject(c, provider, subject)
    user = linked_user(c, provider, subject)
    if user:
        if not user["is_active"]:
            return {"status": "unavailable"}, None
        c.execute("UPDATE app_users SET last_login_at=now() WHERE id=%s", (user["id"],))
        return membership_for(c, user["id"], user["email"]), None
    existing = existing_google_membership(c, provider, subject)
    if existing is not None:
        return existing, None
    email = attempt["email"]
    if attempt["trusted_email"]:
        lock_email(c, email)
        users = email_owners(c, email)
        if users:
            return collision(users, provider), None
        if attempt["signup"]:
            member = create_account(c, email=email, provider=provider, subject=subject)
            if attempt.get('referral_code'):
                bind_client(c,member.user_id,attempt['referral_code'],provider)
            return member, None
    if not attempt["signup"]:
        return {"status": "use_signup", "method": provider}, None
    email_required()
    if not payload.email:
        return {"status": "email_required", "email": email}, None
    email = str(payload.email).lower()
    token = queue_verification(c, email, destination, ip, provider=provider, subject=subject,
                               challenge=attempt["browser_challenge"],referral_code=attempt.get('referral_code'))
    return {"status": "check_inbox", "message": CHECK_INBOX}, (email, token) if token else None


@router.post("/oauth/finish", dependencies=[Depends(CONFIRM_LIMIT)])
def finish(payload: OAuthFinish, request: Request, response: Response, tasks: BackgroundTasks):
    response.headers.update(HEADERS)
    with account_database() as c:
        attempt = c.execute("""SELECT * FROM account_oauth_attempts
            WHERE digest=%s AND callback_received AND expires_at > clock_timestamp() FOR UPDATE""",
            (digest(payload.token),)).fetchone()
        if not attempt or not hmac.compare_digest(bytes(attempt["browser_challenge"]), digest(payload.verifier)):
            raise HTTPException(410, "El acceso venció. Volvé a iniciarlo.", headers=HEADERS)
        result, verification_email = finish_attempt(c, attempt, payload, client_identifier(request))
        destination = attempt["return_to"]
        if not isinstance(result, dict) or result["status"] != "email_required":
            c.execute("DELETE FROM account_oauth_attempts WHERE digest=%s", (digest(payload.token),))
    if verification_email:
        tasks.add_task(deliver_verification, *verification_email, payload.token)
    if isinstance(result, dict):
        return {**result, "return_to": destination}
    return session_result(result, destination)


def guard_redirect(uri):
    match = CHROME_REDIRECT_RE.fullmatch(uri)
    if not site_origin() or not match or match[1] not in _configured_extension_ids():
        raise HTTPException(400, "Esta extensión de Guard no está autorizada.", headers=HEADERS)
    return uri


@router.post("/guard/connect", dependencies=[Depends(CONFIRM_LIMIT)])
def guard_connect(payload: GuardConnect, response: Response,
                  principal: AuthPrincipal = Depends(require_authenticated_user),
                  authorization: str = Header()):
    redirect = guard_redirect(payload.redirect_uri)
    response.headers.update(HEADERS)
    if principal.role != "member" or principal.organization_id is not None or principal.token_kind != "user":
        raise HTTPException(403, "Elegí tu cuenta personal para conectarla con Guard.", headers=HEADERS)
    with account_database() as c:
        user = c.execute("""SELECT local_password_changed_at FROM app_users
            WHERE id=%s AND lower(email)=lower(%s) AND is_active FOR UPDATE""",
            (principal.user_id, principal.email)).fetchone()
        if not user:
            raise HTTPException(401, "Volvé a iniciar sesión.", headers=HEADERS)
        verify_access_token(authorization.removeprefix("Bearer ").strip())
        member = membership_for(c, principal.user_id, principal.email)
        if not member.analysis_enabled:
            raise HTTPException(403, "Guard no está incluido en tu plan.", headers=HEADERS)
        token = secrets.token_urlsafe(32)
        c.execute("DELETE FROM account_guard_codes WHERE expires_at < clock_timestamp()")
        c.execute("""INSERT INTO account_guard_codes(digest,browser_challenge,redirect_uri,user_id,email,credential_stamp)
            VALUES (%s,%s,%s,%s,%s,%s)""", (digest(token), bytes.fromhex(payload.browser_challenge), redirect,
                                           member.user_id, member.email, user["local_password_changed_at"]))
    return {"redirect_url": f"{redirect}#code={token}"}


@router.post("/guard/redeem", dependencies=[Depends(CONFIRM_LIMIT)])
def guard_redeem(payload: GuardRedeem, response: Response):
    redirect = guard_redirect(payload.redirect_uri)
    response.headers.update(HEADERS)
    with account_database() as c:
        code = c.execute("""DELETE FROM account_guard_codes
            WHERE digest=%s AND browser_challenge=%s AND redirect_uri=%s AND expires_at > clock_timestamp()
            RETURNING user_id,email,credential_stamp""", (digest(payload.token), digest(payload.verifier), redirect)).fetchone()
        if not code:
            raise HTTPException(410, "Volvé a conectar Guard con Hooklight.", headers=HEADERS)
        user = c.execute("SELECT local_password_changed_at FROM app_users WHERE id=%s AND is_active FOR UPDATE",
                         (code["user_id"],)).fetchone()
        if not user or user["local_password_changed_at"] != code["credential_stamp"]:
            raise HTTPException(401, "Volvé a iniciar sesión.", headers=HEADERS)
        member = membership_for(c, code["user_id"], code["email"])
        if not member.analysis_enabled:
            raise HTTPException(403, "Guard no está incluido en tu plan.", headers=HEADERS)
        return session_result(member, "/")
