"""Tests for keeping a record of the offers that were read.

    python3 rpi/test_journal.py

Every interesting case here is one that cannot be produced through a camera: a
card read twice, a card that improves after the first confident look, a card
still on screen when the scanner is restarted under it. Those are exactly the
cases that turn one offer into two in a year of data, or lose one entirely.
"""

import json
import os
import time
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import journal as JR
import offer_parser as P
from accumulate import OfferAccumulator
from accumulate import SCANS_PER_OFFER as ACCUM_SCANS

ok = bad = 0
MONEY = {'target': 25, 'band': 15, 'costPerMile': 0.30}


def eq(name, got, want):
    global ok, bad
    good = got == want or (isinstance(want, float) and isinstance(got, (int, float))
                           and got is not None and abs(got - want) < 0.001)
    if good:
        ok += 1
    else:
        bad += 1
        print('FAIL  %s: got %r want %r' % (name, got, want))


def ok_(name, cond):
    eq(name, bool(cond), True)


work = tempfile.mkdtemp()


def fresh(name='j.jsonl'):
    path = os.path.join(work, name)
    if os.path.exists(path):
        os.remove(path)
    return JR.OfferLog(JR.Journal(path))


def feed(log, texts, start=1_700_000_000.0, step=0.5, acc=None):
    """Push readings through the real accumulator and the real rate()."""
    acc = acc or OfferAccumulator()
    rows = []
    for i, text in enumerate(texts):
        parsed = acc.add(P.parse(text), now=start + i * step)
        rate = P.rate(parsed, MONEY)
        rows.append(log.consider(parsed, rate, now=start + i * step))
    return rows


OFFER = '$12.45 5 min (1.2 mi) away 23 min (8.4 mi) trip'
OTHER = '$8.75 4 min (0.9 mi) away 16 min (5.2 mi) trip'

# --- one offer, however many times it is read -------------------------------
log = fresh()
rows = feed(log, [OFFER] * 6)
written = [r for r in rows if r]
eq('one card read six times writes one row', len(written), 1)
eq('...and that is what is on disk', len(log.journal.rows()), 1)

kept = log.journal.rows()[0]
eq('the payout is kept', kept['pay'], 12.45)
eq('the time is kept', kept['minutes'], 28.0)
eq('the distance is kept', kept['miles'], 9.6)
eq('the rate is kept', kept['perHour'], 20.51)
eq('the raw rate is kept too', kept['grossPerHour'], 26.68)
eq('and what was deducted', kept['cost'], 2.88)
eq('the verdict is kept', kept['state'], 'no')
eq('with the target it was judged against', kept['target'], 25)
eq('...and the running cost', kept['costPerMile'], 0.30)
ok_('it is stamped in epoch milliseconds', kept['at'] > 1_600_000_000_000)
eq('the schema is stamped', kept['v'], JR.SCHEMA)
eq('a real ride is not suspect', kept['suspect'], False)
# The reading itself, which this file deliberately did NOT keep until now.
#
# The omission had a stated reason — "the useful part is already parsed into
# numbers; what is left is pickup addresses" — and that reason was superseded by
# a later change: `places` stores exactly those addresses, in the row, in the
# CSV and in the sync. What was left out to protect is now kept beside it.
#
# What the omission cost is measurable. 568 real offers on record and not one
# recoverable card, so every question about the parser has been answered against
# rendered replicas — and the "Avg. wait time at pickup" line that switched the
# running cost off on a third of one shift was found only from three mangled
# fragments that survived in `places`, because the addresses were kept and the
# text was not.
# `.get`, not `[...]`. A missing key here raised a KeyError and took the rest of
# the file with it, so removing the field looked like a crash rather than a
# failed check — and every check below it stopped running. A mutation that stops
# the suite is not the same as a mutation the suite catches.
eq('the reading is kept, so the corpus can be this driver\'s own cards',
   kept.get('text'), OFFER)
eq('...and it is bounded, because a bad crop reads half the map as well',
   len(kept.get('text') or '') <= JR.TEXT_KEPT, True)

# ...and bounded is only half of it. The bound was 220, and the first export to
# carry this column came back with 99 of its 309 cards sitting exactly on it: a
# third of the corpus cut off, and cut off at the END, where the pickup, the
# dropoff and a ride's second leg are written. The check above passes at any cap
# at all, including one that keeps nothing useful — an upper bound cannot say
# whether the column does its job.
#
# This is a real card off the driver's own phone, at the length a real card
# actually runs to. Kept whole or the column is not worth having.
LONG_CARD = (
    "| UR jiedmont Park a ; y ees ae ave ied nA SS S ANKHEAD : ' ; - CCE "
    "CiGem Exclusive x i + $11.42 Guaranteed (incl. tip) 14 min (2.0 mi) "
    "total Taco Bell (930 Spring Street) I Evan Oller Jr Blvd NW & Spring "
    "St NW, Solvane Avg. wait time at pickup: 3 min Accept Decline")
long_log = fresh('long.jsonl')
feed(long_log, [LONG_CARD] * 3)
long_kept = (long_log.journal.rows()[0] if long_log.journal.rows() else {}).get('text') or ''
ok_('a real card is longer than the old cap (%d chars)' % len(LONG_CARD),
    len(LONG_CARD) > 220)
eq('...and the cap keeps one whole rather than cutting its addresses off',
   long_kept, LONG_CARD)

# --- what the reader saw, all of it -----------------------------------------
#
# Two separate things the journal keeps so a question about the OCR can be asked
# of what the camera really produced.
#
# The LINE BREAKS. Every parser rule works on the flattened text, and flattening
# throws away which line each figure sat on — which is the part of a card's
# meaning the last two parser fixes had to rediscover from punctuation.
LINED = ('$8.40 Guaranteed (incl. tip)\n'
         '2.4 mi \u00b7 20 min\n'
         'Pickup McDonald\'s\n'
         'Vosk Pkwy NW, Ivyhame')
lines_log = fresh('lines.jsonl')
feed(lines_log, [LINED] * 3)
lined = (lines_log.journal.rows() or [{}])[-1]
ok_('the reading is kept with its line breaks', '\n' in (lined.get('text') or ''))
eq('...exactly as the reader gave it', lined.get('text'), LINED)

# ...and EVERY FRAME, not the one that won. A card is read several times and the
# frames disagree; that disagreement is the whole reason the accumulator exists,
# and only the winner used to reach disk.
DIM = "$8.40 Guaranteed (incl. tip) 2.4 mi + 20 min Pickup McDonald's"
GLARE = "$8.40 Guaranteed (incl. tip) 2.4 mi + 20 min Pickup McDonaId's"   # a misread
frames_log = fresh('frames.jsonl')
feed(frames_log, [DIM, GLARE, DIM, GLARE])
# The LAST row, not the first. A reading that improves is appended, and the
# export takes the latest per offer — so the first row is what was known
# after one frame, which is exactly what this is checking is not all there is.
kept_row = (frames_log.journal.rows() or [{}])[-1]
scans = kept_row.get('scans') or []
ok_('every distinct reading of the card is kept', len(scans) >= 2)
ok_('...including the one that lost the vote', GLARE in scans)
ok_('...and the one that won', DIM in scans)
eq('...with the repeats left out, because a still card says the same thing',
   len(scans), len(set(scans)))
ok_('...and each of them bounded like the reading itself',
    all(len(t) <= JR.TEXT_KEPT for t in scans))

# A card read once has nothing to disagree with, and must not grow a list for
# the sake of it.
one_log = fresh('one.jsonl')
feed(one_log, [DIM])
only = (one_log.journal.rows() or [{}])[-1]
ok_('a card read once still records what was read',
    (only.get('scans') or [None])[0] == DIM)

# The bound. A card that will not settle is exactly the one producing the most
# distinct texts, and it must not be the one that fills the SD card.
many_log = fresh('many.jsonl')
feed(many_log, ["$8.40 Guaranteed (incl. tip) 2.4 mi + 20 min Pickup McDonald's %d" % i
                for i in range(20)])
many = (many_log.journal.rows() or [{}])[-1]
ok_('...and a card that never settles cannot grow without bound',
    len(many.get('scans') or []) <= ACCUM_SCANS)

# --- two different offers are two rows --------------------------------------
# One accumulator across both, as the scan loop has.
log = fresh()
shared = OfferAccumulator()
feed(log, [OFFER, OFFER], acc=shared)
feed(log, [OTHER, OTHER], start=1_700_000_100.0, acc=shared)
rows = log.journal.rows()
eq('a different offer is a second row', len(rows), 2)
ok_('with different ids', rows[0]['id'] != rows[1]['id'])
eq('the second is its own payout', rows[1]['pay'], 8.75)

# --- a reading that improves supersedes rather than duplicating -------------
# The first confident look has the journey but not the item count, which arrives
# a frame or two later and adds the shopping allowance to the billed time. Both
# readings are kept, under one id, so the correction is visible instead of the
# first guess being all there is.
SHOP = {'target': 25, 'band': 15, 'costPerMile': 0.30, 'secondsPerItem': 90}
path = os.path.join(work, 'grow.jsonl')
if os.path.exists(path):
    os.remove(path)
log = JR.OfferLog(JR.Journal(path))
acc = OfferAccumulator()
t = 1_700_000_000.0
for i, text in enumerate(['$7.09 34 min (3.6 mi) total',
                          '$7.09 34 min (3.6 mi) total',
                          '$7.09 6 items (6 units) 34 min (3.6 mi) total',
                          '$7.09 6 items (6 units) 34 min (3.6 mi) total']):
    parsed = acc.add(P.parse(text), now=t + i * 0.5)
    log.consider(parsed, P.rate(parsed, SHOP), now=t + i * 0.5)
rows = log.journal.rows()
eq('a better reading is written', len(rows), 2)
eq('...under the same offer id', len({r['id'] for r in rows}), 1)
ok_('...in order', [r['seq'] for r in rows] == sorted(r['seq'] for r in rows))
eq('the first row had no item count', rows[0]['items'], None)
eq('the last row has it', rows[-1]['items'], 6.0)
eq('...and bills the shopping time', rows[-1]['billedMinutes'], 43.0)
ok_('which is the worse, truer rate', rows[-1]['perHour'] < rows[0]['perHour'])

# --- a bad frame in the middle does not re-arm the record -------------------
# A clipped payout parses as nothing at all. The spoken verdict clears itself on
# that, deliberately; the journal must not, or one glare frame during the
# resample burst records the card a second time.
log = fresh()
acc = OfferAccumulator()
t = 1_700_000_000.0
for i, text in enumerate([OFFER, OFFER, '', '', OFFER, OFFER]):
    parsed = acc.add(P.parse(text), now=t + i * 0.5)
    rate = P.rate(parsed, MONEY)
    if rate['ready']:
        log.consider(parsed, rate, now=t + i * 0.5)
eq('a glare frame does not duplicate the offer', len(log.journal.rows()), 1)

# --- a restart under the same card does not record it again -----------------
path = os.path.join(work, 'restart.jsonl')
if os.path.exists(path):
    os.remove(path)
first = JR.OfferLog(JR.Journal(path))
feed(first, [OFFER] * 3)
eq('the first run recorded it', len(first.journal.rows()), 1)

second = JR.OfferLog(JR.Journal(path))      # the scanner crashed and came back
resumed = second.resume(now=1_700_000_006.0)
ok_('it picks up where it left off', resumed is not None)
feed(second, [OFFER] * 3, start=1_700_000_006.0)
eq('the same card is not recorded twice', len(second.journal.rows()), 1)

# ...but a genuinely new offer after a restart still is.
feed(second, [OTHER] * 2, start=1_700_000_020.0)
eq('a new offer after a restart is recorded', len(second.journal.rows()), 2)

# ...and coming back long afterwards is a new offer, not a continuation.
third = JR.OfferLog(JR.Journal(path))
eq('an old row is not resumed',
   third.resume(now=1_700_000_020.0 + JR.RESUME_WINDOW_MS / 1000.0 + 60), None)

# --- a partial reading is kept and flagged, not silently dropped ------------
# A single leg whose "total" the reader mangled, and a two-leg card no frame
# ever caught both halves of, both look complete and both read far too well: a
# card's first leg alone is a shorter, better-paying job than the card is. They
# used to be refused, which made the offer vanish — and a gap nothing accounts
# for is the worst thing to find in a file being read back months later.
log = fresh()
acc = OfferAccumulator()
for i in range(2):
    parsed = acc.add(P.parse('$12.45 23 min (8.4 mi) trip'), now=1_700_000_000.0 + i * 0.5)
    whole = parsed['complete'] and (parsed.get('hasTotal') or (parsed.get('legs') or 0) >= 2)
    log.consider(parsed, P.rate(parsed, MONEY), now=1_700_000_000.0 + i * 0.5, whole=whole)
rows = log.journal.rows()
eq('a fragment is still recorded', len(rows), 1)
eq('...and marked as one', rows[0]['whole'], False)
eq('...with the reading it actually got', rows[0]['minutes'], 23.0)

# A card seen whole is marked whole, so the two can be told apart.
log = fresh()
acc = OfferAccumulator()
for i in range(2):
    parsed = acc.add(P.parse(OFFER), now=1_700_000_000.0 + i * 0.5)
    whole = parsed['complete'] and (parsed.get('hasTotal') or (parsed.get('legs') or 0) >= 2)
    log.consider(parsed, P.rate(parsed, MONEY), now=1_700_000_000.0 + i * 0.5, whole=whole)
eq('a card seen whole says so', log.journal.rows()[0]['whole'], True)

# And a fragment that later comes good supersedes itself, so the last row of the
# offer is the true one rather than the flattering one.
log = fresh()
acc = OfferAccumulator()
t = 1_700_000_000.0
for i, text in enumerate(['$12.45 5 min (1.2 mi) away'] * 2 + [OFFER] * 2):
    parsed = acc.add(P.parse(text), now=t + i * 0.5)
    rate = P.rate(parsed, MONEY)
    if not rate['ready']:
        continue
    whole = parsed['complete'] and (parsed.get('hasTotal') or (parsed.get('legs') or 0) >= 2)
    log.consider(parsed, rate, now=t + i * 0.5, whole=whole)
rows = log.journal.rows()
eq('the fragment and the full reading share an id', len({r['id'] for r in rows}), 1)
eq('the last row is the whole card', rows[-1]['whole'], True)
eq('...with both legs', rows[-1]['minutes'], 28.0)
ok_('...and it is the less flattering figure', rows[-1]['perHour'] < rows[0]['perHour'])

# --- nonsense is flagged, never dropped -------------------------------------
log = fresh()
feed(log, ['$1450.00 3 min (0.1 mi) total'] * 2)
rows = log.journal.rows()
eq('an implausible reading is still written', len(rows), 1)
eq('...but flagged', rows[0]['suspect'], True)

# --- a broken journal must never stop the scanner ---------------------------
broken = JR.OfferLog(JR.Journal(os.path.join(work, 'no', 'such', 'dir.jsonl')))
acc = OfferAccumulator()
parsed = acc.add(P.parse(OFFER), now=1.0)
eq('an unwritable journal returns nothing',
   broken.consider(parsed, P.rate(parsed, MONEY), now=1.0), None)
eq('...and says so once', broken.journal._error is not None, True)
eq('...and reading it back is empty, not an explosion',
   broken.journal.rows(), [])
