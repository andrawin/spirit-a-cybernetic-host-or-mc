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

## Where things happen

You'll move between a few places. Every step below starts by saying which one.

| Place | What it is |
| --- | --- |
| **GitHub** | This page, in your web browser |
| **The kit folder** | The folder you download in step 1, opened in Finder (Mac) or File Explorer (Windows) |
| **The web flasher** | [andrawin.github.io/spirit-a-cybernetic-host-or-mc](https://andrawin.github.io/spirit-a-cybernetic-host-or-mc/), in Chrome or Edge |
| **Your phone** | Used once, to give the board your Wi-Fi |
| **The setup page** | `http://127.0.0.1:5197`, which opens in your browser by itself when the spirit starts |
| **The board** | Its screen and its three buttons |

## 1. Download the kit

**Where: GitHub (this page)**

1. At the top of this page, click the green **Code** button, then **Download ZIP**.
2. Open your **Downloads** folder.
   - **Mac:** Safari unzips it for you. Otherwise double-click the ZIP.
   - **Windows:** right-click the ZIP, choose **Extract All…**, then **Extract**.
3. You now have a folder called `spirit-a-cybernetic-host-or-mc-main`. This is **the kit folder** in the steps below.

Know git? `git clone https://github.com/andrawin/spirit-a-cybernetic-host-or-mc` works too, and `git pull` gets updates later.

## 2. Install Ollama (the brain's engine)

**Where: your browser, at [ollama.com/download](https://ollama.com/download)**

1. Download Ollama for your system and install it like any app.
2. Open it once. A small llama icon appears in the menu bar (Mac) or the taskbar tray (Windows). Leave it there.

## 3. Install the spirit (at home: 30–60 minutes, about 6 GB)

**Where: the kit folder**

- **Mac:** double-click `install-mac.command`.
  If macOS says it can't be opened: right-click the file, choose **Open**, then **Open** again.
- **Windows:** double-click `install-windows.bat`.
  If a blue "Windows protected your PC" box appears: click **More info**, then **Run anyway**.

A text window opens and shows progress. Leave it alone until it says **All set**, then close it.
On laptops with less than 12 GB of memory it picks smaller models by itself. If it stops halfway,
just run it again: it carries on where it left off.

## 4. Flash the board

Skip this if your board was handed to you already flashed (it shows **SETUP** or **HELLO?** when plugged in).

**Where: the web flasher, in Chrome or Edge**

1. Plug the board into your laptop with a USB cable that carries data. If the board has two USB ports, use the one marked **COM** or **UART**.
2. On the web flasher page, click **Connect and flash**.
3. A small window lists ports. Pick the one that says **USB Serial**, **CH340** or **usbserial**, then click **Connect**, then **Install**.
4. Wait about a minute. The board's screen shows **SETUP**.

No Chrome or Edge? In the kit folder, double-click `flash-mac.command` or `flash-windows.bat` instead.

## 5. Put the board on your Wi-Fi

**Where: the board's screen, then your phone**

1. The board's screen shows **SETUP** and a Wi-Fi name like `Spirit-1A2B`.
2. On your phone, open **Settings → Wi-Fi** and join `Spirit-1A2B` (it has no password).
3. On your phone's browser, go to `192.168.4.1`.
4. Enter your Wi-Fi name and password (it must be **2.4 GHz** Wi-Fi) and the spirit's name, `KORA97`. Tap **Save**.
5. The board restarts and shows **HELLO?** while it looks for your laptop. Make sure the laptop is on the same Wi-Fi.

## 6. Start the spirit

**Where: the kit folder**

- **Mac:** double-click `start-mac.command` (the first time: right-click, **Open**, **Open**).
- **Windows:** double-click `start-windows.bat`. When the firewall asks about Python, tick
  **Private networks** and click **Allow access**; the board can't find the laptop without this.

A text window opens and the **setup page** opens in your browser. Within a few seconds the board
switches from **HELLO?** to the spirit's face. **Keep the text window open**: closing it puts the
spirit to sleep.

## 7. Talk

**Where: the board**

Say **"hey KORA"** and ask something. Or hold the **BOOT** button on the ESP32 module while you
talk and let go when you're done. The two buttons beside the screen are volume up and down.

**Next time**, you only need steps 6 and 7.

## Make it yours

**Where: the setup page** (`http://127.0.0.1:5197`; it only opens on the laptop running the spirit)

| Page | What it does |
| --- | --- |
| Home | Conversations, reply times and moods |
| Talk | Type to your spirit and hear it, without the board |
| Mode | **Local** (free, offline) · **Cloud 1** (Claude + ElevenLabs, your paid keys) · **Cloud 2** (XiaoZhi, free) · **Cloud 3** (Gemini, free with a Google AI Studio key) |
| Character | Name, personality, what it knows, example lines, languages |
| Knowledge | Notes it looks things up in, like your events |
| Look & voice | KORA (she/her), Neon (he/him) or Static (they/them), or your own faces |
| Cloud setup | Keys for Cloud 1, the device code for Cloud 2, the key and voice for Cloud 3 |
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
Cloud 2 sends audio to XiaoZhi's servers in China; Cloud 3 sends audio and text to Google, which uses
free-tier data to improve its products. Keys stay in `spirit/.env`, and conversations
are kept in `spirit/.history.jsonl` for the dashboard; both stay on your laptop and out of git.

## Credits

Kokoro voice model ([kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx)), Whisper via
[faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Ollama](https://ollama.com),
[XiaoZhi](https://github.com/78/xiaozhi-esp32), [ESP Web Tools](https://esphome.github.io/esp-web-tools/),
and fonts by GGBotNet (CC0, see `spirit/fonts/`).
