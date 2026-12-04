const test = require('node:test');
const assert = require('node:assert/strict');
const N = require('../../app/static/operator-navigation.js');

test('review priority combines real deadlines, waiting age and category with stable ties',()=>{
  const now=Date.parse('2026-10-21T15:00:00-03:00'),day=86400000;
  const item=(id,kind,days,deadline)=>({id,kind,name:id,waiting_since:new Date(now-days*day).toISOString(),review_deadline:deadline&&new Date(now+deadline*day).toISOString()});
  const rows=[item('new','organization',1),item('old','organization',8),item('urgent','revision',1,2),item('first','request',1,.1),item('tie','request',8),item('expired','request',0,-1)];
  assert.deepEqual(rows.sort((a,b)=>N.compareReview(a,b,now)).map(x=>x.id),['expired','first','urgent','tie','old','new']);
  assert.equal(N.reviewPriority({waiting_since:'missing'},now).age,null);
  assert.equal(N.reviewPriority({waiting_since:'missing'},now).label,'Sin apuro');
  assert.equal(N.reviewPriority({review_deadline:'2026-10-21'},now).label,'Urgente · vence en 9 h');
});

test('activity groups preserve every event including unknown actions and combine with dates and organizations',()=>{
  const rows=N.activityActions.map((action,index)=>({id:index,action,organization_id:'A',occurred_at:'2026-10-21T12:00:00-03:00'}));
  rows.push({id:'future',action:'future_server_action',organization_id:'A',occurred_at:'2026-10-21T12:00:00-03:00'});
  const groups=Object.keys(N.activityGroups),seen=groups.flatMap(group=>N.filterActivity(rows,{group,organization:'A',from:'2026-10-21',to:'2026-10-21'}));
  assert.equal(seen.length,rows.length);assert.equal(new Set(seen.map(x=>x.id)).size,rows.length);
  assert.equal(N.activityGroup('organization_approved'),'reviews');
  assert.equal(N.activityGroup('future_server_action'),'access');
});

test('activity groups calendar days across midnight rather than rounding elapsed hours',()=>{
  const now=new Date(2026,9,20,0,5),lateYesterday=new Date(2026,9,19,23,59);
  assert.equal(N.activityDate(lateYesterday.toISOString(),now).label,'Ayer');
  assert.equal(N.activityDate(new Date(2026,9,16,23,59).toISOString(),now).label,'Hace 4 días');
  assert.equal(N.activityDate(new Date(2026,9,20,0,1).toISOString(),now).label,'Hoy');
  assert.equal(N.activityDate('bad-date',now).label,'Fecha no disponible');
});

test('activity combines exact action and organization filters with inclusive local calendar dates',()=>{
  const event=(id,action,organization,day,hour,minute=0)=>({id,action,organization_id:organization,occurred_at:new Date(2026,9,day,hour,minute,59).toISOString()});
  const items=[event('end','approve_revision','A',20,23,59),event('start','approve_revision','A',20,0),event('other-org','approve_revision','B',20,12),event('other-action','reject_revision','A',20,12),event('before','approve_revision','A',19,23,59),event('after','approve_revision','A',21,0)];
  const original=JSON.stringify(items);
  assert.deepEqual(N.filterActivity(items,{action:'approve_revision',organization:'A',from:'2026-10-20',to:'2026-10-20'}).map(item=>item.id),['end','start']);
  assert.equal(JSON.stringify(items),original,'presentation filtering must not mutate source events');
  assert.deepEqual(N.filterActivity(items,{from:'2026-10-22'}),[]);
  assert.equal(N.filterActivity(items).length,items.length);
  assert.equal(N.filterActivity([{action:'approve_revision',resource:{organization_id:'A'},occurred_at:'invalid'}],{organization:'A'}).length,1);
  assert.equal(N.filterActivity([{occurred_at:'invalid'}],{to:'2026-10-20'}).length,0);
});
test('canonical routes share identity independent of source',()=>{
  for(const kind of ['organization','campaign','email','revision','intake']) {
    const resource={kind,id:'stable / id'};
    assert.deepEqual(N.route(N.href(resource)),{view:'resource',kind,id:resource.id,tab:''});
  }
});

test('activity combines exact campaign identity with accent-insensitive search',()=>{
  const items=[
    {id:'campaign',action:'campaign_created',organization_name:'Educación',resource:{kind:'campaign',id:'C',organization_id:'O',name:'Campaña de facturación'}},
    {id:'email',action:'create_email',organization_name:'Educación',resource:{kind:'email',id:'E',campaign_id:'C',organization_id:'O',name:'Factura pendiente'}},
    {id:'other',action:'create_email',organization_name:'Educación',resource:{kind:'email',id:'F',campaign_id:'D',organization_id:'O',name:'Factura pendiente'}}
  ];
  assert.deepEqual(N.filterActivity(items,{organization:'O',campaign:'C',query:'EDUCACION'}).map(e=>e.id),['campaign','email']);
  assert.deepEqual(N.filterActivity(items,{campaign:'C',query:'FACTURA PENDIENTE'}).map(e=>e.id),['email']);
  assert.deepEqual(N.filterActivity(items,{campaign:'E'}),[]);
});
test('hierarchy retains expected parents for backend validation',()=>{
  assert.deepEqual(N.route('#/organizations/A/campaigns/B/emails/E/revisions/R'),{view:'resource',kind:'revision',id:'R',tab:'',organization_id:'A',campaign_id:'B',email_id:'E'});
});
test('entrance opens the product hub without selecting a tenant; Simulator keeps its deep link',()=>{
  assert.deepEqual(N.route(''),{view:'hub'});
  assert.deepEqual(N.route('#/'),{view:'hub'});
  assert.deepEqual(N.route('#/global'),{view:'home'});
});

