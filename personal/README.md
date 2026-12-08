# Your own files

Put files that belong to you (not to the project) here. Everything in this folder except this
README is gitignored, so it never ends up in a commit or a fork.

| File | What it does |
|---|---|
| `outro.mp4` (or `.mov`, `.m4v`, `.mkv`, `.webm`) | Added to the end of every edited clip by `python run.py edit`. |
| `settings.json` | Your own settings. `{"copy_to": "D:/Clips"}` makes `python run.py post` also copy every finished clip and its `.txt` to that folder. `"instagram_max_mbps": 4.5` sets the video bitrate cap of the Instagram-safe encode `post` does (4.5 when left out). |

**Outro tips**
- Make it vertical, 1080x1920, so it fills the screen. Other shapes are letterboxed with black bars.
- Keep it short (1–3 s): it adds to every clip's length, and Shorts must stay under 60 s.
- Its sound plays as it is, so master it to roughly the clip loudness (about -14 LUFS).
- `edit --outro off` leaves it out for one run; `edit --outro path/to/other.mp4` uses another file.

This is not the same as `python run.py brand`, which only sets the caption colours.
