#!/usr/bin/env python3
"""What each order taken on a shift really took, beside what its card said.

    python3 tools/shift_report.py --journal rpi/journal.jsonl --gps ~/gpslog --day 2026-10-12
    python3 tools/shift_report.py --journal rpi/journal.jsonl --gps ~/gpslog --day 2026-10-12 --csv
    python3 tools/shift_report.py --journal rpi/journal.jsonl --gps ~/gpslog --day 2026-10-12 --json
    python3 tools/shift_report.py --journal rpi/journal.jsonl --gps ~/gpslog --day 2026-10-12 \
        --to 2026-10-18 --csv ~/order-records.csv
    python3 tools/shift_report.py --journal rpi/journal.jsonl --gps ~/gpslog --day 2026-10-12 --strategy
    python3 tools/shift_report.py --journal rpi/journal.jsonl --gps ~/gpslog --day 2026-10-12 \
        --to 2026-10-18 --strategy

One row per order taken: its app and card pay, the card's minutes and miles,
when Took was pressed, when and how the order ended, the minutes that really
passed, the miles the GPS log says the car drove in between, the minutes
stopped at the restaurant and at the door, whether another order was in the
car at the same time, and the card's pay over the minutes that really passed.
Then a short table by app and by the card's minutes: the median of actual over
card minutes, and the median actual $/hr. It describes; it recommends nothing.

Above the orders, THE SHIFT'S TOTALS, off the GPS log alone (totals(), and
the comment above it on gaps): when the rig began and stopped logging, when
the car left the place the log began and got back to it, the miles, the
minutes moving and stopped, every stop of 4 minutes or more by its time,
length and miles from that place, every gap in the log, and the day's count
of orders. Text only; the CSV stays one row per order. What the card paid
against what the app paid is not here: the rig never sees the earnings.

THE NIGHT IN FIGURES, above everything (shift_figures; review, Dec 2026):
what the night paid per hour after the miles really driven, which no page
said. Every net in the project took the cost off the CARD's miles only
(strategy.js, trends.js takeOf, server.js shiftSummary), so the miles
between orders — driving to the next card, home — were free on every one.
Here: the cards' pay of the day's orders (an untrusted card, one canceled on
the phone, left out and counted), what the app paid beside it where a
screenshot matched (a guessed amount left out), the hours on shift as the
GPS log has them (rig on to rig off, gaps in the log out — said so, since the
Trends tile's hours online are the scanning's and may differ), gross $/hr,
the GPS miles and the share of them driven with no order held, net $/hr
after the driver's cost per mile on those miles (miles in a gap are not
counted, so the cost is the least it was), and the time split into waiting
with no order, at stores, and with an order. With no GPS log there are no
hours and no net, and the block says so. It describes; nothing reads it.

THE DRIVE TALLY, where the journal has one (drive_figures; Dec 2026). The GPS
logs never leave the Pi, so on the NucBox's copy the block above had no hours,
no miles and no net. Since this round the full rig writes a `kind: 'drive'`
row every five minutes (rpi/scan_pi.py DriveRows, rpi/gps.py DriveTally): the
miles it saw the car move, those moved with an order in the car (the note
server.js leaves for the scanner), and the seconds moving, stopped, stopped
with an order in the car, with an order in the car at all, and with no usable
fix — counts only, no position. Where the day has those rows the GPS miles,
the share with no order held and the minutes stopped waiting come from them,
and the hours too when there is no GPS log; with none, everything is as it
was. A drive-tally section prints the same figures per hour block. Miles in a
stretch with no usable fix are in neither source, and the text says so.

A REPORT, AND NOTHING DECIDES ON IT. Nothing on the rig imports this file or
its output: not the live rating, not the target, not advice.js, not the panel.
One thing shows it: since 22 Oct 2026 the phone's shift page (shift.html)
asks server.js's GET /api/shift, which runs this file with --json and passes
the answer through untouched — a page that reads, and nothing on the server
keeps or weighs it. tools/test_shift_report.py holds both by name: server.js
and shift.html the only files that name it. AUDITS.md's Settled entry on
re-timing an offer ends "The honest route to the driver's actual question
needs elapsed times, not a model of them", and this is those elapsed times,
measured, after the shift. Turning them into a rule — a pace, a floor, a
per-app line — is what Settled refuses, and this file does not take the step.

NO COST LEDGER, AND NO $/MILE RULE. The GPS miles are a measurement printed
beside the card's own miles. No receipts are kept or costed here: a car-cost
ledger is refused in Settled. The one figure that multiplies miles by a cost
is the night's net $/hr (shift_figures, below), and the cost is the driver's
own setting, the one every offer row is rated with (`costPerMile`), applied to
the GPS miles of the whole shift — the honest version of the net every other
page works on the card's miles alone. It is a description of the night; it
reaches no verdict, no line and no rule. Pay over those miles is written in
one place, the records CSV below (`actual_per_mile`, rates()), at the owner's request of 7
Nov 2026 to "document as much as possible about an order", as a RECORD of what
an order paid against what was driven — the offers page already reads $/mi off
the card the same way — and nothing anywhere decides on it: judging offers by
$/mile is the rule Settled refuses, and that stands. Nothing here works
minutes out of miles either; every minute printed is a clock reading
subtracted from another.

NO ADDRESS AND NO COORDINATE IN THE OUTPUT. The journal's offer rows carry the
card's text, pickup and dropoff, and the GPS log is nothing but positions. The
report prints none of them — the app is read off the card's text by
offer_parser.screen_type, the same function the scanner names it with, and the
text goes no further. Positions are used for distances and stops and are
never printed, in the text or the CSV. One thing off the pickup is printed,
in one place: the STORE'S NAME in the "Restaurant waits" section (below), the
pickup less Uber's bracketed street, and nothing for a pickup that is a door
or a corner (store_name). The one exception is a FILE, not the output: `--csv
PATH` writes the records CSV (to_records_csv) with each order's store, pickup
and dropoff in it, to a path the owner names, from the owner's own journal —
a record nobody can match to a delivery a year on is not much of a record.
It holds no coordinate either. The text, the stdout CSV and the --json the
phone's shift page shows stay as this paragraph says.

THE ORDER RECORD, since 7 Nov 2026: server.js writes one `kind: 'order'` row
as each order leaves the car (orderRow), saying how it ended and everything
the server knew of it. Where an order has one (records(), _record_for: the
newest per order, an undone press left out, its Took within RECORD_MATCH_S of
the mark's), its end, its pinning and — where the offer rows are gone — its
card are read off that row (ended_by_record) by the same rules and in the same
words the drop rows below are read by, and the rest of this docstring applies
unchanged: too soon, never driven, the summary. A day before the record, or an
order whose record was never written, is rebuilt from the drop rows as it
always was, and says so ("rebuilt"). With no GPS log here, an order's miles are
the record's odometer (the server's own count by this file's JITTER_M step),
and the row says so; with a log, the log.

WHAT $/HR TO EXPECT, with --strategy (the owner, 7 Nov 2026: "being able to
know what is a good $/hr and $/mi metrics to expect would help decide which
offers to take and which to decline"): a short section, for the day or for
--day through --to, worked out by tools/strategy.js — the module the NucBox
report's Strategy tab is drawn from, so the two say one thing in one set of
words — and run as a child (`node`), not copied: what offers looked like, what
the cards turned into, and what holding out for each line of the panel's $/hr
would have paid per hour on shift. This file hands it the window's offer
readings as the journal holds them (it folds them, one per card; a card the
driver hid stays hidden) and its orders as THIS file judged them: an order's
minutes only where it is reliable here, its miles the GPS log's or the
record's odometer (measure). It prints no place: no area is asked for. A
description, like the rest; without node on the machine the section says so
and the report is otherwise unchanged. The phone's shift page never asks for
it.

RESTAURANT WAITS, the owner's request of 22 Oct 2026: by store, how many of
the day's orders were measured waiting at it and the median minutes. An
order counts when its pickup was visited ONCE, by the GPS (`visit` row `by:
'gps'`), and the stop before that row was found in the log (its restaurant
minutes, dwell()); a planner's visit is when the planner was read, not when
the car left, and two visits are two stores. The rig keeps its own history
of the same thing, keyed by the store's pin (server.js storeWaitFor,
store-waits.json); the journal holds no position and no dwell start, so
this is how a past day's waits are seen. A description, like the rest.
Since the 7 Nov 2026 shift (6 of its 9 pickups unpinned, so one store
measured), a pickup with no GPS visit is timed FROM THE STOP PATTERN: the
first stop of STOP_WAIT_MIN_S or more after the Took that is not the door
and not another order's (stop_waits, and the comment above it), counted
apart from the visits. Each store prints its waits, the median and the
worst; each order its pickup wait and its card against the clock split
into waiting and the rest; the shift its minutes at stores and their share
of the time the rig was on, and what the waits cost: card $/hr against
actual (wait_totals). Descriptive, every figure a clock less a clock.

WHAT COUNTS AS AN ORDER, read off the journal's marks the way server.js's
latestPerOfferUncached folds them: the newest mark wins, by its `at`, and an
offer whose newest answer is `true` was taken; a `null` or a `false` after it
takes it back. Its Took is the panel press that put it in the car (`via:
'panel'`, or no `via` from a page older than the field): the first `true`
after the last answer that was not one. Since 19 Oct 2026 the offers
page's ✓ on a recent card is a Took too, and its mark row says so (`via:
'offers'`, `inCar: true`: server.js offersTickHolds). Any other `true` from the
offers page or the end-of-shift review labels the card and puts nothing in the
car, so an order marked only there has no Took and no times, and says so.

HOW AN ORDER ENDED is its first drop row at or after the Took: a press of Drop
(the row has no `by`), `gps` (the server saw the car leave the pinned door),
`chooser` (Drop with two in the car, the driver picking which), or `replaced`
(a later Took put it down — its time is the next Took, not a delivery), or
`expiry` (the order outlived its own clock and the server stopped counting it;
server.js's expiredRows dates the row at that moment, holdEnds). An expired
order is printed "expired", and its minutes are NOT measured: Took to that row
is the card's own minutes x 1.5 + 10, which is the card again, not a
measurement. Its row is still worth having, because it is when the order left
the server's count, which bounds the orders carried alongside it. An order
with no drop row at all has no end on record: the server lost the hold, or it
expired before the server wrote expiry rows. `replaced`, `expiry` and no-row
are all UNRELIABLE, marked on the row, and left out of the summary.

PUT DOWN WITH ANOTHER, AND TOO SOON, is not a delivery either (the 26 Oct
shift's #8, too_soon). One press of Drop or of the chooser can put
two orders down at once — both drop rows carry the same `at` — and on 26 Oct
one of the two was an Uber "Early look" taken 113 s before: "1.9 min, $415/hr,
reliable", against a card of 20 min. Whether that order was ever delivered
the journal cannot say; what it can say is that its end was the other
order's press, not its own delivery. So an order put down by a press (Drop or
chooser) within TOGETHER_S of another order's end, and whose minutes are
under TOO_SOON of its card's, is UNRELIABLE, its row names the other order
and how long after its Took, and it is left out of the summary like the rest.
An order carried the whole way with another (an add-on put down with the
order it was added to, at its own door) passes: its minutes are its card's
or more.

...AND TOO SOON ON ITS OWN, AND NEVER DRIVEN (the 28 Oct shift, too_soon and
measure). Four of that evening's nine were Dropped by hand at or just past
the pickup and printed "reliable": 7.9 min and 0.3 GPS mi against a card of
40 min and 10.1 mi ($145/hr), 13.7 and 1.2 against 52 and 12.1 (Drop 18 s
after the GPS saw the car leave the restaurant), 3.6 and 0.8 against 19 and
3.7 (the chooser, before the pickup: the customer was still the planner's
next stop ten minutes later), 5.1 and 1.1 against 24 and 3.5 (Drop in the
middle of a 12.8 min stop, ten seconds before an add-on from the same store
was taken) — and the GPS log has the car drive
on afterwards, each time, about as far as the card said. A median "actual
$/hr" of $70 was the result. No other order was put down within TOGETHER_S
of any of them, so the rule above did not see them. Two more tests, each
enough alone:
  - put down by a press (Drop or chooser) in under TOO_SOON of the card's
    minutes, with no other order put down with it: the press was not the
    door. (The four: 0.20, 0.26, 0.19, 0.21 of their cards.)
  - by ANY end, the GPS miles under SHORT_MILES of the card's miles, where
    the log covers the whole of Took to end (no gap, and a fix within GAP_S
    of both): the car did not drive the order. (The four: 0.03, 0.10, 0.22,
    0.30.) A gap is bridged in a straight line, the least the car drove, so
    miles under the line across a gap prove nothing and are not read.
Neither is read for an add-on: its card's minutes and miles are what it
added, not a trip (above). Each row says which test and the figures. Over
the other orders of the 19, 22, 26 and 28 Oct shifts with a delivery end and
a GPS track (19 of them, add-ons aside), the lowest were 0.53 of the card's
minutes and 0.64 of its miles (both the 26 Oct shift's #3), measured with
this file; the early presses of those shifts ran 0.09-0.26 and 0.00-0.30.

A DROP THE GPS FINISHED ends where the GPS says. Since 29 Oct 2026 (the
owner: "let me drop it so the computing is treated normally but track the GPS
points") a press of Drop or of the chooser lets the order go for everything
that computes, and server.js goes on watching the GPS for its end
(finishWatch); when the car gets there it writes `{kind: 'finished', id,
holdId, at, how, dropAt}`, ids and times only, `dropAt` the drop row's own
`at`. Such an order ends at the finished row's `at` (the start of the stop),
printed "Drop -> GPS 'door'" ('area', 'stop'), its minutes measured to it,
and RELIABLE: its end is a stop the GPS saw, not the press. 'door' is the GPS
drop's own arrival rule at the pinned door; 'area' the first stop near its
approximate end; 'stop' the first stop anywhere once the car had moved 0.2 mi
from the press, the weakest of the three, and its row says so. A press with
no finished row is read as it always was (_finished), and the two tests
just above are what catch it.

A DROP TAKEN BACK did not happen. Since 22 Oct 2026 the panel's Drop (and
the offers page's In car Drop) reads "↶ Undo" for ten seconds, and a press
puts the order back exactly as it was; server.js writes `{kind: 'undo', id,
dropAt, holdId}` (ids only), and the drop row with that id and `at` is read
here as if it had never been written (_undone). The order's end is then its
next drop row, as though Drop had not been pressed.

HOW ITS END WAS PINNED, the "Pinning" section, off the same drop row: since
21 Oct 2026 server.js writes on every drop row, in words, how the order's end
was pinned for the GPS drop or why not (`end: {by, why, asked}`) and how many
of its pickups the restaurant guard held (`pickups: {pinned, why}`; server.js
pinOutcome). Per order that is printed as it stands, and the shift's pinned
rate is the orders whose end was pinned at all — at the door, by its place or
by its short street, whoever pinned it — over the orders whose row says
either way. A row from before the field, or no row, says nothing and is
counted apart. Words only, as the row has them: the row carries no address
and no coordinate for this, and the report prints none.

THE GPS LOG is `gpspipe -w -uu` output in one directory, `.jsonl` or the
`.jsonl.gz` tools/gpslog_tidy.py leaves (a `.jsonl` beside its own `.gz` is
read once, as the `.gz`); of those, the logs whose names say
they can hold the day's fixes (_logs_for), and the header says how many others
it left unread. `-uu` stamps every line with the
Pi's clock, the same clock the server stamps the journal with, which is what
lets a fix be put beside a Took. Every TPV goes through gps.parse_line and
gps.Phone.take, the path the live rig uses, with a clock reading the line's own
stamp, and only fixes gps.usable() passes are used. A line stamped before the
Pi's clock was set (sync.CLOCK_BELIEVABLE_AFTER) cannot be placed beside
anything and is counted, not used.
"""

import argparse
import bisect
import calendar
import collections
import csv
import functools
import gzip
import io
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'rpi'))
import gps as G                                               # noqa: E402
import offer_parser as OP                                     # noqa: E402
import sync                                                   # noqa: E402

# Below this a -uu stamp is a Pi that had not heard from NTP yet, in seconds.
CLOCK_FLOOR = sync.CLOCK_BELIEVABLE_AFTER / 1000.0

# A silence between two usable fixes longer than this is a GAP: the miles
# across it are a straight line from the fix before to the fix after, which is
# the shortest the car can have driven, and the row says how many gaps and how
# long. 60 s, as asked by the owner. The receiver sends about once a second.
GAP_S = 60.0

# How far a fix must be from the last one counted before the step between them
# is added to the miles. A parked receiver wanders inside its own error, and
# summing that wander a second at a time is miles the car never drove.
# Measured on the 12 Oct shift's 14 logs (30,304 fixes the gate passed):
# counted every step, the whole log reads 250.1 mi, and 5.65 mi of that is
# inside the 58 stops stops() finds in it (4.67 hours parked). Those stops
# still gather 2.96 mi at 10 m, 2.26 at 20 m, 1.57 at 30 m, and none at 50 m,
# since a stop is a run inside STOP_M. The whole log reads 244.1 mi at 50 m:
# 6.0 mi fewer than every step, against 5.65 mi of stop wander, so this costs
# the real driving about 0.35 mi in 244 (corners cut between fixes, and wander
# at a light too short to be a stop; the two cannot be told apart here). And
# it is the gate's own figure: a move no larger than an error the gate passes
# is not a move it can vouch for.
JITTER_M = G.FIX_ERR_MAX

# A STOP is a run of usable fixes all within STOP_M of the run's first, lasting
# at least STOP_MIN_S. STOP_M is gps.FIX_ERR_MAX: a parked receiver is allowed
# to wander as far as an error the gate already passes. STOP_MIN_S is the
# server's own dwell before it calls a car arrived at a door (DWELL_MS, 60 s);
# the value is the same, the rule is this file's.
STOP_M = G.FIX_ERR_MAX
STOP_MIN_S = 60.0

# How long before the visit row, or the end, a stop may have ended and still
# be the stop at that place. A GPS drop and a GPS visit are written on LEAVING
# (300 m on two fixes, server.js's LEAVE_M), and a press of Drop can come as
# the car pulls away. Chosen, not measured.
NEAR_S = 120.0

# The bands the summary groups card minutes into. Chosen, not fitted to
# anything: the point is to see whether the long cards and the short ones
# keep their word differently, not where a line falls.
BANDS = ((0, 20), (20, 30), (30, 45), (45, None))

# The ends that are a delivery, and the word each is printed as.
HOW = {None: 'Drop', 'gps': 'GPS drop', 'chooser': 'chooser'}

# An order put down by a press within TOGETHER_S of another order's end, in
# less than TOO_SOON of its card's minutes, was put down with it and not
# delivered (too_soon). Both CHOSEN, NOT MEASURED. 60 s: one press
# of the chooser writes both rows at the same `at` (26 Oct: 0 ms apart, twice),
# and a minute is room for two presses of Drop one after the other. 0.3: the
# 26 Oct order it is for was 1.9 min against 20 (0.095); the fastest reliable
# order of that shift was 15.4 against 29 (0.53). Since the 28 Oct shift the
# same 0.3 holds a press with no other order beside it too (too_soon): its
# four early presses were 0.19-0.26.
TOGETHER_S = 60.0
TOO_SOON = 0.3

# GPS miles under this share of the card's miles, over a log that covers the
# whole of Took to end, and the order was not driven (measure; the module
# docstring's ...AND NEVER DRIVEN). CHOSEN, NOT MEASURED: between the 28 Oct
# shift's early presses (0.03-0.30) and the lowest of the 19 other orders
# with a delivery end on four shifts (0.64), nearer the presses, since a
# card's miles can run long and an order driven half its card is still a
# delivery.
SHORT_MILES = 0.35

_STAMP = re.compile(r'^(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )?(\d+(?:\.\d+)?): (\{.*)$')


@functools.lru_cache(maxsize=None)
def day_starts_at():
    """The driver's day boundary, read out of advice.js where it is written.

    Read, not copied: rpi/test_lint.py exists to stop a second copy of this
    number drifting from the first, and a Python one would be a third."""
    with open(os.path.join(ROOT, 'advice.js'), encoding='utf-8') as fh:
        m = re.search(r'\bvar\s+DAY_STARTS_AT\s*=\s*([0-9]+)\s*;', fh.read())
    if not m:
        raise SystemExit('shift_report: advice.js no longer says DAY_STARTS_AT')
    return int(m.group(1))


