"""The lite edition: what the one switch turns off, what it keeps, and the card.

    python3 rpi/test_lite.py
    LITE_SHOTS=/some/dir python3 rpi/test_lite.py    # ...and keep the screenshots

Lite (CLAUDE.md, lite/README.md) is the full rig with a few doors shut, not a
second program, so what can go wrong with it is narrow and has two directions:

  - a door left open — a NucBox question leaving a rig that has no NucBox, an
    upload or a report running on a Zero 2 W;
  - a door shut too far — the verdict, the money rules, the settings or the
    offers log lost along with the map, which would make lite a program that
    tells a driver less than the truth about what an offer pays.

So every "off" below is checked against the same server with the switch the
other way, where it must be on — a check that a fake NucBox was asked nothing
proves nothing until the same fake, asked the same way by a full server, is
seen to be asked. And the card is measured on the three panels lite lists, in
both themes, with the widest figures a card prints.

Its own file rather than a section of test_server.py, test_layout.py and
test_service.py: the switch is read at three seams in files other work edits
every day, and a suite of its own keeps those suites' diffs clean.
"""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'rpi'))
import lite as LT                                             # noqa: E402

os.environ['GPSLOG_DIR'] = ''
ok = bad = 0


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
    print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
          else '\nAll %d lite checks passed' % ok)
    sys.exit(1 if bad else 0)


# --- the switch, read the same by both halves --------------------------------
#
# The server reads it (lite/lite.js) and so does the scanner it spawns
# (rpi/lite.py). Two readers of one bit that disagreed would give a rig whose
# server shut the map while its scanner still read the label for it, or the
# other way round. So both are asked the same cases.
CASES = [
    # (env LITE, settings in config.json or None for no file, want)
    (None, None, False),             # nothing said: the full rig
    (None, {'lite': True}, True),
    (None, {'lite': 'true'}, False),  # exactly true, as carryTwo is read
    (None, {'lite': 1}, False),
    (None, {'lite': False}, False),
    ('1', None, True),
    ('1', {'lite': False}, True),    # the environment wins...
    ('0', {'lite': True}, False),    # ...both ways
    ('yes', {'lite': True}, True),   # not 1 or 0: the file decides
    ('yes', None, False),
]
_tmp = tempfile.mkdtemp()
try:
    for _i, (_env, _settings, _want) in enumerate(CASES):
        _root = os.path.join(_tmp, str(_i))
        os.makedirs(os.path.join(_root, 'rpi'))
        _cfg = os.path.join(_root, 'rpi', 'config.json')
        if _settings is not None:
            with open(_cfg, 'w') as _fh:
                json.dump({'settings': _settings}, _fh)
        _environ = {} if _env is None else {'LITE': _env}
        eq('rpi/lite.py: LITE=%r, settings %r' % (_env, _settings),
           LT.on_file(_cfg, _environ), _want)
        if shutil.which('node'):
            _js = subprocess.run(
                ['node', '-e', 'process.stdout.write(String(require(%r).on(%r, %s)))'
                 % (os.path.join(ROOT, 'lite', 'lite.js'), _root, json.dumps(_environ))],
                capture_output=True, text=True, timeout=30)
            eq('lite/lite.js agrees: LITE=%r, settings %r' % (_env, _settings),
               _js.stdout.strip(), 'true' if _want else 'false')
    # A config that is not JSON is the full rig, not a crash and not lite.
    _bad = os.path.join(_tmp, 'bad.json')
    open(_bad, 'w').write('{"settings": {"lite": tru')
    eq('an unreadable config is the full rig', LT.on_file(_bad, {}), False)
    eq('...and a loaded config with no settings block too', LT.on({'x': 1}, {}), False)
finally:
    shutil.rmtree(_tmp, ignore_errors=True)

# --- the scanner's seams ------------------------------------------------------
#
# The scanner needs a camera to run, so its seams are held as source: the bit
# read once after the config, the label's thread not started under it, both
# label submits and the bands gated on it. A seam that lost its `lite` would
# put a second OCR pass a card back on a Zero 2 W with nobody to read it.
_sp = open(os.path.join(ROOT, 'rpi', 'scan_pi.py'), encoding='utf-8').read()
ok_('scan_pi reads the switch once, after the config', re.search(
    r'cfg = load_config\(args\.config\)\n(?:\s*#.*\n)*\s*lite = LT\.on\(cfg\)', _sp))
ok_('...starts no map-label thread under it',
    'MapLabels(threaded=not args.no_thread and not lite)' in _sp)
eq('...submits no map label under it, from a card or a press',
   len(re.findall(r'if not lite and [^\n]*\n[^\n]*wants_map_label\(', _sp)), 2)
eq('...and those two are every map-label submit there is',
   len(re.findall(r'map_labels\.submit\(', _sp)), 2)
ok_('...and keeps no map bands under it', re.search(
    r'if lite:\n(?:\s*#.*\n)*\s*log\(\'map bands off \(lite\)\'\)\n\s*elif bands_on', _sp))
# ...and the backstop read (IDLE_READ_S) on a longer clock under it, never
# off: a missed offer is the failure lite exists to avoid, and the 12 Nov one
# waited 66 s for a read on a moving phone.
ok_('...and reads the card box on the backstop\'s longer clock under it, not never',
    'IDLE_READ_LITE_S if lite else IDLE_READ_S' in _sp
    and not re.search(r'IDLE_READ[A-Z_]* = None', _sp))
# ...and starts neither of the rescue's two spare threads under it, ~25 MB of
# engines for links that may be thrown away (pipeline._SPARE_WORKERS), while
# the full rig keeps them on: the switch, every call that moves it, and the
# heat guard that turns them back on when the Pi cools all go through one
# name that is false under lite.
ok_('...starts no spare-core reads under it, and the full rig keeps them',
    re.search(r'\n\s*spares = pair_reads and not lite\n\s*PL\.spare_cores\(spares\)\n', _sp))
eq('...and every call that moves the spare cores asks that name first',
   (len(re.findall(r'PL\.spare_cores\(', _sp)),
    len(re.findall(r'PL\.spare_cores\(spares\)|if spares and PL\.spare_cores\(', _sp))), (2, 2))
# ...and keeps no full-resolution frame between reads under it: ~12 MB held
# alive only for the experimental richer snap.
eq('...keeps no full frame between reads under it, and the full rig does',
   (len(re.findall(r"full_frame = \{'frame': frame", _sp)),
    len(re.findall(r"if not lite:\n\s*full_frame = \{'frame': frame", _sp))), (1, 1))
# ...and copies only the phone's window of the sensor for a read under it
# (PL.read_window, scan_pi.copy_window), not the whole 12 MB frame: the switch
# on a line of its own, the window cut only under it, at the read's copy and
# its partner's and nowhere else, from the one quad the read's Geometry
# freezes. The full rig's window is None, so its reads copy as they did.
ok_('...copies only the phone\'s window for a read under it, and the full rig the whole frame',
    re.search(r'\n\s*crop_read = lite and do_read\n\s*if crop_read and crop_ok and map_sensor is not None:'
              r'\n\s*window = PL\.read_window\(read_quad, capture_size\)\n', _sp))
eq('...and that is the one window there is, cut at the read\'s copy and its partner\'s',
   (len(re.findall(r'PL\.read_window\(', _sp)), len(re.findall(r'copy_window\(map_sensor', _sp)),
    len(re.findall(r'\bcrop_read\b', _sp))), (1, 2, 2))
# A sensor frame of another size than the corners' turns off the crop alone
# (crop_ok), at both copy sites: the phone view keeps composing inside the
# mapping, which only a mapping that raises turns off.
eq('...and a frame of another size turns off the crop alone, the mapping only when it raises',
   (len(re.findall(r'crop_ok(?:, window)? = False(?:, None)?\n\s*if not isinstance\(e, '
                   r'WindowMismatch\):\n\s*map_sensor = None\n', _sp)),
    len(re.findall(r'raise WindowMismatch\(', _sp))), (2, 1))
ok_('...from the quad the read freezes, read off the Scanner once',
    re.search(r'\n\s*read_quad = scanner\.quad\n', _sp)
    and 'hand_over(frame, now, backstop, read_quad, window)' in _sp
    and re.search(r'scanner\.geometry\(whole=whole_read,(?:[^\n]*\n){1,3}\s*quad=quad,', _sp))
# ...and keeps no drive tally under it (scan_pi.DriveRows, gps.DriveTally):
# a report for the NucBox a lite rig never syncs to, so the Phone is never
# asked to keep one (its keep_tally is DriveRows' first act) and no `drive` row
# is written. The one place a DriveRows is built is the full rig's branch.
ok_('...keeps no drive tally under it, and the full rig with a GPS and a journal does', re.search(
    r"if lite:\n(?:\s*#.*\n)*\s*log\('drive tally off \(lite\)'\)\n"
    r"\s*elif phone is not None and offer_log is not None:\n\s*drive = DriveRows\(", _sp))
eq('...and that is the only DriveRows, and the only tally a Phone is asked to keep',
   (len(re.findall(r'DriveRows\(', _sp)), len(re.findall(r'keep_tally', _sp))), (2, 1))
# The spare switch itself, both ways, on the reader's own pool: off, a link
# asked for is read in place (None) and no spare thread is ever started; on,
# it is taken by a spare thread. The answer is the chain's either way
# (pipeline._taken reads it in place when nothing was started ahead).
import threading                                                # noqa: E402
import pipeline as PL                                           # noqa: E402
PL.spare_cores(False)
_off = PL._ahead(lambda: 7)
eq('with the spares off a link is read in place, with no spare thread started',
   (_off, [t.name for t in threading.enumerate() if t.name.startswith('spare_')],
    PL._taken(_off, lambda: 7)), (None, [], 7))
PL.spare_cores(True)
_on = PL._ahead(lambda: 7)
eq('...and on, a spare thread takes it and gives the same answer',
   (_on is not None, PL._taken(_on, lambda: 7),
    len([t for t in threading.enumerate() if t.name.startswith('spare_')])),
   (True, 7, PL._SPARE_WORKERS))
# What it must NOT gate: the reader, the verdict, speech, the journal. If any
# of those names ever sits beside `lite` the switch has reached the money.
for _keep in ('Reader(', 'emit(', 'speak', 'JR.', 'OP.rate', 'unsure_payout'):
    ok_('scan_pi does not gate %s on lite' % _keep,
        not re.search(r'\blite\b[^\n]*%s|%s[^\n]*\blite\b' % (re.escape(_keep), re.escape(_keep)),
                      _sp))

