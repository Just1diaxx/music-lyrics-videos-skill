"""Save timed lyrics as a word-synced file, in the format they came in when that format can hold word timings.

ttml -> ttml (the original file with word timings added)    lrc -> lrc with <mm:ss.xx> word tags    vtt -> vtt with word tags
txt, srt and anything else -> ttml
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import lyrics

TT, TTM, ITUNES = "http://www.w3.org/ns/ttml", "http://www.w3.org/ns/ttml#metadata", "http://music.apple.com/lyric-ttml-internal"


def clock(t, digits=3, hours=False):
    unit = 10 ** digits
    n = round(t * unit)
    head = f"{n // (3600 * unit):02}:{n // (60 * unit) % 60:02}" if hours else f"{n // (60 * unit):02}"
    return f"{head}:{n // unit % 60:02}.{n % unit:0{digits}}"


def pieces(line):
    """[(text, start, end, ends a word)]"""
    out = []
    for w in line["words"]:
        parts = w.get("parts") or [w]
        out += [(p["text"], p["start"], p["end"], p is parts[-1]) for p in parts]
    return out


# ---------- ttml ----------
def add_words(parent, line):
    spans = pieces(line)
    for i, (text, start, end, last) in enumerate(spans):
        span = ET.SubElement(parent, f"{{{TT}}}span", {"begin": clock(start), "end": clock(end)})
        span.text = text
        span.tail = " " if last and i + 1 < len(spans) else None


def fill(p, group):
    p.set("begin", clock(min(line["start"] for line in group)))
    p.set("end", clock(max(line["end"] for line in group)))
    for line in group:
        if line["backing"]:
            add_words(ET.SubElement(p, f"{{{TT}}}span", {f"{{{TTM}}}role": "x-bg"}), line)
        else:
            add_words(p, line)


def to_ttml(timing, source_text):
    ET.register_namespace("", TT)
    ET.register_namespace("ttm", TTM)
    ET.register_namespace("itunes", ITUNES)
    rows = {}
    for line in timing["lines"]:
        rows.setdefault(line.get("row", ("new", len(rows))), []).append(line)
    if source_text:
        for prefix, uri in re.findall(r'xmlns:([A-Za-z][\w.-]*)="([^"]+)"', source_text):
            if not re.fullmatch(r"ns\d+", prefix) and uri not in (TT, TTM, ITUNES):
                ET.register_namespace(prefix, uri)
        root = ET.fromstring(source_text.encode("utf-8"))
        for i, p in enumerate(n for n in list(root.iter()) if lyrics.local(n.tag) == "p"):
            if i not in rows:
                continue
            keep = [c for c in p if (lyrics.attr(c, "role") or "").startswith(("x-translation", "x-roman"))]
            for child in list(p):
                p.remove(child)
            p.text = None
            fill(p, sorted(rows[i], key=lambda line: (line["backing"], line["start"])))
            for child in keep:
                child.tail = None
                p.append(child)
        body = next((n for n in root if lyrics.local(n.tag) == "body"), None)
        for node in ([body, *body] if body is not None else []):   # old block times would no longer fit
            times = [lyrics.clock(p.get(k)) for p in node.iter() if lyrics.local(p.tag) == "p" for k in ("begin", "end") if p.get(k)]
            if times and node.get("begin"):
                node.set("begin", clock(min(times)))
                node.set("end", clock(max(times)))
    else:
        root = ET.Element(f"{{{TT}}}tt")
        if timing.get("language"):
            root.set("{http://www.w3.org/XML/1998/namespace}lang", timing["language"])
        ET.SubElement(root, f"{{{TT}}}head")
        body = ET.SubElement(root, f"{{{TT}}}body", {"dur": clock(timing["duration"])})
        div = ET.SubElement(body, f"{{{TT}}}div")
        for group in rows.values():
            fill(ET.SubElement(div, f"{{{TT}}}p"), group)
    root.set(f"{{{ITUNES}}}timing", "Word")
    return ET.tostring(root, encoding="unicode") + "\n"


# ---------- lrc and vtt ----------
def tagged(line, stamp):
    out = "".join(f"<{stamp(start)}>{text}{' ' if last else ''}" for text, start, _, last in pieces(line)).rstrip()
    return out


def to_lrc(timing, source_text):
    head = [row for row in source_text.splitlines() if (m := lyrics.META_TAG.match(row)) and m[1].lower() != "offset"]
    stamp = lambda t: clock(t, 2)
    rows = []
    for line in timing["lines"]:
        body = f"{tagged(line, stamp)}<{stamp(line['end'])}>"
        rows.append(f"[bg:{body}]" if line["backing"] else f"[{stamp(line['start'])}]{body}")
    return "\n".join(head + rows) + "\n"


def to_vtt(timing, source_text):
    stamp = lambda t: clock(t, 3, hours=True)
    escape = lambda text: text.replace("&", "&amp;").replace("<", "&lt;")
    cues = []
    for line in timing["lines"]:
        safe = {**line, "words": [{**w, "text": escape(w["text"])} for w in line["words"]]}
        cues.append(f"{stamp(line['start'])} --> {stamp(line['end'])}\n{tagged(safe, stamp)}\n")
    return "WEBVTT\n\n" + "\n".join(cues)


WRITERS = {".ttml": to_ttml, ".lrc": to_lrc, ".vtt": to_vtt}


def save(timing, source, target=None):
    """Write next to the user's lyrics. The original, and any different earlier file, is never overwritten."""
    source = Path(source)
    suffix = source.suffix.lower() if source.suffix.lower() in WRITERS else ".ttml"
    same = suffix == source.suffix.lower()
    text = WRITERS[suffix](timing, lyrics.read_text(source) if same else "")
    if target is None:
        n = 1
        while True:
            target = source.with_name(f"{source.stem}.synced{'' if n == 1 else f'-{n}'}{suffix}")
            if not target.exists() or target.read_text(encoding="utf-8") == text:
                break
            n += 1
    Path(target).write_text(text, encoding="utf-8", newline="\n")
    return Path(target)
