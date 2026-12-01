// Mask studio engine: one list of events makes both the sound and the mask, so they cannot drift.
// Everything here is used twice: live in the page, and again for the export (offline audio, one picture per
// latent frame). There is no second implementation anywhere else.

export const W = 832, H = 480, HALF = H / 2, EDGE = W / H;      // mask units: half the frame's height is 1
export const DRUMS = ['kick', 'snare', 'hat'];
export const VOICES = ['kick', 'snare', 'hat', 'bass', 'lead'];
export const NOTES = ['bass', 'lead'];                             // the voices written as notes; the lead sounds two octaves above the bass
export const SHAPES = {                                           // sides, how far the sides are pulled in, turn
  circle: [0, 0, 0], triangle: [3, 0, 0], diamond: [4, 0, 0], square: [4, 0, 45], pentagon: [5, 0, 0],
  hexagon: [6, 0, 0], flower: [5, 0.45, 0], star: [5, 0.9, 0],
};
// What a voice can draw. Every gesture adds outlines to one path that is filled by the even-odd rule, so a
// shape drawn inside a filled band shows as a hole: all voices share one picture.
export const GESTURES = {
  none: { label: 'nothing', uses: [] },
  rings: { label: 'rings from the centre', uses: ['shape', 'speed', 'spin'] },
  pulse: { label: 'centre swells and shrinks', uses: ['shape', 'size', 'decay'] },
  flip: { label: 'centre flips on and off', uses: ['shape', 'size'] },
  gate: { label: 'centre shape on each hit, then off', uses: ['shape', 'size', 'hold'] },
  sweep: { label: 'wipe across the frame', uses: ['decay'] },
  masses: { label: 'ring of masses, stepping round', uses: ['count', 'spread', 'size', 'step', 'turn', 'hold'] },
  chase: { label: 'lights running round a ring', uses: ['count', 'start', 'spread', 'size', 'turn', 'hold'] },
  size: { label: 'disc sized by pitch', uses: ['shape', 'size'] },
  position: { label: 'disc placed by pitch', uses: ['size', 'spread'] },
  // organic motion: many small bodies moved by simple rules. Each hit is a step of the rule.
  flock: { label: 'flock following a wandering point', uses: ['count', 'size', 'spread', 'decay'] },
  cells: { label: 'cell that splits on each hit', uses: ['count', 'size', 'spread', 'decay', 'turn', 'start'] },
  branches: { label: 'branches forking on each hit', uses: ['count', 'size', 'spread', 'decay', 'turn', 'start'] },
  spiral: { label: 'seed spiral, one seed per hit', uses: ['count', 'size', 'spread', 'decay', 'turn', 'start'] },
  growth: { label: 'colony growing on each hit', uses: ['count', 'size', 'decay', 'start'] },
  coil: { label: 'spiral arm, longer on each hit', uses: ['count', 'size', 'spread', 'decay', 'turn', 'start'] },
};
export const RANGES = {                                           // min, max, step, unit
  speed: [0.1, 1.5, 0.05, 'heights/s'], spin: [-40, 40, 1, '°/s'], size: [0.05, 2.5, 0.05, 'heights'],
  decay: [0.1, 3, 0.05, 's'], count: [1, 16, 1, ''], spread: [0, 1.4, 0.05, 'heights'],
  hold: [0, 3, 0.05, 's'],            // how long a shape stays after a hit; for masses 0 means they stay
  step: [0, 1, 0.05, 'places'],       // how far the masses move round on each hit
  turn: [0, 360, 5, '°'],             // where the ring of masses starts
  start: [0, 40, 1, 'hits done'],     // organic motion: how many hits have already happened when the section begins
};
export const GESTURE_DEFAULTS = { type: 'none', shape: 'circle', speed: 0.5, spin: 0, size: 0.5, decay: 0.5, count: 3, spread: 0.6, hold: 0, step: 0.5, turn: 0, start: 0 };

const ease = (t) => { t = Math.min(1, Math.max(0, t)); return t * t * (3 - 2 * t); };
const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
export const hex = (c) => '#' + c.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('');
export const rgb = (text) => [1, 3, 5].map((i) => parseInt(text.slice(i, i + 2), 16));

// ---------------------------------------------------------------------------------------------- the events
export function events(comp) {
  const step = 60 / comp.bpm / 4;                                 // a sixteenth note, in seconds
  const ev = { kick: [], snare: [], hat: [], bass: [], lead: [], riser: [], impact: [] };
  const bar = comp.steps || 16;                                   // sixteenths in a bar: 16 is 4/4, 14 is 7/8, 20 is 5/4, 12 is 3/4
  const sections = [];
  let at = 0;
  comp.sections.forEach((s, i) => {
    const start = at, steps = s.bars * bar, loop = (s.patternBars || 1) * bar, end = start + steps * step;
    at = end;
    sections.push({ index: i, name: s.name, start, end, steps, loop });
    for (const v of DRUMS) {
      const p = s.patterns[v] || [];
      for (let k = 0; k < steps; k++) {
        const vel = p[k % loop] || 0;
        if (vel > 0) ev[v].push({ t: start + k * step, vel, sec: i });
      }
    }
    for (const voice of NOTES) for (let c = 0; c * loop < steps; c++) {
      for (const n of s.patterns[voice] || []) {
        const k = c * loop + n.step;
        if (n.step >= loop || k >= steps) continue;
        const t = start + k * step;
        ev[voice].push({ t, vel: 1, pitch: n.pitch, len: Math.min(n.len * step, end - t), sec: i });
      }
    }
    if (s.riser) ev.riser.push({ t: start, len: end - start, vel: 1, sec: i });
    if (s.impact) ev.impact.push({ t: start, vel: 1, sec: i });
  });
  for (const v in ev) ev[v].sort((a, b) => a.t - b.t);
  return { step, bar, sections, ev, music: at, duration: at + (comp.tail ?? 3) };
}

export const sectionAt = (E, t) => E.sections.find((s) => t < s.end) || E.sections[E.sections.length - 1];
// The moment the model is shown: one picture per latent frame, at the frame's centre.
export const frameTime = (f) => (4 * f - 1.5) / 16;
export const frames = (E) => Math.floor(E.duration * 4);
// What the film shows at a moment: picture f is on screen for the four video frames (4f - 3 .. 4f), and the
// sound in the film is ``lead`` seconds later than the song's own clock (see renderAudio).
export const modelTime = (t, lead = 0) => { const f = Math.floor((16 * (t + lead) + 3) / 4); return f < 1 ? t : frameTime(f); };

// ---------------------------------------------------------------------------------------------- the mask
function outline(path, cx, cy, radius, shape, turn = 0) {
  const [sides, star, own] = SHAPES[shape] || SHAPES.circle;
  const r = radius * HALF;
  if (r <= 0.5) return;
  if (!sides) { path.moveTo(cx + r, cy); path.arc(cx, cy, r, 0, 2 * Math.PI); path.closePath(); return; }
  const part = 2 * Math.PI / sides, twist = (turn + own) * Math.PI / 180, n = 240;
  for (let i = 0; i < n; i++) {
    const th = 2 * Math.PI * i / n, a = th + Math.PI / 2 - twist;
    const k = star ? 1 + star * (1 - Math.cos(sides * a)) / 2
      : Math.cos(((a % part) + part) % part - part / 2) / Math.cos(part / 2);
    const x = cx + r / k * Math.cos(th), y = cy + r / k * Math.sin(th);
    if (i) path.lineTo(x, y); else path.moveTo(x, y);
  }
  path.closePath();
}
const everything = (path) => path.rect(-200, -200, W + 400, H + 400);
// How large an outline of this shape must be before it has left the frame entirely.
const gone = (shape) => { const [sides, star] = SHAPES[shape] || SHAPES.circle; return 2.05 * (sides ? (star ? 1 + star : 1 / Math.cos(Math.PI / sides)) : 1); };

