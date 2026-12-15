"""FastAPI app: serves the renderer, REST API for settings/memory, and the realtime WebSocket."""
from __future__ import annotations

import asyncio
import io
import json
import logging
import time
import wave
from contextlib import asynccontextmanager

import psutil
from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import LIVE2D_DIR, LLAMA_DIR, RENDERER_DIR, Settings, ensure_dirs
from .conversation import Companion
from .hub import Hub
from .llm import LlamaServer, LLMClient, available_llm_models
from .memory import Memory
from .persona import ARCHETYPES, RELATIONSHIPS
from .proactive import ProactiveEngine
from .textproc import strip_tags
from .tts import VOICE_INFO, VOICE_PRESETS, KokoroTTS, style_from_settings
from .gpu import memory as gpu_memory

log = logging.getLogger("waifu.server")


def _kill_stale_llama() -> None:
    exe = str((LLAMA_DIR / "llama-server.exe").resolve()).lower()
    for p in psutil.process_iter(["name", "exe"]):
        try:
            if (p.info["name"] or "").lower().startswith("llama-server") and (p.info["exe"] or "").lower() == exe:
                log.warning("Killing stale llama-server pid %s", p.pid)
                p.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue


def create_app() -> FastAPI:
    ensure_dirs()
    settings = Settings()
    memory = Memory()
    hub = Hub()
    llama = LlamaServer(port=int(settings.get("llm.port", 8081)))
    llm = LLMClient(llama.base_url)
    tts = KokoroTTS()
    companion = Companion(settings, memory, llm, tts, hub)
    proactive = ProactiveEngine(companion)
    status = {"llm": "pending", "tts": "pending", "error": None}
    devices = {"llm": "gpu"}
    clients_ready = {"value": False}

    async def broadcast_status() -> None:
        await hub.send({"type": "status", "status": status, "ready": companion.ready})

    async def start_llm() -> None:
        loop = asyncio.get_running_loop()
        cfg = settings.get("llm", {})
        status["llm"] = "loading"
        await broadcast_status()

        def _start() -> bool:
            _kill_stale_llama()
            devices["llm"] = "gpu"
            llama.start(cfg.get("model_file"), context=int(cfg.get("context", 8192)),
                        gpu_layers=int(cfg.get("gpu_layers", 99)))
            if llama.wait_ready(180):
                return True
            devices["llm"] = "gpu+cpu"
            log.warning("llama-server failed with full GPU offload; retrying with automatic GPU/CPU split.\n%s",
                        llama.tail_log(12))
            llama.start(cfg.get("model_file"), context=int(cfg.get("context", 8192)), auto_fit=True)
            return llama.wait_ready(240)

        try:
            ok = await loop.run_in_executor(None, _start)
        except Exception as exc:
            ok = False
            status["error"] = str(exc)
        if not ok:
            status["llm"] = "error"
            status["error"] = status["error"] or ("The AI model failed to start. Log:\n" + llama.tail_log(15))
            log.error("llama-server failed: %s", status["error"])
        else:
            status["llm"] = "ready"
        await broadcast_status()

    async def load_tts() -> None:
        loop = asyncio.get_running_loop()
        status["tts"] = "loading"
        try:
            await loop.run_in_executor(companion.tts_pool, tts.load)
            status["tts"] = "ready"
        except Exception as exc:
            log.exception("TTS load failed")
            status["tts"] = "error"
            status["error"] = f"Voice failed to load: {exc}"
        await broadcast_status()

    async def boot() -> None:
        t0 = time.time()

        async def brain() -> None:
            await start_llm()
            if status["llm"] == "ready":
                await companion.prewarm()

        await asyncio.gather(brain(), load_tts())
        companion.ready = status["llm"] == "ready" and status["tts"] == "ready"
        log.info("Boot finished in %.1fs: %s", time.time() - t0, status)
        await broadcast_status()
        if companion.ready and clients_ready["value"]:
            await companion.greet()

    def _quiet_exceptions(loop, context):
        exc = context.get("exception")
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return  # a client went away; harmless on Windows' proactor loop
        loop.default_exception_handler(context)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        asyncio.get_running_loop().set_exception_handler(_quiet_exceptions)
        asyncio.create_task(boot())
        proactive.start()
        companion.memory.set_state("last_started", time.time())
        yield
        memory.set_state("last_seen", time.time())
        llama.stop()
        await llm.close()

    app = FastAPI(title="Hiyori", version=__version__, lifespan=lifespan)

    @app.middleware("http")
    async def fresh_ui(request, call_next):
        # Her pages and scripts must never come from a stale browser cache, or an update doesn't show up
        # (Electron kept the old Settings code). Models and libraries can stay cached.
        response = await call_next(request)
        if request.method == "GET" and not request.url.path.startswith(("/api/", "/live2d/", "/vendor/")):
            response.headers["Cache-Control"] = "no-cache"
        return response
    app.state.companion = companion

    # ------------------------------------------------------------------ REST
    @app.get("/api/health")
    async def health():
        return {"ok": True, "ready": companion.ready, "status": status, "version": __version__}

    @app.get("/api/devices")
    async def get_devices():
        """Where each part of her runs, and the GPU's memory."""
        mem = await asyncio.get_running_loop().run_in_executor(None, gpu_memory)
        return {**devices, "tts": "cpu", "llm_model": settings.get("llm.model_file"), "gpu": mem}

    @app.get("/api/settings")
    async def get_settings():
        return settings.all()

    @app.post("/api/settings")
    async def post_settings(patch: dict = Body(...)):
        before = settings.all()
        new = settings.update(patch)
        await apply_settings(before, new)
        await hub.send({"type": "settings", "settings": new})
        return new

    async def apply_settings(before: dict, new: dict) -> None:
        persona_keys = ("character", "user_name", "user_pronouns")
        if companion.ready and any(before.get(k) != new.get(k) for k in persona_keys):
            asyncio.create_task(companion.prewarm())
        llm_keys = ("model_file", "context", "gpu_layers")
        if any(before.get("llm", {}).get(k) != new.get("llm", {}).get(k) for k in llm_keys):
            async def restart_llm():
                companion.ready = False
                await companion.interrupt("restart")
                await start_llm()
                if status["llm"] == "ready":
                    await companion.prewarm()
                companion.ready = status["llm"] == "ready" and status["tts"] == "ready"
                await broadcast_status()
            asyncio.create_task(restart_llm())

    @app.get("/api/options")
    async def options():
        return {
            "personalities": {k: {"label": v["label"], "description": v["description"], "voice": v["voice"]}
                              for k, v in ARCHETYPES.items()},
            "relationships": {k: v.replace("{user}", "you") for k, v in RELATIONSHIPS.items()},
            "voices": VOICE_INFO,
            "voice_presets": VOICE_PRESETS,
            "llm_models": available_llm_models(),
        }

    @app.post("/api/setup")
    async def setup(data: dict = Body(...)):
        patch = {
            "setup_done": True,
            "user_name": str(data.get("user_name", "")).strip()[:40],
            "user_pronouns": str(data.get("user_pronouns", "")).strip()[:20],
            "character": {k: v for k, v in (data.get("character") or {}).items()},
        }
        if data.get("voice"):
            patch["voice"] = data["voice"]
        before = settings.all()
        new = settings.update(patch)
        await apply_settings(before, new)
        await hub.send({"type": "settings", "settings": new})
        if companion.ready:
            companion.greeted = False
            await companion.greet()
        return new

    @app.post("/api/voice/preview")
    async def voice_preview(data: dict = Body(...)):
        if status["tts"] != "ready":
            raise HTTPException(503, "Voice is still loading")
        loop = asyncio.get_running_loop()
        text = str(data.get("text") or f"Hi! I'm {companion.char_name}. Do you like how I sound?")[:300]
        audio = await loop.run_in_executor(companion.tts_pool, tts.synthesize, text,
                                           str(data.get("voice", "af_heart")), float(data.get("speed", 1.0)),
                                           float(data.get("pitch", 1.0)), style_from_settings(data))
        if audio is None:
            raise HTTPException(400, "Could not synthesize")
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(audio.sample_rate)
            w.writeframes(audio.pcm16)
        return Response(buf.getvalue(), media_type="audio/wav")

    @app.get("/api/memory")
    async def get_memory():
        return {
            "facts": [vars(f) for f in memory.facts()],
            "summaries": memory.summaries(20),
            "reminders": memory.pending_reminders(),
            "relationship": memory.relationship(),
        }

    @app.post("/api/memory/fact")
    async def add_fact(data: dict = Body(...)):
        fid = memory.add_fact(str(data.get("text", "")), category=str(data.get("category", "user")),
                              importance=float(data.get("importance", 4)))
        return {"id": fid}

    @app.put("/api/memory/fact/{fid}")
    async def edit_fact(fid: int, data: dict = Body(...)):
        memory.update_fact(fid, text=data.get("text"), importance=data.get("importance"))
        return {"ok": True}

    @app.delete("/api/memory/fact/{fid}")
    async def delete_fact(fid: int):
        memory.delete_fact(fid)
        return {"ok": True}

    @app.delete("/api/reminder/{rid}")
    async def delete_reminder(rid: int):
        memory.delete_reminder(rid)
        return {"ok": True}

    @app.get("/api/history")
    async def history(limit: int = 80):
        rows = memory.recent_messages(min(500, max(1, limit)))
        return [{"id": r["id"], "ts": r["ts"], "role": r["role"], "kind": r["kind"], "emotion": r["emotion"],
                 "text": strip_tags(r["content"])} for r in rows]

    @app.delete("/api/history")
    async def clear_history():
        await companion.interrupt("clear")
        memory.clear_history()
        memory.set_state("window_start_id", 0)
        memory.set_state("facts_last_msg_id", 0)
        memory.set_state("summary_pending_until", 0)
        memory.set_state("summarized_until", 0)
        return {"ok": True}

    @app.post("/api/memory/wipe")
    async def wipe(data: dict = Body(...)):
        if data.get("confirm") != "forget everything":
            raise HTTPException(400, "Confirmation phrase missing")
        await companion.interrupt("clear")
        memory.wipe_everything()
        settings.update({"setup_done": False})
        companion.greeted = False
        return {"ok": True}

    # ------------------------------------------------------------- websocket
    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await ws.accept()
        await hub.add(ws)
        await ws.send_text(json.dumps({
            "type": "hello", "settings": settings.all(), "ready": companion.ready, "status": status,
            "state": companion.state, "version": __version__,
        }))
        try:
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    continue   # no audio comes in any more: chat is typed
                text = msg.get("text")
                if not text:
                    continue
                try:
                    data = json.loads(text)
                except json.JSONDecodeError:
                    continue
                await handle_client_message(data)
        except WebSocketDisconnect:
            pass
        except Exception:
            log.exception("websocket error")
        finally:
            await hub.remove(ws)

    async def handle_client_message(data: dict) -> None:
        t = data.get("type")
        if t == "chat":
            await companion.user_message(str(data.get("text", ""))[:4000], source="text")
        elif t == "interrupt":
            await companion.interrupt("user")
        elif t == "playback":
            await companion.on_playback(int(data.get("turn", 0)), int(data.get("seq", 0)), str(data.get("event")))
        elif t == "playback_idle":
            await companion.on_playback_idle(int(data.get("turn", 0)))
        elif t == "touch":
            await companion.on_touch(str(data.get("area", "body")), str(data.get("kind", "poke")))
        elif t == "client_ready":
            clients_ready["value"] = True
            if companion.ready:
                await companion.greet()
        elif t == "activity":
            companion.last_user_input = time.time()

    # ---------------------------------------------------------------- static
    @app.get("/")
    async def index():
        return FileResponse(RENDERER_DIR / "index.html")

    app.mount("/live2d", StaticFiles(directory=str(LIVE2D_DIR)), name="live2d")
    app.mount("/", StaticFiles(directory=str(RENDERER_DIR), html=True), name="renderer")

    @app.exception_handler(Exception)
    async def on_error(request, exc):  # pragma: no cover
        log.exception("Unhandled error on %s", request.url)
        return JSONResponse({"error": str(exc)}, status_code=500)

    return app
