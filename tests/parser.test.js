/* Parser tests. Run with: node tests/parser.test.js
   The OCR-mangled cases are the point — clean text is the easy half. */

var P = require('../offer-parser.js');

var pass = 0, fail = 0;

function eq(name, got, want) {
  var ok = got === want || (Math.abs(got - want) < 0.001 && typeof got === 'number');
  if (ok) { pass++; } else { fail++; console.log('FAIL  ' + name + ': got ' + got + ' want ' + want); }
}

function check(name, text, want) {
  var p = P.parse(text);
  eq(name + ' / pay', p.pay, want.pay);
  eq(name + ' / minutes', p.minutes, want.minutes);
  eq(name + ' / miles', p.miles, want.miles);
  if (want.items !== undefined) eq(name + ' / items', p.items, want.items);
}

/* ---- a total leg is never the approach, whatever the layout says ---- */
/* The mirror of rpi/test_parser.py's check of the same name. laidOutApproach
   reads the card's ORDER, and a frame holding two delivery cards has that exact
   shape while meaning something else: both legs say `total`, which is the whole
   journey in one line and cannot be the approach to itself.

   Here rather than in the shared corpus because the clause's only observable
   effect is on legDetail[].isApproach, and the corpus's parse runner compares
   with `got === want`, which is false for every list. Measured: with the clause
   removed this is the only shape in the owner's 1,166-offer week or the 303-case
   corpus whose reading moves, and nothing anywhere failed.

   The payout is printed ABOVE both totals, as on a frame where the lower
   card's payout did not read. With it below the upper card's total — row 908's
   frame, which this used to be — oneCard cuts that leg (see aCardAbove), the
   clause is never asked, and removing it failed nothing. The Python check says
   the rest. */
var _twoCards = P.parse(
  '$11.06 Includes expected tip 15 min (5.4 mi) total ' +
  'Little Caesars (3372 Belvan Rd) Carrowdene Overlook, Harrowen ' +
  '25 min (8.1 mi) total American Deli (Harrowen, GA) ' +
  'Big Gristy Rd, Harrowen');
eq('a total leg is never marked the approach / leg 0',
   _twoCards.legDetail[0].isApproach, false);
eq('a total leg is never marked the approach / leg 1',
   _twoCards.legDetail[1].isApproach, false);
eq('...and no split is published off it', _twoCards.toPickupMinutes, null);

/* ---- the real card from the driver's screenshot ---- */

check('shop & deliver (verbatim)',
  'Shop & Deliver Exclusive $7.09 Guaranteed (incl. tip) 6 items (6 units) ' +
  '34 min (3.6 mi) total Dollar General (925 Merlah Rd Nw) Hidden Forest Ct, Harrowen Accept',
  { pay: 7.09, minutes: 34, miles: 3.6, items: 6 });

/* ---- OCR damage on that same card ---- */

check('OCR: $ read as S, 0 as O',
  'Shop & Deliver S7.O9 Guaranteed (incl. tip) 6 items (6 units) 34 min (3.6 mi) total',
  { pay: 7.09, minutes: 34, miles: 3.6, items: 6 });

check('OCR: decimal read as comma',
  '$7,09 Guaranteed 34 min (3,6 mi) total',
  { pay: 7.09, minutes: 34, miles: 3.6 });

check('OCR: spacing lost around units',
  '$7.09 34min (3.6mi) total',
  { pay: 7.09, minutes: 34, miles: 3.6 });

check('OCR: 1 read as l, 5 as S',
  '$l2.4S 23 min (8.4 mi) trip',
  { pay: 12.45, minutes: 23, miles: 8.4 });

/* ---- rideshare: two legs, no total, must sum ---- */

check('rideshare pickup + trip',
  '$12.45 5 min (1.2 mi) away 23 min (8.4 mi) trip',
  { pay: 12.45, minutes: 28, miles: 9.6 });

check('hours and minutes',
  '$41.80 1 hr 4 min (26.1 mi) total',
  { pay: 41.80, minutes: 64, miles: 26.1 });

/* ---- a "total" line must not be added to the legs it summarises ---- */

check('total wins over legs',
  '$9.00 8 min (2.0 mi) to store 14 min (4.0 mi) to customer 22 min (6.0 mi) total',
  { pay: 9.00, minutes: 22, miles: 6.0 });

