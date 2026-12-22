"""
dummylauncher_ui - The web page shown by dummylauncher_app.

Colours come from Valve's "Vapor" theme for SteamOS desktop mode (Vapor.colors).
"""

APP_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DummyLauncher</title>
<style>
  :root {
    --bg: rgb(21,28,35); --bg-alt: rgb(26,33,42); --panel: rgb(36,39,44); --raised: rgb(49,54,59); --border: rgb(59,64,69);
    --text: rgb(239,240,241); --muted: rgb(189,195,199);
    --accent: rgb(86,159,204); --accent-hover: rgb(61,174,233); --on-accent: rgb(31,31,38); --focus: rgb(85,161,205); --selected: rgb(52,108,146);
    --ok: rgb(126,166,75); --warn: rgb(199,130,61); --bad: rgb(218,68,83);
    color-scheme: dark; accent-color: var(--accent);
  }
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  body { margin: 0; display: flex; min-height: 100vh; background: var(--bg); color: var(--text); font: 14px/1.45 "Noto Sans", system-ui, sans-serif; }
  button, input, select { font: inherit; color: inherit; }
  :focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }
  h1 { font-size: 24px; margin: 0; } h2 { font-size: 17px; margin: 0 0 12px; } p { margin: 0; }
  .muted { color: var(--muted); } .small { font-size: 13px; }
  code, pre { font-family: "Hack", ui-monospace, monospace; font-size: 12px; }

  aside { width: 256px; flex: none; position: sticky; top: 0; height: 100vh; padding: 20px 12px; background: var(--panel); border-right: 1px solid var(--border); display: flex; flex-direction: column; }
  .brand { font-size: 19px; font-weight: 700; padding: 0 12px 16px; }
  nav { display: grid; gap: 2px; }
  nav button, .plain { width: 100%; text-align: left; border: 0; border-radius: 4px; padding: 9px 12px; background: none; color: var(--muted); cursor: pointer; }
  nav button:hover, .plain:hover { background: var(--raised); color: var(--text); }
  nav button[aria-current] { background: var(--selected); color: var(--text); font-weight: 600; }
  .foot { margin-top: auto; }

  main { flex: 1; min-width: 0; max-width: 1280px; padding: 26px 30px 60px; }
  .head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 14px; margin-bottom: 22px; }
  .head p { color: var(--muted); margin-top: 3px; }
  .bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .panel { background: var(--panel); border: 1px solid var(--border); border-radius: 6px; padding: 20px; margin-bottom: 18px; }
  .btn { display: inline-block; border: 1px solid var(--border); border-radius: 4px; background: var(--raised); padding: 7px 14px; cursor: pointer; white-space: nowrap; }
  .btn:hover { border-color: var(--focus); }
  .btn.primary { background: var(--accent); border-color: var(--accent); color: var(--on-accent); font-weight: 600; }
  .btn.primary:hover { background: var(--accent-hover); border-color: var(--accent-hover); }
  .btn.danger { background: rgb(176,48,62); border-color: rgb(176,48,62); }
  .btn:disabled { opacity: .55; cursor: default; }

  .form { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  .wide { grid-column: 1 / -1; }
  label.field { display: block; font-weight: 600; } .field small { font-weight: 400; color: var(--muted); }
  input:not([type=checkbox]), select { width: 100%; height: 38px; margin-top: 5px; padding: 0 11px; background: var(--bg); border: 1px solid var(--border); border-radius: 4px; font-weight: 400; }
  .bar input, .bar select { margin: 0; }
  .path { display: flex; gap: 8px; margin-top: 5px; } .path input { margin: 0; }
  .check { display: flex; gap: 9px; align-items: center; }
  details.more > summary { cursor: pointer; color: var(--muted); } details.more[open] > summary { margin-bottom: 14px; }

  .games { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 20px 18px; }
  .cover { aspect-ratio: 2/3; border-radius: 6px 6px 0 0; overflow: hidden; background: var(--bg-alt); display: grid; place-items: center; font-size: 34px; font-weight: 700; color: var(--muted); }
  .cover img { width: 100%; height: 100%; object-fit: cover; }
  .game { background: var(--panel); border: 1px solid var(--border); border-radius: 6px; }
  .game:hover { border-color: var(--focus); }
  .game-info { padding: 11px 12px 12px; }
  .name { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .game .bar { margin-top: 10px; flex-wrap: nowrap; } .game .primary { flex: 1; }
  .menu { position: relative; } .menu summary { list-style: none; } .menu summary::-webkit-details-marker { display: none; }
  .menu div { position: absolute; right: 0; bottom: calc(100% + 6px); z-index: 5; width: 200px; padding: 5px; background: var(--raised); border: 1px solid var(--border); border-radius: 6px; box-shadow: 0 8px 24px rgba(0,0,0,.5); }
  .menu .plain { color: var(--text); } .menu .plain:hover { background: var(--selected); }

  .stores { display: grid; grid-template-columns: repeat(auto-fill, minmax(310px, 1fr)); gap: 16px; margin-bottom: 26px; }
  .store { margin: 0; display: flex; flex-direction: column; gap: 10px; } .store .bar { margin-top: auto; padding-top: 4px; }
  .store .btn { padding: 6px 10px; font-size: 13px; } .store .bar { gap: 6px; }
  .store header { display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 16px; font-weight: 600; }
  .tag { font-size: 12px; font-weight: 600; padding: 2px 8px; border-radius: 3px; background: var(--raised); color: var(--muted); white-space: nowrap; }
  .tag.ok { background: rgba(126,166,75,.2); color: rgb(171,205,125); } .tag.warn { background: rgba(199,130,61,.2); color: rgb(232,174,115); }

  .tabs { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 16px; border-bottom: 1px solid var(--border); }
  .tabs button { background: none; border: 0; border-bottom: 3px solid transparent; padding: 9px 16px; color: var(--muted); cursor: pointer; }
  .tabs button:hover { color: var(--text); } .tabs button[aria-pressed=true] { color: var(--text); font-weight: 600; border-color: var(--accent); }
  .row { display: flex; align-items: center; gap: 14px; padding: 9px 12px; border-bottom: 1px solid var(--border); }
  .row:last-child { border: 0; } .row > .grow { flex: 1; min-width: 0; }
  .thumb { display: grid; place-items: center; font-weight: 700; color: var(--muted); width: 40px; height: 54px; flex: none; border-radius: 3px; overflow: hidden; background: var(--bg); } .thumb img { width: 100%; height: 100%; object-fit: cover; }
  .list { padding: 0; } .empty { padding: 44px 20px; text-align: center; } .empty p { max-width: 520px; margin: 0 auto 16px; color: var(--muted); }
  table { width: 100%; border-collapse: collapse; } td { padding: 8px 10px 8px 0; border-bottom: 1px solid var(--border); overflow-wrap: anywhere; }

  dialog { width: min(720px, 94vw); max-height: 86vh; padding: 20px; background: var(--panel); color: var(--text); border: 1px solid var(--border); border-radius: 8px; }
  dialog::backdrop { background: rgba(0,0,0,.6); }
  dialog .bar { margin-top: 16px; justify-content: flex-end; } dialog .places { margin: 0 0 10px; justify-content: flex-start; }
  dialog pre { max-height: 55vh; overflow: auto; padding: 12px; margin: 0; background: var(--bg); white-space: pre-wrap; overflow-wrap: anywhere; }
  #files { height: 42vh; overflow: auto; background: var(--bg); border: 1px solid var(--border); border-radius: 4px; margin-top: 8px; }
  #files .plain { border-radius: 0; color: var(--text); padding: 7px 12px; } #files .exe { color: rgb(171,207,228); }
  #toast { position: fixed; right: 22px; bottom: 22px; max-width: 440px; padding: 12px 16px; background: var(--raised); border: 1px solid var(--border); border-left: 4px solid var(--accent); border-radius: 4px; box-shadow: 0 8px 24px rgba(0,0,0,.5); z-index: 10; }
  #toast.bad { border-left-color: var(--bad); }
  @media (max-width: 760px) {
    body { display: block; } aside { width: auto; height: auto; position: static; } nav { display: flex; flex-wrap: wrap; } nav button { width: auto; }
    .foot { display: flex; margin-top: 10px; } .form { grid-template-columns: 1fr; } main { padding: 20px 16px 60px; }
  }
</style>
</head>
<body>
<aside>
  <div class="brand">DummyLauncher</div>
  <nav>
    <button data-view="library" aria-current="page">Library</button>
    <button data-view="install">Install Games</button>
    <button data-view="stores">Stores</button>
    <button data-view="add">Add a Game</button>
    <button data-view="matcher">Game Matching</button>
    <button data-view="settings">Settings</button>
  </nav>
  <div class="foot">
    <button class="plain" data-act="addAppToSteam">Add DummyLauncher to Steam</button>
    <button class="plain" data-act="quit">Quit DummyLauncher</button>
  </div>
</aside>
<main>
  <section id="view-library">
    <div class="head">
      <div><h1>Library</h1><p id="library-count"></p></div>
      <div class="bar">
        <button class="btn" data-act="importHeroic">Import from Heroic</button>
        <button class="btn" data-act="getAllArt">Get missing art</button>
        <button class="btn primary" data-view="install">Install a game</button>
      </div>
    </div>
    <div id="games"></div>
  </section>

  <section id="view-install" hidden>
    <div class="head">
      <div><h1>Install Games</h1><p>Installed games are added to your library and to Steam.</p></div>
    </div>
    <div class="tabs" id="install-tabs"></div>
    <div class="bar" id="owned-tools" style="margin-bottom:12px">
      <input id="owned-search" type="search" placeholder="Search your games" aria-label="Search your games" style="flex:1; min-width:180px">
      <span class="muted small" id="owned-count"></span>
      <button class="btn" data-act="refreshOwned">Refresh list</button>
    </div>
    <div class="panel list" id="owned"></div>
    <details class="more panel" id="by-id">
      <summary>Install by ID</summary>
      <div class="form">
        <label class="field">Game ID <small id="id-help"></small><input id="inst-id"></label>
        <label class="field">Game title <small>(optional, helps find the right fixes)</small><input id="inst-title"></label>
        <div class="wide"><button class="btn primary" data-act="installById">Install</button></div>
      </div>
    </details>
  </section>

  <section id="view-stores" hidden>
    <div class="head"><div><h1>Stores</h1><p>Sign in to stores, and set up the ones that need their own Windows app.</p></div></div>
    <div id="stores"></div>
  </section>

  <section id="view-add" hidden>
    <div class="head"><div><h1>Add a Game</h1><p>For Windows games already on this computer. Known fixes are found from the title.</p></div></div>
    <div class="panel form">
      <label class="field">Game title<input id="add-title" placeholder="Borderlands 2"></label>
      <label class="field">Where it's from<select id="add-store"></select></label>
      <div class="wide">
        <label class="field" for="add-target">Game file or folder <small>(the game's .exe, or the folder it's installed in)</small></label>
        <div class="path"><input id="add-target"><button class="btn" data-act="browse" data-for="add-target" data-pick="both">Browse…</button></div>
      </div>
      <details class="more wide">
        <summary>Advanced options</summary>
        <div class="form">
          <label class="field">Steam AppID or fix ID <small>(blank = find it)</small><input id="add-game-id" placeholder="400 or umu-starcitizen"></label>
          <label class="field">Store's own game ID <small>(optional)</small><input id="add-store-id"></label>
          <label class="field">Proton version<select id="add-proton"></select></label>
          <div>
            <label class="check"><input type="checkbox" id="add-art" checked> Get cover art</label>
            <label class="check" style="margin-top:10px"><input type="checkbox" id="add-init"> Set up Windows files now instead of at first launch</label>
          </div>
        </div>
      </details>
      <div class="wide"><button class="btn primary" data-act="addGame">Add to library</button></div>
    </div>
  </section>

  <section id="view-matcher" hidden>
    <div class="head"><div><h1>Game Matching</h1><p>Fixes are chosen by matching a game's title to Steam. If a game gets the wrong match, choose the right one here, then add the game again.</p></div></div>
    <div class="bar" style="margin-bottom:16px">
      <input id="match-title" type="search" placeholder="Game title" aria-label="Game title" style="flex:2; min-width:200px">
      <select id="match-store" aria-label="Store" style="flex:1; min-width:150px"></select>
      <button class="btn primary" data-act="match">Search</button>
    </div>
    <div id="matches"></div>
  </section>

  <section id="view-settings" hidden>
    <div class="head"><h1>Settings</h1></div>
    <div class="panel form">
      <div>
        <label class="field" for="cfg-install">Install games in</label>
        <div class="path"><input id="cfg-install"><button class="btn" data-act="browse" data-for="cfg-install" data-pick="folder">Browse…</button></div>
      </div>
      <div>
        <label class="field" for="cfg-steam">Steam folder</label>
        <div class="path"><input id="cfg-steam"><button class="btn" data-act="browse" data-for="cfg-steam" data-pick="folder">Browse…</button></div>
      </div>
      <label class="field">Proton version<select id="cfg-proton"></select></label>
      <label class="field">SteamGridDB key <small>(optional; art works without it)</small><input id="cfg-sgdb" type="password" autocomplete="off"></label>
      <div class="wide"><button class="btn primary" data-act="saveSettings">Save</button></div>
    </div>
    <div class="panel"><h2>Tools</h2><table id="tools"></table></div>
    <div class="panel"><h2>Proton versions found</h2><table id="protons"></table></div>
    <div class="panel"><h2>Game fixes list</h2>
      <div class="bar"><span class="muted" id="db-status" style="flex:1"></span><button class="btn" data-act="updateDb">Update</button></div>
    </div>
  </section>
</main>

<dialog id="log-dialog">
  <h2 id="log-title"></h2><pre id="log-text"></pre>
  <form method="dialog" class="bar"><button class="btn">Close</button></form>
</dialog>
<dialog id="remove-dialog">
  <h2 id="remove-title"></h2>
  <p>The game's files and saves stay on your computer. If it's in Steam, remove that shortcut in Steam.</p>
  <form method="dialog" class="bar"><button class="btn">Cancel</button><button class="btn danger" value="yes">Remove</button></form>
</dialog>
<dialog id="file-dialog">
  <h2 id="file-title"></h2>
  <div class="bar places" id="places"></div>
  <code id="file-path"></code>
  <div id="files"></div>
  <div class="bar">
    <label class="check" style="margin-right:auto"><input type="checkbox" id="file-hidden"> Show hidden folders</label>
    <button class="btn" data-act="closeFiles">Cancel</button>
    <button class="btn primary" id="use-folder" data-act="useFolder">Use this folder</button>
  </div>
</dialog>
<div id="toast" role="status" hidden></div>

<script>
const TOKEN = '__TOKEN__';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const S = { games: [], stores: [], protons: [], doctor: {}, config: {}, owned: {}, tab: 'egs', view: 'library', stopped: false };
const ID_HELP = { egs: '(Epic\'s app name)', gog: '(the number on gogdb.org)', amazon: '(Amazon\'s product ID)', itchio: '(user/game:channel)' };
const TOOL_USE = { 'umu-run': 'Runs games with their fixes', legendary: 'Epic Games', gogdl: 'GOG', lgogdownloader: 'GOG (alternative)', nile: 'Amazon Games', butler: 'itch.io' };

function toast(message, bad = false) {
  const el = $('toast');
  el.textContent = message; el.classList.toggle('bad', bad); el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { el.hidden = true; }, bad ? 8000 : 4500);
}

async function api(url, body) {
  const res = await fetch(url, {
    method: body ? 'POST' : 'GET', body: body && JSON.stringify(body),
    headers: { 'Content-Type': 'application/json', 'X-DummyLauncher-Token': TOKEN },
  });
  if (res.status === 403) {  // DummyLauncher was restarted; pick up the new session
    location.reload();
    throw new Error('Reconnecting…');
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status}).`);
  return data;
}

function show(view) {
  S.view = view;
  document.querySelectorAll('main > section').forEach(s => { s.hidden = s.id !== 'view-' + view; });
  document.querySelectorAll('nav button').forEach(b => {
    if (b.dataset.view === view) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
  });
  scrollTo(0, 0);
  if (view === 'install') loadOwned();
}

const store = id => S.stores.find(s => s.id === id);
const img = (url, name) => url ? `<img src="${esc(url)}" alt="" data-alt="${esc(name)}" loading="lazy">` : esc(name);

function renderGames() {
  const n = S.games.length;
  $('library-count').textContent = n ? `${n} game${n === 1 ? '' : 's'}` : '';
  $('games').className = n ? 'games' : 'panel empty';
  $('games').innerHTML = n ? S.games.map(g => `<article class="game">
    <div class="cover">${img(g.art.cover || g.art.header, g.title.split(/\s+/).slice(0, 2).map(w => w[0]).join('').toUpperCase())}</div>
    <div class="game-info">
      <div class="name" title="${esc(g.title)}">${esc(g.title)}</div>
      <div class="muted small">${esc(store(g.store)?.short || 'Added by you')}${g.umu_id ? '' : ' · No match'}</div>
      <div class="bar">
        <button class="btn primary" data-act="play" data-key="${esc(g.key)}">Play</button>
        <details class="menu"><summary class="btn" aria-label="More options for ${esc(g.title)}">⋯</summary><div>
          <button class="plain" data-act="getArt" data-key="${esc(g.key)}">Update art</button>
          <button class="plain" data-act="log" data-key="${esc(g.key)}">View log</button>
          ${g.umu_id ? `<button class="plain" data-act="fixFile" data-key="${esc(g.key)}">Create custom fix file</button>` : ''}
          <button class="plain" data-act="remove" data-key="${esc(g.key)}">Remove from library</button>
        </div></details>
      </div>
    </div></article>`).join('')
    : `<h2>No games yet</h2><p>Install a game from a store you use, add one that's already on this computer, or import your games from Heroic.</p>
       <button class="btn primary" data-view="install">Install a game</button> <button class="btn" data-view="add">Add a game</button>`;
}

function storeCard(s) {
  const act = (name, label, extra = '') => `<button class="btn ${extra}" data-act="${name}" data-id="${esc(s.id)}">${label}</button>`;
  const client = s.client_ready ? act('runClient', 'Open client', 'primary')
    : (s.client_exe ? act('runClient', 'Run installer', 'primary') : '') + act('download', 'Download', s.client_exe ? '' : 'primary') + act('chooseClient', 'Choose installer');
  let tag = '', buttons = '', extra = '';
  if (s.kind === 'cli') {
    if (!s.cli_installed) tag = `<span class="tag warn">Needs ${esc(s.tools)}</span>`;
    else {
      tag = s.authenticated ? '<span class="tag ok">Signed in</span>' : '<span class="tag">Not signed in</span>';
      buttons = s.authenticated ? act('seeGames', 'See games', 'primary') + act('login', 'Sign in again') : act('login', 'Sign in', 'primary');
    }
    if (s.supports_client) extra = `<details class="more small"${s.client_exe ? ' open' : ''}><summary>Use the Windows app instead</summary><div class="bar">${client}</div></details>`;
  } else if (s.supports_client) {
    tag = s.client_ready ? '<span class="tag ok">Installed</span>' : s.client_exe ? '<span class="tag warn">Installer chosen</span>' : '<span class="tag">Not installed</span>';
    buttons = client;
  }
  return `<div class="panel store"><header>${esc(s.name)}${tag}</header><p class="muted">${esc(s.notes)}</p>
    <div class="bar">${buttons}${act('website', 'Website')}</div>${extra}</div>`;
}

function renderStores() {
  const group = (title, list) => `<h2>${title}</h2><div class="stores">${list.map(storeCard).join('')}</div>`;
  $('stores').innerHTML =
    group('Install games right here', S.stores.filter(s => s.kind === 'cli')) +
    group('Use their own app', S.stores.filter(s => s.kind !== 'cli' && s.supports_client)) +
    group('Download from their website', S.stores.filter(s => s.kind !== 'cli' && !s.supports_client));
}

function renderTabs() {
  $('install-tabs').innerHTML = S.stores.filter(s => s.kind === 'cli').map(s =>
    `<button data-act="tab" data-id="${esc(s.id)}" aria-pressed="${s.id === S.tab}">${esc(s.short)}</button>`).join('');
  $('id-help').textContent = ID_HELP[S.tab] || '';
}

async function loadOwned(refresh = false) {
  const tab = S.tab, s = store(tab);
  if (!s) return;
  const ready = s.cli_installed && s.authenticated && tab !== 'itchio';
  $('owned-tools').hidden = !ready;
  if (!ready) {
    const button = (act, label) => `<button class="btn primary" data-act="${act}" data-id="${esc(tab)}">${label}</button>`;
    $('owned').innerHTML = `<div class="empty">${
      !s.cli_installed ? `<h2>${esc(s.name)} needs another tool</h2><p>Install <b>${esc(s.tools)}</b> on this computer, then come back.</p>`
      : !s.authenticated ? `<h2>Sign in to ${esc(s.name)}</h2><p>Your games will be listed here.</p>${button('login', 'Sign in')}`
      : '<h2>itch.io games can\'t be listed</h2><p>Use Install by ID below, with the user/game:channel name from the game\'s page.</p>'}</div>`;
    if (tab === 'itchio' && s.cli_installed && s.authenticated) $('by-id').open = true;
    return;
  }
  if (!S.owned[tab] || refresh) {
    $('owned-count').textContent = '';
    $('owned').innerHTML = '<div class="empty"><h2>Getting your games…</h2><p>This can take a few minutes the first time.</p></div>';
  }
  try {
    S.owned[tab] = (await api('/api/owned', { store: tab, refresh })).games;
    if (S.tab === tab) renderOwned();
  } catch (e) {
    if (S.tab !== tab) return;
    $('owned').innerHTML = `<div class="empty"><h2>Couldn't list your games</h2><p>${esc(e.message)}</p>
      <button class="btn primary" data-act="refreshOwned">Try again</button> <button class="btn" data-act="login" data-id="${esc(tab)}">Sign in again</button></div>`;
  }
}

function renderOwned() {
  const all = S.owned[S.tab] || [], words = $('owned-search').value.trim().toLowerCase();
  const games = all.filter(g => g.title.toLowerCase().includes(words));
  $('owned-count').textContent = words ? `${games.length} of ${all.length}` : `${all.length} game${all.length === 1 ? '' : 's'}`;
  $('owned').innerHTML = games.map(g => `<div class="row"><div class="thumb">${img(g.image, g.title[0])}</div>
    <div class="grow name" title="${esc(g.title)}">${esc(g.title)}</div>
    ${g.installed ? '<span class="tag ok">In library</span>' : `<button class="btn primary" data-act="install" data-id="${esc(g.id)}" data-title="${esc(g.title)}" aria-label="Install ${esc(g.title)}">Install</button>`}
  </div>`).join('') || `<div class="empty"><p>${words ? 'No games match your search.' : 'This account has no Windows games. If you just bought one, refresh the list.'}</p></div>`;
}

function renderForms() {
  const stores = S.stores.map(s => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
  const protons = '<option value="">Newest GE-Proton (recommended)</option>' + S.protons.map(p => `<option value="${esc(p.path)}">${esc(p.name)}</option>`).join('');
  for (const [id, html] of [['add-store', '<option value="custom">Somewhere else</option>' + stores], ['match-store', '<option value="none">Any store</option>' + stores], ['add-proton', protons], ['cfg-proton', protons]]) {
    const old = $(id).value;
    $(id).innerHTML = html;
    if (old) $(id).value = old;
  }
  $('cfg-proton').value = S.config.default_proton || '';
  $('cfg-steam').value = S.config.steam_path || S.doctor.steam_path || '';
  $('cfg-install').value = S.config.install_root || '';
  $('cfg-sgdb').value = S.config.steamgriddb_api_key || '';
  $('tools').innerHTML = Object.entries(S.doctor.binaries || {}).map(([name, path]) =>
    `<tr><td><b>${esc(name)}</b></td><td class="muted">${esc(TOOL_USE[name] || '')}</td><td>${path ? `<span class="tag ok" title="${esc(path)}">Found</span>` : '<span class="tag">Not found</span>'}</td></tr>`).join('');
  $('protons').innerHTML = S.protons.map(p => `<tr><td><b>${esc(p.name)}</b></td><td class="muted">${esc(p.path)}</td></tr>`).join('')
    || '<tr><td class="muted">None yet. Install GE-Proton with ProtonUp-Qt, or Proton in Steam.</td></tr>';
  $('db-status').textContent = S.doctor.umu_db_present ? 'Downloaded. Update it if a new game isn\'t matched.' : 'Not downloaded yet.';
}

async function loadGames() { S.games = (await api('/api/games')).games; renderGames(); }
async function loadStores() { S.stores = (await api('/api/storefronts')).storefronts; renderStores(); renderTabs(); }
async function loadSetup() {
  const [status, config] = await Promise.all([api('/api/status'), api('/api/config')]);
  Object.assign(S, { protons: status.protons, doctor: status.doctor, config });
  renderForms();
}

// File picker. Resolves to a path, or null if cancelled.
let picker = null;
function pickFile(title, pick, start) {
  $('file-title').textContent = title;
  $('use-folder').hidden = pick === 'file';
  $('file-dialog').showModal();
  return new Promise(resolve => { picker = { pick, resolve, path: '' }; openFolder(start || ''); });
}
async function openFolder(path) {
  try {
    const r = await api('/api/browse', { path, hidden: $('file-hidden').checked });
    if (!picker) return;
    picker.path = r.path;
    const join = name => (r.path === '/' ? '' : r.path) + '/' + name;
    $('file-path').textContent = r.path;
    $('places').innerHTML = r.places.map(p => `<button class="btn" data-act="folder" data-path="${esc(p.path)}">${esc(p.name)}</button>`).join('');
    $('files').innerHTML = (r.path === '/' ? '' : `<button class="plain" data-act="folder" data-path="${esc(r.parent)}">↑ Up one folder</button>`)
      + r.folders.map(n => `<button class="plain" data-act="folder" data-path="${esc(join(n))}">${esc(n)}/</button>`).join('')
      + (picker.pick === 'folder' ? '' : r.files.map(n => `<button class="plain exe" data-act="file" data-path="${esc(join(n))}">${esc(n)}</button>`).join(''));
    $('files').scrollTop = 0;
  } catch (e) { toast(e.message, true); if (picker && !picker.path && path) openFolder(''); }
}
function finishPick(path) { const p = picker; picker = null; $('file-dialog').close(); p?.resolve(path); }
$('file-dialog').addEventListener('close', () => { if (picker) finishPick(null); });
$('file-hidden').addEventListener('change', () => openFolder(picker.path));

async function getArt(key) {
  const r = await api('/api/art/fetch', { key });
  await loadGames();
  return { problem: r.problem, message: `Found ${Object.keys(r.art).length} of 5 images.${r.problem ? ' ' + r.problem : ''}` };
}
async function install(app_id, title) { toast((await api('/api/games/install', { store: S.tab, app_id, title })).message); }

const ACTIONS = {
  play: async d => toast((await api('/api/games/launch', { key: d.key })).message),
  getArt: async d => { toast('Looking for art…'); const r = await getArt(d.key); toast(r.message, !!r.problem); },
  getAllArt: async () => {
    toast('Looking for art…');
    for (const g of S.games.filter(g => ['cover', 'header', 'hero', 'logo'].some(k => !g.art[k]))) {
      const r = await getArt(g.key);
      if (r.problem) return toast(r.message, true);  // such as a wrong key, so don't repeat it for every game
    }
    toast('Finished looking for art.');
  },
  log: async d => {
    const r = await api('/api/games/log', { key: d.key });
    $('log-title').textContent = `Last run of ${S.games.find(g => g.key === d.key)?.title}`;
    $('log-text').textContent = r.log || 'This game hasn\'t been run yet.';
    $('log-dialog').showModal();
  },
  fixFile: async d => toast(`Your fix file is ready to edit: ${(await api('/api/games/init-fix', { key: d.key })).path}`),
  remove: d => {
    const box = $('remove-dialog');
    $('remove-title').textContent = `Remove ${S.games.find(g => g.key === d.key)?.title}?`;
    box.returnValue = '';
    box.onclose = () => { if (box.returnValue === 'yes') run(async () => { await api('/api/games/delete', { key: d.key }); await loadGames(); toast('Removed.'); }); };
    box.showModal();
  },
  importHeroic: async () => {
    toast('Looking for Heroic games…');
    const n = (await api('/api/games/scan-heroic', {})).imported;
    await loadGames();
    toast(n ? `Imported ${n} game${n === 1 ? '' : 's'} from Heroic.` : 'No new Heroic games found.');
  },
  addAppToSteam: async () => toast((await api('/api/steam/add-app', {})).message),
  quit: async () => {
    await api('/api/quit', {});
    S.stopped = true;
    document.body.innerHTML = '<main><h1>DummyLauncher has stopped</h1><p class="muted">Running games keep running. You can close this tab.</p></main>';
  },
  tab: d => { S.tab = d.id; $('owned-search').value = ''; renderTabs(); return loadOwned(); },
  seeGames: d => { S.tab = d.id; $('owned-search').value = ''; renderTabs(); show('install'); },
  refreshOwned: () => loadOwned(true),
  install: d => install(d.id, d.title),
  installById: () => {
    if (!$('inst-id').value.trim()) throw new Error('Enter the game\'s ID.');
    return install($('inst-id').value.trim(), $('inst-title').value.trim());
  },
  login: async d => toast((await api('/api/storefronts/login', { id: d.id })).message),
  website: async d => toast((await api('/api/storefronts/open-url', { id: d.id, which: 'store' })).message),
  download: async d => toast((await api('/api/storefronts/open-url', { id: d.id, which: 'download' })).message),
  runClient: async d => toast((await api('/api/storefronts/launch-client', { id: d.id })).message),
  chooseClient: async d => {
    const exe_path = await pickFile(`Choose the ${store(d.id).name} installer`, 'file', '~/Downloads');
    if (!exe_path) return;
    toast((await api('/api/storefronts/set-client', { id: d.id, exe_path })).message);
    await loadStores();
  },
  browse: async d => {
    const path = await pickFile(d.pick === 'folder' ? 'Choose a folder' : 'Choose the game\'s .exe or folder', d.pick, $(d.for).value.trim() || S.config.install_root);
    if (path) $(d.for).value = path;
  },
  folder: d => openFolder(d.path),
  file: d => finishPick(d.path),
  useFolder: () => finishPick(picker.path),
  closeFiles: () => finishPick(null),
  addGame: async () => {
    const value = id => $(id).value.trim();
    if (!value('add-title') || !value('add-target')) throw new Error('Enter the game\'s title and choose its file or folder.');
    const { game } = await api('/api/games/hook', {
      title: value('add-title'), store: value('add-store'), target: value('add-target'), store_id: value('add-store-id') || null,
      game_id: value('add-game-id') || null, proton: value('add-proton') || null, pull_art: $('add-art').checked, init_prefix: $('add-init').checked,
    });
    for (const id of ['add-title', 'add-target', 'add-store-id', 'add-game-id']) $(id).value = '';
    await loadGames();
    show('library');
    toast(game.umu_id ? `Added ${game.title}.` : `Added ${game.title}. It wasn't matched to a Steam game, so only general fixes are used.`);
  },
  match: async () => {
    const title = $('match-title').value.trim(), from = $('match-store').value;
    if (!title) return;
    $('matches').innerHTML = '<p class="muted">Searching…</p>';
    let found;
    try { found = (await api('/api/match', { title, store: from })).candidates; } catch (e) { $('matches').innerHTML = ''; throw e; }
    const list = items => `<div class="panel list">${items.map(c => `<div class="row"><div class="thumb">${img(c.cover_url, c.name[0])}</div>
      <div class="grow"><div class="name">${esc(c.name)}</div><div class="muted small">${c.steam_appid ? `Steam AppID ${esc(c.steam_appid)}` : esc(c.umu_id)} · ${Math.round(c.score * 100)}% match</div></div>
      <button class="btn" data-act="useMatch" data-store="${esc(from)}" data-title="${esc(title)}" data-id="${esc(c.umu_id)}">Always use this</button></div>`).join('')}</div>`;
    const good = found.filter(c => c.strong), weak = found.filter(c => !c.strong);
    $('matches').innerHTML = (good.length ? `<h2>Good matches</h2>${list(good)}` : `<div class="panel"><b>No good match for “${esc(title)}”.</b> <span class="muted">Unless you choose one, only general fixes are used.</span></div>`)
      + (weak.length ? `<h2>Probably a different game</h2><p class="muted" style="margin:-6px 0 12px">DummyLauncher won't use these unless you choose one.</p>${list(weak)}` : '');
  },
  useMatch: async d => toast((await api('/api/override', { store: d.store, title: d.title, game_id: d.id })).message),
  updateDb: async () => { toast('Updating…'); const r = await api('/api/umu-db/update', {}); await loadSetup(); toast(`Updated. ${r.entries} entries.`); },
  saveSettings: async () => {
    await api('/api/config', {
      steam_path: $('cfg-steam').value.trim(), install_root: $('cfg-install').value.trim(),
      default_proton: $('cfg-proton').value || null, steamgriddb_api_key: $('cfg-sgdb').value.trim(),
    });
    await loadSetup();
    toast('Settings saved.');
  },
};

