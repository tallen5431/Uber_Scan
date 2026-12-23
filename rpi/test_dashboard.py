"""What the driving screen shows while a card is being read, and after.

    python3 rpi/test_dashboard.py

The other browser suite measures whether the pages fit. This one drives
live.html with the messages the scanner actually sends and checks what a driver
would see, because both faults it was written for were invisible to a page
loaded with nothing on it.

The first: for the second and a half a read takes, the panel said WAITING FOR
AN OFFER over a row of dashes — which is what it says when the phone is blank.
The card was there and the rig had already started on it.

The second: the raw $/hr is on this page in exactly one place, the working
block, and a landscape rule deleted that block whenever a notice was showing.
One of the notices is "distance unreadable", which is a stored property of the
merged reading and never clears — so on 52 of one real shift's 121 offers the
raw figure was not slow, it never appeared. Those are the same offers where no
mileage was deducted, so the block had no other line in it: a hidden empty box,
bought at the price of the one number it existed to show.

Neither is about how the page looks. Both are about whether a number that was
sent to the page reaches the glass.

EventSource is stubbed before the page's own script runs, so the real message
handler, the real render() and the real stylesheet are all exercised — only the
socket is fake. The server is the real server.js.
"""

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The NucBox health probe (server.js nbxProbe) off in every server this
# suite starts, so no fake counts a probe among its questions; the
# checks of the probe itself turn it back on.
os.environ['NUCBOX_PROBE_MS'] = '0'

# The rig's own panel, and the small hat, which has rules of its own.
PANELS = [('800x480', 800, 480), ('1280x800', 1280, 800), ('480x320', 480, 320)]

# ...and the screens ▣ Set box is drawn on, for that one question: the rig's
# 7" panel and its 1024x600 one, the owner's phone upright at two common
# sizes, and the same phone on its side — the live page is opened on the
# phone as well as on the panel (the owner, 7 Nov: "when I try to set the
# area to read on my phone I cant confirm the box").
DRAW_SIZES = [('1024x600', 1024, 600), ('800x480', 800, 480), ('390x844', 390, 844),
              ('360x780', 360, 780), ('844x390', 844, 390)]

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


def no_(name, cond):
    eq(name, bool(cond), False)


def skip(why):
    print('%s — skipping the dashboard checks' % why)
    sys.exit(0)


# The characters DejaVu Sans can paint, the font the rig's Chromium falls back
# to (Raspberry Pi OS ships it and no colour emoji). Read off the font with
# fc-query where this machine has it; where it has not, everything past the
# Basic Multilingual Plane — the emoji, the glyph that went missing — is taken
# as lacking, which is the one question the checks below ask.
DEJAVU = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'


def _dejavu_ranges():
    try:
        got = subprocess.run(['fc-query', '--format=%{charset}', DEJAVU],
                             capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    ranges = []
    for tok in got.split():
        a, _, b = tok.partition('-')
        try:
            ranges.append((int(a, 16), int(b or a, 16)))
        except ValueError:
            return None
    return ranges or None


_DEJAVU_RANGES = _dejavu_ranges()


def _dejavu_lacks(text):
    """The characters of `text` DejaVu Sans has no glyph for (spaces aside)."""
    out = []
    for c in text:
        n = ord(c)
        if c.isspace():
            continue
        if _DEJAVU_RANGES is None:
            if n > 0xFFFF:
                out.append(c)
        elif not any(a <= n <= b for a, b in _DEJAVU_RANGES):
            out.append(c)
    return out


def hung(stage):
    """A driver that stopped is a FAILED suite, not a skipped one.

    These two used to be the same exit. `skip` is for a machine that cannot run
    the checks at all — no chromium — and exiting 0 there is right: nothing was
    learned and nothing was broken. A driver that hung is the opposite. It got
    as far as some particular control and waited for it until the watchdog gave
    up, which is a fact ABOUT THE PAGE, and it reported it by exiting 0.

    That is not hypothetical. Making ▣ Set box stand down on the fullest bar
    put a `page.click('#setBox')` in front of a control that was deliberately
    no longer there; Playwright waited out the whole five minutes; this printed
    one line and exited 0; and tools/test.sh said all 37 suites passed with 468
    of these checks never run. The regression was real, it was mine, and the
    only reason it was caught is that the line happened to be read.
    """
    print('FAIL  the driver hung in "%s" — none of the dashboard checks ran'
          % stage)
    print('\n%d passed, %d FAILED' % (ok, bad + 1))
    sys.exit(1)


def crashed(stderr):
    """A driver that RAN and produced nothing is a FAILED suite.

    This used to be a skip, which exits 0, so `tools/test.sh` counted the suite
    as passed with none of its checks run. It is the same conflation `hung()`
    was written for and it was only half fixed: a driver that stops answering
    is caught, a driver that THROWS still slipped through as "the browser
    produced nothing".

    A machine that cannot run these at all — no chromium — is the one case
    where exiting 0 is right, and every driver here now says so explicitly by
    printing {skip: 'no chromium'} and returning. That is a signal; this is the
    absence of one. Reading the difference out of stderr was considered and
    rejected: it makes the suite guess from a message it does not control.
    """
    tail = (stderr or '').strip()[-400:]
    print('FAIL  the driver produced nothing — none of the %s checks ran'
          % 'dashboard')
    if tail:
        print('      ' + tail.replace('\n', '\n      '))
    print('\n%d passed, %d FAILED' % (ok, bad + 1))
    sys.exit(1)


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


# A card off the owner's own shift. `milesUncertain` is the common case — 52 of
# 121 — and the one where the raw rate is the only rate there is: no distance
# trusted means no mileage cost, which means net and raw are the same number and
# the working block has a single line in it.
UNCERTAIN = {
    'ready': True, 'locked': True, 'state': 'warn', 'doubt': None,
    'perHour': 21.82, 'grossPerHour': 21.82, 'billedMinutes': 22.0,
    'perMile': None, 'pay': 8.0, 'minutes': 22.0, 'cardMinutes': 22.0,
    'miles': 6.9, 'items': None, 'cost': 0, 'costPerMile': 0.3,
    'milesCorrected': False, 'milesUncertain': True, 'whole': False,
    # No mileage came off, and a cost per mile is set — so this rate is a
    # ceiling on the offer rather than the offer. 108 of 202 offers on one real
    # shift were rated this way.
    'uncosted': True,
    'legs': 3, 'mergedFrom': 5, 'ms': 1517, 'text': '', 'places': [],
    'fromDeadline': False, 'deliverBy': None, 'track': None,
}
# ...and one where the distance was trusted, so there are two lines and a cost.
DEDUCTED = dict(UNCERTAIN, state='no', perHour=14.71, grossPerHour=20.97,
                cost=2.4, perMile=0.7, milesUncertain=False, whole=True,
                uncosted=False,
                places=['Vosk Pkwy NW, Ivyhame', 'Belvan Rd, Harrowen'])
# A delivery card states a deadline and no duration, so `minutes` is null and
# the rate was worked out over `cardMinutes`. The raw row divided by `minutes`
# and printed "$12.00 in -- min = $21.2/hr raw" — a sum with nothing under the
# line, on the whole DoorDash half of a shift.
DEADLINE = dict(UNCERTAIN, state='warn', pay=12.0, minutes=None, cardMinutes=34.0,
                billedMinutes=34.0, perHour=21.18, grossPerHour=21.18,
                fromDeadline=True, deliverBy=1140, miles=None, whole=True,
                milesUncertain=False, cost=0)

# A payout whose decimal point did not survive the read. $136 is inside the
# sane range for a payout and ten minutes is inside the sane range for a trip;
# it is the pair that cannot be true, and nothing tested the pair until five
# readings of one shift reached the panel as ACCEPT between $103 and $816/hr.
IMPOSSIBLE = dict(UNCERTAIN, state='doubt', doubt='rate', pay=136.0,
                  minutes=10.0, cardMinutes=10.0, billedMinutes=10.0, miles=3.1,
                  perHour=816.0, grossPerHour=816.0, whole=True)

# A card whose trip leg lost its minutes. Every figure in it is one the card
# really printed — $18.40 and five minutes are each ordinary — so the pair
# clears every check on the figures, and the rate came out over the drive to
# the rider instead of the job: $220.80/hr, green, against a true $12.40. What
# the card also printed is the 7.8 miles beside the minutes that did not read.
UNTIMED = dict(UNCERTAIN, state='doubt', doubt='leg', pay=18.40,
               minutes=5.0, cardMinutes=5.0, billedMinutes=5.0, miles=2.1,
               perHour=220.8, grossPerHour=220.8, whole=False,
               untimedMiles=7.8)

# A card that costs more to drive than it pays. $2.50 over 12.4 miles at the
# IRS rate the README recommends is -$13.24/hr — an ordinary delivery card, not
# a misread, and the shape this page has a rule about: "-$10.60", not "$-10.6",
# because a minus wedged between the dollar and the digits is a dash at a
# glance. The headline honoured it and the working line under it did not, so the
# same loss appeared twice on one screen and one of them read as a gain.
LOSS = dict(UNCERTAIN, state='no', pay=2.50, minutes=28.0, cardMinutes=28.0,
            billedMinutes=28.0, miles=12.4, cost=8.68, perHour=-13.24,
            grossPerHour=5.36, perMile=-1.07, milesUncertain=False,
            uncosted=False, whole=True)

# A card whose pay and distance divide to a round number, and whose `perMile`
# says something else. The submetric row is the raw row — its job is to match
# the phone — so $14.00 over 7.0 mi has to read $2.00, and `perMile` is set to
# the net figure it must NOT be showing. Any panel that prints the reading's
# own `perMile` here reads $1.70 and fails; only pay ÷ miles reads $2.00.
DIVIDES = dict(UNCERTAIN, state='go', pay=14.0, minutes=30.0, cardMinutes=30.0,
               billedMinutes=30.0, miles=7.0, perHour=23.8, grossPerHour=28.0,
               cost=2.10, perMile=1.70, milesUncertain=False, uncosted=False,
               whole=True)

# A reading with no verdict in it, exactly as the rig sent one at 15:45 on 8 Oct:
# an Uber Est. delivery card square in front of the camera, its $14.48 cut in
# half by the card box. Copied from that 📷 Snap's status.json (`last`), less
# the `at` the server stamps on. The parser of that day got the distance and
# nothing else it could use, and the panel said "scanner running, no offer on
# screen" over the card.
CUT_PAY = {
    'track': None, 'ready': False, 'locked': False, 'state': 'empty',
    'doubt': None, 'untimedMiles': None, 'uncosted': False, 'perHour': None,
    'grossPerHour': None, 'billedMinutes': None, 'perMile': None, 'pay': None,
    'minutes': None, 'cardMinutes': None, 'fromDeadline': False,
    'deliverBy': None, 'places': [], 'dropoff': None, 'pickup': None,
    'endRefused': False, 'target': None, 'band': None, 'miles': 8.6,
    'items': None, 'milesCorrected': False, 'milesUncertain': False,
    'cost': None, 'costPerMile': None, 'ms': 1651,
    'text': "gg Pit. Includes expected tip a © Est. delivery 4:15 PM- 8.6 mi | "
            "Dave's Hot Chicken (1985 Vosk Parkway NW, STE 100) Foothill Tri & "
            "Farrowdene Dr, Harrowen @ Matching may take longer o",
    'legs': 0, 'mergedFrom': 0, 'grew': False, 'whole': False,
}
# ...the same text as the parser reads it now, with the deadline and both ends.
CUT_PAY_NOW = dict(CUT_PAY, deliverBy=975,
                   places=["Dave's Hot Chicken (1985 Vosk Parkway NW, STE 100)",
                           'Foothill Tri & Farrowdene Dr, Harrowen'],
                   pickup="Dave's Hot Chicken (1985 Vosk Parkway NW, STE 100)",
                   dropoff='Foothill Tri & Farrowdene Dr, Harrowen')
# A card whose time did not read: the $4.21 Jimmy John's card of 15:05 that day,
# with its "23 min (5.2 mi) total" line gone, as the parser reads that text.
NO_TIME = dict(CUT_PAY, pay=4.21, miles=None, ms=1567,
               text="Exclusive x $4.21 Guaranteed (incl. tip) Jimmy John's "
                    "(1337 Barley Ferry Rd Se) Gloamwood Pkwy SE, Solvane")
# The app's zone prompt, which is no card at all: its average wait reads as
# minutes and its bonus is refused as a payout (PAY_IS_PER_ORDER). It reads the
# way a card missing its pay reads, which is why the line may not claim a card.
ZONE = dict(CUT_PAY, miles=None, minutes=1.0,
            text="GA: Harrowen North Switch to this zone with peak pay! "
                 "+$1.00/order until 8:20 PM Avg. offer wait 1min Don't switch")
# ...and one for each of the other two things a reading can carry with no pay,
# each alone, so that every one of the four is what the line is said off: the
# Est. delivery card's text with its distance lost as well, and the corpus's
# DoorDash card ("$S 8.75 Guaranteed (incl. tips) 18.0 mi - 39 min @ Pickup
# Buffalo Luke's") with its payout and its journey lost — both as the parser
# reads those texts. Neither shape is in the week's stored frames; both are a
# line or two of glare away from ones that are.
DEADLINE_ONLY = dict(CUT_PAY, miles=None, deliverBy=975,
                     text='gg Pit. Includes expected tip a © Est. delivery 4:15 PM '
                          '@ Matching may take longer')
PICKUP_ONLY = dict(CUT_PAY, miles=None, places=["Buffalo Luke's"],
                   pickup="Buffalo Luke's",
                   text="Guaranteed (incl. tips) @ Pickup Buffalo Luke's")
# ...and a reading that got nothing at all.
BLANK = dict(CUT_PAY, miles=None, text='')
# A read the box cut at the payout, as emit() writes one: pipeline.read found
# a payout flush against the top of the box (money_is_clipped), handed back
# parse('') for it, and the loop says why on `clipped`. Field for field the
# reading above but for that flag and the one merged frame, which is the
# point: without the flag the page cannot tell a card the rig dropped for
# being cut from a screen with nothing on it.
CLIPPED = dict(BLANK, mergedFrom=1, clipped=True)
# Uber's map screen, as the parser reads the corpus's own text of it ("a map
# screen is not an offer", tests/fixtures/cases.json) and emit() writes it: no
# payout, 39 minutes and 1.0 mi out of the route chips. It is the navigation
# screen a whole delivery is driven under, so this is the line the panel shows
# for most of every delivery, and it may claim no card any more than the zone
# prompt's may.
MAP = dict(CUT_PAY, miles=1.0, minutes=39.0, legs=4, mergedFrom=1,
           text='The Townes at Morvaine 3min 8 11 min $ 22 min & 3 min (1.0 mi) '
                'Fastest route now due to traffic conditions')

# Uber's navigation to a held order's door, as the card box reads it in the car
# (the shape of the owner's snaps of 12 Nov; the places invented): the bar's
# "3 min · 1.1 mi" and "Expected by" under a speed limit, and no offer's words.
# emit() types it as the reader does, OP.screen_type, which answers 'uber.nav';
# the line under the verdict said "no pay read — box may cut it off" over it.
NAV_TEXT = ("Fable Grove Park | 40 | LIMIT | Kroger | o= 3 min © 1.1 mi = | "
            "Expected by 6:37 PM")
NAV = dict(CUT_PAY, miles=1.1, minutes=3.0, legs=1, mergedFrom=0,
           text=NAV_TEXT, screen='uber.nav')
# ...and the Trip Planner's stops, typed 'uber.planner'.
PLANNER = dict(CUT_PAY, miles=None, minutes=None, legs=0, mergedFrom=0,
               text='Dropoff - 1 order | Pat Q. | Expected by 8:21 PM | Address | '
                    '12 Fable Ct, Harrowen, GA | View details | Stop New Requests',
               screen='uber.planner')

READINGS = {'uncertain': UNCERTAIN, 'deducted': DEDUCTED, 'deadline': DEADLINE,
            'impossible': IMPOSSIBLE, 'untimed': UNTIMED, 'loss': LOSS,
            'divides': DIVIDES, 'cutpay': CUT_PAY, 'cutpaynow': CUT_PAY_NOW,
            'notime': NO_TIME, 'zone': ZONE, 'deadlineonly': DEADLINE_ONLY,
            'pickuponly': PICKUP_ONLY, 'blank': BLANK, 'clipped': CLIPPED,
            'map': MAP, 'nav': NAV, 'planner': PLANNER}

# ...and every field above has to be one the rig actually sends.
#
# These fixtures are hand-written, which is what lets them stage a card the
# camera cannot be made to produce. It also lets them stage a MESSAGE the
# scanner cannot produce, and then every check below is measured against a
# shape that does not exist. `uncosted` was exactly that: the fixture set it,
# live.html's `if (r.uncosted)` branch fired here and passed, and scan_pi.emit
# had never put the key on the wire — so the "rate is a ceiling" line this file
# claims to have verified had never once appeared in the car, on 26% of the
# driver's offers.
#
# Read off emit()'s own source rather than by calling it, because calling it
# needs a tracker, a scanner and a camera. A key here that emit does not write
# is a fixture inventing a field; the reverse is fine, since a fixture need not
# exercise everything.
def _emitted_keys():
    import re
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            'scan_pi.py')).read()
    start = src.index('def emit(rate, parsed, ms')
    body = src[start:src.index('\ndef ', start + 10)]
    return set(re.findall(r"^\s{8}'([a-zA-Z_]+)':", body, re.M))

# Map view's caption is read as the SENTENCE it says. A refusal under the map is
# drawn as a chip with the sentence on its title, one tap away (MV.captionChip,
# live.html mapSay), so every read below takes the title of a chipped caption
# and the words of any other; what the chip itself looks like is
# rpi/test_layout.py's question.
DRIVER = r'''
const { chromium } = require('playwright');
const [base, panelsJson, readingsJson, framesJson, nbxJson] = process.argv.slice(2);
// The NucBox servers and the fake behind them, when the suite started them.
const NBX = nbxJson ? JSON.parse(nbxJson) : null;
const FAKE = NBX ? NBX.fake : null;
const FRAMES = JSON.parse(framesJson || '{}');
const PANELS = JSON.parse(panelsJson), READINGS = JSON.parse(readingsJson);
// The screens the drawing is held on (DRAW_SIZES, in the Python above).
const DRAW_SIZES = JSON.parse(process.env.DRAW_SIZES || '[]');

// The page's own socket, replaced before its script runs. Everything above the
// socket — the message handler, render(), the stylesheet — is the real thing.
const STUB = `
  window.__sent = [];
  class FakeEventSource {
    constructor(url) { this.url = url; window.__es = this; }
    close() {}
    push(obj) {
      window.__sent.push(obj);
      if (this.onmessage) this.onmessage({ data: JSON.stringify(obj) });
    }
  }
  window.EventSource = FakeEventSource;
  window.__replay = REPLAY_BODY;
`;

// What a driver can actually see: on screen, with a box, not display:none, and
// not scrolled off the glass.
//
// A function, not a string of one. Handed a string, page.evaluate treats it as
// an expression to evaluate rather than a function to call, so it returns the
// closure — which does not serialise, and every measurement came back
// undefined while the run still reported success.
const LOOK = (sel) => {
  const el = document.querySelector(sel);
  if (!el) return { there: false, shown: false, text: '' };
  const r = el.getBoundingClientRect();
  const cs = getComputedStyle(el);
  return {
    there: true,
    shown: r.width > 0 && r.height > 0 && cs.display !== 'none'
           && cs.visibility !== 'hidden' && Number(cs.opacity) > 0.05
           && r.top >= 0 && r.bottom <= window.innerHeight + 1,
    text: (el.textContent || '').replace(/\s+/g, ' ').trim(),
    // The notice's sentences, one tap away (live.html showNotes): the chip on
    // the glass is `text`, and this is what a tap or a resting mouse shows.
    title: el.title || '',
  };
};

// The picture the rig sends once it has found the phone: portrait, and the
// only shape the page lays out as a phone. Nothing on this test server writes
// a frame, and without one the page is in the scene layout, which is not the
// one a driver is looking at.
const phoneFrame = async (page) => {
  if (!FRAMES.portrait) return false;
  await page.route('**/api/frame.*', (route) => route.fulfill({
    status: 200, contentType: 'image/jpeg', body: Buffer.from(FRAMES.portrait, 'base64') }));
  return true;
};
const framed = (page) => page.waitForFunction(
  () => document.getElementById('view').naturalWidth > 0, null, { timeout: 10000 }).catch(() => {});

(async () => {
  let browser;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try {
      browser = await chromium.launch(exe ? { executablePath: exe } : {});
      break;
    } catch (e) { /* try the next one */ }
  }
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }

  const out = {};
  // Where the driver is, so a step that never settles — a click on a button
  // that is not there waits thirty seconds; a page that never answers waits
  // for ever — is reported as a skip naming the section, rather than as a
  // suite that hung until the runner's own timeout killed it in silence.
  //
  // 480 s. It was 300 s, and the driver had grown to take about 290 of them
  // on this machine (the whole suite 296 s), so one more wait in any section
  // turned a failed check into "the driver hung in <the last section>" —
  // which is what undoing a pickup-visit check did. The suite's own
  // subprocess timeout below is 1100 s, past this, so the watchdog is what
  // speaks. How close the run came is a check of its own: '[harness] ...'.
  //
  // 800 s (21 Oct): the route view's stage took the driver to 465 s of the
  // 450 the quarter-to-spare check allowed at 600, with the margin already
  // gone at e3fcf31 (454 s). Raised, as it was on 16 Oct, rather than
  // cutting checks; the subprocess timeout below moved with it.
  //
  // 600 s before that. At 480 the driver had grown to 341 s of the 360 the harness
  // check allows (16 Oct, this machine, with other suites running beside
  // it), and the panel's checks of that day — an unchanged card's layouts,
  // the route link under a press, Leaflet that will not load, the view
  // between offers — needed more than the 19 s left.
  let stage = 'start';
  const STARTED = Date.now();
  const WATCHDOG_MS = 800000;
  setTimeout(() => {
    console.log(JSON.stringify({ __hung: stage }));
    process.exit(2);
  }, WATCHDOG_MS).unref();
  for (const panel of PANELS) {
    const ctx = await browser.newContext({
      viewport: { width: panel[1], height: panel[2] }, deviceScaleFactor: 1,
    });
    // Named, not every key: READINGS also carries a reading the panel is
    // meant to refuse, and the per-panel sweep below asserts a verdict is
    // shown. The Python half walks the same three by name.
    for (const key of ['uncertain', 'deducted', 'deadline']) {
      const page = await ctx.newPage();
      await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
      await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
                .catch(() => {});
      await page.waitForFunction('window.__es !== undefined', null,
                                 { timeout: 10000 }).catch(() => {});
      const slot = {};

      // 1. The scanner is running and nothing is on the phone.
      await page.evaluate(() => window.__es.push(
        { phase: 'scanning', message: '' }));
      await page.evaluate(() => window.__es.push(
        { alive: true, at: Date.now(), tooBright: false, tooDim: false }));
      await page.waitForTimeout(120);
      slot.idle = await page.evaluate(LOOK, '#verdictLabel');

      // 2. A card has arrived and the reader has started on it. No verdict
      //    rides this message, so it must not disturb one.
      await page.evaluate(() => window.__es.push(
        { reading: true, at: Date.now() }));
      await page.waitForTimeout(120);
      slot.reading = await page.evaluate(LOOK, '#verdictLabel');
      slot.readingRate = await page.evaluate(LOOK, '#perHour');

      // 3. The read came back.
      await page.evaluate((r) => window.__es.push(r), READINGS[key]);
      await page.waitForTimeout(180);
      slot.verdict = await page.evaluate(LOOK, '#verdictLabel');
      slot.rate = await page.evaluate(LOOK, '#perHour');
      // The raw $/hr: its own box, first in the figures row, on the rig's
      // 1024x600 and larger; below that, the head of the working line, where
      // it always was there (live.html, the `.rawline` rules).
      slot.raw = await page.evaluate(LOOK, await page.evaluate(() =>
        getComputedStyle(document.querySelector('.sub:has(#vRawHr)')).display === 'none'
          ? '.working .rawline' : '.submetrics .rawfig:has(#vRawHr)'));
      slot.warn = await page.evaluate(LOOK, '#warn');
      slot.places = await page.evaluate(LOOK, '#places');
      // How old the reading is, and the whole line it is on: the read
      // diagnostics that shared it are on the "…" sheet now (Nov 2026), so
      // the line is the age alone on every panel.
      slot.age = await page.evaluate(LOOK, '#detail .age');
      slot.diag = await page.evaluate(LOOK, '#detail');
      // Inside the CARD, not merely inside the screen. LOOK answers against the
      // viewport, and the verdict is a centred flex column inside a box the
      // grid has already sized — so content that does not fit spills out of
      // both ends of the card while still landing on the glass. Asked against
      // the window alone, a verdict label painted across the top border of its
      // own panel passes; asked against the box, it does not. This is the same
      // question `inVerdict` asks of the stack line, which is the only part of
      // this card that was ever asked it.
      // Whether the reason for the doubt can be read without scrolling for it.
      //
      // The line above this one is what stops a long notice taking the verdict
      // with it, and it does that by letting the notice scroll — which is the
      // right trade and a poor thing to rely on from the driving seat. What the
      // 3.5" hat's smaller notice type is FOR is not having to: the three notes
      // an uncertain reading writes are the worst a real card produces, and on
      // every panel they have to fit whole.
      slot.wholeNote = await page.evaluate(() => {
        const w = document.getElementById('warn');
        if (w.hidden) return null;
        if (w.scrollHeight <= w.getBoundingClientRect().height + 1) return true;
        // Not whole — so the rest of it has to be somewhere a driver can get
        // to. Scrolled for real rather than inferred: an overflow:visible box
        // reports a scrollHeight past its own height too, and simply paints
        // the words outside where #app clips them away.
        w.scrollTop = 0;
        w.scrollTop = 9999;
        const moved = w.scrollTop > 0;
        w.scrollTop = 0;
        return moved ? 'scrolls' : false;
      });
      slot.inCard = await page.evaluate(() => {
        const v = document.getElementById('verdict').getBoundingClientRect();
        const over = [];
        ['#verdictLabel', '.rate.big', '#working', '.submetrics', '#places',
         '#stack', '#warn'].forEach((sel) => {
          const e = document.querySelector(sel);
          if (!e) return;
          const r = e.getBoundingClientRect();
          if (r.height === 0) return;
          if (r.top < v.top - 0.5 || r.bottom > v.bottom + 0.5) over.push(sel);
        });
        return over;
      });
      // The card goes away. An address left on screen would read as belonging
      // to whatever arrives next.
      await page.evaluate(() => window.__es.push(
        { ready: false, state: 'empty', track: null }));
      await page.waitForTimeout(150);
      slot.placesAfter = await page.evaluate(LOOK, '#places');
      // ...and the rig reads the screen again, as it does over a navigation
      // map or "Finding offers" whenever the picture moves and settles. The
      // last reading found no offer, so "the card" would be a claim nothing
      // has made.
      await page.evaluate(() => window.__es.push(
        { reading: true, at: Date.now() }));
      await page.waitForTimeout(120);
      slot.again = await page.evaluate(LOOK, '#verdictLabel');
      slot.againDetail = await page.evaluate(LOOK, '#detail');
      // ...against a reading that had part of an offer on it, where a second
      // read is a card being read again.
      await page.evaluate(() => window.__es.push(
        { ready: false, state: 'empty', track: null, pay: null, minutes: 22 }));
      await page.evaluate(() => window.__es.push(
        { reading: true, at: Date.now() }));
      await page.waitForTimeout(120);
      slot.againCard = await page.evaluate(LOOK, '#verdictLabel');
      slot.againCardDetail = await page.evaluate(LOOK, '#detail');
      // ...and against a reading the reader knew for the app's own idle
      // screen: Uber's online map, its $0.00 takings pill read as $6. A
      // payout alone is part of an offer (the case above); `notAnOffer` is
      // the app saying it is waiting, and that outranks it.
      await page.evaluate(() => window.__es.push(
        { ready: false, state: 'empty', track: null, pay: 6, minutes: null,
          notAnOffer: true }));
      await page.waitForTimeout(120);
      slot.idleScreen = await page.evaluate(LOOK, '#detail');
      await page.evaluate(() => window.__es.push(
        { reading: true, at: Date.now() }));
      await page.waitForTimeout(120);
      slot.againIdle = await page.evaluate(LOOK, '#verdictLabel');
      slot.againIdleDetail = await page.evaluate(LOOK, '#detail');
      await page.evaluate((r) => window.__es.push(r), READINGS[key]);
      await page.waitForTimeout(150);
      slot.fits = await page.evaluate(() => {
        const d = document.documentElement;
        return d.scrollHeight <= d.clientHeight + 1
            && d.scrollWidth <= d.clientWidth + 1;
      });
      out[panel[0] + ' ' + key] = slot;
      await page.close();
    }
    await ctx.close();
  }

  // --- marking an offer as taken, from the screen the driver is looking at -
  stage = 'marking an offer as taken, from the screen the driver is looking at';
  //
  // The rig cannot see the Accept button and must never press it, so whether an
  // offer was taken is a fact only the driver has. The catch is the ordering:
  // they accept ON THE PHONE, the card is replaced by a navigation screen, the
  // scanner reads no card and the verdict clears — so by the time they can say
  // "I took that", the thing they took is no longer on the panel. The control
  // therefore marks the last offer on RECORD and is named after it.
  {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    const posted = [];
    // The response carries `holding`, because the real one does and because
    // that is the whole point of the two checks below: marking is the ONLY
    // moment the panel can learn there is an order in the car in time to be
    // useful. A stub that answered `{"ok":true}` and nothing else is what let
    // the destination button stay hidden on the one path it was built for.
    await page.route('**/api/offers/mark', async (route) => {
      const body = JSON.parse(route.request().postData() || '{}');
      posted.push(body);
      await route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({ ok: true, holding: !!body.accepted }),
      });
    });
    // The shift figures, and how many times the page asked for them. The
    // answer changes on the second ask so a refetch is visible rather than
    // inferred — a count that never moved would look identical to one that was
    // refetched and happened to be the same.
    const shiftAsked = [];
    await page.route('**/api/today*', async (route) => {
      shiftAsked.push(route.request().url());
      const n = shiftAsked.length;
      await route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({ offers: 9, counted: 8, setAside: 1,
                               took: n === 1 ? 2 : 3, median: 21,
                               // Net, and with a cost recorded, so the panel
                               // is entitled to say so. Moves with the mark
                               // for the same reason the count does.
                               earned: n === 1 ? 48.4 : 61.9,
                               earnedCost: n === 1 ? 12.0 : 15.5,
                               beforeClock: 0, unreadable: null,
                               rolled: false, clockSet: true }),
      });
    });
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});
    const look = () => page.evaluate(() => {
      const t = document.getElementById('took');
      const r = t.getBoundingClientRect();
      return { hidden: t.hidden, text: (t.textContent || '').trim(),
               pressed: t.getAttribute('aria-pressed'),
               w: Math.round(r.width), h: Math.round(r.height),
               clipped: t.scrollWidth > t.clientWidth + 1,
               fits: document.documentElement.scrollWidth
                     <= document.documentElement.clientWidth + 1 };
    });

    // The shift line, measured the same way as everything else on this panel:
    // on-glass, on one line, and not widening the row it sits on.
    const lookShift = () => page.evaluate(() => {
      const s = document.getElementById('shift');
      const r = s.getBoundingClientRect();
      const cs = getComputedStyle(s);
      const conn = document.getElementById('conn').getBoundingClientRect();
      // Against its own line box, NOT against the row it sits in. "No taller
      // than my flex container" is true of every flex item at every size and
      // for every string — it was a check that could not fail, which left the
      // whole nowrap/ellipsis rule unguarded.
      const line = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.2;
      return { hidden: s.hidden, text: (s.textContent || '').trim(),
               // The whole line, behind "…" (live.html fillMore) and on the
               // row's title; the row itself carries the short form.
               full: s.title || '',
               shown: !s.hidden && r.width > 0 && r.height > 0
                      && r.top >= 0 && r.bottom <= window.innerHeight + 1,
               size: Math.round(parseFloat(cs.fontSize)),
               oneLine: r.height <= line * 1.6,
               // ...and it gives way rather than wrapping the message beside
               // it, which is the one that matters most when it appears.
               connLines: Math.round(conn.height / line),
               fits: document.documentElement.scrollWidth
                     <= document.documentElement.clientWidth + 1 };
    });

    await page.evaluate(() => window.__es.push({ phase: 'scanning' }));
    await page.waitForTimeout(120);
    out.tookIdle = await look();
    // Asked for at load, before any card has arrived — a shift is not about
    // the offer on screen and must not wait for one.
    out.shiftFirst = await lookShift();

    await page.evaluate((r) => window.__es.push(r), READINGS.deducted);
    await page.evaluate(() => window.__es.push(
      { offer: { id: 'o1', pay: 8.04, minutes: 23, perHour: 14.71 }, at: 1 }));
    await page.waitForTimeout(150);
    out.tookOffered = await look();

    // The driver accepts on the phone; the card goes.
    await page.evaluate(() => window.__es.push(
      { ready: false, state: 'empty', track: null }));
    await page.waitForTimeout(150);
    out.tookAfterCard = await look();

    // Short, and recorded rather than awaited into a stall. page.click waits
    // for the element to become clickable, so a control that is hidden when it
    // should not be turns a failed check into a ten-minute hang — which is how
    // the mutation that hides it after the card goes was "caught" the first
    // time. A check that stalls is not a check that failed.
    const press = () => page.click('#took', { timeout: 3000 }).then(() => true,
                                                                   () => false);
    out.tookClicked = await press();
    await page.waitForTimeout(400);
    out.tookMarked = await look();
    // ...and the two controls for the order now in the car.
    //
    // THIS is the moment the destination is on the phone: the driver accepted,
    // the card went, and they pressed "Took". No reading is coming - there is
    // no card to read - so a panel that only learns about a held order from a
    // reading leaves ⌖ Dropoff hidden until the NEXT offer arrives, by which
    // point the phone shows that offer and the button photographs the wrong
    // screen. Measured on the glass, not off a variable.
    const lookBar = (id) => page.evaluate((sel) => {
      const el = document.getElementById(sel);
      if (!el) return { there: false, shown: false, text: '' };
      const r = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      return { there: true,
               shown: !el.hidden && r.width > 0 && r.height > 0
                      && cs.display !== 'none' && r.top >= 0
                      && r.bottom <= window.innerHeight + 1,
               text: (el.textContent || '').trim() };
    }, id);
    out.destAfterMark = await lookBar('dest');
    out.dropAfterMark = await lookBar('drop');

    // ...and what the button becomes once a destination HAS been read.
    //
    // It used to become the address itself. The bar is a grid of equal columns
    // and there are six or seven of them, so this button is 122px wide on the
    // rig's own panel while a 42-character address needs 238 - it arrived as
    // "1234 Daffodil L...", which is neither a label nor an address anyone can
    // check. There is no width to win: the bar is full.
    // Nothing in the car first, so what follows is the SCREENING path.
    //
    // Without this the next card below arrives while an order is still held,
    // and `if (holdingNow && !msg.holding) destSaid = ''` — the clearing that
    // has always existed for an order ENDING — fires and hides whether the
    // screening path clears anything at all. Both mutations of the new rule
    // survived against a fixture that skipped this line.
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 12.45,
      minutes: 28.0, miles: 5.0, cost: 1.75, target: 25, band: 15,
      holding: null,
      offer: { id: 'o-screen', pay: 12.45, minutes: 28.0, billedMinutes: 28.0,
               miles: 5.0, cost: 1.75, dropoff: null, endRefused: true } }));
    await page.waitForTimeout(150);
    await page.evaluate(() => window.__es.push({ dropoff: {
      line: '1234 Daffodil Ln, Gorrel Springs, GA 90727',
      street: '1234 Daffodil Ln', city: 'Gorrel Springs',
      state: 'GA', zip: '90727' } }));
    await page.waitForTimeout(200);
    out.destAfterScan = await page.evaluate(() => {
      const el = document.getElementById('dest');
      const r = el.getBoundingClientRect();
      return { text: (el.textContent || '').trim(),
               w: Math.round(r.width),
               clipped: el.scrollWidth > el.clientWidth + 1,
               done: el.classList.contains('done'),
               // The answer has to reach a screen reader too, which cannot see
               // a colour.
               label: el.getAttribute('aria-label') || '',
               title: el.getAttribute('title') || '',
               fits: document.documentElement.scrollWidth
                     <= document.documentElement.clientWidth + 1 };
    });
    // The SAME card, read again — a fuller reading, which arrives constantly.
    // The answer belongs to this card and must survive its own re-readings, or
    // clearing on a new card becomes clearing on every message and the driver
    // watches the button forget what they just told it.
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 31.0, grossPerHour: 37.0, pay: 12.45,
      minutes: 26.0, miles: 6.2, cost: 2.05, target: 25, band: 15,
      holding: null,
      offer: { id: 'o-screen', pay: 12.45, minutes: 26.0, billedMinutes: 26.0,
               miles: 6.2, cost: 2.05, dropoff: null, endRefused: true } }));
    await page.waitForTimeout(200);
    out.destSameCard = await page.evaluate(() => {
      const el = document.getElementById('dest');
      return { done: el.classList.contains('done'),
               title: el.getAttribute('title') || '' };
    });

    // ...and then the NEXT card, which is a different job and must not inherit
    // that answer.
    //
    // `destSaid` was cleared by a press, by a held order ending, and by a page
    // load — and by nothing on the screening path, which is the path the
    // passive capture made ordinary. /api/status is fetched once at load
    // rather than polled, so nothing downstream caught it up either.
    //
    // What the driver got: screen a card printing "Customer dropoff", tap the
    // pin on the phone, decline, and the next card arrived with the button
    // already green, naming the job they had just turned down. And the amber
    // "this one needs a press" state is gated on `!destSaid`, so the card that
    // genuinely refused a destination stopped asking for one.
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 31.0, grossPerHour: 37.0, pay: 9.5,
      minutes: 18.0, miles: 3.0, cost: 1.05, target: 25, band: 15,
      holding: null,
      offer: { id: 'o-next', pay: 9.5, minutes: 18.0, billedMinutes: 18.0,
               miles: 3.0, cost: 1.05, dropoff: null, endRefused: true } }));
    await page.waitForTimeout(200);
    out.destNextCard = await page.evaluate(() => {
      const el = document.getElementById('dest');
      return { done: el.classList.contains('done'),
               title: el.getAttribute('title') || '',
               label: el.getAttribute('aria-label') || '' };
    });

    // Marking changes the tick, so it asks for the figures off the timer. Left
    // to the three-minute poll, a driver would press "took it" and watch the
    // number beside it not move — the same two-figures-disagreeing failure, now
    // inside one panel. (It is not the only thing that changes the row: an
    // offer the rig writes does too, and asks five seconds on — see "the status
    // row, when the rig writes an offer". Here the press answers the ask o1
    // left pending, and the one the next cards arm is not due until five
    // seconds after them, well after this count is taken — so it is two.)
    out.shiftAfterMark = await lookShift();
    out.shiftAsked = shiftAsked.length;

    // A different offer arrives while the last one is STILL MARKED, which is
    // the ordering that matters and the one an undo-first test cannot reach: a
    // mark belongs to an offer, not to the button, and a tick carried over
    // would tell the driver they had recorded something they had not.
    await page.evaluate(() => window.__es.push(
      { offer: { id: 'o2', pay: 12.45, minutes: 30, perHour: 22.1 }, at: 2 }));
    await page.waitForTimeout(150);
    out.tookNext = await look();

    // ...and the new one marks and unmarks as its own.
    out.tookClickedNext = await press();
    // Waited for, not slept on: the mark is a POST answered by the fake rig,
    // and the button turns when the answer lands. A flat 200 ms here failed
    // the release gate on 4b6e148 ("...and can be marked in its own right")
    // while thirty suites ran beside it, and passed alone on the same tree —
    // the load, not the panel. Two seconds is a ceiling, not a wait: it
    // returns the moment aria-pressed says true.
    await page.waitForFunction(
      () => document.getElementById('took').getAttribute('aria-pressed') === 'true',
      null, { timeout: 2000 }).catch(() => {});
    out.tookNextMarked = await look();
    out.tookClickedAgain = await press();
    await page.waitForTimeout(200);
    out.tookUndone = await look();
    out.tookPosted = posted;
    await page.close();
    await ctx.close();
  }

  // --- the status row, short, and the rest behind "…" ----------------------
  stage = 'the status row, short, and the rest behind …';
  //
  // In the steady state the row is the dot, the ticks and what they came
  // to, the median, 📷 and "…": "scanner reading" is the green dot's to say.
  // "…" opens the whole of it over the card's foot; a second press, a press
  // outside it, or MORE_MS on the page's own clock puts it away — but a
  // press on the sheet holds it, past MORE_MS, until a press outside or a
  // new card. Under its lines, the ways off the panel. When the scanner goes
  // quiet the words come back on the row beside the red dot.
  {
    const src = await (await fetch(base + '/live.html')).text();
    const moreMs = Number((/var MORE_MS = (\d+);/.exec(src) || [])[1]);
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.clock.install({ time: Date.now() });
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ offers: 70, counted: 57, setAside: 13, took: 7,
                             median: 13.2, earned: 86.2, earnedCost: 20,
                             beforeClock: 0, unreadable: null, rolled: false,
                             clockSet: true }) }));
    // A rig with its scanner running: this server is started without one.
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, status: 'scanning',
        scanner: { enabled: true, running: true, error: null },
        last: { ready: false, state: 'empty', locked: false, text: '' },
        lastAgeMs: 30000, heardAgeMs: 900, offer: null, holding: null }) }));
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await phoneFrame(page);
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});
    await page.evaluate(() => { if (window.__es.onopen) window.__es.onopen(); });
    await page.evaluate(() => window.__es.push({ alive: true, at: Date.now() }));
    await page.clock.runFor(1500);
    const row = () => page.evaluate(() => {
      const shown = (el) => {
        if (!el || el.hidden) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && getComputedStyle(el).display !== 'none';
      };
      const sheet = document.getElementById('moreSheet');
      const more = document.getElementById('more');
      const shift = document.getElementById('shift');
      return {
        conn: shown(document.getElementById('conn')),
        connText: document.getElementById('conn').textContent.trim(),
        dot: document.getElementById('dot').classList.contains('on'),
        shift: shift.textContent.trim(),
        sep: getComputedStyle(shift, '::before').content,
        more: shown(more) && !!more.closest('.connbar') && !more.closest('.bottombar'),
        expanded: more.getAttribute('aria-expanded'),
        sheet: shown(sheet),
        lines: [].slice.call(sheet.querySelectorAll(':scope > div')).map((d) => d.textContent.trim()),
        ways: [].slice.call(sheet.querySelectorAll('.m-ways a')).filter(shown)
          .map((a) => [a.textContent.trim(), a.getAttribute('href')]),
        waysLast: !!sheet.lastElementChild && sheet.lastElementChild.id === 'moreWays',
        offers: document.getElementById('toOffers').getAttribute('href'),
        link: (sheet.querySelector('.m-conn a') || {}).getAttribute
          ? sheet.querySelector('.m-conn a').getAttribute('href') : null,
        bar: [].slice.call(document.querySelector('.bottombar').children)
          .filter(shown).length,
      };
    });
    const st = { moreMs: moreMs, steady: await row() };
    await page.click('#more', { timeout: 5000 }).catch(() => {});
    await page.clock.runFor(100);
    st.open = await row();
    await page.click('#more', { timeout: 5000 }).catch(() => {});
    await page.clock.runFor(100);
    st.closed = await row();
    await page.click('#more', { timeout: 5000 }).catch(() => {});
    await page.clock.runFor(100);
    await page.click('#moreSheet', { timeout: 5000, position: { x: 4, y: 4 } }).catch(() => {});
    await page.clock.runFor(100);
    st.sheetPressed = await row();
    await page.evaluate(() => window.__es.push({ alive: true, at: Date.now() }));
    await page.clock.runFor(moreMs + 1000);
    st.heldPast = await row();
    await page.click('#shift', { timeout: 5000 }).catch(() => {});
    await page.clock.runFor(100);
    st.outside = await row();
    await page.click('#more', { timeout: 5000 }).catch(() => {});
    await page.evaluate(() => window.__es.push({ alive: true, at: Date.now() }));
    await page.clock.runFor(moreMs - 1000);
    st.before = await row();
    await page.evaluate(() => window.__es.push({ alive: true, at: Date.now() }));
    await page.clock.runFor(1500);
    st.after = await row();
    // ...and the scanner goes quiet: no beat for longer than STALE_MS.
    await page.clock.runFor(14000);
    st.quiet = await row();
    // ...and the connection's own words, back on the row, open that sheet.
    // They were a link to /api/status, and in the car's kiosk a page of JSON
    // has no way back but a keyboard (the navigation round, Dec 2026).
    await page.click('#conn', { timeout: 5000 }).catch(() => {});
    await page.clock.runFor(100);
    st.connPressed = Object.assign(await row(), { url: page.url(),
      connExpanded: await page.evaluate(() => document.getElementById('conn').getAttribute('aria-expanded')) });
    // ...held open by a press inside, and a new card arrives: it goes, so the
    // card is never read under it.
    await page.click('#moreSheet', { timeout: 5000, position: { x: 4, y: 4 } }).catch(() => {});
    await page.clock.runFor(100);
    st.heldForCard = await row();
    await page.evaluate(() => window.__es.push(
      { offer: { id: 'o-more', pay: 8.04, minutes: 23, perHour: 14.71 }, at: Date.now() }));
    await page.clock.runFor(200);
    st.newCard = await row();
    // ...and an order in the car, between offers: ▤ Offers opens Today, and
    // the sheet says In car; put down, both as they were.
    await page.evaluate(() => window.__es.push(
      { ready: false, state: 'empty', track: null, places: [], text: '' }));
    await page.evaluate(() => window.__es.push({ holding: { pay: 28.08, minutes: 40,
      holdId: 'h-more@1', dropoff: null, card: null, endPinned: false, endWhy: null,
      arrived: false } }));
    await page.clock.runFor(1200);
    await page.click('#more', { timeout: 5000 }).catch(() => {});
    await page.clock.runFor(100);
    st.held = await row();
    await page.click('#more', { timeout: 5000 }).catch(() => {});
    await page.evaluate(() => window.__es.push({ holding: null }));
    await page.clock.runFor(1200);
    await page.click('#more', { timeout: 5000 }).catch(() => {});
    await page.clock.runFor(100);
    st.down = await row();
    out.statusRow = st;
    await page.close();
    await ctx.close();
  }
  // ...and the same sheet on a lite rig: the ways to the pages lite shuts
  // (/api/lite's `shut`) are not on it, and the rest are.
  {
    const ctx = await browser.newContext({ viewport: { width: 800, height: 480 }, deviceScaleFactor: 1 });
    const page = await ctx.newPage();
    await page.route('**/api/lite*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ lite: true, shut: ['map.html', 'shift.html'] }) }));
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await phoneFrame(page);
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.evaluate(() => { if (window.__es.onopen) window.__es.onopen(); });
    await page.evaluate(() => window.__es.push({ alive: true, at: Date.now() }));
    await page.waitForTimeout(400);
    await page.click('#more', { timeout: 5000 }).catch(() => {});
    await page.waitForTimeout(150);
    out.statusRowLite = await page.evaluate(() => [].slice.call(
      document.querySelectorAll('#moreWays a')).map((a) => a.getAttribute('href')));
    await page.close();
    await ctx.close();
  }

  // --- the panel at night ----------------------------------------------------
  stage = 'the panel at night';
  //
  // After civil dusk at the fix the page takes its night palette
  // (`html.night`): MV.nightFor on the page's own clock. Each case on a page
  // whose clock is set to the moment it is about, at tests/mapview.test.js's
  // invented fix (civil dusk 22:40 UTC on 21 Jun 2026, as worked there).
  out.night = {};
  {
    const FIX = { lat: 33.7491, lon: -44.3880, gpsOk: true, gpsErr: 8, gpsAge: 1,
                  gpsMode: 3, freshFor: 20 };
    const night = async (name, iso, beats, kept, runMs) => {
      const ctx = await browser.newContext({
        viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
      });
      const page = await ctx.newPage();
      await page.clock.install({ time: iso === null ? 3 * 3600000 : Date.parse(iso) });
      if (kept) {
        await page.addInitScript((k) => {
          try { localStorage.setItem('uberscan.lastFix', JSON.stringify(k)); } catch (e) {}
        }, kept);
      }
      await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
      await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
                .catch(() => {});
      await page.waitForFunction('window.__es !== undefined', null,
                                 { timeout: 10000 }).catch(() => {});
      for (const b of beats) {
        await page.evaluate((m) => window.__es.push(m), b);
      }
      await page.clock.runFor(1200);
      const look = () => page.evaluate(() => {
        // A stand-in tile pane in the map, for the filter the page puts on it.
        const map = document.getElementById('liveMap');
        const pane = document.createElement('div');
        pane.className = 'leaflet-pane leaflet-tile-pane';
        map.appendChild(pane);
        const filter = getComputedStyle(pane).filter;
        pane.remove();
        let kept = null;
        try { kept = JSON.parse(localStorage.getItem('uberscan.lastFix') || 'null'); } catch (e) {}
        return { night: document.documentElement.classList.contains('night'),
                 bg: getComputedStyle(document.body).backgroundColor,
                 card: getComputedStyle(document.getElementById('verdict')).backgroundColor,
                 muted: getComputedStyle(document.getElementById('detail')).color,
                 filter: filter, kept: kept };
      });
      // Real time as well: the card's colour changes under a .12s CSS
      // transition, which the page's fake clock does not run.
      await page.waitForTimeout(400);
      const r = await look();
      if (runMs) {
        await page.clock.runFor(runMs);
        await page.waitForTimeout(400);
        r.later = await look();
      }
      out.night[name] = r;
      await page.close();
      await ctx.close();
    };
    const beat = (fix) => ({ alive: true, at: 1, gps: fix ? { state: 'ok', fix: fix } : null });
    await night('afterDusk', '2026-06-21T22:50:00Z', [beat(FIX)], null, 0);
    await night('afternoon', '2026-06-21T15:00:00Z', [beat(FIX)], null, 0);
    // Dusk arriving with nothing arriving: 22:35, then ten minutes of ticks.
    await night('crossing', '2026-06-21T22:35:00Z', [beat(FIX)], null, 600000);
    await night('lastFix', '2026-06-22T02:00:00Z', [beat(null)],
                { lat: 33.75, lon: -44.39 }, 0);
    await night('noFix', '2026-06-22T02:00:00Z', [beat(null)], null, 0);
    await night('clock1970', null, [beat(FIX)], null, 0);
  }

  // --- a map-view.js from before nightFor, and a tick step that throws -------
  stage = 'a map-view.js from before nightFor';
  //
  // sw.js can hand the panel a map-view.js older than it, and nightFor was
  // called bare: boot threw before the one-second tick was set going, and
  // every beat threw before render(), so a rig that had stopped looked
  // alive — "just now", "scanner reading", the dot green. Staged here as the
  // real file with nightFor taken off it; and, separately, one whose
  // nightFor and ends throw, which is a step of the tick failing at boot and
  // at its head: the rest of the tick must still run. Eighteen seconds of
  // the page's own clock with nothing arriving, past READ_STALE_MS (16 s)
  // and STALE_MS (12 s).
  out.oldMapView = {};
  {
    const mvSrc = await (await fetch(base + '/map-view.js')).text();
    const FIX = { lat: 33.7491, lon: -44.3880, gpsOk: true, gpsErr: 8, gpsAge: 1,
                  gpsMode: 3, freshFor: 20 };
    const staged = async (name, tail) => {
      const ctx = await browser.newContext({
        viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
      });
      const page = await ctx.newPage();
      const errors = [];
      page.on('pageerror', (e) => errors.push(String(e.message || e)));
      await page.clock.install({ time: Date.parse('2026-06-21T15:00:00-04:00') });
      await page.route('**/map-view.js', (route) => route.fulfill({
        status: 200, contentType: 'application/javascript', body: mvSrc + '\n' + tail + '\n' }));
      await page.route('**/api/status*', (route) => route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({ ok: true, scanner: { enabled: true, running: true, error: null },
                               last: null, heardAgeMs: 0, offer: null, holding: null }) }));
      await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
      await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
      await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 })
                .catch(() => {});
      await page.evaluate(() => { if (window.__es.onopen) window.__es.onopen(); });
      const beat = { alive: true, at: 1, gps: { state: 'ok', fix: FIX } };
      const look = () => page.evaluate(() => ({
        verdict: document.getElementById('verdict').className,
        age: ((document.querySelector('#detail .age') || {}).textContent || ''),
        conn: document.getElementById('conn').textContent.trim(),
        dot: document.getElementById('dot').classList.contains('on'),
      }));
      const push = (m) => page.evaluate((x) => window.__es.push(x), m)
        .catch((e) => errors.push('push: ' + String(e.message || e).split('\n')[0]));
      // A timer that throws makes runFor reject once it has run them all
      // (Playwright's clock), and a throw is what one of these stages: the
      // clock has moved either way, so the page is looked at either way.
      const run = (ms) => page.clock.runFor(ms)
        .catch((e) => errors.push('tick: ' + String(e.message || e).split('\n')[0]));
      await push(beat);
      await push(READINGS.deducted);
      await run(300);
      const fresh = await look();
      await run(18000);
      const quiet = await look();
      // ...and the beat that comes back: read whole, to the dot, in the
      // same message — not on the next tick.
      await push(beat);
      const back = await look();
      out.oldMapView[name] = { fresh: fresh, quiet: quiet, back: back, errors: errors };
      await page.close();
      await ctx.close();
    };
    await staged('missing', 'delete window.MapView.nightFor;');
    // Two steps that throw, one at boot and one at the head of the tick:
    // nightFor, and the reading's ends (MV.ends, which render() asks).
    await staged('throws', 'window.MapView.nightFor = function () { throw new Error("staged"); };'
                 + ' window.MapView.ends = function () { throw new Error("staged"); };');
  }

  // --- the notices as chips, and the sentence one tap away -----------------
  stage = 'the notices as chips';
  //
  // The uncertain card writes two notices. They are drawn as chips — a few
  // words each — and a tap on the notice shows the sentences; a second tap,
  // a new set of notices, or WARN_OPEN_MS on the page's own clock puts the
  // chips back. Measured on the rig's own panel and the two it is proven at,
  // in the phone picture that is the one in the car.
  out.chips = {};
  {
    const src = await (await fetch(base + '/live.html')).text();
    const openMs = Number((/var WARN_OPEN_MS = (\d+);/.exec(src) || [])[1]);
    out.chips.openMs = openMs;
    for (const panel of [['1024x600', 1024, 600], ['800x480', 800, 480], ['480x320', 480, 320]]) {
      const ctx = await browser.newContext({
        viewport: { width: panel[1], height: panel[2] }, deviceScaleFactor: 1,
      });
      const page = await ctx.newPage();
      await page.clock.install({ time: Date.now() });
      await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
      await phoneFrame(page);
      await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
                .catch(() => {});
      await page.waitForFunction('window.__es !== undefined', null,
                                 { timeout: 10000 }).catch(() => {});
      await framed(page);
      const push = (m) => page.evaluate((x) => window.__es.push(x), m);
      const chips = () => page.evaluate(() => {
        const w = document.getElementById('warn');
        const v = document.getElementById('verdict').getBoundingClientRect();
        const inCard = (r) => r.width > 0 && r.height > 0
          && r.top >= v.top - 0.5 && r.bottom <= v.bottom + 0.5
          && r.left >= v.left - 0.5 && r.right <= v.right + 0.5
          && r.top >= -0.5 && r.bottom <= window.innerHeight + 0.5;
        const list = [].slice.call(w.querySelectorAll('.chip')).map((c) => ({
          text: c.textContent, title: c.title, inCard: inCard(c.getBoundingClientRect()),
          border: getComputedStyle(c).borderTopStyle }));
        // Reachable: whole, or the rest scrolled to for real.
        let reach = w.scrollHeight <= w.clientHeight + 1;
        if (!reach) {
          w.scrollTop = 9999; reach = w.scrollTop > 0; w.scrollTop = 0;
        }
        // ...and scrollable by a hand, not only by this probe: a script can
        // set scrollTop on an `overflow: hidden` box, and nothing else can.
        return { shown: !w.hidden, chips: list,
                 text: (w.textContent || '').replace(/\s+/g, ' ').trim(),
                 title: w.title, open: w.classList.contains('open'),
                 expanded: w.getAttribute('aria-expanded'), reach: reach,
                 scrolls: ['auto', 'scroll'].indexOf(getComputedStyle(w).overflowY) !== -1,
                 label: document.getElementById('verdictLabel').textContent.trim() };
      });
      await push({ alive: true, at: Date.now(), tooBright: false, tooDim: false });
      await push(READINGS.uncertain);
      await page.clock.runFor(200);
      const slot = { first: await chips() };
      await page.click('#warn', { timeout: 5000 }).catch(() => {});
      await page.clock.runFor(200);
      slot.tapped = await chips();
      // ...and a second render on the one-second tick does not close it.
      await page.clock.runFor(1500);
      slot.ticked = await chips();
      await page.click('#warn', { timeout: 5000 }).catch(() => {});
      await page.clock.runFor(200);
      slot.again = await chips();
      // Open, then left: back to chips once WARN_OPEN_MS has passed, and not
      // before.
      await page.click('#warn', { timeout: 5000 }).catch(() => {});
      await page.clock.runFor(openMs - 1500);
      slot.before = await chips();
      await page.clock.runFor(2500);
      slot.after = await chips();
      // Open, then a different card's notices: chips.
      await page.click('#warn', { timeout: 5000 }).catch(() => {});
      await page.clock.runFor(200);
      await push(Object.assign({}, READINGS.uncertain,
                               { milesUncertain: false, whole: true }));
      await page.clock.runFor(300);
      slot.newCard = await chips();
      out.chips[panel[0]] = slot;
      await page.close();
      await ctx.close();
    }
  }

  // --- the order in the car, on the card -----------------------------------
  stage = 'the order in the car, on the card';
  //
  // Between offers the card said WAITING FOR AN OFFER and nothing else, with
  // an order in the car on 24 of the driver's 47 📷 Snaps that had no verdict
  // on them (8-12 Oct). Now it says where that order goes next and by when,
  // its pay, and the GPS drop's state; with an offer up, the same in one line
  // under the card. Messages as the server sends them: the hold as
  // heldForPanel describes it, the planner as a ⌖ read sends it, the GPS
  // drop's state on the beat (heldEndState).
  //
  // ...and the Took button, which names the last offer on record after its
  // card has gone and now says how long ago that was. The page's clock is
  // moved, so "2m ago" is two minutes of the page's own timers.
  {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.clock.install({ time: Date.now() });
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await phoneFrame(page);
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});
    await framed(page);
    const tick = (ms) => page.clock.runFor(ms);
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    // What the driver can read of the in-car parts, on the glass.
    const held = () => page.evaluate(() => {
      const shown = (el) => {
        if (!el || el.hidden) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && getComputedStyle(el).display !== 'none';
      };
      const text = (el) => (el ? (el.textContent || '').replace(/\s+/g, ' ').trim() : '');
      // A line's parts as they read: side by side, with the gap the stylesheet
      // puts between them, and only those drawn.
      const parts = (el) => [].slice.call(el.children).filter(shown).map(text)
        .filter(Boolean).join(' ');
      const next = document.getElementById('heldNext');
      const line = document.getElementById('heldLine');
      const det = document.querySelector('#detail .held');
      const lab = document.getElementById('verdictLabel');
      // The detail line's own row: one row is no taller than its line box.
      const detail = document.getElementById('detail');
      const cs = getComputedStyle(detail);
      const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.2;
      // Every glyph of the pay and the GPS state inside the detail line's box.
      const whole = (el) => {
        if (!el || !el.firstChild) return '';
        const b = detail.getBoundingClientRect();
        const n = el.firstChild, rg = document.createRange();
        let got = '';
        for (let i = 0; i < n.length; i++) {
          rg.setStart(n, i); rg.setEnd(n, i + 1);
          const c = rg.getBoundingClientRect();
          if (!c.width && !c.height) continue;
          if (c.left >= b.left - 0.5 && c.right <= b.right + 0.5) got += n.data[i];
        }
        return got;
      };
      return {
        label: shown(lab) ? text(lab) : null,
        when: shown(next) ? text(next.firstChild) : null,
        where: shown(next) ? text(next.lastChild) : null,
        line: shown(line) ? parts(line) : null,
        detail: shown(det) ? parts(det) : null,
        detailRows: shown(det) ? Math.round(det.getBoundingClientRect().height / lh) : 0,
        detailPay: det ? whole(det.querySelector('.pay')) : '',
        detailGps: det ? whole(det.querySelector('.gps')) : '',
        diagShown: shown(document.querySelector('#detail .diag')),
        took: text(document.getElementById('took')),
        // ...and whether it has faded (showTook's `old`), with what the bar
        // holds beside it and whether the button is still a button.
        tookOld: document.getElementById('took').classList.contains('old'),
        tookPressable: shown(document.getElementById('took'))
          && !document.getElementById('took').disabled
          && getComputedStyle(document.getElementById('took')).pointerEvents !== 'none',
        bar: [].slice.call(document.querySelectorAll('.bottombar > button, .bottombar > a'))
          .filter(shown).length,
      };
    });
    await push({ phase: 'scanning', message: '' });
    await push({ alive: true, at: Date.now(), tooBright: false, tooDim: false });
    // A card on the phone, written to the record, then the driver accepts it
    // on the phone and the card goes.
    await push(Object.assign({}, READINGS.deducted, { pay: 5.0, holding: null, stack: null }));
    await push({ offer: { id: 'o-held-age', pay: 5.0, minutes: 22, perHour: 14.71 }, at: 1 });
    await tick(300);
    const tookUp = await held();
    await push({ ready: false, state: 'empty', track: null });
    await tick(300);
    const tookGoneNow = await held();
    await tick(65000);
    const tookGoneMid = await held();
    await tick(60000);
    const tookGoneLater = await held();
    // Nothing in the car: the card says what it always said.
    const empty = await held();
    // The order in the car, as a ⌖ read filed onto it sends it, and the Trip
    // Planner that press read: a pickup, whose name the reader prefixed with
    // the icon's letters, ahead of the one dropoff.
    await push({ holding: { pay: 28.08, minutes: 40, holdId: 'h-in-car@1',
                            dropoff: '4821 Kestrel Dr, Harrowen, GA 90664', card: null,
                            endPinned: true, endWhy: null, arrived: false } });
    await push({ planner: { stops: [
      { kind: 'pickup', orders: 1, name: 'oe Burger Barn', expectedBy: 1066,
        street: '310 Mill St', city: 'Ruswold',
        line: '310 Mill St, Ruswold, GA 90675' },
      { kind: 'dropoff', orders: 1, name: 'Pat Q.', expectedBy: 1105,
        street: '4821 Kestrel Dr', city: 'Harrowen', line: '4821 Kestrel Dr, Harrowen' }],
      unfiled: null, asked: true, ms: null, at: 1 } });
    await push({ ready: false, state: 'empty', track: null });
    await tick(300);
    const between = await held();
    // The car has called at the restaurant and left it (visitPickups in
    // server.js): the beat says the pickup is behind it, by its planner line,
    // while the planner on the panel still lists it, as the app does until
    // the driver swipes it.
    await push({ alive: true, at: Date.now(), atDropoff: false,
                 heldEnd: { endPinned: true, arrived: false, endWhy: null,
                            visited: ['310 Mill St, Ruswold, GA 90675'] } });
    await tick(300);
    const visited = await held();
    // The server refuses the pin, and says so on the next beat.
    await push({ alive: true, at: Date.now(), atDropoff: false,
                 heldEnd: { endPinned: false, arrived: false, endWhy: 'no house number' } });
    await tick(300);
    const refused = await held();
    // The door not on the NucBox, its place pinned instead (server.js
    // searchHeldPlace, `endBy` 'place'), and the place refused as well.
    await push({ alive: true, at: Date.now(), atDropoff: false,
                 heldEnd: { endPinned: true, arrived: false, endBy: 'place', endWhy: null } });
    await tick(300);
    const byPlace = await held();
    // ...and by the short street the NucBox holds without the house
    // (server.js searchHeldStreet, `endBy` 'street').
    await push({ alive: true, at: Date.now(), atDropoff: false,
                 heldEnd: { endPinned: true, arrived: false, endBy: 'street', endWhy: null } });
    await tick(300);
    const byStreet = await held();
    await push({ alive: true, at: Date.now(), atDropoff: false,
                 heldEnd: { endPinned: false, arrived: false, endBy: null,
                            endWhy: 'no door, place not found' } });
    await tick(300);
    const noPlace = await held();
    // ...and the street found and not the door (server.js END_WHY 'nodoor'):
    // a number was printed, so not "no house number" (28 Oct).
    await push({ alive: true, at: Date.now(), atDropoff: false,
                 heldEnd: { endPinned: false, arrived: false, endBy: null,
                            endWhy: 'street found, not that door' } });
    await tick(300);
    const notDoor = await held();
    // ...and 'none' in the words that say what was measured (server.js
    // endWhyOf, MV.refusalWords, 9 Nov): the door found past the reach, its
    // miles left off ("door found 4.4" said nothing), and nothing answered in
    // the reach's box.
    await push({ alive: true, at: Date.now(), atDropoff: false,
                 heldEnd: { endPinned: false, arrived: false, endBy: null,
                            endWhy: 'door found 4.4 mi out, past the reach' } });
    await tick(300);
    const pastReach = await held();
    await push({ alive: true, at: Date.now(), atDropoff: false,
                 heldEnd: { endPinned: false, arrived: false, endBy: null,
                            endWhy: "no such door in the reach's box" } });
    await tick(300);
    const noSuchDoor = await held();
    // ...and the car arrives at the door: the pickup is behind it.
    await push({ alive: true, at: Date.now(), atDropoff: true,
                 heldEnd: { endPinned: true, arrived: true, endWhy: null } });
    await tick(300);
    const arrived = await held();
    // An offer comes up while the order is in the car.
    await push(Object.assign({}, READINGS.deducted, {
      holding: { pay: 28.08, minutes: 40, holdId: 'h-in-car@1',
                 dropoff: '4821 Kestrel Dr, Harrowen, GA 90664', card: null,
                 endPinned: true, endWhy: null, arrived: false },
      stack: null }));
    await push({ alive: true, at: Date.now(), atDropoff: false,
                 heldEnd: { endPinned: true, arrived: false, endWhy: null } });
    await tick(300);
    const offerUp = await held();
    // A batched trip (server.js batchDrops): the same order with two doors,
    // under an offer and between offers. "2 drops" beside the pay.
    await push(Object.assign({}, READINGS.deducted, {
      holding: { pay: 28.08, minutes: 40, holdId: 'h-in-car@1',
                 dropoff: '4821 Kestrel Dr, Harrowen, GA 90664', card: null,
                 endPinned: true, endWhy: null, arrived: false, drops: 2 },
      stack: null }));
    await tick(300);
    const batchUp = await held();
    await push({ ready: false, state: 'empty', track: null });
    await tick(300);
    const batchBetween = await held();
    // ...and while a card is being read, the line under READING THE CARD.
    await push({ reading: true });
    await tick(100);
    const batchReading = await held();
    await push({ ready: false, state: 'empty', track: null });
    // ...and a count of one is no batch: nothing said.
    await push({ holding: { pay: 28.08, minutes: 40, holdId: 'h-in-car@1',
                            dropoff: '4821 Kestrel Dr, Harrowen, GA 90664', card: null,
                            endPinned: true, endWhy: null, arrived: false, drops: 1 } });
    await tick(300);
    const oneDrop = await held();
    // [in car list] Under an offer the in-car line is the card's last
    // (#detail .held): a tap on it opens the offers page too. The navigation
    // is caught and cancelled in the page (the Navigation API's `navigate`),
    // so the page stays for what follows.
    const tapGoes = (sel) => page.evaluate((s) => {
      const asked = [];
      const h = (e) => { asked.push(e.destination.url.replace(/^.*\//, '')); e.preventDefault(); };
      navigation.addEventListener('navigate', h);
      const el = document.querySelector(s);
      if (el) el.click();
      navigation.removeEventListener('navigate', h);
      return asked;
    }, sel);
    await push(Object.assign({}, READINGS.deducted, {
      holding: { pay: 28.08, minutes: 40, holdId: 'h-in-car@1',
                 dropoff: '4821 Kestrel Dr, Harrowen, GA 90664', card: null,
                 endPinned: true, endWhy: null, arrived: false },
      stack: null }));
    await tick(300);
    const detailTap = await tapGoes('#detail .held');
    // ...and the order goes, the card with it.
    await push({ holding: null });
    await push({ ready: false, state: 'empty', track: null });
    await tick(300);
    const gone = await held();
    out.heldCard = { tookUp: tookUp, tookGoneNow: tookGoneNow, tookGoneMid: tookGoneMid,
                     tookGoneLater: tookGoneLater,
                     empty: empty, between: between, visited: visited,
                     refused: refused, byPlace: byPlace, byStreet: byStreet, noPlace: noPlace,
                     notDoor: notDoor, pastReach: pastReach, noSuchDoor: noSuchDoor, arrived: arrived,
                     offerUp: offerUp, batchUp: batchUp, batchBetween: batchBetween,
                     batchReading: batchReading, oneDrop: oneDrop, detailTap: detailTap,
                     gone: gone };
    await page.close();
    await ctx.close();
  }

  // --- driving: the card at a glance while the car moves --------------------
  stage = 'driving: the card at a glance while the car moves';
  //
  // While the car is moving with an offer up, the card is the whole card
  // (the owner's decision of 17 Oct 2026): every figure, both ends — a line
  // each — the pair line, every notice, the in-car line, at the parked
  // card's sizes; only the read diagnostics and the route link wait. Between
  // offers it takes the driving form: the order in the car larger, the stops
  // put away, a tap for them for ten seconds. Moving is gps.py's word on the
  // beat's fix (`driving`, DRIVING_SPEED there); this holds what the page
  // does with it: both forms, the change between them in the frame the card
  // changes, everything back when it stops, and a state whose hold
  // (`drivingFor`) has run out never moving. On the page's own clock, at
  // 800x480 beside the phone.
  {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.clock.install({ time: Date.now() });
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await phoneFrame(page);
    // A NucBox set and not answering, so the answer on the card (live.html
    // showWay) is said, and is the same every time: CAN'T TELL, the NucBox
    // down. The offer line that makes it this card's is OFFER_LINE below.
    await page.route('**/api/nbx', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ search: true, route: true, streets: false }) }));
    await page.route('**/api/nbx/**', (route) => route.fulfill({
      status: 502, contentType: 'application/json',
      body: JSON.stringify({ ok: false, unreachable: true, error: 'no answer' }) }));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});
    await framed(page);
    const tick = (ms) => page.clock.runFor(ms);
    const OFFER_LINE = { id: 'o-drive', pay: READINGS.deducted.pay, minutes: 22.0,
                         miles: READINGS.deducted.miles, pickup: 'Vosk Pkwy NW, Ivyhame',
                         dropoff: 'Belvan Rd, Harrowen' };
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    // A beat as the scanner sends it, its fix as beat_fix builds it, with
    // gps.py's word on whether the car is being driven. MOVING is that word
    // on a beat 0.4 s after a usable fix: 9.6 s of DRIVING_HOLD left, and
    // 19.6 s of the staleness rule.
    const FIX = { lat: 33.9526, lon: -44.5499, gpsAge: 0.4, gpsErr: 12.0, gpsMode: 3,
                  gpsOk: true, gpsWhy: null, freshFor: 19.6, speed: 0.0, driving: false,
                  drivingFor: 0.0 };
    const MOVING = { speed: 13.4, driving: true, drivingFor: 9.6 };
    const beat = (fix, extra) => push(Object.assign({ alive: true, at: Date.now(), tooBright: true,
                                 notSaving: 'Offers are NOT being saved: disk full',
                                 gps: { state: 'ok', ageSeconds: 0.4,
                                        fix: fix && Object.assign({}, FIX, fix) } }, extra || {}));
    // What is on the card side, and how big: every part the driving form
    // keeps or hides, with its type size.
    const look = () => page.evaluate(() => {
      const shown = (el) => {
        if (!el || el.hidden) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && getComputedStyle(el).display !== 'none';
      };
      const px = (el) => (el ? parseFloat(getComputedStyle(el).fontSize) : null);
      const part = (sel) => {
        const el = document.querySelector(sel);
        return { shown: shown(el), px: shown(el) ? px(el) : null };
      };
      const chips = [].slice.call(document.querySelectorAll('#warn .chip'))
        .filter(shown).map((c) => c.textContent);
      // The address line: its words, and how many rows its ends are drawn
      // on (the distinct tops of the ends that are drawn).
      const ends = [].slice.call(document.querySelectorAll('#places .end')).filter(shown);
      const pl = document.getElementById('places');
      return {
        driving: document.querySelector('.live').classList.contains('driving'),
        moving: document.querySelector('.live').classList.contains('moving'),
        placesText: shown(pl) ? pl.textContent : null,
        placesRows: new Set(ends.map((e) => Math.round(e.getBoundingClientRect().top))).size,
        // Each end whole on its row, nothing ellipsised (this card's ends
        // are short; the long-pickup case is test_layout's).
        placesWhole: ends.every((e) => e.scrollWidth <= e.clientWidth + 1),
        warnOpen: document.getElementById('warn').getAttribute('aria-expanded') === 'true',
        label: part('#verdictLabel'), rate: part('#perHour'), pay: part('#vPay'),
        minutes: part('#vMin'), miles: part('#vMile'), perMile: part('#vPerMile'),
        working: part('#working'), places: part('#places'), range: part('#stack .range'),
        route: part('#stack .maplink'), held: part('#detail .held'),
        diag: part('#detail .diag'), age: part('#detail .age'),
        heldLine: part('#heldLine'), heldNext: part('#heldNext'), stops: part('#stops'),
        chips: chips,
        // ...and the answer on the card, with what it says.
        way: part('#way'), wayText: document.getElementById('way').textContent,
        view: (() => {
          const r = document.getElementById('viewWrap').getBoundingClientRect();
          return [r.left, r.top, r.width, r.height].map((n) => Math.round(n * 10) / 10);
        })(),
      };
    });
    await push({ phase: 'scanning', message: '' });
    await beat({});
    // An offer with nothing in the car, whose line under the card carries the
    // read diagnostics (with an order held the in-car line takes their place).
    await push(Object.assign({}, READINGS.deducted, { holding: null, stack: null }));
    await tick(1100);
    const alone = await look();
    await beat(MOVING);
    await tick(1100);
    const aloneMoving = await look();
    await beat({ speed: 0.2, driving: false });
    // The order in the car, a ⌖ read's Trip Planner, and an offer up beside
    // it with its pair line.
    const HOLD = { pay: 28.08, minutes: 40, holdId: 'h-drive@1',
                   dropoff: '4821 Kestrel Dr, Harrowen, GA 90664', card: null,
                   endPinned: true, endWhy: null, arrived: false };
    await push({ holding: HOLD });
    // The offer's line before the planner: a new offer on record forgets the
    // last card's destination and the stops with it (forgetDest).
    await push({ offer: OFFER_LINE });
    await push({ planner: { stops: [
      { kind: 'pickup', orders: 1, name: 'Burger Barn', expectedBy: 1066,
        street: '310 Mill St', city: 'Ruswold', line: '310 Mill St, Ruswold, GA 90675' },
      { kind: 'dropoff', orders: 1, name: 'Pat Q.', expectedBy: 1105,
        street: '4821 Kestrel Dr', city: 'Harrowen', line: '4821 Kestrel Dr, Harrowen' }],
      unfiled: null, asked: true, ms: null, at: 1 } });
    const OFFER = Object.assign({}, READINGS.deducted, {
      holding: HOLD, places: ['Vosk Pkwy NW, Ivyhame', 'Belvan Rd, Harrowen'],
      stack: { pay: 40.08, minMinutes: 40, maxMinutes: 62, worst: 21.4, best: 33.1,
               state: 'warn', sure: true, uncosted: false, ends: 'same-town',
               route: 'https://www.google.com/maps/dir/?api=1&origin=A&destination=B' } });
    await push(OFFER);
    // The card's own walk answers off the routes above, on the real clock.
    // The installed clock runs on through a real wait, which moves the
    // page's one-second render off the phase the tap below is timed to (its
    // ten seconds then ended after the 10.7 s look in 3 runs of 10 on this
    // box); the rest of the second puts it back (0 runs of 10).
    const before = await page.evaluate(() => Date.now());
    await page.waitForTimeout(500);
    const waited = await page.evaluate(() => Date.now()) - before;
    await tick(1000 - (waited % 1000));
    await tick(1100);
    const parked = await look();
    // Moving: gps.py says so on the next beat.
    await beat(MOVING);
    await tick(1100);
    const moving = await look();
    // A tap on a notice, while moving with the offer up: no peek to take it
    // (there is nothing put away), so it is the notice's sentence, as
    // parked; and a second tap, the chips back.
    await page.evaluate(() => document.getElementById('warn').click());
    await tick(200);
    const tapped = await look();
    await page.evaluate(() => document.getElementById('warn').click());
    await tick(200);
    const tappedBack = await look();
    // Stopped: under 1 m/s for 5 s, gps.py's word again.
    await beat({ speed: 0.2, driving: false });
    await tick(1100);
    const stopped = await look();
    // Moving again, between offers: the order in the car, not its stops —
    // in the frame the card goes, before any tick.
    await beat(MOVING);
    await tick(1100);
    await push({ ready: false, state: 'empty', track: null });
    const offerGone = await look();
    await tick(1100);
    const between = await look();
    // A tap on the card between offers, moving: the stops, for ten seconds.
    await page.evaluate(() => document.getElementById('verdict').click());
    await tick(200);
    const peek = await look();
    await beat(MOVING);
    await tick(9000);
    const peek9 = await look();
    // Looked at on a beat, which renders as it lands: the page's own
    // one-second render is on whatever phase the waits above left it.
    await tick(1500);
    await beat(MOVING);
    const peek10 = await look();
    // ...and an offer arriving while moving: the whole card, in the frame
    // the offer lands.
    await push(OFFER);
    const offerBack = await look();
    // ...a rig gone blind with that offer still on record: render draws no
    // offer (its own branch test), so neither is the card the whole card.
    await beat(MOVING, { blind: 'stalled' });
    const blindMoving = await look();
    await beat(MOVING, { blind: null });
    // ...and a reading whose places are three, the frames' union and not two
    // ends (MV.ends): the one line it is parked.
    await push(Object.assign({}, OFFER, { places: ['Vosk Pkwy NW, Ivyhame',
                                                   'Tallett Pkwy NW, Tellmoor',
                                                   'Belvan Rd, Harrowen'] }));
    const unionMoving = await look();
    await push(OFFER);
    await beat({ speed: 0.2, driving: false });
    await push({ ready: false, state: 'empty', track: null });
    await tick(1100);
    const betweenStopped = await look();
    await push(OFFER);
    // The beats stop coming mid-drive — the scanner gone quiet, the link
    // down — and the last one is all the page has: 9.6 s of gps.py's hold
    // left on it and 19.6 s of the staleness rule. Looked at 9.0 s after it,
    // and at 10.7 s, a whole tick of the page's one-second render past the
    // 9.6, so a render after the hold ran out is certain to have happened.
    await beat(MOVING);
    await tick(1100);
    const fresh = await look();
    await tick(7900);
    const inHold = await look();
    await tick(1700);
    const outrun = await look();
    // ...a fix the gate refused mid-drive, which gps.py holds as driving for
    // up to DRIVING_HOLD and the page must not overrule by asking the gate
    // itself (8.6 s of it left: the refused fix came a second after the last
    // usable one); the same once gps.py has let it go; a beat from a scanner
    // that does not say how long its hold has left, from before it did; and
    // a beat with no fix.
    await beat(MOVING);
    await tick(1100);
    await beat(Object.assign({}, MOVING, { drivingFor: 8.6, gpsOk: false, gpsWhy: 'rough',
                                           gpsErr: 129.2 }));
    await tick(1100);
    const held = await look();
    await beat({ speed: 13.4, driving: false, gpsOk: false, gpsWhy: 'rough', gpsErr: 129.2 });
    await tick(1100);
    const refused = await look();
    await beat(MOVING);
    await tick(1100);
    const unsaidFix = Object.assign({}, FIX, MOVING);
    delete unsaidFix.drivingFor;
    await push({ alive: true, at: Date.now(), gps: { state: 'ok', ageSeconds: 0.4, fix: unsaidFix } });
    await tick(1100);
    const unsaid = await look();
    await beat(null);
    await tick(1100);
    const noFix = await look();
    // [in car list] A tap on the in-car line opens the offers page at its In
    // car list (journal.html#incar). Driving between offers the first tap is
    // the peek and goes nowhere; a tap on the peeked card's in-car line goes.
    await beat(MOVING);
    await push({ ready: false, state: 'empty', track: null });
    await tick(1100);
    const lineTap = { before: page.url(), drivingAt: (await look()).driving,
                      lineShown: (await look()).heldLine.shown,
                      // The "›" that says this line opens a page, and that
                      // it is the line's last thing, after the GPS words.
                      mark: await page.evaluate(() => {
                        const l = document.getElementById('heldLine');
                        const m = getComputedStyle(l, '::after');
                        return [m.content, m.display !== 'none'];
                      }) };
    await page.evaluate(() => document.getElementById('heldLine').click());
    await tick(200);
    lineTap.peeked = !(await look()).driving;
    lineTap.stayed = page.url();
    await Promise.all([
      page.waitForURL(/journal\.html#incar$/, { timeout: 5000 }).catch(() => {}),
      page.evaluate(() => document.getElementById('heldLine').click())]);
    lineTap.after = page.url();
    out.driving = { alone: alone, aloneMoving: aloneMoving,
                    parked: parked, moving: moving, tapped: tapped, tappedBack: tappedBack,
                    stopped: stopped, offerGone: offerGone, between: between,
                    peek: peek, peek9: peek9, peek10: peek10, offerBack: offerBack,
                    blindMoving: blindMoving, unionMoving: unionMoving,
                    betweenStopped: betweenStopped, fresh: fresh, inHold: inHold,
                    outrun: outrun, held: held, refused: refused, unsaid: unsaid,
                    noFix: noFix, lineTap: lineTap };
    await page.close();
    await ctx.close();
  }

  // --- both jobs at once, and the two things only that line can say --------
  stage = 'both jobs at once, and the two things only that line can say';
  //
  // The stack line had no browser check at all, which is how it shipped as one
  // nowrap ellipsised string with the map link appended as a child. Everything
  // this line alone can tell you sat at the END of that string, so it was the
  // first thing cut; and an inline-block child of a clipped box is laid out
  // past the edge rather than wrapped, so at 480x320 the link's box started
  // 235px outside its parent and elementFromPoint at its centre found nothing.
  //
  // Measured on the glass at both panels the rig is actually used on.
  for (const panel of [['800x480', 800, 480], ['480x320', 480, 320]]) {
    const ctx = await browser.newContext({
      viewport: { width: panel[1], height: panel[2] }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await phoneFrame(page);
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});
    await framed(page);
    // The worst realistic shape: a range, the "beats finishing alone" clause,
    // a geography verdict, and a route link — everything competing for the row.
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.deducted, {
        holding: { pay: 12, minutes: 30,
                   dropoff: 'Pochard Ridge Rd & Pearl Dale Rd, Telby' },
        stack: { pay: 16.8, minMinutes: 30, maxMinutes: 50, worst: 20.2,
                 best: 33.6, state: 'warn', sure: true, ends: 'elsewhere',
                 route: 'https://www.google.com/maps/dir/?api=1&origin=A'
                      + '&destination=B&travelmode=driving' } }));
    await page.waitForTimeout(200);
    out['stack ' + panel[0]] = await page.evaluate(() => {
      const row = document.querySelector('#stack');
      const inside = (el) => {
        if (!el) return null;
        const r = el.getBoundingClientRect();
        const p = row.getBoundingClientRect();
        const hit = document.elementFromPoint(Math.round(r.left + r.width / 2),
                                              Math.round(r.top + r.height / 2));
        return { there: true,
                 inside: r.right <= p.right + 1 && r.left >= p.left - 1
                         && r.bottom <= p.bottom + 1 && r.top >= p.top - 1,
                 reachable: !!hit && (hit === el || el.contains(hit)),
                 text: (el.textContent || '').trim() };
      };
      const sum = document.querySelector('#stack .sum');
      // The address, measured against its own line box. A flex item with
      // `overflow: hidden` has no automatic minimum size, so in the verdict
      // column both of these were shrinkable to NOTHING while the rate block
      // beside them kept every pixel.
      const pl = document.querySelector('#places');
      const plcs = pl && getComputedStyle(pl);
      const line = plcs
        ? (parseFloat(plcs.lineHeight) || parseFloat(plcs.fontSize) * 1.2) : 0;
      return {
        shown: !row.hidden,
        places: pl ? { h: Math.round(pl.getBoundingClientRect().height),
                       line: Math.round(line),
                       shown: !pl.hidden } : null,
        rowClipped: row.scrollWidth > row.clientWidth + 1,
        // ...and inside the verdict's own box, not painted over its bottom
        // border and on into whatever is drawn below. On the 3.5" hat the
        // phone layout left the verdict 192px for 225px of content, and this
        // row — the one on the panel a driver presses — was under the
        // connection line.
        inVerdict: (() => {
          const v = document.getElementById('verdict').getBoundingClientRect();
          const r = row.getBoundingClientRect();
          return r.bottom <= v.bottom - 1 && r.top >= v.top + 1;
        })(),
        // The half that is MEANT to give way, and it has to actually be doing
        // so or the checks below prove nothing about priority. The words after
        // the range (`.more`): the range leads the row and does not give way
        // (rpi/test_layout.py, 'the pair range sits above the figures').
        sumEllipsised: (() => {
          const more = document.querySelector('#stack .sum .more');
          return !!more && more.scrollWidth > more.clientWidth + 1;
        })(),
        // The other end of the same box. A pair is the tallest this card ever
        // gets, and the verdict centres what will not fit — so the row below
        // going over the bottom border and the headline going off the TOP are
        // one fault measured twice, and only the first half was ever asked.
        onGlass: (() => {
          const seen = (sel) => {
            const e = document.querySelector(sel);
            if (!e) return false;
            const r = e.getBoundingClientRect();
            return r.height > 0 && r.top >= 0 && r.bottom <= window.innerHeight + 1;
          };
          return seen('#verdictLabel') && seen('#perHour');
        })(),
        ends: inside(document.querySelector('#stack .ends')),
        link: inside(document.querySelector('#stack .maplink')),
        fits: document.documentElement.scrollWidth
              <= document.documentElement.clientWidth + 1
           && document.documentElement.scrollHeight
              <= document.documentElement.clientHeight + 1,
      };
    });

    // ...and the same row when the rig has NOTHING to say about where the two
    // jobs end, which is about half of real pairs.
    //
    // The two silences drew the identical line: "I checked and found nothing to
    // warn you about" and "I have no idea". The range is still coloured by the
    // pay arithmetic, so an unchipped green row read at a glance as a pair that
    // came back clean — the exact wrong "these end near each other" this rig
    // prices at an hour of driving and a rating.
    const whole = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      const chars = []; let n;
      while ((n = walk.nextNode())) {
        const rg = document.createRange();
        for (let i = 0; i < n.length; i++) {
          rg.setStart(n, i); rg.setEnd(n, i + 1);
          const c = rg.getBoundingClientRect();
          if (!c.width && !c.height) continue;
          chars.push({ ch: n.data[i],
                       ok: c.left >= r.left - 0.5 && c.right <= r.right + 0.5 });
        }
      }
      return chars.filter((c) => c.ok).map((c) => c.ch).join('');
    };
    // No address on the order in the car, which is the half a driver can do
    // something about: 106 of this driver's 604 cards print a merchant and no
    // address, and the dropoff button in the bar is what rescues them.
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.deducted, {
        holding: { pay: 12, minutes: 30, dropoff: null },
        stack: { pay: 16.8, minMinutes: 30, maxMinutes: 50, worst: 20.2,
                 best: 33.6, state: 'warn', sure: true, ends: null,
                 route: null } }));
    await page.waitForTimeout(250);
    out['unknown ' + panel[0]] = await page.evaluate((src) => {
      const seen = new Function('return (' + src + ')')();
      const chip = document.querySelector('#stack .ends');
      const dest = document.getElementById('dest');
      return {
        chip: chip ? (chip.textContent || '').trim() : null,
        chipWhole: seen(chip),
        chipColour: chip ? getComputedStyle(chip).color : null,
        // The range is what this row exists for and has to survive the chip.
        sumSeen: seen(document.querySelector('#stack .sum')),
        destClass: dest ? dest.className : null,
        fits: document.documentElement.scrollWidth
              <= document.documentElement.clientWidth + 1,
      };
    }, whole.toString());
    // ...and the same silence when the HELD order does have an address, so the
    // button is not asking to be pressed for something it cannot fix.
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.deducted, {
        holding: { pay: 12, minutes: 30, dropoff: 'Oak Ln, Harrowen' },
        stack: { pay: 16.8, minMinutes: 30, maxMinutes: 50, worst: 20.2,
                 best: 33.6, state: 'warn', sure: true, ends: null,
                 route: null } }));
    await page.waitForTimeout(250);
    out['known-end ' + panel[0]] = await page.evaluate(() => {
      const dest = document.getElementById('dest');
      const chip = document.querySelector('#stack .ends');
      return { destClass: dest ? dest.className : null,
               chip: chip ? (chip.textContent || '').trim() : null };
    });

    // A pair that LOSES money, which this row could not write down.
    //
    // Every other money figure on this page goes through rateText(), which puts
    // the minus in front of the dollar because "$-16" is a dash at a glance
    // from the driving seat. This row was the one that did not, and the range
    // made it worse: `'$' + lo + en-dash + hi` on two negatives is "$-16--31",
    // an en dash wedged between two minus signs. And the range came out
    // backwards, because `worst` divides the pair's money by the LONGER time -
    // which is the smaller number above zero and the larger below it.
    //
    // A real shape: two long cheap jobs with a running cost that eats them.
    await page.evaluate((r) => window.__es.push(
      Object.assign({}, r, {
        cost: 17.0, perHour: -14,
        holding: { pay: 4.0, minutes: 55.0, cost: 18.0,
                   dropoff: 'Oak Ln, Harrowen' },
        stack: { pay: 7.0, minMinutes: 55, maxMinutes: 105,
                 worst: -16.0, best: -30.55, alone: -15.3, sure: false,
                 state: 'no', ends: 'elsewhere', route: null } })),
      READINGS.deducted);
    await page.waitForTimeout(250);
    out['losing ' + panel[0]] = await page.evaluate(() => {
      const sum = document.querySelector('#stack .sum');
      return { text: sum ? (sum.textContent || '').trim() : null };
    });

    // A cheap card drawn in against a rich job in the car: the headline says
    // PASS, and the pair's range clears the target anyway, because `worst` is
    // the time-weighted mean of the two jobs and the one in the car is paying
    // $36/hr. stack() calls that `go`. The row used to paint it green — a
    // "take both" under a PASS, 30 times on the real week and 15 more under a
    // CLOSE CALL — and the colour belonged to money already being earned.
    //
    // Shaped off a real pair from that week: $3.55 / 20 min at $8.40/hr own,
    // green $27.82-40.73/hr against a hold running $36.83 alone.
    await page.evaluate((r) => window.__es.push(
      Object.assign({}, r, {
        holding: { pay: 28.74, minutes: 53, dropoff: null },
        stack: { pay: 25.0, minMinutes: 40, maxMinutes: 60, worst: 27.82,
                 best: 40.73, alone: 36.83, sure: false, state: 'go',
                 ends: null, route: null } })),
      READINGS.loss);
    await page.waitForTimeout(250);
    out['dilutive ' + panel[0]] = await page.evaluate(() => {
      const row = document.getElementById('stack');
      return { shown: !row.hidden,
               classes: [].slice.call(row.classList),
               colour: getComputedStyle(row).color,
               verdict: (document.getElementById('verdictLabel').textContent
                         || '').trim() };
    });
    // ...and ENDS ELSEWHERE still takes its own colour over a `go` pair: the
    // one claim on this row that outranks the arithmetic keeps its class.
    await page.evaluate((r) => window.__es.push(
      Object.assign({}, r, {
        holding: { pay: 28.74, minutes: 53, dropoff: 'Oak Ln, Harrowen' },
        stack: { pay: 25.0, minMinutes: 40, maxMinutes: 60, worst: 27.82,
                 best: 40.73, alone: 36.83, sure: false, state: 'go',
                 ends: 'elsewhere', route: null } })),
      READINGS.loss);
    await page.waitForTimeout(250);
    out['elsewhere ' + panel[0]] = await page.evaluate(() => {
      const row = document.getElementById('stack');
      return { classes: [].slice.call(row.classList),
               colour: getComputedStyle(row).color };
    });

    // A notice longer than any card produces today, on the smallest panel.
    //
    // The three the `uncertain` fixture stacks are 139px of prose in a 191px
    // verdict, and smaller type alone is enough for those — which would leave
    // the rule that lets the notice SHRINK doing nothing any input could show.
    // The rule is not there for today's three. It is there because notices are
    // sentences and the set of them grows: this page has added four since it
    // was written, and the verdict is a centred column, so the first one that
    // does not fit does not push the prose out of the bottom of the card, it
    // slides the headline and the verdict out of the top. That failure is
    // silent and it is on the screen with the least room to spare.
    //
    // Written straight into the element because what is being measured is the
    // stylesheet, not the sentence: any notice this long has the same shape.
    await page.evaluate(() => {
      const w = document.getElementById('warn');
      w.hidden = false;
      w.textContent = ('Distance unreadable — rate is a ceiling. ').repeat(12);
    });
    await page.waitForTimeout(200);
    out['longnote ' + panel[0]] = await page.evaluate(() => {
      const v = document.getElementById('verdict').getBoundingClientRect();
      const w = document.getElementById('warn');
      const r = w.getBoundingClientRect();
      const out = [];
      ['#verdictLabel', '.rate.big', '#warn'].forEach((sel) => {
        const e = document.querySelector(sel);
        if (!e) return;
        const b = e.getBoundingClientRect();
        if (b.height === 0) return;
        if (b.top < v.top - 0.5 || b.bottom > v.bottom + 0.5) out.push(sel);
      });
      return {
        over: out,
        // ...and the prose is reachable rather than deleted: what will not fit
        // scrolls. A notice cut with no way to see the rest would be this
        // page's own second-worst fault instead of its worst.
        //
        // Scrolled for real, not inferred from scrollHeight. A box with
        // `overflow: visible` reports a scrollHeight past its own height too —
        // it simply paints outside instead — so the arithmetic answers yes for
        // both the version that works and the version that loses the words.
        // Asking the box to move and looking at where it went cannot.
        scrolls: (() => {
          w.scrollTop = 0;
          w.scrollTop = 9999;
          const moved = w.scrollTop > 0;
          w.scrollTop = 0;
          return moved;
        })(),
        cut: Math.round(w.scrollHeight - r.height),
        fits: document.documentElement.scrollHeight
              <= document.documentElement.clientHeight + 1,
      };
    });

    // THE HELD ORDER'S OWN CARD, BACK UNDER A NEW ID (heldOwnCard in
    // server.js): the server sends it with `heldCard` and no stack, and the
    // panel shows it as the order already taken — Took reads "in car" and
    // pressing it records nothing — with a note saying it is not a new offer.
    {
      let marks = 0;
      const countMarks = (route) => { marks += 1; route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({ ok: true, holding: true }) }); };
      await page.route('**/api/offers/mark', countMarks);
      await page.evaluate((r) => window.__es.push(r),
        Object.assign({}, READINGS.deducted, {
          offer: { id: 'o-again', pay: 9.5, minutes: 20, perHour: 18,
                   heldCard: 'o-held@1' },
          holding: { pay: 9.5, minutes: 20, dropoff: null, holdId: 'o-held@1' },
          heldCard: 'o-held@1', stack: null }));
      await page.waitForTimeout(250);
      const tookNow = () => page.evaluate(() => {
        const t = document.getElementById('took');
        return { text: (t.textContent || '').trim(), on: t.classList.contains('on') };
      });
      const again = await tookNow();
      again.warn = await page.evaluate(() => {
        const w = document.getElementById('warn');
        return w.hidden ? '' : (w.textContent || '');
      });
      await page.evaluate(() => document.getElementById('took').click());
      await page.waitForTimeout(250);
      again.marks = marks;
      again.afterPress = await tookNow();
      // ...and the same card with nothing held is an ordinary offer to tick.
      await page.evaluate((r) => window.__es.push(r),
        Object.assign({}, READINGS.deducted, {
          offer: { id: 'o-again2', pay: 9.5, minutes: 20, perHour: 18,
                   heldCard: 'o-held@1' },
          holding: null, heldCard: null, stack: null }));
      await page.waitForTimeout(250);
      again.unheld = await tookNow();
      await page.unroute('**/api/offers/mark', countMarks);
      out['heldAgain ' + panel[0]] = again;
    }

    // THE PAIR LINE MUST NOT OUTLIVE THE ORDER IT IS ABOUT.
    //
    // `render()` runs on the one-second tick and repainted `showStack(r.stack)`
    // off `last` — the stored reading, whose stack was computed while an order
    // was still held. So all three of this page's own `showStack(null)` calls
    // were undone a second later: press Drop and "+ $26 to $35/hr with the one
    // you have" came back under the verdict with the Drop button beside it
    // already gone, until the next reading arrived 2.5 to 6.0 seconds later.
    //
    // server.js fixed the identical fault on the reload path — its comment at
    // /api/status describes the same screen — and `withStack` states the rule
    // this now mirrors: no hold, no pair line.
    //
    // Waited out past the tick deliberately. Checking immediately after the
    // press passes on the broken build, because the press itself clears the
    // line; the fault is what the next tick puts back.
    await page.route('**/api/delivered', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, holding: false }) }));
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.deducted, {
        holding: { pay: 12, minutes: 30, dropoff: 'Oak Ln, Harrowen' },
        stack: { pay: 16.8, minMinutes: 30, maxMinutes: 50, worst: 20.2,
                 best: 33.6, state: 'warn', sure: true, ends: 'same-town',
                 route: null } }));
    await page.waitForTimeout(250);
    const stackSeen = () => page.evaluate(() => {
      const row = document.getElementById('stack');
      return !!row && !row.hidden;
    });
    out['held ' + panel[0]] = { shown: await stackSeen() };
    await page.evaluate(() => document.getElementById('drop').click());
    await page.waitForTimeout(1600);
    out['held ' + panel[0]].afterDropAndATick = await stackSeen();

    /* --- and a dropoff scan that found nothing SAYS SO -------------------
     *
     * This was the only control on the bar that could not report its own
     * failure. The rig emitted only when it found an address, so a press that
     * found none produced no message, and the page's own timer repainted the
     * button exactly as it was — the driver tapped the address open on their
     * phone, pressed, waited, and got the same grey button whether it worked
     * or not. Took says "not saved", Drop says "Drop · failed".
     *
     * Answered from the RIG, not from a timer here, which is why this is
     * driven as a message rather than by waiting. A read that started inside
     * the window still counts and a read has been measured at 5.9s, so an
     * address can land six seconds after the window shuts: a page giving up on
     * its own clock would print "not read" and then be corrected by a green
     * address, which is a worse fault than the silence.
     */
    // Set up the one state where this button ASKS to be pressed — screening a
    // card that printed "Customer dropoff" and no address — so that "it is not
    // still asking in amber" is a check about the failure suppressing it, and
    // not about a button that was never going to ask anyway.
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.deducted, {
        offer: { id: 'o-empty', pay: 9.5, minutes: 20, perHour: 18,
                 dropoff: null, endRefused: true },
        holding: null, stack: null }));
    await page.waitForTimeout(250);
    out['destEmpty ' + panel[0]] = { wantedBefore: await page.evaluate(
      () => document.getElementById('dest').classList.contains('wanted')) };
    await page.evaluate(() => document.getElementById('dest').click());
    await page.waitForTimeout(150);
    out['destEmpty ' + panel[0]].whilePressed = await page.evaluate(
      () => document.getElementById('dest').textContent.trim());
    await page.evaluate(() => window.__es.push(
      { dropoff: { line: null, street: null, city: null, state: null,
                   zip: null, found: false, asked: true, at: 1 } }));
    await page.waitForTimeout(200);
    Object.assign(out['destEmpty ' + panel[0]], await page.evaluate(() => {
      const d = document.getElementById('dest');
      return { label: (d.textContent || '').trim(),
               failed: d.classList.contains('failed'),
               done: d.classList.contains('done'),
               wanted: d.classList.contains('wanted'),
               title: d.getAttribute('title') || '' };
    }));
    // ...and an address arriving afterwards clears it, rather than leaving a
    // failure standing over a button that has since worked.
    await page.evaluate(() => window.__es.push(
      { dropoff: { line: '12 Oak Ln, Harrowen', found: true, asked: true, at: 2 } }));
    await page.waitForTimeout(200);
    Object.assign(out['destEmpty ' + panel[0]], { after: await page.evaluate(() => {
      const d = document.getElementById('dest');
      return { failed: d.classList.contains('failed'),
               done: d.classList.contains('done') };
    }) });
    // An UNPROMPTED empty read is not the answer to a question anybody asked,
    // so it must not paint a failure over a button nobody pressed.
    await page.evaluate(() => document.getElementById('dest').click());
    await page.waitForTimeout(150);
    await page.evaluate(() => window.__es.push(
      { dropoff: { line: null, found: false, asked: false, at: 3 } }));
    await page.waitForTimeout(200);
    Object.assign(out['destEmpty ' + panel[0]], { unprompted: await page.evaluate(
      () => document.getElementById('dest').classList.contains('failed')) });
    // ...and the SAME state without the failure does go amber, which is what
    // makes the check above mean something. Holding an order whose end is
    // unknown is exactly when this button asks to be pressed, so if it were
    // not asking for some other reason, "not still asking in amber" would be
    // passing on nothing. Cleared by pressing again, which is what a driver
    // does next.
    await page.evaluate(() => document.getElementById('dest').click());
    await page.waitForTimeout(150);
    await page.evaluate(() => window.__es.push(
      { dropoff: { line: '9 Elm St, Ivyhame', found: true, asked: true, at: 9 } }));
    await page.waitForTimeout(150);
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.deducted, {
        offer: { id: 'o-fresh', pay: 9.5, minutes: 20, perHour: 18,
                 dropoff: null, endRefused: true },
        holding: { pay: 12, minutes: 30, dropoff: null }, stack: null }));
    await page.waitForTimeout(250);
    Object.assign(out['destEmpty ' + panel[0]], { wantedWhenNotFailed:
      await page.evaluate(() =>
        document.getElementById('dest').classList.contains('wanted')) });

    // ...and put the button back down before the checks below, which are about
    // a different state. The asked answer is what ends a press: destBusy is
    // cleared by an answer and by nothing else, so leaving one outstanding
    // would leave every check after this reading "⌖ reading…".
    await page.evaluate(() => window.__es.push(
      { dropoff: { line: null, found: false, asked: true, at: 4 } }));
    await page.waitForTimeout(200);

    /* --- ...and a press the order in the car REFUSED: the store's screen ----
     *
     * 17 Oct: an order held with its planner's door on record, ⌖ pressed at
     * the restaurant over Uber's navigation to the store, and the button went
     * green, "Dropoff read as <Town>, GA 90666", for an end the order was
     * never given. server.js now answers that press with the refusal and the
     * end kept (dropoffArrived), and no line. Names and streets invented. */
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.deducted, {
        holding: { pay: 11.09, minutes: 35, dropoff: '283 Quillon St NW, Pyrnel' },
        stack: null }));
    await page.waitForTimeout(200);
    await page.evaluate(() => document.getElementById('dest').click());
    await page.waitForTimeout(150);
    await page.evaluate(() => window.__es.push(
      { dropoff: { line: null, found: false, asked: true, refused: 'a pickup screen',
                   kept: '283 Quillon St NW, Pyrnel', at: 5 } }));
    await page.waitForTimeout(200);
    const destLook = () => {
      const d = document.getElementById('dest');
      return { label: (d.textContent || '').trim(),
               failed: d.classList.contains('failed'),
               done: d.classList.contains('done'),
               title: d.getAttribute('title') || '',
               aria: d.getAttribute('aria-label') || '' };
    };
    out['destStore ' + panel[0]] = { refused: await page.evaluate(destLook) };
    // ...and the customer's door arriving after it — here with no press, as
    // the navigation screen read on its own once the car leaves the store —
    // takes its place, green as ever.
    await page.evaluate(() => window.__es.push(
      { dropoff: { line: '61 Haddlecombe Ln, Pyrnel', found: true, asked: false, at: 6 } }));
    await page.waitForTimeout(200);
    out['destStore ' + panel[0]].after = await page.evaluate(destLook);
    // Back to the state the checks below start from: an answered empty press.
    await page.evaluate(() => document.getElementById('dest').click());
    await page.waitForTimeout(150);
    await page.evaluate(() => window.__es.push(
      { dropoff: { line: null, found: false, asked: true, at: 7 } }));
    await page.waitForTimeout(200);

    /* --- the same button, before the accept ------------------------------
     *
     * The driver's own words: "for doordash orders I need to tap the customer
     * drop off location to show the address when screening". They reveal the
     * address BEFORE deciding, because where a job ends is half of whether it
     * is worth taking — and the button was hidden in exactly that moment,
     * because it was built for the screen that comes after.
     *
     * Nothing held, a card on the panel, and the card printed "Customer
     * dropoff": that is the state, and it is the only one where pressing this
     * changes anything. */
    const barShape = () => {
      const bar = document.querySelector('.bottombar');
      const on = [].slice.call(bar.children)
        .filter((b) => !b.hidden && getComputedStyle(b).display !== 'none');
      const r = bar.getBoundingClientRect();
      // A label that does not fit its own button. The bar is a grid of equal
      // columns, so this is what "seven buttons" actually costs — and it costs
      // it on the panel the driver reads while the car is moving.
      const clipped = on.filter((b) => b.scrollWidth > b.clientWidth + 1);
      return { count: on.length,
               labels: on.map((b) => (b.textContent || '').trim()),
               clipped: clipped.map((b) => (b.textContent || '').trim()),
               wide: r.right > document.documentElement.clientWidth + 1 };
    };
    // Put the held order down first, so this is genuinely the no-order case.
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.deducted, { holding: null, stack: null,
                                             dropoff: null, endRefused: true }));
    await page.evaluate((r) => window.__es.push(r),
      { offer: { id: 'o-screen', pay: 8.04, minutes: 23, perHour: 14.71,
                 dropoff: null, endRefused: true }, at: 3 });
    await page.waitForTimeout(250);
    out['screening ' + panel[0]] = await page.evaluate((shape) => {
      const dest = document.getElementById('dest');
      const bar = new Function('return (' + shape + ')')();
      return { hidden: dest.hidden, cls: dest.className,
               title: dest.title, bar: bar() };
    }, barShape.toString());

    // ...but not on a card this panel is telling the driver to PASS. 400 of
    // the 457 cards on the real week that lit this ask were rated `no`, and
    // none of the 400 was ticked as taken. The state is the card's own, off
    // the offer line — the reading sent just before it says ACCEPT, so a
    // gate that read the latest reading instead would ask here.
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.divides, { holding: null, stack: null }));
    await page.evaluate((r) => window.__es.push(r),
      { offer: { id: 'o-pass', pay: 3.55, minutes: 20, perHour: 8.40,
                 dropoff: null, endRefused: true, state: 'no' }, at: 3 });
    await page.waitForTimeout(250);
    out['screening-pass ' + panel[0]] = await page.evaluate(() => {
      const dest = document.getElementById('dest');
      return { hidden: dest.hidden, cls: dest.className, title: dest.title };
    });
    // ...and the same card rated go does ask, so the check above is about
    // the verdict and not about a button that had stopped asking for
    // everything. Behind a PASS reading this time, the other way round.
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.deducted, { holding: null, stack: null }));
    await page.evaluate((r) => window.__es.push(r),
      { offer: { id: 'o-go', pay: 14.25, minutes: 23, perHour: 30.0,
                 dropoff: null, endRefused: true, state: 'go' }, at: 3 });
    await page.waitForTimeout(250);
    out['screening-go ' + panel[0]] = await page.evaluate(() => {
      const dest = document.getElementById('dest');
      return { hidden: dest.hidden, cls: dest.className };
    });

    // ...and a card the reader simply got nothing off. The button still shows
    // — reading the dropoff is still worth doing — but it must not ASK to be
    // pressed, because there is nothing on the card saying an address exists.
    await page.evaluate((r) => window.__es.push(r),
      { offer: { id: 'o-quiet', pay: 8.04, minutes: 23, perHour: 14.71,
                 dropoff: null, endRefused: false }, at: 4 });
    await page.waitForTimeout(250);
    out['screening-quiet ' + panel[0]] = await page.evaluate(() => {
      const dest = document.getElementById('dest');
      return { hidden: dest.hidden, cls: dest.className };
    });

    // ...and a card that has aged off the screen. `onRecord` is deliberately
    // never cleared — the Took button names an offer whose card has gone — so
    // without a clock on it this button would sit lit for the rest of the
    // shift after one card with no destination, over a card the driver cannot
    // see and a phone showing something else entirely.
    //
    // Sent as a replay with an age on it rather than waited out: sixteen
    // seconds per panel is a minute and a half of the suite's budget to prove
    // one `<=`.
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.deducted, { replay: true, ageMs: 30000,
                                             holding: null, stack: null }));
    await page.waitForTimeout(250);
    out['screening-stale ' + panel[0]] = await page.evaluate(() => ({
      hidden: document.getElementById('dest').hidden,
      parked: getComputedStyle(document.querySelector('.parked')).display,
    }));
    // ...and back, so what follows is not measuring a stale page.
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.deducted, { holding: null, stack: null,
                                             dropoff: null, endRefused: true }));
    await page.waitForTimeout(250);

    // ...and a card that DID name where it goes. Nothing to reveal, so
    // nothing to offer: a control for a state you are not in is a control
    // that teaches people to ignore the bar.
    await page.evaluate((r) => window.__es.push(r),
      { offer: { id: 'o-known', pay: 8.04, minutes: 23, perHour: 14.71,
                 dropoff: 'Oak Ln, Harrowen', endRefused: false }, at: 5 });
    await page.waitForTimeout(250);
    out['screening-known ' + panel[0]] = await page.evaluate(() =>
      document.getElementById('dest').hidden);

    await page.close();
    await ctx.close();
  }

  // --- figures that round across a width or onto zero ---------------------
  stage = 'figures that round across a width or onto zero';
  //
  // rateText asked whether a rate was wide BEFORE rounding it, so 99.96 came
  // out "$100.0", six places against RATE_CHARS, and the headline shrank a
  // step for that one reading. And the pair row's ends took their sign from
  // the unrounded number: a worst end of -$0.40 printed "-$0", a minus on a
  // zero. The long form at 800x480; the short one (compactRange) at 1024x600.
  for (const panel of [['800x480', 800, 480], ['1024x600', 1024, 600]]) {
    const ctx = await browser.newContext({
      viewport: { width: panel[1], height: panel[2] }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});
    await page.evaluate((r) => window.__es.push(
      Object.assign({}, r, {
        perHour: 99.96, grossPerHour: 99.96,
        holding: { pay: 12, minutes: 30, dropoff: 'Oak Ln, Harrowen' },
        stack: { pay: 16.8, minMinutes: 30, maxMinutes: 50, worst: -0.4,
                 best: 12.2, state: 'warn', sure: true, ends: null,
                 route: null } })),
      READINGS.deducted);
    await page.waitForTimeout(250);
    out['rounding ' + panel[0]] = await page.evaluate(() => {
      const h = document.getElementById('perHour');
      const r = document.querySelector('#stack .range');
      return { rate: (h.textContent || '').trim(),
               chars: h.style.getPropertyValue('--chars'),
               range: r ? (r.textContent || '').trim() : null };
    });
    await page.close();
    await ctx.close();
  }

  // --- the offer on record after the stream comes back --------------------
  stage = 'the offer on record after the stream comes back';
  //
  // /api/events replays the last READING on a reconnect, never the offer, and
  // the panel asked /api/status for the offer once, at load. So a card
  // recorded and gone while the stream was down (a server restart) left the
  // button naming the card before it, and a press ticked that one's row.
  {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    let statusOffer = { id: 'rc-a', pay: 9.8, minutes: 20, perHour: 29.4, accepted: false };
    await page.route('**/api/status', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ status: 'scanning', offer: statusOffer, offerAgeMs: 30000 }) }));
    await page.route('**/api/offers/mark', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, holding: false }) }));
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(300);
    const took = () => page.evaluate(() => {
      const t = document.getElementById('took');
      return { text: (t.textContent || '').trim(), pressed: t.getAttribute('aria-pressed') };
    });
    const reconnect = () => page.evaluate(() => {
      const es = window.__es;
      if (es.onerror) es.onerror();
      if (es.onopen) es.onopen();
    });
    out.reconnect = {};
    // The first open is the load's own: nothing asked again.
    await page.evaluate(() => { if (window.__es.onopen) window.__es.onopen(); });
    out.reconnect.atLoad = await took();
    // Card B recorded and gone while the stream was down. The timers set
    // meanwhile are watched for shiftSoon's SHIFT_SOON_MS (5000), the status
    // row's catch-up the stream's own new card asks for.
    await page.evaluate(() => {
      window.__soon = [];
      const st = window.setTimeout;
      window.setTimeout = function (f, ms) {
        window.__soon.push(ms);
        return st.apply(this, arguments);
      };
    });
    statusOffer = { id: 'rc-b', pay: 14.2, minutes: 25, perHour: 34.1, accepted: false };
    await reconnect();
    await page.waitForTimeout(300);
    out.reconnect.after = await took();
    out.reconnect.shiftSoon = await page.evaluate(() => window.__soon.indexOf(5000) !== -1);
    // Marked here, then another reconnect over the same card: the mark stays.
    out.reconnect.pressed = await page.click('#took', { timeout: 3000 }).then(() => true,
                                                                              () => false);
    await page.waitForTimeout(300);
    out.reconnect.marked = await took();
    await reconnect();
    await page.waitForTimeout(300);
    out.reconnect.sameCard = await took();
    await page.close();
    await ctx.close();
  }

  // --- a rate the rig could not cost, and one that cannot be true ----------
  stage = 'a rate the rig could not cost, and one that cannot be true';
  //
  // Two states a driver has to be able to tell apart at a glance from the
  // driving seat. The first is a real offer whose running cost could not be
  // taken off, so the number on the panel is a ceiling: it may clear the target
  // or be nowhere near it. The second is a reading that cannot be true at all.
  {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});

    // A rate that cleared the target on a distance nobody could use.
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.uncertain, { state: 'warn', perHour: 27.24,
                                              grossPerHour: 27.24 }));
    await page.waitForTimeout(200);
    out.ceiling = {
      label: await page.evaluate(LOOK, '#verdictLabel'),
      warn: await page.evaluate(LOOK, '#warn'),
      rate: await page.evaluate(LOOK, '#perHour'),
    };

    // ...and one that cannot be true. $136 over ten minutes.
    await page.evaluate((r) => window.__es.push(r), READINGS.impossible);
    await page.waitForTimeout(200);
    out.impossible = {
      label: await page.evaluate(LOOK, '#verdictLabel'),
      rate: await page.evaluate(LOOK, '#perHour'),
      pay: await page.evaluate(LOOK, '#vPay'),
    };

    // A rate below zero, which is the one case where HOW a number is written
    // decides whether it is read as a loss or a gain.
    await page.evaluate((r) => window.__es.push(r), READINGS.loss);
    await page.waitForTimeout(200);
    out.loss = await page.evaluate(() => ({
      rate: (document.querySelector('#perHour') || {}).textContent || '',
      // Every figure on the glass at once, so a "$-" anywhere is caught
      // wherever it is written rather than only where it was looked for.
      //
      // Walked as text NODES, skipping script and style: body.textContent
      // includes the page's own inline source, and this page's source contains
      // the string "$-10.6" inside the comment explaining why it must never
      // render one. The first version of this check failed on that comment,
      // which is the check measuring the wrong thing rather than the page
      // being wrong.
      body: (function () {
        var walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
          acceptNode: function (n) {
            var tag = n.parentNode && n.parentNode.nodeName;
            return (tag === 'SCRIPT' || tag === 'STYLE')
              ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
          }
        });
        var out = [], node;
        while ((node = walk.nextNode())) out.push(node.nodeValue);
        return out.join(' ').replace(/\s+/g, ' ');
      })(),
    }));

    // ...and the third kind, where no figure is wrong and the reading is
    // nonetheless not the offer: the card printed two legs and only one of
    // them was timed.
    await page.evaluate((r) => window.__es.push(r), READINGS.untimed);
    await page.waitForTimeout(200);
    out.untimed = {
      label: await page.evaluate(LOOK, '#verdictLabel'),
      rate: await page.evaluate(LOOK, '#perHour'),
      pay: await page.evaluate(LOOK, '#vPay'),
      min: await page.evaluate(LOOK, '#vMin'),
      warn: await page.evaluate(LOOK, '#warn'),
    };
    await page.close();
    await ctx.close();
  }

  // --- the shift line's median, and whether its figure survives the hat ----
  stage = "the shift line's median, and whether its figure survives the hat";
  //
  // The label went from "median" to "typical offer" because a bare "median"
  // sitting one separator after "✓ 10 for $140 net" reads as the rate of
  // those ten jobs, and it is the median of every offer READ — 935 of the real
  // week's 1,166 were a PASS, so it ran 1.5x to 2.3x under the driver's own
  // rate on all five driving days.
  //
  // Six characters longer, on a line this page ellipsises from the tail and
  // already measured as not fitting: 392px of text in 223px on the 480px hat.
  // So the question is not what `textContent` says — that holds the whole
  // string whether it is painted or not — it is whether the DIGITS reach the
  // glass. A mislabelled number swapped for no number is the second fault
  // class, not a fix, so this walks the text node and asks the range itself.
  {
    const ctx = await browser.newContext({
      viewport: { width: 480, height: 320 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      // The widest real shape: four figures, two-digit everything, a negative
      // median (which costs a character) and a set-aside to push the tail out.
      body: JSON.stringify({ offers: 435, counted: 428, setAside: 7, took: 10,
                             median: -17, earned: 140.5, earnedCost: 31.0,
                             beforeClock: 0, unreadable: null, rolled: false,
                             clockSet: true }),
    }));
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction("window.__es !== undefined", null,
                               { timeout: 10000 }).catch(() => {});
    await page.waitForFunction(
      "(document.getElementById('shift') || {}).textContent || '' ? "
      + "/\\/hr/.test(document.getElementById('shift').textContent) : false",
      null, { timeout: 8000 }).catch(() => {});
    out.hatShift = await page.evaluate(() => {
      const s = document.getElementById('shift');
      if (!s) return { there: false };
      const text = (s.textContent || '');
      const box = s.getBoundingClientRect();
      // The digits of the median, not the word before them. Found by walking
      // the one text node this element holds and ranging over the run.
      // Wording-INDEPENDENT on purpose. Anchored to " an offer" first, and a
      // mutation that changed the label made this measurement skip instead of
      // fail — a guarded assertion that disappears quietly, which is the fault
      // it is here to catch. There is exactly one "/hr" on this line (asserted
      // above), so the rate finds itself whatever is written beside it.
      const m = /(-?\$\d+\/hr)/.exec(text);
      let figure = null;
      if (m) {
        const node = (function find(n) {
          if (n.nodeType === 3 && n.nodeValue.indexOf(m[1]) >= 0) return n;
          for (var i = 0; i < n.childNodes.length; i++) {
            var r = find(n.childNodes[i]);
            if (r) return r;
          }
          return null;
        })(s);
        if (node) {
          const at = node.nodeValue.indexOf(m[1]);
          const rg = document.createRange();
          rg.setStart(node, at);
          rg.setEnd(node, at + m[1].length);
          const r = rg.getBoundingClientRect();
          // Inside the element's own painted box, with a pixel of slack for
          // subpixel layout. `right` is the one that matters: this line is
          // clipped on the right and nowhere else.
          figure = { text: m[1], right: Math.round(r.right),
                     edge: Math.round(box.right),
                     onGlass: r.width > 0 && r.right <= box.right + 1 };
        }
      }
      return { there: true, text: text.trim(), figure: figure, title: s.title,
               clipped: s.scrollWidth > s.clientWidth + 1,
               fits: document.documentElement.scrollWidth
                     <= document.documentElement.clientWidth + 1 };
    });
    await page.close();
    await ctx.close();
  }

  // --- the $/mi beside the pay and the miles -------------------------------
  stage = 'the $/mi beside the pay and the miles';
  //
  // The fourth submetric. The row's rule is that it matches the phone, and
  // this figure did not: it was the reading's `perMile`, which is net of the
  // running cost, so $14.00 over 7.0 mi printed $1.70 between two boxes that
  // divide to $2.00. The driver wanted it raw for a reason the rest of the
  // panel cannot cover — "some apps have very bad time estimates but the $/mi
  // could be used to judge it as well" — and an optimistic time raises no
  // doubt at all, so on exactly those cards $/hr is wrong and this is right.
  {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});

    await page.evaluate((r) => window.__es.push(r), READINGS.divides);
    await page.waitForTimeout(200);
    out.permile = {
      value: await page.evaluate(LOOK, '#vPerMile'),
      label: await page.evaluate(LOOK, '#lPerMile'),
      pay: await page.evaluate(LOOK, '#vPay'),
      mile: await page.evaluate(LOOK, '#vMile'),
    };

    // The same card, its payout read off a card found above the drawn card
    // box, then the box's own read of it, then a line with no verdict: the
    // payout's label says which, and goes back to "pay" when it is not.
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.divides, { cropFrom: 'found' }));
    await page.waitForTimeout(200);
    out.foundPay = { found: await page.evaluate(LOOK, '#lPay') };
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.divides, { cropFrom: 'drawn' }));
    await page.waitForTimeout(200);
    out.foundPay.drawn = await page.evaluate(LOOK, '#lPay');
    await page.evaluate((r) => window.__es.push(r),
      Object.assign({}, READINGS.divides, { cropFrom: 'found' }));
    await page.waitForTimeout(200);
    await page.evaluate(() => window.__es.push({ ready: false, state: 'empty', track: null,
                                                  places: [], text: '', cropFrom: 'drawn' }));
    await page.waitForTimeout(200);
    out.foundPay.after = await page.evaluate(LOOK, '#lPay');
    await page.evaluate((r) => window.__es.push(r), READINGS.divides);
    await page.waitForTimeout(200);

    // A distance the reader itself does not trust. `perMile` is null there for
    // the same reason, and dividing by the number anyway would put a confident
    // rate on the glass with nothing behind it.
    await page.evaluate((r) => window.__es.push(r), READINGS.uncertain);
    await page.waitForTimeout(200);
    out.permileUncertain = await page.evaluate(LOOK, '#vPerMile');

    // ...and a card with no distance at all. A delivery card states a deadline
    // and no route, which is the whole DoorDash half of a shift, and `miles`
    // arrives null — the same clause that would refuse a zero.
    await page.evaluate((r) => window.__es.push(r), READINGS.deadline);
    await page.waitForTimeout(200);
    out.permileNoMiles = await page.evaluate(LOOK, '#vPerMile');

    // Each of the six doubts in turn, off the same card that divides to $2.00,
    // so the only thing changing between them is which figure the reader says
    // it cannot believe. Five of them take the pay or the distance with them;
    // `time` is the one that leaves both standing.
    out.permileDoubt = {};
    for (const why of ['pay', 'time', 'rate', 'speed', 'leg', 'screen']) {
      await page.evaluate((r) => window.__es.push(r),
        Object.assign({}, READINGS.divides, { state: 'doubt', doubt: why }));
      await page.waitForTimeout(160);
      out.permileDoubt[why] = await page.evaluate(LOOK, '#vPerMile');
      out.rawhrDoubt = out.rawhrDoubt || {};
      out.rawhrDoubt[why] = await page.evaluate(LOOK, '#vRawHr');
    }
    // ...and the raw $/hr of the same card, and of one with no minutes.
    await page.evaluate((r) => window.__es.push(r), READINGS.divides);
    await page.waitForTimeout(160);
    out.rawhr = { value: await page.evaluate(LOOK, '#vRawHr'),
                  label: await page.evaluate(LOOK, '#lRawHr'),
                  line: await page.evaluate(LOOK, '.working .rawline') };

    await page.close();
    await ctx.close();
  }


  // --- the raw $/hr and $/mi, on every card, at 1024x600 --------------------
  stage = 'the raw $/hr and $/mi on every card';
  //
  // The owner, Nov 2026: "ensure that the essential raw $/hr and $/mile
  // numbers always show clearly when scanning the cards". So on the rig's own
  // 1024x600 panel, in the phone layout, each kind of card is drawn and the
  // two figures measured: what they say, their size and their labels', their
  // contrast on the card's own fill, and where they are — the same line on
  // every card, so the eye finds them where it found them on the last one.
  // Night is the sun's (showNight): the page clock after dusk and a fix.
  // The same readings go to lite's card, whose $/mi has to match.
  {
    const CARDS = [
      ['accept', READINGS.divides, {}],
      ['close', Object.assign({}, READINGS.divides, { state: 'warn', perHour: 19.6 }), {}],
      ['pass', READINGS.loss, {}],
      ['doordash', READINGS.deadline, {}],
      ['notices', READINGS.uncertain, { tooBright: true }],
      ['stacked', Object.assign({}, READINGS.divides, { state: 'warn', perHour: 19.6,
         holding: { pay: 28.08, minutes: 40, holdId: 'h-fig@1', dropoff: '48 Example Dr',
                    card: null, endPinned: true, endWhy: null, arrived: false },
         stack: { pay: 42.08, minMinutes: 40, maxMinutes: 62, worst: 21.4, best: 33.1,
                  state: 'warn', sure: true, uncosted: false, ends: 'same-town',
                  route: 'https://www.google.com/maps/dir/?api=1&origin=A&destination=B' } }), {}],
      ['moving', READINGS.divides, { moving: true }],
      ['night', READINGS.divides, { night: true }],
      ['checkpay', Object.assign({}, READINGS.impossible, { doubt: 'pay' }), {}],
      // ...and since the card is half the panel (Nov 2026), the pair and the
      // notices moving too, and a card beside the scene picture (aiming),
      // which gives the card the same box.
      ['stackedmoving', null, { moving: true, like: 'stacked' }],
      ['noticesmoving', Object.assign({}, READINGS.uncertain, {
         places: ['Birch Market (88 Juniper Way)', 'Sycamore Ridge Dr, Tellmoor'] }),
       { tooBright: true, moving: true }],
      ['scene', READINGS.divides, { scene: true }],
      ['untimed', READINGS.untimed, {}],
      ['nominutes', Object.assign({}, READINGS.divides, { minutes: null, cardMinutes: null,
                                                         billedMinutes: null }), {}],
      // ...and the card's format of Nov 2026 (the owner's five from the
      // evening's screenshots): the target beside the word, the Boost+ on
      // the working line, the pickup and the dropoff a line each, a long one
      // of each so both are cut, each in its own line; the unsettled CLOSE
      // CALL, whose word leaves the target no room; a ride's two legs; and
      // DoorDash's two stores and a town, the frames' union, with Peak Pay.
      ['boostcard', Object.assign({}, READINGS.divides, { target: 25, band: 15, boost: 2.93,
         places: ['Pretend Wok Asian Kitchen (Example Midtown/Make Tech Square)',
                  'Heron Church Dr NW & Willow Bend Ct NW, Make Town, Pretend County'] }), {}],
      ['closetarget', Object.assign({}, READINGS.divides, { state: 'warn', perHour: 19.6,
         locked: false, target: 25, band: 15,
         places: ['Quill Pkwy NW, Make Town', 'Larkspur Rd, Other Town'] }), {}],
      ['twoleg', Object.assign({}, READINGS.divides, { legs: 2, target: 25, band: 15, boost: 2.39,
         places: ['Osprey Ct & Brindle St NE, Make Town', 'Fern Ave SE & Hollow Oak Pkwy, Other Town'] }),
       { moving: true }],
      ['ddstops', Object.assign({}, READINGS.deadline, { target: 25, band: 15, boost: 2.0,
         app: 'doordash',
         places: ['Lark Owl Pizza (Example Plaza)', 'Make-Believe Noodles (Quill St)', 'Other Town'] }),
       { tooBright: true }],
    ];
    const FIX = { lat: 33.95, lon: -44.55, gpsAge: 0.4, gpsErr: 12.0, gpsMode: 3, gpsOk: true,
                  gpsWhy: null, freshFor: 19.6, speed: 0.0, driving: false, drivingFor: 0.0 };
    const FIGS = () => {
      const L = (css) => {
        const p = css.match(/rgba?\(([^)]+)\)/)[1].split(',').map(Number);
        const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
        return 0.2126 * f(p[0]) + 0.7152 * f(p[1]) + 0.0722 * f(p[2]);
      };
      const v = document.getElementById('verdict');
      const fill = getComputedStyle(v).backgroundColor;
      const one = (id) => {
        const e = document.getElementById(id);
        const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
        const a = L(cs.color), b = L(fill);
        return { text: e.innerText.trim(), font: parseFloat(cs.fontSize),
                 cr: (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05),
                 color: cs.color, top: Math.round(r.top),
                 shown: r.width > 0 && r.height > 0 && cs.visibility !== 'hidden'
                        && r.top >= v.getBoundingClientRect().top
                        && r.bottom <= v.getBoundingClientRect().bottom + 0.5 };
      };
      const out = {};
      ['vRawHr', 'lRawHr', 'vPerMile', 'lPerMile', 'vPay', 'lPay', 'working'].forEach((id) => { out[id] = one(id); });
      out.label = document.getElementById('verdictLabel').textContent.trim();
      out.cls = v.className;
      out.night = document.documentElement.classList.contains('night');
      out.moving = document.querySelector('.live').classList.contains('moving');
      out.verdictColor = getComputedStyle(document.getElementById('verdictLabel')).color;
      out.headline = parseFloat(getComputedStyle(document.getElementById('perHour')).fontSize);
      out.chars = document.getElementById('perHour').style.getPropertyValue('--chars');
      // The card's box and the picture's, the rows' lines, and the word's
      // size: where each is, so every offer card can be held to one layout.
      const vr = v.getBoundingClientRect();
      out.card = { left: Math.round(vr.left), width: Math.round(vr.width),
                   top: Math.round(vr.top), bottom: Math.round(vr.bottom) };
      const pic = document.getElementById('viewWrap').getBoundingClientRect();
      out.pic = { left: Math.round(pic.left), width: Math.round(pic.width) };
      out.phone = document.body.classList.contains('phoneview');
      ['vMin', 'vMile', 'places', 'stack', 'warn'].forEach((id) => { out[id] = one(id); });
      out.labelFont = parseFloat(getComputedStyle(document.getElementById('verdictLabel')).fontSize);
      out.headlineTop = Math.round(document.querySelector('.rate.big').getBoundingClientRect().top);
      // Everything drawn in the card inside its border.
      out.spill = [].slice.call(v.querySelectorAll('*')).filter((e) => {
        const cs = getComputedStyle(e), r = e.getBoundingClientRect();
        if (cs.display === 'none' || cs.visibility === 'hidden' || !r.width || !r.height) return false;
        if (e.closest('[hidden]') || e.closest('#warn')) return false;
        return r.top < vr.top + 1.5 || r.bottom > vr.bottom - 1.5 || r.left < vr.left + 1.5
               || r.right > vr.right - 1.5;
      }).map((e) => e.id || e.className);
      // ...the notice's chips that are drawn inside it, and its fold.
      const w = document.getElementById('warn');
      const wr = w.getBoundingClientRect();
      out.chips = [].slice.call(w.querySelectorAll('.chip')).map((c) => {
        const r = c.getBoundingClientRect();
        return { text: c.textContent, inside: r.top >= wr.top - 0.5 && r.bottom <= wr.bottom + 0.5
                                              && r.bottom <= vr.bottom - 2 + 0.5 };
      });
      out.warnTitle = w.title;
      const st = document.getElementById('stack');
      out.stackText = st.hidden ? null : st.innerText.replace(/\s+/g, ' ').trim();
      out.stackTitle = st.title;
      // The target beside the word (#verdictLabel::after), its size and
      // contrast on the fill, and the word's line whole with it.
      const lab = document.getElementById('verdictLabel');
      const after = getComputedStyle(lab, '::after');
      out.target = after.content && after.content !== 'none' ? after.content.replace(/^"|"$/g, '') : null;
      out.targetFont = parseFloat(after.fontSize);
      out.targetCr = (() => { const a = L(after.color), b = L(fill);
                              return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); })();
      out.labelWhole = lab.scrollWidth <= lab.clientWidth + 1;
      out.labelTop = Math.round(lab.getBoundingClientRect().top);
      // The boost on the working line, and the line one row.
      const bo = document.querySelector('#working .boost');
      out.boost = bo && !bo.hidden && bo.getBoundingClientRect().width > 0
        ? bo.textContent.replace(/^\s*\u00b7\s*/, '').trim() : null;
      out.workingRows = Math.round(document.getElementById('working').getBoundingClientRect().height
        / parseFloat(getComputedStyle(document.getElementById('working')).lineHeight || '0') || 0);
      out.workingHeight = Math.round(document.getElementById('working').getBoundingClientRect().height);
      // The ends: each its own line, its top, and whether it is cut inside
      // that line (and only there).
      const pl = document.getElementById('places');
      out.ends = pl.hidden ? [] : [].slice.call(pl.querySelectorAll('.end')).map((e) => {
        const r = e.getBoundingClientRect();
        return { text: e.textContent, top: Math.round(r.top), cut: e.scrollWidth > e.clientWidth + 1,
                 inside: r.left >= vr.left && r.right <= vr.right + 0.5 };
      });
      out.placesRows = pl.hidden ? 0 : Math.round(pl.getBoundingClientRect().height
        / parseFloat(getComputedStyle(pl).lineHeight));
      out.placesBottom = pl.hidden ? null : Math.round(pl.getBoundingClientRect().bottom);
      out.warnTop = w.hidden ? null : Math.round(wr.top);
      // The line under the card: the reading's age, and nothing of the read.
      out.detail = document.getElementById('detail').innerText.replace(/\s+/g, ' ').trim();
      return out;
    };
    out.rawFigs = {};
    for (const [key, reading0, how] of CARDS) {
      const reading = reading0 || CARDS.filter((c) => c[0] === how.like)[0][1];
      const ctx = await browser.newContext({ viewport: { width: 1024, height: 600 },
                                             deviceScaleFactor: 1, timezoneId: 'America/New_York' });
      const page = await ctx.newPage();
      await page.clock.install({ time: new Date(how.night ? '2026-11-15T21:30:00-05:00'
                                                          : '2026-11-15T12:30:00-05:00') });
      await page.clock.resume();
      await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
      if (how.scene) {
        await page.addInitScript(() => { try { localStorage.setItem('uberscan.liveView', 'scene'); } catch (e) {} });
        if (FRAMES.landscape) await page.route('**/api/frame.*', (route) => route.fulfill({
          status: 200, contentType: 'image/jpeg', body: Buffer.from(FRAMES.landscape, 'base64') }));
      } else {
        await phoneFrame(page);
      }
      await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
      await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
      await framed(page);
      const fix = Object.assign({}, FIX, how.moving ? { speed: 13.4, driving: true, drivingFor: 9.6 } : {});
      await page.evaluate((m) => window.__es.push(m), { phase: 'scanning', message: '' });
      await page.evaluate((m) => window.__es.push(m), { alive: true, at: Date.now(),
        tooBright: !!how.tooBright, tooDim: false, gps: { state: 'ok', ageSeconds: 0.4, fix } });
      if (reading.holding) await page.evaluate((m) => window.__es.push(m), { holding: reading.holding });
      await page.evaluate((r) => window.__es.push(r), reading);
      await page.waitForTimeout(250);
      await page.evaluate((m) => window.__es.push(m), { alive: true, at: Date.now(),
        tooBright: !!how.tooBright, tooDim: false, gps: { state: 'ok', ageSeconds: 0.4, fix } });
      await page.waitForTimeout(250);
      out.rawFigs[key] = await page.evaluate(FIGS);
      // ...and where the read diagnostics went: the "…" sheet's line for the
      // offer, a press away.
      if (key === 'boostcard') {
        await page.click('#more', { force: true }).catch(() => {});
        await page.waitForTimeout(150);
        out.rawFigs[key].sheet = await page.evaluate(() => [].slice.call(
          document.querySelectorAll('#moreSheet > div')).map((d) => [d.className, d.textContent]));
      }
      await page.close();
      // ...and lite's card, given the same reading.
      if (['accept', 'pass', 'doordash', 'checkpay', 'notices'].includes(key)) {
        const lp = await ctx.newPage();
        await lp.route('**/api/status', (r) => r.fulfill({ contentType: 'application/json',
          body: JSON.stringify({ scanner: { enabled: true, running: true } }) }));
        await lp.goto(base + '/lite/lite.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
        await lp.waitForFunction(() => window.__lite, null, { timeout: 10000 }).catch(() => {});
        await lp.evaluate((m) => window.__lite.take(m), reading);
        out.rawFigs[key].lite = await lp.evaluate(() => ({
          pmi: document.getElementById('pmi').textContent.trim(),
          lPmi: document.getElementById('lPmi').textContent.trim(),
          rawhr: document.getElementById('rawhr').textContent.trim(),
          lRawhr: document.getElementById('lRawhr').textContent.trim(),
          word: document.getElementById('word').textContent.trim() }));
        await lp.close();
      }
      await ctx.close();
    }
    // CHECK THE PHONE on lite too, for the card whose pay the box cut off.
    {
      const ctx = await browser.newContext({ viewport: { width: 1024, height: 600 } });
      const lp = await ctx.newPage();
      await lp.route('**/api/status', (r) => r.fulfill({ contentType: 'application/json',
        body: JSON.stringify({ scanner: { enabled: true, running: true } }) }));
      await lp.goto(base + '/lite/lite.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
      await lp.waitForFunction(() => window.__lite, null, { timeout: 10000 }).catch(() => {});
      out.litePhone = {};
      for (const key of ['cutpaynow', 'notime', 'clipped', 'zone', 'map', 'nav', 'blank']) {
        await lp.evaluate((m) => window.__lite.take(m), READINGS[key]);
        out.litePhone[key] = await lp.evaluate(() => ({
          word: document.getElementById('word').textContent.trim(),
          why: document.getElementById('target').textContent.trim(),
          cls: document.getElementById('card').className }));
      }
      await ctx.close();
    }
  }

  // --- no ⟳ Re-find, and nothing left of it on the glass -------------------
  stage = 'no Re-find, and nothing left of it on the glass';
  //
  // Re-find was taken off the bar at the owner's request: pressed with a box
  // drawn it threw the boxes away and went back to finding the screen by
  // itself, which on their mount finds the map. ▣ Set box is the way to fix
  // the boxes. What is measured here is that the control is gone, and that a
  // beat from a scanner one version behind — which may still carry the
  // refusal sentence it used to send — puts nothing about re-finding on the
  // glass: there is no button for it to be an answer to.
  {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});
    await page.evaluate(() => window.__es.push(
      { phase: 'scanning', message: '' }));
    await page.evaluate(() => window.__es.push(
      { alive: true, at: Date.now(), tooBright: false, tooDim: false,
        refindRefused: 'Re-find found no screen — the box you drew is still '
                       + 'in use.' }));
    await page.waitForTimeout(200);
    out.refind = {
      button: await page.evaluate(() => !!document.getElementById('reset')),
      labels: await page.evaluate(() => [].slice.call(
        document.querySelectorAll('.bottombar > *')).map(
        (e) => (e.textContent || '').trim())),
      warn: await page.evaluate(LOOK, '#warn'),
    };

    // --- and the journal refusing to take writes --------------------------
    //
    // The same channel, on the same page, for the failure that costs the most:
    // the readings go on arriving perfect while nothing behind them is kept.
    // Both branches again, because a dead journal is just as dead between
    // offers as during one — and between offers is where this rig spends most
    // of its time.
    const DEAD = 'Offers are NOT being saved: [Errno 30] Read-only file system';
    // Back to the no-reading branch first, and the way back is a reading that
    // is not ready — render() branches on `last.ready`, so a phase message on
    // its own leaves the page exactly where it was. The two branches build
    // their notices separately, and measuring both from a reading measured the
    // same one twice: it let a version through with the notice missing from
    // the between-offers branch entirely, which is where this rig spends most
    // of its time.
    //
    // A reading with nothing on it, as the rig sends between offers. This was
    // the card above with `ready` taken off, which kept its $8.00 and 22
    // minutes — a shape rate() gives only when a `pad` of -22 or less cancels
    // those 22 minutes, since a stated duration is never counted down — and
    // the line under the verdict now says what a reading with no verdict did
    // read, so it said "pay, no time" instead of the between-offers words the
    // check below looks for.
    await page.evaluate((r) => window.__es.push(
      Object.assign({}, r, { ready: false, state: 'empty', perHour: null,
                             pay: null, minutes: null, cardMinutes: null,
                             miles: null, places: [], pickup: null, dropoff: null })),
      READINGS.deducted);
    await page.evaluate(() => window.__es.push(
      { phase: 'scanning', message: '' }));
    await page.evaluate((m) => window.__es.push(
      { alive: true, at: Date.now(), tooBright: true, tooDim: false,
        notSaving: m }), DEAD);
    await page.waitForTimeout(200);
    out.dead = { noReading: await page.evaluate(LOOK, '#warn'),
                 // The line that proves which branch drew this. Without it the
                 // notice check above passes on a page still showing the last
                 // offer, and the between-offers branch goes unmeasured.
                 noReadingDetail: await page.evaluate(LOOK, '#detail') };
    await page.evaluate((r) => window.__es.push(r), READINGS.deducted);
    await page.waitForTimeout(200);
    out.dead.onReading = await page.evaluate(LOOK, '#warn');
    await page.evaluate(() => window.__es.push(
      { alive: true, at: Date.now(), tooBright: false, tooDim: false,
        notSaving: null }));
    await page.evaluate((r) => window.__es.push(r), READINGS.deducted);
    await page.waitForTimeout(200);
    out.dead.cleared = await page.evaluate(LOOK, '#warn');

    // The setup narration, sent as the rig really sends it. autopilot.py's
    // last word before it execs into the scanner is
    // {phase:'scanning', message:'starting scanner'}, and scan_pi.py emits no
    // phase at all — so `phase` was stuck on that message for the whole shift
    // and the between-offers branch appended it to the notice strip every
    // time. Every existing check here pushed message:'' and so could not see
    // it.
    await page.evaluate(() => window.__es.push(
      { phase: 'scanning', message: 'starting scanner' }));
    await page.evaluate(() => window.__es.push(
      { alive: true, at: Date.now(), tooBright: false, tooDim: false,
        notSaving: null }));
    await page.evaluate((r) => window.__es.push(
      Object.assign({}, r, { ready: false, state: 'empty', perHour: null })),
      READINGS.deducted);
    await page.waitForTimeout(200);
    out.dead.afterSetup = await page.evaluate(LOOK, '#warn');

    // A lifetime counter is not a now-state. QuadTracker.jumps counts every
    // re-lock since the process started and is reset nowhere, so one re-lock
    // put "re-locked on the phone" on the detail line for the rest of the
    // shift — and, sitting mid else-if between two live states, it meant the
    // drift note below it could never be shown again.
    await page.evaluate((r) => window.__es.push(Object.assign({}, r, {
      track: { lost: false, jumps: 3, drift: 41.0, misses: 0 } })),
      READINGS.deducted);
    await page.waitForTimeout(200);
    // ...read where the tracker's note is now: the "…" sheet's line for the
    // offer (the line under the card is the age alone since Nov 2026).
    await page.click('#more', { force: true }).catch(() => {});
    await page.waitForTimeout(150);
    out.dead.oldRelock = await page.evaluate(LOOK, '#moreSheet .m-read');
    await page.click('#more', { force: true }).catch(() => {});

    await page.close();
    await ctx.close();
  }

  // --- the phone full screen, from a double-tap ----------------------------
  //
  // The owner, Dec 2026: "a full screen button for the phone video feed so I
  // can clearly see my phone without handling it". Not a button: the bar
  // holds six (AUDITS.md, Settled), so two taps on the picture put it over
  // the panel and the verdict goes in a strip along its top, copied off the
  // card. The whole phone, letterboxed and nothing cut off (the owner's
  // choice after a day with the panned form), and the scene the same; any
  // tap leaving. Measured on the page's own clock at the
  // rig's panel and the hat: the single tap's zoom still there and still
  // single, the strip saying what the card says and nothing between
  // offers, FULL_MS starting again on each tap, every way back — a
  // double-tap, FULL_MS, ▣ Set box, ⛶ to Map — and the bar's count the same
  // throughout.
  out.full = {};
  for (const panel of [['800x480', 800, 480], ['480x320', 480, 320]]) {
    stage = 'full screen: ' + panel[0];
    const src = await (await fetch(base + '/live.html')).text();
    const fullMs = Number((/var FULL_MS = (\d+);/.exec(src) || [])[1]);
    const tapMs = Number((/var TAP_MS = (\d+);/.exec(src) || [])[1]);
    const ctx = await browser.newContext({
      viewport: { width: panel[1], height: panel[2] }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.clock.install({ time: Date.now() });
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await phoneFrame(page);
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});
    await framed(page);
    const tick = (ms) => page.clock.runFor(ms);
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    await push({ phase: 'scanning', message: '' });
    await push({ alive: true, at: Date.now() });
    await push(READINGS.deducted);
    await tick(300);
    const tap = () => page.click('#view', { timeout: 5000 }).catch(() => {});
    // A finger on the glass in full screen, at a height on it: the picture
    // is taller than the glass there, so its own middle may be off it.
    const W = panel[1], H = panel[2];
    const touch = (y) => page.mouse.click(W / 2, y);
    const TOP = Math.round(H * 0.3), BOTTOM = Math.round(H * 0.8);
    const press = (id) => page.evaluate((i) => document.getElementById(i).click(), id);
    const look = () => page.evaluate(() => {
      const shown = (el) => {
        if (!el || el.hidden) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && getComputedStyle(el).display !== 'none'
               && getComputedStyle(el).visibility !== 'hidden';
      };
      const v = document.getElementById('view');
      const r = v.getBoundingClientRect();
      const bar = document.getElementById('fullBar');
      const W = window.innerWidth, H = window.innerHeight;
      // What a finger lands on at the middle of the bar's row and of the
      // card's: the picture's pane, while it is full screen.
      const bb = document.querySelector('.bottombar').getBoundingClientRect();
      const card = document.getElementById('verdict').getBoundingClientRect();
      const at = (x, y) => { const e = document.elementFromPoint(x, y);
                             return !!(e && e.closest('#viewWrap')); };
      // Where setPan put the picture: its top edge on the glass, from the
      // translate it set (the move's 200 ms transition runs on the real
      // clock, so the box mid-slide is not the place it is going).
      const ty = /translateY\((-?[\d.]+)px\)/.exec(v.style.transform || '');
      return {
        full: document.getElementById('viewWrap').classList.contains('full'),
        panning: document.getElementById('viewWrap').classList.contains('panning'),
        picW: v.offsetWidth, picH: v.offsetHeight,
        picTop: ty ? Math.round(parseFloat(ty[1])) : null,
        zoom: v.classList.contains('zoomTop') || v.classList.contains('zoomBottom'),
        drawing: document.getElementById('viewWrap').classList.contains('drawing'),
        mode: document.getElementById('viewMode').textContent.trim(),
        rect: [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)],
        vp: [W, H],
        fit: getComputedStyle(v).objectFit,
        sideways: document.documentElement.scrollWidth > W,
        overBar: at(bb.left + bb.width / 2, bb.top + bb.height / 2),
        overCard: at(card.left + card.width / 2, card.top + card.height / 2),
        // How tall the phone is DRAWN, letterboxed in its box (contain).
        drawnH: v.naturalWidth ? Math.round(Math.min(r.height, r.width * v.naturalHeight
                                                                 / v.naturalWidth)) : 0,
        hint: shown(document.getElementById('drawHint'))
          ? document.getElementById('drawHint').textContent.trim() : null,
        strip: shown(bar),
        stripWord: document.getElementById('fullWord').textContent.trim(),
        stripRate: document.getElementById('fullRate').textContent.trim(),
        stripClass: bar.className,
        stripTop: shown(bar) ? Math.round(bar.getBoundingClientRect().top) : null,
        stripH: shown(bar) ? Math.round(bar.getBoundingClientRect().height) : null,
        panelWord: document.getElementById('verdictLabel').textContent.trim(),
        panelRate: (document.getElementById('perHour').textContent
                    + document.getElementById('rateUnit').textContent).trim(),
        panelClass: document.getElementById('verdict').className,
        bar: [].slice.call(document.querySelector('.bottombar').children)
          .filter(shown).length,
        barAll: document.querySelector('.bottombar').children.length,
      };
    });
    const f = { fullMs: fullMs, tapMs: tapMs, before: await look() };
    // One tap: nothing at once, then the zoom, and no full screen.
    await tap();
    f.tapNow = await look();
    await tick(tapMs + 50);
    f.tapped = await look();
    await tap();
    await tick(tapMs + 50);
    f.untapped = await look();
    // ...and the hint about two taps is said once, not on every zoom.
    await tick(7000);
    await tap();
    await tick(tapMs + 50);
    f.tappedAgain = await look();
    await tap();
    await tick(tapMs + 50);
    // Two taps: full screen, the zoom never shown, the phone at the card end.
    await tap();
    await tap();
    f.doubled = await look();
    await tick(tapMs + 50);
    f.doubledLater = await look();
    // Between offers the strip goes; the next offer brings it back.
    await push(Object.assign({}, READINGS.deducted, {
      ready: false, state: 'empty', perHour: null, pay: null, minutes: null,
      cardMinutes: null, miles: null, places: [], pickup: null, dropoff: null }));
    await tick(300);
    f.between = await look();
    await push(Object.assign({}, READINGS.deducted, { state: 'go', perHour: 31.4 }));
    await tick(300);
    f.next = await look();
    // FULL_MS untouched and it goes on its own.
    await tick(fullMs - 4000);
    f.beforeTimeout = await look();
    await tick(5000);
    f.timedOut = await look();
    // A tap leaves, and is not also a zoom.
    await tick(tapMs + 50);
    await tap(); await tap();
    await tick(tapMs + 50);
    f.again = await look();
    await touch(BOTTOM);
    await tick(tapMs + 50);
    f.left = await look();
    // ▣ Set box.
    await tick(tapMs + 50);
    await tap(); await tap();
    f.preBox = await look();
    await press('setBox');
    await tick(100);
    f.box = await look();
    await press('drawCancel');
    await tick(100);
    // ⛶ to the scene: still full screen, letterboxed, and one tap leaves.
    await tick(tapMs + 50);
    await tap(); await tap();
    await press('viewMode');
    await tick(300);
    f.scene = await look();
    await touch(BOTTOM);
    await tick(tapMs + 50);
    f.sceneLeft = await look();
    // ...and ⛶ to Map from a full-screen scene takes it down.
    await tap(); await tap();
    f.sceneAgain = await look();
    await press('viewMode');
    await tick(300);
    f.map = await look();
    await press('viewMode');
    await tick(300);
    f.back = await look();
    // One frame lost mid-read keeps it (the owner, Dec 2026: "when the reader
    // seems to see something it kicks me out of full-screen mode")...
    await tick(tapMs + 50);
    await tap(); await tap();
    await tick(tapMs + 50);
    await page.evaluate(() => document.getElementById('view').dispatchEvent(new Event('error')));
    await tick(200);
    f.missed = await look();
    // ...and a picture gone for longer than FULL_LOST_MS still takes it down.
    const lostMs = Number((/var FULL_LOST_MS = (\d+);/.exec(src) || [])[1]);
    f.lostMs = lostMs;
    // The stream too: since a stream's first frame gives its tries back
    // (STREAM_AGAIN_MS), a stream that still answers comes straight back, and
    // that is a picture, not one gone.
    // The page's clock is fake and the network is not: the stream's two tries
    // and the first still fail in real time, then the clock runs past
    // FULL_LOST_MS, and the next still's failure lands on the far side of it.
    await page.route('**/api/frame.*', (r) => r.abort());
    await page.evaluate(() => document.getElementById('view').dispatchEvent(new Event('error')));
    await page.waitForTimeout(800);
    await tick(lostMs + 2500);
    await page.waitForTimeout(800);
    f.lost = await look();
    await page.unroute('**/api/frame.*');
    out.full[panel[0]] = f;
    await page.close();
    await ctx.close();
  }

  // --- the connection line and the bar, against the server's snapshot ------
  stage = 'the connection line and the bar, against the server\'s snapshot';
  //
  // What /api/status says at load is a snapshot, and four things on this
  // page believed it for the rest of the shift, or believed the stream over
  // it in the one place they should not have.
  {
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } }).then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    const reading = { ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0,
                      pay: 10.0, minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15 };
    // A snapshot taken while the scanner was being restarted: not running,
    // last heard from a moment ago, last reading fifteen seconds old, an
    // order in the car.
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, status: 'scanning',
        scanner: { enabled: true, running: false, error: 'exited' },
        last: reading, lastAgeMs: 15000, heardAgeMs: 900,
        offer: { id: 'o-1', pay: 10.0, minutes: 20.0, billedMinutes: 20.0, miles: 4.0, cost: 1.4 },
        offerAgeMs: 15000,
        holding: { pay: 9.0, minutes: 20.0, dropoff: null, dropoffScanned: false } }),
    }));
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ offers: 3, counted: 3, setAside: 0, took: 1, median: 20,
                             beforeClock: 0, unreadable: null, rolled: false, clockSet: true }) }));
    const marks = [];
    await page.route('**/api/offers/mark', async (route) => {
      marks.push(JSON.parse(route.request().postData() || '{}'));
      await route.fulfill({ status: 500, contentType: 'application/json',
                            body: JSON.stringify({ ok: false, error: 'disk full' }) });
    });
    await page.route('**/api/dropoff', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, holding: false }) }));
    await page.route('**/api/delivered', (route) => route.fulfill({
      status: 500, contentType: 'application/json', body: JSON.stringify({ ok: false }) }));
    await phoneFrame(page);
    stage = 'snap: load';
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await framed(page);
    await page.waitForTimeout(600);
    // The stub's socket never opens on its own; the page treats a socket
    // that has not opened as "reconnecting", which is not what this is
    // about.
    await page.evaluate(() => { if (window.__es && window.__es.onopen) window.__es.onopen(); });
    await page.waitForTimeout(100);
    stage = 'snap: seeded';
    const conn = () => page.evaluate(() => ({
      conn: document.getElementById('conn').textContent.trim(),
      dot: document.getElementById('dot').classList.contains('on') }));
    out.snap = { seeded: await conn() };
    // The stream replays the reading, fifteen seconds old, as it does on
    // every connect. That must not move the heartbeat clock.
    await page.evaluate((r) => window.__es.push(Object.assign(
      { replay: true, ageMs: 15000, holding: { pay: 9.0, minutes: 20.0, dropoff: null } }, r)), reading);
    await page.waitForTimeout(150);
    out.snap.afterReplay = await conn();
    // ...and then the scanner itself speaks, which is the scanner running.
    await page.evaluate(() => window.__es.push({ alive: true }));
    await page.waitForTimeout(150);
    out.snap.afterHeartbeat = await conn();
    // Now the bar. The order is in the car per the snapshot; the reply to
    // ⌖ Dropoff says it no longer is.
    stage = 'snap: dest';
    out.snap.dropBefore = await page.evaluate(() => document.getElementById('drop').hidden);
    out.snap.destBefore = await page.evaluate(() => document.getElementById('dest').hidden);
    await page.evaluate(() => document.getElementById('dest').click());
    await page.waitForTimeout(400);
    out.snap.dropAfterDest = await page.evaluate(() => document.getElementById('drop').hidden);
    stage = 'snap: took';
    await page.click('#took');
    await page.waitForTimeout(500);
    out.snap.tookAfterFail = await page.evaluate(() => ({
      text: document.getElementById('took').textContent.trim(),
      failed: document.getElementById('took').classList.contains('failed') }));
    out.snap.markBody = marks[0] || null;
    // ...and then the NEXT card arrives, which nobody has pressed anything
    // for. A failure belongs to the press that failed; carried onto a later
    // card it asserts a write went wrong on an offer the driver never touched,
    // and the label invites them to retry it — which would write a real mark
    // and a real pairing row for the wrong job.
    stage = 'snap: next card after a failed mark';
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      offer: { id: 'o-2', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
               miles: 4.0, cost: 1.4 } }));
    await page.waitForTimeout(200);
    out.snap.tookNextCard = await page.evaluate(() => ({
      text: document.getElementById('took').textContent.trim(),
      failed: document.getElementById('took').classList.contains('failed'),
      title: document.getElementById('took').title || '' }));
    // The same question for the order in the car. A failed Drop must not
    // paint the next order's button as having failed before it is pressed.
    //
    // The order has to be back in the car first: the Dropoff press above
    // already put it down, and a Drop pressed with nothing held is a failure
    // about no order at all, which is a different case from this one.
    stage = 'snap: next hold after a failed drop';
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 20.0, dropoff: null } }));
    await page.waitForTimeout(150);
    await page.evaluate(() => document.getElementById('drop').click());
    await page.waitForTimeout(300);
    out.snap.dropAfterFail = await page.evaluate(() => ({
      text: document.getElementById('drop').textContent.trim(),
      failed: document.getElementById('drop').classList.contains('failed') }));
    // The order that failed to go down is still in the car, and the rig keeps
    // saying so on every reading. That is not a new order, and forgetting the
    // failure there would take the retry away from the one press that needs
    // it — so the label has to survive its own order being re-reported.
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 20.0, dropoff: null } }));
    await page.waitForTimeout(200);
    out.snap.dropSameHold = await page.evaluate(() => ({
      text: document.getElementById('drop').textContent.trim(),
      failed: document.getElementById('drop').classList.contains('failed') }));
    // Carried on a reading, which is the only way a hold ever reaches this
    // page — see the `msg.ready` guard the holding branch sits behind.
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      holding: { pay: 11.0, minutes: 25.0, dropoff: null } }));
    await page.waitForTimeout(200);
    out.snap.dropNextHold = await page.evaluate(() => ({
      text: document.getElementById('drop').textContent.trim(),
      failed: document.getElementById('drop').classList.contains('failed'),
      hidden: document.getElementById('drop').hidden }));
    // ...and a failure on THIS order sticks to this one. Without the held
    // order being tracked as it changes, a second failure would still be
    // filed against the first order, and the job actually in the car would
    // clear it the moment the rig mentioned it again.
    stage = 'snap: a second failure belongs to the second order';
    await page.evaluate(() => document.getElementById('drop').click());
    await page.waitForTimeout(300);
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      holding: { pay: 11.0, minutes: 25.0, dropoff: null } }));
    await page.waitForTimeout(200);
    out.snap.dropSecondFail = await page.evaluate(() => ({
      text: document.getElementById('drop').textContent.trim(),
      failed: document.getElementById('drop').classList.contains('failed') }));
    // Set box, then Cancel: the phone view comes back and the preference
    // is not touched.
    out.snap.viewBefore = await page.evaluate(() => ({
      phone: document.body.classList.contains('phoneview'),
      stored: localStorage.getItem('uberscan.liveView') }));
    // Out of the fullest bar first.
    //
    // ▣ Set box stands down when all three conditional buttons are up — an
    // order in the car, a card on the panel and a destination to read — so
    // that ▤ Offers can stay, which is the one route to the offer log and used
    // to vanish for the whole of a shift. See styles.css.
    //
    // The order goes down rather than the click being faked through
    // evaluate(): a control the driver cannot see is not one this suite should
    // be able to press either, and clicking it in script would have gone on
    // passing while the button was unreachable on the glass. Putting the order
    // down is also what a driver does before re-cropping.
    stage = 'snap: out of the fullest bar';
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      holding: null }));
    await page.waitForTimeout(250);
    stage = 'snap: setBox';
    await page.click('#setBox');
    await page.waitForTimeout(200);
    out.snap.viewDrawing = await page.evaluate(() => ({
      phone: document.body.classList.contains('phoneview'),
      stored: localStorage.getItem('uberscan.liveView') }));
    // The view is borrowed for the length of the drawing and may not be given
    // back mid-drag. The guard on Set box checks the view at the moment it is
    // PRESSED and never again, and the toggle used to stay live throughout —
    // so a driver could switch to the phone view with a box half-drawn, and
    // "Read this box" re-checked only that the box was big enough before
    // POSTing it as CAMERA FRAME fractions and answering "box sent" in green.
    // The phone view is one rectangle out of the camera frame, flattened and
    // blown up, so the same drag lands somewhere else entirely.
    stage = 'snap: the view is locked while drawing';
    out.snap.lockedWhileDrawing = await page.evaluate(() => {
      var b = document.getElementById('viewMode');
      var was = document.body.classList.contains('phoneview');
      b.click();                                   // the driver tries anyway
      return { disabled: b.disabled, title: b.title || '',
               phoneBefore: was,
               phoneAfter: document.body.classList.contains('phoneview') };
    });
    await page.waitForTimeout(150);

    stage = 'snap: cancel';
    await page.click('#drawCancel');
    await page.waitForTimeout(200);
    out.snap.viewAfter = await page.evaluate(() => ({
      phone: document.body.classList.contains('phoneview'),
      stored: localStorage.getItem('uberscan.liveView'),
      // ...and given back once the drawing ends, or the button is simply
      // broken from then on.
      viewEnabled: !document.getElementById('viewMode').disabled }));

    // --- two boxes: the screen, then the cards inside it ----------------
    //
    // One tight box round the cards was the only way to keep the reader off
    // the map, and it blinded ⌖ to the trip planner's addresses outside it.
    // So the screen is drawn first and the cards inside it, and what goes to
    // the rig is the screen in frame fractions and the cards in fractions of
    // the SCREEN box — the crop the scanner applies after the warp.
    stage = 'snap: two boxes';
    const cropBodies = [];
    await page.route('**/api/crop', async (r) => {
      cropBodies.push(r.request().postDataJSON());
      await r.fulfill({ status: 200, contentType: 'application/json',
                        body: JSON.stringify({ ok: true }) });
    });
    const twoState = () => page.evaluate(() => ({
      label: document.getElementById('drawUse').textContent,
      disabled: document.getElementById('drawUse').disabled,
      skip: !document.getElementById('drawSkip').hidden,
      screen: !document.getElementById('drawnScreen').hidden,
      hint: document.getElementById('drawHint').textContent }));
    const dragOn = async (x0, y0, x1, y1) => {
      const vb = await page.locator('#view').boundingBox();
      if (!vb) return false;
      await page.mouse.move(vb.x + vb.width * x0, vb.y + vb.height * y0);
      await page.mouse.down();
      await page.mouse.move(vb.x + vb.width * x1, vb.y + vb.height * y1, { steps: 6 });
      await page.mouse.up();
      await page.waitForTimeout(120);
      return true;
    };
    out.snap.two = {};
    await page.click('#setBox');
    await page.waitForTimeout(200);
    out.snap.two.start = await twoState();
    out.snap.two.dragged = await dragOn(0.2, 0.1, 0.8, 0.9);
    await page.click('#drawUse');
    await page.waitForTimeout(100);
    out.snap.two.next = await twoState();
    // Wider than the screen box on both sides: a drag past the edge of the
    // box is an ordinary way to say "out to the edge".
    await dragOn(0.1, 0.5, 0.9, 0.7);
    out.snap.two.carded = await twoState();
    await page.click('#drawUse');
    await page.waitForTimeout(250);
    // ...and the screen box alone, for a driver who wants every read to see
    // all of it.
    await page.click('#setBox');
    await page.waitForTimeout(200);
    await dragOn(0.2, 0.1, 0.8, 0.9);
    await page.click('#drawUse');
    await page.waitForTimeout(100);
    await page.click('#drawSkip');
    await page.waitForTimeout(250);
    out.snap.two.bodies = cropBodies;
    // ...and ▣ Set box pressed again inside the six seconds the "box sent"
    // line stays up: the drawing's own instruction must outlive that line's
    // timer, which used to hide it mid-drawing.
    stage = 'snap: set box again inside the sent line\'s six seconds';
    // A real click, with the "boxes sent — …" line up. In the phone view at
    // 800x480 that line used to widen the picture's column while it showed
    // (640px against the picture's 269), every control on this bar went to
    // 16px for those six seconds, and a click at Set box's centre landed on
    // ⛶ Scene: this press was made in script until the line was moved over
    // the picture. rpi/test_layout.py holds the bar's widths with it up.
    await page.click('#setBox');
    await page.waitForTimeout(6300);
    out.snap.two.again = await page.evaluate(() => ({
      drawing: document.getElementById('viewWrap').classList.contains('drawing'),
      hint: document.getElementById('drawHint').hidden ? null
        : document.getElementById('drawHint').textContent }));
    await page.click('#drawCancel');
    await page.waitForTimeout(150);
    await page.unroute('**/api/crop');
    await page.close();
  }
  // --- ▣ Set box on every screen it is drawn on ---------------------------
  //
  // The owner, 7 Nov: "when I try to set the area to read on my phone I cant
  // confirm the box as the text gets stuck behind the offer panel." The
  // drawing's instruction and its three buttons were items in the pane's
  // flex row beside the scene picture, so they went into the width the
  // picture had already taken: a 47px column of words between the picture
  // and the card at 1024x600, the buttons' centres on the CARD, and after
  // Next the pane scrolled 165px sideways to the focused button, leaving
  // "✓ Read both boxes" where no press reached it. Every check above drew
  // at one size, 800x480, on a portrait frame standing in for the scene,
  // and there every press landed. So this asks the glass, at each screen the owner draws on: the
  // rig's two panels, a phone upright at two sizes, and a phone on its side;
  // from the scene, from the phone view and from Map view, which both lend
  // the scene for the drawing; at both steps, with a landscape scene.
  //
  // What has to hold, each time: the instruction and every button shown are
  // on the glass, inside the pane (which clips), whole (no line of them cut
  // off in their own box), at least 44px tall — a fingertip — and the
  // element five points across each of them hit, so nothing (the card, the
  // status row, the bar) is drawn over any of it. The picture is on the
  // glass and its box has the picture's own shape, because a drag is sent
  // as fractions of that box (at()); it is where it was at the first step
  // when the second is drawn; the dashed screen box is drawn where the
  // screen box is. And the boxes are dragged and read with real presses, and
  // what reaches /api/crop is the fractions dragged.
  stage = 'the drawing on every screen';
  out.drawEvery = {};
  {
    const SHEET = () => {
      const vw = window.innerWidth, vh = window.innerHeight;
      const wrapR = document.getElementById('viewWrap').getBoundingClientRect();
      const rect = (el) => { const r = el.getBoundingClientRect();
        return { left: r.left, top: r.top, right: r.right, bottom: r.bottom,
                 width: r.width, height: r.height }; };
      const inside = (r, b) => r.left >= b.left - 0.5 && r.top >= b.top - 0.5
        && r.right <= b.right + 0.5 && r.bottom <= b.bottom + 0.5;
      const glass = { left: 0, top: 0, right: vw, bottom: vh };
      // Nine rivers: the centre and halfway to each corner, which stays
      // clear of a button's rounded corners (hit testing honours them).
      const hits = (el, r) => [[.5, .5], [.25, .25], [.75, .25], [.25, .75], [.75, .75]]
        .every(([fx, fy]) => {
          const h = document.elementFromPoint(r.left + r.width * fx, r.top + r.height * fy);
          return !!h && (h === el || el.contains(h));
        });
      const one = (el) => {
        const r = rect(el);
        return { id: el.id, text: (el.textContent || '').trim(),
                 height: Math.round(r.height * 10) / 10,
                 onGlass: inside(r, glass), inPane: inside(r, wrapR), hit: hits(el, r),
                 whole: el.scrollHeight <= el.clientHeight + 1
                        && el.scrollWidth <= el.clientWidth + 1 };
      };
      const hint = document.getElementById('drawHint');
      const view = document.getElementById('view');
      const v = rect(view);
      const ds = document.getElementById('drawnScreen');
      const d = rect(ds);
      const r3 = (x) => Math.round(x * 1000) / 1000;
      const ch = document.elementFromPoint(v.left + v.width / 2, v.top + v.height / 2);
      return {
        drawing: document.getElementById('viewWrap').classList.contains('drawing'),
        hint: hint.hidden ? null : one(hint),
        buttons: [].slice.call(document.querySelectorAll('#drawTools button'))
          .filter((b) => !b.hidden && getComputedStyle(b).display !== 'none')
          .map(one),
        // Against the pane rather than the glass, so a page scrolled upright
        // between the two steps is not a picture that moved.
        use: (() => { const u = rect(document.getElementById('drawUse'));
          return [u.left - wrapR.left, u.top - wrapR.top, u.width, u.height]; })(),
        pic: { onGlass: inside(v, glass), inPane: inside(v, wrapR),
               hit: !!ch && (ch === view),
               box: [v.left - wrapR.left, v.top - wrapR.top, v.width, v.height]
                 .map((x) => Math.round(x)),
               // The box's shape against the picture's own.
               shape: r3((v.width / v.height) / (view.naturalWidth / view.naturalHeight)) },
        dashed: ds.hidden ? null : [(d.left - v.left) / v.width, (d.top - v.top) / v.height,
                                    d.width / v.width, d.height / v.height].map(r3),
      };
    };
    const reading = { ready: true, state: 'no', perHour: 15.1, grossPerHour: 18.0,
                      pay: 6.29, minutes: 21.0, miles: 3.3, cost: 0.99, target: 25, band: 15 };
    // Both pictures, or none of this: with no frame the pane is `gone` and
    // there is nothing to draw on (see FRAMES in the Python).
    for (const [name, w, h] of (FRAMES.landscape && FRAMES.portrait) ? DRAW_SIZES : []) {
      const ctx = await browser.newContext({ viewport: { width: w, height: h },
                                             deviceScaleFactor: 1 });
      for (const from of ['scene', 'screen', 'map']) {
        stage = 'the drawing on every screen: ' + name + ' from ' + from;
        const page = await ctx.newPage();
        await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
        await page.addInitScript((v) => {
          try { localStorage.setItem('uberscan.liveView', v); } catch (e) { /* none */ }
        }, from === 'screen' ? 'screen' : 'scene');
        // The scene a landscape picture of the cabin and the phone view a
        // portrait one, as the rig sends them, so the phone view is laid out
        // as a phone and the drawing is on the scene it borrows.
        await page.route('**/api/frame.*', (route) => route.fulfill({
          status: 200, contentType: 'image/jpeg',
          body: Buffer.from(/view=screen/.test(route.request().url())
                            ? FRAMES.portrait : FRAMES.landscape, 'base64') }));
        const bodies = [];
        await page.route('**/api/crop', async (r) => {
          bodies.push(r.request().postDataJSON());
          await r.fulfill({ status: 200, contentType: 'application/json',
                            body: JSON.stringify({ ok: true }) });
        });
        await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
        await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
        await framed(page);
        await page.evaluate((r) => {
          if (window.__es.onopen) window.__es.onopen();
          window.__es.push(r);
        }, reading);
        await page.waitForTimeout(250);
        const press = (sel) => page.click(sel, { timeout: 3000 }).then(() => true, () => false);
        // Measured between frames. Off the stream the picture is a still
        // fetched again every few seconds, and for the moment a new one is
        // loading the <img> has no natural size (measured: one press in
        // twelve from Map view upright caught it) — so its shape is not a
        // number and says nothing either way. Asked again, a tenth of a
        // second at a time, until the frame is in.
        const sheet = async () => {
          let s = null;
          for (let i = 0; i < 20; i++) {
            s = await page.evaluate(SHEET);
            if (Number.isFinite(s.pic.shape)) break;
            await page.waitForTimeout(100);
          }
          return s;
        };
        const res = { from: from };
        if (from === 'map') res.toMap = await press('#viewMode');
        res.phoneFirst = await page.evaluate(() => document.body.classList.contains('phoneview'));
        res.setBox = await press('#setBox');
        // The stream's next frame, which is the scene — loaded, not only
        // asked for: the press restarts the stream, and a picture between
        // two sources measures nothing — and the smooth scroll that brings
        // the pane into view upright.
        await page.waitForFunction(() => {
          const v = document.getElementById('view');
          return v.complete && v.naturalWidth > v.naturalHeight
            && v.getBoundingClientRect().width > 0;
        }, null, { timeout: 5000 }).catch(() => {});
        await page.waitForTimeout(700);
        res.start = await sheet();
        const drag = async (x0, y0, x1, y1) => {
          const vb = await page.locator('#view').boundingBox();
          if (!vb) return false;
          await page.mouse.move(vb.x + vb.width * x0, vb.y + vb.height * y0);
          await page.mouse.down();
          await page.mouse.move(vb.x + vb.width * x1, vb.y + vb.height * y1, { steps: 5 });
          await page.mouse.up();
          await page.waitForTimeout(100);
          return true;
        };
        res.dragged = await drag(0.2, 0.1, 0.8, 0.9);
        res.drew = await sheet();
        res.next = await press('#drawUse');
        await page.waitForTimeout(150);
        res.card = await sheet();
        await drag(0.1, 0.5, 0.9, 0.7);
        res.carded = await sheet();
        // Read both from the scene and from Map view; the screen box alone,
        // through No card box, from the phone view — both ways of sending,
        // at every screen.
        res.sent = await press(from === 'screen' ? '#drawSkip' : '#drawUse');
        await page.waitForTimeout(300);
        res.after = await page.evaluate(() => ({
          drawing: document.getElementById('viewWrap').classList.contains('drawing'),
          phone: document.body.classList.contains('phoneview') }));
        res.bodies = bodies;
        out.drawEvery[name + ' ' + from] = res;
        await page.close();
      }
      await ctx.close();
    }
  }
  // --- a connection that opens and never closes ---------------------------
  stage = 'a connection that opens and never closes';
  //
  // Not a refusal and not an outage: a socket the rig accepts and never
  // answers on, which is what a car hotspot the Pi is associated with but
  // cannot reach through actually produces. `fetch` has no timeout of its own,
  // so the promise stays pending and nothing after it runs — and every control
  // on the bar cleared its busy flag in the `.then()` after the fetch. One
  // press and the button sat at "…", disabled, for the rest of the shift, with
  // nothing saying why and no way back but reloading the page.
  //
  // All five at once and one wait, because the wait is the real twenty seconds
  // this page uses and there is no reason to spend it five times. ⌖ Dropoff
  // needs the longest: its own thirteen-second window starts only once the
  // fetch settles, which under this fault it never did.
  {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    // The deadline is twenty seconds and ⌖ Dropoff's own window is thirteen
    // more, and waiting those out for real would put this driver past the
    // watchdog that keeps a hung section from eating the whole run. The page's
    // clock is moved instead: the timers are the real ones, at their real
    // settings, and only the waiting is skipped.
    await page.clock.install();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await phoneFrame(page);
    // Every door this page pushes at, held open and never answered. `/api/today`
    // and `/api/status` are deliberately NOT among them: the figures freezing
    // is a different fault with its own checks, and leaving them working keeps
    // this about the bar.
    for (const path of ['**/api/offers/mark', '**/api/delivered',
                        '**/api/dropoff', '**/api/crop']) {
      await page.route(path, () => { /* never fulfilled, never aborted */ });
    }
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await framed(page);
    const barState = () => page.evaluate(() => {
      const one = (id) => {
        const e = document.getElementById(id);
        return { text: (e.textContent || '').trim(), off: !!e.disabled,
                 hidden: !!e.hidden };
      };
      return { took: one('took'), drop: one('drop'), dest: one('dest'),
               crop: one('drawUse') };
    });
    // Bounded, and the failure kept rather than thrown: a control that is not
    // there is a result, and an unbounded click on one spends the whole
    // driver's budget waiting for it. The same note as on the view toggle.
    const press = (id) => page.click(id, { timeout: 4000 })
      .then(() => true, () => false);
    out.hung = { pressedOk: {} };
    // The crop control FIRST, while the bar is not yet at its fullest.
    //
    // ▣ Set box stands down once all three conditional buttons are up, so that
    // ▤ Offers can stay — it is the one route to the offer log and it used to
    // vanish for the whole of a shift. See styles.css. So the order of this
    // block is now load-bearing rather than incidental: pressing Set box after
    // the order is in the car is pressing a control that is deliberately not
    // there, and Playwright waits for it until the whole driver is killed for
    // hanging. Which is exactly what happened, and the suite reported it as a
    // SKIP.
    //
    // Reached by a real click rather than faked through evaluate(), because a
    // control the driver cannot see is not one this suite should be able to
    // press either.
    //
    // The crop control needs a box drawn before it will send anything, which
    // is a drag on the picture — done through the page's own pointer events so
    // the box is the one a driver would have made.
    await press('#setBox');
    await page.waitForTimeout(200);
    const wrap = await page.locator('#viewWrap').boundingBox();
    if (wrap) {
      await page.mouse.move(wrap.x + wrap.width * 0.3, wrap.y + wrap.height * 0.3);
      await page.mouse.down();
      await page.mouse.move(wrap.x + wrap.width * 0.7, wrap.y + wrap.height * 0.7,
                            { steps: 8 });
      await page.mouse.up();
      await page.waitForTimeout(150);
      // Two boxes now: that was the screen, Next holds it, and the card box is
      // drawn inside it. Sending is the second press.
      await press('#drawUse');
      await page.mouse.move(wrap.x + wrap.width * 0.35, wrap.y + wrap.height * 0.45);
      await page.mouse.down();
      await page.mouse.move(wrap.x + wrap.width * 0.65, wrap.y + wrap.height * 0.6,
                            { steps: 8 });
      await page.mouse.up();
      await page.waitForTimeout(150);
      out.hung.pressedOk['#drawUse'] = await press('#drawUse');
    }
    // ...and now an offer on record and an order in the car, so Took, Drop and
    // ⌖ Dropoff are all on the bar to be pressed. The crop button keeps the
    // busy state it was left in — its fetch is hung like every other — so it
    // is still the thing being measured when barState() is read below.
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 10.0,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 20.0, dropoff: null },
      // `offer`, not an `id` on the reading: "Took $10.00?" names the offer on
      // RECORD, which is a different thing from the card on screen and arrives
      // in its own field. Without it the button is hidden and the press below
      // waits for a control that is never going to appear.
      offer: { id: 'o-hang', pay: 10.0, minutes: 20.0, billedMinutes: 20.0,
               miles: 4.0, cost: 1.4 } }));
    await page.waitForTimeout(300);
    for (const id of ['#took', '#drop', '#dest']) {
      out.hung.pressedOk[id] = await press(id);
    }
    await page.waitForTimeout(400);
    out.hung.pressed = await barState();
    out.hung.drew = !!wrap;
    // Twenty seconds for the deadline, thirteen more for ⌖ Dropoff's own
    // window, and a second of slack.
    await page.clock.runFor(34500);
    await page.waitForTimeout(400);
    out.hung.after = await barState();
    await page.close();
    await ctx.close();
  }

  // The replay on its own, against a snapshot that says the scanner IS
  // running — the one above says it is not, and that line takes precedence
  // over the staleness one, so it could not show this.
  {
    stage = 'snap: replay alone';
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } }).then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    const reading = { ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0,
                      pay: 10.0, minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15 };
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, status: 'scanning',
        scanner: { enabled: true, running: true, error: null },
        last: reading, lastAgeMs: 15000, heardAgeMs: 900, offer: null, holding: null }) }));
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ offers: 0, counted: 0, setAside: 0, took: 0,
                             beforeClock: 0, unreadable: null, rolled: false, clockSet: true }) }));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(600);
    await page.evaluate(() => { if (window.__es && window.__es.onopen) window.__es.onopen(); });
    await page.evaluate((r) => window.__es.push(Object.assign({ replay: true, ageMs: 15000 }, r)), reading);
    await page.waitForTimeout(150);
    out.replayAlone = await page.evaluate(() => ({
      conn: document.getElementById('conn').textContent.trim(),
      dot: document.getElementById('dot').classList.contains('on') }));
    await page.close();
  }

  // ...and the rig between offers, which is where it spends most of a shift.
  //
  // The last read was thirty seconds ago and it found no card; the heartbeat
  // is four seconds old. The connection line used to say "the loop is running
  // but nothing has been read for 30s" here — a reader fault — under a detail
  // line saying "scanner running, no offer on screen". Over the real week 774
  // of 1,155 in-shift gaps between offers ran past the 16s it fired at.
  {
    stage = 'between offers, the connection line';
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } }).then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    const idle = { ready: false, state: 'empty', locked: false, text: '' };
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, status: 'scanning',
        scanner: { enabled: true, running: true, error: null },
        last: idle, lastAgeMs: 30000, heardAgeMs: 900, offer: null, holding: null }) }));
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ offers: 0, counted: 0, setAside: 0, took: 0,
                             beforeClock: 0, unreadable: null, rolled: false, clockSet: true }) }));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(600);
    await page.evaluate(() => { if (window.__es && window.__es.onopen) window.__es.onopen(); });
    // A heartbeat: the loop is turning. No `ready`, so the read clock stays
    // thirty seconds back.
    await page.evaluate(() => window.__es.push({ alive: true, at: 1 }));
    await page.waitForTimeout(150);
    out.idleConn = await page.evaluate(() => ({
      conn: document.getElementById('conn').textContent.trim(),
      detail: document.getElementById('detail').textContent.trim(),
      dot: document.getElementById('dot').classList.contains('on') }));
    await page.close();
  }

  // --- a reading with no verdict, and what it did read ----------------------
  //
  // That same line, over a card. At 15:45 on 8 Oct the card box cut an Uber
  // Est. delivery card's $14.48 in half; the reader got the rest and the panel
  // said "scanner running, no offer on screen". Each reading here is one the
  // rig sends, in the order a driver might meet them, on one page — so a line
  // left over from the reading before is caught as well as a wrong one.
  {
    stage = 'a reading with no verdict says what it did read';
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
      .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, status: 'scanning',
        scanner: { enabled: true, running: true, error: null },
        last: null, lastAgeMs: null, heardAgeMs: 900, offer: null, holding: null }) }));
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ offers: 0, counted: 0, setAside: 0, took: 0,
                             beforeClock: 0, unreadable: null, rolled: false, clockSet: true }) }));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(600);
    await page.evaluate(() => { if (window.__es && window.__es.onopen) window.__es.onopen(); });
    await page.evaluate(() => window.__es.push({ phase: 'scanning', message: '' }));
    out.noVerdict = {};
    for (const key of ['cutpay', 'cutpaynow', 'notime', 'zone', 'deadlineonly',
                       'pickuponly', 'blank', 'clipped', 'map', 'nav', 'planner']) {
      await page.evaluate(() => window.__es.push({ alive: true, at: 1 }));
      await page.evaluate((r) => window.__es.push(r), READINGS[key]);
      await page.waitForTimeout(150);
      const slot = await page.evaluate(() => ({
        detail: document.getElementById('detail').textContent.trim(),
        label: document.getElementById('verdictLabel').textContent.trim(),
        verdict: document.getElementById('verdict').className,
        // The reason under CHECK THE PHONE, in the card, when it is there.
        why: document.getElementById('phoneWhy').hidden ? ''
          : document.getElementById('phoneWhy').textContent.trim(),
      }));
      // Painted, not merely set: the headline and the four figures under it
      // hide themselves when there is nothing to report.
      slot.painted = [];
      for (const sel of ['.rate.big', '.submetrics', '#places', '#working', '#stack']) {
        if ((await page.evaluate(LOOK, sel)).shown) slot.painted.push(sel);
      }
      out.noVerdict[key] = slot;
    }
    await page.close();
  }

  // --- the status row, when the rig writes an offer ---------------------------
  //
  // At 15:05 on 8 Oct the rig's own panel read "✓ 0 · 0 offers" under a card
  // whose row had landed 27.6 seconds earlier: only the three-minute poll and
  // a mark asked for the figures. The page now asks again five seconds after
  // the scanner's `{offer: …}` line, once however many lines arrive in those
  // five seconds, never from a tab nobody can see, and not at all when
  // something else has asked in the meantime.
  //
  // On the page's own clock, driven from here. The window is five seconds and
  // this asks about four moments around it; waited out for real it is twenty
  // seconds of a long suite, on a machine whose load decides whether a timer
  // due at five seconds has fired by six.
  {
    stage = 'the status row asks again when an offer is written';
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.clock.install({ time: Date.now() });
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    // `document.hidden`, settable from here. A real background tab cannot be
    // made in a headless context, and this is the one property the page reads.
    await page.addInitScript(() => {
      window.__hidden = false;
      Object.defineProperty(document, 'hidden', {
        configurable: true, get: () => window.__hidden });
    });
    const asked = [];
    await page.route('**/api/today*', (route) => {
      asked.push(route.request().url());
      // The count moves with every ask, so an answer reaching the row is seen
      // rather than inferred.
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify({ offers: asked.length, counted: asked.length,
                               setAside: 0, took: 0, beforeClock: 0,
                               unreadable: null, rolled: false, clockSet: true }) });
    });
    await page.route('**/api/offers/mark', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: '{"ok":true}' }));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(400);
    // Stopped here, so from now on the page's timers move only when told to.
    // The answers still arrive in real time — the network is not a timer — so
    // each step gives them a moment after the clock moves.
    const pageNow = await page.evaluate(() => Date.now());
    await page.clock.pauseAt(pageNow + 50);
    const tick = async (ms) => {
      await page.clock.runFor(ms);
      await page.waitForTimeout(250);
      return asked.length;
    };
    const soon = {};
    soon.atLoad = asked.length;
    // A burst: one card read over and over, each fuller reading landing a row
    // and a line, then a second card — twelve lines in all, in one go.
    await page.evaluate(() => {
      for (let i = 0; i < 12; i++) {
        window.__es.push({ offer: { id: i < 9 ? 'burst-1' : 'burst-2',
                                    pay: i < 9 ? 8.04 : 11.5, minutes: 20 + i },
                           at: i });
      }
    });
    soon.inBurst = await tick(0);
    soon.fourSeconds = await tick(4000);
    soon.fiveSeconds = await tick(1200);
    // The whole line: the count of offers is behind "…" now (fillMore).
    soon.row = await page.evaluate(() => document.getElementById('shift').title);
    soon.later = await tick(10000);
    // A mark inside the window: it asks, and the ask the offer left pending is
    // answered by it rather than made as well.
    await page.evaluate(() => window.__es.push(
      { offer: { id: 'marked', pay: 9.5, minutes: 18 }, at: 20 }));
    await tick(300);
    soon.markClicked = await page.click('#took', { timeout: 3000 }).then(() => true, () => false);
    soon.marked = await tick(300);
    soon.afterMark = await tick(6000);
    // ...and a tab nobody is looking at.
    await page.evaluate(() => { window.__hidden = true; });
    await page.evaluate(() => window.__es.push(
      { offer: { id: 'behind', pay: 7.0, minutes: 15 }, at: 30 }));
    soon.hidden = await tick(6000);
    await page.evaluate(() => { window.__hidden = false; });
    soon.shown = await tick(1100);
    out.soon = soon;
    await page.close();
    await ctx.close();
  }

  // --- the phone view is for a picture of a phone ---------------------------
  //
  // On its first boot the rig writes a landscape scene while it aims, and the
  // page lands in the phone view. Laid out as a phone that picture squeezed
  // the verdict to 153px and the bar's buttons to 24px at 800x480.
  for (const shape of Object.keys(FRAMES)) {
    stage = 'frame: ' + shape;
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } }).then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, status: 'aim',
        scanner: { enabled: true, running: true, error: null },
        last: null, lastAgeMs: null, heardAgeMs: 900, offer: null, holding: null }) }));
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ offers: 0, counted: 0, setAside: 0, took: 0,
                             beforeClock: 0, unreadable: null, rolled: false, clockSet: true }) }));
    await page.route('**/api/frame.*', (route) => route.fulfill({
      status: 200, contentType: 'image/jpeg', body: Buffer.from(FRAMES[shape], 'base64') }));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction(() => document.getElementById('view').naturalWidth > 0,
                               null, { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(300);
    out['frame ' + shape] = await page.evaluate(() => ({
      phoneMode: document.getElementById('viewMode').getAttribute('aria-pressed'),
      phoneLayout: document.body.classList.contains('phoneview'),
      verdictW: Math.round(document.getElementById('verdict').getBoundingClientRect().width),
      imgW: document.getElementById('view').naturalWidth,
      imgH: document.getElementById('view').naturalHeight,
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim() }));
    await page.close();
  }

  // --- a stream that never delivers falls back to stills ----------------------
  stage = 'a stream that never delivers';
  //
  // The stream is answered by nothing — a proxy that buffers it — and the
  // still is there. startStream's watchdog moves the pane to stills after
  // four seconds of no picture; applyViewMode at boot used to stand it down
  // before any frame arrived, so the pane stayed empty. The page's own clock
  // runs the four seconds; the still that follows is real network.
  {
    const ctx = await browser.newContext({ viewport: { width: 800, height: 480 } });
    const page = await ctx.newPage();
    await page.clock.install({ time: Date.now() });
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    const asked = { stream: 0, still: 0 };
    await page.route('**/api/frame.mjpeg*', () => { asked.stream++; /* never answered */ });
    await page.route('**/api/frame.jpg*', (route) => {
      asked.still++;
      return route.fulfill({ status: 200, contentType: 'image/jpeg',
                             body: Buffer.from(FRAMES.portrait, 'base64') });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 })
              .catch(() => {});
    await page.clock.runFor(4500);
    await page.waitForFunction(() => document.getElementById('view').naturalWidth > 0,
                               null, { timeout: 5000 }).catch(() => {});
    out.deadStream = Object.assign({ asked: Object.assign({}, asked) }, await page.evaluate(() => ({
      src: document.getElementById('view').getAttribute('src') || '',
      w: document.getElementById('view').naturalWidth,
      gone: document.getElementById('viewWrap').classList.contains('gone') })));
    await page.close();
    await ctx.close();
  }

  // --- a rig with no frame to give -------------------------------------------
  stage = 'a rig with no frame to give';
  //
  // The stream refused and every still a 404, as a rig with no frame file
  // answers. A 404 comes back at once, and the stills were asked again
  // FRAME_GAP (30 ms) after each: 17 to 29 a second for as long as the panel
  // was open (measured). Then the frames come back, and the picture must
  // follow at the stills' own rate, not at the backed-off one. Real time:
  // the chain is driven by the picture's own load and error events.
  {
    const ctx = await browser.newContext({ viewport: { width: 800, height: 480 } });
    const page = await ctx.newPage();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    let down = true;
    const asked = { refused: 0, given: 0 };
    await page.route('**/api/frame.mjpeg*', (route) => route.fulfill({ status: 404, body: 'not found' }));
    await page.route('**/api/frame.jpg*', (route) => {
      if (down) { asked.refused++; return route.fulfill({ status: 404, body: 'not found' }); }
      asked.given++;
      return route.fulfill({ status: 200, contentType: 'image/jpeg',
                             body: Buffer.from(FRAMES.portrait, 'base64') });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 })
              .catch(() => {});
    await page.waitForTimeout(3000);
    const refused = asked.refused;
    down = false;
    // The rate is counted from the first picture back, not from the moment
    // the frames return: up to FRAME_GAP_DOWN (a second) of backoff can stand
    // before the next ask, and under the gate's pool that second plus a slow
    // first load ate the window (the gate of 21 Nov: under 8 in two seconds
    // counted from the switch). How soon it is back is held on its own.
    const back0 = Date.now();
    await page.waitForFunction(() => document.getElementById('view').naturalWidth > 0,
                               null, { timeout: 5000 }).catch(() => {});
    const backMs = Date.now() - back0;
    // The width at the moment it came back: read again two seconds on, it can
    // land while the next still is loading, which is 0 and not a lost picture.
    const backW = await page.evaluate(() => document.getElementById('view').naturalWidth);
    const given0 = asked.given;
    await page.waitForTimeout(2000);
    out.noFrame = { refused: refused, given: asked.given - given0, backMs: backMs, w: backW };
    await page.close();
    await ctx.close();
  }

  // --- a lost first status, and a stream the browser gave up on -----------
  stage = 'a lost first status, and a stream the browser gave up on';
  //
  // The first /api/status a 503, as a server mid-restart answers: the seed
  // was asked once with no check on the answer, and the panel kept no record
  // and no build for the shift. Then the stream closed for good (readyState 2,
  // what EventSource does after an answer that is not a stream): nothing ever
  // opened it again. Both are asked again now, on a timer.
  {
    const ctx = await browser.newContext({ viewport: { width: 800, height: 480 } });
    const page = await ctx.newPage();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null')
      + 'window.__esMade = 0; (function () { var E = window.EventSource;'
      + ' window.EventSource = function (u) { window.__esMade++; return new E(u); }; })();');
    const asks = { status: 0 };
    await page.route('**/api/status*', (route) => {
      asks.status++;
      if (asks.status === 1) return route.fulfill({ status: 503, body: 'restarting' });
      return route.continue();
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 })
              .catch(() => {});
    await page.waitForTimeout(3500);
    const afterSeed = asks.status;
    await page.waitForTimeout(2500);
    const settled = asks.status;
    const made0 = await page.evaluate(() => window.__esMade);
    await page.evaluate(() => { window.__es.readyState = 2; window.__es.onerror({}); });
    await page.waitForTimeout(2600);
    const made1 = await page.evaluate(() => window.__esMade);
    out.lostSeed = { afterSeed: afterSeed, settled: settled, made0: made0, made1: made1 };
    await page.close();
    await ctx.close();
  }

  // --- the shift line when the figures cannot be trusted -------------------
  stage = 'the shift line when the figures cannot be trusted';
  //
  // Every one of these is a state where a plausible-looking count would be a
  // confidently wrong number, which is the thing this project refuses to print.
  // The rig's clock has not been set, so it does not know what day it is on;
  // the journal could not be read, which looks exactly like a quiet day unless
  // it says so; the journal just rolled past 64MB and is empty for a reason
  // that is not "no offers yet"; and the endpoint is not there at all, which is
  // what an older build does — as a text/plain 404, so the page's .json()
  // rejects rather than returning a status to branch on.
  for (const [key, body, status] of [
    ['clock', { clockSet: false }, 200],
    ['unreadable', { offers: 0, counted: 0, setAside: 0, took: 0, median: null,
                     beforeClock: 0, unreadable: 'EIO', clockSet: true }, 200],
    ['rolled', { offers: 0, counted: 0, setAside: 0, took: 0, median: null,
                 beforeClock: 0, unreadable: null, rolled: true,
                 clockSet: true }, 200],
    ['early', { offers: 3, counted: 3, setAside: 0, took: 1, median: 18,
                beforeClock: 4, unreadable: null, rolled: false,
                clockSet: true }, 200],
    // One job taken whose mileage cost more than it paid.
    ['negative', { offers: 2, counted: 2, setAside: 0, took: 1, median: 9,
                   earned: -1.25, earnedCost: 5.25, beforeClock: 0,
                   unreadable: null, rolled: false, clockSet: true }, 200],
    // ...and a whole stretch of them, so the MEDIAN itself is below zero. A
    // rig with the IRS rate set and a run of short, far offers gets here, and
    // this line wrote "$-12/hr" — the shape the page has a comment refusing.
    ['redshift', { offers: 4, counted: 4, setAside: 0, took: 2, median: -12,
                   earned: -8.40, earnedCost: 14.0, beforeClock: 0,
                   unreadable: null, rolled: false, clockSet: true }, 200],
  ]) {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.route('**/api/today*', async (route) => {
      await route.fulfill(status === 404
        ? { status: 404, contentType: 'text/plain', body: 'not found' }
        : { status: 200, contentType: 'application/json',
            body: JSON.stringify(body) });
    });
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(300);
    out['shift_' + key] = await page.evaluate(() => {
      const s = document.getElementById('shift');
      return { hidden: s.hidden, text: (s.textContent || '').trim(), full: s.title || '' };
    });
    await page.close();
    await ctx.close();
  }

  // --- ...and when the endpoint stops answering -----------------------------
  stage = '...and when the endpoint stops answering';
  //
  // Asserting the line is hidden on a page that never got an answer proves
  // nothing: it starts hidden in the markup. The property that matters is that
  // figures which WERE on the panel come off it when they can no longer be
  // vouched for — an older build one git pull behind answers text/plain to an
  // unknown /api path, so .json() rejects rather than returning a status.
  {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    // Three answers in turn: figures, then a server error, then no such
    // route. The middle one is the ordinary failure — a 500, or the deadline
    // firing while the journal is parsed — and it used to blank the row for
    // the three minutes to the next poll with nothing in its place.
    let asks = 0;
    await page.route('**/api/today*', async (route) => {
      asks += 1;
      await route.fulfill(asks === 1
        ? { status: 200, contentType: 'application/json',
            body: JSON.stringify({ offers: 7, counted: 7, setAside: 0, took: 2,
                                   median: 19, beforeClock: 0,
                                   unreadable: null, rolled: false,
                                   clockSet: true }) }
        : asks === 2
        ? { status: 500, contentType: 'application/json',
            body: '{"ok":false}' }
        : { status: 404, contentType: 'text/plain', body: 'not found' });
    });
    await page.route('**/api/offers/mark', async (route) => {
      await route.fulfill({ status: 200, contentType: 'application/json',
                            body: '{"ok":true}' });
    });
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null,
                               { timeout: 10000 }).catch(() => {});
    const peek = () => page.evaluate(() => {
      const s = document.getElementById('shift');
      return { hidden: s.hidden, text: (s.textContent || '').trim(), full: s.title || '' };
    });
    await page.evaluate((r) => window.__es.push(r), READINGS.deducted);
    await page.evaluate(() => window.__es.push(
      { offer: { id: 'g1', pay: 8.04, minutes: 23, perHour: 14.71 }, at: 1 }));
    await page.waitForTimeout(300);
    out.shiftBefore = await peek();
    // Marking refetches, and this time the server answers 500.
    await page.click('#took', { timeout: 3000 }).catch(() => {});
    await page.waitForTimeout(500);
    out.shiftFailed = await peek();
    out.shiftFailedAsks = asks;
    // ...and unmarking refetches again, and this time the endpoint is not
    // there at all.
    await page.click('#took', { timeout: 3000 }).catch(() => {});
    await page.waitForTimeout(500);
    out.shiftLost = await peek();
    out.shiftLostAsks = asks;
    await page.close();
    await ctx.close();
  }

  // --- a page opened against a rig that stopped an hour ago ----------------
  stage = 'a page opened against a rig that stopped an hour ago';
  //
  // The seed and the SSE replay both hand over the last reading. The page used
  // to start its own staleness clocks at zero for both, so a dead rig's ACCEPT
  // was painted at full confidence: twelve seconds before it dimmed, twenty
  // before anything said how old it was.
  {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.addInitScript(
      STUB.replace('REPLAY_BODY', JSON.stringify(READINGS.deducted)));
    // The server is real, so /api/status is intercepted rather than faked
    // wholesale: everything else about the page stays as it ships.
    await page.route('**/api/status', async (route) => {
      const stale = Object.assign({}, READINGS.deducted, { at: 1 });
      await route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({ scanner: { running: true }, last: stale,
                               lastAgeMs: 3600000, heardAgeMs: 3600000,
                               // ...and which offer is on the record, which is
                               // the only way a page that has just opened can
                               // know: the socket replays the last reading, not
                               // the last offer.
                               // ...and whether it has already been marked.
                               // The button's state was page-local, so a
                               // reload offered to mark an offer that was
                               // already on the record — while the shift count
                               // beside it had already counted it.
                               offer: { id: 'seed-1', pay: 9.75, minutes: 21,
                                        perHour: 27.86, accepted: true },
                               offerAgeMs: 3600000,
                               status: { phase: 'scanning' } }),
      });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForTimeout(700);
    out.seedTook = await page.evaluate(() => {
      const t = document.getElementById('took');
      return { hidden: t.hidden, text: (t.textContent || '').trim(),
               pressed: t.getAttribute('aria-pressed') };
    });
    out.stale = {
      detail: await page.evaluate(LOOK, '#detail'),
      verdict: await page.evaluate(LOOK, '#verdictLabel'),
      dimmed: await page.evaluate(
        () => document.getElementById('verdict').classList.contains('stale')),
    };

    // ...and the same reading arriving as a replay on a reconnect, which the
    // page stamped as freshly read once per reconnect for as long as it stayed
    // open.
    await page.evaluate(() => window.__es.push(
      Object.assign({}, window.__replay, { replay: true, ageMs: 3600000 })));
    await page.waitForTimeout(200);
    out.replay = {
      detail: await page.evaluate(LOOK, '#detail'),
      dimmed: await page.evaluate(
        () => document.getElementById('verdict').classList.contains('stale')),
    };
    // A genuine live read clears it again — the point is an accurate clock,
    // not a permanently pessimistic one.
    await page.evaluate((r) => window.__es.push(r), READINGS.deducted);
    await page.waitForTimeout(200);
    out.fresh = {
      detail: await page.evaluate(LOOK, '#detail'),
      dimmed: await page.evaluate(
        () => document.getElementById('verdict').classList.contains('stale')),
      // Set apart from the diagnostics it shares a line with, or it is one
      // grey fragment among five and reads as "1517ms" does.
      age: await page.evaluate(() => {
        const el = document.querySelector('#detail .age');
        if (!el) return null;
        const cs = getComputedStyle(el);
        const line = getComputedStyle(document.getElementById('detail'));
        return { text: (el.textContent || '').trim(),
                 first: document.getElementById('detail').firstChild === el,
                 weight: Number(cs.fontWeight),
                 lineWeight: Number(line.fontWeight),
                 colour: cs.color, lineColour: line.color };
      }),
    };
    // Nothing arrives for three seconds. The age is the one figure on this
    // page that changes while the page sits still, and a clock that only
    // updates when a reading lands is a clock that says "just now" for as
    // long as the rig is broken.
    await page.waitForTimeout(3000);
    out.aged = await page.evaluate(
      () => (document.querySelector('#detail .age') || {}).textContent || '');
    await page.close();
    await ctx.close();
  }

  /* --- the map mode -------------------------------------------------------
   *
   * The third thing the picture pane can be, and the only one that reaches the
   * network. Two properties carry the weight here and they pull against each
   * other.
   *
   * NOTHING IS LOOKED UP UNTIL THE BUTTON IS PRESSED. Some of these places are
   * where customers live, the rig never sends them anywhere itself, and the
   * press is the whole of the driver's consent. A page that asked on load —
   * or on a remembered mode — would have moved that decision away from them.
   *
   * AND ONCE PRESSED, WHAT IS DRAWN IS THIS CARD. The pane is beside a verdict
   * about one offer; a map left standing over the next card's numbers is the
   * same confidently wrong answer the rest of this panel refuses.
   *
   * Leaflet is stubbed, so what gets drawn is observable. The geocoder is
   * stubbed at the network layer, so the page's own asking is the real thing. */
  // Hoisted out of the block below because two stages need it: the one that
  // drives the map, and the one that proves a stored map mode is refused.
  const MAPSTUB = `
      // What the offer line carries since the scanner put the card's own fix
      // on it: where the car was when the card came up, the gate's answer,
      // and the card's size — a 12 mi printed total, a yardstick. Spread into
      // the map stages' offers, and the held card into their holds: the held
      // order came up at the same fix and printed 9 mi in all, which reaches
      // Gorrel Springs Rd (7.9 mi off) on a straight line. Invented points.
      window.__CARD = { lat: 34.010, lon: -44.600, gpsAge: 1.2, gpsErr: 12.0,
                        gpsMode: 3, gpsOk: true, gpsWhy: null, miles: 12.0,
                        hasTotal: true, legs: 2, whole: true };
      window.__HELD = { lat: 34.010, lon: -44.600, gpsAge: 0.8, gpsErr: 12.0,
                        gpsMode: 3, gpsOk: true, gpsWhy: null, miles: 9.0,
                        hasTotal: true, legs: 2, whole: true };
      window.__lmap = null; window.__marks = []; window.__lines = [];
      window.__fit = null; window.__asked = []; window.__circles = [];
      // What drawHow draws of how each place was found — the card's discs,
      // the NucBox's candidates, a street's stretch — told apart by the class
      // the page gives them ('mv-how ...'), and kept apart from the marks,
      // lines and circles above so the checks on the job's own marks count
      // what they always counted. Drawn without that class, a candidate
      // lands among the marks and those counts go wrong.
      window.__how = [];
      // ...and a route's dark casing under it, and the P / D on a pin, kept
      // apart the same way: the counts of lines and marks above are of the
      // runs and the dots themselves.
      window.__casings = []; window.__letters = [];
      var how = function (o) { return !!(o && /\\bmv-how\\b/.test(o.className || '')); };
      var casing = function (o) { return !!(o && /\\bmv-casing\\b/.test(o.className || '')); };
      var into = function (list, x) {
        (how(x.opts) ? window.__how : casing(x.opts) ? window.__casings : window[list]).push(x); };
      window.L = {
        map: function (node) {
          // Where the view is and its zoom, so the follow's "is the dot in the
          // middle" can be asked of it: a flat projection at Leaflet's own
          // scale (256px a tile, 2^zoom tiles round the world), which is what
          // the question needs and no more. Leaflet's events are kept and
          // fired as Leaflet fires them: a zoom's zoomstart a moment AFTER
          // the call that asked for it, then moveend; a pan's moveend after
          // it; a drag only when the test fires one.
          var hands = {};
          window.__pans = [];
          window.__lmap = { node: node && node.id, centre: [33.94, -44.58], zoom: 11,
            on: function (ev, fn) { (hands[ev] = hands[ev] || []).push(fn); return this; },
            fire: function (ev) { (hands[ev] || []).forEach(function (fn) { fn({}); }); return this; },
            later: function (evs) { var m = this;
              setTimeout(function () { evs.forEach(function (ev) { m.fire(ev); }); }, 40); },
            setView: function (ll, z) { window.__view = ll; this.centre = ll;
              if (typeof z === 'number' && z !== this.zoom) { this.zoom = z;
                this.later(['zoomstart', 'moveend']); } else this.later(['moveend']);
              return this; },
            panTo: function (ll) { window.__pans.push([ll[0], ll[1], this.zoom]);
              this.centre = ll; this.later(['moveend']); return this; },
            getZoom: function () { return this.zoom; },
            getSize: function () { return { x: node.clientWidth, y: node.clientHeight }; },
            latLngToContainerPoint: function (ll) {
              var k = 256 * Math.pow(2, this.zoom) / 360;
              return { x: node.clientWidth / 2 + (ll[1] - this.centre[1]) * k,
                       y: node.clientHeight / 2 - (ll[0] - this.centre[0]) * k }; },
            // ...and the map's width when it was asked: a call made before the
            // pane changed size tells Leaflet nothing.
            invalidateSize: function () { window.__sized = (window.__sized || 0) + 1;
              window.__sizedW = (window.__sizedW || []).concat([node.clientWidth]); },
            removeLayer: function (g) {
              window.__marks = window.__marks.filter(function (m) { return m.group !== g; });
              window.__lines = window.__lines.filter(function (l) { return l.group !== g; });
              window.__circles = window.__circles.filter(function (c) { return c.group !== g; });
              window.__how = window.__how.filter(function (c) { return c.group !== g; });
              window.__casings = window.__casings.filter(function (c) { return c.group !== g; });
              window.__letters = window.__letters.filter(function (c) { return c.group !== g; });
            },
            // Framed on the bounds' middle at zoom 12, and a zoom: Leaflet
            // says zoomstart for the page's own fit as for a hand's.
            // ...every one of them kept, in order, so a check can count fits.
            fitBounds: function (b) { window.__fit = b;
              window.__fits = (window.__fits || []).concat([b]);
              var la = b.map(function (p) { return p[0]; }), lo = b.map(function (p) { return p[1]; });
              this.centre = [(Math.min.apply(null, la) + Math.max.apply(null, la)) / 2,
                             (Math.min.apply(null, lo) + Math.max.apply(null, lo)) / 2];
              this.zoom = 12; this.later(['zoomstart', 'moveend']); } };
          return window.__lmap;
        },
        tileLayer: function (url, o) { window.__tiles = { url: url, opts: o };
          return { addTo: function () { return this; } }; },
        layerGroup: function () { return { addTo: function () { return this; } }; },
        circleMarker: function (ll, opts) {
          var m = { ll: ll, opts: opts, group: null,
                    bindPopup: function (h) { this.popup = h; return this; },
                    bindTooltip: function (h) { this.leafletTip = h; return this; },
                    bringToBack: function () { this.atBack = true; return this; },
                    on: function (ev, fn) { (this.handlers = this.handlers || {})[ev] = fn;
                                            return this; },
                    addTo: function (g) { this.group = g; into('__marks', this);
                                          return this; } };
          return m; },
        polyline: function (pts, opts) {
          var l = { pts: pts, opts: opts, group: null,
                    bindPopup: function (h) { this.popup = h; return this; },
                    bindTooltip: function (h) { this.leafletTip = h; return this; },
                    bringToBack: function () { this.atBack = true; return this; },
                    on: function (ev, fn) { (this.handlers = this.handlers || {})[ev] = fn;
                                            return this; },
                    addTo: function (g) { this.group = g; into('__lines', this);
                                          return this; } };
          return l; },
        // The "you are here" accuracy circle, kept apart from the marks so the
        // checks on the four job marks count what they always counted.
        // The letter on a pin: a divIcon on a marker, as drawMap makes it.
        divIcon: function (o) { return o; },
        marker: function (ll, opts) {
          return { ll: ll, opts: opts, group: null,
                   addTo: function (g) { this.group = g; window.__letters.push(this);
                                         return this; } }; },
        circle: function (ll, opts) {
          var c = { ll: ll, opts: opts, group: null,
                    // What sizeDiscs sets: a disc bigger than the view is
                    // drawn at no opacity, and the last style set is kept.
                    setStyle: function (st) { this.style = st; return this; },
                    bindTooltip: function (h) { this.leafletTip = h; return this; },
                    bringToBack: function () { this.atBack = true; return this; },
                    on: function (ev, fn) { (this.handlers = this.handlers || {})[ev] = fn;
                                            return this; },
                    addTo: function (g) { this.group = g; into('__circles', this);
                                          return this; } };
          return c; }
      };
  `;

  {
    stage = 'the map mode';
    const PLACES = {
      "Chipotle (Tallett Pkwy)": [34.020, -44.580],
      "Belvan Rd, Harrowen":     [33.980, -44.500],
      "Gorrel Springs Rd":       [33.900, -44.640],
      // The reader is looking at a photograph of somebody's phone. What comes
      // back is whatever the OCR made of it, and these popups are the one
      // place on this page that builds markup from a string it did not write.
      "<b>Kroger</b> & Co \"Deli\"":  [34.030, -44.560],
      // Eighteen hundred miles away, and answered as confidently as the rest.
      // This is what a geocoder handed a misread street really does.
      "W Boise Ave":             [43.615, -116.202],
    };
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    // The journal, holding positions the detour must NOT be measured from.
    // Map view used to anchor on the newest row that carried a fix the gate
    // passed — another card's car, up to twenty minutes old. These are newer
    // than any card pushed below and miles from this card's own fix
    // (34.010, -44.600, on window.__CARD), so a page still asking the journal
    // puts the car in the wrong place.
    await page.route('**/api/journal*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ offers: [
        { id: 'newer', at: Date.now() + 60000, lat: 34.500, lon: -44.900,
          gpsAge: 0.4, gpsErr: 9.0, gpsMode: 3, gpsOk: true },
        { id: 'rough', at: Date.now() + 60000, lat: 34.300, lon: -44.300, gpsAge: 0.5,
          gpsErr: 129.2, gpsMode: 3, gpsOk: false, gpsWhy: 'rough' } ] }) }));
    await page.route('**/nominatim.openstreetmap.org/**', async (route) => {
      const u = new URL(route.request().url());
      const q = decodeURIComponent(u.searchParams.get('q') || '');
      await page.evaluate((s) => window.__asked.push(s), q).catch(() => {});
      const hit = PLACES[q];
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                      display_name: q }] : []) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    // An offer on the glass, and an order already in the car — which is the
    // only arrangement where the driver's question ("is this second one mostly
    // along the route I am going anyway") can be asked at all.
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd',
                 card: window.__HELD },
      offer: { id: 'o-map', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
               miles: 4.0, cost: 1.4, pickup: 'Chipotle (Tallett Pkwy)',
               dropoff: 'Belvan Rd, Harrowen',
               ...window.__CARD } }));
    await page.waitForTimeout(400);
    // BEFORE the press. Nothing may have been asked, and the pane is a
    // picture.
    out.mapBefore = await page.evaluate(() => ({
      asked: window.__asked.slice(),
      label: document.getElementById('viewMode').textContent.trim(),
      mapShown: getComputedStyle(document.getElementById('liveMap')).display !== 'none',
      stored: localStorage.getItem('uberscan.liveView') }));
    stage = 'the map mode: pressing through to it';
    await page.click('#viewMode');            // → scene
    await page.waitForTimeout(200);
    // What the scene offers next, which is the whole of how a driver finds
    // this mode at all: there is no new button in the bar to discover.
    out.mapMid = await page.evaluate(() => ({
      label: document.getElementById('viewMode').textContent.trim(),
      asked: window.__asked.slice() }));
    await page.click('#viewMode');            // → map
    // The moment after the switch, while the lookups are still going. Closing
    // the stream points the <img> at a blank pixel, and a blank pixel LOADS —
    // so the frame handler runs, over a map, and would rewrite this line to
    // "camera view · inset is what the reader sees". The geocoder is held to
    // one question a second, so that wrong caption sits on the glass for the
    // whole of the wait below.
    // 350ms is also a DEADLINE, and the wording measured here needs it to be
    // one: two of the three places are still in flight at this moment, and a
    // line that makes a claim about them is making it about a question that
    // has not been sent. A sample taken later would be reading a finished map.
    await page.waitForTimeout(350);
    out.mapWhileLoading = await page.evaluate(() => ({
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim(),
      mapShown: getComputedStyle(document.getElementById('liveMap')).display !== 'none' }));
    // Two lookups at a second apart, plus the journal fetch and the draw.
    await page.waitForTimeout(4200);
    out.mapOn = await page.evaluate(() => ({
      asked: window.__asked.slice(),
      label: document.getElementById('viewMode').textContent.trim(),
      pressed: document.getElementById('viewMode').getAttribute('aria-pressed'),
      mapShown: getComputedStyle(document.getElementById('liveMap')).display !== 'none',
      imgShown: getComputedStyle(document.getElementById('view')).display !== 'none',
      node: window.__lmap && window.__lmap.node,
      // Leaflet measures a pane of zero if it is asked before the pane is on
      // screen, and draws one tile in the corner for the rest of the session.
      sized: window.__sized || 0,
      tiles: (window.__tiles || {}).url || '',
      attribution: ((window.__tiles || {}).opts || {}).attribution || '',
      marks: window.__marks.map(function (m) {
        // Radius and opacity as well as colour: two of these pins are the same
        // colour by design — the held order's destination and this card's —
        // and until they were read back here nothing could see that they were
        // otherwise identical.
        return { ll: m.ll, fill: m.opts && m.opts.fillColor,
                 radius: m.opts && m.opts.radius,
                 op: m.opts && m.opts.fillOpacity,
                 // ...and the edge: the order in the car's ring is edged in
                 // its own colour, every other mark in the dark.
                 edge: m.opts && m.opts.color, weight: m.opts && m.opts.weight,
                 popup: String(m.popup || '').replace(/<[^>]*>/g, ' ')
                                             .replace(/\s+/g, ' ').trim() };
      }),
      lines: window.__lines.map(function (l) {
        return { pts: l.pts, colour: l.opts && l.opts.color,
                 dashed: !!(l.opts && l.opts.dashArray) };
      }),
      fit: window.__fit,
      // drawHow's layers, with no NucBox set: the public geocoder's one
      // answer has no list behind it, so only the two cards' discs.
      how: (window.__how || []).map(function (x) {
        return { cls: String((x.opts || {}).className || ''), ll: x.ll || null,
                 radius: (x.opts || {}).radius, colour: (x.opts || {}).color,
                 shown: x.mvShown };
      }),
      keyShown: !document.getElementById('mapKey').hidden,
      keyText: document.getElementById('mapKey').innerText.replace(/\s+/g, ' ').trim(),
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim(),
      // The remembered view. A map mode written here would ask a public
      // geocoder on the next page load with nobody pressing anything.
      stored: localStorage.getItem('uberscan.liveView') }));
    /* Easier to read (the driver: "can the map be made easier to read?").
       A Leaflet tile as Leaflet makes one — an <img class="leaflet-tile">
       in the tile pane inside the map — styled by the page's own rules: the
       camera picture's border and round corners reached it once, and drew
       the tile grid across the map as slate lines with a star where four
       corners met. And what drawMap put down: the letters on the pins, a
       casing under every run, the runs' weight, and the discs' edge. */
    out.readable = await page.evaluate(() => {
      const map = document.getElementById('liveMap');
      const pane = document.createElement('div');
      pane.className = 'leaflet-pane leaflet-tile-pane';
      const tile = document.createElement('img');
      tile.className = 'leaflet-tile';
      tile.style.width = tile.style.height = '256px';
      pane.appendChild(tile);
      map.appendChild(pane);
      const ts = getComputedStyle(tile), ps = getComputedStyle(pane);
      const res = {
        tileBorder: ts.borderTopWidth, tileRadius: ts.borderTopLeftRadius,
        paneFilter: ps.filter,
        letters: (window.__letters || []).map((l) => ({
          ll: l.ll, html: ((l.opts || {}).icon || {}).html,
          cls: ((l.opts || {}).icon || {}).className,
          deaf: (l.opts || {}).interactive === false })),
        casings: (window.__casings || []).length,
        // The violet legs' casings at the back, so they never band the run.
        underBack: (window.__casings || []).filter(
          (c) => /mv-casing-under/.test((c.opts || {}).className || '')).map((c) => !!c.atBack),
        violet: (window.__lines || []).filter(
          (l) => /\bmv-detour\b/.test(String((l.opts || {}).className || ''))).length,
        weights: (window.__lines || []).map((l) => (l.opts || {}).weight),
        discs: (window.__how || []).filter((h) => /mv-disc/.test((h.opts || {}).className))
          .map((h) => ({ weight: h.opts.weight, opacity: h.opts.opacity,
                         fill: h.opts.fillOpacity, style: h.style || null,
                         // Its radius on the stub's projection at the zoom
                         // the map is at, against the map's longer side.
                         rpx: h.opts.radius / 1609.344 / 69.0 * 256
                              * Math.pow(2, window.__lmap.zoom) / 360,
                         room: Math.max(map.clientWidth, map.clientHeight) })),
      };
      map.removeChild(pane);
      return res;
    });
    // Between offers, in Map view: the map takes the verdict's column, and
    // the card is back in the same render as the next offer.
    stage = 'the map mode: between offers';
    const wide = () => page.evaluate(() => {
      const app = document.getElementById('app').getBoundingClientRect();
      return { live: getComputedStyle(document.querySelector('.live')).display !== 'none',
               mapW: Math.round(document.getElementById('liveMap').getBoundingClientRect().width),
               appW: Math.round(app.width),
               barW: Math.round(document.querySelector('.bottombar').getBoundingClientRect().width),
               label: document.getElementById('verdictLabel').textContent.trim(),
               // ...and the order in the car's next stop, where the card shows it.
               next: ((n) => (n.hidden || !n.getBoundingClientRect().width ? null
                              : n.textContent.replace(/\s+/g, ' ').trim()))(document.getElementById('heldNext')) };
    });
    out.betweenOffer = await wide();
    await page.evaluate(() => { window.__sizedW = []; });
    await page.evaluate(() => window.__es.push(
      { ready: false, state: 'empty', track: null,
        holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd',
                   card: window.__HELD } }));
    await page.waitForTimeout(200);
    out.betweenNone = await wide();
    out.betweenSized = await page.evaluate(() => window.__sized || 0);
    // The widths Leaflet was told on that message: the map is redrawn (and
    // told) before render flips the page to between, so only setBetween's own
    // call is made at the new width.
    out.betweenSizedW = await page.evaluate(() => (window.__sizedW || []).slice());
    // A read starting over that screen — the motion gate re-reading the
    // navigation map, as it does every few seconds — keeps the map whole: the
    // owner's 17 Oct "flaps between full and half for offers that were not
    // there". The label proves the read is in progress (READING THE SCREEN).
    await page.evaluate(() => window.__es.push({ reading: true }));
    await page.waitForTimeout(200);
    out.betweenReadNav = await wide();
    // ...but after a reading with part of an offer on it (a payout, no
    // time), the next read is the card's: the column comes back for it.
    await page.evaluate(() => window.__es.push(
      { ready: false, state: 'empty', track: null, pay: 9.5,
        holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd',
                   card: window.__HELD } }));
    await page.waitForTimeout(150);
    await page.evaluate(() => window.__es.push({ reading: true }));
    await page.waitForTimeout(200);
    out.betweenReadPart = await wide();
    // Back to the empty screen, read to its end, for what follows.
    await page.evaluate(() => window.__es.push(
      { ready: false, state: 'empty', track: null,
        holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd',
                   card: window.__HELD } }));
    await page.waitForTimeout(200);
    out.betweenReadDone = await wide();
    // ...and not between while the card has something to say: the Trip
    // Planner's stops on it give the verdict's column back. Then cleared.
    await page.evaluate(() => window.__es.push({ planner: { stops: [
      { kind: 'dropoff', orders: 1, name: 'Pat Q.', expectedBy: 978, street: '4821 Kestrel Dr',
        city: 'Harrowen', state: 'GA', zip: null, line: '4821 Kestrel Dr, Harrowen' }],
      unfiled: null, asked: true, ms: null, at: 41 } }));
    await page.waitForTimeout(200);
    out.betweenStops = await wide();
    await page.evaluate(() => window.__es.push({ planner: { stops: [], unfiled: null,
                                                            asked: true, ms: null, at: 42 } }));
    await page.waitForTimeout(200);
    // The offer, and in the same task as the push: no wait at all.
    out.betweenBack = await page.evaluate(() => {
      window.__es.push({
        ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
        minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
        holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd',
                   card: window.__HELD },
        offer: { id: 'o-map', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
                 miles: 4.0, cost: 1.4, pickup: 'Chipotle (Tallett Pkwy)',
                 dropoff: 'Belvan Rd, Harrowen', ...window.__CARD } });
      return { live: getComputedStyle(document.querySelector('.live')).display !== 'none',
               label: document.getElementById('verdictLabel').textContent.trim() };
    });
    await page.waitForTimeout(600);
    // ...and the frames stop. Thirty a second down a phone hotspot for a
    // picture nobody can see is a cost that only shows up as a bill.
    stage = 'the map mode: the picture stops being fetched';
    let framesWhileMapped = 0;
    // A real one pixel, not a byte of rubbish: a frame that fails to decode
    // fires the error path, which reports a camera that has stopped and takes
    // the pane down with it — so the check below on the picture coming back
    // would have been measuring the harness.
    await page.route('**/api/frame.*', (route) => {
      framesWhileMapped++;
      return route.fulfill({ status: 200, contentType: 'image/gif',
        body: Buffer.from('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7', 'base64') });
    });
    await page.waitForTimeout(900);
    out.mapFrames = framesWhileMapped;
    // A frame that FAILS while the map is up. Reachable: switching to the map
    // points the <img> at a blank pixel, and a still request that was already
    // in flight is aborted by that — which Chrome reports as an error on the
    // element. Unguarded, that runs noFrameYet, which adds `gone`; `gone`
    // hands the whole panel to the verdict, so a camera hiccup takes the map
    // down and leaves the driver a button reading ⛶ Phone over half an empty
    // screen. Dispatched directly rather than raced for, because the timing
    // that produces it is the browser's and not this suite's to arrange.
    stage = 'the map mode: a frame that fails underneath it';
    await page.evaluate(() => document.getElementById('view')
                                .dispatchEvent(new Event('error')));
    await page.waitForTimeout(250);
    out.mapOnError = await page.evaluate(() => ({
      gone: document.getElementById('viewWrap').classList.contains('gone'),
      mapShown: getComputedStyle(document.getElementById('liveMap')).display !== 'none',
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim(),
      marks: (window.__marks || []).length }));
    // A NEW card, while the map is up. The pins must follow it.
    stage = 'the map mode: the next card';
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 22.0, grossPerHour: 27.0, pay: 8.0,
      minutes: 16.0, miles: 3.0, cost: 1.0, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd',
                 card: window.__HELD },
      offer: { id: 'o-map-2', pay: 8.0, minutes: 16.0, billedMinutes: 16.0,
               miles: 3.0, cost: 1.0, pickup: 'Belvan Rd, Harrowen',
               dropoff: 'Chipotle (Tallett Pkwy)',
               ...window.__CARD } }));
    await page.waitForTimeout(2500);
    out.mapNext = await page.evaluate(() => ({
      marks: window.__marks.map(function (m) {
        return { ll: m.ll, fill: m.opts && m.opts.fillColor,
                 radius: m.opts && m.opts.radius,
                 op: m.opts && m.opts.fillOpacity,
                 popup: String(m.popup || '').replace(/<[^>]*>/g, ' ')
                                             .replace(/\s+/g, ' ').trim() };
      }),
      // Both cards name the same two places, so nothing new may be asked: the
      // answers are remembered on the device and that is what makes a map free
      // to re-check.
      asked: window.__asked.slice(),
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim() }));
    /* Why a pin is missing, in the kinds this project keeps apart everywhere
       else. "The card named nowhere to collect it" is about the CARD; "the
       geocoder found nothing" is about the rig's reading; "the geocoder could
       not be reached" is about the tunnel on I-98. One sentence for all three
       is how a driver in a dead spot gets told their streets do not exist. */
    stage = 'the map mode: a pickup that cannot be placed';
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 24.0, grossPerHour: 29.0, pay: 9.0,
      minutes: 18.0, miles: 3.0, cost: 1.0, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd',
                 card: window.__HELD },
      offer: { id: 'o-map-3', pay: 9.0, minutes: 18.0, billedMinutes: 18.0,
               miles: 3.0, cost: 1.0, pickup: 'Unfindable Rd, Atlantis',
               dropoff: 'Belvan Rd, Harrowen',
               ...window.__CARD } }));
    // The LAST card's pins must not sit under this card's numbers while these
    // lookups run. o-map-2's pickup was Belvan Rd, drawn green; o-map-3 has no
    // placeable pickup of its own, so any green pin on the glass from here on
    // belongs to the card before it. The only teardown used to be inside the
    // settled draw, so that pin stood for the whole walk — and on a card with
    // three fresh places that is six seconds of the previous offer's route
    // under this offer's figures.
    //
    // Given a short deadline on purpose: this is a question about what is on
    // the glass EARLY, and a check that waits long enough always passes.
    out.mapStale = await page.evaluate(`(async () => {
      var until = Date.now() + 900;
      while (Date.now() < until) {
        var m = window.__marks || [];
        if (m.length && !m.some(function (x) {
              return x.opts && x.opts.fillColor === '#17c964'; })) return true;
        await new Promise(function (r) { setTimeout(r, 40); });
      }
      return false;
    })()`)
    await page.waitForTimeout(2600);
    out.mapUnplaceable = await page.evaluate(
      () => ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim());

    stage = 'the map mode: a card that names no pickup';
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 24.0, grossPerHour: 29.0, pay: 9.0,
      minutes: 18.0, miles: 3.0, cost: 1.0, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd',
                 card: window.__HELD },
      offer: { id: 'o-map-4', pay: 9.0, minutes: 18.0, billedMinutes: 18.0,
               miles: 3.0, cost: 1.0, dropoff: 'Belvan Rd, Harrowen',
               ...window.__CARD } }));
    await page.waitForTimeout(1800);
    out.mapNoPickup = await page.evaluate(
      () => ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim());

    /* A pickup the geocoder answered two states away. Nothing about that answer
       says it is wrong — it has a name, a type and coordinates like any other —
       and the pane has too few places for the whole-shift vote, which with two
       points is their own midpoint and accuses both. The car's measured fix is
       what settles it.

       The pin is still DRAWN, in the colour that says it cannot be right, and
       the figure the mode exists to produce is withheld: a coordinate invented
       from a misread street, turned into a distance, turned into a number on
       the panel, is the exact failure map-view.js's header refuses. */
    stage = 'the map mode: a pickup two states away';
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 26.0, grossPerHour: 31.0, pay: 11.0,
      minutes: 19.0, miles: 3.5, cost: 1.1, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd',
                 card: window.__HELD },
      offer: { id: 'o-stray', pay: 11.0, minutes: 19.0, billedMinutes: 19.0,
               miles: 3.5, cost: 1.1, pickup: 'W Boise Ave',
               dropoff: 'Belvan Rd, Harrowen',
               ...window.__CARD } }));
    await page.waitForTimeout(2600);
    out.mapStray = await page.evaluate(() => ({
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim(),
      marks: (window.__marks || []).length,
      reds: (window.__marks || []).filter(function (m) {
        return m.opts && m.opts.fillColor === '#f31260'; }).length,
      popups: (window.__marks || []).map(function (m) { return String(m.popup || ''); }) }));

    stage = 'the map mode: a place name the reader made up';
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 24.0, grossPerHour: 29.0, pay: 9.0,
      minutes: 18.0, miles: 3.0, cost: 1.0, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd',
                 card: window.__HELD },
      offer: { id: 'o-map-5', pay: 9.0, minutes: 18.0, billedMinutes: 18.0,
               miles: 3.0, cost: 1.0, pickup: '<b>Kroger</b> & Co "Deli"',
               dropoff: 'Belvan Rd, Harrowen',
               ...window.__CARD } }));
    await page.waitForTimeout(2600);
    // The RAW popup, tags and all — the checks elsewhere strip markup before
    // looking, which is exactly what would hide this.
    out.mapRawPopups = await page.evaluate(
      () => (window.__marks || []).map(function (m) { return String(m.popup || ''); }));

    /* A card that names nowhere, arriving while the map is up. The previous
       card's pins must come DOWN — this is the commonest card there is, 129 of
       the driver's own 272, so the path that draws nothing is the path that was
       leaving a green "pick this one up" dot and a drawn route from an offer
       that is no longer on screen, under the new card's numbers. */
    stage = 'the map mode: a card that names nowhere, after one that did';
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 21.0, grossPerHour: 25.0, pay: 7.0,
      minutes: 15.0, miles: 2.0, cost: 0.7, target: 25, band: 15, holding: null,
      offer: { id: 'o-map-6', pay: 7.0, minutes: 15.0, billedMinutes: 15.0,
               miles: 2.0, cost: 0.7,
               ...window.__CARD } }));
    await page.waitForTimeout(900);
    out.mapWentBlank = await page.evaluate(() => ({
      marks: (window.__marks || []).length,
      lines: (window.__lines || []).length,
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim() }));

    /* ...and BACK to the map on the same card. Leaving is three presses round
       the cycle, and on the way out sawAFrame rewrites this row to "camera
       view · inset is what the reader sees". Coming back returns early — there
       is nothing to redraw — so without re-stating the line the pins sit on
       the glass under a caption for a picture, and the one figure this mode
       exists to produce is gone with nothing saying so. */
    stage = 'the map mode: round the cycle and back in';
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd',
                 card: window.__HELD },
      offer: { id: 'o-map-7', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
               miles: 4.0, cost: 1.4, pickup: 'Chipotle (Tallett Pkwy)',
               dropoff: 'Belvan Rd, Harrowen',
               ...window.__CARD } }));
    await page.waitForTimeout(2600);
    out.mapBeforeRound = await page.evaluate(
      () => ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim());
    await page.click('#viewMode');          // map -> phone
    await page.waitForTimeout(250);
    await page.click('#viewMode');          // phone -> scene
    await page.waitForTimeout(250);
    await page.evaluate(() => { window.__fit = null; });
    await page.click('#viewMode');          // scene -> map again
    await page.waitForTimeout(700);
    out.mapRoundTrip = await page.evaluate(() => ({
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim(),
      marks: (window.__marks || []).length,
      // A driver who nudged the map with the mouse and lost the pins had no
      // control anywhere that brought them back. This button is now that
      // control, so coming back has to re-fit.
      refit: !!window.__fit }));

    /* The drawing of how each place was found THROWS — as it does when this
       live.html runs against an older map-view.js, which sw.js allows: it
       revalidates each file on its own, and the old one has no discShape.
       What must survive is everything else: the car, the pins, the runs and
       the line under the map, exactly as for the same card a moment ago —
       and nothing of the drawing left half done. */
    stage = 'the map mode: drawing how places were found throws';
    out.mapHowThrew = await page.evaluate(async () => {
      // Part-way, which is the harder case: this card's disc is made, and
      // the held card's throws, every time it is drawn.
      const MV = window.MapView, kept = MV.discShape;
      let calls = 0;
      MV.discShape = function (d) {
        if (++calls % 2 === 0) throw new TypeError('MV.discShape is not a function');
        return kept(d);
      };
      const errs = [];
      const was = console.error;
      console.error = function () { errs.push([].slice.call(arguments).join(' ')); };
      window.__es.push({
        ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
        minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
        holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd',
                   card: window.__HELD },
        offer: { id: 'o-map-8', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
                 miles: 4.0, cost: 1.4, pickup: 'Chipotle (Tallett Pkwy)',
                 dropoff: 'Belvan Rd, Harrowen',
                 ...window.__CARD } });
      await new Promise((r) => setTimeout(r, 2600));
      MV.discShape = kept;
      console.error = was;
      const key = document.getElementById('mapKey');
      return {
        marks: (window.__marks || []).map((m) => m.ll),
        lines: (window.__lines || []).length,
        how: (window.__how || []).length,
        fit: (window.__fit || []).length,
        note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim(),
        key: key.hidden ? null
          : [].slice.call(key.querySelectorAll('.k-all, .k-fail'))
              .filter((e) => !e.hidden).map((e) => e.textContent.replace(/\s+/g, ' ').trim()),
        logged: errs.length };
    });

    // ...and back out, which also has to give the picture back.
    stage = 'the map mode: back to the picture';
    await page.click('#viewMode');
    await page.waitForTimeout(400);
    out.mapOff = await page.evaluate(() => ({
      label: document.getElementById('viewMode').textContent.trim(),
      mapShown: getComputedStyle(document.getElementById('liveMap')).display !== 'none',
      imgShown: getComputedStyle(document.getElementById('view')).display !== 'none',
      stored: localStorage.getItem('uberscan.liveView') }));
    await page.close();
  }

  /* --- the held end, from the press --------------------------------------
   *
   * The driver's report: "I accepted a delivery, it mapped the drop off
   * address but it did not hold those pins when it scanned a doordash card."
   * The messages in the order the rig sends them — a reading, then its offer
   * line with no `ready` — with the server's own shapes: the mark reply's
   * `held` and a ⌖ read filed onto the hold carrying `holding` (heldForPanel
   * in server.js; test_server holds the server to both). The ⌖ read is the
   * shape the rig really held on shift, OCR litter in front of the door, on a
   * made-up street: the stub answers only the clean address, as a geocoder
   * does. Then a DoorDash card that names nowhere, a not-ready reading and a
   * heartbeat: none of them may take the held pin off the glass. */
  {
    const HELD_AT = '1610 Pverel Blvd, Kestrelton, GA 90744';
    const LITTER = 'ss be 4 ' + HELD_AT;
    const ANSWERS = { "Chipotle (Tallett Pkwy)": [34.020, -44.580],
                      "Gorrel Springs Rd": [33.900, -44.640] };
    ANSWERS[HELD_AT] = [33.990, -44.620];
    const run = async (name, cardDrop, script, replyMore) => {
      stage = 'the held end: ' + name;
      const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                                .then((c) => c.newPage());
      await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
      await page.addInitScript(MAPSTUB);
      await page.route('**/api/status*', (route) => route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({ last: null, lastAgeMs: null, heardAgeMs: 900,
                               offer: null, holding: null }) }));
      await page.route('**/api/journal*', (route) => route.fulfill({
        status: 200, contentType: 'application/json', body: '{"offers":[]}' }));
      await page.route('**/api/today*', (route) => route.fulfill({
        status: 200, contentType: 'application/json', body: '{}' }));
      const heldCard = { lat: 34.010, lon: -44.600, gpsAge: 0.8, gpsErr: 12.0,
                         gpsMode: 3, gpsOk: true, gpsWhy: null, miles: 9.0,
                         hasTotal: true, legs: 2, whole: true };
      await page.route('**/api/offers/mark', (route) => route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify(Object.assign({ ok: true, holding: true,
          held: { pay: 18.09, minutes: 38, dropoff: cardDrop, card: heldCard } },
          replyMore || {})) }));
      await page.route('**/nominatim.openstreetmap.org/**', (route) => {
        const q = decodeURIComponent(new URL(route.request().url()).searchParams.get('q') || '');
        const hit = ANSWERS[q];
        return route.fulfill({ status: 200, contentType: 'application/json',
          body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                        display_name: q }] : []) });
      });
      await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
      await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
      await page.waitForTimeout(300);
      const push = (m) => page.evaluate((x) => {
        if (x.offer) Object.assign(x.offer, window.__CARD);
        window.__es.push(x);
      }, m);
      // What a pin says it is, which is what the driver reads off it.
      const pins = () => page.evaluate(() => window.__marks.map((m) =>
        String(m.popup || '').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim()));
      const res = {};
      await push({ ready: true, state: 'go', perHour: 30, grossPerHour: 36, pay: 18.09,
                   minutes: 38, miles: 6, cost: 2.1, target: 25, band: 15,
                   holding: null, stack: null });
      await push({ offer: { id: 'took-me', pay: 18.09, minutes: 38, billedMinutes: 38,
                            miles: 6, cost: 2.1, pickup: 'Chipotle (Tallett Pkwy)',
                            dropoff: cardDrop } });
      await page.click('#viewMode');
      await page.waitForTimeout(150);
      await page.click('#viewMode');
      await page.waitForTimeout(3200);
      await page.click('#took');
      await page.waitForTimeout(2600);
      res.took = await pins();
      await script(push, pins, res, page);
      await page.close();
      return res;
    };
    const HOLD = (drop) => ({ pay: 18.09, minutes: 38, dropoff: drop,
                              card: { lat: 34.010, lon: -44.600, gpsAge: 0.8, gpsErr: 12.0,
                                      gpsMode: 3, gpsOk: true, gpsWhy: null, miles: 9.0,
                                      hasTotal: true, legs: 2, whole: true } });
    const dd = async (push, drop) => {
      // A DoorDash card the reader rescued: a ready reading carrying the hold
      // (withStack), then its offer line, naming nowhere.
      await push({ ready: true, state: 'warn', perHour: 20, grossPerHour: 24, pay: 6.5,
                   minutes: 25, miles: 3, cost: 1, target: 25, band: 15, cropFrom: 'card',
                   holding: HOLD(drop), stack: null });
      await push({ offer: { id: 'dd-next', pay: 6.5, minutes: 25, billedMinutes: 25,
                            miles: 3, cost: 1, pickup: null, dropoff: null } });
    };
    // The card named nowhere; the end came off ⌖ after the accept.
    out.heldPress = await run('a ⌖ read after ✓ Took', null, async (push, pins, res, page) => {
      await push({ dropoff: { line: LITTER, asked: true }, holding: HOLD(LITTER) });
      await page.waitForTimeout(2600);
      res.read = await pins();
      await dd(push, LITTER);
      await page.waitForTimeout(2600);
      res.dd = await pins();
      await push({ ready: false, state: 'empty', track: null });
      await push({ alive: true, gps: null });
      await page.waitForTimeout(800);
      res.after = await pins();
      res.note = await page.evaluate(() => ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim());
      /* The GPS drop, from the panel's side (gpsArrival in server.js): a beat
         that says the car is at the held order's door, and then the server's
         word that it put the order down because the car left it. */
      const row = () => page.evaluate(() => ({
        health: document.getElementById('health').textContent.replace(/\s+/g, ' ').trim(),
        dropShown: !document.getElementById('drop').hidden }));
      // The row is the heartbeat's, and says nothing over a socket that has
      // not opened: open it, as the health stage does.
      await page.evaluate(() => { if (window.__es && window.__es.onopen) window.__es.onopen(); });
      await push({ alive: true, gps: null, atDropoff: true });
      await page.waitForTimeout(400);
      res.atDoor = await row();
      await push({ gpsDrop: { at: 1, saidForMs: 60000 } });
      await push({ alive: true, gps: null });
      await page.waitForTimeout(2600);
      res.gpsDown = await row();
      res.gpsDownPins = await pins();
    });
    // The card named its end, and the next card's offer line is the first
    // message after ✓ Took — the reply is the only thing that said the hold.
    out.heldTook = await run('the card\'s own end', 'Gorrel Springs Rd',
                             async (push, pins, res, page) => {
      await push({ offer: { id: 'dd-bare', pay: null, minutes: null, miles: null,
                            pickup: null, dropoff: null } });
      await page.waitForTimeout(2600);
      res.bare = await pins();
      // This Took put another order down (server.js writes its drop row
      // `by: 'replaced'`), which the mark reply says as well as the stream:
      // on the status row at the next beat.
      await page.evaluate(() => { if (window.__es && window.__es.onopen) window.__es.onopen(); });
      await push({ alive: true, gps: null });
      await page.waitForTimeout(300);
      res.health = await page.evaluate(
        () => document.getElementById('health').textContent.replace(/\s+/g, ' ').trim());
    }, { replaced: { at: 1, saidForMs: 60000 } });
    // The order runs out on its own clock (holdEnds in server.js): nobody
    // pressed anything and no reading comes, and the first beat after says
    // `holding: null`, as the server's beat does when what is held changed.
    out.heldExpiry = await run('the order expiring on its own clock', 'Gorrel Springs Rd',
                               async (push, pins, res, page) => {
      const row = () => page.evaluate(() => ({
        dropShown: !document.getElementById('drop').hidden,
        stackShown: !document.getElementById('stack').hidden
          && document.getElementById('stack').textContent.trim() !== '' }));
      await page.evaluate(() => { if (window.__es && window.__es.onopen) window.__es.onopen(); });
      await push({ ready: true, state: 'go', perHour: 30, grossPerHour: 36, pay: 9.5,
                   minutes: 20, miles: 4, cost: 1.2, target: 25, band: 15,
                   holding: HOLD('Gorrel Springs Rd'),
                   stack: { pay: 27.59, worst: 21.1, best: 28.4, minMinutes: 38,
                            maxMinutes: 58, leftMinutes: 20, state: 'warn', sure: true,
                            ends: 'near' } });
      await page.waitForTimeout(600);
      res.before = await row();
      res.pinsBefore = await pins();
      await push({ alive: true, gps: null, atDropoff: false, heldEnd: null, holding: null });
      await page.waitForTimeout(600);
      res.after = await row();
      res.pinsAfter = await pins();
    });
  }

  /* --- a door from a tap ---------------------------------------------------
   *
   * DoorDash's place popup gave the card being screened its store's door
   * (server.js popupArrived): the offer line carries `pickupAddr`, from
   * `popup`, beside the card's own name for the store with its street cut
   * off. Map view searches the door in place of that name, pins it, measures
   * the figure to it, and says "addr from tap". The stub answers the door and
   * the held order's end and nothing else, as a geocoder handed the card's
   * own text would. Made-up store and door. */
  {
    stage = 'the map: a door from a tap';
    const DOOR = '1200 Fable W Lantern Pkwy NW, Tellmoor, GA 90744';
    const CARD_TEXT = 'S &, Lark Owl Pizza ; 1200 Fable Parkway Nort';
    const ANSWERS = { 'Gorrel Springs Rd': [33.900, -44.640] };
    ANSWERS[DOOR] = [34.020, -44.580];
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ last: null, lastAgeMs: null, heardAgeMs: 900, offer: null,
        holding: { pay: 18.09, minutes: 38, dropoff: 'Gorrel Springs Rd', holdId: 'h-tap@1',
                   card: { lat: 34.010, lon: -44.600, gpsAge: 0.8, gpsErr: 12.0, gpsMode: 3,
                           gpsOk: true, gpsWhy: null, miles: 9.0, hasTotal: true, legs: 2,
                           whole: true } } }) }));
    await page.route('**/api/journal*', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: '{"offers":[]}' }));
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: '{}' }));
    await page.route('**/nominatim.openstreetmap.org/**', async (route) => {
      const q = decodeURIComponent(new URL(route.request().url()).searchParams.get('q') || '');
      await page.evaluate((x) => window.__asked.push(x), q).catch(() => {});
      const hit = ANSWERS[q];
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                      display_name: q }] : []) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(300);
    const push = (m) => page.evaluate((x) => {
      if (x.offer) Object.assign(x.offer, window.__CARD);
      window.__es.push(x);
    }, m);
    await push({ ready: true, state: 'warn', perHour: 20, grossPerHour: 24, pay: 7.75,
                 minutes: 30, miles: 7.8, cost: 2.3, target: 25, band: 15, stack: null,
                 holding: { pay: 18.09, minutes: 38, dropoff: 'Gorrel Springs Rd',
                            holdId: 'h-tap@1',
                            card: { lat: 34.010, lon: -44.600, gpsAge: 0.8, gpsErr: 12.0,
                                    gpsMode: 3, gpsOk: true, gpsWhy: null, miles: 9.0,
                                    hasTotal: true, legs: 2, whole: true } } });
    await push({ offer: { id: 'dd-tap', pay: 7.75, minutes: 30, billedMinutes: 34, miles: 7.8,
                          cost: 2.3, pickup: CARD_TEXT, dropoff: null, app: 'doordash',
                          pickupAddr: { value: DOOR, from: 'popup', conf: 3, at: 1,
                                        screen: 'dd.placePopup', name: 'Lark Owl Pizza' } } });
    await page.click('#viewMode');
    await page.waitForTimeout(150);
    await page.click('#viewMode');
    await page.waitForTimeout(3200);
    out.tapDoor = await page.evaluate(() => ({
      asked: window.__asked.slice(),
      pins: window.__marks.map((m) => String(m.popup || '').replace(/<[^>]*>/g, ' ')
        .replace(/\s+/g, ' ').trim()),
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim() }));
    await page.close();
  }

  /* --- a door off the card -------------------------------------------------
   *
   * DoorDash's stops card printed the store's address under its name (the
   * owner's 17 Oct shift): the offer line carries `pickupLine` beside
   * `pickup`, the name, and no tap. Map view searches the door, not the name
   * — a chain's name in the disc was "too many to be sure" and no pin — and
   * pins it, measures the figure to it, and says nothing of a tap, because
   * there was none. The stub answers the door, the NAME and the held order's
   * end, so a page that asked the name would pin it. Invented store and door. */
  {
    stage = 'the map: a door off the card';
    const DOOR = '2530 Kestrel Plains Road, Harrowen, GA 90666';
    const NAME = 'Lark Owl Grill';
    const ANSWERS = { 'Gorrel Springs Rd': [33.900, -44.640] };
    ANSWERS[DOOR] = [34.020, -44.580];
    ANSWERS[NAME] = [34.050, -44.610];
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ last: null, lastAgeMs: null, heardAgeMs: 900, offer: null,
        holding: { pay: 18.09, minutes: 38, dropoff: 'Gorrel Springs Rd', holdId: 'h-door@1',
                   card: { lat: 34.010, lon: -44.600, gpsAge: 0.8, gpsErr: 12.0, gpsMode: 3,
                           gpsOk: true, gpsWhy: null, miles: 9.0, hasTotal: true, legs: 2,
                           whole: true } } }) }));
    await page.route('**/api/journal*', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: '{"offers":[]}' }));
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: '{}' }));
    await page.route('**/nominatim.openstreetmap.org/**', async (route) => {
      const q = decodeURIComponent(new URL(route.request().url()).searchParams.get('q') || '');
      await page.evaluate((x) => window.__asked.push(x), q).catch(() => {});
      const hit = ANSWERS[q];
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                      display_name: q }] : []) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(300);
    const push = (m) => page.evaluate((x) => {
      if (x.offer) Object.assign(x.offer, window.__CARD);
      window.__es.push(x);
    }, m);
    await push({ ready: true, state: 'warn', perHour: 20, grossPerHour: 24, pay: 7.70,
                 minutes: 18, miles: 2.4, cost: 0.7, target: 25, band: 15, stack: null,
                 holding: { pay: 18.09, minutes: 38, dropoff: 'Gorrel Springs Rd',
                            holdId: 'h-door@1',
                            card: { lat: 34.010, lon: -44.600, gpsAge: 0.8, gpsErr: 12.0,
                                    gpsMode: 3, gpsOk: true, gpsWhy: null, miles: 9.0,
                                    hasTotal: true, legs: 2, whole: true } } });
    await push({ offer: { id: 'dd-door', pay: 7.70, minutes: 18, billedMinutes: 18, miles: 2.4,
                          cost: 0.7, pickup: NAME, pickupLine: DOOR, dropoff: null,
                          endRefused: true, app: 'doordash' } });
    await page.click('#viewMode');
    await page.waitForTimeout(150);
    await page.click('#viewMode');
    await page.waitForTimeout(3200);
    out.cardDoor = await page.evaluate(() => ({
      asked: window.__asked.slice(),
      pins: window.__marks.map((m) => String(m.popup || '').replace(/<[^>]*>/g, ' ')
        .replace(/\s+/g, ' ').trim()),
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim() }));
    await page.close();
  }

  /* --- you are here --------------------------------------------------------
   *
   * The heartbeat's newest fix, drawn on the map as a dot inside a circle the
   * size of its own error, with "±N m · N s old" in the corner. The gate's
   * answer comes with the fix from rpi/gps.py and the page only reads it: a
   * rough fix is no dot and a reason, a stale one is grey. The view is fitted
   * to include it on the way in, and after that goes after a fresh dot only
   * when it moves out of the middle of the map — at the zoom the map is at —
   * until a hand on the map stops it and ⛶ Map round again starts it. Harrowen Square
   * and points by it: public places, invented fixes. */
  {
    stage = 'the map mode: you are here';
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    await page.route('**/api/journal*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ offers: [] }) }));
    await page.route('**/nominatim.openstreetmap.org/**', (route) => {
      const u = new URL(route.request().url());
      const q = decodeURIComponent(u.searchParams.get('q') || '');
      const hit = { 'Chipotle (Tallett Pkwy)': [34.020, -44.580],
                    'Belvan Rd, Harrowen': [33.980, -44.500] }[q];
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                      display_name: q }] : []) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    const beat = (fix) => window.__es.push({ alive: true,
      gps: { state: 'ok', ageSeconds: 0.6, fix: fix } });
    const GOOD = { lat: 33.9526, lon: -44.5499, gpsAge: 0.6, gpsErr: 27.8,
                   gpsMode: 3, gpsOk: true, gpsWhy: null, freshFor: 19.4 };
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      offer: { id: 'o-here', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
               miles: 4.0, cost: 1.4, pickup: 'Chipotle (Tallett Pkwy)',
               dropoff: 'Belvan Rd, Harrowen' } }));
    await page.evaluate(beat, GOOD);
    const look = () => {
      const n = document.getElementById('hereNote');
      return {
        note: n.hidden ? null : n.textContent.trim(),
        grey: n.classList.contains('grey'),
        circles: (window.__circles || []).map(function (c) {
          return { ll: c.ll, radius: c.opts && c.opts.radius,
                   colour: c.opts && c.opts.color }; }),
        dots: (window.__marks || []).filter(function (m) {
          return /you are here/.test(String(m.popup || '')); })
          .map(function (m) { return m.ll; }),
        fit: window.__fit, view: window.__view || null,
        pans: (window.__pans || []).slice(),
        zoom: window.__lmap ? window.__lmap.zoom : null };
    };
    // The view put where the test wants it, at zoom 14, and what moved it
    // forgotten. Then a point `share` of the map's height north of the
    // centre, measured on the page's own map: 0.2 is inside the middle
    // three-fifths, 0.45 is outside it, whatever size the panel gives it.
    const putView = (at) => {
      window.__lmap.centre = at; window.__lmap.zoom = 14;
      window.__pans = []; window.__fit = null; window.__view = null;
    };
    const north = (share) => {
      const m = window.__lmap;
      const k = 256 * Math.pow(2, m.zoom) / 360;
      return m.centre[0] + share * document.getElementById('liveMap').clientHeight / k;
    };
    const FROM = [33.9526, -44.5499];
    // Before Map view: a beat with a fix draws nothing and says nothing.
    await page.waitForTimeout(300);
    out.hereBefore = await page.evaluate(look);
    await page.click('#viewMode');            // → scene
    await page.waitForTimeout(150);
    await page.click('#viewMode');            // → map
    await page.waitForTimeout(3000);          // two lookups, a second apart
    out.hereOn = await page.evaluate(look);
    // The car moves a little, inside the middle of the map: the dot moves,
    // the map does not.
    await page.evaluate(putView, FROM);
    const near = await page.evaluate(north, 0.2);
    await page.evaluate(beat, Object.assign({}, GOOD, { lat: near }));
    await page.waitForTimeout(300);
    out.hereInside = Object.assign(await page.evaluate(look), { lat: near });
    // The same card read again, as the scanner sends it on every frame that
    // still shows it: a message, and the same card, so nothing to fit.
    await page.evaluate(() => { window.__fit = null; window.__view = null; });
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      offer: { id: 'o-here', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
               miles: 4.0, cost: 1.4, pickup: 'Chipotle (Tallett Pkwy)',
               dropoff: 'Belvan Rd, Harrowen' } }));
    await page.waitForTimeout(300);
    out.hereSameCard = await page.evaluate(look);
    // ...and then out of it: the map goes to the dot, at the zoom it was at.
    const far = await page.evaluate(north, 0.45);
    await page.evaluate(beat, Object.assign({}, GOOD, { lat: far }));
    await page.waitForTimeout(300);
    out.hereMoved = Object.assign(await page.evaluate(look), { lat: far });
    await page.evaluate(() => { window.__pans = []; });
    // The gate refuses the next one for its quality: no dot, and why.
    await page.evaluate(beat, Object.assign({}, GOOD, { gpsErr: 129.2, gpsOk: false,
                                                        gpsWhy: 'rough' }));
    await page.waitForTimeout(300);
    out.hereRough = await page.evaluate(look);
    // ...and the next one has gone stale: where the car was, in grey.
    await page.evaluate(beat, Object.assign({}, GOOD, { gpsAge: 45.0, gpsOk: false,
                                                        gpsWhy: 'stale', freshFor: 0 }));
    await page.waitForTimeout(300);
    out.hereStale = await page.evaluate(look);
    // A good fix again, and then the beats stop. Nothing arrives, so only the
    // page's own clock can grey it — and its age has to keep counting.
    await page.evaluate(beat, Object.assign({}, GOOD, { freshFor: 1.5 }));
    await page.waitForTimeout(2600);
    out.hereSilent = await page.evaluate(look);
    // No fix at all: nothing drawn, nothing said.
    await page.evaluate(beat, null);
    await page.waitForTimeout(300);
    out.hereNone = await page.evaluate(look);
    // Out of Map view the label goes with the map.
    await page.evaluate(beat, GOOD);
    await page.click('#viewMode');            // → phone
    await page.waitForTimeout(300);
    out.hereOff = await page.evaluate(look);
    // Map view entered with NO fix, and the first one turns up afterwards —
    // in the car, a minute later, after the driver has panned. The one fit
    // belonged to the entry, which had nothing to include; a fit now is the
    // map moving with the GPS.
    await page.evaluate(beat, null);
    await page.click('#viewMode');            // → scene
    await page.waitForTimeout(150);
    await page.click('#viewMode');            // → map, no fix
    await page.waitForTimeout(300);
    await page.evaluate(() => { window.__fit = null; window.__view = null; });
    await page.evaluate(beat, Object.assign({}, GOOD, { lat: 33.9706 }));
    await page.waitForTimeout(300);
    out.hereLate = await page.evaluate(look);
    // A hand on the map: the driver drags it. Leaflet says dragstart; the
    // next beat out of the middle moves nothing, and the corner says so.
    await page.evaluate(putView, [33.9706, -44.5499]);
    await page.evaluate(() => window.__lmap.fire('dragstart'));
    await page.evaluate(beat, Object.assign({}, GOOD, {
      lat: await page.evaluate(north, 0.45) }));
    await page.waitForTimeout(300);
    out.hereDragged = await page.evaluate(look);
    // ⛶ Map round again: fitted, and following.
    await page.click('#viewMode');            // → phone
    await page.waitForTimeout(150);
    await page.click('#viewMode');            // → scene
    await page.waitForTimeout(150);
    await page.click('#viewMode');            // → map
    await page.waitForTimeout(600);
    const refit = await page.evaluate(() => window.__fit);
    // Somewhere the dot has not been: the follow judges a dot that MOVED.
    // (Near the top edge: with the card up the view stands until the dot is
    // within FOLLOW_JOB_EDGE_PX of it.)
    await page.evaluate(putView, [33.9706, -44.5499]);
    const farUp = await page.evaluate(north, 0.47);
    await page.evaluate(beat, Object.assign({}, GOOD, { lat: farUp }));
    await page.waitForTimeout(300);
    out.hereResumedLat = farUp;
    out.hereResumed = Object.assign(await page.evaluate(look), { refit: refit });
    // A zoom by hand — the + button, the wheel — is a zoomstart that no move
    // of the page's own is under: a second and more after the last one (the
    // pan just above), which is live.html's OWN_MOVE_MS.
    await page.waitForTimeout(1200);
    await page.evaluate(putView, [33.9706, -44.5499]);
    await page.evaluate(() => window.__lmap.fire('zoomstart'));
    await page.evaluate(beat, Object.assign({}, GOOD, {
      lat: await page.evaluate(north, -0.45) }));
    await page.waitForTimeout(300);
    out.hereZoomed = await page.evaluate(look);
    await page.close();
  }

  /* --- what the card's own fix allows ------------------------------------
   *
   * The figure is measured from where the car was when THIS card came up, and
   * each card is held against its own pin: a straight line cannot beat the
   * road, so a pin farther from a card's fix than the card's own distance plus
   * half a mile is one the map got wrong. The design study's wrong-branch case
   * first, in invented points round Harrowen Square: a 9.4 mi card, the map's
   * McDonald's 21.8 mi north, the order in the car ending 20.2 mi east — which
   * the old arithmetic printed as "+31.3 mi out of your way". Then one card
   * for every other reason the figure is withheld. */
  {
    stage = 'the map mode: what the card\'s own fix allows';
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    // What this page asked of the NucBox relay. The server here has none set,
    // which is the ordinary install: the page may ask whether one is, and
    // nothing else, and every line below is the line it always was.
    const nbxAsked = [];
    page.on('request', (r) => {
      if (/\/api\/nbx/.test(r.url())) nbxAsked.push(new URL(r.url()).pathname);
    });
    await page.addInitScript(() => {
      window.__SQ = { lat: 33.9526, lon: -44.5499, gpsAge: 0.6, gpsErr: 27.8,
                      gpsMode: 3, gpsOk: true, gpsWhy: null, miles: 9.4,
                      hasTotal: true, legs: 1, whole: true };
    });
    await page.route('**/nominatim.openstreetmap.org/**', (route) => {
      const u = new URL(route.request().url());
      const q = decodeURIComponent(u.searchParams.get('q') || '');
      const hit = { "McDonald's": [34.2683, -44.5499],
                    "McDonald's (Harrowen Sq)": [33.9830, -44.5499],
                    'Held End': [33.9526, -44.1974],
                    'Ruswold St, Harrowen': [33.9560, -44.5400] }[q];
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                      display_name: q }] : []) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    // One card on the glass. `card` is spread over window.__SQ; `held` over a
    // hold whose card came up at the Square and printed 22 mi, which reaches
    // the held end on a straight line.
    const push = (args) => page.evaluate((a) => {
      const card = Object.assign({}, window.__SQ, a.card);
      const held = a.held === null ? null
        : Object.assign({}, window.__SQ, { miles: 22.0 }, a.held || {});
      window.__es.push({
        ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
        minutes: 20.0, miles: 9.4, cost: 1.4, target: 25, band: 15,
        holding: a.nohold ? null
          : { pay: 9.0, minutes: 18.0, dropoff: 'Held End',
              card: a.held === undefined || a.held ? held : null },
        offer: Object.assign({ id: a.id, pay: 14.25, minutes: 20.0,
                               billedMinutes: 20.0, cost: 1.4,
                               pickup: a.pickup || "McDonald's",
                               dropoff: 'Ruswold St, Harrowen' }, card) });
    }, args);
    const note = () => page.evaluate(
      () => ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim());
    // The colour and the words of the pin the panel names, so the map and the
    // line under it are seen to keep one rule for "this pin is wrong".
    const pinOf = (popupHas) => page.evaluate((h) => {
      const m = (window.__marks || []).filter(
        (k) => String(k.popup || '').indexOf(h) >= 0)[0];
      return m ? { fill: m.opts && m.opts.fillColor,
                   popup: String(m.popup || '').replace(/<[^>]*>/g, ' ')
                     .replace(/\s+/g, ' ').trim() } : null;
    }, popupHas);
    await push({ id: 'o-wrong' });
    await page.waitForTimeout(300);
    await page.click('#viewMode');            // → scene
    await page.waitForTimeout(150);
    await page.click('#viewMode');            // → map
    await page.waitForTimeout(4200);          // three lookups, a second apart
    out.mapDisc = { wrong: await note() };
    out.mapDisc.wrongMarks = await page.evaluate(() => (window.__marks || []).length);
    out.mapDisc.wrongPin = await pinOf('pick this one up');
    // The card's disc under the refused pin: the public geocoder's one
    // answer has no list behind it, so the disc is all drawHow has to draw.
    const howNow = () => page.evaluate(() => ({
      how: (window.__how || []).map(function (x) {
        return { cls: String((x.opts || {}).className || ''), ll: x.ll || null,
                 radius: (x.opts || {}).radius };
      }),
      key: !document.getElementById('mapKey').hidden }));
    out.mapDisc.wrongHow = await howNow();
    // The same wrong branch with NOTHING in the car. The refusal is about the
    // pin, so it must not wait behind the guards for the held order: this
    // used to be an ordinary green pickup under "nothing in the car to
    // compare this against".
    await push({ id: 'o-wrong-alone', nohold: true });
    await page.waitForTimeout(1200);
    out.mapDisc.alone = await note();
    out.mapDisc.alonePin = await pinOf('pick this one up');
    // The right branch, 2.1 mi from the car: inside the card, so a figure.
    await push({ id: 'o-right', pickup: "McDonald's (Harrowen Sq)" });
    await page.waitForTimeout(1800);
    out.mapDisc.right = await note();
    // No fix on the card at all: no --gps, or Phone.fix() had none fresh.
    await push({ id: 'o-nofix', pickup: "McDonald's (Harrowen Sq)",
                 card: { lat: null, lon: null, gpsAge: null, gpsErr: null,
                         gpsMode: null, gpsOk: null, gpsWhy: null } });
    // No fix is no box to search in, and the box is part of the geocoder's
    // cache key, so its three places are asked afresh, a second apart.
    await page.waitForTimeout(3800);
    out.mapDisc.noFix = await note();
    // A fix the gate refused for its quality.
    await push({ id: 'o-rough', pickup: "McDonald's (Harrowen Sq)",
                 card: { gpsErr: 129.2, gpsOk: false, gpsWhy: 'rough' } });
    await page.waitForTimeout(1200);
    out.mapDisc.rough = await note();
    // DoorDash's one-leg shape: no yardstick yet, whatever the pin.
    await push({ id: 'o-oneleg', pickup: "McDonald's (Harrowen Sq)",
                 card: { hasTotal: false, legs: 1 } });
    await page.waitForTimeout(800);
    out.mapDisc.oneLeg = await note();
    // An Early look card, which may be measured from the end of a job.
    await push({ id: 'o-early', pickup: "McDonald's (Harrowen Sq)",
                 card: { earlyLook: true } });
    await page.waitForTimeout(800);
    out.mapDisc.early = await note();
    // The held order's end, 20.2 mi from where ITS card came up, on a card
    // that printed 9.4 mi.
    await push({ id: 'o-heldfar', pickup: "McDonald's (Harrowen Sq)",
                 held: { miles: 9.4 } });
    await page.waitForTimeout(800);
    out.mapDisc.heldFar = await note();
    out.mapDisc.heldFarPin = await pinOf('order in your car');
    out.mapDisc.heldFarPick = await pinOf('pick this one up');
    // ...and a hold that carries no card: kept from before the server
    // stored one, or marked with nothing to copy.
    await push({ id: 'o-heldbare', pickup: "McDonald's (Harrowen Sq)", held: null });
    await page.waitForTimeout(800);
    out.mapDisc.heldBare = await note();
    // No fix and nothing in the car: no disc to draw, no NucBox list, so
    // nothing of how it was found — and no key over a map with nothing it
    // explains. Its place was asked with no box under o-nofix, so this one
    // is answered from the cache.
    await push({ id: 'o-bare', pickup: "McDonald's (Harrowen Sq)", nohold: true,
                 card: { lat: null, lon: null, gpsAge: null, gpsErr: null,
                         gpsMode: null, gpsOk: null, gpsWhy: null } });
    await page.waitForTimeout(1200);
    out.mapDisc.bareHow = await howNow();
    out.mapDisc.nbxAsked = nbxAsked;
    await page.close();
  }

  /* --- the map mode on the NucBox -------------------------------------------
   *
   * Three more copies of the real server.js, each pointed at the one fake
   * NucBox the suites share (tests/fake-nucbox.js, the real install's
   * answer shapes) or at nothing: `both` has its search and router, `noRoad`
   * its search and a router that is not there, `noSearch` a search that is
   * not there and its router. Cards at Harrowen Square; the fake's
   * McDonald's are 2.10, 5.49, 10.64 and 21.81 mi from it, and Gloamwood
   * Parkway's two pieces 7.27 mi, in Hollowmere. Every point invented round
   * public places. */
  if (NBX) {
    stage = 'the map mode on the NucBox';
    out.nbx = {};
    for (const which of ['both', 'noRoad', 'noSearch', 'streets']) {
      const srv = NBX[which];
      const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                                .then((c) => c.newPage());
      await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
      await page.addInitScript(MAPSTUB);
      const publicAsked = [];
      // The public geocoder, for the one server whose NucBox search is not
      // there: what the page falls back to, under the same press.
      await page.route('**/nominatim.openstreetmap.org/**', (route) => {
        const u = new URL(route.request().url());
        const q = decodeURIComponent(u.searchParams.get('q') || '');
        publicAsked.push(q);
        const hit = { "McDonald's (Harrowen Sq)": [33.9830, -44.5499],
                      'Gloamwood Pkwy SE, Solvane': [33.8779, -44.4600],
                      'Church St, Harrowen': [33.9580, -44.5520],
                      // The held order's restaurants (heldRoute below): one
                      // 21.8 mi north of its card's fix, past its 9.9 mi, and
                      // one in Idaho. Invented.
                      '12 Far Rd,': [34.2683, -44.5499],
                      '9 Idaho Rd,': [43.6150, -116.2023] }[q];
        return route.fulfill({ status: 200, contentType: 'application/json',
          body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                        display_name: q }] : []) });
      });
      await page.goto(srv + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
      await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
      const SQ = { lat: 33.9526, lon: -44.5499, gpsAge: 0.6, gpsErr: 12.0,
                   gpsMode: 3, gpsOk: true, gpsWhy: null, miles: 3.0,
                   hasTotal: true, legs: 2, whole: true };
      const push = (a) => page.evaluate((x) => {
        const card = Object.assign({}, x.SQ, x.card || {});
        const m = {
          ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
          minutes: 20.0, miles: card.miles, cost: 1.4, target: 25, band: 15,
          holding: { pay: 9.0, minutes: 18.0,
                     dropoff: x.held || 'Gloamwood Pkwy SE, Solvane', place: x.place || null,
                     endPinned: x.endPinned !== undefined ? x.endPinned : !!x.endAt,
                     endBy: x.endBy || null, endAt: x.endAt || null, holdId: x.holdId || null,
                     card: Object.assign({}, x.SQ, { miles: 9.4 }, x.heldCard || {}) },
          offer: Object.assign({ id: x.id, pay: 14.25, minutes: 20.0,
                                 billedMinutes: 20.0, cost: 1.4,
                                 pickup: x.pickup || "McDonald's (Harrowen Sq)",
                                 dropoff: x.dropoff || 'Church St, Harrowen' }, card) };
        if (x.stack) m.stack = x.stack;
        window.__es.push(m);
      }, Object.assign({ SQ: SQ }, a));
      const note = () => page.evaluate(
        () => ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim());
      const pick = () => page.evaluate(() => {
        const m = (window.__marks || []).filter(
          (k) => String(k.popup || '').indexOf('pick this one up') >= 0)[0];
        return m ? m.ll : null;
      });
      const heldPin = () => page.evaluate(() => {
        const m = (window.__marks || []).filter(
          (k) => String(k.popup || '').indexOf('where the order in your car is going') >= 0)[0];
        return m ? m.ll : null;
      });
      // What drawHow put on the map, by the class the page gave each layer:
      // the discs (with their radius in metres), the candidates and the
      // hollow ones (with their tooltips), and a street's stretch.
      const how = () => page.evaluate(() => (window.__how || []).map((x) => ({
        cls: String((x.opts || {}).className || ''),
        ll: x.ll || null, pts: x.pts || null,
        radius: (x.opts || {}).radius, fill: (x.opts || {}).fillOpacity,
        shown: x.mvShown,
        tip: x.mvTip || null, leafletTip: x.leafletTip || null })));
      const keyShown = () => page.evaluate(() => {
        const k = document.getElementById('mapKey');
        return !!k && !k.hidden;
      });
      // What the key says, as drawn (innerText: what is hidden is not read),
      // and how many pins are on the map beside the car, for the check that
      // it names the marks that are there and no others.
      // ...and the order in the car's own marks: its run, the extra, and
      // whether the stops carry numbers (drawMap).
      const keyNow = () => page.evaluate(() => {
        const k = document.getElementById('mapKey');
        const cls = (window.__lines || []).map((l) => String((l.opts || {}).className || ''));
        return { text: k.hidden ? null : k.innerText.replace(/\s+/g, ' ').trim(),
                 pins: (window.__marks || []).filter((m) => /pick this one up|drop it here|order in your car is going/
                   .test(String(m.popup || ''))).length,
                 run: cls.some((c) => /mv-held-run/.test(c)),
                 extra: cls.some((c) => /mv-detour/.test(c)),
                 job: cls.some((c) => /mv-job/.test(c)),
                 numbered: (window.__letters || []).some((l) => /^\d+$/.test(
                   String(((l.opts || {}).icon || {}).html || ''))) };
      });
      // Every question this page put to its own server's NucBox relay, by
      // path and query, so a drawing that asked anything of its own shows up
      // as a path the walk never needed, or one asked twice.
      const relayAsked = [];
      page.on('request', (q) => {
        const u = new URL(q.url());
        if (/^\/api\/nbx\//.test(u.pathname)) relayAsked.push(u.pathname + u.search);
      });
      const r = {};
      await push({ id: 'n-one' });
      await page.waitForTimeout(300);
      await page.click('#viewMode');            // → scene
      await page.waitForTimeout(150);
      await page.click('#viewMode');            // → map
      // Three NucBox questions and two routes, or the public map's three at
      // a second apart: long enough for either.
      await page.waitForTimeout(which === 'noSearch' ? 6000 : 2500);
      r.one = await note();
      r.onePick = await pick();
      r.oneHow = await how();
      r.oneKeyNow = await keyNow();
      r.oneKey = await keyShown();
      r.oneFit = await page.evaluate(() => window.__fit);
      r.oneMarks = await page.evaluate(() => (window.__marks || []).map((m) => m.ll));
      r.oneLines = await page.evaluate(() => (window.__lines || []).map((l) => ({
        cls: String((l.opts || {}).className || ''), pts: l.pts,
        dashed: !!(l.opts || {}).dashArray })));
      r.oneAsked = relayAsked.splice(0);
      // What the figure should be off the fake's own road (a quarter longer
      // than the straight line, leg by leg), worked out with the page's MV.
      r.oneWant = await page.evaluate(() => {
        const MV = window.MapView, C = { lat: 33.9526, lon: -44.5499 };
        const A = { lat: 33.9830, lon: -44.5499 }, S = { lat: 33.8779, lon: -44.4600 };
        return 1.25 * MV.detour(C, A, S);
      });
      if (which === 'both') {
        // The same branch on a 9.4 mi card: two branches fit and disagree.
        await push({ id: 'n-several', pickup: "McDonald's", card: { miles: 9.4 } });
        await page.waitForTimeout(1500);
        r.several = await note();
        r.severalPick = await pick();
        r.severalHow = await how();
        r.severalKeyNow = await keyNow();
        // Pointing at the hollow branch, as Leaflet would on the rig: the
        // handler the page gave the mark, fired, and what the map's tip box
        // then says — and again once the pointer leaves it.
        r.severalPoint = await page.evaluate(() => {
          const m = (window.__how || []).filter(
            (x) => String((x.opts || {}).className || '').split(' ').indexOf('mv-out') >= 0)[0];
          const tip = document.getElementById('mapTip');
          const h = (m && m.handlers) || {};
          if (h.mouseover) h.mouseover();
          const over = { shown: !tip.hidden, text: tip.textContent,
                         inMap: !!tip.closest('#liveMap') };
          if (h.mouseout) h.mouseout();
          return { over: over, gone: tip.hidden };
        });
        // A card 1.25 mi from the nearest branch, printing 0.6 mi.
        await push({ id: 'n-none', pickup: "McDonald's",
                     card: { lat: 33.9700, lon: -44.5650, miles: 0.6 } });
        await page.waitForTimeout(1500);
        r.none = await note();
        r.noneHow = await how();
        r.noneKeyNow = await keyNow();
        // An Early look card whose bracketed door IS found: the card's own
        // refusal stands exactly as it does for the straight line.
        r.routesBefore = (await (await fetch(FAKE + '/__asked')).json())
          .filter((u) => /^\/route/.test(u)).length;
        await push({ id: 'n-early', pickup: "Jimmy John's (1985 Vosk Parkway NW)",
                     card: { earlyLook: true } });
        await page.waitForTimeout(1500);
        r.early = await note();
        r.earlyPick = await pick();
        r.routesAfter = (await (await fetch(FAKE + '/__asked')).json())
          .filter((u) => /^\/route/.test(u)).length;
        // The same door on a card that IS a yardstick: pinned, and the
        // router says there is no road from it (the fake's NoRoute).
        await push({ id: 'n-noroad', pickup: "Jimmy John's (1985 Vosk Parkway NW)",
                     card: { miles: 9.4 } });
        await page.waitForTimeout(1500);
        r.noRoad = await note();
        r.noRoadWant = await page.evaluate(() => window.MapView.detour(
          { lat: 33.9526, lon: -44.5499 }, { lat: 34.0010, lon: -44.5560 },
          { lat: 33.8779, lon: -44.4600 }));
        // A pickup the fake's road by is 400 m SHORTER than its road direct
        // (OSRM's fastest road direct, a shorter one by the pickup).
        await push({ id: 'n-waffle', pickup: 'Waffle House' });
        await page.waitForTimeout(1500);
        r.otherRoads = await note();
        // A pickup the fake's router moves 450 m to reach a road.
        await push({ id: 'n-farm', pickup: 'Farm Stand' });
        await page.waitForTimeout(1500);
        r.snap = await note();
        r.snapWant = await page.evaluate(() => window.MapView.detour(
          { lat: 33.9526, lon: -44.5499 }, { lat: 33.9650, lon: -44.5350 },
          { lat: 33.8779, lon: -44.4600 }));
        // Twelve branches, the list cut at ten, one inside the 3.0 mi card.
        await push({ id: 'n-cut', pickup: 'Starbucks' });
        await page.waitForTimeout(1500);
        r.cut = await note();
        r.cutPick = await pick();
        r.cutHow = await how();
        r.cutKeyNow = await keyNow();
        // A door the NucBox holds only the street of.
        await push({ id: 'n-door', pickup: "Jimmy John's (4821 Kestrel Dr)" });
        await page.waitForTimeout(1500);
        r.door = await note();
        r.doorPick = await pick();
        r.doorHow = await how();
        r.doorKeyNow = await keyNow();
        // The held order going to that same street-only door: no pin, as
        // before — and then, the same card, the place the phone printed for
        // its stop learnt for that end (the owner, 17 Oct, map-view.js
        // pickPlace): Map view walks again and pins the place, as the server
        // does. The fake's deck by Kestrel Drive, 1.76 mi from the held
        // card's fix. Invented.
        await push({ id: 'n-place', held: '4821 Kestrel Dr, Harrowen' });
        await page.waitForTimeout(1500);
        r.noPlaceHeld = await heldPin();
        // ...and its street's general area (MV's withArea; the owner, 24
        // Oct), where the run goes: a faded "≈" ring, never the end's pin.
        r.noPlaceArea = await page.evaluate(() => (window.__marks || []).filter(
          (k) => String(k.popup || '').indexOf('the area the order in your car is going to') >= 0)
          .map((k) => k.ll));
        r.noPlaceNote = await note();
        const placeAskedBefore = relayAsked.length;
        await push({ id: 'n-place', held: '4821 Kestrel Dr, Harrowen',
                     place: 'Wrenfield Parking Deck' });
        await page.waitForTimeout(1500);
        r.placeHeld = await heldPin();
        r.placeAsked = relayAsked.slice(placeAskedBefore)
          .filter((u) => /[?&]q=Wrenfield%20Parking%20Deck&/.test(u)).length;
        // The server's area for a held end it refused (heldEnd.endArea), and
        // then its distance band's (bandHeldNow, band: true) somewhere else on
        // a later beat for the same card: the map walks again and the ring
        // moves (review, 27 Oct: the key carried a bare '≈', so the band was
        // never drawn). Invented points; the street is one the fake lacks.
        const areaRing = () => page.evaluate(() => (window.__marks || []).filter(
          (k) => String(k.popup || '').indexOf('the area the order in your car is going to') >= 0)
          .map((k) => k.ll));
        await push({ id: 'n-srvarea', held: '77 Nowhere Rd, Harrowen' });
        await page.waitForTimeout(1500);
        await page.evaluate(() => window.__es.push({ alive: true, at: Date.now(),
          heldEnd: { endPinned: false, arrived: false, endWhy: 'no such street',
                     endArea: { lat: 33.9811, lon: -44.5122, approx: true, n: 3,
                                miles: 0.3 } } }));
        await page.waitForTimeout(1500);
        r.srvArea = await areaRing();
        await page.evaluate(() => window.__es.push({ alive: true, at: Date.now(),
          heldEnd: { endPinned: false, arrived: false, endWhy: 'no such street',
                     endArea: { lat: 33.9922, lon: -44.5233, approx: true, n: 2,
                                miles: 0.4, band: true, cardMi: 2.1 } } }));
        await page.waitForTimeout(1500);
        r.srvBand = await areaRing();
        // The owner's DoorDash snap of 24 Oct, 19:25, invented: a NEW offer's
        // pickup whose door the NucBox's list was cut on, its ten answers
        // one tight cluster (MV's withArea, `cut`): the trip routed from
        // the pickup's area, a faded green "≈" ring and never P, its own
        // refusal saying so, and nothing of it posted.
        const areaPosts = [];
        const onPost = (q) => {
          if (q.method() === 'POST' && /\/api\/held-/.test(q.url())) areaPosts.push(q.url());
        };
        page.on('request', onPost);
        await push({ id: 'n-cutarea', pickup: '10800 Vessington Hwy, Harrowen',
                     dropoff: '4821 Kestrel Dr, Harrowen', holdId: 'h-cutarea' });
        await page.waitForTimeout(2500);
        r.cutArea = {
          note: await note(),
          chip: await page.evaluate(() => {
            const n = document.getElementById('viewNote');
            return n.classList.contains('chipped') ? n.textContent.trim() : null; }),
          ring: await page.evaluate(() => (window.__marks || []).filter(
            (k) => String(k.popup || '').indexOf('the area this one is picked up in') >= 0)
            .map((k) => ({ ll: k.ll, faded: (k.opts || {}).fillOpacity < 0.5 }))),
          pick: await pick(),
          job: (await keyNow()).job,
          posts: areaPosts.slice() };
        // The distance band (the owner, 25 Oct), invented: a NEW Uber offer
        // whose card printed 0.7 mi to the pickup, its pickup's door answered
        // as two doors 2.5 mi apart inside the disc ('several', no area). The
        // road from the car to each, held to 0.7 mi, keeps the near one: the
        // trip routed from the band's area, a faded "≈" ring and never P,
        // its refusal saying "by card's 0.7 mi", and nothing posted.
        await push({ id: 'n-band', pickup: '3152 Gorsebury Mill Rd SE, Harrowen',
                     dropoff: '4821 Kestrel Dr, Harrowen', holdId: 'h-band',
                     card: { miles: 5.0, toPickupMiles: 0.7 } });
        await page.waitForTimeout(2500);
        r.bandArea = {
          note: await note(),
          ring: await page.evaluate(() => (window.__marks || []).filter(
            (k) => String(k.popup || '').indexOf('the area this one is picked up in') >= 0)
            .map((k) => ({ ll: k.ll, faded: (k.opts || {}).fillOpacity < 0.5,
                           band: String(k.popup || '').indexOf('card\'s miles by road') >= 0 }))),
          pick: await pick(),
          posts: areaPosts.slice() };
        // DoorDash's map label as the trip's end (the owner, 27 Oct),
        // invented: a DoorDash card printing only "Customer dropoff", its
        // store's door pinned, and the street its map labelled carried as
        // the offer's dropoffGuess. First the same card with no guess, then
        // with it: the caption gains only the guess's words, a faded "≈"
        // ring is drawn at the guessed door and never D, and nothing is
        // posted.
        const dash = { miles: 5.0, stops: 2, hasTotal: false, legs: 1, dropoff: null };
        await push({ id: 'n-guess0', pickup: '250 Example Road', holdId: 'h-guess',
                     card: dash });
        await page.waitForTimeout(2500);
        const guessBefore = await note();
        await push({ id: 'n-guess', pickup: '250 Example Road', holdId: 'h-guess',
                     card: Object.assign({ dropoffGuess: { line: '1981 Vosk Parkway',
                                                           from: 'dd map label' } }, dash) });
        await page.waitForTimeout(2500);
        r.guess = {
          before: guessBefore,
          note: await note(),
          ring: await page.evaluate(() => (window.__marks || []).filter(
            (k) => String(k.popup || '').indexOf('DoorDash\'s map labels the customer') >= 0)
            .map((k) => ({ ll: k.ll, faded: (k.opts || {}).fillOpacity < 0.5 }))),
          drop: await page.evaluate(() => (window.__marks || []).filter(
            (k) => String(k.popup || '').indexOf('and drop it here') >= 0).length),
          pick: await pick(),
          posts: areaPosts.slice() };
        // ...and the same card for two customers ("Multiple dropoffs (2
        // stops)", `dropoffs: 2`): the label is ONE of the two, which first
        // not known, so it is not the run's end. Every line on the map, by
        // class, points and dash, and the ring the label is drawn at.
        await push({ id: 'n-guess2', pickup: '250 Example Road', holdId: 'h-guess',
                     card: Object.assign({ dropoffs: 2,
                                           dropoffGuess: { line: '1981 Vosk Parkway',
                                                           from: 'dd map label' } }, dash) });
        await page.waitForTimeout(2500);
        r.guessTwo = {
          note: await note(),
          ring: await page.evaluate(() => (window.__marks || []).filter(
            (k) => String(k.popup || '').indexOf('DoorDash\'s map labels the customer') >= 0)
            .map((k) => ({ ll: k.ll, popup: String(k.popup || '') }))),
          pick: await pick(),
          lines: await page.evaluate(() => (window.__lines || []).map((l) => ({
            cls: String((l.opts || {}).className || ''), pts: l.pts,
            dashed: !!(l.opts || {}).dashArray }))),
          posts: areaPosts.slice() };
        // ...held to the card's miles (map-view.js guessHold; the owner's
        // snap of 20 Nov), invented: "62 Selbury Cir" is two streets of that
        // name, one 2.0 mi west of the store and one whose road from it fits
        // an 8.0 mi job; "64 Selbury Cir" the west one alone. The first is
        // drawn at the far door; the second not at all, the ring of the
        // card's miles round the store drawn instead and the caption saying
        // why.
        const guessMarks = () => page.evaluate(() => (window.__marks || []).filter(
          (k) => String(k.popup || '').indexOf('DoorDash\'s map labels the customer') >= 0)
          .map((k) => k.ll));
        const guessRings = () => page.evaluate(() => (window.__circles || []).filter(
          (c) => String((c.opts || {}).className || '').indexOf('mv-guess-ring') >= 0
            && c.group === (window.__marks || []).slice(-1).map((k) => k.group)[0])
          .map((c) => ({ ll: c.ll, mi: Math.round((c.opts || {}).radius / 1609.344 * 10) / 10,
                         dashed: !!(c.opts || {}).dashArray, tip: c.mvTip || '' })));
        const hold = Object.assign({}, dash, { miles: 8.0 });
        await push({ id: 'n-hold', pickup: '250 Example Road', holdId: 'h-guess',
                     card: Object.assign({ dropoffGuess: { line: '62 Selbury Cir',
                                                           from: 'dd map label' } }, hold) });
        await page.waitForTimeout(2500);
        r.guessHold = { note: await note(), at: await guessMarks(), rings: await guessRings() };
        await push({ id: 'n-hold1', pickup: '250 Example Road', holdId: 'h-guess',
                     card: Object.assign({ dropoffGuess: { line: '64 Selbury Cir',
                                                           from: 'dd map label' } }, hold) });
        await page.waitForTimeout(2500);
        r.guessHoldNone = { note: await note(), at: await guessMarks(), rings: await guessRings(),
                            pick: await pick(), posts: areaPosts.slice() };
        page.off('request', onPost);
        // [dd stores] DoorDash's card of two stores whose FIRST store's door
        // the NucBox has nothing for ("77 Nowhere Rd"): the second's,
        // "250 Example Road" (the fake's Example Grill), searched all the
        // same and drawn P2, with no run (car -> store 2 would say the car
        // goes there first). Until 2 Dec the stores walk waited on the
        // first store being placed (NbxSearch.storePins). Invented.
        await push({ id: 'n-stores', pickup: 'Example Wok', holdId: 'h-stores',
                     card: Object.assign({}, dash, {
                       app: 'doordash', pickupLine: '77 Nowhere Rd, Harrowen',
                       stores: [{ name: 'Example Wok', door: '77 Nowhere Rd, Harrowen' },
                                { name: 'Example Grill', door: '250 Example Road, Harrowen' }] }) });
        await page.waitForTimeout(2500);
        r.ddStores = {
          p2: await page.evaluate(() => (window.__marks || []).filter(
            (k) => String(k.popup || '').indexOf('pick this one up at store 2') >= 0)
            .map((k) => k.ll)),
          picks: await page.evaluate(() => (window.__marks || []).filter(
            (k) => String(k.popup || '').indexOf('pick this one up') >= 0).length),
          job: (await keyNow()).job };
        // The same street-only door, no place, but the SERVER armed it by
        // the short street (endBy 'street', its point): Map view draws that
        // as D, not "NO PIN" (the owner, 19 Oct). A pin of Map view's own
        // post (endBy null) is not taken. Invented point.
        await push({ id: 'n-srv', held: '4821 Kestrel Dr, Harrowen',
                     endBy: 'street', endAt: { lat: 33.9701, lon: -44.5302 } });
        await page.waitForTimeout(1500);
        r.serverHeld = await heldPin();
        r.serverNote = await note();
        await push({ id: 'n-srv2', held: '4821 Kestrel Dr, Harrowen',
                     endBy: null, endAt: { lat: 33.9701, lon: -44.5302 } });
        await page.waitForTimeout(1500);
        r.ownPostHeld = await heldPin();
        // ...nor a point the server does not say is pinned; and a pin the
        // server makes later, said on a BEAT for the same card
        // (heldEnd.endAt), is drawn then: the map walks again for it.
        // Never posted back to the server as Map view's door, even for an end
        // whose text names its house apart ("4821, Kestrel Dr": the shape
        // MV.hasDoor reads as a door).
        const srvPosts = [];
        const srvSeen = (q) => {
          if (/\/api\/held-end$/.test(new URL(q.url()).pathname)) srvPosts.push(q.postData());
        };
        page.on('request', srvSeen);
        await push({ id: 'n-srv4', held: '4821, Kestrel Dr, Harrowen', holdId: 'n-srv4@1',
                     endPinned: false, endBy: 'street', endAt: { lat: 33.9701, lon: -44.5302 } });
        await page.waitForTimeout(1500);
        r.serverBefore4 = await heldPin();
        await page.evaluate(() => window.__es.push({ alive: true, at: Date.now(),
          heldEnd: { endPinned: true, arrived: false, endWhy: null, endBy: 'street',
                     endAt: { lat: 33.9701, lon: -44.5302 } } }));
        await page.waitForTimeout(1500);
        page.off('request', srvSeen);
        r.serverHeld4 = await heldPin();
        r.serverPosts = srvPosts;
        // A place name longer than the relay will pass on: refused by this
        // rig's own server, which is a bug in the question, not a NucBox down.
        await push({ id: 'n-bug', pickup: 'Q'.repeat(121) });
        await page.waitForTimeout(1500);
        r.bug = await note();
        /* The held order's restaurant, off its Trip Planner: the shape the
           driver's ⌖ read on shift — a pickup whose town did not read, its
           name behind the icon's "oe " — on the fake's door at 1985 Vosk
           Parkway (invented), 3.4 mi from the held card's fix, inside its
           9.9 mi disc. With a holdId, so a pickup sent as the held end would
           be a POST to /api/held-end this records. */
        const heldEndPosts = [];
        // ...and the pickup's own pin, which the server's restaurant guard
        // (pickupNearEnd) is fed from: POST /api/held-pickup.
        const heldPickupPosts = [];
        // ...and the walk's summary, for a 📷 Snap's mapwalk.json.
        const mapWalkPosts = [];
        page.on('request', (q) => {
          const p = new URL(q.url()).pathname;
          if (/\/api\/mapwalk$/.test(p)) mapWalkPosts.push(q.postData());
          if (/\/api\/held-end$/.test(p)) heldEndPosts.push(q.postData());
          if (/\/api\/held-pickup$/.test(p)) heldPickupPosts.push(q.postData());
        });
        await page.evaluate((SQ) => {
          window.__es.push({
            ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
            minutes: 20.0, miles: 3.0, cost: 1.4, target: 25, band: 15,
            holding: { pay: 9.0, minutes: 18.0, holdId: 'h-planner',
                       dropoff: 'Gloamwood Pkwy SE, Solvane',
                       card: Object.assign({}, SQ, { miles: 9.4 }) },
            offer: Object.assign({ id: 'n-heldpick', pay: 14.25, minutes: 20.0,
                                   billedMinutes: 20.0, cost: 1.4,
                                   pickup: "McDonald's (Harrowen Sq)",
                                   dropoff: 'Church St, Harrowen' }, SQ) });
          window.__es.push({ planner: { stops: [
            { kind: 'pickup', orders: 1, name: 'oe Fable Crust Pizza', expectedBy: 1189,
              street: '1985 Vosk Parkway', city: null, state: null, zip: null,
              line: '1985 Vosk Parkway' }], unfiled: 'dropoffs', asked: true, ms: null,
            at: 41 } });
        }, SQ);
        await page.waitForTimeout(2500);
        r.heldPick = await page.evaluate(() => {
          const m = (window.__marks || []).filter(
            (k) => String(k.popup || '').indexOf('pick up the order in your car') >= 0);
          const run = (window.__lines || []).filter(
            (l) => /mv-held-run/.test(String((l.opts || {}).className || '')));
          const k = document.getElementById('mapKey');
          return { pins: m.map((x) => ({ ll: x.ll, popup: x.popup,
                                         ring: (x.opts || {}).fillOpacity < 1,
                                         fill: (x.opts || {}).fillColor })),
                   run: run.map((l) => l.pts),
                   key: k.hidden ? null : k.innerText.replace(/\s+/g, ' ').trim() };
        });
        r.heldPickSeen = relayAsked.filter((u) => /street=1985/.test(u));
        r.heldPickPosts = heldEndPosts.slice();
        r.heldPickupPosts = heldPickupPosts.map((p) => JSON.parse(p || 'null'));
        r.mapWalkPosts = mapWalkPosts.map((p) => JSON.parse(p || 'null'));
        // ...and the next card, the same order still held: the restaurant
        // is where that order is collected from whatever card is up.
        await page.evaluate((SQ) => {
          window.__es.push({
            ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
            minutes: 20.0, miles: 3.0, cost: 1.4, target: 25, band: 15,
            holding: { pay: 9.0, minutes: 18.0, holdId: 'h-planner',
                       dropoff: 'Gloamwood Pkwy SE, Solvane',
                       card: Object.assign({}, SQ, { miles: 9.4 }) },
            offer: Object.assign({ id: 'n-heldpick-2', pay: 14.25, minutes: 20.0,
                                   billedMinutes: 20.0, cost: 1.4,
                                   pickup: "McDonald's (Harrowen Sq)",
                                   dropoff: 'Church St, Harrowen' }, SQ) });
        }, SQ);
        await page.waitForTimeout(2000);
        r.heldPickNext = await page.evaluate(() => (window.__marks || []).filter(
          (k) => String(k.popup || '').indexOf('pick up the order in your car') >= 0).length);
        /* ...and the owner's snaps of 21 Dec: the Trip Planner misread the
           store's street ("<n> ... kwy NV t"), the NucBox finds nothing for
           it, and the server has the same store pinned by its card's name
           (heldEnd.picks). The map draws that pin as the pickup, and posts
           nothing back under the misread street. */
        const pickPostsBefore = heldPickupPosts.length;
        await page.evaluate((SQ) => {
          window.__es.push({
            ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
            minutes: 20.0, miles: 3.0, cost: 1.4, target: 25, band: 15,
            // (heldForPanel carries heldEndState's fields, `picks` among them.)
            holding: { pay: 9.0, minutes: 18.0, holdId: 'h-misread',
                       dropoff: 'Gloamwood Pkwy SE, Solvane', visited: [],
                       picks: [{ q: 'Velvet Ovenworks & Cafe (Harrowen)', lat: 33.9611, lon: -44.5602 }],
                       card: Object.assign({}, SQ, { miles: 9.4 }) },
            offer: Object.assign({ id: 'n-misread', pay: 14.25, minutes: 20.0,
                                   billedMinutes: 20.0, cost: 1.4,
                                   pickup: "McDonald's (Harrowen Sq)",
                                   dropoff: 'Church St, Harrowen' }, SQ) });
          window.__es.push({ planner: { stops: [
            { kind: 'pickup', orders: 1, name: 'Velvet Ovenworks & Cafe', expectedBy: 1099,
              street: '7713 Qrsk Meadow kwy NV t', city: null, state: null, zip: null,
              line: '7713 Qrsk Meadow kwy NV t' },
            // ...and a second stop nobody has a pin for: unfound, so the
            // walk's record says what the NucBox answered for it.
            { kind: 'pickup', orders: 1, name: 'Nowhere Bistro', expectedBy: 1099,
              street: '88 Nowhere Lane', city: null, state: null, zip: null,
              line: '88 Nowhere Lane' }], unfiled: null, asked: false, ms: null,
            at: 42 } });
        }, SQ);
        await page.waitForTimeout(2500);
        r.misreadPick = await page.evaluate(() => (window.__marks || []).filter(
          (k) => String(k.popup || '').indexOf('pick up the order in your car') >= 0)
          .map((k) => k.ll));
        r.misreadPosts = heldPickupPosts.slice(pickPostsBefore).map((p) => JSON.parse(p || 'null'));
        r.mapWalkAll = mapWalkPosts.map((p) => JSON.parse(p || 'null'));
        /* ...and a held order whose end is a DOOR: the fake's own at 1985
           Vosk Parkway, inside the held card's 9.9 mi disc, the NucBox's
           answer carrying the number. The page posts it to /api/held-end for
           the GPS drop (pinHeldEnd). This server holds no order and refuses
           it; what the page SENT is the point. The street-level end above
           (Gloamwood Pkwy SE) was never sent: heldPickPosts. */
        await page.evaluate((SQ) => {
          window.__es.push({
            ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
            minutes: 20.0, miles: 3.0, cost: 1.4, target: 25, band: 15,
            holding: { pay: 9.0, minutes: 18.0, holdId: 'h-door',
                       dropoff: '1985 Vosk Parkway, Tellmoor',
                       card: Object.assign({}, SQ, { miles: 9.4 }) },
            offer: Object.assign({ id: 'n-helddoor', pay: 14.25, minutes: 20.0,
                                   billedMinutes: 20.0, cost: 1.4,
                                   pickup: "McDonald's (Harrowen Sq)",
                                   dropoff: 'Church St, Harrowen' }, SQ) });
        }, SQ);
        await page.waitForTimeout(2500);
        r.heldDoorPosts = heldEndPosts.map((p) => JSON.parse(p || 'null'));
        // The NucBox answering the pickup and then going quiet: "Slow Place"
        // answers past NUCBOX_TIMEOUT_MS, so the dropoff and the held end are
        // the public map's, and the pickup's pin is still the NucBox's. What
        // it asked the public map is taken out of `publicAsked`, which says
        // what the other cards asked of it: nothing.
        const askedBefore = publicAsked.length;
        await push({ id: 'n-slow', dropoff: 'Slow Place' });
        await page.waitForTimeout(4000);
        r.downLater = await note();
        r.downLaterAsked = publicAsked.splice(askedBefore);
      }
      /* THE HELD ORDER'S RESTAURANT IN THE FIGURE (MV.detourThrough): a
         hold whose Trip Planner still lists its pickup, and this card's
         pickup measured against the run car -> that restaurant -> its end.
         Each case on a hold of its own, so no planner carries over. The
         restaurant is the fake's door at 250 Example Road (invented), which
         the router routes like any point. */
      const heldRoute = async (id, stops, heldAt) => {
        await page.evaluate((x) => {
          window.__es.push({
            ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
            minutes: 20.0, miles: 3.0, cost: 1.4, target: 25, band: 15,
            holding: { pay: 9.0, minutes: 18.0, holdId: 'h-' + x.id,
                       dropoff: (x.heldAt || {}).end || 'Gloamwood Pkwy SE, Solvane',
                       card: Object.assign({}, x.SQ, { miles: (x.heldAt || {}).miles || 9.4 }) },
            offer: Object.assign({ id: x.id, pay: 14.25, minutes: 20.0,
                                   billedMinutes: 20.0, cost: 1.4,
                                   pickup: "McDonald's (Harrowen Sq)",
                                   dropoff: 'Church St, Harrowen' }, x.SQ) });
          window.__es.push({ planner: { stops: x.stops.map((s) => ({
            kind: 'pickup', orders: 1, name: 'oe ' + s[0], expectedBy: 1189, street: s[1],
            city: null, state: null, zip: null, line: s[1] })), unfiled: 'dropoffs',
            asked: true, ms: null, at: 41 } });
        }, { SQ: SQ, id: id, stops: stops, heldAt: heldAt || null });
        await page.waitForTimeout(which === 'noSearch' ? 6000 : 3000);
        return { note: await note(),
                 lines: await page.evaluate(() => (window.__lines || []).map((l) => ({
                   cls: String((l.opts || {}).className || ''), pts: l.pts,
                   dashed: !!(l.opts || {}).dashArray }))) };
      };
      // What the figure should be off the fake's road (a quarter longer than
      // the straight line, leg by leg) and in straight lines, worked out from
      // the two runs' own lengths rather than by the page's MV.detourThrough.
      const runWant = () => page.evaluate(() => {
        const MV = window.MapView, C = { lat: 33.9526, lon: -44.5499 };
        const A = { lat: 33.9830, lon: -44.5499 }, S = { lat: 33.8779, lon: -44.4600 };
        const G = { lat: 33.9700, lon: -44.5300 };
        const run = (pts) => pts.slice(1).reduce((m, p, i) => m + MV.crowMiles(pts[i], p), 0);
        const before = run([C, A, G, S]), after = run([C, G, A, S]), base = run([C, G, S]);
        return { crow: Math.min(before, after) - base, before: before <= after,
                 alone: MV.detour(C, A, S) };
      });
      // What the public map was asked before these, which the checks below
      // read as the places of the cards above; theirs are kept apart.
      const askedBeforeRoute = publicAsked.length;
      if (which === 'both' || which === 'noRoad') {
        r.route = await heldRoute('n-route', [['Example Grill', '250 Example Road']]);
        r.routeWant = await runWant();
        /* ...and the car calls at that restaurant and leaves (visitPickups
           in server.js): the beat says so, the planner still lists it. The
           run and the figure go from the car to the end, and the restaurant
           stays on the map, faded and ticked. */
        await page.evaluate(() => window.__es.push({
          alive: true, at: Date.now(), atDropoff: false,
          heldEnd: { endPinned: false, arrived: false, endWhy: null,
                     visited: ['250 Example Road,'] } }));
        // Until the map has redrawn for the visit (the ✓ is up) and the line
        // under it is a settled figure, whichever figure it is: waiting for
        // the right one would sit out the timeout whenever it is wrong, and
        // this driver runs close to its watchdog, which would report a
        // hang instead of the check that failed.
        await page.waitForFunction(() => {
          const t = ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote'));
          return (window.__letters || []).some((l) => ((l.opts || {}).icon || {}).html === '✓')
            && /out of your way|on your way|incl\. restaurant/.test(t) && !/measuring/.test(t);
        }, null, { timeout: 4000 }).catch(() => {});
        r.routeVisited = {
          note: await note(),
          lines: await page.evaluate(() => (window.__lines || []).map((l) => ({
            cls: String((l.opts || {}).className || ''), pts: l.pts }))),
          done: await page.evaluate(() => (window.__marks || []).filter(
            (k) => String(k.popup || '').indexOf('collected') >= 0).map((k) => ({
              ll: k.ll, fill: (k.opts || {}).fillOpacity }))),
          letters: await page.evaluate(() => (window.__letters || []).map((l) => (
            ((l.opts || {}).icon || {}).html))) };
      }
      if (which === 'both') {
        // A restaurant the NucBox has no door for: no pin, and so no figure.
        r.routeNone = (await heldRoute('n-route-none',
                                       [['Example Wok', '77 Nowhere Rd']])).note;
        // A map-view.js from before the figure through the restaurant, which
        // sw.js can serve this page: its road detour would take the
        // restaurant and measure to the end alone. Taken off the page's own
        // MapView for one card, and put back.
        const thruWas = await page.evaluate(() => {
          window.__thru = window.MapView.detourThrough;
          delete window.MapView.detourThrough;
          return typeof window.__thru;
        });
        const stale = await heldRoute('n-route-stale', [['Example Grill', '250 Example Road']]);
        r.routeStale = { was: thruWas, note: stale.note,
                         pins: await page.evaluate(() => (window.__marks || []).filter(
                           (k) => String(k.popup || '').indexOf('pick up the order in your car') >= 0)
                           .length) };
        await page.evaluate(() => { window.MapView.detourThrough = window.__thru; });
        // [on time] The pair line's road miles beside the card's way line
        // are checked where that line's form is forced, figure and refusal
        // both (the answer on the card, offWayFig/offWayCant): read here it
        // was whichever form this card's line happened to settle in.
      }
      if (which === 'noSearch') {
        // The public map, which the stub answers for these three: nothing,
        // a branch 21.8 mi north of the held card's fix, and Idaho.
        r.routeLost = (await heldRoute('n-route-lost', [['Example Wok', '77 Nowhere Rd']])).note;
        r.routeOff = (await heldRoute('n-route-off', [['Example Pie', '12 Far Rd']])).note;
        r.routeWrong = (await heldRoute('n-route-wrong', [['Example Taco', '9 Idaho Rd']])).note;
      }
      if (which === 'streets') {
        // A restaurant on a numberless street the street index holds: its
        // stretch, not a door — and the run goes through some point of it.
        // A 3.0 mi held card, so only the stretch near the Square is inside,
        // going to the corner the cards above pinned.
        r.routeStreet = (await heldRoute('n-route-street', [['Example Deli', 'Larkspur Pkwy SE']],
          { miles: 3.0, end: 'Foxglove Trl & Northgate Dr, Harrowen' })).note;
      }
      r.routeAsked = publicAsked.splice(askedBeforeRoute);
      if (which === 'streets') {
        /* The street index, on the NucBox's own server, relayed. The held
           order going to a CORNER of the synthetic streets (tests/fixtures/
           streets.osm), 0.5 mi north of the Square: pinned where its two
           streets meet, and the road measured to it. */
        await push({ id: 's-corner', held: 'Foxglove Trl & Northgate Dr, Harrowen',
                     heldCard: { miles: 3.0 } });
        await page.waitForTimeout(1500);
        r.corner = await note();
        r.cornerHeld = await heldPin();
        r.cornerHow = await how();
        r.cornerKeyNow = await keyNow();
        r.cornerWant = await page.evaluate(() => 1.25 * window.MapView.detour(
          { lat: 33.9526, lon: -44.5499 }, { lat: 33.9830, lon: -44.5499 },
          { lat: 33.96, lon: -44.55 }));
        // A loop meeting the other street twice inside the held card's disc.
        await push({ id: 's-twice', held: 'Juniper Cir & Northgate Dr, Harrowen',
                     heldCard: { miles: 3.0 } });
        await page.waitForTimeout(1500);
        r.twice = await note();
        r.twiceHeld = await heldPin();
        r.twiceHow = await how();
        r.twiceKeyNow = await keyNow();
        // A numberless street the index holds: its stretch inside the held
        // card's disc, pinned at the point nearest the car, and the figure
        // the straight line's at every point of the stretch — worked out
        // here at a thousand points along the fixture's Larkspur Parkway
        // (33.948, -44.565 to -44.552), not by the page's MV.stretchSpan.
        const routesAt = async () => (await (await fetch(FAKE + '/__asked')).json())
          .filter((u) => /^\/route/.test(u)).length;
        r.stretchRoutesBefore = await routesAt();
        await push({ id: 's-stretch', held: 'Larkspur Pkwy SE, Solvane',
                     heldCard: { miles: 3.0 } });
        await page.waitForTimeout(1500);
        r.stretch = await note();
        r.stretchHeld = await heldPin();
        r.stretchHow = await how();
        r.stretchKeyNow = await keyNow();
        r.stretchRoutesAfter = await routesAt();
        r.stretchRun = await page.evaluate(() => (window.__lines || []).map(
          (l) => String((l.opts || {}).className || ''))
          .filter((c) => c.indexOf('mv-held-run') >= 0));
        r.stretchWant = await page.evaluate(() => {
          const MV = window.MapView, C = { lat: 33.9526, lon: -44.5499 };
          const A = { lat: 33.9830, lon: -44.5499 };
          let lo = Infinity, hi = -Infinity;
          for (let i = 0; i <= 1000; i++) {
            const d = MV.detour(C, A, { lat: 33.948, lon: -44.565 + 0.013 * i / 1000 });
            lo = Math.min(lo, d); hi = Math.max(hi, d);
          }
          return [lo, hi];
        });
        // ...and one whose figure is not one answer along it: Northgate
        // Drive runs 1.4 mi north from the Square, and the figure goes from
        // +1.8 at its north end to +4.2 at its south.
        await push({ id: 's-long', held: 'Northgate Dr, Harrowen',
                     heldCard: { miles: 3.0 } });
        await page.waitForTimeout(1500);
        r.longStreet = await note();
        r.longStreetHeld = await heldPin();
      }
      if (which === 'noSearch') {
        /* The router set and the held end a pin its own card refuses: the
           public map's Gloamwood Parkway, 7.3 mi from a held card that
           printed 0.5. A road drawn to it would be a road to a red pin, so
           the held run stays the straight line it always was. */
        await push({ id: 'ns-off', heldCard: { miles: 0.5 } });
        await page.waitForTimeout(4000);
        r.offHeldLines = await page.evaluate(() => (window.__lines || []).map(
          (l) => String((l.opts || {}).className || '')));
        r.offHeldPin = await page.evaluate(() => (window.__marks || []).filter(
          (k) => String(k.popup || '').indexOf('where the order in your car is going') >= 0)
          .map((k) => (k.opts || {}).fillColor));
      }
      r.publicAsked = publicAsked;
      out.nbx[which] = r;
      await page.close();
    }
    out.nbxAsked = await (await fetch(FAKE + '/__asked')).json();

    /* --- the answer on the card --------------------------------------------
     *
     * With an order in the car and an offer screened, the card says whether
     * the offer is along the way the car is already going: Map view's caption
     * figure, the same one, in one line (live.html showWay, MV.wayLine), with
     * no press — the card's own walk asks the NucBox, never the public map.
     * On the `both` server, the cards at Harrowen Square: the 3.0 mi card's
     * McDonald's is the fake's one 2.1 mi north, and the order in the car
     * goes to 1985 Vosk Parkway (the fake's door, 3.4 mi on, past it to the
     * north: on the way) or to Gloamwood Parkway (7.3 mi south-east: not). */
    {
      stage = 'the answer on the card';
      const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                                .then((c) => c.newPage());
      await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
      await page.addInitScript(MAPSTUB);
      const publicAsked = [];
      await page.route('**/nominatim.openstreetmap.org/**', (route) => {
        publicAsked.push(route.request().url());
        return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
      });
      const relayAsked = [];
      page.on('request', (q) => {
        const u = new URL(q.url());
        if (/^\/api\/nbx\//.test(u.pathname)) relayAsked.push(u.pathname + u.search);
      });
      await page.goto(NBX.both + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
      await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
      const SQ = { lat: 33.9526, lon: -44.5499, gpsAge: 0.6, gpsErr: 12.0, gpsMode: 3,
                   gpsOk: true, gpsWhy: null, miles: 3.0, hasTotal: true, legs: 2, whole: true };
      // A reading and its offer line in one message, as a card that has
      // landed is: the same pay and miles on both (live.html onRecordIs).
      const card = (a) => page.evaluate((x) => {
        const c = Object.assign({}, x.SQ, x.card || {});
        window.__es.push({
          ready: true, locked: true, whole: true, state: 'no', perHour: 18.0,
          grossPerHour: 22.0, pay: x.pay || 14.25, minutes: 20.0, miles: c.miles, cost: 1.4,
          target: 25, band: 15,
          stack: Object.assign({ pay: 23.25, minMinutes: 20, maxMinutes: 38, worst: 18.2,
                                 best: 26.4, state: 'warn', sure: true, uncosted: false,
                                 ends: x.ends || null }, x.stack || {}),
          holding: { pay: 9.0, minutes: 18.0, holdId: 'w-hold-' + x.id,
                     dropoff: x.held, card: Object.assign({}, x.SQ, { miles: 9.4 }) },
          offer: x.noOffer ? undefined
            : Object.assign({ id: x.id, pay: x.pay || 14.25, minutes: 20.0,
                              billedMinutes: 20.0, cost: 1.4,
                              pickup: x.pickup || "McDonald's (Harrowen Sq)",
                              dropoff: 'Church St, Harrowen' }, c) });
      }, Object.assign({ SQ: SQ }, a));
      // The line as drawn: its words, its sentence, its form, and every
      // colour on it (the element and each part, text, outline and fill).
      const way = () => page.evaluate(() => {
        const w = document.getElementById('way');
        const cs = (e) => { const s = getComputedStyle(e);
          return [s.color, s.borderTopColor, s.backgroundColor]; };
        return { shown: !w.hidden && w.getBoundingClientRect().height > 0,
                 text: w.textContent, said: w.title, cls: w.className,
                 colours: [w].concat([].slice.call(w.querySelectorAll('*'))).map(cs) };
      });
      const caption = () => page.evaluate(() => ((n) => (n.classList.contains('chipped')
        ? n.title : n.textContent))(document.getElementById('viewNote')).trim());
      // Until the line is an answer (not "CHECKING THE ROUTE"), or 4 s.
      const settled = () => page.waitForFunction(() => {
        const w = document.getElementById('way');
        return !w.hidden && !/CHECKING/.test(w.textContent);
      }, null, { timeout: 4000 }).catch(() => {});
      const r = {};
      // The order in the car going on past the pickup: on the way.
      await card({ id: 'w-on', held: '1985 Vosk Parkway, Tellmoor', ends: 'same-side' });
      r.first = await way();
      await settled();
      r.on = await way();
      r.onMapMade = await page.evaluate(() => !!window.__lmap);
      r.onRelay = relayAsked.slice();
      r.onWant = await page.evaluate(() => window.MapView.detour(
        { lat: 33.9526, lon: -44.5499 }, { lat: 33.9830, lon: -44.5499 },
        { lat: 34.0010, lon: -44.5560 }));
      // ...and Map view opened on it now: its caption and what it asked.
      await page.click('#viewMode');            // → scene
      await page.waitForTimeout(150);
      await page.click('#viewMode');            // → map
      await page.waitForFunction(() => /road mi|your way|no pin/.test(((n) => (n.classList
        .contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote'))),
        null, { timeout: 4000 }).catch(() => {});
      r.onCaption = await caption();
      r.onAfterMap = await way();
      r.onRelayMap = relayAsked.slice();
      // The order in the car going the other way: out of the way, in Map view.
      await card({ id: 'w-out', held: 'Gloamwood Pkwy SE, Solvane', ends: 'elsewhere' });
      await page.waitForFunction(() => /out of your way/.test(((n) => (n.classList
        .contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote'))),
        null, { timeout: 4000 }).catch(() => {});
      await settled();
      r.out = await way();
      r.outCaption = await caption();
      // A 0.6 mi card whose nearest McDonald's is 1.2 mi off: no pin, no figure.
      await card({ id: 'w-cant', held: 'Gloamwood Pkwy SE, Solvane', pickup: "McDonald's",
                   card: { lat: 33.9700, lon: -44.5650, miles: 0.6 } });
      await page.waitForFunction(() => /no pin/.test(((n) => (n.classList
        .contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote'))),
        null, { timeout: 4000 }).catch(() => {});
      await settled();
      r.cant = await way();
      r.cantCaption = await caption();
      // ...its whole sentence one tap away, and back on a second.
      await page.click('#way');
      r.cantOpen = await way();
      await page.click('#way');
      r.cantClosed = await way();
      // A new card read before its offer line has come: the record is still
      // the card before, and its answer is not this card's.
      await card({ id: 'w-next', held: 'Gloamwood Pkwy SE, Solvane', pay: 9.99, noOffer: true });
      await page.waitForTimeout(400);
      r.notYet = await way();
      // The night palette: the same line, no verdict colour in it either.
      await card({ id: 'w-out', held: 'Gloamwood Pkwy SE, Solvane', ends: 'elsewhere' });
      await settled();
      await page.evaluate(() => document.documentElement.classList.add('night'));
      r.outNight = await way();
      await page.evaluate(() => document.documentElement.classList.remove('night'));
      /* [on time] The pair line's road miles to the pickup (onTimeSaid's
         fallback, server.js offWayMi) beside each form of this line, both
         forced: left to it while it states its figure (OUT OF THE WAY ·
         +x road mi), and said by the pair line while it refuses (CAN'T
         TELL · NO PIN), where they had been left to a line saying none (the
         owner's snaps of 22 Dec). Read past the one-second tick, so the
         pair line has seen the line's answer (wayFigured). */
      const pairWords = () => page.evaluate(() => {
        const ot = document.querySelector('#stack .ontime');
        const w = document.getElementById('way');
        return { ontime: ot ? ot.textContent.trim() : null, way: w.textContent,
                 more: (document.querySelector('#stack .more') || {}).textContent || null };
      });
      await card({ id: 'w-out', held: 'Gloamwood Pkwy SE, Solvane', ends: 'elsewhere',
                   stack: { offWayMi: 1.24 } });
      await settled();
      await page.waitForTimeout(1200);
      r.offWayFig = await pairWords();
      await card({ id: 'w-cant', held: 'Gloamwood Pkwy SE, Solvane', pickup: "McDonald's",
                   card: { lat: 33.9700, lon: -44.5650, miles: 0.6 },
                   stack: { offWayMi: 1.24 } });
      await settled();
      await page.waitForTimeout(1200);
      r.offWayCant = await pairWords();
      // The verdict's own colours, as the stylesheet defines them, day and
      // night, to hold the line's colours against.
      r.verdictColours = await page.evaluate(() => {
        const out = [];
        const probe = document.createElement('i');
        document.body.appendChild(probe);
        for (const night of [false, true]) {
          document.documentElement.classList.toggle('night', night);
          for (const v of ['--go', '--go-dim', '--warn', '--warn-dim', '--no', '--no-dim',
                           '--doubt', '--doubt-dim']) {
            probe.style.color = 'var(' + v + ')';
            out.push(getComputedStyle(probe).color);
          }
        }
        document.documentElement.classList.remove('night');
        probe.remove();
        return out;
      });
      r.publicAsked = publicAsked;
      await page.close();
      /* ...and a rig with no NucBox set (the main server): nothing the card
         may ask without the press, so no line — until Map view, pressed, has
         answered for the card off the public map, and then that answer. */
      const bare = await browser.newContext({ viewport: { width: 800, height: 480 } })
                                .then((c) => c.newPage());
      await bare.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
      await bare.addInitScript(MAPSTUB);
      await bare.route('**/nominatim.openstreetmap.org/**', (route) => {
        const q = decodeURIComponent(new URL(route.request().url()).searchParams.get('q') || '');
        const hit = { "McDonald's (Harrowen Sq)": [33.9830, -44.5499],
                      'Gloamwood Pkwy SE, Solvane': [33.8779, -44.4600],
                      'Church St, Harrowen': [33.9580, -44.5520] }[q];
        return route.fulfill({ status: 200, contentType: 'application/json',
          body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                        display_name: q }] : []) });
      });
      await bare.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
      await bare.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
      await bare.evaluate((SQ) => window.__es.push({
        ready: true, locked: true, whole: true, state: 'no', perHour: 18.0, grossPerHour: 22.0,
        pay: 14.25, minutes: 20.0, miles: 3.0, cost: 1.4, target: 25, band: 15,
        stack: { pay: 23.25, minMinutes: 20, maxMinutes: 38, worst: 18.2, best: 26.4,
                 state: 'warn', sure: true, uncosted: false, ends: null },
        holding: { pay: 9.0, minutes: 18.0, holdId: 'w-bare', dropoff: 'Gloamwood Pkwy SE, Solvane',
                   card: Object.assign({}, SQ, { miles: 9.4 }) },
        offer: Object.assign({ id: 'w-bare-card', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
                               cost: 1.4, pickup: "McDonald's (Harrowen Sq)",
                               dropoff: 'Church St, Harrowen' }, SQ) }), SQ);
      await bare.waitForTimeout(800);
      r.bareShut = await bare.evaluate(() => {
        const w = document.getElementById('way');
        return { hidden: w.hidden, text: w.textContent };
      });
      await bare.click('#viewMode');            // → scene
      await bare.waitForTimeout(150);
      await bare.click('#viewMode');            // → map
      await bare.waitForFunction(() => /out of your way|on your way/.test(
        document.getElementById('viewNote').textContent), null, { timeout: 8000 }).catch(() => {});
      r.bareMap = await bare.evaluate(() => {
        const w = document.getElementById('way');
        return { hidden: w.hidden, text: w.textContent, said: w.title,
                 caption: document.getElementById('viewNote').textContent.trim() };
      });
      await bare.close();
      out.wayCard = r;
    }

    /* --- the map shows the difference --------------------------------------
     *
     * An offer screened while an order is held, in Map view, on the `both`
     * server: the held run — the car, the order's restaurant (the fake's
     * Example Grill, 250 Example Road, 1.7 mi north-east of the Square), its
     * end on Gloamwood Parkway — solid in its amber; the miles this card adds,
     * dashed in violet along the gap the figure chose; the stops numbered in
     * the order the car would call at them, the new pickup in its slot; and
     * the view framed on the car and those stops once per card, and not again
     * on the beats and the same card's messages after it. */
    {
      stage = 'the map shows the difference';
      const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                                .then((c) => c.newPage());
      await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
      await page.addInitScript(MAPSTUB);
      await page.route('**/nominatim.openstreetmap.org/**', (route) => route.fulfill({
        status: 200, contentType: 'application/json', body: '[]' }));
      await page.goto(NBX.both + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
      await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
      const SQ = { lat: 33.9526, lon: -44.5499, gpsAge: 0.6, gpsErr: 12.0, gpsMode: 3,
                   gpsOk: true, gpsWhy: null, miles: 3.0, hasTotal: true, legs: 2, whole: true };
      // The car's dot, where the card came up, moved north by `dLat` degrees.
      const beat = (dLat) => page.evaluate((f) => window.__es.push({
        alive: true, gps: { state: 'ok', ageSeconds: 0.5, fix: f } }),
        { lat: 33.9526 + (dLat || 0), lon: -44.5499, gpsAge: 0.5, gpsErr: 12.0, gpsMode: 3,
          gpsOk: true, gpsWhy: null, freshFor: 19.6 });
      const card = (id, pay, extra) => page.evaluate((x) => window.__es.push({
        ready: true, locked: true, whole: true, state: 'no', perHour: 18.0, grossPerHour: 22.0,
        pay: x.pay, minutes: 20.0, miles: 3.0, cost: 1.4, target: 25, band: 15,
        holding: { pay: 9.0, minutes: 18.0, holdId: 'h-diff', dropoff: 'Gloamwood Pkwy SE, Solvane',
                   card: Object.assign({}, x.SQ, { miles: 9.4 }) },
        offer: Object.assign({ id: x.id, pay: x.pay, minutes: 20.0, billedMinutes: 20.0, cost: 1.4,
                               pickup: "McDonald's (Harrowen Sq)",
                               dropoff: 'Church St, Harrowen' }, x.SQ, x.extra || {}) }),
        { SQ: SQ, id: id, pay: pay, extra: extra || null });
      const look = () => page.evaluate(() => {
        const by = (s) => ((window.__marks || []).filter(
          (m) => String(m.popup || '').indexOf(s) >= 0)[0] || {}).ll || null;
        const p = (ll) => ll && { lat: ll[0], lon: ll[1] };
        const at = { C: by('where you were'), A: by('pick this one up'),
                     G: by('pick up the order in your car'),
                     S: by('where the order in your car is going'), drop: by('drop it here') };
        const t = at.C && at.A && at.G && at.S
          ? window.MapView.detourThrough(p(at.C), p(at.A), [p(at.G)], p(at.S)) : null;
        const k = document.getElementById('mapKey');
        return {
          note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(
            document.getElementById('viewNote')).trim(),
          at: at, gap: t ? t.gap : null,
          letters: (window.__letters || []).map((l) => [String(((l.opts || {}).icon || {}).html || ''),
                                                        l.ll]),
          lines: (window.__lines || []).map((l) => ({
            cls: String((l.opts || {}).className || ''), dashed: !!(l.opts || {}).dashArray,
            colour: (l.opts || {}).color, pts: l.pts })),
          fits: (window.__fits || []).slice(),
          key: k.hidden ? null : k.innerText.replace(/\s+/g, ' ').trim() };
      });
      const settled = () => page.waitForFunction(() => {
        const n = document.getElementById('viewNote');
        const t = n.classList.contains('chipped') ? n.title : n.textContent;
        return /incl\. restaurant/.test(t) && !/measuring|placing/.test(t);
      }, null, { timeout: 6000 }).catch(() => {});
      const r = {};
      await beat(0);
      await card('d-1', 14.25);
      await page.evaluate(() => window.__es.push({ planner: { stops: [
        { kind: 'pickup', orders: 1, name: 'oe Example Grill', expectedBy: 1189,
          street: '250 Example Road', city: null, state: null, zip: null,
          line: '250 Example Road' }], unfiled: 'dropoffs', asked: true, ms: null, at: 41 } }));
      await page.click('#viewMode');            // → scene
      await page.waitForTimeout(150);
      await page.click('#viewMode');            // → map
      await settled();
      r.first = await look();
      // The next card, in Map view: its frame, once, and nothing after it
      // while the car moves a little and the scanner says the card again.
      await page.evaluate(() => { window.__fits = []; });
      await card('d-2', 15.5);
      await page.waitForFunction(() => (window.__fits || []).length > 0, null,
                                 { timeout: 6000 }).catch(() => {});
      await page.waitForTimeout(300);
      r.next = await look();
      for (const d of [0.0004, 0.0008, 0.0012]) {
        await beat(d);
        await page.waitForTimeout(150);
      }
      await card('d-2', 15.5);
      await card('d-2', 15.5);
      await page.waitForTimeout(1200);
      r.later = await look();
      // ...and the same card as an Early look card (the owner's snaps of 22
      // Dec 2026): no yardstick, so no figure — but every pin is in and none
      // refused, so the stops are numbered all the same, and the added leg
      // is drawn by road, one question (drawnPlan, askAddRoad).
      // (Its door printed: under an Early look card the disc is the 60 mi
      // box, where the fake's McDonald's are four that disagree; and not
      // 1985 Vosk Parkway, which the fake's router has no road to.)
      await card('d-3', 15.5, { earlyLook: true,
                                pickup: 'Example Noodles (120 Marrowby Lane)' });
      await page.waitForFunction(() => {
        const n = document.getElementById('viewNote');
        const t = n.classList.contains('chipped') ? n.title : n.textContent;
        return /Early look/.test(t) && !/measuring|placing/.test(t)
          && (window.__letters || []).some((l) => /^\d+$/.test(
            String(((l.opts || {}).icon || {}).html || '')));
      }, null, { timeout: 6000 }).catch(() => {});
      await page.waitForTimeout(600);
      r.early = await look();
      out.mapDiff = r;
      await page.close();
    }
  }

  /* --- the map over a card that names nowhere ------------------------------
   *
   * Most cards are this: 129 of the driver's own 272 name no dropoff, and Uber
   * prints no address at all until you accept. showMap says so and returns at
   * once — no lookups, no await — so the line is on the glass BEFORE the blank
   * pixel that closed the stream finishes loading.
   *
   * That load runs the frame handler, over a map. Unguarded it overwrites the
   * line with "camera view · inset is what the reader sees" and, with nothing
   * async behind it to put the line back, that is what stays there: a caption
   * describing a picture, under a map, on the commonest card there is.
   */
  {
    stage = 'the map over a card that names nowhere';
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    let askedHere = 0;
    await page.route('**/nominatim.openstreetmap.org/**', (route) => {
      askedHere++;
      return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15, holding: null,
      offer: { id: 'o-nowhere', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
               miles: 4.0, cost: 1.4 } }));
    await page.waitForTimeout(300);
    await page.click('#viewMode');
    await page.waitForTimeout(150);
    await page.click('#viewMode');
    await page.waitForTimeout(1200);
    out.mapNowhere = await page.evaluate(() => ({
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim(),
      mapShown: getComputedStyle(document.getElementById('liveMap')).display !== 'none',
      gone: document.getElementById('viewWrap').classList.contains('gone') }));
    out.mapNowhere.asked = askedHere;
    await page.close();
  }

  /* --- a stored map mode: honoured, and asking the public map nothing -----
   *
   * The owner, 19 Dec 2026, asked which way: "Remember Map; NucBox only". So
   * Map view comes back on load, and the gate moved from the mode to the
   * lookup: a map nobody pressed for in this page asks the public geocoder
   * nothing (live.html, mapPressed), and says how many places it left for a
   * press. Here a card names two places, there is no NucBox, and the
   * geocoder must not hear a word.
   */
  {
    stage = 'a stored map mode is honoured, the public map not asked';
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    await page.addInitScript(() => {
      try { localStorage.setItem('uberscan.liveView', 'map'); } catch (e) { /* private */ }
    });
    let askedOnLoad = 0;
    await page.route('**/nominatim.openstreetmap.org/**', (route) => {
      askedOnLoad++;
      return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    // A card with both ends named, so there would be something to look up if
    // the page were going to.
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd' },
      offer: { id: 'o-stored', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
               miles: 4.0, cost: 1.4, pickup: 'Chipotle (Tallett Pkwy)',
               dropoff: 'Belvan Rd, Harrowen' } }));
    await page.waitForTimeout(2500);
    out.mapStored = await page.evaluate(() => ({
      label: document.getElementById('viewMode').textContent.trim(),
      mapShown: getComputedStyle(document.getElementById('liveMap')).display !== 'none',
      imgShown: getComputedStyle(document.getElementById('view')).display !== 'none',
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim(),
      drew: (window.__marks || []).length }));
    out.mapStored.askedOnLoad = askedOnLoad;
    await page.close();
  }

  /* --- what is on the glass before the first answer -----------------------
   *
   * The car is the one mark on this map that was MEASURED rather than looked
   * up, so it is the one that can go up before a single question does. Nothing
   * reached the glass until every lookup had finished: 1.6s for a card that
   * names no dropoff, 3.8s for three fresh places, 6.0s when the box refuses
   * all three — and not an empty rectangle for those seconds, the PREVIOUS
   * card's pins, because the only teardown is inside drawMap.
   *
   * The geocoder answers slowly here on purpose. Everywhere else in this file
   * it answers in a millisecond, so the first PLACE lands almost as early as
   * the car and the two orders are indistinguishable — a check taken against
   * that stub passes whether the car is drawn first or not.
   */
  {
    stage = 'the map mode: the car goes up before the first answer';
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    await page.route('**/nominatim.openstreetmap.org/**', async (route) => {
      const u = new URL(route.request().url());
      const q = decodeURIComponent(u.searchParams.get('q') || '');
      await new Promise((r) => setTimeout(r, 1200));
      const hit = { 'Chipotle (Tallett Pkwy)': [34.020, -44.580],
                    'Belvan Rd, Harrowen': [33.980, -44.500],
                    'Gorrel Springs Rd': [33.900, -44.640] }[q];
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                      display_name: q }] : []) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.evaluate(() => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd' },
      offer: { id: 'o-first', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
               miles: 4.0, cost: 1.4, pickup: 'Chipotle (Tallett Pkwy)',
               dropoff: 'Belvan Rd, Harrowen', ...window.__CARD } }));
    await page.waitForTimeout(300);
    await page.click('#viewMode');            // → scene
    await page.waitForTimeout(150);
    await page.click('#viewMode');            // → map
    // A DEADLINE, and it has to be one: the first geocoder answer is 1200ms
    // away, so a mark on the glass now is the car and nothing else. Waiting
    // long enough would pass either way, which is this project's sixth fault
    // class. 500ms leaves 700ms of margin at both ends on a loaded box.
    await page.waitForTimeout(500);
    out.mapFirstMark = { early: await page.evaluate(
      () => (window.__marks || []).map(function (m) {
        return m.opts && m.opts.fillColor; })) };
    await page.waitForTimeout(5000);
    out.mapFirstMark.settled = await page.evaluate(
      () => (window.__marks || []).length);
    await page.close();
  }

  /* --- the one line in the `finally`, from both sides ----------------------
   *
   * `mapFor` is what says which card the pins on the glass belong to, and the
   * finally is the only place that can forget it. Both directions are faults
   * and they are opposite faults, which is why this is one stage.
   *
   * FORGET IT TOO LITTLE and a walk the driver left half way through keeps the
   * key. Every early return in showMap happens before the settled draw, so
   * nothing ever reaches mapDrew for that card — and coming back takes the
   * "nothing to redraw" branch, which re-states `lastLine` and re-fits
   * `lastBounds`. Those belong to the card BEFORE it. The driver gets the last
   * offer's detour over the last offer's pins, under this offer's figures, and
   * it never corrects itself, because the key says this card is already drawn.
   *
   * FORGET IT TOO MUCH and a drawMap that THROWS nulls the key under a live
   * map, and the line below the guard re-enters showMap at once. Leaflet
   * throwing mid-draw is not exotic — it is what a pane resized to zero, a
   * removed layer or a bad coordinate does — and on a panel read while driving
   * an unbounded retry is the whole shift.
   *
   * A press during the journal fetch for the car's position was the other
   * case this stage drove. That fetch is gone — the car is the card's own fix,
   * on the offer line, with nothing awaited for it — so the case it made
   * reachable went with it, and the walk below is the await that remains.
   */
  {
    stage = 'the map mode: a walk left half way, and a draw that throws';
    const SEEN = {
      'Chipotle (Tallett Pkwy)':   [34.020, -44.580],
      'Belvan Rd, Harrowen':       [33.980, -44.500],
      'Gorrel Springs Rd':         [33.900, -44.640],
      'Tallett Pkwy & Vosk Pkwy':  [34.100, -44.500],
      'Dorvan Hwy, Harrowen':      [33.950, -44.700],
      'Rook Hill Rd, Ivyhame':     [34.070, -44.700],
      'Villa Mora Way':            [33.870, -44.560],
    };
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    // Kept on this side rather than pushed into the page, so recording a
    // question costs nothing and cannot move the timings this stage turns on.
    const askedHere = [];
    await page.route('**/nominatim.openstreetmap.org/**', (route) => {
      const u = new URL(route.request().url());
      const q = decodeURIComponent(u.searchParams.get('q') || '');
      askedHere.push(q);
      // One place the geocoder REFUSES rather than answers nothing for. A
      // refusal is never remembered — see Geocoder.lookup — so every re-entry
      // below pays the rate limit for it again, which is what puts a real gap
      // between two re-entries instead of spinning them through microtasks.
      if (q.indexOf('Flaky Rd') === 0) {
        return route.fulfill({ status: 500, contentType: 'text/plain', body: 'no' });
      }
      const hit = SEEN[q];
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                      display_name: q }] : []) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    const card = (id, pickup, dropoff) => ({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd' },
      offer: { id: id, pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
               miles: 4.0, cost: 1.4, pickup: pickup, dropoff: dropoff } });
    const pins = () => page.evaluate(
      () => (window.__marks || []).map(function (m) { return m.ll.join(','); }));

    // A card that finishes, so `lastLine` and `lastBounds` hold something that
    // belongs to it and to no later card.
    await page.evaluate((c) => window.__es.push(c),
                        card('o-fin-1', 'Chipotle (Tallett Pkwy)', 'Belvan Rd, Harrowen'));
    await page.waitForTimeout(300);
    await page.click('#viewMode');            // → scene
    await page.waitForTimeout(150);
    await page.click('#viewMode');            // → map
    await page.waitForTimeout(5200);
    out.mapFinally = { settledPins: await pins() };

    /* ...and left during the WALK, which is the case the comment in the
       finally describes: some of this card's pins are up, none of its words
       are. */
    stage = 'the map mode: left while the places were being looked up';
    await page.evaluate((c) => window.__es.push(c),
                        card('o-fin-3', 'Rook Hill Rd, Ivyhame', 'Villa Mora Way'));
    // Waited FOR rather than timed: the moment wanted is the one where some of
    // this card is up and some of it is still out, and polling for it is what
    // makes the press below land inside the walk on a loaded box. Empty if it
    // never came, which fails the check rather than quietly skipping it.
    out.mapFinally.midWalkPins = await page.evaluate(`(async () => {
      var until = Date.now() + 2500, m = [];
      while (Date.now() < until) {
        m = (window.__marks || []).map(function (x) { return x.ll.join(','); });
        if (m.length > 0 && m.length < 3) return m;
        await new Promise(function (r) { setTimeout(r, 40); });
      }
      return [];
    })()`);
    await page.click('#viewMode');            // map → phone, mid-walk
    await page.waitForTimeout(1900);
    await page.click('#viewMode');
    await page.waitForTimeout(200);
    await page.click('#viewMode');            // back to the map, same card
    await page.waitForTimeout(3200);
    out.mapFinally.leftMidWalk = await pins();

    /* A draw that throws, under a live map the driver has not left. The key
       must SURVIVE this: nulling it here re-enters showMap from the line under
       the guard, and that re-entry throws again. */
    stage = 'the map mode: a draw that throws under a live map';
    // Both of the moves drawMap makes, since the view is framed once a card's
    // answer is in, and on one point by setView rather than fitBounds.
    await page.evaluate(() => {
      window.__drawThrew = 0;
      window.__lmap.fitBounds = window.__lmap.setView = function () {
        window.__drawThrew += 1;
        throw new Error('Leaflet threw while drawing');
      };
    });
    await page.evaluate((c) => window.__es.push(c),
                        card('o-fin-4', 'Flaky Rd, Nowhere', 'Belvan Rd, Harrowen'));
    await page.waitForTimeout(6000);
    out.mapFinally.threw = await page.evaluate(() => window.__drawThrew || 0);
    out.mapFinally.stillOnMap = await page.evaluate(
      () => getComputedStyle(document.getElementById('liveMap')).display !== 'none');
    await page.close();
  }

  /* --- the big map: the card over the map (live.html bigButton) ----------
   *
   * The owner, 22 Dec 2026: a full-screen map with the offer card over it.
   * A switch on the map, not on the bar; remembered per browser; the map
   * told its new size and the pins framed again in what the card leaves,
   * so no pin is framed under the card; the tiles' attribution moved off
   * the corner the card covers; and none of it on a lite rig. Leaflet is
   * the stub above with the three things a control needs, an attribution
   * that says where it is, and a fit that honours its padding on the
   * stub's own projection, so where each pin lands is a measurement. */
  const BIGSTUB = `
      (function () {
        var L0 = window.L, map0 = L0.map;
        L0.DomUtil = { create: function (tag, cls, parent) {
          var e = document.createElement(tag); if (cls) e.className = cls;
          if (parent) parent.appendChild(e); return e; } };
        L0.DomEvent = { disableClickPropagation: function () {},
          on: function (el, ev, fn) { el.addEventListener(ev, fn); },
          preventDefault: function (ev) { ev.preventDefault(); } };
        L0.Control = { extend: function (proto) {
          var C = function () { this.options = proto.options || {}; };
          C.prototype.onAdd = proto.onAdd;
          C.prototype.addTo = function (m) {
            var el = this.onAdd(m); el.dataset.pos = this.options.position;
            el.style.position = 'absolute'; el.style.top = '10px'; el.style.right = '10px';
            el.style.zIndex = 1000;
            document.getElementById(m.node).appendChild(el); return this; };
          return C; } };
        L0.map = function (node) {
          var m = map0(node);
          m.attributionControl = { pos: 'bottomright',
            setPosition: function (p) { this.pos = p; return this; } };
          m.fitBounds = function (b, o) {
            o = o || {};
            var tl = o.paddingTopLeft || o.padding || [0, 0];
            var br = o.paddingBottomRight || o.padding || [0, 0];
            var W = node.clientWidth, H = node.clientHeight;
            var la = b.map(function (p) { return p[0]; }), lo = b.map(function (p) { return p[1]; });
            var dLa = Math.max(1e-6, Math.max.apply(null, la) - Math.min.apply(null, la));
            var dLo = Math.max(1e-6, Math.max.apply(null, lo) - Math.min.apply(null, lo));
            var left = tl[0], right = W - br[0], top = tl[1], bottom = H - br[1];
            var k = Math.min((right - left) / dLo, (bottom - top) / dLa);
            this.zoom = Math.log(k * 360 / 256) / Math.LN2;
            var midLa = (Math.max.apply(null, la) + Math.min.apply(null, la)) / 2;
            var midLo = (Math.max.apply(null, lo) + Math.min.apply(null, lo)) / 2;
            this.centre = [midLa + ((top + bottom) / 2 - H / 2) / k,
                           midLo - ((left + right) / 2 - W / 2) / k];
            window.__fit = b; window.__fitOpts = o;
            window.__fits = (window.__fits || []).concat([b]);
            this.later(['zoomstart', 'moveend']);
            return this; };
          return m; };
      })();
  `;
  {
    stage = 'the big map: the switch, the card over the map, the fit';
    const ctx = await browser.newContext({ viewport: { width: 1024, height: 600 } });
    const PLACES = { "Chipotle (Tallett Pkwy)": [34.020, -44.580],
                     "Belvan Rd, Harrowen": [33.980, -44.500],
                     // The order in the car ends south-east of both, under
                     // where the card goes: framed at the old padding, the
                     // card would sit on it.
                     "Ostry Mill Rd": [33.930, -44.500] };
    const geo = async (route) => {
      const q = decodeURIComponent(new URL(route.request().url()).searchParams.get('q') || '');
      const hit = PLACES[q];
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                      display_name: q }] : []) });
    };
    const offer = () => window.__es.push({
      ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0, pay: 14.25,
      minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15,
      holding: { pay: 9.0, minutes: 18.0, dropoff: 'Ostry Mill Rd', card: window.__HELD },
      offer: { id: 'o-big', pay: 14.25, minutes: 20.0, billedMinutes: 20.0, miles: 4.0,
               cost: 1.4, pickup: 'Chipotle (Tallett Pkwy)', dropoff: 'Belvan Rd, Harrowen',
               ...window.__CARD } });
    const look = () => page.evaluate(() => {
      const btn = document.querySelector('#liveMap .big-btn');
      const card = document.querySelector('.live');
      const map = document.getElementById('liveMap');
      const cr = card.getBoundingClientRect(), mr = map.getBoundingClientRect();
      // Every framed point where the stub's projection puts it, against the
      // card's box in the map's own pixels.
      const under = (window.__fit || []).filter((ll) => {
        const p = window.__lmap.latLngToContainerPoint(ll);
        const x = mr.left + p.x, y = mr.top + p.y;
        return x >= cr.left && x <= cr.right && y >= cr.top && y <= cr.bottom;
      }).length;
      // ...and where they would have been under the fit's old padding, 34px
      // all round, which is what the check below is for: a fixture whose
      // pins fall clear of the card anyway would prove nothing.
      let naive = 0;
      if ((window.__fit || []).length > 1) {
        const b = window.__fit, W = map.clientWidth, H = map.clientHeight;
        const la = b.map((p) => p[0]), lo = b.map((p) => p[1]);
        const k = Math.min((W - 68) / Math.max(1e-6, Math.max(...lo) - Math.min(...lo)),
                           (H - 68) / Math.max(1e-6, Math.max(...la) - Math.min(...la)));
        const cLa = (Math.max(...la) + Math.min(...la)) / 2;
        const cLo = (Math.max(...lo) + Math.min(...lo)) / 2;
        naive = b.filter((ll) => {
          const x = mr.left + W / 2 + (ll[1] - cLo) * k, y = mr.top + H / 2 - (ll[0] - cLa) * k;
          return x >= cr.left && x <= cr.right && y >= cr.top && y <= cr.bottom;
        }).length;
      }
      return {
        naive: naive, cardFoot: Math.round(mr.bottom - cr.top),
        btn: !!btn, pressed: btn ? btn.getAttribute('aria-pressed') : null,
        pos: btn ? btn.parentNode.dataset.pos : null,
        size: btn ? [btn.offsetWidth, btn.offsetHeight] : null,
        glyph: btn ? !!btn.querySelector('svg') && !/[^\x00-\x7f]/.test(btn.textContent) : null,
        big: document.body.classList.contains('bigmap'),
        hasbig: map.classList.contains('hasbig'),
        stored: localStorage.getItem('uberscan.bigMap'),
        mapW: Math.round(mr.width), cardW: Math.round(cr.width),
        cardOnMap: cr.left >= mr.left && cr.right <= mr.right + 0.5 && cr.top >= mr.top,
        sized: window.__sized || 0, fits: (window.__fits || []).length,
        // The map made and on the glass: a lite page that never opened Map
        // view would draw no switch for that reason alone.
        made: !!window.__lmap, mapShown: !map.hidden && mr.width > 0,
        pad: window.__fitOpts || null, framed: (window.__fit || []).length, under: under,
        attribution: window.__lmap && window.__lmap.attributionControl
          ? window.__lmap.attributionControl.pos : null };
    });
    let page = await ctx.newPage();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    await page.addInitScript(BIGSTUB);
    await page.route('**/nominatim.openstreetmap.org/**', geo);
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.evaluate(offer);
    await page.waitForTimeout(300);
    await page.click('#viewMode');
    await page.waitForTimeout(200);
    await page.click('#viewMode');
    await page.waitForTimeout(4500);
    out.bigMap = { before: await look() };
    await page.click('#liveMap .big-btn', { timeout: 5000 }).catch(() => {});
    await page.waitForTimeout(600);
    out.bigMap.on = await look();
    // ...remembered: the same browser, the page loaded again, Map view as
    // it was left.
    await page.close();
    page = await ctx.newPage();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    await page.addInitScript(BIGSTUB);
    await page.route('**/nominatim.openstreetmap.org/**', geo);
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.evaluate(offer);
    await page.waitForTimeout(2500);
    out.bigMap.again = await look();
    await page.click('#liveMap .big-btn', { timeout: 5000 }).catch(() => {});
    await page.waitForTimeout(600);
    out.bigMap.off = await look();
    await page.close();
    await ctx.close();
    // ...and a lite rig: no switch and no class, whatever this browser kept.
    // Run twice over the same page, kept view and kept switch, with only
    // /api/lite's answer changed (the review of 22 Dec: a lite page whose
    // map never came up drew no switch for that reason alone, and passed):
    // a full rig draws the switch and the big map, a lite one neither.
    for (const lite of [false, true]) {
      stage = 'the big map: ' + (lite ? 'not on a lite rig' : 'the same page on a full rig');
      const lctx = await browser.newContext({ viewport: { width: 1024, height: 600 } });
      page = await lctx.newPage();
      await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
      await page.addInitScript(MAPSTUB);
      await page.addInitScript(BIGSTUB);
      await page.addInitScript(() => {
        try {
          localStorage.setItem('uberscan.liveView', 'map');
          localStorage.setItem('uberscan.bigMap', '1');
        } catch (e) { /* private */ }
      });
      await page.route('**/api/lite', (route) => route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({ lite: lite, shut: [] }) }));
      await page.route('**/nominatim.openstreetmap.org/**', geo);
      await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
      await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
      await page.evaluate(offer);
      await page.waitForTimeout(2500);
      out.bigMap[lite ? 'lite' : 'full'] = await look();
      await page.close();
      await lctx.close();
    }
  }

  // --- 📷 Snap: the control, what it says, and a press nothing answers -----
  //
  // The rig's answers are staged here — the server suite holds what it actually
  // keeps — so every line the control can say is reached on purpose, including
  // the one where nothing comes back at all. The page's clock is the fake one
  // the bar's own hung-connection block uses, so the twenty-second deadline
  // and the eight seconds the answer stays are real timers, not waited out.
  stage = '📷 Snap: the control, what it says, and a press nothing answers';
  {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.clock.install();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await phoneFrame(page);
    const replies = [];
    const posted = [];
    // The shift line up, so "it stands down while the answer shows" is a
    // claim about a line that is there to stand down.
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ offers: 435, counted: 428, setAside: 7, took: 10,
                             median: -17, earned: 140.5, earnedCost: 31.0,
                             beforeClock: 0, unreadable: null, rolled: false,
                             clockSet: true }) }));
    await page.route('**/api/snap', (route) => {
      posted.push(route.request().method());
      const next = replies.shift();
      if (!next || next === 'hang') return;      // never fulfilled, never aborted
      route.fulfill({ status: next.status || 200, contentType: 'application/json',
                      body: JSON.stringify(next.body) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await framed(page);
    await page.waitForFunction("/\\/hr/.test((document.getElementById('shift') || {}).textContent || '')",
                               null, { timeout: 8000 }).catch(() => {});
    const snapState = () => page.evaluate(() => {
      const b = document.getElementById('snap');
      if (!b) return { there: false };
      const r = b.getBoundingClientRect();
      const shift = document.getElementById('shift');
      // The drawn camera reads as "📷" here, so the lines below say what the
      // control shows; `painted` is the text it paints, held to DejaVu below.
      const cam = b.querySelector('svg.cam');
      const camR = cam ? cam.getBoundingClientRect() : null;
      const drawn = !!(camR && camR.width > 0 && camR.height > 0);
      return { there: true, text: ((drawn ? '📷' : '') + (b.textContent || '')).trim(),
               painted: b.textContent || '', off: !!b.disabled,
               title: b.title || '', failed: b.classList.contains('failed'),
               inBar: !!b.closest('.bottombar'), inRow: !!b.closest('.connbar'),
               shiftShown: !shift.hidden && getComputedStyle(shift).display !== 'none'
                           && shift.getBoundingClientRect().width > 0,
               shown: r.width > 0 && r.height > 0 && r.top >= 0
                      && r.bottom <= window.innerHeight + 1
                      && getComputedStyle(b).display !== 'none' };
    });
    const press = () => page.click('#snap', { timeout: 4000 }).then(() => true, () => false);
    out.snapControl = { before: await snapState() };
    replies.push({ body: { ok: true, name: '2026-10-07_21-14-03', said: 'saved' } });
    out.snapControl.pressed = await press();
    await page.waitForTimeout(300);
    out.snapControl.saved = await snapState();
    await page.clock.runFor(8500);
    await page.waitForTimeout(200);
    out.snapControl.back = await snapState();
    replies.push({ body: { ok: true, name: '2026-10-07_21-15-00',
                           said: 'saved — no screenshot: grim is not installed' } });
    await press();
    await page.waitForTimeout(300);
    out.snapControl.partial = await snapState();
    await page.clock.runFor(8500);
    replies.push({ status: 500, body: { ok: false,
      error: 'could not make a folder for it in /home/pi/Uber_Scan/rpi/snaps: EACCES' } });
    await press();
    await page.waitForTimeout(300);
    out.snapControl.refused = await snapState();
    await page.clock.runFor(8500);
    // ...and a connection that opens and never answers.
    replies.push('hang');
    await press();
    await page.waitForTimeout(300);
    out.snapControl.busy = await snapState();
    // ...and pressed again while that one is out: the mouse, forced past
    // Playwright's own wait for an enabled control, then Enter, Space and a
    // script's .click(). The control is what stops a second POST, being
    // disabled; there is no other guard.
    const postsBusy = posted.length;
    await page.click('#snap', { force: true, timeout: 1000 }).catch(() => {});
    await page.press('#snap', 'Enter', { timeout: 1000 }).catch(() => {});
    await page.press('#snap', 'Space', { timeout: 1000 }).catch(() => {});
    await page.evaluate(() => document.getElementById('snap').click());
    await page.waitForTimeout(300);
    out.snapControl.againWhileBusy = posted.length - postsBusy;
    await page.clock.runFor(20500);
    await page.waitForTimeout(300);
    out.snapControl.hungAfter = await snapState();
    await page.clock.runFor(8500);
    await page.waitForTimeout(200);
    out.snapControl.hungBack = await snapState();
    out.snapControl.posted = posted;
    await page.close();
    await ctx.close();
  }

  // ...and one press against the real server, nothing staged: whatever this
  // machine has by way of a desktop, the line that comes back is the server's.
  stage = '📷 Snap: one press against the real server';
  {
    const ctx = await browser.newContext({
      viewport: { width: 800, height: 480 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    const answered = page.waitForResponse((r) => r.url().endsWith('/api/snap'), { timeout: 15000 })
      .then((r) => r.json(), () => null);
    await page.click('#snap', { timeout: 4000 }).catch(() => {});
    out.snapControlReal = { reply: await answered };
    await page.waitForTimeout(200);
    out.snapControlReal.text = await page.evaluate(() => {
      const b = document.getElementById('snap');
      const cam = b.querySelector('svg.cam');
      return ((cam && cam.getBoundingClientRect().width > 0 ? '📷' : '')
              + (b.textContent || '')).trim();
    });
    await page.close();
    await ctx.close();
  }

  // --- 📷 Snaps, the page that gets them off the rig -------------------------
  //
  // On a phone, which is where it is read, against the real server: the two
  // snaps the Python side left in the folder, the one the press above made,
  // and one more made from this page.
  stage = '📷 Snaps: the list, its pictures and links, and a press from the phone';
  {
    const ctx = await browser.newContext({
      viewport: { width: 390, height: 844 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    const shelf = () => page.evaluate(async () => {
      const arts = [].slice.call(document.querySelectorAll('#shelf .snap'));
      const imgs = [].slice.call(document.querySelectorAll('#shelf img'));
      // Every picture decoded, or as far as it will get.
      await Promise.all(imgs.map((i) => i.decode().catch(() => {})));
      return arts.map((a) => ({
        when: (a.querySelector('h2').firstChild.nodeValue || '').trim(),
        age: (a.querySelector('h2 small') || {}).textContent || '',
        said: (a.querySelector('.said').textContent || '').trim(),
        why: [].slice.call(a.querySelectorAll('.why li')).map((l) => l.textContent.trim()),
        fix: [].slice.call(a.querySelectorAll('.why code')).map((c) => c.textContent),
        pics: [].slice.call(a.querySelectorAll('img')).map((i) => ({
          src: i.getAttribute('src'), loaded: i.naturalWidth > 0, alt: i.alt })),
        links: [].slice.call(a.querySelectorAll('.files a')).map((l) => ({
          href: l.getAttribute('href'), download: l.getAttribute('download'),
          text: l.firstChild.nodeValue })),
        name: a.getAttribute('data-name'),
        noted: (a.querySelector('h2 .noted') || {}).textContent,
        picks: [].slice.call(a.querySelectorAll('.pick a')).map((l) => ({
          text: l.textContent, href: l.getAttribute('href') })),
      }));
    });
    // The bar's link to the ones ticked, as a thumb would find it.
    const bar = () => page.evaluate(() => {
      const b = document.getElementById('bundleChosen');
      return { hidden: b.hidden, drawn: b.getBoundingClientRect().width > 0,
               text: b.textContent, href: b.getAttribute('href') };
    });
    const WHOLE = '2026-01-02_09-00-00';
    const SHORT = '2026-01-02_09-05-00';
    const COLD = '1970-01-03_00-00-00';
    const art = (n) => '#shelf .snap[data-name="' + n + '"]';
    // A download, followed the way a thumb follows it, and kept where the
    // Python side can read it — under a name ending .html, which is what a
    // browser opening it off the disk goes by.
    const save = async (sel, as) => {
      const [dl] = await Promise.all([
        page.waitForEvent('download', { timeout: 10000 }),
        page.click(sel, { timeout: 4000 }),
      ]);
      const to = require('path').join(process.env.SNAP_SAVE_DIR, as);
      await dl.saveAs(to);
      return { name: dl.suggestedFilename(), path: to, failure: await dl.failure() };
    };
    // Reached the way a driver reaches it: from the offers page, by its link.
    await page.goto(base + '/journal.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    out.snapsPage = {};
    out.snapsPage.followed = await Promise.all([
      page.waitForURL('**/snaps.html', { timeout: 8000 }),
      page.click('a[href="snaps.html"]', { timeout: 4000 }),
    ]).then(() => true, () => false);
    if (!out.snapsPage.followed) {
      await page.goto(base + '/snaps.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    }
    await page.waitForFunction("document.querySelectorAll('#shelf .snap').length >= 3",
                               null, { timeout: 10000 }).catch(() => {});
    out.snapsPage.first = await shelf();
    // A link that opens a file, followed rather than read off the attribute.
    const one = (out.snapsPage.first.find((s) => s.links.length) || { links: [] }).links[0];
    out.snapsPage.opened = one ? await page.evaluate(async (href) => {
      const r = await fetch(href);
      return { status: r.status, type: r.headers.get('Content-Type') };
    }, one.href) : null;
    // Two ticked, and a note typed on a third and not yet kept — all before
    // the press below, whose answer draws the list again.
    out.snapsPage.barBefore = await bar();
    await page.check(art(WHOLE) + ' .pick input', { timeout: 4000 }).catch(() => {});
    await page.check(art(SHORT) + ' .pick input', { timeout: 4000 }).catch(() => {});
    out.snapsPage.barChosen = await bar();
    await page.fill(art(COLD) + ' .noteform input', 'waiting for offers', { timeout: 4000 })
      .catch(() => {});
    out.snapsPage.noteMax = await page.evaluate(() => fetch('/api/snaps').then((r) => r.json())
      .then((j) => j.noteMax, () => null));
    out.snapsPage.maxLength = await page.evaluate(
      (s) => (document.querySelector(s) || {}).maxLength, art(WHOLE) + ' .noteform input');
    const answered = page.waitForResponse((r) => r.url().endsWith('/api/snap'), { timeout: 15000 })
      .then((r) => r.json(), () => null);
    // The press is held on its way to the rig until the page has been pressed
    // again, every way there is, so "a second press while the first is out"
    // is the case measured and not a race the first one might win.
    let snapPosts = 0;
    let letGo;
    const held = new Promise((r) => { letGo = r; });
    await page.route('**/api/snap', async (route) => {
      snapPosts += 1;
      await held;
      route.continue();
    });
    out.snapsPage.pressed = await page.click('#snapNow', { timeout: 4000 }).then(() => true, () => false);
    await page.click('#snapNow', { force: true, timeout: 1000 }).catch(() => {});
    await page.press('#snapNow', 'Enter', { timeout: 1000 }).catch(() => {});
    await page.press('#snapNow', 'Space', { timeout: 1000 }).catch(() => {});
    await page.evaluate(() => document.getElementById('snapNow').click());
    await page.waitForTimeout(300);
    out.snapsPage.postsWhileOut = snapPosts;
    letGo();
    out.snapsPage.reply = await answered;
    // The folder name as the page writes it: 2026-10-07_21-14-03 is shown as
    // 2026-10-07 21:14:03.
    const fresh = out.snapsPage.reply && out.snapsPage.reply.name;
    // A second press in the same second as the one above is `-02`, "(2)".
    out.snapsPage.freshWhen = fresh ? fresh.slice(0, 10) + ' ' + fresh.slice(11, 13) + ':'
                                      + fresh.slice(14, 16) + ':' + fresh.slice(17, 19)
                                      + (fresh.length > 19 ? ' (' + Number(fresh.slice(20)) + ')' : '')
                                    : null;
    await page.waitForFunction((w) => {
      const h = document.querySelector('#shelf .snap h2');
      return !!h && !!w && h.textContent.indexOf(w) === 0;
    }, out.snapsPage.freshWhen, { timeout: 10000 }).catch(() => {});
    out.snapsPage.said = await page.evaluate(() => ({
      text: document.getElementById('snapSaid').textContent,
      shown: !document.getElementById('snapSaid').hidden }));
    out.snapsPage.after = await shelf();
    // What the redraw kept: the two ticks, and the note typed and not kept.
    out.snapsPage.barAfter = await bar();
    out.snapsPage.ticksAfter = await page.evaluate(() =>
      [].slice.call(document.querySelectorAll('#shelf .snap'))
        .filter((a) => a.querySelector('.pick input').checked)
        .map((a) => a.getAttribute('data-name')));
    out.snapsPage.draftAfter = await page.inputValue(art(COLD) + ' .noteform input',
                                                     { timeout: 4000 }).catch(() => null);
    // A note kept, and one the rig refuses: longer than the box allows,
    // which only a page that skips the box can send, so the page's answer to
    // a refusal is measured on the one refusal a phone cannot produce.
    await page.fill(art(WHOLE) + ' .noteform input', '  trip planner ', { timeout: 4000 })
      .catch(() => {});
    await page.click(art(WHOLE) + ' .noteform button', { timeout: 4000 }).catch(() => {});
    await page.waitForFunction((s) => !!(document.querySelector(s) || {}).textContent,
                               art(WHOLE) + ' .noteSaid', { timeout: 8000 }).catch(() => {});
    const noteState = (n) => page.evaluate((s) => {
      const a = document.querySelector(s);
      if (!a) return null;
      const said = a.querySelector('.noteSaid');
      return { heading: a.querySelector('h2 .noted').textContent,
               value: a.querySelector('.noteform input').value,
               said: said.textContent, failed: said.classList.contains('failed') };
    }, art(n));
    out.snapsPage.noted = await noteState(WHOLE);
    // ...and the snap's own snap.json, as the rig serves it, before the note
    // is taken off again below.
    out.snapsPage.notedOnRig = await page.evaluate((u) => fetch(u, { cache: 'no-store' })
      .then((r) => r.json()).then((j) => j.note, () => null), '/api/snaps/' + WHOLE + '/snap.json');
    await page.evaluate((s) => {
      const i = document.querySelector(s);
      if (i) i.value = 'x'.repeat(i.maxLength + 1);
    }, art(SHORT) + ' .noteform input');
    await page.click(art(SHORT) + ' .noteform button', { timeout: 4000 }).catch(() => {});
    await page.waitForFunction((s) => !!(document.querySelector(s) || {}).textContent,
                               art(SHORT) + ' .noteSaid', { timeout: 8000 }).catch(() => {});
    out.snapsPage.refused = await noteState(SHORT);
    // One snap as one file, its note now among what it holds, and the two
    // ticked as one.
    out.snapsPage.oneFile = await save(art(WHOLE) + ' .pick a.one', 'one-snap.html')
      .catch((e) => ({ error: String(e).slice(0, 200) }));
    out.snapsPage.chosenFile = await save('#bundleChosen', 'two-snaps.html')
      .catch((e) => ({ error: String(e).slice(0, 200) }));
    // ...and the note's other answers: taken off, a rig that does not answer,
    // and one that answers with something that is not its own reply.
    const submit = async (n, value) => {
      await page.evaluate((a) => {
        const i = document.querySelector(a[0]);
        if (i) i.value = a[1];
        const s = document.querySelector(a[2]);
        if (s) s.textContent = '';
      }, [art(n) + ' .noteform input', value, art(n) + ' .noteSaid']);
      await page.click(art(n) + ' .noteform button', { timeout: 4000 }).catch(() => {});
      await page.waitForFunction((s) => !!(document.querySelector(s) || {}).textContent,
                                 art(n) + ' .noteSaid', { timeout: 8000 }).catch(() => {});
      return noteState(n);
    };
    // On the snap that was given a note typed before the press and kept over
    // its redraw: kept now, then taken off.
    out.snapsPage.keptDraft = await submit(COLD, 'waiting for offers');
    out.snapsPage.cleared = await submit(COLD, '   ');
    await page.route('**/api/snap/note', (route) => route.abort());
    out.snapsPage.unanswered = await submit(SHORT, 'offer card');
    await page.unroute('**/api/snap/note');
    await page.route('**/api/snap/note', (route) => route.fulfill({
      status: 502, contentType: 'text/html', body: '<h1>Bad gateway</h1>' }));
    out.snapsPage.notJson = await submit(SHORT, 'offer card');
    await page.unroute('**/api/snap/note');
    await page.close();
    await ctx.close();
    // The one-snap file opened the way it is opened after it has been handed
    // on: off the disk, on a phone, with no network at all.
    if (out.snapsPage.oneFile && out.snapsPage.oneFile.path) {
      const off = await browser.newContext({ viewport: { width: 390, height: 844 },
                                             deviceScaleFactor: 1, offline: true });
      const asked = [];
      off.on('request', (r) => asked.push(r.url().slice(0, 80)));
      const pg = await off.newPage();
      await pg.goto('file://' + out.snapsPage.oneFile.path, { waitUntil: 'load' }).catch(() => {});
      out.snapsPage.offline = await pg.evaluate(async () => {
        const imgs = [].slice.call(document.images);
        await Promise.all(imgs.map((i) => i.decode().catch(() => {})));
        const bytes = (href) => {
          const bin = atob(href.slice(href.indexOf(',') + 1));
          return new TextDecoder().decode(Uint8Array.from(bin, (c) => c.charCodeAt(0)));
        };
        const d = document.documentElement;
        return {
          title: document.title,
          pics: imgs.map((i) => ({ alt: i.alt, loaded: i.naturalWidth > 0 })),
          records: [].slice.call(document.querySelectorAll('details')).map((x) => ({
            file: x.querySelector('summary').textContent.split(' — ')[0],
            text: x.querySelector('pre').textContent,
            saved: bytes(x.querySelector('a').href),
            as: x.querySelector('a').getAttribute('download') })),
          scripts: document.scripts.length,
          sideways: d.scrollWidth > d.clientWidth + 1,
        };
      }).catch((e) => ({ error: String(e).slice(0, 200) }));
      out.snapsPage.offline.asked = asked.filter((u) => !/^(file|data):/.test(u));
      await off.close();
    }
  }

  // --- what the rig says about itself, on the connection row ---------------
  //
  // The GPS and the Pi ride the heartbeat, and the page says something about
  // them only when something is wrong. Measured on the two panels the rig
  // ships on, in the phone layout, with a shift line on the row beside it —
  // because the shift line is what the note has to win the width from, and a
  // row measured empty measures nothing.
  out.health = {};
  for (const panel of [['800x480', 800, 480], ['480x320', 480, 320]]) {
    stage = 'health note: ' + panel[0];
    const page = await browser.newContext({
      viewport: { width: panel[1], height: panel[2] }, deviceScaleFactor: 1,
    }).then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await phoneFrame(page);
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, status: 'scanning',
        scanner: { enabled: true, running: true, error: null },
        last: { ready: false, state: 'empty', locked: false, text: '' },
        lastAgeMs: 30000, heardAgeMs: 900, offer: null, holding: null }) }));
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ offers: 9, counted: 8, setAside: 1, took: 2, median: 21,
                             earned: 48.4, earnedCost: 12.0, beforeClock: 0,
                             unreadable: null, rolled: false, clockSet: true }) }));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await framed(page);
    await page.waitForTimeout(600);
    await page.evaluate(() => { if (window.__es && window.__es.onopen) window.__es.onopen(); });
    const row = () => page.evaluate(() => {
      const m = (id) => {
        const e = document.getElementById(id);
        const r = e.getBoundingClientRect();
        const cs = getComputedStyle(e);
        return { text: (e.textContent || '').trim(), hidden: e.hidden,
                 shown: r.width > 0 && r.height > 0 && cs.display !== 'none'
                        && r.left >= 0 && r.right <= window.innerWidth + 1
                        && r.top >= 0 && r.bottom <= window.innerHeight + 1,
                 // Whole: nothing ellipsised off the end.
                 whole: e.scrollWidth <= e.clientWidth + 1,
                 w: Math.round(r.width), sw: e.scrollWidth,
                 // ...and the heat guard's chip in it, with its sentence.
                 chip: e.querySelector('.chip') ? e.querySelector('.chip').textContent : null,
                 title: e.title || '',
                 // ...and the first chip's colour against the pass colour's
                 // (the NucBox out of reach is drawn in it), and the words'.
                 chipColor: e.querySelector('.chip') ? getComputedStyle(e.querySelector('.chip')).color : null,
                 color: cs.color };
      };
      const noColor = (() => {
        const t = document.createElement('span');
        t.style.color = 'var(--no)';
        document.body.appendChild(t);
        const c = getComputedStyle(t).color;
        t.remove();
        return c;
      })();
      const d = document.documentElement;
      return { conn: m('conn'), health: m('health'), shift: m('shift'),
               fits: d.scrollWidth <= d.clientWidth + 1 && d.scrollHeight <= d.clientHeight + 1,
               phone: document.body.classList.contains('phoneview'), noColor: noColor,
               rowColor: getComputedStyle(document.querySelector('.connbar')).color };
    });
    const say = async (beat) => {
      await page.evaluate((b) => window.__es.push(Object.assign({ alive: true, at: 1,
        tooBright: false, tooDim: false, notSaving: null }, b)), beat);
      await page.waitForTimeout(150);
      return row();
    };
    // Every beat says whether the heat guard is on, as the scanner sends it
    // (scan_pi.HeatGuard): on with any throttle word now, at 75°C and over,
    // and off below 70 with none.
    const NOPI = { cpuC: null, cpuCWhy: 'no thermal zone', throttled: null,
                   throttledWhy: 'no vcgencmd on this machine', heatGuard: false };
    const slot = {};
    slot.off = await say(Object.assign({ gps: { state: 'off', ageSeconds: null } }, NOPI));
    slot.notYet = await say(Object.assign({ gps: { state: null, ageSeconds: null } }, NOPI));
    // A dip in the supply at 6pm that is over: since-boot only, nothing now.
    slot.ok = await say({ gps: { state: 'ok', ageSeconds: 0.4 }, cpuC: 52.1, cpuCWhy: null,
                          throttled: { now: [], sinceBoot: ['under-voltage'] }, throttledWhy: null,
                          heatGuard: false });
    slot.stale = await say(Object.assign({ gps: { state: 'stale', ageSeconds: 119.6 } }, NOPI));
    slot.lost = await say(Object.assign({ gps: { state: 'lost', ageSeconds: null } }, NOPI));
    slot.hot = await say({ gps: { state: 'ok', ageSeconds: 0.4 }, cpuC: 84.6, cpuCWhy: null,
                           throttled: { now: ['temp limit', 'throttled', 'capped'],
                                        sinceBoot: ['temp limit', 'throttled', 'capped'] },
                           throttledWhy: null, heatGuard: true });
    // The guard held on through the band as the Pi cools, and off again in
    // it: the page says what the beat says, and holds no threshold of its own.
    slot.cooling = await say({ gps: { state: 'ok', ageSeconds: 0.4 }, cpuC: 72.3, cpuCWhy: null,
                               throttled: { now: [], sinceBoot: ['temp limit'] },
                               throttledWhy: null, heatGuard: true });
    slot.cooled = await say({ gps: { state: 'ok', ageSeconds: 0.4 }, cpuC: 72.3, cpuCWhy: null,
                              throttled: { now: [], sinceBoot: ['temp limit'] },
                              throttledWhy: null, heatGuard: false });
    // The widest the row was asked to hold before the chip: the widest Pi
    // word with its temperature, and a GPS stale for longer than a sixteen-
    // hour day, so four digits of minutes. Measured, 296px of 456 on the
    // 3.5" hat; with the chip in the word's place, 260.
    slot.both = await say({ gps: { state: 'stale', ageSeconds: 60000 }, cpuC: 84.6, cpuCWhy: null,
                            throttled: { now: ['temp limit', 'throttled', 'capped'],
                                         sinceBoot: ['temp limit'] }, throttledWhy: null,
                            heatGuard: true });
    // ...and the shape a weak car supply gives, the commonest of them, with
    // the GPS two hours gone — the app's timer having run out mid-shift. With
    // the temperature beside the supply this was 315px and the ellipsis took
    // the GPS's "min".
    slot.weak = await say({ gps: { state: 'stale', ageSeconds: 7380 }, cpuC: 61.0, cpuCWhy: null,
                           throttled: { now: ['under-voltage', 'throttled'],
                                        sinceBoot: ['under-voltage', 'throttled'] },
                           throttledWhy: null, heatGuard: true });
    // The NucBox's services not answering (server.js nbxDown, on the beat):
    // one, then all three beside the widest Pi chip and a GPS stale for
    // sixteen hours, then all answering again.
    slot.nbxStreets = await say(Object.assign({ gps: { state: 'ok', ageSeconds: 0.4 },
                                                nucboxDown: ['streets'] }, NOPI));
    slot.nbxAll = await say({ gps: { state: 'stale', ageSeconds: 60000 }, cpuC: 84.6,
                              cpuCWhy: null,
                              throttled: { now: ['temp limit'], sinceBoot: ['temp limit'] },
                              throttledWhy: null, heatGuard: true,
                              nucboxDown: ['search', 'route', 'streets'] });
    slot.nbxBack = await say(Object.assign({ gps: { state: 'ok', ageSeconds: 0.4 },
                                             nucboxDown: [] }, NOPI));
    // ...and the whole NucBox out of reach for a minute or more (server.js
    // nbxOffOut; the owner's 9 Nov shift, the car's hotspot out of data from
    // 19:12): alone, beside the widest Pi chip and a GPS sixteen hours stale,
    // refused instead of timed out, with no route at all, and back.
    const at712 = await page.evaluate(() => {
      const d = new Date();
      d.setHours(19, 12, 4, 0);
      return d.getTime();
    });
    const off = (why, kind, rigOffline) => ({ since: at712, why: why, kind: kind, rigOffline: rigOffline,
                                              services: ['search', 'route', 'streets'] });
    slot.nbxOff = await say(Object.assign({ gps: { state: 'ok', ageSeconds: 0.4 },
                                            nucboxDown: ['search', 'route', 'streets'],
                                            nucboxOff: off('timed out after 3 s', 'timeout', false) },
                                          NOPI));
    slot.nbxOffAll = await say({ gps: { state: 'stale', ageSeconds: 60000 }, cpuC: 84.6,
                                 cpuCWhy: null,
                                 throttled: { now: ['temp limit'], sinceBoot: ['temp limit'] },
                                 throttledWhy: null, heatGuard: true,
                                 nucboxDown: ['search', 'route', 'streets'],
                                 nucboxOff: off('timed out after 3 s', 'timeout', false) });
    slot.nbxOffRefused = await say(Object.assign({ gps: { state: 'ok', ageSeconds: 0.4 },
                                                   nucboxDown: ['search', 'route', 'streets'],
                                                   nucboxOff: off('refused', 'refused', false) },
                                                 NOPI));
    slot.nbxOffNet = await say(Object.assign({ gps: { state: 'ok', ageSeconds: 0.4 },
                                               nucboxDown: ['search', 'route', 'streets'],
                                               nucboxOff: off('network unreachable', 'unreachable',
                                                              true) }, NOPI));
    slot.nbxOffBack = await say(Object.assign({ gps: { state: 'ok', ageSeconds: 0.4 },
                                                nucboxDown: [], nucboxOff: null }, NOPI));
    // A Took that replaced the order in the car (server.js writes the old
    // one's drop row `by: 'replaced'`): said on this row for a minute.
    await page.evaluate(() => window.__es.push({ heldReplaced: { at: 1, saidForMs: 60000 } }));
    slot.replaced = await say({ gps: { state: 'ok', ageSeconds: 0.4 }, cpuC: 84.6, cpuCWhy: null,
                                throttled: { now: ['temp limit'], sinceBoot: ['temp limit'] },
                                throttledWhy: null, heatGuard: true });
    // The GPS put the order down (server.js gpsArrival): said on this row for
    // a minute, beside the widest Pi word.
    await page.evaluate(() => window.__es.push({ gpsDrop: { at: 1, saidForMs: 60000 } }));
    slot.gpsDrop = await say({ gps: { state: 'ok', ageSeconds: 0.4 }, cpuC: 84.6, cpuCWhy: null,
                               throttled: { now: ['temp limit'], sinceBoot: ['temp limit'] },
                               throttledWhy: null, heatGuard: true });
    // The socket drops. The note is a word off a heartbeat, and with no
    // heartbeat it is a word about a minute that has passed.
    await page.evaluate(() => { if (window.__es && window.__es.onerror) window.__es.onerror(); });
    await page.waitForTimeout(150);
    slot.dropped = await row();
    out.health[panel[0]] = slot;
    await page.close();
  }

  // --- the Trip Planner's stops, after a ⌖ press -----------------------------
  //
  // Driven off the stream the way the rig sends them: a `planner` line, with
  // the scanner's reason for filing none of its stops as the order's end, and
  // for a planner it could file one from, a `dropoff` line after it. On the
  // rig's own 1024x600; whether they FIT is rpi/test_layout.py's question.
  // Names, streets and houses invented.
  stage = 'the Trip Planner stops';
  {
    const stop = (kind, orders, name, by, line) => ({ kind: kind, orders: orders,
      name: name, expectedBy: by, street: null, city: null, state: null, zip: null,
      line: line });
    const FOUR = [stop('pickup', 1, 'oe Burger Barn', 712, '310 Mill St, Ruswold'),
                  stop('pickup', 2, 'Taco Hut', 725, null),
                  stop('dropoff', 1, 'Lee M.', 751, '77 Birch Ln NW, Ruswold, GA 90675'),
                  stop('dropoff', 1, 'Sam R.', 768, null)];
    const SIX = [1, 2, 3, 4, 5, 6].map((n) => stop('pickup', 1, 'Shop ' + n, 700 + n, null));
    const ONE = [stop('dropoff', 1, 'Pat Q.', 978, '4821 Kestrel Dr, Harrowen')];
    const TOWN_ONLY = [stop('dropoff', 1, 'Pat Q.', 978, 'Harrowen')];
    const KESTREL = { line: '4821 Kestrel Dr, Harrowen', street: '4821 Kestrel Dr',
                      city: 'Harrowen', state: 'GA', zip: null, found: true, asked: true };
    let statusHolding = null;
    const page = await browser.newContext({
      viewport: { width: 1024, height: 600 }, deviceScaleFactor: 1,
    }).then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    // What the glass says about the stops and the button, taken in the page so
    // a check can take it in the same turn as the click it is about — before
    // the one-second tick has had a chance to put anything right.
    await page.addInitScript(() => {
      window.__stopsNow = () => {
        const s = document.getElementById('stops');
        const r = s.getBoundingClientRect();
        const d = document.getElementById('dest');
        return { shown: !s.hidden && r.height > 0 && getComputedStyle(s).display !== 'none',
                 lines: [].slice.call(s.children).map((c) => c.textContent),
                 label: (d.textContent || '').trim(), title: d.getAttribute('title') || '',
                 failed: d.classList.contains('failed'), done: d.classList.contains('done') };
      };
    });
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, status: 'scanning',
        scanner: { enabled: true, running: true, error: null },
        last: null, lastAgeMs: null, heardAgeMs: 400, offer: null,
        holding: statusHolding }) }));
    // The rig's answers to a press and to Drop, so the order in the car is the
    // one this page was told about: the test server itself holds none, and
    // its "nothing held" reply would put the order down under the check.
    await page.route('**/api/dropoff', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, holding: true }) }));
    await page.route('**/api/delivered', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true }) }));
    const open = async () => {
      await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
      await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
      await page.waitForTimeout(500);
    };
    const push = async (m, wait) => {
      await page.evaluate((x) => window.__es.push(x), m);
      await page.waitForTimeout(wait || 200);
    };
    const stops = () => page.evaluate(() => window.__stopsNow());
    const press = async () => {
      await page.evaluate(() => document.getElementById('dest').click());
      await page.waitForTimeout(150);
    };
    const EMPTY = { ready: false, state: 'empty', track: null };
    const HELD = Object.assign({}, READINGS.deducted, {
      holding: { pay: 12, minutes: 30, dropoff: null }, stack: null });
    const slot = {};
    await open();
    await push({ phase: 'scanning', message: '' });
    await push({ alive: true, at: Date.now(), tooBright: false, tooDim: false });
    // An order in the car, its card gone: the state ⌖ is pressed in.
    await push(HELD);
    await push(EMPTY);
    await press();
    await push({ planner: { stops: FOUR, unfiled: 'dropoffs', asked: true, ms: null, at: 1 } });
    slot.four = await stops();
    // ...and then the order's end, read after all: the navigation screen seen
    // unprompted, which the server files on an order that has none.
    await push({ dropoff: { line: '12 Oak St, Harrowen, GA 90660', street: '12 Oak St',
                            city: 'Harrowen', state: 'GA', zip: '90660', found: true,
                            asked: false, at: 2 } });
    slot.fourThenEnd = await stops();
    await push({ planner: { stops: SIX, unfiled: null, asked: true, ms: null, at: 3 } });
    slot.six = await stops();
    // A card arrives and is being judged; then it goes, unrecorded.
    await push(HELD);
    slot.underVerdict = await stops();
    await push(EMPTY);
    slot.afterVerdict = await stops();
    // The rig re-aiming: the card shows the mount's own measurements, and the
    // stops wait until it is scanning again.
    await push({ phase: 'aim', message: '', cardPixels: 820, sharpness: 41,
                 stable: 2, need: 6 });
    slot.aiming = await stops();
    await push({ phase: 'scanning', message: '' });
    slot.afterAiming = await stops();
    // ...and a card that IS recorded: the destination the press read goes,
    // and the stops go with it.
    await push({ offer: { id: 'o-next', pay: 9.5, minutes: 20, perHour: 18,
                          dropoff: null, endRefused: true }, at: 4 });
    await push(EMPTY);
    slot.afterNewOffer = await stops();
    await push(HELD);
    await push(EMPTY);
    // The other two reasons the scanner can give, each in the words it has.
    await press();
    await push({ planner: { stops: ONE, unfiled: 'list', asked: true, ms: null, at: 5 } });
    slot.list = await stops();
    await press();
    await push({ planner: { stops: TOWN_ONLY, unfiled: 'address', asked: true, ms: null,
                            at: 6 } });
    slot.address = await stops();
    // One dropoff the scanner could file: the stops, then the address.
    await press();
    await push({ planner: { stops: ONE, unfiled: null, asked: true, ms: null, at: 7 } }, 50);
    await push({ dropoff: Object.assign({ at: 8 }, KESTREL) });
    slot.one = await stops();
    // Pressed again with all of that on the glass: its green answer is gone in
    // the same turn as the click, before an answer and before the tick, and
    // the order in the car's stops stay (a press merges, 24 Oct).
    slot.repressed = await page.evaluate(() => {
      document.getElementById('dest').click();
      return window.__stopsNow();
    });
    await page.waitForTimeout(1200);
    slot.repressedLater = await stops();
    await push({ planner: { stops: ONE, unfiled: null, asked: true, ms: null, at: 9 } }, 50);
    await push({ dropoff: Object.assign({ at: 10 }, KESTREL) });
    slot.beforeDrop = await stops();
    // Put down: the order, its destination and its stops together — looked at
    // the moment Drop's answer has been taken, which is when the button goes,
    // before the one-second tick could take the stops off instead.
    await page.evaluate(() => {
      window.__atDrop = null;
      const drop = document.getElementById('drop');
      const watch = new MutationObserver(() => {
        if (drop.hidden && window.__atDrop === null) {
          window.__atDrop = window.__stopsNow();
          watch.disconnect();
        }
      });
      watch.observe(drop, { attributes: true });
      drop.click();
    });
    await page.waitForFunction(() => window.__atDrop !== null, null, { timeout: 5000 })
      .catch(() => {});
    slot.atDrop = await page.evaluate(() => window.__atDrop);
    // A panel reloaded mid-delivery, off what the server kept on the order...
    statusHolding = { pay: 12, minutes: 30, dropoff: null, dropoffScanned: false,
                      planner: { stops: ONE, unfiled: null }, heldMs: 60000 };
    await open();
    slot.reloaded = await stops();
    // ...with a two-dropoff planner and an end read since, unprompted...
    statusHolding = { pay: 12, minutes: 30, dropoff: '12 Oak St, Harrowen, GA 90660',
                      dropoffScanned: true, planner: { stops: FOUR, unfiled: 'dropoffs' },
                      heldMs: 60000 };
    await open();
    slot.reloadedEnd = await stops();
    // ...and with nothing held, nothing.
    statusHolding = null;
    await open();
    slot.reloadedNone = await stops();
    out.planner = slot;
    await page.close();
  }

  // --- a rig that cannot see -------------------------------------------------
  //
  // The owner's rig read once in 9.4 days: the heartbeat came every four
  // seconds and this page said "scanner reading" throughout. The beat now says
  // when the camera cannot see, and the page puts it where the verdict goes, in
  // red. Measured on the three panels the rig is bolted to, in the phone layout
  // that is the one in the car, against the bar as it stood before: the bar
  // holds six and nothing about this may move it.
  out.blind = {};
  const BLINDLOOK = () => {
    const v = document.getElementById('verdict');
    const lab = document.getElementById('verdictLabel');
    const warn = document.getElementById('warn');
    const vr = v.getBoundingClientRect();
    const inside = (r) => r.width > 0 && r.height > 0
      && r.top >= vr.top - 0.5 && r.bottom <= vr.bottom + 0.5
      && r.left >= vr.left - 0.5 && r.right <= vr.right + 0.5
      && r.top >= -0.5 && r.bottom <= window.innerHeight + 0.5;
    const box = (el) => {
      const r = el.getBoundingClientRect();
      return [r.left, r.top, r.width, r.height].map((n) => Math.round(n * 10) / 10)
        .concat([getComputedStyle(el).display]);
    };
    const cs = getComputedStyle(v), ls = getComputedStyle(lab);
    const d = document.documentElement;
    return {
      cls: v.className, label: lab.textContent.trim(),
      glyph: getComputedStyle(lab, '::before').content,
      note: warn.hidden ? '' : warn.textContent.trim(),
      noteTitle: warn.hidden ? '' : warn.title,
      labelColor: ls.color, noteColor: getComputedStyle(warn).color,
      border: cs.borderTopStyle, borderColor: cs.borderTopColor,
      fill: cs.backgroundColor,
      labelIn: inside(lab.getBoundingClientRect()),
      noteIn: !warn.hidden && inside(warn.getBoundingClientRect()),
      noteWhole: warn.scrollHeight <= warn.clientHeight + 1,
      rate: getComputedStyle(document.querySelector('#verdict .rate')).display === 'none'
        ? '' : document.getElementById('perHour').textContent.trim(),
      detail: document.getElementById('detail').textContent.trim(),
      conn: document.getElementById('conn').textContent.trim(),
      bar: JSON.stringify([].slice.call(document.querySelector('.bottombar').children).map(box)),
      fits: d.scrollWidth <= d.clientWidth + 1 && d.scrollHeight <= d.clientHeight + 1,
      phone: document.body.classList.contains('phoneview'),
      dot: document.getElementById('dot').classList.contains('on'),
    };
  };
  for (const panel of [['800x480', 800, 480], ['1024x600', 1024, 600], ['480x320', 480, 320]]) {
    stage = 'a rig that cannot see: ' + panel[0];
    const page = await browser.newContext({
      viewport: { width: panel[1], height: panel[2] }, deviceScaleFactor: 1,
    }).then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await phoneFrame(page);
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, status: 'scanning',
        scanner: { enabled: true, running: true, error: null },
        last: { ready: false, state: 'empty', locked: false, text: '' },
        lastAgeMs: 30000, heardAgeMs: 900, offer: null, holding: null }) }));
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ offers: 0, counted: 0, setAside: 0, took: 0,
                             beforeClock: 0, unreadable: null, rolled: false, clockSet: true }) }));
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await framed(page);
    await page.waitForTimeout(600);
    await page.evaluate(() => { if (window.__es && window.__es.onopen) window.__es.onopen(); });
    const beat = async (blind) => {
      await page.evaluate((b) => window.__es.push({ alive: true, at: 1, tooBright: false,
        tooDim: false, notSaving: null, blind: b }), blind);
      await page.waitForTimeout(150);
      return page.evaluate(BLINDLOOK);
    };
    const push = async (msg) => {
      await page.evaluate((m) => window.__es.push(m), msg);
      await page.waitForTimeout(150);
      return page.evaluate(BLINDLOOK);
    };
    const slot = {};
    await push({ phase: 'scanning', message: '' });
    // A card on the panel, the verdict a driver acts on, and the bar as it is.
    slot.seeing = await push(Object.assign({}, READINGS.deducted));
    slot.seeingBeat = await beat(null);
    // The camera freezes on that card. The verify beat goes on reading the
    // frozen card, and each reading looks as fresh as a real one.
    slot.stalled = await beat('stalled');
    slot.frozenRead = await push(Object.assign({}, READINGS.deducted));
    slot.dark = await beat('dark');
    slot.back = await beat(null);
    // ...and between offers, with no reading on the panel at all.
    await push(Object.assign({}, READINGS.deducted, { ready: false, state: 'empty',
                                                      perHour: null }));
    slot.idleDark = await beat('dark');
    // A word this page was not taught still takes the verdict's place.
    slot.unknown = await beat('smoke');
    // The supervisor restarts a stalled camera, and the autopilot speaks for the
    // new process before the scanner's first beat does.
    await beat('stalled');
    slot.restarted = await push({ phase: 'check', message: 'checking the camera and the reader' });
    out.blind[panel[0]] = slot;
    await page.close();
  }

  // --- two orders in the car (carrying two on) -------------------------------
  stage = 'two orders in the car';
  //
  // The panel with the server carrying two: a line per order, "N dropoffs read
  // · whose?", the chooser over the verdict pane — and closing after ten
  // seconds of the page's own clock with nothing sent — Drop ▾ with the bar
  // still six controls, the Undo after a Took that added an order, and the
  // pair line saying it is against ① only. Messages as server.js sends them
  // (ordersForPanel, chooserForPanel); the replies stubbed. Invented streets.
  {
    const ctx = await browser.newContext({
      viewport: { width: 1024, height: 600 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.clock.install({ time: Date.now() });
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    const posted = [];
    // A rig with its scanner running, so the status row can carry the GPS
    // drop's words once the socket is up (the ⌖ step at the end).
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, scanner: { enabled: true, running: true, error: null },
                             last: null, heardAgeMs: 0, offer: null, holding: null }) }));
    let markReply = null;
    let markStatus = 200;
    let dropReply = { ok: true, wasHolding: true };
    await page.route('**/api/choose', (route) => {
      posted.push({ url: '/api/choose', body: route.request().postData() });
      route.fulfill({ status: 200, contentType: 'application/json',
                      body: JSON.stringify({ ok: true }) });
    });
    await page.route('**/api/delivered', (route) => {
      posted.push({ url: '/api/delivered', body: route.request().postData() });
      route.fulfill({ status: 200, contentType: 'application/json',
                      body: JSON.stringify(dropReply) });
    });
    await page.route('**/api/offers/mark', (route) => {
      posted.push({ url: '/api/offers/mark', body: route.request().postData() });
      route.fulfill({ status: markStatus, contentType: 'application/json',
                      body: JSON.stringify(markReply || { ok: true }) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 })
              .catch(() => {});
    const tick = (ms) => page.clock.runFor(ms);
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    // A reply is real network, not the page's clock: waited for on this side,
    // until the page shows it (the Undo up), a second at most.
    const undoUp = async () => {
      for (let i = 0; i < 40; i++) {
        if (await page.evaluate(() => !document.getElementById('undo').hidden)) return;
        await new Promise((r) => setTimeout(r, 25));
      }
    };
    // ...and a press's post, until it has reached the stub.
    const sent = async (n) => {
      for (let i = 0; i < 40 && posted.length < n; i++) {
        await new Promise((r) => setTimeout(r, 25));
      }
    };
    const look = () => page.evaluate(() => {
      // On this 1024x600 page the pair line is its short form (live.html
      // stackCompact); its words — the on-time hint, "with the one you
      // have", "vs ① only", "with ① + ②" — are a tap on it away, and the
      // tap is what is read here, then put back.
      const st0 = document.getElementById('stack');
      const tapped = !st0.hidden && st0.classList.contains('compact');
      if (tapped) st0.click();
      const out = (() => {
      const shown = (el) => {
        if (!el || el.hidden) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && getComputedStyle(el).display !== 'none';
      };
      const text = (el) => (el ? (el.textContent || '').replace(/\s+/g, ' ').trim() : '');
      const parts = (el) => [].slice.call(el.children).filter(shown).map(text)
        .filter(Boolean).join(' ');
      const ch = document.getElementById('chooser');
      const bar = [].slice.call(document.querySelector('.bottombar').children).filter(shown);
      const det = document.querySelector('#detail .held');
      const vs = document.querySelector('#stack .vs');
      return {
        one: shown(document.getElementById('heldLine'))
          ? parts(document.getElementById('heldLine')) : null,
        two: shown(document.getElementById('heldLine2'))
          ? parts(document.getElementById('heldLine2')) : null,
        whose: shown(document.getElementById('whose'))
          ? text(document.getElementById('whose')) : null,
        detail: shown(det) ? parts(det) : null,
        // Each row as it reads: its parts side by side.
        chooser: shown(ch) ? [].slice.call(ch.children).map((c) => (c.children.length
          ? [].slice.call(c.children).map(text).join(' ') : text(c))) : null,
        drop: text(document.getElementById('drop')),
        bar: bar.length,
        undo: shown(document.getElementById('undo'))
          ? text(document.getElementById('undo')) : null,
        vs: shown(vs) ? text(vs) : null,
        // The pair line's words after its range (`.more`), and with two in
        // the car, against both, which two (`.both`).
        more: shown(document.getElementById('stack'))
          ? text(document.querySelector('#stack .more')) : null,
        both: shown(document.querySelector('#stack .both'))
          ? text(document.querySelector('#stack .both')) : null,
        // ...and "same store as ①" (live.html sameNote, server.js
        // sameStoreOf) wherever it is drawn — the head of the address line,
        // or the pair line on the 3.5" hat — with the verdict it sits under:
        // its class, its word and its rate; and the address line's ends.
        same: [document.querySelector('#places .same'), document.querySelector('#stack .same')]
          .filter(shown).map(text).join(' + ') || null,
        ends: [].slice.call(document.querySelectorAll('#places .end')).map(text),
        // ...and the store's measured wait on the address line (waitNote).
        wait: shown(document.querySelector('#places .wait'))
          ? text(document.querySelector('#places .wait')) : null,
        // ...and the on-time hint beside the pair line (live.html onTimeSaid).
        ontime: shown(document.querySelector('#stack .ontime'))
          ? text(document.querySelector('#stack .ontime')) : null,
        // ...and what accepting adds, last in those words (live.html addsSaid).
        adds: shown(document.querySelector('#stack .adds'))
          ? text(document.querySelector('#stack .adds')) : null,
        verdict: [document.getElementById('verdict').className,
                  text(document.getElementById('verdictLabel')),
                  text(document.getElementById('perHour'))].join(' | '),
        status: text(document.getElementById('health')),
      };
      })();
      if (tapped) st0.click();
      return out;
    });
    const A = { n: 1, pay: 9.48, minutes: 40, holdId: 'c-a@1', dropoff: '4821 Kestrel Dr, Harrowen',
                card: null, endPinned: true, arrived: false, endWhy: null, app: 'uber',
                addOn: false, of: null };
    const B = { n: 2, pay: 28.08, minutes: 55, holdId: 'c-b@2', dropoff: null, card: null,
                endPinned: false, arrived: false, endWhy: null, app: 'uber', addOn: false,
                of: null };
    await push({ phase: 'scanning', message: '' });
    await push({ alive: true, at: Date.now(), tooBright: false, tooDim: false });
    // A card on the record, then ✓ Took on it: the reply says it ADDED ②.
    await push({ offer: { id: 'c-b', pay: 28.08, minutes: 55, perHour: 20 }, at: 1 });
    await push({ holding: A, orders: [A] });
    markReply = { ok: true, holding: true, held: A, orders: [A, B], replaced: null,
                  added: { holdId: 'c-b@2', id: 'c-b', pay: 28.08, undoForMs: 5000 } };
    await page.evaluate(() => document.getElementById('took').click());
    await undoUp();
    await tick(300);
    const added = await look();
    await tick(5200);
    const undoGone = await look();
    // ...and the Undo itself, after another Took that added one, pressed:
    // the untick, for the order that Took added.
    await push({ offer: { id: 'c-c', pay: 6.25, minutes: 20, perHour: 18 }, at: 2 });
    markReply = { ok: true, holding: true, held: A, orders: [A, B], replaced: null,
                  added: { holdId: 'c-c@3', id: 'c-c', pay: 6.25, undoForMs: 5000 } };
    await page.evaluate(() => document.getElementById('took').click());
    await undoUp();
    await tick(300);
    markReply = { ok: true, holding: true, held: A, orders: [A], replaced: null };
    posted.length = 0;
    await page.evaluate(() => document.getElementById('undo').click());
    await sent(1);
    await tick(300);
    const undone = { look: await look(), posted: posted.slice() };
    // ...and an Undo the journal refuses: the order it was for stays in the
    // car and on the record as taken, so ✓ Took stays — and the bar says the
    // Undo was not saved, where it was pressed.
    await push({ offer: { id: 'c-e', pay: 9.25, minutes: 24, perHour: 23 }, at: 5 });
    markReply = { ok: true, holding: true, held: A, orders: [A, B], replaced: null,
                  added: { holdId: 'c-e@5', id: 'c-e', pay: 9.25, undoForMs: 5000 } };
    await page.evaluate(() => document.getElementById('took').click());
    await undoUp();
    await tick(300);
    const tookNow = () => page.evaluate(() => ({
      label: document.getElementById('took').textContent.replace(/\s+/g, ' ').trim(),
      pressed: document.getElementById('took').getAttribute('aria-pressed') }));
    const beforeRefused = await tookNow();
    markStatus = 500;
    markReply = { ok: false, error: 'read-only file system' };
    posted.length = 0;
    await page.evaluate(() => document.getElementById('undo').click());
    await sent(1);
    await undoUp();
    await tick(300);
    const refusedUndo = Object.assign({ before: beforeRefused, posted: posted.length },
                                      await tookNow(), { look: await look() });
    markStatus = 200;
    await tick(5200);
    // Two in the car again, between offers, with two addresses nobody owns.
    await push({ holding: A, orders: [A, B], unowned: 2 });
    await push({ ready: false, state: 'empty', track: null });
    await tick(1100);
    const between = await look();
    // [in car list] ...a tap on ②'s line opens the offers page, as ①'s does
    // (the navigation cancelled in the page, so the page stays).
    const line2Tap = await page.evaluate(() => {
      const asked = [];
      const h = (e) => { asked.push(e.destination.url.replace(/^.*\//, '')); e.preventDefault(); };
      navigation.addEventListener('navigate', h);
      document.getElementById('heldLine2').click();
      navigation.removeEventListener('navigate', h);
      return asked;
    });
    // A card up, and its pair line, with both in the car: against both
    // (Advice.stackMany, which says how many, `heldCount`).
    await push(Object.assign({}, READINGS.deducted, {
      holding: A, orders: [A, B], unowned: 0,
      stack: { pay: 40.0, worst: 18.2, best: 31.0, minMinutes: 55, maxMinutes: 120,
               leftMinutes: 55, state: 'warn', sure: false, uncosted: false, ends: null,
               heldCount: 2, leftEach: [40, 55] } }));
    await tick(300);
    const offerUp = await look();
    // ...and the same with carrying two OFF and two read back at boot: the
    // server weighs the card against ① alone and says so, `vsFirst`.
    await push(Object.assign({}, READINGS.deducted, {
      holding: A, orders: [A, B], unowned: 0,
      stack: { pay: 40.0, worst: 18.2, best: 31.0, minMinutes: 55, maxMinutes: 80,
               state: 'warn', sure: false, uncosted: false, ends: null, vsFirst: true } }));
    await tick(300);
    const offerFirst = await look();
    // The same store as an order in the car (the owner's decision of 18 Oct
    // 2026): the card against both, its pickup ②'s store — "same store as
    // ②" beside "with ① + ②", and nothing else on the card moved; with one
    // order, "same store as in car"; a stack without it, and none at all,
    // draw nothing.
    const twoStack = { pay: 40.0, worst: 18.2, best: 31.0, minMinutes: 55, maxMinutes: 120,
                       leftMinutes: 55, state: 'warn', sure: false, uncosted: false, ends: null,
                       heldCount: 2, leftEach: [40, 55] };
    await push(Object.assign({}, READINGS.deducted, { holding: A, orders: [A, B], unowned: 0,
                                                      stack: twoStack }));
    await tick(300);
    const sameBefore = await look();
    await push(Object.assign({}, READINGS.deducted, { holding: A, orders: [A, B], unowned: 0,
      stack: Object.assign({}, twoStack, { sameStore: 'c-b@2', sameStoreN: 2 }) }));
    await tick(300);
    const sameTwo = await look();
    await push(Object.assign({}, READINGS.deducted, { holding: A, orders: [A], unowned: 0,
      stack: { pay: 40.0, worst: 18.2, best: 31.0, minMinutes: 40, maxMinutes: 65,
               leftMinutes: 40, state: 'warn', sure: false, uncosted: false, ends: null,
               sameStore: 'c-a@1', sameStoreN: 1 } }));
    await tick(300);
    const sameOne = await look();
    await push(Object.assign({}, READINGS.deducted, { holding: A, orders: [A], unowned: 0,
      stack: { pay: 40.0, worst: 18.2, best: 31.0, minMinutes: 40, maxMinutes: 65,
               leftMinutes: 40, state: 'warn', sure: false, uncosted: false, ends: null } }));
    await tick(300);
    const sameGone = await look();
    await push(Object.assign({}, READINGS.deducted, { holding: A, orders: [A], unowned: 0,
                                                      stack: null }));
    await tick(300);
    const sameNoStack = await look();
    // The store's usual wait at similar hours (server.js storeWaitNote,
    // since the owner's 7 Nov shift): "usually ~4 min wait (n=3)" on the
    // address line, beside the same-store note or alone, nothing under
    // three waits, and nothing else on the card moved (no pace re-timing).
    const waitOne = { holding: A, orders: [A], unowned: 0,
      stack: { pay: 40.0, worst: 18.2, best: 31.0, minMinutes: 40, maxMinutes: 65,
               leftMinutes: 40, state: 'warn', sure: false, uncosted: false, ends: null,
               sameStore: 'c-a@1', sameStoreN: 1 } };
    const waits = {};
    for (const [k, w] of [['with', { n: 3, usualMin: 4 }], ['one', { n: 2, usualMin: 4 }],
                          ['without', null]]) {
      await push(Object.assign({}, READINGS.deducted, waitOne, w ? { storeWait: w } : {}));
      await tick(300);
      waits[k] = await look();
    }
    await push(Object.assign({}, READINGS.deducted, { holding: null, stack: null,
                                                      storeWait: { n: 3, usualMin: 0.4 } }));
    await tick(300);
    waits.alone = await look();
    // The on-time hint (server.js onTimeHint, the owner's decision of 20 Oct
    // 2026): "both on time", "② late ~7 min", nothing with none — beside the
    // pair line, the verdict as it was.
    const oneStack = { pay: 40.0, worst: 18.2, best: 31.0, minMinutes: 40, maxMinutes: 65,
                       leftMinutes: 40, state: 'warn', sure: false, uncosted: false, ends: null };
    const onTimes = {};
    for (const [k, extra] of [['both', { onTime: 'both' }],
                              ['late2', { onTime: 'late2', lateMin: 7 }],
                              ['late1', { onTime: 'late1', lateMin: 12 }],
                              ['noMin', { onTime: 'late2', lateMin: null }],
                              ['miles', { offWayMi: 1.24 }],
                              // ...and a DoorDash card with its store and no
                              // customer (server.js alongHint): the store's
                              // road, the customer's range, "along your route".
                              ['along', { along: { pickMi: 0.4, dropLo: 0, dropHi: 3.8,
                                                   along: false } }],
                              ['alongOne', { along: { pickMi: 0, dropLo: 1.2, dropHi: 1.2,
                                                      along: false } }],
                              ['alongYes', { along: { pickMi: 0.1, dropLo: 0, dropHi: 0.9,
                                                      along: true } }],
                              ['alongMiles', { offWayMi: 1.24,
                                               along: { pickMi: 1.2, dropLo: 0.5, dropHi: 4.1,
                                                        along: false } }],
                              // ...and what accepting adds by road (server.js
                              // addedHint; the owner's decisions of 22 Dec):
                              // through the new drop, to the pickup with the
                              // along range beside it, and after the on-time
                              // hint where there is one.
                              ['added', { offWayMi: 1.24,
                                          added: { addMi: 3.0, addSec: 365, incl: 'drop',
                                                   order: ['D1', 'PN', 'DN'] } }],
                              ['addedPick', { along: { pickMi: 6.9, dropLo: 0, dropHi: 6.9,
                                                       along: false },
                                              added: { addMi: 6.9, addSec: 826, incl: 'pickup',
                                                       order: ['PN', 'D1'] } }],
                              ['addedLate', { onTime: 'late2', lateMin: 7,
                                              added: { addMi: 3.0, addSec: 365, incl: 'drop',
                                                       order: ['D1', 'PN', 'DN'] } }],
                              ['none', {}]]) {
      await push(Object.assign({}, READINGS.deducted, { holding: A, orders: [A], unowned: 0,
        stack: Object.assign({}, oneStack, extra) }));
      await tick(300);
      onTimes[k] = await look();
    }
    // ⌖ with no cue: the chooser, over the verdict pane.
    await push({ chooser: { id: 'choose-1', kind: 'scan', line: '77 Birch Ln, Ruswold, GA',
                            rows: [{ pick: 'c-a@1', n: 1, pay: 9.48, end: A.dropoff },
                                   { pick: 'c-b@2', n: 2, pay: 28.08, end: null }],
                            card: { pick: 'card', pay: 12.5 }, closesInMs: 10000 } });
    await tick(300);
    const chooser = await look();
    posted.length = 0;
    await tick(10000);
    const closed = { look: await look(), posted: posted.slice() };
    // ...answered: the row posts its pick.
    await push({ chooser: { id: 'choose-2', kind: 'scan', line: '77 Birch Ln, Ruswold, GA',
                            rows: [{ pick: 'c-a@1', n: 1, pay: 9.48, end: A.dropoff },
                                   { pick: 'c-b@2', n: 2, pay: 28.08, end: null }],
                            card: null, closesInMs: 10000 } });
    await tick(200);
    posted.length = 0;
    await page.evaluate(() => document.querySelectorAll('#chooser button')[0].click());
    await sent(1);
    await tick(300);
    const picked = { look: await look(), posted: posted.slice() };
    // Drop with two in the car: the server says choose, and the chooser asks
    // ①, ②, Both; Both sends both.
    dropReply = { ok: true, wasHolding: true, holding: true, held: A, orders: [A, B],
                  choose: { kind: 'drop', closesInMs: 10000,
                            rows: [{ pick: 'c-a@1', n: 1, pay: 9.48, end: A.dropoff },
                                   { pick: 'c-b@2', n: 2, pay: 28.08, end: null }] } };
    await push({ ready: false, state: 'empty', track: null });
    await tick(300);
    posted.length = 0;
    await page.evaluate(() => document.getElementById('drop').click());
    await sent(1);
    for (let i = 0; i < 40; i++) {
      if (await page.evaluate(() => !document.getElementById('chooser').hidden)) break;
      await new Promise((r) => setTimeout(r, 25));
    }
    await tick(300);
    const dropAsk = await look();
    dropReply = { ok: true, wasHolding: true, holding: false, held: null, orders: [] };
    await page.evaluate(() => {
      const b = [].slice.call(document.querySelectorAll('#chooser button'));
      b[b.length - 1].click();
    });
    await sent(2);
    await tick(300);
    const dropBoth = { look: await look(), posted: posted.slice() };
    // ⌖ pressed with two in the car, at ①'s door, ①'s planner read — and the
    // reply says nothing is held: the server's clock ended the orders. Then
    // ✓ Took on the next card, from a server that names one order. Every
    // trace of the two that went must have gone with them: the list, the
    // door, ①'s id and its planner's stops.
    await push({ holding: A, orders: [A, B], unowned: 0 });
    await push({ planner: { stops: [
      { kind: 'pickup', orders: 1, name: 'Larkspur Tacos', expectedBy: 700,
        street: '310 Mill St', city: 'Ruswold', line: '310 Mill St, Ruswold, GA 90675' },
      { kind: 'dropoff', orders: 1, name: 'Pat Q.', expectedBy: 720,
        street: '4821 Kestrel Dr', city: 'Harrowen', line: '4821 Kestrel Dr, Harrowen' }],
      unfiled: null, asked: true, ms: null, at: 3 } });
    // The socket open, so the status row says what the rig says rather than
    // "reconnecting to the server…".
    await page.evaluate(() => { if (window.__es.onopen) window.__es.onopen(); });
    await push({ alive: true, at: Date.now(), atDropoff: true });
    await tick(300);
    const atDoor = await look();
    await page.route('**/api/dropoff', (route) => {
      posted.push({ url: '/api/dropoff', body: null });
      route.fulfill({ status: 200, contentType: 'application/json',
                      body: JSON.stringify({ ok: true, holding: false }) });
    });
    posted.length = 0;
    await page.evaluate(() => document.getElementById('dest').click());
    await sent(1);
    for (let i = 0; i < 40; i++) {
      if (await page.evaluate(() => document.getElementById('drop').hidden)) break;
      await new Promise((r) => setTimeout(r, 25));
    }
    await tick(300);
    const C = { pay: 11.5, minutes: 30, holdId: 'c-d@4', dropoff: '12 Wren Way, Pyrnel',
                card: null, endPinned: false, arrived: false, endWhy: null };
    await push({ offer: { id: 'c-d', pay: 11.5, minutes: 30, perHour: 23 }, at: 4 });
    markReply = { ok: true, holding: true, held: C };
    posted.length = 0;
    await page.evaluate(() => document.getElementById('took').click());
    await sent(1);
    for (let i = 0; i < 40; i++) {
      if (await page.evaluate(() => !document.getElementById('drop').hidden)) break;
      await new Promise((r) => setTimeout(r, 25));
    }
    await push({ ready: false, state: 'empty', track: null });
    await tick(300);
    const nothingHeld = Object.assign(await look(), await page.evaluate(() => ({
      next: document.getElementById('heldNext').hidden ? null
        : [].slice.call(document.getElementById('heldNext').children)
          .map((c) => c.textContent.trim()).join(' ') })));
    // An Uber add-on held with the order it joined (server.js placeTook), and
    // a second one on the same trip: ② says its card's plus, and ② onwards
    // share the second line once there are three. Then the original put down
    // and the server stops sending a list (the trip came apart): a list about
    // another hold is drawn no more. Invented streets.
    const T1 = { n: 1, pay: 25.03, minutes: 31, holdId: 'u-a@7', dropoff: '4821 Kestrel Dr, Harrowen',
                 card: null, endPinned: true, arrived: false, endWhy: null, app: 'uber',
                 addOn: false, of: null };
    const T2 = { n: 2, pay: 9.5, minutes: 8, holdId: 'u-b@8', dropoff: '77 Birch Ln, Ruswold',
                 card: null, endPinned: false, arrived: false, endWhy: null, app: 'uber',
                 addOn: true, of: 'u-a@7' };
    const T3 = Object.assign({}, T2, { n: 3, pay: 6.89, minutes: 9, holdId: 'u-c@9', dropoff: null });
    await push({ holding: T1, orders: [T1, T2], unowned: 0 });
    await push({ ready: false, state: 'empty', track: null });
    await tick(300);
    const addOnTwo = await look();
    await push({ holding: T1, orders: [T1, T2, T3], unowned: 0 });
    await tick(300);
    const addOnThree = await look();
    await push(Object.assign({}, READINGS.deducted, {
      holding: T1, orders: [T1, T2, T3], unowned: 0,
      stack: { pay: 40.0, worst: 18.2, best: 31.0, minMinutes: 55, maxMinutes: 120,
               leftMinutes: 55, state: 'warn', sure: false, uncosted: false, ends: null,
               heldCount: 3, leftEach: [31, 8, 9] } }));
    await tick(300);
    const addOnOffer = await look();
    await push({ holding: Object.assign({}, T2, { n: undefined }) });
    await push({ ready: false, state: 'empty', track: null });
    await tick(300);
    const addOnLeft = await look();
    out.carryTwo = { added: added, undoGone: undoGone, undone: undone, between: between,
                     line2Tap: line2Tap,
                     addOnTwo: addOnTwo, addOnThree: addOnThree, addOnOffer: addOnOffer,
                     addOnLeft: addOnLeft,
                     offerUp: offerUp, offerFirst: offerFirst, chooser: chooser,
                     same: { before: sameBefore, two: sameTwo, one: sameOne, gone: sameGone,
                             noStack: sameNoStack },
                     waits: waits,
                     onTimes: onTimes,
                     closed: closed, picked: picked,
                     dropAsk: dropAsk, dropBoth: dropBoth, atDoor: atDoor,
                     refusedUndo: refusedUndo,
                     nothingHeld: nothingHeld };
    await page.close();
    await ctx.close();
  }

  // --- one order in the car and a card being screened -------------------------
  stage = 'one order in the car and a card being screened';
  //
  // A ⌖ press with an order in the car and another card on the slot that no
  // cue gives either (server.js pressBetween, carrying two off as well as on):
  // the chooser over the verdict pane with the order, the card and Neither;
  // "This card" sends the card; and the card, sent back holding the end the
  // driver gave it, says so in a chip — and did not before. Messages as
  // server.js sends them (chooserForPanel; the card on the dropoff line,
  // dropoffArrived); /api/choose stubbed. Invented streets.
  {
    const ctx = await browser.newContext({
      viewport: { width: 1024, height: 600 }, deviceScaleFactor: 1,
    });
    const page = await ctx.newPage();
    await page.clock.install({ time: Date.now() });
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    const posted = [];
    let chooseStatus = 200, chooseReply = { ok: true, filed: 'card' };
    await page.route('**/api/choose', (route) => {
      posted.push({ url: '/api/choose', body: route.request().postData() });
      route.fulfill({ status: chooseStatus, contentType: 'application/json',
                      body: JSON.stringify(chooseReply) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 })
              .catch(() => {});
    const tick = (ms) => page.clock.runFor(ms);
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    const look = () => page.evaluate(() => {
      const ch = document.getElementById('chooser');
      return {
        chooser: ch.hidden ? null : [].slice.call(ch.children).map((c) => (c.children.length
          ? [].slice.call(c.children).map((x) => x.textContent.replace(/\s+/g, ' ').trim())
            .join(' ')
          : c.textContent.replace(/\s+/g, ' ').trim())),
        chips: [].slice.call(document.querySelectorAll('#warn .chip'))
          .map((c) => [c.textContent, c.title]),
        // The ⌖ button: green ('done') says the order in the car has its end.
        dest: ['done', 'wanted'].filter((k) => document.getElementById('dest')
          .classList.contains(k)),
      };
    });
    const A = { pay: 9.48, minutes: 40, holdId: 'h-1@1', dropoff: '4821 Kestrel Dr, Harrowen',
                dropoffScanned: false, card: null, endPinned: false, arrived: false,
                endWhy: null, app: 'uber' };
    const CARD = { id: 's-1', pay: 12.5, minutes: 25, perHour: 30, state: 'go' };
    await push({ phase: 'scanning', message: '' });
    await push({ alive: true, at: Date.now(), tooBright: false, tooDim: false });
    await push({ holding: A });
    await push({ offer: CARD, at: 1 });
    await push(Object.assign({}, READINGS.deducted, { holding: A }));
    await tick(1100);
    const before = await look();
    await push({ chooser: { id: 'choose-1', kind: 'scan', line: '9 Heron Ct, Pyrnel, GA 90680',
                            rows: [{ pick: 'h-1@1', n: 1, pay: 9.48, end: A.dropoff }],
                            card: { pick: 'card', pay: 12.5 }, closesInMs: 10000 } });
    await tick(300);
    const asked = await look();
    await page.evaluate(() => document.querySelectorAll('#chooser button')[1].click());
    for (let i = 0; i < 40 && !posted.length; i++) {
      await new Promise((r) => setTimeout(r, 25));
    }
    await tick(300);
    const picked = { look: await look(), posted: posted.slice() };
    // The server's answer: the chooser shut, and the address on the stream
    // with the card that now holds it.
    await push({ chooser: null });
    await push({ dropoff: { line: '9 Heron Ct, Pyrnel, GA 90680', asked: true },
                 offer: Object.assign({}, CARD, { dropoff: '9 Heron Ct, Pyrnel, GA 90680',
                                                  dropoffScanned: true,
                                                  dropoffFrom: 'chooser' }) });
    await push(Object.assign({}, READINGS.deducted, { holding: A }));
    await tick(1100);
    const filed = await look();
    // ...and a card whose end its own popup gave it under the press.
    await push({ offer: Object.assign({}, CARD, { dropoffFrom: 'press',
                                                  dropoff: '9 Heron Ct, Pyrnel, GA 90680',
                                                  dropoffScanned: true }) });
    await tick(1100);
    const pressed = await look();
    // A second press's chooser, and the card leaves the phone while it is
    // up: "This card" goes with it — the server stops offering that row the
    // moment its card leaves, and refuses it after — and the order and
    // Neither stay.
    await push({ chooser: { id: 'choose-2', kind: 'scan', line: '9 Heron Ct, Pyrnel, GA 90680',
                            rows: [{ pick: 'h-1@1', n: 1, pay: 9.48, end: A.dropoff }],
                            card: { pick: 'card', pay: 12.5 }, closesInMs: 10000 } });
    await tick(200);
    const askedAgain = await look();
    await push({ offer: Object.assign({}, CARD, { id: 's-2', pay: 17 }), at: 2 });
    await tick(200);
    const cardLeft = await look();
    // ...and a pick the server refuses (past its ten seconds, or a row it no
    // longer has): said where the press was made, and gone after a while.
    chooseStatus = 409;
    chooseReply = { ok: false, error: 'closed' };
    posted.length = 0;
    await page.evaluate(() => document.querySelectorAll('#chooser button')[0].click());
    for (let i = 0; i < 40; i++) {
      if (await page.evaluate(() => /not filed/.test(document.getElementById('chooser').textContent))) break;
      await new Promise((r) => setTimeout(r, 25));
    }
    await tick(100);
    const refused = { look: await look(), posted: posted.length };
    await tick(4200);
    const refusedLater = await look();
    out.oneAndCard = { before: before, asked: asked, picked: picked, filed: filed,
                       pressed: pressed, askedAgain: askedAgain, cardLeft: cardLeft,
                       refused: refused, refusedLater: refusedLater };
    await page.close();
    await ctx.close();
  }

  // --- an unchanged card read again, and a press across a message -----------
  stage = 'an unchanged card read again';
  //
  // The scanner sends the card again and again while it is on the phone, and
  // render() runs on every message and on the one-second tick. It wrote every
  // element of the card each time, and the browser laid the card out again
  // for words that had not changed. Ten readings of one card with an order
  // in the car, its pair line and its notices, and the layouts counted
  // (CDP's LayoutCount, a frame after each). Then the link on this panel a
  // driver presses — ⤳ route on the pair line — pressed down, a message or
  // the tick landing, and let go: a link made new between the two was a
  // press that went nowhere. (The status link in "…" was the other; it is
  // words now, a kiosk having no way back from raw JSON.)
  {
    const ctx = await browser.newContext({ viewport: { width: 1024, height: 600 },
                                           deviceScaleFactor: 1 });
    await ctx.route('https://www.google.com/**', (route) => route.fulfill({
      status: 200, contentType: 'text/html', body: 'route' }));
    const page = await ctx.newPage();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, scanner: { enabled: true, running: true, error: null },
                             last: null, heardAgeMs: 0, offer: null, holding: null }) }));
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ offers: 3, counted: 3, setAside: 0, took: 1, median: 20,
                             beforeClock: 0, unreadable: null, rolled: false, clockSet: true }) }));
    await phoneFrame(page);
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 })
              .catch(() => {});
    await page.evaluate(() => { if (window.__es.onopen) window.__es.onopen(); });
    await framed(page);
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    const held = { pay: 12.5, minutes: 31, dropoff: '210 Birch Ln, Plainview', holdId: 'u-1@1',
                   card: null, endPinned: false, arrived: false, endWhy: null, visited: [] };
    const stack = { worst: 18.2, best: 26.4, minMinutes: 31, maxMinutes: 55, sure: true,
                    uncosted: false, ends: 'same-town', heldCount: 1, state: 'warn',
                    route: 'https://www.google.com/maps/dir/a/b' };
    const reading = Object.assign({}, READINGS.uncertain, { holding: held, stack: stack,
      places: ['Store 3 (103 Elm St)', '220 Birch Ln, Plainview'] });
    await push({ alive: true, at: Date.now(), tooBright: false, tooDim: false });
    await push(reading);
    await page.waitForTimeout(600);
    const frame = () => page.evaluate(() => new Promise((r) => requestAnimationFrame(
      () => requestAnimationFrame(r))));
    const cdp = await ctx.newCDPSession(page);
    await cdp.send('Performance.enable');
    const layouts = async () => (await cdp.send('Performance.getMetrics')).metrics
      .filter((m) => m.name === 'LayoutCount')[0].value;
    await frame();
    const l0 = await layouts();
    for (let i = 0; i < 10; i++) { await push(reading); await frame(); }
    out.unchanged = { readings: 10, layouts: (await layouts()) - l0 };
    // ⤳ route, pressed across a reading of the same card, a reading that
    // moves the line's range, and the tick.
    let popups = 0;
    ctx.on('page', (p) => { popups++; p.close().catch(() => {}); });
    const across = async (sel, between, landed) => {
      const before = await landed();
      const box = await page.locator(sel).boundingBox().catch(() => null);
      if (!box) return 'no ' + sel;
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
      await page.mouse.down();
      await between();
      await page.mouse.up();
      for (let i = 0; i < 20 && (await landed()) === before; i++) await page.waitForTimeout(50);
      return (await landed()) - before;
    };
    const opened = async () => popups;
    out.routePress = {
      reading: await across('#stack .maplink', () => push(reading), opened),
      moved: await across('#stack .maplink', () => push(Object.assign({}, reading, {
        stack: Object.assign({}, stack, { best: 29.1 }) })), opened),
      tick: await across('#stack .maplink', () => page.waitForTimeout(1100), opened),
    };
    await page.close();
    await ctx.close();
  }

  // --- Leaflet that will not load ---------------------------------------------
  stage = 'Leaflet that will not load';
  //
  // Map view with the CDN unreachable. Every message used to ask for Leaflet
  // again and leave another <link> and <script> in <head>: 60 beats, 120
  // requests. A failed load is asked again on ⛶ Map, or after a minute.
  {
    const ctx = await browser.newContext({ viewport: { width: 800, height: 480 } });
    const page = await ctx.newPage();
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    let cdn = 0;
    await page.route('https://unpkg.com/**', (route) => { cdn++; return route.abort('internetdisconnected'); });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 })
              .catch(() => {});
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    const said = () => page.evaluate(() => ((n) => (n.classList.contains('chipped') ? n.title
      : n.textContent))(document.getElementById('viewNote')).trim());
    const noSignal = () => page.waitForFunction(() => /^no signal/.test(((n) => (n.title
      || n.textContent))(document.getElementById('viewNote'))), null, { timeout: 5000 }).catch(() => {});
    await push(Object.assign({}, READINGS.deducted, { places: ['Chipotle (Tallett Pkwy)', 'Belvan Rd, Harrowen'] }));
    await push({ offer: { id: 'l-1', pay: 8.0, minutes: 22, pickup: 'Chipotle (Tallett Pkwy)',
                          dropoff: 'Belvan Rd, Harrowen' } });
    await page.click('#viewMode');
    await page.waitForTimeout(150);
    await page.click('#viewMode');
    await noSignal();
    const asked = cdn;
    const head = await page.evaluate(() => document.head.children.length);
    for (let i = 0; i < 30; i++) {
      await push({ alive: true, at: Date.now() });
      await page.waitForTimeout(30);
    }
    await page.waitForTimeout(300);
    out.noLeaflet = { first: asked, beats: cdn - asked, head: head,
                      headAfter: await page.evaluate(() => document.head.children.length),
                      said: await said() };
    // ⛶ Map round again asks again.
    const beforePress = cdn;
    for (let i = 0; i < 3; i++) { await page.click('#viewMode'); await page.waitForTimeout(150); }
    await noSignal();
    await page.waitForTimeout(300);
    out.noLeaflet.pressed = cdn - beforePress;
    out.noLeaflet.headPressed = await page.evaluate(() => document.head.children.length);
    await page.close();
    await ctx.close();
  }

  // ...and a CDN that never ANSWERS: car wifi that opens and says nothing.
  // MV.needLeaflet's promise used to stay pending for good, so mapBusy never
  // cleared and "loading the map…" was the pane's last word; a press found
  // showMap busy and asked nobody. The page's clock runs LEAFLET_WAIT_MS.
  stage = 'Leaflet that never answers';
  {
    const ctx = await browser.newContext({ viewport: { width: 800, height: 480 } });
    const page = await ctx.newPage();
    await page.clock.install({ time: Date.now() });
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    let cdn = 0;
    await page.route('https://unpkg.com/**', () => { cdn++; /* never answered */ });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 })
              .catch(() => {});
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    const said = () => page.evaluate(() => ((n) => (n.classList.contains('chipped') ? n.title
      : n.textContent))(document.getElementById('viewNote')).trim());
    await push(Object.assign({}, READINGS.deducted, { places: ['Chipotle (Tallett Pkwy)', 'Belvan Rd, Harrowen'] }));
    await push({ offer: { id: 'h-1', pay: 8.0, minutes: 22, pickup: 'Chipotle (Tallett Pkwy)',
                          dropoff: 'Belvan Rd, Harrowen' } });
    await page.click('#viewMode');
    await page.clock.runFor(150);
    await page.click('#viewMode');
    await page.clock.runFor(500);
    const waiting = await said();
    // The reading again half way, as the rig sends one, so the card is still
    // fresh (READ_STALE_MS is 16 s) when the wait is up.
    const reading = Object.assign({}, READINGS.deducted, { places: ['Chipotle (Tallett Pkwy)', 'Belvan Rd, Harrowen'] });
    await page.clock.runFor(8000);
    await push(reading);
    await page.clock.runFor(8000);
    await page.waitForFunction(() => /^no signal/.test(((n) => (n.title
      || n.textContent))(document.getElementById('viewNote'))), null, { timeout: 5000 }).catch(() => {});
    out.hungLeaflet = { waiting: waiting, said: await said(), first: cdn };
    // ⛶ Map round again tries again: loading, and once its own wait is up,
    // no signal again with <head> as it was. Not counted at the network: the
    // first request is still hanging there, and the browser hands a second
    // tag for the same URL that same request rather than asking again.
    const head = () => page.evaluate(() => document.head.querySelectorAll('script[src*="unpkg"]').length);
    await push(reading);
    for (let i = 0; i < 3; i++) { await page.click('#viewMode'); await page.clock.runFor(150); }
    await page.clock.runFor(300);
    out.hungLeaflet.again = { said: await said(), tags: await head() };
    await page.clock.runFor(8000);
    await push(reading);
    await page.clock.runFor(8000);
    await page.waitForFunction(() => /^no signal/.test(((n) => (n.title
      || n.textContent))(document.getElementById('viewNote'))), null, { timeout: 5000 }).catch(() => {});
    out.hungLeaflet.againSaid = await said();
    out.hungLeaflet.againTags = await head();
    await page.close();
    await ctx.close();
  }

  // --- the view between offers ------------------------------------------------
  stage = 'the map mode: the view between offers';
  //
  // Following the car with an order in it, between offers. A pickup the car
  // has called at moves the run and so the map's key, and every redraw used
  // to fit the view to the last card's pins again, against the follow. Only a
  // new card, or ⛶ Map, fits it now. And once that card's reading is stale
  // (READ_STALE_MS, the verdict's rule) its pins and figure go, and the map
  // is the order in the car. Leaflet is stubbed; the places are answered at
  // the network. Invented places.
  {
    const PLACES = { 'Chipotle (Tallett Pkwy)': [34.020, -44.580],
                     'Belvan Rd, Harrowen': [33.980, -44.500],
                     'Gorrel Springs Rd': [33.900, -44.600],
                     '310 Mill St, Ruswold, GA 90675': [34.010, -44.610],
                     'Zaxbys (Vosk Pkwy)': [34.040, -44.560] };
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    await page.route('**/api/journal*', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: '{"offers":[]}' }));
    await page.route('**/nominatim.openstreetmap.org/**', (route) => {
      const q = decodeURIComponent(new URL(route.request().url()).searchParams.get('q') || '');
      const hit = PLACES[q];
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                      display_name: q }] : []) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    const card = await page.evaluate(() => window.__CARD);
    const heldCard = await page.evaluate(() => window.__HELD);
    const A = { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd', holdId: 'v-a@1',
                card: heldCard, endPinned: false, arrived: false, endWhy: null, visited: [] };
    const GOOD = { lat: 33.9526, lon: -44.5499, gpsAge: 0.6, gpsErr: 27.8, gpsMode: 3,
                   gpsOk: true, gpsWhy: null, freshFor: 19.4 };
    const beat = (visited) => ({ alive: true, at: Date.now(),
      gps: { state: 'ok', ageSeconds: 0.6, fix: GOOD },
      heldEnd: { endPinned: false, arrived: false, endWhy: null, visited: visited } });
    const offer = (id, pickup) => ({ ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0,
      pay: 14.25, minutes: 20.0, miles: 4.0, cost: 1.4, target: 25, band: 15, holding: A,
      offer: Object.assign({ id: id, pay: 14.25, minutes: 20.0, billedMinutes: 20.0, miles: 4.0,
                             cost: 1.4, pickup: pickup, dropoff: 'Belvan Rd, Harrowen' }, card) });
    const settled = () => page.waitForFunction(() => {
      const n = document.getElementById('viewNote');
      const t = n.title || n.textContent;
      return t && !/placing|loading|measuring/.test(t);
    }, null, { timeout: 15000 }).catch(() => {});
    const look = () => page.evaluate(() => ({
      fit: window.__fit, view: window.__view || null, pans: (window.__pans || []).length,
      letters: (window.__letters || []).map((l) => String(((l.opts || {}).icon || {}).html || ''))
        .filter(Boolean).sort(),
      // Where the pins are, to tell the card's from the order's.
      pins: (window.__marks || []).map((m) => (m.ll || []).map((x) => Math.round(x * 1000) / 1000)),
      said: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(
        document.getElementById('viewNote')).trim() }));
    await push(beat([]));
    await push({ holding: A });
    await push({ planner: { stops: [
      { kind: 'pickup', orders: 1, name: 'Larkspur Tacos', expectedBy: 700, street: '310 Mill St',
        city: 'Ruswold', line: '310 Mill St, Ruswold, GA 90675' },
      { kind: 'dropoff', orders: 1, name: 'Pat Q.', expectedBy: 720, street: 'Gorrel Springs Rd',
        city: 'Harrowen', line: 'Gorrel Springs Rd' }], unfiled: null, asked: true, ms: null, at: 1 } });
    await push(offer('v-1', 'Chipotle (Tallett Pkwy)'));
    await page.click('#viewMode');
    await page.waitForTimeout(150);
    await page.click('#viewMode');
    await page.waitForTimeout(1500);
    await settled();
    await page.waitForTimeout(300);
    const first = await look();
    // The restaurant behind the car, on a beat; the view and what moved it
    // forgotten first.
    await page.evaluate(() => { window.__fit = null; window.__view = null; window.__pans = []; });
    await push(beat(['310 Mill St, Ruswold, GA 90675']));
    await page.waitForTimeout(800);
    await settled();
    const visited = await look();
    // A new card: fitted to its pins.
    await page.evaluate(() => { window.__fit = null; window.__view = null; });
    await push(offer('v-2', 'Zaxbys (Vosk Pkwy)'));
    await page.waitForTimeout(1500);
    await settled();
    await page.waitForTimeout(300);
    const newCard = await look();
    // The card leaves the phone, and its reading goes stale: the page's clock
    // moved past READ_STALE_MS, and the one-second tick redraws the map.
    await push({ ready: false, state: 'empty', track: null, holding: A });
    await page.waitForTimeout(300);
    const left = await look();
    await page.clock.install();
    await page.clock.fastForward(17000);
    await page.waitForTimeout(1500);
    await settled();
    const stale = await look();
    out.between = { first: first, visited: visited, newCard: newCard, left: left, stale: stale };
    await page.close();
  }

  /* --- the held order's run along the roads, between offers ----------------
   *
   * The owner's 19 Oct fault: between offers, with the NucBox's router set,
   * Map view drew the held order as a straight line from its pickup pin to
   * its dropoff pin — the run with no car in it, because the car came off a
   * card and there was none. Now the live fix starts it (MV.routeFrom), and
   * it is car -> pickup -> end along the roads; one road question per leg
   * and per 300 m. Then a card: its own trip in its own colour. The router
   * is faked at the page's relay, its road turning east-west then
   * north-south leg by leg. Invented places. */
  for (const which of ['road', 'noRoad']) {
    stage = 'the map mode: the held run along the roads (' + which + ')';
    const PLACES = { '310 Mill St, Ruswold, GA 90675': [34.010, -44.610],
                     'Gorrel Springs Rd': [33.900, -44.600],
                     'Chipotle (Tallett Pkwy)': [34.020, -44.580],
                     'Belvan Rd, Harrowen': [33.980, -44.500] };
    const page = await browser.newContext({ viewport: { width: 1024, height: 600 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    await page.route('**/api/journal*', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: '{"offers":[]}' }));
    await page.route('**/nominatim.openstreetmap.org/**', (route) => {
      const q = decodeURIComponent(new URL(route.request().url()).searchParams.get('q') || '');
      const hit = PLACES[q];
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                      display_name: q }] : []) });
    });
    const routes = [];
    await page.route('**/api/nbx**', (route) => {
      const u = new URL(route.request().url());
      if (u.pathname === '/api/nbx') {
        return route.fulfill({ status: 200, contentType: 'application/json',
          body: JSON.stringify({ ok: true, search: false, route: which === 'road', streets: false }) });
      }
      routes.push(u.pathname + u.search);
      if (which !== 'road') {
        return route.fulfill({ status: 503, contentType: 'application/json',
          body: JSON.stringify({ unreachable: true, error: 'down' }) });
      }
      const pts = (u.searchParams.get('points') || '').split(';').map((x) => {
        const [lon, lat] = x.split(',').map(Number); return [lat, lon]; });
      const line = [pts[0]];
      for (let i = 1; i < pts.length; i++) line.push([pts[i - 1][0], pts[i][1]], pts[i]);
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify({ ok: true, metres: 5000, snaps: pts.map(() => 3), line: line }) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    const card = await page.evaluate(() => window.__CARD);
    const heldCard = await page.evaluate(() => window.__HELD);
    const A = { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd', holdId: 'rr-a@1',
                card: heldCard, endPinned: false, arrived: false, endWhy: null, visited: [] };
    const fix = (lat) => ({ lat: lat, lon: -44.5499, gpsAge: 0.6, gpsErr: 27.8, gpsMode: 3,
                            gpsOk: true, gpsWhy: null, freshFor: 19.4 });
    const beat = (lat, visited) => ({ alive: true, at: Date.now(),
      gps: { state: 'ok', ageSeconds: 0.6, fix: fix(lat) },
      heldEnd: { endPinned: false, arrived: false, endWhy: null, visited: visited } });
    const runs = () => page.evaluate(() => (window.__lines || []).filter(
      (l) => !/mv-casing/.test(String((l.opts || {}).className || ''))).map((l) => ({
        cls: String((l.opts || {}).className || ''), pts: l.pts, color: (l.opts || {}).color })));
    const wait = () => page.waitForTimeout(1000);
    // Until the held run (and, `job`, the card's trip) is drawn as `test`
    // wants it: the pins land one a second, so a fixed wait is a race.
    const until = (lat, n, job) => page.waitForFunction((x) => {
      const ls = (window.__lines || []).filter((l) => !/mv-casing/.test(String((l.opts || {}).className || '')));
      const h = ls.filter((l) => /mv-held-run/.test(String((l.opts || {}).className || '')));
      return h.length && h[0].pts.length === x.n && h[0].pts[0][0] === x.lat
        && (!x.job || ls.some((l) => /mv-job/.test(String((l.opts || {}).className || ''))
                                    && (x.job !== 'road' || /mv-road/.test(String(l.opts.className)))));
    }, { lat: lat, n: n, job: job }, { timeout: 8000 }).catch(() => {});
    const R = which === 'road';
    await push(beat(33.9526, []));
    await push({ holding: A });
    await push({ planner: { stops: [
      { kind: 'pickup', orders: 1, name: 'Larkspur Tacos', expectedBy: 700, street: '310 Mill St',
        city: 'Ruswold', line: '310 Mill St, Ruswold, GA 90675' },
      { kind: 'dropoff', orders: 1, name: 'Pat Q.', expectedBy: 720, street: 'Gorrel Springs Rd',
        city: 'Harrowen', line: 'Gorrel Springs Rd' }], unfiled: null, asked: true, ms: null, at: 1 } });
    await page.click('#viewMode');
    await page.waitForTimeout(150);
    await page.click('#viewMode');
    await until(33.9526, R ? 5 : 3);
    const r = { idle: await runs(), idleRoutes: routes.length,
                said: await page.evaluate(() => ((n) => (n.classList.contains('chipped')
                  ? n.title : n.textContent))(document.getElementById('viewNote')).trim()),
                mode: await page.evaluate(() => document.getElementById('viewMode').textContent) };
    // With the router down, the straight run is the whole question.
    if (!R) {
      // ...and a fix gone grey (stale) starts no run: pickup -> end, no car.
      await push({ alive: true, at: Date.now(),
        gps: { state: 'stale', ageSeconds: 60,
               fix: Object.assign(fix(33.9600), { gpsOk: false, gpsWhy: 'stale', gpsAge: 60 }) },
        heldEnd: { endPinned: false, arrived: false, endWhy: null, visited: [] } });
      await until(34.010, 2);
      r.grey = await runs();
      // ...and two orders in the car, a good fix again: the cheaper
      // ordering's straight run starts at the live fix too.
      const B = { n: 2, pay: 7.0, minutes: 20.0, dropoff: 'Belvan Rd, Harrowen',
                  holdId: 'rr-b@2', card: heldCard, endPinned: false, arrived: false,
                  endWhy: null, visited: [] };
      await push(beat(33.9526, []));
      await push({ holding: Object.assign({ n: 1 }, A), orders: [Object.assign({ n: 1 }, A), B] });
      await until(33.9526, 4);
      await wait();
      r.two = await runs();
      out['roadRun_' + which] = r; await page.close(); continue;
    }
    // A beat 100 m on: the same run, nothing asked.
    await push(beat(33.9535, []));
    await wait();
    r.nearRoutes = routes.length;
    // ...330 m on: asked again, from there.
    await push(beat(33.9556, []));
    await until(33.9556, R ? 5 : 3);
    r.far = await runs();
    r.farRoutes = routes.length;
    // ...the restaurant behind the car, 100 m on: a new leg, so car -> end
    // from where the car is now, not the start kept for the last leg.
    await push(beat(33.9565, ['310 Mill St, Ruswold, GA 90675']));
    await until(33.9565, R ? 3 : 2);
    r.visited = await runs();
    // ...and a card screened: its own trip, in its own colour, beside the run.
    await push({ ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0,
      pay: 14.25, minutes: 20.0, miles: 9.4, cost: 1.4, target: 25, band: 15, holding: A,
      offer: Object.assign({ id: 'rr-1', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
                             miles: 9.4, cost: 1.4, pickup: 'Chipotle (Tallett Pkwy)',
                             dropoff: 'Belvan Rd, Harrowen' }, card, { miles: 9.4 }) });
    await until(33.9526, R ? 3 : 2, R ? 'road' : 'any');
    r.offer = await runs();
    r.offerKey = await page.evaluate(() => {
      const k = document.getElementById('mapKey');
      return k.hidden ? null : k.innerText.replace(/\s+/g, ' ').trim();
    });
    out['roadRun_' + which] = r;
    await page.close();
  }

  /* --- a batched trip's other doors on the run (the owner's snap, 24 Oct) ----
   *
   * One Uber trip, one pickup and three dropoffs on its planner, the end the
   * last: the run went car -> D past the doors before it. Now car -> pickup
   * -> each dropoff before the end, in the planner's order -> the end, each
   * searched on the NucBox (faked at the page's relay) in the held card's
   * disc; one the NucBox does not hold is skipped and said. Drawing only:
   * nothing about those doors leaves the page. Invented places. */
  {
    stage = 'the map mode: a batched trip run through its dropoffs';
    const DOORS = { '250 Example Road': [34.020, -44.620, '250, Example Road, Tellmoor'],
                    '4821 Kestrel Dr': [34.030, -44.580, '4821, Kestrel Drive, Tellmoor'],
                    '1985 Vosk Parkway': [34.000, -44.560, '1985, Vosk Parkway, Tellmoor'] };
    const page = await browser.newContext({ viewport: { width: 1024, height: 600 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    await page.route('**/api/journal*', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: '{"offers":[]}' }));
    const asked = [];
    await page.route('**/api/nbx**', (route) => {
      const u = new URL(route.request().url());
      if (u.pathname === '/api/nbx') {
        return route.fulfill({ status: 200, contentType: 'application/json',
          body: JSON.stringify({ ok: true, search: true, route: true, streets: false }) });
      }
      if (u.pathname === '/api/nbx/search') {
        const st = u.searchParams.get('street') || u.searchParams.get('q') || '';
        asked.push(st);
        const d = DOORS[st];
        return route.fulfill({ status: 200, contentType: 'application/json',
          body: JSON.stringify({ ok: true, hits: d ? [{ lat: d[0], lon: d[1], name: d[2] }] : [] }) });
      }
      const pts = (u.searchParams.get('points') || '').split(';').map((x) => {
        const [lon, lat] = x.split(',').map(Number); return [lat, lon]; });
      const line = [pts[0]];
      for (let i = 1; i < pts.length; i++) line.push([pts[i - 1][0], pts[i][1]], pts[i]);
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify({ ok: true, metres: 5000, snaps: pts.map(() => 3), line: line }) });
    });
    const sent = [];
    page.on('request', (q) => { if (q.method() !== 'GET') sent.push(q.url() + ' ' + (q.postData() || '')); });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    const heldCard = await page.evaluate(() => window.__HELD);
    const A = { pay: 23.0, minutes: 40.0, dropoff: '1985 Vosk Parkway, Tellmoor',
                holdId: 'br-a@1', card: heldCard, endPinned: false, arrived: false,
                endWhy: null, visited: [] };
    await push({ alive: true, at: Date.now(),
      gps: { state: 'ok', ageSeconds: 0.6, fix: { lat: 33.9526, lon: -44.5499, gpsAge: 0.6,
             gpsErr: 27.8, gpsMode: 3, gpsOk: true, gpsWhy: null, freshFor: 19.4 } },
      heldEnd: { endPinned: false, arrived: false, endWhy: null, visited: [] } });
    await push({ holding: A });
    await push({ planner: { stops: [
      { kind: 'pickup', orders: 2, name: 'Example Grill', expectedBy: null,
        street: '250 Example Road', city: 'Tellmoor', line: '250 Example Road, Tellmoor' },
      { kind: 'dropoff', orders: 1, name: 'Kim T.', expectedBy: 200, street: '77 Birch Ln',
        city: 'Tellmoor', line: '77 Birch Ln, Tellmoor' },
      { kind: 'dropoff', orders: 1, name: 'Pat Q.', expectedBy: 203, street: '4821 Kestrel Dr',
        city: 'Tellmoor', line: '4821 Kestrel Dr, Tellmoor' },
      { kind: 'dropoff', orders: 1, name: 'Lee R.', expectedBy: 216, street: '1985 Vosk Parkway',
        city: 'Tellmoor', line: '1985 Vosk Parkway, Tellmoor' }],
      unfiled: 'dropoffs', asked: false, ms: null, at: 1 } });
    await page.click('#viewMode');
    await page.waitForTimeout(150);
    await page.click('#viewMode');
    await page.waitForFunction(() => (window.__lines || []).some(
      (l) => /mv-held-run/.test(String((l.opts || {}).className || '')) && l.pts.length === 7),
      null, { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(500);
    out.batchRun = await page.evaluate(() => ({
      runs: (window.__lines || []).filter(
        (l) => /mv-held-run/.test(String((l.opts || {}).className || ''))).map((l) => ({
          cls: String(l.opts.className), pts: l.pts })),
      letters: (window.__letters || []).map((m) =>
        String((m.opts && m.opts.icon && m.opts.icon.html) || '')).sort(),
      said: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(
        document.getElementById('viewNote')).trim() }));
    out.batchRun.asked = asked.slice();
    // ...and the car at D2's door, the pickup made, then 0.41 mi on (the
    // owner's ask of 24 Oct: a delivered door stayed on the run until a read
    // showed the planner's top). Page memory only, drawing only: D2 is off
    // the run, marked "D2 ✓", and nothing of it is posted.
    const at = (lat, lon) => ({ alive: true, at: Date.now(),
      gps: { state: 'ok', ageSeconds: 0.6, fix: { lat: lat, lon: lon, gpsAge: 0.6,
             gpsErr: 27.8, gpsMode: 3, gpsOk: true, gpsWhy: null, freshFor: 19.4 } },
      heldEnd: { endPinned: false, arrived: false, endWhy: null,
                 visited: ['250 Example Road, Tellmoor'] } });
    await push(at(34.0302, -44.5800));
    await page.waitForTimeout(1200);
    await push(at(34.0360, -44.5800));
    await page.waitForFunction(() => (window.__letters || []).some(
      (m) => /D2 ✓/.test(String((m.opts && m.opts.icon && m.opts.icon.html) || ''))),
      null, { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(800);
    out.batchRun.passed = await page.evaluate(() => ({
      runs: (window.__lines || []).filter(
        (l) => /mv-held-run/.test(String((l.opts || {}).className || ''))).map((l) => ({
          cls: String(l.opts.className), pts: l.pts })),
      letters: (window.__letters || []).map((m) =>
        String((m.opts && m.opts.icon && m.opts.icon.html) || '')).sort() }));
    out.batchRun.sent = sent.slice();
    await page.close();
  }

  /* --- the route view: /live.html?route on the driver's phone -------------
   *
   * The owner, 21 Oct: the rig's map route on his phone while he waits at a
   * restaurant. The same page in Map view from the first frame, at a phone's
   * two sizes: the held run along the road, the offer's trip in teal with the
   * verdict above it, no picture, no control but ▤ Offers, no write leaving
   * the page (the held pickup's pin, which the panel posts, is not). Invented
   * places, the router faked at the relay as in [road run]. */
  for (const [vw, vh] of [[390, 844], [360, 640]]) {
    stage = 'the route view at ' + vw + 'x' + vh;
    const PLACES = { '310 Mill St, Ruswold, GA 90675': [34.010, -44.610],
                     'Gorrel Springs Rd': [33.900, -44.600],
                     'Chipotle (Tallett Pkwy)': [34.020, -44.580],
                     'Belvan Rd, Harrowen': [33.980, -44.500] };
    const page = await browser.newContext({ viewport: { width: vw, height: vh } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    await page.route('**/api/journal*', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: '{"offers":[]}' }));
    await page.route('**/nominatim.openstreetmap.org/**', (route) => {
      const q = decodeURIComponent(new URL(route.request().url()).searchParams.get('q') || '');
      const hit = PLACES[q];
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                      display_name: q }] : []) });
    });
    await page.route('**/api/nbx**', (route) => {
      const u = new URL(route.request().url());
      if (u.pathname === '/api/nbx') {
        return route.fulfill({ status: 200, contentType: 'application/json',
          body: JSON.stringify({ ok: true, search: false, route: true, streets: false }) });
      }
      const pts = (u.searchParams.get('points') || '').split(';').map((x) => {
        const [lon, lat] = x.split(',').map(Number); return [lat, lon]; });
      const line = [pts[0]];
      for (let i = 1; i < pts.length; i++) line.push([pts[i - 1][0], pts[i][1]], pts[i]);
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify({ ok: true, metres: 5000, snaps: pts.map(() => 3), line: line }) });
    });
    const posts = [];
    page.on('request', (q) => { if (q.method() !== 'GET') posts.push(q.url()); });
    let liteAsks = 0;
    await page.route('**/api/lite', (route) => { liteAsks++; return route.continue(); });
    await page.goto(base + '/live.html?route', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    const card = await page.evaluate(() => window.__CARD);
    const heldCard = await page.evaluate(() => window.__HELD);
    const A = { pay: 9.0, minutes: 18.0, dropoff: 'Gorrel Springs Rd', holdId: 'rv-a@1',
                card: heldCard, endPinned: false, arrived: false, endWhy: null, visited: [] };
    await push({ alive: true, at: Date.now(),
      gps: { state: 'ok', ageSeconds: 0.6, fix: { lat: 33.9526, lon: -44.5499, gpsAge: 0.6,
             gpsErr: 27.8, gpsMode: 3, gpsOk: true, gpsWhy: null, freshFor: 19.4 } },
      heldEnd: { endPinned: false, arrived: false, endWhy: null, visited: [] } });
    await push({ holding: A });
    await push({ planner: { stops: [
      { kind: 'pickup', orders: 1, name: 'Larkspur Tacos', expectedBy: 700, street: '310 Mill St',
        city: 'Ruswold', line: '310 Mill St, Ruswold, GA 90675' },
      { kind: 'dropoff', orders: 1, name: 'Pat Q.', expectedBy: 720, street: 'Gorrel Springs Rd',
        city: 'Harrowen', line: 'Gorrel Springs Rd' }], unfiled: null, asked: true, ms: null, at: 1 } });
    const lines = () => page.evaluate(() => (window.__lines || []).filter(
      (l) => !/mv-casing/.test(String((l.opts || {}).className || ''))).map((l) => ({
        cls: String((l.opts || {}).className || ''), n: l.pts.length, color: (l.opts || {}).color })));
    await page.waitForFunction(() => (window.__lines || []).some(
      (l) => /mv-held-run/.test(String((l.opts || {}).className || '')) && l.pts.length === 5),
      null, { timeout: 8000 }).catch(() => {});
    const look = () => page.evaluate(() => {
      const box = (id) => { const n = document.getElementById(id);
        if (!n) return null; const r = n.getBoundingClientRect();
        return getComputedStyle(n).display === 'none' || n.hidden ? null
          : [Math.round(r.top), Math.round(r.bottom), Math.round(r.width)]; };
      const bar = Array.from(document.querySelectorAll('.bottombar > *')).filter(
        (n) => getComputedStyle(n).display !== 'none' && !n.hidden).map((n) => n.textContent.trim());
      return { routeview: document.body.classList.contains('routeview'), map: box('liveMap'),
               view: box('view'), snap: box('snap'), bar: bar,
               wide: document.documentElement.scrollWidth > innerWidth,
               tall: document.documentElement.scrollHeight > innerHeight,
               verdict: document.getElementById('verdict').innerText.replace(/\s+/g, ' ') };
    });
    const r = { idle: await lines(), idleLook: await look() };
    await push({ ready: true, state: 'go', perHour: 30.0, grossPerHour: 36.0,
      pay: 14.25, minutes: 20.0, miles: 9.4, cost: 1.4, target: 25, band: 15, holding: A,
      offer: Object.assign({ id: 'rv-1', pay: 14.25, minutes: 20.0, billedMinutes: 20.0,
                             miles: 9.4, cost: 1.4, pickup: 'Chipotle (Tallett Pkwy)',
                             dropoff: 'Belvan Rd, Harrowen' }, card, { miles: 9.4 }) });
    await page.waitForFunction(() => (window.__lines || []).some(
      (l) => /mv-job/.test(String((l.opts || {}).className || ''))
             && /mv-road/.test(String((l.opts || {}).className || ''))),
      null, { timeout: 8000 }).catch(() => {});
    r.offer = await lines();
    r.offerLook = await look();
    r.posts = posts.slice();
    r.liteAsks = liteAsks;
    out['routeView_' + vw] = r;
    await page.close();
  }
  // ...and on a lite rig, which shuts shift.html, no ◷ Shift: /api/lite
  // answered as lite/lite.js answers it there. One ask, and the bar is
  // ▤ Offers alone (the navigation round, Dec 2026).
  {
    stage = 'the route view on a lite rig';
    const page = await browser.newContext({ viewport: { width: 390, height: 844 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    let asks = 0;
    await page.route('**/api/lite', (route) => { asks++; return route.fulfill({ status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ lite: true, page: '/lite/lite.html', shut: ['map.html', 'shift.html'] }) }); });
    await page.goto(base + '/live.html?route', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(800);
    out.routeViewLite = { asks: asks, bar: await page.evaluate(() => Array.from(
      document.querySelectorAll('.bottombar > *')).filter(
        (n) => getComputedStyle(n).display !== 'none' && !n.hidden).map((n) => n.textContent.trim())) };
    await page.close();
  }

  /* --- ↶ Undo after a Drop (the owner, 22 Oct: "fewer hands, less friction")
   *
   * For the reply's forMs after a Drop puts an order down, Drop itself reads
   * "↶ Undo" — the same button, the bar the same count — and a press asks
   * /api/drop-undo and believes it: back, the order is held and the button
   * is Drop again; refused, the drop stands. Both answers faked at the page,
   * so the stage costs a second or two. */
  {
    stage = 'the Drop undo';
    const page = await browser.newContext({ viewport: { width: 1024, height: 600 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    const posted = [];
    let forMs = 10000;
    let undoAnswer = { status: 200, body: { ok: true, restored: ['u-a@1'], holding: true,
      held: { pay: 12.5, minutes: 30, dropoff: 'Oak Ln, Harrowen', holdId: 'u-a@1' } } };
    await page.route('**/api/delivered', (route) => {
      posted.push(['/api/delivered', route.request().postData() || null]);
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify({ ok: true, wasHolding: true,
                               undo: { id: 'drop-1-1', forMs: forMs } }) });
    });
    await page.route('**/api/drop-undo', (route) => {
      posted.push(['/api/drop-undo', route.request().postData() || null]);
      return route.fulfill({ status: undoAnswer.status, contentType: 'application/json',
                             body: JSON.stringify(undoAnswer.body) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    const push = (m) => page.evaluate((x) => window.__es.push(x), m);
    const HELD = Object.assign({}, READINGS.deducted, {
      holding: { pay: 12.5, minutes: 30, dropoff: 'Oak Ln, Harrowen', holdId: 'u-a@1' },
      stack: null });
    const face = () => page.evaluate(() => {
      const d = document.getElementById('drop');
      const shown = (n) => !n.hidden && getComputedStyle(n).display !== 'none';
      return { text: d.textContent.trim(), shown: shown(d),
               bar: [].slice.call(document.querySelector('.bottombar').children).filter(shown).length,
               fits: document.documentElement.scrollWidth <= innerWidth };
    });
    const press = async (ms) => {
      await page.evaluate(() => document.getElementById('drop').click());
      await page.waitForTimeout(ms || 300);
    };
    const u = {};
    await push({ alive: true, at: Date.now(), tooBright: false, tooDim: false });
    await push(HELD);
    await page.waitForTimeout(250);
    u.held = await face();
    await press();
    u.offered = await face();
    await press();
    u.undone = await face();
    // Refused (too late, or the car changed): the drop stands.
    undoAnswer = { status: 409, body: { ok: false, error: 'too late' } };
    await press();
    await press();
    u.refused = await face();
    // ...and its seconds run out on their own.
    forMs = 600;
    await push(HELD);
    await page.waitForTimeout(200);
    await press(150);
    u.short = await face();
    await page.waitForTimeout(800);
    u.after = await face();
    u.posted = posted.slice();
    out.dropUndo = u;
    await page.close();
  }

  /* --- the shift on the phone: shift.html, read-only, upright ---------------
   *
   * Its answer faked at the page (the endpoint is test_server's): an invented
   * evening with the longest words the report writes — a gap, stops at both
   * edges of the log, an expired order's note, every Pinning phrase — at a
   * phone's two sizes. No sideways scroll, nothing under 12px, the way back
   * at 44px, every section drawn, and nothing but GETs. ...and at the 7"
   * panel and the 3.5" hat too, since it is opened from the offers page on
   * the car glass and has a way back to the panel of its own (◂ Live, the
   * navigation round, Dec 2026): the same floors there. */
  for (const [vw, vh] of [[390, 844], [360, 640], [800, 480], [480, 320]]) {
    stage = 'the shift page at ' + vw + 'x' + vh;
    const page = await browser.newContext({ viewport: { width: vw, height: vh } })
                              .then((c) => c.newPage());
    const T = Date.UTC(2026, 9, 22, 21, 0, 0);
    const o = (n, extra) => Object.assign({ n: n, app: 'uber', pay: 12.5, cardMinutes: 30,
      cardMiles: 6.2, took: T + n * 3600000, end: T + n * 3600000 + 1800000, how: 'Drop',
      actualMinutes: 30.0, gpsMiles: 5.9, restaurantMinutes: 6.5, doorMinutes: 2.0,
      alongside: 'no', perHour: 25.0, reliable: true, notes: [],
      pin: 'end pinned by server (asked: door); pickups 1 pinned' }, extra || {});
    const REPORT = { day: '2026-10-22', start: T - 9 * 3600000, end: T + 15 * 3600000,
      gps: { missing: false, files: 3, positions: 23163, passed: 22350, refused: { err: 813 },
             unstamped: 0, beforeClock: 0, otherDays: 2 },
      unreadable: 1,
      totals: { on: T - 600000, off: T + 5 * 3600000, left: { at: T, since: null },
        back: { at: T + 4.5 * 3600000, since: T + 4.4 * 3600000 }, stillAway: false,
        miles: 112.4, moving: 11040, stopped: 6120, noSpeed: 60, gapSeconds: 780,
        gaps: [{ from: T + 3600000, to: T + 3600000 + 780000, seconds: 780, apartMiles: 3.4 }],
        stops: [{ from: T - 600000, seconds: 600, atStart: true, fromStartMiles: 0, fromOn: true,
                  afterGap: false, beforeGap: false, toOff: false },
                { from: T + 7200000, seconds: 960, atStart: false, fromStartMiles: 11.7,
                  fromOn: false, afterGap: true, beforeGap: true, toOff: false }],
        startM: 150, longStopS: 240, gapS: 60, stoppedMs: 1 },
      orders: [o(1), o(2, { app: 'doordash', how: 'GPS drop', alongside: 'yes' }),
        o(3, { how: 'expired', end: null, actualMinutes: null, gpsMiles: null, perHour: null,
               reliable: false, notes: ['unreliable: expired on its own clock at 23:55; the '
                 + 'card\'s minutes x 1.5 + 10, not a measurement, so not timed'],
               pin: 'end not pinned: not inside the card\'s reach (asked: street); pickups 0 '
                 + 'pinned: no house number' }),
        o(4, { how: 'replaced', reliable: false, perHour: null, alongside: '?',
               notes: ['unreliable: put down by the next Took, so its end is that Took, not a '
                 + 'delivery', '2 GPS gaps over 60 s bridged in a straight line (13.0 min)'],
               pin: 'no record (no drop row, or one from before the server wrote it)' })],
      pinning: { recorded: 3, pinned: 2, unrecorded: 1, rate: 67 },
      // The night in figures (shift_report.py shift_figures), every count
      // set so each line runs to its longest, and a net below nothing.
      night: { card: 1234.56, cardN: 14, unreliable: 3, untrusted: 2, canceled: 1, noPay: 1,
        paid: 1180.25, paidN: 12, guessed: 1, tipsPending: 2, onSeconds: 35940, gapSeconds: 780,
        grossPerHour: 123.66, outside: 2, miles: 212.4, freeMiles: 98.1, freeShare: 0.462,
        unbounded: 1, costPerMile: 0.67, netPerHour: -13.2, netWhy: null,
        split: { free: 14400, stores: 5400, withOrder: 16140 } },
      summary: { reliable: 2, of: 4, byApp: [{ group: 'doordash', n: 1, ratio: 1.0, perHour: 25.0 },
        { group: 'uber', n: 1, ratio: 1.0, perHour: 25.0 }],
        byBand: [{ group: '30-45 min', n: 2, ratio: 1.0, perHour: 25.0 }] } };
    const writes = [];
    page.on('request', (q) => { if (q.method() !== 'GET') writes.push(q.url()); });
    await page.route('**/api/shift*', (route) => route.fulfill({ status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ ok: true, day: '2026-10-22', at: T + 5 * 3600000, report: REPORT }) }));
    await page.goto(base + '/shift.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction(() => !document.getElementById('orders').hidden, null,
                               { timeout: 8000 }).catch(() => {});
    const s = await page.evaluate(() => {
      const shown = (n) => !n.hidden && getComputedStyle(n).display !== 'none';
      let small = null;
      document.querySelectorAll('body *').forEach((n) => {
        if (!shown(n) || !n.childNodes.length) return;
        const own = [].some.call(n.childNodes, (c) => c.nodeType === 3 && c.textContent.trim());
        const px = parseFloat(getComputedStyle(n).fontSize);
        if (own && (small === null || px < small)) small = px;
      });
      const links = [].slice.call(document.querySelectorAll('.bottombar a'));
      return { wide: document.documentElement.scrollWidth > innerWidth, small: small,
               sections: ['night', 'totals', 'orders', 'pinning', 'summary'].filter(
                 (id) => shown(document.getElementById(id))),
               orders: document.querySelectorAll('#orderList .order').length,
               pins: document.querySelectorAll('#pins li').length,
               links: links.map((a) => [a.getAttribute('href'),
                                        Math.round(a.getBoundingClientRect().height)]),
               text: document.body.innerText.replace(/\s+/g, ' ') };
    });
    s.writes = writes.slice();
    out['shiftPage_' + vw] = s;
    await page.close();
  }

  /* --- two orders in the car, on the map ------------------------------------
   *
   * With carrying two on: the first order's end pinned D1, the second's D2,
   * and a held pickup one order's card names (`of`, ownPickups in server.js)
   * P1 or P2 by that order. Invented places. */
  {
    stage = 'the map mode: two orders in the car';
    const ANSWERS = { 'Chipotle (Tallett Pkwy)': [34.020, -44.580],
                      // Halfway from the car's fix to Mill St, on the line.
                      'Larkspur Bagels (Mill St)': [34.010, -44.605],
                      'Gorrel Springs Rd': [33.900, -44.640],
                      'Belvan Rd, Harrowen': [33.980, -44.500],
                      '310 Mill St, Ruswold, GA 90675': [34.010, -44.610] };
    const page = await browser.newContext({ viewport: { width: 800, height: 480 } })
                              .then((c) => c.newPage());
    await page.addInitScript(STUB.replace('REPLAY_BODY', 'null'));
    await page.addInitScript(MAPSTUB);
    await page.route('**/api/status*', (route) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ last: null, lastAgeMs: null, heardAgeMs: 900,
                             offer: null, holding: null }) }));
    await page.route('**/api/journal*', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: '{"offers":[]}' }));
    await page.route('**/api/today*', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: '{}' }));
    await page.route('**/nominatim.openstreetmap.org/**', (route) => {
      const q = decodeURIComponent(new URL(route.request().url()).searchParams.get('q') || '');
      const hit = ANSWERS[q];
      return route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify(hit ? [{ lat: String(hit[0]), lon: String(hit[1]),
                                      display_name: q }] : []) });
    });
    await page.goto(base + '/live.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForFunction('window.__es !== undefined', null, { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(300);
    const card = await page.evaluate(() => window.__HELD);
    const A = { n: 1, pay: 9.48, minutes: 40, holdId: 'm-a@1', dropoff: 'Gorrel Springs Rd',
                card: card, endPinned: false, arrived: false, endWhy: null };
    const B = { n: 2, pay: 28.08, minutes: 55, holdId: 'm-b@2', dropoff: 'Belvan Rd, Harrowen',
                card: card, endPinned: false, arrived: false, endWhy: null };
    await page.evaluate((x) => window.__es.push(x), { holding: A, orders: [A, B] });
    await page.evaluate((x) => window.__es.push(x), { planner: { stops: [
      { kind: 'pickup', orders: 1, name: 'Larkspur Tacos', expectedBy: 700,
        street: '310 Mill St', city: 'Ruswold', line: '310 Mill St, Ruswold, GA 90675',
        of: 'm-b@2' },
      { kind: 'dropoff', orders: 1, name: 'Pat Q.', expectedBy: 720, street: 'Gorrel Springs Rd',
        city: 'Harrowen', line: 'Gorrel Springs Rd' }],
      unfiled: null, asked: true, ms: null, at: 1 } });
    await page.evaluate((x) => {
      Object.assign(x.offer, window.__CARD);
      window.__es.push(x);
    }, { ready: true, state: 'go', perHour: 30, grossPerHour: 36, pay: 14.25, minutes: 20,
         miles: 4, cost: 1.4, target: 25, band: 15, holding: A, orders: [A, B], stack: null,
         offer: { id: 'o-two', pay: 14.25, minutes: 20, billedMinutes: 20, miles: 4, cost: 1.4,
                  pickup: 'Chipotle (Tallett Pkwy)', dropoff: null } });
    await page.click('#viewMode');
    await page.waitForTimeout(150);
    await page.click('#viewMode');
    await page.waitForTimeout(3500);
    out.mapTwo = await page.evaluate(() => window.__letters.map((m) =>
      String((m.opts && m.opts.icon && m.opts.icon.html) || '')).sort());
    // ...and the run through both and its figure (Stage 6). No planner
    // places both ends here — it lists ②'s pickup and ①'s end — so the ends
    // go both ways round: Mill St, Gorrel Springs, Belvan Rd puts Chipotle
    // 2.62 mi out of the way, Mill St, Belvan Rd, Gorrel Springs 0.57 mi
    // (MV.detourOrders on these pins). Two answers: no figure — and the
    // cheaper drawn as one run, its added leg in its gap (22 Dec 2026).
    const runsNow = () => page.evaluate(() => ({
      note: ((n) => (n.classList.contains('chipped') ? n.title : n.textContent))(document.getElementById('viewNote')).trim(),
      runs: (window.__lines || []).filter((l) => /mv-held-run/.test(String((l.opts || {}).className || '')))
        .map((l) => [String(l.opts.className), l.pts.length]),
      detour: (window.__lines || []).filter((l) => /mv-detour/.test(String((l.opts || {}).className || ''))).length,
      // ...what each pin says on it, and where it is; and the gap the run
      // through both, in the planner's order (Mill St, Belvan Rd, Gorrel
      // Springs Rd), puts Chipotle in, worked out here off the pins.
      letters: (window.__letters || []).map((l) => [String(((l.opts || {}).icon || {}).html || ''), l.ll]),
      want: (() => {
        const by = (s) => ((window.__marks || []).filter(
          (m) => String(m.popup || '').indexOf(s) >= 0)[0] || {}).ll || null;
        const p = (ll) => ll && { lat: ll[0], lon: ll[1] };
        const at = { C: by('where you were'), A: by('pick this one up'),
                     M: by('pick up the order in your car'),
                     K: by('order ② in your car is going'),
                     W: by('order ① in your car is going') };
        const t = at.C && at.A && at.M && at.K && at.W
          ? window.MapView.detourThrough(p(at.C), p(at.A), [p(at.M), p(at.K)], p(at.W)) : null;
        return Object.assign(at, { gap: t ? t.gap : null });
      })(),
    }));
    out.mapTwoUnknown = await runsNow();
    // ...and a card whose pickup is on the way to Mill St, which both ways
    // round start with: the same figure either way, so it is stated — and
    // the order the car calls at the two ends after it is still unknown, so
    // nothing is numbered. Then the first card back.
    const OFFER_TWO = { ready: true, state: 'go', perHour: 30, grossPerHour: 36, pay: 14.25,
                        minutes: 20, miles: 4, cost: 1.4, target: 25, band: 15, holding: A,
                        orders: [A, B], stack: null };
    const offerTwo = (id, pickup) => page.evaluate((x) => {
      Object.assign(x.offer, window.__CARD);
      window.__es.push(x);
    }, Object.assign({}, OFFER_TWO, { offer: { id: id, pay: 14.25, minutes: 20, billedMinutes: 20,
                                               miles: 4, cost: 1.4, pickup: pickup,
                                               dropoff: null } }));
    await offerTwo('o-two-agree', 'Larkspur Bagels (Mill St)');
    await page.waitForTimeout(3500);
    out.mapTwoAgree = await runsNow();
    await offerTwo('o-two', 'Chipotle (Tallett Pkwy)');
    await page.waitForTimeout(1500);
    // ...then a planner that lists both orders, Belvan Rd (②) before Gorrel
    // Springs Rd (①), and the server saying so (`planAt`, ordersForPanel):
    // one run in that order, and its figure, 0.57 mi.
    const A2 = Object.assign({}, A, { planAt: 2 }), B2 = Object.assign({}, B, { planAt: 1 });
    await page.evaluate((x) => window.__es.push(x), { holding: A2, orders: [A2, B2] });
    await page.evaluate((x) => window.__es.push(x), { planner: { stops: [
      { kind: 'pickup', orders: 1, name: 'Larkspur Tacos', expectedBy: 700,
        street: '310 Mill St', city: 'Ruswold', line: '310 Mill St, Ruswold, GA 90675',
        of: 'm-b@2' },
      { kind: 'dropoff', orders: 1, name: 'Lee M.', expectedBy: 710, street: 'Belvan Rd',
        city: 'Harrowen', line: 'Belvan Rd, Harrowen' },
      { kind: 'dropoff', orders: 1, name: 'Pat Q.', expectedBy: 720, street: 'Gorrel Springs Rd',
        city: 'Harrowen', line: 'Gorrel Springs Rd' }],
      unfiled: null, asked: true, ms: null, at: 2 } });
    await page.waitForTimeout(3500);
    out.mapTwoKnown = await runsNow();
    // ...and an Uber add-on joined to ② as well, its end on record: three in
    // the car, one trip (server.js placeTook). The run through ① and ② would
    // leave ③ out, so no figure, as when the order of stops is unknown.
    const C3 = Object.assign({}, B2, { n: 3, holdId: 'm-c@3', addOn: true, of: 'm-b@2',
                                       dropoff: 'Belvan Rd, Harrowen', planAt: null });
    // The premise first: the same card against ① and ② alone, in the
    // planner's order, has its figure.
    const offerOn = (id, orders) => page.evaluate((x) => {
      Object.assign(x.offer, window.__CARD);
      window.__es.push(x);
    }, Object.assign({}, OFFER_TWO, { holding: A2, orders: orders,
                                      offer: { id: id, pay: 14.25, minutes: 20,
                                               billedMinutes: 20, miles: 4, cost: 1.4,
                                               pickup: 'Chipotle (Tallett Pkwy)',
                                               dropoff: null } }));
    await offerOn('o-two-known', [A2, B2]);
    await page.waitForTimeout(3500);
    out.mapThreePremise = await runsNow();
    await offerOn('o-three', [A2, B2, C3]);
    await page.waitForTimeout(3500);
    out.mapThree = await runsNow();
    await page.close();
  }
  await browser.close();
  out.__ran = { ms: Date.now() - STARTED, watchdogMs: WATCHDOG_MS };
  console.log(JSON.stringify(out));
})().catch((e) => { console.log(JSON.stringify(
  // A throw anywhere in this driver is a FAULT, not a machine that
  // could not run the checks. Reported as `skip` it exited 0 and the
  // whole suite counted as passed with nothing run. The one real skip
  // — no chromium — is printed above, before anything can throw.
  { __crashed: String((e && e.stack) || e) })); });
'''

NODE_PATHS = [p for p in (os.environ.get('NODE_PATH'),
                          '/opt/node22/lib/node_modules') if p]
env_probe = dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS))
if subprocess.call(['node', '-e', 'require("playwright")'], env=env_probe,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0:
    skip('no playwright')

work = tempfile.mkdtemp()
_sent = _emitted_keys()
ok_('the scanner\'s own payload could be read', len(_sent) > 20)
for _name, _reading in sorted(READINGS.items()):
    _invented = sorted(k for k in _reading if k not in _sent)
    eq('the %s fixture stages only fields the rig sends' % _name, _invented, [])

journal = os.path.join(work, 'journal.jsonl')
open(journal, 'w').close()
port = free_port()
proc = subprocess.Popen(
    ['node', os.path.join(ROOT, 'server.js')],
    env=dict(os.environ, SCANNER='0', PORT=str(port), JOURNAL=journal),
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = 'http://127.0.0.1:%d' % port

# The NucBox at home, faked once for the three suites that need it (see
# tests/fake-nucbox.js), and three more copies of the real server pointed at
# it, or at a port nothing listens on. The main server above has neither
# setting, which is the ordinary install.
nbx_fake = subprocess.Popen(['node', os.path.join(ROOT, 'tests', 'fake-nucbox.js')],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
_fake_url = 'http://127.0.0.1:%d' % json.loads(nbx_fake.stdout.readline())['port']
_nowhere = 'http://127.0.0.1:%d' % free_port()
nbx_procs, NBX = [], {'fake': _fake_url}
# ...and the NucBox's own server.js holding the street index of the synthetic
# streets round Harrowen Square (tests/fixtures/streets.osm, through the real
# exporter from osmium's committed OPL), for `streets`, which relays to it.
_idx = os.path.join(work, 'streets.json')
subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'street_index.py'),
                os.path.join(ROOT, 'tests', 'fixtures', 'streets.osm'), _idx,
                '--opl', os.path.join(ROOT, 'tests', 'fixtures', 'streets.opl'),
                '--bbox=-45.00,33.50,-43.95,34.40'],
               check=True, capture_output=True)
_nuc_port = free_port()
_nuc_j = os.path.join(work, 'journal-nucbox.jsonl')
open(_nuc_j, 'w').close()
nbx_procs.append(subprocess.Popen(
    ['node', os.path.join(ROOT, 'server.js')],
    env=dict(os.environ, SCANNER='0', PORT=str(_nuc_port), HTTPS_PORT='0', JOURNAL=_nuc_j,
             NUCBOX_STREETS_FILE=_idx),
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
NBX['nucbox'] = 'http://127.0.0.1:%d' % _nuc_port
for _which, _search, _route, _streets in (('both', _fake_url, _fake_url, ''),
                                          ('noRoad', _fake_url, _nowhere, ''),
                                          ('noSearch', _nowhere, _fake_url, ''),
                                          ('streets', _fake_url, _fake_url, NBX['nucbox'])):
    _port = free_port()
    _j = os.path.join(work, 'journal-%s.jsonl' % _which)
    open(_j, 'w').close()
    nbx_procs.append(subprocess.Popen(
        ['node', os.path.join(ROOT, 'server.js')],
        env=dict(os.environ, SCANNER='0', PORT=str(_port), HTTPS_PORT='0', JOURNAL=_j,
                 NUCBOX_SEARCH=_search, NUCBOX_ROUTER=_route, NUCBOX_STREETS=_streets,
                 NUCBOX_TIMEOUT_MS='800'),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    NBX[_which] = 'http://127.0.0.1:%d' % _port

try:
    for _ in range(120):
        try:
            urllib.request.urlopen(base + '/api/status', timeout=1).read()
            break
        except Exception:
            time.sleep(0.1)
    else:
        raise RuntimeError('the server never came up')
    for _which in ('both', 'noRoad', 'noSearch', 'nucbox', 'streets'):
        for _ in range(120):
            try:
                urllib.request.urlopen(NBX[_which] + '/api/status', timeout=1).read()
                break
            except Exception:
                time.sleep(0.1)
        else:
            raise RuntimeError('the %s NucBox server never came up' % _which)

    # Two pictures the rig can send: the landscape scene it writes while it
    # is aiming, and the portrait phone it writes once it has found one.
    FRAMES = {}
    try:
        import base64
        import io
        from PIL import Image
        for name, size in (('landscape', (640, 480)), ('portrait', (573, 1000))):
            buf = io.BytesIO()
            Image.new('RGB', size, (44, 48, 56)).save(buf, format='JPEG', quality=70)
            FRAMES[name] = base64.b64encode(buf.getvalue()).decode('ascii')
    except ImportError:
        # The stack row and the Set-box round trip are measured in the phone
        # layout, which the page only takes for a portrait picture; with no
        # picture to send they would be measured in the scene layout instead,
        # which is not the one in the car.
        skip('no PIL, so there is no frame to put the page in the phone layout')

    # Two 📷 Snaps for snaps.html to list, in the folder the server keeps them
    # in — beside the journal — dated well before anything this run will make,
    # so "the new one is at the top" is a claim about the press. One whole, and
    # one with no screenshot, carrying the reason the server gives for that.
    for _name, _whole in (('2026-01-02_09-00-00', True), ('2026-01-02_09-05-00', False)):
        _dir = os.path.join(work, 'snaps', _name)
        os.makedirs(_dir)
        if _whole:
            Image.new('RGB', (800, 480), (11, 15, 20)).save(os.path.join(_dir, 'panel.png'))
            # ...and what the scanner answers into a folder: the crop it last
            # read, greyscale as the reader has it, and its account of it —
            # here beginning with a line break, which an HTML parser drops
            # straight after <pre>, and carrying markup, which is what
            # tesseract can make of whatever the camera saw: the two things a
            # bundle of this snap has to show exactly, in a real browser.
            Image.new('L', (440, 560), 200).save(os.path.join(_dir, 'reader.jpg'), quality=72)
            with open(os.path.join(_dir, 'reader.json'), 'w', newline='') as _fh:
                _fh.write('\n' + json.dumps({'v': 1, 'read': None, 'noCrop': 'no read yet',
                                             'text': '</script><!-- <b>Pverel</b> & "x"'},
                                            indent=2) + '\n')
        Image.new('RGB', (480, 1040), (238, 240, 244)).save(
            os.path.join(_dir, 'camera.jpg'), quality=60)
        with open(os.path.join(_dir, 'status.json'), 'w') as _fh:
            _fh.write('{}\n')
        _missing = [] if _whole else [{
            'what': 'panel', 'file': 'panel.png', 'saved': False,
            'why': 'grim is not installed', 'fix': 'sudo apt install grim',
            'session': 'wayland'}]
        with open(os.path.join(_dir, 'snap.json'), 'w') as _fh:
            json.dump({'v': 1, 'name': _name, 'at': time.time() * 1000 - 3 * 86400000,
                       'contents': _missing, 'notes': [],
                       'said': 'saved' if _whole
                               else 'saved — no screenshot: grim is not installed'}, _fh)
    # ...and one the rig took before the network set its clock, stamped 1970,
    # which has no age a set clock can give it.
    _dir = os.path.join(work, 'snaps', '1970-01-03_00-00-00')
    os.makedirs(_dir)
    with open(os.path.join(_dir, 'snap.json'), 'w') as _fh:
        json.dump({'v': 1, 'name': '1970-01-03_00-00-00', 'at': 2 * 86400000, 'contents': [],
                   'notes': ['the rig\'s clock is not set, so it is filed under 1970'],
                   'said': 'saved — the rig\'s clock is not set, so it is filed under 1970'}, _fh)
    driver = os.path.join(work, 'dashboard.js')
    open(driver, 'w').write(DRIVER)
    readings = READINGS
    proc2 = subprocess.run(
        ['node', driver, base, json.dumps(PANELS), json.dumps(READINGS),
         json.dumps(FRAMES), json.dumps(NBX)],
        env=dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                 PW_EXES=json.dumps([
                     os.environ.get('CHROMIUM', ''),
                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome',
                 ]),
                 # Where 📷 Snaps' downloads are kept, for the checks to read.
                 SNAP_SAVE_DIR=work,
                 DRAW_SIZES=json.dumps(DRAW_SIZES)),
        capture_output=True, text=True, timeout=1100)
    line = (proc2.stdout or '').strip().split('\n')[-1] if proc2.stdout else ''
    try:
        got = json.loads(line)
    except Exception:
        crashed(proc.stderr)
    # A hang first, and separately, because the two mean opposite things —
    # see hung().
    #
    # `__hung`, not `hung`, and the underscores are load-bearing: this driver
    # already returns a section called `out.hung` — the hung-CONNECTION
    # scenario, which is ordinary data from a run that went fine. Named plainly
    # the two collided, and every healthy run reported itself as a driver that
    # had stopped, printing the whole section where the stage name goes. It was
    # caught by the check it was breaking, on the first full run after it
    # landed. A harness signal has to be spellable in a way page data never is.
    if got.get('__hung'):
        hung(got['__hung'])
    # A throw in the driver, which the catch at its foot now reports as
    # its own thing rather than as a skip — see crashed().
    if got.get('__crashed'):
        crashed(got['__crashed'])
    if got.get('skip'):
        skip(got['skip'])
    # Headroom: the driver finished with at least a quarter of its watchdog
    # left. At 300 s it ran within about 4 s of it, and the next wait added
    # anywhere would have read as a hang, not as the check that failed.
    _ran = got.get('__ran') or {}
    ok_('[harness] the driver finished with a quarter of its watchdog to spare (%.0f s of %.0f s)'
        % ((_ran.get('ms') or 0) / 1000.0, (_ran.get('watchdogMs') or 0) / 1000.0),
        _ran.get('ms') and _ran.get('watchdogMs')
        and _ran['ms'] <= 0.75 * _ran['watchdogMs'])

    for panel, _w, _h in PANELS:
        for key in ('uncertain', 'deducted', 'deadline'):
            where = '%s %s' % (panel, key)
            r = got.get(where)
            ok_('%s was measured' % where, r is not None)
            # Every slot, not just the dict. A measurement that came back
            # undefined used to vanish from the JSON and take its checks with
            # it, so the run passed by not looking.
            missing = [k for k in ('idle', 'reading', 'readingRate', 'verdict',
                                   'rate', 'raw', 'warn', 'places',
                                   'placesAfter', 'age', 'diag')
                       if not isinstance((r or {}).get(k), dict)]
            eq('%s: every element was measured' % where, missing, [])
            if not r or missing:
                continue

            # --- the second and a half nothing accounted for ---------------
            eq('%s: an empty screen says it is waiting' % where,
               r['idle']['text'], 'WAITING FOR AN OFFER')
            eq('%s: a card under the reader says so instead' % where,
               r['reading']['text'], 'READING THE CARD')
            # ...but not over a screen whose last reading found no offer: that
            # is the rig looking again, and it says what it last found.
            eq('%s: a read over a screen that just read as no offer is not '
               'called a card' % where,
               (r.get('again') or {}).get('text'), 'READING THE SCREEN')
            eq('%s: ...and says what the last read found' % where,
               (r.get('againDetail') or {}).get('text'),
               'no offer on screen · reading again')
            ok_('%s: ...on the glass, label and line (%r, %r)'
                % (where, (r.get('again') or {}).get('shown'),
                   (r.get('againDetail') or {}).get('shown')),
                (r.get('again') or {}).get('shown')
                and (r.get('againDetail') or {}).get('shown'))
            eq('%s: a read after a reading with part of an offer on it is '
               'still the card' % where,
               ((r.get('againCard') or {}).get('text'),
                (r.get('againCardDetail') or {}).get('text')),
               ('READING THE CARD', 'working out the pay, the time and the distance'))
            # The app's own idle screen, which the reader names (notAnOffer):
            # a payout read off Uber's online map is not a card short of its
            # time, and a read over it is not the card being read again.
            eq('%s: the app\'s idle screen with a payout read off it is no '
               'offer, not a card short of its time' % where,
               (r.get('idleScreen') or {}).get('text'),
               'scanner running, no offer on screen')
            eq('%s: ...and a read over it is the screen being read again' % where,
               ((r.get('againIdle') or {}).get('text'),
                (r.get('againIdleDetail') or {}).get('text')),
               ('READING THE SCREEN', 'no offer on screen · reading again'))
            # The safety property. A message with no `ready` must not put a
            # number on the panel, because there is no number in it.
            eq('%s: ...without inventing a rate to go with it' % where,
               r['readingRate']['text'], '--')
            # ...and it must not survive the verdict it was waiting for.
            # A trailing "?" is the page saying the reading is not settled yet,
            # which is a different claim from "no card here" and is allowed.
            ok_('%s: the verdict replaces it' % where,
                r['verdict']['text'].rstrip(' \u2026')
                in ('ACCEPT', 'CLOSE CALL', 'PASS'))

            # --- the number that was sent and never shown ------------------
            ok_('%s: the raw $/hr is on the glass' % where, r['raw']['shown'])
            ok_('%s: ...with a figure in it' % where, '$' in r['raw']['text'])
            # A sum with something under the line. The row divided by the
            # card's stated duration, and a delivery card states a deadline
            # instead — so the whole DoorDash half of a shift read "$12.00 in
            # -- min = $21.2/hr raw", which is the one figure this panel had to
            # be argued into showing at all, over a dash.
            ok_('%s: ...and nothing in it is a dash' % where,
                '--' not in r['raw']['text'])
            ok_('%s: ...labelled as the raw one' % where,
                'raw' in r['raw']['text'])

            # Where the job goes. Sent on every read since the scanner learned
            # to read a map, and painted on no screen a driver looks at while
            # deciding — including this one, which is the one they look at.
            want = READINGS[key].get('places') or []
            eq('%s: the address is on the glass exactly when there is one' % where,
               bool(r['places']['shown']), bool(want))
            if want:
                for place in want:
                    ok_('%s: ...and names %s' % (where, place),
                        place in r['places']['text'])
            ok_('%s: ...and goes when the card does' % where,
                not r['placesAfter']['shown'])
            ok_('%s: the headline rate is on the glass' % where,
                r['rate']['shown'])
            # ...and so is the word above it. The verdict is a centred flex
            # column, so a block of prose too tall for it overflows at BOTH
            # ends: the `uncertain` fixture carries three notices at once, and
            # on the 3.5" hat that put the headline 2px above the glass and the
            # word PASS 25px above it, with #app's `overflow: hidden` cutting
            # them off. Every check here passed — the text was in the DOM, and
            # nothing had asked where it landed.
            ok_('%s: ...and the word above it, which is the verdict' % where,
                r['verdict']['shown'])
            eq('%s: ...and nothing in the card hangs outside it' % where,
               r.get('inCard'), [])
            # The `uncertain` fixture is the only one of the three that writes a
            # notice, and it writes all three at once — the worst a real card
            # produces. On a panel with room it reads whole.
            #
            # On the 3.5" hat it does not, and that is measured rather than
            # hoped: with the figures already hidden the card has 83px left and
            # the three notes are 127 of them at the hat's smaller 11px type,
            # four lines over. Nothing available closes a gap that size — the
            # headline giving up as much again as it gives a pair is worth 18 —
            # so on this one panel the reason for the doubt is a line and a bit
            # plus a scroll. The check says which panel does which, so that the
            # day one of them changes, it is a failure and not a discovery.
            if r.get('wholeNote') is not None:
                # Whole, or scrollable. Never cut.
                ok_('%s: ...and the reason for the doubt is all reachable'
                    % where, r['wholeNote'] in (True, 'scrolls'))
                if key == 'uncertain':
                    eq('%s: ...reading whole on a panel with the room for it, '
                       'and by scrolling on the one without' % where,
                       r['wholeNote'], 'scrolls' if panel == '480x320' else True)

            # --- how old the reading is, on every panel --------------------
            #
            # A driver watching a phone through this page is asking one question
            # continuously: do these numbers belong to the card in front of me,
            # or to the one before it? The age is the whole answer, and it is
            # not derivable from anything else on the screen.
            #
            # The 3.5" hat had it hidden. `#detail` carries the age AND the
            # diagnostics — the read time, the leg count, the tracker's drift —
            # and the hat's stylesheet reclaimed the line by hiding the block,
            # which is a fair trade for the diagnostics and a bad one for the
            # age. The same rule also took the two sentences the no-card branch
            # writes into that block: "nothing from the scanner for 40s — it may
            # have stopped", and the instruction for aiming the mount. So the
            # smallest screen, the one a driver can work out the least from, was
            # the only one that could not tell a stopped scanner from a quiet
            # one. They are separate elements now and this asks for them
            # separately.
            ok_('%s: how old the reading is, is on the glass' % where,
                r['age']['shown'])
            ok_('%s: ...as a time and not a blank' % where,
                'ago' in r['age']['text'] or r['age']['text'] == 'now')
            # ...and the diagnostics that shared the line (the costs per mile,
            # the legs, the reads) off it on every panel: they gave way on the
            # hat first, and since Nov 2026 everywhere, to the "…" sheet. The
            # line is the age and nothing else, and never the read time.
            eq('%s: ...alone on its line, the read diagnostics behind "…" (%r)'
               % (where, r['diag']['text']), r['diag']['text'], r['age']['text'])
            no_('%s: ...and no read time (%r)' % (where, r['diag']['text']),
                re.search(r'\d+\s*ms\b', r['diag']['text']))

            ok_('%s: the panel still fits' % where, r['fits'])

    # --- two orders in the car (carrying two on) ---------------------------
    ct = got.get('carryTwo') or {}
    ok_('the two-orders stage ran', bool(ct))
    if ct:
        _ad = ct.get('added') or {}
        eq('[carry two] a Took that added an order offers to undo it, for five seconds',
           (_ad.get('undo'), (ct.get('undoGone') or {}).get('undo')),
           ('Added ② $28.08 · Undo', None))
        _un = ct.get('undone') or {}
        _ub = [json.loads(p['body']) for p in _un.get('posted') or []
               if p.get('url') == '/api/offers/mark']
        eq('[carry two] ...and Undo sends the untick the Took button sends, for that order',
           [(b.get('id'), b.get('accepted'), b.get('via')) for b in _ub],
           [('c-c', None, 'panel')])
        _ru = ct.get('refusedUndo') or {}
        ok_('[carry two] set up: ✓ Took on the card whose Took added ② (%r)' % _ru.get('before'),
            ((_ru.get('before') or {}).get('label') or '').startswith('\u2713 Took $9.25'))
        eq('a refused Undo leaves ✓ Took, and the order in the car',
           ((_ru.get('label') or '').startswith('\u2713 Took $9.25'), _ru.get('pressed'),
            (_ru.get('look') or {}).get('drop')),
           (True, 'true', 'Drop \u25be'))
        eq('...and says on its bar that it was not saved, to be pressed again',
           (_ru.get('posted'), (_ru.get('look') or {}).get('undo')),
           (1, 'Undo not saved \u00b7 press to try again'))
        _bt = ct.get('between') or {}
        eq('[carry two] one compact line per order, and the addresses nobody owns',
           (_bt.get('one'), _bt.get('two'), _bt.get('whose')),
           ('① $9.48 → 4821 Kestrel Dr · ● armed', '② $28.08 → ? · ○ not armed',
            '2 dropoffs read · whose?'))
        eq('[add-on] an Uber add-on held with its trip: its line says its card\'s plus',
           ((ct.get('addOnTwo') or {}).get('one'), (ct.get('addOnTwo') or {}).get('two')),
           ('① $25.03 → 4821 Kestrel Dr · ● armed', '② +$9.50 → 77 Birch Ln · ○ not armed'))
        eq('[add-on] three in the car, one trip: ② onwards on the second line, their pay '
           'summed and how many of their ends are read',
           ((ct.get('addOnThree') or {}).get('one'), (ct.get('addOnThree') or {}).get('two'),
            (ct.get('addOnThree') or {}).get('bar')),
           ('① $25.03 → 4821 Kestrel Dr · ● armed', '②–③ +$16.39 → 1/2 ends', 6))
        eq('[add-on] ...and under an offer, the trip in one line',
           (ct.get('addOnOffer') or {}).get('detail'), '· In car ① $25.03 · ②–③ +$16.39')
        eq('[add-on] the original put down and no list sent: one order drawn, not two',
           ((ct.get('addOnLeft') or {}).get('two'),
            '$9.50' in ((ct.get('addOnLeft') or {}).get('one') or '')), (None, True))
        _of = ct.get('offerUp') or {}
        eq('[carry two] under an offer, both in one line, and the pair line says it is with ① + ②',
           (_of.get('detail'), _of.get('vs'), _of.get('both'), _of.get('more')),
           ('· In car ① $9.48 · ② $28.08', None, 'with ① + ②', 'over 55–120 min'))
        _ss = ct.get('same') or {}
        _sb, _s2 = _ss.get('before') or {}, _ss.get('two') or {}
        eq('same store: with two in the car the card says "same store as ②" under the pair '
           'line that says "with ① + ②"',
           (_sb.get('same'), _s2.get('same'), _s2.get('both')),
           (None, 'same store as ②', 'with ① + ②'))
        eq('...and nothing else on the card moves: the verdict, its rate, the pair line\'s words',
           [(_s2.get(k) == _sb.get(k), k) for k in ('verdict', 'more', 'detail', 'bar', 'ends')],
           [(True, 'verdict'), (True, 'more'), (True, 'detail'), (True, 'bar'), (True, 'ends')])
        ok_('...the premise: there is a verdict and an address line to compare (%r, %r)'
            % (_sb.get('verdict'), _sb.get('ends')),
            '|' in (_sb.get('verdict') or '') and _sb.get('ends'))
        eq('...with one order in the car it says "same store as in car"',
           (_ss.get('one') or {}).get('same'), 'same store as in car')
        eq('...a stack without it, and no stack at all, draw none',
           ((_ss.get('gone') or {}).get('same'), (_ss.get('noStack') or {}).get('same')),
           (None, None))
        _sw = ct.get('waits') or {}
        _swi, _swo = _sw.get('with') or {}, _sw.get('without') or {}
        eq('store waits: the address line says "usually ~4 min wait (n=3)" after the '
           'same-store note, before the pickup',
           (_swi.get('wait'), _swi.get('same'), _swi.get('ends') == _swo.get('ends')),
           ('usually ~4 min wait (n=3) ·', 'same store as in car', True))
        eq('...and nothing else on the card moves: the verdict, the pair line\'s words, the ends',
           [(_swi.get(k) == _swo.get(k), k) for k in ('verdict', 'more', 'ontime', 'ends')],
           [(True, 'verdict'), (True, 'more'), (True, 'ontime'), (True, 'ends')])
        eq('...two waits say nothing; with no order in the car it is said alone, a wait under '
           'half a minute as ~1 min',
           ((_sw.get('one') or {}).get('wait'), _swo.get('wait'),
            (_sw.get('alone') or {}).get('wait'), (_sw.get('alone') or {}).get('same')),
           (None, None, 'usually ~1 min wait (n=3) ·', None))
        _ot = ct.get('onTimes') or {}
        eq('on time: the pair line says "both on time", "② late ~7 min", and nothing with no '
           'hint',
           [(_ot.get(k) or {}).get('ontime') for k in ('both', 'late2', 'none')],
           ['both on time ·', '② late ~7 min ·', None])
        eq('on time: the held order late is ①; a late with no minutes says nothing; with no '
           'deadline and no NucBox search, the road miles the new pickup adds',
           [(_ot.get(k) or {}).get('ontime') for k in ('late1', 'noMin', 'miles')],
           ['① late ~12 min ·', None, '+1.2 mi out of the way ·'])
        eq('[along] a DoorDash card with its store and no customer: the road the store adds and '
           'the customer\'s range, "≈"; "along your route" where the whole area hugs it; in '
           'place of the road miles, which it says',
           [(_ot.get(k) or {}).get('ontime') for k in ('along', 'alongOne', 'alongYes',
                                                        'alongMiles')],
           ['pickup adds 0.4 mi · drop adds 0–3.8 mi (≈) ·',
            'pickup adds 0.0 mi · drop adds 1.2 mi (≈) ·',
            'along your route (≈) ·',
            'pickup adds 1.2 mi · drop adds 0.5–4.1 mi (≈) ·'])
        eq('[added] what accepting adds by road, in the long form\'s words: the miles and the '
           'router\'s minutes as road time with no traffic; to the pickup with the customer\'s '
           'range "≈" beside it in place of the along words; the on-time hint first, as before',
           [((_ot.get(k) or {}).get('ontime'), (_ot.get(k) or {}).get('adds'))
            for k in ('added', 'addedPick', 'addedLate')],
           [(None, '· adds +3.0 mi · +6 min road, no traffic'),
            (None, '· adds pickup +6.9 mi · +14 min road, no traffic · drop +0–6.9 mi ≈'),
            ('② late ~7 min ·', '· adds +3.0 mi · +6 min road, no traffic')])
        eq('[added] ...LAST in the words, after the pair\'s minutes, so the ellipsis at the '
           'right end takes it before them (the review of 23 Dec: drawn first, it pushed the '
           'minutes off the 800x480 card)',
           [(_ot.get(k) or {}).get('more') for k in ('added', 'addedLate')],
           ['with the one you have, over 40–65 min · adds +3.0 mi · +6 min road, no traffic',
            '② late ~7 min · with the one you have, over 40–65 min · adds +3.0 mi · +6 min '
            'road, no traffic'])
        eq('[added] ...and nothing that decides moves: the verdict, the ends, the range\'s words',
           [((_ot.get(k) or {}).get(f) == (_ot.get('none') or {}).get(f), k, f)
            for k in ('added', 'addedPick') for f in ('verdict', 'ends')],
           [(True, k, f) for k in ('added', 'addedPick') for f in ('verdict', 'ends')])
        eq('[along] ...and nothing else on the card moves',
           [((_ot.get('along') or {}).get(f) == (_ot.get('none') or {}).get(f), f)
            for f in ('verdict', 'ends')], [(True, 'verdict'), (True, 'ends')])
        eq('[in car list] with two in the car a tap on ②\'s line opens the offers page too',
           ct.get('line2Tap'), ['journal.html#incar'])
        eq('...first in the pair line\'s words, and nothing else on the card moves: the '
           'verdict, the rest of the words, the address line',
           [((_ot.get(k) or {}).get(f) == (_ot.get('none') or {}).get(f), k, f)
            for k in ('both', 'late2') for f in ('verdict', 'ends')]
           + [((_ot.get('both') or {}).get('more'), (_ot.get('none') or {}).get('more'))],
           [(True, k, f) for k in ('both', 'late2') for f in ('verdict', 'ends')]
           + [('both on time · with the one you have, over 40–65 min',
               'with the one you have, over 40–65 min')])
        _ff = ct.get('offerFirst') or {}
        eq('[carry two] carrying two off with two read back: the pair line still says vs ① only',
           (_ff.get('vs'), _ff.get('both'), _ff.get('more')),
           ('vs ① only', None, 'with the one you have, over 55–80 min'))
        eq('[carry two] the chooser over the verdict pane: ①, ②, the card, neither',
           (ct.get('chooser') or {}).get('chooser'),
           ['Whose is 77 Birch Ln?', '① $9.48 · 4821 Kestrel Dr', '② $28.08 · ?',
            'This card $12.50', 'Neither'])
        _cl = ct.get('closed') or {}
        eq('[carry two] the chooser left alone closes after ten seconds, sending nothing',
           ((_cl.get('look') or {}).get('chooser'), _cl.get('posted')), (None, []))
        _pk = ct.get('picked') or {}
        eq('[carry two] a row pressed sends its pick, and the chooser closes',
           ([json.loads(p['body']) for p in _pk.get('posted') or []],
            (_pk.get('look') or {}).get('chooser')),
           ([{'id': 'choose-2', 'pick': 'c-a@1'}], None))
        _da = ct.get('dropAsk') or {}
        eq('[carry two] Drop reads "Drop ▾" with two held, and the bar is still six controls',
           ((ct.get('between') or {}).get('drop'), (ct.get('between') or {}).get('bar')),
           ('Drop ▾', 6))
        eq('[carry two] ...and when the server will not guess, the chooser asks ①, ② or both',
           _da.get('chooser'),
           ['Which did you drop?', '① $9.48 · 4821 Kestrel Dr', '② $28.08 · ?', 'Both'])
        _db = ct.get('dropBoth') or {}
        eq('[carry two] ...and Both sends both',
           [json.loads(p['body']) for p in _db.get('posted') or []
            if p.get('url') == '/api/delivered' and p.get('body')],
           [{'holdIds': ['c-a@1', 'c-b@2']}])
        # ⌖ answered "nothing held": every part of the two orders goes, so the
        # next ✓ Took — one order — starts clean.
        _door = ct.get('atDoor') or {}
        ok_('[⌖ nothing held] set up: two in the car, at ①\'s door (%r)' % _door.get('status'),
            _door.get('drop') == 'Drop ▾' and 'at dropoff' in (_door.get('status') or ''))
        _nh = ct.get('nothingHeld') or {}
        eq('[⌖ nothing held] the whole hold goes: the next Took is one order, its own end next, '
           'no "at dropoff", no old list',
           (_nh.get('drop'), _nh.get('two'), _nh.get('next'),
            'at dropoff' in (_nh.get('status') or '')),
           ('Drop', None, 'Dropoff 12 Wren Way', False))

    # --- one order in the car and a card being screened ----------------------
    oc = got.get('oneAndCard') or {}
    ok_('the one-order-and-a-card stage ran', bool(oc))
    if oc:
        eq('[one held] the chooser over a card being screened: ①, this card, neither',
           (oc.get('asked') or {}).get('chooser'),
           ['Whose is 9 Heron Ct?', '① $9.48 · 4821 Kestrel Dr', 'This card $12.50',
            'Neither'])
        _op = oc.get('picked') or {}
        eq('[one held] picking "This card" sends the card, and the chooser closes',
           ([json.loads(p['body']) for p in _op.get('posted') or []],
            (_op.get('look') or {}).get('chooser')),
           ([{'id': 'choose-1', 'pick': 'card'}], None))
        _end = lambda k: [c for c in (oc.get(k) or {}).get('chips') or []
                          if c[0].startswith('END')]
        eq('the card whose end came from ⌖ says so in a chip, and not before',
           (_end('before'), _end('filed'), _end('pressed')),
           ([], [['END · from ⌖', 'Where this job ends was read off your phone with '
                  '⌖, and you gave it to this card.']],
            [['END · from ⌖', 'Where this job ends was read off your phone with '
                  '⌖.']]))
        eq('[one held] a ⌖ answer given to the card leaves the button the order\'s: not green '
           'for an end the order in the car was not given',
           ((oc.get('before') or {}).get('dest'), (oc.get('filed') or {}).get('dest')), ([], []))
        eq('[one held] set up: a second chooser offers the card again',
           (oc.get('askedAgain') or {}).get('chooser'),
           ['Whose is 9 Heron Ct?', '① $9.48 · 4821 Kestrel Dr', 'This card $12.50', 'Neither'])
        eq('the chooser stops offering "This card" when the card on the record changes',
           (oc.get('cardLeft') or {}).get('chooser'),
           ['Whose is 9 Heron Ct?', '① $9.48 · 4821 Kestrel Dr', 'Neither'])
        _rf = oc.get('refused') or {}
        eq('a choice the server refuses is said where it was pressed: not filed, press ⌖ again',
           (_rf.get('posted'), (_rf.get('look') or {}).get('chooser')),
           (1, ['not filed \u2014 press \u2316 again']))
        eq('...and the sheet goes after a few seconds',
           (oc.get('refusedLater') or {}).get('chooser'), None)

    # --- an unchanged card read again, and a press across a message --------
    _un = got.get('unchanged') or {}
    ok_('ten readings of an unchanged card cost at most one layout (%r)' % _un.get('layouts'),
        isinstance(_un.get('layouts'), (int, float)) and _un.get('layouts') <= 1)
    eq('⤳ route pressed across a reading, a reading that moves the line, and the tick: '
       'each press opens the route', got.get('routePress'),
       {'reading': 1, 'moved': 1, 'tick': 1})

    # --- Leaflet that will not load ----------------------------------------
    _nl = got.get('noLeaflet') or {}
    eq('[no Leaflet] Map view asks the CDN once, for the stylesheet and the script',
       _nl.get('first'), 2)
    eq('[no Leaflet] ...thirty beats after it ask nothing more, and leave <head> as it was',
       (_nl.get('beats'), _nl.get('headAfter')), (0, _nl.get('head')))
    ok_('[no Leaflet] ...and the caption says there is no signal (%r)' % _nl.get('said'),
        (_nl.get('said') or '').startswith('no signal'))
    eq('[no Leaflet] ⛶ Map round again asks again, and <head> still holds no leftovers',
       (_nl.get('pressed'), _nl.get('headPressed')), (2, _nl.get('head')))
    _hl = got.get('hungLeaflet') or {}
    ok_('[no Leaflet] a CDN that never answers: Map view says it is loading the map (%r), '
        'asking once for the stylesheet and the script (%r)' % (_hl.get('waiting'), _hl.get('first')),
        'loading the map' in (_hl.get('waiting') or '') and _hl.get('first') == 2)
    ok_('[no Leaflet] ...and once the wait is up it is no signal, not loading for ever (%r)'
        % _hl.get('said'), (_hl.get('said') or '').startswith('no signal'))
    _ha = _hl.get('again') or {}
    ok_('[no Leaflet] ...and ⛶ Map round again tries again rather than finding the panel busy '
        'for good: loading the map (%r), its script in <head> (%r)' % (_ha.get('said'), _ha.get('tags')),
        'loading the map' in (_ha.get('said') or '') and _ha.get('tags') == 1)
    ok_('[no Leaflet] ...and no signal again once that wait is up (%r), <head> left as it was'
        % _hl.get('againSaid'),
        (_hl.get('againSaid') or '').startswith('no signal') and _hl.get('againTags') == 0)

    # --- the view between offers ---------------------------------------------
    _bw = got.get('between') or {}
    _bf = _bw.get('first') or {}
    ok_('[between offers] set up: the card, its pickup and the order in the car drawn (%r)'
        % _bf.get('pins'), [34.02, -44.58] in (_bf.get('pins') or [])
        and [33.9, -44.6] in (_bf.get('pins') or []) and bool(_bf.get('fit')))
    _bv = _bw.get('visited') or {}
    eq('a visit beat while following does not move the view: no fit, no view set',
       (_bv.get('fit'), _bv.get('view')), (None, None))
    ok_('...though the visit is drawn (%r)' % _bv.get('letters'),
        '✓' in (_bv.get('letters') or []))
    ok_('a new card is still fitted to its pins', bool((_bw.get('newCard') or {}).get('fit')))
    # The second card's pickup (Zaxbys) and its dropoff (Belvan Rd), and the
    # order in the car's end (Gorrel Springs Rd), by where they are pinned.
    _zax, _belvan, _held = [34.04, -44.56], [33.98, -44.5], [33.9, -44.6]
    _bl = _bw.get('left') or {}
    ok_('[between offers] the card just gone is still drawn while its reading is fresh (%r)'
        % _bl.get('pins'), _zax in (_bl.get('pins') or []) and _belvan in (_bl.get('pins') or []))
    _bs = _bw.get('stale') or {}
    eq('once the card\'s reading is stale its pins and its figure go: the order in the car, '
       'and the caption says the card has gone',
       (_zax in (_bs.get('pins') or []), _belvan in (_bs.get('pins') or []),
        _held in (_bs.get('pins') or []), _bs.get('said')),
       (False, False, True, 'no card up — only the order in your car'))

    # The owner's 19 Oct fault: between offers the held order was a straight
    # pickup -> dropoff with the router set. Now car -> pickup -> end along the
    # road from the live fix, re-asked per leg and per 300 m, straight only
    # with no router; and a screened card's trip in its own colour.
    def _rr_road(*pts):
        out_ = [list(pts[0])]
        for a, b in zip(pts, pts[1:]):
            out_ += [[a[0], b[1]], list(b)]
        return out_
    # The route view on the driver's phone (/live.html?route).
    for _vw in (390, 360):
        _rv = got.get('routeView_%d' % _vw) or {}
        _il, _ol = _rv.get('idleLook') or {}, _rv.get('offerLook') or {}
        eq('[route view] %d: Map view from the first frame, no picture, no 📷, only ▤ Offers '
           'and, beside it, ◷ Shift on the bar' % _vw,
           (_il.get('routeview'), bool(_il.get('map')), _il.get('view'), _il.get('snap'),
            _il.get('bar')), (True, True, None, None, ['▤ Offers', '◷ Shift']))
        eq('[route view] %d: ...the held run car -> pickup -> dropoff along the road' % _vw,
           [l['n'] for l in _rv.get('idle') or [] if 'mv-held-run' in l['cls']][:1], [5])
        ok_('[route view] %d: ...the map at least half the screen and no sideways scroll (%r)'
            % (_vw, _ol.get('map')),
            bool(_ol.get('map')) and _ol['map'][1] - _ol['map'][0] >= 0.45 * {390: 844, 360: 640}[_vw]
            and not _il.get('wide') and not _ol.get('wide'))
        eq('[route view] %d: an offer\'s trip by road in teal beside the run, its pay above' % _vw,
           ([l['color'] for l in _rv.get('offer') or []
             if 'mv-job' in l['cls'] and 'mv-road' in l['cls']][:1],
            any('mv-held-run' in l['cls'] for l in _rv.get('offer') or []),
            '14.25' in (_ol.get('verdict') or '')),
           (['#2dd4bf'], True, True))
        eq('[route view] %d: ...and nothing written: no POST left the page, not even the '
           'held pickup\'s pin' % _vw, _rv.get('posts'), [])
        eq('[route view] %d: ...having asked /api/lite once, on the phone' % _vw,
           _rv.get('liteAsks'), 1)
    _rl = got.get('routeViewLite') or {}
    eq('[route view] on a lite rig, which shuts shift.html: no ◷ Shift, ▤ Offers alone, '
       'after one ask of /api/lite', (_rl.get('bar'), _rl.get('asks')), (['▤ Offers'], 1))
    # ↶ Undo after a Drop (22 Oct).
    _du = got.get('dropUndo') or {}
    _f = lambda k: ((_du.get(k) or {}).get('text'), (_du.get(k) or {}).get('shown'))
    eq('[drop undo] set up: an order in the car, Drop on the bar', _f('held'), ('Drop', True))
    eq('[drop undo] after Drop puts it down, the same button reads "↶ Undo"', _f('offered'),
       ('↶ Undo', True))
    ok_('[drop undo] ...no more controls on the bar than with the order in the car, and '
        'nothing sideways (%r of %r)' % ((_du.get('offered') or {}).get('bar'),
                                         (_du.get('held') or {}).get('bar')),
        (_du.get('offered') or {}).get('bar') is not None
        and _du['offered']['bar'] <= (_du.get('held') or {}).get('bar', 0)
        and _du['offered'].get('fits'))
    eq('[drop undo] a press puts the order back, and the button is Drop again', _f('undone'),
       ('Drop', True))
    eq('[drop undo] ...having asked the server for the Undo it was given, once',
       (_du.get('posted') or [])[:2],
       [['/api/delivered', None], ['/api/drop-undo', '{"id":"drop-1-1"}']])
    eq('[drop undo] an Undo the server refuses leaves the drop standing: nothing held, no button',
       (_du.get('refused') or {}).get('shown'), False)
    eq('[drop undo] ...and the Undo goes by itself when its seconds are up',
       (_f('short'), (_du.get('after') or {}).get('shown')), (('↶ Undo', True), False))
    # The shift on the phone (shift.html, 22 Oct).
    for _vw in (390, 360, 800, 480):
        _sp = got.get('shiftPage_%d' % _vw) or {}
        eq('[shift page] %d: every section drawn, an order each, a Pinning line each' % _vw,
           (_sp.get('sections'), _sp.get('orders'), _sp.get('pins')),
           (['night', 'totals', 'orders', 'pinning', 'summary'], 4, 4))
        ok_('[shift page] %d: no sideways scroll, nothing under 12px (%r)'
            % (_vw, _sp.get('small')),
            _sp and not _sp.get('wide') and (_sp.get('small') or 0) >= 12)
        # The parked pages' shared bar (pagebar.js): this suite's server runs
        # with no scanner, as the NucBox does, so ◂ Live and ⤳ Route are taken
        # off — they would open a blank panel — and the rest stay.
        eq('[shift page] %d: the shared bar, Offers, Map and Snaps each 44px or more, Live and '
           'Route taken off on a server with no scanner' % _vw,
           [(h, (px or 0) >= 44) for h, px in _sp.get('links') or []],
           [('live.html', False), ('live.html?route', False), ('journal.html', True),
            ('map.html', True), ('snaps.html', True)])
        _st = _sp.get('text') or ''
        ok_('[shift page] %d: the totals, card against actual, how each ended and the rate, in '
            'the report\'s words' % _vw,
            all(w in _st for w in ('rig on', 'left start', 'back at start', 'miles', 'moving',
                                   'stopped', '112.4', 'card', 'actual', 'GPS drop', 'expired',
                                   'not timed', 'Pinned: 2 of 3 orders with a record (67%)',
                                   'end pinned by server')))
        ok_('[shift page] %d: the night first, its net below nothing as -$13.20, never $-13.20' % _vw,
            'net $/hr -$13.20 after $0.67/mi' in _st and '$-' not in _st
            and '3 of them unreliable, pay in' in _st)
        eq('[shift page] %d: ...and it writes nothing' % _vw, _sp.get('writes'), [])
    _rr = got.get('roadRun_road') or {}
    _rn = got.get('roadRun_noRoad') or {}
    _mill, _psr = (34.010, -44.610), (33.900, -44.600)
    def _held(ls):
        return [l for l in ls or [] if 'mv-held-run' in l.get('cls', '')]
    eq('[road run] between offers the held order is drawn car -> pickup -> dropoff along '
       'the road from the live fix, not a straight pickup -> dropoff',
       [(l['cls'], l['pts']) for l in _held(_rr.get('idle'))],
       [('mv-held-run mv-road', _rr_road((33.9526, -44.5499), _mill, _psr))])
    eq('[road run] ...a fix 100 m on asks the router nothing new',
       _rr.get('nearRoutes'), _rr.get('idleRoutes'))
    ok_('[road run] ...a fix 330 m on asks again and starts the road there (%r)'
        % ([l['pts'][:1] for l in _held(_rr.get('far'))],),
        (_rr.get('farRoutes') or 0) > (_rr.get('idleRoutes') or 0)
        and [l['pts'] for l in _held(_rr.get('far'))]
        == [_rr_road((33.9556, -44.5499), _mill, _psr)])
    eq('[road run] ...and with the restaurant behind the car, a new leg: car -> dropoff along '
       'the road from where the car is now, 100 m on',
       [l['pts'] for l in _held(_rr.get('visited'))],
       [_rr_road((33.9565, -44.5499), _psr)])
    eq('[road run] with the router down the run is the straight car -> pickup -> dropoff',
       [(l['cls'], l['pts']) for l in _held(_rn.get('idle'))],
       [('mv-held-run', [[33.9526, -44.5499], list(_mill), list(_psr)])])
    eq('[road run] ...and a fix gone grey starts no run: pickup -> dropoff with no car',
       [(l['cls'], l['pts']) for l in _held(_rn.get('grey'))],
       [('mv-held-run', [list(_mill), list(_psr)])])
    # (ONE run, the cheaper of the two orderings, since the owner's word of
    # 22 Dec 2026 — each order's own from the car drew no route anyone can
    # drive: Mill St, then Belvan Rd (②), then Gorrel Springs (①) is the
    # shorter way round from the Square, MV.cheaperRun.)
    eq('[road run] ...and with two orders in the car the cheaper ordering, one straight '
       'run, starts at the live fix',
       [(l['cls'], l['pts']) for l in _held(_rn.get('two'))],
       [('mv-held-run mv-cheaper', [[33.9526, -44.5499], list(_mill), [33.980, -44.500],
                                    list(_psr)])])
    _job = [l for l in _rr.get('offer') or [] if 'mv-job' in l.get('cls', '')]
    _hr = _held(_rr.get('offer'))
    ok_('[road run] a screened card\'s own trip is drawn pickup -> dropoff along the road in '
        'teal, beside the held run in amber (%r, %r)'
        % ([(l['cls'], l['color']) for l in _job], [l['color'] for l in _hr]),
        len(_job) == 1 and _job[0]['cls'] == 'mv-job mv-road' and _job[0]['color'] == '#2dd4bf'
        and _job[0]['pts'] == _rr_road((34.020, -44.580), (33.980, -44.500))
        and _hr and all(l['color'] == '#f5a524' for l in _hr))
    ok_('[road run] ...and the key names both trips (%r)' % _rr.get('offerKey'),
        '━ yours' in (_rr.get('offerKey') or '') and '━ offer' in (_rr.get('offerKey') or ''))

    # The owner's snap of 24 Oct: a batched trip run through its dropoffs.
    _br = got.get('batchRun') or {}
    _brp = [[33.9526, -44.5499], [34.020, -44.620], [34.030, -44.580], [34.000, -44.560]]
    eq('[batch run] Map view runs the car -> the pickup -> the dropoff before the end the '
       'NucBox placed -> the end, along the road',
       [(l['cls'], l['pts']) for l in _br.get('runs') or []],
       [('mv-held-run mv-road', _rr_road(*[tuple(p) for p in _brp]))])
    ok_('[batch run] ...marks it D2 (its place on the planner) beside the end\'s D and the '
        'pickup\'s P (%r)' % _br.get('letters'),
        all(x in (_br.get('letters') or []) for x in ('D', 'D2', 'P'))
        and 'D1' not in (_br.get('letters') or []))
    ok_('[batch run] ...says the dropoff the NucBox does not hold is skipped (%r)'
        % _br.get('said'), 'route skips 1 dropoff, not found' in (_br.get('said') or ''))
    ok_('[batch run] ...searched each dropoff on the NucBox by its street (%r)' % _br.get('asked'),
        '77 Birch Ln' in (_br.get('asked') or []) and '4821 Kestrel Dr' in (_br.get('asked') or []))
    # ...but for the walk's own summary for a 📷 Snap (POST /api/mapwalk,
    # EXPERIMENTAL): kept in the rig's memory for the next snap's mapwalk.json
    # and read back by nothing that searches, pins or drops.
    eq('[batch run] ...and nothing about those dropoffs left the page: drawing only',
       [x for x in _br.get('sent') or [] if ('Kestrel' in x or 'Birch' in x)
        and '/api/mapwalk ' not in x], [])
    _bp = _br.get('passed') or {}
    eq('[drop passed] the car at D2\'s door, the pickup made, then 0.41 mi on: D2 is off the '
       'run, car -> the end along the road',
       [(l['cls'], l['pts']) for l in _bp.get('runs') or []],
       [('mv-held-run mv-road', _rr_road((34.0360, -44.5800), (34.000, -44.560)))])
    ok_('[drop passed] ...and marked done, "D2 ✓", beside the end\'s D (%r)'
        % _bp.get('letters'),
        any('D2 ✓' in x for x in _bp.get('letters') or [])
        and 'D' in (_bp.get('letters') or []))

    eq('[carry two] Map view pins the two orders\' ends D1 and D2, and a pickup one '
       'order\'s card names P2', got.get('mapTwo'), ['D1', 'D2', 'P', 'P2'])
    _tu, _tk = got.get('mapTwoUnknown') or {}, got.get('mapTwoKnown') or {}
    # (The owner, 22 Dec 2026: the cheaper ordering drawn as ONE run, Mill St,
    # Belvan Rd, Gorrel Springs Rd — 0.57 mi against 2.62 — with the added
    # leg in its gap, Mill St -> Chipotle -> Belvan Rd; letters, no numbers,
    # and still no figure: drawing only, MV.drawnRoute.)
    eq('[carry two] Map view with no planner placing both ends: "order of stops unknown", '
       'the cheaper ordering drawn as one run with its added leg',
       (_tu.get('note'), sorted(map(tuple, _tu.get('runs') or [])), _tu.get('detour')),
       ('order of stops unknown — no figure', [('mv-held-run mv-cheaper', 4)], 2))
    eq('[carry two] Map view with one planner listing both orders: one run in its order '
       'and the figure through both',
       (_tk.get('note'), _tk.get('runs'), _tk.get('detour')),
       ('+0.6 mi incl. both orders — straight lines, not roads', [['mv-held-run', 4]], 2))
    eq('[add-on] Map view with three in the car, one trip: no figure through two of them, '
       'where the same card against ① and ② has one',
       ((got.get('mapThreePremise') or {}).get('note'), (got.get('mapThree') or {}).get('note')),
       ('+0.6 mi incl. both orders — straight lines, not roads',
        'order of stops unknown — no figure'))

    # --- the order in the car, on the card ---------------------------------
    hc = got.get('heldCard') or {}
    ok_('the in-car stage ran', bool(hc))
    if hc:
        _b = hc.get('between') or {}
        # Between offers, with an order in the car, the card names where it goes
        # next and by when — the planner's first pickup, its icon's letters off
        # the name — what it pays, and the GPS drop's state; and not WAITING
        # FOR AN OFFER over it.
        eq('the order in the car is named between offers',
           (_b.get('when'), _b.get('where'), _b.get('label')),
           ('Pickup by 5:46', 'Burger Barn', None))
        eq('...with what it pays and whether the GPS will put it down (%r)' % _b.get('line'),
           _b.get('line'), '$28.08 in car · ● armed')
        _vi = hc.get('visited') or {}
        eq('[pickup visit] after the visit the next stop is the dropoff',
           (_vi.get('when'), _vi.get('where'), _vi.get('line')),
           ('Dropoff by 6:25', '4821 Kestrel Dr', '$28.08 in car · ● armed'))
        eq('...and why not, said in a few words when the server refuses the pin',
           (hc.get('refused') or {}).get('line'), '$28.08 in car · no house no.')
        eq('[place] an end the server pinned by its place is armed, and says so',
           (hc.get('byPlace') or {}).get('line'), '$28.08 in car · ● armed by place')
        eq('[street arm] an end the server armed by the short street says so',
           (hc.get('byStreet') or {}).get('line'), '$28.08 in car · ● armed by street')
        eq('[place] ...and a place refused too, in a few words',
           (hc.get('noPlace') or {}).get('line'), '$28.08 in car · no door/place')
        eq('[no door] ...and the street found, not that door, apart from no house number printed',
           (hc.get('notDoor') or {}).get('line'), '$28.08 in car · not that door')
        eq('[no door] ...the door found past the reach said in two words, its miles left off',
           (hc.get('pastReach') or {}).get('line'), '$28.08 in car · past reach')
        eq('[no door] ...and nothing answered in the reach\'s box, as no such door',
           (hc.get('noSuchDoor') or {}).get('line'), '$28.08 in car · no such door')
        _a = hc.get('arrived') or {}
        eq('...and at the door, the dropoff is next, with the planner\'s time for it',
           (_a.get('when'), _a.get('where'), _a.get('line')),
           ('Dropoff by 6:25', '4821 Kestrel Dr', '$28.08 in car · at door'))
        # With nothing held the card says what it said.
        eq('...and with nothing held the card still waits for an offer',
           ((hc.get('empty') or {}).get('label'), (hc.get('empty') or {}).get('when'),
            (hc.get('empty') or {}).get('line')),
           ('WAITING FOR AN OFFER', None, None))
        eq('...and again once the order is down',
           ((hc.get('gone') or {}).get('label'), (hc.get('gone') or {}).get('when'),
            (hc.get('gone') or {}).get('line'), (hc.get('gone') or {}).get('detail')),
           ('WAITING FOR AN OFFER', None, None, None))
        # With an offer up: one line, under the card, the pay and the GPS state
        # whole, and the card's own verdict back where it was.
        _o = hc.get('offerUp') or {}
        eq('...and in one line while an offer is up',
           (_o.get('detail'), _o.get('detailRows'), _o.get('when'), _o.get('line')),
           ('· In car $28.08 · ▸ Burger Barn · ● armed', 1, None, None))
        eq('...the pay and the GPS state whole on the glass',
           (_o.get('detailPay'), _o.get('detailGps')), ('· In car $28.08', '· ● armed'))
        eq('...under the offer\'s own verdict', _o.get('label'), 'PASS')
        # A batched trip (server.js batchDrops): "2 drops" beside the pay, in
        # the line under an offer and in the one between offers.
        eq('[batch] a batched trip says its doors: at the head of the stop under an offer, '
           'beside the pay between offers',
           ((hc.get('batchUp') or {}).get('detail'),
            (hc.get('batchBetween') or {}).get('line')),
           ('· In car $28.08 · ▸ 2 drops, Burger Barn · ● armed',
            '$28.08 in car · 2 drops · ● armed'))
        eq('[batch] ...and beside the pay on the line under READING THE SCREEN',
           ((hc.get('batchReading') or {}).get('label'), (hc.get('batchReading') or {}).get('line')),
           ('READING THE SCREEN', 'In car $28.08 · 2 drops · ▸ Burger Barn · ● armed'))
        eq('[batch] ...and a count of one says nothing of drops',
           (hc.get('oneDrop') or {}).get('line'), '$28.08 in car · ● armed')
        eq('[in car list] under an offer a tap on the card\'s in-car line opens the offers '
           'page too', hc.get('detailTap'), ['journal.html#incar'])
        no_('...in place of the read diagnostics', _o.get('diagShown'))
        # Took names the last offer on record after its card has gone. With
        # the age, the driver can tell it is not the card they just screened.
        eq('a Took for a card no longer on the phone says its age',
           ((hc.get('tookGoneNow') or {}).get('took'),
            (hc.get('tookGoneMid') or {}).get('took')),
           ('Took $5.00? just now', 'Took $5.00? 1m ago'))
        # ...and two minutes after its card went, the question is put more
        # quietly (the panel audit's tenth finding): no "?", faded, the age
        # kept, still a button on a bar of the same controls — never gone and
        # never marked (Settled: silence is never read as an accept).
        _tl = hc.get('tookGoneLater') or {}
        _tm = hc.get('tookGoneMid') or {}
        eq('[took fades] two minutes on, no "?" and the age kept',
           (_tl.get('took'), _tl.get('tookOld')), ('Took $5.00 2m ago', True))
        eq('[took fades] ...not before two minutes, nor while its card is up',
           (_tm.get('tookOld'), (hc.get('tookUp') or {}).get('tookOld')), (False, False))
        ok_('[took fades] ...still on the glass and one press to record (%r)' % _tl.get('took'),
            _tl.get('tookPressable'))
        eq('[took fades] ...on a bar of as many controls as before (%r, %r)'
           % (_tm.get('bar'), _tl.get('bar')), _tl.get('bar'), _tm.get('bar'))
        eq('...and no age while its card is up',
           (hc.get('tookUp') or {}).get('took'), 'Took $5.00?')

    # --- driving: the card at a glance while the car moves -------------------
    #
    # gps.py's `driving` on the beat's fix: with an offer up, the whole card,
    # as parked (the owner's decision of 17 Oct 2026, "it is better to have
    # the full info presented") — the minutes, the miles, $/mi, the working,
    # both ends on a line each, the pair line, every notice, the in-car line,
    # at the parked sizes — with only the read diagnostics and the route
    # link put away. Between offers the driving form: the order in the car
    # larger, its stops put away, a tap for them for ten seconds. The
    # picture's column does not move.
    dv = got.get('driving') or {}
    ok_('the driving form was measured', bool(dv.get('moving')))
    if dv.get('moving'):
        _p, _m = dv.get('parked') or {}, dv['moving']
        _sh = lambda m, *ks: tuple(bool((m.get(k) or {}).get('shown')) for k in ks)
        _px = lambda m, k: (m.get(k) or {}).get('px') or 0
        # What an offer is decided on, by the owner's list: every figure,
        # both ends, the pair line's range, the card line, the in-car line
        # and the reading's age. The first four are any offer's.
        _DECIDE = ('minutes', 'miles', 'perMile', 'places', 'range', 'way', 'held', 'age')
        _SIZES = ('label', 'rate', 'pay', 'minutes', 'miles', 'perMile', 'range', 'held', 'way')
        _a, _am = dv.get('alone') or {}, dv.get('aloneMoving') or {}
        eq('parked, the card is the whole card',
           (_p.get('driving'), _p.get('moving'), _sh(_p, *_DECIDE), _sh(_p, 'route', 'working'),
            len(_p.get('chips') or []), _sh(_a, 'diag'), _p.get('placesRows')),
           (False, False, (True,) * len(_DECIDE), (True, True), 2, (False,), 1))
        eq('moving with an offer up: the whole card, not the driving form — every figure, '
           'the ends, the pair line, the card line and the in-car line',
           (_m.get('moving'), _m.get('driving'), _sh(_m, *_DECIDE),
            _am.get('moving'), _am.get('driving'), _sh(_am, *_DECIDE[:4])),
           (True, False, (True,) * len(_DECIDE), True, False, (True,) * 4))
        eq('...at the parked sizes, none smaller (%s)'
           % ', '.join('%s %s→%s' % (k, _px(_p, k), _px(_m, k)) for k in _SIZES),
           [k for k in _SIZES if abs(_px(_m, k) - _px(_p, k)) > 0.05], [])
        eq('...every notice, as parked, no "+N more" (%r)' % (_m.get('chips'),),
           (_m.get('chips'), len(_m.get('chips') or [])), (_p.get('chips'), 2))
        eq('...both ends on a line each, saying what parked said on one (%r)'
           % (_m.get('placesText'),),
           (_m.get('placesRows'), _m.get('placesWhole'), _m.get('placesText')),
           (2, True, _p.get('placesText')))
        eq('...the card line saying what it said parked (%r)' % (_m.get('wayText'),),
           (_m.get('wayText') == _p.get('wayText'),
            (_m.get('wayText') or '').startswith("CAN'T TELL · NUCBOX DOWN")),
           (True, True))
        # ...and at 800x480, below the rig's own panel, the working with
        # them: the sum from the figures to the headline (test_layout holds
        # it kept at 1024x600).
        # (The read diagnostics are off the line parked too, on the "…" sheet
        # since Nov 2026: `diag` is False either way.)
        eq('...and only the route link and (below 1024x600) the working put away, the age kept',
           (_sh(_m, 'route', 'working'), _sh(_am, 'diag', 'age', 'working')),
           ((False, False), (False, True, False)))
        eq('...and the picture beside it where it was', _m.get('view'), _p.get('view'))
        _t, _tb = dv.get('tapped') or {}, dv.get('tappedBack') or {}
        eq('a tap on a notice while moving with an offer up is its sentence, as parked — '
           'no peek takes it — and a second tap the chips',
           (_t.get('moving'), _t.get('driving'), _t.get('warnOpen'), _sh(_t, *_DECIDE),
            _tb.get('warnOpen'), _tb.get('chips')),
           (True, False, True, (True,) * len(_DECIDE), False, _p.get('chips')))
        _b, _bs = dv.get('between') or {}, dv.get('betweenStopped') or {}
        _og, _ob = dv.get('offerGone') or {}, dv.get('offerBack') or {}
        eq('...and between offers, the driving form: where the order in the car goes next '
           'and its line, larger, its stops back once the car stops',
           (_b.get('driving'), _b.get('moving'), _sh(_b, 'heldNext', 'heldLine', 'stops'),
            _px(_b, 'heldLine') > _px(_bs, 'heldLine'), _bs.get('driving'),
            _sh(_bs, 'heldNext', 'heldLine', 'stops')),
           (True, False, (True, True, False), True, False, (True, True, True)))
        eq('the form changes in the frame the card does: the driving form as the offer goes, '
           'the whole card as one lands',
           (_og.get('driving'), _og.get('moving'), _ob.get('driving'), _ob.get('moving'),
            _sh(_ob, *_DECIDE[:4])),
           (True, False, False, True, (True,) * 4))
        _bm, _um = dv.get('blindMoving') or {}, dv.get('unionMoving') or {}
        eq('...and a blind rig with an offer on record is no offer on the card: the driving '
           'form, as render draws it',
           (_bm.get('driving'), _bm.get('moving'), _sh(_bm, 'minutes', 'places')),
           (True, False, (False, False)))
        eq('...the ends exactly as parked words them, the arrow at the head of the second '
           '(%r), and three places, the frames\' union, on the one line parked gives them'
           % (_m.get('placesText'),),
           (_p.get('placesText'), _m.get('placesText'), _um.get('moving'), _um.get('placesRows'),
            _um.get('placesText')),
           ('Vosk Pkwy NW, Ivyhame → Belvan Rd, Harrowen',) * 2
           + (True, 1, 'Vosk Pkwy NW, Ivyhame → Tallett Pkwy NW, Tellmoor → Belvan Rd, Harrowen'))
        eq('between offers a tap shows the stops for 10 s while moving',
           [(dv.get(k) or {}).get('driving') for k in ('peek', 'peek9', 'peek10')]
           + [(dv.get(k) or {}).get('moving') for k in ('peek', 'peek10')]
           + [_sh(dv.get('peek') or {}, 'stops'), _sh(dv.get('peek10') or {}, 'stops')],
           [False, False, True, False, False, (True,), (False,)])
        _lt = dv.get('lineTap') or {}
        eq('[in car list] driving between offers, a tap on the in-car line is the peek and '
           'goes nowhere (%r)' % (_lt,),
           (_lt.get('drivingAt'), _lt.get('lineShown'), _lt.get('peeked'),
            _lt.get('stayed') == _lt.get('before')), (True, True, True, True))
        eq('[in car list] the in-car line ends in a "›", so it reads as the way to a page',
           _lt.get('mark'), ['"\u203a"', True])
        ok_('[in car list] ...and a tap on the peeked card\'s in-car line opens the offers '
            'page at its In car list (%r)' % (_lt.get('after'),),
            (_lt.get('after') or '').endswith('/journal.html#incar'))
        _s = dv.get('stopped') or {}
        _form = lambda m: {k: v for k, v in m.items() if k != 'view'}
        # Not moving, and the card as it was parked: the last alone could
        # pass against a parked card that never left the moving state.
        eq('stopped: the card as it was parked',
           (_s.get('moving'), _s.get('driving'), _form(_s)),
           (False, False, _form(_p)))
        eq('a fix gps.py lets go is never moving: a refused one past its hold, one '
           'from a scanner that does not say how long its hold has left, none',
           [(dv.get(k) or {}).get('moving') for k in ('refused', 'unsaid', 'noFix')],
           [False, False, False])
        eq('a refused fix mid-drive keeps the page moving too, while gps.py holds it',
           (dv.get('held') or {}).get('moving'), True)
        # The beat says 9.6 s of the hold and 19.6 s of the fix; the page went
        # by the second, and held a quiet rig's driving form to about 20 s.
        eq('...with the beats stopped, the page stops moving after the hold, '
           'not the fix\'s freshFor (moving 1.1 s and 9.0 s after the last beat, '
           'parked at 10.7 s with 8.9 s of freshFor left)',
           [(dv.get(k) or {}).get('moving') for k in ('fresh', 'inHold', 'outrun')],
           [True, True, False])

    # --- marking an offer as taken, from the driving screen --------------
    idle = got.get('tookIdle') or {}
    offered = got.get('tookOffered') or {}
    gone = got.get('tookAfterCard') or {}
    marked = got.get('tookMarked') or {}
    undone = got.get('tookUndone') or {}
    nxt = got.get('tookNext') or {}
    posted = got.get('tookPosted') or []

    # --- the offer on record after a reconnect ----------------------------
    rc = got.get('reconnect') or {}
    ok_('the button names the card on record at load (%r)'
        % (rc.get('atLoad') or {}).get('text'),
        '9.80' in ((rc.get('atLoad') or {}).get('text') or ''))
    ok_('...and after a reconnect, the card recorded while the stream was down, '
        'not the one before it (%r)' % (rc.get('after') or {}).get('text'),
        '14.20' in ((rc.get('after') or {}).get('text') or '')
        and '9.80' not in ((rc.get('after') or {}).get('text') or ''))
    eq('...and the status row is asked to catch up on that card, as after the '
       'stream\'s own new card (shiftSoon)', rc.get('shiftSoon'), True)
    eq('...marked here, a reconnect over the same card keeps the mark',
       [rc.get('pressed'), (rc.get('marked') or {}).get('pressed'),
        (rc.get('sameCard') or {}).get('pressed'),
        '14.20' in ((rc.get('sameCard') or {}).get('text') or '')],
       [True, 'true', 'true', True])

    # --- a connection that opens and never closes ------------------------
    #
    # The failure this page is bolted into a car for. `fetch` has no timeout of
    # its own, so a socket that is accepted and never answered on leaves the
    # promise pending for ever — and every control on the bar cleared its busy
    # flag in the `.then()` after the fetch. One press on a bad connection and
    # the button sat at "…", disabled, for the rest of the shift.
    hung = got.get('hung') or {}
    ok_('the bar was pressed against a connection that never answers',
        bool(hung.get('pressed')))
    if hung.get('pressed'):
        pressed, after = hung['pressed'], hung.get('after') or {}
        # Each control in turn, because they have five different busy states
        # and four different ways of showing one.
        ok_('pressing Took while nothing answers puts it to work',
            pressed['took']['text'] == '…' or pressed['took']['off'])
        ok_('...and it comes back rather than sitting there for the shift',
            after.get('took', {}).get('text') != '…')
        ok_('...saying the record was not made (%r)'
            % (after.get('took', {}).get('text'),),
            'not saved' in (after.get('took', {}).get('text') or '').lower())

        eq('pressing Drop while nothing answers puts it to work',
           pressed['drop']['text'], '…')
        ok_('...and it comes back', after.get('drop', {}).get('text') != '…')
        ok_('...saying the order is still in the car',
            'failed' in (after.get('drop', {}).get('text') or '').lower())

        # ⌖ Dropoff is the slowest: its own thirteen-second window starts only
        # once the fetch settles, and under this fault it never did.
        # ⌖ Dropoff says its busy state in the label rather than by disabling —
        # the bar is a grid of equal columns and there is no width for a second
        # word, so "reading…" IS the disabled state. Asked about `disabled`
        # instead, this check passed over a button stuck at "⌖ reading…" for
        # the rest of the shift.
        eq('pressing Dropoff while nothing answers puts it to work',
           pressed['dest']['text'], '⌖ reading…')
        eq('...and it offers itself again afterwards',
           after.get('dest', {}).get('text'), '⌖ Scan')

        if hung.get('drew'):
            eq('sending a crop box while nothing answers puts it to work',
               pressed['crop']['off'], True)
            ok_('...and the button is offered again, so the box can be re-sent',
                not after.get('crop', {}).get('off'))

    ok_('the mark control was measured', bool(offered))
    if offered:
        # Pressable at all — the property the timeout above turns from a stall
        # into a result.
        ok_('the control can actually be pressed', got.get('tookClicked'))
        ok_('...and pressed again to take it back off',
            got.get('tookClickedAgain'))
        # Nothing to mark before the scanner has written anything.
        ok_('there is nothing to mark before an offer is recorded', idle.get('hidden'))
        ok_('an offer on the record offers itself', not offered.get('hidden'))
        # Named, because the driver will be looking at it after the card has
        # gone and cannot otherwise tell which offer they are about to mark.
        ok_('...and says which offer', '8.04' in (offered.get('text') or ''))
        ok_('...as a question, not an instruction to the phone',
            (offered.get('text') or '').endswith('?'))

        # The case the whole design turns on: the driver accepts on the phone,
        # the card is replaced, the verdict clears — and the offer is still
        # markable, still named.
        ok_('the offer is still markable once the card has gone',
            not gone.get('hidden'))
        ok_('...and still named', '8.04' in (gone.get('text') or ''))

        ok_('marking says so', (marked.get('text') or '').startswith('\u2713'))
        eq('...to assistive tech as well', marked.get('pressed'), 'true')

        # ...and the two controls for the order that is now in the car appear
        # ON THE MARK, which is the only moment they are any use.
        #
        # The driver accepts on the phone, the card goes, they press "Took" \u2014
        # and the destination is on the phone RIGHT NOW. No reading is coming,
        # because there is no card to read. The panel used to learn about a
        # held order only from a reading, so \u2316 Dropoff stayed hidden until the
        # NEXT offer card arrived; by then the phone shows that card, and the
        # button reads the wrong screen. The one feature built for the 18% of
        # cards that name no address could not be reached on its own path.
        dest_now = got.get('destAfterMark') or {}
        drop_now = got.get('dropAfterMark') or {}
        ok_('the destination button appears the moment the offer is marked',
            dest_now.get('shown'))
        ok_('...saying what it reads', 'Scan' in (dest_now.get('text') or ''))
        ok_('...and so does the one that puts the order down',
            drop_now.get('shown'))

        # ...and once a destination is read, the control stays a control.
        scanned = got.get('destAfterScan') or {}
        ok_('the button still says what pressing it does after a scan',
            'Scan' in (scanned.get('text') or ''))
        ok_('...rather than becoming the address it read',
            '1234' not in (scanned.get('text') or ''))
        ok_('...unclipped on the panel the rig actually uses',
            not scanned.get('clipped'))
        # The answer is said in colour, because the bar has no width to give.
        ok_('...marked as answered', scanned.get('done'))
        # ...and out loud, because a colour is the only thing that changed.
        ok_('...and said to a screen reader, which cannot see a colour',
            '1234 Daffodil Ln' in (scanned.get('label') or ''))
        ok_('...with the address still readable on the control',
            '1234 Daffodil Ln' in (scanned.get('title') or ''))
        ok_('...and the panel still fits', scanned.get('fits'))

        # ...and the NEXT card does not inherit that answer.
        #
        # The button carried the previous job's address onto a card the driver
        # had just been shown — green, reading "press again to read it afresh",
        # about a job they had declined. And the amber "this one needs a press"
        # state is gated on there being no address, so the new card, which
        # refuses a destination of its own, stopped asking for one: accept it
        # and every stack verdict for that delivery reads ENDS ?, with the one
        # control that would fix it claiming the answer was already in.
        # ...while a re-reading of the SAME card keeps it. Clearing on a new
        # card is one line away from clearing on every message, and that
        # version passes every check above: the driver presses, the card is
        # read again a second later, and the button forgets.
        same = got.get('destSameCard') or {}
        ok_('a re-reading of the same card keeps the destination (%r)'
            % (same.get('title') or '')[:70], same.get('done'))
        ok_('...and still names it', '1234 Daffodil Ln' in (same.get('title') or ''))

        nextDest = got.get('destNextCard') or {}
        no_('a new card does not inherit the last one destination (%r)'
            % (nextDest.get('title') or '')[:70], nextDest.get('done'))
        no_('...nor names it to a screen reader',
            '1234 Daffodil Ln' in (nextDest.get('label') or ''))
        no_('...nor on the control itself',
            '1234 Daffodil Ln' in (nextDest.get('title') or ''))

        # A mark belongs to an offer, not to the button. This is asked while
        # the previous offer is still marked: a tick carried onto the next card
        # tells the driver they recorded something they did not.
        eq('the next offer starts unmarked', nxt.get('pressed'), 'false')
        ok_('...and shows no tick', not (nxt.get('text') or '').startswith('\u2713'))
        ok_('...and is named after itself', '12.45' in (nxt.get('text') or ''))
        ok_('...and can be marked in its own right',
            (got.get('tookNextMarked') or {}).get('pressed') == 'true')

        ok_('pressing again takes it back off',
            (undone.get('text') or '').endswith('?'))

        # By id every time, and each mark against the offer that was on record
        # when it was pressed. Marking by pay-and-minutes would be a rule
        # catching every offer paying that to the cent.
        # The third is the press that takes the tick back, and it says so with
        # `null`. `false` is a PASS now — the offers page's Passed, which the
        # advice reads as a card known not to have been taken — and "that was
        # wrong", pressed at the wheel, is not that. Asked with 'absent' as
        # the default so a note with no `accepted` at all cannot pass as null.
        eq('...and every note names one offer by id, in order',
           [{'id': n.get('id'), 'accepted': n.get('accepted', 'absent')} for n in posted],
           [{'id': 'o1', 'accepted': True},
            {'id': 'o2', 'accepted': True},
            {'id': 'o2', 'accepted': None}])
        # ...and says it came from the panel, which is one of the three places
        # server.js will take a mark from and the only one in a moving car.
        eq('...each saying it was pressed on the panel',
           [n.get('via') for n in posted], ['panel', 'panel', 'panel'])
        # ...and carries the offer it names, so a server that has restarted
        # and forgotten the offer can still put the order in the car.
        eq('...each carrying the offer it names',
           [(n.get('offer') or {}).get('id') for n in posted], ['o1', 'o2', 'o2'])

        # It has to be usable in a moving car and must not break the panel.
        for name, slot in (('offered', offered), ('marked', marked)):
            ok_('the control is a real target when %s (%dx%d)'
                % (name, slot.get('w') or 0, slot.get('h') or 0),
                (slot.get('w') or 0) >= 80 and (slot.get('h') or 0) >= 44)
            ok_('...with nothing clipped off it when %s' % name,
                not slot.get('clipped'))
            ok_('...and the panel still fits when %s' % name, slot.get('fits'))

    # --- both jobs at once, on the glass ---------------------------------
    #
    # This line had no browser check at all. It shipped as one nowrap,
    # ellipsised string with the map link appended as a child, and both of the
    # things it alone can say sat at the END of that string: the geography
    # words went first, leaving amber that also means "the range straddles your
    # target", and the link — the one thing on this panel a driver is meant to
    # press — was laid out 235px outside its own box at 480x320, where
    # elementFromPoint found nothing at all.
    for panel in ('800x480', '480x320'):
        row = got.get('stack ' + panel) or {}
        ok_('%s: the stacked figure is shown' % panel, row.get('shown'))
        if not row.get('shown'):
            continue
        ok_('%s: ...and the row itself is not clipped' % panel,
            not row.get('rowClipped'))
        ok_('%s: ...and sits inside the verdict, not over its edge' % panel,
            row.get('inVerdict'))
        # ...without the verdict paying for it out of the other end. A pair is
        # the tallest this card gets, and what does not fit is centred, so
        # anything that buys room for the stack line by leaving the column
        # taller than its box pushes the headline and the word above it off the
        # top of the glass instead. Both halves, or neither is a check.
        ok_('%s: ...with the headline and the word above it still on the glass'
            % panel, row.get('onGlass'))
        # The priority has to be REAL, not just declared: the arithmetic's words
        # are the half that gives way, and if they are not being cut here then the
        # two checks below are passing on a row with room to spare and would say
        # nothing about what happens when there is none.
        ok_('%s: ...with the arithmetic the part that gives way' % panel,
            row.get('sumEllipsised'))
        ends = row.get('ends') or {}
        ok_('%s: where the pair ends survives whole' % panel,
            ends.get('inside'))
        ok_('%s: ...and can be read, not just measured' % panel,
            ends.get('reachable'))
        eq('%s: ...saying which' % panel, ends.get('text'), 'ENDS ELSEWHERE')
        # ...and it goes when the order does, which is the rule server.js's
        # `withStack` states: no hold, no pair line. The page had three places
        # that cleared this row and a one-second tick that put it straight back
        # from the stored reading, so a driver who pressed Drop got the pair
        # rate for a job they no longer had, under the verdict, next to a Drop
        # button that had already gone. Measured a full tick after the press,
        # because the press itself clears it — the fault is the repaint.
        # The one control on this bar that could not report its own failure.
        # A press that found no address produced no message at all from the
        # rig, so the page's timer put the button back exactly as it was and
        # the driver could not tell a failure from a success. Answered from the
        # rig now, because a read that started inside the window can land six
        # seconds after it shuts and a page giving up on its own clock would
        # print "not read" and then be corrected by a green address.
        de = got.get('destEmpty ' + panel) or {}
        eq('%s: the dropoff button says it is reading while it is' % panel,
           de.get('whilePressed'), '⌖ reading…')
        eq('%s: ...and says so when the window closed with nothing on it' % panel,
           de.get('label'), '⌖ not read')
        ok_('%s: ...in the same colour every other failure on this bar uses'
            % panel, de.get('failed'))
        no_('%s: ...not the colour that means an address was read' % panel,
            de.get('done'))
        # Two states on one button is one too many at 74px in a moving car,
        # and the failure is the newer news.
        no_('%s: ...and not still asking to be pressed in amber' % panel,
            de.get('wanted'))
        ok_('%s: ...saying what to do about it (%r)'
            % (panel, (de.get('title') or '')[:48]),
            'press again' in (de.get('title') or '').lower())
        # A failure that outlived the thing that failed would be worse than
        # not saying it.
        _after = de.get('after') or {}
        no_('%s: an address arriving afterwards clears the failure' % panel,
            _after.get('failed'))
        ok_('%s: ...and turns the button green instead' % panel,
            _after.get('done'))
        # An unprompted empty read answers no question anybody asked.
        no_('%s: an unprompted empty read paints no failure' % panel,
            de.get('unprompted'))
        # ...and the same state WITHOUT a failure does ask to be pressed, which
        # is what makes "not still asking in amber" a check rather than a
        # sentence about a button that was never going to ask anyway.
        ok_('%s: the same state without a failure does ask to be pressed' % panel,
            de.get('wantedWhenNotFailed'))
        # ...and it was asking BEFORE the press, which is what makes the amber
        # check above about the failure rather than about a button that had no
        # reason to ask.
        ok_('%s: ...and was asking before the press that failed' % panel,
            de.get('wantedBefore'))
        # A press the order refused because the phone showed the restaurant:
        # said on the button, never green, never the town it read, and the
        # end the order kept on the title. See destStore in live.html.
        _ds = got.get('destStore ' + panel) or {}
        _dr = _ds.get('refused') or {}
        eq('%s: a press refused at the restaurant says so on ⌖ and is not green'
           % panel, (_dr.get('label'), _dr.get('done'), _dr.get('failed')),
           ('⌖ a pickup', False, False))
        ok_('%s: ...and its title and spoken label name the end the order kept (%r)'
            % (panel, _dr.get('title', '')[:60]),
            all('kept 283 Quillon St NW, Pyrnel' in (_dr.get(k) or '')
                and 'Restaurant screen' in (_dr.get(k) or '')
                and 'GA 90666' not in (_dr.get(k) or '') for k in ('title', 'aria')))
        _da = _ds.get('after') or {}
        eq('%s: ...and the customer\'s door arriving after it takes its place, green as ever'
           % panel, (_da.get('label'), _da.get('done'),
                     'Read as: 61 Haddlecombe Ln, Pyrnel' in (_da.get('title') or '')),
           ('⌖ Scan', True, True))

        held = got.get('held ' + panel) or {}
        ok_('%s: the pair line is up while the order is held' % panel,
            held.get('shown'))
        eq('%s: ...and gone a tick after the order is put down' % panel,
           held.get('afterDropAndATick'), False)

        ha = got.get('heldAgain ' + panel) or {}
        eq('%s: the held order\'s own card come back reads as taken, in the car' % panel,
           (ha.get('text'), ha.get('on')), ('✓ Took $9.50 in car', True))
        ok_('%s: ...with a note that it is not a new offer (%r)' % (panel, ha.get('warn')),
            'not a new offer' in (ha.get('warn') or ''))
        eq('%s: ...and pressing Took on it records nothing' % panel,
           (ha.get('marks'), (ha.get('afterPress') or {}).get('text')),
           (0, '✓ Took $9.50 in car'))
        eq('%s: ...while with nothing held the same card is an offer to tick' % panel,
           ((ha.get('unheld') or {}).get('text'), (ha.get('unheld') or {}).get('on')),
           ('Took $9.50?', False))

        link = row.get('link') or {}
        ok_('%s: the route link is inside its own box' % panel,
            link.get('inside'))
        ok_('%s: ...and can actually be pressed' % panel, link.get('reachable'))
        ok_('%s: ...and the panel still fits' % panel, row.get('fits'))

        # A notice longer than any card writes today. The verdict is a centred
        # column, so prose it cannot hold does not overflow downwards where it
        # would be noticed — it slides the headline and the word above it off
        # the top of the card. The notice is the item that has to give, and on
        # the 3.5" hat what it gives has to still be reachable.
        long_ = got.get('longnote ' + panel) or {}
        eq('%s: a notice too long for the card does not push the verdict out '
           'of it' % panel, long_.get('over'), [])
        ok_('%s: ...and the panel still fits' % panel, long_.get('fits'))
        if panel == '480x320':
            ok_('%s: ...with the part that did not fit scrollable, not '
                'deleted (%spx of it)' % (panel, long_.get('cut')),
                long_.get('scrolls'))

        # A pair that loses money. Every other money figure on this page puts
        # the minus in front of the dollar, because "$-16" is a dash at a
        # glance; this row did not, and its range separator was an en dash,
        # which between two negatives is not a range but a smear.
        losing = (got.get('losing ' + panel) or {}).get('text') or ''
        ok_('%s: a losing pair is written down at all (%r)' % (panel, losing[:48]),
            '/hr' in losing)
        ok_('%s: ...with the minus in front of the dollar, not inside it'
            % panel, '$-' not in losing)
        ok_('%s: ...and it does say the pair loses money' % panel,
            '-$' in losing)
        ends_seen = [float(m.replace('$', ''))
                     for m in re.findall(r'-?\$\d+', losing)]
        ok_('%s: ...as a range of two ends (%r)' % (panel, ends_seen),
            len(ends_seen) == 2)
        if len(ends_seen) == 2:
            ok_('%s: ...the lower one first (%s then %s)'
                % (panel, ends_seen[0], ends_seen[1]),
                ends_seen[0] <= ends_seen[1])
        ok_('%s: ...with a separator that cannot be read as a sign' % panel,
            '\u2013-' not in losing)

        # A rate rounding up to 100 is "$100", five places, and a pair end
        # rounding to zero carries no minus (the stage of the same name).
        rnd = got.get('rounding ' + panel) or {}
        if panel == '800x480':
            eq('%s: 99.96/hr is "$100" at RATE_CHARS, not "$100.0" a step smaller'
               % panel, [rnd.get('rate'), rnd.get('chars')], ['$100', '5'])
            eq('%s: ...and a pair end of -$0.40 is "$0", never "-$0"' % panel,
               rnd.get('range'), '$0 to $12/hr')
        rnd = got.get('rounding 1024x600') or {}
        if panel == '800x480':
            eq('1024x600: the short pair range tests its ROUNDED ends: "$0\u201312/hr"',
               rnd.get('range'), '$0\u201312/hr')

        # The pair row carries no verdict colour. Its green was the blend of
        # the job in the car and the offer, so a PASS card drawn in against a
        # rich hold came out "take both" in green, 45 times on the real week.
        # Redefining it as "the offer's own rate clears target" would be the
        # headline restated \u2014 0 disagreements in 267 real pair lines \u2014 so the
        # colour is gone and the headline is the one place that answers.
        dil = got.get('dilutive ' + panel) or {}
        ok_('%s: a green-arithmetic pair under a PASS is drawn' % panel,
            dil.get('shown') and dil.get('verdict') == 'PASS')
        eq('%s: ...and the pair row takes no verdict state as a class (%r)'
           % (panel, dil.get('classes')),
           [c for c in (dil.get('classes') or []) if c in ('go', 'warn', 'no')],
           [])
        eq('%s: ...so it is in the muted colour, not green' % panel,
           dil.get('colour'), 'rgb(159, 179, 201)')
        els = got.get('elsewhere ' + panel) or {}
        ok_('%s: ENDS ELSEWHERE still marks the row (%r)'
            % (panel, els.get('classes')),
            'elsewhere' in (els.get('classes') or []))
        eq('%s: ...in its own colour' % panel,
           els.get('colour'), 'rgb(255, 206, 75)')

        # The other answer this line can give, which used to be no answer at
        # all: about half of real pairs print too little for the geography to
        # be decided, and the row said nothing and changed nothing.
        blind = got.get('unknown ' + panel) or {}
        eq('%s: a pair with nowhere named says so' % panel,
           blind.get('chip'), 'ENDS ?')
        eq('%s: ...whole, not truncated to a shape' % panel,
           blind.get('chipWhole'), 'ENDS ?')
        # Not one of the three verdict colours, for the reason .verdict.doubt is
        # not: this is a refusal, not a worse "near" or a softer "elsewhere".
        ok_('%s: ...in the colour that means the rig declined (%s)'
            % (panel, blind.get('chipColour')),
            blind.get('chipColour') == 'rgb(201, 182, 242)')
        # ...and the number the row exists for survives the chip taking width.
        ok_('%s: ...with the range still whole beside it (%r)'
            % (panel, blind.get('sumSeen')),
            '/hr' in (blind.get('sumSeen') or ''))
        ok_('%s: ...and the panel still fitting' % panel, blind.get('fits'))
        # The one actionable difference, on the control that acts on it. The
        # order in the car has no address, so every pair judged against it will
        # keep coming back ENDS ? until this button is pressed.
        ok_('%s: the dropoff button asks to be pressed (%r)'
            % (panel, blind.get('destClass')),
            'wanted' in (blind.get('destClass') or ''))
        # ...and not when pressing it would change nothing, which is what stops
        # it being a light that is always on.
        known = got.get('known-end ' + panel) or {}
        eq('%s: ...and still says the geography is unknown' % panel,
           known.get('chip'), 'ENDS ?')
        ok_('%s: ...but stops asking once that end is on record (%r)'
            % (panel, known.get('destClass')),
            'wanted' not in (known.get('destClass') or ''))

        # --- and the same button BEFORE the accept -----------------------
        #
        # "For doordash orders I need to tap the customer drop off location to
        # show the address when screening so it would be possible to search on
        # the map." The driver already reveals the address before deciding.
        # The rig was looking away: this button existed only once the job was
        # in the car, which is after the decision it would have informed.
        scr = got.get('screening ' + panel) or {}
        no_('%s: the dropoff button is there while screening' % panel,
            scr.get('hidden'))
        # Asking to be pressed, because the card SAID the address exists —
        # "Customer dropoff" is Uber declining to show it, not silence.
        ok_('%s: ...and asks to be pressed on a card that refused a '
            'destination (%r)' % (panel, scr.get('cls')),
            'wanted' in (scr.get('cls') or ''))
        # ...and says what it is for in words that fit the screening case, not
        # the held-order one. The two states share a button and share nothing
        # else: one is about a job in the car, the other about a card on screen.
        ok_('%s: ...and its title is about the card, not a held order (%r)'
            % (panel, (scr.get('title') or '')[:60]),
            'Customer dropoff' in (scr.get('title') or '')
            and 'carrying' not in (scr.get('title') or ''))

        # THE BAR. Adding one more button to a state that already had six is
        # what makes this a control question rather than a wiring one.
        bar = scr.get('bar') or {}
        eq('%s: ...and nothing on the bar is clipped by it (%r)'
           % (panel, bar.get('clipped')), bar.get('clipped'), [])
        no_('%s: ...nor pushed off the screen' % panel, bar.get('wide'))
        # Six is what the bar was measured to hold. The two that stand down
        # lead to pages read while parked; the rest are used moving.
        ok_('%s: ...with the bar no fuller than it fits (%d: %r)'
            % (panel, bar.get('count') or 0, bar.get('labels')),
            (bar.get('count') or 99) <= 6)

        # ...but not on a card the same panel is painting PASS. 400 of the 457
        # asks on the real week were on `no` cards and not one was ticked.
        # The button stays; only the ask goes.
        pas = got.get('screening-pass ' + panel) or {}
        no_('%s: a PASS card that refused a destination still offers the '
            'button' % panel, pas.get('hidden'))
        ok_('%s: ...but does not ask to be pressed on a card the panel says '
            'to pass (%r)' % (panel, pas.get('cls')),
            'wanted' not in (pas.get('cls') or ''))
        no_('%s: ...nor tells the driver it is needed' % panel,
            'Customer dropoff' in (pas.get('title') or ''))
        # ...and a go card does, behind a PASS reading, so the verdict it
        # follows is the card's own and not the last reading's.
        gone = got.get('screening-go ' + panel) or {}
        ok_('%s: a go card that refused a destination asks to be pressed (%r)'
            % (panel, gone.get('cls')), 'wanted' in (gone.get('cls') or ''))

        # A card the reader simply got nothing off is a different state. The
        # button still shows — reading the dropoff is still worth doing — but
        # it must not ask, because nothing on that card says an address is
        # there to be revealed. A light that is always on is not a signal.
        quiet = got.get('screening-quiet ' + panel) or {}
        no_('%s: a card that merely yielded no destination still offers the '
            'button' % panel, quiet.get('hidden'))
        ok_('%s: ...but does not ask to be pressed (%r)'
            % (panel, quiet.get('cls')),
            'wanted' not in (quiet.get('cls') or ''))

        # ...and a card that named where it goes offers nothing at all.
        ok_('%s: a card that named its destination hides the button' % panel,
            got.get('screening-known ' + panel) is True)

        # ...and neither does a card that has aged off the screen. The button
        # must not sit lit over a card the driver can no longer see.
        stale_card = got.get('screening-stale ' + panel) or {}
        ok_('%s: a card that aged off the screen takes the button with it'
            % panel, stale_card.get('hidden') is True)
        # ...and the bar goes back to holding the two parked links, which is
        # the other half of the same fact.
        # Shown, not any particular way of being shown. `inline-block` was
        # what this asserted and `flex` is what the bar actually uses — a
        # check that passes or fails on a value it has no opinion about.
        no_('%s: ...and the bar stops shedding the parked-use links' % panel,
            stale_card.get('parked') == 'none')

        # ...and the address above it, which is the other item in that column
        # with no minimum size. It drew 9px tall for a 15px font on the rig's
        # own panel, and 0px once the stack line grew — the address of the job,
        # on the one screen a driver looks at while deciding, at no height at
        # all. There is no such thing as most of a line.
        pl = row.get('places') or {}
        ok_('%s: the address is shown' % panel, pl.get('shown'))
        ok_('%s: ...at a full line, not squeezed to a sliver (%spx of %spx)'
            % (panel, pl.get('h'), pl.get('line')),
            (pl.get('h') or 0) >= (pl.get('line') or 99) * 0.9)

    # --- a rate the rig could not cost, and one that cannot be true ------
    #
    # The panel's whole job is a verdict, and these are the two states where a
    # plausible-looking one would be wrong. On the owner's own shift of 202
    # offers, 108 were rated with no running cost at all and 33 of the 35
    # ACCEPTs came out of that pool; five readings reached the panel as ACCEPT
    # at between $103 and $816 an hour.
    ceiling = got.get('ceiling') or {}
    ok_('the uncosted state was measured', bool(ceiling.get('label')))
    if ceiling.get('label'):
        # Never ACCEPT. It may clear the target or be nowhere near it, and the
        # rig cannot tell which — CLOSE CALL is the honest answer.
        # startswith, because the panel appends " ?" while a reading is still
        # unsettled and that suffix is its own true statement. The property
        # here is the word, and above all that the word is not ACCEPT.
        label = (ceiling['label'].get('text') or '').strip()
        ok_('a rate with no mileage off it is a close call (%r)' % label,
            label.startswith('CLOSE CALL'))
        ok_('...and never an accept', 'ACCEPT' not in label)
        ok_('...and the number is still shown, because it is still evidence',
            ceiling.get('rate', {}).get('shown'))
        # The chip says CEILING and why there is no mileage off; the
        # sentence, "Distance unreadable — rate is a ceiling.", is one tap
        # away. "Ceiling" was always the word that mattered (live.html), and
        # it is the word the chip leads with.
        ok_('...with a notice saying it is a ceiling (%r)'
            % ((ceiling.get('warn') or {}).get('text') or ''),
            'CEILING · miles unreadable' in ((ceiling.get('warn') or {}).get('text') or ''))
        ok_('...and the sentence one tap away',
            'rate is a ceiling' in ((ceiling.get('warn') or {}).get('title') or ''))
        ok_('...which is on the glass, not pushed off it',
            (ceiling.get('warn') or {}).get('shown'))

    impossible = got.get('impossible') or {}
    ok_('the impossible reading was measured', bool(impossible.get('label')))
    if impossible.get('label'):
        # $136 over ten minutes. Each figure is sane alone; the pair cannot be.
        # Naming the pair matters — telling the driver to check the payout
        # would send them to the wrong half of the card when the time is what
        # was misread.
        eq('a reading that cannot be true names the pair, not a side',
           (impossible['label'].get('text') or '').strip(), 'CHECK PAY AND TIME')
        eq('...and withholds the rate rather than printing $816/hr',
           (impossible.get('rate') or {}).get('text'), '--')
        ok_('...while the figures it was working from stay on screen',
            '136' in ((impossible.get('pay') or {}).get('text') or ''))

    # --- a loss, written so it reads as one ------------------------------
    #
    # live.html states the rule at line 615 — "-$10.60", not "$-10.6", because
    # a minus sign wedged between the dollar and the digits is a dash at a
    # glance — and honoured it in the headline, in `money`, and on the `earned`
    # figure. The working line under the headline had its own copy of the
    # formatter and did not, so a -$13.24/hr card printed "-$13.2" big and
    # "$-13.2" immediately below it. The shift line's median had the same slip.
    #
    # Reachable on an ordinary card: $2.50 over 12.4 miles at the $0.70 IRS
    # rate the README recommends.
    loss = got.get('loss') or {}
    ok_('the loss reading was measured', bool(loss))
    if loss:
        ok_('a rate below zero is shown as a loss in the headline (%r)'
            % (loss.get('rate') or '').strip(),
            (loss.get('rate') or '').strip().startswith('-$'))
        # The property, asked of the whole screen rather than of one element:
        # nowhere on the glass may a dollar sign be followed by a minus.
        _where = (loss.get('body') or '')
        _at = _where.find('$-')
        ok_('...and nowhere on the screen is a minus written after the dollar (%r)'
            % (_where[max(0, _at - 45):_at + 15] if _at >= 0 else ''),
            _at < 0)
        ok_('...while the figure itself is still there to read',
            '13.2' in (loss.get('body') or ''))

    # The kind where every figure is one the card printed. $18.40 is an
    # ordinary payout and five minutes an ordinary leg; the pair clears
    # SANE_RATE at the ten-minute floor, so nothing about the arithmetic can
    # refuse it. What is wrong is that the five minutes are the drive to the
    # rider and the card also said an hour and twenty-four for the trip —
    # $220.80/hr in green against a true $12.40.
    ut = got.get('untimed') or {}
    ok_('the untimed-leg reading was measured', bool(ut.get('label')))
    if ut.get('label'):
        label = (ut['label'].get('text') or '').strip()
        ok_('a reading missing most of its journey is never an accept (%r)' % label,
            'ACCEPT' not in label)
        ok_('...and points at the time, which is the half that is short',
            'TIME' in label)
        eq('...withholding the rate rather than printing $220.80/hr',
           (ut.get('rate') or {}).get('text'), '--')
        # The figures stay: the driver is holding the same card and is the one
        # who can see the leg the rig could not read.
        ok_('...while the payout it read stays on screen',
            '18.4' in ((ut.get('pay') or {}).get('text') or ''))
        ok_('...and the minutes it was going to divide by',
            '5' in ((ut.get('min') or {}).get('text') or ''))
        # The label has room for three words. A driver who reads only
        # "CHECK THE TIME" learns that a number looks odd, not that the rig is
        # holding a fraction of the job — so the reason goes where there is
        # room for it, with the size of the missing piece in it.
        # A refusal keeps its reason on the chip: NO RATE, and the 7.8 mi
        # leg nobody timed. The sentence that says it in full — "a leg this
        # reading could not time ... part of the trip, not all of it" — is
        # one tap away.
        warn = (ut.get('warn') or {}).get('text') or ''
        ok_('...saying in words what is missing (%r)' % warn[:70],
            'NO RATE · 7.8 mi untimed' in warn)
        ok_('...and how much of the journey that was, in the sentence one tap away',
            'could not time' in ((ut.get('warn') or {}).get('title') or '')
            and '7.8 mi' in ((ut.get('warn') or {}).get('title') or ''))
        ok_('...on the glass, not pushed off it', (ut.get('warn') or {}).get('shown'))

    # --- the panel at night -------------------------------------------------
    _n = got.get('night') or {}
    ok_('the panel at night was measured (%r)' % sorted(_n), len(_n) == 6)
    _ad = _n.get('afterDusk') or {}
    eq('after civil dusk at the fix the panel takes its night palette',
       (_ad.get('night'), _ad.get('bg')), (True, 'rgb(0, 0, 0)'))
    eq('...its card a shade darker and its greys dimmer',
       (_ad.get('card'), _ad.get('muted')), ('rgb(34, 46, 61)', 'rgb(142, 160, 180)'))
    ok_('...and the map\'s tiles darker under their filter (%r)' % _ad.get('filter'),
        'brightness(0.45)' in (_ad.get('filter') or ''))
    eq('...and the fix kept for after a reload, to two decimals',
       _ad.get('kept'), {'lat': 33.75, 'lon': -44.39})
    _af = _n.get('afternoon') or {}
    eq('in the afternoon at the same fix, the day palette and the day\'s tiles',
       (_af.get('night'), _af.get('bg'), 'brightness(0.6)' in (_af.get('filter') or '')),
       (False, 'rgb(11, 15, 20)', True))
    _cr = _n.get('crossing') or {}
    eq('dusk arriving with no message arriving still dims the panel (22:35, then 22:45 UTC)',
       (_cr.get('night'), (_cr.get('later') or {}).get('night')), (False, True))
    eq('with no fix on the beat, the last fix kept decides', (_n.get('lastFix') or {}).get('night'),
       True)
    eq('...and with none kept either, day', (_n.get('noFix') or {}).get('night'), False)
    eq('a clock still in 1970 is day, whatever the fix', (_n.get('clock1970') or {}).get('night'),
       False)

    # --- a map-view.js from before nightFor --------------------------------
    _om = got.get('oldMapView') or {}
    _omm = _om.get('missing') or {}
    eq('[old map-view.js] a reading lands as on any panel (%r)' % (_omm.get('fresh') or {}),
       ((_omm.get('fresh') or {}).get('verdict'), (_omm.get('fresh') or {}).get('age')),
       ('verdict no', 'now'))
    ok_('[old map-view.js] eighteen seconds of nothing: the card goes stale (%r)'
        % (_omm.get('quiet') or {}).get('verdict'),
        'stale' in ((_omm.get('quiet') or {}).get('verdict') or '').split())
    _omq = _omm.get('quiet') or {}
    ok_('[old map-view.js] ...the tick says how long it has been (%r)' % _omq,
        (_omq.get('conn') or '').startswith('nothing from the scanner for')
        and re.match(r'^(10|20)s ago$', _omq.get('age') or '')
        and _omq.get('dot') is False)
    ok_('[old map-view.js] ...and the next beat is read to the end, dot and all (%r)'
        % (_omm.get('back') or {}),
        (_omm.get('back') or {}).get('dot')
        and (_omm.get('back') or {}).get('conn') == 'scanner reading')
    eq('[old map-view.js] ...with nothing thrown, at boot or on a beat', _omm.get('errors'), [])
    _omt = _om.get('throws') or {}
    ok_('[a tick step that throws] the steps after it still run: the card goes stale and the '
        'row says the scanner went quiet (%r)' % (_omt.get('quiet') or {}),
        'stale' in ((_omt.get('quiet') or {}).get('verdict') or '').split()
        and ((_omt.get('quiet') or {}).get('conn') or '').startswith('nothing from the scanner for'))

    # --- the status row, short, and the rest behind "…" --------------------
    _sr = got.get('statusRow') or {}
    ok_('the short status row was measured', bool(_sr.get('moreMs')))
    _s = _sr.get('steady') or {}
    eq('the status row, steady, is the dot and the figures: no words for the '
       'connection (%r)' % _s.get('connText'),
       (_s.get('conn'), _s.get('connText'), _s.get('dot')), (False, 'scanner reading', True))
    eq('...how many were taken, what they came to and the median, nothing else',
       _s.get('shift'), '7 taken \u00b7 $86 \u00b7 $13/hr')
    eq('...with no separator in front of nothing', _s.get('sep'), 'none')
    ok_('..."…" on the row, not on the bar', _s.get('more'))
    eq('...and the bar as it was', _s.get('bar'), 4)
    _o = _sr.get('open') or {}
    # The connection is words, not a link: /api/status was raw JSON with no
    # way back on a kiosk that has no back button.
    eq('"…" opens the whole of the row: the connection, as words, and the '
       'shift line in full',
       (_o.get('sheet'), _o.get('expanded'), _o.get('lines'), _o.get('link')),
       (True, 'true', ['scanner reading',
                       '\u2713 7 for $86 net \u00b7 $13/hr an offer \u00b7 70 offers '
                       '\u00b7 13 set aside'], None))
    eq('...a second press puts it away', ((_sr.get('closed') or {}).get('sheet'),
                                          (_sr.get('closed') or {}).get('expanded')),
       (False, 'false'))
    _w = [['Targets', 'index.html#targets'], ['Shift', 'shift.html'],
          ['Snaps', 'snaps.html'], ['Map', 'map.html']]
    eq('...and under its lines the ways off the panel, last on the sheet, In car not '
       'among them with nothing held', ((_o.get('ways')), _o.get('waysLast'), _o.get('offers')),
       (_w, True, 'journal.html'))
    eq('...a press on the sheet holds it open, past MORE_MS',
       ((_sr.get('sheetPressed') or {}).get('sheet'), (_sr.get('heldPast') or {}).get('sheet')),
       (True, True))
    eq('...until a press outside it', (_sr.get('outside') or {}).get('sheet'), False)
    eq('...left open, it stays until MORE_MS (%sms)' % _sr.get('moreMs'),
       (_sr.get('before') or {}).get('sheet'), True)
    eq('...and then goes', (_sr.get('after') or {}).get('sheet'), False)
    _q = _sr.get('quiet') or {}
    ok_('a scanner gone quiet is said in words on the row again, beside the red dot (%r)'
        % _q.get('connText'),
        _q.get('conn') and (_q.get('connText') or '').startswith('nothing from the scanner')
        and not _q.get('dot'))
    eq('...with the separator back in front of the figures', _q.get('sep'), '"\u00b7\u00a0"')
    _cp = _sr.get('connPressed') or {}
    eq('a press on the connection\'s words opens the "…" sheet and stays on the panel, '
       'its words first on the sheet, not a link (%r)' % _cp.get('url'),
       (_cp.get('sheet'), _cp.get('connExpanded'), (_cp.get('url') or '').endswith('/live.html'),
        _cp.get('link'),
        # The words, not their seconds: "nothing from the scanner for 15s"
        # ticks over between the two looks on a busy machine (the full-screen
        # round's run, 5 Dec 2026: the only check of 2814 that failed).
        re.sub(r'\d+', 'N', (_cp.get('lines') or [''])[0]) == re.sub(r'\d+', 'N', _q.get('connText') or '')),
       (True, 'true', True, None, True))
    eq('held open by a press, the sheet goes when a new card arrives',
       ((_sr.get('heldForCard') or {}).get('sheet'), (_sr.get('newCard') or {}).get('sheet')),
       (True, False))
    _hd, _dn = _sr.get('held') or {}, _sr.get('down') or {}
    eq('with an order held, ▤ Offers opens the Today tab and the sheet carries In car',
       (_hd.get('offers'), (_hd.get('ways') or [])[-1:]),
       ('journal.html#today', [['In car', 'journal.html#incar']]))
    eq('...and with it put down, both are as they were',
       (_dn.get('offers'), _dn.get('ways')), ('journal.html', _w))
    eq('on a lite rig the sheet has no way to a page lite shuts',
       got.get('statusRowLite'), ['index.html#targets', 'snaps.html', 'journal.html#incar'])

    # --- the notices as chips, the sentence one tap away ---------------------
    #
    # Each notice is a few words on the glass and its sentence on a tap. The
    # uncertain card's two: a rate with no mileage off it, and a card still
    # being read. What a chip may not lose is the part a driver acts on —
    # CEILING and why, STILL READING and which way it errs.
    _ch = got.get('chips') or {}
    ok_('the notices as chips were measured', bool(_ch.get('openMs')))
    _WANT_CHIPS = ['CEILING · miles unreadable', 'STILL READING · may look better than it is']
    _WANT_SAID = ('Distance unreadable — rate is a ceiling. Still reading this card — '
                  'the journey may not be all there yet, which makes it look better '
                  'than it is.')
    for _pn in ('1024x600', '800x480', '480x320'):
        _c = _ch.get(_pn) or {}
        _f = _c.get('first') or {}
        eq('[%s] the notices are chips, one each' % _pn,
           [c.get('text') for c in _f.get('chips') or []], _WANT_CHIPS)
        eq('[%s] ...each with its sentence on its title' % _pn,
           ' '.join(c.get('title') or '' for c in _f.get('chips') or []), _WANT_SAID)
        # On the 3.5" hat the notice is the item that gives way and scrolls
        # (live.html, under `#verdict:has(#warn...) .submetrics`): there the
        # first chip is in the card and the second is scrolled to. This held
        # whole on the hat only while the bar was its 44px, with no offer on
        # record; the bar is 55.4px there in every state now, which is what
        # it was whenever an offer was on record, and that is most of a shift.
        _in = [c.get('inCard') for c in _f.get('chips') or []]
        ok_('[%s] ...outlined, every chip inside the card%s (%r)'
            % (_pn, ', or past the first on the 3.5" hat, scrolled to'
               if _pn == '480x320' else '', _in),
            _f.get('chips') and all(c.get('border') == 'solid' for c in _f.get('chips'))
            and (all(_in) if _pn != '480x320'
                 else _in[0] and _f.get('reach') and _f.get('scrolls')))
        eq('[%s] ...and the sentences on the notice\'s own title' % _pn,
           _f.get('title'), _WANT_SAID)
        eq('[%s] ...closed' % _pn, (_f.get('open'), _f.get('expanded')), (False, 'false'))
        _t = _c.get('tapped') or {}
        eq('[%s] a tap on the notice shows the sentences' % _pn,
           (_t.get('text'), _t.get('chips'), _t.get('open'), _t.get('expanded')),
           (_WANT_SAID, [], True, 'true'))
        ok_('[%s] ...every word of them reachable, whole or scrolled to' % _pn,
            _t.get('reach'))
        eq('[%s] ...with the verdict where it was' % _pn, _t.get('label'), _f.get('label'))
        eq('[%s] ...and still open after the one-second repaint' % _pn,
           (_c.get('ticked') or {}).get('text'), _WANT_SAID)
        eq('[%s] a second tap gives the chips back' % _pn,
           [c.get('text') for c in (_c.get('again') or {}).get('chips') or []], _WANT_CHIPS)
        eq('[%s] left open, the sentences stay until WARN_OPEN_MS (%sms)'
           % (_pn, _ch.get('openMs')), (_c.get('before') or {}).get('open'), True)
        eq('[%s] ...and then the chips come back' % _pn,
           [c.get('text') for c in (_c.get('after') or {}).get('chips') or []], _WANT_CHIPS)
        eq('[%s] a different card\'s notices come up as chips, not opened' % _pn,
           [c.get('text') for c in (_c.get('newCard') or {}).get('chips') or []],
           ['CEILING · no distance'])

    # --- the shift line's median says what it is the median of -----------
    #
    # `shiftSummary` builds it over every offer the window counted, and the
    # words before it are "✓ 10 for $140 net". Replayed over the real week
    # the bare "median" ran under the driver's own accepted rate by 1.88x,
    # 1.96x, 2.28x, 1.82x and 1.51x on the five driving days — always the
    # pessimistic way, always beside a $25 target it looks measured against.
    # The offers page had the same fault and the same cure: it calls its big
    # figure `typical offer`, and this uses those words rather than giving one
    # number two names on two screens.
    hat = got.get('hatShift') or {}
    ok_('the shift line on the 3.5" hat was measured', bool(hat.get('there')))
    if hat.get('there'):
        # The row is "10 taken · $141 · -$17/hr" since the owner's words of
        # Nov 2026; what the median is over is on the row's title and the
        # "…" sheet, the whole line, where it was always said in full.
        # ...in the owner's words where the row has the width for them, and
        # where it has not, its tight form with the figures first, never the
        # words with the median cut (live.html fitShift).
        ok_('the row says how many were taken, what they came to and the median (%r)'
            % (hat.get('text') or '')[:60],
            (hat.get('text') == '10 taken \u00b7 $141 \u00b7 -$17/hr' and not hat.get('clipped'))
            or hat.get('text') == '\u271310 $141 \u00b7 -$17/hr an offer')
        ok_('...and the whole line on its title says the median is of every offer (%r)'
            % (hat.get('title') or '')[:80],
            '-$17/hr an offer' in (hat.get('title') or ''))
        ok_('...and never the bare word that read as the takings beside it',
            'median' not in (hat.get('text') or ''))
        # The half that makes the label change a fix rather than a trade. This
        # line is clipped on the hat by design — the tail is what it is meant
        # to lose — so the figure moving six characters right is only safe if
        # the digits are still painted.
        fig = hat.get('figure') or {}
        ok_('the figure itself was found on the line', bool(fig))
        if fig:
            ok_('...and its digits reach the glass at 480px (%s ends %spx, box ends %spx)'
                % (fig.get('text'), fig.get('right'), fig.get('edge')),
                fig.get('onGlass'))
        ok_('...while the line still does not widen the panel', hat.get('fits'))

    # --- the $/mi beside the pay and the miles ---------------------------
    #
    # Raw, because the two boxes to its left are the pay and the miles and a
    # figure that does not divide out of them is one a driver cannot check.
    # The reading's own `perMile` is net — (pay − miles × costPerMile) ÷ miles
    # — so it was thirty cents under the division it sits beside, and thirty
    # cents is the whole of what this row exists to make checkable.
    pm = got.get('permile') or {}
    ok_('the $/mi submetric was measured', bool(pm.get('value')))
    if pm.get('value'):
        eq('$14.00 over 7.0 mi reads $2.00 — the division, not the net rate',
           (pm['value'].get('text') or '').strip(), '$2.00')
        ok_('...on the glass, not pushed off it', pm['value'].get('shown'))
        eq('...labelled as the raw figure it is',
           (pm.get('label') or {}).get('text'), '$/mi')
        # The check is only a check if both halves of the sum are beside it.
        ok_('...beside the payout it divided', '14' in ((pm.get('pay') or {}).get('text') or ''))
        ok_('...and the distance it divided by', '7.0' in ((pm.get('mile') or {}).get('text') or ''))

    # A payout read off a card found above the drawn card box is labelled so,
    # in the label's own slot, and only while the line says so.
    fp = got.get('foundPay') or {}
    eq('a payout read off a card found above the box is labelled PAY ?',
       ((fp.get('found') or {}).get('text') or '').strip().lower(), 'pay ?')
    ok_('...on the glass', (fp.get('found') or {}).get('shown'))
    eq('...and the box\'s own payout plain "pay"',
       ((fp.get('drawn') or {}).get('text') or '').strip().lower(), 'pay')
    eq('...as is the label once a line with no verdict follows',
       ((fp.get('after') or {}).get('text') or '').strip().lower(), 'pay')

    unc = got.get('permileUncertain') or {}
    ok_('the unreadable-distance case was measured', bool(unc))
    if unc:
        eq('a distance the reader does not trust gets no $/mi',
           (unc.get('text') or '').strip(), '--')

    nom = got.get('permileNoMiles') or {}
    ok_('the no-distance case was measured', bool(nom))
    if nom:
        eq('...and a card that states no distance gets none either',
           (nom.get('text') or '').strip(), '--')

    # `doubt` names which figure the reader cannot believe, and five of the six
    # take this one down with them: `pay` is the same impossible payout
    # divided, `rate` and `speed` each leave either half open, `leg` means the
    # distance is a fraction of the journey, `screen` means there is no offer.
    # `time` is the one where the pay and the distance have each passed their
    # own test and only the minutes failed — which is precisely the card the
    # driver asked for this figure to cover.
    dbt = got.get('permileDoubt') or {}
    ok_('the six doubts were measured', len(dbt) == 6)
    for why in ('pay', 'rate', 'speed', 'leg', 'screen'):
        seen = ((dbt.get(why) or {}).get('text') or '').strip()
        eq('a %r doubt withholds the $/mi too' % why, seen, '--')
    eq('...and a doubt about the TIME alone leaves it standing',
       ((dbt.get('time') or {}).get('text') or '').strip(), '$2.00')

    # --- the raw $/hr beside the $/mi -----------------------------------------
    #
    # The card's pay over its time, nothing taken off: the first figure in the
    # row (card-words.js rawPerHour). It used to live in the working line only,
    # in the verdict's colour; it has a box of its own now, and the same
    # honesty as $/mi: "--" where the time is not known, and on every withheld
    # verdict, since it is the same pay over the same time the reader refused.
    rh = got.get('rawhr') or {}
    eq('$14.00 over 30 min reads $28.0 raw $/hr',
       ((rh.get('value') or {}).get('text') or ''), '$28.0')
    eq('...labelled raw $/hr', ((rh.get('label') or {}).get('text') or ''), 'raw $/hr')
    # This stage is the 800x480 panel, where the box is put away for want of
    # a fifth column and the figure leads the working line instead.
    ok_('...and at 800x480 at the head of the working line, on the glass (%r)'
        % (rh.get('line') or {}).get('text'),
        (rh.get('line') or {}).get('shown')
        and ((rh.get('line') or {}).get('text') or '').startswith('$28.0/hr raw'))
    rhd = got.get('rawhrDoubt') or {}
    ok_('the six doubts were measured for the raw $/hr too', len(rhd) == 6)
    for why in ('pay', 'time', 'rate', 'speed', 'leg', 'screen'):
        eq('a %r doubt withholds the raw $/hr, as it does the headline' % why,
           ((rhd.get(why) or {}).get('text') or '').strip(), '--')

    # --- ...on every card, at 1024x600 ---------------------------------------
    rf = got.get('rawFigs') or {}
    eq('every card was drawn for the raw figures', sorted(rf),
       sorted(['accept', 'close', 'pass', 'doordash', 'notices', 'stacked', 'moving',
               'night', 'checkpay', 'untimed', 'nominutes', 'stackedmoving',
               'noticesmoving', 'scene', 'boostcard', 'closetarget', 'twoleg', 'ddstops']))
    _want = {'accept': ('$28.0', '$2.00'), 'close': ('$28.0', '$2.00'),
             'pass': ('$5.4', '$0.20'), 'doordash': ('$21.2', '--'),
             'notices': ('$21.8', '--'), 'stacked': ('$28.0', '$2.00'),
             'moving': ('$28.0', '$2.00'), 'night': ('$28.0', '$2.00'),
             'checkpay': ('--', '--'), 'untimed': ('--', '--'),
             'nominutes': ('--', '$2.00'), 'stackedmoving': ('$28.0', '$2.00'),
             'noticesmoving': ('$21.8', '--'), 'scene': ('$28.0', '$2.00'),
             'boostcard': ('$28.0', '$2.00'), 'closetarget': ('$28.0', '$2.00'),
             'twoleg': ('$28.0', '$2.00'), 'ddstops': ('$21.2', '--')}
    # The verdict each reading carries, unchanged by any of this: the word and
    # the class are the reading's own state, and $/mi is in neither.
    _verdict = {'accept': ('ACCEPT', 'go'), 'close': ('CLOSE CALL', 'warn'),
                'pass': ('PASS', 'no'), 'doordash': ('CLOSE CALL', 'warn'),
                'notices': ('CLOSE CALL …', 'warn'), 'stacked': ('CLOSE CALL', 'warn'),
                'moving': ('ACCEPT', 'go'), 'night': ('ACCEPT', 'go'),
                'checkpay': ('CHECK THE PAY', 'doubt'), 'untimed': ('CHECK THE TIME', 'doubt'),
                'nominutes': ('ACCEPT', 'go'), 'stackedmoving': ('CLOSE CALL', 'warn'),
                'noticesmoving': ('CLOSE CALL …', 'warn'), 'scene': ('ACCEPT', 'go'),
                'boostcard': ('ACCEPT', 'go'), 'closetarget': ('CLOSE CALL …', 'warn'),
                'twoleg': ('ACCEPT', 'go'), 'ddstops': ('CLOSE CALL', 'warn')}
    _tops = set()
    for key, m in sorted(rf.items()):
        eq('[%s] raw $/hr and $/mi' % key, (m['vRawHr']['text'], m['vPerMile']['text']), _want[key])
        eq('[%s] ...labelled raw $/hr and $/mi' % key,
           (m['lRawHr']['text'].lower(), m['lPerMile']['text'].lower()), ('raw $/hr', '$/mi'))
        eq('[%s] the verdict is the reading\'s, as before' % key,
           (m['label'], [c for c in m['cls'].split() if c in ('go', 'warn', 'no', 'doubt')]),
           (_verdict[key][0], [_verdict[key][1]]))
        for part in ('vRawHr', 'vPerMile'):
            ok_('[%s] %s is on the glass inside the card' % (key, part), m[part]['shown'])
            ok_('[%s] %s is 34px or more (%.0f)' % (key, part, m[part]['font']), m[part]['font'] >= 34)
            ok_('[%s] %s reads on the card\'s fill (%.2f:1)' % (key, part, m[part]['cr']),
                m[part]['cr'] >= 4.5)
            ok_('[%s] %s is plain text, not the verdict\'s colour' % (key, part),
                m[part]['color'] != m['verdictColor'])
        for part in ('lRawHr', 'lPerMile', 'lPay'):
            ok_('[%s] the %s label is 20px or more (%.0f)' % (key, part, m[part]['font']),
                m[part]['font'] >= 20)
            ok_('[%s] ...and reads on the fill (%.2f:1)' % (key, m[part]['cr']), m[part]['cr'] >= 4.5)
        _tops.add(m['vRawHr']['top'])
    ok_('the moving card was moving and the night card at night',
        (rf.get('moving') or {}).get('moving') and (rf.get('night') or {}).get('night'))
    eq('the raw figures sit on the same line on every card (%r)' % sorted(_tops), len(_tops), 1)
    # HALF THE PANEL (the owner, Nov 2026: "The panel for the read off should
    # roughly be half the display"), and one layout in it: the card about
    # half the 1024px beside the phone and beside the scene, the picture's
    # column the other half; the raw figures their size and on their own
    # row above pay, minutes and miles; every row's line the same on every
    # offer card — plain, notice, pair, moving, night, refused, and beside
    # the scene picture — with what varies under the address.
    _cards = sorted(rf.items())
    for key, m in _cards:
        c, pc = m.get('card') or {}, m.get('pic') or {}
        ok_('[%s] the card is about half the panel (%rpx of 1024)' % (key, c.get('width')),
            470 <= (c.get('width') or 0) <= 530)
        ok_('[%s] ...and the picture\'s column the other half, left of it (%r, %r)'
            % (key, pc, c), 470 <= (pc.get('width') or 0) <= 530
            and pc.get('left', 999) + pc.get('width', 0) <= c.get('left', 0))
        eq('[%s] ...in the layout its picture is drawn in' % key, m.get('phone'), key != 'scene')
        eq('[%s] raw $/hr and $/mi share the top row, pay, minutes and miles under them' % key,
           (m['vRawHr']['top'] == m['vPerMile']['top'],
            m['vPay']['top'] == m['vMin']['top'] == m['vMile']['top'],
            m['vPay']['top'] > m['vRawHr']['top']), (True, True, True))
        for part in ('vPay', 'vMin', 'vMile'):
            ok_('[%s] %s is 34px or more (%.0f) on the glass inside the card' % (key, part, m[part]['font']),
                m[part]['font'] >= 34 and m[part]['shown'])
        eq('[%s] nothing drawn past the card\'s border (%r)' % (key, m.get('spill')),
           m.get('spill'), [])
        ok_('[%s] the headline is the largest type on the card (%.0f over %.0f)'
            % (key, m['headline'], m['vRawHr']['font']), m['headline'] >= 3 * m['vRawHr']['font'])
        ok_('[%s] the word is 32px or more (%.1f) and no more than 40' % (key, m['labelFont']),
            32 <= m['labelFont'] <= 40)
    for row in ('vRawHr', 'lRawHr', 'vPay', 'lPay', 'places'):
        at = sorted(set(m[row]['top'] for k, m in _cards if m[row]['shown'] or row != 'places'))
        eq('the %s line is the same on every offer card (%r)' % (row, at), len(at), 1)
    for prop in ('font',):
        for row in ('vRawHr', 'vPerMile', 'lRawHr', 'lPerMile'):
            sz = sorted(set(m[row][prop] for k, m in _cards))
            eq('%s is one size on every offer card (%r)' % (row, sz), len(sz), 1)
    # The headline the same size on every card whose figure is five places or
    # fewer ('--' on a refused card counts five, RATE_CHARS), notice, pair,
    # moving or none: the 96px it shrank to under a notice is gone. A loss's
    # six places ("-$13.2") take it smaller, as they always did.
    _five = [(k, m['headline']) for k, m in _cards if m.get('chars') == '5']
    eq('the headline is one size on every five-place card (%r)' % sorted(set(h for k, h in _five)),
       len(set(h for k, h in _five)), 1)
    ok_('...on every card but the loss (%r)' % sorted(k for k, h in _five),
        sorted(k for k, h in _five) == sorted(k for k in rf if k != 'pass'))
    ok_('...at 130px or more (%r)' % sorted(set(h for k, h in _five)),
        all(h >= 130 for k, h in _five))
    _tops_h = sorted(set(m['headlineTop'] for k, m in _cards))
    eq('...in one box on every card (%r)' % _tops_h, len(_tops_h), 1)
    # The pair line, short: BOTH, a range of two figures and the minutes
    # whole, the long words a tap away on its title.
    for key in ('stacked', 'stackedmoving'):
        m = rf.get(key) or {}
        ok_('[%s] the pair line is BOTH, the range and the minutes (%r)' % (key, m.get('stackText')),
            re.sub(r'\s+', '', m.get('stackText') or '').startswith('BOTH$21–33/hr·40–62min'))
        ok_('[%s] ...the long words on its title (%r)' % (key, m.get('stackTitle')),
            'with the one you have, over 40–62 min' in (m.get('stackTitle') or ''))
        ok_('[%s] ...under the address, inside the card' % key,
            m['stack']['shown'] and m['stack']['top'] > m['places']['top'])
    # The notices in the slot: every chip drawn whole inside the notice and
    # the card, the ones that do not fit counted in a "+N" chip, every
    # sentence on its title.
    for key in ('notices', 'noticesmoving', 'doordash'):
        m = rf.get(key) or {}
        ch = m.get('chips') or []
        ok_('[%s] every chip drawn is whole inside the card (%r)' % (key, ch),
            ch and all(c['inside'] for c in ch))
        ok_('[%s] ...a real notice first, never a count alone (%r)' % (key, ch),
            ch and not ch[0]['text'].startswith('+'))
        ok_('[%s] ...every sentence on the notice\'s title' % key,
            'rate is a ceiling' in (m.get('warnTitle') or ''))
    _nm = [c['text'] for c in (rf.get('noticesmoving') or {}).get('chips') or []]
    ok_('[noticesmoving] the chips that do not fit are counted, "+N" (%r)' % _nm,
        _nm and _nm[-1].startswith('+') and int(_nm[-1][1:]) + len(_nm) - 1 == 3)
    eq('the car\'s cost is one plain line ("−$2.10 car costs")',
       (rf.get('accept') or {}).get('working', {}).get('text'), '−$2.10 car costs')
    # --- the card's format of Nov 2026, the owner's five ----------------------
    #
    # The target beside the word: "· target $25" in the labels' grey and
    # weight, readable on the fill, the word's line whole with it and the
    # word its size; not drawn where the two do not fit on the one line
    # (the unsettled CLOSE CALL), nor on a refused card, nor with no target
    # on the reading (every older card here). The word's own text is the
    # word alone.
    for key in ('boostcard', 'twoleg', 'ddstops'):
        m = rf.get(key) or {}
        eq('[%s] the target beside the word (%r)' % (key, m.get('target')),
           m.get('target'), '\u00a0\u00b7 target $25')
        ok_('[%s] ...16px or more (%.1f), reading on the fill (%.2f:1), the line whole'
            % (key, m.get('targetFont') or 0, m.get('targetCr') or 0),
            (m.get('targetFont') or 0) >= 16 and (m.get('targetCr') or 0) >= 4.5 and m.get('labelWhole'))
    eq('...and not drawn where the word leaves it no room, on a refused card or with no target',
       [(rf.get(k) or {}).get('target') for k in ('closetarget', 'checkpay', 'accept')], [None] * 3)
    ok_('...the unsettled word whole at its size without it (%.1fpx)'
        % (rf.get('closetarget') or {}).get('labelFont', 0),
        (rf.get('closetarget') or {}).get('labelWhole')
        and (rf.get('closetarget') or {}).get('labelFont') == (rf.get('notices') or {}).get('labelFont'))
    _lt = sorted(set(m.get('labelTop') for k, m in _cards))
    eq('...and the word on one line on every card, target or none (%r)' % _lt, len(_lt), 1)
    # The Boost+ on the working line, after the car's costs: part of the pay,
    # nothing judged on it — the verdict, the headline and the figures are
    # what the same card draws without it — and the line still one row.
    eq('[boostcard] the boost after the car costs ("incl. $2.93 Boost")',
       ((rf.get('boostcard') or {}).get('working', {}).get('text'),
        (rf.get('boostcard') or {}).get('boost')),
       ('−$2.10 car costs · incl. $2.93 Boost', 'incl. $2.93 Boost'))
    eq('[ddstops] ...DoorDash\'s Peak Pay alone on the line, no separator before it',
       ((rf.get('ddstops') or {}).get('working', {}).get('text'), (rf.get('ddstops') or {}).get('boost')),
       ('incl. $2.00 Peak Pay', 'incl. $2.00 Peak Pay'))
    eq('...and nothing judged on it: the boost card\'s headline, verdict and figures are the plain card\'s',
       [(rf.get('boostcard') or {}).get(k) for k in ('headline', 'label')]
       + [((rf.get('boostcard') or {}).get(k) or {}).get('text') for k in ('vRawHr', 'vPerMile', 'vPay')],
       [(rf.get('accept') or {}).get(k) for k in ('headline', 'label')]
       + [((rf.get('accept') or {}).get(k) or {}).get('text') for k in ('vRawHr', 'vPerMile', 'vPay')])
    _wh = sorted(set(m.get('workingHeight') for k, m in _cards))
    eq('...the working line one height on every card, boost or none (%r)' % _wh, len(_wh), 1)
    # The pickup and the dropoff a line each, parked and moving, each cut
    # inside its own line; the arrow at the head of the second; both lines
    # at one place on every card that names two ends, and the slot under
    # them starting at one place too. The frames' union (three names) runs
    # on as one text over the two lines, never given the two ends' lines.
    _two = [(k, m) for k, m in _cards if len(m.get('ends') or []) == 2]
    ok_('the two-ended cards were drawn (%r)' % [k for k, m in _two],
        {'boostcard', 'closetarget', 'twoleg', 'noticesmoving'} <= set(k for k, m in _two))
    for key, m in _two:
        e = m['ends']
        ok_('[%s] the pickup on the first line, "→ " and the dropoff on the second (%r)' % (key, e),
            e[1]['top'] > e[0]['top'] and e[1]['text'].startswith('\u2192 ')
            and not e[0]['text'].startswith('\u2192') and all(x['inside'] for x in e))
    _e0 = sorted(set(m['ends'][0]['top'] for k, m in _two))
    _e1 = sorted(set(m['ends'][1]['top'] for k, m in _two))
    eq('...at one place on every card, parked or moving (%r, %r)' % (_e0, _e1),
       (len(_e0), len(_e1)), (1, 1))
    _bc = (rf.get('boostcard') or {}).get('ends') or []
    eq('[boostcard] a long pickup and a long dropoff each cut in its own line, neither taking the other\'s',
       [x.get('cut') for x in _bc], [True, True])
    _pb = sorted(set(m.get('placesBottom') for k, m in _cards if m.get('ends')))
    eq('...and the address two lines tall on every card that names a place, one end or three (%r)' % _pb,
       len(_pb), 1)
    _dd = rf.get('ddstops') or {}
    eq('[ddstops] the frames\' union on as one text over the two lines (%r)' % _dd.get('ends'),
       (_dd.get('placesRows'), ''.join(x['text'] + ' ' for x in _dd.get('ends') or []).strip()),
       (2, 'Lark Owl Pizza (Example Plaza) \u2192 Make-Believe Noodles (Quill St) \u2192 Other Town'))
    _wt = sorted(set(m.get('warnTop') for k, m in _cards if m.get('warnTop') is not None and m.get('ends')))
    eq('...and the notices under it at one place on every card with an address (%r)' % _wt, len(_wt), 1)
    # The line under the card: the reading's age, and nothing of the read —
    # the car costs per mile, the legs, the reads are on the "…" sheet's line
    # for this offer.
    for key, m in _cards:
        ok_('[%s] the line under the card is the age alone (%r)' % (key, m.get('detail')),
            (m.get('detail') or '').startswith('now')
            and (m.get('detail') == 'now' or 'In car' in m.get('detail'))
            and not re.search(r'legs|reads|/mi costs', m.get('detail') or ''))
    _sh = dict((c, t) for c, t in (rf.get('boostcard') or {}).get('sheet') or [])
    eq('...and the "…" sheet has the read: the costs per mile, the legs and the reads (%r)' % _sh,
       _sh.get('m-read'), 'this offer: after $0.30/mi costs · 3 legs · 5 reads')
    for key in ('accept', 'pass', 'doordash', 'checkpay', 'notices'):
        lt = (rf.get(key) or {}).get('lite') or {}
        m = rf.get(key) or {}
        eq('[%s] lite\'s $/mi and its label are the full panel\'s' % key,
           (lt.get('pmi'), lt.get('lPmi')), (m.get('vPerMile', {}).get('text'), '$/mi'))
        eq('[%s] ...and so is its raw $/hr' % key,
           (lt.get('rawhr'), lt.get('lRawhr')), (m.get('vRawHr', {}).get('text'), 'raw $/hr'))
    lph = got.get('litePhone') or {}
    for key in ('cutpaynow', 'notime', 'clipped'):
        eq('[lite %s] the card says CHECK THE PHONE, no verdict on it' % key,
           ((lph.get(key) or {}).get('word'), (lph.get(key) or {}).get('cls')),
           ('CHECK THE PHONE', 'empty'))
    eq('[lite] ...with the reason the full panel gives',
       [(lph.get(k) or {}).get('why') for k in ('cutpaynow', 'notime', 'clipped')],
       ['no pay read — box may cut it off', 'pay, no time — box may cut it off',
        'pay at the box edge — not trusted'])
    for key in ('zone', 'map', 'nav', 'blank'):
        eq('[lite %s] ...and never over a screen with no card words on it' % key,
           (lph.get(key) or {}).get('word'), 'WAITING FOR AN OFFER')

    # --- no ⟳ Re-find --------------------------------------------------------
    #
    # Taken off the bar at the owner's request (AUDITS.md, Settled): pressed
    # with a box drawn it threw the boxes away for the screen the rig found by
    # itself, which on their mount is the map. ▣ Set box fixes the boxes.
    rf = got.get('refind') or {}
    ok_('the bar without Re-find was measured', bool(rf))
    if rf:
        eq('there is no ⟳ Re-find control on the panel', rf.get('button'), False)
        no_('...nor any control on the bar that says it (%r)' % rf.get('labels'),
            any('Re-find' in l for l in (rf.get('labels') or [])))
        ok_('...and ▣ Set box is there instead (%r)' % rf.get('labels'),
            any('Set box' in l for l in (rf.get('labels') or [])))
        # A scanner one version behind may still send the old refusal on its
        # beat. It answers a press nobody can make any more, so it is not shown.
        no_('a stale re-find refusal on the beat puts nothing on the glass (%r)'
            % ((rf.get('warn') or {}).get('text') or '')[:60],
            'Re-find' in ((rf.get('warn') or {}).get('text') or ''))

    # --- the phone full screen, from a double-tap ---------------------------
    #
    # Two taps on the picture put it over the whole panel with the card's
    # verdict in a strip along its top (live.html enterFull). The whole
    # phone, letterboxed, nothing cut off (the owner's choice, Dec 2026, after
    # the panned form hid most of it); the scene the same; any tap leaves.
    # One tap beside the card is still the magnifier, TAP_MS late so a
    # double-tap never shows it. A tap, FULL_MS, ▣ Set box and ⛶ to Map put
    # the panel back. No control was added: the bar holds six (Settled).
    _FULL_STEPS = ('before', 'tapNow', 'tapped', 'untapped', 'tappedAgain', 'doubled',
                   'doubledLater', 'between',
                   'next', 'beforeTimeout', 'timedOut', 'again', 'left',
                   'preBox', 'box', 'scene', 'sceneLeft', 'sceneAgain', 'map', 'back')
    for _pn, (_w, _h) in (('800x480', (800, 480)), ('480x320', (480, 320))):
        _f = (got.get('full') or {}).get(_pn) or {}
        ok_('[full %s] the full screen was measured' % _pn,
            all(isinstance(_f.get(k), dict) for k in _FULL_STEPS))
        if not all(isinstance(_f.get(k), dict) for k in _FULL_STEPS):
            continue
        _b = _f['before']
        eq('[full %s] it starts beside the card, not over it' % _pn,
           (_b['full'], _b['rect'] == [0, 0, _w, _h]), (False, False))
        # One tap, beside the card.
        eq('[full %s] one tap does nothing for TAP_MS, waiting for a second' % _pn,
           (_f['tapNow']['zoom'], _f['tapNow']['full']), (False, False))
        eq('[full %s] ...then magnifies, as before, and is not full screen' % _pn,
           (_f['tapped']['zoom'], _f['tapped']['full']), (True, False))
        eq('[full %s] ...and the first zoom says once how full screen works' % _pn,
           _f['tapped']['hint'],
           'double-tap the picture: full screen · a tap leaves')
        eq('[full %s] a tap on the zoomed picture goes back' % _pn,
           (_f['untapped']['zoom'], _f['untapped']['full']), (False, False))
        eq('[full %s] ...and the next zoom says nothing about it again' % _pn,
           (_f['tappedAgain']['zoom'], _f['tappedAgain']['hint']), (True, None))
        # Two taps: the whole phone over the panel.
        _d = _f['doubled']
        eq('[full %s] two taps put the whole phone over the panel, not panned, not zoomed' % _pn,
           (_d['full'], _d['panning'], _d['zoom']), (True, False, False))
        eq('[full %s] ...letterboxed over the whole glass, nothing cut off' % _pn,
           (_d['rect'], _d['fit']), ([0, 0, _w, _h], 'contain'))
        eq('[full %s] ...the phone drawn the glass\'s full height (%s px)' % (_pn, _d['drawnH']),
           _d['drawnH'], _h)
        no_('[full %s] ...with no sideways scroll' % _pn, _d['sideways'])
        ok_('[full %s] ...over the bar and the card: a finger there lands on the picture'
            % _pn, _d['overBar'] and _d['overCard'])
        eq('[full %s] ...and still there after TAP_MS, with no zoom' % _pn,
           (_f['doubledLater']['full'], _f['doubledLater']['zoom']), (True, False))
        eq('[full %s] the double-tap window is half a second (TAP_MS)' % _pn, _f.get('tapMs'), 500)
        # The strip.
        eq('[full %s] the strip shows the card\'s verdict, as the card draws it' % _pn,
           (_d['strip'], _d['stripWord'], _d['stripRate'], _d['stripClass']),
           (True, _d['panelWord'], _d['panelRate'], 'no'))
        eq('[full %s] ...along the top, thin' % _pn,
           (_d['stripTop'], (_d['stripH'] or 99) <= 34), (0, True))
        eq('[full %s] between offers it shows nothing' % _pn,
           (_f['between']['full'], _f['between']['strip']), (True, False))
        _n = _f['next']
        eq('[full %s] ...and the next offer is in it, in its own colour' % _pn,
           (_n['strip'], _n['stripWord'], _n['stripRate'], _n['stripClass']),
           (True, _n['panelWord'], _n['panelRate'], 'go'))
        eq('[full %s] ...the card\'s word and rate, not worked out again (%s %s)'
           % (_pn, _n['panelWord'], _n['panelRate']),
           (_n['stripWord'], _n['stripRate']), ('ACCEPT', '$31.4/hr'))
        # The ways back.
        eq('[full %s] untouched, it stays until FULL_MS (%s ms) and then goes on its own'
           % (_pn, _f.get('fullMs')),
           (_f['beforeTimeout']['full'], _f['timedOut']['full']), (True, False))
        eq('[full %s] a tap leaves, and is not a zoom' % _pn,
           (_f['again']['full'], _f['left']['full'], _f['left']['zoom'],
            _f['left']['rect'] == _b['rect']), (True, False, False, True))
        eq('[full %s] ▣ Set box takes it down and draws' % _pn,
           (_f['preBox']['full'], _f['box']['full'], _f['box']['drawing']),
           (True, False, True))
        _sc = _f['scene']
        eq('[full %s] ⛶ to the scene keeps it, letterboxed over the glass' % _pn,
           (_sc['full'], _sc['panning'], _sc['mode'], _sc['rect'], _sc['fit']),
           (True, False, '⛶ Map', [0, 0, _w, _h], 'contain'))
        eq('[full %s] ...where one tap leaves' % _pn,
           (_f['sceneLeft']['full'], _f['sceneLeft']['zoom']), (False, False))
        eq('[full %s] ...and ⛶ to Map takes it down' % _pn,
           (_f['sceneAgain']['full'], _f['map']['full'], _f['map']['mode']),
           (True, False, '⛶ Phone'))
        eq('[full %s] back on the phone it is beside the card again' % _pn,
           (_f['back']['full'], _f['back']['panning'], _f['back']['mode']),
           (False, False, '⛶ Scene'))
        eq('[full %s] one frame lost (a busy read) does not take it down' % _pn,
           (_f['missed']['full'],), (True,))
        eq('[full %s] ...a picture gone past FULL_LOST_MS (%s ms) does'
           % (_pn, _f.get('lostMs')), (_f.get('lostMs'), _f['lost']['full']), (10000, False))
        # No control for it.
        eq('[full %s] no control was added to the bar for it' % _pn,
           sorted(set((v['bar'], v['barAll']) for v in _f.values() if isinstance(v, dict))),
           [(_b['bar'], _b['barAll'])])

    # --- the journal refusing to take writes ------------------------------
    #
    # The only failure on this page whose cost cannot be undone by looking
    # again. A washed-out card can be re-read; an offer nobody wrote down is
    # gone, and so is every one after it for as long as it lasts. It was
    # completely silent up here — one line in a log on a headless box — while
    # the panel went on painting green.
    dd = got.get('dead') or {}
    ok_('the dead journal was measured', bool(dd))
    if dd:
        between = ((dd.get('noReading') or {}).get('text') or '')
        # The chip keeps what is wrong and the system's own reason, less the
        # errno; the scanner's sentence is one tap away.
        ok_('a dead journal reaches the glass between offers (%r)' % between[:60],
            'OFFERS NOT SAVED · Read-only file system' in between)
        ok_('...with the scanner\'s own sentence one tap away',
            'Offers are NOT being saved: [Errno 30] Read-only file system'
            in ((dd.get('noReading') or {}).get('title') or ''))
        # ...and that really is the between-offers branch. Without this the
        # check above passes on a page still showing the last offer, which is
        # the branch the check below is for.
        ok_('...and that is the branch with no offer on it',
            'no offer on screen'
            in ((dd.get('noReadingDetail') or {}).get('text') or ''))
        ok_('...on the glass, not pushed off it',
            (dd.get('noReading') or {}).get('shown'))
        # Ahead of the brightness note it was sent with. That note is about the
        # reading underneath it being poor; this is about the reading not being
        # kept at all, and on a panel where a notice can scroll the order is
        # which one the driver reads first.
        ok_('...ahead of the note about the picture being poor',
            'PHONE TOO BRIGHT' in between
            and between.index('OFFERS NOT SAVED') < between.index('PHONE TOO BRIGHT'))
        after_setup = ((dd.get('afterSetup') or {}).get('text') or '')
        ok_('the setup narration is not still on the strip between offers (%r)'
            % after_setup[:60], 'starting scanner' not in after_setup)
        old_relock = ((dd.get('oldRelock') or {}).get('text') or '')
        ok_('a re-lock earlier in the shift is not reported as now (%r)'
            % old_relock[:60], 're-locked' not in old_relock)
        ok_('...and the drift it used to mask is shown instead',
            '41px' in old_relock)
        on_reading = ((dd.get('onReading') or {}).get('text') or '')
        ok_('...and it survives an offer arriving, which is the case it is about',
            'OFFERS NOT SAVED' in on_reading)
        # Both branches order it, and both have to be asked. They are separate
        # lists built by separate code, so an ordering checked in one says
        # nothing whatever about the other.
        ok_('...still ahead of the brightness note once a reading is up',
            'PHONE TOO BRIGHT' in on_reading
            and on_reading.index('OFFERS NOT SAVED') < on_reading.index('PHONE TOO BRIGHT'))
        ok_('...and goes when the journal takes a row again',
            'NOT SAVED' not in ((dd.get('cleared') or {}).get('text') or '')
            and 'NOT being saved' not in ((dd.get('cleared') or {}).get('title') or ''))

    # --- the GPS and the Pi, on the connection row --------------------------
    #
    # A rig started with --gps whose phone app had timed out wrote rows with no
    # position exactly as a rig without --gps did, and nothing anywhere said
    # so; a throttling Pi read slower and said so nowhere. The row beside the
    # connection dot says both now, and only when something is wrong.
    hl = got.get('health') or {}
    ok_('the connection row was measured on both panels (%r)' % sorted(hl),
        sorted(hl) == ['480x320', '800x480'])
    for _pn in ('800x480', '480x320'):
        _h = hl.get(_pn) or {}

        def _note(key):
            return ((_h.get(key) or {}).get('health') or {})

        ok_('[%s] measured in the phone layout, which is the one in the car' % _pn,
            (_h.get('both') or {}).get('phone'))
        # Nothing for a rig run without --gps: the driver's choice, and a line
        # saying so on every glance of every shift would be furniture.
        eq('[%s] a rig without --gps says nothing about it' % _pn,
           (_note('off').get('hidden'), _note('off').get('text')), (True, ''))
        eq('[%s] ...nor one whose phone has not answered yet' % _pn,
           _note('notYet').get('hidden'), True)
        # ...and nothing for a working fix, nor for a Pi that dipped earlier
        # and is fine now: only the Pi's NOW bits are news.
        eq('[%s] a working fix beside a dip that is over says nothing' % _pn,
           _note('ok').get('hidden'), True)
        # Whole minutes, rounded down: 119.6 seconds is "1 min", and "2 min"
        # would claim a minute that has not passed.
        eq('[%s] a fix gone stale says for how long, rounded down' % _pn,
           _note('stale').get('text'), 'GPS: no fix for 1 min')
        ok_('[%s] ...on the glass, and whole' % _pn,
            _note('stale').get('shown') and _note('stale').get('whole'))
        eq('[%s] a GPS that has never answered says so' % _pn,
           _note('lost').get('text'), 'GPS: no fix since start')
        # The NucBox (the owner, 22 Oct): a service not answering is said on
        # this row by name, all three as "down", and nothing once they answer.
        eq('[%s] the NucBox street index not answering says so' % _pn,
           _note('nbxStreets').get('text'), 'NucBox: streets down')
        eq('[%s] ...all three: "NucBox: down", after the Pi chip and the GPS' % _pn,
           _note('nbxAll').get('text'), 'HOT 85°C · GPS: no fix for 1000 min · NucBox: down')
        ok_('[%s] ...on the glass (%r)' % (_pn, _note('nbxAll')), _note('nbxAll').get('shown'))
        eq('[%s] ...and nothing once every service answers' % _pn,
           _note('nbxBack').get('hidden'), True)
        # The whole NucBox out of reach for a minute (the owner's 9 Nov shift:
        # the hotspot out of data, every pin "NucBox down" all evening, and
        # only the grey "NucBox: down" above on the panel): the note starts
        # with it, a chip in the pass colour and its words at full strength,
        # since when on this panel's clock and what stops; the grey word goes.
        eq('[%s] the NucBox out of reach for a minute: said first, a chip, since when and '
           'what is paused, the grey word gone' % _pn,
           (_note('nbxOff').get('chip'), _note('nbxOff').get('text')),
           ('NO NUCBOX', 'NO NUCBOX since 7:12 PM · pins and maps paused'))
        ok_('[%s] ...on the glass and whole, the shift line standing down for it (%r)'
            % (_pn, _note('nbxOff')),
            _note('nbxOff').get('shown') and _note('nbxOff').get('whole')
            and not ((_h.get('nbxOff') or {}).get('shift') or {}).get('shown'))
        eq('[%s] ...the chip in the pass colour, its words not the row\'s grey' % _pn,
           (_note('nbxOff').get('chipColor') == (_h.get('nbxOff') or {}).get('noColor'),
            _note('nbxOff').get('color') == (_h.get('nbxOff') or {}).get('rowColor')),
           (True, False))
        eq('[%s] ...the sentence and what to do on its title: the hotspot' % _pn,
           _note('nbxOff').get('title'),
           'No connection to the NucBox since 7:12 PM — pins and maps paused (timed out '
           'after 3 s). Usually the rig has no internet: check the hotspot\'s data, or switch '
           'to the phone\'s hotspot.')
        eq('[%s] ...first, before the Pi chip and the GPS' % _pn,
           _note('nbxOffAll').get('text'),
           'NO NUCBOX since 7:12 PM · pins and maps paused · HOT 85°C · GPS: '
           'no fix for 1000 min')
        ok_('[%s] ...its chip on the glass beside them (%r)' % (_pn, _note('nbxOffAll')),
            _note('nbxOffAll').get('shown') and _note('nbxOffAll').get('chip') == 'NO NUCBOX')
        ok_('[%s] ...a refused connection is the NucBox reached, its services stopped (%r)'
            % (_pn, _note('nbxOffRefused').get('title')),
            'services refuse the connection' in (_note('nbxOffRefused').get('title') or '')
            and '(refused)' in (_note('nbxOffRefused').get('title') or ''))
        ok_('[%s] ...no route at all is the rig with no network (%r)'
            % (_pn, _note('nbxOffNet').get('title')),
            'The rig has no network at all' in (_note('nbxOffNet').get('title') or ''))
        eq('[%s] ...and gone when it answers, the shift line back' % _pn,
           (_note('nbxOffBack').get('hidden'),
            ((_h.get('nbxOffBack') or {}).get('shift') or {}).get('shown')), (True, True))
        # The heat guard, as a chip: the cause and its temperature, and alone on
        # the row what the rig is doing about it.
        eq('[%s] a Pi at its temperature limit says the heat guard is on: a chip, the '
           'cause and its temperature, and what it means' % _pn,
           (_note('hot').get('chip'), _note('hot').get('text')),
           ('HOT 85°C · fewer auto reads', 'HOT 85°C · fewer auto reads'))
        ok_('[%s] ...its sentence on the note\'s title (%r)' % (_pn, _note('hot').get('title')),
            _note('hot').get('title', '').startswith('The Pi is at its temperature limit (85°C), '
                                                    'so the rig reads the planner'))
        eq('[%s] ...held on as the Pi cools, as the beat says it, with no threshold of '
           'the page\'s own' % _pn,
           (_note('cooling').get('text'), _note('cooled').get('hidden')),
           ('HOT 72°C · fewer auto reads', True))
        # The widest the row is asked to hold, and it has to hold it whole: a
        # cut here falls on the GPS's minutes.
        eq('[%s] the Pi and the GPS together, the Pi first' % _pn,
           _note('both').get('text'), 'HOT 85°C · GPS: no fix for 1000 min')
        ok_('[%s] ...whole on this panel (%dpx of %dpx)'
            % (_pn, _note('both').get('w') or 0, _note('both').get('sw') or 0),
            _note('both').get('whole') and _note('both').get('shown'))
        # ...because the shift line beside it gave way first. Asked as a fact
        # about this row, not assumed: the note is whole AND the shift line is
        # the one that is cut.
        ok_('[%s] ...the shift line giving way to it (%dpx of its %dpx)'
            % (_pn, ((_h.get('both') or {}).get('shift') or {}).get('w') or 0,
               ((_h.get('both') or {}).get('shift') or {}).get('sw') or 0),
            not ((_h.get('both') or {}).get('shift') or {}).get('whole')
            # ...or, since its words of Nov 2026, in its tight form whole
            # beside it (live.html fitShift): giving way either way.
            or (((_h.get('both') or {}).get('shift') or {}).get('text') or '').startswith('\u2713'))
        eq('[%s] ...with the connection state beside it, also whole' % _pn,
           (((_h.get('both') or {}).get('conn') or {}).get('text'),
            ((_h.get('both') or {}).get('conn') or {}).get('whole')),
           ('scanner reading', True))
        ok_('[%s] ...and the page still fits the glass' % _pn,
            (_h.get('both') or {}).get('fits'))
        # A weak supply's remedy is the power lead, and a temperature beside it
        # says nothing to act on. It was there, and on the 3.5" hat it pushed
        # the GPS's unit off the end of this very note.
        eq('[%s] a weak supply and a stale fix, the commonest pair, with no '
           'temperature beside the supply' % _pn,
           _note('weak').get('text'), 'LOW POWER · GPS: no fix for 123 min')
        ok_('[%s] ...whole as well (%dpx of %dpx)'
            % (_pn, _note('weak').get('w') or 0, _note('weak').get('sw') or 0),
            _note('weak').get('whole') and _note('weak').get('shown'))
        eq('[%s] a Took that replaced a hold says the previous order was put down' % _pn,
           _note('replaced').get('text'), 'HOT 85°C · previous order put down')
        ok_('[%s] ...whole (%dpx of %dpx)'
            % (_pn, _note('replaced').get('w') or 0, _note('replaced').get('sw') or 0),
            _note('replaced').get('whole') and _note('replaced').get('shown'))
        eq('[%s] a GPS drop is said on the row, after the Pi' % _pn,
           _note('gpsDrop').get('text'), 'HOT 85°C · dropped · left the dropoff')
        ok_('[%s] ...whole (%dpx of %dpx)'
            % (_pn, _note('gpsDrop').get('w') or 0, _note('gpsDrop').get('sw') or 0),
            _note('gpsDrop').get('whole') and _note('gpsDrop').get('shown'))
        # The note is a word off a heartbeat. With the socket gone there is no
        # heartbeat, and the row says so instead of a GPS state from before.
        eq('[%s] a dropped socket takes the note down with it (%r)'
           % (_pn, ((_h.get('dropped') or {}).get('conn') or {}).get('text')),
           (_note('dropped').get('hidden'),
            (((_h.get('dropped') or {}).get('conn') or {}).get('text') or '')
            .startswith('reconnecting')), (True, True))

    # --- the snapshot at load is a snapshot ------------------------------
    sn = got.get('snap') or {}
    ok_('the snapshot was measured', bool(sn))
    if sn:
        # /api/status said the scanner was not running at the moment the page
        # loaded — the seconds of a restart. The stream is the scanner
        # talking, and that wins from then on.
        ok_('a page loaded during a restart says so at first (%r)' % sn['seeded'].get('conn'),
            'not running' in (sn['seeded'].get('conn') or ''))
        # The replay carries the reading's age, not the heartbeat's; the
        # heartbeat was 900ms ago per the snapshot, so nothing is stale.
        ok_('...a replayed reading does not put the scanner fifteen seconds in the past (%r)'
            % sn['afterReplay'].get('conn'),
            'nothing from the scanner' not in (sn['afterReplay'].get('conn') or ''))
        ok_('...and a replay alone is not the scanner running',
            'not running' in (sn['afterReplay'].get('conn') or ''))
        ra = got.get('replayAlone') or {}
        ok_('with the scanner running, a replayed reading leaves the heartbeat clock alone (%r)'
            % ra.get('conn'), ra and 'nothing from the scanner' not in (ra.get('conn') or ''))
        ok_('...and the dot lit', ra.get('dot'))
        # Between offers the reader is idle, not broken: a still screen
        # submits no read. The line said "nothing has been read for 30s" over
        # a detail line saying there was simply no card — for most of the time
        # the driver spends waiting for work.
        ic = got.get('idleConn') or {}
        ok_('between offers the page says there is no card (%r)'
            % ic.get('detail'), 'no offer on screen' in (ic.get('detail') or ''))
        no_('...and the connection line does not call that a reader fault (%r)'
            % ic.get('conn'), 'nothing has been read' in (ic.get('conn') or ''))
        eq('...it says the scanner is up', ic.get('conn'), 'scanner reading')
        ok_('...with the dot lit', ic.get('dot'))
        ok_('...but a heartbeat is (%r)' % sn['afterHeartbeat'].get('conn'),
            'not running' not in (sn['afterHeartbeat'].get('conn') or ''))
        ok_('...and lights the dot', sn['afterHeartbeat'].get('dot'))
        # The reply to Dropoff says the order is gone; the bar follows it.
        eq('with an order in the car the Drop button is on the bar', sn.get('dropBefore'), False)
        eq('...and goes when the dropoff reply says the order is no longer held',
           sn.get('dropAfterDest'), True)
        # A mark the journal could not take does not look like one nobody made.
        ok_('a mark the journal refused says so on the button (%r)' % sn['tookAfterFail'].get('text'),
            'not saved' in (sn['tookAfterFail'].get('text') or '') and sn['tookAfterFail'].get('failed'))
        eq('...and the mark carried the offer it names, for a server that has forgotten it',
           ((sn.get('markBody') or {}).get('offer') or {}).get('id'), 'o-1')
        # ...but it belongs to that press and that card, and to nothing after.
        # One dropped POST used to make the panel report a failed write on
        # every card for the rest of the shift, on offers nobody had touched,
        # with a title inviting a retry that would have written a real mark
        # against the wrong job.
        nxt = sn.get('tookNextCard') or {}
        ok_('the next card is not reported as a write that failed (%r)' % nxt.get('text'),
            'not saved' not in (nxt.get('text') or ''))
        ok_('...and is not painted as failed', not nxt.get('failed'))
        ok_('...and is offered on its own terms (%r)' % nxt.get('text'),
            '14.25' in (nxt.get('text') or ''))
        ok_('...without inviting a retry of somebody else\'s failure (%r)' % nxt.get('title'),
            'retry' not in (nxt.get('title') or '').lower())
        # The same on the other button: a refused Drop says so...
        fail_drop = sn.get('dropAfterFail') or {}
        ok_('a refused drop says so on its button (%r)' % fail_drop.get('text'),
            'failed' in (fail_drop.get('text') or '').lower() or fail_drop.get('failed'))
        # ...keeps saying it while that same order is still being carried, or
        # the retry the driver needs disappears off the one press that failed.
        same_hold = sn.get('dropSameHold') or {}
        ok_('...and goes on saying it while that order is still in the car (%r)'
            % same_hold.get('text'),
            'failed' in (same_hold.get('text') or '').lower() or same_hold.get('failed'))
        # ...and stops saying it once a different order is in the car.
        nxt_hold = sn.get('dropNextHold') or {}
        ok_('the next order in the car is not reported as a failed drop (%r)'
            % nxt_hold.get('text'), 'failed' not in (nxt_hold.get('text') or '').lower())
        ok_('...nor painted as one', not nxt_hold.get('failed'))
        # ...and a refusal on the order now being carried stays with THAT one.
        second = sn.get('dropSecondFail') or {}
        ok_('a second refusal is filed against the order it happened on (%r)'
            % second.get('text'),
            'failed' in (second.get('text') or '').lower() or second.get('failed'))
        # Set box borrows the scene and gives the phone view back.
        ok_('the page lands in the phone view', sn['viewBefore'].get('phone'))
        ok_('Set box switches to the scene to draw on', not sn['viewDrawing'].get('phone'))
        eq('...without rewriting the remembered view', sn['viewDrawing'].get('stored'), None)
        ok_('...and Cancel brings the phone view back', sn['viewAfter'].get('phone'))

        # The box is drawn on the SCENE and sent as fractions of the camera
        # frame. The phone view is one rectangle out of that frame, flattened
        # and blown up, so the same drag lands somewhere else entirely — and
        # "Read this box" re-checked only that the box was big enough. A box
        # accepted, a quad moved, the scanner reading a patch of car door, and
        # a green "box sent" on the glass.
        # Two boxes. The screen first, then the cards inside it; offers are
        # read in the card box and ⌖ reads the whole screen box.
        two = sn.get('two') or {}
        ok_('the two-box drawing was driven', two.get('dragged'))
        if two.get('dragged'):
            st, nx, cd = two.get('start') or {}, two.get('next') or {}, two.get('carded') or {}
            ok_('Set box asks for the whole screen first (%r)' % st.get('hint'),
                'whole phone screen' in (st.get('hint') or ''))
            ok_('...and moves on to the card box rather than sending (%r)' % st.get('label'),
                'card box' in (st.get('label') or ''))
            ok_('after Next the screen box stays on the picture', nx.get('screen'))
            ok_('...the card box is asked for (%r)' % nx.get('hint'),
                'offer cards' in (nx.get('hint') or ''))
            eq('...nothing can be sent until one is drawn', nx.get('disabled'), True)
            ok_('...and the screen box alone is offered instead', nx.get('skip'))
            eq('a card box drawn inside it can be sent', cd.get('disabled'), False)
            bodies = two.get('bodies') or []
            eq('each press sent one request', len(bodies), 2)
            near = lambda a, b: (isinstance(a, list) and len(a) == len(b)
                                 and all(abs(x - y) < 0.02 for x, y in zip(a, b)))
            if len(bodies) == 2:
                ok_('the screen box goes as fractions of the camera frame (%r)'
                    % bodies[0].get('box'), near(bodies[0].get('box'), [0.2, 0.1, 0.6, 0.8]))
                ok_('...the card box as fractions of the SCREEN box, clamped to it (%r)'
                    % bodies[0].get('card'),
                    near(bodies[0].get('card'), [0.0, 0.5, 1.0, 0.25]))
                ok_('the screen box alone goes with no card box (%r)' % bodies[1],
                    near(bodies[1].get('box'), [0.2, 0.1, 0.6, 0.8])
                    and 'card' not in bodies[1])
            _ag = two.get('again') or {}
            eq('Set box pressed again inside the "box sent" line\'s six seconds keeps '
               'its instruction past them',
               (_ag.get('drawing'), _ag.get('hint')),
               (True, 'drag a box around the whole phone screen'))

        lw = sn.get('lockedWhileDrawing') or {}
        ok_('the drawing starts on the scene', lw.get('phoneBefore') is False)
        eq('...and the view cannot be switched back while a box is being drawn',
           lw.get('disabled'), True)
        eq('...so pressing it anyway changes nothing',
           lw.get('phoneAfter'), lw.get('phoneBefore'))
        ok_('...with the button saying why (%r)' % (lw.get('title') or ''),
            'cancel first' in (lw.get('title') or ''))
        # ...and given back afterwards, or the button is broken from then on.
        eq('the view can be switched again once the drawing ends',
           sn['viewAfter'].get('viewEnabled'), True)

    # --- ▣ Set box on every screen it is drawn on ---------------------------
    #
    # The owner's 7 Nov snap: the drawing's instruction a few letters wide
    # between the scene picture and the card, its buttons under the card, and
    # "I cant confirm the box". See the driver's section of the same name.
    every = got.get('drawEvery') or {}
    _near = lambda a, b: (isinstance(a, list) and len(a) == len(b)
                          and all(abs(x - y) < 0.02 for x, y in zip(a, b)))
    if FRAMES.get('landscape') and FRAMES.get('portrait'):
        eq('the drawing was driven at every screen, from every view',
           sorted(every), sorted('%s %s' % (s[0], f) for s in DRAW_SIZES
                                 for f in ('scene', 'screen', 'map')))
    for where in sorted(every):
        d = every[where]
        if d.get('from') == 'map':
            ok_('%s: Map view was reached to press Set box from' % where, d.get('toMap'))
        if d.get('from') == 'screen':
            ok_('%s: the phone view was up when Set box was pressed' % where,
                d.get('phoneFirst'))
        ok_('%s: ▣ Set box could be pressed' % where, d.get('setBox'))
        for step, label in (('start', 'the screen box'), ('card', 'the card box')):
            s = d.get(step) or {}
            ok_('%s, %s: drawing' % (where, label), s.get('drawing'))
            h = s.get('hint') or {}
            ok_('%s, %s: the instruction is up (%r)' % (where, label, h.get('text')),
                h.get('text'))
            for el in [h] + (s.get('buttons') or []):
                name = el.get('id') or 'drawHint'
                ok_('%s, %s: %s (%r) on the glass and inside the pane'
                    % (where, label, name, el.get('text')),
                    el.get('onGlass') and el.get('inPane'))
                ok_('%s, %s: %s whole in its own box' % (where, label, name), el.get('whole'))
                # Nine rivers across it, so nothing — the card above all —
                # is drawn over any of it.
                ok_('%s, %s: %s is what a press on it reaches, nothing over it'
                    % (where, label, name), el.get('hit'))
            want = (['drawUse', 'drawCancel'] if step == 'start'
                    else ['drawUse', 'drawSkip', 'drawCancel'])
            eq('%s, %s: the buttons this step offers' % (where, label),
               [b.get('id') for b in s.get('buttons') or []], want)
            short = [(b.get('id'), b.get('height')) for b in s.get('buttons') or []
                     if (b.get('height') or 0) < 44]
            eq('%s, %s: every button at least 44px tall, a fingertip' % (where, label),
               short, [])
            p = s.get('pic') or {}
            ok_('%s, %s: the picture on the glass, inside the pane, nothing over it (%r)'
                % (where, label, p.get('box')),
                p.get('onGlass') and p.get('inPane') and p.get('hit'))
            # A drag is sent as fractions of the picture's BOX (at()), so the
            # box has to be the picture: a letterboxed box sends fractions of
            # the black bands too.
            ok_('%s, %s: the picture\'s box has the picture\'s own shape (%r)'
                % (where, label, p.get('shape')),
                abs((p.get('shape') or 0) - 1) < 0.02)
        st, cd, ce = d.get('start') or {}, d.get('card') or {}, d.get('carded') or {}
        # Neither the picture nor the green button moves between the steps:
        # the card box is drawn on the picture the screen box was, and
        # "✓ Read both boxes" is under the point the press on Next just
        # landed on — narrower, with No card box beside it, but on the same
        # row and from the same edge.
        eq('%s: the picture has not moved by the card box' % where,
           (cd.get('pic') or {}).get('box'), (st.get('pic') or {}).get('box'))
        _u0, _u1 = st.get('use') or [0, 0, 0, 0], cd.get('use') or [0, 0, 0, 0]
        _at = (_u0[0] + _u0[2] / 2, _u0[1] + _u0[3] / 2)
        ok_('%s: ...and ✓ Read both boxes is under where Next was pressed (%r in %r)'
            % (where, [round(v) for v in _at], [round(v) for v in _u1]),
            _u1[0] <= _at[0] <= _u1[0] + _u1[2] and _u1[1] <= _at[1] <= _u1[1] + _u1[3])
        ok_('%s: a screen box was dragged and Next pressed' % where,
            d.get('dragged') and d.get('next'))
        ok_('%s: ...and No card box is offered with the card box asked for (%r)'
            % (where, (cd.get('hint') or {}).get('text')),
            'offer cards' in ((cd.get('hint') or {}).get('text') or '')
            and 'drawSkip' in [b.get('id') for b in cd.get('buttons') or []])
        ok_('%s: the dashed screen box is drawn where the screen box is (%r)'
            % (where, ce.get('dashed')), _near(ce.get('dashed'), [0.2, 0.1, 0.6, 0.8]))
        skip_ = d.get('from') == 'screen'
        ok_('%s: %s pressed' % (where, 'No card box' if skip_ else '✓ Read both boxes'),
            d.get('sent'))
        bodies = d.get('bodies') or []
        eq('%s: one request reached the rig' % where, len(bodies), 1)
        if len(bodies) == 1:
            ok_('%s: the screen box as fractions of the picture (%r)'
                % (where, bodies[0].get('box')), _near(bodies[0].get('box'), [0.2, 0.1, 0.6, 0.8]))
            if skip_:
                ok_('%s: ...and no card box with it' % where, 'card' not in bodies[0])
            else:
                ok_('%s: ...and the card box as fractions of the screen box (%r)'
                    % (where, bodies[0].get('card')),
                    _near(bodies[0].get('card'), [0.0, 0.5, 1.0, 0.25]))
        eq('%s: the drawing ends once the box is taken' % where,
           (d.get('after') or {}).get('drawing'), False)

    # --- the phone view is for a picture of a phone ------------------------
    land = got.get('frame landscape') or {}
    port = got.get('frame portrait') or {}
    if land and port:
        ok_('the page lands in the phone mode', land.get('phoneMode') == 'true')
        ok_('...and a landscape scene arrived (%rx%r)' % (land.get('imgW'), land.get('imgH')),
            (land.get('imgW') or 0) > (land.get('imgH') or 0))
        ok_('...which is not laid out as a phone', not land.get('phoneLayout'))
        ok_('...so the verdict keeps its width (%rpx)' % land.get('verdictW'),
            (land.get('verdictW') or 0) >= 300)
        ok_('...and the caption says the rig is still finding the phone (%r)' % land.get('note'),
            'finds the phone' in (land.get('note') or ''))
        ok_('a portrait phone is laid out as one', port.get('phoneLayout'))
        ok_('...with the flattened-phone caption', 'flattened' in (port.get('note') or ''))

    # --- a stream that never delivers ---------------------------------------
    _ds = got.get('deadStream') or {}
    eq('[dead stream] the stream was asked for once, and never answered',
       (_ds.get('asked') or {}).get('stream'), 1)
    ok_('[dead stream] ...so after four seconds the pane asks for stills (%r)' % _ds,
        (_ds.get('asked') or {}).get('still', 0) >= 1
        and '/api/frame.jpg' in (_ds.get('src') or ''))
    ok_('[dead stream] ...and a picture is on it', (_ds.get('w') or 0) > 0 and not _ds.get('gone'))

    # --- a rig with no frame to give --------------------------------------
    _nf = got.get('noFrame') or {}
    ok_('[no frame] every still a 404 for three seconds: the panel asks again, backing off '
        '(%r asked; at the 30 ms floor it was 50 to 90)' % _nf.get('refused'),
        1 <= (_nf.get('refused') or 0) <= 15)
    ok_('[no frame] ...and once the rig has a frame again the picture is on the pane '
        'within the backoff\'s second and a load (%rms)' % _nf.get('backMs'),
        (_nf.get('w') or 0) > 0 and (_nf.get('backMs') or 99999) <= 3000)
    ok_('[no frame] ...and from then at the stills\' own rate (%r in two seconds)'
        % _nf.get('given'), (_nf.get('given') or 0) >= 8)

    # --- a lost first status, and a stream the browser gave up on --------
    _ls = got.get('lostSeed') or {}
    eq('a first status lost to a 503 is asked again, once, and then left alone '
       '(%r)' % _ls, (_ls.get('afterSeed'), _ls.get('settled')), (2, 2))
    eq('a stream the browser closed for good is built again within the backoff\'s '
       'first two seconds (%r)' % _ls, (_ls.get('made0'), _ls.get('made1')), (1, 2))

    # --- a reading with no verdict, and what it did read -----------------
    #
    # A card under the reader with its pay cut off by the card box, and the
    # line under the verdict saying there was no offer on screen. What it says
    # now is what the reading got, with no figure and no verdict, because none
    # was reached — and it may not claim a card either, since the app's zone
    # prompt reads exactly the way a card missing its pay does.
    nv = got.get('noVerdict') or {}
    eq('every reading with no verdict was measured', sorted(nv),
       ['blank', 'clipped', 'cutpay', 'cutpaynow', 'deadlineonly', 'map', 'nav', 'notime',
        'pickuponly', 'planner', 'zone'])
    # What it read is said under CHECK THE PHONE, in the card, when the
    # reading has something of an offer card on it (a payout the box cut, a
    # payout with no time, a deadline or a place with no payout); else on the
    # line under the card, as it always was (card-words.js phoneSaid). The
    # sentences are the same either way.
    _said = lambda k: ((nv.get(k) or {}).get('why') or (nv.get(k) or {}).get('detail') or '')
    _PHONE = ('cutpaynow', 'notime', 'deadlineonly', 'pickuponly', 'clipped')
    cut = _said('cutpay')
    no_('the 8 Oct Est. delivery card the box cut the pay off is not called '
        '"no offer on screen" (%r)' % cut, 'no offer on screen' in cut)
    ok_('...it says no pay was read, off the distance alone, as the rig sent it',
        cut.startswith('no pay read'))
    ok_('...and names the box as the thing that may have cut it off',
        'box may cut it off' in cut)
    eq('...and the same card as the parser reads it now, deadline and both ends, '
       'says the same', _said('cutpaynow'), cut)
    notime = _said('notime')
    ok_('a card whose pay read and time did not says exactly that (%r)' % notime,
        notime.startswith('pay, no time'))
    ok_('...and names the box for it too', 'box may cut it off' in notime)
    zone = _said('zone')
    ok_('a zone prompt, whose wait reads as minutes, is a reading with no pay (%r)'
        % zone, zone.startswith('no pay read'))
    alone = _said('deadlineonly')
    ok_('a reading with the deadline alone is a reading with no pay (%r)' % alone,
        alone.startswith('no pay read'))
    alone = _said('pickuponly')
    ok_('...and so is one with the pickup alone (%r)' % alone,
        alone.startswith('no pay read'))
    # The one card the rig KNOWS the box cut: the reader found its payout flush
    # against the top edge and dropped the parse, so the reading is as empty as
    # BLANK's and only `clipped` tells them apart.
    clipped = _said('clipped')
    ok_('a card the reader dropped for a payout at the box\'s edge says so, not '
        '"no offer on screen" (%r)' % clipped,
        clipped.startswith('pay at the box edge'))
    ok_('...and that the pay was not trusted, rather than that none was read',
        'not trusted' in clipped)
    # What the panel says under a navigation screen, which is most of every
    # delivery: measured, so it is said on purpose and its hedge is held.
    nav = _said('map')
    ok_('Uber\'s map screen, as the corpus reads it, is a reading with no pay (%r)'
        % nav, nav.startswith('no pay read'))
    # The navigation and the planner of an order taken, typed so by the reader
    # (`screen`): no offer is on the phone, and the box is not the remedy.
    for key in ('nav', 'planner'):
        said = _said(key)
        ok_('[taken screen] %s says no offer is on screen, not that the box may '
            'cut one (%r)' % (key, said), said.startswith('scanner running, no offer on screen'))
    for key in ('cutpay', 'cutpaynow', 'notime', 'zone', 'deadlineonly', 'pickuponly',
                'clipped', 'map', 'nav', 'planner'):
        s_ = nv.get(key) or {}
        said = _said(key)
        # "a card's pay" is a card the box MAY have cut; what is refused is the
        # line saying one is there.
        no_('...and %s never says a card is there (%r)' % (key, said),
            re.search(r"\bcards? (is|are|in view|on (the )?screen)\b|\bcard (up|showing)\b",
                      said))
        # No verdict on any of them. The ones with an offer card's words say
        # CHECK THE PHONE — where to look, not a verdict: no fill, no rate, no
        # figure — and the rest WAITING FOR AN OFFER, as before: the map's
        # route chips, the zone prompt's wait and the 8 Oct card as that day's
        # parser read it (its distance alone) are what a turn arrow reads as.
        eq('...no verdict on %s, which has none' % key,
           (s_.get('label'),
            sorted(set((s_.get('verdict') or '').split())
                   & {'empty', 'go', 'warn', 'no', 'doubt', 'fault'})),
           ('CHECK THE PHONE' if key in _PHONE else 'WAITING FOR AN OFFER', ['empty']))
        eq('...no figure painted for %s' % key, s_.get('painted'), [])
        no_('...nor a digit in what is said (%s, %r)' % (key, said),
            re.search(r'\d', said))
        if key in _PHONE:
            eq('...and the reason is not said twice, on the card and under it (%s)' % key,
               s_.get('detail'), '')
    blank = _said('blank')
    ok_('a reading that got nothing still says there is no offer on screen (%r)'
        % blank, blank.startswith('scanner running, no offer on screen'))

    # --- the status row, when the rig writes an offer --------------------
    #
    # Counted at the door: every /api/today the page made.
    so = got.get('soon') or {}
    ok_('the status row was measured around written offers', bool(so))
    if so:
        eq('the figures are asked for once at load', so.get('atLoad'), 1)
        eq('...twelve offer lines in one go ask nothing at once', so.get('inBurst'), 1)
        eq('...nor four seconds on', so.get('fourSeconds'), 1)
        eq('...and ask once, five seconds after the first', so.get('fiveSeconds'), 2)
        ok_('...whose answer reaches the row (%r)' % so.get('row'),
            '2 offers' in (so.get('row') or ''))
        eq('...and only once for the whole burst', so.get('later'), 2)
        ok_('the Took press was made', so.get('markClicked'))
        eq('a mark inside the window asks', so.get('marked'), 3)
        eq('...and answers the ask the offer left pending rather than being one '
           'of two', so.get('afterMark'), 3)
        eq('a tab nobody is looking at does not ask when an offer is written',
           so.get('hidden'), 3)
        eq('...and asks on its first tick once it is shown', so.get('shown'), 4)

    # --- what the shift adds up to, on the row under the verdict ---------
    first = got.get('shiftFirst') or {}
    ok_('the shift line was measured', bool(first))
    if first:
        # It is not about the offer on screen, so it must not wait for one:
        # this is read before any card has arrived.
        ok_('the shift shows before any card has', first.get('shown'))
        # The row carries how many were taken, what they came to and the
        # median ("2 taken · $48 · $21/hr", the owner's words of Nov 2026),
        # and the rest is behind "…": the same figures, fewer words. "for" and
        # "net" are the day header's words for the same two numbers, and
        # the count of offers and the set-aside were already what a small
        # screen lost first (see the ordering checks below).
        eq('...the row saying how many were taken, what they came to and the median',
           first.get('text'), '2 taken \u00b7 $48 \u00b7 $21/hr')
        ok_('...and the whole line behind "…", saying how many offers',
            '9 offers' in (first.get('full') or ''))
        ok_('...how many were set aside rather than dropping them',
            'set aside' in (first.get('full') or ''))
        ok_('...how many were marked taken', '\u2713 2' in (first.get('full') or ''))
        # ...as ticks. `took` is the count of offers the driver MARKED, and on
        # the real week's two busiest days that was 10 against 41 green cards
        # and 12 against 54. "took 10 for $140" reads as the evening's
        # takings; "taken" is the Took button's own word for its presses.
        no_('...as "taken", the button\'s word, never "took 10 for $140"',
            'took' in (first.get('text') or '') + (first.get('full') or ''))
        ok_('...and the median rate', '$21/hr' in (first.get('text') or ''))
        # What the taken ones were worth. This check used to forbid any dollar
        # total here, and its reason still stands: `pay` is what the card
        # offered, and a GROSS sum beside a net median is the sentence the
        # offers page was corrected for. What is printed now is net — pay less
        # the running cost each row recorded, off the same rows the count comes
        # from, the same rule as the offers page's "✓ 6 for $48.00" — and
        # says so. "Offered" is still the word that must not appear.
        ok_('...and what they were worth, net, in the day header\'s own words',
            '\u2713 2 for $48 net' in (first.get('full') or ''))
        ok_('...never as what was offered',
            'offered' not in (first.get('text') or '') + (first.get('full') or ''))
        ok_('...and still only one rate on the line, and behind "…"',
            (first.get('text') or '').count('/hr') == 1
            and (first.get('full') or '').count('/hr') == 1)
        # The money before the count. The line is one line, cut with an
        # ellipsis where it does not fit, and it does not fit on the 480px
        # hat or a phone: measured against a fortnight of offers, 392px of
        # text in 223px on the hat and 314px in 172px on the phone, and what
        # was cut was the tail — "took 2 for $27 net · median $20/hr", the two
        # figures a driver glances down for. They lead now, so what the
        # ellipsis takes is the count of offers and the set-aside figure.
        text = first.get('full') or ''
        ok_('...with what was taken before how many offers there were',
            '\u2713' in text and 'offers' in text
            and text.index('\u2713') < text.index('offers'))
        ok_('...and the median before them too',
            '/hr' in text and text.index('/hr') < text.index('offers'))
        # On the glass and on one line, on the panel this is bolted to.
        ok_('...on one line', first.get('oneLine'))
        eq('...and the connection message beside it still on one',
           first.get('connLines'), 1)
        ok_('...without widening the panel', first.get('fits'))
        ok_('...at a size that can be read from the driving seat (%spx)'
            % first.get('size'), (first.get('size') or 0) >= 12)

    after = got.get('shiftAfterMark') or {}
    ok_('the shift line after a mark was measured', bool(after))
    if after:
        # Two figures forty pixels apart, about the same act the driver just
        # performed. If the count does not follow the button they contradict
        # each other on the panel.
        eq('...and the count is asked for again when an offer is marked',
           got.get('shiftAsked'), 2)
        ok_('...so the taken figure follows the button',
            (after.get('text') or '').startswith('3 taken \u00b7 $62'))
        ok_('...and the money with it, behind "…" too',
            '\u2713 3 for $62 net' in (after.get('full') or ''))

    # A number that cannot be right is not printed. Each of these is a state
    # where the count would look perfectly plausible and be wrong.
    for key, must in (('clock', 'clock'),
                      ('unreadable', 'could not be read'),
                      ('rolled', 'rolled')):
        slot = got.get('shift_' + key) or {}
        ok_('the %s state was measured' % key, bool(slot))
        if slot:
            ok_('...and says so rather than counting (%s)' % key,
                must in (slot.get('text') or ''))
            ok_('...and prints no offer count (%s)' % key,
                'offer' not in (slot.get('text') or '') + (slot.get('full') or ''))

    # An older build has no such route and answers text/plain, so .json()
    # rejects. Asserting a hidden line on a page that never got an answer proves
    # nothing — it starts hidden. The property is that figures which WERE on the
    # panel come off it once they cannot be vouched for.
    before, lost = got.get('shiftBefore') or {}, got.get('shiftLost') or {}
    ok_('the shift line was on the panel first', bool(before))
    if before:
        ok_('...showing a shift', '7 offers' in (before.get('full') or ''))
        # A request that FAILED says so. The row used to be hidden here too,
        # and at three minutes a poll one dropped request blanked the only
        # takings figure on the panel — a blank that reads exactly like a
        # night with nothing in it.
        failed = got.get('shiftFailed') or {}
        eq('...and the 500 really was asked for', got.get('shiftFailedAsks'), 2)
        no_('a failed request for the figures leaves the row on the panel',
            failed.get('hidden'))
        ok_('...naming the failure (%r)' % (failed.get('text') or ''),
            'could not be fetched' in (failed.get('text') or ''))
        no_('...without the old figures standing beside it, or behind "…"',
            'offer' in (failed.get('text') or '') + (failed.get('full') or '')
            or '$' in (failed.get('text') or '') + (failed.get('full') or ''))
        eq('...and the 404 ask really happened', got.get('shiftLostAsks'), 3)
        ok_('...and it comes off when the figures can no longer be had',
            lost.get('hidden'))

    # Offers the rig recorded before its clock was set are stamped 1970 and
    # cannot fall inside any day window. That is true of every day forever, so
    # naming them on a line about today was a suffix that never cleared and
    # blamed this shift for rows from some past boot. The count stays in the
    # response; it is not a figure for this row.
    early = got.get('shift_early') or {}
    ok_('the pre-clock state was measured', bool(early))
    if early:
        ok_('...and an all-time tally is not printed on a line about today',
            'before the clock' not in (early.get('text') or '') + (early.get('full') or ''))
        ok_('...while today\'s own figures still are',
            '3 offers' in (early.get('full') or ''))
        # This stub carries no `earned` — it is the shape a server one release
        # behind answers with — and the count has to stand alone as it always
        # did, not print "for $undefined" or "for $NaN".
        ok_('...and a server that sends no total leaves the count alone (%r)'
            % (early.get('text') or '')[-30:],
            (early.get('text') or '').split(' \u00b7 ')[0] == '1 taken'
            and all('/hr' in p for p in (early.get('text') or '').split(' \u00b7 ')[1:])
            and ' for $' not in (early.get('full') or ''))

    # A net below zero, signed the way every other figure on these pages is.
    # The first version printed "$-1".
    neg = got.get('shift_negative') or {}
    ok_('the negative-net state was measured', bool(neg))
    if neg:
        ok_('...and prints the sign before the dollar (%r)' % (neg.get('text') or '')[-24:],
            '\u2713 1 for -$1 net' in (neg.get('full') or '')
            and (neg.get('text') or '').startswith('1 taken \u00b7 -$1'))
        ok_('...never as $-1', '$-' not in (neg.get('text') or '') + (neg.get('full') or ''))

    # ...and the median, which had its own copy of the same slip. A shift of
    # short, far offers with a running cost set puts this below zero.
    red = got.get('shift_redshift') or {}
    ok_('the below-zero median was measured', bool(red))
    if red:
        # Said "median -$12/hr" until the figure was moved in front of its own
        # noun. The sign rule is what this check is about and is unchanged; the
        # words around it moved because a bare "median" one separator after
        # "took 1 for -$1 net" read as the rate of that one job.
        ok_('the shift median is signed before the dollar (%r)'
            % (red.get('text') or '')[-34:],
            (red.get('text') or '').endswith(' \u00b7 -$12/hr')
            and '-$12/hr an offer' in (red.get('full') or ''))
        ok_('...never as $-12', '$-' not in (red.get('text') or ''))
        # Whole dollars, which is what this line has always shown: a median
        # read at a glance from the driving seat does not want a decimal.
        ok_('...and still in whole dollars', '-$12.0' not in (red.get('text') or ''))


    # --- a rig that stopped an hour ago does not look live --------------
    #
    # The seed and the SSE replay both hand the page the last reading. It used
    # to start its own staleness clocks at zero for both, so a dead rig's
    # verdict was painted at full confidence — twelve seconds before it dimmed,
    # twenty before anything said how old it was — on every load, and again on
    # every reconnect for as long as the tab stayed open.
    stale = got.get('stale') or {}
    ok_('the seeded verdict was measured', bool(stale.get('detail')))
    if stale.get('detail'):
        ok_('an hour-old reading is marked stale on load', stale.get('dimmed'))
        ok_('...and says how long ago it was read',
            'ago' in (stale['detail']['text'] or ''))
        ok_('...in something other than seconds-since-page-load',
            's ago' in (stale['detail']['text'] or '')
            and ' 0s ago' not in (stale['detail']['text'] or ''))

    # A page that has just opened knows the last offer only from the seed: the
    # socket replays the last *reading*, and a driver who accepted on the phone
    # gets back to this screen after the card has already gone. A stale verdict
    # and a markable offer are different things — the verdict is dimmed above
    # because it may no longer be true, while which offer was last written is a
    # fact that does not go off.
    seed_took = got.get('seedTook') or {}
    ok_('the seeded mark control was measured', bool(seed_took))
    if seed_took:
        ok_('a page opened after the card has gone can still mark it',
            not seed_took.get('hidden'))
        ok_('...and is named after the offer it would mark',
            '9.75' in (seed_took.get('text') or ''))
        # ...and remembers that it was already marked. Without this the button
        # forgot every reload and offered to mark an offer the shift count on
        # the same row had already counted.
        eq('...and a mark already on the record survives the reload',
           seed_took.get('pressed'), 'true')
        ok_('...showing it as marked rather than offering again',
            (seed_took.get('text') or '').startswith('✓'))

    replay = got.get('replay') or {}
    ok_('the replayed verdict was measured', bool(replay.get('detail')))
    if replay.get('detail'):
        ok_('a reconnect does not make an old reading fresh again',
            replay.get('dimmed'))

    # ...and a real read clears it. The point is an accurate clock, not a
    # permanently pessimistic one — a page that never trusts a verdict is as
    # useless as one that always does.
    fresh = got.get('fresh') or {}
    ok_('the live reading was measured', bool(fresh.get('detail')))
    if fresh.get('detail'):
        ok_('a genuine read is not stale', not fresh.get('dimmed'))
        # The age used to appear only once a reading had gone stale, which is
        # the moment it is least useful: the card is already dimmed and the
        # driver has already stopped believing it. It is on the line always
        # now, so this says what a fresh one reads as rather than that it reads
        # as nothing — "does not carry an age" would still pass on "just now",
        # which is an age, and would have gone on passing on "0s ago".
        eq('...and a fresh one says so in words ("now", for its first ten seconds)',
           (fresh['detail']['text'] or '').split(' · ')[0], 'now')
        ok_('...rather than counting from zero',
            's ago' not in (fresh['detail']['text'] or ''))

    # Legible as itself, which for a figure sharing a line with four
    # diagnostics is not the same as being present. Set in the same grey at the
    # same weight, "12s ago" and "1517ms" are two of five `·`-separated
    # fragments and the eye has to read the line to find the one it wanted.
    aged = fresh.get('age') or {}
    ok_('the age has an element of its own', bool(aged))
    if aged:
        ok_('...at the front of the line', aged.get('first'))
        # ...but no longer louder than them. Bold at full strength it was the
        # highest-contrast small text on the glass (17.4:1, over figures at
        # 5.2), changing every second at the edge of the card (the panel
        # audit, Nov 2026). In the line's own grey and weight now; found by
        # being first, not by being bright.
        eq('...in the line\'s own grey and weight, not brighter than the figures',
           (aged.get('colour'), aged.get('weight')), (aged.get('lineColour'), aged.get('lineWeight')))
    # ...and it moves in ten-second steps, so three seconds on it still says
    # what it said: the "[old map-view.js]" check below holds it counting on to
    # "10s ago" with nothing arriving.
    later = (got.get('aged') or '').strip()
    eq('the age does not tick every second: three seconds on, still (%r)' % later,
       later, 'now')

    # The whole point of the notice case: a card whose distance could not be
    # read carries a notice for its entire life, and that is exactly when the
    # raw rate is the only rate there is.
    for panel, _w, _h in PANELS:
        r = got.get('%s uncertain' % panel)
        if not r:
            continue
        ok_('%s: an unreadable distance is still announced' % panel,
            r['warn']['shown'])
        ok_('%s: ...and the raw rate survives the announcement' % panel,
            r['raw']['shown'])

    # --- the map mode -------------------------------------------------------
    #
    # The one mode on this panel that reaches the network, and the only place
    # on it where a number comes off a geocoded point rather than off the card.
    # Both of those are things this project spends a file arguing against, so
    # both are pinned here.
    before = got.get('mapBefore') or {}
    # THE privacy check. Some of these places are where customers live, the rig
    # never sends them anywhere itself, and the press is the whole of the
    # driver's consent. A page that looked them up on load would have taken
    # that decision away without anybody noticing it had one.
    eq('nothing is looked up before the button is pressed',
       len(before.get('asked') or []), 0)
    ok_('...and the pane is a picture until then', not before.get('mapShown'))

    # How a driver finds this mode at all: there is no new button in the bar
    # to discover. The bar holds six and ▤ Offers already cost ▣ Set box its
    # slot in the fullest state, so the map is a third position on a control
    # that was already there — and the label is the only thing that says so.
    mid = got.get('mapMid') or {}
    ok_('the picture pane offers the scene first (%r)' % before.get('label'),
        'Scene' in (before.get('label') or ''))
    ok_('...and the scene offers the map next (%r)' % mid.get('label'),
        'Map' in (mid.get('label') or ''))
    eq('...with still nothing looked up on the way there',
       len(mid.get('asked') or []), 0)

    on = got.get('mapOn') or {}
    ok_('...and once there the pane is a map', on.get('mapShown'))
    # Both at once is the failure a swap exists to avoid: two dense images over
    # each other in a 269px pane make neither readable, and the picture's whole
    # job is letting the figures be checked against what the card said.
    ok_('...instead of the picture, not over it', not on.get('imgShown'))
    eq('...drawn into the pane and not somewhere else', on.get('node'), 'liveMap')
    # A Leaflet map made while its pane is display:none measures a box of zero
    # and draws one tile in the corner for the rest of the session.
    ok_('...and measured once it is on screen (%r)' % on.get('sized'),
        (on.get('sized') or 0) >= 1)
    ok_('...off OpenStreetMap', 'openstreetmap' in (on.get('tiles') or ''))
    # These tiles are given away on the condition that it is shown, and a panel
    # being small is not an exemption.
    ok_('...with the attribution those tiles are given away on the condition of',
        'OpenStreetMap' in (on.get('attribution') or ''))
    # Remembered now (the owner, 19 Dec 2026), the public lookups held back
    # on a map that came back by itself (the stored-mode check above).
    eq('the map is written into the remembered view', on.get('stored'), 'map')

    # Closing the stream points the picture at a blank pixel, and a blank pixel
    # LOADS — so the frame handler runs while the map is up. Unguarded it
    # rewrites this line to "camera view · inset is what the reader sees", over
    # a map, for the whole of the second or two the lookups take.
    loading = got.get('mapWhileLoading') or {}
    ok_('the line says the map is loading, not what the camera is showing (%r)'
        % loading.get('note'),
        'camera view' not in (loading.get('note') or '')
        and "phone's screen" not in (loading.get('note') or ''))
    ok_('...and the map is already the pane while it loads', loading.get('mapShown'))
    # NOTHING geocoded is claimed while places are still in flight. A
    # place nobody has asked about yet and a place the geocoder answered
    # nothing for are the same empty slot in `found`, so the settled wording
    # over a half-walked card says "could not reach the geocoder for the
    # pickup" about a street whose question has not been sent. It is also
    # written through mapDrew, so coming back to that card restates it.
    ok_('...and no claim is made about a place still in flight (%r)'
        % (loading.get('note'),),
        'still asking' in (loading.get('note') or ''))
    ok_('...so the dead-spot sentence is not printed over a live lookup',
        'could not reach the geocoder' not in (loading.get('note') or ''))

    asked = on.get('asked') or []
    # Three places: this card's two ends and where the order in the car is
    # going. The third is what the driver's question is ABOUT — "would it be
    # mostly along the route I am going anyways".
    eq('the press asks about this card and the order in the car (%r)' % (asked,),
       len(asked), 3)
    ok_('...including where the held order ends',
        any('Gorrel Springs' in q for q in asked))

    marks = on.get('marks') or []
    fills = [m.get('fill') for m in marks]
    eq('four things are on the map', len(marks), 4)
    # The car first, because every other mark here is a guess and this one is
    # not: it is the rig's own GPS fix, taken when this card landed. A pickup pin
    # a long way from it is a pin to distrust whatever the geocoder said.
    ok_('the car is one of them, from the rig\'s own position (%r)' % (fills,),
        '#7aa2f7' in fills)
    _car = [m for m in marks if m.get('fill') == '#7aa2f7']
    # The card's own fix, taken when it landed and carried on the offer line —
    # not the newest journal row carrying one, which the stub puts at
    # (34.5, -44.9) and stamps newer than this card. askCar read that.
    ok_('the detour comes from the card\'s own fix, not the newest journal row '
        'that carries one (%r)' % (_car and _car[0].get('ll'),),
        _car and len(_car) == 1
        and abs(float(_car[0]['ll'][0]) - 34.010) < 0.001
        and abs(float(_car[0]['ll'][1]) + 44.600) < 0.001)
    ok_('...and the car pin says it is where the card came up, with its error '
        '(%r)' % (_car and _car[0].get('popup'),),
        _car and 'when this card came up' in (_car[0].get('popup') or '')
        and '±12 m' in (_car[0].get('popup') or ''))
    ok_('...and the pickup is drawn in the pickup colour', '#17c964' in fills)
    ok_('...and both dropoffs in the dropoff colour',
        len([f for f in fills if f == '#f5a524']) == 2)
    # ...and the two of them are not the same dot. They were: both
    # {radius: 9, fillOpacity: 1, fillColor: '#f5a524'}, byte for byte, so the
    # one comparison this map exists to let the driver make — where the order
    # in my car ends against where this one ends — could only be made by
    # clicking each dot in turn with a bluetooth mouse at the wheel.
    #
    # One rule covers all four marks: SOLID is part of the offer being decided,
    # a RING is context the driver did not choose just now. The car is already
    # drawn that way; the held order's destination is the other one.
    _amber = [m for m in marks if m.get('fill') == '#f5a524']
    ok_('...and the two amber pins can be told apart without clicking (%r)'
        % ([(m.get('radius'), m.get('op')) for m in _amber],),
        len(_amber) == 2
        and (_amber[0].get('radius'), _amber[0].get('op'))
            != (_amber[1].get('radius'), _amber[1].get('op')))
    _ringed = [m for m in _amber if m.get('op') == 0.35]
    ok_('...with the ring on the order already in the car',
        len(_ringed) == 1 and 'order in your car' in (_ringed[0].get('popup') or ''))
    ok_('...and the same ring on the car, so it is one rule and not two',
        _car and _car[0].get('radius') == 11 and _car[0].get('op') == 0.35)
    # Sized for the hat as well as the panel, with the letter inside: this
    # offer's pins 12 px solid, edged dark; the held order's end a 13 px ring
    # edged 4 px in its own amber; the car's ring as it was. They were 9 and
    # 11 with one dark edge, and nothing read the size or the edge.
    eq('the pins are 12 px solid edged dark, the held order\'s end a 13 px ring edged '
       '4 px in its own amber, the car\'s ring 11 px edged dark as before',
       sorted((m.get('radius'), m.get('op'), m.get('edge'), m.get('weight'))
              for m in marks),
       sorted([(12, 1, '#0b0d10', 3), (12, 1, '#0b0d10', 3),
               (13, 0.35, '#f5a524', 4), (11, 0.35, '#0b0d10', 3)]))
    ok_('each says which of the four it is (%r)'
        % ([m.get('popup') for m in marks],),
        any('order in your car' in (m.get('popup') or '') for m in marks)
        and any('pick this one up' in (m.get('popup') or '') for m in marks))
    # ...and WHAT it is. In map mode the verdict pane is not on the glass, so
    # these popups are the only place the names appear at all — "pick this one
    # up" over an unnamed dot is a map that cannot be checked against the card
    # the driver is looking at on the phone.
    ok_('...and names the place the card gave',
        any('Chipotle (Tallett Pkwy)' in (m.get('popup') or '') for m in marks)
        and any('Gorrel Springs Rd' in (m.get('popup') or '') for m in marks))

    lines = on.get('lines') or []
    eq('four runs are drawn between them', len(lines), 4)
    # Dashed is the same distinction the map page draws: a dashed line is miles
    # nobody pays for. Two of these are — getting to the new pickup, and
    # getting from it back to where the car was already going.
    eq('...two of them empty, two of them paid',
       len([l for l in lines if l.get('dashed')]), 2)
    # The car and the stops — the pickup and where the order in the car is
    # going — and nothing else: not the new job's own end, which is past where
    # the figure stops (drawMap's `frame`), and neither card's disc, which is
    # drawn (below) and has no say in the view. The card printed 12 mi round
    # 34.010, -44.600, and fitted to its disc too the hat's map went from zoom
    # 10 to 8 on a 9.4 mi card (Leaflet 1.9.4's getBoundsZoom, the fit's
    # padding).
    _fit = on.get('fit') or []
    _stops = [m for m in marks if 'drop it here' not in (m.get('popup') or '')]
    ok_('...and the view is fitted to the car and the stops and nothing else: not the '
        'new job\'s end, never a card\'s disc (%r)' % (_fit,),
        len(_fit) == 3 and len(_stops) == 3 and all(m.get('ll') in _fit for m in _stops))
    # Easier to read: the tile grid, the letters, the casings, the discs.
    rd = got.get('readable') or {}
    eq('a map tile has no border and no round corners: the camera picture\'s '
       'rule drew the tile grid across the map as long slate lines with a star '
       'where four tiles met', (rd.get('tileBorder'), rd.get('tileRadius')), ('0px', '0px'))
    ok_('...and the tiles are muted, the tile pane alone desaturated and dimmed '
        '(%r)' % rd.get('paneFilter'),
        'saturate(0.2)' in (rd.get('paneFilter') or '')
        and 'brightness(0.6)' in (rd.get('paneFilter') or ''))
    # Darker since the owner's snaps of 22 Dec 2026 (.78 left the tiles'
    # road labels competing with the run); night stays darker again.
    ok_('...and the night tiles still darker than the day\'s (%r, %r)'
        % (_ad.get('filter'), rd.get('paneFilter')),
        'brightness(0.45)' in (_ad.get('filter') or '')
        and 'brightness(0.6)' in (rd.get('paneFilter') or ''))
    _lt = sorted((l.get('html'), tuple(l.get('ll') or ())) for l in rd.get('letters') or [])
    # With the order in the car and the figure stated, the pickup and the
    # order's end carry the order the car would call at them — the pickup
    # first here, before the end (MV.stopOrder) — and the new job's own end,
    # which is no stop of the run, keeps its D.
    eq('every pin carries its letter or its number, deaf to the pointer: the pickup 1 '
       'and the held order\'s end 2, D on the new job\'s end, none on the car',
       (_lt, all(l.get('deaf') for l in rd.get('letters') or [])),
       (sorted([('D', tuple(m['ll'])) for m in marks
                if 'drop it here' in (m.get('popup') or '')]
               + [('2', tuple(m['ll'])) for m in marks
                  if 'order in your car is going' in (m.get('popup') or '')]
               + [('1', tuple(m['ll'])) for m in marks
                  if 'pick this one up' in (m.get('popup') or '')]), True))
    eq('...the held order\'s end lettered as a ring (white, haloed), this offer\'s '
       'pins solid', sorted(l.get('cls') for l in rd.get('letters') or []),
       ['mv-letter', 'mv-letter', 'mv-letter mv-letter-ring'])
    eq('every run is 5px over a dark casing of its own',
       (rd.get('weights'), rd.get('casings')), ([5, 5, 5, 5], 4))
    # Drawn after the run so the dots ride on it, a violet leg's own casing
    # would band the amber wherever they share road: it goes to the back.
    eq('...the added legs\' casings, one for each violet leg, all sent to the back',
       (len(rd.get('underBack') or []), all(rd.get('underBack') or [False])),
       (rd.get('violet'), True))
    eq('the cards\' discs are a 1.25px edge at .6 and a .03 tint, so they never read '
       'as roads', sorted((d.get('weight'), d.get('opacity'), d.get('fill'))
                          for d in rd.get('discs') or []),
       [(1.25, 0.6, 0.03), (1.25, 0.6, 0.03)])
    _dz = [(round(d.get('rpx') or 0), d.get('room'), (d.get('style') or {}).get('opacity'))
           for d in rd.get('discs') or []]
    ok_('...and a disc whose radius is more than the view is not drawn, one that '
        'fits is (radius px, view px, opacity: %r)' % _dz,
        len(_dz) == 2 and any(r > room for r, room, _o in _dz)
        and all((o == 0) == (r > room) for r, room, o in _dz)
        and all(o in (0, 0.6) for _r, _room, o in _dz))
    _bo, _bn, _bb = (got.get('betweenOffer') or {}, got.get('betweenNone') or {},
                     got.get('betweenBack') or {})
    ok_('Map view with an offer on screen keeps the verdict beside a half-width '
        'map (%r)' % _bo, _bo.get('live') and _bo.get('mapW', 0) < _bo.get('appW', 0) * 0.6)
    # Between offers with an order in the car (every message here holds
    # one, for the run it draws), the card keeps its column with the order's
    # next stop on it and the map the picture's half: the panel audit's
    # twelfth finding, the largest text about the job in the car gone in the
    # view chosen for that job (live.html setBetween). Leaflet is told no new
    # size because there is none; the map taking the whole width with
    # nothing held is held by test_layout's Map view checks.
    ok_('between offers with an order in the car, the card keeps its column and the '
        'next stop, the map the picture\'s half (%r)' % _bn,
        _bn.get('live') and (_bn.get('next') or '').startswith('Dropoff')
        and 'Gorrel Springs Rd' in (_bn.get('next') or '')
        and _bn.get('mapW', 0) < _bn.get('appW', 0) * 0.6)
    _brn, _brp, _brd = (got.get('betweenReadNav') or {}, got.get('betweenReadPart') or {},
                        got.get('betweenReadDone') or {})
    ok_('between offers, a read in progress over a screen whose last reading was no '
        'offer (the navigation map re-read) moves nothing: no flap (%r)' % _brn,
        _brn.get('live') and _brn.get('label') == 'READING THE SCREEN'
        and _brn.get('mapW') == _bn.get('mapW'))
    ok_('...but a read after a reading with part of an offer on it gives the card its '
        'column back, READING THE CARD (%r)' % _brp,
        _brp.get('live') and _brp.get('label') == 'READING THE CARD'
        and _brp.get('mapW', 0) < _brp.get('appW', 0) * 0.6)
    ok_('...and the empty screen read to its end has the next stop again (%r)' % _brd,
        _brd.get('live') and (_brd.get('next') or '').startswith('Dropoff')
        and _brd.get('mapW') == _bn.get('mapW'))
    _bs = got.get('betweenStops') or {}
    ok_('...but not while the card has something to say: the Trip Planner\'s stops '
        'on it give the verdict its column back (%r)' % _bs,
        _bs.get('live') and _bs.get('mapW', 0) < _bs.get('appW', 0) * 0.6)
    eq('...and the verdict is back in the same render as the next offer',
       (_bb.get('live'), (_bb.get('label') or '')[:6]), (True, 'ACCEPT'))
    _how = on.get('how') or []
    eq('with no NucBox, how each place was found is the two cards\' discs and '
       'nothing else: the public map\'s one answer has no list behind it',
       sorted((h.get('cls'), round(h.get('radius') or 0)) for h in _how),
       [('mv-how mv-disc mv-held', round(9.5 * 1609.344)),
        ('mv-how mv-disc mv-new', round(12.5 * 1609.344))])
    ok_('...each at its card\'s own fix, this card\'s blue as the car and the '
        'held card\'s amber as its ring (%r)' % (_how,),
        all(h.get('ll') == [34.010, -44.600] for h in _how)
        and {(h.get('cls'), h.get('colour')) for h in _how}
        == {('mv-how mv-disc mv-new', '#7aa2f7'), ('mv-how mv-disc mv-held', '#f5a524')})
    # The circle only while a disc is shown: one bigger than the view is not
    # drawn (sizeDiscs), and the key does not name a mark that is not there.
    # ...and with the order in the car, its run, the extra and the numbered
    # stops as well, in the short words (drawMap, showKey).
    eq('...and the key to them is on the map, naming the circle (while one is '
       'drawn), the lettered pins, the run, the extra and the numbers, and nothing '
       'the public map\'s answers do not have', (on.get('keyShown'), on.get('keyText')),
       (True, ("◯ reach · " if any(h.get('shown') for h in _how) else '')
        + 'PD pin · ━ yours · ━ offer · ┅ added · 12 order'))

    # THE figure, and the reason this mode exists. The driver's words: "if it
    # makes sense to pickup the second offer since it would be mostly along the
    # route I am going anyways."
    note = on.get('note') or ''
    ok_('the map says how far out of the way the pickup is (%r)' % note,
        re.search(r'\d+\.\d mi out of your way', note) or 'on your way' in note)
    # Said in the same breath, because a driver acting on this is acting on
    # three geocoded points. Nothing on this panel may present a looked-up
    # number as a measured one.
    ok_('...and that it is a straight line and not a road', 'not roads' in note)

    # A frame that fails while the map is up. `gone` collapses the view column
    # and hands the whole panel to the verdict, which is right when there is no
    # picture and wrong when the pane has a map in it — a camera hiccup would
    # take the map down and leave a button reading ⛶ Phone over half an empty
    # screen.
    onerr = got.get('mapOnError') or {}
    ok_('a frame that fails does not take the map down', onerr.get('mapShown'))
    ok_('...nor collapse the pane it is in', not onerr.get('gone'))
    ok_('...nor replace the line under it with a camera notice (%r)'
        % onerr.get('note'),
        'no camera view' not in (onerr.get('note') or ''))
    eq('...and the pins stay where they were', onerr.get('marks'), 4)

    # Each card against its own pin. The study's wrong-branch case first: the
    # old arithmetic printed "+31.3 mi out of your way" off a same-brand pin
    # 21.8 mi from a fresh fix on a card whose whole job was 9.4 mi.
    disc = got.get('mapDisc') or {}
    eq('a same-brand pin 21.8 mi from a fresh fix on a 9.4 mi card is refused, '
       'not printed as "+31.3 mi"', disc.get('wrong'),
       "wrong pin for McDonald's — 21.8 mi from you, past the card's 9.4 mi")
    eq('...while every pin is still drawn', disc.get('wrongMarks'), 4)
    # ...and the pin itself says so: the line and the map keep one rule for
    # "this pin is wrong". Only farFrom's 75 miles used to turn a pin red, so
    # the refused McDonald's stayed the pickup's green under its refusal.
    eq('...and the pin the card refuses is drawn red, not as the pickup',
       (disc.get('wrongPin') or {}).get('fill'), '#f31260')
    ok_('...saying in its popup why (%r)' % (disc.get('wrongPin') or {}).get('popup'),
        'past its 9.4 mi, so this pin is wrong'
        in ((disc.get('wrongPin') or {}).get('popup') or ''))
    eq('the pin is refused with nothing in the car too, not hidden behind '
       '"nothing in the car to compare this against"', disc.get('alone'),
       "wrong pin for McDonald's — 21.8 mi from you, past the card's 9.4 mi")
    eq('...and drawn red there as well',
       (disc.get('alonePin') or {}).get('fill'), '#f31260')
    ok_('the right branch, 2.1 mi off, gets the figure (%r)' % disc.get('right'),
        re.match(r'^\+\d+\.\d mi out of your way — straight lines, not roads$',
                 disc.get('right') or ''))
    eq('a card that came up with no fix says so',
       disc.get('noFix'), 'this card came up without a GPS fix')
    eq('a card whose fix the gate refused says why, with the figure',
       disc.get('rough'), 'GPS fix on this card too rough to measure from (±129 m)')
    eq('a one-leg card has no yardstick yet, so no figure',
       disc.get('oneLeg'),
       'this kind of card may not count the drive to the pickup — no yardstick '
       'yet')
    eq('an Early look card is never a yardstick',
       disc.get('early'),
       'an Early look card may not measure from your car — no yardstick yet')
    eq("the held order's end is checked against its own card",
       disc.get('heldFar'),
       "wrong pin for Held End — 20.2 mi from your order's card, past its 9.4 mi")
    eq("...and the held end its card refuses is drawn red",
       (disc.get('heldFarPin') or {}).get('fill'), '#f31260')
    eq("...while the pickup its own card allows keeps the pickup's green",
       (disc.get('heldFarPick') or {}).get('fill'), '#17c964')
    # A hold with no card is a card the rig did not keep (a holding.json from
    # before the server stored one), not a card that came up with no fix.
    eq('a held order with no card of its own is not measured to',
       disc.get('heldBare'),
       'the rig kept no card for the order in your car, so its end cannot be '
       'checked')
    # The refusal, seen: the card's 9.9 mi disc drawn round its fix, and the
    # red pin 21.8 mi out past its edge. The disc is the one cardRefuses held
    # the pin to, so the circle and the red cannot be two rules.
    _wh = (disc.get('wrongHow') or {}).get('how') or []
    _new = [h for h in _wh if h.get('cls') == 'mv-how mv-disc mv-new']
    ok_('a pin the card refuses lies outside the card\'s disc drawn round its fix, '
        'its distance plus half a mile (%r)' % (_wh,),
        len(_new) == 1 and _new[0].get('ll') == [33.9526, -44.5499]
        and abs((_new[0].get('radius') or 0) - 9.9 * 1609.344) < 1e-6)
    eq('no fix and nothing in the car: nothing of how it was found is drawn, '
       'and no key over a map with nothing it explains',
       ((disc.get('bareHow') or {}).get('how'), (disc.get('bareHow') or {}).get('key')),
       ([], False))
    # With no NucBox set — this server has neither setting — the page asks
    # whether one is, at each walk, and nothing else: every line above is the
    # line it always was, off the public geocoder.
    _nasked = disc.get('nbxAsked') or []
    ok_('with no NucBox set, the panel only asks whether one is (%r)'
        % sorted(set(_nasked)), _nasked and set(_nasked) == {'/api/nbx'})

    # The NucBox at home: search inside the card's disc, the road by OSRM.
    nb = got.get('nbx') or {}
    both, noroad, nosearch = nb.get('both') or {}, nb.get('noRoad') or {}, nb.get('noSearch') or {}
    _want = both.get('oneWant') or 0
    _m = re.match(r'^\+(\d+\.\d) road mi out of your way$', both.get('one') or '')
    ok_('with the router set, the detour is in road miles from OSRM, labelled '
        '"road mi" (%r, %.2f wanted)' % (both.get('one'), _want),
        _m and abs(float(_m.group(1)) - _want) < 0.051)
    eq('...off the branch the disc kept: the 3.0 mi card\'s McDonald\'s is the '
       'one 2.1 mi north', both.get('onePick'), [33.983, -44.5499])
    _routes = [u for u in (got.get('nbxAsked') or []) if u.startswith('/route')]
    # The new job's end is in one kind of question only: the job's own leg,
    # its pickup -> its dropoff, two points, asked to DRAW it along the road
    # (showMap's jobRoad). Never in a question of three, which is what a
    # detour through it would have to ask (Settled: the detour ends at the
    # held end).
    _jobs = [u for u in _routes if '33.95800' in u]
    ok_('...and the router was asked about car, pickup and held end, never the '
        'new job\'s end but for the job\'s own two-point leg (%d routes, %r)'
        % (len(_routes), _jobs[:2]),
        _routes and all(len(u.split('?')[0].split(';')) <= 3 for u in _routes)
        and _jobs and all(re.match(r'^/route/v1/driving/-?[\d.]+,[\d.]+;-44\.55200,33\.95800\?',
                                   u) for u in _jobs))
    # The routes along the roads: the fake's road turns east-west, then
    # north-south, so a line along it has the corner [car lat, pickup lon].
    _ol = {l.get('cls'): l for l in both.get('oneLines') or []}
    _det, _run = _ol.get('mv-detour mv-road') or {}, _ol.get('mv-held-run mv-road') or {}
    eq('with the router set, the detour is drawn along the road car -> pickup -> held '
       'end, one dashed line with the road\'s corners, not two straight legs',
       (_det.get('pts'), _det.get('dashed'),
        len([l for l in both.get('oneLines') or [] if 'mv-detour' in l.get('cls')])),
       ([[33.9526, -44.5499], [33.9526, -44.5499], [33.983, -44.5499],
         [33.983, -44.46], [33.8779, -44.46]], True, 1))
    eq('...and the held order\'s run car -> its end along the road too',
       _run.get('pts'), [[33.9526, -44.5499], [33.9526, -44.46], [33.8779, -44.46]])
    _nr = {l.get('cls') for l in noroad.get('oneLines') or []}
    ok_('...and with no router the same runs are the straight lines (%r)' % sorted(_nr),
        'mv-held-run' in _nr and 'mv-detour' in _nr
        and not any('mv-road' in c for c in _nr))
    # ...and with the router set, a held end its own card refuses (red) keeps
    # the straight run: nothing checked that a refused pin is not given a road.
    ok_('...and a held end its card refuses is red and its run straight, not along a '
        'road (%r, %r)' % (nosearch.get('offHeldPin'), nosearch.get('offHeldLines')),
        nosearch.get('offHeldPin') == ['#f31260']
        and 'mv-held-run' in (nosearch.get('offHeldLines') or [])
        and not any('mv-held-run' in c and 'mv-road' in c
                    for c in nosearch.get('offHeldLines') or []))
    _streets = [u for u in (got.get('nbxAsked') or []) if 'street=Gloamwood' in u]
    ok_('the held end "Gloamwood Pkwy SE, Solvane" is asked as the street alone, '
        'the town left out (%r)' % _streets[:1],
        _streets and not any('Solvane' in u or 'city=' in u for u in _streets))
    eq('a 9.4 mi card\'s McDonald\'s is refused as two that disagree, not pinned',
       (both.get('several'), both.get('severalPick')),
       ("no pin for McDonald's — 2 fit the card and disagree · within 9.4 mi of you",
        None))
    eq('a 0.6 mi card with the nearest branch 1.25 mi off is refused with the '
       'distance', both.get('none'),
       "no pin for McDonald's — none fit the card · within 0.6 mi of you, nearest 1.2 mi")
    eq('an Early look card is still no yardstick with its door found on the '
       'NucBox', both.get('early'),
       'an Early look card may not measure from your car — no yardstick yet')
    ok_('...its door pinned all the same, at 1985 Vosk Parkway (%r)' % both.get('earlyPick'),
        both.get('earlyPick') and abs(both['earlyPick'][0] - 34.001) < 0.001)
    # (Since the owner's snaps of 22 Dec 2026 the added leg under a yardstick
    # refusal is drawn by road: one route question, for the drawing (askAddRoad).
    # The figure is still refused, above; more than that one is a figure asked.)
    ok_('...and the router asked once at most, for the drawn leg, not for a figure the '
        'card refuses (%r, %r)' % (both.get('routesBefore'), both.get('routesAfter')),
        both.get('routesBefore') is not None
        and 0 <= both.get('routesAfter', -1) - both.get('routesBefore') <= 1)
    # " · 1 not found" is the dropoff: the two Church Streets both sit inside
    # this 9.4 mi card's disc, and with the card's town no longer breaking
    # the tie they are refused as two that disagree.
    _m = re.match(r'^\+(\d+\.\d) mi out of your way — straight lines, not roads'
                  r' · 1 not found · no road found$', both.get('noRoad') or '')
    ok_('a route the router says has no road leaves the straight line, and says '
        'so (%r)' % both.get('noRoad'),
        _m and abs(float(_m.group(1)) - (both.get('noRoadWant') or 0)) < 0.051)
    _m = re.match(r'^\+(\d+\.\d) mi out of your way — straight lines, not roads'
                  r' · NucBox router down$', noroad.get('one') or '')
    ok_('a router that is not there leaves the straight line, labelled as ever, '
        'and says so (%r)' % noroad.get('one'),
        _m and abs(float(_m.group(1)) - _want / 1.25) < 0.051)
    _m = re.match(r'^\+(\d+\.\d) road mi out of your way · NucBox down, '
                  r'public map used$', nosearch.get('one') or '')
    ok_('a NucBox search that is not there falls back to the public map under '
        'the same press, and says so (%r)' % nosearch.get('one'),
        _m and abs(float(_m.group(1)) - _want) < 0.051)
    # ...and the NucBox going quiet after it answered the pickup: that pin is
    # its own, so the line does not say the public map placed everything.
    _m = re.match(r'^\+(\d+\.\d) road mi out of your way · 1 not found · NucBox down, '
                  r'public map for the rest$', both.get('downLater') or '')
    ok_('a NucBox that answers the pickup and then goes quiet says the public map had '
        'only the rest (%r)' % both.get('downLater'),
        _m and abs(float(_m.group(1)) - _want) < 0.051
        and 'Slow Place' in (both.get('downLaterAsked') or [])
        and "McDonald's (Harrowen Sq)" not in (both.get('downLaterAsked') or []))
    eq('...which was asked the places, as it always was',
       sorted(set(nosearch.get('publicAsked') or [])),
       ['Church St, Harrowen', 'Gloamwood Pkwy SE, Solvane', "McDonald's (Harrowen Sq)"])
    eq('...and with the NucBox set and answering, the public map is asked nothing',
       (both.get('publicAsked'), noroad.get('publicAsked')), ([], []))
    # A road figure the router gave and the panel will not state: the road by
    # the pickup shorter than the road direct is OSRM's fastest-not-shortest
    # (map-view.js ROAD_SAME_MI), never "on your way by road".
    eq('a road detour below zero is not "on your way by road": the straight '
       'line stands and says the router took different roads', both.get('otherRoads'),
       'this pickup is on your way — straight lines, not roads · router took '
       'different roads')
    _m = re.match(r'^\+(\d+\.\d) mi out of your way — straight lines, not roads'
                  r' · a pin over 0\.2 mi off road$', both.get('snap') or '')
    ok_('a pickup the router moved 450 m to reach a road leaves the straight '
        'line, and says a pin is over 0.2 mi off road (%r)' % both.get('snap'),
        _m and abs(float(_m.group(1)) - (both.get('snapWant') or 0)) < 0.051)
    eq('twelve branches cut at ten, one inside the card, are too many to be sure, '
       'not pinned', (both.get('cut'), both.get('cutPick')),
       ("no pin for Starbucks — too many to be sure · the NucBox lists 10 at most",
        None))
    # (...and, since the owner's DoorDash snap of 24 Oct, the offer's own
    # pickup routed to its street's general area says so in its refusal.)
    ok_('a door the NucBox holds only the street of is refused, not pinned as the '
        'door (%r)' % both.get('door'),
        re.match(r"^no pin for Jimmy.* — street found, not that door · ≈ routed to area$",
                 both.get('door') or '') and both.get('doorPick') is None)
    eq('[place] Map view pins the held end by its place when the NucBox has its street and '
       'not its door, asking the place once when it is learnt for the same card, and '
       'with no place pins nothing',
       (both.get('placeHeld'), both.get('placeAsked'), both.get('noPlaceHeld')),
       ([33.9712, -44.5288], 1, None))
    eq('[area] ...and with no place, the street\'s general area is drawn where the run goes, '
       'a "≈" ring and never the end\'s pin, the caption saying so (%r)' % both.get('noPlaceNote'),
       (both.get('noPlaceArea'), '\u2248 rout' in (both.get('noPlaceNote') or '')),
       ([[33.97, -44.53]], True))
    eq('[area key] the server\'s area for a refused held end is drawn, and its distance band '
       'arriving on a later beat for the same card walks again: the ring moves to the band\'s',
       (both.get('srvArea'), both.get('srvBand')),
       ([[33.9811, -44.5122]], [[33.9922, -44.5233]]))
    _ca = both.get('cutArea') or {}
    eq('[area more] a new offer\'s pickup the NucBox\'s list was cut on, its answers one area: '
       'no P, a faded "≈" ring where the trip starts, its own refusal saying "≈ routed, 10+", '
       'nothing posted (%r, %r)' % (_ca.get('note'), _ca.get('chip')),
       (_ca.get('pick'), len(_ca.get('ring') or []),
        all(m.get('faded') for m in _ca.get('ring') or []),
        '\u2248 routed, 10+ within 0.3 mi' in (_ca.get('note') or ''), _ca.get('posts')),
       (None, 1, True, True, []))
    _ba = both.get('bandArea') or {}
    eq('[band] a new Uber offer\'s pickup refused as two doors, the card\'s 0.7 mi by road '
       'keeping one: no P, one faded "≈" ring at that door said as the band\'s, its refusal '
       'saying "by card\'s 0.7 mi", nothing posted (%r)' % (_ba.get('note'),),
       (_ba.get('pick'), [(m.get('ll'), m.get('faded'), m.get('band')) for m in _ba.get('ring') or []],
        '\u2248 routed, by card\'s 0.7 mi' in (_ba.get('note') or ''), _ba.get('posts')),
       (None, [([33.96, -44.545], True, True)], True, []))
    _gg = both.get('guess') or {}
    eq('[dd map label] a DoorDash card naming no dropoff, its map\'s label carried as the '
       'offer\'s guess: a faded "≈" ring at the guessed door, never D, the store still P, the '
       'caption the same but for "trip: ≈ from DoorDash\'s map", nothing posted (%r, %r)'
       % (_gg.get('before'), _gg.get('note')),
       ([(bool(m.get('ll')), m.get('faded')) for m in _gg.get('ring') or []], _gg.get('drop'),
        bool(_gg.get('pick')),
        (_gg.get('note') or '').replace(' \u00b7 trip: \u2248 from DoorDash\'s map', '')
        == _gg.get('before'), 'DoorDash\'s map' in (_gg.get('note') or ''), _gg.get('posts')),
       ([(True, True)], 0, True, True, True, []))
    _gh = both.get('guessHold') or {}
    eq('[dd map label, held] two streets of the label\'s name: the "≈" drawn at the one whose '
       'road from the store fits the card\'s 8.0 mi, no ring (%r)' % (_gh.get('note'),),
       (_gh.get('at'), _gh.get('rings'), 'DoorDash\'s map' in (_gh.get('note') or '')),
       ([[34.0186, -44.4714]], [], True))
    _gn = both.get('guessHoldNone') or {}
    eq('[dd map label, held] the wrong street alone: no "≈" anywhere, the ring of the card\'s '
       'miles round the store, dashed, the caption saying why, nothing posted (%r)'
       % (_gn.get('note'),),
       (_gn.get('at'), [(r.get('ll'), r.get('mi'), r.get('dashed'), '64 Selbury Cir' in r.get('tip'))
                        for r in _gn.get('rings') or []],
        'trip: \u2248 label not placed: none ~5.9 mi from store'
        in (_gn.get('note') or ''), bool(_gn.get('pick')), _gn.get('posts')),
       ([], [([33.97, -44.53], 5.9, True, True)], True, True, []))
    _ds = both.get('ddStores') or {}
    eq('[dd stores] a two-store card whose first store\'s door finds nothing: the second '
       'store searched all the same and drawn P2 at its door, the only pickup pin, and no '
       'run drawn (%r)' % (_ds,),
       (_ds.get('p2'), _ds.get('picks'), _ds.get('job')),
       ([[33.97, -44.53]], 1, False))
    # ...and the same card for two customers: the label is one of the two
    # dropoffs, which first not known (MV.guessOneOf). cdfe959 routed the run
    # to it as the end, the last stop; now it hangs off the pickup on a dashed
    # straight leg of its own, and nothing else ends there.
    _g2 = both.get('guessTwo') or {}
    _g2ring = (_g2.get('ring') or [{}])[0].get('ll')
    _g2lines = _g2.get('lines') or []
    _g2leg = [l for l in _g2lines if 'mv-one-of' in l['cls']]

    def _ends_at(l, at):
        return bool(at and l.get('pts')) and all(
            abs(a - b) < 1e-6 for a, b in zip(l['pts'][-1], at))
    eq('[dd map label, 2 customers] the label is drawn on one dashed straight leg from the '
       'store, "one of the 2 dropoffs", and the caption says "1 of 2 dropoffs ... the other '
       'not known yet" (%r)' % (_g2.get('note'),),
       ([(l['dashed'], len(l['pts'] or []), _ends_at(l, _g2ring),
          bool(_g2.get('pick')) and _ends_at({'pts': (l['pts'] or [])[:1]}, _g2.get('pick')))
         for l in _g2leg],
        'one of the 2 dropoffs' in ((_g2.get('ring') or [{}])[0].get('popup') or ''),
        'trip: ≈ 1 of 2 dropoffs from DoorDash\'s map; the other not known yet'
        in (_g2.get('note') or ''), _g2.get('posts')),
       ([(True, 2, True, True)], True, True, []))
    eq('[dd map label, 2 customers] ...and no other line of the job ends at it: no run, by '
       'road or straight, routes the label as its last stop',
       [l['cls'] for l in _g2lines if 'mv-job' in l['cls'] and 'mv-one-of' not in l['cls']
        and _ends_at(l, _g2ring)], [])
    ok_('[server pin] Map view draws the held end the server armed by street as D, at its '
        'point, and does not say NO PIN; a pin by no server rule is not drawn (%r)'
        % both.get('serverNote'),
        both.get('serverHeld') == [33.9701, -44.5302]
        and 'not that door' not in (both.get('serverNote') or '')
        and both.get('ownPostHeld') is None)
    eq('[server pin] ...nor a point the server does not say is pinned; and a pin the server '
       'makes later, said on a beat for the same card, is drawn then, and never posted back '
       'as Map view\'s door',
       (both.get('serverBefore4'), both.get('serverHeld4'), both.get('serverPosts')),
       (None, [33.9701, -44.5302], []))
    ok_('a question this rig\'s server refuses is said as a bug, never as the '
        'NucBox down (%r)' % both.get('bug'),
        re.match(r'^no pin for Q+… — a bug: the rig refused the question$',
                 both.get('bug') or ''))
    # The held order's restaurant off its Trip Planner (the driver's report:
    # the planner was read and the map never put the restaurant with the order).
    _hp = both.get('heldPick') or {}
    _pins = _hp.get('pins') or []
    ok_('the held order\'s planner pickup is pinned at its door, searched by the NucBox '
        'as a door with no town, a green ring named without the icon\'s "oe " (%r, %r)'
        % (_pins, both.get('heldPickSeen')),
        len(_pins) == 1
        and abs(_pins[0]['ll'][0] - 34.0010) < 0.001 and abs(_pins[0]['ll'][1] + 44.5560) < 0.001
        and _pins[0]['ring'] and _pins[0]['fill'] == '#17c964'
        and 'Fable Crust Pizza · 1985 Vosk Parkway<' in (_pins[0]['popup'] + '<')
        and 'oe Fable' not in _pins[0]['popup']
        and any(re.match(r'^/api/nbx/search\?street=1985(%20|\+)Vosk(%20|\+)Parkway&', u)
                for u in both.get('heldPickSeen') or []))
    _run = (_hp.get('run') or [[]])[0]
    ok_('...and the held order\'s run is drawn car -> its pickup -> its end (%r)' % _run,
        len(_hp.get('run') or []) == 1 and len(_run) == 3
        and _run[0] == [33.9526, -44.5499] and _run[1] == _pins[0]['ll'] if _pins else False)
    eq('...and the key names it', 'held pickup' in (_hp.get('key') or ''), True)
    eq('...and the pickup is never sent as the held order\'s end', both.get('heldPickPosts'), [])
    eq('...and it stays on the map under the next card while the order is held',
       both.get('heldPickNext'), 1)
    eq("a planner pickup whose street nothing matches is drawn at the server's pin for the same store",
       [[round(v, 4) for v in ll] for ll in (both.get('misreadPick') or [])], [[33.9611, -44.5602]])
    eq('...and that pin is not posted back under the misread street', both.get('misreadPosts'), [])
    # ...and its pin goes to the server as a PICKUP, which is what the GPS
    # drop's restaurant guard (pickupNearEnd in server.js) is fed from: with
    # no post, a door 50-75 m from the restaurant arms and drops the order as
    # the car leaves with the food. Nothing checked that the page sent it.
    # Each settled walk is summed up and posted for a 📷 Snap's mapwalk.json
    # (EXPERIMENTAL): its marks with their kind, and the caption it drew.
    _mw = [p for p in both.get('mapWalkPosts') or [] if p]
    ok_('a settled Map view walk is posted to /api/mapwalk with its marks, each with its '
        'kind, and its caption (%r)' % (_mw[-1:],),
        _mw and all(isinstance(p.get('points'), list) and p.get('points')
                    and all(q.get('kind') in ('car', 'door pin', 'area', 'band', 'corner',
                                              'street', 'guess') for q in p['points'])
                    and isinstance(p.get('caption'), str) and isinstance(p.get('skipped'), list)
                    for p in _mw)
        and any(q.get('kind') == 'door pin' for p in _mw for q in p['points']))
    # ...and each place it could not pin carries what the NucBox said of it
    # where it was asked (the owner's snaps of 21 Dec: "2 found and they
    # disagree", and the snap did not say which two): its refusal, how many,
    # and the candidates, as a list.
    _sk = [k for p in (both.get('mapWalkAll') or []) if p for k in (p.get('skipped') or [])]
    _asked = [k for k in _sk if 'nbx' in k]
    ok_('...and a place it could not pin says what the NucBox answered, with its '
        'candidates (%r)' % (_asked[:2],),
        _asked and all(isinstance(k.get('cands'), list) and len(k['cands']) <= 6
                       and all(set(c) == {'lat', 'lon', 'name'} for c in k['cands'])
                       for k in _asked))
    _pp = [p for p in both.get('heldPickupPosts') or [] if p]
    ok_('...and its pin is sent to the server as the held order\'s pickup, for the '
        'restaurant guard (%r)' % (_pp,),
        _pp and all(p.get('holdId') == 'h-planner'
                    and abs(p.get('lat', 0) - 34.0010) < 0.001
                    and abs(p.get('lon', 0) + 44.5560) < 0.001 for p in _pp))
    # The GPS drop's end as the page finds it: a held end pinned at its DOOR
    # (the dropoff names the number and the NucBox's answer carries it) is
    # posted to /api/held-end, named by its hold and the text it was pinned
    # for. The street-level end before it was not (heldPickPosts, above).
    _dp = [p for p in both.get('heldDoorPosts') or [] if p]
    ok_('a held order\'s end pinned at its door is sent to /api/held-end for the GPS '
        'drop, named by its hold and the dropoff it was pinned for (%r)' % (_dp,),
        _dp and all(p.get('holdId') == 'h-door'
                    and p.get('dropoff') == '1985 Vosk Parkway, Tellmoor'
                    and p.get('doorLevel') is True
                    and abs(p.get('lat', 0) - 34.0010) < 0.001
                    and abs(p.get('lon', 0) + 44.5560) < 0.001 for p in _dp))
    # The held order's restaurant IN the figure: the run car -> restaurant ->
    # its end, this card's pickup before the restaurant or after it, whichever
    # is less, less that run — by road, and said to include the stop.
    _rw = both.get('routeWant') or {}
    _rt = both.get('route') or {}
    _m = re.match(r'^\+(\d+\.\d) road mi incl\. restaurant$',
                  _rt.get('note') or '')
    ok_('[held route] with the held order\'s restaurant still ahead, the road figure is '
        'the best run through it with this pickup, less the run without, and says the '
        'restaurant stop is in it (%r, %.2f wanted, %.2f measured to the end alone)'
        % (_rt.get('note'), 1.25 * (_rw.get('crow') or 0), 1.25 * (_rw.get('alone') or 0)),
        _m and abs(float(_m.group(1)) - 1.25 * (_rw.get('crow') or 0)) < 0.051
        and abs(1.25 * ((_rw.get('crow') or 0) - (_rw.get('alone') or 0))) > 0.1)
    # The fake's road turns east-west, then north-south, leg by leg, so each
    # line along it is its points with a corner after each one.
    def _road(*pts):
        out = [list(pts[0])]
        for a, b in zip(pts, pts[1:]):
            out += [[a[0], b[1]], list(b)]
        return out
    _C, _A, _G, _S = (33.9526, -44.5499), (33.983, -44.5499), (33.97, -44.53), (33.8779, -44.46)
    _ln = {l.get('cls'): l.get('pts') for l in _rt.get('lines') or []}
    eq('[held route] ...the detour drawn along the road where the figure put the pickup, '
       'into it and back to the run, and the held run along the road through its restaurant',
       (_ln.get('mv-detour mv-road'), _ln.get('mv-held-run mv-road')),
       (_road(_C, _A, _G) if _rw.get('before') else _road(_G, _A, _S), _road(_C, _G, _S)))
    eq('[held route] ...and this card\'s own job, pickup -> dropoff, along the road too',
       _ln.get('mv-job mv-road'), _road(_A, (33.958, -44.552)))
    _rv = both.get('routeVisited') or {}
    _m = re.match(r'^\+(\d+\.\d) road mi out of your way$', _rv.get('note') or '')
    _vln = {l.get('cls'): l.get('pts') for l in _rv.get('lines') or []}
    ok_('[pickup visit] the detour after the visit is measured from the car to the end '
        '(%r, %.2f wanted)' % (_rv.get('note'), 1.25 * (_rw.get('alone') or 0)),
        _m and abs(float(_m.group(1)) - 1.25 * (_rw.get('alone') or 0)) < 0.051
        and _vln.get('mv-held-run mv-road') == _road(_C, _S))
    _rnv = (noroad.get('routeVisited') or {}).get('note') or ''
    _m = re.match(r'^\+(\d+\.\d) mi out of your way — straight lines, not roads'
                  r' · NucBox router down$', _rnv)
    ok_('[pickup visit] ...and in straight lines with no router (%r, %.2f wanted)'
        % (_rnv, _rw.get('alone') or 0),
        _m and abs(float(_m.group(1)) - (_rw.get('alone') or 0)) < 0.051)
    eq('[pickup visit] ...and the restaurant stays on the map, faded and ticked',
       ([d.get('ll') for d in _rv.get('done') or []],
        [d.get('fill') for d in _rv.get('done') or []],
        '\u2713' in (_rv.get('letters') or [])),
       ([list(_G)], [0.12], True))
    _rn = noroad.get('route') or {}
    _m = re.match(r'^\+(\d+\.\d) mi incl\. restaurant — straight lines, not roads'
                  r' · NucBox router down$', _rn.get('note') or '')
    ok_('[held route] ...and with no router, the straight-line figure is measured through the '
        'restaurant the same way and says so (%r, %.2f wanted)'
        % (_rn.get('note'), _rw.get('crow') or 0),
        _m and abs(float(_m.group(1)) - (_rw.get('crow') or 0)) < 0.051)
    eq('[held route] ...drawn as the two straight legs of the gap it chose',
       sorted(tuple(map(tuple, l.get('pts'))) for l in _rn.get('lines') or []
              if l.get('cls') == 'mv-detour'),
       sorted([(_C, _A), (_A, _G)] if _rw.get('before') else [(_G, _A), (_A, _S)]))
    _st = both.get('routeStale') or {}
    eq('[held route] a map-view.js from before the figure through the restaurant is not '
       'handed the restaurant: the figure to the end alone, as that file always gave it, '
       'never "incl. restaurant" over it',
       (_st.get('was'), _st.get('note'), _st.get('pins')), ('function', both.get('one'), 0))
    eq('[held route] a restaurant the NucBox will not pin is no figure, in its disc\'s words',
       both.get('routeNone'), 'no pin for your pickup 77 Nowhere… — none fit its card · within 9.4 mi')
    eq('[held route] ...and one the public map found nothing for is no figure, said',
       nosearch.get('routeLost'), 'the geocoder found nothing for where your order is collected')
    eq('[held route] ...nor one past its card\'s reach, refused in the card\'s words',
       nosearch.get('routeOff'), 'wrong pin for 12 Far Rd — 21.8 mi from your order\'s card, '
       'past its 9.4 mi')
    ok_('[held route] ...nor one that cannot be in this state (%r)' % nosearch.get('routeWrong'),
        re.match(r'^9 Idaho Rd is \d+ mi away — almost certainly a misread name, so no distance$',
                 nosearch.get('routeWrong') or ''))
    # The street index, relayed to the NucBox's own server.js. A held end
    # the index does not hold (Gloamwood Parkway) is asked of the search as
    # before, so the first card's line is the one `both` drew.
    st = nb.get('streets') or {}
    # The rungs the runs stood on, after the caption (MV.routeSaid; the
    # owner, 21 Oct): the order's run to a corner, to a corner's street, to
    # a street — and the offer's trip to its numberless street, "trip: …".
    _RUNG = r'((?: · (?:trip: )?route to (?:street, not door|corner|pickup only))*)$'

    def _bare(said):
        return re.sub(_RUNG, '', said or '')

    def _rung(said):
        return re.search(_RUNG, said or '').group(1)
    eq('[ladder] the runs\' rungs said after the caption: a corner, a corner whose streets '
       'meet twice (either street), a numberless street; the offer\'s trip to its street',
       [_rung(st.get(k)) for k in ('corner', 'twice', 'stretch')],
       [' · route to corner · trip: route to street, not door',
        ' · route to street, not door · trip: route to street, not door',
        ' · route to street, not door · trip: route to street, not door'])
    eq('with the street index set, a street it does not hold is pinned by the '
       'search as before, the same line', _bare(st.get('one')), _bare(both.get('one')))
    _m = re.match(r'^\+(\d+\.\d) road mi out of your way$', _bare(st.get('corner')))
    ok_('the order in the car going to a corner is pinned where its two streets meet '
        'and measured to by road (%r, %r, %.2f wanted)'
        % (st.get('corner'), st.get('cornerHeld'), st.get('cornerWant') or 0),
        _m and abs(float(_m.group(1)) - (st.get('cornerWant') or 0)) < 0.051
        and st.get('cornerHeld') == [33.96, -44.55])
    ok_('a corner whose streets meet twice inside its card is refused, not pinned '
        '(%r)' % st.get('twice'),
        re.match(r'^no pin for your drop Juniper.* — 2 corners fit its card · within 3 mi$',
                 _bare(st.get('twice'))) and st.get('twiceHeld') is None)
    # The figure to a numberless street is the straight line's wherever on
    # its stretch the stop is, as a range — never one figure measured to the
    # pin, a point the card never named (map-view.js stretchSpan).
    _sw = st.get('stretchWant') or [0, 0]
    _m = re.match(r'^\+(\d+\.\d)–(\d+\.\d) mi out of your way — straight lines, not roads'
                  r' · whole street, no road figure$', _bare(st.get('stretch')))
    ok_('a numberless street\'s figure is the range along its stretch in the card, '
        'in straight lines, and says why there is no road figure (%r, %.2f-%.2f wanted)'
        % (st.get('stretch'), _sw[0], _sw[1]),
        _m and abs(float(_m.group(1)) - _sw[0]) < 0.051
        and abs(float(_m.group(2)) - _sw[1]) < 0.051)
    ok_('...its pin at the point of the stretch nearest the car (%r)' % (st.get('stretchHeld'),),
        st.get('stretchHeld')
        and abs(st['stretchHeld'][0] - 33.948) < 1e-6 and abs(st['stretchHeld'][1] + 44.552) < 1e-6)
    # The owner, 20 Oct 21:08: the held run to Map view's own pin on a
    # numberless street was drawn straight with the relay answering routes.
    # The run is a drawing, no figure: it goes along the roads to the pin, one
    # question, and the figure above stays the straight-line range.
    eq('[held route] ...the run to it drawn along the roads, the router asked once for the '
       'drawing and never for the figure',
       ((st.get('stretchRoutesAfter') or 0) - (st.get('stretchRoutesBefore') or 0),
        st.get('stretchRun')), (1, ['mv-held-run mv-road']))
    ok_('a numberless street whose figure is not one answer along it is refused, '
        'with how long it runs in the card (%r)' % st.get('longStreet'),
        re.match(r'^no figure for Northgate.* — the street runs 1\.4 mi in its card$',
                 _bare(st.get('longStreet'))) and st.get('longStreetHeld'))
    eq('...and with the NucBox answering, the public map is asked nothing',
       st.get('publicAsked'), [])
    eq('[held route] a restaurant on a numberless street is no figure: the run goes '
       'through a point of it the planner never named',
       _bare(st.get('routeStreet')), 'no figure for Larkspur… — your order\'s pickup is a street')

    # HOW EACH PLACE WAS FOUND, drawn (drawHow): what the NucBox sent for
    # each place, beside what was chosen, off the answers the walk already
    # holds. Read by the class the page gives each layer.
    def _of(how, cls, ll=None):
        return [h for h in (how or []) if h.get('cls') == cls
                and (ll is None or h.get('ll') == ll)]
    _MI = 1609.344
    _oh = both.get('oneHow')
    ok_('this card\'s disc is drawn at its fix, 3.0 mi and the half mile, and the '
        'held card\'s at its own, 9.4 and the half mile (%r)' % (_oh,),
        [round(h.get('radius'), 3) for h in _of(_oh, 'mv-how mv-disc mv-new', [33.9526, -44.5499])]
        == [round(3.5 * _MI, 3)]
        and [round(h.get('radius'), 3) for h in _of(_oh, 'mv-how mv-disc mv-held', [33.9526, -44.5499])]
        == [round(9.9 * _MI, 3)])
    _c = _of(_oh, 'mv-how mv-cand mv-new', [33.983, -44.5499])
    ok_('...the branch the disc kept is drawn grey under its pin, saying it was '
        'the one inside (%r)' % (_c,),
        len(_c) == 1 and _c[0].get('tip') == "McDonald's… — the one inside the 3.5 mi "
        "searched, pinned" and _c[0].get('fill') == 0.9
        and both.get('onePick') == [33.983, -44.5499])
    _c = _of(_oh, 'mv-how mv-cand mv-held')
    ok_('...and the held end\'s two pieces of street, drawn in the held card\'s '
        'colour, each saying they agreed into its pin (%r)' % (_c,),
        len(_c) == 2 and all(c.get('tip') == 'Gloamwood… — one of 2 that agree, '
                             'pinned at their middle' for c in _c))
    ok_('...with the key to them on the map', both.get('oneKey'))
    _fit = both.get('oneFit') or []
    # ...the pins but the new job's own end, Church St at 33.958, -44.552,
    # which the view leaves out with an order in the car (drawMap's frame).
    _pins = [p for p in both.get('oneMarks') or [] if p != [33.958, -44.552]]
    ok_('...and the one fit is the car and the stops, each once, none of the '
        'candidates, neither disc and not the new job\'s end (%r against %r)' % (_fit, _pins),
        sorted(map(tuple, _fit)) == sorted(map(tuple, _pins)) and len(_fit) >= 3
        and len(_pins) == len(both.get('oneMarks') or []) - 1
        and [33.983, -44.5499] in _fit and [33.9526, -44.5499] in _fit
        and not any(abs(p[0] - (33.9526 + 9.9 / 69.0)) < 1e-6
                    or abs(p[0] - (33.9526 + 3.5 / 69.0)) < 1e-6 for p in _fit))
    # Zero requests to draw it. The walk asks the NucBox once per place and
    # the router three times — the detour's two and the job's own leg, to
    # draw it along the road; the held run car -> its end is the detour's
    # second question, answered from the page's cache — and everything drawn
    # above came out of those answers. A drawing that asked for its
    # candidates itself shows up here as a path the walk never needed, or one
    # asked twice.
    _asked = both.get('oneAsked') or []
    ok_('drawing how each place was found asks nothing more: three places and three '
        'routes, each once, and no other question (%r)' % (_asked,),
        len(_asked) == 6 and len(set(_asked)) == 6
        and sorted(a.split('?')[0] for a in _asked)
        == ['/api/nbx/route', '/api/nbx/route', '/api/nbx/route', '/api/nbx/search',
            '/api/nbx/search', '/api/nbx/search'])
    _sh = both.get('severalHow')
    _c = _of(_sh, 'mv-how mv-cand mv-new', [33.983, -44.5499]) \
        + _of(_sh, 'mv-how mv-cand mv-new', [33.901, -44.477])
    ok_('a refused place has no pin, and its candidates are drawn grey with the '
        'caption\'s own refusal as their tooltip (%r)' % (_c,),
        len(_c) == 2 and both.get('severalPick') is None
        and all(c.get('tip') == both.get('several') for c in _c))
    _o = _of(_sh, 'mv-how mv-out mv-new', [34.07, -44.67])
    ok_('...and the branch past the card\'s disc drawn hollow, saying how far out '
        'it is (%r)' % (_o,),
        len(_o) == 1 and _o[0].get('fill') == 0
        and _o[0].get('tip') == both.get('several') + " · this one 10.6 mi from the "
        "card's fix, outside the 9.9 mi searched")
    # Its words in the map's own box, whole, and not in a Leaflet tooltip
    # beside the mark: on the 3.5" hat's 228px map that tooltip lost up to
    # 106px of a 214px box to the map's edge (rpi/test_layout.py holds the
    # box inside the map on every panel).
    _p = both.get('severalPoint') or {}
    eq('pointing at a mark shows its whole reason in the tip box across the '
       'map\'s foot, and leaving it takes the box away',
       (_p.get('over'), _p.get('gone')),
       ({'shown': True, 'text': (_o[0].get('tip') if _o else '?'), 'inMap': True}, True))
    eq('...and no mark of how a place was found has a Leaflet tooltip, which the '
       'map clips at its edge',
       [h.get('cls') for r in (both, st) for k, v in r.items() if k.endswith('How')
        for h in (v or []) if h.get('leafletTip')], [])
    _nh = both.get('noneHow')
    _o = _of(_nh, 'mv-how mv-out mv-new', [33.983, -44.5499])
    ok_('none inside a 0.6 mi card: the disc drawn at 1.1 mi round its own fix and '
        'the nearest branch hollow outside it, with the refusal (%r)' % (_nh,),
        [round(h.get('radius'), 3) for h in _of(_nh, 'mv-how mv-disc mv-new', [33.97, -44.565])]
        == [round(1.1 * _MI, 3)]
        and len(_o) == 1 and (_o[0].get('tip') or '').startswith(both.get('none') or '?')
        and not _of(_nh, 'mv-how mv-cand mv-new', [33.983, -44.5499]))
    _ch = [h for h in (both.get('cutHow') or []) if 'Starbucks' in (h.get('tip') or '')]
    ok_('a list cut at the limit is drawn as it was sent, ten of them, the one '
        'inside grey and the rest hollow, every one too many to be sure (%r)'
        % ([(h.get('cls'), h.get('ll')) for h in _ch],),
        len(_ch) == 10
        and len([h for h in _ch if h.get('cls') == 'mv-how mv-cand mv-new']) == 1
        and len([h for h in _ch if h.get('cls') == 'mv-how mv-out mv-new']) == 9
        and all((h.get('tip') or '').startswith(both.get('cut') or '?') for h in _ch))
    _d = _of(both.get('doorHow'), 'mv-how mv-cand mv-new', [33.97, -44.53])
    ok_('a door the NucBox holds only the street of: the street drawn grey, no pin, '
        'saying it is not that door (%r)' % (_d,),
        len(_d) == 1 and both.get('doorPick') is None
        # (...and, since the owner's 24 Oct, that the run goes to the street's
        # general area: its one answer is inside the disc, MV's withArea.)
        # (...and the caption's own words for that route, since the DoorDash
        # snap of 24 Oct, are the caption's, not the candidate's tip.)
        and _d[0].get('tip') == (both.get('door') or '?').replace(' · ≈ routed to area', '')
        + ' · ≈ routed to the area, not a door · this one its street, not door 4821')
    _k = _of(st.get('cornerHow'), 'mv-how mv-cand mv-held')
    ok_('a corner pinned where its streets meet: the meeting drawn under the held '
        'pin, in the held card\'s colour, inside its 3.0 mi card\'s disc (%r)' % (_k,),
        len(_k) == 1 and _k[0].get('ll') == st.get('cornerHeld') == [33.96, -44.55]
        and [round(h.get('radius'), 3) for h in _of(st.get('cornerHow'), 'mv-how mv-disc mv-held')]
        == [round(3.5 * _MI, 3)])
    _k = _of(st.get('twiceHow'), 'mv-how mv-cand mv-held')
    # (29 Oct: the two meetings lie within a mile, so the refusal carries
    # their general area, MV's cornerArea, and each tip says it is routed
    # there; still no pin.)
    ok_('a corner refused for meeting twice: both meetings drawn, no pin, each with '
        'the refusal and the area it is routed to (%r)' % (_k,),
        sorted(k.get('ll')[0] for k in _k) == [33.965, 33.969]
        and st.get('twiceHeld') is None
        # (The caption names it "your drop", live.html's heldName; a mark's
        # tip names the place alone.)
        and all(k.get('tip') == _bare(st.get('twice')).split(' · ≈ routed')[0]
                .replace('no pin for your drop ', 'no pin for ', 1)
                + ' · ≈ routed to the area, not a door' for k in _k))
    def _crow(a, b):
        import math
        la, lb = math.radians(a[0]), math.radians(b[0])
        h = (math.sin((lb - la) / 2) ** 2
             + math.sin(math.radians(b[1] - a[1]) / 2) ** 2 * math.cos(la) * math.cos(lb))
        return 2 * 3958.8 * math.asin(min(1, math.sqrt(h)))
    _s = _of(st.get('stretchHow'), 'mv-how mv-street mv-chosen mv-held')
    ok_('a numberless street pinned: its stretch drawn as a line in the held card\'s '
        'colour, every point of it inside the held card\'s 3.5 mi, the pin on it (%r)'
        % ([len(x.get('pts') or []) for x in _s],),
        len(_s) == 1 and len(_s[0].get('pts') or []) > 1
        and all(_crow([33.9526, -44.5499], p) <= 3.5 + 1e-9 for p in _s[0]['pts'])
        and bool(st.get('stretchHeld'))
        and min(_crow(st['stretchHeld'], p) for p in _s[0]['pts']) < 0.01)
    # The key names what is on the map and nothing else: the circle when a
    # disc is drawn, "pin" when a pin is, the grey when a candidate (or a
    # refused stretch) is, the hollow when one past its disc is. It named
    # all four over every map, "○ outside" where nothing was outside.
    # ...and the order in the car's: its run, the extra and the numbered stops
    # when they are drawn, the short words with the run in it.
    def _want_key(how, now):
        cls = [h.get('cls') or '' for h in (how or [])]
        short = bool(now.get('run'))
        parts = []
        # With the order's run drawn, how each place was found leaves the key
        # (showKey; the owner, 22 Dec 2026): only the lines and the pins.
        if not short and any(' mv-disc ' in (h.get('cls') or '') + ' ' and h.get('shown') is not False
                             for h in (how or [])): parts.append("◯ card's reach")
        if now.get('pins'): parts.append('PD pin')
        if not short and any(' mv-cand ' in c + ' ' or ' mv-candidate ' in c + ' ' for c in cls):
            parts.append('● also found')
        if not short and any(' mv-out ' in c + ' ' for c in cls): parts.append('○ outside')
        if now.get('run'): parts.append('━ yours')
        # ...and the offer's own trip beside it, in its own colour.
        if now.get('job') and now.get('run'): parts.append('━ offer')
        # The dashed leg is the run's extra only where there is a run to add
        # it to: with the order's end unpinned it is the drive to the pickup.
        if now.get('extra') and now.get('run'): parts.append('┅ added')
        if now.get('numbered'): parts.append('12 order')
        return ' · '.join(parts) if cls else None
    _keys = [(k[:-6], (v or {}).get('text'),
              _want_key(r_.get(k[:-6] + 'How'), v or {}))
             for r_ in (both, st) for k, v in r_.items() if k.endswith('KeyNow')]
    eq('the key names the marks that are on the map and no others, on every NucBox '
       'map drawn', [(n, g) for n, g, w in _keys if g != w], [])
    # (With the order's run drawn — every map here has one — the key names
    # the pins and the lines only: how each place was found leaves it, the
    # owner's 22 Dec 2026. The hollow ring's own key is checked where nothing
    # is in the car.)
    ok_('...and that is more than one form of it, and with the run drawn none names '
        'how a place was found (%r)' % ([g for _n, g, _w in _keys],),
        len(_keys) >= 6 and len({g for _n, g, _w in _keys}) >= 2
        and all(not g or not any(w in g for w in ('reach', 'found', 'outside'))
                for _n, g, _w in _keys if g and '━ yours' in g))
    _bad = [h for r in (both, noroad, st) for k, v in r.items() if k.endswith('How')
            for h in (v or []) if not h.get('cls', '').startswith('mv-how mv-')]
    eq('every layer of it carries its kind as a class', _bad, [])
    _lines = [v for r in (both, noroad, nosearch, st) for k, v in r.items()
              if isinstance(v, str)]
    eq('no NucBox line on the panel speaks of minutes',
       [v for v in _lines if re.search(r'\bmin', v)], [])

    # Thirty frames a second down a phone hotspot, for a picture nobody can
    # see, is a cost that only shows up as a bill.
    eq('the camera stops being fetched while the map is up', got.get('mapFrames'), 0)

    # A map left standing over the next card's numbers is the same confidently
    # wrong answer the rest of this panel refuses.
    #
    # Counted pins cannot tell a redraw from a stale map: the old card left
    # four behind and the new one draws four, so the count is 4 either way and
    # the check passed with the rule deleted. What distinguishes them is WHICH
    # pin is the pickup — the second card swaps the two ends, so the green one
    # moves from the Chipotle to the Belvan Rd end.
    # The held end, from the press: see the stage of that name. A pin is
    # named by what it says, so the card's own "and drop it here" can never
    # stand in for the order in the car.
    _HELD = 'where the order in your car is going'
    hp = got.get('heldPress') or {}
    ok_('held end: a ⌖ read filed onto the order in the car is pinned as its end (%r)'
        % (hp.get('read'),), any(_HELD in m and 'Pverel' in m for m in hp.get('read') or []))
    ok_('held end: ...and a DoorDash card that names nowhere keeps it (%r)'
        % (hp.get('dd'),), any(_HELD in m for m in hp.get('dd') or []))
    ok_('held end: ...through a not-ready reading and a heartbeat (%r)'
        % (hp.get('after'),), any(_HELD in m for m in hp.get('after') or []))
    ok_('held end: ...whose pin says the address as read, litter and all (%r)'
        % (hp.get('after'),),
        any('ss be 4 1610 Pverel Blvd' in m for m in hp.get('after') or []))
    # A door from a tap: see the stage of that name.
    td = got.get('tapDoor') or {}
    ok_('a tapped door: Map view searches the popup\'s address, not the card\'s name for '
        'the store (%r)' % (td.get('asked'),),
        '1200 Fable W Lantern Pkwy NW, Tellmoor, GA 90744' in (td.get('asked') or [])
        and 'S &, Lark Owl Pizza ; 1200 Fable Parkway Nort' not in (td.get('asked') or []))
    ok_('a tapped door: the pickup pin is the popup address, and says it came from a tap '
        '(%r)' % (td.get('pins'),),
        any('pick this one up' in m and '1200 Fable W Lantern Pkwy NW' in m
            and 'addr from tap' in m for m in td.get('pins') or []))
    ok_('a tapped door: the figure is measured to it and says "addr from tap" (%r)'
        % (td.get('note'),),
        re.match(r'^(?:\+\d+\.\d mi out of your way|this pickup is on your way) — straight '
                 r'lines, not roads · addr from tap', td.get('note') or ''))
    # A door off the card: see the stage of that name.
    cd = got.get('cardDoor') or {}
    eq('a door off the card: Map view searches the address DoorDash printed under the '
       'store\'s name, not the name (%r)' % (cd.get('asked'),),
       ('2530 Kestrel Plains Road, Harrowen, GA 90666' in (cd.get('asked') or []),
        'Lark Owl Grill' in (cd.get('asked') or [])), (True, False))
    ok_('a door off the card: the pickup pin is that address, and claims no tap (%r)'
        % (cd.get('pins'),),
        any('pick this one up' in m and '2530 Kestrel Plains Road' in m
            and 'addr from tap' not in m for m in cd.get('pins') or []))
    ok_('a door off the card: the figure is measured to it (%r)' % (cd.get('note'),),
        re.match(r'^(?:\+\d+\.\d mi out of your way|this pickup is on your way) — straight '
                 r'lines, not roads$', cd.get('note') or ''))
    ht = got.get('heldTook') or {}
    ok_('held end: the ✓ Took reply\'s end is pinned as the held order\'s at once (%r)'
        % (ht.get('took'),), any(_HELD in m and 'Gorrel Springs' in m
                                 for m in ht.get('took') or []))
    ok_('held end: ...and the next card\'s offer line does not take it down (%r)'
        % (ht.get('bare'),), any(_HELD in m for m in ht.get('bare') or []))
    # The GPS drop's two words, off the stream (gpsArrival in server.js). The
    # health stage below says them over no order; these are said over one.
    ok_('held end: a beat that puts the car at the held order\'s door says '
        '"at dropoff" on the status row (%r)' % (hp.get('atDoor'),),
        'at dropoff' in ((hp.get('atDoor') or {}).get('health') or ''))
    eq('held end: the server\'s GPS drop puts the order down on the panel: Drop '
       'goes, and the row says why',
       ((hp.get('gpsDown') or {}).get('dropShown'),
        'dropped · left the dropoff' in ((hp.get('gpsDown') or {}).get('health') or ''),
        'at dropoff' in ((hp.get('gpsDown') or {}).get('health') or '')),
       (False, True, False))
    ok_('held end: a Took the reply says replaced an order says "previous order put '
        'down" on the status row (%r)' % (ht.get('health'),),
        'previous order put down' in (ht.get('health') or ''))
    # The order run out on its own clock: the beat's `holding: null` is the
    # car empty (server.js says it on the first beat after the change).
    hx = got.get('heldExpiry') or {}
    ok_('held end: (the premise: Drop, the pair line and the held pin are up) (%r)'
        % (hx.get('before'),),
        (hx.get('before') or {}).get('dropShown') and (hx.get('before') or {}).get('stackShown')
        and any(_HELD in m for m in hx.get('pinsBefore') or []))
    eq('an order expiring on its own clock takes Drop off the panel within a beat',
       ((hx.get('after') or {}).get('dropShown'), (hx.get('after') or {}).get('stackShown'),
        any(_HELD in m for m in hx.get('pinsAfter') or [])),
       (False, False, False))
    nxtMap = got.get('mapNext') or {}
    eq('a new card redraws the map rather than leaving the last one up',
       len(nxtMap.get('marks') or []), 4)
    _green = [m for m in (nxtMap.get('marks') or []) if m.get('fill') == '#17c964']
    ok_('...with the pickup pin on the new card\'s pickup (%r)'
        % (_green and _green[0].get('ll'),),
        len(_green) == 1 and abs(float(_green[0]['ll'][0]) - 33.980) < 0.001)
    # Both cards name the same three places, so nothing new may be asked: the
    # answers are remembered on the device, which is what makes re-checking a
    # map free and keeps the geocoder unbothered.
    eq('...without asking the geocoder anything it already knew',
       len(nxtMap.get('asked') or []), 3)

    # The commonest card there is: 129 of this driver's own 272 name no
    # dropoff, and Uber prints no address until you accept. showMap says so and
    # returns at once, so there is nothing async behind the line to put it back
    # when the blank pixel that closed the stream loads and runs the frame
    # handler over the map.
    nowhere = got.get('mapNowhere') or {}
    ok_('a card that names nowhere says so under the map (%r)'
        % nowhere.get('note'), 'names nowhere' in (nowhere.get('note') or ''))
    ok_('...and is not overwritten by the caption for a picture',
        'camera view' not in (nowhere.get('note') or '')
        and "phone's screen" not in (nowhere.get('note') or ''))
    ok_('...with the map still the pane', nowhere.get('mapShown'))
    eq('...and nothing looked up, because there was nothing to look up',
       nowhere.get('asked'), 0)

    # Map view is remembered (the owner, 19 Dec 2026: "Remember Map; NucBox
    # only"), and the privacy gate is the lookup's now: a map that came back
    # by itself asks the public geocoder about no place a customer lives
    # until ⛶ Map is pressed in the page, and says what it left unasked.
    stored = got.get('mapStored') or {}
    eq('a stored map mode asks the public map nothing on load',
       stored.get('askedOnLoad'), 0)
    ok_('...and the pane opens on the map, as it was left',
        stored.get('mapShown') and not stored.get('imgShown'))
    ok_('...saying the card\'s places wait for a press (%r)' % stored.get('note'),
        'not looked up' in (stored.get('note') or ''))
    ok_('...and the button offers the phone next, as from any Map view (%r)'
        % stored.get('label'), 'Phone' in (stored.get('label') or ''))

    # The car goes up before a single question is answered, because it is the
    # one mark here that was MEASURED rather than looked up. Press to first
    # mark used to be 1.6s for a card naming no dropoff, 3.8s for three fresh
    # places and 6.0s when the box refused all three — spent looking at the
    # PREVIOUS card's pins, since the only teardown is inside drawMap.
    first = got.get('mapFirstMark') or {}
    eq('the car is the first thing on the glass, 700ms before any answer (%r)'
       % (first.get('early'),), first.get('early'), ['#7aa2f7'])
    eq('...and the places follow it', first.get('settled'), 4)

    # --- the one line in the `finally`, from both sides ---------------------
    #
    # `mapFor` says which card the pins on the glass belong to, and the finally
    # is the only place that can forget it. Forgetting it too little leaves a
    # card the driver walked away from mid-walk marked as already drawn, so
    # coming back re-states the PREVIOUS card's line over the previous card's
    # pins and never corrects itself. Forgetting it too much re-enters showMap
    # under a live map when a draw throws, for ever.
    fin = got.get('mapFinally') or {}
    _settled = set(fin.get('settledPins') or [])
    ok_('a card whose walk finishes has all three of its places on the glass '
        '(%r)' % (sorted(_settled),), len(_settled) == 3)

    _mid = set(fin.get('midWalkPins') or [])
    ok_('a walk still running has some of this card up and not all of it (%r)'
        % (sorted(_mid),), 0 < len(_mid) < 3)
    _back = set(fin.get('leftMidWalk') or [])
    ok_('...and a card left half way through its walk is drawn from the start '
        'on the way back (%r)' % (sorted(_back),),
        {'34.07,-44.7', '33.87,-44.56', '33.9,-44.64'} <= _back)

    # The other direction. A drawMap that throws must not null the key under a
    # live map: the line below the guard re-enters showMap at once, and the
    # re-entry throws again. Counted rather than asserted away, so the number
    # is in the failure.
    ok_('a draw that throws under a live map is not retried for ever (%r draws '
        'in 6s)' % (fin.get('threw'),), fin.get('threw') == 1)
    ok_('...and the map is still what is on the glass',
        fin.get('stillOnMap') is True)

    # The big map (live.html bigButton, the owner's 22 Dec 2026): a switch on
    # the map and never on the bar, off until pressed, remembered per
    # browser; the card over the map with no pin framed under it; the tiles'
    # attribution off the corner the card covers; and none of it on lite.
    big = got.get('bigMap') or {}
    b0, b1 = big.get('before') or {}, big.get('on') or {}
    b2, b3, bl = big.get('again') or {}, big.get('off') or {}, big.get('lite') or {}
    ok_('the big map has a switch on the map, top right, off until pressed (%r)' % (b0,),
        b0.get('btn') and b0.get('pos') == 'topright' and b0.get('pressed') == 'false'
        and not b0.get('big') and b0.get('hasbig'))
    ok_('...48px, drawn rather than an emoji the kiosk has no font for (%r)'
        % (b0.get('size'),), (b0.get('size') or [0, 0])[0] >= 44
        and (b0.get('size') or [0, 0])[1] >= 44 and b0.get('glyph'))
    ok_('...pressed, the card goes over a map the width of the panel (%r)' % (b1,),
        b1.get('big') and b1.get('pressed') == 'true' and b1.get('mapW', 0) >= 1000
        and b1.get('cardOnMap') and b1.get('cardW', 999) <= 440)
    ok_('...remembered in this browser (%r)' % (b1.get('stored'),), b1.get('stored') == '1')
    ok_('...the map told its new size and the pins framed again (%r)' % (b1,),
        b1.get('sized', 0) > b0.get('sized', 0) and b1.get('fits', 0) > b0.get('fits', 0))
    _pbr = (b1.get('pad') or {}).get('paddingBottomRight') or [0, 0]
    ok_('...and no pin framed under the card (%r of %r, padding %r; %r under it at '
        'the old 34px)' % (b1.get('under'), b1.get('framed'), b1.get('pad'), b1.get('naive')),
        b1.get('framed', 0) >= 2 and b1.get('under') == 0 and b1.get('naive', 0) >= 1
        and (_pbr[0] >= b1.get('cardW', 999) or _pbr[1] >= b1.get('cardFoot', 999)))
    eq('...the attribution moved off the corner the card covers', b1.get('attribution'),
       'bottomleft')
    ok_('...and a page loaded again comes back with it on (%r)' % (b2,),
        b2.get('big') and b2.get('pressed') == 'true')
    ok_('...pressed again, off, remembered off, the attribution back (%r)' % (b3,),
        not b3.get('big') and b3.get('stored') == '0' and b3.get('pressed') == 'false'
        and b3.get('attribution') == 'bottomright')
    bf = big.get('full') or {}
    ok_('...the same page on a full rig, the view and the switch kept: the map up, the '
        'switch drawn and the big map on (%r)' % (bf,),
        bf.get('made') and bf.get('mapShown') and bf.get('btn') and bf.get('big'))
    ok_('a lite rig draws no big-map switch and no big map, whatever was kept, with its '
        'map up all the same (%r)' % (bl,),
        bl.get('made') and bl.get('mapShown') and bl.get('mapW', 0) >= 400
        and not bl.get('btn') and not bl.get('big'))

    # Three kinds of missing pin, and only one of them is about the rig's
    # reading. Folding them into one sentence is the fault the offers page and
    # the map page were both split for; this line is the third place that has
    # to keep them apart.
    # The previous card's pins came down before this card's went up, rather
    # than at the end of a walk that takes seconds. Measured against the real
    # map-view.js at a 500ms round trip, press to first mark used to be 1.6s
    # for a card naming no dropoff, 3.8s for three fresh places and 6.0s when
    # the box refuses all three — and every one of those seconds showed the
    # LAST offer's route under this offer's numbers.
    #
    # HONEST ABOUT WHAT THIS ONE HOLDS. It does not die to a mechanical revert
    # of the draw order — measured, both halves at once: the early car draw
    # removed AND walk()'s `% 3` throttle put back, and this check still
    # passes. The reason is the fixture rather than the property: o-map-3's
    # other two places are already in the cache, so even a throttled walk
    # reaches `done === list.length` in about 20ms and the teardown inside
    # that draw takes the green pin down anyway. What actually pins the draw
    # order is the block further down that gives the geocoder a 1200ms answer
    # and reads the glass at a 500ms deadline; this one is kept because the
    # property is still worth stating and it costs nothing.
    ok_('the last card\'s pins are down before this card\'s lookups finish',
        got.get('mapStale') is True)

    unplaceable = got.get('mapUnplaceable') or ''
    ok_('a pickup the geocoder cannot find says so (%r)' % unplaceable,
        'found nothing for the pickup' in unplaceable)
    noPick = got.get('mapNoPickup') or ''
    # The card naming no pickup is not the geocoder failing to place one, and
    # "could not be placed" blames the lookup for something the card did.
    ok_('...and a card that names no pickup blames the card, not the lookup '
        '(%r)' % noPick,
        'does not say where to collect it' in noPick)

    # The one place on this page that builds markup from a string it did not
    # write, and the string is whatever the reader made of a photograph of
    # somebody's phone. Everything else here goes through textContent.
    raw = got.get('mapRawPopups') or []
    _kroger = [p for p in raw if 'Kroger' in p]
    ok_('a place name the reader made up is escaped, not injected (%r)'
        % (_kroger[:1],),
        _kroger and '&lt;b&gt;Kroger&lt;/b&gt;' in _kroger[0])
    ok_('...so no tag of its own reaches the popup',
        _kroger and '<b>Kroger</b>' not in _kroger[0])
    ok_('...and its quotes and ampersand come through as text',
        _kroger and '&amp;' in _kroger[0] and '&quot;Deli&quot;' in _kroger[0])

    # Leaving the map is three presses round the cycle, and on the way out
    # sawAFrame rewrites this row to "camera view · inset is what the reader
    # sees". Coming back on the same card returns early — there is nothing to
    # redraw — so the line has to be re-stated or the pins sit under a caption
    # for a picture, with the mode's one figure gone and nothing saying so.
    round_ = got.get('mapRoundTrip') or {}
    was = got.get('mapBeforeRound') or ''
    ok_('the line is back after a round trip through the picture (%r)'
        % round_.get('note'), round_.get('note') == was and bool(was))
    ok_('...and is not the camera\'s caption',
        'camera view' not in (round_.get('note') or ''))
    eq('...with the pins still on the glass', round_.get('marks'), 4)
    # A driver who nudged the map with the mouse and lost the pins had no
    # control anywhere that brought them back; this button is now that control.
    ok_('...and the view is fitted to them again', round_.get('refit'))

    # The drawing of how each place was found throwing part-way (the held
    # card's MV.discShape throwing after this card's disc was made, as an
    # older map-view.js with no discShape throws) costs that drawing and
    # nothing else.
    _t = got.get('mapHowThrew') or {}
    # The fit is the car and the stops: the new job's own end, the fourth pin,
    # is no stop of the run (drawMap's frame).
    eq('when drawing how places were found throws, the car and the pins are still '
       'drawn, with their runs, and the view fitted to the car and the stops',
       (len(_t.get('marks') or []), _t.get('lines'), _t.get('fit')), (4, 4, 3))
    ok_('...and the line under the map is the same card\'s line as before (%r)'
        % _t.get('note'), bool(was) and _t.get('note') == was)
    eq('...with nothing of it half drawn, and the key saying it was not drawn '
       'rather than naming marks that are not there',
       (_t.get('how'), _t.get('key')), (0, ['how each was found: not drawn']))
    ok_('...and the throw logged, not swallowed (%r)' % _t.get('logged'),
        (_t.get('logged') or 0) >= 1)

    # A card that names nowhere, arriving while the map is up. 129 of this
    # driver's own 272 cards are this, so the path that draws nothing is the
    # path that was leaving the LAST card's pins on the glass under this card's
    # numbers — a green "pick this one up" over an offer no longer on screen.
    blank = got.get('mapWentBlank') or {}
    eq('a card that names nowhere takes the last card\'s pins down',
       blank.get('marks'), 0)
    eq('...and its lines with them', blank.get('lines'), 0)
    ok_('...saying so rather than leaving the last line up (%r)'
        % blank.get('note'), 'names nowhere' in (blank.get('note') or ''))

    # A pickup the geocoder answered two states away. The pane has too few
    # places for the whole-shift vote — with two points that vote is their own
    # midpoint and accuses both ends — so the accusation is made against the
    # car's measured fix instead.
    stray = got.get('mapStray') or {}
    ok_('a pin eighteen hundred miles away is still drawn, not dropped (%r)'
        % stray.get('marks'), (stray.get('marks') or 0) >= 3)
    eq('...in the colour that says it cannot be right', stray.get('reds'), 1)
    ok_('...saying how far from you it landed',
        any('mi from you' in p and 'wrong' in p for p in (stray.get('popups') or [])))
    # THE point. A number built off a pin the page can see is wrong is the exact
    # failure map-view.js's header refuses.
    note = stray.get('note') or ''
    ok_('...and no detour is quoted off it (%r)' % note,
        'out of your way' not in note and 'on your way' not in note)
    ok_('...with the reason named rather than a blank line',
        'misread' in note)

    off = got.get('mapOff') or {}
    # Round to the start: the label offers the scene again, which is what it
    # says when the pane is showing the phone.
    ok_('the cycle comes back to the picture (%r)' % off.get('label'),
        'Scene' in (off.get('label') or ''))
    ok_('...with the map put away', not off.get('mapShown'))
    ok_('...and the picture back', off.get('imgShown'))

    # --- the answer on the card -------------------------------------------
    #
    # Map view's caption figure on the card, as one line under the pair line,
    # while an order is held and an offer screened: the SAME answer (mapLine's,
    # through MV.wayLine), worked out with no press by asking the NucBox alone.
    wc = got.get('wayCard') or {}
    ok_('the answer-on-the-card stage ran', bool(wc))
    if wc:
        _on, _out, _cant = wc.get('on') or {}, wc.get('out') or {}, wc.get('cant') or {}
        # The fake's router has no road to 1985 Vosk Parkway (its NoRoute),
        # so this figure is the straight line's, and both say so.
        _m = re.match(r'^ON THE WAY · \+(\d+\.\d) mi · same side of town$',
                      _on.get('text') or '')
        ok_('the card says ON THE WAY with the same figure as the map caption '
            '(%r, the caption %r, %.2f wanted)'
            % (_on.get('text'), wc.get('onCaption'), wc.get('onWant') or 0),
            _m and abs(float(_m.group(1)) - (wc.get('onWant') or 0)) < 0.051
            and wc.get('onCaption') == 'this pickup is on your way — straight lines, '
                                       'not roads · no road found'
            and _on.get('said') == wc.get('onCaption')
            and (wc.get('onAfterMap') or {}).get('text') == _on.get('text'))
        _m = re.match(r'^OUT OF THE WAY · (\+\d+\.\d road mi) · ends elsewhere$',
                      _out.get('text') or '')
        ok_('...OUT OF THE WAY beyond the cut-off, the caption\'s own figure '
            '(%r, the caption %r)' % (_out.get('text'), wc.get('outCaption')),
            _m and float(_m.group(1)[1:].split()[0]) >= 0.5
            and wc.get('outCaption') == _m.group(1) + ' out of your way'
            and _out.get('said') == wc.get('outCaption'))
        eq('...CAN\'T TELL with the reason when there is no figure: the caption\'s chip, '
           'its whole sentence one tap away and back',
           (_cant.get('text'), _cant.get('said') == wc.get('cantCaption'),
            (wc.get('cantOpen') or {}).get('text'), (wc.get('cantClosed') or {}).get('text')),
           ("CAN'T TELL · NO PIN · McDonald's, none fit the card", True,
            wc.get('cantCaption'), "CAN'T TELL · NO PIN · McDonald's, none fit the card"))
        _owf, _owc = wc.get('offWayFig') or {}, wc.get('offWayCant') or {}
        eq('[on time] the pair line leaves the road miles to the pickup to the card\'s way '
           'line while it states its figure, and says them itself while it refuses (it left '
           'them to a refusing line: the owner\'s snaps of 22 Dec)',
           (bool(re.match(r'^OUT OF THE WAY · \+\d+\.\d road mi', _owf.get('way') or '')),
            _owf.get('ontime'),
            (_owc.get('way') or '').startswith("CAN'T TELL · NO PIN"), _owc.get('ontime')),
           (True, None, True, '+1.2 mi out of the way ·'))
        _relay = wc.get('onRelay') or []
        eq('the card line is there without Map view ever opened: said while it was '
           'shut, off the NucBox alone, the public map never asked',
           ((wc.get('first') or {}).get('text'), _on.get('shown'), wc.get('onMapMade'),
            sorted(a.split('?')[0] for a in _relay), wc.get('publicAsked')),
           ('CHECKING THE ROUTE', True, False,
            ['/api/nbx/route', '/api/nbx/search', '/api/nbx/search'], []))
        # The questions the figure needed — the pickup, the held end, and
        # the road car -> pickup -> held end, which the fake has none for —
        # and Map view opened on the same card afterwards asked none of them
        # again: the new job's end and the job's own road are its, to draw.
        _map = (wc.get('onRelayMap') or [])[len(_relay):]
        ok_('...and Map view opened on it afterwards asks the NucBox nothing the card '
            'already asked (%r)' % (_map,),
            not any(a in _relay for a in _map) and len(set(_relay)) == len(_relay))
        eq('the card line is never the card before\'s: a card read before its offer '
           'line says it is checking', (wc.get('notYet') or {}).get('text'),
           'CHECKING THE ROUTE')
        _bs, _bm = wc.get('bareShut') or {}, wc.get('bareMap') or {}
        eq('with no NucBox set the card has no line until Map view, pressed, has '
           'answered for the card, and then the map\'s own answer (%r)' % (_bm,),
           (_bs.get('hidden'), _bm.get('hidden'), _bm.get('said') == _bm.get('caption'),
            bool(re.match(r'^OUT OF THE WAY · \+\d+\.\d mi$', _bm.get('text') or ''))),
           (True, False, True, True))
        _verdict = set(wc.get('verdictColours') or [])
        _used = [c for f in ('on', 'out', 'cant', 'outNight')
                 for e in (wc.get(f) or {}).get('colours') or [] for c in e]
        ok_('no verdict colour on the card line, day or night, in any form (%r)'
            % sorted(set(_used) & _verdict),
            len(wc.get('verdictColours') or []) == 16 and _used
            and not (set(_used) & _verdict))

    # --- the map shows the difference ---------------------------------------
    #
    # An offer screened with an order in the car: the run solid, the miles the
    # card adds dashed along the gap the figure chose, the stops numbered in
    # the order the car would call at them, and the view framed on the car and
    # those stops once per card (drawMap).
    md = got.get('mapDiff') or {}
    ok_('the map-shows-the-difference stage ran', bool(md))
    if md:
        _f = md.get('first') or {}
        _at, _gap = _f.get('at') or {}, _f.get('gap')
        _ls = _f.get('lines') or []
        _run = [l for l in _ls if 'mv-held-run' in l['cls']]
        _ext = [l for l in _ls if 'mv-detour' in l['cls']]
        # The gap's own two ends: the car and the restaurant (gap 0), or the
        # restaurant and the order's end (gap 1).
        _ends = {0: [_at.get('C'), _at.get('G')], 1: [_at.get('G'), _at.get('S')]}.get(_gap)
        ok_('the extra leg is drawn dashed and the held run solid: the run in the order\'s '
            'amber, the extra in violet along the chosen gap, prev -> new pickup -> next '
            '(gap %r, %r)' % (_gap, [(l['cls'], l['dashed'], l['colour']) for l in _ls]),
            _run and all(not l['dashed'] and l['colour'] == '#f5a524' for l in _run)
            and len(_ext) == 1 and _ext[0]['dashed'] and _ext[0]['colour'] == '#c084fc'
            and _ends and _ext[0]['pts'][0] == _ends[0] and _ext[0]['pts'][-1] == _ends[1]
            and _at.get('A') in _ext[0]['pts'])
        _lt = {tuple(ll): h for h, ll in _f.get('letters') or [] if ll}
        _want = None if _gap is None else (
            str(_gap + 1), '1' if _gap >= 1 else '2', '3', 'D')
        _two = got.get('mapTwoKnown') or {}
        _tw = _two.get('want') or {}
        _tl = {tuple(ll): h for h, ll in _two.get('letters') or [] if ll}
        _tg = _tw.get('gap')
        _tso = None if _tg is None else [k if k <= _tg else k + 1 for k in (1, 2, 3)]
        eq('stops are numbered in visiting order, the new pickup in its slot: with the '
           'restaurant ahead (gap %r), and with two orders in the planner\'s order (gap %r)'
           % (_gap, _tg),
           ((_lt.get(tuple(_at.get('A') or ())), _lt.get(tuple(_at.get('G') or ())),
             _lt.get(tuple(_at.get('S') or ())), _lt.get(tuple(_at.get('drop') or ()))),
            (_tl.get(tuple(_tw.get('A') or ())), _tl.get(tuple(_tw.get('M') or ())),
             _tl.get(tuple(_tw.get('K') or ())), _tl.get(tuple(_tw.get('W') or ())))),
           (_want, None if _tg is None else (str(_tg + 1),) + tuple(str(n) for n in _tso)))
        # ...and under a refusal for want of a yardstick (an Early look card):
        # the same numbers, and the added leg by road along the same gap.
        _e = md.get('early') or {}
        _eat, _egap = _e.get('at') or {}, _e.get('gap')
        _elt = {tuple(ll): h for h, ll in _e.get('letters') or [] if ll}
        _eext = [l for l in _e.get('lines') or [] if 'mv-detour' in l['cls']]
        _eends = {0: [_eat.get('C'), _eat.get('G')], 1: [_eat.get('G'), _eat.get('S')]}.get(_egap)
        eq('an Early look card states no figure but numbers the stops in visiting order all '
           'the same (%r, gap %r)' % (_e.get('note'), _egap),
           ('Early look' in (_e.get('note') or ''),
            (_elt.get(tuple(_eat.get('A') or ())), _elt.get(tuple(_eat.get('G') or ())),
             _elt.get(tuple(_eat.get('S') or ())))),
           # (The card's own drop is left out: in the Early look card's 60 mi
           # box the fake's two Church Streets disagree, so it has no pin.)
           (True, None if _egap is None else (str(_egap + 1), '1' if _egap >= 1 else '2', '3')))
        ok_('...and its added leg is drawn along the road of that gap (%r)'
            % [(l['cls'], len(l['pts'])) for l in _eext],
            len(_eext) == 1 and _eext[0]['cls'] == 'mv-detour mv-road' and _eends
            and _eext[0]['pts'][0] == _eends[0] and _eext[0]['pts'][-1] == _eends[1])
        _tu = got.get('mapTwoUnknown') or {}
        eq('...and none where the order of the stops is unknown: two orders both ways '
           'round keep their letters',
           sorted(h for h, _ll in _tu.get('letters') or []), ['D1', 'D2', 'P', 'P2'])
        _ta = got.get('mapTwoAgree') or {}
        eq('...nor where both ways round give one figure: the figure stated, the order '
           'of the two ends after it still unknown (%r)' % _ta.get('note'),
           ((_ta.get('note') or '').startswith('on your way incl. both orders'),
            sorted(h for h, _ll in _ta.get('letters') or [])),
           (True, ['D1', 'D2', 'P', 'P2']))
        ok_('the key names the run, the extra and the numbered stops when they are drawn '
            '(%r)' % _f.get('key'),
            '━ yours' in (_f.get('key') or '') and '┅ added' in (_f.get('key') or '')
            and '12 order' in (_f.get('key') or ''))
        _n, _l = md.get('next') or {}, md.get('later') or {}
        _na = _n.get('at') or {}
        _fr = set(map(tuple, (_n.get('fits') or [[]])[0]))
        eq('the view frames car and stops once per card and not on every beat: one fit '
           'for the new card, the car, the pickup, the restaurant and the order\'s end, '
           'not the new job\'s end, and none for three beats and the card said twice '
           'more (%r)' % (_n.get('fits'),),
           (len(_n.get('fits') or []), _fr == {tuple(_na.get(k) or ()) for k in 'CAGS'},
            tuple(_na.get('drop') or ()) in _fr, len(_l.get('fits') or [])),
           (1, True, False, 1))

    # --- you are here ------------------------------------------------------
    _hb = got.get('hereBefore') or {}
    eq('out of Map view a beat\'s fix draws nothing and says nothing',
       (_hb.get('note'), len(_hb.get('dots') or []), len(_hb.get('circles') or [])),
       (None, 0, 0))
    _ho = got.get('hereOn') or {}
    eq('in Map view the beat\'s fix is a dot where it is',
       _ho.get('dots'), [[33.9526, -44.5499]])
    eq('...inside a circle the size of the GPS\'s own error',
       [c.get('radius') for c in (_ho.get('circles') or [])], [27.8])
    # (The age only once the fix is BRIEF_AGE_S old: "±28 m" alone before,
    # the owner's snaps of 22 Dec 2026, MV.hereDot's `brief`.)
    ok_('...labelled with that error and its age (%r)' % _ho.get('note'),
        re.match(r'^±28 m(?: · \d+ s old)?$', _ho.get('note') or ''))
    eq('...not greyed while fresh', _ho.get('grey'), False)
    _fit = _ho.get('fit') or []
    ok_('entering Map view fits the view to include the dot (%r)' % (_fit,),
        [33.9526, -44.5499] in _fit and len(_fit) > 1)
    # --- ...and the map following it -------------------------------------
    #
    # The driver asked for it. At the edges only, at the zoom it is at, and
    # not once a hand is on the map: every pan is tiles down the hotspot.
    _hi = got.get('hereInside') or {}
    eq('the dot moves with the next beat', _hi.get('dots'), [[_hi.get('lat'), -44.5499]])
    eq('a dot that stays in the middle of the map does not move the map',
       (_hi.get('pans'), _hi.get('fit'), _hi.get('view')), ([], None, None))
    # Every message the scanner sends goes through showMap, and its
    # same-card branch fitted the view to the pins on each one: a beat every
    # four seconds undid any pan, the driver's or the follow's.
    _hc = got.get('hereSameCard') or {}
    eq('the same card in a new message does not fit the view again',
       (_hc.get('fit'), _hc.get('view'), _hc.get('pans')), (None, None, []))
    _hm = got.get('hereMoved') or {}
    # With a card up the job stays on the glass (the owner's snaps of 21 Dec
    # 2026): the card's stops would leave it after a pan at zoom 14, so the
    # view is framed again round them and the dot.
    _hm_fit = [list(p) for p in (_hm.get('fit') or [])]
    eq('a dot at the edge with a card up frames the card\'s stops and the dot again, '
       'rather than panning them off the glass',
       (_hm.get('pans'), [_hm.get('lat'), -44.5499] in _hm_fit, len(_hm_fit) > 1),
       ([], True, True))
    # Leaflet says zoomstart for the page's own fit on the way in as it does
    # for a hand on the + button. Read as the driver's, it paused the follow
    # before the follow had moved once.
    ok_('the page\'s own fit is not the driver taking the map: it still follows '
        '(%r, %r)' % (_ho.get('note'), _hm.get('pans')),
        'not following' not in (_ho.get('note') or '')
        and [_hm.get('lat'), -44.5499] in [list(p) for p in (_hm.get('fit') or [])])
    _hr = got.get('hereRough') or {}
    eq('a fix the gate refused is not drawn',
       (len(_hr.get('dots') or []), len(_hr.get('circles') or [])), (0, 0))
    eq('...and does not move the map', _hr.get('pans'), [])
    eq('...and the label says why, with the figure', _hr.get('note'),
       'GPS too rough here (±129 m)')
    _hs = got.get('hereStale') or {}
    eq('a fix the gate called stale is drawn where it was, in grey',
       (_hs.get('dots'), _hs.get('grey'),
        [c.get('colour') for c in (_hs.get('circles') or [])]),
       ([[33.9526, -44.5499]], True, ['#8a8f98']))
    eq('...saying how old', _hs.get('note'), '±28 m · 45 s old')
    # Where the car WAS, half a map's height from the centre: out of the
    # middle, and not a place to take the map.
    eq('a grey dot out of the middle of the map does not move the map',
       _hs.get('pans'), [])
    _hq = got.get('hereSilent') or {}
    ok_('a dot whose beats stopped greys on the page\'s own clock (%r)'
        % ((_hq.get('grey'), _hq.get('note')),),
        _hq.get('grey') is True
        and re.match(r'^±28 m · [2-9] s old$', _hq.get('note') or ''))
    _hn = got.get('hereNone') or {}
    eq('no fix is no dot and no words',
       (_hn.get('note'), len(_hn.get('dots') or []), len(_hn.get('circles') or [])),
       (None, 0, 0))
    eq('out of Map view the label goes with the map',
       (got.get('hereOff') or {}).get('note', 'absent'), None)
    _hl = got.get('hereLate') or {}
    eq('a fix first seen after Map view was entered is drawn',
       _hl.get('dots'), [[33.9706, -44.5499]])
    _lfit = _hl.get('fit') or []
    ok_('...and the view is not fitted to it: the one fit was the entry\'s '
        '(%r, %r)' % (_lfit, _hl.get('view')),
        [33.9706, -44.5499] not in _lfit and _hl.get('view') != [33.9706, -44.5499])
    # A hand on the map. Every message the scanner sends goes through
    # showMap, and it used to re-fit the view to the pins on each one, so a
    # drag lasted until the next beat; the fit, the pan and the view are all
    # held to nothing here.
    _hd = got.get('hereDragged') or {}
    eq('a drag on the map stops it following: a dot out of the middle moves '
       'nothing', (_hd.get('pans'), _hd.get('fit'), _hd.get('view')), ([], None, None))
    ok_('...and the corner says it is not following (%r)' % _hd.get('note'),
        re.match(r'^±28 m(?: · \d+ s old)? · not following$', _hd.get('note') or ''))
    _hz = got.get('hereZoomed') or {}
    eq('a zoom by hand stops it following too',
       (_hz.get('pans'), _hz.get('fit'), _hz.get('view')), ([], None, None))
    _hu = got.get('hereResumed') or {}
    ok_('⛶ Map round again follows the dot again (%r, %r)' % (_hu.get('pans'), _hu.get('fit')),
        len(_hu.get('pans') or []) == 1
        or [got.get('hereResumedLat'), -44.5499] in [list(p) for p in (_hu.get('fit') or [])])
    ok_('...having fitted the view first, as the press always has (%r)'
        % (_hu.get('refit'),), bool(_hu.get('refit')))
    ok_('...and the corner stops saying it is not (%r)' % _hu.get('note'),
        re.match(r'^±28 m(?: · \d+ s old)?$', _hu.get('note') or ''))

    # --- 📷 Snap ----------------------------------------------------------
    #
    # A press that keeps evidence of the screen, so the one thing it may not do
    # is say "saved" over less than it kept — and the other is sit at "…" for
    # the rest of the shift because the car's wifi swallowed the answer.
    snap = got.get('snapControl') or {}
    before = snap.get('before') or {}
    ok_('the 📷 Snap control is on the panel', before.get('shown'))
    ok_('...in the status row, not on the bar of controls',
        before.get('inRow') and not before.get('inBar'))
    eq('...saying what it does', before.get('text'), '📷 Snap')
    # The press photographs the rig's display from whichever screen it is
    # made on — a phone on its side draws this control too — so "this screen"
    # would be false on every screen but the rig's own.
    ok_('...and on its title, what it photographs from any screen: the rig\'s (%r)'
        % before.get('title'),
        (before.get('title') or '').startswith('Snap: keep a picture of the rig\'s own screen'))
    ok_('...and it can be pressed', snap.get('pressed'))
    eq('pressing it posts to /api/snap, once a press', snap.get('posted'),
       ['POST', 'POST', 'POST', 'POST'])
    eq('a snap that kept everything says so on the control',
       (snap.get('saved') or {}).get('text'), '📷 saved')
    eq('...and the label comes back', (snap.get('back') or {}).get('text'), '📷 Snap')
    ok_('...with what the last press kept still on its title (%r)'
        % (snap.get('back') or {}).get('title'),
        'Last time: saved' in ((snap.get('back') or {}).get('title') or ''))
    ok_('...a title that still says whose screen it photographs',
        ((snap.get('back') or {}).get('title') or '').startswith(
            'Snap: keep a picture of the rig\'s own screen'))
    # The server's own line, word for word: a second wording of it on the page
    # is a second place for the reason to go missing.
    eq('a snap with no screenshot says why, on the control',
       (snap.get('partial') or {}).get('text'),
       '📷 saved — no screenshot: grim is not installed')
    no_('...which is not a failure: the rest was kept',
        (snap.get('partial') or {}).get('failed'))
    _refused = snap.get('refused') or {}
    ok_('a snap the rig could not keep at all says not saved, with its reason (%r)'
        % _refused.get('text'),
        (_refused.get('text') or '').startswith('📷 not saved: could not make a folder')
        and _refused.get('failed'))
    _busy = snap.get('busy') or {}
    eq('pressing it while nothing answers puts it to work',
       (_busy.get('text'), _busy.get('off')), ('📷 …', True))
    eq('...and pressing it again while that press is out sends nothing more',
       snap.get('againWhileBusy'), 0)
    _after = snap.get('hungAfter') or {}
    eq('...and at the deadline it says nothing answered, rather than sitting there',
       (_after.get('text'), _after.get('off'), _after.get('failed')),
       ('📷 no answer from the rig', False, True))
    eq('...and then offers itself again', (snap.get('hungBack') or {}).get('text'),
       '📷 Snap')
    # The owner's screenshots of 17 Nov (1024x600, c05858f): the row showed
    # "[…] […]" where this control should be. The rig's Chromium paints with
    # DejaVu, which has no "📷", so the glyph took no room: idle, an empty
    # outline; pressed, " …". The camera is drawn now (the "📷" in the lines
    # above is the drawn icon), and nothing the control paints as text in any
    # state needs a character DejaVu Sans lacks.
    _states = ('before', 'saved', 'back', 'partial', 'refused', 'busy', 'hungAfter',
               'hungBack')
    _lacking = sorted(set(c for k in _states
                          for c in _dejavu_lacks((snap.get(k) or {}).get('painted') or '')))
    eq('every state of 📷 Snap paints only what DejaVu Sans has, the camera drawn '
       '(lacking: %r)' % _lacking, _lacking, [])
    ok_('...and the camera is drawn in every state (%r)'
        % [(snap.get(k) or {}).get('text') for k in _states],
        all(((snap.get(k) or {}).get('text') or '').startswith('📷') for k in _states))

    real = got.get('snapControlReal') or {}
    _reply = real.get('reply') or {}
    ok_('a press against the real server is answered (%r)' % (_reply.get('said'),),
        _reply.get('ok') is True and bool(_reply.get('name')))
    eq('...and the control says the server\'s own line',
       real.get('text'), '📷 ' + (_reply.get('said') or '?'))
    ok_('...and the folder it names is on disk beside the journal',
        os.path.isdir(os.path.join(work, 'snaps', _reply.get('name') or '?')))
    # The row the answer is said on is the shift line's too, and the answer
    # is the longer of the two — so the shift line stands down while it shows
    # and comes back with the label.
    ok_('the shift line was on the status row before the press',
        (snap.get('before') or {}).get('shiftShown'))
    no_('...stands down while the answer is on the control',
        (snap.get('partial') or {}).get('shiftShown'))
    ok_('...and comes back with the label', (snap.get('back') or {}).get('shiftShown'))

    # --- 📷 Snaps, the page ------------------------------------------------
    sp = got.get('snapsPage') or {}
    first = sp.get('first') or []
    ok_('the offers page links to 📷 Snaps, and the link opens it', sp.get('followed'))
    _whens = [s.get('when') for s in first]
    ok_('📷 Snaps lists the snaps on the rig, the two left there among them (%r)'
        % (_whens,), {'2026-01-02 09:00:00', '2026-01-02 09:05:00'} <= set(_whens))
    eq('...newest first', _whens, sorted(_whens, reverse=True))
    _whole = ([s for s in first if s.get('when') == '2026-01-02 09:00:00'] or [{}])[0]
    eq('...showing a whole one\'s panel, camera picture and reader\'s crop side by side, '
       'all loaded',
       [(p.get('src'), p.get('loaded')) for p in _whole.get('pics') or []],
       [('/api/snaps/2026-01-02_09-00-00/panel.png', True),
        ('/api/snaps/2026-01-02_09-00-00/camera.jpg', True),
        ('/api/snaps/2026-01-02_09-00-00/reader.jpg', True)])
    eq('...with a link to save each file under the snap\'s own name, reader.json among them',
       [(l.get('href'), l.get('download')) for l in _whole.get('links') or []],
       [('/api/snaps/2026-01-02_09-00-00/' + f, '2026-01-02_09-00-00-' + f)
        for f in ('panel.png', 'camera.jpg', 'status.json', 'snap.json',
                  'reader.jpg', 'reader.json')])
    eq('...and a link that opens what it names',
       (sp.get('opened') or {}).get('status'), 200)
    _short = ([s for s in first if s.get('when') == '2026-01-02 09:05:00'] or [{}])[0]
    ok_('...and says why a part is missing, with the command that fixes it (%r)'
        % (_short.get('why'),),
        any('grim is not installed' in w for w in _short.get('why') or [])
        and _short.get('fix') == ['sudo apt install grim'])
    eq('...under the line the driving screen said for it',
       _short.get('said'), 'saved — no screenshot: grim is not installed')
    # Ages off the rig's own clock: three days for the two left there, and
    # none at all for the one stamped before the rig's clock was set.
    eq('...each with how long ago it was taken, by the rig\'s clock',
       [(s.get('when'), s.get('age')) for s in first
        if s.get('when') in ('2026-01-02 09:00:00', '2026-01-02 09:05:00',
                             '1970-01-03 00:00:00')],
       [('2026-01-02 09:05:00', '· 3 days ago'), ('2026-01-02 09:00:00', '· 3 days ago'),
        ('1970-01-03 00:00:00', '· age unknown')])
    _sreply = sp.get('reply') or {}
    ok_('pressing 📷 on 📷 Snaps keeps a snap of the rig\'s screen (%r)'
        % (_sreply.get('said'),), sp.get('pressed') and _sreply.get('ok') is True)
    eq('...and pressing it again while that press is out sends nothing more',
       sp.get('postsWhileOut'), 1)
    eq('...saying what the rig kept, in its own words',
       (sp.get('said') or {}).get('text'),
       '%s: %s' % (_sreply.get('name'), _sreply.get('said')))
    eq('...and the list then has the new one at the top',
       ((sp.get('after') or [{}])[0] or {}).get('when'), sp.get('freshWhen'))

    # --- 📷 Snaps: a snap as one file, several as one, and a note on each ----
    from urllib.parse import parse_qs, urlparse
    _WHOLE, _SHORT, _COLD = '2026-01-02_09-00-00', '2026-01-02_09-05-00', '1970-01-03_00-00-00'
    _wdir = os.path.join(work, 'snaps', _WHOLE)

    def _asks(href):
        """The snaps a bundle link names, in the order it names them."""
        u = urlparse(href or '')
        return (u.path, parse_qs(u.query).get('snap', []))

    def _file_text(name):
        with open(os.path.join(_wdir, name), encoding='utf-8', newline='') as fh:
            return fh.read()

    _after = sp.get('after') or []
    _order = [s.get('name') for s in _after]
    _wafter = ([s for s in _after if s.get('name') == _WHOLE] or [{}])[0]
    _about = json.loads(urllib.request.urlopen(base + '/api/snaps', timeout=5).read()
                        .decode('utf-8')).get('about') or {}
    eq('each picture is described in the rig\'s own words for it',
       [p.get('alt') for p in _wafter.get('pics') or []],
       [_about.get(f) for f in ('panel.png', 'camera.jpg', 'reader.jpg')])
    eq('each snap offers itself as one file',
       [_asks(p.get('href')) for p in _wafter.get('picks') or [] if p.get('text') == '⤓ one file'],
       [('/api/snaps/bundle', [_WHOLE])])
    # A series is its first snap and every one listed above it: one tap on
    # the first, with everything newer in the one file.
    _sat = _order.index(_SHORT) if _SHORT in _order else -1
    _sruns = [p for p in (([s for s in _after if s.get('name') == _SHORT] or [{}])[0]
                          .get('picks') or []) if p.get('text', '').startswith('⤓ with the ')]
    eq('...and with every one newer than it, counted, as the series it starts',
       [(p.get('text'), _asks(p.get('href'))) for p in _sruns],
       [('⤓ with the %d newer' % _sat, ('/api/snaps/bundle', [_SHORT] + _order[:_sat]))])
    eq('...and the newest offers no series, there being nothing newer',
       [p.get('text') for p in (_after[0] if _after else {}).get('picks') or []],
       ['⤓ one file'])
    eq('...and the one below it offers itself with the newer one',
       [(p.get('text'), _asks(p.get('href'))) for p in (_after[1] if len(_after) > 1 else {})
        .get('picks') or [] if p.get('text') != '⤓ one file'],
       [('⤓ with the newer one', ('/api/snaps/bundle', _order[1:2] + _order[:1]))])
    eq('nothing ticked, the bar has no link to the ticked ones',
       ((sp.get('barBefore') or {}).get('hidden'), (sp.get('barBefore') or {}).get('drawn')),
       (True, False))
    eq('...two ticked, it offers them as one file, counted',
       ((sp.get('barChosen') or {}).get('drawn'), (sp.get('barChosen') or {}).get('text'),
        _asks((sp.get('barChosen') or {}).get('href'))),
       (True, '⤓ Save 2', ('/api/snaps/bundle', [_SHORT, _WHOLE])))
    eq('...and the list drawn again after a press keeps them ticked, and the bar\'s link with them',
       (sorted(sp.get('ticksAfter') or []), (sp.get('barAfter') or {}).get('text'),
        _asks((sp.get('barAfter') or {}).get('href'))),
       (sorted([_SHORT, _WHOLE]), '⤓ Save 2', ('/api/snaps/bundle', [_SHORT, _WHOLE])))
    eq('...and keeps a note typed and not yet kept',
       sp.get('draftAfter'), 'waiting for offers')

    _one = sp.get('oneFile') or {}
    eq('⤓ one file downloads the snap as one .html, named for it',
       (_one.get('name'), _one.get('failure'), _one.get('error')), (_WHOLE + '.html', None, None))
    _two = sp.get('chosenFile') or {}
    _twotext = open(_two['path'], encoding='utf-8').read() if _two.get('path') else ''
    eq('...and the two ticked download as one, named for the first and last, oldest first',
       (_two.get('name'), re.findall(r'<section id="([^"]+)">', _twotext)),
       ('%s_to_%s.html' % (_WHOLE, _SHORT), [_WHOLE, _SHORT]))
    _off = sp.get('offline') or {}
    eq('the one-snap file opens off the disk with no network, asking nothing of it, with no script',
       (_off.get('error'), _off.get('asked'), _off.get('scripts')), (None, [], 0))
    eq('...titled with the snap and the note it was given', _off.get('title'),
       '📷 Snap %s — trip planner' % _WHOLE)
    eq('...every picture in it drawn',
       [(p.get('alt'), p.get('loaded')) for p in _off.get('pics') or []],
       [(_about.get(f), True) for f in ('panel.png', 'camera.jpg', 'reader.jpg')])
    eq('...each record reading, in the browser, exactly as the file on the rig — a leading line '
       'break and markup in it included',
       [(r.get('file'), r.get('text') == _file_text(r.get('file'))) for r in _off.get('records') or []],
       [('status.json', True), ('snap.json', True), ('reader.json', True)])
    eq('...and each saving as the file itself, under the snap\'s name',
       [(r.get('file'), r.get('saved') == _file_text(r.get('file')), r.get('as'))
        for r in _off.get('records') or []],
       [(f, True, '%s-%s' % (_WHOLE, f)) for f in ('status.json', 'snap.json', 'reader.json')])
    no_('...and fitting a phone\'s width', _off.get('sideways', True))

    eq('the note box holds what the rig will keep, and no more',
       (sp.get('maxLength'), sp.get('noteMax') is not None), (sp.get('noteMax'), True))
    _noted = sp.get('noted') or {}
    eq('a note saved from 📷 Snaps is shown as the rig kept it, trimmed, beside the snap\'s time',
       (_noted.get('heading'), _noted.get('value'), _noted.get('said'), _noted.get('failed')),
       ('— trip planner ', 'trip planner', 'Noted.', False))
    eq('...and is in that snap\'s snap.json on the rig', sp.get('notedOnRig'), 'trip planner')
    _refused = sp.get('refused') or {}
    eq('a note the rig refuses says why, in red, and nothing beside the snap\'s time changes',
       (_refused.get('said'), _refused.get('failed'), _refused.get('heading')),
       ('Not kept: a note is at most %s characters, and this one is %s'
        % (sp.get('noteMax'), (sp.get('noteMax') or 0) + 1), True, ''))
    eq('the note typed before the press, kept over its redraw, is kept when saved',
       ((sp.get('keptDraft') or {}).get('said'), (sp.get('keptDraft') or {}).get('heading')),
       ('Noted.', '— waiting for offers '))
    _cleared = sp.get('cleared') or {}
    eq('...and a blank note then takes it off, beside the time',
       (_cleared.get('said'), _cleared.get('heading'), _cleared.get('failed')),
       ('Note taken off.', '', False))
    with open(os.path.join(work, 'snaps', _COLD, 'snap.json'), encoding='utf-8') as _fh:
        no_('...and on the rig, in that snap\'s snap.json', 'note' in json.load(_fh))
    eq('a rig that does not answer a note is said as that, not as a note kept or refused',
       ((sp.get('unanswered') or {}).get('said'), (sp.get('unanswered') or {}).get('failed'),
        (sp.get('unanswered') or {}).get('heading')),
       ('No answer from the rig, so whether the note was kept is not known.', True, ''))
    eq('...and an answer that is not the rig\'s own reply, as refused',
       ((sp.get('notJson') or {}).get('said'), (sp.get('notJson') or {}).get('failed')),
       ('Not kept: the rig refused it', True))

    # --- the Trip Planner's stops, after a ⌖ press --------------------------
    #
    # Where the destination answer is shown, forgotten when it is, and between
    # offers only. See showStops, unfiledNow and forgetDest in live.html.
    pl = got.get('planner') or {}
    ok_('the stops were measured', bool(pl.get('four')))
    # One lifetime for one answer. live.html forgets the destination a press
    # read at seven moments; the stops are the same press's answer, so they go
    # by the same function at the same seven — and a `destSaid = ''` written
    # anywhere else is an eighth moment the stops would outlive. Six calls
    # for the seven: the ⌖ reply that says nothing is held reaches it through
    # orderDown(), as Drop's reply and the GPS drop do, since a hold that
    # ended went with only half of its names cleared.
    _live = open(os.path.join(ROOT, 'live.html'), encoding='utf-8').read()
    # The fastest order past a pickup that is no door (MV.plannerPickupGap):
    # tests/mapview.test.js holds the gap itself, and nothing held the wiring,
    # so deleting either half below left every suite green (the review of the
    # pages, Dec 2026). wantFor works the gap out and hands it to the walk,
    # inside the walk's key; plannerRun refuses an order while it stands.
    _run = re.search(r'function plannerRun\b[\s\S]*?\n  \}', _live)
    eq('the fastest order is refused past an unnumbered pickup: the gap is worked '
       'out, carried on the walk\'s want and in its key, and plannerRun asks it',
       (bool(re.search(r'var planGap = planDoors\.length\s*\n?\s*\? !\(MV\.plannerPickupGap',
                       _live)),
        'planGap: planGap' in _live,
        "(planGap ? '!pg' : '')" in _live,
        bool(_run and re.search(r'if \(!car \|\| ahead\.length < 2 \|\| want\.planGap\b',
                                _run.group(0)))),
       (True, True, True, True))
    # live.html's money() put a minus on a printed zero, as ui.js's and
    # lite's did: -0.004 at two places was "-$0.00". Lifted out and run.
    _m = subprocess.run(
        ['node', '-e',
         'const s=require("fs").readFileSync(process.argv[1],"utf8");'
         'const f=new Function(s.match(/function money\\b[\\s\\S]*?\\n  \\}/)[0]'
         '+";return money")();'
         'console.log(JSON.stringify([f(-0.004,2),f(-0.4,0),f(-1.25,2),f(14,2),f(null,2)]));',
         os.path.join(ROOT, 'live.html')], capture_output=True, text=True)
    eq('live.html\'s money prints no minus on a zero',
       _m.stdout.strip() or _m.stderr.strip()[-300:],
       json.dumps(['$0.00', '$0', '-$1.25', '$14.00', '--'], separators=(',', ':')))
    # The planner's doors (drawMap's planRun), lifted out and run: a door no
    # other mark stands for carries its place in the fastest order inside its
    # ring — but a door found only as an area keeps its '≈' there, and when
    # the badge was gated on a pinned door alone that door's number was
    # drawn nowhere (the review of 23 Dec 2026). Pinned: the badge; a ring
    # door: the number in it; an area: '≈' in it and the badge over it.
    _pd = subprocess.run(
        ['node', '-e',
         'const s=require("fs").readFileSync(process.argv[1],"utf8");'
         'const blk=s.match(/      planRun\\.doors\\.forEach\\(function \\(d\\) \\{[\\s\\S]*?\\n      \\}\\);/)[0];'
         'const rings=[],badges=[];'
         'const put=(at,c,say,tip,ring,label)=>rings.push(label);'
         'const L={marker:(ll,o)=>({addTo(){badges.push(o.icon.html);return this;}}),divIcon:(o)=>o};'
         'const planRun={doors:['
         '{at:{lat:33.91,lon:-44.51},pinned:true,n:1,kind:"pickup"},'
         '{at:{lat:33.92,lon:-44.52},n:2,kind:"dropoff",label:"D2"},'
         '{at:{lat:33.93,lon:-44.53,approx:true},n:3,kind:"dropoff",label:"D3"}]};'
         'new Function("planRun","put","L","mapLayer",blk)(planRun,put,L,{});'
         'console.log(JSON.stringify({rings,badges}));',
         os.path.join(ROOT, 'live.html')], capture_output=True, text=True)
    eq('every planner door in the fastest order shows its number: a pinned door '
       'by the badge, a ring door inside its ring, an area-only door by the badge '
       'over its \u2248',
       _pd.stdout.strip() or _pd.stderr.strip()[-300:],
       json.dumps({'rings': ['2', '\u2248'], 'badges': ['1', '3']},
                  separators=(',', ':'), ensure_ascii=False))
    # The owner's snaps of 22 Dec 2026: the restaurant switch on the map was
    # an empty box. It wrote "🍴" into its control, and the rig's Chromium
    # paints with DejaVu, which has nothing past the Basic Multilingual Plane
    # (the 📷 control's story, above). It is drawn now (an inline SVG in the
    # text's colour); and nothing the page writes into a map control
    # (innerHTML, textContent in a Leaflet control's onAdd) or a divIcon's
    # html — the pins' letters, the numbers, the counts — carries a character
    # past U+FFFF, read off the source so a new one fails here before a
    # drive.
    _iconish = []
    for _m2 in re.finditer(r'L\.divIcon\(\{[\s\S]*?\}\)', _live):
        _iconish.append(_m2.group(0))
    for _m2 in re.finditer(r'onAdd: function[\s\S]*?\n      \}', _live):
        _iconish.append(_m2.group(0))
    for _m2 in re.finditer(r'[^\n]*\.innerHTML = [^\n]*', _live):
        _iconish.append(_m2.group(0))
    _wide = sorted(set(c for t in _iconish for c in t if ord(c) > 0xFFFF))
    eq('no map control or divIcon is written a character past U+FFFF, which DejaVu '
       'cannot paint (%d places read; past it: %r)' % (len(_iconish), _wide),
       (_wide, len(_iconish) > 5), ([], True))
    ok_('...and the restaurant switch is drawn, in the text\'s colour',
        bool(re.search(r"a\.innerHTML = FOOD_GLYPH", _live))
        and bool(re.search(r"var FOOD_GLYPH = '<svg[^;]*fill=\"currentColor\"", _live)))
    # The owner's snaps of 31 Oct: an Uber and a DoorDash order at once, the
    # DoorDash one with no end read. The caption names the app and what is
    # drawn for it, and ②'s map label is drawing only: searched for the walk,
    # never among `names` (so never `found`, posted or a figure's point).
    eq('two apps, the DoorDash end not read: the caption says so, and its map label is '
       'drawn only (never among the names searched for pins)',
       ("'DoorDash dropoff not read yet'" in _live,
        "drawn ≈ from DoorDash\\'s map" in _live,
        bool(re.search(r"var names = \[pickQ, o\.dropoff, held, held2\]", _live)),
        'guess2: guess2' in _live and 'areas.guess2' in _live),
       (True, True, True, True))
    eq('live.html forgets the destination and the stops in one place, at every '
       'moment it forgets either',
       (len(re.findall(r"(?<!var )\bdestSaid = ''", _live)),
        len(re.findall(r"(?<!var )\bplannerSaid = null", _live)),
        _live.count('forgetDest();')), (1, 1, 6))
    eq('the Trip Planner a press read is shown stop by stop, in the order the '
       'phone listed them',
       (pl.get('four') or {}).get('lines', [])[:4],
       ['▸ Pickup by 11:52 · Burger Barn · 310 Mill St, Ruswold',
        '▸ Pickup ×2 by 12:05 · Taco Hut',
        '▸ Dropoff by 12:31 · Lee M. · 77 Birch Ln NW, Ruswold, GA 90675',
        '▸ Dropoff by 12:48 · Sam R.'])
    eq('a stop read as "oe Burger Barn" — the stop\'s icon as letters — is shown '
       'without the "oe "', ((pl.get('four') or {}).get('lines') or [''])[0],
       '▸ Pickup by 11:52 · Burger Barn · 310 Mill St, Ruswold')
    # The scanner refuses to guess which of two dropoffs is the order in the
    # car's, and the panel says so rather than leaving the driver to work out
    # why the button is still amber — under the stops, and in full on the
    # button's title. In the scanner's words: the page counts nothing itself.
    eq('...saying, with two dropoffs on it, that the order\'s end was not guessed',
       ((pl.get('four') or {}).get('lines', [])[4:],
        'does not guess' in ((pl.get('four') or {}).get('title') or '')),
       (['2 dropoffs: end not guessed'], True))
    eq('...and the press is answered: no "reading…", and no failure',
       ((pl.get('four') or {}).get('label'), (pl.get('four') or {}).get('failed')),
       ('⌖ Scan', False))
    # ...and the moment the order HAS an end, whichever read gave it, the note
    # goes: "end not guessed" beside a green "Read as: …" was two answers to
    # one question on the glass at once. The stops stay; they are still the
    # trip's.
    _fe = pl.get('fourThenEnd') or {}
    eq('an end read after the planner takes the "not guessed" line away, and leaves '
       'the stops', (_fe.get('lines'), _fe.get('done'), _fe.get('title')),
       ((pl.get('four') or {}).get('lines', [])[:4], True,
        'Read as: 12 Oak St, Harrowen, GA 90660. Press again to read it afresh.'))
    eq('a list the rig could not see both ends of is said to be why the end was not '
       'guessed', ((pl.get('list') or {}).get('lines', [])[1:],
                   'both ends' in ((pl.get('list') or {}).get('title') or '')),
       (['list cut off: end not guessed'], True))
    eq('...and a dropoff that did not read whole, in its own words',
       ((pl.get('address') or {}).get('lines', [])[1:],
        'street and a town' in ((pl.get('address') or {}).get('title') or '')),
       (['dropoff address unread'], True))
    eq('a planner longer than four stops shows three and says how many more',
       (pl.get('six') or {}).get('lines'),
       ['▸ Pickup by 11:41 · Shop 1', '▸ Pickup by 11:42 · Shop 2',
        '▸ Pickup by 11:43 · Shop 3', '+ 3 more stops'])
    eq('a card being judged takes their room', (pl.get('underVerdict') or {}).get('shown'),
       False)
    eq('...and they are back when it goes', (pl.get('afterVerdict') or {}).get('shown'),
       True)
    eq('the rig re-aiming takes their room too, and gives it back when it scans',
       ((pl.get('aiming') or {}).get('shown'), (pl.get('afterAiming') or {}).get('shown')),
       (False, True))
    eq('an offer put on the record forgets them, as it forgets the destination',
       (pl.get('afterNewOffer') or {}).get('shown'), False)
    eq('a planner with one dropoff shows its stop, and the button goes green off '
       'the dropoff line after it',
       ((pl.get('one') or {}).get('lines'), (pl.get('one') or {}).get('done')),
       (['▸ Dropoff by 4:18 · Pat Q. · 4821 Kestrel Dr, Harrowen'], True))
    # Taken in the same turn as the click, so it is the press that did it and
    # not the one-second tick, and with the stops and a green button on the
    # glass first — a press over nothing has nothing to forget.
    #
    # Changed 24 Oct, at the owner's ask ("Would there be a way to have the
    # scan button also merge?"): this pinned that a press forgot the stops
    # too. The server no longer forgets the held planner at a press (its read
    # MERGES into it, Assemble.mergePlanner's `pressed`), so a panel that
    # dropped them would differ from a reload: the press forgets its green
    # answer, and the order in the car's stops stay, in the same turn and
    # after the tick.
    _rp = pl.get('repressed') or {}
    eq('a press forgets what the last one read before it asks again, and keeps the '
       'stops the order in the car keeps',
       (_rp.get('shown'), _rp.get('done'), _rp.get('label'), _rp.get('lines')),
       (True, False, '⌖ reading…', ['▸ Dropoff by 4:18 · Pat Q. · 4821 Kestrel Dr, Harrowen']))
    eq('...and they stay through the next tick, as a reload would show them',
       (pl.get('repressedLater') or {}).get('shown'), True)
    ok_('the premise: the stops are on the glass when Drop is pressed',
        (pl.get('beforeDrop') or {}).get('shown'))
    eq('putting the order down takes its stops off the glass with the answer, not '
       'at the next tick', (pl.get('atDrop') or {}).get('shown', '<not seen>'), False)
    eq('a panel reloaded mid-delivery shows the stops the server kept on the order',
       (pl.get('reloaded') or {}).get('lines'),
       ['▸ Dropoff by 4:18 · Pat Q. · 4821 Kestrel Dr, Harrowen'])
    _re = pl.get('reloadedEnd') or {}
    eq('...and, with an end on the order, no "not guessed" beside it',
       (len(_re.get('lines') or []), _re.get('done'),
        [l for l in _re.get('lines') or [] if 'not guessed' in l]), (4, True, []))
    eq('...and none with nothing held', (pl.get('reloadedNone') or {}).get('shown'), False)

    # --- a rig that cannot see ----------------------------------------------
    #
    # The owner's rig read once in 9.4 days with the heartbeat beating and this
    # page saying "scanner reading" throughout. The camera's word rides the beat
    # now, and the page puts it where the verdict goes: red, and not PASS.
    _pal = dict(re.findall(r'(--[a-z0-9-]+):\s*#([0-9a-fA-F]{6})\s*;',
                           open(os.path.join(ROOT, 'styles.css')).read()))

    def _rgb(var):
        h = _pal.get(var, '000000')
        return 'rgb(%d, %d, %d)' % tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

    _red, _black = _rgb('--no'), _rgb('--bg')

    def _panel(d):
        # The panel's state, without `novalue`: that is the rate's box standing
        # down, which the `rate` field says on its own.
        return ' '.join(c for c in (d.get('cls') or '').split() if c != 'novalue')

    bl = got.get('blind') or {}
    eq('a rig that cannot see was measured on the three panels it is bolted to',
       sorted(bl), ['1024x600', '480x320', '800x480'])
    for _pn in ('800x480', '1024x600', '480x320'):
        _b = bl.get(_pn) or {}
        _see, _st = _b.get('seeing') or {}, _b.get('stalled') or {}
        _sb = _b.get('seeingBeat') or {}
        ok_('[%s] measured in the phone layout, over a PASS on the panel (%r)'
            % (_pn, _see.get('cls')),
            _see.get('phone') and 'no' in (_see.get('cls') or '').split())
        eq('[%s] a beat saying the camera can see changes nothing' % _pn,
           (_sb.get('cls'), _sb.get('label'), _sb.get('rate'), _sb.get('conn')),
           (_see.get('cls'), _see.get('label'), _see.get('rate'), 'scanner reading'))
        eq('[%s] a stalled camera takes the verdict\'s place, by name' % _pn,
           (_panel(_st), _st.get('label')), ('verdict blind', 'CAMERA STALLED'))
        eq('[%s] ...in red where PASS is not: the word, and a dashed border on black'
           % _pn,
           (_st.get('labelColor'), _st.get('border'), _st.get('borderColor'),
            _st.get('fill')), (_red, 'dashed', _red, _black))
        eq('[%s] ...a warning sign where PASS has its cross' % _pn,
           _st.get('glyph'), '"⚠ "')
        # The chip: what is wrong and the driver's remedy. How often the rig
        # restarts it is in the sentence one tap away, below.
        ok_('[%s] ...and the line saying what to do, red as well (%r)'
            % (_pn, _st.get('note')),
            (_st.get('note') or '').startswith('SAME PICTURE')
            and 'reseat its cable' in (_st.get('note') or '')
            and _st.get('noteColor') == _red)
        # A stall within ten minutes of the last restart over one is sat out,
        # not restarted (STALL_AGAIN in scan_pi.py), and the beat cannot tell
        # the panel which this is. "The rig restarts it" was untrue for those
        # ten minutes; how often it does is true of both.
        ok_('[%s] ...saying how often the rig restarts it, which is true of a '
            'stall it is sitting out as well (%r)' % (_pn, _st.get('note')),
            'at most once in ten minutes' in (_st.get('noteTitle') or ''))
        # Not "RESTARTING" on the chip: a stall inside STALL_AGAIN is sat out.
        ok_('[%s] ...and the chip does not say it is restarting (%r)'
            % (_pn, _st.get('note')), 'RESTART' not in (_st.get('note') or '').upper())
        ok_('[%s] ...the word and the line whole, inside the card, on the glass'
            % _pn, _st.get('labelIn') and _st.get('noteIn') and _st.get('noteWhole'))
        eq('[%s] ...and no rate: the frozen card\'s figure is not vouched for' % _pn,
           _st.get('rate'), '')
        eq('[%s] ...the connection line no longer saying it is reading' % _pn,
           _st.get('conn'), 'scanner running, cannot see')
        # ...nor the dot beside it, which is the page's one answer to "is
        # anything still reading offers". Green there and red words beside it
        # was the same question answered twice, two ways.
        eq('[%s] ...and the dot beside it red with them, green while it could see'
           % _pn, (_see.get('dot'), _st.get('dot')), (True, False))
        eq('[%s] ...and the bar where it was, every control the same' % _pn,
           _st.get('bar'), _see.get('bar'))
        ok_('[%s] ...nor the page grown past the glass' % _pn, _st.get('fits'))
        eq('[%s] a fresh-looking reading of the frozen card does not take the '
           'place back' % _pn, (_b.get('frozenRead') or {}).get('label'),
           'CAMERA STALLED')
        _dk = _b.get('dark') or {}
        # A box too dark to be sure of seeing in. Named for what the rig knows,
        # which is not whether the phone is there: a phone turned down low
        # reads the same as an empty mount, so a word or a line saying it is
        # gone tells a driver whose phone is in the mount and lit that it is
        # not — and the remedy that works, the brightness, went unsaid. Nor
        # whether a card arriving would be seen: on a lit dark-mode screen
        # reading 15 to 19 the motion gate notices it, on a light one at the
        # same reading it does not, and the reading cannot tell them apart.
        eq('[%s] a box too dark to be sure of seeing in is named for what the '
           'rig knows' % _pn,
           (_panel(_dk), _dk.get('label')), ('verdict blind', 'TOO DARK TO BE SURE'))
        ok_('[%s] ...with its own line, whole inside the card (%r)'
            % (_pn, _dk.get('note')),
            _dk.get('note') and _dk.get('noteIn')
            and _dk.get('noteWhole') and _dk.get('labelIn'))
        ok_('[%s] ...asking for the phone in the mount AND its brightness up, '
            'since a dim one reads the same as none (%r)' % (_pn, _dk.get('note')),
            'in the mount' in (_dk.get('note') or '')
            and 'brightness up' in (_dk.get('note') or ''))
        # "No lit screen the rig can see in its box" was this line, in red
        # between every offer, over a lit dark-mode screen the gate would have
        # caught a card on.
        ok_('[%s] ...saying the rig may miss an offer, not that there is no lit '
            'screen (%r)' % (_pn, _dk.get('note')),
            'MAY MISS OFFERS' in (_dk.get('note') or '')
            and 'may miss an offer' in (_dk.get('noteTitle') or '')
            and 'lit screen' not in (_dk.get('note') or '')
            and 'lit screen' not in (_dk.get('noteTitle') or ''))
        eq('[%s] ...and the bar where it was' % _pn, _dk.get('bar'), _see.get('bar'))
        _bk = _b.get('back') or {}
        eq('[%s] seeing again gives the verdict back' % _pn,
           (_bk.get('cls'), _bk.get('label'), _bk.get('rate'), _bk.get('conn')),
           (_see.get('cls'), _see.get('label'), _see.get('rate'), 'scanner reading'))
        eq('[%s] ...the dot red while it was too dark to be sure, and green again'
           % _pn, (_dk.get('dot'), _bk.get('dot')), (False, True))
        _id = _b.get('idleDark') or {}
        eq('[%s] between offers it is said in place of WAITING FOR AN OFFER' % _pn,
           (_panel(_id), _id.get('label')), ('verdict blind', 'TOO DARK TO BE SURE'))
        # The reading under the word read a pay and no verdict, so without the
        # blind rule this line is noVerdictSaid's "pay, no time — box may cut
        # it off": ▣ Set box, over a camera that cannot see.
        eq('[%s] ...with no line claiming there is no offer, or a box cutting the '
           'pay off, on a screen it cannot see' % _pn, _id.get('detail'), '')
        eq('[%s] a word this page was not taught still takes the place' % _pn,
           (_panel(_b.get('unknown') or {}), (_b.get('unknown') or {}).get('label')),
           ('verdict blind', 'CANNOT SEE'))
        _rs = _b.get('restarted') or {}
        eq('[%s] the process that said it is gone once the autopilot speaks for '
           'the next one' % _pn, (_panel(_rs), _rs.get('label')),
           ('verdict empty', 'CHECKING'))

finally:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
    for _p in nbx_procs + [nbx_fake]:
        _p.kill()

print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
      else '\nAll %d dashboard checks passed' % ok)
sys.exit(1 if bad else 0)