/* ---- things that must never be mistaken for pay ---- */

check('street numbers are not pay',
  '$7.09 6 items 34 min (3.6 mi) total Dollar General (925 Merlah Rd Nw) Hidden Forest Ct',
  { pay: 7.09, minutes: 34, miles: 3.6, items: 6 });

check('largest dollar figure wins over a promo line',
  'Was $4.50 now $11.25 20 min (5.0 mi) total',
  { pay: 11.25, minutes: 20, miles: 5.0 });

/* ---- partial reads: report what was found, flag incomplete ---- */

(function () {
  var p = P.parse('$7.09 Guaranteed (incl. tip) 6 items');
  eq('no time / pay found', p.pay, 7.09);
  eq('no time / minutes null', p.minutes, null);
  eq('no time / incomplete', p.complete, false);

  var q = P.parse('blurry nonsense with no numbers at all');
  eq('garbage / pay null', q.pay, null);
  eq('garbage / incomplete', q.complete, false);

  var r = P.parse('$7.09 34 min total');
  eq('time without miles / minutes', r.minutes, 34);
  eq('time without miles / miles null', r.miles, null);
  eq('time without miles / complete', r.complete, true);
})();

/* ---- the decimal point is the fragile character through a camera ---- */

(function () {
  // "3.6 mi" misread as "36 mi" implies 63 mph on a 34 minute errand.
  var p = P.parse('$7.09 6 items (6 units) 34 min (36 mi) total');
  eq('lost decimal recovered', p.miles, 3.6);
  eq('recovery is flagged', p.milesCorrected, true);
  eq('recovery is not uncertainty', p.milesUncertain, false);

  // A real highway trip must be left alone: 26.1 mi in 64 min is 24 mph.
  var q = P.parse('$41.80 1 hr 4 min (26.1 mi) total');
  eq('plausible distance untouched', q.miles, 26.1);
  eq('plausible not corrected', q.milesCorrected, false);

  // 40 mi in 45 min is 53 mph — fast, but a real highway run. Leave it.
  var f = P.parse('$60.00 45 min (40 mi) trip');
  eq('fast highway trip untouched', f.miles, 40);

  // Implausible but the decimal was clearly read, so this is not a lost point.
  var u = P.parse('$20.00 10 min (30.5 mi) total');
  eq('implausible with decimal is uncertain', u.milesUncertain, true);
  eq('uncertain keeps raw value', u.miles, 30.5);

  // A distance we distrust must never be turned into a mileage cost.
  var r = P.rate(u, { target: 25, costPerMile: 0.70 });
  eq('uncertain distance costs nothing', r.net, 20);
  eq('uncertain distance hides $/mile', r.perMile, null);
  eq('uncertain flag reaches the caller', r.milesUncertain, true);

  // Without the guard this offer reads as negative pay.
  var bad = P.parse('$7.09 34 min (36 mi) total');
  var br = P.rate(bad, { target: 25, costPerMile: 0.30 });
  eq('guarded rate stays positive', br.perHour > 0, true);
  eq('guarded rate matches truth', Math.round(br.perHour * 100) / 100, 10.61);
})();

/* ---- the rate math on the real offer ---- */

