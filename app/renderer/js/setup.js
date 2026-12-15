// First-run wizard.
import { api, choiceGrid, playPreview, toast } from './common.js';

const state = {
  user_name: '',
  user_pronouns: '',
  character: { personality: 'sweet', relationship: 'girlfriend' },
  voice: null,
};
let step = 0;
const steps = [...document.querySelectorAll('.step')];
const bars = [...document.querySelectorAll('.steps i')];

async function init() {
  const [opts, settings] = await Promise.all([api('/api/options'), api('/api/settings')]);
  state.user_name = settings.user_name || '';
  Object.assign(state.character, settings.character || {});
  document.getElementById('user-name').value = state.user_name;

  choiceGrid(document.getElementById('personalities'), Object.entries(opts.personalities).map(([k, v]) => ({
    value: k, title: v.label, desc: v.description,
  })), state.character.personality, (v) => {
    state.character.personality = v;
    const preset = opts.voice_presets[opts.personalities[v].voice];
    if (preset) { state.voice = { ...preset }; markVoice(opts.personalities[v].voice); }
  });

  const relLabels = { girlfriend: 'Girlfriend', best_friend: 'Best friends', crush: 'She has a crush on you' };
  choiceGrid(document.getElementById('relationships'), Object.keys(opts.relationships).map((k) => ({
    value: k, title: relLabels[k] || k, desc: '',
  })), state.character.relationship || 'girlfriend', (v) => { state.character.relationship = v; });

  const presetDesc = {
    'Sweet imouto': 'Cute and sweet little-sister voice', 'Bright imouto': 'High, clear and cheerful',
    'Genki imouto': 'Bouncy and super expressive', 'Soft imouto': 'Gentle, shy and young',
    'Young Heart': 'Natural English voice, made younger', 'Grown-up sweet': 'Warm adult voice',
    'Grown-up elegant': 'Refined adult voice', Natural: 'Plain, most natural adult voice',
  };
  choiceGrid(document.getElementById('voices'), Object.entries(opts.voice_presets).map(([k]) => ({
    value: k, title: k, desc: presetDesc[k] || '', play: true,
  })), 'Young Heart', (v) => { state.voice = { ...opts.voice_presets[v] }; }, (v, btn) => {
    playPreview({ ...opts.voice_presets[v], text: `Hi${state.user_name ? ' ' + state.user_name : ''}! I'm Hiyori. Is this voice okay?` }, btn);
  });
  state.voice = { ...opts.voice_presets['Young Heart'] };

  function markVoice(name) {
    for (const el of document.querySelectorAll('#voices .choice')) el.classList.toggle('selected', el.dataset.value === name);
  }
}

function go(n) {
  step = Math.max(0, Math.min(steps.length - 1, n));
  steps.forEach((s, i) => s.classList.toggle('active', i === step));
  bars.forEach((b, i) => b.classList.toggle('on', i <= step));
  document.getElementById('back').disabled = step === 0;
  document.getElementById('next').textContent = step === steps.length - 1 ? 'Meet her!' : 'Next';
}

document.getElementById('back').onclick = () => go(step - 1);
document.getElementById('next').onclick = async () => {
  if (step === 0) {
    state.user_name = document.getElementById('user-name').value.trim();
    state.user_pronouns = document.getElementById('user-pronouns').value;
    if (!state.user_name) { toast('Tell her your name first!'); document.getElementById('user-name').focus(); return; }
  }
  if (step < steps.length - 1) { go(step + 1); return; }
  const btn = document.getElementById('next');
  btn.disabled = true;
  btn.textContent = 'Saving...';
  try {
    await api('/api/setup', { method: 'POST', body: state });
    toast('All set! Go say hi to her.');
    setTimeout(() => { if (window.desktop) window.desktop.closeSelf(); else location.href = '/'; }, 900);
  } catch (e) {
    toast('Could not save: ' + e.message);
    btn.disabled = false;
    btn.textContent = 'Meet her!';
  }
};
document.getElementById('user-name').addEventListener('keydown', (e) => { if (e.key === 'Enter') document.getElementById('next').click(); });

init().catch((e) => toast('Backend not reachable: ' + e.message));
