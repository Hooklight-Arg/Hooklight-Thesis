/* B13.2 shared search, progressive hierarchy and explicit metadata commands. */
function readHooklightImage(file) {
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(reader.result);
    reader.onerror=()=>reject(new Error('No se pudo leer el logo.'));
    reader.readAsDataURL(file);
  });
}

function createHooklightSearch({api,context,filters,escapeHtml,lookup,groups,href,human,placeholder='Buscar en Hooklight…'}) {
  const E=escapeHtml, mounted=new Map();let epoch=0;
  const identity=()=>`${context().user?.email}:${context().user?.role}:${context().user?.organization_id}`;
  const parameters=query=>({scope:context().user?.role==='platform_admin'?'global':'organization',...filters(),search:query,limit:12});
  const search=lookup || (query=>api('/v1/operator/resources/search?'+new URLSearchParams(parameters(query))));
  const categories=groups || [['organization','Organizaciones'],['campaign','Campañas'],['email','Correos'],['revision','Versiones']];
  const resultHref=href || (row=>HooklightNavigation.href(row));
  const resultTitle=human || (row=>HooklightNavigation.human(row));
  function mount(host,{query='',onAll=null}={}) {
    if(!host)return;
    const id='search-'+host.id;
    host.innerHTML=`<form class="instant-search"><label class="sr-only" for="${E(id)}">Buscar</label><input id="${E(id)}" type="search" placeholder="${E(placeholder)}" maxlength="160" autocomplete="off" aria-controls="${E(id)}-results" aria-expanded="false"><div id="${E(id)}-results" class="instant-results" aria-live="polite" hidden></div></form>`;
    const form=host.querySelector('form'),input=host.querySelector('input'),results=host.querySelector('.instant-results');input.value=query;
    let timer=null,ticket=0;
    const run=async()=>{
      const current=++ticket,version=epoch,who=identity(),q=input.value.trim();
      if(!q){results.replaceChildren();results.hidden=true;input.setAttribute('aria-expanded','false');return;}
      results.hidden=false;input.setAttribute('aria-expanded','true');results.textContent='Buscando…';
      try{
        const value=await search(q);
        if(current!==ticket||version!==epoch||who!==identity()||!host.isConnected)return;
        results.innerHTML=categories.map(([kind,title])=>{const rows=value.items.filter(r=>r.kind===kind);return rows.length?`<section><h2>${title}</h2>${rows.map(r=>`<a href="${E(resultHref(r))}"><strong>${E(resultTitle(r))}</strong>${kind==='organization'?'':`<small>${E(r.organization_name)}${r.metadata?.campaign_name?' › '+E(r.metadata.campaign_name):''}</small>`}</a>`).join('')}</section>`:'';}).join('')||'<p>No encontramos resultados.</p>';
        if(!lookup){const all=document.createElement('a');all.className='search-all';all.href='#/search?q='+encodeURIComponent(q);all.textContent=`Ver todos los resultados para “${q}”`;results.append(all);}
      }catch(error){if(current===ticket&&version===epoch&&who===identity()&&error.name!=='AbortError')results.textContent='No se pudo buscar. Volvé a escribir para reintentar.';}
    };
    input.addEventListener('input',()=>{clearTimeout(timer);ticket++;results.replaceChildren();results.hidden=!input.value.trim();if(!results.hidden)results.textContent='Buscando…';timer=setTimeout(run,240);});
    input.addEventListener('keydown',e=>{const links=[...results.querySelectorAll('a')];if(e.key==='ArrowDown'&&links.length){e.preventDefault();links[0].focus();}if(e.key==='Escape'){ticket++;clearTimeout(timer);results.hidden=true;input.setAttribute('aria-expanded','false');}});
    results.addEventListener('keydown',e=>{const links=[...results.querySelectorAll('a')],at=links.indexOf(document.activeElement);if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();if(at===0&&e.key==='ArrowUp')input.focus();else links[Math.max(0,Math.min(links.length-1,at+(e.key==='ArrowDown'?1:-1)))]?.focus();}if(e.key==='Escape'){results.hidden=true;input.setAttribute('aria-expanded','false');input.focus();}});
    form.addEventListener('submit',e=>{e.preventDefault();const q=input.value.trim();if(q){if(onAll)onAll(q);else if(lookup)run();else location.hash='#/search?q='+encodeURIComponent(q);}});
    mounted.set(host,{input,close:()=>{clearTimeout(timer);ticket++;results.hidden=true;input.setAttribute('aria-expanded','false');}});
    if(query)run();return input;
  }
  return {mount,reset:()=>{epoch++;mounted.forEach(m=>m.close());mounted.clear();},close:()=>mounted.forEach(m=>m.close()),focus:host=>mounted.get(host)?.input.focus()};
}

