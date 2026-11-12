const test = require('node:test');
const assert = require('node:assert/strict');
const selector = require('../app/static/organization-selector.js');
const unknown = { organization_id: 'a', organization_name: 'QA by name only', classification: 'unclassified', archived: false };
const live = { organization_id: 'b', organization_name: 'Fixture', classification: 'live_test', archived: true };
test('keeps hidden or archived current organization without adding it to filtered count', () => {
  const result = { organizations: [unknown], selected_organization: live, total: 1 };
  const groups = selector.groups(result);
  assert.equal(groups[0].items[0], live);
  assert.equal(groups[0].label, 'Organizaciones');
  assert.equal(groups[0].items[1], unknown);
  assert.equal(result.total, 1);
  assert.equal(result.organizations.length, 1);
  assert.equal(selector.label(live), 'Live Test · Archivada');
});
test('does not duplicate current resource or classify by name', () => {
  const groups = selector.groups({ organizations: [unknown, live], selected_organization: live });
  assert.equal(groups.flatMap(group => group.items).length, 2);
  assert.equal(selector.label(unknown), 'Sin clasificar');
});
test('empty authorized result does not invent another context', () => {
  assert.deepEqual(selector.groups({ organizations: [], selected_organization: null }), [{label:'Organizaciones',items:[]}]);
});
