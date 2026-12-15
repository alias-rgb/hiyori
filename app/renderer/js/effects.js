// Anime "manpu" emotion symbols drawn around her head.
const HEART = '<svg viewBox="0 0 32 30"><path d="M16 29 C6 21 0 15 0 8.5 0 3.8 3.6 0 8.2 0 11.4 0 14.3 1.9 16 4.6 17.7 1.9 20.6 0 23.8 0 28.4 0 32 3.8 32 8.5 32 15 26 21 16 29Z" fill="url(#hg)"/><defs><linearGradient id="hg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff9cc9"/><stop offset="1" stop-color="#ff4f9a"/></linearGradient></defs><ellipse cx="9" cy="8" rx="3.2" ry="2.2" fill="#fff" opacity=".65" transform="rotate(-30 9 8)"/></svg>';
const ANGER = '<svg viewBox="0 0 40 40"><g fill="none" stroke="#ff3b5c" stroke-width="4.5" stroke-linecap="round"><path d="M6 15 Q14 15 15 6"/><path d="M25 6 Q26 15 34 15"/><path d="M34 25 Q26 25 25 34"/><path d="M15 34 Q14 25 6 25"/></g></svg>';
const SWEAT = '<svg viewBox="0 0 22 30"><path d="M11 1 C11 1 1 14 1 20 A10 10 0 0 0 21 20 C21 14 11 1 11 1Z" fill="#9fd8ff" stroke="#5aa9e6" stroke-width="1.6"/><ellipse cx="7.5" cy="19" rx="2.2" ry="3.4" fill="#fff" opacity=".8"/></svg>';
const SURPRISE = '<svg viewBox="0 0 36 44"><g fill="#ffcc33" stroke="#e08a00" stroke-width="2.2" stroke-linejoin="round"><path d="M11 2 L25 2 L21 28 L15 28Z"/><circle cx="18" cy="37" r="5"/></g></svg>';
const QUESTION = '<svg viewBox="0 0 30 40"><path d="M7 11 A8 8 0 1 1 18 18 C15 20 15 22 15 26" fill="none" stroke="#8f7bff" stroke-width="5" stroke-linecap="round"/><circle cx="15" cy="34" r="3.6" fill="#8f7bff"/></svg>';
const SPARKLE = '<svg viewBox="0 0 22 22"><path d="M11 0 L13.2 8.8 L22 11 L13.2 13.2 L11 22 L8.8 13.2 L0 11 L8.8 8.8Z" fill="#ffe27a" stroke="#ffb703" stroke-width="1"/></svg>';
const GLOOM = '<svg viewBox="0 0 60 40"><g stroke="#7a86b8" stroke-width="3" stroke-linecap="round" opacity=".9"><path d="M10 2 V30"/><path d="M22 2 V36"/><path d="M34 2 V32"/><path d="M46 2 V38"/></g></svg>';

export class Effects {
  constructor(layer, view) {
    this.layer = layer;
    this.view = view;
    this.lastZzz = 0;
  }

  _spawn(cls, html, x, y, life = 2500, style = {}) {
    const el = document.createElement('div');
    el.className = 'fx ' + cls;
    el.innerHTML = html;
    el.style.left = x + 'px';
    el.style.top = y + 'px';
    for (const k in style) el.style.setProperty(k, style[k]);
    this.layer.appendChild(el);
    setTimeout(() => el.remove(), life);
    return el;
  }

  emotion(name) {
    const h = this.view.head();
    const r = h.r;
    switch (name) {
      case 'love':
        for (let i = 0; i < 4; i++) {
          setTimeout(() => this._spawn('fx-heart', HEART, h.x + r * (0.45 + Math.random() * 0.5) * (i % 2 ? 1 : -1) - 13, h.top + r * 0.2,
            2000, { '--dx': `${(i % 2 ? 1 : -1) * (6 + Math.random() * 10)}px`, '--rot': `${(Math.random() - 0.5) * 40}deg` }), i * 220);
        }
        break;
      case 'angry':
      case 'pout':
        this._spawn('fx-anger', ANGER, h.x + r * 0.75, h.top + r * 0.1, 2300);
        break;
      case 'shy':
      case 'worried':
        this._spawn('fx-sweat', SWEAT, h.x + r * 0.95, h.y - r * 0.55, 1900);
        break;
      case 'surprised':
        this._spawn('fx-surprise', SURPRISE, h.x + r * 0.85, h.top - r * 0.15, 1500);
        break;
      case 'thinking':
        this._spawn('fx-question', QUESTION, h.x + r * 0.9, h.top - r * 0.05, 1900);
        break;
      case 'excited':
        for (let i = 0; i < 5; i++) {
          setTimeout(() => this._spawn('fx-sparkle', SPARKLE, h.x + (Math.random() - 0.5) * r * 2.6, h.y + (Math.random() - 0.7) * r * 1.6, 1300), i * 120);
        }
        break;
      case 'laugh':
        for (let i = 0; i < 2; i++) setTimeout(() => this._spawn('fx-music', '&#9834;', h.x + r * (0.8 + i * 0.25), h.top + r * 0.3, 2300, { '--dx': '10px' }), i * 300);
        break;
      case 'sad':
        this._spawn('fx-gloom', GLOOM, h.x - 30, h.top - r * 0.35, 2500);
        break;
      default:
        break;
    }
  }

  zzz() {
    const now = performance.now();
    if (now - this.lastZzz < 2200) return;
    this.lastZzz = now;
    const h = this.view.head();
    this._spawn('fx-zzz', 'z', h.x + h.r * 0.7, h.top + h.r * 0.2, 3100);
    setTimeout(() => this._spawn('fx-zzz', 'Z', h.x + h.r * 0.85, h.top, 3100), 500);
  }

  hearts(n = 3) {
    const h = this.view.head();
    for (let i = 0; i < n; i++) {
      setTimeout(() => this._spawn('fx-heart', HEART, h.x + (Math.random() - 0.5) * h.r * 1.6 - 13, h.top - h.r * 0.1, 2000,
        { '--dx': `${(Math.random() - 0.5) * 30}px` }), i * 180);
    }
  }
}
