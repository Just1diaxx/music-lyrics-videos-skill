"""Read lyrics in any common format into one shape.

parse(path) -> (level, lines)   level is "word", "line" or "plain"
line = {"text", "start", "end", "backing", "words": [{"text", "start", "end"}]}   (times in seconds or None)
"right": True marks the second singer of a duet, when the file says who sings (ttml).
A word timed in pieces (Di|cio|tto) also has "parts": [{"text", "start", "end"}], which join to its text.
"""
import html
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

STAMP = r"(\d+):(\d{1,2})(?:[.:](\d{1,3}))?"
LINE_TAG = re.compile(r"\s*\[" + STAMP + r"\]")
WORD_TAG = re.compile(r"[<\[]" + STAMP + r"[>\]]")
META_TAG = re.compile(r"\s*\[([a-zA-Z#]+):(.*)\]\s*$")
SECTION = re.compile(r"\s*\[[^\]]*\]\s*$|\s*\((?:chorus|verse|bridge|intro|outro|hook|refrain)[^)]*\)\s*$", re.I)
UNKNOWN = re.compile(r"\*{2,}|\[\?\]|_{2,}")
CUE = re.compile(r"((?:\d+:)?\d+:\d+[.,]\d+)\s*-->\s*((?:\d+:)?\d+:\d+[.,]\d+)")


COMMON = {   # frequent words that set a language apart from its neighbours
    "en": "the and you i'm it's my me is that of to in on we don't with your this what for be when all just",
    "it": "che non di il la sono è mi ti per con una un ho come più della nel gli questo quando mio sei cosa anche",
    "es": "que no de el la y en los las es por con una un mi te se lo como más pero cuando tú yo eres muy",
    "fr": "je tu les des est et dans pas que le la une un j'ai c'est mon pour sur moi toi qui avec suis ça",
    "pt": "que não de o a eu você é em um uma com meu pra mais se os na no por quando tá minha",
    "de": "ich du und die der das nicht ist ein eine mir mich dich wir auf mit für es zu den wenn bin",
}


SCRIPTS = {"ja": "[\u3040-\u30ff]", "ko": "[\uac00-\ud7a3]", "th": "[\u0e00-\u0e7f]", "el": "[\u0370-\u03ff]", "he": "[\u0590-\u05ff]",
           "zh": "[\u4e00-\u9fff]"}   # alphabets that name their language; kana comes before the Chinese characters it is mixed with


def guess_language(lines):
    """Two letters when the alphabet or the words clearly point to one language, else None."""
    text = "".join(line["text"] for line in lines)
    for lang, letters in SCRIPTS.items():
        if len(re.findall(letters, text)) >= 0.15 * sum(c.isalpha() for c in text) > 0:
            return lang
    words = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", " ".join(line["text"] for line in lines).lower().replace("’", "'"))
    score = sorted(((sum(w in set(common.split()) for w in words), lang) for lang, common in COMMON.items()), reverse=True)
    return score[0][1] if score[0][0] >= 8 and score[0][0] >= 1.3 * score[1][0] else None


def read_text(path):
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")


def clock(text):
    """'1:02:03.4', '02:03,4', '3.4s', '500ms' or '3.4' to seconds."""
    text = text.strip().replace(",", ".")
    if text.endswith("ms"):
        return float(text[:-2]) / 1000
    total = 0.0
    for part in text.rstrip("s").split(":"):
        total = total * 60 + float(part)
    return total


def stamp(m):
    return int(m[1]) * 60 + int(m[2]) + (float("0." + m[3]) if m[3] else 0.0)


def make_line(words, start=None, end=None, backing=False):
    words = [w for w in words if w["text"].strip()]
    return {"text": " ".join(w["text"] for w in words), "start": start, "end": end, "backing": backing, "words": words}


def extend(word, text, start, end):
    """Add a timed piece to a word."""
    if start is not None and word["start"] is not None:
        word.setdefault("parts", [{k: word[k] for k in ("text", "start", "end")}]).append({"text": text, "start": start, "end": end})
    elif "parts" in word:
        word["parts"][-1]["text"] += text
    word["text"] += text
    if end is not None:
        word["end"] = end
        if word["start"] is None:
            word["start"] = start


def bracketed(words):
    """Runs of word positions that are in (parentheses): how lyrics without markup write background vocals."""
    runs, depth = [], 0
    if sum(w["text"].count("(") - w["text"].count(")") for w in words):
        return runs   # an unclosed bracket does not say where the backing ends
    for i, w in enumerate(words):
        if w["text"].startswith("("):
            if not depth:
                runs.append([])
        if depth or w["text"].startswith("("):
            runs[-1].append(i)
            depth = max(0, depth + w["text"].count("(") - w["text"].count(")"))
    return runs


