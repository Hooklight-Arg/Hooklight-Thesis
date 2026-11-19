/* Account access inside existing Verify/Academy pages. No product page duplication. */
(function(){
 const base=document.querySelector('meta[name=hooklight-api-base]')?.content||(['127.0.0.1','localhost'].includes(location.hostname)&&location.port==='8765'?'http://127.0.0.1:8010':location.origin);
 const guardPage=document.querySelector('[data-guard-access]');
 const guestCopy=guardPage?'Iniciá sesión para consultar si tu cuenta tiene acceso a Guard.':'Verificación Gratis está disponible sin cuenta. Para usar tu plan, iniciá sesión.';
 const key='hooklight_product_token',E=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let token=sessionStorage.getItem(key),user=null,ent=null,epoch=0;
 const host=document.createElement('section');host.className='product-plan-access';
 host.innerHTML='<details><summary>Usar mi plan de Hooklight</summary><p data-product-identity>Verificación Gratis está disponible sin cuenta. Para usar tu plan, iniciá sesión.</p><form data-product-login hidden><label>Correo<input name="email" type="email" required autocomplete="username"></label><label>Contraseña<input name="password" type="password" required autocomplete="current-password"></label><button class="button button-primary" type="submit">Ingresar</button></form><label data-product-context-label hidden>Cuenta u organización<select data-product-context></select></label><button class="button button-light" data-product-logout type="button" hidden>Cerrar sesión</button><p data-product-auth-status role="status" aria-live="polite"></p></details>';
 const support=document.createElement('aside');support.className='team-support-banner';support.hidden=true;
 support.innerHTML='<span aria-hidden="true">⚠</span><strong role="status"></strong><button type="button">Volver a Equipo Hooklight</button>';
 host.prepend(support);
 document.querySelector('.detail-breadcrumb').insertAdjacentElement('afterend',host);
 const at=selector=>host.querySelector(selector),form=at('[data-product-login]'),feedback=at('[data-product-auth-status]');
 async function call(path,options={}){
  const r=await fetch(base+path,{...options,headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{}),...(options.headers||{})}});
  const value=await r.json().catch(()=>({}));
  if(!r.ok){if(r.status===401&&token){token=null;user=null;ent=null;sessionStorage.removeItem(key);epoch++;form.hidden=false;at('[data-product-context-label]').hidden=true;at('[data-product-logout]').hidden=true;host.querySelector('details').open=true;}throw new Error(typeof value.detail==='string'?value.detail:'No se pudo completar la solicitud.');}
  return value;
 }
 function store(result){token=result.access_token;sessionStorage.setItem(key,token);epoch++;}
 const internalId='5241b34f-8cf7-5b66-8066-86ea741e0280';
 async function refresh(){
  user=token?await call('/v1/auth/me'):null;ent=user?await call('/v1/entitlements/me'):null;
  if(user&&!user.support&&user.organization_id!==internalId){const options=await call('/v1/subscriber/contexts');if(options.internal){store(await call('/v1/auth/context/internal-products',{method:'POST'}));user=await call('/v1/auth/me');ent=await call('/v1/entitlements/me');}}
  form.hidden=!!user||!capabilities.local_login_enabled;at('[data-product-logout]').hidden=!user;at('[data-product-context-label]').hidden=true;
  const clientSupport=user?.support===true;
  support.hidden=!clientSupport;
  support.querySelector('strong').textContent=clientSupport?`Modo soporte · Estás viendo el plan de ${user.organization_name} · Tu uso no descuenta ni cuenta para el cliente`:'';
  at('[data-product-identity]').textContent=user?(user.organization_id===internalId?user.organization_name:`${user.email} · ${user.organization_name||'Mi cuenta'} · ${ent.plan?.name||'Elegí una cuenta con plan'}`):guestCopy;
  if(guardPage){
   guardPage.hidden=!user;
   if(user){
    try{
     const status=await call('/v1/guard/status');
     if(status.available)guardPage.textContent='Podés usar Guard. Iniciá sesión con esta cuenta en la extensión de Chrome.';
     else if(status.campaign_active)guardPage.textContent='Guard está en pausa mientras tu organización realiza una simulación.';
     else guardPage.textContent='Tu cuenta no tiene acceso a Guard.';
    }
    catch(e){guardPage.textContent=e.message;}
   }
  }
  if(user){const contexts=await call('/v1/subscriber/contexts');const options=contexts.organizations;
   if(user.organization_id&&user.organization_id!==internalId&&!options.some(o=>o.organization_id===user.organization_id))options.push({organization_id:user.organization_id,organization_name:user.organization_name});
   if(contexts.internal||contexts.personal||options.length){const select=at('[data-product-context]');select.dataset.team=String(contexts.internal);at('[data-product-context-label]').hidden=false;select.innerHTML='<option value="">Elegí una cuenta</option>'+(contexts.internal?`<option value="internal" ${user.organization_id===internalId?'selected':''}>${E(contexts.team_name)}</option>`:'')+(contexts.personal&&!contexts.internal?`<option value="personal" ${!user.organization_id?'selected':''}>Mi cuenta personal</option>`:'')+options.map(o=>`<option value="${E(o.organization_id)}" ${o.organization_id===user.organization_id?'selected':''}>${E(o.organization_name)}</option>`).join('');}
  }
 }
 let capabilities={local_login_enabled:false};
 const ready=(async()=>{const response=await fetch(base+'/v1/auth/capabilities');if(!response.ok)throw new Error('No se pudo comprobar el acceso a Hooklight.');capabilities=await response.json();try{await refresh();}catch(e){if(token)throw e;await refresh();}if(!capabilities.local_login_enabled&&!user)feedback.textContent='Si necesitás acceder con tu cuenta, escribinos.';})();
 form.onsubmit=async event=>{event.preventDefault();const button=form.querySelector('button');button.disabled=true;feedback.textContent='Ingresando…';
  try{store(await call('/v1/auth/local-login',{method:'POST',body:JSON.stringify({email:form.elements.email.value,password:form.elements.password.value,context:'products'})}));await refresh();feedback.textContent='Sesión iniciada. El acceso se aplica según el plan de la cuenta elegida.';dispatchEvent(new Event('hooklight-product-context'));}
  catch(e){feedback.textContent=e.message;}finally{form.elements.password.value='';button.disabled=false;}
 };
 async function change(value){const select=at('[data-product-context]');if(!value||select.disabled)return;select.disabled=true;support.querySelector('button').disabled=true;feedback.textContent='Cambiando cuenta…';try{const context=value==='internal'?'internal-products':value==='personal'?'personal':null;const route=context?'/v1/auth/context/'+context:select.dataset.team==='true'?'/v1/auth/context/team-support':'/v1/auth/organization';store(await call(route,{method:'POST',...(context?{}:{body:JSON.stringify({organization_id:value})})}));await refresh();feedback.textContent='Cuenta actualizada.';dispatchEvent(new Event('hooklight-product-context'));}catch(e){select.value=user?.organization_id===internalId?'internal':user?.organization_id||'personal';feedback.textContent=e.message;}finally{select.disabled=false;support.querySelector('button').disabled=false;}}
 at('[data-product-context]').onchange=event=>change(event.currentTarget.value);
 support.querySelector('button').onclick=()=>change('internal');
 at('[data-product-logout]').onclick=async()=>{token=null;user=null;ent=null;epoch++;sessionStorage.removeItem(key);await refresh();feedback.textContent='Sesión cerrada.';dispatchEvent(new Event('hooklight-product-context'));};
 window.HooklightProductAccess={ready,state:()=>({user,ent}),async request(path,options={}){
   await ready;const initial=epoch;if(user){const fresh=await call('/v1/entitlements/me');if(initial!==epoch)throw new DOMException('La cuenta cambió.','AbortError');ent=fresh;}const product=path.includes('/academy/')?'academy':'verify';
   if(product==='academy'&&!user)throw new Error('Ingresá con una cuenta cuyo plan incluya Academy.');
   if(user&&!ent.products.includes(product))throw new Error('El plan de esta cuenta no incluye este producto. Elegí otra cuenta autorizada o consultá a la administración.');
   if(product==='academy')path=path.replace('/v1/academy/path','/v1/subscriber/academy/path').replace('/v1/academy/lessons/','/v1/subscriber/academy/lessons/');
   if(product==='verify'&&path.endsWith('/quota')&&user?.support){const result=await call(path,options);return {...result,support:true};}
   const current=epoch,result=await call(path,options);if(current!==epoch)throw new DOMException('La cuenta cambió.','AbortError');return product==='verify'&&user?.support&&result.quota?{...result,quota:{...result.quota,support:true}}:result;
 }};
 ready.catch(e=>feedback.textContent=e.message);
})();
