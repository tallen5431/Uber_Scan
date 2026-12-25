#!/usr/bin/env python3
"""Lite's one card, painted straight onto a small panel: no browser.

    python3 rpi/lite_screen.py                      # find the panel, follow the rig
    python3 rpi/lite_screen.py --fb /dev/fb1        # ...this framebuffer
    python3 rpi/lite_screen.py --png card.png --case accept    # one frame, to a file
    python3 rpi/lite_screen.py --blank              # black the panel and exit

WHY A PROCESS OF ITS OWN, AND NOT A PAINTER INSIDE THE SCANNER. Lite's card was
lite/lite.html in Chromium, which commonly takes 150 MB on a board that may be a
Zero 2 W (lite/README.md). The card's words were already worked out outside the
scanner, from the server's event stream, and half of its status line can only
be said from there: "scanner stopped: ...", "scanner is off", the autopilot's
phases before the scanner exists, and "nothing from the camera for N s", which
is the page's own clock running while the scanner is wedged or dead. A painter
inside scan_pi's loop could say none of them, and an SPI panel keeps its last
frame after its writer dies: a crash would leave a green ACCEPT lit with
nothing to dim it. So this does exactly what the page does, from the same
place: it seeds from /api/status, follows /api/events (the replay with its
ageMs included), keeps its state with card_words.take — the page's take() —
and words the card with card_words.card_view, the page's render(), held to it
by one corpus (rpi/test_card_words.py). It decides nothing: every verdict,
rate and doubt arrives on the wire finished (scan_pi.emit). The scanner's
money loop is not touched, and server.js stays the supervisor, the watchdog
and the doors a phone sets the rig up through.

WHAT IT WRITES TO. The panel's framebuffer, found by name in
/sys/class/graphics/fb*/name (the number is probe order, and an HDMI head or a
Pi 5 moves it), with its bits per pixel and stride read from the same place and
the channel layout from the driver when it answers FBIOGET_VSCREENINFO:
RGB565 for an ST7796 or ILI9341 through the kernel's panel-mipi-dbi or fbtft,
32 for an HDMI or DSI head through vc4; 24 is packed too, though no panel here
was measured giving it (an ILI9488's 18-bit wire is the kernel's to convert,
and what it hands up is unmeasured). One os.pwrite per
change. No DRM master, no compositor, no thread: one select() loop with a
one-second tick for the clocks that move with nothing arriving.

FAILING SAFE. STARTING is drawn before anything is asked. A stream that drops
is NOT CONNECTED at once, never the last verdict left lit; a verdict older than
READ_STALE_MS is dimmed by the same tick that ages it. On SIGTERM or SIGINT,
and on any error, the panel is blacked before the process goes; the unit
lite/install.sh writes blacks it again after a stop it could not catch
(ExecStopPost=... --blank). No panel found is said once and the process exits
non-zero, so systemd tries again later and the voice and the offers log, which
are the scanner's, go on either way.

Stdlib, PIL and numpy only. It never imports scan_pi, nor cv2.
"""

import argparse
import fcntl
import functools
import glob
import http.client
import json
import os
import select
import signal
import socket
import struct
import sys
import time
import urllib.request

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import card_words as CW                                       # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, 'tests', 'fixtures', 'card-words.json')

# The names the panel's framebuffer can carry, matched at their start. The DRM
# drivers' fbdev is "<driver>drmfb" cut to 15 characters ("panel-mipi-dbid"
# for panel-mipi-dbi), fbtft's "fb_<chip>". vc4's own (the HDMI or DSI head)
# is NOT in the list: a rig with a monitor on HDMI and a 3.5" hat on SPI must
# paint the hat. Name it with --fb-name vc4 (or --fb /dev/fb0) to use it.
PANEL_NAMES = ('panel-mipi-dbi', 'fb_ili9341', 'fb_ili9486', 'fb_st7789v', 'ili9486',
               'ili9341', 'mi0283qt', 'st7735r', 'st7789v')
DEFAULT_SIZE = (480, 320)
FB_SYS = '/sys/class/graphics'

