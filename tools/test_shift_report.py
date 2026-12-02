"""What tools/shift_report.py says each order taken really took.

    python3 tools/test_shift_report.py

Every row and every position here is invented. The journal is one made-up
evening of eleven marks; the GPS log is a straight drive east along a line of
latitude nowhere near the driver, written in gpspipe's own `-w -uu` shape,
half of it gzipped the way tools/gpslog_tidy.py leaves it. The track is built
from distances, so what the report should say is known before it runs.
"""

import contextlib
import csv
import gzip
import io
import json
import math
import os
import subprocess
import re
import shutil
import sys
import tempfile
import time

os.environ['TZ'] = os.environ.get('TZ') or 'America/New_York'
time.tzset()

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import shift_report as SR                                     # noqa: E402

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


def near(name, got, want, tol):
    ok_('%s (got %r, want %r +- %r)' % (name, got, want, tol),
        got is not None and abs(got - want) <= tol)


def at(h, m, s=0, day=3):
    """Local ms on 2026-03-0<day> (EST: the clocks go forward on the 8th)."""
    return int(time.mktime((2026, 3, day, h, m, s, 0, 0, -1)) * 1000)


# --- the invented evening ---------------------------------------------------
#
#   A  uber      $12.00  30 min card  Took 18:00  visit 18:12  Drop 18:30
#   B  doordash   $9.00  20 min card  Took 18:20  GPS drop 18:45   (A in car)
#   C  uber       $8.00  15 min card  Took 19:00  replaced 19:10 by D's Took
#   D  uber      $15.00  40 min card  Took 19:10  Drop 19:40 (GPS ends 19:20)
#   E  uber       $7.00  20 min card  Took 20:00  no drop row at all
#   F  doordash  $10.00  25 min card  Took 20:15  chooser 20:40, two in the car
#   G  uber       marked taken on the offers page only; never pressed
#   H  uber       Took, then taken back from the panel (null)
#   I  uber       Took, then an old page's bare `false`: a take-back too
#   M  uber       $9.00  20 min card  Took 21:30  expired 21:55, by the row
#                 (the rig's grace shorter than the default: the row, not
#                 this report's reckoning of holdEnds, 21:30 + 40 = 22:10)
#   L  uber       Took 22:00, ended by a drop row from a newer build
#   J  uber       Took at 03:30 on the 3rd: the day before's shift
#   K  uber       $6.00  10 min card  Took 03:30 on the 4th: still the 3rd's
#                 shift, by advice.js's 4am day; Drop 03:50

PICKUP = 'Imaginary Bistro (1 Nowhere Ln)'
DROPOFF = '742 Example Ave, Faketown'
UBER = '$%.2f\n%d min (%.1f mi) total\n' + PICKUP + '\n' + DROPOFF + '\nAccept'
DASH = '$%.2f\nDeliver by 9:45 PM\n' + PICKUP + '\nAccept\nDecline\n%.1f mi'


def offer(oid, when, pay, minutes, miles, app='uber'):
    text = UBER % (pay, minutes, miles) if app == 'uber' else DASH % (pay, miles)
    return {'v': 1, 'id': oid, 'at': when, 'seq': 1, 'pay': pay, 'minutes': minutes,
            'billedMinutes': minutes, 'miles': miles, 'text': text, 'pickup': PICKUP,
            'dropoff': DROPOFF, 'lat': 12.3456, 'lon': 45.6789}


def mark(oid, when, accepted, via='panel'):
    row = {'v': 1, 'kind': 'mark', 'id': oid, 'at': when, 'accepted': accepted}
    if via is not None:
        row['via'] = via
    return row


def drop(oid, when, by=None, carried=None):
    row = {'v': 1, 'kind': 'drop', 'at': when, 'id': oid, 'seq': when, 'acceptedAt': when - 1}
    if by:
        row['by'] = by
    if carried:
        row['carried'] = carried
    return row


ROWS = [
    # A: misread a minute before, the card as taken ten seconds before, and a
    # later reading the report must not take for what was taken.
    offer('A', at(17, 59), 11.00, 30, 6.0), offer('A', at(17, 59, 50), 12.00, 30, 6.0),
    offer('A', at(18, 1), 99.00, 30, 6.0),
    mark('A', at(18, 0), True),
    {'v': 1, 'kind': 'visit', 'at': at(18, 12), 'id': 'A@%d#0' % at(17, 59, 50),
     'seq': at(18, 12), 'holdId': 'A@%d' % at(17, 59, 50), 'pickup': 0, 'by': 'gps'},
    drop('A', at(18, 30), carried=2),
    offer('B', at(18, 19, 50), 9.00, 20, 3.2, app='dd'), mark('B', at(18, 20), True),
    drop('B', at(18, 45), by='gps'),
    offer('C', at(18, 59, 50), 8.00, 15, 3.0), mark('C', at(19, 0), True),
    offer('D', at(19, 9, 50), 15.00, 40, 12.0), mark('D', at(19, 10), True),
    drop('C', at(19, 10), by='replaced'),
    drop('D', at(19, 40)),
    offer('E', at(19, 59, 50), 7.00, 20, 4.0), mark('E', at(20, 0), True),
    offer('F', at(20, 14, 50), 10.00, 25, 5.0, app='dd'), mark('F', at(20, 15), True),
    drop('F', at(20, 40), by='chooser', carried=2),
    offer('G', at(21, 0), 5.00, 12, 2.0), mark('G', at(23, 30), True, via='review'),
    offer('H', at(21, 10), 5.00, 12, 2.0), mark('H', at(21, 10, 10), True),
    mark('H', at(21, 10, 20), None),
    offer('I', at(21, 20), 5.00, 12, 2.0), mark('I', at(21, 20, 10), True, via=None),
    mark('I', at(21, 20, 20), False, via=None),
    offer('L', at(21, 59, 50), 5.00, 12, 2.0), mark('L', at(22, 0), True),
    drop('L', at(22, 20), by='teleport'),
    offer('M', at(21, 29, 50), 9.00, 20, 4.0), mark('M', at(21, 30), True),
    drop('M', at(21, 55), by='expiry'),
    offer('J', at(3, 29, 50), 5.00, 12, 2.0), mark('J', at(3, 30), True), drop('J', at(3, 45)),
    offer('K', at(3, 29, 50, day=4), 6.00, 10, 2.0), mark('K', at(3, 30, day=4), True),
    drop('K', at(3, 50, day=4)),
]

# --- the invented track -------------------------------------------------------
#
# East along 12.3456 N from 45.6789 E: invented, and checked below to appear
# nowhere in what the report prints.
LAT0, LON0 = 12.3456, 45.6789
PER_M = 1.0 / (SR.G.WGS84_A * math.cos(math.radians(LAT0)) * math.pi / 180.0)


def lon_at(metres):
    return LON0 + metres * PER_M


def track_points():
    """[(t seconds, lat, lon, eph, speed)] at one a second, and the metres driven
    between Took and Drop of A, which is what its GPS miles must come to."""
    pts = []
    pos = 0.0

    def hold(t0, t1):
        for t in range(t0, t1):
            # A parked receiver's wander, two metres either way.
            pts.append((t, LAT0, lon_at(pos + (2.0 if t % 2 else -2.0)), 8.0, 0.0))

    def drive(t0, t1, speed, skip=()):
        nonlocal pos
        for t in range(t0, t1):
            if not any(a <= t < b for a, b in skip):
                pts.append((t, LAT0, lon_at(pos), 8.0, speed))
            pos += speed

    s = lambda h, m, sec=0: at(h, m, sec) // 1000              # noqa: E731
    # Ten seconds of a lat/lon that does not move by one bit while the TPV
    # says 10 m/s: what the owner's VK-162 sent under gpsd's binary mode.
    # gps.usable() calls the fixes past FROZEN_AFTER (5 s) `frozen`, and
    # only through gps.Phone.take's bookkeeping can it know.
    for t in range(s(17, 50), s(17, 50, 10)):
        pts.append((t, LAT0, LON0, 8.0, 10.0))
    hold(s(17, 58), s(18, 0))
    drive(s(18, 0), s(18, 5), 10.0)                     # 3,000 m
    hold(s(18, 5), s(18, 11, 30))                       # the restaurant, 6.5 min
    # 9,300 m, with nothing from the receiver for 18:15-18:18: a gap of three
    # minutes the report has to bridge, in a straight line, and say so.
    drive(s(18, 11, 30), s(18, 27), 10.0, skip=[(s(18, 15), s(18, 18))])
    hold(s(18, 27), s(18, 47))                          # the door
    drive(s(18, 47), s(19, 20), 5.0)
    # One fix the gate refuses (eph 80 m, over FIX_ERR_MAX), five km north in
    # the middle of A's drive: used, it would add ten km.
    pts.append((s(18, 20), LAT0 + 0.045, lon_at(0), 80.0, 0.0))
    pts.sort()
    return pts, 3000.0 + 9300.0


def tpv(t, lat, lon, eph, speed=0.0):
    return json.dumps({'class': 'TPV', 'device': '/dev/ttyACM0', 'mode': 3,
                       'time': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(t)),
                       'lat': lat, 'lon': lon, 'eph': eph, 'speed': speed},
                      separators=(',', ':'))


def stamped(t, body):
    return '%s %.6f: %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(t)), t, body)


work = tempfile.mkdtemp()
JOURNAL = os.path.join(work, 'journal.jsonl')
with open(JOURNAL, 'w') as fh:
    for r in ROWS:
        fh.write(json.dumps(r) + '\n')
    fh.write('{"half a row\n')
GPSDIR = os.path.join(work, 'gpslog')
os.mkdir(GPSDIR)
POINTS, A_METRES = track_points()
split = at(18, 5) // 1000
with gzip.open(os.path.join(GPSDIR, '2026-03-03_1758.jsonl.gz'), 'wt') as fh:
    fh.write(stamped(POINTS[0][0], '{"class":"VERSION","release":"3.25"}'))
    for p in POINTS:
        if p[0] < split:
            fh.write(stamped(p[0], tpv(*p)))
with open(os.path.join(GPSDIR, '2026-03-03_1805.jsonl'), 'w') as fh:
    # A line from a Pi whose clock was not set yet, at a far-off place, and
    # one gpspipe wrote with no stamp: both counted, neither used.
    fh.write(stamped(12.5, tpv(12.5, LAT0 - 1.0, LON0 - 1.0, 8.0)))
    fh.write(tpv(0, LAT0 - 1.0, LON0 - 1.0, 8.0) + '\n')
    for p in POINTS:
        if p[0] >= split:
            fh.write(stamped(p[0], tpv(*p)))
            if p[0] % 5 == 0:
                fh.write(stamped(p[0], '{"class":"SKY","satellites":[]}'))


