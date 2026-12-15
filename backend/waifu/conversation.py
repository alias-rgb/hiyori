"""The companion's brain: turn handling, streaming speech, interruptions, memory upkeep."""
from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field


from .config import CHAR_NAME, Settings
from .hub import Hub
from .llm import BACKGROUND_SLOT, LLMClient
from .memory import Memory
from .persona import PersonaConfig, build_context_block, build_system_prompt, time_of_day
from .reminders import parse_reminder
from .textproc import Segment, StreamSegmenter, split_for_tts, strip_context, strip_tags
from .tts import KokoroTTS, style_from_settings

log = logging.getLogger("waifu.brain")

HISTORY_BUDGET_TOKENS = 3400
HISTORY_KEEP_TOKENS = 1900


def est_tokens(text: str) -> int:
    return int(len(text) / 3.4) + 4


_NAME_RE = re.compile(r"\b(?:my name is|my name's|call me|you can call me)\s+([A-Z][A-Za-z'\-]{1,20}|[a-z][a-z'\-]{1,20})\b", re.I)
_NOT_NAMES = {"not", "just", "so", "very", "really", "a", "an", "the", "your", "you", "back", "here", "tired", "fine",
              "good", "okay", "ok", "sad", "happy", "bored", "sorry", "sure", "going", "busy", "late", "home"}


def detect_name(text: str) -> str | None:
    m = _NAME_RE.search(text)
    if not m:
        return None
    name = m.group(1).strip("'-")
    if name.lower() in _NOT_NAMES or len(name) < 2:
        return None
    return name[0].upper() + name[1:]


@dataclass
class TurnState:
    turn: int
    kind: str
    sent: list[tuple[int, Segment]] = field(default_factory=list)  # (seq, segment)
    played: set[int] = field(default_factory=set)
    llm_done: bool = False
    audio_sent: int = 0


