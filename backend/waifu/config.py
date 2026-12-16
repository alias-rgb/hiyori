"""Paths and persistent user settings."""
from __future__ import annotations

import copy
import json
import logging
import threading
from pathlib import Path
from typing import Any

log = logging.getLogger("waifu.config")

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
LOG_DIR = DATA_DIR / "logs"
MODELS_DIR = ROOT / "models"
LLM_DIR = MODELS_DIR / "llm"
TTS_DIR = MODELS_DIR / "tts"
RUNTIME_DIR = ROOT / "runtime"
LLAMA_DIR = RUNTIME_DIR / "llama.cpp"
ASSETS_DIR = ROOT / "assets"
LIVE2D_DIR = ASSETS_DIR / "live2d"
RENDERER_DIR = ROOT / "app" / "renderer"
SETTINGS_FILE = DATA_DIR / "settings.json"
DB_FILE = DATA_DIR / "memory.sqlite3"

BACKEND_HOST = "127.0.0.1"
BACKEND_PORT = 8765

CHAR_NAME = "Hiyori"   # the app is all about her

DEFAULT_SETTINGS: dict[str, Any] = {
    "setup_done": False,
    "user_name": "",
    "user_pronouns": "",      # "" = not specified (use their name / they)
    "character": {
        "personality": "sweet",
        "relationship": "girlfriend",
        "custom_persona": "",
        "nickname_for_user": "",
    },
    "voice": {
        "enabled": True,
        "voice": "af_heart",      # "Young Heart" preset (the user's pick)
        "speed": 1.05,
        "pitch": 1.0,
        "style_on": True,         # anime voice styling (PSOLA re-voicing)
        "style_f0": 300,          # target median pitch in Hz
        "style_formant": 1.12,    # >1 = smaller, younger-sounding vocal tract
        "style_range": 1.3,       # >1 = livelier intonation
        "volume": 1.0,
    },
    "llm": {
        "model_file": "Ministral-3-3B-Instruct-2512-Q4_K_M.gguf",
        "context": 8192,
        "gpu_layers": 99,
        "temperature": 0.85,
        "max_reply_tokens": 220,
        "port": 8081,
    },
    "behavior": {
        "proactive": True,
        "idle_chat_minutes": 25,
        "sleep_when_idle_minutes": 15,
        "late_night_reminder": True,
        "subtitles": True,
        "reactions_speak": True,
    },
    "window": {
        "framing": "upper",     # full | upper | close
        "particles": "auto",    # auto (by season) | off | snow | sakura | leaves | fireflies
        "scale": 1.0,
        "always_on_top": True,
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


class Settings:
    """Thread-safe settings store persisted to data/settings.json."""

    def __init__(self, path: Path = SETTINGS_FILE):
        self.path = path
        self._lock = threading.RLock()
        self._data = copy.deepcopy(DEFAULT_SETTINGS)
        self.load()

    def load(self) -> None:
        with self._lock:
            if self.path.exists():
                try:
                    saved = json.loads(self.path.read_text(encoding="utf-8"))
                    for gone in ("name", "model", "nickname_ja"):   # she is always Hiyori, and speaks English
                        (saved.get("character") or {}).pop(gone, None)
                    # chat is typed (no microphone or speech recognition), and she speaks English only
                    for gone in ("mic", "stt", "language", "subtitles_lang", "voice_ja", "user_name_ja",
                                 "user_name_ja_aliases"):
                        saved.pop(gone, None)
                    self._data = _deep_merge(DEFAULT_SETTINGS, saved)
                except Exception as exc:  # corrupted file: keep defaults, back it up
                    log.error("Could not read settings (%s); using defaults", exc)
                    try:
                        self.path.rename(self.path.with_suffix(".broken.json"))
                    except OSError:
                        pass

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)

    def get(self, dotted: str, default: Any = None) -> Any:
        with self._lock:
            node: Any = self._data
            for part in dotted.split("."):
                if not isinstance(node, dict) or part not in node:
                    return default
                node = node[part]
            return copy.deepcopy(node)

    def all(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._data)

    def update(self, patch: dict) -> dict:
        """Deep-merge a partial settings dict, save, and return the new settings."""
        with self._lock:
            self._data = _deep_merge(self._data, patch)
            self.save()
            return copy.deepcopy(self._data)


def ensure_dirs() -> None:
    for d in (DATA_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)
