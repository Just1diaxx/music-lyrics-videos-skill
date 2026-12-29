---
name: music-lyrics-videos
description: Turns a song (mp3 or other audio) and its lyrics (word-synced, line-synced or plain text; ttml, lrc, srt, vtt, txt, or pasted in chat) into a full 1920x1080 lyrics video, in a choice of themes such as brat, neon (glowing text behind rainy glass) or spicy (Spicy Lyrics / Apple Music style). Times unsynced lyrics from the audio, checks synced ones against it, and can show other alphabets romanized. Use when the user wants a lyrics or lyric video, a brat-style or Spicy Lyrics-style lyrics video, karaoke-like text for a song, or wants lyrics synced or timed to an audio file.
---

# Music lyrics videos

`scripts/make_video.py` does the timing, drawing, checking and encoding. Run commands from this skill's folder, with the user's files as
absolute paths and `-o` in an `out` folder next to them. Never write a new renderer for one video: change the options, the timing file or the theme.

## Setup (once)
`pip install -r scripts/requirements.txt`, plus `ffmpeg` on PATH and Python 3.10+. Whisper listens to the song on this computer, on the CPU.

## What to ask
Needed: the audio, the lyrics, a theme. Look in the user's folder first. Ask only for what is missing, in one message:
- **theme and variant**: `python scripts/make_video.py --themes` lists them. No theme is the default. If the user has not named one, ask.
- **Whisper version**: run `python scripts/make_video.py --models` and offer that list, with what is installed and the download size of the
  rest. Suggest `small` for clear singing in a widely spoken language, `turbo` or larger for Japanese, Korean, Chinese, synthetic or buried
  voices. Skip the question when the song is already timed (`out/song.json`). No preference: use an installed one.
- **case**: `lower` (all lowercase) or `normal` (as written). Do not ask with spicy: as written, unless the user asks for lowercase. Do not ask with neon: always capitals.
- **alphabet**: only when the lyrics are not in Latin letters: as written, or romanized. Lyrics that are already romanized stay as they are:
  do not ask, and never turn them back into the original script on screen.
- **image**: only when the variant needs one. Without `--image`, the cover inside the audio file is used; ask only if there is none.

Do not ask about formats, sync level, language or fps: the script finds them.
Lyrics pasted in the chat? Save them word for word as `lyrics.txt` in the project folder.
No lyrics given? Ask for them. Do not type a song's lyrics from memory.

If the chosen Whisper version is not installed, the choice is the permission: say its size, then run
`python scripts/make_video.py --install-model NAME` in the background. Never install one the user did not choose.

## Workflow
1. **Time the lyrics. Always first, also when they are already synced.**
   `python scripts/make_video.py --lyrics L --audio A --sync --model M -o out/song.json`

   | Lyrics | What happens |
   |---|---|
   | word-synced | measured against the audio; moved when early or late as a whole |
   | line-synced | same check, then each word is timed inside its line |
   | plain | every word is timed from the audio, which is heard whole, then again where little was understood, then closer, a few lines at a time (one to three minutes with `small`, about five with `turbo`) |
   | synced for another version of the song | stretched when faster or slower, moved part by part when something was cut, else timed again |

   Lyrics that were not word-synced are saved, once timed, in the project folder as `<name>.synced.<format>` (txt and srt become ttml).
   The original is never touched. Tell the user where it is, and use it from then on.

   Then act on what it prints:
   - `language:` wrong for these lyrics: pass `--language xx`.
   - "wrong song or language" (plain lyrics stop there, synced ones only get a WARNING): compare the lyrics with the song title before trying anything else.
   - `CHECK 12.72s ...`: a line the audio did not confirm, usually ad-libs or buried voices. When it is clearly wrong (far from its
     neighbours, several squeezed together), correct it in `out/song.json`; the saved lyrics follow on the next run,
     so run step 2 before giving the file to the user.
2. **Look.** Same command with `--lyrics out/song.json --theme T --variant V --case C --stills out/sheet.png`, then open the sheet.
   `LOOK` lines name phrases to fix before rendering; `TELL` lines are facts for the user. No phrase cut badly, text readable.
   To try one passage: `--clip 60 75 -o out/clip.mp4`.
