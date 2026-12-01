// The Art Machine museum: twenty films hanging in a ring in a dark room as clouds of points, each with its name on the floor.
// Far away a film is a loose, slowly turning cloud. As you walk towards it the points settle into the moving
// picture and its music rises from where it hangs. Nothing opens and nothing is selected: you only walk.
// After the Latent Museum of thedatalife.net, with films in place of still images.

import * as THREE from 'three';

const POINTS = 30000;            // per film; the floor reflection draws them a second time
const HOVER = 2.25;              // metres: the heart of a cloud above the floor
const EYE = 1.62, WALK = 4.6, CLEARANCE = 2.6;
const SPACING = 8.5;             // metres between neighbours round the ring
const RESOLVE = [16, 5.2];       // metres: where a cloud starts to settle, and where it is the picture
const HEAR = [2.5, 9];             // metres: full volume inside the first, silence beyond the second
const WATCH = 6.5;               // metres: inside this you are watching a film; the arrows show and the address is its own
const AWAKE = 36;                // metres: beyond this the fog hides a film, so it is paused
const BG = 0x030305;
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const clamp01 = (v) => Math.min(1, Math.max(0, v));
const damp = (cur, target, rate, dt) => cur + (target - cur) * (1 - Math.exp(-rate * dt));
const $ = (id) => document.getElementById(id);

function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
function noise2(seed) {          // smooth noise in 0..1, so a picture assembles in patches
  const r = rng(seed), N = 16, grid = Float32Array.from({ length: N * N }, () => r());
  const at = (x, y) => grid[((y % N + N) % N) * N + ((x % N + N) % N)];
  return (u, v) => { const x = u * N, y = v * N, x0 = Math.floor(x), y0 = Math.floor(y), fx = x - x0, fy = y - y0, sx = fx * fx * (3 - 2 * fx), sy = fy * fy * (3 - 2 * fy);
    return (at(x0, y0) * (1 - sx) + at(x0 + 1, y0) * sx) * (1 - sy) + (at(x0, y0 + 1) * (1 - sx) + at(x0 + 1, y0 + 1) * sx) * sy; };
}

const VERT = /* glsl */ `
  attribute vec3 aTarget;
  attribute vec2 aUv;
  attribute vec2 aSeed;        // x: a random number for this point; y: when it joins the picture
  uniform sampler2D uFilm;
  uniform float uTime, uProgress, uColour, uPointScale, uWorldSize, uFogD, uStill, uGain;
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    float p = smoothstep(aSeed.y * 0.6, aSeed.y * 0.6 + 0.4, uProgress);
    // the loose cloud: a slow swirl that draws in as you come closer
    vec3 cloud = position;
    cloud.y -= ${HOVER.toFixed(2)};
    float swirl = uTime * 0.14 * (1.0 - p) * (1.0 - uStill) + aSeed.x * 0.4;
    float ca = cos(swirl), sa = sin(swirl);
    cloud.xz = mat2(ca, -sa, sa, ca) * cloud.xz;
    cloud *= mix(1.0, 0.4, uProgress);
    cloud.y += ${HOVER.toFixed(2)};
    float pe = p * p * (3.0 - 2.0 * p);
    vec3 pos = mix(cloud, aTarget, pe);
    float breath = p * (1.0 - uStill);
    pos.z += sin(uTime * 0.9 + aTarget.y * 2.3 + aTarget.x * 1.4) * 0.006 * breath;

    // every point carries the film's own colour at its place in the frame, so the cloud flickers with the film
    vec3 film = texture2D(uFilm, aUv).rgb;
    float cp = smoothstep(aSeed.y * 0.5, aSeed.y * 0.5 + 0.5, uColour);
    float glow = 0.55 + 0.25 * sin(aSeed.x * 6.283 + uTime * 0.5 * (1.0 - uStill));
    vec3 col = mix(film * glow + vec3(0.02, 0.022, 0.03), film, cp);
    vColor = col * uGain;
    vAlpha = mix(0.34, 1.0, p);

    vec4 mv = modelViewMatrix * vec4(pos, 1.0);
    float dist = max(0.1, length(mv.xyz));
    vColor *= exp(-dist * dist * uFogD * uFogD);
    gl_PointSize = uWorldSize * mix(2.6, 1.0, p) * uPointScale / dist;
    gl_Position = projectionMatrix * mv;
  }`;
