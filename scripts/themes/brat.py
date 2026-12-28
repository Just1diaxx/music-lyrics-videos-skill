"""One justified block of narrow, slightly soft text. Words cut in when they are sung, nothing else moves."""
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

W, H = 1920, 1080
VARIANTS = ["black", "white", "green", "image"]
PLAIN = {"black": (0, 0, 0), "white": (255, 255, 255), "green": (138, 206, 0)}   # green: #8ACE00, the album cover
OPTIONS = {
    "font": "",            # another .ttf/.otf, needed for scripts Arial does not cover
    "size": 150,           # font size in px at 1080p
    "squeeze": 0.73,       # glyph width against normal Arial, measured on the reference
    "column": 5.4,         # widest row, in font sizes
    "rows": 4,             # most rows in a block before the phrase is split
    "soft": 1.1,           # text blur in px
    "linger": 0.6,         # seconds a finished phrase stays when a pause follows
    "image_blur": 30,      # keeps text printed on a cover from fighting with the lyrics; 0 = sharp
    "contrast": 4.5,       # the image is darkened until white text reaches this ratio
}
PITCH = 1.17               # row distance, in font sizes
MIN_SPACE, SPACE = 0.09, 0.2
FONTS = ["C:/Windows/Fonts/arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", "/usr/share/fonts/liberation/LiberationSans-Regular.ttf"]

