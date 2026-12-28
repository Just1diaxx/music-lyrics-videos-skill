"""Lyrics plus a song to a finished 1920x1080 lyrics video.

  python make_video.py --themes                                    list themes, variants and options
  python make_video.py --models | --install-model NAME             list the Whisper versions, install one
  python make_video.py --lyrics L --audio A --sync [--model M] -o out/song.json    time the lyrics only
  python make_video.py --lyrics out/song.json --audio A --roman-sheet out/roman.txt    non-Latin lyrics: rows to romanize
  python make_video.py --lyrics out/song.json --audio A --theme T --stills sheet.png
  python make_video.py --lyrics out/song.json --audio A --theme T [--variant V] [--case lower|normal] [--image I] [--roman out/roman.txt] -o out/song.mp4

--lyrics takes ttml, lrc, srt, vtt, txt or a timing .json written by --sync (used as is, so it can be corrected by hand).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check  # noqa: E402
import export  # noqa: E402
import lyrics  # noqa: E402
import models  # noqa: E402
import roman  # noqa: E402
import sync  # noqa: E402
import themes  # noqa: E402

W, H = 1920, 1080


def options(pairs, defaults):
    out = {}
    for pair in pairs:
        name, _, value = pair.partition("=")
        if name not in defaults:
            raise SystemExit(f"unknown option '{name}'. This theme has: {', '.join(defaults)}")
        try:
            out[name] = type(defaults[name])(value)
        except ValueError:
            raise SystemExit(f"option '{name}' needs a number, not '{value}'")
    return out


def get_timing(args, work):
    if Path(args.lyrics).suffix.lower() == ".json":
        timing = json.loads(Path(args.lyrics).read_text(encoding="utf-8"))
        saved = timing.get("saved_as")   # keep the user's file in step with corrections made in the json
        if saved and Path(timing["source"]).exists() and (not Path(saved).exists() or
                                                          Path(args.lyrics).stat().st_mtime > Path(saved).stat().st_mtime + 2):
            print("word-synced lyrics updated ->", export.save(timing, timing["source"], saved))
        return timing
    level, lines = lyrics.parse(args.lyrics)
    if args.resync:
        level = "plain"
    print(f"lyrics: {len(lines)} lines, {level} timing", flush=True)
    language = args.language or lyrics.guess_language(lines)   # surer than guessing it from the singing
    print("language:", language or "detected from the audio", flush=True)
    timing = sync.sync(level, lines, args.audio, work, args.model, language, args.offset)
    if timing["source_level"] != "word":   # the user had no word-synced lyrics: leave them a file they can use again
        timing["source"] = str(Path(args.lyrics).resolve())
        timing["saved_as"] = str(export.save(timing, args.lyrics))
        timing["notes"].append(f"word-synced lyrics saved -> {timing['saved_as']}")
    return timing


def embedded_cover(audio, folder):
    """The picture inside the audio file, or None."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "cover.png"
    done = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(audio), "-map", "0:v:0", "-frames:v", "1", str(target)], capture_output=True)
    return str(target) if done.returncode == 0 and target.exists() else None


def song_name(audio):
    """Title and artist as written in the audio file's tags."""
    done = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(audio)], capture_output=True)
    tags = {k.lower(): v for k, v in json.loads(done.stdout or b"{}").get("format", {}).get("tags", {}).items()}
    return {"title": tags.get("title", ""), "artist": tags.get("artist", "")}


def as_written(args, mod):
    """For themes that show a word-timed ttml untouched: the timing dict, or None when the lyrics are something else."""
    path = Path(args.lyrics)
    if args.roman or args.resync or not hasattr(mod, "read"):
        return None
    if path.suffix.lower() == ".json":      # the word-synced file the script saved from it, kept in step with the json
        saved = get_timing(args, None).get("saved_as")
        path = Path(saved) if saved else path
    if path.suffix.lower() not in (".ttml", ".xml") or not path.exists():
        return None
    found = mod.read(path)
    if not found:
        return None
    if args.offset:
        sync.shift(found["lines"], args.offset)
        found["begin"] += args.offset
    seconds = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(args.audio)],
                             capture_output=True, text=True, check=True).stdout
    return {**found, "duration": float(seconds), "source_level": "word", "notes": [f"shown exactly as written in {path.name}"]}


