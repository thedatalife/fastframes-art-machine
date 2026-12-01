// Mask studio page: the controls around engine.js. The composition is plain data; every change redraws
// the mask at the playhead and is saved to compositions/<name>.json.
import { W, H, DRUMS, VOICES, SHAPES, GESTURES, RANGES, GESTURE_DEFAULTS, events, sectionAt, frameTime, frames, modelTime,
  drawMask, levels, renderAudio, wav, Player, hex, rgb, colourWords, ensurePrompts, promptFor, scenes, KITS, NOTES as ROLLS, loadSamples, THEMES, applyTheme, exportPiece } from './engine.js';

const $ = (id) => document.getElementById(id);
const CELL = 22, DRUM_ROW = 26, BASS_ROW = 14, PITCHES = 13;
const TINT = { kick: '#ff8a4c', snare: '#ffd166', hat: '#9fd8c7', bass: '#e0709b', lead: '#c9a3ff' };
const NOTES = ['C', 'C♯', 'D', 'D♯', 'E', 'F', 'F♯', 'G', 'G♯', 'A', 'A♯', 'B'];
const SCALE = [0, 3, 5, 7, 10, 12];                                // the minor pentatonic rows are marked in the bass grid

let comp = null, E = null, sel = 0, loopOn = false, modelRate = false, bedBuffer = null, bedLoaded = null;
let saveTimer = null, history = [], lastPush = 0, dirty = true, busy = false;
const player = new Player(() => ({ comp, E, bed: bedBuffer, loop: loopOn ? E.sections[sel] : null }));

// ------------------------------------------------------------------------------------------ a first piece
const pat = (text) => [...text].map((c) => (c === 'x' ? 1 : c === 'o' ? 0.55 : 0));
const notes = (list) => list.map(([step, pitch, len]) => ({ step, pitch, len }));
const g = (type, more = {}) => ({ ...GESTURE_DEFAULTS, type, ...more });
function section(name, bars, patternBars, parts, mask, band, ground, more = {}) {
  const n = patternBars * (comp?.steps || 16), fit = (p) => { const a = pat(p || ''); while (a.length < n) a.push(0); return a.slice(0, n); };
  return { name, bars, patternBars, patterns: { kick: fit(parts.kick), snare: fit(parts.snare), hat: fit(parts.hat), bass: notes(parts.bass || []), lead: notes(parts.lead || []) },
    mask: { kick: g('none'), snare: g('none'), hat: g('none'), bass: g('none'), lead: g('none'), ...mask }, band, ground, ...more };
}
function starter(name = 'ember', title = 'Ember') {
  const build = { kick: 'x.......x.......................', snare: 'x...x...x...x...x.x.x.x.xxxxxxxx', bass: [[0, 0, 16]] };
  const drop = { kick: 'x...x...x...x...x...x...x...x.x.', snare: '....x.......x.......x.......x...', hat: '..o...o...o...o...o...o...o...o.',
    bass: [[0, 0, 2], [3, 0, 2], [6, 0, 2], [8, 3, 2], [11, 3, 2], [14, 5, 2], [16, 0, 2], [19, 0, 2], [22, 0, 2], [24, 7, 2], [27, 5, 2], [30, 3, 2]] };
  return { name, title, bpm: 100, key: 33, soft: 14, blend: 1.0, tail: 3, bed: null, levels: {}, sections: [
    section('Intro', 2, 2, { kick: 'x...............x.........x.....', bass: [[0, 0, 12], [16, 0, 8], [26, 3, 5]] },
      { kick: g('rings', { speed: 0.45 }), bass: g('size', { size: 0.55 }) }, [170, 60, 35], [10, 6, 4], { level: 0.6 }),
    section('Groove', 4, 2, { kick: 'x.....x.........x.....x...x.....', snare: '........x...............x.......', hat: 'o.o.o.o.o.o.o.o.o.o.o.o.o.o.o.o.',
      bass: [[0, 0, 3], [6, 0, 2], [10, 3, 2], [14, 5, 2], [16, 0, 3], [22, 0, 2], [26, 7, 2], [30, 5, 2]] },
      { kick: g('rings', { speed: 0.5 }), snare: g('pulse', { size: 0.6, decay: 0.5 }) }, [205, 85, 40], [12, 7, 4], { level: 0.8 }),
    section('Build', 2, 2, build, { kick: g('rings', { speed: 0.5 }), snare: g('masses', { count: 5, spread: 0.7, size: 0.22 }) }, [230, 120, 45], [14, 7, 3], { riser: true, level: 0.85 }),
    section('Drop', 8, 2, drop, { kick: g('rings', { speed: 0.7 }), snare: g('pulse', { size: 0.5, decay: 0.35 }) }, [245, 160, 60], [16, 8, 3], { impact: true }),
    section('Break', 4, 4, { hat: '....o.......o.......o.......o.......o.......o.......o.......o...',
      bass: [[0, 12, 8], [8, 10, 8], [16, 7, 8], [24, 5, 8], [32, 3, 16], [48, 0, 16]] },
      { bass: g('position', { size: 0.45 }) }, [150, 35, 45], [8, 4, 5], { level: 0.7 }),
    section('Build 2', 2, 2, build, { kick: g('rings', { speed: 0.5 }), snare: g('masses', { count: 5, spread: 0.7, size: 0.22 }) }, [230, 120, 45], [14, 7, 3], { riser: true, level: 0.85 }),
    section('Drop 2', 8, 2, drop, { kick: g('rings', { speed: 0.7, shape: 'flower', spin: 4 }), snare: g('flip', { size: 0.35 }) }, [245, 160, 60], [16, 8, 3], { impact: true }),
    section('Outro', 2, 2, { kick: 'x...............x...............', bass: [[0, 0, 24]] }, { kick: g('rings', { speed: 0.4 }) }, [170, 60, 35], [8, 5, 4], { level: 0.6 }),
  ] };
}

