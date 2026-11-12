"""Read-only datasource query through the existing LOCAL Grafana credentials."""
import base64
import json
from pathlib import Path
import subprocess
from urllib.request import Request, urlopen


def main():
    root = Path(__file__).resolve().parents[3]
    dashboard = json.loads((root/'project/grafana/dashboards/Hooklight-Dashboard.json').read_text(encoding='utf-8'))
    panel = next(p for p in dashboard['panels'] if p['id'] == 31)
    def env(name):
        return subprocess.run(['docker','compose','exec','-T','grafana','printenv',name], cwd=root,
                              capture_output=True, text=True, check=True).stdout.strip()
    encoded = base64.b64encode((env('GF_SECURITY_ADMIN_USER')+':'+env('GF_SECURITY_ADMIN_PASSWORD')).encode()).decode()
    headers = {'Authorization':'Basic '+encoded, 'Content-Type':'application/json'}
    with urlopen(Request('http://127.0.0.1:3000/api/dashboards/uid/dashboard', headers=headers), timeout=15) as response:
        served = json.load(response)
    assert next(p for p in served['dashboard']['panels'] if p['id'] == 31) == panel
    query = {**panel['targets'][0], 'rawSql':panel['targets'][0]['rawSql'].replace('${campaign:raw}','__all'),
             'datasource':panel['datasource']}
    with urlopen(Request('http://127.0.0.1:3000/api/ds/query',
                         data=json.dumps({'queries':[query], 'from':'0','to':'now'}).encode(), headers=headers), timeout=20) as response:
        result = json.load(response)
    output = result['results']['A']
    assert output.get('status',200) == 200 and not output.get('error'), output.get('error')
    frames = output['frames']
    count = sum(len(f['data']['values'][0]) for f in frames)
    summary = {'status':'PASS','provisioned_panel_matches':True,'query_rows':count,'read_only_query':True}
    (root/'outputs/reaction-time/grafana-verification.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
