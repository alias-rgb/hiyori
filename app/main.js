// Hiyori's desktop shell: her transparent always-on-top window, the backend process, tray and hotkeys.
const {
  app, BrowserWindow, ipcMain, screen, Tray, Menu, globalShortcut, nativeImage, Notification, shell, session, dialog,
} = require('electron');
const path = require('path');
const fs = require('fs');
const http = require('http');
const { spawn, execFile } = require('child_process');

const ROOT = path.resolve(__dirname, '..');
const PORT = Number(process.env.WAIFU_PORT || 8765);
const BACKEND = `http://127.0.0.1:${PORT}`;
const DATA = path.join(ROOT, 'data');
const STATE_FILE = path.join(DATA, 'window-state.json');
const ICON = path.join(__dirname, 'assets', 'icon.png');
const TRAY_ICON = path.join(__dirname, 'assets', 'tray.png');
const NAME = 'Hiyori';
const APP_ID = 'Hiyori';   // Windows app id: notifications show her name and icon
const PROGRAMS = path.join(app.getPath('appData'), 'Microsoft', 'Windows', 'Start Menu', 'Programs');
const STARTUP_LINK = path.join(PROGRAMS, 'Startup', `${NAME}.lnk`);
const OLD_STARTUP_LINK = path.join(PROGRAMS, 'Startup', 'AI Companion.lnk');   // before the app was named Hiyori
const MENU_LINK = path.join(PROGRAMS, `${NAME}.lnk`);

app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');
// Her whole UI comes from the local backend, so a cache only risks stale pages after an update
// (Settings kept running old code and styles even after the files changed)
app.commandLine.appendSwitch('disable-http-cache');
app.setAppUserModelId(APP_ID);

if (!app.requestSingleInstanceLock()) {
  app.quit();
  process.exit(0);
}

let backend = null;
let ownsBackend = false;
let win = null;
let splash = null;
let tray = null;
let settingsWin = null;
let setupWin = null;
let quitting = false;
let dragTimer = null;
let dragOffset = null;
let cursorTimer = null;
let lastCursor = '';
let alwaysOnTop = true;

// ----------------------------------------------------------------- state
function loadState() {
  try {
    const st = JSON.parse(fs.readFileSync(STATE_FILE, 'utf8'));
    const sane = (v, a, b) => Number.isFinite(v) && v >= a && v <= b;
    if (!sane(st.width, 260, 1400) || !sane(st.height, 400, 2000)) return {};
    return st;
  } catch { return {}; }
}
function saveState() {
  if (!win || win.isDestroyed()) return;
  const b = win.getBounds();
  try {
    fs.mkdirSync(DATA, { recursive: true });
    fs.writeFileSync(STATE_FILE, JSON.stringify({ x: b.x, y: b.y, width: b.width, height: b.height }));
  } catch {}
}

// --------------------------------------------------------------- backend
function ping(timeout = 1500) {
  return new Promise((resolve) => {
    const req = http.get(`${BACKEND}/api/health`, { timeout }, (res) => {
      let body = '';
      res.on('data', (d) => (body += d));
      res.on('end', () => { try { resolve(JSON.parse(body)); } catch { resolve(null); } });
    });
    req.on('error', () => resolve(null));
    req.on('timeout', () => { req.destroy(); resolve(null); });
  });
}

