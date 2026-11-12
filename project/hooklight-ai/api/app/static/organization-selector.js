(function (root) {
  function groups(result) {
    const rows = [...result.organizations];
    const current = result.selected_organization;
    const outside = current && !rows.some(row => row.organization_id === current.organization_id);
    return [{label: 'Organizaciones',items: outside ? [current,...rows] : rows}];
  }

  function label(item) {
    return item.archived ? 'Archivada' : '';
  }
  const api = Object.freeze({ groups, label });
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.HooklightOrganizationSelector = api;
})(typeof window === 'undefined' ? globalThis : window);