def day_window(day):
    """[start, end) of the driver's day `day` ('YYYY-MM-DD'), in ms, local."""
    y, mo, d = (int(x) for x in day.split('-'))
    h = day_starts_at()
    start = time.mktime((y, mo, d, h, 0, 0, 0, 0, -1))
    end = time.mktime((y, mo, d + 1, h, 0, 0, 0, 0, -1))
    return start * 1000.0, end * 1000.0


def driver_day(ms):
    """The driver's day of a moment, 'YYYY-MM-DD': the local date, the day
    before when the local hour is before DAY_STARTS_AT. advice.js dayKeyOf's
    rule, 4 hours off the CLOCK. This file took 4 hours of REAL time off
    (localtime(t - 4h)), which is the same except across a clock change:
    03:30 EST on 1 Nov 2026, an hour after the fall back, was 00:30 EDT four
    real hours earlier and came out 1 Nov, where the offers page and the
    report say 31 Oct; 04:30 EDT on 8 Mar 2026 came out 7 Mar."""
    lt = time.localtime(ms / 1000.0)
    if lt.tm_hour >= day_starts_at():
        return time.strftime('%Y-%m-%d', lt)
    return time.strftime('%Y-%m-%d', time.localtime(
        time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday - 1, 12, 0, 0, 0, 0, -1))))


# --- the journal ----------------------------------------------------------

def read_journal(path):
    """(rows, unreadable): every line that is a JSON object, and a count of
    those that are not, which the report prints."""
    rows, bad = [], 0
    with open(path, 'rb') as fh:
        for raw in fh:
            if not raw.strip():
                continue
            try:
                row = json.loads(raw)
            except ValueError:
                bad += 1
                continue
            if isinstance(row, dict):
                rows.append(row)
            else:
                bad += 1
    return rows, bad


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _undone(rows):
    """The drops taken back by ↶ Undo, as a set of (id, at): each `undo` row
    names its drop by the offer's id and the drop row's own `at` (dropAt)."""
    return set((r['id'], r['dropAt']) for r in rows
               if r.get('kind') == 'undo' and r.get('undoes') == 'drop' and r.get('id')
               and _num(r.get('dropAt')) is not None)


def _finished(rows):
    """The presses the GPS went on to finish, {(id, dropAt): row}: each
    `finished` row names its press by the offer's id and the drop row's own
    `at` (dropAt), as an undo row does."""
    return dict(((r['id'], r['dropAt']), r) for r in rows
                if r.get('kind') == 'finished' and r.get('id')
                and _num(r.get('dropAt')) is not None and _num(r.get('at')) is not None
                and r['at'] >= r['dropAt'] and r.get('how') in ('door', 'area', 'stop'))


# How far an order record's Took (server.js orderRow, `times.took`: the
# moment the server put the order in the car) may be from the mark's press and
# still be that order's. The two are stamped by the same handler a few
# milliseconds apart; a minute is room for a slow disk and no room for a
# second Took of the same card, which is a new press and a new mark.
RECORD_MATCH_S = 60.0


def records(rows, undone=None):
    """The order records (server.js orderRow, `kind: 'order'`), newest per
    order by `at`, less any whose press an undo row names, as
    {offer id: [record, ...]}. The server writes a second row for an order
    taken back by Undo and ended again, and the newer is its end."""
    undone = _undone(rows) if undone is None else undone
    newest = {}
    for r in rows:
        if r.get('kind') != 'order' or not isinstance(r.get('id'), str) \
                or not isinstance(r.get('offer'), str) or _num(r.get('at')) is None:
            continue
        t = r.get('times') if isinstance(r.get('times'), dict) else {}
        if _num(t.get('pressed')) is not None and (r['offer'], t['pressed']) in undone:
            continue
        if r['id'] not in newest or r['at'] >= newest[r['id']]['at']:
            newest[r['id']] = r
    out = collections.defaultdict(list)
    for r in newest.values():
        out[r['offer']].append(r)
    return out


def _record_for(recs, took):
    """The record among `recs` whose Took is nearest `took`, within
    RECORD_MATCH_S, or None."""
    best = None
    for r in recs or []:
        t = _num(r['times'].get('took')) if isinstance(r.get('times'), dict) else None
        if t is None or took is None or abs(t - took) > RECORD_MATCH_S * 1000.0:
            continue
        if best is None or abs(t - took) < abs(best[0] - took):
            best = (t, r)
    return best[1] if best else None


# --- what the app paid (8 Nov 2026) --------------------------------------------
#
# The owner, 7 Nov: "compare what uber actually paid compared to the expected
# pay of the order". The offers page uploads screenshots of the app's own
# earnings screen; server.js reads each, matches its trips to orders
# (earnings.js) and writes one `kind: 'earning'` row per trip, again whenever
# a trip changes (a tip settling, the driver's pick). The newest row of a key
# is the trip, as earnings.js's fold has it; its `match` names the order by
# its offer id and its Took. Read here only for the records CSV's four paid
# columns: the text and --json name no figure of it, as they name no place.

def earnings(rows):
    """The newest earning row of each trip (by `key`, the latest `at`, then
    `seq`): earnings.js's fold, the same rule."""
    by = {}
    for r in rows:
        if r.get('kind') != 'earning' or not isinstance(r.get('key'), str) \
                or _num(r.get('at')) is None:
            continue
        was = by.get(r['key'])
        if was is None or r['at'] > was['at'] or (
                r['at'] == was['at'] and (_num(r.get('seq')) or 0) >= (_num(was.get('seq')) or 0)):
            by[r['key']] = r
    return list(by.values())


def paid_for(earned, oid, took):
    """The trip matched to the order `oid` taken at `took` (ms): a match by
    the matcher or the driver's pick, its Took within RECORD_MATCH_S of the
    order's (the server stamps both off one row). None where no screenshot
    was matched to it. An order the rig never Took'd is matched to a trip
    whose match has no Took either."""
    for e in earned:
        m = e.get('match') if isinstance(e.get('match'), dict) else {}
        if m.get('status') not in ('matched', 'picked') or m.get('offer') != oid:
            continue
        mt = _num(m.get('tookAt'))
        if (mt is None and took is None) or (
                mt is not None and took is not None and abs(mt - took) <= RECORD_MATCH_S * 1000.0):
            return e
    return None


def uber_timing(o):
    """An order this report does not time — no delivery's end it can read
    (expired, replaced, no end), no Took, marked on the offers page — timed
    by Uber's own minutes and miles off its matched earnings trip, in place:
    `actualMinutes`, `gpsMiles` (`milesFrom` 'uber'), `timedBy` 'uber', and
    `reliable`, with a note saying whose figures they are. A rig-measured
    timing (a reliable order with its own minutes) is never touched, nor a
    trip canceled on the phone. earnings.js uberTimingFor and the offers
    page's uberTiming, the same rule.

    Uber's minutes are not the rig's: on the 12 Nov evening they ended each
    trip 9 to 13 minutes before the rig's end, so such an order reads a
    little faster, and its $/hr a little higher, than the rig would have
    timed it. The text says how many it counted so."""
    if o.get('reliable') and o.get('actualMinutes'):
        o['timedBy'] = 'rig'
        return
    e = o.get('paid')
    if not e or e.get('status') == 'canceled' or _num(e.get('minutes')) is None:
        return
    o['actualMinutes'] = round(e['minutes'] + (_num(e.get('seconds')) or 0) / 60.0, 2)
    o['gpsMiles'] = _num(e.get('miles'))
    o['milesFrom'] = 'uber' if o['gpsMiles'] is not None else None
    o['timedBy'] = 'uber'
    o['reliable'] = True
    o['notes'].append("timed by Uber's earnings screen (%.1f min%s): the rig did not time it, and "
                      "Uber's minutes run a little shorter than the rig's"
                      % (o['actualMinutes'], '' if o['gpsMiles'] is None else ', %.1f mi' % o['gpsMiles']))


def _cents(v):
    """Rounded to the cent half up, as the offers page's Math.round does, so
    the two CSVs print one figure."""
    return math.floor(v * 100 + 0.5) / 100.0


def paid_cells(o):
    """The records CSV's paid columns for one order: the total the app paid,
    the tip where it has settled, the tip's status ('settled', 'pending' or
    'none'), and the total less the card's pay. Blank where no screenshot was
    matched. The offers page's paidCells, word for word, but for the two
    blanks below.

    An amount read without its decimal point (earnings.js `amountGuessed`:
    "S2210" taken for $22.10) is printed and NOT set against the card: the
    real line may have been $2.10 behind a stray glyph, and paid-less-card
    would then say the trip paid $12 more than carded. earnings.js keeps such
    an amount "shown, never compared" (compareOf, rangeSummary), and the row's
    notes say why the column is blank (GUESSED_NOTE).

    A card the reader did not trust at the Took (untrusted_why) leaves the
    column blank too: the invented $136 suspect reading against an app's
    $13.60 printed -122.40, the very gap card_vs_actual refuses (review, Dec
    2026). Here only: journal.html's paidCells sets rec.card.pay against the
    app and has no trust field to ask; the row's notes say the card was not
    trusted, so nothing reads the column as a gap."""
    e = o.get('paid')
    if not e or _num(e.get('amount')) is None:
        return ('', '', '', '')
    status = e.get('tipStatus') if isinstance(e.get('tipStatus'), str) else ''
    tip = _num(e.get('tip')) if status == 'settled' else None
    pay = o.get('pay')
    return ('%.2f' % e['amount'], '' if tip is None else '%.2f' % tip, status,
            '' if _num(pay) is None or e.get('amountGuessed') or o.get('untrusted')
            else '%.2f' % _cents(e['amount'] - pay))


# The records CSV's note on a paid total that is a guess (paid_cells).
GUESSED_NOTE = 'the paid total was read without its decimal point: a guess, so paid less card is blank'


def orders(rows):
    """Every order taken in the journal, as dicts, ordered by Took (an order
    with no Took last). See the module docstring for the rules."""
    marks = collections.defaultdict(list)
    drops = collections.defaultdict(list)
    visits = collections.defaultdict(list)
    readings = collections.defaultdict(list)
    ends = collections.defaultdict(list)
    undone = _undone(rows)
    finished = _finished(rows)
    recs = records(rows, undone)
    for r in rows:
        kind = r.get('kind')
        # The end a mark filed (a press, a label, the chooser): where the
        # records CSV finds the dropoff on a day before the order record.
        if kind == 'mark' and r.get('id') and isinstance(r.get('dropoff'), str) and r['dropoff']:
            ends[r['id']].append(r)
        if kind == 'mark' and r.get('id') and 'accepted' in r:
            marks[r['id']].append(r)
        elif kind == 'drop' and r.get('id') and _num(r.get('at')) is not None \
                and (r['id'], r['at']) not in undone:
            drops[r['id']].append(r)
        elif kind == 'visit' and isinstance(r.get('holdId'), str) \
                and _num(r.get('at')) is not None:
            visits[r['holdId'].split('@')[0]].append(r)
        elif kind is None and r.get('id'):
            readings[r['id']].append(r)
    out = []
    for oid, ms in marks.items():
        ms = sorted(ms, key=lambda m: _num(m.get('at')) or 0)
        final, took = None, None
        for m in ms:
            final = m['accepted']
            # Whether a `false` is a pass or a take-back (server.js tells them
            # apart by `via`) does not matter here: either way the order is
            # out of the car, and either way it was not taken.
            if final is True:
                if took is None and (m.get('via') in (None, 'panel')
                                     or (m.get('via') == 'offers' and m.get('inCar') is True)):
                    took = _num(m.get('at'))
            else:
                took = None
        if final is not True:
            continue
        out.append(_order(oid, took, readings.get(oid, []),
                          drops.get(oid, []), visits.get(oid, []),
                          addon=any(m.get('addon') is True for m in ms),
                          finished=finished, record=_record_for(recs.get(oid), took),
                          ends=ends.get(oid, [])))
    out.sort(key=lambda o: (o['took'] is None, o['took'] or 0))
    _alongside(out)
    return out


def untrusted_why(card, rc, record):
    """Why the pay read at the Took is not to be trusted, as a short phrase,
    or None. The reading's own words, as the rig wrote them: `suspect` (the
    reader's own refusal of the row) or `doubt` (offer_parser.doubt: a pay,
    time or rate that cannot be true). For an order whose offer rows are gone
    the order record's card says it, or its `doubt:` flag (server.js
    orderRow).

    NOT server.js withPay, the Boost+ re-read: that is a rule that decides
    what an offer paid, and CLAUDE.md forbids a second copy of one, so this
    file reads only what the row already says about itself. It is the
    check every other $/hr in the project makes first (advice.js
    trustworthy), which this file never made (review, Dec 2026): a Took
    pressed on a doubted reading — $136 over a 10 min card, the lost decimal
    offer_parser.doubt exists for — went into rates(), the summary's medians
    and card against actual as if it were the card."""
    src = card if card else rc
    if src.get('suspect') is True:
        return 'the reading was marked suspect'
    if src.get('doubt'):
        return 'the reading was doubted: %s' % (_word(str(src['doubt'])) or '?')
    if not card and record:
        for f in record.get('flags') if isinstance(record.get('flags'), list) else []:
            if isinstance(f, str) and f.startswith('doubt:'):
                return "the order record says %s" % _word(f)
    return None


def _order(oid, took, readings, drops, visits, addon=False, finished=None, record=None,
           ends=()):
    o = {'id': oid, 'took': took, 'end': None, 'how': None, 'reliable': False,
         'finished': None, 'record': record, 'source': 'record' if record else 'rebuilt',
         'carried': None, 'visits': [], 'visitsBy': [], 'notes': [], 'pin': None}
    # The card as it stood when Took was pressed: the last reading of it
    # written at or before the press. Not the server's vote over every reading
    # (bestReading), which may have been made after the press and is a
    # different question.
    readings = sorted(readings, key=lambda r: _num(r.get('at')) or 0)
    card = None
    for r in readings:
        if took is None or (_num(r.get('at')) or 0) <= took:
            card = r
    card = card or (readings[0] if readings else {})
    # ...and the card as the order record kept it, for an order whose offer
    # rows this file does not hold (a journal that rolled between the offer
    # and the end: rpi/journal.py's MAX_BYTES) — the reading wins where
    # there is one, as it always has.
    rc = record.get('card') if record and isinstance(record.get('card'), dict) else {}
    o['app'] = OP.screen_type(card.get('text') or '')['app'] if card.get('text') \
        else (_word(record.get('app')) if record else None)
    pickup = unglued(card.get('pickup'), [card.get('text')] + list(card.get('scans') or []))
    o['store'] = store_name(pickup) or (store_name(rc.get('pickup')) if not card else None)
    o['pay'] = _num(card.get('pay')) if card else _num(rc.get('pay'))
    o['cardMinutes'] = _num(card.get('minutes')) if card else _num(rc.get('minutes'))
    o['cardMiles'] = _num(card.get('miles')) if card else _num(rc.get('miles'))
    # ...and the card's shape, for trip_kind: two legs and no shop chip is a
    # ride card (the offers page's Rides and shop orders split).
    o['cardLegs'] = _num(card.get('legs')) if card else _num(rc.get('legs'))
    o['cardShop'] = (card.get('shop') if card else rc.get('shop')) is True
    o['billedMinutes'] = _num(card.get('billedMinutes')) if card \
        else _num(rc.get('billedMinutes'))
    # ...and whether that reading's pay can be trusted (untrusted_why): one
    # the reader marked suspect or doubted is in no $/hr (rates()), no
    # actual/card ratio and no card against actual, and is counted.
    o['untrusted'] = untrusted_why(card, rc, record)
    if o['untrusted']:
        o['notes'].append('the card as read at the Took is not trusted (%s): its pay is in no '
                          '$/hr, no actual/card minutes ratio and no card vs actual'
                          % o['untrusted'])
    o['places'] = order_places(pickup, card, record, ends)
    # When the card first came up: the record's (the slot's arrival, which
    # is what the server dates the order from), else the reading's own.
    rt = record.get('times') if record and isinstance(record.get('times'), dict) else {}
    o['offered'] = _num(rt.get('offered')) or _num(card.get('firstAt')) or _num(card.get('at'))
    # AN UBER ADD-ON'S CARD PRINTS WHAT IT ADDS ("+10 min", "+0.4 mi") to the
    # trip in progress, not a trip: the owner's 26 Oct shift, order #5, "+10
    # min" onto #4 and delivered with it 27 minutes after its Took, read as
    # 2.7 x its card. Said by the Took's mark (server.js asAddOnRow), the drop
    # row, or the card's own `addon`. Its minutes are printed as the increment
    # ("+10"), and summary() leaves it out of the actual/card ratios and the
    # card-minutes bands, saying how many.
    o['addon'] = bool(addon or card.get('addon') is True
                      or any(d.get('addon') is True for d in drops)
                      or (record and isinstance(record.get('links'), dict)
                          and record['links'].get('addon') is True))
    if o['addon']:
        o['notes'].append('an add-on: its card minutes and miles are what it added to the '
                          'trip in progress, not a trip, so actual over card minutes is not '
                          'read for it')
    if took is None:
        o['how'] = 'no Took'
        o['notes'].append('marked taken on the offers page; never pressed in the car, so not timed')
        return o
    after = sorted((d for d in drops if d['at'] >= took), key=lambda d: d['at'])
    if record is not None:
        # The order's own record says how it ended, in the server's words at
        # the moment it went (ended_by_record); the drop rows beside it say
        # the same thing with less, and are the fallback for a day before it.
        ended_by_record(o, record)
    elif after:
        d = after[0]
        o['pin'] = pin_of(d)
        o['end'] = d['at']
        o['carried'] = _num(d.get('carried'))
        f = (finished or {}).get((d['id'], d['at'])) if d.get('by') in (None, 'chooser') else None
        if f is not None:
            # A press the GPS went on to finish: its end is the stop, and
            # `finished` says how, for any rule that reads presses.
            o['end'] = f['at']
            o['finished'] = f['how']
            o['pressedAt'] = d['at']
            o['how'] = "%s -> GPS '%s'" % (HOW[d.get('by')], f['how'])
            o['reliable'] = True
            if f['how'] == 'stop':
                o['notes'].append("finished by the GPS at the first stop after the car moved "
                                  "0.2 mi from the press: no end was pinned, so the weakest end")
        elif d.get('by') in HOW:
            o['how'] = HOW[d.get('by')]
            o['reliable'] = True
        elif d.get('by') == 'replaced':
            o['how'] = 'replaced'
            o['notes'].append('unreliable: put down by the next Took, so its end is that Took, not a delivery')
        elif d.get('by') == 'expiry':
            # An end, but not a delivery: no `end`, so nothing is timed off it
            # (actual minutes, GPS miles, door time). `expiredAt` is the bound
            # _alongside uses in place of its own reckoning of holdEnds.
            o['end'] = None
            o['expiredAt'] = d['at']
            o['how'] = 'expired'
            o['notes'].append('unreliable: expired on its own clock at %s; the card\'s minutes '
                              'x 1.5 + 10, not a measurement, so not timed' % _clock(d['at']))
        else:
            # A newer build's word, printed short: it is a server field, never
            # a place, and no row can make this line run on.
            o['how'] = 'drop by %s' % str(d.get('by'))[:16]
            o['notes'].append('unreliable: a drop row this report does not know')
    else:
        o['how'] = 'no end'
        o['notes'].append('unreliable: no drop row; the server lost the hold, or it expired '
                          'before the server wrote expiry rows')
    kept = sorted((v for v in visits
                   if v['at'] >= took and (o['end'] is None or v['at'] <= o['end'])),
                  key=lambda v: v['at'])
    o['visits'] = [v['at'] for v in kept]
    o['visitsBy'] = [v.get('by') for v in kept]
    # ...and which of the order's pickups each visit row was for (server.js
    # markVisited writes the index as `pickup`): the store waits put a GPS
    # visit's minutes to the pickup it measured (stop_waits), not to the first.
    o['visitsPickup'] = [int(v['pickup']) if _num(v.get('pickup')) is not None else None
                         for v in kept]
    o['actualMinutes'] = (o['end'] - took) / 60000.0 if o['end'] is not None else None
    return o


