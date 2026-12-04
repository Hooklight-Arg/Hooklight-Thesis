const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');

// Exercise the panel's actual request and boot code with isolated responses.
const source = fs.readFileSync(path.join(__dirname, '../../app/static/operator.js'), 'utf8');
const apiCode = source.slice(source.indexOf('async function api('), source.indexOf('\nasync function sha256Base64Url('));
const recoveryCode = source.slice(source.indexOf('function handleSessionLoadError('), source.indexOf('\nasync function loadSession('));
const bootCode = source.match(/\(async function boot\(\) \{[\s\S]*?\n\}\)\(\);/)[0];

function harness({status = 200, detail = '', failedStage = '', networkFailure = false} = {}) {
  const state = {token: 'synthetic-session', user: null};
  const storage = new Map([['hooklight_operator_token', state.token]]);
  let logouts = 0;
  const scope = vm.createContext({
    state, Headers, AbortController, DOMException,
    setAuthPending() {},
    contextEpoch: 0, pendingRequests: new Set(),
    appView: {hidden: true}, authView: {hidden: false}, authMessage: {textContent: ''},
    endSession() { logouts++; state.token = ''; state.user = null; storage.delete('hooklight_operator_token'); },
    async fetch() {
      if (networkFailure) throw new TypeError('Failed to fetch');
      return {status, ok: status < 400, headers: new Headers({'content-type': 'application/json'}),
        json: async () => status < 400 ? {role: 'platform_admin'} : {detail}};
    },
  });
  vm.runInContext(apiCode + '\n' + recoveryCode, scope);
  for (const [name, stage] of [['loadRuntimeMode', 'runtime'], ['loadAuthCapabilities', 'capabilities'], ['completeLoginFromCallback', 'callback']]) {
    scope[name] = async () => { if (failedStage === stage) throw new Error('Temporary API outage'); };
  }
  scope.loadSession = async () => {
    state.user = await scope.api('/v1/auth/me');
    if (failedStage === 'navigation') throw new Error('Temporary navigation failure');
    scope.appView.hidden = false; scope.authView.hidden = true;
  };
  return {scope, state, storage, logouts: () => logouts, boot: () => vm.runInContext(bootCode, scope)};
}

for (const stage of ['runtime', 'capabilities', 'navigation']) {
  test(`reload preserves the session when ${stage} cannot load`, async () => {
    const h = harness({failedStage: stage});
    await h.boot();
    assert.equal(h.state.token, 'synthetic-session');
    assert.equal(h.storage.get('hooklight_operator_token'), 'synthetic-session');
    assert.equal(h.logouts(), 0);
    assert.equal(h.scope.appView.hidden, true);
    assert.match(h.scope.authMessage.textContent, /Se conservó tu sesión/);
  });
}

test('network and server failures preserve credentials for a later reload', async () => {
  for (const options of [{networkFailure: true}, {status: 503, detail: 'Database temporarily unavailable'}]) {
    const h = harness(options);
    await h.boot();
    assert.equal(h.logouts(), 0);
    assert.equal(h.storage.size, 1);
    assert.equal(h.scope.appView.hidden, true);
  }
});

test('expired and revoked sessions are still cleared, with accurate messages', async () => {
  for (const detail of ['La sesión venció. Volvé a ingresar.', 'La sesion fue revocada o sus permisos cambiaron.']) {
    const h = harness({status: 401, detail});
    await h.boot();
    assert.equal(h.logouts(), 1);
    assert.equal(h.storage.size, 0);
    assert.equal(h.state.token, '');
    assert.match(h.scope.authMessage.textContent, detail === 'La sesión venció. Volvé a ingresar.' ? /venció/ : /ya no es válida/);
  }
});

test('returning with valid credentials opens the panel', async () => {
  const h = harness();
  await h.boot();
  assert.equal(h.scope.appView.hidden, false);
  assert.equal(h.scope.authView.hidden, true);
  assert.equal(h.logouts(), 0);
});

test('late rejection from an old context cannot close the current session', async () => {
  const h = harness({status: 401, detail: 'La sesión venció. Volvé a ingresar.'});
  const pending = h.scope.api('/v1/operator/notifications');
  h.scope.contextEpoch++;
  h.state.token = 'new-synthetic-session';
  await assert.rejects(pending, error => error.name === 'AbortError');
  assert.equal(h.logouts(), 0);
  assert.equal(h.state.token, 'new-synthetic-session');
});