def contact_sheet(theme, path, limit=120):
    moments = theme.moments()
    step = max(1, -(-len(moments) // limit))
    moments, cols, w, h = moments[::step], 6, 320, 180
    sheet = Image.new("RGB", (cols * (w + 4), -(-len(moments) // cols) * (h + 4)), (255, 0, 120))
    for i, (t, label) in enumerate(moments):
        cell = theme.frame(theme.key(t)).resize((w, h), Image.LANCZOS)
        ImageDraw.Draw(cell).text((5, 3), label, fill=(255, 0, 120))
        sheet.paste(cell, (i % cols * (w + 4), i // cols * (h + 4)))
    sheet.save(path)


def drawn(theme, times, threads):
    """The frames as bytes, in order. Equal keys are drawn once."""
    pool, queue, last = ThreadPoolExecutor(threads), deque(), object()
    for t in times:
        key = theme.key(t)
        if key != last:
            last, job = key, pool.submit(lambda k: theme.frame(k).tobytes(), key)
        queue.append(job)
        if len(queue) > threads * 2:
            yield queue.popleft().result()
    while queue:
        yield queue.popleft().result()


def render(theme, audio, begin, end, fps, out, threads=1):
    first, frames = round(begin * fps), round((end - begin) * fps)
    trim = ["-af", f"atrim={first / fps}:{end},asetpts=PTS-STARTPTS"] if first or frames < round(theme.duration * fps) else []
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-i", str(audio), "-map", "0:v", "-map", "1:a:0", "-map_metadata", "-1", *trim,
           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-colorspace", "bt709", "-color_primaries", "bt709",
           "-color_trc", "bt709", "-color_range", "tv", "-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart", str(out)]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    times = ((first + n + 0.5) / fps for n in range(frames))   # nearest frame to the sung moment
    for n, data in enumerate(drawn(theme, times, threads)):
        try:
            enc.stdin.write(data)
        except OSError:
            break
        if n % (fps * 20) == 0:
            print(f"frame {n}/{frames}", flush=True)
    enc.stdin.close()
    if enc.wait():
        raise SystemExit("ffmpeg failed")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lyrics")
    ap.add_argument("--audio")
    ap.add_argument("-o", "--out")
    ap.add_argument("--themes", action="store_true", help="list themes, variants and options")
    ap.add_argument("--theme", choices=themes.names())
    ap.add_argument("--variant")
    ap.add_argument("--case", choices=["lower", "normal"], default="normal")
    ap.add_argument("--image")
    ap.add_argument("--backing", choices=["free", "all"],
                    help="lyrics the file marks as background: only while no main singer is singing, or all; the theme has its default")
    ap.add_argument("--roman-sheet", metavar="TXT", help="write the phrases to romanize and stop")
    ap.add_argument("--roman", metavar="TXT", help="show the lyrics in Latin letters, as filled in this sheet")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    ap.add_argument("--sync", action="store_true", help="write the timing json and stop")
    ap.add_argument("--stills", metavar="PNG", help="contact sheet instead of a video")
    ap.add_argument("--clip", nargs=2, type=float, metavar=("START", "END"), help="render only these seconds, for a quick look")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--resync", action="store_true", help="ignore the timings in the file")
    ap.add_argument("--offset", type=float, help="seconds to move synced lyrics by, instead of the measured value")
    ap.add_argument("--language", help="two letters; detected when missing")
    ap.add_argument("--model", default="small", help="Whisper version that listens to the song (see --models)")
    ap.add_argument("--models", action="store_true", help="list the Whisper versions and which are installed")
    ap.add_argument("--install-model", metavar="NAME", help="download a Whisper version")
    args = ap.parse_args()

    if args.models:
        print("\n".join(models.listing()))
        return
    if args.install_model:
        print(models.install(args.install_model))
        return
    if args.themes:
        for name in themes.names():
            mod = themes.load(name)
            print(f"{name}: {mod.__doc__.strip()}\n  variants: {', '.join(mod.VARIANTS)}")
            print("  options:", ", ".join(f"{k}={v}" for k, v in mod.OPTIONS.items()))
        return
    if not args.lyrics or not args.audio:
        ap.error("--lyrics and --audio are needed")
    if args.roman_sheet and Path(args.lyrics).suffix.lower() != ".json":
        ap.error("--roman-sheet needs the timing .json written by --sync")
    if not (args.sync or args.roman_sheet or args.theme):
        ap.error(f"choose a --theme: {', '.join(themes.names())}")
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            ap.error(f"{tool} is not installed or not on PATH")
    for path in filter(None, [args.lyrics, args.audio, args.image, args.roman]):
        if not Path(path).exists():
            ap.error(f"file not found: {path}")
    if args.roman_sheet:
        left = roman.sheet(get_timing(args, None)["lines"], args.roman_sheet)
        print(f"{left} rows to fill in ->", args.roman_sheet)
        return
    if not args.sync:
        mod = themes.load(args.theme)
        variant = args.variant or mod.VARIANTS[0]
        if variant not in mod.VARIANTS:
            ap.error(f"{args.theme} has these variants: {', '.join(mod.VARIANTS)}")

    out = Path(args.out or ("out/timing.json" if args.sync else "out/video.mp4")).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    if not args.sync and variant in getattr(mod, "IMAGE", ["image"]) and not args.image:   # before the slow part
        args.image = embedded_cover(args.audio, out.parent / "build")
        if not args.image:
            ap.error("this variant needs --image, and the audio file has no cover inside")
        print("image: the cover inside the audio file")
    timing = None if args.sync else as_written(args, mod)
    if not timing:
        if Path(args.lyrics).suffix.lower() != ".json":
            models.require(args.model)
        timing = get_timing(args, out.parent / "build")
        if not args.sync and timing.get("saved_as"):
            args.lyrics, args.offset = timing["saved_as"], None   # just timed: from here on it is that file that counts
            timing = as_written(args, mod) or timing
    print("\n".join(timing["notes"]))
    if args.sync:
        rows = ",\n".join(json.dumps(line, ensure_ascii=False) for line in timing["lines"])
        head = json.dumps({k: v for k, v in timing.items() if k != "lines"}, ensure_ascii=False, indent=1)
        out.write_text(head[:-2] + ',\n "lines": [\n' + rows + "\n]}\n", encoding="utf-8")
        print("timing ->", out)
        if roman.needed(timing["lines"]):
            print("ASK these lyrics are not in Latin letters: show them as written, or romanized (--roman-sheet)?")
        return

    if args.roman:
        try:
            timing["lines"] = roman.apply(timing["lines"], args.roman)
        except ValueError as err:
            raise SystemExit(str(err))
    everything = len(timing["lines"])
    if (args.backing or getattr(mod, "BACKING", "free")) == "free":
        timing["lines"] = lyrics.hide_covered_backing(timing["lines"])
    hidden = everything - len(timing["lines"])
    shown = timing["lines"]
    if not getattr(mod, "UNTOUCHED", False):
        timing["lines"] = lyrics.drop_doubled(timing["lines"])
        shown = lyrics.drop_unknown(timing["lines"])
    try:
        theme = mod.Theme({**timing, **song_name(args.audio), "lines": shown}, variant, args.case, args.image, options(args.set, mod.OPTIONS))
    except ValueError as err:
        raise SystemExit(str(err))
    print("\n".join(check.report(theme, timing["lines"], hidden, timing["source_level"]) or ["report: nothing to look at"]))
    if args.stills:
        contact_sheet(theme, args.stills)
        print("stills ->", args.stills)
        return
    begin, end = args.clip or (0.0, timing["duration"])
    begin, end = max(0.0, begin), min(end, timing["duration"])
    if begin >= end:
        raise SystemExit("--clip needs a start before its end, inside the song")
    render(theme, args.audio, begin, end, args.fps, out, min(getattr(mod, "THREADS", 1), os.cpu_count() or 1))
    print(check.video(out, round((end - begin) * args.fps) / args.fps))
    print("done ->", out)


if __name__ == "__main__":
    main()