const FRAG = /* glsl */ `
  precision highp float;
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    float a = smoothstep(0.5, 0.12, length(gl_PointCoord - 0.5));
    gl_FragColor = vec4(vColor, a * vAlpha);
  }`;

class Piece {
  constructor(entry, index, count, listener) {
    this.entry = entry;
    this.slug = entry.title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');   // its address: museum.html#umbrellas
    const angle = Math.PI + index * Math.PI * 2 / count, radius = ringRadius(count);   // one ring; the first film is straight ahead
    this.angle = angle;
    this.position = new THREE.Vector3(Math.sin(angle) * radius, 0, Math.cos(angle) * radius);
    this.distance = 99;
    const aspect = 512 / 296, W = Math.min(4, 2.6 * Math.sqrt(aspect)), H = W / aspect;
    const cols = Math.round(Math.sqrt(POINTS * aspect)), rows = Math.round(POINTS / cols), n = cols * rows;
    const r = rng(index * 7919 + 13), noise = noise2(index * 104729 + 7), bend = 0.4 / ((W / 2) * (W / 2));
    const pos = new Float32Array(n * 3), target = new Float32Array(n * 3), uv = new Float32Array(n * 2), seed = new Float32Array(n * 2);
    for (let i = 0; i < n; i++) {
      const g = () => (r() + r() + r() - 1.5) * 0.8;                        // a soft ball round the hover point
      pos.set([g() * 1.9, HOVER + g() * 1.5, g() * 1.9], i * 3);
      const cu = (i % cols) / (cols - 1), cv = Math.floor(i / cols) / (rows - 1), x = (cu - 0.5) * W;
      target.set([x, HOVER + (0.5 - cv) * H, -bend * x * x], i * 3);        // a gently curved screen
      uv.set([cu, 1 - cv], i * 2);
      const own = r();
      seed.set([own, clamp01(noise(cu * 5, cv * 5) * 0.62 + own * 0.38)], i * 2);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('aTarget', new THREE.BufferAttribute(target, 3));
    geo.setAttribute('aUv', new THREE.BufferAttribute(uv, 2));
    geo.setAttribute('aSeed', new THREE.BufferAttribute(seed, 2));

    this.video = Object.assign(document.createElement('video'), { src: `media/films/${entry.id}.mp4`, loop: true, playsInline: true, preload: 'auto', muted: true });
    this.video.setAttribute('playsinline', '');
    this.texture = new THREE.VideoTexture(this.video);
    this.texture.minFilter = this.texture.magFilter = THREE.LinearFilter;
    this.texture.generateMipmaps = false;
    this.texture.colorSpace = THREE.NoColorSpace;                              // the film's colours pass through as they are
    this.uniforms = { uFilm: { value: this.texture }, uTime: { value: 0 }, uProgress: { value: 0 }, uColour: { value: 0 }, uPointScale: { value: 800 },
      uWorldSize: { value: (W / cols) * 1.5 }, uFogD: { value: 0.026 }, uStill: { value: reduced ? 1 : 0 }, uGain: { value: 1.3 } };
    const mat = new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader: FRAG, uniforms: this.uniforms, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending });
    this.points = new THREE.Points(geo, mat);
    this.mirror = new THREE.Points(geo, mat);                                  // the same points under the floor: a reflection
    this.mirror.scale.y = -1;
    this.yaw = angle + Math.PI;                                                // facing the middle of the ring
    for (const [object, order] of [[this.points, 4], [this.mirror, 1]]) { object.frustumCulled = false; object.renderOrder = order; object.position.copy(this.position); object.rotation.y = this.yaw; }

