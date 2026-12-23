"""
XiaoZhi link: lets the laptop talk to the free xiaozhi.me cloud as if it were a
XiaoZhi device. The board keeps the spirit firmware; it never knows the difference.

The first run asks you to add a 6-digit code in your xiaozhi.me console
(the same way you add a new XiaoZhi board). After that it just connects.

This uses XiaoZhi's device protocol, which is public but not an official API,
so it can change. Your voice is sent to XiaoZhi's servers.
"""
import fractions, hashlib, hmac, json, os, random, secrets, time, uuid
import urllib.error, urllib.request
from pathlib import Path

import numpy as np

# point XIAOZHI_OTA at your own xiaozhi-esp32-server to self-host instead
OTA_URL = os.environ.get("XIAOZHI_OTA") or "https://api.tenclass.net/xiaozhi/ota/"
BOARD = "bread-compact-wifi"
APP = "pocket-spirit"
VERSION = "1.0.0"
RATE = 16000
FRAME = 960                      # 60 ms at 16 kHz


class XiaoZhi:
    def __init__(self, folder, log=print, ota=None):
        self.ota = (ota or OTA_URL).rstrip("/") + "/"
        self.file = Path(folder) / ".xiaozhi.json"
        self.log = log
        self.me = self.load_identity()
        self.ws = None
        self.session = ""
        self.ws_url = self.token = None
        self.code = None                         # set while waiting to be added in the console
        self.stop = False                        # set to give up waiting for the code

    # ------------------------------------------------------------ identity

    def load_identity(self):
        if self.file.exists():
            return json.loads(self.file.read_text())
        mac = "02:" + ":".join(f"{random.randrange(256):02x}" for _ in range(5))   # a made-up, private MAC
        me = {"mac": mac, "client_id": str(uuid.uuid4()),
              "serial": "SN-" + secrets.token_hex(4).upper() + "-" + mac.replace(":", ""),
              "hmac_key": secrets.token_hex(32)}
        self.me = me
        self.save()
        return me

    def save(self):
        self.file.write_text(json.dumps(self.me, indent=2))
        try:
            self.file.chmod(0o600)
        except OSError:
            pass

    def headers(self):
        return {"Device-Id": self.me["mac"], "Client-Id": self.me["client_id"],
                "User-Agent": f"{BOARD}/{APP}-{VERSION}", "Accept-Language": "en-US",
                "Activation-Version": "2", "Serial-Number": self.me["serial"],
                "Content-Type": "application/json"}

    def post(self, url, body):
        req = urllib.request.Request(url, json.dumps(body).encode(), self.headers(), method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()

    # ------------------------------------------------------------ activation

    def check_in(self):
        """Ask XiaoZhi where to connect. Returns True when this laptop is a known device."""
        _, raw = self.post(self.ota, {
            "version": 2, "language": "en-US", "mac_address": self.me["mac"], "uuid": self.me["client_id"],
            "application": {"name": APP, "version": VERSION, "elf_sha256": self.me["hmac_key"]},
            "board": {"type": BOARD, "name": APP, "mac": self.me["mac"]},
            "protocol": {"features": {"mcp": False}}})
        data = json.loads(raw)
        ws = data.get("websocket") or {}
        self.ws_url, self.token = ws.get("url"), ws.get("token") or ""
        act = data.get("activation")
        if act:
            self.code, self.challenge = act.get("code"), act.get("challenge")
            return False
        self.code = None
        if not self.me.get("added"):
            self.me["added"] = True
            self.save()
        return True

    def wait_for_console(self, minutes=10):
        """Show the code until it has been added in the xiaozhi.me console."""
        sig = hmac.new(self.me["hmac_key"].encode(), self.challenge.encode(), hashlib.sha256).hexdigest()
        body = {"Payload": {"algorithm": "hmac-sha256", "serial_number": self.me["serial"],
                            "challenge": self.challenge, "hmac": sig}}
        self.log(f"\n  ┌──────────────────────────────────────────────┐"
                 f"\n  │  Add this laptop in your xiaozhi.me console:  │"
                 f"\n  │  Console → Add device → code  {self.code}          │"
                 f"\n  └──────────────────────────────────────────────┘\n")
        end = time.time() + minutes * 60
        self.stop = False
        while time.time() < end:
            if self.stop:
                raise RuntimeError("Stopped waiting for the XiaoZhi code.")
            try:
                status, _ = self.post(self.ota + "activate", body)
                if status == 200:
                    self.log("  Added! Connecting to XiaoZhi...")
                    return self.check_in()
            except urllib.error.HTTPError as e:
                if e.code != 202:
                    self.log(f"  (XiaoZhi said {e.code}, still waiting)")
            except OSError as e:
                self.log(f"  (no answer from XiaoZhi: {e}, still waiting)")
            time.sleep(3)
        return False

    def start(self):
        if not self.check_in():
            if not self.wait_for_console():
                raise RuntimeError("The code was not added in time. Restart to get a new one.")
        self.log("  XiaoZhi ready. Pick this device's agent and role in the xiaozhi.me console.")

    # ------------------------------------------------------------ the conversation

    def connect(self):
        from websockets.sync.client import connect
        if self.ws:
            return
        if not self.ws_url:
            self.check_in()
        hdr = {"Protocol-Version": "1", "Device-Id": self.me["mac"], "Client-Id": self.me["client_id"]}
        if self.token:
            hdr["Authorization"] = self.token if " " in self.token else f"Bearer {self.token}"
        self.ws = connect(self.ws_url, additional_headers=hdr, open_timeout=10, max_size=None)
        self.ws.send(json.dumps({"type": "hello", "version": 1, "transport": "websocket",
                                 "features": {"mcp": False},
                                 "audio_params": {"format": "opus", "sample_rate": RATE,
                                                  "channels": 1, "frame_duration": 60}}))
        end = time.time() + 10
        while time.time() < end:
            msg = self.ws.recv(timeout=max(0.1, end - time.time()))
            if isinstance(msg, str):
                data = json.loads(msg)
                if data.get("type") == "hello":
                    self.session = data.get("session_id", "")
                    return
        self.close()
        raise RuntimeError("XiaoZhi didn't say hello")

    def close(self):
        if self.ws:
            try:
                self.ws.close()
            except Exception:
                pass
        self.ws = None

    def send(self, **msg):
        self.ws.send(json.dumps({"session_id": self.session, **msg}))

    def converse(self, pcm=None, text=None, accept=None):
        """
        Send speech (16 kHz int16 bytes) or typed text. Yields events:
          ("heard", text) ("mood", emotion) ("say", sentence) ("audio", int16 array at 16 kHz)
        accept(heard) may return False to drop the turn (e.g. no wake word).
        """
        for attempt in (1, 2):
            try:
                self.connect()
                if text is not None:
                    self.send(type="listen", state="start", mode="manual")
                    self.send(type="listen", state="detect", text=text)
                else:
                    self.send(type="listen", state="start", mode="manual")
                    for packet in encode(pcm):
                        self.ws.send(packet)
                    self.send(type="listen", state="stop")
                break
            except Exception as e:
                self.close()
                if attempt == 2:
                    raise RuntimeError(f"can't reach XiaoZhi: {e}")
        dec = Decoder()
        started = False
        while True:
            try:
                msg = self.ws.recv(timeout=8 if started else 20)
            except TimeoutError:
                self.close()
                if not started:
                    raise RuntimeError("XiaoZhi went quiet")
                return
            except Exception:
                self.close()
                return
            if isinstance(msg, bytes):
                started = True
                audio = dec.decode(msg)
                if len(audio):
                    yield "audio", audio
                continue
            data = json.loads(msg)
            kind = data.get("type")
            if kind == "stt":
                heard = data.get("text", "")
                yield "heard", heard
                if accept and not accept(heard):
                    self.send(type="abort")
                    self.close()                 # drop whatever she was about to say
                    return
            elif kind == "llm" and data.get("emotion"):
                yield "mood", data["emotion"]
            elif kind == "tts":
                state = data.get("state")
                if state == "start":
                    started = True
                elif state == "sentence_start" and data.get("text"):
                    yield "say", data["text"]
                elif state == "stop":
                    return
            elif kind == "alert":
                yield "say", data.get("message", "")
                return


def encode(pcm):
    import av
    enc = av.CodecContext.create("libopus", "w")
    enc.sample_rate, enc.layout, enc.format = RATE, "mono", "s16"
    enc.time_base = fractions.Fraction(1, RATE)
    enc.bit_rate = 24000
    enc.options = {"frame_duration": "60", "application": "voip"}
    enc.open()
    audio = np.frombuffer(pcm, "<i2")
    audio = np.pad(audio, (0, -len(audio) % FRAME))
    for i in range(0, len(audio), FRAME):
        f = av.AudioFrame.from_ndarray(audio[i:i + FRAME][None, :], format="s16", layout="mono")
        f.sample_rate, f.pts = RATE, i
        for p in enc.encode(f):
            yield bytes(p)
    for p in enc.encode(None):
        yield bytes(p)


class Decoder:
    def __init__(self):
        import av
        self.av = av
        self.dec = av.CodecContext.create("libopus", "r")
        self.dec.layout = "mono"
        self.res = av.AudioResampler(format="s16", layout="mono", rate=RATE)

    def decode(self, data):
        out = []
        try:
            for fr in self.dec.decode(self.av.Packet(data)):
                for r in self.res.resample(fr):
                    out.append(r.to_ndarray().reshape(-1))
        except Exception:
            pass
        return np.concatenate(out).astype("<i2") if out else np.zeros(0, "<i2")
