"""Step 4 (optional): a simple, clean edit of each cut clip: smooth zooms, word-by-word captions
in the video's brand colours, and 1-2 subtle whooshes. Loudness normalised for phones.

    python run.py edit <project>                         # every clip, python engine
    python run.py edit <project> --clips 2               # one clip
    python run.py edit <project> --engine remotion       # same edit drawn by Remotion (python install.py --remotion)
    options: --no-zoom  --no-captions  --sfx auto|light|none  --no-upper  --caption-y 1270  --size 96
             --banner auto|on|off   (title banner on the seam of split-layout clips)
             --outro <file>|off     (default: personal/outro.* when it exists, added to every clip)
             --cover on|off         (cover frame with the label as frame 0, also saved as .jpg)
             --logo <image>|off  --logo-y 1540  --logo-width 560
                                    (an image on screen the whole clip, e.g. a campaign's channel tag;
                                     remembered in the project)

Writes edited/NN-title.mp4, edited/NN-title.jpg (its cover) and NN-title.srt (captions file for
platforms that want one).
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from . import banner as bannerlib
from . import brand as brandlib
from . import cover as coverlib
from . import plan as planlib
from .common import ASSETS, ROOT, die, ffmpeg, load_json, need, probe, project_dir, save_json
from .sfx import SFX_DIR

FONTS = ASSETS / 'fonts'
PERSONAL = ROOT / 'personal'        # the user's own files (gitignored), e.g. personal/outro.mp4
VIDEO_EXT = ('.mp4', '.mov', '.m4v', '.mkv', '.webm')


# ---------------- shared: audio mix ----------------

def mix_audio(clip_mp4, cues, out_wav, duration, bleeps=()):
    """Voice + SFX cues -> loudness-normalised stereo wav (-14 LUFS, -1.5 dBTP).
    `bleeps` are [start, end] spans where the voice is cut and a 1 kHz tone plays instead."""
    inputs = ['-i', str(clip_mp4)]
    when = '+'.join(f'between(t,{s:.3f},{e:.3f})' for s, e in bleeps)
    mute = f"volume=0:enable='{when}'," if bleeps else ''
    chains = [f'[0:a]aresample=48000,aformat=channel_layouts=stereo,{mute}'
              'highpass=f=70,acompressor=threshold=-20dB:ratio=2.5:attack=8:release=120:makeup=2[v]']
    labels = ['[v]']
    if bleeps:
        chains.append(f"sine=frequency=1000:sample_rate=48000:duration={duration:.3f},"
                      f"aformat=channel_layouts=stereo,volume=1.1,volume=0:enable='not({when})'[bleep]")
        labels.append('[bleep]')
    for k, c in enumerate(cues, 1):
        inputs += ['-i', str(SFX_DIR / c['file'])]
        delay = int(c['at'] * 1000)
        vol = c['gain_db'] + c.get('norm_db', 0)
        chains.append(f"[{k}:a]atrim=start={c['offset']:.3f}:duration={c['length']:.3f},asetpts=PTS-STARTPTS,"
                      f"aresample=48000,aformat=channel_layouts=stereo,volume={vol:.2f}dB,"
                      f"afade=t=out:st={max(0, c['length'] - 0.06):.3f}:d=0.06,adelay={delay}|{delay}[s{k}]")
        labels.append(f'[s{k}]')
    chains.append(''.join(labels) + f'amix=inputs={len(labels)}:normalize=0:duration=first,'
                  f'loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,atrim=0:{duration:.3f}[out]')
    ffmpeg(*inputs, '-filter_complex', ';'.join(chains), '-map', '[out]', '-c:a', 'pcm_s16le', out_wav)


def write_srt(plan, path):
    def ts(t):
        ms = int(round(t * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'
    lines = []
    for i, g in enumerate(plan['captions'], 1):
        lines += [str(i), f"{ts(g['start'])} --> {ts(g['end'])}", ' '.join(w['text'] for w in g['words']), '']
    Path(path).write_text('\n'.join(lines), encoding='utf-8')


# ---------------- python engine ----------------

def ass_color(hex_rgb, alpha=0):
    r, g, b = brandlib.hex_to_rgb(hex_rgb)
    return f'&H{alpha:02X}{b:02X}{g:02X}{r:02X}'


def css_to_ass_size(px, font_file):
    """libass sizes text by (ascent + descent), CSS by the em box. Convert so both engines match."""
    import struct
    try:
        data = (FONTS / font_file).read_bytes()
        n = struct.unpack('>H', data[4:6])[0]
        tables = {data[12 + 16 * i:16 + 16 * i]: struct.unpack('>I', data[20 + 16 * i:24 + 16 * i])[0]
                  for i in range(n)}
        upm = struct.unpack('>H', data[tables[b'head'] + 18:tables[b'head'] + 20])[0]
        os2 = tables[b'OS/2']
        asc, desc = struct.unpack('>HH', data[os2 + 74:os2 + 78])   # usWinAscent / usWinDescent
        return round(px * (asc + desc) / upm)
    except Exception:
        return round(px * 1.2)


def write_ass(plan, path):
    st, br = dict(plan['caption_style']), plan['brand']
    W, H = plan['width'], plan['height']
    st['size'] = css_to_ass_size(st['size'], st['font_file'])
    white, accent, outline = ass_color(br['text']), ass_color(br['accent']), ass_color(br['outline'])
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{st['font']},{st['size']},{white},{white},{outline},&H64000000,0,0,0,0,100,100,1,0,1,{st['outline']},3,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    def t(sec):
        cs = int(round(sec * 100))
        h, cs = divmod(cs, 360000)
        m, cs = divmod(cs, 6000)
        s, cs = divmod(cs, 100)
        return f'{h}:{m:02d}:{s:02d}.{cs:02d}'
    events = []
    fps = plan['fps']
    for g in plan['captions']:
        g0 = g['start'] - 1 / fps
        parts = []
        for i, w in enumerate(g['words']):
            a = max(0, int((w['s'] - 1 / fps - g0) * 1000))
            nxt = g['words'][i + 1]['s'] if i + 1 < len(g['words']) else None
            b = int(((nxt if nxt is not None else g['end'] + 1) - g0) * 1000)
            col = accent if w.get('emph') else white
            # hidden until spoken, then pops up (vertical squash -> full + fade), active word in accent colour
            tag = (f'{{\\alpha&HFF&\\fscy60\\1c{accent}'
                   f'\\t({a},{a + 1},\\alpha&H00&)\\t({a},{a + 110},0.6,\\fscy100)'
                   f'\\t({b},{b + 1},\\1c{col})}}')
            parts.append(tag + w['text'].replace('{', '(').replace('}', ')'))
        text = f"{{\\pos({W // 2},{st['y']})}}" + ' '.join(parts)
        events.append(f"Dialogue: 0,{t(g0)},{t(g['end'])},Cap,,0,0,0,,{text}")
    Path(path).write_text(head + '\n'.join(events) + '\n', encoding='utf-8')


def render_python(clip_mp4, plan, audio_wav, out_mp4, workdir, overlay=None, cover=None, logo=None):
    need('ffmpeg')
    W, H = plan['width'], plan['height']
    ass = workdir / f'{out_mp4.stem}.ass'
    write_ass(plan, ass)
    fonts_rel = os.path.relpath(FONTS, workdir).replace('\\', '/')
    vf = f"ass={ass.name}:fontsdir={fonts_rel}" if plan['captions'] else 'null'
    dec = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', str(clip_mp4), '-f', 'rawvideo', '-pix_fmt', 'bgr24',
                            '-r', str(plan['fps']), '-s', f'{W}x{H}', '-'], stdout=subprocess.PIPE)
    tmp = out_mp4.with_suffix('.part.mp4')
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}',
                            '-r', str(plan['fps']), '-i', '-', '-i', str(audio_wav), '-vf', vf,
                            '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18',
                            '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-shortest',
                            '-movflags', '+faststart', str(tmp.resolve())],
                           stdin=subprocess.PIPE, cwd=workdir)
    cam = plan['cam']
    size = W * H * 3
    prev = None
    f = 0
    while True:
        buf = dec.stdout.read(size)
        if len(buf) < size:
            break
        frame = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
        s, x, y = cam[min(f, len(cam) - 1)]
        if abs(s - 1) > 1e-4:
            M = np.float32([[s, 0, x - x * s], [0, s, y - y * s]])
            out = cv2.warpAffine(frame, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        else:
            out = frame
        # light motion blur only while the camera is moving fast (snap zooms)
        if prev is not None and f > 0:
            vel = abs(s - cam[min(f - 1, len(cam) - 1)][0])
            if 0.012 < vel < 0.08:
                out = cv2.addWeighted(out, 0.7, prev, 0.3, 0)
        prev = out
        if cover is not None and f < coverlib.FRAMES:   # frame 0 is the thumbnail on most platforms
            out = cover
        else:
            if overlay:             # drawn after the zoom, so the banner itself never moves
                out = overlay.apply(out)
            if logo:                # the cover already carries it
                out = logo.apply(out)
        enc.stdin.write(out.tobytes())
        f += 1
    enc.stdin.close()
    dec.wait()
    if enc.wait() != 0:
        die('python engine: ffmpeg encode failed')
    tmp.replace(out_mp4)


# ---------------- remotion engine ----------------

REMOTION = ROOT / 'remotion'


def render_remotion(clip_mp4, plan, audio_wav, out_mp4, workdir, overlay=None, cover=None, logo=None):
    npx = shutil.which('npx')
    if not npx:
        die('Node.js is needed for --engine remotion. Install Node, then: python install.py --remotion')
    if not (REMOTION / 'node_modules').exists():
        die('Remotion is not installed yet. Run: python install.py --remotion')
    pub = REMOTION / 'public'
    pub.mkdir(exist_ok=True)
    tag = f'clip-{os.getpid()}-{out_mp4.stem[:20]}.mp4'
    shutil.copy2(clip_mp4, pub / tag)
    font_pub = pub / 'fonts'
    font_pub.mkdir(exist_ok=True)
    ff = plan['caption_style']['font_file']
    if not (font_pub / ff).exists():
        shutil.copy2(FONTS / ff, font_pub / ff)
    props = dict(plan, src=tag)
    props_file = workdir / f'{out_mp4.stem}.props.json'
    save_json(props_file, props)
    silent = workdir / f'{out_mp4.stem}.remotion.mp4'
    cmd = [npx, 'remotion', 'render', 'src/index.ts', 'Clip', str(silent.resolve()),
           f'--props={props_file.resolve()}', '--muted', '--codec=h264', '--crf=18',
           '--concurrency=50%', '--log=error']
    r = subprocess.run(cmd, cwd=REMOTION, shell=(os.name == 'nt'))
    (pub / tag).unlink(missing_ok=True)
    if r.returncode != 0 or not silent.exists():
        die('remotion render failed (see output above)')
    if overlay or logo or cover is not None:  # banner, logo and cover go on top as still images
        inputs, chain, last, pngs = ['-i', silent], [], '[0:v]', []
        for name, ov in (('banner', overlay), ('logo', logo)):
            if not ov:
                continue
            png = workdir / f'{out_mp4.stem}.{name}.png'
            cv2.imwrite(str(png), np.dstack([ov.rgb.astype(np.uint8), (ov.a * 255).astype(np.uint8)]))
            inputs += ['-i', png]
            pngs.append(png)
            chain.append(f'{last}[{len(pngs)}:v]overlay={ov.x0}:{ov.y0}[{name}]')
            last = f'[{name}]'
        if cover is not None:
            png = workdir / f'{out_mp4.stem}.cover.png'
            cv2.imwrite(str(png), cover)
            inputs += ['-i', png]
            pngs.append(png)
            chain.append(f"{last}[{len(pngs)}:v]overlay=0:0:enable='lt(n,{coverlib.FRAMES})'[c]")
            last = '[c]'
        ffmpeg(*inputs, '-i', audio_wav, '-filter_complex', ';'.join(chain), '-map', last,
               '-map', f'{len(pngs) + 1}:a', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18',
               '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart',
               out_mp4)
        for png in pngs:
            png.unlink(missing_ok=True)
    else:
        ffmpeg('-i', silent, '-i', audio_wav, '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac',
               '-b:a', '192k', '-shortest', '-movflags', '+faststart', out_mp4)
    silent.unlink(missing_ok=True)


# ---------------- outro ----------------

def find_outro(arg):
    """The outro to add: --outro <file>, nothing for --outro off, else personal/outro.<ext> if present."""
    if arg and arg.lower() in ('off', 'none', 'no'):
        return None
    if arg:
        p = Path(arg).expanduser()
        if not p.is_file():
            die(f'outro not found: {p}')
        return p.resolve()
    found = sorted(p for p in PERSONAL.glob('outro.*') if p.suffix.lower() in VIDEO_EXT)
    return found[0] if found else None


def append_outro(out_mp4, outro, info, W, H, fps):
    """Re-encode out_mp4 with the outro after it. The outro is fitted to the clip's size and frame
    rate (letterboxed when its shape differs); its own audio is kept as it is, silence if it has none."""
    tmp = out_mp4.with_suffix('.outro.mp4')
    v = (f'[1:v]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,'
         f'setsar=1,fps={fps},format=yuv420p[ov]')
    afmt = 'aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo'
    a = (f'[1:a]{afmt}[oa]' if info.get('audio') else
         f'anullsrc=r=48000:cl=stereo,atrim=0:{info["duration"]:.3f},{afmt}[oa]')
    graph = ';'.join([f'[0:v]setsar=1,fps={fps},format=yuv420p[mv]', f'[0:a]{afmt}[ma]', v, a,
                      '[mv][ma][ov][oa]concat=n=2:v=1:a=1[v][a]'])
    ffmpeg('-i', out_mp4, '-i', outro, '-filter_complex', graph, '-map', '[v]', '-map', '[a]',
           '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p',
           '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', tmp)
    tmp.replace(out_mp4)


# ---------------- logo ----------------

LOGO_Y, LOGO_W = 1540, 560


def resolve_logo(pdir, a):
    """The logo to keep on screen: --logo <file> (copied into the project and remembered),
    --logo off (forgets it), else what the project remembers. Returns {file, y, width} or None."""
    pj = pdir / 'project.json'
    project = load_json(pj, {}) or {}
    cfg = project.get('logo')
    if a.logo and a.logo.lower() in ('off', 'none', 'no'):
        project.pop('logo', None)
        save_json(pj, project)
        return None
    if a.logo:
        src = Path(a.logo).expanduser()
        if not src.is_file():
            die(f'logo not found: {src}')
        dst = pdir / f'logo{src.suffix.lower()}'
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        cfg = dict(cfg or {}, file=dst.name)
    if not cfg:
        return None
    cfg = dict(cfg, y=a.logo_y or cfg.get('y') or LOGO_Y, width=a.logo_width or cfg.get('width') or LOGO_W)
    if not (pdir / cfg['file']).is_file():
        die(f"the project's logo is missing: {pdir / cfg['file']}. Give it again with --logo <file>")
    if cfg != project.get('logo'):
        project['logo'] = cfg
        save_json(pj, project)
    return cfg


# ---------------- main ----------------

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('project')
    ap.add_argument('--clips', default=None)
    ap.add_argument('--engine', default='python', choices=['python', 'remotion'])
    ap.add_argument('--no-zoom', action='store_true')
    ap.add_argument('--no-captions', action='store_true')
    ap.add_argument('--sfx', default='auto', choices=['auto', 'light', 'none'])
    ap.add_argument('--no-upper', action='store_true', help='sentence case captions instead of UPPERCASE')
    ap.add_argument('--caption-y', type=int, default=1270, help='caption centre line in px (0-1920)')
    ap.add_argument('--size', type=int, default=96, help='caption font size in px')
    ap.add_argument('--no-bleep', action='store_true',
                    help='leave swearing as it is (default: beep it and mask the caption; '
                         'word list in assets/profanity.txt)')
    ap.add_argument('--banner', default='auto', choices=['auto', 'on', 'off'],
                    help='white title banner. auto: on the seam of split-layout clips only; '
                         'on: every clip (other layouts: near the top); off: never. '
                         'Text: "label" in clips.json, else the title')
    ap.add_argument('--outro', default=None,
                    help='video added to the end of every clip. Default: personal/outro.mp4 (or .mov etc.) '
                         'when it exists; "off" to leave it out')
    ap.add_argument('--cover', default='on', choices=['on', 'off'],
                    help='on: the first frames show a clean frame of the clip with its label (the '
                         'thumbnail platforms pick by default), also saved as edited/<clip>.jpg. '
                         'Pick the moment yourself with "cover_at" (seconds) in clips.json')
    ap.add_argument('--logo', default=None,
                    help='image kept on screen for the whole clip (e.g. a channel tag a campaign requires). '
                         'Remembered in the project; "off" removes it')
    ap.add_argument('--logo-y', type=int, default=None, help='logo centre line in px (default 1540)')
    ap.add_argument('--logo-width', type=int, default=None, help='logo width in px (default 560)')
    ap.add_argument('--out', default=None, help='output folder (default <project>/edited)')
    a = ap.parse_args()

    pdir = project_dir(a.project)
    clips_dir = pdir / 'clips'
    metas = sorted(clips_dir.glob('*.json'))
    if not metas:
        die('no cut clips yet. Run: python run.py cut ' + pdir.name)
    want = {int(x) for x in a.clips.split(',')} if a.clips else None
    out_dir = Path(a.out) if a.out else pdir / 'edited'
    out_dir.mkdir(parents=True, exist_ok=True)
    work = pdir / '.work'
    work.mkdir(exist_ok=True)

    from .cut import ensure_video
    brand = brandlib.resolve(pdir, ensure_video(pdir, load_json(pdir / 'project.json')))
    print(f"-> brand colours: accent {brand['accent']} ({brand['source']})")
    opts = {'zoom': not a.no_zoom, 'captions': not a.no_captions, 'sfx': a.sfx,
            'uppercase': not a.no_upper, 'caption_y': a.caption_y, 'size': a.size, 'bleep': not a.no_bleep}
    # banner text is read from clips.json now, so changing it needs no re-cut
    picks = {int(c.get('id', i)): c for i, c in
             enumerate((load_json(pdir / 'clips.json') or {}).get('clips', []), 1)}
    outro = find_outro(a.outro)
    outro_info = probe(outro) if outro else None
    if outro:
        if not outro_info.get('width'):
            die(f'the outro has no video track: {outro}')
        print(f"-> outro: {outro.name} ({outro_info['duration']:.1f}s) goes on the end of every clip")
    logo_cfg = resolve_logo(pdir, a)
    if logo_cfg:
        print(f"-> logo: {logo_cfg['file']} ({logo_cfg['width']}px wide at y={logo_cfg['y']}) on every frame")
    done = []
    for mpath in metas:
        meta = load_json(mpath)
        if want and meta['id'] not in want:
            continue
        clip_mp4 = clips_dir / meta['file']
        out = out_dir / meta['file']
        t0 = time.time()
        print(f"-> editing clip {meta['id']}: {meta['title']} ({a.engine} engine)")
        size = probe(clip_mp4)      # 1080x1920, or the source size for `cut --horizontal` clips
        meta.update(width=size['width'], height=size['height'])
        plan = planlib.build(meta, brand, opts)
        save_json(work / f"{meta['name']}.plan.json", {k: v for k, v in plan.items() if k != 'cam'})
        pick = picks.get(meta['id'], {})
        label = bannerlib.clean_label(pick.get('label') or pick.get('title') or meta.get('title'))
        overlay = None
        cy = bannerlib.position(meta, plan['height'], a.banner)
        if cy is not None:
            img = bannerlib.make(label, plan['width'], work)
            overlay = img is not None and bannerlib.Overlay(img, plan['width'], plan['height'], cy) or None
        logo = None
        if logo_cfg:
            logo = bannerlib.load_logo(pdir / logo_cfg['file'], plan['width'], plan['height'],
                                       logo_cfg['width'] * plan['width'] / 1080,
                                       logo_cfg['y'] * plan['height'] / 1920)
        cover = None
        if a.cover == 'on':         # the label sits where the video's banner is, so frame 2 doesn't jump
            seam = bannerlib.position(meta, plan['height'], 'auto')
            cover, cover_t = coverlib.make(clip_mp4, label, plan['width'], plan['height'], plan['duration'],
                                           cy if cy is not None else seam, work, pick.get('cover_at'))
            if logo:
                cover = logo.apply(cover.copy())
            coverlib.save_jpg(cover, out.with_suffix('.jpg'))
        wav = work / f"{meta['name']}.mix.wav"
        mix_audio(clip_mp4, plan['sfx'], wav, plan['duration'], plan['bleeps'])
        (render_remotion if a.engine == 'remotion' else render_python)(clip_mp4, plan, wav, out, work,
                                                                       overlay, cover, logo)
        if outro:                   # captions/.srt timings are unchanged: the outro comes after them
            append_outro(out, outro, outro_info, plan['width'], plan['height'], plan['fps'])
        if plan['captions']:
            write_srt(plan, out.with_suffix('.srt'))
        wav.unlink(missing_ok=True)
        sfx = ', '.join(f"{c['role']}@{c['at'] + 0:.1f}s" for c in plan['sfx']) or 'none'
        print(f"   ok {out.name}  zooms:{len(plan['transitions'])}  captions:{len(plan['captions'])}  "
              f"sfx: {sfx}  bleeps:{len(plan['bleeps'])}  ({time.time() - t0:.0f}s)")
        if overlay:
            print(f'      banner: "{label}"')
        if cover is not None:
            print(f"      cover: frame at {cover_t:.1f}s -> {out.with_suffix('.jpg').name}")
        if outro:
            print(f"      outro: +{outro_info['duration']:.1f}s")
        done.append(out)
    print(f'\nDONE: {len(done)} edited clip(s) in {out_dir}')


if __name__ == '__main__':
    main()