async function startBackend() {
  if (await ping()) return; // already running (e.g. started by hand)
  const py = path.join(ROOT, '.venv', 'Scripts', 'python.exe');
  if (!fs.existsSync(py)) {
    dialog.showErrorBox('Setup needed', `Python environment not found:\n${py}\n\nRun setup.bat first.`);
    app.quit();
    return;
  }
  fs.mkdirSync(path.join(DATA, 'logs'), { recursive: true });
  const out = fs.openSync(path.join(DATA, 'logs', 'backend-console.log'), 'w');
  backend = spawn(py, [path.join(ROOT, 'backend', 'main.py'), '--parent-pid', String(process.pid)], {
    cwd: ROOT, windowsHide: true, stdio: ['ignore', out, out], env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
  });
  ownsBackend = true;
  backend.on('exit', (code) => {
    backend = null;
    if (!quitting) {
      const choice = dialog.showMessageBoxSync({
        type: 'error', title: `${NAME} stopped`, buttons: ['Restart', 'Quit'],
        message: `${NAME}'s AI backend exited (code ${code}). See data/logs/backend.log for details.`,
      });
      if (choice === 0) startBackend().then(() => win && win.reload());
      else app.quit();
    }
  });
}

function stopBackend() {
  if (backend && ownsBackend) {
    try { execFile('taskkill', ['/pid', String(backend.pid), '/T', '/F']); } catch {}
  }
}

async function waitForBackend(timeoutMs = 120000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    if (await ping()) return true;
    await new Promise((r) => setTimeout(r, 400));
  }
  return false;
}

// --------------------------------------------------------------- windows
function createSplash() {
  splash = new BrowserWindow({
    width: 300, height: 170, frame: false, transparent: true, resizable: false, alwaysOnTop: true,
    skipTaskbar: true, show: true, icon: ICON, webPreferences: { contextIsolation: true },
  });
  splash.loadFile(path.join(__dirname, 'splash.html'));
}

function createCompanion() {
  const st = loadState();
  const { workArea } = screen.getDisplayMatching(st.x != null ? st : screen.getPrimaryDisplay().bounds);
  const width = Math.round(st.width || 440);
  const height = Math.round(st.height || 700);
  let x = st.x ?? workArea.x + workArea.width - width - 16;
  let y = st.y ?? workArea.y + workArea.height - height;
  x = Math.min(Math.max(x, workArea.x - width / 2), workArea.x + workArea.width - width / 2);
  y = Math.min(Math.max(y, workArea.y - height / 2), workArea.y + workArea.height - 80);

  win = new BrowserWindow({
    width, height, x, y,
    transparent: true, frame: false, resizable: false, hasShadow: false, maximizable: false, fullscreenable: false,
    alwaysOnTop: true, skipTaskbar: true, show: false, backgroundColor: '#00000000', icon: ICON, title: NAME,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false,
      backgroundThrottling: false, autoplayPolicy: 'no-user-gesture-required',
    },
  });
  win.setAlwaysOnTop(true, 'floating');
  win.setIgnoreMouseEvents(true, { forward: true });
  win.loadURL(`${BACKEND}/`);
  win.once('ready-to-show', () => {
    win.showInactive();
    if (splash && !splash.isDestroyed()) splash.close();
    splash = null;
  });
  win.on('moved', saveState);
  win.on('closed', () => { win = null; });
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith(BACKEND)) return { action: 'allow' };
    shell.openExternal(url);
    return { action: 'deny' };
  });

  // Global cursor feed: she can look at your mouse anywhere on the screen
  cursorTimer = setInterval(() => {
    if (!win || win.isDestroyed() || !win.isVisible()) return;
    const p = screen.getCursorScreenPoint();
    const b = win.getBounds();
    const x = p.x - b.x;
    const y = p.y - b.y;
    const key = `${x},${y}`;
    if (key === lastCursor) return;
    lastCursor = key;
    win.webContents.send('cursor', { x, y, inside: x >= 0 && y >= 0 && x < b.width && y < b.height });
  }, 33);
}

function openAux(kind) {
  const isSettings = kind === 'settings';
  let ref = isSettings ? settingsWin : setupWin;
  if (ref && !ref.isDestroyed()) { ref.show(); ref.focus(); return ref; }
  ref = new BrowserWindow({
    width: isSettings ? 980 : 820, height: isSettings ? 760 : 680, minWidth: 640, minHeight: 520,
    title: isSettings ? `${NAME} · Settings` : `Welcome to ${NAME}`, icon: ICON, autoHideMenuBar: true, show: false,
    backgroundColor: '#fbf7ff',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false },
  });
  ref.loadURL(`${BACKEND}/${isSettings ? 'settings.html' : 'setup.html'}`);
  ref.once('ready-to-show', () => ref.show());
  if (isSettings) { settingsWin = ref; ref.on('closed', () => { settingsWin = null; }); }
  else { setupWin = ref; ref.on('closed', () => { setupWin = null; }); }
  return ref;
}

