# Theme: spicy

The "Spring" look of Spicy Lyrics in full screen: cover, title and artist on the left, lyrics scrolling on the right, over the blurred, moving
cover. Rewritten in Python from https://github.com/Spikerko/spicy-lyrics (AGPL-3.0, so `spicy.py` is too).

## The ttml is shown as it is
Nothing in a word-synced ttml is changed: no word hidden, merged, dropped, lowercased or moved in time, whatever the rules of the other themes say.
Lines keep the order of the file. This is what the real renderer does, including the few things it does itself: parentheses are taken off
background vocals (not off main lines), and the songwriters named in the file are listed after the last line.

- **The user has a word-synced ttml** (their own, or one saved from the TTML tool): pass it as `--lyrics song.ttml`, not the `song.json`.
  Whisper is not needed to render. Still run `--sync` once to check it against the audio, without using its output: when it reports an
  offset or another version of the song, tell the user and let them decide. `--offset S` moves everything, only if they say so.
- **Any other lyrics** are timed as usual (steps 1 to 3 in `SKILL.md`); the saved `.synced.ttml` is then what is shown. `out/song.json` works too:
  the script goes to the ttml saved from it.
- `--roman` cannot use the ttml as it is: it draws from `out/song.json`.

## How it behaves
- The line being sung is sharp and slightly above the middle; the others are dimmer and more blurred the further they are.
- Words fill with light from left to right, with a small bounce. Words held for a second or more move and glow letter by letter.
- Background vocals: a smaller, dimmer row under their line, without parentheses. All of them are shown.
- Two voices on the same words at the same time are two lines, both lit.
- Duets: lines of the second singer are on the right, when the ttml says who sings (`ttm:agent` `v2` or `v2000`). Other formats do not say.
- A pause of three seconds or more shows three dots that light up one after the other.

## Before rendering
- **Image**: always needed, the square cover works best; others are cropped to a square.
- **Title and artist** come from the audio file's tags. Look at a still: when they are wrong or missing, pass `--set "title=..." --set "artist=..."`
  (`-` shows nothing). Do not guess them.
- **Font**: Inter, in `assets/inter/` with its licence (SIL OFL 1.1): the normal cut for the lyrics, title (extra bold) and songwriters, Inter
  Display for the artist and the corner text, whichever is closer to the original letter heights. Drawn 3.5% smaller and spaced by `widths.json`, so that sizes and row breaks are those of the original.
  The original looks like Apple's San Francisco under another name, which may not be redistributed: never add it to the repository, do not
  fetch it for anyone, and `fonts/` stays out of git. A user who has a font of their own can pass `--set font=PATH` (the bold file; ExtraBold,
  SemiBold and Medium are found when they sit next to it). Letters Inter lacks (Japanese, Korean...) come from the system's bold fonts.
- Arabic and Hebrew are not laid out right to left: tell the user.

## Options (`--set name=value`)
`size` (56), `font`, `title`, `artist`, `thanks` (the credit to Spicy Lyrics in the bottom left corner; `-` hides it), `flow` (speed of the background, 1.0), `brightness` (of the background, 0.65; lower it when white
lyrics are hard to read over a bright cover).

## Not copied
Spicy Lyrics has "experiments" that are on by default and change its look (`src/utils/experiments.ts`): check them before calling something
a difference. Used here: wider line spacing, refined credits, less blurred background. Not used: the background that follows the music, Up Next.
The original speeds the background up with Spotify's analysis of the song; here the speed is constant. The "Bloom" look is not made yet.
