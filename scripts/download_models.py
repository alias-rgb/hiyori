"""Download everything Hiyori needs (skips files that already exist).

  python scripts/download_models.py            # recommended set
  python scripts/download_models.py --all      # also the optional models

Sources: llama.cpp (GitHub, MIT), Qwen3.5-4B MiniFantasy GGUF (Hugging Face), Ministral 3 GGUF (Hugging Face,
Apache 2.0, optional), Kokoro-82M (Apache 2.0),
Live2D Cubism sample model Hiyori + Cubism Core (Live2D Inc., free for
personal use under the Live2D Free Material / Proprietary Software licenses).
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LLAMA_BUILD = "b13171"

FILES = [
    # (destination relative to ROOT, url, optional)
    ("models/llm/Qwen3.5-4B-MiniFantasy-Q4_K_M.gguf",
     "https://huggingface.co/Nubinu/Qwen3.5-4B-MiniFantasy-GGUF/resolve/main/Q4_K_M/Qwen3.5-4B-MiniFantasy-Q4_K_M.gguf",
     False),
    ("models/llm/Ministral-3-3B-Instruct-2512-Q4_K_M.gguf",
     "https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512-GGUF/resolve/main/Ministral-3-3B-Instruct-2512-Q4_K_M.gguf",
     True),
    ("models/tts/kokoro-v1.0-timestamped.onnx",
     "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX-timestamped/resolve/main/onnx/model.onnx", False),
    ("models/tts/voices-v1.0.bin",
     "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin", False),
] + [
    ("app/renderer/vendor/live2dcubismcore.min.js",
     "https://cubism.live2d.com/sdk-web/cubismcore/live2dcubismcore.min.js", False),
]

LLAMA_ZIPS = [
    f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_BUILD}/llama-{LLAMA_BUILD}-bin-win-cuda-12.4-x64.zip",
    f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_BUILD}/cudart-llama-bin-win-cuda-12.4-x64.zip",
]
LIVE2D_ZIP = "https://github.com/Live2D/CubismWebSamples/archive/refs/tags/5-r.5.zip"
LIVE2D_MODEL = "Hiyori"


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def download(url: str, dest: Path, retries: int = 5) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, retries + 1):
        try:
            have = part.stat().st_size if part.exists() else 0
            req = urllib.request.Request(url, headers={"User-Agent": "local-companion-setup/1.0"})
            if have:
                req.add_header("Range", f"bytes={have}-")
            with urllib.request.urlopen(req, timeout=60) as resp:
                if have and resp.status != 206:
                    have = 0  # server ignored the range: restart
                total = int(resp.headers.get("Content-Length") or 0) + have
                mode = "ab" if have else "wb"
                t0, done = time.time(), have
                with open(part, mode) as f:
                    while True:
                        chunk = resp.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
                        done += len(chunk)
                        speed = (done - have) / max(0.1, time.time() - t0)
                        pct = f"{done * 100 / total:5.1f}%" if total else ""
                        print(f"\r    {pct} {human(done)} / {human(total)}  {human(speed)}/s   ", end="", flush=True)
            print()
            part.replace(dest)
            return
        except Exception as exc:
            print(f"\n    attempt {attempt} failed: {exc}")
            time.sleep(min(30, 3 * attempt))
    raise RuntimeError(f"Could not download {url}")


def ensure_llama() -> None:
    exe = ROOT / "runtime/llama.cpp/llama-server.exe"
    if exe.exists():
        print("[ok] llama.cpp")
        return
    print(f"[..] llama.cpp {LLAMA_BUILD} (CUDA 12.4)")
    with tempfile.TemporaryDirectory() as tmp:
        for url in LLAMA_ZIPS:
            z = Path(tmp) / url.rsplit("/", 1)[-1]
            download(url, z)
            with zipfile.ZipFile(z) as zf:
                zf.extractall(ROOT / "runtime/llama.cpp")


def ensure_live2d() -> None:
    target = ROOT / "assets/live2d"
    if (target / LIVE2D_MODEL / f"{LIVE2D_MODEL}.model3.json").exists():
        print("[ok] Live2D model (Hiyori)")
        return
    print("[..] Live2D model (Hiyori)")
    with tempfile.TemporaryDirectory() as tmp:
        z = Path(tmp) / "samples.zip"
        download(LIVE2D_ZIP, z)
        with zipfile.ZipFile(z) as zf:
            for name in zf.namelist():
                parts = name.split("/")
                if len(parts) > 4 and parts[1:3] == ["Samples", "Resources"] and parts[3] == LIVE2D_MODEL and not name.endswith("/"):
                    out = target / "/".join(parts[3:])
                    out.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(name) as src, open(out, "wb") as dst:
                        shutil.copyfileobj(src, dst)


def ensure_electron() -> None:
    """Fetch the Electron runtime for the version in app/node_modules/electron (npm installs it with --ignore-scripts,
    because Electron's own installer needs Node 22+)."""
    import hashlib
    import json

    pkg = ROOT / "app/node_modules/electron/package.json"
    if not pkg.exists():
        print("[!!] app/node_modules/electron missing - run 'npm install --ignore-scripts' in app/ first")
        return
    version = json.loads(pkg.read_text(encoding="utf-8"))["version"]
    dist = ROOT / "app/node_modules/electron/dist"
    marker = dist / "version"
    exe = next((dist / n for n in ("Hiyori.exe", "electron.exe") if (dist / n).exists()), None)
    if exe and marker.exists() and marker.read_text().strip().lstrip("v") == version:
        print(f"[ok] Electron {version}")
        return
    print(f"[..] Electron {version} runtime")
    name = f"electron-v{version}-win32-x64.zip"
    base = f"https://github.com/electron/electron/releases/download/v{version}/"
    with tempfile.TemporaryDirectory() as tmp:
        z = Path(tmp) / name
        sums = Path(tmp) / "SHASUMS256.txt"
        download(base + name, z)
        download(base + "SHASUMS256.txt", sums)
        expected = next((line.split()[0] for line in sums.read_text().splitlines() if line.strip().endswith(name)), None)
        h = hashlib.sha256()
        with open(z, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        if not expected or h.hexdigest() != expected:
            raise RuntimeError("Electron download checksum mismatch")
        if dist.exists():
            shutil.rmtree(dist)
        with zipfile.ZipFile(z) as zf:
            zf.extractall(dist)
    (ROOT / "app/node_modules/electron/path.txt").write_text("electron.exe")
    print(f"[ok] Electron {version} installed (checksum verified)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="also download optional models")
    ap.add_argument("--electron-only", action="store_true", help="only install the Electron runtime")
    args = ap.parse_args()
    ensure_electron()
    if args.electron_only:
        return 0
    ensure_llama()
    ensure_live2d()
    for rel, url, optional in FILES:
        dest = ROOT / rel
        if dest.exists() and dest.stat().st_size > 0:
            print(f"[ok] {rel}")
            continue
        if optional and not args.all:
            print(f"[--] {rel} (optional, use --all)")
            continue
        print(f"[..] {rel}")
        download(url, dest)
    print("\nAll set!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
