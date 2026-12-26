#!/usr/bin/env python3
"""
Pocket spirit: the local brain.

  board  --(your voice)-->  Whisper -> Ollama -> Piper  --(voice, text, face)-->  board

Everything runs on this computer. Edit character.json and the faces folder to
make your own spirit, then restart this file.

  python server.py          run for the board
  python server.py --chat   type to your spirit here, without a board
  python server.py --cloud  Claude + ElevenLabs (paid keys in .env)
  python server.py --xiaozhi  the free xiaozhi.me cloud (no keys, add a code once)
"""
import argparse, base64, io, json, random, re, socket, struct, sys, textwrap, threading, time, unicodedata, wave
from collections import deque
import urllib.error, urllib.parse, urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
PORT = 5097 + 100          # 5197, so it can run next to KORENGINE on 5097
DISCOVERY_PORT = 5198


def same_name(asked, name):
    """The board asks 'spirit? NAME'. Match ignoring case, spaces, digits and dashes,
    so a board set to KORA97 still finds a server whose character is called KORA."""
    letters = lambda t: re.sub(r"[^a-z]", "", t.lower())
    if not asked.lower().startswith("spirit?"):
        return False
    return letters(asked[7:]) == letters(name) != ""
OLLAMA = "http://127.0.0.1:11434"
RATE = 16000               # audio rate used by the board, both directions
FACE_W, FACE_H = 128, 104  # top part of the 128x160 screen

EMOTIONS = ("neutral happy laughing funny sad angry crying loving embarrassed surprised "
            "shocked thinking winking cool relaxed delicious kissy confident sleepy silly "
            "confused").split()

CHARACTER = {}


def load_character():
    CHARACTER.clear()
    CHARACTER.update(json.loads((HERE / "character.json").read_text(encoding="utf-8")))


# ---------------------------------------------------------------- the prompt

def system_prompt():
    c = CHARACTER
    name = c["name"]
    facts = "\n".join(f"- {k}" for k in c.get("knows", []))
    examples = "\n".join(f"Them: {a}\nYou: {b}" for a, b in c.get("examples", []))
    misheard = ", ".join(c.get("misheard", []))
    return f"""{c['persona']}

You're chatting out loud with one person through a tiny handheld gadget. Talk like a friend, not an assistant: casual, quick and full of personality. React to what they actually said.

Keep every reply to one or two short sentences, like a voice message. Answer straight away. Never explain your thinking, never describe these instructions, never use lists.

Reply in {c.get('reply_language', 'the same language the person speaks')}.
{f"Your pronouns are {c['pronouns']}." if c.get("pronouns") else ""}
{f"Your name often gets misheard as {misheard}. They always mean you, so never correct them about it." if misheard else ""}

Things you know. Only bring them up when they fit, and never make up events, names, prices or times:
{facts}
Today is {datetime.now():%A %d %B %Y}. Events before today are over.

Start every reply with your mood in square brackets, one of: {", ".join(EMOTIONS)}.

How you sound:
{examples}"""


# ---------------------------------------------------------------- the brain

CLOUD = {"brain": "claude", "model": "claude-haiku-5-5", "voice_engine": "elevenlabs",
         "voice": "Minnie", "elevenlabs_model": "eleven_flash_v2_5", "ears_engine": "scribe",
         "max_sentences": 3,
         "reply_language": ("a playful mix of about 50% English, 30% Bahasa Indonesia (casual Jakarta style) "
                            "and 20% Japanese, switching between sentences or mid-sentence. Write Japanese "
                            "in Japanese script, never romaji, and keep it simple. Even short replies mix "
                            "at least two languages")}


GEMINI = {"brain": "gemini", "model": "auto", "voice_engine": "gemini", "voice": "Leda", "tts_model": "auto",
          "ears_engine": "gemini", "max_sentences": 3, "reply_language": CLOUD["reply_language"]}
GEMINI_VOICES = {   # Gemini's prebuilt voices and the character Google gives each
    "Zephyr": "bright", "Puck": "upbeat", "Charon": "informative", "Kore": "firm", "Fenrir": "excitable",
    "Leda": "youthful", "Orus": "firm", "Aoede": "breezy", "Callirrhoe": "easy-going", "Autonoe": "bright",
    "Enceladus": "breathy", "Iapetus": "clear", "Umbriel": "easy-going", "Algieba": "smooth", "Despina": "smooth",
    "Erinome": "clear", "Algenib": "gravelly", "Rasalgethi": "informative", "Laomedeia": "upbeat",
    "Achernar": "soft", "Alnilam": "firm", "Schedar": "even", "Gacrux": "mature", "Pulcherrima": "forward",
    "Achird": "friendly", "Zubenelgenubi": "casual", "Vindemiatrix": "gentle", "Sadachbia": "lively",
    "Sadaltager": "knowledgeable", "Sulafat": "warm"}


def env_key(name):
    """Read an API key from the .env file next to this script, or else from the environment."""
    import os
    f = HERE / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip().removeprefix("export ").strip() == name and v.strip():
                return v.strip().strip('"').strip("'")
    return os.environ.get(name, "").strip()


UA = {"User-Agent": "pocket-spirit/1.0", "Accept": "application/json"}


BUSY = (429, 500, 502, 503, 504, 529)


def open_retry(req, timeout, tries=3):
    """urlopen, but wait and try again when a cloud service says it's busy."""
    for n in range(tries):
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code not in BUSY or n == tries - 1:
                raise
            wait = 0.7 * (n + 1)
            print(f"  ({urllib.parse.urlparse(req.full_url).hostname} busy ({e.code}), trying again in {wait:.1f}s)")
            time.sleep(wait)


def api_error(e, who):
    detail = e.read().decode("utf-8", "replace")[:300] if hasattr(e, "read") else str(e)
    return f"{who} said {getattr(e, 'code', '')}: {detail}"


def ask(history):
    if CHARACTER.get("brain") == "claude":
        return ask_claude(history)
    if CHARACTER.get("brain") == "gemini":
        return ask_gemini(history)
    return ask_ollama(history)


def ask_gemini(history):
    import gemini
    key = env_key("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    wanted, system = CHARACTER.get("model"), system_prompt()
    while True:                          # move to another model if this one has no free quota
        try:
            model = gemini.pick(key, "text", wanted)
        except urllib.error.HTTPError as e:
            raise RuntimeError(gemini.error_text(e))
        try:
            yield from gemini.chat(key, model, system, history)
            return
        except gemini.NoQuota:
            if wanted and wanted != "auto":
                raise
            gemini._no_quota.add(model)
            print(f"  (Gemini {model} has no free quota on this key, trying another model)")


def ask_claude(history):
    """Yield pieces of text as Claude writes them."""
    key = env_key("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set")
    # Newer Claude models think before answering by default. That thinking counts against
    # max_tokens and adds delay, so turn it off for quick spoken replies.
    body = {"model": CHARACTER["model"], "max_tokens": 160, "stream": True,
            "system": system_prompt(), "messages": history, "thinking": {"type": "disabled"}}
    for attempt in (1, 2):
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "x-api-key": key,
                                      "anthropic-version": "2023-06-01", **UA})
        got, stop = False, None
        try:
            with open_retry(req, 60) as r:
                for line in r:
                    if not line.startswith(b"data:"):
                        continue
                    event = json.loads(line[5:])
                    if event.get("type") == "content_block_delta":
                        text = event["delta"].get("text", "")   # thinking blocks carry no "text"
                        got = got or bool(text.strip())
                        yield text
                    elif event.get("type") == "message_delta":
                        stop = event.get("delta", {}).get("stop_reason")
                    elif event.get("type") == "error":
                        raise RuntimeError(event["error"].get("message", "Claude error"))
            if not got:
                print(f"  (Claude sent back no words, stop reason: {stop})")
            return
        except urllib.error.HTTPError as e:
            msg = api_error(e, "Claude")
            if attempt == 1 and e.code == 400 and "thinking" in msg.lower():
                # This model can't turn thinking off: let it think, with room to answer after.
                body.pop("thinking")
                body["max_tokens"] = 1500
                continue
            raise RuntimeError(msg)