test('home only shows warnings for pending work and red for uncertain sending',()=>{
  assert.equal(N.homeAlert([]),null);
  assert.equal(N.homeAlert([{kind:'revision',state:'pending'}]).tone,'warning');
  assert.equal(N.homeAlert([{kind:'campaign',reason:'live_test_attention',state:'reserved'}]).tone,'warning');
  for(const state of ['failed_or_uncertain','accepted_unconfirmed'])assert.equal(N.homeAlert([{reason:'live_test_attention',state}]).tone,'error');
  assert.equal(N.homeAlert([],true).tone,'warning');
});

test('activity explains the historical action, email, immutable version and organization',()=>{
  const resource={kind:'revision',name:'Facturas pendientes EDEMSA · Revisión 1',organization_name:'Piedra Americana S.A.',metadata:{number:1,email_name:'Facturas pendientes EDEMSA',approval:{decision:'rejected'}}};
  const generated=N.activity({action:'generate_revision',resource});
  assert.equal(generated.label,'Versión generada');assert.equal(generated.subject,'Facturas pendientes EDEMSA');
  assert.equal(generated.detail,'Piedra Americana S.A.');assert.equal(generated.icon,'document');
  assert.equal(generated.before,'Versión 1 del correo ');assert.equal(generated.after,' generada');
  const approved=N.activity({action:'approve_revision',resource});
  assert.equal(approved.label,'Versión aprobada');assert.equal(approved.icon,'check');assert.equal(approved.tone,'success');
  assert.equal(approved.before,'Versión 1 del correo ');assert.equal(approved.after,' aprobada');
  const recipients=N.activity({action:'replace_recipients',resource:{kind:'email',name:'Facturas pendientes EDEMSA',organization_name:'Piedra Americana S.A.',metadata:{campaign_name:'Concientización - Piedra Americana S.A.'}}});
  assert.equal(recipients.before,'Destinatarios del correo ');assert.equal(recipients.after,' actualizados');assert.equal(recipients.detail,'Piedra Americana S.A.');
});

test('selection, scheduling and activation never claim a completed delivery',()=>{
  for(const action of ['select_execution','confirm_schedule','activate_manifest_execution','live_test_send_explicitly_confirmed']){
    const activity=N.activity({action});assert.ok(!/enviado|entregado|completad/i.test(activity.label));
  }
  assert.equal(N.activity({action:'replace_recipients'}).icon,'people');
  assert.equal(N.activity({action:'confirm_schedule'}).icon,'calendar');
  assert.equal(N.activity({action:'request_correction'}).icon,'edit');
  assert.equal(N.activity({action:'reject_revision'}).tone,'error');
});

test('organization lifecycle audit actions retain the historical action and company',()=>{
  const resource={kind:'organization',name:'Empresa Demo',organization_name:'Empresa Demo'};
  for(const [action,label,icon,tone] of [
    ['organization_archive','Organización archivada','archive','warning'],
    ['organization_restore','Organización restaurada','restore','success'],
    ['organization_trash','Organización movida a la antigua Papelera','archive','warning'],
    ['organization_purge','Organización oculta por la baja anterior del panel','archive','warning']]){
    for(const value of [resource,null]){
      const result=N.activity({action,organization_name:'Empresa Demo',resource:value});
      assert.equal(result.label,label);assert.equal(result.icon,icon);assert.equal(result.tone,tone);
      assert.equal(result.before,label);assert.equal(result.subject,'');assert.equal(result.detail,'Empresa Demo');
      assert.ok(result.parts.some(part=>part.type==='action'),action+' keeps its historical action emphasized');
    }
  }
});

