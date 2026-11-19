const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),{spawnSync}=require('node:child_process');
const ROOT=path.resolve(__dirname,'../..'),prefix='outputs/barrido-pantallas-20261119/';
const names=[
 'REPORTE.md','RUTAS.md','rutas-por-rol.csv','resumen.json','cierre.json','codigo-commit.json','respaldo.json','respaldo-listado.txt','huellas-antes.txt','huellas-copia-final.txt','integridad-local-final.json','runtime-final.json','docker-propios-final.txt','salud-antes-apagar.json','base-apagada.txt','pytest-cierre.log','node-final.log',
 'inventario.cjs','barrido.cjs','preparar-qa.cjs','favicon.cjs','diagnostico.cjs','servidor-qa.py','servidor-web-qa.py','regresion-ui.cjs','permisos-ui.cjs','prueba-historica-ui.cjs','complemento.cjs','alcances.cjs','filas.cjs','publico-ui.cjs','generar-reporte.cjs','verificar-integridad.cjs','commit-codigo.cjs','capturar-cierre.cjs','cerrar-final.cjs','commit-reporte.cjs','compose.qa.json','compose.aislado.json',
 'regresion/resultados.json','regresion/permisos.json','regresion/prueba-historica.json',
 'antes/administrador-454.png','antes/analista-10.png',
 'regresion/correo-1440-dark.png','regresion/correo-1440-light.png','regresion/correo-390-dark.png','regresion/correo-390-light.png','regresion/fallo-Destinatarios.png','regresion/fallo-Decisiones.png','regresion/fallo-Vista previa.png','regresion/fallo-Versiones.png','regresion/fallo-campana.png','regresion/fallo-solicitud.png','regresion/permisos.png','regresion/prueba-historica-antes.png','regresion/prueba-historica-despues.png'
];
function git(args){const r=spawnSync('git',args,{cwd:ROOT,encoding:'utf8',maxBuffer:2*1024*1024});if(r.status)throw Error(r.stderr||r.stdout);return r.stdout.trim();}
if(git(['diff','--cached','--name-only']))throw Error('Hay archivos previos en el índice; no se modifica.');
const code=JSON.parse(fs.readFileSync(__dirname+'/codigo-commit.json','utf8'));
for(const {file,sha256} of code.files)if(crypto.createHash('sha256').update(fs.readFileSync(ROOT+'/'+file)).digest('hex')!==sha256)throw Error('Fuente modificada después de validar: '+file);
const files=names.map(f=>prefix+f);for(const file of files)if(!fs.existsSync(ROOT+'/'+file))throw Error('Falta evidencia '+file);
git(['add','-f','--',...files]);
const staged=git(['diff','--cached','--name-only']).split('\n');if(staged.some(file=>!files.includes(file)))throw Error('Hay archivos ajenos; no se crea commit.');
git(['diff','--cached','--check']);
console.log(git(['commit','-m','Se documentó el barrido de pantallas por siete roles (Pedido 1)']));
console.log('REPORTE_COMMIT',git(['rev-parse','HEAD']));