FALLBACK = ["C:/Windows/Fonts/YuGothM.ttc", "C:/Windows/Fonts/YuGothR.ttc", "C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/LeelawUI.ttf",
            "C:/Windows/Fonts/Nirmala.ttc", "C:/Windows/Fonts/Nirmala.ttf", "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/AppleSDGothicNeo.ttc", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def clean(text):
    """Lowercase without punctuation, as in the reference. Apostrophes and marks inside words stay."""
    text = text.lower().replace("’", "'").replace("‘", "'").replace("`", "'")
    text = re.sub(r"(?<!\w)[^\w\s'&$%#+]+|[^\w\s'&$%#+]+(?!\w)", "", text)
    return text if re.search(r"[\w&$%#+]", text) else ""


def stages(word, tidy):
    """[(time, text so far)]: one stage for a normal word, one per piece for a split one (di, dicio, diciotto)."""
    out, so_far = [], ""
    for part in word.get("parts") or [word]:
        so_far += part["text"]
        text = tidy(so_far)
        if text and (not out or text != out[-1][1]):
            out.append((part["start"], text))
    return out


class Theme:
    def __init__(self, timing, variant, case, image, options):
        self.o = {**OPTIONS, **options}
        self.color = (0, 0, 0) if variant in ("white", "green") else (255, 255, 255)
        self.duration = timing["duration"]
        self.scale = 4     # glyphs are drawn larger, then reduced, so the squeeze stays clean
        path = self.o["font"] or next((f for f in FONTS if Path(f).exists()), None)
        if not path or not Path(path).exists():
            raise ValueError("brat needs Arial or Liberation Sans, or --set font=PATH")
        self.font = ImageFont.truetype(str(path), int(self.o["size"] * 2))
        if not self.o["font"]:   # another alphabet: take the installed font that covers most of it
            needed = {c for line in timing["lines"] for w in line["words"] for c in w["text"].lower() if c.isalpha()}
            for other in FALLBACK:
                lost = self.absent(needed)
                if not lost:
                    break
                try:
                    candidate = ImageFont.truetype(other, int(self.o["size"] * 2))
                except OSError:
                    continue
                if len(self.absent(needed, candidate)) < len(lost):
                    self.font = candidate
        if variant == "image":
            if not image:
                raise ValueError("the brat 'image' variant needs --image (png, jpg, webp...)")
            self.background = self.cover(image)
        else:
            self.background = Image.new("RGB", (W, H), PLAIN[variant])
        self.cards = self.build(timing["lines"], case)
        self.missing = self.uncovered()

    # ---------- phrases ----------
    def build(self, lines, case):
        groups, row = [], None
        for line in lines:
            words = []
            for w in line["words"]:
                text = clean(w["text"]) if case == "lower" else w["text"]
                if text:
                    words.append({"text": text, "raw": w["text"], "stages": stages(w, clean if case == "lower" else str), "start": w["start"], "end": w["end"],
                                  "joined": w.get("joined", False)})
            if not words:
                continue
            own = line["backing"] and line.get("row") is not None and line.get("row") == row and len(words) <= 2
            row = line.get("row")
            if groups and own and len(self.wrap(groups[-1] + words)) <= self.o["rows"]:
                groups[-1] += words   # a short ad-lib stays with the line it answers
                continue
            if groups:
                last = max(w["start"] for w in groups[-1])
                tiny = min(len(words), len(groups[-1])) <= 2
                # sung over each other: they share a block, so no word is lost. Tiny ad-libs join too, or they would flash
                if words[0]["start"] < last or (tiny and words[0]["start"] < last + 0.3 and
                                                len(self.wrap(groups[-1] + words)) <= self.o["rows"]):
                    groups[-1] += words
                    continue
            groups.append(words)
        cards = [self.layout(part) for group in groups for part in self.split(group)]
        for card, after in zip(cards, cards[1:] + [None]):
            following = after["start"] if after else self.duration + 1
            stop = card["sung"] + self.o["linger"]
            card["stop"] = following if following - stop < 0.35 else stop
        return cards

    def split(self, words):
        """Cut a phrase that is too tall at its best pause or punctuation mark, near the middle."""
        if len(self.wrap(words)) <= self.o["rows"]:
            return [words]
        best = None
        for i in range(1, len(words)):
            if max(w["start"] for w in words[:i]) > min(w["start"] for w in words[i:]):
                continue
            pause = min(max(0.0, words[i]["start"] - words[i - 1]["end"]), 0.6)
            score = pause * 2 + (0.5 if re.search(r"[,.;:!?)]$", words[i - 1]["raw"]) else 0) - abs(i / len(words) - 0.5) * 2.2
            score -= 1.5 * words[i]["joined"]
            if best is None or score > best[0]:
                best = (score, i)
        return [words] if best is None else self.split(words[:best[1]]) + self.split(words[best[1]:])

    # ---------- layout ----------
    def width(self, text):
        return self.font.getlength(text) / 2 * self.o["squeeze"]

    def wrap(self, words):
        size, rows, used = self.o["size"], [], 0
        for w in words:
            wide = self.width(w["text"])
            if rows and used + MIN_SPACE * size + wide <= self.o["column"] * size:
                rows[-1].append(w)
                used += MIN_SPACE * size + wide
            else:
                rows.append([w])
                used = wide
        return rows

    def layout(self, words):
        size, rows = self.o["size"], self.wrap(words)
        wide = [sum(self.width(w["text"]) for w in row) for row in rows]
        natural = [min(x + SPACE * size * (len(row) - 1), max(self.o["column"] * size, x)) for x, row in zip(wide, rows)]
        block = max(natural)
        fit = min(1.0, W * 0.9 / block, H * 0.88 / (len(rows) * PITCH * size))
        left = (W - block * fit) / 2
        top = H / 2 - (len(rows) - 1) * PITCH * size * fit / 2 + 0.27 * size * fit   # first baseline
        placed = []
        for r, (row, x_wide) in enumerate(zip(rows, wide)):
            gap, x = (block - x_wide) / max(1, len(row) - 1), 0.0
            if len(rows) == 1:
                gap = (natural[0] - x_wide) / max(1, len(row) - 1)
            for w in row:
                placed.append((w["stages"], left + x * fit, top + r * PITCH * size * fit))
                x += self.width(w["text"]) + gap
        return {"start": min(w["start"] for w in words), "sung": max(w["end"] for w in words), "fit": fit, "words": placed,
                "text": " ".join(w["text"] for w in words)}

    # ---------- drawing ----------
    def cover(self, path):
        img = ImageOps.exif_transpose(Image.open(path)).convert("RGBA")
        img = Image.alpha_composite(Image.new("RGBA", img.size, (0, 0, 0, 255)), img).convert("RGB")
        k = max(W / img.width, H / img.height)
        img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
        x, y = (img.width - W) // 2, (img.height - H) // 2
        img = img.crop((x, y, x + W, y + H))
        if self.o["image_blur"]:
            img = img.filter(ImageFilter.GaussianBlur(self.o["image_blur"]))
        # darken just enough: bright spots behind the text decide
        a = np.asarray(img, np.float32) / 255
        lum = lambda k: np.quantile(((a[90:990, 480:1440] * k) ** 2.2) @ np.array([0.2126, 0.7152, 0.0722]), 0.96)
        k = 0.85
        while k > 0.1 and 1.05 / (lum(k) + 0.05) < self.o["contrast"]:
            k -= 0.02
        return Image.fromarray((a * k * 255).astype(np.uint8))

    def key(self, t):
        for i, card in enumerate(self.cards):
            if card["start"] <= t < card["stop"]:
                return i, tuple(sum(s <= t for s, _ in steps) for steps, *_ in card["words"])
        return None

    def frame(self, key):
        img = self.background.copy()
        if key is None:
            return img
        card, k = self.cards[key[0]], 2
        size = self.o["size"] * card["fit"]
        font = self.font.font_variant(size=max(4, round(size * self.scale)))
        mask = Image.new("L", (W * k, H * k), 0)
        for shown, (steps, x, y) in zip(key[1], card["words"]):
            if not shown:
                continue
            text = steps[shown - 1][1]
            x0, y0, x1, y1 = font.getbbox(text, anchor="ls")
            pad = self.scale * 4
            glyphs = Image.new("L", (x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), 0)
            ImageDraw.Draw(glyphs).text((pad - x0, pad - y0), text, font=font, fill=255, anchor="ls")
            sx, sy = k / self.scale * self.o["squeeze"], k / self.scale
            glyphs = glyphs.resize((max(1, round(glyphs.width * sx)), max(1, round(glyphs.height * sy))), Image.LANCZOS)
            at = (round(x * k + (x0 - pad) * sx), round(y * k + (y0 - pad) * sy))
            mask.paste(255, (at[0], at[1], at[0] + glyphs.width, at[1] + glyphs.height), glyphs)
        mask = mask.resize((W, H), Image.LANCZOS)
        if self.o["soft"]:
            mask = mask.filter(ImageFilter.GaussianBlur(self.o["soft"]))
        img.paste(self.color, (0, 0), mask)
        return img

    # ---------- checks ----------
    def uncovered(self):
        """Characters the font has no glyph for."""
        return self.absent({c for card in self.cards for c in card["text"] if not c.isspace()})

    def absent(self, chars, font=None):
        font = font or self.font
        blank = bytes(font.getmask("\U0010ffff"))
        return sorted(c for c in chars if bytes(font.getmask(c)) == blank)

    def moments(self):
        return [(max(w[0][-1][0] for w in c["words"]) + 0.02, f"{c['start']:.2f}-{c['stop']:.2f}") for c in self.cards]
