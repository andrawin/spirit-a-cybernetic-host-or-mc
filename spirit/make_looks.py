#!/usr/bin/env python3
"""
Draws the pixel-art face sets in looks/<name>/ (every mood, plus a talking version).

Change the colours in LOOKS below and run  python make_looks.py  to make your own.
Faces are drawn on a 64x52 grid and doubled to 128x104, the size of the board's face area.
"""
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
W, H = 64, 52

LOOKS = {
    "neon": {
        "name": "Neon", "pronouns": "he/him",
        "about": "Swept teal hair, a red cyber monocle and glowing wires where a neck should be.",
        "skin": "#a8703f", "skin_dark": "#875628", "hair": "#18c6c0", "hair_dark": "#0b7f80",
        "eyes": "#f4a51c", "wires": ["#ff3b6b", "#18c6c0", "#ffd23f", "#9a5cff"],
        "style": "swept", "extra": "monocle",
        "voice": {"local": "am_puck", "pitch": 1.0, "speed": 1.05, "cloud": "Liam", "gemini": "Puck"},
    },
    "static": {
        "name": "Static", "pronouns": "they/them",
        "about": "A lime asymmetric bob with a shaved side, one antenna and glowing wires.",
        "skin": "#d6a274", "skin_dark": "#b07d50", "hair": "#a6e22e", "hair_dark": "#5f8f12",
        "eyes": "#b45cff", "wires": ["#b45cff", "#a6e22e", "#ff8bd1", "#3fd5ff"],
        "style": "bob", "extra": "antenna",
        "voice": {"local": "af_sky+am_puck", "pitch": 1.0, "speed": 1.05, "cloud": "River", "gemini": "Zephyr"},
    },
}

OUTLINE = (24, 16, 22, 255)
INK = (28, 20, 26, 255)
WHITE = (255, 255, 255, 255)
BLUSH = (255, 120, 150, 200)
TEAR = (90, 190, 255, 255)

# 3x5 pixel letters for the little mood labels
GLYPHS = {
    "l": ["1", "1", "1", "1", "11"], "o": ["000", "111", "101", "101", "111"], "h": ["100", "100", "111", "101", "101"],
    "a": ["000", "111", "011", "101", "111"], "y": ["000", "101", "101", "111", "001", "111"],
    "u": ["000", "101", "101", "101", "111"], "m": ["00000", "11111", "10101", "10101", "10101"],
    "z": ["000", "111", "001", "010", "111"], "Z": ["1111", "0001", "0010", "0100", "1111"],
    "?": ["111", "001", "011", "000", "010"], "!": ["1", "1", "1", "0", "1"], ".": ["0", "0", "0", "0", "1"],
}


def rgba(h, a=255):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (a,)


def text(d, x, y, s, color):
    for ch in s:
        rows = GLYPHS[ch]
        for j, row in enumerate(rows):
            for i, c in enumerate(row):
                if c == "1":
                    d.point((x + i, y + j), color)
        x += len(rows[0]) + 1


def heart(d, x, y, color):
    for i, j in [(1, 0), (3, 0), (0, 1), (1, 1), (2, 1), (3, 1), (4, 1), (1, 2), (2, 2), (3, 2), (2, 3)]:
        d.point((x + i, y + j), color)


def sparkle(d, x, y, color):
    d.point((x, y - 2), color); d.point((x, y + 2), color)
    d.line((x - 1, y, x + 1, y), color); d.line((x, y - 1, x, y + 1), color)
    d.point((x - 2, y), color); d.point((x + 2, y), color)


# ------------------------------------------------------------------ parts

def back_hair(d, L):
    if L["style"] == "bob":
        d.ellipse((15, 4, 48, 37), rgba(L["hair_dark"]))
        d.rectangle((15, 20, 22, 37), rgba(L["hair_dark"]))
        d.rectangle((44, 22, 48, 30), (0, 0, 0, 0))      # shaved right side


def face(d, L):
    skin, dark = rgba(L["skin"]), rgba(L["skin_dark"])
    d.ellipse((17, 19, 21, 26), dark)                    # ears
    d.ellipse((43, 19, 47, 26), dark)
    d.ellipse((19, 9, 45, 36), skin)
    d.line((24, 35, 40, 35), dark)                       # jaw shade


