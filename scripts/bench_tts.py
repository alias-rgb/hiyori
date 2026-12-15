"""Quick benchmark for Kokoro TTS on this machine (CPU)."""
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

ROOT = Path(__file__).resolve().parents[1]
model_name = sys.argv[1] if len(sys.argv) > 1 else "kokoro-v1.0.onnx"
voice = sys.argv[2] if len(sys.argv) > 2 else "af_heart"

t0 = time.perf_counter()
kokoro = Kokoro(str(ROOT / "models/tts" / model_name), str(ROOT / "models/tts/voices-v1.0.bin"))
print(f"load: {time.perf_counter() - t0:.2f}s")

texts = [
    "Hi! I missed you.",
    "Welcome back! I was starting to wonder where you went, you know?",
    "Hmm, that sounds really tough. Do you want to tell me what happened? I'm listening.",
]
out_dir = ROOT / "data" / "tts_bench"
out_dir.mkdir(parents=True, exist_ok=True)
for i, text in enumerate(texts):
    t0 = time.perf_counter()
    samples, sr = kokoro.create(text, voice=voice, speed=1.0, lang="en-us")
    dt = time.perf_counter() - t0
    dur = len(samples) / sr
    print(f"[{i}] {dt:.2f}s for {dur:.2f}s audio  (RTF {dt / dur:.3f})  sr={sr}")
    sf.write(out_dir / f"{model_name.replace('.onnx', '')}_{voice}_{i}.wav", samples, sr)
print("voices:", len(kokoro.get_voices()), sorted(kokoro.get_voices()))
