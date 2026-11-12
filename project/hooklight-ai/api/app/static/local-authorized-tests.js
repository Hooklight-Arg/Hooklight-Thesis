/* LOCAL permission is separate from all campaign approvals and sending actions. */
function createLocalAuthorizedTests({api,escapeHtml,ask}) {
  const E=escapeHtml;let epoch=0;
  function reset(){epoch++;}
  async function render(host,offset=0){
    const ticket=++epoch,result=await api('/v1/operator/local/authorized-tests?limit=30&offset='+offset);
    if(ticket!==epoch||!host.isConnected)return;
    host.innerHTML=`<article class="detail-panel authorized-tests"><form data-authorize><h2>Agregar o reactivar un correo</h2><label for="local-test-email">Correo autorizado<input id="local-test-email" type="email" required maxlength="254" autocomplete="off"></label><label for="local-test-notes">Motivo o constancia de autorización<textarea id="local-test-notes" required maxlength="1000" rows="3"></textarea></label><label class="recipient-choice"><input type="checkbox" required>Confirmo que tengo autorización del titular para pruebas LOCAL</label><button class="button primary" type="submit">Autorizar correo</button><small class="control-help">Autorizar una dirección no envía correo.</small></form><p data-message role="status" aria-live="polite"></p><h2>Correos registrados</h2><p class="results-count" role="status">${E(result.total)} resultados</p><div class="resource-grid authorized-addresses">${result.items.map(r=>`<div class="resource-row"><div class="row-name"><h3>${E(r.email)}</h3><p>${E(new Date(r.updated_at).toLocaleString('es-AR'))}</p></div><span class="state-chip ${r.active?'success':'neutral'}">${r.active?'Autorizado':'Desactivado'}</span><div class="authorization-action"><button class="button secondary" type="button" data-email="${E(r.email)}" data-version="${r.version}" data-active="${r.active}">${r.active?'Desactivar':'Reactivar'}</button><small>${r.active?'Bloquea nuevas admisiones; conserva el historial.':'Habilita nuevas admisiones sin enviar correo.'}</small></div></div>`).join('')||'<div class="navigation-empty"><h3>Todavía no hay correos autorizados.</h3><p>Agregá una dirección con permiso de su titular.</p></div>'}</div><div class="toolbar"><button class="button quiet" data-previous ${offset?'':'disabled'}>Anterior</button><button class="button quiet" data-next ${result.has_more?'':'disabled'}>Más correos</button></div><details><summary>Historial de autorizaciones · últimos 50 cambios</summary><div class="resource-grid">${result.history.map(r=>`<div class="resource-row authorization-history"><div class="row-name"><h3>${E(r.email)}</h3><p>${E(r.notes)}</p><small>${E(new Date(r.created_at).toLocaleString('es-AR'))} · ${E(r.actor_display_name||r.actor_email||'Operador')}</small></div><span class="state-chip ${r.active?'success':'neutral'}">${r.active?'Autorizado':'Desactivado'}</span></div>`).join('')||'<div class="navigation-empty"><h3>No hay cambios de autorización registrados.</h3></div>'}</div></details><a class="button secondary" href="/intake/" target="_blank" rel="noopener">Abrir formulario de prueba LOCAL →</a></article>`;
    const message=host.querySelector('[data-message]');
    async function save(body,button){
      const key='hooklight_local_authorization:'+body.email;
      let pending;try{pending=JSON.parse(sessionStorage.getItem(key)||'null');}catch(_){}
      pending ||= {...body,idempotency_key:crypto.randomUUID()};sessionStorage.setItem(key,JSON.stringify(pending));
      button.disabled=true;message.textContent='Registrando autorización…';
      try{
        await api('/v1/operator/local/authorized-tests',{method:'PUT',body:JSON.stringify(pending)});
        sessionStorage.removeItem(key);if(ticket!==epoch)return;
        await render(host,offset);
        host.querySelector('[data-message]').textContent=pending.active?'Correo autorizado. No se envió correo.':'Autorización desactivada. Se conservó el historial.';
      }catch(error){if(ticket!==epoch||error.name==='AbortError')return;if(error.status&&error.status<500)sessionStorage.removeItem(key);message.textContent=error.message;}
      finally{if(ticket===epoch)button.disabled=false;}
    }
    host.querySelector('[data-authorize]').onsubmit=async e=>{
      e.preventDefault();const email=host.querySelector('#local-test-email').value.trim().toLowerCase(),notes=host.querySelector('#local-test-notes').value.trim();
      // The lookup is private to this administrator, and handles addresses outside this page.
      try{let known=result.items.find(r=>r.email===email);if(!known){let start=0;while(start<result.total){const page=await api('/v1/operator/local/authorized-tests?limit=100&offset='+start);if(ticket!==epoch)return;known=page.items.find(r=>r.email===email);if(known||!page.has_more)break;start+=100;}}
        await save({email,notes,active:true,expected_version:known?.version||0},e.target.querySelector('button'));
      }catch(error){if(ticket===epoch)message.textContent=error.message;}
    };
    host.querySelectorAll('[data-email]').forEach(button=>button.onclick=async()=>{
      const active=button.dataset.active!=='true',notes=await ask({title:active?'Reactivar autorización LOCAL':'Desactivar autorización LOCAL',label:'Motivo (los envíos ya admitidos conservan su historial)',required:true,confirmLabel:active?'Reactivar':'Desactivar'});
      if(notes===null||ticket!==epoch)return;
      await save({email:button.dataset.email,active,notes:notes.trim(),expected_version:Number(button.dataset.version)},button);
    });
    host.querySelector('[data-next]').onclick=()=>render(host,offset+30).catch(e=>message.textContent=e.message);
    host.querySelector('[data-previous]').onclick=()=>render(host,Math.max(0,offset-30)).catch(e=>message.textContent=e.message);
  }
  return {render,reset};
}
