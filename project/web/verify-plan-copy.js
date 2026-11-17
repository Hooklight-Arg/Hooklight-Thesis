/* Commercial plan labels use the backend's rolling window, not calendar months. */
(function(){
 const period=hours=>hours===168?'por semana':hours===720?'por mes':hours===24?'por día':`cada ${hours} horas`;
 const windowLabel=hours=>hours%24===0?`${hours/24} días corridos`:`${hours} horas corridas`;
 const base=document.querySelector('meta[name=hooklight-api-base]')?.content||(['localhost','127.0.0.1'].includes(location.hostname)&&location.port==='8765'?'http://127.0.0.1:8010':location.origin);
 fetch(base+'/v1/verify/plans').then(response=>{if(!response.ok)throw Error('Planes no disponibles');return response.json();}).then(plans=>{
  for(const plan of plans){
   document.querySelectorAll(`[data-verify-plan="${plan.code}"]`).forEach(node=>{
    const description=`${node.dataset.verifyPrefix||'Verify'}: ${plan.verify_limit.toLocaleString('es-AR')} ${plan.verify_limit===1?'consulta':'consultas'} ${period(plan.verify_window_hours)}`;
    const audience=plan.audience==='person'?'por persona':plan.audience==='partner'?'por cada empresa cliente':'para toda la empresa';
    if(node.matches('[data-verify-label]'))node.textContent=description;
    else {node.querySelector('[data-verify-label]').textContent=description;node.querySelector('[data-verify-window]').textContent=` · ${audience} · ${windowLabel(plan.verify_window_hours)}`;}
    document.querySelectorAll(`[data-verify-window-for="${plan.code}"]`).forEach(copy=>copy.textContent=`${audience[0].toUpperCase()+audience.slice(1)} · ${windowLabel(plan.verify_window_hours)}.`);
   });
  }
 }).catch(()=>{}); // Static fallback remains readable if the API is unavailable.
})();
