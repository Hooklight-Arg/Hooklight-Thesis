/* Persisted news, independent of page navigation and pending work. */
function createOperatorNotifications({api,context,escapeHtml}) {
  const E=escapeHtml,button=document.getElementById('notifications-button'),badge=document.getElementById('notifications-badge'),host=document.getElementById('request-notifications');
  let who='',epoch=0,timer=null,busy=false,items=[],unread=0;
  const identity=()=>context().user?.role==='platform_admin'?context().user.email+':platform_admin':'';
  function count(value){unread=value;badge.hidden=!value;badge.textContent=value>99?'99+':String(value);button.setAttribute('aria-label',value?`Notificaciones: ${value} no leídas`:'Notificaciones');}
  function reset(){epoch++;clearInterval(timer);timer=null;who='';items=[];busy=false;count(0);host.replaceChildren();}
  async function read(id,href=null){
    const version=epoch;
    try{const result=await api('/v1/operator/notifications/'+encodeURIComponent(id)+'/read',{method:'POST'});if(version!==epoch)return;count(result.unread_count);const item=items.find(i=>i.id===id);if(item)item.read_at=new Date().toISOString();render();if(href){document.getElementById('notifications-panel').hidden=true;button.setAttribute('aria-expanded','false');location.hash=href;}}
    catch(error){if(version===epoch&&error.name!=='AbortError')host.querySelector('[data-notification-status]').textContent=error.message;}
  }
  function render(){
    host.innerHTML=`${items.length?items.map(item=>`<article class="notification-item ${item.read_at?'':'unread'}"><a href="${E(item.href)}" data-notification-id="${E(item.id)}"><strong>${E(item.title)}</strong><span>${E(item.resource_name)}</span><small>${E(new Date(item.created_at).toLocaleString('es-AR'))} · ${item.read_at?'Leída':'No leída'}</small></a>${item.read_at?'':`<button class="text-button" type="button" data-read="${E(item.id)}">Marcar como leída</button>`}</article>`).join(''):'<p>No hay notificaciones recientes.</p>'}<p data-notification-status role="status"></p>`;
    host.querySelectorAll('[data-read]').forEach(b=>b.onclick=()=>read(b.dataset.read));
    host.querySelectorAll('[data-notification-id]').forEach(a=>a.onclick=e=>{e.preventDefault();read(a.dataset.notificationId,a.getAttribute('href'));});
  }
  async function refresh(){
    if(!who||busy||document.hidden)return;
    const version=epoch;busy=true;
    try{const result=await api('/v1/operator/notifications?limit=20');if(version!==epoch||who!==identity())return;items=result.items;count(result.unread_count);render();}
    catch(error){if(version===epoch&&error.name!=='AbortError'&&!document.getElementById('notifications-panel').hidden)host.textContent='No se pudo actualizar las notificaciones. Volvé a abrir la campana.';}
    finally{if(version===epoch)busy=false;}
  }
  function sync(){const current=identity();if(current===who)return;reset();who=current;button.hidden=!current;if(current){refresh();timer=setInterval(refresh,15000);}}
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
  button.addEventListener('click',()=>{if(who)refresh();});
  return {sync,reset,refresh};
}
