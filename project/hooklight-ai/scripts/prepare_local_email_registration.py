"""Prepare the email-only backport for an explicitly supplied older LOCAL app.

This builds files only: it never changes Docker, PostgreSQL or credentials.
The installed production application already contains the full public flow.
"""
import argparse, ast, shutil
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--baseline-app',type=Path,required=True,help='Read-only copy of the older installed /app/app')
parser.add_argument('--output',type=Path,required=True,help='New candidate directory; must not exist')
parser.add_argument('--base-image',required=True,help='Image reference of that exact baseline')
args=parser.parse_args()
root=Path(__file__).resolve().parents[3]
src=root/'project/hooklight-ai/api/app';candidate=args.output.resolve()
baseline=args.baseline_app.resolve()
assert (baseline/'main.py').is_file() and (baseline/'auth.py').is_file(),'Expected an application directory'
assert not candidate.exists(),'Candidate already exists'
shutil.copytree(baseline,candidate/'app')
def read(p):return p.read_text(encoding='utf-8-sig')
def block(text,name):
    n=next(n for n in ast.parse(text).body if getattr(n,'name',None)==name)
    first=min([n.lineno]+[d.lineno for d in getattr(n,'decorator_list',[])])
    return ''.join(text.splitlines(keepends=True)[first-1:n.end_lineno])+'\n\n'
s=read(src/'self_service.py')
header='''"""Email account backport for the older LOCAL runtime; uses the reviewed public flow."""
import hmac,logging,re,secrets
from contextlib import contextmanager
from urllib.parse import parse_qsl,urlsplit
from uuid import uuid4
import psycopg
from fastapi import APIRouter,BackgroundTasks,Depends,HTTPException,Request,Response
from pydantic import Field,SecretStr
from .account_mail import mail_enabled,send_account_link,site_origin
from .auth import _membership_response,_token_lifetime_seconds,issue_access_token
from .entitlements import personal_membership_in_connection
from .password_recovery import HEADERS,PUBLIC_EMAIL_ISSUER,PrivateInputRoute,RequestInput,TokenInput,database,digest,increment
from .passwords import hash_password_for_request,verify_password
from .rate_limit import client_identifier,limit_local_login,rate_limit
router=APIRouter(prefix='/v1/auth/account',route_class=PrivateInputRoute)
logger=logging.getLogger(__name__)
ISSUER_PREFIX='hooklight-self-service-'
INVALID='El enlace venció o ya fue usado. Pedí uno nuevo.'
CHECK_INBOX='Si el correo puede recibir mensajes de Hooklight, te llegará un enlace para continuar.'
MAIL_LIMIT=rate_limit(namespace='account-mail',limit=10,window_seconds=3600,private=True)
CONFIRM_LIMIT=rate_limit(namespace='account-confirm',limit=25,window_seconds=600,private=True)
RETURN_TO=re.compile(r'/(?:(?:index|privacidad|terminos|404)\\.html|soluciones/[a-z-]+\\.html|guias/[a-z-]+\\.html|planes/?)?(?:#[a-z0-9_-]{1,80})?',re.ASCII)
class RegisterInput(RequestInput):
    return_to:str=Field(default='/',max_length=160)
    referral_code:str|None=Field(default=None,max_length=64)
'''
names=['VerifyInput','ConfirmInput','LoginInput','account_database','return_target','email_required',
       'email_owners','lock_email','collision','membership_for','session_result','create_account',
       'queue_verification','deliver_verification','register','verification','check_verification','confirm','login']
out=header+'\n'+''.join(block(s,n) for n in names)
out=out.replace("        referral_code = resolve_code(c, referral_code)['referral_code']","        raise HTTPException(422,'Este entorno LOCAL no tiene activo el registro por referido.')")
out=out.replace('browser_challenge,referral_code)','browser_challenge)').replace('VALUES (%s,%s,%s,%s,%s,%s,%s)', 'VALUES (%s,%s,%s,%s,%s,%s)').replace('destination, challenge,referral_code)', 'destination, challenge)')
out=out.replace("        if row.get('referral_code'):\n            bind_client(c,membership.user_id,row['referral_code'],provider)\n",'')
begin=out.index('        if subject:\n',out.index('def confirm('));end=out.index('        lock_email(c, email)',begin)
out=out[:begin]+"        if provider != 'email' or subject:\n            raise HTTPException(410,INVALID,headers=HEADERS)\n"+out[end:]
# No external provider is added to LOCAL. Its pre-existing operator Google login remains intact.
out+='''@router.get('/capabilities')
def capabilities(response:Response):
    response.headers.update(HEADERS)
    return dict(email_signup=mail_enabled(),email_login=bool(site_origin()),providers={},guard_install_url=None)
'''
(candidate/'app/self_service_email.py').write_text(out,encoding='utf-8')
for name in ['account_mail.py','password_recovery.py','rate_limit.py']:shutil.copy2(src/name,candidate/'app'/name)
p=candidate/'app/main.py';text=read(p)
assert 'self_service_router' not in text and 'self_service_email_router' not in text,'Baseline already has public registration'
text+='\nfrom .self_service_email import router as self_service_email_router\napp.include_router(self_service_email_router)\n'
p.write_text(text,encoding='utf-8')
p=candidate/'app/auth.py';text=read(p)
for name in ['issue_access_token','verify_access_token']:
    old=block(text,name).rstrip();new=block(read(src/'auth.py'),name).rstrip()
    text=text.replace(old,new,1)
p.write_text(text,encoding='utf-8')
(candidate/'Dockerfile').write_text('FROM '+args.base_image+'\nCOPY app/ /app/app/\n')
for name in ['self_service_email.py','auth.py','password_recovery.py']:
    ast.parse(read(candidate/'app'/name))
print('LOCAL candidate prepared: email registration + account recovery only')
