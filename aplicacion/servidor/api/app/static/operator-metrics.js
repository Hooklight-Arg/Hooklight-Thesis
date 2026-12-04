/* Authenticated vanilla dashboard. Ratios and populations come only from the API. */
(function(global){
  'use strict';
  const number=value=>value==null?'N/D':Number(value).toLocaleString('es-AR');
  const percent=value=>value==null?'N/D':Number(value).toLocaleString('es-AR',{minimumFractionDigits:0,maximumFractionDigits:2})+'%';
  const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const states={draft:'Borrador',approved:'Aprobada',scheduled:'Programada',running:'En curso',completed:'Terminada',cancelled:'Cancelada'};
  const labelState=value=>states[value]||'Estado sin informar';
  const date=value=>value?(new Date(value).getTime()===0?'Período completo':new Date(value).toLocaleDateString('es-AR')):'Fecha sin informar';
  function funnelSvg(t){
    const bands=[['Enviados',t.sent,t.sent_percent],['Abrieron',t.opened,t.open_percent],['Clickearon',t.clicked,t.click_percent]];
    return `<div class="metrics-funnel" role="img" aria-label="Embudo esquemático: enviados ${number(t.sent)}, abrieron ${number(t.opened)}, clickearon ${number(t.clicked)}">${bands.map(([label,count,p],i)=>`<div class="metrics-funnel-stage stage-${i}"><span class="funnel-count">${number(count)}</span><span class="funnel-copy"><b class="funnel-label">${label}</b><span class="funnel-value">${percent(p)}${i?' del total':''}</span></span></div>`).join('')}</div>`;
  }
  function rankRiskColor(value){
    if(value==null)return 'var(--muted)';
    const rate=Math.min(100,Math.max(0,Number(value)));
    // Visual color stops taken from the supplied mockup, not benchmark thresholds.
    if(rate<=10)return '#3fb950';
    if(rate<18)return `color-mix(in srgb,#3fb950 ${(18-rate)/8*100}%,#f5a524)`;
    if(rate<=35)return '#f5a524';
    if(rate<45)return `color-mix(in srgb,#f5a524 ${(45-rate)/10*100}%,#ef4444)`;
    return '#ef4444';
  }
  function createOperatorMetrics({api,context,escapeHtml=escape,portfolio=false,campaignHref=c=>'#/campaigns/'+encodeURIComponent(c.id)}){
    const E=escapeHtml;
    let mapObserver=null,actionsHost=null,host=null,view=null,documentData=null,filters={},fixedOrganization=null,scope='global',epoch=0,controller=null,charts=[],map=null,themeObserver=null,detailsData=null,detailsPending=false;
    const q=selector=>view?.querySelector(selector);
    function cleanCharts(){charts.forEach(c=>c.destroy());charts=[];}
    function cleanMap(){mapObserver?.disconnect();mapObserver=null;if(map){map.stop();map.closePopup();map.remove();map=null;}}
    function reset(){epoch++;controller?.abort();controller=null;cleanCharts();cleanMap();themeObserver?.disconnect();themeObserver=null;host=null;view=null;actionsHost=null;documentData=null;detailsData=null;detailsPending=false;}
    function active(ticket){return ticket===epoch&&view?.isConnected;}
    function query(details=false){
      const values={scope,period:filters.period||'90',...filters};
      if(fixedOrganization)values.organization_id=fixedOrganization;
      if(details&&documentData)values.to=documentData.period.end;
      return '/v1/operator/metrics'+(details?'/details':'')+'?'+new URLSearchParams(Object.entries(values).filter(([,v])=>v!==''&&v!=null));
    }
    function remember(){
      const params=new URLSearchParams(location.hash.split('?')[1]||'');
      for(const key of ['organization_id','site_id','recipient_type','area','campaign_id','period','from','to']){params.delete(key);if(filters[key])params.set(key,filters[key]);}
      history.replaceState({},'',location.hash.split('?')[0]+(params.size?'?'+params:''));
    }
    function palette(){const css=getComputedStyle(view);return Object.fromEntries(['orange','text','muted','line','paper','canvas','green','yellow','red'].map(k=>[k,css.getPropertyValue('--'+k).trim()]));}
    function riskColor(rate){return rate==null?'var(--muted)':`color-mix(in srgb,var(--green) ${100-Math.min(100,Math.max(0,rate))}%,var(--red))`;}
    function table(headers,body){return `<div class="metrics-table-scroll" tabindex="0" aria-label="Tabla desplazable"><table class="metrics-table"><thead><tr>${headers.map(h=>`<th scope="col">${h}</th>`).join('')}</tr></thead><tbody>${body}</tbody></table></div>`;}
    function cell(value,cls=''){return `<td class="${cls}">${value}</td>`;}
    function campaignTable(campaigns){return table(['Campaña','Estado','Enviados','Abrieron','Clics','Tasa de clic','Calidad'],campaigns.map(c=>`<tr>${cell(`<a href="${E(campaignHref(c))}">${E(c.name)}</a>${!documentData.filters.organization_id?`<small>${E(c.organization_name)}</small>`:''}`,'metrics-full-name')}${cell(`<span class="state-chip ${c.status==='completed'?'success':c.status==='running'?'warning':'neutral'}">${labelState(c.status)}</span>`)}${cell(number(c.sent),'metrics-number')}${cell(number(c.opened)+'<small>'+percent(c.open_percent)+'</small>','metrics-number')}${cell(number(c.clicked),'metrics-number')}${cell(`<span data-ui-color="${riskColor(c.click_percent)}">${percent(c.click_percent)}</span>`,'metrics-number')}${cell(E(c.quality))}</tr>`).join(''));}
    function filterMarkup(data){
      const names={organization_id:portfolio?'Todos los clientes':'Todas las organizaciones',site_id:'Todas las sedes',recipient_type:'Todos',area:'Todas las áreas',campaign_id:'Todas las campañas'};
      const control=([key,option])=>`<label>${E(option.label)}<select data-metrics-filter="${key}" aria-label="${E(option.label)}"><option value="">${names[key]}</option>${option.items.map(o=>`<option value="${E(o.value)}" ${filters[key]===o.value?'selected':''}>${E(o.label)}</option>`).join('')}</select></label>`;
      const entries=Object.entries(data.options).filter(([,option])=>option.visible),extra=entries.filter(([key])=>!['organization_id','campaign_id'].includes(key));
      return `<div class="metrics-main-filters">${entries.filter(([key])=>['organization_id','campaign_id'].includes(key)).map(control).join('')}<label>Período<select data-metrics-filter="period" aria-label="Período"><option value="90" ${!['full','custom'].includes(filters.period)?'selected':''}>Últimos 90 días</option><option value="full" ${filters.period==='full'?'selected':''}>Período completo</option><option value="custom" ${filters.period==='custom'?'selected':''}>Personalizado</option></select></label>${filters.period==='custom'?`<label>Desde<input type="date" data-range-from value="${E((filters.from||'').slice(0,10))}" required></label><label>Hasta<input type="date" data-range-to value="${E((filters.to||'').slice(0,10))}" required></label><button class="button secondary" type="submit">Aplicar rango</button>`:''}${extra.length?`<button type="button" class="button secondary" data-more-filters aria-expanded="${extra.some(([key])=>filters[key])}" aria-controls="metrics-more-filters">Más filtros${extra.some(([key])=>filters[key])?' · activos':''}</button>`:''}<button class="button quiet metrics-clear" type="button" data-metrics-clear>Limpiar</button></div>${extra.length?`<div id="metrics-more-filters" class="metrics-extra-filters" ${extra.some(([key])=>filters[key])?'':'hidden'}>${extra.map(control).join('')}</div>`:''}`;
    }

    function ranking(campaigns){
      return [...campaigns].sort((a,b)=>(b.click_percent??-1)-(a.click_percent??-1)||a.name.localeCompare(b.name)).map((c,i)=>`<div class="metrics-rank-row" tabindex="0" aria-describedby="metrics-tip-${i}" data-rank-row><div class="metrics-rank-identity"><span class="metrics-rank-name">${E(c.name)}</span><span class="metrics-rank-state ${c.status==='completed'?'is-finished':c.status==='running'?'is-running':''}">${labelState(c.status)}</span><span class="metrics-rank-meta"><span>${E(c.organization_name)}</span> · ${number(c.sent)} enviados · ${number(c.clicked)} clics</span></div><div class="metrics-rank-track"><div data-ui-width="${c.click_percent==null?0:Math.max(3,Math.min(100,c.click_percent*100/Math.max(50,...campaigns.map(item=>item.click_percent??0))))}" data-ui-background="${rankRiskColor(c.click_percent)}"></div></div><strong class="metrics-rank-percent" data-ui-color="${rankRiskColor(c.click_percent)}">${percent(c.click_percent)}</strong><div role="tooltip" id="metrics-tip-${i}" class="metrics-rank-tooltip" popover="manual"><strong>${E(c.name)}</strong><span>Organización: ${E(c.organization_name)}</span><span>Estado: ${labelState(c.status)}</span><span>Enviados: ${number(c.sent)}</span><span>Abrieron: ${number(c.opened)} · ${percent(c.open_percent)}</span><span>Clics: ${number(c.clicked)}</span><span>Tasa de clic: ${percent(c.click_percent)}</span><span>Calidad: ${E(c.quality)}</span></div></div>`).join('');
    }
    function render(){
      cleanCharts();cleanMap();const d=documentData,t=d.totals,general=!portfolio&&scope==='global'&&!d.filters.organization_id;
      const grafana=new URL('/d/dashboard/hooklight-dashboard',location.origin);grafana.port='3000';if(d.filters.organization_id)grafana.searchParams.set('var-organization',d.filters.organization_id);
      const shortDate=value=>new Date(value).toLocaleDateString('es-AR',{day:'numeric',month:'numeric'});
      const periodLabel=d.period.selection==='full'?'período completo':`período ${shortDate(d.period.start)} → ${shortDate(d.period.end)}`;
      view.innerHTML=`${portfolio?'':`<div class="metrics-review"><a class="button secondary" href="${E(grafana.href)}" target="_blank" rel="noopener">Grafana · respaldo ↗</a></div>`}<form class="metrics-filters" aria-label="Filtros de métricas">${filterMarkup(d)}</form><div class="metrics-scope-line"><p class="metrics-scope">${number(t.sent)} destinatarios${portfolio?'':' · '+number(t.shared_mailbox_exposures)+' vía casillas compartidas'} · ${periodLabel}</p><span class="scope-help" tabindex="0" aria-label="Cómo se cuentan los destinatarios" aria-describedby="metrics-scope-tooltip">ⓘ<span role="tooltip" id="metrics-scope-tooltip">Destinatarios: direcciones que recibieron al menos un envío en el período elegido. Cada dirección cuenta una vez por campaña (si está en varias, suma en cada una). Una casilla compartida (ej. info@empresa) cuenta como 1 destinatario, aunque la lean varias personas.</span></span></div>

      ${general?`<details class="metrics-panel metrics-comparison"><summary>Comparación entre organizaciones <span>${d.organizations.length} organizaciones · ${number(t.sent)} enviados</span></summary><div class="metrics-comparison-body">${table(['Organización','Enviados','Apertura','Tasa de clic'],d.organizations.map(o=>`<tr>${cell(E(o.name),'metrics-full-name')}${cell(number(o.sent),'metrics-number')}${cell(percent(o.open_percent),'metrics-number')}${cell(percent(o.click_percent),'metrics-number')}</tr>`).join('')+`<tr class="metrics-global-total">${cell('Global de plataforma')}${cell(number(t.sent),'metrics-number')}${cell(percent(t.open_percent),'metrics-number')}${cell(percent(t.click_percent),'metrics-number')}</tr>`)}<p class="metrics-benchmark">Referencia externa: <a href="${E(d.benchmark.url)}" target="_blank" rel="noopener">KnowBe4 ${d.benchmark.year}</a> · ${percent(d.benchmark.percent)}. Las poblaciones y condiciones pueden diferir.</p></div></details>`:''}
      <div class="metrics-objective-cards">
      <section class="metrics-panel metrics-risk-panel"><h2 class="metrics-label"><span class="metrics-info" aria-hidden="true">i</span> Riesgo de la organización</h2><p class="metrics-description">De todas las personas que recibieron el phishing, cuántas abrieron el correo y cuántas hicieron clic. Es la exposición real de la empresa.</p><div class="metrics-funnel-layout"><div>${funnelSvg(t)}</div><div class="metrics-side-rates"><div class="metrics-rate-card is-open"><div class="metrics-rate-label">Tasa de apertura</div><strong data-metrics-open-rate>${percent(t.open_percent)}</strong><div class="metrics-rate-caption">${number(t.opened)} de ${number(t.sent)} enviados</div></div><div class="metrics-rate-card is-click"><div class="metrics-rate-label">Tasa de clic — riesgo</div><strong data-metrics-click-rate>${percent(t.click_percent)}</strong><div class="metrics-rate-caption">${number(t.clicked)} de ${number(t.sent)} enviados${portfolio?'':' · comparable con KnowBe4'}</div></div></div></div><p class="metrics-human">En humano: de cada 100 que reciben el correo, cuántos lo abren y cuántos pican. Más abajo en rojo = más riesgo.</p></section>
      <section class="metrics-panel metrics-lure-panel"><h2 class="metrics-label"><span class="metrics-info" aria-hidden="true">i</span> Efectividad del señuelo</h2><p class="metrics-description">De las personas que abrieron el correo, cuántas cayeron en el clic. Mide qué tan convincente fue el engaño.</p><div class="metrics-donut-layout"><div class="metrics-donut-host" role="img" aria-label="${percent(t.effectiveness_percent)} picó tras abrir" data-ui-donut="${Math.min(100,Math.max(0,t.effectiveness_percent??0))}"><div class="metrics-donut-inner"><strong data-metrics-effectiveness>${percent(t.effectiveness_percent)}</strong><span>picó tras abrir</span></div></div><div class="metrics-donut-explanation"><p class="metrics-donut-headline">${t.opened?'De los '+number(t.opened)+' que abrieron, <b>'+number(t.clicked)+' hicieron clic</b>':'Sin aperturas para calcular'}</p><p>Esta es tu idea: clic sobre abiertos. Mide la calidad del señuelo, no el riesgo de la empresa. Sirve para saber qué tan bueno fue el correo en sí y mejorar la próxima prueba.</p></div></div><p class="metrics-human">En humano: de los que abrieron, cuántos se dejaron engañar. Cuanto más alto, mejor fue el correo señuelo.</p></section>
      ${d.visibility.ranking?`<section class="metrics-panel metrics-rank-panel"><h2>Ranking de campañas</h2><p class="metrics-ranking-subtitle">Ordenadas de la que más picó a la que menos. Color = riesgo (verde → amarillo → rojo). Pasá el mouse por una barra para ver el detalle. Escala visual: 0–${percent(Math.max(50,...d.campaigns.map(c=>c.click_percent??0)))}; 0% conserva una marca mínima.</p><div class="metrics-ranking">${ranking(d.campaigns)}</div><p class="metrics-human">En humano: cada barra es una campaña; más larga y más roja = más gente picó.</p></section>`:''}
      </div>
      ${d.visibility.evolution?'<section class="metrics-panel"><h2>Evolución de la tasa de clic</h2><div class="metrics-line-host"><canvas data-metrics-line role="img" aria-label="Tasa de clic de cada campaña en orden cronológico"></canvas></div><p class="metrics-human">En humano: muestra cómo cambió la proporción que hizo clic en cada campaña.</p></section>':''}
      <section class="metrics-panel"><h2>Campañas</h2>${d.campaigns.length?campaignTable(d.campaigns):'<p class="metrics-empty">No hay campañas para los filtros y el período seleccionados.</p>'}</section>
      <section class="metrics-panel"><h2>Mapa de sedes</h2><div data-metrics-map class="metrics-map"></div>${portfolio?'<p class="metrics-note">Ubicaciones aproximadas de las sedes de la cartera.</p>':`<p class="metrics-note"><span class="risk-legend"><i></i> Menor → mayor tasa de clic</span> · Tamaño: destinatarios con envío · Ubicación aproximada.</p><p class="metrics-human">En humano: permite ver dónde están las sedes y comparar cuántos hicieron clic en cada una.</p>`}<div class="metrics-unlocated"><h3>Sedes sin ubicar</h3>${d.sites.filter(s=>s.lat==null||s.lon==null).map(s=>`<p>${E(s.name)}${general?' · '+E(s.organization_name):''}${portfolio?'':' · '+number(s.sent)+' enviados · '+percent(s.click_percent)}</p>`).join('')||'<p>Todas las sedes de esta selección tienen coordenadas.</p>'}</div></section>
      ${d.visibility.site_results?`<section class="metrics-panel"><h2>Resultados por sede</h2>${table(['Sede','Organización','Enviados','Abrieron','Clics','Tasa de clic'],d.sites.map(s=>`<tr>${cell(E(s.name),'metrics-full-name')}${cell(E(s.organization_name))}${cell(number(s.sent),'metrics-number')}${cell(number(s.opened),'metrics-number')}${cell(number(s.clicked),'metrics-number')}${cell(percent(s.click_percent),'metrics-number')}</tr>`).join(''))}${!d.quality.site_counts_additive?'<p class="metrics-note">Una dirección aparece en varias sedes; los subtotales no son aditivos.</p>':''}</section>`:''}
      ${portfolio?'':`<details class="metrics-details" data-metrics-tech><summary>Detalle técnico</summary><div data-tech-body></div></details><details class="metrics-details" data-metrics-segments><summary>Por segmento</summary><div data-segments-body></div></details>`}`;
      if(actionsHost)actionsHost.replaceChildren(q('.metrics-review a'));
      q('form').onsubmit=event=>{event.preventDefault();if(filters.period==='custom'){const from=q('[data-range-from]').value,to=q('[data-range-to]').value;if(!from||!to||from>to){q('[data-range-to]').setCustomValidity('Elegí un fin igual o posterior al inicio.');q('[data-range-to]').reportValidity();return;}filters.from=new Date(from+'T00:00:00').toISOString();filters.to=new Date(to+'T23:59:59.999').toISOString();remember();load();}};
      view.querySelectorAll('[data-metrics-filter]').forEach(select=>select.onchange=()=>{
        const key=select.dataset.metricsFilter;filters[key]=select.value;
        if(key==='organization_id'){delete filters.site_id;delete filters.campaign_id;delete filters.area;delete filters.recipient_type;}
        if(key==='period'){delete filters.from;delete filters.to;if(select.value==='custom'){render();return;}}
        remember();load();
      });
      const more=q('[data-more-filters]');if(more)more.onclick=()=>{const panel=q('#metrics-more-filters');panel.hidden=!panel.hidden;more.setAttribute('aria-expanded',String(!panel.hidden));};
      q('[data-metrics-clear]').onclick=()=>{filters={period:'90'};remember();load();};
      const hideTips=except=>view.querySelectorAll('.metrics-rank-tooltip').forEach(t=>{if(t!==except&&t.matches(':popover-open'))t.hidePopover();});
      const showTip=row=>{const tip=row.querySelector('.metrics-rank-tooltip');hideTips(tip);if(!tip.matches(':popover-open'))tip.showPopover();const r=row.getBoundingClientRect(),box=tip.getBoundingClientRect();tip.style.left=Math.max(12,Math.min(r.left,innerWidth-box.width-12))+'px';tip.style.top=(r.bottom+box.height+8<innerHeight?r.bottom+8:Math.max(12,r.top-box.height-8))+'px';};
      view.querySelectorAll('[data-rank-row]').forEach(row=>{const hide=()=>{const tip=row.querySelector('.metrics-rank-tooltip');if(!row.contains(document.activeElement)&&!row.classList.contains('is-expanded')&&tip.matches(':popover-open'))tip.hidePopover();};row.onmouseenter=()=>showTip(row);row.onmouseleave=hide;row.addEventListener('focusin',()=>showTip(row));row.addEventListener('focusout',hide);row.onclick=()=>{row.classList.toggle('is-expanded');row.classList.contains('is-expanded')?showTip(row):hide();};row.onkeydown=e=>{if(e.key==='Escape'){row.classList.remove('is-expanded');hideTips();}};});
      for(const selector of ['[data-metrics-tech]','[data-metrics-segments]'])q(selector)?.addEventListener('toggle',()=>{if(q(selector).open)loadDetails();});
      drawCharts();drawMap();
    }
    function drawCharts(){
      if(!documentData||!view?.isConnected)return;cleanCharts();
      if(!global.Chart){view.querySelectorAll('canvas').forEach(c=>{c.hidden=true;c.parentElement.innerHTML='<p class="metrics-empty">No se pudo cargar el gráfico. Consultá los valores de la tabla.</p>';});return;}
      const d=documentData,t=d.totals,p=palette();
      const tooltip={backgroundColor:p.paper,titleColor:p.text,bodyColor:p.text,borderColor:p.line,borderWidth:1,padding:12};
      if(q('[data-metrics-donut]'))charts.push(new Chart(q('[data-metrics-donut]'),{type:'doughnut',data:{labels:['Clickearon','Abrieron sin clic'],datasets:[{data:[t.clicked,t.opened-t.clicked],backgroundColor:[p.orange,p.canvas],borderWidth:0}]},options:{responsive:true,maintainAspectRatio:false,animation:false,cutout:'76%',plugins:{legend:{display:false},tooltip:{...tooltip,callbacks:{label:c=>c.label+': '+number(c.raw)}}}}}));
      if(q('[data-metrics-line]')){
        const campaigns=[...d.campaigns].filter(c=>c.start).sort((a,b)=>a.start.localeCompare(b.start)||a.id.localeCompare(b.id));
        charts.push(new Chart(q('[data-metrics-line]'),{type:'line',data:{labels:campaigns.map(c=>date(c.start)),datasets:[{data:campaigns.map(c=>c.click_percent),borderColor:p.orange,backgroundColor:p.orange,borderWidth:2,pointRadius:4,pointHitRadius:20,tension:.2,spanGaps:false,clip:false}]},options:{responsive:true,maintainAspectRatio:false,animation:false,layout:{padding:{left:6,right:6,top:8}},plugins:{legend:{display:false},tooltip:{...tooltip,callbacks:{title:items=>campaigns[items[0].dataIndex].name,label:item=>{const c=campaigns[item.dataIndex];return [c.organization_name,labelState(c.status),`${number(c.clicked)}/${number(c.sent)} · ${percent(c.click_percent)}`,c.quality];}}}},scales:{x:{ticks:{color:p.muted,maxTicksLimit:4},grid:{display:false},title:{display:true,text:'Inicio de cada campaña',color:p.muted}},y:{min:0,max:100,ticks:{color:p.muted},grid:{color:p.line},title:{display:true,text:'Tasa de clic (%)',color:p.muted}}}}}));
      }
    }
    function drawMap(){
      const target=q('[data-metrics-map]');if(!target)return;
      const located=documentData.sites.filter(s=>s.lat!=null&&s.lon!=null);
      if(!located.length){target.classList.add('is-empty');target.innerHTML='<p class="metrics-empty">No hay sedes con coordenadas para esta selección.</p>';return;}
      if(!global.L){target.innerHTML='<p class="metrics-empty">No se pudo cargar el mapa. Las cifras por sede siguen disponibles.</p>';return;}
      map=L.map(target,{scrollWheelZoom:false,zoomAnimation:false,fadeAnimation:false,markerZoomAnimation:false}).setView([located[0].lat,located[0].lon],8);
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',referrerPolicy:'strict-origin-when-cross-origin'}).addTo(map);
      const points=[];
      for(const s of located){const color=document.createElement('span');color.style.color=riskColor(s.click_percent);view.append(color);const actual=getComputedStyle(color).color;color.remove();const marker=L.circleMarker([s.lat,s.lon],{radius:s.sent?Math.max(5,Math.sqrt(s.sent)*3):4,color:actual,fillColor:actual,fillOpacity:.8,weight:0}).addTo(map);marker.bindPopup(`<strong>${E(s.name)}</strong><br>${E(s.organization_name)}<br>${portfolio?'':number(s.sent)+' enviados · '+number(s.clicked)+' clics · '+percent(s.click_percent)+'<br>'}${s.coordinates_precision==='department'?'Centroide aproximado del departamento':'Referencia de localidad'}`);points.push([s.lat,s.lon]);}
      map.invalidateSize();map.fitBounds(points,{padding:[36,36],maxZoom:points.length===1?13:12});
      mapObserver=new ResizeObserver(()=>{if(map&&target.isConnected){map.invalidateSize();map.fitBounds(points,{padding:[36,36],maxZoom:points.length===1?13:12});}});mapObserver.observe(target);
    }
    async function loadDetails(){
      if(detailsData){renderDetails(detailsData);return;}if(detailsPending)return;
      const ticket=epoch;detailsPending=true;q('[data-tech-body]').textContent='Cargando detalle…';q('[data-segments-body]').textContent='Cargando segmentos…';
      try{const data=await api(query(true),{signal:controller.signal});if(active(ticket)){detailsData=data;renderDetails(data);}}
      catch(error){if(active(ticket)){q('[data-tech-body]').textContent=error.message;q('[data-segments-body]').textContent='No se pudieron consultar los segmentos.';}}
      finally{if(active(ticket))detailsPending=false;}
    }
    function renderDetails(data){
      const quality=data.quality,details=data.details;
      const diag=(title,values)=>`<h3>${title}</h3>${table(['Diagnóstico','Eventos observados'],Object.entries(values).map(([name,n])=>`<tr>${cell(E(name))}${cell(number(n),'metrics-number')}</tr>`).join(''))}`;
      q('[data-tech-body]').innerHTML=`<h3>Calidad de datos</h3><p>${number(quality.inferred_openings)} aperturas inferidas por clic · ${number(quality.missing_identity)} envíos sin identidad · ${number(quality.unknown_period_campaigns)} campañas sin período acreditado.</p><h3>Casillas compartidas</h3><p>${number(data.totals.shared_mailbox_exposures)} exposiciones. Una casilla cuenta como un destinatario; no se estima cuántas personas la leen.</p>${diag('País',details.countries)}${diag('Navegador',details.browsers)}<p class="metrics-note">Diagnóstico de eventos de apertura/clic; no modifica las tasas de destinatarios.</p>`;
      q('[data-segments-body]').innerHTML='<p class="metrics-note">Base: destinatarios individuales con envío acreditado; excluye casillas compartidas.</p>'+Object.entries(details.segments).map(([kind,rows])=>`<h3>${kind==='area'?'Por área':'Por rango de edad'}</h3>${rows.length?table(['Segmento','Enviados','Clics','Tasa de clic'],rows.map(r=>`<tr>${cell(E(r.name))}${cell(number(r.sent),'metrics-number')}${cell(number(r.clicked),'metrics-number')}${cell(percent(r.click_percent),'metrics-number')}</tr>`).join('')):'<p>Sin población disponible.</p>'}`).join('');
    }
    async function load(){
      const ticket=++epoch;controller?.abort();controller=new AbortController();detailsData=null;detailsPending=false;cleanCharts();cleanMap();
      view.innerHTML='<div class="loading-skeleton" role="status" aria-label="Cargando métricas"><span></span><span></span><span></span></div>';view.setAttribute('aria-busy','true');
      try{const data=await api(query(),{signal:controller.signal});if(active(ticket)){documentData=data;render();}}
      catch(error){if(active(ticket)){documentData=null;view.innerHTML=`<div class="navigation-empty" role="alert"><h2>No se pudieron consultar las métricas.</h2><p>${E(error.message)}</p><button class="button secondary" data-metrics-retry>Reintentar</button><button class="button quiet" data-metrics-clear-error>Restablecer filtros</button></div>`;q('[data-metrics-retry]').onclick=()=>load();q('[data-metrics-clear-error]').onclick=()=>{filters={period:'90'};remember();load();};}}
      finally{if(active(ticket))view.setAttribute('aria-busy','false');}
    }
    async function mount(target,{organizationId=null,readScope='global',actionsTarget=null}={}){
      reset();host=target;actionsHost=actionsTarget;fixedOrganization=organizationId;scope=readScope;const params=new URLSearchParams(location.hash.split('?')[1]||'');filters={};for(const key of ['organization_id','site_id','recipient_type','area','campaign_id','period','from','to'])if(params.has(key))filters[key]=params.get(key);
      if(fixedOrganization)filters.organization_id=fixedOrganization;
      view=document.createElement('div');view.className='operator-metrics';host.replaceChildren(view);
      themeObserver=new MutationObserver(()=>drawCharts());themeObserver.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
      await load();
    }
    return {mount,reset};
  }
  if(typeof module!=='undefined')module.exports={funnelSvg,percent,number,rankRiskColor};
  global.createOperatorMetrics=createOperatorMetrics;
})(typeof window==='undefined'?globalThis:window);
