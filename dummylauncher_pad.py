"""
dummylauncher_pad - Using the page with a controller, such as in Steam's Game Mode. Part of the page in dummylauncher_ui.

The focus moves to the nearest button in the direction you press. A game counts as one stop: A plays it, X opens its menu.
"""

PAD_JS = r"""
// ---- controller ----
const PAD = { held: {}, next: 0, last: null, game: false, sure: 0 };
const PAD_KEYS = { 0: 'a', 1: 'b', 2: 'x', 3: 'y', 4: 'lb', 5: 'rb', 12: 'up', 13: 'down', 14: 'left', 15: 'right' };
const PAD_MOVES = { up: [0, -1], down: [0, 1], left: [-1, 0], right: [1, 0] };

const padMenu = () => document.querySelector('.menu[open]');
function padStops() {
  const area = padMenu()?.querySelector('div') || document.querySelector('dialog[open]') || document;
  const stops = [...area.querySelectorAll('button, input, select, summary, textarea')].filter(el => !el.disabled && !el.closest('[hidden]') && el.getClientRects().length);
  if (area !== document) return stops;
  return stops.filter(el => { const card = el.closest('.game'); return !card || el === card.querySelector('.btn'); });
}
const padBox = el => (el.closest('.menu div, dialog') ? el : el.closest('.game') || el).getBoundingClientRect();

function padFocus(el) {
  if (!el) return;
  el.focus({ preventScroll: true });
  (el.closest('.game') || el).scrollIntoView({ block: 'nearest', behavior: 'instant' });
  PAD.last = padBox(el);
}

function padMove(dx, dy) {
  const stops = padStops(), now = stops.includes(document.activeElement) ? document.activeElement : null;
  if (!now) {  // nothing yet, or the page was redrawn: stay close to where it was
    const from = PAD.last;
    const far = el => { const b = padBox(el); return Math.hypot(b.left - from.left, b.top - from.top); };
    if (!from) return padFirst();
    return padFocus(stops.reduce((best, el) => !best || far(el) < far(best) ? el : best, null));
  }
  const a = padBox(now);
  const column = el => innerWidth > 760 && el.closest('aside, main');  // the sidebar and the page scroll on their own
  let best = null, least = Infinity;
  for (const el of stops) {
    if (el === now) continue;
    const b = padBox(el);
    const ahead = dx > 0 ? b.left - a.right : dx < 0 ? a.left - b.right : dy > 0 ? b.top - a.bottom : a.top - b.bottom;
    if (ahead < -4) continue;
    // How far it is to the side: nothing if the two overlap
    const aside = dx ? Math.max(b.top - a.bottom, a.top - b.bottom, 0) : Math.max(b.left - a.right, a.left - b.right, 0);
    const off = dx ? Math.abs(b.top - a.top) : Math.abs(b.left - a.left);
    if (dx ? aside > 0 : column(el) !== column(now)) continue;  // left and right stay in the row, up and down in the column
    const cost = Math.max(ahead, 0) + aside * 3 + off * 0.1;
    if (cost < least) { least = cost; best = el; }
  }
  if (best) padFocus(best);
  else if (dy) (document.querySelector('dialog[open]') || document.scrollingElement).scrollBy(0, dy * 120);
}

function padFirst() {  // where to start on a page: its first game, or the first thing below the page's name
  const stops = padStops();
  padFocus(stops.find(el => el.closest('.game')) || stops.find(el => el.closest('main > section')) || stops[0]);
}

function padPress(key) {
  const el = document.activeElement, dialog = document.querySelector('dialog[open]'), menu = padMenu();
  if (S.view === 'stores') { if (key === 'b') run(async () => { await show('library'); padFirst(); }); return; }  // the store's website has the rest of the window
  if (PAD_MOVES[key]) return padMove(...PAD_MOVES[key]);
  if (key === 'a') {
    if (!padStops().includes(el)) return padMove(0, 0);
    if (el.tagName === 'SELECT') {  // its list can't be opened from here, so A goes to the next choice
      el.selectedIndex = (el.selectedIndex + 1) % el.options.length;
      for (const type of ['input', 'change']) el.dispatchEvent(new Event(type, { bubbles: true }));
    } else el.click();
    if (el.tagName === 'SUMMARY' && el.closest('.menu')?.open) padFocus(padStops()[0]);
  } else if (key === 'b') {
    if (menu) { menu.open = false; const card = menu.closest('.game'); padFocus(card ? card.querySelector('.btn') : menu.querySelector('summary')); }
    else if (dialog) dialog.close();
    else if (S.view !== 'library') run(async () => { await show('library'); padFirst(); });
    else padFocus(document.querySelector('nav [aria-current]'));
  } else if (key === 'x' && !dialog) {
    const more = el.closest('.game')?.querySelector('.menu');
    if (more) { more.open = !more.open; padFocus(more.open ? padStops()[0] : more.closest('.game').querySelector('.btn')); }
  } else if (key === 'y' && !dialog && !menu) {
    run(async () => { if (S.view !== 'library') await show('library'); padFocus($('search')); });
  } else if ((key === 'lb' || key === 'rb') && !dialog && !menu) {
    const views = ['library', ...SETUP, 'settings'], at = views.indexOf(S.view) + (key === 'rb' ? 1 : -1);
    PAD.last = null;
    run(async () => { await show(views[(at + views.length) % views.length]); padFirst(); });
  }
}

function padTick(now) {
  const pads = [...navigator.getGamepads()].filter(p => p?.connected);
  if (pads.length) requestAnimationFrame(padTick); else { PAD.on = false; return; }
  const held = {};
  let scroll = 0;
  for (const p of pads) {
    for (const [i, key] of Object.entries(PAD_KEYS)) if (p.buttons[i]?.pressed) held[key] = true;
    const [x = 0, y = 0] = p.axes;
    if (Math.max(Math.abs(x), Math.abs(y)) > 0.6) held[Math.abs(x) > Math.abs(y) ? (x > 0 ? 'right' : 'left') : (y > 0 ? 'down' : 'up')] = true;
    if (Math.abs(p.axes[3] || 0) > 0.2) scroll = p.axes[3];
  }
  const before = PAD.held;
  PAD.held = held;
  // In Game Mode this page may never hear that a game is in front of it, so presses are ignored while one runs.
  if (S.stopped || PAD.game || !(document.hasFocus() || S.view === 'stores')) return;
  const fresh = Object.keys(held).filter(k => !before[k]);
  if (fresh.length || scroll) document.body.classList.add('pad');
  if (scroll) (document.querySelector('dialog[open] .list, dialog[open] #files, dialog[open]') || document.scrollingElement).scrollBy(0, scroll * 18);
  for (const key of fresh) padPress(key);
  const move = Object.keys(held).find(k => PAD_MOVES[k]);
  if (!move) return;
  if (fresh.includes(move)) PAD.next = now + 400;
  else if (now >= PAD.next) { PAD.next = now + 110; padPress(move); }
}
const padStart = () => { if (!PAD.on) { PAD.on = true; requestAnimationFrame(padTick); } };
addEventListener('gamepadconnected', padStart);
if ([...navigator.getGamepads()].some(Boolean)) padStart();
document.addEventListener('mousemove', e => { if (e.movementX || e.movementY) document.body.classList.remove('pad'); });
"""

PAD_CSS = """
  .pad-help { display: none; } body.pad .pad-help { display: flex; gap: 16px; position: fixed; right: 16px; bottom: 12px; z-index: 4; padding: 7px 14px; background: var(--raised); border: 1px solid var(--border); border-radius: 6px; font-size: 13px; color: var(--muted); }
  .pad-help b { color: var(--text); } body.pad.browsing .pad-help { display: none; } body.pad :focus { outline: 2px solid var(--focus); outline-offset: 2px; } body.pad main { padding-bottom: 90px; } body.pad #toast { bottom: 62px; }
"""

PAD_HELP = '<div class="pad-help" aria-hidden="true"><span><b>A</b> Choose</span><span><b>B</b> Back</span><span><b>X</b> Game menu</span><span><b>Y</b> Search</span><span><b>LB RB</b> Switch page</span></div>'
