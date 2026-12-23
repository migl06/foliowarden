import { useEffect, useState } from 'react';

/** The user's own limit for the share of one position (settings, otherwise the profile). 0 until it is known or if there is none. */
export function useMaxWeight() {
  const [limit, setLimit] = useState(0);
  useEffect(() => {
    let on = true;
    fetch('/api/alerts/settings').then((r) => (r.ok ? r.json() : {})).then((s) => { if (on) setLimit(Number(s.alerts_max_weight) || 0); }).catch(() => {});
    return () => { on = false; };
  }, []);
  return limit;
}
