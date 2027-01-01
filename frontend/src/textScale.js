import { useSyncExternalStore } from 'react';

// Android enlarges texts with its font size setting, the layout stays. A drawing places its texts itself and has to know.
const SAMPLE = '0123456789';
let scale = 1, probe = null;
const heard = new Set();

function measure() {
  const pen = document.createElement('canvas').getContext('2d');   // a canvas is not enlarged
  if (!pen) return;
  pen.font = '100px monospace';
  const now = probe.getBoundingClientRect().width / pen.measureText(SAMPLE).width;
  const next = now > 0.5 && now < 4 ? Math.round(now * 50) / 50 : 1;
  if (next === scale) return;
  scale = next;
  heard.forEach((tell) => tell());
}

function subscribe(tell) {
  heard.add(tell);
  if (!probe) {
    probe = document.createElement('span');
    probe.textContent = SAMPLE;
    probe.setAttribute('aria-hidden', 'true');
    Object.assign(probe.style, { display: 'block', position: 'fixed', top: 0, left: 0, visibility: 'hidden', pointerEvents: 'none', whiteSpace: 'nowrap', font: '100px monospace' });
    document.body.appendChild(probe);
    new ResizeObserver(measure).observe(probe);
    measure();
  }
  return () => heard.delete(tell);
}

/** How much larger than planned the texts are: 1, or 1.3 with the font size 130 %. */
export const useTextScale = () => useSyncExternalStore(subscribe, () => scale, () => 1);
