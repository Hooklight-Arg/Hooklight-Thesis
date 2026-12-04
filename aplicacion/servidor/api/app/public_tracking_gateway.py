"""Minimal tunnel origin. No auth UI, database, keys, or arbitrary proxy paths."""
import asyncio
import re
import time
import urllib.error
import urllib.request
import urllib.parse
from collections import deque
from uuid import UUID
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
_requests = deque()
MAX_BODY = 65536


@app.middleware('http')
async def limits(request, call_next):
    now=time.monotonic()
    while _requests and _requests[0]<now-60: _requests.popleft()
    if len(_requests)>=120: return Response(status_code=429,headers={'Retry-After':'60'})
    _requests.append(now)
    response=await call_next(request)
    response.headers['Cache-Control']='no-store'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['X-Content-Type-Options']='nosniff'
    return response


def forward(path, body=None):
    req=urllib.request.Request('http://hooklight-ai:8010'+path,data=body,
        headers={'Content-Type':'application/json'} if body is not None else {},
        method='POST' if body is not None else 'GET')
    try:
        response=urllib.request.urlopen(req,timeout=10)
    except urllib.error.HTTPError as exc:
        response=exc
    except (urllib.error.URLError,TimeoutError,ConnectionError):
        return Response(status_code=503)
    with response:
        return Response(response.read(2_000_000),status_code=response.status,
            media_type=response.headers.get_content_type())


@app.get('/track/local/{delivery_id}/{event}')
async def track(delivery_id: UUID,event: str,request: Request):
    sig=request.query_params.get('sig','')
    if event not in {'open.gif','click'} or not re.fullmatch(r'[A-Za-z0-9_-]{43}',sig):
        raise HTTPException(404)
    return await asyncio.to_thread(forward,f'/track/local/{delivery_id}/{event}?sig={sig}')


@app.post('/webhooks/mailgun')
async def webhook(request: Request):
    if request.headers.get('content-type','').split(';')[0]!='application/json':
        raise HTTPException(415)
    body=bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body)>MAX_BODY: raise HTTPException(413)
    return await asyncio.to_thread(forward,'/webhooks/mailgun',bytes(body))


@app.get('/track/local/preflight')
async def preflight(timestamp: int, nonce: str, signature: str):
    if not re.fullmatch(r'[a-f0-9]{32}',nonce) or not re.fullmatch(r'[a-f0-9]{64}',signature):
        raise HTTPException(404)
    path='/track/local/preflight?'+urllib.parse.urlencode({'timestamp':timestamp,'nonce':nonce,'signature':signature})
    return await asyncio.to_thread(forward,path)