test('activity identifies targets, counts and historical outcomes without inventing delivery',()=>{
  const company='Empresa Demo';
  const campaign={kind:'campaign',name:'Octubre',organization_name:company,state:'completed'};
  const email={kind:'email',name:'Recibo',organization_name:company};
  const revision={kind:'revision',name:'Recibo · Revisión 2',organization_name:company,metadata:{number:2,email_name:'Recibo',approval:{decision:'rejected'}}};
  const cases=[
    ['create_email','campaign_email',email,{},'Correo «Recibo» creado'],
    ['campaign_created','campaign',campaign,{},'Campaña «Octubre» creada'],
    ['approve_revision','campaign_email_revision',revision,{},'Versión 2 del correo «Recibo» aprobada'],
    ['reject_revision','campaign_email_revision',revision,{},'Versión 2 del correo «Recibo» rechazada'],
    ['replace_recipients','campaign_email',email,{recipient_count:12},'Destinatarios del correo «Recibo» actualizados · 12 destinatarios'],
    ['replace_recipients','campaign_email',email,{recipient_count:0},'Destinatarios del correo «Recibo» actualizados · lista vacía'],
    ['confirm_schedule','campaign_manifest_schedule',campaign,{},'Programación de la campaña «Octubre» confirmada'],
    ['deselect_execution','campaign_execution_selection',campaign,{},'Selección de envío de la campaña «Octubre» retirada'],
    ['campaign_drafts_approved','campaign',campaign,{draft_count:3},'Borradores de la campaña «Octubre» aprobados · 3 borradores'],
    ['campaign_drafts_generated','campaign',campaign,{persisted:2},'Borradores de la campaña «Octubre» generados · 2 borradores'],
    ['campaign_drafts_generated','campaign',campaign,{persisted:0},'Generación de borradores sin cambios · «Octubre»'],
    ['campaign_deactivated','campaign',campaign,{},'Campaña «Octubre» pausada'],
    ['campaign_results_closed_successfully','campaign',campaign,{stopped_deliveries:2},'Resultados de la campaña «Octubre» cerrados · 2 envíos detenidos'],
    ['workbook_conflict_resolved','company_system',null,{choice:'excel'},'Versión de Excel elegida para sincronizar'],
    ['guard_disabled','guard_authorization',null,{},'Guard deshabilitado para analizar correos'],
    ['system_approved','company_system',null,{},'Sistema aprobado'],
    ['intake_rejected','intake_submission',null,{},'Solicitud rechazada'],
    ['rename_organization','organization',null,{previous_name:'Antes',name:'Después'},'Organización renombrada · «Antes → Después»'],
    // The parent campaign is a navigation destination, not the email/system title.
    ['create_email','campaign_email',campaign,{},'Correo creado'],
    ['system_rejected','company_system',campaign,{},'Sistema rechazado'],
    ['approve_revision','campaign_email_revision',null,{},'Versión aprobada'],
  ];
  for(const [action,resource_type,resource,event_context,expected] of cases){
    const value=N.activity({action,resource_type,resource,event_context,organization_name:company});
    assert.equal(value.before+(value.subject?'«'+value.subject+'»':'')+value.after,expected,action);
    assert.equal(value.detail,company);
  }
  for(const action of N.activityActions){
    const value=N.activity({action,organization_name:company});
    assert.ok(value.label.length>0&&!/Actividad de|Acción registrada/.test(value.label),action);
    assert.ok(['info','success','warning','error'].includes(value.tone));
    assert.ok(value.parts.some(part=>part.type==='action'),action+' has an emphasized action');
    assert.equal(value.parts.map(part=>part.text).join(''),value.before+value.after);
  }
  const named=N.activity({action:'create_email',resource:{...email,name:'Informe aprobado y archivado'}});
  assert.deepEqual(named.parts.filter(part=>part.type==='action').map(part=>part.text),['creado']);
  assert.equal(named.parts.find(part=>part.type==='subject').text,'«Informe aprobado y archivado»');
  const unknown=N.activity({action:'new_future_action',resource_type:'campaign_email',resource:email});
  assert.equal(unknown.before,'Acción registrada en el correo · ');
  assert.equal(unknown.subject,'Recibo');assert.equal(unknown.icon,'email');
});

test('home shortcuts resolve to read-only metrics and recipient selectors',()=>{
  assert.deepEqual(N.route('#/metrics'),{view:'metrics'});
  assert.deepEqual(N.route('#/recipients'),{view:'recipients'});
  assert.equal(N.href({kind:'campaign',id:'C'},'monitoring'),'#/campaigns/C?tab=monitoring');
  assert.equal(N.href({kind:'organization',id:'O'},'recipients'),'#/organizations/O?tab=recipients');
});
test('unknown paths and tabs fail closed',()=>{for(const path of ['#/bogus','#/campaigns/C?tab=send','#/organizations/A/emails/E','#/sections/send']) assert.throws(()=>N.route(path));});
test('human title and conservative legacy fallback',()=>{
  assert.equal(N.human({kind:'campaign',name:'Concientización Octubre'}),'Concientización Octubre');
  assert.equal(N.human({kind:'campaign',name:'campaign-abcdef12-1212'}),'Campaña anterior sin nombre');
  assert.equal(N.human({kind:'email',name:null}),'Correo anterior sin título');
});
test('UX destinations preserve internal global alias and expose Local/Live without token data',()=>{
  assert.deepEqual(N.route('#/global'),{view:'home'});
  assert.deepEqual(N.route('#/local'),{view:'local'});
  assert.deepEqual(N.route('#/live'),{view:'live'});
  assert.equal(N.human({kind:'revision',name:'Correo · Revisión 7',metadata:{number:7}}),'Versión 7');
  assert.equal(N.human({kind:'campaign',name:'HOOKLIGHT LIVE TEST LOCAL · c73b9523'}),'Campaña anterior sin nombre');
  assert.equal(N.human({kind:'campaign',name:'QA-live-xxxx'}),'Campaña anterior sin nombre');
});
