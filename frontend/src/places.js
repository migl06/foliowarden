// Where the reader was in each depot, kept until the app is reloaded. An open tab of the dashboard would belong here too.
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
