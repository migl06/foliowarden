// What the start of the phone takes from an open dashboard. No imports from the app, so it can be tested alone.

/** The top of the phone's page shows the depot value and the first value chart and key figures card of the dashboard, so these
    two do not come again below. The first dashboard always has a chart at the top, the others only with a card of their own. */
export function phoneStart(cards, first) {
  const chart = cards.find((c) => c.type === 'value_chart') || null;
  const figures = cards.find((c) => c.type === 'kpis') || null;
  return { chart, figures, withChart: first || !!chart, rest: cards.filter((c) => c !== chart && c !== figures) };
}