# ...and it does not pretend the card is on disk.
#
# `id` is assigned the moment consider() decides a reading is a new card,
# BEFORE the append is attempted, so it says only that this process has a name
# for the card. scan_pi's health counter was reading it as "this card reached
# the file": with the journal unwritable — an SD card remounted read-only
# mid-shift is the classic Pi failure — eight cards produced eight ids, zero
# rows, and the two-minute status line read "8 cards seen, 8 recorded". The one
# counter built to say how much the journal is missing reported no misses at
# the moment it was missing everything.
ok_('a card the journal refused has an id all the same', broken.id is not None)
eq('...and nothing recorded as having landed', broken.landed_id, None)
ok_('...so the two do not agree, which is what the health line asks',
    broken.landed_id != broken.id)
# The same question of a journal that works has to answer the other way, or
# the check above is satisfied by a counter that never counts anything.
good = fresh()
feed(good, [OFFER])
ok_('a card that reached the file says so', good.landed_id is not None)
eq('...naming the card that landed', good.landed_id, good.id)
# One failure does not condemn the next success: a card lands after the disk
# comes back, and the counter has to follow it.
recovered = JR.OfferLog(JR.Journal(os.path.join(work, 'recovered.jsonl')))
acc2 = OfferAccumulator()
p2 = acc2.add(P.parse(OFFER), now=1.0)
recovered.journal.path = os.path.join(work, 'no', 'such', 'dir.jsonl')
recovered.consider(p2, P.rate(p2, MONEY), now=1.0)
eq('a refused card leaves the landed marker alone', recovered.landed_id, None)
recovered.journal.path = os.path.join(work, 'recovered.jsonl')
acc3 = OfferAccumulator()
p3 = acc3.add(P.parse(OTHER), now=200.0)
recovered.consider(p3, P.rate(p3, MONEY), now=200.0)
eq('...and the next card that lands sets it', recovered.landed_id, recovered.id)

# --- a journal that stays broken keeps saying so ----------------------------
#
# "Say it once" became "say it once, ever". A path that fails identically on
# every offer printed one line and then nothing for the rest of the shift,
# because the message never changes — so the evidence that the irreplaceable
# file is not being written scrolls off a headless box's log within minutes of
# the failure starting.
import io as _io                                               # noqa: E402
import contextlib as _ctx                                      # noqa: E402
quiet = JR.Journal(os.path.join(work, 'no', 'such', 'dir.jsonl'))
buf = _io.StringIO()
with _ctx.redirect_stdout(buf):
    for _ in range(50):
        quiet.append({'id': 'x'})
eq('fifty failures in a row are one line, not fifty',
   buf.getvalue().count('could not use the offer journal'), 1)
buf = _io.StringIO()
quiet._said_at = time.monotonic() - JR.Journal.REPEAT_AFTER_S - 1
with _ctx.redirect_stdout(buf):
    quiet.append({'id': 'x'})
eq('...and it is said again once the interval has passed',
   buf.getvalue().count('could not use the offer journal'), 1)


# ...on the monotonic clock: the wall clock stepped back an hour by NTP does
# not silence a journal that goes on failing.
class _Stepped(object):
    def __init__(self):
        self.mono, self.step = 5000.0, 0.0

    def monotonic(self):
        return self.mono

    def time(self):
        return 1_790_000_000.0 + self.mono + self.step

    def __getattr__(self, name):
        return getattr(time, name)


_clk, _was_clock = _Stepped(), JR.time
JR.time = _clk
try:
    stuck = JR.Journal(os.path.join(work, 'no', 'such', 'other.jsonl'))
    buf = _io.StringIO()
    with _ctx.redirect_stdout(buf):
        stuck.append({'id': 'x'})
        _clk.step, _clk.mono = -3600.0, _clk.mono + JR.Journal.REPEAT_AFTER_S + 1
        stuck.append({'id': 'x'})
finally:
    JR.time = _was_clock
eq('...however the wall clock steps: said again after the interval with the clock put '
   'back an hour', buf.getvalue().count('could not use the offer journal'), 2)

# --- annotations from the web side must not be mistaken for offers ----------
# The file is written by two things now: the scanner adds offers, and the web
# side adds notes about them — which were taken, which to hide. A note carries a
# `kind` and an offer never does. Reading one back as an offer would have the
# scanner resume from it after a restart and record the card in front of it a
# second time, which is the one thing resume() exists to prevent.
path = os.path.join(work, 'annotated.jsonl')
if os.path.exists(path):
    os.remove(path)
log = JR.OfferLog(JR.Journal(path))
feed(log, [OFFER] * 2)
log.journal.append({'v': 1, 'kind': 'mark', 'id': 'whatever', 'at': JR.now_ms(),
                    'accepted': True})
log.journal.append({'v': 1, 'kind': 'rule', 'at': JR.now_ms(),
                    'match': {'pay': 7.09, 'minutes': 34, 'miles': 3.6}, 'hidden': True})
eq('every line is still readable', len(log.journal.rows()), 3)
last = log.journal.last() or {}
# `.get`, and `or {}` above. A mutation that makes last() return the annotation
# — or nothing — used to raise KeyError here and take every check below it with
# it, so a broken reader looked like a crashed file rather than a failed claim.
# A mutation that stops the suite is not the same as one the suite catches.
eq('...but the last *offer* is the offer', last.get('pay'), 12.45)
ok_('...not the annotation', not last.get('kind'))

# ...so a restart under the same card still resumes rather than duplicating.
after = JR.OfferLog(JR.Journal(path))
ok_('a restart still resumes past the annotations',
    after.resume(now=1_700_000_006.0) is not None)
feed(after, [OFFER] * 2, start=1_700_000_006.0)
offers = [r for r in after.journal.rows() if not r.get('kind')]
eq('...and does not record the card twice', len(offers), 1)

# ...and the newest annotation, the Trip Planner a ⌖ press read, which
# server.js writes into this same file (recordPlanner) and nothing on this side
# has a use for. Its shape is the server's own, stops and all: if it were taken
# for an offer, the card a restart resumes from would be a list of somebody's
# stops with no payout on it.
after.journal.append({'v': 1, 'kind': 'planner', 'id': 'planner-1700000007000',
                      'seq': 1, 'at': JR.now_ms(), 'asked': True,
                      'stops': [{'kind': 'dropoff', 'orders': 1, 'name': 'Pat Q.',
                                 'expectedBy': 978, 'street': '4821 Kestrel Dr',
                                 'city': 'Harrowen', 'state': 'GA', 'zip': None,
                                 'line': '4821 Kestrel Dr, Harrowen'}]})
eq('a Trip Planner row last in the file is not the last offer',
   (after.journal.last() or {}).get('pay'), 12.45)
# ...and a pickup visit (server.js markVisited), the newest kind of all.
after.journal.append({'v': 1, 'kind': 'visit', 'at': JR.now_ms(),
                      'id': 'o1@1700000000000#0', 'seq': JR.now_ms(),
                      'holdId': 'o1@1700000000000', 'pickup': 0, 'by': 'gps'})
eq('a pickup visit row last in the file is not the last offer',
   (after.journal.last() or {}).get('pay'), 12.45)
# ...and an order's record (server.js orderRow, the owner's 7 Nov "document as
# much as possible about an order"), which carries the card's pay inside it
# and the offer's id beside its own: the newest kind of all, and the one most
# like an offer. Invented, in the writer's shape.
_rec = {'v': 1, 'kind': 'order', 'at': JR.now_ms(), 'seq': JR.now_ms(),
        'id': 'o1@1700000000000', 'offer': 'o1', 'app': 'uber', 'how': 'drop',
        'places': True, 'card': {'pay': 99.0, 'minutes': 30, 'miles': 5.0},
        'times': {'took': 1700000000000, 'ended': 1700001800000},
        'pickups': [{'name': 'Imaginary Bistro', 'visited': True, 'by': 'gps'}],
        'dropoff': {'text': '742 Example Ave, Faketown', 'from': 'card'},
        'money': {'pay': 99.0, 'minutes': 30.0, 'perHour': 198.0, 'delivery': True}}
eq('an order record appends like any row and reads back whole',
   (after.journal.append(_rec), after.journal.rows()[-1]), (True, _rec))
eq('an order record last in the file is not the last offer (its pay is the card\'s, inside it), '
   'so the card a restart resumes from is still the offer',
   (after.journal.last() or {}).get('pay'), 12.45)
eq('...and the offers the file holds are the offers: the record is not one',
   len([r for r in after.journal.rows() if not r.get('kind')]), 1)

# --- "settled" means the reading stopped moving, so it has to be able to -----
# A row is only ever written on the read where the reading *changed*, so at that
# moment "this reading has stopped moving" is false by construction. 208 of 245
# rows in one real journal claimed the reading was still changing — including
# cards read identically four times running — and the offers page printed that
# warning on 85% of everything in it. A flag that fires on nearly every row is
# not a flag, it is a description of the mechanism that wrote it.
log = fresh('settling.jsonl')
acc = OfferAccumulator()
t = 1_700_000_000.0
previous = None
for i in range(6):
    parsed = acc.add(P.parse(OFFER), now=t + i * 0.5)
    sig = (parsed['pay'], parsed['minutes'], parsed['miles'])
    log.consider(parsed, P.rate(parsed, MONEY), now=t + i * 0.5,
                 settled=(sig == previous), whole=True)
    previous = sig
rows = log.journal.rows()
eq('a card that settles is superseded once, not once per look', len(rows), 2)
eq('...under the same id', len({r['id'] for r in rows}), 1)
eq('the first row is honest that it had just changed', rows[0]['settled'], False)
eq('...and the second says it stopped changing', rows[-1]['settled'], True)
eq('...carrying the same reading', rows[-1]['pay'], rows[0]['pay'])
eq('...and the same journey', rows[-1]['minutes'], rows[0]['minutes'])
ok_('...as a later row, so the reader prefers it',
    rows[-1]['seq'] > rows[0]['seq'])

# A reading that never holds still is never upgraded, which is the whole point
# of keeping the flag at all.
log = fresh('never-settles.jsonl')
acc = OfferAccumulator()
for i, pay in enumerate(['$12.45', '$12.45', '$12.45']):
    text = '%s 5 min (1.2 mi) away %d min (8.4 mi) trip' % (pay, 23 + i)
    parsed = acc.add(P.parse(text), now=t + 100 + i * 0.5)
    log.consider(parsed, P.rate(parsed, MONEY), now=t + 100 + i * 0.5,
                 settled=False, whole=True)
ok_('a reading that keeps moving is never marked settled',
    not any(r['settled'] for r in log.journal.rows()))

# --- a torn line survives a power cut ---------------------------------------
path = os.path.join(work, 'torn.jsonl')
with open(path, 'w') as fh:
    fh.write(json.dumps({'v': 1, 'pay': 5.0, 'at': 1}) + '\n')
    fh.write('{"v": 1, "pay": 6.0, "at"')          # cut off mid-write
book = JR.Journal(path)
eq('the readable rows still read', len(book.rows()), 1)
eq('...and the good one is intact', book.rows()[0]['pay'], 5.0)

# ...and the next row written after the power cut is not eaten by the stub.
#
# A torn line has no newline on the end of it, so appending straight onto it
# fuses the two into one unparseable line — and the reader skips unparseable
# lines. One lost row is the price of a power cut and this file is built to pay
# it; two is a missing byte, and the second one is the offer written after the
# car came back, which nothing would ever have said was missing.
eq('the next row after a torn line still lands', book.append(
    {'v': 1, 'pay': 7.0, 'at': 3}), True)
back = JR.Journal(path).rows()
eq('...and reads back', len(back), 2)
eq('...as itself', back[-1]['pay'], 7.0)
eq('...with the row before it still there', back[0]['pay'], 5.0)

# The ordinary case must not grow a blank line per row.
path = os.path.join(work, 'tidy.jsonl')
tidy = JR.Journal(path)
for i in range(3):
    tidy.append({'v': 1, 'at': i, 'pay': 1.0 + i})
eq('an untorn journal gains no blank lines',
   open(path).read().count('\n\n'), 0)
eq('...and reads back whole', len(JR.Journal(path).rows()), 3)

# A journal that does not exist yet is not a torn one.
path = os.path.join(work, 'first.jsonl')
first = JR.Journal(path)
first.append({'v': 1, 'at': 1, 'pay': 2.0})
eq('the very first row needs no newline before it',
   open(path).read().startswith('{'), True)

# --- the cap rolls rather than filling the card -----------------------------
path = os.path.join(work, 'big.jsonl')
book = JR.Journal(path, cap=200)
for i in range(40):
    book.append({'v': 1, 'at': i, 'pay': 5.0 + i})
ok_('the file was rolled', os.path.exists(path + '.1'))
ok_('...and is small again', os.path.getsize(path) <= 200 + 64)
eq('...and every row written is still readable somewhere',
   len(JR.Journal(path).rows()) + len(JR.Journal(path + '.1').rows()) > 0, True)

# --- an address survives every path a row is written by --------------------
#
# The settled upgrade rebuilds the row from the *current* reading, and 93 of one
# real shift's 121 rows go through it. A reading that had lost the map to glare
# therefore superseded a row that had the address with one that did not — and
# the superseding row is the newest, which is the one every reader takes.
WITH = ('UberX $12.45 5 min (1.2 mi) away Morvaine Rd NW, Tellmoor '
        '23 min (8.4 mi) trip Belvan Rd, Harrowen')
WITHOUT = '$12.45 5 min (1.2 mi) away 23 min (8.4 mi) trip'
WHERE = ['Morvaine Rd NW, Tellmoor', 'Belvan Rd, Harrowen']

log = fresh('places.jsonl')
acc = OfferAccumulator()
t = 1_700_000_000.0
for i, text in enumerate([WITH, WITHOUT, WITHOUT, WITHOUT]):
    parsed = acc.add(P.parse(text), now=t + i * 0.5)
    # `settled` from the second look on, as the scan loop reports it once a
    # reading stops moving. That is the path that rebuilds the row.
    log.consider(parsed, P.rate(parsed, MONEY), now=t + i * 0.5, settled=i > 0)
rows = log.journal.rows()
ok_('the card that named two places was recorded', len(rows) >= 1)
eq('the first row has the address', rows[0]['places'], WHERE)
eq('...and so does the last, however it was written',
   rows[-1]['places'], WHERE)
ok_('...including the settled upgrade', any(r.get('settled') for r in rows))

# The other order, and the one the address usually arrives in: the first look
# misses the map and a later one finds it. `content_of` does not look at the
# address, so that read writes no new row at all — the address has to reach the
# row some other way or it never lands.
log = fresh('places-late.jsonl')
acc = OfferAccumulator()
for i, text in enumerate([WITHOUT, WITHOUT, WITH]):
    parsed = acc.add(P.parse(text), now=t + i * 0.5)
    log.consider(parsed, P.rate(parsed, MONEY), now=t + i * 0.5)
eq('an address found on a later look still reaches the journal',
   log.journal.rows()[-1]['places'], WHERE)

# ...and the setting still turns the whole thing off. A remembered list that
# ignored the flag would keep storing addresses after it was switched off,
# which is the one behaviour this feature promised it would not have.
log = JR.OfferLog(JR.Journal(os.path.join(work, 'no-places.jsonl')),
                  keep_places=False)
acc = OfferAccumulator()
for i, text in enumerate([WITH, WITHOUT]):
    parsed = acc.add(P.parse(text), now=t + i * 0.5)
    log.consider(parsed, P.rate(parsed, MONEY), now=t + i * 0.5)