// ------------------------------------------------------------------------------------------ change, save, undo
function status(text, bad = false) { $('status').textContent = text; $('status').classList.toggle('bad', bad); }
function touch(rebuild = false) {
  ensurePrompts(comp);
  E = events(comp);
  sel = Math.min(sel, comp.sections.length - 1);
  dirty = true;
  if (rebuild) build();
  clearTimeout(saveTimer);
  status('Saving…');
  saveTimer = setTimeout(save, 450);
}
function remember() {                                             // call before a change, so it can be undone
  const now = performance.now();
  if (now - lastPush > 400) { history.push(JSON.stringify(comp)); if (history.length > 150) history.shift(); }
  lastPush = now;
}
function undo() {
  if (!history.length) return;
  const name = comp.name;
  comp = ensurePrompts(JSON.parse(history.pop())); comp.name = name; lastPush = 0;
  touch(true);
}
async function save() {
  try {
    const r = await fetch(`/api/comp/${comp.name}`, { method: 'PUT', body: JSON.stringify(comp) });
    if (!r.ok) throw new Error((await r.json()).error);
    status(`Saved to compositions/${comp.name}.json`);
  } catch (error) { status(`Not saved: ${error.message}`, true); }
}
async function open(name) {
  player.stop(); setPlaying(false);
  const r = await fetch(`/api/comp/${name}`);
  comp = ensurePrompts(await r.json()); comp.name = name; history = []; sel = 0; player.rest = 0;
  try { localStorage.setItem('art-machine-last', name); } catch (_) { /* private window */ }
  E = events(comp); build(); await loadBed(); status(`Opened compositions/${name}.json`);
}
async function list(selected) {
  const names = await (await fetch('/api/comps')).json();
  $('comps').replaceChildren(...names.map((n) => new Option(n, n, false, n === selected)));
  return names;
}
async function loadBed() {
  if (comp.bed === bedLoaded) return;
  bedBuffer = null; bedLoaded = comp.bed;
  if (!comp.bed) return;
  try {
    const data = await (await fetch(`/media/${encodeURIComponent(comp.bed)}`)).arrayBuffer();
    bedBuffer = await new OfflineAudioContext(2, 44100, 44100).decodeAudioData(data);
  } catch (error) { status(`Could not load the bed ${comp.bed}`, true); }
}

