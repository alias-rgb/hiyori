"""llama.cpp server process management and an async streaming chat client."""
from __future__ import annotations

import asyncio
import ctypes
import json
import logging
import os
import subprocess
import sys
import time
from collections.abc import AsyncIterator
from pathlib import Path

import httpx

from .config import LLAMA_DIR, LLM_DIR, LOG_DIR

log = logging.getLogger("waifu.llm")

CHAT_SLOT = 0
BACKGROUND_SLOT = 1


# --------------------------------------------------------------------------------------
# Windows job object: child processes die together with the backend, even on a crash.
# --------------------------------------------------------------------------------------
class _JobObject:
    def __init__(self) -> None:
        self.handle = None
        if sys.platform != "win32":
            return
        try:
            kernel32 = ctypes.windll.kernel32
            self.handle = kernel32.CreateJobObjectW(None, None)

            class IO_COUNTERS(ctypes.Structure):
                _fields_ = [(n, ctypes.c_ulonglong) for n in (
                    "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

            class BASIC(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", ctypes.c_uint32),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", ctypes.c_uint32),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", ctypes.c_uint32),
                    ("SchedulingClass", ctypes.c_uint32),
                ]

            class EXTENDED(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", BASIC),
                    ("IoInfo", IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            info = EXTENDED()
            info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            kernel32.SetInformationJobObject(self.handle, 9, ctypes.byref(info), ctypes.sizeof(info))
        except Exception as exc:  # pragma: no cover - best effort only
            log.warning("Job object unavailable: %s", exc)
            self.handle = None

    def assign(self, proc: subprocess.Popen) -> None:
        if not self.handle:
            return
        try:
            kernel32 = ctypes.windll.kernel32
            h = kernel32.OpenProcess(0x1F0FFF, False, proc.pid)
            kernel32.AssignProcessToJobObject(self.handle, h)
            kernel32.CloseHandle(h)
        except Exception as exc:  # pragma: no cover
            log.warning("Could not assign process to job: %s", exc)


JOB = _JobObject()


class LlamaServer:
    """Starts/stops llama-server.exe with the configured model."""

    def __init__(self, port: int = 8081):
        self.port = port
        self.proc: subprocess.Popen | None = None
        self.model_file: str | None = None
        self._log_fp = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def exe(self) -> Path:
        name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
        return LLAMA_DIR / name

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, model_file: str, context: int = 8192, gpu_layers: int = 99, parallel: int = 2,
              auto_fit: bool = False) -> None:
        self.stop()
        model_path = LLM_DIR / model_file
        if not model_path.exists():
            raise FileNotFoundError(f"LLM model not found: {model_path}")
        if not self.exe().exists():
            raise FileNotFoundError(f"llama-server not found: {self.exe()}")
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        # Each slot gets context/parallel tokens; slot 0 = conversation, slot 1 = background jobs
        args = [
            str(self.exe()),
            "-m", str(model_path),
            "-c", str(context * parallel),
            "-np", str(parallel),
            "-fa", "on",
            "-ctk", "q8_0", "-ctv", "q8_0",
            # smaller working buffer: ~50-100 MB more GPU memory for her voice; prompts are mostly cached,
            # so the slower prompt reading costs only milliseconds per turn
            "-ub", "256",
            "--reasoning", "off",
            "--no-webui",
            "--host", "127.0.0.1",
            "--port", str(self.port),
        ]
        if auto_fit:
            # Not enough free VRAM (e.g. a game is running): let llama.cpp split layers between GPU and CPU
            args += ["--fit", "on", "--fit-target", "256"]
        else:
            args += ["-ngl", str(gpu_layers), "--fit", "off"]
        self._log_fp = open(LOG_DIR / "llama-server.log", "w", encoding="utf-8", errors="replace")
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        log.info("Starting llama-server: %s", " ".join(args))
        self.proc = subprocess.Popen(args, stdout=self._log_fp, stderr=subprocess.STDOUT,
                                     cwd=str(LLAMA_DIR), creationflags=flags)
        JOB.assign(self.proc)
        self.model_file = model_file

    def wait_ready(self, timeout: float = 120.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not self.running():
                return False
            try:
                r = httpx.get(self.base_url + "/health", timeout=2)
                if r.status_code == 200 and r.json().get("status") == "ok":
                    return True
            except Exception:
                pass
            time.sleep(0.5)
        return False

    def stop(self) -> None:
        if self.proc is not None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=8)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None
        if self._log_fp:
            try:
                self._log_fp.close()
            except Exception:
                pass
            self._log_fp = None

    def tail_log(self, n: int = 30) -> str:
        p = LOG_DIR / "llama-server.log"
        if not p.exists():
            return ""
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-n:])


