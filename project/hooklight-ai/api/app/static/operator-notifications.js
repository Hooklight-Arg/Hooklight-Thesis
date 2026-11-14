/* Persisted news, independent of page navigation and pending work. */
function createNotificationList(host, escapeHtml, {productFilters=true}={}) {
  const E = escapeHtml;
  const products = {simulator:'Simulator',guard:'Guard',verify:'Verify',academy:'Academy',partner:'Partner',system:'Sistema'};
  const selected = new Set();
  const normalize = value => String(value ?? '').normalize('NFD').replace(/\p{M}/gu,'').toLocaleLowerCase('es-AR');
  const date = new Intl.DateTimeFormat('es-AR',{dateStyle:'short',timeStyle:'short',timeZone:'America/Argentina/Buenos_Aires'});
  let items = [], open, mark;

  host.innerHTML = `<div class="notification-tools"><label>Buscar notificaciones
    <input type="search" placeholder="Título u organización"></label>
    <div class="notification-filters" role="group" aria-label="Filtrar por producto" ${productFilters?'':'hidden'}>
    <button type="button" data-category="all" aria-pressed="true">Todos</button>
    ${Object.entries(products).map(([code,label])=>
      `<button type="button" data-category="${code}" aria-pressed="false">${label}</button>`).join('')}
    </div></div><div class="notification-list"></div><p data-notification-status role="status"></p>`;
  const input=host.querySelector('input');
  const list=host.querySelector('.notification-list');
  const buttons=[...host.querySelectorAll('[data-category]')];
  function draw() {
    const query=normalize(input.value.trim());
    const matches=items.filter(item=>(!selected.size||selected.has(item.product))&&
      normalize(item.title+' '+(item.resource_name||'')).includes(query));
    list.innerHTML=matches.length?matches.map(item=>{
      const stamp=item.created_at&&date.format(new Date(item.created_at));
      const main=`<strong>${E(item.title)}</strong>${item.resource_name?`<span>${E(item.resource_name)}</span>`:''}`;
      return `<article class="notification-item ${mark&&!item.read_at?'unread':''}" data-product="${item.product}">
        <span class="notification-product">${products[item.product]}</span>${stamp?` <small>${E(stamp)}</small>`:''}
        ${item.href?`<a href="${E(item.href)}" data-open-notification="${E(item.id)}">${main}</a>`:`<div>${main}</div>`}
        ${mark&&!item.read_at?`<button class="text-button" type="button" data-read="${E(item.id)}">Marcar como leída</button>`:''}
        </article>`;
    }).join(''):`<p>${items.length?'No hay notificaciones para esta búsqueda.':'No hay notificaciones recientes.'}</p>`;
  }
  for(const button of buttons)button.onclick=()=>{
    const code=button.dataset.category;
    if(code==='all')selected.clear();
    else if(selected.has(code))selected.delete(code);
    else selected.add(code);
    for(const option of buttons)option.setAttribute('aria-pressed',
      option.dataset.category==='all'?!selected.size:selected.has(option.dataset.category));
    draw();
  };
  input.oninput=draw;
  list.onclick=event=>{
    const link=event.target.closest('[data-open-notification]');
    if(link&&open&&!event.ctrlKey&&!event.metaKey&&!event.shiftKey&&!event.altKey){
      event.preventDefault();
      open(link.dataset.openNotification,link.getAttribute('href'));
    }
    const read=event.target.closest('[data-read]');
    if(read)mark?.(read.dataset.read);
  };
  return {
    update(rows, actions={}) {
      items=rows.map(item=>({...item,product:Object.hasOwn(products,item.product)?item.product:'system'}));
      open=actions.open;
      mark=actions.mark;
      draw();
    },
    status(text) {host.querySelector('[data-notification-status]').textContent=text;},
  };
}

function createOperatorNotifications({api,context,escapeHtml}) {
  const button=document.getElementById('notifications-button'),badge=document.getElementById('notifications-badge'),host=document.getElementById('request-notifications');
  const list=createNotificationList(host,escapeHtml);
  let who='',epoch=0,timer=null,busy=false,items=[],unread=0;
  const identity=()=>context().user?.role==='platform_admin'?context().user.email+':platform_admin':'';
  function count(value){unread=value;badge.hidden=!value;badge.textContent=value>99?'99+':String(value);button.setAttribute('aria-label',value?`Notificaciones: ${value} no leídas`:'Notificaciones');}
  function reset(){epoch++;clearInterval(timer);timer=null;who='';items=[];busy=false;count(0);list.update([]);list.status('');}
  async function read(id,href=null){
    const version=epoch;
    try{const result=await api('/v1/operator/notifications/'+encodeURIComponent(id)+'/read',{method:'POST'});if(version!==epoch)return;count(result.unread_count);const item=items.find(i=>i.id===id);if(item)item.read_at=new Date().toISOString();render();if(href){document.getElementById('notifications-panel').hidden=true;button.setAttribute('aria-expanded','false');location.hash=href;}}
    catch(error){if(version===epoch&&error.name!=='AbortError')list.status(error.message);}
  }
  function render(){
    list.update(items,{open:read,mark:read});
    list.status('');
  }
  async function refresh(){
    if(!who||busy||document.hidden)return;
    const version=epoch;busy=true;
    try{const result=await api('/v1/operator/notifications?limit=20');if(version!==epoch||who!==identity())return;items=result.items;count(result.unread_count);render();}
    catch(error){if(version===epoch&&error.name!=='AbortError'&&!document.getElementById('notifications-panel').hidden)list.status('No se pudieron actualizar las notificaciones. Volvé a abrir la campana.');}
    finally{if(version===epoch)busy=false;}
  }
  function sync(){const current=identity();if(current===who)return;reset();who=current;button.hidden=!current;if(current){refresh();timer=setInterval(refresh,15000);}}
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
  button.addEventListener('click',()=>{if(who)refresh();});
  return {sync,reset,refresh};
}
