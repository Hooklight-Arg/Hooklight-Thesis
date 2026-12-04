const test=require('node:test');
const assert=require('node:assert/strict');
const S=require('../../../../web/plan-state.js');

test('URL preserves audience, size and selected products through a reload',()=>{
  for(const state of [
    {aud:'persona',plan:'plus'}, {aud:'persona',plan:'sueltos',productos:['verify','guard']},
    {aud:'empresa',tramo:50,productos:['guard','academy']},
    {aud:'empresa',plan:'pro',tramo:135}, {aud:'partner',plan:'reseller'},
  ]) assert.deepEqual(S.read(new URL(S.href(state),'https://example.test')),S.normalize(state));
});
test('invalid query values cannot select unsupported products or redirect elsewhere',()=>{
  const s=S.read(new URL('https://example.test/planes?aud=empresa&tramo=-5&productos=guard,guard,../../x,simulation&redirect=https://other.test'));
  assert.deepEqual(s,{aud:'empresa',plan:'sueltos',tramo:10,productos:['guard','simulator']});
  assert.match(S.href(s),/^\/planes\?/);
});
test('personal mini-plans stay fixed at one and never become enterprise packs',()=>{
  const s=S.read(new URL('https://example.test/?contact=verify&addons={"verify_pack_30":99,"guard_pack_60":2}'));
  const params=S.contactParams(s);
  assert.deepEqual(JSON.parse(params.get('addons')),{verify_pack_30:1,guard_pack_60:1});
  assert.equal(params.has('company_size'),false);
  assert.equal(S.contactParams({aud:'persona',plan:'free'}).has('contact'),false);
});
test('company and partner contacts reuse the existing intents with exact context',()=>{
  const company=S.contactParams({aud:'empresa',tramo:50,productos:['guard','academy']});
  assert.equal(company.get('company_products'),'guard,academy');
  assert.equal(company.get('company_size'),'50');
  assert.equal(company.has('addons'),false);
  assert.equal(S.contactParams({aud:'empresa',tramo:135,plan:'pro'}).get('pro_size'),'135');
  assert.equal(S.contactParams({aud:'partner',plan:'reseller'}).get('contact'),'partner_reseller');
});
const data={plans:[{code:'free',name:'Gratis',price_usd:0},{code:'plus',name:'Plus',price_usd:10}],
  addons:[{code:'verify_pack_30',name:'Verify',quota:30,product_code:'verify',price_usd:5},
    {code:'guard_pack_60',name:'Guard',quota:60,product_code:'guard',price_usd:6}],
  partners:[{code:'referred',name:'Referido',price_usd:0,commission_percent:30,pays_console:false},
    {code:'reseller',name:'Revendedor',price_usd:19,commission_percent:50,pays_console:true}]};
test('Plus recommendation and totals use catalog prices',()=>{
  const state={aud:'persona',productos:['verify','guard']};
  assert.equal(S.summary(state,data).price,11);
  assert.equal(S.summary(state,data).advice.name,'Plus');
  assert.equal(S.summary(state,{...data,plans:[{code:'plus',name:'Plus',price_usd:12}]}).advice,null);
  assert.equal(S.summary(state,{...data,currentPlan:'plus'}).advice,null);
  assert.equal(S.summary({aud:'persona',productos:['verify']},data).advice,null);
});
test('company summary uses the same quote and savings as the Pro banner',()=>{
  const company={personas:50,pro_price_usd:49,team_label:'11–50 empleados',contact_required:false,
    products:[{code:'guard',name:'Guard',price_usd:14},{code:'academy',name:'Academy',price_usd:12}],
    comparison:{standalone_total_usd:70,savings_percent:30}};
  const state={aud:'empresa',tramo:50,productos:['guard','academy']};
  const model=S.summary(state,{company});
  assert.equal(model.price,26);
  assert.equal(model.advice,null);
  assert.deepEqual(model.comparison,company.comparison);
  assert.equal(S.summary(state,{company:{...company,pro_price_usd:25}}).advice.name,'Pro');
  assert.equal(S.summary({...state,tramo:100},{company}).ready,false);
  assert.equal(S.summary(state,{company:{...company,contact_required:true,comparison:null}}).price,null);
});
test('partner summary reads current fees and commissions instead of literal prices',()=>{
  assert.equal(S.summary({aud:'partner',plan:'reseller'},data).price,19);
  const model=S.summary({aud:'partner',plan:'reseller'},{partners:[{...data.partners[1],price_usd:23,commission_percent:55}]});
  assert.equal(model.price,23);
  assert.ok(model.details.includes('55% de comisión'));
  assert.equal(S.summary({aud:'partner',plan:'referred'},data).price,0);
});
