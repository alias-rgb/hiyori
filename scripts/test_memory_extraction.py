"""Run the fact extractor on a staged conversation using a throwaway database (needs llama-server on :8081)."""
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

CONVO = [
    ("user", "hi! i just got back from my part time job at the cafe"),
    ("assistant", "[happy] Welcome back! [love] I bet you smelled like coffee all day. I love cozy slice-of-life anime about cafes, you know."),
    ("user", "haha yeah. my exam for data structures is next monday so i'm kinda stressed"),
    ("assistant", "[worried] Oh no, that sounds stressful. [happy] You should take breaks and maybe listen to some mellow music!"),
    ("user", "remind me in 20 minutes to start revising"),
    ("assistant", "[happy] Got it, I'll remind you in twenty minutes!"),
    ("user", "also my cat Mochi keeps sitting on my keyboard lol"),
    ("assistant", "[laugh] Mochi sounds adorable! My favorite animal is definitely cats too."),
]


async def main():
    tmp = Path(tempfile.mkdtemp())
    settings = Settings(tmp / "settings.json")
    settings.update({"user_name": "Akira"})
    memory = Memory(tmp / "mem.sqlite3")
    for role, text in CONVO:
        memory.add_message(role, text)
    llm = LLMClient("http://127.0.0.1:8081")
    comp = Companion(settings, memory, llm, tts=None, hub=Hub())
    await comp._extract_facts(force=True)
    for f in memory.facts():
        print(f"[{f.category:4}] ({f.importance:.0f}) {f.text}")
    await llm.close()


asyncio.run(main())
