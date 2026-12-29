# music-lyrics-videos-skill

A skill for Claude Code and other AI agents that turns a song and its lyrics into a full **1920x1080 lyrics video**. Lyrics can be word-synced, line-synced or plain text: unsynced ones are timed from the audio, synced ones are **checked against it**, not trusted blindly. No AI image or video generator is involved, every frame is drawn in code, and everything runs on your computer.

> [!IMPORTANT]
> This skill is still in active development. Constructive [feedback](https://github.com/Just1diaxx/music-lyrics-videos-skill/issues) on what you don't like is much more helpful than complaints if you don't get the perfect result on the first try.

> [!NOTE]
> Getting great results with agent skills takes a bit of practice—there is no one-size-fits-all manual, so experiment with prompts and iterate.

> [!CAUTION]
> Always review and approve any agent skill you download from the internet. Unlike opaque packages, every script here is open and readable so you can verify what runs on your machine.

![The spicy and neon themes, and the green, black, white and image brat variants](assets/preview/themes.jpg)

## Install
```bash
git clone https://github.com/Just1diaxx/music-lyrics-videos-skill.git ~/.claude/skills/music-lyrics-videos-skill
cd ~/.claude/skills/music-lyrics-videos-skill
pip install -r scripts/requirements.txt
```
You also need:
- Python 3.10+ and [ffmpeg](https://ffmpeg.org) on your PATH.
- A Whisper model (0.2 to 3.1 GB): the agent asks which version you want and installs it if it is missing.

Then restart Claude Code. Other agents can be pointed at `SKILL.md`.

## Usage
Open Claude Code and say:

> Use the music-lyrics-videos skill (or type /music-lyrics-videos). Make a brat lyrics video, black, all lowercase, from song.mp3 and lyrics.txt.

Lyrics formats: `.ttml`, `.lrc` (also with word tags), `.srt`, `.vtt`, `.txt`, or pasted in the chat.

Is the timing off somewhere? Before rendering, you can fix it yourself, for example in the free [Spicy Lyrics TTML tool](https://tool.spicylyrics.org/), and hand the file back.

## What it does by itself
- Times plain or line-synced lyrics word by word, and saves them as a word-synced file next to yours.
- Corrects synced lyrics that are early, late, made for a faster or slower version, or for one with a part cut.
- Notices when the lyrics belong to another song.
- In `brat` and `neon`, hides background vocals while a main singer is singing and shows doubled lines once. `spicy` shows a word-synced `.ttml` as it is written.
- Builds up words timed in syllables.
- Shows lyrics in other alphabets as written or romanized, as you choose. The timing always uses the original script.
- Reports what deserves a look before rendering, and checks the finished file.

Mumbled ad-libs and voices buried in the music are estimates: the report lists those lines, so give them a listen.

## Themes
| Theme | Variants |
|---|---|
| `brat` | `black`, `white`, `green`, `image` (needs the cover) |
| `neon` | `yellow` (glowing text behind rainy glass; both colours can be changed) |
| `spicy` | `spring` (needs the cover) |

The cover inside the audio file is used when there is one. As in Spicy Lyrics, `spicy` lists the songwriters named in the `.ttml` after the last line ("Written by ...").

## What's inside
| Path | What |
|---|---|
| `SKILL.md` | The recipe the agent follows: time → stills → fix the timing → render → check |
| `references/` | How each theme looks, and how to add a new one |
| `scripts/` | Lyrics parsing, timing with Whisper, romanization, checks, the themes, and `make_video.py` to run it all |

## Credits
`spicy` is a Python rewrite of the look of [Spicy Lyrics](https://github.com/Spikerko/spicy-lyrics) by Spikerko: all credit for the design goes there. Its moving background follows [Kawarp](https://github.com/better-lyrics/kawarp) (MIT), its springs [spr](https://github.com/Fraktality/spr) (MIT). The text is set in [Inter](https://github.com/rsms/inter) (SIL OFL 1.1, included in `assets/inter`), not in the font of the original. `neon` is set in [Bebas Neue](https://github.com/dharmatype/Bebas-Neue) by Dharma Type (SIL OFL 1.1, included in `assets/bebas`).

## Licences
This skill is GPL-3.0 (see [LICENSE](LICENSE)), except `scripts/themes/spicy.py`, which derives from Spicy Lyrics and is under the [AGPL-3.0](licenses/AGPL-3.0-spicylyrics.txt). The licences of Kawarp and spr are in [licenses](licenses/MIT-kawarp-spr.txt), the one of Inter in [assets/inter](assets/inter/LICENSE.txt), the one of Bebas Neue in [assets/bebas](assets/bebas/OFL.txt). Songs, lyrics and covers belong to their owners: get permission before you publish.

Made by [Just1diaxx](https://github.com/Just1diaxx).