function bindPasswordVisibility(input, button) {
  function setVisible(visible) {
    input.type=visible?'text':'password';
    const label=visible?'Ocultar contraseña':'Mostrar contraseña';
    button.setAttribute('aria-label',label);
    button.title=label;
    button.setAttribute('aria-pressed',String(visible));
    button.querySelector('[data-password-slash]').toggleAttribute('hidden',!visible);
  }
  button.addEventListener('click',()=>{
    const {selectionStart,selectionEnd}=input;
    setVisible(input.type==='password');
    input.focus();
    if(selectionStart!==null && selectionEnd!==null)input.setSelectionRange(selectionStart,selectionEnd);
  });
  return ()=>setVisible(false);
}

function createHooklightHierarchy({api,context,filters,escapeHtml}) {
  const E=escapeHtml;let epoch=0,owner='',nodes=new Map();
  const identity=()=>`${context().user?.email}:${context().user?.role}:${context().user?.role==='platform_admin'?'global':context().user?.organization_id}:${JSON.stringify(filters())}`;
  const key=r=>r.kind+':'+r.id;
  function reset(){epoch++;nodes.clear();owner='';}
  async function page(node,children,more=false) {
    if(node.loading)return;node.loading=true;const version=epoch,who=identity();
    children.textContent='Cargando…';
    const params={scope:context().user.role==='platform_admin'?'global':'organization',...filters(),limit:12,...node.params,...(more&&node.cursor?{cursor:node.cursor}:{})};
    try{const result=await api('/v1/operator/resources/'+node.collection+'?'+new URLSearchParams(params));if(version!==epoch||who!==identity())return;
      node.items=more?[...(node.items||[]),...result.items]:result.items;node.cursor=result.next_cursor;draw(node,children);
    }catch(error){if(version===epoch&&who===identity()&&error.name!=='AbortError'){children.innerHTML='<p>No se pudo cargar.</p><button type="button" class="text-button">Reintentar</button>';children.querySelector('button').onclick=()=>page(node,children,more);}}
    finally{node.loading=false;}
  }
  function draw(node,children){
    children.replaceChildren();
    if(node.resource?.kind==='campaign'){
      const tools=document.createElement('div');tools.className='tree-tools';
      const internal=['platform_admin','campaign_manager','approver'].includes(context().user.role);
      tools.innerHTML=(internal?`<a href="${E(HooklightNavigation.href(node.resource,'content'))}">Correos</a><a href="${E(HooklightNavigation.href(node.resource,'schedule'))}">Programación</a>`:'')+`<a href="${E(HooklightNavigation.href(node.resource,'monitoring'))}">Resultados</a>`;children.append(tools);
    }
    for(const r of node.items||[])children.append(row(r));
    if(!(node.items||[]).length){const p=document.createElement('p');p.className='tree-empty';p.textContent='Sin elementos.';children.append(p);}
    if(node.resource?.kind==='organization'&&['platform_admin','campaign_manager','approver'].includes(context().user.role)){
      const a=document.createElement('a');a.className='tree-secondary';a.href=HooklightNavigation.href(node.resource,'intakes');a.textContent='Solicitudes';children.append(a);
    }
    if(node.cursor){const button=document.createElement('button');button.className='text-button';button.type='button';button.textContent='Ver más';button.onclick=()=>page(node,children,true);children.append(button);}
  }
  function row(r){
    const wrapper=document.createElement('div');wrapper.className='tree-node';
    const expandable=r.kind==='organization'||r.kind==='campaign'&&['platform_admin','campaign_manager','approver'].includes(context().user.role);
    const node=nodes.get(key(r))||{resource:r,open:false,collection:r.kind==='organization'?'campaigns':'emails',params:r.kind==='organization'?{organization_id:r.id}:{campaign_id:r.id,organization_id:r.organization_id}};node.resource=r;nodes.set(key(r),node);
    const line=document.createElement('div');line.className='tree-line';
    const children=document.createElement('div');children.className='tree-children';children.id='tree-'+r.kind+'-'+r.id;children.hidden=!node.open;
    if(expandable){const toggle=document.createElement('button');toggle.type='button';toggle.className='tree-toggle';toggle.textContent=node.open?'▾':'▸';toggle.setAttribute('aria-label','Expandir '+HooklightNavigation.human(r));toggle.setAttribute('aria-expanded',String(node.open));toggle.setAttribute('aria-controls',children.id);toggle.onclick=()=>{node.open=!node.open;toggle.textContent=node.open?'▾':'▸';toggle.setAttribute('aria-expanded',String(node.open));children.hidden=!node.open;if(node.open){if(node.items)draw(node,children);else page(node,children);} };line.append(toggle);}
    const a=document.createElement('a');a.href=HooklightNavigation.href(r);a.textContent=HooklightNavigation.human(r);if(location.hash===a.getAttribute('href'))a.setAttribute('aria-current','page');line.append(a);wrapper.append(line,children);
    if(node.open&&node.items)draw(node,children);return wrapper;
  }
  function mount(host){
    const who=identity();if(who!==owner){reset();owner=who;}
    const root=nodes.get('root')||{open:false,collection:'organizations',params:{}};nodes.set('root',root);
    host.innerHTML='<div class="tree-line"><button class="tree-toggle" type="button" aria-label="Expandir Organizaciones" aria-controls="hierarchy-organizations">▸</button><a href="#/organizations">Organizaciones</a></div><div id="hierarchy-organizations" class="tree-children"></div>';
    const button=host.querySelector('button'),children=host.querySelector('.tree-children');children.hidden=!root.open;button.setAttribute('aria-expanded',String(root.open));button.textContent=root.open?'▾':'▸';
    button.onclick=()=>{root.open=!root.open;button.textContent=root.open?'▾':'▸';button.setAttribute('aria-expanded',String(root.open));children.hidden=!root.open;if(root.open){if(root.items)draw(root,children);else page(root,children);}};
    if(root.open&&root.items)draw(root,children);
  }
  return {mount,reset};
}