def run(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = SR.main(argv)
    return code, buf.getvalue()


rep = SR.report(JOURNAL, GPSDIR, '2026-03-03')
by = {o['id']: o for o in rep['orders']}

# --- which orders ---------------------------------------------------------------
eq('orders taken: every Took on the day, by Took, then the one never pressed',
   [o['id'] for o in rep['orders']], ['A', 'B', 'C', 'D', 'E', 'F', 'M', 'L', 'K', 'G'])
ok_('a Took taken back from the panel is not an order', 'H' not in by)
ok_("...nor one an old page took back with a bare false", 'I' not in by)
ok_("the day is the driver's: 03:30 on the 3rd is the shift before", 'J' not in by)
ok_("...and 03:30 on the 4th is still this one (advice.js's 4am)", 'K' in by)
eq('one marked taken on the offers page only has no Took', by['G']['took'], None)
eq('...and says so', by['G']['how'], 'no Took')
eq('the card is the reading on the panel at the Took, not one read after',
   by['A']['pay'], 12.00)
eq("the app is read off the card's text", (by['A']['app'], by['B']['app']),
   ('uber', 'doordash'))
eq('card minutes and miles are the card\'s own', (by['A']['cardMinutes'], by['A']['cardMiles']),
   (30, 6.0))

# --- actual minutes ---------------------------------------------------------
near('actual minutes: A, Took 18:00 to Drop 18:30', by['A']['actualMinutes'], 30.0, 1e-9)
near('actual minutes: B, Took 18:20 to the GPS drop at 18:45', by['B']['actualMinutes'], 25.0, 1e-9)
near('actual minutes: D, Took 19:10 to Drop 19:40', by['D']['actualMinutes'], 30.0, 1e-9)
near('actual minutes: F, Took 20:15 to the chooser at 20:40', by['F']['actualMinutes'], 25.0, 1e-9)
eq('how each ended', [by[k]['how'] for k in 'ABCDEF'],
   ['Drop', 'GPS drop', 'replaced', 'Drop', 'no end', 'chooser'])
near('actual $/hr is card pay over the actual hours (A: $12 over 0.5 h)',
     by['A']['perHour'], 24.0, 1e-9)

# --- unreliable ends ----------------------------------------------------------
eq('replaced or expired orders are unreliable: C replaced, E with no end',
   (by['C']['reliable'], by['E']['reliable']), (False, False))
ok_('...and each row says why',
    any('unreliable' in n for n in by['C']['notes'])
    and any('unreliable' in n for n in by['E']['notes']))
eq('...while a Drop, a GPS drop and the chooser are not',
   [by[k]['reliable'] for k in 'ABDF'], [True, True, True, True])
eq('a drop row this build does not know is unreliable, and named (L)',
   (by['L']['reliable'], by['L']['how']), (False, 'drop by teleport'))
eq('an order with no end has no actual minutes, not the card\'s clock',
   by['E']['actualMinutes'], None)

# --- an expiry row ------------------------------------------------------------
# server.js's expiredRows: an order that outlived its own clock is written
# `by: 'expiry'`, dated when the server stopped counting it.
eq('an expiry row is an end that is "expired", not "no end" (M)',
   (by['M']['how'], by['M']['reliable']), ('expired', False))
eq('...whose minutes are not measured: no actual minutes, no $/hr, no end clock',
   (by['M']['actualMinutes'], by['M']['perHour'], by['M']['end']), (None, None, None))
ok_('...and the row says it expired, and why it is not timed',
    any(n.startswith('unreliable: expired on its own clock at 21:55') for n in by['M']['notes']))
ok_('...not the note for an order with no row at all',
    not any('lost the hold' in n for n in by['M']['notes'])
    and any('lost the hold' in n for n in by['E']['notes']))
eq('...and its row bounds what rode with it: L, taken at 22:00, after the expiry '
   'at 21:55 and before 22:10',
   (by['M']['alongside'], by['L']['alongside']), ('no', 'no'))
eq('...nor is GPS measured over it', by['M']['gpsMiles'], None)
eq('replaced or expired orders are unreliable: no $/hr off a replaced order\'s 10 minutes',
   by['C']['perHour'], None)

# --- the GPS ----------------------------------------------------------------
near('GPS miles: A drove 12,300 m, Took to Drop', by['A']['gpsMiles'],
     A_METRES / 1609.344, 0.05)
ok_('miles bridged and flagged over a gap: A says one gap bridged',
    any(re.search(r'1 GPS gap over 60 s bridged in a straight line \(3\.0 min\)', n)
        for n in by['A']['notes']))
eq('only gate-passed fixes count: the eph 80 m fix is refused as rough',
   rep['info']['refused'].get('rough'), 1)
eq('a lat/lon frozen while the car moves is refused, through gps.Phone.take (4 of 10)',
   rep['info']['refused'].get('frozen'), 4)
eq('a line stamped before the clock was set is counted, not used', rep['info']['beforeClock'], 1)
eq('...and one with no -uu stamp', rep['info']['unstamped'], 1)
eq('both logs are read, the gzipped one too', rep['info']['files'], 2)
ok_('D, whose log ends 20 minutes before its Drop, says the miles miss them',
    any('no GPS fix for the last 20.0 min' in n for n in by['D']['notes']))
ok_('F, with no fix at all in its span, has no miles and says so',
    by['F']['gpsMiles'] is None
    and any('no usable GPS fix' in n for n in by['F']['notes']))
near('time at the restaurant: A stood 6.5 min before the visit row',
     by['A']['restaurantMinutes'], 6.5, 0.15)
near('time at the door: A, stopped from 18:27 to the Drop at 18:30',
     by['A']['doorMinutes'], 3.0, 0.15)
eq('no visit row, no restaurant time (D)', by['D']['restaurantMinutes'], None)
eq('a replaced order has no door time (C)', by['C']['doorMinutes'], None)

# --- carried alongside --------------------------------------------------------
eq('carried alongside: A (its drop row says two) and B (inside A)',
   (by['A']['alongside'], by['B']['alongside']), ('yes', 'yes'))
eq('...not D, taken as C was put down', by['D']['alongside'], 'no')
eq("...and F yes, on its chooser row's word (E, beside it, has no end)",
   by['F']['alongside'], 'yes')
eq("...while E is '?': F was taken inside the 40 min the server would count E",
   by['E']['alongside'], '?')

# --- the summary ------------------------------------------------------------
s = rep['summary']
eq('the summary is over the reliable rows: A, B, D, F, K of 10',
   (s['reliable'], s['of']), (5, 10))
apps = {g['group']: g for g in s['byApp']}
near('uber: median actual/card minutes over A 1.0, D 0.75, K 2.0',
     apps['uber']['ratio'], 1.0, 1e-9)
near('uber: median actual $/hr over A $24, D $30, K $18', apps['uber']['perHour'], 24.0, 1e-9)
near('doordash: median actual/card minutes over B 1.25, F 1.0', apps['doordash']['ratio'], 1.125, 1e-9)
near('doordash: median actual $/hr over B $21.60, F $24', apps['doordash']['perHour'], 22.8, 1e-9)
eq('bands in order, by the card\'s minutes',
   [(g['group'], g['n']) for g in s['byBand']],
   [('0-20 min', 1), ('20-30 min', 2), ('30-45 min', 2)])

# --- what is printed ----------------------------------------------------------
code, out = run(['--journal', JOURNAL, '--gps', GPSDIR, '--day', '2026-03-03'])
code_csv, out_csv = run(['--journal', JOURNAL, '--gps', GPSDIR, '--day', '2026-03-03', '--csv'])
eq('the CLI exits 0', (code, code_csv), (0, 0))
for name, got in (('text', out), ('CSV', out_csv)):
    bare = [w for w in ('Nowhere', 'Example Ave', 'Faketown') if w in got]
    eq('no address or coordinate in the output: no place in the %s' % name, bare, [])
    # The store's name is printed in one place, the Restaurant waits section,
    # and its bracketed street (above) never.
    _named = got.replace(got[got.index('Restaurant waits'):got.index('Pinning')], '') \
        if 'Restaurant waits' in got else got
    eq('...and the store\'s name nowhere but its Restaurant waits line in the %s' % name,
       'Bistro' in _named, False)
    coords = re.findall(r'12\.34|45\.67|11\.34|44\.67|\d+\.\d{4,}', got)
    eq('no address or coordinate in the output: no coordinate in the %s' % name, coords, [])
rows = list(csv.DictReader(io.StringIO(out_csv)))
eq('the CSV has a row per order', [r['id'] for r in rows],
   ['A', 'B', 'C', 'D', 'E', 'F', 'M', 'L', 'K', 'G'])
eq('...and marks the unreliable ones', [r['reliable'] for r in rows],
   ['yes', 'yes', 'no', 'yes', 'no', 'yes', 'no', 'no', 'yes', 'no'])
eq('...and an expiry is "expired" with no end clock in it',
   [(r['how'], r['ended'], r['actual_minutes']) for r in rows if r['id'] == 'M'],
   [('expired', '', '')])
ok_('the text summary names expired orders among those left out',
    'replaced, expired, put down with another too soon, pressed down too soon, driven well '
    'short of its card or with no end is left out' in out)
ok_('the text says the 1 unreadable journal line was skipped', '1 unreadable line skipped' in out)
summary_text = out[out.index('Over the '):]
said = re.findall(r'\b(should|recommend\w*|avoid|worth|better|prefer\w*|target|take more|skip)\b',
                  summary_text, re.I)
eq('the summary describes and recommends nothing', said, [])

# --- a missing GPS log ----------------------------------------------------------
gone = os.path.join(work, 'no-such-dir')
code, out = run(['--journal', JOURNAL, '--gps', gone, '--day', '2026-03-03'])
eq('a missing GPS log: the report still runs', code, 0)
ok_('a missing GPS log: the header says there is none', 'GPS: no log found' in out)
miss = SR.report(JOURNAL, gone, '2026-03-03')
mb = {o['id']: o for o in miss['orders']}
eq('a missing GPS log: miles blank on every row',
   [o['gpsMiles'] for o in miss['orders']], [None] * len(miss['orders']))
ok_('a missing GPS log: each timed row says so',
    all(any('no GPS log' in n for n in mb[k]['notes']) for k in 'ABCDF'))
near('...and the minutes are still measured', mb['A']['actualMinutes'], 30.0, 1e-9)
code, _ = run(['--journal', JOURNAL, '--day', '2026-03-03'])
eq('...and --gps left out is the same', code, 0)

# --- the day's own logs, and no others -------------------------------------------
# gpslog_tidy keeps KEEP_DAYS of logs, and a day's report read every one of
# them. It reads, by the names gpspipe gives them, the logs that can hold a fix
# the day's orders are measured over: those begun inside the day (or before the
# last of its orders' ends) and the newest begun before it, which may be the
# one still running across the day's start.
_lone = os.path.join(work, 'gps-neighbour')
os.mkdir(_lone)
with open(os.path.join(_lone, '2026-03-02_2300.jsonl'), 'w') as fh:
    for p in POINTS:
        fh.write(stamped(p[0], tpv(*p)))
_alone = SR.report(JOURNAL, _lone, '2026-03-03')
ok_("a log begun the evening before and running through the day is read for it "
    "(A's GPS miles)", {o['id']: o for o in _alone['orders']}['A']['gpsMiles'] is not None)
_many = os.path.join(work, 'gps-many')
shutil.copytree(_lone, _many)
for _name, _day in (('2026-03-01_1200.jsonl', 1), ('2026-03-02_0900.jsonl', 2),
                    ('2026-03-05_1000.jsonl', 5)):
    with open(os.path.join(_many, _name), 'w') as fh:
        for _k in range(10):
            _t = at(12, _k, day=_day) // 1000
            fh.write(stamped(_t, tpv(_t, LAT0, LON0, 8.0)))
_dr = SR.report(JOURNAL, _many, '2026-03-03')
eq("a day's report reads the logs that can hold its fixes and not the other days' "
   "(read, left)", (_dr['info']['files'], _dr['info']['otherDays']), (1, 3))
eq('...and its rows are what that one log gives alone',
   [SR.cells(o) for o in _dr['orders']], [SR.cells(o) for o in _alone['orders']])
ok_('...and the header says how many it left', '3 logs of other days not read' in SR.text(_dr))
eq('a log whose name gives no day is always read', SR._logs_for(
    ['gps-00.jsonl', '2026-03-05_1000.jsonl'], (at(4, 0), at(4, 0, day=4))), ['gps-00.jsonl'])
eq('...and a name with the date alone counts as the whole of that date: the day '
   'before, the day and the day after are read for a day that starts at 4am',
   SR._logs_for(['2026-03-01.jsonl', '2026-03-02.jsonl', '2026-03-03.jsonl',
                 '2026-03-04.jsonl', '2026-03-05.jsonl'], (at(4, 0), at(4, 0, day=4))),
   ['2026-03-02.jsonl', '2026-03-03.jsonl', '2026-03-04.jsonl'])

# --- an order with no Took is placed by its first reading -------------------------
# One pass over the journal now, for every such order at once. The FIRST
# reading still decides the day: N is read on the 3rd and again on the 4th.
_nj = os.path.join(work, 'journal-n.jsonl')
with open(_nj, 'w') as fh:
    for r in (offer('N', at(21, 0), 6.00, 15, 3.0), offer('N', at(21, 0, day=4), 6.00, 15, 3.0),
              mark('N', at(21, 30, day=4), True, via='review')):
        fh.write(json.dumps(r) + '\n')
eq('an order with no Took is on the day of its first reading, and not the next',
   ([o['id'] for o in SR.report(_nj, None, '2026-03-03')['orders']],
    [o['id'] for o in SR.report(_nj, None, '2026-03-04')['orders']]), (['N'], []))

# --- the shift's totals -------------------------------------------------------
#
# A second invented evening, on the 5th, built for the totals alone: on the
# same invented line of latitude, `pos` metres east of where the log begins.
#
#   17:00:00-17:11  parked at start (+-2 m of wander)
#   17:11-17:24     NOTHING: the rig off while the car drove 3,000 m away —
#                   the 16 Oct shape, which must be a gap and not a stop
#   17:24-17:34     drive east 6,000 m
#   17:34-17:50     parked, 16 min (9,000 m from start)
#   17:50-17:55     drive east 3,000 m
#   17:55-17:58     parked 3 min, and the receiver jumps 100 m and back four
#                   times at a speed of nothing: not miles, and not a stop
#                   long enough to list
#   17:58-18:08     drive east 6,000 m
#   18:08-18:14     parked (18,000 m out)
#   18:14-18:20     NOTHING: the rig rebooted where it stood
#   18:20-18:26     parked, the same place: two stops either side of a gap
#   18:26-18:56     drive west 18,000 m, back to start
#   18:56-19:10     parked at start until the log ends
T5 = lambda h, m, sec=0: at(h, m, sec, day=5) // 1000            # noqa: E731


def evening5():
    pts, pos = [], 0.0

    def hold(t0, t1, jumps=()):
        for t in range(t0, t1):
            jump = 100.0 if t in jumps else (2.0 if t % 2 else -2.0)
            pts.append((t, LAT0, lon_at(pos + jump), 8.0, 0.0))

    def drive(t0, t1, speed):
        nonlocal pos
        for t in range(t0, t1):
            pts.append((t, LAT0, lon_at(pos), 8.0, abs(speed)))
            pos += speed

    hold(T5(17, 0), T5(17, 11))
    pos = 3000.0
    drive(T5(17, 24), T5(17, 34), 10.0)
    hold(T5(17, 34), T5(17, 50))
    drive(T5(17, 50), T5(17, 55), 10.0)
    hold(T5(17, 55), T5(17, 58), jumps={T5(17, 55, 30), T5(17, 56), T5(17, 56, 30), T5(17, 57)})
    drive(T5(17, 58), T5(18, 8), 10.0)
    hold(T5(18, 8), T5(18, 14))
    hold(T5(18, 20), T5(18, 26))
    drive(T5(18, 26), T5(18, 56), -10.0)
    hold(T5(18, 56), T5(19, 10))
    return pts


DRIVEN5 = 6000.0 + 3000.0 + 6000.0 + 18000.0            # metres between fixes
GPS5 = os.path.join(work, 'gps-totals')
os.mkdir(GPS5)
_p5 = evening5()
with gzip.open(os.path.join(GPS5, '2026-03-05_1700.jsonl.gz'), 'wt') as fh:
    for p in _p5:
        if p[0] < T5(18, 15):
            fh.write(stamped(p[0], tpv(*p)))
with open(os.path.join(GPS5, '2026-03-05_1819.jsonl'), 'w') as fh:
    for p in _p5:
        if p[0] >= T5(18, 15):
            fh.write(stamped(p[0], tpv(*p)))
J5 = os.path.join(work, 'journal-5.jsonl')
with open(J5, 'w') as fh:
    for r in (offer('P', at(17, 29, 50, day=5), 8.00, 20, 4.0), mark('P', at(17, 30, day=5), True),
              drop('P', at(17, 45, day=5)),
              offer('Q', at(18, 0, day=5), 9.00, 25, 5.0), mark('Q', at(18, 1, day=5), True),
              drop('Q', at(18, 20, day=5))):
        fh.write(json.dumps(r) + '\n')

rep5 = SR.report(J5, GPS5, '2026-03-05')
t5 = rep5['totals']
eq('totals: rig on and off are the first and last usable fix',
   (t5['on'], t5['off']), (T5(17, 0), T5(19, 10) - 1))
eq('totals: the two silences over 60 s are the gaps, each from the fix before '
   'to the fix after', [(g['from'], g['to']) for g in t5['gaps']],
   [(T5(17, 11) - 1, T5(17, 24)), (T5(18, 14) - 1, T5(18, 20))])
near('...and the first came back 3,000 m (1.9 mi) from where it went quiet',
     t5['gaps'][0]['apartMiles'], 2998.0 / 1609.344, 0.01)

# The gap rule: miles, stops and minutes never cross a gap.
near('a gap counts no miles: the shift is the 33,000 m driven between fixes, '
     'not the 3,000 m across the first gap', t5['miles'], DRIVEN5 / 1609.344, 0.15)
stops5 = [(s['from'], round(s['seconds'])) for s in t5['stops']]
eq('a gap does not merge into a stop: parked, rebooted, parked is two stops, '
   'each ending or starting at the gap',
   [x for x in stops5 if T5(18, 0) <= x[0] < T5(18, 30)],
   [(T5(18, 8), 6 * 60 - 1), (T5(18, 20), 6 * 60 - 1)])
eq('...and the stop at start ends where the log went quiet, not at the first '
   'fix after the gap', stops5[0], (T5(17, 0), 11 * 60 - 1))
eq('...and says which edges the log cut',
   [[k for k in ('fromOn', 'afterGap', 'beforeGap', 'toOff') if s[k]] for s in t5['stops']],
   [['fromOn', 'beforeGap'], [], ['beforeGap'], ['afterGap'], ['toOff']])
near('a gap is neither moving nor stopped: 55 min moving', t5['moving'] / 60.0, 55.0, 0.05)
near('a gap is neither moving nor stopped: 56 min stopped (parked, less the '
     'second before each gap)', t5['stopped'] / 60.0, 56.0 - 3 / 60.0, 0.05)
near('...and the 19 min of gaps are counted apart', t5['gapSeconds'] / 60.0, 19.0 + 2 / 60.0, 0.01)
eq('...and the three add up to the time the rig was on',
   round(t5['moving'] + t5['stopped'] + t5['gapSeconds'] + t5['noSpeed']),
   t5['off'] - t5['on'])

# A departure after a gap.
eq('a departure after a gap is the first fix after it', t5['left']['at'], T5(17, 24))
eq('...and says from when it may have been', t5['left']['since'], T5(17, 11) - 1)
# Back within START_M of the first fix (2 m west of 0): driving west at 10 m/s
# from 18,000 m, the first fix at 148 m or less is 1,786 s after 18:26.
eq('back at start: the first fix within START_M on the way in', t5['back']['at'],
   T5(18, 26) + 1786)
eq('...with no gap before it, so no "may have been"', t5['back']['since'], None)

# Parked jitter is not miles.
eq('a stop under 4 min is not listed (17:55, 3 min)',
   [x for x in stops5 if T5(17, 50) <= x[0] < T5(17, 58)], [])
eq('stops of 4 min or more, by time', [x[0] for x in stops5],
   [T5(17, 0), T5(17, 34), T5(18, 8), T5(18, 20), T5(18, 56)])
eq('...and their distance from start, never a position',
   [('start' if s['atStart'] else round(s['fromStartMiles'], 1)) for s in t5['stops']],
   ['start', 5.6, 11.2, 11.2, 'start'])

_jit = [(float(t), LAT0, lon_at(2.0 if t % 2 else -2.0), 0.0) for t in range(0, 1800)]
eq('jitter while parked is not miles: half an hour of +-2 m wander is 0.0 mi',
   SR.run_metres(_jit), 0.0)
# ...and the same with no speed on the fixes, or a speed reading noise of 1.5
# m/s, which the parked rule cannot see: JITTER_M is what holds it then.
eq('...nor with no speed to say it was parked',
   SR.run_metres([(f[0], f[1], f[2], None) for f in _jit]), 0.0)
eq('...nor with a speed that reads noise', SR.run_metres([(f[0], f[1], f[2], 1.5) for f in _jit]),
   0.0)
_jump = [(float(t), LAT0, lon_at(100.0 if t % 60 == 30 else 0.0), 0.0) for t in range(0, 600)]
eq('...nor a parked receiver jumping 100 m and back at a speed of nothing',
   SR.run_metres(_jump), 0.0)
_go = [(float(t), LAT0, lon_at(10.0 * t), 10.0) for t in range(0, 101)]
# ...short by at most the last step under JITTER_M, which the gate cannot vouch for.
near('...while a car driven 1,000 m at 10 m/s is 1,000 m', SR.run_metres(_go), 1000.0,
     SR.JITTER_M)
_nospeed = [(f[0], f[1], f[2], None) for f in _go]
near('...and one whose fixes give no speed is not said to be parked',
     SR.run_metres(_nospeed), 1000.0, SR.JITTER_M)

# Departures without a gap, never leaving, and not coming back.
_out = ([(float(t), LAT0, lon_at(0.0), 0.0) for t in range(0, 600)]
        + [(600.0 + t, LAT0, lon_at(5.0 + 10.0 * t), 10.0) for t in range(1, 601)])
_to = SR.totals(_out, 0, 10 ** 6)
eq('a departure with no gap is the first fix beyond START_M, and has no "since"',
   (_to['left']['at'], _to['left']['since']), (615.0, None))
eq('...and a car still away at the last fix is not back', (_to['back'], _to['stillAway']),
   (None, True))
_lap = ([(float(t), LAT0, lon_at(0.0), 0.0) for t in range(0, 300)]
        + [(300.0 + t, LAT0, lon_at(10.0 * t), 10.0) for t in range(1, 31)]
        + [(330.0 + t, LAT0, lon_at(300.0 - 10.0 * t), 10.0) for t in range(1, 31)]
        + [(360.0 + t, LAT0, lon_at(0.0), 0.0) for t in range(1, 300)])
eq('a minute out and back (a car park, a lap of the block) is not leaving',
   SR.totals(_lap, 0, 10 ** 6)['left'], None)
_twice = ([(float(t), LAT0, lon_at(0.0), 0.0) for t in range(0, 600)]
          + [(600.0 + t, LAT0, lon_at(1000.0), 0.0) for t in range(0, 600)]
          + [(1200.0 + t, LAT0, lon_at(0.0), 0.0) for t in range(0, 600)]
          + [(1800.0 + t, LAT0, lon_at(1000.0), 0.0) for t in range(0, 600)]
          + [(2400.0 + t, LAT0, lon_at(0.0), 0.0) for t in range(0, 600)])
_tw = SR.totals(_twice, 0, 10 ** 6)
eq('out and back twice: left at the first leaving, back at the last return',
   (_tw['left']['at'], _tw['back']['at'], _tw['stillAway']), (600.0, 2400.0, False))
eq('no fix on the day: no totals', SR.totals(_out, 10 ** 6, 2 * 10 ** 6), None)

# What is printed.
code5, out5 = run(['--journal', J5, '--gps', GPS5, '--day', '2026-03-05'])
eq('the totals CLI exits 0', code5, 0)
tot_text = out5[out5.index('Shift totals'):out5.index('\n#  app')]
ok_('the totals are printed above the per-order table', out5.index('Shift totals') < out5.index('#  app'))
for _want in ('rig on          17:00', 'rig off         19:09',
              'left start      17:24, the first fix after a gap in the log: it may have been '
              'any time from 17:10',
              'back at start   18:55', 'miles driven    20.5, between fixes only: the 2 gaps '
              'below not counted',
              'moving          55 min', 'stopped         56 min', 'in gaps         19 min, '
              'counted as neither', 'miles driven in a gap are not counted',
              '17:10-17:24   13.0 min, the car 1.9 mi', '17:34   16.0 min  5.6 mi from start',
              '18:08    6.0 min  11.2 mi from start, then the log went quiet',
              '18:20    6.0 min  11.2 mi from start, after a gap in the log',
              '17:00   11.0 min  at start, from rig on, then the log went quiet',
              'orders taken    2'):
    ok_('the totals say %r' % _want, _want in tot_text)
for name, got, shape in (
        ('totals', tot_text, r'12\.34|45\.67|\d+\.\d{2,}'),
        ('whole report on the 5th', out5, r'12\.34|45\.67|11\.34|44\.67|\d+\.\d{4,}')):
    eq('no address or coordinate in the output: nothing shaped like a lat/lon in the %s'
       % name, re.findall(shape, got), [])
ok_('...and every number in the totals is a clock, whole minutes or one decimal',
    all(re.fullmatch(r'\d{1,4}(?:\.\d)?', n) for n in re.findall(r'[\d.]*\d', tot_text)))
said = re.findall(r'\b(should|recommend\w*|avoid|worth|better|prefer\w*|target|take more|skip)\b',
                  tot_text, re.I)
eq('the totals describe and recommend nothing', said, [])
ok_('the CSV stays one row per order, with no totals in it',
    run(['--journal', J5, '--gps', GPS5, '--day', '2026-03-05', '--csv'])[1].count('\n') == 3)
_out3 = run(['--journal', JOURNAL, '--gps', GPSDIR, '--day', '2026-03-03'])[1]
ok_("the first evening's report prints its totals too, with its gap",
    'Shift totals' in _out3 and '18:14-18:18' in _out3)
ok_('a day with logs but no fix on it says so',
    'Shift totals: no usable GPS fix on this day'
    in run(['--journal', J5, '--gps', GPS5, '--day', '2026-03-07'])[1])

# --- the offers page's ✓ that put the order in the car (19 Oct 2026) ------------
#
# server.js offersTickHolds: a ✓ there on a recent card is a Took, and its mark
# row says `inCar: true`. One without it is a label, as before.
_ot = {o['id']: o for o in SR.orders([
    offer('P', at(18, 0), 11.0, 30, 4.0), offer('Q', at(18, 5), 8.0, 20, 3.0),
    dict(mark('P', at(18, 2), True, via='offers'), inCar=True),
    mark('Q', at(18, 30), True, via='offers'),
    drop('P', at(18, 40))])}
eq('[offers tick] a ✓ on the offers page that held the order is its Took, and ends at Drop',
   (_ot['P']['took'], _ot['P']['how'], _ot['P']['end']), (at(18, 2), 'Drop', at(18, 40)))
eq('[offers tick] ...one that only recorded is still no Took', _ot['Q']['how'], 'no Took')
_ot2 = {o['id']: o for o in SR.orders([
    offer('R', at(18, 0), 11.0, 30, 4.0),
    dict(mark('R', at(18, 2), True, via='review'), inCar=True)])}
eq('[offers tick] ...and `inCar` on a mark from anywhere but the offers page is no Took',
   _ot2['R']['how'], 'no Took')

# --- how each order's end was pinned (21 Oct 2026) ----------------------------
#
# server.js pinOutcome: every drop row says, in words, how the order's end was
# pinned for the GPS drop or why not, and how many of its pickups were pinned.
# The rate is the orders pinned at all over the orders whose row says.
def pinned_drop(oid, when, by, end, pickups, **kw):
    return dict(drop(oid, when, by=by, **kw), end=end, pickups=pickups)


_pj = os.path.join(work, 'pin.jsonl')
with open(_pj, 'w') as fh:
    for r in [
        offer('P1', at(18, 0), 11.0, 30, 4.0), mark('P1', at(18, 1), True),
        pinned_drop('P1', at(18, 30), 'gps', {'by': 'server', 'why': None, 'asked': 'door'},
                    {'pinned': 1, 'why': None}),
        offer('P2', at(18, 40), 8.0, 20, 3.0), mark('P2', at(18, 41), True),
        pinned_drop('P2', at(19, 0), None,
                    {'by': None, 'why': 'no house number', 'asked': 'door'},
                    {'pinned': 0, 'why': 'no house number'}),
        offer('P3', at(19, 10), 9.0, 25, 5.0), mark('P3', at(19, 11), True),
        pinned_drop('P3', at(19, 20), 'replaced',
                    {'by': 'place', 'why': 'door next to the pickup', 'asked': 'door'},
                    {'pinned': 1, 'why': None}),
        offer('P4', at(19, 30), 7.0, 20, 3.0), mark('P4', at(19, 31), True),
        drop('P4', at(19, 50)),
        offer('P5', at(20, 0), 7.0, 20, 3.0), mark('P5', at(20, 1), True),
        pinned_drop('P5', at(20, 20), None,
                    {'by': 'x' * 80, 'why': None, 'asked': None}, 'not a dict'),
    ]:
        fh.write(json.dumps(r) + '\n')
_prep = SR.report(_pj, None, '2026-03-03')
_pby = {o['id']: o['pin'] for o in _prep['orders']}
eq('[pinning] a drop row\'s end and pickups are read off it, as words',
   _pby['P1'], {'by': 'server', 'why': None, 'asked': 'door', 'pickups': 1,
                'pickupsWhy': None})
eq('[pinning] ...an end not pinned keeps its reason', (_pby['P2']['by'], _pby['P2']['why']),
   (None, 'no house number'))
eq('[pinning] ...a replaced order\'s row says too', _pby['P3']['by'], 'place')
eq('[pinning] ...a row from before the field says nothing', _pby['P4'], None)
eq('[pinning] ...a newer build\'s long word is cut, and pickups not a dict are unknown',
   (len(_pby['P5']['by']), _pby['P5']['pickups']), (SR.WORD_MAX, None))
# ...but never one server.js writes: the door found past a 60 mi disc's reach,
# two figures of miles (endWhyOf, map-view.js refusalWords), is the longest.
eq('[pinning] ...and the longest word server.js writes is kept whole',
   SR._word('door found 61.2 mi out, past the reach'), 'door found 61.2 mi out, past the reach')
eq('[pinning] the rate: ends pinned over the orders whose row says',
   SR.pinning(_prep['orders']), {'recorded': 4, 'pinned': 3, 'unrecorded': 1})
_ptext = SR.text(_prep)
_psec = _ptext[_ptext.index('Pinning'):_ptext.index('Over the ')]
ok_('[pinning] the text prints a Pinning section, one line per order (%r)' % _psec,
    '#1 end pinned by server (asked: door); pickups 1 pinned' in _psec
    and '#2 end not pinned: no house number (asked: door); pickups 0 pinned: no house number'
    in _psec
    and '#3 end pinned by place, not armed: door next to the pickup' in _psec
    and '#4 no record' in _psec)
ok_('[pinning] ...and the shift\'s pinned rate',
    'Pinned: 3 of 4 orders with a record (75%); 1 without one' in _psec)
eq('[pinning] a shift with no order prints no Pinning section',
   'Pinning' in SR.text(SR.report(_pj, None, '2026-03-05')), False)

# --- restaurant waits (22 Oct 2026) -------------------------------------------
#
# By store, over the day's orders whose pickup the GPS visited once: how many
# and the median of their restaurant minutes. Names only. The evening's A is
# the one: 'Imaginary Bistro (1 Nowhere Ln)', 6.5 min before its GPS visit.
_wtext = SR.text(rep)
_wsec = _wtext[_wtext.index('Restaurant waits'):_wtext.index('Pinning')]
ok_('[waits] the text prints a Restaurant waits section: A\'s store, one wait at its GPS visit, '
    'its minutes and the worst (%r)' % _wsec,
    re.search(r'\n  Imaginary Bistro  1 wait \(1 at a GPS visit\)  median 6\.[4-6] min  '
              r'worst 6\.[4-6] min\n', _wsec))
eq('[waits] the store is the card\'s pickup less its bracketed street; a door, a corner and '
   'no text are no store; the planner\'s icon letters go',
   [SR.store_name(t) for t in ('Imaginary Bistro (1 Nowhere Ln)', 'Larkspur Tacos (113 Quil',
                               '1981 Vosk Pkwy NW, Tellmoor', 'Elm St & Oak Ave, Faketown',
                               None, '', 'oe Larkspur Tacos')],
   ['Imaginary Bistro', 'Larkspur Tacos', None, None, None, None, 'Larkspur Tacos'])
# The corner test was ' & ': DoorDash's corner cut at its comma ("... NW &,
# Town") went past it, and an UberX ride's pickup, the rider's street, passed
# whole. Both were printed as stores. Invented streets and stores; the last
# three are the cost and what the cost is not.
_STORE_PROBES = ('Wren Hollow Cir NW &, Faketown', 'Jamboreeton Blvd, Faketown',
                 'Kestrel Pkwy W', 'Old Mill Rd. NE, Faketown', 'Ash&Oak Grill',
                 'Market Square, Faketown', 'Larkspur Tacos', 'Gateway Center, Faketown',
                 'Loop', 'Imaginary Bistro (1 Nowhere Ln)', 'oe Wren Noodle Bar')
eq('[waits] a corner cut at its comma, a rider\'s street (a type, a quadrant after it) and any '
   '"&" are no store; "Market Square" is the cost, "Gateway Center" keeps its name',
   [SR.store_name(t) for t in _STORE_PROBES],
   [None, None, None, None, None, None, 'Larkspur Tacos', 'Gateway Center, Faketown', 'Loop',
    'Imaginary Bistro', 'Wren Noodle Bar'])
# ...and server.js storeNameSaid says the same stores: its own text, run in
# node beside the assemble.js and map-view.js it calls, over the same names,
# and the street list it asks is offer_parser's word for word.
with open(os.path.join(ROOT, 'server.js'), encoding='utf-8') as fh:
    _srvjs = fh.read()
_snsrc = re.search(r'\nvar STORE_STREET_HEAD = [\s\S]*?\nfunction storeNameSaid\(t\) \{[\s\S]*?\n\}\n',
                   _srvjs)
_snrun = subprocess.run(
    ['node', '-e', 'var Assemble = require(process.argv[1]), MV = require(process.argv[2]);\n'
     + (_snsrc.group(0) if _snsrc else '') + '\nprocess.stdout.write(JSON.stringify({names: '
     'JSON.parse(process.argv[3]).map(storeNameSaid), list: Assemble.STREET_SUFFIX.source}));',
     os.path.join(ROOT, 'assemble.js'), os.path.join(ROOT, 'map-view.js'),
     json.dumps(_STORE_PROBES)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
_snout = json.loads(_snrun.stdout or b'{}') if _snrun.returncode == 0 else {}
eq('[waits] ...and server.js storeNameSaid names the same stores (%s)' % _snrun.stderr[-200:],
   _snout.get('names'), [SR.store_name(t) for t in _STORE_PROBES])
import offer_parser as _OP                                    # noqa: E402
eq('[waits] ...by the one street list: assemble.js STREET_SUFFIX is offer_parser\'s',
   _snout.get('list'), '^(?:%s)$' % _OP.STREET_SUFFIX)
# The owner's 29 Oct shift: a pickup returned as the card's store line and the
# whole line under it, the trip's address, run together ("<Store> <n> <Street>
# Pkwy W, <Town>"), printed and grouped by that. unglued takes the address
# off where the card's text shows the two lines; names and places invented.
_GLUE = 'xs Larkspur Tacos\n4821 Kestrel Pkwy W, Faketown\n$8.12'
eq('[waits] a pickup that is a card line and the whole next line, an address, is the store '
   'line alone — however much of the address the parser kept',
   [SR.store_name(SR.unglued(p, [_GLUE])) for p in
    ('Larkspur Tacos 4821 Kestrel Pkwy W, Faketown', 'Larkspur Tacos 4821 Kestrel Pkwy W, Fak')],
   ['Larkspur Tacos', 'Larkspur Tacos'])
eq('[waits] ...but not with no text to show it, nor a bracketed street ("Rd)" is no store), '
   'nor a name wrapped onto a line ("Center, Faketown"), nor a door, nor another line under it',
   [SR.unglued('Larkspur Tacos 4821 Kestrel Pkwy W, Faketown', [None, '']),
    SR.unglued('Wren Noodles (12 Oak Rd) 4821 Kestrel Pkwy W, Faketown',
               ['Wren Noodles (12 Oak\nRd) 4821 Kestrel Pkwy W, Faketown']),
    SR.unglued('Gateway Center, Faketown', ['Gateway\nCenter, Faketown']),
    SR.unglued('12 Oak Rd 4821 Kestrel Pkwy W, Faketown',
               ['12 Oak Rd\n4821 Kestrel Pkwy W, Faketown']),
    SR.unglued('Larkspur Tacos Grill, Faketown', [_GLUE])],
   ['Larkspur Tacos 4821 Kestrel Pkwy W, Faketown',
    'Wren Noodles (12 Oak Rd) 4821 Kestrel Pkwy W, Faketown', 'Gateway Center, Faketown',
    '12 Oak Rd 4821 Kestrel Pkwy W, Faketown', 'Larkspur Tacos Grill, Faketown'])


def _wo(store, minutes, by=('gps',)):
    return {'store': store, 'restaurantMinutes': minutes, 'visitsBy': list(by)}


_wr = SR.waits([_wo('Larkspur Tacos', 4.0), _wo('LARKSPUR TACOS', 2.0),
                _wo('Larkspur Tacos', 9.0), _wo('Wren Street Noodles', 3.5),
                _wo('Wren Street Noodles', None),
                _wo('Example Grill', 5.0, by=('planner',)),
                _wo('Example Grill', 5.0, by=('gps', 'gps')), _wo(None, 6.0)])
eq('[waits] one store however its name is cased, by name, with its visits and median; '
   'an order with no minutes is no visit',
   [(g['store'], g['visits'], g['median']) for g in _wr['stores']],
   [('Larkspur Tacos', 3, 4.0), ('Wren Street Noodles', 1, 3.5)])
eq('[waits] ...a planner\'s visit, two visits and no name are not put to a store, and counted',
   _wr['uncounted'], 3)
_wnone = SR.text(dict(rep, orders=[dict(by['D'])]))
ok_('[waits] a shift with nothing measured says so',
    'Restaurant waits' in _wnone and '  none measured\n' in _wnone)

# --- a Drop taken back by ↶ Undo (22 Oct 2026) ---------------------------------
#
# server.js /api/drop-undo writes {kind: 'undo', undoes: 'drop', id, dropAt,
# holdId}: the drop row with that id and `at` did not happen, and the order's
# end is its next drop row.
def undo(oid, when, drop_at):
    return {'v': 1, 'kind': 'undo', 'at': when, 'id': oid, 'seq': when, 'undoes': 'drop',
            'dropAt': drop_at, 'holdId': '%s@%d' % (oid, drop_at - 1)}


_ur = [offer('U1', at(18, 0), 11.0, 30, 4.0), mark('U1', at(18, 1), True),
       drop('U1', at(18, 10)), undo('U1', at(18, 10, 4), at(18, 10)),
       drop('U1', at(18, 35), by='gps'),
       offer('U2', at(19, 0), 8.0, 20, 3.0), mark('U2', at(19, 1), True),
       drop('U2', at(19, 10), by='chooser', carried=2), undo('U2', at(19, 10, 3), at(19, 10)),
       offer('U3', at(20, 0), 8.0, 20, 3.0), mark('U3', at(20, 1), True),
       drop('U3', at(20, 10)), undo('U3', at(20, 10, 3), at(20, 9)),
       offer('U4', at(21, 0), 8.0, 20, 3.0), mark('U4', at(21, 1), True),
       drop('U4', at(21, 10)), dict(undo('U4', at(21, 10, 3), at(21, 10)), undoes='mark')]
_uo = {o['id']: o for o in SR.orders(_ur)}
eq('[undo] a Drop taken back did not happen: the order ends at its next drop row',
   (_uo['U1']['how'], _uo['U1']['end'], _uo['U1']['actualMinutes']), ('GPS drop', at(18, 35), 34.0))
eq('[undo] ...and one taken back with no later row has no end on record, unreliable',
   (_uo['U2']['how'], _uo['U2']['end'], _uo['U2']['reliable'], _uo['U2']['carried']),
   ('no end', None, False, None))
eq('[undo] ...an undo row names its drop by id AND the drop\'s own time: another time is '
   'not that drop', (_uo['U3']['how'], _uo['U3']['end']), ('Drop', at(20, 10)))
eq('[undo] ...and an undo of anything but a drop takes no drop back',
   (_uo['U4']['how'], _uo['U4']['end']), ('Drop', at(21, 10)))

# --- a Drop the GPS went on to finish (29 Oct 2026) ------------------------------
#
# The owner: "let me drop it so the computing is treated normally but track the
# GPS points". server.js finishWatch writes {kind: 'finished', id, holdId, at,
# how, dropAt}: the press `dropAt` names ends at `at`, timed and reliable.
def finished(oid, when, drop_at, how):
    return {'v': 1, 'kind': 'finished', 'at': when, 'id': oid, 'seq': when,
            'holdId': '%s@%d' % (oid, drop_at - 1), 'how': how, 'dropAt': drop_at}


_fr = [offer('F1', at(18, 0), 11.0, 30, 4.0), mark('F1', at(18, 1), True),
       drop('F1', at(18, 6)), finished('F1', at(18, 29), at(18, 6), 'door'),
       offer('F2', at(19, 0), 8.0, 20, 3.0), mark('F2', at(19, 1), True),
       drop('F2', at(19, 3), by='chooser', carried=2), finished('F2', at(19, 19), at(19, 3), 'stop'),
       offer('F3', at(20, 0), 8.0, 20, 3.0), mark('F3', at(20, 1), True),
       drop('F3', at(20, 4)), finished('F3', at(20, 18), at(20, 3), 'area'),
       offer('F4', at(21, 0), 8.0, 20, 3.0), mark('F4', at(21, 1), True),
       drop('F4', at(21, 4), by='gps'), finished('F4', at(21, 18), at(21, 4), 'door')]
_fo = {o['id']: o for o in SR.orders(_fr)}
eq('[finished] a Drop the GPS finished at the door ends there: timed from it, reliable',
   (_fo['F1']['how'], _fo['F1']['end'], _fo['F1']['actualMinutes'], _fo['F1']['reliable'],
    _fo['F1']['finished'], _fo['F1']['pressedAt']),
   ("Drop -> GPS 'door'", at(18, 29), 28.0, True, 'door', at(18, 6)))
eq('[finished] ...a chooser press finished at the first stop says so, and that it is the weakest',
   (_fo['F2']['how'], _fo['F2']['actualMinutes'], _fo['F2']['reliable'],
    any('weakest' in n for n in _fo['F2']['notes'])),
   ("chooser -> GPS 'stop'", 18.0, True, True))
eq('[finished] ...a finished row naming another press is not this press\'s',
   (_fo['F3']['how'], _fo['F3']['end'], _fo['F3']['finished']), ('Drop', at(20, 4), None))
eq('[finished] ...and only a press is finished: a GPS drop keeps its own end',
   (_fo['F4']['how'], _fo['F4']['end']), ('GPS drop', at(21, 4)))
_fu = {o['id']: o for o in SR.orders(_fr[:4] + [undo('F1', at(18, 6, 4), at(18, 6))])}
eq('[finished] ...a Drop taken back has no press to finish (the server writes none; '
   'a stray row reads as nothing)', (_fu['F1']['how'], _fu['F1']['end']), ('no end', None))

# --- put down with another, and too soon (the 26 Oct shift's #8) ------------------
#
# One chooser press puts two orders down at the same `at`. An order put down so
# within TOGETHER_S of another's end, in under TOO_SOON of its card's minutes,
# is not timed; one carried the whole way beside the other (an add-on) is.
# Times and figures shaped like the 26 Oct evening; every row invented.
_tj = os.path.join(work, 'together.jsonl')
with open(_tj, 'w') as fh:
    for r in [
        # #1 and #2: an order and its add-on ("+10 min"), one press at 19:40:43.
        offer('W1', at(19, 8, 50), 17.0, 36, 11.9), mark('W1', at(19, 8, 59), True),
        offer('W2', at(19, 13, 30), 8.5, 10, 0.4), mark('W2', at(19, 13, 41), True),
        drop('W1', at(19, 40, 43), by='chooser', carried=2),
        drop('W2', at(19, 40, 43), by='chooser', carried=2),
        # #3 and #4: an order 46 min in, and one taken 113 s before the press.
        offer('T1', at(20, 37, 50), 15.0, 29, 9.3), mark('T1', at(20, 38, 2), True),
        offer('T2', at(21, 22, 20), 13.0, 20, 6.6), mark('T2', at(21, 22, 28), True),
        drop('T1', at(21, 24, 21), by='chooser', carried=2),
        drop('T2', at(21, 24, 21), by='chooser', carried=2),
        # #5: a Drop two minutes after its Took with nothing else put down.
        offer('T5', at(21, 59, 50), 9.0, 20, 4.0), mark('T5', at(22, 0), True),
        drop('T5', at(22, 2)),
        # #6 and #7: two Drops 61 s apart, the second three minutes in.
        offer('T6', at(22, 29, 50), 12.0, 30, 6.0), mark('T6', at(22, 30), True),
        offer('T7', at(23, 7, 50), 9.0, 20, 4.0), mark('T7', at(23, 8), True),
        drop('T6', at(23, 10)), drop('T7', at(23, 11, 1)),
        # #8 and #9: a GPS drop a minute in, beside a Drop: the GPS saw it leave.
        offer('T8', at(23, 19, 50), 12.0, 30, 6.0), mark('T8', at(23, 20), True),
        offer('T9', at(23, 49, 50), 9.0, 20, 4.0), mark('T9', at(23, 50), True),
        drop('T8', at(23, 51)), drop('T9', at(23, 51, 10), by='gps'),
        # #10 and #11: one replaced by the next Took, which is Dropped 30 s
        # later: a Took is no press that put anything down.
        offer('R1', at(1, 59, 50, day=4), 12.0, 30, 6.0), mark('R1', at(2, 0, day=4), True),
        offer('R2', at(2, 4, 50, day=4), 9.0, 20, 4.0), mark('R2', at(2, 5, day=4), True),
        drop('R1', at(2, 5, day=4), by='replaced'), drop('R2', at(2, 5, 30, day=4)),
    ]:
        fh.write(json.dumps(r) + '\n')
_trep = SR.report(_tj, None, '2026-03-03')
_tby = {o['id']: o for o in _trep['orders']}
eq('[together] (the premise: the orders in Took order)',
   [o['id'] for o in _trep['orders']],
   ['W1', 'W2', 'T1', 'T2', 'T5', 'T6', 'T7', 'T8', 'T9', 'R1', 'R2'])
eq('[together] an order put down in the same press as another, 1.9 min into a 20 min card, '
   'is unreliable: no $/hr, no door minutes',
   (_tby['T2']['reliable'], _tby['T2']['perHour'], _tby['T2']['doorMinutes']),
   (False, None, None))
eq('[together] ...and its row names the other order by number and says how soon',
   [n for n in _tby['T2']['notes'] if 'put down with' in n],
   ["unreliable: put down with #3 within 113 s of its Took; 1.9 min against the card's 20 "
    "is that order's Drop, not this one's delivery"])
eq('[together] ...while the order whose press it was stays reliable',
   (_tby['T1']['reliable'], round(_tby['T1']['actualMinutes'], 1)), (True, 46.3))
eq('[together] an add-on put down with its order, 27 min against "+10", is carried, not '
   'too soon: both reliable', (_tby['W1']['reliable'], _tby['W2']['reliable'],
                               round(_tby['W2']['actualMinutes'], 1)), (True, True, 27.0))
eq('[together] a quick Drop with nothing else put down names no other order...',
   [n for n in _tby['T5']['notes'] if 'put down with' in n], [])
eq('[too soon] ...but is unreliable on its own (the 28 Oct shift): a press 2 min into a '
   '20 min card is not the door, and its row says so',
   (_tby['T5']['reliable'], _tby['T5']['perHour'],
    [n for n in _tby['T5']['notes'] if n.startswith('unreliable')]),
   (False, None, ["unreliable: put down by a press (Drop) 2.0 min after its Took, under 0.3 of "
                  "the card's 20 min; a press at the pickup or on the way, not a delivery"]))
eq('[together] two Drops 61 s apart are not put down together; the second, three minutes '
   'into 20, is too soon on its own',
   (_tby['T6']['reliable'], _tby['T7']['reliable'],
    [n for n in _tby['T6']['notes'] + _tby['T7']['notes'] if 'put down with' in n]),
   (True, False, []))
eq('[together] ...nor a GPS drop beside a Drop: the GPS saw it leave the door, and no '
   'minutes test holds a GPS drop', (_tby['T8']['reliable'], _tby['T9']['reliable']), (True, True))
eq('[together] ...nor a Drop 30 s after another order was replaced by its Took, which is '
   'too soon on its own', (_tby['R1']['how'], _tby['R2']['reliable'],
                           [n for n in _tby['R2']['notes'] if 'put down with' in n]),
   ('replaced', False, []))
eq('[together] the summary leaves them out', _trep['summary']['reliable'], 6)
ok_('[together] ...and the text prints the reason under the table',
    "#4 unreliable: put down with #3 within 113 s of its Took" in SR.text(_trep))

# --- pressed too soon, and never driven (the 28 Oct shift) ------------------------
#
# Four orders Dropped at or past the pickup read "reliable" at $105-$165/hr.
# A press under TOO_SOON of the card's minutes is not the door; and by any end,
# GPS miles under SHORT_MILES of the card's, over a log with no gap and a fix
# at both ends, are an order not driven. On the invented track above: parked
# 18:27-18:47, a gap 18:15-18:18, 5 m/s east from 18:47 (3,000 m by 18:57),
# and nothing after 19:20. Every row invented.
_sj = os.path.join(work, 'short.jsonl')
_addon_mark = dict(mark('S6', at(18, 28), True), addon=True)
with open(_sj, 'w') as fh:
    for r in [
        # S1: a GPS drop 19 min into a 20 min card, the car parked throughout.
        offer('S1', at(18, 27, 20), 9.0, 20, 5.0), mark('S1', at(18, 27, 30), True),
        drop('S1', at(18, 46, 30), by='gps'),
        # S2: a Drop 18 min into 20 (its minutes pass), 4 mi on the card, parked.
        offer('S2', at(18, 27, 50), 9.0, 20, 4.0), mark('S2', at(18, 28), True),
        drop('S2', at(18, 46)),
        # S3: 14 min of 25 across the 18:15 gap, 20 mi on the card: 5.2 mi read
        # with the gap bridged, which is the least it drove, not the most.
        offer('S3', at(18, 11, 50), 9.0, 25, 20.0), mark('S3', at(18, 12), True),
        drop('S3', at(18, 26)),
        # S4 and S5: 18:47 to 18:57, 1.86 mi driven, GPS drops: 5.0 on the
        # card is 0.37 of it, 5.6 is 0.33.
        offer('S4', at(18, 46, 50), 9.0, 10, 5.0), mark('S4', at(18, 47), True),
        drop('S4', at(18, 57), by='gps'),
        offer('S5', at(18, 46, 50), 9.0, 10, 5.6), mark('S5', at(18, 47), True),
        drop('S5', at(18, 57), by='gps'),
        # S6: an add-on ("+10 min", "+4 mi") Dropped 2 min in, parked: neither
        # test is read for what an add-on's card only adds.
        offer('S6', at(18, 27, 50), 6.0, 10, 4.0), _addon_mark,
        drop('S6', at(18, 30)),
        # S7: a GPS drop at 18:05, Took at 17:52, before the log's first fix
        # after its frozen ten seconds (17:58): 1.9 mi logged of 10 on the
        # card, and 6 min not logged.
        offer('S7', at(17, 51, 50), 9.0, 13, 10.0), mark('S7', at(17, 52), True),
        drop('S7', at(18, 5), by='gps'),
    ]:
        fh.write(json.dumps(r) + '\n')
_srep2 = SR.report(_sj, GPSDIR, '2026-03-03')
_sby = {o['id']: o for o in _srep2['orders']}
eq('[never driven] a GPS drop with the car parked from Took to end, 0 of 5 mi, is unreliable: '
   'no $/hr, no door minutes', (_sby['S1']['reliable'], _sby['S1']['perHour'],
                                _sby['S1']['doorMinutes']), (False, None, None))
eq('[never driven] ...and its row says the miles against the card\'s',
   [n for n in _sby['S1']['notes'] if n.startswith('unreliable')],
   ["unreliable: the GPS log, unbroken from Took to end, has the car drive 0.0 mi against "
    "the card's 5, under 0.35 of it; put down before it was driven, so its minutes are not "
    "a delivery's"])
eq('[never driven] a Drop whose minutes pass (18 of 20) is held to the miles as well',
   (_sby['S2']['reliable'], any('has the car drive 0.0 mi' in n for n in _sby['S2']['notes'])),
   (False, True))
eq('[never driven] miles read across a gap prove nothing: 5.2 of 20 with the 18:15 gap '
   'bridged stays reliable', (_sby['S3']['reliable'], round(_sby['S3']['gpsMiles'], 1)),
   (True, 5.2))
eq("[never driven] ...nor a log that ends before the order does (the evening's D: 1.9 of "
   "12 mi, its last 20 min unlogged)", (by['D']['reliable'], round(by['D']['gpsMiles'], 1)),
   (True, 1.9))
eq("[never driven] ...nor one that begins after the order's Took (1.9 of 10, its first 6 "
   "min unlogged)", (_sby['S7']['reliable'], round(_sby['S7']['gpsMiles'], 1)), (True, 1.9))
eq('[never driven] the line: 1.86 mi driven is reliable against 5.0 (0.37) and not against '
   '5.6 (0.33)', (_sby['S4']['reliable'], _sby['S5']['reliable']), (True, False))
eq('[too soon] [never driven] an add-on pressed down 2 min into "+10", parked, is held to '
   'neither', (_sby['S6']['addon'], _sby['S6']['reliable']), (True, True))

# --- as JSON, for the phone's shift page (22 Oct 2026) ---------------------------
code_js, out_js = run(['--journal', JOURNAL, '--gps', GPSDIR, '--day', '2026-03-03', '--json'])
eq('[json] the CLI exits 0 with --json', code_js, 0)
_js = json.loads(out_js)
eq('[json] one object: the day, the GPS, the night in figures, the drive tally, the totals, the orders, '
   'the pinning, the summary, the waits, the card against actual',
   sorted(_js), ['cardVsActual', 'day', 'drive', 'end', 'gps', 'night', 'orders', 'pinning', 'start',
                 'summary', 'totals', 'unreadable', 'waits'])
eq('[json] the orders as the text has them, by number and with no id',
   [(o['n'], o['how'], o['reliable']) for o in _js['orders']],
   [(i + 1, o['how'], o['reliable']) for i, o in enumerate(rep['orders'])])
ok_('[json] ...no offer id on any order', all('id' not in o for o in _js['orders']))
eq('[json] card against actual on each order, as the report measures it',
   [(o['pay'], o['cardMinutes'], o['actualMinutes']) for o in _js['orders'][:2]],
   [(12.0, 30, 30.0), (9.0, 20, 25.0)])
eq('[json] the totals in epoch ms and seconds: rig on and off, as the text prints them',
   (_js['totals']['on'], _js['totals']['off']),
   (rep['totals']['on'] * 1000.0, rep['totals']['off'] * 1000.0))
eq('[json] ...left and back, miles, moving and stopped',
   (_js['totals']['left'] and _js['totals']['left']['at'], round(_js['totals']['miles'], 6),
    _js['totals']['moving'], _js['totals']['stopped']),
   (rep['totals']['left'] and rep['totals']['left']['at'] * 1000.0,
    round(rep['totals']['miles'], 6), rep['totals']['moving'], rep['totals']['stopped']))
eq('[json] each order\'s pinning in the text\'s own words, and the rate',
   ([o['pin'] for o in _js['orders']][:1], _js['pinning']),
   ([SR.pin_text(rep['orders'][0]['pin'])],
    dict(SR.pinning(rep['orders']), rate=None)))
_jsp = json.loads(run(['--journal', _pj, '--day', '2026-03-03', '--json'])[1])
eq('[json] ...with a record, the rate as the text rounds it', _jsp['pinning'],
   {'recorded': 4, 'pinned': 3, 'unrecorded': 1, 'rate': 75})
eq('[json] no GPS log: no totals, and it says the log is missing',
   (lambda j: (j['totals'], j['gps']['missing']))(
       json.loads(run(['--journal', JOURNAL, '--gps', gone, '--day', '2026-03-03',
                       '--json'])[1])), (None, True))
_bare = [w for w in ('Nowhere', 'Example Ave', 'Faketown', 'Bistro') if w in out_js]
eq('[json] no address or coordinate in the JSON: no place', _bare, [])
eq('[json] ...and no coordinate (every number in it is a time, a length or a count)',
   re.findall(r'12\.34|45\.67|11\.34|44\.67', out_js), [])

# --- nothing reads it ---------------------------------------------------------
readers = []
# The files git tracks, not a walk of the directory: a walk also reads other
# checkouts kept under the tree (.claude/worktrees/…), whose copies of this
# very suite then count as readers of the report.
_tracked = subprocess.run(['git', 'ls-files'], cwd=ROOT, capture_output=True,
                          text=True, check=True).stdout.split()
for rel in _tracked:
    if any(part in rel.split('/') for part in ('node_modules', 'vendor')):
        continue
    f = os.path.basename(rel)
    path = os.path.join(ROOT, rel)
    if rel in ('tools/shift_report.py', 'tools/test_shift_report.py'):
        continue
    if not f.endswith(('.js', '.html', '.py', '.sh')):
        continue
    with open(path, encoding='utf-8', errors='replace') as fh:
        src = fh.read()
    if f.endswith(('.js', '.html')) and 'shift_report' in src:
        readers.append(rel)
    elif f.endswith('.py') and re.search(r'^\s*(?:import|from)\s+shift_report\b', src, re.M):
        readers.append(rel)
# ...but one page SHOWS it (22 Oct 2026): shift.html, through server.js's GET
# /api/shift, which runs this file with --json and passes the answer through.
# Those two and no other; and in server.js the name stays inside the one
# section that runs it, so nothing there keeps or weighs what it says.
# ...and the places report (tools/places_report.js, the owner's of 25 Oct),
# which runs on the NucBox and never on the rig: it borrows this file's GPS
# gate (load_fixes) to read the logs the rig wrote, and nothing of the
# report's own figures. It and its suite are named here so a second reader
# on the rig still fails this check. Since 19 Nov 2026 the report is cut into
# tools/report/, and those files are its own: io.js runs load_fixes, and the
# others name it only in comments.
readers = [r for r in readers if r not in ('tools/places_report.js', 'tests/placesreport.test.js')
           and not r.startswith('tools/report/')]
eq('nothing on the rig reads the report (the rating, the target, advice.js, the panel); '
   'only the shift page shows it, through the server',
   readers, ['server.js', 'shift.html'])
with open(os.path.join(ROOT, 'server.js'), encoding='utf-8') as fh:
    _srv = fh.read()
_sec = re.search(r'/\* -{6,} the shift, on the phone.*?/\* -{6,} the shift ends', _srv, re.S)
eq('...and server.js names it only inside the section that runs it for /api/shift',
   (_srv.count('shift_report'), _sec and _sec.group(0).count('shift_report') or 0),
   (_srv.count('shift_report'),) * 2)
ok_('...a section there is (%r)' % bool(_sec), _sec and 'shift_report' in _sec.group(0))

# --- an Uber add-on's card minutes are an increment (the owner's 26 Oct) --------
#
# Order #5 of 26 Oct was a "+10 min" add-on onto #4, delivered with it 27
# minutes after its Took: 2.7 x "its card" in the by-card-minutes medians,
# though the card's 10 minutes were only what it added. Invented: X a 30 min
# card, Y its "+10 min" add-on (the Took's mark says `addon`, as server.js
# asAddOnRow writes it), each put down by its own Drop.
_aoj = os.path.join(work, 'addon.jsonl')
with open(_aoj, 'w') as fh:
    for r in [offer('X', at(18, 0), 12.0, 30, 6.0), mark('X', at(18, 0, 10), True),
              offer('Y', at(18, 9, 50), 8.5, 10, 0.4),
              dict(mark('Y', at(18, 10), True), addon=True, addonTo='X@1'),
              drop('X', at(18, 35)), dict(drop('Y', at(18, 50)), addon=True, addonTo='X@1')]:
        fh.write(json.dumps(r) + '\n')
_aorep = SR.report(_aoj, None, '2026-03-03')
_ao = _aorep['orders']
_aob = {o['id']: o for o in _ao}
eq('[add-on] the Took\'s mark makes the order an add-on; the order it joined is not',
   (_aob['Y']['addon'], _aob['X']['addon'], _aob['Y']['reliable']), (True, False, True))
eq('[add-on] ...its card minutes and miles print as the increment',
   SR.cells(_aob['Y'])[2:4], ('+10', '+0.4'))
_aos = SR.summary(_ao)
eq('[add-on] ...it counts in its app\'s n and $/hr, and in no actual/card ratio: the median is '
   'the base order\'s alone (34.8/30), not 40/10 beside it',
   [(g['group'], g['n'], round(g['ratio'], 3)) for g in _aos['byApp']],
   [('uber', 2, round(_aob['X']['actualMinutes'] / 30.0, 3))])
eq('[add-on] ...and in no card-minutes band', [(g['group'], g['n']) for g in _aos['byBand']],
   [(SR._band(30), 1)])
eq('[add-on] ...and the summary says how many it left out', _aos['addOns'], 1)
_aot = SR.text(_aorep)
ok_('[add-on] ...in the text, by its note and by the summary\'s line',
    'an add-on: its card minutes and miles are what it added' in _aot
    and '1 add-on counted by app, and left out of every actual/card minutes ratio' in _aot)
ok_('[add-on] ...and the JSON says it per order',
    [o['addon'] for o in SR.as_json(_aorep)['orders']] == [False, True])
# ...and the card's own `addon` says it too, with no mark saying so.
eq('[add-on] ...or the card\'s own `addon`',
   SR.orders([dict(offer('Z', at(18, 0), 8.0, 10, 0.4), addon=True),
              mark('Z', at(18, 0, 10), True)])[0]['addon'], True)

# --- a step of the Pi's clock inside one log (the owner's 26 Oct) ---------------
#
# The 26 Oct `_1415` log: 136 fixes stamped 923 s early, then the stamps step
# forward as NTP answers, the TPVs' own `time` running on through it. Those
# fixes are moved onto the clock the log ends on; a gpsd stall (both clocks
# move alike), a receiver's own small offset (21 s, under CLOCK_STEP_S) and a
# step with no GPS time before it move nothing. Invented track.
def _steplog(name, rows):
    d = os.path.join(work, name)
    os.mkdir(d)
    with open(os.path.join(d, '2026-03-03_1800.jsonl'), 'w') as fh:
        for stamp, body in rows:
            fh.write(stamped(stamp, body))
    return d


_g0 = at(18, 0) / 1000.0
_good = [(_g0 + i, tpv(_g0 + i, LAT0, lon_at(10.0 * i), 5.0, 10.0)) for i in range(60)]
_stepped = [((g - 923 if i < 30 else g), b) for i, (g, b) in enumerate(_good)]
eq('[clock step] measured against the TPVs\' own time: one step of +923 s, at the line '
   'the stamps jumped',
   SR.clock_steps([(t, SR._gps_seconds(b)) for t, b in _stepped]), [(30, 923.0)])
_fx, _fi = SR.load_fixes(_steplog('step-fwd', _stepped))
eq('[clock step] ...and every fix before it re-stamped onto the clock after it, said so',
   ([round(f[0] - _g0) for f in _fx] == list(range(60)), _fi['clockSteps'], _fi['restamped']),
   (True, 1, 30))
_back = [((g + 600 if i < 30 else g), b) for i, (g, b) in enumerate(_good)]
_fx, _fi = SR.load_fixes(_steplog('step-back', _back))
eq('[clock step] ...a step backwards, the same',
   ([round(f[0] - _g0) for f in _fx] == list(range(60)), _fi['clockSteps']), (True, 1))
_stall = [(g + (300 if i >= 30 else 0), tpv(g + (300 if i >= 30 else 0), LAT0, lon_at(10.0 * i),
                                            5.0, 10.0)) for i, (g, b) in enumerate(_good)]
_small = [((g - 21 if i < 30 else g), b) for i, (g, b) in enumerate(_good)]
_dark = [(_g0 - 3285 + i, '{"class":"SKY","satellites":[]}') for i in range(10)] + _good
eq('[clock step] ...not a gap in the log (gpsd stalled: both clocks moved), not a receiver\'s '
   '21 s, not a step with no GPS time on its far side',
   [SR.load_fixes(_steplog(n, rows))[1]['clockSteps']
    for n, rows in (('stall', _stall), ('small', _small), ('dark', _dark))], [0, 0, 0])
_srep = dict(rep, info=dict(rep['info'], clockSteps=1, restamped=30))
ok_('[clock step] ...and the text\'s GPS line says it',
    "the Pi's clock stepped 1 time inside a log, and 30 positions before a step were "
    "re-stamped by the GPS's own time" in SR.text(_srep))
eq('[clock step] ...as the JSON does',
   [SR.as_json(_srep)['gps'][k] for k in ('clockSteps', 'restamped')], [1, 30])

# A log held twice: the NucBox's copy never deletes, so a `.jsonl` it took
# before the rig's gpslog_tidy gzipped it stays beside the `.gz` the next night
# brings. Both were read and every fix of that log counted twice (the places
# report reads through this same load_fixes).
_twin = os.path.join(work, 'twins')
shutil.copytree(GPSDIR, _twin)
with gzip.open(os.path.join(GPSDIR, '2026-03-03_1758.jsonl.gz'), 'rb') as _src, \
        open(os.path.join(_twin, '2026-03-03_1758.jsonl'), 'wb') as _dst:
    _dst.write(_src.read())
_fx1, _fi1 = SR.load_fixes(GPSDIR)
_fx2, _fi2 = SR.load_fixes(_twin)
eq('[gps] a .jsonl beside its own .jsonl.gz is read once, as the .gz: the same fixes, the same '
   'logs, and the twin counted', (_fx2 == _fx1, _fi2['files'], _fi2['passed'], _fi2['twins']),
   (True, _fi1['files'], _fi1['passed'], 1))
ok_('[gps] ...and the text\'s GPS line says it',
    '; 1 .jsonl read as the .gz beside it' in SR.text(dict(rep, info=dict(rep['info'], twins=1))))

# ...and a log named by tools/gpslog_name.py (the GPS's own minute) is read
# back as beginning at that minute; one it marked `-unsynced` as saying no
# date, so every day's report reads it.
import gpslog_name as GN                                      # noqa: E402
_nt = at(17, 38) / 1000.0
eq('[log name] gpslog_name\'s name is read back as its minute; its unsynced one as no date',
   (SR._log_began(GN.name_for(_nt) + '.jsonl')[0] / 1000.0,
    SR._log_began(GN.name_for(_nt, synced=False) + '.jsonl')), (_nt, None))

# --- the order record (the owner, 7 Nov 2026) ------------------------------------
#
# "Can you improve the logging to also document as much as possible about an
# order? It is helpful for records later." server.js now writes one `order`
# row as each order leaves the car (orderRow), and this report reads it in
# preference to rebuilding the order from drop, finished and undo rows, keeps
# its extra fields, prints them without a place, and writes them with the
# places to the owner's own file (--csv PATH). Invented throughout, in the
# writer's shape; a day of its own, the 6th, with no GPS log.
def record(oid, took, ended, how, pay=10.0, minutes=30, miles=5.0, finish=None, pressed=None,
           driven=None, places=True, store='Imaginary Bistro', door='1 Nowhere Ln, Faketown',
           end='742 Example Ave, Faketown', written=None, **more):
    r = {'v': 1, 'kind': 'order', 'id': '%s@%d' % (oid, took - 5000), 'offer': oid,
         'at': written or ended + 1000, 'seq': written or ended + 1000, 'app': 'uber',
         'how': how, 'places': places,
         'card': {'pay': pay, 'minutes': minutes, 'billedMinutes': minutes, 'miles': miles,
                  'reads': 3, 'perHour': 22.5, 'verdict': 'go'},
         'times': {'offered': took - 5000, 'took': took + 3, 'ended': ended, 'atDropoff': ended - 60000},
         'pickups': [{'visited': True, 'by': 'gps', 'arrived': took + 300000,
                      'left': took + 480000, 'miles': 1.2, 'pinned': 'server'}],
         'dropoff': {'from': 'nav', 'pinned': 'server', 'asked': 'door', 'armed': True},
         'pinning': {'end': {'by': 'server', 'asked': 'door'}, 'pickups': {'pinned': 1}},
         'drive': {'miles': driven, 'from': 'took', 'fixes': 900},
         'snaps': ['2026-03-06_1815'], 'flags': [], 'missing': []}
    if places:
        r['pickups'][0].update(name=store, door=door)
        r['dropoff']['text'] = end
        r['card'].update(pickup=store, dropoff=end)
    if finish:
        r['finish'] = finish
    if pressed:
        r['times']['pressed'] = pressed
    r.update(more)
    return r


_rj = os.path.join(work, 'records.jsonl')
_R = lambda h, m, s=0: at(h, m, s, day=6)                     # noqa: E731
_rrows = [
    # R1: Drop at 18:20, the GPS finished it at the door at 18:31 (the record
    # says so; no finished row is in the file, so only the record can).
    offer('R1', _R(17, 59, 50), 12.00, 30, 6.0), mark('R1', _R(18, 0), True),
    drop('R1', _R(18, 20)),
    record('R1', _R(18, 0), _R(18, 31), 'drop', pay=12.0, finish='door', pressed=_R(18, 20),
           driven=5.8),
    # R2: an expiry, by the record: not timed.
    offer('R2', _R(18, 39, 50), 7.00, 20, 3.0), mark('R2', _R(18, 40), True),
    record('R2', _R(18, 40), _R(19, 20), 'expiry', pay=7.0, minutes=20, miles=3.0, driven=2.0),
    # R3: Dropped, undone, Dropped again: the first record's press is undone,
    # and the second is the order's end.
    offer('R3', _R(19, 29, 50), 9.00, 25, 4.0), mark('R3', _R(19, 30), True),
    drop('R3', _R(19, 40)), record('R3', _R(19, 30), _R(19, 40), 'drop', pay=9.0,
                                   pressed=_R(19, 40), driven=1.0),
    {'v': 1, 'kind': 'undo', 'at': _R(19, 40, 5), 'id': 'R3', 'seq': _R(19, 40, 5),
     'undoes': 'drop', 'dropAt': _R(19, 40), 'holdId': 'R3@%d' % (_R(19, 30) - 5000)},
    drop('R3', _R(19, 58)), record('R3', _R(19, 30), _R(19, 58), 'drop', pay=9.0,
                                   pressed=_R(19, 58), driven=4.4),
    # R4: keepPlaces off when its record was written.
    offer('R4', _R(20, 9, 50), 8.00, 20, 3.5), mark('R4', _R(20, 10), True),
    drop('R4', _R(20, 30)), record('R4', _R(20, 10), _R(20, 30), 'drop', pay=8.0, minutes=20,
                                   miles=3.5, pressed=_R(20, 30), driven=3.3, places=False),
    # R5: a day before the record: rebuilt, its places off the card and the
    # end a press filed.
    offer('R5', _R(20, 39, 50), 6.00, 15, 2.0), mark('R5', _R(20, 40), True),
    {'v': 1, 'kind': 'mark', 'id': 'R5', 'at': _R(20, 45), 'dropoff': '9 Filed Ct, Faketown',
     'asked': True},
    drop('R5', _R(20, 58)),
]
with open(_rj, 'w') as fh:
    for r in _rrows:
        fh.write(json.dumps(r) + '\n')
_rr = SR.report(_rj, None, '2026-03-06')
_rb = {o['id']: o for o in _rr['orders']}
eq('[record] the report prefers the order record: R1 ended where the GPS finished it, though '
   'no finished row is in the file', (_rb['R1']['how'], _rb['R1']['end'], _rb['R1']['source'],
                                       _rb['R1']['reliable']),
   ("Drop -> GPS 'door'", _R(18, 31), 'record', True))
eq('[record] ...an expiry by the record is not timed, as by the drop row',
   (_rb['R2']['how'], _rb['R2']['end'], _rb['R2'].get('actualMinutes'), _rb['R2']['reliable']),
   ('expired', None, None, False))
eq('[record] ...a record whose press was undone is not the end; the next one is',
   (_rb['R3']['end'], _rb['R3']['how']), (_R(19, 58), 'Drop'))
eq('[record] ...and a day before the record is rebuilt from the drop rows, as it always was',
   (_rb['R5']['source'], _rb['R5']['how'], _rb['R5']['end']), ('rebuilt', 'Drop', _R(20, 58)))
eq('[record] with no GPS log, the miles are the server\'s odometer off the record, said so',
   (_rb['R1']['gpsMiles'], _rb['R1']['milesFrom'],
    any('odometer' in n for n in _rb['R1']['notes'])), (5.8, 'odometer', True))
eq('[record] ...and none for an order with no record: blank, as before',
   (_rb['R5']['gpsMiles'], _rb['R5']['milesFrom']), (None, None))
eq('[record] $/hr and $/mi by the one formula (rates): pay over the hours, pay over the miles',
   (round(_rb['R1']['perHour'], 2), round(_rb['R1']['perMile'], 2)),
   (round(12.0 / (31 / 60.0), 2), round(12.0 / 5.8, 2)))
eq('[record] ...rates() itself: no rate without minutes, no $/mi under PER_MILE_MIN_MILES',
   (SR.rates(10.0, None, 5.0), SR.rates(10.0, 30, 0.05), SR.rates(None, 30, 5.0)),
   ((None, 2.0), (20.0, None), (None, None)))
_srv_src = open(os.path.join(ROOT, 'server.js'), encoding='utf-8').read()
eq('[record] ...the fewest miles a $/mi is worked out over is server.js\'s own '
   '(ORDER_PER_MILE_MIN, on the order record)',
   float(re.search(r'var ORDER_PER_MILE_MIN = ([0-9.]+);', _srv_src).group(1)),
   SR.PER_MILE_MIN_MILES)
eq('[record] ...as are the ends a rate is worked out for (ORDER_DELIVERY_ENDS, HOW)',
   sorted(re.search(r"var ORDER_DELIVERY_ENDS = \[([^\]]*)\];", _srv_src).group(1)
          .replace("'", '').replace(' ', '').split(',')),
   sorted(k if k else 'drop' for k in SR.RECORD_HOW))

_rtext = SR.text(_rr)
_rsec = _rtext[_rtext.index('Records ('):]
ok_('[record] the text has a Records section, one line per order: read and shown, the pickup '
    'visited, the odometer, the snaps',
    '#1 offered' in _rsec and 'read 3x' in _rsec and 'shown $22.50/hr go' in _rsec
    and '1 pickup, 1 visited (gps' in _rsec and 'odometer 5.8 mi from the Took' in _rsec
    and '1 snap' in _rsec)
ok_('[record] ...and says which were rebuilt', '#5 rebuilt from the journal' in _rsec)
_rjs = SR.as_json(_rr)
eq('[record] the JSON keeps each order\'s source, where its miles came from, and the record\'s '
   'line', [(o['source'], o['milesFrom'], o['record'][:7]) for o in _rjs['orders']][:1],
   [('record', 'odometer', 'offered')])
_rcsv_out = run(['--journal', _rj, '--day', '2026-03-06', '--csv'])[1]
_rjson_out = json.dumps(_rjs)
for _name, _got in (('text', _rtext), ('stdout CSV', _rcsv_out), ('JSON', _rjson_out)):
    eq('[record] no place in the %s, records and all (the store only in Restaurant waits)' % _name,
       [p for p in ('Nowhere Ln', 'Example Ave', 'Filed Ct') if p in _got], [])

# --csv PATH: the records CSV, the one file with the places in it.
_rcsv = os.path.join(work, 'records.csv')
code_r, out_r = run(['--journal', _rj, '--day', '2026-03-06', '--csv', _rcsv])
eq('[record csv] --csv PATH writes the file and says how many orders, nothing of them',
   (code_r, out_r), (0, 'wrote 5 orders to %s\n' % _rcsv))
with open(_rcsv, encoding='utf-8') as fh:
    _rcrows = list(csv.DictReader(fh))
eq('[record csv] the columns, one row per order',
   (tuple(_rcrows[0].keys()) if _rcrows else None, len(_rcrows)), (SR.RECORD_COLUMNS, 5))
_rc = {r['took'][11:16]: r for r in _rcrows}
eq('[record csv] a recorded order: the day, the app, offered/took/ended, how, card, actual, '
   'GPS miles and where they came from, $/hr and $/mi',
   tuple(_rc['18:00'][k] for k in ('date', 'app', 'offered', 'ended', 'how_ended', 'card_pay',
                                   'card_minutes', 'card_miles', 'actual_minutes', 'gps_miles',
                                   'miles_from', 'actual_per_hour', 'actual_per_mile', 'source')),
   ('2026-03-06', 'uber', '2026-03-06 17:59:55', '2026-03-06 18:31:00', "Drop -> GPS 'door'",
    '12.00', '30', '6', '31.00', '5.80', 'odometer', '23.23', '2.07', 'record'))
eq('[record csv] ...and where: the store, its door and the dropoff as the server had them',
   tuple(_rc['18:00'][k] for k in ('pickup_name', 'pickup', 'dropoff')),
   ('Imaginary Bistro', '1 Nowhere Ln, Faketown', '742 Example Ave, Faketown'))
eq('[record csv] a record written with keepPlaces off has its places blank, and says why',
   (tuple(_rc['20:10'][k] for k in ('pickup_name', 'pickup', 'dropoff')),
    'places withheld' in _rc['20:10']['notes']), (('', '', ''), True))
eq('[record csv] a day before the record: the store and pickup off the card, the dropoff a '
   'press filed', tuple(_rc['20:40'][k] for k in ('pickup_name', 'pickup', 'dropoff', 'source')),
   ('Imaginary Bistro', PICKUP, '9 Filed Ct, Faketown', 'rebuilt'))
_rcsv2 = os.path.join(work, 'records-range.csv')
code_r2, out_r2 = run(['--journal', _rj, '--day', '2026-03-05', '--to', '2026-03-07',
                       '--csv', _rcsv2])
eq('[record csv] --to: every day from --day through it, in one file',
   (code_r2, out_r2, len(list(csv.DictReader(open(_rcsv2, encoding='utf-8'))))),
   (0, 'wrote 5 orders to %s\n' % _rcsv2, 5))
with contextlib.redirect_stderr(io.StringIO()):
    try:
        run(['--journal', _rj, '--day', '2026-03-06', '--to', '2026-03-07'])
        _to_refused = False
    except SystemExit:
        _to_refused = True
ok_('[record csv] ...and --to without --csv PATH is refused', _to_refused)
# The offers page's "Download CSV" writes the same columns under the same
# names (journal.html RECORD_COLUMNS), so a file saved off the phone and one
# written here read alike.
with open(os.path.join(ROOT, 'journal.html'), encoding='utf-8') as fh:
    _jh = fh.read()
_jcols = re.search(r'var RECORD_COLUMNS = \[([^\]]*)\];', _jh)
eq('[record csv] the offers page\'s CSV has these columns, word for word',
   tuple(re.findall(r"'([a-z_]+)'", _jcols.group(1))) if _jcols else None, SR.RECORD_COLUMNS)
# ...and dates an order by the driver's day as advice.js dayKeyOf does, 4
# hours off the clock: the file took 4 hours of real time off, a day out at
# each clock change. Instants in UTC: 03:30 EST on 1 Nov 2026 (an hour after
# the fall back), 04:30 EDT on 8 Mar 2026 (an hour and a half after the spring
# forward), and an ordinary 03:59 and 04:00 either side of the boundary.
_dst = [1793521800000, 1772958600000, 1773215940000, 1773216000000]
_dstrow = lambda ms: next(csv.DictReader(io.StringIO(SR.to_records_csv(
    [{'orders': [dict(_rr['orders'][0], took=ms)]}]))))['date']
_dstjs = subprocess.run(['node', '-e', 'var A = require(process.argv[1]); process.stdout.write('
                         'JSON.stringify(JSON.parse(process.argv[2]).map(A.dayKeyOf)))',
                         os.path.join(ROOT, 'advice.js'), json.dumps(_dst)],
                        stdout=subprocess.PIPE, timeout=60).stdout
eq('[record csv] the date is the driver\'s day off the clock: 03:30 EST on 1 Nov is 31 Oct, '
   '04:30 EDT on 8 Mar is 8 Mar, as advice.js dayKeyOf says',
   ([_dstrow(ms) for ms in _dst], json.loads(_dstjs or b'null')),
   (['2026-10-31', '2026-03-08', '2026-03-10', '2026-03-11'],) * 2)
# ...and defuses what a spreadsheet would run as the page does (journal.html
# csvCell, trends.js safeCell): this file wrote a pickup of =HYPERLINK(...)
# raw. One order's places and notes made to open the way a misread card can.
_rinj = dict(_rr['orders'][0], places={'pickupName': '@Home Kitchen', 'pickup': '=HYPERLINK("x")',
                                       'dropoff': '-'},
             notes=['+ 1 order'])
_rinj_row = next(csv.DictReader(io.StringIO(SR.to_records_csv([{'orders': [_rinj]}]))))
eq('[record csv] a cell a spreadsheet would run is led with an apostrophe, as on the offers page',
   tuple(_rinj_row[k] for k in ('pickup_name', 'pickup', 'dropoff', 'notes')),
   ("'@Home Kitchen", "'=HYPERLINK(\"x\")", "'-", "'+ 1 order"))
eq('[record csv] ...and a figure keeps its sign',
   [SR.safe_cell(v) for v in ('-3.50', '+2', '12.00', -1.5, None, 'Utopian Bowl')],
   ['-3.50', '+2', '12.00', '-1.5', '', 'Utopian Bowl'])

# --- what the app paid (8 Nov 2026) ------------------------------------------------
#
# The owner: "compare what uber actually paid compared to the expected pay of
# the order". server.js writes a `kind: 'earning'` row per trip read off an
# uploaded earnings screenshot (earnings.js matched it to an order), again
# whenever it changes; the newest row of a key is the trip. Here, the records
# day above with rows in the writer's shape: R1's trip seen with its tip
# processing and then settled, R4's picked by the driver with its tip still
# processing, R5's (a day before the record: a rebuilt order) with no tip, R2's
# still waiting for the driver, and one naming R3 at a Took two hours off.
def earning(key, offer_id, took, amount, tip, written, status='matched', by='auto', card=None):
    tip_status = 'pending' if tip == 'processing' else 'settled' if isinstance(tip, float) else 'none'
    m = {'status': status, 'by': by}
    if status in ('matched', 'picked'):
        m.update(offer=offer_id, tookAt=took, cardPay=card, source='record')
    else:
        m['candidates'] = [{'offer': offer_id, 'tookAt': took, 'pay': card}]
    return {'v': 1, 'kind': 'earning', 'id': 'earn:' + key, 'seq': written, 'at': written, 'key': key,
            'app': 'uber', 'date': '2026-03-06', 'finishedAt': '18:30', 'amount': amount,
            'tip': tip, 'tipStatus': tip_status, 'pickup': {'name': 'Pretend Pizza', 'detail': 'Faketown'},
            'dropoff': {'street': 'Placeholder Ct', 'town': 'Faketown'}, 'match': m}


_pj = os.path.join(work, 'paid.jsonl')
_prows = _rrows + [
    earning('k1', 'R1', _R(18, 0) + 3, 15.50, 3.50, _R(23, 0), card=12.0),
    earning('k1', 'R1', _R(18, 0) + 3, 12.00, 'processing', _R(22, 0), card=12.0),
    earning('k4', 'R4', _R(20, 10) + 3, 8.00, 'processing', _R(22, 0), status='picked', by='you', card=8.0),
    earning('k5', 'R5', _R(20, 40), 6.00, None, _R(22, 0), card=6.0),
    earning('k2', 'R2', _R(18, 40) + 3, 7.50, None, _R(22, 0), status='needs', card=7.0),
    earning('k3', 'R3', _R(17, 30), 9.00, None, _R(22, 0), card=9.0),
]
with open(_pj, 'w') as fh:
    for r in _prows:
        fh.write(json.dumps(r) + '\n')
eq('[paid] the newest row of each trip, as earnings.js folds them',
   sorted((e['key'], e['amount']) for e in SR.earnings(_prows)),
   [('k1', 15.5), ('k2', 7.5), ('k3', 9.0), ('k4', 8.0), ('k5', 6.0)])
_pcsv = os.path.join(work, 'paid.csv')
run(['--journal', _pj, '--day', '2026-03-06', '--csv', _pcsv])
with open(_pcsv, encoding='utf-8') as fh:
    _pc = {r['took'][11:16]: r for r in csv.DictReader(fh)}
_PAID = ('paid_total', 'paid_tip', 'tip_status', 'paid_minus_card')
eq('[paid] the records CSV gains the four paid columns, before who timed it',
   SR.RECORD_COLUMNS[-14:-9], _PAID + ('timed_by',))
eq('[paid] a trip whose tip settled: its newest row, the total, the tip, paid less the card',
   tuple(_pc['18:00'][k] for k in _PAID), ('15.50', '3.50', 'settled', '3.50'))
eq('[paid] the driver\'s pick, its tip still processing: the total, no tip yet, said pending',
   tuple(_pc['20:10'][k] for k in _PAID), ('8.00', '', 'pending', '0.00'))
eq('[paid] a rebuilt order (a day before the record) matched too: no tip',
   tuple(_pc['20:40'][k] for k in _PAID), ('6.00', '', 'none', '0.00'))
eq('[paid] a trip still waiting for the driver, and one naming an order at another Took: blank',
   [tuple(_pc[t][k] for k in _PAID) for t in ('18:40', '19:30')], [('', '', '', '')] * 2)
eq('[paid] ...paid_cells, the offers page\'s paidCells: the card rounded off as the page rounds it',
   SR.paid_cells({'pay': 7.0, 'paid': {'amount': 25.05, 'tip': 19.54, 'tipStatus': 'settled'}}),
   ('25.05', '19.54', 'settled', '18.05'))
# Which kind the matched trip was (the Money tab's rides against deliveries):
# the last column, earnings.js tripKind's rule.
eq('[paid] the records CSV ends with trip_kind: a matched trip with no ride word and a one-leg card a delivery, '
   'an order with no trip blank', (SR.RECORD_COLUMNS[-1], _pc['18:00']['trip_kind'], _pc['18:40']['trip_kind']),
   ('trip_kind', 'delivery', ''))
eq('[paid] ...trip_kind: Uber\'s ride word; Uber\'s "Delivery" over a two-leg card; a two-leg card where Uber\'s '
   'line says neither; a shop card; no trip matched',
   [SR.trip_kind(o) for o in ({'paid': {'ride': True}, 'cardLegs': 1},
                              {'paid': {'type': 'Delivery'}, 'cardLegs': 2},
                              {'paid': {'type': 'Ride?'}, 'cardLegs': 2},
                              {'paid': {}, 'cardLegs': 2, 'cardShop': True},
                              {'cardLegs': 2})],
   ['ride', 'delivery', 'ride', 'delivery', ''])
# An order the rig did not time, timed by Uber (the owner, 12 Nov): R2
# expired on its own clock, and its trip — 18 min 30 s, 3.4 mi on Uber's
# screen — is matched to it; R1, timed by the rig at the door, has Uber's
# figures too and keeps its own. The same day with R2's trip canceled on the
# phone instead times nothing.
def _timed(e, minutes, seconds, miles):
    e = dict(e, minutes=minutes, seconds=seconds, miles=miles)
    return e


_uj = os.path.join(work, 'uber-timed.jsonl')
_urows = _rrows + [
    _timed(earning('u1', 'R1', _R(18, 0) + 3, 12.00, None, _R(22, 0), card=12.0), 25, 0, 5.0),
    _timed(earning('u2', 'R2', _R(18, 40) + 3, 7.00, None, _R(22, 0), card=7.0), 18, 30, 3.4),
]
with open(_uj, 'w') as fh:
    fh.write(''.join(json.dumps(r) + '\n' for r in _urows))
_ucsv = os.path.join(work, 'uber-timed.csv')
run(['--journal', _uj, '--day', '2026-03-06', '--csv', _ucsv])
with open(_ucsv, encoding='utf-8') as fh:
    _uc = {r['took'][11:16]: r for r in csv.DictReader(fh)}
_UT = ('actual_minutes', 'gps_miles', 'miles_from', 'reliable', 'timed_by')
eq('[uber timed] an expired order the rig never timed: Uber\'s minutes and miles, said to be Uber\'s, '
   'and counted as timed', tuple(_uc['18:40'][k] for k in _UT), ('18.50', '3.40', 'uber', 'yes', 'uber'))
ok_('[uber timed] ...its notes say whose figures they are (%r)' % _uc['18:40']['notes'][-120:],
    "timed by Uber's earnings screen" in _uc['18:40']['notes'])
eq('[uber timed] ...and a rig-measured timing is never overwritten by Uber\'s',
   (_uc['18:00']['actual_minutes'] != '25.00', _uc['18:00']['miles_from'], _uc['18:00']['timed_by']),
   (True, 'odometer', 'rig'))
_urep = SR.report(_uj, None, '2026-03-06')
_ub = {o['id']: o for o in _urep['orders']}
eq('[uber timed] the summary counts it among the reliable, and says how many Uber timed',
   (_urep['summary']['timedByUber'], _ub['R2']['reliable'], round(_ub['R2']['perHour'], 2)),
   (1, True, round(7.0 / (18.5 / 60), 2)))
ok_('[uber timed] ...in the text', "1 of them timed by Uber's earnings screen" in SR.text(_urep))
eq('[uber timed] ...and the Strategy tab is handed it, labelled',
   [(s['id'], s['actualMinutes'], s['timedBy']) for s in SR.strategy_orders(_urep['orders']) if s['id'] == 'R2'],
   [('R2', 18.5, 'uber')])
_cj = os.path.join(work, 'uber-canceled.jsonl')
with open(_cj, 'w') as fh:
    fh.write(''.join(json.dumps(r) + '\n' for r in _rrows + [
        dict(_timed(earning('c2', 'R2', _R(18, 40) + 3, 0.0, None, _R(22, 0), card=7.0), None, None, None),
             status='canceled', canceledBy='you')]))
_cb = {o['id']: o for o in SR.report(_cj, None, '2026-03-06')['orders']}
eq('[uber timed] a trip canceled on the phone times nothing', (_cb['R2'].get('timedBy'), _cb['R2']['reliable']),
   (None, False))
# An offer the rig showed at 21:00 and was never told was taken ("Took
# $9.27?"), whose trip Uber's earnings screen paid for: matched to the offer
# row (earnings.js, source 'offer'), it is an order here, placed by its card,
# said to be the phone's, and timed by Uber.
_phj = os.path.join(work, 'phone.jsonl')
_phe = _timed(earning('ph', 'P9', None, 9.5, 6.0, _R(22, 0), card=9.27), 24, 10, 6.4)
_phe['match'].update(source='offer', said='accepted on the phone, no Took')
with open(_phj, 'w') as fh:
    fh.write(''.join(json.dumps(r) + '\n' for r in _rrows + [offer('P9', _R(21, 0), 9.27, 25, 6.0), _phe]))
_phrep = SR.report(_phj, None, '2026-03-06')
_ph = [o for o in _phrep['orders'] if o['id'] == 'P9']
eq('[phone] an offer accepted on the phone with no Took is an order of the day, said so, paid and timed by Uber',
   [(o['how'], o['source'], o['took'], (o.get('paid') or {}).get('amount'), o.get('actualMinutes'), o.get('timedBy'))
    for o in _ph], [('accepted on the phone', 'earnings', None, 9.5, 24.17, 'uber')])
_phcsv = os.path.join(work, 'phone.csv')
run(['--journal', _phj, '--day', '2026-03-06', '--csv', _phcsv])
with open(_phcsv, encoding='utf-8') as fh:
    _phr = [r for r in csv.DictReader(fh) if r['offered'].endswith('21:00:00')]
eq('[phone] ...in the records CSV: its card, no Took, the source the earnings screen',
   [(r['how_ended'], r['took'], r['card_pay'], r['source'], r['paid_total'], r['timed_by']) for r in _phr],
   [('accepted on the phone', '', '9.27', 'earnings', '9.50', 'uber')])
# --- card vs actual (the owner, 13 Nov) -------------------------------------------
#
# The invented evidence day of tests/earnings.test.js, as this report's orders:
# six trips matched, the batch slower than its card (44.8 Uber minutes on a
# 40-minute card), one tip raised by $3.00 and one cut by $2.00 after the
# card, one order the rig timed itself (37.5 min) and one it did not; then a
# trip with its tip processing and one canceled on the phone. Worked by hand:
# cards $117.50, paid $118.61 (+$1.11), two past the flag, 0 faster, 5 on
# time, 1 slower, median +2.00 min, widest #3 +$3.00, #4 -$2.00, #2 +$0.11.
def _ev(pay, card_min, amount, minutes, seconds, start, timed=None, actual=None, **paid):
    p = dict({'amount': amount, 'tip': None, 'tipStatus': 'none', 'status': 'completed', 'minutes': minutes,
              'seconds': seconds, 'startedAt': start}, **paid)
    return {'pay': pay, 'cardMinutes': card_min, 'paid': p, 'timedBy': timed, 'actualMinutes': actual}


_evo = [_ev(23.47, 40, 23.47, 44, 50, '15:13', 'rig', 37.5),
        _ev(27.83, 38, 27.94, 40, 20, '17:32'),
        _ev(12.64, 24, 15.64, 22, 0, '18:23'),
        _ev(16.38, 26, 14.38, 27, 40, '19:00'),
        _ev(12.27, 20, 12.27, 17, 50, '19:31'),
        _ev(24.91, 35, 24.91, 37, 30, '20:12'),
        _ev(9.0, 20, 6.0, 20, 0, '22:00', tip='processing', tipStatus='pending'),
        _ev(9.5, 25, 0.0, None, None, '17:30', status='canceled'),
        {'pay': 7.0, 'cardMinutes': 20, 'paid': None}]
_cva = SR.card_vs_actual(_evo)
eq('[card vs actual] the evidence day: compared, cards against paid, flagged, faster/on time/slower, the median gap',
   (_cva['compared'], _cva['card'], _cva['paid'], _cva['diff'], _cva['flagged'], _cva['faster'], _cva['onTime'],
    _cva['slower'], _cva['medianMinutes']), (6, 117.5, 118.61, 1.11, 2, 0, 5, 1, 2.0))
eq('[card vs actual] ...the rig\'s own minutes against Uber\'s where it timed the order, the widest gaps, and '
   'the pending and canceled counted beside',
   (_cva['rigMinusUber'], _cva['rigN'], [(b['n'], b['start'], b['diff']) for b in _cva['biggest']],
    _cva['pending'], _cva['canceled']),
   (-7.33, 1, [(3, '18:23', 3.0), (4, '19:00', -2.0), (2, '17:32', 0.11)], 1, 1))
_cvt = '\n'.join(SR.card_vs_actual_text(_cva))
ok_('[card vs actual] the text: the day\'s totals, the counts in the card\'s own words, the gaps by order (%r)'
    % _cvt[:400],
    'cards $117.50, paid $118.61 (+$1.11)' in _cvt and '0 faster than the card said, 5 on time, 1 slower' in _cvt
    and 'median +2.00 min against the card' in _cvt and '#3 (6:23 PM) +$3.00' in _cvt
    and '#4 (7:00 PM) -$2.00' in _cvt and '1 canceled on the phone' in _cvt)
ok_('[card vs actual] ...descriptive: no line says what should have been taken',
    not re.search(r'should|declin|accept', _cvt, re.I))
# A Took pressed on a reading the reader did not trust (review, Dec 2026):
# invented, the 19th. V1's card as read at the Took is the lost decimal
# offer_parser.doubt refuses, $136 over 10 min, `suspect` and doubted 'rate';
# the reading after the press says $13.60, and is not what was taken. V2 is
# a plain $12 card of 30 min. Both Dropped by hand, both matched to a trip.
_vj = os.path.join(work, 'untrusted.jsonl')
_V = lambda h, m, s=0: at(h, m, s, day=19)                         # noqa: E731
with open(_vj, 'w') as fh:
    for r in [dict(offer('V1', _V(18, 0), 136.0, 10, 3.0), suspect=True, doubt='rate'),
              mark('V1', _V(18, 0, 10), True), offer('V1', _V(18, 0, 30), 13.6, 10, 3.0),
              drop('V1', _V(18, 12)),
              offer('V2', _V(18, 30), 12.0, 30, 6.0), mark('V2', _V(18, 30, 10), True),
              drop('V2', _V(19, 0))]:
        fh.write(json.dumps(r) + '\n')
_vrep = SR.report(_vj, None, '2026-03-19')
_vby = {o['id']: o for o in _vrep['orders']}
eq('[untrusted] the card read at the Took is the suspect one, and says why; the plain order is trusted',
   (_vby['V1']['pay'], _vby['V1']['untrusted'], _vby['V2']['untrusted']),
   (136.0, 'the reading was marked suspect', None))
eq('[untrusted] ...it is still timed and reliable, and in no $/hr',
   (_vby['V1']['reliable'], round(_vby['V1']['actualMinutes'], 1), _vby['V1']['perHour'],
    round(_vby['V2']['perHour'], 2)), (True, 11.8, None, 24.13))
_vs = _vrep['summary']
eq('[untrusted] ...the summary: in its app\'s n, out of the ratio and the $/hr median, counted',
   ([(g['group'], g['n'], round(g['ratio'], 3), round(g['perHour'], 2)) for g in _vs['byApp']], _vs['untrusted']),
   ([('uber', 2, round(29.833 / 30, 3), 24.13)], 1))
_vt = SR.text(_vrep)
ok_('[untrusted] ...the text says it under the table and in the summary',
    'the card as read at the Took is not trusted (the reading was marked suspect)' in _vt
    and '1 order of the day whose card was not trusted at the Took' in _vt)
eq('[untrusted] ...and the JSON names it per order',
   [o['untrusted'] for o in SR.as_json(_vrep)['orders']], ['the reading was marked suspect', None])
_vcv = SR.card_vs_actual([dict(_vby['V1'], paid={'amount': 13.6, 'tipStatus': 'none', 'status': 'completed',
                                                  'minutes': 11, 'seconds': 0, 'startedAt': '18:01'}),
                          dict(_vby['V2'], paid={'amount': 12.0, 'tipStatus': 'none', 'status': 'completed',
                                                  'minutes': 29, 'seconds': 0, 'startedAt': '18:31'})])
eq('[untrusted] card vs actual leaves it out and counts it: no -$122.40 gap from a misread card',
   (_vcv['compared'], _vcv['card'], _vcv['diff'], _vcv['flagged'], _vcv['untrusted']), (1, 12.0, 0.0, 0, 1))
ok_('[untrusted] ...and says so',
    '1 whose card was not trusted at the Took (suspect or doubted), left out'
    in '\n'.join(SR.card_vs_actual_text(_vcv)))
# ...and strategy.js times it no more than this file does (review, Dec
# 2026): sent with no actual minutes or miles, it is counted unmeasured, out
# of every actual figure there, its hold kept for section 6 and the overlap.
_vso = {o['id']: o for o in SR.strategy_orders(_vrep['orders'])}
eq('[untrusted] strategy_orders: no actual minutes or miles for it, its hold kept; the trusted order is timed',
   [(i, _vso[i]['actualMinutes'] is None, _vso[i]['actualMiles'] is None, _vso[i]['tookAt'] is not None,
     _vso[i]['endedAt'] is not None) for i in ('V1', 'V2')],
   [('V1', True, True, True, True), ('V2', False, True, True, True)])
_vsc = subprocess.run(['node', os.path.join(ROOT, 'tools', 'strategy.js')],
                      input=json.dumps({'offers': SR.strategy_offers(SR.read_journal(_vj)[0],
                                                                     _vrep['start'], _vrep['end']),
                                        'orders': list(_vso.values()), 'target': None}).encode('utf-8'),
                      stdout=subprocess.PIPE)
_vsj = json.loads(_vsc.stdout.decode('utf-8'))
eq('[untrusted] ...and strategy.js counts it unmeasured: one order timed of the two, no $690/hr in it',
   (_vsj['counts']['orders'], _vsj['counts']['unmeasured']), (2, 1))
eq('[untrusted] paid_cells prints the app\'s total and leaves paid less card blank: no -122.40',
   SR.paid_cells(dict(_vby['V1'], paid={'amount': 13.6, 'tipStatus': 'none'})),
   ('13.60', '', 'none', ''))
eq('[untrusted] a doubt alone is enough; with no reading, the order record\'s card or its doubt flag says it',
   [SR.untrusted_why({'pay': 136.0, 'doubt': 'rate'}, {}, None),
    SR.untrusted_why({}, {'pay': 9.0, 'suspect': True}, {'card': {}}),
    SR.untrusted_why({}, {'pay': 9.0}, {'flags': ['doubt: pay']}),
    SR.untrusted_why({'pay': 9.0}, {}, {'flags': ['doubt: pay']}),
    SR.untrusted_why({'pay': 9.0, 'suspect': False, 'doubt': None}, {}, None)],
   ['the reading was doubted: rate', 'the reading was marked suspect', 'the order record says doubt: pay',
    None, None])
# An amount read without its decimal point (earnings.js amountGuessed: an
# invented "S2210" guessed as $22.10 on a $10.00 card, the real line $2.10)
# is shown, never compared: the evidence day's figures do not move, and it
# is counted and said apart, as earnings.js rangeSummary counts it.
_cvg = SR.card_vs_actual(_evo + [_ev(10.0, 20, 22.10, 21, 0, '23:10', amountGuessed=True)])
eq('[card vs actual] a guessed amount is left out of compared, the totals, the flag and the widest gaps, and counted',
   (_cvg['compared'], _cvg['card'], _cvg['paid'], _cvg['diff'], _cvg['flagged'], len(_cvg['biggest']),
    _cvg['biggest'][0]['diff'], _cvg['guessed']),
   (6, 117.5, 118.61, 1.11, 2, 3, 3.0, 1))
ok_('[card vs actual] ...and the text says so',
    '1 amount read without the decimal point, left out' in '\n'.join(SR.card_vs_actual_text(_cvg)))
ok_('[card vs actual] ...a day whose only match is a guess still prints the section, saying why nothing was compared',
    '1 amount read without the decimal point, left out'
    in '\n'.join(SR.card_vs_actual_text(SR.card_vs_actual([_ev(10.0, 20, 22.10, 21, 0, '23:10',
                                                                  amountGuessed=True)]))))
eq('[paid] ...paid_cells prints a guessed amount and leaves paid less card blank',
   SR.paid_cells({'pay': 10.0, 'paid': {'amount': 22.10, 'tipStatus': 'none', 'amountGuessed': True}}),
   ('22.10', '', 'none', ''))
_gco = {'id': 'g1', 'app': 'uber', 'took': None, 'end': None, 'how': 'no Took', 'pay': 10.0,
        'cardMinutes': 20, 'cardMiles': 4.0, 'alongside': '?', 'reliable': False, 'notes': [],
        'paid': {'amount': 22.10, 'tipStatus': 'none', 'amountGuessed': True}}
_gcr = dict(zip(SR.RECORD_COLUMNS, SR.record_cells(_gco)))
eq('[paid] ...and the records CSV row says why in its notes',
   (_gcr['paid_total'], _gcr['paid_minus_card'], SR.GUESSED_NOTE in _gcr['notes']), ('22.10', '', True))
with open(os.path.join(ROOT, 'journal.html'), encoding='utf-8') as fh:
    _jpc = re.search(r'function paidCells\(rec\) \{.*?\n  \}', fh.read(), re.S)
ok_('[paid] ...and the offers page\'s paidCells, which this is held to word for word, does the same',
    _jpc and "card !== null && !e.amountGuessed ? f2(" in _jpc.group(0))
eq('[card vs actual] the records CSV\'s Uber side: status, start, finish, minutes, miles, extras, and the card '
   'against it in its own words',
   SR.uber_cells({'cardMinutes': 40, 'cardMiles': 11, 'paid': {
       'status': 'completed', 'startedAt': '15:13', 'finish': '15:57', 'minutes': 44, 'seconds': 50,
       'miles': 11.40, 'extras': {'surge': 1.25}}}),
   ('completed', '15:13', '15:57', '44.83', '11.40', 'surge 1.25', 'slower +4.83', 'as said +0.40'))
eq('[card vs actual] ...a canceled trip: its status and start, nothing to compare',
   SR.uber_cells({'cardMinutes': 25, 'cardMiles': 5, 'paid': {'status': 'canceled', 'startedAt': '17:30'}}),
   ('canceled', '17:30', '', '', '', '', '', ''))
_ptext = SR.text(SR.report(_pj, None, '2026-03-06'))
_pjson = json.dumps(SR.as_json(SR.report(_pj, None, '2026-03-06')))
eq('[paid] the text and the JSON name no place of it (its figures are the card-vs-actual section\'s; the places the CSV\'s)',
   [p for p in ('Pretend Pizza', 'Placeholder Ct', 'Faketown') if p in _ptext or p in _pjson], [])

# --- what $/hr to expect (--strategy, the owner's of 7 Nov) ----------------------
#
# Two invented evenings, 16 and 17 March, each the shape tests/strategy.test.js
# works by hand: fifty cards from 18:00 to 19:30 (30 at $12/hr, 15 at $24,
# 5 at $36, all 30 min), then three $10 orders of 20 card minutes back to
# back from 19:30, each put down by the GPS 30 minutes after its Took. Their
# own cards are read at the Took, with the order already in the car, so they
# are not a free driver's choices. One more card, $50, hidden by the driver.
# Over both days: ratio 1.5 from six reliable orders, and the best line $14 at
# 540 / (3 + 1.5 x 20) = $16.36 an hour on shift.
def _strategy_rows(day):
    rows = []
    kinds = [36 if i % 10 == 9 else 24 if i % 10 >= 6 else 12 for i in range(50)]
    start = at(18, 0, day=day)
    for i, k in enumerate(kinds):
        when = start + int(round(i * (90.0 / 49) * 60000))
        pay, miles = {12: (6.0, 3.0), 24: (12.0, 6.0), 36: (18.0, 6.0)}[k]
        rows.append(offer('s%d-%d' % (day, i), when, pay, 30, miles))
    for k in range(3):
        took = at(19, 30, day=day) + 1 + k * 30 * 60000
        oid = 's%d-o%d' % (day, k)
        rows += [offer(oid, took, 10.0, 20, 5.0), mark(oid, took, True),
                 dict(drop(oid, took + 30 * 60000, by='gps'), acceptedAt=took)]
    hid = 's%d-hidden' % day
    rows += [offer(hid, at(18, 45, day=day), 50.0, 30, 5.0),
             {'v': 1, 'kind': 'mark', 'id': hid, 'at': at(18, 46, day=day), 'hidden': True}]
    return rows


_sj = os.path.join(work, 'strategy.jsonl')
with open(_sj, 'w') as fh:
    for r in _strategy_rows(16) + _strategy_rows(17):
        fh.write(json.dumps(r) + '\n')
_sread = SR.read_journal(_sj)
_sreps = [SR.report(_sj, None, d, read=_sread) for d in ('2026-03-16', '2026-03-17')]
_st = SR.strategy(_sread[0], _sreps)
eq('[strategy] the hand-worked answer: six timed orders at 1.5x, best $14 at $16.36 on shift, flat to $24',
   (_st['counts']['timed'], _st['actual']['all']['ratio'], _st['curve']['best']['T'],
    _st['curve']['best']['value'], _st['curve']['best']['to']), (6, 1.5, 14, 16.36, 24))
eq('[strategy] a card the driver hid is no offer; the orders\' own cards, read in the car, are not free',
   (_st['counts']['offers'], _st['counts']['free'], _st['counts']['held']), (106, 100, 6))
_sin = {'offers': SR.strategy_offers(_sread[0], _sreps[0]['start'], _sreps[-1]['end']),
        'orders': SR.strategy_orders([o for rep in _sreps for o in rep['orders']]), 'target': None}
_child = subprocess.run(['node', os.path.join(ROOT, 'tools', 'strategy.js')],
                        input=json.dumps(_sin).encode('utf-8'), stdout=subprocess.PIPE)
eq('[strategy] one computation: what the report prints is strategy.js\'s over this file\'s orders',
   json.loads(_child.stdout.decode('utf-8'))['lines'], _st['lines'])
# An order this file would not time is not timed there either: B of the
# invented evening above was put down by the GPS (reliable), C replaced.
_so = {o['id']: o for o in SR.strategy_orders(rep['orders'])}
eq('[strategy] only a reliable order carries minutes; every order carries its hold',
   (_so['B']['actualMinutes'] is not None, _so['C']['actualMinutes'], _so['C']['endedAt'] is not None,
    _so['M']['endedAt'] == by['M'].get('expiredAt')), (True, None, True, True))
# A pair only the overlap shows (review, Dec 2026): T1 taken 18:00 and
# Dropped 18:30, T2 taken 18:10 and Dropped 18:40, neither drop row saying two
# were carried (T2's drop came after T1 had gone, T1's from a build before
# the field). Both clocks ran over 18:10-18:30, so both go to strategy.js as
# carried together, and strategy.js counts both.
_ovj = os.path.join(work, 'overlap.jsonl')
with open(_ovj, 'w') as fh:
    for r in [offer('T1', at(18, 0, day=18), 12.0, 25, 5.0), mark('T1', at(18, 0, 10, day=18), True),
              offer('T2', at(18, 10, day=18), 11.0, 25, 5.0), mark('T2', at(18, 10, 10, day=18), True),
              drop('T1', at(18, 30, day=18)), drop('T2', at(18, 40, day=18), carried=1),
              offer('T3', at(19, 30, day=18), 9.0, 20, 4.0), mark('T3', at(19, 30, 10, day=18), True),
              drop('T3', at(19, 52, day=18), carried=1)]:
        fh.write(json.dumps(r) + '\n')
_ovrep = SR.report(_ovj, None, '2026-03-18')
_ovs = {o['id']: o for o in SR.strategy_orders(_ovrep['orders'])}
eq('[together] an overlap-only pair: both orders go to strategy.js together, the lone order after them does not',
   [(i, _ovs[i].get('together'), _ovs[i]['carried']) for i in ('T1', 'T2', 'T3')],
   [('T1', True, 2), ('T2', True, 2), ('T3', False, 1)])
eq('[together] ...the premise: no drop row says two, the overlap does',
   [(o['id'], o['carried'], o['alongside']) for o in _ovrep['orders']],
   [('T1', None, 'yes'), ('T2', 1, 'yes'), ('T3', 1, 'no')])
_ovc = subprocess.run(['node', os.path.join(ROOT, 'tools', 'strategy.js')],
                      input=json.dumps({'offers': SR.strategy_offers(SR.read_journal(_ovj)[0],
                                                                     _ovrep['start'], _ovrep['end']),
                                        'orders': list(_ovs.values()), 'target': None}).encode('utf-8'),
                      stdout=subprocess.PIPE)
eq('[together] ...and strategy.js counts both of the pair as carried together',
   json.loads(_ovc.stdout.decode('utf-8'))['counts']['together'], 2)
code_s, out_s = run(['--journal', _sj, '--day', '2026-03-16', '--to', '2026-03-17', '--strategy'])
ok_('[strategy] --to: the section alone over the range, its lines and the curve (%r)' % out_s[:60],
    code_s == 0 and out_s.startswith('What $/hr to expect, 2026-03-16 to 2026-03-17')
    and 'Holding out for cards at $14+/hr gave the best shift rate in your record: about $16.36/hr' in out_s
    and re.search(r'^    \$14 +\+ +40 offers  gross \$16\.36', out_s, re.M) is not None)
ok_('[strategy] ...and it prints no place', 'Nowhere' not in out_s and 'Example' not in out_s
    and 'Imaginary' not in out_s and '12.34' not in out_s)
code_s1, out_s1 = run(['--journal', _sj, '--day', '2026-03-16', '--strategy'])
ok_('[strategy] one day: the report as ever, the section after it, saying one shift day is not enough',
    code_s1 == 0 and out_s1.startswith('Shift of 2026-03-16')
    and '\nWhat $/hr to expect, 2026-03-16 (' in out_s1
    and 'Holding out for a line: not enough yet' in out_s1)
code_sj, out_sj = run(['--journal', _sj, '--day', '2026-03-16', '--to', '2026-03-17', '--strategy',
                       '--json'])
_sjo = json.loads(out_sj)
eq('[strategy] --json carries the whole answer',
   (_sjo['from'], _sjo['to'], _sjo['strategy']['curve']['best']['T']),
   ('2026-03-16', '2026-03-17', 14))
eq('[strategy] without node the section says so and nothing else changes',
   SR.strategy_text(SR.strategy(_sread[0], _sreps, node=os.path.join(work, 'no-such-node')),
                    'a', 'a')[1][:41],
   '  not worked out: tools/strategy.js did n')
with contextlib.redirect_stderr(io.StringIO()):
    try:
        run(['--journal', _sj, '--day', '2026-03-16', '--strategy', '--csv'])
        _s_refused = False
    except SystemExit:
        _s_refused = True
ok_('[strategy] ...and it is text or --json, never the CSV', _s_refused)
ok_('[strategy] the phone\'s shift page never asks for it: server.js runs this file without it',
    '--strategy' not in _srv)
# Uber's acceptance rate (the owner, 15 Nov 2026; strategy.js section 6): the
# same two evenings, read as Uber's cards off their text (the journal's rows
# carry no `app`), their Exclusive tag not read and so counted. The last 100
# of the 106 Uber requests hold the six Took'd orders. With a `gold` row (the
# offers page's Gold card): its goal and Uber's own figures, typed.
_sg = SR.strategy(_sread[0], _sreps)
eq('[strategy gold] the rig\'s last 100 Uber requests, six accepted, every tag unread and counted',
   (_sg['gold']['rig']['n'], _sg['gold']['rig']['accepted'], _sg['gold']['rig']['tagged'], _sg['gold']['goal']),
   (100, 6, 0, 0.25))
_sgj = os.path.join(work, 'strategy-gold.jsonl')
with open(_sgj, 'w') as fh:
    for r in _strategy_rows(16) + _strategy_rows(17) + [
            {'v': 1, 'kind': 'gold', 'id': 'gold', 'seq': at(23, 0, day=17), 'at': at(23, 0, day=17), 'goal': 30,
             'uber': {'requests': 100, 'accepted': 9, 'declined': 91, 'last10': 2, 'read': 'typed'}}]:
        fh.write(json.dumps(r) + '\n')
code_g, out_g = run(['--journal', _sgj, '--day', '2026-03-16', '--to', '2026-03-17', '--strategy'])
ok_('[strategy gold] --strategy prints the acceptance lines: as the rig saw it, Uber\'s typed figures, the goal '
    'set, the path and Uber Pro\'s own terms',
    code_g == 0 and 'Uber acceptance, as the rig saw it: accepted 6 of the last 100 exclusive requests (6%)' in out_g
    and "Uber's own screen (typed): 9 of 100 exclusive requests (9%), 91 declined; 2/10" in out_g
    and 'The goal is 30%. From Uber\'s 9 of 100 (9%)' in out_g and "Check Uber Pro's own terms" in out_g)
_spo = SR.strategy_orders([{'id': 'Q1', 'took': None, 'how': 'accepted on the phone', 'app': 'uber', 'reliable': False},
                           dict(_ph[0])])
eq('[strategy gold] an order accepted on the phone goes to strategy.js as an accept with no hold; one Uber timed '
   'keeps its card\'s moment as before',
   [(o['id'], o['tookAt'], o.get('how')) for o in _spo], [('Q1', None, 'phone'), ('P9', _ph[0]['offered'], None)])

# --- store waits from the stop pattern (the owner, 7 Nov 2026) ---------------
#
# "I seemed to spend too long waiting for orders that reduced how much I could
# make substantially": that night's report measured one store, because a wait
# was measured only at a pinned pickup's GPS visit and 6 of 9 pickups were
# unpinned. A pickup with no GPS visit is now timed off the stop pattern.
# Invented evening, the 12th, the same invented line of latitude as above:
#
#   W1 uber $8.14 14 min, Larkspur Tacos, unpinned. Took 18:00; a 90 s light
#      at 18:02 (under 2 min: not a store); the store 18:05-18:21:48 (16.8
#      min); its door 18:28-18:31; Drop 18:31:36 (31.6 min against 14).
#   W2 dd   $9.00 20 min, Wren Noodles, unpinned. Took 18:40, with W3 taken
#      18:41: Example Grill 18:45-18:51 (W3's pinned pickup, its GPS visit
#      at 18:52), Wren Noodles 18:55-19:04 (9 min), W2's door 19:10-19:13,
#      Drop 19:13; W3's door 19:18-19:21:30, GPS drop.
#   W4 dd   $12.00 30 min, a batch: its record's card names Larkspur Tacos
#      and Wren Noodles, neither pinned. Took 19:40: Larkspur 19:45-19:52
#      (7 min), Wren 19:56-20:08 (12 min), the door 20:15-20:18, Drop.
#   W5 uber $6.00 12 min, Larkspur Tacos with no stop of 2 min anywhere
#      before its door (Took 20:30, a 100 s stop, the door 20:40-20:43, Drop).
_W = lambda h, m, s=0: at(h, m, s, day=12)                    # noqa: E731
_WPICK = {'W1': 'Larkspur Tacos (12 Oak Rd)', 'W2': 'Wren Noodles',
          'W3': 'Example Grill (5 Elm St)', 'W4': 'Larkspur Tacos', 'W5': 'Larkspur Tacos (12 Oak Rd)'}


def _woffer(oid, when, pay, minutes, miles, app='uber'):
    r = offer(oid, when, pay, minutes, miles, app=app)
    r['pickup'] = _WPICK[oid]
    r['text'] = r['text'].replace(PICKUP, _WPICK[oid])
    return r


_wrows = [
    _woffer('W1', _W(17, 59, 50), 8.14, 14, 4.0), mark('W1', _W(18, 0), True),
    drop('W1', _W(18, 31, 36)),
    _woffer('W2', _W(18, 39, 50), 9.00, 20, 4.0, app='dd'), mark('W2', _W(18, 40), True),
    _woffer('W3', _W(18, 40, 50), 7.00, 25, 5.0), mark('W3', _W(18, 41), True),
    {'v': 1, 'kind': 'visit', 'at': _W(18, 52), 'id': 'W3@1#0', 'seq': _W(18, 52),
     'holdId': 'W3@1', 'pickup': 0, 'by': 'gps'},
    drop('W2', _W(19, 13), carried=2), drop('W3', _W(19, 21, 30), by='gps'),
    _woffer('W4', _W(19, 39, 50), 12.00, 30, 6.0, app='dd'), mark('W4', _W(19, 40), True),
    _woffer('W5', _W(20, 29, 50), 6.00, 12, 2.0), mark('W5', _W(20, 30), True),
    drop('W5', _W(20, 43, 30)),
]
_w4 = record('W4', _W(19, 40), _W(20, 18, 30), 'drop', pay=12.0, minutes=30, miles=6.0)
_w4['card']['stores'] = ['Larkspur Tacos', 'Wren Noodles']
_w4['pickups'] = [{'name': 'Larkspur Tacos', 'visited': False, 'pinned': None},
                  {'name': 'Wren Noodles', 'visited': False, 'pinned': None}]
_w4['pinning'] = {'end': {'by': None, 'why': 'no house number'},
                  'pickups': {'pinned': 0, 'why': "not inside the card's reach"}}
_wrows.append(_w4)
_wj = os.path.join(work, 'waits.jsonl')
with open(_wj, 'w') as fh:
    for r in _wrows:
        fh.write(json.dumps(r) + '\n')


def _wtrack(segs):
    """[(t, lat, lon, eph, speed)] at one a second off [(from, to, speed)]:
    speed 0 is the car standing, with a parked receiver's two metres of
    wander; anything else is driving east at that many m/s."""
    pts, pos = [], 0.0
    for t0, t1, v in segs:
        for t in range(t0 // 1000, t1 // 1000):
            if v:
                pts.append((t, LAT0, lon_at(pos), 8.0, v))
                pos += v
            else:
                pts.append((t, LAT0, lon_at(pos + (2.0 if t % 2 else -2.0)), 8.0, 0.0))
    return pts


_WSEGS = [(_W(17, 58), _W(18, 0), 0), (_W(18, 0), _W(18, 2), 12),
          (_W(18, 2), _W(18, 3, 30), 0),                       # a 90 s light
          (_W(18, 3, 30), _W(18, 5), 12), (_W(18, 5), _W(18, 21, 48), 0),   # Larkspur, 16.8
          (_W(18, 21, 48), _W(18, 28), 12), (_W(18, 28), _W(18, 31, 36), 0),   # W1's door
          (_W(18, 31, 36), _W(18, 45), 12), (_W(18, 45), _W(18, 51), 0),     # Example Grill
          (_W(18, 51), _W(18, 55), 12), (_W(18, 55), _W(19, 4), 0),          # Wren, 9
          (_W(19, 4), _W(19, 10), 12), (_W(19, 10), _W(19, 13), 0),          # W2's door
          (_W(19, 13), _W(19, 18), 12), (_W(19, 18), _W(19, 21, 30), 0),     # W3's door
          (_W(19, 21, 30), _W(19, 45), 12), (_W(19, 45), _W(19, 52), 0),     # Larkspur, 7
          (_W(19, 52), _W(19, 56), 12), (_W(19, 56), _W(20, 8), 0),          # Wren, 12
          (_W(20, 8), _W(20, 15), 12), (_W(20, 15), _W(20, 18, 30), 0),      # W4's door
          (_W(20, 18, 30), _W(20, 33), 12), (_W(20, 33), _W(20, 34, 40), 0),  # 100 s
          (_W(20, 34, 40), _W(20, 40), 12), (_W(20, 40), _W(20, 43, 30), 0),  # W5's door
          (_W(20, 43, 30), _W(20, 50), 12)]
_wgps = os.path.join(work, 'waits-gps')
os.mkdir(_wgps)
with open(os.path.join(_wgps, '2026-03-12_1758.jsonl'), 'w') as fh:
    for p in _wtrack(_WSEGS):
        fh.write(stamped(p[0], tpv(*p)))
_wrep = SR.report(_wj, _wgps, '2026-03-12')
_wby = {o['id']: o for o in _wrep['orders']}
# Whole minutes: a stop takes in the car's last seconds rolling up and its first
# pulling away, within STOP_M (totals()' own note), a few seconds either side.
_wsaid = lambda oid: [(w['store'], round(w['minutes']), w['from'])            # noqa: E731
                      for w in _wby[oid]['pickupWaits']]
eq('[stop waits] an unpinned pickup is timed off the first stop of 2 min or more after the '
   'Took: the 90 s light before it is not a store, the door after it is not either',
   _wsaid('W1'), [('Larkspur Tacos', 17, 'stops')])
eq('[stop waits] a stop at another order\'s pinned pickup (its GPS visit there) is that '
   'order\'s, so the first stop that is this order\'s is its store',
   _wsaid('W2'), [('Wren Noodles', 9, 'stops')])
eq('[stop waits] ...and the pinned pickup is timed at its GPS visit, as ever',
   _wsaid('W3'), [('Example Grill', 6, 'visit')])
eq('[stop waits] a batch: one stop per pickup, in the order the record lists the stores',
   _wsaid('W4'), [('Larkspur Tacos', 7, 'stops'), ('Wren Noodles', 12, 'stops')])
eq('[stop waits] no stop of 2 min or more before the door is no wait, and says why — never '
   'the door put to the store',
   (_wsaid('W5'), _wby['W5']['pickupWaitWhy']),
   ([], "no stop of 2 min or more between its Took and its door that was not another order's"))
_wst = {g['store']: g for g in SR.waits(_wrep['orders'])['stores']}
eq('[stop waits] by store: n, the GPS visits and the stop pattern counted apart, the median '
   'and the worst',
   sorted((k, g['n'], g['visits'], g['stopWaits'], round(g['median']), round(g['worst']))
          for k, g in _wst.items()),
   [('Example Grill', 1, 1, 0, 6, 6), ('Larkspur Tacos', 2, 0, 2, 12, 17),
    ('Wren Noodles', 2, 0, 2, 11, 12)])
_wt = _wrep['waitTotals']
near('[stop waits] the shift\'s time at stores: every wait, each stop once',
     _wt['waitSeconds'] / 60.0, 16.8 + 9 + 6 + 7 + 12, 0.5)
near('[stop waits] ...as a share of the time the rig was on (17:58 to 20:50)',
     _wt['share'], (16.8 + 9 + 6 + 7 + 12) / (172 - 1 / 60.0), 0.004)
eq('[stop waits] what waits cost: the reliable orders with a wait and card minutes, their '
   'pay over the card\'s minutes against over the clock, the minutes split into waiting and '
   'the rest',
   (_wt['cost']['orders'], round(_wt['cost']['cardMinutes']), round(_wt['cost']['waitMinutes']),
    round(_wt['cost']['cardPerHour'], 2)),
   (4, 14 + 20 + 25 + 30, round(16.8 + 9 + 6 + 7 + 12),
    round((8.14 + 9 + 7 + 12) / ((14 + 20 + 25 + 30) / 60.0), 2)))
_wtext = SR.text(_wrep)
_wsec2 = _wtext[_wtext.index('Restaurant waits'):_wtext.index('Pinning')]
ok_('[stop waits] the text: each store with its waits, how they were found, median and worst '
    '(%r)' % _wsec2,
    re.search(r'\n  Larkspur Tacos  2 waits \(2 from the stop pattern\)  median 1[12]\.\d min  '
              r'worst 16\.[89] min\n', _wsec2)
    and '  Example Grill   1 wait (1 at a GPS visit)  median 6.0 min  worst 6.0 min\n' in _wsec2)
ok_('[stop waits] ...a line per order with its pickup wait, and its card against the clock '
    'split into waiting and the rest, $/hr both ways',
    re.search(r'\n    #1 Larkspur Tacos 16\.[89] min \(from the stop pattern\); card 14 min, '
              r'took 31\.6: 16\.[89] waiting at the store, 14\.[78] the rest; card \$34\.89/hr, '
              r'actual \$15\.46/hr\n', _wsec2)
    and re.search(r'\n    #4 Larkspur Tacos 7\.\d min \(from the stop pattern\); Wren Noodles '
                  r'12\.\d min \(from the stop pattern\); card 30 min', _wsec2))
ok_('[stop waits] ...the shift\'s minutes at stores and their share, and what waits cost',
    re.search(r'\n  time spent waiting at stores: 51 min of the 2 h 52 min the rig was on '
              r'\(30%\)\n', _wsec2)
    and '  what waits cost, over the 4 reliable orders with a wait' in _wsec2)
_wjs = SR.as_json(_wrep)
eq('[stop waits] the --json carries the minutes and how found, and no store name',
   ([w for o in _wjs['orders'] for w in o['pickupWaits']][:2],
    'Larkspur' in json.dumps(_wjs), 'Wren' in json.dumps(_wjs)),
   ([{'n': 1, 'minutes': _wby['W1']['pickupWaits'][0]['minutes'], 'from': 'stops'},
     {'n': 1, 'minutes': _wby['W2']['pickupWaits'][0]['minutes'], 'from': 'stops'}], False, False))
ok_('[stop waits] no coordinate in the text or the --json',
    not re.findall(r'12\.34|45\.67', _wtext + json.dumps(_wjs)))
# With no log here, the server's own stop pattern on the order record
# (server.js orderPickups' `stop`), where it kept one, and said so.
_w4r = dict(_w4, pickups=[dict(_w4['pickups'][0], stop={'from': _W(19, 45), 's': 420}),
                          dict(_w4['pickups'][1])])
_wj2 = os.path.join(work, 'waits-rec.jsonl')
with open(_wj2, 'w') as fh:
    for r in _wrows[:-1] + [_w4r]:
        fh.write(json.dumps(r) + '\n')
_wnolog = {o['id']: o for o in SR.report(_wj2, None, '2026-03-12')['orders']}
eq('[stop waits] with no GPS log, the record\'s stop where it has one; the other pickup '
   'unmeasured and said',
   ([(w['store'], w['minutes'], w['from']) for w in _wnolog['W4']['pickupWaits']],
    _wnolog['W4']['pickupWaitWhy'], _wnolog['W1']['pickupWaits']),
   ([('Larkspur Tacos', 7.0, 'record')], 'no GPS log here, and no stop on the order record', []))

# --- the night in figures (review, Dec 2026) ------------------------------------
#
# An invented two-order shift on the 20th, on the same invented line of
# latitude, the rig rating at $0.30/mi:
#
#   18:00-18:10 parked where the log began    18:10-18:20 driving, 6,000 m
#   N1 uber $15.00 30 min 8 mi, Took 18:20: 3,000 m, the store 18:25-18:35,
#      9,000 m, Drop 18:50                     18:50-19:00 driving, 6,000 m
#   N2 uber $10.00 20 min 5 mi, Took 19:00: 12,000 m, Drop 19:20
#   19:20-19:30 driving, 6,000 m             19:30-19:40 parked, rig off
#
# By hand: on 18:00, off 19:40, no gap: 1 h 40 min. Cards $25.00 over 2,
# $15.00/hr. 42,000 m driven (26.10 mi), 24,000 with an order held, so
# 18,000 (11.18 mi, 43%) with none. Net ($25.00 - 0.30 x 26.10) / 1.667 h =
# $10.30/hr. Time: 6,000 s less the holds' 1,800 + 1,200 is 50 min with no
# order held; 10 at the store; 40 with an order otherwise.
# N1's trip matched at $17.50; N2's at "$40.00" read without its decimal.
def _night_points():
    pts, pos = [], 0.0
    s = lambda h, m, sec=0: at(h, m, sec, day=20) // 1000         # noqa: E731

    def hold(t0, t1):
        for t in range(t0, t1):
            pts.append((t, LAT0, lon_at(pos + (2.0 if t % 2 else -2.0)), 8.0, 0.0))

    def drive(t0, t1, speed):
        nonlocal pos
        for t in range(t0, t1):
            pts.append((t, LAT0, lon_at(pos), 8.0, speed))
            pos += speed
    hold(s(18, 0), s(18, 10))
    drive(s(18, 10), s(18, 20), 10.0)
    drive(s(18, 20), s(18, 25), 10.0)
    hold(s(18, 25), s(18, 35))
    drive(s(18, 35), s(19, 20), 10.0)
    drive(s(19, 20), s(19, 30), 10.0)
    hold(s(19, 30), s(19, 40) + 1)
    return pts


_ndir = os.path.join(work, 'nightlog')
os.mkdir(_ndir)
with open(os.path.join(_ndir, '2026-03-20_1800.jsonl'), 'w') as fh:
    for p in _night_points():
        fh.write(stamped(p[0], tpv(*p)))
_N = lambda h, m, s=0: at(h, m, s, day=20)                         # noqa: E731
_nrows = [dict(offer('N1', _N(18, 19, 50), 15.0, 30, 8.0), costPerMile=0.3), mark('N1', _N(18, 20), True),
          drop('N1', _N(18, 50)),
          dict(offer('N2', _N(18, 59, 50), 10.0, 20, 5.0), costPerMile=0.3), mark('N2', _N(19, 0), True),
          drop('N2', _N(19, 20))]
_nj = os.path.join(work, 'night.jsonl')
_nearn = [dict(earning('n1', 'N1', _N(18, 20), 17.50, None, _N(22, 0), card=15.0), date='2026-03-20'),
          dict(earning('n2', 'N2', _N(19, 0), 40.00, None, _N(22, 0), card=10.0), date='2026-03-20',
               amountGuessed=True)]
with open(_nj, 'w') as fh:
    for r in _nrows + _nearn:
        fh.write(json.dumps(r) + '\n')
_nrep = SR.report(_nj, _ndir, '2026-03-20')
_nf = _nrep['night']
eq('[night] the cards: $25.00 over the two orders; the app $17.50 over the one matched, the guess left out',
   (_nf['card'], _nf['cardN'], _nf['paid'], _nf['paidN'], _nf['guessed']), (25.0, 2, 17.5, 1, 1))
eq('[night] hours on shift: rig on to rig off by the GPS log, no gaps', (_nf['onSeconds'], _nf['gapSeconds']),
   (6000, 0.0))
near('[night] gross $/hr: the cards over those hours', _nf['grossPerHour'], 15.0, 1e-9)
eq('[night] ...both orders taken while the log ran, so none is said to read high', _nf['outside'], 0)
eq('[night] the invented evening of the 3rd: its log ends at 19:20, so the orders taken after it (E, F, M, L, '
   'K) and the one with no Took (G) are in the cards and not the hours, counted',
   (rep['night']['cardN'], rep['night']['outside']), (10, 6))
ok_('[night] ...and the text says it reads high by them',
    '6 of the orders taken outside rig on to rig off or with no Took: their pay is in, their time is not, '
    'so it reads high' in SR.text(rep))
near('[night] GPS miles, the totals\' own', _nf['miles'], 42000 / 1609.344, 0.05)
near('[night] ...of them driven with no order held', _nf['freeMiles'], 18000 / 1609.344, 0.05)
near('[night] ...as a share', _nf['freeShare'], 18.0 / 42, 0.005)
near('[night] net $/hr: the cards less $0.30 on every GPS mile, over the hours', _nf['netPerHour'],
     (25.0 - 0.3 * 42000 / 1609.344) / (6000 / 3600.0), 0.02)
eq('[night] ...at the rig\'s own setting, off the day\'s offer rows', _nf['costPerMile'], 0.3)
near('[night] time with no order held: the 6,000 s less the holds\' 3,000', _nf['split']['free'], 3000, 1)
near('[night] ...at the store', _nf['split']['stores'], 600, 15)
near('[night] ...and with an order otherwise; the three make the hours on shift',
     _nf['split']['free'] + _nf['split']['stores'] + _nf['split']['withOrder'], 6000, 1e-6)
_ntext = SR.text(_nrep)
_nblock = _ntext[_ntext.index('The night in figures'):_ntext.index('Shift totals')]
ok_('[night] one block at the top of the text, before the totals (%r)' % _nblock,
    '  gross (cards)    $25.00 over 2 orders\n' in _nblock
    and '  paid (the app)   $17.50 over the 1 order an earnings screenshot was matched to; 1 amount read '
        'without the decimal point, left out\n' in _nblock
    and '  hours on shift   1 h 40 min, rig on to rig off by the GPS log\n' in _nblock
    and '  gross $/hr       $15.00, the cards over those hours\n' in _nblock
    and '  GPS miles        26.1 by the GPS log (miles in a gap in the log not counted), 43% of them (11.2) '
        'driven with no order held\n' in _nblock
    and "  net $/hr         $10.30 after $0.30/mi, the rig's own cost setting, on every GPS mile" in _nblock
    and '  time             50 min waiting with no order, 10 min at stores, 40 min with an order otherwise'
        in _nblock)
ok_('[night] ...a description: no line says what to take, and no place or coordinate',
    not re.search(r'should|declin|accept|target|Imaginary|Nowhere|Example|12\.34|45\.67', _nblock, re.I))
_njs = SR.as_json(_nrep)
eq('[night] the JSON carries the same figures', _njs['night'], _nf)
ok_('[night] ...numbers, counts and a reason, and no place in them',
    not re.search(r'Imaginary|Nowhere|Example|Pretend|Faketown|12\.34|45\.67', json.dumps(_njs['night'])))
_nnolog = SR.report(_nj, None, '2026-03-20')
_nnt = SR.text(_nnolog)
eq('[night] no GPS log: the cards and the app still, no hours, no $/hr, no net, and why',
   (_nnolog['night']['card'], _nnolog['night']['onSeconds'], _nnolog['night']['grossPerHour'],
    _nnolog['night']['netPerHour'], _nnolog['night']['netWhy']),
   (25.0, None, None, None, 'no GPS log for the day, so no hours on shift and no GPS miles'))
ok_('[night] ...and the text says so',
    '  hours on shift   none: no GPS log for the day, so no hours on shift and no GPS miles, so no $/hr and '
    'no GPS net' in _nnt)
_nnocost = os.path.join(work, 'night-nocost.jsonl')
with open(_nnocost, 'w') as fh:
    for r in _nrows + _nearn:
        fh.write(json.dumps({k: v for k, v in r.items() if k != 'costPerMile'}) + '\n')
_nnc = SR.report(_nnocost, _ndir, '2026-03-20')['night']
eq('[night] no cost per mile on the day\'s offers: gross only, and why',
   (round(_nnc['grossPerHour'], 2), _nnc['netPerHour'], _nnc['netWhy']),
   (15.0, None, "no cost per mile on the day's offer rows"))
eq('[night] an untrusted card and a trip canceled on the phone are left out of the cards and counted',
   [(f['card'], f['cardN'], f['untrusted'], f['canceled']) for f in [SR.shift_figures({'orders': [
       {'pay': 15.0}, {'pay': 136.0, 'untrusted': 'the reading was marked suspect'},
       {'pay': 9.0, 'paid': {'status': 'canceled', 'amount': 3.0}}]})]],
   [(15.0, 1, 1, 1)])
_nu = SR.shift_figures({'orders': [
    {'pay': 15.0, 'notes': []},
    {'pay': 9.0, 'notes': ['unreliable: put down with #1 within 113 s of its Took; 1.9 min against '
                           "the card's 20 is that order's Drop, not this one's delivery"]},
    {'pay': 7.0, 'notes': ['unreliable: put down by the next Took, so its end is that Took, not a delivery']}]})
eq('[night] an unreliable order\'s pay is in the cards, and counted beside them',
   (_nu['card'], _nu['cardN'], _nu['unreliable']), (31.0, 3, 2))
ok_('[night] ...and the text says how many, and that one may not have been delivered',
    '; 2 of them unreliable (replaced, expired, no end, put down too soon or never driven), their pay '
    'in though one may not have been delivered' in '\n'.join(SR.night_text(_nu)))
_nneg = dict(_nf, netPerHour=-3.2)
ok_('[night] a net $/hr below nothing prints its sign before the dollar: -$3.20, not $-3.20',
    any(l.startswith('  net $/hr         -$3.20 after') for l in SR.night_text(_nneg))
    and '$-' not in '\n'.join(SR.night_text(_nneg)))
eq('[night] ...and a net a hair under nothing is $0.00', SR._usd(-0.001), '$0.00')
with open(os.path.join(ROOT, 'shift.html'), encoding='utf-8') as fh:
    _shtml = fh.read()
ok_('[night] shift.html draws the block, first, from the report\'s own figures',
    '<section id="night"' in _shtml and _shtml.index('id="night"') < _shtml.index('id="totals"')
    and 'rep.night' in _shtml and 'netWhy' in _shtml)

# --- the drive tally (Dec 2026) -------------------------------------------------
#
# The rig's own `kind: 'drive'` rows (rpi/scan_pi.py drive_row), one every five
# minutes, carrying counts and no position. The same invented evening of the
# 20th, 18:00-19:40, twenty windows of 300 s, the figures chosen so the sums
# are known:
#
#   18:00-18:10 parked        2 x (0 mi, 300 s stopped)
#   18:10-18:20 driving       2 x (1.2 mi, 300 s moving)
#   18:20-18:50 N1 held       6 x (1.0 mi held, 240 s moving, 60 s stopped held)
#   18:50-19:00 driving       2 x (1.2 mi, 300 s moving)
#   19:00-19:20 N2 held       4 x (1.5 mi held, 300 s moving)
#   19:20-19:30 driving       2 x (1.0 mi, 280 s moving, 20 s with no fix)
#   19:30-19:40 parked        2 x (0 mi, 300 s stopped)
#
# By hand: 18.8 mi, 12.0 with an order held, 6.8 (36%) with none; moving
# 4,400 s; stopped 1,560 s, 360 of them with an order, so 1,200 s (20 min)
# waiting; 40 s with no fix; held 3,000 s. By hour: 18:00 twelve windows,
# 10.8 mi, 6.0 held; 19:00 eight, 8.0 mi, 6.0 held. Net against the log's
# hours: ($25.00 - 0.30 x 18.8) / 1 h 40 min = $11.62/hr.
def _drow(i, miles=0.0, held_mi=0.0, moving=0, stopped=0, stopped_held=0, held=0, no_fix=0):
    began = _N(18, 0) + i * 300000
    return {'v': 1, 'kind': 'drive', 'at': began + 300000, 'id': 'drive-%d' % (began + 300000),
            'seq': 1, 'from': began, 'miles': miles, 'milesHeld': held_mi, 'moving': moving,
            'stopped': stopped, 'stoppedHeld': stopped_held, 'held': held, 'noFix': no_fix}


_drows = ([_drow(i, stopped=300) for i in (0, 1)]
          + [_drow(i, miles=1.2, moving=300) for i in (2, 3)]
          + [_drow(i, miles=1.0, held_mi=1.0, moving=240, stopped=60, stopped_held=60, held=300)
             for i in range(4, 10)]
          + [_drow(i, miles=1.2, moving=300) for i in (10, 11)]
          + [_drow(i, miles=1.5, held_mi=1.5, moving=300, held=300) for i in range(12, 16)]
          + [_drow(i, miles=1.0, moving=280, no_fix=20) for i in (16, 17)]
          + [_drow(i, stopped=300) for i in (18, 19)])
# ...and three that must not count: the last window written twice (journal.py
# appends a row again when the fsync after it raised), one with a figure that
# is not a number of nothing or more, and one of the day before.
_dbad = [dict(_drows[-1]), dict(_drow(20, miles=-3.0, moving=300), id='drive-bad'),
         dict(_drow(0, miles=50.0, moving=300), id='drive-yesterday', at=_N(18, 5) - 86400000,
              **{'from': _N(18, 0) - 86400000})]
_ndj = os.path.join(work, 'night-drive.jsonl')
with open(_ndj, 'w') as fh:
    for r in _nrows + _nearn + _drows + _dbad:
        fh.write(json.dumps(r) + '\n')
_ndrep = SR.report(_ndj, _ndir, '2026-03-20')
_nd = _ndrep['drive']
eq('[drive] the day\'s tally summed: twenty windows of 300 s, the copy and the bad rows not among them',
   (_nd['windows'], _nd['seconds'], _nd['first'], _nd['last']), (20, 6000.0, _N(18, 0), _N(19, 40)))
eq('[drive] ...its miles, held miles and seconds as built',
   tuple(round(_nd[k], 6) for k in SR.DRIVE_FIELDS), (18.8, 12.0, 4400, 1560, 360, 3000, 40))
eq('[drive] ...and by the hour each window began in, in the day\'s order',
   [(h, b['windows'], round(b['miles'], 6), round(b['milesHeld'], 6)) for h, b in _nd['hours'].items()],
   [('18:00', 12, 10.8, 6.0), ('19:00', 8, 8.0, 6.0)])
_ndf = _ndrep['night']
eq('[drive] the night\'s miles come from the tally where the day has one; the hours from the log still',
   (_ndf['milesFrom'], _ndf['hoursFrom'], round(_ndf['miles'], 6), round(_ndf['freeMiles'], 6),
    round(_ndf['freeShare'], 6), _ndf['onSeconds']),
   ('drive tally', 'GPS log', 18.8, 6.8, round(6.8 / 18.8, 6), 6000))
eq('[drive] ...the minutes stopped waiting (no order held), stopped with one, and with no fix',
   (_ndf['stoppedWaiting'], _ndf['stoppedHeld'], _ndf['noFix']), (1200.0, 360.0, 40.0))
near('[drive] ...and the net on the tally\'s miles', _ndf['netPerHour'], (25.0 - 0.3 * 18.8) / (6000 / 3600.0),
     1e-9)
eq('[drive] the night without a tally keeps the log\'s miles, and says whose', (_nf['milesFrom'],
   _nf['hoursFrom'], _nf['stoppedWaiting']), ('GPS log', 'GPS log', None))
_ndt = SR.text(_ndrep)
ok_('[drive] the text says where the miles came from, and the stops (%r)'
    % _ndt[_ndt.index('GPS miles'):_ndt.index('GPS miles') + 300],
    "  GPS miles        18.8 by the drive tally (the rig's own count every 5 min; miles with no usable fix "
    "not counted), 36% of them (6.8) driven with no order held\n" in _ndt
    and '  stopped          20 min with no order held (waiting), 6 min with one (stores and doors), 1 min with '
        'no usable fix; by the drive tally\n' in _ndt)
ok_('[drive] ...and the tally by hour block, after the totals',
    _ndt.index('Drive tally, by the hour') > _ndt.index('Shift totals')
    and '  18:00   10.8 mi,  6.0 with an order   44 min moving   10 min stopped with no order    6 min '
        'stopped with one    0 min no usable fix\n' in _ndt
    and '  19:00    8.0 mi,  6.0 with an order   29 min moving   10 min stopped with no order    0 min '
        'stopped with one    1 min no usable fix\n' in _ndt)
ok_('[drive] ...a description, and no place in it',
    not re.search(r'should|declin|accept|target|Imaginary|Nowhere|Example|Pretend|Faketown|12\.34|45\.67',
                  _ndt[_ndt.index('Drive tally'):_ndt.index('20 windows)')], re.I))
eq('[drive] the JSON carries the tally beside the night', SR.as_json(_ndrep)['drive'], _nd)
# A reader of offers is not moved by a drive row: the same orders, the same
# summary and the same card-against-actual, row for row, with and without.
eq('[drive] the orders, the summary and card against actual are the same with the drive rows as without',
   json.dumps([_ndrep[k] for k in ('orders', 'summary', 'cardVsActual')], sort_keys=True, default=str),
   json.dumps([_nrep[k] for k in ('orders', 'summary', 'cardVsActual')], sort_keys=True, default=str))
eq('[drive] ...and the cost per mile is still the offers\' own', _ndf['costPerMile'], 0.3)

# The NucBox: the same journal and no GPS log. The tally is the only account
# of the hours and the miles, and the night has them where it had none.
_ndn = SR.report(_ndj, None, '2026-03-20')['night']
eq('[drive] no GPS log: the hours are the tally\'s windows, the miles its miles',
   (_ndn['hoursFrom'], _ndn['onSeconds'], _ndn['milesFrom'], round(_ndn['miles'], 6), _ndn['outside']),
   ('drive tally', 6000.0, 'drive tally', 18.8, 0))
near('[drive] ...gross $/hr over them', _ndn['grossPerHour'], 15.0, 1e-9)
near('[drive] ...and a net where there was none', _ndn['netPerHour'], (25.0 - 0.3 * 18.8) / (6000 / 3600.0),
     1e-9)
eq('[drive] ...the time split off the tally\'s held seconds, adding up to the hours',
   (_ndn['split']['free'], round(sum(_ndn['split'].values()), 6)), (3000.0, 6000.0))
_ndnt = '\n'.join(SR.night_text(_ndn))
ok_('[drive] ...and the text says the hours are the tally\'s (%r)' % _ndnt[:400],
    "  hours on shift   1 h 40 min, the drive tally's windows (the rig running with its GPS; no GPS log "
    "here)" in _ndnt)
ok_('[drive] shift.html draws where the hours and the miles came from, and the stops',
    'hoursFrom' in _shtml and 'milesFrom' in _shtml and 'stoppedWaiting' in _shtml)

shutil.rmtree(work)
print('FAILED: %d of %d' % (bad, ok + bad) if bad
      else '\nAll %d shift report checks passed' % ok)
sys.exit(1 if bad else 0)
