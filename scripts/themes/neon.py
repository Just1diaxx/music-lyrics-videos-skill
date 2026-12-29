"""Glowing capitals behind a window in the rain, in rows of two colours. Each word fades in, then its light switches on."""
import math
import re
import unicodedata
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path
from threading import Lock

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFont

try:
    import cv2
except ImportError:
    cv2 = None

W, H = 1920, 1080
VARIANTS = ["yellow"]
IMAGE = []                 # no picture needed
THREADS = 6                # frames drawn at the same time
OPTIONS = {
    "font": "",            # another .ttf/.otf
    "size": 195,           # font size in px at 1080p
    "column": 4.2,         # widest row, in font sizes
    "rows": 3,             # most rows in a block before the phrase is split
    "color": "#ffc414",    # rows 1, 3, ... before their light is on
    "second": "#ffffff",   # rows 2, 4, ...
    "glow": 1.0,           # strength of the light
    "rain": 1.0,           # amount of water on the glass; 0 = none
    "lens": 0.27,          # how much the picture bulges; 0 = flat
    "linger": 0.6,         # seconds a finished phrase stays when a pause follows
}
HERE = Path(__file__).resolve().parents[2]
FONT = HERE / "assets/bebas/BebasNeue-Regular.ttf"
FALLBACK = ["C:/Windows/Fonts/bahnschrift.ttf", "C:/Windows/Fonts/YuGothB.ttc", "C:/Windows/Fonts/malgunbd.ttf", "C:/Windows/Fonts/msyhbd.ttc",
            "C:/Windows/Fonts/LeelaUIb.ttf", "C:/Windows/Fonts/Nirmala.ttc", "C:/Windows/Fonts/NirmalaB.ttf", "C:/Windows/Fonts/arialbd.ttf",
            "/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/AppleSDGothicNeo.ttc",
            "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]

# measured on the reference clip
PITCH, CAPS = 0.89, 0.7    # row distance and height of the capitals, in font sizes
OTHER = 0.8                # letters of another font are drawn this much smaller, to be as tall as the capitals
FADE_IN, FADE_OUT = 0.3, 0.16
READ = 0.36                # a word needs this long before its phrase is gone, or nobody can read it
SWITCH = 0.63              # the light comes on when a word is this opaque
DRIFT = (-40, 12)          # the block sinks from here to here while it is on screen, px from the middle
GLOW = ((8, 2, 0.60, 0.50), (20, 4, 0.68, 0.22), (150, 12, 6.1, 3.9))   # blur in px, drawn this much smaller, strength for each colour
DEEP = 1.28                # the wide light has a deeper colour than the letters: yellow turns orange, white stays white
FULL = 150                 # the wide light grows less and less towards this level, however many words are on
TOE = 1.8                  # its far end goes out completely
SS = 2                     # letters are drawn twice as large
TICK = 0.1                 # drops come and go at this step


def clean(text):
    """Capitals without punctuation, as in the reference. Apostrophes, ! and ? and marks inside words stay."""
    text = text.upper().replace("’", "'").replace("‘", "'").replace("`", "'")
    text = re.sub(r"(?<!\w)[^\w\s'&$%#+!?]+|[^\w\s'&$%#+!?]+(?!\w)", "", text)
    return text if re.search(r"[\w&$%#+]", text) else ""


def pieces(word):
    """[(time, letters it adds)]: one for a normal word, one per piece for a word timed in pieces."""
    out, so_far, shown = [], "", ""
    for part in word.get("parts") or [word]:
        so_far += part["text"]
        text = clean(so_far)
        if text.startswith(shown) and len(text) > len(shown):
            out.append((part["start"], text[len(shown):]))
            shown = text
    whole = clean(word["text"])
    return out if shown == whole else [(word["start"], whole)]


class Theme:
    def __init__(self, timing, variant, case, image, options):   # always capitals: the case changes nothing
        self.o = {**OPTIONS, **options}
        if cv2 is None:
            raise ValueError("neon needs OpenCV: pip install opencv-python")
        if self.o["size"] <= 0 or self.o["column"] <= 0 or self.o["rows"] < 1:
            raise ValueError("neon: size, column and rows must be above 0")
        if min(self.o[k] for k in ("glow", "rain", "lens")) < 0:
            raise ValueError("neon: glow, rain and lens cannot be below 0")
        cv2.setNumThreads(1)                                   # the frames themselves are drawn in parallel
        self.duration, self.notes, self.lost = timing["duration"], [], set()
        try:
            self.colors = [np.array(ImageColor.getrgb(self.o[k])[:3], np.float32) for k in ("color", "second")]
        except ValueError as err:
            raise ValueError(f"neon: {err}")
        path = self.o["font"] or next((f for f in [FONT, *FALLBACK] if Path(f).exists()), None)
        if not path or not Path(path).exists():
            raise ValueError("neon needs its font, assets/bebas/BebasNeue-Regular.ttf, or --set font=PATH")
        if not self.o["font"] and Path(path) != FONT:
            self.notes.append("TELL Bebas Neue is missing from assets/bebas/: drawn with another font")
        self.fonts = [ImageFont.truetype(str(path), self.o["size"] * SS)]
        for other in FALLBACK:
            try:
                self.fonts.append(ImageFont.truetype(other, round(self.o["size"] * SS * OTHER)))
            except OSError:
                pass
        x, y = np.meshgrid((np.arange(W, dtype=np.float32) - (W - 1) / 2), (np.arange(H, dtype=np.float32) - (H - 1) / 2))
        bend = 1 + self.o["lens"] * (x * x + y * y) / (H / 2) ** 2
        self.lens = x * bend, y * bend                         # where each pixel looks, from the middle of the screen
        self.straight = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
        self.dark = np.zeros((H, W, 3), np.uint8)
        self.pouring = Lock()
        self.cards = self.build(timing["lines"])
        self.starts = [card["start"] for card in self.cards]
        self.pour()
        self.missing = sorted(self.lost)

    # ---------- phrases ----------
    def build(self, lines):
        groups = []
        for line in lines:
            words = [{"pieces": pieces(w), "text": clean(w["text"]), "raw": w["text"], "start": w["start"], "end": w["end"],
                      "joined": w.get("joined", False)} for w in line["words"] if clean(w["text"])]
            if not words:
                continue
            if groups:
                last = max(w["pieces"][-1][0] for w in groups[-1])
                tiny = min(len(words), len(groups[-1])) <= 2 and len(self.wrap(groups[-1] + words)) <= self.o["rows"]
                # sung over each other: they share a block, so no word is lost. Tiny ad-libs join too, or they would flash
                if words[0]["start"] < last or (tiny and words[0]["start"] < last + FADE_IN):
                    groups[-1] += words
                    continue
            groups.append(words)
        cards = [self.layout(part) for group in groups for part in self.split(group)]
        for card, after in zip(cards, cards[1:] + [None]):
            following = after["start"] if after else self.duration + 1
            stop = card["sung"] + self.o["linger"]
            card["stop"] = following if following - stop < 0.35 else stop
            for u in card["units"]:                            # a word sung just before the phrase leaves comes a little early, and lights up faster
                u["start"] = max(card["start"], min(u["start"], card["stop"] - READ))
                u["rise"] = min(FADE_IN, max(0.07, (card["stop"] - FADE_OUT - u["start"]) * 0.7))
            card["full"] = max(u["start"] + u["rise"] for u in card["units"])
        return cards

    def split(self, words):
        """Cut a phrase that is too tall at its best pause or punctuation mark, near the middle."""
        if len(self.wrap(words)) <= self.o["rows"]:
            return [words]
        best = None
        for i in range(1, len(words)):
            if max(w["pieces"][-1][0] for w in words[:i]) > min(w["start"] for w in words[i:]):
                continue
            pause = min(max(0.0, words[i]["start"] - words[i - 1]["end"]), 0.6)
            score = pause * 2 + (0.5 if re.search(r"[,.;:!?)]$", words[i - 1]["raw"]) else 0) - abs(i / len(words) - 0.5) * 2.2
            score -= 1.5 * words[i]["joined"]
            if best is None or score > best[0]:
                best = (score, i)
        return [words] if best is None else self.split(words[:best[1]]) + self.split(words[best[1]:])

    # ---------- letters ----------
    @lru_cache(None)
    def font_for(self, char):
        for font in self.fonts:
            if char.isspace() or unicodedata.category(char) in ("Mn", "Cf") or bytes(font.getmask(char)) != bytes(font.getmask("\U0010ffff")):
                return font
        self.lost.add(char)
        return self.fonts[0]

    @lru_cache(None)
    def runs(self, text):
        """[(text, font)]: one run, unless the font lacks some letters."""
        out = []
        for c in text:
            font = out[-1][1] if out and unicodedata.category(c) in ("Mn", "Cf") else self.font_for(c)
            if out and out[-1][1] is font:
                out[-1] = (out[-1][0] + c, font)
            else:
                out.append((c, font))
        return out

    @lru_cache(None)
    def width(self, text):
        """In font sizes."""
        return sum(font.getlength(run) for run, font in self.runs(text)) / SS / self.o["size"]

    # ---------- layout ----------
    def wrap(self, words):
        rows, used, space = [], 0.0, self.width(" ")
        for w in words:
            wide = self.width(w["text"])
            if rows and used + space + wide <= self.o["column"]:
                rows[-1].append(w)
                used += space + wide
            else:
                rows.append([w])
                used = wide
        return rows

    def layout(self, words):
        """Every row centred for its full text, so words never move sideways when new ones arrive."""
        size, rows, space = self.o["size"], self.wrap(words), self.width(" ")
        wide = [sum(self.width(w["text"]) for w in row) + space * (len(row) - 1) for row in rows]
        units = []
        for r, row in enumerate(rows):
            x = -wide[r] / 2
            for w in row:
                at = x
                for start, text in w["pieces"]:
                    units.append({"text": text, "start": start, "x": at, "y": (r - (len(rows) - 1) / 2) * PITCH + CAPS / 2, "row": r % 2})
                    at += self.width(text)
                x += self.width(w["text"]) + space
        tall = (len(rows) - 1) * PITCH + CAPS
        fit = min(1.0, 1500 / (max(wide) * size), 800 / (tall * size))
        return {"start": min(w["start"] for w in words), "sung": max(w["end"] for w in words), "fit": fit, "units": units,
                "wide": max(wide), "tall": tall}

    @lru_cache(8)
    def masks(self, n):
        """The letters of a phrase at SS times their size: [(mask, x, y)], and the size of the sheet they go on."""
        card, k, pad = self.cards[n], self.o["size"] * SS, 40 * SS
        bold = max(1, round(k / 200))                          # the letters of the reference are a little heavier than the font
        out = []
        for u in card["units"]:
            wide = math.ceil(self.width(u["text"]) * k)
            up, down = math.ceil(k * 1.05), math.ceil(k * 0.3)
            img = Image.new("L", (wide + 2 * pad, up + down), 0)
            draw, x = ImageDraw.Draw(img), pad
            for run, font in self.runs(u["text"]):
                draw.text((x, up), run, font=font, fill=255, anchor="ls", stroke_width=bold if font is self.fonts[0] else 0)
                x += font.getlength(run)
            box = img.getbbox() or (0, 0, 1, 1)
            out.append((np.asarray(img.crop(box), np.float32) / 255, u["x"] * k - pad + box[0], u["y"] * k - up + box[1]))
        half = max(max(abs(x), abs(x + m.shape[1])) for m, x, _ in out) + 4, max(max(abs(y), abs(y + m.shape[0])) for m, _, y in out) + 4
        return out, math.ceil(half[0]), math.ceil(half[1])

    # ---------- water ----------
    def pour(self):
        """Every drop and every running streak of the whole song, the same at each run."""
        rng, amount = np.random.default_rng(7), max(0.0, self.o["rain"])
        n = int(5600 * amount)
        r = np.clip(np.exp(rng.normal(0.68, 0.62, n)), 0.8, 11)
        life = rng.uniform(1.5, 5, n) + r * 0.6
        # a place on the glass is wet again and again, each time with another drop
        self.drops = {"seed": rng.integers(0, 2 ** 31, n), "r": r, "life": life, "phase": rng.random(n) * life}
        m = int(self.duration * 14 * amount)
        self.streaks = sorted(({"start": rng.uniform(-1, self.duration), "x": rng.uniform(0, W), "y": rng.uniform(-300, H * 0.7),
                                "speed": rng.uniform(450, 1100), "life": rng.uniform(0.4, 1.3), "w": int(rng.integers(1, 4)),
                                "bright": rng.uniform(12, 60), "push": rng.choice([-1, 1]) * rng.uniform(14, 40), "bead": rng.uniform(14, 30),
                                "waves": rng.uniform([4, 160, 0, 1, 50, 0, -0.12], [16, 420, 7, 4, 110, 7, 0.12])}
                               for _ in range(m)), key=lambda s: s["start"])
        self.poured = [s["start"] for s in self.streaks]

    @lru_cache(24)
    def wet(self, tick):
        """(x, y each pixel looks at, light on the drops) for the drops on the glass at this step."""
        dx, dy, shine = (np.zeros((H, W), np.float32) for _ in range(3))
        t, d = tick * TICK, self.drops
        turn = np.floor((t + d["phase"]) / d["life"]).astype(np.int64)
        age = (t + d["phase"]) / d["life"] - turn
        # cheap random numbers from the drop and its turn, so that a frame never depends on the ones before
        state = (d["seed"] + turn * 7919).astype(np.uint64)
        noise = []
        for salt in (0x9E3779B97F4A7C15, 0xBF58476D1CE4E5B9, 0x94D049BB133111EB, 0xD6E8FEB86659FD93):
            v = state * np.uint64(salt)
            v = (v ^ (v >> np.uint64(29))) * np.uint64(0xFF51AFD7ED558CCD)
            noise.append(((v ^ (v >> np.uint64(32))) & np.uint64(0xFFFFFF)).astype(np.float64) / 0x1000000)
        xs, ys, tilt, light = noise
        size = d["r"] * np.minimum(1, age * 12 + 0.3)
        x, y, big = (xs * W).astype(int), (ys * H).astype(int), np.ceil(size * 1.3).astype(int)
        inside = (x >= big) & (x + big < W) & (y + big < H)
        for b in np.unique(big[inside]):                       # drops of one size are drawn together
            these = np.flatnonzero(inside & (big == b))
            u, v = np.meshgrid(np.arange(-b, b + 1), np.arange(b + 1))
            r, lean, glint = (a[these, None, None] for a in (size, tilt, light))
            left, down = (u - (lean - 0.5) * v * 0.9) / (r * 1.25), v / r
            which, row, col = np.nonzero(left * left + down * down < 1)   # only the lower half bends the light: a cup with a flat top
            at = y[these][which] + row, x[these][which] + col - b
            reach = 45 + 9 * r[which, 0, 0]
            dy[at] = reach * (0.35 + 0.65 * down[which, row, 0])
            dx[at] = reach * 0.45 * left[which, row, col]
            shine[at] = np.where(glint[which, 0, 0] > 0.97, 6 + 900 * (glint[which, 0, 0] - 0.97), 0)
        return self.straight[0] - dx, self.straight[1] - dy, cv2.GaussianBlur(shine, (0, 0), 0.8)

    def run(self, t, look_x, look_y, shine):
        """Streaks: a drop runs down, and its wet trail closes behind it."""
        k = bisect_right(self.poured, t)
        for s in self.streaks[bisect_right(self.poured, t - 2):k]:
            age, trail = t - s["start"], 0.6
            if age > s["life"] + trail:
                continue
            head, tail = s["y"] + s["speed"] * min(age, s["life"]), s["y"] + s["speed"] * max(0, age - trail)
            y = np.arange(max(0, int(tail)), min(H, int(head)))
            if not len(y):
                continue
            a, la, pa, b, lb, pb, lean = s["waves"]
            x = s["x"] + a * np.sin(y / la * 6.28 + pa) + b * np.sin(y / lb * 6.28 + pb) + lean * (y - s["y"])
            keep = (x > 6) & (x < W - 7)
            y, x = y[keep], x[keep].astype(int)
            fade = np.clip((y - tail) / max(1.0, head - tail), 0, 1).astype(np.float32) ** 0.6
            beads = np.clip(np.sin(y / s["bead"] * 6.28 + pa) * 1.6 - 0.4, 0, 1).astype(np.float32)
            for o in range(-s["w"], s["w"] + 1):
                side = 1 - abs(o) / (s["w"] + 1)
                look_x[y, x + o] = x + o - s["push"] * side * fade
                look_y[y, x + o] = y - 22 * side * fade
            for o, level in ((-1, 0.4), (0, 1.0), (1, 0.4)):
                shine[y, x + o] = np.maximum(shine[y, x + o], s["bright"] * beads * fade * level)

    # ---------- drawing ----------
    def key(self, t):
        return round(t * 1000)

    def light(self, card, t):
        """[(opacity, light)] of every piece of the phrase."""
        leave = min(1.0, max(0.0, (card["stop"] - t) / FADE_OUT))
        out = []
        for u in card["units"]:
            seen = min(1.0, max(0.0, (t - u["start"]) / u["rise"])) * leave
            out.append((seen, 0.0 if seen < SWITCH else min(1.0, (seen - 0.5) / 0.46)))
        return out

    def text(self, t):
        """The phrase and its light, seen through the lens, or None."""
        n = bisect_right(self.starts, t) - 1
        if n < 0 or t >= self.cards[n]["stop"]:
            return None
        card = self.cards[n]
        levels = self.light(card, t)
        if not any(seen for seen, _ in levels):
            return None
        masks, a, b = self.masks(n)
        sheet = np.zeros((2 * b, 2 * a, 4), np.float32)        # letters and light of the first colour, then of the second
        for (mask, x, y), u, (seen, lit) in zip(masks, card["units"], levels):
            if seen:
                x0, y0 = round(x + a), round(y + b)
                spot = sheet[y0:y0 + mask.shape[0], x0:x0 + mask.shape[1]]
                for channel, level in ((u["row"] * 2, seen), (u["row"] * 2 + 1, lit)):
                    if level:
                        np.maximum(spot[..., channel], mask * level, out=spot[..., channel])
        sink = DRIFT[0] + (DRIFT[1] - DRIFT[0]) * (t - card["start"]) / (card["stop"] - card["start"])
        k = SS / card["fit"]
        # only the part of the screen the phrase can cover
        w, h = min(W, int(2 * a / k) + 8), min(H, int(2 * b / k) + 2 * max(map(abs, DRIFT)) + 8)
        x0, y0 = (W - w) // 2, (H - h) // 2
        area = np.s_[y0:y0 + h, x0:x0 + w]
        seen = cv2.remap(sheet, self.lens[0][area] * k + a, (self.lens[1][area] - sink) * k + b, cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))
        return seen, area

    def scene(self, t):
        """What is behind the glass."""
        found = self.text(t)
        if found is None:
            return None
        seen, area = found
        lit = np.zeros((H, W, 2), np.float32)
        lit[area] = seen[..., [1, 3]]
        out = np.zeros((H, W, 3), np.float32)
        if self.o["glow"] > 0 and seen[..., [1, 3]].any():
            soft = [None, None]                                # one light per colour: small and wide first, then larger and sharper
            for blur, step, *strengths in reversed(GLOW):
                size = W // step, H // step
                small = cv2.GaussianBlur(cv2.resize(lit, size, interpolation=cv2.INTER_AREA), (0, 0), blur / step, borderType=cv2.BORDER_CONSTANT)
                for i, (color, strength) in enumerate(zip(self.colors, strengths)):
                    tone = color * (color / max(1, color.max())) ** (DEEP - 1) if blur > 50 else color
                    level = small[..., i, None] * strength
                    if blur > 50:
                        level = FULL / 255 * (1 - np.exp(-level * 255 / FULL))
                    layer = level * (tone * self.o["glow"]).astype(np.float32)
                    soft[i] = layer if soft[i] is None else layer + cv2.resize(soft[i], size, interpolation=cv2.INTER_CUBIC)
            one, two = (np.clip(layer - TOE, 0, 255) for layer in soft)
            out = cv2.resize(one + two * (1 - one / 255), (W, H), interpolation=cv2.INTER_LINEAR)
        spot = out[area]
        for color, channel in zip(self.colors, (0, 2)):        # light adds up without ever passing white
            letters = seen[..., channel, None] * color
            spot += letters * (1 - spot / 255)
        return cv2.convertScaleAbs(cv2.max(cv2.add(out, self.dither(round(t * 1000) % 4)), 0))

    def frame(self, key):
        t = key / 1000
        back = self.scene(t)
        if self.o["rain"] <= 0:
            return Image.fromarray(self.dark if back is None else back)
        with self.pouring:                                     # several frames share one step: it is computed once
            step = self.wet(int(t / TICK))
        x, y, shine = (a.copy() for a in step)
        self.run(t, x, y, shine)
        out = self.dark.copy() if back is None else cv2.remap(back, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        spots = np.nonzero(shine > 0.5)
        under = out[spots].astype(np.float32)
        out[spots] = (under + (shine[spots] * (1 - under.max(1, initial=0) / 255))[:, None]).astype(np.uint8)
        return Image.fromarray(out)

    @staticmethod
    @lru_cache(None)
    def dither(n):
        """Half a level of noise, so that the wide dark light has no visible steps."""
        return cv2.merge([np.random.default_rng(n).random((H, W), np.float32) - 0.5] * 3)

    # ---------- checks ----------
    def moments(self):
        return [(card["full"], f"{card['start']:.2f}-{card['stop']:.2f}") for card in self.cards]
