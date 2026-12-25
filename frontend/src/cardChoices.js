// What a card offers: a few entries out of a fixed list, chosen in its settings.

/** The offered values in the order of `all`. Nothing usable chosen = `standard`. */
export function offered(all, chosen, max = all.length, standard = all) {
  const picked = all.filter((v) => (chosen || standard).includes(v));
  return (picked.length ? picked : all.filter((v) => standard.includes(v))).slice(0, max);
}

/** The list after a click in the settings; at least one entry and at most `max` stay. */
export function toggled(all, shown, v, max = all.length) {
  if (shown.includes(v)) return shown.length > 1 ? shown.filter((x) => x !== v) : shown;
  return shown.length < max ? all.filter((x) => x === v || shown.includes(x)) : shown;
}

/** The current value of a switch: it moves to the first offered one once its own is taken out of the card. */
export const current = (value, shown, chosen) => (!chosen || shown.includes(value) ? value : shown[0]);
