"""Read-only verification of LOCAL routes and exact served renewal assets."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True,type=Path);args=parser.parse_args()
    base='http://127.0.0.1:8010';root=Path(__file__).resolve().parents[1]/'api/app/static';checks={}
    with urlopen(base+'/health',timeout=10) as r:assert r.status==200
    with urlopen(base+'/openapi.json',timeout=10) as r:routes=json.load(r)['paths']
    expected=['/intake/renewal','/intake/renewal/preview','/v1/operator/organizations/{oid}/renewal-link']
    assert all(route in routes for route in expected)
    for name in ['intake.html','intake.js','intake.css','intake-renewal.js','renewal-diff.js','operator.html','operator-flow.js','operator-navigation.js','operator.css','campaign-create.js']:
        folder='operator' if name.startswith('operator') or name=='campaign-create.js' else 'intake'
        url=base+'/operator/' if name=='operator.html' else base+'/'+folder+'/'+name
        with urlopen(url,timeout=10) as r:served=r.read()
        digest=hashlib.sha256(served).hexdigest();assert digest==hashlib.sha256((root/name).read_bytes()).hexdigest(),name
        checks[name]=digest
    logo_root=root/'brand-logos'
    with urlopen(base+'/intake/brand-logos/manifest.json',timeout=10) as r:logo_manifest=r.read()
    assert hashlib.sha256(logo_manifest).digest()==hashlib.sha256((logo_root/'manifest.json').read_bytes()).digest()
    logos=json.loads(logo_manifest)
    for entry in logos.values():
        with urlopen(base+'/intake/brand-logos/'+entry['file'],timeout=10) as r:logo=r.read();assert r.headers['content-type']=='image/png'
        assert hashlib.sha256(logo).hexdigest()==entry['sha256']
    try:urlopen(base+'/intake/renewal',timeout=10)
    except HTTPError as error:
        assert error.code==404 and 'Enlace' in json.load(error)['detail'];assert error.headers['cache-control']=='no-store'
    else:raise AssertionError('Public prefill exposed without private link')
    result={'status':'PASS','read_only':True,'routes':expected,'served_sha256':checks,'local_brand_logos':len(logos),'private_prefill_without_capability':404}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps({'status':'PASS','assets_matched':len(checks),'brand_logos_matched':len(logos),'read_only':True}))


if __name__=='__main__':main()
