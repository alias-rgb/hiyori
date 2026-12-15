"""Streaming sentence segmentation, emotion tag parsing and text cleanup for speech."""
from __future__ import annotations

import re
from dataclasses import dataclass

EMOTIONS = (
    "neutral", "happy", "laugh", "excited", "love", "shy", "sad", "worried",
    "surprised", "angry", "pout", "smug", "thinking", "sleepy",
)

SYNONYMS = {
    "joy": "happy", "joyful": "happy", "cheerful": "happy", "glad": "happy", "smile": "happy",
    "smiling": "happy", "grin": "happy", "content": "happy", "relieved": "happy", "grateful": "happy",
    "laughing": "laugh", "giggle": "laugh", "giggles": "laugh", "giggling": "laugh", "laughs": "laugh",
    "chuckle": "laugh", "amused": "laugh", "funny": "laugh",
    "excitement": "excited", "eager": "excited", "thrilled": "excited", "energetic": "excited",
    "proud": "smug", "teasing": "smug", "tease": "smug", "playful": "smug", "mischievous": "smug",
    "wink": "smug", "confident": "smug", "smirk": "smug",
    "affectionate": "love", "loving": "love", "caring": "love", "tender": "love", "warm": "love",
    "adoring": "love", "hug": "love", "heart": "love", "sweet": "love",
    "blush": "shy", "blushing": "shy", "flustered": "shy", "embarrassed": "shy", "nervous": "shy",
    "bashful": "shy", "timid": "shy",
    "sadness": "sad", "upset": "sad", "cry": "sad", "crying": "sad", "lonely": "sad", "hurt": "sad",
    "disappointed": "sad", "sigh": "sad", "melancholy": "sad",
    "concerned": "worried", "anxious": "worried", "scared": "worried", "afraid": "worried",
    "sorry": "worried", "apologetic": "worried", "uneasy": "worried", "fear": "worried",
    "shocked": "surprised", "amazed": "surprised", "astonished": "surprised", "gasp": "surprised",
    "wow": "surprised", "surprise": "surprised",
    "mad": "angry", "furious": "angry", "annoyed": "pout", "irritated": "pout", "grumpy": "pout",
    "sulking": "pout", "sulky": "pout", "huff": "pout", "jealous": "pout", "tsun": "pout",
    "curious": "thinking", "confused": "thinking", "pondering": "thinking", "hmm": "thinking",
    "think": "thinking", "wondering": "thinking", "puzzled": "thinking",
    "tired": "sleepy", "yawn": "sleepy", "drowsy": "sleepy", "exhausted": "sleepy",
    "calm": "neutral", "serious": "neutral", "normal": "neutral", "default": "neutral",
}

ACTION_WORDS = {
    "smile", "smiles", "smiling", "giggle", "giggles", "laugh", "laughs", "blush", "blushes",
    "sigh", "sighs", "pout", "pouts", "wink", "winks", "nod", "nods", "yawn", "yawns", "gasp",
    "gasps", "grin", "grins", "hug", "hugs", "tilts", "looks", "waves", "chuckles", "hums",
    "stretches", "whispers", "huffs", "smirks", "beams", "cries", "sniffles", "frowns",
}

_TAG_RE = re.compile(r"\[\s*([A-Za-z][A-Za-z _-]{1,24})\s*\]")
_ASTERISK_RE = re.compile(r"\*{1,2}([^*\n]{1,80})\*{1,2}")
_PAREN_RE = re.compile(r"\(([^()\n]{1,40})\)")
_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F900-\U0001F9FF\U00002B00-\U00002BFF"
    "\U0000FE0F\U0000200D\U000023E9-\U000023FA]+"
)
_KAOMOJI_RE = re.compile(r"(?:[\^>]_?[\^<]|[;:=][\-']?[)(DPp3]|<3|\bxD\b|\buwu\b|\bowo\b|T_T|;_;|\^\^)")
_URL_RE = re.compile(r"https?://\S+|www\.\S+")
# Her private background info is wrapped in <context> tags in the prompt; some models copy the tag into replies
# as a narration device ("<context>He left at 5:30<context>"). A block ends at the next tag or the end of the line.
_CTX_TAG = r"<\s*/?\s*context\s*>"
_CTX_TAG_RE = re.compile(_CTX_TAG, re.I)
_CTX_BLOCK_RE = re.compile(_CTX_TAG + r"[^\n]*?(?:" + _CTX_TAG + r"|(?=\n))", re.I)
# A line she writes for the user, e.g. "[Onii-chan: I'll be back soon.]" (emotion tags have no colon)
_SPEAKER_RE = re.compile(r"\[[^\[\]\n:]{1,24}:[^\]\n]*(?:\]|$)", re.M)   # closed, or to the line's end
_SPEAKER_DONE_RE = re.compile(r"\[[^\[\]\n:]{1,24}:[^\]\n]*(?:\]|(?=\n))")   # while streaming
_OPEN_BRACKET_RE = re.compile(r"\[[^\]\n]*$")
_MULTISPACE_RE = re.compile(r"[ \t]+")
_ABBREVIATIONS = ("mr.", "mrs.", "ms.", "dr.", "st.", "vs.", "etc.", "e.g.", "i.e.", "jr.", "sr.", "prof.")


