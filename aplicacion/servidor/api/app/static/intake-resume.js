const recoveryStatus = document.querySelector('#recovery-status');
async function recoveryRequest(action,payload) {
  const response = await fetch('/intake/drafts/'+action,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  let result;
  try { result = await response.json(); }
  catch (_) { throw new Error('El servidor no pudo confirmar la operación. Intente nuevamente sin cerrar el formulario.'); }
  if (!response.ok) throw new Error(typeof result.detail==='string' ? result.detail : 'Revise los campos e intente nuevamente.');
  return result;
}
document.querySelector('#resume-form').onsubmit = async event => {
  event.preventDefault(); const button = event.submitter; button.disabled = true;
  try {
    const code=document.querySelector('#resume-code').value.trim();
    await recoveryRequest('resume',{code});
    // Explicit handoff also works when localStorage is blocked. Intake removes
    // the fragment immediately and validates it before showing metadata.
    location.href='/intake/#draft='+encodeURIComponent(code);
  }
  catch(error) { recoveryStatus.textContent = error.message; button.disabled = false; }
};
document.querySelector('#recover-form').onsubmit = async event => {
  event.preventDefault(); const button = event.submitter; button.disabled = true;
  try { const result = await recoveryRequest('recover',{organization:document.querySelector('#recover-organization').value.trim(),email:document.querySelector('#recover-email').value.trim()}); recoveryStatus.textContent=result.message; }
  catch(error) { recoveryStatus.textContent=error.message; }
  finally { button.disabled=false; }
};
