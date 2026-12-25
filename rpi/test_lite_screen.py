"""Lite's card painted with no browser (rpi/lite_screen.py): what it hears,
what it draws, and what it leaves on the glass when it goes.

    python3 rpi/test_lite_screen.py
    LITE_SCREEN_SHOTS=/some/dir python3 rpi/test_lite_screen.py   # ...keep the frames

The painter replaces a Chromium page, so what can go wrong with it is what
could go wrong with the page plus what a panel does that a browser does not:

  - its state, from a stream: the replay's age (a dead rig's verdict is never
    re-aged to now), a message split across chunks, a stream that drops;
  - its fit, measured: every card the corpus has, at 480x320 and 320x240, and
    the longest words and status lines the card can say, with nothing cut;
  - its bytes: RGB565, 24 and 32 bits against known pixels, rows padded to the
    stride, the driver's own channel layout taken where it gives one;
  - what an LCD keeps: STARTING before anything, NOT CONNECTED on a drop, a
    verdict dimmed by the one-second tick that ages it, and black on a stop,
    because a panel holds its last frame after its writer has gone;
  - no panel: said once, and a non-zero exit for systemd to try again.

The words themselves are rpi/test_card_words.py's question, against the page.
Nothing here writes outside TMPDIR: the framebuffer is a file there, and the
sysfs tree it is found by is a tree there.
"""

import io
import contextlib
import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'rpi'))

try:
    import numpy as np
    from PIL import Image
except ImportError:
    print('no PIL or numpy — skipping the lite screen')
    sys.exit(0)

import card_words as CW                                       # noqa: E402
import lite_screen as LS                                      # noqa: E402

ok = bad = 0
WORK = tempfile.mkdtemp(prefix='lite-screen-')
SHOTS = os.environ.get('LITE_SCREEN_SHOTS') or os.path.join(WORK, 'shots')
os.makedirs(SHOTS, exist_ok=True)
SCRIPT = os.path.join(ROOT, 'rpi', 'lite_screen.py')


def eq(name, got, want):
    global ok, bad
    if got == want:
        ok += 1
    else:
        bad += 1
        print('FAIL  %s: got %r want %r' % (name, got, want))


def ok_(name, cond):
    eq(name, bool(cond), True)


def done():
    shutil.rmtree(WORK, ignore_errors=True) if not os.environ.get('LITE_SCREEN_SHOTS') else None
    print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
          else '\nAll %d lite screen checks passed' % ok)
    sys.exit(1 if bad else 0)


_reg, _bold = LS.find_fonts()
if not _bold:
    print('no DejaVu Sans (fonts-dejavu-core) — skipping the lite screen')
    sys.exit(0)

FX = json.load(open(LS.FIXTURE, encoding='utf-8'))
CASES = {c['name']: c for c in FX['cards']}
SIZES = ((480, 320), (320, 240))


# --- what it is made of ----------------------------------------------------------
_src = open(SCRIPT, encoding='utf-8').read()
ok_('the painter imports neither cv2 nor the scanner',
    'import cv2' not in _src and 'import scan_pi' not in _src and 'from scan_pi' not in _src)
_imp = subprocess.run([sys.executable, '-c',
                       'import sys; sys.modules["cv2"] = None; sys.modules["scan_pi"] = None;'
                       'sys.path.insert(0, sys.argv[1]); import lite_screen',
                       os.path.join(ROOT, 'rpi')], capture_output=True, text=True)
eq('...and loads with both made unimportable', (_imp.returncode, _imp.stderr.strip()[-200:]), (0, ''))
ok_('...and takes its words from card_words, not a copy of its own',
    'CW.card_view(' in _src and 'CW.take(' in _src and 'DOUBT_LABEL' not in _src
    and 'CHECK THE' not in _src)

# Every mark and joiner the card prints is a glyph in the face, not a box.
_f = LS.font(_bold, 40)
def _glyph(ch):
    m = _f.getmask(ch)
    return (m.size, bytes(m))


_notdef = _glyph('\U0010fffd')
for _ch in ('\u2713', '\u2248', '\u2715', '\u2026', '\u2014', '\u00b7', '\u00b0', '?'):
    ok_('DejaVu Sans Bold draws %r' % _ch, _glyph(_ch) != _notdef)


