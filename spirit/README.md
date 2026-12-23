# Pocket spirit

A small talking character. The board is its ears, mouth and face. Your laptop is
its brain, so after the first setup it works with the internet unplugged.

Board -> Whisper (hears) -> Ollama (thinks) -> Piper (speaks) -> board

## 1. Laptop (do this at home, the downloads are several GB)

1. Install Ollama from https://ollama.com and open it.
2. Install uv: `brew install uv` (Mac), or see https://docs.astral.sh/uv
3. In this folder, run:

```
ollama pull gemma3:4b
uv venv --python 3.12
uv pip install -r requirements.txt
mkdir -p voices
curl -L -o voices/kokoro-v1.0.onnx https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
curl -L -o voices/voices-v1.0.bin https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
```

Try the character by typing, before touching any hardware:

```
uv run --no-project python server.py --chat
```

Then start it for the board. The first start downloads Whisper. If your computer asks
whether Python may accept connections, allow it.

```
uv run --no-project python server.py
```

8 GB laptop? Set `"whisper_model": "small"`, run `ollama pull gemma3:1b`, then set `"model": "gemma3:1b"` and
`"whisper_model": "base"` in character.json.

## 2. Board

Uploading replaces whatever is on the board, XiaoZhi included.

1. In Arduino IDE, install the **esp32** board package by Espressif.
2. Library Manager: install **Adafruit GFX Library**,
   **Adafruit ST7735 and ST7789 Library** and **Adafruit NeoPixel**.
3. Open `firmware/spirit/spirit.ino` and set these in the Tools menu:
   - Board: ESP32S3 Dev Module
   - Port: the one that appears when you plug the board in
   - PSRAM: OPI PSRAM
   - Flash Size: 16MB
   - Partition Scheme: 16M Flash (3MB APP/9.9MB FATFS)
   - Upload Speed: 115200
4. Click Upload. If it can't connect, hold BOOT while plugging in the cable.

## 3. First start

1. The screen says SETUP. On your phone, join the Wi-Fi it shows (`Spirit-XXXX`).
2. Open http://192.168.4.1 and enter your 2.4 GHz Wi-Fi and the spirit's name. The name
   must match `name` in character.json.
3. Join the same Wi-Fi with the laptop.

Say "hey KORA" (or "hey <your spirit's name>") and ask something. For 10 seconds after she
answers, you can keep talking without her name. You can also hold BOOT and talk, which skips
the wake word. Use the two volume buttons to go up or down.

With the wake word on, the board sends anything it hears to the laptop, which keeps whatever
doesn't start with her name to itself and throws it away. For button-only, set WAKE_WORD to 0 in the sketch. Press it while the spirit talks to interrupt.
To change Wi-Fi later, press RESET and hold BOOT **after** the start screen appears.

The setup Wi-Fi has no password, so use a workshop router, not your home network, in public.

## 4. Make it yours

Restart server.py after a change. For new faces, press RESET on the board too.

- **character.json**: `name`, `persona` (who it is), `knows` (facts and events), `model`,
  `voice`, `voice_speed`, `voice_pitch` (0.8 is deeper, 1.3 is smaller).
