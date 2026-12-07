"""What the offers page SAYS, as opposed to how it is laid out.

    python3 rpi/test_offerspage.py

rpi/test_layout.py loads this page at six panel sizes and measures whether it
fits and whether it can be read. Nothing checked what it claimed. That gap is
where three faults lived, all of them the same shape — a sentence about the
data that the data does not support:

  * A journal that exists and could not be opened rendered byte-identically to
    a quiet week, both of them ending "If you have been driving and it is still
    empty, the rig is reading nothing — the live view will say why." The server
    had already worked out which it was and sent `unreadable`; the page read
    that field only on a path the empty case returns before reaching.

  * The headline said "You marked 6 as taken, worth $59.93 after running costs"
    and the day header, for the same six offers, said "took 6 for $73.70" —
    23% apart, and structurally always on screen together.

  * A window whose only rows were hidden said nothing about the hiding and
    blamed the camera instead.

So the page is driven in a real browser with `fetch` replaced before its script
runs, and fed the exact JSON /api/journal emits. Nothing here is about pixels;
it is about whether a driver reading the page is told the truth.

Skipped where a browser cannot be had, the same way the other browser checks
skip.
"""

import json
import os
import re
import subprocess
import sys
import tempfile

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


def no_(name, cond):
    eq(name, bool(cond), False)


def skip(why):
    print('%s — skipping the offers-page checks' % why)
    sys.exit(0)


def hung(stage):
    """A driver that stopped is a FAILED suite, not a skipped one.

    `skip` is for a machine that cannot run these at all — no chromium — where
    exiting 0 is right, because nothing was learned and nothing was broken. A
    driver that hung is the opposite: it reached some particular control and
    waited for it until the watchdog gave up, which is a fact about the page,
    and it used to report that by exiting 0. tools/test.sh then counted the
    suite as passed with none of its checks run.

    Not hypothetical — it happened to the dashboard suite the day this was
    written, hiding a real regression behind "all 37 suites passed".
    """
    print('FAIL  the driver hung in "%s" — none of the %s checks ran'
          % (stage, 'offers-page'))
    print('\n%d passed, %d FAILED' % (ok, bad + 1))
    sys.exit(1)


NOW = 1700000000000

# Six offers taken out of twelve, with a running cost on each — the shape that
# made the headline and the day line disagree. The numbers are chosen so the
# gap is unmissable: $2.00 of cost against $10.00 of pay, six times over, is
# $48.00 net against $60.00 gross — and across all twelve, $96.00 against
# $120.00.
def offer(i, accepted=None, cost=2.0, pay=10.0, minutes=20.0, state=None,
          places=None, hidden=False, suspect=False, text=None, per_mile=0.33,
          pickup=None, dropoff=None, scanned=False, shop=False, items=None,
          legs=None):
    row = {
        'id': 'r%d' % i, 'at': NOW - i * 600000, 'firstAt': NOW - i * 600000,
        'pay': pay, 'minutes': minutes, 'miles': 6.0,
        'perHour': round((pay - cost) / (minutes / 60.0), 2),
        'grossPerHour': round(pay / (minutes / 60.0), 2),
        'cost': cost, 'costPerMile': per_mile, 'target': 25, 'band': 15,
        'legs': 2, 'whole': True,
    }
    # The driver's word, as the server's fold hands it over: `true` for a
    # tick, `false` for a Passed, and NO FIELD for a card nobody answered for.
    # These fixtures wrote `false` on every unticked row, which was harmless
    # while false and absent were read alike and is not now — every one of
    # them would be a pass, and the 191 cards STRENGTH leaves open would be
    # none.
    if accepted is not None:
        row['accepted'] = accepted
    # What the panel printed in the car at the time, which is what "What you
    # took" groups by. Left off entirely by default, because rows written
    # before the field existed are exactly the case the fourth bar is for —
    # and TOOK_SIX below is what proves those rows are not silently dropped.
    if state is not None:
        row['state'] = state
    if places is not None:
        row['places'] = places
    if hidden:
        row['hidden'] = True
    if suspect:
        row['suspect'] = True
    if text is not None:
        row['text'] = text
    # The two ends as the card named them, and the position the rig's GPS had
    # when it read the card. Both are what the map sheet is built out of: the
    # names are what gets searched, and the fix is what the search is boxed
    # around.
    if pickup is not None:
        row['pickup'] = pickup
    if dropoff is not None:
        row['dropoff'] = dropoff
    if scanned:
        row['dropoffScanned'] = True
    # What the card called itself, and what the OCR happened to read off it.
    # Two different facts, written the way the two writers write them: the shop
    # chip is True or absent (rpi/journal.py writes `True if ... else None`,
    # journal-client.js writes `parsed.shop ? true : null`, and the parser
    # emits only True or None), and the item count is a number or absent.
    if shop:
        row['shop'] = True
    if legs is not None:
        row['legs'] = legs
    if items is not None:
        row['items'] = items
    return row


TOOK_SIX = [offer(i, accepted=(True if i < 6 else None)) for i in range(12)]

# What the panel said about the jobs that were actually worked. Every group has
# its own median so a bar built from the wrong pile cannot land on the right
# number by accident: ACCEPT $30 and $36 -> $33, CLOSE $24 twice -> $24, PASS
# one at $18. One ticked row is hidden, so six were ticked and five can be
# counted, and the heading has to say so rather than print five under a
# headline that says six.
VERDICTS = [
    offer(0, accepted=True, pay=12.0, state='go'),      # $30/hr
    offer(1, accepted=True, pay=10.0, state='warn'),    # $24/hr
    offer(2, accepted=True, pay=10.0, state='warn'),    # $24/hr
    offer(3, accepted=True, pay=8.0, state='no'),       # $18/hr
    offer(4, accepted=True, pay=14.0, state='go'),      # $36/hr
    offer(5, pay=10.0, state='go'),                     # cleared, never ticked
    offer(6, accepted=True, pay=10.0, state='go', hidden=True),
    # Two miles where the rest are six: $5.00 a mile, the top of "Best $/mi"
    # where r4 tops pay and $/hr.
    dict(offer(7, pay=10.0, state='no'), miles=2.0),
    # ...and one typed on the keypad. No verdict recorded, not ticked, so it
    # lands under no chip but All — and its row has to say what it is.
    dict(offer(8, pay=10.0), typed=True),
]

# Five offers through Wennamocket, of which four can be counted and three were
# worked; one job on its own in Tibby Lupin; two in Galmer that were set aside
# and so have no rate to give at all.
#
# The fifth Wennamocket row is the point of the set: it was ticked — the driver
# took that job — and the scanner misread it, so it is set aside. Every figure
# in the sentence has to be over the four that could be counted and not over
# the five that matched, and it is only a mixed set that can tell the two
# apart. Sorted, the four are [$24, $24, $30, $30] and interpolate to $27; put
# the misread $84 back in and the median moves to $30, three clear $25 instead
# of two, and the money taken goes from $18.00 to $46.00.
SEARCHABLE = [
    offer(0, accepted=True, pay=12.0, state='go',
          places=['Wennamocket TN', 'Pinegold GA']),
    offer(1, accepted=True, pay=10.0, state='warn',
          places=['Wennamocket TN', 'Fort Ashlethorp GA']),
    offer(2, pay=12.0, state='go', places=['Wennamocket TN', 'Brixom TN']),
    offer(3, pay=10.0, state='warn', places=['East Ridge TN', 'Wennamocket TN']),
    offer(4, pay=14.0, state='go', places=['Tibby Lupin TN']),
    offer(5, pay=10.0, state='no', places=['Galmer GA'], suspect=True),
    offer(6, pay=10.0, state='no', places=['Galmer GA'], suspect=True),
    offer(7, pay=10.0, state='no'),
    # ...and the misread one carries what the reader actually read, with a
    # '<' in it, because OCR off a photograph of a phone can contain anything
    # and this is the first card text to reach innerHTML on this page.
    offer(8, accepted=True, pay=30.0, places=['Wennamocket TN'], suspect=True,
          text='Deliver by 7:42 PM\n$30.00 <total>\n20 min\nWennamocket TN'),
]

# Four ordinary offers and one the rig stamped past the end of time. The four
# are three hours apart so they fall in four different blocks of the
# by-time-of-day chart, which is what makes "the chart still drew" a claim
# about the chart rather than about one bar.
NO_CLOCK = [offer(200 + i, pay=12.0 + i, state='go') for i in range(4)] + [
    offer(209, pay=20.0, state='go'),
]
for _i in range(4):
    NO_CLOCK[_i]['at'] = NO_CLOCK[_i]['firstAt'] = NOW - _i * 3 * 3600000
NO_CLOCK[4]['at'] = NO_CLOCK[4]['firstAt'] = 1e20

# Typed into the box on the page, in this order, against SEARCHABLE.
QUERIES = ['wennamocket', 'tibby', 'galmer', 'nowhere at all']

# Three weeks, one offer a day at noon UTC — noon so that neither the 4am
# shift boundary nor a browser in another zone can move a row to the next
# date — with the pay set by the weekday, so every bar of the day-of-week
# chart has three identical rates under it and its median is exactly that
# number: $18 + $6 per weekday, Sunday first, so Sunday $18, Monday $24 ... a
# Saturday $54. Three rows per weekday because the check is on the median,
# and a median of three equal numbers cannot be interpolated into a
# coincidence.
import datetime as _dt
NOON = NOW - 10 * 3600000           # NOW is 22:13 UTC; this is 12:13 UTC
def _js_weekday(at_ms):
    """getDay(): Sunday is 0. Python's weekday() puts Monday at 0."""
    return (_dt.datetime.utcfromtimestamp(at_ms / 1000).weekday() + 1) % 7
# --- a window wide enough to move the suggested line across the cost sweep ---
#
# The cost ladder only renders when the line the replay suggests MOVES as a mile
# gets dearer, and none of the small fixtures above are wide enough to make it.
# So the block, and the sentence under it, had no page-level check at all — and
# the sentence was wrong: it took the first failing rung and printed it as a
# ceiling ("only inside the range while a mile costs under about $0.15"), which
# needs `holds` to go false-then-true and never back. Over the owner's real week
# that contradicted the table four lines above it at 34 of the 41 whole-dollar
# targets that render the block.
#
# Forty rows, which is the fewest that move the line, and a $20 target because
# that is where the owner's own week puts the recommendation. The rates come out
# failing at the three CHEAPEST rungs and holding at the two dearest — so the
# old sentence took $0.15, the first failure, and printed it as a ceiling while
# $0.45 and $0.60 both read "inside" in the table above it. That is the $16-$22
# mode, and it is the one that bites at the line the page recommends.
#
# Sized as small as it can be for a plain reason: these windows are handed to
# the browser driver on its command line, and seven hundred rows exceeds what
# argv will take — the first draft of this fixture failed with E2BIG before it
# failed a check.
COST_SWEEP = []
for _i in range(40):
    _mi = 2 + (_i % 19)
    _mn = 12 + (_i % 41)
    _pay = 5 + ((_i * 13) % 38)
    _row = offer(3000 + _i, pay=float(_pay), minutes=float(_mn),
                 cost=round(_mi * 0.30, 2), per_mile=0.30, state='no')
    _row['miles'] = float(_mi)
    # Fifteen minutes apart, not three: the advice is not READY over a
    # two-hour window, and the cost block only renders once it is. The
    # first draft of this fixture rendered nothing for that reason and
    # the checks below reported zero rows rather than a wrong sentence.
    _row['at'] = _row['firstAt'] = NOW - _i * 900000
    _row['target'] = 20
    _row['perHour'] = round((_pay - _mi * 0.30) / (_mn / 60.0), 2)
    _row['grossPerHour'] = round(_pay / (_mn / 60.0), 2)
    _row['settled'] = True
    COST_SWEEP.append(_row)

WEEKS = [
    offer(100 + d, pay=8.0 + 2 * _js_weekday(NOON - d * 86400000), state='go')
    for d in range(21)
]
for _i, _r in enumerate(WEEKS):
    _r['at'] = _r['firstAt'] = NOON - _i * 86400000
# ...plus two rows that only the right grouping gets right.
#
# One at 1am on the first Sunday of the window. The calendar calls that
# Sunday; the driver's day, bounded at 4am, calls it Saturday night, which is
# what it was — so it belongs under Sat, at Saturday's pay, and Sat carries
# four rows to Sunday's three. Grouped on the calendar it would land the other
# way round.
_first_sun = next(r for r in WEEKS if _js_weekday(r['at']) == 0)
_late = offer(140, pay=8.0 + 2 * 6, state='go')
_late['at'] = _late['firstAt'] = _first_sun['at'] - 11 * 3600000   # 01:13 UTC Sun
WEEKS.append(_late)
# Three set-aside Wednesdays at an impossible rate. The chart is drawn over
# the COUNTED offers, like every other chart on the page; over the raw window
# these would drag Wednesday from $36 to $168.
for _k in range(3):
    _bad = offer(150 + _k, pay=102.0, state='go', suspect=True)
    _wed = next(r for r in WEEKS if _js_weekday(r['at']) == 3)
    _bad['at'] = _bad['firstAt'] = _wed['at'] + (_k + 1) * 600000
    WEEKS.append(_bad)

# The same three weeks with one row stamped past the end of time.
#
# NO_CLOCK above holds such a row too, and cannot reach this: its four
# readable rows are three hours apart, so the window is one day, `enoughDays`
# is false and the day-of-week pass never runs. The two conditions — a
# fortnight of days AND a stamp no clock can read — were never in one feed,
# and the pass that needs both walked `offers` and indexed `week` with
# `dayOf(at).getDay()`, which is NaN. `week[NaN]` is undefined, the push threw
# inside a .then(), and load()'s .catch() painted "Cannot reach the scanner"
# over a journal the server had read perfectly: headline, both charts, the
# week chart, "What you took", the whole log and every caveat line gone, with
# nothing in the console.
#
# WEEKS itself is left clean on purpose — it is the control for "a window with
# no such row says nothing about one", and every bar of it is asserted below.
# This feed must produce the same seven bars, which is what makes it a check
# on the row being SKIPPED rather than on the page merely surviving.
WEEKS_NO_CLOCK = [dict(r) for r in WEEKS]
_wk_poison = offer(160, pay=20.0, state='go')
_wk_poison['at'] = _wk_poison['firstAt'] = 1e20
WEEKS_NO_CLOCK.append(_wk_poison)

# ...and a ticked job with offers inside its stated minutes, one of which was
# itself ticked. `offer(i)` is spaced ten minutes apart and counts BACKWARDS
# from NOW, so a 30-minute job at index 5 covers indices 4, 3 and 2.
BUSY_JOB = dict(offer(5, accepted=True), minutes=30.0, pay=16.05,
                perHour=26.0, id='thejob')
INSIDE = [dict(offer(4), id='in-a'),
          dict(offer(3, accepted=True), id='in-b'),   # a stack: ticked as well
          dict(offer(2), id='in-c')]
OUTSIDE = [dict(offer(0), id='after'), dict(offer(11), id='before')]
BUSY_ROWS = [BUSY_JOB] + INSIDE + OUTSIDE

# One pairing, so the section that reads the stacking record is exercised by
# something other than the layout file.
PAIR = {
    'v': 1, 'kind': 'pair', 'at': NOW - 300000, 'id': 'r0',
    'held': {'pay': 12.0, 'minutes': 30, 'dropoff': 'Oak Ln, Harrowen',
             'scanned': True, 'heldMs': 600000},
    'offer': {'pay': 9.0, 'minutes': 20, 'dropoff': 'Morvaine Rd NW, Tellmoor',
              'pickup': None},
    'stack': {'pay': 17.4, 'worst': 26.1, 'best': 34.8, 'leftMinutes': 20,
              'minMinutes': 20, 'maxMinutes': 40, 'state': 'go', 'sure': True,
              'ends': 'elsewhere', 'uncosted': False},
    # The row saying its verdict really is the one the panel showed. Every pair
    # row written before recordPairing got the driver's target off the reading
    # has this absent, and `state` on those is a constant 'go' — see UNJUDGED
    # below and saidWords() in journal.html.
    'judged': True,
}

# ...and one of those older rows, which are all still on disk. The page may not
# report its `state` as a word the panel used, because the panel did not use
# it: the verdict was computed against a target of zero, which everything
# clears. What the row CAN still be asked is the pair's own figures.
UNJUDGED = dict(PAIR, id='r1', at=NOW - 600000)
UNJUDGED.pop('judged')

# The pair whose unhedged claim the panel declined to make.
#
# `sure` has three values and the page had two branches: `sure ? 'yes, even
# sharing no road at all' : 'no — the worst end is below finishing alone'`.
# Null is WITHHELD — the offer card printed no chargeable distance, so the
# pair's rate is a ceiling and `alone` is a net rate, and the two are
# different kinds of money — and it was printed as the no, which is not a
# hedge but the opposite of what was withheld. Of the (held, gross-offer)
# pairs drawable from the owner's own week, 77.4% have worst >= alone.
#
# `uncosted` is true here and on nothing else in this feed, which is what
# makes it the ceiling case rather than a second copy of PAIR.
WITHHELD = dict(PAIR, id='r2', at=NOW - 900000,
                stack=dict(PAIR['stack'], sure=None, uncosted=True))
# ...and the one that really is a no, which is how the branch above is told
# apart from a page that simply stopped answering. Costed on both sides, so
# nothing about it is a ceiling.
SAID_NO = dict(PAIR, id='r3', at=NOW - 1200000,
               stack=dict(PAIR['stack'], sure=False, worst=9.0, state='no'))

# A pair row written after the pair line lost its colour. The panel stopped
# drawing `stack.state` because it painted "take both" green under a PASS
# headline, 45 times in the real week, off money the held job had already
# earned — and recordPairing still writes it, so the row keeps its shape. This
# is that exact case: the arithmetic says 'go', the headline the driver saw
# said PASS, and the row says which of the two was on the glass.
GREEN_UNDER_PASS = dict(PAIR, id='r5', at=NOW - 1500000,
                        said='no', stackShown=False)
# ...and one from a scanner that did not send the verdict with the offer, so
# the headline it drew was not kept. Its arithmetic is 'go' as well, and must
# not stand in for the missing verdict.
NO_STATE_SENT = dict(PAIR, id='r6', at=NOW - 1800000,
                     said=None, stackShown=False)
# ...and one where the pair line had no range to show while the headline
# answered. "no answer" on that row would contradict its own "Called it".
NO_RANGE = dict(PAIR, id='r7', at=NOW - 2100000, stack=None,
                said='go', stackShown=False)
# ...and one judged with TWO orders already in the car (carrying two on): its
# range is the card against the first order alone, so it is listed and not
# graded. Its headline said 'go', which a tally that counted it would show.
TWO_HELD = dict(PAIR, id='r9', at=NOW - 2400000, said='go', stackShown=False,
                heldAlso=[{'pay': 28.08, 'minutes': 55, 'dropoff': None, 'scanned': False,
                           'heldMs': 600000}], heldCount=2)
# ...and one written since Stage 6, whose range is against BOTH orders and
# says so in `stack.over`. Still not graded (journal.html, showPairs); what
# changes is what the page says it was weighed against.
TWO_HELD_BOTH = dict(TWO_HELD, id='r10', at=NOW - 2700000,
                     stack=dict(PAIR['stack'], over=2))

# Dots and rankings. The newest row was judged at a lower target than the
# rest, so re-judging a row against "today's" target would colour it
# differently from the verdict it records; and the misread every real journal
# carries — $1,184 for twenty minutes — led every ranking until rankings
# learned to leave set-aside rows at the bottom.
DOTS = [offer(101, pay=12.0, state='go'),              # $30/hr at 25
        offer(102, pay=8.0, state='no'),               # $18/hr: PASS at 25, ACCEPT at 18
        offer(103, pay=9.0, state='warn'),             # $21/hr
        offer(104, pay=1184.0, state='go', suspect=True),
        offer(100, pay=12.0, state='go')]              # newest, target 18
# Last in the feed and a minute old: the page takes its target from the
# most recent row that is not in the future, in feed order.
DOTS[-1]['at'] = DOTS[-1]['firstAt'] = NOW - 60000
DOTS[-1]['target'] = 18

# Runs of scanning: twelve stretches three hours apart, three cards five
# minutes apart in each, and three such stretches for the small case. The
# chart shows the latest eight and offers the rest, and the way it says so
# has to be read back rather than assumed.
def _runs(count):
    rows = []
    for k in range(count):
        for j in range(3):
            r = offer(200 + k * 3 + j, pay=9.0 + k, state='go')
            r['at'] = r['firstAt'] = NOW - (k * 3 * 3600000 + (2 - j) * 300000)
            rows.append(r)
    return rows


RUNS = _runs(12)
FEW_RUNS = _runs(3)

# Two writers, one file. The rig seeds a new config at $0.30/mi and subtracts
# it; the keypad and the phone's own scanner default to zero and subtract
# nothing. Both post through /api/journal/ingest into the same journal, so a
# window can hold four net rates and three gross ones — and the page used to
# describe all seven with whichever kind happened to be newest.
#
# The rows here are built so the two piles cannot be told apart by their pay:
# every one is $10.00 over twenty minutes. Only the subtraction differs, which
# is what makes a median over the seven a median over two different quantities.
MIXED_COST = ([offer(i, cost=1.80, per_mile=0.30, state='go') for i in range(4)]
              + [offer(4 + i, cost=0.0, per_mile=0.0, state='go')
                 for i in range(3)])

# ...and the shape that made the sentence count the rows it had just excluded.
#
# Four counted rows, every one of them net at $0.30/mi, and two SET ASIDE rows
# off the keypad at nothing. The note directly above this one says those two
# are "left out of the figures above" — and this one was handed the whole
# window rather than the counted part, so it described four net rates as "4 of
# these 6 ... so the figures above mix what offers paid before the car with
# what they paid after it". The figures above mix nothing: they are four net
# rates. The denominator was wrong by the set-aside count on every window that
# had one (26 of 1,166 on the owner's own week), and here the conclusion is
# wrong too, which is what makes this the fixture rather than MIXED_COST.
ASIDE_COST = ([offer(i, cost=1.80, per_mile=0.30, state='go') for i in range(4)]
              + [offer(4 + i, cost=0.0, per_mile=0.0, state='go', suspect=True)
                 for i in range(2)])

# Rides, shop orders, and the cards that said neither.
#
# The three bars are meant to split on what the CARD called itself. The rule
# shipped was `r.shop ? Shop : r.legs >= 2 ? Rides
#                    : (typeof r.shop === 'boolean' || r.items) ? Shop
#                    : Not stated`, and its `typeof` clause is unreachable —
# it needs r.shop falsy AND a boolean, i.e. exactly `false`, which no writer
# can produce (measured over the owner's week: 1,133 rows with no shop field,
# 33 with a truthy one, none with a false one). So what actually decided it
# was `r.items`: a fact about the OCR, and the one thing the comment above the
# chart says it is not splitting on. rate()'s own comment records DoorDash
# printing "4 items" on a restaurant pickup nobody shops for.
#
# Measured on the replayed week: the shipped rule gave Shop 49 rows at a
# median of $12.42, 26 of them — 53% of the bar — single-leg cards never
# called shop orders. On the chip alone it is 23 rows at $11.05.
#
# Here: two real shop cards at $24/hr, two two-leg rides at $36/hr, and two
# single-leg cards carrying an item count and no chip, at $60/hr. The rates
# are far enough apart that a bar holding the wrong pile cannot land on the
# right median.
KINDS = [
    offer(0, pay=10.0, state='go', shop=True, items=12, legs=1),
    offer(1, pay=10.0, state='go', shop=True, items=8, legs=1),
    offer(2, pay=14.0, state='go', legs=2),
    offer(3, pay=14.0, state='go', legs=2),
    offer(4, pay=22.0, state='go', items=4, legs=1),
    offer(5, pay=22.0, state='go', items=4, legs=1),
]

# Cards that named where they went, which is what the map sheet is for.
#
# Three shapes, and the page has to tell them apart. A job with both ends. A
# job the card only named one end of — Uber prints "Customer dropoff" and no
# address until you accept, which is most of this driver's traffic. And a job
# whose dropoff the geocoder cannot place at all, which is what a badly
# misread street looks like from here.
#
# The first two carry a GPS fix the gate passed (gpsOk, as a row written since
# the gate carries it: MV.fixOf refuses an unjudged fix), so their lookups get
# boxed around where the car actually was; the third deliberately does not, so the case of a place
# with no anchor is on the page too.
MAPPED = [
    dict(offer(0, state='go', pickup='Morvaine Rd NW, Tellmoor',
               dropoff='Oak Ln, Harrowen'), lat=34.02, lon=-44.61, gpsOk=True),
    dict(offer(1, state='warn', pickup='Morvaine Rd NW, Tellmoor'),
         lat=34.02, lon=-44.61, gpsOk=True),
    offer(2, state='no', pickup='Morvaine Rd NW, Tellmoor',
          dropoff='Zzqx Nowhere Blvd'),
    # A card that printed "Customer dropoff" and no address, whose destination
    # the driver revealed on their phone and had the rig read. The only reason
    # this row has an end at all.
    dict(offer(3, state='go', pickup='Morvaine Rd NW, Tellmoor',
               dropoff='Oak Ln, Harrowen', scanned=True),
         lat=34.02, lon=-44.61, gpsOk=True),
    # The same two ends, three miles apart on the card and four and a half on
    # the map — which the sheet used to answer with "one of these pins is
    # wrong". This reading is `suspect`: the rig is not standing behind its own
    # figures, so three miles is not a distance a straight line can be measured
    # against, and losing that comparison says nothing about either pin.
    dict(offer(4, state='no', pickup='Morvaine Rd NW, Tellmoor',
               dropoff='Oak Ln, Harrowen', suspect=True),
         miles=3.0),
]

# The four answers /api/journal can give. Every field here is one the server
# actually sends — see the send() call in the /api/journal branch.
# A market the advice answers, whose line moves as the recording is cut a
# different way.
#
# `stable` is not "the line did not move" — it allows the recommended figure to
# wander by UNSTABLE_SPREAD across the six thresholds, which is $6. This one
# uses the whole allowance: $24 at the two shortest cuts and $30 at the other
# four. The page printed "The same line comes out however the recording is
# split into runs, which is why it is worth acting on" over exactly that, in
# the sentence that tells the driver why to trust the number.
#
# Built from a fixed LCG rather than by hand because the case needs a hundred
# offers with enough variety to move the plateau, and a hundred rows written
# out would be a wall nobody could check. What matters is that the numbers do
# not change between runs and that the market really does land in this state —
# which the checks below assert rather than assume.
def wobbly(seed=73, n=120, step=8.0):
    rows, s = [], seed
    for i in range(n):
        s = (s * 1103515245 + 12345) % 2147483648
        r = s / 2147483648.0
        mins = 10 + int(r * 30)
        pay = 4 + int(r * r * 4000) / 100.0
        at = NOW + int((i * step + r * step * 2) * 60000)
        rows.append({'id': 'w%d' % i, 'at': at, 'firstAt': at,
                     'pay': pay, 'minutes': float(mins), 'miles': 6.0,
                     'perHour': round(pay / (mins / 60.0), 2),
                     'grossPerHour': round(pay / (mins / 60.0), 2),
                     'cost': 0.0, 'costPerMile': 0.0, 'target': 25, 'band': 15,
                     'legs': 2, 'whole': True})
    return rows


WOBBLY = wobbly()

# The same market, with some of it ticked — which is the state every figure
# about the CLOCK depends on and WOBBLY cannot reach, because nothing in it is
# taken. Two different things are being checked here and they need two feeds:
# without a tick the page must refuse to say how much of the time the car was
# empty (it used to announce "100% of the time it was on, the car was empty"
# over a driver who had simply never pressed ✓), and with ticks it must say it
# and say how far it could be wrong.
#
# Ticked on the good offers only — every sixth, taken when it clears $40 —
# because that is what makes the line KEPT differ from the line SET, which is
# the comparison the paragraph exists to draw. A fixture that ticked at random
# would have the two land on top of each other and the check would pass on a
# page that printed either.
TICKED = [dict(r) for r in wobbly(seed=91)]
for _i, _r in enumerate(TICKED):
    _r['id'] = 't%d' % _i
    if _r['perHour'] >= 40 and _i % 2 == 0:
        _r['accepted'] = True
    # ...and the panel's verdicts set so that every card it cleared is one
    # that was ticked. That is the one state in which the line kept and the
    # empty clock stand on the ticks alone and are printed as figures rather
    # than ranges — see STRENGTH below for the other two — and it is the state
    # the checks on this feed read. Left without a verdict, each of these rows
    # counts as one the panel may have cleared, and the page prints ranges.
    _r['state'] = 'go' if _r.get('accepted') else 'no'
    # ...and a silence in the middle of it, which is the state the caveat under
    # the idle figure exists for. A stretch longer than the break that no
    # ticked trip accounts for is either a break or a trip nobody ticked, and
    # from the journal those are the same thing — so the figure is a CEILING on
    # idleness and the page has to say so. Without a gap here the fixture has
    # no silences, takes the other branch ("not a ceiling — it is the figure"),
    # and the sentence that matters is never drawn.
    if _i >= 60:
        _r['at'] += 95 * 60000
        _r['firstAt'] = _r['at']


# One market at three tick counts — 0, 31 and 222 — which is the owner's real
# week in shape: 31 ticks, all on the best-paying cards the panel cleared, out
# of 222 it cleared. The line kept and the empty clock rest on the ticks alone,
# and a card passed on is the same row as a job taken and never ticked, so at
# 31 the page cannot tell $30.20 from $24.90 or 48% empty from 11% — and it
# printed the first of each as the answer, with the first telling the driver
# they were too picky and the second, by the page's own rule, saying the
# opposite. What must move across the three is how STRONGLY each is claimed:
# nothing at 0, a range with the instruction withheld at 31, the figure and
# its instruction at 222, when every card the panel cleared is ticked and the
# two ends of the range are the same rows.
#
# 120 ACCEPT cards from $25 to $45 an hour, 102 CLOSE CALL from $21.30 to
# $24.90 and 300 PASS, in a fixed shuffle across four runs. The 31 ticked are
# the 31 best ACCEPT cards: a median of $42.34, well above $25. All 222
# cleared, the median is $26.42 — within $2 of $25, the other sentence. And
# the driver took SOME of the 191 unticked, so at 31 the line kept can be any
# median from $22.39 (the ticks and the 32 cheapest, the third sentence) to
# $42.34 (the ticks alone).
def strength(ticks, agreeing=False):
    rows, s = [], 29
    kinds = ['go'] * 120 + ['warn'] * 102 + ['no'] * 300
    order = []
    for i in range(len(kinds)):
        s = (s * 1103515245 + 12345) % 2147483648
        order.append((s, i))
    kinds = [kinds[i] for _, i in sorted(order)]
    seen = {'go': 0, 'warn': 0, 'no': 0}
    at = NOW
    for i, k in enumerate(kinds):
        s = (s * 1103515245 + 12345) % 2147483648
        r = s / 2147483648.0
        j = seen[k]
        seen[k] += 1
        ph = (25 + 20 * j / 120.0 if k == 'go'
              else 21.3 + 3.6 * j / 102.0 if k == 'warn'
              else 8 + 13 * j / 300.0)
        mins = 10 + int(r * 30)
        pay = round(ph * mins / 60.0, 2)
        at += int((60 + r * 120) * 1000)
        if i and i % 130 == 0:
            at += 2 * 3600000
        rows.append({'id': 'k%d' % i, 'at': at, 'firstAt': at, 'pay': pay,
                     'minutes': float(mins), 'miles': 6.0,
                     'perHour': round(pay / (mins / 60.0), 2),
                     'grossPerHour': round(pay / (mins / 60.0), 2),
                     'cost': 0.0, 'costPerMile': 0.0, 'target': 25, 'band': 15,
                     'legs': 2, 'whole': True,
                     'state': 'no' if agreeing and k == 'warn' else k})
    cleared = [r for r in rows if r['state'] in ('go', 'warn')]
    for r in (sorted(cleared, key=lambda r: -r['perHour'])[:ticks]
              if ticks < len(cleared) else cleared):
        r['accepted'] = True
    return rows


STRENGTH = {n: strength(n) for n in (0, 31, 222)}
# ...and 31 ticks on a market where the panel cleared only the ACCEPT cards,
# so the 89 unticked ACCEPT cards are all there is to mix in: the lowest
# median any mix gives is $30.16 (the ticks and the 32 cheapest) and the
# highest the ticks alone, $42.34 — all of it well above $25. The range is
# still a range, but every point of it gives the same instruction, and
# withholding it there would be refusing an answer the record does support.
AGREEING = strength(31, agreeing=True)


# Close the shift: one day with every kind of card the review has to tell
# apart, the day before it, and a row from a clock far ahead. NOW is 17:13 in
# New York, so q7 to q1 are 16:03 to 17:03 on one driver's day and p1, thirty
# hours back, is the day before. What it must ask about is q1, q2 and q7 —
# newest first — and nothing else:
#
#   q3 ticked and q4 passed      answered already; counted, not asked
#   q5 a PASS card               the panel cleared nothing
#   q8 a PASS card, ticked       not asked either, and still a tick: the line's
#                                "N ticked" is the day header's "✓ N", 2 here,
#                                where the cleared cards alone carry 1
#   q6 an ACCEPT card set aside  not a reading anything counts
#   q7 no verdict on record      asked, and named as such
#   p1 the day before            another day of the log, a step back
#   qz stamped in 2096           not "the newest day": a clock that is wrong
#                                must not choose which shift is being closed,
#                                nor be a day the section can step to
#
# `__fold` makes the stub fold each mark into the feed as the server would, so
# what the page shows after a press is what it would show for real.
def asked(name, minutes_ago, **kw):
    row = offer(0, **kw)
    at = NOW - minutes_ago * 60000
    row.update(id=name, at=at, firstAt=at)
    return row


REVIEW = [
    asked('p1', 30 * 60, state='go', pickup='Yesterday Grill'),
    asked('q7', 70, pay=9.0, pickup='Old Row Diner'),
    asked('q6', 60, state='go', suspect=True),
    asked('q5', 50, state='no'),
    asked('q8', 45, pay=13.0, state='no', accepted=True),
    asked('q4', 40, state='go', accepted=False),
    asked('q3', 30, state='go', accepted=True),
    asked('q2', 20, pay=11.0, state='warn', pickup='Waffle House, Vosk Pkwy'),
    asked('q1', 10, pay=14.0, minutes=25.0, state='go', pickup='Zaxbys, Belvan Rd'),
    dict(asked('qz', 0, state='go'), at=4000000000000, firstAt=4000000000000),
]


FEEDS = {
    'a line that moves': {
        'count': len(WOBBLY), 'total': len(WOBBLY), 'truncated': False,
        'days': 30, 'hidden': 0,
        'watched': {'saw': len(WOBBLY), 'kept': len(WOBBLY)},
        'unreadable': None, 'pairs': [], 'offers': WOBBLY},
    'busy': {'count': len(BUSY_ROWS), 'total': len(BUSY_ROWS), 'truncated': False,
             'days': 7, 'hidden': 0, 'watched': {'saw': 6, 'kept': 6},
             'unreadable': None, 'pairs': [], 'offers': BUSY_ROWS},
    'took six': {'count': 12, 'total': 12, 'truncated': False, 'days': 7,
                 'hidden': 0, 'watched': {'saw': 14, 'kept': 12},
                 'unreadable': None, 'pairs': [PAIR, UNJUDGED], 'offers': TOOK_SIX},
    # [offers tick] The owner's decision of 19 Oct 2026: the ✓ on a recent card
    # puts its order in the car (server.js offersTickHolds). The orders in the
    # car come off /api/status, answered here from `__status`: r3 is in the
    # car, as the server names it (`<id>@<acceptedAt>`), and nothing else is.
    'in the car': {'count': 12, 'total': 12, 'truncated': False, 'days': 7,
                   'hidden': 0, 'watched': {'saw': 12, 'kept': 12},
                   'unreadable': None, 'pairs': [], 'offers': TOOK_SIX,
                   '__status': {'holding': {'holdId': 'r3@%d' % (NOW - 3 * 600000),
                                            'pay': 12.5, 'app': 'uber',
                                            'dropoff': '4821 Kestrel Dr, Harrowen, GA 90664',
                                            'endPinned': True, 'endBy': 'server',
                                            'drops': [{'line': 'a'}, {'line': 'b'}]},
                                'scanner': {'enabled': True}}},
    # The three answers `sure` has, in one window. Its own feed rather than
    # more rows on 'took six', whose tally of what the panel said is asserted
    # row by row and would be measuring two things at once.
    'stack claim': {'count': 12, 'total': 12, 'truncated': False, 'days': 7,
                    'hidden': 0, 'watched': {'saw': 12, 'kept': 12},
                    'unreadable': None,
                    'pairs': [PAIR, WITHHELD, SAID_NO], 'offers': TOOK_SIX},
    # Rows written since the pair line lost its colour. Their own feed, for
    # the same reason as the one above: 'took six' asserts its tally row by
    # row.
    'pair era': {'count': 12, 'total': 12, 'truncated': False, 'days': 7,
                 'hidden': 0, 'watched': {'saw': 12, 'kept': 12},
                 'unreadable': None,
                 'pairs': [GREEN_UNDER_PASS, NO_STATE_SENT, NO_RANGE],
                 'offers': TOOK_SIX},
    # ...and the same three with one judged with two orders in the car.
    'pair two held': {'count': 12, 'total': 12, 'truncated': False, 'days': 7,
                      'hidden': 0, 'watched': {'saw': 12, 'kept': 12},
                      'unreadable': None,
                      'pairs': [GREEN_UNDER_PASS, NO_STATE_SENT, NO_RANGE, TWO_HELD],
                      'offers': TOOK_SIX},
    # ...the same with one written since Stage 6 in its place, and with both.
    'pair two held both': {'count': 12, 'total': 12, 'truncated': False, 'days': 7,
                           'hidden': 0, 'watched': {'saw': 12, 'kept': 12},
                           'unreadable': None,
                           'pairs': [GREEN_UNDER_PASS, NO_STATE_SENT, NO_RANGE,
                                     TWO_HELD_BOTH],
                           'offers': TOOK_SIX},
    'pair two held mixed': {'count': 12, 'total': 12, 'truncated': False, 'days': 7,
                            'hidden': 0, 'watched': {'saw': 12, 'kept': 12},
                            'unreadable': None,
                            'pairs': [GREEN_UNDER_PASS, NO_STATE_SENT, NO_RANGE,
                                      TWO_HELD, TWO_HELD_BOTH],
                            'offers': TOOK_SIX},
    'verdicts': {'count': len(VERDICTS), 'total': len(VERDICTS),
                 'truncated': False, 'days': 7, 'hidden': 1,
                 'watched': {'saw': 8, 'kept': 8},
                 'unreadable': None, 'pairs': [], 'offers': VERDICTS},
    # A window with rows and nothing countable in it: three misreads. The
    # page takes its "nothing usable" path here, which used to build its own
    # list and ignore the chips, the order and the search box.
    'all aside': {'count': 3, 'total': 3, 'truncated': False, 'days': 7,
                  'hidden': 0, 'watched': {'saw': 3, 'kept': 3},
                  'unreadable': None, 'pairs': [],
                  'offers': [offer(0, pay=1030.0, state='no', suspect=True),
                             offer(1, accepted=True, pay=1184.0, suspect=True),
                             offer(2, pay=1251.0, state='no', suspect=True)]},
    # A row the panel refused because the card showed a leg it could not time.
    # Every figure in it is one the card printed, so nothing about its SIZE is
    # wrong — which is exactly why it may not borrow the sentences written for
    # rows whose figures are out of range, nor the one about a crop that
    # clipped the card. Beside it, an ordinary row, so a page that explained
    # everything this way would be caught too.
    'leg': {'count': 2, 'total': 2, 'truncated': False, 'days': 7, 'hidden': 0,
            'watched': {'saw': 2, 'kept': 2},
            'unreadable': None, 'pairs': [],
            'offers': [dict(offer(0, pay=18.40, minutes=5.0, state='doubt',
                                  suspect=True), doubt='leg', untimedMiles=7.8,
                            whole=False, miles=2.1, perHour=213.24,
                            grossPerHour=220.8),
                       offer(1, pay=10.0, minutes=20.0, state='no')]},
    'dots': {'count': len(DOTS), 'total': len(DOTS), 'truncated': False,
             'days': 7, 'hidden': 0, 'watched': {'saw': 5, 'kept': 5},
             'unreadable': None, 'pairs': [], 'offers': DOTS},
    'runs': {'count': len(RUNS), 'total': len(RUNS), 'truncated': False,
             'days': 7, 'hidden': 0, 'watched': {'saw': 36, 'kept': 36},
             'unreadable': None, 'pairs': [], 'offers': RUNS},
    'few runs': {'count': len(FEW_RUNS), 'total': len(FEW_RUNS), 'truncated': False,
                 'days': 7, 'hidden': 0, 'watched': {'saw': 9, 'kept': 9},
                 'unreadable': None, 'pairs': [], 'offers': FEW_RUNS},
    'mapped': {'count': len(MAPPED), 'total': len(MAPPED), 'truncated': False,
               'days': 7, 'hidden': 0, 'watched': {'saw': 4, 'kept': 4},
               'unreadable': None, 'pairs': [], 'offers': MAPPED},
    'a line with ticks': {'count': len(TICKED), 'total': len(TICKED),
                          'truncated': False, 'days': 7, 'hidden': 0,
                          'watched': {'saw': len(TICKED), 'kept': len(TICKED)},
                          'unreadable': None, 'pairs': [], 'offers': TICKED},
    # See STRENGTH.
    **{'strength %d' % n: {'count': len(rows), 'total': len(rows),
                           'truncated': False, 'days': 7, 'hidden': 0,
                           'watched': {'saw': len(rows), 'kept': len(rows)},
                           'unreadable': None, 'pairs': [], 'offers': rows}
       for n, rows in STRENGTH.items()},
    'close the shift': {'count': len(REVIEW), 'total': len(REVIEW),
                        'truncated': False, 'days': 7, 'hidden': 0,
                        'watched': {'saw': len(REVIEW), 'kept': len(REVIEW)},
                        'unreadable': None, 'pairs': [], 'offers': REVIEW,
                        '__fold': True},
    'strength 31 agreeing': {'count': len(AGREEING), 'total': len(AGREEING),
                             'truncated': False, 'days': 7, 'hidden': 0,
                             'watched': {'saw': len(AGREEING), 'kept': len(AGREEING)},
                             'unreadable': None, 'pairs': [], 'offers': AGREEING},
    'mixed cost': {'count': len(MIXED_COST), 'total': len(MIXED_COST),
                   'truncated': False, 'days': 7, 'hidden': 0,
                   'watched': {'saw': 7, 'kept': 7},
                   'unreadable': None, 'pairs': [], 'offers': MIXED_COST},
    'kinds': {'count': len(KINDS), 'total': len(KINDS), 'truncated': False,
              'days': 7, 'hidden': 0, 'watched': {'saw': 6, 'kept': 6},
              'unreadable': None, 'pairs': [], 'offers': KINDS},
    'aside cost': {'count': len(ASIDE_COST), 'total': len(ASIDE_COST),
                   'truncated': False, 'days': 7, 'hidden': 0,
                   'watched': {'saw': 6, 'kept': 6},
                   'unreadable': None, 'pairs': [], 'offers': ASIDE_COST},
    # A window whose last row is stamped past the end of time.
    #
    # `new Date(1e20).getHours()` is NaN, `Math.floor(NaN / 3)` is NaN, and
    # indexing an eight-element array with NaN gives undefined — so the push
    # threw INSIDE the by-time-of-day pass and the three charts drawn after it
    # never ran either, on a page that had already painted its figures and so
    # looked as though it had worked. This is not a shape invented for a test:
    # CLOCK_BELIEVABLE_UNTIL exists in server.js because a row arrived stamped
    # 1e20, and the server filters the LOW end of the believable range (a Pi
    # with no RTC boots in 1970) and lets the high end through to the page.
    'no clock': {'count': len(NO_CLOCK), 'total': len(NO_CLOCK),
                 'truncated': False, 'days': 7, 'hidden': 0,
                 'watched': {'saw': len(NO_CLOCK), 'kept': len(NO_CLOCK)},
                 'unreadable': None, 'pairs': [], 'offers': NO_CLOCK},
    'cost sweep': {'count': len(COST_SWEEP), 'total': len(COST_SWEEP),
                   'truncated': False, 'days': 7, 'hidden': 0,
                   'watched': {'saw': len(COST_SWEEP), 'kept': len(COST_SWEEP)},
                   'unreadable': None, 'pairs': [], 'offers': COST_SWEEP},
    'weeks': {'count': len(WEEKS), 'total': len(WEEKS), 'truncated': False,
              'days': 30, 'hidden': 0, 'watched': {'saw': 21, 'kept': 21},
              'unreadable': None, 'pairs': [], 'offers': WEEKS},
    'weeks no clock': {'count': len(WEEKS_NO_CLOCK), 'total': len(WEEKS_NO_CLOCK),
                       'truncated': False, 'days': 30, 'hidden': 0,
                       'watched': {'saw': 22, 'kept': 22},
                       'unreadable': None, 'pairs': [],
                       'offers': WEEKS_NO_CLOCK},
    'searchable': {'count': len(SEARCHABLE), 'total': len(SEARCHABLE),
                   'truncated': False, 'days': 7, 'hidden': 0,
                   'watched': {'saw': 8, 'kept': 8},
                   # Two rows the rig read before its clock was set. They are
                   # in no window and the page has to say so.
                   'beforeClock': 2,
                   # ...and three lines that will not parse at all, which is a
                   # different and worse thing: those offers are not somewhere
                   # else in the file, they are gone, and no backup gets them
                   # back. The page has to tell the two apart.
                   'torn': 3,
                   'unreadable': None, 'pairs': [], 'offers': SEARCHABLE},
    'unreadable': {'count': 0, 'total': 0, 'truncated': False, 'days': 7,
                   'hidden': 0, 'watched': {'saw': 0, 'kept': 0},
                   'unreadable': 'EACCES', 'pairs': [], 'offers': []},
    'all hidden': {'count': 0, 'total': 0, 'truncated': False, 'days': 7,
                   'hidden': 4, 'watched': {'saw': 4, 'kept': 4},
                   'unreadable': None, 'pairs': [], 'offers': []},
    'genuinely empty': {'count': 0, 'total': 0, 'truncated': False, 'days': 7,
                        'hidden': 0, 'watched': {'saw': 0, 'kept': 0},
                        'unreadable': None, 'pairs': [], 'offers': []},
}

# [per mile] The four tables of 24 Oct ("help me decide what $/mi I should
# accept"), as server.js answers them (rpi/test_server.py checks the
# arithmetic; this checks what the page makes of it). Invented figures: Uber
# with a spread overall and under 4 mi, too few at 8-12 mi and at 9pm-12;
# DoorDash too few anywhere; DoorDash re-figured, Uber short of orders.
_PPM_NONE = {'p25': None, 'p50': None, 'p75': None, 'p90': None}
FEEDS['per mile'] = dict(FEEDS['took six'], perMileSeen={
    'min': 8, 'n': 23, 'apps': [
        {'app': 'doordash', 'all': dict(_PPM_NONE, n=5),
         'lengths': [dict(_PPM_NONE, band='4-8 mi', n=5)],
         'blocks': [dict(_PPM_NONE, block='6–9pm', n=5)]},
        {'app': 'uber', 'all': {'n': 18, 'p25': 1.1, 'p50': 1.62, 'p75': 2.05, 'p90': 2.9},
         'lengths': [{'band': 'under 4 mi', 'n': 12, 'p25': 1.5, 'p50': 2.0, 'p75': 2.5,
                      'p90': 3.1},
                     dict(_PPM_NONE, band='4-8 mi', n=0),
                     dict(_PPM_NONE, band='8-12 mi', n=6),
                     dict(_PPM_NONE, band='12+ mi', n=0)],
         'blocks': [{'block': '6–9pm', 'n': 15, 'p25': 1.2, 'p50': 1.7, 'p75': 2.1,
                     'p90': 2.8},
                    dict(_PPM_NONE, block='9pm–12', n=3)]}]},
    cardVsReal={'n': 9, 'notAtDoor': 2, 'addons': 1, 'together': 3, 'miles': None, 'apps': [
        {'app': 'doordash', 'n': 6, 'ratio': 0.9, 'ratioP25': 0.8, 'ratioP75': 1.05,
         'overMin': -3.0},
        {'app': 'uber', 'n': 3, 'ratio': 1.25, 'ratioP25': 1.1, 'ratioP75': 1.4,
         'overMin': 5.5}]},
    realByPerMile={'n': 9, 'bands': [
        {'band': 'under $1/mi', 'n': 0, 'median': None},
        {'band': '$1-1.50/mi', 'n': 2, 'median': 14.5},
        {'band': '$1.50-2/mi', 'n': 3, 'median': 21.0},
        {'band': '$2+/mi', 'n': 4, 'median': 28.75}]},
    refigured={'minRuns': 5, 'target': 25, 'apps': [
        {'app': 'doordash', 'offers': 40, 'runs': 6, 'ratio': 0.9, 'n': 38,
         'toPass': 0, 'toAccept': 4},
        {'app': 'uber', 'offers': 140, 'runs': 3, 'ratio': None, 'n': 0,
         'toPass': 0, 'toAccept': 0}]})

# [targets] The Targets box (30 Oct: "the best areas to work in and realistic
# $/hr and $/mile to target"): server.js sends the lines, worded by
# Advice.targets (rpi/test_server.py and tests/advice.test.js check them);
# the page draws them as they come, and hides the areas heading when there
# are no area lines.
_TG_LINES = {
    'rate': ['All hours: offers worth $31.00/hr or more are your top 10% (typical $15, top quarter '
             'from $22; 212 offers on 3 days); your timed takes earned a median $29/hr (n=12); offers '
             'that cleared your $25 line had a median $1.85/mi, top quarter $2.30/mi (n=40).',
             'The replay\'s best $/hr line, over all hours: $20–$24/hr (yours: $25, above it). Any line '
             'in that range earned within 5% of the best.',
             '9pm–12: not enough offers yet for percentiles (12 of 30); timed takes: 2 (5 needed for '
             'a median); 3 cleared your $25 line (8 needed for a $/mi).'],
    'areas': ['All hours (hours held): Solvane (+$2.00/hr vs the other towns in the same hours, 16% '
              'top-10% against their 9%); 3 others indistinguishable (p = 0.004, 4 towns).'],
    'notes': ['One $/hr line for all hours, not one per block.', '$/mi earned 24% less.']}
FEEDS['targets'] = dict(FEEDS['took six'], targets={'target': 25, 'lines': _TG_LINES})
FEEDS['targets no towns'] = dict(FEEDS['took six'], targets={
    'target': 25, 'lines': dict(_TG_LINES, areas=[])})
# [order record] Each order's own record (server.js orderRow; the owner, 7 Nov:
# "document as much as possible about an order ... It is helpful for records
# later"), as /api/journal hands them back (`records`, orderRecords): r1 put
# down by Drop and finished by the GPS at its door, places kept; r2 written
# with keepPlaces off. Every store, street and figure invented.
_REC_TOOK = NOW - 1 * 600000
REC_ONE = {
    'v': 1, 'kind': 'order', 'id': 'r1@%d' % _REC_TOOK, 'offer': 'r1', 'app': 'uber',
    'at': _REC_TOOK + 2000000, 'seq': _REC_TOOK + 2000000, 'how': 'drop', 'finish': 'door',
    'rule': 'Drop pressed; then the GPS finished it (door)', 'places': True,
    'card': {'pay': 12.0, 'minutes': 30, 'billedMinutes': 30, 'miles': 5.0, 'reads': 3,
             'perHour': 22.5, 'verdict': 'go', 'pickup': 'Imaginary Bistro',
             'dropoff': '742 Example Ave, Faketown'},
    'times': {'offered': _REC_TOOK - 5000, 'took': _REC_TOOK, 'pressed': _REC_TOOK + 1200000,
              'atDropoff': _REC_TOOK + 1740000, 'ended': _REC_TOOK + 1800000},
    'pickups': [{'name': 'Imaginary Bistro', 'door': '1 Nowhere Ln, Faketown',
                 'at': {'lat': 12.34567, 'lon': 45.67891}, 'pinned': 'server', 'visited': True,
                 'by': 'gps', 'arrived': _REC_TOOK + 300000, 'left': _REC_TOOK + 480000,
                 'miles': 1.2}],
    'dropoff': {'text': '742 Example Ave, Faketown', 'from': 'nav', 'cue': 'only',
                'pinned': 'server', 'asked': 'door', 'armed': True,
                'at': {'lat': 12.3, 'lon': 45.7}},
    'guess': {'line': '74 Example Av', 'from': 'dd map label', 'approx': True},
    'drive': {'miles': 4.2, 'from': 'took', 'toPickup': 1.2, 'fixes': 1500},
    'money': {'pay': 12.0, 'minutes': 30.0, 'miles': 4.2, 'perHour': 24.0, 'perMile': 2.86,
              'delivery': True},
    'with': ['r9@1'], 'snaps': ['2026-11-07_1815'], 'flags': [], 'missing': []}
REC_TWO = {
    'v': 1, 'kind': 'order', 'id': 'r2@%d' % (NOW - 2 * 600000), 'offer': 'r2', 'app': 'uber',
    'at': NOW, 'seq': NOW, 'how': 'drop', 'rule': 'Drop pressed', 'places': False,
    'card': {'pay': 10.0, 'minutes': 20, 'miles': 4.0},
    'times': {'took': NOW - 2 * 600000, 'pressed': NOW - 2 * 600000 + 900000,
              'ended': NOW - 2 * 600000 + 900000},
    'pickups': [{'visited': False}], 'dropoff': {'why': 'no dropoff'},
    'money': {'pay': 10.0, 'minutes': 15.0, 'perHour': 40.0, 'delivery': True},
    'flags': [], 'missing': ['drive: no odometer reading kept for this order']}
FEEDS['records'] = dict(FEEDS['took six'], records=[REC_TWO, REC_ONE])
# [every offer csv] The Offers tab's every-offer CSV (the owner, Nov 2026:
# "the CSV download does not seem to include the GPS data"). The twelve
# offers, two with the car's fix (one the gate refused) at the suites'
# invented open-water point, one pickup that reads as a formula; the rig's
# keepPlaces on, then off; and a range whose list was capped, so the file
# asks again with no cap.
_EO = [dict(o) for o in TOOK_SIX]
_EO[0].update(lat=12.3456789, lon=45.6, gpsOk=True, gpsErr=6.0, gpsAge=1.0, gpsMode=3)
_EO[2].update(lat=12.31, lon=45.61, gpsOk=False, gpsWhy='rough', gpsErr=129.2)
_EO[1].update(pickup='=HYPERLINK("http://example.invalid")')
FEEDS['every offer'] = dict(FEEDS['took six'], offers=_EO, keepPlaces=True)
FEEDS['every offer no places'] = dict(FEEDS['every offer'], keepPlaces=False)
FEEDS['every offer capped'] = dict(FEEDS['every offer'], total=99, truncated=True)
# [reread] The 17 Nov evening's offers, as the server's fold now hands them
# over (server.js withPay): one whose payout another reading of the same offer
# gave, one whose text held only its Boost+ amount, and an ordinary one.
_RR1 = offer(1, pay=9.09, cost=0.45)
_RR1['corrected'] = {'from': 1.68, 'to': 9.09,
                     'why': 'another reading of the same offer held its labelled headline'}
_RR2 = offer(2, pay=1.68, cost=0.45, suspect=True)
_RR2.update(corrected={'from': 1.68, 'to': None,
                       'why': 'its text held no payout under the current reader, only a part of one'},
            payUnread=True, doubt='unread', state='doubt', perHour=None, grossPerHour=None)
_RR3 = offer(3, pay=12.5)
FEEDS['reread'] = {'count': 3, 'total': 3, 'truncated': False, 'days': 7, 'hidden': 0,
                   'watched': {'saw': 3, 'kept': 3}, 'unreadable': None, 'pairs': [],
                   'offers': [_RR1, _RR2, _RR3]}

# ...and 'in the car' again in a browser whose locale writes the 24-hour clock
# (en-GB), as the owner's does: the offers page says "4:31 PM" whatever the
# locale (the owner, 2 Nov: "it would also be nice to have the 12 hr clock on
# the offers page"; journal.html clock12).
FEEDS['in the car 24h'] = FEEDS['in the car']

# The Gold card (the owner, 15 Nov 2026: Gold needs a 25% acceptance rate):
# /api/gold as the server answers it, worked out here by tools/strategy.js
# over rpi/testgold.py's invented record — four evenings of Uber cards, 19 of
# the last 100 accepted (one on the phone), the best line under 25% and a
# lower one keeping it — with Uber's own figures typed beside the rig's. The
# page asks /api/gold itself; this feed answers it (`__gold`).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testgold as _TGOLD                                     # noqa: E402
_GOLD_JS = r'''
const S = require(process.argv[1]);
const req = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const r = S.analyse(req);
console.log(JSON.stringify({ ok: true, days: 90, settings: { goal: r.gold.goal, uber: r.gold.uber, at: 1 },
                             gold: r.gold, lines: S.goldLines(r.gold, r.floors), floors: { curveOffers: 30 },
                             tesseract: false }));
'''
_gold_rows = _TGOLD.rows(NOW)
_gold_took = set(r['id'] for r in _gold_rows if r.get('kind') == 'mark' and r.get('accepted') is True)
_gold_ans = json.loads(subprocess.run(
    ['node', '-e', _GOLD_JS, os.path.join(ROOT, 'tools', 'strategy.js')],
    # The offers as the server's fold hands them over: a Took's mark as the
    # row's `accepted`.
    input=json.dumps({'offers': [dict(r, accepted=True) if r['id'] in _gold_took else r
                                 for r in _gold_rows if r.get('kind') is None],
                      'earnings': [r for r in _gold_rows if r.get('kind') == 'earning'],
                      'orders': [], 'light': True,
                      'gold': {'goal': 25, 'uber': {'requests': 100, 'accepted': 21, 'declined': 79, 'last10': 3}}}),
    capture_output=True, text=True, timeout=60).stdout)
FEEDS['gold'] = dict(FEEDS['took six'], __gold=_gold_ans)

DRIVER = r'''
const { chromium } = require('playwright');
const [base, feedsPath, queriesJson] = process.argv.slice(2);
// A file, not an argument. One argument to exec() may not exceed 131,072
// bytes (MAX_ARG_STRLEN). The fixtures were 127,286 bytes of JSON and the
// 'pair era' feed took them to 131,401: "Argument list too long", and not one
// check ran.
const FEEDS = JSON.parse(require('fs').readFileSync(feedsPath, 'utf8'));
// Typed into the page's own search box, one after another, against the feed
// built for them. The box re-renders on a 120ms timer, so each one is given
// time to land before the sentence beside it is read back.
const QUERIES = JSON.parse(queriesJson);

// The page's own fetch, replaced before its script runs. Everything above it —
// render(), the wording, the arithmetic — is the real thing off disk.
//
// Only /api/journal is answered from the fixture; anything else the page asks
// for goes to the real server, so a request this stub forgot shows up as a
// failure rather than as a page that silently rendered half.
const STUB = (feed) => `
  window.__asked = [];
  // How many times the expensive parts ran. advice.js assigns window.Advice
  // once, after this script, so an accessor here sees it land and wraps the
  // two entry points a keystroke must never reach: the replay behind the
  // advice and the busy join over the whole window.
  window.__calls = { advise: 0, busy: 0 };
  (function () {
    var held;
    Object.defineProperty(window, 'Advice', {
      configurable: true,
      get: function () { return held; },
      set: function (v) {
        held = v;
        if (v && typeof v.advise === 'function' && typeof v.busy === 'function') {
          var a = v.advise, b = v.busy;
          v.advise = function () { window.__calls.advise++; return a.apply(this, arguments); };
          v.busy = function () { window.__calls.busy++; return b.apply(this, arguments); };
        }
      }
    });
  })();
  // The public geocoder, answered here so no check ever sends a customer's
  // street to a real service, and so "was anything asked at all" can be read
  // back. Only two places have answers; everything else comes back empty,
  // which is what a misread street really gets.
  window.__geo = [];
  const PLACES = {
    'morvaine': [34.010, -44.580],
    'oak ln': [33.952, -44.549],
  };
  // Leaflet, faked before the page can fetch it from a CDN. Two jobs: prove
  // the page never blocks on a network library, and record what got drawn.
  window.__pins = []; window.__views = [];
  window.L = {
    map: function () { return {
      setView: function (c) { window.__views.push(c); return this; },
      fitBounds: function (b) { window.__views.push(b); return this; },
      invalidateSize: function () { return this; },
      removeLayer: function () { return this; } }; },
    tileLayer: function () { return { addTo: function () { return this; } }; },
    layerGroup: function () { return { addTo: function () { return this; } }; },
    circleMarker: function (ll, o) {
      var m = { ll: ll, opts: o, bindPopup: function (h) { this.popup = h; return this; },
                addTo: function () { window.__pins.push(this); return this; } };
      return m; }
  };
  // A load that fails, once, on demand. The page has two ways of showing
  // nothing — an empty window and an unreachable server — and only the first
  // of them is reachable by handing it a feed. Set this and press a range
  // button and the next /api/journal goes the way a Tailscale link does when
  // the car drives out of range.
  window.__failNext = false;
  const REAL = window.fetch;
  // The feed, held once, and handed out as a fresh copy on every load so
  // nothing the page does to its rows can reach the next answer.
  const FEED = ${JSON.stringify(feed)};
  window.fetch = function (url, opts) {
    window.__asked.push(String(url));
    if (String(url).indexOf('/api/journal') === 0) {
      if (window.__failNext) {
        window.__failNext = false;
        return Promise.reject(new TypeError('Failed to fetch'));
      }
      return Promise.resolve({
        ok: true, status: 200,
        json: () => Promise.resolve(JSON.parse(JSON.stringify(FEED))),
        text: () => Promise.resolve(JSON.stringify(FEED)),
      });
    }
    // A mark, on a feed that asks for it: answered by the REAL server — which
    // is what refuses a \`via\` it does not know — and then folded into this
    // feed the way the server folds it into the journal, the newest word on
    // the offer winning and \`null\` leaving no field. Every other feed is a
    // fixed answer and stays one. Recorded as sent, for the checks to read.
    if (FEED.__fold && String(url).indexOf('/api/offers/mark') === 0) {
      const sent = JSON.parse(opts.body);
      window.__marks = window.__marks || [];
      window.__marks.push(sent);
      return REAL.call(window, url, opts).then(function (r) {
        if (r.ok) {
          (FEED.offers || []).forEach(function (o) {
            if (o.id !== sent.id) return;
            if (sent.accepted === null) delete o.accepted;
            else if (typeof sent.accepted === 'boolean') o.accepted = sent.accepted;
          });
        }
        return r;
      });
    }
    // The Gold card's answer, on a feed that has one; every other feed's
    // /api/gold goes to the real server (an empty journal there).
    if (FEED.__gold && String(url).indexOf('/api/gold') === 0) {
      return Promise.resolve({ ok: true, status: 200,
        json: () => Promise.resolve(JSON.parse(JSON.stringify(FEED.__gold))) });
    }
    // The orders in the car, on a feed that names them (paintInCar).
    if (FEED.__status && String(url).indexOf('/api/status') === 0) {
      return Promise.resolve({ ok: true, status: 200,
        json: () => Promise.resolve(JSON.parse(JSON.stringify(FEED.__status))) });
    }
    if (String(url).indexOf('nominatim') !== -1) {
      const u = new URL(String(url));
      const q = decodeURIComponent(u.searchParams.get('q') || '');
      window.__geo.push({ q: q, box: u.searchParams.get('viewbox') || null,
                          at: Date.now() });
      const key = Object.keys(PLACES).find((k) => q.toLowerCase().indexOf(k) !== -1);
      const hit = key ? [{ lat: String(PLACES[key][0]), lon: String(PLACES[key][1]),
                           display_name: key + ', GA, USA', type: 'road' }] : [];
      return Promise.resolve({ ok: true, status: 200,
                               json: () => Promise.resolve(hit) });
    }
    return REAL.call(window, url, opts);
  };
`;

const TEXT = (sel) => {
  const el = document.querySelector(sel);
  if (!el) return null;
  return (el.textContent || '').replace(/\s+/g, ' ').trim();
};

(async () => {
  let browser;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try { browser = await chromium.launch(exe ? { executablePath: exe } : {}); break; }
    catch (e) {}
  }
  // Said, not thrown. The other three drivers here print this and return,
  // and the Python side needs ONE signal it can tell apart from a crash:
  // a machine with no browser learned nothing and broke nothing, while a
  // driver that threw is a fact about the page. Thrown, the two arrive
  // identically — as no parseable output — and the suite had to guess.
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }
  const out = {};
  // A step that never settles is reported as a skip naming the feed it hung
  // on, rather than as a suite that sat until the runner's timeout killed
  // it in silence.
  let stage = 'start';
  setTimeout(() => {
    console.log(JSON.stringify({ __hung: stage }));
    process.exit(2);
  }, 400000).unref();
  for (const [name, feed] of Object.entries(FEEDS)) {
    stage = name;
    // 'in the car' in UTC whatever the host's zone: there NOW (22:13 UTC)
    // puts "10:13 PM" on r0, the widest clock a row prints, and its 360px
    // fit checks ([offers tick], [in car list]) are about that row. Off UTC
    // the hour had one digit and a 1px sideways scroll went unseen.
    const ctx = await browser.newContext(Object.assign(
      { viewport: { width: 900, height: 900 } },
      name === 'in the car' || name === 'in the car 24h' ? { timezoneId: 'UTC' } : {},
      name === 'in the car 24h' ? { locale: 'en-GB' } : {}));
    const page = await ctx.newPage();
    await page.addInitScript(STUB(feed));
    // [clock formatters] Every date formatter the page builds, counted: a
    // new Intl.DateTimeFormat, and a toLocaleTimeString, which builds one
    // inside on each call. clock12 did that once per row's time.
    await page.addInitScript(() => {
      window.__fmtBuilt = 0;
      const F = Intl.DateTimeFormat;
      const W = function () { window.__fmtBuilt++; return new F(...arguments); };
      W.prototype = F.prototype;
      W.supportedLocalesOf = F.supportedLocalesOf.bind(F);
      Intl.DateTimeFormat = W;
      const T = Date.prototype.toLocaleTimeString;
      Date.prototype.toLocaleTimeString = function () { window.__fmtBuilt++; return T.apply(this, arguments); };
    });
    await page.goto(base + '/journal.html#all', { waitUntil: 'domcontentloaded' })
              .catch(() => {});
    await page.waitForTimeout(1500);
    // [lazy rows] A row's body is built the first time it opens, not with
    // the list (journal.html offerBody): as drawn, no folded row holds one.
    // Then one row opened the way a script or the browser opens it, with no
    // press: built when its 'toggle' lands, and once however often it opens.
    const lazy = name === 'took six' ? await page.evaluate(async () => {
      const rows = [].slice.call(document.querySelectorAll('#log details.offer'));
      const unopened = rows.filter((d) => !d.open && d.querySelector('dl.facts')).length;
      const d = rows.filter((x) => !x.open)[0];
      if (!d) return { rows: rows.length, unopened: unopened };
      d.open = true;
      await new Promise((r) => setTimeout(r, 60));
      const later = d.querySelectorAll('dl.facts').length;
      d.open = false;
      await new Promise((r) => setTimeout(r, 60));
      d.open = true;
      await new Promise((r) => setTimeout(r, 60));
      const again = d.querySelectorAll('dl.facts').length;
      d.open = false;
      await new Promise((r) => setTimeout(r, 60));
      return { rows: rows.length, unopened: unopened, later: later, again: again };
    }) : null;
    out[name] = await page.evaluate((sel) => {
      const text = new Function('s', 'return (' + sel + ')(s)');
      const list = (s) => [].slice.call(document.querySelectorAll(s))
        .map((e) => (e.textContent || '').replace(/\s+/g, ' ').trim());
      return {
        // First, before anything below opens a row.
        fmtBuilt: window.__fmtBuilt,
        headline: text('#headline'),
        // Every row's clock, for the 12-hour check (clock12).
        whens: list('.offer .when'),
        // The advice block. Shown for a refusal as well as an answer — a
        // refusal says what the window is short of, which is not nothing — so
        // the two are told apart by `working`, which only an answer fills in.
        advice: document.getElementById('advice').hidden ? null : {
          lead: text('#adviceLead'), working: text('#adviceWorking'),
          // What holding that line COSTS, which the lead cannot say: the wait
          // table, the line kept against the line set, and where the clock
          // went. Read as rows and paragraphs rather than as one blob, because
          // each of the three is silent in its own circumstances and a check
          // on the blob cannot tell a missing one from a short one.
          waits: [].slice.call(document.querySelectorAll('#adviceCost table.waits tbody tr'))
            .map(function (tr) {
              return { mine: tr.classList.contains('mine'),
                       cells: [].slice.call(tr.children).map(function (td) {
                         return (td.textContent || '').replace(/\s+/g, ' ').trim();
                       }) };
            }),
          cost: [].slice.call(document.querySelectorAll('#adviceCost p'))
            .map(function (n) {
              return (n.textContent || '').replace(/\s+/g, ' ').trim();
            }),
        },
        nothing: document.getElementById('nothing').hidden
          ? null : text('#nothing'),
        caveats: list('#caveats li'),
        // Where the export points. The sentence beside the row count tells
        // the driver to "use the CSV for the rest", so this link is the only
        // thing standing behind that promise.
        csv: document.getElementById('csv').getAttribute('href'),
        days: list('.day'),
        // [targets] The Targets box: null while hidden, else its three lists
        // and whether the areas heading shows; and whether it sits above the
        // list of every offer.
        targets: document.getElementById('targets').hidden ? null : {
          rate: list('#targetsRate li'), areas: list('#targetsAreas li'),
          areasHead: !document.getElementById('targetsAreasHead').hidden,
          notes: list('#targetsNotes li'),
          aboveLog: !!(document.getElementById('targets').compareDocumentPosition(
            document.getElementById('log')) & Node.DOCUMENT_POSITION_FOLLOWING) },
        // [per mile] The four tables: each heading (null while hidden), its
        // line, and its rows as their class and cells.
        perMile: ['ppm', 'err', 'ppmReal', 'refig'].reduce(function (o, id) {
          o[id] = document.getElementById(id + 'Head').hidden ? null : {
            head: text('#' + id + 'Head'), lead: text('#' + id + 'Lead'),
            rows: [].slice.call(document.querySelectorAll('#' + id + ' tbody tr'))
              .map(function (tr) {
                return { cls: tr.className, cells: [].slice.call(tr.children).map(function (td) {
                  return (td.textContent || '').replace(/\s+/g, ' ').trim();
                }) };
              }),
            items: list('#' + id + ' li') };
          return o;
        }, {}),
        pairsHead: document.getElementById('pairsHead').hidden
          ? null : text('#pairsHead'),
        pairsLead: document.getElementById('pairsLead').hidden
          ? null : text('#pairsLead'),
        // Each pairing's own detail, opened, so what the row SAYS the panel
        // called it can be read rather than only the tally above it.
        // Opened to read, then put back exactly as it was: leaving them open
        // moves everything below down the page, and the checks further on
        // measure whether things are on screen.
        pairSaid: [].slice.call(document.querySelectorAll('#pairs details'))
          .map(function (d) {
            var was = d.open;
            d.open = true;
            var said = (d.textContent || '').replace(/\s+/g, ' ').trim();
            d.open = was;
            return said;
          }),
        // ...and the verdict each row puts in colour, which is the same claim
        // as its words and has to agree with them.
        pairDots: [].slice.call(document.querySelectorAll('#pairs details'))
          .map(function (d) {
            var dot = d.querySelector('summary .dot');
            return dot ? dot.className.replace('dot', '').trim() : null;
          }),
        // What the page opens on, before anybody presses anything. The driver's
        // own words: "I mostly need to see orders I have scanned today to see
        // how the market is." It used to open on a week, which is both the
        // wrong question by default and the expensive one — a week's answer is
        // 279 KiB against 39 for a day, and every pass the page makes is over
        // the offers in the window.
        openedOn: [].slice.call(document.querySelectorAll('#ranges button'))
          .filter((b) => b.getAttribute('aria-pressed') === 'true')
          .map((b) => b.getAttribute('data-days')),
        // The first thing it ASKS for, which is the half the button cannot
        // prove: a page that shows Today pressed while fetching a week is the
        // same slow page with a tidier label.
        firstAsked: ((window.__asked || []).filter(
          (u) => String(u).indexOf('/api/journal?') === 0)[0]) || '',
        rows: document.querySelectorAll('#log details.offer').length,
        goldMini: !document.getElementById('goldMini').hidden,
        // Close the shift as it lands: absent, or the one line it folds to.
        review: document.getElementById('review').hidden ? null : text('#reviewSays'),
        asked: window.__asked.length,
        // What the panel had said about the jobs that were worked.
        tookHead: document.getElementById('tookHead').hidden
          ? null : text('#tookHead'),
        weekHead: document.getElementById('weekHead').hidden
          ? null : text('#weekHead'),
        blocksHead: document.getElementById('blocksHead').hidden
          ? null : text('#blocksHead'),
        blocks: [].slice.call(document.querySelectorAll('#blocks .block'))
          .map(function (b) {
            return { label: b.querySelector('.label').textContent.trim(),
                     n: b.querySelector('.n').textContent.trim() };
          }),
        // Drawn AFTER the time-of-day pass in the same render, which is why
        // it is read: a throw in that pass took this with it, silently.
        kinds: document.querySelectorAll('#kinds .block').length,
        // ...and what each of those bars actually holds, because "three bars
        // were drawn" says nothing about which cards went into which. The
        // Shop bar used to take any single-leg card carrying an item count,
        // which is a fact about the OCR and not about the card.
        kindBars: [].slice.call(document.querySelectorAll('#kinds .block'))
          .map(function (b) {
            return { label: b.querySelector('.label').textContent.trim(),
                     amount: b.querySelector('.amount').textContent.trim(),
                     n: b.querySelector('.n').textContent.trim() };
          }),
        // The three largest figures on the page, above the fold.
        figures: ['p25', 'p50', 'p75'].map(function (id) {
          return document.getElementById(id).textContent.trim();
        }),
        week: [].slice.call(document.querySelectorAll('#week .block'))
          .map(function (b) {
            return { label: b.querySelector('.label').textContent.trim(),
                     amount: b.querySelector('.amount').textContent.trim(),
                     n: b.querySelector('.n').textContent.trim() };
          }),
        took: [].slice.call(document.querySelectorAll('#took .block'))
          .map(function (b) {
            return { label: b.querySelector('.label').textContent.trim(),
                     amount: b.querySelector('.amount').textContent.trim(),
                     n: b.querySelector('.n').textContent.trim() };
          }),
        // What each row says about arriving during a ticked job, opened.
        // Opened by a press on its summary, as a driver opens one: a row's
        // body is built the first time it opens (journal.html offerBody),
        // and setting `open` from a script builds it only a task later.
        arrivals: [].slice.call(document.querySelectorAll('#log details.offer'))
          .map(function (d) {
            if (!d.open) d.querySelector('summary').click();
            var dt = [].slice.call(d.querySelectorAll('dt'))
              .filter(function (e) { return e.textContent.trim() === 'Arrived'; })[0];
            var tags = [].slice.call(d.querySelectorAll('summary .tag'))
              .map(function (e) { return e.textContent.trim(); });
            // What the reader read, when the row carries it. Read back as
            // textContent so a '<' the OCR produced comes back as a '<' and
            // not as the start of an element.
            var pre = d.querySelector('.cardtext pre');
            var worth = [].slice.call(d.querySelectorAll('dt'))
              .filter(function (e) { return e.textContent.trim() === 'Worth knowing'; })[0];
            return { tags: tags,
                     id: d.getAttribute('data-id'),
                     worth: worth ? worth.nextElementSibling.textContent.trim() : null,
                     // The element, not its text: an empty box and no box
                     // read identically through textContent, and the first
                     // version of the check below could not tell them apart.
                     hasCardtext: !!d.querySelector('.cardtext'),
                     cardtext: pre ? pre.textContent : null,
                     cardtextTags: pre ? pre.querySelectorAll('*').length : 0,
                     arrived: dt ? dt.nextElementSibling.textContent
                                     .replace(/\s+/g, ' ').trim() : null };
          }),
      };
    }, TEXT.toString());
    if (lazy) out[name].lazy = lazy;
    // The chips and the order, on the feed with a verdict spread. Each press
    // is read back as the rows it left, the sentence describing them, and
    // whether the day headers survived — a ranking has no days.
    if (name === 'verdicts') {
      out[name].picks = {};
      out[name].callsAtLoad = await page.evaluate(() => Object.assign({}, window.__calls));
      const peek = () => page.evaluate(() => {
        const n = document.getElementById('findNote');
        return { rows: [].slice.call(document.querySelectorAll('#log details.offer'))
                          .map((d) => d.getAttribute('data-id')),
                 note: n.hidden ? null : (n.textContent || '').replace(/\s+/g, ' ').trim(),
                 days: document.querySelectorAll('#log .day').length,
                 more: (document.getElementById('more').textContent || '').trim() };
      });
      for (const pick of ['took', 'go', 'warn', 'no', 'aside', 'busy', 'all']) {
        await page.click('#chips button[data-pick="' + pick + '"]');
        await page.waitForTimeout(250);
        out[name].picks[pick] = await peek();
      }
      for (const sort of ['perHour', 'pay', 'payPerMile', 'minutes', 'newest']) {
        await page.click('#sorts button[data-sort="' + sort + '"]');
        await page.waitForTimeout(250);
        out[name].picks['sort:' + sort] = await peek();
        // The figure a row is ranked by, where the row shows one.
        out[name].picks['sort:' + sort].ppm = await page.evaluate(() =>
          [].slice.call(document.querySelectorAll('#log details.offer .ppm'))
            .map((b) => (b.textContent || '').trim()));
      }
      // A chip and a ranking together, then a mark made inside the selection:
      // the list must stay selected and ranked through the redraw.
      await page.click('#chips button[data-pick="took"]');
      await page.click('#sorts button[data-sort="perHour"]');
      await page.waitForTimeout(250);
      out[name].picks['took+perHour'] = await peek();
      // ...and five keystrokes in the box, each past the 120ms debounce.
      for (const ch of ['1', '0', '.', '0', '0']) {
        await page.type('#find', ch);
        await page.waitForTimeout(250);
      }
      out[name].callsAfterAll = await page.evaluate(() => Object.assign({}, window.__calls));
    }
    // The colour of each row's dot against the verdict it records, and where
    // the set-aside row lands in a ranking.
    if (name === 'dots') {
      const dots = () => page.evaluate(() =>
        [].slice.call(document.querySelectorAll('#log details.offer')).map((d) => ({
          id: d.getAttribute('data-id'),
          aside: d.classList.contains('aside'),
          dot: (d.querySelector('.dot') || { className: '' }).className.replace('dot', '').trim() })));
      out[name].dots = {};
      for (const pick of ['no', 'go', 'all']) {
        await page.click('#chips button[data-pick="' + pick + '"]');
        await page.waitForTimeout(250);
        out[name].dots[pick] = await dots();
      }
      out[name].ranked = {};
      for (const sort of ['perHour', 'pay']) {
        await page.click('#sorts button[data-sort="' + sort + '"]');
        await page.waitForTimeout(250);
        out[name].ranked[sort] = (await dots()).map((d) => d.id);
      }
      out[name].findKeyboard = await page.evaluate(() =>
        document.getElementById('find').getAttribute('inputmode'));
      /* ...and what is left on screen when a range press cannot be answered.
       *
       * The commonest failure this page has: it is read over Tailscale, from a
       * machine in a car, and any range button can land while the link is
       * down. The handler clears the log, the charts, the pairings and the
       * caveats and paints "Cannot reach the scanner" — and left the three
       * $/hr figures standing above it, in the largest type on the page, with
       * nothing marking them as the previous window's answer.
       */
      stage = name + ' — a range press that fails';
      await page.evaluate(() => { window.__failNext = true; });
      await page.click('#ranges button[data-days="7"]');
      await page.waitForTimeout(600);
      out[name].afterFailedLoad = await page.evaluate(() => ({
        nothing: document.getElementById('nothing').hidden ? null
          : (document.getElementById('nothing').textContent || '')
              .replace(/\s+/g, ' ').trim(),
        headline: (document.getElementById('headline').textContent || '').trim(),
        figures: ['p25', 'p50', 'p75'].map(
          (id) => document.getElementById(id).textContent.trim()),
        rows: document.querySelectorAll('#log details.offer').length,
        goldMini: !document.getElementById('goldMini').hidden,
      }));
    }
    // [reread] Each row's payout note (server.js withPay), the set-aside
    // sentence of the one whose payout never read, and its details.
    if (name === 'reread') {
      out[name].reread = await page.evaluate(() => {
        const flat = (el) => el ? (el.textContent || '').replace(/\s+/g, ' ').trim() : '';
        const row = (id) => document.querySelector('#log details.offer[data-id="' + id + '"]');
        const got = {};
        ['r1', 'r2', 'r3'].forEach((id) => {
          const d = row(id);
          if (!d) { got[id] = null; return; }
          if (!d.open) d.querySelector('summary').click();
          got[id] = { meta: flat(d.querySelector('.meta')),
                      note: flat(d.querySelector('.meta .reread')),
                      noteTitle: (d.querySelector('.meta .reread') || { title: '' }).title || '',
                      aside: d.classList.contains('aside'), why: flat(d.querySelector('p.why')),
                      facts: flat(d.querySelector('dl.facts')) };
        });
        return got;
      });
    }
    // [order record] The block under an order's row, and the CSV the page
    // makes of the records, read back through the link itself.
    if (name === 'records' || name === 'took six') {
      out[name].records = await page.evaluate(async () => {
        const flat = (el) => el ? (el.textContent || '').replace(/\s+/g, ' ').trim() : '';
        const row = (id) => document.querySelector('#log details.offer[data-id="' + id + '"]');
        const d1 = row('r1');
        if (d1 && !d1.open) d1.querySelector('summary').click();
        const block = (d) => d && d.querySelector('dl.record');
        const a = document.getElementById('recordsCsv');
        let csv = null, bom = null;
        if (!a.hidden && a.href) {
          try { csv = await (await fetch(a.href)).text(); } catch (e) { csv = 'ERR ' + e; }
          // .text() drops a byte-order mark; the bytes keep it.
          try { bom = Array.from(new Uint8Array(await (await fetch(a.href)).arrayBuffer()).slice(0, 3)); } catch (e) { bom = null; }
        }
        return { bom: bom, head: document.getElementById('recordsHead').hidden ? null
                   : flat(document.getElementById('recordsHead')),
                 lead: flat(document.getElementById('recordsLead')),
                 one: flat(block(d1)), two: flat(block(row('r2'))), three: !!block(row('r3')),
                 csvShown: !a.hidden, download: a.getAttribute('download'), csv: csv,
                 asked: (window.__asked || []).filter((u) => u.indexOf('blob:') !== 0) };
      });
    }
    // [every offer csv] The Offers tab's every-offer file: made only on the
    // press (trends.js fetched then, not before), read back through the link.
    if (name.indexOf('every offer') === 0) {
      out[name].everyOffer = await page.evaluate(async () => {
        const flat = (el) => el ? (el.textContent || '').replace(/\s+/g, ' ').trim() : '';
        const a = document.getElementById('offersCsv');
        const before = { trends: typeof window.Trends, href: a.getAttribute('href'),
                         says: flat(document.getElementById('offersCsvSays')),
                         shown: !document.getElementById('offersCsvLine').hidden };
        a.click();
        for (let i = 0; i < 200 && !/^(blob|data):/.test(a.getAttribute('href') || ''); i++) {
          await new Promise((r) => setTimeout(r, 50));
        }
        const href = a.getAttribute('href') || '';
        let bytes = null, csv = null;
        if (/^blob:/.test(href)) {
          const buf = new Uint8Array(await (await fetch(href)).arrayBuffer());
          bytes = Array.from(buf.slice(0, 3));
          csv = new TextDecoder('utf-8').decode(buf);
        }
        return { before: before, scheme: href.split(':')[0], bytes: bytes, csv: csv,
                 download: a.getAttribute('download'), says: flat(document.getElementById('offersCsvSays')),
                 asked: (window.__asked || []).filter((u) => u.indexOf('/api/journal') === 0) };
      });
    }
    if (name === 'gold') {
      out[name].gold = await page.evaluate(() => {
        const flat = (el) => el ? (el.textContent || '').replace(/\s+/g, ' ').trim() : '';
        const card = document.getElementById('gold');
        const mini = document.getElementById('goldMini');
        return { shown: !card.hidden, rate: flat(document.getElementById('goldRate')),
                 of: flat(document.getElementById('goldOf')),
                 tiles: [].slice.call(document.querySelectorAll('#goldTiles > div')).map(
                   (d) => [].slice.call(d.children).map(flat).join(' ')),
                 lines: [].slice.call(document.querySelectorAll('#goldLines li')).map(flat),
                 fill: document.getElementById('goldFill').style.width,
                 goal: document.getElementById('goldGoal').style.left,
                 form: ['goldGoalIn', 'goldReq', 'goldAcc', 'goldDec', 'goldLast'].map(
                   (id) => document.getElementById(id).value),
                 mini: mini.hidden ? null : [].slice.call(mini.querySelectorAll('b, small, .go')).map(flat).join(' ') };
      });
    }
    if (name === 'leg') {
      out[name].detail = await page.evaluate(() => {
        const all = [].slice.call(document.querySelectorAll('#log details.offer'));
        const d = all.filter((x) => x.getAttribute('data-id') === 'r0')[0];
        if (!d) return { ids: all.map((x) => x.getAttribute('data-id')) };
        if (!d.open) d.querySelector('summary').click();
        const flat = (el) => el ? (el.textContent || '').replace(/\s+/g, ' ').trim() : '';
        return { aside: d.classList.contains('aside'),
                 why: flat(d.querySelector('.why, .aside-why, p')),
                 all: flat(d) };
      });
    }
    // The chips and the order on the nothing-usable path.
    if (name === 'all aside') {
      const rows = () => page.evaluate(() => ({
        rows: [].slice.call(document.querySelectorAll('#log details.offer'))
                 .map((d) => d.getAttribute('data-id')),
        days: document.querySelectorAll('#log .day').length,
        note: document.getElementById('findNote').hidden ? null
          : (document.getElementById('findNote').textContent || '').replace(/\s+/g, ' ').trim() }));
      out[name].asIs = await rows();
      await page.click('#chips button[data-pick="took"]');
      await page.waitForTimeout(250);
      out[name].tookChip = await rows();
      await page.click('#chips button[data-pick="all"]');
      await page.click('#sorts button[data-sort="pay"]');
      await page.waitForTimeout(250);
      out[name].byPay = await rows();
    }
    // The runs chart: what it shows, what its button says, and what a press
    // does. Every row is read back as its label and amount so the folded
    // eight can be held against the tail of the twelve.
    if (name === 'runs' || name === 'few runs') {
      const runsNow = () => page.evaluate(() => {
        const b = document.getElementById('runsAll');
        return { head: document.getElementById('runsHead').hidden
                   ? null : (document.getElementById('runsHead').textContent || '').replace(/\s+/g, ' ').trim(),
                 rows: [].slice.call(document.querySelectorAll('#runs .block')).map((e) =>
                   (e.querySelector('.label').textContent + ' ' + e.querySelector('.amount').textContent)
                     .replace(/\s+/g, ' ').trim()),
                 button: b.hidden ? null : (b.textContent || '').trim(),
                 pressed: b.getAttribute('aria-pressed'),
                 height: b.hidden ? 0 : b.getBoundingClientRect().height };
      });
      out[name].runs = { folded: await runsNow() };
      if (out[name].runs.folded.button) {
        await page.click('#runsAll');
        await page.waitForTimeout(250);
        out[name].runs.opened = await runsNow();
        await page.click('#runsAll');
        await page.waitForTimeout(250);
        out[name].runs.refolded = await runsNow();
      }
    }
    /* --- the map sheet ---------------------------------------------------
     *
     * The driver's complaint was that every map control opened a tab and left
     * the log behind. These now open a sheet over the bottom of this page, so
     * what is checked is: nothing is looked up until one is pressed, pressing
     * one draws the right pins, and the page is still the page underneath.
     *
     * Leaflet is faked in the stub above rather than fetched, which also
     * proves the page does not sit waiting on a CDN before it will show
     * anything. */
    if (name === 'mapped') {
      const sheet = () => ({
        open: !document.getElementById('sheet').hidden,
        where: (document.getElementById('sheetWhere').textContent || '').trim(),
        note: (document.getElementById('sheetNote').textContent || '').trim(),
        out: document.getElementById('sheetOut').hidden
          ? null : document.getElementById('sheetOut').getAttribute('href'),
        pins: window.__pins.length,
        asked: window.__geo.map((g) => g.q),
        boxes: window.__geo.map((g) => !!g.box),
      });
      // Open every row, so the controls inside them can be pressed: by a
      // press on each summary, which builds the row's body as it opens.
      await page.evaluate(() => {
        document.querySelectorAll('#log details.offer').forEach((d) => {
          if (!d.open) d.querySelector('summary').click();
        });
      });
      await page.waitForTimeout(200);
      out[name].beforeAny = await page.evaluate(sheet);
      out[name].said = await page.evaluate(() =>
        [].slice.call(document.querySelectorAll('#log details.offer'))
          .map((d) => d.getAttribute('data-id') + ': '
                    + (d.textContent || '').replace(/\s+/g, ' ').trim()));
      out[name].controls = await page.evaluate(() =>
        [].slice.call(document.querySelectorAll('#log button[data-map]'))
          .map((b) => b.getAttribute('data-map') + '/' + b.getAttribute('data-end')
                    + ':' + (b.textContent || '').trim()));
      // Picked by the row it belongs to rather than by its place in the list,
      // so a change to the sort order cannot quietly point these checks at a
      // different job than the one they describe.
      const tap = (id, end) => page.evaluate((a) => {
        const b = document.querySelector('#log button[data-map="' + a[0]
                                         + '"][data-end="' + a[1] + '"]');
        if (b) b.click();
        return !!b;
      }, [id, end]);
      // r0 is the job that named both ends.
      stage = name + ' — map sheet';
      out[name].tapped = await tap('r0', 'both');
      // Two lookups at one a second, plus the walk's own overhead.
      await page.waitForTimeout(3600);
      out[name].route = await page.evaluate(sheet);
      // The log is still the log: a sheet that navigated away, or that ate
      // the rows underneath it, would be exactly the thing being replaced.
      out[name].stillThere = await page.evaluate(() => ({
        rows: document.querySelectorAll('#log details.offer').length,
        goldMini: !document.getElementById('goldMini').hidden,
        padded: document.body.classList.contains('sheeted'),
        url: location.pathname,
      }));
      // Pressing the same control again puts it away.
      await tap('r0', 'both');
      await page.waitForTimeout(250);
      out[name].shut = await page.evaluate(sheet);
      // ...and a dropoff nothing can place says so rather than showing an
      // empty map with no explanation. r2's dropoff has no answer anywhere.
      await tap('r2', 'dropoff');
      await page.waitForTimeout(2600);
      out[name].lost = await page.evaluate(sheet);
      // ...and the shape in between, which is the commonest of the three: one
      // end on the map and one that could not be placed. r2's pickup is real
      // and its dropoff is a street nothing has heard of. The sheet used to
      // name BOTH colours here — "Green is the pickup, amber the dropoff" —
      // over a map with one pin on it, and never said which end was missing or
      // why, while the branch for "nothing placed" splits that three ways.
      await tap('r2', 'dropoff');
      await page.waitForTimeout(250);
      // The stub's pin list accumulates across taps, so it is cleared here:
      // what this case is about is how many pins THIS draw put down.
      await page.evaluate(() => { window.__pins = []; });
      await tap('r2', 'both');
      await page.waitForTimeout(3600);
      out[name].halfPlaced = await page.evaluate(sheet);
      // ...and the pair the sheet must NOT settle. r4 names the same two ends
      // as r0, so both are already in the cache and nothing is asked again —
      // what changes is that its reading is suspect, so the card's three miles
      // is not a yardstick and the four and a half on the map is not evidence
      // against either pin.
      await tap('r2', 'both');
      await page.waitForTimeout(250);
      await tap('r4', 'both');
      await page.waitForTimeout(1200);
      out[name].unjudged = await page.evaluate(sheet);
    }
    /* --- Close the shift ---------------------------------------------------
     *
     * Every press by the pointer, at the place it is drawn, and every answer
     * read back three ways: what was POSTED (which is what reaches the
     * journal), what the line says, and what the list shows. The feed folds
     * each mark into itself the way the server would, so a press is followed
     * by the page the driver would really see next. */
    if (name === 'close the shift') {
      stage = name + ' — the review';
      const look = () => page.evaluate(() => {
        const d = document.getElementById('review');
        const flat = (id) => (document.getElementById(id).textContent || '')
          .replace(/\s+/g, ' ').trim();
        return {
          hidden: d.hidden, open: d.open,
          says: flat('reviewSays'), lead: flat('reviewLead'),
          rows: [].slice.call(document.querySelectorAll('#reviewList .ask')).map((r) => ({
            id: r.getAttribute('data-id'),
            text: (r.querySelector('.what').textContent || '').replace(/\s+/g, ' ').trim(),
            figs: r.querySelector('.figs') ? r.querySelector('.figs').textContent : '',
            took: r.querySelector('[data-review="took"]').getAttribute('aria-pressed'),
            passed: r.querySelector('[data-review="passed"]').getAttribute('aria-pressed'),
            h: Math.min(r.querySelector('[data-review="took"]').getBoundingClientRect().height,
                        r.querySelector('[data-review="passed"]').getBoundingClientRect().height),
          })),
          marks: (window.__marks || []).slice(),
          undo: document.getElementById('undo').hidden ? ''
            : (document.getElementById('undoWhat').textContent || '').trim(),
          // The day either side: what each button says, whether it can be
          // pressed, and whether the pair is up at all.
          steps: document.getElementById('reviewDays').hidden ? null
            : ['reviewBack', 'reviewOn'].map((id) => {
              const b = document.getElementById(id);
              return { text: (b.textContent || '').trim(), off: b.disabled,
                       h: b.getBoundingClientRect().height,
                       w: b.getBoundingClientRect().width,
                       seen: getComputedStyle(b).visibility !== 'hidden' };
            }),
        };
      });
      const press = async (id, which) => {
        await page.evaluate(() => { window.__marks = []; });
        const at = await page.evaluate((a) => {
          const b = document.querySelector('#reviewList .ask[data-id="' + a[0]
                                           + '"] [data-review="' + a[1] + '"]');
          if (!b) return null;
          b.scrollIntoView({ block: 'center' });
          const r = b.getBoundingClientRect();
          const x = r.left + r.width / 2, y = r.top + r.height / 2;
          const hit = document.elementFromPoint(x, y);
          return { x: x, y: y, onTop: !!(hit && hit.closest('[data-review]') === b) };
        }, [id, which]);
        if (at && at.onTop) {
          await page.mouse.click(at.x, at.y);
          await page.waitForTimeout(900);
        }
        return at;
      };
      // Bounded, and a missing bar recorded rather than waited on: a page
      // that never offered Undo is a result, and an unbounded click on it
      // spends the whole driver's budget and reports nothing.
      const undo = async () => {
        await page.evaluate(() => { window.__marks = []; });
        await page.click('#undoGo', { timeout: 3000 }).catch(() => {});
        await page.waitForTimeout(900);
      };
      const rv = out[name].review = {};
      rv.folded = await look();
      // The clock times of the day's first and last card, as the page's own
      // locale writes them, for the lead to be held against.
      rv.clock = await page.evaluate((ats) => ats.map((t) => new Date(t)
        .toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit', hour12: true })),
        [feed.offers.filter((o) => o.id === 'q7')[0].at,
         feed.offers.filter((o) => o.id === 'q1')[0].at]);
      // ...and the names of p1's day and q1's, as the page's own locale writes
      // a day that starts at 4am.
      rv.names = await page.evaluate((ats) => ats.map((t) => {
        const d = new Date(t);
        d.setHours(d.getHours() - 4);
        return d.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' });
      }), [feed.offers.filter((o) => o.id === 'p1')[0].at,
           feed.offers.filter((o) => o.id === 'q1')[0].at]);
      // Opened by the pointer on its one line, which is the only way in.
      const line = await page.evaluate(() => {
        const s = document.querySelector('#review > summary');
        s.scrollIntoView({ block: 'center' });
        const b = s.getBoundingClientRect();
        return { x: b.left + 24, y: b.top + b.height / 2, h: b.height };
      });
      await page.mouse.click(line.x, line.y);
      await page.waitForTimeout(300);
      rv.lineH = line.h;
      rv.opened = await look();
      rv.passAt = await press('q2', 'passed');
      rv.passed = await look();
      await press('q2', 'passed');
      rv.withdrawn = await look();
      await press('q1', 'took');
      rv.took = await look();
      await undo();
      rv.undone = await look();
      await press('q2', 'passed');
      await press('q2', 'took');
      rv.switched = await look();
      await undo();
      rv.switchUndone = await look();
      // A day back, by the pointer on the button that names it; a Passed
      // there, whose reload must leave the section on the day stepped to;
      // and forward again.
      const step = async (id) => {
        const at = await page.evaluate((i) => {
          const b = document.getElementById(i);
          b.scrollIntoView({ block: 'center' });
          const r = b.getBoundingClientRect();
          const x = r.left + r.width / 2, y = r.top + r.height / 2;
          const hit = document.elementFromPoint(x, y);
          return { x: x, y: y, onTop: !!(hit && hit.closest('#' + i)) };
        }, id);
        if (at.onTop) {
          await page.mouse.click(at.x, at.y);
          await page.waitForTimeout(300);
        }
        return at;
      };
      rv.backAt = await step('reviewBack');
      rv.back = await look();
      await press('p1', 'passed');
      rv.backPassed = await look();
      rv.onAt = await step('reviewOn');
      rv.forward = await look();
      // ...and the log's own hide, on a row of the day before, which the
      // review never lists: one more surface, and its name on the note.
      await page.evaluate(() => { window.__marks = []; });
      rv.hideAt = await page.evaluate(() => {
        const d = document.querySelector('#log details.offer[data-id="p1"]');
        if (!d) return false;
        if (!d.open) d.querySelector('summary').click();
        const b = d.querySelector('[data-act="hide"]');
        if (b) b.click();
        return !!b;
      });
      await page.waitForTimeout(900);
      rv.hid = await look();
    }
    if (name === 'took six') {
      // The tick pressed on a FOLDED row, by the pointer, at the place it is
      // drawn. The end-of-shift pass down the ACCEPT list is this, a row at
      // a time, and it used to be two presses and a scroll: open the row,
      // find "I took this" under four headings of facts, press it. Pressed
      // with the mouse and not with element.click(), because click() fires on
      // a button inside a closed <details> that nobody can see — which is
      // exactly the old control, and a check that used it would pass on the
      // page this replaces.
      //
      // 'r10' is unticked in the feed. The row-by-row reading above opened
      // every row to read it, so it is folded again here first.
      out[name].folded = await (async () => {
        const where = await page.evaluate(() => {
          window.__marks = [];
          const was = window.fetch;
          window.fetch = function (url, opts) {
            if (String(url).indexOf('/api/offers/mark') === 0) {
              try { window.__marks.push(JSON.parse(opts.body)); } catch (e) {}
            }
            return was.apply(this, arguments);
          };
          const d = document.querySelector('#log details.offer[data-id="r10"]');
          if (!d) return null;
          d.open = false;
          d.scrollIntoView({ block: 'center' });
          const b = [].slice.call(d.querySelectorAll('[data-act="took"]'))
            .filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.height; })[0];
          if (!b) return { drawn: false };
          const r = b.getBoundingClientRect();
          const x = r.left + r.width / 2, y = r.top + r.height / 2;
          const hit = document.elementFromPoint(x, y);
          return { drawn: true, x: x, y: y, h: r.height,
                   onTop: !!(hit && hit.closest('[data-act="took"]') === b),
                   pressed: b.getAttribute('aria-pressed') };
        });
        if (where && where.drawn) {
          await page.mouse.click(where.x, where.y);
          await page.waitForTimeout(900);
        }
        const after = await page.evaluate(() => {
          const d = document.querySelector('#log details.offer[data-id="r10"]');
          return { marks: window.__marks || [], open: !!(d && d.open),
                   undo: (document.getElementById('undoWhat').textContent || '').trim() };
        });
        return Object.assign({ where: where }, after);
      })();
      // ...and Undo straight after it. r10 had no answer before the press, so
      // Undo has to put back NO answer — `null` — and not `false`, which is a
      // pass now, and one the driver never made.
      out[name].foldedUndo = await (async () => {
        await page.evaluate(() => { window.__marks = []; });
        await page.click('#undoGo').catch(() => {});
        await page.waitForTimeout(900);
        return page.evaluate(() => window.__marks || []);
      })();
      // The same pointer press on a row the driver DID tick ('r3' is ticked
      // in the feed). Nothing else asked what a ticked row's control looks
      // like or does: drawn with the unticked faint mark, every ticked row
      // lost its ✓ from the folded list, and a press re-posted accepted:true
      // and never unmarked it — while the CSS said a wrong tick is taken back
      // by pressing it again.
      const pressAt = (id) => page.evaluate((id) => {
        window.__marks = [];
        const d = document.querySelector('#log details.offer[data-id="' + id + '"]');
        if (!d) return null;
        d.open = false;
        d.scrollIntoView({ block: 'center' });
        const b = d.querySelector('summary [data-act="took"]');
        if (!b) return { drawn: false };
        const r = b.getBoundingClientRect();
        const s = d.querySelector('summary').getBoundingClientRect();
        return { drawn: true, x: r.left + r.width / 2, y: r.top + r.height / 2,
                 w: r.width, rowH: s.height,
                 pressed: b.getAttribute('aria-pressed'),
                 on: b.classList.contains('on'), text: b.textContent };
      }, id);
      out[name].ticked = await (async () => {
        const before = await pressAt('r3');
        if (before && before.drawn) {
          await page.mouse.click(before.x, before.y);
          await page.waitForTimeout(900);
        }
        const after = await page.evaluate(() => ({
          marks: window.__marks || [],
          undo: (document.getElementById('undoWhat').textContent || '').trim() }));
        return Object.assign({ before: before }, after);
      })();
      // ...and a press whose mark the server refuses. The tick used to have
      // "could not save" written into it, which in a folded row's summary is
      // a 52px ✓ turned into a word that shoves the row's facts aside, under
      // an aria-label still reading "I took this".
      out[name].refused = await (async () => {
        const before = await pressAt('r10');
        await page.evaluate(() => {
          const was = window.fetch;
          window.__unrefuse = () => { window.fetch = was; };
          window.fetch = function (url, opts) {
            if (String(url).indexOf('/api/offers/mark') === 0) {
              return Promise.resolve({ ok: false, status: 500,
                json: () => Promise.resolve({}) });
            }
            return was.apply(this, arguments);
          };
        });
        if (before && before.drawn) {
          await page.mouse.click(before.x, before.y);
          await page.waitForTimeout(600);
        }
        const after = await page.evaluate(() => {
          window.__unrefuse();
          const d = document.querySelector('#log details.offer[data-id="r10"]');
          const b = d && d.querySelector('summary [data-act="took"]');
          const bar = document.getElementById('undo');
          return { text: b && b.textContent, w: b && b.getBoundingClientRect().width,
                   rowH: d && d.querySelector('summary').getBoundingClientRect().height,
                   label: b && b.getAttribute('aria-label'),
                   disabled: b && b.disabled,
                   said: bar.hidden ? '' : (document.getElementById('undoWhat').textContent || '').trim(),
                   undoShown: document.getElementById('undoGo').getBoundingClientRect().width > 0 };
        });
        return Object.assign({ before: before }, after);
      })();
      // A mark, made on an opened row a long way down the list: the row
      // must still be open and on screen afterwards. The mark goes to the
      // real server (only /api/journal is stubbed), which answers, and the
      // list is redrawn from the same feed.
      out[name].mark = await page.evaluate(async () => {
        const rows = document.querySelectorAll('#log details.offer');
        const d = rows[rows.length - 1];
        if (!d.open) d.querySelector('summary').click();
        d.scrollIntoView({ block: 'center' });
        const before = { y: window.scrollY, top: d.getBoundingClientRect().top };
        // One control for the mark on a row, not two: the tick on the
        // summary is it, and the opened row has no "I took this" of its own.
        window.__tookButtons = d.querySelectorAll('button[data-act="took"]').length;
        const tick = d.querySelector('summary button[data-act="took"]');
        if (tick) tick.click();
        await new Promise((r) => setTimeout(r, 900));
        const again = document.querySelector('#log details.offer[data-id="' + d.getAttribute('data-id') + '"]');
        return { id: d.getAttribute('data-id'), before: before,
                 buttons: window.__tookButtons,
                 open: !!(again && again.open),
                 top: again ? again.getBoundingClientRect().top : null,
                 y: window.scrollY, inner: window.innerHeight,
                 undo: (document.getElementById('undoWhat').textContent || '').trim(),
                 // Asked after the refused mark above hid the Undo.
                 undoShown: document.getElementById('undoGo').getBoundingClientRect().width > 0 };
      });
      // Two loads in flight: the slower earlier one must not paint over the
      // window pressed later. 7 days is answered after 1.5s with the feed;
      // Today is answered at once with nothing.
      out[name].race = await page.evaluate(async (empty) => {
        const feedFetch = window.fetch;
        window.fetch = function (url, opts) {
          const u = String(url);
          if (u.indexOf('/api/journal?') === 0 && u.indexOf('days=7') !== -1) {
            return new Promise((r) => setTimeout(() => r(feedFetch(url, opts)), 1500));
          }
          if (u.indexOf('/api/journal?') === 0) {
            return Promise.resolve({ ok: true, status: 200,
              json: () => Promise.resolve(empty), text: () => Promise.resolve(JSON.stringify(empty)) });
          }
          return feedFetch(url, opts);
        };
        document.querySelector('#ranges button[data-days="7"]').click();
        await new Promise((r) => setTimeout(r, 50));
        document.querySelector('#ranges button[data-days="1"]').click();
        await new Promise((r) => setTimeout(r, 2200));
        const pressed = [].slice.call(document.querySelectorAll('#ranges button'))
          .filter((b) => b.getAttribute('aria-pressed') === 'true').map((b) => b.getAttribute('data-days'));
        window.fetch = feedFetch;
        return { pressed: pressed,
                 review: !document.getElementById('review').hidden,
                 reviewRows: document.querySelectorAll('#reviewList .ask').length,
                 rows: document.querySelectorAll('#log details.offer').length,
        goldMini: !document.getElementById('goldMini').hidden,
                 days: document.querySelectorAll('#log .day').length,
                 nothing: document.getElementById('nothing').hidden ? null
                   : (document.getElementById('nothing').textContent || '').slice(0, 40),
                 headline: (document.getElementById('headline').textContent || '').trim(),
                 scale: (document.getElementById('blockScale').textContent || '').trim() };
      }, FEEDS['genuinely empty']);
      // The feed again, then a search and a window that fails: nothing of
      // the previous window may stand under the apology, and a chip must
      // not bring it back.
      out[name].failed = await page.evaluate(async () => {
        const feedFetch = window.fetch;
        document.querySelector('#ranges button[data-days="7"]').click();
        await new Promise((r) => setTimeout(r, 400));
        const box = document.getElementById('find');
        box.value = 'harrowen';
        box.dispatchEvent(new Event('input', { bubbles: true }));
        await new Promise((r) => setTimeout(r, 400));
        const withRows = { pairs: !document.getElementById('pairsHead').hidden,
                           note: !document.getElementById('findNote').hidden,
                           review: !document.getElementById('review').hidden,
                           scale: (document.getElementById('blockScale').textContent || '').trim() };
        window.fetch = function (url, opts) {
          if (String(url).indexOf('/api/journal?') === 0) return Promise.reject(new Error('down'));
          return feedFetch(url, opts);
        };
        document.querySelector('#ranges button[data-days="30"]').click();
        await new Promise((r) => setTimeout(r, 400));
        const down = { pairs: !document.getElementById('pairsHead').hidden,
                       note: !document.getElementById('findNote').hidden,
                       review: !document.getElementById('review').hidden,
                       reviewRows: document.querySelectorAll('#reviewList .ask').length,
                       scale: (document.getElementById('blockScale').textContent || '').trim(),
                       nothing: (document.getElementById('nothing').textContent || '').slice(0, 25) };
        document.querySelector('#chips button[data-pick="go"]').click();
        await new Promise((r) => setTimeout(r, 300));
        const chipped = document.querySelectorAll('#log details.offer').length;
        window.fetch = feedFetch;
        box.value = '';
        box.dispatchEvent(new Event('input', { bubbles: true }));
        document.querySelector('#chips button[data-pick="all"]').click();
        await new Promise((r) => setTimeout(r, 300));
        return { withRows: withRows, down: down, chipped: chipped };
      });
      await page.click('#ranges button[data-days="7"]').catch(() => {});
      await page.waitForTimeout(400);
    }
    // [offers tick] The "in car" tag, and what the bar says a ✓ did to the
    // car, with the mark's reply answered here as the server gives it.
    if (name === 'in the car') {
      const tags = () => page.evaluate(() => [].slice.call(
        document.querySelectorAll('#log details.offer')).filter(
        (d) => d.querySelector('summary .tag.incar')).map((d) => d.getAttribute('data-id')));
      out[name].inCar = await tags();
      // ...in place of the row's other tags, which come back once the order
      // leaves the car: the words of each one shown on a row.
      const otherTags = (id) => page.evaluate((id) => [].slice.call(
        document.querySelectorAll('#log details.offer[data-id="' + id + '"] summary .tag'))
        .filter((t) => !t.classList.contains('incar') && !t.hidden
                && t.getBoundingClientRect().width > 0)
        .map((t) => t.textContent.trim()), id);
      out[name].otherTags = await otherTags('r3');
      // ...and it stands beside the ✓, the next thing after it.
      out[name].tagBesideTick = await page.evaluate(() => {
        const b = document.querySelector('#log details.offer[data-id="r3"] summary [data-act="took"]');
        const n = b && b.nextElementSibling;
        return !!(n && n.classList.contains('incar'));
      });
      // Fits beside the ✓ on the panel and on a phone: the row's summary does
      // not overflow, the page does not scroll sideways, and the ✓ is still
      // what a press on it reaches.
      out[name].fits = {};
      // Against r4, ticked and the same shape with nothing in the car: a
      // ticked row's summary already runs a few pixels past its box (the
      // fold arrow), and the tag may add nothing to that.
      const measure = async (id) => {
        await page.evaluate((id) => {
          document.querySelector('#log details.offer[data-id="' + id + '"] summary')
            .scrollIntoView({ block: 'center', behavior: 'instant' });
        }, id);
        await page.waitForTimeout(200);
        return page.evaluate((id) => {
          const sm = document.querySelector('#log details.offer[data-id="' + id + '"] summary');
          const tag = sm.querySelector('.tag.incar');
          const t = tag && tag.getBoundingClientRect();
          const b = sm.querySelector('[data-act="took"]');
          const r = b.getBoundingClientRect();
          const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          const box = sm.getBoundingClientRect();
          return { over: sm.scrollWidth - sm.clientWidth,
                   side: document.documentElement.scrollWidth - window.innerWidth,
                   tagIn: !!t && t.width > 0 && t.left >= box.left - 0.5
                     && t.right <= box.right + 0.5,
                   tickOnTop: !!(hit && hit.closest('[data-act="took"]') === b) };
        }, id);
      };
      for (const [w, h] of [[1024, 600], [360, 640]]) {
        await page.setViewportSize({ width: w, height: h });
        await page.waitForTimeout(250);
        out[name].fits[w + 'x' + h] = { r3: await measure('r3'), r4: await measure('r4') };
      }
      await page.setViewportSize({ width: 900, height: 900 });
      const press = async (id, reply) => {
        await page.evaluate((reply) => {
          window.__marks = [];
          const was = window.__realFetch || (window.__realFetch = window.fetch);
          window.fetch = function (url, opts) {
            if (String(url).indexOf('/api/offers/mark') === 0) {
              window.__marks.push(JSON.parse(opts.body));
              return Promise.resolve({ ok: true, status: 200,
                json: () => Promise.resolve(reply) });
            }
            return was.apply(this, arguments);
          };
        }, reply);
        await page.evaluate((id) => {
          document.querySelector('#log details.offer[data-id="' + id + '"] summary [data-act="took"]').click();
        }, id);
        await page.waitForTimeout(600);
        return page.evaluate(() => ({
          marks: window.__marks,
          said: (document.getElementById('undoWhat').textContent || '').trim(),
          undoShown: document.getElementById('undoGo').getBoundingClientRect().width > 0 }));
      };
      out[name].held = await press('r8', { ok: true, car: { held: true, holdId: 'r8@1' } });
      out[name].later = await press('r9', { ok: true, car: { held: false, why: 'later' } });
      out[name].old = await press('r10', { ok: true, car: { held: false, why: 'old' } });
      out[name].putDown = await press('r3', { ok: true, car: { putDown: true } });
      // [in car list] The section at the top: its line, fitting at both
      // sizes, then Drop — the panel's bare POST /api/delivered with one
      // order held — and the section gone once the server holds nothing.
      const incar = () => page.evaluate(() => {
        const sec = document.getElementById('incar');
        const r = sec.getBoundingClientRect();
        const b = sec.querySelector('button');
        const br = b && b.getBoundingClientRect();
        const hit = br && document.elementFromPoint(br.left + br.width / 2, br.top + br.height / 2);
        return { shown: !sec.hidden && r.height > 0,
                 lines: [].slice.call(sec.querySelectorAll('li .what')).map(
                   (w) => w.textContent.replace(/\s+/g, ' ').trim()),
                 buttons: [].slice.call(sec.querySelectorAll('button')).map((x) => x.textContent),
                 side: document.documentElement.scrollWidth - window.innerWidth,
                 inBox: !!br && br.right <= r.right + 0.5 && br.left >= r.left - 0.5,
                 dropOnTop: !!(hit && hit === b), dropH: br ? br.height : 0 };
      });
      out[name].incar = {};
      for (const [w, h] of [[1024, 600], [360, 640]]) {
        await page.setViewportSize({ width: w, height: h });
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.waitForTimeout(250);
        out[name].incar[w + 'x' + h] = await incar();
      }
      await page.setViewportSize({ width: 900, height: 900 });
      await page.evaluate(() => {
        window.__drops = [];
        const was = window.fetch;
        let held = true;
        window.fetch = function (url, opts) {
          if (String(url).indexOf('/api/delivered') === 0) {
            window.__drops.push({ method: (opts || {}).method || 'GET',
                                  body: (opts || {}).body || null });
            held = false;
            return Promise.resolve({ ok: true, status: 200,
              json: () => Promise.resolve({ ok: true, wasHolding: true }) });
          }
          if (!held && String(url).indexOf('/api/status') === 0) {
            return Promise.resolve({ ok: true, status: 200,
              json: () => Promise.resolve({ holding: null, scanner: { enabled: true } }) });
          }
          return was.apply(this, arguments);
        };
        window.scrollTo(0, 0);
        document.querySelector('#incar button').click();
      });
      await page.waitForTimeout(600);
      out[name].incarDropped = await page.evaluate(() => ({
        drops: window.__drops,
        shown: !document.getElementById('incar').hidden,
        tags: document.querySelectorAll('#log .tag.incar').length }));
      out[name].otherTagsAfter = await otherTags('r3');
      // [in car list] Four in the car, as /api/status lists them while two
      // or more are carried (`orders`): each line says its own GPS drop in
      // the panel's words; Drop on one sends that order's holdId, as the
      // panel's chooser does; and a Drop the server refuses says so.
      await page.evaluate(() => {
        window.__drops = [];
        window.__dropOk = true;
        const was = window.fetch;
        const orders = [
          { holdId: 'r1@1', pay: 9.5, app: 'doordash', dropoff: '12 Wren St, Ruswold',
            endPinned: true, endBy: 'place' },
          { holdId: 'r2@2', pay: 7, dropoff: '77 Birch Ln, Ruswold', endPinned: true,
            arrived: true },
          { holdId: 'r5@3', pay: 5, addOn: true, dropoff: null, endPinned: false,
            endWhy: 'no house number on the NucBox' },
          { holdId: 'r0@4', pay: 4, dropoff: '306 Elm Ct, Harrowen', endPinned: true,
            endBy: 'street' }];
        window.fetch = function (url, opts) {
          if (String(url).indexOf('/api/delivered') === 0) {
            window.__drops.push((opts || {}).body || null);
            return Promise.resolve({ ok: window.__dropOk, status: window.__dropOk ? 200 : 500,
              json: () => Promise.resolve({ ok: window.__dropOk }) });
          }
          if (String(url).indexOf('/api/status') === 0) {
            return Promise.resolve({ ok: true, status: 200,
              json: () => Promise.resolve({ holding: orders[0], orders: orders,
                                            scanner: { enabled: true } }) });
          }
          return was.apply(this, arguments);
        };
      });
      // ...opened at #incar (as the panel's in-car line opens it) and scrolled
      // down the list, as a reload would restore it: the section, once it
      // shows, is scrolled to the top of the glass.
      out[name].incarScroll = await page.evaluate(() => {
        history.replaceState(null, '', location.pathname + location.search + '#incar');
        window.scrollTo(0, document.documentElement.scrollHeight);
        const before = window.scrollY;
        document.querySelector('#ranges button[data-days="7"]').click();
        return { before: before };
      });
      await page.waitForTimeout(500);
      out[name].incarScroll.top = await page.evaluate(
        () => Math.round(document.getElementById('incar').getBoundingClientRect().top));
      // ...where the sticky tab row ends: the section's top is just under
      // it, not behind it.
      out[name].incarScroll.navBottom = await page.evaluate(
        () => Math.round(document.getElementById('tabs').getBoundingClientRect().bottom));
      const lines = () => page.evaluate(() => [].slice.call(
        document.querySelectorAll('#incar li .what')).map(
        (w) => w.textContent.replace(/\s+/g, ' ').trim()));
      out[name].incarFour = await lines();
      await page.evaluate(() => document.querySelectorAll('#incar button')[1].click());
      await page.waitForTimeout(400);
      out[name].incarFourDrop = await page.evaluate(() => window.__drops.slice());
      await page.evaluate(() => {
        window.__dropOk = false;
        document.querySelectorAll('#incar button')[0].click();
      });
      await page.waitForTimeout(400);
      out[name].incarRefused = await page.evaluate(() => {
        const b = document.querySelectorAll('#incar button')[0];
        return { text: b.textContent, disabled: b.disabled };
      });
    }
    if (name === 'took six') {
      out[name].incarHidden = await page.evaluate(() => {
        const sec = document.getElementById('incar');
        return sec.hidden && sec.getBoundingClientRect().height === 0;
      });
    }
    // A chip that picks nothing, on the feed with no verdicts on its rows.
    if (name === 'took six') {
      await page.click('#chips button[data-pick="no"]');
      await page.waitForTimeout(250);
      out[name].emptyPick = await page.evaluate(() => {
        const n = document.getElementById('findNote');
        return { rows: document.querySelectorAll('#log details.offer').length,
                 note: n.hidden ? null : (n.textContent || '').replace(/\s+/g, ' ').trim() };
      });
      await page.click('#chips button[data-pick="all"]');
      await page.waitForTimeout(250);
    }
    // ...and then the search box, on the one feed built to be searched. Typed
    // rather than assigned, because the note is redrawn by the box's own
    // `input` handler and setting `.value` fires nothing.
    if (name === 'searchable') {
      out[name].searches = {};
      for (const q of QUERIES) {
        await page.fill('#find', q);
        await page.waitForTimeout(400);
        out[name].searches[q] = await page.evaluate(() => {
          const n = document.getElementById('findNote');
          return { note: n.hidden ? null
                     : (n.textContent || '').replace(/\s+/g, ' ').trim(),
                   rows: document.querySelectorAll('#log details.offer').length };
        });
      }
      // ...and cleared again, because an empty box must take the note away
      // rather than leave the last answer standing over the whole list.
      await page.fill('#find', '');
      await page.waitForTimeout(400);
      out[name].searches[''] = await page.evaluate(() => {
        const n = document.getElementById('findNote');
        return { note: n.hidden ? null : (n.textContent || '').trim(),
                 rows: document.querySelectorAll('#log details.offer').length };
      });
    }
    await page.close();
    await ctx.close();
  }

  // /api/status at the page's start, counted at the network: the orders in
  // the car (askInCar) and the ◂ Live link were asked with a fetch apiece,
  // the same bytes twice on every open. One answer for both now, and it is
  // still read for the link: a copy with no camera hides it.
  stage = 'one ask of /api/status';
  {
    const ctx = await browser.newContext({ viewport: { width: 420, height: 900 } });
    const page = await ctx.newPage();
    let asks = 0;
    await page.route('**/api/status', (route) => {
      asks++;
      return route.fulfill({ status: 200, contentType: 'application/json',
                             body: JSON.stringify({ scanner: { enabled: false }, holding: null }) });
    });
    await page.goto(base + '/journal.html', { waitUntil: 'domcontentloaded' }).catch(() => {});
    await page.waitForTimeout(1500);
    out.statusAsks = { asks: asks,
                       liveHidden: await page.evaluate(() => document.getElementById('toLive').hidden) };
    // The tabs, from the keyboard: each names a panel that is there, and the
    // arrows, Home and End move the pick, focus with it, one Tab stop.
    out.tabKeys = { controls: await page.evaluate(() => [].map.call(
      document.querySelectorAll('#tabs button[role="tab"]'), (b) => [b.getAttribute('data-view'),
        (b.getAttribute('aria-controls') || '').split(' ').filter(Boolean)
          .every((id) => !!document.getElementById(id) && document.getElementById(id).getAttribute('role') === 'tabpanel'),
        (b.getAttribute('aria-controls') || '').split(' ').filter(Boolean).length])) };
    const picked = () => page.evaluate(() => {
      const on = document.querySelector('#tabs button[aria-selected="true"]');
      return [on && on.getAttribute('data-view'), document.activeElement === on,
              document.querySelectorAll('#tabs button[tabindex="0"]').length];
    });
    await page.focus('#tabs button[data-view="today"]');
    out.tabKeys.steps = [];
    for (const k of ['ArrowRight', 'ArrowRight', 'ArrowLeft', 'End', 'ArrowRight', 'ArrowLeft', 'Home']) {
      await page.keyboard.press(k);
      out.tabKeys.steps.push([k].concat(await picked()));
    }
    await page.close();
    await ctx.close();
  }
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.log(JSON.stringify(
  // A throw anywhere in this driver is a FAULT, not a machine that
  // could not run the checks. Reported as `skip` it exited 0 and the
  // whole suite counted as passed with nothing run. The one real skip
  // — no chromium — is printed above, before anything can throw.
  { __crashed: String((e && e.stack) || e) })); });
'''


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
          % 'offers-page')
    if tail:
        print('      ' + tail.replace('\n', '\n      '))
    print('\n%d passed, %d FAILED' % (ok, bad + 1))
    sys.exit(1)


def free_port():
    import socket
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


NODE_PATHS = [p for p in (os.environ.get('NODE_PATH'),
                          '/opt/node22/lib/node_modules') if p]
env_probe = dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS))
if subprocess.call(['node', '-e', 'require("playwright")'], env=env_probe,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0:
    skip('no playwright')

work = tempfile.mkdtemp()
journal = os.path.join(work, 'journal.jsonl')
open(journal, 'w').close()
port = free_port()
proc = subprocess.Popen(
    ['node', os.path.join(ROOT, 'server.js')],
    env=dict(os.environ, SCANNER='0', PORT=str(port), JOURNAL=journal),
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = 'http://127.0.0.1:%d' % port

try:
    import time
    import urllib.request
    for _ in range(120):
        try:
            urllib.request.urlopen(base + '/api/status', timeout=1).read()
            break
        except Exception:
            time.sleep(0.1)
    else:
        raise RuntimeError('the server never came up')

    driver = os.path.join(work, 'offerspage.js')
    open(driver, 'w').write(DRIVER)
    feeds_path = os.path.join(work, 'feeds.json')
    with open(feeds_path, 'w') as fh:
        json.dump(FEEDS, fh)
    run = subprocess.run(
        ['node', driver, base, feeds_path, json.dumps(QUERIES)],
        env=dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                 PW_EXES=json.dumps([
                     os.environ.get('CHROMIUM', ''),
                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome',
                 ])),
        capture_output=True, text=True, timeout=600)
    line = (run.stdout or '').strip().split('\n')[-1] if run.stdout else ''
    try:
        got = json.loads(line)
    except Exception:
        crashed(proc.stderr)
    # A hang first, and separately, because the two mean opposite
    # things — see hung().
    if got.get('__hung'):
        hung(got['__hung'])
    # A throw in the driver, which the catch at its foot now reports as
    # its own thing rather than as a skip — see crashed().
    if got.get('__crashed'):
        crashed(got['__crashed'])
    if got.get('skip'):
        skip(got['skip'])

    # --- one ask of /api/status at the start -------------------------------
    _sa = got.get('statusAsks') or {}
    eq('journal.html asks /api/status once as it opens, for the car and the ◂ Live link both',
       _sa.get('asks'), 1)
    ok_('...and the answer still hides ◂ Live on a copy with no camera', _sa.get('liveHidden'))
    _tk = got.get('tabKeys') or {}
    eq('each tab names the panel it shows, a panel that is there (All names all six)',
       _tk.get('controls'),
       [['today', True, 1], ['offers', True, 1], ['money', True, 1], ['strategy', True, 1],
        ['runs', True, 1], ['trends', True, 1], ['all', True, 6]])
    eq('the arrows, End and Home move the pick along the tabs, wrapping, the focus with it '
       'and one Tab stop for the row',
       _tk.get('steps'),
       [['ArrowRight', 'offers', True, 1], ['ArrowRight', 'money', True, 1],
        ['ArrowLeft', 'offers', True, 1], ['End', 'all', True, 1],
        ['ArrowRight', 'today', True, 1], ['ArrowLeft', 'all', True, 1],
        ['Home', 'today', True, 1]])

    # --- the page reached its own data ---------------------------------------
    for name in FEEDS:
        ok_('%s was rendered' % name, got.get(name) is not None)
    if any(got.get(n) is None for n in FEEDS):
        raise SystemExit(1)

    # --- the Gold card (the owner, 15 Nov 2026) ---------------------------------
    _gd = (got.get('gold') or {}).get('gold') or {}
    ok_('[gold] the card is shown, the big figure Uber\'s own rate, the rig\'s count beside it',
        _gd.get('shown') and _gd.get('rate') == '21%'
        and _gd.get('of') == 'Uber\u2019s screen: 21 of 100 \u00b7 the rig saw 19 of 100')
    eq('[gold] ...the bar filled to the rate, the goal ticked at 25%', (_gd.get('fill'), _gd.get('goal')),
       ('21%', 'calc(25% - 1px)'))
    # The trip accepted on the phone holds the car for Uber's 24 minutes
    # (strategy.js uberHolds), so the cards in it are not free: $21.51 and
    # $20.68, where they read $21.59 and $20.74 with that trip's minutes free.
    eq('[gold] the two lines and the gap, worded "the line that would have"', (_gd.get('tiles') or [])[:3],
       ['The line that would have paid most $20+/hr ~$21.51/hr on shift \u00b7 18% of requests',
        'The best that keeps 25% $18+/hr ~$20.68/hr \u00b7 27% of requests',
        'Keeping 25% costs ~$0.83/hr on this record'])
    ok_('[gold] ...the path to the goal from Uber\'s window, worst case',
        any(t.startswith('To reach 25%') and 'worst case' in t for t in _gd.get('tiles') or []))
    ok_('[gold] the full lines: the rig\'s count with phone accepts and what was left out, Uber\'s typed '
        'figures beside it, the gap, and Uber Pro\'s own terms',
        any('accepted 19 of the last 100 exclusive requests (19%)' in l and '1 was accepted on the phone' in l
            and '2 Trip Radar cards' in l for l in _gd.get('lines') or [])
        and any(l.startswith("Uber's own screen (typed): 21 of 100") for l in _gd.get('lines') or [])
        and any('keeping 25% costs about $0.83/hr' in l and 'Not a rule' in l for l in _gd.get('lines') or [])
        and any("Check Uber Pro's own terms" in l for l in _gd.get('lines') or []))
    no_('[gold] ...and never tells the driver to accept or decline a card',
        any(re.search(r'\b(accept|decline) (this|it)\b', l, re.I) for l in _gd.get('lines') or []))
    eq('[gold] the form holds the goal and Uber\'s typed figures', _gd.get('form'), ['25', '100', '21', '79', '3'])
    eq('[gold] Today\'s one line: the rate against the goal, whose figures they are',
       _gd.get('mini'), 'Gold: 21% of a 25% goal Uber\u2019s own figures; the rig saw 19 of 100 \u203a')
    no_('[gold] a feed with no /api/gold answer (the real server\'s empty journal) shows no Today line',
        (got.get('took six') or {}).get('goldMini'))

    # --- the 12-hour clock, whatever the browser's locale (the owner, 2 Nov) ---
    _w12 = (got.get('in the car 24h') or {}).get('whens') or []
    _w = (got.get('in the car') or {}).get('whens') or []
    ok_('[12 hr clock] every row\'s time is the 12-hour clock with AM/PM in a browser whose '
        'locale writes 24-hour (%r)' % _w12[:3],
        len(_w12) >= 3 and all(re.match(r'^(1[0-2]|[1-9]):[0-5]\d\s?(AM|PM|am|pm)$', w)
                                for w in _w12))
    ok_('[12 hr clock] ...the same rows the en-US page shows (%r)' % _w[:3],
        _w and [re.sub(r'\s', '', w.upper()) for w in _w12]
        == [re.sub(r'\s', '', w.upper()) for w in _w])

    # [lazy rows] Pressing All rebuilt every row whole, every time: on an
    # invented 15,000-offer journal at 4x throttle, 16,584 of the page's
    # 40,600 elements were inside 300 offer rows nobody had opened. Each
    # row's body is now built as it opens; every reading of a row above opens
    # it with a press on its summary first, as a driver does.
    _lz = (got.get('took six') or {}).get('lazy') or {}
    ok_('[lazy rows] no folded row holds its body as the list is drawn (%r)' % _lz,
        (_lz.get('rows') or 0) >= 10 and _lz.get('unopened') == 0)
    ok_('[lazy rows] ...a row a script opens, with no press, has it once its toggle lands (%r)'
        % _lz.get('later'), (_lz.get('later') or 0) >= 3)
    eq('[lazy rows] ...and it is built once, however often the row opens',
       _lz.get('again'), _lz.get('later'))

    # [clock formatters] ...and the clock made once, not once a row. Each
    # toLocaleTimeString with options built its own Intl.DateTimeFormat, and
    # pressing All on an invented 15,000-offer journal made 1,405 of them
    # (clock12 and each row's "Read at"): the press's longest task at 4x
    # throttle was 1,213 ms with them and 840 without. The words are held
    # above; this holds the count, which a per-row formatter puts at twice
    # the rows or more.
    _lm = got.get('a line that moves') or {}
    ok_('[clock formatters] %d rows build %r date formatters, not one a row'
        % (_lm.get('rows') or 0, _lm.get('fmtBuilt')),
        (_lm.get('rows') or 0) >= 100 and isinstance(_lm.get('fmtBuilt'), int)
        and _lm['fmtBuilt'] * 10 < _lm['rows'])

    # --- the order record (the owner, 7 Nov) -----------------------------------
    # [reread] The payout the server's fold read again, said small beside it:
    # "pay re-read: was $1.68"; "pay unread" in place of a figure the card's
    # text never held as its pay, set aside with its reason; nothing on an
    # ordinary row.
    _rr = (got.get('reread') or {}).get('reread') or {}
    _rr1, _rr2, _rr3 = (_rr.get('r1') or {}), (_rr.get('r2') or {}), (_rr.get('r3') or {})
    eq('[reread] a corrected payout is shown with what it was, small, beside it (%r)'
       % _rr1.get('meta'), _rr1.get('note'), 'pay re-read: was $1.68')
    ok_('[reread] ...the figure shown is the corrected one', (_rr1.get('meta') or '').startswith('$9.09'))
    ok_('[reread] ...and the reason on the note\'s title (%r)' % _rr1.get('noteTitle'),
        'another reading of the same offer' in (_rr1.get('noteTitle') or ''))
    ok_('[reread] ...and in the details, in words (%r)' % _rr1.get('facts'),
        '$1.68 — another reading of the same offer' in (_rr1.get('facts') or ''))
    eq('[reread] a payout that never read says so in place of the figure (%r)' % _rr2.get('meta'),
       _rr2.get('note'), 'pay unread (read as $1.68)')
    ok_('[reread] ...set aside, with the reason (%r)' % _rr2.get('why'),
        _rr2.get('aside') and 'Its payout never read' in (_rr2.get('why') or ''))
    ok_('[reread] ...and its details say the payout was not read (%r)' % _rr2.get('facts'),
        'Payoutnot read' in (_rr2.get('facts') or ''))
    eq('[reread] an ordinary row carries no note', _rr3.get('note'), '')

    _rec = (got.get('records') or {}).get('records') or {}
    eq('[order record] the window\'s records are named, with a way to save them',
       (_rec.get('head'), _rec.get('csvShown')), ('Order records \u00b7 2 orders', True))
    _one = _rec.get('one') or ''
    ok_('[order record] the order\'s row opens on its record: when it was offered, read and '
        'shown, and how it ended in the report\'s own words (%r)' % _one[:160],
        _one.startswith('Took') and 'read 3\u00d7' in _one and 'shown $22.50/hr ACCEPT' in _one
        and "Drop -> GPS 'door' \u2014 Drop pressed; then the GPS finished it (door)" in _one)
    ok_('[order record] ...its pickup, visited by the GPS and pinned, and its dropoff as filed',
        'Imaginary Bistro \u2014 visited (gps) from' in _one and 'pinned by server' in _one
        and '742 Example Ave, Faketown (nav, only)' in _one and 'by server, armed' in _one)
    ok_('[order record] ...DoorDash\'s map label said to be a guess, never a figure',
        '\u2248 74 Example Av (approximate, a guess off the map)' in _one)
    ok_('[order record] ...the odometer, what it really took, the orders beside it, the snaps',
        '4.2 mi on the odometer since the Took, 1.2 mi to the pickup' in _one
        and '30.0 min \u00b7 $24.00/hr \u00b7 $2.86/mi' in _one and '1 other order' in _one
        and '2026-11-07_1815' in _one)
    _two = _rec.get('two') or ''
    ok_('[order record] a record kept with keepPlaces off says so, and shows no place (%r)'
        % _two[:120], 'places withheld: keepPlaces was off' in _two and 'Example' not in _two
        and 'no odometer reading' in _two)
    no_('[order record] an order with no record has no block', _rec.get('three'))
    eq('[order record] ...and a window with none says nothing about records',
       (((got.get('took six') or {}).get('records') or {}).get('head'),
        ((got.get('took six') or {}).get('records') or {}).get('csvShown')), (None, False))
    _cols = re.search(r'var RECORD_COLUMNS = \[([^\]]*)\];',
                      open(os.path.join(ROOT, 'journal.html'), encoding='utf-8').read())
    _cols = re.findall(r"'([a-z_]+)'", _cols.group(1)) if _cols else []
    import csv as _csv
    import io as _io
    _crows = list(_csv.reader(_io.StringIO(_rec.get('csv') or '')))
    eq('[order record csv] the download is a CSV: the page\'s own columns, one row per record, '
       'as the server ordered them (oldest Took first)', ((_crows or [[]])[0], len(_crows) - 1),
       (_cols, 2))
    _c1 = dict(zip(_cols, _crows[2])) if len(_crows) > 2 else {}
    _d = time.localtime((_REC_TOOK) / 1000.0 - 4 * 3600)
    eq('[order record csv] a row: the day, the app, the times, how it ended, the card, what it '
       'really took, the odometer\'s miles, the places as filed, and no day\'s judgement',
       tuple(_c1.get(k) for k in ('date', 'app', 'took', 'how_ended', 'card_pay', 'card_minutes',
                                  'card_miles', 'actual_minutes', 'gps_miles', 'miles_from',
                                  'actual_per_hour', 'actual_per_mile', 'pickup_name', 'pickup',
                                  'dropoff', 'with_another', 'reliable', 'source')),
       (time.strftime('%Y-%m-%d', _d), 'uber',
        time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(_REC_TOOK / 1000.0)),
        "Drop -> GPS 'door'", '12.00', '30', '5', '30.00', '4.20', 'odometer', '24.00', '2.86',
        'Imaginary Bistro', '1 Nowhere Ln, Faketown', '742 Example Ave, Faketown', 'yes', '',
        'record'))
    _c2 = dict(zip(_cols, _crows[1])) if len(_crows) > 1 else {}
    eq('[order record csv] ...a record kept with keepPlaces off: no place, and the note says why',
       (_c2.get('pickup'), _c2.get('dropoff'), 'places withheld' in (_c2.get('notes') or '')),
       ('', '', True))
    ok_('[order record csv] ...named for its day (%r)' % _rec.get('download'),
        re.match(r'^order-records-\d{4}-\d\d-\d\d\.csv$', _rec.get('download') or ''))
    eq('[order record csv] ...made here from the rows the page already has: nothing asked of the '
       'server but what every load asks',
       sorted(set(u.split('?')[0] for u in _rec.get('asked') or [])),
       sorted(set(u.split('?')[0] for u in ((got.get('took six') or {}).get('records') or {})
                  .get('asked') or [])))
    eq('[order record csv] ...with a byte-order mark in front, so Excel reads it as UTF-8, and its columns '
       'unmoved (the header above is the report\'s, word for word)', _rec.get('bom'), [0xef, 0xbb, 0xbf])

    # --- [every offer csv] the Offers tab's spreadsheet of every offer -------
    _eo = (got.get('every offer') or {}).get('everyOffer') or {}
    _eob = _eo.get('before') or {}
    eq('[every offer csv] nothing is made before the press: no trends.js, no file, the line shown with its lead',
       (_eob.get('trends'), _eob.get('href'), _eob.get('shown'), 'GPS fix' in (_eob.get('says') or '')),
       ('undefined', '#', True, True))
    _erows = list(_csv.reader(_io.StringIO(_eo.get('csv') or '')))
    _ehead = _erows[0] if _erows else []
    eq('[every offer csv] the press makes it here, a file with a byte-order mark, one row per offer, Excel\'s '
       'date-time first', (_eo.get('scheme'), _eo.get('bytes'), len(_erows) - 1, _ehead[:8]),
       ('blob', [0xef, 0xbb, 0xbf], 12, ['datetime', 'date', 'time', 'weekday', 'hour', 'driver_day',
                                         'driver_weekday', 'week_start']))
    _eby = {r[_ehead.index('offer_id')]: dict(zip(_ehead, r)) for r in _erows[1:]} if 'offer_id' in _ehead else {}
    eq('[every offer csv] round B appends special_day and reoffered after offer_id, then product, and takes no '
       'row away', (_ehead[-4:], len(_erows) - 1), (['offer_id', 'special_day', 'reoffered', 'product'], 12))
    _e0, _e1, _e2, _e5 = (_eby.get(k, {}) for k in ('r0', 'r1', 'r2', 'r5'))
    _t0 = time.localtime(NOW / 1000.0)
    eq('[every offer csv] the card\'s moment on this clock, and the GPS of a row with a fix: six places, yes, metres',
       (_e0.get('datetime'), _e0.get('lat'), _e0.get('lon'), _e0.get('gps_ok'), _e0.get('gps_err_m')),
       (time.strftime('%Y-%m-%d %H:%M:%S', _t0), '12.345679', '45.6', 'yes', '6'))
    eq('[every offer csv] ...a fix the gate refused is written and says no; a row with none is empty',
       (_e2.get('lat'), _e2.get('gps_ok'), _e5.get('lat'), _e5.get('gps_ok')), ('12.31', 'no', '', ''))
    eq('[every offer csv] the driver\'s own tick is "taken"; a card nobody answered for is empty, never a take',
       (_e0.get('driver_marked'), _eby.get('r9', {}).get('driver_marked')), ('taken', ''))
    ok_('[every offer csv] a pickup that reads as a formula is defused (%r)' % _e1.get('pickup'),
        (_e1.get('pickup') or '').startswith("'=HYPERLINK"))
    ok_('[every offer csv] the line then says how many, how many with a fix, the cut, and that silence is no take (%r)'
        % _eo.get('says'), re.search(r'^12 offers, 2 with a GPS fix\. good_top20_of_range is a \$/hr of \$[\d.]+ or '
                                     r'more, the top 20% of this range\..*left empty\.$', _eo.get('says') or ''))
    ok_('[every offer csv] ...named for its day (%r), and nothing asked but the load\'s own journal question'
        % _eo.get('download'), re.match(r'^every-offer-\d{4}-\d\d-\d\d\.csv$', _eo.get('download') or '')
        and len(_eo.get('asked') or []) == 1)
    _en = (got.get('every offer no places') or {}).get('everyOffer') or {}
    _enr = list(_csv.reader(_io.StringIO(_en.get('csv') or '')))
    # By the offer_id column, not the last: round B appended special_day and
    # reoffered after it (trends.js, columns only ever appended).
    _eni = _enr[0].index('offer_id') if _enr and 'offer_id' in _enr[0] else -1
    _en0 = dict(zip(_enr[0], [r for r in _enr[1:] if r[_eni] == 'r0'][0])) if len(_enr) > 1 else {}
    eq('[every offer csv] keepPlaces off: the columns stay, empty, and the line says so before and after the press',
       (_enr[0] if _enr else None, _en0.get('lat'), _en0.get('gps_ok'), _en0.get('pickup'),
        'keepPlaces is off' in ((_en.get('before') or {}).get('says') or ''), 'keepPlaces is off' in (_en.get('says') or '')),
       (_ehead, '', '', '', True, True))
    _ec = (got.get('every offer capped') or {}).get('everyOffer') or {}
    ok_('[every offer csv] a range whose list was capped asks again with no cap for the file (%r)' % _ec.get('asked'),
        len(_ec.get('asked') or []) == 2 and 'limit=0' in (_ec.get('asked') or ['', ''])[1])

    # --- what the page opens on ---------------------------------------------
    #
    # The driver's own words: "I mostly need to see orders I have scanned today
    # to see how the market is." It opened on a week, which is both the wrong
    # question by default — a median over seven days is a fact about the month,
    # and the one being asked at the wheel is whether THIS evening is worth
    # staying out for — and the expensive one: measured against a year-sized
    # journal, a week is 279 KiB where a day is 39, and every pass this page
    # makes is over the offers in the window.
    #
    # Both halves, because the button proves only the label. A page showing
    # Today pressed while fetching a week is the same slow page with a tidier
    # sticker on it.
    for name in FEEDS:
        r = got.get(name) or {}
        eq('%s: the page opens on Today' % name, r.get('openedOn'), ['1'])
        asked = r.get('firstAsked') or ''
        # Today is not days=1: a trailing 24 hours folds last night's shift into
        # this morning's figures, and only the browser knows when the driver's
        # day began. baseWindow sends days=2 with an explicit 4am `since`.
        ok_('%s: ...and asks for it, not for a week (%r)' % (name, asked[:60]),
            'since=' in asked and 'days=7' not in asked)
        csv = r.get('csv') or ''
        ok_('%s: ...and the export points at the same window (%r)'
            % (name, csv[:60]), 'since=' in csv and 'days=7' not in csv)

    # --- a line that moves may not be called a line that did not -------------
    #
    # `stable` lets the recommended figure wander by UNSTABLE_SPREAD across the
    # six ways the recording is cut into runs, which is $6 — a fifth to a third
    # of the line itself on the targets this driver sets. The page printed "The
    # same line comes out however the recording is split into runs ... which is
    # why it is worth acting on" over all of it, in the one sentence whose job
    # is to say why the number can be trusted. This market uses the whole
    # allowance: $24 at the two shortest cuts, $30 at the other four.
    #
    # The remedy is the wording, not the threshold. A line steady to within a
    # few dollars over six different cuts is a real finding and refusing it
    # would throw away the answer; claiming it never moved is the part that was
    # not true.
    wob = (got.get('a line that moves') or {}).get('advice') or {}
    work = wob.get('working') or ''
    ok_('the wobbly market gets an answer at all', bool(work))
    ok_('...and the answer names the line (%r)' % work[-90:], '$30' in work)
    ok_('...and does not claim it came out the same however the recording '
        'is split', 'same line comes out' not in work)
    ok_('...but says where it actually went', '$24' in work and '$30' in work)
    ok_('...and by how much', '$6 spread' in work)
    ok_('...and that the figure shown is one of the six, not their average',
        'not an average' in work)
    # The strong wording is not deleted, only earned. Every other feed here is
    # too small to reach the answered state, so the case that keeps it is
    # checked against the module in tests/advice.test.js rather than through a
    # second hundred-row fixture.

    # --- what holding that line is LIKE -------------------------------------
    #
    # "Your target sits inside the best range. Nothing to change." is the right
    # answer and not one a driver can act on, because a line is a decision
    # about WAITING and nothing here said what any line costs in waiting. What
    # makes that worth showing at all: offers are not scarce. 1,140 of them
    # reached this rig over 26 hours of scanning — 43 an hour, 81% arriving
    # less than a minute after the one before, and genuinely distinct (1.1% of
    # consecutive pairs share a payout). Declining costs seconds, so the line
    # is the whole game and its price is time.
    _w = wob.get('waits') or []
    ok_('the advice says what each line costs in waiting (%r)'
        % ([c['cells'][0] for c in _w],), len(_w) >= 3)
    eq('...with exactly one of them marked as the driver\'s own',
       len([c for c in _w if c['mine']]), 1)
    ok_('...and that one is the target they set',
        _w and [c for c in _w if c['mine']][0]['cells'][0].startswith('$25'))
    ok_('...with lines either side of it, not a ladder starting somewhere else',
        _w and _w[0]['cells'][0] < _w[-1]['cells'][0]
        and not _w[0]['mine'] and not _w[-1]['mine'])
    for _c in _w:
        ok_('...every line says what share of offers clears it: %s'
            % _c['cells'][0], _c['cells'][1].endswith('%'))
        ok_('...and how long until one does: %s' % _c['cells'][0],
            re.search(r'min|hours|under a minute', _c['cells'][2]))
    # The tail, which is the column that decides whether a line is liveable at
    # all: a six-minute typical wait with a half-hour worst case is a different
    # evening from one with an eight-minute worst case.
    ok_('...and how bad the slowest one in ten gets',
        all(re.search(r'min|hours|under a minute', c['cells'][3]) for c in _w))
    # A pickier line cannot take a bigger share of what comes past. If it does,
    # the share and the wait are being read off different piles.
    _shares = [float(c['cells'][1].rstrip('%')) for c in _w]
    eq('a pickier line never takes a larger share of what came past',
       _shares, sorted(_shares, reverse=True))

    # --- what $/mi to accept, read off the record (24 Oct 2026) -----------
    #
    # Four descriptions, server.js's arithmetic (rpi/test_server.py), drawn
    # here. Each has to say how many it rests on, grey what is too thin to
    # have a spread, and say that it is not a rule.
    _pm = (got.get('per mile') or {}).get('perMile') or {}
    _ppm = _pm.get('ppm') or {}
    ok_('[per mile] where an offer\'s $/mi sits is drawn, with its count (%r)'
        % _ppm.get('head'), 'sits' in (_ppm.get('head') or '') and '23 offers' in _ppm.get('head'))
    ok_('[per mile] ...says the minimum and that it is not a line (%r)' % (_ppm.get('lead') or '')[-90:],
        'Under 8 offers' in (_ppm.get('lead') or '')
        and 'the verdict still goes by the hour' in (_ppm.get('lead') or ''))
    _pr = [(r['cls'], r['cells']) for r in _ppm.get('rows') or []]
    eq('[per mile] ...by app and trip length: an app\'s own row, its lengths seen, '
       'and too few greyed with its count and no figures',
       _pr[:5],
       [('app few', ['DoorDash', '5', '--', '--', '--', '--']),
        ('few', ['4-8 mi', '5', '--', '--', '--', '--']),
        ('app', ['Uber', '18', '$1.10', '$1.62', '$2.05', '$2.90']),
        ('', ['under 4 mi', '12', '$1.50', '$2.00', '$2.50', '$3.10']),
        ('few', ['8-12 mi', '6', '--', '--', '--', '--'])])
    eq('[per mile] ...and by time of day, in a table of its own',
       _pr[5:],
       [('app', ['DoorDash']), ('few', ['6–9pm', '5', '--', '--', '--', '--']),
        ('app', ['Uber']), ('', ['6–9pm', '15', '$1.20', '$1.70', '$2.10', '$2.80']),
        ('few', ['9pm–12', '3', '--', '--', '--', '--'])])
    _err = _pm.get('err') or {}
    ok_('[card vs real] card minutes against real, per app, with its count (%r)'
        % _err.get('head'), '9 orders put down at the door' in (_err.get('head') or ''))
    ok_('[card vs real] ...says what was left out, and that no driven miles are here (%r)'
        % (_err.get('lead') or '')[-120:],
        '2 put down by a Drop press' in (_err.get('lead') or '')
        and 'no driven miles per order' in (_err.get('lead') or ''))
    ok_('[card vs real] ...and the add-on left out, and how many were carried with another (%r)'
        % (_err.get('lead') or '')[:260],
        '1 add-on is left out, since its card\'s minutes are only what it adds'
        in (_err.get('lead') or '')
        and '3 were in the car with another order and are left out, since two clocks that '
            'overlap count the shared minutes twice' in (_err.get('lead') or ''))
    eq('[card vs real] ...the median ratio, its middle half and the minutes over',
       [r['cells'] for r in _err.get('rows') or []],
       [['DoorDash', '6', '0.90×', '0.80–1.05', '-3.0'],
        ['Uber', '3', '1.25×', '1.10–1.40', '+5.5']])
    _pr2 = _pm.get('ppmReal') or {}
    eq('[real by $/mi] real $/hr by the card\'s $/mi band, the empty band left off',
       [r['cells'] for r in _pr2.get('rows') or []],
       [['$1-1.50/mi', '2', '$15/hr'], ['$1.50-2/mi', '3', '$21/hr'],
        ['$2+/mi', '4', '$29/hr']])
    _rfg = _pm.get('refig') or {}
    ok_('[refigured] the verdicts with the measured time say they are a count, not a rule (%r)'
        % _rfg.get('head'), 'not a rule' in (_rfg.get('head') or ''))
    ok_('[refigured] ...and that the time is never worked out from the miles (%r)'
        % (_rfg.get('lead') or '')[-140:],
        'never worked out from the miles' in (_rfg.get('lead') or '')
        and '$25/hr' in (_rfg.get('lead') or '') and 'needs 5 orders' in (_rfg.get('lead') or ''))
    eq('[refigured] ...as counts each way, and an app short of orders says so',
       _rfg.get('items'),
       ['4 of 38 DoorDash offers would flip at 0.90×: 0 from accept to pass, '
        '4 pass to accept.',
        'Uber: 3 of 5 orders measured at the door, not enough to re-figure its 140 offers.'])
    # No figures: none of the four is drawn, rather than four empty headings.
    for _f in ('genuinely empty', 'took six', 'unreadable'):
        eq('[per mile] %s: none of the four tables is drawn' % _f,
           (got.get(_f) or {}).get('perMile'),
           {'ppm': None, 'err': None, 'ppmReal': None, 'refig': None})

    # --- the Targets box (30 Oct 2026) ------------------------------------
    _tg = (got.get('targets') or {}).get('targets') or {}
    eq('[targets] the box draws the server\'s lines as they come, rate and areas',
       (_tg.get('rate'), _tg.get('areas'), _tg.get('areasHead'), _tg.get('notes')),
       (_TG_LINES['rate'], _TG_LINES['areas'], True, _TG_LINES['notes']))
    ok_('[targets] ...near the top, above the list of every offer', _tg.get('aboveLog'))
    _tgn = (got.get('targets no towns') or {}).get('targets') or {}
    eq('[targets] no area lines: the areas heading hidden, the rate lines still drawn',
       (_tgn.get('areasHead'), _tgn.get('areas'), len(_tgn.get('rate') or [])), (False, [], 3))
    for _f in ('genuinely empty', 'took six', 'unreadable'):
        eq('[targets] %s: no targets sent, no box' % _f, (got.get(_f) or {}).get('targets'), None)

    # --- the cost sweep, and the sentence under it ------------------------
    #
    # What the ladder is for: the running cost is the one number on this page
    # nobody has measured, and the block says how much the answer depends on it.
    # The sentence beneath used to take the FIRST rung where the line falls
    # outside and print it as a ceiling — "only inside the range while a mile
    # costs under about $0.15" — which is a reading of a two-sided test as a
    # one-sided one. Swept over the owner's own 1,166-offer week at every
    # whole-dollar target from $5 to $45, it contradicted the table printed four
    # lines above it at 34 of the 41 targets that render the block: at 27 of
    # them nothing held anywhere and it named a cut-off regardless, and at the
    # other 7 dearer rates held. At $20 — the line the page itself recommends on
    # that week — the row marked "(yours)" read "inside" underneath it.
    _sw = (got.get('cost sweep') or {}).get('advice') or {}
    _sc = ' '.join(_sw.get('cost') or [])
    _sr = [c for c in (_sw.get('waits') or []) if '$0.' in (c['cells'][0] or '')]
    ok_('a wide enough window renders the cost sweep at all (%d rows)' % len(_sr),
        len(_sr) >= 4)
    ok_('...with the driver\'s own rate marked once',
        len([c for c in _sr if c['mine']]) == 1)
    # The sentence names rates, and it names them from the same two lists the
    # table is drawn from, so the two cannot disagree.
    _inside = [c['cells'][0].replace(' (yours)', '') for c in _sr
               if c['cells'][3] == 'inside']
    _outside = [c['cells'][0].replace(' (yours)', '') for c in _sr
                if c['cells'][3] == 'outside']
    # Both lists non-empty is what makes the check mean anything: a table that
    # is all "inside" or all "outside" takes the other two branches of the
    # sentence and says nothing about the one that was wrong.
    ok_('...and the fixture has rates on both sides (%s in, %s out)'
        % (_inside, _outside), len(_inside) >= 1 and len(_outside) >= 1)
    # ...and specifically a DEARER rate holding than one that fails, which is
    # what makes "only inside below $X" false however X is chosen.
    ok_('...with a dearer rate holding than one that does not (%s / %s)'
        % (_inside, _outside), max(_inside) > min(_outside))
    for _r8 in _inside:
        ok_('...the note names %s as a rate the line survives' % _r8, _r8 in _sc)
    for _r8 in _outside:
        ok_('...and names %s as one it does not' % _r8, _r8 in _sc)
    # The old sentence, by its shape rather than by its exact words: any claim
    # that the line holds BELOW some figure is a claim this table cannot make.
    no_('...and claims no cut-off, which is what it got wrong (%r)' % _sc[:110],
        re.search(r'only inside the range while a mile costs under', _sc))
    # ...and the fact the driver actually needs: is MY rate one of the good ones.
    _mineCell = [c for c in _sr if c['mine']]
    if _mineCell:
        _mineIn = _mineCell[0]['cells'][3] == 'inside'
        ok_('...and says which side the driver\'s own rate falls',
            ('your rows use among the first' in _sc) == _mineIn
            and ('your rows use is among the second' in _sc) != _mineIn)

    # NOTHING TICKED IS NOT AN EMPTY CAR. With no ✓ anywhere the arithmetic is
    # 0 busy hours out of 15.8, and the page announced "100% of the time it was
    # on, the car was empty" about a driver who had simply never used the tick.
    # The caveat under it was true and the headline was false, which is the
    # wrong way round: a figure whose whole content comes from the ticks cannot
    # be stated at all when there are none.
    _wc = ' '.join(wob.get('cost') or [])
    ok_('with nothing ticked the page does not claim the car was empty (%r)'
        % _wc[-170:], 'no way to tell driving from parked' in _wc)
    no_('...and states no share of the time at all',
        re.search(r'\d+% of the time', _wc))
    no_('...nor a line kept, there being no decision on record',
        'you ticked came in at a median' in _wc)
    ok_('...and names the one thing that would fill it in', '✓' in _wc)

    # ...and the same page over a window that IS ticked, which is where all
    # three of these actually earn their place.
    _tk = (got.get('a line with ticks') or {}).get('advice') or {}
    _tc = ' '.join(_tk.get('cost') or [])
    ok_('a ticked window says how much of the clock went on a job (%r)'
        % _tc[-190:], re.search(r'Of the [\d.]+ hours the rig was scanning', _tc))
    ok_('...and what share of it the car was empty',
        re.search(r'\d+% of the time it was on, the car was empty', _tc))
    # A ceiling, not a measurement: an unticked trip is indistinguishable from
    # a break, so every one of them inflates this and the page has to say so.
    # A CEILING on idleness, not a measurement, and the page must say which.
    # An unticked trip is indistinguishable from a break, so every one of them
    # inflates the figure above — and this fixture carries a 95-minute gap in
    # the middle for exactly that reason.
    ok_('...saying how far that figure could be wrong (%r)' % _tc[-160:],
        'accounted for by nothing here' in _tc)
    no_('...and not also claiming it is exact', 'it is the figure' in _tc)
    ok_('...naming what would settle it', 'did not tick looks exactly like a '
        'break' in _tc)
    ok_('...and how many stretches it rests on, not merely that some exist',
        re.search(r'\d+ stretch(es)? longer than \d+ minutes (is|are) '
                  r'accounted for by nothing here', _tc))
    # The line SET against the line KEPT, which are different numbers and only
    # one of them is in the settings. Being too picky is the failure that hides
    # itself: it looks like standards and shows up as an empty evening.
    ok_('...and the line kept against the line set',
        re.search(r'You set \$\d+/hr, and the \d+ jobs you ticked came in at a '
                  r'median of \$\d+/hr', _tc))
    ok_('...as a share of everything that came past',
        re.search(r'the top [\d.]+% of everything that came past', _tc))
    # "A job taken", not "a decision": a Passed is a decision on record too.
    ok_('...naming what it rests on, 32 decisions being not many',
        'the only record of a job taken this has' in _tc)

    # --- how strongly the ticks let those two be said ------------------------
    #
    # Asked of the words a driver reads, as a strength, at 0, 31 and 222 ticks
    # of one market — see STRENGTH. A check that the paragraph renders passes
    # on a page that prints $42.34 and "too picky" off 31 rows, which is the
    # fault; this asks what is CLAIMED.
    #
    #   kept:  'silent' (no line kept at all), 'range' (two figures), or
    #          'point' (one figure); and whether an instruction is given.
    #   idle:  'none' (no share of the clock), 'ends' (the ticked figure and
    #          the all-cleared one, named as such and not called a range —
    #          see the idle branch in journal.html for why it is not one), or
    #          'point'.
    INSTRUCT = ('The line you keep is the line you set',
                'well above the one you set', 'is below the one you set')

    def strength_of(feed):
        adv = (got.get(feed) or {}).get('advice') or {}
        text = ' '.join(adv.get('cost') or [])
        kept = ('range' if re.search(r'the line you keep is somewhere between '
                                     r'\$[\d.]+/hr and \$[\d.]+/hr', text)
                else 'point' if re.search(r'you ticked came in at a median of '
                                          r'\$[\d.]+/hr', text)
                else 'silent')
        idle = ('ends' if re.search(r'the car was empty \d+% of it counting '
                                    r'only the jobs you ticked, and \d+% if '
                                    r'every card the panel cleared', text)
                else 'point' if re.search(r'\d+% of the time it was on, the car '
                                          r'was empty', text)
                else 'none')
        return {'kept': kept, 'idle': idle,
                'instructs': any(s in text for s in INSTRUCT),
                'chosenAgainst': 'the number a line is really chosen against' in text,
                'caveats': text.count('Both rest on the same'),
                'text': text}

    st = {n: strength_of('strength %d' % n) for n in (0, 31, 222)}
    for n in (0, 31, 222):
        ok_('the advice answers on the %d-tick market (%r)'
            % (n, st[n]['text'][:60]), st[n]['text'])
    eq('the line kept is claimed silent / as a range / as a figure at 0 / 31 '
       '/ 222 ticks', [st[n]['kept'] for n in (0, 31, 222)],
       ['silent', 'range', 'point'])
    eq('...and an instruction is given at none / none / 222 ticks',
       [st[n]['instructs'] for n in (0, 31, 222)], [False, False, True])
    eq('the empty clock is claimed not at all / at its two ends / as a figure '
       'at 0 / 31 / 222 ticks', [st[n]['idle'] for n in (0, 31, 222)],
       ['none', 'ends', 'point'])
    eq('...and called "the number a line is really chosen against" only at 222',
       [st[n]['chosenAgainst'] for n in (0, 31, 222)], [False, False, True])
    # Once for both, because both rest on the same 31 rows: a caveat under each
    # would be one question answered in two places.
    eq('why neither is one figure is said once, under both, and only when it is not',
       [st[n]['caveats'] for n in (0, 31, 222)], [0, 1, 0])
    # Withheld where the range crosses a flip, not wherever there is a range.
    ag = strength_of('strength 31 agreeing')
    eq('where the whole range gives the same instruction it is given',
       [ag['kept'], ag['instructs']], ['range', True])
    ok_('...and it is the one the whole range gives (%r)'
        % ag['text'][ag['text'].find('You set'):][:200],
        'well above the one you set' in ag['text'])
    # The range at 31 is every mix of the 191 cleared cards nobody ticked, not
    # the ticked median and the all-cleared one. The first version printed
    # those two ends, and a median of the ticks plus only the cheapest cleared
    # cards falls below the all-cleared figure — on the real week $21.79
    # against $24.90 printed, the other side of the $2 rule. Worked out here
    # by brute force over the fixture, not by asking the page how: for each
    # count k the k cheapest and the k dearest, every k.
    def _med(v):
        v = sorted(v)
        h = len(v) // 2
        return v[h] if len(v) % 2 else (v[h - 1] + v[h]) / 2.0

    _rows = STRENGTH[31]
    _t = [r['pay'] / (r['minutes'] / 60.0) for r in _rows if r.get('accepted')]
    _x = sorted(r['pay'] / (r['minutes'] / 60.0) for r in _rows
                if not r.get('accepted') and r['state'] in ('go', 'warn'))
    _lo = min(_med(_t + _x[:k]) for k in range(len(_x) + 1))
    _hi = max(_med(_t + _x[len(_x) - k:]) for k in range(len(_x) + 1))
    _whole = lambda v: '%d' % int(round(v, 2) + 0.5)
    _m = re.search(r'between \$([\d.]+)/hr and \$([\d.]+)/hr', st[31]['text'])
    eq('...the kept range at 31 ticks is the lowest and highest median any mix '
       'of the unticked cleared cards gives ($%.2f to $%.2f)' % (_lo, _hi),
       _m and list(_m.groups()), [_whole(_lo), _whole(_hi)])
    _p = re.search(r'median of \$([\d.]+)/hr', st[222]['text'])
    ok_('...which reaches below the figure with every cleared card taken '
        '(%r at 222)' % (_p and _p.group(1)),
        _m and _p and int(_m.group(1)) < int(_p.group(1)))
    # The empty clock's far end at 31 is the 222 feed's own figure, since both
    # are the same rows counted as taken.
    _i = re.search(r'the car was empty (\d+)% of it counting only the jobs you '
                   r'ticked, and (\d+)%', st[31]['text'])
    _j = re.search(r'(\d+)% of the time it was on', st[222]['text'])
    ok_('...and the empty clock at 31 names the figure at 222 as its far end '
        '(%r, %r)' % (_i and _i.groups(), _j and _j.group(1)),
        _i and _j and _i.group(2) == _j.group(1))
    # ...and nothing says the clock lies between two ends that do not bound it.
    no_('...and no sentence says the truth lies between the two ends',
        'somewhere between the two ends' in st[31]['text'])

    # --- net and gross may not disagree about the same offers ----------------
    #
    # --- the runs chart shows the latest few and offers the rest ------------
    # Measured on a fortnight of offers at 800x480 before this: seventeen runs
    # on a week put "By time of day" 1,911px down the page, three panel
    # screens of bars between the headline and the chart that says which hours
    # pay. It sits after those charts now, and shows eight.
    rn = got['runs']['runs']
    fold = rn['folded']
    ok_('twelve runs are counted in the heading (%r)' % (fold['head'] or '')[:40],
        fold['head'] is not None and '12 of them' in fold['head'])
    eq('...and eight are drawn', len(fold['rows']), 8)
    ok_('...with a button naming the rest (%r)' % fold['button'],
        fold['button'] is not None and '12' in fold['button'])
    ok_('...tall enough to press in a car (%.0fpx)' % fold['height'], fold['height'] >= 44)
    opened = rn.get('opened') or {}
    eq('pressing it draws all twelve', len(opened.get('rows') or []), 12)
    eq('...the eight it showed being the latest eight',
       fold['rows'], (opened.get('rows') or [])[-8:])
    eq('...and the button says so', opened.get('pressed'), 'true')
    eq('pressing it again folds them back', len((rn.get('refolded') or {}).get('rows') or []), 8)
    few = got['few runs']['runs']['folded']
    eq('three runs are all drawn', len(few['rows']), 3)
    ok_('...with nothing to press', few['button'] is None)

    # --- the tick on a folded row is the control ----------------------------
    #
    # The end-of-shift pass the ACCEPT chip exists for: 106 rows the panel
    # said ACCEPT to on the real week, carrying 24 of its 31 ticks. Each used
    # to take opening the row, scrolling past four headings of facts, and
    # pressing "I took this" at the foot of it. Now it is the tick itself, on
    # the folded row, and a press there must post the mark for THAT row and
    # leave the list folded so the next row is where it was.
    fd = got['took six'].get('folded') or {}
    fw = fd.get('where') or {}
    # Asked by hit-testing the middle of it, not by its box: a button inside
    # a closed <details> still reports a width and height in Chromium, which
    # is how the old page's "I took this" passed a box test while folded
    # away where nobody could press it.
    ok_('a folded row has a tick a press on it reaches (%r)' % fw,
        fw.get('drawn') and fw.get('onTop'))
    ok_('...52px tall, like every control on this page (%r)' % fw.get('h'),
        (fw.get('h') or 0) >= 51.5)
    eq('...saying it is not pressed on a row nobody ticked',
       fw.get('pressed'), 'false')
    eq('one press on it marks that row taken, and nothing else, as pressed on '
       'the offers page', fd.get('marks'), [{'id': 'r10', 'accepted': True,
                                             'via': 'offers'}])
    ok_('...says so (%r)' % fd.get('undo'), 'taken' in (fd.get('undo') or ''))
    no_('...and leaves the row folded', fd.get('open'))
    # r10 had no answer before the press. `false` would be a pass now — one
    # the driver never made, which Close the shift would then stop asking
    # about and the advice would count as known.
    eq('...and Undo puts back no answer, not a pass',
       got['took six'].get('foldedUndo'),
       [{'id': 'r10', 'accepted': None, 'via': 'offers'}])
    # A row the driver ticked: the solid ✓ they are reading down the list for,
    # and a press that takes it back.
    tk = got['took six'].get('ticked') or {}
    tb = tk.get('before') or {}
    eq('a ticked row draws its tick pressed (%r)' % tb,
       [tb.get('pressed'), tb.get('on')], ['true', True])
    # Unmarks, with `null`: "that tick was wrong" is not "I passed on it",
    # which is Close the shift's Passed and a fact the advice reads.
    eq('...and one press on it unmarks that row, and nothing else',
       tk.get('marks'), [{'id': 'r3', 'accepted': None, 'via': 'offers'}])
    ok_('...says so (%r)' % tk.get('undo'), 'Unmarked' in (tk.get('undo') or ''))
    # A press the server refuses: the ✓ stays a ✓ the width it was, and the
    # failure is said where the Undo is said, and to a screen reader.
    rf = got['took six'].get('refused') or {}
    rb = rf.get('before') or {}
    ok_('a refused mark leaves the tick a ✓ (%r), the width it was (%r -> %r)'
        % (rf.get('text'), rb.get('w'), rf.get('w')),
        rf.get('text') == '✓' and rb.get('w') and rf.get('w') == rb.get('w'))
    eq('...and the row the height it was', rf.get('rowH'), rb.get('rowH'))
    ok_('...says it could not be saved (%r)' % rf.get('said'),
        'could not save' in (rf.get('said') or '').lower())
    no_('...with no Undo offered for a mark never made', rf.get('undoShown'))
    ok_('...tells a screen reader too (%r)' % rf.get('label'),
        'could not save' in (rf.get('label') or '').lower())
    no_('...and can be pressed again', rf.get('disabled'))

    # --- [offers tick] the ✓ and the order in the car ------------------------
    #
    # The owner's decision of 19 Oct 2026 (server.js offersTickHolds). The row
    # of the order in the car says "in car", whoever took it, and nothing
    # else does; the bar says what each ✓ did to the car.
    ic = got.get('in the car') or {}
    eq('[offers tick] the row of the order in the car says "in car", and no other',
       ic.get('inCar'), ['r3'])
    for size in ('1024x600', '360x640'):
        f = (ic.get('fits') or {}).get(size) or {}
        f3, f4 = f.get('r3') or {}, f.get('r4') or {}
        ok_('[offers tick] ...beside the ✓ at %s, overflowing no more than a ticked row '
            'without it, the ✓ still pressable (%r)' % (size, f),
            f3.get('tagIn') and f4.get('over') is not None
            and (f3.get('over') or 0) <= f4['over'] and (f3.get('side') or 0) <= 0
            and f3.get('tickOnTop'))
    ih = ic.get('held') or {}
    eq('[offers tick] a ✓ that put the order in the car posts the mark as before',
       ih.get('marks'), [{'id': 'r8', 'accepted': True, 'via': 'offers'}])
    ok_('[offers tick] ...and says it is in the car now (%r)' % ih.get('said'),
        'taken' in (ih.get('said') or '') and 'in the car now' in (ih.get('said') or ''))
    il = ic.get('later') or {}
    ok_('[offers tick] a ✓ after a later Took says it was recorded only, and why (%r)'
        % il.get('said'),
        'Recorded only' in (il.get('said') or '')
        and 'taken after this card' in (il.get('said') or '') and il.get('undoShown'))
    io = ic.get('old') or {}
    ok_('[offers tick] a ✓ on an old card says it was recorded only (%r)' % io.get('said'),
        'Recorded only' in (io.get('said') or '') and 'too long ago' in (io.get('said') or ''))
    # --- [in car list] the orders the server holds, at the top -------------
    for size in ('1024x600', '360x640'):
        f = (ic.get('incar') or {}).get(size) or {}
        eq('[in car list] at %s the section lists the order held: pay, app, street, '
           'drops, the end\'s state' % size, f.get('lines'),
           ['$12.50 \u00b7 uber \u2192 4821 Kestrel Dr \u00b7 2 drops \u00b7 \u25cf armed'])
        eq('[in car list] ...with one control, Drop, at %s' % size, f.get('buttons'), ['Drop'])
        ok_('[in car list] ...fitting at %s: no sideways scroll, Drop inside the box, '
            'on top and 44px or more (%r)' % (size, f),
            f.get('shown') and (f.get('side') or 0) <= 0 and f.get('inBox')
            and f.get('dropOnTop') and (f.get('dropH') or 0) >= 44)
    idr = ic.get('incarDropped') or {}
    eq('[in car list] Drop posts the panel\'s own Drop: a bare POST /api/delivered',
       idr.get('drops'), [{'method': 'POST', 'body': None}])
    no_('[in car list] ...and the section is gone once the server holds nothing',
        idr.get('shown'))
    eq('[in car list] ...and so is the row\'s "in car" tag', idr.get('tags'), 0)
    eq('[offers tick] the "in car" tag stands in place of the row\'s other tags, which '
       'come back once the order leaves the car',
       (ic.get('otherTags'), ic.get('otherTagsAfter')), ([], ['stacked on']))
    ok_('[offers tick] ...and stands beside the ✓, the next thing after it',
        ic.get('tagBesideTick') is True)
    eq('[in car list] four in the car: each line in the panel\'s words — by place, at the '
       'door, why not in its first three words for an add-on with no dropoff, by street',
       ic.get('incarFour'),
       ['$9.50 · doordash → 12 Wren St · ● armed by place',
        '$7.00 → 77 Birch Ln · at door',
        '+$5.00 → ? · no house number',
        '$4.00 → 306 Elm Ct · ● armed by street'])
    _isc = ic.get('incarScroll') or {}
    ok_('[in car list] opened at #incar with the page scrolled down, the section is scrolled '
        'to the top of the glass once it shows, just under the sticky tab row, not behind it (%r)' % (_isc,),
        (_isc.get('before') or 0) > 200 and _isc.get('top') is not None
        and _isc.get('navBottom') is not None and _isc['navBottom'] <= _isc['top'] <= _isc['navBottom'] + 20)
    eq('[in car list] ...Drop on one of them sends its holdId, as the panel\'s chooser does',
       ic.get('incarFourDrop'), ['{"holdIds":["r2@2"]}'])
    eq('[in car list] ...and a Drop the server refuses says so and can be pressed again',
       ic.get('incarRefused'), {'text': 'could not drop', 'disabled': False})
    ok_('[in car list] with nothing held the section is hidden',
        got['took six'].get('incarHidden') is True)
    ip = ic.get('putDown') or {}
    eq('[offers tick] the ✓ taken back on the order in the car posts the take-back',
       ip.get('marks'), [{'id': 'r3', 'accepted': None, 'via': 'offers'}])
    ok_('[offers tick] ...and says it was put down (%r)' % ip.get('said'),
        'Unmarked' in (ip.get('said') or '') and 'Put down' in (ip.get('said') or ''))

    # --- a mark leaves the row where it was -------------------------------
    mk = got['took six'].get('mark') or {}
    eq('an opened row has one mark control, not two', mk.get('buttons'), 1)
    ok_('the row acted on was opened and scrolled to before the mark',
        mk.get('before') and mk['before'].get('y', 0) > 0)
    ok_('the mark was made (%r)' % mk.get('undo'), 'taken' in (mk.get('undo') or ''))
    ok_('...with its Undo offered, after a refused mark hid it', mk.get('undoShown'))
    ok_('...and the row is still open afterwards', mk.get('open'))
    ok_('...and still on screen (top %r of %r)' % (mk.get('top'), mk.get('inner')),
        mk.get('top') is not None and 0 <= mk['top'] < (mk.get('inner') or 0))

    # --- Close the shift --------------------------------------------------
    #
    # 31 of the owner's 1,166 offers carry a tick, and a card passed on is the
    # same row as a job taken and never ticked — so the advice has to print
    # the line kept as a range over every mix of the 191 cleared cards nobody
    # marked. This asks about them, parked: the newest day's ACCEPT and CLOSE
    # CALL cards with no answer, Took or Passed. See REVIEW for the feed.
    rv = (got.get('close the shift') or {}).get('review') or {}
    r0 = rv.get('folded') or {}
    STANDS = '%d ticked, %d passed, %d still unlabelled'
    no_('Close the shift is up on a day with cleared cards', r0.get('hidden'))
    ok_('...folded to one line until pressed, so the log stays where it was',
        r0.get('open') is False)
    ok_('...and that line says how the asking stands (%r)' % r0.get('says'),
        STANDS % (2, 1, 3) in (r0.get('says') or ''))
    # "Ticked" is the day header's ✓, a PASS card the driver took included:
    # two lines on one page about one day's ticks give one number.
    _hdr = [d for d in (got.get('close the shift') or {}).get('days') or []
            if (rv.get('names') or ['?', '?'])[1] in d]
    _said = re.search(r'(\d+) ticked', r0.get('says') or '')
    _tick = re.search('✓ (\\d+)', _hdr[0] if _hdr else '')
    eq('...its "ticked" the day header\'s ✓ for the same day (%r)' % (_hdr[:1],),
       [_said and _said.group(1), _tick and _tick.group(1)], ['2', '2'])
    # The rest of the window's unanswered cards: p1, the day before. Said on
    # the folded line, so a day that is the tail of a night cannot pass for
    # all there is to ask.
    ok_('...and how many more wait on other days in the window (%r)' % r0.get('says'),
        '· 1 more on another day' in (r0.get('says') or ''))
    r1 = rv.get('opened') or {}
    _p1day, _qday = rv.get('names') or ['?', '?']
    eq('...with the day before a press away, named with how many it still has open',
       [(s['text'], s['off']) for s in r1.get('steps') or []][:1],
       [('‹ %s · 1 unlabelled' % _p1day, False)])
    eq('...and no later day to step to from the newest, the 2096 row\'s included',
       [(s['text'], s['off']) for s in r1.get('steps') or []][1:], [('', True)])
    ok_('...the step a 52px target (%r)' % [s['h'] for s in r1.get('steps') or []],
        r1.get('steps') and r1['steps'][0]['h'] >= 51.5)
    # Kept in its place, unseen, so the step beside it does not widen into the
    # space and move under a thumb pressing it again.
    _ends = [(s['seen'], round(s['w'])) for s in r1.get('steps') or []]
    ok_('...the end with no day beyond it holding its half of the row, unseen (%r)' % _ends,
        len(_ends) == 2 and _ends[0][0] and not _ends[1][0]
        and _ends[1][1] > 0 and abs(_ends[0][1] - _ends[1][1]) <= 1)
    ok_('...opens on a press of that line', r1.get('open'))
    ok_('...which is a 52px target (%r)' % rv.get('lineH'), (rv.get('lineH') or 0) >= 51.5)
    eq('it asks about the newest day\'s unanswered ACCEPT and CLOSE CALL cards, '
       'newest first, and nothing else',
       [r['id'] for r in r1.get('rows') or []], ['q1', 'q2', 'q7'])
    _q1 = ((r1.get('rows') or [{}])[0].get('text')) or ''
    ok_('...each saying when, what it paid, how long, how far and where from (%r)'
        % _q1, all(s in _q1 for s in ((rv.get('clock') or ['?', '?'])[1], '$14.00',
                                       '25 min', '6.0 mi', 'Zaxbys, Belvan Rd')))
    # Each figure one unbreakable piece, so a narrow screen wraps the line
    # between figures and never leaves "25" at the end of one line and "min"
    # at the start of the next. (test_layout holds the figures to the box.)
    _f1 = (r1.get('rows') or [{}])[0].get('figs') or ''
    ok_('...each figure kept in one piece when the line wraps (%r)' % _f1,
        '25 min' in _f1 and '6.0 mi' in _f1)
    eq('...with neither answer pressed on a card nobody answered for',
       [(r['took'], r['passed']) for r in r1.get('rows') or []], [('false', 'false')] * 3)
    ok_('...each answer 52px tall (%r)' % [r['h'] for r in r1.get('rows') or []],
        r1.get('rows') and all(r['h'] >= 51.5 for r in r1['rows']))
    _lead = r1.get('lead') or ''
    ok_('...naming the card it asks about that carries no verdict (%r)' % _lead[:160],
        '1 with no verdict on record' in _lead)
    ok_('...and the first and last card of the day it covers (%r)' % (rv.get('clock'),),
        rv.get('clock') and all(c in _lead for c in rv['clock']))

    r2 = rv.get('passed') or {}
    eq('Passed posts a pass for that card and says the review made it',
       r2.get('marks'), [{'id': 'q2', 'accepted': False, 'via': 'review'}])
    ok_('...counted as passed (%r)' % r2.get('says'), STANDS % (2, 2, 2) in (r2.get('says') or ''))
    # Kept on the list with its answer showing. The next card moving into the
    # place just pressed is how a second press lands on the wrong job.
    eq('...and the card stays where it was, with Passed pressed',
       [(r['id'], r['took'], r['passed']) for r in r2.get('rows') or []],
       [('q1', 'false', 'false'), ('q2', 'false', 'true'), ('q7', 'false', 'false')])
    ok_('...and the bar names the card (%r)' % r2.get('undo'),
        'passed' in (r2.get('undo') or '') and '$11.00' in (r2.get('undo') or ''))
    r3 = rv.get('withdrawn') or {}
    eq('Passed pressed again takes the answer back, rather than repeating it',
       r3.get('marks'), [{'id': 'q2', 'accepted': None, 'via': 'review'}])
    ok_('...back to unlabelled (%r)' % r3.get('says'), STANDS % (2, 1, 3) in (r3.get('says') or ''))
    r4 = rv.get('took') or {}
    eq('Took posts a tick for that card',
       r4.get('marks'), [{'id': 'q1', 'accepted': True, 'via': 'review'}])
    ok_('...counted as ticked (%r)' % r4.get('says'), STANDS % (3, 1, 2) in (r4.get('says') or ''))
    r5 = rv.get('undone') or {}
    eq('Undo after a first answer puts back no answer, not a pass',
       r5.get('marks'), [{'id': 'q1', 'accepted': None, 'via': 'review'}])
    ok_('...and the counts are what they were (%r)' % r5.get('says'),
        STANDS % (2, 1, 3) in (r5.get('says') or ''))
    r6 = rv.get('switched') or {}
    eq('Took on a card marked Passed changes the answer',
       r6.get('marks'), [{'id': 'q2', 'accepted': True, 'via': 'review'}])
    r7 = rv.get('switchUndone') or {}
    eq('...and Undo puts the pass back exactly',
       r7.get('marks'), [{'id': 'q2', 'accepted': False, 'via': 'review'}])

    # A day back. On the owner's week the newest day was the 29 offers after
    # 4am, and the 86 cards of the night they ended could not be reached from
    # any window; a step back is how they are.
    ok_('the day before is pressed by the pointer where it is drawn',
        (rv.get('backAt') or {}).get('onTop'))
    rbk = rv.get('back') or {}
    eq('a step back asks about that day\'s unanswered cards instead',
       [r['id'] for r in rbk.get('rows') or []], ['p1'])
    ok_('...its line naming that day and how the asking stands there, and what '
        'is still open on the newest (%r)' % rbk.get('says'),
        all(s in (rbk.get('says') or '') for s in (
            _p1day, STANDS % (0, 0, 1), '· 2 more on another day')))
    eq('...with no day before it, and the newest a press away',
       [(s['text'], s['off']) for s in rbk.get('steps') or []],
       [('', True), ('%s · 2 unlabelled ›' % _qday, False)])
    # Every answer reloads the window. A section that went back to the newest
    # day each time would put another day's card under the next press.
    rp = rv.get('backPassed') or {}
    eq('Passed there posts a pass for that card',
       rp.get('marks'), [{'id': 'p1', 'accepted': False, 'via': 'review'}])
    ok_('...and the reload leaves the section on the day stepped to (%r)' % rp.get('says'),
        _p1day in (rp.get('says') or '') and STANDS % (0, 1, 0) in (rp.get('says') or '')
        and [(r['id'], r['passed']) for r in rp.get('rows') or []] == [('p1', 'true')])
    ok_('the newest day is pressed by the pointer where it is drawn',
        (rv.get('onAt') or {}).get('onTop'))
    rfw = rv.get('forward') or {}
    ok_('...and a step forward comes back to it (%r)' % rfw.get('says'),
        _qday in (rfw.get('says') or '')
        and [r['id'] for r in rfw.get('rows') or []] == ['q1', 'q2', 'q7'])
    # ...and the log's hide, which is the offers page's own surface.
    ok_('the log\'s hide was pressed on the day before', rv.get('hideAt'))
    eq('...and says it was pressed on the offers page',
       (rv.get('hid') or {}).get('marks'), [{'id': 'p1', 'hidden': True, 'via': 'offers'}])

    # Where there is nothing to ask, it says so rather than vanishing; where
    # nothing in the window can be counted, it is not there at all.
    ok_('a day the panel cleared nothing on says so (%r)' % got['leg'].get('review'),
        'cleared nothing' in (got['leg'].get('review') or ''))
    eq('a window with nothing countable has no Close the shift',
       got['all aside'].get('review'), None)

    # --- the later window wins ------------------------------------------
    rc = got['took six'].get('race') or {}
    eq('after 7 days then Today, Today is the window pressed', rc.get('pressed'), ['1'])
    eq('...and the rows on the page are today\'s (none)', rc.get('rows'), 0)
    eq('...with no day headers from the week', rc.get('days'), 0)
    ok_('...and the empty state, not the week\'s headline (%r)' % (rc.get('headline') or '')[:40],
        rc.get('nothing') is not None and 'cleared the line' not in (rc.get('headline') or ''))
    eq('...and no chart scale left over', rc.get('scale'), '')
    # 'took six' put Close the shift up; an empty window must take it down,
    # or the week's questions stand over a day with no offers in it.
    eq('...and no Close the shift left over from the week',
       [rc.get('review'), rc.get('reviewRows')], [False, 0])

    # --- a window that cannot be fetched leaves nothing of the last one -----
    fl = got['took six'].get('failed') or {}
    wr = fl.get('withRows') or {}
    ok_('with rows on the page there is a pairing, a search sentence and a scale',
        wr.get('pairs') and wr.get('note') and wr.get('scale'))
    dn = fl.get('down') or {}
    ok_('the apology is up (%r)' % dn.get('nothing'), 'Cannot reach' in (dn.get('nothing') or ''))
    ok_('...with no pairing under it', not dn.get('pairs'))
    ok_('...no search sentence', not dn.get('note'))
    # Its buttons post marks by id against rows this page can no longer show.
    ok_('...no Close the shift, where it was up with the rows (%r -> %r, %r rows)'
        % (wr.get('review'), dn.get('review'), dn.get('reviewRows')),
        wr.get('review') and not dn.get('review') and dn.get('reviewRows') == 0)
    eq('...no chart scale', dn.get('scale'), '')
    eq('...and a chip brings nothing back', fl.get('chipped'), 0)

    # --- the dot is the verdict the row records ---------------------------
    dz = got['dots']
    passing = [d for d in (dz['dots'].get('no') or []) if not d['aside']]
    ok_('the PASS chip lists rows', bool(passing))
    eq('...and every one of them wears a PASS dot', sorted(set(d['dot'] for d in passing)), ['no'])
    accepting = [d for d in (dz['dots'].get('go') or []) if not d['aside']]
    eq('...as every row under ACCEPT wears an ACCEPT dot',
       sorted(set(d['dot'] for d in accepting)), ['go'])
    ranked = dz['ranked'].get('perHour') or []
    ok_('Best $/hr does not lead with the set-aside misread (%r)' % ranked[:2],
        ranked and ranked[0] != 'r104')
    eq('...which is last', ranked[-1] if ranked else None, 'r104')
    eq('...and last under Highest pay too', (dz['ranked'].get('pay') or [None])[-1], 'r104')
    ok_('the find box does not ask the phone for a keypad with no letters (%r)'
        % dz.get('findKeyboard'), dz.get('findKeyboard') not in ('decimal', 'numeric'))

    # Six taken offers, $10.00 each with $2.00 of running cost: $48.00 net,
    # $60.00 gross. The headline was already net; the day header was not, and
    # any rendered "✓ N for $X" guarantees the headline is above it, so the
    # two were never apart.
    took = got['took six']
    ok_('the headline names what was taken (%r)' % (took['headline'] or '')[:70],
        'marked' in (took['headline'] or ''))
    ok_('...net, and saying so',
        '$48.00' in took['headline'] and 'after running costs' in took['headline'])
    no_('...and not the gross total', '$60.00' in took['headline'])
    ok_('there is a day header to compare it with', bool(took['days']))
    day = ' '.join(took['days'])
    ok_('the day header agrees with the headline about the same six (%r)'
        % day[-60:], '\u2713 6 for $48.00' in day)
    # ...and names them as marked, in the panel's words. "took 6" read as the
    # day's takings; it is the count of ticks, and the headline above it
    # already says "You marked". The panel's shift line says the same thing
    # about the same rows with the same glyph.
    no_('...as ticks, not as "took"', 'took 6' in day)
    no_('...rather than quoting the gross figure beside a net rate',
        '$60.00' in day)
    # The whole line, not only the half that was wrong: the median beside these
    # totals is net, and a line carrying a net rate and gross money is the
    # fault its own comment names.
    no_('nothing else on the day line is gross either', '$120.00' in day)
    ok_('...the offered total is net too ($96 of $120)', '$96.00' in day)

    # --- an unreadable journal is not a quiet week ---------------------------
    blind = got['unreadable']
    ok_('an unreadable journal says so in the headline (%r)'
        % (blind['headline'] or '')[:70],
        'could not be read' in (blind['headline'] or ''))
    ok_('...and in the panel', 'could not be read' in (blind['nothing'] or ''))
    # The claim that was being made instead. It sends a driver to debug a
    # camera that is working, over a file that is sitting on disk intact.
    no_('...and never claims the rig is reading nothing',
        'reading nothing' in ((blind['headline'] or '') + (blind['nothing'] or '')))
    ok_('...with the server\'s own reason kept',
        any('EACCES' in c for c in blind['caveats']))
    # The notes were blanked on this path, which is the one path where the note
    # IS the explanation for the emptiness above it.
    ok_('...and the notes are not thrown away', len(blind['caveats']) > 1)
    # No row to read a cost per mile off, so nothing is said about one.
    no_('...and nothing is invented about running costs',
        any('running cost' in c for c in blind['caveats']))

    # --- a window that is entirely hidden is not an empty one ----------------
    hid = got['all hidden']
    ok_('a hidden-only window says what is hiding the rows (%r)'
        % (hid['nothing'] or '')[:70], 'hidden' in (hid['nothing'] or ''))
    no_('...and does not blame the camera',
        'reading nothing' in (hid['nothing'] or ''))
    ok_('...and the count reaches the notes',
        any('4 offers are hidden' in c for c in hid['caveats']))

    # --- and a genuinely empty one still reads as it did ---------------------
    #
    # The point of the two branches above is that this one keeps its wording.
    # A page that hedged every empty state would have lost the message that is
    # right when the rig really has read nothing.
    empty = got['genuinely empty']
    ok_('an empty journal still says the scanner has recorded nothing (%r)'
        % (empty['nothing'] or '')[:70],
        'No offers recorded yet' in (empty['nothing'] or ''))
    ok_('...and still sends the driver to the live view',
        'reading nothing' in (empty['nothing'] or ''))
    eq('...with no rows listed', empty['rows'], 0)

    # --- offers that arrived while a ticked job was running ------------------
    #
    # Only the positive case is ever stated. This can see ticked jobs and
    # nothing else, and 49 ticks across eight days of the driver's own record is
    # plainly not every job worked — so an unmarked row means "no ticked job was
    # running", never "you were free". Measured over the seven exports, the
    # share that looks busy tracks how hard the driver was ticking rather than
    # how busy they were: 3.5% of offers on the three days carrying one to three
    # ticks, 27.7% on the four days carrying ten or eleven.
    busy = got['busy']
    arr = busy['arrivals']
    eq('every seeded row is listed', len(arr), 6)
    inside = [a for a in arr if a['arrived']]
    eq('the three offers inside the ticked job are marked', len(inside), 3)
    ok_('...saying how far into it they arrived (%r)'
        % (inside[0]['arrived'] or '')[:60],
        all('min into a job you ticked at' in (a['arrived'] or '') for a in inside))
    # The strongest thing to get wrong: the driver demonstrably took this one.
    stacks = [a for a in arr if 'stacked on' in a['tags']]
    eq('the one inside the window that was itself ticked is a stack', len(stacks), 1)
    ok_('...and says so rather than calling it unavailable',
        'you ticked this one too' in (stacks[0]['arrived'] or ''))
    during = [a for a in arr if 'during a job' in a['tags']]
    eq('...and the other two are marked plainly', len(during), 2)
    # No chip and no row is the whole of what is said about the rest. A page
    # that wrote "you were free" here would be wrong on about 130 rows of the
    # driver's own record, concentrated on the days somebody forgot to tick.
    silent = [a for a in arr if not a['arrived']]
    eq('the rest say nothing at all', len(silent), 3)
    no_('...and never claim the driver was free',
        any('free' in ' '.join(a['tags']).lower() for a in arr))
    # ...and the note that stops the silence being read as its opposite.
    ok_('the note says what the marking is worked out from',
        any('no ticked job was running, not that you were free' in c
            for c in busy['caveats']))
    # With nothing ticked the feature has said nothing, and a note about it
    # would be noise on every window that has no ticks in it.
    no_('...and it stays away when nothing is ticked',
        any('during a job' in c for c in got['unreadable']['caveats']))

    # --- the stacking record reaches the page --------------------------------
    ok_('the second-jobs section appears when there are pairings (%r)'
        % (took['pairsHead'] or '')[:60],
        'Second jobs' in (took['pairsHead'] or ''))
    ok_('...saying which way the panel went (%r)' % (took['pairsLead'] or '')[:70],
        'take it' in (took['pairsLead'] or ''))
    # ...and counting a row whose verdict was never the panel's separately.
    #
    # recordPairing computed every pair's state against a target of zero for as
    # long as it read the driver's settings off the offer line, which has never
    # carried them — so those rows all say 'go' whatever the panel said, and
    # they are all still on disk. Reporting them as "take it" is this page
    # putting words in the panel's mouth; dropping them would hide how much of
    # the record cannot be graded. Named instead.
    ok_('...and naming the pairings whose verdict was not kept',
        'not recorded' in (took['pairsLead'] or ''))
    ok_('...without counting them as a verdict the panel gave (%r)'
        % (took['pairsLead'] or '')[:70],
        'take it <b>1</b>' in (took['pairsLead'] or '')
        or 'take it 1' in (took['pairsLead'] or ''))
    # ...and the row itself, not only the tally above it. This is the line a
    # driver reads when grading one decision, and it is where the wrong word
    # does the damage: "Called it: take it" about a pairing whose verdict was
    # computed against a target of zero.
    _said = took.get('pairSaid') or []
    eq('both pairings are listed', len(_said), 2)
    _judged = [t for t in _said if 'take it' in t]
    _unjudged = [t for t in _said if 'not recorded' in t]
    eq('...the one whose verdict was kept says what the panel called it',
       len(_judged), 1)
    eq('...and the one whose verdict was not says so instead', len(_unjudged), 1)
    ok_('...explaining why, rather than leaving two words on their own',
        _unjudged and 'was not kept' in _unjudged[0])
    # The pair's own figures are unaffected and must still be there: what was
    # lost is the verdict, not the money.
    ok_('...while the pair\'s own figures are still shown',
        _unjudged and '17.4' in _unjudged[0])
    # ...and its dot. It took `stack.state` straight, so the row whose words
    # said "not recorded" sat under a green dot saying take it.
    eq('...and no verdict colour on it either',
       (took.get('pairDots') or ['', None])[1], '')
    for name in ('unreadable', 'all hidden', 'genuinely empty'):
        eq('...and staying away when there are none: %s' % name,
           got[name]['pairsHead'], None)

    # --- a pair row written after the pair line lost its colour --------------
    #
    # recordPairing still writes `stack.state`, the pair's arithmetic against
    # the target, and the panel no longer draws it. Read as what the panel
    # said, the one row this fixture is built round — arithmetic 'go', a PASS
    # on the glass — comes back as "Called it: take it" on the page the driver
    # grades the panel by, which is the green under a PASS the colour came off
    # for. The row's `stackShown: false` is what tells it apart from the rows
    # before, on which the colour was what the panel said.
    era = got['pair era']
    _era = era.get('pairSaid') or []
    eq('the three pairings of the new kind are listed', len(_era), 3)
    ok_('a pair whose arithmetic was green under a PASS is called what the '
        'panel said (%r)' % (_era[:1] and _era[0][_era[0].find('Called it'):][:30],),
        _era and re.search(r'Called it\s*pass', _era[0]) is not None)
    ok_('...not what the colour it no longer draws would have said',
        _era and not re.search(r'Called it\s*take it', _era[0]))
    ok_('...and the tally counts it as a pass (%r)' % (era['pairsLead'] or '')[:70],
        re.search(r'pass (<b>)?1\b', era['pairsLead'] or '') is not None
        # ...and the one "take it" is the row whose headline said it.
        and re.search(r'take it (<b>)?1\b', era['pairsLead'] or '') is not None)
    eq('...with its dot in the colour of what was said',
       (era.get('pairDots') or [None])[0], 'no')
    ok_('a pair from a scanner that sent no verdict says it was not kept',
        len(_era) > 1 and re.search(r'Called it\s*not recorded', _era[1])
        and 'did not send its verdict' in _era[1])
    eq('...and its dot says nothing', (era.get('pairDots') or [None, None])[1], '')

    # --- a pair judged with two orders in the car ----------------------------
    #
    # Its range is the card against the first order alone ("vs ① only" on the
    # panel), so grading it against what the driver did would grade a
    # question the panel did not answer. Listed, counted on its own, and left
    # out of the tally: the tally is the one above's exactly.
    two = got['pair two held']
    eq('the offers page skips a pair judged with two orders in the car when grading',
       (re.sub(r'<[^>]+>', '', era['pairsLead'] or '').split('. ')[0],
        len(two.get('pairSaid') or [])),
       (re.sub(r'<[^>]+>', '', two['pairsLead'] or '').split('. ')[0], 4))
    ok_('...and says how many it left out (%r)' % (two['pairsLead'] or '')[:90],
        re.search(r'(<b>)?1(</b>)? with two orders already in the car, not graded',
                  two['pairsLead'] or '') is not None)
    # ...and since Stage 6 a row's range is against both orders (`stack.over`
    # on the row), so "weighed against the first alone" is no longer true of
    # every such row. The grading is unchanged — still left out, still the
    # same tally — and the sentence says which each was.
    both = got['pair two held both']
    mixed = got['pair two held mixed']
    _lead = lambda g: re.sub(r'<[^>]+>', '', g.get('pairsLead') or '')
    eq('a two-order pair written since Stage 6 is still not graded, and the page says it '
       'was weighed against both',
       (_lead(both).split('. ')[0], len(both.get('pairSaid') or []),
        re.search(r'1 with two orders already in the car, not graded: each was weighed '
                  r'against both', _lead(both)) is not None,
        'first alone' in _lead(both)),
       (_lead(era).split('. ')[0], 4, True, False))
    eq('...and with both kinds of row on the page it says how many of each',
       (_lead(mixed).split('. ')[0],
        re.search(r'2 with two orders already in the car, not graded: 1 weighed against '
                  r'the first alone, 1 against both', _lead(mixed)) is not None),
       (_lead(era).split('. ')[0], True))
    ok_('a pair with no range under a headline that answered says what it said',
        len(_era) > 2 and re.search(r'Called it\s*take it', _era[2]))
    ok_('...and names the missing range rather than a missing answer',
        len(_era) > 2 and 'no range' in _era[2] and 'no answer' not in _era[2])

    # --- the one claim on a pairing that is made without a hedge -------------
    #
    # "Beats finishing what you have" is the half of the stacking answer that
    # does not depend on geography, so it is the only clause stated flat — and
    # it has three values, not two. `sure` false is the claim made and
    # answered no; `sure` null is the claim WITHHELD, because the offer card
    # printed no chargeable distance and so the pair's rate is a ceiling while
    # the rate it would be held against is net. The page had two branches and
    # printed the withheld case as "no — the worst end is below finishing
    # alone", which is the opposite of what was withheld: on the (held,
    # gross-offer) pairs drawable from the owner's own week, 77.4% have
    # worst >= alone.
    #
    # Read off the rows rather than a tally, because the wrong sentence is on
    # the row. All three must be distinguishable or the fix is not a fix: a
    # page that printed nothing for the withheld case would pass a check that
    # only looked for the absence of the no.
    _claims = got['stack claim']['pairSaid'] or []
    eq('the three pairings are listed', len(_claims), 3)
    _yes = [t for t in _claims if 'yes, even sharing no road at all' in t]
    _no = [t for t in _claims if 'the worst end is below finishing alone' in t]
    _held = [t for t in _claims if 'not said' in t]
    eq('a costed pair that clears says so flat', len(_yes), 1)
    eq('...a costed pair that does not is told it does not', len(_no), 1)
    eq('...and the pair whose offer printed no distance gets neither',
       len(_held), 1)
    _held_said = _held[0][_held[0].find('not said'):][:120] if _held else ''
    ok_('...but is told why, rather than left silent (%r)' % _held_said,
        'ceiling' in _held_said)
    # The three are three different rows. Without this, one row carrying all
    # three phrases would satisfy every count above.
    eq('...and they are three different pairings',
       len(set([_yes[0] if _yes else 'a', _no[0] if _no else 'b',
                _held[0] if _held else 'c'])), 3)

    # --- what was taken, against what the panel had said about it ------------
    #
    # Read in one direction only. Every row behind these bars is ticked, so the
    # denominator is a set of jobs somebody said they worked; the other
    # direction — "of what it cleared, how much did you take" — would divide by
    # a pile that is mostly rows nobody pressed a button on.
    v = got['verdicts']
    bars = {b['label']: b for b in v['took']}
    ok_('the taken chart appears once something is ticked (%r)'
        % (v['tookHead'] or '')[:70], v['tookHead'] is not None)
    eq('...with one bar per verdict the panel can give', len(v['took']), 3)
    eq('...ACCEPT is the two cleared jobs', bars.get('ACCEPT', {}).get('n'), '2')
    # $30 and $36 interpolate to $33. A bar built from the wrong pile would not
    # land here: CLOSE is $24 and PASS is $18.
    eq('...at their own median, not the page\'s',
       bars.get('ACCEPT', {}).get('amount'), '$33')
    eq('...CLOSE is the two it hedged', bars.get('CLOSE', {}).get('n'), '2')
    eq('...at $24', bars.get('CLOSE', {}).get('amount'), '$24')
    # The one that matters most. Taking a job the panel said to pass is the
    # decision the target exists to inform, and what it paid is the answer.
    eq('...PASS is the one taken against the advice',
       bars.get('PASS', {}).get('n'), '1')
    eq('...and says what that one paid', bars.get('PASS', {}).get('amount'), '$18')
    # Six ticked, five countable: a heading printing five under a page that
    # counts six ticks is two numbers on one screen that do not add up.
    ok_('...and the heading reconciles the ticks it could not count (%r)'
        % (v['tookHead'] or '')[-60:],
        '5 of 6 you ticked that could be counted (1 set aside)'
        in (v['tookHead'] or ''))
    # A verdict nobody recorded is not a fourth kind of advice, so the bar for
    # it stays away unless something is actually in it.
    no_('...with no empty fourth bar', 'no verdict' in ' '.join(
        b['label'] for b in v['took']))
    # ...and rows written before the verdict was recorded are not dropped: the
    # older fixture carries no `state` at all and its six ticks must still be
    # somewhere, or the chart and the headline disagree about the same offers.
    tookbars = {b['label']: b for b in took['took']}
    eq('rows with no recorded verdict get their own bar',
       tookbars.get('no verdict', {}).get('n'), '6')
    eq('...and the three real verdicts still show, empty',
       [tookbars.get(k, {}).get('n') for k in ('ACCEPT', 'CLOSE', 'PASS')],
       ['0', '0', '0'])
    # Nothing ticked is not "you took nothing". It is a driver who has never
    # pressed the button, and three empty bars would be a claim about their
    # shift made out of the absence of one.
    for name in ('unreadable', 'all hidden', 'genuinely empty'):
        eq('...and the section stays away with nothing ticked: %s' % name,
           got[name]['tookHead'], None)

    # --- what the search found, and what it was worth ------------------------
    #
    # The figures at the top of the page are the whole window's and do not move
    # when the box is typed into. "Do the Wennamocket runs pay?" is the question
    # somebody types a place in to ask, and the answer used to be a filtered
    # list and nothing else.
    s = got['searchable']['searches']
    chatt = s['wennamocket']['note'] or ''
    eq('a search narrows the list', s['wennamocket']['rows'], 5)
    ok_('...and says how many of how many (%r)' % chatt[:60],
        '5 of 9 offers match "wennamocket"' in chatt)
    # Over the four that could be counted, never the five that matched: with
    # the misread $84 back in, [$24, $24, $30, $30, $84] has a median of $30.
    ok_('...with the median of what it found, not the page\'s (%r)' % chatt[-90:],
        'Typical $27/hr across the 4 that could be counted' in chatt)
    # ...and the same set again. Counting the misread one would make it three.
    ok_('...and how many of those cleared the line',
        '2 of them clearing $25/hr' in chatt)
    # Net, like every figure on this page: $12.00 and $10.00 of pay, $2.00 of
    # running cost off each. The driver ticked a third — they took that job —
    # but the scanner misread the card, so its $28.00 is not money this page
    # will claim they earned.
    ok_('...and what was worked out of them, net (%r)' % chatt[-60:],
        'You marked 2 of them as taken, worth $18.00' in chatt)
    # A median of one offer is that offer. Calling it typical invites it to be
    # read as a pattern, which one job is not.
    one = s['tibby']['note'] or ''
    eq('a search matching one offer finds one', s['tibby']['rows'], 1)
    ok_('...and names it as a single job rather than a typical one (%r)'
        % one[-70:],
        'The one of them that could be counted paid $36/hr' in one)
    no_('...and does not call one offer typical', 'Typical' in one)
    # Rows that were set aside are still listed — that is the whole reason the
    # log keeps them — but there is no rate to give for them, and "median --"
    # would be a figure where there is none.
    none = s['galmer']['note'] or ''
    eq('offers that were all set aside are still listed', s['galmer']['rows'], 2)
    ok_('...and the note says there is no rate to give (%r)' % none[-70:],
        'not one of them could be counted' in none)
    no_('...rather than printing a dash as a rate', '--' in none)
    miss = s['nowhere at all']['note'] or ''
    ok_('a search matching nothing says so (%r)' % miss[:60],
        'Nothing in this stretch matches' in miss)
    eq('...and clearing the box takes the note away', s['']['note'], None)
    eq('...and puts every row back', s['']['rows'], len(SEARCHABLE))

    # --- by day of the week ------------------------------------------------
    #
    # Shown once the window holds a fortnight, on the driver's 4am-bounded
    # day, Monday first. Each fixture bar rests on three identical rates, so
    # a median landing on the right number is a median over the right rows.
    wk = got['weeks']
    ok_('the day-of-week chart appears over three weeks (%r)'
        % (wk['weekHead'] or '')[:60], wk['weekHead'] is not None)
    ok_('...saying how many days are behind it',
        'across 21 days' in (wk['weekHead'] or ''))
    eq('...Monday first, Sunday last',
       [b['label'] for b in wk['week']],
       ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'])
    # Three under every bar but Saturday, which has the 1am row as well —
    # grouped on the driver's day, not the calendar's. Grouped on the calendar
    # it is Sunday that would read 4.
    eq('...three offers under every bar, four under Saturday',
       [b['n'] for b in wk['week']], ['3', '3', '3', '3', '3', '4', '3'])
    wkbars = {b['label']: b['amount'] for b in wk['week']}
    eq('...Sunday at its own median', wkbars.get('Sun'), '$18')
    eq('...Monday at its', wkbars.get('Mon'), '$24')
    eq('...and Saturday at its', wkbars.get('Sat'), '$54')
    # The three set-aside Wednesdays at $300/hr are not in this. Over the raw
    # window they would make it $168.
    eq('...and Wednesday over the counted rows only', wkbars.get('Wed'), '$36')
    # A week of offers is one day per bar, and one day's median is already on
    # its day header — the chart would be the list again, drawn as a pattern.
    for name in ('verdicts', 'took six', 'searchable'):
        eq('...and it stays away over a single day: %s' % name,
           got[name]['weekHead'], None)
    eq('...with no bars drawn behind the hidden heading',
       got['verdicts']['week'], [])

    # --- a row no clock can read does not take the charts with it ----------
    #
    # The by-time-of-day pass indexed its eight-element block array with
    # `Math.floor(new Date(at).getHours() / 3)`, which is NaN for a stamp past
    # 8.64e15 — so the push threw, and everything drawn after it in the same
    # render never ran. That includes the two charts below it and the day
    # headers, on a page whose figures had already painted, so the failure
    # looked like a page with fewer charts rather than like a page that broke.
    # CLOCK_BELIEVABLE_UNTIL in server.js exists because such a row really
    # arrived; the server drops the LOW end of that range and not the high.
    nc = got['no clock']
    ok_('a row stamped past the end of time still draws the time-of-day chart '
        '(%r)' % (nc['blocksHead'] or '')[:70], nc['blocksHead'] is not None)
    # All eight bars, which is the half that says the chart DREW rather than
    # that the heading was merely unhidden.
    eq('...with all eight blocks on it', len(nc['blocks']), 8)
    # Four ordinary rows, three hours apart, so four different bars carry one
    # each and the unreadable row carries none. Counting them is what makes
    # this a check on the pass rather than on the exception handler: put the
    # old `blocks[Math.floor(hour / 3)]` back and these are 0.
    eq('...and the four readable rows are on four separate bars',
       sorted(b['n'] for b in nc['blocks']), ['0', '0', '0', '0', '1', '1', '1', '1'])
    # And the one that could not be placed is SAID, not dropped quietly. A row
    # vanishing from a figure with nothing naming it is this project's second
    # fault class, and "it threw" and "it was skipped" look the same from here
    # without this.
    ok_('...and the row that has no time is named rather than dropped quietly '
        '(%r)' % (nc['blocksHead'] or ''),
        '1 with an unreadable time left out' in (nc['blocksHead'] or ''))
    # ...and the charts that are drawn AFTER it in the same pass, which are
    # what the throw really cost.
    ok_('...and the charts below it were drawn too', nc['kinds'])
    # The ordinary window says nothing about unreadable times, or the clause
    # above is a sentence the page always prints.
    no_('a window with no such row says nothing about one (%r)'
        % (got['weeks']['blocksHead'] or ''),
        'unreadable time' in (got['weeks']['blocksHead'] or ''))

    # --- ...and the chart below that one, which never got the same guard ----
    #
    # The day-of-week pass walked `offers` itself and indexed its array with
    # `dayOf(r.at).getDay()`. That is NaN on a stamp past the end of time,
    # `week[NaN]` is undefined, and the push threw — inside a .then(), so the
    # TypeError went to load()'s .catch() and the page painted "Cannot reach
    # the scanner" over a journal the server had read perfectly and answered
    # 200 with. Nothing reached the console. It needs a fortnight of days AND
    # a corrupt stamp, and no feed here held both: 'no clock' is one day, so
    # `enoughDays` is false and the pass never ran.
    wknc = got['weeks no clock']
    eq('a fortnight of days and a stamp no clock can read still renders',
       wknc['nothing'], None)
    ok_('...with the headline still on it (%r)' % (wknc['headline'] or '')[:60],
        wknc['headline'])
    ok_('...and the day-of-week chart drawn', wknc['weekHead'] is not None)
    # The same seven bars as the clean window, with the same medians and the
    # same counts. This is the half that says the row was SKIPPED rather than
    # that the page merely survived: fold it into a bucket and Sunday reads 4,
    # or its rate lands on whichever weekday `week[NaN]` happened to become.
    eq('...over exactly the bars the clean window has',
       wknc['week'], wk['week'])
    # ...and the offers below, which the .catch() also blanked.
    eq('...and the log is still there',
       len(wknc['days']) > 0 and wknc['rows'] > 0, True)
    # Said, not dropped quietly — the same sentence the chart above it carries,
    # because a reader of this chart should not have to have read that heading.
    ok_('...and the row it left out is named on this chart too (%r)'
        % (wknc['weekHead'] or ''),
        '1 with an unreadable time left out' in (wknc['weekHead'] or ''))
    no_('...while the clean window says nothing about one (%r)'
        % (wk['weekHead'] or ''),
        'unreadable time' in (wk['weekHead'] or ''))

    # --- rides against shop orders, split on what the card said -------------
    #
    # The bar labelled Shop took any single-leg card carrying an item count,
    # which is a fact about the OCR rather than about the card — and the
    # paragraph over the chart says in as many words that it does not do that.
    # On the owner's week that made 26 of the Shop bar's 49 rows cards nobody
    # ever shopped for, and moved its median $1.37.
    kb = {b['label']: b for b in (got['kinds']['kindBars'] or [])}
    eq('the three kinds are drawn', sorted(kb), ['Not stated', 'Rides', 'Shop'])
    eq('...Shop holds the cards that said so, and only those',
       kb.get('Shop', {}).get('n'), '2')
    eq('...at their own median, not one dragged by cards from another pile',
       kb.get('Shop', {}).get('amount'), '$24')
    eq('...Rides holds the two-leg cards', kb.get('Rides', {}).get('n'), '2')
    eq('...at theirs', kb.get('Rides', {}).get('amount'), '$36')
    # An item count on a single-leg card is not a shop chip. These two are
    # what the old rule put under Shop, and where they belong is the bar for
    # cards that did not say — the one the paragraph above the chart was
    # written to defend.
    eq('...and a single-leg card with an item count and no chip is unstated',
       kb.get('Not stated', {}).get('n'), '2')
    eq('...at its own median too', kb.get('Not stated', {}).get('amount'), '$60')

    # --- which offers to list, and in what order ---------------------------
    #
    # Both act on the list alone. The figures above are the whole window's and
    # must stay so — a selection fed into the advice block recommends halving
    # the target off two taps. VERDICTS is r0..r7: taken r0-r4 and r6 (r6
    # hidden), ACCEPT r0 r4 r5 r6, CLOSE r1 r2, PASS r3 r7, and r6 is the one
    # set-aside row. Ranked by $/hr the top is r4 at $36; by pay it is r4 at
    # $14.00; by length every row is 20 minutes so the tie falls to newest.
    p = v['picks']
    eq('the Took chip lists the ticked rows and nothing else',
       sorted(p['took']['rows']), ['r0', 'r1', 'r2', 'r3', 'r4', 'r6'])
    ok_('...and the sentence says what was picked (%r)' % (p['took']['note'] or '')[:60],
        '6 of 9 offers you marked as taken' in (p['took']['note'] or ''))
    eq('PASS lists what the panel said PASS to', sorted(p['no']['rows']), ['r3', 'r7'])
    eq('CLOSE lists what it hedged', sorted(p['warn']['rows']), ['r1', 'r2'])
    eq('ACCEPT lists what it cleared, by the verdict on the row',
       sorted(p['go']['rows']), ['r0', 'r4', 'r5', 'r6'])
    # The chip and the chart above it must count the same rows: the chart's
    # PASS bar says 1 taken, and the one taken row under this chip is r3.
    eq('...so a bar up there has the same rows as its chip down here',
       [r for r in p['no']['rows'] if r in ('r0', 'r1', 'r2', 'r3', 'r4', 'r6')], ['r3'])
    eq('Set aside lists the row that could not be counted', p['aside']['rows'], ['r6'])
    # offer(i) is ten minutes apart, counting backwards from NOW, and every row
    # is twenty minutes long — so a ticked row's window holds exactly the one
    # row after it in time. r4, r3, r2 and r1 are ticked and each covers the
    # next: r3, r2, r1, r0. r6 is ticked too but hidden, and Advice.busy is
    # built over usable() rows only, so its window does not exist and r5 is
    # not inside it. The chip must agree with the "during a job" tag on the
    # rows, which is the same join.
    eq('During a job lists exactly the rows inside a ticked window',
       sorted(p['busy']['rows']), ['r0', 'r1', 'r2', 'r3'])
    ok_('...and the sentence says so (%r)' % (p['busy']['note'] or '')[:70],
        '4 of 9 offers that arrived during a ticked job' in (p['busy']['note'] or ''))
    eq('All puts every row back', len(p['all']['rows']), 9)
    # The typed one says so, and nothing else does.
    typed = {a['id']: a['worth'] for a in v['arrivals']}
    ok_('a row typed on the keypad says so (%r)' % (typed.get('r8') or '')[:50],
        'typed on the keypad' in (typed.get('r8') or ''))
    no_('...and a row the camera read does not',
        any('typed' in (w or '') for i, w in typed.items() if i != 'r8'))
    eq('...and takes the sentence away', p['all']['note'], None)
    ok_('newest keeps the day headers', p['all']['days'] >= 1)
    eq('Best $/hr ranks the list', p['sort:perHour']['rows'][0], 'r4')
    eq('...and a ranking has no days', p['sort:perHour']['days'], 0)
    eq('Highest pay ranks by the card', p['sort:pay']['rows'][0], 'r4')
    # The owner, 22 Oct: "sort by the raw $/mile". Pay over the card's miles,
    # nothing taken off; r7's $10.00 over 2 mi leads, then r4's $14.00 over 6,
    # and each counted row says its figure. A way to read the log only.
    eq('Best $/mi ranks by pay over the card\'s miles, nothing taken off',
       p['sort:payPerMile']['rows'][:2], ['r7', 'r4'])
    eq('...and each row says the figure it is ranked by, $/mi to the cent',
       p['sort:payPerMile']['ppm'][:2], ['$5.00/mi', '$2.33/mi'])
    eq('...and only under that ranking', p['sort:pay']['ppm'], [])
    ok_('Longest ranks by minutes, ties to newest (%s)' % p['sort:minutes']['rows'][:2],
        p['sort:minutes']['rows'][0] == 'r0')
    ok_('Newest restores the day headers', p['sort:newest']['days'] >= 1)
    # Twelve chip and sort presses and five keystrokes, and the expensive
    # parts of the page ran for none of them. They used to run for every one:
    # the whole render, measured at 150-224ms a keystroke over 3,000 offers on
    # a desktop browser, and the Pi's own browser is several times slower.
    at_load, after = v.get('callsAtLoad') or {}, v.get('callsAfterAll') or {}
    ok_('the advice replay ran when the page loaded (%s)' % at_load.get('advise'),
        (at_load.get('advise') or 0) >= 1)
    ok_('...and the busy join too', (at_load.get('busy') or 0) >= 1)
    eq('a chip, a sort or a keystroke re-runs neither',
       (after.get('advise'), after.get('busy')),
       (at_load.get('advise'), at_load.get('busy')))
    eq('a chip and a ranking compose', p['took+perHour']['rows'][0], 'r4')
    eq('...over the picked rows only', len(p['took+perHour']['rows']), 6)
    # A chip that picks nothing says so in a sentence of its own. The clause
    # that follows a count does not survive "Nothing": the first version of
    # this printed "Nothing in this stretch match".
    empty = took.get('emptyPick') or {}
    eq('a chip picking nothing lists nothing', empty.get('rows'), 0)
    ok_('...and says so, grammatically (%r)' % (empty.get('note') or '')[:60],
        'The panel said PASS to nothing in this stretch' in (empty.get('note') or ''))

    # --- the list on the nothing-usable path ------------------------------
    #
    # A window whose every row was set aside takes an early exit in render()
    # that used to build its own list, so the chips, the order and the search
    # box did nothing there. It goes through the same list code now.
    aside_feed = got['all aside']
    eq('every set-aside row is listed', len(aside_feed['asIs']['rows']), 3)
    eq('the Took chip works on the nothing-usable path',
       aside_feed['tookChip']['rows'], ['r1'])
    ok_('...with the sentence (%r)' % (aside_feed['tookChip']['note'] or '')[:60],
        '1 of 3 offers you marked as taken' in (aside_feed['tookChip']['note'] or ''))
    eq('...and so does the order', aside_feed['byPay']['rows'], ['r2', 'r1', 'r0'])
    eq('...without day headers', aside_feed['byPay']['days'], 0)

    # --- a row refused for a leg, and the two sentences it must not borrow -
    #
    # The row used to arrive here saying `state: 'doubt'` and `doubt: null`,
    # because journal.py worked the verdict out a second time with a function
    # that can only see three numbers. The page then explained it with the first
    # branch that matched — a crop that clipped the card — which is a specific
    # claim about a card that was fully in the crop, and its verdict line fell
    # through to "the reading is outside anything a real offer does", which is
    # false of every figure in it.
    leg = (got.get('leg') or {}).get('detail') or {}
    ok_('the refused row was found', bool(leg))
    if leg:
        ok_('...and is set aside', leg.get('aside'))
        whole = leg.get('all') or ''
        ok_('...explained by the leg that never read (%r)'
            % whole[max(0, whole.find('leg')) - 30:][:90],
            'could not time' in whole)
        ok_('...with how much of the journey that was', '7.8 mi' in whole)
        # The two it must NOT borrow. Both were what the page really said.
        ok_('...not as a crop that clipped the card',
            'was in the crop' not in whole)
        ok_('...and not as a figure outside anything a real offer does',
            'outside anything a real offer does' not in whole)
        ok_('...nor flagged as a figure out of range',
            'outside the range a real offer falls in' not in whole)
        # Said plainly where the verdict would be, because "no verdict" with a
        # dash beside it reads as "this was never recorded".
        ok_('...and the verdict line says a leg never read',
            'a leg of the journey never read' in whole)

    # --- what the reader actually read -----------------------------------
    #
    # On the wire for every row and thrown away by this page, so the one
    # screen somebody opens to ask "why does this row say $30?" was the one
    # that could not answer. Only the misread row carries text in the fixture,
    # so a page printing it on every row would fail the second check.
    by_id = {a['id']: a for a in got['searchable']['arrivals']}
    read = by_id.get('r8', {})
    ok_('a row carries what the reader read (%r)' % (read.get('cardtext') or '')[:40],
        read.get('cardtext') and 'Deliver by 7:42 PM' in read['cardtext'])
    # OCR output is text, never markup: the '<total>' the reader produced has
    # to come back as five characters, not as an element.
    ok_('...as text, with the angle bracket the reader produced still in it',
        '<total>' in (read.get('cardtext') or ''))
    eq('...and not as markup', read.get('cardtextTags'), 0)
    eq('...and rows with no text carry no box at all, empty or otherwise',
       [a['id'] for a in got['searchable']['arrivals'] if a['hasCardtext']], ['r8'])

    # --- rows read before the rig had a clock ------------------------------
    #
    # In no window whichever range is pressed, and until now said nowhere on
    # this page: dropped without a word on Today/7/30 and back as a phantom
    # 1970 day on All. The server now counts them; the page has to say so.
    ok_('offers read before the clock was set are named (%r)'
        % ' | '.join(c[:60] for c in got['searchable']['caveats']),
        any('2 offers were read before the rig’s clock had been set' in c
            for c in got['searchable']['caveats']))
    no_('...and not when there are none',
        any('clock had been set' in c for c in got['took six']['caveats']))

    # A different and worse thing, and it may not be folded into the sentence
    # above. A row with no usable date is still in the file and can be read; a
    # torn line is an offer that is gone, cannot be recovered, and is copied to
    # the machine at home as a hole. Both were silent; only one of them is
    # about a clock.
    _cav = got['searchable']['caveats']
    ok_('lines that could not be read at all are named (%r)'
        % ' | '.join(c[:70] for c in _cav if 'could not be read' in c)[:120],
        any('3 lines in the journal file could not be read' in c for c in _cav))
    ok_('...saying those offers cannot be got back',
        any('cannot be recovered' in c for c in _cav))
    ok_('...and what a growing number of them means',
        any('card starting to fail' in c for c in _cav))
    # Told apart from the clock note, which sits beside it in the same list.
    ok_('...without being confused with a row that merely has no date',
        not any('could not be read' in c and 'clock had been set' in c
                for c in _cav))
    no_('...and nothing is said when the file is whole',
        any('could not be read at all' in c for c in got['took six']['caveats']))

    # --- gross rates and net ones in one median ----------------------------
    #
    # The note about running costs read the NEWEST row's cost per mile and
    # stated it as a fact about every rate on the page. The rig subtracts
    # $0.30/mi by default; the keypad and the phone's scanner subtract nothing
    # and have no way to ask the rig what it uses. Both write into the same
    # file, so the sentence was true of one pile and the exact opposite of the
    # truth for the other.
    _mix = got['mixed cost']['caveats']
    _said = ' | '.join(c for c in _mix if 'running cost' in c)[:160]
    ok_('a window holding both gross and net rates says so (%r)' % _said,
        any('4' in c and '7' in c and 'did not' in c for c in _mix
            if 'running cost' in c))
    ok_('...naming the rate that was actually taken off',
        any('$0.30/mi' in c for c in _mix))
    ok_('...and warning the figures above mix the two',
        any('mix what offers paid before the car' in c for c in _mix))
    # One claim about running costs, not two. A page that pushed the plain
    # sentence AND the mixed one would pass every check above while telling
    # the reader both that all seven rates are net and that three of them are
    # not — which is the original bug back, wearing the new wording.
    eq('...and makes exactly one claim about them',
       len([c for c in _mix if 'running cost' in c]), 1)
    # ...and it describes the rows the figures are made of, not the window.
    #
    # This was handed `kept` — every row, including the ones the note directly
    # above it has just said were "left out of the figures above". So the
    # denominator counted the excluded rows (26 of 1,166 on the owner's own
    # week), and where a set-aside row came off the keypad at no running cost
    # the sentence announced a mixing the figures do not have: four net rates
    # described as "4 of these 6 ... so the figures above mix what offers paid
    # before the car with what they paid after it".
    _as = got['aside cost']['caveats']
    _asr = [c for c in _as if 'running cost' in c]
    ok_('the set-aside rows are named as left out (%r)'
        % ' | '.join(c[:50] for c in _as)[:120],
        any('2 readings left out of the figures above' in c for c in _as))
    eq('...and exactly one sentence describes the running costs', len(_asr), 1)
    eq('...describing the four rows the figures are made of, and only those',
       _asr and _asr[0], 'Rates are after $0.30/mi of running costs.')
    no_('...rather than counting the excluded rows into its own denominator',
        any('6' in c for c in _asr))
    no_('...or calling four net rates a mixture',
        any('mix what offers paid before the car' in c for c in _asr))
    # ...and the same sentence may not appear over a window where every row
    # was written by the same thing, or the check above passes on a page that
    # cries mixture at everything.
    # --- the escape hatch the page points at --------------------------------
    #
    # The list stops at LOG_MAX and the window stops at the server's JSON cap,
    # and the sentence under both says "use the CSV for the rest". That link
    # used to carry the server's own ceiling — 20000 — on the reasoning that a
    # ceiling is not a default. A ceiling is still a cap: past it the download
    # kept the newest rows and dropped the oldest, silently, which is the half
    # a driver exports a year to look at.
    #
    # `limit=0` is uncapped: the handler's test is `if (limit && ...)`.
    _csv = (got.get('took six') or {}).get('csv') or ''
    ok_('the CSV link is uncapped (%r)' % _csv, 'limit=0' in _csv)
    no_('...and does not carry the JSON cap', 'limit=5000' in _csv)
    no_('...nor the server ceiling', 'limit=20000' in _csv)

    # --- one job on a map, without leaving the log -------------------------
    #
    # "It would be convenient if it could do it in the existing program page.
    # As each route click opens a new tab currently." Three taps down the log
    # was three tabs, and on a phone each one meant finding your place again
    # in a list of ninety.
    _m = got['mapped']
    # The page must not send a single place anywhere on load. Some of these are
    # where customers live, and the whole arrangement is that the driver
    # decides, one job at a time.
    eq('the offers page geocodes nothing until asked',
       _m['beforeAny']['asked'], [])
    no_('...and shows no map', _m['beforeAny']['open'])
    # Three controls on each job that named both ends, and ONE on the job the
    # card only named a pickup for — a route control there would open a map of
    # a journey to nowhere, which costs a tap and a moment's belief.
    ok_('the route control reached the job it names', _m['tapped'])
    eq('a job with both ends gets all three controls (%r)' % _m['controls'],
       sorted(c.split(':')[0] for c in _m['controls'] if c.startswith('r0/')),
       ['r0/both', 'r0/dropoff', 'r0/pickup'])
    eq('...and a job that named only a pickup gets just the one',
       [c.split(':')[0] for c in _m['controls'] if c.startswith('r1/')],
       ['r1/pickup'])
    eq('...with one control per named end and no more',
       len(_m['controls']), 13)

    # An address the driver revealed on their phone, on the row it belongs to.
    #
    # It reaches the row as a note, the way a tick does, and until now the page
    # had nowhere to put it: "Where" is built from `places`, which is what the
    # CARD printed, and a card printing "Customer dropoff" prints no address at
    # all. So the one offer whose destination is known only because the driver
    # asked for it showed no destination.
    _r3 = [c for c in (_m['said'] or []) if c.startswith('r3:')]
    ok_('an address read off the phone is shown on its row (%r)'
        % (_r3 or [''])[0][-90:],
        _r3 and 'read off your phone' in _r3[0] and 'Oak Ln, Harrowen' in _r3[0])
    # ...and said to have been read rather than printed. The two are different
    # degrees of evidence, and the difference is why this one is worth having.
    _r0 = [c for c in (_m['said'] or []) if c.startswith('r0:')]
    no_('...and a destination the card itself printed is not claimed as one',
        _r0 and 'read off your phone' in _r0[0])

    _r = _m['route']
    ok_('pressing route opens the sheet in this page', _r['open'])
    ok_('...naming both ends (%r)' % _r['where'],
        'Morvaine' in _r['where'] and 'Oak Ln' in _r['where'])
    eq('...and looking up exactly those two', len(_r['asked']), 2)
    # Boxed around where the car was, which is the whole of the improvement:
    # "usually the pickup/restaurant is the closest one to me".
    ok_('...near where the car actually was', all(_r['boxes']))
    eq('...drawing a pin for each', _r['pins'], 2)
    # The one question a pin cannot answer. Driving time with real traffic is
    # why the route link existed at all, so it survives — moved from the row,
    # where it cost a tab every time, into the sheet.
    ok_('...and the way to real driving directions is still there (%r)' % _r['out'],
        _r['out'] and 'google.com/maps/dir' in _r['out'])
    # What the sheet is FOR: a straight line cannot beat the road.
    ok_('...with the straight line measured against the card (%r)' % _r['note'],
        'straight line' in _r['note'] and 'card said' in _r['note'])

    eq('the log is still underneath it', _m['stillThere']['rows'], 5)
    ok_('...given room so its last row can still be reached',
        _m['stillThere']['padded'])
    eq('...and nothing navigated anywhere', _m['stillThere']['url'], '/journal.html')
    no_('pressing the same control again puts the sheet away', _m['shut']['open'])

    # A place the geocoder cannot find is the commonest real failure — a badly
    # misread street — and an empty map with no caption looks exactly like a
    # map that is still loading.
    ok_('an unplaceable address says so rather than showing nothing (%r)'
        % _m['lost']['note'], 'found nothing' in _m['lost']['note'])

    # One end on the map and one that could not be placed — the commonest of
    # the three shapes, and the one the sheet described worst. It named BOTH
    # colours over a map with one pin on it, so a driver looking for the amber
    # one went on looking, and it never said which end was missing or why.
    _half = _m['halfPlaced']
    eq('one end placed draws one pin', _half['pins'], 1)
    ok_('...and the caption names the pin that is actually there (%r)'
        % _half['note'], 'Morvaine' in _half['note'])
    ok_('...by the colour it was actually drawn in', 'green pin' in _half['note'])
    no_('...and does not name a colour that is not on the map',
        'amber' in _half['note'])
    # Which end is missing, and which of the three kinds of missing it is —
    # only one of them is about the rig's reading, and the other two are about
    # the network. The page splits this three ways when NOTHING places; it said
    # nothing at all when one end did.
    ok_('...naming the end that is missing', 'Zzqx' in _half['note'])
    ok_('...and why, in the words that blame the reading rather than the link',
        'misread' in _half['note'])

    # Two pins, a figure, and no way to hold one against the other. The sheet's
    # one job is to say a straight line cannot beat the road — but r4's reading
    # is suspect, so its three miles was never the road, and "one of these pins
    # is wrong" would be an accusation resting on a number the rig had already
    # refused. Both pins here are exactly where they belong.
    _unj = _m['unjudged']
    ok_('a pair the rig will not vouch for is drawn (%r)' % _unj['note'], _unj['open'])
    no_('...and not accused of anything', 'pins is wrong' in (_unj['note'] or ''))
    no_('...in the words that would have accused it',
        'cannot be right' in (_unj['note'] or ''))
    # Withheld, not silently dropped: a sheet that just stopped saying anything
    # reads exactly like a pair that was checked and passed.
    ok_('...and says why it cannot be settled', 'suspect' in (_unj['note'] or ''))
    ok_('...naming the figure it is declining to use',
        '3 mi' in (_unj['note'] or ''))
    ok_('...while still giving the straight line it measured',
        'straight line' in (_unj['note'] or ''))

    # --- a range press that cannot be answered ------------------------------
    #
    # The commonest failure this page has: it is read over Tailscale from a
    # machine in a car, and any range button can land while the link is down.
    # The handler clears the log, the charts, the pairings, the headline and
    # the caveats and paints "Cannot reach the scanner" — and left the three
    # $/hr figures standing above all of it, in the largest type on the page,
    # last window's answer to a question the driver has since asked
    # differently, with nothing marking it stale. The empty-window path has
    # always set all three to '--'; this one was written separately and did
    # not.
    _fail = got['dots']['afterFailedLoad']
    ok_('a failed range press says the scanner cannot be reached (%r)'
        % (_fail['nothing'] or '')[:60],
        'Cannot reach the scanner' in (_fail['nothing'] or ''))
    eq('...and the three big figures are cleared with everything else',
       _fail['figures'], ['--', '--', '--'])
    eq('...as the headline already was', _fail['headline'], '')
    eq('...and the log with it', _fail['rows'], 0)
    # The control: the same three figures were real before the press, so the
    # check above is about the failure and not about a page that never fills
    # them in.
    no_('...having been real figures a moment earlier (%r)'
        % ' '.join(got['dots']['figures']),
        any(f == '--' for f in got['dots']['figures']))

    _one = [c for c in got['took six']['caveats'] if 'running cost' in c]
    ok_('a window written by one device gets the plain sentence (%r)'
        % ' | '.join(_one)[:100],
        any('Rates are after $0.33/mi of running costs.' == c for c in _one))
    no_('...and is not described as a mixture',
        any('did not' in c for c in _one))
    eq('...also exactly once', len(_one), 1)

finally:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()

# --- the scans come first ---------------------------------------------------
#
# The driver's own words: "make it so it shows the most recent scans at the
# top, as I have to scroll down to actually get to them." The list was already
# newest-first WITHIN itself; what it was not was near the top of the page —
# it sat under the advice block, four charts, the runs and the pairings, so
# reaching the thing a person opens this page to look at meant scrolling past
# everything they might stay for.
#
# Pinned on the source rather than on the rendered page because it is an order,
# not a behaviour, and because the ways it regresses are all edits to this file:
# a section moved, a block re-inserted where it used to be. The same reason
# rpi/test_map.py counts the selects in its bar.
_jh = open(os.path.join(ROOT, 'journal.html'), encoding='utf-8').read()

# --- a refusal does not leave the last window's figures under it -------------
#
# showAdvice has two exits. The ready one ends in showAdviceCost(); the
# not-ready one wrote the refusal, blanked the working, and RETURNED — while
# leaving the section visible. So the ordinary after-shift sequence put "not
# enough trips yet" on the glass with the previous range's wait table,
# line-kept sentence and "N% of the time the car was empty" still standing
# underneath, with nothing saying they belonged to a different window.
#
# Asserted on the source, and that is the honest thing rather than the lazy
# one: the sequence it guards is ready-then-refused, and no fixture in this
# suite can produce it — the ones whose advice is ready are ready on every
# range, and the ones that refuse refuse on every range, so a browser check
# written over them would pass with the line deleted. Exactly the shape of
# check this file removed from the panel suite. See rpi/test_loop.py, which
# makes the same trade for the same reason.
_ready_at = _jh.find('showAdviceCost(a, target, kept)')
_refuse_at = _jh.find('showAdviceCost(a);')
ok_('the advice block fills its cost figures when it has an answer',
    _ready_at > 0)
ok_('...and clears them when it refuses, rather than leaving the last ones',
    _refuse_at > 0 and _refuse_at < _ready_at)

# ...and the three biggest figures on the page say what they are figures OF.
#
# They are percentiles of every offer READ, which is a fact about the market
# and reads exactly like a fact about the driver without the noun: 935 of the
# owner's 1,166 offers are PASS, 31 were worked, and the median of what was
# actually ticked is $30.20/hr against a typical offer of $15. The same
# confusion was caught once already one line down — "$21 TYPICAL" reading as a
# payout rather than a rate — and fixed by attaching the unit. This is the
# other half: the unit says /hr, the label says of what.
_ladder = re.search(r'<div class="stats" id="ladder">(.*?)</div>\s*</div>',
                    _jh, re.S)
ok_('the page still leads with three figures', _ladder is not None)
if _ladder:
    _labels = re.findall(r'<small>(.*?)</small>', _ladder.group(1))
    eq('...three of them', len(_labels), 3)
    # The MIDDLE one specifically. It is the one marked `.answer`, drawn
    # largest, and the one a glance lands on — a noun on either wing while the
    # figure in the centre still reads "typical" leaves the misreading exactly
    # where it was.
    _answer = re.search(r'class="answer".*?<small>(.*?)</small>',
                        _ladder.group(1), re.S)
    ok_('...the middle one is the answer', _answer is not None)
    ok_('...and it names what it is a figure of (%r)'
        % (_answer.group(1) if _answer else _labels,),
        _answer is not None and 'offer' in _answer.group(1))
_list_at = _jh.find('<h2>Every offer')
_advice_at = _jh.find('<section class="advice"')
_charts_at = _jh.find('id="blocksHead"')
ok_('the offers page still has a list of every offer', _list_at > 0)
ok_('...and an advice block and charts to put it against',
    _advice_at > 0 and _charts_at > 0)
ok_('the list comes before the advice block', _list_at < _advice_at)
ok_('...and before the charts', _list_at < _charts_at)

# --- [in car list] Drop, end to end against a server holding an order -------
#
# A server of its own, started over a holding.json with one order in it (a
# server with no scanner restores what was held, as after a restart). The page
# opened at #incar, the way the panel's in-car line opens it: the section
# shows the order, Drop puts it down on the server — a drop row in the
# journal, the panel's own, and /api/status holding nothing — and the
# section goes.
E2E = r"""
const { chromium } = require('playwright');
(async () => {
  const base = process.argv[2];
  let browser = null;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try { browser = await chromium.launch(exe ? { executablePath: exe } : {}); break; }
    catch (e) {}
  }
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }
  const page = await browser.newPage({ viewport: { width: 360, height: 640 } });
  await page.goto(base + '/journal.html#incar', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#incar:not([hidden])', { timeout: 10000 }).catch(() => {});
  const before = await page.evaluate(() => ({
    shown: !document.getElementById('incar').hidden,
    line: (document.querySelector('#incar li .what') || {}).textContent || null,
    top: Math.round(document.getElementById('incar').getBoundingClientRect().top) }));
  // Drop, and for its ten seconds the line stays with its Drop now "↶ Undo"
  // (the owner, 22 Oct); a press puts the order back on the server.
  const look = () => page.evaluate(() => fetch('/api/status').then((r) => r.json()).then((s) => ({
    shown: !document.getElementById('incar').hidden,
    button: ((document.querySelector('#incar button') || {}).textContent || '').trim(),
    dropped: !!document.querySelector('#incar li.dropped'),
    held: s && s.holding ? s.holding.holdId : null })));
  const button = (text) => page.waitForFunction((t) => {
    const b = document.querySelector('#incar button');
    return b && b.textContent.trim() === t;
  }, text, { timeout: 10000 }).catch(() => {});
  await page.click('#incar button');
  await button('↶ Undo');
  const offered = await look();
  await page.click('#incar button');
  await button('Drop');
  const back = await look();
  await page.click('#incar button');
  await page.waitForSelector('#incar[hidden]', { state: 'attached', timeout: 16000 })
    .catch(() => {});
  const after = { shown: await page.evaluate(() => !document.getElementById('incar').hidden) };
  await browser.close();
  console.log(JSON.stringify({ before: before, offered: offered, back: back, after: after }));
})().catch((e) => console.log(JSON.stringify({ __crashed: String((e && e.stack) || e) })));
"""
_ework = tempfile.mkdtemp()
_ejournal = os.path.join(_ework, 'journal.jsonl')
open(_ejournal, 'w').close()
import time as _etime
_eat = int(_etime.time() * 1000) - 5 * 60000
with open(os.path.join(_ework, 'holding.json'), 'w') as _fh:
    json.dump({'v': 2, 'orders': [{'id': 'e-1', 'pay': 14.25, 'minutes': 30,
                                   'acceptedAt': _eat, 'app': 'uber',
                                   'dropoff': '77 Quarry Ln, Pyrnel, GA 90680'}]}, _fh)
_eport = free_port()
_eproc = subprocess.Popen(
    ['node', os.path.join(ROOT, 'server.js')],
    env=dict(os.environ, SCANNER='0', PORT=str(_eport), JOURNAL=_ejournal),
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
_ebase = 'http://127.0.0.1:%d' % _eport
try:
    import urllib.request as _eurl
    for _ in range(120):
        try:
            _estatus = json.loads(_eurl.urlopen(_ebase + '/api/status', timeout=1).read())
            break
        except Exception:
            _etime.sleep(0.1)
    else:
        raise RuntimeError('the in-car server never came up')
    ok_('[in car list] the end-to-end server holds the order (%r)'
        % ((_estatus.get('holding') or {}).get('holdId'),),
        (_estatus.get('holding') or {}).get('app') == 'uber')
    _edriver = os.path.join(_ework, 'incar.js')
    open(_edriver, 'w').write(E2E)
    _erun = subprocess.run(
        ['node', _edriver, _ebase],
        env=dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                 PW_EXES=json.dumps([os.environ.get('CHROMIUM', ''),
                                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'])),
        capture_output=True, text=True, timeout=120)
    _eout = json.loads((_erun.stdout or '{}').strip().split('\n')[-1] or '{}')
    no_('[in car list] the end-to-end driver ran (%r)' % _eout.get('__crashed'),
        _eout.get('__crashed') or _eout.get('skip'))
    _eb = _eout.get('before') or {}
    ok_('[in car list] opened at #incar, the section shows the held order (%r)' % _eb,
        _eb.get('shown') and '$14.25' in (_eb.get('line') or '')
        and '77 Quarry Ln' in (_eb.get('line') or '') and (_eb.get('top') or 0) < 200)
    _eo, _ek = _eout.get('offered') or {}, _eout.get('back') or {}
    eq('[drop undo] the offers page\'s Drop puts the order down and, for its seconds, the '
       'same line\'s Drop reads "↶ Undo"',
       (_eo.get('held'), _eo.get('shown'), _eo.get('dropped'), _eo.get('button')),
       (None, True, True, '↶ Undo'))
    eq('[drop undo] ...a press puts it back in the car, and the line is Drop again',
       (_ek.get('held'), _ek.get('dropped'), _ek.get('button')),
       ('e-1@%d' % _eat, False, 'Drop'))
    no_('[in car list] ...and Drop takes it away, once its Undo is over',
        (_eout.get('after') or {}).get('shown'))
    _estatus = json.loads(_eurl.urlopen(_ebase + '/api/status', timeout=2).read())
    eq('[in car list] ...the server holds nothing after it', _estatus.get('holding'), None)
    _erows = [json.loads(l) for l in open(_ejournal) if l.strip()]
    eq("[in car list] ...and wrote the panel Drop's row: a drop for the order, no `by` "
       "(twice: the first taken back by its undo row)",
       ([(r.get('kind'), r.get('id'), r.get('by')) for r in _erows if r.get('kind') == 'drop'],
        [(r.get('id'), r.get('dropAt')) for r in _erows if r.get('kind') == 'undo']),
       ([('drop', 'e-1', None)] * 2,
        [('e-1', ([r.get('at') for r in _erows if r.get('kind') == 'drop'] or [None])[0])]))
finally:
    _eproc.terminate()
    try:
        _eproc.wait(timeout=5)
    except Exception:
        _eproc.kill()

# --- [report link] the offers page's way to the Strategy tab (the owner, 7 Nov) -
#
# "How can I get to the strategy tab from the offers page?" ... "Yes add
# that". The link was an 11px hint, hidden wherever this server had no report
# of its own — which is the rig, where the panel's Offers button opens this
# page — so from the car there was no way across. Now /api/placeslink says
# where the report is: this server's places/ ('here'), NUCBOX_SITE
# ('setting'), or the address rpi/sync.py last reached, read from its
# `.synced` stamp beside the journal ('sync'); with none of them the link
# stays hidden. Each server here is its own, with its own journal and report
# folder, and every address is invented (.invalid never resolves).
REPORT_LINK = r"""
const { chromium } = require('playwright');
(async () => {
  const bases = JSON.parse(process.argv[2]);
  let browser = null;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try { browser = await chromium.launch(exe ? { executablePath: exe } : {}); break; }
    catch (e) {}
  }
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }
  const out = {};
  for (const [name, base] of Object.entries(bases)) {
    // The phone the owner reads it on, the narrowest panel size the layout
    // suite holds the page to.
    const page = await browser.newPage({ viewport: { width: 360, height: 640 } });
    await page.goto(base + '/journal.html#all', { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('#toPlaces:not([hidden])', { timeout: 4000 }).catch(() => {});
    // ...and long enough for a slow answer to land on the hidden ones too.
    await page.waitForTimeout(500);
    out[name] = await page.evaluate(() => {
      const box = document.getElementById('toPlaces');
      const a = box.querySelector('a');
      const r = a.getBoundingClientRect();
      const before = (x, y) => !!(x.compareDocumentPosition(y) & Node.DOCUMENT_POSITION_FOLLOWING);
      return {
        shown: !box.hidden && r.height > 0,
        href: a.getAttribute('href'),
        text: (a.textContent || '').replace(/\s+/g, ' ').trim(),
        height: Math.round(r.height), top: Math.round(r.top),
        afterHeadline: before(document.getElementById('headline'), box),
        beforeTargets: before(box, document.getElementById('targets')),
        sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
        quiet: (function () {
          const q = document.getElementById('toQuiet');
          const qa = q && q.querySelector('a');
          const qr = qa ? qa.getBoundingClientRect() : { height: 0 };
          return q ? { shown: !q.hidden && qr.height > 0, href: qa.getAttribute('href'), height: Math.round(qr.height),
                       text: (qa.textContent || '').replace(/\s+/g, ' ').trim(),
                       afterRefig: before(document.getElementById('refigHead'), q) } : null;
        })(),
      };
    });
    await page.close();
  }
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => console.log(JSON.stringify({ __crashed: String((e && e.stack) || e) })));
"""
_lwork = tempfile.mkdtemp()
_lreport = os.path.join(_lwork, 'report')
os.makedirs(_lreport)
with open(os.path.join(_lreport, 'index.html'), 'w') as _fh:
    _fh.write('<h1>Strategy &amp; places report</h1>')
_lnone = os.path.join(_lwork, 'no-report-here')


def _lserver(name, env, stamp=None):
    """A server of its own: its journal, its `.synced` stamp if given, and
    PLACES_REPORT_DIR always set, so a report in the tester's own home can
    never answer for one of these."""
    jdir = os.path.join(_lwork, name)
    os.makedirs(jdir)
    jpath = os.path.join(jdir, 'journal.jsonl')
    open(jpath, 'w').close()
    if stamp is not None:
        with open(jpath + '.synced', 'w') as fh:
            fh.write(stamp if isinstance(stamp, str) else json.dumps(stamp))
    lport = free_port()
    lenv = dict(os.environ, SCANNER='0', PORT=str(lport), JOURNAL=jpath, PLACES_REPORT_DIR=_lnone)
    lenv.pop('NUCBOX_SITE', None)
    lenv.update(env)
    return (subprocess.Popen(['node', os.path.join(ROOT, 'server.js')], env=lenv,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
            'http://127.0.0.1:%d' % lport)


# The stamp exactly as rpi/sync.py's stamp() writes it, with a user:password
# in the address and a query and fragment after it, none of which may reach
# the page.
_lstamp = {'at': 1700000000000, 'to': 'http://drv:s3cret@nucbox.invalid:8082/?k=v#frag', 'have': 12}
_lservers = {
    'here': _lserver('here', {'PLACES_REPORT_DIR': _lreport}, _lstamp),
    'sync': _lserver('sync', {}, _lstamp),
    'setting': _lserver('setting', {'NUCBOX_SITE': 'https://nucbox.invalid/copy/'}, _lstamp),
    'none': _lserver('none', {}),
    'not a url': _lserver('not a url', {'NUCBOX_SITE': 'javascript:alert(1)'},
                          {'at': 1, 'to': 'file:///etc/passwd', 'have': 0}),
    'torn stamp': _lserver('torn stamp', {}, '{"at": 17000'),
}
try:
    import urllib.request as _lurl
    import time as _ltime
    _lans = {}
    for _lname, (_lp, _lb) in _lservers.items():
        for _ in range(120):
            try:
                _lans[_lname] = json.loads(_lurl.urlopen(_lb + '/api/placeslink', timeout=1).read())
                break
            except Exception:
                _ltime.sleep(0.1)
    eq('[report link] a server with a report of its own links its own places/, at the Strategy tab '
       '(the stamp beside its journal notwithstanding)',
       (_lans.get('here') or {}).get('href'), 'places/#strategy')
    eq('[report link] ...said to be here', (_lans.get('here') or {}).get('from'), 'here')
    eq('[report link] the rig, with no report: the NucBox the sync last reached, its /places/ at the '
       'Strategy tab, and no password, query or fragment from the address',
       ((_lans.get('sync') or {}).get('href'), (_lans.get('sync') or {}).get('from')),
       ('http://nucbox.invalid:8082/places/#strategy', 'sync'))
    no_('[report link] ...the password is nowhere in the answer',
        's3cret' in json.dumps(_lans.get('sync')) or 'drv' in json.dumps(_lans.get('sync')))
    eq('[report link] NUCBOX_SITE, where it is set, wins over the sync\'s address, its path kept',
       ((_lans.get('setting') or {}).get('href'), (_lans.get('setting') or {}).get('from')),
       ('https://nucbox.invalid/copy/places/#strategy', 'setting'))
    eq('[report link] no report, no setting, never synced: no link',
       ((_lans.get('none') or {}).get('ok'), (_lans.get('none') or {}).get('href')), (True, None))
    eq('[report link] a setting or a stamp that is not an http(s) address is no link',
       (_lans.get('not a url') or {}).get('href'), None)
    eq('[report link] ...nor is a stamp torn half way through its write',
       (_lans.get('torn stamp') or {}).get('href'), None)

    _ldriver = os.path.join(_lwork, 'reportlink.js')
    open(_ldriver, 'w').write(REPORT_LINK)
    _lrun = subprocess.run(
        ['node', _ldriver, json.dumps({k: _lservers[k][1] for k in ('here', 'sync', 'none')})],
        env=dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                 PW_EXES=json.dumps([os.environ.get('CHROMIUM', ''),
                                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'])),
        capture_output=True, text=True, timeout=120)
    _lout = json.loads((_lrun.stdout or '{}').strip().split('\n')[-1] or '{}')
    no_('[report link] the browser driver ran (%r)' % _lout.get('__crashed'),
        _lout.get('__crashed') or _lout.get('skip'))
    _lh, _ls, _ln = _lout.get('here') or {}, _lout.get('sync') or {}, _lout.get('none') or {}
    eq('[report link] on the NucBox the offers page shows the link, named "Places report (NucBox)" so that '
       '"Strategy" is only this page\'s tab, to its own places/ at the report\'s Strategy tab',
       (_lh.get('shown'), _lh.get('href'), (_lh.get('text') or '').startswith('Places report (NucBox)')),
       (True, 'places/#strategy', True))
    eq('[report link] on the rig it shows too, to the NucBox\'s copy, and says it is the NucBox\'s',
       (_ls.get('shown'), _ls.get('href'), 'On the NucBox' in (_ls.get('text') or '')),
       (True, 'http://nucbox.invalid:8082/places/#strategy', True))
    eq('[report link] ...and with nowhere to send it, it stays hidden', _ln.get('shown'), False)
    ok_('[report link] it sits under the top figures and their headline, above Targets and the log (%r)'
        % ((_lh.get('afterHeadline'), _lh.get('beforeTargets')),),
        _lh.get('afterHeadline') and _lh.get('beforeTargets'))
    ok_('[report link] ...on the first screen of a 360x640 phone, a finger\'s 52px tall (top %r, %rpx)'
        % (_lh.get('top'), _lh.get('height')),
        0 <= (_lh.get('top') or -1) < 640 and (_lh.get('height') or 0) >= 52)
    no_('[report link] ...and the longer words on the rig do not push the page sideways at 360px',
        _ls.get('sideways') or _lh.get('sideways'))
    # Rush vs quiet hours (tools/strategy.js section 8): worked out where the
    # report is built, so the Strategy tab's way to it, beside the $/mi
    # tables, goes wherever the report's own link goes, at its own anchor.
    _lq, _lqs, _lqn = _lh.get('quiet') or {}, _ls.get('quiet') or {}, _ln.get('quiet') or {}
    eq('[report link] rush vs quiet hours: on the NucBox a way to its own report\'s part, after the $/mi tables',
       (_lq.get('shown'), _lq.get('href'), (_lq.get('text') or '').startswith('Rush vs quiet hours: $/hr line against $/mi line'),
        _lq.get('afterRefig'), 'for reading only' in (_lq.get('text') or '')),
       (True, 'places/#s-quiet', True, True, True))
    eq('[report link] ...on the rig to the NucBox\'s copy, the same anchor; with nowhere to send it, hidden',
       (_lqs.get('shown'), _lqs.get('href'), _lqn.get('shown')),
       (True, 'http://nucbox.invalid:8082/places/#s-quiet', False))
    ok_('[report link] ...a finger\'s 52px tall (%rpx)' % _lq.get('height'), (_lq.get('height') or 0) >= 52)
finally:
    for _lp, _lb in _lservers.values():
        _lp.terminate()
        try:
            _lp.wait(timeout=5)
        except Exception:
            _lp.kill()

# --- [earnings] what the app paid, on the offers page (8 Nov 2026) --------------
#
# The owner, 7 Nov: "compare what uber actually paid compared to the expected
# pay of the order" ... "That is a good idea to upload screenshots as it takes
# time for it to settle. Can it automatically figure out which order it
# belongs to in the journal?" A real server with a journal of three orders on
# Sat 7 Nov (one Pretend Pizza order; two of Make-Believe Burgers' minutes
# apart), and a screenshot of that day drawn by rpi/testearnings.py, uploaded
# through the page's own "Add earnings screenshots" in a phone's 360x640 and
# read by the real tesseract: what the box says, the trip it leaves to the
# driver and the one-tap pick, "Card $X -> Paid $Y" in an order's record,
# the records CSV's paid columns, deleting the picture; and a machine with no
# tesseract saying how to install it. Every place and figure is invented.
EARNINGS_PAGE = r"""
const { chromium } = require('playwright');
(async () => {
  const args = JSON.parse(process.argv[2]);
  let browser = null;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try { browser = await chromium.launch(exe ? { executablePath: exe } : {}); break; }
    catch (e) {}
  }
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }
  const out = {};
  const page = await browser.newPage({ viewport: { width: 360, height: 640 } });
  await page.goto(args.base + '/journal.html#all', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#earnings:not([hidden])', { timeout: 8000 }).catch(() => {});
  await page.click('#ranges button[data-days="0"]');
  await page.waitForSelector('details.offer[data-id="e-pizza"]', { timeout: 8000 }).catch(() => {});
  const box = () => page.evaluate(() => {
    const ip = document.getElementById('earningsFiles');
    const lab = document.getElementById('earningsPick');
    const r = lab.getBoundingClientRect();
    const paid = (id) => {
      const d = document.querySelector('details.offer[data-id="' + id + '"]');
      if (!d) return null;
      // Opened to read (its body is built on opening), and folded back.
      const was = d.open;
      if (!was) d.querySelector('summary').click();
      const row = Array.from(d.querySelectorAll('dl.record > div')).find((x) => x.querySelector('dt').textContent === 'Paid');
      if (!was) d.open = false;
      return row ? row.querySelector('dd').textContent : null;
    };
    return {
      shown: !document.getElementById('earnings').hidden,
      input: { type: ip.type, multiple: ip.multiple, accept: ip.accept },
      dayPick: (() => { const d = document.getElementById('earningsDay'); return d ? { type: d.type, value: d.value,
        h: Math.round(d.getBoundingClientRect().height) } : null; })(),
      label: (lab.textContent || '').trim(), labelH: Math.round(r.height),
      says: document.getElementById('earningsSays').textContent,
      install: document.getElementById('earningsInstall').hidden ? null
        : document.getElementById('earningsInstall').textContent,
      needs: Array.from(document.querySelectorAll('#earningsNeeds .entry')).map((e) => ({
        text: e.textContent, buttons: Array.from(e.querySelectorAll('button')).map((b) => b.textContent),
        offers: Array.from(e.querySelectorAll('button[data-offer]')).map((b) => b.getAttribute('data-offer')),
        heights: Array.from(e.querySelectorAll('button')).map((b) => Math.round(b.getBoundingClientRect().height)) })),
      none: (document.getElementById('earningsNone').textContent || '').trim(),
      forget: document.getElementById('earningsForget').hidden ? null : document.getElementById('earningsForget').textContent,
      paid: { pizza: paid('e-pizza'), burg1: paid('e-burg1'), burg2: paid('e-burg2') },
      sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
    };
  });
  out.before = await box();
  if (args.shot) {
    await page.setInputFiles('#earningsFiles', args.shot);
    await page.waitForFunction(() => /Read 1 screenshot/.test(document.getElementById('earningsSays').textContent),
                               null, { timeout: 60000 }).catch(() => {});
    await page.waitForTimeout(400);
    out.after = await box();
    // The one-tap pick: the first Make-Believe Burgers order.
    const pick = await page.$('#earningsNeeds button[data-offer="e-burg1"]');
    if (pick) {
      await pick.click();
      await page.waitForFunction(() => !document.querySelector('#earningsNeeds .entry'), null, { timeout: 8000 }).catch(() => {});
      await page.waitForTimeout(400);
    }
    out.picked = await box();
    out.csv = await page.evaluate(async () => {
      const a = document.getElementById('recordsCsv');
      return a && a.href ? await (await fetch(a.href)).text() : null;
    });
    // The days with earnings, and one opened: card against actual per trip.
    await page.click('#earningsDaysList > summary').catch(() => {});
    await page.click('#earningsDaysList details.eday > summary').catch(() => {});
    await page.waitForSelector('#earningsDaysList .cmp', { timeout: 8000 }).catch(() => {});
    out.days = await page.evaluate(() => ({
      list: Array.from(document.querySelectorAll('#earningsDaysList details.eday > summary')).map((s) => s.textContent),
      blocks: Array.from(document.querySelectorAll('#earningsDaysList .cmp')).map((b) => b.textContent),
      whole: (document.querySelector('#earningsDaysList .readwhole') || {}).textContent || null,
      raw: Array.from(document.querySelectorAll('#earningsDaysList details.rawread')).map((d) => ({
        open: d.open, text: (d.querySelector('pre') || {}).textContent || '' })),
      sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
    }));
    // The offer rows of the matched trips: the folded row's paid tag, and
    // opened, card against what happened (vsActual).
    out.vs = await page.evaluate(async () => {
      const one = async (id) => {
        const row = document.querySelector('details.offer[data-id="' + id + '"]');
        if (!row) return null;
        const tag = (row.querySelector('summary .tag.paid') || {}).textContent || null;
        row.open = true;
        for (let i = 0; i < 20 && !row.querySelector('dl.vs'); i++) await new Promise((r) => setTimeout(r, 100));
        return { tag, lines: Array.from(row.querySelectorAll('dl.vs dd')).map((n) => n.textContent),
                 heads: Array.from(row.querySelectorAll('dl.vs dt')).map((n) => n.textContent) };
      };
      return { pizza: await one('e-pizza'), burg1: await one('e-burg1'), burg2: await one('e-burg2'),
               sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth };
    });
    // Delete the picture: two presses.
    await page.click('#earningsForget').catch(() => {});
    out.armed = await page.evaluate(() => document.getElementById('earningsForget').textContent);
    await page.click('#earningsForget').catch(() => {});
    await page.waitForFunction(() => /Deleted/.test(document.getElementById('earningsSays').textContent), null,
                               { timeout: 8000 }).catch(() => {});
    out.deleted = await box();
  }
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => console.log(JSON.stringify({ __crashed: String((e && e.stack) || e) })));
"""

sys.path.insert(0, os.path.join(ROOT, 'rpi'))
import testearnings as _ET                                    # noqa: E402

_ework = tempfile.mkdtemp()


def _ems(h, m, s=0):
    return int(_dt.datetime(2026, 11, 7, h, m, s).timestamp() * 1000)


def _eserver(name, rows, env):
    home = os.path.join(_ework, name)
    os.makedirs(home)
    jpath = os.path.join(home, 'journal.jsonl')
    with open(jpath, 'w') as fh:
        fh.write(''.join(json.dumps(r) + '\n' for r in rows))
    port = free_port()
    penv = dict(os.environ, SCANNER='0', PORT=str(port), HTTPS_PORT='0', JOURNAL=jpath,
                PLACES_REPORT_DIR=os.path.join(_ework, 'no-report'), NUCBOX_PROBE_MS='0', GPSLOG_DIR='')
    penv.update(env)
    return (subprocess.Popen(['node', os.path.join(ROOT, 'server.js')], env=penv,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
            'http://127.0.0.1:%d' % port, jpath)


def _eorder(offer, offered, minutes, pay, miles, store, door=None, drop=None):
    # Uber's time is the trip's start (earnings.js startMs): the card comes
    # up on the rig at `offered`, the Took half a minute later.
    took = offered + 30000
    ended = took + int(minutes * 60000)
    reading = {'id': offer, 'at': offered, 'firstAt': offered, 'pay': pay, 'minutes': 30.0,
               'miles': 8.0, 'perHour': round((pay - 2.4) / 0.5, 2), 'grossPerHour': round(pay / 0.5, 2),
               'cost': 2.4, 'costPerMile': 0.3, 'target': 25, 'band': 15, 'legs': 2, 'whole': True,
               'app': 'uber', 'state': 'go', 'pickup': store}
    mark = {'v': 1, 'kind': 'mark', 'id': offer, 'at': took, 'accepted': True, 'via': 'panel'}
    rec = {'v': 1, 'kind': 'order', 'id': '%s@%d' % (offer, took), 'offer': offer, 'app': 'uber',
           'places': True, 'at': ended + 1500, 'seq': ended + 1500, 'how': 'gps',
           'card': {'pay': pay, 'minutes': 30, 'miles': 8, 'pickup': store},
           'times': {'offered': offered, 'took': took, 'ended': ended},
           'pickups': [{'name': store, 'door': door, 'visited': True}],
           'dropoff': {'text': drop} if drop else {}, 'drive': {'miles': miles},
           'money': {'pay': pay, 'minutes': minutes, 'miles': miles, 'delivery': True}}
    return [reading, mark, rec]


_erows = (_eorder('e-pizza', _ems(17, 41), 47.0, 6.5, 12.1, 'Pretend Pizza',
                  '10 Placeholder Rd, Faketown', '12 Placeholder Ct, Faketown')
          + _eorder('e-burg1', _ems(16, 48), 40.0, 7.0, 9.0, 'Make-Believe Burgers')
          + _eorder('e-burg2', _ems(16, 52), 41.0, 8.0, 9.5, 'Make-Believe Burgers'))
_eshot = os.path.join(_ework, 'earnings-nov-7.png')
_ET.save(_ET.screen(), _eshot)
_eservers = {
    'here': _eserver('here', _erows, {}),
    'none': _eserver('none', [], {'TESSERACT': '/nonexistent/tesseract'}),
}
try:
    import urllib.request as _eurl
    import time as _etime
    for _ename, (_eproc, _ebase, _ej) in _eservers.items():
        for _ in range(120):
            try:
                _eurl.urlopen(_ebase + '/api/earnings', timeout=1).read()
                break
            except Exception:
                _etime.sleep(0.1)
    _edriver = os.path.join(_ework, 'earnings.js')
    open(_edriver, 'w').write(EARNINGS_PAGE)
    _eenv = dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                 PW_EXES=json.dumps([os.environ.get('CHROMIUM', ''),
                                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome']))

    def _edrive(name, shot):
        run = subprocess.run(['node', _edriver, json.dumps({'base': _eservers[name][1], 'shot': shot})],
                             env=_eenv, capture_output=True, text=True, timeout=180)
        return json.loads((run.stdout or '{}').strip().split('\n')[-1] or '{}')

    _eh = _edrive('here', _eshot)
    no_('[earnings] the browser driver ran (%r)' % _eh.get('__crashed'), _eh.get('__crashed') or _eh.get('skip'))
    _b = _eh.get('before') or {}
    eq('[earnings] the box is there, its control a file picker for several pictures, phone-friendly',
       (_b.get('shown'), _b.get('input'), _b.get('label')),
       (True, {'type': 'file', 'multiple': True, 'accept': 'image/png,image/jpeg,image/webp'},
        'Add earnings screenshots'))
    eq('[earnings] ...beside it a day picker for a past day\'s screenshots, empty (each screenshot\'s own date), '
       'a finger tall', ((_b.get('dayPick') or {}).get('type'), (_b.get('dayPick') or {}).get('value'),
                         ((_b.get('dayPick') or {}).get('h') or 0) >= 44), ('date', '', True))
    ok_('[earnings] ...a finger\'s 52px tall at 360x640 (%r), no sideways scroll' % _b.get('labelH'),
        (_b.get('labelH') or 0) >= 52 and not _b.get('sideways'))
    eq('[earnings] ...and before an upload no record says what was paid, and nothing is asked of you',
       (_b.get('paid'), _b.get('needs'), _b.get('install')),
       ({'pizza': None, 'burg1': None, 'burg2': None}, [], None))
    _a = _eh.get('after') or {}
    ok_('[earnings] the upload is read and said: one screenshot, three trips, and the day\'s tally (%r)'
        % _a.get('says'), 'Read 1 screenshot: 3 trips (3 new' in (_a.get('says') or '')
        and '3 trips — 1 matched to orders, 1 needs you, 1 with no order on file.' in (_a.get('says') or ''))
    eq('[earnings] the order the trip clearly was says what it paid against its card, the tip still processing',
       _a.get('paid', {}).get('pizza'), 'Card $6.50 → Paid $2.00 (base $2.00, tip pending)')
    _n = (_a.get('needs') or [{}])[0]
    eq('[earnings] the chain\'s trip needs you: its two orders offered, best first or not, and "None of these"',
       (len(_a.get('needs') or []), sorted(_n.get('offers') or []), (_n.get('buttons') or [])[-1:]),
       (1, ['e-burg1', 'e-burg2'], ['None of these']))
    ok_('[earnings] ...each a finger\'s 52px (%r), saying when each was taken and ended and its card'
        % _n.get('heights'), all(h >= 52 for h in _n.get('heights') or [0])
        and all(re.search(r'Took \d+:\d\d\s?[AP]M, ended \d+:\d\d\s?[AP]M, card \$\d+\.\d\d', t)
                for t in (_n.get('buttons') or [])[:-1]))
    ok_('[earnings] the trip with no order on file is kept and said (%r)' % _a.get('none')[:80],
        (_a.get('none') or '').startswith('1 trip with no order on file') and 'Nowhere Noodles' in (_a.get('none') or ''))
    _p = _eh.get('picked') or {}
    eq('[earnings] one tap files it: the picked order\'s record says what it paid, a settled tip, by you',
       (_p.get('needs'), (_p.get('paid') or {}).get('burg1'), (_p.get('paid') or {}).get('burg2')),
       ([], 'Card $7.00 → Paid $25.05 (base $5.51 + tip $19.54); matched by you', None))
    import csv as _ecsv
    import io as _eio
    _er = list(_ecsv.DictReader(_eio.StringIO(_eh.get('csv') or '')))
    _eby = {}
    for _row in _er:
        _eby[_row.get('pickup_name', '') + '@' + _row.get('card_pay', '')] = _row
    eq('[earnings csv] the records CSV gains the paid columns: total, tip, its status, paid less card',
       [(_eby.get(k) or {}).get(c) for k in ('Pretend Pizza@6.50', 'Make-Believe Burgers@7.00',
                                              'Make-Believe Burgers@8.00')
        for c in ('paid_total', 'paid_tip', 'tip_status', 'paid_minus_card')],
       ['2.00', '', 'pending', '-4.50', '25.05', '19.54', 'settled', '18.05', '', '', '', ''])
    _UC = ('uber_status', 'uber_start', 'uber_finish', 'uber_minutes', 'uber_miles', 'time_vs_card', 'miles_vs_card',
           'timed_by')
    eq('[earnings csv] ...and Uber\'s side beside the card\'s, never in it: status, start, the finish its minutes '
       'imply, minutes, miles, and the card against it in its own words',
       tuple((_eby.get('Pretend Pizza@6.50') or {}).get(c) for c in _UC),
       ('completed', '17:40', '18:19', '39.55', '12.30', 'slower +9.55', 'longer +4.30', 'rig'))
    _dv = _eh.get('days') or {}
    ok_('[earnings] the days with earnings are listed with their counts (%r)' % (_dv.get('list') or [])[:1],
        len(_dv.get('list') or []) == 1 and '3 trips, 2 matched, 1 with no order' in (_dv.get('list') or [''])[0])
    _blk = ' | '.join(_dv.get('blocks') or [])
    ok_('[earnings] ...a day opened shows each matched trip\'s card against Uber, in the card\'s own words, '
        'no sideways scroll (%r)' % _blk[:300],
        'Card: $6.50 · 30 min · 8.0 mi' in _blk and 'slower than the card said (+9.6 min; the rig timed 47.0 min)' in _blk
        and 'Card: $7.00' in _blk and '+$18.05 more than the card' in _blk and not _dv.get('sideways'))
    _vs = _eh.get('vs') or {}
    _vp, _vb = _vs.get('pizza') or {}, _vs.get('burg1') or {}
    eq('[earnings vs] the offer row of a matched trip whose tip is processing: tagged so, not coloured as paid less',
       _vp.get('tag'), 'tip pending')
    eq('[earnings vs] ...opened, card against what happened first: pay, time (Uber\'s and the rig\'s), distance '
       '(Uber\'s and the GPS\'s), each with its word',
       (_vp.get('heads'), _vp.get('lines')),
       (['Pay', 'Time', 'Distance'],
        ['card $6.50 → $2.00 by Uber — tip pending',
         'card 30.0 min → 39.6 min by Uber · 47.0 min by the rig — slower +9.6 min',
         'card 8.0 mi → 12.3 mi by Uber · 12.1 mi on the GPS — longer +4.3 mi']))
    ok_('[earnings vs] the order you picked: paid $25.05, green, more than its card, with $/hr (%r)' % (_vb,),
        _vb.get('tag') == 'paid $25.05' and (_vb.get('heads') or [])[:1] == ['Pay']
        and 'card $7.00 → $25.05 by Uber — more +$18.05' in (_vb.get('lines') or [''])[0]
        and 'Per hour' in (_vb.get('heads') or []))
    eq('[earnings vs] ...the order NOT picked carries no tag and no block', (_vs.get('burg2') or {}).get('tag'), None)
    ok_('[earnings vs] ...no sideways scroll at 360px', not _vs.get('sideways'))
    ok_('[earnings] ...the day opened says its screenshot was read whole, and the total paid as read to compare with '
        'the app\'s (%r)' % _dv.get('whole'),
        'Screenshot 1: 3 entries seen, 3 read.' in (_dv.get('whole') or '')
        and 'Paid as read: $34.30 over 3 trips' in (_dv.get('whole') or ''))
    ok_('[earnings] ...and each matched trip\'s "What was read", collapsed, holds its raw lines (%r)'
        % [r.get('text', '')[:40] for r in _dv.get('raw') or []],
        len(_dv.get('raw') or []) >= 2 and all(not r.get('open') and '$' in r.get('text', '') for r in _dv.get('raw')))
    eq('[earnings] delete asks twice, then the picture goes and what was read stays',
       (_eh.get('armed'), (_eh.get('deleted') or {}).get('forget'),
        ((_eh.get('deleted') or {}).get('paid') or {}).get('pizza')),
       ('Press again to delete them', None, 'Card $6.50 → Paid $2.00 (base $2.00, tip pending)'))
    ok_('[earnings] ...and says so (%r)' % (_eh.get('deleted') or {}).get('says'),
        'Deleted 1 screenshot; what was read off them is kept.' in ((_eh.get('deleted') or {}).get('says') or ''))
    _en = _edrive('none', None).get('before') or {}
    ok_('[earnings] a machine with no tesseract says so plainly, and how to install it (%r)' % _en.get('install'),
        'tesseract is not installed' in (_en.get('install') or '')
        and 'sudo apt install tesseract-ocr' in (_en.get('install') or ''))
finally:
    for _eproc, _ebase, _ej in _eservers.values():
        _eproc.terminate()
        try:
            _eproc.wait(timeout=5)
        except Exception:
            _eproc.kill()
    import shutil as _eshutil
    _eshutil.rmtree(_ework, ignore_errors=True)


# --- [rides paid] rides against deliveries on the Money tab (Nov 2026) --------
#
# The owner: "I am curious if driving passengers pays more than the card
# suggests. All are almost under 1 $/mi but tipping can change that quite a
# lot." A real server per journal, each written with earnings rows already
# matched (no picture, no tesseract): ten rides settled on a $6.00 card of 8.0
# mi, tipped $2-$6 afterwards, two more still processing; nine deliveries on
# an $8.00 card of 5.0 mi tipped little. Then three rides only, and a journal
# with no earnings at all. What the block says, its table and strip at a
# phone's 360px, the "pick them all at once" line by the button, and the
# records CSV's trip_kind. Every figure is invented, as in
# tests/earnings.test.js's [kinds], which works the same numbers by hand.
RIDES_PAGE = r"""
const { chromium } = require('playwright');
(async () => {
  const args = JSON.parse(process.argv[2]);
  let browser = null;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try { browser = await chromium.launch(exe ? { executablePath: exe } : {}); break; }
    catch (e) {}
  }
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }
  const page = await browser.newPage({ viewport: { width: 360, height: 640 }, acceptDownloads: true });
  const errs = [];
  page.on('pageerror', (e) => errs.push(String(e)));
  await page.goto(args.base + '/journal.html#money', { waitUntil: 'domcontentloaded' });
  await page.click('#ranges button[data-days="0"]');
  await page.waitForSelector('#earnings:not([hidden])', { timeout: 8000 }).catch(() => {});
  if (args.expect) await page.waitForSelector('#ridesPaid:not([hidden])', { timeout: 8000 }).catch(() => {});
  else await page.waitForTimeout(1500);
  const out = await page.evaluate(() => {
    const box = document.getElementById('ridesPaid');
    const many = document.getElementById('earningsMany');
    const pick = document.getElementById('earningsPick');
    return {
      shown: !!box && !box.hidden,
      head: box && box.querySelector('h3') ? box.querySelector('h3').textContent : null,
      says: (document.getElementById('ridesPaidSays') || {}).textContent || null,
      counts: Array.from(box ? box.querySelectorAll('.kindcount') : []).map((p) => p.textContent),
      cols: Array.from(box ? box.querySelectorAll('thead th') : []).map((t) => t.textContent),
      rows: Array.from(box ? box.querySelectorAll('tbody tr') : []).map((r) =>
        Array.from(r.children).map((c) => c.innerText.replace(/\s+/g, ' ').trim())),
      dots: box ? box.querySelectorAll('svg circle.card').length + '/' + box.querySelectorAll('svg circle.paid').length : null,
      notes: Array.from(box ? box.querySelectorAll('.note') : []).map((p) => p.textContent),
      many: many ? many.textContent.replace(/\s+/g, ' ').trim() : null,
      manyNext: !!(many && pick && pick.nextElementSibling === many),
      sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
      boxWide: box ? box.scrollWidth > box.clientWidth + 1 : false,
    };
  });
  out.errors = errs;
  if (args.csv) {
    const link = await page.$('#recordsCsv');
    if (link) {
      const href = await link.getAttribute('href');
      out.csv = href ? await page.evaluate((h) => fetch(h).then((r) => r.text()), href) : null;
    }
  }
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => console.log(JSON.stringify({ __crashed: String((e && e.stack) || e) })));
"""

_kwork = tempfile.mkdtemp()
_kday0 = _dt.datetime.now().replace(hour=12, minute=0, second=0, microsecond=0) - _dt.timedelta(days=3)


def _kms(d):
    return int(d.timestamp() * 1000)


def _krows(rides, pending, deliveries):
    rows = []

    def one(i, at, card, cmiles, legs, paid, tip, umiles, **x):
        offer = 'k-%d' % i
        took = _kms(at)
        rows.append({'id': offer, 'at': took - 30000, 'firstAt': took - 30000, 'pay': card, 'minutes': 20.0,
                     'miles': cmiles, 'legs': legs, 'perHour': 15, 'grossPerHour': 18, 'cost': 2.4,
                     'costPerMile': 0.3, 'target': 25, 'band': 15, 'whole': True, 'app': 'uber', 'state': 'no'})
        rows.append({'v': 1, 'kind': 'mark', 'id': offer, 'at': took, 'accepted': True, 'via': 'panel'})
        rows.append({'v': 1, 'kind': 'order', 'id': '%s@%d' % (offer, took), 'offer': offer, 'app': 'uber',
                     'at': took + 1800000, 'seq': took + 1800000, 'how': 'gps',
                     'card': {'pay': card, 'minutes': 20, 'miles': cmiles, 'legs': legs},
                     'times': {'offered': took - 30000, 'took': took, 'ended': took + 1500000}})
        st = 'pending' if tip == 'processing' else 'settled' if isinstance(tip, (int, float)) else 'none'
        e = {'v': 1, 'kind': 'earning', 'id': 'earn:k%d' % i, 'key': 'uber %d' % i, 'seq': took + 7200000,
             'at': took + 7200000, 'app': 'uber', 'date': (at - _dt.timedelta(hours=4)).strftime('%Y-%m-%d'),
             'startedAt': at.strftime('%H:%M'), 'amount': paid, 'tip': tip, 'tipStatus': st, 'status': 'completed',
             'minutes': 20, 'seconds': 0, 'miles': umiles,
             'match': {'status': 'matched', 'by': 'auto', 'offer': offer, 'order': '%s@%d' % (offer, took),
                       'tookAt': took, 'cardPay': card, 'cardMiles': cmiles, 'cardMinutes': 20,
                       'source': 'record'}}
        e.update(x)
        rows.append(e)

    tips = [2, 3, 3, 4, 4, 4, 4, 5, 5, 6][:rides]
    for i, t in enumerate(tips):
        one(i, _kday0 + _dt.timedelta(minutes=5 * i), 6.0, 8.0, 2, 6.0 + t, float(t), 8.0, ride=True, type='UberX')
    for j in range(pending):
        one(50 + j, _kday0 + _dt.timedelta(hours=2, minutes=10 * j), 7.0, 6.0, 2, 7.0, 'processing', 6.0, ride=True)
    extra = [0, 0, 0, 0, 0.5, 0.5, 1, 0, 0][:deliveries]
    for k, t in enumerate(extra):
        one(100 + k, _kday0 + _dt.timedelta(days=1, minutes=5 * k), 8.0, 5.0, 1, 8.0 + t, float(t) if t else None,
            5.0, type='Delivery')
    return rows


def _kserver(name, rows):
    home = os.path.join(_kwork, name)
    os.makedirs(home)
    jpath = os.path.join(home, 'journal.jsonl')
    with open(jpath, 'w') as fh:
        fh.write(''.join(json.dumps(r) + '\n' for r in rows))
    kport = free_port()
    kenv = dict(os.environ, SCANNER='0', PORT=str(kport), HTTPS_PORT='0', JOURNAL=jpath,
                PLACES_REPORT_DIR=os.path.join(_kwork, 'no-report'), NUCBOX_PROBE_MS='0', GPSLOG_DIR='')
    return (subprocess.Popen(['node', os.path.join(ROOT, 'server.js')], env=kenv,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
            'http://127.0.0.1:%d' % kport)


_kservers = {'both': _kserver('both', _krows(10, 2, 9)),
             'few': _kserver('few', _krows(3, 0, 9)),
             'none': _kserver('none', _krows(0, 0, 0) + _erows[:3])}
try:
    import urllib.request as _kurl
    import time as _ktime
    for _kp, _kb in _kservers.values():
        for _ in range(120):
            try:
                _kurl.urlopen(_kb + '/api/earnings', timeout=1).read()
                break
            except Exception:
                _ktime.sleep(0.1)
    _kdriver = os.path.join(_kwork, 'rides.js')
    open(_kdriver, 'w').write(RIDES_PAGE)
    _kenv = dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                 PW_EXES=json.dumps([os.environ.get('CHROMIUM', ''),
                                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome']))

    def _kdrive(name, expect, csv_=False):
        run = subprocess.run(['node', _kdriver, json.dumps({'base': _kservers[name][1], 'expect': expect,
                                                            'csv': csv_})],
                             env=_kenv, capture_output=True, text=True, timeout=180)
        return json.loads((run.stdout or '{}').strip().split('\n')[-1] or '{}')

    _kb = _kdrive('both', True, True)
    no_('[rides paid] the browser driver ran (%r)' % _kb.get('__crashed'), _kb.get('__crashed') or _kb.get('skip'))
    eq('[rides paid] the Money tab shows the block, headed with the question',
       (_kb.get('shown'), _kb.get('head')), (True, 'Rides vs deliveries: what the card said and what was paid'))
    eq('[rides paid] ...its plain words: rides beat their cards once tips settled, with n and the 95% interval; '
       'deliveries beside', _kb.get('says'),
       'Rides paid a median +$0.50/mi more than their cards once tips settled (n=10, 95%: +$0.25 to +$0.63); '
       'deliveries $0.00/mi (n=9, 95%: $0.00 to +$0.10). Per mile of the card\'s own miles, so it is the money alone.')
    eq('[rides paid] ...the counts: the two pending ride tips counted and left out, never read as $0',
       _kb.get('counts'),
       ['Rides: 12 trips matched; 10 with the tip settled; 2 tip still pending, left out of every paid figure '
        '(not counted as $0).',
        'Deliveries: 9 trips matched; 9 with the tip settled (6 printed no tip).'])
    _krow = {r[0]: r[1:] for r in _kb.get('rows') or []}
    eq('[rides paid] ...the table, a column per kind: the card $/mi, paid before and with the tip on Uber\'s miles '
       'and with it on the card\'s',
       [_kb.get('cols'), _krow.get('Card $/mi (its pay ÷ its miles)'),
        _krow.get('Paid $/mi before the tip (Uber\'s miles)'), _krow.get('Paid $/mi with the tip (Uber\'s miles)'),
        _krow.get('Paid $/mi with the tip (the card\'s miles)')],
       [['Medians over the settled trips', 'Rides', 'Deliveries'], ['$0.75/mi', '$1.60/mi'],
        ['$0.75/mi', '$1.60/mi'], ['$1.25/mi', '$1.60/mi'], ['$1.25/mi', '$1.60/mi']])
    eq('[rides paid] ...the tip: 40% of what rides were paid, 3% of deliveries\'; it lifts rides a median $0.50/mi, '
       'all ten by $0.25/mi or more, and no delivery',
       [_krow.get('The tip\'s share of what was paid'), _krow.get('The tip lifts $/mi by'),
        _krow.get('Trips the tip lifts ≥ $0.25/mi')],
       [['40%', '3%'], ['+$0.50/mi', '$0.00/mi'], ['10 of 10 (100%)', '0 of 9 (0%)']])
    eq('[rides paid] ...paid less card per trip, as a share and per card mile, each with its interval',
       [_krow.get('Paid less card, per trip'), _krow.get('…per card mile')],
       [['+$4.00 95%: +$2.00 to +$5.00', '$0.00 95%: $0.00 to +$0.50'],
        ['+$0.50/mi 95%: +$0.25 to +$0.63', '$0.00/mi 95%: $0.00 to +$0.10']])
    eq('[rides paid] ...real $/hr only where the rig timed it: none here, said so',
       _krow.get('Real $/hr paid, where the rig timed it'), ['— (none timed)', '— (none timed)'])
    eq('[rides paid] the strip: a hollow card dot and a filled paid dot per settled trip', _kb.get('dots'), '19/19')
    ok_('[rides paid] ...says whose miles, and one line that nothing reaches the verdict (%r)' % (_kb.get('notes') or [])[-2:],
        any('Uber\'s miles are the earnings line\'s' in n for n in _kb.get('notes') or [])
        and (_kb.get('notes') or [''])[-1] == 'Reading only: nothing here reaches the verdict, the target, the panel '
                                              'or any rule.')
    # The navigation round (Dec 2026): the card links to its sibling on
    # Strategy, just above that last line.
    eq('[rides paid] ...and a link to the cards\' own rides against deliveries on Strategy',
       (_kb.get('notes') or ['', ''])[-2:-1], ['What the cards offered, rides against deliveries \u2192 Strategy'])
    eq('[rides paid] ...at 360px no sideways scroll, the page\'s or the block\'s, and no script error',
       (_kb.get('sideways'), _kb.get('boxWide'), _kb.get('errors')), (False, False, []))
    eq('[rides paid] beside the upload, plainly: pick them all at once',
       (_kb.get('manyNext'), _kb.get('many')),
       (True, 'Pick all of a day’s screenshots at once: select several in the picker (they may overlap; a trip seen '
              'twice is filed once).'))
    import csv as _kcsv
    import io as _kio
    _kc = list(_kcsv.DictReader(_kio.StringIO(_kb.get('csv') or '')))
    eq('[rides paid] the records CSV ends with trip_kind: 12 rides and 9 deliveries',
       (list(_kc[0].keys())[-1] if _kc else None,
        [r.get('trip_kind') for r in _kc].count('ride'), [r.get('trip_kind') for r in _kc].count('delivery')),
       ('trip_kind', 12, 9))
    _kf = _kdrive('few', True)
    eq('[rides paid] three settled rides are too few: said in the words and the count, the column left out',
       (_kf.get('says'), (_kf.get('counts') or [''])[0], _kf.get('cols'), _kf.get('dots')),
       ('Too few settled rides yet (3, under 8); deliveries paid a median $0.00/mi the same as their cards once tips '
        'settled (n=9, 95%: $0.00 to +$0.10). Per mile of the card\'s own miles, so it is the money alone.',
        'Rides: 3 trips matched; 3 with the tip settled. Too few settled rides yet: its figures start at 8.',
        ['Medians over the settled trips', 'Deliveries'], '9/9'))
    _kn = _kdrive('none', False)
    eq('[rides paid] no earnings uploaded: the block is hidden, the upload box and its line still there',
       (_kn.get('shown'), _kn.get('manyNext'), _kn.get('errors')), (False, True, []))
finally:
    for _kp, _kb_ in _kservers.values():
        _kp.terminate()
        try:
            _kp.wait(timeout=5)
        except Exception:
            _kp.kill()
    import shutil as _kshutil
    _kshutil.rmtree(_kwork, ignore_errors=True)

# --- [paid review] Close the shift asks about the trips Uber paid for -------
#
# A trip the earnings matcher tied to a card with no Took ("accepted on the
# phone") was printed on the Money tab as "not counted as taken" and never
# asked about: a PASS card was not in Close the shift at all, and every
# earned figure reads the tick. A real server over an invented journal with
# earnings rows already matched (no picture, no tesseract), as [rides paid]:
#
#   pv-pass  a PASS card, never ticked, matched to a trip ($11.25)   asked first
#   pv-go    an ACCEPT card, never ticked, matched ($14.50)          asked first, once
#   pv-tick  an ACCEPT card ticked on the panel, matched             not asked
#   pv-open  an ACCEPT card, never ticked, no trip                   the panel's group
#   pv-dd    a DoorDash card with a DoorDash trip                    not this question's
#   pv-run   a Took that stood, put down by Drop (a taken run)       not asked
#
# Took on pv-pass must write the mark row and nothing else (`via: 'review'`,
# never an order in the car); Passed on pv-go must leave the earnings match as
# it stands. Unanswered, nothing is written: silence is never an accept. The
# records CSV's trip_kind for the phone-accepted cards must be the offer row's
# two legs' 'ride', which earnings.js ridesVsDeliveries says of them too, and
# the Money tab's paid-against-card summary must be handed the window's taken
# runs.
PAID_REVIEW_PAGE = r"""
const { chromium } = require('playwright');
(async () => {
  const args = JSON.parse(process.argv[2]);
  let browser = null;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try { browser = await chromium.launch(exe ? { executablePath: exe } : {}); break; }
    catch (e) {}
  }
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }
  const page = await browser.newPage({ viewport: { width: 360, height: 640 } });
  const errs = [];
  page.on('pageerror', (e) => errs.push(String(e)));
  // What the page hands earnings.js's rangeSummary, and what it says to the
  // Trends tab's week card: the runs, by id.
  await page.addInitScript(() => {
    window.__runsSeen = [];
    window.__heldRuns = [];
    let E;
    Object.defineProperty(window, 'Earnings', { configurable: true,
      get: () => E,
      set: (v) => {
        E = v;
        if (v && typeof v.rangeSummary === 'function') {
          const real = v.rangeSummary;
          v.rangeSummary = function (entries, records, opts) {
            window.__runsSeen.push(((opts && opts.runs) || []).map((r) => r && r.id));
            return real.apply(this, arguments);
          };
        }
      } });
    document.addEventListener('money:held', (e) => {
      window.__heldRuns.push(((e.detail && e.detail.runs) || []).map((r) => r && r.id));
    });
  });
  await page.goto(args.base + '/journal.html', { waitUntil: 'domcontentloaded' });
  await page.click('#ranges button[data-days="0"]');
  await page.waitForSelector('#review:not([hidden])', { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(1500);
  await page.evaluate(() => { const d = document.getElementById('review'); if (d) d.open = true; });
  const look = () => page.evaluate(() => {
    const flat = (n) => n ? (n.textContent || '').replace(/\s+/g, ' ').trim() : '';
    return {
      says: flat(document.getElementById('reviewSays')),
      groups: Array.from(document.querySelectorAll('#reviewList .group')).map(flat),
      upload: (function () { const u = document.getElementById('reviewUpload'); return u ? !u.hidden : null; })(),
      rows: Array.from(document.querySelectorAll('#reviewList .ask')).map((r) => ({
        id: r.getAttribute('data-id'), paid: r.classList.contains('paid'),
        under: flat(r.querySelector('.what em')),
        took: r.querySelector('[data-review="took"]').getAttribute('aria-pressed'),
        passed: r.querySelector('[data-review="passed"]').getAttribute('aria-pressed') })),
      sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
    };
  });
  const out = { before: await look() };
  const press = async (id, which) => {
    const sel = '#reviewList .ask[data-id="' + id + '"] [data-review="' + which + '"]';
    await page.click(sel, { timeout: 4000 }).catch(() => {});
    await page.waitForTimeout(1500);
  };
  await press('pv-pass', 'took');
  out.took = await look();
  await press('pv-go', 'passed');
  out.passed = await look();
  out.runsSeen = await page.evaluate(() => window.__runsSeen);
  out.heldRuns = await page.evaluate(() => window.__heldRuns);
  const href = await page.evaluate(() => { const a = document.getElementById('recordsCsv'); return a && a.href; });
  out.csv = href ? await page.evaluate((h) => fetch(h).then((r) => r.text()), href) : null;
  out.errors = errs;
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => console.log(JSON.stringify({ __crashed: String((e && e.stack) || e) })));
"""

_pwork = tempfile.mkdtemp()
_pday0 = _dt.datetime.now().replace(hour=17, minute=0, second=0, microsecond=0) - _dt.timedelta(days=2)


def _prows():
    rows = []

    def card(name, mins, state, app='uber'):
        at = _kms(_pday0 + _dt.timedelta(minutes=mins))
        rows.append({'id': name, 'at': at, 'firstAt': at, 'pay': 10.0, 'minutes': 20.0, 'miles': 6.0,
                     'legs': 2, 'perHour': 24, 'grossPerHour': 30, 'cost': 1.8, 'costPerMile': 0.3,
                     'target': 25, 'band': 15, 'whole': True, 'app': app, 'state': state,
                     'pickup': 'Quillon Plaza'})
        return at

    def trip(name, at, amount, app='uber'):
        rows.append({'v': 1, 'kind': 'earning', 'id': 'earn:' + name, 'key': app + ' ' + name,
                     'seq': at + 7200000, 'at': at + 7200000, 'app': app,
                     'date': (_pday0 - _dt.timedelta(hours=4)).strftime('%Y-%m-%d'),
                     'startedAt': _dt.datetime.fromtimestamp((at + 60000) / 1000).strftime('%H:%M'),
                     'amount': amount, 'tip': None, 'tipStatus': 'none', 'status': 'completed',
                     'minutes': 20, 'seconds': 0, 'miles': 6.1,
                     'match': {'status': 'matched', 'by': 'auto', 'offer': name, 'order': None,
                               'offeredAt': at, 'tookAt': None, 'cardPay': 10.0, 'cardMiles': 6.0,
                               'cardMinutes': 20, 'source': 'offer'}})

    trip('pv-pass', card('pv-pass', 0, 'no'), 11.25)
    trip('pv-go', card('pv-go', 30, 'go'), 14.50)
    at = card('pv-tick', 60, 'go')
    rows.append({'v': 1, 'kind': 'mark', 'id': 'pv-tick', 'at': at + 5000, 'accepted': True, 'via': 'panel'})
    trip('pv-tick', at, 12.00)
    card('pv-open', 90, 'go')
    trip('pv-dd', card('pv-dd', 100, 'no', app='doordash'), 9.00, app='doordash')
    at = card('pv-run', 120, 'go')
    rows.append({'v': 1, 'kind': 'mark', 'id': 'pv-run', 'at': at + 5000, 'accepted': True, 'via': 'panel'})
    rows.append({'v': 1, 'kind': 'drop', 'id': 'pv-run', 'at': at + 1500000, 'acceptedAt': at + 5000,
                 'by': 'drop'})
    return rows


_prows_ = _prows()
_ppath = os.path.join(_pwork, 'journal.jsonl')
with open(_ppath, 'w') as _pfh:
    _pfh.write(''.join(json.dumps(r) + '\n' for r in _prows_))
_pport = free_port()
_pproc = subprocess.Popen(['node', os.path.join(ROOT, 'server.js')],
                          env=dict(os.environ, SCANNER='0', PORT=str(_pport), HTTPS_PORT='0', JOURNAL=_ppath,
                                   PLACES_REPORT_DIR=os.path.join(_pwork, 'no-report'),
                                   NUCBOX_PROBE_MS='0', GPSLOG_DIR=''),
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
_pbase = 'http://127.0.0.1:%d' % _pport
try:
    import urllib.request as _purl
    import time as _ptime
    for _ in range(120):
        try:
            _purl.urlopen(_pbase + '/api/earnings', timeout=1).read()
            break
        except Exception:
            _ptime.sleep(0.1)
    _pdriver = os.path.join(_pwork, 'paidreview.js')
    open(_pdriver, 'w').write(PAID_REVIEW_PAGE)
    _prun = subprocess.run(['node', _pdriver, json.dumps({'base': _pbase})],
                           env=dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                                    PW_EXES=json.dumps([os.environ.get('CHROMIUM', '')])),
                           capture_output=True, text=True, timeout=180)
    _pv = json.loads((_prun.stdout or '{}').strip().split('\n')[-1] or '{}')
    no_('[paid review] the browser driver ran (%r)' % _pv.get('__crashed'), _pv.get('__crashed') or _pv.get('skip'))
    _p0 = _pv.get('before') or {}
    eq('[paid review] the trips Uber paid for and nobody ticked are asked first, newest first, the PASS card '
       'among them; then the panel\'s own; the ticked card, the taken run and the DoorDash trip are not asked',
       [(r['id'], r['paid']) for r in _p0.get('rows') or []],
       [('pv-go', True), ('pv-pass', True), ('pv-open', False)])
    eq('[paid review] ...each saying what Uber paid, under its card',
       [r['under'] for r in (_p0.get('rows') or [])[:2]], ['Uber paid $14.50', 'Uber paid $11.25'])
    eq('[paid review] ...with neither answer pressed: nothing was marked on Uber\'s word',
       [(r['took'], r['passed']) for r in _p0.get('rows') or []], [('false', 'false')] * 3)
    eq('[paid review] a day whose earnings are on file is not told to upload them first', _p0.get('upload'), False)
    ok_('[paid review] ...counted on the line (%r)' % _p0.get('says'),
        '2 Uber paid for, not answered' in (_p0.get('says') or ''))
    _pg = (_p0.get('groups') or [''])[0]
    ok_('[paid review] ...and the group says Took counts it, and Passed leaves the match as it is (%r)' % _pg[:120],
        'Press Took if you did' in _pg and 'nothing is counted on Uber\'s word alone' in _pg
        and 'Passed is your word on the card only: it does not change the earnings match' in _pg)
    eq('[paid review] ...two groups, the second the panel\'s', (_p0.get('groups') or [])[1:],
       ['The cards the panel said ACCEPT or CLOSE CALL to:'])
    with open(_ppath) as _pfh:
        _pafter = [json.loads(l) for l in _pfh if l.strip()]
    _pnew = _pafter[len(_prows_):]
    eq('[paid review] Took writes the mark row and nothing else: accepted, via the review, never an order in the car',
       [{k: r.get(k) for k in ('kind', 'id', 'accepted', 'via', 'inCar')} for r in _pnew],
       [{'kind': 'mark', 'id': 'pv-pass', 'accepted': True, 'via': 'review', 'inCar': None},
        {'kind': 'mark', 'id': 'pv-go', 'accepted': False, 'via': 'review', 'inCar': None}])
    _p1 = _pv.get('took') or {}
    eq('[paid review] ...the card stays in its place with Took pressed, and the count drops (%r)' % _p1.get('says'),
       ([(r['id'], r['took']) for r in _p1.get('rows') or []][:2],
        '1 Uber paid for, not answered' in (_p1.get('says') or '')),
       ([('pv-go', 'false'), ('pv-pass', 'true')], True))
    _pe = json.loads(_purl.urlopen(_pbase + '/api/earnings?days=0', timeout=5).read())
    _pm = {(e.get('match') or {}).get('offer'): (e.get('match') or {}).get('status')
           for e in _pe.get('entries') or []}
    eq('[paid review] Passed leaves the earnings match as it stands',
       (_pm.get('pv-go'), _pm.get('pv-pass')), ('matched', 'matched'))
    _p2 = _pv.get('passed') or {}
    eq('[paid review] ...and the card stays listed, Passed pressed, with none left to answer (%r)'
       % _p2.get('says'),
       ([(r['id'], r['passed']) for r in _p2.get('rows') or []][:1], 'Uber paid for' in (_p2.get('says') or '')),
       ([('pv-go', 'true')], False))
    import csv as _pcsv
    import io as _pio
    _pkind = [r.get('trip_kind') for r in _pcsv.DictReader(_pio.StringIO(_pv.get('csv') or ''))]
    ok_('[paid review] the records CSV calls each phone-accepted two-leg card with no ride word a ride, as '
        'ridesVsDeliveries does (%r)' % _pkind, _pkind.count('ride') >= 3 and 'delivery' not in _pkind)
    ok_('[paid review] the Money tab\'s paid-against-card summary is handed the window\'s taken runs (%r)'
        % _pv.get('runsSeen'), any('pv-run' in (s or []) for s in _pv.get('runsSeen') or []))
    ok_('[paid review] ...and the week card is told them too (%r)' % _pv.get('heldRuns'),
        any('pv-run' in (s or []) for s in _pv.get('heldRuns') or []))
    eq('[paid review] at 360px no sideways scroll and no script error', (_p0.get('sideways'), _pv.get('errors')),
       (False, []))
finally:
    _pproc.terminate()
    try:
        _pproc.wait(timeout=5)
    except Exception:
        _pproc.kill()
    import shutil as _pshutil
    _pshutil.rmtree(_pwork, ignore_errors=True)

# --- [tabs] the page in groups (the owner, 15 Nov 2026) ---------------------
#
# "Consider improved ways to lay out the offers page for organizing all the
# new information neatly that is easy to read and understand." Five tabs by
# what each section is for, and All (the old page in one scroll, which every
# driver above opens with #all). A real server over rpi/testgold.py's invented
# record. Checked: every section is in exactly one tab; the page opens on
# Today; a tab shows its own sections and none of another's; each tab has an
# address and a section's own address opens its tab; the last tab is
# remembered, and a browser that refuses localStorage still gets a page; and
# from the panel's ▤ Offers (live.html's link) at 1024x600, and on a phone,
# the tabs fit, are pressable, and nothing scrolls sideways.
TABS_PAGE = r"""
const { chromium } = require('playwright');
(async () => {
  const base = process.argv[2];
  let browser = null;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try { browser = await chromium.launch(exe ? { executablePath: exe } : {}); break; }
    catch (e) {}
  }
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }
  const out = {};
  const state = (page) => page.evaluate(() => {
    const vis = (id) => { const e = document.getElementById(id); return !!e && e.getClientRects().length > 0; };
    const nav = document.getElementById('tabs');
    const btns = [].slice.call(nav.querySelectorAll('button'));
    return {
      view: document.getElementById('app').getAttribute('data-view'),
      hash: location.hash,
      selected: btns.filter((b) => b.getAttribute('aria-selected') === 'true').map((b) => b.getAttribute('data-view')),
      shown: ['incar', 'ladder', 'toShift', 'review', 'targets', 'log', 'find', 'chips', 'earnings', 'recordsHead',
              'realHead', 'gold', 'advice', 'blocksHead', 'weekHead', 'toTrends', 'ppmHead', 'runsHead', 'pairsHead',
              'waitsHead', 'caveats']
        .filter(vis),
      tallest: Math.max.apply(null, btns.map((b) => b.getBoundingClientRect().height)),
      shortest: Math.min.apply(null, btns.map((b) => b.getBoundingClientRect().height)),
      navTop: Math.round(nav.getBoundingClientRect().top),
      sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
      kept: (function () { try { return localStorage.getItem('uberscan.offers.tab'); } catch (e) { return 'refused'; } })(),
    };
  });
  // Every <h2> in one tab, and the tab of each.
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  const errs = [];
  page.on('pageerror', (e) => errs.push(String(e)));
  await page.goto(base + '/journal.html', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(1000);
  // The record's evenings end last night: the whole of it, so every section has something.
  await page.click('#ranges button[data-days="0"]');
  await page.waitForTimeout(2000);
  out.homes = await page.evaluate(() => [].slice.call(document.querySelectorAll('main h2')).map((h) => {
    const t = h.closest('.tab');
    return [h.id || (h.textContent || '').trim().slice(0, 20), t ? t.getAttribute('data-tab') : null];
  }));
  out.first = await state(page);
  for (const v of ['offers', 'money', 'strategy', 'runs', 'all', 'today']) {
    await page.click('#tabs button[data-view="' + v + '"]');
    await page.waitForTimeout(300);
    out[v] = await state(page);
  }
  // Remembered: Money pressed, the page opened again with no address.
  await page.click('#tabs button[data-view="money"]');
  await page.goto(base + '/journal.html', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(800);
  out.remembered = await state(page);
  // Addresses: a tab's, and a section's own.
  for (const h of ['strategy', 'gold', 'earnings', 'incar', 'pairsHead']) {
    await page.goto(base + '/journal.html#' + h, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(800);
    out['#' + h] = await state(page);
  }
  // An address that is a fold, or inside one: the router opens it.
  for (const h of ['review', 'reviewList']) {
    await page.goto(base + '/journal.html#' + h, { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('#review:not([hidden])', { timeout: 8000 }).catch(() => {});
    await page.waitForTimeout(800);
    out['fold ' + h] = await page.evaluate(() => ({ view: document.getElementById('app').getAttribute('data-view'),
                                                     open: document.getElementById('review').open }));
  }
  // Money: the upload box first under the section's heading, the summaries
  // under it; and Strategy's "change" to the keypad's Targets sheet.
  out.moneyOrder = await page.evaluate(() => {
    const ids = ['earningsHead', 'earningsLead', 'earningsDay', 'earningsPick', 'earningsMany', 'paidRange', 'ridesPaid',
                 'earningsDays'];
    const els = ids.map((i) => document.getElementById(i));
    return { all: els.every(Boolean), inOrder: els.every((e, k) => !k || !!(els[k - 1].compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING)),
             lead: !!(els[1] && els[1].previousElementSibling === els[0]) };
  });
  await page.goto(base + '/journal.html#strategy', { waitUntil: 'domcontentloaded' });
  await page.click('#ranges button[data-days="0"]');
  await page.waitForSelector('#advice:not([hidden])', { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(500);
  out.change = await page.evaluate(() => {
    const a = document.getElementById('adviceChange');
    if (!a) return null;
    const r = a.getBoundingClientRect();
    return { href: a.getAttribute('href'), text: (a.textContent || '').trim(), shown: a.getClientRects().length > 0,
             inHead: !!(a.closest('h2') && /^Where to draw the line/.test(a.closest('h2').textContent.trim())),
             h: Math.round(r.height), w: Math.round(r.width) };
  });
  // ...and changed after load, by a link inside the page (the Gold line).
  await page.goto(base + '/journal.html#today', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#goldMini:not([hidden])', { timeout: 8000 }).catch(() => {});
  await page.click('#goldMini').catch(() => {});
  await page.waitForTimeout(500);
  out.goldLink = await state(page);
  // Close the shift on a server that takes earnings and has none for the
  // day: the line that says to upload first, its link to the box itself.
  await page.goto(base + '/journal.html#today', { waitUntil: 'domcontentloaded' });
  await page.click('#ranges button[data-days="0"]');
  await page.waitForSelector('#review:not([hidden])', { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(1500);
  const inView = (id) => page.evaluate((i) => {
    const e = document.getElementById(i); if (!e) return null;
    const r = e.getBoundingClientRect(), nav = document.getElementById('tabs').getBoundingClientRect();
    return r.height > 0 && r.top >= nav.bottom - 2 && r.top < window.innerHeight; }, id);
  const upload = () => page.evaluate(() => {
    const p = document.getElementById('reviewUpload');
    const flat = (n) => n ? (n.textContent || '').replace(/\s+/g, ' ').trim() : '';
    const before = (x, y) => !!(x && y && (x.compareDocumentPosition(y) & Node.DOCUMENT_POSITION_FOLLOWING));
    return p ? { shown: !p.hidden, text: flat(p), href: p.querySelector('a') && p.querySelector('a').getAttribute('href'),
                 first: before(p, document.getElementById('reviewList')) && before(p, document.getElementById('reviewLead')),
                 marked: document.querySelectorAll('#reviewList [aria-pressed="true"]').length,
                 tail: [].map.call(document.querySelectorAll('#review > p.note a'), (a) => a.getAttribute('href')) } : null;
  });
  // End of the night (#endNight): its three steps, what each says, where
  // each goes, and whether each is a finger's press inside the glass.
  const night = () => page.evaluate(() => {
    const n = document.getElementById('endNight');
    if (!n) return null;
    const flat = (x) => x ? (x.textContent || '').replace(/\s+/g, ' ').trim() : '';
    const links = [].filter.call(n.querySelectorAll('li'), (li) => !li.hidden).map((li) => li.querySelector('a'));
    const before = (x, y) => !!(x && y && (x.compareDocumentPosition(y) & Node.DOCUMENT_POSITION_FOLLOWING));
    return { shown: !n.hidden && n.getClientRects().length > 0,
             steps: links.map((a) => flat(a.querySelector('.what'))),
             hrefs: links.map((a) => a.getAttribute('href')),
             earn: flat(document.getElementById('endEarnSays')), close: flat(document.getElementById('endCloseSays')),
             shortest: Math.min.apply(null, links.map((a) => a.getBoundingClientRect().height)),
             inside: links.every((a) => { const r = a.getBoundingClientRect(); return r.left >= 0 && r.right <= window.innerWidth; }),
             nearReview: before(n, document.getElementById('review')),
             marked: document.querySelectorAll('#reviewList [aria-pressed="true"]').length,
             sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth };
  });
  // The newest evening has its phone-accepted trip's earnings row on file;
  // the one before it has none.
  out.uploadNewest = await upload();
  out.nightNewest = await night();
  await page.evaluate(() => { const d = document.getElementById('review'); if (d) d.open = true; });
  await page.click('#reviewBack', { timeout: 3000 }).catch(() => {});
  await page.waitForTimeout(800);
  out.upload = await upload();
  out.nightBefore = await night();
  // ② pressed with Close the shift folded: the router opens it and puts it
  // on the glass.
  await page.evaluate(() => { const d = document.getElementById('review'); if (d) d.open = false; window.scrollTo(0, 0); });
  await page.click('#endClose a', { timeout: 3000 }).catch(() => {});
  await page.waitForTimeout(600);
  out.nightClose = Object.assign(await state(page), { open: await page.evaluate(() => document.getElementById('review').open),
                                                      seen: await inView('review') });
  await page.evaluate(() => { const d = document.getElementById('review'); if (d) d.open = true; });
  await page.click('#reviewUpload a', { timeout: 3000 }).catch(() => {});
  await page.waitForTimeout(600);
  out.uploadLand = Object.assign(await state(page), { lead: await inView('earningsLead') });
  // The same link on All, pressed, scrolled away from, pressed again: the
  // second press has the address already in the bar and no hashchange.
  await page.click('#tabs button[data-view="all"]');
  await page.waitForTimeout(300);
  await page.evaluate(() => { const d = document.getElementById('review'); if (d) d.open = true; });
  await page.click('#review > p.note:last-of-type a', { timeout: 3000 }).catch(() => {});
  await page.waitForTimeout(600);
  out.againFirst = Object.assign(await state(page), { lead: await inView('earningsLead') });
  await page.evaluate(() => document.getElementById('review').scrollIntoView({ block: 'center' }));
  await page.waitForTimeout(300);
  out.againAway = await inView('earningsLead');
  await page.click('#review > p.note:last-of-type a', { timeout: 3000 }).catch(() => {});
  await page.waitForTimeout(600);
  out.againSecond = Object.assign(await state(page), { lead: await inView('earningsLead') });
  // The range row's caption, and the bar's link to the map page.
  out.cap = await page.evaluate(() => {
    const c = document.getElementById('rangesCap'), r = document.getElementById('ranges');
    const m = document.querySelector('.bottombar a[href="map.html"]');
    return { cap: c ? (c.textContent || '').trim() : null,
             capFirst: !!(c && (c.compareDocumentPosition(r) & Node.DOCUMENT_POSITION_FOLLOWING)),
             capShown: !!c && c.getClientRects().length > 0,
             map: m ? (m.textContent || '').trim() : null, mapShown: !!m && m.getClientRects().length > 0 };
  });
  out.errs = errs;
  await ctx.close();
  // The tab row on the phones: every tab on the glass at 390 and 360, each a
  // finger wide; at 320 it cannot be, and the row says it scrolls.
  for (const w of [390, 360, 320]) {
    const cw = await browser.newContext({ viewport: { width: w, height: 760 } });
    const pw = await cw.newPage();
    await pw.goto(base + '/journal.html#today', { waitUntil: 'domcontentloaded' });
    await pw.waitForTimeout(800);
    const row = () => pw.evaluate(() => {
      const nav = document.getElementById('tabs'), nr = nav.getBoundingClientRect();
      const bs = [].filter.call(nav.querySelectorAll('button'), (b) => !b.hidden).map((b) => b.getBoundingClientRect());
      return { allOn: bs.every((r) => r.left >= nr.left - 0.5 && r.right <= nr.right + 0.5),
               narrowest: Math.round(Math.min.apply(null, bs.map((r) => r.width))),
               shortest: Math.round(Math.min.apply(null, bs.map((r) => r.height))),
               over: nav.scrollWidth - nav.clientWidth, more: nav.hasAttribute('data-more'),
               cue: getComputedStyle(nav, '::after').content,
               sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth };
    });
    out['row ' + w] = await row();
    if (w === 360) {
      // End of the night at 360: the newest evening, whose card is asked.
      await pw.click('#ranges button[data-days="0"]');
      await pw.waitForSelector('#endNight:not([hidden])', { timeout: 8000 }).catch(() => {});
      out.night360 = await pw.evaluate(() => {
        const n = document.getElementById('endNight');
        if (!n) return null;
        const as = [].filter.call(n.querySelectorAll('li'), (li) => !li.hidden).map((li) => li.querySelector('a').getBoundingClientRect());
        return { shown: !n.hidden, count: as.length, shortest: Math.round(Math.min.apply(null, as.map((r) => r.height))),
                 inside: as.every((r) => r.left >= 0 && r.right <= window.innerWidth + 0.5),
                 sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth };
      });
    }
    await pw.evaluate(() => { const n = document.getElementById('tabs'); n.scrollLeft = n.scrollWidth; });
    await pw.waitForTimeout(200);
    out['row ' + w + ' end'] = await row();
    await cw.close();
  }
  // Trends opened on Today: empty, with 7 days and 30 days to press there,
  // and nothing pressed for the driver.
  const ct = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const pt = await ct.newPage();
  const errsT = [];
  pt.on('pageerror', (e) => errsT.push(String(e)));
  await pt.goto(base + '/journal.html#trends', { waitUntil: 'domcontentloaded' });
  await pt.waitForTimeout(1200);
  const tr = () => pt.evaluate(() => {
    const g = document.getElementById('trRangeGo');
    return { view: document.getElementById('app').getAttribute('data-view'),
             range: document.querySelector('#ranges button[aria-pressed="true"]').getAttribute('data-days'),
             go: g ? [].map.call(g.querySelectorAll('button'), (b) => (b.textContent || '').trim()) : null,
             goShown: !!g && !g.hidden && g.getClientRects().length > 0,
             says: (document.getElementById('trSays').textContent || '').trim(),
             body: !document.getElementById('trBody').hidden };
  });
  out.trEmpty = await tr();
  await pt.click('#trRangeGo button[data-days="7"]', { timeout: 3000 }).catch(() => {});
  await pt.waitForTimeout(2500);
  out.trSeven = await tr();
  out.trErrs = errsT;
  await ct.close();
  // A browser that refuses localStorage.
  const ctx2 = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const p2 = await ctx2.newPage();
  const errs2 = [];
  p2.on('pageerror', (e) => errs2.push(String(e)));
  await p2.addInitScript(() => {
    Storage.prototype.getItem = function () { throw new Error('refused'); };
    Storage.prototype.setItem = function () { throw new Error('refused'); };
  });
  await p2.goto(base + '/journal.html', { waitUntil: 'domcontentloaded' });
  await p2.waitForTimeout(1200);
  await p2.click('#tabs button[data-view="runs"]').catch(() => {});
  await p2.waitForTimeout(300);
  out.refused = await state(p2);
  out.refusedErrs = errs2;
  await ctx2.close();
  // From the panel: live.html's ▤ Offers, at the panel's 1024x600.
  const ctx3 = await browser.newContext({ viewport: { width: 1024, height: 600 } });
  const p3 = await ctx3.newPage();
  await p3.goto(base + '/live.html', { waitUntil: 'domcontentloaded' });
  await p3.waitForTimeout(800);
  out.offersHref = await p3.evaluate(() => {
    const a = document.querySelector('.bottombar > [href="journal.html"]');
    return a ? a.getAttribute('href') : null;
  });
  await p3.goto(base + '/' + (out.offersHref || 'journal.html'), { waitUntil: 'domcontentloaded' });
  await p3.waitForTimeout(1000);
  await p3.click('#ranges button[data-days="0"]');
  await p3.waitForTimeout(2000);
  out.panel = await state(p3);
  for (const v of ['offers', 'money', 'strategy', 'runs', 'today']) {
    await p3.click('#tabs button[data-view="' + v + '"]');
    await p3.waitForTimeout(300);
    out['panel ' + v] = (await state(p3)).sideways;
  }
  await p3.evaluate(() => window.scrollTo(0, 800));
  await p3.waitForTimeout(300);
  out.panelScrolled = await state(p3);
  await ctx3.close();
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.log(JSON.stringify({ __crashed: String(e && e.stack || e) })); });
"""

import shutil as _tshutil
import tempfile as _ttemp
import time as _ttime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testgold as _TTG                                       # noqa: E402
_twork = _ttemp.mkdtemp()
_tj = os.path.join(_twork, 'journal.jsonl')
with open(_tj, 'w') as _fh:
    for _r in _TTG.rows(int(_ttime.time() * 1000)):
        _fh.write(json.dumps(_r) + '\n')
_tport = free_port()
_tproc = subprocess.Popen(['node', os.path.join(ROOT, 'server.js')],
                          env=dict(os.environ, SCANNER='0', PORT=str(_tport), HTTPS_PORT='0', JOURNAL=_tj),
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
_tbase = 'http://127.0.0.1:%d' % _tport
try:
    import urllib.request as _turl
    for _ in range(120):
        try:
            _turl.urlopen(_tbase + '/api/status', timeout=1).read()
            break
        except Exception:
            _ttime.sleep(0.1)
    _tdrv = os.path.join(_twork, 'tabs.js')
    open(_tdrv, 'w').write(TABS_PAGE)
    _trun = subprocess.run(['node', _tdrv, _tbase],
                           env=dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                                    PW_EXES=json.dumps([os.environ.get('CHROMIUM', ''),
                                                        '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'])),
                           capture_output=True, text=True, timeout=300)
    _tline = (_trun.stdout or '').strip().split('\n')[-1] if _trun.stdout else ''
    try:
        _t = json.loads(_tline)
    except Exception:
        _t = {'__crashed': (_trun.stderr or '')[-400:]}
    if _t.get('skip'):
        print('[tabs] %s — skipping the tab checks' % _t['skip'])
    elif _t.get('__crashed'):
        eq('[tabs] the tab driver ran', _t['__crashed'], None)
    else:
        _homes = _t['homes']
        eq('[tabs] every section heading is in one of the five tabs', [h for h in _homes if h[1] is None], [])
        def _home(key):
            return next((h[1] for h in _homes if h[0].startswith(key)), 'missing')
        eq('[tabs] ...each where it belongs: in car and Targets on Today, every offer on Offers, what the app paid '
           'and the records on Money, Gold, the line, the hours and $/mi on Strategy, runs, second jobs and waits on Runs',
           [_home(k) for k in ('In car', 'Targets', 'Every offer', 'earningsHead',
                                    'recordsHead', 'realHead', 'Gold tier', 'Where to draw the li',
                                    'blocksHead', 'ppmHead', 'refigHead', 'runsHead', 'pairsHead', 'waitsHead')],
           ['today', 'today', 'offers', 'money', 'money', 'money', 'strategy', 'strategy', 'strategy', 'strategy',
            'strategy', 'runs', 'runs', 'runs'])
        eq('[tabs] it opens on Today, the tab pressed and said so', (_t['first']['view'], _t['first']['selected']),
           ('today', ['today']))
        ok_('[tabs] Today: the figures, Close the shift and Targets, and not the list or the charts (%r)'
            % _t['first']['shown'],
            {'ladder', 'review', 'targets', 'caveats'} <= set(_t['first']['shown'])
            and not {'log', 'gold', 'blocksHead', 'runsHead', 'earnings'} & set(_t['first']['shown']))
        ok_('[tabs] Offers: the search, the chips and the list, nothing else (%r)' % _t['offers']['shown'],
            {'find', 'chips', 'log'} <= set(_t['offers']['shown'])
            and not {'ladder', 'gold', 'blocksHead', 'runsHead'} & set(_t['offers']['shown']))
        # Trends round three: on the full rig (this server) the three-hour
        # blocks and the weekday chart give way to one line that opens Trends;
        # lite keeps both (rpi/test_lite.py holds that side).
        ok_('[tabs] Strategy: the Gold card, the line, and "When to drive → Trends" in place of the time charts (%r)'
            % _t['strategy']['shown'],
            {'gold', 'advice', 'toTrends'} <= set(_t['strategy']['shown'])
            and not {'blocksHead', 'weekHead'} & set(_t['strategy']['shown'])
            and not {'log', 'ladder', 'runsHead'} & set(_t['strategy']['shown']))
        ok_('[tabs] Runs: the runs of scanning (%r)' % _t['runs']['shown'],
            'runsHead' in _t['runs']['shown'] and not {'log', 'gold'} & set(_t['runs']['shown']))
        ok_('[tabs] All: every one of them, the old page (%r)' % _t['all']['shown'],
            {'ladder', 'review', 'targets', 'log', 'gold', 'advice', 'toTrends', 'runsHead'} <= set(_t['all']['shown']))
        eq('[tabs] each tab its own address', [_t[v]['hash'] for v in ('offers', 'money', 'strategy', 'runs', 'all')],
           ['#offers', '#money', '#strategy', '#runs', '#all'])
        eq('[tabs] the last tab picked is the one the page opens on next time', (_t['remembered']['view'],
           _t['remembered']['kept']), ('money', 'money'))
        eq('[tabs] a tab\'s address and a section\'s own open that tab (#strategy, #gold, #earnings, #incar, '
           '#pairsHead)', [_t['#' + h]['view'] for h in ('strategy', 'gold', 'earnings', 'incar', 'pairsHead')],
           ['strategy', 'strategy', 'money', 'today', 'runs'])
        eq('[tabs] Today\'s Gold line opens the Gold card on Strategy', (_t['goldLink']['view'],
           'gold' in _t['goldLink']['shown']), ('strategy', True))
        eq('[tabs] no script error on the way', _t['errs'], [])
        eq('[tabs] a browser that refuses localStorage still opens on Today and changes tab, with no error',
           (_t['refused']['view'], _t['refused']['kept'], _t['refusedErrs']), ('runs', 'refused', []))
        eq('[tabs] the panel\'s Offers button still opens the page', _t['offersHref'], 'journal.html')
        ok_('[tabs] ...at 1024x600 the tabs are pressable (%dpx) and nothing scrolls sideways on any tab'
            % _t['panel']['shortest'], _t['panel']['shortest'] >= 44 and not _t['panel']['sideways']
            and not any(_t['panel ' + v] for v in ('offers', 'money', 'strategy', 'runs', 'today')))
        eq('[tabs] ...and stay at the top of the glass when the page scrolls', _t['panelScrolled']['navTop'], 0)
        # The navigation round (Dec 2026): links that land where they say,
        # and a row that fits the phone it is read on.
        _up = _t.get('upload') or {}
        eq('[upload first] the newest evening, its one earnings row on file, is not told to upload first',
           (_t.get('uploadNewest') or {}).get('shown'), False)
        eq('[upload first] the evening before, with no Uber earnings on file, on a server that takes them: '
           'Close the shift says to add the screenshots first, at its top, with a link to the upload box itself; it marks nothing',
           (_up.get('shown'), _up.get('href'), _up.get('first'), _up.get('marked'),
            'No Uber earnings on file for this day yet' in (_up.get('text') or '')),
           (True, '#earningsLead', True, 0, True))
        eq('[upload first] ...and the shift\'s closing link goes to the box too, not to the top of Money',
           _up.get('tail'), ['#earningsLead', '#earningsLead'])
        eq('[upload first] pressed, it opens Money with the box on the glass under the tabs',
           (_t['uploadLand']['view'], _t['uploadLand']['hash'], _t['uploadLand']['lead']),
           ('money', '#earningsLead', True))
        eq('[upload first] on All the closing link lands on the box; scrolled away and pressed again, with the '
           'address already in the bar, it lands again',
           (_t['againFirst']['view'], _t['againFirst']['lead'], _t['againAway'], _t['againSecond']['lead']),
           ('all', True, False, True))
        _nn, _nb, _nc = _t.get('nightNewest') or {}, _t.get('nightBefore') or {}, _t.get('nightClose') or {}
        eq('[end of the night] on Today, above Close the shift, three numbered steps in order: Uber\'s earnings to the '
           'box itself, Close the shift, tonight\'s totals on the shift page; each a 44px press on the glass, nothing '
           'marked (%r)' % _nn.get('shortest'),
           (_nn.get('shown'), _nn.get('nearReview'), _nn.get('steps'), _nn.get('hrefs'),
            (_nn.get('shortest') or 0) >= 44, _nn.get('inside'), _nn.get('marked'), _nn.get('sideways')),
           (True, True, ['Add Uber\u2019s earnings', 'Close the shift', 'Tonight\u2019s totals'],
            ['#earningsLead', '#review', 'shift.html'], True, True, 0, False))
        eq('[end of the night] ...step one says done on the newest evening, whose earnings row is on file, and not '
           'on the evening before, which has none; step two says how many cards still wait',
           (_nn.get('earn'), _nb.get('earn'), bool(re.match(r'^(\d+ cards? waits?|all answered)$', _nb.get('close') or ''))),
           ('done', 'none on file yet', True))
        eq('[end of the night] ...step two, pressed with Close the shift folded, opens it on Today and puts it on the glass',
           (_nc.get('view'), _nc.get('hash'), _nc.get('open'), _nc.get('seen')), ('today', '#review', True, True))
        _n3 = _t.get('night360') or {}
        eq('[end of the night] ...at 360px the three steps fit, each 44px tall, no sideways scroll (%r)'
           % _n3.get('shortest'),
           (_n3.get('shown'), _n3.get('count'), (_n3.get('shortest') or 0) >= 44, _n3.get('inside'), _n3.get('sideways')),
           (True, 3, True, True, False))
        eq('[fold] an address that is a fold (#review) or inside one (#reviewList) opens its tab and the fold',
           [(_t.get('fold ' + h) or {}).get('view') for h in ('review', 'reviewList')]
           + [(_t.get('fold ' + h) or {}).get('open') for h in ('review', 'reviewList')],
           ['today', 'today', True, True])
        _mo = _t.get('moneyOrder') or {}
        eq('[money] the upload box comes first: its lead straight under the heading, then the day, the picker and its '
           'note, and only then what was paid and rides against deliveries, then the days on file',
           (_mo.get('all'), _mo.get('lead'), _mo.get('inOrder')), (True, True, True))
        _ch = _t.get('change') or {}
        eq('[change] "Where to draw the line" carries a "change" to the keypad\'s Targets sheet, a finger wide and tall '
           '(%rx%r)' % (_ch.get('w'), _ch.get('h')),
           (_ch.get('href'), _ch.get('text'), _ch.get('shown'), _ch.get('inHead'),
            (_ch.get('h') or 0) >= 44 and (_ch.get('w') or 0) >= 44),
           ('index.html#targets', 'change', True, True, True))
        _cap = _t.get('cap') or {}
        eq('[ranges] the range row is captioned "Look back:", above it, so it does not read as a second row of tabs',
           (_cap.get('cap'), _cap.get('capFirst'), _cap.get('capShown')), ('Look back:', True, True))
        eq('[bar] the map page\'s link is "Map check", as the page heads itself, with a flag and not the panel\'s '
           'scan glyph', (_cap.get('map'), _cap.get('mapShown')), ('\u2691 Map check', True))
        for _w in (390, 360):
            _rw = _t.get('row %d' % _w) or {}
            eq('[tab row] at %dpx every tab is on the glass, none narrower or shorter than 44px (%r), no cue, '
               'no sideways scroll' % (_w, (_rw.get('narrowest'), _rw.get('shortest'))),
               (_rw.get('allOn'), _rw.get('over', 99) <= 0, (_rw.get('narrowest') or 0) >= 44,
                (_rw.get('shortest') or 0) >= 44, _rw.get('more'), _rw.get('sideways')),
               (True, True, True, True, False, False))
        _r3, _r3e = _t.get('row 320') or {}, _t.get('row 320 end') or {}
        eq('[tab row] at 320px, where they cannot all fit, a "\u203a" at the right edge says the row scrolls, and is '
           'gone once it is scrolled to the end; the page itself never scrolls sideways',
           (_r3.get('over', 0) > 0, _r3.get('more'), _r3.get('cue'), _r3e.get('more'), _r3.get('sideways'),
            (_r3.get('shortest') or 0) >= 44),
           (True, True, '"\u203a"', False, False, True))
        _te, _ts = _t.get('trEmpty') or {}, _t.get('trSeven') or {}
        eq('[trends empty] Trends opened on Today is empty and offers 7 days and 30 days there, nothing pressed '
           'for the driver',
           (_te.get('view'), _te.get('range'), _te.get('go'), _te.get('goShown'), _te.get('body')),
           ('trends', '1', ['7 days', '30 days'], True, False))
        eq('[trends empty] ...7 days pressed there presses the range row\'s own 7 days: the tab stays, the '
           'buttons go, the trends are drawn',
           (_ts.get('view'), _ts.get('range'), _ts.get('goShown'), _t.get('trErrs')),
           ('trends', '7', False, []))
        ok_('[tabs] on a phone (390px) too: pressable, no sideways scroll',
            _t['first']['shortest'] >= 44 and not any(_t[v]['sideways'] for v in ('offers', 'money', 'strategy',
                                                                                   'runs', 'all', 'today')))
finally:
    _tproc.terminate()
    try:
        _tproc.wait(timeout=5)
    except Exception:
        _tproc.kill()
    _tshutil.rmtree(_twork, ignore_errors=True)

# --- [rides] Rides or deliveries, by Uber's product, and the two set side by side
# The owner, Nov 2026: "can the offers page have an option to select uber rides
# specifically? Usually marked as uber x" and "I am curious how passenger rides
# differ from food delivery, it seems to often pay more per hour but not as
# efficient per mile". An invented journal through the real server's fold:
# six UberX rows and two Comfort rows the rig wrote `product` into (the Comfort
# pair with one leg read, the second lost), an older row with no field whose
# kept text the server reads again (UberX, productFrom 'text'), a two-leg card
# with none (a ride by card shape), and seven deliveries — one of them a
# two-leg DoorDash card, which no ride rule takes. Rides pay $36/hr on $12 over
# 8 miles ($1.50/mi), deliveries $24/hr on $8 over 2 ($4.00/mi); one of each
# taken and timed, with its record's own money.
RIDES_PAGE = r"""
const { chromium } = require('playwright');
const base = process.argv[2];
(async () => {
  let browser;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try { browser = await chromium.launch(exe ? { executablePath: exe } : {}); break; } catch (e) {}
  }
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }
  const out = {};
  const peek = (page) => page.evaluate(() => {
    const t = (s) => { const e = document.querySelector(s); return e && !e.hidden ? (e.textContent || '').replace(/\s+/g, ' ').trim() : null; };
    return {
      rows: [].slice.call(document.querySelectorAll('#log details.offer')).map((d) => d.getAttribute('data-id')),
      tags: [].slice.call(document.querySelectorAll('#log details.offer')).map((d) => {
        const g = d.querySelector('summary .tag.ride');
        return [d.getAttribute('data-id'), g ? g.textContent.trim() : null, g ? g.getAttribute('title') : null];
      }),
      kind: [].slice.call(document.querySelectorAll('#kindChips button[aria-pressed="true"]')).map((b) => b.getAttribute('data-kind')),
      products: document.getElementById('productChips').hidden ? null
        : [].slice.call(document.querySelectorAll('#productChips button')).map((b) =>
            [(b.textContent || '').replace(/\s+/g, ' ').trim(), b.getAttribute('aria-pressed')]),
      note: t('#findNote'), kindNote: t('#kindNote'),
      ppm: [].slice.call(document.querySelectorAll('#log details.offer .ppm')).map((b) => b.textContent.trim()),
      kinds: [].slice.call(document.querySelectorAll('#kinds .block')).map((b) =>
        [b.querySelector('.label').textContent.trim(), b.querySelector('.n').textContent.trim()]),
      vsSays: t('#rideVsSays'),
      vsRows: [].slice.call(document.querySelectorAll('#rideVsChart .rvk')).map((e) => (e.textContent || '').replace(/\s+/g, ' ').trim()),
      vsSpread: [].slice.call(document.querySelectorAll('#rideVsChart .rvs')).map((e) => (e.textContent || '').replace(/\s+/g, ' ').trim()),
      vsSecs: [].slice.call(document.querySelectorAll('#rideVsChart .rvsec')).map((e) => e.textContent.trim()),
      sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
      kept: (function () { try { return localStorage.getItem('uberscan.offers.kind.v1'); } catch (e) { return 'refused'; } })(),
    };
  });
  const ctx = await browser.newContext({ viewport: { width: 900, height: 900 } });
  const page = await ctx.newPage();
  const errs = [];
  page.on('pageerror', (e) => errs.push(String(e)));
  await page.goto(base + '/journal.html#all', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(1000);
  await page.click('#ranges button[data-days="0"]');
  await page.waitForTimeout(2000);
  out.all = await peek(page);
  await page.click('#kindChips button[data-kind="rides"]');
  await page.waitForTimeout(300);
  out.rides = await peek(page);
  await page.click('#productChips button[data-product="UberX"]');
  await page.waitForTimeout(300);
  out.uberx = await peek(page);
  await page.click('#sorts button[data-sort="payPerMile"]');
  await page.waitForTimeout(300);
  out.uberxPpm = await peek(page);
  await page.click('#sorts button[data-sort="newest"]');
  // Remembered: the page loaded again on this browser (a reload: a goto to
  // the same address and hash moves nothing), the range pressed again.
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(1000);
  await page.click('#ranges button[data-days="0"]');
  await page.waitForTimeout(2000);
  out.again = await peek(page);
  await page.click('#kindChips button[data-kind="deliveries"]');
  await page.waitForTimeout(300);
  out.deliveries = await peek(page);
  await page.click('#kindChips button[data-kind="all"]');
  await page.waitForTimeout(300);
  out.back = await peek(page);
  out.errs = errs;
  await ctx.close();
  // A phone at 360px: the chips, the tags and the paired chart fit.
  const ctx2 = await browser.newContext({ viewport: { width: 360, height: 780 } });
  const p2 = await ctx2.newPage();
  await p2.goto(base + '/journal.html#all', { waitUntil: 'domcontentloaded' });
  await p2.waitForTimeout(1000);
  await p2.click('#ranges button[data-days="0"]');
  await p2.waitForTimeout(2000);
  await p2.click('#kindChips button[data-kind="rides"]');
  await p2.waitForTimeout(300);
  out.narrow = await peek(p2);
  out.narrowChart = await p2.evaluate(() => {
    const c = document.getElementById('rideVsChart').getBoundingClientRect();
    return { right: c.right, width: window.innerWidth };
  });
  await ctx2.close();
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.log(JSON.stringify({ __crashed: String(e && e.stack || e) })); });
"""

_rwork = _ttemp.mkdtemp()
_rj = os.path.join(_rwork, 'journal.jsonl')
_RNOW = int(_ttime.time() * 1000) - 3600000


def _rrow(oid, i, pay, miles, per_hour, legs, **extra):
    at = _RNOW - i * 600000
    row = {'v': 3, 'id': oid, 'seq': 1, 'at': at, 'firstAt': at, 'pay': pay, 'minutes': 20.0,
           'miles': miles, 'perHour': per_hour, 'grossPerHour': per_hour, 'cost': 0.0,
           'costPerMile': 0, 'billedMinutes': 20.0, 'target': 25, 'band': 15, 'state': 'go',
           'legs': legs, 'whole': True, 'app': 'uber'}
    row.update(extra)
    return row


_RT = '5 min (1.2 mi) away Oak Ln, Harrowen 15 min (6.8 mi) trip'
_rrows = ([_rrow('u%d' % i, i, 12.0, 8.0, 36.0, 2, product='UberX') for i in range(1, 7)]
          + [_rrow('c%d' % i, 6 + i, 12.0, 8.0, 36.0, 1, product='Comfort') for i in (1, 2)]
          + [_rrow('old1', 9, 12.0, 8.0, 36.0, 2, text='UberX $12.00 ' + _RT),
             _rrow('shape1', 10, 12.0, 8.0, 36.0, 2)]
          + [_rrow('d%d' % i, 10 + i, 8.0, 2.0, 24.0, 1, product=None,
                   shop=True if i % 2 else None) for i in range(1, 7)]
          + [_rrow('dd1', 17, 8.0, 2.0, 24.0, 2, app='doordash', product=None)])
for _oid, _ph, _pm in (('u1', 28.0, 1.4), ('d1', 18.0, 2.5)):
    _rtook = _RNOW - 30 * 60000 if _oid == 'u1' else _RNOW - 20 * 60000
    _rrows.append({'v': 1, 'kind': 'order', 'id': '%s@%d' % (_oid, _rtook), 'offer': _oid, 'app': 'uber',
                   'places': True, 'at': _rtook + 1800000, 'seq': _rtook + 1800000, 'how': 'gps',
                   'card': {'pay': 12.0, 'minutes': 20, 'miles': 8},
                   'times': {'offered': _rtook - 30000, 'took': _rtook, 'ended': _rtook + 1500000},
                   'pickups': [], 'dropoff': {}, 'drive': {'miles': 9.0},
                   'money': {'pay': 12.0, 'minutes': 25, 'miles': 9.0, 'perHour': _ph, 'perMile': _pm,
                             'delivery': True}})
with open(_rj, 'w') as _fh:
    for _r in _rrows:
        _fh.write(json.dumps(_r) + '\n')
_rport = free_port()
_rproc = subprocess.Popen(['node', os.path.join(ROOT, 'server.js')],
                          env=dict(os.environ, SCANNER='0', PORT=str(_rport), HTTPS_PORT='0', JOURNAL=_rj),
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
_rbase = 'http://127.0.0.1:%d' % _rport
try:
    import urllib.request as _rurl
    for _ in range(120):
        try:
            _rurl.urlopen(_rbase + '/api/status', timeout=1).read()
            break
        except Exception:
            _ttime.sleep(0.1)
    _rdrv = os.path.join(_rwork, 'rides.js')
    open(_rdrv, 'w').write(RIDES_PAGE)
    _rrun = subprocess.run(['node', _rdrv, _rbase],
                           env=dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                                    PW_EXES=json.dumps([os.environ.get('CHROMIUM', ''),
                                                        '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'])),
                           capture_output=True, text=True, timeout=300)
    _rline = (_rrun.stdout or '').strip().split('\n')[-1] if _rrun.stdout else ''
    try:
        _rd = json.loads(_rline)
    except Exception:
        _rd = {'__crashed': (_rrun.stderr or '')[-400:]}
    if _rd.get('skip'):
        print('[rides] %s — skipping the rides checks' % _rd['skip'])
    elif _rd.get('__crashed'):
        eq('[rides] the rides driver ran', _rd['__crashed'], None)
    else:
        _RIDES = ['u1', 'u2', 'u3', 'u4', 'u5', 'u6', 'c1', 'c2', 'old1', 'shape1']
        _DELIV = ['d1', 'd2', 'd3', 'd4', 'd5', 'd6', 'dd1']
        eq('[rides] All lists every offer, with All pressed', (sorted(_rd['all']['rows']), _rd['all']['kind']),
           (sorted(_RIDES + _DELIV), ['all']))
        eq('[rides] Rides lists the cards that printed a product, the one read again from its text, and the '
           'two-leg card with none; not the two-leg DoorDash card', sorted(_rd['rides']['rows']), sorted(_RIDES))
        eq('[rides] ...with a chip for each product in the range, commonest first, its count beside it',
           _rd['rides']['products'], [['Every ride', 'true'], ['UberX 7', 'false'], ['Comfort 2', 'false']])
        ok_('[rides] ...and says how many are rides by card shape only (%r)' % _rd['rides']['kindNote'],
            '9 by the product the card printed (1 of them read again' in (_rd['rides']['kindNote'] or '')
            and '1 ride by card shape' in (_rd['rides']['kindNote'] or ''))
        ok_('[rides] ...and the sentence over the list names the selection (%r)' % _rd['rides']['note'],
            (_rd['rides']['note'] or '').startswith('10 of 17 offers, rides.'))
        eq('[rides] UberX lists the six the rig wrote and the older row read again from its text',
           sorted(_rd['uberx']['rows']), ['old1', 'u1', 'u2', 'u3', 'u4', 'u5', 'u6'])
        _tags = {t[0]: t for t in _rd['rides']['tags']}
        eq('[rides] each ride row carries its product as a tag, and the shape-only ride none',
           [_tags[i][1] for i in ('u1', 'c1', 'old1', 'shape1')], ['UberX', 'Comfort', 'UberX', None])
        ok_('[rides] ...the one read again from its text saying so (%r)' % _tags['old1'][2],
            'read again' in (_tags['old1'][2] or '') and 'read again' not in (_tags['u1'][2] or ''))
        eq('[rides] Best $/mi ranks within the UberX selection, each row its $/mi',
           (sorted(_rd['uberxPpm']['rows']), _rd['uberxPpm']['ppm']),
           (['old1', 'u1', 'u2', 'u3', 'u4', 'u5', 'u6'], ['$1.50/mi'] * 7))
        eq('[rides] the choice is kept on this browser: opened again, Rides and UberX are still pressed',
           (_rd['again']['kind'], [p[0] for p in (_rd['again']['products'] or []) if p[1] == 'true'],
            sorted(_rd['again']['rows'])),
           (['rides'], ['UberX 7'], ['old1', 'u1', 'u2', 'u3', 'u4', 'u5', 'u6']))
        eq('[rides] Deliveries lists the rest, the two-leg DoorDash card among them, and no product chips',
           (sorted(_rd['deliveries']['rows']), _rd['deliveries']['products']), (sorted(_DELIV), None))
        eq('[rides] All puts every row back and takes the sentences away',
           (len(_rd['back']['rows']), _rd['back']['note'], _rd['back']['kindNote']), (17, None, None))
        # The kinds chart: a card that printed its product is a ride whatever
        # its legs read — the two Comfort rows lost their second leg, and the
        # old rule filed them "Not stated".
        eq('[rides] the kinds chart counts the product: Rides holds all ten rides (the one-leg Comfort pair '
           'among them), and the DoorDash two-leg card still by its shape',
           dict((k, int(n)) for k, n in _rd['all']['kinds']), {'Rides': 11, 'Shop': 3, 'Not stated': 3})
        eq('[rides] rides against deliveries, in plain words over the range',
           _rd['all']['vsSays'], 'Rides: median $36/hr against $24 for deliveries; $/mi $1.50 against $4.00 '
           '(n=10 rides, 7 deliveries).')
        eq('[rides] ...drawn for the offers (rides, UberX with five or more, deliveries) and for the orders '
           'taken and timed', (_rd['all']['vsSecs'], _rd['all']['vsRows']),
           (['Offers, as the card put them', 'Orders taken and timed'],
            ['Rides 10', '· UberX 7', 'Deliveries 7', 'Rides 1', 'Deliveries 1']))
        ok_('[rides] ...each with its spread, quartiles and top tenth, and the real ones off the records\' money (%r)'
            % _rd['all']['vsSpread'][3:],
            _rd['all']['vsSpread'][0] == '$/hr $36 · $36 · $36, top tenth $36 (n=10); '
                                         '$/mi $1.50 · $1.50 · $1.50, top tenth $1.50 (n=10)'
            and _rd['all']['vsSpread'][3].startswith('$/hr $28') and '$/mi $1.40' in _rd['all']['vsSpread'][3]
            and _rd['all']['vsSpread'][4].startswith('$/hr $18') and '$/mi $2.50' in _rd['all']['vsSpread'][4])
        eq('[rides] at 360px the chips, the tags and the paired chart fit, nothing scrolls sideways',
           (_rd['narrow']['sideways'], _rd['narrowChart']['right'] <= _rd['narrowChart']['width']), (False, True))
        eq('[rides] no script error on the way', _rd['errs'], [])
finally:
    _rproc.terminate()
    try:
        _rproc.wait(timeout=5)
    except Exception:
        _rproc.kill()
    _tshutil.rmtree(_rwork, ignore_errors=True)

# --- [nights] The list of every offer folded by night; [contents] the long tabs' contents lines
# The navigation round, Dec 2026: a month of the list was some 24 phone
# screens, so each night's heading is its fold, the newest open, and each
# heading's counts are the night's whole, not the rows drawn — LOG_MAX cuts
# the list at 300 and a heading over a cut night used to be checked only by
# eye. An invented journal through the real server's fold: 340 offers a
# quarter of an hour apart, about four nights, the list cut inside the
# oldest; half of them UberX rides at $36/hr and half deliveries; a tick on
# every 25th; and $17.77 on one offer in the newest night and one in the
# third, for the search. Then the long tabs' contents lines and the
# cross-links, at 900px and at 360px.
NIGHTS_PAGE = r"""
const { chromium } = require('playwright');
const base = process.argv[2];
(async () => {
  let browser;
  for (const exe of JSON.parse(process.env.PW_EXES || '[]').concat([null])) {
    try { browser = await chromium.launch(exe ? { executablePath: exe } : {}); break; } catch (e) {}
  }
  if (!browser) { console.log(JSON.stringify({ skip: 'no chromium' })); return; }
  const out = {};
  const watchdog = setTimeout(() => { console.log(JSON.stringify({ __hung: true })); process.exit(2); }, 200000);
  watchdog.unref();
  // The nights as drawn: each fold's day, whether it is open, its heading,
  // how many rows it holds; and, off /api/journal itself, each night's count
  // and ticks by the page's 4am rule, written out again here.
  const nights = (page) => page.evaluate(async () => {
    const folds = [].slice.call(document.querySelectorAll('#log details.night')).map((d) => {
      const s = d.querySelector('summary.day');
      return { day: d.getAttribute('data-day'), open: d.open,
               says: (s.querySelector('span').textContent || '').replace(/\s+/g, ' ').trim(),
               rows: d.querySelectorAll('details.offer').length,
               height: Math.round(s.getBoundingClientRect().height) };
    });
    return { folds: folds, rows: document.querySelectorAll('#log details.offer').length,
             loose: document.querySelectorAll('#log > details.offer').length,
             more: (document.getElementById('more').textContent || '').trim(),
             sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth };
  });
  const truth = (page) => page.evaluate(async () => {
    const j = await (await fetch('/api/journal?days=0')).json();
    const key = (at) => { const d = new Date(at); d.setHours(d.getHours() - 4); d.setHours(0, 0, 0, 0); return d.toDateString(); };
    const by = {};
    (j.offers || []).forEach((o) => {
      const k = key(o.at);
      by[k] = by[k] || { n: 0, took: 0 };
      by[k].n++;
      if (o.accepted === true) by[k].took++;
    });
    return by;
  });
  const ctx = await browser.newContext({ viewport: { width: 900, height: 900 } });
  const page = await ctx.newPage();
  const errs = [];
  page.on('pageerror', (e) => errs.push(String(e)));
  await page.goto(base + '/journal.html#offers', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(1000);
  await page.click('#ranges button[data-days="0"]');
  await page.waitForTimeout(2000);
  out.first = await nights(page);
  out.truth = await truth(page);
  // A search: the nights it found rows on, open.
  await page.fill('#find', '$17.77');
  await page.waitForTimeout(500);
  out.found = await nights(page);
  await page.fill('#find', '');
  await page.waitForTimeout(500);
  out.cleared = await nights(page);
  // The second night opened by a press on its heading, then a ✓ on a row
  // inside it that is folded: the tick lands, the night stays open across
  // the reload a tick makes, the row stays folded.
  await page.click('#log details.night:nth-of-type(2) > summary');
  await page.waitForTimeout(200);
  out.opened = await nights(page);
  const target = await page.evaluate(() => {
    const d = [].slice.call(document.querySelectorAll('#log details.night'))[1];
    const row = [].slice.call(d.querySelectorAll('details.offer')).filter((r) => !r.open
      && r.querySelector('summary [data-act="took"]').getAttribute('aria-pressed') !== 'true')[0];
    return row ? row.getAttribute('data-id') : null;
  });
  out.target = target;
  if (target) {
    await page.click('#log details.offer[data-id="' + target + '"] summary [data-act="took"]');
    await page.waitForTimeout(1500);
    out.ticked = await page.evaluate((id) => {
      const r = document.querySelector('#log details.offer[data-id="' + id + '"]');
      const n = r && r.closest('details.night');
      return r ? { on: r.querySelector('summary [data-act="took"]').getAttribute('aria-pressed'),
                   rowOpen: r.open, nightOpen: !!(n && n.open), nightIndex:
                   [].slice.call(document.querySelectorAll('#log details.night')).indexOf(n) } : null;
    }, target);
    out.afterTick = await nights(page);
    out.truthAfter = await truth(page);
  }
  // Best $/mi: a ranking, no nights; Newest puts them back.
  await page.click('#sorts button[data-sort="payPerMile"]');
  await page.waitForTimeout(300);
  out.ranked = await nights(page);
  await page.click('#sorts button[data-sort="newest"]');
  await page.waitForTimeout(300);
  // [contents] Strategy's line: the visible headings, in order, as links.
  const contents = (tab) => page.evaluate((tab) => {
    const box = document.getElementById('contents-' + tab);
    const t = document.getElementById('tab-' + tab);
    const want = [].slice.call(t.querySelectorAll('h2')).filter((h) => !h.closest('[hidden]')).map((h) => {
      const sec = h.closest('section');
      return '#' + (h.id || (sec && sec.id));
    });
    return { hidden: box.hidden, first: t.firstElementChild === box,
             links: [].slice.call(box.querySelectorAll('a')).map((a) => a.getAttribute('href')),
             words: [].slice.call(box.querySelectorAll('a')).map((a) => a.textContent.trim()),
             shortest: Math.min.apply(null, [].slice.call(box.querySelectorAll('a')).map((a) => a.getBoundingClientRect().height)),
             want: want };
  }, tab);
  await page.click('#tabs button[data-view="strategy"]');
  await page.waitForTimeout(300);
  out.strategy = await contents('strategy');
  out.money = await contents('money');
  out.runs = await contents('runs');
  // Each link lands: its tab shown and its section at the top, under the tab row.
  out.lands = [];
  for (const href of out.strategy.links) {
    await page.click('#tabs button[data-view="strategy"]');
    await page.waitForTimeout(100);
    await page.click('#contents-strategy a[href="' + href + '"]');
    await page.waitForTimeout(250);
    out.lands.push(await page.evaluate((href) => {
      const e = document.getElementById(href.slice(1));
      const r = e.getBoundingClientRect();
      const nav = document.getElementById('tabs').getBoundingClientRect();
      return [href, document.getElementById('app').getAttribute('data-view'),
              r.top >= nav.bottom - 2 && r.top < window.innerHeight / 2];
    }, href));
  }
  // A section hidden: gone from the line, rebuilt with no press.
  out.dropped = await page.evaluate(async () => {
    const h = document.getElementById('kindsHead');
    const sec = h.closest('section');
    sec.hidden = true;
    await new Promise((r) => setTimeout(r, 50));
    const links = [].slice.call(document.querySelectorAll('#contents-strategy a')).map((a) => a.getAttribute('href'));
    sec.hidden = false;
    await new Promise((r) => setTimeout(r, 50));
    const back = [].slice.call(document.querySelectorAll('#contents-strategy a')).map((a) => a.getAttribute('href'));
    return { without: links.indexOf('#kindsHead') === -1, back: back.indexOf('#kindsHead') !== -1 };
  });
  // Cross-links: where both ends show, each lands on the other.
  out.xlinks = await page.evaluate(() => [].slice.call(document.querySelectorAll('a.xlink')).map((a) => {
    const host = a.parentNode.tagName === 'P' ? a.parentNode : a;
    return [a.getAttribute('data-to'), a.getAttribute('href'), !host.closest('[hidden]') && !a.hidden];
  }));
  const go = async (sel) => {
    await page.click(sel);
    await page.waitForTimeout(300);
    return page.evaluate(() => {
      const e = document.getElementById(location.hash.slice(1));
      const r = e ? e.getBoundingClientRect() : null;
      return [location.hash, document.getElementById('app').getAttribute('data-view'),
              !!r && r.top >= 0 && r.top < window.innerHeight / 2];
    });
  };
  await page.click('#tabs button[data-view="strategy"]');
  await page.waitForTimeout(100);
  out.toMoney = await go('#rideVs a.xlink');
  // Second jobs: no pairs in this journal, so no link — then the heading
  // shown, and the link presses "During a job" and opens the list.
  out.pairsBefore = await page.evaluate(() => !!document.querySelector('a.xlink[data-to="chips"]').closest('[hidden]'));
  await page.evaluate(() => { document.getElementById('pairsHead').hidden = false; });
  await page.click('#tabs button[data-view="runs"]');
  await page.waitForTimeout(150);
  out.toChips = await go('a.xlink[data-to="chips"]');
  out.busyPressed = await page.evaluate(() => document.querySelector('#chips button[data-pick="busy"]').getAttribute('aria-pressed'));
  await page.evaluate(() => { document.getElementById('pairsHead').hidden = true;
                              document.querySelector('#chips button[data-pick="all"]').click(); });
  // Targets and Where to draw the line, where both show.
  // Shown by hand where this journal is too short for the server's targets:
  // the links are about where they land, not about the lines.
  out.bothLines = await page.evaluate(async () => {
    const was = [!document.getElementById('targets').hidden, !document.getElementById('advice').hidden];
    document.getElementById('targets').hidden = false;
    document.getElementById('advice').hidden = false;
    await new Promise((r) => setTimeout(r, 50));
    return was;
  });
  await page.click('#tabs button[data-view="today"]');
  await page.waitForTimeout(100);
  out.toAdvice = await go('#targets a.xlink');
  out.toTargets = await go('#advice a.xlink');
  out.errs = errs;
  await ctx.close();
  // A phone at 360px: the folds, the headings and the contents line fit.
  const ctx2 = await browser.newContext({ viewport: { width: 360, height: 780 } });
  const p2 = await ctx2.newPage();
  await p2.goto(base + '/journal.html#offers', { waitUntil: 'domcontentloaded' });
  await p2.waitForTimeout(1000);
  await p2.click('#ranges button[data-days="0"]');
  await p2.waitForTimeout(2000);
  out.narrow = await nights(p2);
  await p2.click('#tabs button[data-view="strategy"]');
  await p2.waitForTimeout(300);
  out.narrowStrategy = await p2.evaluate(() => ({
    sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
    right: Math.max.apply(null, [].slice.call(document.querySelectorAll('#contents-strategy a')).map((a) => a.getBoundingClientRect().right)),
    width: window.innerWidth }));
  await ctx2.close();
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.log(JSON.stringify({ __crashed: String(e && e.stack || e) })); });
"""

_nwork = _ttemp.mkdtemp()
_nj = os.path.join(_nwork, 'journal.jsonl')
_NNOW = int(_ttime.time() * 1000) - 600000


def _nrow(i):
    at = _NNOW - i * 900000
    ride = i % 2 == 0
    row = {'v': 3, 'id': 'n%d' % i, 'seq': 1, 'at': at, 'firstAt': at, 'pay': 12.0 if ride else 8.0,
           'minutes': 20.0, 'miles': 8.0 if ride else 2.0, 'perHour': 36.0 if ride else 24.0,
           'grossPerHour': 36.0 if ride else 24.0, 'cost': 0.0, 'costPerMile': 0, 'billedMinutes': 20.0,
           'target': 25, 'band': 15, 'state': 'go' if ride else 'no', 'legs': 2 if ride else 1,
           'whole': True, 'app': 'uber'}
    if ride:
        row['product'] = 'UberX'
    return row


_nrows = [_nrow(i) for i in range(340)]
_nkey = lambda at: (_dt.datetime.fromtimestamp(at / 1000.0) - _dt.timedelta(hours=4)).date()
_nnights = sorted(set(_nkey(r['at']) for r in _nrows), reverse=True)
# $17.77 on the newest offer of the newest night and on one in the third.
_nrows[0]['pay'] = 17.77
_nthird = [r for r in _nrows if _nkey(r['at']) == _nnights[2]][3]
_nthird['pay'] = 17.77
_nmarks = [{'v': 1, 'kind': 'mark', 'at': r['at'] + 60000, 'id': r['id'], 'accepted': True}
           for r in _nrows[::25]]
with open(_nj, 'w') as _fh:
    for _r in sorted(_nrows + _nmarks, key=lambda x: x['at']):
        _fh.write(json.dumps(_r) + '\n')
_nport = free_port()
_nproc = subprocess.Popen(['node', os.path.join(ROOT, 'server.js')],
                          env=dict(os.environ, SCANNER='0', PORT=str(_nport), HTTPS_PORT='0', JOURNAL=_nj),
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
_nbase = 'http://127.0.0.1:%d' % _nport
try:
    import urllib.request as _nurl
    for _ in range(120):
        try:
            _nurl.urlopen(_nbase + '/api/status', timeout=1).read()
            break
        except Exception:
            _ttime.sleep(0.1)
    _ndrv = os.path.join(_nwork, 'nights.js')
    open(_ndrv, 'w').write(NIGHTS_PAGE)
    _nrun = subprocess.run(['node', _ndrv, _nbase],
                           env=dict(os.environ, NODE_PATH=os.pathsep.join(NODE_PATHS),
                                    PW_EXES=json.dumps([os.environ.get('CHROMIUM', ''),
                                                        '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'])),
                           capture_output=True, text=True, timeout=300)
    _nline = (_nrun.stdout or '').strip().split('\n')[-1] if _nrun.stdout else ''
    try:
        _nd = json.loads(_nline)
    except Exception:
        _nd = {'__crashed': (_nrun.stderr or '')[-400:]}
    if _nd.get('skip'):
        print('[nights] %s — skipping the nights checks' % _nd['skip'])
    elif _nd.get('__hung'):
        eq('[nights] the nights driver finished', 'hung', None)
    elif _nd.get('__crashed'):
        eq('[nights] the nights driver ran', _nd['__crashed'], None)
    else:
        _f = _nd['first']
        _tr = _nd['truth']

        def _ncount(says):
            m = re.search(r'(\d+) offers?', says)
            return int(m.group(1)) if m else None

        def _ntook(says):
            m = re.search(u'✓ (\\d+) for', says)
            return int(m.group(1)) if m else 0

        eq('[nights] the list is folded by night, every row inside a night, none loose',
           (len(_f['folds']) >= 3, _f['loose'], sum(n['rows'] for n in _f['folds']) == _f['rows']), (True, 0, True))
        eq('[nights] the newest night open, every earlier one shut',
           [n['open'] for n in _f['folds']], [True] + [False] * (len(_f['folds']) - 1))
        ok_('[nights] the list is cut at 300 and says so (%r)' % _f['more'],
            _f['rows'] == 300 and 'Showing the most recent 300 of 340' in _f['more'])
        eq('[nights] each heading counts its whole night off the data, the night the cut falls in too',
           [_ncount(n['says']) for n in _f['folds']], [_tr[n['day']]['n'] for n in _f['folds']])
        eq('[nights] ...and its ticks', [_ntook(n['says']) for n in _f['folds']],
           [_tr[n['day']]['took'] for n in _f['folds']])
        _cut = _f['folds'][-1]
        ok_('[nights] the cut night holds fewer rows than its count, and its heading says how many are here (%r)'
            % _cut['says'], _cut['rows'] < _tr[_cut['day']]['n']
            and (' %d listed here' % _cut['rows']) in _cut['says'])
        no_('[nights] ...a whole night says nothing of the kind', 'listed here' in _f['folds'][0]['says'])
        ok_('[nights] each heading is a 44px press (%r)' % [n['height'] for n in _f['folds']],
            min(n['height'] for n in _f['folds']) >= 44)
        _fo = _nd['found']
        eq('[nights] a search opens the nights it found rows on, the newest and the third, and draws no other',
           ([n['day'] for n in _fo['folds']], [n['open'] for n in _fo['folds']], _fo['rows']),
           ([_f['folds'][0]['day'], _f['folds'][2]['day']], [True, True], 2))
        eq('[nights] ...its headings still count the whole night',
           [_ncount(n['says']) for n in _fo['folds']], [_tr[n['day']]['n'] for n in _fo['folds']])
        eq('[nights] clearing the search puts the newest open and the rest shut again',
           ([n['open'] for n in _nd['cleared']['folds']], _nd['cleared']['rows']),
           ([True] + [False] * (len(_f['folds']) - 1), 300))
        eq('[nights] a press on an earlier heading opens that night', [n['open'] for n in _nd['opened']['folds']][:3],
           [True, True, False])
        ok_('[nights] a folded row in it to tick (%r)' % _nd.get('target'), _nd.get('target'))
        eq('[nights] the ✓ on that folded row lands; the row stays folded and its night open across the reload',
           _nd.get('ticked'), {'on': 'true', 'rowOpen': False, 'nightOpen': True, 'nightIndex': 1})
        _at = _nd.get('afterTick') or {'folds': []}
        eq('[nights] ...and the night\'s heading counts the new tick, off the data',
           [_ntook(n['says']) for n in _at['folds']],
           [(_nd.get('truthAfter') or {}).get(n['day'], {}).get('took', 0) for n in _at['folds']])
        eq('[nights] ...one more than before, on that night', _ntook(_at['folds'][1]['says']) if _at['folds'] else None,
           _ntook(_f['folds'][1]['says']) + 1)
        eq('[nights] Best $/mi is a ranking: no nights, the rows loose, capped as before',
           (len(_nd['ranked']['folds']), _nd['ranked']['loose']), (0, 300))
        eq('[nights] at 360px no sideways scroll, the newest night open', (_nd['narrow']['sideways'],
           _nd['narrow']['folds'][0]['open'] if _nd['narrow']['folds'] else None), (False, True))
        _s = _nd['strategy']
        ok_('[contents] Strategy opens on a line of links to the sections it shows, in order (%r)' % _s,
            not _s['hidden'] and _s['first'] and len(_s['links']) >= 2 and _s['links'] == _s['want'])
        ok_('[contents] ...worded as the headings, without their small print (%r)' % _s['words'],
            'Where to draw the line' in _s['words'] and not any('·' in w or w.endswith('change') for w in _s['words']))
        ok_('[contents] ...each a 44px press (%r)' % _s['shortest'], _s['shortest'] >= 44)
        eq('[contents] each link opens Strategy with its section at the top, under the tab row',
           [l for l in _nd['lands'] if not (l[1] == 'strategy' and l[2])], [])
        eq('[contents] a section hidden leaves the line, and comes back, with no press', _nd['dropped'],
           {'without': True, 'back': True})
        eq('[contents] a tab showing fewer than two sections has no line (Money: %r, Runs: %r)'
           % (_nd['money']['want'], _nd['runs']['want']),
           (_nd['money']['hidden'] == (len(_nd['money']['want']) < 2),
            _nd['runs']['hidden'] == (len(_nd['runs']['want']) < 2)), (True, True))
        _x = dict((x[0], x) for x in _nd['xlinks'])
        eq('[xlinks] with nothing paid on file: the rides card on Strategy goes to Money\'s top, and the '
           'Trends paid fold\'s link to the paid range is hidden with its target',
           (_x['ridesPaid'][1:], _x['paidRange'][2]), (['#money', True], False))
        eq('[xlinks] ...and pressed, opens Money', _nd['toMoney'][:2], ['#money', 'money'])
        eq('[xlinks] Second jobs: no link while there are none, then it presses "During a job" and opens the list',
           (_nd['pairsBefore'], _nd['toChips'], _nd['busyPressed']), (True, ['#chips', 'offers', True], 'true'))
        eq('[xlinks] Targets and Where to draw the line, each a press from the other (shown as drawn: %r)'
           % _nd['bothLines'], (_nd['toAdvice'], _nd['toTargets']),
           (['#advice', 'strategy', True], ['#targets', 'today', True]))
        eq('[contents] at 360px Strategy\'s line wraps on the glass, nothing scrolls sideways',
           (_nd['narrowStrategy']['sideways'], _nd['narrowStrategy']['right'] <= _nd['narrowStrategy']['width']),
           (False, True))
        eq('[nights] no script error on the way', _nd['errs'], [])
finally:
    _nproc.terminate()
    try:
        _nproc.wait(timeout=5)
    except Exception:
        _nproc.kill()
    _tshutil.rmtree(_nwork, ignore_errors=True)

print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
      else '\nAll %d offers-page checks passed' % ok)
sys.exit(1 if bad else 0)
