'use strict';

function individualReportRole(role, partner) {
  return partner ? role === 'partner_admin' : ['platform_admin', 'approver'].includes(role);
}

async function mountIndividualReport(root, {request}) {
  const available = await request().catch(() => null);
  if (!available?.visible || !root.isConnected) return;

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  const card = element('section', '', 'card report-row');
  const copy = element('div');
  copy.append(element('h3', 'Informe individual'));
  const trigger = element('button', 'Generar informe individual', 'btn');
  trigger.type = 'button';
  trigger.disabled = !available.enabled;
  if (available.message) {
    const message = element('p', available.message);
    message.id = 'individual-report-availability';
    trigger.setAttribute('aria-describedby', message.id);
    copy.append(message);
  }
  card.append(copy, trigger);
  root.append(card);
  if (!available.enabled) return;

  trigger.addEventListener('click', async () => {
    trigger.disabled = true;
    const dialog = element('dialog');
    dialog.setAttribute('aria-labelledby', 'individual-report-title');
    const head = element('div', '', 'dialog-head');
    const title = element('h2', 'Generar informe individual');
    title.id = 'individual-report-title';
    const close = element('button', '×', 'btn ghost');
    close.type = 'button';
    close.setAttribute('aria-label', 'Cerrar');
    close.addEventListener('click', () => dialog.close());
    head.append(title, close);
    const form = element('form', '', 'form-grid');
    const status = element('p', 'Cargando personas…', 'note');
    status.setAttribute('role', 'status');
    const content = element('div');
    content.append(status, form);
    dialog.append(head, content);
    dialog.addEventListener('close', () => {
      dialog.remove();
      trigger.disabled = false;
      trigger.focus();
    }, {once: true});
    root.append(dialog);
    dialog.showModal();

    let options;
    try {
      options = await request({includePeople: true});
    } catch (error) {
      status.textContent = error.message;
      return;
    }
    if (!dialog.open) return;
    if (!options.enabled || !options.people?.length) {
      status.textContent = options.message || 'No hay personas con envíos acreditados.';
      return;
    }
    status.textContent = 'Solo a pedido escrito de la organización. La generación queda registrada en auditoría.';

    function input(label, fieldName, type, minLength, maxLength) {
      const labelNode = element('label', label);
      const node = element('input');
      Object.assign(node, {name: fieldName, type, minLength, maxLength});
      labelNode.append(node);
      form.append(labelNode);
      return node;
    }
    const reason = input('Motivo del pedido', 'reason', 'text', 10, 400);
    const reference = input('Referencia del pedido', 'reference', 'text', 1, 160);
    reason.required = reference.required = true;
    const search = input('Buscar por nombre, correo o área', 'q', 'search', 0, 160);
    const filters = element('div', '', 'actions');
    filters.setAttribute('role', 'group');
    filters.setAttribute('aria-label', 'Filtrar personas');
    const list = element('div', '', 'table-wrap individual-report-people');
    const feedback = element('p', '', 'note');
    feedback.setAttribute('role', 'status');
    const footer = element('div', '', 'actions');
    const toggleResults = element('button', 'Seleccionar todas las visibles', 'btn');
    toggleResults.type = 'button';
    const submit = element('button', '', 'btn primary');
    submit.type = 'submit';
    footer.append(toggleResults, submit);
    form.append(filters, list, feedback, footer);

    const selected = new Set();
    const activeAreas = new Set();
    let clicksOnly = false;
    let inProgress = false;
    const areas = new Map();
    options.people.forEach(person => areas.set(person.area, (areas.get(person.area) || 0) + 1));
    function addFilter(label, onToggle) {
      const chip = element('button', label, 'btn sm');
      chip.type = 'button';
      chip.setAttribute('aria-pressed', 'false');
      chip.addEventListener('click', () => {
        const active = chip.getAttribute('aria-pressed') === 'false';
        chip.setAttribute('aria-pressed', String(active));
        chip.classList.toggle('primary', active);
        onToggle(active);
        draw();
      });
      filters.append(chip);
    }
    areas.forEach((count, area) => addFilter(`${area} (${count})`, active => {
      if (active) activeAreas.add(area);
      else activeAreas.delete(area);
    }));
    addFilter(`Hicieron clic (${options.people.filter(person => person.clicked).length})`, active => { clicksOnly = active; });

    function updateFooter(visible) {
      const count = selected.size;
      submit.disabled = inProgress || !count;
      submit.textContent = inProgress ? 'Generando…' : count === 1 ? 'Generar 1 informe' : `Generar ${count} informes`;
      toggleResults.disabled = inProgress || !visible.length;
      toggleResults.textContent = visible.length && visible.every(person => selected.has(person.id))
        ? 'Deseleccionar las visibles' : 'Seleccionar todas las visibles';
      feedback.textContent = count
        ? `${count} ${count === 1 ? 'informe seleccionado' : 'informes seleccionados'}. Se descargan en ZIP (un PDF por persona).`
        : 'Elegí las personas que pidió la organización.';
    }
    const fold = value => value.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase('es-AR');
    function draw() {
      const query = fold(search.value.trim());
      const visible = options.people.filter(person =>
        (!clicksOnly || person.clicked) && (!activeAreas.size || activeAreas.has(person.area))
        && fold(`${person.name} ${person.email} ${person.area}`).includes(query));
      const rows = visible.map(person => {
        const row = element('label', '', 'individual-report-person');
        const checkbox = element('input');
        checkbox.type = 'checkbox';
        checkbox.checked = selected.has(person.id);
        checkbox.addEventListener('change', () => {
          if (checkbox.checked) selected.add(person.id);
          else selected.delete(person.id);
          updateFooter(visible);
        });
        row.append(checkbox, element('span', `${person.name} · ${person.email} · ${person.area}`));
        return row;
      });
      list.replaceChildren(...(rows.length ? rows : [element('p', 'No hay personas con estos filtros.')]));
      toggleResults.onclick = () => {
        const clear = visible.every(person => selected.has(person.id));
        visible.forEach(person => clear ? selected.delete(person.id) : selected.add(person.id));
        draw();
      };
      updateFooter(visible);
    }
    search.addEventListener('input', draw);
    draw();
    reason.focus();

    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (!selected.size || inProgress) return;
      const motive = reason.value.trim().replace(/\s+/g, ' ');
      if (motive.length < 10 || !reference.value.trim()) {
        status.textContent = 'Ingresá un motivo de al menos 10 caracteres y una referencia.';
        return;
      }
      inProgress = true;
      submit.disabled = true;
      submit.textContent = 'Generando…';
      status.textContent = '';
      try {
        const response = await request({body: {reason: motive, reference: reference.value.trim(), people: [...selected]}});
        const blob = await response.blob();
        if (!dialog.open || !dialog.isConnected) return;
        const url = URL.createObjectURL(blob);
        const link = element('a');
        link.href = url;
        link.download = 'informes-individuales.zip';
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        dialog.close();
      } catch (error) {
        status.textContent = error.message;
      } finally {
        inProgress = false;
        draw();
      }
    });
  });
}