(function () {
  var p = P.parse('$7.09 6 items (6 units) 34 min (3.6 mi) total');

  var gross = P.rate(p, { target: 25, costPerMile: 0 });
  eq('real offer gross $/hr', Math.round(gross.perHour * 100) / 100, 12.51);
  eq('real offer verdict', gross.state, 'no');

  var net = P.rate(p, { target: 25, costPerMile: 0.30 });
  eq('real offer net $/hr', Math.round(net.perHour * 100) / 100, 10.61);

  // 6 items at 90s each adds 9 minutes of shopping the card does not mention.
  var shop = P.rate(p, { target: 25, costPerMile: 0.30, secondsPerItem: 90 });
  eq('with shopping time', Math.round(shop.perHour * 100) / 100, 8.39);
  eq('shopping minutes', shop.shopMinutes, 9);

  var generous = P.rate(p, { target: 10, costPerMile: 0 });
  eq('clears a $10 target', generous.state, 'go');

  // A rate a driver cannot reconstruct is a rate they cannot trust. Working
  // 7.09 over 34 minutes by hand gives $12.51/hr; the screen said $10.61 and
  // said nothing about the $1.08 of running costs that made up the gap. The
  // result has to carry enough to explain itself.
  eq('the deduction is reported', Math.round(net.cost * 100) / 100, 1.08);
  eq('...and the rate it came from', net.costPerMile, 0.30);
  eq('gross deducts nothing', gross.cost, 0);
  eq('...and says so', gross.costPerMile, 0);
  eq('net pay is pay less the deduction',
     Math.round(net.net * 100) / 100, Math.round((p.pay - net.cost) * 100) / 100);

  // A trip that takes no time pays infinitely well. parse() will not produce a
  // zero-minute offer, but `pad` is a number edited by hand in config.json and
  // a negative one cancels the trip out. This returned Infinity and a state of
  // 'go' - a confident ACCEPT on nonsense - while the Python threw
  // ZeroDivisionError and took the scan loop down with it.
  //
  // Since then rateSettings refuses a negative pad outright, before it reaches
  // the division: a pad that cancels the trip is the far end of one that only
  // shortens it, and the shortened trip was an ACCEPT nothing caught. The
  // rate is over the card's own minutes and says the pad was refused.
  var nil = P.rate(p, { target: 25, costPerMile: 0, pad: -p.minutes });
  eq('a pad that cancels the trip is refused', nil.refused.join(), 'pad');
  eq('...and the rate is over the card\'s own minutes', nil.minutes, p.minutes);
  var neg = P.rate(p, { target: 25, costPerMile: 0, pad: -p.minutes - 10 });
  eq('nor does a pad past it make negative time', neg.minutes, p.minutes);
})();

/* ---- a reading that cannot be true ---- */
/* From 234 offers off a real rig: three that had lost a decimal point and two
   whose misread time implied 110 and 120 mph. Every one was shown as ACCEPT, in
   green. Checked here as well as in the Python because these two files must not
   disagree about what a real offer looks like - one of them is what the rig in
   the car decides on, the other is what the phone in the hand decides on, and a
   driver comparing the two would have no way to tell which was lying. */
(function () {
  var S = { target: 25, costPerMile: 0.30 };
  function card(pay, minutes, miles) {
    return { pay: pay, minutes: minutes, miles: miles, items: null,
             complete: true, milesUncertain: false, milesCorrected: false };
  }

  var lostPoint = P.rate(card(1184.0, 20.0, 3.9), S);
  eq('$11.84 read as $1184 is not an ACCEPT', lostPoint.state, 'doubt');
  eq('...and says which figure to look at', lostPoint.doubt, 'pay');
  eq('...while still being a complete row for the journal', lostPoint.ready, true);

  var fast = P.rate(card(56.65, 63.0, 115.6), S);
  eq('115 miles in 63 minutes is not an ACCEPT', fast.state, 'doubt');
  eq('...and names the distance', fast.doubt, 'speed');

  /* The same trip with the time read correctly is the fastest real average in
     that shift, 56 mph, and must get a verdict rather than a query. */
  var realLong = P.rate(card(56.65, 123.0, 115.6), S);
  eq('...but 115 miles in 123 minutes is believed', realLong.doubt, null);
  eq('...and judged: at 30c a mile it does not clear the target', realLong.state, 'no');

  /* Only the direction that produces a wrong ACCEPT is checked. */
  eq('crawling through traffic is a PASS, not a doubt',
     P.rate(card(7.09, 34.0, 3.6), S).state, 'no');
  eq('an ordinary offer is unaffected', P.rate(card(16.05, 23.0, 8.4), S).state, 'go');

  /* Judged on the card's own time, not on what the driver added to it. */
  eq('a huge pad does not make the card a misread',
     P.rate(card(30.0, 20.0, 4.0), { target: 25, costPerMile: 0.3, pad: 300 }).doubt, null);

  eq('a two-minute card is believed', P.rate(card(5.0, 2.0, 0.5), S).doubt, null);
  eq('a one-minute card is not', P.rate(card(5.0, 1.0, 0.5), S).doubt, 'time');
  eq('a very short hop is not judged on speed',
     P.rate(card(5.0, 3.0, 0.9), S).doubt, null);
})();