# --- the journal sync, off under lite ----------------------------------------
_sj = tempfile.mkdtemp()
try:
    _jf = os.path.join(_sj, 'journal.jsonl')
    open(_jf, 'w').write('{"v":1,"at":1,"kind":"offer","id":"o-1"}\n')
    _cfgf = os.path.join(_sj, 'config.json')
    open(_cfgf, 'w').write('{}')
    # Port 9 on loopback: nothing listens there, so the full sync's answer is
    # its "did not answer" and nothing leaves this machine either way.
    _args = [sys.executable, os.path.join(ROOT, 'rpi', 'sync.py'), '--to', 'http://127.0.0.1:9',
             '--journal', _jf, '--config', _cfgf, '--no-pull']
    _lite = subprocess.run(_args, env=dict(os.environ, LITE='1'),
                           capture_output=True, text=True, timeout=60)
    eq('a lite rig\'s sync exits quietly (0)', _lite.returncode, 0)
    ok_('...and says the journal stays on the rig (%r)' % _lite.stdout.strip()[:80],
        'lite edition' in _lite.stdout and 'nothing sent' in _lite.stdout)
    _full = subprocess.run(_args, env=dict(os.environ, LITE='0'),
                           capture_output=True, text=True, timeout=60)
    ok_('...where the full rig\'s goes looking for the copy (%r)' % _full.stdout.strip()[:80],
        'did not answer' in _full.stdout and 'lite' not in _full.stdout)
finally:
    shutil.rmtree(_sj, ignore_errors=True)

# --- the scripts ----------------------------------------------------------------
for _sh in ('lite/install.sh', 'lite/kiosk.sh', 'rpi/install-service.sh'):
    _p = subprocess.run(['bash', '-n', os.path.join(ROOT, _sh)], capture_output=True, text=True)
    eq('%s parses (bash -n)' % _sh, (_p.returncode, _p.stderr.strip()), (0, ''))
    ok_('...and is executable', os.access(os.path.join(ROOT, _sh), os.X_OK))
    if shutil.which('shellcheck'):
        _sc = subprocess.run(['shellcheck', '-S', 'error', os.path.join(ROOT, _sh)],
                             capture_output=True, text=True)
        eq('%s has no shellcheck errors' % _sh, _sc.stdout.strip(), '')
_inst = open(os.path.join(ROOT, 'lite', 'install.sh'), encoding='utf-8').read()
_kiosk = open(os.path.join(ROOT, 'lite', 'kiosk.sh'), encoding='utf-8').read()
ok_('lite/install.sh installs the service through the full rig\'s installer, with LITE=1',
    re.search(r'LITE=1 [^\n]*bash "\$PROJECT/rpi/install-service\.sh"', _inst))
for _pkg in ('python3-picamera2', 'python3-opencv', 'tesseract-ocr', 'nodejs', 'espeak-ng'):
    ok_('lite/install.sh installs %s' % _pkg, _pkg in _inst)
ok_('...without the recommends that pull a desktop onto Lite',
    _inst.count('--no-install-recommends') >= 2)
ok_('...and replaces its own desktop lines by their marker rather than adding more',
    'grep -vF "$MARK"' in _inst)
# KIOSK=lcd: the card with no browser, painted by rpi/lite_screen.py. Its two
# packages for that choice only, no browser installed for it, and the painter
# as lean as lite must be on a Zero 2 W: no thread of its own, never the
# scanner or OpenCV loaded, and its words the page's own through card_words
# (rpi/test_card_words.py holds the two equal; rpi/test_lite_screen.py the
# drawing).
ok_('lite/install.sh offers KIOSK=lcd', 'auto|desktop|cage|none|lcd)' in _inst)
ok_('...installing PIL and DejaVu Sans for it, and only for it',
    '[ "$KIOSK" = "lcd" ] && pkgs+=(python3-pil fonts-dejavu-core)' in _inst)
ok_('...and no browser for it', '[ "$KIOSK" != "none" ] && [ "$KIOSK" != "lcd" ]' in _inst)
ok_('...its unit runs the painter and blacks the panel after any stop',
    'rpi/lite_screen.py" $LCD_ARGS' in _inst and '--blank $LCD_ARGS' in _inst
    and 'Restart=on-failure' in _inst[_inst.index('uberscan-screen.service <<UNIT'):])
_ls = open(os.path.join(ROOT, 'rpi', 'lite_screen.py'), encoding='utf-8').read()
ok_('the painter starts no thread and loads neither the scanner nor OpenCV',
    'threading' not in _ls and 'import cv2' not in _ls and 'import scan_pi' not in _ls)
ok_('...and words its card with card_words, the page\'s take() and render()',
    'import card_words as CW' in _ls and 'CW.card_view(' in _ls and 'CW.take(' in _ls)
ok_('the kiosk waits for the server before opening the browser',
    _kiosk.index('/api/lite') < _kiosk.index('exec "$BROWSER"'))
ok_('...holds a lock, so two autostarts open one card', 'flock -n 9' in _kiosk)
ok_('...and opens full screen with no prompt after a power cut',
    '--kiosk' in _kiosk and '--disable-session-crashed-bubble' in _kiosk)


# What the kiosk hands the browser, run for real with the browser stubbed (both
# names, so a Chromium on this machine is never the one found). It used to hand
# over the card's address after WAIT whether or not the server had answered,
# and Chromium's "This site can't be reached" never retries: on a boot slower
# than WAIT the glass showed that page for the shift. Now a server that did not
# answer gets lite/waiting.html, which asks again by itself (checked in a
# browser further down); one that answered gets the card, as before.
#
# `running` is what pgrep -af chromium says is running (its "pid command line"
# lines; none by default), from a pgrep of its own on PATH, so a Chromium on
# the machine running the suite is never the one seen either.
def kiosk_opens(url, running=()):
    work = tempfile.mkdtemp()
    try:
        stub = os.path.join(work, 'bin')
        os.makedirs(stub)
        with open(os.path.join(work, 'running'), 'w') as fh:
            fh.write(''.join(line + '\n' for line in running))
        with open(os.path.join(stub, 'pgrep'), 'w') as fh:
            fh.write('#!/bin/sh\ncat "%s"\n' % os.path.join(work, 'running'))
        os.chmod(os.path.join(stub, 'pgrep'), 0o755)
        for name in ('chromium-browser', 'chromium'):
            with open(os.path.join(stub, name), 'w') as fh:
                fh.write('#!/bin/sh\nfor a in "$@"; do last="$a"; done\n'
                         'printf %%s "$last" > "%s"\n' % os.path.join(work, 'opened'))
            os.chmod(os.path.join(stub, name), 0o755)
        env = dict(os.environ, PATH=stub + os.pathsep + os.environ.get('PATH', ''),
                   URL=url, WAIT='1', XDG_RUNTIME_DIR=work)
        p = subprocess.run(['bash', os.path.join(ROOT, 'lite', 'kiosk.sh')], env=env,
                           capture_output=True, text=True, timeout=30)
        opened = os.path.join(work, 'opened')
        kiosk_opens.stderr = p.stderr
        return p.returncode, (open(opened).read() if os.path.exists(opened) else None)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _closed_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


_dead = 'http://127.0.0.1:%d/' % _closed_port()
_rc, _opened = kiosk_opens(_dead)
eq('the kiosk, with no server answering, opens the waiting page with the card\'s address after its #',
   (_rc, _opened), (0, 'file://' + os.path.join(ROOT, 'lite', 'waiting.html').replace(' ', '%20')
                    + '#' + _dead))
ok_('...a page that is there in the checkout', os.path.isfile(os.path.join(ROOT, 'lite', 'waiting.html')))

import http.server                                            # noqa: E402
import threading                                              # noqa: E402


class _Up(http.server.BaseHTTPRequestHandler):
    # Like the server: /api/lite is at the root, and live.html/api/lite is no
    # address at all. The 9 Dec 2026 boot asked that one, a 404, and opened
    # "not found" in place of the panel.
    def do_GET(self):
        if self.path != '/api/lite':
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b'{"lite": true}')

    def log_message(self, *a):
        pass


_up = http.server.HTTPServer(('127.0.0.1', 0), _Up)
threading.Thread(target=_up.serve_forever, daemon=True).start()
try:
    _live = 'http://127.0.0.1:%d/' % _up.server_address[1]
    eq('...and with the server up, the card\'s own address, as before', kiosk_opens(_live), (0, _live))
    eq('...and a page (install-kiosk.sh opens live.html) is asked at the server\'s root, '
       'and opened as given', kiosk_opens(_live + 'live.html'), (0, _live + 'live.html'))

    # Never a second panel (the owner's rig, 10 Dec 2026): the usual Chromium,
    # on a profile of its own, already showed live.html when the kiosk opened
    # another, and the two decoding the phone view slowed every read from
    # about 1.5 s to about 2.4 s. A Chromium already on this server's panel:
    # no browser, exit 0, and a line saying why.
    _port = _up.server_address[1]
    _usual = '1234 /usr/lib/chromium/chromium --user-data-dir=/home/driver/.config/manager '
    eq('a Chromium already on the panel (live.html, by localhost): the kiosk opens nothing, '
       'and exits 0', kiosk_opens(_live + 'live.html',
                                  [_usual + 'http://localhost:%d/live.html' % _port]), (0, None))
    ok_('...and says so on stderr (got %r)' % kiosk_opens.stderr.strip()[-160:],
        'already open in another browser' in kiosk_opens.stderr)
    eq('...the same by 127.0.0.1, with a query after the page',
       kiosk_opens(_live + 'live.html', [_usual + 'http://127.0.0.1:%d/live.html?view=screen' % _port]),
       (0, None))
    eq('...and the lite card: a Chromium on /lite/lite.html keeps the card\'s kiosk shut',
       kiosk_opens(_live, [_usual + 'http://localhost:%d/lite/lite.html' % _port]), (0, None))
    eq('...and one at the card\'s own address keeps it shut too',
       kiosk_opens(_live, [_usual + '--app=http://127.0.0.1:%d/' % _port,
                           _usual + 'http://127.0.0.1:%d/' % _port]), (0, None))
    # ...and what is NOT the panel opens it, as before: the kiosk's own
    # profile (a browser of its own from an earlier start, which the lock is
    # for), Chromium's child processes, another page or another port on this
    # machine, the same page on another machine, and nothing running at all.
    for _why, _lines in (
            ('the kiosk\'s own profile',
             ['77 chromium --kiosk --user-data-dir=/run/user/1000/uberscan-kiosk-profile '
              'http://localhost:%d/live.html' % _port]),
            ('a renderer of the usual browser',
             ['78 /usr/lib/chromium/chromium --type=renderer http://localhost:%d/live.html' % _port]),
            ('the usual browser at the keypad', [_usual + 'http://localhost:%d/index.html' % _port]),
            ('the usual browser at the HTTP manager', [_usual + 'http://localhost:9090/']),
            ('live.html of another port', [_usual + 'http://localhost:%d/live.html' % (_port + 1)]),
            ('live.html of another machine', [_usual + 'http://192.0.2.7:%d/live.html' % _port]),
            ('a Chromium with no address', [_usual.strip()])):
        eq('...not the panel, so the kiosk opens: %s' % _why,
           kiosk_opens(_live + 'live.html', _lines), (0, _live + 'live.html'))
finally:
    _up.shutdown()
    _up.server_close()

