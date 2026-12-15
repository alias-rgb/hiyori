"""Long conversation stress test (text-only): exercises history window shifting, summaries and fact extraction."""
import asyncio
import json
import time

import httpx
import websockets

MESSAGES = [
    "hey, it's me again", "i study computer science at university, second year", "my favorite subject is algorithms",
    "but i hate operating systems class honestly", "i have a younger sister named Yui, she's 14",
    "she's obsessed with idol groups lol", "i play guitar in my free time, mostly anime openings",
    "right now i'm learning the opening of your lie in april", "it's really hard, the piano parts are crazy",
    "do you like music?", "what's your favorite season?", "mine is autumn, i love the cold air",
    "i'm planning a trip to kyoto in april with my friends", "we want to see the cherry blossoms",
    "have you ever imagined traveling?", "i drink way too much coffee, like 4 cups a day",
    "my mom keeps telling me to sleep earlier", "i usually sleep around 2am", "okay okay i'll try to sleep earlier",
    "what should i eat for dinner?", "maybe ramen, i love tonkotsu ramen", "do you remember my sister's name?",
    "and what instrument do i play?", "thanks for listening to me today",
]


async def main():
    httpx.post("http://127.0.0.1:8765/api/settings", json={"voice": {"enabled": False}})
    t_all = time.perf_counter()
    async with websockets.connect("ws://127.0.0.1:8765/ws", max_size=16 << 20) as ws:
        await ws.recv()
        for text in MESSAGES:
            await ws.send(json.dumps({"type": "chat", "text": text}))
            t0 = time.perf_counter()
            while True:
                m = await asyncio.wait_for(ws.recv(), timeout=120)
                if isinstance(m, bytes):
                    continue
                d = json.loads(m)
                if d["type"] == "turn_end":
                    await ws.send(json.dumps({"type": "playback_idle", "turn": d["turn"]}))
                    print(f"[{time.perf_counter() - t0:4.1f}s] {text!r}\n      -> {d['text'][:150]!r}")
                    break
                if d["type"] == "error":
                    print("ERROR", d)
                    break
    httpx.post("http://127.0.0.1:8765/api/settings", json={"voice": {"enabled": True}})
    print(f"total {time.perf_counter() - t_all:.0f}s")


asyncio.run(main())
