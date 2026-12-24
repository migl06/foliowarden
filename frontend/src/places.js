// Where the reader was in each depot (tab, scroll position, open dashboard), kept until the app is reloaded.
export function makePlaces() {
  const places = new Map();
  return {
    /** Remembers where `from` was left and says where `to` opens: on the first visit at the top of the dashboard. */
    swap(from, here, to) {
      places.set(from, here);
      return places.get(to) || { tab: 'dashboard', y: 0 };
    },
  };
}
