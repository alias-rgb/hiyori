// Companion window bootstrap: wires backend events, voice, animation and interactions (chat is typed).
import { Ambient } from './ambient.js';
import { Animator } from './animator.js';
import { Effects } from './effects.js';
import { Link } from './link.js';
import { ModelView } from './live2d.js';
import { SpeechPlayer } from './speech.js';
import { UI } from './ui.js';

const desktop = window.desktop || null;
if (!desktop) document.body.classList.add('browser-preview');

const view = new ModelView(document.getElementById('canvas'));
const ambientFx = new Ambient(document.getElementById('ambient'), view);
const ui = new UI(view);
const speech = new SpeechPlayer();
const link = new Link(`ws://${location.host}/ws`);
let animator = null;
let effects = null;
let settings = null;
let currentTurn = 0;
let state = 'idle';
let ambient = 'awake';
let loadingModel = null;

window.__companion = { view, ui, speech, link, get animator() { return animator; } };

// ------------------------------------------------------------------ model
function loadModel() {
  if (!loadingModel) {
    loadingModel = (async () => {
      try {
        await view.load();
      } catch (e) {
        console.error('model load failed', e);
        ui.toast("Couldn't load Hiyori's model", 'error');
        loadingModel = null;   // try again on the next settings update
        return;
      }
      animator = new Animator(view);
      effects = new Effects(document.getElementById('fx-layer'), view);
      animator.onEmotionFx = (name) => effects.emotion(name);
      applyDisplay();
    })();
  }
  return loadingModel;
}

function applyDisplay() {
  if (!settings) return;
  const w = settings.window || {};
  view.setFraming(w.framing || 'upper', 1);
  ui.bubble.enabled = settings.behavior?.subtitles !== false;
  ambientFx.set(settings.window?.particles || 'auto');
  speech.setVolume(Number(settings.voice?.volume ?? 1));
}

async function applySettings(s) {
  settings = s;
  await loadModel();
  applyDisplay();
  if (desktop) desktop.settingsChanged(s);
}

// --------------------------------------------------------------- backend
link.on('hello', async (m) => {
  await applySettings(m.settings);
  ui.bootStatus(m.status, m.ready);
  setState(m.state);
  link.send({ type: 'client_ready' });
  if (!m.settings.setup_done) openSetup();
});
link.on('status', (m) => ui.bootStatus(m.status, m.ready));
link.on('settings', (m) => applySettings(m.settings));
link.on('state', (m) => setState(m.state));
link.on('close', () => ui.bootStatus({ llm: 'reconnecting', tts: '' }, false));

link.on('turn_start', (m) => {
  if (m.turn > currentTurn) {
    if (speech.turn && speech.turn < m.turn) speech.stop();
    currentTurn = m.turn;
  }
});
link.on('audio', ({ header, pcm }) => {
  if (header.turn < currentTurn) return;
  speech.enqueue(header, pcm);
});
link.on('say', (m) => {
  if (m.turn < currentTurn) return;
  animator && animator.setEmotion(m.emotion);
  ui.bubble.addText(m.turn, m.text);
  ui.bubble.hideLater(3000);
  textGesture(m.text);
});
link.on('turn_end', (m) => {
  speech.markTurnEnded(m.turn);
  if (!speech.speaking) ui.bubble.hideLater(3000);
});
link.on('interrupt', () => {
  speech.stop();
  ui.bubble.revealAll();
  ui.bubble.hideLater(1500);
});
link.on('user_message', (m) => ui.showEcho(m.text));
link.on('ambient', (m) => {
  ambient = m.state;
  if (animator) animator.setMode(m.state === 'sleep' ? 'sleep' : modeFor(state));
});
link.on('reminder_set', (m) => {
  const t = new Date(m.due * 1000).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
  ui.toast(`Reminder set for ${t}: ${m.text}`);
});
link.on('reminder_due', (m) => {
  speech.chime();
  ui.toast(m.text === 'timer is done' ? 'Timer finished!' : `Reminder: ${m.text}`, '', 8000);
  if (desktop) desktop.flash(m.text === 'timer is done' ? 'Your timer is done!' : `Reminder: ${m.text}`);
});
link.on('memory_updated', (m) => { if (m.added) ui.toast(m.added === 1 ? 'She will remember that' : `She will remember ${m.added} new things`, '', 2500); });
link.on('error', (m) => { ui.toast(m.message || 'Something went wrong', 'error', 6000); setState('idle'); });

function modeFor(s) {
  return s === 'thinking' ? 'thinking' : s === 'speaking' ? 'speaking' : 'idle';
}

