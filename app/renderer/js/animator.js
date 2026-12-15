// Procedural animation director: expressions, gaze, blinking, lip sync, gestures, idle life.
const TAU = Math.PI * 2;
const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const lerp = (a, b, t) => a + (b - a) * t;
const damp = (cur, target, rate, dt) => cur + (target - cur) * (1 - Math.exp(-rate * dt));
const rand = (a, b) => a + Math.random() * (b - a);
const smooth = (e0, e1, x) => { const t = clamp((x - e0) / (e1 - e0), 0, 1); return t * t * (3 - 2 * t); };
const envelope = (p, a = 0.15, r = 0.3) => smooth(0, a, p) * (1 - smooth(1 - r, 1, p));

class Wobble {
  constructor(speed = 1) {
    this.parts = [0, 1, 2].map((i) => ({ f: speed * rand(0.55, 1.45) * (0.35 + i * 0.41), p: rand(0, TAU), a: 1 / (i + 1) }));
    this.norm = this.parts.reduce((s, x) => s + x.a, 0);
  }
  at(t) {
    let v = 0;
    for (const x of this.parts) v += x.a * Math.sin(x.f * t + x.p);
    return v / this.norm;
  }
}

class Spring {
  constructor(freq = 3, zeta = 0.85) { this.x = 0; this.v = 0; this.w = TAU * freq; this.z = zeta; }
  update(target, dt) {
    const steps = Math.max(1, Math.ceil(dt / (1 / 120)));
    const h = dt / steps;
    for (let i = 0; i < steps; i++) {
      const a = this.w * this.w * (target - this.x) - 2 * this.z * this.w * this.v;
      this.v += a * h;
      this.x += this.v * h;
    }
    return this.x;
  }
}

const NEUTRAL = {
  eyeOpen: 1, eyeSmile: 0, browY: 0, browAngle: 0, browForm: 0, browX: 0, mouthForm: 0.3, mouthOpen: 0,
  cheek: 0, headX: 0, headY: 0, headZ: 0, bodyY: 0, gx: 0, gy: 0, gazeAway: 0,
};

export const EXPRESSIONS = {
  neutral: {},
  happy: { eyeSmile: 0.5, mouthForm: 1, browY: 0.3, cheek: 0.12, headY: 2 },
  laugh: { eyeOpen: 0, eyeSmile: 1, mouthForm: 1, mouthOpen: 0.42, browY: 0.4, cheek: 0.35, headY: 4 },
  excited: { eyeOpen: 1.12, eyeSmile: 0.15, mouthForm: 1, mouthOpen: 0.28, browY: 0.7, cheek: 0.3, headY: 4 },
  love: { eyeOpen: 0.78, eyeSmile: 0.65, mouthForm: 0.85, browY: 0.15, browAngle: 0.35, cheek: 0.9, headZ: 6, headY: 1 },
  shy: { eyeOpen: 0.7, eyeSmile: 0.25, mouthForm: 0.2, browY: -0.1, browAngle: 0.6, cheek: 1, gazeAway: 0.85, headY: -6, headZ: 7 },
  sad: { eyeOpen: 0.66, mouthForm: -0.9, browY: -0.3, browAngle: 0.85, browForm: -0.5, headY: -8, gy: -0.3 },
  worried: { eyeOpen: 0.92, mouthForm: -0.55, browY: 0.2, browAngle: 0.75, browForm: -0.3, headY: -2 },
  surprised: { eyeOpen: 1.28, mouthForm: -0.1, mouthOpen: 0.5, browY: 1, headY: 5 },
  angry: { eyeOpen: 0.8, mouthForm: -1, browY: -0.6, browAngle: -0.95, browForm: -1, cheek: 0.25, headY: -3 },
  pout: { eyeOpen: 0.78, mouthForm: -0.7, browY: -0.35, browAngle: -0.55, browForm: -0.5, cheek: 0.65, gazeAway: 0.6, headZ: -6 },
  smug: { eyeOpen: 0.62, eyeSmile: 0.35, mouthForm: 0.95, browY: 0.15, browAngle: -0.3, headY: 3, headZ: -5 },
  thinking: { eyeOpen: 0.88, mouthForm: -0.25, browY: 0.3, browAngle: 0.35, gx: 0.5, gy: 0.55, headZ: 7 },
  sleepy: { eyeOpen: 0.36, mouthForm: 0.1, browY: -0.25, headY: -5, headZ: 4 },
};

