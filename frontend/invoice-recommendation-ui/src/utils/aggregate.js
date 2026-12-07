/** Sum `field` grouped by `key` -> [{name, value, pct}] sorted desc. */
export function sumBy(rows, key, field = 'expectedQty') {
  const map = new Map();
  rows.forEach((r) => map.set(r[key], (map.get(r[key]) || 0) + r[field]));
  const total = [...map.values()].reduce((a, b) => a + b, 0);
  return [...map]
    .map(([name, value]) => ({ name, value, pct: total ? (value / total) * 100 : 0 }))
    .sort((a, b) => b.value - a.value);
}

export const totalOf = (rows, field = 'expectedQty') => rows.reduce((s, r) => s + r[field], 0);
