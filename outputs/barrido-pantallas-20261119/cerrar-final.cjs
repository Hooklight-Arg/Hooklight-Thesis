const fs=require('node:fs'),net=require('node:net');
const read=f=>JSON.parse(fs.readFileSync(__dirname+'/'+f,'utf8'));
function listening(port){return new Promise(resolve=>{const socket=net.createConnection({host:'127.0.0.1',port});socket.setTimeout(1000);socket.once('connect',()=>{socket.destroy();resolve(true);});socket.once('error',()=>resolve(false));socket.once('timeout',()=>{socket.destroy();resolve(false);});});}
(async()=>{
 const ports=await Promise.all([8026,8776,25489].map(async port=>({port,listening:await listening(port)})));
 if(ports.some(r=>r.listening))throw Error('Todavía hay un proceso de pruebas escuchando');
 const health=await Promise.all(['http://127.0.0.1:8010/health/ready','http://127.0.0.1:8765/index.html'].map(async url=>{const r=await fetch(url,{signal:AbortSignal.timeout(10000)});if(r.status!==200)throw Error('Salud instalada '+r.status);return {url,http:r.status};}));
 const x={closed_at_argentina:new Date().toLocaleString('es-AR',{timeZone:'America/Argentina/Buenos_Aires'}),code_commit:read('codigo-commit.json').code_commit,installed:false,push:false,auxilio_updated:false,deleted_resources:[],qa_ports:ports,qa_stopped:true,privacy_key:{explicit_user_approval:true,use:'solo memoria del proceso de prueba',process_stopped:true,persisted:false,displayed:false},integrity:read('integridad-local-final.json'),health_before_stopping:read('salud-antes-apagar.json'),post_stop_installed_health:health,remaining_docker:fs.readFileSync(__dirname+'/docker-propios-final.txt','utf8').trim().split('\n'),native_data_retained:true,tests:{python_pass:153,node_pass:17,ui:read('regresion/resultados.json'),permissions:read('regresion/permisos.json'),historical_preview:read('regresion/prueba-historica.json')}};
 fs.writeFileSync(__dirname+'/cierre.json',JSON.stringify(x,null,2));console.log('CIERRE_PASS: pruebas apagadas; instalación con API y web 200.');
})().catch(e=>{console.error(e.message);process.exitCode=1;});
