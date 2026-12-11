"""Step 5: make the clips ready to publish. Every clip gets its title, description and hashtags.

    python run.py post <project> [--clips 1,3] [--from edited|clips] [--copy-to <folder>|off]

Reads title / description / hashtags from clips.json and writes, in output/<project>/post/:
    <Title>.mp4   the edited clip (or the raw cut), encoded once to Instagram's Reels spec
    <Title>.txt   its title, description and hashtags, in this fixed format:

        TITLE
        <the title>

        DESCRIPTION
        <the description, one or more lines>

        HASHTAGS
        #one #two #three

Each .mp4 and its .txt share the same name. The file name is the title minus characters a file
name cannot hold (: ? / etc.), so read the real title from the .txt. Files are UTF-8 without BOM,
with \\n line ends. Run it again after changing the wording in clips.json (--clips 2 for one
clip); the pair under an old title is removed.

The encode follows Instagram's Reels spec, which the Graph API enforces with "ProcessingFailedError":
H.264 High 4.2, yuv420p, constant 30 fps, closed GOP with a keyframe every 2 s, at most 1920 px
wide; AAC 128 kbps 48 kHz stereo at the loudness `edit` set; MP4 with the moov atom first and no
edit list. Video is capped at 4.5 Mbps, so a 60 s clip is about 25-35 MB. It takes about 1-2x
the clip's length. Each file is checked with ffprobe before it is put in place, and one that
fails stops the run, so a broken or half-written file never reaches post/ or the copy folder.

Each pair is also copied to a folder of your choice when you set one: `--copy-to <folder>`, or
once for good in personal/settings.json (gitignored):  {"copy_to": "D:/Clips"}
The same file can change the video bitrate cap:  {"instagram_max_mbps": 4.5}
"""
import argparse
import functools
import json
import os
import re
import shutil
import struct
from pathlib import Path

from .common import ROOT, die, ffmpeg, load_json, need, probe, project_dir, run, save_json

SETTINGS = ROOT / 'personal' / 'settings.json'

TITLE_MAX = 70          # longer titles get cut off in the Shorts / Reels feed
BAD_CHARS = r'<>:"/\|?*'
MAX_MBPS = 4.5          # default video bitrate cap ("instagram_max_mbps" in personal/settings.json)
AUDIO_RATE = '120k'     # Instagram wants 128 kbps; ffmpeg's AAC encoder can land ~5% over its target


def file_title(title):
    """The title as a file name: the same words, minus what Windows and Drive cannot store."""
    name = ''.join(' ' if c in BAD_CHARS or ord(c) < 32 else c for c in title)
    return re.sub(r'\s+', ' ', name).strip(' .')[:120].strip(' .') or 'clip'


def clean_tags(tags):
    out = []
    for t in tags:
        t = re.sub(r'[^\w]', '', str(t), flags=re.UNICODE)
        if t and t.lower() not in (x.lower() for x in out):
            out.append(t)
    return out


def post_fields(clip):
    """(title, description, hashtags) for a clip. Older clips.json files only have `caption`,
    a line of text with the hashtags at its end, so split that."""
    title = re.sub(r'\s+', ' ', str(clip.get('title') or '')).strip()
    desc = str(clip.get('description') or '').strip()
    tags = clip.get('hashtags') or []
    if isinstance(tags, str):
        tags = tags.split()
    caption = str(clip.get('caption') or '')
    if not tags:
        tags = re.findall(r'#(\w+)', caption, flags=re.UNICODE)
    if not desc:
        desc = re.sub(r'\s*#\w+', '', caption, flags=re.UNICODE).strip()
    desc = '\n'.join(line.rstrip() for line in desc.replace('\r', '').split('\n'))
    return title, desc, clean_tags(tags)