def hide_covered_backing(lines, breath=0.25, touch=0.1):
    """Drop each background phrase that is sung while a main singer is singing. Only the timings decide.

    Singing lasts through gaps up to `breath` s between main words. A phrase is covered when one of its words starts
    during the singing, give or take `touch` s. A last note that only rings into the next line does not count.
    """
    sung = []
    main = [w for line in lines if not line["backing"] for w in line["words"]]
    for start, end in sorted((p["start"], p["end"]) for w in main for p in w.get("parts", [w])):
        if sung and start - sung[-1][1] <= breath:
            sung[-1][1] = max(sung[-1][1], end)
        else:
            sung.append([start, end])
    return [line for line in lines if not line["backing"] or
            not any(a - touch < w["start"] < b - touch for w in line["words"] for a, b in sung)]


def drop_doubled(lines, together=0.3):
    """Two voices on the same words at the same time are one phrase: keep the longer line, the main one when equal.

    The same words sung again later, as an echo or a repeat, are not doubled and stay.
    """
    def sung(line):
        return [(re.sub(r"[^\w]", "", w["text"].lower()), w["start"]) for w in line["words"] if re.search(r"\w", w["text"])]

    def inside(short, long):
        return any(all(a[0] == b[0] and abs(a[1] - b[1]) <= together for a, b in zip(short, long[i:]))
                   for i in range(len(long) - len(short) + 1))

    kept = []
    for line in sorted(lines, key=lambda line: (-len(sung(line)), line["backing"])):
        if not any(inside(sung(line), sung(other)) for other in kept):
            kept.append(line)
    return [line for line in lines if any(line is k for k in kept)]


def drop_unknown(lines):
    """Leave out *** , [?] and ___ : a beep or a word nobody understood. A partly censored word (f***) stays."""
    out = []
    for line in lines:
        words = [w for w in line["words"] if re.search(r"\w", w["text"].replace("_", "")) or not UNKNOWN.search(w["text"])]
        if words:
            out.append({**line, "words": words, "text": " ".join(w["text"] for w in words)})
    return out


def space_brackets(text):
    """"forte(Forte)" is two words."""
    return re.sub(r"(?<=[^\s(])(?=\()|(?<=\))(?=\w)", " ", text)


def untimed(text):
    text = space_brackets(text)
    return [{"text": w, "start": None, "end": None} for w in text.split()]


def parse(path):
    text = read_text(path).replace("（", "(").replace("）", ")")   # the wide brackets of Asian keyboards
    suffix = Path(path).suffix.lower()
    if suffix == ".json":
        data = json.loads(text)
        return data.get("level", "word"), data["lines"]
    if suffix in (".ttml", ".xml") or re.match(r"\s*(<\?xml.*?>\s*)?<tt\b", text, re.S):
        lines = parse_ttml(text)
    elif CUE.search(text):
        lines = parse_cues(text)
    elif any(LINE_TAG.match(row) for row in text.splitlines()):
        lines = parse_lrc(text)
    else:
        lines = [make_line(untimed(row)) for row in text.splitlines() if row.strip() and not SECTION.match(row)]
    lines = [line for line in lines if line["words"]]
    if not lines:
        raise SystemExit(f"no lyrics found in {path}")
    if any(line["start"] is None for line in lines):
        for line in lines:  # partly timed is treated as untimed
            line["start"] = line["end"] = None
            for w in line["words"]:
                w["start"] = w["end"] = None
                w.pop("parts", None)
        return "plain", lines
    lines.sort(key=lambda line: line["start"])
    for line in lines:   # word timing: every word and line has an end
        words = line["words"]
        if all(w["start"] is not None for w in words):
            for k, w in enumerate(words):
                if w["end"] is None:
                    w["end"] = words[k + 1]["start"] if k + 1 < len(words) else w["start"] + 0.6
            line["end"] = max(w["end"] for w in words)
    return ("word" if all(w["start"] is not None for line in lines for w in line["words"]) else "line"), lines


# ---------- TTML (Apple Music style, word or line timed) ----------
def local(tag):
    return tag.rsplit("}", 1)[-1]


def attr(node, name):
    return next((v for k, v in node.attrib.items() if local(k) == name), None)


def parse_ttml(text):
    lines, root = [], ET.fromstring(text.encode("utf-8"))
    shared = next((attr(n, "agent") for n in root.iter() if local(n.tag) == "body"), None)
    for row, p in enumerate(n for n in root.iter() if local(n.tag) == "p"):
        main, backing = [], []   # (text, start, end); spans that touch without a space are syllables of one word

        def walk(node, sink):
            if node.text:
                add(sink, node.text, node)
            for child in node:
                role = attr(child, "role") or ""
                if local(child.tag) == "br":
                    sink.append((" ", None, None))
                elif role == "x-bg":
                    walk(child, backing)
                elif not role.startswith(("x-translation", "x-roman")):
                    walk(child, sink)
                if child.tail:
                    add(sink, child.tail, None)

        def add(sink, chunk, node):
            timed = node is not None and local(node.tag) == "span" and attr(node, "begin")
            begin, end = (clock(attr(node, "begin")), clock(attr(node, "end") or attr(node, "begin"))) if timed else (None, None)
            sink.append((chunk, begin, end))

        walk(p, main)
        begin, end = attr(p, "begin"), attr(p, "end")
        begin, end = clock(begin) if begin else None, clock(end) if end else None
        main_words, phrases = join_syllables(main), []
        for w in join_syllables(backing):   # every bracket is a phrase of its own
            if not phrases or w["text"].startswith("("):
                phrases.append([])
            phrases[-1].append(w)
        for words, is_backing in [(main_words, False), *((phrase, True) for phrase in phrases)]:
            if not words:
                continue
            timed = all(w["start"] is not None for w in words)
            lines.append(make_line(words, words[0]["start"] if timed else begin,
                                   max(w["end"] for w in words) if timed else end, is_backing))
            lines[-1]["row"] = row   # which <p> it came from
            if (attr(p, "agent") or shared) in ("v2", "v2000"):   # the ids Apple Music gives a second singer
                lines[-1]["right"] = True
    return lines