/* ---- a sum of one-decimal distances has one decimal ---- */
/* 3.5 + 6.1 is 9.600000000000001 in binary floating point, and twenty of one
   shift's 234 offers reached the journal and the CSV export looking like that. */
(function () {
  var two = P.parse('$12.00 8 min (3.5 mi) pickup 20 min (6.1 mi) dropoff');
  eq('two legs are summed', two.legs, 2);
  eq('...to a distance a card could have printed', String(two.miles), '9.6');
})();

/* ---- a leg that read its distance never claims to have lost one ---- */
/* `lostMiles` says a distance was printed beside this leg and did not read, and
   legsShortADistance only ever asks it of a leg with no distance — so dropping
   the "miles === null" guard changes no verdict and no test that watches one.
   It still has to be guarded, because the field is projected into legDetail and
   written to the journal, where it is read as a statement about the card.

   A real card off the driver's shift puts a stray bracket between a leg's
   distance and the address after it; thirteen legs across the clean and damaged
   corpora sit like that, and every one has its distance. */
(function () {
  var stray = P.parse(
    '| Exclusive x le a ; $10.04 *% 497 @ Verified 16 min (6.6 mi) ; ' +
    '( Ruswold Rd, Solvane Avg. wait time at pickup: 1 min } 18 mins ' +
    '(10.2 mi) ¢ Penwoody Xing, Solvane 4, 7 mi from fast charger');
  var claims = stray.legDetail.map(function (l) { return !!l.lostMiles; });
  eq('a stray bracket after a leg with its distance claims nothing',
     claims.join(','), 'false,false,false');
  eq('...and the card is read whole', P.isWhole(stray), true);
  eq('...with both legs in the journey', stray.miles, 16.8);

  /* The case that decides the anchor's shape. Loosen it from "no word character
     before the bracket" to "any three characters" and this breaks: the leg
     after the wait line has lost its `mins`, leaving " 9 (2.6 mi)", so the
     bracket falls within three characters of the WAIT LINE's minutes and the
     wait line becomes a leg of the journey. */
  var waitHurt = P.parse('Exclusive x $9.05 12 min (4.4 mi) Pelsham Rd ' +
    'Avg. wait time at pickup: 1 min 9 (2.6 mi) Wedgemarsh Rd');
  eq('a wait line is not a leg even when the next leg lost its unit',
     waitHurt.legDetail.map(function (l) { return !!l.lostMiles; }).join(','),
     'false,false');
  eq('...so the distance that did read is not doubted',
     waitHurt.milesUncertain, false);

  /* ...and the shape it must still catch: a leg whose distance did not read,
     on a card that labels its legs with an address rather than "trip". */
  var hurt = P.parse('$21.08 5 min (1.8 mi) Grace St & Main St, Tellmoor ' +
                     '12 min (8.1 m1) Oak Ln, Harrowen');
  eq('a leg that lost its distance says so',
     hurt.legDetail.map(function (l) { return !!l.lostMiles; }).join(','),
     'false,true');
  eq('...so the reading is not whole', P.isWhole(hurt), false);
})();

/* ---- what a caller that forgets the distance gets ---- */
/* legsShortADistance takes the distance the READING ended up with, and on a
   single leg that argument is the whole guard: with it, an "Add a delivery"
   card whose distance was recovered elsewhere is left alone; without it, that
   good reading is thrown away. Every caller that ships passes it, so nothing
   reached through parse() or isWhole() exercises the omitted argument — and in
   JavaScript that is a missing argument rather than a declared default, so the
   check has to name `undefined` as well as `null`.

   It lands on doubt rather than on a number, because the two failures are not
   symmetric: a forgetful caller that lands on "certain" publishes a rate
   flattered by a distance that was never read. */
(function () {
  var lost = [{minutes: 18, miles: null, isTotal: true,
               labelled: true, lostMiles: true}];
  var kept = [{minutes: 18, miles: 7.2, isTotal: true,
               labelled: true, lostMiles: false}];
  eq('a lone leg that lost its distance, asked without one, is doubted',
     P.legsShortADistance(lost), true);
  eq('...and asked with an explicit null, the same',
     P.legsShortADistance(lost, null), true);
  eq('...and told the distance was recovered, is not',
     P.legsShortADistance(lost, 7.2), false);
  eq('...while a lone leg that never lost one is never doubted',
     [P.legsShortADistance(kept), P.legsShortADistance(kept, 7.2)].join(','),
     'false,false');
  eq('no legs at all is not a journey short of anything',
     P.legsShortADistance([]), false);
})();

