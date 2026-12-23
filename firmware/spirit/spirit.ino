/*
  Pocket spirit: ears, mouth and face.
  Board: Goouuu ESP32-S3 N16R8 + ST7735 1.8" 128x160 + INMP441 + MAX98357A

  Say "hey KORA" (the spirit's name), or HOLD the BOOT button and talk. Let go to send. Press again to interrupt.
  To change Wi-Fi: press RESET, wait for the start screen, then hold BOOT.

  Arduino IDE: Tools > Board > ESP32S3 Dev Module
               Tools > PSRAM > OPI PSRAM        (needed)
               Tools > Flash Size > 16MB
  Libraries:   Adafruit GFX, Adafruit ST7735 and ST7789, Adafruit NeoPixel
*/
#include <Arduino.h>
#include <SPI.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <WebServer.h>
#include <Preferences.h>
#include <Adafruit_GFX.h>
#include <Adafruit_ST7735.h>
#include <Adafruit_NeoPixel.h>
#include <driver/i2s.h>

// ---------- wiring ----------
#define TFT_SCLK 21
#define TFT_MOSI 47
#define TFT_CS   41
#define TFT_DC   40
#define TFT_RST  45
#define TFT_BL   42
#define SPK_DOUT 7
#define SPK_BCLK 15
#define SPK_LRC  16
#define MIC_WS   4
#define MIC_SCK  5
#define MIC_SD   6
#define LED_PIN  48
#define BUTTON   0      // talk: BOOT on the ESP32 module
#define BUTTON2  -1     // optional second talk button (-1 = none)
#define VOL_UP   38     // volume up on the screen board (-1 = none)
#define VOL_DOWN 39     // volume down on the screen board (-1 = none)

// ---------- settings ----------
#define WAKE_WORD     1        // 1 = listen for "hey <name>", 0 = button only
#define VAD_LOUDER    3.0f     // speech must be this many times louder than the room
#define VAD_MIN       500      // and at least this loud
#define VAD_PAUSE_MS  700      // a pause this long ends what you're saying
#define RATE          16000
#define MAX_SECONDS   15
#define MOUTH_LEVEL   900      // louder than this opens the mouth
#define MIC_SHIFT     14       // smaller = more sensitive microphone
#define DISCOVERY     5198
#define FACE_W        128
#define FACE_H        104
#define FACE_BYTES    (FACE_W * FACE_H * 2)
#define MAX_FACES     48
#define BACK          0x0021   // caption background, nearly black

SPIClass spi(FSPI);
Adafruit_ST7735 tft(&spi, TFT_CS, TFT_DC, TFT_RST);
Adafruit_NeoPixel led(1, LED_PIN, NEO_GRB + NEO_KHZ800);
Preferences prefs;

enum Result { DONE, INTERRUPTED, NO_BRAIN, IGNORED };
struct Face { char name[24]; uint16_t *pixels; };
Face faces[MAX_FACES];
int faceCount = 0;

char ssid[33], pass[65], spiritName[33];
IPAddress serverIP;
uint16_t serverPort = 0;

int16_t *recording = nullptr;
char mood[24] = "neutral";
uint16_t *shownFace = nullptr;
bool interrupted = false;
const float volumes[] = {0.0f, 0.1f, 0.2f, 0.35f, 0.5f, 0.7f, 0.85f, 1.0f};
#define VOL_STEPS 8
int volumeStep = 5;

void light(uint8_t r, uint8_t g, uint8_t b) {
  led.setPixelColor(0, led.Color(r, g, b));
  led.show();
}

// True only if the button stays down for a moment, so a bouncing contact is ignored.
bool down() {
  return digitalRead(BUTTON) == LOW || (BUTTON2 >= 0 && digitalRead(BUTTON2) == LOW);
}

bool pressed() {
  if (!down()) return false;
  delay(15);
  return down();
}

// ---------------------------------------------------------------- screen