# The record's word for each end that is a delivery, as the drop row's `by`
# says it: a press of Drop, the GPS at its door, the chooser. Every other end
# is read as the drop row's would be.
RECORD_HOW = {'drop': None, 'gps': 'gps', 'chooser': 'chooser'}


def ended_by_record(o, r):
    """How the order ended, off its record (server.js orderRow), in place:
    the same words, the same reliability and the same notes the drop rows
    would have given — a press the GPS went on to finish ended at the stop,
    a replaced order at the Took that replaced it, an expired one not timed —
    so a day with records and a day without read alike. `times.ended` is the
    end: the press, the GPS's stop, the expiry's moment."""
    t = r.get('times') if isinstance(r.get('times'), dict) else {}
    how, fin, ended = r.get('how'), r.get('finish'), _num(t.get('ended'))
    pinning = r.get('pinning') if isinstance(r.get('pinning'), dict) else {}
    o['pin'] = pin_of({'end': pinning.get('end') if isinstance(pinning.get('end'), dict) else {},
                       'pickups': pinning.get('pickups')}) if pinning else None
    o['carried'] = _num(r.get('carried'))
    if how in RECORD_HOW and ended is not None:
        by = RECORD_HOW[how]
        o['end'] = ended
        o['reliable'] = True
        if fin in ('door', 'area', 'stop') and by in (None, 'chooser'):
            o['finished'] = fin
            o['pressedAt'] = _num(t.get('pressed'))
            o['how'] = "%s -> GPS '%s'" % (HOW[by], fin)
            if fin == 'stop':
                o['notes'].append("finished by the GPS at the first stop after the car moved "
                                  "0.2 mi from the press: no end was pinned, so the weakest end")
        else:
            o['how'] = HOW[by]
    elif how == 'replaced':
        o['end'] = ended
        o['how'] = 'replaced'
        o['notes'].append('unreliable: put down by the next Took, so its end is that Took, '
                          'not a delivery')
    elif how == 'expiry':
        o['expiredAt'] = ended
        o['how'] = 'expired'
        o['notes'].append('unreliable: expired on its own clock at %s; the card\'s minutes '
                          'x 1.5 + 10, not a measurement, so not timed' % _clock(ended))
    else:
        # A completion screen, the offers page, a boot, or a newer build's
        # word: printed short, a server field and never a place.
        o['end'] = ended
        o['how'] = 'drop by %s' % str(how)[:16]
        o['notes'].append('unreliable: an end this report does not read as a delivery')
    d = r.get('drive') if isinstance(r.get('drive'), dict) else {}
    if d.get('from') == 'restart':
        o['notes'].append('the server restarted while it was carried; its odometer counts '
                          'from the restart')


# How long a place may print in the records CSV: a door, not a paragraph.
PLACE_MAX = 120


def _place(v):
    if not isinstance(v, str):
        return None
    t = re.sub(r'\s+', ' ', v).strip()
    return t[:PLACE_MAX] or None


def order_places(pickup, card, record, ends):
    """Where the order went, for the records CSV ONLY (to_records_csv):
    {'pickupName', 'pickup', 'dropoff', 'withheld'}. Off the order record
    where there is one — each pickup's store and door as the server had
    them, the end as filed — else off the card's pickup and the newest end a
    mark filed (a press before a sighting), else the card's own dropoff.
    The text, the --json and the stdout CSV never print these: the owner's
    own file is the one place they go (the module docstring)."""
    if record is not None:
        if record.get('places') is False:
            return {'pickupName': None, 'pickup': None, 'dropoff': None, 'withheld': True}
        picks = [p for p in (record.get('pickups') or []) if isinstance(p, dict)]
        rc = record.get('card') if isinstance(record.get('card'), dict) else {}
        names = [_place(p.get('name')) for p in picks if _place(p.get('name'))]
        doors = [_place(p.get('door')) for p in picks if _place(p.get('door'))]
        end = record.get('dropoff') if isinstance(record.get('dropoff'), dict) else {}
        return {'pickupName': ' + '.join(names) or store_name(rc.get('pickup')),
                'pickup': ' + '.join(doors) or _place(rc.get('pickup')),
                'dropoff': _place(end.get('text')) or _place(rc.get('dropoff')),
                'withheld': False}
    filed = sorted(ends or [], key=lambda m: (m.get('asked') is not False,
                                              _num(m.get('at')) or 0))
    return {'pickupName': store_name(pickup), 'pickup': _place(pickup),
            'dropoff': _place(filed[-1]['dropoff']) if filed else _place(card.get('dropoff')),
            'withheld': False}


# The fewest GPS miles a $/mi is worked out over (server.js's
# ORDER_PER_MILE_MIN is held to this by tools/test_shift_report.py): a pay over
# a few hundred feet of driving is a number, not a rate.
PER_MILE_MIN_MILES = 0.1


def rates(pay, minutes, miles):
    """(per hour, per mile) for one order: pay / (minutes / 60) and pay /
    miles, each None where its divisor is missing, zero or (miles) under
    PER_MILE_MIN_MILES. THE ONE FORMULA: report() puts these on a reliable
    order, server.js orderMoney writes the same two on the order record, and
    the suite holds the two to the same answer. Both are a RECORD of what an
    order paid against what it took; nothing on the rig reads either, and
    $/mi is never a rule (the module docstring's NO COST)."""
    if pay is None:
        return None, None
    per_hour = pay / (minutes / 60.0) if minutes else None
    per_mile = pay / miles if miles is not None and miles >= PER_MILE_MIN_MILES else None
    return per_hour, per_mile


def too_soon(orders_):
    """In place, over the day's orders as numbered (#1 first): each order put
    down by a press in under TOO_SOON of its card's minutes is made
    unreliable — its note naming the other order by number where one was put
    down within TOGETHER_S of it (the module docstring's PUT DOWN WITH
    ANOTHER, AND TOO SOON), else saying the press came too soon on its own
    (...AND TOO SOON ON ITS OWN), which an add-on is not held to."""
    for o in orders_:
        if not o['reliable'] or o['how'] not in (HOW[None], HOW['chooser']):
            continue
        card, actual = o['cardMinutes'], o.get('actualMinutes')
        if not card or actual is None or actual >= TOO_SOON * card:
            continue
        for n, p in enumerate(orders_, 1):
            if p is o or p['end'] is None or p['how'] not in HOW.values():
                continue
            if abs(p['end'] - o['end']) <= TOGETHER_S * 1000.0:
                o['reliable'] = False
                o['notes'].append(
                    'unreliable: put down with #%d within %d s of its Took; %.1f min against '
                    "the card's %g is that order's Drop, not this one's delivery"
                    % (n, round((o['end'] - o['took']) / 1000.0), actual, card))
                break
        else:
            if not o['addon']:
                o['reliable'] = False
                o['notes'].append(
                    'unreliable: put down by a press (%s) %.1f min after its Took, under %g of '
                    "the card's %g min; a press at the pickup or on the way, not a delivery"
                    % (o['how'], actual, TOO_SOON, card))


# How long a store's name may print: a name, not the rest of a card.
NAME_MAX = 40


# A card line's edge noise, as unglued compares lines: the icon marks before
# it (and a lowercase letter or two the reader made of an icon) and the marks
# after it.
_LINE_EDGE = re.compile(r'^[^A-Za-z0-9(]*(?:[A-Za-z]{1,2} (?=[A-Z]))?|[^A-Za-z0-9).]+$')


def unglued(pickup, texts):
    """`pickup` with the destination line it was run into taken off, else as
    it came. THE FAULT (the owner's 29 Oct shift, "Restaurant waits"): the
    parser returned a pickup as "<Store> <n> <Street> Pkwy W, <Town>" — the
    card's store line and the whole line under it, the trip's address, joined
    with a space — and the store was printed and grouped by that. Undone only
    where a card text shows it: a line of the text is the pickup's start, and
    the next line, an address's (two words or more before a comma), is all
    the rest of the pickup or begins it. Never for a pickup with a bracket in it (Uber's
    "(street)", which store_name takes off itself) or a first line that ends
    in one — "Rd)" is no store — or that starts with a digit or has a comma
    (an address, not a store line)."""
    if not isinstance(pickup, str) or '(' in pickup or ')' in pickup:
        return pickup
    for t in texts:
        if not isinstance(t, str):
            continue
        lines = [_LINE_EDGE.sub('', ln.strip()) for ln in t.split('\n')]
        for a, b in zip(lines, lines[1:]):
            # ...and the line under it an address's: a comma after two words
            # or more ("Center, College Vale" is a name wrapped, not a street).
            if not a or not b or ',' in a or ',' not in b or a[:1].isdigit() \
                    or len(b.split(',')[0].split()) < 2:
                continue
            rest = pickup[len(a) + 1:]
            if pickup.startswith(a + ' ') and rest and b.startswith(rest[:len(b)]) \
                    and re.search(r'[A-Za-z]{2}', a):
                return a
    return pickup


# A name whose part before the comma ENDS on a street's type, a quadrant
# after it allowed ("Jamboreeton Blvd, Faketown", "Wren Hollow Cir NW"): a
# street, not a store. offer_parser's STREET_SUFFIX, the USPS list the
# readers already draw a street's end by, and the list assemble.js keeps the
# same copy of for server.js (storeNameSaid asks Assemble.STREET_SUFFIX; the
# suite holds the two equal). A word before the type is required, so a store
# called "Loop" alone keeps its name.
_STREET_HEAD = re.compile(r'\S\s+(?:%s)\.?(?:\s+(?:nw|ne|sw|se|n|s|e|w))?$' % OP.STREET_SUFFIX,
                          re.IGNORECASE)


def store_name(t):
    """The store a card's pickup names, or None. Uber's bracketed street
    off its end (assemble.js storeOf), the Trip Planner's icon letters off its
    front (map-view.js plannerName), and no name at all for a door, a corner
    or a street — a leading house number, an '&' anywhere, a part before the
    comma that ends on a street's type — which would be an address:
    server.js storeNameSaid's rule, so the two say the same stores.

    THE FAULT (the tools review, Nov 2026): the corner test was ' & ', which
    DoorDash's "Wren Hollow Cir NW &, Faketown" (the corner cut at its comma)
    slipped past, and an UberX ride's pickup, the rider's street ("Jamboreeton
    Blvd, Faketown"), passed whole: Restaurant waits printed both as stores.
    THE COST: a store named for its street ("Market Square, Faketown", "Noodle
    Way") and one with an '&' anywhere in its name ("Ash&Oak Grill"; one with
    ' & ' was refused before) get no name, and their waits go uncounted. A
    wait unnamed is a line missing; a rider's street printed as a restaurant
    is a line that is wrong. "Gateway Center, Faketown" keeps its name: Center
    is not on this list (assemble.js doorOf's longer one has it, and would
    cost every "... Center" store its name)."""
    if not isinstance(t, str):
        return None
    s = re.sub(r'\s*\([^()]*\)?\s*$', '', re.sub(r'\s+', ' ', t).strip()).strip()
    m = re.match(r'^[a-z]{1,2} (?=[A-Z])', s)
    if m:
        s = s[m.end():]
    if not re.sub(r'[^a-z0-9]', '', s.lower()) or re.match(r'^\d', s) or '&' in s \
            or _STREET_HEAD.search(s.split(',')[0].strip()):
        return None
    return s[:NAME_MAX]


def store_key(name):
    """One store however its name was spelt: assemble.js storeKey's key."""
    return re.sub(r'[^a-z0-9]', '', re.split(r' [\u2013\u2014-] ', name)[0].lower())


def waits(orders_):
    """{'stores': [{store, n, visits, stopWaits, median, worst}] by name,
    'uncounted': n}: each store's measured waits over the orders given
    (module docstring, RESTAURANT WAITS, and stop_waits). `visits` are the
    waits measured at a GPS visit of a pinned pickup, `stopWaits` those
    found from the stop pattern, `n` both, and the median and the worst are
    over both: a stop the GPS log saw is a measurement whichever found it.
    One stop two orders shared (two orders from one store, picked up
    together) is one wait, as server.js files two stores at one stop as one.
    `uncounted` is the waits that could not be put to one store.

    An order without `pickupWaits` (one built by hand, or a report from
    before stop_waits) is read as this function always read it: its
    restaurant minutes at one GPS visit, to its card's store."""
    groups = collections.OrderedDict()
    uncounted = 0
    seen = set()
    for o in orders_:
        got = o.get('pickupWaits')
        if got is None:
            if o.get('restaurantMinutes') is None:
                continue
            if o.get('visitsBy') != ['gps'] or not o.get('store'):
                uncounted += 1
                continue
            got = [{'store': o['store'], 'minutes': o['restaurantMinutes'], 'from': 'visit',
                    'at': None}]
        for w in got:
            if w.get('minutes') is None:
                continue
            if not w.get('store'):
                uncounted += 1
                continue
            key = store_key(w['store'])
            if w.get('at') is not None:
                if (key, w['at']) in seen:
                    continue
                seen.add((key, w['at']))
            g = groups.setdefault(key, {'store': w['store'], 'minutes': [], 'visits': 0,
                                        'stopWaits': 0})
            g['minutes'].append(w['minutes'])
            g['visits' if w.get('from') == 'visit' else 'stopWaits'] += 1
    stores = [{'store': g['store'], 'n': len(g['minutes']), 'visits': g['visits'],
               'stopWaits': g['stopWaits'], 'median': statistics.median(g['minutes']),
               'worst': max(g['minutes'])} for g in groups.values()]
    stores.sort(key=lambda g: g['store'].lower())
    return {'stores': stores, 'uncounted': uncounted}


# --- store waits from the stop pattern (the owner, 7 Nov 2026) ---------------
#
# "tonight seemed worse than usual with long wait times for many restaurants
# ... I seemed to spend too long waiting for orders that reduced how much I
# could make substantially". That night's report: 7 reliable orders, a median
# actual/card of 1.32 against a usual 1.13, a 14-minute card that took 31.6
# ($34.89/hr on the card, $17.45/hr as driven) \u2014 and "Restaurant waits"
# measured ONE store, with "1 order waited with no one store to put it to".
# The wait was measured only at a pickup's GPS VISIT, which needs the pickup
# pinned, and 6 of the 9 pickups were not ("not inside the card's reach",
# "no door, place not found", "no house number"). The car stood at those
# stores all the same, and the GPS log saw it stand.
#
# So a pickup with no GPS visit is timed off the stop pattern: the first stop
# of STOP_WAIT_MIN_S or more after the Took (stops(), the rule the rest of
# this file finds stops by: every fix within STOP_M of the first), that is
#   - not the order's own end: a stop ending within NEAR_S of the end, or
#     after it, is the door (dwell's own rule for the door's minutes);
#   - not another order's: a stop at which another order of the day had a
#     GPS visit (its pickup pinned there) or its end (the door of an order
#     carried alongside), by the same dwell rule, is that order's stop;
#   - not one of this order's own GPS visits (that pickup is timed there).
# On a batch (the record's card names two stores or more) the stops are put
# to the pickups not visited by the GPS in the order the record lists them \u2014
# the card's, which is the order the app sends the car in \u2014 one stop each.
# Each wait is said "from the stop pattern" and counted apart from the
# visits. It is a MEASUREMENT: a clock reading at the stop's last fix less
# one at its first, off fixes the gate passed. No approximate point \u2014 no
# pin, no area, no planner guess \u2014 is read to make it: the store's name is
# the card's, and the stop is the car's.
#
# What it can get wrong, said so it is not taken for more: a stop of two
# minutes or more on the way to the store (a long light, a queue at a
# drive-through, fuel) is taken for the store; a store waited at under two
# minutes leaves the pickup unmeasured, never a later stop put to it \u2014 the
# first qualifying stop is the store's or nothing's, and a stop past the
# door was cut away above. CHOSEN, NOT MEASURED: 120 s, the owner's "2 min",
# twice the dwell the server arrives on (STOP_MIN_S), so a red light of a
# minute or so is not a store.
STOP_WAIT_MIN_S = 120.0


def _at_stop(span, t):
    """Whether the event at `t` seconds (a visit row, an end: both written as
    the car leaves) belongs to the stop `span`, by dwell_span's rule."""
    return span[0] <= t and span[1] >= t - NEAR_S


def pickup_names(o):
    """The order's pickups' store names, in the order the record lists them:
    the card's stores where the record has two or more (a batch), else the
    card's one store. None for a pickup whose name is a door or not kept."""
    rec = o.get('record') or {}
    card = rec.get('card') if isinstance(rec.get('card'), dict) else {}
    stores = [s for s in (card.get('stores') or []) if isinstance(s, str) or s is None]
    if len(stores) >= 2:
        return [store_name(s) for s in stores]
    return [o.get('store')]


def stop_waits(orders_, fixes):
    """Put each order's pickup waits on it, in place: `pickupWaits`, one
    {'n', 'store', 'minutes', 'from', 'at'} per pickup measured \u2014 `from`
    'visit' (its GPS visit's stop), 'stops' (the stop pattern, off the log),
    or 'record' (the server's own stop pattern on the order record, used with
    no log here) \u2014 and `pickupWaitWhy`, said when a pickup is not measured.
    `at` is the stop's start, seconds, which is how two orders that shared a
    stop count it once. Only an order with a delivery's end (reliable): the
    window is Took to the door, and no other end bounds one."""
    ends = [(o, o['end'] / 1000.0) for o in orders_ if o.get('end') is not None]
    gps_visits = [(o, v / 1000.0) for o in orders_
                  for v, by in zip(o.get('visits') or [], o.get('visitsBy') or []) if by == 'gps']
    for o in orders_:
        o['pickupWaits'] = []
        o['pickupWaitWhy'] = None
        if o.get('took') is None or o.get('end') is None or not o.get('reliable'):
            continue
        names = pickup_names(o)
        out = [None] * len(names)
        # A pickup's GPS visit, where it has one and its stop was found.
        for at, by, i, sp in zip(o.get('visits') or [], o.get('visitsBy') or [],
                                 o.get('visitsPickup') or [], o.get('visitSpans') or []):
            i = 0 if i is None and len(names) == 1 else i
            if by == 'gps' and sp is not None and i is not None and 0 <= i < len(names) \
                    and out[i] is None:
                out[i] = {'n': i + 1, 'store': names[i], 'minutes': (sp[1] - sp[0]) / 60.0,
                          'from': 'visit', 'at': sp[0]}
        want = [i for i, w in enumerate(out) if w is None]
        if want and fixes is None:
            # No log here: the server's own stop pattern, where its record
            # kept one per pickup (server.js stopWaitsOf).
            picks = [p for p in ((o.get('record') or {}).get('pickups') or [])
                     if isinstance(p, dict)]
            for i in want:
                st = picks[i].get('stop') if i < len(picks) else None
                if isinstance(st, dict) and _num(st.get('s')) is not None:
                    out[i] = {'n': i + 1, 'store': names[i], 'minutes': st['s'] / 60.0,
                              'from': 'record', 'at': (_num(st.get('from')) or 0) / 1000.0 or None}
        elif want:
            t0, t1 = o['took'] / 1000.0, o['end'] / 1000.0
            free = []
            for span in stops(_between(fixes, t0, t1 + NEAR_S), STOP_WAIT_MIN_S):
                if span[1] >= t1 - NEAR_S:
                    continue        # the door, or past it
                if any(_at_stop(span, t) for p, t in ends if p is not o):
                    continue        # another order's door
                if any(_at_stop(span, t) for p, t in gps_visits):
                    continue        # a pinned pickup's GPS visit, this order's or another's
                free.append(span)
            for i, span in zip(want, free):
                out[i] = {'n': i + 1, 'store': names[i], 'minutes': (span[1] - span[0]) / 60.0,
                          'from': 'stops', 'at': span[0]}
        o['pickupWaits'] = [w for w in out if w is not None]
        if any(w is None for w in out):
            t0, t1 = o['took'] / 1000.0, o['end'] / 1000.0
            o['pickupWaitWhy'] = (
                'no GPS log here, and no stop on the order record'
                if fixes is None else
                # ...a log with nothing in this order's window is not "no
                # stop": nobody was looking.
                'no GPS fix between its Took and its door'
                if not _between(fixes, t0, t1) else
                'no stop of %d min or more between its Took and its door that was not '
                "another order's" % (STOP_WAIT_MIN_S / 60))