    // the film's own soundtrack, placed where the film hangs
    this.sound = new THREE.PositionalAudio(listener);
    this.sound.setMediaElementSource(this.video);
    this.sound.setDistanceModel('linear'); this.sound.setRefDistance(HEAR[0]); this.sound.setMaxDistance(HEAR[1]); this.sound.setRolloffFactor(1);
    this.sound.panner.panningModel = 'HRTF';
    this.sound.position.set(0, HOVER, 0);
    this.points.add(this.sound);
    this.awake = false;

    // the film's name, thrown on the plinth under it, where it stays in view while you watch
    this.nameMat = new THREE.MeshBasicMaterial({ map: nameTexture(entry), transparent: true, opacity: 0.3, blending: THREE.AdditiveBlending, depthWrite: false });
    const plate = new THREE.Mesh(new THREE.PlaneGeometry(NAME[0], NAME[0] / 4), this.nameMat);
    plate.rotation.x = -Math.PI / 2; plate.renderOrder = 5;
    this.name = new THREE.Group(); this.name.add(plate);
    this.name.position.set(this.position.x - Math.sin(angle) * NAME[1], 0.41, this.position.z - Math.cos(angle) * NAME[1]);
    this.name.rotation.y = angle + Math.PI;
  }

  update(dt, time, cam) {
    const dx = cam.x - this.position.x, dz = cam.z - this.position.z, d = Math.hypot(dx, dz), u = this.uniforms;
    this.distance = d;
    u.uTime.value = time;
    const rate = reduced ? 12 : 2.4;
    u.uProgress.value = damp(u.uProgress.value, clamp01((RESOLVE[0] - d) / (RESOLVE[0] - RESOLVE[1])), rate, dt);
    u.uColour.value = damp(u.uColour.value, clamp01((19 - d) / (19 - 7.5)), rate, dt);
    this.nameMat.opacity = 0.3 + 0.7 * u.uColour.value;                        // the name brightens as you come near
    if (d > 0.5) {                                                             // the piece turns, slowly, to meet you
      let turn = Math.atan2(dx, dz) - this.yaw;
      turn = Math.atan2(Math.sin(turn), Math.cos(turn));
      this.yaw += turn * (1 - Math.exp(-0.5 * dt));
      this.points.rotation.y = this.mirror.rotation.y = this.yaw;
    }
  }

  wake(on) {                                                                   // far films rest: the fog hides them and they cannot be heard
    if (on === this.awake) return;
    this.awake = on;
    if (on) this.video.play().catch(() => { this.awake = false; }); else this.video.pause();
  }
}

const ringRadius = (count) => SPACING / (2 * Math.sin(Math.PI / count));
const VIEW = 4.2;                // metres: how far in front of a film you stand to watch it
const NAME = [2.4, 0.5];         // metres: the width of a name on its film's plinth, and how far towards the viewer it sits from the middle
function nameTexture(entry) {
  const c = document.createElement('canvas'); c.width = 1024; c.height = 256;
  const x = c.getContext('2d'), font = '-apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif';
  x.textAlign = 'center'; x.textBaseline = 'middle'; x.shadowColor = 'rgba(200,212,255,0.9)'; x.shadowBlur = 22;
  let px = 92; const title = entry.title.toUpperCase();
  x.letterSpacing = '0.14em';
  do { x.font = `600 ${px}px ${font}`; px -= 4; } while (x.measureText(title).width > 940 && px > 30);
  x.fillStyle = '#eef0ff'; x.fillText(title, 512, 104);
  x.shadowBlur = 10; x.letterSpacing = '0.3em'; x.font = `500 30px ${font}`; x.fillStyle = 'rgba(200,208,240,0.75)';
  x.fillText((entry.group || '').toUpperCase(), 512, 196);
  const t = new THREE.CanvasTexture(c); t.anisotropy = 8; return t;
}

function glow(inner, outer) {
  const c = document.createElement('canvas'); c.width = c.height = 256;
  const x = c.getContext('2d'), g = x.createRadialGradient(128, 128, 8, 128, 128, 128);
  g.addColorStop(0, inner); g.addColorStop(1, outer); x.fillStyle = g; x.fillRect(0, 0, 256, 256);
  return new THREE.CanvasTexture(c);
}