// Centres text in the caption area, 20 letters per line, 4 lines.
void caption(const char *text, uint16_t color = ST77XX_WHITE) {
  char lines[4][21];
  int n = 0;
  const char *p = text;
  while (*p && n < 4) {
    while (*p == ' ') p++;
    int len = strlen(p);
    int take = len;
    if (len > 20) {
      take = 20;
      while (take > 0 && p[take] != ' ') take--;
      if (take == 0) take = 20;          // one very long word
    }
    if (take == 0) break;
    memcpy(lines[n], p, take);
    lines[n][take] = 0;
    n++;
    p += take;
  }
  tft.fillRect(0, FACE_H, 128, 160 - FACE_H, BACK);
  tft.setTextSize(1);
  tft.setTextColor(color);
  int y = FACE_H + (160 - FACE_H - n * 12) / 2 + 2;
  for (int i = 0; i < n; i++) {
    tft.setCursor((128 - (int)strlen(lines[i]) * 6) / 2, y + i * 12);
    tft.print(lines[i]);
  }
}

void bigMessage(const char *title, const char *text, uint16_t color) {
  tft.fillRect(0, 0, 128, FACE_H, BACK);
  tft.setTextSize(2);
  tft.setTextColor(color);
  tft.setCursor((128 - (int)strlen(title) * 12) / 2, 44);
  tft.print(title);
  caption(text);
  shownFace = nullptr;
}

uint16_t *findFace(const char *name) {
  for (int i = 0; i < faceCount; i++)
    if (strcmp(faces[i].name, name) == 0) return faces[i].pixels;
  return nullptr;
}

// part is "", "_talk" or "_blink". Falls back to the plain face, then neutral.
void showFace(const char *part = "") {
  char name[40];
  snprintf(name, sizeof(name), "%s%s", mood, part);
  uint16_t *f = findFace(name);
  if (!f) f = findFace(mood);
  if (!f) f = findFace("neutral");
  if (!f || f == shownFace) return;
  tft.drawRGBBitmap(0, 0, f, FACE_W, FACE_H);
  shownFace = f;
}

void setMood(const char *m) {
  snprintf(mood, sizeof(mood), "%s", m);
  showFace();
}

// ---------------------------------------------------------------- sound

void startSound() {
  i2s_config_t c = {};
  c.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX);
  c.sample_rate = RATE;
  c.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
  c.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
  c.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  c.intr_alloc_flags = ESP_INTR_FLAG_LEVEL1;
  c.dma_buf_count = 6;
  c.dma_buf_len = 256;
  c.tx_desc_auto_clear = true;
  i2s_driver_install(I2S_NUM_0, &c, 0, NULL);
  i2s_pin_config_t p = {};
  p.mck_io_num = I2S_PIN_NO_CHANGE;      // otherwise it would take over GPIO 0, the button
  p.bck_io_num = SPK_BCLK;
  p.ws_io_num = SPK_LRC;
  p.data_out_num = SPK_DOUT;
  p.data_in_num = I2S_PIN_NO_CHANGE;
  i2s_set_pin(I2S_NUM_0, &p);

  c.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX);
  c.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
  c.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;
  c.tx_desc_auto_clear = false;
  i2s_driver_install(I2S_NUM_1, &c, 0, NULL);
  p.bck_io_num = MIC_SCK;
  p.ws_io_num = MIC_WS;
  p.data_out_num = I2S_PIN_NO_CHANGE;
  p.data_in_num = MIC_SD;
  i2s_set_pin(I2S_NUM_1, &p);
}

// Reads up to 256 mic samples into out, as 16-bit with the offset removed.
int readMic(int16_t *out) {
  static int32_t raw[256];
  static float level = 0;
  static bool first = true;
  size_t got = 0;
  i2s_read(I2S_NUM_1, raw, sizeof(raw), &got, 100);
  int n = got / 4;
  for (int i = 0; i < n; i++) {
    float s = raw[i] >> MIC_SHIFT;
    if (first) { level = s; first = false; }
    level += (s - level) * 0.002f;
    out[i] = (int16_t)constrain(s - level, -32767.0f, 32767.0f);
  }
  return n;
}

int rms(const int16_t *a, int n) {
  if (n <= 0) return 0;
  int64_t sum = 0;
  for (int i = 0; i < n; i++) sum += (int32_t)a[i] * a[i];
  return (int)sqrtf((float)sum / n);
}