// ------------------------------------------------------------------------------------------ building the controls
function el(tag, props = {}, ...kids) { const node = Object.assign(document.createElement(tag), props); node.append(...kids); return node; }
function knob(label, key, value, onInput) {
  const [min, max, step, unit] = RANGES[key];
  const out = el('output', { textContent: `${value} ${unit}` });
  const input = el('input', { type: 'range', min, max, step, value });
  input.addEventListener('pointerdown', remember);
  input.addEventListener('input', () => { out.textContent = `${input.value} ${unit}`; onInput(Number(input.value)); });
  return el('div', { className: 'knob' }, el('label', { textContent: label }), input, out);
}
function buildVoices() {
  const s = comp.sections[sel];
  $('maskhead').textContent = `Mask for “${s.name}”`;
  $('band').value = hex(s.band); $('ground').value = hex(s.ground);
  const more = s.tones || [s.band, s.band];
  $('tone2').value = hex(more[0] || s.band); $('tone3').value = hex(more[1] || s.band); $('theme').value = comp.theme || '';
  $('voices').replaceChildren(...VOICES.map((v) => {
    const m = s.mask[v] = { ...GESTURE_DEFAULTS, ...(s.mask[v] || {}) }, uses = GESTURES[m.type].uses;
    const types = Object.keys(GESTURES).filter((t) => ROLLS.includes(v) || (t !== 'size' && t !== 'position'));
    const type = el('select', { title: `What the ${v} draws` }, ...types.map((t) => new Option(GESTURES[t].label, t, false, t === m.type)));
    type.addEventListener('change', () => { remember(); m.type = type.value; touch(); buildVoices(); });
    const picks = el('div', { className: 'picks' }, type);
    if (m.type !== 'none') {                                      // which of the section's three shape colours this voice draws in
      const tone = el('select', { title: 'Which shape colour this voice draws in' }, ...[0, 1, 2].map((n) => new Option(`Colour ${n + 1}`, n, false, n === (m.tone || 0))));
      tone.addEventListener('change', () => { remember(); m.tone = Number(tone.value); touch(); });
      picks.append(tone);
    }
    if (uses.includes('shape')) {
      const shape = el('select', { title: 'Outline' }, ...Object.keys(SHAPES).map((k) => new Option(k, k, false, k === m.shape)));
      shape.addEventListener('change', () => { remember(); m.shape = shape.value; touch(); });
      picks.append(shape);
    }
    const knobs = el('div', { className: 'knobs' }, ...uses.filter((k) => k !== 'shape').map((k) => knob(k, k, m[k], (x) => { m[k] = x; touch(); })));
    const name = el('b', { textContent: v }); name.style.color = TINT[v];
    return el('div', { className: 'voice' }, name, picks, knobs);
  }));
}
function buildSection() {
  const s = comp.sections[sel];
  $('name').value = s.name; $('bars').value = s.bars;
  $('pbars').replaceChildren(...[1, 2, 4, 8].filter((n) => n <= Math.max(s.bars, s.patternBars)).map((n) => new Option(`${n} bar${n > 1 ? 's' : ''}`, n, false, n === s.patternBars)));
  $('riser').classList.toggle('on', !!s.riser); $('impact').classList.toggle('on', !!s.impact); $('invert').classList.toggle('on', !!s.invert);
  $('level').value = s.level ?? 1; $('levelOut').textContent = Number(s.level ?? 1).toFixed(2);
  $('left').disabled = sel === 0; $('right').disabled = sel === comp.sections.length - 1; $('del').disabled = comp.sections.length < 2;
  const loop = s.patternBars * E.bar;
  for (const [id, rows, rowHeight] of [['drums', 3, DRUM_ROW], ['bass', PITCHES, BASS_ROW], ['lead', PITCHES, BASS_ROW]]) {
    const c = $(id), dpr = devicePixelRatio || 1;
    c.width = loop * CELL * dpr; c.height = rows * rowHeight * dpr; c.style.width = `${loop * CELL}px`; c.style.height = `${rows * rowHeight}px`;
  }
  $('drumlabels').replaceChildren(...DRUMS.map((v) => { const d = el('div', { textContent: v[0].toUpperCase() + v.slice(1) }); d.style.height = `${DRUM_ROW}px`; d.style.color = TINT[v]; return d; }));
  for (const voice of ROLLS) $(`${voice}labels`).replaceChildren(...[...Array(PITCHES)].map((_, r) => {
    const pitch = 12 - r, d = el('div', { textContent: `${NOTES[(comp.key + pitch) % 12]}${pitch === 0 || pitch === 12 ? ' ·' : ''}` });
    d.style.height = `${BASS_ROW}px`; d.style.fontSize = '10px'; d.style.color = SCALE.includes(pitch) ? TINT[voice] : '';
    return d;
  }));
  buildVoices(); buildWords();
}
function buildWords() {
  const s = comp.sections[sel], world = comp.worlds.find((w) => w.name === s.world);
  $('wordhead').textContent = `Words for “${s.name}”`;
  $('world').replaceChildren(...comp.worlds.map((w) => new Option(w.name, w.name, false, w.name === s.world)));
  if (document.activeElement !== $('worldname')) $('worldname').value = world.name;
  if (document.activeElement !== $('worldtext')) $('worldtext').value = world.text;
  if (document.activeElement !== $('colours')) $('colours').value = s.colours;
  if (document.activeElement !== $('worldaction')) $('worldaction').value = world.action;
  if (document.activeElement !== $('moment')) $('moment').value = s.moment;
  $('moment').placeholder = world.action;
  $('blend').value = s.blend; $('worlddel').disabled = comp.worlds.length < 2;
  $('told').textContent = promptFor(comp, sel);
}
function buildLevels() {
  const L = levels(comp), names = { kick: 'Kick', snare: 'Snare', hat: 'Hat', bass: 'Bass', lead: 'Lead', fx: 'Riser, impact', bed: 'Bed', duck: 'Bed dip on kick', master: 'Master' };
  $('levels').replaceChildren(...Object.keys(names).map((k) => {
    const out = el('output', { textContent: L[k].toFixed(2) }), input = el('input', { type: 'range', min: 0, max: k === 'duck' ? 1 : 1.5, step: 0.05, value: L[k] });
    input.addEventListener('pointerdown', remember);
    input.addEventListener('input', () => {
      comp.levels = { ...(comp.levels || {}), [k]: Number(input.value) }; out.textContent = Number(input.value).toFixed(2);
      const D = player.D;
      if (D) { D.L = levels(comp); if (k === 'master') D.out.gain.value = D.L.master; else if (D[k]?.gain) D[k].gain.value = D.L[k]; }
      touch();
    });
    return el('div', { className: 'knob' }, el('label', { textContent: names[k] }), input, out);
  }));
}
function build() {
  $('title').value = comp.title || ''; $('bpm').value = comp.bpm; $('steps').value = comp.steps || 16; $('soft').value = comp.soft ?? 14; $('delay').value = Math.round((comp.lead ?? 0) * 1000 * 10) / 10;
  $('key').replaceChildren(...[...Array(13)].map((_, i) => new Option(`${NOTES[(28 + i) % 12]}${Math.floor((28 + i) / 12) - 1}`, 28 + i, false, 28 + i === comp.key)));
  if (comp.bed && ![...$('bed').options].some((o) => o.value === comp.bed)) $('bed').append(new Option(comp.bed, comp.bed));   // a bed chosen earlier stays visible
  $('bed').value = comp.bed || '';
  $('kit').replaceChildren(...Object.entries(KITS).map(([k, label]) => new Option(label, k, false, k === (comp.kit || 'synth'))));
  buildSection(); buildLevels(); dirty = true;
}

