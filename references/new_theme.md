# Adding a theme

Create `scripts/themes/<name>.py`; it appears in `--themes` by itself. The interface is in `scripts/themes/__init__.py`.

- Input: `timing["lines"]`, each with `text`, `start`, `end`, `backing` and `words` (`text`, `start`, `end`), in seconds.
- A word timed in pieces also has `parts` (`text`, `start`, `end`): show each piece when it is sung, never the whole word early.
- A word with `joined` (romanized lyrics) belongs with the one before it: do not end a phrase between them.
- `key(t)` returns everything that changes the picture at time t. Equal keys reuse the same frame. For animation, put the
  quantised progress in the key, and keep `frame(key)` free of hidden state.
- Lines can overlap (two singers; backing vocals in the pauses, or all of them with `--backing all`). Decide what happens; never drop a word.
- Lyrics can be in any alphabet: pick a font that has it, and list what it cannot draw in `missing`.
- `right` on a line marks the second singer of a duet; `title` and `artist` in `timing` come from the audio file's tags.
- Drawing is slow? Make `frame()` free of shared state and set `THREADS`.
- Study the user's reference first: extract frames with ffmpeg and measure font, size, spacing, position, and how words enter and leave.
- Copy nothing from brat unless the reference shows it too: its look is not the house style.
- Run `python scripts/selftest.py`: it draws every theme in every variant and checks that words appear one by one.
- Add `references/theme_<name>.md`, and one line in `SKILL.md` under Themes.
