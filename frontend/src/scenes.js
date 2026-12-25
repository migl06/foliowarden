// The full-screen scenes of the day's occasions, drawn on a canvas. A scene gets the seconds since it began (t),
// the step since the last frame (dt) and the size; it stops making new things after SPAWN seconds.
export const SPAWN = 5;
export const LENGTH = 7;

const TAU = Math.PI * 2;
const rand = (a, b) => a + Math.random() * (b - a);
const any = (list) => list[Math.floor(Math.random() * list.length)];
const PARTY = ['#34d399', '#38bdf8', '#a78bfa', '#f472b6', '#facc15', '#fb923c'];
const clamp01 = (v) => Math.max(0, Math.min(1, v));

// moves, ages and drops the particles of a list
function move(list, dt, gravity = 0, drag = 0) {
  const keep = (1 - drag) ** (dt * 60);
  for (let i = list.length - 1; i >= 0; i--) {
    const p = list[i];
    p.life -= dt;
    p.vy += gravity * dt;
    p.vx *= keep; p.vy *= keep;
    p.x += p.vx * dt; p.y += p.vy * dt;
    if (p.life <= 0) list.splice(i, 1);
  }
}

function dot(ctx, x, y, r, color, alpha) {
  ctx.globalAlpha = clamp01(alpha);
  ctx.fillStyle = color;
  ctx.beginPath(); ctx.arc(x, y, r, 0, TAU); ctx.fill();
}

function streak(ctx, p, length, color, width, alpha) {
  ctx.globalAlpha = clamp01(alpha);
  ctx.strokeStyle = color; ctx.lineWidth = width; ctx.lineCap = 'round';
  ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(p.x - p.vx * length, p.y - p.vy * length); ctx.stroke();
}

function burst(list, x, y, color, n, speed) {
  for (let i = 0; i < n; i++) {
    const a = rand(0, TAU), v = speed * Math.sqrt(rand(0.05, 1));
    const life = rand(0.9, 1.7);
    list.push({ x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, life, max: life, color });
  }
}

function sparkle(ctx, sparks) {
  ctx.globalCompositeOperation = 'lighter';
  for (const p of sparks) streak(ctx, p, 0.05, p.color, 2.5, (p.life / p.max) * 1.4);
  ctx.globalCompositeOperation = 'source-over';
}

function fireworks() {
  const rockets = [], sparks = [];
  let next = 0;
  return (ctx, t, dt, w, h) => {
    if (t < SPAWN && t >= next) {
      next = t + rand(0.22, 0.45);
      const top = rand(0.12, 0.45) * h, life = rand(0.7, 1);
      rockets.push({ x: rand(0.1, 0.9) * w, y: h, vx: rand(-40, 40), vy: (top - h) / life, life, color: any(PARTY) });
    }
    for (const r of rockets) if (r.life - dt <= 0) burst(sparks, r.x, r.y, r.color, 90, Math.min(w, h) * 0.55);
    move(rockets, dt);
    move(sparks, dt, 130, 0.035);
    for (const r of rockets) streak(ctx, r, 0.08, '#fef3c7', 3, 0.9);
    sparkle(ctx, sparks);
  };
}

function confetti() {
  const paper = [];
  let fired = 0;
  const cannon = (w, h, left, n) => {
    for (let i = 0; i < n; i++) {
      const a = left ? rand(-1.35, -0.75) : rand(-2.4, -1.8), v = rand(0.6, 1.7) * h;
      paper.push({ x: left ? 0 : w, y: h, vx: Math.cos(a) * v, vy: Math.sin(a) * v, life: rand(4, 6), turn: rand(0, TAU), spin: rand(-9, 9), size: rand(7, 13), color: any(PARTY) });
    }
  };
  return (ctx, t, dt, w, h) => {
    if (fired < 3 && t >= fired * 1.1) { cannon(w, h, true, 90); cannon(w, h, false, 90); fired++; }
    move(paper, dt, h * 0.75, 0.028);
    for (const p of paper) {
      p.turn += p.spin * dt;
      ctx.save();
      ctx.translate(p.x + Math.sin(p.turn) * 6, p.y);
      ctx.rotate(p.turn * 0.5);
      ctx.globalAlpha = clamp01(p.life);
      ctx.fillStyle = p.color;
      ctx.fillRect(-p.size / 2, -p.size / 3, p.size, p.size * 0.66 * Math.cos(p.turn));
      ctx.restore();
    }
  };
}

