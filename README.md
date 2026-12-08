# Hakou Clips ✂️

**Paste any long video link, and Claude finds the best moments and turns them into vertical
shorts** for YouTube Shorts, Instagram Reels and TikTok. It reframes each clip around the
speaker's face, and can add a clean, simple edit: smooth zooms, word-by-word captions in the
creator's brand colours, and a couple of subtle whooshes.

![A podcast frame and a stream frame on the left, and the vertical clips Hakou Clips made from them on the right](docs/demo.jpg)

- 🧠 **Claude picks the moments.** It reads the whole transcript like an editor: hook → story → payoff.
- 📱 **Auto 9:16 reframing.** It finds camera cuts and keeps the speaker's face centred in every shot.
- ✨ **Optional simple edit.** Zooms, captions and sound effects, normalised for phone playback (-14 LUFS).
- 💸 **Local, with no extra fees.** The media processing runs on your computer: no clipping API
  keys, no clipping subscription, no uploads. Claude reads the transcript to pick the moments,
  so Claude Code usage still counts against your normal Claude plan or billing.

---

## What you need
| | |
|---|---|
| **Claude Code** | the CLI or the desktop app ([claude.com/claude-code](https://claude.com/claude-code)) |
| **Python 3.10+** | [python.org](https://www.python.org/downloads/) (Windows: tick "Add Python to PATH") |
| **ffmpeg** | Windows: `winget install -e --id Gyan.FFmpeg` · Mac: `brew install ffmpeg` · Linux: `sudo apt install ffmpeg` |
| **Node.js** *(recommended)* | helps YouTube downloads. Windows: `winget install -e --id OpenJS.NodeJS.LTS` · Mac: `brew install node` |

## Setup (once)
```bash
git clone https://github.com/hakoutech/hakou-clips.git
cd hakou-clips
python install.py
```
`install.py` creates a private Python environment (`.venv`) and installs everything (yt-dlp,
faster-whisper, OpenCV). It changes nothing else on your system. The first transcription
downloads the Whisper speech model (~500 MB) once.

## Use it
Open the folder in Claude Code and say:

> **clip this video: https://www.youtube.com/watch?v=...**

Claude then works through the steps on its own:

1. **Downloads the audio and transcribes it** with word-level timestamps.
2. **Picks the best 3–8 moments.** Each is a self-contained idea that opens on a hook and ends on a payoff.
3. **Cuts them to 9:16** and reframes around the speaker → `output/<video>/clips/`
4. **Edits them** (zooms + captions + sound effects) → `output/<video>/edited/`
5. **Gets them ready to post** → `output/<video>/post/`: each video is encoded to Instagram's
   Reels spec and named after its title, next to a `.txt` of the same name with its title,
   description and hashtags.
6. **Hands you a table** of clips with their titles, descriptions and hashtags.

You can also say things like:
- "clip this but only give me the 3 best" · "clips under 30 seconds"
- "don't edit them, just cut" · "no sound effects" · "captions lower / not all caps"
- "use #00E5FF as the caption colour"
- "clip this local file: C:/videos/podcast.mp4"

## Running it by hand (optional)
```bash
python run.py fetch "<url or file>"          # audio + transcript
# ...write output/<project>/clips.json (Claude does this; format in .claude/skills/clip-video/references/picking-moments.md)
python run.py cut  <project>                 # vertical clips
python run.py edit <project>                 # simple edit
python run.py post <project>                 # title, description and hashtags per clip
python run.py find <project> "exact phrase"  # word-accurate timestamps
python run.py brand <project> --accent "#FFD60A"
```

## Gameplay and streams
Cropping around a face suits podcasts and interviews. For gameplay just say so:
"clip this gameplay: <link>". Claude then uses the game layout, or run it by hand:
```bash
python run.py cut <project> --layout game --preview    # check output/<project>/layout-preview.jpg
python run.py cut <project>                            # the layout is remembered
```
| `--layout` | Result |
|---|---|
| `auto` (default) | crop around the speaker's face |
| `game` | picks for you: `split` when a facecam is found, otherwise `gameplay` |
| `split` | webcam on top, game below, with a white title banner on the seam. The webcam is found automatically, or give `--facecam x,y,w,h` |
| `gameplay` | the middle of the game fills the screen (`--crop-x 0..1` to shift it) |
| `fit` | the whole frame on a blurred background |

The banner shows each clip's short `label` from `clips.json` (2–6 words, e.g. "Beating the
final boss on 1 HP"). Change it and run `edit` again; `edit --banner off` removes it, and
`--banner on` puts it near the top of non-split clips too. Emoji are left out, because the bundled
font has none.

**Zoom onto the HUD (optional).** With a fixed layout, a clip can zoom onto one part of the screen
for a few seconds, like the money counter the moment it jumps. Ask Claude ("zoom on the money
when he gets paid"), or add it to the clip in `clips.json` yourself:
```json
"focus": [{"from": 130.2, "to": 133.0, "box": [1450, 40, 420, 90]}]
```
`from`/`to` are seconds in the source video and `box` is `x, y, width, height` in its pixels.

Videos with little or no talking work too. The transcript step then also writes
`transcript/activity.txt` (the loudest moments of the audio), and Claude checks what is on screen
with `python run.py frames <project> --at 41,96,188` before picking. Those picks are less certain
than ones made from speech.

## Titles, descriptions and hashtags
`python run.py post <project>` fills `output/<project>/post/` with one pair per clip:
```
post/
  Why This Marathon Runner Never Stretches Before a Race.mp4
  Why This Marathon Runner Never Stretches Before a Race.txt
```
Each `.txt` is UTF-8 and always has this layout, so an automation (n8n, Make, Zapier) can read it:
```
TITLE
Why This Marathon Runner Never Stretches Before a Race

DESCRIPTION
She has run 40 marathons without a single warm-up stretch.
Would you try it?

HASHTAGS
#marathon #running #fitnesstips #sports #shorts
```
Upload the `post` folder and match each video to the `.txt` with the same name. Take the title
from the `.txt`, not the file name: characters a file name can't hold (`: ? / " *`) are left out
of it. To change the wording, ask Claude or edit `clips.json`, then run `post` again
(`--clips 2` for one clip); the pair under the old title is removed.

**Instagram-safe video.** Instagram's API rejects many uploads with `ProcessingFailedError`, so
`post` encodes every clip once to the Reels spec:
- H.264 High 4.2 at a constant 30 fps, with a keyframe every 2 s
- AAC 128 kbps, 48 kHz stereo, at the -14 LUFS loudness the edit set
- MP4 with the index (moov) at the front and no edit list
- video capped at 4.5 Mbps, so a 60 s clip comes out at about 25–35 MB

The encode takes about 1–2× each clip's length. Each file is checked with ffprobe before it's
put in place, and each clip prints its size, length, and average and peak bitrate. If a file
breaks the spec, `post` stops with an error, so a broken or half-written file never lands in
`post/` or the copy folder.

To have every finished pair copied to a folder of your own as well (one your uploader watches,
for example), create `personal/settings.json` (gitignored):
```json
{"copy_to": "D:/Clips", "instagram_max_mbps": 4.5}
```
- `copy_to`: the folder. Pass `--copy-to <folder>` instead for one run (`--copy-to off` skips
  it). Each file appears there whole, never half-copied, and the `.txt` arrives before its `.mp4`.
- `instagram_max_mbps`: the video bitrate cap, 4.5 when left out. Lower it for smaller files,
  raise it for more detail in busy footage. One busy second can carry up to about 3× the cap, and
  `post` stops if that passes Instagram's 25 Mbps peak, so keep it at 8 or less.

## The simple edit
- **Zooms**: it opens with a quick zoom-out, then alternates wide and punched-in framing
  every few seconds on sentence ends, with a slow push in between. It always scales around
  the face.
- **Captions**: 1–3 words at a time in bold uppercase (Montserrat), popping in as they're spoken.
  The current word lights up in the accent colour, and key words stay highlighted. An `.srt` is
  included too.
- **Brand colours**: Claude uses the creator's known brand colour if it's confident about it.
  Otherwise the accent is pulled from the video's own colours, and it falls back to a classic
  short-form yellow.
- **Swearing**: bleeped by default. The word is replaced by a beep and masked in the captions
  (`F*****`). Edit the word list in `assets/profanity.txt`, or keep the swearing with `--no-bleep`.
- **Sound**: at most 2 quiet whooshes per clip. Swap in your own by dropping
  files into `assets/sfx/` (see the README there).
- **Your outro (optional)**: put a video at `personal/outro.mp4` and it is added to the end of
  every edited clip. The `personal/` folder is gitignored, so your outro never gets committed.
  Make it 1080x1920 and short (1–3 s); other shapes get black bars. `edit --outro off` skips it,
  `edit --outro other.mp4` uses a different file. Raw cuts (`post --from clips`) have no outro.
- **Cover**: platforms use the first frame as the thumbnail, and clips often open on a black,
  white or coloured transition. So the first 2 frames (~0.07 s) show a cover instead: a clean,
  sharp frame from the clip's opening seconds with its label in a big white banner (placed
  inside the 3:4 crop the Instagram grid shows). It's also saved as `edited/<clip>.jpg`. Pick the
  moment yourself with `"cover_at": 12.5` (seconds into the clip) in `clips.json`, or turn it off
  with `edit --cover off`.
- **Logo (optional)**: `edit --logo tag.png` keeps an image on screen for the whole clip, e.g. a
  channel tag a clipping campaign asks for. The project remembers it; `--logo off` removes it.
  Move or resize it with `--logo-y 1540 --logo-width 560` (pixels on the 1080x1920 frame).

### Two render engines
| | `--engine python` (default) | `--engine remotion` |
|---|---|---|
| Look | same plan, same zooms, captions and audio | same (CSS text rendering) |
| Speed (20 s clip) | ~20 s | ~3 min |
| Extra install | none | Node.js + `python install.py --remotion` |
| License | MIT | Remotion is free for individuals and small companies; [larger companies need a license](https://www.remotion.dev/license) |

## Speed
Measured on a mid-range Windows laptop (CPU only):

| Video | Transcribe | Cut 6–7 clips | Simple edit |
|---|---|---|---|
| 10-min talking head | ~1.5 min | ~2.5 min | about as long as each clip |
| 88-min podcast | ~14 min | ~5 min | about as long as each clip |

The very first run also downloads the Whisper speech model (~500 MB) once. With an NVIDIA GPU,
`python run.py fetch <url> --device cuda` is faster (it needs the CUDA libraries).

## Troubleshooting
| Problem | Fix |
|---|---|
| `Sign in to confirm you're not a bot` | `python run.py fetch <url> --cookies-from-browser chrome` (or `firefox` / `edge`) |
| `ffmpeg not found` | install ffmpeg (see above), then **open a new terminal** |
| The download fails after a YouTube change | `.venv` pip upgrade: `python install.py` (it updates yt-dlp) |
| Captions are in the wrong place | ask Claude "move captions higher/lower", or use `--caption-y` |
| Wrong language detected | `python run.py fetch <url> --lang en --retranscribe` |

## Folder layout
```
.claude/skills/clip-video/   the skill Claude follows (SKILL.md + references)
clipper/                     python steps: fetch, cut, reframe, brand, plan, edit, post, sfx, find
remotion/                    optional Remotion render engine
assets/                      fonts (OFL), face-detection model (MIT), sound effects
personal/                    your own files, like outro.mp4 (gitignored)
output/                      your projects (gitignored)
```

## Please clip responsibly
Only clip and post videos you own or have permission to use. Respect creators' rights and each
platform's rules.

## Credits and licenses
- Code: MIT (see `LICENSE`). Based on an MIT-licensed open-source project, the Claude Clipping Tool.
- [Montserrat](https://github.com/JulietaUla/Montserrat) font: SIL Open Font License 1.1.
- [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) face detector: MIT.
- Built on [yt-dlp](https://github.com/yt-dlp/yt-dlp), [faster-whisper](https://github.com/SYSTRAN/faster-whisper),
  [OpenCV](https://opencv.org), [FFmpeg](https://ffmpeg.org) and, optionally, [Remotion](https://www.remotion.dev).
