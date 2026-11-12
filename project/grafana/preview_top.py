"""Prepare a separate review dashboard; never overwrite the provisioned one.

Only presentation changes. The cohort SQL is reused byte for byte; results
are aggregate-only. POST creates/updates only the explicitly named LOCAL preview.
"""
import argparse
import base64
import copy
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.request import Request, urlopen

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
LIVE=HERE/'dashboards/Hooklight-Dashboard.json'
OUT=ROOT/'outputs/grafana-top-preview'
UID='hooklight-top-preview'
COHORT=(HERE/'queries/cohort.sql').read_text(encoding='utf-8').strip()
REMOVE={1,6,2,3,12,13,32}
RISK_DESCRIPTION='De todas las personas que recibieron el phishing, cuántas abrieron el correo y cuántas hicieron clic. Es la exposición real de la empresa.'
EFFECT_DESCRIPTION='De las personas que abrieron el correo, cuántas cayeron en el clic. Mide qué tan convincente fue el engaño.'
DS={'type':'postgres','uid':'hooklight-postgres'}


def sql(population):
    assert population in {'individual','shared_mailbox'}
    return COHORT+f''', selected_population AS (
 SELECT COALESCE(SUM(n),0) AS enviados,COALESCE(SUM(aperturas),0) AS abiertos,
 COALESCE(SUM(clics),0) AS clics FROM counts WHERE recipient_type='{population}'
)
SELECT CASE WHEN enviados>0 THEN enviados END AS "Enviados",
 CASE WHEN enviados>0 THEN abiertos END AS "Abrieron",
 CASE WHEN enviados>0 THEN clics END AS "Clickearon",
 ROUND(abiertos*100.0/NULLIF(enviados,0),2) AS "Tasa de apertura",
 ROUND(clics*100.0/NULLIF(enviados,0),2) AS "Tasa de clic (riesgo)",
 ROUND(clics*100.0/NULLIF(abiertos,0),2) AS "Efectividad del señuelo"
FROM selected_population'''


def metric(name,field,x,y,w,h,size=36,color='#ffffff'):
    return {'name':name,'type':'metric-value','constraint':{'horizontal':'left','vertical':'top'},
      'placement':{'left':x,'top':y,'width':w,'height':h},
      'config':{'align':'center','valign':'middle','size':size,'color':{'fixed':color},
                'text':{'mode':'field','field':field,'fixed':''}},
      'background':{'color':{'fixed':'transparent'}},'border':{'color':{'fixed':'transparent'},'width':0}}


def label(text,x,y,w,h=24,size=14,color='#687787'):
    e=metric(text,'',x,y,w,h,size,color)
    e['type']='text'
    e['config']['text']={'mode':'fixed','fixed':text}
    return e


def shape(name,x,y,w,h,color):
    return {'type':'rectangle','name':name,'config':{},'constraint':{'horizontal':'left','vertical':'top'},
     'placement':{'left':x,'top':y,'width':w,'height':h},
     'background':{'color':{'fixed':color}},'border':{'width':0,'radius':8,'color':{'fixed':'transparent'}}}


def funnel(identity,title,population,x,y,w=16):
    root={'type':'frame','name':'Embudo y tasas','background':{'color':{'fixed':'transparent'}},
       'elements':[shape('Etapa enviados',15,38,320,70,'#234b78'),shape('Etapa abrieron',45,116,260,70,'#286d98'),
                   shape('Etapa clics',75,194,200,70,'#16878e'),shape('Separador',370,44,1,220,'#dce4eb'),
                   label('POBLACIÓN ENVIADA',15,0,320,30,12),
                   label('Enviados',75,39,200,26,14,'#ffffff'),label('Abrieron',75,117,200,26,14,'#ffffff'),
                   label('Clickearon',75,195,200,26,14,'#ffffff'),
                   label('Tasa de apertura',405,45,260),label('abrieron / enviados',405,137,260,24,12),
                   label('Tasa de clic (riesgo)',405,169,260),label('clics / enviados',405,261,260,24,12),
                   label('Comparable con KnowBe4',405,287,260,22,11),
                   label('En Todas: participaciones por campaña',5,276,340,22,11),
                   metric('Enviados','Enviados',95,65,160,40),metric('Abrieron','Abrieron',95,143,160,40),
                   metric('Clickearon','Clickearon',95,221,160,40),
                   metric('Apertura sobre enviados','Tasa de apertura',409,82,250,60,44,'#234b78'),
                   metric('Clic sobre enviados','Tasa de clic (riesgo)',409,206,250,60,44,'#16878e')]}
    overrides=[{'matcher':{'id':'byName','options':f},'properties':[{'id':'unit','value':'percent'},{'id':'decimals','value':0}]} for f in ['Tasa de apertura','Tasa de clic (riesgo)']]
    return {'id':identity,'type':'canvas','title':title,'description':RISK_DESCRIPTION,
      'datasource':DS,'gridPos':{'x':x,'y':y,'w':w,'h':10},
      'targets':[{'refId':'A','format':'table','rawQuery':True,'rawSql':sql(population)}],
      'fieldConfig':{'defaults':{'unit':'short','decimals':0,'noValue':'N/D','mappings':[]},'overrides':overrides},
      'options':{'inlineEditing':False,'showAdvancedTypes':False,'panZoom':False,'infinitePan':False,'root':root}}


