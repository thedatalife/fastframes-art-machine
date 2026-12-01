// Writes artmachine/tables.json from the page engine, so the Python checker and the page agree.
//   node tools/make_tables.mjs > artmachine/tables.json      (run again after changing a table in engine.js)
import * as e from '../artmachine/web/engine.js';
const pick = ['W','H','DRUMS','VOICES','NOTES','SHAPES','GESTURES','RANGES','GESTURE_DEFAULTS','THEMES','KITS','ARRANGE','WORLDS'];
const out = Object.fromEntries(pick.map((k) => [k, e[k]]));
out.LEVELS = e.levels({});
console.log(JSON.stringify(out, null, 1));
