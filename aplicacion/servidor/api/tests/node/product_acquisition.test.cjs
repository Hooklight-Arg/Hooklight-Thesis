const {test} = require('node:test');
const assert = require('node:assert/strict');
const {describe} = require('../../../../web/product-acquisition.js');
const store = 'https://chromewebstore.google.com/detail/'+'a'.repeat(32);
const account = (code='free', products=['verify', 'guard'], used=false) => ({user: {user_id:'one'}, ent: {
  plan: {code, name:code}, products, usage:{verify:{has_used:used}, simulation:{has_used:used}},
}});
const quota = {limit:3, remaining:3, window_hours:168};
const guard = (has_used, extra={}) => ({guard:{has_used, available:true, permission_enabled:true, campaign_active:false, quota, ...extra}});

test('Guard opens the store only for a confirmed entitled account, then Gmail after actual use', () => {
  assert.equal(describe('guard', null).primary.intent, 'signup');
  assert.equal(describe('guard', account(), guard(false), {guard_install_url:store}).primary.href, store);
  const used = describe('guard', account(), guard(true), {guard_install_url:store});
  assert.equal(used.primary.href, 'https://mail.google.com/');
  assert.match(used.status, /Ya la tenés/);
  assert.equal(used.steps.length, 0);
  assert.notEqual(describe('guard', account('free', []), guard(false), {guard_install_url:store}).primary.href, store);
});
test('unknown state and unsafe install URLs never claim installed access', () => {
  assert.equal(describe('guard', {pending:true}).state, 'unknown');
  assert.equal(describe('guard', account(), {error:true}).primary.intent, 'retry');
  const model = describe('guard', account(), guard(false), {guard_install_url:'javascript:alert(1)'});
  assert.notEqual(model.primary.intent, 'install');
  assert.match(model.status, /enlace de la tienda/);
});
test('campaign pause and exhausted quota take precedence over paid or already used', () => {
  for (const extra of [{campaign_active:true, available:false}, {available:false, quota:{...quota, remaining:0}}, {quota:{...quota, remaining:0}}]) {
    const model = describe('guard', account('plus'), guard(true, extra));
    assert.equal(model.state, 'blocked');
    assert.equal(model.primary.intent, 'retry');
  }
});
test('Verify remembers historical use even when its weekly quota is renewed', () => {
  assert.equal(describe('verify', account(), {quota}).state, 'unused');
  const used = describe('verify', account('free', ['verify'], true), {quota});
  assert.equal(used.state, 'used');
  assert.match(used.primary.label, /Volver/);
  assert.equal(used.steps.length, 0);
});
test('paid unlimited and limited Verify show the actual server balance', () => {
  const paid = account('plus');
  assert.match(describe('verify', paid, {quota:{limit:null, remaining:null}}).status, /Sin tope comercial/);
  assert.match(describe('verify', paid, {quota:{...quota, limit:30, remaining:7}}).status, /7 de 30/);
  assert.equal(describe('verify', paid, {quota:{...quota, remaining:0}}).state, 'blocked');
  assert.equal(describe('verify', paid, {quota:{limit:null, remaining:0, security_limited:true}}).state, 'blocked');
});
test('Academy free account requests activation without inventing an entitlement', () => {
  const model = describe('academy', account());
  assert.equal(model.state, 'activation');
  assert.match(model.primary.href, /intent=trial/);
  assert.notEqual(model.primary.href, '/soluciones/academy.html#practicas');
});
test('a wrong Academy attempt counts as use, with the remaining practices visible', () => {
  const entitled = account('pro', ['academy']);
  const model = describe('academy', entitled, {path:{lessons:[{attempts:1, completed:false}], completed_lessons:0, total_lessons:6}});
  assert.equal(model.primary.label, 'Seguir practicando');
  assert.match(model.status, /6 pendientes/);
});
test('Simulator distinguishes prior organization use without inventing a numeric balance', () => {
  const model = describe('simulator', account('pro', ['simulation'], true));
  assert.match(model.primary.label, /próxima/);
  assert.match(model.status, /se acuerdan/);
  assert.doesNotMatch(model.status, /ilimitado|sin límite|Saldo:/);
});
