"""The live camera view, over the wire.

    python3 rpi/test_liveview.py

This is the picture a driver watches to decide whether to press Accept, and it
is now a connection the server holds open rather than a file it hands over. That
is a better picture — measured end to end through the real page, 13.7 distinct
frames a second before and 28.4 after — and it is also the first thing in this
project that keeps a socket alive indefinitely.

So what is checked here is mostly the failure side of that: that a viewer who
walks away releases their slot, that twenty of them walking away does not
gradually strangle the rig, and that a browser which will not render a stream
still gets a picture. The frame rate is a nice-to-have; a live view that stops
working after a day of tabs being opened and closed is a rig that cannot be
aimed.

The server is the real server.js, started as a subprocess.
"""

import html.parser
import os
import re
import shutil
import socket
import json
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


if shutil.which('node') is None:
    print('no node on this machine — skipping the live-view checks')
    sys.exit(0)

work = tempfile.mkdtemp()
# Files planted inside the repo to prove they are not served. Removed in the
# `finally` below whatever happens — leaving a stray journal in a checkout is
# precisely the mistake this block is about.
leaked = []
frame = os.path.join(work, 'live.jpg')
journal = os.path.join(work, 'journal.jsonl')
open(journal, 'w').close()

# A one-pixel JPEG is a real JPEG, and this test is about the plumbing rather
# than the picture.
JPEG = bytes(bytearray([
    0xFF, 0xD8, 0xFF, 0xDB, 0x00, 0x43, 0x00] + [0x08] * 64 + [
    0xFF, 0xC0, 0x00, 0x0B, 0x08, 0x00, 0x01, 0x00, 0x01, 0x01, 0x01, 0x11, 0x00,
    0xFF, 0xC4, 0x00, 0x14, 0x00, 0x01] + [0x00] * 15 + [0x00,
    0xFF, 0xDA, 0x00, 0x08, 0x01, 0x01, 0x00, 0x00, 0x3F, 0x00, 0xD2, 0xCF, 0x20,
    0xFF, 0xD9]))


def write_frame(n=0):
    """A different frame each time, so a new part is genuinely new."""
    with open(frame + '.part', 'wb') as fh:
        fh.write(JPEG + bytes(bytearray([n & 0xFF])))
    os.replace(frame + '.part', frame)


