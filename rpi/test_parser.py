"""Runs the shared corpus against the Python parser.
   python3 rpi/test_parser.py"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import offer_parser as P

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cases = json.load(open(os.path.join(ROOT, 'tests', 'fixtures', 'cases.json')))

ok = bad = 0
def eq(name, got, want):
    global ok, bad
    if isinstance(want, float) and isinstance(got, (int, float)) and got is not None:
        good = abs(got - want) < 0.001
    else:
        good = got == want
    if good: ok += 1
    else:
        bad += 1
        print('FAIL  %s: got %r want %r' % (name, got, want))

SENTINEL = object()

for c in cases['parse']:
    p = P.parse(c['text'])
    for key, want in c['expect'].items():
        # `.get`, not `[]`, and a sentinel rather than None. A case naming a key
        # parse() does not return used to raise KeyError here, which stops the
        # whole file — every check below it goes unreported and the run ends in
        # a traceback instead of a count. The JavaScript half printed it as a
        # failure and carried on, so the two disagreed about what a corpus
        # mistake even is. A sentinel rather than None because None is a real
        # expected value in this corpus: `miles: null` is the assertion that a
        # card states no distance, and it must not read as "key missing".
        got = p.get(key, SENTINEL)
        if got is SENTINEL:
            eq(c['name'] + ' / ' + key + ' (parse() returns no such key)',
               sorted(p.keys()), want)
            continue
        eq(c['name'] + ' / ' + key, got, want)

for c in cases['rate']:
    r = P.rate(P.parse(c['text']), c['settings'])
    for key, want in c['expect'].items():
        # The sentinel for the same reason as the parse runner above, and
        # found the same way: a rate that is not ready answers {ready, state}
        # and nothing else, so `r[key]` raised KeyError on the first case whose
        # card stopped reading — the Est. delivery card with its deadline rule
        # taken away stopped this file in a traceback, while the JavaScript
        # half printed each missing figure as a named failure and carried on.
        got = r.get(key, SENTINEL)
        if got is SENTINEL:
            eq(c['name'] + ' / ' + key + ' (rate() returns no such key)',
               sorted(r.keys()), want)
            continue
        if key.lower().endswith('perhour') and got is not None:
            got = round(got, 2)
        eq(c['name'] + ' / ' + key, got, want)

# --- the three functions that decide what an offer is judged against -------
# All three had drifted between the two languages, and none of it was reachable
# from a test. Driven from the same list the JavaScript runs.
def _value(v):
    # `.get(v, v)` on a dict cannot be used here: one of the settings cases is a
    # list, and an unhashable key raises rather than missing.
    if v == '@inf':
        return float('inf')
    if v == '@-inf':
        return float('-inf')
    if v == '@nan':
        return float('nan')
    return v


for c in cases.get('coerce', {}).get('toNumber', []):
    eq('toNumber / ' + c['name'], P.to_number(_value(c['in'])), c['expect'])

for c in cases.get('coerce', {}).get('setting', []):
    eq('setting / ' + c['name'],
       P.setting(_value(c['in']), c['fallback']), c['expect'])

for c in cases.get('coerce', {}).get('round2', []):
    eq('round2 / ' + c['name'], P.round2(_value(c['in'])), c['expect'])

# The settings a verdict is judged with, after the ones no driver means are
# refused (see rate_settings). The same list the JavaScript runs.
for c in cases.get('coerce', {}).get('rateSettings', []):
    got = P.rate_settings(c['in'])
    for key, want in c['expect'].items():
        eq('rateSettings / ' + c['name'] + ' / ' + key, got.get(key), want)

for c in cases.get('coerce', {}).get('doubt', []):
    eq('doubt / ' + c['name'],
       P.doubt(_value(c['pay']), _value(c['minutes']), _value(c['miles'])),
       c['expect'])

# --- where an offer went, and the deadline that stands in for a duration ----
# Both are shapes the reader had to learn from real DoorDash cards, and both are
# the kind of thing that drifts silently between two implementations.
for c in cases.get('places', []):
    eq('places / ' + c['name'], P.parse(c['text'])['places'], c['expect'])

# Every store's door on DoorDash's stops card, beside its name (the owner's
# snaps of 31 Oct): [places, placeDoors], exact, as tests/corpus.test.js
# compares them. See OP's `placeDoors`.
for c in cases.get('placeDoors', []):
    _pd = P.parse(c['text'])
    eq('placeDoors / ' + c['name'], [_pd['places'], _pd['placeDoors']], c['expect'])

# The address off the screen after the accept. Compared as [line, city, zip]
# rather than field by field, because those three are what the rest of the rig
# actually consumes: `line` is shown and stored, `city` and `zip` are what the
# geography is decided on. See OP.find_address.
for c in cases.get('address', []):
    got = P.find_address(c['text'])
    eq('address / ' + c['name'],
       [got['line'], got['city'], got['zip']] if got else None, c['expect'])

# The stops on Uber's Trip Planner, every field of every stop in one fixed
# order, so a stop whose name read and whose town did not is named for the
# field it got wrong. A key find_planner leaves out is MISSING, not None —
# None is an expected value here, "this field did not read", and a stop short
# of a field must not pass as one that read nothing. tests/corpus.test.js runs
# the same cases in the same order. See OP.find_planner.
PLANNER_KEYS = ('kind', 'orders', 'name', 'expectedBy', 'street', 'city',
                'state', 'zip', 'line', 'place')


# ...and `partial` last, which is the one key that is absent rather than None
# on a stop the page shows whole: 'top' or 'bottom' only on the stop a page
# edge cut. Compared as absent-is-None, so a case states it only where it is.
def _stops(stops):
    return None if stops is None else [[s.get(k, '<missing>') for k in PLANNER_KEYS]
                                       + [s.get('partial')] for s in stops]


for c in cases.get('planner', []):
    eq('planner / ' + c['name'], _stops(P.find_planner(c['text'])), _stops(c['expect']))
    # ...and whether both ends of the list are on the screen, which is what
    # lets the scanner take a planner's one dropoff for the trip's only one.
    # Every case says, and a case that does not is a KeyError, not a pass.
    eq('planner ends / ' + c['name'], P.planner_bounded(c['text']), c['bounded'])
    # ...and, where a case says, whether a Pickup header opens the read with
    # the foot under it (planner_framed; the owner's planner of 21 Oct).
    if 'framed' in c:
        eq('planner framed / ' + c['name'], P.planner_framed(c['text']), c['framed'])
    # ...and whether it is the trip's last block, its header cropped off, the
    # foot straight under it (planner_foot; the owner's read of 21 Oct, 15:00).
    if 'footed' in c:
        eq('planner foot / ' + c['name'], P.planner_foot(c['text']), c['footed'])

# ...and the two ends one at a time, which is what a sighting's `page` says.
# `bounded` is both together and cannot see them swapped; these two cases have
# one end each. tests/parser.test.js asks the same of plannerEnds.
_PLANNER_TEXT = {c['name']: c['text'] for c in cases.get('planner', [])}
eq('planner_ends: a list scrolled past its first stop shows its end and not its start',
   P.planner_ends(_PLANNER_TEXT['a planner scrolled past its first stop does not show '
                                'its start']), (False, True))
eq('...and one running on below the screen its start and not its end',
   P.planner_ends(_PLANNER_TEXT['a planner whose list runs on below the screen does not '
                                'show its end']), (True, False))
# A headless page (_planner_headless) is the foot of the list and not its head,
# so a list stitched from a titled page over it is bounded.
eq('planner_ends: a headless page shows the end of the list and not its start',
   P.planner_ends(_PLANNER_TEXT['a page holding only an address block and Waybill is '
                                'the foot of the list']), (False, True))
eq('...and an address block with the bar and no Waybill under it shows neither: the trip\'s '
   'last stop (planner_foot) bounds nothing',
   P.planner_ends(_PLANNER_TEXT['an address block with no header and the bar straight under '
                                'its "View details" is the trip\'s last stop']), (False, False))
# The planner's layout standing in for a title misread (the owner, 16 Oct): the
# shift's page as read, title "ny. mS". Each part of the layout taken away in
# turn is no longer proof. tests/assemble.test.js asks plannerLaidOut the same.
_SHIFT = _PLANNER_TEXT["Measured: the single trip's planner with both slips, its title "
                       "misread and the bar under it"]
eq('planner_laid_out: the shift\'s planner, title misread, is laid out as one; without '
   'its bar, its pickup header, a stop\'s "Expected by" or "View details" it is not',
   [P.planner_laid_out(_SHIFT),
    P.planner_laid_out(_SHIFT.replace('Stop New Requests', 'S Q')),
    P.planner_laid_out(_SHIFT.replace('Pickup - 1 order', 'Fable')),
    P.planner_laid_out(_SHIFT.replace('Expected by 7:45 PM', 'Pat')),
    P.planner_laid_out(_SHIFT.replace('View details', 'Viewed'))],
   [True, False, False, False, False])

# Uber's customer sheet is no planner (_customer_sheet), by its own labels and
# none of the planner's: each of the planner's lines, put on the shift's sheet
# alone, makes the page a planner again, and the sheet with neither of its own
# labels is one too. tests/parser.test.js asks findPlanner the same.
_CSHEET = _PLANNER_TEXT["Measured: Uber's customer sheet is no planner, though its 'Drop off 1 "
                        "order' reads as a stop header (17 Oct)"]
_PLANNER_ONLY = ('Trip Planner', 'Address', 'View details', 'Waybill', 'Stop New Requests',
                 'Pickup • 1 order')
eq('find_planner: the customer sheet with any one of the planner\'s own lines on it is a '
   'planner again, and without its two labels it is one too',
   [P.find_planner(_CSHEET + '\n' + l) is not None for l in _PLANNER_ONLY]
   + [P.find_planner(_CSHEET.replace('Dropoff type', 'Meet outside')
                     .replace('Business / Building name', 'Fable')) is not None],
   [True] * (len(_PLANNER_ONLY) + 1))

# What screen a reading is, for a sighting: the app and the screen as one pair,
# because the app follows from the screen and a case that got one right and
# the other wrong is one fault. tests/corpus.test.js runs the same cases. See
# OP.screen_type.
for c in cases.get('screens', []):
    got = P.screen_type(c['text'])
    eq('screens / ' + c['name'], [got['app'], got['screen']],
       [c['expect']['app'], c['expect']['screen']])

# The delivery app's own screen from after a delivery: {app, screen, pay,
# name} or None, and every screen from before the drop refused. The same cases
# tests/corpus.test.js runs. See OP.delivered_screen.
for c in cases.get('delivered', []):
    eq('delivered / ' + c['name'], P.delivered_screen(c['text']), c['expect'])

# What a navigation or "Deliver to" screen gives as a destination nobody pressed
# for: [screen, find_address's line, the stop label in front of it, whether it
# is in that Dropoff label's own block, whether the frame reads as an offer].
# tests/corpus.test.js holds the screen, the line and the offer test; the two
# label answers are this port's alone. See the section's comment for the 12
# Oct layouts these are.
for c in cases.get('sheets', []):
    eq('sheets / ' + c['name'], P.sheet_dropoff(c['text']), c['expect'])

# Uber's navigation banner, read on its own: the customer's door, or None.
# The same cases tests/corpus.test.js runs. See nav_banner in offer_parser.py.
for c in cases.get('navBanners', []):
    eq('navBanners / ' + c['name'], P.nav_banner(c['banner'], c['text']), c['expect'])

# DoorDash's place popup, opened from a stop on an offer card: its role, the
# store's name and the address, or None. The same cases tests/corpus.test.js
# runs. See place_popup in offer_parser.py.
for c in cases.get('popups', []):
    eq('popups / ' + c['name'], P.place_popup(c['text']), c['expect'])

# The store's door off the line under its name on DoorDash's stops card, or
# None: the rule parse() takes `pickupLine` by. The same cases
# tests/corpus.test.js runs. See STORE_DOOR in offer_parser.py.
for c in cases.get('doors', []):
    eq('doors / ' + c['name'], P.store_door(c['line']), c['expect'])

# DoorDash's map label, the customer's street above a card that reads only
# "Customer dropoff", or None. The same cases tests/corpus.test.js runs. See
# map_label in offer_parser.py.
for c in cases.get('mapLabels', []):
    eq('mapLabels / ' + c['name'],
       P.map_label(c['text'], c.get('clipped', False), c.get('store')), c['expect'])

for c in cases.get('navStops', []):
    _p = P.parse(c['text'])
    eq('navStops / ' + c['name'],
       [P.screen_type(c['text'])['screen'], (P.find_address(c['text']) or {}).get('line'),
        P.address_stop(c['text']), P.address_under_dropoff(c['text']),
        _p['pay'] is not None or bool(_p['places'])], c['expect'])

for c in cases.get('whole', []):
    eq('whole / ' + c['name'], P.is_whole(P.parse(c['text'])), c['expect'])

# Whether the payout is printed the way a card prints one. tests/corpus.test.js
# asks payIsPrinted the same list.
for c in cases.get('printed', []):
    eq('printed / ' + c['name'], P.pay_is_printed(c['text']), c['expect'])

# How much of the journey is the drive to the pickup. A pair rather than two
# sections, because the two halves are one claim: minutes without miles is a
# split that cannot be subtracted from a distance, and reporting them
# separately would let one port pass on half of it.
for c in cases.get('toPickup', []):
    p = P.parse(c['text'])
    got = (None if p['toPickupMinutes'] is None
           else [p['toPickupMinutes'], p['toPickupMiles']])
    eq('to pickup / ' + c['name'], got, c['expect'])

# Which end is which. A pair, because the two answers are one claim: a dropoff
# is only right relative to the pickup it is not.
for c in cases.get('ends', []):
    if c.get('places'):
        # `ends` beside `places` is the card's own layout travelling with the
        # merged list, which is the shape accumulate.py hands these two.
        # Without it a case can only reach the rules that read the STRINGS,
        # and the fault this section now pins is the list's ORDER being read
        # as the journey's. See P.place_ends.
        got = [P.find_pickup(c['places'], c.get('ends')),
               P.find_dropoff(c['places'], c.get('text'), c.get('ends'))]
    else:
        p = P.parse(c['text'])
        got = [p['pickup'], p['dropoff']]
    eq('ends / ' + c['name'], got, c['expect'])

for c in cases.get('deadline', []):
    eq('deadline / ' + c['name'], P.parse(c['text'])['deliverBy'], c['expect'])

for c in cases.get('until', []):
    got = P.minutes_until(c['deadline'], c['now'])
    eq('minutes left / ' + c['name'],
       None if got is None else int(got), c['expect'])

# --- a total leg is never the approach, whatever the layout says -----------
#
# laid_out_approach reads the card's ORDER — a leg, the place it arrives at, a
# leg, the place THAT one arrives at — and a frame holding two delivery cards
# has exactly that shape while meaning something else entirely. Both legs say
# `total`, which is the whole journey in one line and cannot be the approach to
# itself, and the four places are two jobs' worth of ends rather than one job's.
#
# Hand-written rather than a corpus case, and that is not a preference. The
# clause's only observable effect is on `legDetail[].isApproach` — `to_pickup`
# refuses this card either way — and the shared `parse` runner compares with
# `got === want` on the JavaScript side, which is false for every list. So a
# corpus case naming a list passes here and fails there. tests/parser.test.js
# carries the mirror of this check for the same reason; rpi/test_lint.py holds
# the two texts in step.
#
# Measured before it was written: with the clause removed, this is the only
# shape in the 1,166-offer week or the 303-case corpus whose reading moves, and
# nothing anywhere failed. It was a branch no check could reach.
#
# ...and it nearly became one again. The card this check was written on had
# the upper card's `total` ABOVE the $11.06 — row 908's frame — and one_card
# now cuts a leg a card prints above its payout once it can see that card's
# `total` (see a_card_above), so that text reaches this clause with one leg and
# the check went on passing without asking it anything: removing the clause
# failed nothing. So the two cards are printed the other way up here, the
# payout ABOVE both totals, which is what a frame shows when the LOWER card's
# payout is the one that did not read. one_card cannot see that card — no second
# payout, and its total is below this one's — so both legs still reach the
# layout rule, and this clause is what refuses to call the first the approach.
# It still sums the two, and that is recorded rather than fixed: 0 of the real
# week's 5,491 frames keep two `total` legs after one_card.
_TWO_CARDS = ('$11.06 Includes expected tip 15 min (5.4 mi) total '
              'Little Caesars (3372 Belvan Rd) Carrowdene Overlook, Harrowen '
              '25 min (8.1 mi) total American Deli (Harrowen, GA) '
              'Big Gristy Rd, Harrowen')
_two = P.parse(_TWO_CARDS)
eq('a total leg is never marked the approach, whatever the layout says',
   [l['isApproach'] for l in _two['legDetail']], [False, False])
eq('...and no split is published off it', _two['toPickupMinutes'], None)

# --- a rate has to be able to explain itself ------------------------------
# Working $7.09 over 34 minutes by hand gives $12.51/hr. The screen said
# $10.61 and gave no hint that $1.08 of running costs came off first, so the
# reasonable conclusion was that the arithmetic was broken. It was not; the
# display was mute. These are the fields that let it speak.
offer = P.parse('$7.09 6 items (6 units) 34 min (3.6 mi) total')
net = P.rate(offer, {'target': 25, 'costPerMile': 0.30})
gross = P.rate(offer, {'target': 25, 'costPerMile': 0})
eq('gross is what a driver works out by hand', round(gross['perHour'], 2), 12.51)
eq('net is what the screen shows', round(net['perHour'], 2), 10.61)
eq('the deduction is reported', round(net['cost'], 2), 1.08)
eq('...and the rate it came from', net['costPerMile'], 0.30)
eq('deducting nothing reports nothing', gross['cost'], 0)
eq('...at a rate of nothing', gross['costPerMile'], 0)
eq('and the gap is exactly the deduction',
   round(gross['perHour'] - net['perHour'], 2), round(net['cost'] / (34 / 60.0), 2))

# The screen shows both rates and the cost between them, so those three have to
# be one sum. They are only one sum if both rates were divided by the same
# minutes — and the billed minutes are not the card's as soon as a shopping
# allowance is set. Working the raw rate out from the card's own time gave
# $12.51/hr next to a net $8.39/hr and a $1.08 deduction, three numbers that
# cannot be reconciled by anyone checking them.
shopping = P.rate(offer, {'target': 25, 'costPerMile': 0.30, 'secondsPerItem': 90})
eq('the raw rate is over the billed time, not the card time',
   round(shopping['grossPerHour'], 2), round(offer['pay'] / (43 / 60.0), 2))
eq('...which the card time would have got wrong',
   round(shopping['grossPerHour'], 2) != round(offer['pay'] / (34 / 60.0), 2), True)
for name, r in (('no costs', gross), ('mileage', net), ('shopping', shopping)):
    eq('raw less the cost is the net rate (%s)' % name,
       round(r['grossPerHour'] - r['cost'] / (r['minutes'] / 60.0), 6),
       round(r['perHour'], 6))
eq('with nothing deducted the two rates are the same figure',
   gross['grossPerHour'], gross['perHour'])

# A trip that takes no time pays infinitely well. parse() will not produce a
# zero-minute offer, but `pad` is edited by hand in config.json and a negative
# one cancels the trip out. This raised ZeroDivisionError, which does not stop
# at a bad verdict — it takes the scan loop with it. The JS returned Infinity
# and a confident 'go'.
#
# Since then rate_settings refuses a negative pad outright, before it reaches
# the division: a pad that cancels the trip is the far end of one that only
# shortens it, and the shortened trip was an ACCEPT nothing caught. The rate is
# over the card's own minutes and says the pad was refused.
nil = P.rate(offer, {'target': 25, 'costPerMile': 0, 'pad': -offer['minutes']})
eq('a pad that cancels the trip is refused', nil['refused'], ['pad'])
eq("...and the rate is over the card's own minutes", nil['minutes'], offer['minutes'])
neg = P.rate(offer, {'target': 25, 'costPerMile': 0, 'pad': -offer['minutes'] - 10})
eq('nor does a pad past it make negative time', neg['minutes'], offer['minutes'])


# --- a reading that cannot be true --------------------------------------------
# From 234 offers off a real rig: three that had lost a decimal point and two
# whose misread time implied 110 and 120 mph. Every one was shown as ACCEPT, in
# green, and the first was spoken aloud as "accept, three thousand five hundred
# an hour" to somebody watching the road.
S = {'target': 25, 'costPerMile': 0.30}


def card(pay, minutes, miles):
    return {'pay': pay, 'minutes': minutes, 'miles': miles, 'items': None,
            'complete': True, 'milesUncertain': False, 'milesCorrected': False}


lost_point = P.rate(card(1184.0, 20.0, 3.9), S)
eq('$11.84 read as $1184 is not an ACCEPT', lost_point['state'], 'doubt')
eq('...and says which figure to look at', lost_point['doubt'], 'pay')
eq('...while still being a complete row for the journal', lost_point['ready'], True)
eq('...with the numbers it read left on it', round(lost_point['perHour']), 3548)

fast = P.rate(card(56.65, 63.0, 115.6), S)
eq('115 miles in 63 minutes is not an ACCEPT', fast['state'], 'doubt')
eq('...and names the distance', fast['doubt'], 'speed')

# The same trip with the time read correctly is an ordinary long highway run —
# the fastest real average in that shift, 56 mph — and must get a verdict rather
# than a query. That the verdict is PASS is the deduction doing its job: $56.65
# against 115.6 miles is $34.68 of running costs, leaving $10.72/hr. Refusing to
# judge it would be the same mistake as the green ACCEPT, in the other
# direction — the driver learns nothing and decides alone.
real_long = P.rate(card(56.65, 123.0, 115.6), S)
eq('...but 115 miles in 123 minutes is believed', real_long['doubt'], None)
eq('...and judged: at 30c a mile it does not clear the target', real_long['state'], 'no')
eq('...on $10.72 an hour after the car is paid for', round(real_long['perHour'], 2), 10.72)

# Only the direction that produces a wrong ACCEPT is checked. Six miles an hour
# is a real thing that happens in traffic, and the offers it describes are poor
# ones the driver should be told to pass rather than told to check.
eq('crawling through traffic is a PASS, not a doubt',
   P.rate(card(7.09, 34.0, 3.6), S)['state'], 'no')
eq('an ordinary offer is unaffected', P.rate(card(16.05, 23.0, 8.4), S)['state'], 'go')

# `pad` and the shopping allowance are the driver's own additions to the clock.
# A card is not misread for having them applied, and judging the padded time
# would turn a long shopping order into a fault.
padded = P.rate(card(30.0, 20.0, 4.0), {'target': 25, 'costPerMile': 0.3, 'pad': 300})
eq('a huge pad does not make the card a misread', padded['doubt'], None)

# The bound is on the card's own time, so a two-minute card is fine and a
# one-minute one is not: at that length the leading digit has been lost.
eq('a two-minute card is believed', P.rate(card(5.0, 2.0, 0.5), S)['doubt'], None)
eq('a one-minute card is not', P.rate(card(5.0, 1.0, 0.5), S)['doubt'], 'time')

# Short distances are exempt from the speed test: a 0.4-mile leg over a
# one-minute reading is 24 mph, and the arithmetic is too coarse to mean
# anything either way.
eq('a very short hop is not judged on speed',
   P.rate(card(5.0, 3.0, 0.9), S)['doubt'], None)


# --- a sum of one-decimal distances has one decimal ----------------------------
# 3.5 + 6.1 is 9.600000000000001 in binary floating point, and twenty of one
# shift's 234 offers reached the journal and the CSV export looking like that.
two_legs = P.parse('$12.00 8 min (3.5 mi) pickup 20 min (6.1 mi) dropoff')
eq('two legs are summed', two_legs['legs'], 2)
eq('...to a distance a card could have printed', two_legs['miles'], 9.6)


# --- what a caller that forgets the distance gets ---------------------------
# legs_short_a_distance takes the distance the READING ended up with, and on a
# single leg that argument is the whole guard: with it, an "Add a delivery" card
# whose distance was recovered elsewhere is left alone; without it, that good
# reading is thrown away. Every caller that ships passes it, so nothing reached
# through parse() or is_whole() exercises the default — and a default nothing
# exercises is a default nobody checked.
#
# It defaults to doubt rather than to a number, because the two failures are not
# symmetric only in the abstract: a forgetful caller that lands on "certain"
# publishes a rate flattered by a distance that was never read, and one that
# lands on "uncertain" asks for another frame.
_lost = [{'minutes': 18.0, 'miles': None, 'isTotal': True,
          'labelled': True, 'lostMiles': True}]
_kept = [{'minutes': 18.0, 'miles': 7.2, 'isTotal': True,
          'labelled': True, 'lostMiles': False}]
eq('a lone leg that lost its distance, asked without one, is doubted',
   P.legs_short_a_distance(_lost), True)
eq('...and told the distance was recovered, is not',
   P.legs_short_a_distance(_lost, 7.2), False)
eq('...while a lone leg that never lost one is never doubted',
   [P.legs_short_a_distance(_kept), P.legs_short_a_distance(_kept, 7.2)],
   [False, False])
eq('no legs at all is not a journey short of anything',
   P.legs_short_a_distance([]), False)


# --- the card's own words, with every index left where it was -----------------
#
# only_card blanks the other card rather than slicing it out, and the blanks are
# not decoration: find_places is handed leg positions taken from the ORIGINAL
# text, so a string whose contents had shifted left would line those legs up
# against the wrong words.
#
# No card in the corpus can prove this today. The layout that puts a payout in
# the middle of the frame — money printed last, so the first card's words come
# before it — is the delivery layout, and it states no timed legs; the layout
# with legs prints its money first, which puts the span's start at zero where a
# slice and a blanking are the same string. That correlation is a fact about two
# apps rather than a rule either of them promised, so the contract is asserted
# here directly instead of waiting for a card that breaks it.
_frame = 'AAA 0.6 mi $8.00 BBB 9.4 mi $14.00'
_span = P.card_span([(8.0, _frame.index('$8.00')), (14.0, _frame.index('$14.00'))])
_mine = P.only_card(_frame, _span)
eq('the chosen card keeps the text it had', _mine[_span[0]:].strip(),
   _frame[_span[0]:].strip())
eq('...at the offset it had', _mine.index('9.4 mi'), _frame.index('9.4 mi'))
eq('...with the other card gone', 'AAA' in _mine, False)
eq('...but its room kept, so nothing after it moved',
   _mine.startswith(' ' * _span[0]), True)
# A frame with one payout is one card, and is handed back untouched rather than
# blanked down to whatever a span of None would mean.
eq('one payout is one card and nothing is blanked',
   P.only_card(_frame, P.card_span([(8.0, 4)])), _frame)


# --- one_card hands back the legs, and nothing the browser does not ----------
#
# It used to return a second value, "whether anything was cut", documented as
# the signal that keeps the rig looking for a cleaner frame. parse() discarded
# it, is_whole() never saw it, and the browser's oneCard never had it — so two
# ports of one function had two signatures, and the corpus could not see that
# either, because nothing consumed the difference. Row 227's shape: a $22.03
# card with its two legs, and the top of the $16.08 card under it.
_row227 = P.normalize('$22.03 12 min (6.6 mi) 23 mins (13.1 mi) '
                      '$16.08 19 min (12.8 mi)')
_w227 = []
P.find_pay(_row227, _w227)
_cut = P.one_card(P.find_legs(_row227), _w227)
eq('one_card returns the legs and nothing else, the shape oneCard returns',
   [l['minutes'] for l in _cut] if isinstance(_cut, list) else _cut,
   [12.0, 23.0])


# --- where the reader began each line -----------------------------------------
#
# find_places asks where a line began, to refuse a town the second name the
# reader put on the NEXT line — the Accept button under a Jimmy John's card,
# read as `Pverel 8) 4 P`, stored as `Gloamwood Pkwy SE, Solvane Pverel`. It
# asks in offsets into normalize(text), which has already thrown every line
# break away, so the offsets are only worth anything if they land exactly where
# normalize() put each line. Held to that over every corpus text that has lines,
# by cutting the flattened text at them and comparing the pieces with the lines
# normalized one at a time. tests/parser.test.js carries the mirror.
_lined = [c['text'] for sec in ('parse', 'rate', 'places', 'whole', 'ends',
                                'deadline', 'toPickup')
          for c in cases.get(sec, []) if '\n' in c.get('text', '')]


def _cut_at_starts(t):
    flat = P.normalize(t)
    cuts = [0] + P.line_starts(t) + [len(flat) + 1]
    return [flat[a:b - 1] for a, b in zip(cuts, cuts[1:])]


def _lines_alone(t):
    return [P.normalize(l) for l in t.replace('\r', '\n').split('\n')
            if P.normalize(l)]


eq('line_starts cuts the flattened text into the reader\'s own lines (%d texts)'
   % len(_lined),
   [t for t in _lined if _cut_at_starts(t) != _lines_alone(t)], [])
eq('...a blank line and a CRLF each one break, and no start before the first line',
   P.line_starts('Jimmy\n\n  Solvane \r\nPverel'), [6, 14])


# --- which leg a deadline line's places came off ------------------------------
#
# None: the Est. delivery card's merchant and destination are read off the end
# of its deadline line, which is no leg, and find_places says so the way it
# does for a place off the Pickup label. place_ends and laid_out_approach are
# the two readers of this record and both stand aside unless the card printed
# exactly two legs, which this card does not, so nothing in parse() can show
# the value — this is where it is held to what the comment beside it claims.
# tests/parser.test.js carries the mirror.
_est = next(c['text'] for c in cases['places']
            if c['name'].startswith("Uber's Est. delivery card names both ends"))
_whose = []
P.find_places(P.normalize(_est), [], P.line_starts(_est), _whose)
eq("find_places records the Est. delivery card's two places against no leg",
   _whose, [None, None])


# --- which stop an address was printed under ---------------------------------
#
# address_stop reads backwards from find_address's answer to the nearest stop
# label. Off a shift where a Trip Planner pickup's town line ("Tellmoor, GA
# 90744" — every address below is made up) was filed as the held order's
# destination; see digest() in scan_pi.py for what is refused on each answer.
_PK = ('Pickup e 1 order\nFable Grill\nExpected by 5:46 PM\nAddress\n'
       '4100 Fable Mill Pkwy NW,\nTellmoor, GA 90744\nView details')
eq('address_stop: an address under a Pickup label is a pickup',
   P.address_stop(_PK), 'pickup')
eq('address_stop: a town line cut off above its header is under no label',
   P.address_stop('Tellmoor, GA 90744\nView details\nPickup e 1 order\nFable Grill'),
   None)
eq('address_stop: the nearest label wins — a dropoff after a pickup',
   P.address_stop('Pickup\nFable Grill\n12 Fable St, Ivyhame, GA 90701\n'
                  'Dropoff\n34 Made Up Rd, Ivyhame, GA 90702'), 'dropoff')
eq('address_stop: ...and a pickup after a dropoff header',
   P.address_stop('Dropoff - 1 order\nPat Q.\nPickup e 1 order\nAddress\n'
                  '12 Fable St,\nIvyhame, GA 90701'), 'pickup')
eq('address_stop: a navigation screen\'s Dropoff is a dropoff',
   P.address_stop('Dropoff 1234 Daffodil Ln, Gorrel Springs, GA 90727 12 min Start'),
   'dropoff')
eq('address_stop: "Picked up" is no pickup label, "Deliver to" is a dropoff one',
   P.address_stop('Picked up\nDeliver to Pat Q.\n12 Fable St, Ivyhame, GA 90701'),
   'dropoff')
eq('address_stop: no address, no answer', P.address_stop('Dropoff - 1 order'), None)
# address_under_dropoff: the label-proven test an unpressed address passes to be
# filed over a held order's end (digest() in scan_pi.py, server.js).
eq('address_under_dropoff: a navigation screen\'s Dropoff address is under it',
   P.address_under_dropoff('Dropoff 1234 Daffodil Ln, Gorrel Springs, GA 90727 '
                           '12 min Start'), True)
eq('address_under_dropoff: ...and a name between the label and the address is '
   'still its block',
   P.address_under_dropoff('Picked up\nDeliver to Pat Q.\n12 Fable St, Ivyhame, GA 90701'),
   True)
eq('address_under_dropoff: not under a Pickup label', P.address_under_dropoff(_PK), False)
eq('address_under_dropoff: not under no label',
   P.address_under_dropoff('12 Fable St, Ivyhame, GA 90701\n12 min Start'), False)
eq('address_under_dropoff: not a second address under the label\'s own one',
   P.address_under_dropoff('Dropoff\n34 Made Up Rd, Ivyhame, GA 90702\nView details\n'
                           '56 Other Made Up Rd, Ivyhame, GA 90701'), False)
eq('planner_furniture: a planner block whose header did not read still has it',
   P.planner_furniture('Tellmoor, GA 90744\nView details\nFable Grill\n'
                       'Expected by 5:54 PM'), True)
eq('planner_furniture: a navigation screen has none',
   P.planner_furniture('Dropoff 1234 Daffodil Ln, Gorrel Springs, GA 90727 '
                       '12 min Start'), False)
eq('find_address is unchanged by the walk address_stop shares with it',
   (P.find_address(_PK) or {}).get('line'), '4100 Fable Mill Pkwy NW, Tellmoor, GA 90744')

# --- a long run of one character -----------------------------------------------
# A striped texture reads as a line of "l"s, and four patterns tried a run from
# every character of it and re-read it to the end each time, n²/2. Measured
# here before the anchors: ADDRESS alone 1.71 s over 8,000 "l"s, and the calls
# below 1.93 s on 4 kB; find_stores 0.70 s on a stops card with 4 kB of "1,"
# under it. Each is held to a budget rather than to a figure, the best of three.
import re as _re                                          # noqa: E402
import time as _time                                      # noqa: E402


def _best_ms(fn, runs=3):
    best = None
    for _ in range(runs):
        t0 = _time.perf_counter()
        fn()
        dt = (_time.perf_counter() - t0) * 1e3
        best = dt if best is None else min(best, dt)
    return best


# What the scanner asks of every read's text (digest() and screen_address).
_READS = (lambda s: P.rate(P.parse(s), {'nowMinutes': 600}), P.find_address,
          P.address_stop, P.address_under_dropoff, P.find_planner, P.planner_ends,
          P.place_popup, P.sheet_dropoff, P.screen_type, P.delivered_screen)
for _unit in ('l', 'S', 'lI'):
    _run = (_unit * 4096)[:4096]
    _ms = _best_ms(lambda: [f(_run) for f in _READS])
    eq('the parser reads a 4 kB letter run in under 50 ms (%r: %.1f ms)' % (_unit, _ms),
       _ms < 50, True)
_ms = _best_ms(lambda: P.find_stores('2 stops (4.3 mi) 22 min\n' + '1,' * 2048))
eq('find_stores reads a 4 kB run of "1," under a stops line in under 50 ms (%.1f ms)' % _ms,
   _ms < 50, True)
_ms = _best_ms(lambda: P.PLACE_JUNCTION_AT.findall('S' * 4000))
eq('the junction seam looks through 4,000 capitals in under 50 ms (%.1f ms)' % _ms,
   _ms < 50, True)
_ms = _best_ms(lambda: P.POPUP_STATE_ZIP.match(' ' * 4000 + 'x'))
eq('a popup\'s state and ZIP look past 4,000 spaces in under 50 ms (%.1f ms)' % _ms,
   _ms < 50, True)

# ...and the anchors bought the time and nothing else: each pattern, with its
# anchor taken back out, finds the same matches on every corpus text and line.
# The same held over the 12 Oct shift's 12,229 journal texts and 5,000 mutated
# copies, which are the driver's and are not committed.
def _texts(node, out):
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ('text', 'raw') and isinstance(v, str):
                out.append(v)
            else:
                _texts(v, out)
    elif isinstance(node, list):
        for v in node:
            _texts(v, out)
    return out


_corpus = _texts(cases, [])
_corpus = _texts(json.load(open(os.path.join(ROOT, 'tests', 'fixtures', 'sequences.json'))),
                 _corpus)


def _undone(p, anchored, plain, times=1):
    src = p.pattern
    if src.count(anchored) != times:
        return None
    return _re.compile(src.replace(anchored, plain), p.flags)


def _spans(p, s):
    return [(m.span(), m.groups()) for m in p.finditer(s)]


_was = {'ADDRESS': _undone(P.ADDRESS, '(?<![A-Za-z])', ''),
        'PLACE_JUNCTION_AT': _undone(P.PLACE_JUNCTION_AT, '(?<![A-Z])', ''),
        'STORE_STREET': _undone(_undone(P.STORE_STREET, '(?<!\\.)', '') or P.STORE_STREET,
                                '^[^,]*,', ','),
        'POPUP_STATE_ZIP': _undone(P.POPUP_STATE_ZIP, r'\s*(?:,\s*)?', r'\s*,?\s*')}
_lines = [l for t in _corpus for l in t.split('\n')]
eq('the premise: every anchor is there to take out, over %d texts and %d lines'
   % (len(_corpus), len(_lines)), [k for k, v in _was.items() if v is None], [])
if _was['ADDRESS'] is not None:
    eq('ADDRESS from where a word begins finds what it found from every letter',
       [t for t in _corpus if _spans(P.ADDRESS, P.normalize(t))
        != _spans(_was['ADDRESS'], P.normalize(t))], [])
if _was['PLACE_JUNCTION_AT'] is not None:
    eq('PLACE_JUNCTION_AT finds the same seams from no capital after a capital',
       [t for t in _corpus + _lines if _spans(P.PLACE_JUNCTION_AT, t)
        != _spans(_was['PLACE_JUNCTION_AT'], t)], [])
if _was['STORE_STREET'] is not None:
    eq('STORE_STREET from the first comma and a run\'s first dot says the same of every line',
       [l for l in _lines if bool(P.STORE_STREET.search(l))
        != bool(_was['STORE_STREET'].search(l))], [])
if _was['POPUP_STATE_ZIP'] is not None:
    _cuts = [l[i:] for l in _lines for i in [0] + [j for j, c in enumerate(l) if c == ',']]
    eq('POPUP_STATE_ZIP matches the same lines at the same places',
       [c for c in _cuts if ((lambda a, b: (a and (a.span(), a.groups()))
                                            != (b and (b.span(), b.groups())))(
           P.POPUP_STATE_ZIP.match(c), _was['POPUP_STATE_ZIP'].match(c)))], [])


# DoorDash's pickup screen (the owner's snaps of 31 Oct): the store's door
# after "Pickup for <name>", its type and quadrant spelled out and wrapped onto
# the next line with the town; scan_pi sends it as the DoorDash order's pickup
# (emit_pickup_seen). Python only: the scanner is its one reader. Invented.
eq('dd_pickup_door: the door wrapped over two lines, the store\'s name without its branch',
   P.dd_pickup_door('Pickup for Lee R.\nQuillon Steakhouse - (0042\n- FABLETOWN GA)\n'
                    '410 Quillon Parkway\nNorthwest, Fabletown\n@ Drink'),
   {'line': '410 Quillon Parkway Northwest, Fabletown', 'street': '410 Quillon Parkway Northwest',
    'city': 'Fabletown', 'state': None, 'zip': None, 'name': 'Quillon Steakhouse'})
eq('dd_pickup_door: ...its town line torn by the reader keeps the street alone',
   (P.dd_pickup_door('Pickup for Lee R.\nQuillon Steakhouse - (0042\n410 Quillon Parkway\n'
                     'Northwest, Fable >own') or {}).get('line'), '410 Quillon Parkway')
eq('dd_pickup_door: the task screen (no door) and Uber\'s navigation give none',
   [P.dd_pickup_door('Pickup for Lee R.\nby 7:26 PM - Quillon Steakhouse\nCurrent task\n'
                     'Deliver to Lee R.\nThis offer $11.10'),
    P.dd_pickup_door('o= 4min \u00a9 2mi \u2014\nDeliver to Lee R.\n2210 Larkspur Dr NW')],
   [None, None])
# ...and a number and words that are no street (review of 6 Nov; invented):
# DD_PICKUP_HOUSE took any of them as the store's door \u2014 "9 min to complete",
# an item's count \u2014 scan_pi sent it, and server.js filed it at rank 'label'
# over the card's pickup, where the right door read next could not replace it.
eq('dd_pickup_door: no door off a time, an item\'s count, or an item with a type word inside '
   'it; the door after them still read, a highway\'s number and a suite kept',
   [P.dd_pickup_door('Pickup for Lee R.\nQuillon Steakhouse - (0042\n9 min to complete\n'
                     '@ Drink'),
    P.dd_pickup_door('Pickup for Lee R.\nQuillon Steakhouse - (0042\n2 Chicken Sandwich\n'
                     '1 Drink'),
    P.dd_pickup_door('Pickup for Lee R.\nQuillon Steakhouse - (0042\n3 Way Combo\n'
                     '1 Street Taco'),
    (P.dd_pickup_door('Pickup for Lee R.\nQuillon Steakhouse - (0042\n2 Chicken Sandwich\n'
                      '410 Quillon Parkway\nNorthwest, Fabletown') or {}).get('line'),
    (P.dd_pickup_door('Pickup for Lee R.\nQuillon Steakhouse\n1450 Hwy 63\nFabletown, GA')
     or {}).get('street'),
    (P.dd_pickup_door('Pickup for Lee R.\nQuillon Steakhouse\n410 Quillon Pkwy NW Ste 100\n'
                      'Fabletown, GA') or {}).get('city')],
   [None, None, None, '410 Quillon Parkway Northwest, Fabletown', '1450 Hwy 63', 'Fabletown'])
# ...and the same store screen after an accept in the popup's dress (the
# owner's snap of 31 Oct, 19:14): "Pickup from / <Store> / Order includes /
# <items> / <door> / <town> / Directions". It typed dd.placePopup and filed
# nothing; now its door is the DoorDash order's pickup, as "Pickup for"'s is,
# and the offer's own popup is still the popup. Invented.
_TAKEN = ('-@ a Co\n\u00a9)Fqe Toa ha,\nYW Pickup from\nLark Owl Pizza *\nOrder includes\n'
          'f Drink\n@ 1200 Fable W Lantern Pkwy NW\nBrookvale, GA 90799, USA\nDirections\n'
          'crad PT rel (lat')
_DOOR = {'line': '1200 Fable W Lantern Pkwy NW, Brookvale, GA 90799',
         'street': '1200 Fable W Lantern Pkwy NW', 'city': 'Brookvale', 'state': 'GA',
         'zip': '90799', 'name': 'Lark Owl Pizza'}
eq('dd_pickup_door: "Pickup from" with "Order includes" under it is the taken order\'s store: '
   'its door and its name, the items left out; and it is no place popup',
   (P.screen_type(_TAKEN)['screen'], P.dd_pickup_door(_TAKEN), P.place_popup(_TAKEN)),
   ('dd.pickup', _DOOR, None))
eq('dd_pickup_door: ...four items, the door past the popup\'s reach, an item with a number '
   'in front of it no door',
   P.dd_pickup_door('Pickup from\nLark Owl Pizza\nOrder includes\nDrink\n2 Garden Salad\n'
                    'Fries\nCookie\n@ 1200 Fable W Lantern Pkwy NW\nBrookvale, GA 90799, USA\n'
                    'Directions'), _DOOR)
eq('dd_pickup_door: ...and the offer\'s popup (no "Order includes") stays dd.placePopup, '
   'no pickup screen',
   [(P.screen_type(t)['screen'], P.dd_pickup_door(t)) for t in (
       'Pickup from\nFable Pasta\n2080 Lantern Ave NW #100\nSolvane, GA 90818, USA\nDirections',
       '. cyv F \u2018\nYJ Pickup from\nThe Fable Orient %\nG? 3050 Quill Hill Rd SE\n'
       'Solvane, GA 90839, USA\nDirections\n") 4items v')],
   [('dd.placePopup', None), ('dd.placePopup', None)])
eq('dd_pickup_door: ...nor a "Pickup from" whose "Order includes" is past DD_FROM_REACH',
   P.dd_pickup_from('Pickup from\nLark Owl Pizza\n' + 'x line\n' * 8 + 'Order includes\n'),
   False)

print(('\n%d passed, %d FAILED' % (ok, bad)) if bad else '\nAll %d python parser checks passed' % ok)
sys.exit(1 if bad else 0)