eq('keepPlaces off stores no address at all',
   [r['places'] for r in log.journal.rows()], [[]] * len(log.journal.rows()))

# Which app's card, noted on the row off the reading's own text (card_app),
# through the real accumulator and OfferLog as the rig writes it: an Uber
# card, a DoorDash card, and a lone total both apps print, which is None — the
# read could not tell, and nothing guesses. The key is there on every row, so
# a reader can tell "could not tell" from a row written before it existed.
_app_rows = {}
for _name, _text in (('uber', OFFER),
                     ('doordash', '$7.39 incl. tips\n2 stops (4.3 mi) · 22 min\n'
                                  'Fable Grill\nCustomer dropoff'),
                     ('none', '$7.09 34 min total')):
    _alog = fresh('app-%s.jsonl' % _name)
    feed(_alog, [_text] * 4)
    _app_rows[_name] = [r.get('app', 'missing') for r in _alog.journal.rows()]
eq('an Uber card\'s rows say uber, a DoorDash card\'s doordash, and a total both '
   'apps print says None', _app_rows,
   {'uber': ['uber'], 'doordash': ['doordash'], 'none': [None]})
eq('...the offer line and the row asking one function',
   JR.card_app(P.parse(OFFER)), P.screen_type(P.parse(OFFER)['text'])['app'])

# ...and Uber's ride product (OP.ride_product), through the same accumulator
# and OfferLog: an UberXL card whose later frames lost the top line still
# writes UberXL, and a card that printed none writes None — the key on every
# row, so server.js can tell "not printed" from a row written before it.
_prod_rows = {}
for _name, _texts in (('xl', ['UberXL $21.40 5 min (1.2 mi) away Oak Ln, Harrowen 23 min (8.4 mi) trip']
                       + ['$21.40 5 min (1.2 mi) away Oak Ln, Harrowen 23 min (8.4 mi) trip'] * 3),
                      ('none', [OFFER] * 4)):
    _plog = fresh('product-%s.jsonl' % _name)
    feed(_plog, _texts)
    _prod_rows[_name] = [r.get('product', 'missing') for r in _plog.journal.rows()]
eq('an UberXL card\'s row says UberXL though three frames lost the top line, and '
   'a card that printed none says None', _prod_rows, {'xl': ['UberXL'], 'none': [None]})

shutil.rmtree(work, ignore_errors=True)


# --- an uncertain distance never reaches the offers page dressed as a good one
#
# rate() charges no mileage at all for a distance it does not trust, so such a
# row's $/hr is gross wearing net's clothes. That is fine while something says
# so — and something does, twice over: server.js's bestReading drops a row 100
# points for not being whole and 1000 for being suspect, so an uncertain row can
# never out-vote a clean reading of the same card. But it only works because
# every route to `milesUncertain` also trips one of those two flags, and that is
# true today by an accident of arithmetic rather than by anything written down.
#
# There are exactly two routes. A journey whose legs disagree about having a
# distance is not whole (offer_parser.legs_short_a_distance). A distance that
# implies a speed no card can mean is uncertain past UNREADABLE_MPH — and
# `suspect` is decided by SANE_MPH, which happens to be the same 75.0, reached
# by different reasoning in a different part of the file.
#
# So the second route holds only while UNREADABLE_MPH >= SANE_MPH, and the
# dangerous edit is *lowering* it. Drop it to 60 — which sounds cautious, and
# reads as tightening a guard — and every sum between 60 and 75 mph becomes a
# distance the reading will not be costed on while nothing else marks it. Such a
# row is whole, not suspect, carries no mileage cost at all, and beats the clean
# reading of the same card in bestReading if two frames produced it. Its
# cost-free $/hr then goes into the list and into every median on the page.
#
# So the property is asserted rather than the coincidence: whatever the two
# numbers are, a row that distrusts its own distance must admit it some other
# way as well. The sums below deliberately include several that land just under
# the line, since a case in the middle of the range cannot see this at all.
def a_row(text):
    parsed = P.parse(text)
    rate = P.rate(parsed, MONEY)
    return JR.row_for(parsed, rate, 1_700_000_000_000, offer_id='p', seq=1,
                      ms=1400, locked=True, settled=True,
                      whole=P.is_whole(parsed))


uncertain_rows = 0
for pay in ('$16.05', '$41.11'):
    for first in ('1 min (0.4 mi)', '3 min (1.1 mi)', '25 min (11.q5 mi)',
                  '25 min (1q.5 mi)'):
        for second in ('20 min (7.3 mi)', '20 min (7.3 m1)', '4 min (73.5 mi)',
                       '2 min (88.2 mi)', '40 min (0.2 mi)',
                       # Sums landing just under the line, which is where the
                       # two thresholds would come apart if either moved.
                       '3 min (5.9 mi)', '4 min (6.8 mi)', '5 min (10.4 mi)',
                       # ...and both legs losing their distance, which
                       # leaves no distance at all rather than a short one.
                       '17 min (3.q mi)'):
            row = a_row('%s %s away %s trip' % (pay, first, second))
            if not row['milesUncertain']:
                continue
            uncertain_rows += 1
            ok_('a row that distrusts its distance says so another way too: %s %s'
                % (first, second),
                row['suspect'] or row['whole'] is False)

ok_('...and the sweep actually produced some to check', uncertain_rows >= 6)

# --- and a row the medians will count has a distance to be costed on --------
#
# The sweep above asks whether an uncertain distance owns up to it. This asks
# the question from the other end, and it is the one that catches a distance
# that never appeared at all.
#
# journal.html counts a row into every median on the page when Advice.trustworthy
# accepts it — not hidden, not suspect, `whole` not false — and rate() charges no
# mileage for a distance it does not have. So a two-leg card whose distances BOTH
# failed to read lands as `miles: null`, which is indistinguishable from a card
# that states no distance: nothing marks it, and its gross rate is pooled with
# everyone else's net ones. Measured on
# `$16.05 25 min (11.q5 mi) away 17 min (3.q mi) trip`: $22.93/hr, whole,
# unflagged, counted.
#
# One leg losing its distance used to be caught and both losing it did not,
# which is the wrong way round — the second leaves less evidence, not more.
def trustworthy(row):
    """journal.html's rule for a row worth counting, as advice.js states it."""
    return not row.get('hidden') and not row['suspect'] and row['whole'] is not False


counted_rows = 0
for first, second in (('25 min (11.q5 mi)', '17 min (3.q mi)'),
                      ('25 min (11.q5 mi)', '17 min (3.7 mi)'),
                      ('3 min (1.1 mi)', '20 min (7.3 m1)'),
                      ('3 min (1.1 mi)', '20 min (7.3 mi)')):
    row = a_row('$16.05 %s away %s trip' % (first, second))
    if not trustworthy(row):
        continue
    counted_rows += 1
    ok_('a counted two-leg row has a distance: %s %s' % (first, second),
        row['miles'] is not None)
    ok_('...and was actually costed on it: %s %s' % (first, second),
        (row['cost'] or 0) > 0)

eq('...and exactly one of those four is fit to count', counted_rows, 1)

# The same property from the other side: a row that is neither suspect nor
# short a leg has a distance it is willing to be costed on.
clean = a_row('$16.05 3 min (1.1 mi) away 20 min (7.3 mi) trip')
eq('a clean two-leg reading is costed', clean['milesUncertain'], False)
ok_('...and is whole', clean['whole'])
ok_('...and is not suspect', not clean['suspect'])
ok_('...and its mileage actually came off the top', (clean['cost'] or 0) > 0)

# --- reading the end of the journal without reading all of it ---------------
#
# `last()` reads backwards from the end of the file and `count()` counts lines,
# where both used to build every row into memory first. On a file of 40,000
# rows and 68MB — just past the cap, about twelve weeks at journal.WEEK_BYTES'
# 5.7MB a week — that was 287ms and 68MB of Python objects at every startup, on
# a Pi, to answer "what was the last offer".
#
# The saving comes from byte handling, and byte handling is where this kind of
# rewrite goes wrong: a row that straddles the read block, a file with no
# trailing newline, an annotation at the end that has to be skipped past. Each
# of those is a way to return the wrong row or none at all, and the old
# implementation is the thing to be right against.
def _old_last(j):
    for row in reversed(j.rows()):
        if not row.get('kind'):
            return row
    return None


_endwork = tempfile.mkdtemp()


def _journal_of(name, lines):
    path = os.path.join(_endwork, name)
    with open(path, 'w') as fh:
        fh.write(lines)
    return JR.Journal(path)


_cases = {
    'an empty file': '',
    'a single offer': json.dumps({'at': 1, 'pay': 5}) + '\n',
    # The last LINE is an annotation; the last OFFER is the row before it.
    # Reading backwards has to walk past it rather than stop at it.
    'an annotation written last':
        json.dumps({'at': 1, 'pay': 5}) + '\n' + json.dumps({'at': 2, 'kind': 'mark'}) + '\n',
    'nothing but annotations':
        json.dumps({'at': 1, 'kind': 'mark'}) + '\n' + json.dumps({'at': 2, 'kind': 'mark'}) + '\n',
    'blank lines in the middle':
        json.dumps({'at': 1, 'pay': 5}) + '\n\n\n' + json.dumps({'at': 2, 'pay': 9}) + '\n\n',
    # No trailing newline: the last row is the partial-looking one, and it is
    # a whole row. A reader that discards the fragment loses the offer.
    'no trailing newline':
        json.dumps({'at': 1, 'pay': 5}) + '\n' + json.dumps({'at': 2, 'pay': 9}),
}
# ...and a file big enough that the last offer is not in the final read block,
# with a long tail of annotations after it so the walk has to cross a boundary.
_big = ''.join(json.dumps({'at': i, 'pay': 5.0, 'pad': 'x' * 300}) + '\n'
               for i in range(300))
_big += ''.join(json.dumps({'at': 900 + i, 'kind': 'mark'}) + '\n' for i in range(400))
_cases['the last offer is several blocks back'] = _big

# ...and the case the block reading actually turns on: the last offer's row
# STRADDLES the boundary, so half of it arrives in one read and half in the
# next. Get the joining wrong and the row is either lost — the answer becomes
# an older offer, or none — or its first half is parsed as a row in its own
# right. The count is searched for rather than written down, so this keeps
# meaning what it says if a row's shape changes.
_OFFER = json.dumps({'at': 1, 'pay': 5.0, 'pad': 'x' * 120}) + '\n'
_HEAD = ''.join(json.dumps({'at': 100 + i, 'pay': 1.0, 'pad': 'y' * 200}) + '\n'
                for i in range(20))
_straddle = None
for _n in range(1500, 2600):
    _notes = ''.join(json.dumps({'at': 900 + i, 'kind': 'mark'}) + '\n'
                     for i in range(_n))
    _body = _HEAD + _OFFER + _notes
    _edge = len(_body) - 65536          # the first byte of the final read
    if len(_HEAD) < _edge < len(_HEAD) + len(_OFFER):
        _straddle = _body
        break
ok_('a straddling case could be built', _straddle is not None)
if _straddle:
    _cases['the last offer straddles a block boundary'] = _straddle

for _name, _body in _cases.items():
    _j = _journal_of(_name.replace(' ', '_') + '.jsonl', _body)
    eq('the end of the journal is found with %s' % _name, _j.last(), _old_last(_j))
    eq('...and counted without building it, with %s' % _name,
       _j.count(), len(_j.rows()))
shutil.rmtree(_endwork, ignore_errors=True)

# --- which end is which -----------------------------------------------------
# A row records what the card printed AND which of those is the shop and which
# is somebody's front door, because that is what a second offer gets judged
# against. Derived from the row's own `places` so a trimmed list stays honest.
_ends = JR.row_for(
    P.parse("Exclusive x $11.88 Guaranteed (incl. tip) 35 min (17.9 mi) total "
            "| Mellow Mushroom (Ivyhame) \\ Lakeview Ter & Windmill Dr, Dorvan"),
    {'ready': True, 'state': 'no'}, at=1000)
eq('a row names the shop it starts at', _ends['pickup'], 'Mellow Mushroom (Ivyhame)')
eq('...and the door it ends at', _ends['dropoff'], 'Lakeview Ter & Windmill Dr, Dorvan')

_shoponly = JR.row_for(
    P.parse("$15.60 Guaranteed (incl. tips) 7.9 mi + 37 min @ Retail pickup GoPuff (Drive)"),
    {'ready': True, 'state': 'no'}, at=1000)
eq('a card that named only the shop records no dropoff', _shoponly['dropoff'], None)

# An Uber add-on says so on its row (OP.is_addon), and any other card says
# nothing: on 16 Oct no row could tell the two ticked add-ons from any card.
eq('an add-on\'s row says it is one, and an ordinary card\'s row is silent',
   (JR.row_for(P.parse('+ $9.50 Guaranteed (incl. tip) +8 min (+1.3 mi) total Fable Grill'),
               {'ready': True, 'state': 'no'}, at=1000)['addon'], _ends['addon']),
   (True, None))

_trimmed = JR.row_for(
    P.parse("Exclusive x $11.88 Guaranteed (incl. tip) 35 min (17.9 mi) total "
            "| Mellow Mushroom (Ivyhame) \\ Lakeview Ter & Windmill Dr, Dorvan"),
    {'ready': True, 'state': 'no'}, at=1000, places=[])
eq('...and a row whose places were trimmed away records neither',
   (_trimmed['pickup'], _trimmed['dropoff']), (None, None))

# ...and the card's own LAYOUT decides the two ends when it stated one, which
# is the fix for a list that is in the order the FRAMES arrived rather than the
# order of the journey. See OP.place_ends.
_LAID_OUT = ("$14.03\n9 min (3.4 mi)\nVosk Pkwy NW, Ivyhame\n"
             "21 mins (9.2 mi)\nBelvan Rd, Harrowen\n")
_laid = P.parse(_LAID_OUT)
_laid['places'] = ['Belvan Rd, Harrowen', 'Vosk Pkwy NW, Ivyhame']
_laid['placeEnds'] = [1, 0]
_row_laid = JR.row_for(_laid, {'ready': True, 'state': 'no'}, at=1000,
                       places=['Belvan Rd, Harrowen', 'Vosk Pkwy NW, Ivyhame'])
eq('the stored row does not take the first entry for the pickup',
   _row_laid['pickup'], 'Vosk Pkwy NW, Ivyhame')
eq('...nor the last for the destination',
   _row_laid['dropoff'], 'Belvan Rd, Harrowen')

# The guard on that, which is the one clause here a real shift can reach and a
# corpus cannot. `places` is allowed to be the CALLER'S list rather than the
# reading's - OfferLog watches a card across readings, and after a restart it
# restores names out of `content` while the reading begins again from none. An
# ends list read against the wrong entries would put the layout's answer on
# somebody else's name, so it is used only when the two lists are the same list.
_row_stale = JR.row_for(
    _laid, {'ready': True, 'state': 'no'}, at=1000,
    places=['Someone Elses St, Ivyhame', 'Belvan Rd, Harrowen',
            'Vosk Pkwy NW, Ivyhame'])
eq('a longer list than the reading describes does not borrow its ends',
   _row_stale['pickup'], 'Someone Elses St, Ivyhame')
eq('...and the older rules choose the destination for it too',
   _row_stale['dropoff'], 'Vosk Pkwy NW, Ivyhame')