function draw(path, g, list, t, voice, sec) {
  const cx = W / 2, cy = H / 2, inside = t >= sec.start && t < sec.end;      // swells, flips and masses live only in their own section
  if (g.type === 'rings') {
    let past = 0;
    for (const e of list) {
      const age = t - e.t;
      if (age < 0) break;
      const radius = 0.08 + g.speed * age;
      if (radius > gone(g.shape)) past++; else outline(path, cx, cy, radius, g.shape, g.spin * age);
    }
    if (past % 2) everything(path);                               // rings that have left still flip the whole frame
  } else if (g.type === 'pulse') {
    const e = list.filter((x) => x.t <= t).pop();
    if (inside && e && t - e.t < g.decay) outline(path, cx, cy, g.size * (0.6 + 0.4 * e.vel) * Math.pow(1 - (t - e.t) / g.decay, 1.5), g.shape);
  } else if (g.type === 'gate') {                                 // held, then gone: reads on fast hits where a swell does not
    const e = list.filter((x) => x.t <= t).pop();
    if (inside && e && t - e.t < (g.hold || 0.25)) outline(path, cx, cy, g.size * (0.6 + 0.4 * e.vel), g.shape);
  } else if (g.type === 'flip') {
    if (inside && list.filter((x) => x.t <= t).length % 2) outline(path, cx, cy, g.size, g.shape);
  } else if (g.type === 'sweep') {
    let done = 0;
    for (const e of list) {
      const age = t - e.t;
      if (age < 0) break;
      if (age >= g.decay) done++; else path.rect(-200, -200, 200 + W * ease(age / g.decay), H + 400);
    }
    if (done % 2) everything(path);
  } else if (g.type === 'chase' && inside) {                      // ``count`` places on a ring, ``start`` of them lit and evenly spaced; every hit moves the lights one place round
    const hits = list.filter((x) => x.t <= t), last = hits[hits.length - 1];
    if (!last || (g.hold > 0 && t - last.t >= g.hold)) return;
    const n = Math.max(1, Math.round(g.count)), lit = Math.max(1, Math.min(n, Math.round(g.start || 1)));
    for (let i = 0; i < lit; i++) {
      const place = (hits.length - 1 + Math.round(i * n / lit)) % n, a = 2 * Math.PI * place / n - Math.PI / 2 + g.turn * Math.PI / 180;
      outline(path, cx + g.spread * HALF * 1.2 * Math.cos(a), cy + g.spread * HALF * Math.sin(a), g.size, 'circle');
    }
  } else if (g.type === 'masses' && inside) {
    const hits = list.filter((x) => x.t <= t), last = hits[hits.length - 1];
    const n = Math.round(g.count), since = last ? t - last.t : 9;
    if (g.hold > 0 && !(last && since < g.hold)) return;           // with a hold they show only for that long after a hit
    const turn = (hits.length - 1 + ease(since / 0.18)) * g.step * 2 * Math.PI / n + g.turn * Math.PI / 180;   // part of a place round on every hit
    const size = g.hold > 0 ? g.size : g.size * (1 + 0.35 * Math.max(0, 1 - since / 0.4)) * ease((t - sec.start) / 0.15) * ease((sec.end - t) / 0.15);
    for (let i = 0; i < n; i++) {
      const a = turn + 2 * Math.PI * i / n - Math.PI / 2;
      outline(path, cx + g.spread * HALF * Math.cos(a), cy + g.spread * HALF * Math.sin(a), size, 'circle');
    }
  } else if (g.type === 'size' || g.type === 'position') {
    const e = list.filter((x) => x.t <= t).pop();                 // only the newest note: two at once would cut a hole
    if (e) {
      const age = t - e.t, len = e.len ?? 0.3;
      if (age > len + 0.12) return;
      const open = ease(age / 0.08) * (1 - ease((age - len) / 0.12)), pitch = Math.min(1, Math.max(0, (e.pitch ?? 0) / 12));
      if (g.type === 'size') outline(path, cx, cy, g.size * (1 - 0.65 * pitch) * open, g.shape);     // low notes are large
      else outline(path, cx + (pitch - 0.5) * 2 * g.spread * HALF, cy, g.size * open, 'circle');   // low left, high right; the far edges are not read
    }
  }
}