# The unit itself, as install-service.sh writes it with LITE=1 and without:
# id and systemctl shadowed and /etc pointed into a temp dir, test_service.py's
# own way, so nothing here touches the machine.
if shutil.which('bash'):
    def unit_for(extra):
        work = tempfile.mkdtemp()
        try:
            stub = os.path.join(work, 'bin')
            os.makedirs(stub)
            for name, body in (('id', '#!/bin/sh\necho 0\n'),
                               ('systemctl', '#!/bin/sh\nexit 0\n'),
                               ('logname', '#!/bin/sh\necho driver\n')):
                with open(os.path.join(stub, name), 'w') as fh:
                    fh.write(body)
                os.chmod(os.path.join(stub, name), 0o755)
            unit_dir = os.path.join(work, 'etc')
            os.makedirs(unit_dir)
            os.makedirs(os.path.join(work, 'project', 'rpi'))
            script = open(os.path.join(ROOT, 'rpi', 'install-service.sh')).read().replace(
                '/etc/systemd/system/uberscan.service', os.path.join(unit_dir, 'u.service'))
            run_me = os.path.join(work, 'project', 'rpi', 'install-service.sh')
            open(run_me, 'w').write(script)
            env = dict(os.environ, PATH=stub + os.pathsep + os.environ.get('PATH', ''),
                       SUDO_USER='driver', SPEAK='1', NODE=shutil.which('node') or '/usr/bin/node')
            env.pop('LITE', None)
            env.update(extra)
            p = subprocess.run(['bash', run_me], env=env, capture_output=True, text=True, timeout=60)
            path = os.path.join(unit_dir, 'u.service')
            return p.returncode, (open(path).read() if os.path.exists(path) else '')
        finally:
            shutil.rmtree(work, ignore_errors=True)

    _rc, _unit = unit_for({'LITE': '1'})
    eq('install-service.sh runs with LITE=1', _rc, 0)
    ok_('...and the unit carries Environment=LITE=1', '\nEnvironment=LITE=1\n' in _unit)
    ok_('...beside the scanner\'s own lines, still', 'Environment=SCANNER_SPEAK=1' in _unit
        and 'ExecStart=' in _unit and 'server.js' in _unit)
    _rc0, _unit0 = unit_for({})
    eq('...and without it', _rc0, 0)
    ok_('...the full rig\'s unit has no LITE line at all', 'LITE' not in _unit0)
    _rc2, _unit2 = unit_for({'LITE': 'yes'})
    ok_('...nor does one given anything but 1', 'LITE' not in _unit2)

