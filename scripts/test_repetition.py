"""Scripted session (chat, repeated pokes and headpats) through the real conversation engine, text only.

  python scripts/test_repetition.py [nodry]     (needs llama-server on :8081)
"""
import asyncio
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from waifu.config import Settings  # noqa: E402
from waifu.conversation import Companion  # noqa: E402
from waifu.hub import Hub  # noqa: E402
from waifu.llm import LLMClient  # noqa: E402
from waifu.memory import Memory  # noqa: E402

NODRY = "nodry" in sys.argv

SCRIPT = [
    ("chat", "I'm home!"),
    ("touch", ("face", "poke")),
    ("touch", ("face", "poke")),
    ("touch", ("face", "poke")),
    ("touch", ("head", "pat")),
    ("touch", ("head", "pat")),
    ("chat", "What did you do while I was gone?"),
    ("chat", "Tell me something fun."),
    ("chat", "Okay, I'm going to cook dinner now."),
]


async def main():
    tmp = Path(tempfile.mkdtemp())
    settings = Settings(tmp / "settings.json")
    settings.update({"setup_done": True, "user_name": "Akira", "voice": {"enabled": False}})
    memory = Memory(tmp / "mem.sqlite3")
    llm = LLMClient("http://127.0.0.1:8081")
    if NODRY:
        llm.sampling["dry_multiplier"] = 0.0
    comp = Companion(settings, memory, llm, tts=None, hub=Hub())
    comp.ready = True
    for kind, arg in SCRIPT:
        if kind == "chat":
            print(f"YOU : {arg}")
            await comp.user_message(arg)
        else:
            comp._touch_last = 0  # skip the 25 s cool-down for the test
            print(f"YOU : *{arg[1]}s her {arg[0]}*")
            await comp.on_touch(*arg)
        if comp._turn_task:
            await comp._turn_task
        reply = memory.recent_messages(1)[-1]["content"]
        print(f"HER : {reply}\n")
    await llm.close()


asyncio.run(main())
