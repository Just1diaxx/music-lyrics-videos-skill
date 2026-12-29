"""Scrolling lyrics that fill with light as they are sung, next to the cover, over a moving blurred cover. Style of Spicy Lyrics.

SPDX-License-Identifier: AGPL-3.0-only
Copyright (C) 2026 Just1diaxx
Modified from Spicy Lyrics (rewritten in Python), 2026.
A Python rewrite of the "Spring" look of Spicy Lyrics by Spikerko (https://github.com/Spikerko/spicy-lyrics, AGPL-3.0): the curves,
springs, sizes and opacities are theirs. The background follows Kawarp (https://github.com/better-lyrics/kawarp, MIT). The spring
is a port of https://github.com/Fraktality/spr, copyright Fractality, MIT.
Licence texts: licenses/.
"""
import json
import math
import re
import unicodedata
import xml.etree.ElementTree as ET
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from kerning import Kerning
from lyrics import attr, clock, local

try:
    import cv2
except ImportError:
    cv2 = None

W, H = 1920, 1080
VARIANTS = ["spring"]
IMAGE = ["spring"]
THREADS = 6                # frames drawn at the same time
UNTOUCHED = True           # doubled voices and *** stay as the file has them
BACKING = "all"            # background vocals have their own, dimmer row
OPTIONS = {
    "font": "",            # another .ttf/.otf/.woff2
    "size": 56,            # lyrics size in px at 1080p
    "title": "",           # shown under the cover; empty = the audio file's tags, "-" = nothing
    "artist": "",
    "thanks": "thanks to spicy lyrics for the theme :) !",   # bottom left corner; "-" = nothing
    "flow": 1.0,           # speed of the background
    "brightness": 0.65,    # of the background
}
HERE = Path(__file__).resolve().parents[2]
FONTS = [HERE / "assets/inter/Inter-Bold.ttf", "C:/Windows/Fonts/segoeuib.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
FALLBACK = ["C:/Windows/Fonts/YuGothB.ttc", "C:/Windows/Fonts/malgunbd.ttf", "C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/LeelaUIb.ttf",
            "C:/Windows/Fonts/Nirmala.ttc", "C:/Windows/Fonts/NirmalaB.ttf", "C:/Windows/Fonts/segoeuib.ttf",
            "/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/AppleSDGothicNeo.ttc",
            "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]

# layout of the full screen view at 1920x1080
COVER, COVER_X, COVER_Y = 640, 160, 126
LEFT, WIDTH = 912, 952     # the lyrics column
SPLIT = 856                # left of it only the cover, right of it only lyrics
ROW = 1.1818               # row height, in font sizes
GAP, NEAR = 0.6, 1.9         # between lines, in font sizes ("Increased Line Spacing", on by default), and above a background vocal, px
INTER = 0.965              # Inter is drawn this much smaller: then its capitals and small letters are as tall as in the original font
SS = 2                     # glyphs are drawn twice as large
STEP = 1 / 60              # the animation is computed at this step
PAUSE = 3.0                # a gap this long gets the three dots
SETTLE = 2.5               # seconds after which a sung line stands still


# ---------- motion ----------
def curve(*points):
    """Natural cubic spline through (time, value) points, as a function of 0..1."""
    x, y = (np.array(v, float) for v in zip(*points))
    n, h = len(x), np.diff(x)
    a, b = np.eye(n), np.zeros(n)
    for i in range(1, n - 1):
        a[i, i - 1:i + 2] = h[i - 1], 2 * (h[i - 1] + h[i]), h[i]
        b[i] = 6 * ((y[i + 1] - y[i]) / h[i] - (y[i] - y[i - 1]) / h[i - 1])
    m = np.linalg.solve(a, b)
    t = np.linspace(0, 1, 1001)
    i = np.clip(np.searchsorted(x, t, "right") - 1, 0, n - 2)
    u, v = t - x[i], x[i + 1] - t
    table = ((m[i] * v ** 3 + m[i + 1] * u ** 3) / (6 * h[i]) + (y[i] / h[i] - m[i] * h[i] / 6) * v
             + (y[i + 1] / h[i] - m[i + 1] * h[i] / 6) * u).tolist()
    return lambda p: table[int(min(1.0, max(0.0, p)) * 1000 + 0.5)]


GLOW = curve((0, 0), (0.15, 1), (0.6, 1), (1, 0))
WORD = {"scale": (curve((0, 0.95), (0.7, 1.04), (1, 1)), 0.88, 0.64),   # goal, spring frequency, damping
        "y": (curve((0, 0.01), (0.9, -1 / 60), (1, 0)), 1.45, 0.52),
        "glow": (GLOW, 1.18, 0.56)}
LETTER = {"scale": (curve((0, 0.95), (0.7, 1.175), (1, 1)), 0.88, 0.8),
          "y": (curve((0, 0.01), (0.9, -1 / 56), (1, 0)), 1.45, 0.75),
          "glow": (GLOW, 1.18, 0.56)}
DOT = {"scale": (curve((0, 0.75), (0.7, 1.05), (1, 1)), 0.7, 0.6),
       "y": (curve((0, 0), (0.9, -0.12), (1, 0)), 1.25, 0.4),
       "glow": (curve((0, 0), (0.6, 1), (1, 1)), 1.0, 0.5),
       "opacity": (curve((0, 0.35), (0.6, 1), (1, 1)), 1.0, 0.5)}


def spring(goals, start, frequency, damping, dt=STEP):
    """Position of a spring at every step while its goal moves."""
    f = frequency * 2 * math.pi
    if damping == 1:
        q = math.exp(-f * dt)
        a, b, c, d = q * (1 + dt * f), dt * q, -dt * q * f * f, q * (1 - dt * f)
    else:
        k = math.sqrt(1 - damping ** 2)
        q, i, z = math.exp(-damping * f * dt), math.cos(dt * f * k), math.sin(dt * f * k) / k
        a, b, c, d = (i + z * damping) * q, z / f * q, -z * f * q, (i - z * damping) * q
    p, v, out = start, 0.0, []
    for g in goals:
        o = p - g
        p, v = o * a + v * b + g, o * c + v * d
        out.append(p)
    return out


def tracks(kind, start, end, glow_end=None):
    """{name: values from `start` on}, until everything has come to rest."""
    out = {}
    for name, (goal, frequency, damping) in kind.items():
        stop = glow_end if name == "glow" and glow_end else end
        steps = int((stop - start + 4) / STEP)
        goals = [min(1.0, goal(n * STEP / max(stop - start, 1e-3))) if glow_end and name == "glow" else
                 goal(n * STEP / max(stop - start, 1e-3)) for n in range(steps)]
        out[name] = spring(goals, goal(0), frequency, damping)
    return out


def at(values, start, t, before):
    if t <= start:
        return before
    n = (t - start) / STEP
    i = int(n)
    if i + 1 >= len(values):
        return values[-1]
    return values[i] + (values[i + 1] - values[i]) * (n - i)


def bezier(x1, y1, x2, y2):
    s = np.linspace(0, 1, 400)
    xs, ys = (3 * a * s * (1 - s) ** 2 + 3 * b * s * s * (1 - s) + s ** 3 for a, b in ((x1, x2), (y1, y2)))
    return lambda p: float(np.interp(p, xs, ys))


FADE = bezier(0.61, 1, 0.88, 1)
EASE = bezier(0.25, 0.1, 0.25, 1)
LEAVE = lambda p: float(np.interp(p, [0, .094, .18, .433, .514, .559, .6, .639, .676, .723, .767, .85, .927, 1],
                                  [0, -.006, -.029, -.157, -.185, -.189, -.182, -.163, -.133, -.074, .006, .238, .566, 1]))


def characters(text):
    """Letters, with combining marks kept on theirs."""
    out = []
    for c in text:
        if out and (unicodedata.combining(c) or c in "\u200d\ufe0f" or unicodedata.combining(out[-1][-1]) == 9 or out[-1][-1] == "\u200d"):
            out[-1] += c
        else:
            out.append(c)
    return out


# ---------- letters ----------
@lru_cache(None)
def widths(name):
    """Room each letter takes, in thousandths of the size: Inter is set as widely as the font of the original."""
    path = HERE / "assets/inter/widths.json"
    return json.loads(path.read_text(encoding="utf-8")).get(name, {}) if path.exists() else {}


kerning = lru_cache(None)(Kerning)


def spell(text, font, kern=False):
    """[(letter, x)] and the width. With kern, pairs such as "Yu" move closer, as in a browser."""
    out, x, table, before = [], 0.0, widths(Path(font.path).name), None
    for c in characters(text):
        if kern and before:
            x += kerning(font.path).between(before, c) * font.size
        before = c
        own = font.getlength(c)
        room = table[c] / 1000 * font.size / INTER if c in table else own
        out.append((c, x + (room - own) / 2))
        x += room
    return out, x


def write(draw, x, y, text, font, kern=False):
    letters, wide = spell(text, font, kern)
    for c, dx in letters:
        draw.text((x + dx, y), c, font=font, fill=255, anchor="ls")
    return x + wide


# ---------- the ttml, read as Spicy Lyrics reads it ----------
def read(path):
    """{"lines", "begin", "writers"} of a word-timed ttml, or None. Nothing is corrected, hidden, merged or put in another order."""
    root = ET.parse(path).getroot()
    body = next((n for n in root if local(n.tag) == "body"), None)
    if body is None:
        return None
    spans = lambda node: [n for n in node if local(n.tag) == "span"]
    words_in = lambda node: "".join([node.text or "", *(n.tail or "" for n in node)])
    seconds = lambda node, name: clock(attr(node, name)) if attr(node, name) else None
    if attr(root, "timing") not in (None, "Word") or not any(attr(s, "begin") and not attr(s, "role") for p in body.iter() for s in spans(p)):
        return None

    def syllables(node, bare):
        out, inside = [], spans(node)
        for n, span in enumerate(inside):
            text = re.sub("[\u200b\u200e\u200f\u2060\ufeff]", "", words_in(span))
            clean = (re.sub("[()]", "", text) if bare else text).strip()   # only background vocals lose their parentheses
            if attr(span, "role") or not clean:
                continue
            after = inside[n + 1] if n + 1 < len(inside) else None
            joins = (after is not None and not attr(after, "role") and not span.tail and not text.strip().endswith(",")
                     and not re.search(r"\s$", text) and not re.match(r"\s", words_in(after)))
            start, end = seconds(span, "begin"), seconds(span, "end")
            out.append({"text": clean, "start": start, "end": None if None not in (start, end) and end < start else end, "joins": joins})
        return out

    def fill(parts, start, end):
        """Every syllable gets a start and an end."""
        last = start
        for n, p in enumerate(parts):
            following = next((q["start"] for q in parts[n + 1:] if q["start"] is not None), end)
            if p["start"] is None and p["end"] is None:        # untimed ones share the gap
                left = next((k for k, q in enumerate(parts[n:]) if q["start"] is not None or q["end"] is not None), len(parts) - n)
                p["start"], p["end"] = last, last + (max(following, last) - last) / left
            p["start"] = last if p["start"] is None else p["start"]
            p["end"] = max(following if p["end"] is None else p["end"], p["start"])
            last = p["end"]

    def line(parts, start, end, row, right, backing):
        words, open_word = [], False
        for p in parts:
            piece = {k: p[k] for k in ("text", "start", "end")}
            if open_word:
                words[-1].setdefault("parts", [dict(words[-1])]).append(piece)
                words[-1].update(text=words[-1]["text"] + piece["text"], end=piece["end"])
            else:
                words.append(piece)
            open_word = p["joins"]
        return {"text": " ".join(w["text"] for w in words), "start": start, "end": end, "backing": backing, "words": words, "row": row,
                "right": right}

    lines, row = [], 0
    divs = [n for n in body if local(n.tag) == "div"] or [body]
    known = {attr(n, "id") for n in root.iter() if local(n.tag) == "agent"}
    for div in divs:
        if attr(div, "songPart") == "Instrumental":
            continue
        for p in (n for n in div if local(n.tag) == "p"):
            who = attr(p, "agent") or attr(div, "agent") or attr(body, "agent")
            right = who in known and who in ("v2", "v2000")
            main, begin, end = syllables(p, False), seconds(p, "begin"), seconds(p, "end")
            if not main and words_in(p).strip():               # a line without word times in a word-timed file
                main = [{"text": words_in(p).strip(), "start": begin, "end": end, "joins": False}]
            begin = min([t for t in (begin, *(s["start"] for s in main)) if t is not None], default=None)
            end = max([t for t in (end, *(s["end"] for s in main)) if t is not None], default=begin)
            if begin is not None:
                fill(main, begin, end)
            group = []
            for span in spans(p):
                parts = syllables(span, True) if attr(span, "role") == "x-bg" else []
                if not parts:
                    continue
                timed = [s for s in spans(span) if not attr(s, "role")]
                a = next((t for t in (seconds(timed[0], "begin"), seconds(span, "begin"), parts[0]["start"], begin) if t is not None), 0.0)
                b = next((t for t in (seconds(timed[-1], "end"), seconds(span, "end"), parts[-1]["end"]) if t is not None), a)
                fill(parts, a, max(a, b))
                group.append(line(parts, a, max(a, b), row, right, True))
            if (main and begin is not None) or group:
                start = min([g["start"] for g in group] + ([begin] if begin is not None else []))
                stop = max([g["end"] for g in group] + ([end] if end is not None else []))
                lines += [line(main if begin is not None else [], start, stop, row, right, False), *group]
                row += 1
    if not lines:
        return None
    writers = [n.text.strip() for n in root.iter() if local(n.tag) == "songwriter" and (n.text or "").strip()]
    first = seconds(divs[0], "begin") if divs[0] is not body else None
    return {"lines": lines, "exact": True, "begin": lines[0]["start"] if first is None else first, "writers": writers}


# ---------- background ----------
def simplex(x, y):
    """2D simplex noise, as in the Kawarp shader."""
    s = (x + y) * 0.366025403784439
    ix, iy = np.floor(x + s), np.floor(y + s)
    u = (ix + iy) * 0.211324865405187
    x0, y0 = x - ix + u, y - iy + u
    right = x0 > y0
    corners = [(0, 0, x0, y0), (right, ~right, x0 + 0.211324865405187 - right, y0 + 0.211324865405187 - ~right),
               (1, 1, x0 - 0.577350269189626, y0 - 0.577350269189626)]
    permute = lambda v: (v * 34 + 1) * v % 289
    total = 0
    for dx, dy, px, py in corners:
        p = permute(permute(iy % 289 + dy) + ix % 289 + dx)
        m = np.maximum(0.5 - px * px - py * py, 0) ** 4
        g = 2 * np.mod(p * 0.024390243902439, 1) - 1
        h = np.abs(g) - 0.5
        a = g - np.floor(g + 0.5)
        total = total + m * (1.79284291400159 - 0.85373472095314 * (a * a + h * h)) * (a * px + h * py)
    return 130 * total


class Background:
    SMALL = (320, 180)     # it is only soft shapes: computed small, then enlarged

    def __init__(self, cover, flow, brightness):
        self.flow, self.brightness = flow, brightness
        a = np.asarray(cover.resize((128, 128), Image.LANCZOS), np.float32) / 255
        for i in range(7):   # Kawase blur, 7 passes as on the full page
            p = np.pad(a, ((i + 1, i + 1), (i + 1, i + 1), (0, 0)), "edge")
            cut = lambda dy, dx: p[i + 1 + dy:i + 129 + dy, i + 1 + dx:i + 129 + dx]
            a = sum(cut(sy * m, sx * n) for sy in (-1, 1) for sx in (-1, 1) for m in (i, i + 1) for n in (i, i + 1)) / 16
        self.album = a.astype(np.float32)
        w, h = self.SMALL
        self.u, self.v = np.meshgrid((np.arange(w, dtype=np.float32) + 0.5) / w, (np.arange(h, dtype=np.float32) + 0.5) / h)
        self.coarse = np.meshgrid((np.arange(80, dtype=np.float32) + 0.5) / 80, (np.arange(45, dtype=np.float32) + 0.5) / 45)
        d2 = (self.u - 0.5) ** 2 + (self.v - 0.5) ** 2
        s = np.clip(np.sqrt(d2) / 0.7, 0, 1)
        self.center = 1 - s * s * (3 - 2 * s)
        self.vignette = (1 - d2 * 0.3)[..., None]
        rng = np.random.default_rng(1)
        self.grain = [((rng.random((H, W, 1), np.float32) - 0.5) * 2.2).repeat(3, 2) for _ in range(4)]

    @staticmethod
    def saturate(a, k, weights):
        gray = (a @ np.array(weights, np.float32))[..., None]
        return np.clip(gray + (a - gray) * k, 0, 1)

    def draw(self, t):
        s, (u, v) = t * self.flow * 0.05, self.coarse          # the noise is far wider than this grid
        n1 = simplex(u * 0.35 + s, v * 0.35 + s * 0.7)
        n2 = simplex(u * 0.35 - s * 0.8 + 50, v * 0.35 + s * 0.5 + 50)
        n3 = simplex(u * 0.9 + s * 1.2 + 100, v * 0.9 - s)
        n4 = simplex(u * 0.9 - s, v * 0.9 + s * 1.1 + 100)
        push = [cv2.resize(n.astype(np.float32), self.SMALL, interpolation=cv2.INTER_CUBIC) * self.center
                for n in (n1 * 0.65 + n3 * 0.35, n2 * 0.65 + n4 * 0.35)]
        x = np.clip(self.u + push[0], 0, 1) * 128 - 0.5
        y = np.clip(self.v + push[1], 0, 1) * 128 - 0.5
        a = cv2.remap(self.album, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        a = self.saturate(a * self.vignette, 1.5, (0.299, 0.587, 0.114))
        a = self.saturate(a, 2.5, (0.213, 0.715, 0.072)) * (self.brightness * 255)
        big = cv2.resize(a.astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
        return cv2.add(big, self.grain[int(t * 30) % 4])


# ---------- theme ----------
class Theme:
    def __init__(self, timing, variant, case, image, options):
        self.o = {**OPTIONS, **options}
        if cv2 is None:
            raise ValueError("spicy needs OpenCV: pip install opencv-python")
        if not image:
            raise ValueError("spicy needs --image: it is the cover and the background")
        self.exact, self.begin, self.writers = (timing.get(k) for k in ("exact", "begin", "writers"))
        self.duration, self.size, self.notes, self.lost = timing["duration"], self.o["size"], [], set()
        path = self.o["font"] or next((f for f in FONTS if Path(f).exists()), None)
        if not path or not Path(path).exists():
            raise ValueError("spicy needs a bold font: --set font=PATH")
        self.fit = INTER if Path(path).name.startswith("Inter") else 1.0
        self.fonts = [ImageFont.truetype(str(path), self.size * SS * self.fit)]
        for other in FALLBACK:
            try:
                self.fonts.append(ImageFont.truetype(other, self.size * SS))
            except OSError:
                pass
        if not self.o["font"] and Path(path) != FONTS[0]:
            self.notes.append(f"TELL Inter is missing from assets/inter/: drawn with {self.fonts[0].getname()[0]}")
        self.thin = ImageFont.truetype(str(self.weight("SemiBold")), self.size * SS * self.fit)   # for background vocals
        up, down = self.fonts[0].getmetrics()
        self.rise = (up - down) / 2 / SS / self.size          # baseline below the middle of the row, in font sizes
        self.space = 0.32 * spell("0", self.fonts[0])[1] / SS / self.size

        cover = ImageOps.exif_transpose(Image.open(image)).convert("RGBA")
        cover = Image.alpha_composite(Image.new("RGBA", cover.size, (0, 0, 0, 255)), cover).convert("RGB")
        cover = ImageOps.fit(cover, (COVER, COVER), Image.LANCZOS)
        self.background = Background(cover, self.o["flow"], self.o["brightness"])
        self.panel(cover, *("" if self.o[k] == "-" else self.o[k] or timing.get(k, "") for k in ("title", "artist")))
        self.build(timing["lines"], case)
        self.scroll()
        self.missing = sorted(self.lost)

    # ---------- the cover and its text ----------
    def panel(self, cover, title, artist):
        """The still left side: how much of the background shows through, and what is added on top."""
        k = 4
        corner = Image.new("L", (COVER * k, COVER * k), 0)
        ImageDraw.Draw(corner).rounded_rectangle((0, 0, COVER * k - 1, COVER * k - 1), 13 * k, fill=255)
        corner = np.asarray(corner.resize((COVER, COVER), Image.LANCZOS), np.float32) / 255
        shade = np.zeros((H, SPLIT), np.float32)
        box = np.s_[COVER_Y:COVER_Y + COVER, COVER_X:COVER_X + COVER]
        shade[COVER_Y + 9:COVER_Y + 9 + COVER, COVER_X:COVER_X + COVER] = corner
        shade = cv2.GaussianBlur(shade, (0, 0), 10) * 0.271
        shade[box] *= 1 - corner                              # a shadow is not drawn under its box
        through = np.repeat((1 - shade)[..., None], 3, 2)
        added = np.zeros_like(through)
        alpha = (corner * 0.95)[..., None]
        through[box] *= 1 - alpha
        added[box] = np.asarray(cover, np.float32) * alpha
        for text, size, weight, base, opacity in ((title, 43, "ExtraBold", 842, 0.95), (artist, 29, "Medium", 897, 0.67)):
            if not text:
                continue
            room = COVER * 0.92
            size = max(size * 0.62, min(size, size * room / self.label(text, size, weight)["wide"]))
            while self.label(text, size, weight)["wide"] > room and len(text) > 2:
                text = text.rstrip("… ")[:-1] + "…"
            line = np.zeros((H, SPLIT), np.float32)
            glyph = self.label(text, size, weight)
            self.put(line, glyph["mask"], glyph, COVER_X + COVER / 2 - glyph["wide"] / 2, base, 1.0, opacity)
            through *= 1 - line[..., None]
            added = added * (1 - line[..., None]) + 255 * line[..., None]
        if self.o["thanks"] != "-":
            line, glyph = np.zeros((H, SPLIT), np.float32), self.label(self.o["thanks"], 24, "Medium")
            self.put(line, glyph["mask"], glyph, 32, H - 34 + self.rise * 24, 1.0, 0.7)
            through *= 1 - line[..., None]
            added = added * (1 - line[..., None]) + 255 * line[..., None]
        self.through, self.added = through, added

    # ---------- glyphs ----------
    def weight(self, weight):
        """The same family in another weight, when it is next to the bold one."""
        main = Path(self.fonts[0].path)
        names = [main.name.replace("Bold", w) for w in (weight, weight.capitalize())] + [main.name.replace("Inter-Bold", f"InterDisplay-{weight}")]
        return next((main.with_name(n) for n in names if n != main.name and main.with_name(n).exists()), main)

    @lru_cache(None)
    def label(self, text, size, weight):
        """Small print, drawn at its own size so that it stays crisp. Weights: Medium, SemiBold, Bold, ExtraBold."""
        own = self.weight(weight)
        pick = lambda run, font: ImageFont.truetype(str(own), size * SS * self.fit) if font is self.fonts[0] else font.font_variant(size=size * SS)
        runs = [(run, pick(run, font)) for run, font in self.runs(text)]
        pad, up, wide = 4 * SS, math.ceil(size * SS * 1.05), sum(spell(run, font, True)[1] for run, font in runs)
        img = Image.new("L", (math.ceil(wide) + 2 * pad, up + math.ceil(size * SS * 0.4) + 2 * pad), 0)
        draw, x = ImageDraw.Draw(img), pad
        for run, font in runs:
            x = write(draw, x, pad + up, run, font, True)
        return {"mask": np.asarray(img, np.float32) / 255, "x": pad, "y": pad + up, "wide": wide / SS}

    @lru_cache(None)
    def font_for(self, text):
        for font in self.fonts:
            blank = bytes(font.getmask("\U0010ffff"))
            if all(c.isspace() or unicodedata.category(c) in ("Mn", "Cf") or bytes(font.getmask(c)) != blank for c in text):
                return font
        return None

    @lru_cache(None)
    def runs(self, text, thin=False):
        """[(text, font)]: one run, unless no font has every letter."""
        if thin:
            return [(run, self.thin if font is self.fonts[0] else font) for run, font in self.runs(text)]
        font = self.font_for(text)
        if font:
            return [(text, font)]
        out = []
        for c in characters(text):
            font = self.font_for(c)
            if not font:
                self.lost.add(c)
                font = self.fonts[0]
            if out and out[-1][1] is font:
                out[-1] = (out[-1][0] + c, font)
            else:
                out.append((c, font))
        return out

    @lru_cache(None)
    def advance(self, text, thin=False):
        """Width in font sizes."""
        return sum(spell(run, font)[1] for run, font in self.runs(text, thin)) / SS / self.size

    @lru_cache(None)
    def glyph(self, text, thin=False):
        """The text as a mask at SS times the lyrics size. x, y: its origin (left, baseline) inside the mask."""
        pad, wide = 28 * SS, self.advance(text, thin) * self.size * SS
        up, down = round(self.size * SS * 1.05), round(self.size * SS * 0.4)
        img = Image.new("L", (math.ceil(wide) + 2 * pad, up + down + 2 * pad), 0)
        draw, x = ImageDraw.Draw(img), pad
        for run, font in self.runs(text, thin):
            x = write(draw, x, pad + up, run, font)
        return {"mask": np.asarray(img, np.float32) / 255, "x": pad, "y": pad + up}

    @lru_cache(512)
    def halo(self, text, level, thin=False):
        """The mask blurred: level is the sigma in quarter pixels."""
        return cv2.GaussianBlur(self.glyph(text, thin)["mask"], (0, 0), max(0.1, level / 4 * SS))

    @staticmethod
    def put(canvas, mask, glyph, x, y, scale, opacity, x0=0, y0=0):
        """Draw a mask in white with its origin at (x, y), any fraction of a pixel, over what is there."""
        k = scale / SS
        left, top = x - x0 - glyph["x"] * k, y - y0 - glyph["y"] * k
        a, b = max(0, math.floor(left)), max(0, math.floor(top))
        c, d = min(canvas.shape[1], math.ceil(left + mask.shape[1] * k) + 1), min(canvas.shape[0], math.ceil(top + mask.shape[0] * k) + 1)
        if a >= c or b >= d or opacity <= 0.002:
            return
        half = 0.5 * k - 0.5                                   # pixel centres
        m = np.float32([[k, 0, left - a + half], [0, k, top - b + half]])
        layer = cv2.warpAffine(mask, m, (c - a, d - b), flags=cv2.INTER_LINEAR)
        spot = canvas[b:d, a:c]
        spot += layer * opacity * (1 - spot)

    # ---------- layout ----------
    def build(self, lines, case):
        self.lines = []
        cv2.setNumThreads(1)                                   # the frames themselves are drawn in parallel
        rows = {}
        for n, line in enumerate(lines):                       # background vocals go under the line they belong to
            rows.setdefault(line.get("row", ("own", n)), []).append(line)
        groups = [sorted(g, key=lambda line: line["backing"]) for g in rows.values()]
        if not self.exact:                                     # a file read by read() keeps its order
            groups.sort(key=lambda g: min(line["start"] for line in g))
        self.duet = any(line.get("right") for line in lines)
        busy = 0.0
        for group in groups:
            first, last = min(line["start"] for line in group), max(line["end"] for line in group)
            until = first if self.lines else self.begin or first
            if until - busy >= PAUSE:
                self.lines.append(self.pause(busy, until, group[0].get("right", False)))
            for line in group:
                drawn = self.line(line, case)
                if not line["backing"]:                        # a line lasts as long as its background vocals
                    drawn["start"], drawn["end"] = first, last
                self.lines.append(drawn)
            busy = last if self.exact else max(busy, last)
        if not any(line.get("words") for line in self.lines):
            raise ValueError("no lyrics to show")
        y = 0.0
        for line, after in zip(self.lines, self.lines[1:] + [None]):
            line["y"] = y
            line["gap"] = 0.0 if after is None else NEAR if after["backing"] else GAP * self.size
            y += 0 if line["dots"] else line["height"] + line["gap"]
        self.credit = (y, self.credits(self.writers)) if self.writers else None

    def credits(self, writers):
        """The songwriters named in the ttml, under the last line."""
        size, rows = 19, [""]
        for word in ("Written by " + ", ".join(writers)).split():
            longer = (rows[-1] + " " + word).strip()
            if self.label(longer, size, "SemiBold")["wide"] > 46 * size and rows[-1]:
                rows.append(word)
            else:
                rows[-1] = longer
        head = "Written by "                                   # the names are a little brighter than the words before them
        out = [(head.strip(), 0.0, 0, 0.55), (rows[0][len(head):], self.label(head, size, "SemiBold")["wide"], 0, 0.7)]
        out += [(text, 0.0, n, 0.7) for n, text in enumerate(rows) if n]
        return [(text, x, (n + 0.5) * 1.35 * size + 14, size, tone) for text, x, n, tone in out if text]

    def pause(self, start, end, right):
        third = (end - start - 0.55) / 3
        size = self.size * 1.3
        dots = [{"start": start + n * third, "end": start + (n + 1) * third, "x": n * (self.advance("•") * size + 3), "size": size}
                for n in range(3)]
        wide = dots[-1]["x"] + self.advance("•") * size
        left = LEFT + (WIDTH - wide if right else 0)
        return {"dots": dots, "start": start, "end": end, "height": size * 0.75, "left": left, "wide": wide, "backing": False, "size": size}

    def line(self, line, case):
        thin = line["backing"]
        size = self.size * (0.75 if line["backing"] else 1)
        room = WIDTH * (0.85 if self.duet else 0.95)
        groups = []                                            # the timed pieces of each word
        for w in line["words"]:
            pieces = [{"text": (p["text"].lower() if case == "lower" else p["text"]).strip(), "start": p["start"], "end": p["end"]}
                      for p in w.get("parts") or [w]]
            groups.append([p for p in pieces if p["text"]])
        if line["backing"]:                                    # the smaller row says it already: no (parentheses)
            for p in (p for g in groups for p in g):
                p["text"] = p["text"].replace("(", "").replace(")", "")
            groups = [[p for p in g if p["text"]] for g in groups]
        groups = [g for g in groups if g]
        widest = max((self.advance(p["text"], thin) * size for g in groups for p in g), default=0)
        if widest > room:                                      # one endless word
            size *= room / widest
        rows, used = [[]], 0.0
        for group in groups:
            wide = sum(self.advance(p["text"], thin) for p in group) * size
            for unit in ([group] if wide <= room else [[p] for p in group]):
                wide = sum(self.advance(p["text"], thin) for p in unit) * size
                if rows[-1] and used + wide > room:
                    rows.append([])
                    used = 0.0
                rows[-1] += unit
                used += wide + (self.space * size if unit[-1] is group[-1] else 0)
            for n, p in enumerate(group):
                p["gap"] = self.space * size if p is group[-1] else 0.0
                p["pivot"] = 0.5 if len(group) == 1 or 0 < n < len(group) - 1 else 1.0 if n == 0 else 0.0
        words = []
        for r, row in enumerate(rows):
            wide = sum(self.advance(p["text"], thin) * size + p["gap"] for p in row) - (row[-1]["gap"] if row else 0)
            x = LEFT + (WIDTH - wide if line.get("right") else 0)
            for p in row:
                box = self.advance(p["text"], thin) * size + p["gap"]
                word = {**p, "x": x, "box": box, "row": (r + 0.5) * ROW * size}
                if p["end"] - p["start"] >= 1.0:               # held: letter by letter
                    letters = characters(p["text"])
                    stop = p["end"] - 0.25
                    each, lx = (stop - p["start"]) / len(letters), 0.0
                    word["letters"] = []
                    for n, c in enumerate(letters):
                        word["letters"].append({"text": c, "x": lx, "box": self.advance(c, thin) * size,
                                                "start": p["start"] + n * each, "end": p["start"] + (n + 1) * each})
                        lx += self.advance(c, thin) * size
                    word["end"] = stop
                words.append(word)
                x += box
        return {"dots": None, "start": line["start"], "end": line["end"], "height": len(rows) * ROW * size if words else 0.0, "words": words, "size": size,
                "backing": line["backing"], "text": " ".join("".join(p["text"] for p in g) for g in groups)}

    # ---------- where everything is at a time ----------
    def open(self, line, t):
        """A pause takes room only while it lasts."""
        return EASE(min(1, max(0, (t - line["start"]) / 0.35))) * (1 - EASE(min(1, max(0, (t - line["end"]) / 0.45))))

    def scroll(self):
        """The list glides so that the line being sung is in the middle."""
        self.pauses = [n for n, line in enumerate(self.lines) if line["dots"]]
        targets, now = [], None
        for t in sorted({x for line in self.lines for x in (line["start"], line["end"])}):
            for moment in (t, t + 1e-6):
                now = self.anchor(moment, now)
                targets.append((moment, now))
        rest = 0.5 * H - 0.33 * H                              # the list starts a third of the way down, and never sits lower
        goals, k = [], -1
        for i in range(int((self.duration + 2) / STEP)):
            t = i * STEP
            while k + 1 < len(targets) and targets[k + 1][0] <= t:
                k += 1
            n = targets[k][1] if k >= 0 else None
            if n is None:
                goals.append(rest)
                continue
            tall = self.lines[n]["height"]
            goals.append(max(rest, self.top(n, t) + H / 2 - max(85, (H - tall) / 2 - 60)))
        self.offset = spring(goals, goals[0], 1.0, 1)
        # the line the blur is counted from: the last one that is being sung, or was
        self.focus, active = [(-1.0, 0)], set()
        for t, begins, n in sorted([(line["start"], 1, n) for n, line in enumerate(self.lines)] +
                                   [(line["end"], 0, n) for n, line in enumerate(self.lines)]):
            (active.add if begins else active.discard)(n)
            if active:
                self.focus.append((t, max(active)))

    def anchor(self, t, before):
        """The line to scroll to (PickScrollLineIndex): the highest active one, unless it would hold back the lines after it."""
        lines = self.lines
        active = [n for n, line in enumerate(lines) if line["start"] <= t <= line["end"]]
        if not active:
            return len(lines) - 1 if all(line["end"] < t for line in lines) else before

        def lead(n):
            while n > 0 and lines[n]["backing"]:
                n -= 1
            return n

        front, leads = max(map(lead, active)), []
        for n in active:
            if lines[n]["backing"] and lead(n) < front:
                continue
            if not leads or leads[-1] != lead(n):
                leads.append(lead(n))
        first = leads[0]
        later = [n for n in range(first + 1, len(lines)) if not lines[n]["backing"]]
        if len(later) < 2:
            return first
        group = [first]
        while group[-1] + 1 < len(lines) and lines[group[-1] + 1]["backing"]:
            group.append(group[-1] + 1)
        ahead = lines[later[1]]
        sung = (ahead["dots"] or ahead["words"] or [ahead])[0]["start"]
        if max(lines[n]["end"] for n in group) <= max(sung, ahead["start"]):
            return first
        return leads[-1] if any(first < n < leads[-1] for n in later) else first

    def top(self, n, t):
        return self.lines[n]["y"] + sum((self.lines[p]["height"] + self.lines[p]["gap"]) * self.open(self.lines[p], t) for p in self.pauses if p < n)

    @lru_cache(256)
    def word_tracks(self, n, w):
        word = self.lines[n]["words"][w]
        return tracks(WORD, word["start"], word["end"]), \
            [tracks(LETTER, c["start"], c["end"], word["end"]) for c in word.get("letters", [])]

    @lru_cache(16)
    def dot_tracks(self, n):
        return [tracks(DOT, d["start"], d["end"]) for d in self.lines[n]["dots"]]

    @staticmethod
    def light(line, t):
        """(opacity of the line, colour opacity of what is sung, of what is not)."""
        lit, unlit = (0.6, 0.3) if line["backing"] else (0.85, 0.5)
        level = 0.51 + 0.49 * FADE(min(1, max(0, (t - line["start"]) / 0.2)))
        if t > line["end"]:
            level += (0.497 - level) * FADE(min(1, (t - line["end"]) / 0.2))
        return level, lit, unlit

    # ---------- drawing ----------
    @lru_cache(160)
    def still(self, n, sung, blur):
        """A line at rest as one mask, blurred by its distance from the one being sung."""
        line, pad = self.lines[n], 24
        canvas = np.zeros((math.ceil(line["height"] + 2 * pad) * SS, (WIDTH + 2 * pad) * SS), np.float32)
        for w in line["words"]:
            scale = 1.0 if sung else 0.95
            for part, x, box in ([(c["text"], c["x"], c["box"]) for c in w["letters"]] if "letters" in w else [(w["text"], 0, w["box"])]):
                glyph = self.glyph(part, line["backing"])
                middle = w["x"] + w["box"] * w["pivot"]
                own = 0.95 if "letters" in w and not sung else 1.0
                left = middle + (w["x"] + x + box * (1 - own) / 2 - middle) * scale
                y = w["row"] + (self.rise * scale * own + (0 if sung else 0.01 + 0.02 * (own < 1))) * line["size"]
                self.put(canvas, glyph["mask"], glyph, (left - LEFT + pad) * SS, (y + pad) * SS, scale * own * SS * line["size"] / self.size, 1.0)
        if blur:
            canvas = cv2.GaussianBlur(canvas, (0, 0), blur * 1.25 / 2 * SS if blur < 5 else 6.83 / 2 * SS)
        return {"mask": canvas, "x": pad * SS, "y": pad * SS}

    def fill(self, glyph, wide, position, lit, unlit, scale):
        """The mask with the light run across it: `position` is where the bright part ends, as a share of the width."""
        x = (np.arange(glyph["mask"].shape[1], dtype=np.float32) + 0.5 - glyph["x"]) / (wide * SS / scale)
        return glyph["mask"] * (lit + (unlit - lit) * np.clip((x - position) / 0.2, 0, 1))

    def moving(self, canvas, n, t, top, level):
        """A line being sung, or still settling: every word on its own springs."""
        line, size = self.lines[n], self.lines[n]["size"]
        _, lit, unlit = self.light(line, t)
        base = size / self.size
        glowing = 1 - min(1, max(0, (t - line["end"]) / 0.2))
        for i, w in enumerate(line["words"]):
            own, inner = self.word_tracks(n, i) if t > w["start"] else (None, None)
            get = lambda values, start, name, before: at(values[name], start, t, before) if values else before
            scale, y = get(own, w["start"], "scale", 0.95), get(own, w["start"], "y", 0.01)
            middle, center = w["x"] + w["box"] * w["pivot"], top + w["row"] + y * size
            if "letters" not in w:
                progress = min(1, max(0, (t - w["start"]) / max(w["end"] - w["start"], 1e-3)))
                glow = max(0, get(own, w["start"], "glow", 0)) * glowing
                self.piece(canvas, w["text"], middle + (w["x"] - middle) * scale, center + self.rise * size * scale, scale * base,
                           w["box"], -0.2 + 1.2 * progress, lit, unlit, min(1, glow * 0.35), 2 + glow, level, base, line["backing"])
                continue
            for k, c in enumerate(w["letters"]):
                values = inner[k] if inner else None
                grow, up = get(values, c["start"], "scale", 0.95), get(values, c["start"], "y", 0.01) * 2
                glow = max(0, get(values, c["start"], "glow", 0)) * glowing
                progress = min(1, max(0, (t - c["start"]) / max(c["end"] - c["start"], 1e-3)))
                x = w["x"] + c["x"] + c["box"] * (1 - grow) / 2
                self.piece(canvas, c["text"], middle + (x - middle) * scale, center + (up * size + self.rise * size * grow) * scale, scale * grow * base,
                           c["box"], -0.2 + 1.2 * math.sin(progress * math.pi / 2), lit, unlit, min(1, glow * 0.8), 2 + 4 * glow, level, base, line["backing"])

    def piece(self, canvas, text, x, y, scale, wide, position, lit, unlit, glow, sigma, level, base, thin):
        glyph = self.glyph(text, thin)
        if glow > 0.01:
            self.put(canvas, self.halo(text, round(sigma * 4), thin), glyph, x, y, scale, glow * level, SPLIT)
        self.put(canvas, self.fill(glyph, wide, position, lit, unlit, base), glyph, x, y, scale, level, SPLIT)

    def draw_dots(self, canvas, n, t, top):
        line = self.lines[n]
        whole = min(1, max(0, (t - line["start"]) / 0.3))
        whole = EASE(whole) if t < line["end"] - 0.5 else 1 - LEAVE(min(1, (t - line["end"] + 0.5) / 0.4))
        if whole <= 0.01:
            return
        size, glyph = line["size"], self.glyph("•")
        middle, center = line["left"] + line["wide"] / 2, top + line["height"] / 2
        drop = 0.23                                            # the bullet's middle above the baseline
        for dot, values in zip(line["dots"], self.dot_tracks(n)):
            scale, y, glow, opacity = (at(values[k], dot["start"], t, DOT[k][0](0)) for k in ("scale", "y", "glow", "opacity"))
            wide = self.advance("•") * size
            x, k = middle + (line["left"] + dot["x"] + wide / 2 - middle) * whole, scale * whole
            place = x - wide / 2 * k, center + (y * self.size + drop * size * scale) * whole, k * size / self.size
            opacity = min(1, max(0, opacity))
            self.put(canvas, self.halo("•", round((2 + 3 * max(0, glow)) * 4)), glyph, *place, min(1, max(0, glow) * 0.9) * opacity, SPLIT)
            self.put(canvas, glyph["mask"], glyph, *place, 0.85 * opacity, SPLIT)

    def key(self, t):
        return round(t * 1000)

    def frame(self, key):
        t = key / 1000
        canvas = np.zeros((H, W - SPLIT), np.float32)
        scroll = at(self.offset, 0, t, self.offset[0])
        focus = self.focus[bisect_right(self.focus, (t, 10 ** 9)) - 1][1]
        shift = 0.0                                            # room taken by the pauses above
        for n, line in enumerate(self.lines):
            top = H / 2 - scroll + line["y"] + shift
            if line["dots"]:
                shift += (line["height"] + line["gap"]) * self.open(line, t)
                if line["start"] <= t < line["end"]:
                    self.draw_dots(canvas, n, t, top)
                continue
            if top > H or top + line["height"] < 0 or not line["words"]:
                continue
            level, lit, unlit = self.light(line, t)
            if line["start"] <= t < line["end"] + SETTLE:
                blur = 0 if t < line["end"] else min(5, abs(n - focus))
                if not blur:
                    self.moving(canvas, n, t, top, level)
                    continue
                a, b = max(0, int(top) - 30), min(H, int(top + line["height"]) + 30)
                layer = np.zeros((b - a, canvas.shape[1]), np.float32)
                self.moving(layer, n, t, top - a, 1.0)
                layer = cv2.GaussianBlur(layer, (0, 0), blur * 1.25 / 2 if blur < 5 else 6.83 / 2)
                canvas[a:b] += layer * level * (1 - canvas[a:b])
                continue
            sung = t >= line["end"]
            mask = self.still(n, sung, min(5, abs(n - focus)))
            self.put(canvas, mask["mask"], mask, LEFT, top, 1.0, level * (lit if sung else unlit), SPLIT)
        if self.credit:
            sung = 0.55 + 0.45 * EASE(min(1, max(0, (t - max(line["end"] for line in self.lines)) / 0.3)))   # dim until the song is over
            for text, x, y, size, tone in self.credit[1]:
                glyph = self.label(text, size, "SemiBold")
                self.put(canvas, glyph["mask"], glyph, LEFT + x, H / 2 - scroll + shift + self.credit[0] + y + self.rise * size, 1.0, tone * sung, SPLIT)
        edge = np.clip((np.minimum(np.arange(H), H - 1 - np.arange(H)) - 16) / 48, 0, 1).astype(np.float32)   # fades at the top and bottom
        canvas *= edge[:, None]

        out = self.background.draw(t)
        through = cv2.merge([1 - canvas] * 3)                  # white over the background: bg * (1 - a) + 255 * a
        right = cv2.add(cv2.multiply(out[:, SPLIT:], through), cv2.merge([canvas * 255] * 3))
        left = cv2.add(cv2.multiply(out[:, :SPLIT], self.through), self.added)
        return Image.fromarray(cv2.convertScaleAbs(cv2.hconcat([left, right])))

    def moments(self):
        return [(max(w["start"] for w in line["words"]) + 0.02, f"{line['start']:.2f}") for line in self.lines if line.get("words")]
