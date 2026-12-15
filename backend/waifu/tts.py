"""Kokoro text-to-speech with voice blending, anime voice styling, visemes and loudness envelopes."""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field

import numpy as np

from .config import TTS_DIR

log = logging.getLogger("waifu.tts")

SAMPLE_RATE = 24000
ENVELOPE_FPS = 60

# English voices shipped with Kokoro v1.0 with friendly descriptions for the settings UI
VOICE_INFO = {
    "af_heart": "Heart (US) - warm, sweet, very natural",
    "af_bella": "Bella (US) - bright, expressive",
    "af_nicole": "Nicole (US) - soft, whispery",
    "af_sky": "Sky (US) - light, youthful",
    "af_sarah": "Sarah (US) - clear, friendly",
    "af_nova": "Nova (US) - smooth",
    "af_aoede": "Aoede (US) - gentle",
    "af_kore": "Kore (US) - calm",
    "af_alloy": "Alloy (US) - neutral",
    "af_jessica": "Jessica (US) - casual",
    "af_river": "River (US) - relaxed",
    "bf_emma": "Emma (UK) - elegant",
    "bf_isabella": "Isabella (UK) - refined",
    "bf_alice": "Alice (UK) - crisp",
    "bf_lily": "Lily (UK) - soft",
    "jf_alpha": "Alpha (JP) - bright, anime-like (best blended)",
    "jf_nezumi": "Nezumi (JP) - soft, young (best blended)",
    "jf_tebukuro": "Tebukuro (JP) - very high (best blended)",
    "jf_gongitsune": "Gongitsune (JP) - storyteller (best blended)",
    "zf_xiaoyi": "Xiaoyi (ZH) - high, clear (best blended)",
    "zf_xiaobei": "Xiaobei (ZH) - light (best blended)",
    "zf_xiaoni": "Xiaoni (ZH) - bright (best blended)",
}

def _imouto(voice: str, speed: float, f0: float, formant: float, rng: float) -> dict:
    return {"voice": voice, "speed": speed, "pitch": 1.0, "style_on": True,
            "style_f0": f0, "style_formant": formant, "style_range": rng}


def _plain(voice: str, speed: float, pitch: float = 1.0) -> dict:
    return {"voice": voice, "speed": speed, "pitch": pitch, "style_on": False,
            "style_f0": 300, "style_formant": 1.0, "style_range": 1.0}


# Built-in voice presets. The "imouto" ones are young anime-girl voices: a natural English Kokoro voice blended
# with a higher Japanese/Chinese one, then re-voiced with PSOLA (higher pitch, slightly smaller vocal tract,
# livelier intonation). Measured ~290-320 Hz median pitch, fully intelligible to speech recognition.
VOICE_PRESETS = {
    "Sweet imouto": _imouto("af_heart:50,jf_alpha:50", 1.05, 300, 1.08, 1.3),
    "Bright imouto": _imouto("af_bella:40,zf_xiaoyi:60", 1.06, 310, 1.06, 1.3),
    "Genki imouto": _imouto("jf_alpha:60,af_jessica:40", 1.1, 320, 1.08, 1.45),
    "Soft imouto": _imouto("af_heart:50,jf_nezumi:50", 1.0, 290, 1.1, 1.2),
    "Young Heart": _imouto("af_heart", 1.05, 300, 1.12, 1.3),
    "Grown-up sweet": _plain("af_heart:70,af_bella:30", 1.05, 1.04),
    "Grown-up elegant": _plain("bf_emma:70,af_heart:30", 1.0, 1.02),
    "Natural": _plain("af_heart", 1.0),
}


def style_from_settings(v: dict) -> dict | None:
    """Voice styling parameters from a voice settings dict (None = plain Kokoro voice)."""
    if not v or not v.get("style_on"):
        return None
    return {"f0": float(v.get("style_f0", 300)), "formant": float(v.get("style_formant", 1.0)),
            "range": float(v.get("style_range", 1.0))}


def restyle(audio: np.ndarray, sr: int, style: dict) -> np.ndarray:
    """PSOLA re-voicing (Praat 'Change gender'): new median pitch, formant shift, intonation range; same duration."""
    if len(audio) < sr * 0.12:
        return audio
    try:
        import parselmouth
        snd = parselmouth.Sound(audio.astype(np.float64), sampling_frequency=sr)
        f0 = float(min(420.0, max(0.0, style.get("f0", 0.0))))
        formant = float(min(1.25, max(0.85, style.get("formant", 1.0))))
        rng = float(min(2.0, max(0.5, style.get("range", 1.0))))
        out = parselmouth.praat.call(snd, "Change gender", 100, 650, formant, f0, rng, 1.0)
        res = np.asarray(out.values[0], dtype=np.float32)
        if abs(len(res) - len(audio)) > sr * 0.01:  # keep lip-sync timings valid
            import soxr
            res = soxr.resample(res, len(res), len(audio))[: len(audio)].astype(np.float32)
        return res[: len(audio)] if len(res) >= len(audio) else np.pad(res, (0, len(audio) - len(res)))
    except Exception as exc:  # never lose a sentence over styling
        log.warning("Voice styling failed: %s", exc)
        return audio