function setState(s) {
  state = s;
  if (!animator) return;
  if (ambient === 'sleep' && s === 'idle') { animator.setMode('sleep'); }
  else animator.setMode(modeFor(s));
  if (s === 'thinking') ui.setChip('thinking', `${ui.charName} is thinking...`);
  else if (s === 'speaking' || s === 'idle') ui.setChip(null);
}

// ---------------------------------------------------------------- speech
let lastBodyMotion = 0;
function bodyLanguage(emotion) {
  const m = view.profile?.emotionMotions?.[emotion];
  if (!m || !view.model || performance.now() - lastBodyMotion < 6000) return;
  lastBodyMotion = performance.now();
  view.model.motion(m[0], m[1], 2);
}

speech.onChunkStart = (header) => {
  if (animator) {
    const changed = animator.emotion !== header.emotion;
    animator.setEmotion(header.emotion);
    animator.holdEmotion(header.duration + 4);
    if (changed && Math.random() < 0.7) bodyLanguage(header.emotion);
  }
  ui.bubble.addSpoken(header, speech.items.find((x) => x.header === header));
  link.send({ type: 'playback', turn: header.turn, seq: header.seq, event: 'start' });
  textGesture(header.text);
};
speech.onIdle = (turn) => {
  link.send({ type: 'playback_idle', turn });
  ui.bubble.hideLater(3500);
};

function textGesture(text) {
  if (!animator || !text) return;
  const t = text.trim().toLowerCase();
  if (/^(yes|yeah|yep|sure|of course|okay|ok|mhm|right|exactly|definitely)\b/.test(t) || /^(うん|はい|そうそう|もちろん|いいよ|だよね)/.test(t)) animator.trigger('nod', 0.8);
  else if (/^(no|nope|nah|not really|never)\b/.test(t) || /^(ううん|いや|違う|ちがう|だめ|ダメ)/.test(t)) animator.trigger('shake', 0.7);
  else if (/[?？]$/.test(t) && Math.random() < 0.55) animator.trigger(Math.random() < 0.5 ? 'tilt' : 'tiltOther', 0.6);
}

// ------------------------------------------------------- adaptive frame rate
// Full 60 fps only while she talks, listens or is being touched; calmer rates save laptop battery.
let lastInteraction = performance.now();
function targetFps() {
  if (speech.speaking || state === 'thinking' || press) return 60;
  if (ambient === 'sleep') return 20;
  if (performance.now() - lastInteraction < 4000) return 60;
  return 30;
}
setInterval(() => {
  const fps = targetFps();
  if (view.app.ticker.maxFPS !== fps) view.app.ticker.maxFPS = fps;
}, 250);
window.addEventListener('pointermove', () => { lastInteraction = performance.now(); }, { passive: true });
document.addEventListener('visibilitychange', () => {
  if (document.hidden) view.app.ticker.stop();
  else view.app.ticker.start();
});

// -------------------------------------------------------------- per frame
view.app.ticker.add(() => {
  const f = speech.frame();
  if (animator) animator.setSpeech(f && f.active ? f : null);
  if (f && f.active) ui.bubble.reveal(f);
  ui.bubble.positionTail();
  if (ambient === 'sleep' && state === 'idle' && effects) effects.zzz();
});

// ------------------------------------------------------------- the mouse
let press = null;
let pointer = { x: -1, y: -1 };
let interactive = true;

async function updateInteractivity(x, y) {
  if (!desktop) return;
  let over = ui.isOverUI(x, y) || !!press;
  if (!over && view.model) over = await view.hitTest(x, y);
  if (over !== interactive) {
    interactive = over;
    desktop.setIgnoreMouse(!over);
  }
  if (over && view.model && !ui.isOverUI(x, y)) ui.showToolbar();
}

if (desktop) {
  desktop.onCursor(({ x, y, inside }) => {
    pointer = { x, y };
    if (inside) lastInteraction = performance.now();
    if (animator) animator.setCursor(x, y);
    if (inside) updateInteractivity(x, y);
    else if (interactive && !press) { interactive = false; desktop.setIgnoreMouse(true); }
  });
}

window.addEventListener('mousemove', (e) => {
  if (!desktop && animator) animator.setCursor(e.clientX, e.clientY);
  if (!desktop && view.model) view.hitTest(e.clientX, e.clientY).then((hit) => { if (hit) ui.showToolbar(); });
  link.send({ type: 'activity' });
}, { passive: true });

const stage = document.getElementById('stage');
stage.addEventListener('pointerdown', async (e) => {
  if (e.button !== 0) return;
  const hit = await view.hitTest(e.clientX, e.clientY);
  if (!hit) return;
  speech.ensure();
  const zone = view.zoneAt(e.clientX, e.clientY);
  press = { zone, x: e.clientX, y: e.clientY, sx: e.screenX, sy: e.screenY, t: performance.now(), moved: 0, lastX: e.clientX, patTime: 0, dragging: false, patSent: false };
  stage.setPointerCapture(e.pointerId);
});

