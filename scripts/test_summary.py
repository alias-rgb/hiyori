"""Fill a throwaway memory with a long history, then check window shifting, summaries and chunked fact extraction."""
import asyncio
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from waifu.config import Settings  # noqa: E402
import waifu.conversation as conv  # noqa: E402
from waifu.conversation import Companion, est_tokens  # noqa: E402

conv.HISTORY_BUDGET_TOKENS = 1500
conv.HISTORY_KEEP_TOKENS = 800
from waifu.hub import Hub  # noqa: E402
from waifu.llm import LLMClient  # noqa: E402
from waifu.memory import Memory  # noqa: E402

TOPICS = [
    ("i study computer science, second year", "[excited] Computer science! That's so cool. Do you like it?"),
    ("my favorite subject is algorithms", "[happy] Algorithms suit you, you're a puzzle solver."),
    ("i hate the operating systems class", "[pout] Boo, OS class! I'll cheer you through it."),
    ("my sister Yui is 14 and loves idols", "[laugh] Yui sounds adorable! Which idol group?"),
    ("i play guitar, anime openings mostly", "[excited] A guitarist! You have to play for me sometime."),
    ("i'm learning the Your Lie in April opening", "[love] That song is so beautiful... I'd love to hear it."),
    ("my favorite food is tonkotsu ramen", "[happy] Tonkotsu ramen is the best on cold days!"),
    ("i want to visit Kyoto in April", "[excited] Cherry blossoms in Kyoto, that's a dream trip!"),
]


async def main():
    tmp = Path(tempfile.mkdtemp())
    settings = Settings(tmp / "settings.json")
    settings.update({"user_name": "Akira"})
    memory = Memory(tmp / "mem.sqlite3")
    filler = " We talked about it for a while and it was really fun to chat about all the little details."
    for rnd in range(4):
        for u, a in TOPICS:
            memory.add_message("user", u + (filler if rnd else ""))
            memory.add_message("assistant", a + (filler if rnd else ""))
    llm = LLMClient("http://127.0.0.1:8081")
    comp = Companion(settings, memory, llm, tts=None, hub=Hub())
    rows_before = memory.messages_after(0, 1000)
    print("messages:", len(rows_before), "est tokens:", sum(est_tokens(r["content"]) for r in rows_before))
    msgs = comp._build_messages(None, [])
    print("window start id:", memory.get_state("window_start_id"), "| prompt messages:", len(msgs),
          "| prompt est tokens:", sum(est_tokens(m["content"]) for m in msgs))
    await comp._summarize_dropped()
    for s in memory.summaries(5):
        print("SUMMARY:", s["text"])
    await comp._extract_facts(force=True)
    print("FACTS:")
    for f in memory.facts():
        print(f"  [{f.category}] ({f.importance:.0f}) {f.text}")
    await llm.close()


asyncio.run(main())