function coins() {
  const all = [];
  let due = 0;
  return (ctx, t, dt, w, h) => {
    if (t < SPAWN) {
      for (due += dt * 45; due >= 1; due--) all.push({ x: rand(0, w), y: -30, vx: rand(-20, 20), vy: rand(80, 260), life: 6, turn: rand(0, TAU), spin: rand(3, 9), r: rand(9, 18) });
    }
    move(all, dt, 420);
    for (const c of all) {
      c.turn += c.spin * dt;
      const face = Math.abs(Math.cos(c.turn));
      ctx.save();
      ctx.translate(c.x, c.y);
      ctx.scale(Math.max(0.12, face), 1);
      dot(ctx, 0, 0, c.r, '#b45309', 1);
      dot(ctx, 0, 0, c.r * 0.86, '#fbbf24', 1);
      dot(ctx, 0, 0, c.r * 0.56, '#fde68a', 1);
      ctx.fillStyle = '#b45309';
      ctx.font = `bold ${c.r}px sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText('€', 0, 1);
      ctx.restore();
      if (face > 0.97) dot(ctx, c.x - c.r * 0.35, c.y - c.r * 0.35, 3, '#fff', 0.9);
    }
  };
}

// nose to the right, turned into the direction of flight
function drawRocket(ctx, x, y, angle, size) {
  const shape = (color, path) => { ctx.fillStyle = color; ctx.beginPath(); path(); ctx.fill(); };
  ctx.save();
  ctx.translate(x, y); ctx.rotate(angle); ctx.scale(size, size); ctx.globalAlpha = 1;
  for (const side of [-1, 1]) shape('#f43f5e', () => { ctx.moveTo(-8, side * 14); ctx.lineTo(-40, side * 34); ctx.lineTo(-32, side * 8); });
  shape('#e2e8f0', () => { ctx.moveTo(46, 0); ctx.quadraticCurveTo(18, -24, -34, -13); ctx.lineTo(-34, 13); ctx.quadraticCurveTo(18, 24, 46, 0); });
  shape('#f43f5e', () => { ctx.moveTo(46, 0); ctx.quadraticCurveTo(36, -10, 24, -14); ctx.lineTo(24, 14); ctx.quadraticCurveTo(36, 10, 46, 0); });
  shape('#0f172a', () => ctx.arc(6, 0, 9, 0, TAU));
  shape('#38bdf8', () => ctx.arc(6, 0, 6, 0, TAU));
  ctx.restore();
}

function rocket() {
  const flame = [], stars = [];
  return (ctx, t, dt, w, h) => {
    if (t < SPAWN) stars.push({ x: rand(0, w * 1.4), y: rand(-h * 0.4, h), vx: -w * 0.9, vy: h * 0.9, life: 0.9 });
    // from the lower left to the upper right, faster and faster
    const p = clamp01(t / 3.6) ** 1.8;
    const x = -60 + p * (w + 180), y = h * 0.92 - p * (h * 1.15) + Math.sin(t * 7) * 4;
    const angle = Math.atan2(-h * 1.15, w + 180);
    if (p < 1) for (let i = 0; i < 6; i++) {
      const a = angle + Math.PI + rand(-0.28, 0.28), v = rand(120, 420), life = rand(0.5, 1.5);
      flame.push({ x: x - Math.cos(angle) * 34, y: y - Math.sin(angle) * 34, vx: Math.cos(a) * v, vy: Math.sin(a) * v, life, max: life, color: any(['#fef3c7', '#facc15', '#fb923c', '#f43f5e']) });
    }
    move(stars, dt);
    move(flame, dt, 90, 0.04);
    for (const s of stars) streak(ctx, s, 0.06, '#bae6fd', 1.5, s.life * 0.6);
    ctx.globalCompositeOperation = 'lighter';
    for (const f of flame) dot(ctx, f.x, f.y, 2 + 9 * (f.life / f.max), f.color, (f.life / f.max) * 0.6);
    ctx.globalCompositeOperation = 'source-over';
    if (p < 1) {
      drawRocket(ctx, x, y, angle, Math.max(1, Math.min(w, h) / 600));
    }
  };
}

// a glowing line that draws itself along fixed points (x, y as shares of the screen); returns its head
function line(ctx, path, share, w, h, color) {
  const at = share * (path.length - 1), whole = Math.floor(at);
  const pts = path.slice(0, whole + 1).map(([x, y]) => [x * w, y * h]);
  if (whole < path.length - 1) {
    const [a, b] = [path[whole], path[whole + 1]], f = at - whole;
    pts.push([(a[0] + (b[0] - a[0]) * f) * w, (a[1] + (b[1] - a[1]) * f) * h]);
  }
  ctx.strokeStyle = color; ctx.lineJoin = 'round'; ctx.lineCap = 'round';
  ctx.globalCompositeOperation = 'lighter';
  for (const [width, alpha] of [[22, 0.1], [10, 0.25], [4, 0.95]]) {
    ctx.lineWidth = width; ctx.globalAlpha = alpha;
    ctx.beginPath(); pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y))); ctx.stroke();
  }
  ctx.globalCompositeOperation = 'source-over';
  const [x, y] = pts[pts.length - 1];
  dot(ctx, x, y, 7, '#fff', 0.95);
  return [x, y];
}

const DOWN_UP = [[0, 0.5], [0.08, 0.56], [0.14, 0.52], [0.24, 0.7], [0.3, 0.66], [0.42, 0.9], [0.5, 0.74], [0.56, 0.78], [0.66, 0.52], [0.73, 0.58], [0.84, 0.28], [0.9, 0.33], [0.96, 0.09]];
const DOWN = [[0, 0.12], [0.1, 0.2], [0.16, 0.16], [0.3, 0.38], [0.36, 0.32], [0.48, 0.55], [0.57, 0.5], [0.68, 0.72], [0.75, 0.67], [0.86, 0.84], [0.92, 0.8], [1, 0.95]];

function rebound() {
  const sparks = [];
  let landed = 0;
  return (ctx, t, dt, w, h) => {
    const share = clamp01(t / 3.2);
    const [x, y] = line(ctx, DOWN_UP, share, w, h, share < 0.45 ? '#f43f5e' : '#34d399');
    if (share >= 0.42 && landed === 0) { burst(sparks, 0.42 * w, 0.9 * h, '#38bdf8', 70, 380); landed = 1; }
    if (share >= 1 && t < SPAWN && t > 3.2 + (landed - 1) * 0.5) { burst(sparks, x + rand(-90, 20), y + rand(-20, 120), any(PARTY), 80, 380); landed++; }
    move(sparks, dt, 220, 0.03);
    sparkle(ctx, sparks);
  };
}

function plunge() {
  const shards = [];
  let hit = false;
  return (ctx, t, dt, w, h) => {
    const share = clamp01(t / 3.4) ** 1.3;
    const [x, y] = line(ctx, DOWN, share, w, h, '#f43f5e');
    if (t < SPAWN && share < 1 && Math.random() < 0.6) shards.push({ x, y, vx: rand(-90, 60), vy: rand(-60, 80), life: rand(0.8, 1.6), turn: rand(0, TAU), size: rand(4, 11) });
    if (share >= 1 && !hit) {
      hit = true;
      for (let i = 0; i < 90; i++) shards.push({ x: x - 8, y, vx: rand(-520, 60), vy: rand(-520, 40), life: rand(1.2, 2.6), turn: rand(0, TAU), size: rand(6, 18) });
    }
    move(shards, dt, 620, 0.012);
    for (const s of shards) {
      s.turn += dt * 6;
      ctx.save();
      ctx.translate(s.x, s.y); ctx.rotate(s.turn);
      ctx.globalAlpha = clamp01(s.life);
      ctx.fillStyle = '#fb7185';
      ctx.beginPath(); ctx.moveTo(-s.size / 2, s.size / 3); ctx.lineTo(0, -s.size / 2); ctx.lineTo(s.size / 2, s.size / 4); ctx.fill();
      ctx.restore();
    }
  };
}

function flames() {
  const embers = [];
  let due = 0;
  return (ctx, t, dt, w, h) => {
    if (t < SPAWN) {
      for (due += dt * 190; due >= 1; due--) {
        const life = rand(1, 3.2);
        embers.push({ x: rand(0, w), y: h + 10, vx: rand(-30, 30), vy: -rand(0.12, 0.45) * h, life, max: life, r: rand(2, 9), sway: rand(0, TAU) });
      }
    }
    move(embers, dt, -30);
    ctx.globalCompositeOperation = 'lighter';
    for (const e of embers) {
      const left = e.life / e.max;
      const color = left > 0.66 ? '#fde047' : left > 0.33 ? '#fb923c' : '#ef4444';
      const x = e.x + Math.sin(t * 3 + e.sway) * 14;
      dot(ctx, x, e.y, e.r * left * 2.6, color, left * 0.16);
      dot(ctx, x, e.y, e.r * left, color, left);
    }
    ctx.globalCompositeOperation = 'source-over';
  };
}

function rain(heavy) {
  const drops = [], splashes = [];
  let due = 0, bolt = null, strike = 0.5;
  return (ctx, t, dt, w, h) => {
    const slant = heavy ? 220 : 60;
    if (t < SPAWN + 0.8) {
      for (due += dt * (heavy ? 420 : 150) * Math.min(1.6, w / 900); due >= 1; due--) drops.push({ x: rand(-slant, w), y: -20, vx: slant, vy: rand(700, 1100) * (heavy ? 1.25 : 0.8), life: 3, floor: h - rand(0, 40) });
    }
    move(drops, dt);
    for (let i = drops.length - 1; i >= 0; i--) {
      const d = drops[i];
      if (d.y < d.floor) continue;
      splashes.push({ x: d.x, y: d.floor, vx: 0, vy: 0, life: 0.4 });
      drops.splice(i, 1);
    }
    move(splashes, dt);
    for (const d of drops) streak(ctx, d, 0.022, '#93c5fd', heavy ? 1.6 : 1.3, 0.55);
    for (const s of splashes) {
      ctx.globalAlpha = s.life * 1.5; ctx.strokeStyle = '#93c5fd'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.ellipse(s.x, s.y, (0.4 - s.life) * 40, (0.4 - s.life) * 10, 0, 0, TAU); ctx.stroke();
    }
    if (!heavy) return;
    // few and soft flashes: no flicker
    if (t >= strike && t < SPAWN) {
      let x = rand(0.15, 0.85) * w, y = 0;
      bolt = { born: t, pts: [[x, y]] };
      while (y < h * 0.75) { x += rand(-60, 60); y += rand(30, 80); bolt.pts.push([x, y]); }
      strike = t + rand(1.7, 2.4);
    }
    const age = bolt ? t - bolt.born : 1;
    if (age < 0.45) {
      const glow = 1 - age / 0.45;
      ctx.globalAlpha = 0.14 * glow; ctx.fillStyle = '#e0e7ff'; ctx.fillRect(0, 0, w, h);
      ctx.strokeStyle = '#e0e7ff'; ctx.lineJoin = 'round';
      for (const [width, alpha] of [[12, 0.2], [3, 1]]) {
        ctx.lineWidth = width; ctx.globalAlpha = alpha * glow;
        ctx.beginPath(); bolt.pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y))); ctx.stroke();
      }
    }
  };
}

const SCENES = { fireworks, confetti, coins, rocket, rebound, plunge, flames, storm: () => rain(true), rain: () => rain(false) };
const BY_EVENT = {
  'win.record': 'fireworks', 'win.recovered': 'rebound', 'win.mark': 'coins', 'win.high': 'fireworks', 'win.run': 'rocket', 'win.rebound': 'rebound',
  'win.streak': 'flames', 'win.best_month': 'coins', 'win.month': 'confetti', 'win.week': 'confetti', 'win.turnaround': 'rebound', 'win.swing': 'confetti',
  'loss.record': 'storm', 'loss.run': 'plunge', 'loss.drawdown': 'plunge', 'loss.streak': 'storm', 'loss.month': 'rain', 'loss.week': 'rain', 'loss.turnaround': 'plunge', 'loss.swing': 'storm',
};

export const sceneFor = (b) => SCENES[BY_EVENT[`${b.tone}.${b.kind}`] || (b.tone === 'win' ? 'confetti' : 'rain')]();