# --- the server, both ways --------------------------------------------------------
if shutil.which('node') is None:
    print('no node on this machine — skipping the server and page checks')
    done()


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start(env, journal, port=None):
    port = port or free_port()
    proc = subprocess.Popen(
        ['node', os.path.join(ROOT, 'server.js')],
        env=dict(os.environ, PORT=str(port), HTTPS_PORT='0', JOURNAL=journal, **env),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    base = 'http://127.0.0.1:%d' % port
    for _ in range(150):
        try:
            urllib.request.urlopen(base + '/api/lite', timeout=1).read()
            return proc, base
        except Exception:
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError('the server never came up')


def stop(proc):
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_opener = urllib.request.build_opener(NoRedirect)


def raw(base, path, body=None, method=None):
    req = urllib.request.Request(base + path, data=body, method=method)
    if body is not None:
        req.add_header('Content-Type', 'application/json')
    try:
        r = _opener.open(req, timeout=8)
        return r.status, r.read().decode('utf-8', 'replace'), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace'), dict(e.headers)


def target(base, tgt, method='GET'):
    """A request whose target is sent exactly as given, which urllib will not
    do: an absolute-form `http://host:port/path`, a backslash, a dot segment,
    a fragment. (status, body)."""
    import http.client
    host, port = base.split('//', 1)[1].rsplit(':', 1)
    conn = http.client.HTTPConnection(host, int(port), timeout=8)
    try:
        conn.request(method, tgt)
        r = conn.getresponse()
        return r.status, r.read().decode('utf-8', 'replace')
    finally:
        conn.close()


def as_json(text):
    try:
        return json.loads(text)
    except ValueError:
        return None


_fake = subprocess.Popen(['node', os.path.join(ROOT, 'tests', 'fake-nucbox.js')],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
_fake_base = 'http://127.0.0.1:%d' % json.loads(_fake.stdout.readline())['port']


def asked():
    return json.loads(urllib.request.urlopen(_fake_base + '/__asked', timeout=5).read())


# A scanner that reads one card, as rpi/scan_pi.py's emit() puts it on the
# wire: the verdict already decided, which is the point — the server and the
# card only carry it.
_work = tempfile.mkdtemp()
_scanner = os.path.join(_work, 'scanner.py')
with open(_scanner, 'w') as _fh:
    _fh.write(
        'import json, time\n'
        'r = {"ready": True, "locked": True, "whole": True, "state": "go", "perHour": 31.4,\n'
        '     "grossPerHour": 36.0, "billedMinutes": 22, "pay": 14.25, "minutes": 22,\n'
        '     "miles": 6.1, "perMile": 1.98, "cost": 2.14, "costPerMile": 0.35,\n'
        '     "target": 25, "band": 15, "app": "uber",\n'
        '     "pickup": "Example Grill", "dropoff": "250 Example Road",\n'
        '     "places": ["Example Grill", "250 Example Road"],\n'
        '     "offer": {"id": "lite-1", "pay": 14.25, "minutes": 22, "billedMinutes": 22,\n'
        '               "miles": 6.1, "cost": 2.14, "perHour": 31.4, "target": 25, "band": 15,\n'
        '               "costPerMile": 0.35, "state": "go", "app": "uber"}}\n'
        'while True:\n'
        '    r["at"] = int(time.time() * 1000)\n'
        '    print(json.dumps(r), flush=True)\n'
        '    time.sleep(0.5)\n')

NBX_ENV = {'NUCBOX_SEARCH': _fake_base, 'NUCBOX_ROUTER': _fake_base,
           'NUCBOX_STREETS': _fake_base, 'NUCBOX_PROBE_MS': '300',
           'NUCBOX_TIMEOUT_MS': '800',
           'SCANNER': '1', 'SCANNER_CMD': sys.executable, 'SCANNER_ARGS': _scanner}

# Every door lite shuts, with a request that would reach the feature behind it.
SHUT = [
    ('GET', '/api/earnings', None),
    ('POST', '/api/earnings/shot', b'{}'),
    ('GET', '/api/gold', None),
    ('POST', '/api/gold/shot', b'{}'),
    ('GET', '/places/', None),
    ('GET', '/api/placeslink', None),
    ('GET', '/api/shift', None),
    ('GET', '/shift.html', None),
    ('POST', '/api/journal/ingest', b'{"rows": []}'),
    ('POST', '/api/held-end', b'{}'),
    ('POST', '/api/held-pickup', b'{}'),
    ('POST', '/api/mapwalk', b'{}'),
    ('GET', '/map.html', None),
    # Round B: the owner's special days, a Trends reading aid lite never loads.
    ('GET', '/api/specialdays', None),
    ('POST', '/api/specialdays', b'{"add": "2026-10-31"}'),
    # Review wave 1: the copy machine's other door, the snap's note and the
    # Trends tab (refused inline in server.js before, and by the list now).
    # Bodies a full server refuses with a 400, so its side writes nothing.
    ('POST', '/api/config/backup', b'{}'),
    ('POST', '/api/snap/note', b'{}'),
    ('GET', '/api/trends', None),
]
# ...and the doors asked of lite only, with a body the full server would act
# on: a snap press (takeSnap, its screenshot tool, a folder under snaps/) and a
# calibration a full server keeps as config-backup.json. Both land beside the
# journal, so what lite left there says whether the feature ran.
SHUT_LITE_ONLY = [
    ('POST', '/api/snap', b'{}'),
    ('POST', '/api/config/backup', json.dumps(
        {'quad': [[10, 10], [300, 12], [298, 600], [12, 598]]}).encode()),
]
# ...and what it keeps, which a phone on the same Wi-Fi uses to set it up.
KEPT = ['/live.html', '/index.html', '/lite/lite.html', '/api/status', '/api/journal',
        '/api/settings', '/api/frame.jpg']

try:
    _lj = os.path.join(_work, 'lite.jsonl')
    open(_lj, 'w').close()
    _before = len(asked())
    _lp, _lb = start(dict(NBX_ENV, LITE='1'), _lj)
    try:
        _s, _body, _h = raw(_lb, '/')
        eq('[lite] / goes to the card', (_s, _h.get('Location')), (302, '/lite/lite.html'))
        _s, _body, _h = raw(_lb, '/lite/lite.html')
        ok_('[lite] ...which is served', _s == 200 and 'id="card"' in _body)
        _info = as_json(raw(_lb, '/api/lite')[1]) or {}
        eq('[lite] /api/lite says so', _info.get('lite'), True)
        ok_('[lite] ...and lists the NucBox among what is off',
            any('NucBox' in w for w in _info.get('off') or []))
        # The offline shell on a lite rig (sw.js ASSETS, one Cache.addAll):
        # what /api/lite says it shuts is refused, and every other entry is
        # served, so the worker's install no longer fails whole.
        _sw = open(os.path.join(ROOT, 'sw.js')).read()
        _assets = re.findall(r"^\s*'([^']+)',", _sw[_sw.index('var ASSETS'):_sw.index('];', _sw.index('var ASSETS'))], re.M)
        _shut = _info.get('shut') or []
        ok_('[lite] /api/lite names the shell pages it shuts, each one in ASSETS',
            _shut and all(a in _assets for a in _shut))
        for _a in _assets:
            _s = raw(_lb, '/' + _a.lstrip('./'))[0]
            if _a in _shut:
                eq('[lite] shell page %s is shut' % _a, _s, 404)
            else:
                ok_('[lite] shell file %s is served (%d)' % (_a, _s), _s in (200, 302))
        ok_('[lite] sw.js leaves out what /api/lite shuts', 'j.shut' in _sw and 'shellList()' in _sw)
        for _method, _path, _data in SHUT:
            _s, _body, _h = raw(_lb, _path, _data, _method)
            _j = as_json(_body) or {}
            eq('[lite] %s %s is shut (404, saying lite)' % (_method, _path),
               (_s, _j.get('lite')), (404, True))
        for _method, _path, _data in SHUT_LITE_ONLY:
            _s, _body, _h = raw(_lb, _path, _data, _method)
            eq('[lite] %s %s, with a body the feature would take, is shut (404, saying lite)'
               % (_method, _path), (_s, (as_json(_body) or {}).get('lite')), (404, True))
        eq('[lite] ...and neither a snap folder nor a config backup was written beside the journal',
           [os.path.exists(os.path.join(_work, 'snaps')),
            os.path.exists(os.path.join(_work, 'config-backup.json'))], [False, False])
        ok_('[lite] /api/lite names snaps and the Trends tab among what is off',
            all(w in (_info.get('off') or []) for w in ('snaps', 'the Trends tab',
                                                        'the journal copy (sync)')))
        # map.html is the map check page; Map view is the panel's own map,
        # whose pins and walk are shut on their own rows. The 404 for
        # /map.html said "Map view" (the navigation round, Dec 2026).
        _s, _body, _h = raw(_lb, '/map.html')
        eq('[lite] /map.html is refused as the map check page, not as Map view',
           (_s, (as_json(_body) or {}).get('error')),
           (404, 'the map check page: not part of the lite edition'))
        ok_('[lite] ...and /api/lite lists it under that name',
            'the map check page' in (_info.get('off') or []))
        # ...by every spelling route() serves them by, not only the plain one.
        # lite/lite.js read the target up to its `?` and decoded it, while
        # route() asks url.parse's pathname, which drops an absolute-form
        # target's scheme and host, and the fragment, and turns a backslash
        # into a slash; the static handler then resolves dot segments and a
        # doubled slash. Each of these reached the page or the report behind
        # a shut door: `http://host/api/shift` started the shift report's
        # Python on a lite rig. Now lite asks Lite.decodedPath, which is what
        # route() calls.
        for _tgt in [_lb + _p for _p in ('/api/shift', '/shift.html', '/map.html',
                                         '/places/index.html', '/api/placeslink')] + [
                '/%61pi/shift', '/shift%2Ehtml', '/api/shift#x', '/api\\shift',
                '/x/../shift.html', '//map.html']:
            _s, _body = target(_lb, _tgt)
            eq('[lite] GET %s is shut too (404, saying lite)' % _tgt,
               (_s, (as_json(_body) or {}).get('lite')), (404, True))
        eq('[lite] ...and an absolute-form target to a kept door is still served',
           target(_lb, _lb + '/api/status')[0], 200)
        for _path in KEPT:
            _s, _body, _h = raw(_lb, _path)
            # The frame answers 404 with no picture yet (this server has no
            # camera): kept is "not shut by lite", whatever the route says.
            ok_('[lite] %s is kept (%d)' % (_path, _s),
                _s < 500 and (as_json(_body) or {}).get('lite') is not True
                and (_s == 200 or _path == '/api/frame.jpg'))
        eq('[lite] the NucBox reads as not set, whatever the environment names',
           {k: v for k, v in (as_json(raw(_lb, '/api/nbx')[1]) or {}).items() if k != 'ok'},
           {'search': False, 'route': False, 'streets': False})
        _s, _body, _h = raw(_lb, "/api/nbx/search?q=McDonald%27s&viewbox=-44.65,34.04,-44.45,33.87")
        ok_('[lite] a search asked of the relay is answered "not set", not relayed (%d)' % _s,
            _s != 200 or not (as_json(_body) or {}).get('hits'))
        _s = raw(_lb, '/api/nbx/route?points=-44.5499,33.9526;-44.3880,33.7490')[0]
        ok_('[lite] ...and a route (%d)' % _s, _s != 200)
        # DoorDash's map label held to the card's miles (map-view.js
        # guessHold, the owner's snap of 20 Nov) is Map view's, which lite
        # has not: its panel loads no map-view.js, and the questions the
        # hold would ask, the label's street and the road from the store,
        # are answered "not set" (and counted with the rest below).
        _s, _body, _h = raw(_lb, '/lite/lite.html')
        ok_('[lite] the panel loads no Map view, so no map label is ever placed or held',
            _s == 200 and 'map-view.js' not in _body and 'guessHold' not in _body)
        _s, _body, _h = raw(_lb, '/api/nbx/search?street=62%20Selbury%20Cir'
                                 '&viewbox=-44.66,34.10,-44.40,33.84')
        ok_('[lite] ...and the label\'s street asked of the relay is not relayed (%d)' % _s,
            _s != 200 or not (as_json(_body) or {}).get('hits'))
        _s = raw(_lb, '/api/nbx/route?points=-44.53000,33.97000;-44.47140,34.01860')[0]
        ok_('[lite] ...nor the road from the store it would hold the label to (%d)' % _s,
            _s != 200)
        # The verdict, carried as ever: the scanner decided it, the server keeps
        # it, /api/status serves it to the card.
        _last = None
        for _ in range(60):
            _last = (as_json(raw(_lb, '/api/status')[1]) or {}).get('last')
            if _last and _last.get('ready'):
                break
            time.sleep(0.1)
        _last = _last or {}
        eq('[lite] the verdict still arrives: state, $/hr, pay, minutes, miles, $/mi',
           [_last.get(k) for k in ('state', 'perHour', 'pay', 'minutes', 'miles', 'perMile')],
           ['go', 31.4, 14.25, 22, 6.1, 1.98])
        eq('[lite] ...against the driver\'s own target and cost per mile',
           [_last.get('target'), _last.get('costPerMile')], [25, 0.35])
        # Long enough for the first probe (a second in) and several more at
        # NUCBOX_PROBE_MS, and the card searched.
        time.sleep(2.0)
        eq('[lite] and not one question reached the NucBox', asked()[_before:], [])
        # The fake does not record its health probes, so they are read where
        # the server keeps their outcome: none, under lite, for no service.
        eq('[lite] ...nor one probe of its health',
           (as_json(raw(_lb, '/api/status')[1]) or {}).get('nucbox'),
           {'search': None, 'route': None, 'streets': None})
    finally:
        stop(_lp)
    ok_('[lite] the banner says which program started',
        'lite edition' in (_lp.stdout.read() if _lp.stdout else ''))

    # The same server, the switch the other way: every door open again, and
    # the same fake asked — which is what makes "asked nothing" above mean
    # something.
    _fj = os.path.join(_work, 'full.jsonl')
    open(_fj, 'w').close()
    _before = len(asked())
    _fp, _fb = start(dict(NBX_ENV, LITE='0'), _fj)
    try:
        _s, _body, _h = raw(_fb, '/')
        ok_('[full] / is the keypad, as ever', _s == 200 and 'data-page="keypad"' in _body)
        eq('[full] /api/lite says not lite', as_json(raw(_fb, '/api/lite')[1]), {'lite': False})
        for _method, _path, _data in SHUT:
            _s, _body, _h = raw(_fb, _path, _data, _method)
            ok_('[full] %s %s is not shut by lite (%d)' % (_method, _path, _s),
                (as_json(_body) or {}).get('lite') is not True)
        eq('[full] the NucBox reads as set',
           {k: v for k, v in (as_json(raw(_fb, '/api/nbx')[1]) or {}).items() if k != 'ok'},
           {'search': True, 'route': True, 'streets': True})
        raw(_fb, "/api/nbx/search?q=McDonald%27s&viewbox=-44.65,34.04,-44.45,33.87")
        # Until it has been probed (the first probe a second after boot), up
        # to 8 s, not a flat 2: the server's start and the search before it
        # are on the same clock, and a loaded machine spent the second's margin.
        # Both are things that must happen; how soon is not what is checked.
        for _ in range(80):
            if (((as_json(raw(_fb, '/api/status')[1]) or {}).get('nucbox') or {})
                    .get('search') or {}).get('up') is True:
                break
            time.sleep(0.1)
        ok_('[full] ...and is asked, through the relay (%d)' % len(asked()[_before:]),
            len(asked()[_before:]) >= 1)
        ok_('[full] ...and probed: its search is up',
            ((as_json(raw(_fb, '/api/status')[1]) or {}).get('nucbox') or {})
            .get('search', {}).get('up') is True)
    finally:
        stop(_fp)

    # The along-route figures for a DoorDash card with its store and no
    # customer (server.js alongHint, the owner's snap of 20 Nov): an order in
    # the car, its door pinned, the card's store on the fake. The full rig
    # asks the NucBox and says them on the pair line; lite asks nothing and
    # says nothing, the pair line otherwise the same. Invented doors.
    _al_scanner = os.path.join(_work, 'along.py')
    with open(_al_scanner, 'w') as _fh:
        _fh.write(
            'import json, time\n'
            'fix = {"lat": 33.9526, "lon": -44.5499, "gpsOk": True, "gpsMode": 3, "gpsAge": 1,\n'
            '       "gpsErr": 5}\n'
            'o = dict(fix, id="lite-dd", pay=7.10, minutes=20, billedMinutes=20, miles=2.0,\n'
            '         cost=0.7, perHour=19.2, state="no", app="doordash", screen="dd.offer",\n'
            '         pickup="Example Noodles", pickupLine="120 Marrowby Lane, Harrowen",\n'
            '         dropoff=None, stops=2, whole=True, hasTotal=False, legs=1)\n'
            'r = {"ready": True, "locked": True, "whole": True, "state": "no", "perHour": 19.2,\n'
            '     "grossPerHour": 21.3, "billedMinutes": 20, "pay": 7.10, "minutes": 20,\n'
            '     "cardMinutes": 20, "miles": 2.0, "cost": 0.7, "costPerMile": 0.35,\n'
            '     "target": 25, "band": 15, "app": "doordash"}\n'
            'print(json.dumps(r), flush=True)\n'
            'print(json.dumps({"offer": o}), flush=True)\n'
            'while True:\n'
            '    r["at"] = int(time.time() * 1000)\n'
            '    print(json.dumps(r), flush=True)\n'
            '    time.sleep(0.3)\n')
    _al_seen = {}
    for _mode in ('1', '0'):
        _aj = os.path.join(_work, 'along-%s' % _mode, 'offers.jsonl')
        os.makedirs(os.path.dirname(_aj))
        open(_aj, 'w').close()
        _now = int(time.time() * 1000)
        with open(os.path.join(os.path.dirname(_aj), 'holding.json'), 'w') as _fh:
            json.dump({'v': 2, 'orders': [{
                'id': 'lite-a', 'acceptedAt': _now - 60000, 'pay': 9.48, 'minutes': 40.0,
                'miles': 5.0, 'cost': 1.5, 'app': 'uber',
                'dropoff': '1106 Brindlewood Way, Harrowen, GA 90660',
                'card': {'lat': 33.9526, 'lon': -44.5499, 'gpsOk': True, 'gpsMode': 3,
                         'gpsAge': 1, 'gpsErr': 5, 'miles': 6.0},
                'endPin': {'dropoff': '1106 Brindlewood Way, Harrowen, GA 90660',
                           'lat': 33.9650, 'lon': -44.5400, 'doorLevel': True,
                           'pinnedAt': _now, 'by': 'server'}}]}, _fh)
        _before = len(asked())
        _ap, _ab = start(dict(NBX_ENV, LITE=_mode, SCANNER_ARGS=_al_scanner,
                              HOLD_GRACE_MS='600000'), _aj)
        try:
            _st = None
            for _ in range(50):
                _st = (as_json(raw(_ab, '/api/status')[1]) or {}).get('last') or {}
                if (_st.get('stack') or {}).get('along'):
                    break
                time.sleep(0.1)
            _al_seen[_mode] = {'stack': bool(_st.get('stack')),
                               'along': (_st.get('stack') or {}).get('along'),
                               'asked': len(asked()[_before:])}
        finally:
            stop(_ap)
    eq('[lite] a DoorDash card with its store and no customer, an order in the car: the pair '
       'line, and no along-route figures, not one question asked',
       _al_seen.get('1'), {'stack': True, 'along': None, 'asked': 0})
    ok_('[full] ...where the full rig asks and says them (%r)' % (_al_seen.get('0'),),
        (_al_seen.get('0') or {}).get('along') is not None
        and (_al_seen.get('0') or {}).get('asked', 0) >= 1)

    # The NucBox out of reach (server.js nbxOff, the panel's red NO NUCBOX on
    # live.html): a lite rig has no NucBox to miss, so the warning must never
    # come up there, even with an environment that names a NucBox nobody
    # answers at. Port 9 on loopback refuses at once; NUCBOX_OFF_MS shortens
    # the minute the warning waits for. The same settings on a full server
    # raise it, which is what makes its absence under lite mean something.
    _dead = 'http://127.0.0.1:9'
    _off_env = {'NUCBOX_SEARCH': _dead, 'NUCBOX_ROUTER': _dead, 'NUCBOX_STREETS': _dead,
                'NUCBOX_PROBE_MS': '150', 'NUCBOX_OFF_MS': '300', 'NUCBOX_TIMEOUT_MS': '500',
                'SCANNER': '0'}
    for _mode in ('1', '0'):
        _oj = os.path.join(_work, 'off-%s.jsonl' % _mode)
        open(_oj, 'w').close()
        _op, _ob = start(dict(_off_env, LITE=_mode), _oj)
        try:
            _seen = None
            for _ in range(40):
                _seen = (as_json(raw(_ob, '/api/status')[1]) or {}).get('nucboxOff')
                if _seen:
                    break
                time.sleep(0.1)
            if _mode == '1':
                eq('[lite] a NucBox nobody answers at never raises NO NUCBOX', _seen, None)
            else:
                ok_('[full] ...where the full rig raises it (%r)' % (_seen,), bool(_seen))
        finally:
            stop(_op)
finally:
    _fake.kill()

_lite_page = open(os.path.join(ROOT, 'lite', 'lite.html'), encoding='utf-8').read()
ok_('the lite card has no NucBox line of its own to show',
    'nucbox' not in _lite_page.lower())

# The big card's rate and its money, lifted out of the page and run in node as
# test_scanjs and test_keypad run theirs: lite's rateText asked whether a rate
# was wide before rounding it, so 99.96 printed "$100.0" and -0.04 "-$0.0",
# after live.html, scan.js and ui.js had been fixed (the review of the pages,
# Dec 2026). A fix to how an offer is said reaches lite the same day.
if shutil.which('node'):
    _said = subprocess.run(
        ['node', '-e',
         'const s=require("fs").readFileSync(process.argv[1],"utf8");'
         'const lift=(n)=>new Function(s.match(new RegExp("function "+n+"\\\\b[\\\\s\\\\S]*?\\\\n  \\\\}"))[0]'
         '+";return "+n)();'
         'const r=lift("rateText"), m=lift("money");'
         'console.log(JSON.stringify([[99.96,99.94,-99.96,-0.04,100.4,9.84].map(r),'
         '[m(-0.004,2),m(-0.4,0),m(-1.25,2),m(14,2)]]));',
         os.path.join(ROOT, 'lite', 'lite.html')],
        capture_output=True, text=True)
    eq('lite\'s big card rounds a rate before it asks its width and its sign, '
       'and prints no minus on a zero',
       _said.stdout.strip() or _said.stderr.strip()[-300:],
       json.dumps([['$100', '$99.9', '-$100', '$0.0', '$100', '$9.8'],
                   ['$0.00', '$0', '-$1.25', '$14.00']], separators=(',', ':')))

# --- the words and the raw figures: card-words.js, never a lite copy --------------
#
# The card's raw $/hr and $/mi and its CHECK THE PHONE are worked out in one
# file both panels load. Asked here directly, in node, with the honesty rules
# the owner set (Nov 2026): "--" for a figure whose minutes or miles are not
# known, and nothing derived from a payout the rig withheld its verdict on.
ok_('lite loads the shared card words', '/card-words.js' in _lite_page)
ok_('...and keeps no copy of the sentences they hold',
    'box may cut it off' not in _lite_page and 'pay at the box edge' not in _lite_page)
ok_('...nor prints the reading\'s net `perMile` any more',
    'r.perMile' not in _lite_page and 'net / mile' not in _lite_page)
_CW_CASES = {
    # a plain card: pay over the scanner's billed time, pay over the miles
    'plain': {'ready': True, 'state': 'go', 'pay': 14.0, 'minutes': 30, 'cardMinutes': 30,
              'billedMinutes': 30, 'grossPerHour': 28.0, 'miles': 7.0, 'perMile': 1.7},
    # no minutes on it at all: raw $/hr is not estimated from the miles
    'nominutes': {'ready': True, 'state': 'go', 'pay': 14.0, 'minutes': None,
                  'cardMinutes': None, 'billedMinutes': None, 'grossPerHour': 28.0,
                  'miles': 7.0},
    # DoorDash: a deadline and no route — $/mi is not estimated from the time
    'nomiles': {'ready': True, 'state': 'warn', 'pay': 12.0, 'minutes': None,
                'cardMinutes': 34, 'billedMinutes': 34, 'grossPerHour': 21.18,
                'miles': None, 'fromDeadline': True},
    # CEILING · miles unreadable
    'unreadable': {'ready': True, 'state': 'warn', 'pay': 8.0, 'minutes': 22,
                   'cardMinutes': 22, 'billedMinutes': 22, 'grossPerHour': 21.82,
                   'miles': 6.9, 'milesUncertain': True, 'uncosted': True},
    # withheld: the decimal-slipped $136 card, and every other doubt
    'doubt-pay': {'ready': True, 'state': 'doubt', 'doubt': 'pay', 'pay': 136.0,
                  'minutes': 10, 'cardMinutes': 10, 'billedMinutes': 10,
                  'grossPerHour': 816.0, 'miles': 3.1, 'perMile': 43.57},
    'doubt-rate': {'ready': True, 'state': 'doubt', 'doubt': 'rate', 'pay': 99.0,
                   'minutes': 6, 'grossPerHour': 990, 'miles': 1.1},
    'doubt-leg': {'ready': True, 'state': 'doubt', 'doubt': 'leg', 'pay': 18.4,
                  'minutes': 5, 'grossPerHour': 220.8, 'miles': 2.1},
    'doubt-speed': {'ready': True, 'state': 'doubt', 'doubt': 'speed', 'pay': 9.0,
                    'minutes': 3, 'grossPerHour': 180, 'miles': 9.0},
    'doubt-screen': {'ready': True, 'state': 'doubt', 'doubt': 'screen', 'pay': 142.6,
                     'minutes': 39, 'grossPerHour': 219, 'miles': 1.0},
    # ...and CHECK THE TIME, the one doubt $/mi survives (pay and miles each
    # passed their own test); the raw $/hr is over the refused minutes
    'doubt-time': {'ready': True, 'state': 'doubt', 'doubt': 'time', 'pay': 14.0,
                   'minutes': 400, 'grossPerHour': 2.1, 'miles': 7.0},
    # an unsure or clipped payout reaches the panel with no payout and no verdict
    'unsure': {'ready': False, 'state': 'empty', 'pay': None, 'minutes': None,
               'miles': 8.6, 'deliverBy': 975, 'places': ['Fable Grill']},
}
_cw = subprocess.run(
    ['node', '-e', 'const C = require(process.argv[1]); const cases = JSON.parse(process.argv[2]);'
     'const out = {}; for (const k in cases) out[k] = [C.rawPerHour(cases[k]), C.rawPerMile(cases[k])];'
     'out.labels = [C.RAW_HOUR_LABEL, C.PER_MILE_LABEL];'
     'out.phone = {'
     ' cut: C.phoneSaid({pay: null, miles: 8.6, deliverBy: 975, places: []}),'
     ' clipped: C.phoneSaid({clipped: true, places: []}),'
     ' notime: C.phoneSaid({pay: 4.21, places: []}),'
     ' pickup: C.phoneSaid({pay: null, places: ["Fable Grill"]}),'
     ' map: C.phoneSaid({pay: null, miles: 1.0, minutes: 39, places: []}),'
     ' zone: C.phoneSaid({pay: null, minutes: 1, places: []}),'
     ' nav: C.phoneSaid({pay: null, miles: 1.1, minutes: 3, deliverBy: 1, places: ["Fable Grove Park"],'
     '   screen: "uber.nav"}),'
     ' idle: C.phoneSaid({pay: 142.6, notAnOffer: true, places: []}),'
     ' blank: C.phoneSaid({places: []}), word: C.CHECK_THE_PHONE};'
     'const v = (o) => Object.assign({ready: true, state: "go", pay: 12.4, target: 25}, o);'
     'out.boost = [C.boostSaid(v({boost: 2.93})), C.boostSaid(v({boost: 2, app: "doordash"})),'
     ' C.boostSaid(v({boost: null})), C.boostSaid(v({boost: 12.4})), C.boostSaid(v({boost: 2.93, pay: null})),'
     ' C.boostSaid(v({boost: 2.93, state: "doubt", doubt: "pay"})),'
     ' C.boostSaid(v({boost: 2.93, state: "doubt", doubt: "time"})),'
     ' C.boostSaid({ready: false, state: "empty", pay: 12.4, boost: 2.93})];'
     'out.target = [C.targetSaid(v({})), C.targetSaid(v({state: "warn"})), C.targetSaid(v({state: "no"})),'
     ' C.targetSaid(v({target: 22.5})), C.targetSaid(v({state: "doubt", doubt: "rate"})),'
     ' C.targetSaid(v({target: null})), C.targetSaid({ready: false, state: "empty", target: 25})];'
     'console.log(JSON.stringify(out));',
     os.path.join(ROOT, 'card-words.js'), json.dumps(_CW_CASES)],
    capture_output=True, text=True, timeout=30)
try:
    _cwr = json.loads(_cw.stdout)
except ValueError:
    _cwr = {}
    eq('card-words.js ran under node', _cw.stderr.strip()[-300:], '')
if _cwr:
    eq('[words] a plain card: raw $/hr $28.0 and $/mi $2.00 (pay ÷ miles, not the net $1.70)',
       _cwr['plain'], [28.0, 2.0])
    eq('[words] no minutes: raw $/hr is "--", never worked out from the miles',
       _cwr['nominutes'][0], None)
    eq('[words] no miles (a deadline card): $/mi is "--", never worked out from the time',
       _cwr['nomiles'], [21.18, None])
    eq('[words] CEILING · miles unreadable: $/mi is "--"', _cwr['unreadable'], [21.82, None])
    for _k in ('doubt-pay', 'doubt-rate', 'doubt-leg', 'doubt-speed', 'doubt-screen'):
        eq('[words] withheld (%s): neither figure, from pay the rig would not price' % _k,
           _cwr[_k], [None, None])
    eq('[words] CHECK THE TIME: $/mi stands, as it always did on the full panel; '
       'raw $/hr, divided by the refused minutes, does not', _cwr['doubt-time'], [None, 2.0])
    eq('[words] an unsure payout (no payout, no verdict): neither', _cwr['unsure'], [None, None])
    eq('[words] the labels both panels print', _cwr['labels'], ['raw $/hr', '$/mi'])
    _ph = _cwr['phone']
    eq('[words] the card word', _ph['word'], 'CHECK THE PHONE')
    eq('[words] CHECK THE PHONE for a card whose pay the box cut, a pay with no time, a '
       'payout at the box edge and a pickup alone',
       [_ph['cut'], _ph['notime'], _ph['clipped'], _ph['pickup']],
       ['no pay read — box may cut it off', 'pay, no time — box may cut it off',
        'pay at the box edge — not trusted', 'no pay read — box may cut it off'])
    eq('[words] ...and not for the map\'s route chips, the zone prompt\'s wait, a taken '
       'order\'s navigation, the app\'s idle screen or nothing at all',
       [_ph['map'], _ph['zone'], _ph['nav'], _ph['idle'], _ph['blank']], [None] * 5)
    # The Boost+ or Peak Pay part of the pay (the parser's `boost`), said
    # under the pay on both panels: a label, part of the pay and never added to
    # it, and nothing on a withheld or missing verdict, with no payout, or
    # where the amount is not less than the payout.
    eq('[words] the boost: "incl. $2.93 Boost", DoorDash\'s "Peak Pay", and nothing with none, '
       'one not under the pay, no pay, a withheld verdict (CHECK THE TIME too) or no verdict',
       _cwr['boost'], ['incl. $2.93 Boost', 'incl. $2.00 Peak Pay'] + [None] * 6)
    # ...and the target the verdict word was judged against, on ACCEPT,
    # CLOSE CALL and PASS alike, never on a withheld verdict or none.
    eq('[words] the target beside the word: whole dollars as typed, cents where not, '
       'nothing on a withheld verdict, with no target or no verdict',
       _cwr['target'], ['target $25'] * 3 + ['target $22.50', None, None, None])

# --- the card, on every panel lite lists ------------------------------------------
#
# What a screenshot would show: the word, the rate and the four figures each
# inside their own box (nothing cut, nothing scrolled), the card above the
# status line, the status line on the glass, and the rate large enough to read
# from the seat — at the three panels lite/README.md lists and a phone, in
# both themes, with the widest figures a card prints.
NODE_PATHS = [p for p in (os.environ.get('NODE_PATH'), '/opt/node22/lib/node_modules') if p]
PANELS = [('800x480', 800, 480), ('1024x600', 1024, 600), ('480x320', 480, 320),
          ('390x844', 390, 844)]
# Each a message as the stream would carry it, the widest of its kind.
STATES = {
    'accept': {'ready': True, 'locked': True, 'whole': True, 'state': 'go', 'perHour': 108.6,
               'pay': 123.45, 'minutes': 104, 'miles': 38.6, 'perMile': -0.12, 'cost': 13.51,
               'costPerMile': 0.35, 'target': 25},
    'close': {'ready': True, 'locked': False, 'whole': True, 'state': 'warn', 'perHour': 23.9,
              'pay': 9.75, 'minutes': 21, 'cardMinutes': 21, 'fromDeadline': True, 'miles': 4.2,
              'perMile': 1.97, 'cost': 1.47, 'costPerMile': 0.35, 'target': 25, 'cropFrom': 'found'},
    'pass': {'ready': True, 'locked': True, 'whole': True, 'state': 'no', 'perHour': -4.5,
             'pay': 3.0, 'minutes': 40, 'miles': 12.0, 'perMile': -0.1, 'cost': 4.2,
             'costPerMile': 0.35, 'target': 25},
    'doubt': {'ready': True, 'locked': True, 'whole': True, 'state': 'doubt', 'doubt': 'rate',
              'perHour': 990, 'pay': 99.0, 'minutes': 6, 'miles': 1.1, 'perMile': 90,
              'target': 25, 'uncosted': True, 'boost': 2.93},
    'waiting': {'tooBright': True},
    # A card whose payout the box cut off: no verdict, and the card says
    # where to look (card-words.js), the reason under the word.
    'nopay': {'ready': False, 'locked': False, 'state': 'empty', 'pay': None, 'minutes': None,
              'miles': 8.6, 'deliverBy': 975, 'places': ['Fable Grill (12 Example Ct)',
                                                         'Quill St, Exampleton']},
    'lowpower': {'heatGuard': True, 'throttled': {'now': ['under-voltage']}, 'cpuC': 61},
    # The Boost+ amount after the target line (card-words.js boostSaid)...
    'boost': {'ready': True, 'locked': True, 'whole': True, 'state': 'go', 'perHour': 108.6,
              'pay': 123.45, 'minutes': 104, 'miles': 38.6, 'perMile': -0.12, 'cost': 13.51,
              'costPerMile': 0.35, 'target': 25, 'boost': 12.93},
    # ...and DoorDash's Peak Pay after the longest line it ever follows, the
    # ceiling sentence: where the two would take a second row the boost is
    # left off, never the card made taller.
    'peakpay': {'ready': True, 'locked': True, 'whole': True, 'state': 'warn', 'perHour': 21.18,
                'pay': 12.0, 'minutes': None, 'cardMinutes': 34, 'fromDeadline': True,
                'miles': 8.2, 'milesUncertain': True, 'uncosted': True, 'cost': 0,
                'costPerMile': 0.35, 'target': 25, 'boost': 2.0, 'app': 'doordash'},
}
WORDS = {'accept': 'ACCEPT', 'close': 'CLOSE CALL \u2026', 'pass': 'PASS',
         'doubt': 'CHECK PAY AND TIME', 'waiting': 'WAITING FOR AN OFFER',
         'lowpower': 'WAITING FOR AN OFFER', 'nopay': 'CHECK THE PHONE',
         'boost': 'ACCEPT', 'peakpay': 'CLOSE CALL'}

# --- the Strategy tab's time charts: lite's only time view (Trends round three) --
#
# On the full rig the offers page's Strategy tab gives its three-hour blocks
# and weekday chart way to "When to drive → Trends"; lite refuses /api/trends,
# so those two charts are its only view of time and must stay. The page learns
# which program runs from /api/lite (answered in both modes, held above), and
# changes nothing until it has a plain `lite: false`.
_jp = open(os.path.join(ROOT, 'journal.html'), encoding='utf-8').read()
ok_('the offers page asks /api/lite which program runs', "fetch('/api/lite'" in _jp)

# --- the route view's ◷ Shift, withheld on lite ---------------------------
#
# live.html?route made a ◷ Shift button on its bar unasked, and on a lite rig
# shift.html is shut: the button led to a 404 (the navigation round, Dec
# 2026). It asks /api/lite once first, on the phone that opened the view, and
# only a plain `lite: true` withholds it. (rpi/test_dashboard.py drives both
# answers in a browser.)
_lv = open(os.path.join(ROOT, 'live.html'), encoding='utf-8').read()
_rv = _lv[_lv.index('if (ROUTE_VIEW) {'):]
_rv = _rv[:_rv.index('\n  }\n') + 4]
# ...through askLite, the one ask the page keeps for /api/lite (the "…"
# sheet's ways off the panel ask it too).
_al = _lv[_lv.index('function askLite()'):]
_al = _al[:_al.index('\n  }\n')]
ok_('the route view asks /api/lite before it makes ◷ Shift',
    "askNow('/api/lite'" in _al and _lv.count("askNow('/api/lite'") == 1
    and "askLite()" in _rv and "'shift.html'" in _rv
    and 'ans.lite === true' in _rv
    and _rv.index('makeToShift()') > _rv.index("askLite()"))
ok_('...and makes it nowhere else in the page',
    _lv.count("toShift.href = 'shift.html'") == 1)
# ...and the panel's "…" sheet, whose ways off the panel include shift.html
# and map.html: off the sheet when /api/lite names them shut, by the list
# itself rather than a copy of it (rpi/test_dashboard.py drives it).
_mw = _lv[_lv.index('id="moreWays"'):]
_mw = _mw[:_mw.index('</nav>')]
ok_('the "…" sheet has its ways off the panel, the shut pages among them',
    all(('href="%s"' % h) in _mw for h in ('index.html#targets', 'shift.html', 'snaps.html',
                                         'map.html', 'journal.html#incar')))
_ws = _lv[_lv.index("// ...and the pages lite shuts off the sheet"):]
_ws = _ws[:_ws.index('}, function () {});')]
ok_('...and takes off the ones /api/lite says lite shuts, by its `shut` list',
    "askLite()" in _ws and 'ans.lite === true' in _ws and 'ans.shut' in _ws)
# lite's own card: its "settings" opens the keypad's Targets sheet, not the keys.
_lc = open(os.path.join(ROOT, 'lite', 'lite.html'), encoding='utf-8').read()
ok_('lite\'s "settings" link opens the Targets sheet at its address',
    '<a href="/index.html#targets">settings</a>' in _lc)
_seam = _jp[_jp.index("fetch('/api/lite'"):]
_seam = _seam[:_seam.index('.catch(')]
ok_('...hides the time charts only on a plain "lite: false", after keeping them for lite',
    'if (ans.lite) {' in _seam and _seam.index('if (ans.lite) {') < _seam.index("'blocksCard').hidden = true")
    and "typeof ans.lite !== 'boolean'" in _seam)
ok_('...and both charts and the line to Trends are where the page keeps them',
    all(('id="%s"' % i) in _jp for i in ('blocksCard', 'weekCard', 'toTrends', 'blocks', 'week')))

if subprocess.call(['node', '-e', 'require("playwright")'],
                   env=dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS)),
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0:
    print('no playwright — skipping the card\'s fit')
    shutil.rmtree(_work, ignore_errors=True)
    done()

# The kiosk's waiting page in a browser, from the checkout as a file, the way
# kiosk.sh opens it: it says it is waiting while nothing listens, and goes to
# the card by itself once the server comes up on that port — the whole of why
# it replaced opening the card's address onto an error page that never retries.
WAITING = r'''
const { chromium } = require('playwright');
const readline = require('readline');
const [page_url, port] = process.argv.slice(2);
(async () => {
  let browser;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try { browser = await chromium.launch(exe ? { executablePath: exe } : {}); break; }
    catch (e) { /* the next */ }
  }
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }
  const page = await browser.newPage();
  const errs = [];
  page.on('pageerror', (e) => errs.push(String(e)));
  await page.goto(page_url);
  await page.waitForTimeout(3500);
  console.log(JSON.stringify({ before: { url: page.url(), word: await page.textContent('#word'),
                                         since: await page.textContent('#since') } }));
  // Told by the test once the server is listening on the port.
  const rl = readline.createInterface({ input: process.stdin });
  await new Promise((r) => rl.once('line', r));
  rl.close();
  let landed = null;
  try {
    await page.waitForURL('http://127.0.0.1:' + port + '/**', { timeout: 15000 });
    await page.waitForLoadState('domcontentloaded');
    landed = page.url();
  } catch (e) { landed = 'still ' + page.url(); }
  console.log(JSON.stringify({ after: landed, errors: errs }));
  await browser.close();
})().catch((e) => { console.error(e && e.stack || e); process.exit(1); });
'''
_wport = free_port()
_wj = os.path.join(_work, 'waiting.jsonl')
open(_wj, 'w').close()
_wd = os.path.join(_work, 'waiting.js')
open(_wd, 'w').write(WAITING)
_wurl = 'file://' + os.path.join(ROOT, 'lite', 'waiting.html').replace(' ', '%20') \
    + '#http://127.0.0.1:%d/' % _wport
_wrun = subprocess.Popen(['node', _wd, _wurl, str(_wport)], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         env=dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                                  PW_EXES=json.dumps([os.environ.get('CHROMIUM', ''),
                                                      '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'])))
