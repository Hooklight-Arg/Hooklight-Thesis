const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),{spawnSync}=require('node:child_process');const ROOT=path.resolve(__dirname,'../..');
const files=[
 'project/hooklight-ai/api/app/campaign_emails.py','project/hooklight-ai/api/app/campaign_recipients.py','project/hooklight-ai/api/app/main.py',
 ...['campaign-detail.js','operator-flow.js','operator-navigation.js','organization-detail.js','revision-review.js',
 'intake-complete.html','intake-resume.html','intake-terms.html','intake.html','local-awareness.html','local-home.html','operator.html','partner-activation.html','partner-enroll.html','partner-terms.html','partner.html','password-recovery.html','favicon.ico'].map(f=>'project/hooklight-ai/api/app/static/'+f),
 'project/hooklight-ai/api/tests/test_screen_read_resilience.py',
 ...['index.html','soluciones/academy.html','soluciones/guard.html','soluciones/partner.html','soluciones/simulator.html','soluciones/verify.html','favicon.ico','favicon.svg'].map(f=>'project/web/'+f)
];
function git(args){const r=spawnSync('git',args,{cwd:ROOT,encoding:'utf8',maxBuffer:2*1024*1024});if(r.status)throw Error(r.stderr||r.stdout);return r.stdout.trim();}
if(git(['diff','--cached','--name-only']))throw Error('El índice contiene archivos previos; no se modifica.');
const base=git(['rev-parse','HEAD']);
for(const f of files)if(!fs.existsSync(ROOT+'/'+f))throw Error('Falta '+f);
git(['add','--',...files]);
const staged=git(['diff','--cached','--name-only']).split('\n');
if(staged.some(f=>!files.includes(f)))throw Error('Archivo ajeno en el índice; no se crea el commit.');
git(['diff','--cached','--check']);
console.log(git(['commit','-m','Se corrigieron las pantallas de lectura y el favicon (Pedido 1)']));
const meta={base_commit:base,code_commit:git(['rev-parse','HEAD']),files:files.map(file=>({file,sha256:crypto.createHash('sha256').update(fs.readFileSync(ROOT+'/'+file)).digest('hex')}))};
fs.writeFileSync(__dirname+'/codigo-commit.json',JSON.stringify(meta,null,2));console.log('COMMIT_PROPIO',meta.code_commit,meta.files.length,'archivos');
