"""Parse natural-language reminder and timer requests."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

_NUMBERS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "twenty five": 25, "twenty-five": 25, "thirty": 30, "forty": 40, "forty five": 45,
    "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90, "a couple of": 2, "a couple": 2,
    "couple of": 2, "a few": 3, "few": 3,
}
_UNIT = {
    "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
    "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
}
_NUM = r"(\d+(?:\.\d+)?|a couple of|a couple|couple of|a few|few|an|a|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty[ -]five|twenty|thirty|forty[ -]five|forty|fifty|sixty|ninety)"
_UNITS = r"(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)\b"
_DURATION = re.compile(rf"\b(?:in|after|for)\s+(?:about\s+)?(half an hour|an hour and a half|{_NUM}\s*{_UNITS}(?:\s+and\s+{_NUM}\s*{_UNITS})?)", re.I)
_TIMER = re.compile(rf"\b(?:set\s+)?(?:a\s+)?timer\s+(?:for\s+)?(half an hour|{_NUM}\s*{_UNITS})|\b{_NUM}[ -]?{_UNITS}\s+timer\b", re.I)
_AT = re.compile(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?\b|\bat\s+(noon|midnight)\b", re.I)
_REMIND = re.compile(r"\b(remind me|wake me( up)?|ping me|alert me)\b", re.I)


@dataclass
class ReminderRequest:
    due: float
    text: str
    kind: str  # reminder | timer
    when_text: str


def _num(word: str) -> float:
    word = word.lower().strip()
    try:
        return float(word)
    except ValueError:
        return float(_NUMBERS.get(word.replace("-", " "), _NUMBERS.get(word, 1)))


def _duration_seconds(m: re.Match) -> float:
    whole = m.group(1).lower()
    if whole == "half an hour":
        return 1800
    if whole == "an hour and a half":
        return 5400
    total = 0.0
    for num, unit in re.findall(rf"{_NUM}\s*{_UNITS}", whole, re.I):
        total += _num(num) * _UNIT.get(unit.lower(), 60)
    return total


def _fmt_delta(sec: float) -> str:
    sec = int(round(sec))
    if sec < 60:
        return f"in {sec} seconds"
    if sec < 3600:
        m = round(sec / 60)
        return f"in {m} minute{'s' if m != 1 else ''}"
    h, m = divmod(round(sec / 60), 60)
    return f"in {h} hour{'s' if h != 1 else ''}" + (f" and {m} minutes" if m else "")


def _clean_task(text: str) -> str:
    text = re.sub(r"^\s*(to|that|about|of)\s+", "", text.strip(), flags=re.I)
    text = re.sub(r"\b(please|pls|okay|ok|thanks|thank you)\b", "", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip(" ,.!?")
    return text


def parse_reminder(message: str, now: float | None = None) -> ReminderRequest | None:
    now = now or time.time()
    msg = message.strip()
    low = msg.lower()

    timer = _TIMER.search(msg)
    if timer and "remind" not in low:
        whole = timer.group(0)
        dm = re.search(rf"(half an hour|{_NUM}[ -]?{_UNITS})", whole, re.I)
        if dm:
            span_text = dm.group(1)
            if span_text.lower() == "half an hour":
                sec = 1800.0
            else:
                sec = sum(_num(n) * _UNIT.get(u.lower(), 60)
                          for n, u in re.findall(rf"{_NUM}[ -]?{_UNITS}", span_text, re.I))
            if 5 <= sec <= 86400:
                return ReminderRequest(now + sec, "timer is done", "timer", _fmt_delta(sec))

    if not _REMIND.search(msg):
        return None

    dur = _DURATION.search(msg)
    at = _AT.search(msg)
    due = None
    when_text = ""
    span = None
    if dur:
        sec = _duration_seconds(dur)
        if 5 <= sec <= 7 * 86400:
            due = now + sec
            when_text = _fmt_delta(sec)
            span = dur.span()
    elif at:
        lt = time.localtime(now)
        if at.group(4):
            hour, minute = (12, 0) if at.group(4).lower() == "noon" else (0, 0)
        else:
            hour = int(at.group(1))
            minute = int(at.group(2) or 0)
            ampm = (at.group(3) or "").lower().replace(".", "")
            if ampm == "pm" and hour < 12:
                hour += 12
            elif ampm == "am" and hour == 12:
                hour = 0
            elif not ampm and hour < 12:
                # Ambiguous "at 7": pick the next occurrence (7 AM or 7 PM)
                cand_am = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hour, minute, 0, 0, 0, -1))
                if cand_am <= now:
                    hour += 12
        if hour > 23 or minute > 59:
            return None
        due = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hour, minute, 0, 0, 0, -1))
        if "tomorrow" in low or due <= now:
            due += 86400
        when_text = "at " + time.strftime("%I:%M %p", time.localtime(due)).lstrip("0")
        span = at.span()
    if due is None:
        return None

    # The task text: what's left after removing the trigger and time phrases
    task = msg
    if span:
        task = task[:span[0]] + " " + task[span[1]:]
    task = re.sub(r"\btomorrow\b", "", task, flags=re.I)
    m = _REMIND.search(task)
    if m:
        task = task[m.end():]
    task = re.sub(r"^\s*(up\b)?", "", task)
    task = _clean_task(task)
    if not task:
        task = "wake up" if re.search(r"\bwake me\b", low) else "you asked me to remind you"
    return ReminderRequest(due, task, "reminder", when_text)
