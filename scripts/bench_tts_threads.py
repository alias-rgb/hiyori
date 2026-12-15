"""Compare Kokoro speed with different onnxruntime settings / providers."""
import sys
import time
from pathlib import Path

import onnxruntime as rt
from kokoro_onnx import Kokoro

ROOT = Path(__file__).resolve().parents[1]
MODEL = str(ROOT / "models/tts" / (sys.argv[1] if len(sys.argv) > 1 else "kokoro-v1.0.onnx"))
VOICES = str(ROOT / "models/tts/voices-v1.0.bin")
TEXT = "Welcome back! I was starting to wonder where you went, you know? Did you eat something yet?"


def bench(label, providers, threads=None, provider_options=None):
    so = rt.SessionOptions()
    if threads:
        so.intra_op_num_threads = threads
        so.inter_op_num_threads = 1
    so.graph_optimization_level = rt.GraphOptimizationLevel.ORT_ENABLE_ALL
    t0 = time.perf_counter()
    if provider_options:
        sess = rt.InferenceSession(MODEL, sess_options=so, providers=providers, provider_options=provider_options)
    else:
        sess = rt.InferenceSession(MODEL, sess_options=so, providers=providers)
    k = Kokoro.from_session(sess, VOICES)
    load = time.perf_counter() - t0
    k.create("Warm up.", voice="af_heart")
    times = []
    for _ in range(3):
        t0 = time.perf_counter()
        audio, sr = k.create(TEXT, voice="af_heart")
        times.append(time.perf_counter() - t0)
    dur = len(audio) / sr
    best = min(times)
    print(f"{label:28s} load={load:.2f}s  best={best:.2f}s for {dur:.2f}s audio  RTF={best / dur:.3f}  providers={sess.get_providers()}")


if __name__ == "__main__":
    print("available:", rt.get_available_providers())
    mode = sys.argv[2] if len(sys.argv) > 2 else "cpu"
    if mode == "cpu":
        for t in (4, 6, 8, 12, 16):
            bench(f"cpu threads={t}", ["CPUExecutionProvider"], threads=t)
    elif mode == "dml":
        bench("directml dev0", ["DmlExecutionProvider", "CPUExecutionProvider"], provider_options=[{"device_id": 0}, {}])
        bench("directml dev1", ["DmlExecutionProvider", "CPUExecutionProvider"], provider_options=[{"device_id": 1}, {}])
    elif mode == "cuda":
        bench("cuda", ["CUDAExecutionProvider", "CPUExecutionProvider"])
