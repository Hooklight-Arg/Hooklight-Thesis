/* Administration owns one durable editor; the review environment uses synthetic data. */
async function mountConfiguration({host,api,E,current}){
 const endpoint='/v1/platform/configuration';let data=await api(endpoint);if(!current())return;
 let draft=structuredClone(data.policy),busy=false;
 const caps=data.capabilities;
 const row=(title,description,control)=>`<div class="cfg-row"><div class="cfg-copy"><h3>${title}</h3><p>${description}</p></div><div class="cfg-control">${control}</div></div>`;
 const select=(key,options)=>`<select name="${key}" aria-label="${E(({ai_provider:'Proveedor de IA',timezone:'Zona horaria',holidays_mode:'Regla de feriados'})[key]||key)}">${options.map(([v,t])=>`<option value="${v}" ${draft[key]===v?'selected':''}>${t}</option>`).join('')}</select>`;
 const segment=(key,options)=>`<div class="cfg-segment" role="group" aria-label="${E(key==='email_transport'?'Modo de envío':key==='analysis_ai'?'IA de refuerzo':'Notificaciones administrativas')}">${options.map(([v,t])=>`<button type="button" data-setting="${key}" data-value="${v}" aria-pressed="${String(draft[key])===String(v)}">${t}</button>`).join('')}</div>`;
 const number=(key,label,min,max)=>`<label>${label}<input type="number" name="${key}" value="${draft[key]}" min="${min}" max="${max}" required></label>`;
 const range=(a,b)=>`<div class="cfg-range"><input aria-label="${a==='allowed_start'?'Inicio permitido':'Inicio laboral'}" type="time" name="${a}" value="${draft[a]}" min="07:00" max="23:00" required><span>–</span><input aria-label="${b==='allowed_end'?'Fin permitido':'Fin laboral'}" type="time" name="${b}" value="${draft[b]}" min="07:00" max="23:00" required></div>`;
 host.innerHTML=`<div class="configuration-view">
  <div class="cfg-notice"><span aria-hidden="true">⚙</span><p><b>${caps.review_copy?'Muestra de revisión · datos sintéticos':'Configuración de la plataforma'}</b><br>${caps.review_copy?'Los cambios se guardan solo en PostgreSQL QA. No hay conexión a proveedores de correo.':'Los cambios se guardan en PostgreSQL y quedan en Auditoría.'} La búsqueda externa permanece bloqueada en LOCAL.</p><span class="cfg-badge">${caps.local?'LOCAL':'SERVIDOR'}</span></div>
  <nav class="cfg-jumps" aria-label="Secciones de configuración">${[['mail','Envío'],['schedule','Programación'],['providers','Proveedores'],['security','Seguridad'],['account','Mi cuenta']].map(([id,t])=>`<a href="#cfg-${id}" data-jump="cfg-${id}">${t}</a>`).join('')}</nav>
  <form class="cfg-form">
   <section class="cfg-card" id="cfg-mail"><div class="cfg-card-title"><span>01</span><h2>Envío de correos</h2></div>
    ${row('Modo de envío','Mailpit captura los mensajes. Mailgun entrega correos reales y exige preparación y confirmación.',segment('email_transport',[['mailpit','Mailpit (seguro)'],['mailgun','Mailgun (real)']]))}
    <div class="cfg-transport-note" data-transport-note></div>
    ${row('Dominio de envío','Dominio y verificación DNS administrados en el servidor. Solo lectura.',`<span class="cfg-badge">${E(caps.domain)}</span>`)}
    <details class="cfg-server"><summary>Requisitos del envío real · solo lectura</summary><p>Estos requisitos se preparan en el servidor. Elegir Mailgun no envía correos ni aprueba campañas.</p><ul>${Object.entries(caps.mailgun_checks).map(([k,v])=>`<li><span class="cfg-dot ${v?'ready':''}"></span>${E(({tracking_https:'Tracking público HTTPS',credencial_mailgun:'Credencial Mailgun',firma_webhooks:'Firma de webhooks',webhooks_preparados:'Webhooks preparados',envio_real_preparado:'Habilitación del transporte real',destinatarios_autorizados:'Destinatarios autorizados'})[k])}<b>${v?'Preparado':'Pendiente'}</b></li>`).join('')}</ul></details>
   </section>
   <section class="cfg-card" id="cfg-schedule"><div class="cfg-card-title"><span>02</span><h2>Reglas de programación</h2></div><p class="cfg-intro">Se aplican a agendas nuevas o reprogramadas y requieren su aprobación habitual. Las agendas aprobadas y los resultados existentes conservan su política.</p>
    ${row('Horario permitido','Límite seguro entre 07:00 y 23:00, hora de Argentina.',range('allowed_start','allowed_end'))}
    ${row('Franja laboral preferida','Dentro del horario permitido. Las campañas pueden elegir una franja propia válida.',range('work_start','work_end'))}
    ${row('Máximo por persona','Frecuencia por persona y semana calendario. Las casillas compartidas conservan su tratamiento específico.',`<div class="cfg-numbers">${number('daily_max','Por día',1,3)}${number('weekly_min','Mín. semanal',1,5)}${number('weekly_max','Máx. semanal',1,5)}</div>`)}
    ${row('Ventana de resultados','Horas de seguimiento después del último envío. Entre 24 y 168 horas.',`<div class="cfg-hours">${number('results_hours','Horas adicionales',24,168)}<span>hs</span></div>`)}
    ${row('Zona horaria','Argentina · UTC−3. Se guarda con la nueva agenda.',select('timezone',[['America/Argentina/Buenos_Aires','Argentina · Buenos Aires'],['America/Argentina/Cordoba','Argentina · Córdoba'],['America/Argentina/Mendoza','Argentina · Mendoza']]))}
    ${row('Feriados 2026–2028','Calendario base del sistema. Podés reforzar el bloqueo y agregar días sin envío.',select('holidays_mode',[['brand','Respetar política por marca'],['all','Bloquear para todas las marcas']]))}
    <details class="cfg-calendar"><summary>Ver calendario y gestionar días adicionales <span data-extra-count></span></summary><p>Los feriados base se conservan. Los días adicionales bloquean todas las marcas.</p><div class="cfg-add-day"><label>Fecha<input type="date" data-day min="2026-01-01" max="2028-12-31"></label><label>Motivo<input data-day-name maxlength="120" placeholder="Ej. cierre institucional"></label><button class="button secondary" type="button" data-add-day>Agregar día</button></div><div data-extra-days></div><label class="cfg-year">Año<select data-year><option>2026</option><option>2027</option><option>2028</option></select></label><div class="cfg-holiday-list" data-holidays></div></details>
   </section>
   <section class="cfg-card" id="cfg-providers"><div class="cfg-card-title"><span>03</span><h2>Proveedores y motor de análisis</h2></div>
    ${row('Proveedor de IA',`Groq genera contenido. Las claves y el modelo pertenecen al servidor. ${caps.groq_configured?'Credencial preparada.':caps.review_copy?'Esta muestra no tiene credenciales reales.':'Credencial pendiente en el servidor.'}`,select('ai_provider',[['none','Ninguno'],['groq','Groq']]))}
    ${row('IA de refuerzo en el análisis (Guard/Verify)','Segunda opinión sobre señales técnicas, sin enviar el texto ni las direcciones del correo. Conserva las reglas y nunca reduce su riesgo.',segment('analysis_ai',[[false,'Desactivada'],[true,'Activada']]))}
    ${row('Investigación · búsqueda externa',caps.local?'Bloqueada por el entorno LOCAL. Brave solo está disponible en servidor.':'Brave requiere una credencial preparada en el servidor.',caps.local?'<span class="cfg-badge">Bloqueada (LOCAL) · solo lectura</span>':select('search_provider',[['none','Desactivada'],['brave','Brave']]))}
    ${row('Notificaciones administrativas','Avisos por email a los administradores. Mantienen las restricciones del transporte y la lista blanca.',segment('admin_notifications',[[true,'Activadas'],[false,'Desactivadas']]))}
   </section>
   <section class="cfg-card" id="cfg-security"><div class="cfg-card-title"><span>04</span><h2>Seguridad del envío real</h2></div>
    ${row('Destinatarios autorizados','La misma lista que usaban las Pruebas de envío, centralizada acá. Autorizar una dirección no envía correo.',`<button class="button secondary" type="button" data-allowlist>Gestionar lista <span data-list-count></span></button>`)}
   </section>
   <section class="cfg-card" id="cfg-account"><div class="cfg-card-title"><span>05</span><h2>Mi cuenta</h2></div>
    ${row('Cambiar contraseña',data.account.password_editable?'Requiere tu contraseña actual. Al confirmar se cierran las sesiones anteriores.':'La contraseña se gestiona en el proveedor de identidad del servidor.',`<button class="button secondary" type="button" data-password ${data.account.password_editable?'':'disabled'}>Cambiar contraseña</button>`)}
    ${row('Nombre y correo','Identidad de tu sesión. Solo lectura.',`<div class="cfg-account"><b>${E(data.account.name)}</b><span>${E(data.account.email)}</span></div>`)}
   </section>
   <div class="cfg-savebar"><div><b data-dirty>Sin cambios pendientes</b><p role="status" aria-live="polite" data-status>Versión ${data.version} · PostgreSQL</p></div><div><button class="button secondary" type="button" data-reset disabled>Descartar</button><button class="button primary" type="submit" data-save disabled>Guardar cambios</button></div></div>
  </form></div>`;
 const q=s=>host.querySelector(s),form=q('form'),status=q('[data-status]');
 const dirty=()=>JSON.stringify(draft)!==JSON.stringify(data.policy);
 function update(){
  host.querySelectorAll('[data-setting]').forEach(b=>b.setAttribute('aria-pressed',String(String(draft[b.dataset.setting])===b.dataset.value)));
  q('[data-dirty]').textContent=dirty()?'Cambios sin guardar':'Sin cambios pendientes';q('[data-save]').disabled=busy||!dirty();q('[data-reset]').disabled=busy||!dirty();
  q('[data-transport-note]').textContent=draft.email_transport==='mailpit'?'Modo seguro: los correos quedan en Mailpit.':caps.mailgun_ready?'Envío real preparado. Guardar requerirá confirmación explícita.':'Mailgun seleccionado, sin activar. Faltan requisitos del servidor; el guardado será rechazado.';
  q('[data-transport-note]').classList.toggle('real',draft.email_transport==='mailgun');
 }
 function showError(e){status.textContent=typeof e.message==='string'?e.message:'No se pudo guardar. Revisá la configuración.';status.classList.add('cfg-error');}
 function modal(title,body){const d=document.createElement('dialog');d.className='cfg-dialog';d.setAttribute('aria-label',title);d.innerHTML=`<div class="cfg-dialog-heading"><h2>${title}</h2><button type="button" class="button secondary" aria-label="Cerrar">×</button></div>${body}`;document.body.append(d);d.querySelector('[aria-label=Cerrar]').onclick=()=>d.close();d.onclose=()=>d.remove();d.showModal();return d;}
 function calendar(){
  q('[data-extra-count]').textContent=`· ${Object.keys(draft.holiday_extras).length} adicionales`;
  q('[data-extra-days]').innerHTML=Object.entries(draft.holiday_extras).sort().map(([day,name])=>`<div class="cfg-extra"><span>${E(day)} · ${E(name)}</span><button class="button quiet" type="button" data-remove-day="${day}">Quitar</button></div>`).join('');
  q('[data-holidays]').innerHTML=Object.entries(data.holidays.days).filter(([d])=>d.startsWith(q('[data-year]').value)).map(([d,h])=>`<div><time>${E(d.slice(8,10)+'/'+d.slice(5,7))}</time><span>${E(h.name)}</span><small>${h.kind==='bank'?'Bancario':'Nacional'}</small></div>`).join('');
 }
 host.querySelectorAll('[data-jump]').forEach(a=>a.onclick=e=>{e.preventDefault();q('#'+a.dataset.jump).scrollIntoView({behavior:'smooth',block:'start'});});
 form.oninput=e=>{const key=e.target.name;if(!key)return;draft[key]=e.target.type==='number'?Number(e.target.value):e.target.value;update();};
 form.onchange=e=>{if(e.target.name==='ai_provider'&&draft.ai_provider==='none'){draft.analysis_ai=false;update();}};
 host.querySelectorAll('[data-setting]').forEach(b=>b.onclick=()=>{draft[b.dataset.setting]=['true','false'].includes(b.dataset.value)?b.dataset.value==='true':b.dataset.value;update();});
 q('[data-add-day]').onclick=()=>{const day=q('[data-day]').value,name=q('[data-day-name]').value.trim();if(!day||day<'2026-01-01'||day>'2028-12-31'||name.length<2){showError(Error('Elegí fecha 2026–2028 y motivo de al menos 2 caracteres.'));return;}draft.holiday_extras[day]=name;q('[data-day]').value='';q('[data-day-name]').value='';calendar();update();};
 q('[data-extra-days]').onclick=e=>{const b=e.target.closest('[data-remove-day]');if(b){delete draft.holiday_extras[b.dataset.removeDay];calendar();update();}};
 q('[data-year]').onchange=calendar;
 q('[data-reset]').onclick=()=>mountConfiguration({host,api,E,current});
 async function persist(confirmation=''){
  if(busy)return;busy=true;update();status.classList.remove('cfg-error');status.textContent='Guardando…';
  try{await api(endpoint,{method:'PUT',body:JSON.stringify({expected_version:data.version,policy:draft,confirmation})});if(!current())return;data=await api(endpoint);draft=structuredClone(data.policy);status.textContent=`Guardado · versión ${data.version} · PostgreSQL`;}
  catch(e){if(current())showError(e);}finally{busy=false;if(current())update();}
 }
 form.onsubmit=e=>{e.preventDefault();if(draft.email_transport==='mailgun'&&data.policy.email_transport!=='mailgun'){
   const d=modal('Activar envío real',`<p>Mailgun entrega correos a destinatarios reales autorizados. Las campañas conservan su aprobación y activación independientes.</p>${!caps.mailgun_ready?'<p class="cfg-error">Hay requisitos de servidor pendientes. No se podrá activar.</p>':''}<form><label>Escribí ACTIVAR MAILGUN REAL<input name="confirmation" autocomplete="off" required></label><button class="button primary" type="submit">Confirmar y guardar</button><p role="status"></p></form>`);
   d.querySelector('form').onsubmit=async e=>{e.preventDefault();if(d.querySelector('input').value!=='ACTIVAR MAILGUN REAL'){d.querySelector('[role=status]').textContent='La confirmación no coincide.';return;}d.close();await persist('ACTIVAR MAILGUN REAL');};
  }else persist();};
 async function count(){try{const r=await api('/v1/operator/local/authorized-tests?limit=1');if(current())q('[data-list-count]').textContent=`(${r.total})`;}catch(e){if(current())showError(e);}}
 q('[data-allowlist]').onclick=async()=>{
  const d=modal('Destinatarios autorizados','<p>Lista central de permisos para pruebas LOCAL. Los cambios se guardan al confirmar cada autorización.</p><div data-registry></div>');
  const ask=options=>new Promise(resolve=>{const a=modal(options.title,`<form><label>${E(options.label)}<textarea required minlength="1" maxlength="1000"></textarea></label><button class="button primary">${E(options.confirmLabel)}</button></form>`);let value=null;a.querySelector('form').onsubmit=e=>{e.preventDefault();value=a.querySelector('textarea').value;a.close();};a.onclose=()=>{a.remove();resolve(value);};});
  const registry=createLocalAuthorizedTests({api,escapeHtml:E,ask});d.onclose=()=>{registry.reset();d.remove();count();};
  try{await registry.render(d.querySelector('[data-registry]'));}catch(e){d.querySelector('[data-registry]').textContent=e.message;}
 };
 q('[data-password]').onclick=()=>{
  const d=modal('Cambiar contraseña',`<p>Usá al menos 8 caracteres, con letras y números. Vas a iniciar sesión otra vez después del cambio.</p><form class="cfg-password">${[['current_password','Contraseña actual','current-password'],['new_password','Nueva contraseña','new-password'],['confirmation','Repetir nueva contraseña','new-password']].map(([k,l,a])=>`<label>${l}<input type="password" name="${k}" autocomplete="${a}" required minlength="${k==='current_password'?1:8}" maxlength="128"></label>`).join('')}<p role="status" aria-live="polite"></p><button class="button primary">Cambiar contraseña</button></form>`);
  const f=d.querySelector('form');f.onsubmit=async e=>{e.preventDefault();const button=f.querySelector('button');button.disabled=true;try{await api(endpoint+'/password',{method:'POST',body:JSON.stringify(Object.fromEntries(new FormData(f)))});f.reset();d.close();document.querySelector('#logout-button').click();}catch(e){f.querySelector('[role=status]').textContent=e.message;}finally{button.disabled=false;}};
 };
 const before=e=>{if(current()&&dirty()){e.preventDefault();e.returnValue='';}};window.addEventListener('beforeunload',before);
 const cleanup=new MutationObserver(()=>{if(!host.contains(form)){window.removeEventListener('beforeunload',before);cleanup.disconnect();}});cleanup.observe(host,{childList:true});
 calendar();update();await count();
}