// Records while the button is held. Returns the number of samples.
int record() {
  static int32_t raw[256];
  size_t got;
  light(60, 0, 0);
  setMood("neutral");
  caption("Listening...", ST77XX_RED);
  i2s_zero_dma_buffer(I2S_NUM_1);
  uint32_t began = millis();
  while (millis() - began < 120)         // skip the click of the button
    i2s_read(I2S_NUM_1, raw, sizeof(raw), &got, 50);
  int n = 0;
  int16_t chunk[256];
  while (down() && n < RATE * MAX_SECONDS) {
    int m = readMic(chunk);
    m = min(m, RATE * MAX_SECONDS - n);
    memcpy(recording + n, chunk, m * 2);
    n += m;
  }
  return n;
}

// ---------------------------------------------------------------- network

// Reads exactly len bytes. False if the link drops, times out or is interrupted.
bool readAll(WiFiClient &c, uint8_t *to, size_t len, uint32_t timeout, bool canInterrupt) {
  uint32_t last = millis();
  while (len) {
    if (canInterrupt && pressed()) { interrupted = true; return false; }
    int n = c.available() ? c.read(to, len) : 0;
    if (n > 0) {
      to += n;
      len -= n;
      last = millis();
    } else {
      if (!c.connected() && !c.available()) return false;
      if (millis() - last > timeout) return false;
      delay(1);
    }
  }
  return true;
}

bool skipHeaders(WiFiClient &c, uint32_t timeout) {
  uint8_t b;
  int newlines = 0;
  char status[16] = "";
  int n = 0;
  while (newlines < 2) {
    if (!readAll(c, &b, 1, timeout, true)) return false;
    if (n < 15) { status[n++] = b; status[n] = 0; }
    if (b == '\n') newlines++;
    else if (b != '\r') newlines = 0;
  }
  return strstr(status, " 200") != nullptr;
}

bool readPacket(WiFiClient &c, char &kind, uint32_t &len, uint32_t timeout, bool canInterrupt) {
  uint8_t h[5];
  if (!readAll(c, h, 5, timeout, canInterrupt)) return false;
  kind = h[0];
  len = h[1] | (h[2] << 8) | (h[3] << 16) | ((uint32_t)h[4] << 24);
  return true;
}

// Shouts the spirit's name on the Wi-Fi until its laptop answers.
bool findServer() {
  WiFiUDP udp;
  udp.begin(DISCOVERY);
  char msg[64];
  snprintf(msg, sizeof(msg), "SPIRIT? %s", spiritName);
  for (int attempt = 0; attempt < 8; attempt++) {
    udp.beginPacket(WiFi.broadcastIP(), DISCOVERY);
    udp.write((const uint8_t *)msg, strlen(msg));
    udp.endPacket();
    uint32_t t = millis();
    while (millis() - t < 500) {
      if (udp.parsePacket() > 0) {
        char in[32] = "";
        int n = udp.read(in, sizeof(in) - 1);
        in[n > 0 ? n : 0] = 0;
        int port = 0;
        if (sscanf(in, "SPIRIT! %d", &port) == 1) {
          serverIP = udp.remoteIP();
          serverPort = port;
          udp.stop();
          Serial.printf("Brain found at %s:%d\n", serverIP.toString().c_str(), port);
          return true;
        }
      }
      delay(10);
    }
  }
  udp.stop();
  return false;
}

bool loadFaces() {
  WiFiClient c;
  if (!c.connect(serverIP, serverPort)) return false;
  c.print("GET /faces HTTP/1.0\r\n\r\n");
  if (!skipHeaders(c, 5000)) return false;
  int count = 0;
  char kind;
  uint32_t len;
  while (readPacket(c, kind, len, 5000, false)) {
    if (kind == 'Z') {
      faceCount = count;
      c.stop();
      Serial.printf("%d faces loaded\n", count);
      return count > 0;
    }
    if (kind != 'F' || len != 24 + FACE_BYTES || count >= MAX_FACES) return false;
    Face &f = faces[count];
    if (!f.pixels) f.pixels = (uint16_t *)ps_malloc(FACE_BYTES);
    if (!f.pixels) return false;
    if (!readAll(c, (uint8_t *)f.name, 24, 5000, false)) return false;
    f.name[23] = 0;
    if (!readAll(c, (uint8_t *)f.pixels, FACE_BYTES, 5000, false)) return false;
    count++;
  }
  return false;
}

