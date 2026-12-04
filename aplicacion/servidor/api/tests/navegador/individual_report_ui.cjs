const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../../app/static/individual-report.js'), 'utf8');
const scope = vm.createContext({});
vm.runInContext(script, scope);
for (const role of ['platform_admin', 'approver', 'campaign_manager', 'analyst', 'member',
  'partner_admin', 'partner_manager', 'partner_analyst']) {
  assert.equal(scope.individualReportRole(role, false), ['platform_admin', 'approver'].includes(role));
  assert.equal(scope.individualReportRole(role, true), role === 'partner_admin');
}
console.log('8 roles verificados en Operativo y Partner');
