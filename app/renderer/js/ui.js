// DOM UI: speech bubble with karaoke subtitles, user echo, status chip, toasts, history panel.
const $ = (id) => document.getElementById(id);
const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);

export class Bubble {
  constructor(view) {
    this.view = view;
    this.el = $('bubble');
    this.textEl = $('bubble-text');
    this.turn = -1;
    this.sentences = [];   // {item, words:[{el, t}]}
    this.hideTimer = null;
    this.enabled = true;
    this.typing = null;
  }

  show() {
    clearTimeout(this.hideTimer);
    this.el.classList.remove('hidden', 'fading');
  }

  beginTurn(turn) {
    if (turn === this.turn) return;
    this.turn = turn;
    this.sentences = [];
    this.textEl.innerHTML = '';
    if (this.typing) { clearInterval(this.typing); this.typing = null; }
  }

  _trim() {
    // keep the bubble compact: drop the oldest sentences beyond ~260 characters
    while (this.textEl.textContent.length > 260 && this.textEl.children.length > 1) {
      const first = this.textEl.firstElementChild;
      const s = this.sentences.find((x) => x.root === first);
      if (s && s.words.some((w) => !w.el.classList.contains('on'))) break;
      first.remove();
      if (s) this.sentences.splice(this.sentences.indexOf(s), 1);
    }
  }

  // Voice chunk started: add its sentence, revealed word by word in sync with the audio
  addSpoken(header, item) {
    if (!this.enabled || !header.text) return;
    if (header.turn !== this.turn) this.beginTurn(header.turn);
    this.show();
    const root = document.createElement('span');
    const times = header.words || [];
    const list = [];
    const words = header.text.split(/\s+/).filter(Boolean);
    const total = header.text.length || 1;
    let charPos = 0;
    words.forEach((w, i) => {
      const el = document.createElement('span');
      el.className = 'w';
      el.textContent = w + ' ';
      root.appendChild(el);
      const t = times.length === words.length ? times[i] : (charPos / total) * (header.duration || 1) * 0.92;
      charPos += w.length + 1;
      list.push({ el, t });
    });
    this.textEl.appendChild(root);
    this.sentences.push({ item, root, words: list });
    this._trim();
    this.textEl.scrollTop = this.textEl.scrollHeight;
  }

  // Text-only line (voice off): typewriter reveal
  addText(turn, text) {
    if (!this.enabled || !text) return;
    if (turn !== this.turn) this.beginTurn(turn);
    this.show();
    const root = document.createElement('span');
    const parts = text.split(/\s+/).filter(Boolean).map((w) => w + ' ');
    const list = parts.map((w) => {
      const el = document.createElement('span');
      el.className = 'w';
      el.textContent = w;
      root.appendChild(el);
      return el;
    });
    this.textEl.appendChild(root);
    let i = 0;
    const iv = setInterval(() => {
      if (i >= list.length) { clearInterval(iv); return; }
      list[i++].classList.add('on');
      this.textEl.scrollTop = this.textEl.scrollHeight;
    }, 55);
    this._trim();
  }

  reveal(frame) {
    if (!frame || !frame.item) return;
    const s = this.sentences.find((x) => x.item === frame.item);
    if (!s) return;
    for (const w of s.words) if (frame.local >= w.t - 0.03) w.el.classList.add('on');
    // earlier sentences are fully shown
    for (const o of this.sentences) {
      if (o === s) break;
      for (const w of o.words) w.el.classList.add('on');
    }
  }

  revealAll() {
    for (const s of this.sentences) for (const w of s.words) w.el.classList.add('on');
  }

  hideLater(ms = 4500) {
    clearTimeout(this.hideTimer);
    const len = this.textEl.textContent.length;
    this.hideTimer = setTimeout(() => {
      this.revealAll();
      this.el.classList.add('fading');
      setTimeout(() => this.el.classList.add('hidden'), 450);
    }, ms + Math.min(6000, len * 25));
  }

  hideNow() {
    clearTimeout(this.hideTimer);
    this.el.classList.add('hidden');
  }

  positionTail() {
    if (this.el.classList.contains('hidden')) return;
    const h = this.view.head();
    const r = this.el.getBoundingClientRect();
    const x = Math.max(24, Math.min(r.width - 24, h.x - r.left));
    this.el.style.setProperty('--tail-x', x + 'px');
  }
}

