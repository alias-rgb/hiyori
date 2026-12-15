// Settings window logic: binds form controls to backend settings.
import { api, choiceGrid, getPath, patchFor, playPreview, toast } from './common.js';

let settings = {};
let options = {};
const desktop = window.desktop || null;

async function save(patch, note = 'Saved') {
  try {
    settings = await api('/api/settings', { method: 'POST', body: patch });
    toast(note, 1400);
  } catch (e) {
    toast('Could not save: ' + e.message);
  }
}

function fmt(input) {
  const v = Number(input.value);
  switch (input.dataset.fmt) {
    case 'x': return v.toFixed(2) + 'x';
    case 'hz': return Math.round(v) + ' Hz';
    case 'pitch': return (v > 0 ? '+' : '') + v.toFixed(2);
    case '%': return Math.round(v * 100) + '%';
    case 'ms': return (v / 1000).toFixed(2) + 's';
    case 'min': return v + ' min';
    case 'inv': return v <= 0.4 ? 'high' : v >= 0.65 ? 'low' : 'medium';
    default: return String(v);
  }
}

function bindInputs() {
  for (const el of document.querySelectorAll('[data-path]')) {
    const path = el.dataset.path;
    const val = getPath(settings, path);
    if (el.type === 'checkbox') el.checked = !!val;
    else if (val !== undefined && val !== null) el.value = val;
    const tag = el.parentElement.querySelector('.value-tag');
    if (tag) tag.textContent = fmt(el);
    const commit = () => {
      let v = el.type === 'checkbox' ? el.checked : el.value;
      if (el.type === 'range' || el.dataset.type === 'int') v = Number(v);
      if (el.dataset.type === 'int') v = Math.round(v);
      save(patchFor(path, v));
    };
    if (el.type === 'range') {
      el.addEventListener('input', () => { if (tag) tag.textContent = fmt(el); });
      el.addEventListener('change', commit);
    } else if (el.tagName === 'TEXTAREA' || el.type === 'text') {
      el.addEventListener('change', commit);
    } else {
      el.addEventListener('change', commit);
    }
  }
}

function parseVoice(spec) {
  const parts = String(spec || 'af_heart').split(',').map((s) => s.trim()).filter(Boolean).map((s) => {
    const [n, w] = s.split(':');
    return { n, w: w ? Number(w) : 100 };
  });
  const a = parts[0] || { n: 'af_heart', w: 100 };
  const b = parts[1] || { n: a.n, w: 0 };
  const total = a.w + b.w || 1;
  return { a: a.n, b: b.n, mix: Math.round((b.w / total) * 100) };
}

function voiceSpec() {
  const a = document.getElementById('voice-a').value;
  const b = document.getElementById('voice-b').value;
  const mix = Number(document.getElementById('voice-mix').value);
  if (a === b || mix === 0) return a;
  if (mix === 100) return b;
  return `${a}:${100 - mix},${b}:${mix}`;
}

function setupVoice() {
  const selA = document.getElementById('voice-a');
  const selB = document.getElementById('voice-b');
  for (const sel of [selA, selB]) {
    sel.innerHTML = Object.entries(options.voices).map(([k, d]) => `<option value="${k}">${d}</option>`).join('');
  }
  const v = parseVoice(settings.voice?.voice);
  selA.value = v.a;
  selB.value = v.b;
  const mix = document.getElementById('voice-mix');
  const mixV = document.getElementById('voice-mix-v');
  mix.value = v.mix;
  mixV.textContent = `${100 - v.mix}/${v.mix}`;
  mix.addEventListener('input', () => { mixV.textContent = `${100 - mix.value}/${mix.value}`; });
  const commit = () => save({ voice: { voice: voiceSpec() } }, 'Voice updated');
  selA.addEventListener('change', commit);
  selB.addEventListener('change', commit);
  mix.addEventListener('change', commit);

  const presetNames = Object.keys(options.voice_presets);
  const sameVoice = (p, v) => p.voice === v?.voice && !!p.style_on === !!v?.style_on &&
    (!p.style_on || (Number(p.style_f0) === Number(v.style_f0) && Number(p.style_formant) === Number(v.style_formant)));
  const current = presetNames.find((k) => sameVoice(options.voice_presets[k], settings.voice)) || null;
  const presetDesc = (p) => (p.style_on ? `young anime voice, ${Math.round(p.style_f0)} Hz` : 'plain voice') +
    ' · ' + p.voice.replace(/:\d+/g, '').replace(',', ' + ');
  choiceGrid(document.getElementById('voice-presets'), presetNames.map((k) => ({ value: k, title: k, desc: presetDesc(options.voice_presets[k]), play: true })),
    current, (k) => {
      const p = options.voice_presets[k];
      save({ voice: { voice: p.voice, speed: p.speed, pitch: p.pitch ?? 1, style_on: !!p.style_on, style_f0: p.style_f0,
        style_formant: p.style_formant, style_range: p.style_range } }, `Voice: ${k}`).then(() => {
        const vv = parseVoice(p.voice);
        selA.value = vv.a; selB.value = vv.b; mix.value = vv.mix; mixV.textContent = `${100 - vv.mix}/${vv.mix}`;
        bindValuesOnly();
      });
    }, (k, btn) => playPreview({ ...options.voice_presets[k], text: document.getElementById('voice-test').value }, btn));

  document.getElementById('voice-play').onclick = (e) => playPreview({
    ...settings.voice, voice: voiceSpec(), text: document.getElementById('voice-test').value,
  }, e.currentTarget);
}

