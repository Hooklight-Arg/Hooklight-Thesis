"""Recreate only the approved LOCAL API, preserving its effective environment.

The current container may have been launched with temporary LOCAL overrides.
Compose receives its existing application environment through stdin, never a
credential file or console output. No other services are recreated.
"""
import argparse
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[3]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true',help='Explicitly recreate the approved API')
    args=parser.parse_args()
    inspected=json.loads(subprocess.run(['docker','inspect','hooklight-ai'],capture_output=True,text=True,encoding='utf-8',check=True).stdout)[0]
    existing=dict(v.split('=',1) for v in inspected['Config']['Env'])
    environment={k:v for k,v in existing.items() if k.startswith(('HOOKLIGHT_','MAILGUN_','GROQ_','OPENAI_','BRAVE_'))}
    # Repair a legacy Windows console decode without touching files or workbook data.
    path_key='HOOKLIGHT_SIMULATION_WORKBOOK_PATH'
    path=environment.get(path_key,'')
    if '\u00c3' in path:
        environment[path_key]=path.encode('cp1252').decode('utf-8')
    # An absent legacy flag must not accidentally enable a newly copied worker.
    if 'HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED' not in environment:
        environment['HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED']='false'
    assert environment.get('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','false').lower()=='false'
    safe=['HOOKLIGHT_MODE','HOOKLIGHT_EMAIL_TRANSPORT','HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED',
          'HOOKLIGHT_LIVE_TEST_SEND_ENABLED','HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED']
    print(json.dumps({k:environment.get(k) for k in safe}),flush=True)
    if not args.apply:
        print('Inspection only; pass --apply for the approved recreation')
        return
    override={'services':{'hooklight-ai':{'environment':environment}}}
    subprocess.run(['docker','compose','-f','docker-compose.yml','-f','docker-compose.hooklight-ai.yml',
                    '-f','-','up','-d','--no-deps','--force-recreate','hooklight-ai'],
                   cwd=ROOT,input=json.dumps(override),text=True,encoding='utf-8',check=True)
    current=json.loads(subprocess.run(['docker','inspect','hooklight-ai'],capture_output=True,text=True,encoding='utf-8',check=True).stdout)[0]
    actual=dict(v.split('=',1) for v in current['Config']['Env'])
    mismatch=[k for k,v in environment.items() if actual.get(k)!=v]
    assert not mismatch,'Configuration keys differ: '+','.join(mismatch)
    print('API recreated; existing application configuration preserved')


if __name__=='__main__':main()
