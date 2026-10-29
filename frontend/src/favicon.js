/**
 * Dynamically updates the browser favicon based on today's depot change.
 * The status dot shows whether the depot is up, down or flat today.
 */
export function updateFavicon(dayChange) {
  if (typeof document === 'undefined') return;

  const isPos = dayChange != null && dayChange > 0;
  const isNeg = dayChange != null && dayChange < 0;

  const badge = isPos ? '#34d399' : isNeg ? '#fb7185' : '#64748b';

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="110" y1="400" x2="410" y2="110"><stop offset="0" stop-color="#38bdf8"/><stop offset="1" stop-color="#34d399"/></linearGradient><linearGradient id="b" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#132036"/><stop offset="1" stop-color="#0a1120"/></linearGradient></defs>
  <rect width="512" height="512" rx="120" fill="url(#b)"/>
  <path d="M104 392 L200 296" stroke="#38bdf8" stroke-width="40" stroke-linecap="round"/><path d="M232 324 L270 348" stroke="#3fc6d4" stroke-width="40" stroke-linecap="round"/><path d="M304 316 L408 128" stroke="url(#g)" stroke-width="40" stroke-linecap="round"/>
  <circle cx="92" cy="92" r="30" fill="${badge}"/>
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
