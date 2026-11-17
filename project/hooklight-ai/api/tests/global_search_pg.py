"""HTTP/RLS search regression. Requires the isolated P3 fixture, never the live DB."""
import json,os,time,re
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import psycopg
assert 'p3-buscador-base/hooklight_p3_qa' in os.environ['HOOKLIGHT_DATABASE_URL']
F=json.loads(Path('/qa/credenciales/accesos.json').read_text())
TOKENS={}
for key,user in F['users'].items():
 req=Request('http://127.0.0.1:8010/v1/auth/local-login',data=json.dumps(dict(email=user['email'],password=user['password'],context='auto')).encode(),headers={'Content-Type':'application/json'})
 with urlopen(req,timeout=30) as r:TOKENS[key]=json.load(r)['access_token']
Path('/qa/credenciales/tokens.json').write_text(json.dumps(TOKENS))
BASE='http://127.0.0.1:8010';checks=[];latencies=[]
def request(path,payload=None,token=None,expected=200):
 headers={'Content-Type':'application/json'}
 if token:headers['Authorization']='Bearer '+token
 req=Request(BASE+path,data=json.dumps(payload).encode() if payload is not None else None,headers=headers)
 start=time.monotonic()
 try:
  with urlopen(req,timeout=30) as r:code=r.status;body=json.load(r);cache=r.headers.get('Cache-Control')
 except HTTPError as e:code=e.code;body=json.load(e);cache=None
 if '/global-search' in path and code==200:
  assert cache=='no-store';latencies.append((time.monotonic()-start)*1000)
 assert code==expected,(path,code,body)
 return body

def search(key,q='clinica',partner=False,expected=200,**extra):
 return request('/v1/'+('partner' if partner else 'operator')+'/global-search',dict(query=q,**extra),TOKENS[key],expected)
def items(value):return [r for g in value['groups'] for r in g['items']]
def record(name):checks.append(name);print('PASS',name)
def group(value,kind):return next(g for g in value['groups'] if g['kind']==kind)
for panel in ['operator','partner']:request('/v1/'+panel+'/global-search',{'query':'clinica'},expected=401)
search('member',expected=403);search('member',partner=True,expected=403)
search('restricted',partner=True,expected=403);search('partner-a',expected=403)
record('401 sin sesión; 403 miembro y panel de otro rol')
for key,partner in [('admin',False),('restricted',False),('analyst',False),('partner-a',True),('partner-b',True),('partner-analyst',True),('partner-manager',True)]:
 for term in ['','c','  c  ']:assert search(key,term,partner=partner)['groups']==[]
 search(key,'x'*161,partner=partner,expected=422)
 assert items(search(key,'clinica',partner=partner))==items(search(key,'CLÍNICA',partner=partner))
 for term in ["%' OR true --",'%%%%','contacto-p3@example.com','inexistenteP3zzz']:
  assert not items(search(key,term,partner=partner))
 value=search(key,'clinica',partner=partner)
 assert all(len(g['items'])<=5 for g in value['groups'])
 assert not re.search(r'[^\s]+@[^\s]+',json.dumps(value))
 assert all(set(row)=={'kind','id','title','context','href'} for row in items(value))
 record(key+': mínimo/largo/tildes/literales/privacidad/5 por grupo')
for key,partner in [('restricted',False),('analyst',False),('partner-a',True),('partner-analyst',True),('partner-manager',True)]:
 assert not items(search(key,'cedro',partner=partner))
 assert not items(search(key,'directa p3',partner=partner))
 assert not items(search(key,'Equipo partner-b',partner=partner))
 assert not items(search(key,'P3 partner-b',partner=partner,group='user'))
 assert not items(search(key,'Pro',partner=partner,group='subscriber'))
 record(key+': organizaciones/campañas/usuarios ajenos y suscriptores excluidos')
for key,partner in [('restricted',False),('partner-a',True)]:
 first=group(search(key,'clinica',partner=partner,group='campaign'),'campaign')
 second=group(search(key,'clinica',partner=partner,group='campaign',offset=20),'campaign')
 assert first['total']==second['total']==30
 assert len(first['items'])==20 and len(second['items'])==10
 ids={r['id'] for r in first['items']+second['items']}
 assert len(ids)==30 and 'p3-a2-0' in ids and 'p3-b-00' not in ids and 'p3-direct-00' not in ids
 assert not items(search(key,'clinica',partner=partner,group='campaign',offset=40))
 record(key+': 30 campañas propias de 2 clientes, páginas 20+10 sin duplicados')
assert len(group(search('analyst','clinica',group='campaign'),'campaign')['items'])==20
assert not items(search('analyst','P3',group='user'))
assert not items(search('partner-analyst','Equipo',partner=True,group='user'))
assert not items(search('partner-manager','Equipo',partner=True,group='user'))
assert group(search('partner-a','Equipo',partner=True,group='user'),'user')['total']==3
record('Analistas sin datos individuales; equipo solo administrador Partner')
search('partner-a',partner=True,portfolio_id=F['organizations']['partner-b'],expected=404)
search('restricted',portfolio_id=F['organizations']['partner-a'],expected=422)
request('/v1/operator/global-search',{'query':'clinica','scope':'global'},TOKENS['restricted'],422)
record('Cartera ajena rechazada; parámetros de escalada de alcance rechazados')
for kind,q in [('user','P3 partner-b'),('partner','Partner Cedro'),('subscriber','Clínica'),('plan','Pro'),('product','Verificación')]:
 assert group(search('admin',q,group=kind),kind)['total']>0
record('Administrador encuentra usuarios, partners, suscriptores, planes y productos')
# Revocation after a successful lookup must take effect on the same token.
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
 c.execute('DELETE FROM operator_scopes WHERE user_id=%s AND organization_id=%s',(F['users']['restricted']['id'],F['organizations']['a2']))
try:assert not items(search('restricted','Segunda Alamo'))
finally:
 with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:c.execute('INSERT INTO operator_scopes(user_id,organization_id) VALUES(%s,%s)',(F['users']['restricted']['id'],F['organizations']['a2']))
record('Revocación inmediata de alcance sin caché')
# Request bodies are not stored in the audit tables.
marker='p3-consulta-privada-'+str(time.time_ns())
search('admin',marker)
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
 for table in ['platform_operation_audit','security_audit_logs','partner_audit_logs']:
  assert c.execute('SELECT count(*) FROM '+table+' WHERE details::text LIKE %s',('%'+marker+'%',)).fetchone()[0]==0
record('Texto de consulta ausente de auditorías')
# Limit is per user, shared across both endpoints and sessions.
for attempt in range(100):
 try:search('partner-b','limite',partner=True)
 except AssertionError as exc:
  assert exc.args[0][1]==429;break
else:raise AssertionError('No se aplicó límite de frecuencia')
assert items(search('admin','clinica'))
record('90 búsquedas por usuario/minuto; otra cuenta conserva acceso')
result=dict(passed=len(checks),checks=checks,requests_measured=len(latencies),latency_ms=dict(min=round(min(latencies),1),max=round(max(latencies),1),p50=round(sorted(latencies)[len(latencies)//2],1)))
Path('/qa/api-resultados.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False))