def _union_seconds(spans):
    """The seconds the spans cover, each second once."""
    total, end = 0.0, None
    for s, e in sorted(spans):
        if end is None or s > end:
            total += e - s
            end = e
        elif e > end:
            total += e - end
            end = e
    return total


def wait_totals(orders_, t=None):
    """The shift's time at stores, and what the waits cost, as data:
    {'waitSeconds', 'shiftSeconds', 'share', 'cost': {...} or None}.

    `waitSeconds` is every pickup wait measured (stop_waits), a stop two
    orders shared counted once. `shiftSeconds` is the rig's logging span off
    the GPS log (totals: the first usable fix to the last), and `share` the
    one over the other; both None with no log.

    `cost` is DESCRIPTIVE ONLY, over the reliable orders with a wait and card
    minutes (an add-on's card minutes are an increment, and left out):
    their pay, card minutes, actual minutes and waited minutes summed, and
    from those the card's $/hr (pay over the card's minutes) and the actual
    (pay over the clock), and how the actual minutes past the cards' split
    into waiting at the store and the rest (driving and the door). Every
    figure is a clock reading less another, or pay over one; no pace, no
    minutes from distance, and nothing anywhere decides on it (AUDITS.md,
    Settled: no re-timing at a pace). A stop two orders shared counts for
    each order here, as their actual minutes do."""
    spans = {}
    for o in orders_:
        for w in o.get('pickupWaits') or []:
            if w.get('at') is not None:
                spans[(store_key(w['store'] or ''), w['at'])] = (w['at'], w['at'] + w['minutes'] * 60.0)
    loose = sum(w['minutes'] * 60.0 for o in orders_ for w in o.get('pickupWaits') or []
                if w.get('at') is None)
    wait_s = _union_seconds(list(spans.values())) + loose
    shift_s = (t['off'] - t['on']) if t else None
    picked = [o for o in orders_ if o.get('reliable') and o.get('pickupWaits')
              and o.get('cardMinutes') and not o.get('addon') and o.get('actualMinutes')
              and o.get('pay') is not None and not o.get('untrusted')]
    cost = None
    if picked:
        pay = sum(o['pay'] for o in picked)
        card = sum(o['cardMinutes'] for o in picked)
        actual = sum(o['actualMinutes'] for o in picked)
        waited = sum(w['minutes'] for o in picked for w in o['pickupWaits'])
        cost = {'orders': len(picked), 'pay': pay, 'cardMinutes': card,
                'actualMinutes': actual, 'waitMinutes': waited,
                'overMinutes': actual - card, 'restMinutes': actual - waited,
                'cardPerHour': pay / (card / 60.0), 'actualPerHour': pay / (actual / 60.0)}
    return {'waitSeconds': wait_s, 'shiftSeconds': shift_s,
            'share': wait_s / shift_s if shift_s else None, 'cost': cost}


def pickup_wait_text(o, named=True):
    """One order's pickup wait as a phrase for the text's per-order lines:
    each pickup measured, its store, minutes and how it was found, then the
    card against the clock split into waiting and the rest, descriptively.
    `named` False says "pickup N" for the store: the --json's form."""
    if o.get('took') is None or o.get('end') is None or not o.get('reliable'):
        return 'not timed: %s' % ('no Took' if o.get('took') is None else
                                  'its end is not a delivery\'s')
    bits = []
    for w in o.get('pickupWaits') or []:
        bits.append('%s %.1f min (%s)' % ((w['store'] or 'a pickup with no name') if named
                                          else 'pickup %d' % w['n'],
                                          w['minutes'],
                                          {'visit': 'at its GPS visit',
                                           'stops': 'from the stop pattern',
                                           'record': "from the stop pattern, the server's"}
                                          [w['from']]))
    if o.get('pickupWaitWhy'):
        bits.append(('%s unmeasured: ' % ('one pickup' if bits else 'pickup')) + o['pickupWaitWhy'])
    out = '; '.join(bits)
    waited = sum(w['minutes'] for w in o.get('pickupWaits') or [])
    if o.get('pickupWaits') and o.get('cardMinutes') and not o.get('addon') \
            and o.get('actualMinutes'):
        out += ('; card %g min, took %.1f: %.1f waiting at the store, %.1f the rest'
                % (o['cardMinutes'], o['actualMinutes'], waited, o['actualMinutes'] - waited))
        if o.get('pay') is not None and o.get('perHour') is not None:
            out += '; card $%.2f/hr, actual $%.2f/hr' % (o['pay'] / (o['cardMinutes'] / 60.0),
                                                         o['perHour'])
    return out


# How long a word off the row may print. Every word server.js writes there is
# shorter; a longer one is a newer build's, cut rather than let run on. 32
# until 9 Nov 2026, when 'none' became "door found N mi out, past the reach"
# (server.js endWhyOf, map-view.js refusalWords): 38 letters at a 60 mi
# disc's two-figure miles ("door found 61.2 mi out, past the reach"), so 40.
WORD_MAX = 40


def _word(v):
    return v[:WORD_MAX] if isinstance(v, str) and v else None


def pin_of(d):
    """A drop row's `end` and `pickups` (server.js pinOutcome), as
    {'by', 'why', 'asked', 'pickups', 'pickupsWhy'}, or None for a row that
    does not say (written before the field)."""
    end = d.get('end')
    if not isinstance(end, dict):
        return None
    picks = d.get('pickups') if isinstance(d.get('pickups'), dict) else {}
    n = _num(picks.get('pinned'))
    return {'by': _word(end.get('by')), 'why': _word(end.get('why')),
            'asked': _word(end.get('asked')),
            'pickups': int(n) if n is not None else None,
            'pickupsWhy': _word(picks.get('why'))}


def pinning(rows):
    """The Pinning section's count, as {'recorded', 'pinned', 'unrecorded'}.
    Pinned is an end with a pin of any kind (`by` said); the rate is over the
    orders whose row says either way."""
    said = [o['pin'] for o in rows if o.get('pin')]
    return {'recorded': len(said), 'pinned': sum(1 for p in said if p['by']),
            'unrecorded': len(rows) - len(said)}


def pin_text(p):
    """One order's pin as a phrase: how its end was pinned or why not, and its
    pickups."""
    if p is None:
        return 'no record (no drop row, or one from before the server wrote it)'
    if p['by']:
        end = 'end pinned by %s' % p['by'] + (', not armed: %s' % p['why'] if p['why'] else '')
    else:
        end = 'end not pinned: %s' % (p['why'] or 'no reason given')
    if p['asked']:
        end += ' (asked: %s)' % p['asked']
    if p['pickups'] is None:
        return end
    return end + '; pickups %d pinned' % p['pickups'] + (
        # (server.js gives a reason only when none is pinned: pickupState)
        ': %s' % p['pickupsWhy'] if p['pickupsWhy'] else '')


@functools.lru_cache(maxsize=None)
def _server_number(pattern):
    with open(os.path.join(ROOT, 'server.js'), encoding='utf-8') as fh:
        m = re.search(pattern, fh.read(), re.M)
    if not m:
        raise SystemExit('shift_report: server.js no longer says %s' % pattern)
    return m


def hold_span(minutes):
    """The longest the server would have counted an order of `minutes` as in
    the car, in ms: holdEnds' own HOLD_OVERRUN and HOLD_GRACE_MS, read out of
    server.js rather than copied (the default grace: an HOLD_GRACE_MS set in
    the rig's environment is not knowable from here)."""
    over = float(_server_number(r'^var HOLD_OVERRUN = ([0-9.]+);').group(1))
    g = _server_number(r'^if \(!isFinite\(HOLD_GRACE_MS\).*= ([0-9]+) \* ([0-9]+);$')
    return minutes * over * 60000 + int(g.group(1)) * int(g.group(2))


def _alongside(out):
    """'yes', 'no' or '?' on each order: was another order in the car with it.

    Yes when its drop row says two were carried, or when its Took-to-end
    overlaps another's. An order with no measured end has only a bound: an
    expired order's is its expiry row, the moment the server stopped counting
    it; one with no row stops at holdEnds as reckoned here (hold_span from the
    Took, which is no earlier than the card's own time the server counts from,
    so the bound errs long), or with no card minutes, at the end of its
    driver's day. An overlap inside a bound is '?', never 'yes' — it may have
    gone sooner.
    No Took at all is '?'."""
    for o in out:
        if o['took'] is None:
            o['last'] = None
        elif o['end'] is not None:
            o['last'] = o['end']
        elif o.get('expiredAt') is not None:
            o['last'] = o['expiredAt']
        else:
            minutes = _num(o.get('billedMinutes')) or o['cardMinutes']
            if minutes:
                o['last'] = o['took'] + hold_span(minutes)
            else:
                o['last'] = day_window(driver_day(o['took']))[1]
    for o in out:
        if o['took'] is None:
            o['alongside'] = '?'
            continue
        if o['carried'] is not None and o['carried'] >= 2:
            o['alongside'] = 'yes'
            continue
        said = 'no'
        for p in out:
            if p is o or p['took'] is None:
                continue
            if o['took'] < p['last'] and p['took'] < o['last']:
                if o['end'] is not None and p['end'] is not None:
                    said = 'yes'
                    break
                said = '?'
        o['alongside'] = said


# --- the GPS log ------------------------------------------------------------

def _open(path):
    if path.endswith('.gz'):
        return io.TextIOWrapper(gzip.open(path, 'rb'), encoding='utf-8', errors='replace')
    return open(path, encoding='utf-8', errors='replace')


# When a log began, off its own name: gpspipe -o ~/gpslog/$(date +%F).jsonl as
# the README has it, or with the minute after the date (2026-10-12_1934), as the
# rig's are named. Local time, as the day is.
_LOG_NAME = re.compile(r'^(\d{4})-(\d\d)-(\d\d)(?:_(\d\d)(\d\d))?\.jsonl(?:\.gz)?$')


def _log_began(name):
    """(earliest, latest) the log `name` can have begun, ms, or None when its
    name says nothing: a date alone is the whole of that date."""
    m = _LOG_NAME.match(name)
    if not m:
        return None
    y, mo, d = (int(m.group(i)) for i in (1, 2, 3))
    try:
        if m.group(4) is None:
            return (time.mktime((y, mo, d, 0, 0, 0, 0, 0, -1)) * 1000.0,
                    time.mktime((y, mo, d + 1, 0, 0, 0, 0, 0, -1)) * 1000.0)
        t = time.mktime((y, mo, d, int(m.group(4)), int(m.group(5)), 0, 0, 0, -1))
    except (OverflowError, ValueError):
        return None
    return t * 1000.0, (t + 60.0) * 1000.0


def _logs_for(names, window):
    """The logs among `names` that can hold a fix in [lo, hi) ms: every one
    that may have begun inside it, and the newest that began before it — the
    one running across the day's start (or midnight) — and any whose name
    gives no date. A log older than that neighbour ended before it began, as
    gpspipe is started once per run."""
    lo, hi = window
    began = {n: _log_began(n) for n in names}
    before = [n for n in names if began[n] is not None and began[n][1] <= lo]
    neighbour = max(before, key=lambda n: began[n][0]) if before else None
    return [n for n in names if began[n] is None or n == neighbour
            or (began[n][1] > lo and began[n][0] < hi)]


# A STEP OF THE PI'S CLOCK INSIDE ONE LOG. The Pi has no real-time clock:
# after a reboot it runs from the time saved at shutdown and steps when NTP
# answers, and gpspipe's -uu stamps step with it. After the owner's 26 Oct
# shift the reboot's log (named for the stale minute it began on) runs twelve
# seconds on the saved clock and then 3,285 s forward, mid-line of nothing
# that moved: every line before the step is stamped nearly an hour early. A
# TPV carries the receiver's own UTC `time`, which no reboot touches, so a
# step is measured, not guessed: between two TPVs that carry it, the stamps
# moved by more than the GPS's clock did, past CLOCK_STEP_S (60 s — a gpsd
# stall or a dead receiver moves both clocks alike, and is a gap, not a step).
# Every line before the step is then moved by it, onto the clock the log
# ends on (the one the journal was written on, once NTP had answered), and
# the step's line is the one where the stamps jumped. A step with no TPV time
# on one side of it is not measured and moves nothing: lines with no GPS time
# are lines with no fix, and no position is lost or moved by that.
CLOCK_STEP_S = 60.0
_GPS_TIME = re.compile(r'"time":"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d(?:\.\d+)?)Z"')


def _gps_seconds(line):
    """The UTC seconds of a TPV line's own `time`, or None."""
    if '"TPV"' not in line:
        return None
    m = _GPS_TIME.search(line)
    if not m:
        return None
    try:
        whole = calendar.timegm(tuple(int(m.group(i)) for i in range(1, 6))
                                + (int(float(m.group(6))), 0, 0, 0))
    except (OverflowError, ValueError):
        return None
    return whole + float(m.group(6)) % 1


def clock_steps(lines):
    """[(k, step)] for one log's stamped lines in order, `lines` as (stamp,
    gps seconds or None): line k is the first on the new clock, `step` the
    seconds every line before it is moved by. See CLOCK_STEP_S."""
    pairs = [(k, t, g) for k, (t, g) in enumerate(lines) if g is not None]
    out = []
    for (k0, t0, g0), (k1, t1, g1) in zip(pairs, pairs[1:]):
        step = (t1 - t0) - (g1 - g0)
        if abs(step) <= CLOCK_STEP_S:
            continue
        sign = 1 if step > 0 else -1
        at = max(range(k0 + 1, k1 + 1),
                 key=lambda k: sign * (lines[k][0] - lines[k - 1][0]))
        out.append((at, step))
    return out


def _restamp(path):
    """For each stamped line of the log at `path`, in order, the seconds to
    add to its stamp (clock_steps), as a list; and how many steps."""
    lines = []
    with _open(path) as fh:
        for line in fh:
            m = _STAMP.match(line.strip())
            if m:
                lines.append((float(m.group(1)), _gps_seconds(m.group(2))))
    steps = clock_steps(lines)
    add = [0.0] * len(lines)
    for at, step in steps:
        for k in range(at):
            add[k] += step
    return add, len(steps)


def log_names(directory):
    """(names, twins): the GPS logs in `directory` load_fixes reads, sorted,
    and how many `.jsonl` were left for the `.jsonl.gz` beside them."""
    names = sorted(n for n in os.listdir(directory)
                   if n.endswith('.jsonl') or n.endswith('.jsonl.gz'))
    # A `.jsonl` with its own `.jsonl.gz` beside it is one log held twice, and
    # read once, as the `.gz`. The NucBox's copy (tools/places_nightly.sh)
    # never deletes, as it must not: the rig's gpslog_tidy gzips a log after it
    # was copied, the next night brings the `.gz`, and the `.jsonl` stays. Both
    # were read, so every fix of that log counted twice: two fixes a second in
    # the stop and moving minutes, and the places report's spells stood on
    # doubled fixes. The `.gz` is the one kept: gpslog_tidy writes it only
    # once it has read it back byte for byte, so it is the whole log, while
    # the `.jsonl` may be a copy taken mid-shift.
    packed = set(n for n in names if n.endswith('.jsonl.gz'))
    twins = sum(1 for n in names if n + '.gz' in packed)
    return [n for n in names if n + '.gz' not in packed], twins


def load_log(directory, name):
    """(fixes, counts) of ONE log: its fixes in the order read, and what
    load_fixes adds into its info. Every log stands alone (its own Phone, its
    own clock steps), so a log's fixes are the same whichever others are read
    beside it, and the places report keeps them by log (tools/report/io.js's
    helper) to answer two windows off one read."""
    counts = {'positions': 0, 'passed': 0, 'refused': collections.Counter(),
              'unstamped': 0, 'beforeClock': 0, 'clockSteps': 0, 'restamped': 0}
    fixes = []
    now = [0.0]
    # One Phone per file: one gpspipe run is one stream, and the hold
    # bookkeeping (`heldFor`) is about consecutive fixes of one stream.
    phone = G.Phone('gpspipe-log', clock=lambda: now[0])
    # The log read once for its clock's steps (CLOCK_STEP_S), and again
    # for its fixes, each stamp moved by what the first read found.
    add, steps = _restamp(os.path.join(directory, name))
    counts['clockSteps'] += steps
    k = -1
    with _open(os.path.join(directory, name)) as fh:
        for line in fh:
            m = _STAMP.match(line.strip())
            if not m:
                if line.lstrip().startswith('{'):
                    counts['unstamped'] += 1
                continue
            k += 1
            got = G.parse_line(m.group(2))
            if got is None:
                continue
            t = float(m.group(1))
            if k < len(add) and add[k]:
                t += add[k]
                counts['restamped'] += 1
            if t < CLOCK_FLOOR:
                counts['beforeClock'] += 1
                continue
            counts['positions'] += 1
            now[0] = t
            phone.take(got)
            fix = phone.latest()
            if fix['ok']:
                counts['passed'] += 1
                # The TPV's own speed rides along for the shift's moving
                # and stopped minutes (totals); None when it gave none.
                fixes.append((t, fix['lat'], fix['lon'], _num(fix.get('speed'))))
            else:
                counts['refused'][fix['why']] += 1
    return fixes, counts


def load_fixes(directory, window=None):
    """(fixes, info). `fixes` is [(t, lat, lon, speed)] for every fix gps.usable()
    passed (speed in m/s, or None), sorted by t (seconds, the Pi's clock), or None when there is no
    log at all. `info` counts what was read and what was refused, and why.

    `window`, [lo, hi) in ms: read only the logs that can hold a fix in it, by
    their names (_logs_for); `info['otherDays']` counts the ones left unread.
    Every log, as before, without it. A `.jsonl` beside its own `.jsonl.gz`
    is not read (`info['twins']` counts them): the same log, held twice
    (log_names)."""
    info = {'files': 0, 'positions': 0, 'passed': 0, 'refused': collections.Counter(),
            'unstamped': 0, 'beforeClock': 0, 'otherDays': 0,
            'clockSteps': 0, 'restamped': 0, 'twins': 0}
    if not directory or not os.path.isdir(directory):
        return None, info
    names, info['twins'] = log_names(directory)
    if window is not None:
        keep = _logs_for(names, window)
        info['otherDays'] = len(names) - len(keep)
        names = keep
    fixes = []
    for name in names:
        info['files'] += 1
        got, counts = load_log(directory, name)
        fixes.extend(got)
        for key, n in counts.items():
            info[key] += n
    # By time, then place, as before the speed was added: a speed is never
    # what orders two fixes, and None does not compare with a number.
    fixes.sort(key=lambda f: f[:3])
    return fixes, info


def _between(fixes, t0, t1):
    ts = [f[0] for f in fixes]
    return fixes[bisect.bisect_left(ts, t0):bisect.bisect_right(ts, t1)]


def _apart(a, b):
    return G.metres_apart(a[1], a[2], b[1], b[2])


def track(fixes, t0, t1):
    """The GPS miles between t0 and t1 (seconds), and what to say about them:
    {'miles', 'gaps', 'gapSeconds', 'head', 'tail'} — `miles` None with no
    usable fix in the span. `head`/`tail` are the seconds at either end with
    no fix at all, which no miles cover."""
    inside = _between(fixes, t0, t1)
    out = {'miles': None, 'gaps': 0, 'gapSeconds': 0.0, 'head': None, 'tail': None}
    if not inside:
        return out
    out['head'] = inside[0][0] - t0
    out['tail'] = t1 - inside[-1][0]
    metres = 0.0
    anchor = prev = inside[0]
    for f in inside[1:]:
        if f[0] - prev[0] > GAP_S:
            out['gaps'] += 1
            out['gapSeconds'] += f[0] - prev[0]
        d = _apart(anchor, f)
        if d >= JITTER_M:
            metres += d
            anchor = f
        prev = f
    out['miles'] = metres / 1609.344
    return out


