"""Final read-only runtime/file/data checks for the LOCAL review handoff."""
import hashlib
import difflib
import json
from pathlib import Path
import subprocess
from urllib.request import urlopen

from sync_operator_metrics_local import APP, FILES, OUT, ROOT, run


def main():
    subprocess.run(['python', str(Path(__file__).with_name('inspect_operator_metrics_local.py'))],
                   cwd=ROOT, capture_output=True, check=True)
    before=json.loads((OUT/'inspection-before.json').read_text(encoding='utf-8'))
    after=json.loads((OUT/'inspection-current.json').read_text(encoding='utf-8'))
    assert before['business']==after['business'], 'Las tablas de negocio cambiaron'
    assert before['environment_sha256']==after['environment_sha256'], 'El entorno efectivo cambió'
    assert sorted(before['mounts'],key=lambda m:m['destination'])==sorted(after['mounts'],key=lambda m:m['destination']), 'Los montajes cambiaron'
    hashes={}
    concurrent={}
    for name in FILES:
        local=hashlib.sha256((APP/name).read_bytes()).hexdigest()
        remote=run('compose','exec','-T','hooklight-ai','python','-c',
                   'import hashlib;print(hashlib.sha256(open('+repr('/app/app/'+name)+",'rb').read()).hexdigest())").strip()
        anchors={
            'main.py':['from .operator_metrics import router as operator_metrics_router','app.include_router(operator_metrics_router)',
                       "@app.get('/operator/operator-metrics.js'", "@app.get('/operator/operator-metrics.css'", "@app.get('/operator/vendor/{asset}'"],
            'static/operator.html':['/operator/operator-metrics.js?v=20261021-review','/operator/operator-metrics.css?v=20261021-review',
                                    '/operator/vendor/chart.umd.min.js?v=4.5.1','/operator/vendor/leaflet.js?v=1.9.4'],
            'static/operator-navigation.js':['const metricsDashboard=createOperatorMetrics(', 'metricsDashboard.reset()',
                                             "await metricsDashboard.mount(el('navigation-results'),{organizationId,readScope:scope()})"]}
        if local!=remote and name in anchors:
            # Wrapper files are also being edited by the concurrent organization-review task.
            # Verify this feature's integration without copying unrelated edits to runtime.
            text=(APP/name).read_text(encoding='utf-8')
            container_text=run('compose','exec','-T','hooklight-ai','python','-c',
                               'from pathlib import Path;print(Path('+repr('/app/app/'+name)+').read_text(),end="")')
            assert all(anchor in text and anchor in container_text for anchor in anchors[name]),'Integración de Métricas diferente: '+name
            diff='\n'.join(difflib.unified_diff(container_text.splitlines(),text.splitlines(),fromfile='runtime',tofile='checkout'))
            (OUT/('concurrent-'+name.replace('/','-')+'.diff')).write_text(diff,encoding='utf-8')
            concurrent[name]='Edición simultánea preservada; integración de Métricas comprobada en ambos. Ver diff de evidencia; no se despliega trabajo ajeno.'
        else:
            assert local==remote,name
        if name.startswith('static/') and 'LICENSE' not in name:
            url='http://127.0.0.1:8010/operator/'+('' if name=='static/operator.html' else name.removeprefix('static/'))
            with urlopen(url,timeout=10) as response:
                assert hashlib.sha256(response.read()).hexdigest()==remote,name+' HTTP vs runtime'
        hashes[name]={'checkout':local,'runtime':remote}
    grafana=json.loads(run('inspect','grafana'))[0]
    assert grafana['State']['Running']
    evidence={'result':'PASS_WITH_DOCUMENTED_CONCURRENT_CHANGE','business_unchanged':True,'environment_unchanged':True,'mounts_unchanged':True,
              'grafana_running':True,'grafana_container_id':grafana['Id'],'files':hashes,
              'concurrent_changes_preserved':concurrent,
              'manual_acceptance':False,'pending':['Revisión visual y numérica de Martina','Caso real con 2+ sedes']}
    (OUT/'final-validation.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in evidence.items() if k!='files'}))


if __name__=='__main__':main()
