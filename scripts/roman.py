"""Show non-Latin lyrics in Latin letters. Timing is always made on the original script; only what is drawn changes.

sheet(lines, path)   writes one row per different phrase:   君|の| 名前 => ?|?| ?
apply(lines, path)   puts the filled rows on screen:        君|の| 名前 => kimi| no| namae

"|" separates the timed pieces: a row keeps as many as it came with. A space starts a new word, wherever it is.
"""
import copy
import unicodedata
from pathlib import Path

import lyrics

ARROW = " => "


def foreign(text):
    """Letters that are not Latin."""
    return [c for c in unicodedata.normalize("NFKC", text) if c.isalpha() and "LATIN" not in (name := unicodedata.name(c, ""))
            and not name.startswith("MODIFIER LETTER")]


def needed(lines):
    return any(foreign(line["text"]) for line in lines)


def timed(line):
    """[(piece, start, end)], where a piece that opens a word has a space before it."""
    out = []
    for w in line["words"]:
        for k, p in enumerate(w.get("parts") or [w]):
            out.append(((" " if out and not k else "") + p["text"].strip().replace("|", "¦"), p["start"], p["end"]))
    return out


def label(line):
    return "|".join(text for text, _, _ in timed(line))


def read(path):
    rows = {}
    for row in lyrics.read_text(path).splitlines():
        if ARROW in row and not row.startswith("#"):
            left, right = row.split(ARROW, 1)
            rows[left.strip()] = right
    return rows


def sheet(lines, path):
    """Rows already filled in an earlier sheet are kept. Returns how many rows are left to fill."""
    old = read(path) if Path(path).exists() else {}
    rows = {}
    for line in lines:
        if foreign(line["text"]) and label(line) not in rows:
            blank = "|".join((" " if t[0] == " " else "") + "?" if foreign(t) else t for t, _, _ in timed(line))
            rows[label(line)] = old.get(label(line), blank)
    head = "# Replace every ? with Latin letters. Keep the number of | in each row; a space starts a new word.\n"
    Path(path).write_text(head + "".join(f"{left}{ARROW}{right}\n" for left, right in rows.items()), encoding="utf-8", newline="\n")
    return sum(bool(problem(left, right)) for left, right in rows.items())


def problem(left, right):
    a, b = left.split("|"), right.split("|")
    if len(a) != len(b):
        return f"{len(a)} pieces became {len(b)}"
    if any(y.strip() == "?" and foreign(x) for x, y in zip(a, b)) or not right.strip():
        return "not filled in"
    if foreign(right):
        return f"still has {' '.join(dict.fromkeys(foreign(right)))}"
    return None


def apply(lines, path):
    """The same lines and times with the Latin text of the sheet. Raises ValueError naming every row to correct."""
    rows, out, wrong = read(path), [], {}
    for line in lines:
        key = label(line)
        if not foreign(line["text"]):
            out.append(line)
            continue
        trouble = problem(key, rows[key]) if key in rows else "not in the sheet"
        if trouble:
            wrong[key] = trouble
            continue
        chunks, inside = [], []
        for (_, start, end), text in zip(timed(line), rows[key].split("|")):
            size, at = max(1, len("".join(text.split()))), start
            if text[:1].isspace():
                chunks.append((" ", None, None))
            for n, word in enumerate(text.split()):   # one timed piece can hold several words: they share its time by length
                if n:
                    chunks.append((" ", None, None))
                if n and n + 1 == len(text.split()):   # a short last word (ga, ni) still needs time to be read
                    at = max(chunks[-2][1], min(at, end - min(0.25, 0.4 * (end - start))))
                until = at + (end - start) * len(word) / size
                chunks.append((word, at, min(until, end) if n else until))
                inside += [at] if n else []
                at = until
            if text[-1:].isspace():
                chunks.append((" ", None, None))
        words = lyrics.join_syllables(chunks)
        for w in words:
            if w["start"] in inside:
                w["joined"] = True   # one word of the original with the one before it: a theme should not part them
        out.append({**copy.copy(line), "words": words, "text": " ".join(w["text"] for w in words)})
    if wrong:
        raise ValueError(f"romanization sheet {path}:\n" + "\n".join(f"  {key}: {why}" for key, why in wrong.items()))
    return out
