"""Step 5: make the clips ready to publish. Every clip gets its title, description and hashtags.

    python run.py post <project> [--clips 1,3] [--from edited|clips] [--copy-to <folder>|off]

Reads title / description / hashtags from clips.json and writes, in output/<project>/post/:
    <Title>.mp4   the edited clip (or the raw cut), copied without re-encoding
    <Title>.txt   its title, description and hashtags, in this fixed format:

        TITLE
        <the title>

        DESCRIPTION
        <the description, one or more lines>

        HASHTAGS
        #one #two #three

Each .mp4 and its .txt share the same name. The file name is the title minus characters a file
name cannot hold (: ? / etc.), so read the real title from the .txt. Files are UTF-8 without BOM,
with \\n line ends. Run it again after changing the wording in clips.json; it takes seconds, and
the pair under an old title is removed.

Each pair is also copied to a folder of your choice when you set one: `--copy-to <folder>`, or
once for good in personal/settings.json (gitignored):  {"copy_to": "D:/Clips"}
"""
import argparse
import re
import shutil
from pathlib import Path

from .common import ROOT, die, ffmpeg, load_json, project_dir, save_json

SETTINGS = ROOT / 'personal' / 'settings.json'

TITLE_MAX = 70          # longer titles get cut off in the Shorts / Reels feed
BAD_CHARS = r'<>:"/\|?*'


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


def copy_dest(arg):
    """Folder to copy each pair to: --copy-to, else "copy_to" in personal/settings.json, else none."""
    if arg and arg.lower() in ('off', 'none', 'no'):
        return None
    folder = arg or (load_json(SETTINGS) or {}).get('copy_to')
    if not folder:
        return None
    dest = Path(folder).expanduser()
    try:
        dest.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        die(f'cannot create the copy folder {dest}: {e}')
    return dest


def post_text(title, desc, tags):
    return (f"TITLE\n{title}\n\nDESCRIPTION\n{desc}\n\n"
            f"HASHTAGS\n{' '.join('#' + t for t in tags)}\n")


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
    dest = copy_dest(a.copy_to)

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
        prev = meta.get('post_file')
        if prev and prev != out.name:              # the title changed: drop the old pair
            for folder in filter(None, (out_dir, dest)):
                for f in (folder / prev, (folder / prev).with_suffix('.txt')):
                    f.unlink(missing_ok=True)
        ffmpeg('-i', src, '-map', '0', '-c', 'copy', '-movflags', '+faststart',
               '-metadata', f'title={title}', '-metadata', f'description={desc}', out)
        out.with_suffix('.txt').write_text(post_text(title, desc, tags), encoding='utf-8', newline='\n')
        meta['post_file'] = out.name
        save_json(mpath, meta)
        made.append(out)
        if dest:
            for f in (out, out.with_suffix('.txt')):
                shutil.copy2(f, dest / f.name)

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
        for w in warn:
            print(f'      WARNING {w}')
        notes += bool(warn)

    if not made:
        die('nothing to publish')
    if not want:                                   # full run: remove leftovers from older runs
        keep = {p.name.lower() for p in made} | {p.with_suffix('.txt').name.lower() for p in made}
        for f in out_dir.iterdir():
            if f.suffix.lower() in ('.mp4', '.txt') and f.name.lower() not in keep:
                f.unlink()
                print(f'   removed old {f.name}')

    print(f'\nDONE: {len(made)} clip(s) ready in {out_dir}  (upload this folder)')
    if dest:
        print(f'      and copied to {dest}')
    if notes:
        print(f'{notes} clip(s) have a warning above. Fix the wording in clips.json and run this again')


if __name__ == '__main__':
    main()
