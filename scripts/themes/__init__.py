"""One module per theme. A theme module has:

VARIANTS  names for --variant, the first is the default
OPTIONS   {name: default} for --set name=value
IMAGE     variants that need a picture (optional, default ["image"])
BACKING   "all" when background vocals have a place of their own, so they never need hiding (optional, default "free")
Theme(timing, variant, case, image, options)   raises ValueError when something is missing
                 timing also has "title" and "artist", empty when the audio file does not name them
  .duration    song length in seconds
  .key(t)      hashable state at time t; frames with the same key are identical, so they are drawn once
  .frame(key)  1920x1080 RGB PIL image for that state
  .moments()   [(time its last word appears, "start-stop")] for every phrase: the contact sheet and the checks use it
UNTOUCHED True to get every line: no doubled voice, *** or [?] left out (optional)
read(path)   for themes that show a word-timed ttml exactly as written: the timing dict, or None (optional)
THREADS   how many frames may be drawn at once (optional, default 1): frame() must then be free of shared state
  .notes       lines for the report (optional)
  .missing     characters the font cannot draw (optional)

No theme is the default: each one owns its look, and shares only the timing with the others.
"""
import importlib
import pkgutil


def names():
    return sorted(m.name for m in pkgutil.iter_modules(__path__))


def load(name):
    return importlib.import_module(f"{__name__}.{name}")