// ---- organic motion. These are drawn as solid bodies (overlaps join, they do not cut holes). Each is a pure
// function of the hits and the time, with its randomness fixed by the section, so a frame can be drawn on its own.
const ORGANIC = new Set(['flock', 'cells', 'branches', 'spiral', 'growth', 'coil']);
function dice(seed) { let a = seed >>> 0; return () => { a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
function organic(path, g, list, t, sec) {
  if (t < sec.start || t >= sec.end) return;
  // ``start`` hits are taken as long past, so a section can pick up where the one before left off
  if (g.start > 0 && g.type !== 'flock') list = [...Array(Math.round(g.start))].map(() => ({ t: sec.start - 100, vel: 1 })).concat(list);
  const cx = W / 2, cy = H / 2, hits = list.filter((e) => e.t <= t), last = hits[hits.length - 1], since = last ? t - last.t : 9;
  const body = (x, y, r) => { if (r * HALF > 0.6) { path.moveTo(cx + (x + r) * HALF, cy + y * HALF); path.arc(cx + x * HALF, cy + y * HALF, r * HALF, 0, 2 * Math.PI); } };
  // the flock's path is its section's own; a tree or a colony is fixed by its settings, so it is the same one in every section
  const rand = dice(g.type === 'flock' ? 977 + sec.index * 131 : 977 + Math.round(g.count * 31 + g.size * 7001 + g.spread * 1009 + g.turn)), grow = Math.max(0.05, g.decay);
  if (g.type === 'flock') {                                       // a loose crowd that trails after a point; the point moves on each hit
    const way = [[0, 0]];
    for (let k = 0; k < list.length; k++) way.push([(rand() * 2 - 1) * g.spread * 1.7, (rand() * 2 - 1) * g.spread * 0.65]);
    const leader = (time) => {
      const k = list.filter((e) => e.t <= time).length;
      if (!k) return way[0];
      const u = ease((time - list[k - 1].t) / grow);
      return [way[k - 1][0] + (way[k][0] - way[k - 1][0]) * u, way[k - 1][1] + (way[k][1] - way[k - 1][1]) * u];
    };
    const n = Math.round(g.count), burst = 1 + 1.2 * Math.exp(-since / 0.25);        // startled apart on the hit, then closing up
    for (let i = 0; i < n; i++) {
      const [x, y] = leader(t - i * 0.06), a = i * 2.399 + 0.5 * t * (i % 2 ? 1 : -1), far = g.size * 2.3 * Math.sqrt((i + 0.5) / n) * burst;
      body(x + far * Math.cos(a), y + far * 0.8 * Math.sin(a), g.size * (0.8 + 0.1 * ((i * 7) % 5)));
    }
  } else if (g.type === 'cells') {                                // one cell; every hit each cell pinches into two, until ``count`` of them
    const most = Math.floor(Math.log2(Math.max(1, Math.round(g.count)))), gens = Math.min(hits.length, most);
    const done = [...Array(gens)].map((_, j) => ease((t - hits[j].t) / grow)), sum = done.reduce((a, b) => a + b, 0);
    const pulse = hits.length > most ? 1 + 0.18 * Math.exp(-since / 0.2) : 1, r = g.size / Math.pow(1.3, sum) * pulse;
    for (let c = 0; c < 1 << gens; c++) {
      let x = 0, y = 0;
      for (let j = 0; j < gens; j++) {
        const a = (g.turn + j * 90 + (j >= 2 ? 45 : 0)) * Math.PI / 180, d = g.spread / Math.pow(1.5, j) * done[j] * ((c >> j) & 1 ? 1 : -1);
        x += d * 1.35 * Math.cos(a); y += d * Math.sin(a);
      }
      body(x, y, r);
    }
  } else if (g.type === 'branches') {                             // arms from the centre; every hit each tip forks in two
    const arms = Math.max(2, Math.round(g.count)), most = 4, limb = (x0, y0, a, gen) => {
      const bend = [0.45 + 0.35 * rand(), 0.45 + 0.35 * rand()], len = g.spread * Math.pow(0.7, gen) * (0.85 + 0.3 * rand());
      const u = gen < hits.length ? ease((t - hits[gen].t) / grow) : 0, w = g.size * Math.pow(0.78, gen);
      const x1 = x0 + len * u * 1.25 * Math.cos(a), y1 = y0 + len * u * Math.sin(a);
      if (u > 0) {
        const nx = -Math.sin(a) * w, ny = Math.cos(a) * w * 1.0;
        path.moveTo(cx + (x0 + nx) * HALF, cy + (y0 + ny) * HALF); path.lineTo(cx + (x1 + nx) * HALF, cy + (y1 + ny) * HALF);
        path.lineTo(cx + (x1 - nx) * HALF, cy + (y1 - ny) * HALF); path.lineTo(cx + (x0 - nx) * HALF, cy + (y0 - ny) * HALF); path.closePath();
        body(x1, y1, w * (gen === Math.min(hits.length, most) - 1 ? 1.7 : 1));       // a bud on the newest tips
      }
      if (gen + 1 < most) { limb(x1, y1, a - bend[0], gen + 1); limb(x1, y1, a + bend[1], gen + 1); }
    };
    body(0, 0, g.size * 1.3 * ease((t - sec.start) / 0.3));
    for (let i = 0; i < arms; i++) limb(0, 0, (g.turn + i * 360 / arms - 90) * Math.PI / 180, 0);
  } else if (g.type === 'spiral') {                               // every hit a seed is born at the centre and pushes the others out
    const u = ease(since / grow);
    for (let i = 0; i < hits.length; i++) {
      const m = hits.length - 1 - i + u, far = g.spread * Math.sqrt(m / Math.max(1, g.count)), a = (i * 137.508 + g.turn) * Math.PI / 180;
      if (far < 2.3) body(far * 1.2 * Math.cos(a), far * Math.sin(a), g.size * Math.min(1, 0.35 + 0.65 * m));
    }
  } else if (g.type === 'coil') {                                 // one thick spiral arm: every hit adds a third of a turn, up to ``count`` turns
    const turns = Math.min(g.count, (Math.max(0, hits.length - 1) + (hits.length ? ease(since / grow) : 0)) / 3 + 0.35);
    const steps = Math.max(2, Math.round(turns * 70)), most = Math.max(0.5, g.count), spin = (g.turn + 40 * hits.length) * Math.PI / 180;
    for (let k = 0; k <= steps; k++) {
      const u = k / steps * turns, a = u * 2 * Math.PI + spin, far = g.spread * (0.06 + 0.94 * u / most);
      body(far * 1.15 * Math.cos(a), far * Math.sin(a), g.size * (0.45 + 0.55 * u / most));     // thicker as it winds outward
    }
  } else if (g.type === 'growth') {                               // a colony: every hit ``count`` new bodies settle against the old ones
    const each = Math.max(1, Math.round(g.count)), pts = [[0, 0]];
    body(0, 0, g.size * ease((t - sec.start) / 0.3));
    for (let k = 0; k < list.length && pts.length < 90; k++) for (let j = 0; j < each; j++) {
      let x = 0, y = 0;
      for (let tries = 0; tries < 6; tries++) {
        const from = pts[Math.floor(rand() * pts.length)], a = rand() * 2 * Math.PI;
        x = from[0] + g.size * 1.9 * Math.cos(a); y = from[1] + g.size * 1.7 * Math.sin(a);
        if (Math.abs(x) < 1.55 && Math.abs(y) < 0.85) break;
      }
      pts.push([x, y]);
      if (k < hits.length) body(x, y, g.size * (0.75 + 0.5 * rand()) * ease((t - hits[k].t - j * 0.03) / grow)); else rand();
    }
  }
}

// ---- colour themes: a dark ground and three shape colours that belong together. A voice's gesture draws in colour 1, 2
// or 3 (its ``tone``); applying a theme sets every section's ground and its three colours. ``words`` are the colour
// words for the prompt, one per colour, so the text and the mask name the same colours.
export const THEMES = {
  lotus: { label: 'Lotus pond', ground: [4, 12, 10], tones: [[60, 140, 80], [235, 120, 150], [245, 205, 110]], words: ['deep leaf green', 'lotus pink', 'golden yellow'] },
  wildfire: { label: 'Wildfire', ground: [8, 7, 6], tones: [[55, 125, 60], [240, 110, 35], [170, 160, 150]], words: ['forest green', 'flame orange', 'ash grey'] },
  meadow: { label: 'Meadow', ground: [6, 10, 6], tones: [[245, 200, 50], [240, 235, 215], [80, 150, 70]], words: ['dandelion yellow', 'soft cream white', 'grass green'] },
  monarch: { label: 'Monarch', ground: [6, 9, 7], tones: [[240, 130, 30], [110, 170, 90], [250, 225, 150]], words: ['monarch orange', 'milkweed green', 'pale gold'] },
  forest_floor: { label: 'Forest floor', ground: [9, 7, 5], tones: [[200, 120, 60], [85, 135, 70], [235, 220, 190]], words: ['russet amber', 'moss green', 'ivory'] },
  glacier: { label: 'Glacier', ground: [5, 9, 13], tones: [[150, 205, 230], [240, 245, 250], [60, 150, 150]], words: ['glacier blue', 'snow white', 'meltwater teal'] },
  rain: { label: 'Rain', ground: [6, 8, 12], tones: [[215, 50, 55], [245, 200, 60], [235, 235, 230]], words: ['crimson red', 'bright yellow', 'white'] },
  dervish: { label: 'Dervish', ground: [10, 7, 5], tones: [[240, 235, 215], [200, 45, 45], [240, 190, 90]], words: ['ivory white', 'deep crimson', 'warm gold'] },
  clay: { label: 'Clay', ground: [8, 6, 5], tones: [[205, 120, 80], [240, 215, 185], [240, 185, 80]], words: ['terracotta', 'pale cream', 'warm gold'] },
  moon_jelly: { label: 'Moon jelly', ground: [4, 6, 12], tones: [[235, 170, 190], [245, 190, 110], [240, 235, 220]], words: ['pale rose', 'amber', 'milky white'] },
  firefly: { label: 'Firefly', ground: [5, 9, 7], tones: [[200, 230, 80], [245, 190, 70], [250, 240, 170]], words: ['yellow-green', 'amber', 'pale gold'] },
  ember: { label: 'Ember', ground: [8, 5, 6], tones: [[240, 140, 50], [215, 60, 50], [250, 215, 120]], words: ['amber', 'crimson', 'pale gold'] },
};
export function applyTheme(comp, name) {
  const theme = THEMES[name];
  if (!theme) return comp;
  comp.theme = name;
  for (const s of comp.sections) { s.ground = [...theme.ground]; s.band = [...theme.tones[0]]; s.tones = [[...theme.tones[1]], [...theme.tones[2]]]; }
  return comp;
}
export const tonesOf = (s) => [s.band, ...(s.tones || [])];      // a section's shape colours: colour 1 is the old single "band"
export function colours(comp, E, t) {
  const here = sectionAt(E, t), s = comp.sections[here.index], next = comp.sections[here.index + 1];
  let band = s.band, ground = s.ground, tones = tonesOf(s);
  const blend = comp.blend ?? 1.0;
  if (next && blend > 0 && t > here.end - blend) {
    const k = ease((t - (here.end - blend)) / blend), after = tonesOf(next);
    band = mix(band, next.band, k); ground = mix(ground, next.ground, k);
    tones = tones.map((c, n) => mix(c, after[n] || after[0], k));
  }
  if (t > E.music) {                                              // go out in the dark
    const k = ease((t - E.music) / Math.max(0.5, (comp.tail ?? 3) * 0.8));
    band = mix(band, ground, k); tones = tones.map((c) => mix(c, ground, k));
  }
  return { band, ground, tones };
}

let scratch = null;
export function drawMask(ctx, comp, E, t) {
  const pad = 48;
  if (!scratch) { scratch = document.createElement('canvas'); scratch.width = W + 2 * pad; scratch.height = H + 2 * pad; }
  const layers = [0, 1, 2].map(() => [new Path2D(), new Path2D()]);       // one pair of paths per shape colour
  const path = layers[0][0];
  comp.sections.forEach((s, i) => {
    // "life": the whole mask of a section scaled about the centre, from life[0] at its start to life[1] at its end
    const sec = E.sections[i], life = Array.isArray(s.life) && t >= sec.start && t < sec.end ? s.life : null;
    const born = sec.start + (s.born || 0);                       // "born": seconds of empty frame before this section's mask appears
    if (s.born && t >= sec.start && t < born) return;
    const mine2 = layers.map((pair) => (life ? [new Path2D(), new Path2D()] : pair));
    for (const v of VOICES) {
      const g = s.mask?.[v];
      if (!g || g.type === 'none') continue;
      const mine = E.ev[v].filter((e) => e.sec === i), set = { ...GESTURE_DEFAULTS, ...g };
      const into = mine2[Math.max(0, Math.min(2, Math.round(g.tone || 0)))];        // the gesture's colour: 0, 1 or 2
      if (ORGANIC.has(g.type)) organic(into[1], set, mine, t, E.sections[i]); else draw(into[0], set, mine, t, v, E.sections[i]);
    }
    if (life) {
      const k = life[0] + (life[1] - life[0]) * ease((t - born) / (sec.end - born));
      const m = new DOMMatrix().translate(W / 2, H / 2).scale(k).translate(-W / 2, -H / 2);
      layers.forEach((pair, n) => { pair[0].addPath(mine2[n][0], m); pair[1].addPath(mine2[n][1], m); });
    }
  });
  if (comp.sections[sectionAt(E, t).index].invert && t < E.music) everything(path);      // this section swaps shape and ground
  const { ground, tones } = colours(comp, E, t), c = scratch.getContext('2d');
  c.fillStyle = hex(ground); c.fillRect(0, 0, scratch.width, scratch.height);
  c.save(); c.translate(pad, pad);
  layers.forEach((pair, n) => { c.fillStyle = hex(tones[n] || tones[0]); c.fill(pair[0], 'evenodd'); c.fill(pair[1]); });   // later colours paint over earlier ones
  c.restore();
  ctx.filter = (comp.soft ?? 14) > 0 ? `blur(${comp.soft ?? 14}px)` : 'none';
  ctx.drawImage(scratch, -pad, -pad);
  ctx.filter = 'none';
}

// ---------------------------------------------------------------------------------------------- the sound
const LEVELS = { kick: 1.0, snare: 0.75, hat: 0.45, bass: 0.7, lead: 0.6, fx: 0.7, bed: 0.6, duck: 0.5, master: 0.7 };
export const levels = (comp) => ({ ...LEVELS, ...(comp.levels || {}) });

function noise(ctx) {
  const buffer = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate), data = buffer.getChannelData(0);
  let seed = 22222;
  for (let i = 0; i < data.length; i++) { seed = (seed * 16807) % 2147483647; data[i] = seed / 1073741823.5 - 1; }
  return buffer;
}

// The mixing desk for one run (a play, or an offline render). Stopping a run silences its desk.
export function desk(ctx, comp, withBed = true) {
  const L = levels(comp), make = (v) => { const g = ctx.createGain(); g.gain.value = v; return g; };
  const out = make(L.master), limit = ctx.createDynamicsCompressor();
  limit.threshold.value = -5; limit.knee.value = 5; limit.ratio.value = 6; limit.attack.value = 0.003; limit.release.value = 0.15;
  const stem = make(1), bed = make(withBed ? L.bed : 0);
  const D = { ctx, out, noise: noise(ctx), bed, L, kick: make(L.kick), snare: make(L.snare), hat: make(L.hat), bass: make(L.bass), lead: make(L.lead), fx: make(L.fx) };
  for (const v of ['kick', 'snare', 'hat', 'bass', 'lead', 'fx']) D[v].connect(stem);
  if (comp.kit === 'orchestra') {                                 // a hall: the stem is also sent through two seconds of decaying noise
    const hall = ctx.createConvolver(), wet = make(0.34), ir = ctx.createBuffer(2, Math.round(ctx.sampleRate * 2.8), ctx.sampleRate), roll = dice(4242);
    for (let c = 0; c < 2; c++) { const d = ir.getChannelData(c); for (let i = 0; i < d.length; i++) d[i] = (roll() * 2 - 1) * Math.pow(1 - i / d.length, 2.6); }
    hall.buffer = ir; stem.connect(wet); wet.connect(hall); hall.connect(limit);
  }
  stem.connect(limit); bed.connect(limit); limit.connect(out); out.connect(ctx.destination);
  return D;
}

function burst(D, dest, when, length, filterType, freq, q = 0.7) {
  const src = D.ctx.createBufferSource(), f = D.ctx.createBiquadFilter(), g = D.ctx.createGain();
  src.buffer = D.noise; src.loop = true; f.type = filterType; f.frequency.value = freq; f.Q.value = q;
  src.connect(f); f.connect(g); g.connect(dest);
  src.start(when, (when * 1.37) % 1.5); src.stop(when + length + 0.05);
  return { g, f };
}
const fall = (param, when, from, to, over) => { param.setValueAtTime(from, when); param.exponentialRampToValueAtTime(Math.max(to, 0.0001), when + over); };

// ---- the cyberpunk kit: the same events, a harder sound. Distortion, metal and a detuned bass that growls.
export const KITS = { synth: 'Synth: clean, 1980s', cyber: 'Cyberpunk: distorted, metallic', orchestra: 'Orchestra: drums, strings, horns, in a hall' };
function grit(D, drive) {                                         // a soft clipper; more drive, more edge
  const shaper = D.ctx.createWaveShaper(), n = 1024, curve = new Float32Array(n);
  for (let i = 0; i < n; i++) { const x = i / (n - 1) * 2 - 1; curve[i] = Math.tanh(drive * x) / Math.tanh(drive); }
  shaper.curve = curve; shaper.oversample = '2x';
  return shaper;
}
function metal(D, dest, when, freqs, level, decay) {              // square waves at unrelated pitches: struck metal
  const g = D.ctx.createGain();
  fall(g.gain, when, level, 0.0005, decay);
  for (const f of freqs) { const o = D.ctx.createOscillator(); o.type = 'square'; o.frequency.value = f; o.connect(g); o.start(when); o.stop(when + decay + 0.05); }
  g.connect(dest);
  return g;
}
function fireCyber(D, voice, e, when, comp, into, loud, v) {
  const ctx = D.ctx;
  if (voice === 'lead') { voice = 'bass'; e = { ...e, pitch: (e.pitch ?? 0) + 24 }; v *= 0.6; }
  if (voice === 'kick') {                                         // a hard, clipped kick with a long low tail
    const o = ctx.createOscillator(), g = ctx.createGain(), dirt = grit(D, 3.5), post = ctx.createGain();
    fall(o.frequency, when, 240, 40, 0.085); fall(g.gain, when, v, 0.001, 0.5); post.gain.value = 0.8;
    o.connect(g); g.connect(dirt); dirt.connect(post); post.connect(D.kick); o.start(when); o.stop(when + 0.55);
    fall(burst(D, D.kick, when, 0.03, 'highpass', 2500).g.gain, when, 0.4 * v, 0.001, 0.03);
    if (D.L.duck > 0) { D.bed.gain.setValueAtTime(D.L.bed * (1 - D.L.duck), when); D.bed.gain.linearRampToValueAtTime(D.L.bed, when + 0.28); }
  } else if (voice === 'snare') {                                 // an anvil: struck metal over a short burst of noise
    const dirt = grit(D, 2.5), post = ctx.createGain(); post.gain.value = 0.7; dirt.connect(post); post.connect(D.snare);
    metal(D, dirt, when, [311, 547, 823, 1217, 1783], 0.2 * v, 0.24);
    fall(burst(D, dirt, when, 0.14, 'highpass', 2600).g.gain, when, 0.7 * v, 0.001, 0.12);
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = 'triangle'; fall(o.frequency, when, 190, 105, 0.07); fall(g.gain, when, 0.5 * v, 0.001, 0.1);
    o.connect(g); g.connect(dirt); o.start(when); o.stop(when + 0.13);
  } else if (voice === 'hat') {                                   // thin and metallic
    const f = ctx.createBiquadFilter(); f.type = 'highpass'; f.frequency.value = 6500; f.connect(D.hat);
    metal(D, f, when, [5237, 6841, 8123, 9377], 0.11 * v, 0.045);
    fall(burst(D, D.hat, when, 0.04, 'highpass', 9500).g.gain, when, 0.3 * v, 0.001, 0.03);
  } else if (voice === 'bass') {                                  // two saws pulled apart, a square below, clipped: it growls and holds
    const freq = 440 * Math.pow(2, ((comp.key ?? 33) + (e.pitch ?? 0) - 69) / 12), len = Math.max(0.05, e.len ?? 0.3);
    const f = ctx.createBiquadFilter(), dirt = grit(D, 4), g = ctx.createGain();
    f.type = 'lowpass'; f.Q.value = 7;
    f.frequency.setValueAtTime(freq * 2.5, when); f.frequency.linearRampToValueAtTime(Math.min(3000, freq * 8), when + 0.06);
    f.frequency.setTargetAtTime(Math.min(1400, freq * 3.5), when + 0.06, 0.22);
    for (const [type, mult, cents, level] of [['sawtooth', 1, -14, 0.5], ['sawtooth', 1, 14, 0.5], ['square', 0.5, 0, 0.35]]) {
      const o = ctx.createOscillator(), og = ctx.createGain();
      o.type = type; o.frequency.value = freq * mult; o.detune.value = cents; og.gain.value = level;
      o.connect(og); og.connect(f); o.start(when); o.stop(when + len + 0.08);
    }
    g.gain.setValueAtTime(0.0001, when); g.gain.linearRampToValueAtTime(0.36 * v, when + 0.006);
    g.gain.setValueAtTime(0.36 * v, when + len); g.gain.linearRampToValueAtTime(0.0001, when + len + 0.05);
    f.connect(dirt); dirt.connect(g); g.connect(D.bass);
  } else if (voice === 'riser') {                                 // rising noise with a siren climbing under it
    const len = e.len - into, from = into / e.len;
    if (len <= 0.05) return;
    const { g, f } = burst(D, D.fx, when, len, 'bandpass', 300, 2.2);
    fall(f.frequency, when, 300 * Math.pow(30, from), 9000, len);
    g.gain.setValueAtTime((0.02 + 0.45 * from * from) * loud, when); g.gain.linearRampToValueAtTime(0.47 * loud, when + len - 0.02);
    g.gain.linearRampToValueAtTime(0.0001, when + len + 0.03);
    const o = ctx.createOscillator(), og = ctx.createGain(), lp = ctx.createBiquadFilter();
    o.type = 'sawtooth'; fall(o.frequency, when, 55 * Math.pow(16, from), 880, len); lp.type = 'lowpass'; lp.frequency.value = 2400;
    og.gain.setValueAtTime(0.02 * loud, when); og.gain.linearRampToValueAtTime(0.16 * loud, when + len - 0.02); og.gain.linearRampToValueAtTime(0.0001, when + len + 0.03);
    o.connect(lp); lp.connect(og); og.connect(D.fx); o.start(when); o.stop(when + len + 0.05);
  } else if (voice === 'impact') {                                // a deep clipped boom, struck metal ringing over it
    const o = ctx.createOscillator(), g = ctx.createGain(), dirt = grit(D, 2.5);
    fall(o.frequency, when, 82, 26, 1.4); fall(g.gain, when, loud, 0.001, 2.2);
    o.connect(g); g.connect(dirt); dirt.connect(D.fx); o.start(when); o.stop(when + 2.3);
    metal(D, D.fx, when, [203, 331, 479, 787, 1153], 0.06 * loud, 1.6);
    fall(burst(D, D.fx, when, 1.4, 'highpass', 3500).g.gain, when, 0.3 * loud, 0.001, 1.2);
  }
}

// ---- the orchestra kit: timpani, a field snare, a soft stick, strings (bowed when held, plucked when short) and horns.
// A machine listener (experiments/listen.py) called the first version "chiptune on a drum machine": plain saws,
// a sine tick and a thud. This one uses many players per note, slow bows, plucks, tuned drums and a longer hall.
function players(D, dest, when, len, freq, parts, cutoff, attack, level, bloom = 0) {
  const ctx = D.ctx, f = ctx.createBiquadFilter(), g = ctx.createGain(), hold = Math.max(attack, len);
  f.type = 'lowpass'; f.Q.value = 0.6;
  f.frequency.setValueAtTime(cutoff * (1 - bloom), when); f.frequency.linearRampToValueAtTime(cutoff, when + attack * 1.5);   // brass opens as it swells
  parts.forEach(([mult, cents, amount], i) => {                    // each player has their own tuning and their own slow wobble
    const o = ctx.createOscillator(), og = ctx.createGain(), lfo = ctx.createOscillator(), depth = ctx.createGain();
    o.type = 'sawtooth'; o.frequency.value = freq * mult; o.detune.value = cents; og.gain.value = amount;
    lfo.frequency.value = 4.6 + 0.37 * i; depth.gain.value = 5 + 2 * (i % 3); lfo.connect(depth); depth.connect(o.detune);
    o.connect(og); og.connect(f); o.start(when + 0.004 * i); o.stop(when + hold + 0.5); lfo.start(when); lfo.stop(when + hold + 0.5);
  });
  g.gain.setValueAtTime(0.0001, when); g.gain.linearRampToValueAtTime(level, when + attack);
  g.gain.setValueAtTime(level, when + hold); g.gain.linearRampToValueAtTime(0.0001, when + hold + 0.3);
  f.connect(g); g.connect(dest);
}
function pluck(D, dest, when, freq, level) {                        // pizzicato: a short woody note that dies away
  const ctx = D.ctx, f = ctx.createBiquadFilter(), g = ctx.createGain();
  f.type = 'lowpass'; f.Q.value = 1.2; fall(f.frequency, when, Math.min(3200, freq * 9), Math.max(180, freq * 1.5), 0.22);
  for (const [mult, cents, type] of [[1, -5, 'triangle'], [1, 6, 'sawtooth'], [2, 0, 'triangle']]) {
    const o = ctx.createOscillator(); o.type = type; o.frequency.value = freq * mult; o.detune.value = cents; o.connect(f); o.start(when); o.stop(when + 0.6);
  }
  fall(g.gain, when, level, 0.0005, 0.5); f.connect(g); g.connect(dest);
  fall(burst(D, dest, when, 0.02, 'bandpass', 1400, 1.5).g.gain, when, level * 0.35, 0.001, 0.015);
}
const STRINGS = [[1, -11, 0.4], [1, -4, 0.4], [1, 5, 0.4], [1, 12, 0.4], [2, -6, 0.2], [2, 7, 0.2], [0.5, 0, 0.45], [0.5, 6, 0.3]];
const HORNS = [[1, -6, 0.5], [1, 4, 0.5], [1, 9, 0.35], [0.5, 0, 0.4], [2, 2, 0.12]];
// ---- recorded instruments. A machine listener heard every synthesized version of this kit as synthesizers and a drum
// machine, so where the recordings are available (the workspace's samples folder, collected by ``art-machine samples``
// from the sound library GarageBand installs on this Mac) the kit plays those: a string ensemble, horns, trombones, tuba, and real drums.
export const SAMPLES = {};
export async function loadSamples() {
  if (SAMPLES.ready) return true;
  try {
    const list = await (await fetch('/samples/manifest.json')).json(), decoder = new OfflineAudioContext(1, 44100, 44100);
    for (const [key, items] of Object.entries(list)) {
      SAMPLES[key] = await Promise.all(items.map(async (it) => ({ ...it, buffer: await decoder.decodeAudioData(await (await fetch(`/samples/${it.file}`)).arrayBuffer()) })));
    }
    SAMPLES.ready = true;
  } catch (_) { SAMPLES.ready = false; }                          // no recordings: the synthesized kit is used
  return SAMPLES.ready;
}
function played(D, dest, set, midi, when, len, level, attack, release = 0.25) {     // the nearest recorded note, turned to pitch
  const from = SAMPLES[set].reduce((a, b) => (Math.abs(b.midi - midi) < Math.abs(a.midi - midi) ? b : a));
  const src = D.ctx.createBufferSource(), g = D.ctx.createGain(), hold = Math.max(attack, len);
  src.buffer = from.buffer; src.playbackRate.value = Math.pow(2, (midi - from.midi) / 12);
  g.gain.setValueAtTime(0.0001, when); g.gain.linearRampToValueAtTime(level, when + attack);
  g.gain.setValueAtTime(level, when + hold); g.gain.linearRampToValueAtTime(0.0001, when + hold + release);
  src.connect(g); g.connect(dest); src.start(when); src.stop(when + hold + release + 0.05);
}
// ---- arrangements: each voice of a piece can be given its own instrument (comp.arrangement = {kick, snare, hat, bass, lead}).
// The string recordings sound an octave below the note their manifest gives, so ``bowed`` asks for the note that sounds.
export const ARRANGE = {
  kick: { timpani: 'Low drum and bass drum', deep: 'Bass drum alone, low and soft', tom: 'Low drum alone, soft', silent: 'Silent' },
  snare: { snare: 'Snare drum', tambourine: 'Tambourine', rim: 'Low wood knock', shaker: 'Shaker', silent: 'Silent' },
  hat: { sticks: 'Wood sticks', shaker: 'Shaker', tambourine: 'Tambourine', glock: 'One glockenspiel note', pluck: 'One plucked note', silent: 'Silent' },
  bass: { section: 'Low strings with brass under them', bowed: 'Cellos, bowed', pizz: 'Plucked double bass', tremolo: 'Low strings, tremolo', spiccato: 'Cellos, short bowed notes', drone: 'A held fifth in the low strings' },
  lead: { horns: 'Horns with violins above', violins: 'Violins, bowed', octaves: 'Violas and violins in octaves', pizz: 'Short plucked notes, high', spiccato: 'Violins, short bowed notes', glock: 'Glockenspiel', tremolo: 'Violins, tremolo', harmonics: 'Very high soft strings with glockenspiel' },
};
function bowed(D, dest, midi, when, len, level, attack, release = 0.35, shake = 0) {
  const from = SAMPLES.strings.reduce((a, b) => (Math.abs(b.midi - 12 - midi) < Math.abs(a.midi - 12 - midi) ? b : a));
  const src = D.ctx.createBufferSource(), g = D.ctx.createGain(), hold = Math.min(6.2, Math.max(attack, len));
  src.buffer = from.buffer; src.playbackRate.value = Math.pow(2, (midi - (from.midi - 12)) / 12);
  g.gain.setValueAtTime(0.0001, when); g.gain.linearRampToValueAtTime(level, when + attack);
  g.gain.setValueAtTime(level, when + hold); g.gain.linearRampToValueAtTime(0.0001, when + hold + release);
  src.connect(g);
  if (shake > 0) {                                                // tremolo: the bow shaking, as a fast flutter in loudness
    const t = D.ctx.createGain(), lfo = D.ctx.createOscillator(), depth = D.ctx.createGain();
    t.gain.value = 0.6; lfo.frequency.value = shake; depth.gain.value = 0.4; lfo.connect(depth); depth.connect(t.gain);
    lfo.start(when); lfo.stop(when + hold + release + 0.05); g.connect(t); t.connect(dest);
  } else g.connect(dest);
  src.start(when); src.stop(when + hold + release + 0.05);
}
function muffled(D, dest, cutoff) {                                // a soft mallet: the hit without its click
  const f = D.ctx.createBiquadFilter(); f.type = 'lowpass'; f.frequency.value = cutoff; f.Q.value = 0.5; f.connect(dest);
  return f;
}
function fireArranged(D, voice, e, when, comp, v) {
  const how = comp.arrangement[voice], midi = (comp.key ?? 33) + (e.pitch ?? 0), len = Math.max(0.08, e.len ?? 0.3);
  if (how === 'silent') return;                                   // the events still draw the mask; nothing sounds
  if (voice === 'kick') {
    if (how === 'deep') struck(D, muffled(D, D.kick, 240), 'bass_drum', e, when, 1.3 * v, 0.66);
    else if (how === 'tom') struck(D, muffled(D, D.kick, 420), 'low_drum', e, when, 1.2 * v, 0.74);
    else { struck(D, D.kick, 'low_drum', e, when, 1.0 * v, 0.84); struck(D, D.kick, 'bass_drum', e, when, 0.55 * v, 0.9); }
  } else if (voice === 'snare') {
    if (how === 'tambourine') struck(D, D.snare, 'tambourine', e, when, 0.6 * v);
    else if (how === 'rim') struck(D, D.snare, 'sticks', e, when, 0.8 * v, 0.62);
    else if (how === 'shaker') struck(D, D.snare, 'shaker', e, when, 0.7 * v);
    else struck(D, D.snare, 'snare', e, when, 0.7 * v);
  } else if (voice === 'hat') {
    if (how === 'shaker') struck(D, D.hat, 'shaker', e, when, 0.7 * v);
    else if (how === 'tambourine') struck(D, D.hat, 'tambourine', e, when, 0.45 * v);
    else if (how === 'glock') played(D, D.hat, 'glock', (comp.key ?? 33) + 55, when, 1.6, 0.4 * v, 0.002, 0.8);
    else if (how === 'pluck') played(D, D.hat, 'pluck', (comp.key ?? 33) + 19, when, 0.7, 0.7 * v, 0.003, 0.4);
    else struck(D, D.hat, 'sticks', e, when, 0.6 * v);
  } else if (voice === 'bass') {
    if (how === 'bowed') bowed(D, D.bass, midi + 12, when, len, 0.8 * v, Math.min(0.3, len * 0.35));
    else if (how === 'pizz') { played(D, D.bass, 'pluck', midi + 12, when, 1.4, 1.0 * v, 0.003, 0.5); bowed(D, D.bass, midi + 12, when, 0.1, 0.25 * v, 0.006, 0.14); }
    else if (how === 'tremolo') bowed(D, D.bass, midi + 12, when, len, 0.9 * v, Math.min(0.4, len * 0.4), 0.4, 11);
    else if (how === 'spiccato') bowed(D, D.bass, midi + 12, when, 0.16, 0.9 * v, 0.012, 0.22);
    else if (how === 'drone') { bowed(D, D.bass, midi, when, len, 0.6 * v, Math.min(1.2, len * 0.4), 0.8); bowed(D, D.bass, midi + 7, when, len, 0.42 * v, Math.min(1.6, len * 0.5), 0.8); }
    else fireRecorded(D, voice, e, when, { ...comp, arrangement: null }, v);
  } else if (voice === 'lead') {
    if (how === 'violins') bowed(D, D.lead, midi + 36, when, len, 0.7 * v, Math.min(0.25, len * 0.35));
    else if (how === 'octaves') { bowed(D, D.lead, midi + 24, when, len, 0.6 * v, Math.min(0.25, len * 0.35)); bowed(D, D.lead, midi + 36, when, len, 0.42 * v, Math.min(0.3, len * 0.4)); }
    else if (how === 'pizz') { bowed(D, D.lead, midi + 36, when, 0.09, 0.75 * v, 0.004, 0.16); played(D, D.lead, 'pluck', midi + 36, when, 0.5, 0.45 * v, 0.003, 0.3); }
    else if (how === 'spiccato') bowed(D, D.lead, midi + 36, when, 0.14, 0.8 * v, 0.01, 0.2);
    else if (how === 'glock') played(D, D.lead, 'glock', midi + 48, when, Math.max(1.5, len), 0.6 * v, 0.002, 1.0);
    else if (how === 'tremolo') bowed(D, D.lead, midi + 36, when, len, 0.75 * v, Math.min(0.35, len * 0.4), 0.4, 12);
    else if (how === 'harmonics') { bowed(D, D.lead, midi + 48, when, len, 0.4 * v, Math.min(0.8, len * 0.5), 0.8); played(D, D.lead, 'glock', midi + 48, when, 2.2, 0.28 * v, 0.002, 1.2); }
    else fireRecorded(D, voice, e, when, { ...comp, arrangement: null }, v);
  }
}
function struck(D, dest, set, e, when, level, rate = 1) {          // one of several recorded hits, chosen by the moment so it is the same every time
  const hits = SAMPLES[set], src = D.ctx.createBufferSource(), g = D.ctx.createGain();
  src.buffer = hits[Math.floor((e.t ?? 0) * 7.3 + 0.5) % hits.length].buffer; src.playbackRate.value = rate; g.gain.value = level;
  src.connect(g); g.connect(dest); src.start(when);
}
function fireRecorded(D, voice, e, when, comp, v) {
  if (comp.arrangement && comp.arrangement[voice]) return fireArranged(D, voice, e, when, comp, v);
  const midi = (comp.key ?? 33) + (e.pitch ?? 0), len = Math.max(0.08, e.len ?? 0.3);
  if (voice === 'kick') {                                         // a low drum and a bass drum together: the nearest the library has to timpani
    struck(D, D.kick, 'low_drum', e, when, 1.0 * v, 0.84); struck(D, D.kick, 'bass_drum', e, when, 0.55 * v, 0.9);
    if (D.L.duck > 0) { D.bed.gain.setValueAtTime(D.L.bed * (1 - D.L.duck), when); D.bed.gain.linearRampToValueAtTime(D.L.bed, when + 0.28); }
  } else if (voice === 'snare') struck(D, D.snare, 'snare', e, when, 0.7 * v);
  else if (voice === 'hat') struck(D, D.hat, 'sticks', e, when, 0.6 * v);
  else if (voice === 'bass') {                                    // cellos and basses, with tuba under short notes and trombones under long ones
    if (len < 0.3) { played(D, D.bass, 'tuba_short', midi, when, 0.5, 0.75 * v, 0.004, 0.3); played(D, D.bass, 'strings', midi + 12, when, len, 0.5 * v, 0.02, 0.18); }
    else { played(D, D.bass, 'strings', midi + 12, when, len, 0.7 * v, Math.min(0.14, len * 0.3)); played(D, D.bass, 'trombones', midi + 12, when, len, 0.22 * v, Math.min(0.18, len * 0.3)); }
  } else if (voice === 'lead') {                                  // horns, with violins an octave above on the long notes
    if (len < 0.3) played(D, D.lead, 'horns_short', midi + 24, when, 0.6, 0.8 * v, 0.004, 0.3);
    else { played(D, D.lead, 'horns', midi + 24, when, len, 0.75 * v, Math.min(0.1, len * 0.3)); played(D, D.lead, 'strings', midi + 36, when, len, 0.3 * v, Math.min(0.22, len * 0.4)); }
  }
}
function fireOrchestra(D, voice, e, when, comp, into, loud, v) {
  if (SAMPLES.ready && voice !== 'riser' && voice !== 'impact') return fireRecorded(D, voice, e, when, comp, v);
  const ctx = D.ctx, pitch = (n) => 440 * Math.pow(2, ((comp.key ?? 33) + n - 69) / 12);
  if (voice === 'kick') {                                         // a timpani stroke, tuned to the key: a pitched boom that rings
    const base = pitch(0) * 2;
    for (const [mult, amount, ring] of [[1, 1.0, 1.1], [1.5, 0.45, 0.7], [1.99, 0.3, 0.5], [2.44, 0.15, 0.35]]) {
      const o = ctx.createOscillator(), g = ctx.createGain();
      fall(o.frequency, when, base * mult * 1.06, base * mult, 0.06); fall(g.gain, when, 0.75 * amount * v, 0.0008, ring);
      o.connect(g); g.connect(D.kick); o.start(when); o.stop(when + ring + 0.05);
    }
    fall(burst(D, D.kick, when, 0.07, 'lowpass', 500).g.gain, when, 0.55 * v, 0.001, 0.06);
    if (D.L.duck > 0) { D.bed.gain.setValueAtTime(D.L.bed * (1 - D.L.duck), when); D.bed.gain.linearRampToValueAtTime(D.L.bed, when + 0.28); }
  } else if (voice === 'snare') {                                 // a field snare: the stick, then the wires
    fall(burst(D, D.snare, when, 0.2, 'highpass', 1800).g.gain, when, 0.55 * v, 0.001, 0.17);
    fall(burst(D, D.snare, when, 0.05, 'bandpass', 900, 1).g.gain, when, 0.6 * v, 0.001, 0.04);
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = 'triangle'; fall(o.frequency, when, 240, 185, 0.04); fall(g.gain, when, 0.3 * v, 0.001, 0.06);
    o.connect(g); g.connect(D.snare); o.start(when); o.stop(when + 0.08);
  } else if (voice === 'hat') {                                   // the wood of the bow on the string: a dry tap, no pitch
    fall(burst(D, D.hat, when, 0.03, 'bandpass', 2400, 1.2).g.gain, when, 0.7 * v, 0.001, 0.022);
    fall(burst(D, D.hat, when, 0.015, 'highpass', 5000).g.gain, when, 0.25 * v, 0.001, 0.012);
  } else if (voice === 'bass') {                                  // cellos and basses: plucked when short, bowed when held
    const freq = pitch(e.pitch ?? 0), len = Math.max(0.08, e.len ?? 0.3);
    if (len < 0.3) pluck(D, D.bass, when, freq, 0.6 * v);
    else players(D, D.bass, when, len, freq, STRINGS, Math.min(1500, freq * 7), Math.min(0.22, len * 0.35), 0.24 * v);
  } else if (voice === 'lead') {                                  // horns, two octaves up, with violins on the long notes
    const freq = pitch((e.pitch ?? 0) + 24) / 2, len = Math.max(0.08, e.len ?? 0.3);
    players(D, D.lead, when, len, freq, HORNS, Math.min(1500, freq * 4.5), Math.min(0.18, len * 0.35), 0.3 * v, 0.6);
    if (len > 0.8) players(D, D.lead, when, len, freq * 2, STRINGS.slice(0, 6), Math.min(3000, freq * 8), Math.min(0.3, len * 0.4), 0.1 * v);
  } else if (voice === 'riser') {                                 // a cluster of strings sliding up
    const len = e.len - into, from = into / e.len;
    if (len <= 0.05) return;
    for (const base of [110, 165, 233]) {
      const o = ctx.createOscillator(), g = ctx.createGain(), f = ctx.createBiquadFilter();
      o.type = 'sawtooth'; fall(o.frequency, when, base * Math.pow(4, from), base * 4, len); f.type = 'lowpass'; f.frequency.value = 2200;
      g.gain.setValueAtTime((0.01 + 0.09 * from) * loud, when); g.gain.linearRampToValueAtTime(0.1 * loud, when + len - 0.02); g.gain.linearRampToValueAtTime(0.0001, when + len + 0.03);
      o.connect(f); f.connect(g); g.connect(D.fx); o.start(when); o.stop(when + len + 0.05);
    }
  } else if (voice === 'impact') {                                // a bass drum with a tam-tam ringing after it
    const o = ctx.createOscillator(), g = ctx.createGain();
    fall(o.frequency, when, 90, 34, 0.5); fall(g.gain, when, 1.1 * loud, 0.001, 1.8);
    o.connect(g); g.connect(D.fx); o.start(when); o.stop(when + 1.9);
    metal(D, D.fx, when, [167, 263, 389, 571, 919, 1373], 0.035 * loud, 2.6);
  }
}

// Play one event at ``when`` (in the context's own time). ``into`` is how far into a long event we start.
export function fire(D, voice, e, when, comp, into = 0) {
  const ctx = D.ctx, loud = comp.sections[e.sec]?.level ?? 1, v = (e.vel ?? 1) * loud;   // a section's own level
  if (comp.kit === 'cyber') return fireCyber(D, voice, e, when, comp, into, loud, v);
  if (comp.kit === 'orchestra') return fireOrchestra(D, voice, e, when, comp, into, loud, v);
  if (voice === 'lead') return fire(D, 'bass', { ...e, pitch: (e.pitch ?? 0) + 24, vel: (e.vel ?? 1) * 0.6 }, when, comp, into);
  if (voice === 'kick') {
    const o = ctx.createOscillator(), g = ctx.createGain();
    fall(o.frequency, when, 165, 46, 0.11); fall(g.gain, when, v, 0.001, 0.42);
    o.connect(g); g.connect(D.kick); o.start(when); o.stop(when + 0.45);
    fall(burst(D, D.kick, when, 0.02, 'highpass', 3000).g.gain, when, 0.25 * v, 0.001, 0.02);
    if (D.L.duck > 0) {                                           // the bed makes room for every kick
      D.bed.gain.setValueAtTime(D.L.bed * (1 - D.L.duck), when);
      D.bed.gain.linearRampToValueAtTime(D.L.bed, when + 0.28);
    }
  } else if (voice === 'snare') {
    fall(burst(D, D.snare, when, 0.22, 'bandpass', 1900, 0.6).g.gain, when, 0.9 * v, 0.001, 0.2);
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = 'triangle'; fall(o.frequency, when, 210, 150, 0.08); fall(g.gain, when, 0.45 * v, 0.001, 0.11);
    o.connect(g); g.connect(D.snare); o.start(when); o.stop(when + 0.14);
  } else if (voice === 'hat') {
    fall(burst(D, D.hat, when, 0.06, 'highpass', 7500).g.gain, when, 0.6 * v, 0.001, 0.05);
  } else if (voice === 'bass') {
    const freq = 440 * Math.pow(2, ((comp.key ?? 33) + (e.pitch ?? 0) - 69) / 12), len = Math.max(0.05, e.len ?? 0.3);
    const saw = ctx.createOscillator(), sub = ctx.createOscillator(), f = ctx.createBiquadFilter(), g = ctx.createGain(), s = ctx.createGain();
    saw.type = 'sawtooth'; saw.frequency.value = freq; sub.frequency.value = freq / 2; s.gain.value = 0.6;
    f.type = 'lowpass'; f.Q.value = 5; fall(f.frequency, when, Math.min(2400, freq * 12), Math.min(900, freq * 3.5), 0.16);
    g.gain.setValueAtTime(0.0001, when); g.gain.linearRampToValueAtTime(0.55 * v, when + 0.008);
    g.gain.setTargetAtTime(0.3 * v, when + 0.008, 0.12);          // a pluck that settles to a quieter hold
    g.gain.setValueAtTime(0.3 * v * (1 + 0.83 * Math.exp(-len / 0.12)), when + len); g.gain.linearRampToValueAtTime(0.0001, when + len + 0.06);
    saw.connect(f); f.connect(g); sub.connect(s); s.connect(g); g.connect(D.bass);
    for (const o of [saw, sub]) { o.start(when); o.stop(when + len + 0.08); }
  } else if (voice === 'riser') {
    const len = e.len - into, from = into / e.len;
    if (len <= 0.05) return;
    const { g, f } = burst(D, D.fx, when, len, 'bandpass', 300, 1.6);
    fall(f.frequency, when, 300 * Math.pow(30, from), 9000, len);
    g.gain.setValueAtTime((0.02 + 0.5 * from * from) * loud, when); g.gain.linearRampToValueAtTime(0.52 * loud, when + len - 0.02);
    g.gain.linearRampToValueAtTime(0.0001, when + len + 0.03);
  } else if (voice === 'impact') {
    const o = ctx.createOscillator(), g = ctx.createGain();
    fall(o.frequency, when, 72, 30, 1.1); fall(g.gain, when, 0.95 * loud, 0.001, 1.7);
    o.connect(g); g.connect(D.fx); o.start(when); o.stop(when + 1.8);
    fall(burst(D, D.fx, when, 1.4, 'highpass', 3500).g.gain, when, 0.35 * loud, 0.001, 1.3);
  }
}

function startBed(D, buffer, when, from) {
  if (!buffer || from >= buffer.duration) return null;
  const src = D.ctx.createBufferSource();
  src.buffer = buffer; src.connect(D.bed); src.start(when, Math.max(0, from));
  return src;
}

// Offline: the whole piece into a buffer, exactly as the page plays it.
export async function renderAudio(comp, E, bedBuffer, withBed = true) {
  const rate = 44100, ctx = new OfflineAudioContext(2, Math.ceil(E.duration * rate), rate), D = desk(ctx, comp, withBed);
  // ``lead``: the sound is set this much later than the mask. A picture reaches the screen a video frame after
  // the moment it was drawn for, so 0.0625 s puts a hit on the frame where its picture first shows.
  const lead = comp.lead ?? 0;
  for (const voice in E.ev) for (const e of E.ev[voice]) fire(D, voice, e, e.t + lead, comp);
  if (withBed) startBed(D, bedBuffer, 0, 0);
  return ctx.startRendering();
}

export function wav(buffer) {
  const n = buffer.length, ch = buffer.numberOfChannels, view = new DataView(new ArrayBuffer(44 + n * ch * 2));
  const text = (at, s) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, 'RIFF'); view.setUint32(4, 36 + n * ch * 2, true); text(8, 'WAVEfmt '); view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); view.setUint16(22, ch, true); view.setUint32(24, buffer.sampleRate, true);
  view.setUint32(28, buffer.sampleRate * ch * 2, true); view.setUint16(32, ch * 2, true); view.setUint16(34, 16, true);
  text(36, 'data'); view.setUint32(40, n * ch * 2, true);
  const data = [...Array(ch)].map((_, c) => buffer.getChannelData(c));
  for (let i = 0, at = 44; i < n; i++) for (let c = 0; c < ch; c++, at += 2) view.setInt16(at, Math.max(-1, Math.min(1, data[c][i])) * 32767, true);
  return new Blob([view], { type: 'audio/wav' });
}