// ------------------------------------------------------------------------------------------ drawing
function drawTimeline(pos) {
  const c = $('timeline'), dpr = devicePixelRatio || 1, wide = c.clientWidth;
  if (c.width !== Math.round(wide * dpr)) { c.width = Math.round(wide * dpr); c.height = 116 * dpr; }
  const x = c.getContext('2d'), at = (t) => t / E.duration * wide;
  x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, wide, 116);
  E.sections.forEach((s, i) => {
    const a = at(s.start), b = at(s.end), sec = comp.sections[i];
    x.fillStyle = hex(sec.ground); x.fillRect(a, 0, b - a - 1, 38);
    x.fillStyle = hex(sec.band); x.globalAlpha = 0.85; x.fillRect(a, 30, b - a - 1, 8); x.globalAlpha = 1;
    if (i === sel) { x.strokeStyle = '#ff8a4c'; x.lineWidth = 2; x.strokeRect(a + 1, 1, b - a - 3, 36); }
    x.fillStyle = '#f1e9e3'; x.font = '600 12px -apple-system, system-ui, sans-serif'; x.fillText(sec.name, a + 7, 15, b - a - 12);
    x.fillStyle = '#a8998f'; x.font = '11px -apple-system, system-ui, sans-serif'; x.fillText(`${sec.bars} bar${sec.bars > 1 ? 's' : ''}`, a + 7, 27, b - a - 12);
  });
  for (const scene of scenes(comp, E)) {                           // the words: one block for as long as the text stays the same
    const a = at(scene.at), next = E.sections.find((q) => q.start > scene.at && !scene.sections.includes(q.name)), b = at(next ? next.start : E.music);
    x.fillStyle = '#2b2522'; x.fillRect(a, 42, b - a - 1, 16);
    x.save(); x.beginPath(); x.rect(a, 42, b - a - 4, 16); x.clip();          // long words are cut off, not squeezed
    x.fillStyle = '#d9c9bd'; x.font = '11px -apple-system, system-ui, sans-serif'; const first = comp.sections[Number(scene.name.split(' ')[0]) - 1];              // the dark opening scene belongs to no section
    x.fillText(first ? `${scene.world} · ${first.colours}` : 'dark opening', a + 7, 54);
    x.restore();
  }
  VOICES.forEach((v, row) => {
    x.fillStyle = '#1d1917'; x.fillRect(0, 64 + row * 10, wide, 8);
    x.fillStyle = TINT[v];
    for (const e of E.ev[v]) x.fillRect(at(e.t), 64 + row * 10, Math.max(1.5, ROLLS.includes(v) ? at(e.len) - 1 : 1.5), 8);
  });
  x.fillStyle = '#fff'; x.fillRect(at(pos) - 0.75, 0, 1.5, 116);
}
function column(pos) {                                            // which step of the pattern is sounding
  const s = E.sections[sel];
  return pos >= s.start && pos < s.end ? Math.floor((pos - s.start) / E.step + 1e-6) % s.loop : -1;
}
function backdrop(x, loop, rows, rowHeight, now, shade) {
  x.clearRect(0, 0, loop * CELL, rows * rowHeight);
  for (let k = 0; k < loop; k++) for (let r = 0; r < rows; r++) {
    x.fillStyle = k === now ? '#4a3a30' : shade(k, r);
    x.fillRect(k * CELL + 1, r * rowHeight + 1, CELL - 2, rowHeight - 2);
  }
  x.fillStyle = '#6b5d55';
  for (let k = E.bar; k < loop; k += E.bar) x.fillRect(k * CELL - 1, 0, 2, rows * rowHeight);
}
function drawGrids(pos) {
  const s = comp.sections[sel], loop = s.patternBars * E.bar, now = player.playing ? column(pos) : -1, dpr = devicePixelRatio || 1;
  let x = $('drums').getContext('2d'); x.setTransform(dpr, 0, 0, dpr, 0, 0);
  backdrop(x, loop, 3, DRUM_ROW, now, (k) => (Math.floor(k / 4) % 2 ? '#231e1c' : '#2b2522'));
  DRUMS.forEach((v, r) => (s.patterns[v] || []).forEach((vel, k) => {
    if (!vel || k >= loop) return;
    x.fillStyle = TINT[v]; x.globalAlpha = vel >= 0.9 ? 1 : 0.45;
    x.beginPath(); x.roundRect(k * CELL + 3, r * DRUM_ROW + 4, CELL - 6, DRUM_ROW - 8, 4); x.fill(); x.globalAlpha = 1;
  }));
  for (const voice of ROLLS) {
    x = $(voice).getContext('2d'); x.setTransform(dpr, 0, 0, dpr, 0, 0);
    backdrop(x, loop, PITCHES, BASS_ROW, now, (k, r) => (SCALE.includes(12 - r) ? (Math.floor(k / 4) % 2 ? '#262020' : '#2e2626') : (Math.floor(k / 4) % 2 ? '#1d1917' : '#221d1b')));
    x.fillStyle = TINT[voice];
    for (const n of s.patterns[voice]) { if (n.step >= loop) continue; x.beginPath(); x.roundRect(n.step * CELL + 2, (12 - n.pitch) * BASS_ROW + 2, Math.min(n.len, loop - n.step) * CELL - 4, BASS_ROW - 4, 3); x.fill(); }
  }
}
function frame() {
  let pos = player.position();
  if (player.playing && !loopOn) {                                // follow the playhead from section to section
    const here = sectionAt(E, pos).index;
    if (here !== sel && pos < E.music) { sel = here; buildSection(); }
  }
  drawMask($('stage').getContext('2d'), comp, E, modelRate ? modelTime(pos, comp.lead ?? 0) : pos);
  if (player.playing || dirty) { drawTimeline(pos); drawGrids(pos); dirty = false; }
  const sec = sectionAt(E, pos), bar = Math.floor(pos / (E.step * E.bar)) + 1;
  $('clock').innerHTML = `${Math.floor(pos / 60)}:${(pos % 60).toFixed(1).padStart(4, '0')} <small>bar ${Math.min(bar, Math.round(E.music / (E.step * E.bar)))} · ${pos < E.music ? `${sec.name} · ${comp.sections[sec.index].world}` : 'tail'}</small>`;
  requestAnimationFrame(frame);
}