# Phoneme -> viseme class
_VISEME_MAP = {}
for ch in "aɑæɐʌ":
    _VISEME_MAP[ch] = "A"
for ch in "iɪɨᵻjy":
    _VISEME_MAP[ch] = "I"
for ch in "uʊwɯʉɥ":
    _VISEME_MAP[ch] = "U"
for ch in "eɛəɚɜœø":
    _VISEME_MAP[ch] = "E"
for ch in "oɔɒ":
    _VISEME_MAP[ch] = "O"
for ch in "mbpβɸ":
    _VISEME_MAP[ch] = "M"
for ch in "fv":
    _VISEME_MAP[ch] = "F"
for ch in "ʃʒʧʤɹrɻ":
    _VISEME_MAP[ch] = "R"
for ch in "tdnlszkɡghŋθðɾçxʔɲɴ":
    _VISEME_MAP[ch] = "C"
for ch in " ,.!?;:—…\"'":
    _VISEME_MAP[ch] = "-"


@dataclass
class SpeechAudio:
    pcm16: bytes
    sample_rate: int
    duration: float
    visemes: list = field(default_factory=list)   # [[start, end, viseme], ...]
    envelope: list = field(default_factory=list)  # loudness 0..255 at ENVELOPE_FPS
    word_times: list = field(default_factory=list)  # start time of each spoken word


def parse_voice_spec(spec: str) -> list[tuple[str, float]]:
    parts = []
    for item in (spec or "af_heart").split(","):
        item = item.strip()
        if not item:
            continue
        if ":" in item:
            name, w = item.split(":", 1)
            try:
                weight = float(w)
            except ValueError:
                weight = 1.0
        else:
            name, weight = item, 1.0
        parts.append((name.strip(), max(0.0, weight)))
    return parts or [("af_heart", 1.0)]


_TIME_RE = re.compile(r"\b(\d{1,2}):(\d{2})\s*([AaPp])\.?\s*[Mm]\.?")
_TIME24_RE = re.compile(r"\b(\d{1,2}):(\d{2})\b")


def normalize_for_tts(text: str) -> str:
    def ampm(m: re.Match) -> str:
        h, mnt, ap = int(m.group(1)), int(m.group(2)), m.group(3).upper()
        mm = "" if mnt == 0 else (f" oh {mnt}" if mnt < 10 else f" {mnt}")
        return f"{h}{mm} {'A M' if ap == 'A' else 'P M'}"

    text = _TIME_RE.sub(ampm, text)
    text = _TIME24_RE.sub(lambda m: f"{int(m.group(1))}" + ("" if m.group(2) == "00" else (
        f" oh {int(m.group(2))}" if int(m.group(2)) < 10 else f" {m.group(2)}")), text)
    text = text.replace("&", " and ").replace("%", " percent").replace("+", " plus ")
    text = re.sub(r"\bw/\b", "with", text)
    text = re.sub(r"\bpls\b|\bplz\b", "please", text, flags=re.I)
    text = re.sub(r"\bu\b", "you", text)
    text = re.sub(r"\blol\b", "haha", text, flags=re.I)
    text = re.sub(r"\bomg\b", "oh my gosh", text, flags=re.I)
    # Anime stutters like "B-but" would be read as the letter "bee"; keep just the word
    text = re.sub(r"\b([A-Za-z])-(?=\1)", "", text, flags=re.I)
    return text


