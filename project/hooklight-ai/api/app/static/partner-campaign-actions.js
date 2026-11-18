/* Partner · preparación y lanzamiento de una campaña de su cartera (decisión 16/11, migración 090).
   Admin: aprueba correos, prepara el envío, lanza y pausa. Gestor: pide otro correo y prepara el envío.
   La vista previa del correo llega sin datos de personas ([Nombre], [correo]). */
function createPartnerCampaignActions({api, escapeHtml:E}) {
  const decisions = {approved:['Aprobado','success'], correction_requested:['Corrección pedida','warning'], rejected:['Rechazado','error']};
  const chip = ([label, tone]) => '<span class="state-chip '+tone+'">'+E(label)+'</span>';

  // Confirmar manteniendo presionado 2 s (mismo gesto que el operativo, clase .pa-hold).
  function attachHold(b, form, box){
    b.type='button'; b.classList.add('pa-hold'); b.textContent='Mantené presionado 2 segundos';
    const status=document.createElement('p'); status.className='pa-hold-status';
    status.setAttribute('role','status'); status.setAttribute('aria-live','polite');
    b.parentElement.before(status);
    let pressed=false, ticket=0, frame=0;
    const cancel = () => { pressed=false; ticket++; cancelAnimationFrame(frame); b.style.setProperty('--hold','0%'); status.textContent=''; };
    function begin(){
      if (pressed || !form.reportValidity()) return;
      pressed=true; const n=++ticket; const began=performance.now();
      status.textContent='Seguí presionando para confirmar';
      const tick = now => {
        if (!pressed || ticket!==n || !box.open) return;
        const progress=Math.min(1,(now-began)/2000);
        b.style.setProperty('--hold',(progress*100)+'%');
        if (progress<1) { frame=requestAnimationFrame(tick); return; }
        pressed=false; status.textContent='Confirmado'; box.close('ok');
      };
      frame=requestAnimationFrame(tick);
    }
    b.onpointerdown=e=>{ if(e.button!==0)return; e.preventDefault(); b.setPointerCapture(e.pointerId); begin(); };
    b.onpointerup=b.onpointercancel=b.onlostpointercapture=cancel;
    b.onkeydown=e=>{ if([' ','Enter'].includes(e.key)){ e.preventDefault(); if(!e.repeat) begin(); } };
    b.onkeyup=e=>{ if([' ','Enter'].includes(e.key)){ e.preventDefault(); cancel(); } };
    b.onblur=cancel; form.addEventListener('input', cancel);
    const ac=new AbortController();
    document.addEventListener('visibilitychange', () => { if(document.hidden) cancel(); }, {signal:ac.signal});
    box.addEventListener('close', () => { cancel(); ac.abort(); }, {once:true});
  }

  function dialog({title, text, action, tone='primary', field=null, hold=false}) {
    return new Promise(resolve => {
      const box = document.createElement('dialog');
      box.className = 'company-invitation-dialog';
      box.setAttribute('aria-label', title);
      box.innerHTML = '<form method="dialog" class="stack-form"><h2></h2><p></p>'+
        (field ? '<label>'+E(field)+'<textarea name="value" rows="3" maxlength="500" required></textarea></label>' : '')+
        '<div class="form-actions"><button value="cancel" class="button quiet" formnovalidate>Cancelar</button>'+
        '<button value="ok" class="button '+tone+'"></button></div></form>';
      box.querySelector('h2').textContent = title;
      box.querySelector('p').textContent = text;
      box.querySelector('[value=ok]').textContent = action;
      if (hold) attachHold(box.querySelector('[value=ok]'), box.querySelector('form'), box);
      box.addEventListener('close', () => {
        resolve(box.returnValue === 'ok' ? (field ? box.querySelector('textarea').value.trim() : true) : null);
        box.remove();
      });
      document.body.append(box);
      box.showModal();
    });
  }

  // Fechas del envío: desde una semana después de hoy (regla de la plataforma) hasta el fin autorizado.
  function datesDialog(w) {
    return new Promise(resolve => {
      const box = document.createElement('dialog');
      const day = iso => iso.split('-').reverse().join('/');
      box.className = 'company-invitation-dialog';
      box.setAttribute('aria-label', 'Preparar envío');
      box.innerHTML = '<form method="dialog" class="stack-form"><h2>Preparar envío</h2>'+
        '<p>Elegí entre qué fechas se envían los correos aprobados. Podés usar del '+E(day(w.earliest_start))+
        ' al '+E(day(w.authorized_end))+' (empieza al menos una semana después de hoy y necesita 5 días hábiles).</p>'+
        '<div class="partner-launch-dates"><label>Desde<input type="date" name="start_date" required></label>'+
        '<label>Hasta<input type="date" name="end_date" required></label></div>'+
        '<div class="form-actions"><button value="cancel" class="button quiet" formnovalidate>Cancelar</button>'+
        '<button value="ok" class="button primary">Preparar envío</button></div></form>';
      const [start, end] = box.querySelectorAll('input');
      [start, end].forEach(input => { input.min = w.earliest_start; input.max = w.authorized_end; });
      start.value = w.suggested_start; end.value = w.authorized_end;
      start.onchange = () => { end.min = start.value || w.earliest_start; };
      box.addEventListener('close', () => {
        resolve(box.returnValue === 'ok' ? {start_date:start.value, end_date:end.value} : null);
        box.remove();
      });
      document.body.append(box);
      box.showModal();
    });
  }

  async function mount(host, {client, id}, reload) {
    const base = '/v1/partner/clients/'+encodeURIComponent(client.id)+'/campaigns/'+encodeURIComponent(id);
    host.innerHTML = '<div class="card partner-launch"><h2>Preparación y lanzamiento</h2><p role="status">Cargando…</p></div>';
    let data;
    try { data = await api(base+'/preparation'); }
    catch (error) { host.querySelector('[role=status]').textContent = error.message; return; }
    const c = data.campaign, can = data.can, emails = data.emails;
    const approved = emails.filter(e => e.approved).length;
    const running = c.is_active || ['running','scheduled'].includes(c.status);
    const closed = ['completed','cancelled'].includes(c.status);
    const noDates = !running && !closed && data.window && data.window.earliest_start > data.window.authorized_end;
    const step = (n, label, done, note) => '<li class="'+(done ? 'done' : '')+'"><strong>'+n+'. '+E(label)+'</strong> '+
      (done ? chip(['Listo','success']) : chip(['Pendiente','neutral']))+(note ? '<small>'+E(note)+'</small>' : '')+'</li>';
    const rows = emails.map(e => {
      const state = e.approved ? decisions.approved : (decisions[e.decision] || ['Por revisar','accent']);
      const actions = closed || running ? '' :
        (can.approve && !e.approved && e.revision_id ? '<button class="button primary compact" data-pa="approve" data-email="'+E(e.id)+'">Aprobar</button>' : '')+
        (can.manage ? '<button class="button quiet compact" data-pa="regenerate" data-email="'+E(e.id)+'">Pedir otro correo</button>' : '');
      return '<article class="partner-launch-email"><header><div><h3>'+E(e.name || e.scenario || 'Correo')+'</h3>'+
        '<p class="help-copy">'+E(e.subject || 'Sin contenido generado todavía')+(e.sender_name ? ' · de «'+E(e.sender_name)+'»' : '')+'</p></div>'+
        chip(state)+'</header>'+
        (e.preview_html ? '<details><summary>Ver correo</summary><iframe sandbox="" title="Vista previa del correo" data-preview="'+E(e.id)+'"></iframe></details>' : '')+
        '<div class="toolbar">'+actions+'</div></article>';
    }).join('');
    host.innerHTML = '<div class="card partner-launch"><h2>Preparación y lanzamiento</h2>'+
      '<ol class="partner-launch-steps">'+
      step(1, 'Correos aprobados', emails.length && approved === emails.length, approved+' de '+emails.length+' aprobados')+
      step(2, 'Envío preparado', data.schedule_confirmed, 'Tanda y calendario dentro de las fechas autorizadas')+
      step(3, 'Campaña lanzada', running || closed, running ? 'Hooklight fue avisado' : c.status === 'cancelled' ? 'Campaña detenida' : '')+'</ol>'+
      (rows || '<p>La campaña todavía no tiene correos generados.</p>')+
      '<div class="toolbar">'+
      (can.manage && !running && !closed && approved && !noDates ? '<button class="button secondary" data-pa="prepare">'+(data.schedule_confirmed ? 'Volver a preparar el envío' : 'Preparar envío')+'</button>' : '')+
      (can.launch && data.schedule_confirmed && !running && !closed ? '<button class="button primary" data-pa="launch">Lanzar campaña</button>' : '')+
      (can.launch && running ? '<button class="button danger" data-pa="pause">Detener campaña</button>' : '')+
      '</div>'+(noDates ? '<p class="invitation-message">La autorización de esta empresa termina antes de que se pueda empezar '+
        '(el envío empieza al menos una semana después de hoy). Para seguir, la empresa tiene que renovar el formulario.</p>' : '')+
      '<p class="help-copy">'+(can.launch ? 'Nada se envía hasta que lances la campaña. Al lanzarla, Hooklight recibe un aviso.' :
        'Podés pedir otro correo y preparar el envío. Aprobar los correos y lanzar lo hace el administrador de tu empresa.')+'</p>'+
      '<p class="invitation-message" role="status" aria-live="polite"></p></div>';
    const message = host.querySelector('.invitation-message[role=status]');
    host.querySelectorAll('iframe[data-preview]').forEach(frame => {
      HooklightInertPreview.mount(frame,emails.find(e => e.id === frame.dataset.preview)?.preview_html || '');
    });
    const run = async (button, label, call) => {
      host.querySelectorAll('[data-pa]').forEach(b => b.disabled = true);
      message.textContent = label;
      try { await call(); await reload(); }
      catch (error) {
        message.textContent = error.message;
        message.scrollIntoView({block:'center', behavior:'smooth'});
        host.querySelectorAll('[data-pa]').forEach(b => b.disabled = false);
      }
    };
    host.querySelectorAll('[data-pa]').forEach(button => button.onclick = async () => {
      const e = emails.find(x => x.id === button.dataset.email);
      if (button.dataset.pa === 'approve') {
        if (!await dialog({title:'Aprobar correo', action:'Aprobar', text:'Revisaste el correo y está bien para enviarse a las personas de esta empresa.'})) return;
        await run(button, 'Aprobando…', () => api(base+'/emails/'+encodeURIComponent(e.id)+'/revisions/'+encodeURIComponent(e.revision_id)+'/review', {method:'POST',
          body:JSON.stringify({idempotency_key:crypto.randomUUID(), expected_version:e.version, revision_hash:e.revision_hash, decision:'approved', notes:''})}));
      }
      if (button.dataset.pa === 'regenerate') {
        if (!await dialog({title:'Pedir otro correo', action:'Pedir otro', tone:'secondary', text:'Se genera una versión nueva de este correo. La anterior queda en el historial.'})) return;
        await run(button, 'Generando…', () => api(base+'/emails/'+encodeURIComponent(e.id)+'/revisions/generate', {method:'POST',
          body:JSON.stringify({idempotency_key:crypto.randomUUID(), expected_version:e.version,
            ...(e.revision_id ? {parent_revision_id:e.revision_id, parent_revision_hash:e.revision_hash} : {}),
            ...(e.recipient_set_id ? {recipient_set_id:e.recipient_set_id, recipient_set_version:e.recipient_set_version, recipient_set_hash:e.recipient_set_hash} : {})})}));
      }
      if (button.dataset.pa === 'prepare') {
        const dates = await datesDialog(data.window);
        if (!dates) return;
        await run(button, 'Preparando la tanda y el calendario…', () => api(base+'/prepare-launch', {method:'POST', body:JSON.stringify(dates)}));
      }
      if (button.dataset.pa === 'launch') {
        if (!await dialog({title:'Lanzar campaña', action:'Lanzar', hold:true, text:'Los correos aprobados se enviarán según el calendario, dentro de las fechas autorizadas. Hooklight recibe un aviso.'})) return;
        await run(button, 'Lanzando…', () => api(base+'/launch', {method:'POST', body:JSON.stringify({confirmation:'ACTIVAR'})}));
      }
      if (button.dataset.pa === 'pause') {
        const reason = await dialog({title:'Detener campaña', action:'Detener', tone:'danger', field:'Motivo', hold:true,
          text:'Se cancelan los envíos que faltan. No se puede reanudar: para volver a enviar hace falta una campaña nueva. Hooklight ve el motivo.'});
        if (!reason) return;
        await run(button, 'Deteniendo…', () => api(base+'/pause', {method:'POST', body:JSON.stringify({reason})}));
      }
    });
  }
  return {mount};
}