/* ---- where the reader began each line ---- */
/* The mirror of rpi/test_parser.py's check of the same name. findPlaces asks
   where a line began, to refuse a town the second name the reader put on the
   NEXT line, and it asks in offsets into normalize(text) — which has already
   thrown every line break away. So the offsets are held to landing exactly
   where normalize() put each line, over every corpus text that has lines: the
   flattened text cut at them must be the lines normalized one at a time. */
(function () {
  var cases = require('./fixtures/cases.json'), lined = [];
  ['parse', 'rate', 'places', 'whole', 'ends', 'deadline', 'toPickup'].forEach(function (sec) {
    (cases[sec] || []).forEach(function (c) {
      if (c.text && c.text.indexOf('\n') >= 0) lined.push(c.text);
    });
  });
  function cutAtStarts(t) {
    var flat = P.normalize(t), cuts = [0].concat(P.lineStarts(t), [flat.length + 1]), out = [];
    for (var i = 0; i + 1 < cuts.length; i++) out.push(flat.slice(cuts[i], cuts[i + 1] - 1));
    return out;
  }
  function linesAlone(t) {
    return t.replace(/\r/g, '\n').split('\n').map(P.normalize)
      .filter(function (l) { return l; });
  }
  var wrong = lined.filter(function (t) {
    return JSON.stringify(cutAtStarts(t)) !== JSON.stringify(linesAlone(t));
  });
  eq("line_starts cuts the flattened text into the reader's own lines ("
     + lined.length + ' texts)', wrong.length, 0);
  eq('...a blank line and a CRLF each one break, and no start before the first line',
     P.lineStarts('Jimmy\n\n  Solvane \r\nPverel').join(','), '6,14');
})();

/* ---- which leg a deadline line's places came off ---- */
/* The mirror of rpi/test_parser.py's check of the same name: null, because
   the Est. delivery card's places are read off its deadline line, which is no
   leg. placeEnds and laidOutApproach, the two readers of the record, stand
   aside unless a card printed exactly two legs, so parse() cannot show it. */
(function () {
  var est = require('./fixtures/cases.json').places.filter(function (c) {
    return c.name.indexOf("Uber's Est. delivery card names both ends") === 0;
  })[0].text;
  var whose = [];
  P.findPlaces(P.normalize(est), [], P.lineStarts(est), whose);
  eq("find_places records the Est. delivery card's two places against no leg",
     JSON.stringify(whose), '[null,null]');
})();

/* ---- a Trip Planner address is one the geography can read ---- */
/* The planner prints no ZIP, so its line is "4821 Kestrel Dr, Harrowen" and
   not "..., Harrowen, GA": Advice.area takes the town off the END of a place
   and strips only a ", ST ZIP" tail, so a line ending at the state gave it no
   town at all - measured, area() is null on it - and every pair judged against
   the order in the car would have gone back to ENDS ? on the very address the
   button was pressed to read. Asked of advice.js itself, because what has to
   hold is that the two files agree, and a copy of its rule here would only
   agree with itself. The ZIP-bearing line is findAddress's shape and keeps it. */
(function () {
  var A = require('../advice.js');
  var planner = require('./fixtures/cases.json').planner;
  var named = function (n) {
    return P.findPlanner(planner.filter(function (c) { return c.name === n; })[0].text);
  };
  var printed = named('...and as the phone printed it')[0];
  var area = A.area(printed.line);
  eq('a Trip Planner address with no ZIP gives Advice.area its town',
     area && area.town, 'harrowen');
  var withZip = named('three stops in the order the screen lists them, one of them closed')[2];
  area = A.area(withZip.line);
  eq('...and one with a ZIP gives it the ZIP, as findAddress\'s line does',
     area && area.zip, '90675');
})();

