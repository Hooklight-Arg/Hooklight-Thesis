/* Shared directory controls for platform operators and Partner team. */
function createPeopleDirectory({host,roles,E,onChange}){
 host.innerHTML=`<div class="pa-directory-filters"><label>Buscar<input type="search" data-people-search placeholder="Nombre o correo"></label><label>Rol<select data-people-role><option value="">Todos</option>${Object.entries(roles).map(([key,role])=>`<option value="${E(key)}">${E(role.label)}</option>`).join('')}</select></label><label>Estado<select data-people-status><option value="">Todos</option><option value="active">Activo</option><option value="inactive">Inactivo</option></select></label><label>Alcance<select data-people-scope><option value="">Todos</option><option value="general">General</option><option value="restricted">Restringido</option></select></label></div>`;
 const field=key=>host.querySelector('[data-people-'+key+']');
 const normalize=v=>String(v||'').normalize('NFD').replace(/\p{M}/gu,'').toLocaleLowerCase('es');
 host.oninput=()=>onChange();
 return {rows(members){
   const query=normalize(field('search').value),role=field('role').value,status=field('status').value,scope=field('scope').value;
   return members.filter(member=>{
    const enabled=member.status?member.status==='active':member.is_active&&member.platform_operator_active;
    const restricted=member.scope_restricted??true;
    return normalize([member.display_name,member.email].join(' ')).includes(query)&&(!role||member.role===role)&&(!status||(status==='active')===enabled)&&(!scope||(scope==='restricted')===restricted);
   }).sort((a,b)=>normalize(a.display_name||a.email).localeCompare(normalize(b.display_name||b.email),'es')||a.id.localeCompare(b.id));
 }};
}
function paginatePeople(target){
 const rows=[...target.querySelectorAll('tbody tr')],controls=document.createElement('div');target.append(controls);
 function draw(page){rows.forEach((row,i)=>row.hidden=i<page*25||i>=(page+1)*25);controls.innerHTML=HooklightNavigation.pagination(page,25,rows.length);controls.querySelector('[data-page-previous]').onclick=()=>draw(page-1);controls.querySelector('[data-page-next]').onclick=()=>draw(page+1);}
 draw(0);
}
/* Administration uses the existing shell, session and cancellation boundary. */
function renderTeamDirectory({host,members,roles,E,onEdit,onToggle}){
 const writable=Boolean(onEdit);
 host.innerHTML=`<section class="pa-workspace"><div class="pa-card"><div class="pa-section-heading">
   <div><h2>Equipo</h2><p>Accesos a esta cartera.</p></div>
   <div data-people-controls></div>
   ${writable?'<button type="button" class="button primary" data-team-add>Agregar usuario</button>':''}</div>
   <div data-team-table></div></div><div class="pa-role-guide"><h3>Qué habilita cada rol</h3>
   ${Object.values(roles).map(role=>`<p><strong>${E(role.label)}</strong> · ${E(role.description)}</p>`).join('')}</div></section>`;
 const controls=createPeopleDirectory({host:host.querySelector('[data-people-controls]'),roles,E,onChange:draw});
 const target=host.querySelector('[data-team-table]');
 function draw(){
  const filtered=controls.rows(members);
  target.innerHTML=filtered.length?`<div class="pa-table"><table class="pa-team-table"><thead><tr><th>Persona</th><th>Rol</th><th>Estado</th>${writable?'<th>Acciones</th>':''}</tr></thead>
   <tbody>${filtered.map(member=>{
    const role=roles[member.role];
    const states={active:'Activo',invited:'Invitado',suspended:'Suspendido'};
    return `<tr><td><div class="pa-person"><span class="pa-avatar" aria-hidden="true">${E((member.display_name||member.email)[0].toUpperCase())}</span><div><strong class="pa-person-name">${E(member.display_name||member.email)}</strong><span class="pa-person-email">${E(member.email)}</span></div></div></td>
      <td><span class="pa-role" title="${E(role?.description)}">${E(role?.label)}</span></td><td><span class="pa-badge${member.status==='active'?'':' pa-inactive'}">${E(states[member.status])}</span></td>
      ${writable?`<td class="pa-row-actions"><button class="button quiet" type="button" data-team-edit="${E(member.id)}">Editar acceso</button>
      <button class="button quiet" type="button" data-team-toggle="${E(member.id)}" ${member.self?'disabled':''}>${member.status==='active'?'Desactivar':'Activar'}</button></td>`:''}</tr>`;
   }).join('')}</tbody></table></div>`:'<p class="pa-empty">Sin integrantes para esta búsqueda.</p>';
  paginatePeople(target);
 }

 host.querySelector('[data-team-add]')?.addEventListener('click',()=>onEdit());
 target.onclick=event=>{
  const edit=event.target.closest('[data-team-edit]'),toggle=event.target.closest('[data-team-toggle]');
  if(edit)onEdit?.(members.find(member=>member.id===edit.dataset.teamEdit));
  if(toggle&&!toggle.disabled)onToggle?.(members.find(member=>member.id===toggle.dataset.teamToggle));
 };
 draw();
}

