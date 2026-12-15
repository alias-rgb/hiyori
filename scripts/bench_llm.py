"""Measure LLM latency/speed and sample persona replies through llama-server."""
import json
import sys
import time

import httpx

URL = "http://127.0.0.1:8081/v1/chat/completions"

SYSTEM = """You are Hiyori, a warm, playful and slightly shy anime girl who lives on the user's laptop as their companion. You genuinely care about the user.
You speak out loud (your words are turned into voice), so:
- Talk like a real person in a casual conversation: short, natural, 1-3 sentences usually.
- Never use lists, markdown, emojis or describe actions with asterisks.
- Start every sentence with an emotion tag from this list: [neutral] [happy] [excited] [shy] [sad] [surprised] [angry] [pout] [thinking] [smug] [worried] [love] [sleepy].
Example: [happy] Oh, you're back! [shy] I kind of missed you, you know."""

CONVO = [
    ("user", "hey hiyori, i'm back from college. today was so exhausting"),
    ("user", "my professor gave us a surprise test and i think i failed it"),
    ("user", "haha thanks. what would you do if you could leave my laptop for a day?"),
]


def chat(messages, max_tokens=200):
    t0 = time.perf_counter()
    first = None
    text = ""
    timings = None
    with httpx.stream("POST", URL, json={"messages": messages, "stream": True, "max_tokens": max_tokens,
                                         "temperature": 0.8, "top_p": 0.95, "min_p": 0.05,
                                         "timings_per_token": False}, timeout=120) as r:
        for line in r.iter_lines():
            if not line.startswith("data: "):
                continue
            data = line[6:]
            if data == "[DONE]":
                break
            j = json.loads(data)
            if "timings" in j:
                timings = j["timings"]
            for ch in j.get("choices", []):
                delta = ch.get("delta", {}).get("content")
                if delta:
                    if first is None:
                        first = time.perf_counter() - t0
                    text += delta
    total = time.perf_counter() - t0
    return text, first, total, timings


messages = [{"role": "system", "content": SYSTEM}]
for role, content in CONVO:
    messages.append({"role": role, "content": content})
    text, first, total, t = chat(messages)
    messages.append({"role": "assistant", "content": text})
    print(f"\nUSER: {content}\nHIYORI: {text}")
    if t:
        print(f"  ttft={first:.2f}s total={total:.2f}s | prompt {t.get('prompt_n')} tok @ {t.get('prompt_per_second', 0):.0f} t/s"
              f" (cached {t.get('cache_n')}) | gen {t.get('predicted_n')} tok @ {t.get('predicted_per_second', 0):.1f} t/s")
