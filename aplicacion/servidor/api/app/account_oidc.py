"""OIDC clients for the public account flow."""
import os
from dataclasses import dataclass
from urllib.parse import urlencode
from uuid import UUID

import jwt
from fastapi import HTTPException
from pydantic import EmailStr, TypeAdapter, ValidationError

from .account_mail import configured_origin, site_origin
from .auth import _base64url, _get_json, _post_form_json
from .password_recovery import digest
from .runtime_config import read_secret


@dataclass(frozen=True)
class Provider:
    authorization: str
    token: str
    jwks: str
    issuer: str
    scope: str


MICROSOFT = "https://login.microsoftonline.com"
PROVIDERS = {
    "google": Provider(
        "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token",
        "https://www.googleapis.com/oauth2/v3/certs", "https://accounts.google.com", "openid email",
    ),
    "microsoft": Provider(
        f"{MICROSOFT}/common/oauth2/v2.0/authorize", f"{MICROSOFT}/common/oauth2/v2.0/token",
        f"{MICROSOFT}/common/discovery/v2.0/keys", f"{MICROSOFT}/{{tenantid}}/v2.0", "openid email",
    ),
    "apple": Provider(
        "https://appleid.apple.com/auth/authorize", "https://appleid.apple.com/auth/token",
        "https://appleid.apple.com/auth/keys", "https://appleid.apple.com", "email",
    ),
}
EMAIL = TypeAdapter(EmailStr)


@dataclass(frozen=True)
class Identity:
    subject: str
    email: str | None
    trusted_email: bool


def credentials(provider: str) -> tuple[str, str, str] | None:
    origin = configured_origin("HOOKLIGHT_ACCOUNT_CALLBACK_ORIGIN")
    prefix = f"HOOKLIGHT_ACCOUNT_{provider.upper()}_CLIENT_"
    client_id = os.getenv(prefix + "ID", "").strip()
    if not (site_origin() and origin and client_id):
        return None
    if provider == "apple" and not origin.startswith("https://"):
        return None
    secret = read_secret(prefix + "SECRET", prefix + "SECRET_FILE")
    if not secret:
        return None
    return client_id, secret, f"{origin}/v1/auth/account/oauth/{provider}/callback"


def authorization_url(provider: str, state: str, verifier: str, nonce: str, config: tuple[str, str, str]) -> str:
    client_id, _, redirect_uri = config
    settings = PROVIDERS[provider]
    params = dict(client_id=client_id, redirect_uri=redirect_uri, scope=settings.scope,
                  response_type="code", state=state, nonce=nonce)
    if provider == "apple":
        params["response_mode"] = "form_post"
    else:
        params.update(code_challenge=_base64url(digest(verifier)), code_challenge_method="S256",
                      prompt="select_account")
    return settings.authorization + "?" + urlencode(params)


def validate_identity(provider: str, token: str, client_id: str, nonce: str) -> Identity:
    settings = PROVIDERS[provider]
    issuer = settings.issuer
    if provider == "microsoft":
        # Use the unverified tenant only to select the exact expected issuer.
        unsigned = jwt.decode(token, options={"verify_signature": False})
        tenant = str(UUID(unsigned.get("tid", "")))
        if tenant != unsigned["tid"]:
            raise ValueError("Invalid tenant ID")
        issuer = issuer.format(tenantid=tenant)
    kid = jwt.get_unverified_header(token).get("kid")
    if not isinstance(kid, str) or not kid:
        raise ValueError("Missing signing key ID")
    keys = _get_json(settings.jwks, headers={"Accept": "application/json"})["keys"]
    matches = [
        key for key in keys if key.get("kid") == kid and key.get("kty") == "RSA"
        and key.get("use", "sig") == "sig" and key.get("alg", "RS256") == "RS256"
        and (provider != "microsoft" or key.get("issuer") in {settings.issuer, issuer})
    ]
    if len(matches) != 1:
        raise ValueError("Invalid signing key")
    verified = jwt.decode(token, jwt.PyJWK.from_dict(matches[0], algorithm="RS256"),
                          algorithms=["RS256"], audience=client_id, issuer=issuer,
                          options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"],
                                   "strict_aud": True}, leeway=30)
    if verified["nonce"] != nonce or not verified["sub"] or len(verified["sub"]) > 255:
        raise ValueError("Invalid identity claims")
    try:
        email = EMAIL.validate_python(verified.get("email")).lower()
    except ValidationError:
        email = None
    email_verified = verified.get("email_verified") is True or verified.get("email_verified") == "true"
    trusted_email = bool(email and email_verified and (provider == "apple" or (
        provider == "google" and (email.endswith("@gmail.com") or (
            isinstance(verified.get("hd"), str) and email.rsplit("@", 1)[1] == verified["hd"].lower()
        ))
    )))
    subject = verified["sub"]
    if provider == "microsoft":
        subject = f"{tenant}:{subject}"
    return Identity(subject, email, trusted_email)


def exchange(provider: str, code: str, verifier: str, nonce: str) -> Identity:
    config = credentials(provider)
    if not config:
        raise HTTPException(404, "Este método de acceso no está disponible.")
    client_id, secret, redirect_uri = config
    fields = dict(grant_type="authorization_code", client_id=client_id, client_secret=secret,
                  redirect_uri=redirect_uri, code=code)
    if provider != "apple":
        fields["code_verifier"] = verifier
    reply = _post_form_json(PROVIDERS[provider].token, fields)
    token = reply.get("id_token")
    if not isinstance(token, str) or len(token) > 16000:
        raise ValueError("Invalid ID token")
    return validate_identity(provider, token, client_id, nonce)