_wseen = {}
_wp = None
try:
    _wseen.update(as_json(_wrun.stdout.readline()) or {})
    if 'before' in _wseen:
        _wp, _wb = start({'SCANNER': '0', 'LITE': '1'}, _wj, port=_wport)
        _wrun.stdin.write('up\n')
        _wrun.stdin.close()
        _wseen.update(as_json(_wrun.stdout.readline()) or {})
    _wrun.wait(timeout=60)
except subprocess.TimeoutExpired:
    pass
finally:
    if _wp:
        stop(_wp)
    if _wrun.poll() is None:
        _wrun.kill()
if not _wseen:
    eq('the waiting page\'s browser check ran', (_wrun.stderr.read() or '')[-300:], '')
elif _wseen.get('skip'):
    print('[waiting] %s — skipping the waiting page in a browser' % _wseen['skip'])
else:
    _wb4 = _wseen.get('before') or {}
    eq('the waiting page, with nothing listening, stays and says so',
       [_wb4.get('url', '').startswith('file://'), _wb4.get('word')],
       [True, 'WAITING FOR THE SERVER'])
    ok_('...naming the address it waits on (%r)' % _wb4.get('since'),
        ('127.0.0.1:%d' % _wport) in (_wb4.get('since') or ''))
    eq('...and goes to the card by itself once the server is up, with no page errors',
       [_wseen.get('after'), _wseen.get('errors')],
       ['http://127.0.0.1:%d/lite/lite.html' % _wport, []])

