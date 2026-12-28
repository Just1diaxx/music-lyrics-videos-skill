# Theme: brat

One block of narrow, slightly soft sans text in the middle of an empty screen. Measured on a reference clip.

| Trait | Value |
|---|---|
| Glyphs | Arial squeezed to 73% width, 1.1 px blur |
| Rows | up to 4, distance 1.17 x font size, justified to both edges (a one-word row stays left) |
| Position | the block is centred for its full text, so words never move when new ones arrive |
| Motion | none: words cut in when sung, the block cuts away |
| Colours | `black`: white on black. `white`: black on white. `green`: black on the album green, #8ACE00. `image`: white on the cover, blurred and darkened until readable |

- `--case lower` also drops punctuation (apostrophes stay), like the reference. `--case normal` keeps case and punctuation as written.
- A word the file times in pieces builds up in place: `di`, `dicio`, `diciotto`.
- One lyric line is one block. Long lines split at a pause or comma; lines sung over each other share a block.
- Options, with `--set name=value`: `size`, `squeeze`, `column`, `rows`, `soft`, `linger`, `image_blur` (0 = sharp cover),
  `contrast` (lower = brighter cover), `font` (a .ttf/.otf; other alphabets pick an installed font by themselves).
- Chinese and Japanese lyrics need spaces where rows may break. See "Lyrics not in Latin letters" in `SKILL.md`.
