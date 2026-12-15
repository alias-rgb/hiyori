"""Play each Live2D motion in the running app (WAIFU_DEBUG=1) and tile mid-motion frames into a contact sheet."""
import io
import json
import sys
import time
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

DBG = "http://127.0.0.1:8799"
out = Path(sys.argv[1] if len(sys.argv) > 1 else "motion_sheet.png")


def ev(js):
    return httpx.post(DBG + "/eval", content=js, timeout=20).json()


defs = ev("(() => { const d = window.__companion.view.model.internalModel.motionManager.definitions; "
          "return Object.fromEntries(Object.entries(d).map(([k, v]) => [k, v.map(x => x.File)])); })()")
print(json.dumps(defs))
tiles = []
for group, files in defs.items():
    for i, f in enumerate(files):
        ev(f"window.__companion.view.model.motion('{group}', {i}, 3); 'ok'")
        frames = []
        for delay in (0.9, 1.0):
            time.sleep(delay)
            img = Image.open(io.BytesIO(httpx.get(DBG + "/capture", timeout=20).content)).convert("RGB")
            w, h = img.size
            frames.append(img.crop((0, int(h * 0.25), w, h)).resize((180, int(180 * (h * 0.75) / w))))
        tiles.append((f"{group}[{i}] {f.split('/')[-1].replace('.motion3.json', '')}", frames))

tw, th = tiles[0][1][0].size
cols = 4
rows = (len(tiles) + cols - 1) // cols
sheet = Image.new("RGB", (cols * (tw * 2 + 10), rows * (th + 22)), "white")
d = ImageDraw.Draw(sheet)
for n, (label, frames) in enumerate(tiles):
    x = (n % cols) * (tw * 2 + 10)
    y = (n // cols) * (th + 22)
    d.text((x + 4, y + 4), label, fill="black")
    for j, fr in enumerate(frames):
        sheet.paste(fr, (x + j * tw, y + 20))
sheet.save(out)
print("saved", out)
