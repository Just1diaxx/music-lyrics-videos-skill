# Theme: neon

Glowing condensed capitals behind a window in the rain, on black. Measured on a reference clip.

| Trait | Value |
|---|---|
| Glyphs | Bebas Neue, 195 px, slightly heavier; everything is seen through a lens that bulges a little |
| Rows | up to 3, each centred, at most 4.2 x font size wide, distance 0.89 x font size; yellow, white, yellow |
| Words in | fade in over 0.3 s from the moment they are sung; the light switches on at 63% of the fade |
| Words out | the light goes off and the whole phrase fades in 0.16 s, just before the next one |
| Motion | the block sinks about 50 px, evenly, for as long as it is on screen |
| Light | additive, reaches about 350 px, and hardly grows when more words are on |
| Water | drops that show what is above them, wavy streaks running down; always there, also without lyrics |

- Always capitals, so **do not ask for the case**: `--case` changes nothing. Punctuation is dropped, except apostrophes, `!` and `?`.
- No image is needed.
- One lyric line is one block. Long lines split at a pause or comma; lines sung over each other share a block.
- A word the file times in pieces lights up piece by piece, each in its own place.
- A word sung in the last 0.36 s of its phrase comes in that much earlier and lights up faster, so that it can still be read.
- The rain is the same at every render of the same song.
- Bebas Neue (in `assets/bebas/`, SIL OFL 1.1) has Latin letters only. Others come from the system's bold fonts: look at the stills.
  Arabic and Hebrew are not laid out right to left: tell the user.
- The reference runs at 60 fps: `--fps 60` makes the fades and the rain smoother, and the render twice as long.

## Options (`--set name=value`)
`color` and `second` (the two row colours, like `#ff3d7f`; the light takes them too), `glow` (1.0; 0 = off), `rain` (1.0; 0 = dry), `lens` (0.27; 0 = flat),
`size`, `column`, `rows`, `linger` (seconds a phrase stays when a pause follows), `font` (a .ttf/.otf).