def ask_ollama(history):
    """Yield pieces of text as the model writes them."""
    body = {"model": CHARACTER["model"], "stream": True, "think": False, "keep_alive": "2h",
            "messages": [{"role": "system", "content": system_prompt()}] + history,
            "options": {"temperature": CHARACTER.get("temperature", 0.8), "num_predict": 90}}
    while True:
        req = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                for line in r:
                    msg = json.loads(line)
                    if msg.get("error"):
                        raise RuntimeError(msg["error"])
                    yield msg.get("message", {}).get("content", "")
            return
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            if e.code == 400 and "think" in body and "think" in detail:
                del body["think"]      # this model has no thinking switch
                continue
            raise RuntimeError(f"Ollama said {e.code}: {detail[:200]}")


def warm_brain():
    """Load the model into memory now, so the first answer isn't slow."""
    if CHARACTER.get("brain") in ("claude", "gemini"):
        return
    body = {"model": CHARACTER["model"], "prompt": "hi", "stream": False, "keep_alive": "2h",
            "options": {"num_predict": 1}}
    req = urllib.request.Request(OLLAMA + "/api/generate", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=120).read()
        print(f"Brain: {CHARACTER['model']} loaded")
    except OSError as e:
        print(f"Brain: couldn't load {CHARACTER['model']} yet ({e})")


def sentences(pieces):
    """Turn streamed text into (mood, sentence) pairs, as early as possible."""
    buf, mood, hidden = "", "neutral", False
    spoke = [False]
    def cut(b, final):
        nonlocal mood
        while True:
            m = re.match(r"\s*\[([a-zA-Z ]{1,20})\]\s*", b)
            if m:
                word = m.group(1).strip().lower()
                mood = word if word in EMOTIONS else mood
                b = b[m.end():]
                continue
            m = re.search(r"(?<=[.!?])[\"')]*\s+|(?<=[。！？])\s*|\n+", b)
            if not m and not spoke[0]:
                # the very first phrase: a comma is enough, so she starts talking sooner
                m = next((c for c in re.finditer(r"(?<=[,;:])\s+|(?<=[、])\s*", b)
                          if len(b[:c.start()].split()) >= 4), None)
            # a mood tag in the middle of the text also ends a sentence
            t = re.search(r"\[[a-zA-Z ]{1,20}\]", b)
            if t and (not m or t.start() < m.start()):
                out.append((mood, b[:t.start()])); b = b[t.start():]
                continue
            if not m:
                break
            out.append((mood, b[:m.end()])); b = b[m.end():]
        if final and b.strip():
            out.append((mood, b)); b = ""
        return b
    for p in pieces:
        buf += p
        if "</think>" in buf:
            buf, hidden = buf.split("</think>")[-1], False
        if "<think>" in buf:
            hidden = True
        if hidden:
            if "</think>" not in buf:
                continue
            buf, hidden = buf.split("</think>", 1)[1], False
        if buf.lstrip().startswith("<") and len(buf.lstrip()) < 8:
            continue                       # might be the start of <think>
        out = []
        buf = cut(buf, False)
        for m, t in out:
            if clean(t):
                spoke[0] = True
                yield m, clean(t)
    out = []
    if not hidden:
        cut(buf, True)
    yield from ((m, clean(s)) for m, s in out if clean(s))


def clean(text):
    """Tidy a sentence for the voice: no markdown, emojis or odd quotes."""
    for a, b in {"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"',
                 "\u2014": ", ", "\u2013": "-", "\u2026": "..."}.items():
        text = text.replace(a, b)
    text = re.sub(r"[*_#`\[\]]", "", text)
    text = "".join(c for c in text if unicodedata.category(c) != "So")   # emojis and symbols
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.!?。！？、])", r"\1", text)
    return text if re.search(r"\w", text) else ""


_kakasi = None


def screen_text(text):
    """The board's font only has plain Latin letters, so Japanese is shown in romaji."""
    global _kakasi
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", text):
        try:
            if _kakasi is None:
                import pykakasi
                _kakasi = pykakasi.kakasi()
            text = " ".join(part["hepburn"] or part["orig"] for part in _kakasi.convert(text))
        except ImportError:
            pass
    text = unicodedata.normalize("NFKC", text)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"\s+([,.!?])", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def pages(text):
    """Split a long sentence into captions of up to 4 lines of 20 letters."""
    lines = textwrap.wrap(text, 20)
    return [" ".join(lines[i:i + 4]) for i in range(0, len(lines), 4)]


# ------------------------------------------------------------- the library
# Drop .zim files (offline Wikipedia from library.kiwix.org) into wiki/,
# and your own .md or .txt notes into notes/. She looks things up before answering.

ASKING = re.compile(r"\b(who|what|whats|where|when|which|why|how|tell me|explain|define|meaning|"
                    r"siapa|apa|apakah|dimana|di mana|kapan|kenapa|mengapa|bagaimana|gimana|jelaskan|ceritain|ceritakan)\b", re.I)
STOP = set("""a an the is are was were be been am do does did of in on at to for from with about and or
my your you me i it its this that these those can could would should will tell explain what whats who
where when which why how please hey hi kora know does mean meaning define apa siapa dimana kapan kenapa
mengapa bagaimana gimana itu ini yang dan di ke dari dengan adalah tentang aku saya kamu jelaskan ceritain
ceritakan dong sih ya tau tahu""".split())


class Library:
    def __init__(self):
        self.archives, self.notes = [], []
        try:
            from libzim.reader import Archive
            for f in sorted((HERE / "wiki").glob("*.zim")):
                a = Archive(str(f))
                self.archives.append(a)
                print(f"Library: {f.name} ({a.article_count:,} articles)")
        except ImportError:
            if list((HERE / "wiki").glob("*.zim")):
                print("Library: run  uv pip install libzim  to read the wiki folder")
        for f in sorted((HERE / "notes").glob("*.*")):
            if f.suffix.lower() in (".md", ".txt"):
                for part in re.split(r"\n\s*\n", f.read_text(encoding="utf-8", errors="ignore")):
                    if part.strip():
                        self.notes.append(part.strip())
        if self.notes:
            print(f"Library: {len(self.notes)} notes")

    def lookup(self, question):
        """Return (titles, text) of what she found, or ([], "")."""
        if not ASKING.search(question) and "?" not in question:
            return [], ""
        name = CHARACTER["name"].lower()
        words = [w for w in re.findall(r"[\w'-]+", question.lower()) if w not in STOP and w != name]
        if not words:
            return [], ""
        found, titles = [], []
        note = self.best_note(words)
        if note:
            found.append(note); titles.append("notes")
        query = " ".join(words)
        for a in self.archives:
            hit = self.search(a, query)
            if hit:
                titles.append(hit[0]); found.append(f"{hit[0]}: {hit[1]}")
                break
        return titles, "\n".join(found)[:1400]

    def best_note(self, words):
        """The two note paragraphs that best match, favouring rare words like names."""
        import math
        words = [re.sub(r"'s$", "", w) for w in words]
        lows = [n.lower() for n in self.notes]
        weight = {}
        for w in set(words):
            df = sum(1 for low in lows if w in low)
            weight[w] = math.log((len(lows) + 1) / df) if df else 0
        scored = []
        for n, low in zip(self.notes, lows):
            s = sum(weight[w] for w in set(words) if w in low)
            if s > 0:
                scored.append((s, n))
        scored.sort(key=lambda x: -x[0])
        # at least one fairly rare word, or two ordinary ones
        good = [n for s, n in scored[:2] if s >= 1.2]
        return "\n".join(g[:700] for g in good)

    def search(self, archive, query):
        from libzim.search import Query, Searcher
        from libzim.suggestion import SuggestionSearcher
        def results(search, n=3):
            get = getattr(search, "get_results", None) or getattr(search, "getResults")
            return [getattr(r, "path", r) for r in get(0, n)]
        paths = []
        try:
            paths += results(SuggestionSearcher(archive).suggest(query))
        except Exception:
            pass
        try:
            if archive.has_fulltext_index:
                paths += results(Searcher(archive).search(Query().set_query(query)))
        except Exception:
            pass
        for path in paths:
            try:
                entry = archive.get_entry_by_path(path)
                item = entry.get_item()
                if "html" not in item.mimetype:
                    continue
                text = intro(bytes(item.content).decode("utf-8", "ignore"))
                if len(text) > 80:
                    return entry.title, text
            except Exception:
                continue
        return None


