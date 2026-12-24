import { useData } from './cache';

/** The user's own limit for the share of one position (settings, otherwise the profile). 0 until it is known or if there is none. */
export function useMaxWeight() {
  const { data } = useData('/api/alerts/settings');
  return Number(data?.alerts_max_weight) || 0;
}