function room(scene, pieces) {
  scene.background = new THREE.Color(BG);
  scene.fog = new THREE.FogExp2(BG, 0.026);
  const floor = new THREE.Mesh(new THREE.CircleGeometry(90, 72), new THREE.MeshBasicMaterial({ color: 0x08080d, transparent: true, opacity: 0.88 }));
  floor.rotation.x = -Math.PI / 2; floor.renderOrder = 2; scene.add(floor);
  const slab = new THREE.BoxGeometry(2.5, 0.4, 2.5), slabMat = new THREE.MeshBasicMaterial({ color: 0x0c0c12 });
  const pool = new THREE.PlaneGeometry(7, 7), poolMat = new THREE.MeshBasicMaterial({ map: glow('rgba(185,200,255,0.5)', 'rgba(185,200,255,0)'), transparent: true, opacity: 0.3, blending: THREE.AdditiveBlending, depthWrite: false });
  for (const p of pieces) {
    const a = new THREE.Mesh(slab, slabMat); a.position.set(p.position.x, 0.2, p.position.z); a.renderOrder = 3; scene.add(a);
    const b = new THREE.Mesh(pool, poolMat); b.rotation.x = -Math.PI / 2; b.position.set(p.position.x, 0.02, p.position.z); b.renderOrder = 3; scene.add(b);
  }
}