- **faces/**: PNGs with a transparent background, about 104 x 104. Only `neutral.png` is
  required. Others: happy laughing funny sad angry crying loving embarrassed surprised
  shocked thinking winking cool relaxed delicious kissy confident sleepy silly confused.
  Add `happy_talk.png` for an open mouth, and `neutral_blink.png` for blinking.
- **background.png**: 128 x 160.

**Voice** (`voice_engine` in character.json):
- `kokoro` (default, offline): voices such as af_heart, af_bella, af_kore, af_sky, af_jessica,
  af_nicole, bf_emma. `voice_speed` 1.1 is livelier, `voice_pitch` 1.1 is higher.
- `piper` (offline, lighter for weak laptops): e.g. en_US-ljspeech-medium. Download with
  `python -m piper.download_voices <name> --download-dir voices`. Samples: https://rhasspy.github.io/piper-samples
- `elevenlabs` (online, costs credits): set `voice` to a voice name in your ElevenLabs account
  (e.g. Minnie) and run `export ELEVENLABS_API_KEY=...` before starting server.py.
The Indonesian voice is `id_ID-news_tts-medium`. Its training data is licensed
CC BY-NC-SA (non-commercial). Check each voice's licence before using it at a paid event.

## Knowledge

She looks things up before answering a question, all offline:

- **wiki/**: put offline Wikipedia `.zim` files here, from https://library.kiwix.org.
  Good starting points: Simple English Wikipedia without pictures (about 1 GB), or
  Indonesian Wikipedia without pictures. Then run `uv pip install libzim` once.
- **notes/**: `.md` or `.txt` files in your own words, one fact per short paragraph.
  Notes are the most reliable way to teach her about your space, events and friends.

The server window prints `looked up: ...` when she uses something.

## Cloud mode

To use Claude and ElevenLabs instead of the local models (no reflash needed), make a file
called `.env` in this folder:

```
ANTHROPIC_API_KEY=sk-ant-...
ELEVENLABS_API_KEY=...
```

then start with `uv run --no-project python server.py --cloud`. It uses Claude Haiku,
the ElevenLabs voice Minnie and ElevenLabs Scribe for hearing, and she replies in a mix of
about 50% English, 30% Indonesian and 20% Japanese. Japanese shows as romaji on the screen.
Without `--cloud`, she's back to the local models. The board doesn't need any change. To change any of these, add a
`"cloud"` block to character.json, e.g. `"cloud": {"model": "claude-sonnet-4-6", "voice": "Roger", "reply_language": "English only"}`.
Cloud mode needs internet and uses your API credits.

## Speed

The server window prints how long hearing, thinking and voice took. To go faster:
try `"whisper_device": "mps"` on an Apple Silicon Mac (uses the GPU, experimental),
use `"whisper_model": "small"` (faster, weaker at Indonesian), set `"whisper_language"` to `"en"` or `"id"` if you only speak one, or use a
smaller model such as `gemma3:1b`.

## 5. Wiring for loose parts

| Part | Pin | ESP32-S3 |
|---|---|---|
| INMP441 mic | WS / SCK / SD | 4 / 5 / 6 |
| | VDD, GND, L/R | 3V3, GND, GND |
| MAX98357A amp | DIN / BCLK / LRC | 7 / 15 / 16 |
| | VIN, GND | 3V3, GND |
| ST7735 1.8" screen | SCL / SDA / RES | 21 / 47 / 45 |
| | DC (or A0) / CS / BLK (or LED) | 40 / 41 / 42 |
| | VCC, GND | 3V3, GND |

The speaker goes on the amp's + and -. Talk: BOOT on the ESP32 module (GPIO 0).
Volume up and down: the screen board buttons on GPIO 38 and 39.
If they're on other pins or the wrong way round, change VOL_UP and VOL_DOWN in the sketch.

## Problems

- **ASLEEP on screen**: server.py isn't running, the name differs, or the router blocks
  devices from seeing each other (common on cafe and office Wi-Fi).
- **PSRAM on screen**: set PSRAM to OPI PSRAM and upload again.
- **It mishears you**: talk about 15 cm from the mic. Lower MIC_SHIFT to 13 in the sketch.
- **Too loud or quiet**: use the volume buttons.
- **Odd border or wrong colours**: 1.8" screens vary. Try INITR_GREENTAB instead of
  INITR_BLACKTAB in the sketch.
- **Wakes up too often, or not at all**: raise or lower VAD_LOUDER in the sketch (3.0 by default).
  The server window shows `(not for me: ...)` for everything it ignored.
- **Slow answers**: use a smaller model, and set whisper_model to base.

## Free cloud mode: XiaoZhi

No API keys needed. Hearing, brain and voice come from the free xiaozhi.me cloud;
the board keeps this firmware, faces and wake word.

    uv pip install websockets
    uv run server.py --xiaozhi          # with the board
    uv run server.py --xiaozhi --chat   # type to her, no board

The first run prints a 6-digit code. In the xiaozhi.me console choose Add device,
enter the code, and link the device to your KORA agent (her role text lives there,
not in character.json). The laptop remembers this in `.xiaozhi.json`. Delete that
file to register as a new device.

Notes: this uses XiaoZhi's device protocol, which isn't an official API and can
change. Voice goes to XiaoZhi's servers. To use your own xiaozhi-esp32-server,
set `XIAOZHI_OTA=http://your-server:8002/xiaozhi/ota/` before starting.


## The setup page

    uv run server.py

opens a page in your browser (http://127.0.0.1:5197) where you can:

- switch between Local, Cloud 1 (Claude + ElevenLabs, paid) and Cloud 2 (XiaoZhi, free)
  without restarting or reflashing, with each mode's stack, cost and privacy explained
- see a dashboard of conversations, reply times and moods (kept in .history.jsonl)
- type to her and hear the replies on the laptop
- edit her character, voice, speed and pitch
- write notes she looks things up in (events, the space, anything)
- swap her faces with your own PNGs
- set up the clouds under Cloud setup: Claude and ElevenLabs keys for Cloud 1, the XiaoZhi device
  code for Cloud 2, and a Gemini key and voice for Cloud 3 (keys go in .env, never shown again)
- watch the live log

The page only opens on the laptop running the spirit, so nobody else on the
Wi-Fi can change her. The mode you pick is remembered in `.settings.json`.
`--local`, `--cloud1` or `--cloud2` start in that mode, and `--no-browser`
skips opening the page.


## Looks

A look is a face set plus the voice that goes with it, in `looks/<name>/`:

- **KORA** (she/her): the faces in `faces/`, Kokoro af_jessica, ElevenLabs Minnie
- **Neon** (he/him): Kokoro am_puck, ElevenLabs Liam
- **Static** (they/them): a blend of two Kokoro voices (af_sky+am_puck), ElevenLabs River

Pick one on the setup page under Look & voice. It sets the faces, both voices and her
pronouns; restart the board to load the new faces. Kokoro voices can be blended in
character.json too, e.g. `"voice": "af_sky*0.6+am_puck*0.4"`.

The Neon and Static faces are drawn by `make_looks.py`. Change the colours at the top and run
`python make_looks.py` to redraw them, or copy a folder in `looks/` and drop in your own PNGs
(one per mood, plus `_talk` versions).


## Cloud 3: Gemini

Free with your own key, and unlike Cloud 2 it uses your character, notes and Wikipedia.
Gemini hears (Flash-Lite), thinks (Flash-Lite) and speaks (Flash TTS, 30 voices).

1. Get a key at https://aistudio.google.com: **Get API key → Create API key**.
2. On the setup page: **Cloud setup → Cloud 3**, paste the key, pick a voice, then **Switch to Cloud 3**.

The server asks the API which models your key can use and picks the newest Flash-Lite and
Flash TTS. To pin them, add to character.json:

    "gemini": {"model": "gemini-3.5-flash-lite", "tts_model": "gemini-3.8-flash-tts", "voice": "Leda"}

Each look has its own Gemini voice: KORA Leda (youthful), Neon Puck (upbeat), Static Zephyr (bright).
On the free tier Google uses what you send to improve its products, and people may review it.