// [mouth open, mouth form] per viseme; anime mouths flap clearly, so shapes are a bit exaggerated
const VISEME = {
  A: [1.0, 0.15], I: [0.52, 0.85], U: [0.46, -0.7], E: [0.75, 0.5], O: [0.88, -0.55],
  M: [0.0, 0.05], F: [0.22, 0.3], R: [0.42, -0.3], C: [0.46, 0.2], '-': [0, 0],
};

const GESTURES = {
  nod: { dur: 0.55, f: (p) => ({ ay: -8 * Math.pow(Math.sin(Math.PI * p), 1.4) }) },
  doubleNod: { dur: 0.95, f: (p) => ({ ay: -6 * Math.abs(Math.sin(TAU * p)) }) },
  shake: { dur: 0.95, f: (p) => ({ ax: 11 * Math.sin(TAU * 2.2 * p) * (1 - p) }) },
  tilt: { dur: 2.0, f: (p) => ({ az: 10 * envelope(p, 0.18, 0.35) }) },
  tiltOther: { dur: 2.0, f: (p) => ({ az: -10 * envelope(p, 0.18, 0.35) }) },
  bounce: { dur: 0.75, f: (p) => ({ by: 7 * Math.abs(Math.sin(TAU * p)) * (1 - p * 0.4), ay: 3 * Math.abs(Math.sin(TAU * p)) }) },
  recoil: { dur: 1.0, f: (p) => ({ ay: 10 * smooth(0, 0.08, p) * Math.exp(-4 * p), by: -4 * smooth(0, 0.08, p) * Math.exp(-4 * p) }) },
  laughShake: { dur: 1.3, f: (p) => ({ az: 2.5 * Math.sin(TAU * 5.5 * p) * (1 - p), by: 3 * Math.abs(Math.sin(TAU * 5.5 * p)) * (1 - p), ay: 3 * (1 - p) }) },
  droop: { dur: 2.6, f: (p) => ({ ay: -6 * envelope(p, 0.25, 0.4) }) },
  leanIn: { dur: 2.2, f: (p) => ({ by: 4 * envelope(p, 0.25, 0.35), ay: -3 * envelope(p, 0.25, 0.35) }) },
  wakeStretch: { dur: 2.4, f: (p) => ({ ay: 12 * envelope(p, 0.3, 0.4), by: 6 * envelope(p, 0.3, 0.4), az: 4 * Math.sin(TAU * p) }) },
  headJerk: { dur: 0.8, f: (p) => ({ ay: 9 * smooth(0, 0.1, p) * Math.exp(-5 * p) }) },
  flinch: { dur: 0.7, f: (p) => ({ ay: 7 * smooth(0, 0.06, p) * Math.exp(-6 * p), ax: -6 * smooth(0, 0.06, p) * Math.exp(-6 * p) }) },
};

const EMOTION_GESTURE = {
  happy: ['nod', 0.6], laugh: ['laughShake', 1], excited: ['bounce', 1], surprised: ['recoil', 1], sad: ['droop', 1],
  shy: ['tilt', 0.6], thinking: ['tilt', 0.7], smug: ['tiltOther', 0.6], angry: ['shake', 0.6], pout: ['tiltOther', 0.5],
  love: ['leanIn', 1], worried: ['droop', 0.45],
};

