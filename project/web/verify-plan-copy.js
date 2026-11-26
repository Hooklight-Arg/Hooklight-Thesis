/* Commercial plan labels use the backend's rolling window, not calendar months. */
(function(){
 const period=hours=>hours===168?'por semana':hours===720?'por mes':hours===24?'por día':`cada ${hours} horas`;
 const windowLabel=hours=>hours%24===0?`${hours/24} días corridos`:`${hours} horas corridas`;
 const base=document.querySelector('meta[name=hooklight-api-base]')?.content||(['localhost','127.0.0.1'].includes(location.hostname)&&location.port==='8765'?'http://127.0.0.1:8010':location.origin);
 fetch(base+'/v1/verify/plans').then(response=>{if(!response.ok)throw Error('Planes no disponibles');return response.json();}).then(plans=>{
  for(const plan of plans){
   document.querySelectorAll(`[data-verify-plan="${plan.code}"]`).forEach(node=>{
    const description=`${node.dataset.verifyPrefix||'Verify'}: ${plan.verify_limit.toLocaleString('es-AR')} ${plan.verify_limit===1?'consulta':'consultas'} ${period(plan.verify_window_hours)}`;
    const audience='por persona';
    if(node.matches('[data-verify-label]'))node.textContent=description;
    else {node.querySelector('[data-verify-label]').textContent=description;node.querySelector('[data-verify-window]').textContent=` · ${audience} · ${windowLabel(plan.verify_window_hours)}`;}
    document.querySelectorAll(`[data-verify-window-for="${plan.code}"]`).forEach(copy=>copy.textContent=`${audience[0].toUpperCase()+audience.slice(1)} · ${windowLabel(plan.verify_window_hours)}.`);
   });
   if(plan.price_usd != null){
    document.querySelectorAll(`[data-plan-price="${plan.code}"]`).forEach(node=>node.textContent=formatUsd(plan.price_usd));
   }
   if(Object.hasOwn(plan,'guard_limit')){
    const label=plan.guard_available===false?'Guard: no disponible':plan.guard_limit==null?'Guard: sin tope comercial':`Guard: ${plan.guard_limit} ${plan.guard_limit===1?'revisión':'revisiones'} ${period(plan.guard_window_hours)}`;
    document.querySelectorAll(`[data-guard-plan="${plan.code}"]`).forEach(node=>node.textContent=label);
   }
  }
 }).catch(()=>{}); // Static fallback remains readable if the API is unavailable.

 const formatUsd=value=>'USD '+new Intl.NumberFormat('es-AR',{maximumFractionDigits:2}).format(value);
 const form=document.querySelector('[data-pro-quote]');
 if(form)form.addEventListener('submit',async event=>{
  event.preventDefault();
  const size=form.elements.personas,button=form.querySelector('button'),output=form.querySelector('output');
  const people=size.valueAsNumber;
  if(!Number.isSafeInteger(people)||people<1){output.textContent='Ingresá una cantidad entera positiva.';return;}
  size.disabled=button.disabled=true;
  output.textContent='Calculando…';
  try{
   const response=await fetch(`${base}/v1/plans/pro/quote?personas=${people}`);
   if(!response.ok)throw Error();
   const quote=await response.json();
   output.textContent=`${formatUsd(quote.price_usd)} al mes para ${quote.personas} ${quote.personas===1?'persona':'personas'}.`;
  }catch{output.textContent='La cotización no está disponible en este momento.';}
  finally{size.disabled=button.disabled=false;}
 });
})();
