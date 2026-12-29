"""Fast checks of the rules every theme relies on. No song, model or internet needed: python scripts/selftest.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export  # noqa: E402
import lyrics  # noqa: E402
import models  # noqa: E402
import roman  # noqa: E402
import sync  # noqa: E402
import themes  # noqa: E402

TTML = ('<tt xmlns="http://www.w3.org/ns/ttml" xmlns:ttm="http://www.w3.org/ns/ttml#metadata"><body><div>'
        '<p begin="1s" end="4s"><span begin="1s" end="1.4s">wa</span><span begin="1.6s" end="2s">ter</span> <span begin="2s" end="3s">falls</span>'
        '<span ttm:role="x-bg"><span begin="1.5s" end="2.5s">(over)</span></span></p>'
        '<p begin="5s" end="9s"><span begin="5s" end="6s">down</span>'
        '<span ttm:role="x-bg"><span begin="7s" end="7.5s">(after)</span><span begin="8s" end="8.5s">(again)</span></span></p>'
        '<p begin="10s" end="11s"><span begin="10s" end="11s">both</span></p><p begin="10s" end="11s"><span begin="10s" end="11s">Both,</span></p>'
        '<p begin="12s" end="13s"><span begin="12s" end="13s">both</span></p></div></body></tt>')
FILES = {
    "a.ttml": (TTML, "word"),
    "b.lrc": ("[ar:x]\n[00:01.00]<00:01.00>one <00:01.50>two<00:02.00>\n[00:03.00]<00:03.00>three<00:04.00>", "word"),
    "c.lrc": ("[00:01.00][00:05.00]one two\n[00:03.00]", "line"),
    "d.srt": ("1\n00:00:01,500 --> 00:00:03,000\n<i>one</i> two\n", "line"),
    "e.vtt": ("WEBVTT\n\n00:01.000 --> 00:03.000\n<00:01.000>one <00:02.000>two &amp; three\n", "word"),
    "g.lrc": ("[00:01.00]<00:01.00>one <00:01.50>two<00:02.00>\n[bg:<00:01.20>(over)<00:01.40>]\n", "word"),
    "f.txt": ("[Chorus]\none(two) three\n\n(four)\n", "plain"),
}


def texts(lines):
    return [line["text"] for line in lines]


def main():
    done = 0

    def same(what, got, want):
        nonlocal done
        done += 1
        if got != want:
            raise SystemExit(f"FAILED {what}\n  got  {got}\n  want {want}")

    folder = Path(tempfile.mkdtemp())
    for name, (text, level) in FILES.items():
        (folder / name).write_text(text, encoding="utf-8")
        same(f"level of {name}", lyrics.parse(folder / name)[0], level)
    same("glued brackets", texts(lyrics.parse(folder / "f.txt")[1]), ["one (two) three", "(four)"])

    lines = lyrics.parse(folder / "a.ttml")[1]
    shown = lyrics.drop_doubled(lyrics.hide_covered_backing(lines))
    same("backing only in pauses, doubled once, repeats kept", texts(shown), ["water falls", "down", "(after)", "(again)", "both", "both"])
    same("split word", [p["text"] for p in shown[0]["words"][0]["parts"]], ["wa", "ter"])

    same("lrc background", [line["backing"] for line in lyrics.parse(folder / "g.lrc")[1]], [False, True])
    plain = lyrics.parse(folder / "f.txt")[1]
    sync.tag_brackets(plain)
    for n, w in enumerate(w for line in plain for w in line["words"]):
        w["start"], w["end"] = n + 1.0, n + 1.5
    plain = sync.apart(plain)
    same("parentheses become background", [(line["text"], line["backing"]) for line in plain],
         [("one three", False), ("(two)", True), ("(four)", True)])
    saved = export.save({"lines": plain, "duration": 9.0, "language": "en"}, folder / "f.txt")
    same("and are marked in the ttml", [(line["text"], line["backing"]) for line in lyrics.parse(saved)[1]],
         [("one three", False), ("(two)", True), ("(four)", True)])
    same("x-bg spans", saved.read_text(encoding="utf-8").count('role="x-bg"'), 2)

    timing = {"lines": lines, "duration": 14.0, "language": "en"}
    for name in ("a.ttml", "b.lrc", "e.vtt", "g.lrc"):
        level, original = lyrics.parse(folder / name)
        data = timing if level == "plain" else {**timing, "lines": original}
        saved = export.save(data, folder / name)
        moments = lambda ls: sorted((w["text"], round(w["start"], 2)) for line in ls for w in line["words"])
        same(f"saved copy of {name}", moments(lyrics.parse(saved)[1]), moments(data["lines"]))
        same(f"{name} untouched", (folder / name).read_text(encoding="utf-8"), FILES[name][0])

    piece = lambda text, start, end: {"text": text, "start": start, "end": end}
    name = {**piece("君の", 1.0, 2.0), "parts": [piece("君", 1.0, 1.6), piece("の", 1.6, 2.0)]}
    asian = [{"text": "君の 名前は baby", "start": 1.0, "end": 5.0, "backing": False, "words": [name, piece("名前は", 2.0, 4.0), piece("baby", 4.0, 5.0)]},
             {"text": "hey", "start": 6.0, "end": 7.0, "backing": True, "words": [piece("hey", 6.0, 7.0)]}]
    same("language by alphabet", [lyrics.guess_language([{"text": t}]) for t in ("君の名前", "사랑해 baby", "我愛你")], ["ja", "ko", "zh"])
    same("only non-Latin lyrics can be romanized", [roman.needed(asian), roman.needed(asian[1:]), roman.needed([{"text": "perché, kimi nō"}])],
         [True, False, False])
    page = folder / "roman.txt"
    same("rows to fill", roman.sheet(asian, page), 1)
    row = "君|の| 名前は| baby => "
    same("sheet row", page.read_text(encoding="utf-8").splitlines()[1], row + "?|?| ?| baby")
    for bad in ("?|?| ?| baby", "kimi no| namae wa| baby", "kimi|の| namae wa| baby"):
        page.write_text(row + bad, encoding="utf-8")
        try:
            roman.apply(asian, page)
            same("bad sheet refused", bad, None)
        except ValueError:
            done += 1
    page.write_text(row + "kimi| no| namae wa| baby\n", encoding="utf-8")
    same("filled rows are kept", roman.sheet(asian, page), 0)
    latin = roman.apply(asian, page)
    same("romanized", texts(latin), ["kimi no namae wa baby", "hey"])
    same("romanized times", [round(w["start"], 2) for w in latin[0]["words"]], [1.0, 1.6, 2.0, 3.43, 4.0])
    same("words of one original word are marked", [w.get("joined", False) for w in latin[0]["words"]], [False, False, False, True, False])
    page.write_text(row + "kimi|no| namae wa| baby", encoding="utf-8")
    same("pieces of one word stay together", [p["text"] for p in roman.apply(asian, page)[0]["words"][0]["parts"]], ["kimi", "no"])

    (folder / "wide.txt").write_text("君の 名前（ねえ）", encoding="utf-8")
    same("wide brackets", texts(lyrics.parse(folder / "wide.txt")[1]), ["君の 名前 (ねえ)"])
    beeps = [{"text": "", "words": [{"text": t} for t in ("so", "***", "f***", "[?]")]}, {"text": "", "words": [{"text": "***"}]}]
    same("beeps left out", texts(lyrics.drop_unknown(beeps)), ["so f***"])
    ear = [["キ", 1.0, 1.2], ["ミ", 1.2, 1.4], ["の", 1.4, 1.6], ["作", 1.7, 1.8], ["名", 2.0, 2.2], ["前", 2.2, 2.4]]
    same("Japanese heard by character", sync.regroup(["きみの", "名前"], ear), [["きみの", 1.0, 1.6], ["作", 1.7, 1.8], ["名前", 2.0, 2.4]])
    from faster_whisper.utils import available_models
    same("every Whisper version offered exists", [m for m in models.MODELS if m not in available_models()], [])

    from PIL import Image
    Image.new("RGB", (300, 500), (200, 60, 60)).save(folder / "cover.png")
    for name in themes.names():
        mod = themes.load(name)
        for variant in mod.VARIANTS:
            for case in ("lower", "normal"):
                theme = mod.Theme({"lines": shown, "duration": 14.0}, variant, case, str(folder / "cover.png"), {})
                same(f"{name} {variant} frame size", theme.frame(theme.key(2.5)).size, (1920, 1080))
                states = [theme.key(t) for t in (0.5, 1.2, 1.8, 2.5)]
                same(f"{name} {variant}: nothing, wa, water, water falls look different", len(set(states)), 4)

    # spicy: who sings, pauses, held words, and the same picture whichever frame is drawn first
    (folder / "duet.ttml").write_text(TTML.replace('<p begin="5s"', '<p ttm:agent="v2" begin="5s"'), encoding="utf-8")
    duet = lyrics.parse(folder / "duet.ttml")[1]
    same("second singer", texts([line for line in duet if line.get("right")]), ["down", "(after)", "(again)"])
    mod, song = themes.load("spicy"), {"duration": 24.0, "title": "Song", "artist": "Someone"}
    late = [{"text": "late", "start": 20.0, "end": 22.0, "backing": False, "words": [piece("late", 20.0, 22.0)]}]
    build = lambda: mod.Theme({**song, "lines": duet + late}, "spring", "lower", str(folder / "cover.png"), {})
    one, two = build(), build()
    same("dots in a long pause", [(line["start"], line["end"]) for line in one.lines if line["dots"]], [(13.0, 20.0)])
    same("background vocals have a row without parentheses", [line["text"] for line in one.lines if line["backing"]], ["over", "after", "again"])
    same("the second singer is on the right", [line["words"][0]["x"] > 1300 for line in one.lines if not line["dots"]][:5], [False, False, True, True, True])
    same("held words move by letter", [len(w["letters"]) for w in one.lines[-1]["words"]], [4])
    for t in (21.0, 16.0, 7.2, 2.5):
        one.frame(one.key(t))
    same("frames do not depend on the order", one.frame(one.key(7.2)).tobytes() == two.frame(two.key(7.2)).tobytes(), True)
    exact = ('<tt xmlns="http://www.w3.org/ns/ttml" xmlns:ttm="http://www.w3.org/ns/ttml#metadata"><head><metadata><ttm:agent xml:id="v1"/>'
             '<ttm:agent xml:id="v2"/><songwriters><songwriter>Some One</songwriter></songwriters></metadata></head><body><div>'
             '<p begin="1s" end="2s" ttm:agent="v1"><span begin="1s" end="2s">Same</span></p>'
             '<p begin="1s" end="2s" ttm:agent="v2"><span begin="1s" end="2s">Same</span></p>'
             '<p begin="3s" end="4s"><span begin="3s" end="3.5s">(Wa</span><span begin="3.5s" end="4s">ter)</span> <span begin="4s" end="4.2s">***</span>'
             '<span ttm:role="x-bg"><span begin="3.2s" end="5s">(Oh)</span></span></p></div></body></tt>')
    (folder / "exact.ttml").write_text(exact, encoding="utf-8")
    found = mod.read(folder / "exact.ttml")
    drawn = mod.Theme({**song, **found}, "spring", "normal", str(folder / "cover.png"), {}).lines
    same("spicy shows the ttml untouched", [(line["text"], line["start"], line["end"]) for line in drawn],
         [("Same", 1.0, 2.0), ("Same", 1.0, 2.0), ("(Water) ***", 3.0, 5.0), ("Oh", 3.2, 5.0)])
    same("both voices, one on each side", [line["words"][0]["x"] > 1300 for line in drawn], [False, True, False, False])
    same("spicy uses the font it comes with", one.fonts[0].getname()[0], "Inter")
    same("Inter takes the room of the original font", round(one.advance("one two three four"), 2), 8.29)
    same("songwriters", found["writers"], ["Some One"])
    (folder / "rows.ttml").write_text('<tt xmlns="http://www.w3.org/ns/ttml"><body><div><p begin="1s" end="2s">one two</p></div></body></tt>', encoding="utf-8")
    same("a line-timed ttml still needs timing", mod.read(folder / "rows.ttml"), None)
    try:
        mod.Theme({**song, "lines": late}, "spring", "lower", None, {})
        same("spicy without a cover refused", True, False)
    except ValueError:
        done += 1

    # neon: capitals, pieces, long lines, and the same picture whichever frame is drawn first
    mod = themes.load("neon")
    long = [{"text": "", "start": 5.0, "end": 9.0, "backing": False,
             "words": [piece(t, 5 + n * 0.4, 5.4 + n * 0.4) for n, t in enumerate("one, two (three) don't stop singing every single word".split())]}]
    build = lambda **o: mod.Theme({"lines": shown[:1] + long, "duration": 14.0}, "yellow", "lower", None, o)
    one, two = build(), build()
    same("neon shows every word, in capitals", [u["text"] for card in one.cards for u in card["units"]],
         ["WA", "TER", "FALLS", "ONE", "TWO", "THREE", "DON'T", "STOP", "SINGING", "EVERY", "SINGLE", "WORD"])
    same("neon never has more than three rows", max(len({u["y"] for u in card["units"]}) for card in one.cards) <= 3, True)
    same("neon lights every word before it leaves", [all(lit == 1 for _, lit in one.light(card, card["full"] + 0.01)) for card in one.cards], [True] * len(one.cards))
    same("neon: the light follows the fade", [[round(x, 1) for x in one.light(one.cards[0], t)[0]] for t in (1.0, 1.15, 1.4)], [[0, 0], [0.5, 0], [1, 1]])
    same("neon uses the font it comes with", one.fonts[0].getname()[0], "Bebas Neue")
    for t in (8.0, 1.5):
        one.frame(one.key(t))
    same("neon frames do not depend on the order", one.frame(one.key(2.5)).tobytes() == two.frame(two.key(2.5)).tobytes(), True)
    dry = build(rain=0.0)
    same("neon without rain is black before the first word", dry.frame(dry.key(0.5)).getbbox(), None)
    for wrong in ({"color": "nothing"}, {"lens": -0.1}):
        try:
            build(**wrong)
            same(f"neon refuses {wrong}", True, False)
        except ValueError:
            done += 1
    print(f"ok: {done} checks")


if __name__ == "__main__":
    main()