# --- the fit: every card in the corpus, and the longest words, at both sizes --------
#
# Rows, top to bottom, that must not run into one another; every text inside
# the box it was given (the card's inside, the footer for the status line);
# nothing cut with an ellipsis; the rate as large as rpi/test_lite.py holds
# the page's (60px, or 0.22 of the short side if more).
ROWS = (('word',), ('rate', 'unit'), ('target',), ('rawhr', 'pmi'), ('lRawhr', 'lPmi'),
        ('pay', 'min', 'mi'), ('lPay', 'lMin', 'lMi'))


def fits(painter, label):
    """The checks on one drawn frame; returns the names of what failed."""
    fails = []
    by = {b['name']: b for b in painter.boxes}
    for b in painter.boxes:
        x0, y0, x1, y1 = b['ink']
        bx0, by0, bx1, by1 = b['box']
        if b['cut']:
            fails.append('%s cut (%r drawn as %r)' % (b['name'], b['text'], b['drawn']))
        if b['drawn'] and (x0 < bx0 - 1 or x1 > bx1 + 1):
            fails.append('%s wider than its box (%r: %s against %s)' % (b['name'], b['text'],
                                                                     (x0, x1), (bx0, bx1)))
        outer = painter.footer_rect if b['name'] == 'status' else painter.inner_rect
        if b['drawn'] and (y0 < outer[1] - 1 or y1 > outer[3] + 1 or x0 < 0 or x1 > painter.w):
            fails.append('%s off its area (%r: %s)' % (b['name'], b['text'], b['ink']))
    for upper, lower in zip(ROWS, ROWS[1:]):
        bottom = max((by[n]['ink'][3] for n in upper if n in by and by[n]['drawn']), default=None)
        top = min((by[n]['ink'][1] for n in lower if n in by and by[n]['drawn']), default=None)
        if bottom is not None and top is not None and bottom > top + 1:
            fails.append('%s runs into %s (%s > %s)' % ('/'.join(upper), '/'.join(lower), bottom, top))
    if by['rate']['size'] < max(60, 0.22 * min(painter.w, painter.h)) - 1:
        fails.append('rate drawn at %dpx' % by['rate']['size'])
    return fails


# The corpus's absurd figures (1e25 an hour, Infinity) are there to hold
# the words' arithmetic, not the layout: no reading prints them, and the
# page would overflow its box on them as well. They are drawn, not fitted.
UNFITTED = {'huge-figures', 'rate-overflows'}
_drawn = 0
for (w, h) in SIZES:
    painter = LS.Painter((w, h))
    for name, case in sorted(CASES.items()):
        st, now = CW.run_case(case, FX['base'])
        img = painter.draw(CW.card_view(st, now))
        eq('[fit %dx%d] the %s card is the panel\'s size' % (w, h, name), img.size, (w, h))
        img.save(os.path.join(SHOTS, '%s-%dx%d.png' % (name, w, h)))
        if name in UNFITTED:
            continue
        eq('[fit %dx%d] the %s card: nothing cut, crowded or off the glass' % (w, h, name),
           fits(painter, name), [])
        _drawn += 1
ok_('every corpus card fitted at both sizes (%d)' % _drawn,
    _drawn == 2 * (len(CASES) - len(UNFITTED)) >= 100)

# The longest of each kind of text the card can hold, drawn in the widest way
# it is ever drawn (a mark before a verdict word; the bold of a bad status).
_WORDS = ([CW.MARK['doubt'] + ' ' + v for v in CW.DOUBT_LABEL.values()]
          + [CW.MARK[k] + ' ' + v + CW.UNSETTLED for k, v in CW.STATE_LABEL.items()]
          + list(CW.PHASE_LABEL.values()) + list(CW.BLIND_LABEL.values())
          + ['NOT CONNECTED', CW.CHECK_THE_PHONE, 'STARTING', '? READ AGAIN', 'CANNOT SEE'])