function bindValuesOnly() {
  for (const el of document.querySelectorAll('[data-path]')) {
    const val = getPath(settings, el.dataset.path);
    if (el.type === 'checkbox') el.checked = !!val;
    else if (val !== undefined && val !== null) el.value = val;
    const tag = el.parentElement.querySelector('.value-tag');
    if (tag) tag.textContent = fmt(el);
  }
}

function setupChoices() {
  choiceGrid(document.getElementById('personality-choices'), Object.entries(options.personalities).map(([k, v]) => ({
    value: k, title: v.label, desc: v.description,
  })), settings.character?.personality, (v) => save({ character: { personality: v } }, 'Personality updated'));

  choiceGrid(document.getElementById('framing-choices'), [
    { value: 'close', title: 'Close-up', desc: 'Face and shoulders' },
    { value: 'upper', title: 'Upper body', desc: 'Recommended' },
    { value: 'full', title: 'Full body', desc: 'Head to toe' },
  ], settings.window?.framing || 'upper', (v) => save({ window: { framing: v } }, 'View updated'));

  const llm = document.getElementById('llm-model');
  llm.innerHTML = options.llm_models.map((m) => `<option value="${m.file}">${m.file} (${m.size_gb} GB)</option>`).join('');
}

// ------------------------------------------------------------------ memory
const stars = (n) => '★'.repeat(Math.max(1, Math.min(5, Math.round(n)))) + '☆'.repeat(5 - Math.max(1, Math.min(5, Math.round(n))));
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);

async function loadMemory() {
  const mem = await api('/api/memory');
  const rel = mem.relationship;
  const name = 'Hiyori';
  document.getElementById('stats').innerHTML = `
    <div class="stat"><div class="num">${rel.days_together}</div><div class="lbl">days together</div></div>
    <div class="stat"><div class="num">${rel.messages}</div><div class="lbl">messages from you</div></div>
    <div class="stat"><div class="num">${mem.facts.length}</div><div class="lbl">things ${esc(name)} remembers</div></div>
    <div class="stat"><div class="num">${Math.round(rel.affection)}</div><div class="lbl">affection</div><div class="heartbar"><i style="width:${Math.round(rel.affection)}%"></i></div></div>`;
  const facts = document.getElementById('facts');
  facts.innerHTML = mem.facts.length ? '' : '<p class="muted">Nothing yet. Talk to her and she will learn about you.</p>';
  for (const f of mem.facts) {
    const el = document.createElement('div');
    el.className = 'fact';
    el.innerHTML = `<span class="pill ${f.category === 'self' ? 'pink' : ''}">${f.category === 'self' ? 'about her' : 'about you'}</span>
      <span class="text">${esc(f.text)}</span><span class="stars">${stars(f.importance)}</span>
      <button class="small ghost edit">Edit</button><button class="small danger del">Forget</button>`;
    const text = el.querySelector('.text');
    el.querySelector('.edit').onclick = async (e) => {
      if (text.isContentEditable) {
        text.contentEditable = 'false';
        e.target.textContent = 'Edit';
        await api(`/api/memory/fact/${f.id}`, { method: 'PUT', body: { text: text.textContent.trim() } });
        toast('Memory updated');
      } else {
        text.contentEditable = 'true';
        text.focus();
        e.target.textContent = 'Save';
      }
    };
    el.querySelector('.del').onclick = async () => {
      await api(`/api/memory/fact/${f.id}`, { method: 'DELETE' });
      el.remove();
      toast('Forgotten');
    };
    facts.appendChild(el);
  }
  const rem = document.getElementById('reminders');
  rem.innerHTML = mem.reminders.length ? '' : '<p class="muted">No pending reminders. Ask her: "remind me in 30 minutes to stretch".</p>';
  for (const r of mem.reminders) {
    const el = document.createElement('div');
    el.className = 'fact';
    el.innerHTML = `<span class="pill green">${new Date(r.due * 1000).toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' })}</span><span class="text">${esc(r.text)}</span><button class="small danger">Cancel</button>`;
    el.querySelector('button').onclick = async () => { await api(`/api/reminder/${r.id}`, { method: 'DELETE' }); el.remove(); };
    rem.appendChild(el);
  }
  const sums = document.getElementById('summaries');
  sums.innerHTML = mem.summaries.length ? mem.summaries.slice().reverse().map((s) => `<div class="summary">${esc(s.text)}</div>`).join('') : '<p class="muted">Her diary fills up as you talk more.</p>';
}