def join_syllables(chunks):
    words, open_word = [], False
    for chunk, begin, end in chunks:
        if begin is None:
            chunk = space_brackets(chunk)
        for part in re.findall(r"\s+|\S+", chunk):
            if part.isspace():
                open_word = False
            elif open_word and not part.startswith("(") and not (words[-1]["text"].endswith(")") and part[0].isalnum()):
                extend(words[-1], part, begin, end)
            else:
                words.append({"text": part, "start": begin, "end": end})
                open_word = True
    return words


# ---------- LRC, plain or with <mm:ss.xx> word tags ----------
def tagged_words(row, tags, start):
    words, open_word = [], False
    if row[:tags[0].start()].strip():
        words.append({"text": row[:tags[0].start()].strip(), "start": start, "end": stamp(tags[0])})
    for i, tag in enumerate(tags):
        chunk = row[tag.end():tags[i + 1].start() if i + 1 < len(tags) else len(row)]
        begin, end = stamp(tag), stamp(tags[i + 1]) if i + 1 < len(tags) else None
        if not chunk.strip():
            open_word = open_word and not chunk
            continue
        if open_word and not chunk[0].isspace():
            extend(words[-1], chunk.strip(), begin, end)
        else:
            words.append({"text": chunk.strip(), "start": begin, "end": end})
        open_word = not chunk[-1].isspace()
    return words


def parse_lrc(text):
    offset, lines, stops = 0.0, [], []
    for row in text.splitlines():
        meta = META_TAG.match(row)
        if meta:
            if meta[1].lower() == "bg" and lines:   # background vocals of the line before
                tags = list(WORD_TAG.finditer(meta[2]))
                words = tagged_words(meta[2], tags, stamp(tags[0])) if tags else untimed(meta[2])
                if words:
                    lines.append(make_line(words, words[0]["start"] if tags else lines[-1]["start"], backing=True))
            if meta[1].lower() == "offset" and re.fullmatch(r"\s*[+-]?\d+\s*", meta[2]):
                offset = int(meta[2]) / 1000
            continue
        starts = []
        while (m := LINE_TAG.match(row)):
            starts.append(stamp(m))
            row = row[m.end():]
        if not starts:
            continue
        tags = list(WORD_TAG.finditer(row))
        plain = WORD_TAG.sub("", row).strip()
        if not plain:
            stops += starts
            continue
        for start in starts:
            words = tagged_words(row, tags, start) if tags and len(starts) == 1 else untimed(plain)
            lines.append(make_line(words, start))
    lines.sort(key=lambda line: line["start"])
    for i, line in enumerate(lines):  # an empty timed row ends the line before it
        after = lines[i + 1]["start"] if i + 1 < len(lines) else float("inf")
        line["end"] = min([s for s in stops if line["start"] < s <= after], default=None)
        if line["words"][-1]["end"] is None and line["words"][-1]["start"] is not None:
            last = line["words"][-1]
            last["end"] = min(line["end"] or float("inf"), after, last["start"] + 0.6)
    for line in lines:  # positive LRC offset means "show earlier"
        for item in [line, *line["words"], *(p for w in line["words"] for p in w.get("parts", []))]:
            for key in ("start", "end"):
                if item[key] is not None:
                    item[key] = max(0.0, item[key] - offset)
    return lines


# ---------- SRT and VTT ----------
def parse_cues(text):
    lines = []
    for block in re.split(r"\r?\n\s*\r?\n", text):
        m = CUE.search(block)
        if m:
            body = block[m.end():].split("\n", 1)
            body = body[1] if len(body) > 1 else ""
            begin, end = clock(m[1]), clock(m[2])
            chunks = re.split(r"<((?:\d+:)?\d+:\d+\.\d+)>", body)   # text, time, text, time, text...
            text = lambda s: html.unescape(re.sub(r"<[^>]*>", "", s))
            if len(chunks) > 1:
                timed = ([(text(chunks[0]), begin)] if text(chunks[0]).strip() else []) + \
                        [(text(c), clock(t)) for t, c in zip(chunks[1::2], chunks[2::2]) if text(c).strip()]
                stops = [t for _, t in timed[1:]] + [end]
                lines.append(make_line(join_syllables([(c, t, stop) for (c, t), stop in zip(timed, stops)]), begin, end))
            else:
                lines.append(make_line(untimed(text(body)), begin, end))
    return lines
