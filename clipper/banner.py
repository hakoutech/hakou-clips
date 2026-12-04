"""The title banner: a white rounded box with a short title in black, drawn on the seam between
the facecam and the game in split layout (the usual "streamer short" look).

The text is rendered by libass (the same Montserrat as the captions) on a white canvas; the box
is drawn around the measured text, so it always fits snugly.
"""
import os
import re
import tempfile
from pathlib import Path

import cv2
import numpy as np

from .common import ASSETS, ffmpeg

FONTS = ASSETS / 'fonts'
SIZE, MIN_SIZE = 64, 44           # font px for a 1080-wide frame
PAD_X, PAD_Y, RADIUS, MARGIN = 34, 16, 18, 40
# the bundled font has no emoji or pictographs: drop them instead of drawing empty boxes
NO_GLYPH = re.compile('[\U0001F000-\U0001FAFF☀-➿️‍⬀-⯿]')


def clean_label(text):
    return re.sub(r'\s+', ' ', NO_GLYPH.sub('', str(text or ''))).strip()


def _render_text(lines, size, canvas_w, workdir):
    """Black text on white via libass. Returns a 0..1 ink mask cropped to the text."""
    h = int(size * 1.5 * len(lines) + size)
    body = r'\N'.join(l.replace('{', '(').replace('}', ')') for l in lines)
    ass = Path(workdir) / 'banner.ass'
    ass.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {canvas_w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: B,Montserrat ExtraBold,{size},&H00000000,&H00000000,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:05.00,B,,0,0,0,,{{\\pos({canvas_w // 2},{h // 2})}}{body}
""", encoding='utf-8')
    png = Path(workdir) / 'banner-text.png'
    fonts_rel = os.path.relpath(FONTS, workdir).replace('\\', '/')
    cwd = os.getcwd()
    try:                                    # the ass filter wants short relative paths on Windows
        os.chdir(workdir)
        ffmpeg('-f', 'lavfi', '-i', f'color=white:s={canvas_w}x{h}:d=1', '-vf',
               f'ass={ass.name}:fontsdir={fonts_rel}', '-frames:v', '1', png.name)
    finally:
        os.chdir(cwd)
    ink = 1 - cv2.imread(str(png), cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255
    ys, xs = np.nonzero(ink > 0.02)
    if not len(xs):
        return None
    return ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def _two_lines(text):
    words = text.split()
    if len(words) < 2:
        return [text]
    best = min(range(1, len(words)), key=lambda i: abs(len(' '.join(words[:i])) - len(' '.join(words[i:]))))
    return [' '.join(words[:best]), ' '.join(words[best:])]


def make(text, frame_w, workdir=None, scale=1.0):
    """RGBA banner image (numpy, uint8) sized for a frame `frame_w` wide, or None.
    `scale` enlarges the text and box (the cover uses a bigger one); it still fits the frame."""
    text = clean_label(text)
    if not text:
        return None
    k = frame_w / 1080 * scale
    max_w = frame_w - 2 * round(MARGIN * frame_w / 1080 + PAD_X * k)
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        size = round(SIZE * k)
        ink = _render_text([text], size, frame_w * 2, tmp)
        if ink is not None and ink.shape[1] > max_w:          # too wide: smaller, or two lines
            size2 = int(size * max_w / ink.shape[1])
            if size2 >= round(MIN_SIZE * k):
                ink = _render_text([text], size2, frame_w * 2, tmp)
            else:
                lines = _two_lines(text)
                ink = _render_text(lines, size, frame_w * 2, tmp)
                if ink is not None and ink.shape[1] > max_w:
                    ink = _render_text(lines, max(int(size * max_w / ink.shape[1]), 8), frame_w * 2, tmp)
    if ink is None:
        return None
    th, tw = ink.shape
    px, py, r = round(PAD_X * k), round(PAD_Y * k), round(RADIUS * k)
    bw, bh = tw + 2 * px, th + 2 * py
    ss = 4                                                    # supersample for smooth corners
    box = np.zeros((bh * ss, bw * ss), np.uint8)
    R = r * ss
    cv2.rectangle(box, (R, 0), (bw * ss - R - 1, bh * ss - 1), 255, -1)
    cv2.rectangle(box, (0, R), (bw * ss - 1, bh * ss - R - 1), 255, -1)
    for cx, cy in ((R, R), (bw * ss - R - 1, R), (R, bh * ss - R - 1), (bw * ss - R - 1, bh * ss - R - 1)):
        cv2.circle(box, (cx, cy), R, 255, -1)
    alpha = cv2.resize(box, (bw, bh), interpolation=cv2.INTER_AREA)
    shade = np.full((bh, bw), 255, np.float32)
    shade[py:py + th, px:px + tw] *= 1 - ink
    img = np.dstack([shade, shade, shade, alpha.astype(np.float32)])
    return np.clip(img, 0, 255).astype(np.uint8)


class Overlay:
    """Pastes a banner centred at (cx, cy) onto BGR frames."""

    def __init__(self, img, frame_w, frame_h, cy):
        h, w = img.shape[:2]
        self.x0 = max(0, (frame_w - w) // 2)
        self.y0 = int(min(max(0, cy - h // 2), frame_h - h))
        self.rgb = img[:, :, :3].astype(np.float32)
        self.a = img[:, :, 3:4].astype(np.float32) / 255
        self.h, self.w = h, w

    def apply(self, frame):
        out = frame if frame.flags.writeable else frame.copy()
        roi = out[self.y0:self.y0 + self.h, self.x0:self.x0 + self.w].astype(np.float32)
        out[self.y0:self.y0 + self.h, self.x0:self.x0 + self.w] = \
            (roi * (1 - self.a) + self.rgb * self.a + 0.5).astype(np.uint8)
        return out


def load_logo(path, frame_w, frame_h, width, cy):
    """An image (PNG with or without transparency, or JPG) scaled to `width` px and centred
    horizontally on line `cy`, as an Overlay. Used for a channel tag that must stay on screen."""
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None:
        return None
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if img.shape[2] == 3:
        img = np.dstack([img, np.full(img.shape[:2], 255, np.uint8)])
    width = min(int(width), frame_w)
    height = max(1, round(img.shape[0] * width / img.shape[1]))
    img = cv2.resize(img, (width, height), interpolation=cv2.INTER_AREA)
    return Overlay(img, frame_w, frame_h, cy)


def position(meta, frame_h, mode):
    """Centre line of the banner: the seam in split layout. None = no banner for this clip."""
    # split shots zoom around the seam, so their focus point sits on it
    seam = next((round(s['focus'][1]) for s in meta.get('shots', []) if s.get('mode') == 'split'), None)
    if mode == 'off' or (mode == 'auto' and seam is None):
        return None
    return seam if seam is not None else round(frame_h * 0.18)
