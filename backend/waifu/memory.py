"""Long-term memory: conversation log, learned facts, summaries, reminders and relationship state."""
from __future__ import annotations

import json
import logging
import math
import re
import sqlite3
import threading
import time
from collections import Counter
from dataclasses import dataclass

from .config import DB_FILE

log = logging.getLogger("waifu.memory")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    emotion TEXT,
    kind TEXT DEFAULT 'chat'
);
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    updated REAL NOT NULL,
    text TEXT NOT NULL,
    category TEXT DEFAULT 'general',
    importance REAL DEFAULT 3,
    active INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_start REAL,
    ts_end REAL,
    text TEXT NOT NULL,
    last_msg_id INTEGER
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created REAL NOT NULL,
    due REAL NOT NULL,
    text TEXT NOT NULL,
    done INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS state (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE INDEX IF NOT EXISTS idx_messages_ts ON messages(ts);
"""

_STOP = set("""a an the and or but if then so to of in on at for with about from by is are was were be been
being am i you he she it we they me my your our their this that these those there here what which who
whom whose when where why how do does did done have has had not no yes just really very too also can
could would should will shall may might must its it's i'm you're don't doesn't didn't isn't aren't
was wasn't weren't im ive id ill dont doesnt didnt cant wont like get got go going know think want
user hiyori""".split())


def _tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in _STOP and len(w) > 2]


@dataclass
class Fact:
    id: int
    text: str
    category: str
    importance: float
    ts: float
    updated: float


class Memory:
    def __init__(self, path=DB_FILE):
        self.path = path
        self._lock = threading.RLock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self._lock:
            self.db.executescript(_SCHEMA)
            self.db.commit()
        if self.get_state("first_met") is None:
            self.set_state("first_met", time.time())

    # ------------------------------------------------------------------ state
    def get_state(self, key: str, default=None):
        with self._lock:
            row = self.db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except Exception:
            return default

    def set_state(self, key: str, value) -> None:
        with self._lock:
            self.db.execute("INSERT INTO state(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (key, json.dumps(value)))
            self.db.commit()

    # --------------------------------------------------------------- messages
    def add_message(self, role: str, content: str, emotion: str | None = None, kind: str = "chat") -> int:
        with self._lock:
            cur = self.db.execute("INSERT INTO messages(ts, role, content, emotion, kind) VALUES(?,?,?,?,?)",
                                  (time.time(), role, content, emotion, kind))
            self.db.commit()
            return int(cur.lastrowid)

    def delete_message(self, msg_id: int) -> None:
        with self._lock:
            self.db.execute("DELETE FROM messages WHERE id=?", (msg_id,))
            self.db.commit()

    def update_message(self, msg_id: int, content: str) -> None:
        with self._lock:
            self.db.execute("UPDATE messages SET content=? WHERE id=?", (content, msg_id))
            self.db.commit()

    def recent_messages(self, limit: int = 40) -> list[dict]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def messages_after(self, msg_id: int, limit: int = 200) -> list[dict]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM messages WHERE id>? ORDER BY id ASC LIMIT ?", (msg_id, limit)).fetchall()
        return [dict(r) for r in rows]

    def message_count(self) -> int:
        with self._lock:
            return int(self.db.execute("SELECT COUNT(*) FROM messages WHERE role='user'").fetchone()[0])

    def last_message_id(self) -> int:
        with self._lock:
            row = self.db.execute("SELECT MAX(id) FROM messages").fetchone()
        return int(row[0] or 0)

    def last_user_message_time(self) -> float | None:
        with self._lock:
            row = self.db.execute("SELECT ts FROM messages WHERE role='user' ORDER BY id DESC LIMIT 1").fetchone()
        return float(row[0]) if row else None

    def clear_history(self) -> None:
        with self._lock:
            self.db.execute("DELETE FROM messages")
            self.db.execute("DELETE FROM summaries")
            self.db.commit()

    # ------------------------------------------------------------------ facts
    def facts(self, include_inactive: bool = False) -> list[Fact]:
        q = "SELECT * FROM facts" + ("" if include_inactive else " WHERE active=1") + " ORDER BY importance DESC, updated DESC"
        with self._lock:
            rows = self.db.execute(q).fetchall()
        return [Fact(r["id"], r["text"], r["category"], r["importance"], r["ts"], r["updated"]) for r in rows]

    def add_fact(self, text: str, category: str = "general", importance: float = 3) -> int | None:
        text = text.strip().rstrip(".") + "."
        if len(text) < 6:
            return None
        if self._similar_fact(text) is not None:
            return None
        now = time.time()
        with self._lock:
            cur = self.db.execute("INSERT INTO facts(ts, updated, text, category, importance) VALUES(?,?,?,?,?)",
                                  (now, now, text, category, float(importance)))
            self.db.commit()
            return int(cur.lastrowid)

    def update_fact(self, fact_id: int, text: str | None = None, importance: float | None = None,
                    active: bool | None = None) -> None:
        sets, args = ["updated=?"], [time.time()]
        if text is not None:
            sets.append("text=?")
            args.append(text.strip())
        if importance is not None:
            sets.append("importance=?")
            args.append(float(importance))
        if active is not None:
            sets.append("active=?")
            args.append(1 if active else 0)
        args.append(fact_id)
        with self._lock:
            self.db.execute(f"UPDATE facts SET {', '.join(sets)} WHERE id=?", args)
            self.db.commit()

    def delete_fact(self, fact_id: int) -> None:
        with self._lock:
            self.db.execute("DELETE FROM facts WHERE id=?", (fact_id,))
            self.db.commit()

    def _similar_fact(self, text: str) -> int | None:
        new = set(_tokens(text))
        if not new:
            return None
        for f in self.facts():
            old = set(_tokens(f.text))
            if not old:
                continue
            jacc = len(new & old) / len(new | old)
            if jacc >= 0.75:
                return f.id
        return None

    def relevant_facts(self, query: str, k_top: int = 14, k_query: int = 6) -> list[Fact]:
        """Most important facts + those most related to the current message."""
        facts = self.facts()
        if not facts:
            return []
        now = time.time()

        def base_score(f: Fact) -> float:
            age_days = (now - f.updated) / 86400
            return f.importance + 1.5 * math.exp(-age_days / 7)

        ranked = sorted(facts, key=base_score, reverse=True)
        chosen = ranked[:k_top]
        q = Counter(_tokens(query))
        if q:
            df = Counter(t for f in facts for t in set(_tokens(f.text)))
            n = len(facts)

            def rel(f: Fact) -> float:
                toks = set(_tokens(f.text))
                return sum(math.log(1 + n / (1 + df[t])) for t in q if t in toks)

            extra = sorted((f for f in facts if f not in chosen), key=rel, reverse=True)
            chosen += [f for f in extra[:k_query] if rel(f) > 0]
        return chosen

    # -------------------------------------------------------------- summaries
    def add_summary(self, text: str, ts_start: float, ts_end: float, last_msg_id: int) -> None:
        with self._lock:
            self.db.execute("INSERT INTO summaries(ts_start, ts_end, text, last_msg_id) VALUES(?,?,?,?)",
                            (ts_start, ts_end, text.strip(), last_msg_id))
            self.db.commit()

    def summaries(self, limit: int = 4) -> list[dict]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM summaries ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def last_summarized_id(self) -> int:
        with self._lock:
            row = self.db.execute("SELECT MAX(last_msg_id) FROM summaries").fetchone()
        return int(row[0] or 0)

    # -------------------------------------------------------------- reminders
    def add_reminder(self, due: float, text: str) -> int:
        with self._lock:
            cur = self.db.execute("INSERT INTO reminders(created, due, text) VALUES(?,?,?)", (time.time(), due, text))
            self.db.commit()
            return int(cur.lastrowid)

    def due_reminders(self, now: float | None = None) -> list[dict]:
        now = now or time.time()
        with self._lock:
            rows = self.db.execute("SELECT * FROM reminders WHERE done=0 AND due<=? ORDER BY due", (now,)).fetchall()
        return [dict(r) for r in rows]

    def pending_reminders(self) -> list[dict]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM reminders WHERE done=0 ORDER BY due").fetchall()
        return [dict(r) for r in rows]

    def complete_reminder(self, rid: int) -> None:
        with self._lock:
            self.db.execute("UPDATE reminders SET done=1 WHERE id=?", (rid,))
            self.db.commit()

    def delete_reminder(self, rid: int) -> None:
        with self._lock:
            self.db.execute("DELETE FROM reminders WHERE id=?", (rid,))
            self.db.commit()

    # ------------------------------------------------------------ relationship
    def relationship(self) -> dict:
        first = self.get_state("first_met", time.time())
        affection = float(self.get_state("affection", 35.0))
        return {
            "first_met": first,
            "days_together": int((time.time() - first) // 86400),
            "affection": affection,
            "messages": self.message_count(),
            "last_seen": self.get_state("last_seen"),
        }

    def bump_affection(self, amount: float) -> float:
        aff = float(self.get_state("affection", 35.0))
        today = time.strftime("%Y-%m-%d")
        gained = self.get_state("affection_day", {"day": today, "gained": 0.0})
        if gained.get("day") != today:
            gained = {"day": today, "gained": 0.0}
        if amount > 0:
            amount = min(amount, max(0.0, 6.0 - gained["gained"]))  # daily cap
            gained["gained"] += amount
            self.set_state("affection_day", gained)
        aff = max(0.0, min(100.0, aff + amount))
        self.set_state("affection", aff)
        return aff

    def wipe_everything(self) -> None:
        with self._lock:
            for t in ("messages", "facts", "summaries", "reminders", "state"):
                self.db.execute(f"DELETE FROM {t}")
            self.db.commit()
        self.set_state("first_met", time.time())