def normalize_emotion(raw: str) -> str | None:
    key = raw.strip().lower().replace("-", " ").replace("_", " ")
    if key in EMOTIONS:
        return key
    if key in SYNONYMS:
        return SYNONYMS[key]
    for word in key.split():
        if word in EMOTIONS:
            return word
        if word in SYNONYMS:
            return SYNONYMS[word]
    return None


def _emotion_from_action(action: str) -> str | None:
    for word in re.findall(r"[a-z]+", action.lower()):
        cands = [word]
        if word.endswith("ing"):
            cands += [word[:-3], word[:-3] + "e"]
        if word.endswith("es"):
            cands.append(word[:-2])
        if word.endswith("s"):
            cands.append(word[:-1])
        for cand in cands:
            if cand in EMOTIONS:
                return cand
            if cand in SYNONYMS:
                return SYNONYMS[cand]
    return None


@dataclass
class Segment:
    emotion: str
    text: str           # display text (subtitles / chat log)
    speech: str         # cleaned text for TTS
    index: int = 0


def _is_action_paren(inner: str) -> bool:
    words = re.findall(r"[a-z]+", inner.lower())
    return len(words) <= 4 and any(w in ACTION_WORDS for w in words)


def _is_action(inner: str) -> bool:
    """*giggles* / *smiles softly* are stage directions; *Your Lie in April* is just emphasis."""
    words = re.findall(r"[a-z']+", inner.lower())
    if not words or len(words) > 8:
        return False
    if any(w in ACTION_WORDS for w in words):
        return True
    first = words[0]
    return first.endswith("s") and len(words) <= 4 and inner[:1].islower()


def _asterisks(text: str, keep_emphasis: bool = True) -> str:
    return _ASTERISK_RE.sub(lambda m: " " if _is_action(m.group(1)) else (m.group(1) if keep_emphasis else " "), text)


def strip_context(text: str) -> str:
    """Remove copied <context> blocks (closed or not) and lines she writes for the user."""
    text = _CTX_BLOCK_RE.sub(" ", text)
    m = _CTX_TAG_RE.search(text)
    if m:   # an unfinished block: drop it to the end of its line
        end = text.find("\n", m.end())
        text = text[:m.start()] + (text[end:] if end != -1 else "")
    return _SPEAKER_RE.sub(" ", text)


def _ctx_hold(buf: str) -> int:
    """Where streamed text must wait: an open <context> block, or what may be the start of the tag."""
    m = _CTX_TAG_RE.search(buf)
    if m:
        return m.start()
    b = _OPEN_BRACKET_RE.search(buf)   # "[Onii-chan: I'll be back soon. ..." must be judged whole
    if b:
        return b.start()
    i = buf.rfind("<")
    if i != -1:
        tail = re.sub(r"\s", "", buf[i:]).lower()
        if "<context>".startswith(tail) or "</context>".startswith(tail):
            return i
    return len(buf)


def clean_for_display(text: str) -> str:
    text = strip_context(text)
    text = _TAG_RE.sub("", text)
    text = _EMOJI_RE.sub(lambda m: "".join(c for c in m.group(0) if c in "♪♫☆★♡"), text)
    text = _asterisks(text)
    text = _PAREN_RE.sub(lambda m: "" if _is_action_paren(m.group(1)) else m.group(0), text)
    text = re.sub(r"(?<!\w)[*_#`]+|[*_#`]+(?!\w)", "", text)
    text = _MULTISPACE_RE.sub(" ", text).strip()
    text = re.sub(r"^[:;,.\-–—]+\s*", "", text)
    return text.strip()


def clean_for_speech(text: str) -> str:
    text = strip_context(text)
    text = _TAG_RE.sub(" ", text)
    text = _asterisks(text)

    def _paren(m: re.Match) -> str:
        inner = m.group(1)
        if _is_action_paren(inner):
            return " "
        return ", " + inner + ", "

    text = _PAREN_RE.sub(_paren, text)
    text = _URL_RE.sub("a link", text)
    text = _EMOJI_RE.sub(" ", text)
    text = _KAOMOJI_RE.sub(" ", text)
    text = re.sub(r"[*_#`|<>{}\[\]\\^=]", " ", text)
    text = text.replace("~", "").replace("…", "...")
    text = re.sub(r"([!?])\1+", r"\1", text)
    text = re.sub(r"\.{4,}", "...", text)
    text = re.sub(r"\s+([,.!?])", r"\1", text)
    text = re.sub(r",\s*,", ",", text)
    text = re.sub(r"^\s*[,.:;\-–—]+\s*", "", text)
    text = re.sub(r",\s*$", ".", text)
    text = _MULTISPACE_RE.sub(" ", text).strip()
    # Only punctuation left -> nothing to say
    if not re.search(r"[A-Za-z0-9\u00c0-\u024f]", text):
        return ""
    return text