function setupMemory() {
  document.getElementById('refresh-mem').onclick = loadMemory;
  document.getElementById('add-fact').onclick = async () => {
    const input = document.getElementById('new-fact');
    const text = input.value.trim();
    if (!text) return;
    const userName = settings.user_name || 'User';
    const fact = /^(i|my|i'm|im)\b/i.test(text) ? `${userName} said: ${text}` : text;
    await api('/api/memory/fact', { method: 'POST', body: { text: fact, importance: 4 } });
    input.value = '';
    toast('She will remember that');
    loadMemory();
  };
  document.getElementById('clear-history').onclick = async () => {
    if (!confirm('Clear the whole chat history? Learned facts are kept.')) return;
    await api('/api/history', { method: 'DELETE' });
    toast('Chat history cleared');
    loadMemory();
  };
  // Electron has no window.prompt(), so the typed confirmation lives in our own dialog
  const wipeDialog = document.getElementById('wipe-dialog');
  const phrase = document.getElementById('wipe-phrase');
  const wipeGo = document.getElementById('wipe-confirm');
  document.getElementById('wipe').onclick = () => {
    phrase.value = '';
    wipeGo.disabled = true;
    wipeDialog.showModal();
    phrase.focus();
  };
  phrase.oninput = () => { wipeGo.disabled = phrase.value.trim().toLowerCase() !== 'forget everything'; };
  phrase.onkeydown = (e) => { if (e.key === 'Enter' && !wipeGo.disabled) wipeGo.click(); };
  document.getElementById('wipe-cancel').onclick = () => wipeDialog.close();
  wipeGo.onclick = async () => {
    wipeGo.disabled = true;
    try {
      await api('/api/memory/wipe', { method: 'POST', body: { confirm: 'forget everything' } });
      wipeDialog.close();
      toast('All memories erased. She will meet you again next time she starts.');
      loadMemory();
    } catch (e) {
      toast('Could not erase memories: ' + e.message);
      wipeGo.disabled = false;
    }
  };
}

// Which parts of her run on the GPU and which on the CPU
async function loadDevices() {
  try {
    const d = await api('/api/devices');
    const where = (v) => (v === 'gpu' ? '<b>GPU</b>' : v === 'gpu+cpu' ? '<b>GPU + CPU</b> (not all of it fit on the GPU)' : '<b>CPU</b>');
    const mem = d.gpu ? `${esc(d.gpu.name)}: ${(d.gpu.used / 1024).toFixed(1)} of ${(d.gpu.total / 1024).toFixed(1)} GB of GPU memory in use`
      : 'No NVIDIA GPU found.';
    document.getElementById('devices').innerHTML = `
      <div>Her brain (${esc(d.llm_model || 'language model')}): ${where(d.llm)}</div>
      <div>Her voice: ${where(d.tts)}</div>
      <div class="hint" style="margin-top:6px">${mem}</div>`;
  } catch { /* ignore */ }
}

async function loadStatus() {
  try {
    const h = await api('/api/health');
    const s = h.status;
    document.getElementById('status').innerHTML = `Mind (LLM): <b>${s.llm}</b> · Voice: <b>${s.tts}</b> · Version ${h.version}` +
      (s.error ? `<br><span style="color:#e2486f">${esc(s.error)}</span>` : '') +
      '<br>Logs: <code>data/logs/backend.log</code> and <code>data/logs/llama-server.log</code>';
  } catch { /* ignore */ }
}

// -------------------------------------------------------------------- tabs
for (const btn of document.querySelectorAll('#nav button')) {
  btn.onclick = () => {
    for (const b of document.querySelectorAll('#nav button')) b.classList.toggle('active', b === btn);
    for (const p of document.querySelectorAll('.panel')) p.classList.toggle('active', p.id === 'tab-' + btn.dataset.tab);
    if (btn.dataset.tab === 'memory') loadMemory();
    if (btn.dataset.tab === 'about') loadStatus();
    history.replaceState(null, '', '#' + btn.dataset.tab);
  };
}

async function init() {
  [settings, options] = await Promise.all([api('/api/settings'), api('/api/options')]);
  setupChoices();
  bindInputs();
  loadDevices();
  setupVoice();
  setupMemory();
  const startup = document.getElementById('startup');
  if (desktop) {
    startup.checked = await desktop.getStartup();
    startup.onchange = async () => { startup.checked = await desktop.setStartup(startup.checked); toast(startup.checked ? 'She will start with Windows' : 'Autostart off'); };
  } else {
    startup.disabled = true;
  }
  const openHash = () => {
    const tab = location.hash.slice(1);
    if (tab) document.querySelector(`#nav button[data-tab="${tab}"]`)?.click();
  };
  window.addEventListener('hashchange', openHash);
  openHash();
}

init().catch((e) => toast('Backend not reachable: ' + e.message, 5000));