write_frame(1)
port = free_port()
env = dict(os.environ, SCANNER='0', PORT=str(port), JOURNAL=journal, FRAME=frame)
proc = subprocess.Popen(['node', os.path.join(ROOT, 'server.js')], env=env,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = 'http://127.0.0.1:%d' % port
for _ in range(120):
    try:
        urllib.request.urlopen(base + '/api/status', timeout=1).read()
        break
    except Exception:
        time.sleep(0.1)
else:
    raise RuntimeError('the server never came up')


def open_stream():
    s = socket.create_connection(('127.0.0.1', port), timeout=5)
    s.sendall(b'GET /api/frame.mjpeg HTTP/1.1\r\nHost: x\r\n\r\n')
    return s


def first_line(sock, wait=0.5):
    time.sleep(wait)
    try:
        return sock.recv(65536).split(b'\r\n')[0].decode('latin1')
    except Exception:
        return ''


try:
    # --- it is a stream, and it says so -----------------------------------
    s = open_stream()
    time.sleep(0.5)
    blob = s.recv(65536)
    head = blob.split(b'\r\n\r\n')[0].decode('latin1')
    eq('the stream opens', head.split('\r\n')[0], 'HTTP/1.1 200 OK')
    ok_('...as a replacing multipart', 'multipart/x-mixed-replace' in head)
    ok_('...with a boundary the parts use', 'boundary=' in head)
    ok_('...and sends a part straight away', b'--uberscanframe' in blob)
    ok_('...carrying a jpeg', b'Content-Type: image/jpeg' in blob)
    s.close()

    # --- new frames, not the same one repeated ----------------------------
    # The whole point of streaming is that an unchanged picture costs nothing.
    s = open_stream()
    time.sleep(0.3)
    s.recv(65536)
    for i in range(2, 8):
        write_frame(i)
        time.sleep(0.08)
    time.sleep(0.2)
    # Read until three parts have come or three seconds have passed, not the
    # one recv 0.2 s after the last write: that was whatever the server had
    # sent by then, and a loaded machine's 12 ms poll can be behind. Waiting
    # cannot add parts that are not new: one is sent only when the frame's
    # mtime changes (server.js, the /api/frame.mjpeg route).
    more = b''
    _end = time.time() + 3.0
    while more.count(b'--uberscanframe') < 3 and time.time() < _end:
        s.settimeout(max(0.05, _end - time.time()))
        try:
            _chunk = s.recv(200000)
        except socket.timeout:
            break
        if not _chunk:
            break
        more += _chunk
    ok_('a new frame on disk becomes a new part', more.count(b'--uberscanframe') >= 3)
    s.close()

    # --- a viewer who walks away gives their slot back --------------------
    # Three rounds, because a leak shows up as the cap never re-arming: the
    # first round would pass and the second would find every slot still taken.
    for round_number in range(3):
        held = [open_stream() for _ in range(6)]
        time.sleep(0.4)
        # /api/status counts them (`viewers`): a second panel on the car's one
        # display is visible there (the kiosk and the usual Chromium, 10 Dec
        # 2026, two streams and every read slower).
        eq('round %d: /api/status counts the six streams' % (round_number + 1),
           json.loads(urllib.request.urlopen(base + '/api/status', timeout=3).read())
           .get('viewers'), 6)
        spare = open_stream()
        eq('round %d: past the cap is refused, not starved' % (round_number + 1),
           first_line(spare, 0.3), 'HTTP/1.1 503 Service Unavailable')
        spare.close()
        for h in held:
            h.close()                      # every one dropped mid-stream
        time.sleep(0.6)

    after = open_stream()
    eq('...and after eighteen dropped streams a new one still opens',
       first_line(after, 0.4), 'HTTP/1.1 200 OK')
    after.close()
    time.sleep(0.4)
    eq('...and with every stream closed, /api/status counts none',
       json.loads(urllib.request.urlopen(base + '/api/status', timeout=3).read()).get('viewers'), 0)

    # --- the server is still a server -------------------------------------
    eq('nothing else was harmed',
       urllib.request.urlopen(base + '/api/status', timeout=3).status, 200)
    eq('...including the page itself',
       urllib.request.urlopen(base + '/live.html', timeout=3).status, 200)

    # --- only the site is served ------------------------------------------
    # The path rule used to be a denylist, and a denylist has to be remembered
    # every time something new appears beside server.js. It was not: `rpi/` and
    # `ssl/` were refused by name, so the journal in `rpi/` was safe and a copy
    # of that same journal anywhere else was not. A `journal-backup.jsonl` in
    # the root and a `backup/journal.jsonl` were both served in full — pickup
    # addresses included — to anyone on the car's wifi. Those are exactly the
    # files a person makes when being careful with their data.
    for spot in ('journal-backup.jsonl', os.path.join('backup', 'journal.jsonl'),
                 os.path.join('logs', 'uberscan.log')):
        full = os.path.join(ROOT, spot)
        if os.path.dirname(spot):
            os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w') as fh:
            fh.write('{"pay": 16.05, "places": ["Ada Fell Rd, Wennamocket"]}\n')
        leaked.append(full)

    for spot in ('/journal-backup.jsonl', '/backup/journal.jsonl',
                 '/logs/uberscan.log', '/tools/test.sh'):
        try:
            urllib.request.urlopen(base + spot, timeout=3)
            eq('a journal outside rpi/ is not served: %s' % spot, 'served', 'refused')
        except urllib.error.HTTPError as e:
            ok_('a journal outside rpi/ is not served: %s' % spot, e.code in (403, 404))

    # ...and the site itself is untouched. An allowlist that also refuses the
    # pages is not a fix, and every one of these is a file the app cannot start
    # without.
    for spot in ('/', '/index.html', '/live.html', '/journal.html', '/styles.css',
                 '/offer-parser.js', '/advice.js', '/sw.js',
                 '/manifest.webmanifest', '/icons/icon-192.png',
                 '/vendor/tesseract.min.js', '/vendor/lang/eng.traineddata.gz'):
        try:
            eq('the site still serves %s' % spot,
               urllib.request.urlopen(base + spot, timeout=3).status, 200)
        except urllib.error.HTTPError as e:
            eq('the site still serves %s' % spot, e.code, 200)

    # --- the dashboard layout is wired to the elements it names ------------
    # The rig's own panel is wide and short, so live.html turns #app into a
    # two-column grid — the verdict beside the camera view — and hands each
    # child a `grid-column`. #viewWrap was not a child. It sat one level deeper
    # inside .live, which is a flex column, so its `grid-column: 2` applied to
    # nothing: the camera view stacked underneath the verdict in the left-hand
    # column, the right-hand column stayed empty, and the page grew past the
    # glass. Measured on an 800x480 panel: columns of 431px and 345px, the
    # verdict rendered at 431px instead of 784px, 43% of the screen black, and
    # the page 768px tall so the bar of controls fell off the bottom.
    #
    # It survived because it is invisible without a camera: with no frame the
    # `:has(.gone)` rule collapses the grid to one column and the page looks
    # right, which is exactly the state a development machine is in.
    #
    # Checked structurally rather than by rendering, because that is the actual
    # rule — a grid places its own children and nobody else's — and because it
    # holds for whatever gets added next.
    class Nesting(html.parser.HTMLParser):
        """The id of each element's DIRECT parent, or None when it has none.

        Direct, deliberately. A grid places its own children and nobody else's,
        so "somewhere inside #app" is exactly the wrong question — the element
        that broke this was inside #app the whole time, one level too deep.
        """

        VOID = ('img', 'br', 'hr', 'input', 'meta', 'link', 'source', 'area',
                'base', 'col', 'embed', 'param', 'track', 'wbr')

        def __init__(self):
            html.parser.HTMLParser.__init__(self)
            self.stack = []          # one entry per open element: its id or None
            self.parent = {}

        def handle_starttag(self, tag, attrs):
            got = dict(attrs).get('id')
            if got:
                self.parent[got] = self.stack[-1] if self.stack else None
            if tag not in self.VOID:
                self.stack.append(got)

        def handle_startendtag(self, tag, attrs):
            self.handle_starttag(tag, attrs)

        def handle_endtag(self, tag):
            if tag not in self.VOID and self.stack:
                self.stack.pop()

    page = open(os.path.join(ROOT, 'live.html')).read()
    tree = Nesting()
    tree.feed(page)

    # Every id the across-the-screen layout gives a grid-column to, and where
    # that id actually lives in the markup. A grid places its own children and
    # nobody else's, so a `grid-column` on something nested one level deeper
    # applies to nothing at all — which is how this layout came to have never
    # once worked, invisibly, on a page that looked right without a camera.
    #
    # The condition used to carry `and (max-height: 620px)`; it is bare
    # landscape now, because the height term was excluding every panel larger
    # than the two it was written for. rpi/test_layout.py holds every file to
    # the same condition, so this only has to find the block.
    block = re.search(r'@media \(orientation: landscape\)\s*\{(.*?)\n  \}',
                      page, re.S)
    ok_('the across-the-screen block is still there', block is not None)

    # The id a rule PLACES is its selector's subject: the last compound, never
    # an id named inside :has() or :not(), earlier in the chain, or in a
    # comment above the rule. Taking the first `#id` in front of the brace read
    # Map view's between-offers rule, `body.between #app:has(#liveMap:not(
    # [hidden])) #viewWrap { grid-column: 1; }`, as placing #app — which has no
    # parent in the markup — and this suite went red on a rule that places
    # #viewWrap, a child of #app, exactly as it should.
    def placed_ids(css):
        css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
        ids = set()
        for sel, body in re.findall(r'([^{}]*)\{([^{}]*)\}', css):
            if not re.search(r'(?:^|[;\s])grid-column\s*:', body):
                continue
            bare = None
            while bare != sel:
                bare, sel = sel, re.sub(r'\([^()]*\)', '', sel)
            for one in sel.split(','):
                subject = re.split(r'[\s>+~]+', one.strip())[-1]
                ids.update(re.findall(r'#([A-Za-z][\w-]*)', subject))
        return ids

    placed = placed_ids(block.group(1) if block else '')
    ok_('...and it places things by id', placed)
    for name in sorted(placed):
        eq('%s is a child of the grid that places it' % name,
           tree.parent.get(name), 'app')

    # --- which picture the browser is asking for --------------------------
    #
    # Two views now: the wide shot with the corners drawn on, for aiming the
    # camera, and the phone's own screen flattened, for reading the phone
    # through the rig's display. The scanner learns which from the same file
    # that tells it somebody is watching, so the two expire together — a mode
    # set by a call of its own would outlive the tab that set it, and the
    # scanner would go on buying a sensor frame ten times a second for nobody.
    #
    # This is the seam between two processes that are sometimes parent and
    # child and sometimes strangers, so it is checked as bytes on disk.
    # Asked of the shipped rule rather than written out again here: the three
    # handoff files moved to /dev/shm, and a test carrying its own copy of a
    # path goes on passing against a server writing somewhere else — which is
    # the one failure it exists to catch. rpi/test_handoff.py holds the Python
    # and JavaScript versions of that rule to the same answer.
    sys.path.insert(0, os.path.join(ROOT, 'rpi'))
    import handoff as HO
    watch = HO.path(HO.VIEWING)

    def settled(want=None):
        """What the file says once the write behind the request has landed.

        `want` because these run back to back and the file already holds the
        previous answer: without it a read can win the race and report the
        request before this one. Waiting for a value that never comes still
        returns whatever is there, so a genuine failure reads as one.
        """
        got = ''
        for _ in range(60):
            try:
                with open(watch) as fh:
                    got = fh.read().strip()
            except OSError:
                got = ''
            if got and (want is None or got == want):
                return got
            time.sleep(0.05)
        return got or '<never written>'

    def asked_for(query):
        # A change of view has to go through at once rather than waiting out
        # the once-a-second throttle, so each of these is a real switch.
        urllib.request.urlopen(base + '/api/frame.jpg' + query, timeout=3).read()
        return settled(query.split('view=')[-1].split('&')[0] if 'view=' in query else None)

    eq('asking for the phone view says so', asked_for('?view=screen'), 'screen')
    eq('...and asking for the scene says that', asked_for('?view=scene'), 'scene')
    eq('a browser that says nothing gets the view that has always been there',
       asked_for('?t=123'), 'scene')
    eq('...and so does one that asks for something invented',
       asked_for('?view=holographic'), 'scene')
    # Node hands back an array for a repeated key, and an array is not a word.
    eq('...or asks twice', asked_for('?view=screen&view=scene'), 'scene')

    # The page uses the stream and keeps the still as a fallback, so the view
    # has to travel on both. It is the stream that matters most: one request
    # that never ends, so the only chance to say which picture is when it opens.
    stream = socket.create_connection(('127.0.0.1', port), timeout=5)
    stream.sendall(b'GET /api/frame.mjpeg?view=screen HTTP/1.1\r\nHost: x\r\n\r\n')
    eq('the stream carries it too', settled('screen'), 'screen')
    stream.close()

    # Never a torn read.
    #
    # This file is written by one process and read by another on its own clock,
    # up to thirty times a second, and an empty read means "the scene" — so a
    # truncate-then-write hands the driver the wrong picture for as long as the
    # reader's cache holds it. Sampling for the gap is not a test: the window
    # is microseconds and a loop that misses it passes, which is how a check
    # that proves nothing ends up in a suite. Checked at the mechanism instead.
    # A rename gives the path the staging file's inode, so consecutive writes
    # land on different ones; writing in place keeps the inode it had.
    inodes = []
    for i in range(6):
        urllib.request.urlopen(
            base + '/api/frame.jpg?view=' + ('screen' if i % 2 else 'scene'),
            timeout=3).read()
        settled('screen' if i % 2 else 'scene')
        inodes.append(os.stat(watch).st_ino)
    ok_('the view is swapped in by rename rather than written in place',
        len(set(inodes)) > 1)
    # ...and the staging file is not left lying in the repository.
    ok_('no half-written file is left behind', not os.path.exists(watch + '.part'))
    eq('...and the last word asked for is the one standing', settled(), 'screen')

    # --- the fallback still works -----------------------------------------
    # A browser that will not render a multipart image falls back to fetching
    # stills, so that path may not rot.
    r = urllib.request.urlopen(base + '/api/frame.jpg', timeout=3)
    eq('a single frame is still fetchable', r.status, 200)
    eq('...as a jpeg', r.headers.get('Content-Type'), 'image/jpeg')
    ok_('...with something in it', len(r.read()) > 0)

    # --- no frame yet -----------------------------------------------------
    # Before the scanner has written anything the still 404s, which is what
    # tells the page to say so rather than showing a broken image.
    os.remove(frame)
    try:
        urllib.request.urlopen(base + '/api/frame.jpg', timeout=3)
        eq('a missing frame is a 404', 'served', '404')
    except urllib.error.HTTPError as e:
        eq('a missing frame is a 404', e.code, 404)
    # ...and the stream waits for one rather than failing or spinning.
    s = open_stream()
    eq('...while the stream simply waits', first_line(s, 0.5), 'HTTP/1.1 200 OK')
    write_frame(9)
    time.sleep(0.4)
    got = b''
    try:
        got = s.recv(65536)
    except Exception:
        pass
    ok_('...and delivers the first frame when it appears', b'--uberscanframe' in got)
    s.close()

    # --- what the shift adds up to, for the driving screen's status row ------
    #
    # The offers page works this out from rows it already holds. The driving
    # screen holds none, so the arithmetic happens on the server — and the whole
    # point of putting it there is that there is then exactly one rule for which
    # offers count. These checks are about that rule surviving the trip.
    now = int(time.time() * 1000)
    rows = []
    # One card read three times is ONE offer. Counting journal rows would make a
    # single card look like a busy afternoon — a real recording has a median of
    # four readings per card and a maximum of fourteen.
    for i in range(3):
        rows.append({'v': 1, 'id': 'o1', 'at': now - 3600000 + i, 'seq': i + 1,
                     'pay': 16.05, 'minutes': 23.0, 'perHour': 30.0, 'whole': True})
    rows.append({'v': 1, 'id': 'o2', 'at': now - 1800000, 'seq': 4, 'pay': 8.0,
                 'minutes': 22.0, 'perHour': 20.0, 'whole': True})
    # Two that must be set aside rather than dropped: a partial read always
    # flatters the offer, and a suspect one is not evidence about anything.
    rows.append({'v': 1, 'id': 'o3', 'at': now - 900000, 'seq': 5, 'pay': 12.0,
                 'minutes': 30.0, 'perHour': 10.0, 'whole': False})
    rows.append({'v': 1, 'id': 'o4', 'at': now - 600000, 'seq': 6, 'pay': 9.0,
                 'minutes': 20.0, 'perHour': 40.0, 'whole': True, 'suspect': True})
    # Recorded before the Pi's clock was set. Stamped 1970 on disk forever, so
    # it cannot fall inside any day window.
    rows.append({'v': 1, 'id': 'o5', 'at': 1000, 'seq': 7, 'pay': 5.0,
                 'minutes': 10.0, 'perHour': 25.0, 'whole': True})
    rows.append({'kind': 'mark', 'id': 'o2', 'at': now - 1700000, 'accepted': True})
    # Marked as taken, but its reading was partial. The offers page counts the
    # accepted flag only on rows that already count, so this one must not
    # appear in the taken figure either.
    rows.append({'kind': 'mark', 'id': 'o3', 'at': now - 800000, 'accepted': True})
    # The test card the driver presents each morning to check the rig, hidden.
    # It is not an offer they were made, so it is not an offer at all — and
    # /api/journal drops it before the offers page ever sees it. Counted here it
    # would land in BOTH figures: once as an offer, then again as one the
    # scanner set aside, blaming the reader for the driver's own exclusion.
    rows.append({'v': 1, 'id': 'o9', 'at': now - 400000, 'seq': 9, 'pay': 99.0,
                 'minutes': 5.0, 'perHour': 1188.0, 'whole': True})
    rows.append({'kind': 'mark', 'id': 'o9', 'at': now - 390000, 'hidden': True})
    with open(journal, 'w') as fh:
        fh.write('\n'.join(json.dumps(r) for r in rows) + '\n')

    since = now - 6 * 3600000

    def today(qs):
        return json.loads(urllib.request.urlopen(base + '/api/today?' + qs,
                                                 timeout=3).read().decode())

    day = today('since=%d' % since)
    eq('one card read many times is one offer', day.get('offers'), 4)
    eq('...of which the ones with a rate worth drawing are counted',
       day.get('counted'), 2)
    eq('...and the rest are named rather than dropped', day.get('setAside'), 2)
    # The hidden row is in neither figure. The offers page never sees it, so a
    # count that included it would put a bigger number on the driving screen
    # than the offers page shows for the same day — and its $1188/hr would have
    # been the loudest thing on either screen if it had reached a median.
    ok_('a row the driver hid is not an offer they were made',
        day.get('offers') == 4 and day.get('setAside') == 2)
    # 20 and 30 straddle the middle of a two-sample set, so the median is 25 by
    # the same interpolation journal.html uses. A different rounding here would
    # put two different medians for one day on two screens.
    eq('...with the median of the counted rates', day.get('median'), 25)
    # The one that matters most: o3 was marked taken and is set aside, so it is
    # not in this number. Counting `accepted` over the raw window instead of
    # over the counted rows would say 2 here and the offers page would say 1.
    eq('taken is counted first and accepted second', day.get('took'), 1)
    # ...and what it was worth, off the same row: o2 paid $8.00 and recorded
    # no running cost. o3 was ticked too and is set aside, so its $12.00 must
    # not be in here any more than it is in `took` — a driver reading "took 1
    # for $20" would be reading two rows described as one.
    eq('...and what the taken one was worth', day.get('earned'), 8.0)
    eq('...with no cost claimed when none was recorded', day.get('earnedCost'), 0)
    eq('...and an offer stamped before the clock was set is said to be missing,'
       ' not quietly lost', day.get('beforeClock'), 1)

    # The same 1970 row, through the offers page's own endpoint. It fell
    # outside Today, 7 days and 30 days without a word, and on All — where the
    # window floor is zero — it came back as a phantom day headed 1 Jan 1970.
    # Out of every window now, and counted, whichever range is asked for.
    def offers(qs):
        return json.loads(urllib.request.urlopen(base + '/api/journal?' + qs,
                                                 timeout=3).read().decode())
    every = offers('days=0')
    ok_('on "All" the clock-less row is not a phantom 1970 day',
        all(o.get('at', 0) >= 1735689600000 for o in every.get('offers', [])))
    eq('...and is counted rather than lost', every.get('beforeClock'), 1)
    eq('...the same count on a 7-day window, because it has no date',
       offers('days=7').get('beforeClock'), 1)
    ok_('...on a journal that could be read', day.get('unreadable') is None)
    ok_('...by a machine that knows what day it is', day.get('clockSet'))

    # A window this endpoint cannot believe is an error rather than a silent
    # all-time figure. /api/journal can afford a zero fallback because `days`
    # defaults to 30; alone, zero means the whole journal — which the caller
    # would then put on a panel under the word "today".
    # `refused`, not `bad` — the module-level failure counter is called that,
    # and a loop variable at module scope rebinds it to a string. The tally at
    # the bottom then dies on a %d, which is how this was caught.
    for refused, what in (('', 'no window at all'),
                          ('since=0', 'a window starting at the epoch'),
                          ('since=abc', 'a window that is not a number'),
                          ('since=99999999999999', 'a window past the year 2100')):
        try:
            urllib.request.urlopen(base + '/api/today?' + refused, timeout=3)
            eq('%s is refused' % what, 'answered', '400')
        except urllib.error.HTTPError as e:
            eq('%s is refused' % what, e.code, 400)

    # The same answer twice is not a second read of the journal — but it must
    # still be the right answer, and it must change the moment the journal does.
    again = today('since=%d' % since)
    eq('asking twice gives the same answer', again, day)
    with open(journal, 'a') as fh:
        fh.write(json.dumps({'v': 1, 'id': 'o6', 'at': now - 300000, 'seq': 8,
                             'pay': 20.0, 'minutes': 40.0, 'perHour': 30.0,
                             'whole': True}) + '\n')
    after = today('since=%d' % since)
    eq('...and a new offer is seen, not served from the last answer',
       after.get('offers'), 5)
    eq('...and moves the median with it', after.get('median'), 30)

    # A window that starts after everything in the file is a real, empty day —
    # and an empty day is not the same claim as a journal that could not be read.
    empty = today('since=%d' % (now + 60000))
    eq('a day with nothing in it yet counts nothing', empty.get('offers'), 0)
    eq('...and has no median to report', empty.get('median'), None)
    ok_('...and does not call that a broken journal',
        empty.get('unreadable') is None)

    # --- an empty journal that just rolled is not a quiet day ---------------
    #
    # journal.py rolls past 64MB with os.replace and nothing ever removes the
    # sibling, so "a .1 exists" is true forever after the first roll. Tested
    # that way the panel would announce a roll every quiet morning for years,
    # which is a worse claim than the one it is here to prevent. What makes it
    # this shift's business is the roll having happened inside this window.
    with open(journal, 'w') as fh:
        fh.write('')
    rolled_path = journal + '.1'
    with open(rolled_path, 'w') as fh:
        fh.write(json.dumps({'v': 1, 'id': 'old', 'at': now - 200000000,
                             'pay': 5.0, 'minutes': 10.0, 'perHour': 30.0}) + '\n')

    two_days_ago = time.time() - 2 * 86400
    os.utime(rolled_path, (two_days_ago, two_days_ago))
    stale_roll = today('since=%d' % since)
    eq('an empty day on a rig that rolled long ago counts nothing',
       stale_roll.get('offers'), 0)
    ok_('...and does not blame a roll from another week for it',
        stale_roll.get('rolled') is False)

    an_hour_ago = time.time() - 3600
    os.utime(rolled_path, (an_hour_ago, an_hour_ago))
    fresh_roll = today('since=%d' % since)
    ok_('...while a roll inside this window is said out loud',
        fresh_roll.get('rolled') is True)
    os.remove(rolled_path)
finally:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
    for stray in leaked:
        try:
            os.remove(stray)
        except OSError:
            pass
    for spare in ('backup', 'logs'):
        try:
            os.rmdir(os.path.join(ROOT, spare))
        except OSError:
            pass
    shutil.rmtree(work, ignore_errors=True)

# --- how old the last verdict is, said in a number of milliseconds ---------
#
# The page seeds itself from /api/status and is sent the last reading again on
# every socket that connects. It used to start its staleness clocks at zero for
# both, so a rig that stopped an hour ago had its ACCEPT painted at full
# confidence on every page load and re-freshened on every reconnect.
#
# Ages rather than timestamps, because a Pi has no real-time clock: it boots in
# 1970 and jumps when the network arrives, so handing a browser one machine's
# absolute time to subtract from another's is the arithmetic that turned "12
# seconds old" into "fifty-six years old". A duration has no origin to disagree
# about. This checks the server's half of that.
if shutil.which('python3'):
    work2 = tempfile.mkdtemp()
    # A scanner that says one thing and then goes quiet, which is exactly the
    # rig this is about.
    fake = os.path.join(work2, 'onceonly.py')
    with open(fake, 'w') as fh:
        fh.write('import json, sys, time\n'
                 'print(json.dumps({"ready": True, "state": "go", "perHour": 25.0,\n'
                 '                  "grossPerHour": 25.0, "pay": 10.0,\n'
                 '                  "minutes": 24.0, "miles": None}), flush=True)\n'
                 'print(json.dumps({"offer": {"id": "o-1", "pay": 12.45,\n'
                 '                  "minutes": 28.0, "perHour": 20.51}}), flush=True)\n'
                 'time.sleep(600)\n')
    port2 = free_port()
    quiet = subprocess.Popen(
        ['node', os.path.join(ROOT, 'server.js')],
        env=dict(os.environ, PORT=str(port2), HTTPS_PORT='0',
                 JOURNAL=os.path.join(work2, 'j.jsonl'),
                 SCANNER='1', SCANNER_CMD='python3', SCANNER_ARGS=fake),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base2 = 'http://127.0.0.1:%d' % port2
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(base2 + '/api/status', timeout=1).read()
                break
            except Exception:
                time.sleep(0.1)
        # The reading has to have landed before its age means anything.
        for _ in range(60):
            body = json.loads(urllib.request.urlopen(
                base2 + '/api/status', timeout=3).read().decode('utf-8'))
            if body.get('last'):
                break
            time.sleep(0.1)

        ok_('the server keeps the last reading', bool(body.get('last')))
        ok_('...and says how old it is', isinstance(body.get('lastAgeMs'), int))
        ok_('...and how long since the scanner said anything',
            isinstance(body.get('heardAgeMs'), int))
        first = body.get('lastAgeMs')
        time.sleep(1.2)
        later = json.loads(urllib.request.urlopen(
            base2 + '/api/status', timeout=3).read().decode('utf-8'))
        ok_('the age grows as the reading gets older',
            later.get('lastAgeMs', 0) >= (first or 0) + 900)
        ok_('...and is a duration, not a timestamp',
            later.get('lastAgeMs', 0) < 60 * 60 * 1000)

        # ...and the same reading, replayed to a socket that has just connected.
        stream = urllib.request.urlopen(base2 + '/api/events', timeout=5)
        line = b''
        for _ in range(40):
            line = stream.readline()
            if line.startswith(b'data: '):
                break
        replayed = json.loads(line[len(b'data: '):].decode('utf-8'))
        stream.close()
        eq('a replayed reading says it is a replay', replayed.get('replay'), True)
        ok_('...and carries its own age', isinstance(replayed.get('ageMs'), int))
        ok_('...which is not zero, an hour after the fact',
            replayed.get('ageMs', -1) >= 1000)
        eq('...and is otherwise the reading itself', replayed.get('perHour'), 25.0)

        # --- and which offer is on the record, for the mark button ---------
        #
        # The driving screen offers to mark the last offer as taken, and the
        # normal case is a tab looked at *after* the card has gone: the driver
        # accepts on the phone, the card is replaced, the scanner reads no card.
        # So the offer has to survive here rather than only on the wire.
        eq('the server keeps the offer on record',
           (later.get('offer') or {}).get('id'), 'o-1')
        eq('...with the payout the button is named after',
           (later.get('offer') or {}).get('pay'), 12.45)
        ok_('...and how old it is', isinstance(later.get('offerAgeMs'), int))

        # ...and once it is marked, it stays marked across a reload.
        #
        # The page half of this is measured in test_dashboard.py against a
        # stubbed /api/status — which proves the page reads the flag, and
        # nothing at all about anything setting it. This is the other half, on
        # the real server: the mark route has to record it against the offer the
        # driving screen is holding, or the button forgets every reload while
        # the shift count beside it remembers.
        ok_('an offer on record starts unmarked',
            not (later.get('offer') or {}).get('accepted'))
        mark = urllib.request.Request(
            base2 + '/api/offers/mark',
            data=json.dumps({'id': 'o-1', 'accepted': True}).encode(),
            headers={'Content-Type': 'application/json'}, method='POST')
        urllib.request.urlopen(mark, timeout=3).read()
        marked = json.loads(urllib.request.urlopen(base2 + '/api/status',
                                                   timeout=3).read().decode())
        ok_('...and marking it is remembered against it',
            (marked.get('offer') or {}).get('accepted') is True)

        # A mark for something else is about a row on the offers page and says
        # nothing about what is on this screen. Recording it here would tick the
        # button for an offer the driver never marked.
        other = urllib.request.Request(
            base2 + '/api/offers/mark',
            data=json.dumps({'id': 'some-other-row', 'accepted': False}).encode(),
            headers={'Content-Type': 'application/json'}, method='POST')
        urllib.request.urlopen(other, timeout=3).read()
        after_other = json.loads(urllib.request.urlopen(base2 + '/api/status',
                                                        timeout=3).read().decode())
        ok_('...and a mark naming a different offer leaves it alone',
            (after_other.get('offer') or {}).get('accepted') is True)
    finally:
        quiet.terminate()
        try:
            quiet.wait(timeout=5)
        except Exception:
            quiet.kill()
        shutil.rmtree(work2, ignore_errors=True)

# --- the button that reads the destination --------------------------------
#
# An offer card does not say where a delivery ends: Uber prints "Customer
# dropoff" and no address on 106 of this driver's 604 cards - 18% of everything
# the rig sees - and that is what leaves the stack line silent on 39% of the
# pairs it is asked about. The address is on the screen AFTER the accept, and
# this button is the driver saying "that is what you are looking at now".
_page = open(os.path.join(ROOT, 'live.html')).read()

ok_('the driving screen has a dropoff button', 'id="dest"' in _page)
# Hidden unless there is something to attach an address TO. That used to mean
# only an order in the car; it now also means a card on the panel with no
# destination, which is when the driver is actually tapping the dropoff on
# their phone. What must not change is that it is conditional at all — a
# control for a state you are not in teaches people to ignore the bar.
ok_('...and it is hidden unless there is something to attach one to',
    re.search(r'setHidden\(el\.dest,\s*!holdingNow\s*&&\s*!screening\)', _page)
    is not None)
ok_('...where screening means a card that is still up and has no destination',
    re.search(r'function screeningEnd\(\)[\s\S]{0,400}?onRecord\.dropoff',
              _page) is not None)
ok_('...and asks the server for a read',
    "ask('/api/dropoff'" in _page)
# `ask`, not `fetch`, and that is the property rather than the spelling. A bare
# fetch has no deadline: a socket the far end accepts and never answers on — car
# wifi, routinely — leaves the promise pending, so this button's "⌖ reading…"
# state never ends and it is dead until the page is reloaded. Every control on
# that bar goes through the one helper that puts a deadline on it.
ok_('...through the call that has a deadline on it, not a bare fetch',
    "fetch('/api/dropoff'" not in _page)
# Registered like every other control. Asked as "is it in the list" rather
# than "is it last in the list": the spelling `'drop', 'dest']` was the whole
# test, so adding one more id after it failed a check about the dropoff button
# for a reason that had nothing to do with the dropoff button.
ok_('...and is registered like every other control',
    re.search(r"'dest'[,\]]", _page) is not None)

# The destination arrives seconds later on the scanner's own stream, not as the
# reply to the press - so the page has to be listening for it. Without this the
# button fires and nothing on the screen ever says what was read.
ok_('the page listens for the destination coming back',
    re.search(r'msg\.dropoff\s*&&\s*msg\.dropoff\.line', _page) is not None)
ok_('...and shows the driver what it was read as',
    'destSaid = msg.dropoff.line' in _page)

# Only a SCANNED dropoff refills the button on reload. A dropoff that came off
# the offer card is a cross-street the card printed, not an answer to this
# button, and showing it here would claim the question had been asked.
ok_('a reloaded panel only claims a destination that was scanned',
    's.holding.dropoffScanned' in _page)

# The strongest thing the geography can say, and only reachable once an address
# has been scanned - an offer card prints no ZIP. Worth its own words because
# 44% of this driver's placed dropoffs are in Solvane, which is 135 square
# miles, where a metro ZIP is a few.
ok_('the stack line can say the two ends share a ZIP',
    "'same-zip'" in _page and 'same ZIP' in _page)

# --- handing the two ends to a map ----------------------------------------
#
# The stack line says what it CHECKED - same town, same side, elsewhere - in the
# card's own words, because a town and a quadrant are all these cards print. A
# map answers the same question in driving minutes with live traffic, which the
# arithmetic here cannot reach: three miles apart is five minutes or twenty.
#
# No coordinates are computed for it. The query goes as text and Google resolves
# it in this browser, which also moves the check for a misread street from the
# machine - which cannot do it - to the driver, who spots a pin in the wrong
# place at a glance.
ok_('the stack line offers a route between the two ends', 's.route' in _page)
ok_('...as a real link, so it can be pressed',
    re.search(r"routeLink\.className\s*=\s*'maplink'", _page) is not None)
ok_('...opened away from the driving screen, which stays up',
    re.search(r"routeLink\.target\s*=\s*'_blank'", _page) is not None)
ok_('...without handing the new tab a grip on this one',
    re.search(r"routeLink\.rel\s*=\s*'noopener", _page) is not None)

# Only when there is a route. Half of real pairs name one end or neither, and a
# control that opens a map of the wrong thing costs a press and a moment's
# belief - which on this screen is the expensive thing.
# The link is made once and kept (showRoute in live.html), so the test is
# that the pair line hands it the route and that no route takes it away.
ok_('...and only when both ends were named',
    re.search(r'showRoute\(s\.route\)', _page) is not None
    and re.search(r'if \(!href\) \{\s*if \(routeLink && routeLink\.parentNode\)', _page)
    is not None)

# The style is shared with the offers page rather than written twice, so the two
# screens cannot drift about what a map link looks like.
_css = open(os.path.join(ROOT, 'styles.css')).read()
ok_('the map link is styled where both pages can see it', '.maplink {' in _css)
# ...and the offers page may resize it for the panel, like every other element
# in that block, but must not restate what it LOOKS like. The border, the
# radius and the colour live in one place or the two screens drift apart; the
# font size and the target size are per-panel and always have been.
_journal = open(os.path.join(ROOT, 'journal.html')).read()
_own = re.findall(r'\.maplink\s*\{([^}]*)\}', _journal)
for _block in _own:
    for _prop in ('border', 'border-radius', 'color', 'background',
                  'text-decoration', 'display'):
        ok_('the offers page does not restate the map link\'s %s' % _prop,
            _prop + ':' not in _block)

print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
      else '\nAll %d live-view checks passed' % ok)
sys.exit(1 if bad else 0)
