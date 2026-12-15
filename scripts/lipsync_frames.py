"""Capture a burst of close-up mouth frames while she speaks (needs the app running with WAIFU_DEBUG=1)."""
import io
import sys
import time

import httpx
from PIL import Image, ImageDraw

DBG = "http://127.0.0.1:8799"
out = sys.argv[1] if len(sys.argv) > 1 else "lipsync.png"


def ev(js):
    return httpx.post(DBG + "/eval", content=js, timeout=20).json()


ev("window.__companion.view.setFraming('close'); 'ok'")
time.sleep(0.5)
head = ev("window.__companion.view.head()")
ev("window.__companion.link.send({type:'chat', text:'Say this exactly: Hello! Oh wow, I really love you, you know.'}); 'ok'")
# wait for audio to start
for _ in range(60):
    if ev("window.__companion.speech.speaking"):
        break
    time.sleep(0.1)
frames = []
labels = []
t0 = time.perf_counter()
for _ in range(16):
    png = httpx.get(DBG + "/capture", timeout=20).content
    info = ev("(() => { const f = window.__companion.speech.frame(); return f && f.active ? f.viseme + ' ' + f.env.toFixed(2) : '-'; })()")
    img = Image.open(io.BytesIO(png)).convert("RGB")
    sx = img.size[0] / ev("innerWidth")
    cx, cy, r = head["x"] * sx, head["y"] * sx, head["r"] * sx
    crop = img.crop((int(cx - r * 0.55), int(cy + r * 0.05), int(cx + r * 0.55), int(cy + r * 0.75)))
    frames.append(crop.resize((160, int(160 * crop.size[1] / crop.size[0]))))
    labels.append(f"{time.perf_counter() - t0:.2f}s {info}")
    time.sleep(0.05)
w, h = frames[0].size
sheet = Image.new("RGB", (w * 8, (h + 16) * 2), "white")
d = ImageDraw.Draw(sheet)
for i, (fr, lb) in enumerate(zip(frames, labels)):
    x, y = (i % 8) * w, (i // 8) * (h + 16)
    sheet.paste(fr, (x, y + 16))
    d.text((x + 2, y + 2), lb, fill="black")
sheet.save(out)
ev("window.__companion.view.setFraming('upper'); 'ok'")
print("saved", out)