# --- how much of the journey was getting to the work ------------------------
#
# The row has always held the card's TOTAL time and distance, which is the right
# figure to judge an offer on: the driver spends the approach either way. It is
# the wrong figure for any question about where the WORK is, because it moves
# with wherever the car happened to be when the card arrived — the same two
# places produce a different total every time.
#
# Nothing can put this back for a row already written, which is why it is
# checked at the row rather than only at the parser: the parser reading it and
# the journal dropping it is exactly the state this was in.
_split = a_row('UberX $12.45 5 min (1.2 mi) away Old 88 Hwy NW, Tellmoor '
               '23 min (8.4 mi) trip Jamboreeton Blvd, Ivyhame')
eq('the row keeps the whole journey the card stated',
   (_split['minutes'], _split['miles']), (28.0, 9.6))
eq('...and how much of it was the drive to the pickup',
   (_split['toPickupMinutes'], _split['toPickupMiles']), (5.0, 1.2))
# The subtraction the whole field exists to make possible.
eq('...so what is left is the job itself',
   (round(_split['minutes'] - _split['toPickupMinutes'], 1),
    round(_split['miles'] - _split['toPickupMiles'], 1)), (23.0, 8.4))

# A delivery card states one total and never says how much of it is the drive
# to the restaurant. Null, not zero: a zero would be subtracted and would make
# the approach vanish into the job, which is a confident wrong distance between
# two places rather than an absent one.
_whole_total = a_row('Shop & Deliver $7.09 6 items 34 min (3.6 mi) total '
                     'Five Guys (3450 Vosk Pkwy. NW)')
eq('a card that never split its journey records no split',
   (_whole_total['toPickupMinutes'], _whole_total['toPickupMiles']), (None, None))
ok_('...while still recording the journey itself',
    _whole_total['minutes'] == 34.0 and _whole_total['miles'] == 3.6)

# The field has to be on every row, present or absent, or a reader cannot tell
# "this card did not say" from "this rig was too old to record it".
for _name, _row in (('a split card', _split), ('an unsplit one', _whole_total)):
    ok_('%s carries both halves of the field' % _name,
        'toPickupMinutes' in _row and 'toPickupMiles' in _row)

# --- the row and the screen have to say the same thing -----------------------
#
# The row was working the verdict out a second time. OP.doubt() takes three
# numbers and can only ask whether those three can be true; rate() also weighs
# the SHAPE of the reading and refuses a rate worked out over one leg of a
# journey the card printed two of. So a card the panel refused at $220.80/hr
# was written down as `state: 'doubt'` with `doubt: None` — a row saying it was
# not judged and declining to say why, which is the one thing a record of a
# refusal is for. The offers page then explained it as a crop that clipped the
# card: a specific claim, and a false one.
_leg = a_row('UberX $18.40 5 min (2.1 mi) away l hr 24 min (7.8 mi) trip')
_leg_rate = P.rate(P.parse('UberX $18.40 5 min (2.1 mi) away l hr 24 min (7.8 mi) trip'),
                   MONEY)
eq('a row refused for a leg records that it was refused',
   _leg['state'], 'doubt')
eq('...and says which refusal it was, as the screen did',
   (_leg['doubt'], _leg_rate['doubt']), ('leg', 'leg'))
eq('...with how much of the journey never got timed',
   _leg['untimedMiles'], 7.8)
# Belt and braces, and the braces matter: `whole` is an ARGUMENT to row_for, so
# a caller that got it wrong would put a $213/hr reading into the medians. The
# row marks itself not-to-be-trusted on its own account as well.
ok_('...and is kept out of the figures without relying on its caller',
    _leg['suspect'] is True)
ok_('...while still carrying every figure it read, for the record',
    _leg['pay'] == 18.4 and _leg['minutes'] == 5.0 and _leg['miles'] == 2.1)

# ...and the field is on every row, present or absent, for the same reason
# toPickup* is: a reader cannot otherwise tell "nothing was missing" from "this
# rig was too old to say".
for _name, _row in (('a refused row', _leg), ('an ordinary one', _whole_total)):
    ok_('%s carries the untimed distance' % _name, 'untimedMiles' in _row)
eq('an ordinary row has none', _whole_total['untimedMiles'], None)

# The fallback, for a rate dict built by hand — the keypad, a test, an older row
# being re-rated — which has no verdict in it to take.
#
# The figures here are deliberately impossible: $1030 over ten minutes is the
# lost decimal point this project has on record, and $1030 is past SANE_PAY on
# its own. A row built from a dict with no verdict in it must still get one, or
# dropping the fallback would look like a working change — both paths answer
# None on a card where nothing is wrong.
_HAND_BUILT = {'ready': True, 'state': 'go', 'perHour': 6180.0,
               'grossPerHour': 6180.0, 'minutes': 10.0, 'miles': 3.0,
               'cardMinutes': 10.0, 'net': 1030.0, 'cost': 0.0,
               'perMin': 103.0, 'perMile': 343.3, 'target': 25, 'band': 15,
               'costPerMile': 0.0, 'billedMinutes': 10.0}
_typed = JR.row_for(P.parse('$1030.00 10 min (3.0 mi) total'), _HAND_BUILT,
                    1_700_000_000_000, offer_id='t', seq=1)
eq('a rate with no verdict in it still gets one worked out', _typed['doubt'], 'pay')
ok_('...and the row is written rather than refused', _typed['pay'] == 1030.0)
ok_('...and marked not to be trusted, as it would have been either way',
    _typed['suspect'] is True)

# --- the cap is a backstop, and it was destroying what it moved aside --------
#
# `_roll_if_huge` moved the live file onto `<journal>.1` with os.replace, which
# overwrites — so the SECOND roll deleted the first archive, with no exception,
# no complaint, and nothing left on disk to say it had happened. Measured on the
# same mechanism at a small cap: 39 rows written, 9 still findable afterwards.
#
# That is the file this module's docstring calls append-only and irreplaceable,
# and it is the failure mode of the very thing the cap is for: MAX_BYTES says
# it exists so a bug writing on every frame instead of every offer cannot
# quietly fill the card, and in exactly that case this rolled again and again
# and shredded everything behind it.
_roll_dir = tempfile.mkdtemp()
_roll_path = os.path.join(_roll_dir, 'offers.jsonl')
_book = JR.Journal(_roll_path, cap=300)
for _i in range(1, 40):
    _book.append({'v': 3, 'id': 'roll%d' % _i, 'seq': 1,
                  'at': 1_789_000_000_000 + _i, 'pay': 10.0})
_files = sorted(f for f in os.listdir(_roll_dir) if f.startswith('offers.jsonl'))
_on_disk = 0
for _f in _files:
    _on_disk += sum(1 for _l in open(os.path.join(_roll_dir, _f)) if _l.strip())
eq('every row written is still on the card after several rolls (%d files)'
   % len(_files), _on_disk, 39)
ok_('...with more than one roll behind it, or the check above is trivial',
    len(_files) >= 3)
# `.1` stays the NEWEST archive, because that is the one server.js stats to
# notice a roll at all.
_newest = os.path.join(_roll_dir, 'offers.jsonl.1')
ok_('...and .1 is still the most recent one moved aside', os.path.exists(_newest))
_ids = [json.loads(_l)['id'] for _l in open(_newest) if _l.strip()]
_live = [json.loads(_l)['id'] for _l in open(_roll_path) if _l.strip()]
ok_('...holding the rows just before the live file, not the oldest ones (%r)'
    % (_ids[:2],),
    _ids and _live and int(_ids[-1][4:]) == int(_live[0][4:]) - 1)
shutil.rmtree(_roll_dir, ignore_errors=True)

# ...and a second roll is not called a bug. At WEEK_BYTES' measured 5.7MB a
# week the 64MB cap is at most about twelve weeks of driving, so a rig on the
# road all year rolls at least four times — and the line printed on every roll
# after the
# first called that "worth looking at", against a yearly figure nobody had
# measured: a false alarm three or four times a year on ordinary driving. It says
# what the rolls add up to instead. The cap here is one measured week, so each
# roll must come out as one week of driving: that is the figure being used,
# not merely printed.
import contextlib as _ctx
import io as _io

_season_dir = tempfile.mkdtemp()
_season = JR.Journal(os.path.join(_season_dir, 'offers.jsonl'), cap=JR.WEEK_BYTES)
_said = _io.StringIO()
with _ctx.redirect_stdout(_said):
    for _i in range(4):
        _season.append({'v': 3, 'id': 's%d' % _i, 'seq': 1,
                        'at': 1_789_000_000_000 + _i,
                        'text': 'x' * (JR.WEEK_BYTES + 1)})
_said = _said.getvalue()
ok_('a second roll is reported (%r)' % _said[:60], 'rolled 2 times' in _said)
ok_('...without calling a season of driving a bug', 'worth looking at' not in _said)
ok_('...saying each roll is a week of driving when the cap is a week',
    'each roll is at most about 1.0 weeks' in _said)
ok_('...and what the rolls add up to', 'this is at most about 2 weeks' in _said)
# ...as a ceiling, and without calling fewer weeks a fault. WEEK_BYTES is a
# floor on the rate: a real rig writes seen, screen, pair and mark rows the
# replay did not, so it ALWAYS rolls sooner than the figure. The first version
# of this line said "far fewer weeks than that on this card means something is
# writing more than offers" — the season-as-a-bug alarm again, one step removed.
ok_('...without reading fewer weeks than the floor as a fault',
    'fewer weeks than that' not in _said and 'rolls sooner' in _said)
shutil.rmtree(_season_dir, ignore_errors=True)

# --- a line that will not read is an offer that is gone ----------------------
#
# Skipping it is right: the file is append-only, it cannot be repaired, and one
# bad line must not cost the other fifty thousand. Saying nothing about it was
# not. This is the one artefact the rig produces that cannot be regenerated,
# and a row disappearing out of every figure with nothing anywhere saying so is
# the failure this project keeps writing sections about.
import tempfile as _tf

_torn_dir = _tf.mkdtemp()
_torn_path = os.path.join(_torn_dir, 'offers.jsonl')
_GOOD = {'v': 3, 'id': 'g1', 'seq': 1, 'at': 1_789_000_000_000, 'pay': 10.0}
_NEXT = {'v': 3, 'id': 'g2', 'seq': 1, 'at': 1_789_000_060_000, 'pay': 11.0}
with open(_torn_path, 'w') as _fh:
    _fh.write(json.dumps(_GOOD) + '\n')
    # A row the engine interrupted, and then terminated by the next append.
    _fh.write(json.dumps(_NEXT)[:30] + '\n')
    # ...and the row being written right now, which is not a casualty.
    _fh.write(json.dumps(_NEXT)[:30])

_torn_log = JR.Journal(_torn_path)
_kept = _torn_log.rows()
eq('a torn line costs its own row and no other', len(_kept), 1)
eq('...and is counted rather than passed over in silence', _torn_log.torn, 1)
# The distinction that stops this reporting a fault on every busy shift: the
# scanner appends while everything else reads, so the last line of a live
# journal routinely has no newline on it yet. It is not torn, it is not
# finished — and append() terminates it before writing the next row, so a real
# casualty is counted the moment the car comes back.
ok_('...counting the row being written now as neither read nor lost',
    _torn_log.torn == 1 and len(_kept) == 1)

# --- one bad byte costs one line, not the file -------------------------------
#
# Opened as text, the decode happens for the whole file at once: a single
# corrupt byte raises UnicodeDecodeError out of the iteration, the handler at
# the bottom throws away every row already parsed, and rows() hands back an
# empty list with `torn` reporting the file as whole. Measured before the fix
# on exactly this fixture: four of the five lines still perfect JSON, and NONE
# of them returned.
#
# server.js reads the same file the other way — buffers split on the newline
# byte, each piece decoded on its own — and kept the four. Two readers of one
# file disagreeing about what is in it is the fault this project keeps finding.
_bad_path = os.path.join(_torn_dir, 'badbyte.jsonl')
_raw = bytearray()
for _i in range(5):
    _raw += (json.dumps({'v': 3, 'id': 'b%d' % _i, 'seq': 1,
                         'at': 1_789_000_000_000 + _i, 'pay': 10.0}) + '\n').encode()
_still_good = sum(1 for _l in bytes(_raw).split(b'\n') if _l.strip())
_raw[200] = 0xff
open(_bad_path, 'wb').write(bytes(_raw))
_bad_log = JR.Journal(_bad_path)
_bad_rows = _bad_log.rows()
eq('a corrupt byte costs its own line and no other', len(_bad_rows), _still_good - 1)
eq('...and that line is counted, not passed over', _bad_log.torn, 1)
eq('...and the read is not reported as having failed', _bad_log.unreadable, None)
# The rows that survived have to be usable, not just counted: this is the file
# a backup is about to copy.
ok_('...with the surviving rows intact',
    all(isinstance(r, dict) and r.get('pay') == 10.0 for r in _bad_rows))

# ...and count() has to read it the same way, which it did not. rows() opens
# 'rb' and decodes one line at a time with `replace`, for the reason argued
# above. count() opened the same file with a bare open(), so the decode
# happened strictly inside its loop, the same byte raised out of it, the
# blanket except called _complain and it answered 0 — for a file holding a
# year of work. Two readings of "how many rows are in this file", in one
# class, drifting by the whole file.
eq('...and counting the lines is not defeated by it', _bad_log.count(),
   _still_good)

# The half of it that reached the driver. _complain sets the error failing()
# reports, which the panel prints as "Offers are NOT being saved" — the one
# notice this project added so a driver would know the irreplaceable file had
# died. Over one corrupt byte it fired while every write was succeeding, and
# a later append did not clear it: the next count() raised again and set it
# straight back, so it stood for the rest of the shift and came back on every
# watchdog restart.
eq('...and the panel is not told the journal has died', _bad_log.failing(),
   None)
_bad_log.append({'v': 3, 'id': 'b9', 'seq': 1,
                 'at': 1_789_000_009_000, 'pay': 10.0})
eq('...still not, once a row has been written on top of it',
   _bad_log.failing(), None)
eq('...and the row that was written is counted', _bad_log.count(),
   _still_good + 1)

# --- a file that cannot be read is not a file with nothing in it -------------
#
# The distinction the callers could not make. sync.py read an empty list as
# "nothing new", exited 0 and stamped the copy fresh, which doctor.py then
# reported as a healthy backup made minutes ago — a rig saying everything is
# fine while nothing at all is being copied off it.
_gone = os.path.join(_torn_dir, 'nodir', 'offers.jsonl')
_unreadable = JR.Journal(_gone)
eq('a journal that is simply absent reads as empty', _unreadable.rows(), [])
eq('...and says nothing failed, because nothing did', _unreadable.unreadable, None)

# Staged as a DIRECTORY where the journal should be, rather than by taking the
# read permission away: the rig's own suites are run as root often enough that
# a chmod-based fixture would quietly stop testing anything, and a check that
# cannot fail is worse than no check. A directory refuses everybody.
_locked = os.path.join(_torn_dir, 'notafile.jsonl')
os.mkdir(_locked)
_locked_log = JR.Journal(_locked)
eq('a journal that cannot be opened reads as empty too', _locked_log.rows(), [])
ok_('...but says so, so nobody reads the emptiness as a quiet week',
    bool(_locked_log.unreadable))
ok_('...naming what stopped it (%r)' % (_locked_log.unreadable or '')[:48],
    'directory' in (_locked_log.unreadable or '').lower())