# The page's colours (lite.html :root and its light table), so ACCEPT is the
# same green on the glass as in the browser.
THEMES = {
    'dark': {'bg': '#0b0f14', 'text': '#eef4fb', 'muted': '#9fb3c9', 'line': '#5d738d',
             'card': '#141c26', 'go': '#33ff88', 'go-fill': '#0e4a2a', 'warn': '#ffce4b',
             'warn-fill': '#5a3d06', 'no': '#ff5468', 'no-fill': '#5a1520',
             'doubt': '#c9b6f2', 'doubt-fill': '#2e2547', 'bad': '#ff5468'},
    'light': {'bg': '#f4f6f9', 'text': '#0b1620', 'muted': '#44566a', 'line': '#8a9bb0',
              'card': '#ffffff', 'go': '#0b7a3b', 'go-fill': '#d5f5e1', 'warn': '#8a5a00',
              'warn-fill': '#ffefc2', 'no': '#b4122a', 'no-fill': '#ffd9de',
              'doubt': '#5b3fa8', 'doubt-fill': '#ebe3ff', 'bad': '#b4122a'},
}
# The card's opacity once its verdict is older than READ_STALE_MS (#card.stale).
STALE_OPACITY = 0.35

STARTING = {'word': 'STARTING', 'cardClass': 'empty', 'rate': '--', 'unit': '/hr', 'target': '',
            'rawhr': '--', 'lRawhr': CW.RAW_HOUR_LABEL, 'pmi': '--', 'lPmi': CW.PER_MILE_LABEL,
            'pay': '--', 'lPay': 'pay', 'min': '--', 'lMin': 'minutes', 'mi': '--',
            'lMi': 'miles', 'status': 'connecting to the scanner\u2026', 'level': '',
            'boost': None, 'mark': None}


def log(*a):
    print('lite_screen:', *a, file=sys.stderr, flush=True)


# --- fonts -------------------------------------------------------------------

FONT_DIRS = ('/usr/share/fonts/truetype/dejavu', '/usr/share/fonts/dejavu',
             '/usr/share/fonts/TTF', '/usr/local/share/fonts')


def find_fonts(font_dir=None):
    """(regular, bold) DejaVu Sans paths: fonts-dejavu-core's place first,
    then a search, or (None, None) and PIL's own font, said in the log. The
    page asks for "DejaVu Sans" after the system faces, and rpi/test_lite.py
    measures its fit in DejaVu Sans Bold, so the panel draws in the face the
    browser's fit checks were made in."""
    dirs = ((font_dir,) if font_dir else ()) + FONT_DIRS
    for d in dirs:
        reg, bold = os.path.join(d, 'DejaVuSans.ttf'), os.path.join(d, 'DejaVuSans-Bold.ttf')
        if os.path.exists(reg) and os.path.exists(bold):
            return reg, bold
    found = sorted(glob.glob('/usr/share/fonts/**/DejaVuSans*.ttf', recursive=True))
    reg = next((f for f in found if os.path.basename(f) == 'DejaVuSans.ttf'), None)
    bold = next((f for f in found if os.path.basename(f) == 'DejaVuSans-Bold.ttf'), None)
    if reg or bold:
        return reg or bold, bold or reg
    return None, None


@functools.lru_cache(maxsize=64)
def font(path, size):
    size = max(6, int(round(size)))
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


# --- drawing -------------------------------------------------------------------

def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


