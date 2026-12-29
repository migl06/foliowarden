// The figures behind the value chart, the same for the card on the PC and the start of the phone.

const DAYS_BACK = { '1D': 1, '1W': 7, '2W': 14 };
const MONTHS_BACK = { '1M': 1, '3M': 3, '6M': 6, '1Y': 12, '2Y': 24, '3Y': 36, '5Y': 60 };

export const sliceRange = (points, opts) => {
  const range = opts.range;
  if (!points?.length) return [];
  if (range === 'CUSTOM') {
    const from = opts.from ? new Date(opts.from) : null, to = opts.to ? new Date(opts.to + 'T23:59:59') : null;
    return points.filter((p) => (!from || new Date(p.date) >= from) && (!to || new Date(p.date) <= to));
  }
  if (range === 'MAX') return points;
  const last = new Date(points[points.length - 1].date);
  const from = new Date(last);
  if (range === 'YTD') from.setMonth(0, 1);
  else if (DAYS_BACK[range]) from.setDate(from.getDate() - DAYS_BACK[range]);
  else from.setMonth(from.getMonth() - MONTHS_BACK[range]);
  return points.filter((p) => new Date(p.date) >= from);
};

/** The points of the chart: gain and return since the first one, and per comparison (`lines`: ids, `prices`: { id: { points } })
    what the same money at the same times would have become there. */
export function chartPoints(pts, history, lines, prices) {
  if (!pts.length) return [];
  const isBeginning = pts[0] === history?.[0];
  const base = isBeginning ? { date: pts[0].date, profit: 0, twr: 0, net_invested: 0 } : pts[0];

  const bmTrackers = {};
  for (const id of lines) {
    const bm = prices[id];
    const bmSorted = (bm && bm.points?.length) ? bm.points : null;
    if (!bmSorted) continue;

    const firstDate = pts[0].date;
    const firstDay = firstDate.slice(0, 10);
    const isIsoTime = firstDate.includes('T');
    let baseClose = null;

    for (const bp of bmSorted) {
      const bpMatch = isIsoTime && bp.date.includes('T') ? bp.date <= firstDate : bp.date.slice(0, 10) <= firstDay;
      if (bpMatch) {
        baseClose = bp.close;
      } else {
        if (baseClose === null) baseClose = bp.close;
        break;
      }
    }
    if (baseClose === null && bmSorted.length) {
      baseClose = bmSorted[0].close;
    }

    bmTrackers[id] = {
      sorted: bmSorted,
      baseClose,
      runningClose: null,
      idx: 0,
      units: 0,
      prevCapital: 0,
      startDate: bmSorted[0]?.date ? bmSorted[0].date.slice(0, 10) : null,
    };
  }

  const baseVal = isBeginning ? 0 : (pts[0].value || 0);
  const baseNet = isBeginning ? 0 : (pts[0].net_invested ?? pts[0].cost ?? 0);

  return pts.map((p) => {
    const pGain = p.profit - base.profit;
    const curNet = p.net_invested != null ? p.net_invested : (p.cost || p.value || 0);
    const capital = isBeginning ? curNet : Math.max(0, baseVal + (curNet - baseNet));

    const bmFields = {};
    for (const [id, tr] of Object.entries(bmTrackers)) {
      const pIsIso = p.date.includes('T');
      const pDay = p.date.slice(0, 10);

      while (tr.idx < tr.sorted.length) {
        const bp = tr.sorted[tr.idx];
        const match = pIsIso && bp.date.includes('T') ? bp.date <= p.date : bp.date.slice(0, 10) <= pDay;
        if (match) {
          tr.runningClose = bp.close;
          tr.idx++;
        } else {
          break;
        }
      }

      if (tr.startDate && pDay < tr.startDate) {
        bmFields[`bmPct_${id}`] = 0;
        bmFields[`bmGain_${id}`] = 0;
        bmFields[`bmValue_${id}`] = 0;
        continue;
      }

      const bPct = tr.baseClose && tr.runningClose
        ? ((tr.runningClose - tr.baseClose) / tr.baseClose) * 100
        : null;

      let bGain = null;
      let bValue = null;
      if (bPct != null && tr.runningClose) {
        tr.units += (capital - tr.prevCapital) / tr.runningClose;
        tr.prevCapital = capital;
        bValue = Math.round(tr.units * tr.runningClose * 100) / 100;
        bGain = Math.round((bValue - capital) * 100) / 100;
      }

      bmFields[`bmPct_${id}`] = bPct != null ? Math.round(bPct * 100) / 100 : null;
      bmFields[`bmGain_${id}`] = bGain;
      bmFields[`bmValue_${id}`] = bValue;
    }

    return {
      ...p,
      gain: pGain,
      gainPct: ((1 + p.twr / 100) / (1 + base.twr / 100) - 1) * 100,
      openPct: p.cost > 0 ? ((p.value - p.cost) / p.cost) * 100 : 0,
      capital,
      ...bmFields,
    };
  });
}

/** The depot against one comparison at the last point: own figure, the other one and the difference, in euros and percent.
    null while there are no prices for it. */
export function versus(last, id) {
  const gain = last?.[`bmGain_${id}`], ret = last?.[`bmPct_${id}`];
  if (gain == null || ret == null) return null;
  return { gain: [last.gain, gain, last.gain - gain], ret: [last.gainPct, ret, last.gainPct - ret] };
}