// ---------------------------------------------------------------- talking

void play(int16_t *mono, int n) {
  static int16_t stereo[1024 * 2];
  static uint32_t lastMouth = 0;
  for (int at = 0; at < n; at += 256) {
    int m = min(256, n - at);
    int64_t sum = 0;
    for (int i = 0; i < m; i++) {
      int16_t s = mono[at + i];
      sum += (int32_t)s * s;
      stereo[i * 2] = stereo[i * 2 + 1] = (int16_t)(s * volumes[volumeStep]);
    }
    if (millis() - lastMouth > 70) {
      showFace(sqrtf((float)sum / m) > MOUTH_LEVEL ? "_talk" : "");
      lastMouth = millis();
    }
    size_t wrote;
    i2s_write(I2S_NUM_0, stereo, m * 4, &wrote, portMAX_DELAY);
  }
}

// heard = true when the board picked this up by itself (no button):
// the laptop then checks for the wake word and may ignore it.
Result converse(int samples, bool heard = false) {
  static uint8_t buf[2049];
  interrupted = false;
  bool answered = false;
  if (!heard) {
    light(40, 25, 0);
    setMood("thinking");
    caption("...");
  } else {
    light(4, 2, 0);
  }
  WiFiClient c;
  if (!c.connect(serverIP, serverPort)) return NO_BRAIN;
  c.printf("POST /talk HTTP/1.0\r\nContent-Length: %d\r\nX-Wake: %d\r\n\r\n", samples * 2, heard ? 1 : 0);
  const uint8_t *p = (const uint8_t *)recording;
  size_t left = samples * 2;
  while (left) {
    size_t n = c.write(p, left > 4096 ? 4096 : left);
    if (n == 0) { c.stop(); return NO_BRAIN; }
    p += n;
    left -= n;
  }
  Result result = NO_BRAIN;
  char kind;
  uint32_t len;
  if (skipHeaders(c, 30000)) {
    while (readPacket(c, kind, len, 90000, true)) {
      if (kind == 'Z') { result = answered || !heard ? DONE : IGNORED; break; }
      if (len > sizeof(buf) - 1) break;
      if (!readAll(c, buf, len, 5000, true)) break;
      buf[len] = 0;
      if (kind == 'M') { answered = true; setMood((char *)buf); }
      else if (kind == 'T') { light(0, 40, 10); caption((char *)buf); }
      else if (kind == 'A') play((int16_t *)buf, len / 2);
    }
  }
  c.stop();
  if (interrupted) result = INTERRUPTED;
  if (result != DONE) i2s_zero_dma_buffer(I2S_NUM_0);
  showFace();
  return result;
}

// ---------------------------------------------------------------- setup page

String escapeHtml(const char *s) {
  String out;
  for (; *s; s++) {
    if (*s == '"') out += "&quot;";
    else if (*s == '<') out += "&lt;";
    else if (*s == '&') out += "&amp;";
    else out += *s;
  }
  return out;
}

void setupPage() {
  static WebServer web(80);
  WiFi.mode(WIFI_AP);
  char ap[32];
  snprintf(ap, sizeof(ap), "Spirit-%04X", (unsigned)(ESP.getEfuseMac() >> 32) & 0xFFFF);
  WiFi.softAP(ap);
  char text[96];
  snprintf(text, sizeof(text), "Join Wi-Fi %s then open 192.168.4.1", ap);
  bigMessage("SETUP", text, ST77XX_CYAN);
  light(0, 0, 50);
  web.on("/", []() {
    String page = "<meta name=viewport content='width=device-width'>"
                  "<style>body{font:18px sans-serif;max-width:22em;margin:2em auto;padding:0 1em}"
                  "input,button{font:inherit;width:100%;padding:.6em;margin:.2em 0 1em;box-sizing:border-box}</style>"
                  "<h2>Set up your spirit</h2><form method=post action=/save>"
                  "Wi-Fi name (2.4 GHz)<input name=s required value=\"";
    page += escapeHtml(ssid);
    page += "\">Wi-Fi password<input name=p type=password>"
            "Spirit name (same as in character.json)<input name=n required value=\"";
    page += escapeHtml(spiritName);
    page += "\"><button>Save</button></form>";
    web.send(200, "text/html", page);
  });
  web.on("/save", HTTP_POST, []() {
    prefs.putString("ssid", web.arg("s"));
    prefs.putString("pass", web.arg("p"));
    prefs.putString("name", web.arg("n"));
    web.send(200, "text/html", "<h2>Saved. Your spirit is restarting.</h2>");
    delay(800);
    ESP.restart();
  });
  web.begin();
  for (;;) {
    web.handleClient();
    delay(2);
  }
}