def effectiveness(identity,title,population,x,y,w=8):
    return {'id':identity,'type':'gauge','title':title,'description':EFFECT_DESCRIPTION,
      'datasource':DS,'gridPos':{'x':x,'y':y,'w':w,'h':10},
      'targets':[{'refId':'A','format':'table','rawQuery':True,'rawSql':sql(population)}],
      'fieldConfig':{'defaults':{'unit':'percent','decimals':0,'noValue':'N/D','min':0,'max':100,
       'color':{'mode':'fixed','fixedColor':'#16878e'},'thresholds':{'mode':'absolute','steps':[{'value':None,'color':'#16878e'}]},'mappings':[]},'overrides':[]},
      'options':{'reduceOptions':{'values':False,'calcs':['lastNotNull'],'fields':'/^Efectividad del señuelo$/'},
       'orientation':'auto','showThresholdLabels':False,'showThresholdMarkers':False,'text':{'valueSize':64,'titleSize':15}}}


def build(original):
    result=copy.deepcopy(original)
    old=result['panels']
    result['panels']=[p for p in old if p['id'] not in REMOVE]
    at=next(i for i,p in enumerate(result['panels']) if p['id']==100)+1
    result['panels'][at:at]=[funnel(37,'① Riesgo de la organización','individual',0,1),
                            effectiveness(38,'② Efectividad del señuelo','individual',16,1)]
    bottom=max(p['gridPos']['y']+p['gridPos']['h'] for p in result['panels'])
    result['panels'].append({'id':104,'type':'row','title':'Detalle técnico · casillas compartidas',
       'collapsed':True,'gridPos':{'x':0,'y':bottom,'w':24,'h':1},'panels':[
          funnel(39,'Casillas compartidas · envío, apertura y clic','shared_mailbox',0,bottom+1),
          effectiveness(40,'Casillas compartidas · efectividad del señuelo','shared_mailbox',16,bottom+1)]})
    for p in original['panels']:
        if p['id'] not in REMOVE:assert next(n for n in result['panels'] if n['id']==p['id'])==p
    result['id']=None
    result['uid']=UID
    result['title']='Hooklight · vista previa de los dos paneles'
    result['version']=1
    for link in result.get('links',[]):
        if 'url' in link:link['url']=link['url'].replace('/d/dashboard/hooklight-dashboard','/d/'+UID+'/hooklight-top-preview')
    result['tags']=list(set(result.get('tags',[])+['vista-previa']))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publish-preview',action='store_true')
    args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    original=LIVE.read_bytes()
    draft=build(json.loads(original))
    (OUT/'Hooklight-Dashboard.preview.json').write_text(json.dumps(draft,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    def docker(code):
        return subprocess.run(['docker','compose','exec','-T','hooklight-ai','python','-'],cwd=ROOT,
           input=code,text=True,encoding='utf-8',capture_output=True,check=True).stdout
    def rendered(**variables):
        q=sql('individual').replace('$__timeFrom()',"'2026-07-23T00:00:00Z'").replace('$__timeTo()',"now()")
        return re.sub(r'\$\{(\w+):sqlstring\}',lambda m:"'"+variables.get(m[1],'__all').replace("'","''")+"'",q)
    projection='SELECT CASE WHEN enviados>0'+sql('individual').rsplit('\nSELECT CASE WHEN enviados>0',1)[1]
    queries={'current_individuals':rendered(),'shared_only_campaign':rendered(campaign='intake-01ab631e-a968-4331-bbc3-9cc12a1dcc66'),
      'zero_opened_fixture':'WITH selected_population(enviados,abiertos,clics) AS (VALUES (2::numeric,0::numeric,0::numeric)) '+projection,
      'opened_without_click_fixture':'WITH selected_population(enviados,abiertos,clics) AS (VALUES (2::numeric,1::numeric,0::numeric)) '+projection}
    code='''import os,json,psycopg
from psycopg.rows import dict_row
queries=QUERIES
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
 c.read_only=True
 print(json.dumps({name:c.execute(q).fetchone() for name,q in queries.items()},default=str,ensure_ascii=False))
'''.replace('QUERIES',repr(queries))
    data=json.loads(docker(code))
    values=data['current_individuals']
    assert values['Clickearon']<=values['Abrieron']<=values['Enviados']
    assert float(values['Efectividad del señuelo'])==100,values
    assert data['shared_only_campaign']['Efectividad del señuelo'] is None
    assert data['zero_opened_fixture']['Efectividad del señuelo'] is None
    assert float(data['opened_without_click_fixture']['Efectividad del señuelo'])==0
    if args.publish_preview:
        def env(name):
            return subprocess.run(['docker','compose','exec','-T','grafana','printenv',name],cwd=ROOT,
              text=True,encoding='utf-8',capture_output=True,check=True).stdout.strip()
        headers={'Content-Type':'application/json','Authorization':'Basic '+base64.b64encode((env('GF_SECURITY_ADMIN_USER')+':'+env('GF_SECURITY_ADMIN_PASSWORD')).encode()).decode()}
        with urlopen(Request('http://127.0.0.1:3000/api/dashboards/db',headers=headers,
             data=json.dumps({'dashboard':draft,'overwrite':True,'message':'Vista previa autorizada; dashboard principal intacto'}).encode()),timeout=30) as response:
            saved=json.load(response)
        data['preview_url']='http://127.0.0.1:3000'+saved['url']
    assert LIVE.read_bytes()==original,'The provisioned dashboard must remain untouched'
    data['main_dashboard_unchanged']=True
    data['main_sha256']=hashlib.sha256(original).hexdigest()
    (OUT/'verification.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False))


if __name__=='__main__':main()
