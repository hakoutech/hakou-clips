"""The cover: a clean, bright frame of the clip with its label on it, used as the first frames of
the edited video. Instagram, TikTok and Facebook show frame 0 as the thumbnail when no cover is
uploaded, and clips cut from compilations often open on a black, white or coloured transition.

The frame is picked from the first seconds of the cut clip (the hook): sharp, well exposed, with
real contrast and colour, and steady (not in the middle of a transition or a whip pan).
`cover_at` in clips.json (seconds into the clip) overrides the pick.
"""
import subprocess

import cv2
import numpy as np

from . import banner as bannerlib
from .common import die

FRAMES = 2              # cover frames at the start of the video (~0.07 s: a flash, but frame 0 is ours)
WINDOW = 8.0            # seconds of the clip searched for a cover
STEP = 0.2              # seconds between candidates
TOP_Y = 0.25            # label height on non-split clips (fraction of the frame), inside the 3:4 grid crop
LABEL_SCALE = 1.5       # the cover's label is bigger than the in-video banner: it must read on a grid tile


def _read(clip_mp4, W, H, start=0.0, duration=None, fps=None, frames=None):
    """BGR frames of the clip (from `start`, `duration` long, sampled at `fps`), as a generator."""
    cmd = ['ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{start:.3f}', '-i', str(clip_mp4)]
    if duration:
        cmd += ['-t', f'{duration:.3f}']
    if frames:
        cmd += ['-frames:v', str(frames)]
    vf = f'scale={W}:{H}' + (f',fps={fps}' if fps else '')
    cmd += ['-vf', vf, '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-']
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    size = W * H * 3
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            yield np.frombuffer(buf, np.uint8).reshape(H, W, 3)
    finally:
        proc.stdout.close()
        proc.wait()


def _measure(frame):
    """(brightness, contrast, colourfulness, sharpness, small grey) of a frame."""
    small = cv2.resize(frame, (216, 384), interpolation=cv2.INTER_AREA)
    grey = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    b, g, r = (small[:, :, i].astype(np.float32) for i in range(3))
    rg, yb = r - g, 0.5 * (r + g) - b
    colour = float(np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean()))
    sharp = float(cv2.Laplacian(grey, cv2.CV_64F).var())
    return float(grey.mean()), float(grey.std()), colour, sharp, grey.astype(np.float32)


def pick_frame(clip_mp4, W, H, duration):
    """The best cover candidate in the first seconds of the clip: (frame, seconds)."""
    window = min(WINDOW, max(duration * 0.6, 1.0))
    best, best_score, fallback, fallback_std = None, -1e9, None, -1
    prev_grey = None
    for i, frame in enumerate(_read(clip_mp4, W, H, 0.0, window, 1 / STEP)):
        t = i * STEP
        bright, contrast, colour, sharp, grey = _measure(frame)
        change = float(np.abs(grey - prev_grey).mean()) if prev_grey is not None else 0.0
        prev_grey = grey
        if contrast > fallback_std:
            fallback, fallback_std = (frame.copy(), t), contrast
        # black, white or single-colour (fades, flashes, wipes): never a cover
        if bright < 40 or bright > 215 or contrast < 30:
            continue
        score = (np.log1p(sharp) + contrast / 30 + colour / 45
                 - change / 12                      # mid-transition or whip pan
                 - abs(bright - 120) / 60           # well exposed
                 - t * 0.05)                        # a little earlier is better (the hook)
        if score > best_score:
            best, best_score = (frame.copy(), t), score
    pick = best or fallback
    if pick is None:
        die(f'could not read any frame of {clip_mp4.name} for the cover')
    return pick


def frame_at(clip_mp4, W, H, t):
    frame = next(_read(clip_mp4, W, H, max(0.0, float(t)), frames=1), None)
    if frame is None:
        die(f'cover_at {t}s is past the end of {clip_mp4.name}')
    return frame.copy()


def make(clip_mp4, label, W, H, duration, banner_y, workdir, at=None):
    """The cover (BGR, W x H) and the second it was taken from. The label sits where the video's own
    banner is (the seam in split layout), else near the top, inside the 3:4 grid crop."""
    if at is not None:
        frame, t = frame_at(clip_mp4, W, H, at), float(at)
    else:
        frame, t = pick_frame(clip_mp4, W, H, duration)
    img = bannerlib.make(label, W, workdir, LABEL_SCALE) if label else None
    if img is not None:
        y = banner_y if banner_y is not None else round(H * TOP_Y)
        frame = bannerlib.Overlay(img, W, H, y).apply(frame.copy())
    return frame, t


def save_jpg(frame, path):
    """JPEG next to the edited clip (written via imencode: cv2.imwrite fails on non-ASCII paths)."""
    ok, buf = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if ok:
        path.write_bytes(buf.tobytes())