_STATUS = ['camera stalled \u2014 reseat its cable if it stays',
           'too dark \u2014 phone in the mount, screen on?',
           'LOW POWER \u2014 check the power lead', 'phone too bright \u2014 turn it down a notch',
           'camera ok \u00b7 pay at the box edge \u2014 not trusted',
           'camera ok \u00b7 no pay read \u2014 box may cut it off',
           'camera ok \u00b7 pay, no time \u2014 box may cut it off',
           'nothing from the camera for 999 s', 'scanner is off on this server',
           'aim the camera at the phone', 'offers log not saving', 'HOT 100\u00b0C',
           'not connected to the rig', 'connecting to the scanner\u2026']
_TARGETS = ['target $100/hr \u00b7 after $10.00/mi costs',
            'target $25/hr \u00b7 no distance \u2014 rate is a ceiling']
_FIGS = {'rate': '-$99.9', 'rawhr': '-$99.9', 'pmi': '-$123.45', 'pay': '$123.45', 'min': '999',
         'mi': '123.4', 'lPay': 'pay ?', 'lMin': 'min left'}
for (w, h) in SIZES:
    painter = LS.Painter((w, h))
    for word in _WORDS:
        painter.draw(dict(LS.STARTING, word=word, cardClass='doubt', status='camera ok',
                          level='bad', **_FIGS))
        eq('[fit %dx%d] the word %r fits' % (w, h, word), fits(painter, word), [])
    for line in _STATUS:
        painter.draw(dict(LS.STARTING, status=line, level='bad'))
        eq('[fit %dx%d] the status line %r fits, in bold' % (w, h, line), fits(painter, line), [])
    for line in _TARGETS:
        painter.draw(dict(LS.STARTING, target=line, cardClass='warn', word='CLOSE CALL', **_FIGS))
        eq('[fit %dx%d] the line under the rate %r fits' % (w, h, line), fits(painter, line), [])

# The boost goes where the line keeps one row, as on the page: appended when
# the joined line fits the card's width, left off when it would wrap, never
# the card made taller (lite.html showTargetLine). Kept somewhere, left off
# somewhere, or the rule is not being asked.
_kept = _dropped = 0
for (w, h) in SIZES:
    painter = LS.Painter((w, h))
    for name in ('boost', 'peakpay'):
        st, now = CW.run_case(CASES[name], FX['base'])
        view = CW.card_view(st, now)
        painter.draw(view)
        drawn = next(b for b in painter.boxes if b['name'] == 'target')['drawn']
        joined = CW.target_line(view)
        room = painter.inner_rect[2] - painter.inner_rect[0]
        fits_row = LS.font(painter.regular, min(4.6 * min(w, h) / 100.0, 3.8 * w / 100.0)) \
            .getlength(joined) <= room
        eq('[fit %dx%d] the %s line: the boost kept only where it keeps one row' % (w, h, name),
           drawn, joined if fits_row else view['target'])
        _kept += drawn == joined
        _dropped += drawn != joined
ok_('...kept on one card and left off on another (%d, %d)' % (_kept, _dropped), _kept and _dropped)


# --- the colours: the page's, by class -----------------------------------------------
def word_colour(img, painter):
    """The commonest non-background colour inside the word's ink box."""
    x0, y0, x1, y1 = (int(v) for v in next(b for b in painter.boxes if b['name'] == 'word')['ink'])
    px = [tuple(p) for p in np.asarray(img.crop((x0, y0, x1, y1))).reshape(-1, 3)]
    back = max(set(px), key=px.count)
    rest = [p for p in px if p != back]
    return max(set(rest), key=rest.count) if rest else back


painter = LS.Painter((480, 320))
for name, colour, fill in (('accept', 'go', 'go-fill'), ('close', 'warn', 'warn-fill'),
                           ('pass', 'no', 'no-fill'), ('doubt', 'doubt', 'doubt-fill'),
                           ('not-connected', 'bad', 'card')):
    st, now = CW.run_case(CASES[name], FX['base'])
    img = painter.draw(CW.card_view(st, now))
    eq('[colour] the %s word in lite.html\'s --%s' % (name, colour), word_colour(img, painter),
       LS._rgb(LS.THEMES['dark'][colour]))
    cx, cy = int(painter.inner_rect[0]) + 2, int(painter.inner_rect[1]) + 2
    eq('[colour] ...on its --%s' % fill, img.getpixel((cx, cy)), LS._rgb(LS.THEMES['dark'][fill]))


