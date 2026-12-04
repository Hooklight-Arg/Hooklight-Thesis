/* Shared Guard / Verify / Academy summary. The API owns scope and totals. */
(function(root){
  let chart,themeObserver,csvUrl;
  const number=new Intl.NumberFormat('es-AR',{maximumFractionDigits:1});
  const fmt=value=>value==null?'Muestra insuficiente':number.format(value);
  const date=value=>value?new Intl.DateTimeFormat('es-AR',{dateStyle:'short',timeZone:'America/Argentina/Buenos_Aires'}).format(new Date(value.length===10?value+'T12:00:00-03:00':value)):'Sin uso registrado';
  const periods=[['today','Hoy'],['7','Últimos 7 días'],['30','Últimos 30 días'],['90','Últimos 90 días'],['month','Este mes'],['previous_month','Mes anterior'],['custom','Personalizado']];
  function destroy(){chart?.destroy();themeObserver?.disconnect();chart=themeObserver=null;}
  async function mount({host,api,E,product,section,current}){
    destroy();
    if(csvUrl){URL.revokeObjectURL(csvUrl);csvUrl=null;}
    const P=root.HooklightProducts;
    const title={guard:'Análisis de correos',verify:'Consultas',academy:'Ejercicios completados'}[product];
    const base='#/products/'+product;
    const query=new URLSearchParams(location.hash.split('?')[1]);
    const filters=new URLSearchParams();
    for(const key of ['period','start','end','origin','organization'])if(query.has(key))filters.set(key,query.get(key));
    if(!filters.has('period'))filters.set('period','30');
    const isList=section!=='overview',view=isList?(query.get('view')||'records'):'';
    const page=Number(query.get('page')||0);
    const endpoint='/v1/administration/entitlements/product-summary/'+product;
    const href=(extra={},path=base)=>{const q=new URLSearchParams(filters);Object.entries(extra).forEach(([k,v])=>v==null||v===''?q.delete(k):q.set(k,v));return path+'?'+q;};
    const activityPath=base+'/'+({guard:'emails',verify:'consultations',academy:'progress'}[product]);
    const drill=v=>href({view:v},activityPath);
    const subscribers=extra=>P.subscriberHref(product,{summary:'1',...Object.fromEntries(filters),...extra});
    const reason=r=>({1:'Cuota agotada',2:'Cerca del límite',3:'Sin actividad en el período',4:'Baja tasa de finalización'})[r.product_attention];
    const orgHref=r=>r.organization_id?href({organization:r.organization_id},base):subscribers({subscriber:r.id});
    host.innerHTML=`<div class="ps-workspace" data-product="${product}"><section class="ps-card ps-filters" aria-label="Filtros del resumen">
      <form><fieldset><legend>Período</legend><div class="ps-periods">${periods.map(([key,label])=>`<button class="ps-pill" type="button" data-period="${key}" aria-pressed="${filters.get('period')===key}">${label}</button>`).join('')}</div>
      <div class="ps-custom" ${filters.get('period')==='custom'?'':'hidden'}><label>Desde<input name="start" type="date" required value="${E(filters.get('start')||'')}"></label><label>Hasta<input name="end" type="date" required value="${E(filters.get('end')||'')}"></label><button class="button primary" type="submit">Aplicar</button><small>Hasta 1 año.</small></div>
      <p class="ps-error" role="alert"></p></fieldset>
      <label>Origen<select name="origin"><option value="">Todos</option><option value="direct">Directo</option><option value="partner">Vía partner</option></select></label>
      <label class="ps-org">Organización<input name="organization" type="search" role="combobox" aria-autocomplete="list" aria-controls="ps-org-options" aria-expanded="false" autocomplete="off" placeholder="Escribí para buscar una organización"><ul id="ps-org-options" role="listbox" hidden></ul><button type="button" data-clear-org hidden>Quitar organización ×</button></label></form>
      </section><div data-ps-results aria-live="polite">Cargando uso…</div></div>`;
    const workspace=host.querySelector('.ps-workspace'),form=host.querySelector('form'),target=host.querySelector('[data-ps-results]');
    const error=host.querySelector('.ps-error');
    const custom=host.querySelector('.ps-custom');
    const navigate=(extra,path=base)=>{location.hash=href(extra,path);};
    form.onsubmit=event=>{
      event.preventDefault();
      const start=form.elements.start.value,end=form.elements.end.value;
      const today=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Argentina/Buenos_Aires',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
      const anniversary=new Date(start+'T12:00:00Z'),month=anniversary.getUTCMonth();anniversary.setUTCFullYear(anniversary.getUTCFullYear()+1);
      if(anniversary.getUTCMonth()!==month)anniversary.setUTCDate(0);
      if(!start||!end||start>end||end>today||new Date(end+'T12:00:00Z')>=anniversary){error.textContent='Elegí fechas válidas y ordenadas, sin fechas futuras, hasta un año.';return;}
      navigate({period:'custom',start,end});
    };
    host.querySelectorAll('[data-period]').forEach(button=>button.onclick=()=>{
      if(button.dataset.period==='custom'){
        custom.hidden=false;form.elements.start.focus();
        host.querySelectorAll('[data-period]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
      }else navigate({period:button.dataset.period,start:null,end:null});
    });
    let data;
    try{data=await api(endpoint+'?'+filters+(isList?'&'+new URLSearchParams({view,page}):''));}
    catch(err){if(current()){target.textContent=err.message;error.textContent='Revisá los filtros del resumen.';}return;}
    if(!current())return;
    const subscriberLink=document.querySelector('#navigation-actions a[href*="/subscribers"]');
    if(subscriberLink)subscriberLink.href=subscribers({});
    form.elements.start.max=form.elements.end.max=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Argentina/Buenos_Aires',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
    form.elements.start.value=filters.get('start')||data.start;
    form.elements.end.value=filters.get('end')||data.end;
    form.elements.origin.insertAdjacentHTML('beforeend',data.partners.map(p=>`<option value="${E('name:'+p)}">${E(p)}</option>`).join(''));
    form.elements.origin.value=filters.get('origin')||'';
    form.elements.origin.onchange=()=>navigate({origin:form.elements.origin.value,organization:null});
    const org=form.elements.organization,options=host.querySelector('#ps-org-options'),clear=host.querySelector('[data-clear-org]');
    const selected=data.organizations.find(o=>o.id===filters.get('organization'));
    org.value=selected?.name||'';clear.hidden=!selected;
    clear.onclick=()=>navigate({organization:null});
    const normalize=s=>s.normalize('NFD').replace(/\p{M}/gu,'').toLocaleLowerCase('es');
    let optionIndex=-1;
    org.oninput=()=>{
      const matches=data.organizations.filter(o=>normalize(o.name).includes(normalize(org.value.trim()))).slice(0,20);
      options.innerHTML=matches.map(o=>`<li role="option" aria-selected="false" id="ps-org-${o.id}" data-org="${o.id}">${E(o.name)}</li>`).join('')||'<li role="presentation">Sin coincidencias</li>';
      options.hidden=false;org.setAttribute('aria-expanded','true');optionIndex=-1;
      options.querySelectorAll('[data-org]').forEach(li=>li.onmousedown=e=>{e.preventDefault();navigate({organization:li.dataset.org});});
    };
    org.onkeydown=event=>{
      if(event.key==='Escape'){event.preventDefault();options.hidden=true;org.setAttribute('aria-expanded','false');org.removeAttribute('aria-activedescendant');return;}
      const items=[...options.querySelectorAll('[data-org]')];
      if(['ArrowDown','ArrowUp'].includes(event.key)){
        event.preventDefault();if(options.hidden)org.oninput();
        const nodes=[...options.querySelectorAll('[data-org]')];
        optionIndex=Math.max(0,Math.min(nodes.length-1,optionIndex+(event.key==='ArrowDown'?1:-1)));
        nodes.forEach((li,i)=>li.setAttribute('aria-selected',String(i===optionIndex)));
        if(nodes[optionIndex]){org.setAttribute('aria-activedescendant',nodes[optionIndex].id);nodes[optionIndex].scrollIntoView({block:'nearest'});}
      }else if(event.key==='Enter'){
        event.preventDefault();const choice=items[optionIndex]||items[0];if(choice)navigate({organization:choice.dataset.org});
      }
    };
    org.onblur=()=>{options.hidden=true;org.setAttribute('aria-expanded','false');};
    const scope=`${date(data.start)} al ${date(data.end)}`;
    const insufficient=data.subscribers.some(r=>r.sample_insufficient);
    const sample=product==='academy'?`<p class="ps-help">Hacen falta al menos ${data.minimum_sample} personas para mostrar el promedio de una organización.${insufficient?' Muestra insuficiente en parte de la selección.':''}</p>`:'';
    const rowTable=(rows,kind)=>`<div class="ps-table" role="region" tabindex="0" aria-label="${E(kind)}"><table><caption>${E(kind)} · ${scope}</caption><thead><tr><th scope="col">Organización / persona</th><th scope="col">Origen</th><th scope="col">${product==='academy'?'Completados':'Uso'}</th>${product==='academy'?'<th scope="col">Personas con actividad</th><th scope="col">Intentos</th><th scope="col">Finalización</th>':''}<th scope="col">Último uso</th><th scope="col">Acción</th></tr></thead><tbody>${rows.map(r=>`<tr><th scope="row">${E(r.name)}</th><td>${E(r.partner_names.length?'Vía partner':'Directo')}</td><td>${r.sample_insufficient?'Muestra insuficiente':fmt(r.product_total)}</td>${product==='academy'?`<td>${r.sample_insufficient?'—':fmt(r.product_people)}</td><td>${r.sample_insufficient?'—':fmt(r.product_attempts)}</td><td>${r.sample_insufficient||!r.product_attempts?'—':fmt(r.product_total/r.product_attempts*100)+' %'}</td>`:''}<td>${date(r.product_last_use)}</td><td><a href="${E(orgHref(r))}">${kind==='Para atender'?E(reason(r))+' · Atender →':'Ver actividad →'}</a></td></tr>`).join('')}</tbody></table>${rows.length?'':'<p>Sin resultados para estos filtros.</p>'}</div>`;
    if(isList){
      let listTitle=title,body='';
      if(product==='academy'||view==='attention'){
        const rows=view==='attention'?data.attention:view==='people'?data.subscribers.filter(r=>r.product_people):view==='completed'?data.subscribers.filter(r=>r.product_total):['attempts','rate'].includes(view)?data.subscribers.filter(r=>r.product_attempts):data.subscribers;
        listTitle=view==='attention'?'Para atender':view==='people'?'Personas con actividad':view==='completed'?'Ejercicios completados':view==='attempts'?'Intentos':view==='rate'?'Tasa de finalización':'Actividad de Academy';
        body=`<p data-academy-list-summary>${fmt(data.people)} personas con actividad · ${fmt(data.total)} completados · ${fmt(data.attempts)} intentos · ${data.completed_percent==null?'—':fmt(data.completed_percent)+' %'} de finalización</p>`+rowTable(rows,listTitle);
      }else{
        body=`<p data-record-count>${fmt(data.record_count)} ${product==='guard'?'análisis':'consultas'} · ${scope}</p><div class="ps-records">${data.records.map(r=>`<details class="analysis-entry"><summary><span>${E(r.subscriber_name)}</span><time datetime="${E(r.created_at)}">${date(r.created_at)}</time><b>${E(r.risk_level)} · ${r.risk_score}/100</b><span>Ver señales +</span></summary><ul>${(r.reasons||[]).map(reason=>`<li>${E(reason.description||reason.code||String(reason))}${reason.weight!=null?' · +'+E(reason.weight):''}</li>`).join('')||'<li>Sin señales registradas para este análisis.</li>'}</ul></details>`).join('')||'<p>Sin actividad para estos filtros.</p>'}</div><nav class="ps-pages" aria-label="Páginas de actividad">${page?`<a href="${E(href({view,page:page-1},activityPath))}">← Anterior</a>`:''}<span>Página ${page+1}</span>${(page+1)*50<data.record_count?`<a href="${E(href({view,page:page+1},activityPath))}">Siguiente →</a>`:''}</nav>`;
      }
      target.innerHTML=`<section class="ps-card"><a href="${E(href())}">← Volver al resumen</a><h2>${listTitle}</h2>${sample}${body}</section>`;
      return;
    }
    const compare=(now,previous)=>previous?`${now>=previous?'▲':'▼'} ${fmt(Math.abs((now-previous)/previous*100))} % vs. período anterior`:'Sin base de comparación';
    const stats=product==='academy'?
      [['Personas con actividad',fmt(data.people),compare(data.people,data.previous_people),drill('people')],['Ejercicios completados',fmt(data.total),compare(data.total,data.previous_total),drill('completed')],['Tasa de finalización',data.completed_percent==null?'—':fmt(data.completed_percent)+' %',data.previous_completed_percent?compare(data.completed_percent,data.previous_completed_percent):'completados / intentos',drill('rate')],['Intentos',fmt(data.attempts),compare(data.attempts,data.previous_attempts),drill('attempts')]]:
      [[title,fmt(data.total),compare(data.total,data.previous_total),drill('records')],['Suscriptores con actividad',fmt(data.active),compare(data.active,data.previous_active),subscribers({activity:'1'})],['Para atender',fmt(data.attention.length),product==='verify'?'Cuota actual o falta de actividad':'sin actividad en el período',subscribers({attention:'1'})]];
    const maximum=Math.max(1,...data.ranking.map(r=>r.product_total));
    target.innerHTML=`<p class="ps-scope">${scope}</p><section class="ps-kpis" aria-label="Indicadores">${stats.map(([label,value,hint,link])=>`<a class="ps-kpi" href="${E(link)}"><span>${label}</span><strong>${value}</strong><span class="ps-kpi-foot"><small>${E(hint)}</small><b>Ver →</b></span></a>`).join('')}</section>${sample}
      <section class="ps-card ps-trend"><div class="ps-section-title"><h2>${title} por día</h2><div class="ps-segment" role="group" aria-label="Vista del gráfico"><button type="button" data-mode="origin" aria-pressed="${query.get('mode')!=='total'}">Por origen</button><button type="button" data-mode="total" aria-pressed="${query.get('mode')==='total'}">Total</button></div></div>
      <div class="ps-chart"><canvas role="img" aria-label="${title} por día; valores disponibles en la tabla"></canvas></div>
      <div class="ps-chart-actions"><span>Directo · ${fmt(data.daily.reduce((s,d)=>s+d.direct,0))} <span class="ps-partner">Vía partner · ${fmt(data.daily.reduce((s,d)=>s+d.partner,0))}</span></span><span><button class="ps-link" type="button" data-table aria-expanded="false" aria-controls="ps-values">Ver como tabla</button><a data-csv download="${product}-${data.start}-${data.end}.csv" href="#">Descargar CSV</a></span></div>
      <div id="ps-values" class="ps-table" role="region" aria-label="Valores diarios" tabindex="0" hidden><table><caption>${title} · ${scope}</caption><thead><tr><th scope="col">Fecha</th><th scope="col">Directo</th><th scope="col">Vía partner</th><th scope="col">Total</th></tr></thead><tbody>${data.daily.map(d=>`<tr><th scope="row"><time datetime="${d.date}">${date(d.date)}</time></th><td>${d.direct}</td><td>${d.partner}</td><td>${d.total}</td></tr>`).join('')}</tbody></table></div></section>
      <div class="ps-columns"><section class="ps-card"><div class="ps-section-title"><h2>Quién más lo usa</h2><a href="${E(product==='academy'?drill('completed'):subscribers({activity:'1'}))}">Ver todos →</a></div><ol class="ps-ranking">${data.ranking.filter(r=>product!=='academy'||r.organization_id).map((r,i)=>`<li><a href="${E(orgHref(r))}"><b>${i+1}</b><span class="ps-rank-name"><span>${E(r.name)} <small class="ps-chip">${E(r.partner_names.length?'Vía partner':'Directo')}</small></span><span class="ps-track"><i data-ui-width="${r.product_total/maximum*100}"></i></span></span><b>${fmt(r.product_total)}</b></a></li>`).join('')||'<li>Sin actividad para estos filtros.</li>'}</ol></section>
      <section class="ps-card"><div class="ps-section-title"><h2>Para atender</h2><a href="${E(product==='academy'?drill('attention'):subscribers({attention:'1'}))}">Ver los ${fmt(data.attention.length)} →</a></div><ul class="ps-attention">${data.attention.slice(0,5).map(r=>`<li><a href="${E(orgHref(r))}"><span><b>${E(r.name)}</b><small>Último uso: ${date(r.product_last_use)}</small></span><span><small class="ps-chip ps-warning">${E(reason(r))}</small><b>Atender →</b></span></a></li>`).join('')||'<li>Sin casos para atender.</li>'}</ul></section></div>
      <section class="ps-card" id="ps-organization"><h2>Actividad por organización</h2><p>${product==='guard'?'Los análisis del período, con el motivo de cada puntaje.':product==='verify'?'Las consultas del período, con sus señales de riesgo.':'La práctica y el avance de formación en el período.'}</p>${selected?`<h3>${E(selected.name)}</h3>${product==='academy'?rowTable(data.subscribers,'Práctica y avance'):`<a class="button secondary" href="${E(drill('records'))}">Ver los ${fmt(data.total)} ${product==='guard'?'análisis':'consultas'} con sus señales →</a><div data-org-records></div>`}`:'<div class="ps-empty">Elegí una organización en el filtro de arriba o tocá una del ranking para ver su actividad.</div>'}</section>`;
    if(product==='academy')target.querySelector('.ps-trend').insertAdjacentHTML('beforeend','<p class="ps-help">La tasa divide los completados por los intentos acumulados de las prácticas con actividad en el período. Los contadores históricos no permiten fechar cada intento. Solo se muestran cohortes con muestra suficiente.</p>');
    const tableButton=host.querySelector('[data-table]'),table=host.querySelector('#ps-values');
    tableButton.onclick=()=>{table.hidden=!table.hidden;tableButton.setAttribute('aria-expanded',String(!table.hidden));tableButton.textContent=table.hidden?'Ver como tabla':'Ocultar tabla';if(!table.hidden)table.focus();};
    const csv='\uFEFFFecha,Directo,Vía partner,Total\r\n'+data.daily.map(d=>[d.date,d.direct,d.partner,d.total].join(',')).join('\r\n');
    csvUrl=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
    host.querySelector('[data-csv]').href=csvUrl;
    function draw(mode){
      destroy();const canvas=host.querySelector('canvas');if(!root.Chart)return;
      const palette=()=>getComputedStyle(workspace),css=palette();
      const datasets=mode==='total'?[{label:'Total',data:data.daily.map(d=>d.total),backgroundColor:css.getPropertyValue('--ps-color')}]:[
        {label:'Directo',data:data.daily.map(d=>d.direct),backgroundColor:css.getPropertyValue('--ps-color')},
        {label:'Vía partner',data:data.daily.map(d=>d.partner),backgroundColor:css.getPropertyValue('--ps-partner')}];
      chart=new root.Chart(canvas,{type:'bar',data:{labels:data.daily.map(d=>date(d.date)),datasets},options:{responsive:true,maintainAspectRatio:false,animation:false,interaction:{mode:'index',intersect:false},plugins:{legend:{position:'bottom',labels:{color:css.getPropertyValue('--text')}},tooltip:{callbacks:{afterBody:items=>'Total: '+data.daily[items[0].dataIndex].total}}},scales:{x:{stacked:false,title:{display:true,text:'Fecha',color:css.getPropertyValue('--muted')},ticks:{maxTicksLimit:canvas.clientWidth<500?5:12,maxRotation:0,color:css.getPropertyValue('--muted')},grid:{display:false}},y:{stacked:false,beginAtZero:true,title:{display:true,text:title,color:css.getPropertyValue('--muted')},ticks:{precision:0,color:css.getPropertyValue('--muted')},grid:{color:css.getPropertyValue('--line')}}}}});
      themeObserver=new MutationObserver(()=>{const p=palette();chart.options.scales.x.ticks.color=chart.options.scales.y.ticks.color=p.getPropertyValue('--muted');chart.options.scales.x.title.color=chart.options.scales.y.title.color=p.getPropertyValue('--muted');chart.options.scales.y.grid.color=p.getPropertyValue('--line');chart.options.plugins.legend.labels.color=p.getPropertyValue('--text');chart.data.datasets[0].backgroundColor=p.getPropertyValue('--ps-color');if(chart.data.datasets[1])chart.data.datasets[1].backgroundColor=p.getPropertyValue('--ps-partner');chart.update('none');});
      themeObserver.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
      host.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)));
    }
    host.querySelectorAll('[data-mode]').forEach(button=>button.onclick=()=>{const q=new URLSearchParams(location.hash.split('?')[1]);q.set('mode',button.dataset.mode);history.replaceState(history.state,'',base+'?'+q);draw(button.dataset.mode);});
    draw(query.get('mode')==='total'?'total':'origin');
    if(selected&&product!=='academy'){
      const records=await api(endpoint+'?'+filters+'&view=records');if(!current())return;
      host.querySelector('[data-org-records]').innerHTML=records.records.slice(0,5).map(r=>`<details class="analysis-entry"><summary><time>${date(r.created_at)}</time><strong>${E(r.risk_level)} · ${r.risk_score}/100</strong><span>Ver señales +</span></summary><ul>${r.reasons.map(r=>`<li>${E(r.description||r.code||String(r))}</li>`).join('')||'<li>Sin señales registradas.</li>'}</ul></details>`).join('');
    }
  }
  root.HooklightProductSummary={mount,destroy};
})(typeof globalThis!=='undefined'?globalThis:this);