async function run(action, button) {
  if (button) button.disabled = true;  // no double clicks while it works
  try { await action(); } catch (e) { toast(e.message, true); } finally { if (button) button.disabled = false; }
}
document.addEventListener('click', e => {
  const button = e.target.closest('button'), menu = e.target.closest('.menu');
  document.querySelectorAll('.menu[open]').forEach(m => { if (m !== menu || button) m.open = false; });
  if (button?.dataset.view) show(button.dataset.view);
  else if (button?.dataset.act) run(() => ACTIONS[button.dataset.act](button.dataset), button);
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') document.querySelectorAll('.menu[open]').forEach(m => { m.open = false; m.querySelector('summary').focus(); });
});
document.addEventListener('error', e => { if (e.target.tagName === 'IMG') e.target.replaceWith(e.target.dataset.alt || ''); }, true);
$('owned-search').addEventListener('input', renderOwned);
$('match-title').addEventListener('keydown', e => { if (e.key === 'Enter') run(ACTIONS.match); });

// Report games and clients that stop with an error after they were launched.
let lastExit = null;
async function pollExits() {
  if (S.stopped) return;
  try {
    const r = await api('/api/exits');
    if (lastExit !== null) for (const e of r.exits) if (e.id > lastExit && e.code) toast(`${e.name} stopped with an error (code ${e.code}). ${e.hint}`, true);
    lastExit = r.last_id;
  } catch (e) { /* restarting or stopped */ }
}
// Pick up sign-ins and installs that finished in a terminal window.
addEventListener('focus', async () => {
  if (S.stopped) return;
  try { await Promise.all([loadGames(), loadStores()]); if (S.view === 'install') await loadOwned(); } catch (e) { /* the next action will show it */ }
});

run(async () => { await loadStores(); await Promise.all([loadGames(), loadSetup()]); });
pollExits();
setInterval(pollExits, 4000);
</script>
</body>
</html>
"""