// ---- the export: the track, the drums and bass alone, and one mask picture per latent frame, sent to the server.
// The page's Export button and the command line (export.html) both call this, so they cannot differ.
export async function loadBed(comp) {
  if (!comp.bed) return null;
  const data = await (await fetch(`/media/${encodeURIComponent(comp.bed)}`)).arrayBuffer();
  return new OfflineAudioContext(2, 44100, 44100).decodeAudioData(data);
}
export async function exportPiece(comp, E, bedBuffer, send, say = () => {}) {
  say('rendering the sound…'); await send('begin', ''); await loadSamples();
  await send('audio/mix', wav(await renderAudio(comp, E, bedBuffer, true)));
  await send('audio/stem', wav(await renderAudio(comp, E, null, false)));
  const canvas = Object.assign(document.createElement('canvas'), { width: W, height: H }), x = canvas.getContext('2d'), total = frames(E);
  for (let f = 1; f < total; f++) {
    drawMask(x, comp, E, frameTime(f));
    await send(`frame/${f}`, await new Promise((done) => canvas.toBlob(done, 'image/png')));
    if (f % 20 === 0) say(`mask picture ${f} of ${total - 1}…`);
  }
  say('writing the track and the mask video…');
  const hits = Object.fromEntries(DRUMS.map((v) => [v, E.ev[v].map((e) => [e.t + (comp.lead ?? 0), e.vel])]));
  return send('finish', JSON.stringify({ name: comp.name, title: comp.title, bpm: comp.bpm, duration: E.duration, music: E.music, hits,
    bass: E.ev.bass.map((e) => [e.t, e.pitch, e.len]), lead: E.ev.lead.map((e) => [e.t, e.pitch, e.len]), steps: E.bar, kit: comp.kit || 'synth',
    recorded: !!SAMPLES.ready,                                    // whether the instrument recordings were there to play
    sections: E.sections.map((s) => ({ name: s.name, start: s.start, end: s.end })),
    scenes: scenes(comp, E).map((q) => ({ name: q.name, at: q.at, text: q.text, morph: q.morph, world: q.world })) }));
}