class LLMClient:
    """OpenAI-compatible streaming client for llama-server."""

    def __init__(self, base_url: str):
        self.base_url = base_url
        self.http = httpx.AsyncClient(base_url=base_url, timeout=httpx.Timeout(180.0, connect=5.0))
        self.sampling = {"temperature": 0.85, "top_p": 0.95, "min_p": 0.05, "top_k": 64,
                         "repeat_penalty": 1.05,
                         # DRY: penalize re-using any 5+ token phrase already in the conversation (stops parroting
                         # earlier lines) while short words and her user's name (4 tokens) stay free
                         "dry_multiplier": 0.8, "dry_base": 1.75, "dry_allowed_length": 4,
                         "dry_penalty_last_n": 2048}

    async def close(self) -> None:
        await self.http.aclose()

    async def stream_chat(self, messages: list[dict], *, max_tokens: int = 220, slot: int = CHAT_SLOT,
                          temperature: float | None = None, stop: list[str] | None = None) -> AsyncIterator[str]:
        payload = {
            "messages": messages,
            "stream": True,
            "max_tokens": max_tokens,
            "cache_prompt": True,
            "id_slot": slot,
            **self.sampling,
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if stop:
            payload["stop"] = stop
        async with self.http.stream("POST", "/v1/chat/completions", json=payload) as resp:
            if resp.status_code != 200:
                body = (await resp.aread()).decode("utf-8", "replace")
                raise RuntimeError(f"LLM error {resp.status_code}: {body[:400]}")
            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data = line[6:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue
                for choice in chunk.get("choices", []):
                    delta = (choice.get("delta") or {}).get("content")
                    if delta:
                        yield delta

    async def complete(self, messages: list[dict], *, max_tokens: int = 400, slot: int = BACKGROUND_SLOT,
                       temperature: float = 0.3, json_schema: dict | None = None) -> str:
        payload = {
            "messages": messages,
            "stream": False,
            "max_tokens": max_tokens,
            "cache_prompt": True,
            "id_slot": slot,
            "temperature": temperature,
            "top_p": 0.9,
            "min_p": 0.05,
        }
        if json_schema is not None:
            payload["response_format"] = {"type": "json_object", "schema": json_schema}
        resp = await self.http.post("/v1/chat/completions", json=payload)
        if resp.status_code != 200:
            raise RuntimeError(f"LLM error {resp.status_code}: {resp.text[:400]}")
        data = resp.json()
        return (data["choices"][0]["message"].get("content") or "").strip()

    async def healthy(self) -> bool:
        try:
            r = await self.http.get("/health", timeout=2)
            return r.status_code == 200
        except Exception:
            return False


def available_llm_models() -> list[dict]:
    out = []
    if LLM_DIR.exists():
        for p in sorted(LLM_DIR.glob("*.gguf")):
            if p.name.startswith("mmproj"):
                continue
            out.append({"file": p.name, "size_gb": round(p.stat().st_size / 1e9, 2)})
    return out


async def wait_until_healthy(client: LLMClient, timeout: float = 120.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if await client.healthy():
            return True
        await asyncio.sleep(0.5)
    return False


os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