// ---------------------------------------------------------------- start

void idleCaption() {
  char text[64];
  if (WAKE_WORD) snprintf(text, sizeof(text), "Say hey %s", spiritName);
  else snprintf(text, sizeof(text), "Hold the button and talk to me");
  // drop digits from the name, so KORA97 reads as KORA
  char *d = text;
  for (char *p = text; *p; p++) if (!(WAKE_WORD && *p >= '0' && *p <= '9')) *d++ = *p;
  *d = 0;
  caption(text);
}

// Keeps looking for the laptop. Hold BOOT for 2 seconds to go to the setup page.
void wakeBrain() {
  for (;;) {
    bigMessage("HELLO?", "Looking for my brain on the laptop", ST77XX_YELLOW);
    light(40, 25, 0);
    if (findServer() && loadFaces()) break;
    char text[90];
    snprintf(text, sizeof(text), "Can't find %s. Is server.py running?", spiritName);
    bigMessage("ASLEEP", text, ST77XX_ORANGE);
    uint32_t t = millis();
    while (millis() - t < 3000) {
      uint32_t held = millis();
      while (pressed()) {
        if (millis() - held > 2000) setupPage();
        delay(10);
      }
      delay(10);
    }
  }
  light(0, 0, 0);
  setMood("neutral");
  idleCaption();
}

void setup() {
  Serial.begin(115200);
  pinMode(BUTTON, INPUT_PULLUP);
  if (BUTTON2 >= 0) pinMode(BUTTON2, INPUT_PULLUP);
  if (VOL_UP >= 0) pinMode(VOL_UP, INPUT_PULLUP);
  if (VOL_DOWN >= 0) pinMode(VOL_DOWN, INPUT_PULLUP);
  pinMode(TFT_BL, OUTPUT);
  digitalWrite(TFT_BL, HIGH);
  led.begin();
  light(0, 0, 0);
  spi.begin(TFT_SCLK, -1, TFT_MOSI);
  tft.initR(INITR_BLACKTAB);
  tft.setSPISpeed(27000000);
  tft.setRotation(0);
  tft.setTextWrap(false);
  tft.fillScreen(BACK);

  recording = (int16_t *)ps_malloc(RATE * MAX_SECONDS * 2);
  if (!recording) {
    bigMessage("PSRAM", "Set Tools > PSRAM to OPI PSRAM, then upload again", ST77XX_RED);
    for (;;) delay(1000);
  }
  startSound();

  prefs.begin("spirit", false);
  snprintf(ssid, sizeof(ssid), "%s", prefs.getString("ssid", "").c_str());
  snprintf(pass, sizeof(pass), "%s", prefs.getString("pass", "").c_str());
  snprintf(spiritName, sizeof(spiritName), "%s", prefs.getString("name", "KORA97").c_str());
  volumeStep = constrain(prefs.getInt("vol", 5), 0, VOL_STEPS - 1);

  bigMessage("WAKING", "Hold BOOT now to change Wi-Fi", ST77XX_MAGENTA);
  uint32_t t = millis();
  while (millis() - t < 2000) {
    if (pressed()) setupPage();
    delay(10);
  }
  if (!ssid[0]) setupPage();

  char text[90];
  snprintf(text, sizeof(text), "Joining %s", ssid);
  bigMessage("WI-FI", text, ST77XX_CYAN);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(ssid, pass);
  t = millis();
  while (WiFi.status() != WL_CONNECTED) {
    if (millis() - t > 20000) setupPage();
    delay(100);
  }
  wakeBrain();
}

