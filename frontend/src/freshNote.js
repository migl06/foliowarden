// When the shown prices are from, and what the note over the depot says about it.
const pricedAt = (p) => Number(p.priced_at) || Date.parse(p.updated_at) || 0;

/** { key, at } of the note, or null while there is nothing to say. `busy`: quotes are being fetched, `charts`: a newer course is on its way. */
export function noteOf({ positions, seconds, busy, charts, now = Date.now() }) {
  const at = Math.max(0, ...(positions || []).map(pricedAt));
  if (!at) return null;
  // between two rounds of the automatic refresh the figures count as current
  if (now - at > Math.max(180, 3 * (seconds || 0)) * 1000) return { key: busy || charts ? 'fresh.updating' : 'fresh.as_of', at };
  return charts ? { key: 'fresh.charts', at } : null;
}