class KokoroTTS:
    def __init__(self, threads: int | None = None):
        self.threads = threads or min(8, max(2, (os.cpu_count() or 8) // 2))
        self._lock = threading.Lock()
        self.kokoro = None
        self.has_timings = False
        self._voice_cache: dict[str, np.ndarray] = {}

    def load(self) -> None:
        import onnxruntime as rt
        from kokoro_onnx import Kokoro

        model = TTS_DIR / "kokoro-v1.0-timestamped.onnx"
        if not model.exists():
            model = TTS_DIR / "kokoro-v1.0.onnx"
        so = rt.SessionOptions()
        so.intra_op_num_threads = self.threads
        so.inter_op_num_threads = 1
        so.graph_optimization_level = rt.GraphOptimizationLevel.ORT_ENABLE_ALL
        so.log_severity_level = 3
        t0 = time.perf_counter()
        sess = rt.InferenceSession(str(model), sess_options=so, providers=["CPUExecutionProvider"])
        self.kokoro = Kokoro.from_session(sess, str(TTS_DIR / "voices-v1.0.bin"))
        outputs = [o.name for o in sess.get_outputs()]
        if len(outputs) > 1 and "dur" in outputs[1]:
            self.kokoro.has_timings = True
        self.has_timings = bool(self.kokoro.has_timings)
        log.info("Kokoro loaded (%s, timings=%s, threads=%d) in %.1fs", model.name, self.has_timings,
                 self.threads, time.perf_counter() - t0)
        # Warm-up so the first real sentence is fast
        self.synthesize("Hi.", "af_heart", 1.0, 1.0)

    def voices(self) -> list[str]:
        return sorted(v for v in self.kokoro.get_voices() if v[:2] in ("af", "bf"))

    def style_for(self, spec: str) -> np.ndarray:
        if spec in self._voice_cache:
            return self._voice_cache[spec]
        parts = [(n, w) for n, w in parse_voice_spec(spec) if n in self.kokoro.voices]
        if not parts:
            parts = [("af_heart", 1.0)]
        total = sum(w for _, w in parts) or 1.0
        style = sum(self.kokoro.get_voice_style(n) * (w / total) for n, w in parts)
        style = np.asarray(style, dtype=np.float32)
        self._voice_cache[spec] = style
        return style

    def synthesize(self, text: str, voice: str = "af_heart", speed: float = 1.0,
                   pitch: float = 1.0, styling: dict | None = None) -> SpeechAudio | None:
        text = normalize_for_tts(text).strip()
        if not text:
            return None
        pitch = float(min(1.25, max(0.85, pitch or 1.0)))
        speed = float(min(1.6, max(0.6, speed or 1.0)))
        style = self.style_for(voice)
        # Pitch lift: synthesize slower then resample faster -> same duration, higher pitch & formants
        gen_speed = max(0.5, min(2.0, speed / pitch))
        with self._lock:
            try:
                audio, sr, timings = self.kokoro.create_timed(text, voice=style, speed=gen_speed, lang="en-us",
                                                              sentence_pause=0.18, clause_pause=0.08)
            except Exception as exc:
                log.warning("TTS failed for %r: %s", text, exc)
                return None
        audio = np.asarray(audio, dtype=np.float32)
        if abs(pitch - 1.0) > 1e-3:
            import soxr
            audio = soxr.resample(audio, sr * pitch, sr, quality="HQ").astype(np.float32)
            timings = [type(t)(t.phoneme, t.start / pitch, t.end / pitch) for t in timings]
        if styling:
            audio = restyle(audio, sr, styling)
        # Gentle fade in/out to avoid clicks between chunks
        fade = min(len(audio) // 4, int(0.006 * sr))
        if fade > 0:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            audio[:fade] *= ramp
            audio[-fade:] *= ramp[::-1]
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        if peak > 0.98:
            audio *= 0.98 / peak
        duration = len(audio) / sr
        pcm16 = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
        return SpeechAudio(
            pcm16=pcm16,
            sample_rate=sr,
            duration=duration,
            visemes=self._visemes(timings, duration),
            envelope=self._envelope(audio, sr),
            word_times=self._word_times(timings),
        )

    @staticmethod
    def _visemes(timings, duration: float) -> list:
        track: list[list] = []
        for t in timings or []:
            ph = t.phoneme
            if ph in "ˈˌ↓→↗↘ʰʲ":
                continue
            if ph == "ː":
                if track:
                    track[-1][1] = round(t.end, 3)
                continue
            vis = _VISEME_MAP.get(ph, "C")
            start, end = round(t.start, 3), round(t.end, 3)
            if end <= start:
                continue
            if track and track[-1][2] == vis and abs(track[-1][1] - start) < 0.02:
                track[-1][1] = end
            else:
                track.append([start, end, vis])
        return track

    @staticmethod
    def _word_times(timings) -> list:
        """Start time of each word (a word = run of phonemes between spaces/punctuation)."""
        out, in_word = [], False
        for t in timings or []:
            is_sep = t.phoneme in " ,.!?;:—…"
            if not is_sep and not in_word:
                out.append(round(t.start, 3))
                in_word = True
            elif is_sep:
                in_word = False
        return out

    @staticmethod
    def _envelope(audio: np.ndarray, sr: int) -> list:
        hop = max(1, sr // ENVELOPE_FPS)
        n = len(audio) // hop
        if n == 0:
            return []
        frames = audio[: n * hop].reshape(n, hop)
        rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-9)
        db = 20 * np.log10(rms + 1e-9)
        # Map roughly -50dB..-12dB to 0..1
        norm = np.clip((db + 50.0) / 38.0, 0.0, 1.0)
        return [int(v * 255) for v in norm]
