export function normalizeLayout(definitions, saved) {
  const keys = definitions.map(column => column.key);
  let order = [...new Set([...(saved?.order || []).filter(key => keys.includes(key)), ...keys])];
  if (order.includes('actions')) order = [...order.filter(key => key !== 'actions'), 'actions'];
  const hidden = saved ? (saved.hidden || []).filter(key => keys.includes(key)) : definitions.filter(column => column.defaultVisible === false).map(column => column.key);
  // Newly introduced optional columns start hidden even with an older saved layout.
  for (const column of definitions) if (column.defaultVisible === false && saved && !saved.order?.includes(column.key) && !hidden.includes(column.key)) hidden.push(column.key);
  return { order, hidden: hidden.filter(key => key !== 'actions') };
}

export function visibleColumns(definitions, layout, desktop = true) {
  layout = normalizeLayout(definitions, layout);
  const allowed = definitions.filter(column => column.available !== false);
  if (!desktop) return allowed.filter(column => column.defaultVisible !== false);
  const visible = layout.order.map(key => allowed.find(column => column.key === key)).filter(column => column && (column.key === 'actions' || !layout.hidden.includes(column.key)));
  return visible.length ? visible : allowed.slice(0, 1);
}

export function moveColumn(layout, from, to) {
  if (from === 'actions' || to === 'actions' || from === to || !layout.order.includes(from) || !layout.order.includes(to)) return layout;
  const order = layout.order.filter(key => key !== from);
  order.splice(layout.order.indexOf(to), 0, from);
  return { ...layout, order };
}

export function shiftVisibleColumn(definitions, layout, key, direction) {
  if (key === 'actions' || ![-1, 1].includes(direction)) return layout;
  const visible = visibleColumns(definitions, layout).filter(column => column.key !== 'actions');
  const index = visible.findIndex(column => column.key === key);
  const neighbor = index >= 0 ? visible[index + direction] : null;
  if (!neighbor) return layout;
  const normalized = normalizeLayout(definitions, layout);
  const order = [...normalized.order];
  const from = order.indexOf(key), to = order.indexOf(neighbor.key);
  [order[from], order[to]] = [order[to], order[from]];
  return {...normalized, order};
}
