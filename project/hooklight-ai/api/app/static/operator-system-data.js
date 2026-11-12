/* System data: one validated plan owns the answer, visible rows and CSV export. */
async function mountSystemData({host,api,E,current}) {
  const catalog=await api('/v1/operator/system-data/catalog');if(!current())return;
  let plan=null,result=null,busy=false,requestId=0;
  const spec=()=>catalog.entities.find(e=>e.key===host.querySelector('[data-entity]').value);
  host.innerHTML=`<div class="system-data">
    <div class="sd-intro"><span class="sd-lock">◈ Solo lectura</span><span>Explorá, preguntá y exportá. Los datos no se modifican desde este visor.</span></div>
    <section class="sd-question" aria-labelledby="sd-ai-title"><div class="sd-section-head"><h2 id="sd-ai-title">Preguntá a los datos (IA)</h2><span class="sd-provider">Groq</span></div>
      <p>Escribí en castellano. La respuesta deja la tabla filtrada para que puedas revisar los registros.</p>
      <form data-ask-form><label class="sr-only" for="sd-question">Tu pregunta sobre los datos</label><textarea id="sd-question" name="question" maxlength="1200" required rows="2" placeholder="Por ejemplo: Mostrame las campañas finalizadas"></textarea><button class="button primary" type="submit" data-ask>Consultar datos <span aria-hidden="true">↗</span></button></form>
      <div class="sd-examples"><span>Probá con</span><button type="button" data-example="Mostrame las campañas finalizadas">Campañas finalizadas</button><button type="button" data-example="¿Cuántas organizaciones hay?">Cantidad de organizaciones</button><button type="button" data-example="Mostrame las marcas">Marcas del catálogo</button></div>
      <p class="sd-privacy">Se envían a Groq tu pregunta y la descripción de los campos permitidos. No se envían filas de la base. Evitá incluir datos personales.</p>
      ${catalog.ai_configured?'':'<p class="sd-unavailable">Groq no está configurado en este entorno. Podés consultar con los filtros manuales.</p>'}
    </section>
    <div class="sd-feedback" role="status" aria-live="polite" data-feedback hidden></div>
    <section class="sd-browser" aria-label="Explorador de datos"><div class="sd-section-head"><h2>Explorá los registros</h2><span class="sd-read-label">7 entidades disponibles</span></div>
      <form data-filter-form><div class="sd-entity-row"><label>Qué querés ver<select data-entity>${catalog.entities.map(e=>`<option value="${E(e.key)}">${E(e.label)}</option>`).join('')}</select></label><p>Elegí una entidad y ajustá los filtros.<br>También podés afinar un resultado de la IA.</p></div>
      <div class="sd-filters"><label>Nombre<input type="search" data-name placeholder="Buscar por nombre…" maxlength="160"></label><label>Estado<select data-status></select></label><label>Desde<input type="date" data-start></label><label>Hasta<input type="date" data-end></label><button type="submit" class="button secondary">Aplicar filtros</button><button type="button" class="sd-clear" data-clear>Limpiar</button></div>
      <p class="sd-date-note">${E(catalog.date_note)}</p></form>
      <div class="sd-results-head"><div><h3 data-title>Organizaciones</h3><p data-count>Consultando…</p></div><div class="sd-actions"><details class="sd-columns"><summary>Columnas</summary><fieldset data-columns><legend class="sr-only">Columnas visibles</legend></fieldset><button type="button" class="button secondary" data-apply-columns>Aplicar columnas</button></details><button type="button" class="button secondary" data-export>↓ Exportar CSV</button></div></div>
      <p data-applied class="sd-applied"></p><div class="sd-table-wrap" tabindex="0" role="region" aria-label="Resultados de la consulta"><table class="sd-table"><thead></thead><tbody></tbody></table></div>
      <div class="sd-pagination"><span data-page></span><div><button type="button" class="button secondary" data-prev>← Anterior</button><button type="button" class="button secondary" data-next>Siguiente →</button></div></div>
      <details class="sd-query"><summary>Ver consulta usada</summary><p>Consulta de la tabla actual. Los valores se envían como parámetros separados.</p><pre data-sql></pre><pre data-params></pre></details>
    </section>
    <p class="sd-footnote">${E(catalog.notice)} Exportación de hasta 5.000 filas, con las columnas y los filtros elegidos.</p>
  </div>`;
  const $=s=>host.querySelector(s),$$=s=>[...host.querySelectorAll(s)];
  function feedback(message,error=false){const el=$('[data-feedback]');el.hidden=!message;el.classList.toggle('sd-error',error);el.textContent=message;}
  function setBusy(value){busy=value;$('.system-data').setAttribute('aria-busy',String(value));$$('button,select,input,textarea,summary').forEach(el=>{if(el.tagName!=='SUMMARY')el.disabled=value;});if(!value&&result){$('[data-prev]').disabled=result.offset===0;$('[data-next]').disabled=result.offset+result.rows.length>=result.total;}$('[data-ask]').textContent=value?'Consultando…':'Consultar datos ↗';}
  function fields(p=null){const s=spec();$('[data-status]').innerHTML='<option value="">Todos los estados</option>'+s.statuses.map(v=>`<option value="${E(v.value)}">${E(v.label)}</option>`).join('');
    if(p?.status&&!s.statuses.some(v=>v.value===p.status))$('[data-status]').insertAdjacentHTML('beforeend',`<option value="${E(p.status)}">${E(catalog.states[p.status]||p.status)}</option>`);
    $('[data-name]').value=p?.name||'';$('[data-status]').value=p?.status||'';$('[data-start]').value=p?.start||'';$('[data-end]').value=p?.end||'';
    $('[data-columns]').innerHTML='<legend class="sr-only">Columnas visibles</legend>'+s.columns.map(c=>`<label><input type="checkbox" value="${E(c.key)}" ${(p?.columns||s.defaults).includes(c.key)?'checked':''}>${E(c.label)}</label>`).join('');
  }
  function readPlan(){const columns=$$('[data-columns] input:checked').map(e=>e.value);if(!columns.length)throw new Error('Elegí al menos una columna.');const p={entity:spec().key,name:$('[data-name]').value.trim(),status:$('[data-status]').value,start:$('[data-start]').value,end:$('[data-end]').value,columns};if(p.start&&p.end&&p.start>p.end)throw new Error('Desde debe ser anterior o igual a Hasta.');return p;}
  function value(key,val){if(val===null||val===undefined||val==='')return '—';if(['estado','revision'].includes(key))return catalog.states[val]||val;if(['fecha','inicio','fin','revisada'].includes(key))return new Intl.DateTimeFormat('es-AR',{dateStyle:'medium',timeZone:'America/Argentina/Buenos_Aires'}).format(new Date(val));return String(val);}
  function render(data){result=data;plan=data.plan;$('[data-entity]').value=plan.entity;fields(plan);const s=spec();$('[data-title]').textContent=s.label;$('[data-count]').textContent=`${data.total.toLocaleString('es-AR')} ${data.total===1?'registro encontrado':'registros encontrados'}`;
    const filters=[];if(plan.name)filters.push('Nombre: '+plan.name);if(plan.status)filters.push('Estado: '+(catalog.states[plan.status]||plan.status));if(plan.start)filters.push('Desde: '+plan.start);if(plan.end)filters.push('Hasta: '+plan.end);
    $('[data-applied]').textContent=filters.join(' · ')||'Mostrando todos los registros de esta entidad.';
    $('.sd-table thead').innerHTML='<tr>'+plan.columns.map(c=>'<th scope="col">'+E(s.columns.find(v=>v.key===c).label)+'</th>').join('')+'</tr>';
    $('.sd-table tbody').innerHTML=data.rows.length?data.rows.map(row=>'<tr>'+plan.columns.map(c=>'<td>'+(['estado','revision'].includes(c)?'<span class="sd-status">'+E(value(c,row[c]))+'</span>':E(value(c,row[c])))+'</td>').join('')+'</tr>').join(''):`<tr><td colspan="${plan.columns.length}" class="sd-empty"><strong>No hay registros con estos filtros.</strong><br>Probá otro nombre, estado o rango de fechas.</td></tr>`;
    $('[data-page]').textContent=data.total?`${data.offset+1}–${data.offset+data.rows.length} de ${data.total} · 50 por página`:'0 registros';
    $('[data-sql]').textContent=data.query.sql;$('[data-params]').textContent='Parámetros: '+JSON.stringify(data.query.parameters,null,2);
    if(data.answer)feedback(data.answer);setBusy(false);
  }
  async function perform(path,body,clear=true){const id=++requestId;if(clear)feedback('');setBusy(true);try{const data=await api('/v1/operator/system-data/'+path,{method:'POST',body:JSON.stringify(body)});if(current()&&id===requestId)render(data);}catch(e){if(current()&&id===requestId){feedback(e.message,true);setBusy(false);}}}
  $('[data-filter-form]').onsubmit=e=>{e.preventDefault();if(busy)return;try{perform('browse',{plan:readPlan()});}catch(e){feedback(e.message,true);}};
  $('[data-apply-columns]').onclick=()=>{try{perform('browse',{plan:readPlan()});$('.sd-columns').open=false;}catch(e){feedback(e.message,true);}};
  $('[data-entity]').onchange=()=>{fields();perform('browse',{plan:readPlan()});};
  $('[data-clear]').onclick=()=>{fields();perform('browse',{plan:readPlan()});};
  $('[data-prev]').onclick=()=>perform('browse',{plan,offset:Math.max(0,result.offset-50)});
  $('[data-next]').onclick=()=>perform('browse',{plan,offset:result.offset+50});
  $('[data-ask-form]').onsubmit=e=>{e.preventDefault();if(!busy)perform('ask',{question:$('#sd-question').value.trim()});};
  $$('[data-example]').forEach(b=>b.onclick=()=>{$('#sd-question').value=b.dataset.example;$('#sd-question').focus();});
  $('[data-export]').onclick=async()=>{if(busy||!plan)return;setBusy(true);try{const response=await api('/v1/operator/system-data/export',{method:'POST',body:JSON.stringify({plan})});const blob=await response.blob();if(!current())return;const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=`hooklight-${plan.entity}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);feedback(`Exportación lista: ${result.total} registros con los filtros y columnas de la tabla actual.`);}catch(e){if(current())feedback(e.message,true);}finally{if(current())setBusy(false);}};
  fields();await perform('browse',{plan:readPlan()});
}
if(typeof module!=='undefined')module.exports={mountSystemData};