function createPlatformAdministration({api,state,escapeHtml:E,current}){
 const personName=value=>String(value).split(/(\s+)/).map(part=>/\S/.test(part)?'<span>'+E(part)+'</span>':E(part)).join('');
 const personEmail=value=>{
  const at=value.lastIndexOf('@');
  return at<0?'<span>'+E(value)+'</span>':'<span>'+E(value.slice(0,at+1))+'</span><wbr><span>'+E(value.slice(at+1))+'</span>';
 };
 const badge=(text,on=true)=>`<span class="pa-badge${on?'':' pa-inactive'}">${E(text)}</span>`;
 const role=(key,roles)=>`<span class="pa-role" tabindex="0" title="${E(roles[key]?.description||'Acceso limitado al partner indicado en Ámbito.')}" aria-label="${E((roles[key]?.label||key)+'. '+(roles[key]?.description||'Acceso limitado al partner indicado en Ámbito.'))}">${E(roles[key]?.label||key)} <span aria-hidden="true">ⓘ</span></span>`;
 const note=copy=>copy?'<div class="pa-preview">MUESTRA LOCAL · Copia de PostgreSQL · Instalación pendiente de aprobación</div>':'';
 function feedback(host,message,error=false){const el=host.querySelector('[data-pa-feedback]');if(el){el.textContent=message;el.classList.toggle('pa-error',error);}}
 async function users(host,version){
  const data=await api('/v1/platform/users');if(!current(version))return;
  let group='operators',query='',controls;
  function draw(){
   if(!current(version))return;
   const active=data.operators.filter(u=>u.is_active&&u.platform_operator_active).length;
   host.innerHTML=`<section class="pa-workspace">${note(data.review_copy)}<div class="pa-intro"><div><span class="pa-eyebrow">ACCESOS PERSONALES</span><h2>Equipo Hooklight</h2><p>Cada persona tiene un puesto de plataforma y un alcance de clientes. Los cambios quedan en Auditoría.</p></div><a class="button quiet" href="#/administration/audit">Ver auditoría →</a></div>
    <div class="pa-stats"><div><strong>${active}</strong><span>Operadores activos</span></div><div><strong>${data.partners.length}</strong><span>Organizaciones partner</span></div><div><strong>4</strong><span>Puestos de plataforma</span></div></div>
    <div class="pa-toolbar"><div class="pa-tabs"><strong>Equipo Hooklight</strong><a href="#/administration/partners">Gobierno de Partners →</a></div>${group==='operators'?'<button class="button primary" data-pa-create>+ Crear operador</button>':''}</div>
    <div class="pa-card"><div class="pa-section-heading"><div><h3>${group==='operators'?'Equipo Hooklight':'Organizaciones partner y sus miembros'}</h3><p>${group==='operators'?'Cuentas individuales. Los cambios de acceso quedan registrados con tu identidad.':'Los roles partner se aplican únicamente a su organización. No conceden acceso a Administración.'}</p></div><div data-people-controls></div></div><div data-pa-list></div></div>
    ${group==='operators'?`<div class="pa-role-guide"><h3>Qué habilita cada puesto</h3><div>${Object.entries(data.roles).map(([k,r])=>`<p>${role(k,data.roles)}<span>${E(r.description)}</span></p>`).join('')}</div></div>`:''}<p class="pa-feedback" data-pa-feedback role="status" aria-live="polite"></p></section>`;
   host.querySelectorAll('[data-pa-group]').forEach(b=>b.onclick=()=>{group=b.dataset.paGroup;query='';draw();});
   controls=createPeopleDirectory({host:host.querySelector('[data-people-controls]'),roles:data.roles,E,onChange:list});
   host.querySelector('[data-pa-create]')?.addEventListener('click',()=>edit());
   list();
  }
  function list(){
   const needle=query.trim().toLocaleLowerCase('es');const match=u=>`${u.display_name||''} ${u.email||''}`.toLocaleLowerCase('es').includes(needle);
   const target=host.querySelector('[data-pa-list]');
   if(group==='operators'){
    const filtered=controls.rows(data.operators);
    target.innerHTML=filtered.length?`<div class="pa-table"><table class="pa-team-table"><thead><tr><th>Persona</th><th>Puesto</th><th>Alcance</th><th>Estado</th><th><span class="sr-only">Acciones</span></th></tr></thead><tbody>${filtered.map(u=>{
     const show=[u.role];const scopes=u.scopes;const enabled=u.is_active&&u.platform_operator_active;const self=u.id===data.current_user_id;
     return `<tr><td><div class="pa-person"><span class="pa-avatar" aria-hidden="true">${E((u.display_name||u.email).slice(0,1).toUpperCase())}</span><div><strong class="pa-person-name">${u.display_name?personName(u.display_name):personEmail(u.email)}${self?' <small>(vos)</small>':''}</strong><span class="pa-person-email">${personEmail(u.email)}</span></div></div></td><td>${show.map(k=>role(k,data.roles)).join(' ')}</td><td>${!u.scope_restricted?'<span class="pa-scope-general">Todos los clientes</span>':`<span class="pa-scope-restricted">Restringido</span><small class="pa-email">${E(scopes.map(m=>m.organization_name).join(', ')||'Sin datos · sin clientes asignados')}</small>`}</td><td>${badge(enabled?'Activo':'Inactivo',enabled)}</td><td class="pa-row-actions"><button class="button quiet" data-pa-edit="${E(u.id)}">Editar acceso</button>${enabled?`<button class="button quiet pa-danger" data-pa-deactivate="${E(u.id)}" ${self?'disabled title="No podés desactivar tu propia cuenta"':''}>Desactivar</button>`:`<button class="button quiet" data-pa-reactivate="${E(u.id)}" ${!u.is_active?'disabled title="Identidad desactivada en origen"':''}>Reactivar</button>`}<button class="button quiet pa-danger" data-pa-delete="${E(u.id)}" ${self?'disabled title="No podés eliminar tu propia cuenta"':''}>Eliminar</button></td></tr>`;
    }).join('')}</tbody></table></div>`:'<p class="pa-empty">Sin datos para esta búsqueda.</p>';
    paginatePeople(target);
    target.querySelectorAll('[data-pa-edit]').forEach(b=>b.onclick=()=>edit(data.operators.find(u=>u.id===b.dataset.paEdit)));
    target.querySelectorAll('[data-pa-deactivate]').forEach(b=>b.onclick=()=>deactivate(data.operators.find(u=>u.id===b.dataset.paDeactivate)));
    target.querySelectorAll('[data-pa-reactivate]').forEach(b=>b.onclick=()=>deactivate(data.operators.find(u=>u.id===b.dataset.paReactivate),true));
    target.querySelectorAll('[data-pa-delete]').forEach(b=>b.onclick=()=>remove(data.operators.find(u=>u.id===b.dataset.paDelete)));
   }else{
    const partners=data.partners.map(p=>({...p,members:p.members.filter(u=>match(u)||p.name.toLowerCase().includes(needle))})).filter(p=>p.members.length||!needle||p.name.toLowerCase().includes(needle));
    target.innerHTML=partners.length?partners.map(p=>`<section class="pa-partner"><h4>${E(p.name)} <span>${p.members.length} miembros</span></h4><div class="pa-table"><table><thead><tr><th>Miembro</th><th>Ámbito</th><th>Rol partner</th><th>Estado</th></tr></thead><tbody>${p.members.map(u=>`<tr><td><strong>${E(u.display_name||u.email)}</strong><small class="pa-email">${E(u.email)}</small></td><td>${E(p.name)}</td><td>${role(u.role,Object.fromEntries(Object.entries(data.partner_roles).map(([k,v])=>[k,{label:v,description:'Acceso limitado a '+p.name+'. '+(k==='partner_admin'?'Administra su equipo, clientes y productos.':k==='partner_manager'?'Gestiona clientes y productos; no administra el equipo.':'Consulta clientes y resultados; sin cambios.')}])) )}</td><td>${badge(({active:'Activo',invited:'Invitado',suspended:'Suspendido'})[u.status]||u.status,u.status==='active')}</td></tr>`).join('')||'<tr><td colspan="4">Este partner aún no tiene miembros.</td></tr>'}</tbody></table></div></section>`).join(''):'<p class="pa-empty">No hay organizaciones partner que coincidan.</p>';
   }
  }
  function dialog(title,body){
   const d=document.createElement('dialog');d.className='pa-dialog';d.setAttribute('aria-labelledby','pa-dialog-title');d.innerHTML=`<form><h2 id="pa-dialog-title">${E(title)}</h2>${body}<p class="pa-feedback" role="alert" data-pa-error></p><div class="pa-dialog-actions"><button class="button quiet" type="button" data-pa-cancel>Cancelar</button><button class="button primary" type="submit">Guardar cambios</button></div></form>`;host.append(d);d.querySelector('[data-pa-cancel]').onclick=()=>d.close();d.addEventListener('close',()=>d.remove(),{once:true});d.showModal();return d;
  }
  async function save(d,work){
   const button=d.querySelector('.pa-hold, [type=submit]');button.disabled=true;d.querySelector('[data-pa-error]').textContent='';
   try{await work();if(!current(version)){d.close();return;}const latest=await api('/v1/platform/users');if(!current(version)){d.close();return;}Object.assign(data,latest);d.close();draw();feedback(host,'Acceso actualizado. La operación quedó registrada en Auditoría.');}
   catch(e){if(current(version)){d.querySelector('[data-pa-error]').textContent=e.message;button.disabled=false;}}
  }
  function hold(d,user,method,body){
   const b=d.querySelector('[type=submit]'),form=d.querySelector('form');b.type='button';b.classList.add('pa-hold');b.textContent='Mantené presionado 2 segundos';
   const status=document.createElement('p');status.className='pa-hold-status';status.setAttribute('role','status');status.setAttribute('aria-live','polite');b.parentElement.before(status);
   let pressed=false,ticket=0,frame=0,busy=false;
   function cancel(){pressed=false;ticket++;cancelAnimationFrame(frame);b.style.setProperty('--hold','0%');if(!busy)status.textContent='';}
   async function begin(){
    if(pressed||busy||!form.reportValidity())return;let payload;
    try{payload=body();}catch(e){d.querySelector('[data-pa-error]').textContent=e.message;return;}
    pressed=true;const n=++ticket;status.textContent='Preparando confirmación…';
    try{
     const proof=await api('/v1/platform/users/'+user.id+'/prepare-access-change',{method:'POST',body:JSON.stringify(payload)});
     if(!pressed||ticket!==n||!d.open)return;const began=performance.now();status.textContent='Seguí presionando para confirmar';
     function tick(now){if(!pressed||ticket!==n||!d.open)return;const progress=Math.min(1,(now-began)/(proof.hold_seconds*1000));b.style.setProperty('--hold',(progress*100)+'%');
      if(progress<1){frame=requestAnimationFrame(tick);return;}busy=true;pressed=false;payload.confirmation_token=proof.confirmation_token;
      save(d,()=>api('/v1/platform/users/'+user.id,{method,body:JSON.stringify(payload)})).finally(()=>{busy=false;cancel();});
     }frame=requestAnimationFrame(tick);
    }catch(e){cancel();d.querySelector('[data-pa-error]').textContent=e.message;}
   }
   b.onpointerdown=e=>{if(e.button!==0)return;e.preventDefault();b.setPointerCapture(e.pointerId);begin();};b.onpointerup=b.onpointercancel=b.onlostpointercapture=cancel;
   b.onkeydown=e=>{if([' ','Enter'].includes(e.key)){e.preventDefault();if(!e.repeat)begin();}};b.onkeyup=e=>{if([' ','Enter'].includes(e.key)){e.preventDefault();cancel();}};
   b.onblur=cancel;d.addEventListener('close',cancel,{once:true});form.addEventListener('input',cancel);form.onsubmit=e=>e.preventDefault();
   document.addEventListener('visibilitychange',()=>{if(document.hidden)cancel();},{signal:(()=>{const a=new AbortController();d.addEventListener('close',()=>a.abort(),{once:true});return a.signal;})()});
  }
  function edit(user){
   const currentRole=user?.role||'analyst';
   const d=dialog(user?'Editar acceso de '+(user.display_name||user.email):'Crear operador',
    (user?'<p>'+E(user.email)+'</p>':'<label>Nombre y apellido<input name="display_name" required minlength="2" maxlength="120" autocomplete="name"></label><label>Correo individual<input name="email" type="email" required autocomplete="off"></label><label>Contraseña individual<input name="password" type="password" required minlength="8" maxlength="128" autocomplete="new-password"><small>Mínimo 8 caracteres, con letras y números. Usá una contraseña distinta por persona.</small></label>')+
    '<label>Puesto<select name="role">'+Object.entries(data.roles).map(([k,r])=>'<option value="'+k+'" '+(k===currentRole?'selected':'')+'>'+E(r.label)+'</option>').join('')+'</select></label><p class="pa-role-description"></p><div data-pa-scope-mode><label class="pa-check"><input type="checkbox" name="restricted" '+(user?.scope_restricted?'checked':'')+'>Restringir a clientes seleccionados</label><p class="pa-notice" data-pa-general>Todos los clientes. El puesto determina las acciones disponibles.</p></div><fieldset data-pa-scopes><legend>Clientes permitidos</legend>'+data.organizations.map(o=>'<label class="pa-check"><input type="checkbox" name="scope" value="'+E(o.id)+'" '+(user?.scopes.some(m=>m.organization_id===o.id)?'checked':'')+'>'+E(o.name)+'</label>').join('')+'</fieldset>'+ (user?'<div data-pa-usage><label class="pa-check"><input type="checkbox" role="switch" name="unlimited_product_usage" '+(user.unlimited_product_usage?'checked':'')+'>Uso ilimitado</label></div><p class="pa-notice" data-pa-admin-usage>Uso ilimitado por el puesto de Administrador.</p>':'')+'<p class="pa-notice">'+(user?'El cambio de puesto, alcance o estado revalida las sesiones. Se conserva el antes y el después en Auditoría.':'El alcance inicial es todos los clientes. Podés restringirlo antes de crear la cuenta.')+'</p>');
   const select=d.querySelector('[name=role]'),restricted=d.querySelector('[name=restricted]');
   function describe(){const admin=select.value==='platform_admin';d.querySelector('.pa-role-description').textContent=data.roles[select.value].description;d.querySelector('[data-pa-scope-mode]').hidden=admin;d.querySelector('[data-pa-scopes]').hidden=admin||!restricted.checked;d.querySelector('[data-pa-general]').hidden=restricted.checked;if(user){d.querySelector('[data-pa-usage]').hidden=admin;d.querySelector('[data-pa-admin-usage]').hidden=!admin;}}
   select.onchange=restricted.onchange=describe;describe();
   const body=()=>{const f=new FormData(d.querySelector('form'));const scoped=select.value!=='platform_admin'&&restricted.checked,orgs=scoped?f.getAll('scope'):[];if(scoped&&!orgs.length)throw Error('Elegí al menos un cliente para restringir el alcance.');return {role:f.get('role'),scope_restricted:scoped,organization_ids:orgs,...(user?{expected_version:user.version,unlimited_product_usage:select.value!=='platform_admin'&&f.has('unlimited_product_usage')}:{display_name:f.get('display_name'),email:f.get('email'),password:f.get('password')})};};
   if(user)hold(d,user,'PATCH',body);else d.querySelector('form').onsubmit=e=>{e.preventDefault();try{const payload=body();save(d,()=>api('/v1/platform/users',{method:'POST',body:JSON.stringify(payload)}));}catch(e){d.querySelector('[data-pa-error]').textContent=e.message;}};
  }
  function deactivate(user,active=false){
   const d=dialog((active?'Reactivar':'Suspender')+' acceso operador','<p><strong>'+E(user.display_name||user.email)+'</strong><br>'+E(user.email)+'</p><p>'+(active?'La persona volverá a acceder con su puesto y alcance.':'La persona dejará de acceder como operador. Las sesiones se revalidan en la próxima solicitud.')+'</p><p class="pa-notice">Su identidad, las membresías históricas y la auditoría se conservan.</p>');
   hold(d,user,'PATCH',()=>({expected_version:user.version,active}));
  }
  function remove(user){
   const confirmation='ELIMINAR '+user.email;
   const d=dialog('Revocar operador','<p><strong>'+E(user.display_name||user.email)+'</strong><br>'+E(user.email)+'</p><p>Se quitará del equipo y se revocará su acceso operador. Su identidad y sus operaciones se conservan en Auditoría.</p><p class="pa-notice">Si tiene un acceso partner independiente, ese acceso se conserva.</p><label>Motivo<textarea name="reason" required minlength="5" maxlength="500" rows="3"></textarea></label><label>Escribí <strong>'+E(confirmation)+'</strong><input name="confirmation" required autocomplete="off"></label>');
   hold(d,user,'DELETE',()=>{const f=new FormData(d.querySelector('form'));if(f.get('confirmation')!==confirmation)throw Error('La confirmación debe coincidir exactamente con el correo.');return {expected_version:user.version,confirmation:f.get('confirmation'),reason:f.get('reason')};});
  }
  draw();
 }
 async function audit(host,version){
  const areas={users:'Usuarios y roles',partners:'Partners',references:'Referencias',plans:'Planes y productos',configuration:'Configuración',operations:'Operaciones'};
  const timezone='America/Argentina/Buenos_Aires';
  const day=new Intl.DateTimeFormat('es-AR',{timeZone:timezone,day:'2-digit',month:'short',year:'numeric'});
  const clock=new Intl.DateTimeFormat('es-AR',{timeZone:timezone,hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
  const exact=new Intl.DateTimeFormat('es-AR',{timeZone:timezone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
  const relative=new Intl.RelativeTimeFormat('es-AR',{numeric:'auto'});
  const icon=(paths)=>'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+paths+'</svg>';
  const humanIcon=icon('<circle cx="12" cy="8" r="3"/><path d="M5 20v-2a7 7 0 0 1 14 0v2"/>');
  const autoIcon=icon('<rect x="4" y="7" width="16" height="13" rx="3"/><path d="M12 7V4m-4 9h.01m8 0h.01M9 17h6"/>');
  const updateIcon=icon('<path d="M20 7v5h-5M4 17v-5h5m10-2a7 7 0 0 0-12-3L4 10m16 4-3 3a7 7 0 0 1-12-3"/>');
  const options=(values)=>Object.entries(values).map(([key,value])=>'<option value="'+E(key)+'">'+E(value)+'</option>').join('');
  const chip=row=>'<span class="audit-chip" data-area="'+E(row.category)+'">'+E(row.area)+'</span>';
  const person=row=>row.actor_name||row.actor_email||(row.automatic?'Sistema':'Identidad histórica');
  const dateTime=value=>exact.format(new Date(value))+' · UTC−3';
  const counts=row=>row.organization_count>1?'Afectó a '+row.organization_count+' organizaciones · agrupado':(row.resource_count>1||row.mixed_details)?row.event_count+' registros del lote · agrupado':row.event_count>1?'Se repitió '+row.event_count+' veces · agrupado':'';
  let offset=0,request=0,searchTimer,lastUpdate=0,loaded=false,people=[],items=[],opener;
  host.innerHTML=`<section class="pa-workspace audit-workspace">
    <div data-pa-preview></div>
    <div class="audit-surface">
      <form class="audit-filters" aria-label="Filtros de auditoría">
        <label><span id="audit-label-category">Categoría</span><select name="category" aria-labelledby="audit-label-category"><option value="all">Todas</option>${options(areas)}</select></label>
        <label><span id="audit-label-role">Rol</span><select name="role" aria-labelledby="audit-label-role"><option value="">Todos</option></select></label>
        <label><span id="audit-label-person">Persona</span><select name="person" aria-labelledby="audit-label-person"><option value="">Todas</option></select></label>
        <label>Desde<input type="date" name="from"></label>
        <label>Hasta<input type="date" name="to"></label>
        <label class="audit-search">Buscar<input type="search" name="query" maxlength="160" placeholder="Acción o recurso" autocomplete="off"></label>
        <div class="audit-filter-footer">
          <label class="audit-check"><input type="checkbox" name="automatic"> Ver también procesos automáticos</label>
          <button class="button quiet" type="button" data-pa-clear>Limpiar filtros</button>
        </div>
      </form>
      <div class="audit-toolbar">
        <label><span id="audit-label-order">Orden</span><select data-pa-order aria-labelledby="audit-label-order"><option value="newest">Más nuevo primero</option><option value="oldest">Más viejo primero</option></select></label>
        <label><span id="audit-label-limit">Registros por página</span><select data-pa-limit aria-labelledby="audit-label-limit"><option>25</option><option>50</option><option>100</option></select></label>
        <div class="audit-refresh"><button class="button secondary" type="button" data-pa-refresh>${updateIcon} Actualizar</button><small data-pa-updated></small><small>Hora de Argentina · UTC−3</small></div>
      </div>
      <p class="pa-feedback" data-pa-feedback role="status"></p>
      <div data-pa-history aria-busy="true"></div>
      <div class="pa-pagination"><span data-pa-total role="status"></span><div><button class="button quiet" type="button" data-pa-prev disabled>← Anterior</button><button class="button quiet" type="button" data-pa-next disabled>Siguiente →</button></div></div>
    </div>
    <dialog class="audit-dialog" aria-labelledby="audit-detail-title"></dialog>
  </section>`;
  const root=host.querySelector('.audit-workspace'),get=selector=>root.querySelector(selector);
  const form=get('form'),{category,role,person:personFilter,from,to,query,automatic}=form.elements;
  const order=get('[data-pa-order]'),limit=get('[data-pa-limit]'),previous=get('[data-pa-prev]'),next=get('[data-pa-next]');
  const history=get('[data-pa-history]'),detail=get('dialog');
  const active=()=>current(version)&&root.isConnected;
  function filterPeople(selected=personFilter.value){
   const matching=people.filter(item=>!role.value||item.roles.includes(role.value));
   personFilter.innerHTML='<option value="">Todas</option>'+matching.map(item=>'<option value="'+E(item.id)+'">'+E(item.name||item.email||'Identidad histórica')+
     (item.email&&item.name!==item.email?' · '+E(item.email):'')+'</option>').join('');
   personFilter.value=matching.some(item=>item.id===selected)?selected:'';
  }
  function updateTime(){
   if(!lastUpdate)return;
   const seconds=Math.max(0,Math.floor((Date.now()-lastUpdate)/1000));
   get('[data-pa-updated]').textContent='Última actualización: '+(seconds<5?'recién':seconds<60?relative.format(-seconds,'second'):relative.format(-Math.floor(seconds/60),'minute'));
  }
  function renderRows(){
   if(!items.length){
    history.innerHTML='<p class="audit-empty">Sin registros para estos filtros. Podés limpiar los filtros o ampliar las fechas.</p>';
    return;
   }
   const rows=items.map((row,index)=>{
    const timestamp=new Date(order.value==='oldest'?row.earliest:row.latest),group=counts(row);
    const kind=row.actor_kind==='technical'?'Identidad técnica':row.automatic?'Proceso automático':row.actor_kind==='historical'?'Identidad histórica':'Persona';
    return `<tr data-index="${index}">
      <td><time datetime="${E(timestamp.toISOString())}"><strong>${E(day.format(timestamp))}</strong><small>${E(clock.format(timestamp))}</small></time></td>
      <td><div class="audit-actor"><span class="audit-avatar" data-kind="${row.automatic?'automatic':'person'}">${row.automatic?autoIcon:humanIcon}</span><div><strong>${E(person(row))}</strong><small>${E(row.role)} · ${E(kind)}</small></div></div></td>
      <td>${chip(row)}</td>
      <td><strong>${E(row.summary)}</strong>${group?'<small class="audit-group">'+E(group)+'</small>':''}</td>
      <td><button type="button" class="button quiet audit-detail-button">Ver detalle <span aria-hidden="true">›</span></button></td>
    </tr>`;
   }).join('');
   history.innerHTML='<table class="audit-table"><thead><tr><th scope="col">Fecha</th><th scope="col">Quién</th><th scope="col">Categoría</th><th scope="col">Acción</th><th scope="col"><span class="audit-visually-hidden">Detalle</span></th></tr></thead><tbody>'+rows+'</tbody></table>';
  }
  function openDetail(row,button){
   opener=button;
   const technical=[
     ['Hora exacta',dateTime(row.occurred_at)],['Quién',person(row)+(row.actor_email&&row.actor_email!==person(row)?' · '+row.actor_email:'')],
     ['Rol en ese momento',row.role],['Empresa (contexto)',row.company?(row.company+(row.organization_deleted?' · eliminada':'')):row.organization_id||'Sin empresa registrada'],
     ['Recurso afectado',row.resource+(row.resource_id?' · '+row.resource_id:'')],['ID de usuario',row.actor_user_id||'Sin usuario registrado'],
     ['ID del registro',row.id],
   ];
   if(row.event_count>1){
    technical[0]=['Desde / hasta',dateTime(row.earliest)+' → '+dateTime(row.latest)];
    technical[4]=['Tipo de recurso',row.resource];
    technical[6]=['ID del registro más reciente',row.id];
   }
   const changes=row.changes.length?`<dl class="audit-changes">${row.changes.map(change=>`<div><dt>${E(change.field)}</dt><dd><span class="audit-before">${E(change.before)}</span><span aria-hidden="true">→</span><span class="audit-after">${E(change.after)}</span></dd></div>`).join('')}</dl>`:
     '<p>'+(row.mixed_details?'Los valores difieren entre registros.':'El registro no incluye valores anteriores y posteriores.')+'</p>';
   const withoutCompany=row.event_count-row.affected.reduce((sum,item)=>sum+item.events,0);
   const group=row.event_count>1?`<section><h3>Desglose</h3><p>${E(counts(row))} · ${row.event_count} registros</p>${row.affected.length&&withoutCompany?'<p>'+withoutCompany+' sin empresa registrada</p>':''}${row.affected.length?'<ul class="audit-affected">'+row.affected.map(item=>'<li><strong>'+E(item.company||item.organization_id)+'</strong>'+(item.deleted?' · eliminada':'')+(item.plans.length?' · '+E(item.plans.join(', ')):'')+' <small>· '+item.events+(item.events===1?' registro':' registros')+'</small></li>').join('')+'</ul>':''}</section>`:'';
   detail.innerHTML=`<header><div>${chip(row)}<h2 id="audit-detail-title">${E(row.summary)}</h2></div><button type="button" class="button quiet audit-close" aria-label="Cerrar detalle" autofocus>×</button></header>
    <section><h3>Qué cambió</h3>${row.changes.length?'<div class="audit-change-legend"><span>Antes</span><span>Ahora</span></div>':''}${changes}</section>${group}
    <section><h3>Detalle técnico (para rastrear)</h3><p>Para investigar qué se tocó, quién lo hizo y cuándo.</p><dl class="audit-technical">${technical.map(([key,value])=>'<div><dt>'+E(key)+'</dt><dd>'+E(value)+'</dd></div>').join('')}</dl></section>`;
   detail.querySelector('button').onclick=()=>detail.close();
   if (row.resource_id && /^[0-9a-f-]{36}$/i.test(row.resource_id) && row.event_count===1 &&
       ['institutional_request_linked','institutional_renewal_approved'].includes(row.action)) {
    const receipt=document.createElement('button');receipt.type='button';receipt.className='button secondary';
    receipt.textContent='Descargar constancia PDF';
    const message=document.createElement('p');message.setAttribute('role','status');
    detail.append(receipt,message);
    receipt.onclick=async()=>{
      receipt.disabled=true;
      try {
        const response=await api('/v1/operator/requests/'+encodeURIComponent(row.resource_id)+'/receipt.pdf');
        const url=URL.createObjectURL(await response.blob());
        const anchor=document.createElement('a');anchor.href=url;anchor.download='hooklight-autorizacion.pdf';anchor.click();
        setTimeout(()=>URL.revokeObjectURL(url),1000);
      } catch(error) {message.textContent=error.message;}
      finally {receipt.disabled=false;}
    };
   }
   detail.showModal();
  }
  history.onclick=event=>{
   const row=event.target.closest('tr[data-index]');
   if(row)openDetail(items[Number(row.dataset.index)],row.querySelector('button'));
  };
  let outside=false;
  detail.onpointerdown=event=>{outside=event.target===detail;};
  detail.onclick=event=>{if(outside&&event.target===detail)detail.close();outside=false;};
  detail.onclose=()=>{
   if(opener?.isConnected)opener.focus();
   else if(opener) get('[data-pa-refresh]').focus();
   opener=null;
  };
  async function load({background=false}={}){
   if(!active())return;
   clearTimeout(searchTimer);
   searchTimer=undefined;
   const ticket=++request;
   const invalid=from.value&&to.value&&from.value>to.value;
   to.setCustomValidity(invalid?'La fecha inicial debe ser anterior o igual a la fecha final.':'');
   if(invalid){
    history.setAttribute('aria-busy','false');
    previous.disabled=next.disabled=true;
    feedback(root,to.validationMessage,true);
    return;
   }
   const pageSize=Number(limit.value);
   const params=new URLSearchParams({grouped:true,category:category.value,limit:pageSize,offset,order:order.value,include_automatic:automatic.checked});
   for(const [key,value] of Object.entries({role:role.value,user_id:personFilter.value,date_from:from.value,date_to:to.value,q:query.value.trim()})){
    if(value)params.set(key,value);
   }
   if(!background){
    feedback(root,'Cargando historial…');
    history.setAttribute('aria-busy','true');
    previous.disabled=next.disabled=true;
   }
   try{
    const data=await api('/v1/platform/audit?'+params);
    if(!active()||ticket!==request)return;
    if(offset>0&&offset>=data.total){offset=data.total?Math.floor((data.total-1)/pageSize)*pageSize:0;return load();}
    get('[data-pa-preview]').innerHTML=note(data.review_copy);
    const selectedRole=role.value;
    const roleOptions='<option value="">Todos</option>'+options(data.roles);
    if(!loaded||role.dataset.options!==roleOptions){role.innerHTML=roleOptions;role.dataset.options=roleOptions;role.value=selectedRole in data.roles?selectedRole:'';}
    people=data.users;
    if(!background||!loaded)filterPeople();
    if(!background||JSON.stringify(items)!==JSON.stringify(data.items)) {
     const focused=history.contains(document.activeElement)?items[Number(document.activeElement.closest('tr')?.dataset.index)]?.id:null;
     items=data.items;
     renderRows();
     if(focused){
      const index=items.findIndex(item=>item.id===focused);
      (history.querySelector('tr[data-index="'+index+'"] button')||get('[data-pa-refresh]')).focus();
     }
    }
    loaded=true;
    get('[data-pa-total]').textContent=data.total?(offset+1)+'–'+(offset+items.length)+' de '+data.total+' filas':'0 filas';
    previous.disabled=offset===0;
    next.disabled=!data.has_more;
    lastUpdate=Date.now();
    updateTime();
    feedback(root,'');
   }catch(error){
    if(active()&&ticket===request)feedback(root,error.message,true);
   }finally{
    if(active()&&ticket===request)history.setAttribute('aria-busy','false');
   }
  }
  const resetPage=()=>{offset=0;return load();};
  form.onsubmit=event=>{event.preventDefault();resetPage();};
  for(const field of [category,personFilter,from,to,automatic,order,limit])field.onchange=resetPage;
  role.onchange=()=>{filterPeople();resetPage();};
  query.oninput=()=>{
   clearTimeout(searchTimer);
   request++;
   previous.disabled=next.disabled=true;
   searchTimer=setTimeout(resetPage,280);
  };
  get('[data-pa-clear]').onclick=()=>{form.reset();filterPeople();resetPage();};
  get('[data-pa-refresh]').onclick=()=>load();
  previous.onclick=()=>{offset=Math.max(0,offset-Number(limit.value));load();};
  next.onclick=()=>{offset+=Number(limit.value);load();};
  const ticker=setInterval(()=>{
   if(!active()){clearInterval(ticker);clearTimeout(searchTimer);return;}
   updateTime();
   if((!lastUpdate||Date.now()-lastUpdate>=60000)&&!searchTimer&&history.getAttribute('aria-busy')!=='true'&&!to.validationMessage){
    if(Date.now()-lastAttempt>=60000){lastAttempt=Date.now();load({background:true});}
   }
  },1000);
  let lastAttempt=Date.now();
  await load();
 }
 return {users,audit};
}