def front_hair(d, L):
    hair, dark = rgba(L["hair"]), rgba(L["hair_dark"])
    if L["style"] == "swept":
        d.pieslice((17, 4, 47, 30), 180, 360, hair)
        d.polygon([(18, 17), (20, 10), (28, 5), (40, 5), (47, 11), (47, 17), (42, 13), (35, 16), (27, 15), (22, 18)], hair)
        d.polygon([(28, 6), (44, 7), (36, 10)], dark)    # streak
        for x, tip in [(20, 17), (25, 16), (30, 15), (35, 15), (40, 16)]:   # spiky fringe
            d.polygon([(x, 13), (x + 6, 13), (x + 2, tip)], hair)
        d.rectangle((17, 15, 19, 21), dark)              # undercut
        d.rectangle((45, 15, 47, 21), dark)
    else:
        d.pieslice((16, 3, 48, 31), 180, 360, hair)
        d.polygon([(16, 17), (18, 8), (30, 3), (44, 6), (48, 14), (46, 15), (38, 13), (30, 19), (24, 22), (19, 28), (16, 30)], hair)
        d.polygon([(22, 8), (32, 5), (27, 11)], dark)
        for y in range(15, 22, 2):                        # shaved side texture
            d.line((44, y, 46, y), dark)


def extra(d, L):
    if L["extra"] == "monocle":
        red = rgba("#ff3b5c")                            # cyber eyepiece on the right temple
        d.line((ER + 3, EY - 3, ER + 3, EY + 3), red)
        d.line((ER + 3, EY - 3, ER + 6, EY - 4), red)
        d.rectangle((ER + 6, EY - 5, ER + 7, EY - 4), red)
        d.point((ER + 7, EY - 5), WHITE)
    else:
        d.line((38, 6, 41, 1), INK)
        d.point((41, 0), rgba(L["wires"][0])); d.point((42, 0), rgba(L["wires"][0]))
        d.point((41, 1), rgba(L["wires"][0]))


