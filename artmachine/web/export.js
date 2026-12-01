// The export without the page: opened by ``art-machine export NAME`` in a headless browser.
// It runs the same ``exportPiece`` as the page's Export button and reports the end, or the error, to the server.
import { events, ensurePrompts, loadBed, exportPiece } from './engine.js';

const name = new URLSearchParams(location.search).get('name');
async function send(path, body) {
  const r = await fetch(`/api/export/${name}/${path}`, { method: 'POST', body });
  const answer = await r.json();
  if (!r.ok) throw new Error(answer.error);
  return answer;
}
try {
  const r = await fetch(`/api/comp/${name}`);
  if (!r.ok) throw new Error(`no composition called ${name}`);
  const comp = ensurePrompts(await r.json());
  comp.name = name;
  const result = await exportPiece(comp, events(comp), await loadBed(comp), send, (text) => { document.body.textContent = text; });
  document.body.textContent = `done: ${result.frames} mask pictures`;
} catch (error) {
  document.body.textContent = `failed: ${error.message}`;
  await fetch(`/api/export/${name}/failed`, { method: 'POST', body: String(error.message || error) });
}
