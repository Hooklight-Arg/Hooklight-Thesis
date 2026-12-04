/* No network, HTML injection, gradients, animation or external runtime dependencies. */
System.register(['@grafana/data', 'react', '@grafana/ui'], function (exports) {
  let PanelPlugin, React, useTheme2;
  const colors = {Verify: '#18b98b', Guard: '#244b70'};
  function segments(series) {
    const totals = {Verify: 0, Guard: 0};
    for (const frame of series || []) for (const field of frame.fields || []) {
      if (!Object.prototype.hasOwnProperty.call(colors, field.name) || field.type !== 'number') continue;
      const values = field.values || [];
      for (let index = 0; index < values.length; index++) {
        const value = values.get ? values.get(index) : values[index];
        if (typeof value === 'number' && Number.isFinite(value) && value > 0) totals[field.name] += value;
      }
    }
    const total = totals.Verify + totals.Guard;
    return Object.keys(colors).filter(name => totals[name] > 0).map(name => ({
      name, value: totals[name], color: colors[name], fraction: totals[name] / total
    }));
  }
  function point(radius, angle) {
    return `${(110 + radius * Math.cos(angle)).toFixed(3)} ${(110 + radius * Math.sin(angle)).toFixed(3)}`;
  }
  function ring(start, end) {
    if (end - start >= Math.PI * 2 - 1e-8) {
      const middle = start + Math.PI;
      return `M${point(82,start)} A82 82 0 1 1 ${point(82,middle)} A82 82 0 1 1 ${point(82,end)} L${point(52,end)} A52 52 0 1 0 ${point(52,middle)} A52 52 0 1 0 ${point(52,start)} Z`;
    }
    const large = end - start > Math.PI ? 1 : 0;
    return `M${point(82,start)} A82 82 0 ${large} 1 ${point(82,end)} L${point(52,end)} A52 52 0 ${large} 0 ${point(52,start)} Z`;
  }
  function FlatDonut({data, width, height}) {
    const theme = useTheme2(), h = React.createElement;
    const items = segments(data.series);
    const foreground = theme.isDark ? theme.colors.text.primary : '#17324d';
    if (!items.length) return h('div', {role: 'status', style: {padding: '12px', color: foreground}}, 'Sin consultas visibles');
    const total = items.reduce((sum, item) => sum + item.value, 0);
    const format = new Intl.NumberFormat('es-AR', {maximumFractionDigits: 2});
    let start = -Math.PI / 2;
    const paths = items.map(item => {
      const end = start + item.fraction * Math.PI * 2;
      const path = h('path', {key: item.name, d: ring(start,end), fill: item.color,
        'data-product': item.name, 'data-value': item.value});
      start = end;
      return path;
    });
    const size = Math.max(1, Math.min(width - 12, height - 54, 250));
    return h('div', {style: {height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: foreground}},
      h('svg', {width: size, height: size, viewBox: '24 24 172 172', role: 'img',
        'aria-label': `Uso por producto: ${items.map(i => `${i.name} ${format.format(i.value)}`).join(', ')}`},
        ...paths,
        h('text', {x: 110, y: 109, textAnchor: 'middle', fill: foreground, fontSize: 28}, format.format(total)),
        h('text', {x: 110, y: 129, textAnchor: 'middle', fill: foreground, fontSize: 16}, 'consultas')),
      h('div', {style: {display: 'grid', rowGap: '4px', fontSize: '12px', maxWidth: '100%'}},
        ...items.map(item => h('div', {key: item.name},
          h('span', {style: {display: 'inline-block', width: '10px', height: '10px', marginRight: '6px', backgroundColor: item.color}}),
          `${item.name} · ${format.format(item.value)} · ${format.format(item.fraction * 100)}%`))));
  }
  return {
    setters: [m => {PanelPlugin = m.PanelPlugin;}, m => {React = m.default || m;}, m => {useTheme2 = m.useTheme2;}],
    execute() {
      exports('segments', segments);
      exports('ring', ring);
      exports('plugin', new PanelPlugin(FlatDonut));
    }
  };
});
