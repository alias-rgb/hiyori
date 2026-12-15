// Gentle seasonal particles drifting around her: sakura, fireflies, autumn leaves, snow.
const rand = (a, b) => a + Math.random() * (b - a);

export function seasonFor(date = new Date()) {
  const m = date.getMonth(); // 0 = Jan
  if (m >= 2 && m <= 4) return 'sakura';
  if (m >= 5 && m <= 7) return 'fireflies';
  if (m >= 8 && m <= 10) return 'leaves';
  return 'snow';
}

export class Ambient {
  constructor(canvas, view) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.view = view;
    this.kind = 'off';
    this.parts = [];
    this.last = performance.now();
    this.resize();
    window.addEventListener('resize', () => this.resize());
    requestAnimationFrame((t) => this.loop(t));
  }

  resize() {
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    this.canvas.width = Math.round(window.innerWidth * dpr);
    this.canvas.height = Math.round(window.innerHeight * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  set(kind) {
    const k = kind === 'auto' ? seasonFor() : kind;
    if (k === this.kind) return;
    this.kind = k;
    this.parts = [];
  }

  // Particles live in a soft oval around her upper body so the window edges stay clean
  spawn(initial = false) {
    const W = window.innerWidth;
    const H = window.innerHeight;
    const h = this.view.head();
    const k = this.kind;
    const p = {
      x: h.x + rand(-W * 0.45, W * 0.45),
      y: initial ? rand(h.top - 40, H) : (k === 'fireflies' ? rand(h.y, H) : h.top - rand(30, 90)),
      vx: rand(-8, 8), vy: k === 'fireflies' ? rand(-6, 6) : rand(14, 34),
      r: k === 'snow' ? rand(1.4, 3.4) : k === 'fireflies' ? rand(1.5, 2.6) : rand(4, 7.5),
      rot: rand(0, Math.PI * 2), vr: rand(-1.5, 1.5), phase: rand(0, 10), life: 0,
      maxLife: k === 'fireflies' ? rand(4, 9) : rand(9, 16),
      hue: k === 'leaves' ? rand(12, 40) : 0,
    };
    this.parts.push(p);
  }

  target() {
    return { off: 0, snow: 34, sakura: 16, leaves: 10, fireflies: 12 }[this.kind] || 0;
  }

  loop(t) {
    const dt = Math.min(0.05, (t - this.last) / 1000);
    this.last = t;
    const ctx = this.ctx;
    ctx.clearRect(0, 0, window.innerWidth, window.innerHeight);
    const want = this.target();
    if (want) {
      if (!this.parts.length) for (let i = 0; i < want; i++) this.spawn(true);
      while (this.parts.length < want && Math.random() < 0.08) this.spawn();
      const h = this.view.head();
      const H = window.innerHeight;
      this.parts = this.parts.filter((p) => {
        p.life += dt;
        p.phase += dt;
        if (this.kind === 'fireflies') {
          p.vx += rand(-20, 20) * dt; p.vy += rand(-20, 20) * dt;
          p.vx *= 0.98; p.vy *= 0.98;
        } else {
          p.vx = Math.sin(p.phase * 0.9) * 14;
        }
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        p.rot += p.vr * dt;
        const fadeIn = Math.min(1, p.life / 1.2);
        const fadeOut = Math.min(1, (p.maxLife - p.life) / 1.5);
        // stay within a soft oval around her so it never looks like a rectangle of particles
        const dx = (p.x - h.x) / (window.innerWidth * 0.5);
        const edge = Math.max(0, 1 - Math.abs(dx) ** 3);
        const alpha = Math.max(0, Math.min(fadeIn, fadeOut)) * edge;
        this.draw(p, alpha);
        return p.life < p.maxLife && p.y < H + 20 && p.y > -40;
      });
    } else if (this.parts.length) {
      this.parts = [];
    }
    requestAnimationFrame((tt) => this.loop(tt));
  }

  draw(p, a) {
    const ctx = this.ctx;
    ctx.save();
    ctx.translate(p.x, p.y);
    ctx.rotate(p.rot);
    switch (this.kind) {
      case 'snow': {
        ctx.globalAlpha = a * 0.85;
        const g = ctx.createRadialGradient(0, 0, 0, 0, 0, p.r * 1.8);
        g.addColorStop(0, 'rgba(255,255,255,1)');
        g.addColorStop(1, 'rgba(220,235,255,0)');
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(0, 0, p.r * 1.8, 0, Math.PI * 2); ctx.fill();
        break;
      }
      case 'sakura': {
        ctx.globalAlpha = a * 0.9;
        ctx.scale(1, 0.55 + 0.45 * Math.abs(Math.sin(p.phase * 2)));
        ctx.fillStyle = '#ffc3dc';
        ctx.strokeStyle = 'rgba(240,120,170,0.6)';
        ctx.lineWidth = 0.8;
        ctx.beginPath();
        ctx.moveTo(0, -p.r);
        ctx.bezierCurveTo(p.r, -p.r, p.r, p.r * 0.6, 0, p.r);
        ctx.bezierCurveTo(-p.r, p.r * 0.6, -p.r, -p.r, -p.r * 0.15, -p.r * 0.8);
        ctx.closePath(); ctx.fill(); ctx.stroke();
        break;
      }
      case 'leaves': {
        ctx.globalAlpha = a * 0.85;
        ctx.scale(1, 0.5 + 0.5 * Math.abs(Math.sin(p.phase * 1.5)));
        ctx.fillStyle = `hsl(${p.hue}, 80%, 52%)`;
        ctx.beginPath();
        ctx.ellipse(0, 0, p.r * 1.3, p.r * 0.6, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = `hsla(${p.hue}, 70%, 30%, 0.6)`;
        ctx.beginPath(); ctx.moveTo(-p.r * 1.3, 0); ctx.lineTo(p.r * 1.3, 0); ctx.stroke();
        break;
      }
      case 'fireflies': {
        const flicker = 0.55 + 0.45 * Math.sin(p.phase * 5 + p.r * 10);
        ctx.globalAlpha = a * flicker;
        const g = ctx.createRadialGradient(0, 0, 0, 0, 0, p.r * 5);
        g.addColorStop(0, 'rgba(255,255,190,1)');
        g.addColorStop(0.3, 'rgba(220,255,120,0.6)');
        g.addColorStop(1, 'rgba(180,255,80,0)');
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(0, 0, p.r * 5, 0, Math.PI * 2); ctx.fill();
        break;
      }
      default:
        break;
    }
    ctx.restore();
  }
}