DRIVER = r'''
const { chromium } = require('playwright');
const [base, panelsJson, statesJson, shots] = process.argv.slice(2);
const PANELS = JSON.parse(panelsJson), STATES = JSON.parse(statesJson);
const fs = require('fs');
(async () => {
  let browser;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try { browser = await chromium.launch(exe ? { executablePath: exe } : {}); break; }
    catch (e) { /* the next */ }
  }
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }
  const out = {};
  for (const [name, w, h] of PANELS) {
    for (const scheme of ['dark', 'light']) {
      const ctx = await browser.newContext({ viewport: { width: w, height: h },
                                             colorScheme: scheme });
      const page = await ctx.newPage();
      // A scanner that is running, whatever this test server says (it runs
      // none, and the card would rightly say "scanner is off").
      await page.route('**/api/status', (r) => r.fulfill({ contentType: 'application/json',
        body: JSON.stringify({ scanner: { enabled: true, running: true } }) }));
      for (const [state, msg] of Object.entries(STATES)) {
        // A fresh page per state, so the card before it cannot linger.
        await page.goto(base + '/lite/lite.html');
        await page.waitForFunction(() => window.__lite);
        await page.evaluate((m) => window.__lite.take(m), msg);
        const m = await page.evaluate(() => {
          const box = (s) => { const e = document.querySelector(s); const r = e.getBoundingClientRect();
            return { top: r.top, bottom: r.bottom, left: r.left, right: r.right,
                     sw: e.scrollWidth, cw: e.clientWidth, text: e.textContent, h: r.height,
                     font: parseFloat(getComputedStyle(e).fontSize),
                     bg: getComputedStyle(e).backgroundColor, color: getComputedStyle(e).color }; };
          const figs = Array.from(document.querySelectorAll('.figs b, .figs small')).map((e) => ({
            sw: e.scrollWidth, cw: e.clientWidth, text: e.textContent }));
          const mark = getComputedStyle(document.getElementById('word'), '::before').content;
          return { word: box('#word'), rate: box('#rate'), card: box('#card'), mark,
                   rawhr: box('#rawhr'), lRawhr: box('#lRawhr'), pmi: box('#pmi'), lPmi: box('#lPmi'),
                   footer: box('footer'), status: box('#status'), target: box('#target'), figs,
                   docW: document.documentElement.scrollWidth, docH: document.documentElement.scrollHeight,
                   bodyBg: getComputedStyle(document.body).backgroundColor,
                   vw: innerWidth, vh: innerHeight };
        });
        out[name + ' ' + scheme + ' ' + state] = m;
        if (shots) await page.screenshot({ path: shots + '/lite-' + name + '-' + scheme + '-' + state + '.png' });
      }
      await ctx.close();
    }
  }
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e && e.stack || e); process.exit(1); });
'''

