"""Time the lyrics against the audio, whatever they came with.

word  the offset is measured against what is heard and corrected when the file is early or late
line  same check, then the words inside each line are timed
plain every word is timed from the audio
"""
import difflib
import hashlib
import json
import re
import statistics
import subprocess
import unicodedata

import numpy as np

import models
from lyrics import bracketed

RATE = 16000
MIN_OFFSET = 0.15   # below this, the lyric file is more precise than the measurement


def load_audio(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def norm(word):
    word = unicodedata.normalize("NFKD", word.lower())
    return re.sub(r"[^\w]", "", "".join(c for c in word if not unicodedata.combining(c)))


# ---------- languages written without spaces ----------
DENSE = {"ja", "zh", "yue", "th", "lo", "km", "my"}   # Whisper hears these a character or two at a time, not in words


def letters(text):
    """Length of a word in Latin letters: one Asian character is sung for longer than one letter."""
    return sum(3.5 if "\u4e00" <= c <= "\u9fff" else 2 if "\u3040" <= c <= "\u30ff" else 1 for c in norm(text))


def regroup(texts, heard):
    """Join what was heard in single characters into the words of the lyrics, wherever most of a word was heard."""
    def signs(text):   # both kinds of kana are the same sound
        return [chr(ord(c) - 0x60) if "\u30a1" <= c <= "\u30f6" else c for c in norm(text)]

    mine = [(c, n) for n, text in enumerate(texts) for c in signs(text)]
    ear = []
    for k, (text, start, end) in enumerate(heard):
        chars = signs(text)
        ear += [(c, start + (end - start) * i / len(chars), start + (end - start) * (i + 1) / len(chars), k) for i, c in enumerate(chars)]
    pairs = match([c for c, _ in mine], ear)
    where = {}
    for i, (_, n) in enumerate(mine):
        where.setdefault(n, []).append(ear[pairs[i]] if i in pairs else None)
    out, used = [], set()
    for n, spots in where.items():
        hit = [s for s in spots if s]
        first = next((i for i, s in enumerate(spots) if s), 0)
        if len(hit) < 0.6 * len(spots) or first > len(spots) / 3 or hit[-1][2] - hit[0][1] > 1.5 + 0.5 * len(spots):
            continue
        start = max(hit[0][1], hit[0][2] - 0.4)       # a first character often begins inside the pause before it
        start -= first * min(0.15, (hit[-1][2] - start) / len(spots))
        out.append([texts[n], max(0.0, start), hit[-1][2]])
        used |= {s[3] for s in hit}
    return sorted(out + [w for k, w in enumerate(heard) if k not in used], key=lambda w: w[1])


# ---------- listening ----------
class Listener:
    def __init__(self, audio, model, language, cache):
        self.audio, self.name, self.language, self.cache = audio, model, language, cache
        self._model, self._encoded = None, {}

    @property
    def model(self):
        if self._model is None:
            from faster_whisper import WhisperModel
            models.require(self.name)
            self._model = WhisperModel(self.name, device="cpu", compute_type="int8", local_files_only=True)
        return self._model

    def heard(self):
        """[[word, start, end], ...] recognised in the song. Cached: this is the slow part."""
        song = hashlib.sha1(self.audio.tobytes()).hexdigest()[:12]
        self.cache.mkdir(parents=True, exist_ok=True)
        known = [json.loads(f.read_text(encoding="utf-8")) for f in self.cache.glob(f"heard_{song}_{self.name.replace('/', '-')}_*.json")]
        data = next((d for d in known if self.language in (None, d["language"])), None)
        if data is None:
            import ctranslate2
            ctranslate2.set_random_seed(1)   # same song, same result
            segments, info = self.model.transcribe(self.audio, language=self.language, word_timestamps=True,
                                                   condition_on_previous_text=False, language_detection_segments=4)
            data = {"language": info.language,
                    "words": [[w.word.strip(), float(w.start), float(w.end)] for s in segments for w in s.words]}
            file = self.cache / f"heard_{song}_{self.name.replace('/', '-')}_{info.language}.json"
            file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.language = data["language"]
        return [w for w in data["words"] if norm(w[0])]

    def again(self, start, end, text):
        """Listen to a short piece once more, with the lines expected there as a hint, or none."""
        song = hashlib.sha1(self.audio.tobytes()).hexdigest()[:12]
        ask = hashlib.sha1(f"{self.name}|{self.language}|{start:.2f}|{end:.2f}|{text}".encode()).hexdigest()[:10]
        file = self.cache / f"again_{song}_{ask}.json"
        if not file.exists():
            segments, _ = self.model.transcribe(self.audio[int(start * RATE):int(end * RATE)], language=self.language, word_timestamps=True,
                                                initial_prompt=text or None, condition_on_previous_text=False, temperature=0.0)
            words = [[w.word.strip(), float(w.start) + start, float(w.end) + start] for s in segments for w in s.words]
            file.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
        return [w for w in json.loads(file.read_text(encoding="utf-8")) if norm(w[0])]

    def window(self, start, end):
        """Encoded audio for start..end, cut from 30 s windows that are encoded once and shared. Returns (view, start, frames)."""
        import ctranslate2
        k = int(max(0.0, start) // 15)
        base = k * 15.0 if end <= k * 15 + 30 else max(0.0, start)
        if base not in self._encoded:
            clip = self.audio[int(base * RATE):int((base + 30) * RATE)]
            features = self.model.feature_extractor(np.pad(clip, (0, max(0, 30 * RATE - len(clip)))))[:, :3000]
            view = self.model.encode(features)
            if view.device != "cpu":
                view = view.to_device(ctranslate2.Device.cpu)
            self._encoded[base] = np.array(view)
        a, b = int((max(0.0, start) - base) * 50), min(1500, int(np.ceil((end - base) * 50)))
        return ctranslate2.StorageView.from_array(np.ascontiguousarray(self._encoded[base][:, a:b])), base + a / 50, b - a

    def force(self, words, start, end):
        """Times for known words sung somewhere in start..end (at most 30 s)."""
        from faster_whisper.tokenizer import Tokenizer
        end = min(end, len(self.audio) / RATE)
        if end - start < 0.1:
            return None
        model = self.model
        view, begin, frames = self.window(start, end)
        tok = Tokenizer(model.hf_tokenizer, True, task="transcribe", language=self.language)
        ids = [tok.encode(w if self.language in DENSE else " " + w) for w in words]
        found = model.model.align(view, tok.sot_sequence, [[i for w in ids for i in w]], frames * 2, median_filter_width=7)[0]
        first = {}
        for token, frame in found.alignments:
            first.setdefault(token, frame / 50)
        out, n = [], 0
        for w in ids:
            if n not in first:
                return None
            out.append((begin + first[n], begin + first.get(n + len(w), frames / 50)))
            n += len(w)
        return out


# ---------- matching lyric words to heard words ----------
def match(mine, heard, near=None):
    """{lyric index: heard index}, in order. Runs of matches beat scattered ones; near = expected times."""
    a, b = [norm(w) for w in mine], [norm(w[0]) for w in heard]
    n, m = len(a), len(b)
    gain = np.zeros((n, m))
    memo = {}
    for i in range(n):
        for j in range(m):
            if not a[i] or (near and abs(near[i] - heard[j][1]) > 8):
                continue
            pair = (a[i], b[j])
            if pair not in memo:
                sim = 1.0 if a[i] == b[j] else difflib.SequenceMatcher(None, *pair, autojunk=False).ratio()
                memo[pair] = sim * (0.4 + min(len(a[i]), 6) / 10) if sim >= 0.6 else 0.0
            gain[i, j] = memo[pair]
    best = np.zeros((n + 1, m + 1))
    run = np.full((n + 1, m + 1), -1e9)   # best score with i and j matched together
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if gain[i - 1, j - 1]:
                run[i, j] = gain[i - 1, j - 1] + max(best[i - 1, j - 1], run[i - 1, j - 1] + 0.5)
            best[i, j] = max(best[i - 1, j], best[i, j - 1], run[i, j])
    pairs, i, j, forced = {}, n, m, False
    while i and j:
        if forced or (run[i, j] == best[i, j] and gain[i - 1, j - 1]):
            pairs[i - 1] = j - 1
            forced = run[i - 1, j - 1] + 0.5 > best[i - 1, j - 1]
            i, j = i - 1, j - 1
        elif best[i - 1, j] == best[i, j]:
            i -= 1
        else:
            j -= 1
    return pairs


def exact(words, heard, pairs):
    return {i: j for i, j in pairs.items() if norm(words[i]) == norm(heard[j][0])}


# ---------- the three levels ----------
def measure_offset(lines, heard, level):
    """How late the audio is against the file: (seconds, spread, matches, (slope, start, spread) of the best straight line)."""
    if level == "word":
        items = [(w["text"], w["start"]) for line in lines for w in line["words"]]
    else:
        items = [(w["text"], line["start"] if k == 0 else None) for line in lines for k, w in enumerate(line["words"])]
    texts = [t for t, _ in items]
    pairs = exact(texts, heard, match(texts, heard))
    diffs = sorted((items[i][1], heard[j][1] - items[i][1]) for i, j in pairs.items() if items[i][1] is not None)
    if len(diffs) < 5:
        return 0.0, None, len(diffs), None
    mid = statistics.median(d for _, d in diffs)
    spread = statistics.median(abs(d - mid) for _, d in diffs)
    # an evenly faster or slower version: the median slope between far-apart words
    t, d = (np.array(x) for x in zip(*diffs))
    far = len(t) // 3
    slopes = (d[far:] - d[:-far]) / np.maximum(t[far:] - t[:-far], 1.0)
    slope = float(np.median(slopes)) if len(t) >= 20 and t[-1] - t[0] > 40 else 0.0
    base = float(np.median(d - slope * t))
    return mid, spread, len(diffs), (slope, base, float(np.median(abs(d - slope * t - base))))


def fit_sections(lines, heard, level):
    """An intro, verse or pause cut or added shifts everything after it. Move each part by what is heard around it."""
    firsts = [(w["text"], w["start"] if level == "word" else (line["start"] if k == 0 else None), n)
              for n, line in enumerate(lines) for k, w in enumerate(line["words"])]
    pairs = exact([t for t, _, _ in firsts], heard, match([t for t, _, _ in firsts], heard))
    points = sorted((firsts[i][1], heard[j][1] - firsts[i][1]) for i, j in pairs.items() if firsts[i][1] is not None)
    size = 15 if level == "word" else 5
    if len(points) < 2 * size:
        return 0
    t, d = (np.array(x) for x in zip(*points))
    moves = []
    for line in lines:
        k = int(np.searchsorted(t, line["start"]))
        # what is heard before and after the line: next to a cut, the side that agrees with the line's own words decides
        sides = [d[max(0, k - size):k], d[k:k + size]]
        meds = [float(np.median(x)) for x in sides if len(x) >= size // 2]
        own = d[(t >= line["start"] - 0.01) & (t <= (line["end"] or line["start"]) + 0.01)]
        near = float(np.median(own)) if len(own) >= (2 if level == "word" else 1) else None
        best = min(meds, key=lambda m: abs(m - near)) if near is not None else (meds[-1] if meds else 0.0)
        steady = [np.median(abs(x - m)) < 0.3 for x, m in zip([x for x in sides if len(x) >= size // 2], meds) if m == best]
        moves.append(best if abs(best) > 0.5 and any(steady) else 0.0)
    i = 0
    while i < len(moves):   # neighbours moved alike belong to one part and share one move
        j = i + 1
        while j < len(moves) and abs(moves[j] - moves[i]) < 0.4 and (moves[j] != 0) == (moves[i] != 0):
            j += 1
        moves[i:j] = [float(np.median(moves[i:j]))] * (j - i)
        i = j
    for line, move in zip(lines, moves):
        if move:
            shift([line], move)
    lines.sort(key=lambda line: line["start"])
    return sum(m != 0 for m in moves)


def belongs(lines, heard):
    """Share of the lyrics heard word for word in runs of two or more. Measured: right song 0.4 to 0.7, wrong song under 0.03."""
    texts = [w["text"] for line in lines for w in line["words"] if norm(w["text"])]
    found = exact(texts, heard, match(texts, heard))
    return sum(found.get(i - 1) == j - 1 or found.get(i + 1) == j + 1 for i, j in found.items()) / max(1, len(texts))


def sure(lines, heard):
    texts = [w["text"] for line in lines for w in line["words"]]
    return len(exact(texts, heard, match(texts, heard)))


def tag_brackets(lines):
    """(Parentheses) are background vocals: tag them, so apart() turns them into marked background lines."""
    if any("row" not in line for line in lines):
        for n, line in enumerate(lines):
            line["row"] = n
    for line in lines:
        runs = [] if line["backing"] else bracketed(line["words"])
        if sum(map(len, runs)) == len(line["words"]):
            line["backing"] = True
            continue
        for k, run in enumerate(runs):
            for i in run:
                line["words"][i]["phrase"] = f"bracket {k}"
            last = line["words"][run[-1]]
            tail = re.search(r"(?<=\))[,.;:]+$", last["text"])
            if tail and run[0]:   # "traduco (No), yeah": the comma belongs to the main words
                last["text"] = last["text"][:tail.start()]
                line["words"][run[0] - 1]["text"] += tail[0]


def in_reading_order(lines):
    """Marked background phrases join their line, tagged, so the main words can be timed first. apart() undoes it."""
    out = {}
    for n, line in enumerate(sorted(lines, key=lambda line: line["start"] or 0)):
        out.setdefault(line.get("row", ("own", n)), []).append(line)
    merged, seen = [], set()
    for group in out.values():
        base = next((line for line in group if not line["backing"]), group[0])
        twin = (base["text"].lower(), base["start"] and round(base["start"], 1))   # two voices on one line are timed once
        if base["start"] is not None and twin in seen:
            continue
        seen.add(twin)
        group.sort(key=lambda line: (line["start"] or 0, line["backing"]))
        for n, line in enumerate(group):
            if line["backing"] and not base["backing"]:
                for w in line["words"]:
                    w["phrase"] = n
        words = [w for line in group for w in line["words"]]
        merged.append({**base, "words": words, "text": " ".join(w["text"] for w in words)})
    return merged


def apart(lines):
    out = []
    for line in lines:
        phrases = {}
        for w in line["words"]:
            phrases.setdefault(w.pop("phrase", None), []).append(w)
        for phrase, words in phrases.items():
            keep = line if phrase is None else {k: v for k, v in line.items() if k != "heard"}
            out.append({**keep, "backing": line["backing"] or phrase is not None, "words": words, "text": " ".join(w["text"] for w in words),
                        "start": min(w["start"] for w in words), "end": max(w["end"] for w in words)})
    return sorted(out, key=lambda line: line["start"])


def shift(lines, by, slope=0.0):
    for line in lines:
        for item in [line, *line["words"], *(p for w in line["words"] for p in w.get("parts", []))]:
            for key in ("start", "end"):
                if item[key] is not None:
                    item[key] = max(0.0, item[key] * (1 + slope) + by)


def time_lines(lines, listener, heard, duration):
    """Words inside lines whose start is known."""
    for i, line in enumerate(lines):
        # no one sings faster than about 24 letters a second: a next line sooner than that is another voice on top
        fastest = 0.042 * len(line["text"])
        after = next((x["start"] for x in lines[i + 1:] if x["start"] > line["start"] + max(0.05, fastest)), duration)
        end = min(line["end"] or after, line["start"] + 28, duration)
        if not line["end"]:
            end = min(end, line["start"] + max(2.0, 0.9 * len(line["words"])))
        words = line["words"]
        times = listener.force([w["text"] for w in words], line["start"] - 0.1, end + 0.1)
        weights = np.cumsum([0] + [len(w["text"]) + 1 for w in words]) / sum(len(w["text"]) + 1 for w in words)
        for k, w in enumerate(words):
            guess = line["start"] + weights[k] * (end - line["start"])
            w["start"] = min(max(times[k][0] if times else guess, line["start"]), end)
        ear = [h for h in heard if line["start"] - 0.2 < h[1] < end]   # words really heard in this line are the surest
        for k, j in exact([w["text"] for w in words], ear, match([w["text"] for w in words], ear)).items() if ear else ():
            words[k]["start"] = max(ear[j][1], line["start"])
        words[0]["start"] = line["start"]
        close(words, end)
        line["end"] = words[-1]["end"]


def listen_apart(lines, listener, heard, duration, overlap=4.0):
    """Hear the stretches that were not understood on their own: an intro or a solo in the same 30 s can hide the singing after it.

    Where the cut falls changes what Whisper understands, so a few lengths are tried and the best one is kept.
    """
    better, i = list(heard), 0
    while i < len(lines):
        j = i
        while j < len(lines) and lines[j]["heard"] < 0.34:
            j += 1
        if j == i:
            i += 1
            continue
        lo = max((line["end"] for line in lines[:i]), default=0.0)
        hi = lines[j]["start"] if j < len(lines) else duration
        texts = [w["text"] for line in lines[i:j] for w in line["words"]]
        score = lambda words: len(exact(texts, words, match(texts, words))) if words else 0
        best = [w for w in better if lo <= w[1] < hi]
        most = score(best)
        for piece in (20.0, 17.0, 14.0):
            if most >= 0.7 * len(texts):
                break
            new, end = [], hi
            while 1.0 < end - lo and hi - end < 60:
                start = max(lo, end - piece)
                stop = end if end == hi else end - overlap / 2   # neighbours share a few seconds: each keeps its own half
                first = start + overlap / 2 if start > lo else start
                new += [w for w in listener.again(max(0.0, start - 0.3), min(duration, end + 0.3), "") if first <= w[1] < stop]
                if start == lo:
                    break
                end = start + overlap
            new.sort(key=lambda w: w[1])
            if listener.language in DENSE:
                new = regroup(texts, new)
            if score(new) > most:
                best, most = new, score(new)
        better = [w for w in better if not lo <= w[1] < hi] + best
        i = j
    return sorted(better, key=lambda w: w[1])


def listen_closer(lines, listener, heard, duration, size=12.0):
    """Hear the song again in pieces of a few lines, and keep each piece that confirms more of its lyrics than before."""
    i, better, dense = 0, list(heard), listener.language in DENSE
    while i < len(lines):
        j = i + 1
        while j < len(lines) and lines[j]["end"] - lines[i]["start"] <= size:
            j += 1
        group = lines[i:j]
        a = max(0.0, group[0]["start"] - 0.6)
        b = min(duration, group[-1]["end"] + 0.6, a + 28)
        texts = [w["text"] for line in group for w in line["words"]]
        new = listener.again(a, b, " ".join(line["text"].replace(" ", "") if dense else line["text"] for line in group))
        if dense:
            new = regroup(texts, new)
        # the cut edges are unreliable: they stay as they were
        lo, hi = group[0]["start"] - 0.25, lines[j]["start"] - 0.1 if j < len(lines) else duration
        new = [w for w in new if lo <= w[1] < hi]
        old = [w for w in better if lo <= w[1] < hi]
        score = lambda words: len(exact(texts, words, match(texts, words))) if words else 0
        if score(new) >= score(old) >= 0.3 * len(texts):   # a hint makes Whisper invent words where nothing was understood
            better = [w for w in better if not lo <= w[1] < hi] + new
        i = j
    return sorted(better, key=lambda w: w[1])


def time_plain(lines, listener, heard, duration):
    """Every word, from nothing: heard words are the anchors, known-text alignment fills between them."""
    # background phrases inside a line are sung over or between the main words: they are placed afterwards
    aside = [{i for i, w in enumerate(line["words"]) if "phrase" in w} for line in lines]
    aside = [found if len(found) < len(line["words"]) else set() for found, line in zip(aside, lines)]
    main = [[w for i, w in enumerate(line["words"]) if i not in found] for found, line in zip(aside, lines)]
    for line in lines:
        for w in line["words"]:
            w.pop("parts", None)   # timings of the file, not of this audio
    words = [w for group in main for w in group]
    texts = [w["text"] for w in words]
    pairs = match(texts, heard)
    used = set(pairs.values())
    times = {i: heard[j][1] for i, j in pairs.items()}
    i = 0
    while i < len(words):
        if i in times:
            i += 1
            continue
        j = i
        while j < len(words) and j not in times:
            j += 1
        # keep two known words on each side as context
        a, b = max(0, i - 2), min(len(words), j + 2)
        while a < i and a not in times:
            a += 1
        lo = times[a] - 0.15 if a < i else 0.0
        hi = heard[pairs[b - 1]][2] + 0.2 if b - 1 in pairs else (heard[pairs[j]][2] if j in pairs else duration)
        left = heard[pairs[i - 1]][2] if i - 1 in pairs else 0.0
        right = times[j] if j < len(words) else duration
        found = listener.force(texts[a:b], lo, hi) if hi - lo <= 29.5 else None
        for k in range(i, j):
            guess = left + (right - left) * (k - i) / (j - i)
            times[k] = min(max(found[k - a][0] if found else guess, times.get(k - 1, 0.0)), right)
        i = j
    n = 0
    for group in main:  # Whisper starts the first word of a phrase inside the pause before it: pull it to the voice
        after = times.get(n + 1, duration) if len(group) > 1 else times[n] + 1.0
        if n in pairs:
            after = min(after, heard[pairs[n]][2])
        if not (n in pairs and listener.language in DENSE):   # regroup() has already done it, character by character
            times[n] = max(times[n], after - 0.16 - 0.06 * letters(texts[n]))
        n += len(group)
    for i, w in enumerate(words):
        w["start"] = max(times[i], words[i - 1]["start"] if i else 0.0)
    unstack(words, duration)
    for i, w in enumerate(words):
        after = words[i + 1]["start"] if i + 1 < len(words) else duration
        w["end"] = min(after, max(sung_length(w["text"]) + w["start"], heard[pairs[i]][2] if i in pairs else 0.0))
    n = 0
    for line, group, found in zip(lines, main, aside):
        line["heard"] = round(sum(k in pairs for k in range(n, n + len(group))) / len(group), 2)
        n += len(group)
        place_asides(line["words"], found, words[n]["start"] if n < len(words) else duration, [h for j, h in enumerate(heard) if j not in used])
        line["start"] = min(w["start"] for w in line["words"])
        line["end"] = max(w["end"] for w in line["words"])


def sung_length(text):
    return 0.15 + 0.06 * letters(text)


def unstack(words, duration):
    """Words given the same moment share the time until the next different one, by length."""
    i = 0
    while i < len(words):
        j = i + 1
        while j < len(words) and words[j]["start"] - words[j - 1]["start"] < 0.05:
            j += 1
        if j - i > 1:
            begin = words[i]["start"]
            sizes = [sung_length(w["text"]) for w in words[i:j]]
            after = words[j]["start"] if j < len(words) else duration
            k = min(1.0, (after - begin) / sum(sizes))
            for w, before in zip(words[i:j], np.cumsum([0] + sizes[:-1])):
                w["start"] = float(begin + before * k)
        i = j


def place_asides(words, found, after, spare):
    """Time the bracketed runs of a line: where they were heard, else in the pause that follows the word before them."""
    i = 0
    while i < len(words):
        if i not in found:
            i += 1
            continue
        j = i
        while j < len(words) and j in found:
            j += 1
        run = words[i:j]
        limit = words[j]["start"] if j < len(words) else after
        begin = words[i - 1]["end"] if i else max(0.0, limit - sum(sung_length(w["text"]) for w in run))
        step = min(0.35, (limit - begin) / len(run))
        if step < 0.12 and i:   # no pause to be sung in: it follows the word before it, sharing its time
            step = max(0.05, (limit - words[i - 1]["start"]) / (len(run) + 1))
            begin = words[i - 1]["start"] + step
        for k, w in enumerate(run):
            w["start"], w["end"] = begin + k * step, begin + (k + 1) * step
        ear = [h for h in spare if (words[i - 1]["start"] if i else begin - 1) < h[1] < limit]
        for k, h in match([w["text"] for w in run], ear).items() if ear else ():
            if norm(run[k]["text"]) == norm(ear[h][0]):
                run[k]["start"], run[k]["end"] = ear[h][1], ear[h][2]
        for a, b in zip(run, run[1:]):
            b["start"] = max(b["start"], a["start"])
            a["end"] = min(a["end"], max(a["start"] + 0.05, b["start"]))
        i = j


def close(words, end):
    """Keep starts in order and end every word where the next begins."""
    for k, w in enumerate(words):
        if k:
            w["start"] = max(w["start"], words[k - 1]["start"])
    for k, w in enumerate(words):
        w["end"] = max(w["start"] + 0.05, words[k + 1]["start"] if k + 1 < len(words) else end)


def sync(level, lines, audio_path, cache, model="small", language=None, offset=None):
    """Returns the timing dict that themes draw from."""
    audio = load_audio(audio_path)
    duration = len(audio) / RATE
    listener = Listener(audio, model, language, cache)
    heard = listener.heard()
    notes = []
    given = level
    tag_brackets(lines)
    if listener.language in DENSE:
        heard = regroup([w["text"] for line in lines for w in line["words"]], heard)
    fit = belongs(lines, heard)
    if fit < 0.06:
        told = (f"only {fit:.0%} of the lyrics were heard in this audio: probably the wrong song or language, or vocals too buried "
                "to understand. Compare both, then try --language XX or a larger --model")
        if level == "plain":
            raise SystemExit(told)
        notes.append("WARNING: " + told)
    elif fit < 0.2:
        notes.append(f"WARNING: only {fit:.0%} of the lyrics were clearly heard; check the timing by ear")
    if level != "plain":
        found, spread, count, drift = measure_offset(lines, heard, level)
        if offset is not None:
            notes.append(f"offset {offset:+.2f}s set by hand")
            shift(lines, offset)
        elif spread is None:
            notes.append(f"WARNING: only {count} words could be checked against the audio; offset not verified")
        else:
            notes.append(f"checked against the audio: offset {found:+.2f}s, spread {spread:.2f}s, {count} words")
            slope, base, left = drift
            if abs(slope) * duration > 0.3 and left < 0.15 and left < 0.7 * spread:
                shift(lines, base, slope)
                notes.append(f"corrected: this version of the song is {abs(slope):.1%} {'slower' if slope > 0 else 'faster'}; the timings were "
                             "stretched to fit")
            elif spread > 0.5:
                notes.append("the timings do not fit this audio: another version of the song")
                total = sum(len(line["words"]) for line in lines)
                if sure(lines, heard) >= 0.4 * total:
                    level = "plain"
                    notes.append("so every word was timed again from the audio")
                else:
                    notes.append("WARNING: too few words were understood to time them again; the result will be out of sync")
            elif abs(found) >= MIN_OFFSET:
                shift(lines, found)
                notes.append(f"corrected: lyrics moved by {found:+.2f}s")
            if level != "plain":
                moved = fit_sections(lines, heard, level)
                if moved:
                    rest = measure_offset(lines, heard, level)[0]
                    if abs(rest) > 0.06:
                        shift(lines, rest)
                    notes.append(f"corrected: this version has a part cut or added; {moved} lines were moved to where they are sung")
    if level == "line":
        time_lines(lines, listener, heard, duration)
    elif level == "plain":
        lines = in_reading_order(lines) if any(line["backing"] for line in lines) or given != "plain" else lines
        time_plain(lines, listener, heard, duration)
        heard = listen_apart(lines, listener, heard, duration)
        time_plain(lines, listener, heard, duration)
        time_plain(lines, listener, listen_closer(lines, listener, heard, duration), duration)
        weak = [line for line in lines if line["heard"] < 0.34]
        notes.append(f"timed from the audio: {len(lines) - len(weak)} of {len(lines)} lines confirmed by ear")
        notes += [f"CHECK {line['start']:7.2f}s  {line['text']}" for line in weak]
    lines = apart(lines)
    late = [line["text"] for line in lines if line["start"] > duration]
    if late:
        notes.append(f"WARNING: {len(late)} lines start after the audio ends")
    return {"level": "word", "source_level": level, "given_level": given, "language": listener.language, "duration": duration,
            "notes": notes, "lines": lines}