def intro(html):
    """The first real paragraphs of an article, as plain text."""
    out = []
    for p in re.findall(r"<p[^>]*>(.*?)</p>", html, re.S | re.I):
        p = re.sub(r"<sup.*?</sup>|<[^>]+>", "", p, flags=re.S)
        p = re.sub(r"\[\d+\]|&#?\w+;", " ", p)
        p = re.sub(r"\s+", " ", p).strip()
        if len(p) > 40:
            out.append(p)
        if sum(map(len, out)) > 700:
            break
    return " ".join(out)[:900]


# ------------------------------------------------------------ ears and mouth

class Ears:
    def __init__(self):
        self.gemini = None
        if CHARACTER.get("ears_engine") == "gemini":
            import gemini
            self.key = env_key("GEMINI_API_KEY")
            if not self.key:
                raise RuntimeError("Gemini key missing. Add it under Cloud setup.")
            try:
                self.gemini = gemini.pick(self.key, "text", CHARACTER.get("model"))
            except urllib.error.HTTPError as e:
                raise RuntimeError(gemini.error_text(e))
            self.model = None
            print(f"Ears: Gemini {self.gemini}")
            return
        if CHARACTER.get("ears_engine") == "scribe":
            self.key = env_key("ELEVENLABS_API_KEY")
            if not self.key:
                raise RuntimeError("ElevenLabs key missing. Add it under Keys.")
            self.model = None
            print("Ears: ElevenLabs Scribe")
            return
        from faster_whisper import WhisperModel
        self.lock = threading.Lock()
        name = CHARACTER["whisper_model"]
        devices = [("cpu", "int8")]
        if CHARACTER.get("whisper_device") == "mps":
            devices.insert(0, ("mps", "float16"))
        print(f"Ears: getting Whisper {name} (the first time this downloads it, which can take a while)...")
        for device, kind in devices:
            try:
                self.model = WhisperModel(name, device=device, compute_type=kind)
                print(f"Ears: testing on {device.upper()}...")
                self.listen(np.zeros(RATE, np.int16).tobytes(), warmup=True)
                print(f"Ears: Whisper {name} on {device.upper()}")
                return
            except Exception as e:
                if device == "cpu":
                    raise
                print(f"Ears: GPU not available ({str(e)[:60]}), using CPU")

    def listen(self, pcm, warmup=False, hint=True):
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        peak = float(np.abs(audio).max()) if len(audio) else 0
        if warmup:
            audio = (np.random.randn(RATE) * 0.01).astype(np.float32)
        elif len(audio) < RATE * 0.3 or peak < 0.01:
            return ""
        else:
            audio = audio * min(0.9 / peak, 20)
        if self.gemini:
            return self.gemini_listen(audio)
        if self.model is None:
            return self.scribe(audio)
        name = re.sub(r"\d+$", "", CHARACTER["name"])
        with self.lock:
            language = CHARACTER.get("whisper_language") or self.pick_language(audio)
            segs, _ = self.model.transcribe(audio, beam_size=1, vad_filter=True,
                                            condition_on_previous_text=False, language=language,
                                            initial_prompt=(f"Hey {name}, apa kabar? Mantap, keren. "
                                                            f"How's it going?") if hint else None,
                                            hotwords=name, without_timestamps=True)
            text = " ".join(s.text.strip() for s in segs).strip()
        return self.fix_name(text)

    def pick_language(self, audio):
        """Choose only between the languages in character.json (English and Indonesian)."""
        allowed = CHARACTER.get("languages", ["en", "id"])
        if len(allowed) == 1:
            return allowed[0]
        try:
            _, _, probs = self.model.detect_language(audio)
            probs = dict(probs)
            return max(allowed, key=lambda l: probs.get(l, 0))
        except Exception:
            return None

    def scribe(self, audio):
        try:
            text = scribe_request(self.key, audio, CHARACTER.get("whisper_language") or None)
            # Short clips can be mistaken for another language (and script). Retry in the
            # allowed languages if that happens.
            if re.search(r"[^\x00-\u024f\s\d\W]", text):
                for lang in CHARACTER.get("languages", ["en", "id"]):
                    text = scribe_request(self.key, audio, lang)
                    if text and not re.search(r"[^\x00-\u024f\s\d\W]", text):
                        break
            return self.fix_name(text)
        except OSError as e:
            print(f"  Scribe problem: {e}")
            return ""

    def gemini_listen(self, audio):
        import gemini, io, wave
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
            w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
        try:
            text, self.gemini = gemini.run(self.key, "text", CHARACTER.get("model"),
                                           lambda m: gemini.transcribe(self.key, m, buf.getvalue()))
            return self.fix_name(text)
        except (OSError, RuntimeError) as e:
            print(f"  Gemini hearing problem: {str(e)[:160]}")
            return ""

    def fix_name(self, text):
        text = re.sub(r"\b97\s*[KC]o+bo\s*-?\s*Lab\b", "97KoboLab", text, flags=re.I)
        for wrong in CHARACTER.get("misheard", []):
            text = re.sub(rf"\b{re.escape(wrong)}\b(\s*97)?", CHARACTER["name"], text, flags=re.I)
        return text


def scribe_request(key, audio, language=None):
    import io, wave, uuid
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    edge = uuid.uuid4().hex
    fields = [("model_id", "scribe_v2")]
    if language:
        fields.append(("language_code", {"en": "eng", "id": "ind"}.get(language, language)))
    body = b"".join(f"--{edge}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
                    for k, v in fields)
    body += (f"--{edge}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"talk.wav\"\r\n"
             f"Content-Type: audio/wav\r\n\r\n").encode() + buf.getvalue() + f"\r\n--{edge}--\r\n".encode()
    req = urllib.request.Request("https://api.elevenlabs.io/v1/speech-to-text", body,
                                 {"xi-api-key": key, "Content-Type": f"multipart/form-data; boundary={edge}", **UA})
    with open_retry(req, 30) as r:
        return (json.load(r).get("text") or "").strip()