function toggleCompanion(force) {
  if (!win) return;
  const show = force ?? !win.isVisible();
  if (show) { win.showInactive(); win.setAlwaysOnTop(alwaysOnTop, 'floating'); }
  else win.hide();
  rebuildTray();
}

// ------------------------------------------------------------------ tray
function rebuildTray() {
  if (!tray) return;
  const visible = win && win.isVisible();
  tray.setToolTip(NAME);
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: visible ? `Hide ${NAME}` : `Show ${NAME}`, click: () => toggleCompanion() },
    { label: 'Talk (chat box)', click: () => { toggleCompanion(true); win && win.focus(); send('menu', 'chat'); } },
    { type: 'separator' },
    { label: 'Settings...', click: () => openAux('settings') },
    { label: 'Reset position', click: resetPosition },
    { type: 'separator' },
    { label: 'Quit', click: () => { quitting = true; app.quit(); } },
  ]));
}

function resetPosition() {
  if (!win) return;
  const { workArea } = screen.getPrimaryDisplay();
  const b = win.getBounds();
  win.setBounds({ x: workArea.x + workArea.width - b.width - 16, y: workArea.y + workArea.height - b.height, width: b.width, height: b.height });
  saveState();
  toggleCompanion(true);
}

function send(channel, ...args) {
  if (win && !win.isDestroyed()) win.webContents.send(channel, ...args);
}

// ------------------------------------------------------------------- IPC
ipcMain.on('ignore-mouse', (_e, ignore) => {
  if (win && !win.isDestroyed()) win.setIgnoreMouseEvents(ignore, { forward: true });
});

ipcMain.on('drag', (_e, phase) => {
  if (!win) return;
  if (phase === 'start') {
    const p = screen.getCursorScreenPoint();
    const b = win.getBounds();
    dragOffset = { x: p.x - b.x, y: p.y - b.y, w: b.width, h: b.height };
    clearInterval(dragTimer);
    dragTimer = setInterval(() => {
      if (!win || win.isDestroyed()) return;
      const c = screen.getCursorScreenPoint();
      // setBounds with a fixed size avoids Electron's window growth bug on scaled displays
      win.setBounds({ x: Math.round(c.x - dragOffset.x), y: Math.round(c.y - dragOffset.y), width: dragOffset.w, height: dragOffset.h });
    }, 10);
  } else {
    clearInterval(dragTimer);
    dragTimer = null;
    saveState();
  }
});

ipcMain.on('resize-by', (_e, factor) => {
  if (!win) return;
  const b = win.getBounds();
  const w = Math.round(Math.min(1400, Math.max(260, b.width * factor)));
  const h = Math.round(Math.min(2000, Math.max(400, b.height * factor)));
  win.setBounds({ x: Math.round(b.x + (b.width - w) / 2), y: b.y + b.height - h, width: w, height: h });
  saveState();
});