// Live: events are handed to the sound card a fifth of a second ahead, so edits made while playing are heard
// at once and a looped section repeats without a gap.
export class Player {
  constructor(state) { this.state = state; this.ctx = null; this.D = null; this.timer = null; this.playing = false; }
  position() {
    if (!this.playing) return this.rest ?? 0;
    const now = this.ctx.currentTime;
    while (this.turns.length && now >= this.turns[0].at) this.t0 = this.turns.shift().t0;
    return Math.max(0, now - this.t0);
  }
  enter(song, when, t0) {                                         // start whatever is already sounding at this moment
    const { comp, E, bed } = this.state();
    if (this.bedSource) { try { this.bedSource.stop(when); } catch (_) { /* already stopped */ } }
    this.bedSource = startBed(this.D, bed, when, song);
    for (const e of E.ev.riser) if (e.t < song && e.t + e.len > song + 0.05) fire(this.D, 'riser', e, when, comp, song - e.t);
    this.sched = t0;
  }
  play(from = 0) {
    this.stop();
    this.ctx = this.ctx || new AudioContext({ latencyHint: 'interactive' });
    this.ctx.resume();
    this.D = desk(this.ctx, this.state().comp);
    this.t0 = this.ctx.currentTime + 0.09 - from; this.cursor = from; this.turns = []; this.playing = true;
    this.enter(from, this.ctx.currentTime + 0.09, this.t0);
    this.timer = setInterval(() => this.tick(), 25);
    this.tick();
  }
  tick() {
    const { comp, E, loop } = this.state();
    const horizon = this.ctx.currentTime + 0.2;
    for (let guard = 0; guard < 8; guard++) {
      const end = loop ? loop.end : E.duration, until = Math.min(end, horizon - this.sched);
      if (until > this.cursor) {
        for (const voice in E.ev) for (const e of E.ev[voice]) if (e.t >= this.cursor - 1e-9 && e.t < until - 1e-9) fire(this.D, voice, e, this.sched + e.t, comp);
        this.cursor = until;
      }
      if (this.cursor < end - 1e-9) break;
      if (!loop) { if (this.ctx.currentTime - this.t0 >= E.duration) { this.stop(); this.onend?.(); } break; }
      const at = this.sched + end, t0 = at - loop.start;          // the loop turns over here, on the sound card's clock
      this.turns.push({ at, t0 }); this.cursor = loop.start; this.enter(loop.start, at, t0);
    }
  }
  stop() {
    if (this.playing) this.rest = this.position();
    clearInterval(this.timer); this.playing = false;
    if (this.D) { const out = this.D.out; out.gain.setTargetAtTime(0, this.ctx.currentTime, 0.01); setTimeout(() => out.disconnect(), 120); this.D = null; this.bedSource = null; }
  }
  audition(voice, e) {                                            // one event on its own, when a note is drawn
    this.ctx = this.ctx || new AudioContext({ latencyHint: 'interactive' });
    this.ctx.resume();
    const D = this.playing ? this.D : desk(this.ctx, this.state().comp);
    fire(D, voice, e, this.ctx.currentTime + 0.01, this.state().comp);
    if (!this.playing) setTimeout(() => D.out.disconnect(), 1500);
  }
}

