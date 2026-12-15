"""Voice lab: measure Kokoro voices objectively and render candidate voices.

  python scripts/voice_lab.py survey             # pitch / formants / brightness of every female voice
  python scripts/voice_lab.py render OUT_DIR     # render the candidate imouto voices to WAV files
"""
from __future__ import annotations

import re
import sys
import wave
from pathlib import Path

import numpy as np
import parselmouth

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

TEXT = "Welcome back! I was waiting for you, you know? Hey, guess what I saw today? It was so cute!"


def analyze(audio: np.ndarray, sr: int) -> dict:
    snd = parselmouth.Sound(audio.astype(np.float64), sampling_frequency=sr)
    pitch = snd.to_pitch_ac(time_step=0.01, pitch_floor=100, pitch_ceiling=700)
    f0 = pitch.selected_array["frequency"]
    f0 = f0[f0 > 0]
    form = snd.to_formant_burg(time_step=0.01, max_number_of_formants=5, maximum_formant=6000)
    f1, f2, f3 = [], [], []
    for t in pitch.xs():
        if pitch.get_value_at_time(t) and not np.isnan(pitch.get_value_at_time(t)):
            a = form.get_value_at_time(1, t)
            b = form.get_value_at_time(2, t)
            c = form.get_value_at_time(3, t)
            if not any(np.isnan(v) for v in (a, b, c)):
                f1.append(a)
                f2.append(b)
                f3.append(c)
    spec = np.abs(np.fft.rfft(audio * np.hanning(len(audio))))
    freqs = np.fft.rfftfreq(len(audio), 1 / sr)
    centroid = float((spec * freqs).sum() / (spec.sum() + 1e-9))
    p10, p50, p90 = np.percentile(f0, [10, 50, 90]) if len(f0) else (0, 0, 0)
    return {
        "f0": float(p50),
        "range_st": float(12 * np.log2(p90 / p10)) if p10 > 0 else 0.0,
        "f1": float(np.median(f1)) if f1 else 0.0,
        "f2": float(np.median(f2)) if f2 else 0.0,
        "f3": float(np.median(f3)) if f3 else 0.0,
        "centroid": centroid,
        "dur": len(audio) / sr,
    }



def load_tts():
    from waifu.tts import KokoroTTS
    tts = KokoroTTS()
    tts.load()
    return tts


def pcm_to_float(pcm16: bytes) -> np.ndarray:
    return np.frombuffer(pcm16, dtype="<i2").astype(np.float32) / 32768.0


def survey() -> None:
    tts = load_tts()
    voices = [v for v in tts.kokoro.get_voices() if v[1] == "f"]
    rows = []
    for v in voices:
        sp = tts.synthesize(TEXT, v, 1.0, 1.0)
        if sp is None:
            continue
        a = pcm_to_float(sp.pcm16)
        m = analyze(a, sp.sample_rate)
        rows.append((v, m))
    rows.sort(key=lambda r: -r[1]["f0"])
    print(f"{'voice':16} {'F0 Hz':>6} {'range st':>8} {'F1':>5} {'F2':>5} {'F3':>5} {'bright':>6}")
    for v, m in rows:
        print(f"{v:16} {m['f0']:6.0f} {m['range_st']:8.1f} {m['f1']:5.0f} {m['f2']:5.0f} {m['f3']:5.0f} "
              f"{m['centroid']:6.0f}")


def write_wav(path: Path, audio: np.ndarray, sr: int) -> None:
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm)


def style(audio: np.ndarray, sr: int, f0: float, formant: float, rng: float) -> np.ndarray:
    """PSOLA re-voicing: set median pitch, shift formants (vocal tract size), widen intonation; keeps duration."""
    snd = parselmouth.Sound(audio.astype(np.float64), sampling_frequency=sr)
    out = parselmouth.praat.call(snd, "Change gender", 100, 650, formant, f0, rng, 1.0)
    return out.values[0].astype(np.float32)


# name: (kokoro voice blend, speed, target median F0 Hz, formant ratio, pitch range factor)
CANDIDATES = {
    "00-current-voice": ("af_heart:70,af_bella:30", 1.05, 0, 1.0, 1.0),
    "A-sweet-imouto": ("af_heart:50,jf_alpha:50", 1.05, 300, 1.08, 1.3),
    "B-bright-imouto": ("af_bella:40,zf_xiaoyi:60", 1.06, 310, 1.06, 1.3),
    "C-genki-imouto": ("jf_alpha:60,af_jessica:40", 1.1, 320, 1.08, 1.45),
    "D-soft-imouto": ("af_heart:50,jf_nezumi:50", 1.0, 290, 1.1, 1.2),
    "E-heart-restyled": ("af_heart", 1.05, 300, 1.12, 1.3),
}

SAMPLE = ("Hey, you're finally back! I was waiting for you, you know? Did you miss me? "
          "Because I definitely missed you! Don't stay up too late tonight, okay? Promise me.")


def render(out_dir: Path) -> None:
    import time

    out_dir.mkdir(parents=True, exist_ok=True)
    tts = load_tts()
    print(f"{'candidate':20} {'F0 Hz':>6} {'range st':>8} {'F2':>5} {'F3':>5} {'style ms':>8} {'len diff':>8}")
    for name, (voice, speed, f0, formant, rng) in CANDIDATES.items():
        sp = tts.synthesize(SAMPLE, voice, speed, 1.0)
        a = pcm_to_float(sp.pcm16)
        t0 = time.perf_counter()
        b = style(a, sp.sample_rate, f0, formant, rng) if f0 else a
        ms = (time.perf_counter() - t0) * 1000
        m = analyze(b, sp.sample_rate)
        peak = float(np.max(np.abs(b))) or 1.0
        write_wav(out_dir / f"{name}.wav", b * min(1.0, 0.95 / peak), sp.sample_rate)
        print(f"{name:20} {m['f0']:6.0f} {m['range_st']:8.1f} {m['f2']:5.0f} {m['f3']:5.0f} {ms:8.0f} "
              f"{(len(b) - len(a)) / sp.sample_rate * 1000:7.0f}ms")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "survey"
    if cmd == "survey":
        survey()
    elif cmd == "render":
        render(Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "data" / "voice_lab")
