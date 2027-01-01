// What tools/ui_check.py looks for in the phone layout. (edge) => [[kind, what, where]]
// edge null: overlapping, cut off, protruding and tiny texts and small buttons; 'top'/'bottom': texts under the fixed bar there, with
// the page scrolled to that end; 'popup': the same at the bottom, only for what lies over the page.
(edge) => {
  const vw = document.documentElement.clientWidth;
  const vh = window.innerHeight;
  const found = [];
  const styles = new Map();
  const boxes = new Map();
  const boxOf = (el) => { let r = boxes.get(el); if (!r) boxes.set(el, (r = el.getBoundingClientRect())); return r; };
  const css = (el) => { let s = styles.get(el); if (!s) styles.set(el, (s = getComputedStyle(el))); return s; };
  const shown = (el) => el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });
  const alpha = (color) => {
    if (color === 'transparent') return 0;
    const m = color.match(/\/\s*([\d.]+%?)\s*\)$/) || color.match(/^rgba\([^,]+,[^,]+,[^,]+,\s*([\d.]+)\)$/);
    return m ? parseFloat(m[1]) / (m[1].endsWith('%') ? 100 : 1) : 1;
  };
  const short = (s) => s.replace(/\s+/g, ' ').trim().slice(0, 50);
  const where = (el) => {
    const box = el.closest('[data-ki], [role=dialog], dialog, section, [data-id], .rounded-2xl');
    if (!box) return el.closest('header') ? 'header' : el.closest('nav') ? 'bar' : '';
    return short(box.dataset.ki || box.querySelector('h1, h2, h3, h4')?.textContent || box.getAttribute('aria-label') || '');
  };
  // a modal dialog, sheet or drawer: what lies behind it does not count
  let scope = [...document.querySelectorAll('dialog:modal')].pop() || null;
  if (!scope) {
    let top = -Infinity;
    for (const el of document.querySelectorAll('body *')) {
      const s = css(el);
      if (s.position !== 'fixed' || s.pointerEvents === 'none' || !shown(el)) continue;
      const r = el.getBoundingClientRect();
      const z = Number(s.zIndex) || 0;
      if (r.width >= vw * 0.95 && r.height >= vh * 0.9 && z >= top) { scope = el; top = z; }
    }
  }

  const popup = 'dialog, [role=dialog], [role=listbox], [role=menu]';

  // the part of a rect that can be seen, and the first ancestor that cuts it off for good
  const clip = (rect, parent) => {
    const own = { l: rect.left, t: rect.top, r: rect.right, b: rect.bottom };   // without what scrolling would bring back
    const seen = { ...own };
    let cut = null, scroller = null, stopX = false, stopY = false;
    let loose = false;   // an absolute box is not clipped by ancestors up to the one it hangs on
    for (let node = parent; node && node !== document.body && node !== document.documentElement; node = node.parentElement) {
      const s = css(node);
      const holds = s.position !== 'static' || s.transform !== 'none';
      if (loose && holds) loose = false;
      if (!loose && (s.overflowX !== 'visible' || s.overflowY !== 'visible')) {
        const box = boxOf(node);
        const b = { l: box.left + parseFloat(s.borderLeftWidth), t: box.top + parseFloat(s.borderTopWidth),
          r: box.right - parseFloat(s.borderRightWidth), b: box.bottom - parseFloat(s.borderBottomWidth) };
        // a box made to scroll up and down is not meant to be pushed sideways, although the browser would let one
        const cls = node.getAttribute('class') || '';
        const sideways = /(^|[\s:])overflow-y-(auto|scroll)\b/.test(cls) && !/(^|[\s:])overflow(-x)?-(auto|scroll)\b/.test(cls);
        const scrollsX = !sideways && /auto|scroll/.test(s.overflowX), scrollsY = /auto|scroll/.test(s.overflowY);
        const hidesX = sideways || /hidden|clip/.test(s.overflowX), hidesY = /hidden|clip/.test(s.overflowY);
        const overX = hidesX && !stopX ? Math.max(b.l - rect.left, rect.right - b.r) : 0;
        const overY = hidesY && !stopY ? Math.max(b.t - rect.top, rect.bottom - b.b) : 0;
        // collapsed folds and texts for screen readers only are meant to be gone
        const gone = box.width < 8 || box.height < 8;
        if (!cut && !gone && (overX > 1.5 || overY > 0.2 * (rect.bottom - rect.top) + 1)) cut = { node, x: overX > 1.5 };
        if (hidesX || scrollsX) { seen.l = Math.max(seen.l, b.l); seen.r = Math.min(seen.r, b.r); }
        if (hidesY || scrollsY) { seen.t = Math.max(seen.t, b.t); seen.b = Math.min(seen.b, b.b); }
        if (!scroller) {
          if (hidesX) { own.l = Math.max(own.l, b.l); own.r = Math.min(own.r, b.r); }
          if (hidesY) { own.t = Math.max(own.t, b.t); own.b = Math.min(own.b, b.b); }
        }
        if (scrollsX) stopX = true;
        if (scrollsY) stopY = true;
        if ((scrollsX || scrollsY) && !scroller) scroller = node;
      }
      if (s.position === 'fixed') break;
      if (s.position === 'absolute') loose = true;
    }
    return { own, seen, cut, scroller };
  };
  // popups, tooltips and bars lie over the page on purpose
  const layers = new Map();
  const layer = (el) => {
    if (!el || el === document.body) return null;
    if (!layers.has(el)) {
      const s = css(el);
      const over = el.matches(`${popup}, [role=tooltip]`) || s.position === 'fixed' || s.position === 'sticky'
        || (s.position === 'absolute' && s.boxShadow !== 'none' && alpha(s.backgroundColor) > 0.5);
      layers.set(el, over ? el : layer(el.parentElement));
    }
    return layers.get(el);
  };

  const texts = [];
  const range = document.createRange();
  const walk = document.createTreeWalker(scope || document.body, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const el = n.parentElement;
    const value = n.nodeValue;
    if (!value.trim() || !el || el.closest('script, style, option, title') || !shown(el)) continue;
    const s = css(el);
    const svg = el instanceof SVGElement;
    if (parseFloat(s.fontSize) === 0 || (!svg && alpha(s.color) === 0 && !s.backgroundClip.includes('text'))) continue;
    range.setStart(n, value.length - value.trimStart().length);
    range.setEnd(n, value.trimEnd().length);
    const lines = [...range.getClientRects()].filter((r) => r.width > 1 && r.height > 1).map((r) => clip(r, el));
    if (lines.length) texts.push({ el, svg, text: short(value), full: value, lines });
  }
  const big = (r) => r.r - r.l > 1 && r.b - r.t > 1;

  if (edge) {
    // bars fixed to the top or the bottom edge
    const bars = [...document.querySelectorAll('body *')].filter((el) => {
      const s = css(el);
      if ((s.position !== 'fixed' && s.position !== 'sticky') || s.pointerEvents === 'none' || !shown(el)) return false;
      const r = el.getBoundingClientRect();
      if (r.width < vw * 0.4 || r.height < 20 || r.height > vh * 0.4) return false;
      return edge === 'top' ? r.top <= 4 : r.top > vh / 2;
    });
    for (const bar of bars) {
      const b = bar.getBoundingClientRect();
      for (const t of texts) {
        if (bar.contains(t.el) || (edge === 'popup' && !scope && !t.el.closest(popup))) continue;
        for (const { seen: r } of t.lines) {
          const x = Math.min(r.r, b.right) - Math.max(r.l, b.left);
          const y = Math.min(r.b, b.bottom) - Math.max(r.t, b.top);
          if (!big(r) || x <= 1.5 || y <= 0.3 * (r.b - r.t)) continue;
          const on = document.elementFromPoint(Math.max(r.l, b.left) + x / 2, Math.max(r.t, b.top) + y / 2);
          if (on && bar.contains(on)) { found.push([edge === 'top' ? 'Under header' : 'Under bottom bar', `"${t.text}"`, where(t.el)]); break; }
        }
      }
    }
    return found;
  }

  // overlapping text lines; texts in one scrolling box are compared as if it showed everything
  const lines = [];
  // an ornament behind the words (a large quotation mark) is not in their way
  const ornament = (el) => el.closest('[aria-hidden=true]') && css(el).pointerEvents === 'none' && css(el).userSelect === 'none';
  texts.filter((t) => !ornament(t.el)).forEach((t) => t.lines.forEach((l) => lines.push({ t, ...l, layer: layer(t.el) })));
  lines.sort((a, b) => a.own.t - b.own.t);   // what is seen lies within `own`
  const byLayer = new Map();
  for (const l of lines) { if (!byLayer.has(l.layer)) byLayer.set(l.layer, []); byLayer.get(l.layer).push(l); }
  for (const group of byLayer.values()) {
    for (let i = 0; i < group.length; i++) {
      for (let j = i + 1; j < group.length && group[j].own.t < group[i].own.b; j++) {
        const a = group[i], b = group[j];
        if (a.t === b.t) continue;
        const same = a.scroller === b.scroller;
        const p = same ? a.own : a.seen, q = same ? b.own : b.seen;
        if (!big(p) || !big(q)) continue;
        const x = Math.min(p.r, q.r) - Math.max(p.l, q.l);
        const y = Math.min(p.b, q.b) - Math.max(p.t, q.t);
        if (x > 1.5 && y > 0.3 * Math.min(p.b - p.t, q.b - q.t)) found.push(['Overlap', [`"${a.t.text}"`, `"${b.t.text}"`].sort().join(' / '), where(a.t.el)]);
      }
    }
  }

  // the card, button or chip a text stands in: with a frame or round corners on a colour
  const surface = (el) => {
    for (let node = el; node && node !== document.body; node = node.parentElement) {
      const s = css(node);
      if (s.display === 'inline' || s.display === 'contents') continue;
      if (/auto|scroll/.test(s.overflowX)) return null;   // pushed sideways
      const frame = parseFloat(s.borderLeftWidth) > 0 && parseFloat(s.borderRightWidth) > 0 && alpha(s.borderLeftColor) > 0;
      if (frame || (parseFloat(s.borderTopLeftRadius) > 0 && alpha(s.backgroundColor) > 0)) return boxOf(node);
      if (s.position === 'absolute' || s.position === 'fixed') return null;   // placed on purpose
    }
    return null;
  };

  // every sign for money, and the codes the app writes where there is none
  const code = '(?:EUR|USD|JPY|CZK|DKK|GBP|HUF|PLN|RON|SEK|CHF|ISK|NOK|TRY|AUD|BRL|CAD|CNY|HKD|IDR|ILS|INR|KRW|MXN|MYR|NZD|PHP|SGD|THB|ZAR|Ft|kr|zł)';
  const amount = new RegExp(`\\d[\\d.,\\s'’]*(%|\\p{Sc}|${code}(?!\\p{L}))|(\\p{Sc}|(?<!\\p{L})${code})\\s*[-−+]?\\d`, 'u');
  const number = /^[\s\d.,:+\-−–%\p{Sc}'’/()]*\d[\s\d.,:+\-−–%\p{Sc}'’/()]*$/u;
  const numeric = (s) => amount.test(s) || number.test(s.trim());
  for (const t of texts) {
    for (const { cut } of t.lines) {
      if (!cut) continue;
      const s = css(cut.node);
      // "…" says that something is missing; a number must not be missing anything
      const dots = cut.x ? s.textOverflow === 'ellipsis' && !/flex|grid/.test(s.display) : s.webkitLineClamp !== 'none';
      if (!dots) found.push(['Cut off', `"${t.text}"`, where(t.el)]);
      else if (numeric(t.full)) found.push(['Shortened number', `"${t.text}"`, where(t.el)]);
      break;
    }
    const box = t.svg ? null : surface(t.el);
    if (box && t.lines.some(({ own: r }) => big(r) && (r.r > box.right + 1.5 || r.l < box.left - 1.5))) found.push(['Outside its box', `"${t.text}"`, where(t.el)]);
    let size = parseFloat(css(t.el).fontSize);
    if (t.svg) { const m = t.el.getScreenCTM?.(); if (m) size *= Math.hypot(m.a, m.b); }
    if (size < 10.95) found.push(['Small text', `"${t.text}" ${Math.round(size * 10) / 10}px`, where(t.el)]);
  }
  // fields whose own words do not fit
  const pen = document.createElement('canvas').getContext('2d');
  for (const el of (scope || document.body).querySelectorAll('input, select')) {
    if (!shown(el) || !el.clientWidth) continue;
    const s = css(el);
    const select = el.tagName === 'SELECT';
    const text = select ? el.selectedOptions[0]?.text : ['text', 'search', 'email', 'url', 'number', 'password', ''].includes(el.type) ? el.value || el.placeholder : '';
    if (!text) continue;
    pen.font = `${s.fontStyle} ${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
    // Chrome's clientWidth of a text field is already without its padding, that of a select is not
    const room = select ? el.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight) - (s.appearance !== 'none' ? 18 : 0) : el.clientWidth;
    if (room < 40) { found.push(['Cut off', `field "${short(text)}"`, where(el)]); continue; }   // not one word to be seen
    // as for other text: "…" may end words, never a number
    if (pen.measureText(text).width > room + 2 && (numeric(text) || select || s.textOverflow !== 'ellipsis')) found.push([numeric(text) ? 'Shortened number' : 'Cut off', `field "${short(text)}"`, where(el)]);
  }

  // buttons and links of their own, not words in a sentence
  for (const el of (scope || document.body).querySelectorAll('button, a[href], [role=button], [role=tab], [role=switch], [role=radio], summary, input[type=button], input[type=submit]')) {
    if (!shown(el)) continue;
    const plain = css(el);   // a word in a sentence: in the line, without a surface or a frame of its own
    if (plain.display.startsWith('inline') && alpha(plain.backgroundColor) === 0 && parseFloat(plain.borderTopWidth) === 0
      && [...el.parentElement.childNodes].some((n) => n.nodeType === 3 && n.nodeValue.trim())) continue;
    const after = getComputedStyle(el, '::after');   // a button stretched over its card
    const stretched = after.content !== 'none' && after.position === 'absolute' && after.top === '0px' && after.left === '0px' && after.bottom === '0px';
    let box = (stretched ? el.offsetParent || el : el.closest('label') || el).getBoundingClientRect();
    if (box.width < 2 || box.height < 2) continue;
    if (box.width >= 39.5 && box.height >= 39.5) continue;
    const name = el.getAttribute('aria-label') || el.title || el.innerText?.trim() || el.querySelector('svg')?.getAttribute('class')?.match(/lucide-[a-z0-9-]+/)?.[0] || el.tagName.toLowerCase();
    found.push(['Small button', `"${short(name)}" ${Math.round(box.width)}×${Math.round(box.height)}`, where(el)]);
  }
  return found;
}