def wires(d, L, talking):
    xs = [26, 30, 34, 38]
    for n, x in enumerate(xs):
        c = rgba(L["wires"][n % len(L["wires"])])
        length = 9 + (n * 5) % 7 + (2 if talking and n % 2 else 0)
        sway = 1 if n % 2 else -1
        d.line((x, 36, x + sway, 36 + length // 2), c)
        d.line((x + sway, 36 + length // 2, x, 36 + length), c)
        d.ellipse((x - 1, 36 + length, x + 1, 38 + length), c)
        d.point((x, 37 + length), WHITE)


# ------------------------------------------------------------------ eyes, brows, mouths
EL, ER, EY = 26, 38, 23


def eye(d, x, kind, L, look=0):
    iris = rgba(L["eyes"])
    if kind == "open":
        d.rectangle((x - 2, EY - 2, x + 2, EY + 2), INK)
        d.rectangle((x - 1 + look, EY - 1, x + 1 + look, EY + 2), iris)
        d.point((x - 1 + look, EY - 1), WHITE)
    elif kind == "wide":
        d.rectangle((x - 3, EY - 3, x + 3, EY + 3), WHITE)
        d.rectangle((x - 3, EY - 3, x + 3, EY + 3), outline=INK)
        d.point((x, EY), INK); d.point((x + 1, EY), INK)
    elif kind == "happy":
        d.line((x - 2, EY + 1, x, EY - 1), INK); d.line((x, EY - 1, x + 2, EY + 1), INK)
    elif kind == "closed":
        d.line((x - 2, EY + 1, x + 2, EY + 1), INK)
    elif kind == "sad_closed":
        d.line((x - 2, EY - 1, x, EY + 1), INK); d.line((x, EY + 1, x + 2, EY - 1), INK)
    elif kind == "half":
        d.rectangle((x - 2, EY, x + 2, EY + 2), INK)
        d.rectangle((x - 1, EY + 1, x + 1, EY + 2), iris)
        d.line((x - 3, EY - 1, x + 2, EY - 1), INK)
    elif kind == "heart":
        heart(d, x - 2, EY - 2, rgba("#ff3b6b"))
    elif kind == "small":
        d.rectangle((x - 1, EY - 1, x + 1, EY + 1), INK)


def brows(d, kind):
    if kind == "angry":
        d.line((EL - 3, EY - 6, EL + 2, EY - 4), INK); d.line((ER - 2, EY - 4, ER + 3, EY - 6), INK)
    elif kind == "sad":
        d.line((EL - 3, EY - 4, EL + 2, EY - 6), INK); d.line((ER - 2, EY - 6, ER + 3, EY - 4), INK)
    elif kind == "up":
        d.line((EL - 2, EY - 6, EL + 2, EY - 6), INK); d.line((ER - 2, EY - 8, ER + 2, EY - 7), INK)
    elif kind == "high":
        d.line((EL - 2, EY - 7, EL + 2, EY - 7), INK); d.line((ER - 2, EY - 7, ER + 2, EY - 7), INK)


def mouth(d, kind, talking):
    mx, my = 32, 30
    red, tongue = rgba("#7a1830"), rgba("#ff7a9a")
    if talking and kind in ("line", "smile", "smirk", "frown", "flat", "wavy", "kiss", "small_o"):
        kind = {"frown": "open_sad", "kiss": "o", "small_o": "o"}.get(kind, "open")
    if kind == "line":
        d.line((mx - 2, my, mx + 2, my), INK)
    elif kind == "flat":
        d.line((mx - 1, my, mx + 3, my), INK)
    elif kind == "smile":
        d.line((mx - 3, my - 1, mx - 2, my), INK); d.line((mx - 2, my, mx + 2, my), INK); d.line((mx + 2, my, mx + 3, my - 1), INK)
    elif kind == "smirk":
        d.line((mx - 2, my, mx + 2, my), INK); d.line((mx + 2, my, mx + 3, my - 1), INK)
    elif kind == "frown":
        d.line((mx - 3, my + 1, mx - 2, my), INK); d.line((mx - 2, my, mx + 2, my), INK); d.line((mx + 2, my, mx + 3, my + 1), INK)
    elif kind == "wavy":
        for i, dy in enumerate([0, -1, 0, 1, 0, -1, 0]):
            d.point((mx - 3 + i, my + dy), INK)
    elif kind == "kiss":
        d.point((mx, my - 1), INK); d.point((mx + 1, my), INK); d.point((mx, my + 1), INK)
    elif kind == "small_o":
        d.rectangle((mx - 1, my - 1, mx + 1, my + 1), INK)
    elif kind == "o":
        d.ellipse((mx - 2, my - 2, mx + 2, my + 2), INK); d.point((mx, my), red)
    elif kind == "big_o":
        d.ellipse((mx - 3, my - 2, mx + 3, my + 3), INK); d.ellipse((mx - 2, my - 1, mx + 2, my + 2), red)
    elif kind == "open":
        d.rectangle((mx - 3, my - 1, mx + 3, my + 2), INK); d.rectangle((mx - 2, my, mx + 2, my + 1), red)
    elif kind == "open_sad":
        d.rectangle((mx - 3, my, mx + 3, my + 2), INK); d.line((mx - 2, my + 1, mx + 2, my + 1), red)
    elif kind == "grin":
        d.polygon([(mx - 4, my - 1), (mx + 4, my - 1), (mx + 2, my + 3), (mx - 2, my + 3)], INK)
        d.line((mx - 3, my, mx + 3, my), WHITE); d.rectangle((mx - 1, my + 2, mx + 1, my + 2), red)
    elif kind == "tongue":
        d.line((mx - 3, my, mx + 3, my), INK); d.rectangle((mx, my + 1, mx + 2, my + 3), tongue)
    if talking and kind in ("grin", "big_o", "tongue", "open", "open_sad"):
        d.point((mx, my + 3), INK)


#           eyes L, eyes R, brows, mouth, decoration
MOODS = {
    "neutral":     ("open", "open", None, "line", None),
    "happy":       ("open", "open", "high", "smile", None),
    "laughing":    ("happy", "happy", "high", "grin", "ha"),
    "funny":       ("happy", "happy", None, "grin", "lol"),
    "sad":         ("open", "open", "sad", "frown", "tear"),
    "angry":       ("open", "open", "angry", "frown", "anger"),
    "crying":      ("sad_closed", "sad_closed", "sad", "open_sad", "tears"),
    "loving":      ("heart", "heart", None, "smile", "hearts"),
    "embarrassed": ("open", "open", "sad", "wavy", "sweat"),
    "surprised":   ("wide", "wide", "high", "o", "!"),
    "shocked":     ("wide", "wide", "up", "big_o", "!!"),
    "thinking":    ("open", "open", "up", "flat", "..."),
    "winking":     ("open", "happy", None, "smile", "sparkle"),
    "cool":        ("shades", "shades", None, "smirk", "sparkle"),
    "relaxed":     ("closed", "closed", None, "smile", None),
    "delicious":   ("happy", "happy", None, "tongue", "yum"),
    "kissy":       ("closed", "closed", None, "kiss", "heart"),
    "confident":   ("half", "half", None, "smirk", "sparkle"),
    "sleepy":      ("closed", "closed", "sad", "small_o", "zz"),
    "silly":       ("wide", "happy", None, "tongue", "~"),
    "confused":    ("open", "small", "up", "wavy", "?"),
}


def decorate(d, kind, L):
    gold, cyan = rgba("#ffd23f"), rgba("#8ee6ff")
    if kind == "ha":
        text(d, 47, 3, "ha", gold)
    elif kind == "lol":
        text(d, 46, 3, "lol", gold)
    elif kind == "yum":
        text(d, 44, 3, "yum", gold)
    elif kind == "zz":
        text(d, 47, 2, "Z", cyan); text(d, 53, 0, "z", cyan)
    elif kind in ("!", "!!", "?"):
        text(d, 49, 2, kind, gold)
    elif kind == "...":
        for i in range(3):
            d.rectangle((46 + i * 4, 4, 47 + i * 4, 5), cyan)
    elif kind == "anger":
        red = rgba("#ff3b3b")
        for a, b in [((48, 3), (50, 5)), ((54, 3), (52, 5)), ((48, 9), (50, 7)), ((54, 9), (52, 7))]:
            d.line((*a, *b), red)
    elif kind in ("hearts", "heart"):
        heart(d, 47, 3, rgba("#ff3b6b"))
        if kind == "hearts":
            heart(d, 12, 7, rgba("#ff8bd1"))
    elif kind == "sparkle":
        sparkle(d, 50, 6, gold)
    elif kind == "sweat":
        d.polygon([(47, 8), (45, 12), (47, 13), (49, 12)], TEAR)
    elif kind == "~":
        for i, dy in enumerate([1, 0, 0, 1, 2, 2, 1]):
            d.point((47 + i, 5 + dy), gold)
    elif kind == "tear":
        d.rectangle((ER + 1, EY + 3, ER + 2, EY + 5), TEAR)
    elif kind == "tears":
        for x in (EL - 1, ER + 1):
            d.line((x, EY + 2, x, EY + 9), TEAR)


def draw(L, mood, talking=False, blink=False):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    back_hair(d, L)
    face(d, L)
    front_hair(d, L)
    el, er, br, mo, deco = MOODS[mood]
    if blink:
        el = er = "closed"
    if el == "shades":
        d.rectangle((21, EY - 3, 43, EY + 2), INK)
        d.line((23, EY - 2, 29, EY - 2), rgba("#6a6a7a")); d.line((35, EY - 2, 41, EY - 2), rgba("#6a6a7a"))
    else:
        eye(d, EL, el, L, look=1 if mood == "thinking" else 0)
        eye(d, ER, er, L, look=1 if mood == "thinking" else 0)
    brows(d, br)
    if mood in ("embarrassed", "loving", "kissy", "happy", "laughing"):
        d.line((21, 27, 23, 27), BLUSH); d.line((41, 27, 43, 27), BLUSH)
    mouth(d, mo, talking)
    if L["extra"] == "antenna" or el != "shades":
        extra(d, L)
    wires(d, L, talking)
    decorate(d, deco, L)
    return outline(img)


def outline(img):
    a = np.asarray(img).copy()
    solid = a[..., 3] > 0
    grow = np.zeros_like(solid)
    for dy, dx in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
        grow |= np.roll(np.roll(solid, dy, 0), dx, 1)
    edge = grow & ~solid
    a[edge] = OUTLINE
    return Image.fromarray(a).resize((W * 2, H * 2), Image.NEAREST)


def make(name, L):
    out = HERE / "looks" / name
    out.mkdir(parents=True, exist_ok=True)
    for mood in MOODS:
        draw(L, mood).save(out / f"{mood}.png")
        draw(L, mood, talking=True).save(out / f"{mood}_talk.png")
    draw(L, "neutral", blink=True).save(out / "neutral_blink.png")
    info = {k: L[k] for k in ("name", "pronouns", "about", "voice")}
    (out / "look.json").write_text(json.dumps(info, indent=2) + "\n")
    print(f"looks/{name}: {len(MOODS) * 2 + 1} faces")


if __name__ == "__main__":
    for name, L in LOOKS.items():
        make(name, L)