class Companion:
    def __init__(self, settings: Settings, memory: Memory, llm: LLMClient, tts: KokoroTTS, hub: Hub):
        self.settings = settings
        self.memory = memory
        self.llm = llm
        self.tts = tts
        self.hub = hub
        self.tts_pool = ThreadPoolExecutor(1, thread_name_prefix="tts")
        self.state = "idle"
        self.turn_id = 0
        self.turns: dict[int, TurnState] = {}
        self._turn_task: asyncio.Task | None = None
        self.ready = False
        self.greeted = False
        self.last_exchange = time.time()
        self.last_user_input = time.time()
        self._bg_timer: asyncio.TimerHandle | None = None
        self._bg_task: asyncio.Future | None = None
        self._bg_running = False
        self._touch_last = 0.0

    # ------------------------------------------------------------------ helpers
    @property
    def user_name(self) -> str:
        return self.settings.get("user_name") or "you"

    @property
    def char_name(self) -> str:
        return CHAR_NAME

    def persona(self) -> PersonaConfig:
        c = self.settings.get("character", {})
        return PersonaConfig(
            name=CHAR_NAME,
            user_name=self.settings.get("user_name") or "",
            personality=c.get("personality", "sweet"),
            relationship=c.get("relationship", "girlfriend"),
            custom=c.get("custom_persona", ""),
            nickname=c.get("nickname_for_user", ""),
            pronouns=self.settings.get("user_pronouns") or "",
        )

    def _user_line_stops(self) -> list[str]:
        """Stop when she starts writing the user's next line ("Onii-chan: ...") instead of her own."""
        c = self.settings.get("character", {})
        names = {(self.settings.get("user_name") or "").strip(), c.get("nickname_for_user") or ""} - {""}
        return [f"\n{n}:" for n in sorted(names)]

    def use_nickname(self, text: str) -> str:
        """If she should call the user by a nickname, replace any slip of their real name with it."""
        nick = self.settings.get("character", {}).get("nickname_for_user") or ""
        name = (self.settings.get("user_name") or "").strip()
        if not nick or not text or not name or name.lower() == nick.lower():
            return text
        # the whole name only (with any -san/-kun suffix), never part of a longer word
        return re.sub(r"(?<![A-Za-z])" + re.escape(name) + r"(?:-?(?:san|kun|chan|sama)\b)?(?![A-Za-z])",
                      nick, text, flags=re.I)

    def synthesize(self, text: str):
        """Speak one piece of text in her voice (runs in the TTS thread)."""
        v = self.settings.get("voice", {})
        return self.tts.synthesize(text, v.get("voice", "af_heart"), float(v.get("speed", 1.0)),
                                   float(v.get("pitch", 1.0)), style_from_settings(v))

    def pronoun_rule(self, user: str) -> str:
        pr = (self.settings.get("user_pronouns") or "").strip()
        if pr:
            return f"{user} uses {pr} pronouns."
        return f"Never use he/she pronouns for {user}; repeat the name or use 'they'."

    async def _set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            await self.hub.send({"type": "state", "state": state})

    def busy(self) -> bool:
        return self.state in ("thinking", "speaking") or (self._turn_task is not None and not self._turn_task.done())

    # -------------------------------------------------------------- prompt build
    def _window_start(self) -> int:
        return int(self.memory.get_state("window_start_id", 0) or 0)

    def _history_rows(self) -> list[dict]:
        rows = self.memory.messages_after(self._window_start(), limit=400)
        total = sum(est_tokens(r["content"]) for r in rows)
        if total > HISTORY_BUDGET_TOKENS and len(rows) > 6:
            # Drop the oldest messages in one big chunk so the cached prefix stays stable for a while
            keep, acc = [], 0
            for r in reversed(rows):
                acc += est_tokens(r["content"])
                if acc > HISTORY_KEEP_TOKENS and len(keep) >= 6:
                    break
                keep.append(r)
            keep.reverse()
            # Start the new window at a user message
            while keep and keep[0]["role"] != "user" and len(keep) > 4:
                keep.pop(0)
            new_start = keep[0]["id"] - 1
            log.info("History window moved: start id %s -> %s", self._window_start(), new_start)
            self.memory.set_state("window_start_id", new_start)
            self.memory.set_state("summary_pending_until", new_start)
            rows = keep
        return rows

    def _build_messages(self, current_user: str | None, extra: list[str], query: str = "") -> list[dict]:
        p = self.persona()
        rel = self.memory.relationship()
        system = build_system_prompt(p, rel["days_together"], rel["affection"])
        rows = self._history_rows()
        msgs: list[dict] = [{"role": "system", "content": system}]
        prev_ts = None
        last_user_ts = None
        if current_user is not None and rows and rows[-1]["role"] == "user":
            current_row = rows[-1]
            rows = rows[:-1]
        else:
            current_row = None
        for r in rows:
            role = "assistant" if r["role"] == "assistant" else "user"
            content = r["content"]
            if role == "assistant":   # her past lines shouldn't teach her the real name or copied context blocks
                content = self.use_nickname(strip_context(content))
            if role == "user":
                last_user_ts = r["ts"]
                if prev_ts is not None and r["ts"] - prev_ts > 1800:
                    content = f"(later, {time.strftime('%a %I:%M %p', time.localtime(r['ts']))}) {content}"
            self._append(msgs, role, content)
            prev_ts = r["ts"]

        facts_all = self.memory.relevant_facts(query or current_user or "")
        user_facts = [f.text for f in facts_all if f.category != "self"][:14]
        self_facts = [f.text for f in facts_all if f.category == "self"][:6]
        summaries = [s["text"] for s in self.memory.summaries(2)]
        reminders = [f"{r['text']} ({time.strftime('%a %I:%M %p', time.localtime(r['due']))})"
                     for r in self.memory.pending_reminders()[:5]]
        extra = list(extra)
        if self_facts:
            extra.insert(0, "Things you've said about yourself before: " + " ".join(self_facts))
        ctx = build_context_block(now=time.time(), last_user_ts=last_user_ts, facts=user_facts,
                                  summaries=summaries, reminders=reminders, extra=extra,
                                  user_name=self.settings.get("user_name") or "the user",
                                  away_seconds=getattr(self, "away_seconds", None))
        if current_row is not None:
            self._append(msgs, "user", ctx + "\n" + current_row["content"])
        else:
            self._append(msgs, "user", ctx + "\n(...)")
        return msgs

    @staticmethod
    def _append(msgs: list[dict], role: str, content: str) -> None:
        if len(msgs) == 1 and role == "assistant":
            msgs.append({"role": "user", "content": "(...)"})
        if msgs[-1]["role"] == role and role != "system":
            msgs[-1]["content"] += "\n" + content
        else:
            msgs.append({"role": role, "content": content})

    async def prewarm(self) -> None:
        """Process the system prompt + history once so the first real reply starts fast."""
        try:
            t0 = time.perf_counter()
            msgs = self._build_messages(None, [])
            msgs[-1] = {"role": "user", "content": "(...)"}
            await self.llm.complete(msgs, max_tokens=1, slot=0, temperature=0.0)
            log.info("Prompt cache warmed in %.1fs", time.perf_counter() - t0)
        except Exception as exc:
            log.warning("Prewarm failed: %s", exc)

    # ------------------------------------------------------------------ turns
    async def user_message(self, text: str, source: str = "text") -> None:
        text = (text or "").strip()
        if not text:
            return
        self.last_user_input = time.time()
        extra: list[str] = []
        name = detect_name(text)
        if name and name.lower() != (self.settings.get("user_name") or "").lower():
            if not self.settings.get("user_name"):
                self.settings.update({"user_name": name})
                await self.hub.send({"type": "settings", "settings": self.settings.all()})
            else:
                self.settings.update({"character": {"nickname_for_user": name}})
            extra.append(f"(System: from now on you call them '{name}'. Acknowledge it warmly.)")
        req = parse_reminder(text)
        if req:
            rid = self.memory.add_reminder(req.due, req.text)
            when = time.strftime("%I:%M %p", time.localtime(req.due)).lstrip("0")
            what = "a timer" if req.kind == "timer" else f"a reminder to '{req.text}'"
            extra.append(f"(System: you just set {what} {req.when_text}, at {when}. Confirm it briefly and naturally.)")
            await self.hub.send({"type": "reminder_set", "id": rid, "due": req.due, "text": req.text})
        self.memory.add_message("user", text, kind="chat")
        self.memory.bump_affection(0.4)
        await self.hub.send({"type": "user_message", "text": text, "source": source})
        await self.start_turn(text, kind="chat", extra=extra)

    async def start_turn(self, user_text: str | None, kind: str = "chat", extra: list[str] | None = None,
                         query: str = "") -> int:
        await self.interrupt("new_turn", notify=False)
        if self._bg_task is not None and not self._bg_task.done():
            self._bg_task.cancel()   # memory upkeep can wait; the conversation can't
        self.turn_id += 1
        tid = self.turn_id
        self.turns = {k: v for k, v in self.turns.items() if k >= tid - 3}
        self.turns[tid] = TurnState(tid, kind)
        self._turn_task = asyncio.create_task(self._run_turn(tid, user_text, kind, extra or [], query))
        return tid

    async def _run_turn(self, tid: int, user_text: str | None, kind: str, extra: list[str], query: str) -> None:
        ts = self.turns[tid]
        voice_on = bool(self.settings.get("voice.enabled", True))
        raw = ""
        segmenter = StreamSegmenter()
        queue: asyncio.Queue = asyncio.Queue()
        speaker = asyncio.create_task(self._speak_worker(ts, queue, voice_on))
        try:
            await self._set_state("thinking")
            await self.hub.send({"type": "turn_start", "turn": tid, "kind": kind})
            messages = self._build_messages(user_text, extra, query)
            llm_cfg = self.settings.get("llm", {})
            t0 = time.perf_counter()
            first = None
            async for delta in self.llm.stream_chat(messages, max_tokens=int(llm_cfg.get("max_reply_tokens", 220)),
                                                    temperature=float(llm_cfg.get("temperature", 0.85)),
                                                    stop=self._user_line_stops()):
                if first is None:
                    first = time.perf_counter() - t0
                raw += delta
                for seg in segmenter.feed(delta):
                    await queue.put(seg)
            for seg in segmenter.flush():
                await queue.put(seg)
            ts.llm_done = True
            await queue.put(None)
            await speaker
            log.info("Turn %d (%s) first token %.2fs, total %.2fs: %s", tid, kind, first or -1,
                     time.perf_counter() - t0, raw.strip()[:200])
            text = self.use_nickname(strip_context(raw).strip())
            if not strip_tags(text):
                text = "[neutral] ..."
            self.memory.add_message("assistant", text, emotion=segmenter.emotion, kind=kind)
            if kind == "reaction":
                self._last_reaction = strip_tags(text)[:120]
            self.last_exchange = time.time()
            await self.hub.send({"type": "turn_end", "turn": tid, "text": strip_tags(text),
                                 "emotion": segmenter.emotion, "audio": ts.audio_sent > 0})
            if ts.audio_sent == 0:
                await self._set_state("idle")
            self.schedule_background(30)
        except asyncio.CancelledError:
            speaker.cancel()
            spoken = [seg for seq, seg in ts.sent if seq in ts.played]
            if spoken:
                partial = " ".join(f"[{s.emotion}] {s.text}" for s in spoken).strip() + " —"
                self.memory.add_message("assistant", partial, emotion=spoken[-1].emotion, kind=kind)
                await self.hub.send({"type": "turn_end", "turn": tid, "text": strip_tags(partial),
                                     "emotion": spoken[-1].emotion, "interrupted": True})
            raise
        except Exception as exc:
            speaker.cancel()
            log.exception("Turn %d failed", tid)
            await self.hub.send({"type": "error", "message": f"I couldn't think of a reply ({exc.__class__.__name__}). Is the AI model running?"})
            await self._set_state("idle")

    async def _speak_worker(self, ts: TurnState, queue: asyncio.Queue, voice_on: bool) -> None:
        loop = asyncio.get_running_loop()
        seq = 0
        while True:
            seg: Segment | None = await queue.get()
            if seg is None:
                return
            seg.text = self.use_nickname(seg.text)
            seg.speech = self.use_nickname(seg.speech)
            pieces = split_for_tts(seg.speech) if seg.speech and voice_on and self.hub.connected else []
            spoke = False
            for piece in pieces:
                audio = await loop.run_in_executor(self.tts_pool, self.synthesize, piece)
                if audio is None:
                    continue
                header = {
                    "type": "audio", "turn": ts.turn, "seq": seq, "emotion": seg.emotion,
                    "text": seg.text if len(pieces) == 1 else piece,
                    "sample_rate": audio.sample_rate, "duration": round(audio.duration, 3),
                    "visemes": audio.visemes, "envelope": audio.envelope, "words": audio.word_times,
                    "first": seq == 0,
                }
                ts.sent.append((seq, seg))
                ts.audio_sent += 1
                await self.hub.send_audio(header, audio.pcm16)
                spoke = True
                seq += 1
            if not spoke and seg.text:   # voice off or unavailable: still show what she said
                ts.sent.append((seq, seg))
                ts.played.add(seq)
                await self.hub.send({"type": "say", "turn": ts.turn, "seq": seq, "emotion": seg.emotion,
                                     "text": seg.text})
                seq += 1

    async def interrupt(self, reason: str = "user", notify: bool = True) -> None:
        task = self._turn_task
        if task and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self._turn_task = None
        if notify or reason != "new_turn":
            await self.hub.send({"type": "interrupt", "reason": reason})
        if self.state in ("thinking", "speaking"):
            await self._set_state("idle")

    # ---------------------------------------------------------- client events
    async def on_playback(self, turn: int, seq: int, event: str) -> None:
        ts = self.turns.get(turn)
        if ts and event == "start":
            ts.played.add(seq)
            if turn == self.turn_id and self.state != "speaking":
                await self._set_state("speaking")

    async def on_playback_idle(self, turn: int) -> None:
        if turn == self.turn_id and (self._turn_task is None or self._turn_task.done()):
            await self._set_state("idle")
            self.last_exchange = time.time()

    async def on_touch(self, area: str, kind: str) -> None:
        self.last_user_input = time.time()
        now = time.time()
        self._touches = [t for t in getattr(self, "_touches", []) if now - t[0] < 180]
        repeats = sum(1 for t in self._touches if t[1] == kind)   # same kind of touch in the last 3 minutes
        self._touches.append((now, kind))
        if not self.settings.get("behavior.reactions_speak", True) or not self.ready:
            return
        if self.busy() or now - self._touch_last < 25:
            return
        self._touch_last = now
        actions = {
            ("head", "pat"): "(gently pats your head)",
            ("head", "poke"): "(pokes your head)",
            ("face", "poke"): "(pokes your cheek)",
            ("body", "poke"): "(pokes you)",
            ("body", "pat"): "(pats your shoulder)",
            ("chest", "poke"): "(pokes you in the chest)",
        }
        action = actions.get((area, kind), "(pokes you)")
        if kind == "pat":
            moods = ["melt happily", "get shy and flustered", "lean into it and quietly ask for more",
                     "tease them for spoiling you", "say it makes you sleepy and happy", "act embarrassed but pleased"]
        elif repeats == 0:
            moods = ["act surprised", "ask what that was for", "giggle", "playfully threaten to poke back"]
        elif repeats == 1:
            moods = ["say 'hey!' and pout a little", "tease them back", "pretend to be annoyed"]
        else:
            moods = ["pout and complain cutely that they keep doing it", "puff your cheeks, grumpy but secretly happy",
                     "warn them you'll get revenge", "ask if they're bored and want attention"]
        prev = getattr(self, "_last_reaction", "")
        prev_note = f" Your previous reaction was \"{prev}\", so say something completely different." if prev else ""
        self.memory.add_message("user", action, kind="touch")
        self.memory.bump_affection(0.3)
        await self.start_turn(action, kind="reaction", extra=[
            f"(React to what they just did in one short sentence, in character: {random.choice(moods)}.{prev_note} "
            f"Don't greet them or say welcome back.)"])

    # ---------------------------------------------------- proactive speaking
    async def speak_proactively(self, instruction: str, kind: str = "proactive") -> bool:
        if not self.ready or not self.hub.connected or self.busy():
            return False
        await self.start_turn(None, kind=kind, extra=[f"({instruction})"])
        return True

    async def greet(self) -> None:
        if self.greeted or not self.settings.get("setup_done"):
            return
        self.greeted = True
        recent = self.memory.recent_messages(1)
        if recent and time.time() - recent[-1]["ts"] < 600:
            return  # restarted within minutes of the last chat: no need for another greeting
        last = self.memory.last_user_message_time()
        user = self.settings.get("user_name") or "them"
        lt = time.localtime()
        now = f"It's {time_of_day(lt.tm_hour)} now ({time.strftime('%I:%M %p', lt).lstrip('0')})."
        if last is None:
            instr = (f"This is the very first time you meet {user}. Introduce yourself warmly in character, say you're "
                     f"happy to live on their laptop now, and ask them something about themselves. Keep it to 2-3 sentences.")
        else:
            gap = time.time() - last
            if gap < 3600:
                instr = (f"{user} just reopened you after a short break. {now} Say one short, natural line: maybe ask "
                         f"what they were up to, comment on the time, or say you were waiting.")
            elif gap < 86400:
                instr = (f"{user} just turned you on again. {now} Greet them naturally for this time of day, maybe "
                         f"mention something from last time.")
            else:
                days = int(gap // 86400)
                instr = (f"{user} just turned you on after {days} day{'s' if days != 1 else ''} away. {now} Greet them, "
                         f"show you missed them (in character), and ask how they've been.")
        await self.speak_proactively(instr, kind="greeting")

    # ---------------------------------------------------- background memory
    def schedule_background(self, delay: float = 30) -> None:
        loop = asyncio.get_running_loop()
        if self._bg_timer:
            self._bg_timer.cancel()
        def _go() -> None:
            self._bg_task = asyncio.ensure_future(self._background_job())

        self._bg_timer = loop.call_later(delay, _go)

    async def _background_job(self) -> None:
        if self._bg_running:
            return
        if self.busy():
            self.schedule_background(20)
            return
        self._bg_running = True
        try:
            await self._extract_facts()
            await self._summarize_dropped()
        except Exception:
            log.exception("Background memory job failed")
        finally:
            self._bg_running = False

    async def _extract_facts(self, force: bool = False) -> None:
        """Work through unprocessed messages in chunks of ~12 exchanges."""
        for _ in range(10):
            last_id = int(self.memory.get_state("facts_last_msg_id", 0) or 0)
            pending = self.memory.messages_after(last_id, limit=400)
            users = [m for m in pending if m["role"] == "user" and m["kind"] == "chat"]
            if not users or (len(users) < 3 and not force and time.time() - users[-1]["ts"] < 120):
                return
            if self.busy():
                return  # the conversation has priority; we'll continue later
            await self._extract_chunk(pending[:24])

    async def _extract_chunk(self, new: list[dict]) -> None:
        if not new:
            return
        user = self.settings.get("user_name") or "The user"
        char = self.char_name
        lines = []
        for m in new[-30:]:
            if m["role"] == "user":
                lines.append(f"USER ({user}): {strip_tags(m['content'])}")
            else:
                lines.append(f"COMPANION ({char}): {strip_tags(m['content'])}")
        known = [f"- {f.text}" for f in self.memory.facts()[:60]]
        today = time.strftime("%A, %B %d, %Y")
        sys_prompt = (
            f"You maintain the long-term memory of {char}, an AI companion, about her user {user}.\n"
            f"Extract every NEW lasting fact from the conversation that would help {char} know {user} better in "
            f"future conversations.\n\n"
            f"GOOD facts to record (about='user'), taken from what {user} says in USER lines: their job or studies, "
            f"upcoming exams, trips or events (with real dates), hobbies, favorite things, dislikes, pets and their "
            f"names, family and friends, where they live, goals, worries that matter, habits.\n"
            f"Examples: '{user} is learning to play the guitar.', '{user} has a job interview on Friday, March 6.', "
            f"'{user}'s best friend is called Ren.'\n\n"
            f"Facts about {char} herself (about='self'): only her own stated preferences or promises from COMPANION "
            f"lines, e.g. '{char}'s favorite season is winter.'\n\n"
            f"DO NOT record: things {char} suggested or assumed about {user}, greetings, momentary moods, reminders "
            f"and timers, or facts already known.\n"
            f"Write each fact as one short sentence in third person starting with the name. {self.pronoun_rule(user)} "
            f"Today is {today}; turn "
            f"relative dates into real dates. Importance: 5 = core identity, 4 = important, 3 = useful, 1-2 = minor.\n\n"
            f"Output one fact per line in exactly this format, nothing else:\n"
            f"USER | 4 | {user} is learning to play the guitar.\n"
            f"SELF | 3 | {char}'s favorite season is winter.\n"
            f"If there is nothing new, output exactly: NONE"
        )
        prompt = ("Known facts:\n" + ("\n".join(known) if known else "(none)") +
                  "\n\nConversation:\n" + "\n".join(lines))
        out = await self.llm.complete([{"role": "system", "content": sys_prompt}, {"role": "user", "content": prompt}],
                                      max_tokens=320, slot=BACKGROUND_SLOT, temperature=0.2)
        added = 0
        for line in out.splitlines()[:12]:
            m = re.match(r"^\s*[-*]?\s*(USER|SELF)\s*\|\s*(\d)\s*\|\s*(.+?)\s*$", line, re.I)
            if not m:
                continue
            fact = m.group(3).strip().strip('"')
            if not fact or len(fact) > 240:
                continue
            cat = "self" if m.group(1).upper() == "SELF" else "user"
            if self.memory.add_fact(fact, category=cat, importance=float(m.group(2))):
                added += 1
        self.memory.set_state("facts_last_msg_id", new[-1]["id"])
        if added:
            log.info("Memory: learned %d new facts", added)
            await self.hub.send({"type": "memory_updated", "added": added})

    async def _summarize_dropped(self) -> None:
        until = int(self.memory.get_state("summary_pending_until", 0) or 0)
        done = int(self.memory.get_state("summarized_until", 0) or 0)
        if until <= done:
            return
        rows = [m for m in self.memory.messages_after(done, limit=300) if m["id"] <= until]
        if len(rows) < 4:
            self.memory.set_state("summarized_until", until)
            return
        user = self.settings.get("user_name") or "User"
        char = self.char_name
        transcript = "\n".join(f"{user if m['role'] == 'user' else char}: {strip_tags(m['content'])}" for m in rows[-80:])
        date = time.strftime("%B %d", time.localtime(rows[0]["ts"]))
        sys_prompt = (f"Summarize this conversation between {user} and {char} in 2 or 3 sentences, written by {char} "
                      f"in first person ('I'), mentioning it happened on {date}. Focus on what {user} shared, what you "
                      f"did together and the mood. {self.pronoun_rule(user)} No lists, no emojis. Example: 'On December 2, "
                      f"{user} told me about their exam stress, so I cheered them on and we joked about ramen. It felt "
                      f"warm and cozy.'")
        text = await self.llm.complete([{"role": "system", "content": sys_prompt}, {"role": "user", "content": transcript}],
                                       max_tokens=180, slot=BACKGROUND_SLOT, temperature=0.4)
        text = strip_tags(text).strip()
        if text:
            self.memory.add_summary(text, rows[0]["ts"], rows[-1]["ts"], until)
            log.info("Memory: summarized %d messages", len(rows))
        self.memory.set_state("summarized_until", until)

    # ------------------------------------------------------------ misc
    def random_idle_line_instruction(self) -> str:
        options = [
            "Start a casual little conversation: ask what they're up to right now.",
            "Share a random cute thought or something you were imagining, then ask their opinion.",
            "Gently remind them to drink some water or stretch, in character.",
            "Ask them a fun 'would you rather' style question.",
            "Tell them something you like about spending time with them.",
            "Ask how their day is going so far.",
        ]
        return random.choice(options)
