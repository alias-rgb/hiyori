// Live2D model view: loading, camera framing, landmarks and pixel hit-testing.
import { HIYORI } from './hiyori.js';

// Fraction of the window height kept free above her head for the speech bubble
const TOP_RESERVE = { full: 0.2, upper: 0.27, close: 0.3 };

export class ModelView {
  constructor(canvas) {
    this.canvas = canvas;
    this.app = new PIXI.Application({
      view: canvas,
      resizeTo: window,
      backgroundAlpha: 0,
      antialias: true,
      autoDensity: true,
      resolution: Math.min(2, window.devicePixelRatio || 1),
    });
    this.model = null;
    this.profile = null;
    this.framing = 'upper';
    this.zoom = 1;
    this._hitQueue = [];
    this._lastHit = { x: -1, y: -1, value: false };
    // Runs after PIXI renders in the same tick, so the drawing buffer is still valid for readPixels
    this.app.ticker.add(() => this._processHits(), null, PIXI.UPDATE_PRIORITY.UTILITY);
    window.addEventListener('resize', () => this.layout());
  }

  async load() {
    const model = await PIXI.live2d.Live2DModel.from('/live2d/' + HIYORI.file, { autoInteract: false });
    if (this.model) {
      this.app.stage.removeChild(this.model);
      this.model.destroy({ children: true });
    }
    this.model = model;
    this.profile = HIYORI;
    this.nativeW = model.internalModel.originalWidth;
    this.nativeH = model.internalModel.originalHeight;
    this.app.stage.addChild(model);
    this.layout();
    return model;
  }

  setFraming(framing, zoom = this.zoom) {
    this.framing = framing in TOP_RESERVE ? framing : 'upper';
    this.zoom = zoom;
    this.layout();
  }

  layout() {
    const m = this.model;
    if (!m) return;
    const p = this.profile;
    const W = window.innerWidth;
    const H = window.innerHeight;
    const top = p.headTop - 0.015;
    const bottom = this.framing === 'full' ? p.feet : this.framing === 'close' ? p.chest + 0.05 : p.hips;
    const reserve = H * TOP_RESERVE[this.framing];
    let scale = (H - reserve) / ((bottom - top) * this.nativeH);
    scale *= this.zoom;
    // keep her shoulders inside the window horizontally
    const maxScale = (W * 1.25) / (this.nativeW * 0.62);
    scale = Math.min(scale, maxScale);
    m.scale.set(scale);
    m.x = W / 2 - p.headX * this.nativeW * scale;
    m.y = reserve - top * this.nativeH * scale;
    this.scale = scale;
  }

  // Landmarks in CSS pixels
  head() {
    const p = this.profile;
    const s = this.scale || 1;
    const m = this.model;
    if (!m) return { x: window.innerWidth / 2, y: window.innerHeight * 0.3, r: 60, top: 0 };
    return {
      x: m.x + p.headX * this.nativeW * s,
      y: m.y + p.eyes * this.nativeH * s,
      r: p.headR * this.nativeH * s,
      top: m.y + p.headTop * this.nativeH * s,
      chin: m.y + p.chin * this.nativeH * s,
    };
  }

  zoneAt(x, y) {
    const h = this.head();
    const dx = (x - h.x) / (h.r * 1.15);
    const dyHead = (y - (h.y - h.r * 0.35)) / (h.r * 1.05);
    if (y < h.y - h.r * 0.15 && dx * dx + dyHead * dyHead < 1) return 'head';
    const dyFace = (y - (h.y + h.r * 0.35)) / (h.r * 0.75);
    if (dx * dx * 1.3 + dyFace * dyFace < 1) return 'face';
    return 'body';
  }

  // Asynchronous pixel-accurate hit test: resolves true if (x,y) is on a visible part of her.
  hitTest(x, y) {
    return new Promise((resolve) => this._hitQueue.push({ x, y, resolve }));
  }

  _processHits() {
    if (!this._hitQueue.length) return;
    const gl = this.app.renderer.gl;
    const res = this.app.renderer.resolution;
    const px = new Uint8Array(4);
    for (const q of this._hitQueue.splice(0)) {
      let hit = false;
      try {
        const gx = Math.round(q.x * res);
        const gy = Math.round(this.canvas.height - q.y * res);
        // sample a small cross so thin hair strands still count
        for (const [ox, oy] of [[0, 0], [3, 0], [-3, 0], [0, 3], [0, -3]]) {
          gl.readPixels(gx + ox, gy + oy, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
          if (px[3] > 24) { hit = true; break; }
        }
      } catch (e) {
        hit = true;
      }
      q.resolve(hit);
    }
  }
}