# A whole file reports none, or the count above means nothing.
_whole_path = os.path.join(_torn_dir, 'whole.jsonl')
with open(_whole_path, 'w') as _fh:
    _fh.write(json.dumps(_GOOD) + '\n')
    _fh.write(json.dumps(_NEXT) + '\n')
_whole_log = JR.Journal(_whole_path)
eq('an intact journal reads every row', len(_whole_log.rows()), 2)
eq('...and reports nothing torn', _whole_log.torn, 0)

# The count belongs to the last read, not to the life of the object: a journal
# re-read after the card was replaced must not still be reporting the old hole.
_torn_log.rows()
eq('a second read does not add the same casualty twice', _torn_log.torn, 1)

# ...and the write side's own guarantee, which is what keeps ONE torn line from
# becoming two: a stub is terminated before the next row goes on, so the offer
# written after the car came back is not fused to the one that was lost.
_after = JR.Journal(_torn_path)
ok_('an append after a torn line lands on its own line',
    _after.append({'v': 3, 'id': 'g3', 'seq': 1, 'at': 1_789_000_120_000,
                   'pay': 12.0}))
_after_rows = _after.rows()
eq('...so the offer after the power cut survives', len(_after_rows), 2)
# Two now, and that is the rule working rather than failing. The stub this
# fixture left open was a casualty all along — it was simply not finished, so
# nothing could say yet — and terminating it is what turns "cannot tell" into
# a count. The offer written after it is whole, which is the property that
# matters: one power cut costs one row, not two.
eq('...and the stub it was fused against is now counted too', _after.torn, 2)
shutil.rmtree(_torn_dir, ignore_errors=True)

# --- where the car was when the card came up --------------------------------
#
# The position is the thing that turns the map from a guess into a lookup: a
# geocoder handed "Chipotle" answers with a Chipotle, and only a coordinate
# taken at the moment says WHICH. So it has to reach the row, and — much more
# important — it has to be absent whenever it is not known, because a row at the
# wrong place is worse than a row that admits it does not know.

_CARD = ('Delivery\n$8.83\n23 min (4.6 mi) total\nPickup\n'
         'McDonalds\nCustomer dropoff')
_parsed = P.parse(_CARD)
_rate = P.rate(_parsed, MONEY)

_fix = {'lat': 34.011700123, 'lon': -44.610499876, 'ageSeconds': 1.24,
        'source': 'gpsd'}
_row = JR.row_for(_parsed, _rate, at=1_700_000_000_000, offer_id='g1', seq=1,
                  where=_fix)
eq('a fix reaches the row', (_row['lat'], _row['lon']), (34.0117, -44.6105))
eq('...rounded to about a metre, not stored to fourteen places',
   _row['lat'], round(34.011700123, 5))
eq('...and how old the fix was is kept with it', _row['gpsAge'], 1.2)

# The half that matters. Every one of these means "nobody told me", and the row
# has to say so rather than claim a place.
for _name, _absent in (('no GPS configured at all', None),
                       ('a phone that answered nothing', {}),
                       ('a fix with no latitude', {'lon': -44.6}),
                       # Half a coordinate is not half a position. A `lat` on
                       # its own is the shape a reader tests for before drawing
                       # a pin, so it has to be absent rather than lonely.
                       ('a fix with no longitude', {'lat': 34.0}),
                       # isinstance(True, int) is True in Python, so a boolean
                       # would otherwise round to 1.0 and land off West Africa.
                       ('a fix whose latitude is a boolean',
                        {'lat': True, 'lon': True}),
                       ('a fix whose latitude is a string',
                        {'lat': '34.0', 'lon': '-44.6'}),
                       # An age with no position to attach it to. The age is
                       # only meaningful as "how old is THIS pin"; on its own it
                       # is a number in a column that reads as a GPS having
                       # worked.
                       ('an age with no coordinate under it',
                        {'ageSeconds': 1.5}),
                       ('...and an age beside a refused coordinate',
                        {'lat': True, 'lon': True, 'ageSeconds': 1.5})):
    _r = JR.row_for(_parsed, _rate, at=1_700_000_000_000, offer_id='g2', seq=1,
                    where=_absent)
    eq('%s leaves the row without a latitude' % _name, _r['lat'], None)
    eq('...and without a longitude', _r['lon'], None)
    eq('...and without an age', _r['gpsAge'], None)
    eq('...and without any of the fix\'s other fields',
       [_r[k] for k in JR.FIX_FIELDS], [None] * len(JR.FIX_FIELDS))

# What the fix says about itself, and the gate's answer, beside it. Harrowen
# Square: a public place. 27.8 m is the owner's receiver indoors; 129.2 m is a
# four-satellite mode-3 fix real gpsd produced.
_good = {'lat': 33.9526, 'lon': -44.5499, 'ageSeconds': 1.24, 'mode': 3,
         'err': 27.8, 'ok': True, 'why': None, 'source': 'gpsd'}
_r = JR.row_for(_parsed, _rate, at=1_700_000_000_000, offer_id='g4', seq=1,
                where=_good)
eq('a fix\'s error and mode reach the row beside it',
   (_r['gpsErr'], _r['gpsMode']), (27.8, 3))
eq('...and the gate\'s answer, copied', (_r['gpsOk'], _r['gpsWhy']), (True, None))
_rough = dict(_good, err=129.2, ok=False, why='rough')
_r = JR.row_for(_parsed, _rate, at=1_700_000_000_000, offer_id='g5', seq=1,
                where=_rough)
eq('a refused fix is still written, with why it was refused',
   (_r['lat'], _r['gpsErr'], _r['gpsOk'], _r['gpsWhy']),
   (33.9526, 129.2, False, 'rough'))
# The gate is gps.usable() and nothing here repeats it: a dict that never went
# through gps.Phone carries no answer, and nobody may draw or compare from it.
_r = JR.row_for(_parsed, _rate, at=1_700_000_000_000, offer_id='g6', seq=1,
                where={'lat': 33.9526, 'lon': -44.5499, 'mode': 3, 'err': 5.0,
                       'ageSeconds': 1.0})
eq('a fix nobody judged is written as not usable, not judged here',
   (_r['gpsOk'], _r['gpsWhy']), (False, None))

# keepPlaces off is a choice not to keep where the driver was. It dropped the
# addresses and went on writing the coordinate, which is the record the header
# said it turned off.
_kp_dir = tempfile.mkdtemp()
_kp_log = JR.OfferLog(JR.Journal(os.path.join(_kp_dir, 'kp.jsonl')),
                      keep_places=False)
_kp_acc = OfferAccumulator()
_kp = _kp_acc.add(P.parse(_CARD), now=1_700_000_000.0)
_kp_row = _kp_log.consider(_kp, P.rate(_kp, MONEY), now=1_700_000_000.0,
                           locked=True, where=_good)
ok_('keepPlaces:false still writes the offer', _kp_row is not None)
eq('keepPlaces:false writes no position',
   [(_kp_row or {}).get(k, 'absent') for k in JR.FIX_FIELDS],
   [None] * len(JR.FIX_FIELDS))
shutil.rmtree(_kp_dir, ignore_errors=True)

# A row written before any of this existed reads back the same way, which is
# what stops the map inventing a pin for a year of history.
_old = JR.row_for(_parsed, _rate, at=1_700_000_000_000, offer_id='g3', seq=1)
eq('a row written with no `where` at all has no position', _old['lat'], None)
eq('...and no age either', _old['gpsAge'], None)

# Through the real OfferLog and the real accumulator, which is how the loop
# reaches it.
# A directory of its own, deliberately: `work` is torn down further up, and a
# log pointing into a deleted directory writes nothing and says nothing —
# journal.py never raises into the scan loop, by design. The first version of
# this section used `fresh()` and every check in it passed for that reason.
_gps_dir = tempfile.mkdtemp()
_gps_log = JR.OfferLog(JR.Journal(os.path.join(_gps_dir, 'gps.jsonl')))
_gps_acc = OfferAccumulator()
_p1 = _gps_acc.add(P.parse(_CARD), now=1_700_000_000.0)
_landed = _gps_log.consider(_p1, P.rate(_p1, MONEY), now=1_700_000_000.0,
                            locked=True, where=_fix)
ok_('the log writes a row with the fix on it', _landed is not None)
if _landed:
    eq('...carrying the position', (_landed['lat'], _landed['lon']),
       (34.0117, -44.6105))

# ...and the same log, a later card, with the phone gone quiet. The position
# must not persist: OfferLog holds an identity across readings of one card, and
# a place that stuck would put this card where the last one was — which is the
# worst kind of wrong, because it is plausible.
_gone_acc = OfferAccumulator()
_p2 = _gone_acc.add(
    P.parse('Delivery\n$12.40\n31 min (7.2 mi) total\nPickup\nWendys'),
    now=1_700_000_600.0)
_gone = _gps_log.consider(_p2, P.rate(_p2, MONEY), now=1_700_000_600.0,
                          locked=True, where=None)
ok_('a later card with no fix is still written', _gone is not None)
if _gone:
    eq('...and does not inherit the last card\'s position', _gone['lat'], None)
    eq('...nor its age', _gone['gpsAge'], None)

# The settled upgrade carries it too. A row is written the moment a reading
# CHANGES, so `settled` is false by construction at that moment; the same
# reading coming back once more supersedes it with the flag it has earned. That
# second row is a separate call to row_for, and it is the one a reader keeps —
# anything reading this file takes the last row of each id — so a position that
# reached only the first row would be a position the map never sees.
_up_dir = tempfile.mkdtemp()
_up_log = JR.OfferLog(JR.Journal(os.path.join(_up_dir, 'up.jsonl')))
_up_acc = OfferAccumulator()
_u1 = _up_acc.add(P.parse(_CARD), now=1_700_001_000.0)
_up_log.consider(_u1, P.rate(_u1, MONEY), now=1_700_001_000.0, locked=True,
                 settled=False, where=_fix)
_u2 = _up_acc.add(P.parse(_CARD), now=1_700_001_000.5)
_settled_row = _up_log.consider(_u2, P.rate(_u2, MONEY), now=1_700_001_000.5,
                                locked=True, settled=True, where=_fix)
ok_('the same reading again is superseded by a settled row',
    _settled_row is not None and _settled_row.get('settled') is True)
if _settled_row:
    eq('...and that row carries the position as well',
       (_settled_row['lat'], _settled_row['lon']), (34.0117, -44.6105))
_up_rows = _up_log.journal.rows()
eq('...as the last row of the id, which is the one a reader keeps',
   (_up_rows[-1]['lat'], _up_rows[-1]['lon']), (34.0117, -44.6105))
shutil.rmtree(_up_dir, ignore_errors=True)

shutil.rmtree(_gps_dir, ignore_errors=True)

# --- what the phone showed after a card landed ------------------------------
#
# The one thing the rig cannot see is the Accept press, and the evidence is on
# the screen the phone goes to afterwards. These rows are the corpus for that
# and nothing else: they are collected, they sync, and nothing reads them.
#
# Every check below is about a row NOT being written, because that is where the
# whole risk is. A screen filed against a card it did not follow is a pairing
# nothing later could tell from a real one, in a file that is only appended to.

_sc_dir = tempfile.mkdtemp()
_sc_log = JR.OfferLog(JR.Journal(os.path.join(_sc_dir, 'screens.jsonl')))

eq('a screen before any card has landed is not recorded',
   _sc_log.note_screen('Deliver to Daria I.', now=1_700_000_000.0), None)

_sc_acc = OfferAccumulator()
_sc_p = _sc_acc.add(P.parse(_CARD), now=1_700_000_000.0)
_sc_landed = _sc_log.consider(_sc_p, P.rate(_sc_p, MONEY), now=1_700_000_000.0,
                              locked=True, settled=False)
ok_('a card lands first', _sc_landed is not None)

for _why, _blank in (('empty', ''), ('whitespace', '  \n\t '),
                     ('not a string at all', None),
                     # Not None, which `or ''` would also have handled. A
                     # caller handing over something that is neither a string
                     # nor falsy has to come back None rather than raising
                     # inside a journal write on the scan loop's own thread.
                     ('a number', 1234), ('a list of lines', ['Deliver to X'])):
    eq('a screen that read as %s is not recorded' % _why,
       _sc_log.note_screen(_blank, now=1_700_000_005.0), None)

_nav = ('3.2 mi\nI-98 S toward 14th St\n65 LIMIT\n'
        '8 min 4.8 mi\nDeliver to Daria I.')
_sc_row = _sc_log.note_screen(_nav, now=1_700_000_008.0)
ok_('the screen after it is recorded', _sc_row is not None)
if _sc_row:
    eq('...under a kind of its own', _sc_row.get('kind'), 'screen')
    eq('...naming the card it followed', _sc_row.get('after'), _sc_landed['id'])
    eq('...and how long after, in ms', _sc_row.get('afterMs'), 8000)
    # The line breaks are the grammar on these screens: "Deliver to Daria I."
    # is a LINE, and the same words scattered through a flattened blob are not
    # evidence of anything. This is the same reason row_for keeps `rawText`.
    ok_('...keeping the reading as it was read, line breaks and all',
        '\n' in (_sc_row.get('text') or '') and _sc_row.get('text') == _nav)
    # An id and a seq, because syncKey needs the pair for a kind it has never
    # heard of — without them every screen row would collapse onto one key at
    # the far end and all but the first would be dropped as duplicates.
    ok_('...with an id', isinstance(_sc_row.get('id'), str) and _sc_row.get('id'))
    eq('...and a seq, which is what carries it over the sync',
       _sc_row.get('seq'), 1)
    # A frame that named nothing says so by absence, which is a different
    # answer from a build that did not record it.
    eq('...and no places, because this frame named none',
       _sc_row.get('places'), None)
    eq('...and no card behind it at the previous read',
       _sc_row.get('cardWasUp'), False)
    eq('...as the first row against that card', _sc_row.get('seq'), 1)

# ONCE per card, not once per look. A navigation screen sits in front of this
# camera for a whole delivery and is read every time anything else moves.
eq('a second screen against the same card is not recorded',
   _sc_log.note_screen('still navigating, quite differently', now=1_700_000_060.0),
   None)
eq('...and the file holds one screen row, not two',
   len([r for r in _sc_log.journal.rows() if r.get('kind') == 'screen']), 1)

# A NEW card opens the question again.
_sc_p2 = _sc_acc.add(P.parse('Delivery\n$19.40\n31 min (9.2 mi) total\n'
                             'Pickup\nZaxbys\nCustomer dropoff'),
                     now=1_700_000_400.0)
_sc_landed2 = _sc_log.consider(_sc_p2, P.rate(_sc_p2, MONEY),
                               now=1_700_000_400.0, locked=True, settled=False)
ok_('a different card lands', _sc_landed2 is not None
    and _sc_landed2['id'] != _sc_landed['id'])
_sc_row2 = _sc_log.note_screen('Deliver to Bob R.', now=1_700_000_409.0)
ok_('...and the screen after THAT one is recorded too', _sc_row2 is not None)
if _sc_row2:
    eq('...against the new card', _sc_row2.get('after'), _sc_landed2['id'])

