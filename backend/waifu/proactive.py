"""Things she does on her own: reminders, welcome-backs, idle chatter, late-night nudges, dozing off."""
from __future__ import annotations

import asyncio
import logging
import random
import time

from .conversation import Companion
from .sysinfo import local_hour, user_idle_seconds

log = logging.getLogger("waifu.proactive")


class ProactiveEngine:
    TICK = 5.0

    def __init__(self, companion: Companion):
        self.c = companion
        self.away_since: float | None = None
        self.asleep = False
        self.next_idle_chat = time.time() + self._idle_gap()
        self.last_late_night_day = None
        self._task: asyncio.Task | None = None

    def _idle_gap(self) -> float:
        minutes = float(self.c.settings.get("behavior.idle_chat_minutes", 25) or 25)
        return minutes * 60 * random.uniform(0.8, 1.35)

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self.TICK)
            try:
                await self.tick()
            except Exception:
                log.exception("proactive tick failed")

    async def tick(self) -> None:
        c = self.c
        if not c.ready or not c.settings.get("setup_done"):
            return
        now = time.time()
        idle = user_idle_seconds()
        behavior = c.settings.get("behavior", {})

        # --- away / return tracking (based on real keyboard & mouse activity)
        if idle > 5 * 60 and self.away_since is None:
            self.away_since = now - idle
        returned_after = None
        if self.away_since is not None and idle < 3:
            returned_after = now - self.away_since
            self.away_since = None

        # --- dozing off when the user is away for a while
        sleep_after = float(behavior.get("sleep_when_idle_minutes", 15) or 15) * 60
        if not self.asleep and idle > sleep_after and not c.busy():
            self.asleep = True
            await c.hub.send({"type": "ambient", "state": "sleep"})
        elif self.asleep and idle < 3:
            self.asleep = False
            await c.hub.send({"type": "ambient", "state": "awake"})

        # --- reminders are always delivered (when the user is around)
        due = c.memory.due_reminders(now)
        if due and not c.busy() and c.hub.connected:
            r = due[0]
            late = now - r["due"]
            c.memory.complete_reminder(r["id"])
            await c.hub.send({"type": "reminder_due", "id": r["id"], "text": r["text"]})
            when = "" if late < 120 else f" (it was due {int(late // 60)} minutes ago; the user was away)"
            if r["text"] == "timer is done":
                instr = "The timer the user asked you to set just finished. Tell them right away, cheerfully."
            else:
                instr = (f"A reminder you promised is due now{when}: '{r['text']}'. Remind the user about it right "
                         f"away in a natural, caring way, in one or two sentences.")
            await c.speak_proactively(instr, kind="reminder")
            return

        if not behavior.get("proactive", True) or not c.hub.connected or c.busy():
            return

        # --- welcome back after being away
        if returned_after is not None and returned_after > 12 * 60:
            c.away_seconds = returned_after
            mins = int(returned_after // 60)
            await c.speak_proactively(
                f"The user just came back to the computer after being away for about {mins} minutes. "
                f"Welcome them back warmly and briefly, in character.", kind="welcome_back")
            c.away_seconds = None
            self.next_idle_chat = now + self._idle_gap()
            return

        # --- late night nudge (once per night)
        hour = local_hour(now)
        today = time.strftime("%Y-%m-%d", time.localtime(now - 6 * 3600))
        if (behavior.get("late_night_reminder", True) and 1 <= hour < 5 and idle < 60
                and self.last_late_night_day != today and now - c.last_exchange > 120):
            self.last_late_night_day = today
            await c.speak_proactively(
                f"It's {time.strftime('%I:%M %p').lstrip('0')}, very late at night, and the user is still on the "
                f"computer. Gently (in character) tell them to get some sleep soon.", kind="late_night")
            return

        # --- spontaneous small talk while the user is at the computer
        quiet_for = now - max(c.last_exchange, c.last_user_input)
        if idle < 90 and quiet_for > 6 * 60 and now >= self.next_idle_chat:
            self.next_idle_chat = now + self._idle_gap()
            await c.speak_proactively(
                "You and the user haven't talked for a while and they seem busy on the computer. "
                + c.random_idle_line_instruction() + " Keep it short and don't be clingy.", kind="idle_chat")
