/* Declared workplaces. Never read consent addresses or event geolocation. */
window.HooklightSites = {
  init({form,locations,countrySelect,provinceSelect,departmentSelect}) {
    const host=document.querySelector('#additional-sites'),firstName=document.querySelector('#primary-site-name');
    const locality=document.querySelector('#locality'),mode=document.querySelector('#multiple-sites');
    let firstId=crypto.randomUUID(),extra=[],multiple=false;
    const newSite=()=>({id:crypto.randomUUID(),name:'',country:'',province:'',department:'',locality:''});
    const safeId=value=>typeof value==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value)?value:crypto.randomUUID();
    const first=()=>({id:firstId,name:multiple?firstName.value.trim():'Sede principal',country:countrySelect.value,province:provinceSelect.value,department:departmentSelect.value,locality:locality.value.trim()});
    const sites=()=>[first(),...(multiple?extra:[])];
    const label=s=>s.name||'Sede sin nombre';
    function refresh(card=null,selected=null) {
      const all=sites(),many=all.length>1;
      for(const field of (card||form).querySelectorAll('[data-field="site_id"]')) {
        const previous=selected??field.value;
        field.replaceChildren(new Option('Elegí una sede',''),...all.map(s=>new Option(label(s),s.id)));
        field.value=many?(all.some(s=>s.id===previous)?previous:''):all[0].id;
        field.required=many;field.closest('label').hidden=!many;
        let auto=field.closest('.grid').querySelector('.site-automatic');
        if(!auto){auto=document.createElement('p');auto.className='site-automatic field-help full';field.closest('.grid').append(auto);}
        auto.hidden=many;auto.textContent=`Sede asignada: ${label(all[0])}`;
      }
      document.querySelector('#sites-error').textContent='';
    }
    function fill(select,values,value){select.replaceChildren(new Option('Elegí una opción',''),...values.map(v=>new Option(v,v)));if(value&&!values.includes(value))select.add(new Option(value,value));select.value=value||'';}
    function render() {
      host.replaceChildren();firstName.closest('label').hidden=!multiple;firstName.required=multiple;
      mode.querySelector(`[value="${multiple?'yes':'no'}"]`).checked=true;
      document.querySelector('#add-site').hidden=!multiple;
      if(multiple)extra.forEach((site,index)=>{
        const card=document.createElement('article');card.className='organization-site';
        card.innerHTML='<div class="card-heading"><strong></strong><button class="remove" type="button">Eliminar sede</button></div><div class="grid two"><label>Nombre de la sede <span class="required">*</span><input data-site-field="name" maxlength="120" required></label><label>País <span class="required">*</span><select data-site-field="country" required></select></label><label>Provincia, estado o región <span class="required">*</span><select data-site-field="province" required></select></label><label>Departamento <span class="required">*</span><input data-site-field="department" required maxlength="120" list="site-departments-'+site.id+'"><datalist id="site-departments-'+site.id+'"></datalist></label><label>Localidad <span class="required">*</span><input data-site-field="locality" required maxlength="120" autocomplete="off"></label></div>';
        card.querySelector('strong').textContent=`Sede ${index+2}`;
        const country=card.querySelector('[data-site-field="country"]'),province=card.querySelector('[data-site-field="province"]');
        fill(country,Object.keys(locations),site.country);fill(province,Object.keys(locations[site.country]||{}),site.province);
        const departments=()=>card.querySelector('datalist').replaceChildren(...(locations[site.country]?.[site.province]||[]).filter(v=>v!=='Otro').map(v=>new Option(v,v)));
        departments();
        for(const input of card.querySelectorAll('input'))input.value=site[input.dataset.siteField]||'';
        card.addEventListener('input',event=>{const key=event.target.dataset.siteField;if(key){site[key]=event.target.value;refresh();}});
        country.addEventListener('change',()=>{site.country=country.value;site.province='';site.department='';site.locality='';fill(province,Object.keys(locations[site.country]||{}),'');card.querySelector('[data-site-field="department"]').value='';card.querySelector('[data-site-field="locality"]').value='';departments();});
        province.addEventListener('change',()=>{site.province=province.value;site.department='';site.locality='';card.querySelector('[data-site-field="department"]').value='';card.querySelector('[data-site-field="locality"]').value='';departments();});
        card.querySelector('button').hidden=extra.length<=1;
        card.querySelector('button').onclick=()=>{if([...form.querySelectorAll('[data-field="site_id"]')].some(s=>s.value===site.id)){document.querySelector('#sites-error').textContent='Reasigná los destinatarios de esta sede antes de eliminarla.';return;}extra=extra.filter(s=>s.id!==site.id);render();};
        host.append(card);
      });
      refresh();
    }
    mode.addEventListener('change',event=>{
      if(event.target.value==='no'&&multiple&&!confirm('¿Usar una sola sede? Todos los destinatarios se asignarán a Sede principal. Las otras sedes se conservarán en el borrador hasta que confirmes el formulario.')){mode.querySelector('[value="yes"]').checked=true;return;}
      multiple=event.target.value==='yes';if(multiple&&!extra.length)extra.push(newSite());
      form.querySelectorAll('[data-field="site_id"]').forEach(s=>{s.value='';});render();
    });
    firstName.addEventListener('input',()=>refresh());
    for(const field of [countrySelect,provinceSelect,departmentSelect])field.addEventListener('change',()=>{locality.value='';});
    document.querySelector('#add-site').onclick=()=>{extra.push(newSite());render();};
    function restore(value,isMultiple=value?.length>1){if(!value?.length)return;firstId=safeId(value[0].id);firstName.value=value[0].name||'';locality.value=value[0].locality||'';multiple=isMultiple;extra=value.slice(1).map(s=>({...s,id:safeId(s.id)}));render();}
    function resolveImported(rows){
      const all=sites();return rows.map(row=>{if(all.length===1)return {...row,site_id:all[0].id};
        const matches=all.filter(s=>s.name.trim().toLocaleLowerCase()===String(row.site_name||'').trim().toLocaleLowerCase());
        const site_id=all.some(s=>s.id===row.site_id)?row.site_id:matches.length===1?matches[0].id:null;
        if(!site_id)throw new Error(`Fila ${row.source_row||'?'}: completá la columna Sede con uno de los nombres cargados.`);
        return {...row,site_id};});
    }
    render();
    return {sites,refresh,restore,resolveImported,snapshot:()=>({sites:[first(),...extra],multipleSites:multiple}),name:id=>label(sites().find(s=>s.id===id)||{name:'Sin informar'})};
  }
};