class Painter:
    """Draws a card_view at one size, the page's layout in its own units:
    every size a share of the short side (vmin) or of the width (vw), as
    lite.html's stylesheet gives them, so one rule fits 480x320 and 320x240.

    `boxes` after a draw lists every text drawn: its name, the words asked
    for and drawn, its ink box, the box it had to stay in, its size against
    the size asked for, and whether it had to be cut. rpi/test_lite_screen.py
    holds the fit on those."""

    def __init__(self, size=DEFAULT_SIZE, theme='dark', font_dir=None):
        self.w, self.h = size
        self.c = {k: _rgb(v) for k, v in THEMES[theme].items()}
        self.regular, self.bold = find_fonts(font_dir)
        self.boxes = []

    def _fit(self, text, path, size, max_w, min_scale=0.8):
        """The font for `text` in `max_w`: its own size, else smaller down to
        min_scale of it, else cut with an ellipsis (the page's text-overflow),
        which the fit checks count as a failure."""
        f = font(path, size)
        drawn, cut = text, False
        if text and f.getlength(text) > max_w:
            scaled = size * max_w / f.getlength(text)
            f = font(path, max(scaled, size * min_scale))
            while f.size > size * min_scale and f.getlength(text) > max_w:
                f = font(path, f.size - 1)
            if f.getlength(text) > max_w:
                cut = True
                while drawn and f.getlength(drawn + '\u2026') > max_w:
                    drawn = drawn[:-1]
                drawn = drawn.rstrip() + '\u2026'
        return f, drawn, cut

    def _text(self, d, name, text, path, size, box, color, align='center', min_scale=0.8):
        """One line of text in `box` (x0, y0, x1, y1), on a baseline centred in
        it as CSS centres a line box."""
        x0, y0, x1, y1 = box
        f, drawn, cut = self._fit(text, path, size, x1 - x0, min_scale)
        asc, desc = f.getmetrics()
        base = y0 + ((y1 - y0) - (asc + desc)) / 2.0 + asc
        x = (x0 + x1) / 2.0 if align == 'center' else x0
        anchor = 'ms' if align == 'center' else 'ls'
        ink = d.textbbox((x, base), drawn, font=f, anchor=anchor) if drawn else (x, base, x, base)
        d.text((x, base), drawn, font=f, fill=color, anchor=anchor)
        self.boxes.append({'name': name, 'text': text, 'drawn': drawn, 'ink': ink, 'box': box,
                           'size': f.size, 'asked': int(round(size)), 'cut': cut})
        return ink

    def _dashed(self, d, rect, radius, color, width):
        """A dashed rounded border (the page's border-style: dashed): dashes
        on the four sides, the corners drawn whole."""
        x0, y0, x1, y1 = rect
        r = radius
        dash, gap = 3 * width, 2 * width
        for a, b, fixed, horiz in ((x0 + r, x1 - r, y0, True), (x0 + r, x1 - r, y1 - width, True),
                                   (y0 + r, y1 - r, x0, False), (y0 + r, y1 - r, x1 - width, False)):
            p = a
            while p < b:
                q = min(p + dash, b)
                if horiz:
                    d.rectangle((p, fixed, q, fixed + width - 1), fill=color)
                else:
                    d.rectangle((fixed, p, fixed + width - 1, q), fill=color)
                p = q + gap
        for box, start in (((x0, y0, x0 + 2 * r, y0 + 2 * r), 180), ((x1 - 2 * r, y0, x1, y0 + 2 * r), 270),
                           ((x1 - 2 * r, y1 - 2 * r, x1, y1), 0), ((x0, y1 - 2 * r, x0 + 2 * r, y1), 90)):
            d.arc(box, start, start + 90, fill=color, width=width)

    def draw(self, view, fits_boost=None):
        """The card for one card_view, as an RGB image of the panel's size."""
        W, H, c = self.w, self.h, self.c
        vmin, vw = min(W, H) / 100.0, W / 100.0
        self.boxes = []
        frame = Image.new('RGB', (W, H), c['bg'])
        layer = Image.new('RGB', (W, H), c['bg'])
        d = ImageDraw.Draw(layer)
        cls = (view.get('cardClass') or 'empty').split()
        kind, stale = cls[0], 'stale' in cls[1:]

        # The footer first, for the card's bottom edge.
        fs_f = min(4.4 * vmin, 3.6 * vw)
        foot_h = 1.2 * vmin + 1.17 * fs_f + 1.6 * vmin
        foot_top = H - foot_h
        m = 2 * vmin
        card = (m, m, W - m, foot_top)
        bw = max(1, int(round(0.8 * vmin)))
        radius = int(round(2.4 * vmin))
        fill = c[kind + '-fill'] if kind in ('go', 'warn', 'no', 'doubt') else c['card']
        edge = (c[kind] if kind in ('go', 'warn', 'no', 'doubt')
                else c['bad'] if kind == 'fault' else c['line'])
        cx0, cy0, cx1, cy1 = (int(round(v)) for v in card)
        if kind in ('fault', 'doubt'):
            d.rounded_rectangle((cx0, cy0, cx1, cy1), radius, fill=fill)
            self._dashed(d, (cx0, cy0, cx1, cy1), radius, edge, bw)
        else:
            d.rounded_rectangle((cx0, cy0, cx1, cy1), radius, fill=fill, outline=edge, width=bw)

        # Inside the card: the border, then the page's padding (1vmin 2vmin).
        ix0, ix1 = cx0 + bw + 2 * vmin, cx1 - bw - 2 * vmin
        iy0, iy1 = cy0 + bw + 1 * vmin, cy1 - bw - 1 * vmin
        iw = ix1 - ix0

        fs_w = min(10 * vmin, 6.5 * vw)
        fs_r, fs_u = min(30 * vmin, 22 * vw), min(9 * vmin, 7 * vw)
        fs_t = min(4.6 * vmin, 3.8 * vw)
        fs_mb, fs_b, fs_s = min(8.5 * vmin, 7 * vw), min(6.5 * vmin, 4.6 * vw), min(4.4 * vmin, 3.6 * vw)
        rows = [('word', 1.05 * fs_w, 0), ('rate', fs_r, 1.2 * vmin), ('target', 1.2 * fs_t, 0.6 * vmin),
                ('main', 1.17 * (fs_mb + fs_s), 1.6 * vmin), ('figs', 1.17 * (fs_b + fs_s), 1.2 * vmin)]
        total = sum(h + gap for _, h, gap in rows)
        y = iy0 + max(0.0, ((iy1 - iy0) - total) / 2.0)
        top = {}
        for name, h, gap in rows:
            y += gap
            top[name] = (y, y + h)
            y += h

        word_color = (c[kind] if kind in ('go', 'warn', 'no', 'doubt')
                      else c['bad'] if kind == 'fault' else c['text'])
        word = view.get('word') or ''
        mark = view.get('mark')
        self._text(d, 'word', (mark + ' ' + word) if mark else word, self.bold, fs_w,
                   (ix0, top['word'][0], ix1, top['word'][1]), word_color, min_scale=0.85)

        # The rate and its unit on one baseline, centred together.
        rate, unit = view.get('rate') or '--', view.get('unit') or ''
        fr, fu = font(self.bold, fs_r), font(self.bold, fs_u)
        gap = 1 * vmin
        need = fr.getlength(rate) + gap + fu.getlength(unit)
        scale = min(1.0, iw / need) if need else 1.0
        fr, fu = font(self.bold, fs_r * scale), font(self.bold, fs_u * scale)
        y0, y1 = top['rate']
        asc, desc = fr.getmetrics()
        base = y0 + ((y1 - y0) - (asc + desc)) / 2.0 + asc
        x = ix0 + (iw - (fr.getlength(rate) + gap + fu.getlength(unit))) / 2.0
        ink = d.textbbox((x, base), rate, font=fr, anchor='ls')
        d.text((x, base), rate, font=fr, fill=c['text'], anchor='ls')
        self.boxes.append({'name': 'rate', 'text': rate, 'drawn': rate, 'ink': ink,
                           'box': (ix0, y0, ix1, y1), 'size': fr.size, 'asked': int(round(fs_r)),
                           'cut': False})
        ux = x + fr.getlength(rate) + gap
        ink = d.textbbox((ux, base), unit, font=fu, anchor='ls')
        d.text((ux, base), unit, font=fu, fill=c['muted'], anchor='ls')
        self.boxes.append({'name': 'unit', 'text': unit, 'drawn': unit, 'ink': ink,
                           'box': (ix0, y0, ix1, y1), 'size': fu.size, 'asked': int(round(fs_u)),
                           'cut': False})

        # The line under it, with the boost where the line keeps its one row
        # (lite.html showTargetLine; here the row is the card's width).
        ft = font(self.regular, fs_t)
        fits = fits_boost or (lambda s: ft.getlength(s) <= iw)
        line = CW.target_line(view, fits)
        self._text(d, 'target', line, self.regular, fs_t,
                   (ix0, top['target'][0], ix1, top['target'][1]), c['muted'])

        # The two figure rows: raw $/hr and $/mi large, then pay, minutes, miles.
        for row, cells, fs in (('main', (('rawhr', 'lRawhr'), ('pmi', 'lPmi')), fs_mb),
                               ('figs', (('pay', 'lPay'), ('min', 'lMin'), ('mi', 'lMi')), fs_b)):
            n = len(cells)
            colgap = 1.5 * vmin
            colw = (iw - colgap * (n - 1)) / n
            y0, y1 = top[row]
            split = y0 + 1.17 * fs
            for i, (fig, lab) in enumerate(cells):
                x0 = ix0 + i * (colw + colgap)
                self._text(d, fig, view.get(fig) or '--', self.bold, fs, (x0, y0, x0 + colw, split),
                           c['text'])
                self._text(d, lab, (view.get(lab) or '').upper(), self.regular, fs_s,
                           (x0, split, x0 + colw, y1), c['muted'])

        if stale:
            layer = Image.blend(frame, layer, STALE_OPACITY)
        frame = layer
        d = ImageDraw.Draw(frame)

        # The status line: its dot and its words, worst first (statusLine).
        level = view.get('level') or ''
        dot = 2.2 * vmin
        fx0 = 3 * vmin
        fy0, fy1 = foot_top + 1.2 * vmin, H - 1.6 * vmin
        cy = (fy0 + fy1) / 2.0
        d.ellipse((fx0, cy - dot / 2, fx0 + dot, cy + dot / 2),
                  fill=c['go'] if level == 'ok' else c.get(level, c['line']))
        tx0 = fx0 + dot + 1.6 * vmin
        self._text(d, 'status', view.get('status') or '', self.bold if level == 'bad' else self.regular,
                   fs_f, (tx0, fy0, W - 3 * vmin, fy1),
                   c['muted'] if level in ('ok', '') else c[level], align='left', min_scale=1.0)
        self.card_rect = card
        self.inner_rect = (ix0, iy0, ix1, iy1)
        self.footer_rect = (0, foot_top, W, H)
        return frame