ipcMain.on('context-menu', (_e, state) => {
  if (!win) return;
  const framing = state?.framing || 'upper';
  Menu.buildFromTemplate([
    { label: 'Talk...', click: () => { win.focus(); send('menu', 'chat'); } },
    { label: 'Stop talking', click: () => send('menu', 'interrupt') },
    { label: 'Chat history', click: () => { win.focus(); send('menu', 'history'); } },
    {
      label: 'View', submenu: [
        { label: 'Close-up', type: 'radio', checked: framing === 'close', click: () => send('menu', 'framing', 'close') },
        { label: 'Upper body', type: 'radio', checked: framing === 'upper', click: () => send('menu', 'framing', 'upper') },
        { label: 'Full body', type: 'radio', checked: framing === 'full', click: () => send('menu', 'framing', 'full') },
        { type: 'separator' },
        { label: 'Bigger', click: () => ipcMain.emit('resize-by', null, 1.12) },
        { label: 'Smaller', click: () => ipcMain.emit('resize-by', null, 1 / 1.12) },
        { label: 'Always on top', type: 'checkbox', checked: alwaysOnTop, click: (m) => { alwaysOnTop = m.checked; win.setAlwaysOnTop(alwaysOnTop, 'floating'); } },
      ],
    },
    { type: 'separator' },
    { label: 'Settings...', click: () => openAux('settings') },
    { label: `Hide ${NAME}`, click: () => toggleCompanion(false) },
    { label: 'Quit', click: () => { quitting = true; app.quit(); } },
  ]).popup({ window: win });
});

ipcMain.on('open-settings', () => openAux('settings'));
ipcMain.on('open-setup', () => openAux('setup'));
ipcMain.on('hide', () => toggleCompanion(false));
ipcMain.on('close-self', (e) => { const w = BrowserWindow.fromWebContents(e.sender); if (w && w !== win) w.close(); });
ipcMain.on('settings-changed', (_e, s) => {
  const top = s?.window?.always_on_top;
  if (typeof top === 'boolean' && top !== alwaysOnTop && win) { alwaysOnTop = top; win.setAlwaysOnTop(top, 'floating'); }
  rebuildTray();
});
ipcMain.on('notify', (_e, text) => {
  if (Notification.isSupported()) new Notification({ title: NAME, body: text || 'Reminder!', icon: ICON }).show();
});
ipcMain.handle('get-startup', () => fs.existsSync(STARTUP_LINK));
function writeStartupLink() {
  // Through the launcher when it's there, so the link keeps working whatever the runtime's file is called
  const launcher = path.join(ROOT, `Start ${NAME}.vbs`);
  const viaLauncher = fs.existsSync(launcher);
  shell.writeShortcutLink(STARTUP_LINK, 'create', {
    target: viaLauncher ? path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'wscript.exe') : process.execPath,
    args: viaLauncher ? `"${launcher}"` : `"${app.getAppPath()}"`,
    cwd: viaLauncher ? ROOT : app.getAppPath(),
    icon: path.join(__dirname, 'assets', 'icon.ico'), iconIndex: 0,
    description: `${NAME}, your AI anime companion`, appUserModelId: APP_ID,
  });
}

// Keep Windows shortcuts in step with the app: move an old "AI Companion" startup entry over, and give the
// Start menu shortcut her app id so notifications show "Hiyori" with her icon.
function updateShortcuts() {
  try {
    if (fs.existsSync(OLD_STARTUP_LINK)) {
      fs.unlinkSync(OLD_STARTUP_LINK);
      writeStartupLink();
    }
    if (fs.existsSync(MENU_LINK) && shell.readShortcutLink(MENU_LINK).appUserModelId !== APP_ID) {
      shell.writeShortcutLink(MENU_LINK, 'update', { appUserModelId: APP_ID });
    }
  } catch (e) {
    console.warn('shortcut update failed', e);
  }
}

ipcMain.handle('set-startup', (_e, on) => {
  try {
    if (on) writeStartupLink();
    else if (fs.existsSync(STARTUP_LINK)) fs.unlinkSync(STARTUP_LINK);
    return fs.existsSync(STARTUP_LINK);
  } catch (e) {
    return false;
  }
});

// ------------------------------------------------------------- lifecycle
app.on('second-instance', () => toggleCompanion(true));

