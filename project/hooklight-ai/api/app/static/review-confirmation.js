(() => {
  const token=location.pathname.split('/').pop();
  const action=new URLSearchParams(location.search).get('action')||'approved';
  document.querySelector('#confirm').onclick=async()=>{
    const button=document.querySelector('#confirm');button.disabled=true;
    try{
      const response=await fetch('/reviews/confirm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token,action,notes:document.querySelector('#notes').value||null})});
      const result=await response.json();
      document.querySelector('#status').textContent=result.message||result.detail||'No se pudo registrar la decisión.';
      if(!response.ok)button.disabled=false;
    }catch(error){document.querySelector('#status').textContent='No se pudo registrar la decisión. Intentá nuevamente.';button.disabled=false;}
  };
})();