# The window, both ends of it.
#
# Past it, a screen is not evidence about the card: the case is a driver who
# stopped scanning and came back to a phone showing something, and filing that
# against a card from an hour ago is the pairing this collection exists to
# avoid inventing.
_sc_p3 = _sc_acc.add(P.parse('Delivery\n$7.25\n14 min (3.1 mi) total\n'
                             'Pickup\nWendys\nCustomer dropoff'),
                     now=1_700_001_000.0)
_sc_landed3 = _sc_log.consider(_sc_p3, P.rate(_sc_p3, MONEY),
                               now=1_700_001_000.0, locked=True, settled=False)
ok_('a third card lands', _sc_landed3 is not None)
eq('a screen a second past the window is not recorded',
   _sc_log.note_screen('Deliver to someone',
                       now=1_700_001_000.0 + (JR.SCREEN_WINDOW_MS / 1000.0) + 1),
   None)
# ...against a real number of seconds and not against the constant, which every
# other check here is written in terms of. Widening the window moves all of
# those with it and none of them notices; this is the one that pins how far a
# screen may be from a card before the pairing stops being evidence about it.
# Ten minutes is inside a delivery and nowhere near an accept, which happens
# inside the card's own countdown.
eq('...and neither is one ten minutes later',
   _sc_log.note_screen('Deliver to someone', now=1_700_001_000.0 + 600), None)
eq('the window is three minutes', JR.SCREEN_WINDOW_MS, 180 * 1000)
# ...and the other end, which is not symmetry for its own sake. The Pi boots in
# 1970 and jumps when the network arrives, so a screen read seconds after a card
# can arrive stamped decades before it. A negative age is a clock that moved,
# and the honest answer is to say nothing.
eq('...nor is one stamped before the card it would follow',
   _sc_log.note_screen('Deliver to someone', now=1_700_000_999.0), None)
eq('...and neither refusal left a row behind',
   len([r for r in _sc_log.journal.rows() if r.get('kind') == 'screen']), 2)
# The window is open at its far edge, so the boundary is a boundary and not a
# hole: exactly at it is still a screen that followed the card.
ok_('a screen exactly at the far edge of the window is recorded',
    _sc_log.note_screen('Deliver to someone',
                        now=1_700_001_000.0
                        + (JR.SCREEN_WINDOW_MS / 1000.0)) is not None)

# A journal that cannot be written leaves the card unanswered rather than
# marking it answered — otherwise the one screen the collection wanted is the
# one it would refuse to try again for.
_sc_dead = JR.OfferLog(JR.Journal(os.path.join(_sc_dir, 'nope', 'j.jsonl')))
_sc_dead.screen_wanted = ('off-x', JR.now_ms(1_700_002_000.0), None)
eq('a screen that could not be appended is not reported as written',
   _sc_dead.note_screen('Deliver to Daria I.', now=1_700_002_004.0), None)
ok_('...and the card is left open for the next one',
    _sc_dead.screen_wanted is not None)

# ...and capped at the same length a reading is. A navigation screen fills the
# whole phone, so the crop takes in far more of it than it does of a card —
# these are the rows most able to run away with the file, and it is only ever
# appended to.
_sc_p4 = _sc_acc.add(P.parse('Delivery\n$5.55\n11 min (2.2 mi) total\n'
                             'Pickup\nSubway\nCustomer dropoff'),
                     now=1_700_003_000.0)
ok_('a fourth card lands',
    _sc_log.consider(_sc_p4, P.rate(_sc_p4, MONEY), now=1_700_003_000.0,
                     locked=True, settled=False) is not None)
_sc_long = _sc_log.note_screen('Deliver to ' + ('x' * 4000), now=1_700_003_002.0)
ok_('a screen that read the whole phone is recorded', _sc_long is not None)
if _sc_long:
    eq('...capped at the same length a reading is',
       len(_sc_long['text']), JR.TEXT_KEPT)

# The state behind all of the above is ONE field, and a check rather than a
# comment because the first version of this carried three and two of the guards
# over them were unreachable — on a fresh log the "already answered" test
# compared None with None and returned the right answer for the wrong reason, so
# deleting the guard that was actually about it changed no behaviour and nothing
# in the suite could tell.
_sc_fresh = JR.OfferLog(JR.Journal(os.path.join(_sc_dir, 'one.jsonl')))
eq('a log that has written nothing owes no screen', _sc_fresh.screen_wanted, None)
_sc_f = _sc_fresh.consider(_sc_acc.add(P.parse(_CARD), now=1_700_004_000.0),
                           P.rate(P.parse(_CARD), MONEY), now=1_700_004_000.0,
                           locked=True, settled=False)
ok_('...a card landing is what puts one on the slate',
    _sc_fresh.screen_wanted is not None
    and _sc_fresh.screen_wanted[0] == _sc_f['id'])
ok_('...and writing a clean screen is what closes it',
    _sc_fresh.note_screen('Deliver to Ann', now=1_700_004_003.0) is not None
    and _sc_fresh.screen_wanted[2] is False)

# The row names the card that LANDED, not whichever card the log is holding by
# the time the screen is read. Those are the same on every path this loop can
# take today, which is exactly why it is worth pinning: `self.id` is assigned
# the moment consider() decides a reading is a new card, before the append is
# even attempted, and it is the field that has already been mistaken for "on
# disk" once — see `landed_id`'s own comment. A screen row is a claim about a
# pair, and the half it names has to be the half that is in the file.
_sc_moved = JR.OfferLog(JR.Journal(os.path.join(_sc_dir, 'moved.jsonl')))
_sc_m = _sc_moved.consider(_sc_acc.add(P.parse(_CARD), now=1_700_005_000.0),
                           P.rate(P.parse(_CARD), MONEY), now=1_700_005_000.0,
                           locked=True, settled=False)
ok_('a card lands and the log moves on to another id', _sc_m is not None)
_sc_moved.id = 'a-card-that-never-landed'
_sc_mrow = _sc_moved.note_screen('Deliver to Ann', now=1_700_005_004.0)
ok_('...and the screen is recorded', _sc_mrow is not None)
if _sc_mrow:
    eq('...naming the card that reached the file, not the one in hand',
       _sc_mrow.get('after'), _sc_m['id'])

# What the frame named is RECORDED, not acted on. An Uber navigation screen
# names its destination the way a card names a shop — `BCG Solvane / 1075
# Plumleigh St NE Ste 3800, Solvane, GA` off the screenshot this was built from
# — so refusing a frame for naming a place would throw away exactly the screens
# worth collecting, and trusting one would be the recogniser this must not
# invent. The row carries it and whoever builds the detector partitions on it.
_sc_named = JR.OfferLog(JR.Journal(os.path.join(_sc_dir, 'named.jsonl')))
ok_('a card lands ahead of a screen that names somewhere',
    _sc_named.consider(_sc_acc.add(P.parse(_CARD), now=1_700_006_000.0),
                       P.rate(P.parse(_CARD), MONEY), now=1_700_006_000.0,
                       locked=True, settled=False) is not None)
_sc_nrow = _sc_named.note_screen(
    'BCG Solvane\n1075 Plumleigh St NE Ste 3800, Solvane, GA\nDeliver to Ann',
    places=['BCG Solvane', '1075 Plumleigh St NE Ste 3800, Solvane, GA'],
    now=1_700_006_006.0)
ok_('a screen that names somewhere is still recorded', _sc_nrow is not None)
if _sc_nrow:
    eq('...with what it named written onto the row', _sc_nrow.get('places'),
       ['BCG Solvane', '1075 Plumleigh St NE Ste 3800, Solvane, GA'])

# ONE ROW PER CARD, and a card does not write one row — it writes one per
# reading that improves on the last, plus a settled upgrade. Both append paths
# used to re-arm the slate outright, so a card that landed four rows re-opened
# the question three times after its screen had already been answered and the
# bound this feature rests on was really "one per landed ROW". Measured against
# the real consider(), not against the fields.
_sc_many = JR.OfferLog(JR.Journal(os.path.join(_sc_dir, 'many.jsonl')))
_sc_macc = OfferAccumulator()
_LEGS = ('Delivery\n$12.40\n8 min (2.1 mi)\nZaxbys\n'
         '19 min (6.0 mi)\nBelvan Rd, Harrowen')
_m1 = _sc_macc.add(P.parse(_CARD), now=1_700_007_000.0)
ok_('the card lands once',
    _sc_many.consider(_m1, P.rate(_m1, MONEY), now=1_700_007_000.0,
                      locked=True, settled=False) is not None)
ok_('...and its screen is recorded',
    _sc_many.note_screen('Deliver to Ann', now=1_700_007_004.0) is not None)
# ...and now the SAME card lands again, which is the ordinary case: a later
# reading picks up a leg the first frame missed, and the settled upgrade lands
# after that.
_m2 = _sc_macc.add(P.parse(_CARD + '\n23 min (4.6 mi) total'), now=1_700_007_010.0)
_sc_many.consider(_m2, P.rate(_m2, MONEY), now=1_700_007_010.0,
                  locked=True, settled=False)
_m3 = _sc_macc.add(P.parse(_CARD + '\n23 min (4.6 mi) total'), now=1_700_007_014.0)
_sc_many.consider(_m3, P.rate(_m3, MONEY), now=1_700_007_014.0,
                  locked=True, settled=True)
_sc_ids = set(r.get('id') for r in _sc_many.journal.rows() if not r.get('kind'))
ok_('the same card landed more than one row (%d)'
    % len([r for r in _sc_many.journal.rows() if not r.get('kind')]),
    len([r for r in _sc_many.journal.rows() if not r.get('kind')]) > 1)
eq('...all of them one card', len(_sc_ids), 1)
eq('a screen after a card that landed twice is not recorded twice',
   _sc_many.note_screen('still navigating', now=1_700_007_020.0), None)
eq('...and the file holds one screen row for that card',
   len([r for r in _sc_many.journal.rows() if r.get('kind') == 'screen']), 1)

# A frame taken while a card was still up is written, LABELLED, and may be
# replaced once by a clean one. One glared frame of an offer card reads
# `pay: None` over a card, and a corpus whose row for that card is the card's
# own text has the positive class in the negative slot. Refusing it outright was
# the first answer and it was worse: reads are driven by a motion gate, so the
# frame after an accept is sometimes the only one, and refusing it loses the
# screen rather than mislabelling it.
_sc_up = JR.OfferLog(JR.Journal(os.path.join(_sc_dir, 'glare.jsonl')))
_sc_ucard = _sc_up.consider(_sc_acc.add(P.parse(_CARD), now=1_700_008_000.0),
                            P.rate(P.parse(_CARD), MONEY), now=1_700_008_000.0,
                            locked=True, settled=False)
ok_('a card lands ahead of a glared frame of itself', _sc_ucard is not None)
_sc_glare = _sc_up.note_screen('Uber  ...  ', card_was_up=True,
                               now=1_700_008_002.0)
ok_('a frame taken with a card still up is recorded', _sc_glare is not None)
if _sc_glare:
    eq('...and says so on the row', _sc_glare.get('cardWasUp'), True)
    eq('...as the first row against that card', _sc_glare.get('seq'), 1)
eq('another frame with the card still up does not pile up',
   _sc_up.note_screen('Uber  ...  again', card_was_up=True,
                      now=1_700_008_004.0), None)
_sc_clean = _sc_up.note_screen(_nav, card_was_up=False, now=1_700_008_009.0)
ok_('...but the first clean frame supersedes it', _sc_clean is not None)
if _sc_clean and _sc_glare:
    eq('...under the same id', _sc_clean.get('id'), _sc_glare.get('id'))
    eq('...at the next seq, which is how this file says superseded',
       _sc_clean.get('seq'), 2)
    eq('...and labelled as the clean one', _sc_clean.get('cardWasUp'), False)
eq('...and nothing supersedes a clean one',
   _sc_up.note_screen('still navigating', card_was_up=False,
                      now=1_700_008_020.0), None)
eq('so a card is answered at most twice',
   len([r for r in _sc_up.journal.rows() if r.get('kind') == 'screen']), 2)

# A CARD THE RIG SAW AND NEVER RECORDED drops the slate, and this is the one
# that would have put a lie in the file. The slate is armed by a card REACHING
# the journal, and a card that never locks never reaches it — `saw` minus `kept`
# on the health line is the measured count of exactly those. So without this the
# anchor is "the last card that landed" while the driver is looking at a
# different one, and the screen after an accept is written against an offer they
# did not take: a pairing indistinguishable from a real one, in the corpus the
# detector is to be measured on.
_sc_other = JR.OfferLog(JR.Journal(os.path.join(_sc_dir, 'other.jsonl')))
_sc_a = _sc_other.consider(_sc_acc.add(P.parse(_CARD), now=1_700_009_000.0),
                           P.rate(P.parse(_CARD), MONEY), now=1_700_009_000.0,
                           locked=True, settled=False)
ok_('card A lands', _sc_a is not None)
ok_('...and is owed a screen', _sc_other.screen_wanted is not None)
eq('another reading of the SAME card does not drop the slate',
   _sc_other.saw_card(_sc_a.get('pay')), False)
# A reading that cannot be true says nothing about anything — the same rule
# consider() applies to a lost decimal point, asked of the same function.
eq('...and neither does a payout that cannot be true',
   _sc_other.saw_card(883.0), False)
ok_('...the slate is still armed', _sc_other.screen_wanted is not None)
eq('a DIFFERENT card in front of the camera drops it',
   _sc_other.saw_card(9.25), True)
eq('...and then no screen is filed against the card that landed',
   _sc_other.note_screen('Deliver to Ann', now=1_700_009_020.0), None)
eq('...so nothing was written', [r for r in _sc_other.journal.rows()
                                 if r.get('kind') == 'screen'], [])
# ...and a log owing nothing is not upset by being told about a card.
eq('a card seen with no slate armed is not an event',
   _sc_other.saw_card(9.25), False)

shutil.rmtree(_sc_dir, ignore_errors=True)

# --- the app's zone prompt is kept as a prompt, never as an offer -----------
#
# "Switch to this zone with peak pay! +$1.00/order" was read as a $1 offer five
# times on the owner's week. The parser now refuses the bonus as a payout, so
# the loop writes no offer for it, and this is the row it writes instead —
# collected, synced, read by nothing. Verbatim frames of rows 565 and 806.
_PROMO = ('GA: Harrowen North\nSwitch to this zone\nwith peak pay!\n'
          '+$1.00/order until 8:20 PM\nAvg. offer wait\n1min\nDon\'t switch')
# The same prompt, read again: a different text with the same bonus on it.
_PROMO_AGAIN = ('i Be Mariel Da\n@ as\nSo: Oo\nGA: Harrowen North\n'
                'Switch to this zone\nwith peak pay!\n'
                '+$1.00/order until 8:20 PM\n'
                'Avg. offer wait\nITmin\nDon\'t switch')
_PROMO_TWO = ('GA: Midtown Solvane\nSwitch to this zone\nwith peak pay!\n'
              '+$2.00/order until 3:10 AM\nAvg. offer wait\n1Imin\n'
              'Don\'t switch')
ok_('the zone prompt reads as a prompt and as no offer',
    P.parse(_PROMO)['promo'] and P.parse(_PROMO)['pay'] is None)

