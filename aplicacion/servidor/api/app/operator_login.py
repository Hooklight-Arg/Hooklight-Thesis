"""Password entry for existing operators and partners; no signup or privilege assignment."""
from fastapi import APIRouter, Depends, HTTPException, Response
from .auth import authenticate_operator_password, authenticate_partner_password
from .models import LocalLoginRequest, OIDCExchangeResponse
from .password_recovery import PrivateInputRoute
from .rate_limit import limit_local_login

router = APIRouter(prefix='/v1/auth', route_class=PrivateInputRoute)


@router.post('/operator-login', response_model=OIDCExchangeResponse,
             dependencies=[Depends(limit_local_login)])
def operator_login(payload: LocalLoginRequest, response: Response):
    return _private(authenticate_operator_password, payload, response)


@router.post('/partner-login', response_model=OIDCExchangeResponse,
             dependencies=[Depends(limit_local_login)])
def partner_login(payload: LocalLoginRequest, response: Response):
    return _private(authenticate_partner_password, payload, response)


def _private(authenticate, payload, response):
    response.headers['Cache-Control'] = 'no-store'
    try:
        return authenticate(payload)
    except HTTPException as exc:
        exc.headers = {**(exc.headers or {}), 'Cache-Control': 'no-store'}
        raise