class Mouth:
    """Turns text into 16 kHz speech with the engine chosen in character.json."""

    def __init__(self):
        self.engine = CHARACTER.get("voice_engine", "kokoro")
        self.lock = threading.Lock()
        if self.engine == "kokoro":
            from kokoro_onnx import Kokoro
            model, voices = HERE / "voices" / "kokoro-v1.0.onnx", HERE / "voices" / "voices-v1.0.bin"
            if not (model.exists() and voices.exists()):
                raise RuntimeError("Kokoro voice files missing in the voices folder. See 'Voice' in the README.")
            self.kokoro = Kokoro(str(model), str(voices))
        elif self.engine == "gemini":
            import gemini
            self.key = env_key("GEMINI_API_KEY")
            if not self.key:
                raise RuntimeError("Gemini key missing. Add it under Cloud setup.")
            try:
                self.tts = gemini.pick(self.key, "tts", CHARACTER.get("tts_model"))
            except urllib.error.HTTPError as e:
                raise RuntimeError(gemini.error_text(e))
            print(f"Voice: Gemini {self.tts}, {CHARACTER.get('voice')}")
        elif self.engine == "elevenlabs":
            self.key = env_key("ELEVENLABS_API_KEY")
            if not self.key:
                raise RuntimeError("ElevenLabs key missing. Add it under Keys.")
            self.voice_id = self.find_voice(CHARACTER["voice"])
        else:
            try:
                from piper_tts import PiperVoice
                from piper_tts.config import SynthesisConfig
            except ImportError:
                from piper import PiperVoice
                from piper.config import SynthesisConfig
            path = HERE / "voices" / (CHARACTER["voice"] + ".onnx")
            if not path.exists():
                raise RuntimeError(f"\nVoice not found. Download it once with:\n"
                         f"  python -m piper.download_voices {CHARACTER['voice']} --download-dir voices\n")
            self.voice = PiperVoice.load(str(path))
            self.config = SynthesisConfig

    def backup(self, text):
        """When the cloud voice fails, speak with Kokoro if it's installed, else stay silent."""
        try:
            if not hasattr(self, "spare"):
                from kokoro_onnx import Kokoro
                self.spare = Kokoro(str(HERE / "voices" / "kokoro-v1.0.onnx"), str(HERE / "voices" / "voices-v1.0.bin"))
            local = json.loads((HERE / "character.json").read_text(encoding="utf-8")).get("voice", "af_jessica")
            voice = local.split("+")[0].split("*")[0] if "+" in local else local
            audio, rate = self.spare.create(text, voice=voice, speed=1.0, lang="en-us")
            print("  (said it with the local voice instead)")
            return resample(np.asarray(audio, np.float32) * 32767, rate)
        except Exception:
            print("  (no local voice to fall back on, showing the words only)")
            return np.zeros(0, "<i2")

    def find_voice(self, name):
        """Accept a voice ID directly, or look the name up in your ElevenLabs voices."""
        if re.fullmatch(r"[A-Za-z0-9]{20}", name):
            return name
        req = urllib.request.Request("https://api.elevenlabs.io/v1/voices",
                                     headers={"xi-api-key": self.key, **UA})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                voices = json.load(r)["voices"]
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"\nCouldn't list your ElevenLabs voices. {api_error(e, 'ElevenLabs')}\n"
                     f"Tip: put the voice ID instead of the name in \"voice\".\n")
        for v in voices:
            if v["name"].lower().startswith(name.lower()) or v["voice_id"] == name:
                print(f"ElevenLabs voice: {v['name']}")
                return v["voice_id"]
        raise RuntimeError(f"\nNo ElevenLabs voice called {name} in your account. "
                 f"You have: {', '.join(v['name'] for v in voices)[:400]}\n")

    def say(self, text):
        """Return 16 kHz mono audio as int16."""
        speed = float(CHARACTER.get("voice_speed", 1.0))
        pitch = float(CHARACTER.get("voice_pitch", 1.0))
        with self.lock:
            if self.engine == "kokoro":
                voice = CHARACTER["voice"]
                lang = "en-gb" if voice.startswith("b") else "en-us"
                if "+" in voice:                 # a blend, like af_sky+am_puck (or af_sky*0.6+am_puck*0.4)
                    lang, parts = "en-us", [p.split("*") for p in voice.split("+")]
                    weights = [float(p[1]) if len(p) > 1 else 1.0 for p in parts]
                    voice = sum(self.kokoro.get_voice_style(p[0].strip()) * w for p, w in zip(parts, weights)) / sum(weights)
                audio, rate = self.kokoro.create(text, voice=voice, speed=speed / pitch, lang=lang)
                return resample(np.asarray(audio, np.float32) * 32767, rate * pitch)
            if self.engine == "gemini":
                import gemini
                try:
                    (raw, rate), self.tts = gemini.run(
                        self.key, "tts", CHARACTER.get("tts_model"),
                        lambda m: gemini.speak(self.key, m, CHARACTER.get("voice", "Leda"), text,
                                               CHARACTER.get("voice_style") or None))
                    return resample(np.frombuffer(raw, "<i2").astype(np.float32), rate * pitch)
                except (OSError, RuntimeError, KeyError, IndexError) as e:
                    print(f"  VOICE PROBLEM: Gemini {str(e)[:160]}")
                    return self.backup(text)
            if self.engine == "elevenlabs":
                body = json.dumps({"text": text, "model_id": CHARACTER.get("elevenlabs_model", "eleven_flash_v2_5")}).encode()
                req = urllib.request.Request(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{self.voice_id}?output_format=pcm_16000",
                    body, {"xi-api-key": self.key, "Content-Type": "application/json", **UA})
                try:
                    with open_retry(req, 30) as r:
                        return np.frombuffer(r.read(), "<i2").copy()
                except (urllib.error.URLError, OSError) as e:
                    print(f"  VOICE PROBLEM: {api_error(e, 'ElevenLabs')[:160]}")
                    return self.backup(text)
            # pitch works by playing faster or slower, so stretch the speech to match
            cfg = self.config(length_scale=pitch / speed)
            parts = list(self.voice.synthesize(text, syn_config=cfg))
        if not parts:
            return np.zeros(0, np.int16)
        audio = np.concatenate([p.audio_int16_array for p in parts]).astype(np.float32)
        return resample(audio, parts[0].sample_rate * pitch)


def resample(audio, rate):
    if len(audio) == 0:
        return np.zeros(0, np.int16)
    if rate > RATE:                        # soften what 16 kHz cannot carry
        n = 31
        x = np.arange(n) - n // 2
        k = np.sinc(x * RATE / rate) * np.hanning(n + 2)[1:-1]
        audio = np.convolve(audio, k / k.sum(), "same")
    t = np.arange(int(len(audio) * RATE / rate)) * rate / RATE
    audio = np.interp(t, np.arange(len(audio)), audio)
    return np.clip(audio, -32768, 32767).astype("<i2")


# -------------------------------------------------------------------- faces

def rgb565(img):
    a = np.asarray(img.convert("RGB"), dtype=np.uint16)
    return (((a[..., 0] >> 3) << 11) | ((a[..., 1] >> 2) << 5) | (a[..., 2] >> 3)).astype("<u2").tobytes()


def looks():
    """Every looks/<id>/look.json: a face set plus the voice that goes with it."""
    out = {}
    for f in sorted((HERE / "looks").glob("*/look.json")):
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        info["id"] = f.parent.name
        out[info["id"]] = info
    return out


def look_dir(look=None):
    info = looks().get(look or CHARACTER.get("look") or "kora", {})
    folder = HERE / info.get("folder", f"looks/{info.get('id', '')}") if info else HERE / "faces"
    return folder if folder.is_dir() else HERE / "faces"


