/* Imported claims stay pending until a named administrator reviews the evidence. */
function createBrandCatalog({api,state,escapeHtml:E,current}){
  const $=s=>document.querySelector(s),labels={with_case:'Con caso real',no_case:'Sin caso real',pending:'Pendiente de aprobación'};
  let data,version,route,filters={q:'',origin:'',group:'',status:''},page=1;
  const openGroups = new Set();
  let catalogIsFiltered = false;
  const groupOf = brand => brand.group || brand.sector || 'Otros';
  const normalize = value => (value || '').normalize('NFKD').replace(/[\u0300-\u036f]/g,'')
    .toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
  const explain={with_case:'Caso documentado de email con aprobación humana vigente. Puede usarse si cumple la política de la marca.',no_case:'No hay un caso real aprobado. Se usa un patrón educativo genérico.',pending:'Hay evidencia propuesta que aún requiere revisión humana. Mientras tanto se usa el patrón genérico.'};
  const caseLabel=value=>({documented_case:'Caso documentado propuesto',generic_educational:'Patrón educativo genérico',general_alert:'Alerta general'})[value]||'Evidencia por revisar';
  const channelLabel=value=>({email:'Correo electrónico',sms:'SMS',whatsapp:'WhatsApp',web:'Sitio web',mixed:'Varios canales',unknown:'Canal sin confirmar'})[value]||value;
  const chip=status=>`<span class="bc-chip ${status}" title="${E(explain[status])}">${labels[status]}</span>`;
  const options=values=>values.map(v=>`<option value="${E(v)}">${E(v)}</option>`).join('');
  const date=value=>value?new Date(value).toLocaleString('es-AR'):'Sin decisión';
  function dialog(title,body){
    const d=document.createElement('dialog');d.className='bc-dialog';d.setAttribute('aria-label',title);d.innerHTML=`<form method="dialog" class="bc-dialog-head"><h2>${E(title)}</h2><button aria-label="Cerrar" class="button secondary">✕</button></form>${body}`;
    document.body.append(d);d.addEventListener('close',()=>d.remove());d.showModal();return d;
  }
  function showError(host,error){host.textContent=error.message||'No se pudo completar la operación.';host.focus();}
  async function render(r,v){
    if(state.user?.role!=='platform_admin')throw Error('Sección no disponible.');
    route=r;version=v;data=await api('/v1/operator/admin/brands');if(!current(v))return;
    const pending=r.subsection==='pending';
    $('#navigation-title').textContent=pending?'Pendientes de aprobación':'Catálogo de marcas';
    $('#navigation-description').textContent=pending?'Revisá la evidencia y registrá tu decisión. Solo administración de plataforma.':'Marcas, identidad visual y evidencia revisada para las simulaciones.';
    $('#navigation-back').href=pending?'#/administration/catalog':'#/administration';$('#navigation-back').textContent=pending?'← Catálogo de marcas':'← Administración';
    const host=$('#navigation-results');
    host.innerHTML=`<div class="bc-workspace">
      ${pending?'':`<div class="bc-banner"><div><strong>${data.totals.pending_human_review} pendientes de aprobación</strong><p>Las referencias nuevas esperan una decisión humana. Hasta entonces se usa el patrón genérico.</p></div><a class="button primary" href="#/administration/catalog/pending">Revisar pendientes →</a></div>`}
      ${pending?`<div class="bc-review-note"><strong>Tu decisión queda registrada</strong><p>Se guardan tu usuario, fecha y motivo. Solo se puede aprobar un caso documentado de email con fuente recuperada o verificada manualmente y revisión de la evidencia.</p></div>`:`<div class="bc-summary">${Object.entries(labels).map(([k,label])=>`<div><strong>${data.totals[k]}</strong><span>${label}</span></div>`).join('')}<div><strong>${data.totals.catalog}</strong><span>Marcas del catálogo</span></div></div>`}
      <div class="bc-toolbar"><label class="bc-search">Buscar marca<input type="search" data-bc-search placeholder="Nombre, alias o rubro…" autocomplete="off"></label>${pending?'':'<button class="button primary" data-bc-add>＋ Agregar marca</button>'}</div>
      <div class="bc-filters"><label>Origen<select data-bc-filter="origin"><option value="">Todos los orígenes</option>${options([...new Set(data.brands.map(b=>b.origin).filter(Boolean))].sort())}</select></label><label>Rubro<select data-bc-filter="group"><option value="">Todos los rubros</option>${options([...new Set(data.brands.map(groupOf))].sort((a,b)=>a.localeCompare(b,'es')))}</select></label><label>${pending?'Tipo de referencia':'Estado'}<select data-bc-filter="status"><option value="">${pending?'Todas las pendientes':'Todos los estados'}</option>${pending?'<option value="documented_case">Caso documentado propuesto</option><option value="generic_educational">Patrón genérico</option>':Object.entries(labels).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></label><button class="button secondary" data-bc-clear>Limpiar filtros</button></div>
      <p class="bc-result-count" role="status" aria-live="polite" data-bc-count></p><div data-bc-results></div><nav class="bc-pages" aria-label="Páginas del catálogo" data-bc-pages></nav>
      <details class="bc-help" ${pending?'':'open'}><summary>Qué significa cada estado</summary><div>${Object.entries(labels).map(([k,v])=>`<p><strong>${v}.</strong> ${explain[k]}</p>`).join('')}<p>Los patrones genéricos del dataset también esperan revisión de ingreso, pero no habilitan “Con caso real”. Una URL o un logo por sí solos no acreditan un incidente.</p></div></details></div>`;
    filters={q:'',origin:'',group:'',status:''};page=1;
    catalogIsFiltered = false;
    openGroups.clear();
    $('[data-bc-search]').oninput=e=>{filters.q=e.target.value;page=1;results();};
    document.querySelectorAll('[data-bc-filter]').forEach(el=>el.onchange=()=>{filters[el.dataset.bcFilter]=el.value;page=1;results();});
    $('[data-bc-clear]').onclick=()=>{filters={q:'',origin:'',group:'',status:''};page=1;$('[data-bc-search]').value='';document.querySelectorAll('[data-bc-filter]').forEach(s=>s.value='');results();};
    if(!pending)$('[data-bc-add]').onclick=add;
    results();
  }
  function results(){
    if(!current(version))return;
    const pending=route.subsection==='pending',byId=new Map(data.brands.map(b=>[b.id,b]));
    let items=pending?data.pending.map(s=>({...s,brand:byId.get(s.brand_id)||data.brands.find(b=>b.canonical_name===s.brand_name)})):data.brands;
    const query = normalize(filters.q);
    if (!pending && !catalogIsFiltered) {
      openGroups.clear();
      for (const section of document.querySelectorAll('[data-bc-group][open]')) {
        openGroups.add(section.dataset.bcGroup);
      }
    }
    catalogIsFiltered = Boolean(query || filters.group || filters.origin || filters.status);
    items = items.filter(item => {
      const brand = pending ? item.brand : item;
      return brand
        && [brand.canonical_name, ...(brand.aliases || []), brand.sector, groupOf(brand)]
          .some(value => normalize(value).includes(query))
        && (!filters.origin || brand.origin === filters.origin)
        && (!filters.group || groupOf(brand) === filters.group)
        && (!filters.status || (pending ? item.document.case_type : brand.status) === filters.status);
    });
    const pages=Math.max(1,Math.ceil(items.length/24));page=Math.min(page,pages);
    $('[data-bc-count]').textContent=`${items.length} ${pending?'referencias pendientes':'marcas'}${pending&&items.length?` · ${24*(page-1)+1}–${Math.min(page*24,items.length)} de ${items.length}`:''}`;
    const contents = pending
      ? `<div class="bc-pending-list">${items.slice((page-1)*24,page*24).map(pendingCard).join('')}</div>`
      : groupedCards(items, catalogIsFiltered);
    $('[data-bc-results]').innerHTML=items.length?contents:'<div class="bc-empty"><strong>No hay resultados con estos filtros</strong><p>Probá otro nombre o limpiá los filtros.</p></div>';
    const pagination = $('[data-bc-pages]');
    pagination.hidden = !pending;
    if (pending) {
      pagination.innerHTML=`<button class="button secondary" data-bc-prev ${page===1?'disabled':''}>← Anterior</button><span>Página ${page} de ${pages}</span><button class="button secondary" data-bc-next ${page===pages?'disabled':''}>Siguiente →</button>`;
      $('[data-bc-prev]').onclick=()=>{page--;results();};$('[data-bc-next]').onclick=()=>{page++;results();};
    }
    document.querySelectorAll('[data-bc-brand]').forEach(el=>el.onclick=()=>detail(data.brands.find(b=>b.id===el.dataset.bcBrand)));
    document.querySelectorAll('[data-bc-review]').forEach(el=>el.onclick=()=>review(data.pending.find(s=>s.id===el.dataset.bcReview)));
    document.querySelectorAll('.bc-logo img').forEach(img=>{const fallback=img.nextElementSibling;const loaded=()=>{img.hidden=false;fallback.hidden=true;};const failed=()=>{img.hidden=true;fallback.hidden=false;};img.onload=loaded;img.onerror=failed;if(img.complete)(img.naturalWidth?loaded:failed)();});
  }
  function groupedCards(items, filtered) {
    const totals = new Map();
    const groups = new Map();
    for (const brand of data.brands) {
      const group = groupOf(brand);
      totals.set(group, (totals.get(group) || 0) + 1);
    }
    for (const brand of items) {
      const group = groupOf(brand);
      if (!groups.has(group)) groups.set(group, []);
      groups.get(group).push(brand);
    }
    return [...groups.keys()].sort((a,b)=>a.localeCompare(b,'es')).map(group => {
      const brands = groups.get(group);
      const total = totals.get(group);
      const count = brands.length === total ? total : `${brands.length} de ${total}`;
      return `<details class="bc-group" data-bc-group="${E(group)}" ${filtered || openGroups.has(group) ? 'open' : ''}>
        <summary>${E(group)} · ${count} ${total === 1 ? 'marca' : 'marcas'}</summary>
        <div class="bc-grid">${brands.map(brandCard).join('')}</div>
      </details>`;
    }).join('');
  }
  function logo(b){const background=/^#[a-f0-9]{6}$/i.test(b.logo_background||'')?` data-ui-background="${b.logo_background}"`:'';return `<span class="bc-logo"${background}>${b.logo_url?`<img hidden src="${E(b.logo_url)}" alt="Logo de ${E(b.canonical_name)}" loading="eager" decoding="async" width="30" height="30"><span>${E(b.canonical_name.slice(0,2).toUpperCase())}</span>`:`<span title="Logo no disponible">${E(b.canonical_name.slice(0,2).toUpperCase())}</span>`}</span>`;}
  function brandCard(b){return `<button class="bc-brand" data-bc-brand="${E(b.id)}">${logo(b)}<span class="bc-brand-content"><strong>${E(b.canonical_name)}</strong><span class="bc-meta">${E(b.origin||'Sin origen')} · ${E(b.sector||'Sin sector')}</span>${chip(b.status)}</span><span class="bc-arrow" aria-hidden="true">↗</span></button>`;}
  function pendingCard(s){const doc=s.document,b=s.brand;return `<article class="bc-pending"><div class="bc-pending-main">${logo(b)}<div><h2>${E(b.canonical_name)}</h2><p>${E(doc.title)}</p><span class="bc-meta">${E(doc.country)} · ${E(channelLabel(doc.channel))} · ${doc.sources.length} fuentes propuestas</span></div></div><div class="bc-pending-action"><span class="bc-chip ${doc.case_type==='documented_case'?'pending':'no_case'}">${doc.case_type==='documented_case'?'Caso propuesto':'Patrón genérico'}</span><button class="button secondary" data-bc-review="${E(s.id)}">Revisar referencia →</button></div></article>`;}
  function sourceLinks(s){return (s.document.sources||[]).map((src,i)=>{const check=s.source_checks?.find(x=>x.source_index===i)?.metadata,url=src.url;const safe=/^https:\/\/[^\s<>"'\\]+$/.test(url||'');return `<li>${safe?`<a href="${E(url)}" target="_blank" rel="noopener noreferrer">${E(src.publisher||'Fuente')} ↗</a>`:E(src.publisher||'Fuente')}<p>${E(src.title||'')} · ${E(src.published_on||'Fecha no declarada')}</p><p>${s.manual_verification?'Verificación manual':check?.status==='retrieved'?'Publicación recuperada · contenido por revisar':'Sin recuperación verificada'}</p>${check?.source?`<details><summary>Comprobación de la publicación</summary><p>SHA-256 del contenido recuperado</p><code>${E(check.source.content_sha256)}</code></details>`:''}</li>`;}).join('')||'<li>Sin fuentes: no acredita un caso documentado.</li>';}
  function brandIdentity(brand) {
    const sources = [['Sitio institucional', brand.official_website], ['Fuente pública', brand.official_source], ['Fuente del logo', brand.visual_source]]
      .filter(([, url]) => /^https:\/\/[^\s<>"'\\]+$/.test(url || ''));
    if (!brand.local_context && !sources.length) return '';
    const links = sources.map(([label, url]) => `<li><a href="${E(url)}" target="_blank" rel="noopener noreferrer">${E(label)} ↗</a></li>`).join('');
    const context = brand.local_context ? `<p>${E(brand.local_context)}</p>` : '';
    return `<h3>Identidad institucional</h3>${context}${links ? `<ul class="bc-sources">${links}</ul>` : ''}`;
  }
  function detail(b){
    const d=dialog(b.canonical_name,`<div class="bc-dialog-body">${chip(b.status)}<p>${E(explain[b.status])}</p><p>${E(b.origin||'Sin origen')} · ${E(b.sector||'Sin sector')}</p>${brandIdentity(b)}<h3>Referencias ingresadas</h3>${b.submissions.map(s=>`<article class="bc-detail-reference"><strong>${E(s.document.title)}</strong><p>${E(s.document.summary)}</p><span class="bc-meta">${E(s.decision==='pending_human_review'?'Pendiente de revisión':s.decision==='approved'?'Aprobada':'Rechazada')} · ${E(caseLabel(s.document.case_type))}</span><ul class="bc-sources">${sourceLinks(s)}</ul>${s.manual_verification?'<p class="bc-chip">Verificación manual</p>':''}${s.reviewed_at?`<p>Decisión de ${E(s.reviewer_email||s.reviewed_by)} · ${E(date(s.reviewed_at))}</p><p>${E(s.notes)}</p>`:''}</article>`).join('')||'<p>No hay referencias importadas para esta marca.</p>'}<a class="button secondary" href="#/administration/catalog/pending" data-close>Ir a pendientes →</a></div>`);
    d.querySelector('[data-close]').onclick=()=>d.close();
  }
  function review(s){
    const doc=s.document,legacy=s.kind==='reference',checks=s.source_checks||[],verified=checks.filter(x=>x.metadata.status==='retrieved');
    const eligible=doc.case_type==='documented_case'&&doc.channel==='email',canApprove=eligible&&(legacy||verified.length>0);
    const available=legacy?[]:doc.sources||[];
    const proposed=(doc.features||[]).filter(feature=>feature.description);
    const find=(kinds,fallback='')=>proposed.find(feature=>kinds.includes(feature.kind))?.description||fallback;
    const core={scenario:find(['scenario','escenario'],doc.summary||''),technique:find(['technique','tecnica','urgencia'],proposed[0]?.description||''),warning:find(['warning','alerta','dominio'],proposed.at(-1)?.description||'')};
    const fields=`<details class="bc-proposed" data-proposed><summary>Rasgos propuestos</summary><fieldset disabled><legend class="sr-only">Revisión de los rasgos propuestos</legend>${[['scenario','Escenario observado'],['technique','Técnica observada'],['warning','Señal de alerta observada']].map(([key,label])=>`<label>${label}<textarea name="${key}" maxlength="800">${E(core[key])}</textarea></label>`).join('')}${proposed.filter(feature=>!['scenario','technique','warning'].includes(feature.kind)).map((feature,index)=>`<label>${E(feature.kind)}<textarea name="proposed_${index}" maxlength="800" data-feature-kind="${E(feature.kind)}">${E(feature.description)}</textarea></label>`).join('')}</fieldset></details>`;
    const d=dialog(`Revisar · ${s.brand_name}`,`<form class="bc-dialog-body" data-review-form><span class="bc-chip pending">Pendiente de aprobación</span><h3>${E(doc.title)}</h3><p>${E(doc.summary||'')}</p><p class="bc-meta">${E(doc.country)} · ${E(channelLabel(doc.channel))} · ${E(caseLabel(doc.case_type))}</p><ul class="bc-sources">${sourceLinks(s)}</ul>
      ${eligible?`${legacy?'':`<label>Fuente revisada<select name="source_index">${available.map((source,index)=>`<option value="${index}" ${index===verified[0]?.source_index?'selected':''}>${E(source.publisher||'Fuente')} · ${checks.find(c=>c.source_index===index)?.metadata.status==='retrieved'?'recuperada':'sin recuperación'}</option>`).join('')}</select></label>${available.length?`<button class="button secondary" type="button" data-recheck>Volver a comprobar la fuente</button><p class="bc-review-note">Si no se pudo recuperar, podés volver a comprobar esta URL o abrirla y registrar tu verificación manual. No se buscan fuentes nuevas.</p><label class="bc-confirm"><input type="checkbox" name="manual_verification">Verifiqué la fuente manualmente</label>`:'<p>Sin fuentes: no se puede aprobar como caso real.</p>'}`}<label class="bc-confirm"><input type="checkbox" name="confirmed">Revisé la publicación y confirmo que describe un caso real de email, su marca, país y rasgos.</label>`:`<p class="bc-review-note">${doc.case_type!=='documented_case'?'Es un patrón genérico: no se puede aprobar como caso real.':'Este canal no admite aprobación.'}</p>`}
      ${eligible?fields:''}<label>Motivo <span data-reason-help>(opcional)</span><textarea name="notes" maxlength="2000"></textarea></label><p class="bc-meta">Se registrará tu usuario ${E(state.user.email||'administrador')} y la fecha de la decisión.</p><p role="alert" tabindex="-1" class="bc-error" data-error></p><div class="bc-dialog-actions"><button type="button" class="button secondary" data-reject>Rechazar</button><button type="submit" class="button primary" disabled>Aprobar caso real</button></div></form>`);
    const form=d.querySelector('[data-review-form]'),key=crypto.randomUUID();let busy=false;
    const manual=()=>!!form.elements.manual_verification?.checked;
    const ready=()=>eligible&&(legacy||available.length>0&&(manual()?form.elements.notes.value.trim().length>=10:verified.some(c=>c.source_index===Number(form.elements.source_index.value))));
    function update(){form.elements.notes.required=manual();form.elements.notes.minLength=manual()?10:0;form.querySelector('[data-reason-help]').textContent=manual()?'(obligatorio · mínimo 10 caracteres)':'(opcional)';form.querySelector('[type=submit]').disabled=busy||!ready();}
    const proposals=form.querySelector('[data-proposed]');if(proposals)proposals.ontoggle=()=>{proposals.querySelector('fieldset').disabled=!proposals.open;};
    const editedProposals=()=>[...proposed.filter(feature=>['scenario','technique','warning'].includes(feature.kind)).map(feature=>({kind:feature.kind,description:form.elements[feature.kind]?.value||feature.description})),...Array.from(form.querySelectorAll('[data-feature-kind]'),input=>({kind:input.dataset.featureKind,description:input.value}))];
    form.oninput=update;update();
    form.querySelector('[data-recheck]')?.addEventListener('click',async()=>{
      if(busy)return;busy=true;update();const button=form.querySelector('[data-recheck]');button.disabled=true;
      try{const result=await api(`/v1/operator/admin/brand-submissions/${s.id}/sources/${Number(form.elements.source_index.value)}/recheck`,{method:'POST'});d.close();if(current(version)){await render(route,version);review(data.pending.find(row=>row.id===s.id));}}
      catch(error){showError(d.querySelector('[data-error]'),error);busy=false;button.disabled=false;update();}
    });
    async function decide(decision){
      if(busy||!form.reportValidity())return;
      if(decision==='approved'&&(!ready()||!form.elements.confirmed?.checked)){showError(d.querySelector('[data-error]'),Error('Confirmá que revisaste la evidencia.'));return;}
      const notes=form.elements.notes.value.trim();if(manual()&&notes.length<10){showError(d.querySelector('[data-error]'),Error('La verificación manual requiere un motivo de al menos 10 caracteres.'));return;}
      const payload=legacy?{reference_hash:s.item_hash,decision,notes,idempotency_key:key,expected_review_number:s.review_number||0,proposed_features:editedProposals()}:{item_hash:s.item_hash,decision,notes,idempotency_key:key,evidence_confirmed:!!form.elements.confirmed?.checked,source_index:Number(form.elements.source_index?.value||0),scenario:form.elements.scenario?.value||'',technique:form.elements.technique?.value||'',warning:form.elements.warning?.value||'',manual_verification:manual(),proposed_features:editedProposals()};
      busy=true;form.querySelectorAll('button').forEach(button=>button.disabled=true);
      try{await api(legacy?`/v1/operator/research/references/${s.id}/review`:`/v1/operator/admin/brand-submissions/${s.id}/review`,{method:'POST',body:JSON.stringify(payload)});d.close();if(current(version))await render(route,version);}
      catch(error){showError(d.querySelector('[data-error]'),error);busy=false;form.querySelector('[data-reject]').disabled=false;const retry=form.querySelector('[data-recheck]');if(retry)retry.disabled=false;update();}
    }
    form.onsubmit=e=>{e.preventDefault();decide('approved');};form.querySelector('[data-reject]').onclick=()=>decide('rejected');
  }
  function add(){
    const d=dialog('Agregar marca',`<form class="bc-dialog-body" data-add-form><p>La marca se agrega sin caso real. Cualquier evidencia futura requiere revisión humana.</p><label>Nombre de la marca<input name="name" required minlength="2" maxlength="240" autocomplete="off"></label><label>Origen<select name="origin"><option>Argentina</option><option>Mendoza</option><option>Internacional</option></select></label><label>Sector<input name="sector" required minlength="2" maxlength="160" list="bc-sector-options"><datalist id="bc-sector-options">${options([...new Set(data.brands.map(b=>b.sector).filter(Boolean))])}</datalist></label><p class="bc-meta">Podrás identificarla con sus iniciales hasta contar con un logo verificado.</p><p role="alert" tabindex="-1" data-error class="bc-error"></p><div class="bc-dialog-actions"><button class="button primary" type="submit">Agregar marca</button></div></form>`);
    const form=d.querySelector('form[data-add-form]');form.onsubmit=async e=>{e.preventDefault();const button=form.querySelector('button');button.disabled=true;try{await api('/v1/operator/admin/brands',{method:'POST',body:JSON.stringify(Object.fromEntries(new FormData(form)))});d.close();if(current(version))await render(route,version);}catch(error){showError(d.querySelector('[data-error]'),error);button.disabled=false;}};
  }
  return {render};
}
