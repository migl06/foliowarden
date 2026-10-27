/**
 * Dynamically updates the browser favicon based on today's depot change.
 * Displays a clear upward/downward trend and glowing status badge.
 */
export function updateFavicon(dayChange) {
  if (typeof document === 'undefined') return;

  const isPos = dayChange != null && dayChange > 0;
  const isNeg = dayChange != null && dayChange < 0;

  const color = isPos ? '#10b981' : isNeg ? '#f43f5e' : '#38bdf8';
  const badge = isPos ? '#10b981' : isNeg ? '#f43f5e' : '#64748b';
  const path = isPos
    ? 'M96 384 L200 310 L280 340 L416 160'
    : isNeg
    ? 'M96 160 L200 230 L280 200 L416 384'
    : 'M96 270 L200 260 L280 270 L416 260';
  const lastY = isPos ? 160 : isNeg ? 384 : 260;

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <rect width="512" height="512" rx="128" fill="#0f172a"/>
  <path d="${path}" fill="none" stroke="${color}" stroke-width="44" stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="416" cy="${lastY}" r="28" fill="${color}"/>
  <circle cx="410" cy="100" r="70" fill="${badge}" stroke="#0f172a" stroke-width="22"/>
</svg>`;

  let link = document.querySelector("link[rel~='icon']");
  if (!link) {
    link = document.createElement('link');
    link.rel = 'icon';
    document.head.appendChild(link);
  }
  link.type = 'image/svg+xml';
  link.href = `data:image/svg+xml,${encodeURIComponent(svg)}`;
}
