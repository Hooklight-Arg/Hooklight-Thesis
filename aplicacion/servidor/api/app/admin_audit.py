"""Request identity propagated to every PostgreSQL connection, without changing transactions."""
from contextvars import ContextVar
from uuid import UUID,uuid4
import re

identity=ContextVar('hooklight_audit_identity',default=None)

def connect(*args,**kwargs):
    import psycopg
    actor=identity.get()
    if actor:
        # Startup options do not open a transaction: read-only/isolation semantics stay intact.
        options=kwargs.pop('options','')
        for key,value in actor.items():
            if not re.fullmatch(r'[a-zA-Z0-9_./:-]+',str(value)):
                raise ValueError('Invalid audit context')
            options+=f' -c hooklight.audit_{key}={value}'
        kwargs['options']=options.strip()
    return psycopg.connect(*args,**kwargs)

async def request_identity(request,call_next):
    from .auth import require_authenticated_user
    from fastapi import HTTPException
    from starlette.concurrency import run_in_threadpool
    token=None
    if request.method in {'POST','PUT','PATCH','DELETE'} and request.headers.get('authorization','').startswith('Bearer '):
        try:
            principal=await run_in_threadpool(require_authenticated_user,request.headers['authorization'])
            # Technical identities are explicitly distinguished from humans.
            path=re.sub(r'[^a-zA-Z0-9_./:-]','_',request.url.path)[:240]
            token=identity.set(dict(actor_id=str(UUID(principal.user_id)),role=principal.role,
                kind=principal.token_kind,request_id=str(uuid4()),action=request.method+':'+path))
        except HTTPException:
            pass # Owning dependencies return the original authorization failure.
    try:return await call_next(request)
    finally:
        if token is not None:identity.reset(token)