void loop() {
  static uint32_t nextBlink = 4000, idleSince = 0;

  // volume buttons
  int change = 0;
  if (VOL_UP >= 0 && digitalRead(VOL_UP) == LOW) change = 1;
  else if (VOL_DOWN >= 0 && digitalRead(VOL_DOWN) == LOW) change = -1;
  if (change) {
    delay(20);
    volumeStep = constrain(volumeStep + change, 0, VOL_STEPS - 1);
    prefs.putInt("vol", volumeStep);
    char text[24];
    if (volumeStep == 0) snprintf(text, sizeof(text), "Muted");
    else snprintf(text, sizeof(text), "Volume %d of %d", volumeStep, VOL_STEPS - 1);
    caption(text, ST77XX_CYAN);
    static int16_t beep[1600];
    for (int i = 0; i < 1600; i++) beep[i] = (i / 20 % 2) ? 6000 : -6000;
    play(beep, 1600);
    showFace();
    uint32_t held = millis();
    while ((change > 0 ? VOL_UP : VOL_DOWN) >= 0 &&
           digitalRead(change > 0 ? VOL_UP : VOL_DOWN) == LOW && millis() - held < 400) delay(10);
    idleSince = millis();
    return;                              // holding repeats every 0.4 s
  }

  if (pressed()) {
    int n = record();
    Result r = DONE;
    if (n < RATE / 3) {
      caption("Hold the button while you talk");
    } else {
      delay(60);                         // let the button settle
      r = converse(n);
    }
    light(0, 0, 0);
    if (r == NO_BRAIN) wakeBrain();
    idleSince = millis();
    nextBlink = millis() + 3000;
    return;
  }

  // relax back to the normal face a while after talking
  if (idleSince && millis() - idleSince > 15000) {
    idleSince = 0;
    setMood("neutral");
    idleCaption();
  }
  static uint32_t blinkEnd = 0;
  if (blinkEnd && millis() > blinkEnd) {
    showFace();
    blinkEnd = 0;
  } else if (!blinkEnd && strcmp(mood, "neutral") == 0 && millis() > nextBlink) {
    showFace("_blink");
    blinkEnd = millis() + 130;
    nextBlink = millis() + random(2500, 6000);
  }

  if (!WAKE_WORD) {
    delay(10);
    return;
  }

  // Always listening: catch speech, then let the laptop decide if it was for us.
  static int16_t pre[RATE * 3 / 10];     // the last 0.3 s, so the start of "hey" isn't lost
  static int preAt = 0, loud = 0, quietSamples = 0, n = 0;
  static float room = 300;
  static bool capturing = false;
  int16_t chunk[256];
  int m = readMic(chunk);
  if (m <= 0) return;
  int level = rms(chunk, m);
  int trigger = max((int)(room * VAD_LOUDER), VAD_MIN);
  if (!capturing) {
    for (int i = 0; i < m; i++) { pre[preAt] = chunk[i]; preAt = (preAt + 1) % (RATE * 3 / 10); }
    if (level > trigger) {
      loud++;
    } else {
      loud = 0;
      room += (level - room) * 0.02f;    // learn how loud the room is
    }
    if (loud >= 3) {                     // about 50 ms of sound: start capturing
      capturing = true;
      n = 0;
      for (int i = 0; i < RATE * 3 / 10; i++) recording[n++] = pre[(preAt + i) % (RATE * 3 / 10)];
      quietSamples = 0;
      light(3, 0, 6);
    }
    return;
  }
  m = min(m, RATE * MAX_SECONDS - n);
  memcpy(recording + n, chunk, m * 2);
  n += m;
  quietSamples = level < trigger * 2 / 3 ? quietSamples + m : 0;
  if (quietSamples > RATE * VAD_PAUSE_MS / 1000 || n >= RATE * 8) {
    capturing = false;
    loud = 0;
    light(0, 0, 0);
    if (n - quietSamples > RATE * 35 / 100) {
      Result r = converse(n, true);
      light(0, 0, 0);
      if (r == NO_BRAIN) wakeBrain();
      if (r != IGNORED) {
        idleSince = millis();
        nextBlink = millis() + 3000;
      }
      i2s_zero_dma_buffer(I2S_NUM_1);
    }
  }
}
