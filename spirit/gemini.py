"""
Gemini for Cloud 3: hearing, thinking and speaking through Google's Gemini API.

Needs a free API key from Google AI Studio (aistudio.google.com) saved as GEMINI_API_KEY.
Model names change often, so by default this asks the API which models the key can use and
picks the newest Flash-Lite (for hearing and thinking) and Flash TTS (for speaking).
"""
import base64, io, json, re, time, urllib.error, urllib.request, wave

API = "https://generativelanguage.googleapis.com/v1beta"
_models = {}
_voice_shape = {}


def _post(key, path, body, timeout=40, stream=False):
    req = urllib.request.Request(f"{API}/{path}", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "x-goog-api-key": key})
    for n in range(3):
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and n < 2:
                print(f"  (Gemini busy ({e.code}), trying again)")
                time.sleep(0.8 * (n + 1))
                continue
            raise


def error_text(e):
    try:
        return f"Gemini said {e.code}: " + json.loads(e.read())["error"]["message"][:240]
    except Exception:
        return f"Gemini error: {e}"


def models(key):
    """Every model name this key can call generateContent on."""
    if key not in _models:
        req = urllib.request.Request(f"{API}/models?pageSize=200", headers={"x-goog-api-key": key})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.load(r)
        _models[key] = [m["name"].split("/")[-1] for m in data.get("models", [])
                        if "generateContent" in m.get("supportedGenerationMethods", [])]
    return _models[key]


def _version(name):
    return tuple(int(x) for x in re.findall(r"\d+", name)[:3]) or (0,)


def pick(key, kind, wanted="auto"):
    """kind is 'text' or 'tts'. A name other than 'auto' is used as it is."""
    if wanted and wanted != "auto":
        return wanted
    names = models(key)
    skip = ("image", "live", "embedding", "audio", "native", "exp", "computer", "robotics", "translate")
    if kind == "tts":
        pool = [n for n in names if "tts" in n and "pro" not in n]
    else:
        pool = [n for n in names if "flash" in n and "tts" not in n and not any(s in n for s in skip)]
        lite = [n for n in pool if "lite" in n]
        pool = lite or pool
    if not pool:
        raise RuntimeError(f"Your Gemini key has no {kind} model available.")
    # newest version first; a stable name beats a preview of the same version
    return sorted(pool, key=lambda n: (_version(n), "preview" not in n))[-1]


def chat(key, model, system, history, max_tokens=220):
    """Yield pieces of the reply as Gemini writes them."""
    contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in history]
    body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
            "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.9,
                                 # thinking slows spoken replies and eats the token budget
                                 "thinkingConfig": {"thinkingLevel": "minimal"}}}
    for attempt in (1, 2):
        try:
            with _post(key, f"models/{model}:streamGenerateContent?alt=sse", body, 60) as r:
                got = False
                for line in r:
                    if not line.startswith(b"data:"):
                        continue
                    event = json.loads(line[5:])
                    for cand in event.get("candidates", []):
                        for part in cand.get("content", {}).get("parts", []):
                            if part.get("text") and not part.get("thought"):
                                got = True
                                yield part["text"]
                        if not got and cand.get("finishReason") not in (None, "STOP"):
                            print(f"  (Gemini stopped early: {cand.get('finishReason')})")
            return
        except urllib.error.HTTPError as e:
            msg = error_text(e)
            if attempt == 1 and e.code == 400 and "think" in msg.lower():
                cfg = body["generationConfig"]
                cfg.pop("thinkingConfig")
                if "2.5" in model:
                    cfg["thinkingConfig"] = {"thinkingBudget": 0}
                cfg["maxOutputTokens"] = 1500
                continue
            raise RuntimeError(msg)


def transcribe(key, model, wav_bytes, languages="English or Indonesian, sometimes with Japanese"):
    body = {"contents": [{"role": "user", "parts": [
        {"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(wav_bytes).decode()}},
        {"text": f"Transcribe this speech word for word. It is {languages}. Reply with only the "
                 "words that were said, in the language they were said in. If nobody speaks, reply with nothing."}]}],
        "generationConfig": {"maxOutputTokens": 200, "temperature": 0,
                             "thinkingConfig": {"thinkingLevel": "minimal"}}}
    try:
        r = _post(key, f"models/{model}:generateContent", body, 30)
    except urllib.error.HTTPError as e:
        if e.code == 400 and "think" in error_text(e).lower():
            body["generationConfig"].pop("thinkingConfig")
            r = _post(key, f"models/{model}:generateContent", body, 30)
        else:
            raise RuntimeError(error_text(e))
    with r:
        data = json.load(r)
    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    return " ".join(p.get("text", "") for p in parts if not p.get("thought")).strip()


def speak(key, model, voice, text, style=None):
    """Return (int16 samples as bytes, sample rate)."""
    part = {"text": text}
    if style:
        part["text"] = f"Say {style}: {text}"
    # Older TTS models take prebuiltVoiceConfig, newer ones name the voice directly.
    # Try the one that worked last time for this model first.
    shapes = [{"voice": voice}, {"prebuiltVoiceConfig": {"voiceName": voice}}]
    if _voice_shape.get(model) == "prebuilt":
        shapes.reverse()
    r, last = None, None
    for shape in shapes:
        body = {"contents": [{"role": "user", "parts": [part]}],
                "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": shape}}}
        try:
            r = _post(key, f"models/{model}:generateContent", body, 40)
            _voice_shape[model] = "prebuilt" if "prebuiltVoiceConfig" in shape else "voice"
            break
        except urllib.error.HTTPError as e:
            last = e
            if e.code != 400:
                break
    if r is None:
        raise RuntimeError(error_text(last))
    with r:
        data = json.load(r)
    inline = data["candidates"][0]["content"]["parts"][0]["inlineData"]
    raw = base64.b64decode(inline["data"])
    if raw[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw)) as w:
            return w.readframes(w.getnframes()), w.getframerate()
    rate = int((re.search(r"rate=(\d+)", inline.get("mimeType", "")) or [0, 24000])[1])
    return raw, rate