class StreamSegmenter:
    """Turns a token stream into emotion-tagged speakable segments as early as possible."""

    def __init__(self, first_split_words: int = 7):
        self.buf = ""
        self.emotion = "neutral"
        self.count = 0
        self.first_split_words = first_split_words

    def _make(self, raw: str) -> Segment | None:
        # Pick up emotion tags and action hints anywhere in the raw text
        tag_emotion = None
        for m in _TAG_RE.finditer(raw):
            e = normalize_emotion(m.group(1))
            if e:
                tag_emotion = e
        if tag_emotion is None:
            for m in _ASTERISK_RE.finditer(raw):
                if not _is_action(m.group(1)):
                    continue
                e = _emotion_from_action(m.group(1))
                if e:
                    tag_emotion = e
                    break
        if tag_emotion:
            self.emotion = tag_emotion
        display = clean_for_display(raw)
        speech = clean_for_speech(raw)
        if not display and not speech:
            return None
        seg = Segment(self.emotion, display, speech, self.count)
        self.count += 1
        return seg

    def _find_boundary(self) -> int:
        """Index just past a sentence boundary in self.buf, or -1."""
        buf = self.buf
        # A new tag starting after some text is a boundary
        for m in _TAG_RE.finditer(buf):
            if m.start() > 0 and clean_for_display(buf[:m.start()]):
                return m.start()
        i = 0
        n = len(buf)
        while i < n:
            ch = buf[i]
            if ch == "\n":
                if buf[:i].strip():
                    return i + 1
            elif ch == "♪" and i + 1 < n and buf[i + 1] in " \n":
                return i + 1
            elif ch in ".!?…~":
                j = i + 1
                while j < n and buf[j] in ".!?…~\"')]”’":
                    j += 1
                if j >= n:
                    return -1  # need more text to know
                if buf[j] in " \n\t":
                    word = buf[:j].rsplit(None, 1)[-1].lower() if buf[:j].split() else ""
                    if ch == "." and (word in _ABBREVIATIONS or re.fullmatch(r"\d+\.", word or "")):
                        i = j
                        continue
                    return j
                i = j
                continue
            i += 1
        # Low-latency first chunk: split long first sentence at a comma
        if self.count == 0:
            m = None
            for m2 in re.finditer(r"[,;:—]\s", buf):
                m = m2
                words = len(clean_for_display(buf[:m2.start()]).split())
                if words >= self.first_split_words:
                    return m2.end()
        return -1

    def feed(self, delta: str) -> list[Segment]:
        self.buf = _SPEAKER_DONE_RE.sub(" ", _CTX_BLOCK_RE.sub(" ", self.buf + delta))   # finished blocks vanish
        hold = _ctx_hold(self.buf)   # an unfinished one waits until it ends (and is then dropped)
        self.buf, held = self.buf[:hold], self.buf[hold:]
        out: list[Segment] = []
        while True:
            cut = self._find_boundary()
            if cut <= 0:
                break
            raw, self.buf = self.buf[:cut], self.buf[cut:]
            seg = self._make(raw)
            if seg:
                out.append(seg)
        self.buf += held
        return out

    def flush(self) -> list[Segment]:
        raw, self.buf = strip_context(self.buf), ""
        seg = self._make(raw) if raw.strip() else None
        return [seg] if seg else []


def strip_tags(text: str) -> str:
    return clean_for_display(text)


def split_for_tts(text: str, max_chars: int = 220) -> list[str]:
    """Split a long speech string into TTS-sized pieces at natural boundaries."""
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []
    parts = re.split(r"(?<=[.!?])\s+", text)
    out, cur = [], ""
    for p in parts:
        if len(cur) + len(p) + 1 <= max_chars:
            cur = (cur + " " + p).strip()
        else:
            if cur:
                out.append(cur)
            while len(p) > max_chars:
                cut = p.rfind(",", 0, max_chars)
                cut = cut if cut > 40 else p.rfind(" ", 0, max_chars)
                cut = cut if cut > 0 else max_chars
                out.append(p[:cut + 1].strip())
                p = p[cut + 1:].strip()
            cur = p
    if cur:
        out.append(cur)
    return out
