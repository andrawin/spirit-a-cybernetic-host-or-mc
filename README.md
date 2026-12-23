# Spirit: a cybernetic host or MC

Build a small talking character that lives on an ESP32-S3 board with a screen, a mic and a
speaker. The board is its ears, mouth and face; your laptop is its brain. Once installed, it
runs with the internet unplugged.

Made at [97KoboLab](https://www.instagram.com/97kobo.lab/), Blok M, Jakarta, for the Pocket Spirit
workshop. KORA97, 97KoboLab's host, is the worked example.

<p align="center">
  <img src="docs/kora.png" width="160" alt="KORA (she/her)">
  <img src="docs/neon.png" width="160" alt="Neon (he/him)">
  <img src="docs/static.png" width="160" alt="Static (they/them)">
</p>

## What you need

- **Board:** ESP32-S3 N16R8 DevKit on a carrier with a 1.8" ST7735 screen (128×160), an INMP441
  mic and a MAX98357A speaker amp. Wiring for loose parts is in [spirit/README.md](spirit/README.md).
- **Laptop:** Mac (Apple Silicon or Intel, macOS 14+) or Windows 10 22H2 / 11 (64-bit), 16 GB of
  memory recommended (8 GB works with a lighter setup), 15 GB free disk.
- **A data USB cable** and 2.4 GHz Wi-Fi that the laptop and board can share.

## 1. Get this folder

Click **Code → Download ZIP** above and unzip it into Downloads, or:

```
git clone https://github.com/andrawin/spirit-a-cybernetic-host-or-mc
```

## 2. Install the brain (at home, 30–60 minutes, about 6 GB)

1. Install **Ollama** from [ollama.com/download](https://ollama.com/download) and open it once.
2. Run the installer for your laptop:
   - **Mac:** double-click `install-mac.command`. The first time, macOS may block it: right-click it,
     choose **Open**, then **Open** again.
   - **Windows:** double-click `install-windows.bat`. If SmartScreen appears, click **More info → Run anyway**.

The installer sets up Python, the voice (Kokoro), the brain (Gemma 3 via Ollama) and the ears
(Whisper). On laptops with less than 12 GB of memory it picks smaller models by itself. It's safe
to run again if something fails halfway.

## 3. Flash the board

Easiest: open the **[web flasher](https://andrawin.github.io/spirit-a-cybernetic-host-or-mc/)** in
Chrome or Edge, plug the board in and click **Connect and flash**.

Or run `flash-mac.command` / `flash-windows.bat` with the board plugged in.

The board then shows **SETUP**. Join its `Spirit-XXXX` Wi-Fi with your phone, open
`192.168.4.1`, and enter your Wi-Fi and the spirit's name (it must match `name` in
`spirit/character.json`; KORA97 by default).

## 4. Start it

Double-click `start-mac.command` or `start-windows.bat`. The setup page opens in your browser at
`http://127.0.0.1:5197`, and the board finds the laptop on the Wi-Fi by itself.

Say **"hey KORA"** and ask something, or hold the **BOOT** button while you talk. The other two
buttons are volume.

On Windows, when the firewall asks about Python, tick **Private networks** and click
**Allow access**; the board can't find the laptop without this.

## Make it yours

Everything is on the setup page:

| Page | What it does |
| --- | --- |
| Home | Conversations, reply times and moods |
| Talk | Type to your spirit and hear it, without the board |
| Mode | **Local** (free, offline) · **Cloud 1** (Claude + ElevenLabs, your paid keys) · **Cloud 2** (XiaoZhi, free) |
| Character | Name, personality, what it knows, example lines, languages |
| Knowledge | Notes it looks things up in, like your events |
| Look & voice | KORA (she/her), Neon (he/him) or Static (they/them), or your own faces |
| Cloud setup | Keys for Cloud 1, the device code for Cloud 2 |
| Log | What it hears and says, live |

Details, wiring, troubleshooting and the file formats are in [spirit/README.md](spirit/README.md).

## What's in here

| Path | What |
| --- | --- |
| `spirit/` | The brain: `server.py`, the setup page, character, notes, faces and looks |
| `firmware/spirit/spirit.ino` | The board's firmware source (Arduino, ESP32 core 3.3) |
| `docs/` | The web flasher and the ready-made firmware, `spirit-esp32s3.bin` |
| `install-*`, `start-*`, `flash-*` | One-click scripts for Mac and Windows |

## Privacy

In Local mode nothing leaves the laptop. Cloud 1 sends audio to ElevenLabs and text to Anthropic;
Cloud 2 sends audio to XiaoZhi's servers in China. Keys stay in `spirit/.env`, and conversations
are kept in `spirit/.history.jsonl` for the dashboard; both stay on your laptop and out of git.

## Credits

Kokoro voice model ([kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx)), Whisper via
[faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Ollama](https://ollama.com),
[XiaoZhi](https://github.com/78/xiaozhi-esp32), [ESP Web Tools](https://esphome.github.io/esp-web-tools/),
and fonts by GGBotNet (CC0, see `spirit/fonts/`).