def copy_dest(arg, settings):
    """Folder to copy each pair to: --copy-to, else "copy_to" in personal/settings.json, else none."""
    if arg and arg.lower() in ('off', 'none', 'no'):
        return None
    folder = arg or settings.get('copy_to')
    if not folder:
        return None
    dest = Path(folder).expanduser()
    try:
        dest.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        die(f'cannot create the copy folder {dest}: {e}')
    return dest


def max_mbps(settings):
    mbps = settings.get('instagram_max_mbps', MAX_MBPS)
    if not isinstance(mbps, (int, float)) or not 0 < mbps <= 25:
        die(f'"instagram_max_mbps" in {SETTINGS} must be a number of Mbps, above 0 and at most 25 '
            f'(default {MAX_MBPS})')
    return mbps


def post_text(title, desc, tags):
    return (f"TITLE\n{title}\n\nDESCRIPTION\n{desc}\n\n"
            f"HASHTAGS\n{' '.join('#' + t for t in tags)}\n")


# ---------------- Instagram-safe encode ----------------

@functools.lru_cache(maxsize=None)
def cfr_option():
    """-fps_mode replaced -vsync in ffmpeg 5.1 (and 9.0 dropped -vsync). Release builds print their
    number ('ffmpeg version 6.1.1', 'n5.1.2'); git builds ('N-127043-g...') only their libraries',
    and libavutil 57.28 is the one 5.1 shipped with."""
    need('ffmpeg')
    out = run(['ffmpeg', '-hide_banner', '-version']).stdout
    rel = re.search(r'^ffmpeg version n?(\d+)\.(\d+)', out, re.M)
    lib = re.search(r'^libavutil\s+(\d+)\.\s*(\d+)', out, re.M)
    if rel:
        new = (int(rel[1]), int(rel[2])) >= (5, 1)
    else:
        new = not lib or (int(lib[1]), int(lib[2])) >= (57, 28)
    return '-fps_mode' if new else '-vsync'


def instagram_encode(src, out, mbps, title, desc):
    """The one encode `post` does: src -> out (an .mp4 under another name), to Instagram's Reels
    spec. The audio keeps the loudness `edit` gave it (-14 LUFS)."""
    wide = ['-vf', 'scale=1920:-2'] if probe(src).get('width', 0) > 1920 else []
    ffmpeg('-i', src, '-map', '0:v:0', '-map', '0:a:0', *wide,
           '-c:v', 'libx264', '-profile:v', 'high', '-level:v', '4.2', '-pix_fmt', 'yuv420p',
           '-preset', 'medium', '-crf', '23', '-maxrate', f'{mbps:g}M', '-bufsize', f'{2 * mbps:g}M',
           '-g', '60', '-flags', '+cgop', '-r', '30', cfr_option(), 'cfr',
           '-c:a', 'aac', '-b:a', AUDIO_RATE, '-ar', '48000', '-ac', '2',
           '-movflags', '+faststart', '-use_editlist', '0',
           '-metadata', f'title={title}', '-metadata', f'description={desc}', '-f', 'mp4', out)


def mp4_boxes(f, start, end):
    """(type, payload start, end) of each MP4 box from `start` to `end` of an open file."""
    while start + 8 <= end:
        f.seek(start)
        size, kind = struct.unpack('>I4s', f.read(8))
        head = 8
        if size == 1:                                   # 64-bit size
            size, head = struct.unpack('>Q', f.read(8))[0], 16
        elif size == 0:                                 # runs to the end
            size = end - start
        if size < head:
            break
        yield kind.decode('latin-1'), start + head, start + size
        start += size


def has_box(f, start, end, path):
    """True when the nested boxes `path` (e.g. trak, edts, elst) are inside start..end."""
    return any(kind == path[0] and (len(path) == 1 or has_box(f, a, b, path[1:]))
               for kind, a, b in list(mp4_boxes(f, start, end)))


