(() => {
  const section = document.getElementById('planes');
  const tablist = section.querySelector('.plans-tabs');
  const tabs = [...tablist.querySelectorAll('[role="tab"]')];
  const panels = tabs.map(tab => document.getElementById(tab.getAttribute('aria-controls')));
  const title = document.getElementById('plans-title');
  const subtitle = document.getElementById('plans-subtitle');
  const defaultCopy = [title.textContent, subtitle.textContent];

  function selectTab(index) {
    tabs.forEach((tab, position) => {
      const selected = position === index;
      tab.setAttribute('aria-selected', String(selected));
      tab.tabIndex = selected ? 0 : -1;
      panels[position].hidden = !selected;
    });

    title.textContent = panels[index].dataset.title ?? defaultCopy[0];
    subtitle.textContent = panels[index].dataset.subtitle ?? defaultCopy[1];
    window.dispatchEvent(new CustomEvent('hooklight-plan-audience', {detail: ['persona', 'empresa', 'partner'][index]}));
  }

  tabs.forEach((tab, index) => tab.addEventListener('click', () => selectTab(index)));

  tablist.addEventListener('keydown', event => {
    const index = tabs.indexOf(event.target);
    if (index < 0) return;

    let next;
    switch (event.key) {
      case 'ArrowRight': next = (index + 1) % tabs.length; break;
      case 'ArrowLeft': next = (index + tabs.length - 1) % tabs.length; break;
      case 'Home': next = 0; break;
      case 'End': next = tabs.length - 1; break;
      default: return;
    }
    event.preventDefault();
    selectTab(next);
    tabs[next].focus();
  });

  function showPlanLink(hash, restoreScroll = false) {
    const target = document.getElementById(hash.slice(1));
    if (!target) return;
    const index = panels.findIndex(panel => panel.contains(target));
    if (index < 0) return;
    const wasHidden = panels[index].hidden;
    selectTab(index);
    if (restoreScroll && wasHidden) target.scrollIntoView();
  }

  showPlanLink(location.hash, true);
  window.addEventListener('hashchange', () => showPlanLink(location.hash, true));
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href^="#"]');
    if (link) showPlanLink(link.hash);
  });
})();
