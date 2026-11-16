/* Reuse intake sections, field templates and instrument; disclose editors only on No. */
if (renewalToken) (async () => {
  const notice=document.createElement('p');notice.role='status';notice.className='renewal-status';notice.textContent='Preparando la información del instrumento de renovación…';form.before(notice);
  const headers={'Content-Type':'application/json',Authorization:'Renewal '+renewalToken};
  const decisions={},editors={},D=window.HooklightRenewalDiff;
  const excludedRecipients=new Set(),recipientRecords=[];
  let membershipEditor=null,newPeople=null,newShared=null;
  let baseline,changes=[],period=null,busy=false;
  const fields={organization:['organization_name','organization_sector','organization_country','organization_province','organization_department','organization_locality','sites','organization_logo'],addresses:['email_setup_type','organization_domains'],authority:['contact_name','contact_role','contact_email','contact_phone'],purpose:['campaign_goal','campaign_difficulty']};
  const setupValue=(select,value)=>{if(value&&!Array.from(select.options).some(o=>o.value===value))select.add(new Option(value,value));select.value=value||'';};
  const setRadio=(name,value)=>{const input=form.querySelector(`[name="${name}"][value="${value}"]`);if(input){input.disabled=false;input.checked=true;input.dispatchEvent(new Event('change',{bubbles:true}));}};
  function prefill(p){
    form.elements.campaign_difficulty.value=p.campaign_difficulty||'media';
    for(const name of ['organization_name','contact_name','contact_role','contact_email','contact_phone','campaign_goal'])form.elements[name].value=p[name]||'';
    setupValue(sectorSelect,p.organization_sector);setupValue(countrySelect,p.organization_country);
    countrySelect.dispatchEvent(new Event('change'));setupValue(provinceSelect,p.organization_province);
    provinceSelect.dispatchEvent(new Event('change'));setupValue(departmentSelect,p.organization_department);
    if(p.sites?.length)siteController.restore(p.sites);
    organizationLogo=p.organization_logo||null;
    if(organizationLogo){const img=document.querySelector('#organization-logo-preview');img.src=organizationLogo;img.hidden=false;document.querySelector('[data-logo-placeholder]').hidden=true;document.querySelector('#remove-organization-logo').hidden=false;}
    setRadio('email_setup_type',p.email_setup_type);organizationDomainsContainer.replaceChildren();p.organization_domains.forEach(addDomain);
    setRadio('recipient_mode',p.recipient_mode);
    participantsContainer.replaceChildren();sharedMailboxesContainer.replaceChildren();
    p.participants.forEach(r=>{addParticipant(r);participantsContainer.lastElementChild.dataset.participantId=r.participant_id;});
    p.shared_mailboxes.forEach(r=>{addSharedMailbox(r);sharedMailboxesContainer.lastElementChild.dataset.participantId=r.participant_id;});
    selectedBrands.clear();p.systems.forEach(s=>selectedBrands.add(s.name));renderSelectedSystems();renderBrandCatalog();
    startDateInput.value='';endDateInput.value='';form.elements.authorization_confirmed.checked=false;form.elements.participants_informed.checked=false;
    document.querySelector('#final-signature-confirmation').checked=false;document.querySelector('#final-submit').disabled=true;
    // The renewal is a new act: opening the information and both acceptances are fresh.
    detailedInformationOpened=false;updateInformationStatus();
  }
  function detailItem(label,value,key=''){
    return `<div class="renewal-detail-item${key==='organization_name'||key==='contact_name'?' renewal-detail-primary':''}"><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`;
  }
  function summary(keys){
    return '<dl class="renewal-summary'+(keys.length===1?' renewal-summary-single':'')+'">'+keys.map(key=>{
      if(key==='organization_logo')return `<div class="renewal-detail-item renewal-detail-logo"><dt>Logo institucional</dt><dd>${baseline[key]?`<img src="${escapeHtml(baseline[key])}" alt="Logo de ${escapeHtml(baseline.organization_name)}">`:'<span class="renewal-empty-value">No incorporado</span>'}</dd></div>`;
      return detailItem(D.labels[key],D.value(baseline[key],key),key);
    }).join('')+'</dl>';
  }
  function addressSummary(){
    const descriptions={
      external_service:['Cuentas de correo sin dominio propio','Las direcciones incluidas utilizan dominios de proveedores de correo, como @gmail.com, @outlook.com u otros servicios, en lugar de un dominio propio de la organización.'],
      corporate_domain:['Cuentas con dominio propio de la organización','Las direcciones incluidas pertenecen a los dominios que la organización declara como propios y autoriza para esta simulación.'],
      mixed:['Cuentas con dominio propio y de proveedores externos','La simulación incluye tanto direcciones de los dominios propios declarados como cuentas de proveedores de correo externos, por ejemplo, Gmail u Outlook.']
    };
    const [title,description]=descriptions[baseline.email_setup_type];
    const domains=new Map();
    for(const [accounts,type] of [[baseline.participants,'Cuenta personal'],[baseline.shared_mailboxes,'Cuenta compartida']]){
      for(const r of accounts){const domain=r.email.split('@').pop().toLowerCase();if(!domains.has(domain))domains.set(domain,[]);domains.get(domain).push({email:r.email,type});}
    }
    const own=baseline.organization_domains.length?'<ul class="renewal-domain-list">'+baseline.organization_domains.map(domain=>`<li><strong>@${escapeHtml(domain)}</strong><span>Dominio propio autorizado</span></li>`).join('')+'</ul>':'<p class="renewal-empty-value">No se han declarado dominios propios para esta modalidad.</p>';
    return `<p class="renewal-overline">Modalidad de correo declarada</p><h3 class="renewal-information-title">${title}</h3><p class="renewal-description">${description}</p><div class="renewal-address-details"><div><h4>Dominios propios autorizados</h4>${own}</div><div><h4>Dominios de las cuentas incluidas</h4><ul class="renewal-domain-list">${[...domains].sort(([a],[b])=>a.localeCompare(b)).map(([domain,accounts])=>`<li><strong>@${escapeHtml(domain)}</strong><span>${accounts.length} ${accounts.length===1?'dirección incluida':'direcciones incluidas'}</span><ul class="renewal-domain-accounts">${accounts.map(account=>`<li><span class="renewal-domain-email">${escapeHtml(account.email)}</span><span>${escapeHtml(account.type)}</span></li>`).join('')}</ul></li>`).join('')}</ul></div></div><p class="renewal-reference-note">La forma de uso de cada cuenta se detalla en la sección de destinatarios.</p>`;
  }
  function systemsSummary(){
    const list=document.createElement('div');list.className='renewal-systems';
    baseline.systems.forEach(system=>{const item=document.createElement('article'),name=document.createElement('h3');name.textContent=system.name;item.append(brandMark(system.name),name);list.append(item);});return list;
  }
  function refreshBrandLogos(){const list=form.querySelector('.renewal-systems');if(list)list.replaceChildren(...systemsSummary().children);}
  function roster(){return '<div class="renewal-roster">'+[...baseline.participants,...baseline.shared_mailboxes].map(r=>{
    const shared=Boolean(r.label);
    const details=[detailItem('Área o sector',r.area)];
    if(shared){details.push(detailItem('Alcance de uso',D.value(r.usage_scope)),detailItem('Personas con acceso',String(r.estimated_users)));}
    else{details.push(detailItem('Cargo o función',r.role),detailItem('Rango de edad',r.age||'Sin informar'));}
    if(r.location)details.push(detailItem('Sede o localidad',r.location));
    return `<article><div class="renewal-recipient-heading"><h3>${escapeHtml(r.label||[r.first_name,r.last_name].join(' '))}</h3><span class="renewal-account-type">${shared?'Cuenta compartida':'Cuenta personal'}</span></div><p class="renewal-recipient-email">${escapeHtml(r.email)}</p><dl class="renewal-summary">${details.join('')}</dl></article>`;
  }).join('')+'</div>';}
  function wrap(content,key,question,detail,no='No, actualizar información'){
    const heading=content.querySelector('h2');
    const editor=document.createElement('fieldset');editor.className='renewal-editor';editor.hidden=true;editor.disabled=true;
    for(const child of [...content.children])if(child!==heading)editor.append(child);
    const info=document.createElement('div');if(typeof detail==='string')info.innerHTML=detail;else info.append(detail);info.className='renewal-information';
    const choices=document.createElement('fieldset');choices.className='renewal-choices';choices.innerHTML=`<legend>${question}</legend><div class="renewal-choice-options"><label><input type="radio" name="confirm_${key}" value="same" required><span>Sí, ratifico</span></label><label><input type="radio" name="confirm_${key}" value="update"><span>${no}</span></label></div>`;
    content.append(info,choices,editor);editors[key]=editor;
    choices.onchange=()=>{decisions[key]=choices.querySelector('input:checked').value;editor.hidden=decisions[key]!=='update';editor.disabled=editor.hidden;if(key==='recipient_data')syncRoster();};
    return choices;
  }
  function syncRoster(refreshMembership=true){
    const data=decisions.recipient_data==='update',count=decisions.recipient_count==='update',editor=editors.recipient_data;
    editor.hidden=!data;editor.disabled=!data;
    editor.querySelectorAll('.participant-remove,.shared-mailbox-remove,#add-participant,#add-shared-mailbox').forEach(b=>{b.hidden=true;b.disabled=true;});
    editor.querySelectorAll('.participant-card').forEach(card=>{const excluded=count&&excludedRecipients.has(card.dataset.participantId);card.hidden=excluded;card.querySelectorAll('input,select').forEach(input=>{input.disabled=!data||excluded;});});
    // Existing recipients are edited in place; import would replace their identity.
    editor.querySelector('.mode-switch').hidden=true;document.querySelector('#csv-panel').classList.add('hidden');
    editor.querySelectorAll('[name=participant_source]').forEach(i=>{i.checked=i.value==='manual';i.disabled=true;});
    editor.querySelectorAll('[name=recipient_mode]').forEach(i=>i.disabled=true);
    for(const id of ['recipient-mode-panel','recipient-mode-placeholder','recipient-combination-summary'])editor.querySelector('#'+id).classList.add('hidden');
    if(membershipEditor){membershipEditor.hidden=!count;membershipEditor.disabled=!count;if(refreshMembership)renderMembership();}
  }
  function renderMembership(){
    const list=membershipEditor.querySelector('[data-renewal-membership-list]');list.replaceChildren();
    recipientRecords.forEach(record=>{
      const excluded=excludedRecipients.has(record.value.participant_id),row=document.createElement('div');row.className='renewal-membership-row';row.classList.toggle('is-excluded',excluded);
      const identity=document.createElement('div'),name=document.createElement('strong'),email=document.createElement('small');
      name.textContent=record.kind==='individual'?[record.card.querySelector('[data-field=first_name]').value,record.card.querySelector('[data-field=last_name]').value].join(' '):record.card.querySelector('[data-field=label]').value;
      email.textContent=record.card.querySelector('[data-field=email]').value;identity.append(name,email);
      const button=document.createElement('button');button.type='button';button.className='outline compact';button.dataset.renewalRemove=record.value.participant_id;button.textContent=excluded?'Restablecer':'Dar de baja';button.setAttribute('aria-label',(excluded?'Restablecer ':'Dar de baja ')+email.textContent);
      button.onclick=()=>{if(excludedRecipients.has(record.value.participant_id))excludedRecipients.delete(record.value.participant_id);else excludedRecipients.add(record.value.participant_id);syncRoster();};row.append(identity,button);list.append(row);
    });
    const added=newPeople.children.length+newShared.children.length,removed=excludedRecipients.size,total=recipientRecords.length-removed+added;
    membershipEditor.querySelector('[data-renewal-membership-status]').textContent=`${total} ${total===1?'cuenta incluida':'cuentas incluidas'} · ${added} ${added===1?'incorporación':'incorporaciones'} · ${removed} ${removed===1?'baja':'bajas'}`;
  }
  function addNewRecipient(kind){
    const shared=kind==='shared_mailbox',fragment=(shared?sharedMailboxTemplate:participantTemplate).content.cloneNode(true),card=fragment.querySelector('.participant-card');
    card.querySelector('.card-heading strong').textContent=shared?'Nueva cuenta compartida':'Nueva cuenta personal';
    const remove=card.querySelector('.remove');remove.hidden=false;remove.textContent='Quitar nueva cuenta';remove.onclick=()=>{card.remove();syncRoster();};
    card.querySelector('[data-field=email]').oninput=refreshEmailOriginStatuses;
    if(shared){card.querySelector('[data-field=usage_scope]').onchange=()=>syncSharedMailboxScope(card);syncSharedMailboxScope(card);}
    (shared?newShared:newPeople).append(fragment);siteController.refresh(card);refreshEmailOriginStatuses();syncRoster();card.querySelector('input').focus();
  }
  function recipientChoices(content,choices){
    for(const [kind,values,container] of [['individual',baseline.participants,participantsContainer],['shared_mailbox',baseline.shared_mailboxes,sharedMailboxesContainer]])values.forEach((value,index)=>recipientRecords.push({kind,value,card:container.children[index]}));
    const dataStep=document.createElement('div');dataStep.className='renewal-recipient-step';
    const dataTitle=document.createElement('h3');dataTitle.innerHTML='<span>1</span> Datos de las cuentas actuales';choices.before(dataStep);dataStep.append(dataTitle,choices,editors.recipient_data);
    const quantityStep=document.createElement('div');quantityStep.className='renewal-recipient-step';quantityStep.innerHTML='<h3><span>2</span> Altas y bajas de destinatarios</h3>';
    const count=document.createElement('fieldset');count.className='renewal-choices';count.innerHTML=`<legend>¿Desea mantener la nómina actual, sin incorporar ni dar de baja cuentas?</legend><div class="renewal-count-summary"><div><strong>${baseline.participants.length}</strong><span>${baseline.participants.length===1?'Cuenta personal':'Cuentas personales'}</span></div><div><strong>${baseline.shared_mailboxes.length}</strong><span>${baseline.shared_mailboxes.length===1?'Cuenta compartida':'Cuentas compartidas'}</span></div></div><div class="renewal-choice-options"><label><input type="radio" name="confirm_recipient_count" value="same" required><span>Sí, mantener la nómina</span></label><label><input type="radio" name="confirm_recipient_count" value="update"><span>No, registrar altas o bajas</span></label></div>`;
    membershipEditor=document.createElement('fieldset');membershipEditor.className='renewal-editor renewal-membership-editor';membershipEditor.hidden=true;membershipEditor.disabled=true;membershipEditor.setAttribute('aria-label','Altas y bajas de destinatarios');
    membershipEditor.innerHTML='<p class="renewal-membership-status" data-renewal-membership-status role="status"></p><div data-renewal-membership-list></div><div class="renewal-add-recipient-toolbar"><button type="button" class="outline" data-renewal-add="individual">+ Agregar cuenta personal</button><button type="button" class="outline" data-renewal-add="shared_mailbox">+ Agregar cuenta compartida</button></div><div id="renewal-new-participants"></div><div id="renewal-new-shared-mailboxes"></div>';
    newPeople=membershipEditor.querySelector('#renewal-new-participants');newShared=membershipEditor.querySelector('#renewal-new-shared-mailboxes');
    membershipEditor.querySelectorAll('[data-renewal-add]').forEach(button=>button.onclick=()=>addNewRecipient(button.dataset.renewalAdd));
    count.onchange=()=>{decisions.recipient_count=count.querySelector('input:checked').value;if(decisions.recipient_count==='same')excludedRecipients.clear();syncRoster();};
    quantityStep.append(count,membershipEditor);content.append(quantityStep);syncRoster();
  }
  function sameOrRead(key,p,read){if(decisions[key]==='update')read();else for(const field of fields[key])p[field]=structuredClone(baseline[field]??(field==='sites'?[]:null));}
  function collect(){
    const p=structuredClone(baseline),v=name=>String(form.elements[name].value||'').trim();
    sameOrRead('organization',p,()=>{p.organization_name=v('organization_name');p.organization_sector=sectorSelect.value==='Otro'?document.querySelector('#other-sector').value.trim():sectorSelect.value;p.organization_country=countrySelect.value;p.organization_province=provinceSelect.value;p.organization_department=departmentSelect.value;p.organization_logo=organizationLogo;});
    sameOrRead('addresses',p,()=>{p.email_setup_type=selectedValue('email_setup_type');p.organization_domains=p.email_setup_type==='external_service'?[]:organizationDomains();});p.organization_domain=p.organization_domains[0]||null;
    sameOrRead('authority',p,()=>{for(const name of fields.authority)p[name]=v(name)||null;});
    sameOrRead('purpose',p,()=>{p.campaign_goal=v('campaign_goal')||null;p.campaign_difficulty=v('campaign_difficulty')||'media';});
    if(decisions.systems==='update')p.systems=[...new Set([...selectedBrands,...customSystems])].map(name=>structuredClone(baseline.systems.find(s=>s.name===name)||{system_id:null,name,sector:p.organization_sector,declared_usage:'Herramienta declarada como utilizada habitualmente por la organización.',visibility:'commercial_internal_use'}));
    if(decisions.recipient_data==='update'||decisions.recipient_count==='update'){
      const data=decisions.recipient_data==='update',count=decisions.recipient_count==='update';
      const read=(original,raw)=>original.map((value,index)=>data?{...raw[index],participant_id:value.participant_id}:structuredClone(value)).filter(value=>!count||!excludedRecipients.has(value.participant_id));
      p.participants=read(baseline.participants,manualParticipants());p.shared_mailboxes=read(baseline.shared_mailboxes,sharedMailboxes());
      if(count){p.participants.push(...manualParticipants(newPeople).map(value=>({...value,participant_id:null})));p.shared_mailboxes.push(...sharedMailboxes(newShared).map(value=>({...value,participant_id:null})));}
      p.recipient_mode=p.participants.length&&p.shared_mailboxes.length?'mixed':p.participants.length?'individual':'shared';
    }
    if(decisions.organization==='update'){p.sites=siteController.sites();p.organization_locality=document.querySelector('#locality').value.trim();}
    if(!p.sites?.length)for(const recipient of [...p.participants,...p.shared_mailboxes])delete recipient.site_id;
    p.allowed_start_date=startDateInput.value;p.allowed_end_date=endDateInput.value;
    p.authorization_confirmed=form.elements.authorization_confirmed.checked;p.participants_informed=form.elements.participants_informed.checked;p.detailed_information_opened=detailedInformationOpened;p.information_acknowledged=p.authorization_confirmed;
    p.accepts_no_real_credentials=true;p.accepts_educational_use=true;p.accepts_aggregate_reporting=true;p.accepts_data_minimization=true;
    p.confirmations={...decisions};p.participant_source='manual';p.submission_key=crypto.randomUUID();return p;
  }
  async function prepare(){
    if(busy)return null;
    statusBox.textContent='';
    if(Object.keys(decisions).length!==7){statusBox.textContent='Debe ratificar o actualizar la información de cada sección antes de revisar el instrumento de autorización.';return null;}
    if(logoReading){statusBox.textContent='Espere a que finalice la carga del logo institucional.';return null;}
    const draft=collect(),duplicateError=recipientDuplicateMessage([
      ...draft.participants.map((person,index)=>({email:person.email,position:`persona ${index+1}`})),
      ...draft.shared_mailboxes.map((mailbox,index)=>({email:mailbox.email,position:`casilla compartida ${index+1}`}))
    ]);
    if(duplicateError){statusBox.textContent=duplicateError;return null;}
    if(!validatePeriod() || !form.reportValidity())return null;
    if(!detailedInformationOpened){statusBox.textContent='Abra el Documento Informativo Previo antes de continuar con la revisión del instrumento de autorización.';return null;}
    busy=true;const button=form.querySelector('button[type=submit]');button.disabled=true;
    try{const p=collect(),response=await fetch('/intake/renewal/preview',{method:'POST',headers,body:JSON.stringify(p)}),result=await response.json();if(!response.ok)throw new Error(Array.isArray(result.detail)?result.detail.map(x=>x.msg).join(' · '):result.detail);changes=result.changes;period=result.period;return result.document;}
    catch(error){statusBox.textContent=error.message;return null;}finally{busy=false;button.disabled=false;}
  }
  try{
    const response=await fetch('/intake/renewal',{headers,cache:'no-store'}),result=await response.json();if(!response.ok)throw new Error(result.detail||'Enlace no disponible.');
    if(result.already_submitted){notice.textContent='La renovación de autorización ya fue recibida. Para consultar el estado de revisión, comuníquese con el operador.';return;}
    baseline=result.baseline;
    prefill(baseline);
    document.title='Renovación de autorización | Hooklight';document.querySelector('h1').textContent='Renovación de autorización institucional';
    document.querySelector('.eyebrow').textContent='Renovación del instrumento de autorización';
    document.querySelector('.lead').textContent='El presente instrumento tiene por objeto renovar la autorización institucional para la realización de una simulación controlada de phishing, sobre la base de los datos y del alcance previamente registrados.';
    const introduction=document.createElement('p');introduction.className='renewal-introduction';introduction.textContent='La persona con facultades para representar a la organización deberá verificar la información de cada sección y ratificar su vigencia o incorporar las actualizaciones que correspondan. La renovación requiere definir un nuevo período de vigencia y otorgar nuevamente el consentimiento y la firma final.';document.querySelector('.lead').after(introduction);
    const contents=[...form.querySelectorAll('.section-content')];
    const domainSection=document.createElement('section');domainSection.className='form-section';const dc=document.createElement('div');dc.className='section-content';dc.innerHTML='<h2>Direcciones de correo y dominios autorizados</h2>';dc.append(document.querySelector('.email-setup-fieldset'));domainSection.append(dc);contents[3].closest('section').before(domainSection);
    wrap(contents[0],'organization','¿Ratifica la vigencia de los datos identificatorios de la organización?',summary(fields.organization));
    wrap(dc,'addresses','¿Ratifica la modalidad de correo y los dominios declarados para esta simulación?',addressSummary());
    wrap(contents[1],'authority','¿La persona identificada mantiene las facultades para autorizar esta simulación en nombre de la organización?',summary(fields.authority),'No, actualizar responsable');
    wrap(contents[2],'systems','¿Ratifica que las marcas, aplicaciones y sistemas declarados continúan en uso en la organización?',systemsSummary());
    const choices=wrap(contents[3],'recipient_data','¿Ratifica la vigencia de los datos y de la forma de uso de las cuentas incluidas?',roster());
    recipientChoices(contents[3],choices);
    wrap(contents[5],'purpose','¿Ratifica la finalidad declarada para esta nueva simulación?',summary(fields.purpose));
    const note=document.createElement('p');note.className='help';note.textContent='Establezca las fechas de inicio y finalización correspondientes a esta renovación. El período de la autorización anterior se presenta únicamente como referencia en la revisión final.';contents[4].querySelector('h2').after(note);
    renewalController={prepare,refreshBrandLogos,showDiff(){const doc=document.querySelector('#authorization-document');doc.classList.add('renewal-document');doc.insertAdjacentHTML('afterbegin',D.render(changes,period));doc.querySelectorAll('table').forEach(table=>{const scroll=document.createElement('div');scroll.className='renewal-document-table';scroll.tabIndex=0;scroll.setAttribute('role','region');scroll.setAttribute('aria-label','Detalle del instrumento de autorización');table.before(scroll);scroll.append(table);});}};
    // Prevent address-origin changes from enabling hidden editors through intake listeners.
    form.addEventListener('change',()=>{for(const [key,editor] of Object.entries(editors)){if(key!=='recipient_data')editor.disabled=decisions[key]!=='update';}syncRoster(false);});
    form.addEventListener('input',event=>{if(membershipEditor&&!membershipEditor.hidden&&event.target.closest('#participants,#shared-mailboxes'))renderMembership();});
    notice.innerHTML='<strong>Información registrada para su ratificación</strong><span>Verifique los datos y el alcance de cada sección antes de suscribir la nueva autorización.</span>';setupProgress();form.dataset.renewalReady='true';form.classList.remove('hidden');
  }catch(error){notice.textContent=error.message;form.classList.add('hidden');}
})();
