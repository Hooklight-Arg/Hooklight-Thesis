/* B2 · Formularios que llegan a la cartera (empresas invitadas y renovaciones de clientes).
   Misma estructura que la revisión de solicitudes del operativo; la decisión la registra el partner. */
function createPartnerIntake({api, escapeHtml:E, token, onChanged=()=>{}}) {
  let epoch = 0;
  const states = {pending:['Pendiente','accent'], approved:['Aprobada','success'], linked:['Aprobada','success'],
    correction_requested:['Corrección pedida','warning'], rejected:['Rechazada','error']};
  const titles = {pending:'Formulario pendiente de revisión', linked:'Formulario aprobado', approved:'Formulario aprobado',
    correction_requested:'Formulario con corrección pedida', rejected:'Formulario rechazado'};
  const decisionLabel = {approved:'Aprobado', correction_requested:'Corrección pedida', rejected:'Rechazado'};
  const chip = state => { const [label, tone] = states[state] || ['Sin estado','neutral']; return '<span class="state-chip '+tone+'">'+E(label)+'</span>'; };
  const stamp = value => value ? E(new Date(value).toLocaleString('es-AR',{dateStyle:'short',timeStyle:'short'})) : '';
  const reset = () => { epoch++; };

  function askNotes({title, text, action, tone='primary', required=false}) {
    return new Promise(resolve => {
      const box = document.createElement('dialog');
      box.className = 'company-invitation-dialog';
      box.setAttribute('aria-label', title);
      box.innerHTML = '<form method="dialog" class="stack-form"><h2></h2><p></p><label>Observaciones'+(required?'':' (opcional)')+
        '<textarea name="notes" rows="3" maxlength="2000"'+(required?' required':'')+'></textarea></label><div class="form-actions">'+
        '<button value="cancel" class="button quiet" formnovalidate>Cancelar</button><button value="ok" class="button '+tone+'"></button></div></form>';
      box.querySelector('h2').textContent = title;
      box.querySelector('p').textContent = text;
      box.querySelector('[value=ok]').textContent = action;
      box.addEventListener('close', () => {
        resolve(box.returnValue === 'ok' ? box.querySelector('textarea').value.trim() : null);
        box.remove();
      });
      document.body.append(box);
      box.showModal();
    });
  }

  async function list(host) {
    const version = ++epoch;
    host.innerHTML = '<article class="card"><h2>Formularios de tus clientes</h2><p role="status">Cargando…</p></article>';
    try {
      const {items} = await api('/v1/partner/requests');
      if (version !== epoch || !host.isConnected) return;
      const order = {pending:0, correction_requested:1};
      const rows = [...items].sort((a,b)=>(order[a.state]??2)-(order[b.state]??2)).map(r =>
        '<a class="resource-row kind-request" href="#/requests/'+E(r.id)+'"><div class="row-name"><h3>'+E(r.name || 'Sin nombre')+'</h3>'+
        '<p>'+E(r.label)+' · '+E(r.contact_name || '')+' · <time datetime="'+E(r.created_at)+'">'+stamp(r.created_at)+'</time></p></div>'+
        chip(r.state)+'<span class="row-chevron" aria-hidden="true">›</span></a>').join('');
      const pending = items.filter(r => r.state === 'pending').length;
      host.innerHTML = '<article class="card"><h2>Formularios de tus clientes</h2>'+
        '<p class="help-copy">'+(pending ? pending+(pending===1?' formulario espera':' formularios esperan')+' tu revisión.' :
          'Acá llegan los formularios de las empresas que invitaste y las renovaciones de tus clientes.')+'</p>'+
        (rows ? '<div class="resource-grid request-list partner-intake-list">'+rows+'</div>' : '<p>Todavía no llegó ningún formulario.</p>')+'</article>';
    } catch (error) {
      if (version === epoch && host.isConnected) host.querySelector('[role=status]').textContent = error.message;
    }
  }

  function simulationBlock(r, p, renewal) {
    const sim = r.simulation, ready = sim?.state === 'ready';
    const state = ready ? '<span class="state-chip success">Campaña preparada</span>' :
      sim ? '<span class="state-chip warning">Preparación pendiente</span>' : '<span class="state-chip accent">Por aprobar</span>';
    return '<section class="partner-simulation"><h3>'+(renewal ? 'Simulación' : 'Paso 2 de 2 · Simulación')+' '+state+'</h3>'+
      '<p>Período: '+E(p.allowed_start_date||'')+' al '+E(p.allowed_end_date||'')+(p.campaign_difficulty ? ' · dificultad '+E(p.campaign_difficulty) : '')+'</p>'+
      '<p>'+E(p.campaign_goal || 'Sin objetivo adicional')+'</p>'+
      (ready ? '<p class="help-copy">La plataforma armó la campaña con sus correos y el calendario. Revisalos y lanzala desde <a href="#/campaigns">Campañas</a>.</p>' :
        '<p class="help-copy">Al aprobar la simulación, la plataforma arma la campaña con sus correos y el calendario dentro del período autorizado. Nada se envía hasta que apruebes los correos y la lances.</p>'+
        '<div class="toolbar"><button class="button primary" data-simulation>'+(sim ? 'Reintentar la preparación' : 'Aprobar la simulación')+'</button></div>')+
      '</section>';
  }

  async function detail(host, id) {
    const version = ++epoch;
    host.innerHTML = '<p role="status">Cargando formulario…</p>';
    let r;
    try { r = await api('/v1/partner/requests/'+encodeURIComponent(id)); }
    catch (error) { if (version === epoch) host.innerHTML = '<p><a href="#/requests">← Volver a Pendientes</a></p><p>'+E(error.message)+'</p>'; return; }
    if (version !== epoch || !host.isConnected) return;
    const p = r.payload || {}, renewal = r.kind === 'renewal';
    const people = [...(p.participants||[]).map(x=>`${x.first_name} ${x.last_name} · ${x.email} · ${x.area} · ${x.role}`),
      ...(p.shared_mailboxes||[]).map(x=>`${x.label} · ${x.email} · ${x.area}`)];
    const open = ['pending','correction_requested'].includes(r.state);
    const approveLabel = renewal ? (p._renewal?.scope_changed ? 'Aprobar renovación y cambios' : 'Aprobar renovación') : 'Aprobar empresa y datos';
    host.innerHTML = '<p><a href="#/requests">← Volver a Pendientes</a></p>'+
      '<article class="detail-panel partner-intake-detail"><h2>'+E(p.organization_name || 'Formulario')+' '+chip(r.state)+'</h2>'+
      '<p class="help-copy">'+E(titles[r.state] || '')+' · '+(renewal ? E(p._renewal?.label || 'Renovación') : 'Empresa nueva')+' · recibido '+stamp(r.created_at)+'</p>'+
      '<p>'+E(p.organization_sector||'')+(p.organization_department ? ' · '+E(p.organization_department)+', '+E(p.organization_province||'') : '')+'</p>'+
      '<p>'+E(p.contact_name||'')+' · '+E(p.contact_role||'')+' · '+E(p.contact_email||'')+'</p>'+
      '<p>Período: '+E(p.allowed_start_date||'')+' al '+E(p.allowed_end_date||'')+(p.campaign_difficulty ? ' · dificultad '+E(p.campaign_difficulty) : '')+'</p>'+
      '<p>'+E(p.campaign_goal || 'Sin objetivo adicional')+'</p>'+
      '<h3>Sistemas declarados</h3><ul>'+(p.systems||[]).map(s=>'<li>'+E(s.name)+' · '+E(s.declared_usage)+'</li>').join('')+'</ul>'+
      '<h3>Destinatarios ('+people.length+')</h3><ul>'+people.map(s=>'<li>'+E(s)+'</li>').join('')+'</ul>'+
      '<p class="help-copy">'+(renewal ? 'Al aprobar se registra la nueva autorización de esta empresa y se aplican los cambios revisados. La autorización anterior se conserva.' :
        'Paso 1 de 2: al aprobar la empresa y sus datos, se suma a tu cartera con su autorización, sus sistemas y sus destinatarios. Después aprobás la simulación.')+
      ' Hooklight recibe un aviso de tu decisión y puede auditarla.</p>'+
      '<div class="toolbar"><button type="button" class="button secondary" data-receipt>Ver / descargar PDF</button></div>'+
      (open ? '<div class="toolbar"><button class="button primary" data-action="approved">'+E(approveLabel)+'</button>'+
        '<button class="button secondary" data-action="correction_requested">Pedir corrección</button>'+
        '<button class="button danger" data-action="rejected">Rechazar</button></div>' : '')+
      (['linked','approved'].includes(r.state) ? '<p class="help-copy"><strong>'+(renewal ? 'Renovación aprobada: la nueva autorización ya está registrada.' : 'Empresa y datos aprobados: ya está en tu cartera.')+'</strong> <a href="#/clients">Ver empresas →</a></p>' : '')+
      (['linked','approved'].includes(r.state) ? simulationBlock(r, p, renewal) : '')+
      '<p data-message role="status" aria-live="polite"></p>'+
      (r.decisions?.length ? '<details><summary>Historial de revisión</summary>'+r.decisions.map(d=>'<p>'+E(decisionLabel[d.decision]||d.decision)+' · '+stamp(d.created_at)+(d.notes?' · '+E(d.notes):'')+'</p>').join('')+'</details>' : '')+
      '</article>';
    const message = host.querySelector('[data-message]');
    if (renewal && p._renewal && typeof HooklightRenewalDiff !== 'undefined') {
      host.querySelector('article h2').insertAdjacentHTML('afterend', HooklightRenewalDiff.render(p._renewal.changes, p._renewal.period));
    }
    host.querySelector('[data-receipt]').onclick = async event => {
      const button = event.currentTarget; button.disabled = true;
      try {
        const response = await fetch('/v1/partner/requests/'+encodeURIComponent(id)+'/receipt', {headers:{Authorization:'Bearer '+token()}});
        if (!response.ok) throw new Error(response.status === 404 ? 'Este formulario no tiene constancia archivada.' : 'No se pudo descargar la constancia.');
        const url = URL.createObjectURL(await response.blob());
        const anchor = document.createElement('a'); anchor.href = url; anchor.download = 'hooklight-autorizacion.pdf'; anchor.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch (error) { message.textContent = error.message; }
      finally { button.disabled = false; }
    };
    host.querySelector('[data-simulation]')?.addEventListener('click', async event => {
      const button = event.currentTarget; button.disabled = true; message.textContent = 'Preparando la campaña…';
      try {
        const result = await api('/v1/partner/requests/'+encodeURIComponent(id)+'/simulation', {method:'POST'});
        if (version !== epoch) return;
        message.textContent = result.state === 'ready' ? 'Simulación aprobada: la campaña quedó preparada.' :
          (result.reason || 'La simulación quedó aprobada; la preparación de la campaña se puede reintentar.');
        await onChanged(result);
        if (version === epoch) await detail(host, id);
      } catch (error) { if (version === epoch) { message.textContent = error.message; button.disabled = false; } }
    });
    host.querySelectorAll('[data-action]').forEach(button => button.onclick = async () => {
      const action = button.dataset.action;
      const copy = {
        approved:{title:approveLabel, text:renewal ? 'Se registra la nueva autorización y se prepara la campaña.' : 'La empresa y sus datos quedan aprobados y se suma a tu cartera.', action:'Aprobar', tone:'primary'},
        correction_requested:{title:'Pedir corrección', text:'Contale a la empresa qué tiene que corregir.', action:'Pedir corrección', tone:'secondary', required:true},
        rejected:{title:'Rechazar formulario', text:'La empresa no se crea y el formulario queda rechazado.', action:'Rechazar', tone:'danger', required:true},
      }[action];
      const notes = await askNotes(copy);
      if (notes === null || version !== epoch) return;
      host.querySelectorAll('[data-action]').forEach(b => b.disabled = true);
      message.textContent = 'Registrando…';
      try {
        const result = await api('/v1/partner/requests/'+encodeURIComponent(id)+'/review', {method:'POST',
          body:JSON.stringify({action, notes, expected_version:r.version, idempotency_key:crypto.randomUUID()})});
        if (version !== epoch) return;
        message.textContent = action === 'approved' ? (renewal ? 'Renovación aprobada.' : 'Empresa creada y sumada a tu cartera.') : 'Decisión registrada.';
        await onChanged(result);
        if (version === epoch) await detail(host, id);
      } catch (error) {
        if (version !== epoch) return;
        message.textContent = error.message;
        host.querySelectorAll('[data-action]').forEach(b => b.disabled = false);
      }
    });
  }
  return {list, detail, reset};
}