_pr_dir = tempfile.mkdtemp()
_pr_log = JR.OfferLog(JR.Journal(os.path.join(_pr_dir, 'promo.jsonl')))
_pr_row = _pr_log.note_promo(_PROMO, now=1_700_000_000.0)
ok_('a zone prompt is recorded', _pr_row is not None)
if _pr_row:
    eq('...under a kind of its own, promo', _pr_row.get('kind'), 'promo')
    # syncKey in server.js drops a kind row without an id AND a seq, quietly,
    # under a `malformed` count nobody reads.
    eq('...with an id from its own stamp', _pr_row.get('id'),
       'promo-1700000000000')
    eq('...and a seq beside it, which is what carries a prompt over the sync',
       _pr_row.get('seq'), 1)
    eq('...stamped when it was read', _pr_row.get('at'), 1_700_000_000_000)
    eq('...at the schema every row carries', _pr_row.get('v'), JR.SCHEMA)
    eq('...keeping the prompt as it was read, line breaks and all',
       _pr_row.get('text'), _PROMO)
    # Collection only. Nothing an offer has — no pay, no verdict, no rate —
    # so nothing that counts offers or reads figures can take it for one.
    eq('...and carrying nothing but that',
       sorted(_pr_row), ['at', 'id', 'kind', 'seq', 'text', 'v'])
eq('the file holds the prompt and no offer',
   [r.get('kind') for r in _pr_log.journal.rows()], ['promo'])

# ONCE inside the window, for the same bonus as the last prompt written. The
# prompt is not a card, so no beat paces its reads: it is read whenever the
# picture moves, and as a different text every time.
eq('the same prompt read again a minute later is not recorded again',
   _pr_log.note_promo(_PROMO_AGAIN, now=1_700_000_060.0), None)
ok_('...though it read as a different text',
    _PROMO_AGAIN != _PROMO and P.parse(_PROMO_AGAIN)['promo'])
eq('...nor just inside the window',
   _pr_log.note_promo(_PROMO, now=1_700_000_000.0
                      + JR.PROMO_WINDOW_MS / 1000.0 - 1), None)
# The window is measured from the row that was WRITTEN, and the far edge is
# open: a prompt still up is written again once per window, which is the bound.
ok_('...but it is, exactly at the far edge of the window',
    _pr_log.note_promo(_PROMO, now=1_700_000_000.0
                       + JR.PROMO_WINDOW_MS / 1000.0) is not None)
ok_('a different bonus inside the window is a different prompt',
    _pr_log.note_promo(_PROMO_TWO, now=1_700_000_310.0) is not None)
# Compared with the LAST prompt written, not with every one before it — the
# app shows one prompt at a time, and the docstring says so.
ok_('...and the prompt after that is compared with it, not with the one before',
    _pr_log.note_promo(_PROMO_AGAIN, now=1_700_000_320.0) is not None)
# Against a real number of minutes as well as the constant: the week's two
# closest prompts with the same bonus were 10.8 minutes apart (rows 74 and 100,
# told apart by their end times below), and its two closest that were the same
# prompt, bonus and end, 20.7 (rows 71 and 74). Five minutes keeps all five.
eq('the window is five minutes', JR.PROMO_WINDOW_MS, 5 * 60 * 1000)
eq('...so the file holds four prompt rows and still no offer',
   [r.get('kind') for r in _pr_log.journal.rows()], ['promo'] * 4)

# What a prompt IS is the parser's rule, asked again here rather than taken on
# the caller's word: a navigation screen or a card handed in by mistake is not
# filed as a prompt.
_pr_other = JR.OfferLog(JR.Journal(os.path.join(_pr_dir, 'other.jsonl')))
for _why, _not in (('a navigation screen', 'Deliver to Daria I.\n8 min 4.8 mi'),
                   ('an offer card', _CARD),
                   # Row 749's lines, without the map around them.
                   ('a Busy + Peak Pay card',
                    'Busy + Peak Pay\nDelivery Exclusive\n$8.02\n'
                    'Guaranteed (incl. tip)\n15min (2.8 mi) total'),
                   ('nothing', ''), ('not a string at all', None),
                   # ...including one whose str() carries the bonus: a row's
                   # `text` is a string or the row is not written.
                   ('a list of the prompt\'s lines', _PROMO.split('\n'))):
    eq('%s is not recorded as a prompt' % _why,
       _pr_other.note_promo(_not, now=1_700_000_000.0), None)
eq('...so no prompt row was written for any of them',
   _pr_other.journal.rows(), [])

# A journal that cannot be written leaves the prompt unrecorded rather than
# marking it recorded, or the next read of it would be refused for a row that
# never reached the file.
_pr_dead = JR.OfferLog(JR.Journal(os.path.join(_pr_dir, 'nope', 'j.jsonl')))
eq('a prompt that could not be appended is not reported as written',
   _pr_dead.note_promo(_PROMO, now=1_700_000_000.0), None)
eq('...and is not remembered as said', _pr_dead.promo_said, None)

# ...and capped at the same length a reading is.
_pr_long = JR.OfferLog(JR.Journal(os.path.join(_pr_dir, 'long.jsonl')))
_pr_long = _pr_long.note_promo(_PROMO + 'x' * 4000, now=1_700_000_000.0)
ok_('a prompt that read the whole phone is recorded', _pr_long is not None)
if _pr_long:
    eq('...its text capped at the same length a reading is',
       len(_pr_long['text']), JR.TEXT_KEPT)

# Two prompts are the same prompt when the bonus AND when it runs out match.
# Rows 74 and 100 on the week, verbatim: both Telby, both +$1.00/order, 10.8
# minutes apart, the first until 5:29 PM and the second until 7:29 PM. Keyed
# on the bonus alone, the second inside the window would have been no row at
# all, with nothing saying the app had asked again.
_PROMO_74 = ('on\n: Lo E\ni ca\n9A: Telby\ngi Switch to this zone\n'
             'with peak pay!\n+$1.00/order until 5:29 PM\nAvg. offer wait\n'
             '3 min\ni Don\'t switch\n~\nwn O ek')
_PROMO_100 = ('-\na. = ©\n~f 3 >.\nGA: Telby\nSwitch to this zone\n'
              'with peak pay!\n+$1.00/order until 7:29 PM\nAvg. offer wait\n'
              '3 min\n‘ Don\'t switch\nm oO Ge xk')
_pk_log = JR.OfferLog(JR.Journal(os.path.join(_pr_dir, 'ends.jsonl')))
ok_('row 74\'s prompt is recorded',
    _pk_log.note_promo(_PROMO_74, now=1_700_020_000.0) is not None)
ok_('...and row 100\'s, the same zone and bonus running to a later time, is a '
    'different prompt even inside the window',
    _pk_log.note_promo(_PROMO_100, now=1_700_020_060.0) is not None)
# A frame whose end did not read has the bonus alone for its key: a row too
# many, in a kind nothing reads, rather than a prompt folded into another.
ok_('a prompt whose end did not read is written as one of its own',
    _pk_log.note_promo(_PROMO_100.replace(' until 7:29 PM', ''),
                       now=1_700_020_070.0) is not None)
eq('...so the file holds three prompt rows',
   [r.get('kind') for r in _pk_log.journal.rows()], ['promo'] * 3)

# --- the zone prompt ends the window of the card before it ------------------
#
# The slate a landed card arms files the next payout-free frame as the screen
# after that card. While the prompt's bonus read as a $1 payout, saw_card
# dropped the slate on it; refused, the prompt left the slate armed, and the
# navigation screen read after it was written `after:` the card before the
# prompt. On the week that card was never the one taken: all five cards read
# just before the five prompts went unticked, three of them inside
# SCREEN_WINDOW_MS. rpi/test_loop.py reproduces it through main(); these are
# the same rule at the log, every way it can go.
_ps_log = JR.OfferLog(JR.Journal(os.path.join(_pr_dir, 'slate.jsonl')))


def _ps_land(text, t):
    p = OfferAccumulator().add(P.parse(text), now=t)
    return _ps_log.consider(p, P.rate(p, MONEY), now=t, locked=True,
                            settled=False)


_ps_a = _ps_land(_CARD, 1_700_030_000.0)
ok_('card A lands and is owed a screen',
    _ps_a is not None and _ps_log.screen_wanted is not None)
eq('a text that is not a prompt leaves the slate alone',
   (_ps_log.note_promo(_nav, now=1_700_030_005.0),
    _ps_log.screen_wanted is not None), (None, True))
ok_('the zone prompt after card A is recorded',
    _ps_log.note_promo(_PROMO, now=1_700_030_010.0) is not None)
eq('...and ends the window of the card before it', _ps_log.screen_wanted, None)
eq('a navigation screen after the zone prompt is not filed against the card '
   'before it', _ps_log.note_screen(_nav, now=1_700_030_090.0), None)
# The prompt on the phone is what ends the window, not the row: a prompt the
# window keeps out of the file is still in front of the camera.
_ps_b = _ps_land(_CARD.replace('$8.83', '$9.25'), 1_700_030_100.0)
ok_('card B lands and is owed a screen',
    _ps_b is not None and _ps_log.screen_wanted is not None)
eq('the same prompt again inside the window is not written',
   _ps_log.note_promo(_PROMO_AGAIN, now=1_700_030_120.0), None)
eq('...but still ends the window of the card before it',
   _ps_log.screen_wanted, None)
eq('...so the screen after it is not filed against card B either',
   _ps_log.note_screen(_nav, now=1_700_030_130.0), None)
# ...and neither is it the row reaching the file.
_ps_c = _ps_land(_CARD.replace('$8.83', '$11.40'), 1_700_031_000.0)
ok_('card C lands and is owed a screen',
    _ps_c is not None and _ps_log.screen_wanted is not None)
_ps_log.journal.append = lambda row: False
eq('a prompt that could not be appended after card C',
   _ps_log.note_promo(_PROMO, now=1_700_031_010.0), None)
eq('...still ends the window of the card before it',
   _ps_log.screen_wanted, None)
del _ps_log.journal.append
eq('so the file holds three cards, one prompt and no screen',
   sorted(r.get('kind') or 'offer' for r in _ps_log.journal.rows()
          if r.get('kind') or r.get('seq') == 1),
   ['offer', 'offer', 'offer', 'promo'])

shutil.rmtree(_pr_dir, ignore_errors=True)

# --- a row is on the card before append() says it landed ---------------------------
# Closing the file hands the row to the page cache; a power cut before writeback
# lost it while append() had already said True. The fsync is asked of the
# journal's own file, with the row already in it.
_fs_dir = tempfile.mkdtemp()
_fs_path = os.path.join(_fs_dir, 'offers.jsonl')
_synced, _real_fsync = [], os.fsync


def _watch_fsync(fd):
    _synced.append((os.fstat(fd).st_ino, os.fstat(fd).st_size))
    return _real_fsync(fd)


JR.os.fsync = _watch_fsync
try:
    _fj = JR.Journal(_fs_path)
    _landed = [_fj.append({'v': 1, 'id': 'f%d' % i, 'seq': 1, 'at': 1000 + i}) for i in range(3)]
finally:
    JR.os.fsync = _real_fsync
_st = os.stat(_fs_path)
eq('every row appended is fsynced before append() says it landed (%r)' % (_landed,),
   (_landed, len(_synced)), ([True, True, True], 3))
eq('...on the journal\'s own file, with the row already in it',
   _synced[-1:], [(_st.st_ino, _st.st_size)])
shutil.rmtree(_fs_dir, ignore_errors=True)

# --- a later reading of the same card corrects its payout ----------------------
#
# OfferLog._corrects: the 17 Nov Boost+ card's first reads came while it slid up,
# and a misread headline locks as readily as the right one. A reading of the
# SAME card (landed, the same minutes and places, inside CORRECT_WINDOW_MS)
# whose payout is the figure over the card's label replaces the one on record
# under the same id; it was a second offer. Invented cards.
_CB = ('${pay}\nGuaranteed (incl. tip)\n$1.68 Boost+ included\n© 20 min ({mi} mi) total\n'
       '{shop}\nOak Ln, Harrowen')
_cb = lambda pay, mi='1.5', shop='Maple Grill (12 Fable Ct)': _CB.format(pay=pay, mi=mi, shop=shop)
# A folder of its own: the suite's `work` is gone by here.
work = tempfile.mkdtemp()
rows = [r for r in feed(fresh('corrects.jsonl'), [_cb('1.09')] + [_cb('9.09')] * 3) if r]
eq('[corrects] the misread first and its correction are one offer (%r)'
   % [(r['id'], r['seq'], r['pay']) for r in rows], len(set(r['id'] for r in rows)), 1)
eq('[corrects] ...whose newest row holds the labelled headline, and says what it replaced',
   (rows[-1]['pay'], (rows[-1].get('corrected') or {}).get('from'),
    (rows[-1].get('corrected') or {}).get('to')), (9.09, 1.09, 9.09))
eq('[corrects] ...seq carried on', [r['seq'] for r in rows], list(range(1, len(rows) + 1)))
ok_('[corrects] ...and every row after the correction carries it, so the newest says it',
    all(r.get('corrected') for r in rows if r['pay'] == 9.09))


def no_(name, cond):
    eq(name, bool(cond), False)


no_('[corrects] ...and the row before it does not', rows[0].get('corrected'))

# The miles are not asked where both readings name the same places: OCR read
# the card's "(1.5 mi)" as "15 mi" on later reads on 17 Nov.
rows = [r for r in feed(fresh('corrects-miles.jsonl'), [_cb('1.09')] + [_cb('9.09', mi='15')] * 2) if r]
eq('[corrects] a correction whose miles OCR misread is still the same card',
   len(set(r['id'] for r in rows)), 1)

# One stray labelled read of the old figure does not undo the correction: it
# needs more readings than the payout on record had.
_log = fresh('corrects-stray.jsonl')
_acc = OfferAccumulator()
rows = [r for r in feed(_log, [_cb('1.09')] + [_cb('9.09')] * 4 + [_cb('1.09')], acc=_acc) if r]
eq('[corrects] a stray read of the first figure after the correction writes nothing (%r)'
   % [(r['seq'], r['pay']) for r in rows], rows[-1]['pay'], 9.09)
eq('[corrects] ...and opens no offer of its own', len(set(r['id'] for r in rows)), 1)

# Not the same card: other places — a different card from another shop with the
# same minutes, inside the window, is a different offer, as it always was.
rows = [r for r in feed(fresh('corrects-other.jsonl'),
                        [_cb('1.09'), _cb('9.09', shop='Birch Market (88 Juniper Way)')]) if r]
eq('[corrects] another shop on the same minutes is another offer',
   len(set(r['id'] for r in rows)), 2)
no_('[corrects] ...not a correction', any(r.get('corrected') for r in rows))
# ...nor the same card after CORRECT_WINDOW_MS with nothing read between.
rows = [r for r in feed(fresh('corrects-late.jsonl'), [_cb('1.09'), _cb('9.09')],
                        step=JR.CORRECT_WINDOW_MS / 1000.0 + 1) if r]
eq('[corrects] the same journey after the window is another offer',
   len(set(r['id'] for r in rows)), 2)
# ...nor a payout no label vouches for: a re-offer a cent different is two
# offers (test_repeats), and the panel's CHECK THE PAY is the doubt.
_BARE = '${pay}\n© 20 min (1.5 mi) total\nMaple Grill (12 Fable Ct)\nOak Ln, Harrowen'
rows = [r for r in feed(fresh('corrects-bare.jsonl'),
                        [_BARE.format(pay='1.09'), _BARE.format(pay='9.09')]) if r]