# --- the framebuffer -------------------------------------------------------------

# Where each channel sits in a pixel, (offset, length) from the low bit, when
# the driver is not asked (a plain file) or does not answer: the kernel's own
# layouts for these depths, RGB565 and XRGB8888, and panel-mipi-dbi's RGB888
# for its 24-bit (B, G, R in memory, as a little-endian 0xRRGGBB).
LAYOUTS = {16: ((11, 5), (5, 6), (0, 5)), 24: ((16, 8), (8, 8), (0, 8)),
           32: ((16, 8), (8, 8), (0, 8))}
FBIOGET_VSCREENINFO = 0x4600


def _read(path):
    try:
        with open(path) as fh:
            return fh.read().strip()
    except OSError:
        return None


def find_panel(names=PANEL_NAMES, sys_dir=FB_SYS):
    """The /dev/fbN whose sysfs name starts with one of `names`, or None."""
    for d in sorted(glob.glob(os.path.join(sys_dir, 'fb[0-9]*')),
                    key=lambda p: int(''.join(ch for ch in os.path.basename(p) if ch.isdigit()) or 0)):
        name = _read(os.path.join(d, 'name')) or ''
        if any(name.startswith(n) for n in names):
            return '/dev/' + os.path.basename(d), name
    return None, None


def panel_info(dev, sys_dir=FB_SYS):
    """(width, height, bits per pixel, stride) of a framebuffer, off sysfs.
    The width and height from `modes` (the visible mode, "U:480x320p-0"),
    else `virtual_size`, which a double-buffered driver makes taller."""
    d = os.path.join(sys_dir, os.path.basename(dev))
    bpp = int(_read(os.path.join(d, 'bits_per_pixel')) or 16)
    w = h = None
    modes = _read(os.path.join(d, 'modes'))
    if modes:
        try:
            w, h = (int(v) for v in modes.splitlines()[0].split(':')[-1].split('p')[0].split('x'))
        except ValueError:
            w = h = None
    if w is None:
        vs = _read(os.path.join(d, 'virtual_size'))
        if vs:
            w, h = (int(v) for v in vs.split(','))
    w, h = w or DEFAULT_SIZE[0], h or DEFAULT_SIZE[1]
    stride = int(_read(os.path.join(d, 'stride')) or w * bpp // 8)
    return w, h, bpp, stride


def channel_layout(fd, bpp):
    """The channels' (offset, length) from the driver (FBIOGET_VSCREENINFO's
    red, green and blue bitfields), else the kernel's usual layout for the
    depth. A BGR panel whose driver says so is then painted the right way
    round without a flag."""
    try:
        buf = fcntl.ioctl(fd, FBIOGET_VSCREENINFO, bytes(160))
        f = struct.unpack('8I12I', buf[:80])
        got = ((f[8], f[9]), (f[11], f[12]), (f[14], f[15]))
        if f[6] == bpp and all(0 < ln <= 8 for _, ln in got):
            return got
    except OSError:
        pass
    return LAYOUTS[bpp]


def pack(img, bpp, stride, layout=None):
    """An RGB image as the framebuffer's bytes: each pixel built from its
    channels at the layout's offsets, its low bpp/8 bytes kept, every row
    padded to the stride."""
    if bpp not in LAYOUTS:
        raise ValueError('a %d-bit framebuffer is not one this paints' % bpp)
    layout = layout or LAYOUTS[bpp]
    a = np.asarray(img.convert('RGB'), dtype=np.uint32)
    v = np.zeros(a.shape[:2], dtype=np.uint32)
    for ch, (off, ln) in enumerate(layout):
        v |= (a[:, :, ch] >> (8 - ln)) << off
    nb = bpp // 8
    px = v.astype('<u4').view(np.uint8).reshape(a.shape[0], a.shape[1], 4)[:, :, :nb]
    rows = px.reshape(a.shape[0], a.shape[1] * nb)
    if stride > rows.shape[1]:
        rows = np.hstack([rows, np.zeros((rows.shape[0], stride - rows.shape[1]), np.uint8)])
    return rows.tobytes()


class Panel:
    """Somewhere to put a frame: the framebuffer, a plain file standing in for
    one (--fake-fb), or a PNG (--png)."""

    def __init__(self, dev=None, size=None, bpp=16, stride=None, png=None, fake=False,
                 sys_dir=None):
        self.png, self.fd, self.layout = png, None, None
        if png:
            self.w, self.h = size or DEFAULT_SIZE
            return
        if fake:
            self.w, self.h = size or DEFAULT_SIZE
            self.bpp = bpp
            self.stride = stride or self.w * bpp // 8
            self.fd = os.open(dev, os.O_RDWR | os.O_CREAT, 0o644)
            self.layout = LAYOUTS[bpp]
        else:
            w, h, self.bpp, self.stride = panel_info(dev, sys_dir or FB_SYS)
            # --size only within the panel: wider rows than its stride
            # came out sheared, and more rows than it has ran past its
            # memory (the review of the panel, Dec 2026).
            if size and (size[0] * self.bpp // 8 > self.stride or size[1] > h):
                raise ValueError('--size %dx%d is larger than the panel (%dx%d)'
                                 % (size[0], size[1], w, h))
            self.w, self.h = size or (w, h)
            self.fd = os.open(dev, os.O_RDWR)
            self.layout = channel_layout(self.fd, self.bpp)
        if self.bpp not in LAYOUTS:
            raise ValueError('%s is %d bits a pixel, which this does not paint' % (dev, self.bpp))

    def show(self, img):
        if self.png:
            img.save(self.png)
            return
        os.pwrite(self.fd, pack(img, self.bpp, self.stride, self.layout), 0)

    def blank(self):
        if self.png:
            return
        os.pwrite(self.fd, bytes(self.stride * self.h), 0)

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


# --- the stream ----------------------------------------------------------------------

class Stream:
    """/api/events over a plain socket, read with select() so the loop keeps
    its one-second tick without a thread. Takes a chunked body (node answers
    HTTP/1.1 that way) and the event-stream's own framing; yields each
    `data:` payload as it completes."""

    def __init__(self, host, port, path='/api/events', timeout=5.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.sendall(('GET %s HTTP/1.1\r\nHost: %s:%d\r\nAccept: text/event-stream\r\n'
                           'Cache-Control: no-cache\r\n\r\n' % (path, host, port)).encode())
        head = b''
        while b'\r\n\r\n' not in head:
            got = self.sock.recv(4096)
            if not got:
                raise OSError('the server closed the stream before answering')
            head += got
        head, self.raw = head.split(b'\r\n\r\n', 1)
        lines = head.decode('latin-1').split('\r\n')
        if ' 200 ' not in lines[0] + ' ':
            raise OSError('the server answered %r' % lines[0])
        self.chunked = any(ln.lower().startswith('transfer-encoding:') and 'chunked' in ln.lower()
                           for ln in lines[1:])
        self.body, self.data, self.closed, self.pending = b'', [], False, []
        self.sock.setblocking(False)
        # What came in with the headers (the retry line, the replay) is read
        # now: no more may arrive for a while, and select() would not wake
        # for bytes already off the socket.
        self._parse()

    def fileno(self):
        return self.sock.fileno()

    def _dechunk(self):
        while True:
            if b'\r\n' not in self.raw:
                return
            size_line, rest = self.raw.split(b'\r\n', 1)
            try:
                size = int(size_line.split(b';')[0].strip() or b'0', 16)
            except ValueError:
                raise OSError('a chunk the stream cannot read: %r' % size_line[:20])
            if size == 0:
                self.closed = True
                return
            if len(rest) < size + 2:
                return
            self.body += rest[:size]
            self.raw = rest[size + 2:]

    def _parse(self):
        if self.chunked:
            self._dechunk()
        else:
            self.body, self.raw = self.body + self.raw, b''
        while b'\n' in self.body:
            line, self.body = self.body.split(b'\n', 1)
            line = line.rstrip(b'\r').decode('utf-8', 'replace')
            if line == '':
                if self.data:
                    self.pending.append('\n'.join(self.data))
                self.data = []
            elif line.startswith('data:'):
                self.data.append(line[5:][1:] if line[5:6] == ' ' else line[5:])

    def read(self):
        """What has arrived: a list of payloads (str). Sets `closed` at EOF."""
        try:
            got = self.sock.recv(65536)
            if not got:
                self.closed = True
            self.raw += got
            self._parse()
        except (BlockingIOError, InterruptedError):
            pass
        out, self.pending = self.pending, []
        return out

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def fetch_status(host, port, timeout=4.0):
    """/api/status's scanner block (the page's seed), or raises."""
    with urllib.request.urlopen('http://%s:%d/api/status' % (host, port), timeout=timeout) as r:
        s = json.loads(r.read().decode('utf-8'))
    return s.get('scanner') if CW.truthy(s.get('scanner')) else None


# --- the loop ------------------------------------------------------------------------

class Stop(Exception):
    pass


def _stop(signum, frame):
    raise Stop()


def now_ms():
    """The card's clock. Monotonic, where the page has Date.now(): every
    time the card asks of it is a difference on this one clock (the replay's
    age is the server's, taken off it), and a Pi with no real-time clock
    sets its wall clock from the network after boot, which would age a
    fresh verdict by months, or make a dead camera's silence negative."""
    return time.monotonic() * 1000.0


class Screen:
    """The page's state and its redraw-when-the-words-change, on a Panel."""

    SEED_RETRY_S = (2, 4, 8, 15)

    def __init__(self, panel, painter, host='127.0.0.1', port=8080):
        self.panel, self.painter, self.host, self.port = panel, painter, host, port
        self.state = CW.new_state()
        self.key = None
        self.ticks = 0
        self.seed_due = None
        self.seed_tries = 0

    def show(self, view):
        key = json.dumps(view, sort_keys=True)
        if key == self.key:
            return False
        self.key = key
        self.panel.show(self.painter.draw(view))
        return True

    def redraw(self, now=None):
        return self.show(CW.card_view(self.state, now_ms() if now is None else now))

    def seed(self):
        try:
            self.state['scanner'] = fetch_status(self.host, self.port)
            self.seed_due, self.seed_tries = None, 0
        except (OSError, ValueError, http.client.HTTPException) as e:
            # HTTPException too: a server killed mid-reply (a restart, an
            # update) is IncompleteRead or BadStatusLine, not an OSError, and
            # stopped the painter, a black panel for the unit's ten seconds
            # where NOT CONNECTED belonged (the review of the panel, Dec 2026).
            if self.seed_tries < len(self.SEED_RETRY_S):
                self.seed_due = time.monotonic() + self.SEED_RETRY_S[self.seed_tries]
                self.seed_tries += 1
            else:
                self.seed_due = None
            log('the status did not answer (%s); the stream says the rest' % e)

    def take(self, payload, now=None):
        try:
            msg = json.loads(payload)
        except ValueError:
            return
        if isinstance(msg, dict):
            CW.take(self.state, msg, now_ms() if now is None else now)

    def tick(self, now=None):
        """The page's one-second tick: ages move with nothing arriving, and a
        quiet scanner's server is asked every ten seconds whether it runs."""
        self.ticks += 1
        now = now_ms() if now is None else now
        st = self.state
        if st['socketUp'] and now - st['seenAt'] > CW.STALE_MS and self.ticks % 10 == 0:
            self.seed()
        elif self.seed_due is not None and time.monotonic() >= self.seed_due and st['socketUp']:
            self.seed()
        return self.redraw(now)

    def start(self, reconnect_s=2.0):
        """STARTING on the glass before anything is asked of the server."""
        self.reconnect_s = reconnect_s
        self.stream = None
        self.next_tick = time.monotonic() + 1.0
        self.next_try = 0.0
        self.said_down = False      # the server's absence, said once until it is back
        self.show(STARTING)

    def step(self):
        """One turn of the loop: connect if due, wait for the stream or the
        next tick (at most a second), take what came, tick if due."""
        if self.stream is None and time.monotonic() >= self.next_try:
            try:
                self.stream = Stream(self.host, self.port)
                arrived = now_ms()
                self.state['socketUp'] = True
                # The replay came in with the headers. Its age is counted
                # from now, not from after the seed: the seed may wait up to
                # its 4 s timeout, and each of those seconds made the replayed
                # verdict look that much fresher than the page would (the
                # review of the panel, Dec 2026). Taken after the seed still,
                # so the replay's scanner word wins over the status's, as it
                # did.
                replay, self.stream.pending = self.stream.pending, []
                self.seed()
                for payload in replay:
                    self.take(payload, arrived)
                self.said_down = False
                log('following http://%s:%d/api/events' % (self.host, self.port))
            except OSError as e:
                if self.state['socketUp'] or not self.said_down:
                    log('no stream from the server (%s); trying every %g s' % (e, self.reconnect_s))
                self.said_down = True
                self.state['socketUp'] = False
                self.stream = None
                self.next_try = time.monotonic() + self.reconnect_s
            self.redraw()
        wait = max(0.0, self.next_tick - time.monotonic())
        if self.stream is not None:
            ready = ([self.stream] if self.stream.pending
                     else select.select([self.stream], [], [], wait)[0])
        else:
            time.sleep(wait)
            ready = []
        if ready:
            try:
                for payload in self.stream.read():
                    self.take(payload)
                lost = self.stream.closed
            except OSError:
                lost = True
            if lost:
                log('the stream dropped')
                self.stream.close()
                self.stream = None
                self.state['socketUp'] = False
                self.next_try = time.monotonic() + self.reconnect_s
            self.redraw()
        if time.monotonic() >= self.next_tick:
            self.next_tick = max(self.next_tick + 1.0, time.monotonic())
            self.tick()

    def run(self, reconnect_s=2.0):
        """Follow the stream for ever: up, take each message, tick each second;
        down, NOT CONNECTED and try again after the server's own retry."""
        self.start(reconnect_s)
        while True:
            self.step()

    def close(self):
        if getattr(self, 'stream', None) is not None:
            self.stream.close()
            self.stream = None


def view_for_case(name_or_path, fixture=FIXTURE):
    """card_view for a corpus case by name, or a case in a JSON file. Played
    from the corpus's `base`, never 0: a seenAt of 0 is the page's "nothing
    heard yet", and would say "waiting for the camera" under every card."""
    with open(fixture, encoding='utf-8') as fh:
        fx = json.load(fh)
    if os.path.exists(name_or_path):
        with open(name_or_path, encoding='utf-8') as fh:
            case = json.load(fh)
    else:
        cases = {c['name']: c for c in fx['cards']}
        if name_or_path not in cases:
            raise SystemExit('no case %r in %s (%s)' % (name_or_path, fixture, ', '.join(sorted(cases))))
        case = cases[name_or_path]
    state, now = CW.run_case(case, fx['base'])
    return CW.card_view(state, now)


def parse_size(s):
    try:
        w, h = (int(v) for v in s.lower().split('x'))
        return w, h
    except ValueError:
        raise argparse.ArgumentTypeError('a size is WIDTHxHEIGHT, like 480x320')


def main(argv=None):
    ap = argparse.ArgumentParser(description='Lite\'s card on a small panel, no browser.')
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=int(os.environ.get('PORT') or 8080))
    ap.add_argument('--fb', help='the framebuffer device (default: found by name)')
    ap.add_argument('--fb-name', default=os.environ.get('LITE_SCREEN_FB_NAME', ''),
                    help='comma-separated name prefixes to find it by (default: the SPI panel drivers)')
    ap.add_argument('--size', type=parse_size, help='WIDTHxHEIGHT (default: the panel\'s own)')
    ap.add_argument('--theme', choices=sorted(THEMES), default='dark')
    ap.add_argument('--font-dir')
    ap.add_argument('--png', help='draw one frame to this PNG and exit')
    ap.add_argument('--case', help='with --png or --fake-fb: a corpus case name, or a JSON case file')
    ap.add_argument('--fake-fb', help='a plain file standing in for the framebuffer')
    ap.add_argument('--bpp', type=int, default=16, choices=(16, 24, 32), help='with --fake-fb')
    ap.add_argument('--stride', type=int, help='with --fake-fb (default: width x bytes a pixel)')
    ap.add_argument('--blank', action='store_true', help='black the panel and exit')
    a = ap.parse_args(argv)

    if a.png:
        panel = Panel(png=a.png, size=a.size or DEFAULT_SIZE)
    elif a.fake_fb:
        panel = Panel(a.fake_fb, size=a.size or DEFAULT_SIZE, bpp=a.bpp, stride=a.stride, fake=True)
    else:
        dev, name = a.fb, None
        if not dev:
            names = tuple(n for n in a.fb_name.split(',') if n) or PANEL_NAMES
            dev, name = find_panel(names)
        if not dev or not os.path.exists(dev):
            log('no panel found (%s): nothing to paint; the scanner reads and speaks without it'
                % (dev or 'no /sys/class/graphics/fb*/name starting with %s'
                   % '/'.join(tuple(n for n in a.fb_name.split(',') if n) or PANEL_NAMES)))
            return 3
        try:
            panel = Panel(dev, size=a.size)
        except (OSError, ValueError) as e:
            log('cannot paint %s: %s' % (dev, e))
            return 4
        log('painting %s%s, %dx%d at %d bits' % (dev, ' (%s)' % name if name else '',
                                                 panel.w, panel.h, panel.bpp))

    if a.blank:
        panel.blank()
        panel.close()
        return 0
    painter = Painter((panel.w, panel.h), a.theme, a.font_dir)
    if painter.regular is None:
        log('no DejaVu Sans found (fonts-dejavu-core); drawing in PIL\'s own font')
    if a.png or a.case:
        panel.show(painter.draw(view_for_case(a.case) if a.case else STARTING))
        panel.close()
        return 0

    screen = Screen(panel, painter, a.host, a.port)
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    try:
        screen.run()
    except Stop:
        log('stopped: the panel blacked')
        return 0
    except Exception as e:                                    # noqa: BLE001
        log('failed (%s: %s): the panel blacked' % (type(e).__name__, e))
        return 1
    finally:
        # Black, never the last verdict: an LCD keeps its frame after this
        # process has gone.
        try:
            panel.blank()
        except OSError:
            pass
        panel.close()


if __name__ == '__main__':
    sys.exit(main())