export class Animator {
  constructor(view) {
    this.view = view;
    this.model = view.model;
    this.profile = view.profile;
    this.core = this.model.internalModel.coreModel;
    this.t = 0;
    this.mode = 'idle';
    this.emotion = 'neutral';
    this.intensity = 1;
    this.emotionSetAt = 0;
    this.restAfter = 0;
    this.expr = { ...NEUTRAL };
    this.wob = { hx: new Wobble(0.9), hy: new Wobble(0.8), hz: new Wobble(0.7), bx: new Wobble(0.5), bz: new Wobble(0.45), talk: new Wobble(2.2), talk2: new Wobble(1.7) };
    this.eyeX = new Spring(7, 0.75); this.eyeY = new Spring(7, 0.75);
    this.headX = new Spring(1.6, 0.9); this.headY = new Spring(1.6, 0.9);
    this.nodSpring = new Spring(4.5, 0.55);
    this.gaze = { x: 0, y: 0 };
    this.cursor = null;
    this.cursorMovedAt = -100;
    this.glance = null;
    this.nextGlance = 4;
    this.saccade = { x: 0, y: 0, next: 0 };
    this.blink = { next: 1.5, start: -1, double: false };
    this.gestures = [];
    this.lip = { open: 0, form: 0 };
    this.speech = null;
    this.envSlow = 0;
    this.pat = { active: false, amount: 0, dir: 0, blush: 0 };
    this.sleep = { amount: 0, nextJerk: 0 };
    this.onEmotionFx = () => {};
    this.params = this._detectParams();
    this._install();
  }

  _detectParams() {
    const ids = new Set();
    const count = this.core.getParameterCount ? this.core.getParameterCount() : 0;
    const out = {};
    const model = this.core.getModel ? this.core.getModel() : null;
    if (model && model.parameters) {
      const p = model.parameters;
      for (let i = 0; i < p.count; i++) {
        ids.add(p.ids[i]);
        out[p.ids[i]] = { min: p.minimumValues[i], max: p.maximumValues[i], def: p.defaultValues[i] };
      }
    }
    this.ranges = out;
    this.has = (id) => ids.has(id);
    return { count };
  }

  _install() {
    const im = this.model.internalModel;
    im.eyeBlink = undefined;
    im.updateFocus = () => {};
    im.updateNaturalMovements = (dtMs) => this._apply(Math.min(0.1, dtMs / 1000));
  }

  // ---------------------------------------------------------------- inputs
  setMode(mode) {
    if (mode === this.mode) return;
    const prev = this.mode;
    this.mode = mode;
    if (prev === 'sleep' && mode !== 'sleep') this.wake();
  }

  setEmotion(name, intensity = 1, { gesture = true, fx = true } = {}) {
    if (!EXPRESSIONS[name]) name = 'neutral';
    const changed = name !== this.emotion;
    this.emotion = name;
    this.intensity = clamp(intensity, 0, 1.3);
    this.emotionSetAt = this.t;
    this.restAfter = this.t + 6;
    if (changed && gesture && EMOTION_GESTURE[name]) {
      const [g, s] = EMOTION_GESTURE[name];
      this.trigger(g, s);
    }
    if (changed && fx) this.onEmotionFx(name);
    if (changed && EXPRESSIONS[name].gazeAway) this.glance = { x: rand(0.5, 0.8) * (Math.random() < 0.5 ? -1 : 1), y: -0.45, until: this.t + rand(1.2, 2.2) };
  }

  holdEmotion(seconds) {
    this.restAfter = Math.max(this.restAfter, this.t + seconds);
  }

  trigger(name, scale = 1) {
    const g = GESTURES[name];
    if (!g) return;
    this.gestures = this.gestures.filter((x) => x.name !== name);
    this.gestures.push({ name, g, t0: this.t, scale });
  }

  setCursor(x, y) {
    if (!this.cursor || Math.abs(x - this.cursor.x) + Math.abs(y - this.cursor.y) > 2) this.cursorMovedAt = this.t;
    this.cursor = { x, y };
  }

