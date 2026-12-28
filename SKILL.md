---
name: music-lyrics-videos
description: Turns a song (mp3 or other audio) and its lyrics (word-synced, line-synced or plain text; ttml, lrc, srt, vtt, txt, or pasted in chat) into a full 1920x1080 lyrics video, in a choice of themes such as brat. Times unsynced lyrics from the audio and checks synced ones against it. Use when the user wants a lyrics or lyric video, a brat-style lyrics video, karaoke-like text for a song, or wants lyrics synced or timed to an audio file.
---

# Music lyrics videos

`scripts/make_video.py` does the timing, drawing, checking and encoding. Run commands from this skill's folder, with the user's files as
absolute paths and `-o` in an `out` folder next to them. Never write a new renderer for one video: change the options, the timing file or the theme.

## Setup (once)
`pip install -r scripts/requirements.txt`, plus `ffmpeg` on PATH and Python 3.10+. Timing uses the Whisper `small` model locally, on the CPU.
If the script says the model is missing, ask before downloading it (about 480 MB), then run once with `LYRICS_ALLOW_DOWNLOAD=1`.

## What to ask
Needed: the audio, the lyrics, a theme. Look in the user's folder first. Ask only for what is missing, in one message:
- **theme and variant**: `python scripts/make_video.py --themes` lists them. No theme is the default. If the user has not named one, ask.
- **case**: `lower` (all lowercase) or `normal` (as written).
- **image**: only when the variant needs one. Without `--image`, the cover inside the audio file is used; ask only if there is none.

Do not ask about formats, sync level, language or fps: the script finds them.
Lyrics pasted in the chat? Save them word for word as `lyrics.txt` in the project folder.
No lyrics given? Ask for them. Do not type a song's lyrics from memory.

## Workflow
1. **Time the lyrics. Always first, also when they are already synced.**
   `python scripts/make_video.py --lyrics L --audio A --sync -o out/song.json`

   | Lyrics | What happens |
   |---|---|
   | word-synced | measured against the audio; moved when early or late as a whole |
   | line-synced | same check, then each word is timed inside its line |
   | plain | every word is timed from the audio, which is heard twice: whole, then closer, a few lines at a time (one to three minutes) |
   | synced for another version of the song | stretched when faster or slower, moved part by part when something was cut, else timed again |

   Lyrics that were not word-synced are saved, once timed, in the project folder as `<name>.synced.<format>` (txt and srt become ttml).
   The original is never touched. Tell the user where it is, and use it from then on.

   Then act on what it prints:
   - `language:` wrong for these lyrics: pass `--language xx`.
   - it stops with "wrong song or language": compare the lyrics with the song title before trying anything else.
   - `CHECK 12.72s ...`: a line the audio did not confirm, usually ad-libs or buried voices. When it is clearly wrong (far from its
     neighbours, several squeezed together), correct it in `out/song.json`; the saved lyrics follow on the next run.
2. **Look.** Same command with `--lyrics out/song.json --theme T --variant V --case C --stills out/sheet.png`, then open the sheet.
   `LOOK` lines name phrases to fix before rendering; `TELL` lines are facts for the user. No phrase cut badly, text readable.
   To try one passage: `--clip 60 75 -o out/clip.mp4`.
3. **Render.** `python scripts/make_video.py --lyrics out/song.json --audio A --theme T --variant V --case C -o out/song.mp4`
   About a minute per three minutes of song; run it in the background. Several variants share one timing file (three at a time at most).
   It checks size, length and sound by itself.
4. **Pull three or four frames** with ffmpeg at sung moments and look at them before handing over.

Deliver the path, the length, how the timing was made, and which lines are estimates. After feedback, change options or the timing file and
render under a new name.

## Rules
- Words come from the user's lyrics, never from what Whisper heard. Point out probable typos; do not fix them silently.
- Every main word is shown. **Background vocals are hidden only while a main singer is singing.** In any pause, before, between
  or after the main lines, they are shown. The timings of each phrase decide, never its place in the line or in the file.
  `--backing all` shows every one.
- **(Parentheses) in the lyrics are background vocals, and the saved file marks them as such**, never as normal text: a nested
  `x-bg` span in ttml, a `[bg:...]` row in lrc. A line that is all in parentheses is all background.
- Words sung by two voices at the same time are shown once. The same words sung again later are shown again.
- Words the file times in pieces (`Di|cio|tto`) appear piece by piece: di, dicio, diciotto.
- `***` or `[?]` in the lyrics is often a beep: leave it out and mention it, never guess the word.
- The song is used as it is: no cuts, no volume change.
- Remind the user once, if they plan to publish, that the song, lyrics and cover need the rights holder's permission.

## Themes
Each theme is one file in `scripts/themes/` with its own look. The rules above hold for all; the look of one never applies to another.
- **brat** (`black`, `white`, `image`): see `references/theme_brat.md`.

To add a theme, read `references/new_theme.md`. After any change to the scripts, run `python scripts/selftest.py`.
