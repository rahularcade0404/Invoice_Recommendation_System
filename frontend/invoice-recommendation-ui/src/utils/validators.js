export const isNonEmptyString = (v) => typeof v === 'string' && v.trim().length > 0;
const isNum = (v) => typeof v === 'number' && Number.isFinite(v);

/** Client dropdown validation. Returns an error message or null. */
export function validateClient(value, clients) {
  if (!isNonEmptyString(value)) return 'Please select a client.';
  if (!clients.includes(value)) return 'Selected client is not in the client list.';
  return null;
}

/** Recommendation item: { material, partGroup, value >= 0, valueLabel } */
export function sanitizeRecommendations(items) {
  const list = Array.isArray(items) ? items : [];
  const seen = new Set();
  const valid = [];
  let dropped = 0;
  for (const it of list) {
    const ok =
      it && isNonEmptyString(it.material) && isNonEmptyString(it.partGroup) &&
      isNum(it.value) && it.value >= 0 && isNonEmptyString(it.valueLabel);
    if (!ok || seen.has(it.material)) { dropped++; continue; }   // invalid or duplicate material
    seen.add(it.material);
    valid.push(it);
  }
  return { valid, dropped };
}

/** State row: { state, material, partGroup, totalQty >= 0, sharePct 0..100 } -> unique materials, top 10 by qty desc */
export function sanitizeStateRows(rows) {
  const list = Array.isArray(rows) ? rows : [];
  const seen = new Set();
  const valid = [];
  let dropped = 0;
  for (const r of list) {
    const ok =
      r && isNonEmptyString(r.state) && isNonEmptyString(r.material) && isNonEmptyString(r.partGroup) &&
      isNum(r.totalQty) && r.totalQty >= 0 && isNum(r.sharePct) && r.sharePct >= 0 && r.sharePct <= 100;
    if (!ok || seen.has(r.material)) { dropped++; continue; }
    seen.add(r.material);
    valid.push(r);
  }
  valid.sort((a, b) => b.totalQty - a.totalQty);
  return { valid: valid.slice(0, 10), dropped };
}
/** Part group row: { state, partGroup, totalQty >= 0, sharePct 0..100 } -> unique, qty desc, top 7 */
export function sanitizePartGroupRows(rows) {
  const list = Array.isArray(rows) ? rows : [];
  const seen = new Set();
  const valid = [];
  let dropped = 0;
  for (const r of list) {
    const ok =
      r && isNonEmptyString(r.state) && isNonEmptyString(r.partGroup) &&
      isNum(r.totalQty) && r.totalQty >= 0 && isNum(r.sharePct) && r.sharePct >= 0 && r.sharePct <= 100;
    if (!ok || seen.has(r.partGroup)) { dropped++; continue; }
    seen.add(r.partGroup);
    valid.push(r);
  }
  valid.sort((a, b) => b.totalQty - a.totalQty);
  return { valid: valid.slice(0, 7), dropped };
}