  setSpeech(frame) {
    this.speech = frame;
  }

  setPat(active, dir = 0) {
    this.pat.active = active;
    if (active) this.pat.dir = clamp(dir, -1, 1);
  }

  poke(zone) {
    if (zone === 'head') { this.trigger('flinch', 1); this.blink.start = this.t; this.setEmotion('pout', 0.9); }
    else if (zone === 'face') { this.trigger('recoil', 0.8); this.setEmotion('surprised', 1); setTimeout(() => this.setEmotion('pout', 1), 700); }
    else { this.trigger('recoil', 0.6); this.setEmotion('surprised', 0.9); setTimeout(() => this.setEmotion('shy', 0.9), 650); }
    this.holdEmotion(3.5);
  }

  wake() {
    this.trigger('wakeStretch', 1);
    this.blink.next = this.t + 0.3;
    this.blink.double = true;
    this.setEmotion('sleepy', 0.6, { gesture: false, fx: false });
    setTimeout(() => this.setEmotion('happy', 0.8), 2200);
  }

  // ------------------------------------------------------------- per frame
  _apply(dt) {
    this.t += dt;
    const t = this.t;
    const core = this.core;

    // ---- expression target (with rest decay and mode overlays)
    let name = this.emotion;
    let k = this.intensity;
    const speaking = this.speech && this.speech.active;
    if (t > this.restAfter && !speaking && this.mode !== 'speaking') {
      // let the feeling linger softly, then relax back to a gentle neutral
      const fade = clamp((t - this.restAfter) / 4, 0, 1);
      k = this.intensity * (1 - fade * 0.85);
      if (fade >= 1 && name !== 'neutral') { this.emotion = 'neutral'; name = 'neutral'; k = 1; }
    }
    const target = { ...NEUTRAL };
    const ex = EXPRESSIONS[name] || {};
    for (const key in ex) target[key] = NEUTRAL[key] + (ex[key] - NEUTRAL[key]) * k;
    if (this.mode === 'thinking' && name === 'neutral') {
      target.gx = 0.45; target.gy = 0.5; target.browY = 0.25; target.mouthForm = 0; target.headZ = 5;
    }
    // sleep overlay
    this.sleep.amount = damp(this.sleep.amount, this.mode === 'sleep' ? 1 : 0, this.mode === 'sleep' ? 0.6 : 2.5, dt);
    const sl = this.sleep.amount;
    if (sl > 0.01) {
      target.eyeOpen = lerp(target.eyeOpen, 0, sl);
      target.eyeSmile = lerp(target.eyeSmile, 0, sl);
      target.headY = lerp(target.headY, -15, sl);
      target.headZ = lerp(target.headZ, 9, sl);
      target.mouthForm = lerp(target.mouthForm, 0.1, sl);
      target.mouthOpen = lerp(target.mouthOpen, 0.08, sl);
      target.browY = lerp(target.browY, -0.1, sl);
      if (this.mode === 'sleep' && t > this.sleep.nextJerk) {
        this.sleep.nextJerk = t + rand(7, 15);
        if (this.sleep.nextJerk > 0 && Math.random() < 0.5) this.trigger('headJerk', 0.7);
      }
    }
    // headpat overlay
    const p = this.pat;
    p.amount = damp(p.amount, p.active ? 1 : 0, p.active ? 5 : 3, dt);
    p.blush = p.active ? Math.min(1, p.blush + dt * 0.7) : Math.max(0, p.blush - dt * 0.18);
    if (p.amount > 0.01) {
      const a = p.amount;
      target.eyeOpen = lerp(target.eyeOpen, 0.05, a);
      target.eyeSmile = lerp(target.eyeSmile, 1, a);
      target.mouthForm = lerp(target.mouthForm, 1, a);
      target.headY = lerp(target.headY, -5, a);
      target.headZ = lerp(target.headZ, p.dir * 9, a);
      target.browY = lerp(target.browY, 0.2, a);
    }
    target.cheek = Math.max(target.cheek, p.blush * 0.9);

    const rate = 7;
    for (const key in target) this.expr[key] = damp(this.expr[key], target[key], key === 'eyeOpen' ? 11 : rate, dt);
    const e = this.expr;

    // ---- gaze
    let gx = 0, gy = 0;
    const cursorFresh = this.cursor && t - this.cursorMovedAt < 2.6;
    if (this.glance && t < this.glance.until) {
      gx = this.glance.x; gy = this.glance.y;
    } else {
      this.glance = null;
      if (this.mode === 'thinking' || Math.abs(e.gx) + Math.abs(e.gy) > 0.2) { gx = e.gx; gy = e.gy; }
      else if (cursorFresh && this.mode !== 'sleep') {
        const h = this.view.head();
        const dx = this.cursor.x - h.x;
        const dy = this.cursor.y - h.y;
        gx = Math.tanh(dx / 420);
        gy = Math.tanh(-dy / 320);
      }
      // idle glances away now and then
      if (this.mode === 'idle' && !cursorFresh && t > this.nextGlance) {
        this.nextGlance = t + rand(5, 12);
        if (Math.random() < 0.6) this.glance = { x: rand(-0.8, 0.8), y: rand(-0.4, 0.5), until: t + rand(0.7, 1.8) };
        else this.trigger(Math.random() < 0.5 ? 'tilt' : 'tiltOther', rand(0.3, 0.6));
      }
    }
    // micro saccades
    if (t > this.saccade.next) {
      this.saccade.next = t + rand(0.35, 1.6);
      this.saccade.x = rand(-0.07, 0.07);
      this.saccade.y = rand(-0.05, 0.05);
    }
    const prevGx = this.gaze.x;
    this.gaze.x = gx; this.gaze.y = gy;
    if (Math.abs(gx - prevGx) > 0.45 && Math.random() < 0.5 && this.blink.start < t - 0.4) this.blink.start = t;
    const eyeX = this.eyeX.update(clamp(gx * 0.95 + this.saccade.x, -1, 1), dt);
    const eyeY = this.eyeY.update(clamp(gy * 0.9 + this.saccade.y, -1, 1), dt);
    const headGX = this.headX.update(gx * 0.65, dt);
    const headGY = this.headY.update(gy * 0.6, dt);

    // ---- blinking
    let blinkClose = 0;
    if (this.blink.start < 0 && t > this.blink.next && sl < 0.5 && e.eyeOpen > 0.25) this.blink.start = t;
    if (this.blink.start >= 0) {
      const bt = t - this.blink.start;
      const close = 0.075, hold = 0.035, open = 0.14;
      if (bt < close) blinkClose = Math.pow(bt / close, 2);
      else if (bt < close + hold) blinkClose = 1;
      else if (bt < close + hold + open) blinkClose = 1 - Math.pow((bt - close - hold) / open, 0.7);
      else {
        this.blink.start = -1;
        if (this.blink.double) { this.blink.double = false; this.blink.next = t + 0.12; }
        else {
          this.blink.double = Math.random() < 0.14;
          this.blink.next = t + rand(1.8, 5.2);
        }
      }
    }

    // ---- lip sync
    const sp = this.speech;
    let targetOpen = 0, targetForm = 0;
    let onset = 0;
    if (sp && sp.active) {
      const env = sp.env;
      this.envSlow = damp(this.envSlow, env, 6, dt);
      onset = Math.max(0, env - this.envSlow);
      const a = VISEME[sp.viseme] || VISEME['-'];
      const b = VISEME[sp.next] || a;
      const bl = sp.blend || 0;
      const shapeOpen = lerp(a[0], b[0], bl);
      const gain = env < 0.05 ? 0 : 0.5 + 0.75 * env;
      targetOpen = clamp(shapeOpen * gain, 0, 1);
      targetForm = lerp(a[1], b[1], bl);
    } else {
      this.envSlow = damp(this.envSlow, 0, 6, dt);
    }
    this.lip.open = damp(this.lip.open, targetOpen, targetOpen > this.lip.open ? 38 : 20, dt);
    this.lip.form = damp(this.lip.form, targetForm, 18, dt);

    // ---- speech-driven head motion
    const talking = sp && sp.active ? 1 : 0;
    const nod = this.nodSpring.update(-onset * 26, dt);
    const talkX = talking * this.wob.talk.at(t) * 3.2;
    const talkZ = talking * this.wob.talk2.at(t * 1.1) * 2.6;

    // ---- gestures
    let gax = 0, gay = 0, gaz = 0, gby = 0;
    this.gestures = this.gestures.filter((g) => {
      const pr = (t - g.t0) / g.g.dur;
      if (pr >= 1) return false;
      const o = g.g.f(pr);
      gax += (o.ax || 0) * g.scale; gay += (o.ay || 0) * g.scale; gaz += (o.az || 0) * g.scale; gby += (o.by || 0) * g.scale;
      return true;
    });

    // ---- breathing
    const breathRate = sl > 0.5 ? 0.18 : 0.27;
    const breath = 0.5 + 0.5 * Math.sin(t * TAU * breathRate);

    // ---- write parameters
    const w = this.profile.motionHeadWeight ?? 0.5;
    const add = (id, v) => { if (this.has(id)) core.setParameterValueById(id, core.getParameterValueById(id) * w + v); };
    const set = (id, v) => { if (this.has(id)) { const r = this.ranges[id]; core.setParameterValueById(id, r ? clamp(v, r.min, r.max) : v); } };

    const idleAmp = this.mode === 'sleep' ? 0.5 : 1;
    add('ParamAngleX', headGX * 30 + e.headX + this.wob.hx.at(t) * 3 * idleAmp + talkX + gax);
    add('ParamAngleY', headGY * 24 + e.headY + this.wob.hy.at(t) * 2.2 * idleAmp + nod + gay + breath * 1.2);
    add('ParamAngleZ', e.headZ + this.wob.hz.at(t) * 3 * idleAmp + talkZ + gaz - headGX * headGY * 8);
    add('ParamBodyAngleX', headGX * 7 + this.wob.bx.at(t) * 2 + gax * 0.25);
    add('ParamBodyAngleY', gby + e.bodyY);
    add('ParamBodyAngleZ', e.headZ * 0.3 + this.wob.bz.at(t) * 1.6 + gaz * 0.3 + talkZ * 0.3);

    set('ParamEyeBallX', eyeX);
    set('ParamEyeBallY', eyeY);
    const open = Math.max(0, e.eyeOpen * (1 - blinkClose));
    set('ParamEyeLOpen', open);
    set('ParamEyeROpen', open);
    set('ParamEyeLSmile', e.eyeSmile);
    set('ParamEyeRSmile', e.eyeSmile);
    const browY = e.browY + onset * 0.5;
    set('ParamBrowLY', browY);
    set('ParamBrowRY', browY);
    set('ParamBrowLAngle', e.browAngle);
    set('ParamBrowRAngle', e.browAngle);
    set('ParamBrowLForm', e.browForm);
    set('ParamBrowRForm', e.browForm);
    set('ParamBrowLX', e.browX);
    set('ParamBrowRX', e.browX);

    const mouthOpen = Math.max(e.mouthOpen * (talking ? 0.4 : 1), this.lip.open);
    set('ParamMouthOpenY', mouthOpen);
    set('ParamMouthForm', clamp(e.mouthForm * (talking ? 0.65 : 1) + this.lip.form * 0.45 * talking, -1, 1));
    set('ParamCheek', e.cheek);
    set('ParamBreath', breath);
  }
}
