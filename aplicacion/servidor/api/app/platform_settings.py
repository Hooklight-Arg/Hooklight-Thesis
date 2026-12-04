"""Durable platform policy. No process environment mutation or secret storage."""
import os
from .admin_audit import system_connect as connect

DEFAULTS = dict(allowed_start='07:00',allowed_end='23:00',work_start='09:00',work_end='18:00',
    daily_max=1,weekly_min=2,weekly_max=3,results_hours=72,timezone='America/Argentina/Buenos_Aires',
    holidays_mode='brand',holiday_extras={},analysis_ai=False)

def defaults():
    return dict(DEFAULTS,email_transport=os.getenv('HOOKLIGHT_EMAIL_TRANSPORT','disabled'),
        ai_provider=os.getenv('HOOKLIGHT_AI_PROVIDER','none'),
        search_provider='none' if os.getenv('HOOKLIGHT_ENVIRONMENT','local')=='local' else os.getenv('HOOKLIGHT_SEARCH_PROVIDER','none'),
        admin_notifications=os.getenv('HOOKLIGHT_ADMIN_NOTIFICATION_EMAIL_ENABLED','false')=='true')

def settings(connection=None):
    def read(c):
        row=c.execute('SELECT document,version FROM platform_configuration WHERE singleton').fetchone()
        return dict(defaults(),**row[0]),row[1]
    if connection is not None:
        row=connection.execute('SELECT document,version FROM platform_configuration WHERE singleton').fetchone()
        return dict(defaults(),**row['document']),row['version']
    with connect(os.environ['HOOKLIGHT_DATABASE_URL'],connect_timeout=3) as c:
        c.read_only=True
        return read(c)

def value(name):
    return settings()[0][name]

def runtime_value(name,default=None):
    keys={'HOOKLIGHT_EMAIL_TRANSPORT':'email_transport','HOOKLIGHT_AI_PROVIDER':'ai_provider',
          'HOOKLIGHT_SEARCH_PROVIDER':'search_provider','HOOKLIGHT_ADMIN_NOTIFICATION_EMAIL_ENABLED':'admin_notifications'}
    if name=='HOOKLIGHT_MODE':
        return 'local_live_test' if value('email_transport')=='mailgun' else 'local_safe'
    if name=='HOOKLIGHT_LIVE_TEST_SEND_ENABLED':
        return 'true' if value('email_transport')=='mailgun' else 'false'
    if name in keys:
        result=value(keys[name])
        return str(result).lower() if isinstance(result,bool) else result
    return os.getenv(name,default)