// ------------------------------------------------------------------------------------------ playing
function setPlaying(on) { $('play').textContent = on ? 'Stop' : 'Play'; dirty = true; }
function toggle() {
  if (player.playing) { player.stop(); setPlaying(false); return; }
  const from = loopOn ? E.sections[sel].start : (player.rest ?? 0) >= E.duration - 0.05 ? 0 : (player.rest ?? 0);
  player.play(from); setPlaying(true);
}
player.onend = () => { player.rest = 0; setPlaying(false); };
function seek(t, choose = true) {
  if (choose) { sel = sectionAt(E, Math.min(t, E.music - 0.001)).index; buildSection(); }
  if (player.playing) player.play(loopOn ? E.sections[sel].start : t); else player.rest = t;
  dirty = true;
}

// ------------------------------------------------------------------------------------------ editing the grids
function cell(event, canvas, rowHeight) {
  const box = canvas.getBoundingClientRect();
  return { k: Math.floor((event.clientX - box.left) / CELL), r: Math.floor((event.clientY - box.top) / rowHeight) };
}
function resize(s, bars) {                                        // a longer pattern starts as repeats of the old one
  const old = s.patternBars * E.bar, n = bars * E.bar;
  for (const v of DRUMS) { const p = s.patterns[v] || []; s.patterns[v] = [...Array(n)].map((_, k) => p[k % old] || 0); }
  for (const voice of ROLLS) {
    const line = [];
    for (let c = 0; c * old < n; c++) for (const note of s.patterns[voice]) if (note.step < old && c * old + note.step < n) line.push({ ...note, step: c * old + note.step });
    s.patterns[voice] = line;
  }
  s.patternBars = bars;
}
function meter(steps) {                                           // another number of sixteenths in a bar: each bar keeps what still fits
  const old = E.bar;
  for (const s of comp.sections) {
    for (const v of DRUMS) { const p = s.patterns[v] || []; s.patterns[v] = [...Array(s.patternBars * steps)].map((_, k) => (k % steps < old ? p[Math.floor(k / steps) * old + k % steps] || 0 : 0)); }
    for (const voice of ROLLS) s.patterns[voice] = s.patterns[voice].filter((n) => n.step % old < steps).map((n) => ({ ...n, step: Math.floor(n.step / old) * steps + n.step % old, len: Math.min(n.len, steps - n.step % old) }));
  }
  comp.steps = steps;
}
function tidy(s, keep, voice) {                                   // one note at a time in a voice: a new note cuts the others short
  const loop = s.patternBars * E.bar;
  let list = s.patterns[voice].filter((n) => n === keep || !(n.step >= keep.step && n.step < keep.step + keep.len));
  for (const n of list) if (n !== keep && n.step < keep.step && n.step + n.len > keep.step) n.len = keep.step - n.step;
  keep.len = Math.max(1, Math.min(keep.len, loop - keep.step));
  s.patterns[voice] = list.sort((a, b) => a.step - b.step);
}
let paint = null, drawing = null;
$('drums').addEventListener('pointerdown', (event) => {
  const s = comp.sections[sel], { k, r } = cell(event, $('drums'), DRUM_ROW), v = DRUMS[r];
  if (!v || k < 0 || k >= s.patternBars * E.bar) return;
  remember(); $('drums').setPointerCapture(event.pointerId);
  const value = s.patterns[v][k] ? 0 : (event.shiftKey ? 0.55 : 1);
  paint = { v, value }; s.patterns[v][k] = value;
  if (value && !player.playing) player.audition(v, { vel: value });
  touch();
});
$('drums').addEventListener('pointermove', (event) => {
  if (!paint) return;
  const s = comp.sections[sel], { k } = cell(event, $('drums'), DRUM_ROW);
  if (k >= 0 && k < s.patternBars * E.bar && s.patterns[paint.v][k] !== paint.value) { s.patterns[paint.v][k] = paint.value; touch(); }
});
for (const voice of ROLLS) {                                     // the two note grids work the same way
  $(voice).addEventListener('pointerdown', (event) => {
    const s = comp.sections[sel], { k, r } = cell(event, $(voice), BASS_ROW), pitch = 12 - r;
    if (pitch < 0 || pitch > 12 || k < 0 || k >= s.patternBars * E.bar) return;
    remember(); $(voice).setPointerCapture(event.pointerId);
    const hit = s.patterns[voice].find((n) => n.pitch === pitch && k >= n.step && k < n.step + n.len);
    if (hit) s.patterns[voice] = s.patterns[voice].filter((n) => n !== hit);
    else {
      drawing = { step: k, pitch, len: 1, voice }; s.patterns[voice].push(drawing); tidy(s, drawing, voice);
      if (!player.playing) player.audition(voice, { pitch, len: 0.25 });
    }
    touch();
  });
  $(voice).addEventListener('pointermove', (event) => {
    if (!drawing || drawing.voice !== voice) return;
    const s = comp.sections[sel], { k } = cell(event, $(voice), BASS_ROW), len = Math.max(1, k - drawing.step + 1);
    if (len !== drawing.len) { drawing.len = len; tidy(s, drawing, voice); touch(); }
  });
}
addEventListener('pointerup', () => { if (drawing) delete drawing.voice; paint = null; drawing = null; });

