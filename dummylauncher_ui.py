"""
dummylauncher_ui - The web page shown by dummylauncher_app.

Colours come from Valve's "Vapor" theme for SteamOS desktop mode (Vapor.colors), with the crash logo's gold where
Vapor is blue.
"""

from dummylauncher_pad import PAD_CSS, PAD_HELP, PAD_JS

APP_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DummyLauncher</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 256 256' width='256' height='256'%3E%3Crect width='256' height='256' rx='52' fill='%23111214'/%3E%3Ccircle cx='128' cy='128' r='102' fill='%23f2c21b'/%3E%3Cpath d='M128 128V36A92 92 0 0 0 36 128ZM128 128V220A92 92 0 0 0 220 128Z' fill='%23111214'/%3E%3C/svg%3E">
<style>
  :root {
    --bg: rgb(21,28,35); --bg-alt: rgb(26,33,42); --panel: rgb(36,39,44); --raised: rgb(49,54,59); --border: rgb(59,64,69);
    --text: rgb(239,240,241); --muted: rgb(189,195,199);
    --faint: rgb(152,161,169); --accent: rgb(242,194,27); --accent-hover: rgb(255,210,58); --on-accent: rgb(31,31,38); --focus: rgb(242,194,27); --selected: rgba(242,194,27,.15);
    --ok: rgb(143,187,87); --warn: rgb(217,149,79); --bad: rgb(236,95,108);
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

  aside { width: 256px; flex: none; position: sticky; top: 0; height: 100vh; overflow-y: auto; padding: 20px 12px; background: var(--bg-alt); border-right: 1px solid var(--border); display: flex; flex-direction: column; }
  .brand { display: flex; align-items: center; gap: 10px; font-size: 19px; font-weight: 700; padding: 0 12px 16px; }
  .brand::before { content: ""; width: 22px; height: 22px; border-radius: 50%; background: conic-gradient(#f2c21b 0 25%, #111214 0 50%, #f2c21b 0 75%, #111214 0); border: 2px solid #f2c21b; }
  nav { display: grid; gap: 2px; }
  nav button, .plain { width: 100%; text-align: left; border: 0; border-radius: 4px; padding: 9px 12px; background: none; color: var(--muted); cursor: pointer; }
  nav button:hover, .plain:hover { background: var(--raised); color: var(--text); }
  nav button { display: flex; align-items: center; gap: 11px; } nav svg { width: 20px; height: 20px; flex: none; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linejoin: round; stroke-linecap: round; }
  nav button[aria-current] { background: var(--selected); color: var(--text); font-weight: 600; box-shadow: inset 3px 0 var(--accent); } nav [aria-current] svg { color: var(--accent); }
  .count { margin-left: auto; font-size: 12.5px; font-weight: 600; color: var(--faint); } nav h2 { font-size: 12.5px; font-weight: 600; color: var(--faint); margin: 14px 12px 4px; }
  .foot { margin-top: auto; padding-top: 12px; } .foot .plain { font-size: 13px; padding: 7px 12px; }
  #now { width: 100%; border-top: 1px solid var(--border); padding: 12px 12px 14px; margin-bottom: 4px; font-size: 13px; color: var(--muted); } #now div { display: flex; gap: 8px; justify-content: space-between; } #now .name { font-weight: 400; } #now progress { margin-top: 8px; }
  #store-nav { display: grid; gap: 1px; margin: 2px 0 6px; } #store-nav button { display: flex; align-items: center; gap: 10px; padding: 6px 12px; }
  .badge { flex: none; display: grid; place-items: center; width: 22px; height: 22px; border-radius: 5px; background: var(--c); color: #fff; font-size: 11px; font-weight: 700; }
  .dot { margin-left: auto; width: 7px; height: 7px; border-radius: 50%; background: var(--ok); }
  body.browsing main { display: none; }

  main { flex: 1; min-width: 0; max-width: 1280px; padding: 26px 30px 60px; }
  .head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 14px; margin-bottom: 22px; }
  .head p { color: var(--muted); margin-top: 3px; }
  .bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .panel { background: var(--panel); border: 1px solid var(--border); border-radius: 6px; padding: 20px; margin-bottom: 18px; }
  .btn { display: inline-block; border: 1px solid var(--border); border-radius: 4px; background: var(--raised); padding: 7px 14px; cursor: pointer; white-space: nowrap; }
  .btn:hover { border-color: var(--faint); }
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
  .check { display: flex; gap: 10px; align-items: center; }
  input[type=checkbox] { appearance: none; position: relative; flex: none; width: 36px; height: 20px; margin: 0; border: 1px solid var(--faint); border-radius: 10px; background: var(--bg); cursor: pointer; }
  input[type=checkbox]::after { content: ""; position: absolute; left: 3px; top: 3px; width: 12px; height: 12px; border-radius: 50%; background: var(--muted); }
  input[type=checkbox]:checked { background: var(--accent); border-color: var(--accent); } input[type=checkbox]:checked::after { left: 19px; background: var(--on-accent); }
  details.more > summary { cursor: pointer; color: var(--muted); } details.more[open] > summary { margin-bottom: 14px; }

  .games { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 18px; }
  .cover { flex: 1; min-height: 0; grid-template-rows: minmax(0, 1fr); border-radius: 5px 5px 0 0; overflow: hidden; background: var(--bg-alt); display: grid; place-items: center; font-size: 34px; font-weight: 700; color: var(--muted); }
  .cover img { width: 100%; height: 100%; object-fit: cover; object-position: top; } .cover .drawn { object-position: bottom; }  /* keeps the title when Play appears */
  .game { display: flex; flex-direction: column; aspect-ratio: 200/358; background: var(--panel); border: 1px solid var(--border); border-radius: 6px; }
  .game:hover, .game:focus-within { border-color: var(--accent); }
  .from { display: flex; align-items: center; gap: 7px; } .from i { width: 8px; height: 8px; border-radius: 2px; background: var(--c); }
  .game-info { padding: 11px 12px 12px; }
  .name { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .game .bar { margin-top: 10px; flex-wrap: nowrap; } .game .primary { flex: 1; }
  /* The buttons show on the game you point at, or get to with the keyboard; always on a touch screen */
  @media (hover: hover) { .game:not(:hover, :focus-within, :has(.menu[open], :disabled)) .bar { height: 0; margin: 0; overflow: hidden; opacity: 0; } }
  .game { content-visibility: auto; contain-intrinsic-size: auto 400px; } .game:has(.menu[open]) { content-visibility: visible; }
  .game.owned .cover img { filter: saturate(.55) brightness(.75); } .game.owned:hover .cover img { filter: none; }
  .filters { margin-bottom: 18px; } .head .find { flex: 1; justify-content: flex-end; } .find input { flex: 0 1 280px; min-width: 160px; } .find select { width: auto; } #tabs { margin-bottom: 14px; } .head .menu summary { height: 38px; line-height: 22px; }
  .chip { border: 1px solid var(--border); border-radius: 4px; background: none; padding: 5px 12px; color: var(--muted); cursor: pointer; }
  .chip:hover { color: var(--text); border-color: var(--faint); } .chip[aria-pressed=true] { background: var(--selected); border-color: var(--accent); color: var(--text); }
  progress { appearance: none; width: 100%; height: 5px; display: block; margin-top: 6px; border: 0; border-radius: 3px; overflow: hidden; background: var(--border); } progress::-webkit-progress-bar { background: var(--border); } progress::-webkit-progress-value { background: var(--accent); } .notice { border-left: 4px solid var(--warn); padding: 12px 16px; }
  .menu { position: relative; } .menu summary { list-style: none; } .menu summary::-webkit-details-marker { display: none; }
  .menu div { position: absolute; right: 0; bottom: calc(100% + 6px); z-index: 5; width: 200px; padding: 5px; background: var(--raised); border: 1px solid var(--border); border-radius: 6px; box-shadow: 0 8px 24px rgba(0,0,0,.5); }
  .menu .plain { color: var(--text); } .menu .plain:hover { background: var(--border); }

  .store { padding: 13px 16px; } .store .badge { width: 34px; height: 34px; border-radius: 7px; font-size: 15px; } .store .bar { flex: none; }
  .store .name { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 9px; white-space: normal; } .store .menu div, .head .menu div { bottom: auto; top: calc(100% + 6px); }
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

  #controller-dialog, #remove-dialog, #uninstall-dialog { width: min(460px, 94vw); }
  #mods-dialog, #saves-dialog { width: min(600px, 94vw); } #install-dialog { width: min(460px, 94vw); }
  #mods-body > * + *, #saves-body > * + *, #install-dialog > * + * { margin-top: 14px; } .points { margin-bottom: 0; padding-left: 20px; } dialog .panel { margin-bottom: 0; } #mods-body .list, #saves-body .list { max-height: 40vh; overflow-y: auto; }
  #saves-more { overflow-wrap: anywhere; } .keep { display: flex; align-items: center; gap: 10px; } .keep select { width: auto; margin: 0; }
  .note { padding: 11px 14px; border-radius: 4px; background: rgba(199,130,61,.2); }
  #controller-dialog > * + *, #remove-dialog > * + *, #uninstall-dialog > * + * { margin-top: 14px; } #controller-color { width: 64px; height: 34px; padding: 3px; }
  dialog { width: min(720px, 94vw); max-height: 86vh; padding: 20px; background: var(--panel); color: var(--text); border: 1px solid var(--border); border-radius: 6px; }
  dialog::backdrop { background: rgba(0,0,0,.6); }
  dialog .bar { margin-top: 16px; justify-content: flex-end; } dialog .places { margin: 0 0 10px; justify-content: flex-start; }
  dialog pre { max-height: 55vh; overflow: auto; padding: 12px; margin: 0; background: var(--bg); white-space: pre-wrap; overflow-wrap: anywhere; }
  #files { height: 42vh; overflow: auto; background: var(--bg); border: 1px solid var(--border); border-radius: 4px; margin-top: 8px; }
  #files .plain { border-radius: 0; color: var(--text); padding: 7px 12px; } #files .exe { color: rgb(255,220,110); }
  #toast { position: fixed; right: 22px; bottom: 22px; max-width: 440px; padding: 12px 16px; background: var(--raised); border: 1px solid var(--border); border-left: 4px solid var(--accent); border-radius: 4px; box-shadow: 0 8px 24px rgba(0,0,0,.5); z-index: 10; }
  body.browsing #toast { left: 12px; right: 12px; bottom: 12px; }
  #toast.bad { border-left-color: var(--bad); }
__PAD_CSS__
  @media (max-width: 760px) {
    body:not(.browsing) { display: block; } body:not(.browsing) aside { width: auto; height: auto; position: static; }
    body:not(.browsing) nav { display: flex; flex-wrap: wrap; } body:not(.browsing) nav button { width: auto; } body:not(.browsing) .foot { display: flex; margin-top: 10px; }
    .store { flex-wrap: wrap; } nav h2 { display: none; } .form { grid-template-columns: 1fr; } main { padding: 20px 16px 60px; }
  }
</style>
</head>
<body>
<aside>
  <div class="brand">DummyLauncher</div>
  <nav>
    <button data-view="library" aria-current="page"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h4v16H4zM10 4h4v16h-4zM16.500 5l3.500-.800L22 19l-3.500.800z"/></svg>Library<span class="count" id="nav-count"></span></button>
    <h2 id="stores-head">Stores</h2>
    <div id="store-nav" role="group" aria-labelledby="stores-head"></div>
    <button data-view="setup" style="margin-top:12px"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h9M17 7h3M4 17h3M11 17h9M15 5a2 2 0 1 0 0 4a2 2 0 1 0 0-4M9 15a2 2 0 1 0 0 4a2 2 0 1 0 0-4"/></svg>Setup</button>
    <button data-view="settings"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6M12 3v3M12 18v3M3 12h3M18 12h3M5.600 5.600l2.100 2.100M16.300 16.300l2.100 2.100M18.400 5.600l-2.100 2.100M7.700 16.300l-2.100 2.100"/></svg>Settings</button>
  </nav>
  <div class="foot">
    <div id="now" hidden></div>
    <button class="plain" data-act="addAppToSteam">Add DummyLauncher to Steam</button>
    <button class="plain" data-act="quit">Quit DummyLauncher</button>
  </div>
</aside>
<main>
  <section id="view-library">
    <div class="head">
      <div><h1>Library</h1><p id="library-count"></p></div>
      <div class="bar find">
        <input id="search" type="search" placeholder="Search your games" aria-label="Search your games">
        <select id="sort" aria-label="Sort by"><option value="title">By name</option><option value="played">Recently played</option></select>
        <details class="menu" id="library-menu"><summary class="btn" aria-label="More for your library">⋯</summary><div>
          <button class="plain" id="refresh-all" data-act="refreshAll">Refresh games</button>
          <button class="plain" data-act="getAllArt">Get missing art</button>
          <button class="plain" data-act="importHeroic">Import from Heroic</button>
        </div></details>
      </div>
    </div>
    <div class="panel list" id="jobs" hidden></div>
    <div id="notices"></div>
    <div id="filters">
      <div class="tabs" id="tabs"></div>
      <div class="bar filters" id="store-chips"></div>
    </div>
    <div id="games"></div>
  </section>

  <div id="setup-head" hidden>
    <h1 style="margin-bottom:14px">Setup</h1>
    <div class="tabs">
      <button data-view="accounts">Stores and Accounts</button>
      <button data-view="add">Add a Game</button>
      <button data-view="matcher">Game Matching</button>
    </div>
  </div>
  <section id="view-accounts" hidden>
    <p class="muted" style="margin-bottom:20px">Sign in to a store, and its games appear in your library. You sign in on the store's own page; DummyLauncher never sees your password.</p>
    <div id="stores"></div>
  </section>

  <section id="view-add" hidden>
    <p class="muted" style="margin-bottom:20px">For Windows games already on this computer. Known fixes are found from the title.</p>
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
    <details class="more panel">
      <summary>Install by store ID, for a game missing from your library</summary>
      <div class="form">
        <label class="field">Store<select id="inst-store"></select></label>
        <label class="field">Game ID <small id="id-help"></small><input id="inst-id"></label>
        <label class="field">Game title <small>(optional, helps find the right fixes)</small><input id="inst-title"></label>
        <div class="wide"><button class="btn primary" data-act="installById">Install</button></div>
      </div>
    </details>
  </section>

  <section id="view-matcher" hidden>
    <p class="muted" style="margin-bottom:20px">Fixes are chosen by matching a game's title to Steam. If a game gets the wrong match, choose the right one here, then add the game again.</p>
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
        <label class="field" for="cfg-backups">Keep save backups in <small>(existing ones aren't moved)</small></label>
        <div class="path"><input id="cfg-backups"><button class="btn" data-act="browse" data-for="cfg-backups" data-pick="folder">Browse…</button></div>
        </div><div>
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
    <div class="panel"><h2>Backup</h2>
      <p class="muted" style="margin-bottom:14px">Your settings, game matches and library list as a file. Games, saves, sign-ins and the SteamGridDB key aren't in it.</p>
      <div class="bar"><button class="btn" data-act="exportSettings">Save to a file…</button><button class="btn" data-act="importSettings">Load from a file…</button></div>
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
<dialog id="controller-dialog">
  <h2 id="controller-title"></h2>
  <p>Used while the game runs, then put back. Needs DummyController open on this computer.</p>
  <label class="field">The game sees<select id="controller-mode"><option value="">No change</option><option value="sony">A PlayStation controller</option><option value="xbox">An Xbox controller</option></select></label>
  <label class="check"><input type="checkbox" id="controller-lit"> Set the lightbar color</label>
  <input type="color" id="controller-color" aria-label="Lightbar color">
  <form method="dialog" class="bar"><button class="btn">Cancel</button><button class="btn primary" value="yes">Save</button></form>
</dialog>
<dialog id="saves-dialog">
  <h2 id="saves-title"></h2><div id="saves-body"></div>
  <form method="dialog" class="bar" style="margin-top:18px"><button class="btn">Close</button></form>
</dialog>
<dialog id="install-dialog">
  <h2 id="install-title"></h2>
  <label class="check"><input type="checkbox" id="install-backups"> Back up my saves after playing</label>
  <label class="keep" id="install-keep-row" hidden>Backups to keep <select id="install-keep"><option>3</option><option>5</option><option selected>10</option><option>20</option><option>50</option></select></label>
  <p class="muted small">You can change this later under ⋯ &gt; Saves.</p>
  <form method="dialog" class="bar"><button class="btn">Cancel</button><button class="btn primary" value="yes">Install</button></form>
</dialog>
<dialog id="mods-dialog">
  <h2 id="mods-title"></h2><div id="mods-body"></div>
  <form method="dialog" class="bar" style="margin-top:18px"><button class="btn">Close</button></form>
</dialog>
<dialog id="remove-dialog">
  <h2 id="remove-title"></h2>
  <p>DummyLauncher didn't install this game, so its files and saves stay on your computer.</p>
  <form method="dialog" class="bar"><button class="btn">Cancel</button><button class="btn danger" value="yes">Remove</button></form>
</dialog>
<dialog id="uninstall-dialog">
  <h2 id="uninstall-title"></h2>
  <p>This deletes the game's files. You can install it again later.</p>
  <label class="check"><input type="checkbox" id="uninstall-saves"> Also delete its saves and settings <small class="muted">(not its backups)</small></label>
  <form method="dialog" class="bar"><button class="btn">Cancel</button><button class="btn danger" value="yes">Uninstall</button></form>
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
<dialog id="quit-dialog">
  <h2>A game is still installing</h2>
  <p>Quitting stops it. You can continue it later by installing it again.</p>
  <form method="dialog" class="bar"><button class="btn">Cancel</button><button class="btn danger" value="yes">Quit anyway</button></form>
</dialog>
__PAD_HELP__
<div id="toast" role="status" hidden></div>

<script>
const TOKEN = '__TOKEN__';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const S = { games: [], stores: [], protons: [], doctor: {}, config: {}, owned: [], updated: {}, jobs: [], problems: {}, syncing: new Set(), signing: new Set(), store: '', show: 'all', view: 'library', tab: 'accounts', site: '', stopped: false };
const ID_HELP = { egs: '(Epic\'s app name)', gog: '(the number on gogdb.org)', amazon: '(Amazon\'s product ID)', itchio: '(itch.io\'s game number)', zoomplatform: '(ZOOM\'s game number)' };
const TOOL_USE = { 'umu-run': 'Runs games with their fixes', legendary: 'Epic Games', gogdl: 'GOG', nile: 'Amazon Games' };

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

const SETUP = ['accounts', 'add', 'matcher'];
let siteQueue = Promise.resolve();
const site = (id, which) => siteQueue = siteQueue.catch(() => {}).then(() => api('/api/storefronts/show', { id, which }));  // in the order clicked

async function show(view) {
  if (view === 'setup') view = S.tab;
  if (SETUP.includes(view)) S.tab = view;
  const leaving = S.view === 'stores';
  S.view = view;
  document.querySelectorAll('main > section').forEach(s => { s.hidden = s.id !== 'view-' + view; });
  $('setup-head').hidden = !SETUP.includes(view);
  document.querySelectorAll('#setup-head .tabs button').forEach(b => b.setAttribute('aria-pressed', b.dataset.view === view));
  markNav();
  scrollTo(0, 0);
  if (leaving) await site('');
  if (S.view !== 'stores') document.body.classList.remove('browsing');
}

// The store's website is shown by the window, beside the sidebar.
async function openStore(id, which = 'store') {
  const before = S.view === 'stores' ? 'library' : S.view;
  S.view = 'stores'; S.site = id;
  document.body.classList.add('browsing');
  markNav();
  try { await site(id, which); } catch (e) { await show(before); throw e; }
}

function markNav() {
  const top = SETUP.includes(S.view) ? 'setup' : S.view;
  document.querySelectorAll('nav > button').forEach(b => {
    if (b.dataset.view === top) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
  });
  $('store-nav').querySelectorAll('button').forEach(b => { if (S.view === 'stores' && b.dataset.id === S.site) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current'); });
}

const COLORS = { egs: '#4a4d55', gog: '#7b3fb5', amazon: '#a85a0c', itchio: '#cf3843', ubisoft: '#2463c9', ea: '#c8372d', battlenet: '#1379c2', rockstar: '#8f6508', riot: '#bf2f3a', paradox: '#3f6b7d', zoomplatform: '#19795b', humble: '#a83a55' };
const badge = s => `<span class="badge" style="--c:${COLORS[s.id] || '#4a4d55'}" aria-hidden="true">${esc(s.short[0].toUpperCase())}</span>`;
function drawStoreNav() {
  const html = S.stores.map(s => `<button data-act="openStore" data-id="${esc(s.id)}">${badge(s)}${esc(s.short)}${s.authenticated ? '<span class="dot" role="img" aria-label="Signed in" title="Signed in"></span>' : ''}</button>`).join('');
  if (html !== drawStoreNav.last) $('store-nav').innerHTML = drawStoreNav.last = html;
  markNav();
}

const store = id => S.stores.find(s => s.id === id);
const img = (url, name) => url ? `<img src="${esc(url)}" alt="" data-alt="${esc(name)}" loading="lazy">` : esc(name);

const drawn = title => `/api/placeholder?title=${encodeURIComponent(title)}`;  // the same cover Steam gets
const cover = (g, url) => `<div class="cover"><img src="${esc(url || drawn(g.title))}" alt="" data-title="${esc(g.title)}" data-alt="${esc(initials(g.title))}" loading="lazy"${url ? '' : ' class="drawn"'}></div>`;
const initials = title => title.split(/\s+/).slice(0, 2).map(w => w[0]).join('').toUpperCase();
const jobFor = key => S.jobs.find(j => j.key === key && (j.state === 'waiting' || j.state === 'running'));

const from = (g, more = '') => `<div class="muted small from"><i style="--c:${COLORS[g.store] || 'var(--accent)'}"></i>${esc(store(g.store)?.short || 'Added by you')}${more}</div>`;
function installedCard(g) {
  return `<article class="game">
    ${cover(g, g.art.cover || g.art.header)}
    <div class="game-info">
      <div class="name" title="${esc(g.title)}">${esc(g.title)}</div>
      ${from(g, g.umu_id ? '' : ' · No match')}
      <div class="bar">
        <button class="btn primary" data-act="play" data-key="${esc(g.key)}">Play</button>
        <details class="menu"><summary class="btn" aria-label="More options for ${esc(g.title)}">⋯</summary><div>
          <button class="plain" data-act="getArt" data-key="${esc(g.key)}">Update art</button>
          <button class="plain" data-act="controller" data-key="${esc(g.key)}">Controller settings</button>
          <button class="plain" data-act="saves" data-key="${esc(g.key)}">Saves</button>
          <button class="plain" data-act="mods" data-key="${esc(g.key)}">Mods</button>
          <button class="plain" data-act="log" data-key="${esc(g.key)}">View log</button>
          ${g.umu_id ? `<button class="plain" data-act="fixFile" data-key="${esc(g.key)}">Create custom fix file</button>` : ''}
          ${g.can_uninstall ? `<button class="plain" data-act="uninstall" data-key="${esc(g.key)}">Uninstall</button>`
            : `<button class="plain" data-act="remove" data-key="${esc(g.key)}">Remove from library</button>`}
        </div></details>
      </div>
    </div></article>`;
}

function ownedCard(g) {
  const s = store(g.store), job = jobFor(g.key);
  const button = s?.kind === 'client'
    ? `<button class="btn" data-act="runClient" data-id="${esc(g.store)}" data-game="${esc(g.id)}">Open in ${esc(s.short)}</button>`
    : `<button class="btn" data-act="install" data-store="${esc(g.store)}" data-id="${esc(g.id)}" data-title="${esc(g.title)}" data-key="${esc(g.key)}" ${job ? 'disabled' : ''}>${job ? jobLabel(job) : 'Install'}</button>`;
  return `<article class="game owned">
    ${cover(g, g.image)}
    <div class="game-info"><div class="name" title="${esc(g.title)}">${esc(g.title)}</div>
      ${from(g)}<div class="bar">${button.replace('class="btn"', 'class="btn" style="flex:1"')}</div></div></article>`;
}

const jobLabel = j => j.state === 'waiting' ? 'Waiting' : j.percent !== null ? `${Math.floor(j.percent)}%` : 'Installing';

function renderGames() {
  const recent = $('sort').value === 'played';
  const all = [...S.games.map(g => ({ ...g, here: true })), ...S.owned].sort((a, b) => (recent ? (b.played || 0) - (a.played || 0) : 0) || a.title.localeCompare(b.title, undefined, { sensitivity: 'base', numeric: true }));
  const stores = S.stores.filter(s => all.some(g => g.store === s.id));
  if (S.store && !all.some(g => g.store === S.store)) S.store = '';
  $('tabs').innerHTML = [['all', 'All games'], ['installed', 'Installed'], ['owned', 'Not installed']].map(([id, name]) =>
    `<button data-act="filterShow" data-id="${id}" aria-pressed="${id === S.show}">${name}</button>`).join('');
  $('nav-count').textContent = all.length || '';
  $('store-chips').hidden = stores.length < 2;
  $('store-chips').innerHTML = [['', 'Every store'], ...stores.map(s => [s.id, s.short])].map(([id, name]) =>
    `<button class="chip" data-act="filterStore" data-id="${esc(id)}" aria-pressed="${id === S.store}">${esc(name)}</button>`).join('');
  $('filters').hidden = !all.length;
  $('refresh-all').hidden = !S.stores.some(s => s.authenticated);
  const words = $('search').value.trim().toLowerCase(), show = S.show;
  const list = all.filter(g => (!S.store || g.store === S.store) && (show === 'all' || (show === 'installed') === !!g.here) && g.title.toLowerCase().includes(words));
  const count = n => `${n} game${n === 1 ? '' : 's'}`;
  $('library-count').textContent = !all.length ? '' : list.length === all.length ? `${count(all.length)}, ${S.games.length} installed` : `${list.length} of ${count(all.length)}`;
  $('games').className = list.length ? 'games' : 'panel empty';
  const html = list.length ? list.map(g => g.here ? installedCard(g) : ownedCard(g)).join('')
    : all.length ? '<p>No games match.</p>'
    : S.syncing.size ? '<h2>Getting your games…</h2><p>This can take a few minutes the first time.</p>'
    : S.stores.some(s => s.authenticated) ? '<h2>No games found</h2><p>None of your accounts has Windows games. If you just bought one, choose Refresh games in the ⋯ menu above.</p>'
    : `<h2>Sign in to see your games</h2><p>Your games from every store you sign in to appear here together. You can also add games that are already on this computer.</p>
       <button class="btn primary" data-view="accounts">Sign in to a store</button> <button class="btn" data-view="add">Add a game</button>`;
  if (html !== renderGames.last) $('games').innerHTML = renderGames.last = html;  // redrawing closes menus
}

function renderNotices() {
  const syncing = [...S.syncing].map(id => store(id)?.short).join(', ');
  $('notices').innerHTML = (syncing ? `<p class="muted" role="status" style="margin-bottom:12px">Getting games from ${esc(syncing)}…</p>` : '')
    + Object.entries(S.problems).map(([id, message]) => `<div class="panel notice bar"><span style="flex:1"><b>${esc(store(id).name)}:</b> ${esc(message)}</span>
      ${/sign in/i.test(message) ? `<button class="btn" data-act="login" data-id="${esc(id)}">Sign in</button>` : `<button class="btn" data-act="refreshOne" data-id="${esc(id)}">Try again</button>`}</div>`).join('');
}

function renderJobs() {
  $('jobs').hidden = !S.jobs.length;
  const busy = j => j.state === 'waiting' || j.state === 'running';
  const now = S.jobs.find(j => j.state === 'running') || S.jobs.find(busy);  // also at the foot of the sidebar, wherever you are
  $('now').hidden = !now;
  $('now').innerHTML = now ? `<div><span class="name">${esc(now.title)}</span><b>${jobLabel(now)}</b></div><progress max="100" ${now.percent !== null ? `value="${now.percent}"` : ''} aria-label="${esc(now.title)}"></progress>` : '';
  $('jobs').innerHTML = S.jobs.map(j => `<div class="row"><div class="grow"><div class="name">${esc(j.title)}</div>
      <div class="small muted" style="overflow-wrap:anywhere">${esc(j.message)}${j.percent !== null && busy(j) ? ` · ${j.percent.toFixed(0)}%` : ''}${j.eta && busy(j) ? ` · ${esc(j.eta)} left` : ''}</div>
      ${j.state === 'running' ? `<progress max="100" ${j.percent !== null ? `value="${j.percent}"` : ''} aria-label="${esc(j.title)}"></progress>` : ''}</div>
      ${busy(j) ? `<button class="btn" data-act="cancelJob" data-id="${j.id}">Stop</button>` : `<span class="tag ${j.state === 'done' ? 'ok' : j.state === 'failed' ? 'warn' : ''}">${{ done: 'Done', failed: 'Failed', cancelled: 'Stopped' }[j.state]}</span>`}
    </div>`).join('') + (S.jobs.length && !S.jobs.some(busy) ? '<div class="row"><button class="btn" data-act="clearJobs">Clear</button></div>' : '');
}

function storeRow(s) {
  const act = (name, label, extra = 'btn') => `<button class="${extra}" data-act="${name}" data-id="${esc(s.id)}">${label}</button>`;
  const games = S.owned.filter(g => g.store === s.id).length + S.games.filter(g => g.store === s.id).length;
  const app = s.client_ready ? ['runClient', 'Open app'] : s.client_exe || s.installer_url ? ['setupClient', 'Set up app'] : ['download', 'Get installer'];
  const tag = (on, yes, no) => `<span class="tag ${on ? 'ok' : ''}">${on ? yes : no}</span>`;
  const signedOut = s.can_sign_in && !s.authenticated, needsApp = s.supports_client && s.kind === 'client';
  const tags = (s.can_sign_in ? tag(s.authenticated, 'Signed in', 'Not signed in') : '') + (needsApp ? tag(s.client_ready, 'App ready', 'App not set up') : '');
  const main = (needsApp ? act(...app, s.can_sign_in || s.client_ready ? 'btn' : 'btn primary') : '')
    + (signedOut ? S.signing.has(s.id) ? '<button class="btn primary" disabled>Signing in…</button>' : act('login', 'Sign in', 'btn primary')
      : s.can_sign_in ? act('seeGames', games ? `See ${games} game${games === 1 ? '' : 's'}` : 'See games') : '');
  const more = act('openStore', 'Visit store', 'plain') + (s.supports_client && !needsApp ? act(app[0], `Windows app: ${app[1].replace(' app', '').toLowerCase()}`, 'plain') : '')
    + (s.supports_client && !s.client_ready ? act('chooseClient', 'Choose app installer', 'plain') : '')
    + (s.authenticated ? act('login', 'Sign in again', 'plain') + act('logout', 'Sign out', 'plain') : '');
  return `<div class="row store">${badge(s)}<div class="grow"><div class="name">${esc(s.name)}${tags}</div><div class="muted small">${esc(s.notes)}</div></div>
    <div class="bar">${main}<details class="menu"><summary class="btn" aria-label="More options for ${esc(s.name)}">⋯</summary><div>${more}</div></details></div></div>`;
}

function renderStores() {
  const group = (title, list) => `<h2>${title}</h2><div class="panel list">${list.map(storeRow).join('')}</div>`;
  drawStoreNav();
  const html =
    group('Install and play right here', S.stores.filter(s => s.kind === 'direct')) +
    group('Play through their own app', S.stores.filter(s => s.kind === 'client' && s.can_sign_in)) +
    group('Only inside their own app', S.stores.filter(s => s.kind === 'client' && !s.can_sign_in));
  if (html !== renderStores.last) $('stores').innerHTML = renderStores.last = html;  // redrawing closes menus
}

function renderForms() {
  const stores = S.stores.map(s => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
  const protons = '<option value="">Newest GE-Proton (recommended)</option>' + S.protons.map(p => `<option value="${esc(p.path)}">${esc(p.name)}</option>`).join('');
  for (const [id, html] of [['add-store', '<option value="custom">Somewhere else</option>' + stores], ['match-store', '<option value="none">Any store</option>' + stores], ['add-proton', protons], ['cfg-proton', protons],
    ['inst-store', S.stores.filter(s => s.kind === 'direct' && s.id !== 'humble').map(s => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('')]]) {
    const old = $(id).value;
    $(id).innerHTML = html;
    if (old) $(id).value = old;
  }
  $('id-help').textContent = ID_HELP[$('inst-store').value] || '';
  $('cfg-proton').value = S.config.default_proton || '';
  $('cfg-steam').value = S.config.steam_path || S.doctor.steam_path || '';
  $('cfg-install').value = S.config.install_root || '';
  $('cfg-backups').value = S.config.backup_folder || '';
  $('cfg-sgdb').value = S.config.steamgriddb_api_key || '';
  $('tools').innerHTML = Object.entries(S.doctor.binaries || {}).map(([name, path]) =>
    `<tr><td><b>${esc(name)}</b></td><td class="muted">${esc(TOOL_USE[name] || '')}</td><td>${path ? `<span class="tag ok" title="${esc(path)}">Found</span>` : '<span class="tag">Not found</span>'}</td></tr>`).join('');
  $('protons').innerHTML = S.protons.map(p => `<tr><td><b>${esc(p.name)}</b></td><td class="muted">${esc(p.path)}</td></tr>`).join('')
    || '<tr><td class="muted">None yet. One is downloaded automatically the first time you play a game.</td></tr>';
  $('db-status').textContent = S.doctor.umu_db_present ? 'Downloaded. Update it if a new game isn\'t matched.' : 'Not downloaded yet.';
}

async function loadGames() {
  const r = await api('/api/games');
  Object.assign(S, { games: r.games, owned: r.owned, updated: r.updated });
  renderGames(); renderStores();
}
async function loadStores() { S.stores = (await api('/api/storefronts')).storefronts; renderStores(); renderGames(); }

// Ask stores for the account's games. Problems are shown above the grid; the saved list stays.
async function syncStores(ids) {
  await Promise.all(ids.filter(id => !S.syncing.has(id)).map(async id => {
    S.syncing.add(id); delete S.problems[id]; renderNotices(); renderGames();
    try { await api('/api/games/refresh', { id }); } catch (e) { S.problems[id] = e.message; }
    S.syncing.delete(id); renderNotices();
    await loadGames();
  }));
}
const signedIn = () => S.stores.filter(s => s.authenticated).map(s => s.id);

let jobTimer = null, jobStates = {};
async function pollJobs() {
  clearTimeout(jobTimer);
  if (S.stopped) return;
  try {
    const before = S.jobs.map(jobFor2).join();
    S.jobs = (await api('/api/jobs')).jobs;
    renderJobs();
    let finished = false;
    for (const j of S.jobs) {
      if (jobStates[j.id] && jobStates[j.id] !== j.state && (j.state === 'done' || j.state === 'failed')) {
        finished = true;
        toast(j.state === 'done' ? `${j.title} is ready.` : `${j.title} wasn't installed. ${j.message}`, j.state === 'failed');
      }
      jobStates[j.id] = j.state;
    }
    if (finished) await Promise.all([loadGames(), loadStores()]);
    else if (before !== S.jobs.map(jobFor2).join()) updateJobButtons();
  } catch (e) { /* restarting or stopped */ }
  if (S.jobs.some(j => j.state === 'waiting' || j.state === 'running')) jobTimer = setTimeout(pollJobs, 1000);
}
const jobFor2 = j => j.key + j.state + Math.floor(j.percent ?? -1);
function updateJobButtons() {  // without redrawing the grid, which would close menus and lose focus
  document.querySelectorAll('[data-act=install]').forEach(b => { const j = jobFor(b.dataset.key); b.disabled = !!j; b.textContent = j ? jobLabel(j) : 'Install'; });
}
async function loadSetup() {
  const [status, config] = await Promise.all([api('/api/status'), api('/api/config')]);
  Object.assign(S, { protons: status.protons, doctor: status.doctor, config });
  renderForms();
}

// File picker. Resolves to a path, or null if cancelled.
let picker = null;
function pickFile(title, pick, start, kind = '') {
  $('file-title').textContent = title;
  $('use-folder').hidden = pick === 'file';
  $('file-dialog').showModal();
  return new Promise(resolve => { picker = { pick, resolve, kind, path: '' }; openFolder(start || ''); });
}
async function openFolder(path) {
  try {
    const r = await api('/api/browse', { path, hidden: $('file-hidden').checked, kind: picker?.kind });
    if (!picker) return;
    picker.path = r.path;
    const join = name => (r.path === '/' ? '' : r.path) + '/' + name;
    $('file-path').textContent = r.path;
    $('places').innerHTML = r.places.map(p => `<button class="btn" data-act="folder" data-path="${esc(p.path)}">${esc(p.name)}</button>`).join('');
    $('files').innerHTML = (r.path === '/' ? '' : `<button class="plain" data-act="folder" data-path="${esc(r.parent)}">↑ Up one folder</button>`)
      + r.folders.map(n => `<button class="plain" data-act="folder" data-path="${esc(join(n))}">${esc(n)}/</button>`).join('')
      + (picker.pick === 'folder' ? '' : r.files.map(n => `<button class="plain exe" data-act="file" data-path="${esc(join(n))}">${esc(n)}</button>`).join(''));
    $('files').scrollTop = 0;
    if (document.body.classList.contains('pad')) padFocus($('files').querySelector('button'));
  } catch (e) { toast(e.message, true); if (picker && !picker.path && path) openFolder(''); }
}
function finishPick(path) { const p = picker; picker = null; $('file-dialog').close(); p?.resolve(path); }
$('file-dialog').addEventListener('close', () => { if (picker) finishPick(null); });
$('file-hidden').addEventListener('change', () => openFolder(picker.path));

// The saves window. B is the game's state as the app last reported it.
let B = {};
const KINDS = { play: 'After playing', missed: 'Before playing', manual: 'Made by you', restore: 'Before a restore', mods: 'Before installing mods' };
const bytes = n => n < 1e6 ? `${Math.max(1, Math.round(n / 1e3))} KB` : n < 1e9 ? `${(n / 1e6).toFixed(1)} MB` : `${(n / 1e9).toFixed(1)} GB`;
function drawSaves() {
  const b = B, open = $('saves-more')?.open;
  const when = t => new Date(t * 1000).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
  $('saves-body').innerHTML = `${b.problem ? `<p class="note"><b>The last backup didn't work.</b> ${esc(b.problem)}</p>` : ''}
    <div class="keep"><label class="check"><input type="checkbox" id="saves-on" ${b.on ? 'checked' : ''}> <b>Back up after playing</b></label>
      <label class="keep" style="margin-left:auto">Keep <select id="saves-keep">${[...new Set([3, 5, 10, 20, 50, b.keep])].sort((x, y) => x - y).map(n => `<option ${n === b.keep ? 'selected' : ''}>${n}</option>`).join('')}</select></label></div>
    ${b.includes.length ? '' : `<p class="note"><b>No saves found${b.played ? '' : ' yet'}.</b> ${b.played ? (b.on ? '' : 'Turn this on and play once, so that DummyLauncher can look for them. ') + 'If you know where this game keeps them, add that folder below.' : 'Play the game once, then look here again.'}</p>`}
    ${b.backups.length ? `<div class="panel list">${b.backups.map(x => `<div class="row"><div class="grow"><div class="name">${esc(when(x.time))}</div><div class="muted small">${KINDS[x.kind] || ''} · ${bytes(x.size)}</div></div>
      <button class="btn" data-act="restoreSave" data-id="${esc(x.id)}">Restore</button><button class="btn" data-act="deleteSave" data-id="${esc(x.id)}">Delete</button></div>`).join('')}</div>` : '<div class="panel empty"><b>No backups yet</b></div>'}
    <div class="bar"><button class="btn primary" data-act="backUpNow" ${b.includes.length ? '' : 'disabled'}>Back up now</button></div>
    <details class="more" id="saves-more" ${open || (b.played && !b.includes.length) ? 'open' : ''}><summary>What's included</summary>
      <ul class="points" style="margin-top:0">${b.includes.map(x => `<li>${esc(x)}</li>`).join('') || '<li class="muted">Nothing yet</li>'}</ul>
      ${b.folders.map(f => `<div class="row"><code class="grow">${esc(f)}</code><button class="btn" data-act="dropSaveFolder" data-path="${esc(f)}">Leave out</button></div>`).join('')}
      <div class="bar" style="margin:12px 0"><button class="btn" data-act="addSaveFolder">Add a folder…</button></div>
      <p class="muted small">Restoring puts all of this back as it was. Your current saves are backed up first. Backups you make yourself are never deleted automatically.<br>Kept in ${esc(b.where)}</p></details>`;
}
async function changeSaves(change) {
  const key = B.key;
  try {
    const r = await api('/api/games/saves/change', { key, ...change });
    toast(r.message);
    if (B.key === key) B = { ...r, key };
  } finally { if (B.key === key) drawSaves(); }
}
$('saves-dialog').addEventListener('change', () => run(() => changeSaves({ action: 'set', on: $('saves-on').checked, keep: +$('saves-keep').value })));

// The mods window. M is the game's state as the app last reported it.
let M = {};
const ABOUT_CHEAT = m => m.anti_cheat ? `<p class="note"><b>This game uses ${esc(m.anti_cheat)}.</b> Playing it with mods can get you banned, or it may refuse to start.</p>`
  : '<p class="note">Don\'t use mods in online games with anti-cheat. You could be banned.</p>';
function drawMods() {
  const m = M, body = $('mods-body');
  const button = (act, label, more = '') => `<button class="btn ${more}" data-act="${act}">${label}</button>`;
  if (!m.supported) body.innerHTML = '<p>Mods aren\'t supported for this game.</p><p class="muted">They work with most games made with Unity or Unreal Engine 4 and 5.</p>';
  else if (!m.installed) body.innerHTML = `<p>${m.broken ? '<b>Mod support is damaged.</b> An update or repair of the game may have deleted part of it.'
      : m.found ? `This game already has ${esc(m.loader)}, which loads mods.` : `This game needs ${esc(m.loader)}, a free program that loads mods.`}</p>
    <ul class="muted points"><li>You download the mods yourself, from sites like Nexus Mods${m.loader_id === 'ue4ss' ? '' : ' or Thunderstore'}.</li><li>You can turn mods off or remove this at any time.</li><li>The saves you have now are backed up first.</li>
    ${m.loader_id === 'melonloader' ? '<li>This kind of game is harder to mod, so it may not work. The first start can take several minutes.</li>' : ''}</ul>${ABOUT_CHEAT(m)}
    <div class="bar">${button('installMods', m.broken ? 'Repair' : m.found ? 'Use it' : 'Install mod support', 'primary')}</div>`;
  else body.innerHTML = `${m.updated ? `<div class="note"><p><b>The game was updated.</b> Some mods may need an update too. If it doesn't start, turn mods off.</p><div class="bar" style="margin-top:10px">${button('modsSeen', 'Got it')}</div></div>` : ''}
    ${m.anti_cheat ? ABOUT_CHEAT(m) : ''}
    <label class="check"><input type="checkbox" id="mods-on" ${m.on ? 'checked' : ''}> <b>Play with mods</b></label>
    ${m.mods.length ? `<div class="panel list">${m.mods.map((x, i) => `<div class="row"><label class="check grow"><input type="checkbox" data-mod="${i}" ${x.on ? 'checked' : ''} ${m.on ? '' : 'disabled'}> <span class="name" title="${esc(x.name)}">${esc(x.name)}</span></label>
      <button class="btn" data-act="deleteMod" data-id="${i}" aria-label="Delete ${esc(x.name)}">Delete</button></div>`).join('')}</div>` : '<div class="panel empty"><b>No mods yet</b><p>Download one made for this game, then add the file here.</p></div>'}
    <div class="bar">${button('addMod', 'Add a mod…', 'primary')}${button('openMods', 'Open mods folder')}${button('removeMods', `Remove ${esc(m.loader)}`)}</div>
    <p class="muted small">Some mods need other mods. Their page says which.</p>`;
}
async function changeMods(change) {
  const key = M.key;
  try {
    const r = await api('/api/games/mods/change', { key, ...change });
    if (r.message) toast(r.message);
    if (M.key === key) M = { ...r, key };
  } finally { if (M.key === key) drawMods(); }  // after a problem, the switches go back
}
$('mods-dialog').addEventListener('change', e => {
  const box = e.target, x = M.mods?.[box.dataset.mod];
  run(() => changeMods(x ? { action: 'switch-mod', place: x.place, name: x.name, on: box.checked } : { action: 'switch', on: box.checked }));
});
function sure(button, label) {  // true on the second click
  if (button.dataset.sure) return true;
  button.dataset.sure = '1'; button.textContent = label;
  return false;
}

async function getArt(key) {
  const r = await api('/api/art/fetch', { key });
  await loadGames();
  return { problem: r.problem, message: `Found ${Object.keys(r.art).length} of 5 images.${r.problem ? ' ' + r.problem : ''}` };
}
async function install(store, app_id, title) {  // false if cancelled
  const box = $('install-dialog');
  $('install-title').textContent = `Install ${title || 'this game'}?`;
  $('install-backups').checked = false; $('install-keep-row').hidden = true;
  box.returnValue = '';
  box.showModal();
  await new Promise(resolve => { box.onclose = resolve; });
  if (box.returnValue !== 'yes') return false;
  await api('/api/games/install', { store, app_id, title, backups: $('install-backups').checked ? +$('install-keep').value : 0 });
  await pollJobs(); updateJobButtons();
  return true;
}
$('install-backups').addEventListener('change', e => { $('install-keep-row').hidden = !e.target.checked; });

const ACTIONS = {
  play: async d => {
    PAD.game = true; PAD.sure = Date.now() + 15000;  // the controller belongs to the game now
    try { toast((await api('/api/games/launch', { key: d.key })).message); } catch (e) { PAD.game = false; PAD.sure = 0; throw e; }
  },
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
  controller: d => {
    const box = $('controller-dialog'), g = S.games.find(g => g.key === d.key), now = g.controller || {};
    $('controller-title').textContent = `Controller for ${g.title}`;
    $('controller-mode').value = now.output_mode || '';
    $('controller-lit').checked = !!now.lightbar_color;
    $('controller-color').value = now.lightbar_color || '#ff8800';
    $('controller-color').oninput = () => { $('controller-lit').checked = true; };
    box.returnValue = '';
    box.onclose = () => { if (box.returnValue === 'yes') run(async () => {
      const r = await api('/api/games/controller', { key: d.key, mode: $('controller-mode').value, color: $('controller-lit').checked ? $('controller-color').value : '' });
      await loadGames(); toast(r.message);
    }); };
    box.showModal();
  },
  saves: async d => {
    const r = await api('/api/games/saves', { key: d.key });
    B = { ...r, key: d.key };
    $('saves-body').innerHTML = '';
    $('saves-title').textContent = `Saves for ${S.games.find(g => g.key === d.key)?.title}`;
    drawSaves();
    $('saves-dialog').showModal();
  },
  backUpNow: () => changeSaves({ action: 'now' }),
  restoreSave: async (d, button) => { if (sure(button, 'Really restore?')) await changeSaves({ action: 'restore', id: d.id }); },
  deleteSave: async (d, button) => { if (sure(button, 'Really delete?')) await changeSaves({ action: 'delete', id: d.id }); },
  addSaveFolder: async () => {
    const folder = await pickFile('Choose the folder with the saves', 'folder', S.games.find(g => g.key === B.key)?.install_dir);
    if (folder) await changeSaves({ action: 'add-folder', folder });
  },
  dropSaveFolder: d => changeSaves({ action: 'remove-folder', folder: d.path }),
  mods: async d => {
    const r = await api('/api/games/mods', { key: d.key });
    M = { ...r, key: d.key };
    $('mods-title').textContent = `Mods for ${S.games.find(g => g.key === d.key)?.title}`;
    drawMods();
    $('mods-dialog').showModal();
  },
  installMods: async () => { if (!M.found) toast(`Installing ${M.loader}…`); await changeMods({ action: 'install' }); },
  modsSeen: () => changeMods({ action: 'seen' }),
  addMod: async () => {
    const file = await pickFile('Choose the mod you downloaded', 'file', '~/Downloads', 'mods');
    if (file) await changeMods({ action: 'add', file });
  },
  openMods: async () => { await api('/api/games/mods/open', { key: M.key }); },
  deleteMod: async (d, button) => { const x = M.mods[d.id]; if (sure(button, 'Really delete?')) await changeMods({ action: 'delete-mod', place: x.place, name: x.name, on: x.on }); },
  removeMods: async (d, button) => { if (sure(button, 'Really remove?')) await changeMods({ action: 'remove' }); },
  fixFile: async d => toast(`Your fix file is ready to edit: ${(await api('/api/games/init-fix', { key: d.key })).path}`),
  uninstall: d => {
    const box = $('uninstall-dialog'), title = S.games.find(g => g.key === d.key)?.title;
    $('uninstall-title').textContent = `Uninstall ${title}?`;
    $('uninstall-saves').checked = false;
    box.returnValue = '';
    box.onclose = () => { if (box.returnValue === 'yes') run(async () => {
      toast(`Uninstalling ${title}…`);
      const r = await api('/api/games/uninstall', { key: d.key, delete_saves: $('uninstall-saves').checked });
      await loadGames(); toast(r.message);
    }); };
    box.showModal();
  },
  remove: d => {
    const box = $('remove-dialog');
    $('remove-title').textContent = `Remove ${S.games.find(g => g.key === d.key)?.title}?`;
    box.returnValue = '';
    box.onclose = () => { if (box.returnValue === 'yes') run(async () => { const r = await api('/api/games/delete', { key: d.key }); await loadGames(); toast(r.message); }); };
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
    if (S.jobs.some(j => j.state === 'waiting' || j.state === 'running')) {
      await show('library');
      const box = $('quit-dialog');
      box.returnValue = '';
      box.showModal();
      await new Promise(resolve => { box.onclose = resolve; });
      if (box.returnValue !== 'yes') return;
    }
    await api('/api/quit', {});
    S.stopped = true;
    document.body.innerHTML = '<main><p class="muted">DummyLauncher has stopped. Running games keep running.</p></main>';
  },
  filterStore: d => { S.store = d.id; renderGames(); $('store-chips').querySelector('[aria-pressed=true]')?.focus(); },
  filterShow: d => { S.show = d.id; renderGames(); $('tabs').querySelector('[aria-pressed=true]').focus(); },
  seeGames: d => { S.store = d.id; $('search').value = ''; S.show = 'all'; renderGames(); show('library'); },
  refreshAll: () => syncStores(signedIn()),
  refreshOne: d => syncStores([d.id]),
  install: d => install(d.store, d.id, d.title),
  installById: async () => {
    if (!$('inst-id').value.trim()) throw new Error('Enter the game\'s ID.');
    if (await install($('inst-store').value, $('inst-id').value.trim(), $('inst-title').value.trim())) show('library');
  },
  cancelJob: async d => { await api('/api/jobs/cancel', { id: +d.id }); await pollJobs(); updateJobButtons(); },
  clearJobs: async () => { await api('/api/jobs/clear', {}); await pollJobs(); },
  login: async d => {
    S.signing.add(d.id); renderStores();
    try { toast((await api('/api/storefronts/login', { id: d.id })).message); } finally { S.signing.delete(d.id); await loadStores(); }
    show('library');
    await syncStores([d.id]);
  },
  logout: async d => { const r = await api('/api/storefronts/logout', { id: d.id }); delete S.problems[d.id]; renderNotices(); await loadStores(); await loadGames(); toast(r.message); },
  setupClient: async d => { await api('/api/storefronts/setup-client', { id: d.id }); show('library'); await pollJobs(); },
  openStore: d => openStore(d.id),
  download: d => openStore(d.id, 'download'),
  runClient: async d => {
    PAD.game = true; PAD.sure = Date.now() + 5000;
    const r = await api('/api/storefronts/launch-client', { id: d.id, game_id: d.game || '' });
    if (r.job) { show('library'); toast(`Setting up the ${store(d.id).short} app first. Open the game again when it's done.`); await pollJobs(); } else toast(r.message);
  },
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
  exportSettings: async () => {
    const folder = await pickFile('Choose where to save it', 'folder', '~/Documents');
    if (folder) toast((await api('/api/settings/export', { folder })).message);
  },
  importSettings: async () => {
    const file = await pickFile('Choose a DummyLauncher settings file', 'file', '~/Documents', 'settings');
    if (!file) return;
    const r = await api('/api/settings/import', { file });
    await Promise.all([loadGames(), loadSetup()]);
    toast(r.message);
  },
  updateDb: async () => { toast('Updating…'); const r = await api('/api/umu-db/update', {}); await loadSetup(); toast(`Updated. ${r.entries} entries.`); },
  saveSettings: async () => {
    await api('/api/config', {
      steam_path: $('cfg-steam').value.trim(), install_root: $('cfg-install').value.trim(), backup_folder: $('cfg-backups').value.trim(),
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
  if (button?.dataset.view) run(() => show(button.dataset.view));
  else if (button?.dataset.act) run(() => ACTIONS[button.dataset.act](button.dataset, button), button);
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') document.querySelectorAll('.menu[open]').forEach(m => { m.open = false; m.querySelector('summary').focus(); });
});
document.addEventListener('error', e => {
  const t = e.target;
  if (t.tagName !== 'IMG') return;
  if (t.dataset.title && !t.classList.contains('drawn')) { t.classList.add('drawn'); t.src = drawn(t.dataset.title); }
  else t.replaceWith(t.dataset.alt || '');
}, true);
$('search').addEventListener('input', renderGames);
$('sort').addEventListener('change', renderGames);
$('inst-store').addEventListener('change', () => { $('id-help').textContent = ID_HELP[$('inst-store').value] || ''; });
$('match-title').addEventListener('keydown', e => { if (e.key === 'Enter') run(ACTIONS.match); });

// Report games and clients that stop with an error after they were launched.
let lastExit = null;
async function pollExits() {
  if (S.stopped) return;
  try {
    const r = await api('/api/exits');
    if (lastExit !== null) for (const e of r.exits) if (e.id > lastExit && e.code) toast(`${e.name} stopped with an error (code ${e.code}). ${e.hint}`, true);
    lastExit = r.last_id;
    if (Date.now() > PAD.sure) PAD.game = r.playing;
  } catch (e) { /* restarting or stopped */ }
}
// Pick up changes made in other windows, such as an installer downloaded from a store's website.
addEventListener('focus', async () => {
  if (S.stopped || document.querySelector('.menu[open], dialog[open]')) return;
  try { await loadStores(); } catch (e) { /* the next action will show it */ }
});

__PAD_JS__
run(async () => {
  await loadStores(); await Promise.all([loadGames(), loadSetup()]); await pollJobs();
  const old = Date.now() / 1000 - 12 * 3600;
  await syncStores(signedIn().filter(id => (S.updated[id] || 0) < old));
});
pollExits();
setInterval(pollExits, 4000);
</script>
</body>
</html>
""".replace("__PAD_CSS__", PAD_CSS).replace("__PAD_HELP__", PAD_HELP).replace("__PAD_JS__", PAD_JS)
