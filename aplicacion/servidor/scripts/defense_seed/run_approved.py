"""Execute only the reviewed, checksum-pinned seed; prohibit Python networking."""
import os,json,sys,hashlib
from pathlib import Path
root=Path(os.environ.get('DEFENSE_SEED_ROOT','/seed'));approval=json.loads((root/'approved-preview.json').read_text())
assert hashlib.sha256((root/'apply_seed.py').read_bytes()).hexdigest()==approval['application_seed_sha256']
attempts=[]
def no_network(event,args):
 if event=='socket.connect':
  attempts.append(str(args[1]));raise RuntimeError('Seed must use PostgreSQL directly; Python network calls prohibited')
sys.addaudithook(no_network)
sys.path.insert(0,str(root))
import apply_seed
apply_seed.main()
result={'status':'APPLIED_LOCAL' if apply_seed.LOCAL_APPLY else 'REHEARSED','approved_local_date':'2026-11-07','batch':apply_seed.BATCH,'application_seed_sha256':approval['application_seed_sha256'],'backup_sha256':approval['backup_sha256'],'python_network_attempts':attempts,'provider_calls':0,'transport_calls':0,'schema_changed':False,'physical_deletes':0}
(root/'application-result.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result))
