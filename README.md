# music-lyrics-videos-skill

A skill for Claude Code and other AI agents that turns a song and its lyrics into a full **1920x1080 lyrics video**. Lyrics can be word-synced, line-synced or plain text: unsynced ones are timed from the audio, synced ones are checked against it. Everything runs on your computer.

## Install
```bash
git clone https://github.com/Just1diaxx/music-lyrics-videos-skill.git ~/.claude/skills/music-lyrics-videos-skill
cd ~/.claude/skills/music-lyrics-videos-skill
pip install -r scripts/requirements.txt
```
You also need Python 3.10+, [ffmpeg](https://ffmpeg.org) on your PATH, and a Whisper model: the agent asks which version you want and installs it if it is missing (0.2 to 3.1 GB).

## Usage
> Use the music-lyrics-videos skill. Make a brat lyrics video, black, all lowercase, from song.mp3 and lyrics.txt.

Lyrics formats: `.ttml`, `.lrc` (also with word tags), `.srt`, `.vtt`, `.txt`.

## What it does by itself
- Times plain or line-synced lyrics word by word, and saves them as a word-synced file next to yours.
- Corrects synced lyrics that are early, late, made for a faster or slower version, or for one with a part cut.
- Notices when the lyrics belong to another song.
- Hides background vocals while a main singer is singing, shows doubled lines once, builds up words timed in syllables.
- Shows lyrics in other alphabets as written or romanized, as you choose. The timing always uses the original script.
- Lets you fix the timing before the video is made, for example in the free [Spicy Lyrics TTML tool](https://tool.spicylyrics.org/).
- Reports what deserves a look before rendering, and checks the finished file.

Mumbled ad-libs and voices buried in the music are estimates: the report lists those lines, so give them a listen.

## Themes
| Theme | Variants |
|---|---|
| `brat` | `black`, `white`, `image` (needs a picture) |

## Licence
GPL-3.0, see [LICENSE](LICENSE). Songs, lyrics and covers belong to their owners: get permission before you publish.
