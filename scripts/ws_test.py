"""Send chat messages over the WebSocket and report event timing (for testing the backend)."""
import asyncio
import json
import struct
import sys
import time
import wave
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "ws_test"
OUT.mkdir(parents=True, exist_ok=True)


async def run(messages):
    async with websockets.connect("ws://127.0.0.1:8765/ws", max_size=16 * 1024 * 1024) as ws:
        hello = json.loads(await ws.recv())
        print("hello: ready=", hello["ready"], "state=", hello["state"])
        for n, text in enumerate(messages):
            t0 = time.perf_counter()
            await ws.send(json.dumps({"type": "chat", "text": text}))
            print(f"\n>>> {text}")
            first_audio = None
            pcm_all = b""
            sr = 24000
            turn = None
            while True:
                msg = await asyncio.wait_for(ws.recv(), timeout=90)
                if isinstance(msg, bytes):
                    assert msg[:4] == b"AUD0"
                    hl = struct.unpack("<I", msg[4:8])[0]
                    header = json.loads(msg[8:8 + hl])
                    pcm = msg[8 + hl:]
                    sr = header["sample_rate"]
                    pcm_all += pcm
                    if first_audio is None:
                        first_audio = time.perf_counter() - t0
                    print(f"  [audio {time.perf_counter() - t0:5.2f}s] ({header['emotion']}) {header['text']!r} "
                          f"dur={header['duration']}s visemes={len(header['visemes'])} words={len(header['words'])}")
                    # pretend we played it
                    await ws.send(json.dumps({"type": "playback", "turn": header["turn"], "seq": header["seq"], "event": "start"}))
                    continue
                data = json.loads(msg)
                t = data["type"]
                if t == "turn_start":
                    turn = data["turn"]
                elif t == "turn_end":
                    print(f"  [end {time.perf_counter() - t0:5.2f}s] first audio at {first_audio:.2f}s -> {data['text']!r}")
                    await ws.send(json.dumps({"type": "playback_idle", "turn": data["turn"]}))
                    break
                elif t == "error":
                    print("  ERROR", data)
                    break
                else:
                    print("  event:", data if t != "settings" else t)
            with wave.open(str(OUT / f"reply_{n}.wav"), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes(pcm_all)
            del turn


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1:] or ["Hi! My name is Akira. I just got home from work.",
                                     "Remind me in 10 minutes to drink water please",
                                     "What do you like to do when I'm not around?"]))