app.whenReady().then(async () => {
  // Only our own local backend gets permissions, and never the microphone (chat is typed)
  session.defaultSession.setPermissionRequestHandler((wc, permission, cb) => {
    const url = wc.getURL();
    cb(url.startsWith(BACKEND) && ['notifications', 'clipboard-sanitized-write'].includes(permission));
  });
  session.defaultSession.setPermissionCheckHandler((wc, permission, origin) => (origin || '').startsWith(BACKEND));
  // Her UI comes from the local backend: drop cached copies so updated pages and scripts always load
  await session.defaultSession.clearCache().catch(() => {});

  createSplash();
  await startBackend();
  const ok = await waitForBackend();
  if (!ok) {
    dialog.showErrorBox('Could not start', 'The AI backend did not start. Check data/logs/backend.log');
    quitting = true;
    app.quit();
    return;
  }
  createCompanion();
  updateShortcuts();

  tray = new Tray(nativeImage.createFromPath(TRAY_ICON));
  tray.on('click', () => toggleCompanion());
  rebuildTray();

  const keys = {
    'Control+Alt+W': () => toggleCompanion(),
    'Control+Alt+C': () => { toggleCompanion(true); win && win.focus(); send('hotkey', 'chat'); },
    'Control+Alt+X': () => send('hotkey', 'interrupt'),
  };
  for (const [acc, fn] of Object.entries(keys)) {
    try { globalShortcut.register(acc, fn); } catch {}
  }
});

// --------------------------------------------------------------- debug
// WAIFU_DEBUG=1 enables a localhost-only helper used during development:
//   GET /capture       -> PNG of the companion window
//   POST /eval (body)  -> runs JS in the companion window, returns JSON
if (process.env.WAIFU_DEBUG === '1') {
  app.whenReady().then(() => {
    http.createServer(async (req, res) => {
      try {
        if (!win || win.isDestroyed()) { res.writeHead(503); res.end('no window'); return; }
        if (req.url.startsWith('/capture') && !req.url.startsWith('/capture-all')) {
          const img = await win.webContents.capturePage();
          res.writeHead(200, { 'Content-Type': 'image/png' });
          res.end(img.toPNG());
        } else if (req.url.startsWith('/eval') && req.method === 'POST') {
          let body = '';
          req.on('data', (d) => (body += d));
          req.on('end', async () => {
            try {
              const title = new URL(req.url, 'http://x').searchParams.get('title');
              const target = title ? BrowserWindow.getAllWindows().find((w) => w.getTitle().includes(title)) : win;
              if (!target) throw new Error(`no window titled "${title}"`);
              const out = await target.webContents.executeJavaScript(body, true);
              res.writeHead(200, { 'Content-Type': 'application/json' });
              res.end(JSON.stringify(out === undefined ? null : out));
            } catch (e) {
              res.writeHead(500);
              res.end(String(e));
            }
          });
        } else if (req.url.startsWith('/windows')) {
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify(BrowserWindow.getAllWindows().map((w) => ({ title: w.getTitle(), url: w.webContents.getURL(), bounds: w.getBounds(), visible: w.isVisible() }))));
        } else if (req.url.startsWith('/capture-all')) {
          const shots = [];
          for (const w of BrowserWindow.getAllWindows()) {
            const img = await w.webContents.capturePage();
            const file = path.join(DATA, 'logs', `capture-${w.id}.png`);
            fs.writeFileSync(file, img.toPNG());
            shots.push({ title: w.getTitle(), file });
          }
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify(shots));
        } else if (req.url.startsWith('/bounds')) {
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ bounds: win.getBounds(), visible: win.isVisible(), display: screen.getPrimaryDisplay().workArea }));
        } else { res.writeHead(404); res.end(); }
      } catch (e) { res.writeHead(500); res.end(String(e)); }
    }).listen(8799, '127.0.0.1');
  });
}

app.on('before-quit', () => { quitting = true; saveState(); });
app.on('will-quit', () => {
  globalShortcut.unregisterAll();
  clearInterval(cursorTimer);
  stopBackend();
});
app.on('window-all-closed', () => { if (quitting) app.quit(); });
