"""Read-only LOCAL HTTP checks; no draft requests or business writes."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    static=Path(__file__).resolve().parents[1]/'api/app/static'
    paths={name:'/intake/'+name for name in ('intake.html','intake.js','intake.css','intake-resume.js')}
    paths['intake-resume.html']='/intake/resume'
    hashes={}
    for name,path in paths.items():
        with urlopen('http://127.0.0.1:8010'+path,timeout=10) as response:
            digest=hashlib.sha256(response.read()).hexdigest()
        assert digest==hashlib.sha256((static/name).read_bytes()).hexdigest(),name
        hashes[name]=digest
    result={'status':'PASS','served_assets_sha256':hashes,'business_requests':0}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'status':'PASS','served_assets_matched':len(hashes),'business_requests':0}))


if __name__=='__main__':main()