def load_faces():
    """Every PNG in the current look's folder is placed on the background and sent to the board."""
    bg_file = HERE / "background.png"
    bg = (Image.open(bg_file).convert("RGB").resize((128, 160)) if bg_file.exists()
          else Image.new("RGB", (128, 160), (5, 6, 15)))
    out = {}
    for f in sorted(look_dir().glob("*.png")):
        name = f.stem.lower()
        if name.split("_")[0] not in EMOTIONS or len(name) > 23:
            print(f"  skipped {f.name}: use a mood name such as happy.png")
            continue
        face = Image.open(f).convert("RGBA")
        face.thumbnail((FACE_W, FACE_H), Image.LANCZOS)
        canvas = bg.convert("RGBA")
        canvas.alpha_composite(face, ((FACE_W - face.width) // 2, (FACE_H - face.height) // 2))
        out[name] = rgb565(canvas.crop((0, 0, FACE_W, FACE_H)))
    if "neutral" not in out:
        sys.exit(f"{look_dir().name}/neutral.png is missing. It is the one face every spirit needs.")
    return out


# ------------------------------------------------------- talking to the board
# A reply is a row of small packets: 1 letter, 4-byte length, then the content.
#   F face picture   M mood   T caption   A audio   Z the end

def packet(kind, data=b""):
    if isinstance(data, str):
        data = data.encode("ascii", "ignore")
    return kind.encode() + struct.pack("<I", len(data)) + data


class Spirit:
    def __init__(self, ears=None, mouth=None, xz=None):
        self.ears, self.mouth, self.xz = ears, mouth, xz
        self.library = Library()
        self.faces = load_faces()
        self.history, self.lock = {}, threading.Lock()
        self.last_reply = {}

    def speak(self, mood, text):
        try:
            audio = self.mouth.say(text)
        except Exception as e:
            print(f"  VOICE PROBLEM: {str(e)[:160]}")
            audio = np.zeros(0, "<i2")
        yield packet("M", mood)
        caps = pages(screen_text(text)) or ["..."]
        total, start = sum(map(len, caps)), 0
        for i, cap in enumerate(caps):
            end = len(audio) if i == len(caps) - 1 else start + len(audio) * len(cap) // total
            yield packet("T", cap)
            for j in range(start, end, 1024):
                yield packet("A", audio[j:min(j + 1024, end)].tobytes())
            start = end

    def answer(self, who, heard):
        """Yield (mood, sentence), and remember what was said."""
        with self.lock:
            past = self.history.setdefault(who, [])
            messages = past[-8:] + [{"role": "user", "content": heard}]
        titles, facts = self.library.lookup(heard)
        send = messages
        if facts:
            print(f"  looked up: {', '.join(titles)}")
            send = messages[:-1] + [{"role": "user", "content":
                f"{heard}\n\n(You just looked this up. Use it only if it answers the question, "
                f"in your own words and in one or two sentences:\n{facts})"}]
        said, done = [], 0
        try:
            for mood, s in sentences(ask(send)):
                said.append(f"[{mood}] {s}")
                yield mood, s
                done += s[-1:] in ".!?。！？"
                if done >= CHARACTER.get("max_sentences", 2):
                    break
        finally:
            if said:
                with self.lock:
                    past += [messages[-1], {"role": "assistant", "content": " ".join(said)}]
                    del past[:-8]

    def talk_xiaozhi(self, who, pcm, wake):
        """Same job as talk(), but XiaoZhi's cloud hears, thinks and speaks."""
        t0 = time.time()
        print(f"\n[{who}] {len(pcm) / 2 / RATE:.1f}s of audio, sent to XiaoZhi")
        if self.xz.code:
            yield packet("M", "thinking")
            yield packet("T", f"Add me on xiaozhi.me: {self.xz.code}")
            return
        follow_up = time.time() - self.last_reply.get(who, 0) < CHARACTER.get("follow_up_seconds", 10)

        def accept(heard):
            print(f"  YOU  > {heard or '(nothing)'}")
            if not wake or follow_up or called(heard):
                remember(heard=heard, t0=t0)
                return True
            print("  (not for me)")
            ignored()
            return False

        mood, caps, played, shown, first = None, [], 0, 0, True
        try:
            for kind, val in self.xz.converse(pcm=pcm, accept=accept):
                if kind == "mood":
                    mood = val if val in EMOTIONS else "neutral"
                    yield packet("M", mood)
                elif kind == "say":
                    if mood is None:
                        mood = "neutral"
                        yield packet("M", mood)
                    print(f"  {CHARACTER['name']} > [{mood}] {val}")
                    remember(mood, clean(val))
                    pgs = pages(screen_text(clean(val))) or []
                    # show each page of the caption after roughly the time it takes to say the one before
                    at = played
                    for cap in pgs:
                        caps.append((at, cap))
                        at += len(cap) * RATE * 7 // 100
                elif kind == "audio":
                    if first:
                        print(f"  (first sound {time.time() - t0:.1f}s after you let go)")
                        first = False
                    for j in range(0, len(val), 1024):
                        while shown < len(caps) and caps[shown][0] <= played:
                            yield packet("T", caps[shown][1])
                            shown += 1
                        chunk = val[j:j + 1024]
                        yield packet("A", chunk.tobytes())
                        played += len(chunk)
            for _, cap in caps[shown:]:
                yield packet("T", cap)
        except RuntimeError as e:
            print(f"  XIAOZHI PROBLEM: {e}")
            yield packet("M", "sleepy")
            yield packet("T", "XiaoZhi is offline. Check the laptop.")
            return
        if mood:
            self.last_reply[who] = time.time()

    def talk(self, who, pcm, wake=False):
        try:
            yield from self.talk_once(who, pcm, wake)
        finally:
            finish_turn()

    def talk_once(self, who, pcm, wake):
        if STATE["status"] != "ready":
            pending = STATE.get("xz")
            if pending is not None and pending.code:
                text = f"Add me on xiaozhi.me: {pending.code}"
            elif STATE["status"] == "error":
                text = "Setup needed. Open the page on the laptop."
            else:
                text = "Changing modes, one sec..."
            yield packet("M", "thinking")
            yield packet("T", text)
            return
        if self.xz:
            yield from self.talk_xiaozhi(who, pcm, wake)
            return
        t0 = time.time()
        heard = self.ears.listen(pcm, hint=not wake)
        heard_in = time.time() - t0
        print(f"\n[{who}] {len(pcm) / 2 / RATE:.1f}s of audio, heard in {heard_in:.1f}s")
        if wake:
            rest = strip_wake(heard) if heard else None
            if rest is None and heard and called(heard):
                rest = heard                     # name run into the greeting, e.g. "Heykora"
            follow_up = time.time() - self.last_reply.get(who, 0) < CHARACTER.get("follow_up_seconds", 10)
            if rest is None and not (follow_up and heard):
                print(f"  (not for me: {heard or 'noise'})")
                ignored()
                return
            if rest is not None:
                heard = rest
                if not re.search(r"\w", heard):
                    print("  YOU  > (her name)")
                    yield from self.speak("happy", random.choice(["Yes?", "Hmm?", "Ya?", "I'm here."]))
                    self.last_reply[who] = time.time()
                    return
        if not heard:
            print("  (nothing)")
            yield from self.speak("confused", "I didn't catch that.")
            return
        print(f"  YOU  > {heard}")
        remember(heard=heard, t0=t0)
        first = True
        try:
            for mood, s in self.answer(who, heard):
                if first:
                    t1 = time.time()
                print(f"  {CHARACTER['name']} > [{mood}] {s}")
                remember(mood, s)
                yield from self.speak(mood, s)
                if first:
                    print(f"  (thinking {t1 - t0 - heard_in:.1f}s, voice {time.time() - t1:.1f}s,"
                          f" first sound {time.time() - t0:.1f}s after you let go)")
                    first = False
        except (urllib.error.URLError, RuntimeError, OSError) as e:
            if isinstance(e, (BrokenPipeError, ConnectionResetError)):
                raise
            print(f"  BRAIN PROBLEM: {e}")
            yield from self.speak("sleepy", "My brain is offline. Check the server window.")
            return
        if first:
            yield from self.speak("confused", "My mind went blank. Ask me again.")
        self.last_reply[who] = time.time()


def wake_names():
    name = CHARACTER["name"]
    names = {name, re.sub(r"\d+$", "", name)} | set(CHARACTER.get("misheard", []))
    return sorted((n for n in names if n), key=len, reverse=True)


def strip_wake(text):
    """If text starts with 'hey <name>', return what comes after it. Otherwise None."""
    names = "|".join(re.escape(n) for n in wake_names())
    m = re.match(rf"\W*(?:(?:hey|hei|hay|he|hi|hai|halo|hallo|helo|hello|oi|ok|okay|yo|eh|ay|a)\W+)?(?:{names})\b(?:\W*97)?\W*",
                 text, re.I)
    return text[m.end():].strip() if m else None


# XiaoZhi's ears are tuned for Chinese, so "KORA" can come back in Chinese characters.
ZH_NAMES = "科拉 可拉 克拉 寇拉 扣拉 酷拉 考拉 卡拉 柯拉 口拉 蔻拉 可啦 克啦".split()


def called(heard):
    """Did they say her name at the start?"""
    if not heard:
        return False
    if strip_wake(heard) is not None:
        return True
    # Speech-to-text often runs the greeting and the name together ("Heykora 97"), so also
    # look for the name in the first letters with spaces and punctuation taken out.
    squashed = re.sub(r"[^a-z]", "", heard.lower())
    base = re.sub(r"[^a-z]", "", CHARACTER["name"].lower())
    names = [n for n in [base] + [re.sub(r"[^a-z]", "", m.lower()) for m in CHARACTER.get("misheard", [])] if len(n) >= 3]
    greet = "(?:hey|hei|hay|he|hi|hai|halo|hallo|helo|hello|oi|ok|okay|yo|eh|ay|a)?"
    if names and re.match(greet + "(?:" + "|".join(map(re.escape, names)) + ")", squashed):
        return True
    start = heard[:12]
    return any(n in start for n in ZH_NAMES + CHARACTER.get("misheard_zh", []))


def make_handler(spirit):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def start(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.end_headers()

        def do_GET(self):
            if self.path == "/" or self.path.startswith(("/api/", "/face/", "/fonts/", "/look/", "/brand/")):
                return setup_get(self, spirit)
            if self.path != "/faces":
                return self.send_error(404)
            STATE["board"], STATE["board_seen"] = self.client_address[0], time.time()
            self.start()
            version = FACES["version"]
            for name, pixels in spirit.faces.items():
                self.wfile.write(packet("F", name.encode().ljust(24, b"\0") + pixels))
            self.wfile.write(packet("Z"))
            FACES["boards"][self.client_address[0]] = version
            print(f"[{self.client_address[0]}] picked up {len(spirit.faces)} faces")

        def do_POST(self):
            if self.path.startswith("/api/"):
                return setup_post(self, spirit)
            size = int(self.headers.get("Content-Length", 0))
            if self.path != "/talk" or not 0 < size <= RATE * 2 * 30:
                return self.send_error(400)
            pcm = self.rfile.read(size)
            STATE["board"], STATE["board_seen"] = self.client_address[0], time.time()
            self.start()
            try:
                wake = self.headers.get("X-Wake") == "1"
                for p in spirit.talk(self.client_address[0], pcm, wake):
                    self.wfile.write(p)
                ip, v = self.client_address[0], FACES["version"]
                if ip not in FACES["boards"] or FACES["boards"][ip] == v or FACES.setdefault("asked", {}).get(ip) == v:
                    self.wfile.write(packet("Z"))
                else:
                    # Ending without Z makes the board reconnect, and reconnecting loads the faces again.
                    # Only once per change, so a board that can't reload never gets stuck in a loop.
                    FACES["asked"][ip] = v
                    print(f"  (sending the new faces to the board at {ip})")
            except (BrokenPipeError, ConnectionResetError):
                print("  (interrupted)")
    return Handler


def answer_discovery():
    """Boards shout 'SPIRIT? name' on the Wi-Fi. Reply if it is our name."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("", DISCOVERY_PORT))
    while True:
        try:
            data, addr = s.recvfrom(128)
        except OSError:
            continue
        want = data.decode("ascii", "ignore").strip()
        if same_name(want, CHARACTER['name']):
            s.sendto(f"SPIRIT! {PORT}".encode(), addr)
            print(f"[{addr[0]}] board found us")


def play(audio):
    """Play 16 kHz audio on this laptop's speakers (used when there is no board)."""
    import subprocess, tempfile, wave
    f = Path(tempfile.gettempdir()) / "spirit_reply.wav"
    with wave.open(str(f), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(np.asarray(audio, "<i2").tobytes())
    try:
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(str(f), winsound.SND_FILENAME)
        elif sys.platform == "darwin":
            subprocess.run(["afplay", str(f)])
        else:
            subprocess.run(["aplay", "-q", str(f)])
    except Exception as e:
        print(f"  (couldn't play sound: {e})")


def chat(spirit):
    print(f"\nType to {CHARACTER['name']}. Press Ctrl+C to stop.\n")
    while True:
        text = input("you > ").strip()
        if text and spirit.xz:
            mood, sound = "neutral", []
            try:
                for kind, val in spirit.xz.converse(text=text):
                    if kind == "mood":
                        mood = val
                    elif kind == "say":
                        print(f"{CHARACTER['name']} > [{mood}] {val}")
                    elif kind == "audio":
                        sound.append(val)
            except RuntimeError as e:
                print(f"  XIAOZHI PROBLEM: {e}")
            if sound:
                play(np.concatenate(sound))
        elif text:
            for mood, s in spirit.answer("keyboard", text):
                print(f"{CHARACTER['name']} > [{mood}] {s}")


# ------------------------------------------------------------ modes and the setup page

FACES = {"version": 1, "boards": {}}   # which faces each board has, so it can be told to fetch new ones
STATE = {"mode": "local", "status": "starting", "error": "", "board": None, "board_seen": 0, "xz": None,
         "last": {"mood": "neutral", "said": "", "heard": "", "at": 0}}


ENGINES = {}                 # built ears and mouths, kept so switching back is quick
SWITCH = threading.Lock()
MODES = ("local", "cloud", "xiaozhi", "gemini")
MODE_NAMES = {"local": "Local", "cloud": "Cloud 1 (Claude + ElevenLabs)", "xiaozhi": "Cloud 2 (XiaoZhi)",
              "gemini": "Cloud 3 (Gemini)"}
CLOUD1_KEYS = ("ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY")
KEY_NAMES = CLOUD1_KEYS + ("GEMINI_API_KEY",)
HISTORY = deque(maxlen=3000)      # finished conversations, newest last
TURN = {}
STATS = {"ignored": 0}


def remember(mood=None, said=None, heard=None, t0=None, source=None):
    """Keep her latest mood and line for the page, and collect the current conversation."""
    last = STATE["last"]
    if heard is not None:
        finish_turn()
        last.update(heard=heard, said="")
        TURN.update(t=t0 or time.time(), heard=heard, said=[], moods=[], mode=STATE["mode"],
                    source=source or "board", reply=None)
    if mood:
        last["mood"] = mood
        if TURN:
            TURN["moods"].append(mood)
    if said:
        last["said"] = (last["said"] + " " + said).strip() if last["said"] else said
        if TURN:
            if TURN["reply"] is None:
                TURN["reply"] = round(time.time() - TURN["t"], 2)
            TURN["said"].append(said)
    last["at"] = time.time()


def finish_turn():
    """Save the conversation in progress to the history (and .history.jsonl)."""
    if not TURN:
        return
    turn = {**TURN, "said": " ".join(TURN["said"]), "mood": (TURN["moods"] or ["neutral"])[0]}
    turn.pop("moods")
    TURN.clear()
    if not turn["said"]:
        return
    HISTORY.append(turn)
    try:
        with open(HERE / ".history.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(turn, ensure_ascii=False) + "\n")
    except OSError:
        pass


def load_history():
    try:
        lines = (HERE / ".history.jsonl").read_text(encoding="utf-8").splitlines()[-3000:]
    except OSError:
        return
    for line in lines:
        try:
            HISTORY.append(json.loads(line))
        except ValueError:
            pass


def ignored():
    STATS["ignored"] += 1


def stats():
    now = time.time()
    turns = list(HISTORY)
    day = [t for t in turns if now - t["t"] < 86400]
    hours = [0] * 24
    for t in day:
        hours[23 - int((now - t["t"]) // 3600)] += 1
    today0 = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    week = [t for t in turns if now - t["t"] < 7 * 86400]
    moods = {}
    for t in week:
        moods[t["mood"]] = moods.get(t["mood"], 0) + 1
    replies = [t["reply"] for t in turns[-50:] if t.get("reply") is not None]
    modes = {}
    for t in week:
        modes[t["mode"]] = modes.get(t["mode"], 0) + 1
    return {"today": sum(t["t"] >= today0 for t in turns),
            "last30": sum(now - t["t"] < 1800 for t in turns),
            "day": len(day), "week": len(week), "all": len(turns),
            "board_day": sum(t["source"] == "board" for t in day),
            "hours": hours, "moods": sorted(moods.items(), key=lambda m: -m[1])[:8],
            "modes": modes, "ignored": STATS["ignored"],
            "reply_avg": round(sum(replies) / len(replies), 2) if replies else None,
            "reply_best": min(replies) if replies else None,
            "recent": [{**t, "ago": now - t["t"]} for t in turns[-40:][::-1]]}


class Tee:
    """Print to the terminal and keep the last lines for the setup page."""

    def __init__(self, real):
        self.real, self.lines, self.n, self.buf, self.lock = real, deque(maxlen=400), 0, "", threading.Lock()

    def write(self, text):
        self.real.write(text)
        with self.lock:
            self.buf += text
            while "\n" in self.buf:
                line, self.buf = self.buf.split("\n", 1)
                self.n += 1
                self.lines.append((self.n, line))
        return len(text)

    def flush(self):
        self.real.flush()


def load_settings():
    try:
        return json.loads((HERE / ".settings.json").read_text())
    except (OSError, ValueError):
        return {}


def save_settings(**changes):
    data = {**load_settings(), **changes}
    (HERE / ".settings.json").write_text(json.dumps(data, indent=2))


def apply_mode(mode):
    """Reload character.json and lay the mode's settings on top."""
    load_character()
    if mode == "cloud":
        CHARACTER.update({**CLOUD, **CHARACTER.get("cloud", {})})
    elif mode == "xiaozhi":
        CHARACTER["brain"] = "xiaozhi"
    elif mode == "gemini":
        lang = CHARACTER.get("cloud", {}).get("reply_language")
        CHARACTER.update({**GEMINI, **({"reply_language": lang} if lang else {}), **CHARACTER.get("gemini", {})})


def cached(key, make):
    if key not in ENGINES:
        ENGINES[key] = make()
    return ENGINES[key]


def build_engines(mode):
    """Return (ears, mouth, xiaozhi) for a mode. Raises RuntimeError with a readable reason."""
    apply_mode(mode)
    if mode == "xiaozhi":
        from xiaozhi import XiaoZhi
        ota = load_settings().get("xiaozhi_ota") or None
        xz = cached(("xiaozhi", ota), lambda: XiaoZhi(HERE, ota=ota))
        STATE["xz"] = xz
        xz.start()
        return None, None, xz
    if mode == "cloud":
        missing = [k for k in CLOUD1_KEYS if not env_key(k)]
        if missing:
            raise RuntimeError(f"Missing {' and '.join(missing)}. Add them under Cloud setup.")
    elif mode == "gemini":
        if not env_key("GEMINI_API_KEY"):
            raise RuntimeError("Missing GEMINI_API_KEY. Add it under Cloud setup.")
    else:
        ok, models = ollama_status()
        if not ok:
            raise RuntimeError("Ollama isn't running. Open the Ollama app, then pick Local again.")
        want = CHARACTER["model"]
        if want not in models and want + ":latest" not in models:
            raise RuntimeError(f"Model missing. In a terminal run:  ollama pull {want}")
        threading.Thread(target=warm_brain, daemon=True).start()
    engine = CHARACTER.get("voice_engine", "kokoro")
    mouth = cached(("mouth", engine, "" if engine in ("kokoro", "gemini") else CHARACTER.get("voice"),
                    env_key("GEMINI_API_KEY")[-6:] if engine == "gemini" else ""), Mouth)
    mouth.say("Hi.")
    ears_engine = CHARACTER.get("ears_engine", "whisper")
    ears_id = {"scribe": env_key("ELEVENLABS_API_KEY")[-6:],
               "gemini": env_key("GEMINI_API_KEY")[-6:]}.get(ears_engine, CHARACTER.get("whisper_model"))
    ears = cached(("ears", ears_engine, ears_id), Ears)
    return ears, mouth, None


def switch_mode(spirit, mode):
    if mode not in MODES:
        return
    before = STATE["mode"] if STATE["status"] == "ready" else None
    waiting = STATE.get("xz")
    if waiting is not None and waiting.code:
        waiting.stop = True                    # don't keep waiting for a XiaoZhi code
    STATE.update(mode=mode, status="switching", error="", xz=None)

    def work():
        with SWITCH:
            if STATE["mode"] != mode:
                return
            print(f"\nSwitching to {MODE_NAMES[mode]}...")
            try:
                ears, mouth, xz = build_engines(mode)
            except (Exception, SystemExit) as e:
                reason = str(e).strip() or type(e).__name__
                print(f"! {MODE_NAMES[mode]} didn't start: {reason}")
                if before and spirit.mouth or (before == "xiaozhi" and spirit.xz):
                    apply_mode(before)          # keep her running the way she was
                    STATE.update(mode=before, status="ready", xz=spirit.xz,
                                 error=f"Couldn't switch to {MODE_NAMES[mode]}: {reason} Still in {MODE_NAMES[before]}.")
                    print(f"  Still in {MODE_NAMES[before]}.")
                else:
                    STATE.update(status="error", error=reason)
                return
            spirit.ears, spirit.mouth, spirit.xz = ears, mouth, xz
            spirit.history.clear()
            STATE.update(status="ready", error="")
            save_settings(mode=mode)
            print(f"{CHARACTER['name']} is ready in {MODE_NAMES[mode]}.")
    threading.Thread(target=work, daemon=True).start()


def ollama_status():
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=2) as r:
            return True, [m["name"] for m in json.load(r)["models"]]
    except (OSError, ValueError):
        return False, []


def to_wav(audio):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(np.asarray(audio, "<i2").tobytes())
    return base64.b64encode(buf.getvalue()).decode()


def note_path(name):
    name = re.sub(r"\.(md|txt)$", "", str(name or "").strip(), flags=re.I)
    name = re.sub(r"[^\w\- ]", "", name).strip().replace(" ", "-")[:60]
    if not name:
        raise ValueError("Give the note a name.")
    return HERE / "notes" / (name if name.endswith((".md", ".txt")) else name + ".md")


def is_local(handler):
    """The setup page only answers this laptop, so nobody else on the Wi-Fi can change her."""
    host = (handler.headers.get("Host") or "").split(":")[0].strip("[]")
    return handler.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1") and host in (
        "127.0.0.1", "localhost", "::1")


def send_json(handler, data, code=200):
    body = json.dumps(data, ensure_ascii=False).encode()
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def status(spirit):
    raw = json.loads((HERE / "character.json").read_text(encoding="utf-8"))
    ok, models = ollama_status()
    xz = STATE.get("xz")
    seen = time.time() - STATE["board_seen"] if STATE["board_seen"] else None
    try:
        me = json.loads((HERE / ".xiaozhi.json").read_text())
    except (OSError, ValueError):
        me = {}
    import xiaozhi as xzmod
    custom = load_settings().get("xiaozhi_ota") or ""
    xinfo = {"device": me.get("mac"), "added": bool(me.get("added")),
             "connected": STATE["mode"] == "xiaozhi" and STATE["status"] == "ready",
             "server": custom, "default_server": xzmod.OTA_URL}
    notes = sorted(f.name for f in (HERE / "notes").glob("*") if f.suffix.lower() in (".md", ".txt"))
    return {"mode": STATE["mode"], "status": STATE["status"], "error": STATE["error"],
            "xiaozhi_code": xz.code if xz is not None else None, "xiaozhi": xinfo,
            "board": STATE["board"], "board_seen": seen,
            "board_faces_old": bool(FACES["boards"]) and any(v != FACES["version"] for v in FACES["boards"].values()),
            "keys": {k: bool(env_key(k)) for k in KEY_NAMES},
            "ollama": ok, "models": models, "character": raw, "cloud_defaults": CLOUD,
            "gemini_defaults": GEMINI, "gemini_voices": GEMINI_VOICES,
            "faces": sorted(spirit.faces), "notes": notes,
            "wiki": sorted(f.name for f in (HERE / "wiki").glob("*.zim")),
            "emotions": EMOTIONS, "port": PORT,
            "looks": list(looks().values()), "look": raw.get("look") or "kora",
            "last": {**STATE["last"], "ago": time.time() - STATE["last"]["at"] if STATE["last"]["at"] else None}}


def setup_get(h, spirit):
    if not is_local(h):
        return h.send_error(403, "The setup page only opens on the laptop running the spirit")
    path = h.path.split("?")[0]
    if path == "/":
        body = (HERE / "setup.html").read_bytes()
        h.send_response(200)
        h.send_header("Content-Type", "text/html; charset=utf-8")
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        return h.wfile.write(body)
    if path == "/brand/logo.png":
        body = (HERE / "97kobolab-logo.png").read_bytes()
        h.send_response(200)
        h.send_header("Content-Type", "image/png")
        h.send_header("Cache-Control", "no-cache")
        h.end_headers()
        return h.wfile.write(body)
    if path.startswith("/fonts/"):
        f = HERE / "fonts" / re.sub(r"[^\w.\-]", "", path[7:])
        if f.suffix != ".woff2" or not f.exists():
            return h.send_error(404)
        body = f.read_bytes()
        h.send_response(200)
        h.send_header("Content-Type", "font/woff2")
        h.send_header("Cache-Control", "max-age=86400")
        h.end_headers()
        return h.wfile.write(body)
    if path.startswith("/look/"):
        _, _, look, name = path.split("/", 3)
        f = look_dir(re.sub(r"[^\w-]", "", look)) / (re.sub(r"[^\w]", "", name.removesuffix(".png")) + ".png")
        if not f.exists():
            return h.send_error(404)
        body = f.read_bytes()
        h.send_response(200)
        h.send_header("Content-Type", "image/png")
        h.end_headers()
        return h.wfile.write(body)
    if path.startswith("/face/"):
        f = look_dir() / (re.sub(r"[^\w]", "", path[6:].removesuffix(".png")) + ".png")
        if not f.exists():
            return h.send_error(404)
        body = f.read_bytes()
        h.send_response(200)
        h.send_header("Content-Type", "image/png")
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
        return h.wfile.write(body)
    if path == "/api/status":
        return send_json(h, status(spirit))
    if path == "/api/stats":
        return send_json(h, stats())
    if path == "/api/log":
        after = int(re.sub(r"\D", "", h.path.split("after=")[-1]) or 0) if "after=" in h.path else 0
        tee = sys.stdout if isinstance(sys.stdout, Tee) else None
        lines = [l for l in tee.lines if l[0] > after] if tee else []
        return send_json(h, {"lines": lines})
    if path == "/api/note":
        name = urllib.parse.unquote(h.path.split("name=")[-1])
        try:
            return send_json(h, {"name": name, "text": note_path(name).read_text(encoding="utf-8")})
        except (OSError, ValueError) as e:
            return send_json(h, {"error": str(e)}, 404)
    h.send_error(404)


def setup_post(h, spirit):
    if not is_local(h) or h.headers.get("X-Spirit") != "1":
        return h.send_error(403, "The setup page only works on the laptop running the spirit")
    size = int(h.headers.get("Content-Length", 0))
    raw = h.rfile.read(size) if 0 < size < 8_000_000 else b""
    path = h.path.split("?")[0]
    try:
        if path == "/api/face":
            name = re.sub(r"[^\w]", "", h.path.split("name=")[-1]).lower()
            if name.split("_")[0] not in EMOTIONS:
                raise ValueError("Name the face after a mood, like happy or happy_talk.")
            from PIL import Image
            img = Image.open(io.BytesIO(raw))
            img.load()
            img.save(look_dir() / f"{name}.png")
            spirit.faces = load_faces()
            FACES["version"] += 1
            print(f"Face {name} updated. The board picks it up the next time it hears you.")
            return send_json(h, {"ok": True})
        data = json.loads(raw or b"{}")
        if path == "/api/look":
            all_looks = looks()
            info = all_looks.get(data.get("id"))
            if not info:
                raise ValueError("No such look.")
            char = json.loads((HERE / "character.json").read_text(encoding="utf-8"))
            v = info.get("voice", {})
            char.update(look=info["id"], pronouns=info.get("pronouns", ""))
            if v.get("local"):
                char.update(voice=v["local"], voice_pitch=v.get("pitch", 1.0), voice_speed=v.get("speed", 1.0))
            if v.get("cloud"):
                char.setdefault("cloud", {})["voice"] = v["cloud"]
            if v.get("gemini"):
                char.setdefault("gemini", {})["voice"] = v["gemini"]
            (HERE / "character.json").write_text(json.dumps(char, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            load_character()
            spirit.faces = load_faces()
            FACES["version"] += 1
            print(f"Look: {info.get('name', info['id'])} ({info.get('pronouns', '')}). "
                  "The board picks it up the next time it hears you.")
            switch_mode(spirit, STATE["mode"])
            return send_json(h, {"ok": True})
        if path == "/api/mode":
            switch_mode(spirit, data.get("mode"))
            return send_json(h, {"ok": True})
        if path == "/api/xiaozhi":
            action = data.get("action")
            if action == "server":
                url = (data.get("url") or "").strip()
                if url and not re.fullmatch(r"https?://[\w.\-:]+(/[\w.\-/]*)?", url):
                    raise ValueError("That doesn't look like a server address (http://...).")
                save_settings(xiaozhi_ota=url)
                print(f"XiaoZhi server: {url or 'xiaozhi.me (default)'}")
            elif action == "reset":
                (HERE / ".xiaozhi.json").unlink(missing_ok=True)
                print("XiaoZhi: this laptop will register as a new device.")
            else:
                raise ValueError("Unknown action.")
            for key in [k for k in ENGINES if k[0] == "xiaozhi"]:
                ENGINES[key].stop = True
                ENGINES[key].close()
                del ENGINES[key]
            if STATE["mode"] == "xiaozhi":
                switch_mode(spirit, "xiaozhi")
            return send_json(h, {"ok": True})
        if path == "/api/key":
            name, value = data.get("name"), (data.get("value") or "").strip()
            if name not in KEY_NAMES or not re.fullmatch(r"[\w\-.]{10,300}", value):
                raise ValueError("That doesn't look like a key.")
            f = HERE / ".env"
            lines = [l for l in (f.read_text().splitlines() if f.exists() else [])
                     if l.split("=")[0].strip().removeprefix("export ").strip() != name]
            f.write_text("\n".join(lines + [f"{name}={value}"]) + "\n")
            try:
                f.chmod(0o600)
            except OSError:
                pass
            print(f"Saved {name}.")
            return send_json(h, {"ok": True})
        if path == "/api/character":
            char = data.get("character")
            if not isinstance(char, dict) or not str(char.get("name", "")).strip():
                raise ValueError("Her name can't be empty.")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,20}", char["name"]):
                raise ValueError("Use only letters, numbers, - and _ in the name (it goes on the board).")
            (HERE / "character.json").write_text(json.dumps(char, indent=2, ensure_ascii=False) + "\n",
                                                 encoding="utf-8")
            print("Character saved.")
            load_character()
            old = spirit.faces
            spirit.faces = load_faces()
            if set(old) != set(spirit.faces) or any(old[k] != spirit.faces.get(k) for k in old):
                FACES["version"] += 1
            switch_mode(spirit, STATE["mode"])
            return send_json(h, {"ok": True})
        if path == "/api/note":
            f = note_path(data.get("name"))
            text = data.get("text") or ""
            if text.strip():
                f.write_text(text.rstrip() + "\n", encoding="utf-8")
                print(f"Note {f.name} saved.")
            elif f.exists():
                f.unlink()
                print(f"Note {f.name} removed.")
            spirit.library = Library()
            return send_json(h, {"ok": True, "name": f.name})
        if path in ("/api/chat", "/api/voice"):
            text = (data.get("text") or "").strip()[:500]
            if not text:
                raise ValueError("Type something first.")
            if STATE["status"] != "ready":
                raise ValueError("She isn't ready yet. Check the mode at the top.")
            lines, sound, t0 = [], [], time.time()
            if path == "/api/voice":
                if spirit.xz:
                    raise ValueError("In XiaoZhi mode the voice is picked in the xiaozhi.me console.")
                sound.append(spirit.mouth.say(text))
            elif spirit.xz:
                mood = "neutral"
                for kind, val in spirit.xz.converse(text=text):
                    if kind == "mood":
                        mood = val
                    elif kind == "say":
                        lines.append({"mood": mood, "text": clean(val)})
                    elif kind == "audio":
                        sound.append(val)
            else:
                for mood, s in spirit.answer("web", text):
                    lines.append({"mood": mood, "text": s})
                    sound.append(spirit.mouth.say(s))
            if path == "/api/chat":
                remember(heard=text, t0=t0, source="page")
                for l in lines:
                    print(f"  (page) {CHARACTER['name']} > [{l['mood']}] {l['text']}")
                    remember(l["mood"], l["text"])
                if TURN:
                    TURN["reply"] = round(time.time() - t0, 2)   # whole reply incl. voice
                finish_turn()
            audio = np.concatenate(sound) if sound else np.zeros(0, "<i2")
            return send_json(h, {"lines": lines, "audio": to_wav(audio) if len(audio) else None})
        h.send_error(404)
    except (ValueError, RuntimeError, OSError) as e:
        send_json(h, {"error": str(e)}, 400)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chat", action="store_true", help="type to your spirit here, without a board")
    ap.add_argument("--local", action="store_true", help="start in local mode (Ollama + Kokoro)")
    ap.add_argument("--cloud", "--cloud1", action="store_true", help="start in Cloud 1 (Claude + ElevenLabs, paid)")
    ap.add_argument("--xiaozhi", "--cloud2", action="store_true", help="start in Cloud 2 (XiaoZhi, free)")
    ap.add_argument("--gemini", "--cloud3", action="store_true", help="start in Cloud 3 (Gemini, free tier key)")
    ap.add_argument("--no-browser", action="store_true", help="don't open the setup page")
    args = ap.parse_args()
    mode = ("gemini" if args.gemini else "xiaozhi" if args.xiaozhi else "cloud" if args.cloud else "local" if args.local
            else load_settings().get("mode", "local"))
    if args.chat:
        ears, mouth, xz = build_engines(mode)
        STATE.update(mode=mode, status="ready")
        if mode != "xiaozhi":
            warm_brain()
        return chat(Spirit(ears, mouth, xz))
    sys.stdout = Tee(sys.stdout)
    load_history()
    load_character()
    spirit = Spirit()
    threading.Thread(target=answer_discovery, daemon=True).start()
    server = ThreadingHTTPServer(("", PORT), make_handler(spirit))
    url = f"http://127.0.0.1:{PORT}"
    print(f"\n{CHARACTER['name']} is waking up. Setup page: {url}")
    print(f"On the board, use the spirit name: {CHARACTER['name']}\n")
    switch_mode(spirit, mode)
    if not args.no_browser:
        import webbrowser
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nGoodnight.")