def stops(fixes, min_s=STOP_MIN_S):
    """[(start, end)] seconds, each a run of fixes within STOP_M of its first
    lasting at least `min_s` (STOP_MIN_S; the shift's totals ask LONG_STOP_S)."""
    out, i, n = [], 0, len(fixes)
    while i < n:
        j = i
        while j + 1 < n and _apart(fixes[i], fixes[j + 1]) <= STOP_M:
            j += 1
        if fixes[j][0] - fixes[i][0] >= min_s:
            out.append((fixes[i][0], fixes[j][0]))
        i = j + 1
    return out


def dwell_span(fixes, lo, event):
    """(start, end) seconds of the stop at the place `event` (seconds) marks
    leaving, or None: the last stop after `lo` that had begun by `event` and
    ended no more than NEAR_S before it, counted up to `event` at the latest."""
    best = None
    for s, e in stops(_between(fixes, lo, event + NEAR_S)):
        if s <= event and e >= event - NEAR_S:
            best = (s, min(e, event))
    return best


def dwell(fixes, lo, event):
    """Minutes stopped at the place `event` (seconds) marks leaving, or None
    (dwell_span's stop, as minutes)."""
    best = dwell_span(fixes, lo, event)
    return None if best is None else (best[1] - best[0]) / 60.0


def measure(o, fixes):
    """Put the GPS figures on one order, in place."""
    o['gpsMiles'] = o['restaurantMinutes'] = o['doorMinutes'] = None
    o['milesFrom'] = None
    o['visitSpans'] = []
    if o['took'] is None or o['end'] is None:
        return
    if fixes is None:
        # ...but an order record carries the server's own odometer for it
        # (server.js orderBeat/finishOdo: this file's JITTER_M step, a
        # silence bridged in a straight line), which is the same measure taken
        # live. Used only with no log to measure from: the log is read whole
        # and after the fact, and is the better witness where it exists.
        rec = o.get('record') or {}
        miles = _num((rec.get('drive') or {}).get('miles')) \
            if isinstance(rec.get('drive'), dict) else None
        if miles is not None:
            o['gpsMiles'] = miles
            o['milesFrom'] = 'odometer'
            o['notes'].append("no GPS log; miles are the server's odometer from the order record")
        else:
            o['notes'].append('no GPS log; miles blank')
        return
    t0, t1 = o['took'] / 1000.0, o['end'] / 1000.0
    tr = track(fixes, t0, t1)
    if tr['miles'] is None:
        o['notes'].append('no usable GPS fix between Took and end; miles blank')
        return
    o['gpsMiles'] = tr['miles']
    o['milesFrom'] = 'log'
    # ...AND NEVER DRIVEN (the module docstring): the car drove under
    # SHORT_MILES of the card's miles, by a log with no gap and a fix within
    # GAP_S of both ends. Before the door's minutes, which a reliable order
    # alone is given.
    card = o.get('cardMiles')
    if o['reliable'] and not o.get('addon') and card and not tr['gaps'] \
            and tr['head'] <= GAP_S and tr['tail'] <= GAP_S and tr['miles'] < SHORT_MILES * card:
        o['reliable'] = False
        o['notes'].append(
            "unreliable: the GPS log, unbroken from Took to end, has the car drive %.1f mi "
            "against the card's %g, under %g of it; put down before it was driven, so its "
            "minutes are not a delivery's" % (tr['miles'], card, SHORT_MILES))
    if tr['gaps']:
        o['notes'].append('%d GPS gap%s over %d s bridged in a straight line (%.1f min)'
                          % (tr['gaps'], '' if tr['gaps'] == 1 else 's', GAP_S,
                             tr['gapSeconds'] / 60.0))
    for edge, word in (('head', 'first'), ('tail', 'last')):
        if tr[edge] > GAP_S:
            o['notes'].append('no GPS fix for the %s %.1f min; not in the miles'
                              % (word, tr[edge] / 60.0))
    visits = [v / 1000.0 for v in o['visits']]
    # Each visit's own stop, kept for the store waits (stop_waits), which put
    # a GPS visit's minutes to the pickup that visit row names.
    o['visitSpans'] = [dwell_span(fixes, t0, v) for v in visits]
    if visits:
        got = [None if sp is None else (sp[1] - sp[0]) / 60.0 for sp in o['visitSpans']]
        if any(g is not None for g in got):
            o['restaurantMinutes'] = sum(g for g in got if g is not None)
    if o['reliable']:
        o['doorMinutes'] = dwell(fixes, visits[-1] if visits else t0, t1)


# --- the shift as a whole ----------------------------------------------------
#
# What the 16 Oct summary was worked out by hand to say, from the same fixes:
# when the rig was logging, when the car left where it began and came back,
# the miles, the minutes moving and stopped, the longer stops, and the gaps.
#
# A GAP CUTS THE LOG, and nothing in this section looks across a cut. On 16 Oct
# the rig was off for about 13 minutes while the car was driven a few miles,
# and a stop detector that read the fix before the gap and the fix after it as
# one stretch called the whole of it a stop at the start and put the departure
# ten minutes late. So: the miles are counted inside each stretch between gaps
# and never across one (unlike an order's miles above, which bridge a gap in a
# straight line and say so: there the least the car drove is the figure
# wanted); a stop is found inside one stretch and ends where the log went
# quiet; a minute in a gap is neither moving nor stopped; and a departure or
# an arrival whose fix is the first after a gap is printed at that fix, with a
# note that it may have been any time from the gap's start.

# "Start" is the day's first usable fix, and "at start" is within START_M of
# it. Called start, not home: it is where the rig began logging, whatever that
# was. Chosen, not measured: three times the gate's FIX_ERR_MAX, so a parked
# receiver at the worst error the gate passes is still at start, and well
# short of a block, so a car driven off is not.
START_M = 150.0

# How long the car must stay beyond START_M for that to be leaving rather than
# moving across a car park. Chosen, not measured.
AWAY_S = 300.0

# The stops listed: 4 minutes or more, as the owner asked. A stop is the run
# stops() finds (every fix within STOP_M of its first), only longer.
LONG_STOP_S = 240.0

# Stopped, for the minutes and for the miles: a speed under gps.STOPPED_SPEED,
# the 1 m/s the panel's driving rule stops at. Measured there, on the 12 Oct
# shift: a parked receiver read p50 0.04 m/s and p99 0.42. Not a new number.
STOPPED_MS = G.STOPPED_SPEED


def runs(fixes):
    """`fixes` cut at every gap over GAP_S: [[fix, ...], ...], each a stretch
    the receiver logged without a break."""
    out = []
    for f in fixes:
        if out and f[0] - out[-1][-1][0] <= GAP_S:
            out[-1].append(f)
        else:
            out.append([f])
    return out


def _parked(f):
    """A fix whose own speed says the car was standing. One with no speed is
    not said to be parked: a speed nobody sent is not a stop."""
    return f[3] is not None and f[3] < STOPPED_MS


def run_metres(run):
    """The metres driven inside one stretch. A step counts once it is at least
    JITTER_M from the last fix counted (the per-order rule above), and only
    when the fix it reaches is not parked: a parked receiver's jump past
    JITTER_M, at a speed of nothing, is the receiver moving and not the car."""
    metres = 0.0
    anchor = run[0]
    for f in run[1:]:
        d = _apart(anchor, f)
        if d >= JITTER_M and not _parked(f):
            metres += d
            anchor = f
    return metres


def _excursions(fixes, home):
    """[(i, j)] over `fixes`: each run of fixes beyond START_M of `home`, i the
    first fix beyond and j the first back within it (None: still away at the
    last fix), kept only when the car stayed away AWAY_S or more."""
    out, i = [], None
    for k, f in enumerate(fixes):
        away = _apart(home, f) > START_M
        if away and i is None:
            i = k
        elif not away and i is not None:
            out.append((i, k))
            i = None
    if i is not None:
        out.append((i, None))
    return [(i, j) for i, j in out
            if (fixes[j][0] if j is not None else fixes[-1][0]) - fixes[i][0] >= AWAY_S]


def _event(fixes, k):
    """{'at', 'since'} for the fix k a departure or an arrival was seen at:
    `since` is when the log went quiet before it, when the fix is the first
    after a gap, and None otherwise."""
    gap = k > 0 and fixes[k][0] - fixes[k - 1][0] > GAP_S
    return {'at': fixes[k][0], 'since': fixes[k - 1][0] if gap else None}


def totals(fixes, lo, hi):
    """The shift as a whole, over the usable fixes in [lo, hi) seconds, or None
    with none. Seconds and miles; positions are used and none is returned."""
    fixes = [f for f in (fixes or ()) if lo <= f[0] < hi]
    if not fixes:
        return None
    home = fixes[0]
    cut = runs(fixes)
    out = {'on': fixes[0][0], 'off': fixes[-1][0], 'gaps': [], 'gapSeconds': 0.0,
           'miles': 0.0, 'moving': 0.0, 'stopped': 0.0, 'noSpeed': 0.0, 'stops': [],
           'left': None, 'back': None, 'stillAway': False}
    for a, b in zip(cut, cut[1:]):
        out['gaps'].append({'from': a[-1][0], 'to': b[0][0], 'seconds': b[0][0] - a[-1][0],
                            'apartMiles': _apart(a[-1], b[0]) / 1609.344})
        out['gapSeconds'] += b[0][0] - a[-1][0]
    for n, run in enumerate(cut):
        out['miles'] += run_metres(run) / 1609.344
        # Each second between two fixes is what the earlier one said the car
        # was doing until the next. Only inside a stretch: a gap is neither.
        for a, b in zip(run, run[1:]):
            key = 'noSpeed' if a[3] is None else 'stopped' if a[3] < STOPPED_MS else 'moving'
            out[key] += b[0] - a[0]
        for s, e in stops(run, LONG_STOP_S):
            # stops() takes in the last seconds of a car rolling up and the
            # first of it pulling away, which are within STOP_M of where it
            # stood; the stop is the fixes that read parked, by STOPPED_MS,
            # the rule the minutes use.
            still = [f for f in run if s <= f[0] <= e and _parked(f)]
            if not still or still[-1][0] - still[0][0] < LONG_STOP_S:
                continue
            first, s, e = still[0], still[0][0], still[-1][0]
            far = _apart(home, first)
            out['stops'].append({
                'from': s, 'seconds': e - s, 'atStart': far <= START_M,
                'fromStartMiles': far / 1609.344,
                # Where a stop touches the edge of a stretch its length is
                # the least it lasted: the log was not there to see more.
                'fromOn': n == 0 and s == run[0][0],
                'afterGap': n > 0 and s == run[0][0],
                'beforeGap': n < len(cut) - 1 and e == run[-1][0],
                'toOff': n == len(cut) - 1 and e == run[-1][0]})
    away = _excursions(fixes, home)
    if away:
        out['left'] = _event(fixes, away[0][0])
        last = away[-1][1]
        if last is None:
            out['stillAway'] = True
        else:
            out['back'] = _event(fixes, last)
    return out


def held_figures(orders_, fixes, lo, hi):
    """The miles driven and the seconds logged with an order held, over the
    usable fixes in [lo, hi) seconds: {'miles', 'seconds', 'orders',
    'unbounded'}. An order is held from its Took to its end however it ended
    (a replaced one to the Took that replaced it, an expired one to its
    expiry row: in the car either way, as far as the server knew); two
    orders' holds that overlap count once. An order with a Took and no end on
    record has no span to count and is `unbounded`. The miles are totals()'
    own rule, run_metres over each unbroken stretch, so the held miles are a
    part of the shift's miles and a gap is in neither; `seconds` is the
    logged time inside the holds, the same stretches. Both None with no fix."""
    spans, unbounded = [], 0
    for o in orders_:
        if o.get('took') is None:
            continue
        last = o['end'] if o.get('end') is not None else o.get('expiredAt')
        if last is None:
            unbounded += 1
            continue
        if last > o['took']:
            spans.append((o['took'] / 1000.0, last / 1000.0))
    merged = []
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    out = {'miles': None, 'seconds': None, 'orders': len(spans), 'unbounded': unbounded}
    day = [f for f in (fixes or ()) if lo <= f[0] < hi]
    if not day:
        return out
    metres = seconds = 0.0
    for s, e in merged:
        for run in runs(_between(day, s, e)):
            metres += run_metres(run)
            seconds += run[-1][0] - run[0][0]
    out['miles'], out['seconds'] = metres / 1609.344, seconds
    return out


DRIVE_FIELDS = ('miles', 'milesHeld', 'moving', 'stopped', 'stoppedHeld', 'held', 'noFix')


def drive_figures(rows, start, end):
    """The day's drive tally (the rig's `kind: 'drive'` rows, rpi/scan_pi.py
    drive_row) summed, over the rows that ended in [start, end) ms, or None
    with none: {'windows', 'seconds', 'first', 'last', 'hours'} and each of
    DRIVE_FIELDS (miles, else seconds). `first` and `last` are the ms the
    first window began and the last ended. `hours` is the same sums by the
    local hour each window began in, {'HH:00': {...}}, in order: a window
    falls inside one hour, closed on the wall clock's five-minute marks.

    A row written twice (journal.py's append after a failed fsync) is counted
    once, by its id. A row with a figure that is not a number of nothing or
    more is left out whole: half a window would make the three kinds of
    second not add up to the hours they are set against."""
    seen, out = set(), None
    for r in rows:
        if r.get('kind') != 'drive' or not isinstance(r.get('id'), str) or r['id'] in seen:
            continue
        at, began = _num(r.get('at')), _num(r.get('from'))
        if at is None or began is None or not start <= at < end or began > at:
            continue
        figs = [_num(r.get(k)) for k in DRIVE_FIELDS]
        if any(v is None or v < 0 for v in figs):
            continue
        seen.add(r['id'])
        if out is None:
            out = dict({k: 0.0 for k in DRIVE_FIELDS}, windows=0, seconds=0.0,
                       first=began, last=at, hours={})
        hour = time.strftime('%H:00', time.localtime(began / 1000.0))
        block = out['hours'].setdefault(hour, dict({k: 0.0 for k in DRIVE_FIELDS},
                                                   windows=0, seconds=0.0))
        for into in (out, block):
            into['windows'] += 1
            into['seconds'] += (at - began) / 1000.0
            for k, v in zip(DRIVE_FIELDS, figs):
                into[k] += v
        out['first'], out['last'] = min(out['first'], began), max(out['last'], at)
    if out is not None:
        out['hours'] = dict(sorted(out['hours'].items(),
                                   key=lambda kv: (int(kv[0][:2]) - day_starts_at()) % 24))
    return out


def drive_text(d):
    """The drive tally by hour block, as lines of text, or none without one."""
    if not d:
        return []
    out = ['', 'Drive tally, by the hour each five-minute window began (the rig\'s own count off '
               'its GPS; no place):']
    for hour, b in d['hours'].items():
        out.append('  %s  %5.1f mi, %4.1f with an order  %3.0f min moving  %3.0f min stopped with '
                   'no order  %3.0f min stopped with one  %3.0f min no usable fix'
                   % (hour, b['miles'], b['milesHeld'], b['moving'] / 60.0,
                      (b['stopped'] - b['stoppedHeld']) / 60.0, b['stoppedHeld'] / 60.0,
                      b['noFix'] / 60.0))
    out.append('  (miles while there was no usable fix are not counted; %d window%s)'
               % (d['windows'], '' if d['windows'] == 1 else 's'))
    return out


def cost_per_mile(rows, start, end):
    """The driver's cost per mile on the day, as the rig rated its offers:
    the newest offer row in [start, end) ms that carries `costPerMile` (every
    row records the setting it was rated with; server.js trends reads it the
    same way), else None — and then there is no net, and the report says
    why rather than guess a figure."""
    best = None
    for r in rows:
        if r.get('kind') is not None or not isinstance(r.get('id'), str):
            continue
        c, t = _num(r.get('costPerMile')), _num(r.get('at'))
        if c is None or t is None or not start <= t < end or c < 0:
            continue
        if best is None or t >= best[0]:
            best = (t, c)
    return best[1] if best else None


def _mins(seconds):
    return '%.0f min' % (seconds / 60.0)


