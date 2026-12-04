"""Platform-admin configuration; changes and audit commit together."""
import json,os
from datetime import date,time
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Request
from pydantic import BaseModel,ConfigDict,Field,SecretStr,model_validator
from .platform_administration import admin,cursor
from .platform_settings import settings
from .runtime_config import (is_local_environment,_is_temporary_https_url,mailgun_webhook_signing_key,
    campaign_runtime_enabled,production_tracking_origin_ready,operator_password_login_enabled)
from .passwords import verify_password,hash_password_for_request
from .rate_limit import rate_limit

router=APIRouter(prefix='/v1/platform/configuration',tags=['Configuración'])

class Policy(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    email_transport:Literal['mailpit','mailgun']
    allowed_start:str=Field(pattern=r'^\d{2}:\d{2}$')
    allowed_end:str=Field(pattern=r'^\d{2}:\d{2}$')
    work_start:str=Field(pattern=r'^\d{2}:\d{2}$')
    work_end:str=Field(pattern=r'^\d{2}:\d{2}$')
    daily_max:int=Field(ge=1,le=3)
    weekly_min:int=Field(ge=1,le=5)
    weekly_max:int=Field(ge=1,le=5)
    results_hours:int=Field(ge=24,le=168)
    timezone:Literal['America/Argentina/Buenos_Aires','America/Argentina/Cordoba','America/Argentina/Mendoza']
    holidays_mode:Literal['brand','all']
    holiday_extras:dict[str,str]=Field(max_length=100)
    ai_provider:Literal['none','groq']
    analysis_ai:bool
    search_provider:Literal['none','brave']
    admin_notifications:bool

    @model_validator(mode='after')
    def validate_policy(self):
        a,b,c,d=map(time.fromisoformat,[self.allowed_start,self.allowed_end,self.work_start,self.work_end])
        if not time(7)<=a<=c<d<=b<=time(23):
            raise ValueError('La franja laboral debe estar dentro del horario permitido; límite seguro 07–23.')
        if self.weekly_min>self.weekly_max:raise ValueError('El mínimo semanal no puede superar el máximo.')
        if self.weekly_max<self.daily_max:raise ValueError('El máximo semanal debe cubrir el máximo diario.')
        if self.analysis_ai and self.ai_provider!='groq':raise ValueError('El refuerzo requiere Groq.')
        for key,name in self.holiday_extras.items():
            day=date.fromisoformat(key)
            if not 2026<=day.year<=2028 or not 2<=len(name.strip())<=120:raise ValueError('Las excepciones requieren fecha 2026–2028 y nombre de 2–120 caracteres.')
        return self

class Update(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_version:int=Field(ge=1,strict=True)
    policy:Policy
    confirmation:str=Field(default='',max_length=100)

def capabilities(c):
    local=is_local_environment()
    checks={
      'tracking_https':_is_temporary_https_url(os.getenv('HOOKLIGHT_PUBLIC_BASE_URL','')) if local else production_tracking_origin_ready(),
      'credencial_mailgun':bool(os.getenv('HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID','').strip()),
      'firma_webhooks':len(mailgun_webhook_signing_key())>=16,
      'webhooks_preparados':os.getenv('HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY')=='true',
      'destinatarios_autorizados':c.execute('SELECT EXISTS(SELECT 1 FROM local_test_email_authorizations WHERE active) AS yes').fetchone()['yes']}
    return dict(local=local,mailgun_checks=checks,mailgun_ready=campaign_runtime_enabled() and all(checks.values()),
      groq_configured=bool(os.getenv('GROQ_API_KEY','').strip()),
      brave_configured=bool(os.getenv('BRAVE_SEARCH_API_KEY','').strip()),
      domain='mg.hooklight.org',domain_verification='managed_on_server',
      mailpit_host=os.getenv('HOOKLIGHT_MAILPIT_HOST','mailpit'),
      identity_provider='LOCAL' if local else 'OIDC',review_copy=os.getenv('HOOKLIGHT_CONFIGURATION_QA')=='true')

@router.get('')
def load(principal=Depends(admin)):
    with cursor(principal) as c:
        policy,version=settings(c)
        user=c.execute('SELECT display_name,email,oidc_issuer FROM app_users WHERE id=%s',(principal.user_id,)).fetchone()
        from .campaign_policy import CALENDAR
        return dict(policy=policy,version=version,capabilities=capabilities(c),
            account=dict(name=user['display_name'] or user['email'],email=user['email'],password_editable=operator_password_login_enabled() and user['oidc_issuer']=='hooklight-local'),
            holidays=CALENDAR)

@router.put('')
def save(payload:Update,principal=Depends(admin)):
    with cursor(principal,True) as c:
        old,version=settings(c)
        if version!=payload.expected_version:raise HTTPException(409,'La configuración cambió. Actualizá antes de guardar.')
        new=payload.policy.model_dump();caps=capabilities(c)
        if is_local_environment() and new['search_provider']!='none':raise HTTPException(422,'La búsqueda externa está bloqueada en LOCAL.')
        if new['search_provider']=='brave' and not caps['brave_configured']:raise HTTPException(409,'Brave debe ser preparado en el servidor.')
        if new['ai_provider']=='groq' and old['ai_provider']!='groq' and not caps['groq_configured']:raise HTTPException(409,'Falta la credencial Groq del servidor.')
        if new['analysis_ai'] and not old['analysis_ai'] and not caps['groq_configured']:raise HTTPException(409,'El refuerzo requiere la credencial Groq preparada en el servidor.')
        if new['email_transport']=='mailgun':
            if not caps['mailgun_ready']:raise HTTPException(409,{'message':'Mailgun no está preparado en el servidor. No se cambió el modo.', 'missing':[k for k,v in caps['mailgun_checks'].items() if not v]})
            if old['email_transport']!='mailgun' and payload.confirmation!='ACTIVAR MAILGUN REAL':raise HTTPException(422,'Escribí ACTIVAR MAILGUN REAL para habilitar entregas reales.')
        if new['email_transport']!=old['email_transport']:
            # Never reinterpret a queued/claimed delivery under another transport.
            pending=c.execute("""SELECT EXISTS(SELECT 1 FROM campaign_execution_units WHERE state IN ('claimed','dispatching','uncertain'))
              OR EXISTS(SELECT 1 FROM campaign_deliveries WHERE status IN ('planned','claimed'))
              OR EXISTS(SELECT 1 FROM live_test_runs WHERE state IN ('armed','reserved','accepted_unconfirmed')) AS yes""").fetchone()['yes']
            if pending:raise HTTPException(409,'Hay envíos pendientes o sin confirmar. Resolvelos antes de cambiar el transporte.')
        if old==new:return dict(saved=True,version=version)
        c.execute('UPDATE platform_configuration SET document=%s::jsonb,version=version+1,updated_by=%s,updated_at=now() WHERE singleton',(json.dumps(new),principal.user_id))
    return dict(saved=True,version=version+1)

class PasswordInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    current_password:SecretStr=Field(min_length=1,max_length=128)
    new_password:SecretStr=Field(min_length=8,max_length=128)
    confirmation:SecretStr=Field(min_length=8,max_length=128)

password_limit=rate_limit(namespace='configuration-password',limit=5,window_seconds=300)

@router.post('/password')
def change_password(payload:PasswordInput,request:Request,principal=Depends(admin)):
    password_limit(request)
    new=payload.new_password.get_secret_value()
    if new!=payload.confirmation.get_secret_value():raise HTTPException(422,'Las contraseñas nuevas no coinciden.')
    if new==payload.current_password.get_secret_value():raise HTTPException(422,'Elegí una contraseña diferente.')
    with cursor(principal,True) as c:
        user=c.execute('SELECT oidc_issuer,local_password_hash FROM app_users WHERE id=%s FOR UPDATE',(principal.user_id,)).fetchone()
        if not operator_password_login_enabled() or user['oidc_issuer']!='hooklight-local':raise HTTPException(409,'La contraseña se administra en el proveedor de identidad del servidor.')
        if not user['local_password_hash'] or not verify_password(payload.current_password.get_secret_value(),user['local_password_hash']):raise HTTPException(403,'La contraseña actual no es correcta.')
        c.execute('UPDATE app_users SET local_password_hash=%s,local_password_changed_at=clock_timestamp() WHERE id=%s',(hash_password_for_request(new),principal.user_id))
    return dict(changed=True,reauthenticate=True)