export class UI {
  constructor(view) {
    this.view = view;
    this.bubble = new Bubble(view);
    this.chip = $('status-chip');
    this.chipText = $('status-text');
    this.echo = $('user-echo');
    this.toasts = $('toasts');
    this.history = $('history');
    this.historyList = $('history-list');
    this.toolbar = $('toolbar');
    this.form = $('chat-form');
    this.input = $('chat-input');
    this.boot = $('boot');
    this._echoTimer = null;
    this._toolbarTimer = null;
    this.charName = 'Hiyori';
    $('history-close').onclick = () => this.toggleHistory(false);
  }

  bootStatus(status, ready) {
    if (ready) {
      this.boot.classList.add('done');
      document.body.classList.remove('booting');
      return;
    }
    this.boot.classList.remove('done');
    const names = { llm: 'mind', tts: 'voice' };
    const parts = Object.entries(names).map(([k, n]) => `${n}: ${status?.[k] || 'pending'}`);
    $('boot-text').textContent = status?.llm === 'error' ? 'She could not wake up...' : 'Waking her up...';
    $('boot-detail').textContent = status?.error ? status.error.slice(0, 400) : parts.join('  ·  ');
  }

  setChip(kind, text) {
    if (!kind) { this.chip.classList.add('hidden'); return; }
    this.chip.className = '';
    this.chip.classList.add(kind);
    this.chipText.textContent = text;
  }


  showEcho(text) {
    clearTimeout(this._echoTimer);
    this.echo.textContent = text;
    this.echo.classList.remove('hidden', 'fading');
    this._echoTimer = setTimeout(() => {
      this.echo.classList.add('fading');
      setTimeout(() => this.echo.classList.add('hidden'), 600);
    }, 3500 + Math.min(4000, text.length * 40));
  }

  toast(text, kind = '', ms = 3200) {
    const el = document.createElement('div');
    el.className = 'toast ' + kind;
    el.textContent = text;
    this.toasts.appendChild(el);
    setTimeout(() => el.remove(), ms);
  }

  showToolbar() {
    this.toolbar.classList.remove('hidden');
    clearTimeout(this._toolbarTimer);
    this._toolbarTimer = setTimeout(() => this.toolbar.classList.add('hidden'), 3000);
  }

  openChat(prefill = '') {
    this.form.classList.remove('hidden');
    if (prefill) this.input.value += prefill;
    this.input.focus();
    this.autosize();
  }

  closeChat() {
    this.form.classList.add('hidden');
    this.input.blur();
  }

  autosize() {
    this.input.style.height = 'auto';
    this.input.style.height = Math.min(120, this.input.scrollHeight) + 'px';
  }

  async toggleHistory(force) {
    const open = force ?? this.history.classList.contains('hidden');
    this.history.classList.toggle('hidden', !open);
    if (!open) return;
    this.historyList.innerHTML = '<div class="day-sep">loading...</div>';
    try {
      const rows = await (await fetch('/api/history?limit=150')).json();
      this.historyList.innerHTML = '';
      let lastDay = '';
      for (const r of rows) {
        if (r.kind === 'touch') continue;
        const d = new Date(r.ts * 1000);
        const day = d.toLocaleDateString(undefined, { weekday: 'long', month: 'short', day: 'numeric' });
        if (day !== lastDay) {
          lastDay = day;
          const sep = document.createElement('div');
          sep.className = 'day-sep';
          sep.textContent = day;
          this.historyList.appendChild(sep);
        }
        const el = document.createElement('div');
        el.className = 'msg ' + (r.role === 'user' ? 'user' : 'assistant');
        el.innerHTML = esc(r.text) + `<span class="meta">${d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}</span>`;
        this.historyList.appendChild(el);
      }
      if (!rows.length) this.historyList.innerHTML = '<div class="day-sep">No memories yet. Say hi!</div>';
      this.historyList.scrollTop = this.historyList.scrollHeight;
    } catch {
      this.historyList.innerHTML = '<div class="day-sep">Could not load history</div>';
    }
  }

  isOverUI(x, y) {
    const el = document.elementFromPoint(x, y);
    return !!(el && el.closest('.ui'));
  }
}
