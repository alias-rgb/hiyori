// Shared helpers for the setup and settings pages.
export async function api(path, { method = 'GET', body } = {}) {
  const res = await fetch(path, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch {}
    throw new Error(msg);
  }
  const ct = res.headers.get('content-type') || '';
  return ct.includes('json') ? res.json() : res.blob();
}

export function toast(text, ms = 2600) {
  const area = document.getElementById('toasts');
  if (!area) return;
  const el = document.createElement('div');
  el.className = 'toast';
  el.textContent = text;
  area.appendChild(el);
  setTimeout(() => el.remove(), ms);
}

export function choiceGrid(container, items, selected, onSelect, onPlay) {
  container.innerHTML = '';
  for (const it of items) {
    const el = document.createElement('div');
    el.className = 'choice' + (it.value === selected ? ' selected' : '');
    el.dataset.value = it.value;
    el.innerHTML = `${it.img ? `<img src="${it.img}" alt="" onerror="this.style.display='none'">` : ''}
      <div class="title">${it.title}</div>${it.desc ? `<div class="desc">${it.desc}</div>` : ''}
      ${it.play ? '<button class="small play" type="button">&#9654; Play</button>' : ''}`;
    el.addEventListener('click', (e) => {
      if (e.target.closest('.play')) return;
      for (const c of container.querySelectorAll('.choice')) c.classList.remove('selected');
      el.classList.add('selected');
      onSelect(it.value);
    });
    if (it.play && onPlay) {
      el.querySelector('.play').addEventListener('click', (e) => {
        e.stopPropagation();
        for (const c of container.querySelectorAll('.choice')) c.classList.remove('selected');
        el.classList.add('selected');
        onSelect(it.value);
        onPlay(it.value, e.currentTarget);
      });
    }
    container.appendChild(el);
  }
}

let previewAudio = null;
export async function playPreview(voice, btn) {
  if (previewAudio) { previewAudio.pause(); previewAudio = null; }
  const label = btn ? btn.innerHTML : '';
  if (btn) { btn.disabled = true; btn.textContent = '...'; }
  try {
    const blob = await api('/api/voice/preview', { method: 'POST', body: voice });
    previewAudio = new Audio(URL.createObjectURL(blob));
    await previewAudio.play();
  } catch (e) {
    toast('Preview failed: ' + e.message);
  } finally {
    if (btn) { btn.disabled = false; btn.innerHTML = label; }
  }
}

export function getPath(obj, path) {
  return path.split('.').reduce((o, k) => (o == null ? undefined : o[k]), obj);
}

export function patchFor(path, value) {
  const out = {};
  let node = out;
  const parts = path.split('.');
  parts.forEach((k, i) => {
    if (i === parts.length - 1) node[k] = value;
    else node = node[k] = {};
  });
  return out;
}