# --- the bytes -----------------------------------------------------------------------
_px = Image.new('RGB', (3, 2))
_px.putdata([(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255), (0x12, 0x34, 0x56), (0, 0, 0)])
eq('[bytes] RGB565, little-endian, red at the top: red, green, blue, white, #123456, black',
   LS.pack(_px, 16, 6),
   bytes.fromhex('00f8' 'e007' '1f00') + bytes.fromhex('ffff' 'aa11' '0000'))
eq('[bytes] ...each row padded to the stride the driver gives',
   LS.pack(_px, 16, 8), bytes.fromhex('00f8e0071f00' '0000' 'ffffaa110000' '0000'))
eq('[bytes] 24 bits, B G R in memory (packed, though no panel measured gives it)',
   LS.pack(_px, 24, 9), bytes.fromhex('0000ff' '00ff00' 'ff0000' 'ffffff' '563412' '000000'))
eq('[bytes] 32 bits, XRGB8888 (vc4\'s HDMI or DSI head)',
   LS.pack(_px, 32, 12), bytes.fromhex('0000ff00' '00ff0000' 'ff000000'
                                       'ffffff00' '56341200' '00000000'))
eq('[bytes] a driver that says its panel is BGR is painted the right way round',
   LS.pack(_px, 16, 6, ((0, 5), (5, 6), (11, 5)))[:6], bytes.fromhex('1f00' 'e007' '00f8'))
try:
    LS.pack(_px, 8, 3)
    ok_('[bytes] an 8-bit framebuffer is refused, not painted wrong', False)
except ValueError:
    ok_('[bytes] an 8-bit framebuffer is refused, not painted wrong', True)


# --- finding the panel ----------------------------------------------------------------
SYS = os.path.join(WORK, 'graphics')
for fb, name, bpp, stride, modes, virt in (('fb0', 'vc4drmfb', '32', '7680', 'U:1920x1080p-0', '1920,1080'),
                                           ('fb1', 'panel-mipi-dbid', '16', '960', 'U:480x320p-0', '480,640'),
                                           ('fb10', 'fb_ili9341', '16', '640', '', '320,240')):
    os.makedirs(os.path.join(SYS, fb))
    for k, v in (('name', name), ('bits_per_pixel', bpp), ('stride', stride), ('modes', modes),
                 ('virtual_size', virt)):
        if v:
            with open(os.path.join(SYS, fb, k), 'w') as fh:
                fh.write(v + '\n')
eq('[find] the SPI panel by its driver\'s name, never vc4\'s HDMI head',
   LS.find_panel(LS.PANEL_NAMES, SYS), ('/dev/fb1', 'panel-mipi-dbid'))
eq('[find] ...vc4 only when asked for by name', LS.find_panel(('vc4',), SYS), ('/dev/fb0', 'vc4drmfb'))
eq('[find] ...fbtft\'s name, and fb10 after fb1', LS.find_panel(('fb_ili',), SYS),
   ('/dev/fb10', 'fb_ili9341'))
eq('[find] ...and nothing for a name no driver has', LS.find_panel(('nosuch',), SYS), (None, None))
eq('[find] its size from the visible mode, not a double-buffered virtual size; bpp and stride',
   LS.panel_info('/dev/fb1', SYS), (480, 320, 16, 960))
eq('[find] ...from virtual_size where there is no mode', LS.panel_info('/dev/fb10', SYS),
   (320, 240, 16, 640))
# --size within the panel only: a wider row than the stride was painted
# sheared, and more rows than the panel has ran past its memory.
_dev = os.path.join(WORK, 'fb10')
open(_dev, 'wb').close()
for _size, _ok in (((480, 320), False), ((320, 480), False), ((320, 240), True), ((240, 200), True)):
    try:
        _p = LS.Panel(_dev, size=_size, sys_dir=SYS)
        _got = (_p.w, _p.h, _p.stride)
        _p.close()
    except ValueError:
        _got = None
    eq('[find] --size %dx%d on a 320x240 panel: %s' % (_size + ('taken' if _ok else 'refused',)),
       _got, (_size[0], _size[1], 640) if _ok else None)