stage.addEventListener('pointermove', (e) => {
  if (!press) return;
  const dx = e.clientX - press.lastX;
  press.moved += Math.abs(dx) + Math.abs(e.movementY || 0);
  press.lastX = e.clientX;
  if (press.zone === 'head') {
    if (press.moved > 8 && animator) {
      animator.setPat(true, Math.sign(dx) * 0.8);
      press.patTime = performance.now() - press.t;
      if (press.patTime > 1400 && !press.patSent) {
        press.patSent = true;
        effects && effects.hearts(3);
        link.send({ type: 'touch', area: 'head', kind: 'pat' });
      }
    }
  } else if (!press.dragging && Math.hypot(e.clientX - press.x, e.clientY - press.y) > 6) {
    press.dragging = true;
    if (desktop) desktop.startDrag();
  }
  if (press.dragging && !desktop) { /* browser preview: no window to move */ }
});

function endPress(e) {
  if (!press) return;
  const p = press;
  press = null;
  if (animator) animator.setPat(false);
  if (p.dragging) {
    if (desktop) desktop.endDrag();
    return;
  }
  if (p.zone === 'head' && p.moved > 8) return; // it was a pat
  // a click: poke
  if (animator) animator.poke(p.zone);
  if (p.zone === 'body' && view.profile?.tapMotion && view.model) {
    const [group] = view.profile.tapMotion;
    const count = view.model.internalModel.motionManager.definitions[group]?.length || 0;
    if (count) view.model.motion(group, Math.floor(Math.random() * count), 3);
  }
  link.send({ type: 'touch', area: p.zone, kind: 'poke' });
  try { stage.releasePointerCapture(e.pointerId); } catch {}
}
stage.addEventListener('pointerup', endPress);
stage.addEventListener('pointercancel', endPress);

stage.addEventListener('contextmenu', async (e) => {
  e.preventDefault();
  if (desktop) desktop.contextMenu({ framing: settings?.window?.framing || 'upper' });
});

window.addEventListener('wheel', (e) => {
  if (!e.ctrlKey) return;
  e.preventDefault();
  if (desktop) desktop.resizeBy(e.deltaY < 0 ? 1.06 : 1 / 1.06);
}, { passive: false });

// ------------------------------------------------------------ toolbar & chat
document.getElementById('btn-chat').onclick = () => ui.openChat();
document.getElementById('btn-history').onclick = () => ui.toggleHistory();
document.getElementById('btn-settings').onclick = () => openSettings();
document.getElementById('btn-hide').onclick = () => (desktop ? desktop.hide() : null);


const form = document.getElementById('chat-form');
form.addEventListener('submit', (e) => {
  e.preventDefault();
  const text = ui.input.value.trim();
  if (!text) return;
  speech.ensure();
  link.send({ type: 'chat', text });
  ui.input.value = '';
  ui.autosize();
});
ui.input.addEventListener('input', () => ui.autosize());
ui.input.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
  if (e.key === 'Escape') ui.closeChat();
});

window.addEventListener('keydown', (e) => {
  if (document.activeElement === ui.input) return;
  if (e.key === 'Escape') { ui.toggleHistory(false); ui.closeChat(); return; }
  if (e.key.length === 1 && !e.ctrlKey && !e.altKey && !e.metaKey) ui.openChat();   // just start typing to chat
});

// ---------------------------------------------------------- desktop glue
function openSettings(tab = '') {
  if (desktop) desktop.openSettings(tab);
  else window.open('/settings.html' + (tab ? '#' + tab : ''), '_blank');
}
function openSetup() {
  if (desktop) desktop.openSetup();
  else ui.toast('First time? Open /setup.html to introduce yourself.', '', 8000);
}

if (desktop) {
  desktop.onHotkey((name) => {
    if (name === 'chat') ui.openChat();
    else if (name === 'interrupt') link.send({ type: 'interrupt' });
  });
  desktop.onMenu((action, value) => {
    if (action === 'chat') ui.openChat();
    else if (action === 'history') ui.toggleHistory(true);
    else if (action === 'framing') fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ window: { framing: value } }) });
    else if (action === 'interrupt') link.send({ type: 'interrupt' });
  });
}

// keep the AudioContext unlocked on first interaction (browser autoplay policy)
window.addEventListener('pointerdown', () => speech.ensure(), { once: true });
window.addEventListener('keydown', () => speech.ensure(), { once: true });
