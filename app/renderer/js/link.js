// WebSocket link to the local backend with auto-reconnect and binary audio frames.
export class Link {
  constructor(url) {
    this.url = url;
    this.handlers = new Map();
    this.ws = null;
    this.open = false;
    this.pending = [];
    this.connect();
  }

  on(type, fn) {
    if (!this.handlers.has(type)) this.handlers.set(type, []);
    this.handlers.get(type).push(fn);
    return this;
  }

  emit(type, data) {
    for (const fn of this.handlers.get(type) || []) {
      try { fn(data); } catch (e) { console.error('handler error', type, e); }
    }
  }

  connect() {
    const ws = new WebSocket(this.url);
    ws.binaryType = 'arraybuffer';
    this.ws = ws;
    ws.onopen = () => {
      this.open = true;
      this.emit('open');
      for (const m of this.pending.splice(0)) ws.send(m);
    };
    ws.onmessage = (ev) => {
      if (typeof ev.data === 'string') {
        let msg;
        try { msg = JSON.parse(ev.data); } catch { return; }
        this.emit(msg.type, msg);
        this.emit('*', msg);
        return;
      }
      const buf = ev.data;
      const view = new DataView(buf);
      const magic = String.fromCharCode(view.getUint8(0), view.getUint8(1), view.getUint8(2), view.getUint8(3));
      if (magic !== 'AUD0') return;
      const hl = view.getUint32(4, true);
      const header = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, hl)));
      const pcm = new Int16Array(buf.slice(8 + hl));
      this.emit('audio', { header, pcm });
    };
    ws.onclose = () => {
      const was = this.open;
      this.open = false;
      if (was) this.emit('close');
      setTimeout(() => this.connect(), 1200);
    };
    ws.onerror = () => {};
  }

  send(obj) {
    const s = JSON.stringify(obj);
    if (this.open) this.ws.send(s);
    else if (this.pending.length < 50) this.pending.push(s);
  }

  sendBinary(buf) {
    if (this.open && this.ws.bufferedAmount < 1 << 20) this.ws.send(buf);
  }
}