# --- the state, from a stream -----------------------------------------------------------
class Fake:
    """A server.js stand-in: /api/status and an /api/events that writes what
    the test queues, chunked as node writes HTTP/1.1, and closes on None."""

    def __init__(self, replay=None, scanner=None, status_delay=0.0, status_cut=False):
        self.replay, self.scanner = replay, scanner
        self.status_delay, self.status_cut = status_delay, status_cut
        self.q = queue.Queue()
        self.events = 0
        fake = self

        class H(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                pass

            def chunk(self, data):
                self.wfile.write(b'%x\r\n%s\r\n' % (len(data), data))
                self.wfile.flush()

            def do_GET(self):
                if self.path == '/api/status':
                    time.sleep(fake.status_delay)
                    body = json.dumps({'scanner': fake.scanner, 'build': 'x'}).encode()
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(body) + (50 if fake.status_cut else 0)))
                    self.end_headers()
                    self.wfile.write(body)
                    if fake.status_cut:         # killed mid-reply: IncompleteRead
                        self.close_connection = True
                    return
                fake.events += 1
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Transfer-Encoding', 'chunked')
                self.end_headers()
                self.chunk(b'retry: 2000\n\n')
                if fake.replay is not None:
                    self.chunk(b'data: ' + json.dumps(fake.replay).encode() + b'\n\n')
                while True:
                    try:
                        item = fake.q.get(timeout=0.2)
                    except queue.Empty:
                        continue
                    if item is None:
                        self.wfile.write(b'0\r\n\r\n')
                        self.close_connection = True
                        return
                    try:
                        self.chunk(item)
                    except OSError:
                        return

        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def send(self, msg):
        self.q.put(b'data: ' + json.dumps(msg).encode() + b'\n\n')

    def stop(self):
        self.q.put(None)
        self.srv.shutdown()
        self.srv.server_close()


class Glass:
    """A panel that keeps what it was shown."""
    w, h = 480, 320

    def __init__(self):
        self.frames, self.blanked = [], 0

    def show(self, img):
        self.frames.append(img)

    def blank(self):
        self.blanked += 1


class Watched(LS.Screen):
    def __init__(self, *a, **k):
        LS.Screen.__init__(self, *a, **k)
        self.views = []

    def show(self, view):
        drew = LS.Screen.show(self, view)
        if drew:
            self.views.append(view)
        return drew