// ------------------------------------------------------------------------------------------ the other controls
const edit = (fn, rebuild = true) => () => { remember(); fn(comp.sections[sel]); touch(rebuild); };
$('play').addEventListener('click', toggle);
$('loop').addEventListener('click', () => { loopOn = !loopOn; $('loop').classList.toggle('on', loopOn); if (player.playing) player.play(loopOn ? E.sections[sel].start : player.position()); });
$('rate').addEventListener('click', () => { modelRate = !modelRate; $('rate').classList.toggle('on', modelRate); });
$('timeline').addEventListener('pointerdown', (event) => { const box = $('timeline').getBoundingClientRect(); seek(Math.max(0, (event.clientX - box.left) / box.width * E.duration)); });
$('title').addEventListener('input', () => { comp.title = $('title').value; touch(); });
$('bpm').addEventListener('change', () => { remember(); comp.bpm = Math.min(180, Math.max(50, Number($('bpm').value) || 100)); const was = player.playing; player.stop(); setPlaying(false); player.rest = 0; touch(true); if (was) toggle(); });
$('key').addEventListener('change', () => { remember(); comp.key = Number($('key').value); touch(true); });
$('delay').addEventListener('change', () => { remember(); comp.lead = Math.min(250, Math.max(0, Number($('delay').value) || 0)) / 1000; touch(); });
$('steps').addEventListener('change', () => { remember(); meter(Number($('steps').value)); player.stop(); setPlaying(false); player.rest = 0; touch(true); });
$('soft').addEventListener('change', () => { remember(); comp.soft = Math.min(40, Math.max(0, Number($('soft').value) || 0)); touch(); });
$('band').addEventListener('input', () => { comp.sections[sel].band = rgb($('band').value); touch(); });
$('ground').addEventListener('input', () => { comp.sections[sel].ground = rgb($('ground').value); touch(); });
for (const [id, n] of [['tone2', 0], ['tone3', 1]]) {
  $(id).addEventListener('pointerdown', remember);
  $(id).addEventListener('input', () => { const s = comp.sections[sel]; s.tones = s.tones || [[...s.band], [...s.band]]; s.tones[n] = rgb($(id).value); touch(); });
}
$('theme').replaceChildren(new Option('Custom colours', ''), ...Object.entries(THEMES).map(([k, v]) => new Option(v.label, k)));
$('theme').addEventListener('change', () => { if (!$('theme').value) { comp.theme = ''; touch(); return; } remember(); applyTheme(comp, $('theme').value); touch(); buildVoices(); });
for (const id of ['band', 'ground']) $(id).addEventListener('pointerdown', remember);
$('maskall').addEventListener('click', () => { remember(); const s = comp.sections[sel]; for (const o of comp.sections) if (o !== s) { o.mask = JSON.parse(JSON.stringify(s.mask)); o.band = [...s.band]; o.ground = [...s.ground]; } touch(); });
$('name').addEventListener('input', () => { comp.sections[sel].name = $('name').value; touch(); $('maskhead').textContent = `Mask for “${$('name').value}”`; });
$('bars').addEventListener('change', edit((s) => { s.bars = Math.min(32, Math.max(1, Math.round(Number($('bars').value)) || 1)); }));
$('pbars').addEventListener('change', edit((s) => resize(s, Number($('pbars').value))));
$('riser').addEventListener('click', edit((s) => { s.riser = !s.riser; }));
$('impact').addEventListener('click', edit((s) => { s.impact = !s.impact; }));
$('invert').addEventListener('click', edit((s) => { s.invert = !s.invert; }));
$('level').addEventListener('pointerdown', remember);
$('level').addEventListener('input', () => { comp.sections[sel].level = Number($('level').value); $('levelOut').textContent = Number($('level').value).toFixed(2); touch(); });
$('world').addEventListener('change', edit((s) => { s.world = $('world').value; }));
$('worldname').addEventListener('input', () => {                   // a new name must be its own; sections that use the world follow it
  const s = comp.sections[sel], world = comp.worlds.find((w) => w.name === s.world), name = $('worldname').value.trim();
  if (!name || name === world.name || comp.worlds.some((w) => w.name === name)) return;
  remember(); for (const o of comp.sections) if (o.world === world.name) o.world = name;
  world.name = name; touch(); buildWords();
});
$('worldtext').addEventListener('focus', remember);
$('worldtext').addEventListener('input', () => { comp.worlds.find((w) => w.name === comp.sections[sel].world).text = $('worldtext').value; touch(); buildWords(); });
$('worldaction').addEventListener('focus', remember);
$('worldaction').addEventListener('input', () => { comp.worlds.find((w) => w.name === comp.sections[sel].world).action = $('worldaction').value; touch(); buildWords(); });
$('moment').addEventListener('focus', remember);
$('moment').addEventListener('input', () => { comp.sections[sel].moment = $('moment').value; touch(); buildWords(); });
$('worldnew').addEventListener('click', edit((s) => {
  let n = comp.worlds.length + 1; while (comp.worlds.some((w) => w.name === `world ${n}`)) n++;
  comp.worlds.push({ name: `world ${n}`, text: 'A surreal vision: large and small glowing forms in {colours} on deep black, luminous, delicate, dreamlike.', action: 'The forms drift and change slowly.' });
  s.world = `world ${n}`;
}));
$('worlddel').addEventListener('click', edit((s) => {
  if (comp.worlds.length < 2) return;
  const gone = s.world; comp.worlds = comp.worlds.filter((w) => w.name !== gone);
  for (const o of comp.sections) if (o.world === gone) o.world = comp.worlds[0].name;
}));
$('worldall').addEventListener('click', edit((s) => { for (const o of comp.sections) o.world = s.world; }));
$('colours').addEventListener('focus', remember);
$('colours').addEventListener('input', () => { comp.sections[sel].colours = $('colours').value; touch(); buildWords(); });
$('coloursauto').addEventListener('click', edit((s) => { s.colours = colourWords(s.band); }));
$('blend').addEventListener('change', edit((s) => { s.blend = Math.min(16, Math.max(0, Number($('blend').value) || 0)); }));
$('dup').addEventListener('click', edit((s) => { comp.sections.splice(sel + 1, 0, JSON.parse(JSON.stringify(s))); comp.sections[sel + 1].name = `${s.name} copy`; sel += 1; }));
$('add').addEventListener('click', edit((s) => { comp.sections.splice(sel + 1, 0, section('New', 2, 1, {}, {}, [...s.band], [...s.ground])); sel += 1; }));
$('del').addEventListener('click', edit(() => { if (comp.sections.length > 1) { comp.sections.splice(sel, 1); sel = Math.max(0, sel - 1); } }));
$('left').addEventListener('click', edit(() => { if (sel > 0) { const [s] = comp.sections.splice(sel, 1); comp.sections.splice(--sel, 0, s); } }));
$('right').addEventListener('click', edit(() => { if (sel < comp.sections.length - 1) { const [s] = comp.sections.splice(sel, 1); comp.sections.splice(++sel, 0, s); } }));
$('kit').addEventListener('change', () => { remember(); comp.kit = $('kit').value; touch(); if (player.playing) player.play(player.position()); });
$('bed').addEventListener('change', async () => { remember(); comp.bed = $('bed').value || null; touch(); await loadBed(); if (player.playing) player.play(player.position()); });
$('comps').addEventListener('change', () => open($('comps').value));
$('new').addEventListener('click', async () => {
  const names = await list(); let n = 1; while (names.includes(`piece_${n}`)) n++;
  comp = starter(`piece_${n}`, `Piece ${n}`); comp.sections = [section('One', 4, 1, { kick: 'x...x...x...x...' }, { kick: g('rings') }, [205, 85, 40], [12, 7, 4])];
  await save(); await list(comp.name); await open(comp.name);
});
$('copy').addEventListener('click', async () => {
  const names = await list(); let n = 2, name = `${comp.name}_copy`; while (names.includes(name)) name = `${comp.name}_copy${n++}`;
  comp = { ...JSON.parse(JSON.stringify(comp)), name, title: `${comp.title} copy` };
  await save(); await list(name); await open(name);
});
addEventListener('keydown', (event) => {
  const typing = ['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement?.tagName) && document.activeElement.type !== 'range';
  if (event.code === 'Space' && !typing) { event.preventDefault(); toggle(); }
  if ((event.metaKey || event.ctrlKey) && event.key === 'z' && !typing) { event.preventDefault(); undo(); }
});
addEventListener('resize', () => { dirty = true; });

// ------------------------------------------------------------------------------------------ export
async function send(path, body) {
  const r = await fetch(`/api/export/${comp.name}/${path}`, { method: 'POST', body });
  const answer = await r.json();
  if (!r.ok) throw new Error(answer.error);
  return answer;
}
export async function exportAll() {
  if (busy) return null;
  busy = true; $('export').disabled = true; player.stop(); setPlaying(false);
  try {
    clearTimeout(saveTimer); await save();
    await loadBed();
    const result = await exportPiece(comp, E, bedBuffer, send, (text) => status(`Export: ${text}`));
    status(`Exported ${result.frames} mask pictures and the track`);
    $('doneText').innerHTML = `<p>${result.seconds.toFixed(1)} seconds, ${result.frames} mask pictures.</p><p>Track: <code>${result.track}</code><br>Drums and bass alone: <code>${result.stem}</code><br>Mask pictures: <code>${result.masks}/</code><br>Mask with the track: <code>${result.film}</code></p><p>Tell your agent the export is ready, or run <code>uv run art-machine render ${comp.name}</code>.</p>`;
    $('done').showModal();
    return result;
  } catch (error) { status(`Export failed: ${error.message}`, true); return null; } finally { busy = false; $('export').disabled = false; }
}
$('export').addEventListener('click', exportAll);

// ------------------------------------------------------------------------------------------ start
(async () => {
  try {
    await loadSamples();                                          // the orchestra kit's recordings, if they are there
    const beds = await (await fetch('/api/beds')).json();
    $('bed').replaceChildren(new Option('none', ''), ...beds.map((b) => new Option(b, b)));
    let names = await list(), last = null;
    try { last = localStorage.getItem('art-machine-last'); } catch (_) { /* private window */ }
    if (!names.length) { comp = ensurePrompts(starter()); await save(); names = await list('ember'); }
    const name = names.includes(last) ? last : names[0];
    await list(name); await open(name);
    requestAnimationFrame(frame);
    window.studio = { get comp() { return comp; }, get E() { return E; }, player, exportAll, open,
      audio: async () => { await loadSamples(); await send('audio/mix', wav(await renderAudio(comp, E, bedBuffer, true))); return comp.name; } };     // for looking in from the console
  } catch (error) { status(`Could not start: ${error.message}`, true); }
})();
