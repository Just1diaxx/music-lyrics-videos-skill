"""What a viewer would notice, found before rendering. Works for every theme."""
import json
import re
import subprocess

import lyrics


def report(theme, lines, hidden, source_level):
    """Lines of text: problems to look at, then facts to tell the user."""
    out = []
    moments = theme.moments()
    spans = [tuple(float(x) for x in label.split("-")[:2]) for _, label in moments if re.fullmatch(r"[\d.]+-[\d.]+", label)]
    for (_, label), (a, b) in zip(moments, spans):
        if b - a < 0.45:
            out.append(f"LOOK {label}: on screen for only {b - a:.2f}s")
    for (_, label), (a, b), (t, _) in zip(moments, spans, moments):
        if 0.45 <= b - a and b - t < 0.1:
            out.append(f"LOOK {label}: the last word appears as the phrase leaves")
    if getattr(theme, "missing", None):
        out.append(f"LOOK the font has no glyph for: {' '.join(theme.missing)} (use --set font=PATH)")
    out += getattr(theme, "notes", [])
    blanks = [f"{w['start']:.1f}s" for line in lines for w in line["words"] if lyrics.UNKNOWN.search(w["text"])]
    if blanks and not getattr(theme, "exact", False):
        out.append(f"TELL censored or unknown words, left out, or shown as far as written: {', '.join(blanks)}")
    starts = sorted((line["start"], line["end"]) for line in lines)
    gaps, at = [], 0.0
    for a, b in starts:
        if a - at > 12:
            gaps.append(f"{at:.0f}-{a:.0f}s")
        at = max(at, b)
    if theme.duration - at > 12:
        gaps.append(f"{at:.0f}-{theme.duration:.0f}s")
    if gaps:
        out.append(f"TELL no lyrics on screen at: {', '.join(gaps)}")
    if hidden:
        out.append(f"TELL {hidden} background phrases hidden because a main singer is singing")
    weak = [line for line in lines if source_level == "plain" and line.get("heard", 1) < 0.34]
    if weak:
        out.append("TELL times are estimates for: " + "; ".join(f"{line['start']:.1f}s {line['text'][:40]}" for line in weak))
    return out


def video(path, duration):
    """Raise when the finished file is not what was asked for."""
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,duration", "-of", "json",
                                      str(path)], capture_output=True, text=True, check=True).stdout)["streams"]
    v = next((s for s in info if s["codec_type"] == "video"), None)
    a = next((s for s in info if s["codec_type"] == "audio"), None)
    if not v or not a:
        raise SystemExit(f"the video is missing its {'picture' if not v else 'sound'}: {path}")
    if (v["width"], v["height"]) != (1920, 1080) or any(abs(float(s["duration"]) - duration) > 0.2 for s in (v, a)):
        raise SystemExit(f"unexpected result: {v['width']}x{v['height']}, picture {v['duration']}s, sound {a['duration']}s, wanted {duration:.2f}s")
    return f"checked: 1920x1080, {duration:.1f}s, picture and sound equally long"
