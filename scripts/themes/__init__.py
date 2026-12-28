"""One module per theme. A theme module has:

VARIANTS  names for --variant, the first is the default
OPTIONS   {name: default} for --set name=value
Theme(timing, variant, case, image, options)   raises ValueError when something is missing
  .duration    song length in seconds
  .key(t)      hashable state at time t; frames with the same key are identical, so they are drawn once
  .frame(key)  1920x1080 RGB PIL image for that state
  .moments()   [(time its last word appears, "start-stop")] for every phrase: the contact sheet and the checks use it
  .missing     characters the font cannot draw (optional)

No theme is the default: each one owns its look, and shares only the timing with the others.
"""
import importlib
import pkgutil


def names():
    return sorted(m.name for m in pkgutil.iter_modules(__path__))


def load(name):
    return importlib.import_module(f"{__name__}.{name}")