_shots = os.environ.get('LITE_SHOTS', '')
if _shots:
    os.makedirs(_shots, exist_ok=True)
_pj = os.path.join(_work, 'page.jsonl')
open(_pj, 'w').close()
# No scanner and no stream messages of its own: the driver feeds the card.
_pp, _pb = start({'SCANNER': '0', 'LITE': '1'}, _pj)
try:
    _drv = os.path.join(_work, 'lite-fit.js')
    open(_drv, 'w').write(DRIVER)
    _run = subprocess.run(
        ['node', _drv, _pb, json.dumps(PANELS), json.dumps(STATES), _shots],
        env=dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                 PW_EXES=json.dumps([os.environ.get('CHROMIUM', ''),
                                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'])),
        capture_output=True, text=True, timeout=300)
finally:
    stop(_pp)
    shutil.rmtree(_work, ignore_errors=True)

_res = None
try:
    _res = json.loads(_run.stdout.strip().split('\n')[-1])
except (ValueError, IndexError):
    _res = None
if _res is None:
    eq('the card\'s fit driver ran', _run.stderr.strip()[-400:], '')
    done()
if _res.get('skip'):
    print('%s — skipping the card\'s fit' % _res['skip'])
    done()

for _key in sorted(_res):
    _m = _res[_key]
    _state = _key.split(' ')[-1]
    eq('%s: the word is %s' % (_key, WORDS[_state]), _m['word']['text'], WORDS[_state])
    ok_('%s: the page does not scroll (%dx%d in %dx%d)'
        % (_key, _m['docW'], _m['docH'], _m['vw'], _m['vh']),
        _m['docW'] <= _m['vw'] and _m['docH'] <= _m['vh'])
    for _part in ('word', 'rate', 'status', 'target'):
        ok_('%s: the %s is not cut (%d of %d px)' % (_key, _part, _m[_part]['sw'], _m[_part]['cw']),
            _m[_part]['sw'] <= _m[_part]['cw'] + 1)
    _cut = [f['text'] for f in _m['figs'] if f['sw'] > f['cw'] + 1]
    eq('%s: no figure or label is cut' % _key, _cut, [])
    ok_('%s: the card ends above the status line' % _key,
        _m['card']['bottom'] <= _m['footer']['top'] + 0.5)
    ok_('%s: the status line is on the glass' % _key, _m['footer']['bottom'] <= _m['vh'] + 0.5)
    # Readable from the seat: the rate at least 60px on the 3.5" panel and
    # more on the bigger ones, the word at least 30px — chosen, against the
    # full rig's own panel, whose rate is 64px at 480x320.
    _short = min(_m['vw'], _m['vh'])
    ok_('%s: the rate is large (%.0fpx)' % (_key, _m['rate']['font']),
        _m['rate']['font'] >= max(60, 0.22 * _short))
    ok_('%s: the word is large (%.0fpx)' % (_key, _m['word']['font']), _m['word']['font'] >= 30)

# The verdict's colour is the card's, and a fault is never one: the waiting card
# has no verdict fill in either theme.
for _panel in ('800x480',):
    for _scheme in ('dark', 'light'):
        _bgs = {s: _res['%s %s %s' % (_panel, _scheme, s)]['card']['bg'] for s in STATES}
        eq('%s %s: ACCEPT, CLOSE CALL, PASS and a doubt are four different cards'
           % (_panel, _scheme), len({_bgs['accept'], _bgs['close'], _bgs['pass'], _bgs['doubt']}), 4)
        ok_('%s %s: and the card with no verdict is none of them' % (_panel, _scheme),
            _bgs['waiting'] not in (_bgs['accept'], _bgs['close'], _bgs['pass']))
    ok_('%s: the light theme is light and the dark one dark' % _panel,
        _res['%s light accept' % _panel]['bodyBg'] != _res['%s dark accept' % _panel]['bodyBg'])
# What the status line says for the two states the owner named.
eq('LOW POWER is said on the status line',
   _res['800x480 dark lowpower']['status']['text'], 'LOW POWER — check the power lead')
eq('...and a payout read off a found card is "pay ?", as on live.html',
   [f['text'] for f in _res['800x480 dark close']['figs']][5], 'pay ?')
eq('...and a delivery\'s deadline minutes are "min left"',
   [f['text'] for f in _res['800x480 dark close']['figs']][7], 'min left')
ok_('...and a doubt shows no rate', _res['800x480 dark doubt']['rate']['text'] == '--')


# The card's raw $/hr and $/mi (card-words.js): first, large, plain, and "--"
# on a withheld verdict — lite printed about $43 a mile beside CHECK THE PAY
# (the panel audit's finding 8).
def _lum(css):
    m = re.match(r'rgba?\(([^)]+)\)', css or '')
    if not m:
        return None
    ch = []
    for v in [float(x) for x in m.group(1).split(',')[:3]]:
        v /= 255.0
        ch.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def _cr(fg, bg):
    a, b = _lum(fg), _lum(bg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


_want = {'accept': ('$71.2', '$3.20'), 'close': ('$27.9', '$2.32'), 'pass': ('$4.5', '$0.25'),
         'doubt': ('--', '--'), 'nopay': ('--', '--')}
for _key in sorted(_res):
    _m = _res[_key]
    _state = _key.split(' ')[-1]
    if _state not in _want:
        continue
    eq('%s: raw $/hr and $/mi' % _key, (_m['rawhr']['text'], _m['pmi']['text']), _want[_state])
    eq('%s: ...labelled as on live.html' % _key, (_m['lRawhr']['text'], _m['lPmi']['text']),
       ('raw $/hr', '$/mi'))
    _panel = _key.split(' ')[0]
    if _panel == '1024x600':
        ok_('%s: ...at 34px or more (%.0f, %.0f)' % (_key, _m['rawhr']['font'], _m['pmi']['font']),
            _m['rawhr']['font'] >= 34 and _m['pmi']['font'] >= 34)
        ok_('%s: ...their labels at 20px or more (%.1f)' % (_key, _m['lPmi']['font']),
            _m['lPmi']['font'] >= 20 and _m['lRawhr']['font'] >= 20)
    for _part in ('rawhr', 'pmi', 'lRawhr', 'lPmi'):
        _c = _cr(_m[_part]['color'], _m['card']['bg'])
        ok_('%s: %s reads on the card (%.2f:1)' % (_key, _part, _c), _c >= 4.5)
eq('a refused card wears the "?" as live.html\'s does',
   _res['800x480 dark doubt']['mark'], '"? "')
eq('...and a verdict its own mark, not that one', _res['800x480 dark accept']['mark'], '"\u2713\u00a0"')
# The boost on the line under the rate: said where the line keeps one row,
# and on the rig's two HDMI panels it does; left off where it would not
# (the ceiling sentence on the 3.5" panel, an upright phone); never on the
# refused card.
for _key in sorted(_res):
    _m, _state = _res[_key], _key.split(' ')[-1]
    _t = _m['target']
    # (An upright phone's line takes two rows with no boost at all: the
    # ceiling sentence and the refused card's, as before; the boost adds none.)
    if _state in ('boost', 'peakpay', 'doubt') and _m['vw'] > _m['vh']:
        ok_('%s: the line under the rate is one row (%.0fpx at %.1fpx)' % (_key, _t['h'], _t['font']),
            _t['h'] < 1.7 * _t['font'])
    if _state == 'doubt':
        ok_('%s: ...and says no boost on a refused card (%r)' % (_key, _t['text']), 'incl.' not in _t['text'])
    if _state == 'boost' and _key.split(' ')[0] in ('1024x600', '800x480'):
        ok_('%s: ...with the boost after it (%r)' % (_key, _t['text']),
            _t['text'].endswith(' · incl. $12.93 Boost'))
    if _state == 'peakpay':
        ok_('%s: ...the ceiling sentence whole, the Peak Pay after it or left off (%r)' % (_key, _t['text']),
            _t['text'] in ('target $25/hr · no distance — rate is a ceiling',
                           'target $25/hr · no distance — rate is a ceiling · incl. $2.00 Peak Pay'))
eq('a card with no payout to price says why under CHECK THE PHONE',
   _res['800x480 dark nopay']['target']['text'], 'no pay read — box may cut it off')

# The same, in a browser, against a server each way, over an invented three
# weeks of evenings (the weekday chart needs a fortnight).
STRATEGY = r"""
const { chromium } = require('playwright');
(async () => {
  const base = process.argv[2];
  let browser;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try { browser = await chromium.launch(exe ? { executablePath: exe } : {}); break; } catch (e) { /* next */ }
  }
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }
  const page = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  const errs = [];
  page.on('pageerror', (e) => errs.push(String(e)));
  await page.goto(base + '/journal.html#strategy', { waitUntil: 'domcontentloaded' });
  await page.click('#ranges button[data-days="30"]');
  // The month's bars awaited first (15 s at most), then the 2.5 s as before
  // for the rest of the view: the fixed wait alone was the whole fetch and
  // fold of 168 rows on a loaded machine, and only ever a guess at it.
  await page.waitForFunction(() => document.querySelectorAll('#blocks .block').length > 0,
                             null, { timeout: 15000 }).catch(() => {});
  await page.waitForTimeout(2500);
  const vis = (id) => page.evaluate((i) => { const e = document.getElementById(i); return !!e && e.getClientRects().length > 0; }, id);
  const out = { blocks: await vis('blocksHead'), week: await vis('weekHead'), link: await vis('toTrends'),
                trendsTab: await vis('trendsTab'), bars: await page.evaluate(() => document.querySelectorAll('#blocks .block').length),
                // The Offers tab's every-offer CSV is made by trends.js, which lite never loads.
                offersCsv: await page.evaluate(() => { const e = document.getElementById('offersCsvLine'); return !!e && !e.hidden; }),
                // The Money tab's earnings box, and the rides-against-deliveries
                // block inside it: lite refuses /api/earnings, so both stay shut.
                money: await page.evaluate(() => ['earnings', 'paidRange', 'ridesPaid'].map((i) => {
                  const e = document.getElementById(i); return e ? !e.hidden : null; })),
                // The links to the two pages lite shuts (SHUT_PAGES): the
                // bar's map check and Today's shift line; and Close the
                // shift's "upload first", which needs the earnings box.
                shut: await page.evaluate(() => {
                  const m = document.querySelector('.bottombar a[href="map.html"]');
                  const s = document.getElementById('toShift');
                  const u = document.getElementById('reviewUpload');
                  const b = document.querySelector('.bottombar a[href="shift.html"]');
                  return { map: m ? getComputedStyle(m).display !== 'none' : null,
                           shift: s ? !s.closest('[hidden]') : null,
                           shiftBar: b ? getComputedStyle(b).display !== 'none' : null,
                           upload: u ? !u.hidden : null };
                }),
                // Today's End of the night strip: its ③ is a link to
                // shift.html, and its ① to the earnings lite refuses, so on
                // lite the strip and its ③ both go; the full program shows
                // both, the newest evening having a card to ask about.
                night: await page.evaluate(() => {
                  const n = document.getElementById('endNight'), t = document.getElementById('endTotals');
                  return { strip: n ? !n.hidden : null, totals: t ? !t.hidden : null,
                           href: t && t.querySelector('a') ? t.querySelector('a').getAttribute('href') : null };
                }),
                // "change" beside Where to draw the line, to the keypad's
                // Targets sheet: lite keeps the keypad, so it keeps the link.
                change: await page.evaluate(() => {
                  const a = document.getElementById('adviceChange');
                  return a ? [a.getAttribute('href'), !a.closest('[hidden]'), a.getClientRects().length > 0] : null;
                }) };
  if (out.link) {
    await page.click('#toTrendsGo');
    // Until the view has changed (5 s at most), then the 400 ms it had.
    await page.waitForFunction(() => document.getElementById('app').getAttribute('data-view') !== 'strategy',
                               null, { timeout: 5000 }).catch(() => {});
    await page.waitForTimeout(400);
    out.opened = await page.evaluate(() => document.getElementById('app').getAttribute('data-view'));
    out.range = await page.evaluate(() => document.querySelector('#ranges button[aria-pressed="true"]').getAttribute('data-days'));
  }
  out.errors = errs;
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => { console.error(e && e.stack || e); process.exit(1); });
"""
_sw = tempfile.mkdtemp()
_sj = os.path.join(_sw, 'strategy.jsonl')
with open(_sj, 'w') as _fh:
    _now = int(time.time() * 1000)
    for _d in range(21):
        for _k in range(8):
            _at = _now - (_d + 1) * 86400000 + _k * 300000
            # One ACCEPT on the newest evening, so Close the shift has a card
            # to ask about there and the End of the night strip a reason to be.
            _yes = _d == 0 and _k == 7
            _fh.write(json.dumps({'v': 1, 'id': 'st%d-%d' % (_d, _k), 'seq': 1, 'at': _at, 'pay': 30 if _yes else 9 + _k,
                                  'minutes': 25, 'billedMinutes': 25, 'miles': 6, 'perHour': 72 if _yes else 18 + _k,
                                  'target': 25, 'band': 15, 'state': 'go' if _yes else 'no', 'whole': True,
                                  'app': 'uber'}) + '\n')
_sd = os.path.join(_sw, 'strategy.js')
open(_sd, 'w').write(STRATEGY)
_seen = {}
for _mode in ('1', '0'):
    _sp, _sb = start({'SCANNER': '0', 'LITE': _mode}, _sj)
    try:
        _r = subprocess.run(['node', _sd, _sb],
                            env=dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                                     PW_EXES=json.dumps([os.environ.get('CHROMIUM', ''),
                                                         '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'])),
                            capture_output=True, text=True, timeout=120)
        try:
            _seen[_mode] = json.loads(_r.stdout.strip().split('\n')[-1])
        except (ValueError, IndexError):
            _seen[_mode] = {'crashed': (_r.stderr or '')[-300:]}
    finally:
        stop(_sp)
shutil.rmtree(_sw, ignore_errors=True)
if _seen.get('1', {}).get('skip'):
    print('[strategy] %s — skipping the Strategy tab in a browser' % _seen['1']['skip'])
else:
    _l, _f = _seen.get('1', {}), _seen.get('0', {})
    eq('[lite] the Strategy tab keeps its three-hour blocks and weekday chart, with no line to a Trends it lacks',
       [_l.get('blocks'), _l.get('week'), _l.get('link'), _l.get('bars', 0) > 0, _l.get('errors')],
       [True, True, False, True, []])
    eq('[lite] ...and the Trends tab is gone from the page', _l.get('trendsTab'), False)
    eq('[lite] the offers page links to neither page lite shuts (map.html, shift.html) and never says to upload '
       'earnings it refuses; the full program keeps both links',
       [_l.get('shut'), (_f.get('shut') or {}).get('map'), (_f.get('shut') or {}).get('shift'),
        (_f.get('shut') or {}).get('shiftBar')],
       [{'map': False, 'shift': False, 'shiftBar': False, 'upload': False}, True, True, True])
    eq('[lite] the Money tab\'s earnings box stays shut, and with it what the app paid and rides against deliveries; '
       'the full program shows the box (empty: no earnings here)', [_l.get('money'), _f.get('money')],
       [[False, False, False], [True, False, False]])
    eq('[lite] ...and so is the Offers tab\'s every-offer CSV, made by trends.js, which lite never loads; the full '
       'program keeps it', [_l.get('offersCsv'), _f.get('offersCsv')], [False, True])
    eq('[lite] Today\'s End of the night strip is gone, and its ③ to the shift page lite shuts with it; the full '
       'program shows the strip with its ③ to shift.html',
       [_l.get('night'), _f.get('night')],
       [{'strip': False, 'totals': False, 'href': 'shift.html'}, {'strip': True, 'totals': True, 'href': 'shift.html'}])
    eq('[lite] "change" beside Where to draw the line goes to the keypad\'s Targets sheet, which lite keeps, and is '
       'shown on both', [_l.get('change'), _f.get('change')],
       [['index.html#targets', True, True], ['index.html#targets', True, True]])
    eq('[full] the Strategy tab shows "When to drive → Trends" in their place',
       [_f.get('blocks'), _f.get('week'), _f.get('link'), _f.get('trendsTab'), _f.get('errors')],
       [False, False, True, True, []])
    eq('[full] ...which opens the Trends tab on the same range', [_f.get('opened'), _f.get('range')], ['trends', '30'])

done()