3. **Offer the user a chance to fix the timing, then wait.** Do this before the first render whenever the script made the word timings. Skip it
   when the user's own word-synced file was used, or when they already said to go on. In one message:
   - give the path of the saved word-synced file and the moments that are estimates (the `CHECK` lines);
   - say they can correct it themselves in a free online TTML tool, https://tool.spicylyrics.org/: **File > Open lyrics** (**Import
     lyrics** for a file that is not ttml), add the song with the music button at the bottom left, fix the times in **Time**, test the result in
     **Preview** with the Spicy Lyrics theme (the video keeps the theme they chose), then **File > Save TTML**;
   - ask: continue with my timing, or wait for your corrected ttml?

   When they bring a corrected file, time it with `--sync --offset 0`, which keeps their times exactly as they are, and use the new
   `out/song.json` from there on. Romanized video: write the sheet again with `--roman-sheet`; rows that did not change stay filled in.
4. **Render.** `python scripts/make_video.py --lyrics out/song.json --audio A --theme T --variant V --case C -o out/song.mp4`
   About a minute per three minutes of song with brat, five or more with neon and spicy; run it in the background. Several variants share one timing file (three at a time at most).
   It checks size, length and sound by itself.
5. **Pull three or four frames** with ffmpeg at sung moments and look at them before handing over.

Deliver the path, the length, how the timing was made, and which lines are estimates. After feedback, change options or the timing file and
render under a new name.

## Lyrics not in Latin letters
- Japanese, Chinese or Thai text without spaces, plain or line-synced: before timing, make a copy (`<name>.spaced.txt`, in the project
  folder) with a space between words, particles attached to theirs, and change nothing else. Words are timed one by one and rows break only at spaces. A word-synced file needs this (a space between the spans that
  start a new word) only when it is shown as written: the romanization sheet adds the spaces itself.
- **Romanized**: time the original script first, then
  1. `python scripts/make_video.py --lyrics out/song.json --audio A --roman-sheet out/roman.txt`
  2. Fill in every `?` yourself: `君|の| 名前は => kimi| no| namae wa`. Write what is sung (は as wa, を as o; readings the lyrics give for a
     kanji), in the usual system for the language (Hepburn, Revised Romanization, pinyin without tones), one spelling per word throughout.
     Keep the number of `|`; put spaces between words. Leave Latin words as they are.
  3. Add `--roman out/roman.txt` to the stills and render commands. It stops and names any row that is wrong.

  The saved `.synced` file keeps the original script. Tell the user about readings you were not sure of.
- **Already romanized, not word-synced**: Whisper hears the original script, so the timing may stop with "wrong song or language". Then write
  a copy in the original script only for timing, and fill the sheet with the user's own romanized words, unchanged. Do not hand over that
  copy or its `.synced` file as the user's lyrics.

## Rules
**spicy is the exception: it shows a word-synced ttml exactly as the Spicy Lyrics renderer would.** Every line, voice, `***`, order and time stays
as the file has it; the rules below about background vocals, doubled words and beeps are for the other themes. Pass it the ttml itself.
- Words come from the user's lyrics, never from what Whisper heard. Point out probable typos; do not fix them silently.
- Every main word is shown. **Background vocals are hidden only while a main singer is singing.** In any pause, before, between
  or after the main lines, they are shown. The timings of each phrase decide, never its place in the line or in the file.
  `--backing all` shows every one.
- **(Parentheses) in the lyrics are background vocals, and the saved file marks them as such**, never as normal text: a nested
  `x-bg` span in ttml, a `[bg:...]` row in lrc. A line that is all in parentheses is all background.
- Words sung by two voices at the same time are shown once. The same words sung again later are shown again.
- Words the file times in pieces (`Di|cio|tto`) appear piece by piece: di, dicio, diciotto.
- `***` or `[?]` in the lyrics is often a beep: it is left out of the video. Mention it, never guess the word.
- The song is used as it is: no cuts, no volume change.
- Remind the user once, if they plan to publish, that the song, lyrics and cover need the rights holder's permission.

## Themes
Each theme is one file in `scripts/themes/` with its own look. The rules above hold for all; the look of one never applies to another.
- **brat** (`black`, `white`, `green`, `image`): see `references/theme_brat.md`.
- **neon** (`yellow`): glowing capitals in two colours behind a window in the rain. See `references/theme_neon.md`.
- **spicy** (`spring`): scrolling lyrics next to the cover, as in Spicy Lyrics. See `references/theme_spicy.md`; read it before the first render.

To add a theme, read `references/new_theme.md`. After any change to the scripts, run `python scripts/selftest.py`.