class Walk {                                                                   // drag to look, keys to walk, click to glide
  constructor(camera, dom, pieces, limit) {
    Object.assign(this, { camera, pieces, limit, pos: new THREE.Vector3(0, EYE, 0), yaw: 0, pitch: 0, vel: new THREE.Vector3(), keys: new Set(), glide: null, drag: null, moved: false });
    this.ray = new THREE.Raycaster();
    dom.addEventListener('pointerdown', (e) => { this.drag = { id: e.pointerId, x: e.clientX, y: e.clientY, far: 0 }; });
    addEventListener('pointermove', (e) => {
      const d = this.drag; if (!d || e.pointerId !== d.id) return;
      const dx = e.clientX - d.x, dy = e.clientY - d.y; d.x = e.clientX; d.y = e.clientY; d.far += Math.abs(dx) + Math.abs(dy);
      if (d.far > 6) { this.yaw -= dx * 0.0042; this.pitch = Math.max(-0.5, Math.min(0.42, this.pitch - dy * 0.0032)); this.moved = true; }
    });
    addEventListener('pointerup', (e) => { const d = this.drag; if (!d || e.pointerId !== d.id) return; this.drag = null; if (d.far <= 6) this.click(e.clientX, e.clientY); });
    const key = (e, down) => {
      const k = e.key.toLowerCase();
      if (!['w', 'a', 's', 'd', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright', 'shift'].includes(k)) return;
      if (down) { this.keys.add(k); this.glide = null; this.moved = true; } else this.keys.delete(k);
      e.preventDefault();
    };
    addEventListener('keydown', (e) => key(e, true)); addEventListener('keyup', (e) => key(e, false)); addEventListener('blur', () => this.keys.clear());
  }

  clampPoint(p) {
    const r = Math.hypot(p.x, p.z);
    if (r > this.limit) { p.x *= this.limit / r; p.z *= this.limit / r; }
    for (const s of this.pieces) {
      const dx = p.x - s.position.x, dz = p.z - s.position.z, d = Math.hypot(dx, dz);
      if (d < CLEARANCE && d > 1e-4) { p.x = s.position.x + dx / d * CLEARANCE; p.z = s.position.z + dz / d * CLEARANCE; }
    }
    return p;
  }

  click(cx, cy) {                                                              // walk to the film or the spot on the floor that was clicked
    this.ray.setFromCamera(new THREE.Vector2(cx / innerWidth * 2 - 1, -(cy / innerHeight) * 2 + 1), this.camera);
    const ray = this.ray.ray, sphere = new THREE.Sphere(), hit = new THREE.Vector3();
    let best = null;
    for (const s of this.pieces) {
      sphere.center.set(s.position.x, HOVER, s.position.z); sphere.radius = 2.2;
      if (ray.intersectSphere(sphere, hit)) { const d = hit.distanceTo(this.pos); if (!best || d < best.d) best = { s, d }; }
    }
    let to = null, look = null;
    if (best) return this.goTo(best.s);
    if (ray.direction.y < -0.01) {
      to = ray.origin.clone().addScaledVector(ray.direction, -ray.origin.y / ray.direction.y); to.y = EYE;
    }
    if (!to) return;
    this.travel(to, look);
  }

  spot(piece) {                                                                // where you stand to watch a film: in front of it, inside the ring
    return new THREE.Vector3(piece.position.x - Math.sin(piece.angle) * VIEW, EYE, piece.position.z - Math.cos(piece.angle) * VIEW);
  }

  goTo(piece, jump = false) {                                                  // glide to a film's viewing spot, or start there
    const to = this.spot(piece), look = new THREE.Vector3(piece.position.x, HOVER - 0.4, piece.position.z);
    if (!jump) return this.travel(to, look);
    this.glide = null; this.vel.set(0, 0, 0); this.pos.copy(to);
    this.yaw = Math.atan2(-(look.x - to.x), -(look.z - to.z));
    this.pitch = Math.atan2(look.y - EYE, VIEW) * 0.8;
    this.place();
  }

  travel(to, look) {
    this.clampPoint(to);
    const far = to.distanceTo(this.pos);
    if (far > 0.05) this.glide = { from: this.pos.clone(), to, look, yaw: this.yaw, pitch: this.pitch, t: 0, dur: reduced ? 0.25 : Math.min(3.2, Math.max(0.85, far / 7)) };
    this.moved = true;
  }

  update(dt) {
    const g = this.glide, k = this.keys;
    if (g) {
      g.t += dt / g.dur;
      const x = clamp01(g.t), t = x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
      this.pos.lerpVectors(g.from, g.to, t);
      if (g.look) {
        const dx = g.look.x - g.to.x, dz = g.look.z - g.to.z;
        let turn = Math.atan2(-dx, -dz) - g.yaw; turn = Math.atan2(Math.sin(turn), Math.cos(turn));
        this.yaw = g.yaw + turn * t;
        this.pitch = g.pitch + (Math.atan2(g.look.y - EYE, Math.hypot(dx, dz)) * 0.8 - g.pitch) * t;
      }
      if (g.t >= 1) this.glide = null;
    } else {
      const f = (k.has('w') || k.has('arrowup') ? 1 : 0) - (k.has('s') || k.has('arrowdown') ? 1 : 0), r = (k.has('d') || k.has('arrowright') ? 1 : 0) - (k.has('a') || k.has('arrowleft') ? 1 : 0);
      const speed = WALK * (k.has('shift') ? 1.7 : 1), sin = Math.sin(this.yaw), cos = Math.cos(this.yaw);
      this.vel.x = damp(this.vel.x, (-sin * f + cos * r) * speed, 8, dt);
      this.vel.z = damp(this.vel.z, (-cos * f - sin * r) * speed, 8, dt);
      this.pos.x += this.vel.x * dt; this.pos.z += this.vel.z * dt;
      this.clampPoint(this.pos);
    }
    this.place();
  }

  place() {
    this.pos.y = EYE;
    this.camera.position.copy(this.pos);
    this.camera.rotation.order = 'YXZ'; this.camera.rotation.y = this.yaw; this.camera.rotation.x = this.pitch;
  }
}

async function boot() {
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: 'high-performance' }); if (!renderer.getContext()) throw new Error('no context'); } catch (_) {
    $('title-sub').textContent = 'This room needs WebGL, which this browser does not offer. The films are all in the collection.'; $('enter').hidden = true; $('quiet').hidden = true; return;
  }
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.75));
  document.body.prepend(renderer.domElement);
  const { pieces: list } = await (await fetch('museum.json')).json();
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(62, innerWidth / innerHeight, 0.1, 180);
  const listener = new THREE.AudioListener();
  camera.add(listener); scene.add(camera);
  const pieces = list.map((entry, i) => new Piece(entry, i, list.length, listener));
  for (const p of pieces) scene.add(p.points, p.mirror, p.name);
  room(scene, pieces);
  const limit = ringRadius(pieces.length) + 9;
  const walk = new Walk(camera, renderer.domElement, pieces, limit);

  let pointScale = 800;
  function size() {
    renderer.setSize(innerWidth, innerHeight); camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix();
    pointScale = renderer.domElement.height / (2 * Math.tan(camera.fov * Math.PI / 360));
    for (const p of pieces) p.uniforms.uPointScale.value = pointScale;
  }
  addEventListener('resize', size); size();

  // ---- the doors: nothing plays until the visitor chooses, with sound or without
  let open = false, sound = false;
  function enter(withSound) {
    open = true; sound = withSound;
    listener.context.resume();
    listener.setMasterVolume(sound ? 1 : 0);
    for (const p of pieces) p.video.muted = false;                            // the sound now runs through the room, not the element
    $('title').classList.add('gone'); $('sound').hidden = false; $('sound').textContent = sound ? 'SOUND ON' : 'SOUND OFF';
    $('hint').textContent = matchMedia('(pointer: coarse)').matches ? 'DRAG TO LOOK · TAP THE FLOOR OR A FILM TO WALK THERE' : 'DRAG TO LOOK · W A S D OR ARROWS TO WALK · CLICK A FILM TO WALK TO IT';
    $('hint').classList.add('show');
  }
  $('enter').addEventListener('click', () => enter(true));
  $('quiet').addEventListener('click', () => enter(false));

  // ---- every film has an address (museum.html#umbrellas), and arrows step round the ring while you watch one
  const bySlug = () => pieces.find((p) => p.slug === decodeURIComponent(location.hash.slice(1)));
  let viewing = null;
  const linked = bySlug();
  if (linked) walk.goTo(linked, true); else walk.place();
  addEventListener('hashchange', () => { const p = bySlug(); if (p && p !== viewing) walk.goTo(p, !open); });
  const step = (by) => { if (!viewing) return; walk.goTo(pieces[(pieces.indexOf(viewing) + by + pieces.length) % pieces.length]); walk.moved = true; };
  $('prev').addEventListener('click', () => step(1));                         // the ring runs anticlockwise, so the next film in the list is on your left
  $('next').addEventListener('click', () => step(-1));
  addEventListener('keydown', (e) => { if (!open || e.metaKey || e.ctrlKey || e.altKey) return; if (e.key === '[' || e.key === ',') step(1); if (e.key === ']' || e.key === '.') step(-1); });
  $('sound').addEventListener('click', () => { sound = !sound; listener.setMasterVolume(sound ? 1 : 0); $('sound').textContent = sound ? 'SOUND ON' : 'SOUND OFF'; });
  document.addEventListener('visibilitychange', () => { if (document.hidden) for (const p of pieces) p.wake(false); });

  const clock = new THREE.Clock();
  let time = 0;
  renderer.setAnimationLoop(() => {
    const dt = Math.min(0.05, clock.getDelta());
    time += dt;
    if (open) walk.update(dt);
    if (walk.moved) $('hint').classList.remove('show');
    let near = null;
    for (const p of pieces) {
      p.update(dt, time, camera.position);
      if (p.distance < WATCH && (!near || p.distance < near.distance)) near = p;
      if (!document.hidden) p.wake(p.distance < AWAKE);        // silent until the doors open: the sound waits for the visitor
    }
    if (near !== viewing) {                                                    // the address follows the film you are watching
      viewing = near;
      try { history.replaceState(null, '', near ? `#${near.slug}` : location.pathname + location.search); } catch (_) {}
      if (near) { const i = pieces.indexOf(near), n = pieces.length; $('prev').setAttribute('aria-label', `Film to the left: ${pieces[(i + 1) % n].entry.title}`); $('next').setAttribute('aria-label', `Film to the right: ${pieces[(i - 1 + n) % n].entry.title}`); }
      document.title = near ? `${near.entry.title} · Museum · FastFrames Art Machine` : 'Museum · FastFrames Art Machine';
    }
    $('prev').hidden = $('next').hidden = !(open && viewing);
    renderer.render(scene, camera);
  });
  window.__museum = { pieces, walk, camera, listener, enter };
}
boot();