/* ---- the two ends of a planner's list, one at a time ---- */
/* A sighting's `page` says each end apart, where plannerBounded says both.
   The corpus states only `bounded`, which is the two together and cannot see
   them swapped; these two cases have one end each. rpi/test_parser.py asks
   the same of planner_ends. */
(function () {
  var planner = require('./fixtures/cases.json').planner;
  var ends = function (n) {
    var e = P.plannerEnds(planner.filter(function (c) { return c.name === n; })[0].text);
    return JSON.stringify([e.top, e.bottom]);
  };
  eq('plannerEnds: a list scrolled past its first stop shows its end and not its start',
     ends('a planner scrolled past its first stop does not show its start'), '[false,true]');
  eq('...and one running on below the screen its start and not its end',
     ends('a planner whose list runs on below the screen does not show its end'),
     '[true,false]');
  // A headless page (plannerHeadless) is the foot of the list and not its
  // head, so a list stitched from a titled page over it is bounded.
  eq('plannerEnds: a headless page shows the end of the list and not its start',
     ends('a page holding only an address block and Waybill is the foot of the list'),
     '[false,true]');
  eq('...and an address block with the bar and no Waybill under it shows neither: the '
     + 'trip\'s last stop (plannerFoot) bounds nothing',
     ends('an address block with no header and the bar straight under its "View details" is '
          + 'the trip\'s last stop'), '[false,false]');
})();

/* ---- the customer sheet is no planner, by its labels and none of the planner's ----
   Each of the planner's own lines put on the 17 Oct sheet makes the page a
   planner again, and the sheet without its two labels is one too.
   rpi/test_parser.py asks find_planner the same; see customerSheet. */
(function () {
  var sheet = require('./fixtures/cases.json').planner.filter(function (c) {
    return c.name.indexOf("Measured: Uber's customer sheet is no planner") === 0;
  })[0].text;
  var only = ['Trip Planner', 'Address', 'View details', 'Waybill', 'Stop New Requests',
              'Pickup • 1 order'];
  var got = only.map(function (l) { return P.findPlanner(sheet + '\n' + l) !== null; });
  got.push(P.findPlanner(sheet.replace('Dropoff type', 'Meet outside')
    .replace('Business / Building name', 'Fable')) !== null);
  eq('findPlanner: the customer sheet with any one of the planner\'s own lines on it is a '
     + 'planner again, and without its two labels it is one too',
     JSON.stringify(got), JSON.stringify(only.map(function () { return true; }).concat([true])));
})();

/* ---- a long run of one character ----
   The mirror of rpi/test_parser.py's checks of the same names, at twice the
   length because this engine is faster: measured before the anchors, 188 ms
   for these calls over 8 kB of "l" and 54 ms for findStores' 8 kB of "1,", in
   this engine on this machine. A budget, the best of three, after a call that
   is not timed so the compiler is not what is measured. */
(function () {
  function bestMs(fn) {
    fn();
    var best = null;
    for (var i = 0; i < 3; i++) {
      var t0 = process.hrtime.bigint();
      fn();
      var ms = Number(process.hrtime.bigint() - t0) / 1e6;
      best = best === null ? ms : Math.min(best, ms);
    }
    return best;
  }
  var reads = [function (s) { return P.rate(P.parse(s), { nowMinutes: 600 }); },
               P.findAddress, P.findPlanner, P.plannerEnds, P.placePopup, P.sheetDropoff,
               P.screenType, P.deliveredScreen];
  ['l', 'S', 'lI'].forEach(function (u) {
    var run = u.repeat(8192 / u.length);
    var ms = bestMs(function () { reads.forEach(function (f) { f(run); }); });
    eq('the parser reads an 8 kB letter run in under 50 ms (' + JSON.stringify(u) + ': '
       + ms.toFixed(1) + ' ms)', ms < 50, true);
  });
  var stops = '2 stops (4.3 mi) 22 min\n' + '1,'.repeat(8192);
  var ms = bestMs(function () { P.parse(stops); });
  eq('findStores reads 16 kB of "1," under a stops line in under 50 ms (' + ms.toFixed(1)
     + ' ms)', ms < 50, true);
})();

console.log(fail ? '\n' + pass + ' passed, ' + fail + ' FAILED' : '\nAll ' + pass + ' parser checks passed');
process.exit(fail ? 1 : 0);