def until(screen, cond, seconds=6.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        screen.step()
        if cond():
            return True
    return False


ACCEPT = dict(CASES['accept']['steps'][0]['msg'])
_quiet = io.StringIO()
with contextlib.redirect_stderr(_quiet):
    fake = Fake(replay=dict(ACCEPT, replay=True, ageMs=20000),
                scanner={'enabled': True, 'running': True, 'error': None})
    glass = Glass()
    scr = Watched(glass, LS.Painter((480, 320)), port=fake.port)
    scr.start(reconnect_s=0.2)
    eq('[stream] STARTING is on the glass before the server is asked', scr.views[0]['word'], 'STARTING')
    ok_('[stream] the replay arrives', until(scr, lambda: scr.state['last'] is not None))
    v = CW.card_view(scr.state, LS.now_ms())
    eq('[stream] a replay 20 s old is drawn stale, never re-aged to now', v['cardClass'], 'go stale')
    eq('[stream] ...and is not the camera speaking', v['status'], 'waiting for the camera')
    eq('[stream] the scanner block, from /api/status', scr.state['scanner'],
       {'enabled': True, 'running': True, 'error': None})
    fake.send(ACCEPT)
    ok_('[stream] a live verdict is drawn fresh',
        until(scr, lambda: scr.views and scr.views[-1]['cardClass'] == 'go'))
    eq('[stream] ...with the camera ok', scr.views[-1]['status'], 'camera ok')
    # One event in three writes, cut mid-line and mid-JSON.
    raw = b'data: ' + json.dumps(dict(ACCEPT, state='no', perHour=-4.5)).encode() + b'\n\n'
    for part in (raw[:9], raw[9:40], raw[40:]):
        fake.q.put(part)
    ok_('[stream] an event split across chunks is read whole',
        until(scr, lambda: scr.views and scr.views[-1]['word'] == 'PASS'))
    fake.send({'alive': True, 'blind': 'stalled'})
    ok_('[stream] the beat\'s blind word takes the card',
        until(scr, lambda: scr.views and scr.views[-1]['word'] == 'CAMERA STALLED'))
    fake.q.put(None)
    ok_('[stream] a stream that drops is NOT CONNECTED at once, not the last card',
        until(scr, lambda: scr.views and scr.views[-1]['word'] == 'NOT CONNECTED', 4))
    _before = fake.events
    ok_('[stream] ...and the stream is asked again', until(scr, lambda: fake.events > _before, 4))
    # The blind word outlives a reconnect, as on the page: the card stays
    # CAMERA STALLED until a beat says the camera sees again.
    ok_('[stream] ...where the camera is still the stalled one it last said',
        until(scr, lambda: scr.views and scr.views[-1]['word'] == 'CAMERA STALLED'))
    fake.send({'alive': True, 'blind': None})
    fake.send(ACCEPT)
    ok_('[stream] ...and the card is back with it',
        until(scr, lambda: scr.views and scr.views[-1]['word'] == 'ACCEPT'))
    scr.close()
    fake.stop()
    ok_('[stream] the server gone: NOT CONNECTED',
        until(scr, lambda: scr.views and scr.views[-1]['word'] == 'NOT CONNECTED', 4))
eq('[stream] the server\'s absence said once in the log, not every retry',
   _quiet.getvalue().count('no stream from the server'), 1)

# A slow status does not make the replay fresher: its age is counted from
# when it arrived, not from after the seed came back.
with contextlib.redirect_stderr(io.StringIO()):
    fake = Fake(replay=dict(ACCEPT, replay=True, ageMs=14000), status_delay=1.5,
                scanner={'enabled': True, 'running': True, 'error': None})
    scr = Watched(Glass(), LS.Painter((480, 320)), port=fake.port)
    scr.start(reconnect_s=0.2)
    ok_('[stream] behind a 1.5 s status: the replay arrives',
        until(scr, lambda: scr.state['last'] is not None))
    _age = LS.now_ms() - scr.state['readAt']
    ok_('[stream] ...aged by the status\'s wait too (%.0f ms, not 14000)' % _age, _age >= 15400)
    scr.close()
    fake.stop()
# A status cut off mid-reply (a server killed while answering) is retried,
# not the painter stopped: http.client's errors are not OSErrors.
_log = io.StringIO()
with contextlib.redirect_stderr(_log):
    fake = Fake(replay=dict(ACCEPT, replay=True, ageMs=100), status_cut=True,
                scanner={'enabled': True, 'running': True, 'error': None})
    scr = Watched(Glass(), LS.Painter((480, 320)), port=fake.port)
    scr.start(reconnect_s=0.2)
    try:
        _ran = until(scr, lambda: scr.state['last'] is not None)
    except Exception as e:                                    # noqa: BLE001
        _ran = '%s: %s' % (type(e).__name__, e)
    eq('[stream] a status cut off mid-reply: the stream still followed', _ran, True)
    eq('[stream] ...the status asked again later', scr.seed_due is not None, True)
    ok_('[stream] ...and said in the log', 'the status did not answer' in _log.getvalue())
    scr.close()
    fake.stop()

# The one-second tick: a verdict with nothing after it is dimmed at
# READ_STALE_MS, by the tick and nothing else, and the dim is drawn.
glass = Glass()
scr = Watched(glass, LS.Painter((480, 320)))
T = 5000000.0
scr.state['socketUp'] = True
CW.take(scr.state, dict(ACCEPT), T)
scr.redraw(T)
_n = len(glass.frames)
scr.tick(T + 15000)
eq('[tick] 15 s on: still a fresh ACCEPT', scr.views[-1]['cardClass'], 'go')
scr.tick(T + CW.READ_STALE_MS + 1)
eq('[tick] past READ_STALE_MS: the same card, stale', scr.views[-1]['cardClass'], 'go stale')
eq('[tick] ...redrawn by the tick', len(glass.frames), _n + 2)
_fresh, _stale = glass.frames[_n - 1], glass.frames[-1]
_box = tuple(int(v) for v in scr.painter.inner_rect)
ok_('[tick] ...and dimmed on the glass, as the page\'s .35',
    np.asarray(_stale.crop(_box).convert('L')).sum()
    < 0.6 * np.asarray(_fresh.crop(_box).convert('L')).sum())
_n = len(glass.frames)
scr.redraw(T + CW.READ_STALE_MS + 1)
eq('[tick] the same words again: nothing redrawn', len(glass.frames), _n)


# --- the process: blank on a stop, no panel, one frame to a file -----------------------
def wait_for(cond, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


for sig in (signal.SIGTERM, signal.SIGINT):
    fake = Fake(replay=dict(ACCEPT, replay=True, ageMs=100))
    fb = os.path.join(WORK, 'fb-%d' % sig)
    proc = subprocess.Popen([sys.executable, SCRIPT, '--fake-fb', fb, '--port', str(fake.port),
                             '--size', '320x240', '--bpp', '16'],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def lit():
        try:
            return any(open(fb, 'rb').read())
        except OSError:
            return False
    ok_('[process %s] it paints the file standing in for the panel' % sig.name, wait_for(lit))
    fake.send(ACCEPT)
    time.sleep(0.6)
    proc.send_signal(sig)
    try:
        rc = proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        rc = 'hung'
    data = open(fb, 'rb').read()
    eq('[process %s] it stops cleanly' % sig.name, rc, 0)
    eq('[process %s] ...and leaves the panel black, every byte of the frame' % sig.name,
       (len(data), any(data)), (320 * 240 * 2, False))
    fake.stop()

_np = subprocess.run([sys.executable, SCRIPT, '--fb', os.path.join(WORK, 'no-such-fb')],
                     capture_output=True, text=True, timeout=30)
eq('[process] no panel: a non-zero exit, for systemd to try again later', _np.returncode, 3)
eq('[process] ...said once', _np.stderr.count('no panel found'), 1)
_nn = subprocess.run([sys.executable, SCRIPT, '--fb-name', 'no-such-panel-driver'],
                     capture_output=True, text=True, timeout=30)
eq('[process] ...and the same when no framebuffer has the name asked for', _nn.returncode, 3)

_png = os.path.join(WORK, 'one.png')
_one = subprocess.run([sys.executable, SCRIPT, '--png', _png, '--case', 'not-connected'],
                      capture_output=True, text=True, timeout=30)
eq('[process] --png draws one frame of a corpus case', (_one.returncode, os.path.exists(_png)), (0, True))
if os.path.exists(_png):
    eq('[process] ...at 480x320 by default', Image.open(_png).size, (480, 320))
_blank = os.path.join(WORK, 'fb-blank')
with open(_blank, 'wb') as fh:
    fh.write(b'\xff' * (480 * 320 * 2))
_bl = subprocess.run([sys.executable, SCRIPT, '--fake-fb', _blank, '--blank'],
                     capture_output=True, text=True, timeout=30)
eq('[process] --blank blacks a panel left lit (the unit\'s ExecStopPost)',
   (_bl.returncode, any(open(_blank, 'rb').read())), (0, False))


# --- the wire: the reading carries its app, so DoorDash's Peak Pay is said --------------
try:
    with contextlib.redirect_stderr(io.StringIO()):
        import offer_parser as OP
        import scan_pi as SP
except Exception as e:                                        # noqa: BLE001
    print('no scanner here (%s) — skipping the reading\'s app' % e)
    SP = None
if SP is not None:
    _p = OP.parse('$9.40 Guaranteed (incl. tips) +$2.00 Peak Pay 9.8 mi Deliver by 7:15 PM')
    _r = OP.rate(_p, {'nowMinutes': 18 * 60 + 40, 'target': 25, 'band': 15})
    _out = io.StringIO()
    with contextlib.redirect_stdout(_out):
        SP.emit(_r, _p, {'total': 5}, True, whole=True)
    _sent = json.loads(_out.getvalue().strip().splitlines()[-1])
    eq('[wire] emit() puts the card\'s app on the reading', _sent.get('app'), 'doordash')
    _st = CW.new_state()
    _st['socketUp'] = True
    CW.take(_st, _sent, 1000.0)
    eq('[wire] ...so the card says DoorDash\'s top-up by its name',
       CW.card_view(_st, 1000.0)['boost'], 'incl. $2.00 Peak Pay')

done()