def instagram_check(path):
    """ffprobe a finished file against the Reels spec. Returns (problems, one-line summary)."""
    info = json.loads(run(['ffprobe', '-v', 'error', '-print_format', 'json', '-show_format',
                           '-show_streams', path]).stdout)
    v = next((s for s in info['streams'] if s['codec_type'] == 'video'), {})
    a = next((s for s in info['streams'] if s['codec_type'] == 'audio'), {})
    pkts = json.loads(run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                           'packet=dts_time,size', '-print_format', 'json', path]).stdout).get('packets', [])
    pkts = sorted((float(p['dts_time']), int(p['size'])) for p in pkts if p.get('dts_time', 'N/A') != 'N/A')
    peak = acc = j = 0                                  # most video bytes in any 1 s window
    for t, size in pkts:
        while j < len(pkts) and pkts[j][0] < t + 1:
            acc += pkts[j][1]
            j += 1
        peak = max(peak, acc)
        acc -= size
    with open(path, 'rb') as f:                         # ffprobe does not show the boxes
        top = list(mp4_boxes(f, 0, os.path.getsize(path)))
        elst = any(has_box(f, a0, b0, ('trak', 'edts', 'elst')) for k, a0, b0 in top if k == 'moov')
    kinds = [k for k, _, _ in top]

    size, dur = os.path.getsize(path), float(info['format'].get('duration') or 0)
    peak_mbps = peak * 8 / 1e6
    summary = (f'{size / 1e6:.1f} MB, {dur:.1f} s, avg {size * 8 / 1e6 / (dur or 1):.1f} Mbps, '
               f'peak {peak_mbps:.1f} Mbps')
    problems = []
    if v.get('codec_name') != 'h264':
        problems.append(f"video is {v.get('codec_name', 'missing')}, not h264")
    if v.get('avg_frame_rate') != '30/1':
        problems.append(f"avg_frame_rate is {v.get('avg_frame_rate')}, not 30/1")
    if int(v.get('width') or 0) > 1920:
        problems.append(f"{v['width']} px wide (max 1920)")
    if not a:
        problems.append('no audio stream')
    else:
        if a.get('codec_name') != 'aac' or a.get('sample_rate') != '48000':
            problems.append(f"audio is {a.get('codec_name')} at {a.get('sample_rate')} Hz, not aac at 48000 Hz")
        kbps = int(a['bit_rate']) / 1000 if str(a.get('bit_rate', '')).isdigit() else 0
        if not 0 < kbps <= 130:
            problems.append(f'audio is {kbps:.1f} kbps (max 130)' if kbps else 'audio bitrate unknown')
    if elst:
        problems.append('has an edit list (elst atom)')
    if 'moov' not in kinds or 'mdat' not in kinds or kinds.index('moov') > kinds.index('mdat'):
        problems.append('moov atom is not before mdat')
    if peak_mbps >= 25:
        problems.append(f'video peaks at {peak_mbps:.1f} Mbps in one second (max 25)')
    return problems, summary


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('project')
    ap.add_argument('--clips', default=None, help='comma list of clip ids, e.g. 1,3')
    ap.add_argument('--from', dest='src', choices=['edited', 'clips'], default=None,
                    help='which version to publish (default: the edited clip when there is one)')
    ap.add_argument('--copy-to', default=None,
                    help='also copy each .mp4 + .txt pair to this folder. Default: "copy_to" in '
                         'personal/settings.json; "off" to skip')
    a = ap.parse_args()
    settings = load_json(SETTINGS) or {}
    dest = copy_dest(a.copy_to, settings)
    mbps = max_mbps(settings)

    pdir = project_dir(a.project)
    picks = load_json(pdir / 'clips.json')
    if not picks or not picks.get('clips'):
        die(f'no clips.json in {pdir}')
    metas = {}
    for p in sorted((pdir / 'clips').glob('*.json')):
        m = load_json(p)
        metas[m['id']] = (p, m)
    if not metas:
        die('no cut clips yet. Run: python run.py cut ' + pdir.name)
    want = {int(x) for x in a.clips.split(',')} if a.clips else None
    out_dir = pdir / 'post'
    out_dir.mkdir(exist_ok=True)

    # names already taken by clips this run does not redo
    used = {m['post_file'].lower() for cid, (_, m) in metas.items()
            if m.get('post_file') and want and cid not in want}
    made, notes = [], 0
    for i, clip in enumerate(picks['clips'], 1):
        cid = int(clip.get('id', i))
        if want and cid not in want:
            continue
        if cid not in metas:
            print(f'   ! clip {cid} has not been cut yet, skipped')
            continue
        mpath, meta = metas[cid]
        src = next((p for p in ([pdir / a.src / meta['file']] if a.src else
                                [pdir / 'edited' / meta['file'], pdir / 'clips' / meta['file']]) if p.exists()), None)
        if not src:
            print(f'   ! clip {cid}: no video in {a.src or "edited/ or clips/"}, skipped')
            continue
        title, desc, tags = post_fields(clip)
        title = title or f'Clip {cid}'

        name, n = file_title(title), 1
        while f'{name}.mp4'.lower() in used:      # two clips with the same title
            n += 1
            name = f'{file_title(title)} ({n})'
        used.add(f'{name}.mp4'.lower())
        out = out_dir / f'{name}.mp4'
        print(f'-> clip {cid}: encoding "{name}" for Instagram ...')
        tmp = out.with_name(out.name + '.part')    # not *.mp4, so nothing watching the folder takes it
        instagram_encode(src, tmp, mbps, title, desc)
        problems, summary = instagram_check(tmp)
        if problems:
            tmp.unlink(missing_ok=True)
            die(f'{out.name} breaks the Instagram spec ({summary}):\n  - ' + '\n  - '.join(problems))
        prev = meta.get('post_file')
        if prev and prev != out.name:              # the title changed: drop the old pair
            for folder in filter(None, (out_dir, dest)):
                for f in (folder / prev, (folder / prev).with_suffix('.txt')):
                    f.unlink(missing_ok=True)
        txt = out.with_suffix('.txt')
        txt.write_text(post_text(title, desc, tags), encoding='utf-8', newline='\n')
        tmp.replace(out)
        meta['post_file'] = out.name
        save_json(mpath, meta)
        made.append(out)
        if dest:                                   # the .txt first, so the video never arrives alone,
            for f in (txt, out):                   # and each file appears whole or not at all
                part = dest / (f.name + '.part')
                shutil.copy2(f, part)
                part.replace(dest / f.name)

        warn = []
        if len(title) > TITLE_MAX:
            warn.append(f'title is {len(title)} characters (over {TITLE_MAX} gets cut off in the feed)')
        if len(title.split()) < 3:
            warn.append('title is under 3 words')
        if not desc:
            warn.append('no description')
        if len(tags) < 3:
            warn.append(f'only {len(tags)} hashtag(s)')
        print(f'   ok {out.stem}  (.mp4 + .txt, from {src.parent.name}, {len(tags)} hashtags)')
        print(f'      instagram check ok: {summary}')
        for w in warn:
            print(f'      WARNING {w}')
        notes += bool(warn)

    if not made:
        die('nothing to publish')
    if not want:                                   # full run: remove leftovers from older runs
        keep = {p.name.lower() for p in made} | {p.with_suffix('.txt').name.lower() for p in made}
        for f in out_dir.iterdir():
            if f.suffix.lower() in ('.mp4', '.txt', '.part') and f.name.lower() not in keep:
                f.unlink()
                print(f'   removed old {f.name}')

    print(f'\nDONE: {len(made)} clip(s) ready in {out_dir}  (upload this folder)')
    if dest:
        print(f'      and copied to {dest}')
    if notes:
        print(f'{notes} clip(s) have a warning above. Fix the wording in clips.json and run this again')


if __name__ == '__main__':
    main()
