// Consolida resultados reales sin convertir hallazgos ni casos omitidos en PASS.
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'../..');
const run=process.argv[2]||'pasada-1-e2e';
if(!/^[a-zA-Z0-9_-]+$/.test(run))throw new Error('Nombre de corrida inválido');
const dir=path.join(root,'outputs/qa',run);
const original=JSON.parse(fs.readFileSync(path.join(dir,'casos.json'),'utf8'));
let casos=original.casos.map(c=>({...c,sourceRun:run})),estado=original.estado;
let findings=JSON.parse(fs.readFileSync(path.join(dir,'hallazgos.json'),'utf8'));
const corrections=process.argv.slice(3);
for(const correction of corrections){
 if(!/^[a-zA-Z0-9_-]+$/.test(correction))throw new Error('Corrección inválida');
 const folder=path.join(root,'outputs/qa',correction);
 const next=JSON.parse(fs.readFileSync(path.join(folder,'casos.json'),'utf8'));
 const replacements=new Map(next.casos.map(c=>[c.id,{...c,sourceRun:correction}]));
 if(next.casos.some(c=>!casos.some(old=>old.id===c.id)))throw new Error('La corrección contiene IDs ajenos a la pasada');
 casos=casos.map(c=>replacements.get(c.id)||c);
 findings=findings.filter(f=>!replacements.has(f.caso)).concat(JSON.parse(fs.readFileSync(path.join(folder,'hallazgos.json'),'utf8')));
}
const corrected=corrections.length>0;
if(corrected){estado=casos.every(c=>c.estado==='passed')?'cobertura_corregida_aprobada':'cobertura_corregida_con_fallas';
 fs.writeFileSync(path.join(dir,'casos-finales.json'),JSON.stringify({estado,base:run,corrections,casos},null,2));
 fs.writeFileSync(path.join(dir,'hallazgos-finales.json'),JSON.stringify(findings,null,2));}
const groups=new Map();
for(const c of casos){
 const file=c.id.split(' › ')[0];const row=groups.get(file)||{file,passed:0,failed:0,skipped:0,other:0};
 if(c.estado==='passed')row.passed++;else if(['failed','timedOut','interrupted'].includes(c.estado))row.failed++;else if(c.estado==='skipped')row.skipped++;else row.other++;
 groups.set(file,row);
}
const counts={passed:0,failed:0,skipped:0,other:0};for(const g of groups.values())for(const k of Object.keys(counts))counts[k]+=g[k];
const escape=s=>'"'+String(s??'').replaceAll('"','""')+'"';
const coverage={
 '01':['1,3,6','Persona','Registro, verificación y recupero'],
 '02':['1,4','Persona Gratis','Verify y límites'],
 '03':['1,4','Persona y administrador','Planes y suscriptores'],
 '04':['1,4','Persona y administrador','Add-ons y consumo'],
 '05':['1,4,6','Autoridad institucional y aprobador','Solicitud y aprobación de organización'],
 '06':['1,2,4,6','Administrador y Partner','Inscripción, activación y atribución'],
 '07':['1,2,9','Persona Guard','Gmail y Outlook web sintéticos'],
 '08':['1,3,6','Visitante','Contacto público'],
 '09':['1,4,6','Gestor, aprobador y participante','Solicitud, campaña, generación, Mailpit y seguimiento'],
 '10':['2,3','Visitante y usuarios autenticados','Autenticación, CORS, entradas y permisos'],
 '11':['1,2','Operativo y Partner, todos los roles','Pantallas y permisos por API'],
 '12':['3,4','Persona con contraseña','Bloqueo y límites de acceso'],
 '13':['1,2,4,6','Gestor, aprobador, analista y responsable','Campaña, aprobación, envío, métricas y PDF'],
 '13b':['1,2,4,6','Administrador de Partner','Cartera y solicitud de cliente'],
 'correos':['6,7,8','Varios','Correos, PDF y documentación'],
 'sitio':['7,8,9,10,11','Visitante','Sitio en claro/oscuro y 390/1440 px'],
};
const facts=c=>coverage[c.id.split('-')[0]]||coverage[c.id.split('.')[0]]||['1','Según caso','Según caso'];
fs.writeFileSync(path.join(dir,corrected?'resultados-finales.csv':'resultados.csv'),'id,dimension,rol,pantalla_o_endpoint,caso,esperado,obtenido,resultado,gravedad,evidencia\n'+casos.map(c=>[
 c.id,facts(c)[0],facts(c)[1],facts(c)[2],c.id,'Cumplir las aserciones del caso versionado',c.error||c.estado,
 c.estado==='passed'?'ok':c.estado==='skipped'?'no ejecutado':'falla',c.estado==='passed'?'':c.estado==='skipped'?'pendiente':'por clasificar',`../${c.sourceRun}/reporte-html/index.html; ../${c.sourceRun}/resultados.json`].map(escape).join(',')).join('\n')+'\n');
const lines=[`# Pasada #1 · ${run}`, '', `${corrected?'Estado consolidado':'Estado de Playwright'}: **${estado}**. Casos: **${casos.length}**; PASS **${counts.passed}**, FAIL **${counts.failed}**, no ejecutados **${counts.skipped}**, otros **${counts.other}**.`,
 '', '| Recorrido / barrido | PASS | FAIL | No ejecutados | Resultado |','|---|---:|---:|---:|---|'];
for(const g of groups.values())lines.push(`| ${g.file} | ${g.passed} | ${g.failed} | ${g.skipped} | ${g.failed?'FAIL':g.skipped||g.other?'INCOMPLETO':'PASS'} |`);
lines.push('',`Hallazgos registrados: **${findings.length}**. Un caso PASS puede tener hallazgos; no implica ausencia de defectos.`,
 '', 'La evidencia incluye resultados.csv, resultados.json, casos.json, hallazgos.json, entorno-probado.json, reporte HTML y trazas/capturas por caso.',
 '', 'Los skipped de un describe.serial representan pasos que no se ejecutaron tras una falla. Deben repetirse después de corregir la causa.');
if(corrected){
 const sources=[...new Set(casos.map(c=>c.sourceRun))];
 const singleCompletePass=sources.length===1&&sources[0]!==run&&counts.passed===casos.length;
 const provenance=singleCompletePass
  ? `Los ${casos.length} últimos PASS provienen de una única ejecución completa: **${sources[0]}**.`
  : 'Esta tabla consolida el último resultado de cada ID entre distintas ejecuciones; no representa una única ejecución completa sin fallas.';
 lines.splice(3,0,'',`Trazabilidad: corrida completa original **${original.estado}**, más repeticiones **${corrections.join(', ')}**. ${provenance} Los resultados originales se conservan intactos.`);
}
fs.writeFileSync(path.join(dir,corrected?'COBERTURA-FINAL.md':'COBERTURA.md'),lines.join('\n')+'\n');
console.log(JSON.stringify({run,total:casos.length,...counts,findings:findings.length,groups:[...groups.values()]}));
