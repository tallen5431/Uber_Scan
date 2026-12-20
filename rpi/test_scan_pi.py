"""The main loop, run against a fake camera.

    python3 rpi/test_scan_pi.py

scan_pi.py is the largest file here and the one with the most consequence — it
holds the camera, the journal and the decision to speak — and it had no test at
all. The parts it is made of were each covered and the thing they add up to was
not, which is the wrong way round: the faults that actually stop a shift are
lifecycle faults, and those only exist in the assembled loop.

Nothing here stubs the pipeline. The frames are synthesised, but the motion
gate, the tracker, the accumulator, the paired reads, the exposure control, the
health line, the journal and the speech gate are all the shipped code. The
camera is the only fake, and it is fake so that the test can hold it to account:
it counts every request handed out and every one given back.
"""

import json
import os
import shutil
import inspect
import re
import sys
import tempfile
import time
import types

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The genuine one, taken before anything in this file replaces it. run() swaps
# time.sleep for a version that caps every wait at 10ms so the loop can be
# driven quickly — which is right for the loop and wrong for a stub that is
# meant to be SLOW. Anything staging a slow read has to hold this.
_REAL_SLEEP = time.sleep


# The two windows live.html keys staleness on, read out of the page rather than
# copied into this file. A copy is a second place to remember, and the failure
# guarded against here is exactly two numbers in two files going out of step —
# which is what happened when the reader got twice as fast and the page's
# patience stayed where a slow one had put it.
def page_constant(name):
    page = open(os.path.join(ROOT, 'live.html')).read()
    found = re.search(r'\bvar\s+%s\s*=\s*(\d+)\s*;' % name, page)
    return int(found.group(1)) if found else None


PAGE_READ_STALE = page_constant('READ_STALE_MS')
PAGE_STALE = page_constant('STALE_MS')

import cv2                                                    # noqa: E402
import testcards as TC                                        # noqa: E402

if not TC.available():
    print('no PIL or no usable font — skipping the main-loop checks')
    sys.exit(0)

import pipeline as PL                                         # noqa: E402
import track as TR                                            # noqa: E402

ok = bad = 0
LORES = (640, 480)
CAP = (2328, 1748)
# One level of sensor noise in half the pixels, a different half every frame:
# a window into one long random run, moved along by the frame's number. See
# FakeCam._lores.
NOISE_SPAN = 1 << 14
NOISE = np.random.RandomState(11).randint(0, 2, LORES[0] * LORES[1] + NOISE_SPAN) \
    .astype(np.uint8)


def eq(name, got, want):
    global ok, bad
    if got == want:
        ok += 1
    else:
        bad += 1
        print('FAIL  %s: got %r want %r' % (name, got, want))


def ok_(name, cond):
    eq(name, bool(cond), True)


def no_(name, cond):
    eq(name, bool(cond), False)


class Request(object):
    """One capture, which the loop is obliged to give back."""

    def __init__(self, cam):
        self.cam = cam
        self.released = False
        cam.outstanding += 1
        cam.taken += 1

    def make_buffer(self, name):
        return self.cam.lores.tobytes()

    def make_array(self, name):
        return self.cam.frame.copy()

    def get_metadata(self):
        return {}

    def release(self):
        if self.released:
            self.cam.double_released += 1
            return
        self.released = True
        self.cam.outstanding -= 1
        self.cam.given_back += 1


class FakeCam(object):
    """A cabin, then an offer, then the cabin again."""

    def __init__(self, offer, empty, appear_at=0.6, vanish_at=6.0, spoil=None):
        self.offer, self.empty = offer, empty
        self.appear_at, self.vanish_at = appear_at, vanish_at
        self.started = time.time()
        self.taken = self.given_back = self.outstanding = 0
        self.double_released = 0
        self.controls = []
        self.stopped = False
        # Something done to every frame on its way out, for the cases where what
        # is being tested is a bad picture rather than a bad card.
        self.spoil = spoil
        self.frames = 0
        self._show()

    def _show(self):
        t = time.time() - self.started
        self.frame = self.offer if self.appear_at <= t < self.vanish_at else self.empty
        if self.spoil is not None:
            self.frame = self.spoil(self.frame, self.frames)
        self.frames += 1
        self.lores = self._lores(self.frame)

    def _lores(self, frame):
        """The preview stream's buffer for `frame`, with a sensor's noise.

        YUV420 puts the Y plane first, which is all the loop reads. The noise
        is the lowest bit of half the pixels, a different half every frame: a
        real camera, on testcards' model of its sensor, never hands over the
        same picture twice, these frames are renders that would, and the loop reads a repeated picture as a stalled
        camera (scan_pi.STALL_SAY). Not a few patterns in turn: the stall
        watch looks back over eight frames, so patterns taken in turn come
        round inside it. See the same thing in test_loop.py, which says what
        it measured.
        """
        grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(grey, LORES, interpolation=cv2.INTER_AREA)
        off = self.frames % NOISE_SPAN
        return np.concatenate([small.ravel() ^ NOISE[off:off + LORES[0] * LORES[1]],
                               np.full(LORES[0] * LORES[1] // 2, 128, np.uint8)])

    def capture_request(self):
        self._show()
        time.sleep(0.01)
        return Request(self)

    def set_controls(self, controls):
        self.controls.append(controls)

    def stop(self):
        self.stopped = True

    def close(self):
        pass


def run(screen, seconds=9.0, extra_argv=(), appear_at=0.6, vanish_at=6.0,
        until=None, look=None, spoil=None, config_extra=None,
        press_dropoff=False, dispute=None, press_age=None, mount_width=1200):
    """Drive scan_pi.main() over a fake camera and collect what came out.

    `until(state)` ends the run as soon as the thing being tested has happened,
    with `seconds` only as a backstop. Stopping on evidence rather than on the
    clock is what makes this survive a loaded machine: a read that normally
    takes 250ms took 34 SECONDS while other work had the cores, the fixed
    deadline expired before the confirming read, and the suite failed for a
    reason that had nothing to do with the code.
    """
    import scan_pi as SP

    # 1200 is a close mount, which clips the top of the phone off the frame: an
    # offer card sits low on the screen and is untouched. `mount_width` is for a
    # screen read from the top, the Trip Planner, which the rig's own photograph
    # shows with the whole phone in frame.
    offer = TC.mount(screen, mount_width)
    empty = TC.blank()
    quad = PL.detect_screen_quad(offer)
    if quad is None:
        raise RuntimeError('the test card is not detectable; the fault is in the fixture')

    workdir = tempfile.mkdtemp()
    config = os.path.join(workdir, 'config.json')
    journal = os.path.join(workdir, 'journal.jsonl')
    settings = {'quad': [[float(x), float(y)] for x, y in quad],
                'cardHeight': 900,
                'capture': {'width': CAP[0], 'height': CAP[1]},
                'lensPosition': 10.0,
                'exposureTime': 16667,
                'settings': {'target': 25, 'band': 15, 'costPerMile': 0.30,
                             'pad': 0, 'secondsPerItem': 0}}
    settings.update(config_extra or {})
    with open(config, 'w') as fh:
        json.dump(settings, fh)

    cam = FakeCam(offer, empty, appear_at=appear_at, vanish_at=vanish_at,
                  spoil=spoil)
    started = []
    real_start, real_emit, real_sleep = SP.start_camera, SP.emit, time.sleep
    real_look = PL.Scanner.look_many
    # ...and how the loop asks the motion gate, which is not the same question
    # as whether the gate works. The gate is confined to the phone by the scale
    # the loop hands it, and a loop that stops handing it over puts the mean
    # back over the whole cabin — where a dark-mode card scores below the
    # threshold and is never read. Mutating that call out left every suite
    # passing until this recorded it.
    gate_calls = []
    real_should = PL.Scanner.should_read

    def watched_should_read(self, frame, scale=None):
        gate_calls.append(scale)
        return real_should(self, frame, scale)

    PL.Scanner.should_read = watched_should_read
    # A detector arguing with itself, for a window of the run.
    #
    # `dispute=(from, to)` in seconds since the loop started. The real thing is
    # produced by a detector whose answer jumps further than MAX_JUMP, which is
    # what a new card on a phone does to the bright geometry — but staging that
    # through a fake camera means rendering a screen whose corners move, which
    # is a fixture about OpenCV rather than about the loop. What the loop has
    # to get right is what it does with the answer, so the answer is what is
    # replaced.
    real_disputing = TR.QuadTracker.disputing
    began = []
    if dispute is not None:
        def staged(self, now=None):
            t = time.time() if now is None else now
            if not began:
                began.append(t)
            return dispute[0] <= t - began[0] < dispute[1]
        TR.QuadTracker.disputing = staged
    SP.start_camera = lambda *a, **k: (started.append(1), cam)[1]
    # A stand-in for the OCR, when the case under test is one no rendering of a
    # real card can produce — a payout whose journey never reads, for one.
    if look is not None:
        PL.Scanner.look_many = look

    verdicts = []
    # Both halves of the call. `whole` travels as a keyword, so recording only
    # the positional arguments would have quietly asserted nothing about it —
    # which is exactly what the first version of this test did.
    SP.emit = lambda *a, **k: (verdicts.append((a, k)), real_emit(*a, **k))[1]
    # ...and which offer the loop says it has put on the record, which is what
    # the driving screen's "took it" button is named after and marks by.
    announced = []
    real_offer = SP.emit_offer
    SP.emit_offer = lambda *a, **k: (announced.append(a), real_offer(*a, **k))[1]
    # ...and every destination it read. Recorded here rather than scraped out of
    # stdout because what is being tested is the WIRING — that the press opens a
    # window, that the window keeps reading a still picture, and that an address
    # found inside it leaves the process. emit_dropoff on its own was already
    # covered, and covering the piece is not covering the path.
    # Both halves of the call. `asked` travels as a keyword — it says whether
    # the driver pressed the button or the rig simply saw the address, and the
    # receiving end treats those differently — so a recorder that kept only the
    # positional arguments could not see it at all.
    # The Health object the loop builds, so a test can read the counters it
    # keeps. Captured rather than scraped out of the log line, because the log
    # line only prints a counter that is non-zero — and "the number did not
    # appear" would then pass for both "it stayed at nought" and "the counter
    # is not wired up at all".
    healths = []
    real_health_cls = SP.Health

    def _make_health(*a, **k):
        made = real_health_cls(*a, **k)
        healths.append(made)
        return made

    SP.Health = _make_health

    destinations = []
    real_dropoff = SP.emit_dropoff
    SP.emit_dropoff = lambda *a, **k: (destinations.append((a[0] if a else None, k)),
                                       real_dropoff(*a, **k))[1]
    # ...and every Trip Planner it answered a press with, for the same reason:
    # the wiring is what is under test, not the line emit_planner writes.
    planners = []
    real_planner = SP.emit_planner
    SP.emit_planner = lambda *a, **k: (planners.append((a[0] if a else None, k)),
                                       real_planner(*a, **k))[1]
    # ...and the sighting beside it, as the server is sent it: a planner's one
    # dropoff is the assembler's to file off it (see `assembled` below).
    sightings = []
    real_sighting = SP.emit_sighting
    SP.emit_sighting = lambda *a, **k: (sightings.append(SP.sighting(*a, **k)),
                                        real_sighting(*a, **k))[1]

    # The button. Written before the loop starts, which is the same file the
    # server's /api/dropoff writes and the same one dropoff_requested() clears.
    # Confined to this run's own directory so a scanner running on the same
    # machine cannot eat the request or leave one behind — see handoff.ENV_DIR.
    #
    # ...and every run in its own directory, pressed or not: the loop also
    # READS a note there, `.holding.json` (order_held), and on a navigation
    # screen or an address under a Dropoff label it reads it on every pass.
    # Seen: with another checkout's test server writing /dev/shm's note while
    # this suite ran, the unpressed run below said its one address twice, and
    # passed in its own directory. (A note whose order changes forgets
    # `dropoff_said`, which is the likely road; not traced further.)
    import handoff as HOF
    had_dir = os.environ.get(HOF.ENV_DIR)
    os.environ[HOF.ENV_DIR] = workdir
    if press_dropoff:
        HOF.clear(HOF.DROPOFF)
        for where in HOF.candidates(HOF.DROPOFF):
            open(where, 'w').close()
    # `press_age` makes the press that many seconds old at the moment the loop
    # first looks for it. Stamped then rather than before main() starts,
    # because startup on a loaded machine takes a second or more and an age
    # meant to sit half a second inside the window would drift out of it.
    real_age = HOF.age
    if press_dropoff and press_age is not None:
        def aged(base, now=None):
            if base == HOF.DROPOFF and not aged.stamped:
                aged.stamped = True
                back = time.time() - press_age
                for where in HOF.candidates(HOF.DROPOFF):
                    if os.path.exists(where):
                        os.utime(where, (back, back))
            return real_age(base, now)
        aged.stamped = False
        HOF.age = aged

    argv = sys.argv
    sys.argv = ['scan_pi', '--config', config, '--json', '--snapshot', '',
                '--journal', journal] + list(extra_argv)
    deadline = time.time() + seconds
    # The journal's rows other than the rig's own up and down, parsed again only
    # when the file has grown: `until` is asked on every sleep of the loop, a
    # hundred times a second, and the file changes a few times a run.
    _parsed = {'size': -1, 'rows': []}

    def written():
        try:
            size = os.path.getsize(journal)
        except OSError:
            return []
        if size != _parsed['size']:
            got = []
            with open(journal) as fh:
                for line in fh:
                    # A line still being written is left for the next ask.
                    if not line.endswith('\n'):
                        size = -1
                        break
                    if line.strip():
                        row = json.loads(line)
                        if row.get('kind') != 'up':
                            got.append(row)
            _parsed.update(size=size, rows=got)
        return _parsed['rows']

    def state():
        return dict(verdicts=verdicts, destinations=len(destinations),
                    planners=len(planners),
                    # How many times the loop has reached a verdict, and how
                    # many times it has named the offer on record. A run that
                    # stops the instant a row lands cannot tell "once per card"
                    # from "once per read" — the loop gets one chance either
                    # way — so a test that means to check that has to be able
                    # to stop on the second announcement instead.
                    announced=len(announced),
                    reads=sum(1 for a, _ in verdicts
                              if a and isinstance(a[0], dict) and a[0].get('ready')),
                    # Not the rig's own start and stop rows. The start lands
                    # before anything is read, so counting it stopped every
                    # "until a row lands" run before the first read.
                    rows=len(written()),
                    # ...and the rows themselves, and the loop's Health, for
                    # an `until` that stops on what a row or a counter says.
                    written=written(),
                    health=(healths[-1] if healths else None))

    def bounded_sleep(s):
        # The loop's own sleeps are how it yields; shortening them makes the
        # test quick, and raising is how it is stopped, since the loop is
        # deliberately infinite.
        if time.time() > deadline:
            raise KeyboardInterrupt
        if until is not None and until(state()):
            raise KeyboardInterrupt
        real_sleep(min(s, 0.01))

    time.sleep = bounded_sleep
    try:
        SP.main()
    except KeyboardInterrupt:
        pass
    finally:
        time.sleep = real_sleep
        sys.argv = argv
        SP.start_camera, SP.emit = real_start, real_emit
        SP.emit_offer = real_offer
        SP.emit_dropoff = real_dropoff
        SP.emit_planner = real_planner
        SP.emit_sighting = real_sighting
        SP.Health = real_health_cls
        PL.Scanner.look_many = real_look
        PL.Scanner.should_read = real_should
        TR.QuadTracker.disputing = real_disputing
        HOF.age = real_age
        if press_dropoff:
            HOF.clear(HOF.DROPOFF)
        if had_dir is None:
            os.environ.pop(HOF.ENV_DIR, None)
        else:
            os.environ[HOF.ENV_DIR] = had_dir

    rows, ups = [], []
    if os.path.exists(journal):
        for line in open(journal):
            line = line.strip()
            if line:
                row = json.loads(line)
                # The rig's own up and down rows, apart: every check below
                # that asks what a run wrote is asking about offers and the
                # tallies beside them, and a start row first in the file
                # would be the "last row" or the "one row" they find.
                (ups if row.get('kind') == 'up' else rows).append(row)
    ready = [a for a, _ in verdicts if a and isinstance(a[0], dict) and a[0].get('ready')]
    ready_kw = [k for a, k in verdicts if a and isinstance(a[0], dict) and a[0].get('ready')]
    return dict(cam=cam, rows=rows, ups=ups, ready=ready, ready_kw=ready_kw,
                announced=announced, gate_calls=gate_calls,
                destinations=destinations, planners=planners, verdicts=verdicts,
                sightings=sightings, config=config, journal=journal, started=len(started),
                health=(healths[-1] if healths else None))


# --- a ride offer, end to end ----------------------------------------------
run_uberx = run(TC.uberx_screen(), seconds=90.0, extra_argv=['--no-parallel'],
                until=lambda st: st['rows'] >= 1)
cam = run_uberx['cam']

# The lifecycle first, because a leaked request stalls the camera a few frames
# later and everything after that is a symptom rather than the fault.
ok_('the camera was opened', run_uberx['started'] == 1)
# A floor rather than a count: the run now stops as soon as the offer is in the
# journal, so how many frames that took is a property of the machine and not of
# the code. What matters is that it looped at all, and then that every request
# it took came back — which is the next three checks.
ok_('the loop actually ran', cam.taken >= 3)
eq('every capture request was given back', cam.outstanding, 0)
eq('...exactly once each', cam.double_released, 0)
eq('...and the totals agree', cam.given_back, cam.taken)
ok_('the camera was stopped on the way out', cam.stopped)

ok_('a verdict came out', len(run_uberx['ready']) > 0)
if run_uberx['ready']:
    rate, parsed = run_uberx['ready'][-1][0], run_uberx['ready'][-1][1]
    eq('...for the right payout', parsed['pay'], 16.05)
    # 3 + 20 minutes and 1.1 + 7.3 miles: a two-leg card with no total line,
    # which has to be summed rather than read off one line.
    eq('...with both legs summed', parsed['minutes'], 23.0)
    eq('...including the miles', parsed['miles'], 8.4)
    # Two rates, and which is which matters: `grossPerHour` is the offer's own
    # arithmetic and `perHour` is what is left after the car has been paid for.
    ok_('...and a gross rate that is just the card divided by the clock',
        abs(rate['grossPerHour'] - 16.05 / (23.0 / 60.0)) < 0.6)
    ok_('...and a net rate below it, because 8.4 miles cost something',
        0 < rate['perHour'] < rate['grossPerHour'])
    ok_('...by about the mileage cost',
        abs((rate['grossPerHour'] - rate['perHour'])
            - (8.4 * 0.30) / (23.0 / 60.0)) < 0.6)

# --- the page has to be told when a reading is only half a card -------------
# `locked` means two consecutive frames parsed the same, which a fragment can
# satisfy perfectly: two frames that both lose the pickup leg to the same glare
# agree with each other. `whole` is the different and more useful claim, and it
# always errs the same way when it is missing — the same pay over less time
# reads as a better offer — so the page must get it rather than infer it.
kw = run_uberx['ready_kw']
ok_('every verdict is told whether the reading is whole',
    kw and all('whole' in k for k in kw))
ok_('...and this card, read in full, says so',
    kw and kw[-1].get('whole') is True)

import scan_pi as SP                                          # noqa: E402
import io                                                     # noqa: E402


def emitted(rate, parsed, whole, **more):
    out = io.StringIO()
    real, sys.stdout = sys.stdout, out
    try:
        SP.emit(rate, parsed, {'total': 10}, True, whole=whole, **more)
    finally:
        sys.stdout = real
    return json.loads(out.getvalue())


sample_rate = {'ready': True, 'state': 'go', 'perHour': 32.5, 'grossPerHour': 35.0,
               'minutes': 19.0, 'perMile': 1.2, 'cost': 0.5, 'costPerMile': 0.3}
sample_parsed = {'pay': 10.30, 'minutes': 19.0, 'miles': 8.5, 'items': None,
                 'milesCorrected': False, 'milesUncertain': False,
                 'text': '', 'legs': 1, 'mergedFrom': 1}
eq('a fragment is reported as not whole',
   emitted(sample_rate, sample_parsed, False)['whole'], False)
eq('...and a finished reading as whole',
   emitted(sample_rate, sample_parsed, True)['whole'], True)
eq('...and a caller that does not say leaves it unstated',
   emitted(sample_rate, sample_parsed, None)['whole'], None)
# DoorDash's printed stop count ("3 stops (7.8 mi)"), carried on the reading as
# parse and the accumulator's vote gave it; none on a card that prints none.
eq('a DoorDash card\'s stop count goes out on the reading, and none where it printed '
   'none', (emitted(sample_rate, dict(sample_parsed, stops=3), True).get('stops', 'absent'),
            emitted(sample_rate, sample_parsed, True).get('stops', 'absent')), (3, None))

# --- ...and when the box cut the card at its payout --------------------------
# pipeline.read answers a payout flush against the top of the box with
# parse(''), so the reading that goes out is as empty as one of a blank screen,
# and the panel said "scanner running, no offer on screen" over the card. The
# flag is the only thing on the wire that tells the two apart.
import offer_parser as _OP                                     # noqa: E402
_empty = _OP.parse('')
_clipped = emitted(_OP.rate(_empty), _empty, False, clipped=True)
eq('a reading the box cut at the payout says so on the wire',
   _clipped.get('clipped'), True)
eq('...over a reading with nothing else in it, which is why it has to',
   (_clipped['ready'], _clipped['pay'], _clipped['minutes'], _clipped['miles'],
    _clipped['places'], _clipped['text']), (False, None, None, None, [], ''))
eq('...and a reading of a blank screen says it was not',
   emitted(_OP.rate(_empty), _empty, False).get('clipped'), False)

# --- ...and when the screen is the app's own, in its own words ---------------
# The reader knows Uber's online map and DoorDash's "Finding offers" for what
# they are (OP.NOT_AN_OFFER), and rate() withholds a verdict for them once it
# has one to withhold. A reading with no rate went out with nothing to say so,
# and the panel called a payout read off the map a card. A made-up frame of the
# map whose $0.00 takings pill read as $6.
_idle = _OP.parse("$6.00\nTrip Radar 2\nYou're online")
eq("the app's idle screen says so on the wire, with no rate to withhold",
   (emitted(_OP.rate(_idle), _idle, False).get('notAnOffer'), _OP.rate(_idle)['ready']),
   (True, False))
eq('...and a card says it is not one',
   emitted(sample_rate, sample_parsed, True).get('notAnOffer'), False)

# --- ...and what screen the reading's words are -----------------------------
# Uber's navigation to the held order's door (the shape of the owner's snaps of
# 12 Nov, the places invented) reads a time and a distance off its bar and no
# payout, and is no NOT_AN_OFFER screen; the panel said "no pay read — box may
# cut it off" over it. The reading carries the reader's own type of it.
_nav = _OP.parse('Fable Grove Park\n40\nLIMIT\no= 3 min © 1.1 mi =\nExpected by 6:37 PM')
eq('a read of the navigation goes out typed as the navigation',
   (emitted(_OP.rate(_nav), _nav, False).get('screen'), _nav['pay']), ('uber.nav', None))
_card = _OP.parse('$9.10\nGuaranteed (incl. tip)\n18 min (5.2 mi) total\nFable Burger\nOak Ln, Harrowen')
eq('...and a card as a card, so the panel keeps its hedge for one',
   emitted(_OP.rate(_card), _card, False).get('screen'), 'uber.offer')

# --- the journal -----------------------------------------------------------
rows = run_uberx['rows']
ok_('the offer was written down', len(rows) >= 1)
if rows:
    eq('one card is one offer, however many times it was read',
       len(set(r['id'] for r in rows)), 1)
    last = rows[-1]
    eq('the row carries the payout', last['pay'], 16.05)
    eq('...and the journey', (last['minutes'], last['miles']), (23.0, 8.4))
    ok_('...and is marked whole, since both legs were read', last.get('whole'))
    ok_('...and rows are numbered', last.get('seq', 0) >= 1)

    # ...and the loop said which offer that is, so the driving screen can offer
    # to mark it as taken. Asserted against the *loop*, not against emit_offer
    # in isolation: the function returning the right shape proves nothing if
    # nothing calls it, which is exactly what a first version of this missed.
    # ...and the loop asked the gate about the phone, not about the cabin.
    #
    # test_pipeline proves the gate does the right thing when it is given the
    # scale. Only this proves the loop gives it: mutating `should_read(luma,
    # track_scale)` back to `should_read(luma)` left every other suite passing,
    # which is the shape of fault this project keeps finding — a function that
    # is right and a caller that never asks it.
    gate = run_uberx['gate_calls']
    ok_('the loop ran the motion gate', len(gate) > 1)
    ok_('...over the phone rather than the whole frame, every time',
        all(g is not None for g in gate))
    ok_('...naming how the preview maps onto the calibrated corners',
        all(isinstance(g, tuple) and len(g) == 2 and g[0] > 1 and g[1] > 1
            for g in gate))

    announced = run_uberx['announced']
    ok_('the loop announced the offer it recorded', len(announced) >= 1)
    if announced:
        eq('...by the journal\'s own id', announced[0][0], last['id'])
        eq('...with the payout the button will be named after',
           announced[0][1].get('pay'), 16.05)

# --- one card, held on screen, named once -----------------------------------
#
# The run above stops the instant a row lands, so it cannot tell "once per card"
# from "once per read": the loop gets exactly one chance either way. Removing
# the guard from scan_pi left it passing unchanged — a bound that passes rather
# than a bound that holds, which is the same fault this suite has caught in
# itself before.
#
# So hold the card up and stop on the evidence that would break it. Without the
# guard the second announcement ends the run and the count fails; with it, the
# run goes on until the card has been read several times over and the count is
# still one. The `reads` check is what keeps that honest — a card that is never
# re-read would satisfy the count for the wrong reason.
#
# It matters because the driving screen listens to this socket for verdicts. An
# announcement per read is a message a second arriving beside them, for a card
# that has not changed.
held = run(TC.uberx_screen(), seconds=75.0, extra_argv=['--no-parallel'],
           vanish_at=1e9,
           until=lambda st: st['announced'] >= 2 or st['reads'] >= 4)
ok_('a card that stays up is read again and again', len(held['ready']) >= 2)
eq('...and named once per card, not once per read', len(held['announced']), 1)
if held['announced'] and held['rows']:
    eq('...naming the row that was written',
       held['announced'][0][0], held['rows'][-1]['id'])

# --- a shop order, which is a different shape of card ----------------------
run_shop = run(TC.shop_screen(), seconds=90.0, extra_argv=['--no-parallel'],
               until=lambda st: st['rows'] >= 1)
eq('the shop order also released every request', run_shop['cam'].outstanding, 0)
ok_('...and produced a verdict', len(run_shop['ready']) > 0)
if run_shop['ready']:
    parsed = run_shop['ready'][-1][1]
    eq('...off the total line', (parsed['pay'], parsed['minutes'], parsed['miles']),
       (7.09, 34.0, 3.6))
    eq('...with the item count', parsed['items'], 6.0)

# --- reading two frames at once, which is the default ----------------------
# The paired path has its own request handling — it takes a second capture
# outside the first one's `with` — so it is the one most likely to leak.
os.environ.setdefault('OMP_THREAD_LIMIT', '1')
run_paired = run(TC.uberx_screen(), seconds=90.0,
                 until=lambda st: st['rows'] >= 1)
eq('the paired path releases every request too', run_paired['cam'].outstanding, 0)
eq('...exactly once each', run_paired['cam'].double_released, 0)
ok_('...and still reads the card', len(run_paired['ready']) > 0)

# --- an empty mount ---------------------------------------------------------
# No phone at all, for the whole run. Nothing should be recorded, nothing
# spoken, and the loop should neither crash nor leak.
run_empty = run(TC.uberx_screen(), seconds=4.0, appear_at=1e9, vanish_at=1e9,
                extra_argv=['--no-parallel'])
eq('an empty mount records no offers', len(run_empty['rows']), 0)
eq('...and leaks nothing', run_empty['cam'].outstanding, 0)
ok_('...and keeps running', run_empty['cam'].taken > 10)

# --- a card that arrives while the corners are being argued about -----------
#
# The read is cancelled while the detector disputes the outline, which is right:
# the crop would be a fraction of a rectangle the detector can already see is
# wrong. What was missing is the other half of the rule the branch four lines
# below it states in full — "a trigger dropped because the reader was busy is a
# card that is never read at all" — and it applies here for a stronger reason.
#
# should_read() fires exactly once per card, on the frame the picture settles,
# and the tracker only updates on settled frames. So a new card's trigger and
# the dispute it causes are born on the SAME frame: the card changes the bright
# geometry, the detector's answer moves further than MAX_JUMP, and the trigger
# is thrown away with nothing left to revive it. Nothing sets `moved` during a
# dispute — driven with the real tracker against a detector alternating between
# two positions 30 lores pixels apart, disputing() stayed true for the whole
# 2.0s of patience with no jump and no move — so the offer sits unread until
# the picture happens to move again.
#
# The dispute here is staged rather than provoked: what the loop has to get
# right is what it does with the detector's answer, and rendering a screen
# whose corners genuinely jump is a fixture about OpenCV. It covers the settle
# and then clears, which is the shape a real one has.
run_disputed = run(TC.uberx_screen(), seconds=40.0, appear_at=0.4,
                   vanish_at=1e9, dispute=(0.0, 2.5),
                   extra_argv=['--no-parallel'],
                   until=lambda s: s['rows'] >= 1)
ok_('a card read during a dispute is still read once it clears (%d reads)'
    % len(run_disputed['ready']), len(run_disputed['ready']) >= 1)
eq('...and reaches the journal', len(run_disputed['rows']), 1)
# ...and the wait was real, or this passed by the dispute never applying.
ok_('...having waited for the dispute rather than reading through it',
    run_disputed['cam'].taken > 5)

# --- one offer replaced by another, with no gap between them ----------------
# The motion gate cannot see this. It compares whole frames as a mean absolute
# difference, and two cards of the same layout with different numbers score
# 0.33 against a threshold of 6.0 — so without a slow re-read the verdict on
# screen stays with the card that is no longer there, which is a confident
# number about a different job.
class SwappingCam(FakeCam):
    def __init__(self, first, second, empty, swap_at=4.0):
        self.second = second
        self.swap_at = swap_at
        FakeCam.__init__(self, first, empty, appear_at=0.6, vanish_at=1e9)

    def _show(self):
        t = time.time() - self.started
        if t < self.appear_at:
            self.frame = self.empty
        else:
            self.frame = self.second if t >= self.swap_at else self.offer
        self.frames += 1
        self.lores = self._lores(self.frame)


def run_swap(seconds=120.0):
    import scan_pi as SP
    # The same layout with different figures, which is the case the motion
    # gate is blind to. Swapping one card *type* for another proves nothing:
    # a different layout is a change the gate spots easily.
    first = TC.mount(TC.uberx_screen(), 1200)
    second = TC.mount(TC.uberx_screen(pay='$8.20', trip=('12', '3.1')), 1200)
    empty = TC.blank()
    quad = PL.detect_screen_quad(first)
    workdir = tempfile.mkdtemp()
    config = os.path.join(workdir, 'config.json')
    journal = os.path.join(workdir, 'journal.jsonl')
    with open(config, 'w') as fh:
        json.dump({'quad': [[float(x), float(y)] for x, y in quad],
                   'cardHeight': 900,
                   'capture': {'width': CAP[0], 'height': CAP[1]},
                   'lensPosition': 10.0, 'exposureTime': 16667,
                   'settings': {'target': 25, 'band': 15, 'costPerMile': 0.30,
                                'pad': 0, 'secondsPerItem': 0}}, fh)
    cam = SwappingCam(first, second, empty, swap_at=4.5)
    real_start, real_emit, real_sleep = SP.start_camera, SP.emit, time.sleep
    SP.start_camera = lambda *a, **k: cam
    seen = []
    SP.emit = lambda *a, **k: (seen.append(a), real_emit(*a, **k))[1]
    argv = sys.argv
    sys.argv = ['scan_pi', '--config', config, '--json', '--snapshot', '',
                '--no-parallel', '--journal', journal]
    deadline = time.time() + seconds

    def paid():
        return [a[1]['pay'] for a in seen
                if a and isinstance(a[0], dict) and a[0].get('ready')]

    def bounded_sleep(s):
        # Stop once the second card has been seen, not after a fixed stretch of
        # clock — the swap is scheduled in wall time and a loaded machine can
        # spend all of it inside one read.
        if time.time() > deadline:
            raise KeyboardInterrupt
        if 8.20 in paid():
            raise KeyboardInterrupt
        real_sleep(min(s, 0.01))

    time.sleep = bounded_sleep
    try:
        SP.main()
    except KeyboardInterrupt:
        pass
    finally:
        time.sleep = real_sleep
        sys.argv = argv
        SP.start_camera, SP.emit = real_start, real_emit
    return cam, paid()


swap_cam, swap_pays = run_swap()
eq('the swap run leaks nothing', swap_cam.outstanding, 0)
ok_('the first offer was read', 16.05 in swap_pays)
ok_('...and so was the one that replaced it, with no gap between them',
    8.20 in swap_pays)
ok_('...and the last word is the card actually on screen',
    swap_pays and swap_pays[-1] == 8.20)

# --- a dark-mode card, through the whole loop -------------------------------
run_dark = run(TC.uberx_screen(TC.DARK), seconds=90.0, extra_argv=['--no-parallel'],
               until=lambda st: st['rows'] >= 1)
eq('a dark-mode card leaks nothing', run_dark['cam'].outstanding, 0)
ok_('...and is read', len(run_dark['ready']) > 0)
if run_dark['ready']:
    parsed = run_dark['ready'][-1][1]
    eq('...to the same numbers as the light one',
       (parsed['pay'], parsed['minutes'], parsed['miles']), (16.05, 23.0, 8.4))

# --- what the driver is shown and told --------------------------------------
# These had no checks at all, and adding a fourth verdict to the parser broke
# both of them at once: two dictionary lookups indexed with `[...]` on a state
# they had never been taught. Not a wrong colour — a KeyError, raised inside the
# scan loop, on the first misread card of a shift.
#
# Neither lives in a file the parser's own tests touch, which is the whole point
# of checking them here: the parser is free to grow a state, and nothing that
# renders one may fall over when it does. (`SP` is already imported above.)


def _rate(state, per_hour=30.0, why=None):
    return {'ready': True, 'state': state, 'perHour': per_hour, 'doubt': why}


_card = {'pay': 12.51, 'minutes': 20.0, 'miles': 4.2}

for _state in ('go', 'warn', 'no', 'doubt', 'empty', 'something-new'):
    try:
        _panel = SP.render_panel(_rate(_state, why='pay' if _state == 'doubt' else None),
                                 _card)
        eq('the panel draws a %s verdict' % _state, _panel.shape, (480, 800, 3))
    except Exception as e:                                     # noqa: BLE001
        eq('the panel draws a %s verdict' % _state, 'raised %r' % e, 'drawn')

eq('a card with nothing on it is still a panel',
   SP.render_panel({'ready': False, 'state': 'empty'}, _card).shape, (480, 800, 3))

# The doubt panel must not put the rate on the screen. $1184 over twenty minutes
# is $3548/hr, and at that size it is the most convincing thing on the rig.
_doubt = SP.render_panel(_rate('doubt', 3548.49, 'pay'),
                         {'pay': 1184.0, 'minutes': 20.0, 'miles': 3.9})
_go = SP.render_panel(_rate('go', 3548.49), {'pay': 1184.0, 'minutes': 20.0, 'miles': 3.9})
ok_('a doubted card is not drawn like an accepted one',
    not np.array_equal(_doubt, _go))

# --- a fragment is not a verdict, on the screen in the car either -----------
#
# A reading without the whole journey in view always flatters the offer: the
# pickup leg of a two-leg card on its own is a shorter, better-paying job than
# the card describes. The corpus has a card that does exactly this — its second
# leg reads as "53L min" and is correctly dropped — leaving $47.53 over nine
# minutes, complete, is_whole False, and rated at $310/hr against a truth of
# $46. live.html has hedged that with a "?" since it was written. The panel
# bolted to the dashboard did not, so the reading the web page qualified showed
# in the car as a flat green ACCEPT.
_frag = SP.render_panel(_rate('go', 35.3), _card, whole=False)
_full = SP.render_panel(_rate('go', 35.3), _card, whole=True)
ok_('a fragment is not drawn like a whole reading',
    not np.array_equal(_frag, _full))
# In the label, and nowhere else: no number may move because a leg was missed.
_band = slice(40, 110)
ok_('...and the difference is in the verdict, not the figures',
    not np.array_equal(_frag[_band], _full[_band])
    and np.array_equal(_frag[130:], _full[130:]))
# A caller that does not know must not cast doubt on a reading that never
# earned it — most of them pass nothing.
ok_('a panel drawn without saying costs no confidence',
    np.array_equal(SP.render_panel(_rate('go', 35.3), _card), _full))

# --- the figures under the verdict are the ones the verdict was made from ---
#
# This line drew `parsed['minutes']`, which is the duration the CARD printed —
# and a delivery card prints a DEADLINE and no duration, so on that whole half
# of a shift it is None. `'%s min' % None` is the literal word "None", so the
# rig's own screen read
#
#     $12.00  None min  2.4 mi
#
# beneath a green ACCEPT at $36/hr. The rate had a perfectly good twenty
# minutes; it was not the field being drawn. emit() has always sent the
# verdict's own figures to live.html, which is why the web page has been right
# about these cards and the panel bolted to the dashboard has not — a driver
# checking one screen against the other was reading two different fields under
# the same label.
_facts = slice(378, 416)


def _panel_with(parsed_minutes, rate_minutes, miles=2.4):
    r = _rate('go', 36.0)
    r['minutes'] = rate_minutes
    r['miles'] = miles
    return SP.render_panel(r, {'pay': 12.0, 'minutes': parsed_minutes,
                               'miles': miles})


_deadline = _panel_with(None, 20.0)
_stated = _panel_with(20.0, 20.0)
ok_('a deadline card draws the same figures as a card that stated them',
    np.array_equal(_deadline[_facts], _stated[_facts]))
# ...and when the rate genuinely has no time either, the line says so with the
# mark every other screen here uses, not with the word "None".
_blank = SP.render_panel(dict(_rate('go', 36.0), miles=2.4),
                         {'pay': 12.0, 'minutes': None, 'miles': 2.4})
ok_('...and a figure nothing knows is drawn as a gap, not as a word',
    not np.array_equal(_blank[_facts], _stated[_facts]))
eq('nothing is drawn as a dash', SP._fig(None), '--')
eq('...and so is anything that is not a number', SP._fig('20'), '--')
# A bool is an int in Python, and `%.1f` on True is "1.0" — a figure on the one
# screen a driver reads while moving.
eq('...including a boolean', SP._fig(True), '--')
eq('a number is drawn as itself', SP._fig(20.0), '20.0')

# ...and the loop actually says. A panel that can qualify a reading and a loop
# that never tells it are different facts, which is the shape of fault this
# project keeps finding.
# The panel's copy of the reading (`shown`): the reading itself, unless its
# payout is held back for one frame's word (SP.unsure_payout).
ok_('the loop hands the panel what it knows about the journey',
    'render_panel(shown_rate, shown, whole=whole,' in inspect.getsource(SP.main))

# --- a payout read off a card found above the box is marked here too --------
#
# live.html labels that payout PAY ?; the panel bolted to the dashboard drew
# the same figure plain, so the two screens answered "did the box hold this
# payout?" differently. A "?" after the payout, on the figures line, and
# nowhere else on the panel.
_pf_card = {'pay': 14.48, 'minutes': 18.0, 'miles': 8.6}
# The rows each figures line can ink: from its cap height (38px at the go
# panel's size, 49px at the doubt panel's) to below its baseline (400, 300),
# clear of the rate above the one and the label above the other.
for _state, _why, _line in (('go', None, (355, 416)), ('doubt', 'time', (245, 312))):
    _drawn = SP.render_panel(_rate(_state, 48.3, _why), _pf_card)
    _foundp = SP.render_panel(_rate(_state, 48.3, _why), _pf_card, pay_from='found')
    _rows = np.nonzero((_drawn != _foundp).any(axis=(1, 2)))[0]
    ok_('the %s panel marks a payout off a found card, on its figures line only '
        '(rows %s)' % (_state, (int(_rows.min()), int(_rows.max())) if len(_rows) else None),
        len(_rows) > 0 and _rows.min() >= _line[0] and _rows.max() <= _line[1])
eq('...the mark is " ?" after the payout, and nothing for the box\'s own',
   (SP._found_mark('found'), SP._found_mark('drawn')), (' ?', ''))
ok_('...and the loop hands the panel where the payout came from',
    'pay_from=pay_from)' in inspect.getsource(SP.main))

# ...and the figures line ends inside the panel, mark and all, at its widest.
#
# A four-figure payout off a found card is what the doubt panel exists for, and
# its line at its own size — "$1999.99 ?  120.0 min  45.3 mi" — ended at x=835
# on the 800px panel: the miles went off the edge. Held to the same 40px margin
# on the right as on the left; and a usual card's line is drawn exactly as
# plain putText at the panel's own size draws it, so the fit costs nothing on
# the cards that never needed it. Not asked of the go panel's line: at its
# smaller size the same figures end at x=650, and even "$1999.99 ?  999.0 min
# 999.9 mi" at x=676, so no figure the parser gives can make that check fail.
# render_panel fits both through _put_line all the same.
_wide = {'pay': 1999.99, 'minutes': 120.0, 'miles': 45.3}


def _ink_right(panel, state, rows):
    bg = np.array(SP.COLOURS[state], np.uint8)
    cols = np.nonzero((panel[rows[0]:rows[1] + 1] != bg).any(axis=(0, 2)))[0]
    return int(cols.max()) if len(cols) else None


_right = _ink_right(SP.render_panel(_rate('doubt', 48.3, 'pay'), _wide, pay_from='found'),
                    'doubt', (245, 312))
ok_('the doubt panel\'s figures line for "$1999.99 ?  120.0 min  45.3 mi" ends inside '
    'the panel\'s right margin (last ink at x=%s)' % _right,
    _right is not None and _right < 800 - 40)
_usual = SP.render_panel(_rate('doubt', 48.3, 'time'), _pf_card, pay_from='found')
_plain = np.zeros_like(_usual)
_plain[:] = SP.COLOURS['doubt']
cv2.putText(_plain, '$14.48 ?  18.0 min  8.6 mi', (40, 300), cv2.FONT_HERSHEY_SIMPLEX,
            1.8, (255, 255, 255), 4)
ok_('...and a usual card\'s line is drawn at the panel\'s own size, untouched',
    np.array_equal(_usual[245:313], _plain[245:313]))

# --- where the payout a reading SHOWS came from -------------------------------
#
# payout_from, over the reads of one card as the loop meets them: off a card
# found above the box, then the box's own reads of the same card (the merge
# keeps the episode and the payout), a line with no payout, the same card
# again, a ⌖ read, and a different card. `kept` is carried between calls as
# the loop carries it.
#
# The line with no payout and the ⌖ read are made the way the loop makes them —
# through the accumulator, and straight off the parser — not written out by
# hand: what keeps them "drawn" is that neither carries an episode, and a
# hand-written dict with none says nothing about whether the real ones do.
_FB = [0.025, 0.44, 0.95, 0.48]
_nopay = SP.OfferAccumulator().add(_OP.parse('Pit.'))
_whole = _OP.parse('$14.48\n12 min (3.1 mi) away\n18 min (6.2 mi) trip\nAccept')
eq('a line with no payout comes out of the accumulator with no episode, and a ⌖ '
   'read (never merged) off the parser with none',
   (_nopay.get('pay'), 'episode' in _nopay, _whole.get('pay'), 'episode' in _whole),
   (None, False, 14.48, False))
ok_('...and the loop does not merge a ⌖ read',
    "parsed = out['parsed'] if whole else accumulator.add(out['parsed'])"
    in inspect.getsource(SP.main))
_seq = [('found read', {'cropFrom': 'found', 'crop': _FB}, {'pay': 14.48, 'episode': 3}),
        ('the box\'s read of it', {'cropFrom': 'drawn', 'crop': [0, 0.6, 1, 0.4]},
         {'pay': 14.48, 'episode': 3}),
        ('no payout', {'cropFrom': 'drawn'}, _nopay),
        ('the box again', {'cropFrom': 'drawn'}, {'pay': 14.48, 'episode': 3}),
        ('a ⌖ read', {'cropFrom': 'drawn'}, _whole),
        ('the box after it', {'cropFrom': 'drawn'}, {'pay': 14.48, 'episode': 3}),
        ('another card', {'cropFrom': 'drawn'}, {'pay': 9.40, 'episode': 4}),
        ('the first card back, a new episode', {'cropFrom': 'drawn'},
         {'pay': 14.48, 'episode': 5})]
_kept, _said = None, {}
for _n, _o, _p in _seq:
    _from, _box, _kept = SP.payout_from(_kept, _o, _p)
    _said[_n] = (_from, _box)
eq('a found card\'s payout is "found", outlined on the card found, through the box\'s '
   'reads of the same card, and again after a line with no payout or a ⌖ read',
   [_said[n] for n in ('found read', 'the box\'s read of it', 'the box again',
                       'the box after it')], [('found', _FB)] * 4)
eq('...and "drawn", with no outline, on a line with no payout and a ⌖ read',
   [_said[n] for n in ('no payout', 'a ⌖ read')], [('drawn', None)] * 2)
eq('...and on another card, and that card back as a new episode',
   [_said[n] for n in ('another card', 'the first card back, a new episode')],
   [('drawn', None)] * 2)

# Every reason the parser can refuse a card for has a label here.
#
# `rate` was added to doubt() and not to this panel, so a card the other two
# screens named as CHECK PAY AND TIME fell back to READ AGAIN in the car — the
# one screen where the driver cannot go and look it up.
#
# This read `inspect.getsource(_OP.doubt)` and took the `return` values out of
# it, which sees four of the six: `leg` and `screen` are decided in rate(),
# not in doubt(), and are assigned rather than returned. So the check written
# to make sure the next reason could not be forgotten could not see the next
# two reasons, and both of them were forgotten — the panel had no `leg` for as
# long as `leg` existed. A check that cannot fail for the case it names is
# worse than no check, because the sentence beside it is believed.
#
# `DOUBT_REASONS` is now the parser's own list, and `rpi/test_lint.py` holds
# THAT against what doubt() and rate() can actually produce, so the derivation
# is one step further back and covers both places a reason is decided.
import offer_parser as _OP                                     # noqa: E402
_reasons = set(_OP.DOUBT_REASONS)
ok_('the parser can refuse a card for %d reasons' % len(_reasons), len(_reasons) >= 6)
eq('...and the panel in the car has a name for every one',
   sorted(r for r in _reasons if r not in SP.DOUBT_LABELS), [])
eq('...and none it cannot be given',
   sorted(r for r in SP.DOUBT_LABELS if r not in _reasons), [])

# And the voice, which is the whole of what a driver gets while watching the
# road. "accept, three thousand five hundred an hour" was what this said.
# In the card's words and at the card's rounding (PLAN 3.5): CLOSE CALL is
# "close call", and the figure is the headline's own, one decimal under $100
# and whole dollars from there (live.html rateText), not a whole-dollar
# round of its own: "close. 20 an hour." was said over CLOSE CALL $19.6.
eq('an ordinary offer is priced', SP.spoken(_rate('go', 31.4)), 'accept. 31.4 an hour.')
eq('a close one in the card\'s words', SP.spoken(_rate('warn', 19.6)),
   'close call. 19.6 an hour.')
eq('a poor one too, its decimal said as the card draws it',
   SP.spoken(_rate('no', 8.0)), 'pass. 8.0 an hour.')
# The rounding is the panel's, tie and all. The figures are what node prints
# for live.html's rateText over each (toFixed(1) under 100, Math.round from
# there), on the perHour emit() sends, rounded to the cent first.
eq('the voice rounds as the card draws, ties upward as toFixed takes them',
   [SP.rate_said(x) for x in (19.25, 19.65, 0.05, 99.95, 99.96, 100.5, 101.5,
                               3548.49, -3.45, 19.649)],
   ['19.3', '19.6', '0.1', '100.0', '100.0', '101', '102', '3548', 'minus 3.5',
    '19.6'])
eq('a lost decimal point is named, not priced',
   SP.spoken(_rate('doubt', 3548.49, 'pay')), 'check the pay.')
eq('...and so is a misread time', SP.spoken(_rate('doubt', 90.0, 'time')),
   'check the time.')
eq('...and a misread distance', SP.spoken(_rate('doubt', 90.0, 'speed')),
   'check the distance.')
# The three the voice had no words for. It had pay, time and speed, so a card
# doubted for its RATE — the one reason that catches a decimal that slipped
# while staying inside SANE_PAY — was spoken as "read that again" here and as
# "check the pay and the time" by live.html, about the same card on the same
# rig. The voice is the whole of what a driver gets while looking at the road.
eq('...and a rate no card pays', SP.spoken(_rate('doubt', 900.0, 'rate')),
   'check the pay and the time.')
eq('...and a journey most of which did not read',
   SP.spoken(_rate('doubt', 220.8, 'leg')),
   'check the time, most of the trip did not read.')
eq('...and a screen that is not an offer at all',
   SP.spoken(_rate('doubt', 68.18, 'screen')), 'not an offer.')
eq('...leaving none of the parser\'s reasons unspoken',
   sorted(r for r in _reasons
          if SP.spoken(_rate('doubt', 90.0, r)) == 'read that again.'), [])
ok_('a doubt this build has no words for still says something',
    SP.spoken(_rate('doubt', 90.0, 'newer-reason')))
ok_('...and never says a number',
    '90' not in SP.spoken(_rate('doubt', 90.0, 'newer-reason')))

# --- a clock that has not been set ------------------------------------------
# A Pi 4 has no real-time clock: with no network it boots in 1970 and jumps
# forward whenever it first reaches an NTP server, which in a car may be minutes
# into a shift or never. That did not matter until a delivery card's duration
# started coming from "Deliver by 7:15 PM" minus the current time — where an
# hour of skew turns a 45-minute job into a 105-minute one, or into a deadline
# already passed that wraps to twenty-three hours, and the verdict looks exactly
# as confident either way.
eq('a clock still in 1970 is not used', SP.clock_minutes(0), None)
eq('...nor one an hour into 1970', SP.clock_minutes(3600), None)
ok_('...but a real one is', SP.clock_minutes() is not None)
ok_('...and reads as minutes since midnight',
    0 <= (SP.clock_minutes() or -1) < 24 * 60)

# The consequence, end to end: with no believable clock a delivery card has no
# duration, so it gets no verdict — which is the right answer for an offer whose
# length nothing here knows.
import offer_parser as OP2                                     # noqa: E402
_dd = OP2.parse('$41.11 Guaranteed 9.8 mi Deliver by 7:15 PM Pickup Papa Johns')
eq('a delivery card is complete on its own', _dd['complete'], True)
eq('...but unjudged without a clock',
   OP2.rate(_dd, {'target': 25, 'costPerMile': 0.3})['ready'], False)
eq('...and judged with one',
   OP2.rate(_dd, {'target': 25, 'costPerMile': 0.3,
                  'nowMinutes': 18 * 60 + 29})['ready'], True)
# A ride card states its own minutes and is unaffected either way.
_ride = OP2.parse('$16.05 3 min (1.1 mi) away 20 min (7.3 mi) trip')
eq('a ride card needs no clock',
   OP2.rate(_ride, {'target': 25, 'costPerMile': 0.3})['ready'], True)

# --- how often to look again at a card that is not changing -----------------
# The slow beat exists because a replacement offer does not move the motion
# gate, so the only way to notice one is to look. But a read is 1.4 seconds of
# a Pi 4, 91% of it inside tesseract, and one real recording spends seventy of
# those seconds re-reading a card that says the same thing every time.
#
# So the beat backs off while nothing changes. What must not break is the case
# it was written for: a reading that comes back different is looked at again at
# the fast beat, no matter how patient the loop had become.
A, B = ('$10.30', 31, 15.1), ('$8.75', 20, 6.1)

every, sig = SP.next_verify(SP.VERIFY_EVERY, None, A, True)
eq('the first sight of a card sets the fast beat', every, SP.VERIFY_EVERY)
eq('...and remembers what it said', sig, A)

every, sig = SP.next_verify(every, sig, A, True)
ok_('the same answer again earns a longer wait', every > SP.VERIFY_EVERY)
first_backoff = every
for _ in range(20):
    every, sig = SP.next_verify(every, sig, A, True)
eq('...but only up to a ceiling', every, SP.VERIFY_MAX)
ok_('...which is reached in a handful of reads, not one',
    first_backoff < SP.VERIFY_MAX)

# The whole point: patience is not paid for by the offer that replaces this one.
every, sig = SP.next_verify(every, sig, B, True)
eq('a different reading drops straight back to the fast beat',
   every, SP.VERIFY_EVERY)
eq('...and it is the new reading that is remembered', sig, B)

# An empty screen is not a card saying the same thing. Coming back to the fast
# beat here is what makes the next offer's first look prompt.
every, sig = SP.next_verify(SP.VERIFY_MAX, A, None, False)
eq('an empty screen resets the beat', every, SP.VERIFY_EVERY)
eq('...and forgets the card that was there', sig, None)
every, sig = SP.next_verify(every, sig, A, True)
eq('...so a card appearing is read at the fast beat', every, SP.VERIFY_EVERY)

# Worst case, stated as a number: how long a replacement offer can sit unread.
ok_('a stale verdict cannot outlive the ceiling', SP.VERIFY_MAX <= 15.0)
# Still a real saving over the fast beat — 2.4 reads' worth rather than the 4.8
# it was. The ratio moved because the ceiling is derived from what a read costs
# and the fast beat is not: the reader got twice as quick, so the ceiling came
# down to hold the same duty cycle and the beat it backs off *from* stayed put.
ok_('...and the ceiling is a real saving over the fast beat',
    SP.VERIFY_MAX >= SP.VERIFY_EVERY * 2)
# ...and how much of that ceiling is spent reading, which is now a measured
# number rather than an assumed one.
#
# This asserted "the ceiling spends about a tenth of the time reading",
# `0.08 <= READ_SECONDS / VERIFY_MAX <= 0.16`, and it passed because
# READ_SECONDS was 0.75 — a figure derived from a development machine's speedup
# that never arrived on the Pi. Measured over 272 real offers the median read is
# 1846ms, so the true share is 31%, not a tenth. The check was true about a
# constant and false about the rig.
#
# Stated as what it is. A third of the backed-off beat spent re-reading a card
# that is not changing is a real cost on a Pi that is also drawing a dashboard,
# and the lever is VERIFY_MAX — but raising it lets a REPLACEMENT card sit
# unread for longer, which is money, and that trade belongs to whoever drives
# the rig rather than to this file. The band is wide enough to hold the honest
# figure and tight enough to notice if it moves.
ok_('the ceiling spends between a fifth and half its time reading (%.0f%%)'
    % (100.0 * SP.READ_SECONDS / SP.VERIFY_MAX),
    0.20 <= SP.READ_SECONDS / SP.VERIFY_MAX <= 0.50)
# ...and the two read costs are the two things they claim to be, or the split
# between them is decoration.
ok_('a slow read is slower than a typical one',
    SP.READ_SECONDS_SLOW > SP.READ_SECONDS)
ok_('...and both are inside what the reader is allowed before it counts as stuck',
    SP.READ_SECONDS_SLOW < SP.READ_STUCK_S)

# --- the reader, on its own ------------------------------------------------
# The queue between the loop and the OCR. Checked apart from the loop because
# the interesting cases are the ones a camera cannot produce: a read that
# throws, a reader closed with work still inside it, a thread left behind.
import scan_pi as SPR                                          # noqa: E402
import threading as _threading                                 # noqa: E402


class StubScanner(object):
    """Stands in for the Scanner: records what it was asked, answers slowly."""

    def __init__(self, hold=0.0, blow_up=False):
        self.hold, self.blow_up = hold, blow_up
        self.seen = []
        self.settled = []

    def look_many(self, frames, now=None, geom=None):
        if self.hold:
            time.sleep(self.hold)
        if self.blow_up:
            raise RuntimeError('tesseract fell over')
        self.seen.append((list(frames), geom))
        return [{'parsed': {'pay': f}, 'dropped': 0, 'recovered': 0, 'rescued': 0} for f in frames]

    def settle(self, outs, geom=None):
        self.settled.append(outs)
        return outs


def wait_for(reader, tries=300):
    for _ in range(tries):
        done = reader.take()
        if done is not None:
            return done
        time.sleep(0.02)
    return None


for threaded in (False, True):
    how = 'beside the loop' if threaded else 'on the loop'
    stub = StubScanner()
    r = SPR.Reader(stub, threaded=threaded)
    ok_('%s: idle to begin with' % how, not r.busy)
    eq('%s: nothing to take yet' % how, r.take(), None)

    r.submit(['a', 'b'], 1.0, 'geom')
    ok_('%s: busy once handed work' % how, r.busy)
    done = wait_for(r)
    ok_('%s: the read comes back' % how, done is not None)
    eq('%s: ...with a reading per frame' % how, len(done['outs']), 2)
    eq('%s: ...against the geometry it was given' % how, stub.seen[0][1], 'geom')
    eq('%s: ...and the frames, for whoever wants the picture' % how,
       done['frames'], ['a', 'b'])
    eq('%s: ...folded back on this thread, once' % how, len(stub.settled), 1)
    ok_('%s: free again' % how, not r.busy)
    r.close()

    # A read that throws comes back as a result, not as an exception. The
    # engine is external, and a rig that dies on one bad frame costs the
    # supervisor's backoff and a minute of not scanning.
    boom = SPR.Reader(StubScanner(blow_up=True), threaded=threaded)
    boom.submit(['a'], 1.0, None)
    done = wait_for(boom)
    ok_('%s: a read that throws still comes back' % how, done is not None)
    ok_('%s: ...carrying the failure' % how, isinstance(done['error'], RuntimeError))
    eq('%s: ...and no reading' % how, done['outs'], None)
    ok_('%s: ...leaving the reader free for the next frame' % how, not boom.busy)
    boom.close()


class Stopped(StubScanner):
    """A read interrupted by Ctrl-C, or by the SIGTERM handler's SystemExit."""

    def __init__(self, how):
        StubScanner.__init__(self)
        self.how = how

    def look_many(self, frames, now=None, geom=None):
        raise self.how


# Those two are not failed reads and must not be reported as ones.
#
# Under --no-thread the read runs on the loop's own thread, and a read is over
# a second long, so a stop signal usually lands inside it. Swallowed, the log
# says "read failed: SystemExit" once, the rate limiter silences every one
# after it, and the rig keeps holding the camera until the supervisor gives up
# and SIGKILLs it — skipping the cleanup that handler exists to run. Ctrl-C
# does nothing at all, silently, which is worse.
for how in (KeyboardInterrupt, SystemExit):
    name = how.__name__
    inline = SPR.Reader(Stopped(how()), threaded=False)
    got = 'swallowed'
    try:
        inline.submit(['a'], 1.0, None)
    except how:
        got = 'raised'
    eq('on the loop, %s is a stop and not a read failure' % name, got, 'raised')
    inline.close()

    # On the reader thread there is nothing above it to unwind to, and letting
    # it out would kill the reader — leaving the rig alive and never reading
    # again, which is the worst failure this project has.
    off = SPR.Reader(Stopped(how()), threaded=True)
    off.submit(['a'], 1.0, None)
    done = wait_for(off)
    ok_('...but beside the loop it is reported, not thrown', done is not None)
    ok_('...and the reader lives to read again', not off.busy)
    off.close()

# Closing waits for a read already in flight — that is deliberate, so nothing
# is still writing while the next process starts — but the wait is bounded, and
# the thread must be gone at the end of it. The rig is restarted on every crash,
# and a strand of leftover readers is how a Pi runs out of memory overnight.
before = _threading.active_count()
slow = SPR.Reader(StubScanner(hold=1.5), threaded=True)
slow.submit(['a'], 1.0, None)
time.sleep(0.1)
t0 = time.time()
slow.close()
spent = time.time() - t0
ok_('closing waits for the read in flight', spent > 1.0)
ok_('...but not indefinitely', spent < 3.5)
for _ in range(120):
    if _threading.active_count() <= before:
        break
    time.sleep(0.05)
eq('...and leaves no thread behind', _threading.active_count(), before)

# --- the live view does not stop while a card is being read -----------------
# The whole point of moving the read off the loop, stated as the property
# rather than as a number: how long the picture goes without a new frame must
# not depend on how long a read takes. A read is ~1.4s on a Pi 4, and the
# picture is what the driver is looking at to decide whether to press Accept.


class BlinkCam(FakeCam):
    """The card comes and goes, so the gate keeps firing."""

    def __init__(self, offer, empty, period=1.6):
        self.period = period
        FakeCam.__init__(self, offer, empty)

    def _show(self):
        t = time.time() - self.started
        self.frame = self.offer if (t % self.period) < self.period / 2 else self.empty
        self.frames += 1
        self.lores = self._lores(self.frame)


def worst_frame_gap(extra_argv, hold, seconds=9.0):
    """Longest gap between live-view frames, with a read forced to take `hold`."""
    import scan_pi as SP

    offer = TC.mount(TC.uberx_screen(), 1200)
    quad = PL.detect_screen_quad(offer)
    work = tempfile.mkdtemp()
    config = os.path.join(work, 'config.json')
    with open(config, 'w') as fh:
        json.dump({'quad': [[float(x), float(y)] for x, y in quad],
                   'cardHeight': 900,
                   'capture': {'width': CAP[0], 'height': CAP[1]},
                   'lensPosition': 10.0, 'exposureTime': 16667,
                   'settings': {'target': 25, 'band': 15, 'costPerMile': 0.30}}, fh)

    # Blinking, not a single appearance: the motion gate fires on the frame a
    # moving picture settles, so one appearance is one read, and one read lands
    # inside the warm-up and is not there to be measured.
    cam = BlinkCam(offer, TC.blank(), period=1.6)
    stamps = []
    real_start, real_snap = SP.start_camera, SP.write_snapshot
    real_sleep = time.sleep
    real_look, real_watch = PL.Scanner.look_many, SP.WATCH_PATHS
    empty = OP2.parse('')

    def slow_look(self, frames, now=None, geom=None):
        # A read of a known duration and nothing else. What is being measured
        # is the loop around it, so the OCR is exactly what must not run.
        real_sleep(hold)
        return [{'parsed': dict(empty), 'rate': OP2.rate(empty, {}), 'locked': False,
                 'text': '', 'clipped': False, 'dropped': 0, 'recovered': 0, 'rescued': 0,
                 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
                 'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
                for _ in frames]

    SP.start_camera = lambda *a, **k: cam
    SP.write_snapshot = lambda *a, **k: stamps.append(time.time())
    PL.Scanner.look_many = slow_look
    # "Someone is watching" goes stale after ten seconds, and what would then
    # be measured is the idle interval rather than the read.
    # `watching()` reads the list, because the scanner also honours the old
    # location while a web server one `git pull` behind is still writing there.
    watch_here = os.path.join(work, '.viewing')
    SP.WATCH_PATHS = [watch_here]
    stop = _threading.Event()

    def keep_watching():
        while not stop.is_set():
            open(watch_here, 'w').close()
            real_sleep(0.5)

    watcher = _threading.Thread(target=keep_watching, daemon=True)
    watcher.start()

    argv, deadline = sys.argv, time.time() + seconds
    sys.argv = ['scan_pi', '--config', config, '--json', '--no-journal',
                '--snapshot', os.path.join(work, 'live.jpg')] + list(extra_argv)

    def bounded(s):
        if time.time() > deadline:
            raise KeyboardInterrupt
        real_sleep(min(s, 0.01))

    time.sleep = bounded
    try:
        SP.main()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        time.sleep, sys.argv = real_sleep, argv
        SP.start_camera, SP.write_snapshot = real_start, real_snap
        PL.Scanner.look_many, SP.WATCH_PATHS = real_look, real_watch

    # The first stretch is camera setup and screen detection, which is not what
    # is being judged.
    if len(stamps) < 6:
        return None
    live = [t for t in stamps if t >= stamps[0] + 1.5]
    gaps = [b - a for a, b in zip(live, live[1:])]
    return max(gaps) if gaps else None


HOLD = 1.2
on_loop = worst_frame_gap(['--no-thread'], HOLD)
beside = worst_frame_gap([], HOLD)
if on_loop is None or beside is None:
    print('the live-view timing run produced too few frames — skipping those checks')
else:
    ok_('a read on the loop stops the live view for as long as it takes',
        on_loop > HOLD * 0.8)
    ok_('...and a read beside it does not stop the picture at all',
        beside < HOLD * 0.35)
    ok_('...by a wide margin, not a whisker', beside * 3 < on_loop)

import scan_pi as SP2                                          # noqa: E402
RESAMPLE_SETTLE = 5.0

# --- the loop says it is alive, whether or not it has anything to report -----
# The driving page decides the scanner has stopped when it has heard nothing for
# STALE_MS. It used to infer that from readings, and neither half of the
# reasoning held: a still picture moves the motion gate not at all, so between
# offers there can be minutes with no read; and a card sitting unchanged has its
# verify beat back off to VERIFY_MAX, so with a read on the end of it the silence
# exceeds twelve seconds. The page would dim the verdict and say the rig had
# stopped at the moment the driver was reading it to decide.


def drive(extra_argv, seconds, look=None, appear_at=0.4):
    """Run the real main() over a fake camera. Returns when every message came.

    `look` stands in for the OCR so a run can be about the loop rather than
    about tesseract. Returns (message times, read times) in seconds.
    """
    import scan_pi as SP

    offer = TC.mount(TC.uberx_screen(), 1200)
    quad = PL.detect_screen_quad(offer)
    work = tempfile.mkdtemp()
    config = os.path.join(work, 'config.json')
    with open(config, 'w') as fh:
        json.dump({'quad': [[float(x), float(y)] for x, y in quad],
                   'cardHeight': 900,
                   'capture': {'width': CAP[0], 'height': CAP[1]},
                   'lensPosition': 10.0, 'exposureTime': 16667,
                   'settings': {'target': 25, 'band': 15, 'costPerMile': 0.30}}, fh)

    cam = FakeCam(offer, TC.blank(), appear_at=appear_at, vanish_at=10_000.0)
    said, reads = [], []
    real_start, real_emit, real_alive = SP.start_camera, SP.emit, SP.emit_alive
    real_sleep = time.sleep
    real_look = PL.Scanner.look_many

    SP.start_camera = lambda *a, **k: cam
    SP.emit = lambda *a, **k: (said.append(time.time()), reads.append(time.time()))
    SP.emit_alive = lambda **kw: said.append(time.time())
    if look is not None:
        PL.Scanner.look_many = look

    argv, deadline = sys.argv, time.time() + seconds
    sys.argv = ['scan_pi', '--config', config, '--json', '--no-journal',
                '--snapshot', ''] + list(extra_argv)

    def bounded(s):
        if time.time() > deadline:
            raise KeyboardInterrupt
        real_sleep(min(s, 0.01))

    time.sleep = bounded
    try:
        SP.main()
    except KeyboardInterrupt:
        pass
    finally:
        time.sleep, sys.argv = real_sleep, argv
        SP.start_camera, SP.emit, SP.emit_alive = real_start, real_emit, real_alive
        PL.Scanner.look_many = real_look
    return said, reads


def one_plain_leg(self, frames, now=None, geom=None):
    """A card with a payout and a single leg that is not a total.

    Never `whole`, so the resample burst's stopping condition is never met —
    which is the shape that used to pin the reader at two reads a second for as
    long as the card was on the screen. Eight of the owner's 245 rows are it.
    """
    parsed = OP2.parse('$16.05 20 min (7.3 mi) trip')
    return [{'parsed': dict(parsed), 'rate': OP2.rate(parsed, {'target': 25}),
             'locked': True, 'text': '', 'clipped': False, 'dropped': 0,
             'recovered': 0, 'rescued': 0, 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


# Judged on a blank screen, which is where the rig spends most of a shift and
# where the old reasoning fails hardest: a still picture moves the motion gate
# not at all, so there are no reads to infer life from and the silence is
# unbounded. The card never appears in this run.
QUIET_RUN = 9.0
quiet_said, _ = drive([], QUIET_RUN, appear_at=10_000.0)

# Asserted, not guarded. Producing almost nothing over nine seconds of blank
# screen IS the fault, so a run that is too short to measure must fail here
# rather than skip — which is what it did the first time this was written, and
# a check that goes quiet exactly when the thing it watches does is no check.
ok_('a rig with nothing to report still reports',
    len(quiet_said) >= int(QUIET_RUN / SP2.ALIVE_EVERY))
if len(quiet_said) >= 2:
    quiet = max(b - a for a, b in zip(quiet_said, quiet_said[1:]))
    ok_('...and is never silent for as long as the page waits', quiet * 1000 < 12000)
    ok_('...keeping its own beat rather than the reader\'s',
        quiet < SP2.ALIVE_EVERY * 2)

said, reads = drive([], 9.0, look=one_plain_leg)
if len(said) < 3:
    print('the resample run produced too little to judge — skipping those checks')
else:

    # The constants have to be checked against each other, not just observed:
    # the page's patience must clear a full verify beat plus the read on the end
    # of it, or the fix above is one slow read away from coming back.
    ok_('the heartbeat is well inside the page\'s patience',
        SP2.ALIVE_EVERY * 2 < PAGE_STALE / 1000.0)
    # ...and the two clocks still have to be separate. A heartbeat proves the
    # loop is turning; it proves nothing about the verdict on screen, which is
    # why a rig whose every read was failing went on showing the last ACCEPT.
    # That argument does not depend on which of the two windows is wider.
    ok_('...and a heartbeat is not a verdict',
        SP2.ALIVE_EVERY < SP2.VERIFY_MAX)

    # --- and the burst is armed once per card, not once per read ------------
    # Each read inside the resample burst used to push its end four seconds
    # further out, so a card that never reads whole held the reader at one read
    # every half second for as long as it was on screen — the opposite of what
    # the verify beat's backoff is for, and it won, because it is checked first.
    early = [t for t in reads if t <= reads[0] + RESAMPLE_SETTLE]
    settled = [t for t in reads if t > reads[0] + RESAMPLE_SETTLE]

    # Counts, not a rate. This was a rate — reads per second over the stretch
    # after the burst — and it could not work, for a reason the numbers say
    # plainly: measured over three runs the drive produces 12 reads of which
    # exactly ONE lands after the settle mark. A rate computed from one read is
    # not a rate; it is the question "did that read land more than 0.83s after
    # the mark", and the answer moves with how busy the machine is. Under a
    # loaded suite the drive stalls, the last read lands earlier, `span` shrinks
    # and the rate goes UP through the threshold. Measured: this failed once in
    # four runs under load, at HEAD, with nothing wrong.
    #
    # A check that fires when nothing is wrong is worse than no check, because
    # it teaches whoever reads it to skip the line.
    #
    # The fault it exists for is a SHAPE: each read inside the burst used to
    # push the burst's end four seconds further out, so a card that never reads
    # whole was re-read every half second for as long as it sat on screen. With
    # that bug the reads spread evenly across the drive; without it they bunch
    # at the front and stop. That is a ratio of two counts, which no amount of
    # load can move, and it is what is asked here.
    ok_('the drive produced a burst to judge at all (%d reads)' % len(reads),
        len(reads) >= 6)
    ok_('...and ran long enough to have an after (%d early, %d settled)'
        % (len(early), len(settled)), len(settled) >= 1)
    ok_('a card that never reads whole stops being re-read every half second '
        '(%d of %d reads came after the burst)' % (len(settled), len(reads)),
        len(settled) * 4 <= len(early))

# --- a heartbeat is not a reading -----------------------------------------
# The loop says "still here" every four seconds so the page can tell a rig that
# is turning from one that has stopped. What it must NOT do is vouch for the
# verdict on screen: when every read is failing — a degenerate quad, a tesseract
# that died, a full disk — the loop keeps turning and keeps beating, and a page
# that measures verdict freshness on "any message" would hold the last ACCEPT at
# full strength over whatever card is actually in the mount. Measured before the
# fix: 50 reads attempted, 2 verdicts, 50 heartbeats, and nothing on screen
# admitting it.


def failing_look(self, frames, now=None, geom=None):
    raise RuntimeError('tesseract failed: degenerate quad')


beat_said, beat_reads = drive([], 9.0, look=failing_look)
ok_('a rig whose reads all fail still says it is alive', len(beat_said) >= 2)
eq('...but reports no verdict at all', len(beat_reads), 0)

# The page keys verdict freshness on READ_STALE_MS and liveness on STALE_MS, so
# the two constants have to leave room for a healthy verdict beat.
ok_('the page states how long a verdict stays fresh', PAGE_READ_STALE is not None)
ok_('...and how long the scanner may be quiet', PAGE_STALE is not None)

# The healthy worst case, from the scanner's own constants: a full backed-off
# beat with a read on the end of it.
#
# A SLOW read, not a typical one. This used READ_SECONDS, which is now the
# median — and a median is the wrong statistic for a bound, because one read in
# two is slower than it. The failure being guarded against here is the page
# dimming a verdict that is perfectly good, and it happens on the slow reads:
# measured over 272 real offers, p90 is 3657ms against the 750ms this arithmetic
# used to assume, and the worst was 5915ms.
healthy = SP2.VERIFY_MAX + SP2.READ_SECONDS_SLOW
ok_('the verdict window clears a full verify beat and the read on the end of it',
    healthy < PAGE_READ_STALE / 1000.0)
# ...and is not so much larger that a stopped rig looks alive for a shift.
#
# A band, not a ceiling: a window under about 1.5x the healthy gap dims a
# working rig on a loaded Pi, and one over about 2.5x lets a stopped one look
# live for twice as long as it has to. The first version of this check used 3x
# and let the old 20s value through by a quarter of a second, which is a bound
# that passes rather than a bound that holds.
ok_('...with enough slack for a loaded Pi',
    PAGE_READ_STALE / 1000.0 > healthy * 1.5)
ok_('...without being wider than the fault it has to catch',
    PAGE_READ_STALE / 1000.0 < healthy * 2.5)
ok_('the heartbeat window clears a heartbeat, several times over',
    SP2.ALIVE_EVERY * 2 < PAGE_STALE / 1000.0)

# --- counting what went past ------------------------------------------------
# The one thing a journal can never contain is what is not in it. This is the
# nearest honest thing to a miss rate: a read that found a payout proves a card
# was in front of the camera, and an episode that ends with no row written is
# one the rig watched go past. It is a floor — an offer the reader never saw at
# all is invisible to this too — and everything that displays it says so.


def payout_only(self, frames, now=None, geom=None):
    """A payout, and a journey that never reads.

    rate() refuses an incomplete reading, so a card like this can never reach
    the journal however many times it is read. That is the miss this counter
    exists to surface, and it is unreachable through the camera: no rendering
    of a real card produces a payout with no journey for its whole life.
    """
    p = OP2.parse('$16.05')
    return [{'parsed': dict(p), 'rate': OP2.rate(p, {}), 'locked': True,
             'text': '$16.05', 'clipped': False, 'dropped': 0, 'recovered': 0, 'rescued': 0,
             'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


def _tally(rows):
    seen = [r for r in rows if r.get('kind') == 'seen']
    offers = [r for r in rows if not r.get('kind')]
    return (sum(r.get('saw') or 0 for r in seen),
            sum(r.get('kept') or 0 for r in seen), len(offers))


def tally_over(look, seconds=22.0, until=None):
    """Run the loop with a blinking card and add up what it says it saw."""
    import scan_pi as SP
    real_every = SP.HEALTH_EVERY
    SP.HEALTH_EVERY = 3.0                  # so a short run reports at all
    try:
        rows = run(TC.uberx_screen(), seconds=seconds, appear_at=0.4,
                   vanish_at=10_000.0, look=look, until=until)['rows']
    finally:
        SP.HEALTH_EVERY = real_every
    return _tally(rows)


def _then(pred, tail):
    """An `until` that ends the run `tail` seconds after pred(state) first holds:
    for a check that something happened and then nothing more did, which a run
    stopped on the instant cannot see."""
    first = []

    def until(st):
        if not first:
            if not pred(st):
                return False
            first.append(time.time())
        return time.time() - first[0] >= tail
    return until


# Until the tallies say the card was seen, kept as often as seen, and is in the
# journal: the final state, which a fixed 22 s spent waiting past.
saw, kept, offers = tally_over(None, until=lambda st: (
    lambda t: t[0] >= 1 and t[1] == t[0] and t[2] >= 1)(_tally(st['written'])))
ok_('a card that reads is counted as seen', saw >= 1)
eq('...and as kept', kept, saw)
ok_('...and really did reach the journal', offers >= 1)

# ...and the payout that never becomes one, until it has been seen and one more
# health window (HEALTH_EVERY, 3 s here) has gone by without its being kept.
saw, kept, offers = tally_over(payout_only, until=_then(
    lambda st: _tally(st['written'])[0] >= 1, 3.5))
ok_('a payout that never becomes an offer is counted as seen', saw >= 1)
eq('...and not as kept', kept, 0)
eq('...which is the truth: nothing was written', offers, 0)

# A tally must not look like an offer to anything that reads offers. It carries
# a `kind`, which an offer never does — that one distinction is what lets the
# web side and the scanner write one file without either knowing about the
# other's rows, and a new kind has to keep it.
_mixed = run(TC.uberx_screen(), seconds=8.0, appear_at=0.4,
             vanish_at=10_000.0,
             until=lambda st: any(not r.get('kind') for r in st['written']))['rows']
ok_('every row is either an offer or a kind, never both',
    all(bool(r.get('kind')) != ('pay' in r) for r in _mixed))
ok_('...and a tally carries the pair the sync keys on',
    all(r.get('id') and r.get('seq') for r in _mixed if r.get('kind') == 'seen'))

# --- a window whose only news is that a card reached the journal -------------
#
# `saw` goes up on the first read that finds a payout and `kept` on the read
# that lands the row. They are different moments — on the owner's own week 104
# of 1,166 offers have at least one read between the two, median 3 and max 7,
# which at a 1.85s read is three to thirteen seconds — so a health boundary can
# fall in the gap and split one card across two windows. The row was written
# only when the window had a `saw`, so the second window's `kept` was dropped;
# server.js sums both over the rows that exist, so a 1 and a 0 became "1 offer
# is missing from everything above" on the offers page, about a card sitting in
# the journal. The figure whose whole job is to say what the file is missing,
# reporting a miss against a file that is complete.
eq('a window that saw a card is worth recording',
   SP.worth_recording({'saw': 1, 'kept': 1}), True)
eq('...and one that saw one and lost it', SP.worth_recording({'saw': 1, 'kept': 0}),
   True)
eq('...and one whose only news is that a card was recorded',
   SP.worth_recording({'saw': 0, 'kept': 1}), True)
# The reason the gate exists at all, which must survive the widening: a quiet
# two minutes with the phone out of the mount is not evidence about anything
# and would bury the windows that are.
eq('...while a window with neither is not',
   SP.worth_recording({'saw': 0, 'kept': 0, 'reads': 40}), False)
eq('...and nor is no window at all', SP.worth_recording(None), False)
# ...and the log line on the machine, which was gated the same way and so said
# nothing about that window either.
_split = SP.Health()
_split.reset(0.0)
_split.kept = 1
_split.add({'ms': {'total': 40}, 'clipped': False}, {'pay': 16.05, 'complete': True})
_lines = []
_real_log = SP.log
try:
    SP.log = lambda m: _lines.append(m)
    _split.report(SP.HEALTH_EVERY + 1.0, None,
                  type('AScanner', (), {'crop_box': None})())
finally:
    SP.log = _real_log
ok_('the health line says a card was recorded in that window (%r)'
    % (_lines[:1] or [''])[0][:90],
    any('1 recorded' in m for m in _lines))
ok_('...and says where the card came from, since this window did not see it',
    any('first seen before this window' in m for m in _lines))

# --- a fault that comes back is said again --------------------------------
# The read-failure log is rate limited by message, and it never cleared that
# message on a good read — so a fault that recurred an hour later matched the
# suppressed one and was silent for the rest of the shift. A disk that filled,
# was emptied and filled again would say so exactly once, in the morning.
SPR._read_error = None
SPR._read_failed(RuntimeError('disk full'))
SPR._read_failed(RuntimeError('disk full'))
eq('the same fault twice running is remembered once',
   SPR._read_error, 'RuntimeError: disk full')
SPR._read_ok()
eq('a good read forgets it', SPR._read_error, None)
SPR._read_failed(RuntimeError('disk full'))
eq('...so its return is reported rather than suppressed',
   SPR._read_error, 'RuntimeError: disk full')

# --- and the health line still speaks when every read is failing -----------
# The guard was `not self.reads`, which is exactly true when the reader is
# broken: the two-minute summary went quiet at the moment it had the most to
# say, and the log's last word was one suppressed failure line.
said = []
real_log = SPR.log
SPR.log = lambda m: said.append(m)
try:
    h = SPR.Health()
    h.reset(0.0)
    h.failed = 12
    h.report(SPR.HEALTH_EVERY + 1, None, None)
finally:
    SPR.log = real_log
ok_('a health line appears even with no successful read', len(said) == 1)
ok_('...and says every read failed', 'ALL FAILED' in (said[0] if said else ''))
ok_('...and how many', '12' in (said[0] if said else ''))

# --- a picture that never settles is still exposed for ----------------------
# This is the trap that used to close on a shift, and it closed because the two
# halves of it were written months apart and never read together.
#
# The exposure control was gated on `scanner.settled`. Shortening the exposure
# is what a blown-out card provokes. On a 60Hz phone the rung below the
# calibrated one is half a dimming cycle, so the screen ripples — and a rippling
# screen never settles: measured against the real motion gate, 8333us on a 60Hz
# panel reads 75.2 where the settle threshold is 2.0. So the branch that would
# have given the exposure back never ran again, `should_read` never fired
# either, and one nudge of the phone's brightness slider ended the shift with
# the loop still saying "still here" every four seconds.
#
# Simulated end to end before the fix: at twice the brightness the rig wedged
# after 19 seconds and managed one read in six minutes.
#
# Nothing in the exposure control ever needed a still picture. A percentile and
# a count of full-well pixels do not care whether the frame is moving.
def rippling(frame, n):
    """A screen beating against the shutter: bands that crawl between frames."""
    rows = np.arange(frame.shape[0], dtype=np.float32)
    wave = np.sin(rows / 3.0 + n * 1.7)[:, None, None] * 60.0
    return np.clip(frame.astype(np.float32) + wave, 0, 255).astype(np.uint8)


ripple_run = run(TC.uberx_screen(), seconds=30.0, spoil=rippling,
                 extra_argv=['--no-parallel'],
                 until=lambda st: False)
ripple_cam = ripple_run['cam']
gain_moves = [c for c in ripple_cam.controls if 'AnalogueGain' in c]
ok_('a rippling picture never settles — the fixture is doing its job',
    ripple_cam.frames > 50)
ok_('...and the exposure control still runs against it', len(gain_moves) >= 1)

# The same loop, on a picture that is both rippling and blown out: the state
# the rig used to lock itself into. What must not happen is that it sits there.
def blown_and_rippling(frame, n):
    return rippling(np.clip(frame.astype(np.float32) * 3.0, 0, 255).astype(np.uint8), n)


stuck_run = run(TC.uberx_screen(), seconds=30.0, spoil=blown_and_rippling,
                extra_argv=['--no-parallel'], until=lambda st: False)
moves = [c for c in stuck_run['cam'].controls if 'AnalogueGain' in c or 'ExposureTime' in c]
ok_('a blown, rippling picture is still acted on', len(moves) >= 2)
gains = [c['AnalogueGain'] for c in stuck_run['cam'].controls if 'AnalogueGain' in c]
ok_('...and the gain comes down rather than staying put',
    gains and min(gains) < 1.5)


# --- ...and only onto rungs this screen measured quiet ----------------------
# With a measured ladder that has nothing below the calibrated exposure — which
# is the truthful answer for a 60Hz phone — the rig may not shorten at all. The
# card stays a little bright, the screen does not ripple, and the driver is told
# the one thing that fixes it.
sixty = run(TC.uberx_screen(), seconds=30.0,
            spoil=lambda f, n: np.clip(f.astype(np.float32) * 3.0, 0, 255).astype(np.uint8),
            extra_argv=['--no-parallel'], until=lambda st: False,
            config_extra={'exposureLadder': [16667]})
exposures = [c['ExposureTime'] for c in sixty['cam'].controls if 'ExposureTime' in c]
ok_('a measured ladder with nothing shorter never shortens the exposure',
    all(e >= 16667 for e in exposures))

# --- which picture the live view is asking for -----------------------------
#
# One file carries both facts, because they expire together: a view nobody has
# asked for in ten seconds is not being watched, and there is no mode to honour.
# Getting that wrong in the safe direction costs a stale picture; getting it
# wrong the other way has the scanner buying a sensor frame ten times a second
# for a browser tab that was closed an hour ago.
watch = os.path.join(tempfile.mkdtemp(), '.viewing')
real_watch = SP.WATCH_PATHS
SP.WATCH_PATHS = [watch]
try:
    def asked_for(text, age=0.0):
        """Write the file as the server would, optionally already stale."""
        SP._watch_cache = (None, SP.VIEW_SCENE)     # a fresh process, not a cache hit
        with open(watch, 'w') as fh:
            fh.write(text)
        if age:
            os.utime(watch, (time.time() - age, time.time() - age))
        return SP.watching()

    eq('no file at all is nobody watching', SP.watching(), (False, SP.VIEW_SCENE))
    eq('the scene, asked for', asked_for('scene\n'), (True, SP.VIEW_SCENE))
    eq('the phone, asked for', asked_for('screen\n'), (True, SP.VIEW_SCREEN))
    # An older web side wrote this file empty. It must not read as a request for
    # the expensive picture.
    eq('an empty file is the view that has always been there',
       asked_for(''), (True, SP.VIEW_SCENE))
    eq('...and so is a word this side does not know',
       asked_for('holographic\n'), (True, SP.VIEW_SCENE))
    # A half-written file is reachable: the server truncates and rewrites in
    # place while this side may be reading.
    eq('...and so is half of one', asked_for('scr'), (True, SP.VIEW_SCENE))
    # The window is what makes the mode expire with the person watching.
    eq('a request nobody has renewed stops being one',
       asked_for('screen\n', age=SP.WATCH_WINDOW + 1), (False, SP.VIEW_SCENE))

    # Read once per camera frame, so up to thirty times a second, off the card.
    # The contents are cached against the mtime; a changed mtime must still be
    # picked up or switching views would never take effect.
    asked_for('screen\n')
    opened = []
    real_open = SP.open if hasattr(SP, 'open') else open
    import builtins
    real_builtin_open = builtins.open

    def counting_open(*a, **k):
        if a and a[0] == watch:
            opened.append(a[0])
        return real_builtin_open(*a, **k)

    builtins.open = counting_open
    try:
        for _ in range(20):
            SP.watching()
        eq('twenty looks at an unchanged file read it none', len(opened), 0)
        with open(watch, 'w') as fh:
            fh.write('scene\n')
        os.utime(watch, (time.time() + 0.01, time.time() + 0.01))
        eq('...and a changed one is picked up', SP.watching(), (True, SP.VIEW_SCENE))
    finally:
        builtins.open = real_builtin_open

    # The rate follows the view, because the phone view buys a sensor frame.
    eq('nobody watching is the idle tick',
       SP.snapshot_interval(SP.VIEW_SCENE, False), SP.SNAPSHOT_IDLE)
    eq('...whichever view was last asked for',
       SP.snapshot_interval(SP.VIEW_SCREEN, False), SP.SNAPSHOT_IDLE)
    eq('the scene runs fast', SP.snapshot_interval(SP.VIEW_SCENE, True), SP.SNAPSHOT_FAST)
    eq('the phone view runs slower, and pays for the sensor frame with it',
       SP.snapshot_interval(SP.VIEW_SCREEN, True), SP.SNAPSHOT_SCREEN)
    ok_('...which is slower, or it is not paying for anything',
        SP.SNAPSHOT_SCREEN > SP.SNAPSHOT_FAST)
finally:
    SP.WATCH_PATHS = real_watch


# --- and what gets written -------------------------------------------------
shot_dir = tempfile.mkdtemp()
shot = os.path.join(shot_dir, 'live.jpg')
big = np.full((1748, 2328, 3), 30, np.uint8)
big[300:1500, 700:1400] = 210
phone = np.float32([[700, 300], [1400, 300], [1400, 1500], [700, 1500]])
cfg_min = {'quad': phone.tolist(), 'cardHeight': 900}

SP.write_snapshot(big, cfg_min, shot, quad=phone, roi=None, view=SP.VIEW_SCENE)
scene_img = cv2.imread(shot)
eq('the scene view is the width it has always been', scene_img.shape[1], SP.SNAPSHOT_WIDTH)

SP.write_snapshot(big, cfg_min, shot, quad=phone, roi=None, view=SP.VIEW_SCREEN)
phone_img = cv2.imread(shot)
eq('the phone view is the height asked for', phone_img.shape[0], SP.SCREEN_HEIGHT)
ok_('...800 or more: under that the card\'s small print goes first, and this picture '
    'is how the driver reads the phone', SP.SCREEN_HEIGHT >= 800)
ok_('...and holds a great deal more of the phone than the scene did',
    phone_img.shape[0] * phone_img.shape[1] > 8 * scene_img.shape[0] * scene_img.shape[1]
    * ((1400 - 700) * (1500 - 300)) / float(2328 * 1748))

# The card found above the drawn card box whose payout the panel shows is
# outlined in amber in either view — the phone view as well as the scene,
# since the phone view is the one a driver checking the payout is looking at.
# Its own check: with the outline taken out of the phone view,
# rpi/test_loop.py, which looks at the scene view, stayed green.
def _amber_px(img, box=None):
    """Amber pixels in `img`, or — given a box — (along its outline, anywhere)."""
    b, g, r = [img[..., i].astype(int) for i in range(3)]
    hit = (r > 200) & (g > 120) & (g < 220) & (b < 90)
    if box is None:
        return int(np.count_nonzero(hit))
    h, w = hit.shape
    x0, y0 = int(box[0] * w), int(box[1] * h)
    x1, y1 = int((box[0] + box[2]) * w), int((box[1] + box[3]) * h)
    ring = np.zeros_like(hit)
    ring[max(0, y0 - 4):y1 + 5, max(0, x0 - 4):x1 + 5] = True
    ring[y0 + 5:y1 - 4, x0 + 5:x1 - 4] = False
    return int(np.count_nonzero(hit & ring)), int(np.count_nonzero(hit))


_fbox = [0.03, 0.40, 0.94, 0.52]
SP.write_snapshot(big, cfg_min, shot, quad=phone, roi=None, view=SP.VIEW_SCREEN, found=_fbox)
_fimg = cv2.imread(shot)
_on, _all = _amber_px(_fimg, _fbox)
# Its perimeter in the picture's pixels, at least once round.
_round = 2 * (_fbox[2] * _fimg.shape[1] + _fbox[3] * _fimg.shape[0])
ok_('the phone view outlines a card found above the box in amber, all the way '
    'round it and nowhere else (%d amber pixels on its outline of %d, perimeter %d)'
    % (_on, _all, _round), _on >= _round and _on >= 0.95 * _all)
SP.write_snapshot(big, cfg_min, shot, quad=phone, roi=None, view=SP.VIEW_SCREEN)
eq('...and none without one', _amber_px(cv2.imread(shot)), 0)
SP.write_snapshot(big, cfg_min, shot, quad=phone, roi=None, view=SP.VIEW_SCENE, found=_fbox)
ok_('...as the scene view does (%d amber pixels)' % _amber_px(cv2.imread(shot)),
    _amber_px(cv2.imread(shot)) > 100)

# No corners is the case this has to survive rather than the case it is for:
# the phone out of frame, the mount knocked, the outline sitting on a
# reflection. Falling back to the scene shows the driver which of those it is.
SP.write_snapshot(big, cfg_min, shot, quad=phone - np.float32([9000, 0]), roi=None,
                  view=SP.VIEW_SCREEN)
eq('corners that have wandered off the frame fall back to the scene',
   cv2.imread(shot).shape[1], SP.SNAPSHOT_WIDTH)
# ...including when they came from the stored calibration rather than the
# tracker, which is the shape this takes when a rig is started with the phone
# not yet in the mount.
SP.write_snapshot(big, {'quad': (phone + np.float32([0, 9000])).tolist(),
                        'cardHeight': 900},
                  shot, quad=None, roi=None, view=SP.VIEW_SCREEN)
eq('...and so does a stored one that no longer points at anything',
   cv2.imread(shot).shape[1], SP.SNAPSHOT_WIDTH)
# It is a picture to read, so it is not written at the quality of a thumbnail.
ok_('the phone view is encoded for reading, not for glancing',
    SP.SCREEN_QUALITY > SP.SNAPSHOT_QUALITY)

# --- the rate the live view is actually published at ------------------------
#
# The snapshot is due-checked once per camera frame and nowhere else, so the
# only rates it can produce are the camera's divided by whole numbers: 30, 15,
# 10, 7.5 on the binned sensor. That is fine. What was not fine is which of
# them a request landed on.
#
# The check was a strict `elapsed > period`, and the frame that arrives exactly
# on the deadline is a hair early, so it was skipped and the next one — a whole
# camera frame late — was taken instead. Every rate therefore rounded *down* to
# the next achievable one: 15 asked for delivered 10.6, and 18, 20, 24 and 25
# all delivered 15.1, which made the flag close to meaningless above 15 and the
# default a third short of its own label.
#
# Simulated rather than driven through the loop, because what is being checked
# is the arithmetic of the due test and a real camera would only add jitter to
# it. The loop's own version of this is the frame-gap measurement above.
# --- the loop says a card is under the reader, before the verdict -----------
#
# A read is about 1.4 seconds on a Pi 4 and the dashboard spent every one of
# them saying WAITING FOR AN OFFER, which is what it says when the phone is
# blank. This is the one message that fills that gap, and everything about it
# has to stay incapable of standing in for a verdict.
def said(fn):
    out = io.StringIO()
    real, sys.stdout = sys.stdout, out
    try:
        fn()
    finally:
        sys.stdout = real
    return json.loads(out.getvalue())


heard = said(SP.emit_reading)
eq('the loop says when a read starts', heard.get('reading'), True)
ok_('...and stamps it', isinstance(heard.get('at'), int) and heard['at'] > 0)
# The whole safety property, and the same one the heartbeat has: the page keys
# every verdict off `ready`, so a message without it is dropped before it can
# replace one. A "reading" that carried `ready` would blank the last verdict on
# every card the driver is still looking at.
ok_('...carrying no verdict', 'ready' not in heard)
ok_('...and no numbers to mistake for one',
    not [k for k in heard if k in ('perHour', 'grossPerHour', 'pay', 'state')])

# --- and which offer it just put on the record ------------------------------
#
# The one fact the rig cannot observe is the driver pressing Accept, and it must
# never press it — so "I took this" is information only the driver has, and
# until now recording it meant opening the offers page afterwards and finding
# the row. This is the message that lets the driving screen offer the button:
# the journal's own id for the card just written.
told = said(lambda: SP.emit_offer('1700000000-1245',
                                  {'pay': 12.45, 'minutes': 28.0},
                                  {'ready': True, 'perHour': 20.51,
                                   'cardMinutes': 28.0}))
eq('the loop names the offer it recorded', told['offer']['id'], '1700000000-1245')
eq('...with the payout, so the button can say which', told['offer']['pay'], 12.45)
eq('...and the minutes it was judged over', told['offer']['minutes'], 28.0)
# The same safety property the heartbeat has, for the same reason: the page
# keys every verdict off `ready`, so a message without it is dropped before it
# can replace one. An id arriving after a card has gone must not resurrect a
# verdict for it.
ok_('...carrying no verdict', 'ready' not in told)
# ...and the store's door DoorDash's stops card printed under the store's name,
# beside the name: server.js keeps this object as the card, and Map view
# searches the door for the pickup's pin. Invented store and street.
_door = said(lambda: SP.emit_offer('x', SP.OP.parse(
    '$7.70 incl. tips\n2 stops (2.4 mi) - 18 min\n& Lark Owl Grill\n'
    '2530 Kestrel Plains Road, Harrowen, 90666 GA\n& Customer dropoff'),
    {'ready': True, 'perHour': 20.0, 'cardMinutes': 18.0}))['offer']
eq('the offer carries the store\'s door off the card beside its name, and no dropoff',
   (_door.get('pickup'), _door.get('pickupLine'), _door.get('dropoff')),
   ('Lark Owl Grill', '2530 Kestrel Plains Road, Harrowen, GA 90666', None))
eq('...and a one-store card lists no stores beyond what pickupLine says',
   (_door.get('stores'), _door.get('dropoffs'), _door.get('dropoffOrders')), ([], 1, None))
# ...and on a two-store card (the owner's snaps of 31 Oct), every store with
# its own door in the card's order, and the card's dropoff shape: server.js
# keeps both onto the order at the Took, and Map view pins each store and
# routes through them. Invented stores and streets.
_two = said(lambda: SP.emit_offer('y', SP.OP.parse(
    '$14.10 incl. tips\n3 stops (8.7 mi) - 33 min\n& Lark Owl Pizza\n'
    '4410 Fernhill Road Northwest, ...\nff Maple Run Creamery\n'
    '2516 Quillon Street, Brookvale, 301...\n8 Customer dropoff\nDrop off 2 orders'),
    {'ready': True, 'perHour': 20.0, 'cardMinutes': 33.0}))['offer']
eq('a two-store card\'s offer carries every store with its door, in the card\'s order, '
   'one customer and two orders, and is not "many dropoffs"',
   (_two.get('stores'), _two.get('dropoffs'), _two.get('dropoffOrders'),
    _two.get('manyDropoffs'), _two.get('pickupLine')),
   ([{'name': 'Lark Owl Pizza', 'door': '4410 Fernhill Road Northwest'},
     {'name': 'Maple Run Creamery', 'door': '2516 Quillon Street, Brookvale'}], 1, 2, False,
    '4410 Fernhill Road Northwest'))
_many = SP.OP.parse('$21.35 incl. tips\n4 stops (15.0 mi) - 53 min\n@ Wren Shack\n'
                    '880 Wrenfield Highway, Brookvale, 90799 GA\n@ Lark Owl Burgers\n'
                    '912 Wrenfield Highway, Brookvale, 90799 GA\n83 Multiple dropoffs (2 stops)')
eq('..."Multiple dropoffs (2 stops)" is two dropoffs, and many off the count alone',
   (_many['dropoffs'], SP.says_many_dropoffs({'dropoffs': 2}), SP.says_many_dropoffs({}),
    SP.says_many_dropoffs(dict(_many, text='$21.35'))), (2, True, False, True))
eq('...and stores_of gives nothing where the doors are not beside the places',
   (SP.stores_of({'places': ['A', 'B'], 'placeDoors': ['1 A Rd']}),
    SP.stores_of({'places': ['A'], 'placeDoors': []}), SP.stores_of({})), ([], [], []))
ok_('...and no state to be mistaken for one',
    not [k for k in told if k in ('state', 'doubt', 'grossPerHour')])

# ...but the two fields that say whether a verdict may be stated AT ALL do ride
# along, inside the offer and not beside it.
#
# server.js builds the pairing row and the order in the car out of this object
# and hands both to Advice.stack. Without these it judged them blind: a card
# whose pay read as $1184 got a green "+ $1791-$3580/hr with the one you have"
# under a headline already blanked to "--", and that went into the journal as
# what the panel advised.
doubted = said(lambda: SP.emit_offer('x', {'pay': 1184.0, 'minutes': 20.0},
                                     {'ready': True, 'perHour': 3552.0,
                                      'cardMinutes': 20.0, 'doubt': 'pay'}))
eq('the offer says which figure the reading doubted',
   doubted['offer']['doubt'], 'pay')
eq('...and a sound one says none', told['offer']['doubt'], None)
# `uncosted` was in no payload this file sends. live.html has had
# `if (r.uncosted)` since the cap was written - "No distance on the card - rate
# is a ceiling" - and it had never once fired in the car, because the key was
# never on the wire. 788 of this driver's 3,065 recorded offers were rated with
# no running cost taken off, and 188 of those clear the $25 target on the gross
# figure: every one an amber with no reason on the screen.
ceiling = said(lambda: SP.emit_offer('x', {'pay': 18.77, 'minutes': 25.0},
                                     {'ready': True, 'perHour': 45.0,
                                      'cardMinutes': 25.0, 'uncosted': True}))
eq('the offer says when nothing could be charged for the miles',
   ceiling['offer']['uncosted'], True)
eq('...and says so plainly when something was', told['offer']['uncosted'], False)
# ...and the verdict this card got, inside the offer. ⌖ Dropoff asks for a
# press only on a card that is not a PASS, and the reading beside this line is
# not a safe place to read that from: once the card leaves the phone the latest
# reading is an `empty` one. 400 of the 457 cards that lit the ask on the real
# week were PASS.
passed = said(lambda: SP.emit_offer('x', {'pay': 3.55, 'minutes': 20.0,
                                          'endRefused': True},
                                    {'ready': True, 'perHour': 8.4,
                                     'cardMinutes': 20.0, 'state': 'no'}))
eq('the offer carries the verdict its own card got', passed['offer'].get('state'), 'no')
ok_('...inside the offer, still with no `ready` beside it', 'ready' not in passed)

# The card's own minutes, not the billed ones. The button is named after what
# the driver saw on the phone; a figure with their pickup pad added would not
# match the card they are trying to remember.
padded = said(lambda: SP.emit_offer('x', {'pay': 12.45, 'minutes': 28.0},
                                    {'ready': True, 'perHour': 18.0,
                                     'cardMinutes': 28.0, 'minutes': 38.0}))
eq('the minutes are the card\'s, not the billed ones',
   padded['offer']['minutes'], 28.0)
# ...and the billed ones are the billed ones.
#
# This case was already staged here — a rate with `minutes` 38 against a card's
# 28 — and only the card's figure was ever asserted, so the field beside it was
# free to be wrong and was. `rate.get('billedMinutes', ...)` read a key rate()
# does not return, in either port, and took the fallback every time: the CARD's
# minutes published as the billed ones.
#
# server.js stores this as `holding.minutes`, which is `totalA` in Advice.stack
# — what a held job's pay is prorated over. On a Shop & Deliver card billing 95
# minutes and published as 45, twenty minutes in against a $10/20min offer, the
# pair came out $27.50/hr GO where the true denominator gives $16.01/hr PASS;
# past minute 45 the pair line disappeared for the rest of the shop.
eq('...and the billed minutes are the ones the rate was worked out over',
   padded['offer']['billedMinutes'], 38.0)
# A card with no duration at all — a delivery deadline — still has to publish
# something, and the fallback is the card's own figure rather than a crash.
bare = said(lambda: SP.emit_offer('x', {'pay': 9.0, 'minutes': 21.0},
                                  {'ready': False, 'state': 'empty'}))
eq('an unrated card falls back to what it printed',
   bare['offer']['billedMinutes'], 21.0)

# --- where the car was, and the card's own yardstick, on the offer line -------
#
# A fix as gps.Phone hands it out: judged on the way out. Harrowen Square, a
# public place, at the owner's receiver's indoor figure.
_where = {'lat': 33.952612345, 'lon': -44.549912345, 'ageSeconds': 1.24,
          'mode': 3, 'err': 27.8, 'ok': True, 'why': None, 'source': 'gpsd'}
_card = {'pay': 7.09, 'minutes': 23.0, 'miles': 7.6, 'hasTotal': True,
         'legs': 1, 'toPickupMiles': None, 'milesUncertain': False,
         'milesCorrected': True,
         'scans': ['Q Early took + Order in progress\n$7.09\n23 min (76 mi) total'],
         'text': '$7.09\n23 min (7.6 mi) total'}
_rated = {'ready': True, 'perHour': 18.5, 'cardMinutes': 23.0, 'miles': 7.6,
          'state': 'no'}
placed = said(lambda: SP.emit_offer('x', _card, _rated, where=_where, whole=True))['offer']
eq('the offer line carries where the car was, as the journal writes it',
   [placed.get(k, 'absent') for k in SP.JR.FIX_FIELDS],
   [33.95261, -44.54991, 1.2, 27.8, 3, True, None])
eq('...the same seven fields the row is built with',
   {k: placed.get(k, 'absent') for k in SP.JR.FIX_FIELDS}, SP.JR.fix_fields(_where))
eq('...and the card\'s own yardstick fields',
   [placed.get(k, 'absent') for k in ('miles', 'whole', 'hasTotal', 'legs',
                                      'toPickupMiles', 'milesUncertain',
                                      'milesCorrected')],
   [7.6, True, True, 1, None, False, True])
eq('...and that the card said it was an Early look, even as OCR spelled it',
   placed.get('earlyLook', 'absent'), True)
# ...and the two `miles*` flags are rate()'s, beside rate()'s distance. On a
# deadline card rate() is where a lost decimal is put back: "24 mi" with 20
# minutes to the deadline is 2.4 mi, corrected. The line took `miles` from
# rate() and the flags from parse(), so it said 2.4 miles and "not corrected",
# while the row and the panel's reading said corrected — and Map view's
# yardstick trusts a distance the reader did not repair.
_dl = SP.OP.parse('$18.00 Guaranteed (incl. tip) 24 mi Deliver by 6:25 PM')
_dl_rate = SP.OP.rate(_dl, {'nowMinutes': 18 * 60 + 5})
_dl_line = said(lambda: SP.emit_offer('x', _dl, _dl_rate, whole=True))['offer']
_dl_read = said(lambda: SP.emit(_dl_rate, _dl, {'total': 900}, True, whole=True))
_dl_row = SP.JR.row_for(_dl, _dl_rate, 1, offer_id='x', whole=True)
_dl_keys = ('pay', 'miles', 'milesCorrected', 'milesUncertain', 'perHour', 'cost',
            'billedMinutes', 'state', 'whole')
eq('a deadline card\'s lost decimal is put back and the offer line says it was corrected',
   (_dl['miles'], _dl['milesCorrected'], _dl_line['miles'], _dl_line['milesCorrected']),
   (24.0, False, 2.4, True))
eq('...and the line, the reading and the row state the same figures for it',
   ([_dl_line[k] for k in _dl_keys], [_dl_read[k] for k in _dl_keys]),
   ([_dl_row[k] for k in _dl_keys], [_dl_row[k] for k in _dl_keys]))
# The differences that stay, on purpose: the reading and the line give the
# card's own minutes (the line through `cardMinutes`), and neither states a
# rate, a cost or a billed time beside no verdict, where a row stores what a
# hand-built rate carried.
_hand = {'perHour': 20.0, 'cost': 1.5, 'minutes': 21.0, 'state': 'go'}
_hand_line = said(lambda: SP.emit_offer('x', {'pay': 9.0, 'minutes': 21.0}, _hand))['offer']
eq('...a rate with no verdict states no rate or cost on the line, and the row keeps them',
   ((_hand_line['perHour'], _hand_line['cost'], _hand_line['billedMinutes']),
    [SP.JR.figures({'pay': 9.0}, _hand)[k] for k in ('perHour', 'cost', 'billedMinutes')]),
   ((None, None, 21.0), [20.0, 1.5, 21.0]))
_refused = dict(_where, err=129.2, ok=False, why='rough')
_rough = said(lambda: SP.emit_offer('x', _card, _rated, where=_refused, whole=True))['offer']
eq('a fix the gate refused still rides, with the gate\'s answer',
   (_rough.get('lat'), _rough.get('gpsOk'), _rough.get('gpsWhy')),
   (33.95261, False, 'rough'))
_nofix = said(lambda: SP.emit_offer('x', {'pay': 9.0, 'minutes': 21.0},
                                    {'ready': False, 'state': 'empty'}))['offer']
eq('with no fix the line says so in every one of the seven, not by leaving them out',
   [_nofix.get(k, 'absent') for k in SP.JR.FIX_FIELDS], [None] * len(SP.JR.FIX_FIELDS))
eq('...and a card that never said Early look does not claim it',
   _nofix.get('earlyLook', 'absent'), False)
eq('...nor to be more than one order',
   _nofix.get('multiOrder', 'absent'), False)
_two = said(lambda: SP.emit_offer('x', {'pay': 9.0, 'minutes': 21.0, 'text':
                                        'Pickup Fable Grill (2 orders)\nCustomer dropoff'},
                                  {'ready': False, 'state': 'empty'}))['offer']
_plus = said(lambda: SP.emit_offer('x', {'pay': 9.0, 'minutes': 21.0, 'text':
                                         '$9.00\n+1 order\n21 min (6 mi) total'},
                                   {'ready': False, 'state': 'empty'}))['offer']
eq('a card that says "(2 orders)" or "+1 order" says it is more than one order, '
   'for server.js to keep an unbounded planner\'s dropoff off it',
   (_two.get('multiOrder'), _plus.get('multiOrder')), (True, True))

# The badge as the week's OCR actually spelled it, and the words near it that
# are not it. Measured over 1,166 offers: 27 carry it, and this finds all 27
# and nothing else.
for _text, _want in (('Early look • Order in progress', True),
                     ('Q Early took « Order in progress ?', True),
                     ('Q Early look -Arder in progress', True),
                     ('Early took. Order in pr', True),
                     ('Est. delivery 4:15 PM • 8.6 mi', False),
                     ('Delivery $12.99 Guaranteed (incl. tips) 7.7 mi + 28 min', False),
                     ('Nearly lookout point, Harrowen', False)):
    eq('says_early_look(%r)' % _text[:34],
       SP.says_early_look({'scans': [], 'text': _text}), _want)

CAMERA_TICK = 1.0 / 30.0


def publishes_at(fps, decide=None, seconds=10.0):
    """Frames a second actually produced, asking for `fps` on a 30fps sensor.

    Driven through the shipped decision rather than a copy of it, or this
    checks arithmetic nobody runs.
    """
    decide = decide or SP.snapshot_due
    period, last, n, t = 1.0 / fps, -1e9, 0, 0.0
    while t < seconds:
        if decide(t, last, period, CAMERA_TICK):
            last, n = t, n + 1
        t += CAMERA_TICK
    return n / seconds


def strictly_after(now, last, period, tick):
    """What the check used to be, for the comparison below."""
    return (now - last) > period


eq('asking for the sensor\'s own rate gets it', round(publishes_at(30)), 30)
eq('...and half of it', round(publishes_at(15)), 15)
eq('...and a third', round(publishes_at(10)), 10)
# The default the flag ships with has to be one the rig can actually hit, or
# the number in --help is a number nobody gets.
eq('the phone view\'s default is delivered, not approached',
   round(publishes_at(1.0 / SP.SNAPSHOT_SCREEN)), round(1.0 / SP.SNAPSHOT_SCREEN))
eq('...and so is the scene view\'s',
   round(publishes_at(1.0 / SP.SNAPSHOT_FAST)), 30)

# The fault itself, as it was: no slack means every rate rounds down.
ok_('without the slack, the asked-for rate is never reached (%.1f for 15)'
    % publishes_at(15, strictly_after), publishes_at(15, strictly_after) < 12)
ok_('...and four different requests collapse onto one rate',
    len({round(publishes_at(f, strictly_after)) for f in (18, 20, 24, 25)}) == 1)

# A rate the sensor cannot divide into is rounded to the nearest it can, rather
# than always downward — that is the whole of the change.
ok_('an unachievable rate lands on the nearest achievable one',
    publishes_at(24) > publishes_at(24, strictly_after))

# --- the phone view at thirty on a cool, idle Pi -----------------------------
#
# The owner, Dec 2026, with the cooler holding cpuC at 28-38: thirty a second
# while nothing else wants the core, fifteen when it is warm, throttling or a
# read is in flight, and never above a rate somebody typed. Each through the
# shipped screen_period on the same simulated 30fps sensor as the table above,
# with a frame that composes in 5ms (a development machine's) unless it says.
def phone_view_fps(cool, calm, cap=None, rise=True, compose_ms=5.0):
    return round(publishes_at(1.0 / SP.screen_period(cool, calm, cap=cap, rise=rise,
                                                     compose_ms=compose_ms)))


eq('cool and idle: the phone view is delivered at the sensor\'s thirty',
   phone_view_fps(True, True), 30)
eq('warm: fifteen, as it always was', phone_view_fps(False, True), 15)
eq('a read in flight on a cool Pi: fifteen', phone_view_fps(True, False), 15)
# Reads come first at any temperature (10 Dec 2026: thirty through reads on a
# Pi at 38°C cost screenMs 23.3, 19.3 passes a second and reads of 2400ms
# against 1500). There is no cold exception left to pass.
ok_('...at any temperature: screen_period has no word for a cold Pi, and ScreenWarmth no cold',
    'cold' not in SP.screen_period.__code__.co_varnames
    and not hasattr(SP.ScreenWarmth(), 'cold') and not hasattr(SP, 'SCREEN_READS_C'))
eq('...however cheap a frame is', phone_view_fps(True, False, compose_ms=0.5), 15)
# The compose-time floor: no faster than one frame per 2.5 median composes.
eq('the rise is held to SCREEN_COMPOSE_ROOM times the median compose time: '
   '23.3ms (the rig, 1000px) asks about seventeen',
   round(1.0 / SP.screen_period(True, True, compose_ms=23.3), 1),
   round(1000.0 / (SP.SCREEN_COMPOSE_ROOM * 23.3), 1))
ok_('...never a period shorter than 2.5 compose times, over a range of costs',
    all(SP.screen_period(True, True, compose_ms=m) >= SP.SCREEN_COMPOSE_ROOM * m / 1000.0 - 1e-12
        for m in (14.0, 16.0, 20.0, 23.3, 26.0)))
eq('...which a thirty-a-second sensor delivers as fifteen at 23.3ms, and thirty at 13ms',
   (phone_view_fps(True, True, compose_ms=23.3), phone_view_fps(True, True, compose_ms=13.0)),
   (15, 30))
eq('...and never below fifteen, however dear a frame: the floor bounds the rise only',
   [round(1.0 / SP.screen_period(c, True, compose_ms=80.0)) for c in (True, False)], [15, 15])
eq('nothing measured yet is no rise: the rise wants evidence',
   [round(1.0 / SP.screen_period(True, True, compose_ms=m)) for m in (None, 0, -1.0, 'fast')],
   [15] * 4)
eq('the lite edition never rises', phone_view_fps(True, True, rise=False), 15)
eq('an explicit rate is a cap: 20 asked, cool and idle, is not thirty',
   round(1.0 / SP.screen_period(True, True, cap=20.0, compose_ms=5.0)), 20)
eq('...10 asked is 10 warm or cool',
   (phone_view_fps(True, True, cap=10.0), phone_view_fps(False, True, cap=10.0)), (10, 10))
eq('...and 30 asked is a cap, not a floor: warm is still fifteen',
   phone_view_fps(False, True, cap=30.0), 15)

# The warmth, with its band: 60 up, 65 down, as it was between.
_sw = SP.ScreenWarmth()
_walk = [(c, _sw.see({'cpuC': c, 'throttled': {'now': [], 'sinceBoot': []}}))
         for c in (38.0, 62.0, 64.9, 65.0, 62.0, 59.9)]
eq('cool below 60, kept to 64.9, off at 65, kept off back down to 60 (%r)' % (_walk,),
   [w for _, w in _walk], [True, True, True, False, False, True])
eq('a throttle word now is warm at any temperature',
   _sw.see({'cpuC': 35.0, 'throttled': {'now': ['under-voltage'], 'sinceBoot': []}}), False)
eq('...a since-boot word is not', _sw.see({'cpuC': 35.0, 'throttled': {
    'now': [], 'sinceBoot': ['under-voltage']}}), True)
eq('a temperature that cannot be read is not cool: the rise wants evidence',
   _sw.see({'cpuC': None, 'throttled': None}), False)
ok_('the band sits under the heat guard\'s, so the rise is never what turns it on',
    SP.SCREEN_COOL_C < SP.SCREEN_WARM_C < SP.HEAT_OFF_C < SP.HEAT_ON_C)
# ...and on PiHealth's own sample, the one the row carries — no second reader.
_ph_c = [40.0]
_ph = SP.PiHealth(every=0.0, temp=lambda: (_ph_c[0], None),
                  throttle=lambda: ({'now': [], 'sinceBoot': []}, None))
ok_('before any sample the phone view is fifteen', not _ph.screen.cool)
_ph.sample(1.0)
_cool_then = _ph.screen.cool
_ph_c[0] = 70.0
_ph.sample(2.0)
eq('PiHealth shows each sample to the phone view\'s warmth (cool at 40, warm at 70)',
   (_cool_then, _ph.screen.cool), (True, False))

# A read starting in the middle of a cool, viewed stretch: thirty, fifteen
# for the read and SCREEN_CALM_S after it, thirty again.
def _paced(seconds=9.0, read=(3.0, 5.0)):
    last, t, got, read_at = -1e9, 0.0, [0, 0, 0], None
    while t < seconds:
        if read[0] <= t < read[1]:
            read_at = t
        calm = read_at is None or t - read_at >= SP.SCREEN_CALM_S
        if SP.snapshot_due(t, last, SP.screen_period(True, calm, compose_ms=5.0), CAMERA_TICK):
            last = t
            got[0 if t < read[0] else 1 if t < read[1] + SP.SCREEN_CALM_S else 2] += 1
        t += CAMERA_TICK
    return (round(got[0] / read[0]), round(got[1] / (read[1] - read[0] + SP.SCREEN_CALM_S)),
            round(got[2] / (seconds - read[1] - SP.SCREEN_CALM_S)))


eq('a read in flight drops thirty to fifteen until it is over and the calm has passed',
   _paced(), (30, 15, 30))

# The settings: a cap and a quality, clamped, the flag first.
eq('no settings: the adaptive rate and quality 85', SP.screen_settings({}), (None, 85))
eq('screenFps is a cap, clamped to 2-30',
   [SP.screen_settings({'screenFps': v})[0] for v in (12, 50, 0.5, '20')],
   [12.0, 30.0, 2.0, 20.0])
eq('...and nonsense is the adaptive rate, not a crash',
   [SP.screen_settings({'screenFps': v})[0] for v in ('fast', True, None, 0, -4)],
   [None] * 5)
eq('--screen-fps wins over the setting', SP.screen_settings({'screenFps': 12}, 20.0)[0], 20.0)
eq('screenQuality is clamped to 60-92, nonsense the default',
   [SP.screen_settings({'screenQuality': v})[1] for v in (70, 200, 10, 'sharp', True, 88.4)],
   [70, 92, 60, 85, 85, 88])
eq('...and a missing settings block is the defaults', SP.screen_settings(None), (None, 85))

# What each view is encoded at, asked of the encoder write_snapshot calls.
_said_q = []
_real_wj = PL.write_jpeg
PL.write_jpeg = lambda path, image, quality=80: _said_q.append(quality)
try:
    SP.write_snapshot(big, cfg_min, shot, quad=phone, roi=None, view=SP.VIEW_SCREEN)
    SP.write_snapshot(big, cfg_min, shot, quad=phone, roi=None, view=SP.VIEW_SCENE)
    SP.write_snapshot(big, cfg_min, shot, quad=phone, roi=None, view=SP.VIEW_SCREEN,
                      screen_quality=70)
    SP.write_snapshot(big, cfg_min, shot, quad=phone, roi=None, view=SP.VIEW_SCENE,
                      screen_quality=70)
finally:
    PL.write_jpeg = _real_wj
eq('the phone view is encoded at 85 and the scene at 60; screenQuality moves only '
   'the phone view', _said_q, [85, 60, 70, 60])

# The delivered rate the `seen` row carries: frames over seconds viewed.
_sr = SP.ScreenRate()
_t = 0.0
while _t < 10.0:
    _sr.see(_t, True)
    if round(_t * 30) % 2 == 0:
        # A third at 12 ms, two thirds at 20: the median is 20 whichever way
        # the floating-point ticks fall (half and half was a coin toss at 150).
        _sr.published(12.0 if round(_t * 30) % 6 == 0 else 20.0)
    _t += CAMERA_TICK
_srt = _sr.take()
eq('ten seconds viewed at fifteen a second is a rate of fifteen, beside the loop\'s thirty passes '
   'a second and the median compose time (%r)' % (_srt,),
   (round(_srt[0]), round(_srt[1]), _srt[2]), (15, 30, 20.0))
_sr.see(20.0, True)
_sr.published(9.0)
_sr.see(21.0, True)
eq('...a glance is no rate at all, and the window starts again', _sr.take(), (None, None, None))
for _t in (30.0, 30.4, 90.0, 90.4):
    _sr.see(_t, True)
eq('a stall or a backgrounded tab is not counted as viewing', round(_sr.viewed, 6), 0.8)

# The running median screen_period's floor reads: kept across take(), the last
# SCREEN_COMPOSE_KEEP frames only.
_rm = SP.ScreenRate()
eq('no compose time yet is None', _rm.recent_ms, None)
for _m in [5.0] * 20 + [23.3] * 11:
    _rm.published(_m)
eq('the median of the last frames, with eleven dear among twenty cheap', _rm.recent_ms, 5.0)
_rm.take()
for _m in [23.3] * 6:
    _rm.published(_m)
eq('...kept across a health window, and moved by the newest frames (the oldest dropped)',
   (_rm.recent_ms, len(_rm._recent)), (23.3, SP.SCREEN_COMPOSE_KEEP))
_rm.published(None)
eq('...a frame with no time leaves it as it was', _rm.recent_ms, 23.3)

# --- the scene view's inset is held, not blinked ----------------------------
#
# The owner, 10 Dec 2026: the reader's inset flashed on and off because every
# read that found no card replaced it with None. Held INSET_HOLD_S unless a
# newer card arrives, and gone after.
_ih = SP.InsetHold()
_card_a, _card_b = np.zeros((40, 80), np.uint8), np.full((40, 80), 255, np.uint8)
_ih.see(_card_a, 10.0)
_ih.see(None, 10.8)
_ih.see(None, 12.1)
ok_('a read with no card keeps the last real one in the inset',
    _ih.get(12.2) is _card_a and _ih.get(10.0 + SP.INSET_HOLD_S) is _card_a)
_ih.see(_card_b, 12.5)
ok_('...a newer card replaces it at once', _ih.get(12.6) is _card_b)
ok_('...and it is gone once older than the hold, not left as if being read',
    _ih.get(12.5 + SP.INSET_HOLD_S + 0.01) is None and _ih.get(12.6) is None)
ok_('the hold outlasts a read gap on the rig (2.6s) and is seconds, not minutes',
    2.6 < SP.INSET_HOLD_S <= 5.0)
# Through write_snapshot's scene view: a frame from the preview stream (scale
# set) gets an inset only when one is handed over, so the held card is what
# keeps the corner from going dark between reads.
_ishot = os.path.join(shot_dir, 'inset.jpg')
_prev = cv2.resize(big, (640, 480))
SP.write_snapshot(_prev, cfg_min, _ishot, quad=phone, roi=None, card=_card_b,
                  scale=2328 / 640.0, view=SP.VIEW_SCENE)
_with = cv2.imread(_ishot)
SP.write_snapshot(_prev, cfg_min, _ishot, quad=phone, roi=None, card=None,
                  scale=2328 / 640.0, view=SP.VIEW_SCENE)
_without = cv2.imread(_ishot)
ok_('...and the card handed over is what puts the inset in the corner of a preview frame',
    _with is not None and _without is not None
    and np.abs(_with[-30:-10, -60:-10].astype(int) - _without[-30:-10, -60:-10].astype(int)).mean() > 20)

# --- running out of light, in both directions -------------------------------
#
# The controller decides these (test_exposure.py) and the live page shows them
# (live.html); this is the wiring between, which is the part that silently does
# not exist. `too_dim` did not: the controller had no such idea, the health
# line had no such branch, and the heartbeat carried no such field, so a rig
# that had run out of light showed a dark picture and said nothing.
import contextlib                                             # noqa: E402
# `io` is already imported further up this file.


def health_line(**flags):
    """The line the log gets, with these flags set on it."""
    h = SP.Health()
    h.reset(0.0)
    h.reads = 1
    h.ms.append(200)          # report() takes a median of these
    for name, value in flags.items():
        setattr(h, name, value)
    grab = io.StringIO()
    with contextlib.redirect_stdout(grab):
        h.report(121.0, None, PL.Scanner(quad=None, roi=None))
    return grab.getvalue()


quiet = health_line()
ok_('an ordinary health line complains about neither end',
    'TOO DARK' not in quiet and 'OVER-EXPOSED' not in quiet)

dim = health_line(too_dim=True)
ok_('a rig out of light says so on the health line', 'TOO DARK' in dim)
ok_('...and says what to do about it', 'brightness up' in dim)

bright = health_line(too_bright=True)
ok_('a rig with too much light still says so', 'OVER-EXPOSED' in bright)
ok_('...and says the opposite thing to do', 'brightness down' in bright)

# --- the two run totals, on a line headed with a window ----------------------
#
# Every other number on this line was counted inside the window named in its
# heading — "health over 121s" — and reset afterwards. These two are kept for
# the whole run, because what they answer is a question about a shift.
#
# Unmarked, a driver reading two consecutive lines sees "3 screens" and then "3
# screens" and concludes it happened twice; or watches it climb and reads a rate
# that is really a total. The counters exist to be sent back and argued from —
# they are the evidence that would justify loosening find_address, and loosening
# it on a misread number puts a background map label on the panel as a
# destination. A number that cannot be read correctly is worse than no number.
#
# `re-locked %dx since start` has carried that marker since long before these
# existed, which is the convention being followed rather than invented.
counted = health_line(street_seen_no_address=3, address_refused_as_offer=2)
ok_('the health line carries the street counter (%r)'
    % counted.strip()[:90], 'had a street on it' in counted)
ok_('...and says it is a run total, not this window',
    'screens since start' in counted)
ok_('...and the same for the addresses it refused',
    'addresses since start' in counted)
# ...and the window heading is still there, or the marker is answering a
# question nobody was asked.
ok_('...on a line that still names the window it is headed with (%r)'
    % counted.strip()[:40], 'health over' in counted)
# Singular reads as English too — these are small numbers most of the time, and
# "1 screens" on the line a driver is asked to send back is the kind of thing
# that makes them doubt the rest of it.
one = health_line(street_seen_no_address=1, address_refused_as_offer=1)
ok_('one of each reads as English (%r)'
    % one.strip()[:90],
    'screen since start' in one and 'address since start' in one)
no_('...without the plural', 'screens since start' in one)
# Nought says nothing at all, rather than a line of zeroes on every window.
quiet_counts = health_line()
no_('a run with neither says nothing about them',
    'since start had a street' in quiet_counts
    or 'since start refused' in quiet_counts)

# --- [no address] litter is counted apart from screens a door could be on ----
#
# The count reached 298 in one shift, and its samples were OCR litter on
# screens nobody could type (`"'a sie ee 2 e. ° ray st 1%" a door, no ", ST
# ZIP"`). scan_pi.door_could_matter: a screen typed as one that shows a door,
# its planner stops or sheet read, or a street-like line in real words; the
# rest is "N unreadable screens since start with street-like words", apart.
# Invented screens.
for _txt, _want in (("'a sie ee 2 e. ° ray st 1%", False),
                    ('| ee rd .. Ii', False),
                    ('ST 3 = ~ ws Way', False),
                    ('Turn right onto Vosk Pkwy NW', True),
                    ('1554 Ombre Hills Rd', True),
                    ('Dropoff 3100 Elquine Dr N 14 min Start', True),
                    ('4 min 0.6 mi\nOak St & Elm Ave', True)):
    eq('[no address] %r is %s' % (_txt[:30], 'a screen a door could be on' if _want else 'litter'),
       SP.door_could_matter(_txt), _want)
eq('[no address] ...and litter beside a planner\'s stops or Uber\'s sheet still counts, read or not',
   (SP.door_could_matter('| ee rd .. Ii', stops=[{'street': '9 Elm St'}]),
    SP.door_could_matter('| ee rd .. Ii', sheet='9 Elm St, Faketown, GA 90660')), (True, True))
eq('[no address] a screen typed as one that shows a door is counted, however littered its '
   'street line', (OP2.screen_type('4 min 0.6 mi\n| ee rd .. Ii')['screen'],
                   SP.door_could_matter('4 min 0.6 mi\n| ee rd .. Ii')), ('uber.nav', True))
eq('[no address] a real-words line: a word with a vowel, and no more than half of it noise',
   [SP.real_words(l) for l in ("'a sie ee 2 e. ° ray st 1%", 'Elm St', 'Rd 12 N',
                               'xx yy zz St')],
   [False, True, False, False])
_apart = health_line(street_seen_no_address=4, street_unreadable=7)
ok_('[no address] the health line says the litter apart, as a run total (%r)' % _apart.strip()[:160],
    '4 screens since start had a street on it and no address the rig would accept; '
    '7 unreadable screens since start with street-like words' in _apart)
ok_('[no address] ...one of it in English, and none of it nothing at all',
    '1 unreadable screen since start with' in health_line(street_unreadable=1)
    and 'unreadable' not in health_line(street_seen_no_address=2))
_hu = SP.Health()
_hu.street_unreadable = 3
eq('[no address] ...and the tally carries it for the seen row',
   _hu.counters(0.0).get('streetUnreadable'), 3)

# The heartbeat is what the live page reads, and it is a separate path from the
# health line: a rig can be perfectly healthy in every other respect and still
# need the driver to touch their phone.
def beat(**flags):
    grab = io.StringIO()
    with contextlib.redirect_stdout(grab):
        SP.emit_alive(**flags)
    return json.loads(grab.getvalue().strip())


eq('the heartbeat carries both flags, false by default',
   (beat().get('tooBright'), beat().get('tooDim')), (False, False))
eq('...and true when they are', (beat(too_dim=True).get('tooDim'),
                                 beat(too_bright=True).get('tooBright')),
   (True, True))
# ⟳ Re-find is gone (AUDITS.md, Settled), and so is the refusal it used to
# put on the beat. A beat key nothing can set is a channel that cannot fail.
eq('the beat carries no re-find refusal any more',
   'refindRefused' in beat(), False)

# A journal that will not take writes rides the same beat, and it is the one
# failure on this rig whose cost cannot be got back by looking again. Every
# reading goes on arriving perfect while it happens, so a channel carried by a
# reading would be carried by the messages that contradict it.
eq('a beat with a working journal says nothing about it',
   beat().get('notSaving'), None)
eq('...and carries the whole sentence when there is one',
   beat(not_saving='Offers are NOT being saved: read-only').get('notSaving'),
   'Offers are NOT being saved: read-only')
# ...and what the camera cannot see, which has no other channel at all: a rig
# that cannot see sends no readings. A word, for the page to put where the
# verdict goes; null, not absent, while it can see, so the page clears it.
eq('a beat from a camera that can see says so as null',
   ('blind' in beat(), beat().get('blind')), (True, None))
eq('...and carries the camera\'s word when it cannot',
   (beat(blind='stalled').get('blind'), beat(blind='dark').get('blind')),
   ('stalled', 'dark'))

# ...and the sentence itself, built from the journal rather than from a flag.
import journal as JR                                            # noqa: E402

_nswork = tempfile.mkdtemp()


class _FakeLog(object):
    def __init__(self, journal):
        self.journal = journal


_good = JR.Journal(path=os.path.join(_nswork, 'fine.jsonl'))
eq('a journal nobody has written yet is not a failing one',
   SP.not_saving_notice(_FakeLog(_good)), None)
_good.append({'v': JR.SCHEMA, 'id': 'a', 'seq': 1, 'at': 1})
eq('...nor is one that just took a row',
   SP.not_saving_notice(_FakeLog(_good)), None)
# --no-journal is nothing being saved on purpose, so a warning about it would
# stand for the whole shift and become furniture.
eq('asking for no journal is not a fault to report',
   SP.not_saving_notice(None), None)

_dead = JR.Journal(path=os.path.join(_nswork, 'gone', 'j.jsonl'))
no_('a write into nowhere does not land', _dead.append(
    {'v': JR.SCHEMA, 'id': 'b', 'seq': 1, 'at': 2}))
_said = SP.not_saving_notice(_FakeLog(_dead))
ok_('...and the panel is told, in words, that offers are not being saved (%r)'
    % _said, _said and 'NOT being saved' in _said)
ok_('...with the reason in it, because on a Pi the errno is the diagnosis',
    _said and 'No such file or directory' in _said)
# The state now, not a scar: a rig whose card comes back must stop saying this
# by itself, or the driver learns to ignore it.
os.makedirs(os.path.dirname(_dead.path))
ok_('a write that lands again clears it', _dead.append(
    {'v': JR.SCHEMA, 'id': 'c', 'seq': 1, 'at': 3}))
eq('...and the panel stops being told',
   SP.not_saving_notice(_FakeLog(_dead)), None)

# The page reads these by name off the heartbeat; a rename here is a notice
# that silently stops appearing.
page = open(os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), 'live.html')).read()
for field in ('tooBright', 'tooDim', 'notSaving', 'blind',
              'gps', 'cpuC', 'throttled', 'heatGuard'):
    ok_('live.html reads %s off the heartbeat' % field,
        'msg.%s' % field in page)
# ...and the throttle words it names: the one it keeps the temperature off,
# and the ones its heat chip says in its own words (heatNote's HEAT_WORDS).
# Renamed here and not there, the number would come back beside a weak supply
# and a weak supply would be called HOT.
_named = re.findall(r"word !== '([^']*)'", page)
_heat_words = re.search(r'var HEAT_WORDS = \{([^}]*)\}', page)
_named += re.findall(r"'?([a-z][a-z -]*)'?\s*:", _heat_words.group(1)) if _heat_words else []
ok_('the throttle words live.html names are ones the scanner sends (%r)' % (_named,),
    _heat_words is not None and 'under-voltage' in _named
    and all(w in [x for _, x in SP.THROTTLE_BITS] for w in _named))

# --- the GPS and the Pi on the beat -----------------------------------------
#
# The wire, here; that the loop fills it is measured in test_loop.py against the
# real main(), for the reason notSaving's link is: with the wire in place and
# the loop not passing it, every check below would pass and the panel would
# still be silent.
_gb = beat(gps={'state': 'stale', 'ageSeconds': 312.0},
           pi={'cpuC': 71.4, 'cpuCWhy': None,
               'throttled': {'now': ['under-voltage'], 'sinceBoot': ['under-voltage']},
               'throttledWhy': None})
eq('the beat carries the GPS word and how old the newest fix is',
   _gb.get('gps'), {'state': 'stale', 'ageSeconds': 312.0})
eq('...and the Pi\'s temperature, as its own field the page reads by name',
   _gb.get('cpuC'), 71.4)
eq('...and what the Pi says it is doing now and has done since boot',
   _gb.get('throttled'), {'now': ['under-voltage'], 'sinceBoot': ['under-voltage']})
# Null WITH a reason. A null alone reads the same as a Pi nobody asked.
_gn = beat(pi=SP.PiHealth(temp=lambda: (None, 'no thermal zone'),
                          throttle=lambda: (None, 'no vcgencmd on this machine'))
           .sample(0.0))
eq('a Pi that cannot be asked says null for both (%r, %r)'
   % (_gn.get('cpuC'), _gn.get('throttled')),
   (_gn.get('cpuC'), _gn.get('throttled')), (None, None))
eq('...and why, for each', (_gn.get('cpuCWhy'), _gn.get('throttledWhy')),
   ('no thermal zone', 'no vcgencmd on this machine'))
# ...and the heat guard, true or false and never absent: a beat that left it
# out would read on the page and the status link as a guard that is off.
eq('the beat says whether the heat guard is on, false unless told (%r, %r)'
   % (beat().get('heatGuard', 'absent'), beat(heat_guard=True).get('heatGuard', 'absent')),
   (beat().get('heatGuard', 'absent'), beat(heat_guard=True).get('heatGuard', 'absent')),
   (False, True))

# vcgencmd's own answer, bit by bit. 0x50005 is what a Pi on a weak supply
# says: under-voltage and throttled now (bits 0 and 2), and both since boot
# (16 and 18).
class _Ran(object):
    def __init__(self, out, code=0, err=''):
        self.stdout, self.returncode, self.stderr = out, code, err


eq('under-voltage and throttling, now and since boot',
   SP.throttling(path=None, run=lambda *a, **k: _Ran('throttled=0x50005\n'))[0],
   {'now': ['under-voltage', 'throttled'],
    'sinceBoot': ['under-voltage', 'throttled']})
# The sticky half alone is the ordinary shape at the end of a shift — a dip at
# 6pm that is over — and nothing about it is happening now, so the panel, which
# reads `now`, says nothing.
eq('a dip that is over is since-boot only',
   SP.throttling(path=None, run=lambda *a, **k: _Ran('throttled=0x80000\n'))[0],
   {'now': [], 'sinceBoot': ['temp limit']})
eq('a healthy Pi says nothing, and is still an answer rather than a null',
   SP.throttling(path=None, run=lambda *a, **k: _Ran('throttled=0x0\n')),
   ({'now': [], 'sinceBoot': []}, None))
# Cause first, because the panel has room for one word and takes the first:
# a hot Pi says "temp limit" there, not "throttled", which is only what the
# firmware did about it.
eq('every bit has its word, the causes ahead of what was done about them '
   '(0xf: %r)' % SP.throttling(path=None, run=lambda *a, **k: _Ran('throttled=0xf'))[0]['now'],
   SP.throttling(path=None, run=lambda *a, **k: _Ran('throttled=0xf'))[0]['now'],
   ['under-voltage', 'temp limit', 'throttled', 'capped'])
eq('...so a Pi capped for heat names the heat first',
   SP.throttling(path=None, run=lambda *a, **k: _Ran('throttled=0xe'))[0]['now'][0],
   'temp limit')


def _missing(*a, **k):
    raise FileNotFoundError('vcgencmd')


def _hung(*a, **k):
    import subprocess as _sp
    raise _sp.TimeoutExpired('vcgencmd', 1.0)


eq('no vcgencmd at all is a null with that said',
   SP.throttling(path=None, run=_missing), (None, 'no vcgencmd on this machine'))
ok_('a vcgencmd that hangs is a null with that said (%r)'
    % (SP.throttling(path=None, run=_hung)[1],),
    SP.throttling(path=None, run=_hung)[0] is None
    and 'timed out' in (SP.throttling(path=None, run=_hung)[1] or ''))
# A firmware that answers with something else, or fails: no bits invented.
eq('an answer that is not the throttle word is a null, quoting it',
   SP.throttling(path=None, run=lambda *a, **k: _Ran('error=1 error_msg="Command not registered"', 255)),
   (None, 'vcgencmd said \'error=1 error_msg="Command not registered"\''))

# The firmware's file, where the kernel has one (SP.THROTTLED_FILE): the same
# bits in hex with no "0x", read in place of starting vcgencmd, which was a
# process started on the camera loop every PI_EVERY.
_thd = tempfile.mkdtemp()
_thf = os.path.join(_thd, 'get_throttled')
with open(_thf, 'w') as _fh:
    _fh.write('50005\n')
_th_ran = []
eq('[throttle] the firmware\'s file is read, and vcgencmd is not started beside it',
   (SP.throttling(path=_thf, run=lambda *a, **k: _th_ran.append(a) or _Ran('throttled=0x0')),
    _th_ran),
   (({'now': ['under-voltage', 'throttled'], 'sinceBoot': ['under-voltage', 'throttled']},
     None), []))
with open(_thf, 'w') as _fh:
    _fh.write('not hex\n')
eq('[throttle] ...a file that is not a number, or none, leaves it to vcgencmd',
   [SP.throttling(path=p, run=lambda *a, **k: _Ran('throttled=0x80000\n'))[0]
    for p in (_thf, os.path.join(_thd, 'nope'))],
   [{'now': [], 'sinceBoot': ['temp limit']}] * 2)
# ...and vcgencmd, where it is the answer, never on the thread that asks: the
# beat's, on the camera loop. Each ask answers with the last answer; the first
# is a null with its reason.
_th_threads = []
_th_go = _threading.Event()


def _th_slow(*a, **k):
    _th_threads.append(_threading.current_thread().name)
    _th_go.wait(5)
    return _Ran('throttled=0x50000\n')


_tht = SP.Throttling(path=os.path.join(_thd, 'nope'), run=_th_slow)
_th_t0 = time.monotonic()
_th_first = _tht()
_th_took = time.monotonic() - _th_t0
_th_go.set()
for _ in range(100):
    if _tht() != _th_first:
        break
    time.sleep(0.02)
eq('[throttle] with no file, the first ask answers at once with a null and its reason, '
   'vcgencmd running on a thread of its own',
   (_th_first, _th_took < 0.5, _threading.current_thread().name not in _th_threads),
   ((None, SP.Throttling.WAITING), True, True))
eq('[throttle] ...and a later ask has the answer it brought back',
   _tht()[0], {'now': [], 'sinceBoot': ['under-voltage', 'throttled']})
ok_('[throttle] ...which is what PiHealth asks unless it is handed another',
    isinstance(SP.PiHealth()._throttle, SP.Throttling))

_tdir = tempfile.mkdtemp()
_tz = os.path.join(_tdir, 'temp')
with open(_tz, 'w') as _fh:
    _fh.write('48312\n')
eq('the thermal zone is millidegrees', SP.cpu_temp(_tz), (48.3, None))
_gone = SP.cpu_temp(os.path.join(_tdir, 'nope'))
ok_('no thermal zone is a null with the reason (%r)' % (_gone,),
    _gone[0] is None and 'No such file' in (_gone[1] or ''))
with open(_tz, 'w') as _fh:
    _fh.write('hot\n')
ok_('a thermal zone that is not a number is a null, not a crash',
    SP.cpu_temp(_tz)[0] is None and SP.cpu_temp(_tz)[1])

# Asked at most every PI_EVERY, because the throttle half is a process.
_asked = []
_ph = SP.PiHealth(every=30.0, temp=lambda: (_asked.append('t') or 50.0, None),
                  throttle=lambda: ({'now': [], 'sinceBoot': []}, None))
_ph.sample(100.0)
_ph.sample(110.0)
_ph.sample(129.9)
eq('the Pi is asked once in its interval, however often the beat comes',
   len(_asked), 1)
_ph.sample(130.0)
eq('...and again once the interval is up', len(_asked), 2)

# --- the heat guard -----------------------------------------------------------
#
# The whole-screen reads the rig makes on its own while an order is held are
# put off — SCREEN_AUTO_HOT apart instead of SCREEN_AUTO_EVERY — while the Pi is
# hot: on at 75°C or any throttle word now, off below 70 with none, as it was in
# between. Judged off PiHealth's own samples, so the temperature here is the
# one the beat carries as `cpuC`, and it comes from a fake source: this machine
# has no thermal zone. That the loop spaces its reads by it is test_loop.py's.
_heat = {'c': 60.0, 'now': [], 'since': []}
_hph = SP.PiHealth(every=30.0, temp=lambda: (_heat['c'], None),
                   throttle=lambda: ({'now': list(_heat['now']),
                                      'sinceBoot': list(_heat['since'])}, None))
_hclock = [0.0]


def _heat_at(c, now=(), since=()):
    """The guard after a sample at `c`°C with those throttle words."""
    _heat.update(c=c, now=list(now), since=list(since))
    _hclock[0] += SP.PI_EVERY
    _hph.sample(_hclock[0])
    return _hph.guard.on


eq('the heat guard is off on a Pi at 60°C, and the reads nobody pressed for are '
   '10 s apart', (_heat_at(60.0), SP.screen_auto_every(_hph.guard.on)), (False, 10.0))
eq('...on at 76°C, where they are 30 s apart',
   (_heat_at(76.0), SP.screen_auto_every(_hph.guard.on)), (True, 30.0))
# The band, both ways: a guard that is off stays off in it, and one that is on
# stays on. Without the band the guard would follow every sample across one
# threshold, and the reads it put off could switch it off at the next.
_band = [_heat_at(60.0), _heat_at(72.0), _heat_at(74.9), _heat_at(76.0),
         _heat_at(74.9), _heat_at(72.0), _heat_at(70.0), _heat_at(69.9),
         _heat_at(72.0), _heat_at(74.9)]
eq('between 70 and 75 the guard keeps its last state (60 72 74.9 76 74.9 72 70 69.9 '
   '72 74.9: %r)' % (_band,),
   _band, [False, False, False, True, True, True, True, False, False, False])
eq('...and the thresholds are the ones its comment justifies', (SP.HEAT_ON_C, SP.HEAT_OFF_C),
   (75.0, 70.0))
eq('...on at 75.0 exactly', (_heat_at(60.0), _heat_at(75.0)), (False, True))
# Any word the firmware says is happening NOW, at a temperature that would
# never turn it on — and off again once the word has gone, below 70.
_words = []
for _w in [w for _, w in SP.THROTTLE_BITS]:
    _heat_at(50.0)
    _words.append((_w, _heat_at(50.0, now=[_w]), _heat_at(50.0)))
eq('a throttle flag now turns the guard on at 50°C, each word, and off once it is gone '
   '(%r)' % (_words,), _words, [(w, True, False) for _, w in SP.THROTTLE_BITS])
# 0x80000, the owner's own: the soft limit reached since boot, nothing now.
eq('...but not a word since boot alone, which is the owner\'s 0x80000 at 50°C',
   (_heat_at(50.0), _heat_at(50.0, since=['temp limit'])), (False, False))
# A temperature that cannot be read: the words decide alone, and a guard that
# was on for heat goes off rather than holding a figure it can no longer see.
_hnone = SP.PiHealth(every=30.0, temp=lambda: (None, 'no thermal zone'),
                     throttle=lambda: (None, 'no vcgencmd on this machine'))
_hnone.sample(0.0)
eq('a Pi that cannot be asked has the guard off', _hnone.guard.on, False)
_hlost = {'c': 80.0}
_hgone = SP.PiHealth(every=30.0, temp=lambda: ((_hlost['c'], None) if _hlost['c'] is not None
                                               else (None, 'gone')),
                     throttle=lambda: ({'now': [], 'sinceBoot': []}, None))
_hgone.sample(0.0)
_hlost['c'] = None
_hgone.sample(30.0)
eq('...and one whose thermal zone goes away after it was hot turns it off', _hgone.guard.on,
   False)
# Off the SAMPLE, not off a second read of the thermal zone: inside the sample's
# interval nothing is asked again and the guard does not move, however the
# temperature has.
_heat_at(60.0)
_heat['c'] = 90.0
_hph.sample(_hclock[0] + 1.0)
eq('...and it moves only when PiHealth samples, the reading the beat carries',
   _hph.guard.on, False)
# The seen row's four Pi fields are the journal's, and the guard's state is not
# one of them: nothing new is written.
eq('...and the sample the journal is handed is still the four fields',
   sorted(_hph.sample(_hclock[0] + 2.0)), ['cpuC', 'cpuCWhy', 'throttled', 'throttledWhy'])

# --- the power, in the log (the 7 Nov 2026 shift) ------------------------------
#
# An unclean reboot in the car — `last -x` showing a boot with no shutdown
# before it, the server back at 04:09Z right after an order, no crash message
# — and the firmware's under-voltage bits were in no line the driver pastes
# back. vcgencmd is stubbed: what a real Pi on a weak supply answers.
import subprocess as _pw_sp                                    # noqa: E402


def _vc(hexbits):
    return lambda *a, **k: _pw_sp.CompletedProcess(
        ['vcgencmd', 'get_throttled'], 0, 'throttled=%s\n' % hexbits, '')


_pw_said = []
_pw_real = SP.log
try:
    SP.log = lambda m: _pw_said.append(m)
    _pw_bits = {'v': '0x0'}
    _pw = SP.PiHealth(every=30.0, temp=lambda: (55.0, None),
                      throttle=lambda: SP.throttling(path=None, run=_vc(_pw_bits['v'])))
    _pw.sample(0.0)
    _pw_quiet = list(_pw_said)
    _pw_bits['v'] = '0x50005'           # under-voltage and throttled, now and since boot
    _pw.sample(30.0)
    _pw_first = list(_pw_said)
    _pw.sample(60.0)
    _pw.sample(90.0)
    _pw_again = list(_pw_said)
    _pw_bits['v'] = '0x50000'           # gone now; still since boot
    _pw.sample(120.0)
    _pw_after = list(_pw_said)
finally:
    SP.log = _pw_real
eq('[power] a Pi with no throttle word warns of nothing', _pw_quiet, [])
eq('[power] the first sample with a word warns once per word, now and since boot, '
   'under-voltage naming the lead',
   [m for m in _pw_first],
   ['WARNING: the Pi reports under-voltage now (vcgencmd get_throttled) — check the power '
    'lead and the car\'s socket',
    'WARNING: the Pi reports throttled now (vcgencmd get_throttled)',
    'WARNING: the Pi reports under-voltage since boot (vcgencmd get_throttled) — check the '
    'power lead and the car\'s socket',
    'WARNING: the Pi reports throttled since boot (vcgencmd get_throttled)'])
eq('[power] ...and never again while the words stay, nor when one goes from now and stays '
   'since boot', (_pw_again, _pw_after), (_pw_first, _pw_first))
eq('[power] the health line\'s part: nothing with no word, now and since boot as each is',
   [SP.power_part(p) for p in (
       None, {'throttled': None}, {'throttled': {'now': [], 'sinceBoot': []}},
       {'throttled': {'now': ['under-voltage'], 'sinceBoot': ['under-voltage']}},
       {'throttled': {'now': [], 'sinceBoot': ['under-voltage']}},
       {'throttled': {'now': ['under-voltage'], 'sinceBoot': ['under-voltage', 'throttled']}})],
   [None, None, None, 'power: under-voltage now', 'power: under-voltage since boot',
    'power: under-voltage now, throttled since boot'])


def _pw_line(pi):
    h = SP.Health()
    h.reset(0.0)
    h.reads = 1
    h.ms.append(200)
    grab = io.StringIO()
    with contextlib.redirect_stdout(grab):
        h.report(121.0, None, PL.Scanner(quad=None, roi=None), pi)
    return grab.getvalue()


_pw_l1 = _pw_line({'cpuC': 61.0, 'throttled': {'now': ['under-voltage'],
                                               'sinceBoot': ['under-voltage']}})
_pw_l0 = _pw_line({'cpuC': 61.0, 'throttled': {'now': [], 'sinceBoot': []}})
ok_('[power] the health line says "power: under-voltage now" when the firmware does (%r)'
    % _pw_l1[-160:], '; power: under-voltage now; crop ' in _pw_l1)
ok_('[power] ...and nothing about power when no word is set, or with no sample at all',
    'power' not in _pw_l0 and 'power' not in _pw_line(None))

# --- a state that has to last before it is news ------------------------------
_h = SP.Held('back', 60.0, quick=('back',))
eq('bad news is not news until it has lasted', _h.update('gone', 0.0), None)
eq('...59 seconds is not long enough', _h.update('gone', 59.0), None)
eq('...and at the hold it is, with how long it had lasted',
   _h.update('gone', 60.0), ('gone', 60.0))
eq('good news is taken at once', _h.update('back', 60.5), ('back', 0.0))
# A flicker: away for 30s, back for a second, away for 30s. Neither absence
# is a minute, so neither is a row — and a hold that kept its clock across the
# return would have called the second one the end of a minute away.
_h2 = SP.Held('back', 60.0, quick=('back',))
_said = [_h2.update('gone', 0.0), _h2.update('gone', 30.0),
         _h2.update('back', 31.0), _h2.update('gone', 32.0),
         _h2.update('gone', 62.0)]
eq('two short absences either side of a return are not one long one',
   _said, [None, None, None, None, None])

# --- the rig's up and down rows ----------------------------------------------
_ud_path = os.path.join(tempfile.mkdtemp(), 'j.jsonl')
_ud = SP.UpDown(JR.Journal(_ud_path), asked_gps=True, phone_hold=60.0,
                gps_hold=60.0)


def _ud_rows():
    return [json.loads(l) for l in open(_ud_path) if l.strip()]


_ud.start(True, 4321)
_start = _ud_rows()[-1]
eq('a start row is a kind row the sync can key',
   (_start.get('kind'), _start.get('seq'), _start.get('id', '').startswith('up-')),
   ('up', 1, True))
eq('...whose id names its run and its place in it, not the clock',
   _start.get('id'), 'up-%s-1' % _ud.run)
eq('...saying it is the rig starting, with --gps on, and how long the Pi had '
   'been up', (_start.get('about'), _start.get('state'), _start.get('gps'),
               _start.get('uptime')), ('rig', 'start', True, 4321))
# The GPS, before the phone has said anything: not yet a word at all.
eq('the beat says nothing about a GPS that has not answered yet',
   _ud.beat(), {'state': None, 'ageSeconds': None, 'fix': None})
_ud.watch(1000.0, False, ('lost', None, None))
eq('a GPS still looking is not a row before the hold',
   [r.get('about') for r in _ud_rows()], ['rig'])
_ud.watch(1001.0, False, ('ok', 0.4, None))
_ok = _ud_rows()[-1]
eq('the first fix is a row at once (%r)' % (_ok,),
   (_ok.get('about'), _ok.get('state'), _ok.get('ageSeconds')), ('gps', 'ok', 0.4))
eq('...and the beat says ok now', _ud.beat()['state'], 'ok')
_ud.watch(1030.0, False, ('stale', 21.0, 'ConnectionRefusedError: refused'))
eq('a fix gone stale is not a row until it has stayed stale',
   len(_ud_rows()), 2)
eq('...and the beat still says ok, with the true age beside it',
   _ud.beat(), {'state': 'ok', 'ageSeconds': 21.0, 'fix': None})
_ud.watch(1090.0, False, ('stale', 81.0, 'ConnectionRefusedError: refused'))
_st = _ud_rows()[-1]
eq('...and is one once it has (%r)' % (_st,),
   (_st.get('about'), _st.get('state'), _st.get('ageSeconds'), _st.get('forSeconds'),
    _st.get('why')),
   ('gps', 'stale', 81.0, 60, 'ConnectionRefusedError: refused'))
eq('...and the beat says stale', _ud.beat()['state'], 'stale')
_ud.watch(1100.0, True, ('stale', 91.0, None))
_ud.watch(1159.0, True, ('stale', 150.0, None))
eq('the phone out of sight for 59s is not a row',
   [r.get('about') for r in _ud_rows()].count('phone'), 0)
_ud.watch(1160.0, True, ('stale', 151.0, None))
_gone_row = _ud_rows()[-1]
eq('...and for 60s it is: gone, saying how long it had been',
   (_gone_row.get('about'), _gone_row.get('state'), _gone_row.get('forSeconds')),
   ('phone', 'gone', 60))
_ud.watch(1161.0, False, ('ok', 0.5, None))
eq('...and back the moment it is seen, alongside a fix coming back',
   [(r.get('about'), r.get('state')) for r in _ud_rows()[-2:]],
   [('phone', 'back'), ('gps', 'ok')])
_n = len(_ud_rows())
_ud.watch(1162.0, None, ('ok', 0.6, None))
eq('nothing tracking the phone is no claim about it', len(_ud_rows()), _n)
_ud.stop()
eq('a stop row ends the run', (_ud_rows()[-1].get('about'), _ud_rows()[-1].get('state')),
   ('rig', 'stop'))
_ids = [r['id'] for r in _ud_rows()]
eq('no two of a run\'s rows share an id, numbered in the order written (%r)'
   % (_ids,), _ids, ['up-%s-%d' % (_ud.run, i + 1) for i in range(len(_ids))])
eq('...and every row carries the pair the sync keys on',
   [r for r in _ud_rows() if not (r.get('id') and r.get('seq') == 1)], [])

# `at` is the clock's, whatever it does, and the ids stay apart without it.
#
# The rows are there to say WHEN the rig failed. Their `at` was pushed past the
# last row's to keep ids apart, which after NTP stepped a fast clock back — the
# seven hours AUDITS.md "The clock" records — stamped every later row at the
# run's high-water mark: a GPS gone stale three hours after the step was put
# 3.98 hours from when it happened. Driven through journal's own clock.
_wall = [1790409639879]                 # the incident's fast stamp
_real_now_ms = JR.now_ms
JR.now_ms = lambda now=None: _wall[0]
try:
    _ck_path = os.path.join(tempfile.mkdtemp(), 'j.jsonl')
    _ck = SP.UpDown(JR.Journal(_ck_path), asked_gps=True, gps_hold=60.0)
    _ck.start(True, 100)
    _ck.watch(0.0, False, ('ok', 0.4, None))
    _ck_rows = [json.loads(l) for l in open(_ck_path) if l.strip()]
    eq('two rows in one millisecond keep the clock\'s at, and two ids (%r)'
       % ([(r['id'], r['at']) for r in _ck_rows],),
       ([r['at'] for r in _ck_rows], len({r['id'] for r in _ck_rows})),
       ([_wall[0], _wall[0]], 2))
    _wall[0] -= 7 * 3600 * 1000         # NTP steps it back seven hours
    _wall[0] += 3 * 3600 * 1000         # ...and three hours of driving later
    _ck.watch(10800.0, False, ('stale', 21.0, None))
    _wall[0] += 60 * 1000
    _ck.watch(10860.0, False, ('stale', 81.0, None))
    _ck_last = [json.loads(l) for l in open(_ck_path) if l.strip()][-1]
    eq('a row written after the clock stepped back carries the clock\'s time, '
       'not the run\'s highest (%r)' % (_ck_last,),
       (_ck_last.get('state'), _ck_last.get('at')), ('stale', _wall[0]))
    # Two boots before NTP, each starting 25.123s after 1970 — one run's ids
    # were apart, the next run's were the same numbers again, and the copy at
    # home keeps the first of two rows with one id.
    _wall[0] = 25123
    _boot_path = os.path.join(tempfile.mkdtemp(), 'j.jsonl')
    for _boot in range(2):
        SP.UpDown(JR.Journal(_boot_path), asked_gps=True).start(True, 25)
    _boot_ids = [json.loads(l)['id'] for l in open(_boot_path) if l.strip()]
    eq('two runs started in the same millisecond do not share an id (%r)'
       % (_boot_ids,), len(set(_boot_ids)), 2)
finally:
    JR.now_ms = _real_now_ms

# A rig never asked for a position never writes a GPS row and never says
# anything but 'off' on the beat.
_off_path = os.path.join(tempfile.mkdtemp(), 'j.jsonl')
_off = SP.UpDown(JR.Journal(_off_path), asked_gps=False, gps_hold=0.0)
_off.watch(0.0, False, SP.gps_now(None))
_off.watch(500.0, False, SP.gps_now(None))
eq('without --gps the beat says off', _off.beat(),
   {'state': 'off', 'ageSeconds': None, 'fix': None})
eq('...and no GPS row is written', os.path.exists(_off_path), False)
# ...and --no-journal is no rows at all, quietly.
eq('with no journal there is nothing to write and nothing raised',
   SP.UpDown(None, asked_gps=True).start(True, 1), False)

# --- what the camera can see -------------------------------------------------
#
# The owner's rig read once in 9.4 days with the heartbeat beating throughout.
# The loop now says when it cannot see: a feed handing over one picture for
# ever, or a box with nothing lit in it. What it does with the frames is driven
# through the real main() in test_loop.py; here is the word and its rows.
eq('a frozen picture is a stall, whatever the box\'s light',
   [SP.sight_now(True, lit, False) for lit in (None, False, True)],
   ['stalled'] * 3)
eq('...and a stall is still a stall on a pass a read went out — the verify '
   'beat re-reads a frozen card',
   SP.sight_now(True, True, True), 'stalled')
eq('a box with no lit screen and no read in flight is dark',
   SP.sight_now(False, False, False), 'dark')
eq('...but not on a pass a read went out: the rig was looking',
   SP.sight_now(False, False, True), 'seeing')
eq('...nor where nothing asked the box\'s light — a tracked rig, or fixed gain',
   SP.sight_now(False, None, False), 'seeing')
eq('a lit box is seen', SP.sight_now(False, True, False), 'seeing')

# What `frozen` is: Repeats, over the preview frames. Frames that differ the
# way a sensor's do, one level in half their pixels, each its own.
_rng = np.random.RandomState(5)
_base = _rng.randint(1, 200, (LORES[1], LORES[0])).astype(np.uint8)
_fr = [_base ^ _rng.randint(0, 2, _base.shape).astype(np.uint8) for _ in range(12)]
_rp = SP.Repeats()
eq('frames a working camera hands over are never repeats',
   [_rp.seen(f) for f in _fr[:6]], [False] * 6)
eq('...and one the same as the frame before it is', _rp.seen(_fr[5].copy()), True)
# Twice the camera's buffers: a ring of them, with a read's unseen partner
# capture in it, comes round that far apart. test_loop drives it.
_keep = 2 * SP.CAMERA_BUFFERS
_rp = SP.Repeats()
for _f in _fr[:_keep]:
    _rp.seen(_f)
eq('...as is one the same as the frame %d before it: a camera handing back its '
   'ring of buffers, a read\'s partner among them' % _keep,
   _rp.seen(_fr[0].copy()), True)
_rp = SP.Repeats()
for _f in _fr[:_keep + 1]:
    _rp.seen(_f)
eq('...but not one from further back than that',
   _rp.seen(_fr[0].copy()), False)
# The sample is only where to start looking. A frame alike in every pixel it
# samples and different in one it does not is a different frame.
_rp = SP.Repeats()
_rp.seen(_fr[0])
_near = _fr[0].copy()
_near[1, 1] ^= 1
ok_('the fixture differs from its frame only where the sample does not look',
    np.array_equal(_near[::SP.Repeats.SAMPLE, ::SP.Repeats.SAMPLE],
                   _fr[0][::SP.Repeats.SAMPLE, ::SP.Repeats.SAMPLE])
    and not np.array_equal(_near, _fr[0]))
eq('a frame alike in its sample and not in one pixel elsewhere is not a repeat',
   _rp.seen(_near), False)
# ...and a picture with nothing in it that could show noise is no evidence.
for _what, _pic in (('one flat value', np.full(_base.shape, 37, np.uint8)),
                    ('black against full well and nothing between',
                     np.where(_base > 100, 255, 0).astype(np.uint8))):
    _rp = SP.Repeats()
    _rp.seen(_pic)
    eq('a picture of %s, repeated, is not a repeat' % _what, _rp.seen(_pic.copy()), False)
_two = np.where(_base > 100, 255, 0).astype(np.uint8)
_two[2, 2] = 128
_rp = SP.Repeats()
_rp.seen(_two)
eq('...but one pixel between its extremes is a pixel that would carry noise, '
   'and the repeat counts', _rp.seen(_two.copy()), True)

# One state, two kinds of bad news with holds of their own.
_hc = SP.Held('seeing', 60.0, quick=('seeing',), holds={'stalled': 6.0})
eq('a stall is not said before its own hold',
   (_hc.update('stalled', 0.0), _hc.update('stalled', 5.9)), (None, None))
eq('...and is at it, long before the dark hold', _hc.update('stalled', 6.0),
   ('stalled', 6.0))
eq('...while the dark still waits the whole of its own',
   (_hc.update('dark', 7.0), _hc.update('dark', 66.9), _hc.update('dark', 67.0)),
   (None, None, ('dark', 60.0)))
eq('seeing again is taken at once', _hc.update('seeing', 67.5), ('seeing', 0.0))

_cam_path = os.path.join(tempfile.mkdtemp(), 'j.jsonl')
_cam = SP.UpDown(JR.Journal(_cam_path), asked_gps=False, phone_hold=60.0,
                 stall_say=6.0)


def _cam_rows():
    return [r for r in (json.loads(l) for l in open(_cam_path) if l.strip())
            if r.get('about') == 'camera'] if os.path.exists(_cam_path) else []


_gps0 = SP.gps_now(None)
eq('a camera that can see says nothing on the beat', _cam.blind(), None)
_said_cam = [_cam.watch(0.0, None, _gps0, 'stalled'),
             _cam.watch(5.9, None, _gps0, 'stalled')]
eq('a stall shorter than its hold is not a row', (_said_cam, _cam_rows()),
   ([None, None], []))
eq('...and at its hold, the watch says so', _cam.watch(6.0, None, _gps0, 'stalled'),
   'stalled')
_st_row = (_cam_rows() or [{}])[-1]
eq('...with a camera row saying how long it had lasted (%r)' % (_st_row,),
   (_st_row.get('kind'), _st_row.get('state'), _st_row.get('forSeconds')),
   ('up', 'stalled', 6))
eq('...and the beat carries the word', _cam.blind(), 'stalled')
eq('...and when it began, for the restart to say how long it lasted',
   _cam.camera_since, 0.0)
_cam.watch(6.5, None, _gps0, 'seeing')
eq('seeing again is a row at once and clears the beat',
   ((_cam_rows() or [{}])[-1].get('state'), _cam.blind()), ('seeing', None))
_cam.watch(10.0, None, _gps0, 'dark', 1.64)
_cam.watch(69.9, None, _gps0, 'dark', 1.6)
eq('a dark box is not a row before the phone\'s hold',
   [r['state'] for r in _cam_rows()], ['stalled', 'seeing'])
_cam.watch(70.0, None, _gps0, 'dark', 1.64)
_dk_row = (_cam_rows() or [{}])[-1]
eq('...and is one at it, with what the box read (%r)' % (_dk_row,),
   (_dk_row.get('state'), _dk_row.get('forSeconds'), _dk_row.get('bright')),
   ('dark', 60, 1.6))
eq('...and the beat says dark', _cam.blind(), 'dark')
_cam.restart('the camera has handed over the same picture for 9s — it has stalled')
_rs = [json.loads(l) for l in open(_cam_path) if l.strip()][-1]
eq('a restart the loop asked for is a rig row saying why (%r)' % (_rs,),
   (_rs.get('about'), _rs.get('state'), _rs.get('why')),
   ('rig', 'restart',
    'the camera has handed over the same picture for 9s — it has stalled'))


# The words gps.Phone.state() uses, in the beat's. A stub, because the real
# thing is test_gps.py's to drive.
class _Phone(object):
    def __init__(self, state, age=None, error=None):
        self.s = {'state': state, 'ageSeconds': age, 'error': error}

    def state(self):
        return dict(self.s)


eq('no --gps is off', SP.gps_now(None), ('off', None, None))
eq('--gps given and refused is lost, with the reason',
   SP.gps_now(None, 'could not use --gps \'x:y\''),
   ('lost', None, 'could not use --gps \'x:y\''))
eq('a fixed phone is ok', SP.gps_now(_Phone('fixed', 1.0))[0], 'ok')
eq('a stale one is stale, with its age', SP.gps_now(_Phone('stale', 300.0))[:2],
   ('stale', 300.0))
eq('a phone that has never handed over a position is lost',
   SP.gps_now(_Phone('looking', None, 'refused'))[0], 'lost')
eq('...and gps.py\'s own error rides along', SP.gps_now(_Phone('looking', None, 'refused'))[2],
   'refused')


# The beat's position: the newest fix whatever its age, judged by gps.py, in
# the journal's seven fields so a page reads a beat's fix as it reads a row's.
class _Latest(object):
    def __init__(self, got):
        self.got = got

    def latest(self):
        return dict(self.got) if self.got else None

    def fix(self):
        return None                 # past twenty seconds fix() has nothing


_stale_fix = {'lat': 33.9526, 'lon': -44.5499, 'ageSeconds': 45.0, 'mode': 3,
              'err': 12.0, 'ok': False, 'why': 'stale', 'freshFor': 0.0,
              'drivingFor': 0.0}
eq('the beat carries the newest fix even once it is stale, judged so',
   SP.beat_fix(_Latest(_stale_fix)),
   {'lat': 33.9526, 'lon': -44.5499, 'gpsAge': 45.0, 'gpsErr': 12.0,
    'gpsMode': 3, 'gpsOk': False, 'gpsWhy': 'stale', 'freshFor': 0.0,
    'speed': None, 'driving': False, 'drivingFor': 0.0})
# ...and the speed and gps.py's word on whether the car is being driven, for
# the panel's driving form, which asks nothing again.
eq('...with its speed, to a tenth, and whether the car is being driven',
   {k: (SP.beat_fix(_Latest(dict(_stale_fix, ok=True, why=None, speed=13.4123,
                                 driving=True))) or {}).get(k, 'absent')
    for k in ('speed', 'driving')},
   {'speed': 13.4, 'driving': True})
# ...and how long gps.py's hold has left on that answer, which the panel ends
# its driving form by once the beats stop coming.
eq('...and how long that answer holds, as gps.py says',
   (SP.beat_fix(_Latest(dict(_stale_fix, ageSeconds=0.4, ok=True, why=None,
                             freshFor=19.6, driving=True, drivingFor=9.6)))
    or {}).get('drivingFor', 'absent'), 9.6)
eq('...and a fresh one says how long it has left inside the rule',
   (SP.beat_fix(_Latest(dict(_stale_fix, ageSeconds=6.5, ok=True, why=None,
                             freshFor=13.5))) or {}).get('freshFor', 'absent'),
   13.5)
eq('...and nothing when no fix has ever come', SP.beat_fix(_Latest(None)), None)
eq('...or when there is no --gps', SP.beat_fix(None), None)
_bud = SP.UpDown(None, asked_gps=True)
eq('UpDown\'s beat carries the fix it is handed, beside the settled word',
   _bud.beat(SP.beat_fix(_Latest(_stale_fix)))['fix']['gpsWhy'], 'stale')

# --- the seen row's window, and the health line it came from -----------------
_hw = SP.Health()
_hw.reset(0.0)
_hw.add({'ms': {'total': 1800}, 'clipped': True}, {'pay': None, 'complete': False})
_hw.add({'ms': {'total': 2100}, 'clipped': False}, {'pay': 16.05, 'complete': True})
_hw.add({'ms': {'total': 1500}, 'clipped': False}, {'pay': 16.05, 'complete': True})
_hw.saw, _hw.kept, _hw.failed, _hw.relocks = 1, 1, 2, 3
_hw.too_bright = True


class _Track(object):
    def __init__(self, lost=False, stalled=False):
        self.s = {'lost': lost, 'stalled': stalled, 'drift': 0.0, 'wander': 0.0}

    def status(self):
        return dict(self.s)


_real_log2 = SP.log
try:
    SP.log = lambda m: None
    _tw = _hw.report(SP.HEALTH_EVERY + 1.0, _Track(stalled=True),
                     type('AScanner', (), {'crop_box': None})())
finally:
    SP.log = _real_log2
eq('the tally carries how the reading went in the window (%r)' % (_tw,),
   dict((k, _tw.get(k)) for k in ('reads', 'failed', 'complete', 'noPay',
                                  'clipped', 'medianMs', 'tooDim', 'tooBright',
                                  'corners', 'relocks')),
   {'reads': 3, 'failed': 2, 'complete': 2, 'noPay': 1, 'clipped': 1,
    'medianMs': 1800, 'tooDim': False, 'tooBright': True, 'corners': 'stuck',
    'relocks': 3})
eq('corners lost', SP.corners_word({'lost': True, 'stalled': True}), 'lost')
eq('corners held', SP.corners_word({'lost': False, 'stalled': False}), 'held')
# ...and the window where every read raised, which still reaches the journal
# when it inherited a card from the window before.
_hf = SP.Health()
_hf.reset(0.0)
_hf.failed, _hf.saw, _hf.relocks = 4, 1, 2
_hf.too_dim = True
try:
    SP.log = lambda m: None
    _tf = _hf.report(SP.HEALTH_EVERY + 1.0, None,
                     type('AScanner', (), {'crop_box': None})())
finally:
    SP.log = _real_log2
ok_('a window whose every read failed is still worth recording',
    SP.worth_recording(_tf))
# Every field the healthy window's row has, so the two rows read alike — and
# asked for by name: a None from .get() would pass for "no median" and for "the
# branch never wrote one" alike, which is how the first version of this check
# passed with the fields left off altogether.
eq('...and its row says so in the same fields, with no median to give and '
   'nothing tracking', dict((k, _tf.get(k, 'missing')) for k in
                            ('reads', 'failed', 'complete', 'noPay', 'clipped',
                             'medianMs', 'tooDim', 'tooBright', 'corners', 'relocks')),
   {'reads': 0, 'failed': 4, 'complete': 0, 'noPay': 0, 'clipped': 0,
    'medianMs': None, 'tooDim': True, 'tooBright': False, 'corners': None,
    'relocks': 2})

# --- keeping the picture the reader was given --------------------------------
#
# The journal keeps what the OCR produced; it cannot keep what the OCR was
# looking at, and that is the half every question about read quality needs.
# Written to an SD card in a car, so what matters as much as keeping them is
# that they cannot pile up and that a failure to write one is never fatal.
import numpy as _np

_scanwork = tempfile.mkdtemp()
_where = SP.scan_dir(os.path.join(_scanwork, 'offers.jsonl'))
eq('pictures go beside the journal, not into the repo',
   os.path.dirname(_where), _scanwork)

_card = _np.full((60, 40), 128, dtype=_np.uint8)
# --- the card pictures, written off the camera loop (SP.ScanWriter) ----------
#
# save_scan's JPEG encode, SD write and prune ran on the loop, on the reads
# that land a row. Handed to a thread now: the loop never waits, the order is
# kept, a full queue drops the oldest waiting, and the stop writes the rest.
_sw_go = _threading.Event()
_sw_done = []


def _sw_save(image, offer_id, where, at=None, keep=None, text=None):
    _sw_go.wait(5)
    _sw_done.append((offer_id, at, _threading.current_thread().name))
    return 'path'


_sw = SP.ScanWriter(waiting=3, save=_sw_save)
eq('[scans] no thread until there is a picture to write', _sw._thread, None)
_sw_took = [_sw.save(np.zeros((4, 4), np.uint8), 'o0', '/nowhere')]
for _ in range(200):                   # the first taken up by the writer, and stuck
    if not _sw._queue:
        break
    time.sleep(0.01)
_sw_t0 = time.monotonic()
_sw_took += [_sw.save(np.zeros((4, 4), np.uint8), 'o%d' % _i, '/nowhere') for _i in range(1, 6)]
_sw_spent = time.monotonic() - _sw_t0
ok_('[scans] six pictures handed over while the card is stuck, and the caller never waited '
    '(%.3f s)' % _sw_spent, _sw_took == [True] * 6 and _sw_spent < 0.5)
eq('[scans] ...no picture and no offer are not taken', (_sw.save(None, 'x', '/n'),
                                                        _sw.save(np.zeros(1), '', '/n')),
   (False, False))
_sw_go.set()
_sw.close()
_sw_ids = [d[0] for d in _sw_done]
# The first was already on the writer when the rest arrived; of the five that
# waited behind it, three fit, so the two oldest waiting went.
eq('[scans] full, the oldest waiting is dropped, the rest written in order, all by the stop '
   '(%r)' % _sw_ids, (_sw_ids, _sw.dropped), (['o0', 'o3', 'o4', 'o5'], 2))
eq('[scans] ...on the writer\'s own thread, stamped when each was handed over',
   (sorted(set(d[2] for d in _sw_done)),
    all(isinstance(d[1], float) and d[1] <= time.time() for d in _sw_done)),
   (['scan-writer'], True))
eq('[scans] ...and once stopped it takes nothing more', _sw.save(np.zeros(1), 'late', '/n'),
   False)

_first = SP.save_scan(_card, 'offer-a', _where, at=1_700_000_000.0)
ok_('a card picture is written', bool(_first) and os.path.exists(_first))
ok_('...named after the offer it belongs to, so the row can find it',
    'offer-a' in os.path.basename(_first))
ok_('...and stamped, so sorting the names sorts them by time',
    os.path.basename(_first).split('-')[0].isdigit())

# An id from a card is not a filename. Nothing on the rig makes one with a
# slash in it today, and "today" is not a guarantee worth writing a path on.
_odd = SP.save_scan(_card, '../../etc/passwd', _where, at=1_700_000_001.0)
ok_('an id that is not a filename cannot escape the directory', bool(_odd))
if _odd:
    eq('...it stays where it was put', os.path.dirname(_odd), _where)
    ok_('...with the path characters taken out',
        '/' not in os.path.basename(_odd)[14:])

# Nothing to write is not an error; it is an ordinary read with no card in it.
eq('no picture means nothing is written', SP.save_scan(None, 'x', _where), None)
eq('no offer means nothing is written', SP.save_scan(_card, '', _where), None)

# Never fatal. This is evidence, not the job — a directory that cannot be
# written must not end a shift.
eq('an unwritable place is survived, not raised',
   SP.save_scan(_card, 'offer-b', '/proc/nope/scans'), None)

# The cap. A long shift must not outgrow the card it is written to, and the
# oldest are the ones worth losing.
for _i in range(12):
    SP.save_scan(_card, 'many-%02d' % _i, _where, at=1_700_001_000.0 + _i, keep=5)
_left = sorted(n for n in os.listdir(_where) if n.endswith('.jpg'))
eq('the oldest pictures go first', len(_left), 5)
ok_('...and the ones kept are the newest',
    all('many-' in n for n in _left) and 'many-11' in _left[-1])
shutil.rmtree(_scanwork, ignore_errors=True)

# --- which crop a read came through ------------------------------------------
#
# A payout read off a card the rig went looking for above the drawn card box
# is a different claim from one the driver's own box held (pipeline._look,
# cardfind.py), and every place that reports a read says which it was.
eq('a read through a card found above the box says so on the wire',
   emitted(sample_rate, sample_parsed, True, crop_from='found').get('cropFrom'), 'found')
eq('...and every other read says "drawn"',
   emitted(sample_rate, sample_parsed, True).get('cropFrom'), 'drawn')

_hr = SP.Health()
_hr.reset(0.0)
_hr.add({'ms': {'total': 900}, 'clipped': False, 'cropFrom': 'found'},
        {'pay': 14.48, 'complete': True})
_hr.add({'ms': {'total': 800}, 'clipped': True, 'cropFrom': 'drawn'},
        {'pay': None, 'complete': False})
_hr.saw = 1
_said_hr = []
try:
    SP.log = _said_hr.append
    _tr = _hr.report(SP.HEALTH_EVERY + 1.0, None, type('AScanner', (), {'crop_box': None})())
finally:
    SP.log = _real_log2
eq('the tally counts reads rescued off a found card beside the clipped ones',
   (_tr.get('rescued'), _tr.get('clipped')), (1, 1))
ok_('...and the health line says it in words (%r)' % _said_hr[-1:],
    any('1 read the payout off a taller card found above the card box' in l
        for l in _said_hr))
eq('...and a window with no raised box says nothing of one, and counts none',
   ([l for l in _said_hr if ' raised +' in l], _tr.get('raised'), _tr.get('raisedMs')),
   ([], 0, None))

# ...and the DoorDash stops card's raised re-read (the owner's snaps of 31
# Oct; pipeline.Scanner._look): its Pi cost was an estimate, so the reads that
# raised the box are counted with their median extra ms, kept or refused —
# on the health line after the rescued count, in the tally (the `seen` row
# and a Snap's reader.json), and only in a window that had one.
_hq = SP.Health()
_hq.reset(0.0)
_hq.add({'ms': {'total': 2600, 'raise': 1180.4}, 'clipped': False, 'cropFrom': 'found'},
        {'pay': 14.10, 'complete': True})
_hq.add({'ms': {'total': 2400, 'raise': 1290.0}, 'clipped': False, 'cropFrom': 'drawn'},
        {'pay': None, 'complete': False})
_hq.add({'ms': {'total': 1400, 'raise': 1100.0}, 'clipped': False, 'cropFrom': 'found'},
        {'pay': 14.10, 'complete': True})
_hq.add({'ms': {'total': 1300, 'raise': None}, 'clipped': False, 'cropFrom': 'drawn'},
        {'pay': 9.0, 'complete': True})
_said_hq = []
try:
    SP.log = _said_hq.append
    _tq = _hq.report(SP.HEALTH_EVERY + 1.0, None, type('AScanner', (), {'crop_box': None})())
finally:
    SP.log = _real_log2
eq('the reads that raised the box are counted with their median extra ms, a refused raise '
   'included and a read that did not raise left out',
   (_tq.get('raised'), _tq.get('raisedMs')), (3, 1180))
ok_('...and the health line says "3 raised +1180ms median" after the rescued count, its '
    'other parts unchanged (%r)' % _said_hq[-1:],
    any(': 4 reads, 3 complete; median 2400ms;' in l
        and '; 2 read the payout off a taller card found above the card box; '
            '3 raised +1180ms median;' in l for l in _said_hq))
eq('...and a new window starts with none',
   (_hq.counters(SP.HEALTH_EVERY + 2.0)['raised'],
    _hq.counters(SP.HEALTH_EVERY + 2.0)['raisedMs']), (0, None))

# ...and the reads whose payout came off the crop the card's last rescue found,
# read first (pipeline.CARD_BOX_FOR, `cardBox` 'kept'): counted, said after the
# raised count as "N via the card's last box", every other part of the line as
# it was; in the tally as `cardBox`; nothing in a window with none.
_hk = SP.Health()
_hk.reset(0.0)
_hk.add({'ms': {'total': 2600, 'raise': 1180.0}, 'clipped': False, 'cropFrom': 'found'},
        {'pay': 14.10, 'complete': True})
for _ms in (900, 950):
    _hk.add({'ms': {'total': _ms, 'raise': None, 'cardBox': _ms - 10}, 'clipped': False,
             'cropFrom': 'found', 'cardBox': 'kept'}, {'pay': 14.10, 'complete': True})
_hk.add({'ms': {'total': 1300, 'raise': None}, 'clipped': False, 'cropFrom': 'drawn',
         'cardBoxSaid': 'it reads a different miles from the card it was learned on'},
        {'pay': 9.0, 'complete': True})
_said_hk = []
try:
    SP.log = _said_hk.append
    _tk = _hk.report(SP.HEALTH_EVERY + 1.0, None, type('AScanner', (), {'crop_box': None})())
finally:
    SP.log = _real_log2
eq('the reads kept through the card\'s last box are counted, a refused one left out',
   _tk.get('cardBox'), 2)
ok_('...and the health line says "2 via the card\'s last box" after the raised count, the '
    'parts before it unchanged (%r)' % _said_hk[-1:],
    any(': 4 reads, 4 complete; median 1300ms;' in l
        and '; 3 read the payout off a taller card found above the card box; '
            '1 raised +1180ms median; 2 via the card\'s last box' in l for l in _said_hk))
ok_('...and a window with none says nothing of it',
    not any('last box' in l for l in _said_hq) and _tq.get('cardBox') == 0)

# ...and what the reads past the box waited for the rest of the chain, now
# that its next read is started ahead on a spare core (pipeline's
# _SPARE_WORKERS): `ms['find']` on a read the finder was asked on or whose
# payout a rescue found, not one kept through the card's last box nor one
# that never went past the box; said last of the rescue's figures, every
# part before it unchanged, and nothing in a window with none.
_hw = SP.Health()
_hw.reset(0.0)
_hw.add({'ms': {'total': 2600, 'raise': None, 'find': 1800.4}, 'clipped': False,
         'cropFrom': 'found', 'rescuedBy': 'finder'}, {'pay': 14.10, 'complete': True})
_hw.add({'ms': {'total': 2500, 'raise': None, 'find': 1500.0}, 'clipped': False,
         'cropFrom': 'drawn', 'finder': 'not sure: not solid'}, {'pay': None, 'complete': False})
_hw.add({'ms': {'total': 900, 'raise': None, 'find': 2.0, 'cardBox': 890}, 'clipped': False,
         'cropFrom': 'found', 'cardBox': 'kept'}, {'pay': 14.10, 'complete': True})
_hw.add({'ms': {'total': 1300, 'raise': None, 'find': 0.1}, 'clipped': False,
         'cropFrom': 'drawn', 'finder': None}, {'pay': 9.0, 'complete': True})
_said_hw = []
try:
    SP.log = _said_hw.append
    _tw = _hw.report(SP.HEALTH_EVERY + 1.0, None, type('AScanner', (), {'crop_box': None})())
finally:
    SP.log = _real_log2
eq('the reads past the box are counted with their median wait, a kept or unrescued read left out',
   (_tw.get('rescueWait'), _tw.get('rescueWaitMs')), (2, 1800))
ok_('...and the health line says "2 rescues waited +1800ms median" after the last box (%r)'
    % _said_hw[-1:],
    any(': 4 reads, 3 complete; median 2500ms;' in l
        and "; 2 read the payout off a taller card found above the card box; "
            "1 via the card's last box; 2 rescues waited +1800ms median;" in l
        for l in _said_hw))
ok_('...and a window with none says nothing of it, and counts none',
    not any('waited' in l for l in _said_hq + _said_hk) and _tq.get('rescueWait') == 0
    and _tq.get('rescueWaitMs') is None)

# --- [time] where a live read's time goes (ReadTimes) ------------------------
#
# The owner's Pi read an Uber card in 392 ms on the bench (tools/pi_bench.py)
# and the road's health lines said 847-975 ms median idle, 1.7-2.4 s on shift,
# with scan_pi.py at 42-72% of one core. Each read's hand-overs are timed and
# the window's medians said as ONE part of the line, only when the time
# outside the read itself reaches TIME_SAY_MS or a read ran beside a label
# read; the figures ride the `seen` row's `time` either way. Invented reads.
_rt = SP.ReadTimes()
for _w, _q in ((640.0, 170.0), (600.0, 190.0), (620.0, 180.0)):
    _rt.add({'wait': _w, 'held': 0.0, 'queue': _q, 'pair': 33.0, 'age': 240.0,
             'warp': 40.0, 'read': 390.0, 'acc': 4.0, 'tell': 10.0})
_rt.add({'wait': 0.0, 'read': 1200.0, 'warp': None}, overlapped=True, whole=True)
_rt.labels = 2
eq('[time] each stage\'s median over the reads that had it, a missing figure not counted',
   _rt.medians(), {'wait': 620, 'held': 0, 'queue': 180, 'pair': 33, 'age': 240, 'warp': 40,
                   'read': 390, 'acc': 4, 'tell': 10})
eq('[time] the part: the stages in order, a 0 ms one left out, then the counts, then the CPU',
   _rt.part(63, 1.2),
   'time: wait 620 queue 180 pair 33 age 240 warp 40 read 390 acc 4 tell 10 ms median; '
   '1 overlapped a label read, 2 label reads, 1 nav/planner read; cpu 63%, load 1.20')
eq('[time] ...and the row\'s figures, every stage kept', _rt.counters(63, 1.2),
   {'waitMs': 620, 'heldMs': 0, 'queueMs': 180, 'pairMs': 33, 'ageMs': 240, 'warpMs': 40,
    'readMs': 390, 'accMs': 4, 'tellMs': 10, 'n': 4, 'overlapped': 1, 'labelReads': 2,
    'wholeReads': 1, 'cpuPct': 63, 'load1': 1.2})
_quiet = SP.ReadTimes()
_quiet.add({'wait': 30.0, 'queue': 5.0, 'warp': 20.0, 'read': 380.0, 'acc': 3.0, 'tell': 4.0,
            'age': 900.0})
eq('[time] a window whose reads lost under TIME_SAY_MS outside the read says nothing — the '
   'frame\'s age is pair and queue again and not added twice', (_quiet.outside(), _quiet.part(40, 0.5)),
   (62, None))
eq('[time] ...and nothing timed is no part and no row figure',
   (SP.ReadTimes().part(10, 0.1), SP.ReadTimes().counters(10, 0.1)), (None, None))
# Through Health: the part after the rescue's figures, every part before it
# as it was, and `time` in the tally; a window with nothing worth a part says
# nothing more than before.
_ht = SP.Health()
_ht.reset(0.0)
_ht.add({'ms': {'total': 430, 'warp': 40}, 'clipped': False}, {'pay': 9.0, 'complete': True})
_ht.times = _rt
_said_ht = []
try:
    SP.log = _said_ht.append
    _tt = _ht.report(SP.HEALTH_EVERY + 1.0, None, type('AScanner', (), {'crop_box': None})())
finally:
    SP.log = _real_log2
ok_('[time] the health line carries the part after the reads\' own figures, the parts before '
    'it unchanged (%r)' % _said_ht[-1:],
    any(l.startswith('health over 121s: 1 reads, 1 complete; median 430ms; time: wait 620 '
                     'queue 180 ') for l in _said_ht))
eq('[time] ...and the tally carries the figures for the row',
   {k: (_tt.get('time') or {}).get(k) for k in ('n', 'waitMs', 'readMs', 'overlapped')},
   {'n': 4, 'waitMs': 620, 'readMs': 390, 'overlapped': 1})
ok_('[time] ...and a window whose reads were quick outside the read says nothing of time',
    not any('time:' in l for l in _said_hq + _said_hk + _said_hw))
# --- [slots] the engines' gate, seen working (PL.OCR_SLOTS; ocr_gate) ---------
#
# Each read's own wait for an engine slot (`ms['slot']`) and the window's
# label and spare-link engine calls held back for a card read's, said as one
# part after the `time:` part: when the gate held anything back, or beside a
# `time:` part; the figures on the tally (`ocr`, for the `seen` row) either
# way. Invented figures.
_gw = {'card': {'asks': 90, 'waited': [4.0]},
       'spare': {'asks': 2, 'waited': [179.0]},
       'label': {'asks': 12, 'waited': [180.0, 210.0, 250.0, 300.0]},
       'spent': {0: 10.0, 1: 50.0, 2: 60.0}, 'stopped': 2}
_gf = SP.ocr_gate(2, [0.0] * 38 + [20.0, 35.0, 60.0], _gw)
eq('[slots] the figures: the slots, each read\'s wait median and those that waited, and the '
   'label\'s and the spare links\' engine calls held back',
   _gf, {'slots': 2, 'reads': 41, 'readsWaited': 3, 'readWaitMs': 0, 'readsWaitedMs': 35,
         'stopped': 2, 'labelAsks': 12, 'labelWaited': 4, 'labelWaitMs': 250,
         'spareAsks': 2, 'spareWaited': 1, 'spareWaitMs': 179,
         'engines': {'1': 42, '2': 50}})
eq('[slots] ...said as one part', SP.ocr_gate_part(_gf),
   'ocr slots 2, reads waited 0ms median (3 of 41 waited, +35ms median), label OCRs 4 of 12 '
   'waited +250ms median, spare OCRs 1 of 2 waited +179ms median, 2 stopped as dropped, '
   'engines at once 1:42% 2:50%')
_gq = SP.ocr_gate(2, [0.0, 0.0], {'card': {'asks': 2, 'waited': []},
                                  'spare': {'asks': 0, 'waited': []},
                                  'label': {'asks': 3, 'waited': []}, 'stopped': 0})
eq('[slots] a window the gate held nothing back in says nothing of it, unless a time: part '
   'was said',
   (SP.ocr_gate_part(_gq), SP.ocr_gate_part(_gq, time_said=True)),
   (None, 'ocr slots 2, reads waited 0ms median (0 of 2 waited), label OCRs 0 of 3 waited'))
_go = SP.ocr_gate(0, [0.0], {})
eq('[slots] ...and with the gate off (UBERSCAN_OCR_SLOTS=0), "ocr slots off" beside a time: '
   'part, nothing otherwise',
   (SP.ocr_gate_part(_go, time_said=True), SP.ocr_gate_part(_go)), ('ocr slots off', None))
# Through Health: the read's `ms['slot']` counted (not a dark-skipped read's),
# the part after the reads' own figures, every part before it as it was.
_was_waits = PL.ocr_slot_waits
try:
    PL.ocr_slot_waits = lambda reset=True: _gw
    _hg = SP.Health()
    _hg.reset(0.0)
    _hg.add({'ms': {'total': 430, 'warp': 40, 'slot': 0.0}, 'clipped': False},
            {'pay': 9.0, 'complete': True})
    _hg.add({'ms': {'total': 470, 'warp': 40, 'slot': 35.0}, 'clipped': False},
            {'pay': 9.0, 'complete': True})
    _hg.add({'ms': {'total': 1, 'slot': 900.0}, 'clipped': False, 'skipped': 'dark'},
            {'pay': None, 'complete': False})
    _said_hg = []
    SP.log = _said_hg.append
    _tg = _hg.report(SP.HEALTH_EVERY + 1.0, None, type('AScanner', (), {'crop_box': None})())
finally:
    SP.log = _real_log2
    PL.ocr_slot_waits = _was_waits
eq('[slots] the tally carries the gate\'s figures for the row, a dark-skipped read\'s left out',
   {k: (_tg.get('ocr') or {}).get(k) for k in ('slots', 'reads', 'readsWaited', 'labelWaited')},
   {'slots': PL.ocr_slots(), 'reads': 2, 'readsWaited': 1, 'labelWaited': 4})
ok_('[slots] ...and the health line says it after the reads\' own figures, the parts before it '
    'unchanged (%r)' % _said_hg[-1:],
    any(l.startswith('health over 121s: 3 reads, 2 complete; median 470ms; ')
        and ('; ocr slots %d, reads waited 35ms median (1 of 2 waited, +35ms median), '
                       'label OCRs 4 of 12 waited +250ms median, spare OCRs 1 of 2 waited '
                       '+179ms median, 2 stopped as dropped, engines at once 1:42%% 2:50%%;'
                       % PL.ocr_slots()) in l
        for l in _said_hg))
ok_('[slots] ...and the windows above, whose gate held nothing back, say nothing of it',
    not any('ocr slots' in l for l in _said_hq + _said_hk + _said_hw))
_ht.slot_ms = []
# This process's CPU, as a share of one core over the window: worked off the
# process clock, not the caller's `now`, and None over too short a window.
_was_cpu = SP.process_cpu
try:
    _cpu = [(100.0, 50.0)]
    SP.process_cpu = lambda: _cpu[0]
    _hc = SP.Health()
    _cpu[0] = (220.0, 125.6)
    _share = _hc.cpu_share()
    _cpu[0] = (100.5, 50.4)
    _short = _hc.cpu_share()
finally:
    SP.process_cpu = _was_cpu
eq('[time] the CPU share is this process\'s CPU over the window\'s wall time, of one core',
   (_share, _short), (63, None))
ok_('[time] the load average is a number or None, never an exception',
    SP.load_average() is None or isinstance(SP.load_average(), float))
# The motion gate's own wait (pipeline's Scanner.gate_ms): the first moving
# frame to the frame it settled on, on the monotonic clock.
_gs = PL.Scanner()
_still = np.zeros((90, 160), np.uint8)
_moved = np.full((90, 160), 200, np.uint8)
_gs.should_read(_still)
_gs.should_read(_still)
_gs.should_read(_moved)
time.sleep(0.05)
_fired = _gs.should_read(_moved)
eq('[time] the gate fired on the frame the picture settled, and timed the wait from the first '
   'that moved', (_fired, _gs.gate_ms is not None and 45.0 <= _gs.gate_ms < 2000.0), (True, True))


# The scanner's side of "the same card": the accumulator's episode. A read
# kept through the remembered crop in ANOTHER episode — a card on the same
# journey with a different payout, which the crop reads perfectly well — forgets
# it, so the new card's next read starts from the box and learns its own.
class _BoxScanner(object):
    def __init__(self):
        self.card_box, self.forgot = {'box': [0, 0.35, 1, 0.63]}, None

    def forget_card_box(self, why):
        self.card_box, self.forgot = None, why


_bs = _BoxScanner()
_be = SP.card_box_episode(_bs, {'cropFrom': 'found', 'rescuedBy': 'finder'}, {'episode': 4}, None)
_be2 = SP.card_box_episode(_bs, {'cropFrom': 'found', 'cardBox': 'kept'}, {'episode': 4}, _be)
eq('the crop is for the episode it was learned in, and kept by a read of that episode',
   (_be, _be2, _bs.card_box is not None), (4, 4, True))
_be3 = SP.card_box_episode(_bs, {'cropFrom': 'found', 'cardBox': 'kept'}, {'episode': 5}, _be2)
eq('...and a read kept through it in another episode forgets it, saying why',
   (_be3, _bs.card_box, _bs.forgot), (None, None, 'the accumulator started another card'))
eq('...and with no crop remembered there is no episode to keep',
   SP.card_box_episode(_bs, {'cropFrom': 'found'}, {'episode': 6}, 4), None)

# ...and a box drawn by hand forgets it: new corners put the crop somewhere else.
_bm = _BoxScanner()
_bm.quad = _bm.roi = _bm.fixed_card_share = _bm.card_share = None
SP.use_manual_box(_bm, [[0, 0], [100, 0], [100, 200], [0, 200]], [0.0, 0.44, 1.0, 0.54])
eq('a box drawn by hand forgets the remembered crop', (_bm.card_box, _bm.forgot),
   (None, 'the box was drawn again'))

# --- the setup line says whether the finder will ever be asked ----------------
_off_args = type('Args', (), {'no_card_find': True})()
_on_args = type('Args', (), {'no_card_find': False})()
eq('--no-card-find turns the finder off, and says so',
   SP.card_finder_off({}, _off_args), '--no-card-find')
eq('...as does "cardFinder": false in the config',
   SP.card_finder_off({'cardFinder': False}, _on_args), 'cardFinder is false in the config')
eq('...and nothing else does', SP.card_finder_off({'cardFinder': True}, _on_args), None)
_drawn = type('S', (), {'roi': [0.021, 0.544, 0.941, 0.456]})()
ok_('the setup line names the reason it is off',
    SP.card_finder_says(_drawn, '--no-card-find').startswith('card finder OFF (--no-card-find)'))
ok_('...says it is on, with a card box that has room above it',
    SP.card_finder_says(_drawn, None).startswith('card finder on'))
ok_('...and idle with no card box, or one from the top of the screen box',
    SP.card_finder_says(type('S', (), {'roi': None})(), None).startswith('card finder idle')
    and SP.card_finder_says(type('S', (), {'roi': [0, 0, 1, 0.5]})(), None)
    .startswith('card finder idle: the card box starts at the top'))

# --- the reads that showed a payout and no journey ----------------------------
eq('a read with a payout and no journey is the one the unparsed folder keeps',
   SP.read_why({'clipped': False}, {'pay': 7.25, 'complete': False}), SP.NO_JOURNEY)
eq('...not one with no payout', SP.read_why({}, {'pay': None, 'complete': False}),
   'no payout in the crop')
eq('...nor one whose payout was clipped',
   SP.read_why({'clipped': True}, {'pay': None, 'complete': False}),
   'the payout sat against the top edge of the crop')
eq('...and a complete read has nothing to say', SP.read_why({}, {'pay': 7.25, 'complete': True}),
   None)
# The comment beside UNPARSED_DIR quotes read_why's words to say which reads
# land there, and quoted them as "a payout and no journey" — words the log has
# never printed, so a driver grepping the log for them found nothing. Held to
# the constant: whatever NO_JOURNEY says, that comment says.
_ud = open(SP.__file__, encoding='utf-8').read()
_ud = _ud[_ud.index('# ...and the cards that showed a payout'):_ud.index('\nUNPARSED_DIR = ')]
eq('the comment beside UNPARSED_DIR quotes read_why\'s words, and only those',
   re.findall(r'"(a payout[^"]*)"', _ud), [SP.NO_JOURNEY])

_uw = tempfile.mkdtemp()
_pic = SP.save_scan(_card, 'ep3', _uw, at=1_700_000_000.0, text='$7.25\nTap to see more')
ok_('a kept picture can have the reader\'s text beside it, under the same name',
    _pic and open(_pic[:-4] + '.txt').read() == '$7.25\nTap to see more')
for _i in range(4):
    SP.save_scan(_card, 'ep%d' % (10 + _i), _uw, at=1_700_000_100.0 + _i, keep=2,
                 text='card %d' % _i)
eq('...and the cap takes each text with its picture',
   sorted(os.listdir(_uw)),
   sorted(['%013d-ep%d.%s' % (1_700_000_100_000 + 1000 * _i, 10 + _i, ext)
           for _i in (2, 3) for ext in ('jpg', 'txt')]))
shutil.rmtree(_uw, ignore_errors=True)

# --- "read the screen in front of you as a destination" --------------------
#
# The fourth request the web side makes of the camera side, and the only one
# about what a read MEANS rather than where to point. An offer card does not say
# where a delivery ends - 106 of this driver's 604 cards print "Customer
# dropoff" and no address - so the address is on the screen after the accept and
# this is the driver saying so.
#
# Held to the contract handoff.clear states, because a request left lying
# around is not a stale picture, it is a button that fires later for no reason
# the driver can see.
import handoff as _HO                                          # noqa: E402

_HO.clear(_HO.DROPOFF)
eq('nothing asked for, nothing to do', SP.dropoff_requested(), None)

for _where in _HO.candidates(_HO.DROPOFF):
    open(_where, 'w').close()
_left = SP.dropoff_requested()
ok_('a request written anywhere is seen (%r left)' % (_left,),
    _left is not None and 0 < _left <= SP.DROPOFF_WINDOW)
eq('...and is taken exactly once', SP.dropoff_requested(), None)
eq('...from every place it could have been left',
   [os.path.exists(p) for p in _HO.candidates(_HO.DROPOFF)],
   [False] * len(_HO.candidates(_HO.DROPOFF)))

# ...but only while it can still be about the screen in front of the camera.
#
# /api/dropoff writes the file and answers ok whether or not a scanner is
# listening, and /dev/shm outlives a scanner restart. A press made while this
# process was down was honoured whenever it came back — against whatever was on
# the phone by then, filed as ASKED, onto the order in the car or the card on
# the slot, in a journal that cannot be corrected. A press older than its own
# window is refused, cleared, and the log says so.
_said = []
_real_log = SP.log
SP.log = _said.append
try:
    _now = time.time()
    for _age, _name in ((SP.DROPOFF_WINDOW + 30, 'a press from before the scanner was listening'),
                        (-600, 'a press stamped ahead of a clock that has since stepped back')):
        del _said[:]
        _HO.clear(_HO.DROPOFF)
        open(_HO.path(_HO.DROPOFF), 'w').close()
        os.utime(_HO.path(_HO.DROPOFF), (_now - _age, _now - _age))
        eq('%s is not acted on' % _name, SP.dropoff_requested(now=_now), None)
        eq('...is cleared, so it cannot fire later either',
           [os.path.exists(p) for p in _HO.candidates(_HO.DROPOFF)],
           [False] * len(_HO.candidates(_HO.DROPOFF)))
        ok_('...and the log says it was ignored (%r)' % (_said[-1:],),
            any('ignored a destination request' in m for m in _said))
    # ...and the refusal is an AGE, not a reflex: a press a moment old, and one
    # right at the edge of the window, are both still the driver's.
    for _age in (0.5, SP.DROPOFF_WINDOW - 0.5):
        del _said[:]
        open(_HO.path(_HO.DROPOFF), 'w').close()
        os.utime(_HO.path(_HO.DROPOFF), (_now - _age, _now - _age))
        _left = SP.dropoff_requested(now=_now)
        ok_('a press %.1fs old is still taken (%r left)' % (_age, _left),
            _left is not None)
        # ...with what is left of ITS window, so the test that let it in and
        # the window it opens are one predicate, anchored to the press.
        ok_('...for the %.1fs left of its own window, not a fresh one'
            % (SP.DROPOFF_WINDOW - _age),
            _left is not None
            and abs(_left - (SP.DROPOFF_WINDOW - _age)) < 0.01)
        eq('...silently', _said, [])
    # The edge itself: a press exactly its window old has nothing left to read
    # in, and a 0.0 handed back would be a press taken with no window at all.
    del _said[:]
    open(_HO.path(_HO.DROPOFF), 'w').close()
    os.utime(_HO.path(_HO.DROPOFF),
             (_now - SP.DROPOFF_WINDOW, _now - SP.DROPOFF_WINDOW))
    eq('a press exactly its window old is not taken with nothing left',
       SP.dropoff_requested(now=_now), None)
finally:
    SP.log = _real_log
    _HO.clear(_HO.DROPOFF)

# ...and a press written WHILE the loop ages it is the driver's too. server.js
# writes it when the driver presses and the loop ages whatever is there when it
# passes, and nothing orders the two. handoff.age read the clock and then
# stat'd, so a press landing between the two came back negative and was
# refused here as "stamped 0s ahead of the clock": cleared, logged, and the ⌖
# did nothing. Put exactly there on demand, as test_handoff.py puts it: the
# press is written straight after the first thing age() reads, the clock or
# the stat, a millisecond after the clock's moment, and the loop's next pass
# is half a second on. Asked the way main() asks, with no `now`.
class _Beside(object):
    """The process beside the loop: it writes the press straight after the
    first of age()'s reads."""

    def __init__(self, where, at):
        self.where, self.at, self.passes, self.wrote = where, at, 0, False

    def _then_write(self):
        if not self.wrote:
            self.wrote = True
            open(self.where, 'w').close()
            os.utime(self.where, (self.at + 0.001, self.at + 0.001))

    def time(self):                                     # handoff's time.time
        now = self.at + 0.5 * self.passes
        self._then_write()
        return now

    def stat(self, where):                              # handoff's os.stat
        try:
            return os.stat(where)
        finally:
            self._then_write()


class _OsBut(object):
    """`os` as handoff sees it, with the stat swapped for `stat`."""

    def __init__(self, stat):
        self.stat = stat

    def __getattr__(self, name):
        return getattr(os, name)


_racedir, _racehere = tempfile.mkdtemp(), tempfile.mkdtemp()
_wasdir = os.environ.get(_HO.ENV_DIR)
_realhere, _realtime, _realos, _real_log = _HO.HERE, _HO.time, _HO.os, SP.log
_said, _raced = [], []
try:
    os.environ[_HO.ENV_DIR] = _racedir
    _HO.HERE = _racehere
    _beside = _Beside(_HO.path(_HO.DROPOFF), 1790000000.0)
    _HO.time, _HO.os, SP.log = _beside, _OsBut(_beside.stat), _said.append
    for _pass in (0, 1):
        _beside.passes = _pass
        _left = SP.dropoff_requested()
        _raced.append(None if _left is None else round(_left, 3))
finally:
    _HO.HERE, _HO.time, _HO.os, SP.log = _realhere, _realtime, _realos, _real_log
    if _wasdir is None:
        os.environ.pop(_HO.ENV_DIR, None)
    else:
        os.environ[_HO.ENV_DIR] = _wasdir
    shutil.rmtree(_racedir, ignore_errors=True)
    shutil.rmtree(_racehere, ignore_errors=True)
eq('a ⌖ press written while the loop ages it is taken on the next pass, with '
   'what is left of its window, not dropped as stamped ahead of the clock',
   (_raced, _said), ([None, round(SP.DROPOFF_WINDOW - 0.499, 3)], []))

# --- a cost per mile typed on a screen, taken once and never lost -----------
#
# POST /api/settings renames its request onto one name. The taker used to read
# that file and then clear every place it might be, so a second POST landing
# between the read and the clear - a driver who typed 0.4, left the box, came
# back and made it 0.45 - was deleted unread, after the route had answered ok
# and the keypad had said the rig had it. Here the second one lands at exactly
# that moment: as the taker opens the first.
_HO.clear(_HO.SETTINGS)
eq('no cost asked for, nothing to do', SP.settings_requested(), None)


def _post_cost(cost):
    """What server.js does: a temporary of its own, renamed onto the name."""
    _tmp = _HO.path(_HO.SETTINGS) + '.test-part'
    with open(_tmp, 'w') as _fh:
        json.dump({'costPerMile': cost}, _fh)
    os.replace(_tmp, _HO.path(_HO.SETTINGS))


_landed = []


def _open_while_posting(path, *a, **k):
    _fh = open(path, *a, **k)
    if not _landed and 'settings' in os.path.basename(path):
        _landed.append(path)
        _post_cost(0.45)
    return _fh


_post_cost(0.4)
SP.open = _open_while_posting
try:
    _first = SP.settings_requested()
finally:
    del SP.open
eq('a cost typed is taken', _first, 0.4)
ok_('...(the second one landed while the first was being read)', _landed)
eq('...and one that landed while it was being taken is taken next, not '
   'deleted unread', SP.settings_requested(), 0.45)
eq('...once', SP.settings_requested(), None)
eq('...leaving nothing behind in either place',
   sorted(f for _d in set(os.path.dirname(p) for p in _HO.candidates(_HO.SETTINGS))
          for f in os.listdir(_d) if 'settings' in f and 'taken' in f), [])
_HO.clear(_HO.SETTINGS)

# It opens a window rather than taking one reading. The driver presses the
# button and THEN gets the destination onto the screen, and the phone sits
# perfectly still showing it - which is precisely what the motion gate scores as
# nothing happening, so a single read at the moment of the press would
# photograph whatever was there before.
eq('the window is long enough for a person to work a phone',
   SP.DROPOFF_WINDOW >= 5.0, True)
eq('...and short enough not to still be hunting at the next offer',
   SP.DROPOFF_WINDOW <= 20.0, True)

# What it emits, and what it must NOT. A navigation screen carries no offer, so
# this line has to be incapable of standing in for a verdict: the driving screen
# treats anything with `ready` as a reading, and a destination is not one.
_said = []
_was_stdout = sys.stdout


class _Catch(object):
    def write(self, text):
        _said.append(text)

    def flush(self):
        pass


sys.stdout = _Catch()
try:
    SP.emit_dropoff({'line': '1234 Daffodil Ln, Gorrel Springs, GA 90727',
                     'street': '1234 Daffodil Ln', 'city': 'Gorrel Springs',
                     'state': 'GA', 'zip': '90727'}, ms=1200)
finally:
    sys.stdout = _was_stdout
_msg = json.loads(''.join(_said).strip())
eq('the destination goes out on its own line', 'dropoff' in _msg, True)
eq('...carrying what the driver reads to check it',
   _msg['dropoff']['line'], '1234 Daffodil Ln, Gorrel Springs, GA 90727')
eq('...and what the geography is decided on', _msg['dropoff']['zip'], '90727')
eq('...and nothing that could be mistaken for a verdict',
   [k for k in ('ready', 'state', 'perHour', 'pay') if k in _msg], [])
eq('...and a press carries no label', _msg['dropoff']['labelled'], None)
# The label server.js files an unpressed address over the card's end by.
_said[:] = []
sys.stdout = _Catch()
try:
    SP.emit_dropoff({'line': '12 Made Up Way, Ivyhame, GA 90701'}, asked=False,
                    labelled=True)
    SP.emit_dropoff({'line': '12 Made Up Way, Ivyhame, GA 90701'}, asked=True,
                    labelled=True)
finally:
    sys.stdout = _was_stdout
eq('an unpressed address under a Dropoff label goes out labelled \'dropoff\'; a '
   'press never does',
   [(json.loads(l)['dropoff']['asked'], json.loads(l)['dropoff']['labelled'])
    for l in ''.join(_said).splitlines() if l.strip()],
   [(False, 'dropoff'), (True, None)])
# ...and the place the phone printed for the stop, where the read gave one
# (OP.sheet_dropoff's `place`): the held end is searched by it when the NucBox
# has the street and not the door (server.js searchHeldPlace, the owner's
# decision of 17 Oct). None from a read that gave none. Invented.
_said[:] = []
sys.stdout = _Catch()
try:
    SP.emit_dropoff({'line': '1000 Quarry Rd NW, Ivyhame', 'street': '1000 Quarry Rd NW',
                     'city': 'Ivyhame', 'place': 'Wrenfield Parking Deck'}, asked=True)
    SP.emit_dropoff({'line': '12 Made Up Way, Ivyhame, GA 90701'}, asked=True)
finally:
    sys.stdout = _was_stdout
eq('a press\'s dropoff line carries the stop\'s place, and None where the read gave none',
   [json.loads(l)['dropoff']['place'] for l in ''.join(_said).splitlines() if l.strip()],
   ['Wrenfield Parking Deck', None])


# --- ...and the same thing through the loop that has to do it ---------------
#
# Everything above tests a PIECE. dropoff_requested() takes a request,
# DROPOFF_WINDOW is a plausible number, emit_dropoff() writes a line. None of it
# says the main loop joins them up, and a reviewer proved exactly that: replacing
# the body of the request branch with `pass` and the digest branch with
# `if False and ...` left every check above passing while the button did nothing
# at all. Three separate pieces of wiring have to hold:
#
#   the press opens a window          (the request branch in the loop)
#   the window keeps taking reads     (the beat beside the resample beat)
#   an address found there goes out   (the branch at the top of digest)
#
# The middle one is the one nothing else could catch. The screen showing an
# address is a NAVIGATION screen: it does not move, so the motion gate scores it
# as nothing happening and produces no reads on its own. Without that beat the
# driver presses the button, brings up the destination, and the rig never looks.
_nav_reads = [0]


def _nav_then_address(self, frames, now=None, geom=None):
    """A phone that is not showing the destination yet, and then is.

    Two reads of the wrong screen first, because the press and the address are
    not simultaneous — the driver still has to get it up. A window that only
    ever reads once, at the instant of the press, photographs whatever was there
    before they did anything, and this is what tells that apart.
    """
    _nav_reads[0] += 1
    text = ('Home 22 min ETA 8:41 PM Navigate' if _nav_reads[0] <= 2 else
            'Dropoff 1234 Daffodil Ln, Gorrel Springs, GA 90727 12 min Start')
    parsed = OP2.parse(text)
    return [{'parsed': dict(parsed), 'rate': OP2.rate(parsed, {'target': 25}),
             'locked': True, 'text': text, 'clipped': False, 'dropped': 0,
             'recovered': 0, 'rescued': 0, 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


# The card never appears: `appear_at` is past the end of the run, so the camera
# shows a still, blank cabin throughout and the motion gate has nothing to fire
# on. Every read in this run is one the dropoff window asked for.
#
# Run past the end of the window rather than stopped at the first answer, and
# taken from the constant so the two cannot drift apart. Stopping on the answer
# would make the last check below vacuous: what it asserts is that the reads
# STOP once the address is found, and that can only be seen by carrying on.
#
# With the backstop read off (IDLE_READ_S): on a still screen with no card it
# reads every 3 s whatever the window does, and what is held here is the
# window's own beat stopping. The backstop's reads are rpi/test_loop.py's.
_was_idle = SP2.IDLE_READ_S
SP2.IDLE_READ_S = None
try:
    run_drop = run(TC.uberx_screen(), seconds=SP2.DROPOFF_WINDOW + 4.0,
                   appear_at=10_000.0,
                   extra_argv=['--no-parallel'], look=_nav_then_address,
                   press_dropoff=True)
finally:
    SP2.IDLE_READ_S = _was_idle

eq('the button, pressed, gets a destination out of the loop',
   len(run_drop['destinations']) >= 1, True)
if run_drop['destinations']:
    _got = run_drop['destinations'][0][0]
    eq('...the one that was on the screen, not the one before it',
       _got.get('line'), '1234 Daffodil Ln, Gorrel Springs, GA 90727')
    eq('...with the geography the stacking advice is decided on',
       (_got.get('city'), _got.get('zip')), ('Gorrel Springs', '90727'))
ok_('...found on a later read than the press, since a still picture '
    'produces none by itself', _nav_reads[0] >= 3)
eq('...and said exactly once', len(run_drop['destinations']), 1)
# ...and the window shuts, which is the read beat stopping rather than this
# branch. The run carries on for four seconds past the end of the window, and
# on a still blank screen nothing else asks for a read - so a window left open
# shows up here as two dozen more, half a minute of a Pi's whole attention
# spent photographing a phone the driver has already finished with.
ok_('...after which the rig stops reading, rather than burning the rest of '
    'the window on a picture that is not going to change', _nav_reads[0] <= 5)
# A navigation screen has no payout, so nothing about it may reach the driving
# screen as a reading. `ready` is what live.html treats as a verdict.
eq('a destination is not a verdict', run_drop['ready'], [])
eq('...and not an offer on the record', run_drop['announced'], [])
eq('...and not a journal row', run_drop['rows'], [])

# --- a press found late gets what is left of ITS window, not a new one -----
#
# dropoff_requested() takes a press up to DROPOFF_WINDOW old, and the loop then
# opened a fresh window from the pass that noticed it: `now + DROPOFF_WINDOW`.
# So a press 11.5s old, accepted on purpose above, was read for twelve more
# seconds — to 23.5s after the press, plus a read in flight — and the address
# found there was filed as ASKED, long after live.html had stopped saying
# "reading…" 13s after the press. The same press, judged open by one clock and
# kept open by another.
#
# Staged by TIME, not by read count: the fake reader here answers in
# milliseconds, and three reads land inside a tenth of a second of the press,
# so "the address on the third read" would fit in any window. The phone shows
# the wrong screen until two seconds after the first read and the address
# after that — the driver getting the destination up. With half a second left
# the window has shut by then, so the honest answer is "not read", inside the
# time the panel is still waiting for one. A window re-anchored to the pass is
# still open at two seconds and files the address as asked.
_late_reads = []


def _address_after_two_seconds(self, frames, now=None, geom=None):
    """The wrong screen until two seconds after the first read, then the address."""
    _late_reads.append(time.time())
    text = ('Home 22 min ETA 8:41 PM Navigate'
            if time.time() - _late_reads[0] < 2.0 else
            'Dropoff 1234 Daffodil Ln, Gorrel Springs, GA 90727 12 min Start')
    parsed = OP2.parse(text)
    return [{'parsed': dict(parsed), 'rate': OP2.rate(parsed, {'target': 25}),
             'locked': True, 'text': text, 'clipped': False, 'dropped': 0,
             'recovered': 0, 'rescued': 0, 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


run_late = run(TC.uberx_screen(), seconds=SP2.DROPOFF_WINDOW + 4.0,
               appear_at=10_000.0, extra_argv=['--no-parallel'],
               look=_address_after_two_seconds, press_dropoff=True,
               press_age=SP2.DROPOFF_WINDOW - 0.5,
               until=lambda st: st['destinations'] >= 1)
ok_('a press 11.5s old found by the loop is still read (%d reads)'
    % len(_late_reads), len(_late_reads) >= 1)
eq('...only for the half second left of its own window, not twelve more',
   [(d[0] or {}).get('line') for d in run_late['destinations']], [None])
eq('...and the panel is told it was not read, as an answer to the press',
   [d[1].get('asked') for d in run_late['destinations']], [True])

# --- and with no press at all, which is the case the driver actually has ----
#
# Their own words: "I need to manually tap the map label address so that makes
# sense that it is not in most of the frames." The address is revealed by a tap
# on their PHONE — and a tap changes the screen, which is exactly what the
# motion gate is for. A read happens at that moment anyway, so the rig was
# looking straight at the address and throwing it away for want of a second
# action on the rig itself.
#
# This check asserted the opposite — "an address nobody asked for is not a
# destination" — and it was right about the code and wrong about the driver.
# What the window buys is READS, and it still buys them: after an accept the
# phone settles into a navigation screen that does not move, and a still
# picture produces none. What the window never was is the thing that made
# looking SAFE. That is the payout test, which knows nothing about windows and
# is checked on its own below.
#
# The card DOES appear in this run, which is what makes it mean anything: on a
# still blank screen the gate never fires, the reader is never called, and any
# claim about what came out would be true of a loop that had not looked.
_nav_reads[0] = 2
run_nodrop = run(TC.uberx_screen(), seconds=10.0, extra_argv=['--no-parallel'],
                 look=_nav_then_address)
ok_('a run with no press still reads the screen', _nav_reads[0] > 2)
eq('...and an address it finds there is a destination, unasked',
   len(run_nodrop['destinations']), 1)
if run_nodrop['destinations']:
    eq('...the one that was on the screen',
       run_nodrop['destinations'][0][0].get('line'),
       '1234 Daffodil Ln, Gorrel Springs, GA 90727')
    # Marked as a sighting rather than an answer. The receiving end treats the
    # two differently: a press is the driver saying "this screen is the
    # destination" and overrules what the card said; an unprompted sighting may
    # fill a blank and may not overwrite one.
    eq('...and said to be unprompted',
       run_nodrop['destinations'][0][1].get('asked'), False)
# Once, however many reads catch the same screen. A navigation screen can sit in
# front of the camera for a whole delivery, and every read that catches it would
# be a line on the wire and a note appended to the journal — the same address,
# twenty times, on the card it already names.
eq('...and said once, not on every read that catches the same screen',
   len(run_nodrop['destinations']), 1)

# ...and a screen the rig DID get an address out of is not also counted as a
# street it refused.
#
# This run is the one that pins the street counter's condition rather than just
# its wiring. Replacing that condition with `elif True:` — so it fires on every
# payout-free read whatever is on the screen — survived every other check in
# this file: the payout fixture never reaches the elif at all, and the refused-
# street fixture increments either way. Only a run that produces a GOOD address,
# and reads screens with no street on them, can tell the difference.
#
# It matters because of what the number is for. The counter exists to say how
# much of this driver's missing destination is find_address being strict on
# purpose, and that is the evidence that would justify loosening it. A counter
# that also counts every screen it read perfectly argues for loosening a rule
# that is working — the wrong direction, off a number nobody can check.
_nodrop_health = run_nodrop.get('health')
ok_('the premise: this run really did accept an address',
    _nodrop_health is not None and len(run_nodrop['destinations']) == 1)
eq('a screen that yielded an address is not counted as a street the rig '
   'refused', _nodrop_health and _nodrop_health.street_seen_no_address, 0)
eq('...and nothing here was refused for carrying a payout either',
   _nodrop_health and _nodrop_health.address_refused_as_offer, 0)

# --- the street counter's condition, all four ways ---------------------------
#
# The counter says "a screen with no payout had something street-shaped on it
# and the rig would not accept it as an address". That is TWO tests joined, and
# each has to be shown to matter on its own, because a mutation that drops
# either one survives any check that only exercises the corners it agrees on.
#
# Both narrower mutations lived against the checks above, and the reason was
# the fixtures, not the wiring:
#
#   text on the screen                       pay   address  street-shaped  count
#   'Home 22 min ETA 8:41 PM Navigate'       none  no       no             0
#   'Dropoff 3100 Elquine Dr N ...'          none  no       YES            1
#   '... Daffodil Ln, Gorrel Springs, GA'    none  YES      no             0
#   '... Daffodil Ln Gorrel Springs, GA'     none  YES      YES            0
#
# The last row is the one nothing reached. A comma after the street suffix is
# what STREET_ENDS is looking for the ABSENCE of — it exists to find where a
# street stops when the address did not say with a comma — so the address the
# other fixtures use is street-shaped to a human and not to that rule. Without
# a screen that is both, dropping `not shot.get('address')` changes nothing any
# check could see, and the counter would tally screens the rig read perfectly.
#
# The first row is the other one: run_nodrop never sees it, because _nav_reads
# is set to 2 just above so that run starts already showing the address.
# run_drop does see it, which is what makes it the right place to ask.
_drop_health = run_drop.get('health')
ok_('the premise: the pressed run really did read screens before the address '
    'came up', _nav_reads[0] >= 3)
eq('a screen with neither a street nor an address is not counted',
   _drop_health and _drop_health.street_seen_no_address, 0)

_both_reads = [0]
_BOTH = 'Dropoff 1234 Daffodil Ln Gorrel Springs, GA 90727 12 min Start'


def _street_and_address(self, frames, now=None, geom=None):
    """A screen that is street-shaped AND yields an address.

    The same address the other fixtures use, with the comma after `Ln` taken
    out — which is the form the parser's own comment names as the case
    STREET_ENDS exists for.
    """
    _both_reads[0] += 1
    parsed = OP2.parse(_BOTH)
    return [{'parsed': dict(parsed), 'rate': OP2.rate(parsed, {'target': 25}),
             'locked': True, 'text': _BOTH, 'clipped': False, 'dropped': 0,
             'recovered': 0, 'rescued': 0, 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


# Both halves of the premise, asserted rather than assumed: this text really
# does satisfy the street rule AND really does yield an address. If either ever
# stopped being true the check below would pass by not applying.
ok_('the premise: this screen is street-shaped by the rig\'s own rule',
    OP2.STREET_ENDS.search(_BOTH) is not None)
ok_('...and yields an address the rig accepts',
    OP2.parse(_BOTH).get('address') is not None)
run_both = run(TC.uberx_screen(), seconds=8.0, extra_argv=['--no-parallel'],
               look=_street_and_address, press_dropoff=False,
               until=_then(lambda st: _both_reads[0] >= 2, 0.5))
ok_('...over a run that really did read it', _both_reads[0] >= 2)
_both_health = run_both.get('health')
eq('a street-shaped screen the rig DID read an address off is not counted as '
   'one it refused', _both_health and _both_health.street_seen_no_address, 0)

# ...while a press still says so, which is the difference the receiving end
# acts on.
if run_drop['destinations']:
    eq('a destination the driver asked for says it was asked for',
       run_drop['destinations'][0][1].get('asked'), True)


# --- the same address, asked for twice --------------------------------------
#
# "Said once" is a suppression, and `dropoff_said` is never cleared: there is
# no moment in this loop that means "a new job began". So on the second
# delivery of a shift to an address already seen, the driver presses ⌖ and the
# answer is thrown away as a repeat — of a job that ended an hour ago.
#
# And it is worse than a silence. The suppression sits ABOVE the branch that
# answers, and `dropoff_until = 0.0` is INSIDE that branch, so a suppressed
# press closes no window: twelve seconds of forced reads every half second, a
# rig that will not respond, and not one line saying why. The driver's
# conclusion is that the button is broken, and on the second delivery to an
# address it is.
#
# A press is a question. A question asked twice gets answered twice.
_asked_reads = [0]
_ASKED_NAV = 'Dropoff 1234 Daffodil Ln, Gorrel Springs, GA 90727 12 min Start'


def _address_every_time(self, frames, now=None, geom=None):
    """The same navigation screen, every read, all run."""
    _asked_reads[0] += 1
    parsed = OP2.parse(_ASKED_NAV)
    return [{'parsed': dict(parsed), 'rate': OP2.rate(parsed, {'target': 25}),
             'locked': True, 'text': _ASKED_NAV, 'clipped': False, 'dropped': 0,
             'recovered': 0, 'rescued': 0, 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


# Two presses in one run: the second is written the moment the first is
# answered, which is the shape the road has — one delivery finishes, another is
# taken to the same block. The card never appears, so every read here is one a
# press asked for.
#
# The second press goes through the same file the server's /api/dropoff writes.
# run() has already pointed handoff at this run's own directory for the press
# it staged itself, so pressing again is writing the file again — no path is
# worked out here that the loop does not work out the same way.
import handoff as HOF2
_presses = [1]


def _press_again(st):
    if st['destinations'] >= 1 and _presses[0] < 2:
        _presses[0] = 2
        for where in HOF2.candidates(HOF2.DROPOFF):
            open(where, 'w').close()
    return st['destinations'] >= 2


run_twice = run(TC.uberx_screen(), seconds=SP2.DROPOFF_WINDOW + 20.0,
                appear_at=10_000.0, extra_argv=['--no-parallel'],
                look=_address_every_time, press_dropoff=True,
                until=_press_again)

eq('the button, pressed twice for one address, answers twice',
   len(run_twice['destinations']), 2)
if len(run_twice['destinations']) == 2:
    eq('...with the address both times, not a blank second answer',
       [(d[0] or {}).get('line') for d in run_twice['destinations']],
       ['1234 Daffodil Ln, Gorrel Springs, GA 90727'] * 2)
    eq('...both marked as asked for', [d[1].get('asked')
                                       for d in run_twice['destinations']],
       [True, True])


# --- a read that outlives the window it went out in ------------------------
#
# A read is over a second on a Pi. Judged by the clock at the moment the
# reading LANDS, a window closing while one is in flight throws the answer
# away: the read went out with the window open, found the address, and arrived
# a second past the deadline to be told it was too late.
#
# And it is the worst second to lose. The driver who took a moment to get the
# destination up is exactly the driver whose address is found by the last read
# of the window — the case the window exists for.
#
# Staged deterministically rather than hoped for: the window is shortened to a
# second and the reader made to take longer than that, so exactly one read is
# launched, inside, and lands outside.
# --- the offer card still on the phone is not the destination --------------
#
# The window opens the instant the button is pressed and the driver THEN gets
# the destination up, so the first reads of almost every window are of the offer
# card still sitting there. An offer card is supposed to yield no address — the
# parser said so in a comment, "None on every one of the 604 offer cards on
# file" — and over the 900 texts on file now, FIVE do, because a merchant's
# branch address carries the same ", ST ZIP" anchor a real address does.
#
# Taken as the answer it ends the window with the restaurant as the
# destination and stops looking: the order in the car is then recorded as
# ending where it started, the stack line compares the next offer against a
# restaurant, and the pairing written to the journal calls it `scanned` — a
# full address, confidently wrong.
#
# Verbatim off this driver's shift, and one of the five. Loaded rather than
# retyped: a hand-copied card with the junk cleaned out of it would be a
# different card, and the junk is why the reader sees what it sees.
_CARD_WITH_ADDRESS = '; 0} Coy tree mL er\n3 ¥? Delivery § Exclusiv x :\n$8.40\n_ Guaranteed (incl. tip)\n© 21min (6.2 mi) total\nZaxbys (2603 E West Connector\nl Vantell, GA 90706)\nPhillips Dr SW & Smith Ave SW,\n} Harrowen\nmw Accept 4\n_—< ze'
_shot = OP2.parse(_CARD_WITH_ADDRESS)
ok_('the card really does yield an address, or this proves nothing',
    bool(_shot.get('address')))
ok_('...and really is an offer card', _shot.get('pay') is not None)

_card_reads = [0]


def _offer_card_then_address(self, frames, now=None, geom=None):
    """The offer card twice, then the navigation screen."""
    _card_reads[0] += 1
    text = (_CARD_WITH_ADDRESS if _card_reads[0] <= 2 else
            'Dropoff 1234 Daffodil Ln, Gorrel Springs, GA 90727 12 min Start')
    parsed = OP2.parse(text)
    return [{'parsed': dict(parsed), 'rate': OP2.rate(parsed, {'target': 25}),
             'locked': True, 'text': text, 'clipped': False, 'dropped': 0,
             'recovered': 0, 'rescued': 0, 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


# Until the address is out, and a second after it for a second answer to show:
# the reads that matter are the three before it.
run_card = run(TC.uberx_screen(), seconds=SP2.DROPOFF_WINDOW + 4.0,
               appear_at=10_000.0, extra_argv=['--no-parallel'],
               look=_offer_card_then_address, press_dropoff=True,
               until=_then(lambda st: st['destinations'] >= 1 and _card_reads[0] >= 3, 1.0))

eq('the destination is read, not the card that was still on the phone',
   len(run_card['destinations']), 1)
if run_card['destinations']:
    eq('...and it is the address the driver brought up',
       run_card['destinations'][0][0].get('line'),
       '1234 Daffodil Ln, Gorrel Springs, GA 90727')
ok_('...found past the card, so the card really was offered and refused',
    _card_reads[0] >= 3)


# A screen with a PAYOUT on it is an offer, not a destination — with or without
# a press. That test is the whole of what makes looking safe, and taking the
# window away must not have taken it with it. Five of the 900 card texts on file
# yield an address, off a merchant's branch: `800 Garrest St NW, Solvane, GA
# 90818` is a Delivery card, not a place anybody is going.
_paid_reads = [0]


def _address_with_a_payout(self, frames, now=None, geom=None):
    _paid_reads[0] += 1
    text = ('$12.00 Guaranteed 23 min (4.6 mi) total Pickup '
            'Wingstop 800 Garrest St NW, Solvane, GA 90818')
    parsed = OP2.parse(text)
    return [{'parsed': dict(parsed), 'rate': OP2.rate(parsed, {'target': 25}),
             'locked': True, 'text': text, 'clipped': False, 'dropped': 0,
             'recovered': 0, 'rescued': 0, 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


run_paid = run(TC.uberx_screen(), seconds=8.0, appear_at=10_000.0,
               extra_argv=['--no-parallel'], look=_address_with_a_payout,
               press_dropoff=False, until=_then(lambda st: _paid_reads[0] >= 2, 0.5))
ok_('the card really did carry an address to be tempted by',
    OP2.parse('$12.00 Guaranteed 23 min (4.6 mi) total Pickup '
              'Wingstop 800 Garrest St NW, Solvane, GA 90818').get('address')
    is not None)
eq('...and a screen with a payout on it is never taken as a destination',
   len(run_paid['destinations']), 0)
ok_('...over a run that really did read it', _paid_reads[0] >= 2)

# ...and the same card with its PAYOUT LOST, which is the case the window used
# to hide and passive capture does not.
#
# accumulate.add() hands back the frame's own parse whenever its pay is None,
# so the payout test is a test of ONE FRAME. Glare, or the crop edge the health
# line already counts as `clipped`, and an offer card reads `pay: None` with
# the merchant's branch address still on it. Before this guard grew its second
# arm, that address went out unprompted and was stapled to the card being
# screened: a restaurant recorded as where the customer lives, off one bad
# frame, with nothing saying so.
#
# The merchant name is what separates them and it is the half that survives a
# lost payout — a navigation screen names none.
_lost_reads = [0]
_LOST = ('Guaranteed 23 min (4.6 mi) total Pickup '
         'Wingstop 800 Garrest St NW, Solvane, GA 90818')


def _payout_lost_to_glare(self, frames, now=None, geom=None):
    _lost_reads[0] += 1
    parsed = OP2.parse(_LOST)
    return [{'parsed': dict(parsed), 'rate': OP2.rate(parsed, {'target': 25}),
             'locked': True, 'text': _LOST, 'clipped': False, 'dropped': 0,
             'recovered': 0, 'rescued': 0, 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


# The premise, in three parts, because this check is worthless if the fixture
# stops being the case it is named after: no payout survived, an address did,
# and the card still names its merchant.
_lost_parse = OP2.parse(_LOST)
eq('the premise: this frame lost its payout', _lost_parse.get('pay'), None)
ok_('...and still reads a full address off the merchant line',
    _lost_parse.get('address') is not None)
ok_('...and still names the merchant, which is what gives it away',
    bool(_lost_parse.get('places')))
run_lost = run(TC.uberx_screen(), seconds=8.0, extra_argv=['--no-parallel'],
               look=_payout_lost_to_glare, press_dropoff=False,
               until=_then(lambda st: _lost_reads[0] >= 2 and st['health'] is not None
                           and st['health'].address_refused_as_offer >= 1, 0.5))
ok_('...over a run that really did read it', _lost_reads[0] >= 2)
eq('an offer card that lost its payout is still not a destination',
   len(run_lost['destinations']), 0)
_lost_health = run_lost.get('health')
ok_('...and the refusal is counted, not silent',
    _lost_health is not None and _lost_health.address_refused_as_offer >= 1)

# ...and it is COUNTED, because a guard that throws work away silently cannot
# be told apart from a rig that never saw anything. The driver taps the
# customer dropoff to reveal the address while SCREENING, and on a screening
# tap the offer card is still on the screen — so if the crop catches the payout
# and the label in one frame, this guard is also the screening case failing.
# Both look the same from the driver's seat: "the rig didn't get it".
_paid_health = run_paid.get('health')
ok_('the refusal is counted rather than thrown away silently',
    _paid_health is not None
    and _paid_health.address_refused_as_offer >= 1)
# The other direction, which is what stops this being a counter that only ever
# goes up: the same run must NOT have counted a street it never refused.
ok_('...and not confused with the other blind spot',
    _paid_health is not None and _paid_health.street_seen_no_address == 0)

# The counter that is expected to move: a screen with no payout, something
# street-shaped on it, and no address the rig will accept. This is what says
# whether find_address being strict on purpose is what stands between this
# driver and an automatic destination — it returns None on all 272 of their
# exported cards, so nothing on file can answer it.
_bare_reads = [0]


def _street_but_no_address(self, frames, now=None, geom=None):
    """A navigation screen whose label carries no town, state or ZIP.

    Which is exactly what the driver photographed: their own map label read
    `3100 Elquine Dr N`. find_address refuses it, and should — `89 Gristy
    Drive` is a background map label that would pass the same loose rule.
    """
    _bare_reads[0] += 1
    text = 'Dropoff 3100 Elquine Dr N 14 min Start'
    parsed = OP2.parse(text)
    return [{'parsed': dict(parsed), 'rate': OP2.rate(parsed, {'target': 25}),
             'locked': True, 'text': text, 'clipped': False, 'dropped': 0,
             'recovered': 0, 'rescued': 0, 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


eq('the premise: a street with no town, state or ZIP is refused',
   OP2.parse('Dropoff 3100 Elquine Dr N 14 min Start').get('address'), None)
run_bare = run(TC.uberx_screen(), seconds=8.0, extra_argv=['--no-parallel'],
               look=_street_but_no_address, press_dropoff=False,
               until=_then(lambda st: _bare_reads[0] >= 2 and st['health'] is not None
                           and st['health'].street_seen_no_address >= 1, 0.5))
ok_('...over a run that really did read it', _bare_reads[0] >= 2)
eq('...and nothing was taken as a destination', len(run_bare['destinations']), 0)
_bare_health = run_bare.get('health')
ok_('a street the rig would not accept is counted, so the strict rule can be '
    'judged on the road rather than guessed at',
    _bare_health is not None and _bare_health.street_seen_no_address >= 1)
ok_('...and not counted as the payout refusal, which did not happen here',
    _bare_health is not None and _bare_health.address_refused_as_offer == 0)
ok_('[no address] ...and that navigation label, a door in real words, is not set apart as litter',
    _bare_health is not None and _bare_health.street_unreadable == 0)


# ...and OCR litter with an "st" in it, off a screen nobody can type, through
# the real loop: counted apart, never as a street with no address, never quoted
# (the 298 of one shift, a0ca7d2's samples). Invented litter.
def _street_litter(self, frames, now=None, geom=None):
    text = "'a sie ee 2 e. ° ray st 1%"
    parsed = OP2.parse(text)
    return [{'parsed': dict(parsed), 'rate': OP2.rate(parsed, {'target': 25}),
             'locked': True, 'text': text, 'clipped': False, 'dropped': 0,
             'recovered': 0, 'rescued': 0, 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


run_litter = run(TC.uberx_screen(), seconds=6.0, extra_argv=['--no-parallel'],
                 look=_street_litter, press_dropoff=False,
                 until=_then(lambda st: st['health'] is not None
                             and st['health'].street_unreadable >= 1, 0.5))
_litter_health = run_litter.get('health')
ok_('[no address] litter read through the loop is counted apart from the screens a door '
    'could be on (%r)' % ((_litter_health.street_unreadable, _litter_health.street_seen_no_address)
                          if _litter_health else None,),
    _litter_health is not None and _litter_health.street_unreadable >= 1
    and _litter_health.street_seen_no_address == 0)


def _slow_address(self, frames, now=None, geom=None):
    text = 'Dropoff 1234 Daffodil Ln, Gorrel Springs, GA 90727 12 min Start'
    parsed = OP2.parse(text)
    # _REAL_SLEEP, not time.sleep. run() replaces time.sleep with one that caps
    # every wait at 10ms — that is how the loop is driven quickly — and a stub
    # calling the patched one is not a slow read at all. The first version of
    # this check did exactly that: it staged nothing, and the mutation it was
    # written to catch survived it. A test that cannot fail is worse than none,
    # because it is counted.
    _REAL_SLEEP(1.6)
    return [{'parsed': dict(parsed), 'rate': OP2.rate(parsed, {'target': 25}),
             'locked': True, 'text': text, 'clipped': False, 'dropped': 0,
             'recovered': 0, 'rescued': 0, 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


_was_window = SP2.DROPOFF_WINDOW
SP2.DROPOFF_WINDOW = 1.0
try:
    run_slow = run(TC.uberx_screen(), seconds=12.0, appear_at=10_000.0,
                   extra_argv=['--no-parallel'], look=_slow_address,
                   press_dropoff=True,
                   until=_then(lambda st: st['destinations'] >= 1, 1.0))
finally:
    SP2.DROPOFF_WINDOW = _was_window

eq('a destination found by a read that outlived its window is still the answer',
   len(run_slow['destinations']), 1)
if run_slow['destinations']:
    eq('...and it is the address that was read',
       run_slow['destinations'][0][0].get('line'),
       '1234 Daffodil Ln, Gorrel Springs, GA 90727')


# --- ⌖ over Uber's Trip Planner ----------------------------------------------
#
# The pieces first. emit_planner is the line the panel and the journal are fed
# from, so it carries the stops and nothing a verdict is made of. Whether a
# planner gives the order in the car its end is assemble.js's now
# (plannerDestination, which was planner_destination here), and its checks
# went with it to tests/assemble.test.js under the same names. Names and
# streets invented.
def _stop(kind, street=None, city=None, line=None):
    return {'kind': kind, 'orders': 1, 'name': 'Pat Q.', 'expectedBy': 978,
            'street': street, 'city': city, 'state': 'GA' if city else None,
            'zip': None, 'line': line}


_KESTREL = _stop('dropoff', '4821 Kestrel Dr', 'Harrowen', '4821 Kestrel Dr, Harrowen')
_was_stdout, sys.stdout = sys.stdout, io.StringIO()
try:
    SP2.emit_planner([_KESTREL], keep=True, ms={'total': 5}, at=1234)
    _planner_said = sys.stdout.getvalue()
finally:
    sys.stdout = _was_stdout
_pmsg = json.loads(_planner_said)
eq('a Trip Planner goes out on a line of its own', sorted(_pmsg), ['planner'])
eq('...carrying the stops, and that it answered a press',
   (_pmsg['planner'].get('stops'), _pmsg['planner'].get('asked')), ([_KESTREL], True))
eq('...and whether the journal may keep them, and the stamp of its read, and no '
   'reason of its own: the server gives that',
   (_pmsg['planner'].get('keep'), _pmsg['planner'].get('at'),
    'unfiled' in _pmsg['planner']), (True, 1234, False))
eq('...and nothing a verdict is made of',
   [k for k in ('ready', 'state', 'perHour', 'pay')
    if k in _pmsg or k in _pmsg['planner']], [])
ok_('...and the scanner no longer carries the rule that is the assembler\'s',
    not hasattr(SP2, 'planner_destination') and not hasattr(SP2, 'planner_lone_dropoff'))

# What assemble.js makes of the sightings a run sent, in node: the scanner's
# half and the server's half of one decision. Off a press, with no order held,
# so the answer is what the press is told.
import subprocess  # noqa: E402

_ASSEMBLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         'assemble.js')
_ASSEMBLE_JS = r"""
var A = require(process.argv[1]);
var input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
var st = A.fresh(), lines = [], why = [], byAt = {};
input.forEach(function (s) {
  var r = A.sighting(st, null, s, s.at);
  r.candidates.forEach(function (c) { lines.push([c.line, c.asked]); });
  why.push(A.verdictFor(st, s.at));
  byAt[s.at] = A.verdictFor(st, s.at);
});
process.stdout.write(JSON.stringify({ dropoffs: lines, unfiled: why, byAt: byAt }));
"""


def assembled(sightings):
    done = subprocess.run(['node', '-e', _ASSEMBLE_JS, _ASSEMBLE],
                          input=json.dumps([x for x in sightings if x['whole']]),
                          capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise RuntimeError(done.stderr)
    return json.loads(done.stdout)


# ...and the whole of it through the real reader. rpi/test_loop.py drives the
# wiring with a stubbed one; this is the planner DRAWN and read through the
# lens, the warp, the whole-screen crop and tesseract, which is the only way to
# know the grammar survives what a real read does to it — the bullet as a "+"
# or a "*", the stop's icon as "@", "Pat Q." as "pata.". Mounted at 820 rather
# than run()'s 1200: the planner is read from the TOP of the screen, which the
# closer mount crops off the frame, and the rig's own photograph of one has
# the whole phone in it, title and all. The drawing has the title over the stop
# and "Waybill" under it, as the phone does, and the read has to get both for
# the one dropoff to be filed — the list's ends are read off the same pixels.
# Measured on the first planner read at each mount: at 900 the title is off the
# top of the frame and not in the text at all, at 880 half of it is, read as
# "TMP Fiatiler", and at 850, 820, 780 and 750 it reads whole, with "Waybill",
# the street and the town.
run_planner = run(TC.planner_screen(), seconds=SP2.DROPOFF_WINDOW + 4.0,
                  appear_at=0.0, vanish_at=1e9, extra_argv=['--no-parallel'],
                  press_dropoff=True, mount_width=820,
                  until=lambda st: st['planners'] >= 1)
eq('a drawn Trip Planner read through the real reader answers ⌖ with its stop',
   [[(s['kind'], s['expectedBy'], s['line']) for s in p[0]]
    for p in run_planner['planners']],
   [[('dropoff', 978, '4821 Kestrel Dr, Harrowen')]])
_asp = assembled(run_planner['sightings'])
eq('...both ends of its list read, so nothing is left unfiled',
   [_asp['byAt'].get(str(p[1].get('at')), '<no verdict>')
    for p in run_planner['planners']][:1], [None])
eq('...and its one dropoff goes out as the order\'s destination, asked for',
   [tuple(d) for d in _asp['dropoffs']][:1], [('4821 Kestrel Dr, Harrowen', True)])
eq('...and nothing on the screen was taken for an offer',
   (run_planner['ready'], run_planner['announced'],
    [r for r in run_planner['rows'] if not r.get('kind')]), ([], [], []))
# ...and the same planner with its top cut off by a closer mount, which is the
# list's start gone through the real reader rather than in a typed fixture: the
# stop still answers the press, and its one dropoff is not taken for the trip's
# only one, because nothing on what was read says no stop is above it.
run_cut = run(TC.planner_screen(), seconds=SP2.DROPOFF_WINDOW + 4.0,
              appear_at=0.0, vanish_at=1e9, extra_argv=['--no-parallel'],
              press_dropoff=True, mount_width=900,
              until=_then(lambda st: st['planners'] >= 1, 1.0))
eq('a drawn Trip Planner with its title off the top of the frame answers ⌖ with '
   'its stop, saying the list\'s ends were not both seen',
   [([(s['kind'], s['line']) for s in p[0]],
     assembled(run_cut['sightings'])['byAt'].get(str(p[1].get('at'))))
    for p in run_cut['planners']],
   [([('dropoff', '4821 Kestrel Dr, Harrowen')], 'list')])
eq('...and gives the order in the car no destination off it',
   ([(d[0] or {}).get('line') for d in run_cut['destinations']],
    assembled(run_cut['sightings'])['dropoffs']), ([], []))

# --- whose an address is, and which app's card ------------------------------
#
# With two orders in the car (server.js, carrying two) an address is given to
# one of them only on a cue the screen gave, and the first two cues are the
# app and the stop's time. So the dropoff line says which app's screen it was
# read off and the one "Expected by" the screen prints, and the offer line
# says which app's card it is, which screen (Uber's add-on card is held as
# part of the trip it joins) and its "Deliver by". Invented street.
_nav_text = ('Deliver to Pat Q.\n4 min © 0.6 mi\nExpected by 8:20 PM\n'
             '4821 Kestrel Dr, Harrowen, GA 90660')
_nav = said(lambda: SP.emit_dropoff({'line': '4821 Kestrel Dr, Harrowen, GA 90660',
                                     'street': '4821 Kestrel Dr', 'city': 'Harrowen'},
                                    asked=True, text=_nav_text))['dropoff']
eq('a dropoff line says the app, the screen and the one time the screen prints',
   (_nav.get('app'), _nav.get('screen'), _nav.get('expectedBy')),
   ('uber', 'uber.nav', 20 * 60 + 20))
eq('...and no time where the screen prints two (a planner: which is whose is the '
   'assembler\'s question)',
   SP.screen_said('Trip Planner\nDropoff • 1 order\nExpected by 8:02 PM\n'
                  'Dropoff • 1 order\nExpected by 8:20 PM')['expectedBy'], None)
_ao = said(lambda: SP.emit_offer('x', {'pay': 4.5, 'minutes': 10.0, 'deliverBy': None,
                                       'text': '$4.50\n+10 min (+ 2.1 mi) total\nAccept'},
                                 {'ready': True, 'perHour': 27.0, 'cardMinutes': 10.0}))['offer']
eq('the offer line says which app\'s card, which screen, and its deadline',
   (_ao.get('app'), _ao.get('screen'), _ao.get('deliverBy')), ('uber', 'uber.addon', None))
_dd = said(lambda: SP.emit_offer('y', {'pay': 9.4, 'minutes': None, 'deliverBy': 1155,
                                       'text': '$9.40 Guaranteed (incl. tips)\n'
                                               '5.0 mi + 25 min\nDeliver by 7:15 PM'},
                                 {'ready': True, 'perHour': 20.0, 'cardMinutes': 28.0}))['offer']
eq('...a DoorDash card\'s with its "Deliver by"',
   (_dd.get('app'), _dd.get('screen'), _dd.get('deliverBy')), ('doordash', 'dd.offer', 1155))
_aw = said(lambda: SP.emit_offer('z', {'pay': 9.5, 'minutes': 8.0, 'deliverBy': None,
                                       'addon': True,
                                       'text': '+ $9.50\nGuaranteed (incl. tip)\n'
                                               '8 min (1.3 mi) total'},
                                 {'ready': True, 'perHour': 40.0, 'cardMinutes': 8.0}))['offer']
eq('...and the parser\'s word that the card is Uber\'s add-on, which the screen type alone '
   'misses when the leg lost its plus signs',
   ((_aw.get('screen'), _aw.get('addon')), _dd.get('addon')), (('uber.offer', True), False))
# ...and a navigation screen's sighting carries that time on its one stop, so
# the assembler can attribute a navigation destination read with no press.
_nav_seen = SP.sighting(_nav_text, None, {'line': '4821 Kestrel Dr, Harrowen, GA 90660',
                                          'street': '4821 Kestrel Dr', 'city': 'Harrowen',
                                          'state': 'GA', 'zip': '90660'}, False, True)
eq('a navigation screen\'s sighting carries the screen\'s one "Expected by" on its stop',
   [(s['kind'], s['expectedBy']) for s in _nav_seen['stops']], [('dropoff', 20 * 60 + 20)])

# --- Uber's navigation bar is not a card's leg, and the opened sheet ----------
#
# screen_address: on a frame typed uber.nav with no payout, the bar ("6 min ©
# 1.7 mi") is taken out and the text parsed again before the merchant arm may
# call the frame an offer; and the opened sheet's address over "Dropoff type"
# is read (OP.sheet_dropoff). Invented names and streets, the 12 Oct layouts.
_SHEETS = {c['name']: c['text'] for c in json.load(open(os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'tests', 'fixtures', 'cases.json'), encoding='utf-8'))['sheets']}
_SHEET_BAR = next(t for n, t in _SHEETS.items() if n.startswith('...under the bar'))
ok_('the premise: parse() takes that sheet under the bar for an offer\'s place',
    OP2.parse(_SHEET_BAR)['pay'] is None and OP2.parse(_SHEET_BAR)['places'] != [])


def _framed(text):
    an_offer, address, sheet = SP.screen_address(OP2.parse(text), text)
    return an_offer, (address or {}).get('line'), (sheet or {}).get('line')


eq('screen_address: Uber\'s bar over the opened sheet is not an offer, and the sheet '
   'is read', _framed(_SHEET_BAR), (False, None, '4416 Wrenfield Dr NW, Tellmoor'))
eq('screen_address: ...and an address straight under the bar is read without the bar '
   'in its street', _framed('o= 6 min © 1.7 mi —\n2950 Kestrel Dr\nMarrowick, GA 90788'),
   (False, '2950 Kestrel Dr, Marrowick, GA 90788', None))
eq('screen_address: a payout is an offer, navigation or not',
   _framed('o= 6 min © 1.7 mi —\nDeliver to\n2950 Kestrel Dr\nMarrowick, GA 90788\n'
           '$12.50\nAccept')[0], True)
eq('screen_address: a frame with a payout reads no sheet',
   _framed(_SHEET_BAR + '\n$12.50\nAccept'), (True, None, None))
# Uber's card slides up over the navigation bar, so a card that lost its payout
# can carry the bar too; it is typed by its own furniture, and its merchant
# still makes it an offer. Taken out with the bar, the merchant's door would go
# out as a destination.
_CARD_OVER_BAR = ('o= 6 min © 1.7 mi —\nFable Grill\n1200 Lantern Rd, Ivyhame, GA 90701\n'
                  'Exclusive')
ok_('the premise: that card is typed an offer, and without the bar it shows no place',
    OP2.screen_type(_CARD_OVER_BAR)['screen'] == 'uber.offer'
    and OP2.parse(OP2.nav_without_bar(_CARD_OVER_BAR))['places'] == [])
eq('screen_address: a card over the navigation bar that lost its payout is still an offer',
   _framed(_CARD_OVER_BAR), (True, '1200 Lantern Rd, Ivyhame, GA 90701', None))
eq('screen_address: a card that lost its payout is still an offer by its merchant',
   _framed('Guaranteed (incl. tip)\n© 29 min (8.7 mi) total\nFable Grill (3295 Lantern '
           'Pkwy Nw)\n| Birch Dr NW & Kestrel Ln NW, Ivyhame'), (True, None, None))
_sheet_seen = SP.sighting(_SHEET_BAR, None, None, False, True,
                          sheet=OP2.sheet_dropoff(_SHEET_BAR))
eq('the opened sheet\'s sighting types its address a dropoff, under the label it printed',
   [(s['kind'], s['label'], s['line']) for s in _sheet_seen['stops']],
   [('dropoff', 'dropoff type', '4416 Wrenfield Dr NW, Tellmoor')])
# ...and the navigation banner's door, read on its own (pipeline's `banner`;
# the owner's snaps of 12 Nov, places invented): a dropoff, labelled by the
# band, with the bar's "Expected by"; the screen's own read had marks for it.
_NAV_UNDER = 'GEE @ oe «ae\nKroger\n40\nLIMIT\no= 3 min © 1.1 mi =\nExpected by 6:37 PM'
_banner_seen = SP.sighting(_NAV_UNDER, None, None, False, True,
                           banner=OP2.nav_banner('Fable Mill Rd\n9 2716 Larkspur Ln\nHarrowen, GA',
                                                 _NAV_UNDER))
eq('the navigation banner\'s door goes on the sighting as a dropoff, labelled by the band',
   [(s['kind'], s['label'], s['line'], s['expectedBy']) for s in _banner_seen['stops']]
   + [_banner_seen['screen']],
   [('dropoff', 'banner', '2716 Larkspur Ln, Harrowen', 18 * 60 + 37), 'uber.nav'])
eq('...and a sighting with no banner door carries none',
   SP.sighting(_NAV_UNDER, None, None, False, True)['stops'], [])
# ...and the customer sheet, the same sheet pulled all the way up (17 Oct, the
# shared case; names, place and street invented): read as the sheet and not
# as a planner of one dropoff off its "Drop off 1 order", so the sighting is
# typed Uber's navigation and carries the sheet's address, its place and the
# one "Expected by" it prints.
_CSHEET = next(t for n, t in _SHEETS.items()
               if n.startswith('Measured: the customer sheet pulled all the way up'))
eq('screen_address: the customer sheet is no offer, and its address is read',
   _framed(_CSHEET), (False, None, '283 Quillon St NW, Pyrnel'))
_csheet_seen = SP.sighting(_CSHEET, OP2.find_planner(_CSHEET), None, True, True,
                           sheet=OP2.sheet_dropoff(_CSHEET))
eq('the customer sheet\'s sighting is navigation with the sheet\'s one dropoff, its place '
   'and its time',
   (_csheet_seen['screen'], _csheet_seen['orderCount'],
    [(s['kind'], s['label'], s['line'], s['place'], s['expectedBy'])
     for s in _csheet_seen['stops']]),
   ('uber.nav', None,
    [('dropoff', 'dropoff type', '283 Quillon St NW, Pyrnel', 'Fable Parking Deck', 30)]))
# The 16 Oct shift's planner, its title read "ny. mS" (the shared case; names
# invented): the sighting says its layout proves it a planner, which the
# assembler takes in place of the title on an unpressed read.
_SHIFT_PLANNER = {c['name']: c['text'] for c in json.load(open(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'tests', 'fixtures', 'cases.json')))['planner']}[
    "Measured: the single trip's planner with both slips, its title misread and the bar under it"]
_shift_seen = SP.sighting(_SHIFT_PLANNER, OP2.find_planner(_SHIFT_PLANNER), None, False, True)
eq('the sighting of a planner whose title was misread says its layout proves it one',
   (_shift_seen['titled'], _shift_seen['laidOut'], _shift_seen['screen']),
   (False, True, 'uber.planner'))
# ...and the 21 Oct planner, its title scrolled off (the shared case; names
# invented): the sighting says a Pickup header opens the read with the bar
# under it, `framed` (OP.planner_framed), which the assembler asks of a single
# trip's page. The 16 Oct page, the misread title over its first header, is not.
_FRAMED_PLANNER = [t for n, t in {c['name']: c['text'] for c in json.load(open(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'tests', 'fixtures',
    'cases.json')))['planner']}.items()
    if n.startswith("Measured: the single trip's planner of 21 Oct")][0]
_framed_seen = SP.sighting(_FRAMED_PLANNER, OP2.find_planner(_FRAMED_PLANNER), None, False, True)
eq('the sighting of a planner whose title scrolled off says it is framed; the misread '
   'title\'s is not', (_framed_seen['framed'], _framed_seen['laidOut'], _shift_seen['framed']),
   (True, True, False))
# ...and the 21 Oct 15:00 card-box read, the trip's last stop under its
# cropped Dropoff header (the shared case; the street invented): the sighting
# says `footed` (OP.planner_foot), which the assembler files as the trip's
# dropoff (footDropoff), and carries the headless stop. The framed page is
# footed too since 22 Oct: its last block is a Dropoff over the bar's icons
# and the bar, the trip's last stop WITH its header (planner_foot).
_FOOT = [c['text'] for c in json.load(open(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'tests', 'fixtures',
    'cases.json')))['planner']
    if c['name'].startswith("Measured: the card-box read of 21 Oct, 15:00")][0]
_foot_seen = SP.sighting(_FOOT, OP2.find_planner(_FOOT), None, False, False)
eq('the sighting of the trip\'s last stop under a cropped header says it is footed; the '
   'framed page\'s, its last block a Dropoff over the bar, is too',
   (_foot_seen['footed'], _foot_seen['whole'], _foot_seen['screen'],
    [(x['kind'], x['street'], x['partial']) for x in _foot_seen['stops']],
    _framed_seen['footed']),
   (True, False, 'uber.planner', [(None, '3259 Wrenfield Oaks Dr', 'top')], True))
# ...and the owner's card-box read of 26 Oct, 20:38 (order #7; the shared case,
# names, place and street invented): a Dropoff header, a place line over the
# door with its town on the same line, and the bar. The card box's read is
# sent as a sighting like any planner read (`whole or seen_stops is not
# None`), now footed, the dropoff and its door on it, unpressed, and asks a
# whole-screen read while an order is held (auto_read_for) — the assembler
# decides it as a page (assemble.js, sighting: a box page alone).
_BOX26 = [c['text'] for c in json.load(open(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'tests', 'fixtures',
    'cases.json')))['planner']
    if c['name'].startswith("the owner's card-box read of 26 Oct, 20:38")][0]
_box26_stops = OP2.find_planner(_BOX26)
_box26_seen = SP.sighting(_BOX26, _box26_stops, None, False, False)
eq('the 26 Oct card-box read of the trip\'s last stop: a footed, unpressed planner sighting '
   'with the dropoff\'s door and place, and it asks a whole read',
   (_box26_seen['footed'], _box26_seen['whole'], _box26_seen['asked'], _box26_seen['screen'],
    [(x['kind'], x['line'], x['place'], x['label']) for x in _box26_seen['stops']],
    SP.auto_read_for(_BOX26, SP.planner_stops(_box26_stops))),
   (True, False, False, 'uber.planner',
    [('dropoff', '412 Brindle Ave NE, Tellmoor', 'Wrenfield Lofts', 'dropoff')], 'planner'))

# --- what in the card box asks for an unpressed whole-screen read ------------
#
# auto_read_for: the planner's grammar, Uber's navigation, or an address under a
# Dropoff label, each asking under its own name; anything else asks nothing.
# The navigation bar and the store's screen are the 12 Oct shift's layouts;
# every name and street is invented.
eq('auto_read_for: the planner in the card box asks as the planner',
   SP.auto_read_for('Address\n1625 Heron Blvd NW, Tellmoor, GA\n90752\nView details\n'
                    'Dropoff • 1 order\nStop New Requests'), 'planner')
eq('auto_read_for: Uber\'s navigation bar asks as navigation',
   SP.auto_read_for('45\nLIMIT v\no= 6 min © 1.7 mi —\nDeliver to Pat Q.'), 'nav')
eq('auto_read_for: DoorDash\'s "Dropoff" over an address asks as a label',
   SP.auto_read_for('Dropoff\n61 Haddlecombe Ln, Ivyhame, GA 90701\n12 min Start'), 'label')
eq('auto_read_for: a store\'s navigation, an address under no label, and the idle map ask '
   'nothing',
   [SP.auto_read_for('2 Arriving soon =\nFable Grill\n1840 Lantern Dr, Marrowick,\n'
                     'GA 90789\nNote from business\nPick up in store'),
    SP.auto_read_for('77 Made Up Ct, Ivyhame, GA 90701\n12 min Start'),
    SP.auto_read_for('© Trip Radar @\n5 Finding trips =')], [None, None, None])

# --- the scanner's save keeps what it did not write --------------------------
#
# save_config wrote the whole start-up copy back, so a key the owner added to
# rpi/config.json after the scanner started was gone at its next save —
# `"carryTwo": true` among them, which server.js reads off this file mid-shift.
# Now only what the scanner itself set, altered or removed goes onto the file
# as it stands.
_cdir = tempfile.mkdtemp()
try:
    _cpath = os.path.join(_cdir, 'config.json')
    with open(_cpath, 'w') as _fh:
        json.dump({'quad': [[1, 2], [3, 4]], 'trackedQuad': [[5, 6], [7, 8]],
                   'settings': {'target': 25, 'band': 15, 'costPerMile': 0.3}}, _fh)
    _cfg = SP.load_config(_cpath)
    # The owner, mid-shift: carrying two on, and the target moved.
    with open(_cpath) as _fh:
        _disk = json.load(_fh)
    _disk['settings']['carryTwo'] = True
    _disk['settings']['target'] = 30
    with open(_cpath, 'w') as _fh:
        json.dump(_disk, _fh)
    # The scanner: a cost per mile from a screen, and a box drawn (which takes
    # the tracked corners away).
    _cfg['settings']['costPerMile'] = 0.42
    _cfg['quad'] = [[9, 9], [8, 8]]
    _cfg.pop('trackedQuad')
    SP.save_config(_cpath, _cfg)
    with open(_cpath) as _fh:
        _saved = json.load(_fh)
    eq('a carryTwo added after start survives the scanner\'s next save',
       _saved['settings'].get('carryTwo'), True)
    eq('...and so does a value the owner changed that the scanner did not',
       _saved['settings'].get('target'), 30)
    eq('...while what the scanner changed, and took away, is written',
       (_saved['settings'].get('costPerMile'), _saved.get('quad'), 'trackedQuad' in _saved),
       (0.42, [[9, 9], [8, 8]], False))
    # A second save, with the scanner's copy still knowing nothing of the
    # owner's keys: still kept.
    _cfg['quad'] = [[7, 7], [6, 6]]
    SP.save_config(_cpath, _cfg)
    with open(_cpath) as _fh:
        _saved2 = json.load(_fh)
    eq('...and again at the save after that',
       (_saved2['settings'].get('carryTwo'), _saved2['settings'].get('target'),
        _saved2.get('quad')), (True, 30, [[7, 7], [6, 6]]))
    eq('...through a temporary that does not stay behind, beside the last good copy',
       sorted(os.listdir(_cdir)), ['config.json', 'config.json' + SP.CONFIG_BACKUP])
    with open(_cpath + SP.CONFIG_BACKUP) as _fh:
        eq('[config] the copy kept is the file as it was before the save replaced it',
           json.load(_fh).get('quad'), [[9, 9], [8, 8]])

    # A power cut after an unsynced rename leaves the name on an empty or torn
    # file, and load_config raised at every boot after. Synced now before the
    # rename, and a file that will not parse is loaded from the copy, loudly.
    _order = []
    _real_fsync, _real_replace = SP.os.fsync, SP.os.replace
    try:
        SP.os.fsync = lambda fd: (_order.append('fsync'), _real_fsync(fd))[1]
        SP.os.replace = lambda a, b: (_order.append('replace ' + os.path.basename(b)),
                                      _real_replace(a, b))[1]
        _cfg['quad'] = [[5, 5], [4, 4]]
        SP.save_config(_cpath, _cfg)
    finally:
        SP.os.fsync, SP.os.replace = _real_fsync, _real_replace
    eq('[config] each file is synced before it is renamed into place, and the directory after',
       _order, ['fsync', 'replace config.json' + SP.CONFIG_BACKUP, 'fsync',
                'fsync', 'replace config.json', 'fsync'])
    with open(_cpath, 'w') as _fh:
        _fh.write('{"quad": [[5, 5], [4')            # torn by the power cut
    _said_cfg = []
    _real_log = SP.log
    try:
        SP.log = _said_cfg.append
        _back = SP.load_config(_cpath)
    finally:
        SP.log = _real_log
    eq('[config] a config that will not parse is loaded from the last good copy, and the log '
       'says so', (_back.get('quad'), len(_said_cfg), 'WARNING' in ''.join(_said_cfg)),
       ([[7, 7], [6, 6]], 1, True))
    # The broken file is not the one kept: the next save rewrites the config
    # whole and leaves the good copy alone.
    _back['quad'] = [[3, 3], [2, 2]]
    SP.save_config(_cpath, _back)
    with open(_cpath + SP.CONFIG_BACKUP) as _fh:
        _kept = json.load(_fh)
    with open(_cpath) as _fh:
        _now_cfg = json.load(_fh)
    eq('[config] ...a save over the broken file mends it and keeps the good copy as it was',
       (_now_cfg.get('quad'), _kept.get('quad')), ([[3, 3], [2, 2]], [[7, 7], [6, 6]]))
    with open(_cpath, 'w') as _fh:
        _fh.write('')
    with open(_cpath + SP.CONFIG_BACKUP, 'w') as _fh:
        _fh.write('nor this')
    try:
        SP.load_config(_cpath)
        _both = 'loaded'
    except ValueError:
        _both = 'raised'
    eq('[config] ...and with neither readable it raises, as it always did', _both, 'raised')
finally:
    shutil.rmtree(_cdir, ignore_errors=True)

# --- the delivery app's own screen from after a delivery ---------------------
#
# DoorDash's "This dash so far" over "This offer $X" (OP.delivered_screen): the
# loop says it on its own line once while it stays up, offer-shaped as its
# "$9.40" makes it, and the server decides whether an order goes. Every name
# and figure is invented.
_DONE_TEXT = ('Fable Market .\nThis dash so far\n© Total online time 31 min\n'
              '() Offers accepted 1 out of 6\nThis offer v $9.40\nContinue dashing')
_done_reads = []


def _completion_look(self, frames, now=None, geom=None):
    """The phone showing DoorDash's completion screen on every read."""
    _done_reads.append(time.time())
    parsed = OP2.parse(_DONE_TEXT)
    return [{'parsed': dict(parsed), 'rate': OP2.rate(parsed, {'target': 25}),
             'locked': True, 'text': _DONE_TEXT, 'clipped': False, 'dropped': 0,
             'recovered': 0, 'rescued': 0, 'crop': [0.0, 0.0, 1.0, 1.0], 'card': None,
             'ms': {'warp': 0, 'prep': 0, 'ocr': 0, 'parse': 0, 'total': 0}}
            for _ in frames]


_delivered = []
_real_delivered = SP.emit_delivered
SP.emit_delivered = lambda said, at=None: _delivered.append((dict(said), at))
try:
    _done_run = run(TC.uberx_screen(), seconds=20.0, vanish_at=10_000.0,
                    extra_argv=['--no-parallel'], look=_completion_look,
                    until=lambda st: len(_done_reads) >= 4)
finally:
    SP.emit_delivered = _real_delivered
ok_('(the completion screen was read more than once: %d reads)' % len(_done_reads),
    len(_done_reads) >= 2)
eq('the completion screen, read again and again, is said once, with its app and its pay',
   [(d.get('app'), d.get('screen'), d.get('pay'), d.get('name')) for d, _ in _delivered],
   [('doordash', 'dd.delivered', 9.4, None)])
ok_('...stamped with when its frame was taken, in ms',
    bool(_delivered) and isinstance(_delivered[0][1], int)
    and abs(_delivered[0][1] / 1000.0 - _done_reads[0]) < 30)

# One screen left up is one line; the same app's next screen, after a gap, is
# another; the other app's is its own.
_ds = SP.DeliveredSaid()
eq('a completion screen is new the first time, not while it stays up, and new again '
   'after DELIVERED_GAP_S without one; the other app keeps its own clock',
   [_ds.fresh('doordash', 100.0), _ds.fresh('doordash', 101.0),
    _ds.fresh('doordash', 100.0 + SP.DELIVERED_GAP_S),
    _ds.fresh('doordash', 100.0 + 2 * SP.DELIVERED_GAP_S),
    _ds.fresh('uber', 100.0 + 2 * SP.DELIVERED_GAP_S + 1),
    _ds.fresh('doordash', 100.0 + 2 * SP.DELIVERED_GAP_S + 1)],
   [True, False, False, True, True, False])
_grab = io.StringIO()
with contextlib.redirect_stdout(_grab):
    SP.emit_delivered({'app': 'uber', 'screen': 'uber.delivered', 'pay': 7.45,
                       'name': 'Fable K.'}, at=1234)
eq('the delivered line: app, screen, pay, name and the frame\'s time, no verdict',
   json.loads(_grab.getvalue()),
   {'delivered': {'app': 'uber', 'screen': 'uber.delivered', 'pay': 7.45,
                  'name': 'Fable K.', 'at': 1234}})

# --- DoorDash's map label (the owner, 27 Oct) --------------------------------
#
# "reading the doordash icons still doesnt seem to work if a best guess can be
# used for the map". A DoorDash card printing only "Customer dropoff" has, on
# the map above it, a white-on-black rounded label naming the customer's
# street. read_map_label crops the map above the card out of the straightened
# screen box, finds the dark pills and reads each as one line. These screens
# are SYNTHETIC: a light map with roads, a thin dark route, a red route chip,
# the app's "Uber" bubble and the label, every street invented.
from PIL import Image as _Img, ImageDraw as _Draw              # noqa: E402


def _dd_map(label='418 Fable Ave NE', size=(700, 1400), at=(250, 360), light=226,
            chip=True, tilt=0.0, left=None):
    w, h = size
    im = _Img.new('RGB', size, (light, light, light - 4))
    d = _Draw.Draw(im)
    for i in range(0, w, 90):                                   # roads
        d.line([(i, 0), (i + 120, h)], fill=(250, 250, 250), width=9)
    for j in range(40, h, 130):
        d.line([(0, j), (w, j + 40)], fill=(205, 205, 200), width=5)
    d.line([(120, 700), (260, 520), (330, 470), (420, 430)], fill=(40, 40, 40), width=4)
    d.ellipse([70, 330, 160, 420], fill=(25, 25, 25))           # the Uber bubble
    d.text((88, 352), 'Uber', font=TC.font(26), fill=(255, 255, 255))
    if chip:                                                   # a red route chip
        d.rounded_rectangle([380, 520, 600, 572], 26, fill=(200, 30, 50))
        d.text((400, 530), '12 min', font=TC.font(30), fill=(255, 255, 255))
    if label:
        f = TC.font(34)
        tw = int(d.textlength(label, font=f))
        pill = _Img.new('RGBA', (tw + 70, 74), (0, 0, 0, 0))
        _Draw.Draw(pill).rounded_rectangle([0, 0, tw + 69, 73], 37, fill=(18, 18, 18, 255))
        _Draw.Draw(pill).text((35, 16), label, font=f, fill=(255, 255, 255, 255))
        if tilt:
            pill = pill.rotate(tilt, expand=True, resample=_Img.BICUBIC)
        x = at[0] if left is None else left
        im.paste(pill, (x, at[1]), pill)
    # ...and the card below the map, white, where no label is looked for.
    d.rectangle([0, int(h * 0.63), w, h], fill=(250, 250, 250))
    d.rounded_rectangle([40, h - 150, w - 40, h - 60], 40, fill=(30, 30, 30))
    d.text((280, h - 128), 'Accept', font=TC.font(40), fill=(255, 255, 255))
    return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)


class _MapGeom(object):
    def __init__(self, img, roi=None, whole=False):
        h, w = img.shape[:2]
        self.quad = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], np.float32)
        self.roi = roi
        self.whole = whole


_ml = _dd_map()
_got = SP.read_map_label(_ml, _MapGeom(_ml))
eq('the map label: a black pill with white text above a DoorDash card is read as its street',
   (_got or {}).get('line'), '418 Fable Ave NE')
eq('...not clipped, inside the cap', ((_got or {}).get('clipped'),
                                      (_got or {}).get('ms', 99999) < SP.MAP_LABEL_CAP_S * 1000),
   (False, True))
_ml = _dd_map('10770 Kestrel Pkwy', tilt=2.5)
eq('...a label a degree or two off square, deskewed',
   (SP.read_map_label(_ml, _MapGeom(_ml)) or {}).get('line'), '10770 Kestrel Pkwy')
# One pill, and only the dark rounded boxes of a label's shape: the route's
# thin line, the round Uber bubble, the red chip and the card's own Accept bar
# (below the band) are none.
_ml = _dd_map()
_boxes = SP.map_label_boxes(SP.map_band(_ml, _MapGeom(_ml)), SP.MAP_LABEL_HEIGHT)
eq('...one box: not the route, the round bubble, the red chip or the Accept bar',
   len(_boxes), 1)
_ml = _dd_map(label=None)
eq('...a map with no label gives nothing', SP.read_map_label(_ml, _MapGeom(_ml)), None)
# The label running into the screen's left edge: the digits in front may be
# the tail of a longer number, so the street goes alone.
_ml = _dd_map('0770 Kestrel Pkwy', left=-40)
_got = SP.read_map_label(_ml, _MapGeom(_ml))
eq('...cut by the screen\'s left edge, the street alone and said clipped',
   ((_got or {}).get('line'), (_got or {}).get('clipped')), ('Kestrel Pkwy', True))
# The card's own store is never the customer's end.
_ml = _dd_map('2471 Fable Pkwy')
eq('...a label naming the card\'s own store\'s door is refused',
   SP.read_map_label(_ml, _MapGeom(_ml), store=['Lark Owl Grill', '2471 Fable Pkwy, Pyrn']),
   None)
# Bounded: low light, a dark-mode map, a whole-screen read and a screen with
# no corners are not looked at; the clock is held to the cap between reads.
_ml = _dd_map(light=60)
eq('...a dim picture (low light, a dark-mode map) is not looked at',
   SP.read_map_label(_ml, _MapGeom(_ml)), None)
_ml = _dd_map()
eq('...nor a whole-screen read, a ⌖ press\'s question',
   SP.read_map_label(_ml, _MapGeom(_ml, whole=True)), None)
_nogeom = _MapGeom(_ml)
_nogeom.quad = None
eq('...nor a screen with no corners', SP.read_map_label(_ml, _nogeom), None)
_reads = []
_t = [0.0]


def _slow_clock():
    _t[0] += 1.0
    return _t[0]


SP.read_map_label(_dd_map(), _MapGeom(_dd_map()),
                  ocr=lambda im: (_reads.append(1), 'Uber')[1], clock=_slow_clock)
ok_('...and past MAP_LABEL_CAP_S no further box is read', len(_reads) <= 1)
eq('...an OCR that throws is no label, not a crash',
   SP.read_map_label(_ml, _MapGeom(_ml), ocr=lambda im: 1 / 0), None)
# The band stops at a card box drawn inside it.
_ml = _dd_map(at=(250, 700))
eq('...the band stops at the top of a card box drawn inside it',
   (SP.read_map_label(_ml, _MapGeom(_ml, roi=[0.0, 0.45, 1.0, 0.55])) or {}).get('line'), None)

# Which readings it is asked for: DoorDash's offer card, its dropoff unknown.
_dd_card = SP.OP.parse('$12.35 incl. tips\n2 stops (11.2 mi) - 38 min\nLark Owl Grill\n'
                       '2471 Fable Parkway Southeast, Pyrn...\nCustomer dropoff')
eq('wants_map_label: DoorDash\'s card with "Customer dropoff", and not an Uber card',
   (SP.wants_map_label(_dd_card),
    SP.wants_map_label(SP.OP.parse('UberX $16.05 3 mins (1.1 mi) away 20 mins (7.3 mi) trip'))),
   (True, False))

# Off the loop: MapLabels reads on its own thread, once an offer, and hands
# back (offer, answer) once; submit never blocks.
_seen_reads = []


def _fake_read(frame, geom, store=None, seen=None):
    _seen_reads.append(store)
    return {'line': '418 Fable Ave NE', 'clipped': False, 'raw': 'x', 'ms': 1}


_labels = SP.MapLabels(threaded=True, read=_fake_read)
eq('MapLabels: a submit is taken', _labels.submit('o1', None, None, store=['Lark Owl Grill']), True)
eq('...and the same offer is not read twice', _labels.submit('o1', None, None), False)
_answer = None
for _ in range(200):
    _answer = _labels.take()
    if _answer:
        break
    _REAL_SLEEP(0.01)
eq('...its answer comes back once, with the offer it is for',
   (_answer, _labels.take()), (('o1', {'line': '418 Fable Ave NE', 'clipped': False,
                                       'raw': 'x', 'ms': 1}, {'press': False}), None))
eq('...the card\'s store handed to the read', _seen_reads, [['Lark Owl Grill']])
_labels.close()
_inline = SP.MapLabels(threaded=False, read=lambda f, g, store=None, seen=None: None)
_inline.submit('o2', None, None)
eq('...and under --no-thread it reads in submit, answering none found', _inline.take(),
   ('o2', None, {'press': False}))

# The owner's snap of 2 Nov 16:31, its shape on SYNTHETIC screens (invented
# streets): the label too long for its pill, cut with DoorDash's ellipsis,
# which the reader reads as three dots, sitting at the band's top left by the
# "Uber" bubble. Read by hand off the snap's frame, the reader found that
# pill and read it, and map_label refused its "..." (offer_parser
# MAP_LABEL_CUT); the read itself had only ever been asked of the card's
# FIRST frame, before DoorDash's map had fitted the route and put the label
# up.
_ml = _dd_map('2900 Kestrel Plains Pkwy N...', at=(40, 100))
_got = SP.read_map_label(_ml, _MapGeom(_ml), store=['Lark Owl Grill',
                                                    '164 Wren Hollow Pkwy, Brookvale, GA 90666'])
eq('the map label cut by the app\'s ellipsis, read as "...", at the band\'s top left: its street',
   (_got or {}).get('line'), '2900 Kestrel Plains Pkwy N')

# ...and that label nearer the top: the snap's pill sat 15 rows of 1400 under
# the band's old top (6%), so a phone sitting higher in the camera's frame
# would have cut it. The band now starts at the screen box's top
# (MAP_LABEL_BAND). The repo's rendered DoorDash stops screen
# (testcards.dd_stores_screen), the snap's label drawn at its 7.1% of the
# screen, the phone's status bar over the map and DoorDash's "Decline" pill
# at the top left, and the WHOLE screen moved up inside its box, as a phone
# higher in the mount moves it. Invented street; the bar and the pill drawn
# both ways (light and dark, white and black).
def _dd_top(label='2900 Kestrel Plains Pkwy N...', bar='light', decline='white', up=0.0):
    im = _Img.fromarray(cv2.cvtColor(TC.dd_stores_screen(label=None), cv2.COLOR_BGR2RGB))
    d = _Draw.Draw(im)
    fg = (20, 20, 20)
    if bar == 'dark':
        d.rectangle([0, 0, TC.W, 80], fill=(0, 0, 0))
        fg = (255, 255, 255)
    if bar:
        d.text((60, 18), '4:31', font=TC.font(40), fill=fg)
        for i in range(4):                                       # signal
            d.rectangle([800 + i * 16, 58 - i * 10, 810 + i * 16, 62], fill=fg)
        d.text((880, 20), '5G', font=TC.font(34), fill=fg)
        d.rounded_rectangle([950, 24, 1010, 56], 6, outline=fg, width=4)   # battery
        d.rectangle([956, 30, 994, 50], fill=fg)
        d.rectangle([1012, 34, 1018, 46], fill=fg)
        # ...and its percentage: with it a dark bar holds a label's share of
        # white (MAP_LABEL's 4% at least), so it IS a box, the case to show.
        d.text((660, 20), '87%', font=TC.font(34), fill=fg)
    if decline:
        back, ink = (((255, 255, 255), (20, 20, 20)) if decline == 'white'
                     else ((18, 18, 18), (255, 255, 255)))
        d.rounded_rectangle([40, 100, 330, 190], 45, fill=back)
        d.text((80, 118), 'X  Decline', font=TC.font(40), fill=ink)
    if label:
        y = int(round(0.0707 * TC.H))
        tw = int(d.textlength(label, font=TC.font(40)))
        d.rounded_rectangle([380, y, 460 + tw, y + 90], 44, fill=(12, 12, 12))
        d.text((420, y + 18), label, font=TC.font(40), fill=(255, 255, 255))
    a = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
    n = int(round(up * TC.H))
    return np.concatenate([a[n:], np.full((n, TC.W, 3), 250, np.uint8)]) if n else a


eq('the band starts at the screen box\'s top, a card box ending it only below 0.26 as before',
   (SP.MAP_LABEL_BAND, SP.MAP_LABEL_ROI_FLOOR), ((0.0, 0.62), 0.26))
_tops = []
for _bar, _dec, _up in (('light', 'white', 0.0), ('light', 'white', 0.02),
                        ('dark', 'black', 0.035), ('light', 'black', 0.05),
                        ('dark', 'white', 0.05)):
    _s = _dd_top(bar=_bar, decline=_dec, up=_up)
    _tops.append((SP.read_map_label(_s, _MapGeom(_s)) or {}).get('line'))
eq('...so the snap\'s label is read with the screen moved up 2%, 3.5% and 5% inside its box, '
   'under a light or a dark status bar, beside a white or a black "Decline" pill',
   _tops, ['2900 Kestrel Plains Pkwy N'] * 5)
_old_band = SP.MAP_LABEL_BAND
SP.MAP_LABEL_BAND = (0.06, 0.62)
try:
    _s = _dd_top(up=0.02)
    _was = SP.read_map_label(_s, _MapGeom(_s))
finally:
    SP.MAP_LABEL_BAND = _old_band
eq('...where the band\'s old top (6%) lost it at 2%', _was, None)
_noise = []
for _bar, _dec in (('light', 'white'), ('light', 'black'), ('dark', 'white'), ('dark', 'black')):
    _s = _dd_top(label=None, bar=_bar, decline=_dec)
    _noise.append(SP.read_map_label(_s, _MapGeom(_s)))
eq('...and with no label, neither the status bar (light or dark) nor the "Decline" pill (white '
   'or black) is read as one', _noise, [None] * 4)
_s = _dd_top(label=None, bar='dark', decline=None)
_bx = SP.map_label_boxes(SP.map_band(_s, _MapGeom(_s)), SP.MAP_LABEL_HEIGHT)
_handed = []
SP.read_map_label(_s, _MapGeom(_s), ocr=lambda im: (_handed.append(im.shape), '')[1])
eq('...a dark status bar is a box the whole band wide, which is never handed to the reader '
   '(taken off before MAP_LABEL_MOST are counted)',
   ([(b[0], b[2]) for b in _bx], _handed),
   ([(0, SP.map_band(_s, _MapGeom(_s)).shape[1])], []))
# ...nor takes a read's place: with one box allowed, the bar (the biggest box)
# counted first would leave the label unread.
_old_most = SP.MAP_LABEL_MOST
SP.MAP_LABEL_MOST = 1
try:
    _s = _dd_top(bar='dark', decline=None, up=0.02)
    _one = (SP.read_map_label(_s, _MapGeom(_s)) or {}).get('line')
finally:
    SP.MAP_LABEL_MOST = _old_most
eq('...nor takes the label\'s place among the boxes read (one allowed, the label still read)',
   _one, '2900 Kestrel Plains Pkwy N')
_lt = [100.0]
_lreads = []


def _late_read(frame, geom, store=None, seen=None):
    # The map with no label until its fourth frame, as DoorDash's settles.
    _lreads.append(frame)
    return {'line': '418 Fable Ave NE', 'clipped': False, 'raw': 'x', 'ms': 1} \
        if frame >= 4 else None


_late = SP.MapLabels(threaded=False, read=_late_read, clock=lambda: _lt[0])
_said = []
for _f in range(1, 12):                  # a card read every 0.75 s
    _late.submit('o3', _f, None)
    _said.append(_late.take())
    _lt[0] += 0.75
eq('MapLabels: an offer whose read found no label is asked again on a later frame, '
   'MAP_LABEL_AGAIN_S apart, until one is read — and never after',
   (_lreads, [s for s in _said if s and s[1]]),
   ([1, 4], [('o3', {'line': '418 Fable Ave NE', 'clipped': False, 'raw': 'x', 'ms': 1},
              {'press': False})]))
_lt[0] = 100.0
_thr = SP.MapLabels(threaded=True,
                    read=lambda f, g, store=None, seen=None: {'line': '9 Wren St', 'raw': 'x'},
                    clock=lambda: _lt[0])
_thr.submit('o5', None, None)
for _ in range(200):
    if _thr.take():
        break
    _REAL_SLEEP(0.01)
_lt[0] += 10.0
eq('...on its thread too: once read, the offer is not taken again',
   _thr.submit('o5', None, None), False)
_thr.close()

# The owner's snap of 7 Nov 21:34, its shape on RENDERED screens (invented
# store, door and street): a one-store DoorDash card printing "Customer
# dropoff", the phone's map first DoorDash's OVERVIEW heat map (orange zones,
# round flame pins, restaurant names in plain dark text, no pill) and only
# 27 s later the route with the customer's pill above its person pin. Five
# asks two seconds apart were all spent on the overview; the label is now
# asked for as long as the card is read, and an ask with no pill to read is
# no attempt.
_DD_ONE = (('Lark Owl Tacos', '1761 Fernhill Road Northwest, Solv...'),)


def _dd_one(view, label='286 Wrenfield Dr NW'):
    return TC.dd_stores_screen(pay='$7.10', journey='2 stops (4.8 mi) • 42 min',
                               stores=_DD_ONE, tail=('Customer dropoff', None),
                               label=label, map_view=view)


_dd_one_card = SP.OP.parse('$7.10\n2 stops (4.8 mi) - 42 min\nLark Owl Tacos\n'
                           '1761 Fernhill Road Northwest, Solv...\nCustomer dropoff')
_one_stores = SP.label_stores(_dd_one_card)
eq('label_stores: the card\'s store name and its printed door (as the parser keeps it), '
   'each once', _one_stores, ['Lark Owl Tacos', '1761 Fernhill Road Northwest'])
_two_card = SP.OP.parse('$14.10 incl. tips\n3 stops (8.7 mi) - 33 min\nLark Owl Pizza\n'
                        '4410 Fernhill Road Northwest, ...\nMaple Run Creamery\n'
                        '2516 Quillon Street, Brookvale, 301...\nCustomer dropoff')
ok_('...and on a two-store card both stores\' doors (%r)' % SP.label_stores(_two_card),
    '2516 Quillon Street, Brookvale' in SP.label_stores(_two_card)
    and '4410 Fernhill Road Northwest' in SP.label_stores(_two_card))
eq('the spacing, the offer\'s life and the cap on attempts, all chosen',
   (SP.MAP_LABEL_AGAIN_S, SP.MAP_LABEL_LIFE_S, SP.MAP_LABEL_TRIES), (2.0, 75.0, 20))

_ov, _rt = _dd_one('overview'), _dd_one('route')
_ov_seen, _rt_seen, _ocrs = {}, {}, []


def _counting_ocr(image):
    _ocrs.append(image.shape)
    return SP.PL.ocr(image, SP.MAP_LABEL_OCR)


eq('the overview map: no label, no box found, and tesseract never run on it',
   (SP.read_map_label(_ov, _MapGeom(_ov), store=_one_stores, ocr=_counting_ocr,
                      seen=_ov_seen), _ov_seen.get('boxes'), _ocrs), (None, 0, []))
_got = SP.read_map_label(_rt, _MapGeom(_rt), store=_one_stores, seen=_rt_seen)
eq('the route map: the pill above the person pin read as the customer\'s street, '
   'number and street, no town',
   ((_got or {}).get('line'), _rt_seen.get('boxes')), ('286 Wrenfield Dr NW', 1))
# ...and its overview names are plain text: drawn as the snap draws them, the
# heat map's names and its filled black flame pin are no pill.
eq('...the overview\'s restaurant names (plain text) and flame pins are no box',
   SP.map_label_boxes(SP.map_band(_ov, _MapGeom(_ov)), SP.MAP_LABEL_HEIGHT), [])
# The store's own door on the pill, spelt as a map spells it, is never taken.
_st = _dd_one('route', label='1761 Fernhill Rd NW')
_st_seen = {}
eq('a pill reading the store\'s printed door, abbreviated ("Rd NW" for "Road Northwest"), '
   'is refused: the store\'s door is never the dropoff',
   (SP.read_map_label(_st, _MapGeom(_st), store=_one_stores, seen=_st_seen),
    _st_seen.get('boxes'), _st_seen.get('raws')), (None, 1, ['1761 Fernhill Rd NW']))

# The card's life, on MapLabels with the real reader and a clock of its own:
# reads 1.5 s apart, the overview for the first 27 s, then the route.
_ct = [100.0]
_life = SP.MapLabels(threaded=False, clock=lambda: _ct[0])
_answers, _asked_at = [], []
for _i in range(30):
    _frame = _ov if _ct[0] - 100.0 < 27.0 else _rt
    if _life.submit('dd7', _frame, _MapGeom(_frame), store=_one_stores):
        _asked_at.append(round(_ct[0] - 100.0, 1))
        _answers.append(_life.take())
    _ct[0] += 1.5
_found = [a for a in _answers if a and a[1]]
eq('MapLabels over the card\'s life: the label read on the first ask after the route came up '
   '(27 s in), after the overview',
   ([(a[0], a[1]['line']) for a in _found], [t for t, a in zip(_asked_at, _answers) if a[1]]),
   ([('dd7', '286 Wrenfield Dr NW')], [27.0]))
eq('...the overview\'s asks were each no attempt (no box to read), and once read never again',
   (_life.asks('dd7'), [a[2]['boxes'] for a in _answers[:-1]].count(0) == len(_answers) - 1),
   ((len(_asked_at), 0), True))
ok_('...where five asks two seconds apart would have ended before it (%d asks on the '
    'overview, the last %.1f s in)' % (len(_asked_at) - 1, _asked_at[-2]),
    len(_asked_at) - 1 > 5 and _asked_at[4] < 27.0)

# Bounded: a map with no pill is asked until the offer's life is up; one with a
# pill that never reads as a street, MAP_LABEL_TRIES times.
_ct[0] = 100.0


def _no_pill(frame, geom, store=None, seen=None):
    seen.update(boxes=0, raws=[], ms=30)
    return None


def _bad_pill(frame, geom, store=None, seen=None):
    seen.update(boxes=1, raws=['Decline'], ms=60)
    return None


_np = SP.MapLabels(threaded=False, read=_no_pill, clock=lambda: _ct[0])
_np_at = []
for _i in range(200):
    if _np.submit('np', _i, None):
        _np_at.append(_ct[0] - 100.0)
    _ct[0] += 0.75
eq('a map with no pill is asked every MAP_LABEL_AGAIN_S until MAP_LABEL_LIFE_S, then never: '
   'asks, attempts, the last ask',
   (_np.asks('np'), max(_np_at) < SP.MAP_LABEL_LIFE_S), ((34, 0), True))
_ct[0] = 100.0
_bp = SP.MapLabels(threaded=False, read=_bad_pill, clock=lambda: _ct[0])
for _i in range(200):
    _bp.submit('bp', _i, None)
    _ct[0] += 0.75
eq('...one whose pill never reads as a street ("Decline") is read MAP_LABEL_TRIES times',
   _bp.asks('bp'), (SP.MAP_LABEL_TRIES, SP.MAP_LABEL_TRIES))
# The cost bound: at most 1 + LIFE/AGAIN asks an offer, of which at most TRIES
# run tesseract, each held to MAP_LABEL_CAP_S, on the label's own thread.
ok_('...so an offer costs at most %d asks, %d of them read, %.0f s of reading in all, '
    'never on the camera\'s loop' % (1 + int(SP.MAP_LABEL_LIFE_S / SP.MAP_LABEL_AGAIN_S),
                                     SP.MAP_LABEL_TRIES, SP.MAP_LABEL_TRIES * SP.MAP_LABEL_CAP_S),
    1 + int(SP.MAP_LABEL_LIFE_S / SP.MAP_LABEL_AGAIN_S) <= 38
    and SP.MAP_LABEL_TRIES * SP.MAP_LABEL_CAP_S <= 30)
# Measured, the two kinds of ask on the rendered screens: the overview's (warp
# and box search, no tesseract) and the route's (one box read). Five each; the
# medians are printed for the record, held only to the cap.
_ms = {'overview': [], 'route': []}
for _k, _img in (('overview', _ov), ('route', _rt)):
    for _ in range(5):
        _s = {}
        SP.read_map_label(_img, _MapGeom(_img), store=_one_stores, seen=_s)
        _ms[_k].append(_s['ms'])
_med = {k: sorted(v)[2] for k, v in _ms.items()}
print('map label ask, median of 5 on this machine: overview %d ms, route %d ms'
      % (_med['overview'], _med['route']))
ok_('...and each ask inside MAP_LABEL_CAP_S (%r)' % _med,
    max(_med.values()) < SP.MAP_LABEL_CAP_S * 1000)

# ⌖ over the card: a press asks whatever the spacing, life or count, one read
# of an offer at a time, and not once a label is read.
_ct[0] = 100.0
_pr = SP.MapLabels(threaded=False, read=_no_pill, clock=lambda: _ct[0])
_pr.submit('pr', 0, None)
_ct[0] += 0.5
eq('a press is asked inside MAP_LABEL_AGAIN_S of the last ask, and said a press',
   (_pr.submit('pr', 1, None), _pr.submit('pr', 2, None, press=True), _pr.take(),
    _pr.take()[2]['press']), (False, True, ('pr', None, {'boxes': 0, 'raws': [], 'ms': 30,
                                                          'press': False}), True))
_ct[0] += 500.0
eq('...and past the offer\'s life', _pr.submit('pr', 3, None, press=True), True)
_pf = SP.MapLabels(threaded=False, read=lambda f, g, store=None, seen=None: {'line': '9 Wren St'},
                   clock=lambda: _ct[0])
_pf.submit('pf', 0, None)
eq('...but not once the label is read', (_pf.found('pf'), _pf.submit('pf', 1, None, press=True)),
   (True, False))
# On the thread: a press takes the place of a card read's ask still waiting.
import threading as _thr_mod                                   # noqa: E402
_gate = _thr_mod.Event()
_order = []


def _gated(frame, geom, store=None, seen=None):
    _gate.wait(5)
    _order.append(frame)
    return None


_pq = SP.MapLabels(threaded=True, read=_gated, clock=lambda: _ct[0])
_pq.submit('a', 'a', None)                  # running, held at the gate
for _ in range(100):
    if _pq._work.empty():
        break
    _REAL_SLEEP(0.01)
_pq.submit('b', 'b', None)                  # waiting
_waited = _pq.submit('c', 'c', None)        # refused: the queue is full
_pressed = _pq.submit('d', 'd', None, press=True)
_gate.set()
for _ in range(300):
    if len(_order) >= 2:
        break
    _REAL_SLEEP(0.01)
_REAL_SLEEP(0.05)
eq('...a press takes the waiting card read\'s place on the thread; a card read waits its turn',
   (_waited, _pressed, _order, _pq.asks('b')), (False, True, ['a', 'd'], (0, 0)))
_pq.close()

# The press's frame is read against the card's corners, not the whole-screen
# crop its text was read through.
_pg = _MapGeom(_rt, whole=True)
eq('label_geometry: a press\'s whole-screen geometry, as a card read\'s, reads the pill',
   ((SP.read_map_label(_rt, _pg) or {}).get('line'),
    (SP.read_map_label(_rt, SP.label_geometry(_pg), store=_one_stores) or {}).get('line'),
    SP.label_geometry(None)), (None, '286 Wrenfield Dr NW', None))

# ...AND THE MOUNT ROUND THE PHONE IS NOT THE MAP (the owner's snap of 21 Nov,
# MAP_LABEL_LIT). RENDERED, every name invented: a two-store card for two
# customers, the phone dimmed and set in a black mount, and corners that are
# a coarse box round it (the frame's top, a margin either side) as that
# snap's were. The band then holds the mount's black too, over
# MAP_LABEL_DARK_SHARE, and the reader refused every frame at the gate: no
# box, no OCR, no try, for the card's whole life.
_DD_TWO = (('Lark Owl Grill', '4410 Fernhill Road Northwest, Brook...'),
           ('Maple Run Creamery', '2516 Quillon Street, Brookvale, 301...'))
_dd_two_card = SP.OP.parse('$13.20 incl. tips\n4 stops (6.1 mi) - 37 min\nLark Owl Grill\n'
                           '4410 Fernhill Road Northwest, Brook...\nMaple Run Creamery\n'
                           '2516 Quillon Street, Brookvale, 301...\nMultiple dropoffs (2 stops)')
_two_stores = SP.label_stores(_dd_two_card)
_PILL_A = ('1020 Quillfern Pkwy SE', (20, 520))      # at the map's left, as the snap's first
_PILL_B = ('3708 Quillfern Rdg', (300, 640))         # mid-map, as its second


def _mounted(view, pills=(), left=200, right=110, top=220, light=0.8):
    im = TC.dd_stores_screen(pay='$13.20', journey='4 stops (6.1 mi) • 37 min', stores=_DD_TWO,
                             tail=('Multiple dropoffs (2 stops)', None), label=None,
                             map_view=view)
    pil = _Img.fromarray(cv2.cvtColor(im, cv2.COLOR_BGR2RGB))
    d = _Draw.Draw(pil)
    for text, (x0, y0) in pills:
        f = TC.font(40)
        tw = int(f.getlength(text))
        d.rounded_rectangle([x0, y0, x0 + tw + 80, y0 + 90], radius=44, fill=(12, 12, 12))
        d.text((x0 + 40, y0 + 18), text, font=f, fill=(255, 255, 255))
    scr = cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)
    h, w = scr.shape[:2]
    out = np.full((h + top, w + left + right, 3), (14, 16, 14), np.uint8)
    out[top:, left:left + w] = (scr * light).astype(np.uint8)
    return out


def _MountGeom(img, top=220):
    # The coarse box: the whole mounted picture, the card box's top where
    # the card starts, as the snap's map.json gave both.
    return _MapGeom(img, roi=[0.02, (top + TC.DD_TOP) / float(img.shape[0]), 0.98, 0.9])


_m_ov, _m_rt = _mounted('overview'), _mounted('route')
_m_a, _m_b = _mounted('route', (_PILL_A,)), _mounted('route', (_PILL_B,))
_m_band = SP.map_band(_m_a, _MountGeom(_m_a))
ok_('the mounted band is over the dark-mode gate as the snap\'s was (%.2f near black)'
    % float((_m_band.max(axis=2) < SP.MAP_LABEL_BLACK).mean()),
    float((_m_band.max(axis=2) < SP.MAP_LABEL_BLACK).mean()) > SP.MAP_LABEL_DARK_SHARE)
_ma_seen = {}
eq('...and its pill is read off the screen inside the mount, number and street, "Rdg" as '
   'well as "Pkwy SE"',
   ((SP.read_map_label(_m_a, _MountGeom(_m_a), store=_two_stores, seen=_ma_seen) or {})
    .get('line'), _ma_seen.get('boxes'),
    (SP.read_map_label(_m_b, _MountGeom(_m_b), store=_two_stores) or {}).get('line')),
   ('1020 Quillfern Pkwy SE', 1, '3708 Quillfern Rdg'))
_ocrs[:] = []
_mo_seen = {}
eq('...the mounted overview still gives no box and runs no OCR',
   (SP.read_map_label(_m_ov, _MountGeom(_m_ov), store=_two_stores, ocr=_counting_ocr,
                      seen=_mo_seen), _mo_seen.get('boxes'), _ocrs), (None, 0, []))
eq('map_lit: a tight screen box is cut by nothing; a black screen has nothing lit',
   (SP.map_lit(SP.map_band(_ml, _MapGeom(_ml))).shape,
    SP.map_band(_ml, _MapGeom(_ml)).shape, SP.map_lit(np.zeros((40, 60, 3), np.uint8))),
   (SP.map_band(_ml, _MapGeom(_ml)).shape, SP.map_band(_ml, _MapGeom(_ml)).shape, None))

# The card's life in the mount: the map on the car with no route for 9 s (the
# overview, then the route with no pill), then the first customer's pill; the
# card read every 1.5 s as the snap's was read 1-6 s apart. One customer
# wanted: read on the first ask after the pill came up, the asks before it no
# attempt.
_ct[0] = 100.0
_mlife = SP.MapLabels(threaded=False, clock=lambda: _ct[0])
_mans = []
for _i in range(12):
    _t = _ct[0] - 100.0
    _frame = _m_ov if _t < 4.0 else _m_rt if _t < 9.0 else _m_a
    if _mlife.submit('mt1', _frame, _MountGeom(_frame), store=_two_stores):
        _mans.append((round(_t, 1), _mlife.take()))
    _ct[0] += 1.5
eq('MapLabels in the mount: the pill read on the first ask after it came up (9 s in), the '
   'empty map\'s asks no attempt',
   ([(t, a[1]['line']) for t, a in _mans if a[1]], _mlife.asks('mt1'), _mlife.found('mt1')),
   ([(9.0, '1020 Quillfern Pkwy SE')], (len(_mans), 0), True))

# Two customers: label_want reads the card's count, and the offer is asked on
# after its first street until the second is read. The pill that stays put is
# passed over unread; the moved one is read.
eq('label_want: "Multiple dropoffs (2 stops)" wants two labels, "Customer dropoff" one',
   (SP.label_want(_dd_two_card), SP.label_want(_dd_one_card), SP.label_want(None),
    SP.label_want({'dropoffs': 9})), (2, 1, 1, SP.MAP_LABEL_MOST))
_ct[0] = 100.0
_two_ocr = []


def _two_read(frame, geom, store=None, seen=None, every=False, skip=None):
    return SP.read_map_label(frame, geom, store=store, seen=seen, every=every, skip=skip,
                             ocr=lambda im: (_two_ocr.append(_ct[0] - 100.0),
                                             SP.PL.ocr(im, SP.MAP_LABEL_OCR))[1])


_two = SP.MapLabels(threaded=False, read=_two_read, clock=lambda: _ct[0])
_tans = []
for _i in range(16):
    _t = _ct[0] - 100.0
    _frame = _m_rt if _t < 6.0 else _m_a if _t < 15.0 else _m_b
    if _two.submit('mt2', _frame, _MountGeom(_frame), store=_two_stores,
                   want=SP.label_want(_dd_two_card)):
        _got2 = _two.take()
        if _got2[1]:
            _tans.append((round(_t, 1), _got2[1]['line'], _got2[1].get('all')))
    _ct[0] += 1.5
eq('a card for two customers: each pill read on the first ask after it came up, the second '
   'telling both streets, the first first',
   _tans, [(6.0, '1020 Quillfern Pkwy SE', ['1020 Quillfern Pkwy SE']),
           (15.0, '3708 Quillfern Rdg', ['1020 Quillfern Pkwy SE', '3708 Quillfern Rdg'])])
eq('...the first pill, still up between, passed over with no OCR and no attempt; asked no more '
   'once both are read',
   ([round(t, 1) for t in _two_ocr], _two.asks('mt2')[1], _two.found('mt2'),
    _two.submit('mt2', _m_b, _MountGeom(_m_b), want=2)),
   ([6.0, 15.0], 0, True, False))
eq('...a pill read at the screen\'s edge (its street alone) and whole later is one customer',
   (SP._same_street('Quillfern Pkwy SE', '1020 Quillfern Pkwy SE'),
    SP._same_street('1020 Quillfern Pkwy SE', '3708 Quillfern Rdg')), (True, False))
_one_want = SP.MapLabels(threaded=False, read=_two_read, clock=lambda: _ct[0])
_one_want.submit('mt3', _m_a, _MountGeom(_m_a), store=_two_stores)
eq('...and a card for one customer is never asked again after its street, as before',
   (_one_want.found('mt3'), _one_want.submit('mt3', _m_b, _MountGeom(_m_b))), (True, False))
_two_line = said(lambda: SP.emit_offer('x', _dd_two_card, {'ready': False},
                                       map_label='1020 Quillfern Pkwy SE',
                                       map_labels=['1020 Quillfern Pkwy SE', '3708 Quillfern Rdg']))
eq('the offer line carries every street read (`mapLabels`), the first as `mapLabel`; one '
   'street alone, none',
   (_two_line['offer'].get('mapLabel'), _two_line['offer'].get('mapLabels'),
    said(lambda: SP.emit_offer('x', _dd_two_card, {'ready': False}, map_label='9 Wren St',
                               map_labels=['9 Wren St']))['offer'].get('mapLabels')),
   ('1020 Quillfern Pkwy SE', ['1020 Quillfern Pkwy SE', '3708 Quillfern Rdg'], None))

# The offer line carries it, and DoorDash's stop count, and nothing that
# reads as a verdict.
_with_label = said(lambda: SP.emit_offer('x', _dd_card, {'ready': True, 'perHour': 20.0,
                                                         'cardMinutes': 38.0},
                                         map_label='418 Fable Ave NE'))
eq('the offer line carries the map label and the card\'s stops, the dropoff still none',
   (_with_label['offer'].get('mapLabel'), _with_label['offer'].get('stops'),
    _with_label['offer'].get('dropoff')), ('418 Fable Ave NE', 2, None))
ok_('...and no verdict', 'ready' not in _with_label)
eq('...and without one, mapLabel is None',
   said(lambda: SP.emit_offer('x', _dd_card, {'ready': False}))['offer'].get('mapLabel', 'absent'),
   None)

# --- the map band, kept once per offer (MAP_BANDS_DIR) ------------------------
#
# Collection only: the map above every offer card, Uber's and DoorDash's, at
# full resolution, for an offline study of where orders drop off. SYNTHETIC
# screens: _dd_map's invented streets, and the test UberX screen.
_bands_dir = tempfile.mkdtemp()
_bands_log = []
_real_log_b = SP.log
SP.log = _bands_log.append
try:
    _mb = SP.MapBands(os.path.join(_bands_dir, 'mapbands'), threaded=False)
    _ddm = _dd_map()
    _meta = SP.map_band_meta('o-dd1', _dd_card, _MapGeom(_ddm),
                             where={'lat': 44.98, 'lon': -93.27, 'ok': True, 'err': 8.0,
                                    'ageSeconds': 1.2})
    eq('map band: a DoorDash offer\'s band is taken', _mb.submit('o-dd1', _ddm, _MapGeom(_ddm), _meta),
       True)
    _jpg = os.path.join(_bands_dir, 'mapbands', 'o-dd1.jpg')
    _side = json.load(open(os.path.join(_bands_dir, 'mapbands', 'o-dd1.json')))
    _img = cv2.imread(_jpg)
    eq('...written as <offer id>.jpg, the band at full resolution (868 of 1400 rows: from the '
       'screen box\'s top, MAP_LABEL_BAND)',
       (_img is not None, _img.shape[0] if _img is not None else None), (True, 868))
    eq('...with a sidecar naming the offer, the app and the screen',
       (_side['offerId'], _side['app'], _side['screen']), ('o-dd1', 'doordash', 'dd.offer'))
    eq('...the card\'s miles, minutes and store',
       (_side['miles'], _side['minutes'], _side['pickup']),
       (_dd_card.get('miles'), _dd_card.get('minutes'), _dd_card.get('pickup')))
    eq('...the fix the row got',
       (_side['lat'], _side['lon'], _side['gpsOk'], _side['gpsErr'], _side['gpsAge']),
       (44.98, -93.27, True, 8.0, 1.2))
    eq('...and what relates its pixels to the screen box',
       (_side['band']['warpHeight'], _side['band']['top'], _side['band']['bottom'],
        _side['band']['scale'], len(_side['geom']['quad']), _side['geom']['frame']),
       (1400, 0.0, 0.62, 1.0, 4, [1400, 700]))
    eq('...and once per offer, not once per read', _mb.submit('o-dd1', _ddm, _MapGeom(_ddm), _meta),
       False)
    # ...and replaced by the band of the frame a map label was read off
    # (tell_label): the card's first band is the map before its route and
    # pill are up (the snaps of 2 and 21 Nov).
    eq('...replaced by the band a map label was read off, its sidecar naming the label',
       (_mb.relabel('o-dd1', _m_a, _MountGeom(_m_a), dict(_meta),
                    label=['1020 Quillfern Pkwy SE']),
        json.load(open(os.path.join(_bands_dir, 'mapbands', 'o-dd1.json'))).get('label'),
        cv2.imread(os.path.join(_bands_dir, 'mapbands', 'o-dd1.jpg')).shape[:2]),
       (True, ['1020 Quillfern Pkwy SE'], SP.map_band(_m_a, _MountGeom(_m_a)).shape[:2]))
    for _ in range(5):
        _mb.relabel('o-dd1', _m_a, _MountGeom(_m_a), dict(_meta), label=['x'])
    eq('...%d times at most an offer' % SP.MAP_BANDS_TRIES,
       _mb.relabel('o-dd1', _m_a, _MountGeom(_m_a), dict(_meta), label=['x']), False)

    eq('...latest() names it for a snap', (_mb.latest() or {}).get('offerId'), 'o-dd1')
    eq('...but not once it is older than two minutes',
       _mb.latest(now=time.time() + SP.SNAP_BAND_AGE_S + 5), None)

    _ux = TC.uberx_screen()
    _umeta = SP.map_band_meta('o-ub1', {'text': 'UberX\nExclusive\n$16.05\n23 min (8.4 mi) total',
                                        'miles': 8.4, 'minutes': 23.0}, _MapGeom(_ux))
    _mb.submit('o-ub1', _ux, _MapGeom(_ux), _umeta)
    _uside = json.load(open(os.path.join(_bands_dir, 'mapbands', 'o-ub1.json')))
    eq('an Uber offer\'s band is kept too, its sidecar saying so',
       (os.path.isfile(os.path.join(_bands_dir, 'mapbands', 'o-ub1.jpg')), _uside['app'],
        _uside['screen'], _uside['lat'], _uside['gpsOk']),
       (True, 'uber', 'uber.offer', None, None))
    eq('...and an Uber add-on popup is an offer card like any other',
       SP.map_band_meta('o-add', {'text': 'Add to your trip\n+ $5.10\n+12 min (+3.0 mi)'},
                        _MapGeom(_ux))['app'], 'uber')

    # No corners, a ⌖ read of the whole screen, low light: skipped, and tried
    # again on a later read, a few times at most.
    eq('no corners: nothing kept', (_mb.submit('o-x', _ddm, None), _mb.outcomes[-1]),
       (True, ('o-x', 'no band')))
    eq('a whole-screen read: nothing kept', (_mb.submit('o-w', _ddm, _MapGeom(_ddm, whole=True)),
                                             _mb.outcomes[-1][1]), (True, 'no band'))
    _dark = (_ddm * 0.05).astype(np.uint8)
    _mb.submit('o-dark', _dark, _MapGeom(_dark))
    eq('low light: nothing kept', (_mb.outcomes[-1], os.path.exists(
        os.path.join(_bands_dir, 'mapbands', 'o-dark.jpg'))), (('o-dark', 'dim'), False))
    for _ in range(5):
        _mb.submit('o-dark', _dark, _MapGeom(_dark))
    eq('...tried again on later reads, %d times at most' % SP.MAP_BANDS_TRIES,
       sum(1 for o in _mb.outcomes if o[0] == 'o-dark'), SP.MAP_BANDS_TRIES)

    # The time cap: an encode slower than MAP_BANDS_CAP_S is not written.
    _t = [100.0]

    def _slow(image, quality):
        _t[0] += SP.MAP_BANDS_CAP_S + 0.2
        return b'\xff\xd8slow'

    _slowb = SP.MapBands(os.path.join(_bands_dir, 'slow'), threaded=False, encode=_slow,
                         clock=lambda: _t[0])
    _slowb.submit('o-s', _ddm, _MapGeom(_ddm), {'geom': {}})
    eq('an encode over its %.1fs cap is dropped, not written' % SP.MAP_BANDS_CAP_S,
       (_slowb.outcomes[-1], os.path.exists(os.path.join(_bands_dir, 'slow', 'o-s.jpg'))),
       (('o-s', 'slow'), False))
    ok_('...and said in the log, once', sum('over its' in m for m in _bands_log) == 1)

    # Off the loop: a slow band never holds up submit.
    _gate = _threading.Event()

    def _held_band(frame, geom):
        _gate.wait(5)
        return None

    _thr = SP.MapBands(os.path.join(_bands_dir, 'thr'), threaded=True, band=_held_band)
    _t0 = time.monotonic()
    _r = (_thr.submit('o-t1', _ddm, _MapGeom(_ddm)), _thr.submit('o-t2', _ddm, _MapGeom(_ddm)))
    _sub = time.monotonic() - _t0
    ok_('threaded: submit returns at once while a band is being cut (%.1fms)' % (_sub * 1000),
        _sub < 0.05)
    _gate.set()
    _thr.close()

    # The ring: a count cap and a byte cap, the oldest going first.
    _ring = os.path.join(_bands_dir, 'ring')
    _rb = SP.MapBands(_ring, keep=3, threaded=False, encode=lambda im, q: b'\xff' * 1000)
    for _i in range(5):
        _rb.submit('r%d' % _i, _ddm, _MapGeom(_ddm), {'geom': {}})
        for _f in ('r%d.jpg' % _i, 'r%d.json' % _i):
            os.utime(os.path.join(_ring, _f), (1000 + _i, 1000 + _i))
    _rb.prune()
    eq('the ring keeps the newest %d by count, each .json with its .jpg' % 3,
       sorted(os.listdir(_ring)),
       ['r2.jpg', 'r2.json', 'r3.jpg', 'r3.json', 'r4.jpg', 'r4.json'])
    _side_b = os.path.getsize(os.path.join(_ring, 'r4.json'))
    _rb.keep, _rb.max_bytes = 400, 2 * (1000 + _side_b) + 10
    _rb.prune()
    eq('...and within its byte cap', sorted(f for f in os.listdir(_ring) if f.endswith('.jpg')),
       ['r3.jpg', 'r4.jpg'])

    # A disk that cannot be written: never fatal, said once.
    _blocker = os.path.join(_bands_dir, 'a-file')
    open(_blocker, 'w').close()
    _db = SP.MapBands(os.path.join(_blocker, 'mapbands'), threaded=False)
    _r1 = _db.submit('d1', _ddm, _MapGeom(_ddm), {'geom': {}})
    _r2 = _db.submit('d2', _ddm, _MapGeom(_ddm), {'geom': {}})
    eq('a disk error is no error to the loop', (_r1, _r2, [o[1] for o in _db.outcomes]),
       (True, True, ['disk', 'disk']))
    eq('...and logged once', sum('could not write' in m for m in _bands_log), 1)

    # The setting: on by default, off by config or environment.
    eq('map bands on by default, at 400 files and 150MB',
       SP.map_bands_setting({}, env={}), (True, 400, 150 * 1024 * 1024, None))
    eq('...off with "mapBands": false',
       SP.map_bands_setting({'mapBands': False}, env={})[0], False)
    eq('...off with MAP_BANDS=0', SP.map_bands_setting({}, env={'MAP_BANDS': '0'})[:1], (False,))
    eq('...and the caps move with mapBandsKeep and mapBandsMB',
       SP.map_bands_setting({'mapBandsKeep': 50, 'mapBandsMB': 10}, env={})[1:3],
       (50, 10 * 1024 * 1024))

    # A snap carries the newest band in as map.jpg and map.json, before
    # reader.json, and reader.json says which offer it was.
    _sfold = os.path.join(_bands_dir, 'snap')
    os.makedirs(_sfold)
    _rec = {'v': 1}
    SP.answer_snap(_sfold, None, _rec, band=_mb.latest())
    _said_snap = json.load(open(os.path.join(_sfold, 'reader.json')))
    eq('a snap carries the newest map band and its sidecar',
       (sorted(os.listdir(_sfold)), (_said_snap.get('mapBand') or {}).get('offerId')),
       (['map.jpg', 'map.json', 'reader.json'], 'o-ub1'))
    eq('...byte for byte', open(os.path.join(_sfold, 'map.jpg'), 'rb').read(),
       open(os.path.join(_bands_dir, 'mapbands', 'o-ub1.jpg'), 'rb').read())
    _sfold2 = os.path.join(_bands_dir, 'snap2')
    os.makedirs(_sfold2)
    SP.answer_snap(_sfold2, None, {'v': 1}, band=None)
    eq('...and with none to carry, none, said as that',
       (sorted(os.listdir(_sfold2)),
        json.load(open(os.path.join(_sfold2, 'reader.json'))).get('mapBand', 'absent')),
       (['reader.json'], None))
finally:
    SP.log = _real_log_b
    shutil.rmtree(_bands_dir, ignore_errors=True)

# --- a black crop is not handed to tesseract (PL.DARK_SKIP_BELOW) -------------
#
# 29 Oct: the phone's screen off, the box holding the sensor's noise, and every
# read 16-25s of tesseract finding words in it. Synthetic frames through the
# real Scanner and the real engine: the black one is skipped, fast, and reads
# as an empty read; a dim dark-mode card — dark on average, its text bright —
# and a normal card are read as before; and a ⌖ press's geometry reads the
# black one anyway.
_DW = 760
_dq = TC.screen_corners(_DW)
_drng = np.random.RandomState(29)
# Mean 1, the 29 Oct crops' 1.0-2.5, and a sigma that puts its hot pixels at
# 6-7, the brightest of theirs.
_black = np.clip(_drng.normal(1.0, 2.0, (TC.SENSOR[0], TC.SENSOR[1], 3)),
                 0, 255).astype(np.uint8)


def _dread(frame, **geo):
    sc = PL.Scanner(quad=_dq)
    t = time.perf_counter()
    out = sc.settle(sc.look_many([frame], 1.0, sc.geometry(**geo)))[0]
    return out, time.perf_counter() - t


_bo, _bt = _dread(_black)
eq('a black noise frame is not read: skipped as dark, bright end %r under %d'
   % (_bo.get('peak'), PL.DARK_SKIP_BELOW), _bo.get('skipped'), 'dark')
eq('...and reports itself as an empty read does: no text, no payout, no offer',
   (_bo['text'], _bo['parsed']['pay'], _bo['parsed']['complete'], _bo['clipped']),
   ('', None, False, False))
ok_('...fast: %.0fms, no OCR at all (%.1fms of it)' % (_bt * 1000, _bo['ms']['ocr']),
    _bt < 0.5 and _bo['ms']['ocr'] == 0.0)
_bw, _ = _dread(_black, whole=True)
eq('...a whole-screen read nobody pressed for skips it too', _bw.get('skipped'), 'dark')
_bp, _bpt = _dread(_black, whole=True, skip_dark=False)
eq('...but a ⌖ press\'s geometry reads it: the driver asked (%.1fs)' % _bpt,
   (_bp.get('skipped'), _bp['parsed']['pay']), (None, None))

# The dark-mode card at 6% — the box's own brightness reading 4, the card the
# note under scan_pi's STALL_SAY records the reader reading.
_dim = (TC.uberx_screen(TC.DARK).astype(np.float32) * 0.06).astype(np.uint8)
_do, _ = _dread(TC.mount(_dim, _DW, cabin=2))
_dbox = cv2.cvtColor(PL.warp(TC.mount(_dim, _DW, cabin=2), np.float32(_dq), 600),
                     cv2.COLOR_BGR2GRAY)
ok_('a dim dark-mode card is dark on average (mean %.1f) and bright where its text is'
    % float(_dbox.mean()), float(_dbox.mean()) < 8)
eq('...and is NOT skipped (bright end %r): it reads $16.05' % _do.get('peak'),
   (_do.get('skipped'), _do['parsed']['pay']), (None, 16.05))
_no, _ = _dread(TC.mount(TC.uberx_screen(), _DW))
eq('a normal card is not skipped, and reads as it did',
   (_no.get('skipped'), _no['parsed']['pay'], _no['parsed']['minutes']), (None, 16.05, 23.0))
ok_('the floor has room under the dim card\'s bright end (%r against %d)'
    % (_do.get('peak'), PL.DARK_SKIP_BELOW), _do['peak'] >= PL.DARK_SKIP_BELOW + 3)

# The health line and the log: counted as "dark: not read", left out of the
# median, and said at most once a DARK_SAY_EVERY with how many it stood for.
_dh = SP.Health()
_dh.since = 0.0
_dsaid = [_dh.not_read_dark(t, 3.0) for t in (1.0, 2.0, 3.0)]
eq('a black read is said once, not per read', [s is not None for s in _dsaid],
   [True, False, False])
ok_('...naming the bright end and the floor (%r)' % _dsaid[0],
    '3/255' in _dsaid[0] and 'under the %d' % PL.DARK_SKIP_BELOW in _dsaid[0])
_dagain = _dh.not_read_dark(1.0 + SP.DARK_SAY_EVERY, 2.0)
ok_('...and again a DARK_SAY_EVERY later, with the reads it stood for (%r)' % _dagain,
    _dagain is not None and '(3 reads like it' in _dagain)
_dh.add(dict(_bo, ms={'total': 1.0}), _bo['parsed'], None, None)
_dh.add({'ms': {'total': 1800.0}}, {'complete': True, 'pay': 9.0})
_dc = _dh.counters(10.0)
eq('the window counts them as darkSkipped, and both reads as reads',
   (_dc['darkSkipped'], _dc['reads']), (4, 2))
eq('...and a skipped read is kept out of the median read time', _dc['medianMs'], 1800)
_dlines = []
_was = SP.log
SP.log = _dlines.append
try:
    _dh.report(SP.HEALTH_EVERY + 1, None, PL.Scanner(quad=None))
    _dh2 = SP.Health()
    _dh2.since = 0.0
    _dh2.not_read_dark(1.0, 1.0)
    _dt2 = _dh2.report(SP.HEALTH_EVERY + 1, None, PL.Scanner(quad=None))
finally:
    SP.log = _was
ok_('the health line says "4 dark: not read" (%r)' % _dlines[:1],
    _dlines and '4 dark: not read' in _dlines[0])
ok_('...and a window of nothing but skipped whole-screen reads is still said (%r)'
    % _dlines[1:], len(_dlines) == 2 and '1 dark: not read' in _dlines[1]
    and (_dt2 or {}).get('darkSkipped') == 1)
eq('read_why names it for the sample line', SP.read_why(_bo, _bo['parsed']),
   'too dark to read, so not read')

# --- the backstop's reads, on the health line and the tally -----------------
#
# IDLE_READ_S: the card box read on the clock when nothing has read it for
# that long and no card is up. How many went in a window, and how many found
# an offer no read had seen — the count that says whether the motion gate is
# missing cards on a rig. Nothing on the line in a window with none.
_bh = SP.Health()
_bh.since = 0.0
_bh.add({'ms': {'total': 900.0}}, {'complete': False, 'pay': None})
_bh.backstop, _bh.backstop_found = 3, 1
_bc = _bh.counters(10.0)
_blines = []
_was = SP.log
SP.log = _blines.append
try:
    _bh.report(SP.HEALTH_EVERY + 1, None, PL.Scanner(quad=None))
    _bq = SP.Health()
    _bq.since = 0.0
    _bq.add({'ms': {'total': 900.0}}, {'complete': False, 'pay': None})
    _bq.report(SP.HEALTH_EVERY + 1, None, PL.Scanner(quad=None))
finally:
    SP.log = _was
eq('[backstop] the tally carries the reads and the offers they found',
   (_bc['backstop'], _bc['backstopFound']), (3, 1))
ok_('[backstop] ...the health line says both (%r)' % _blines[:1],
    _blines and '3 backstop reads, 1 found an offer the motion gate had not sent a '
    'read for' in _blines[0])
ok_('[backstop] ...and a window with none says nothing of them (%r)' % _blines[1:],
    len(_blines) == 2 and 'backstop' not in _blines[1])
eq('[backstop] ...and the window starts again from none',
   (_bh.backstop, _bh.backstop_found), (0, 0))
ok_('[backstop] the lite edition reads on a longer clock, not none (%r s against %r s)'
    % (SP.IDLE_READ_LITE_S, SP.IDLE_READ_S),
    SP.IDLE_READ_S and SP.IDLE_READ_LITE_S and SP.IDLE_READ_LITE_S > SP.IDLE_READ_S)

# --- the richer 📷 Snap (EXPERIMENTAL): reads.json and frame.jpg -------------
#
# The owner, 31 Oct 2026: "Yes add all of them". The scanner's two: its last
# ten reads, each bounded, and its newest full-resolution frame, downscaled
# only past SNAP_FRAME_MAX_W and held under SNAP_FRAME_MAX_BYTES; written on a
# thread when asked, reader.json still last; a piece that cannot be written
# said in reader.json, the rest going on.
_rl = SP.ReadLog()
for _i in range(14):
    _rl.add(1790000000.0 + _i, 'card box',
            {'text': 'UberX $%d.00 ' % _i + 'x' * 3000, 'cropFrom': 'found',
             'ms': {'total': 1234.4},
             'parsed': {'pay': float(_i), 'minutes': 20, 'miles': 5.5,
                        'pickup': 'Store', 'dropoff': None}})
_rl.add(1790000100.0, 'press', {'text': '', 'skipped': 'dark'}, skipped_dark=True)
_rl.add(1790000101.0, 'map label', text='Customer: Elm St', parsed={}, ms=40)
_rs = _rl.snapshot()
eq('reads.json keeps the last ten reads', (len(_rs), _rs[0]['pay']), (10, 6.0))
eq('...each with its shape', sorted(_rs[0].keys()),
   sorted(['at', 'kind', 'screen', 'cropFrom', 'ms', 'skippedDark', 'text', 'textCut',
           'pay', 'minutes', 'miles', 'pickup', 'dropoff']))
eq('...its text cut to SNAP_READ_TEXT_MAX and said cut',
   (len(_rs[0]['text']), _rs[0]['textCut']), (SP.SNAP_READ_TEXT_MAX, True))
eq('...the kinds as the loop named them, a dark skip flagged',
   [(r['kind'], r['skippedDark']) for r in _rs[-2:]], [('press', True), ('map label', False)])
eq('...and the time in ms, the read time rounded', (_rs[0]['at'], _rs[0]['ms']),
   (1790000006000, 1234))

_big = np.random.RandomState(3).randint(0, 255, (1500, 3000, 3)).astype(np.uint8)
_fb, _fi = SP.snap_frame_jpeg(_big)
ok_('a frame wider than SNAP_FRAME_MAX_W is scaled down to it (%r)' % (_fi,),
    _fb is not None and _fi['width'] == SP.SNAP_FRAME_MAX_W and _fi['height'] == 1000
    and _fi['sourceWidth'] == 3000)
ok_('...and held under SNAP_FRAME_MAX_BYTES, noise and all (%r bytes)' % (_fi or {}).get('bytes'),
    _fb is not None and len(_fb) <= SP.SNAP_FRAME_MAX_BYTES)
_small = np.full((480, 640, 3), 120, np.uint8)
_sb, _si = SP.snap_frame_jpeg(_small)
eq('...one narrower is kept at its size, at quality 85',
   (_si['width'], _si['height'], _si['quality']), (640, 480, SP.SNAP_FRAME_QUALITY))
eq('...and no frame is said, not raised', SP.snap_frame_jpeg(None), (None, 'no frame held yet'))
eq('...nor a frame over the cap however it is encoded',
   SP.snap_frame_jpeg(_big, max_bytes=100)[0], None)

_rich = tempfile.mkdtemp()
try:
    _rec = {'v': 1}
    SP.answer_snap(_rich, None, _rec, reads=_rs,
                   frame={'frame': _small, 'at': time.time() - 2, 'source': 'sensor'})
    eq('a richer snap writes reads.json and frame.jpg beside reader.json',
       sorted(os.listdir(_rich)), ['frame.jpg', 'reader.json', 'reads.json'])
    _rj = json.load(open(os.path.join(_rich, 'reads.json')))
    eq('...reads.json the ring as kept', (_rj['keep'], len(_rj['reads'])), (10, 10))
    _said_rich = json.load(open(os.path.join(_rich, 'reader.json')))
    eq('...and reader.json says both',
       ((_said_rich.get('reads') or {}).get('n'), (_said_rich.get('frame') or {}).get('file'),
        (_said_rich.get('frame') or {}).get('source')), (10, 'frame.jpg', 'sensor'))
    ok_('...frame.jpg a JPEG of the frame',
        cv2.imread(os.path.join(_rich, 'frame.jpg')).shape == (480, 640, 3))
    ok_('...the whole richer answer well under 1.5 MB (%d bytes)'
        % sum(os.path.getsize(os.path.join(_rich, f)) for f in os.listdir(_rich)),
        sum(os.path.getsize(os.path.join(_rich, f)) for f in os.listdir(_rich)) < 1500000)

    # On a thread: answered at once, reader.json last.
    _rich2 = os.path.join(_rich, 'threaded')
    os.makedirs(_rich2)
    eq('threaded, the answer is given at once',
       SP.answer_snap(_rich2, None, {'v': 1}, reads=[], threaded=True,
                      frame={'frame': _big, 'at': time.time(), 'source': 'sensor'}), True)
    for _ in range(100):
        if os.path.exists(os.path.join(_rich2, 'reader.json')):
            break
        time.sleep(0.05)
    eq('...and the thread writes frame.jpg, then reader.json',
       sorted(os.listdir(_rich2)), ['frame.jpg', 'reader.json', 'reads.json'])

    # No frame held yet: said, and the snap goes on.
    _rich3 = os.path.join(_rich, 'noframe')
    os.makedirs(_rich3)
    SP.answer_snap(_rich3, None, {'v': 1}, reads=[],
                   frame={'frame': None, 'at': None, 'source': None})
    eq('with no frame held yet, reader.json says so and the rest is written',
       (sorted(os.listdir(_rich3)),
        json.load(open(os.path.join(_rich3, 'reader.json'))).get('frame')),
       (['reader.json', 'reads.json'], 'no frame held yet'))

    # An encoding past its cap is dropped and said.
    _ticks = iter([0.0, SP.SNAP_FRAME_CAP_S + 1.0])
    _rich4 = os.path.join(_rich, 'slow')
    os.makedirs(_rich4)
    SP.answer_snap(_rich4, None, {'v': 1}, frame={'frame': _small, 'at': None},
                   clock=lambda: next(_ticks))
    ok_('a frame that took past SNAP_FRAME_CAP_S to encode is dropped and said (%r)'
        % json.load(open(os.path.join(_rich4, 'reader.json'))).get('frame'),
        'frame.jpg' not in os.listdir(_rich4)
        and 'dropped' in json.load(open(os.path.join(_rich4, 'reader.json'))).get('frame', ''))

    # A piece that cannot be written: said in reader.json and logged once,
    # and reader.json still goes.
    _rich5 = os.path.join(_rich, 'blocked')
    os.makedirs(_rich5)
    os.makedirs(os.path.join(_rich5, 'reads.json.part'))
    os.makedirs(os.path.join(_rich5, 'frame.jpg.part'))
    _blog = []
    _was = SP.log
    SP.log = _blog.append
    try:
        SP.answer_snap(_rich5, None, {'v': 1}, reads=[], frame={'frame': _small, 'at': None})
        SP.answer_snap(_rich5, None, {'v': 1}, reads=[], frame={'frame': _small, 'at': None})
    finally:
        SP.log = _was
    _b5 = json.load(open(os.path.join(_rich5, 'reader.json')))
    ok_('reads.json and frame.jpg that cannot be written are said in reader.json (%r, %r)'
        % (_b5.get('reads'), _b5.get('frame')),
        str(_b5.get('reads')).startswith('could not write reads.json')
        and str(_b5.get('frame')).startswith('could not write frame.jpg'))
    eq('...each logged once however many snaps hit it',
       (sum('could not write reads.json' in l for l in _blog),
        sum('could not write frame.jpg' in l for l in _blog)), (1, 1))
finally:
    shutil.rmtree(_rich, ignore_errors=True)

# --- the drive tally's rows (DriveRows, drive_row) ------------------------------
#
# The loop's side of gps.DriveTally: the held note every DRIVE_HELD_EVERY, a
# `drive` row on each of the wall clock's five-minute marks, and nothing that
# says where. Driven on clocks this file turns, with a real gps.Phone fed
# invented fixes due north of an invented point and a journal stand-in.
import math                                                   # noqa: E402
import gps as GPS                                             # noqa: E402
import journal as JRN                                         # noqa: E402
import sync as SY                                             # noqa: E402


class _DClock(object):
    def __init__(self):
        self.now = 5000.0

    def __call__(self):
        return self.now


class _DJournal(object):
    def __init__(self, fail=None):
        self.rows, self.fail = [], fail

    def append(self, row):
        if self.fail == 'raise':
            raise OSError('Read-only file system')
        if self.fail == 'false':
            return False
        self.rows.append(row)
        return True


def _dfix(metres, speed):
    lat = 33.9526 + math.degrees(metres / 6378137.0)
    return GPS.parse_line(json.dumps({'class': 'TPV', 'mode': 3, 'eph': 8.0, 'speed': speed,
                                      'lat': round(lat, 9), 'lon': -44.5499}))


_dc = _DClock()
_d0 = _dc.now
# Two and a half minutes past a five-minute mark on the wall clock.
_wall0 = 300.0 * 5900000 + 150.0
_held_now = [False]
_dj = _DJournal()
_dphone = GPS.Phone('127.0.0.1:9', stale_after=20.0, clock=_dc)
_drows = SP.DriveRows(_dphone, _dj, held=lambda: _held_now[0],
                      wall=lambda: _wall0 + (_dc.now - _d0), mono=_dc)
_dwritten = []
for _t in range(0, 461):
    _dc.now = _d0 + _t
    _held_now[0] = _t >= 300
    # Parked for the first minute (the receiver wandering 10 m either way),
    # then driving north at 15 m/s.
    _dphone.take(_dfix(10.0 * (_t % 2) if _t < 60 else 15.0 * (_t - 60), 0.2 if _t < 60 else 15.0))
    _r = _drows.tick()
    if _r is not None:
        _dwritten.append((_t, _r))
eq('[drive rows] one row at each five-minute mark the wall clock passed (150 s in, then 450)',
   [t for t, _ in _dwritten], [150, 450])
_dr1 = _dwritten[0][1] if _dwritten else {}
eq('[drive rows] the row says what it is and how the sync keys it, and NOTHING else: no position',
   (_dr1.get('kind'), _dr1.get('id') == 'drive-%s' % _dr1.get('at'), _dr1.get('seq'), _dr1.get('v'),
    sorted(_dr1)),
   ('drive', True, 1, JRN.SCHEMA,
    sorted(['v', 'kind', 'at', 'id', 'seq', 'from', 'miles', 'milesHeld', 'moving', 'stopped',
            'stoppedHeld', 'held', 'noFix'])))
eq('[drive rows] ...its window is the 150 s from the start to the mark, and its seconds make it',
   (_dr1['at'] - _dr1['from'], _dr1['moving'] + _dr1['stopped'] + _dr1['noFix']), (150000, 150))
ok_('[drive rows] ...the parked minute\'s 10 m wander is no miles: the 90 steps of 15 m after it, to the '
    'fix at the mark (%r)' % _dr1['miles'], abs(_dr1['miles'] * 1609.344 - 90 * 15.0) < 1.0)
eq('[drive rows] ...nothing held before the Took', (_dr1['milesHeld'], _dr1['held']), (0.0, 0))
_dr2 = _dwritten[1][1]
eq('[drive rows] the next window is the whole five minutes, the order told from 300 s on (seen at the '
   'tick at 300) and held to the mark: 150 s',
   (_dr2['at'] - _dr2['from'], _dr2['held']), (300000, 150))
ok_('[drive rows] ...and the miles after the Took are the held miles (%r of %r)'
    % (_dr2['milesHeld'], _dr2['miles']),
    abs(_dr2['milesHeld'] * 1609.344 - 150 * 15.0) < 1.0
    and abs(_dr2['miles'] * 1609.344 - 300 * 15.0) < 1.0)
_dt = json.dumps(_dr2)
ok_('[drive rows] no coordinate in the row (%d bytes)' % len(_dt),
    '33.95' not in _dt and '44.54' not in _dt and 'lat' not in _dt and 'lon' not in _dt
    and len(_dt) < 300)
# A stop a person made writes the window so far, short.
_dc.now = _d0 + 470
_dlast = _drows.tick(force=True)
eq('[drive rows] a clean stop writes the minutes since the last mark (20 s)',
   _dlast and (_dlast['at'] - _dlast['from']), 20000)

# The mark is asked on every pass, not only when the note is: here the mark
# falls 143 s in, between two of the note's 15 s reads (135 and 150), and the
# window still closes at 143 rather than seven seconds into the next one —
# seconds that, at :00, went to the hour before (review, Dec 2026).
_dc4 = _DClock()
_dj4 = _DJournal()
_dph4 = GPS.Phone('127.0.0.1:9', stale_after=20.0, clock=_dc4)
_drows4 = SP.DriveRows(_dph4, _dj4, held=lambda: False,
                       wall=lambda: 300.0 * 5900000 + 157.0 + (_dc4.now - 5000.0), mono=_dc4)
_dat4 = []
for _t in range(0, 200):
    _dc4.now = 5000.0 + _t
    _dph4.take(_dfix(15.0 * _t, 15.0))
    if _drows4.tick() is not None:
        _dat4.append(_t)
eq('[drive rows] a mark between two reads of the note closes the window on the pass after it (143 s), '
   'not at the next read', (_dat4, _dj4.rows and _dj4.rows[0]['at'] - _dj4.rows[0]['from']),
   ([143], 143000))

# A window in which no fix arrived is not written.
_dc2 = _DClock()
_dj2 = _DJournal()
_drows2 = SP.DriveRows(GPS.Phone('127.0.0.1:9', clock=_dc2), _dj2, held=lambda: False,
                       wall=lambda: _wall0 + (_dc2.now - 5000.0), mono=_dc2)
for _t in range(0, 700, 5):
    _dc2.now = 5000.0 + _t
    _drows2.tick()
eq('[drive rows] the receiver silent all along: no rows, as a quiet `seen` window writes none',
   _dj2.rows, [])

# A stand-in for the phone with no tally to keep (the loop suites' own) is no
# tally and no rows, never a crash at the start of a shift.
_dstand = _DJournal()
eq('[drive rows] a reader with no tally to keep writes nothing, even on a clean stop',
   (SP.DriveRows(object(), _dstand).tick(force=True), _dstand.rows), (None, []))

# Fails safe: a journal that raises, or says it did not take the row, costs
# the row and one line in the log, never the loop. And a held note that
# cannot be read is no order (order_held's own rule), not a crash.
for _fail in ('raise', 'false'):
    _dc3 = _DClock()
    _dj3 = _DJournal(fail=_fail)
    _dph3 = GPS.Phone('127.0.0.1:9', clock=_dc3)
    _dlog = []
    _was_log = SP.log
    SP.log = _dlog.append
    try:
        _drows3 = SP.DriveRows(_dph3, _dj3, held=lambda: 1 / 0,
                               wall=lambda: _wall0 + (_dc3.now - 5000.0), mono=_dc3)
        _dgot = []
        for _t in range(0, 800):
            _dc3.now = 5000.0 + _t
            _dph3.take(_dfix(15.0 * _t, 15.0))
            _dgot.append(_drows3.tick())
    finally:
        SP.log = _was_log
    eq('[drive rows] a journal that %s: no row, no exception, one line said over three windows (%r)'
       % ({'raise': 'raises', 'false': 'refuses'}[_fail], _dlog[:1]),
       (_dj3.rows, [g for g in _dgot if g is not None], len(_dlog),
        all('drive tally' in l and 'skipped' in l for l in _dlog)), ([], [], 1, True))

# Readers of offers pass over a `drive` row as over `seen`: the scanner's own
# resume (the last OFFER, not the last row) and the sync's count of offers
# (kindless pairs only), on a journal ending in two.
_dd = tempfile.mkdtemp()
try:
    _djf = os.path.join(_dd, 'journal.jsonl')
    _now = JRN.now_ms()
    with open(_djf, 'w') as fh:
        fh.write(json.dumps({'v': 1, 'id': 'o-1', 'seq': 1, 'at': _now - 5000, 'pay': 9.5,
                             'minutes': 20, 'miles': 4.1}) + '\n')
        fh.write(json.dumps(dict(_dr1, at=_now - 2000)) + '\n')
        fh.write(json.dumps(dict(_dr2, at=_now - 1000)) + '\n')
    _dlog2 = JRN.OfferLog(JRN.Journal(_djf))
    eq('[drive rows] the scanner\'s resume adopts the last offer, not the drive row after it',
       ((_dlog2.resume() or {}).get('id'), _dlog2.id), ('o-1', 'o-1'))
    eq('[drive rows] ...and the sync counts one offer on the card, the drive rows not among them',
       sorted(SY.offers_held(_djf)[0]), [('o-1', 1)])
finally:
    shutil.rmtree(_dd, ignore_errors=True)

# --- CHECK THE PAY over every read of a card the journal holds two payouts for --
# With the scan loop telling the journal when the card left (sees_gaps), an
# unlabelled second payout on the same journey with no gap between is filed
# under the card on record, not as an offer of its own. The panel's doubt has
# to follow it: over the read that differs (on_record 'disputed') as before,
# and over a read of the payout on record too, once the one id holds both
# (OfferLog.pay_in_doubt). Invented card, reads 4 s apart.
import journal as _JRD                                        # noqa: E402
_pd_dir = tempfile.mkdtemp()
_pd = _JRD.OfferLog(_JRD.Journal(os.path.join(_pd_dir, 'pd.jsonl')), sees_gaps=True)
_PD = '${pay}\n\u00a9 20 min (1.5 mi) total\nMaple Grill (12 Fable Ct)\nOak Ln, Harrowen'
_pd_read = lambda pay: dict(_OP.parse(_PD.format(pay=pay)), episode=1)
# Stamped just before now: pay_disagrees asks at the clock's own time.
_pd_at = time.time()
_pd.consider(_pd_read('12.99'), {}, now=_pd_at - 4)
ok_('[pay doubt] the misread payout of the card on record says CHECK THE PAY',
    SP.pay_disagrees(_pd, _pd_read('12.49')))
no_('[pay doubt] ...the payout on record, nothing else read yet, does not',
    SP.pay_disagrees(_pd, _pd_read('12.99')))
_pd.consider(_pd_read('12.49'), {}, now=_pd_at - 2)
eq('[pay doubt] ...the misread is filed under the card, no row of its own',
   len(set(r['id'] for r in _pd.journal.rows())), 1)
ok_('[pay doubt] ...and the payout on record read again now says CHECK THE PAY too: two '
    'payouts were read for this one offer', SP.pay_disagrees(_pd, _pd_read('12.99')))
_pd.card_left()
no_('[pay doubt] after a read with no card, the other payout is another offer, not a doubt',
    SP.pay_disagrees(_pd, _pd_read('12.49')))
# Two answers pay_disagrees changed when it began asking on_record instead of
# restating the rule (step 1 of the Dec 2026 review), each pinned here so the
# change is a decision on record and not drift. After the gap the $12.49 is an
# offer of its own; the $12.99 read again straight after, with no gap since,
# is the first card back (on_record: 'new', _recent_match), so no doubt over
# it — before, the same journey at another payout was enough to say CHECK THE
# PAY over a card coming back.
_pd.consider(_pd_read('12.49'), {}, now=_pd_at - 1)
eq('[pay doubt] the premise: after the gap $12.49 is filed under an id of its own',
   len(set(r['id'] for r in _pd.journal.rows())), 2)
no_('[pay doubt] the first card read again whole, straight after the second, is that card '
    'back, not a doubt about the second', SP.pay_disagrees(_pd, _pd_read('12.99')))
# ...and a payout that cannot be true for the journey ($1249 over 20 minutes,
# the point lost) is evidence of nothing to on_record, so 'same': no CHECK THE
# PAY from this, the rate's own doubt (OP.doubt) being what the panel shows.
ok_('[pay doubt] the premise: $1249 over 20 minutes cannot be true',
    _OP.doubt(1249.0, 20.0, 1.5) is not None)
no_('[pay doubt] an impossible payout of the card on record is not a second payout to '
    'check', SP.pay_disagrees(_pd, _pd_read('1249')))
shutil.rmtree(_pd_dir, ignore_errors=True)

# --- The camera's frames: no raw stream, and fifteen a second while calm ---
# (the owner's profile of 19 Dec 2026; start_camera and IdleRate, and why).
class _CfgCam(object):
    def __init__(self, picks=None, refuse_sensor=False, configured=(33333, 33333),
                 limits=(100, 1000000, 33333), refuse_controls=False):
        self.picks, self.refuse_sensor = picks, refuse_sensor
        self.asked, self.configured, self.sent = [], None, []
        self._controls = {'FrameDurationLimits': configured} if configured else {}
        self.camera_controls = {'FrameDurationLimits': limits} if limits else {}
        self.refuse_controls = refuse_controls

    def create_video_configuration(self, **kw):
        if self.refuse_sensor and 'sensor' in kw:
            raise TypeError("unexpected keyword argument 'sensor'")
        self.asked.append(kw)
        return kw

    def configure(self, cfg):
        self.configured = cfg

    def camera_configuration(self):
        out = {'controls': dict(self._controls)}
        if self.configured and self.configured.get('sensor') is not None:
            out['sensor'] = {'output_size': self.picks or self.configured['sensor']['output_size']}
        return out

    def start(self):
        pass

    def set_controls(self, c):
        if self.refuse_controls:
            raise RuntimeError('no')
        self.sent.append(dict(c))


def _started(cam):
    fake = types.ModuleType('camera')
    fake.open_camera = lambda: (cam, {'supported': False, 'reason': 'test'})
    said, was_cam, was_sleep, was_log = [], sys.modules.get('camera'), time.sleep, SP.log
    sys.modules['camera'] = fake
    time.sleep = lambda s: None
    SP.log = said.append
    try:
        SP.start_camera({'capture': {'width': 2328, 'height': 1748}}, 16667, 1.5, None)
    finally:
        time.sleep, SP.log = was_sleep, was_log
        if was_cam is None:
            sys.modules.pop('camera', None)
        else:
            sys.modules['camera'] = was_cam
    return said


_cc = _CfgCam()
_said = _started(_cc)
eq('[camera] no raw stream: the mode pinned by the sensor\'s size, configured once',
   (len(_cc.asked), _cc.configured.get('raw', 'absent'), _cc.configured.get('sensor')),
   (1, None, {'output_size': (2328, 1748)}))
ok_('...and nothing said about it', not [m for m in _said if 'raw' in m])
_cc = _CfgCam(refuse_sensor=True)
_said = _started(_cc)
eq('[camera] a picamera2 without `sensor` is configured with the raw stream as before',
   _cc.configured.get('raw'), {'size': (2328, 1748)})
ok_('...and says so once (%r)' % _said, len([m for m in _said if 'raw stream as before' in m]) == 1)
_cc = _CfgCam(picks=(1164, 874))
_said = _started(_cc)
eq('[camera] a mode of another size is not kept: the raw stream as before',
   (_cc.configured.get('raw'), len(_cc.asked)), ({'size': (2328, 1748)}, 2))

_ic = _CfgCam()
_ir = SP.IdleRate(_ic, 16667, fps=15, after=10)
ok_('[idle rate] on for a camera that says its frame limits', _ir.on)
_ir.see(True, 100.0)
_ir.see(True, 109.9)
eq('...nothing asked in the first ten seconds of calm', _ic.sent, [])
eq('...fifteen a second after them', (_ir.see(True, 110.0), _ic.sent[-1:]),
   (True, [{'FrameDurationLimits': (66666, 66666)}]))
_ir.see(True, 111.0)
eq('...asked once, not every frame', len(_ic.sent), 1)
eq('...and back to what the configuration set the moment calm ends',
   (_ir.see(False, 112.0), _ic.sent[-1:]), (False, [{'FrameDurationLimits': (33333, 33333)}]))
_ir.see(True, 113.0)
eq('...and calm counted again from nought', len(_ic.sent), 2)
ok_('[idle rate] off where the exposure would not fit the longer frame',
    not SP.IdleRate(_CfgCam(), 64000, fps=15).on)
ok_('[idle rate] off on a camera that does not say its limits (the suites\' fake)',
    not SP.IdleRate(_CfgCam(limits=None), 16667, fps=15).on)
ok_('[idle rate] off where the sensor cannot go that slow',
    not SP.IdleRate(_CfgCam(limits=(100, 50000, 33333)), 16667, fps=15).on)
_said = []
_ir = SP.IdleRate(_CfgCam(refuse_controls=True), 16667, say=_said.append, fps=15, after=0)
eq('[idle rate] a camera that refuses: thirty a second from there, said once',
   (_ir.see(True, 1.0), _ir.on, _ir.see(True, 2.0), len(_said)), (False, False, False, 1))
# ...and a refusal on the way BACK is not "thirty from here": the sensor is
# still at fifteen, so it stays slow and asks again each frame (the code
# review of 20 Dec 2026).
class _RefuseBack(_CfgCam):
    def __init__(self, *a, **k):
        _CfgCam.__init__(self, *a, **k)
        self.refuse_back = 0

    def set_controls(self, controls):
        if self.refuse_back and controls.get('FrameDurationLimits') == (33333, 33333):
            self.refuse_back -= 1
            raise RuntimeError('invented: busy')
        return _CfgCam.set_controls(self, controls)


_said = []
_rb = _RefuseBack()
_ir = SP.IdleRate(_rb, 16667, say=_said.append, fps=15, after=0)
_ir.see(True, 1.0)
_rb.refuse_back = 2
eq('[idle rate] a refused restore stays slow and still on (%r)' % _said,
   (_ir.see(False, 1.1), _ir.on, _ir.slow), (True, True, True))
eq('...asks again the next frame, and is back on the one after',
   (_ir.see(False, 1.2), _ir.see(False, 1.3), _rb.sent[-1:]),
   (True, False, [{'FrameDurationLimits': (33333, 33333)}]))
eq('...said when refused and when back, not once a frame',
   [m.split(' (')[0].split(' after')[0] for m in _said],
   ['camera: frame rate could not be put back to thirty', 'camera: frame rate back to thirty'])
_n = len(_rb.sent)
_ir.see(False, 1.3 + SP.IDLE_CONFIRM_S + 0.01)
_ir.see(False, 1.3 + SP.IDLE_CONFIRM_S + 0.5)
eq('...and the change sent once more IDLE_CONFIRM_S on, in case picamera2 lost it',
   _rb.sent[_n:], [{'FrameDurationLimits': (33333, 33333)}])
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scan_pi.py')).read()
ok_('[idle rate] the loop counts calm as no card, nobody watching and no burst or Dropoff window',
    'idle_rate.see(not card_on_screen and not seen_by and now >= resample_until' in _src)

# --- a setting rate() refuses is reported as what it prices with -------------
# A costPerMile of -0.30 in config.json was ADDED to the pay. rate_settings now
# refuses it, so the figure GET /api/settings shows must be the 0 the scanner
# prices with — not the -0.30 in the file — and the log must say which setting
# was refused, once, by name.
import contextlib, io
_rs_said, _rs_log = [], SP.log
SP.log = lambda m: _rs_said.append(m)
_rs_out = io.StringIO()
with contextlib.redirect_stdout(_rs_out):
    SP.emit_settings({'costPerMile': -0.30, 'pad': 2})
    SP.emit_settings({'costPerMile': 0.30})
SP.log = _rs_log
_rs_lines = [json.loads(l) for l in _rs_out.getvalue().splitlines() if l.strip()]
eq('a refused cost per mile is reported as the 0 it prices with',
   _rs_lines[0]['settings']['costPerMile'], 0)
eq('...and a good one as itself', _rs_lines[1]['settings']['costPerMile'], 0.30)
eq('the log names the refused setting once',
   [m for m in _rs_said if 'refused' in m and 'costPerMile' in m].__len__(), 1)
eq('...and not the pad, which was fine', any('pad' in m.split(':')[1].split('(')[0]
                                             for m in _rs_said), False)

print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
      else '\nAll %d main-loop checks passed' % ok)
sys.exit(1 if bad else 0)
