// Gapless sentence-by-sentence voice playback with per-frame lip-sync data.
const SENTENCE_GAP = 0.12;
const ENV_FPS = 60;

export class SpeechPlayer {
  constructor() {
    this.ctx = null;
    this.gain = null;
    this.items = [];
    this.turn = 0;
    this.nextStart = 0;
    this.turnEnded = new Set();
    this.onChunkStart = () => {};
    this.onIdle = () => {};
    this.volume = 1;
    this._idleSent = new Set();
  }

  ensure() {
    if (!this.ctx) {
      this.ctx = new AudioContext({ latencyHint: 'interactive' });
      this.gain = this.ctx.createGain();
      this.gain.gain.value = this.volume;
      // gentle warmth: tiny low-shelf boost so the voice is less thin on laptop speakers
      const shelf = this.ctx.createBiquadFilter();
      shelf.type = 'lowshelf';
      shelf.frequency.value = 220;
      shelf.gain.value = 2.5;
      this.gain.connect(shelf);
      shelf.connect(this.ctx.destination);
    }
    if (this.ctx.state === 'suspended') this.ctx.resume();
    return this.ctx;
  }

  // Soft two-note chime (used for reminders)
  chime() {
    const ctx = this.ensure();
    const t0 = ctx.currentTime + 0.02;
    [[1046.5, 0], [1318.5, 0.16], [1568, 0.32]].forEach(([f, dt]) => {
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      o.type = 'sine';
      o.frequency.value = f;
      g.gain.setValueAtTime(0, t0 + dt);
      g.gain.linearRampToValueAtTime(0.18 * this.volume, t0 + dt + 0.02);
      g.gain.exponentialRampToValueAtTime(0.001, t0 + dt + 0.9);
      o.connect(g);
      g.connect(ctx.destination);
      o.start(t0 + dt);
      o.stop(t0 + dt + 1);
    });
  }

  setVolume(v) {
    this.volume = v;
    if (this.gain) this.gain.gain.value = v;
  }

  get latency() {
    if (!this.ctx) return 0;
    return (this.ctx.outputLatency || 0) + (this.ctx.baseLatency || 0);
  }

  enqueue(header, pcm) {
    const ctx = this.ensure();
    if (header.turn < this.turn) return;
    if (header.turn > this.turn) {
      this.stop();
      this.turn = header.turn;
    }
    const f32 = new Float32Array(pcm.length);
    for (let i = 0; i < pcm.length; i++) f32[i] = pcm[i] / 32768;
    const buffer = ctx.createBuffer(1, f32.length, header.sample_rate || 24000);
    buffer.copyToChannel(f32, 0);
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(this.gain);
    const now = ctx.currentTime;
    const gap = this.items.length && this.nextStart > now ? SENTENCE_GAP : 0;
    const start = Math.max(now + 0.05, this.nextStart + gap);
    src.start(start);
    const item = { header, src, start, end: start + buffer.duration, started: false, vi: 0 };
    this.nextStart = item.end;
    this.items.push(item);
  }

  markTurnEnded(turn) {
    this.turnEnded.add(turn);
    if (!this.items.length) this._maybeIdle(turn);
  }

  _maybeIdle(turn) {
    if (this.turnEnded.has(turn) && !this._idleSent.has(turn)) {
      this._idleSent.add(turn);
      this.onIdle(turn);
    }
  }

  stop() {
    for (const it of this.items) {
      try { it.src.stop(); } catch {}
      try { it.src.disconnect(); } catch {}
    }
    this.items = [];
    this.nextStart = 0;
  }

  get speaking() {
    return this.items.length > 0;
  }

  // Called every animation frame. Returns lip-sync info for "now" (as heard, latency-compensated).
  frame() {
    if (!this.ctx || !this.items.length) return null;
    const t = this.ctx.currentTime - this.latency;
    // retire finished items
    while (this.items.length && this.items[0].end + 0.05 < t) {
      const done = this.items.shift();
      if (!this.items.length) this._maybeIdle(done.header.turn);
    }
    const it = this.items.find((x) => t >= x.start && t < x.end);
    if (!it) {
      return { speaking: this.items.length > 0, active: false, open: 0, form: 0, viseme: '-', env: 0 };
    }
    if (!it.started) {
      it.started = true;
      this.onChunkStart(it.header, it);
    }
    const local = t - it.start;
    const h = it.header;
    // envelope
    const env = h.envelope && h.envelope.length ? (h.envelope[Math.min(h.envelope.length - 1, Math.floor(local * ENV_FPS))] || 0) / 255 : 0.5;
    // viseme with coarticulation blend towards the next one
    const vis = h.visemes || [];
    let i = it.vi;
    while (i < vis.length - 1 && local >= vis[i][1]) i++;
    while (i > 0 && local < vis[i][0]) i--;
    it.vi = i;
    let viseme = '-', next = '-', blend = 0;
    if (vis.length) {
      const cur = vis[i];
      if (local >= cur[0] && local < cur[1]) {
        viseme = cur[2];
        const nxt = vis[i + 1];
        if (nxt) {
          const remain = cur[1] - local;
          if (remain < 0.04) { next = nxt[2]; blend = 1 - remain / 0.04; }
        }
      }
    }
    return { speaking: true, active: true, header: h, item: it, local, env, viseme, next, blend, duration: h.duration };
  }
}
