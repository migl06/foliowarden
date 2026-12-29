/** The first `max` rows and those `keep` wants in any case. One row more than `max` is shown rather than hidden behind a button. */
export function shorten(rows, max, keep) {
  if (!max || rows.length <= max + 1) return rows;
  return rows.filter((r, i) => i < max || keep?.(r));
}