// ---------------------------------------------------------------------------------------------- the words
// A world is the setting: one sentence, with {colours} where the section's colour words go, so a section's text
// is in the same palette as its mask. What happens is said separately: each section can have its own line (the
// story), and where it has none the world's own ``action`` is used. Where the text changes from one section to
// the next, the model's text blends from one to the other.
export const WORLDS = [
  { name: 'molten', text: 'A surreal vision of molten metal: pools and drops of glowing liquid metal in {colours} on black volcanic stone, mirror-smooth, incandescent, dreamlike.', action: 'The molten pools swell, merge and ripple slowly.' },
  { name: 'ink', text: 'A surreal abstract vision: blooms of luminous ink and pigment in {colours} unfurling in still black water, soft billowing clouds and fine tendrils, delicate, dreamlike.', action: 'The ink blooms open and drift slowly.' },
  { name: 'lanterns', text: 'A surreal dreamlike vision: glowing paper lanterns in {colours} floating in deep black night, soft light inside thin paper, hundreds of small distant lanterns far away, delicate, luminous.', action: 'The lanterns drift and sway slowly in the dark.' },
  { name: 'embroidery', text: 'A surreal textile vision: medallions, rosettes and scattered beads embroidered in shining silk thread in {colours} on black velvet, intricate stitches, rich, tactile, dreamlike.', action: 'The embroidery shimmers and shifts slowly.' },
  { name: 'petals', text: 'A surreal botanical vision: thousands of soft flower petals and blossoms in {colours} on bare black earth, lush, delicate, dreamlike.', action: 'Drifts of petals and opening blossoms cover the dark ground, stirring gently.' },
];

