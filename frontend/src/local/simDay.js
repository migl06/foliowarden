// The phone shows the Sim-Depot as the PC copied it. "Today" of a copy from an earlier (German) day is not today:
// those fields are empty then. A copy of today is already right, the PC knows the closed days.
const berlinDay = (date) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Berlin' }).format(date);
const NONE = { day_change_amount: null, day_change_percent: null };

export function currentDay(account, now = new Date()) {
  if (!account?.portfolio || berlinDay(new Date(account.snapshot_saved_at)) === berlinDay(now)) return account;
  const { summary, positions } = account.portfolio;
  const old = (p) => ({ ...p, day_pct: null });
  return {
    ...account,
    portfolio: {
      summary: { ...summary, ...NONE },
      positions: positions.map((p) => ({ ...p, ...NONE, day_change_total: null, sim: p.sim && old(p.sim) })),
    },
    ...(account.sim?.positions ? { sim: { ...account.sim, positions: account.sim.positions.map(old) } } : {}),
  };
}