function createHooklightEditor({api,context,escapeHtml,onSaved}) {
  const E=escapeHtml,dialog=document.getElementById('resource-dialog');let epoch=0,pending=null,opener=null,busy=false,optionsPromise=null;
  const who=()=>`${context().user?.email}:${context().user?.organization_id}:${context().user?.role}`;
  const storageKey=()=>`hooklight_metadata_command:${context().user?.email}`;
  function close(){if(dialog.open)dialog.close();opener?.focus();}
  function reset(){epoch++;pending=null;busy=false;close();const form=dialog.querySelector('form');form.oninput=null;form.replaceChildren();}
  function open(type,resource=null) {
    reset();opener=document.activeElement;const identity=who(),version=epoch;
    const rename=type==='rename',kind=rename?resource.kind:type==='organization'?'organization':'email',profile=!rename&&kind==='organization';
    const title=rename?'Editar nombre':kind==='organization'?'Nueva organización':'Nuevo correo';
    const form=dialog.querySelector('form');dialog.classList.toggle('is-organization-create',profile);
    let catalog=null,logo=null,logoReading=false,logoError='',logoVersion=0,optionsError='';
    const current=()=>version===epoch&&identity===who()&&dialog.open;
    form.innerHTML=`<h2 id="resource-dialog-title">${title}</h2>${profile?'<p class="org-create-help">Solo LOCAL. En el servidor las empresas llegan por el formulario.</p><p class="org-create-help">Los campos con * son obligatorios.</p>':''}
      <label for="resource-name">${profile?'Nombre de la empresa u organización *':'Nombre'}</label><input id="resource-name" name="name" required maxlength="${profile?200:240}" autocomplete="organization" value="${E(rename?resource.name:'')}">
      ${!rename&&kind==='email'?'<label for="resource-scenario">Contexto del correo</label><textarea id="resource-scenario" name="scenario" required maxlength="1000" placeholder="Por ejemplo: acceso al portal institucional">'+E((resource?.metadata?.campaign_goal||'').slice(0,1000))+'</textarea>':''}
      ${profile?`<label for="resource-industry">Sector *</label><select id="resource-industry" name="industry" required disabled><option value="">Cargando sectores…</option></select>
        <div data-other-industry hidden><label for="resource-other-industry">Indicá el sector *</label><input id="resource-other-industry" name="industry_other" maxlength="120" autocomplete="off"></div>
        <label for="resource-country">País *</label><select id="resource-country" name="country" required disabled><option value="">Cargando países…</option></select>
        <label for="resource-province">Provincia, estado o región *</label><select id="resource-province" name="province" required disabled><option value="">Primero seleccioná un país</option></select>
        <label for="resource-department">Departamento *</label><select id="resource-department" name="department" required disabled><option value="">Primero seleccioná una provincia</option></select>
        <label for="resource-locality">Localidad *</label><input id="resource-locality" name="locality" required maxlength="120" autocomplete="off">
        <label for="resource-logo">Logo de la empresa (opcional)</label><div class="org-create-logo"><img data-org-logo-preview alt="Vista previa del logo" hidden><input id="resource-logo" name="logo" type="file" accept="image/png,image/jpeg,image/webp" aria-describedby="org-create-logo-help"><button type="button" class="text-button" data-clear-logo hidden>Quitar</button></div><p id="org-create-logo-help" class="org-create-help">PNG, JPG o WebP · Hasta 2 MB.</p>
        <button type="button" class="text-button" data-load-org-options hidden>Reintentar carga de opciones</button>`:''}
      <p class="message" data-editor-message role="status"></p><div class="toolbar">${profile?'<p id="org-create-completion" data-org-completion class="org-create-completion" role="status"></p>':''}<button class="button primary" type="submit" ${profile?'disabled aria-describedby="org-create-completion"':''}>${rename?'Guardar':kind==='organization'?'Crear organización':'Crear correo'}</button><button class="button quiet" data-editor-cancel type="button">Cancelar</button></div>`;
    const submit=form.querySelector('[type=submit]'),fields=form.elements;
    function setOptions(select,values,placeholder){select.replaceChildren(new Option(placeholder,''));values.forEach(value=>select.add(new Option(value,value)));}
    function industryChanged(){const other=fields.industry.value==='Otro';form.querySelector('[data-other-industry]').hidden=!other;fields.industry_other.required=other;fields.industry_other.setCustomValidity('');validateProfile();}
    function countryChanged(){setOptions(fields.province,Object.keys(catalog?.locations[fields.country.value]||{}),'Seleccioná una provincia');setOptions(fields.department,[],'Primero seleccioná una provincia');validateProfile();}
    function provinceChanged(){setOptions(fields.department,catalog?.locations[fields.country.value]?.[fields.province.value]||[],'Seleccioná un departamento');validateProfile();}
    function missingFields(){return [['name','nombre'],['industry','sector'],...(fields.industry.value==='Otro'?[['industry_other','rubro específico']]:[]),['country','país'],['province','provincia o región'],['department','departamento'],['locality','localidad']].filter(([key])=>!fields[key].value.trim()).map(([,label])=>label);}
    function validateProfile(){
      if(!profile)return;
      const locked=busy||Boolean(pending),loading=!catalog;
      fields.industry.disabled=locked||loading;fields.country.disabled=locked||loading;
      fields.province.disabled=locked||loading||!fields.country.value;fields.department.disabled=locked||loading||!fields.province.value;
      const missing=missingFields(),invalidName=/\p{C}/u.test(fields.name.value);
      let reason=optionsError||(!catalog?'Cargando opciones…':missing.length?'Falta completar: '+missing.join(', ')+'.':invalidName?'El nombre no puede incluir caracteres de control.':logoReading?'Esperá a que termine de cargar el logo.':logoError||'');
      submit.disabled=busy||(!pending&&Boolean(reason));submit.title=reason||'Crear organización';
      const notice=form.querySelector('[data-org-completion]');
      if(notice){notice.textContent=pending?'El resultado anterior está pendiente. Reintentá la misma creación.':reason||'Datos completos. Podés crear la organización.';notice.classList.toggle('is-complete',!reason&&!pending);}
    }
    function showLogo(){const img=form.querySelector('[data-org-logo-preview]');img.hidden=!logo;if(logo)img.src=logo;else img.removeAttribute('src');form.querySelector('[data-clear-logo]').hidden=!logo&&!logoError&&!logoReading;}
    async function loadOptions(){
      optionsError='';form.querySelector('[data-load-org-options]').hidden=true;validateProfile();
      try{
        optionsPromise ||= api('/v1/operator/organization-directory/form-options').catch(error=>{optionsPromise=null;throw error;});
        const choices=await optionsPromise;if(!current())return;catalog=choices;
        setOptions(fields.industry,catalog.sectors,'Seleccioná un sector');setOptions(fields.country,Object.keys(catalog.locations),'Seleccioná un país');
        if(pending){const stored=pending.payload;fields.industry.value=catalog.sectors.includes(stored.industry)?stored.industry:stored.industry?'Otro':'';fields.industry_other.value=stored.industry||'';industryChanged();fields.country.value=stored.country||'';countryChanged();fields.province.value=stored.province||'';provinceChanged();fields.department.value=stored.department||'';fields.locality.value=stored.locality||'';logo=stored.logo_data_url||null;showLogo();}
        validateProfile();
      }catch(error){if(!current()||error.name==='AbortError')return;optionsError='No se pudieron cargar los sectores y ubicaciones. Reintentá la carga.';form.querySelector('[data-load-org-options]').hidden=false;validateProfile();}
    }
    form.querySelector('[data-editor-cancel]').onclick=close;
    dialog.showModal();fields.name.focus();
    const path=rename?kind==='email'?`/v1/operator/campaigns/${encodeURIComponent(resource.campaign_id)}/emails/${encodeURIComponent(resource.id)}`:`/v1/operator/${kind==='organization'?'organizations':'campaigns'}/${encodeURIComponent(resource.id)}`:kind==='organization'?'/v1/operator/organizations':`/v1/operator/campaigns/${encodeURIComponent(resource.id)}/emails`;
    const fingerprint=`${identity}:${type}:${path}`;
    try{const stored=JSON.parse(sessionStorage.getItem(storageKey())||'null');if(stored?.fingerprint===fingerprint){pending=stored;fields.name.value=stored.payload.name;if(fields.scenario)fields.scenario.value=stored.payload.scenario;form.querySelector('[data-editor-message]').textContent='Reintentá la misma operación para confirmar su resultado.';form.querySelectorAll('input,textarea,select').forEach(node=>node.disabled=true);}}catch(_){}
    if(profile){
      form.oninput=()=>{fields.name.setCustomValidity('');fields.industry_other.setCustomValidity('');validateProfile();};
      fields.industry.onchange=industryChanged;fields.country.onchange=countryChanged;fields.province.onchange=provinceChanged;fields.department.onchange=validateProfile;
      form.querySelector('[data-load-org-options]').onclick=loadOptions;
      form.querySelector('[data-clear-logo]').onclick=()=>{logoVersion++;logo=null;logoReading=false;logoError='';fields.logo.value='';fields.logo.setCustomValidity('');showLogo();validateProfile();};
      fields.logo.onchange=async()=>{
        const file=fields.logo.files[0],ticket=++logoVersion;logo=null;logoReading=Boolean(file);logoError='';fields.logo.setCustomValidity('');showLogo();validateProfile();if(!file)return;
        try{
          if(!['image/png','image/jpeg','image/webp'].includes(file.type)||!file.size||file.size>2*1024*1024)throw new Error('Elegí un PNG, JPG o WebP de hasta 2 MB, o quitá el archivo.');
          const source=await readHooklightImage(file);
          const img=new Image();await new Promise((resolve,reject)=>{img.onload=resolve;img.onerror=()=>reject(new Error('El archivo no contiene una imagen válida.'));img.src=source;});
          if(img.naturalWidth>4096||img.naturalHeight>4096||img.naturalWidth*img.naturalHeight>4000000)throw new Error('El logo debe tener hasta 4 millones de píxeles y 4096 píxeles por lado.');
          if(!current()||ticket!==logoVersion)return;
          const scale=Math.min(1,128/img.naturalWidth,128/img.naturalHeight),canvas=document.createElement('canvas');canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height);logo=canvas.toDataURL('image/png');
        }catch(error){if(!current()||ticket!==logoVersion)return;logoError=error.message;fields.logo.setCustomValidity(logoError);}
        finally{if(current()&&ticket===logoVersion){logoReading=false;showLogo();validateProfile();}}
      };
      loadOptions();
    }
    form.onsubmit=async event=>{
      event.preventDefault();if(busy)return;if(profile){validateProfile();if(submit.disabled)return;}
      const name=fields.name.value.trim();fields.name.setCustomValidity(!name||/\p{C}/u.test(name)?'Escribí un nombre visible.':'');if(!pending&&!form.reportValidity())return;
      let payload={name,idempotency_key:crypto.randomUUID()};
      if(rename){if(kind==='email')payload.expected_version=resource.metadata.version;else payload.expected_name=resource.name;}
      else if(kind==='email')payload.scenario=fields.scenario.value.trim();
      else payload={...payload,industry:fields.industry.value==='Otro'?fields.industry_other.value.trim():fields.industry.value,country:fields.country.value,province:fields.province.value,department:fields.department.value,locality:fields.locality.value.trim(),...(logo?{logo_data_url:logo}:{})};
      pending ||= {fingerprint,path,method:rename?'PATCH':'POST',payload};sessionStorage.setItem(storageKey(),JSON.stringify(pending));busy=true;
      form.querySelectorAll('input,textarea,select,button').forEach(node=>node.disabled=true);const message=form.querySelector('[data-editor-message]');message.textContent='Guardando…';
      try{const result=await api(pending.path,{method:pending.method,body:JSON.stringify(pending.payload)});sessionStorage.removeItem(storageKey());if(version!==epoch||identity!==who())return;pending=null;close();await onSaved({kind,resource,result,rename});}
      catch(error){if(version!==epoch||identity!==who()||error.name==='AbortError')return;if(error.status&&error.status<500&&![408,429].includes(error.status)){pending=null;sessionStorage.removeItem(storageKey());}message.textContent=pending?'No se confirmó el resultado. Reintentá la misma operación.':error.message;}
      finally{if(version===epoch&&identity===who()){busy=false;form.querySelectorAll('button').forEach(node=>node.disabled=false);form.querySelectorAll('input,textarea,select').forEach(node=>node.disabled=Boolean(pending));validateProfile();}}
    };
  }
  dialog.addEventListener('cancel',event=>{if(busy)event.preventDefault();});
  return {open,reset};
}