// Words for a colour, by its hue: a starting point that can be typed over.
export function colourWords([r, g, b]) {
  const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min, dark = max < 190;
  if (d < 25) return max > 170 ? 'white, cream and pale silver' : 'grey, ash and charcoal';
  let h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  h = (h * 60 + 360) % 360;
  if (h < 8 || h >= 345) return dark ? 'deep crimson, wine red and dusky rose' : 'red, scarlet and coral';
  if (h < 22) return 'burnt orange, rust and amber';
  if (h < 45) return 'orange, amber and gold';
  if (h < 70) return 'gold, yellow and honey';
  if (h < 170) return dark ? 'deep green, emerald and moss' : 'green, lime and jade';
  if (h < 260) return dark ? 'deep blue, indigo and teal' : 'blue, azure and turquoise';
  if (h < 300) return 'violet, lilac and indigo';
  return dark ? 'deep rose, magenta and plum' : 'pink, rose and magenta';
}

// Give an older piece the prompt layer: the library of worlds, and a world and colour words for every section.
export function ensurePrompts(comp) {
  if (!Array.isArray(comp.worlds) || !comp.worlds.length) comp.worlds = JSON.parse(JSON.stringify(WORLDS));
  for (const w of comp.worlds) {                                  // a world saved before the story line: split off its action
    if (typeof w.action === 'string') continue;
    const known = WORLDS.find((d) => `${d.text} ${d.action}` === w.text);
    if (known) { w.text = known.text; w.action = known.action; } else w.action = '';
  }
  for (const s of comp.sections) {
    if (!comp.worlds.some((w) => w.name === s.world)) s.world = comp.worlds[0].name;
    if (typeof s.colours !== 'string' || !s.colours.trim()) s.colours = colourWords(s.band);
    if (typeof s.blend !== 'number') s.blend = 2;
    if (typeof s.moment !== 'string') s.moment = '';
    if (!Array.isArray(s.patterns.lead)) s.patterns.lead = [];
    if (!s.mask.lead) s.mask.lead = { ...GESTURE_DEFAULTS };
  }
  return comp;
}