def _hm(seconds):
    m = int(round(seconds / 60.0))
    return '%d h %02d min' % (m // 60, m % 60) if m >= 60 else '%d min' % m


def totals_text(t, n_orders):
    """The shift's totals as lines of text. A time is a clock reading and a
    distance is miles from start to one decimal; no place, no coordinate."""
    if t is None:
        return ['Shift totals: no usable GPS fix on this day']
    c = lambda s: _clock(s * 1000.0)                                  # noqa: E731
    out = ['Shift totals, from the GPS log ("start" is where the log began; '
           'no place is printed):']
    row = lambda k, v: out.append('  %-15s %s' % (k, v))             # noqa: E731
    row('rig on', '%s, the first usable fix' % c(t['on']))
    row('rig off', '%s, the last usable fix' % c(t['off']))

    def seen(ev):
        if ev['since'] is None:
            return c(ev['at'])
        return ('%s, the first fix after a gap in the log: it may have been any time '
                'from %s' % (c(ev['at']), c(ev['since'])))
    row('left start', seen(t['left']) if t['left']
        else 'never: the car stayed within %d m of start' % START_M)
    if t['back']:
        row('back at start', seen(t['back']))
    elif t['left']:
        row('back at start', 'not by the last fix')
    gaps = len(t['gaps'])
    row('miles driven', '%.1f%s' % (t['miles'], ', between fixes only: the %d gap%s below '
                                    'not counted' % (gaps, '' if gaps == 1 else 's')
                                    if gaps else ''))
    row('moving', _mins(t['moving']))
    row('stopped', '%s (speed under %g m/s)' % (_mins(t['stopped']), STOPPED_MS))
    if t['noSpeed']:
        row('no speed', '%s (fixes that gave no speed)' % _mins(t['noSpeed']))
    if gaps:
        row('in gaps', '%s, counted as neither' % _mins(t['gapSeconds']))
        out.append('  gaps in the log over %d s (miles driven in a gap are not counted):' % GAP_S)
        for g in t['gaps']:
            out.append('    %s-%s  %5.1f min, the car %.1f mi (a straight line) from where '
                       'the log went quiet'
                       % (c(g['from']), c(g['to']), g['seconds'] / 60.0, g['apartMiles']))
    out.append('  stops of %d min or more (when and how long; how far from start, never where):'
               % (LONG_STOP_S / 60))
    if not t['stops']:
        out.append('    none')
    for s in t['stops']:
        edge = [w for k, w in (('fromOn', 'from rig on'), ('afterGap', 'after a gap in the log'),
                               ('beforeGap', 'then the log went quiet'), ('toOff', 'to rig off'))
                if s[k]]
        out.append('    %s  %5.1f min  %s%s'
                   % (c(s['from']), s['seconds'] / 60.0,
                      'at start' if s['atStart'] else '%.1f mi from start' % s['fromStartMiles'],
                      ', ' + ', '.join(edge) if edge else ''))
    row('orders taken', '%d (a row each below)' % n_orders)
    return out


# --- the report -------------------------------------------------------------

def report(journal, gps_dir, day, read=None):
    """Everything the CLI prints, as data: {'orders', 'summary', 'info'}.
    `read` is read_journal's answer when the caller has it already (a range
    of days reads the file once)."""
    rows, bad = read if read is not None else read_journal(journal)
    start, end = day_window(day)
    every = orders(rows)
    mine = []
    for o in every:
        when = o['took']
        if when is None:
            continue
        if start <= when < end:
            mine.append(o)
    # Orders marked taken with no Took are placed by their card's own time:
    # the first reading of it in the file. One pass for all of them — this
    # walked the journal once per such order: 0.54 s for 189 of them over a
    # 45 MB journal's 43,291 rows, and 0.023 s as one pass (measured).
    first = {}
    for r in rows:
        if r.get('kind') is None and r.get('id') and _num(r.get('at')):
            first.setdefault(r['id'], r['at'])
    for o in every:
        if o['took'] is None:
            at = first.get(o['id'])
            if at is not None and start <= at < end:
                mine.append(o)
    # What the app paid, where an earnings screenshot was matched to the
    # order (earnings, paid_for): for the records CSV's paid columns only.
    earned = earnings(rows)
    # ...and an offer the rig showed and never Took'd whose trip Uber's
    # earnings screen paid for (earnings.js: "accepted on the phone, no
    # Took"): an order here, placed by its card's first reading, said so.
    # Nothing in the journal marks it taken; this is the earnings row's word.
    have = set(o['id'] for o in every)
    readings = collections.defaultdict(list)
    for r in rows:
        if r.get('kind') is None and isinstance(r.get('id'), str):
            readings[r['id']].append(r)
    for e in earned:
        m = e.get('match') if isinstance(e.get('match'), dict) else {}
        oid = m.get('offer')
        if m.get('status') not in ('matched', 'picked') or m.get('source') != 'offer' \
                or not isinstance(oid, str) or oid in have:
            continue
        at = first.get(oid)
        if at is None or not start <= at < end:
            continue
        have.add(oid)
        o = _order(oid, None, readings.get(oid, []), [], [])
        o['how'] = 'accepted on the phone'
        o['source'] = 'earnings'
        o['alongside'] = '?'
        o['notes'] = ["accepted on the phone, no Took: known from Uber's earnings screen; "
                      "the rig was never told, so nothing on the rig timed it"]
        mine.append(o)
    for o in mine:
        o['paid'] = paid_for(earned, o['id'], o['took'])
    # Before anything is measured off `reliable` (a door's minutes, the $/hr),
    # and numbered as the text numbers them.
    too_soon(mine)
    # ...and only the GPS logs that can hold a fix those orders are measured
    # over: from the day's start to its end, or to the last of its orders'
    # ends and the NEAR_S a stop is looked for past it, if later. Every log in
    # the directory was read, which on the rig is up to KEEP_DAYS of them
    # (tools/gpslog_tidy.py) for one day's report.
    reach = max([end] + [(o['end'] if o['end'] is not None else o['took']) + NEAR_S * 1000.0
                         for o in mine if o['took'] is not None])
    fixes, info = load_fixes(gps_dir, (start, reach))
    for o in mine:
        measure(o, fixes)
        # ...an order this report could not time, timed by Uber's own minutes
        # and miles where its trip was matched (uber_timing): said so.
        uber_timing(o)
        # Only over a delivery. A replaced order's minutes run to the next
        # Took, and its pay over them would be a rate nobody earned. Nor over
        # a pay the reader did not trust at the Took (untrusted_why).
        o['perHour'], o['perMile'] = rates(o['pay'], o.get('actualMinutes'), o.get('gpsMiles')) \
            if o['reliable'] and not o.get('untrusted') else (None, None)
    # ...and every pickup's wait, at its GPS visit or from the stop pattern,
    # once every order's end and visits are known: a stop at another order's
    # door or pinned pickup is that order's (stop_waits).
    stop_waits(mine, fixes)
    info['unreadable'] = bad
    info['gpsMissing'] = fixes is None
    shift = totals(fixes, start / 1000.0, end / 1000.0)
    rep = {'orders': mine, 'summary': summary(mine), 'info': info,
           'totals': shift, 'waitTotals': wait_totals(mine, shift),
           'cardVsActual': card_vs_actual(mine),
           # ...and what the night's figures need beyond those (shift_figures):
           # the miles and time with an order held, off the same fixes and
           # window as the totals, and the driver's cost per mile.
           'held': held_figures(mine, fixes, start / 1000.0, end / 1000.0),
           'costPerMile': cost_per_mile(rows, start, end),
           # ...and the rig's drive tally, where the day has one (drive_figures):
           # the miles, the held miles and the minutes stopped waiting, and the
           # hours where there is no GPS log, which on the NucBox is always.
           'drive': drive_figures(rows, start, end),
           'day': day, 'start': start, 'end': end}
    rep['night'] = shift_figures(rep)
    return rep


# How many of the widest pay gaps the card-against-actual section names.
BIGGEST_GAPS = 3


def card_vs_actual(orders_):
    """The day's card against what happened, over the orders whose trip was
    matched off an uploaded earnings screenshot: the card's pay and what was
    paid in all (a trip with its tip still processing left out and counted,
    a canceled one counted), how many Uber's minutes put faster than the card
    said, on time or slower (earnings.js compareOf's bands), the median of
    Uber's minutes less the card's, the median of the rig's less Uber's over
    the orders the rig timed itself, and the BIGGEST_GAPS widest pay gaps by
    order number and start. Numbers and order numbers; no place. DESCRIPTIVE
    ONLY: nothing reads it, and no line says what should have been taken.

    An amount read without its decimal point (`amountGuessed`) is left out
    and counted in `guessed`, as earnings.js compareOf and rangeSummary leave
    it out. Until 2 Dec 2026 it went into the totals, `flagged` and the
    widest gaps, so one "S2210" guessed as $22.10 against a $10 card printed
    a +$12 gap here that the Money tab, over the same trip, did not."""
    out = {'compared': 0, 'pending': 0, 'canceled': 0, 'guessed': 0, 'untrusted': 0, 'card': 0.0,
           'paid': 0.0, 'diff': 0.0,
           'faster': 0, 'onTime': 0, 'slower': 0, 'untimed': 0, 'medianMinutes': None,
           'rigMinusUber': None, 'rigN': 0, 'flagged': 0, 'biggest': []}
    gaps, rig, pays = [], [], []
    for i, o in enumerate(orders_):
        e = o.get('paid')
        if not e or _num(e.get('amount')) is None:
            continue
        if e.get('status') == 'canceled':
            out['canceled'] += 1
            continue
        if e.get('amountGuessed'):
            out['guessed'] += 1
            continue
        # ...and a card the reader did not trust at the Took (untrusted_why):
        # its pay and minutes are what is in doubt, so there is nothing to
        # set Uber's figures against.
        if o.get('untrusted'):
            out['untrusted'] += 1
            continue
        if e.get('tipStatus') == 'pending' or e.get('tip') == 'processing' or _num(o.get('pay')) is None:
            out['pending'] += 1 if e.get('tipStatus') == 'pending' or e.get('tip') == 'processing' else 0
            continue
        out['compared'] += 1
        out['card'] += o['pay']
        out['paid'] += e['amount']
        d = _cents(e['amount'] - o['pay'])
        if abs(d) > max(PAY_FLAG, PAY_FLAG_SHARE * o['pay']):
            out['flagged'] += 1
        pays.append((i + 1, e.get('startedAt') or e.get('finishedAt') or '', d))
        um = uber_minutes(e)
        tv = time_vs_card(um, o.get('cardMinutes')) if not o.get('addon') else None
        if tv:
            out[{'on time': 'onTime'}.get(tv[0], tv[0])] += 1
            gaps.append(tv[1])
        else:
            out['untimed'] += 1
        if um is not None and o.get('timedBy') == 'rig' and o.get('actualMinutes'):
            rig.append(o['actualMinutes'] - um)
    out['card'], out['paid'] = round(out['card'], 2), round(out['paid'], 2)
    out['diff'] = _cents(out['paid'] - out['card'])
    out['medianMinutes'] = round(statistics.median(gaps), 2) if gaps else None
    out['rigMinusUber'] = round(statistics.median(rig), 2) if rig else None
    out['rigN'] = len(rig)
    out['biggest'] = [{'n': n, 'start': s, 'diff': d} for n, s, d in
                      sorted((p for p in pays if abs(p[2]) > 0.005), key=lambda p: -abs(p[2]))[:BIGGEST_GAPS]]
    return out


def card_vs_actual_text(c):
    """The section's lines, or none where no trip was matched."""
    if not c or not (c['compared'] or c['pending'] or c['canceled'] or c.get('guessed')
                     or c.get('untrusted')):
        return []
    hm = lambda s: s and time.strftime('%I:%M %p', time.strptime(s, '%H:%M')).lstrip('0')
    out = ['', "Card vs actual (the cards as read against Uber's earnings screenshots; descriptive, "
               'nothing reads it):']
    if c['compared']:
        out.append('  %d order%s compared: cards $%.2f, paid $%.2f (%s$%.2f), %d past $%.2f or %d%% off its card'
                   % (c['compared'], '' if c['compared'] == 1 else 's', c['card'], c['paid'],
                      '+' if c['diff'] >= 0 else '-', abs(c['diff']), c['flagged'], PAY_FLAG,
                      round(PAY_FLAG_SHARE * 100)))
        out.append('  by Uber\'s minutes: %d faster than the card said, %d on time, %d slower%s%s'
                   % (c['faster'], c['onTime'], c['slower'],
                      '; median %s min against the card' % _signed(c['medianMinutes'])
                      if c['medianMinutes'] is not None else '',
                      '; %d with no minutes to compare' % c['untimed'] if c['untimed'] else ''))
        if c['rigN']:
            out.append("  the rig's own minutes ran a median %s against Uber's, over the %d order%s it timed"
                       % (_signed(c['rigMinusUber']), c['rigN'], '' if c['rigN'] == 1 else 's'))
        if c['biggest']:
            out.append('  widest pay gaps: ' + ', '.join(
                '#%d (%s) %s$%.2f' % (b['n'], hm(b['start']) or '?', '+' if b['diff'] >= 0 else '-',
                                      abs(b['diff'])) for b in c['biggest']))
    more = []
    if c['pending']:
        more.append('%d with a tip still processing, left out' % c['pending'])
    if c.get('guessed'):
        more.append('%d amount%s read without the decimal point, left out'
                    % (c['guessed'], '' if c['guessed'] == 1 else 's'))
    if c.get('untrusted'):
        more.append('%d whose card was not trusted at the Took (suspect or doubted), left out'
                    % c['untrusted'])
    if c['canceled']:
        more.append('%d canceled on the phone' % c['canceled'])
    if more:
        out.append('  (' + '; '.join(more) + ')')
    return out


def shift_figures(rep):
    """The night in figures (the module docstring's THE NIGHT IN FIGURES), as
    data. Dollars, seconds, miles and counts; no place, no order id.

    `card` is the summed card pay of the day's orders, over `cardN` of them:
    a card not trusted at the Took (untrusted_why), a trip Uber says was
    canceled on the phone, and an order with no pay read are left out, and
    counted. `unreliable` counts the orders IN the cards that this report
    would not time (a note saying 'unreliable:': replaced, expired, no end,
    put down too soon, never driven): their pay is in, as the order was
    taken, but one put down 113 s after its Took beside another may never
    have been delivered, so the text says how many (review, Dec 2026). Left
    in and counted, not taken out: most of them were driven (a replaced
    order's trip ran on; an expired one ended on its own clock), and taking
    them out would read low by every one that was.
    `paid` is what the app paid over the `paidN` orders an earnings
    screenshot was matched to, beside the cards and never mixed into them; an
    amount read without its decimal point is left out (`guessed`), and one
    whose tip is still processing is in at the amount before it (`tipsPending`).

    `onSeconds` is the rig's logging time off the GPS log, totals()' rig on to
    rig off with its gaps taken out: the hours on shift as the log has them.
    `grossPerHour` is the cards over those hours; `outside` counts the
    orders in the cards taken outside rig on to rig off, or with no Took to
    place them by, whose pay is in and whose time is not. `miles` is totals()' GPS
    miles (between fixes only), `freeMiles` those driven with no order held
    (held_figures), `freeShare` the one over the other. `netPerHour` is the
    cards less `costPerMile` x the GPS miles, over the hours; `netWhy` says
    why there is none. `split` is the logged time with no order held, waiting
    at stores (wait_totals), and with an order otherwise (driving, the door).

    Where the day has the rig's drive tally (`drive`, drive_figures), the
    miles, the miles with no order held and the share come from it instead
    (`milesFrom` 'drive tally', else 'GPS log'), with `stoppedWaiting` (the
    seconds stopped with no order in the car), `stoppedHeld` and `noFix`
    beside them; and with no GPS log the hours are the tally's windows
    (`hoursFrom`), the time split off its held seconds, and `outside` counts
    against its first and last window. The tally's held miles are the
    server's own note of an order in the car, so `unbounded` (an order with
    no end on record, which the log's holds cannot count) is nought there.

    DESCRIPTIVE ONLY. It is what the night did; nothing reads it, it reaches
    no verdict and no line, and no figure here is a rule (Settled: no $/mile
    rules, no floors)."""
    orders_ = rep.get('orders') or []
    t = rep.get('totals')
    held = rep.get('held') or {}
    d = rep.get('drive')
    out = {'card': 0.0, 'cardN': 0, 'unreliable': 0, 'untrusted': 0, 'canceled': 0, 'noPay': 0,
           'paid': 0.0, 'paidN': 0, 'guessed': 0, 'tipsPending': 0,
           'onSeconds': None, 'gapSeconds': None, 'grossPerHour': None,
           'miles': None, 'freeMiles': None, 'freeShare': None,
           'unbounded': 0 if d else held.get('unbounded', 0),
           'costPerMile': rep.get('costPerMile'), 'netPerHour': None, 'netWhy': None,
           'split': None, 'outside': 0,
           'hoursFrom': None, 'milesFrom': None,
           'stoppedWaiting': None, 'stoppedHeld': None, 'noFix': None}
    counted = []
    for o in orders_:
        e = o.get('paid') if isinstance(o.get('paid'), dict) else None
        if e and _num(e.get('amount')) is not None:
            if e.get('amountGuessed'):
                out['guessed'] += 1
            else:
                out['paid'] += e['amount']
                out['paidN'] += 1
                if e.get('tipStatus') == 'pending' or e.get('tip') == 'processing':
                    out['tipsPending'] += 1
        if e and e.get('status') == 'canceled':
            out['canceled'] += 1
        elif o.get('untrusted'):
            out['untrusted'] += 1
        elif _num(o.get('pay')) is None:
            out['noPay'] += 1
        else:
            out['card'] += o['pay']
            out['cardN'] += 1
            if any(isinstance(n, str) and n.startswith('unreliable:') for n in o.get('notes') or []):
                out['unreliable'] += 1
            counted.append(o.get('took'))
    out['card'], out['paid'] = round(out['card'], 2), round(out['paid'], 2)
    if not t and not d:
        out['netWhy'] = 'no GPS log for the day, so no hours on shift and no GPS miles'
        return out
    # The pay is the day's; the hours are the log's (or the tally's). An order
    # taken while it was not running (the rig off, the receiver unplugged) or
    # with no Took to place it by is in the cards and not in the hours, and
    # the $/hr reads high by it: counted, and the text says so.
    lo, hi = (t['on'], t['off']) if t else (d['first'] / 1000.0, d['last'] / 1000.0)
    out['outside'] = sum(1 for took in counted
                         if took is None or not lo <= took / 1000.0 <= hi)
    if t:
        on = t['off'] - t['on'] - t['gapSeconds']
        out['gapSeconds'] = t['gapSeconds']
        out['hoursFrom'] = 'GPS log'
    else:
        on = d['seconds']
        out['hoursFrom'] = 'drive tally'
    # The miles, and those with no order held: the rig's tally where the day
    # has one (the NucBox has nothing else), else the log's.
    if d:
        miles, held_miles = d['miles'], d['milesHeld']
        out['milesFrom'] = 'drive tally'
        out['stoppedWaiting'] = max(0.0, d['stopped'] - d['stoppedHeld'])
        out['stoppedHeld'], out['noFix'] = d['stoppedHeld'], d['noFix']
    else:
        miles, held_miles = t['miles'], held.get('miles')
        out['milesFrom'] = 'GPS log'
    out['miles'] = miles
    if held_miles is not None and miles > 0:
        out['freeMiles'] = max(0.0, miles - held_miles)
        out['freeShare'] = out['freeMiles'] / miles
    if on <= 0:
        out['netWhy'] = 'the GPS log holds no stretch of time on this day'
        return out
    out['onSeconds'] = on
    hours = on / 3600.0
    out['grossPerHour'] = out['card'] / hours if out['cardN'] else None
    if not out['cardN']:
        out['netWhy'] = 'no card pay to set against the miles'
    elif out['costPerMile'] is None:
        out['netWhy'] = 'no cost per mile on the day\'s offer rows'
    else:
        out['netPerHour'] = (out['card'] - out['costPerMile'] * miles) / hours
    held_s = min((held.get('seconds') if t else d['held']) or 0.0, on)
    wt = rep.get('waitTotals') or {}
    stores = min(wt.get('waitSeconds') or 0.0, held_s)
    out['split'] = {'free': on - held_s, 'stores': stores, 'withOrder': held_s - stores}
    return out


def _usd(v):
    """A dollar figure with its sign before the dollar sign: '-$3.20'."""
    return '%s$%.2f' % ('-' if v < 0 and round(v, 2) != 0 else '', abs(v))


def night_text(f):
    """The night in figures as lines of text: one block, at the top."""
    if not f:
        return []
    out = ['', 'The night in figures (what it paid against the hours and the miles; a description, '
               'nothing decides on it):']
    row = lambda k, v: out.append('  %-16s %s' % (k, v))             # noqa: E731
    s = lambda n: '' if n == 1 else 's'                              # noqa: E731
    left = ['%d %s' % (n, w) for n, w in ((f['untrusted'], 'whose card was not trusted at the Took'),
                                          (f['canceled'], 'canceled on the phone'),
                                          (f['noPay'], 'with no pay read')) if n]
    row('gross (cards)', '$%.2f over %d order%s%s%s'
        % (f['card'], f['cardN'], s(f['cardN']),
           '; %d of them unreliable (replaced, expired, no end, put down too soon or never '
           'driven), their pay in though one may not have been delivered' % f['unreliable']
           if f.get('unreliable') else '',
           '; left out: ' + ', '.join(left) if left else ''))
    if f['paidN'] or f['guessed']:
        row('paid (the app)', '$%.2f over the %d order%s an earnings screenshot was matched to%s%s'
            % (f['paid'], f['paidN'], s(f['paidN']),
               '; %d with a tip still processing, at the amount before it' % f['tipsPending']
               if f['tipsPending'] else '',
               '; %d amount%s read without the decimal point, left out' % (f['guessed'], s(f['guessed']))
               if f['guessed'] else ''))
    else:
        row('paid (the app)', 'no earnings screenshot matched to an order of the day')
    if f['onSeconds'] is None:
        row('hours on shift', 'none: %s, so no $/hr and no GPS net' % f['netWhy'])
        return out
    if f.get('hoursFrom') == 'drive tally':
        row('hours on shift', "%s, the drive tally's windows (the rig running with its GPS; no "
            "GPS log here)" % _hm(f['onSeconds']))
    else:
        row('hours on shift', '%s, rig on to rig off by the GPS log%s'
            % (_hm(f['onSeconds']), ', its gaps (%s) taken out' % _mins(f['gapSeconds'])
               if f['gapSeconds'] else ''))
    row('gross $/hr', '$%.2f, the cards over those hours%s'
        % (f['grossPerHour'], '; %d of the orders taken outside rig on to rig off or with no Took: '
                              'their pay is in, their time is not, so it reads high'
                              % f['outside'] if f.get('outside') else '')
        if f['grossPerHour'] is not None else 'none: no card pay')
    if f.get('milesFrom') == 'drive tally':
        miles = ("%.1f by the drive tally (the rig's own count every 5 min; miles with no usable "
                 "fix not counted)" % f['miles'])
    else:
        miles = '%.1f by the GPS log (miles in a gap in the log not counted)' % f['miles']
    if f['freeShare'] is not None:
        miles += ', %.0f%% of them (%.1f) driven with no order held' % (100.0 * f['freeShare'],
                                                                      f['freeMiles'])
        if f['unbounded']:
            miles += ' (%d order%s with no end on record not counted as held)' % (f['unbounded'],
                                                                                  s(f['unbounded']))
    row('GPS miles', miles)
    if f.get('stoppedWaiting') is not None:
        row('stopped', '%s with no order held (waiting), %s with one (stores and doors), %s with no '
            'usable fix; by the drive tally' % (_hm(f['stoppedWaiting']), _hm(f['stoppedHeld']),
                                               _hm(f['noFix'])))
    if f['netPerHour'] is not None:
        # The one figure here that goes below nothing (a short night of dead
        # miles): '-$3.20', not '$-3.20' (_usd).
        row('net $/hr', "%s after $%.2f/mi, the rig's own cost setting, on every GPS mile "
            "(miles in a gap not counted, so the cost is the least it was)"
            % (_usd(f['netPerHour']), f['costPerMile']))
    else:
        row('net $/hr', 'none: %s' % f['netWhy'])
    sp = f['split']
    row('time', '%s waiting with no order, %s at stores, %s with an order otherwise (driving and '
        'the door)' % (_hm(sp['free']), _hm(sp['stores']), _hm(sp['withOrder'])))
    return out


def _band(m):
    if m is None:
        return 'no card minutes'
    for lo, hi in BANDS:
        if m >= lo and (hi is None or m < hi):
            return '%d+ min' % lo if hi is None else '%d-%d min' % (lo, hi)
    return 'no card minutes'


def summary(rows):
    """By app and by card-minutes band, over the reliable rows: n, the median
    of actual over card minutes, and the median actual $/hr. An add-on (see
    _order) is in its app's n and $/hr, and in no actual/card ratio and no
    card-minutes band: its card minutes are an increment. `addOns` says how
    many were left out so. An order whose card was not trusted at the Took
    (untrusted_why) is in its app's n, and in no $/hr (it has none) and no
    ratio: the card's minutes are part of the reading in doubt. `untrusted`
    counts them over every order of the day."""
    good = [o for o in rows if o['reliable'] and o.get('actualMinutes')]
    out = {'reliable': len(good), 'of': len(rows), 'byApp': [], 'byBand': [],
           'addOns': sum(1 for o in good if o.get('addon')),
           'untrusted': sum(1 for o in rows if o.get('untrusted')),
           # ...of them timed by Uber's earnings screen, not the rig (uber_timing).
           'timedByUber': sum(1 for o in good if o.get('timedBy') == 'uber')}
    for key, name in (('byApp', lambda o: o['app'] or 'unknown'),
                      ('byBand', lambda o: _band(o['cardMinutes']))):
        groups = collections.OrderedDict()
        for o in good:
            if key == 'byBand' and o.get('addon'):
                continue
            groups.setdefault(name(o), []).append(o)
        order = [_band(lo) for lo, _ in BANDS] + ['no card minutes'] if key == 'byBand' \
            else sorted(groups)
        for label in order:
            if label not in groups:
                continue
            os_ = groups[label]
            ratio = [o['actualMinutes'] / o['cardMinutes'] for o in os_
                     if o['cardMinutes'] and not o.get('addon') and not o.get('untrusted')]
            rate = [o['perHour'] for o in os_ if o['perHour'] is not None]
            out[key].append({'group': label, 'n': len(os_),
                             'ratio': statistics.median(ratio) if ratio else None,
                             'perHour': statistics.median(rate) if rate else None})
    return out


def _clock(ms):
    return '' if ms is None else time.strftime('%H:%M', time.localtime(ms / 1000.0))


def _f(v, fmt):
    return '' if v is None else fmt % v


COLUMNS = ('app', 'card pay', 'card min', 'card mi', 'took', 'ended', 'how',
           'actual min', 'GPS mi', 'restaurant min', 'door min', 'with another',
           'actual $/hr', 'reliable')


def cells(o):
    # An add-on's card figures are increments, printed so: "+10", "+0.4".
    inc = '+' if o.get('addon') else ''
    return (o['app'] or '?', _f(o['pay'], '$%.2f'), _f(o['cardMinutes'], inc + '%g'),
            _f(o['cardMiles'], inc + '%g'), _clock(o['took']), _clock(o['end']), o['how'],
            _f(o.get('actualMinutes'), '%.1f'), _f(o.get('gpsMiles'), '%.1f'),
            _f(o.get('restaurantMinutes'), '%.1f'), _f(o.get('doorMinutes'), '%.1f'),
            o['alongside'], _f(o.get('perHour'), '$%.2f'), 'yes' if o['reliable'] else 'NO')


def text(rep):
    out = []
    info = rep['info']
    out.append('Shift of %s, %s to %s: %d order%s taken'
               % (rep['day'], time.strftime('%a %H:%M', time.localtime(rep['start'] / 1000)),
                  time.strftime('%a %H:%M', time.localtime(rep['end'] / 1000)),
                  len(rep['orders']), '' if len(rep['orders']) == 1 else 's'))
    if info['gpsMissing']:
        out.append('GPS: no log found; every GPS column is blank')
    else:
        refused = ', '.join('%s %d' % kv for kv in sorted(info['refused'].items()))
        out.append('GPS: %d log%s, %d positions, %d passed the gate%s%s'
                   % (info['files'], '' if info['files'] == 1 else 's', info['positions'],
                      info['passed'], ' (refused: %s)' % refused if refused else '',
                      ''.join('; not used: %d %s' % (info[k], w) for k, w in
                              (('unstamped', 'with no -uu stamp'),
                               ('beforeClock', 'stamped before the clock was set'))
                              if info[k])
                      + (('; the Pi\'s clock stepped %d time%s inside a log, and %d position%s '
                          'before a step were re-stamped by the GPS\'s own time'
                          % (info['clockSteps'], '' if info['clockSteps'] == 1 else 's',
                             info['restamped'], '' if info['restamped'] == 1 else 's'))
                         if info.get('clockSteps') else '')
                      + (('; %d log%s of other days not read'
                          % (info['otherDays'], '' if info['otherDays'] == 1 else 's'))
                         if info.get('otherDays') else '')
                      + (('; %d .jsonl read as the .gz beside it' % info['twins'])
                         if info.get('twins') else '')))
    if info['unreadable']:
        out.append('Journal: %d unreadable line%s skipped'
                   % (info['unreadable'], '' if info['unreadable'] == 1 else 's'))
    out.extend(night_text(rep.get('night') or shift_figures(rep)))
    if not info['gpsMissing']:
        out.append('')
        out.extend(totals_text(rep.get('totals'), len(rep['orders'])))
    out.extend(drive_text(rep.get('drive')))
    out.append('')
    table = [('#',) + COLUMNS] + [(str(i + 1),) + cells(o) for i, o in enumerate(rep['orders'])]
    widths = [max(len(r[c]) for r in table) for c in range(len(table[0]))]
    for r in table:
        out.append('  '.join(c.ljust(w) for c, w in zip(r, widths)).rstrip())
    notes = [(i + 1, n) for i, o in enumerate(rep['orders']) for n in o['notes']]
    if notes:
        out.append('')
        out.extend('  #%d %s' % n for n in notes)
    if rep['orders']:
        out.append('')
        out.append('Restaurant waits (minutes stopped at the store, off the GPS log: at its '
                   'GPS visit, or from the stop pattern where the pickup had none):')
        w = waits(rep['orders'])
        width = max([len(g['store']) for g in w['stores']] + [0])
        for g in w['stores']:
            how = [p for p in (('%d at a GPS visit' % g['visits']) if g['visits'] else None,
                               ('%d from the stop pattern' % g['stopWaits'])
                               if g['stopWaits'] else None) if p]
            out.append('  %s  %d wait%s (%s)  median %.1f min  worst %.1f min'
                       % (g['store'].ljust(width), g['n'], '' if g['n'] == 1 else 's',
                          ', '.join(how), g['median'], g['worst']))
        if not w['stores']:
            out.append('  none measured')
        if w['uncounted']:
            out.append('  %d wait%s with no one store to put it to (a pickup with no name, '
                       'a door or a corner)' % (w['uncounted'], '' if w['uncounted'] == 1 else 's'))
        # ...each order's pickup wait, and what it did to the card's $/hr.
        out.append("  each order's pickup wait (a stop of %d min or more after the Took, "
                   "before its door):" % (STOP_WAIT_MIN_S / 60))
        for i, o in enumerate(rep['orders']):
            out.append('    #%d %s' % (i + 1, pickup_wait_text(o)))
        wt = rep.get('waitTotals') or wait_totals(rep['orders'])
        if wt['shiftSeconds']:
            out.append('  time spent waiting at stores: %.0f min of the %s the rig was on '
                       '(%.0f%%)' % (wt['waitSeconds'] / 60.0, _hm(wt['shiftSeconds']),
                                     100.0 * wt['share']))
        else:
            out.append('  time spent waiting at stores: %.0f min (no GPS log: no shift time '
                       'to set it against)' % (wt['waitSeconds'] / 60.0))
        c = wt['cost']
        if c:
            out.append('  what waits cost, over the %d reliable order%s with a wait (a '
                       'description; nothing decides on it): cards %.0f min, actual %.0f min, '
                       '%.0f of them waiting at stores and %.0f the rest (driving and the '
                       'door); card $%.2f/hr, actual $%.2f/hr'
                       % (c['orders'], '' if c['orders'] == 1 else 's', c['cardMinutes'],
                          c['actualMinutes'], c['waitMinutes'], c['restMinutes'],
                          c['cardPerHour'], c['actualPerHour']))
        out.append('')
        out.append("Pinning (how each order's end was pinned for the GPS drop, or why not):")
        for i, o in enumerate(rep['orders']):
            out.append('  #%d %s' % (i + 1, pin_text(o.get('pin'))))
        pn = pinning(rep['orders'])
        rate = ('%d of %d order%s with a record (%d%%)'
                % (pn['pinned'], pn['recorded'], '' if pn['recorded'] == 1 else 's',
                   round(100.0 * pn['pinned'] / pn['recorded']))
                if pn['recorded'] else 'no order has a record')
        out.append('  Pinned: %s%s' % (rate, '; %d without one' % pn['unrecorded']
                                       if pn['unrecorded'] and pn['recorded'] else ''))
        out.append('')
        out.append("Records (each order's own row from the server, where it wrote one):")
        for i, o in enumerate(rep['orders']):
            out.append('  #%d %s' % (i + 1, record_text(o)))
    s = rep['summary']
    out.append('')
    out.append('Over the %d reliable order%s of %d (an order replaced, expired, put down with '
               'another too soon, pressed down too soon, driven well short of its card or with '
               'no end is left out):'
               % (s['reliable'], '' if s['reliable'] == 1 else 's', s['of']))
    if s.get('timedByUber'):
        out.append("  (%d of them timed by Uber's earnings screen, which the rig did not time: Uber's own "
                   "minutes and miles, which run a little shorter than the rig's, so those read a little "
                   "faster)" % s['timedByUber'])
    if s.get('untrusted'):
        out.append('  (%d order%s of the day whose card was not trusted at the Took (the reading '
                   'suspect or doubted): in no $/hr, no actual/card minutes ratio and no card vs '
                   'actual; the notes under the table say which)'
                   % (s['untrusted'], '' if s['untrusted'] == 1 else 's'))
    if s.get('addOns'):
        out.append('  (%d add-on%s counted by app, and left out of every actual/card minutes '
                   'ratio and of the card-minutes bands: an add-on\'s card minutes are only '
                   'what it added)' % (s['addOns'], '' if s['addOns'] == 1 else 's'))
    for key, title in (('byApp', 'by app'), ('byBand', 'by card minutes')):
        out.append('  %s' % title)
        if not s[key]:
            out.append('    nothing to summarise')
        for g in s[key]:
            out.append('    %-16s n=%-3d median actual/card minutes %-6s median actual $/hr %s'
                       % (g['group'], g['n'], _f(g['ratio'], '%.2f'),
                          _f(g['perHour'], '$%.2f')))
    out.extend(card_vs_actual_text(rep.get('cardVsActual')))
    return '\n'.join(out) + '\n'


def record_text(o):
    """One order's record as a phrase for the text's "Records" section: what
    the server knew that the table does not say — when the card came up and
    how often it was read, the verdict it was shown, the pickups and when the
    car was at them, the door, the odometer, the snaps, the orders beside it,
    what the record says it is missing. Counts, times and words only: no
    place, as the rest of the text (the module docstring)."""
    r = o.get('record')
    if not r:
        return 'rebuilt from the journal (no order record: a day before it, or none written)'
    t = r.get('times') if isinstance(r.get('times'), dict) else {}
    c = r.get('card') if isinstance(r.get('card'), dict) else {}
    d = r.get('drive') if isinstance(r.get('drive'), dict) else {}
    out = []
    shown = []
    if _num(c.get('reads')) is not None:
        shown.append('read %dx' % c['reads'])
    if _num(c.get('perHour')) is not None:
        shown.append('shown $%.2f/hr%s' % (c['perHour'], ' ' + _word(c['verdict'])
                                           if _word(c.get('verdict')) else ''))
    if _num(t.get('offered')) is not None:
        out.append('offered %s%s' % (_clock(t['offered']),
                                     ' (%s)' % ', '.join(shown) if shown else ''))
    picks = [p for p in (r.get('pickups') or []) if isinstance(p, dict)]
    if picks:
        been = [p for p in picks if p.get('visited') is True]
        part = '%d pickup%s, %d visited' % (len(picks), '' if len(picks) == 1 else 's', len(been))
        for p in been[:ORDER_PICKS_SAID]:
            bits = [_word(p.get('by')) or '?']
            if _num(p.get('arrived')) is not None:
                bits.append('from %s' % _clock(p['arrived']))
            if _num(p.get('left')) is not None:
                bits.append('left %s' % _clock(p['left']))
            if _num(p.get('miles')) is not None:
                bits.append('%.1f mi in' % p['miles'])
            part += ' (%s)' % ', '.join(bits)
        out.append(part)
    if _num(t.get('atDropoff')) is not None:
        out.append('at the door %s' % _clock(t['atDropoff']))
    if _num(t.get('ended')) is not None:
        out.append('ended %s (%s)' % (_clock(t['ended']), str(r.get('rule') or r.get('how'))[:96]))
    if _num(d.get('miles')) is not None:
        out.append('odometer %.1f mi from the %s' % (d['miles'], 'restart' if d.get('from') ==
                                                     'restart' else 'Took'))
    snaps = [s for s in (r.get('snaps') or []) if isinstance(s, str)]
    if snaps:
        out.append('%d snap%s' % (len(snaps), '' if len(snaps) == 1 else 's'))
    beside = [w for w in (r.get('with') or []) if isinstance(w, str)]
    if beside:
        out.append('carried with %d other%s' % (len(beside), '' if len(beside) == 1 else 's'))
    for m in [m for m in (r.get('missing') or []) if isinstance(m, str)][:3]:
        out.append('missing: %s' % m[:96])
    return '; '.join(out) or 'an order record with nothing in it'


# How many visited pickups a record's phrase spells out.
ORDER_PICKS_SAID = 3


CSV_COLUMNS = ('id', 'app', 'card_pay', 'card_minutes', 'card_miles', 'took', 'ended',
               'how', 'actual_minutes', 'gps_miles', 'restaurant_minutes', 'door_minutes',
               'with_another', 'actual_per_hour', 'reliable', 'notes')


def to_csv(rep):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\n')
    w.writerow(CSV_COLUMNS)
    stamp = lambda ms: '' if ms is None else time.strftime(          # noqa: E731
        '%Y-%m-%d %H:%M:%S', time.localtime(ms / 1000.0))
    for o in rep['orders']:
        w.writerow((o['id'], o['app'] or '', _f(o['pay'], '%.2f'), _f(o['cardMinutes'], '%g'),
                    _f(o['cardMiles'], '%g'), stamp(o['took']), stamp(o['end']), o['how'],
                    _f(o.get('actualMinutes'), '%.2f'), _f(o.get('gpsMiles'), '%.2f'),
                    _f(o.get('restaurantMinutes'), '%.2f'), _f(o.get('doorMinutes'), '%.2f'),
                    o['alongside'], _f(o.get('perHour'), '%.2f'),
                    'yes' if o['reliable'] else 'no', '; '.join(o['notes'])))
    return buf.getvalue()


# --- the records CSV: one row per order, for the owner's own records -----------
#
# `--csv PATH` (the owner, 7 Nov 2026: "document as much as possible about an
# order ... It is helpful for records later"). One row per order taken, with
# what a record kept for later wants: the day, the app, when it was offered,
# taken and ended and how, the card's pay, minutes and miles, the minutes it
# really took, the GPS miles driven between Took and end, the pay over those,
# and WHERE: the store, the pickup and the dropoff as the server had them.
#
# THE ONE PLACE THIS FILE PRINTS A PLACE. The text, the stdout CSV and the
# --json (which the phone's shift page shows) still print none, and the suite
# holds them to it; this file is written to a path the owner names, on the
# owner's machine, from the owner's own journal, and a record without the
# places in it is one nobody can match to a delivery a year on. An order whose
# record was written with keepPlaces off has its places blank here too.
#
# GPS MILES ARE A DRIVEN-MILES RECORD PER ORDER: the miles the GPS log has the
# car drive from Took to end (track(): steps past JITTER_M, a gap bridged in a
# straight line, so never more than was driven), or, with no log here, the
# server's own odometer off the order record (`miles_from` says which). What
# anyone does with a mileage record is theirs; this file says what was driven.
#
# The same columns, with the same names, are what the offers page's
# "Download CSV" writes from the records alone (journal.html RECORD_COLUMNS;
# the suite holds the two lists equal). There, with no GPS log and no day's
# judgement, `reliable` is blank and the miles are the odometer's.
RECORD_COLUMNS = ('date', 'app', 'offered', 'took', 'ended', 'how_ended', 'card_pay',
                  'card_minutes', 'card_miles', 'actual_minutes', 'gps_miles', 'miles_from',
                  'actual_per_hour', 'actual_per_mile', 'pickup_name', 'pickup', 'dropoff',
                  'with_another', 'reliable', 'source', 'notes',
                  # ...and what the app paid, where an earnings screenshot was
                  # matched to the order (paid_cells).
                  'paid_total', 'paid_tip', 'tip_status', 'paid_minus_card',
                  # ...and who timed it: 'rig', or 'uber' for an order the rig did
                  # not time (uber_timing).
                  'timed_by',
                  # ...and the matched trip as Uber says it, beside the card's
                  # columns and never in them (uber_cells).
                  'uber_status', 'uber_start', 'uber_finish', 'uber_minutes', 'uber_miles',
                  'uber_extras', 'time_vs_card', 'miles_vs_card',
                  # ...and which kind the matched trip was (trip_kind).
                  'trip_kind')

# The card against what happened (the owner, 13 Nov: "see if the orders were
# completed on time, faster, or any other helpful comparisons"): earnings.js
# compareOf's bands, the same numbers. DESCRIPTIVE ONLY — "faster than the
# card said", never what to take; nothing on the rig reads it.
ON_TIME_MIN, ON_TIME_SHARE = 3.0, 0.10
MILES_SAME, MILES_SAME_SHARE = 0.5, 0.10
PAY_FLAG, PAY_FLAG_SHARE = 0.5, 0.03


def _signed(v):
    return ('+' if v >= 0 else '-') + '%.2f' % abs(v)


def uber_minutes(e):
    """Uber's minutes for a completed trip (minutes + seconds / 60), else None."""
    if not e or e.get('status') == 'canceled' or _num(e.get('minutes')) is None:
        return None
    return round(e['minutes'] + (_num(e.get('seconds')) or 0) / 60.0, 2)


def time_vs_card(uber, card):
    """('faster' | 'on time' | 'slower', Uber's minutes less the card's), or None."""
    if uber is None or not card or card <= 0:
        return None
    g = round(uber - card, 2)
    tol = max(ON_TIME_MIN, ON_TIME_SHARE * card)
    return ('faster' if g < -tol else 'slower' if g > tol else 'on time', g)


def miles_vs_card(uber, card):
    if uber is None or not card or card <= 0:
        return None
    d = round(uber - card, 2)
    tol = max(MILES_SAME, MILES_SAME_SHARE * card)
    return ('shorter' if d < -tol else 'longer' if d > tol else 'as said', d)


def uber_cells(o):
    """The records CSV's Uber side for one order, strings: the matched trip's
    status, start, the finish its minutes imply, minutes, miles, the pay's
    other parts, and the card against it ("faster -4.50", "longer +1.20").
    Blank where no trip was matched. The offers page's uberCells, word for
    word."""
    e = o.get('paid')
    if not e:
        return ('',) * 8
    canceled = e.get('status') == 'canceled'
    um = uber_minutes(e)
    ui = None if canceled else _num(e.get('miles'))
    x = e.get('extras') if isinstance(e.get('extras'), dict) else {}
    extras = '; '.join('%s %.2f' % (k, x[k]) for k in sorted(x) if _num(x[k]) is not None)
    tv = time_vs_card(um, o.get('cardMinutes'))
    mv = miles_vs_card(ui, o.get('cardMiles'))
    return ('canceled' if canceled else 'completed', e.get('startedAt') or e.get('finishedAt') or '',
            e.get('finish') or '', _f(um, '%.2f'), _f(ui, '%.2f'), extras,
            '%s %s' % (tv[0], _signed(tv[1])) if tv else '', '%s %s' % (mv[0], _signed(mv[1])) if mv else '')


def _stamp(ms):
    return '' if ms is None else time.strftime('%Y-%m-%d %H:%M:%S',
                                               time.localtime(ms / 1000.0))


def record_cells(o):
    """One order as RECORD_COLUMNS' values, strings."""
    when = o['took'] if o['took'] is not None else o.get('offered')
    day = '' if when is None else driver_day(when)
    pl = o.get('places') or {}
    return (day, o['app'] or '', _stamp(o.get('offered')), _stamp(o['took']),
            _stamp(o['end'] if o['end'] is not None else o.get('expiredAt')), o['how'] or '',
            _f(o['pay'], '%.2f'), _f(o['cardMinutes'], '%g'), _f(o['cardMiles'], '%g'),
            _f(o.get('actualMinutes'), '%.2f'), _f(o.get('gpsMiles'), '%.2f'),
            o.get('milesFrom') or '', _f(o.get('perHour'), '%.2f'), _f(o.get('perMile'), '%.2f'),
            pl.get('pickupName') or '', pl.get('pickup') or '', pl.get('dropoff') or '',
            o['alongside'], 'yes' if o['reliable'] else 'no', o.get('source') or '',
            '; '.join(o['notes'] + (['places withheld: keepPlaces was off'] if pl.get('withheld')
                                    else [])
                      + ([GUESSED_NOTE] if (o.get('paid') or {}).get('amountGuessed') else []))) \
        + paid_cells(o) + (o.get('timedBy') or '',) + uber_cells(o) \
        + (trip_kind(o),)


def trip_kind(o):
    """The records CSV's trip_kind: 'ride' or 'delivery' for an order a trip
    was matched to, '' otherwise. earnings.js tripKind's rule and the offers
    page's tripKindOf, word for word: Uber's ride word; else Uber's delivery
    word; else a card of two legs or more and no shop chip is a ride. The
    split is the Money tab's rides against deliveries, descriptive only."""
    e = o.get('paid')
    if not isinstance(e, dict):
        return ''
    if e.get('ride') is True:
        return 'ride'
    if re.search(r'deliver|eats|courier', e.get('type') or '', re.I):
        return 'delivery'
    legs = _num(o.get('cardLegs'))
    return 'ride' if legs is not None and legs >= 2 and o.get('cardShop') is not True else 'delivery'


# A cell a spreadsheet would run as a formula, led with an apostrophe:
# trends.js safeCell's rule, which journal.html's "Download CSV" keeps over
# these same columns. The store, its door, the dropoff and the notes are what
# a reader made of a phone, and this file wrote them raw, so a pickup read as
# =HYPERLINK(...), a misread icon row "-" or Uber's "+ 1 order" ran in Excel
# while the page's copy of the same order did not. A plain number keeps its
# sign: paid_minus_card's -3.50 is a figure. csv.writer already quotes a \r.
_FORMULA_LEAD = re.compile(r'[=+\-@\t\r]')
_PLAIN_NUMBER = re.compile(r'[-+]?(\d+\.?\d*|\.\d+)\Z')


def safe_cell(v):
    s = '' if v is None else str(v)
    return "'" + s if _FORMULA_LEAD.match(s) and not _PLAIN_NUMBER.match(s) else s


def to_records_csv(reps):
    """The records CSV over one report or several (a range of days), as text."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\n')
    w.writerow(RECORD_COLUMNS)
    for rep in reps:
        for o in rep['orders']:
            w.writerow([safe_cell(c) for c in record_cells(o)])
    return buf.getvalue()


# --- as JSON, for the phone's shift page ----------------------------------------
#
# What the text says, as data, for shift.html (server.js GET /api/shift runs
# this with --json and passes it through). BUILT FIELD BY FIELD, never by
# dumping the report's dicts: those carry an offer's id and, through the fixes
# and the readings they were made from, nothing that may leave; a field added to
# them later must not reach the phone by default. Times are epoch ms (the
# totals' seconds multiplied up), durations seconds, distances miles. No
# address, no place, no coordinate: the same promise the text keeps, and
# tools/test_shift_report.py holds the JSON to it as it holds the text.

def _ms(s):
    return None if s is None else s * 1000.0


def _event_json(ev):
    return None if ev is None else {'at': _ms(ev['at']), 'since': _ms(ev['since'])}


def totals_json(t):
    if t is None:
        return None
    return {'on': _ms(t['on']), 'off': _ms(t['off']),
            'left': _event_json(t['left']), 'back': _event_json(t['back']),
            'stillAway': bool(t['stillAway']), 'miles': t['miles'],
            'moving': t['moving'], 'stopped': t['stopped'], 'noSpeed': t['noSpeed'],
            'gapSeconds': t['gapSeconds'],
            'gaps': [{'from': _ms(g['from']), 'to': _ms(g['to']), 'seconds': g['seconds'],
                      'apartMiles': g['apartMiles']} for g in t['gaps']],
            'stops': [{'from': _ms(s['from']), 'seconds': s['seconds'],
                       'atStart': s['atStart'], 'fromStartMiles': s['fromStartMiles'],
                       'fromOn': s['fromOn'], 'afterGap': s['afterGap'],
                       'beforeGap': s['beforeGap'], 'toOff': s['toOff']}
                      for s in t['stops']],
            'startM': START_M, 'longStopS': LONG_STOP_S, 'gapS': GAP_S,
            'stoppedMs': STOPPED_MS}


def as_json(rep):
    info = rep['info']
    pn = pinning(rep['orders'])
    return {
        'day': rep['day'], 'start': rep['start'], 'end': rep['end'],
        'gps': {'missing': bool(info['gpsMissing']), 'files': info['files'],
                'positions': info['positions'], 'passed': info['passed'],
                'refused': dict(sorted(info['refused'].items())),
                'unstamped': info['unstamped'], 'beforeClock': info['beforeClock'],
                'otherDays': info.get('otherDays', 0),
                'clockSteps': info.get('clockSteps', 0), 'restamped': info.get('restamped', 0)},
        'unreadable': info['unreadable'],
        # The night in figures (shift_figures): dollars, seconds, miles and
        # counts, built field by field there; no place and no id.
        'night': rep.get('night') or shift_figures(rep),
        # ...and the rig's drive tally by hour block (drive_figures): miles,
        # seconds and counts under an hour's name, no place.
        'drive': rep.get('drive'),
        'totals': None if info['gpsMissing'] else totals_json(rep.get('totals')),
        'orders': [{'n': i + 1, 'app': o['app'], 'pay': o['pay'],
                    'cardMinutes': o['cardMinutes'], 'cardMiles': o['cardMiles'],
                    'took': o['took'], 'end': o['end'], 'how': o['how'],
                    'actualMinutes': o.get('actualMinutes'), 'gpsMiles': o.get('gpsMiles'),
                    'restaurantMinutes': o.get('restaurantMinutes'),
                    'doorMinutes': o.get('doorMinutes'), 'alongside': o['alongside'],
                    'perHour': o.get('perHour'), 'reliable': bool(o['reliable']),
                    'addon': bool(o.get('addon')), 'finished': o.get('finished'),
                    # ...and why its card was not trusted at the Took, in the
                    # row's own words (untrusted_why), or None.
                    'untrusted': o.get('untrusted'),
                    'notes': list(o['notes']), 'pin': pin_text(o.get('pin')),
                    # ...and the order record, as the text's Records line says
                    # it (record_text: no place), and where its miles came from.
                    'source': o.get('source'), 'milesFrom': o.get('milesFrom'),
                    'record': record_text(o),
                    # ...and its pickups' waits (stop_waits): the minutes
                    # and how they were found, and NOT the store's name,
                    # which the text alone prints (the module docstring):
                    # the phone's page has held to "no place" since it was
                    # made, and a name is the first thing that would leak.
                    'pickupWaits': [{'n': w['n'], 'minutes': w['minutes'], 'from': w['from']}
                                    for w in o.get('pickupWaits') or []],
                    'pickupWait': pickup_wait_text(o, named=False)}
                   for i, o in enumerate(rep['orders'])],
        'pinning': dict(pn, rate=(round(100.0 * pn['pinned'] / pn['recorded'])
                                  if pn['recorded'] else None)),
        # The shift's time at stores and what the waits cost (wait_totals):
        # minutes and dollars, no store.
        'waits': dict(rep.get('waitTotals') or wait_totals(rep['orders']),
                      stopWaitMinS=STOP_WAIT_MIN_S),
        'summary': rep['summary'],
        # The card against Uber's earnings screenshots (card_vs_actual):
        # figures and order numbers, no place.
        'cardVsActual': rep.get('cardVsActual'),
    }


# --- what $/hr to expect (--strategy) ------------------------------------------

STRATEGY_JS = os.path.join(ROOT, 'tools', 'strategy.js')
# How long the child may take. It is a second or two over a month; a minute
# is a machine in trouble, and the report says so rather than hang.
STRATEGY_TIMEOUT_S = 60.0


def strategy_offers(rows, start, end):
    """The offer readings first seen in [start, end), as the journal holds
    them (strategy.js folds them, one per card), each with the driver's
    newest `hidden` word from a mark applied: a test card the driver hid is
    no offer here either, as it is none on the offers page."""
    hidden = {}
    for r in sorted((r for r in rows if r.get('kind') == 'mark' and r.get('id')
                     and isinstance(r.get('hidden'), bool)), key=lambda r: _num(r.get('at')) or 0):
        hidden[r['id']] = r['hidden']
    first = {}
    for r in rows:
        if r.get('kind') is None and isinstance(r.get('id'), str):
            t = _num(r.get('firstAt')) or _num(r.get('at'))
            if t is not None and (r['id'] not in first or t < first[r['id']]):
                first[r['id']] = t
    out = []
    for r in rows:
        if r.get('kind') is not None or not isinstance(r.get('id'), str):
            continue
        t = first.get(r['id'])
        if t is None or not start <= t < end:
            continue
        if hidden.get(r['id']):
            r = dict(r, hidden=True)
        out.append(r)
    return out


def strategy_orders(orders_):
    """This file's orders in strategy.js's shape. The hold runs Took to the
    order's end however it ended (an expiry's moment for an expired one); the
    minutes and miles are given only for a RELIABLE order whose card was
    trusted at the Took, so an order this report would not time, or would
    time and not rate, is not timed there either."""
    out = []
    for o in orders_:
        # An order with no Took is placed at its card's first sighting only
        # where Uber timed it (uber_timing): its trip happened, and when.
        took = o.get('took')
        if took is None and o.get('timedBy') == 'uber':
            took = o.get('offered')
        if took is None:
            # ...and one accepted on the phone with no Took and no timing:
            # no hold and no time, but an accept for Uber's acceptance rate
            # (strategy.js section 6).
            if o.get('how') == 'accepted on the phone':
                out.append({'id': o['id'], 'tookAt': None, 'how': 'phone', 'app': o.get('app'),
                            'addon': bool(o.get('addon'))})
            continue
        rec = o.get('record') or {}
        flags = rec.get('flags') if isinstance(rec.get('flags'), list) else []
        end = o['end'] if o.get('end') is not None else o.get('expiredAt')
        # CARRIED WITH ANOTHER, by either measure this file has: the drop
        # row's count, or a Took-to-end that overlaps another's with both
        # ends measured (_alongside's 'yes'). The drop row alone missed half
        # of most pairs: the order dropped last usually has carried=1 at its
        # own drop, though its clock ran over the stretch it shared, and
        # strategy.js timed it as a lone order (review, Dec 2026). strategy.js
        # timedOf reads `together` off carried >= 2, so an overlap raises the
        # count it is given to 2 as well as saying `together` by name.
        carried = o.get('carried')
        together = (carried is not None and carried >= 2) or o.get('alongside') == 'yes'
        if together and (carried is None or carried < 2):
            carried = 2
        # A card the reader did not trust at the Took (untrusted_why) goes
        # with no actual minutes and miles, so timedOf counts it unmeasured
        # and it is in none of strategy.js's actual figures: the invented $136
        # suspect reading over 11.8 min came back at about $690/hr and sat in
        # the pooled actual/card ratio, r(T), byRate and paidLines, while this
        # report's own table said it was in no $/hr (review, Dec 2026). Its
        # hold stays, for section 6 and the overlap. Not pay=None alone:
        # timedOf would take the offer row's pay in its place.
        measured = o['reliable'] and not o.get('untrusted')
        out.append({'id': o['id'], 'tookAt': took, 'endedAt': end, 'app': o.get('app'),
                    'timedBy': o.get('timedBy'),
                    'pay': o.get('pay'), 'cardMinutes': o.get('cardMinutes'),
                    'cardMiles': o.get('cardMiles'), 'addon': bool(o.get('addon')),
                    'carried': carried, 'together': bool(together),
                    'actualMinutes': o.get('actualMinutes') if measured else None,
                    'actualMiles': o.get('gpsMiles') if measured else None,
                    'clockStepped': any(isinstance(f, str) and f.startswith('the clock stepped')
                                        for f in flags)})
    return out


def gold_setting(rows):
    """The offers page's Gold card setting (server.js /api/gold): the newest
    `gold` row's goal and Uber's own figures, else None (strategy.js then
    takes 25% and no figures)."""
    best = None
    for r in rows:
        if r.get('kind') == 'gold' and _num(r.get('at')) is not None \
                and (best is None or r['at'] >= best['at']):
            best = r
    return {'goal': best.get('goal'), 'uber': best.get('uber')} if best else None


def strategy(rows, reps, node=None):
    """tools/strategy.js's answer over the days in `reps`, or {'error': why}.
    The driver's line is the newest offer row's own `target` in the window
    (the line the panel judged it on), else none."""
    start, end = reps[0]['start'], reps[-1]['end']
    offers = strategy_offers(rows, start, end)
    target = None
    for r in sorted(offers, key=lambda r: _num(r.get('at')) or 0):
        if _num(r.get('target')) is not None:
            target = r['target']
    req = {'offers': offers, 'orders': strategy_orders([o for rep in reps for o in rep['orders']]),
           'target': target, 'gold': gold_setting(rows)}
    node = node or shutil.which('node') or shutil.which('nodejs')
    if not node:
        return {'error': 'node is not on this machine, so tools/strategy.js could not be run'}
    try:
        got = subprocess.run([node, STRATEGY_JS], input=json.dumps(req, allow_nan=False).encode('utf-8'),
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             timeout=STRATEGY_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {'error': 'tools/strategy.js did not answer: %s' % str(e)[:120]}
    if got.returncode != 0:
        return {'error': 'tools/strategy.js failed: %s'
                % got.stderr.decode('utf-8', 'replace').strip()[:160]}
    try:
        return json.loads(got.stdout.decode('utf-8'))
    except ValueError:
        return {'error': 'tools/strategy.js answered with something that is not JSON'}


def strategy_text(st, first, last):
    """The compact section: strategy.js's own lines, then the curve one line
    per threshold that saw an offer."""
    span = first if first == last else '%s to %s' % (first, last)
    out = ['What $/hr to expect, %s (descriptive; nothing on the rig reads it):' % span]
    if st.get('error'):
        out.append('  not worked out: %s' % st['error'])
        return out
    out.extend('  - %s' % line for line in st.get('lines', []))
    cv = st.get('curve') or {}
    pts = [p for p in cv.get('points', []) if p.get('n')]
    if pts:
        out.append("  The curve: the panel's $/hr held out for, the offers at it seen with no order "
                   'in the car, and what it paid per hour on shift (thin: under %d offers)'
                   % st['floors']['curveOffers'])
        for p in pts:
            out.append('    $%-3d+ %5d offers  gross %-7s net %-7s%s%s'
                       % (p['T'], p['n'], _f(p.get('gross'), '$%.2f'), _f(p.get('net'), '$%.2f'),
                          '  95%% $%.2f-$%.2f' % tuple(p['ci']) if p.get('ci') else '',
                          '  thin' if p.get('thin') else ''))
    return out


def _days(first, last):
    """Every driver's day from `first` through `last`, 'YYYY-MM-DD'."""
    days = [first]
    y, mo, d = (int(x) for x in first.split('-'))
    n = 1
    while days[-1] < last and n < 3660:
        days.append(time.strftime('%Y-%m-%d', time.localtime(
            time.mktime((y, mo, d + n, 12, 0, 0, 0, 0, -1)))))
        n += 1
    return days


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--journal', required=True, help='the journal, e.g. rpi/journal.jsonl')
    ap.add_argument('--gps', help='the gpspipe log directory, e.g. ~/gpslog '
                                  '(missing or absent: the GPS columns are blank)')
    ap.add_argument('--day', required=True, help="the driver's day, YYYY-MM-DD "
                                                 '(it starts at advice.js\'s DAY_STARTS_AT)')
    # Bare, the table as CSV on stdout, as it always was (no place in it);
    # with a PATH, the records CSV written there (to_records_csv: one row per
    # order, places included, for the owner's own records).
    ap.add_argument('--csv', nargs='?', const=True, default=None, metavar='PATH',
                    help='CSV instead of text; with PATH, write the order records CSV '
                         '(one row per order, pickup and dropoff included) to PATH')
    ap.add_argument('--to', metavar='YYYY-MM-DD',
                    help='with --csv PATH or --strategy: every day from --day through this one')
    ap.add_argument('--strategy', action='store_true',
                    help='add what $/hr to expect and what holding out for a line paid '
                         '(tools/strategy.js, run with node); with --to, that section alone '
                         'over the range')
    ap.add_argument('--json', action='store_true',
                    help='JSON instead of text, for the phone\'s shift page (as_json)')
    args = ap.parse_args(argv)
    if not re.match(r'^\d{4}-\d\d-\d\d$', args.day):
        ap.error('--day must be YYYY-MM-DD')
    gps_dir = os.path.expanduser(args.gps) if args.gps else None
    if args.to and not (re.match(r'^\d{4}-\d\d-\d\d$', args.to) and args.to >= args.day):
        ap.error('--to must be YYYY-MM-DD, on or after --day')
    if args.strategy and args.csv:
        ap.error('--strategy is text or --json, not a CSV')
    if args.strategy:
        read = read_journal(args.journal)
        days = _days(args.day, args.to or args.day)
        reps = [report(args.journal, gps_dir, day, read=read) for day in days]
        st = strategy(read[0], reps)
        if args.to:
            # A range: the section alone, over every day of it.
            if args.json:
                sys.stdout.write(json.dumps({'from': days[0], 'to': days[-1], 'strategy': st},
                                            allow_nan=False) + '\n')
            else:
                sys.stdout.write('\n'.join(strategy_text(st, days[0], days[-1])) + '\n')
            return 0
        if args.json:
            sys.stdout.write(json.dumps(dict(as_json(reps[0]), strategy=st), allow_nan=False) + '\n')
        else:
            sys.stdout.write(text(reps[0]) + '\n' + '\n'.join(strategy_text(st, args.day, args.day))
                             + '\n')
        return 0
    if isinstance(args.csv, str):
        days = _days(args.day, args.to or args.day)
        reps = [report(args.journal, gps_dir, day) for day in days]
        with open(args.csv, 'w', encoding='utf-8', newline='') as fh:
            fh.write(to_records_csv(reps))
        n = sum(len(rep['orders']) for rep in reps)
        # The count and the file's name only: nothing of what is in it.
        sys.stdout.write('wrote %d order%s to %s\n' % (n, '' if n == 1 else 's', args.csv))
        return 0
    if args.to:
        ap.error('--to needs --csv PATH or --strategy')
    rep = report(args.journal, gps_dir, args.day)
    if args.json:
        sys.stdout.write(json.dumps(as_json(rep), allow_nan=False) + '\n')
    else:
        sys.stdout.write(to_csv(rep) if args.csv else text(rep))
    return 0


if __name__ == '__main__':
    sys.exit(main())