eq('[corrects] an unlabelled payout corrects nothing', len(set(r['id'] for r in rows)), 2)
# ...nor a misread id, when the labelled read is the card it was a misread of.
# A $12.99 card read clean twice, one glared pair locked as "$12.89 Gu ranteed"
# (an offer of its own, the 17 Nov Open note), then $12.99 clean again: the
# clean read used to rewrite the misread's id to $12.99 with `corrected`, so one
# card ended under two ids at one payout. It is the first card back, and
# _returning hands it its id with the seq carried on. Reads 4 s apart.
_TW = ('${pay}\n{label} (incl. tip)\n$1.68 Boost+ included\n© 20 min (1.5 mi) total\n'
       'Maple Grill (12 Fable Ct)\nOak Ln, Harrowen')
_tw_a = _TW.format(pay='12.99', label='Guaranteed')
_tw_b = _TW.format(pay='12.89', label='Gu ranteed')
rows = [r for r in feed(fresh('corrects-twin.jsonl'), [_tw_a, _tw_a, _tw_b, _tw_a], step=4) if r]
_tw_ids = sorted(set(r['id'] for r in rows), key=lambda i: [r['id'] for r in rows].index(i))
eq('[corrects] a misread between two clean reads: the clean one is the first card back (%r)'
   % [(r['id'], r['seq'], r['pay'], bool(r.get('corrected'))) for r in rows],
   [(_tw_ids.index(r['id']), r['seq'], r['pay']) for r in rows],
   [(0, 1, 12.99), (1, 1, 12.89), (0, 2, 12.99)])
no_('[corrects] ...the misread is never rewritten to the right pay',
    any(r.get('corrected') for r in rows))
eq('[corrects] ...so the newest row per id leaves one id at $12.99, not two',
   sorted({r['id']: r['pay'] for r in rows}.values()), [12.89, 12.99])
# ...and a labelled correction of an unlabelled misread with no card to return
# to is still a correction (the first case above, read at the same pace).
rows = [r for r in feed(fresh('corrects-twin-alone.jsonl'), [_tw_b, _tw_a, _tw_a], step=4) if r]
eq('[corrects] ...while a misread with no card before it is still corrected in place',
   (len(set(r['id'] for r in rows)), (rows[-1].get('corrected') or {}).get('from')),
   (1, 12.89))
# same_card, which scan_pi asks for the health tally and the panel's doubt.
_log = fresh('corrects-same.jsonl')
feed(_log, [_cb('9.09')])
ok_('[corrects] same_card: the card on record, another payout',
    _log.same_card(P.parse(_cb('1.09')), at=1_700_000_000_000 + 500))
no_('[corrects] ...not another shop',
    _log.same_card(P.parse(_cb('1.09', shop='Birch Market (88 Juniper Way)')),
                   at=1_700_000_000_000 + 500))

# --- one journey, two payouts, and whether the card left between ---------------
#
# The owner's journal (tools/twin_ids.py, Dec 2026): 280 cards filed under two
# ids, 233 of them differing first in the payout, the second id a median 7 s
# after the first. An unlabelled glared pair that agrees with itself on the
# wrong digits locks, and "a different payout is a different offer" gave it an
# id. With a caller that says when the card left (sees_gaps, card_left: the
# scan loop), a second payout on the same journey with no gap between is a
# misread of the card on record; with a gap (a read with no card, another
# card) it is a second offer, as it always was. Invented cards, reads 4 s apart.


def gaps(name):
    return JR.OfferLog(JR.Journal(os.path.join(work, name)), sees_gaps=True)


def feed_g(log, texts, step=4, start=1_700_000_000.0):
    """feed(), where None is a read that saw no card (card_left)."""
    acc, out, t = OfferAccumulator(), [], start
    for text in texts:
        if text is None:
            log.card_left()
        else:
            p = acc.add(P.parse(text), now=t)
            out.append(log.consider(p, P.rate(p, MONEY), now=t))
        t += step
    return [r for r in log.journal.rows() if not r.get('kind')]


_g = lambda pay: _BARE.format(pay=pay)
_gl = lambda pay: _TW.format(pay=pay, label='Guaranteed')
_g_nomi = lambda pay: '$%s\n© 20 min total\nMaple Grill (12 Fable Ct)\nOak Ln, Harrowen' % pay


def _ids(rows):
    order = []
    for r in rows:
        if r['id'] not in order:
            order.append(r['id'])
    return [(order.index(r['id']), r['pay']) for r in rows]


for _name, _mis in (('more than 25 cents', '12.49'), ('25 cents or less', '12.89')):
    rows = feed_g(gaps('gap-%s.jsonl' % _mis), [_g('12.99'), _g('12.99'), _g(_mis), _g('12.99')])
    eq('[gaps] an unlabelled misread of the payout, %s, mid-card with no gap: one offer (%r)'
       % (_name, _ids(rows)), len(set(r['id'] for r in rows)), 1)
    eq('[gaps] ...the misread written nowhere, the payout on record kept (%r)' % _ids(rows),
       sorted(set(r['pay'] for r in rows)), [12.99])
    rows = feed_g(gaps('gap-left-%s.jsonl' % _mis),
                  [_g('12.99'), _g('12.99'), None, _g(_mis), _g('12.99')])
    eq('[gaps] ...the same change with a read that saw no card between: two offers, and the '
       'first card back keeps its id (%r)' % _ids(rows), _ids(rows), [(0, 12.99), (1, float(_mis)), (0, 12.99)])
    rows = feed_g(gaps('gap-other-%s.jsonl' % _mis), [_g('12.99'), _g('12.99'), OTHER, _g(_mis)])
    eq('[gaps] ...and with another card between: three offers (%r)' % _ids(rows),
       len(set(r['id'] for r in rows)), 3)
# The wave-1 twin above ($12.99 labelled, "$12.89 Gu ranteed", $12.99), read by
# a log told the gaps and with none between: the misread is no offer at all.
rows = feed_g(gaps('gap-twin.jsonl'), [_tw_a, _tw_a, _tw_b, _tw_a])
eq('[gaps] the glared "Gu ranteed" read with no gap between is not an offer of its own (%r)'
   % _ids(rows), _ids(rows), [(0, 12.99)])
# Without a caller that says when the card left, nothing changes: the misread
# is an offer of its own, as test_repeats' re-offer is.
rows = feed_g(fresh('gap-blind.jsonl'), [_g('12.99'), _g('12.99'), _g('12.49'), _g('12.99')])
eq('[gaps] a log that is not told about gaps keeps the misread as an offer, as before (%r)'
   % _ids(rows), _ids(rows), [(0, 12.99), (1, 12.49), (0, 12.99)])
# The second reading lost its distance: the places and the minutes say it is
# the same journey (same_card asks the miles only where no place is named).
rows = feed_g(gaps('gap-nomiles.jsonl'), [_g('12.99'), _g('12.99'), _g_nomi('12.49'), _g('12.99')])
eq('[gaps] no miles on the misread, the same places and minutes: one offer (%r)' % _ids(rows),
   len(set(r['id'] for r in rows)), 1)
# A payout the card on record held over its label is never outvoted by reads
# without it, however many.
rows = feed_g(gaps('gap-labelled.jsonl'), [_gl('12.99'), _g('12.49'), _g('12.49'), _g('12.49')])
eq('[gaps] a labelled payout on record is not outvoted by unlabelled reads (%r)' % _ids(rows),
   (len(set(r['id'] for r in rows)), sorted(set(r['pay'] for r in rows))), (1, [12.99]))
# Between two unlabelled payouts, the one more reads held: a correction under
# the one id, saying so, and the panel still in doubt over the card.
_glog = gaps('gap-majority.jsonl')
rows = feed_g(_glog, [_g('12.99'), _g('12.49'), _g('12.49')])
eq('[gaps] an unlabelled payout more reads held corrects the one on record, one offer (%r)'
   % _ids(rows), (_ids(rows), (rows[-1].get('corrected') or {}).get('from')),
   ([(0, 12.99), (0, 12.49)], 12.99))
ok_('[gaps] ...and the one id holds two payouts nothing on the card decides between',
    _glog.pay_in_doubt())
eq('[gaps] ...so the card on record is in doubt to on_record\'s callers, but not a dispute '
   'for its own payout', _glog.on_record(P.parse(_g('12.49')), at=1_700_000_009_000), 'same')
# A same-payout reading the accumulator called a replacement is not the card
# on record to on_record either: consider() gives it an id of its own, and
# scan_pi's tally counted it kept, so one that never locked was never missed.
eq('[gaps] on_record: the same payout with newCard is a new card, as consider() files it',
   _glog.on_record(dict(P.parse(_g('12.49')), newCard=True), at=1_700_000_009_000), 'new')
_glog = gaps('gap-plain.jsonl')
feed_g(_glog, [_g('12.99')] * 3)
no_('[gaps] a card read at one payout throughout is not in doubt', _glog.pay_in_doubt())
# The labelled-reoffer shape (the Dec 2026 review): a labelled $12.99 card that
# expires, a map between, and the trip offered again at $14.49 over the same
# label. It was a correction of the first; it is a second offer.
rows = feed_g(gaps('gap-reoffer.jsonl'), [_gl('12.99')] * 3 + [None] + [_gl('14.49')] * 3)
eq('[gaps] a labelled re-offer after a read with no card is a second offer, not a correction (%r)'
   % _ids(rows), (len(set(r['id'] for r in rows)), any(r.get('corrected') for r in rows)),
   (2, False))
# ...and a stray no longer holds the correction window open: reads that are
# outvoted read after read stop being the card on record's once
# CORRECT_WINDOW_MS has passed since the card was last read as itself.
# Six reads of $12.99, so $14.49 needs seven to overtake: the seventh comes
# 28 s after the card was last read at $12.99. It used to correct the first,
# every stray having renewed the window; the sixth, 24 s on, is now an offer.
rows = feed_g(fresh('gap-stray-window.jsonl'), [_gl('12.99')] * 6 + [_gl('14.49')] * 7)
eq('[gaps] outvoted labelled reads past the window are a second offer, not a correction (%r)'
   % _ids(rows), (len(set(r['id'] for r in rows)), any(r.get('corrected') for r in rows)),
   (2, False))
rows = feed_g(fresh('gap-stray-inside.jsonl'), [_gl('12.99')] * 3 + [_gl('14.49')] * 4)
eq('[gaps] ...while inside it the labelled vote still decides, as it did (%r)' % _ids(rows),
   (len(set(r['id'] for r in rows)), (rows[-1].get('corrected') or {}).get('from')), (1, 12.99))

# --- a restart under the card keeps what the card had ---------------------------
#
# resume() adopted the id, the seq and the payout and left landed_id and
# settled_written at their defaults: after a restart with the card still up,
# same_card() said False, a labelled read could not correct the payout (it
# became a second offer), and the next identical settled read wrote the settled
# upgrade again — seq 1, 2 settled, 3 settled.


def _restart(name, before, after, settle_before=False):
    """`before` through one OfferLog, then a fresh one resumed over the same
    file, then `after` through that. Returns (resumed log, rows written)."""
    path = os.path.join(work, name)
    one = JR.OfferLog(JR.Journal(path))
    feed(one, before)
    if settle_before:
        p = P.parse(before[-1])
        one.consider(p, P.rate(p, MONEY), now=1_700_000_000.0 + len(before) * 0.5,
                     settled=True)
    two = JR.OfferLog(JR.Journal(path))
    ok_('[resume] %s: the card is adopted' % name,
        two.resume(now=1_700_000_004.0) is not None)
    two.same_before = two.same_card(P.parse(after[0]), at=1_700_000_004_000)
    out, acc = [], OfferAccumulator()
    for i, text in enumerate(after):
        p = acc.add(P.parse(text), now=1_700_000_004.0 + i * 0.5)
        out.append(two.consider(p, P.rate(p, MONEY), now=1_700_000_004.0 + i * 0.5,
                                settled=True))
    return two, out


_two, _out = _restart('resume-settled.jsonl', [OFFER], [OFFER, OFFER],
                      settle_before=True)
eq('[resume] the settled upgrade is not written again after a restart (%r)'
   % [(r['seq'], r['settled']) for r in _two.journal.rows()],
   [(r['seq'], r['settled']) for r in _two.journal.rows()], [(1, False), (2, True)])
ok_('[resume] same_card holds for the card still on screen, before anything is read',
    _two.same_before)
_two, _out = _restart('resume-corrects.jsonl', [_cb('1.09')], [_cb('9.09')] * 3)
_rows = _two.journal.rows()
eq('[resume] a labelled read after a restart still corrects the payout, one offer (%r)'
   % [(r['id'], r['seq'], r['pay']) for r in _rows],
   (len(set(r['id'] for r in _rows)), _rows[-1]['pay'],
    (_rows[-1].get('corrected') or {}).get('from')), (1, 9.09, 1.09))
# ...and one stray labelled read after it does not undo a labelled payout the
# card held, as it would not have without the restart.
_two, _out = _restart('resume-stray.jsonl', [_cb('9.09')] * 3, [_cb('1.09')])
eq('[resume] one stray labelled read after a restart corrects nothing (%r)'
   % [(r['seq'], r['pay']) for r in _two.journal.rows()],
   [r['pay'] for r in _two.journal.rows()], [9.09])
# ...and a correction made before the restart is still on the newest row.
_two, _out = _restart('resume-corrected.jsonl', [_cb('1.09')] + [_cb('9.09')] * 3,
                      [_cb('9.09')])
eq('[resume] the correction is carried on the first row after a restart (%r)'
   % [(r['seq'], r['pay'], bool(r.get('corrected'))) for r in _two.journal.rows()],
   (_out[-1] or {}).get('corrected', {}).get('from'), 1.09)

# --- an append that fails is tried again on the next read of the same card -------
#
# consider() moved `content`, `seq` and `settled_written` before the append and
# left them moved when it returned False, so the next identical read matched
# `content` and wrote nothing: a card whose one append met a full card for a
# moment was never recorded, however long it stayed on screen.
_fl = fresh('append-fails.jsonl')
_fl_real = _fl.journal.append
_fl.journal.append = lambda row: False
_fl_p = P.parse(OFFER)
_fl_r = P.rate(_fl_p, MONEY)
eq('[append] a read whose append fails returns nothing',
   _fl.consider(_fl_p, _fl_r, now=1_700_000_000.0), None)
_fl.journal.append = _fl_real
_fl_row = _fl.consider(_fl_p, _fl_r, now=1_700_000_000.5)
ok_('[append] ...and the same card read again once the disk is back is written',
    _fl_row is not None)
eq('[append] ...under the seq the lost row had, so the card\'s rows still count 1, 2 (%r)'
   % [r['seq'] for r in _fl.journal.rows()], [r['seq'] for r in _fl.journal.rows()], [1])
# The settled upgrade the same way: one that fails is owed, not spent.
_fl.journal.append = lambda row: False
eq('[append] a settled upgrade whose append fails returns nothing',
   _fl.consider(_fl_p, _fl_r, now=1_700_000_001.0, settled=True), None)
_fl.journal.append = _fl_real
_fl_up = _fl.consider(_fl_p, _fl_r, now=1_700_000_001.5, settled=True)
eq('[append] ...and the next settled read writes it, as seq 2 (%r)'
   % [(r['seq'], r['settled']) for r in _fl.journal.rows()],
   [(r['seq'], r['settled']) for r in _fl.journal.rows()], [(1, False), (2, True)])
shutil.rmtree(work, ignore_errors=True)

print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
      else '\nAll %d journal checks passed' % ok)
sys.exit(1 if bad else 0)