export function promptFor(comp, i) {
  const s = comp.sections[i], world = comp.worlds.find((w) => w.name === s.world) || comp.worlds[0];
  return `${world.text} ${s.moment.trim() || world.action}`.replaceAll('{colours}', s.colours).trim();
}

// The scenes of the score: one where the text changes, each blending into the next over its last section's time.
// When the first section's mask is not there from the start (``born``), the film opens on a dark scene of its own
// (``comp.opening``, or DARK) until the mask is born: the opening subject then arrives with its mask, not before it.
export const DARK = 'Pure darkness. Smooth, featureless black fills the whole frame from edge to edge, soft as velvet. The camera holds perfectly still. Matte black, deep even shadow, silence, gentle film grain.';
export function scenes(comp, E) {
  const out = [];
  comp.sections.forEach((s, i) => {
    const text = promptFor(comp, i), last = out[out.length - 1];
    if (last && last.text === text) { last.morph = s.blend; last.sections.push(s.name); return; }
    out.push({ name: `${i + 1} ${s.name}`, at: E.sections[i].start, text, morph: s.blend, world: s.world, sections: [s.name] });
  });
  const born = comp.sections[0]?.born || 0;
  if (born > 0 && out.length) {
    out[0].at = born;
    out.unshift({ name: '0 Void', at: 0, text: (comp.opening || '').trim() || DARK, morph: 0.5, world: 'void', sections: [] });
  }
  return out;
}
