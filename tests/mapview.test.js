/* The map's deciding, with no map. Run with: node tests/mapview.test.js
 *
 * WHY THIS EXISTS BESIDE rpi/test_map.py
 * The browser suite drives the real page against a real server and is the only
 * thing that can check what gets drawn. It is also the only thing that can
 * check the rate limit, and it can afford to do that ONCE: the rule is one
 * request a second, so every case costs a second of wall clock. There are
 * cases worth checking that nobody would pay seconds for — two walks in a row,
 * a cache hit in the middle of a walk, a box around a driver near the equator
 * and one near the pole — and with the clock injected they cost nothing.
 *
 * So the split is not "unit vs integration". It is: everything here runs
 * against a fake clock and a fake network, which is what makes the awkward
 * cases affordable.
 *
 * WHAT IS BEING PROTECTED
 * Two things, and they pull in opposite directions.
 *
 * Nominatim blocks projects that exceed one request a second, and being
 * blocked means this stops working for everyone who pulls the repo — not just
 * for one run. Every question must be at least a second after the last one,
 * across every loop, including the ones a future change adds.
 *
 * And a geocoder answers a misread street with a real place somewhere, at the
 * same confidence as a right one. A pin in another state must be found and
 * kept out of the view, or the one bad lookup hides the ninety good ones.
 */

var MV = require('../map-view.js');
// The town rule, which map-view no longer carries a copy of. It is handed in
// at every call, the way map.html hands it in — see MV.townOf.
var ADV = require('../advice.js');

var pass = 0, fail = 0;

function eq(name, got, want) {
  var ok = got === want
    || (typeof got === 'number' && typeof want === 'number'
        && isFinite(got) && isFinite(want) && Math.abs(got - want) < 1e-6);
  if (ok) pass++;
  else { fail++; console.log('FAIL  ' + name + ': got ' + JSON.stringify(got)
                             + ' want ' + JSON.stringify(want)); }
}

function ok_(name, cond) { eq(name, !!cond, true); }
function no_(name, cond) { eq(name, !!cond, false); }

/* ---- the middle of a set, which is a median everywhere here ---------------
 *
 * Every use of it is a set expected to contain an outlier — a GPS fix that was
 * wrong, a geocode four states away — and the whole point is that the outlier
 * does not move the answer. A mean would move the box towards the bad fix and
 * the centre towards the bad pin, softening the two tests that exist to catch
 * them. */
eq('the middle of three is the middle one', MV.median([3, 1, 2]), 2);
eq('...of four, the average of the inner two', MV.median([1, 2, 4, 10]), 3);
eq('...and of nothing, nothing', MV.median([]), null);
// The point of a median, stated as a check: one wild value does not move it.
eq('one value four states away does not move it',
   MV.median([33.9, 34.0, 34.1, 41.8]), 34.05);

/* ---- reading a position off a row --------------------------------------- */
eq('a row with both numbers and the gate\'s yes carries a fix',
   JSON.stringify(MV.fixOf({ lat: 33.9, lon: -44.5, gpsOk: true })),
   JSON.stringify({ lat: 33.9, lon: -44.5 }));
eq('a row with neither does not', MV.fixOf({ pay: 12, gpsOk: true }), null);
eq('...nor one with only a latitude', MV.fixOf({ lat: 33.9, gpsOk: true }), null);
// NaN is the one that matters. `typeof NaN === 'number'`, so a check that only
// asked the type would let it through — and one NaN in a sort makes every
// median it lands in meaningless, which is every box and the shift's centre.
eq('a NaN is not a position', MV.fixOf({ lat: 33.9, lon: NaN, gpsOk: true }), null);
eq('...and neither is an infinity',
   MV.fixOf({ lat: Infinity, lon: -44.5, gpsOk: true }), null);
// The gate is rpi/gps.py's usable(), and its answer is on the row. Read here,
// never worked out again: a mode-3 fix gpsd itself put at 129 m is the same
// two numbers as a clear sky's, and only `gpsOk` tells them apart.
eq('a fix the GPS gate refused is no position here',
   MV.fixOf({ lat: 33.9526, lon: -44.5499, gpsErr: 129.2, gpsMode: 3,
              gpsOk: false, gpsWhy: 'rough' }), null);
eq('...nor one nobody judged — a row from before the gate, or not from the rig',
   MV.fixOf({ lat: 33.9526, lon: -44.5499 }), null);
eq('...and the refusal says which, so a count can say it',
   MV.fixRefused({ lat: 33.9526, lon: -44.5499, gpsOk: false, gpsWhy: 'rough' }),
   'rough');
eq('...or that nobody judged it',
   MV.fixRefused({ lat: 33.9526, lon: -44.5499 }), 'unjudged');
eq('a usable fix is not a refusal',
   MV.fixRefused({ lat: 33.9526, lon: -44.5499, gpsOk: true }), null);
eq('...and a row with no coordinate is not one either: it did not know',
   MV.fixRefused({ pay: 12 }), null);

/* ---- where a map opens (openingView, newestFix; 20 Nov 2026) --------------
 *
 * The three maps opened on one metro written into each page. They open on
 * the first position the page has, best first, and on the neutral view (the
 * lower 48, zoom 4) only with none. */
eq('a map with nothing to open on opens on the neutral view',
   JSON.stringify(MV.openingView([null, null], 12)), '{"center":[39.8,-98.6],"zoom":4}');
eq('...and with no candidates at all',
   JSON.stringify(MV.openingView()), JSON.stringify(MV.NEUTRAL_VIEW));
eq('...a copy, so a page moving its centre cannot move the neutral view',
   MV.openingView([]).center !== MV.NEUTRAL_VIEW.center, true);
eq('the first position wins, in either shape, at the zoom asked',
   JSON.stringify([MV.openingView([null, { lat: 33.95, lon: -44.55 }, [10, 20]], 12),
                   MV.openingView([[33.96, -44.54]], 13)]),
   JSON.stringify([{ center: [33.95, -44.55], zoom: 12 }, { center: [33.96, -44.54], zoom: 13 }]));
eq('...and something that is not a position is passed over, not opened on',
   JSON.stringify(MV.openingView([{ lat: NaN, lon: 1 }, [120, 0], { lat: 'x' }, [33.9, -44.5]])),
   JSON.stringify({ center: [33.9, -44.5], zoom: 12 }));
eq('the newest fix is the newest row the gate passed, by its time',
   JSON.stringify(MV.newestFix([
     { at: 3000, lat: 33.97, lon: -44.53, gpsOk: false, gpsWhy: 'rough' },
     { at: 2000, lat: 33.96, lon: -44.54, gpsOk: true },
     { at: 1000, lat: 33.95, lon: -44.55, gpsOk: true },
     { lat: 33.94, lon: -44.56, gpsOk: true }])),
   JSON.stringify({ lat: 33.96, lon: -44.54 }));
eq('...and none for rows that carry none', MV.newestFix([{ at: 1, pay: 9 }]), null);
eq('...nor for no rows', MV.newestFix(null), null);

/* ---- you are here --------------------------------------------------------
 *
 * The beat's newest fix, as both maps draw it. Harrowen Square, a public
 * place; 27.8 m is the owner's receiver indoors, 129.2 m a four-satellite fix
 * real gpsd made mode 3. `freshFor` is how long gps.py said the fix stayed
 * inside its staleness rule when the beat left. */
var BEAT = { lat: 33.9526, lon: -44.5499, gpsAge: 0.6, gpsErr: 27.8,
             gpsMode: 3, gpsOk: true, gpsWhy: null, freshFor: 19.4 };
var dot = MV.hereDot(BEAT, 1400);
eq('a usable fix is a dot where it is', dot && dot.lat, 33.9526);
eq('...with a circle the size of its own error', dot && dot.err, 27.8);
eq('...and a label giving the error and the age', dot && dot.label, '±28 m · 2 s old');
eq('...not greyed while fresh', dot && dot.grey, false);
var silent = MV.hereDot(BEAT, 25000);
// The beat stopped coming. The fix is still where the car WAS, but "2 s old"
// would be a claim about now, so the age keeps counting and the dot goes grey.
eq('a dot whose beat stopped coming greys once its time is up',
   silent && silent.grey, true);
eq('...and its age keeps counting, not frozen at the beat', silent && silent.label,
   '±28 m · 26 s old');
var stale = MV.hereDot({ lat: 33.9526, lon: -44.5499, gpsAge: 45.0, gpsErr: 12.0,
                         gpsMode: 3, gpsOk: false, gpsWhy: 'stale', freshFor: 0 }, 500);
eq('a fix the gate called stale is drawn grey, where it was',
   stale && [stale.lat, stale.grey, stale.label].join('|'), '33.9526|true|±12 m · 46 s old');
var rough = MV.hereDot({ lat: 33.9526, lon: -44.5499, gpsAge: 0.5, gpsErr: 129.2,
                         gpsMode: 3, gpsOk: false, gpsWhy: 'rough' }, 0);
eq('a rough fix is not drawn, and says why with the figure',
   rough && [rough.lat, rough.line].join('|'), '|GPS too rough here (±129 m)');
eq('a fix with no error figure says so rather than vanishing',
   (MV.hereDot({ lat: 33.9526, lon: -44.5499, gpsOk: false, gpsWhy: 'unrated' }, 0)
    || {}).line, MV.GPS_REFUSED.unrated);
var stuck = MV.hereDot({ lat: 33.9526, lon: -44.5499, gpsAge: 0.6, gpsErr: 16.8,
                         gpsMode: 3, gpsOk: false, gpsWhy: 'frozen' }, 0);
eq('a frozen fix is not drawn as where the car is, and says it is stuck',
   stuck && [stuck.lat, stuck.line].join('|'), '|GPS stuck on one spot');
eq('no fix at all is nothing drawn and nothing said', MV.hereDot(null, 0), null);
eq('...and a beat that says no fix is the same', MV.hereDot({ lat: null }, 0), null);
eq('a fix with no time left on it is grey from the start',
   (MV.hereDot({ lat: 33.9526, lon: -44.5499, gpsAge: 0.5, gpsErr: 12, gpsMode: 3,
                 gpsOk: true }, 10) || {}).grey, true);
eq('minutes past the first sixty seconds',
   (MV.hereDot(BEAT, 185000) || {}).label, '±28 m · 3 min old');
// The rig map's corner (the owner's snaps of 22 Dec 2026: "±5 m · 0 s old"):
// the error alone while the fix is fresh and under five seconds old, the age
// once it grows, and always on a grey dot.
eq('the corner says the error alone while the fix is under five seconds old',
   JSON.stringify([dot.brief, (MV.hereDot(BEAT, 5000) || {}).brief, silent.brief,
                   stale.brief]),
   JSON.stringify(['±28 m', '±28 m · 6 s old', '±28 m · 26 s old', '±12 m · 46 s old']));
// One car mark: the live dot on the card's fix draws the dot alone.
var FIX_HERE = { lat: 33.9526, lon: -44.5499 };
eq('the live dot within 60 m of the card\'s fix, bright, is one car mark; moved off, '
   + 'grey, or missing it is two',
   JSON.stringify([MV.oneCarMark(dot, FIX_HERE),
                   MV.oneCarMark(dot, { lat: 33.9526 + 0.0004, lon: -44.5499 }),
                   MV.oneCarMark(dot, { lat: 33.9526 + 0.0007, lon: -44.5499 }),
                   MV.oneCarMark(silent, FIX_HERE), MV.oneCarMark(null, FIX_HERE),
                   MV.oneCarMark(dot, null)]),
   JSON.stringify([true, true, false, false, false, false]));

/* ---- straight-line miles ------------------------------------------------ */
// A degree of latitude is about 69 miles, everywhere.
ok_('a degree of latitude is about 69 miles',
    Math.abs(MV.crowMiles({ lat: 33, lon: -84 }, { lat: 34, lon: -84 }) - 69) < 0.5);
// ...and a degree of longitude is that times the cosine of the latitude, which
// at 33°N is about 58. Getting this backwards would draw every box a fifth too
// narrow in the direction this driver's metro is widest.
ok_('a degree of longitude at 33°N is about 58',
    Math.abs(MV.crowMiles({ lat: 33, lon: -84 }, { lat: 33, lon: -83 }) - 57.9) < 1);
eq('a point is no distance from itself',
   MV.crowMiles({ lat: 33.9, lon: -44.5 }, { lat: 33.9, lon: -44.5 }), 0);

/* ---- how far out of the way a stop is -------------------------------------
 *
 * The driver's own question about a second offer: is the pickup on the way to
 * where I am already going, or behind me? Three points, and the answer is what
 * the stop adds to the trip. */
var HERE = { lat: 33.90, lon: -44.50 };
var AHEAD = { lat: 34.00, lon: -44.50 };          // due north, about 7 miles
ok_('a stop on the line adds nothing',
    Math.abs(MV.detour(HERE, { lat: 33.95, lon: -44.50 }, AHEAD)) < 0.01);
// Half way there and half a degree east: out and back again.
ok_('a stop off to the side adds the going and the coming back',
    MV.detour(HERE, { lat: 33.95, lon: -44.20 }, AHEAD) > 20);
// The case the driver is really asking about. A pickup BEHIND you costs twice
// the distance back to it, and on a map alone that is easy to misjudge: the
// pin looks close, and it is close — in the wrong direction.
var BACK = MV.detour(HERE, { lat: 33.80, lon: -44.50 }, AHEAD);
ok_('a stop behind you costs twice the distance back to it (%s)',
    Math.abs(BACK - 2 * MV.crowMiles(HERE, { lat: 33.80, lon: -44.50 })) < 0.01);
// Two points is not a smaller detour. It is no answer at all, and computed
// anyway it comes out zero — which reads as "right on your way", which is the
// most expensive thing this could get wrong.
eq('with nowhere to be going, there is no detour to state',
   MV.detour(HERE, AHEAD, null), null);
eq('...nor with nothing to go by way of', MV.detour(HERE, null, AHEAD), null);
eq('...nor with no idea where the car is', MV.detour(null, HERE, AHEAD), null);

/* ...and with the held order's restaurant still ahead (MV.detourThrough):
   the run already committed to is car -> restaurant -> its end, and the new
   pickup goes before the restaurant or after it, whichever is less. Worked
   out here as the two runs' own lengths, leg by leg — never through
   MV.detour — so the check is the definition, not the code again. */
function runMi(pts) {
  var m = 0;
  for (var k = 0; k + 1 < pts.length; k++) m += MV.crowMiles(pts[k], pts[k + 1]);
  return m;
}
var REST_N = { lat: 33.97, lon: -44.50 };          // the restaurant, ahead
var NEW_NE = { lat: 33.985, lon: -44.47 };         // the new pickup, past it
var NEW_S = { lat: 33.89, lon: -44.53 };           // ...or behind the car
eq('with no restaurant ahead, the figure through the held run is MV.detour\'s exactly',
   MV.detourThrough(HERE, NEW_NE, [], AHEAD).miles, MV.detour(HERE, NEW_NE, AHEAD));
var thruAfter = MV.detourThrough(HERE, NEW_NE, [REST_N], AHEAD);
var baseRun = runMi([HERE, REST_N, AHEAD]);
eq('with the restaurant ahead, the figure is the run with the new pickup in its best '
   + 'place, less car -> restaurant -> end: here after the restaurant',
   [thruAfter.gap, thruAfter.miles.toFixed(4)].join(','),
   [1, (Math.min(runMi([HERE, NEW_NE, REST_N, AHEAD]),
                 runMi([HERE, REST_N, NEW_NE, AHEAD])) - baseRun).toFixed(4)].join(','));
ok_('...which is not the figure measured to the end alone (' + thruAfter.miles.toFixed(2)
    + ' against ' + MV.detour(HERE, NEW_NE, AHEAD).toFixed(2) + ')',
    Math.abs(thruAfter.miles - MV.detour(HERE, NEW_NE, AHEAD)) > 0.1);
var thruBefore = MV.detourThrough(HERE, NEW_S, [REST_N], AHEAD);
eq('...and a pickup behind the car goes before the restaurant',
   [thruBefore.gap, thruBefore.miles.toFixed(4)].join(','),
   [0, (Math.min(runMi([HERE, NEW_S, REST_N, AHEAD]),
                 runMi([HERE, REST_N, NEW_S, AHEAD])) - baseRun).toFixed(4)].join(','));
eq('...and a restaurant with no point is no figure, not a run without it',
   MV.detourThrough(HERE, NEW_NE, [null], AHEAD), null);

/* ...and with TWO orders in the car (Stage 6): the run is the car, every
   pickup not yet visited, then both ends — in the order a Trip Planner
   listing both gives (MV.heldRuns, off server.js's `planAt`), or else both
   ways round, with a figure only where the two ways give one answer
   (MV.detourOrders, the street-stretch rule). Invented places. */
var PLAN2 = [
  { kind: 'pickup', name: 'Larkspur Tacos', street: '310 Mill St', city: 'Ruswold',
    line: '310 Mill St, Ruswold, GA 90675', of: 'b@2' },
  { kind: 'dropoff', name: 'Lee M.', street: '77 Birch Ln', city: 'Ruswold',
    line: '77 Birch Ln, Ruswold' },
  { kind: 'pickup', name: 'Wren Street Noodles', street: '12 Wren St', city: 'Harrowen',
    line: '12 Wren St, Harrowen, GA 90660', of: 'a@1' },
  { kind: 'dropoff', name: 'Pat Q.', street: '4821 Kestrel Dr', city: 'Harrowen',
    line: '4821 Kestrel Dr, Harrowen' }];
var ORD2 = [{ n: 1, holdId: 'a@1', end: '4821 Kestrel Dr, Harrowen, GA 90660', planAt: 3 },
            { n: 2, holdId: 'b@2', end: '77 Birch Ln, Ruswold, GA 90675', planAt: 1 }];
function runSaid(r) { return r.map(function (e) { return e.n ? 'D' + e.n : e.q.split(',')[0]; }).join(' > '); }
/* Where the held order's run starts with no card's fix (MV.routeFrom): the
   live fix, kept until the car is ROUTE_MOVE_M from it or the leg changes,
   so the road is asked once per leg and per ~300 m, never per GPS fix. */
var RF0 = { lat: 33.9526, lon: -44.5499 };
var rf = MV.routeFrom(null, RF0, 'end|pick');
eq('[road run] the run starts at the live fix, for its leg',
   JSON.stringify(rf), JSON.stringify({ at: RF0, leg: 'end|pick' }));
eq('[road run] ...and a fix 100 m on keeps that start, the same object: no new '
   + 'question', MV.routeFrom(rf, { lat: 33.9535, lon: -44.5499 }, 'end|pick'), rf);
var rfFar = MV.routeFrom(rf, { lat: 33.9556, lon: -44.5499 }, 'end|pick');
ok_('[road run] ...a fix ~330 m on starts it again from there',
    rfFar !== rf && rfFar.at.lat === 33.9556);
var rfLeg = MV.routeFrom(rf, { lat: 33.9527, lon: -44.5499 }, 'end');
ok_('[road run] ...and so does a new leg (a pickup visited), however near',
    rfLeg !== rf && rfLeg.leg === 'end' && rfLeg.at.lat === 33.9527);
eq('[road run] ...the move is 300 m, chosen', MV.ROUTE_MOVE_M, 300);
eq('[road run] ...and with no fix there is no start: the straight run, as before',
   MV.routeFrom(rf, null, 'end|pick'), null);
eq('[road run] ...nor with a fix missing a number (no lat, a NaN lon)',
   JSON.stringify([MV.routeFrom(rf, { lon: -44.5499 }, 'end|pick'),
                   MV.routeFrom(null, { lat: 33.9526, lon: NaN }, 'end|pick')]),
   '[null,null]');

var hr = MV.heldRuns(PLAN2, ORD2, []);
eq('one planner listing both orders sets the run order',
   JSON.stringify([hr.known, hr.runs.map(runSaid)]),
   JSON.stringify([true, ['310 Mill St > D2 > 12 Wren St > D1']]));
var hrDone = MV.heldRuns(PLAN2, ORD2, ['310 Mill St, Ruswold, GA 90675']);
eq('...less a pickup the car has visited',
   hrDone.runs.map(runSaid).join(' | '), 'D2 > 12 Wren St > D1');
// No planner that places both ends — two apps, or the planner of one order
// — and the ends go both ways round after the pickups, in the planner's
// order: nothing chooses between them.
var cross = MV.heldRuns(PLAN2, [ORD2[0], Object.assign({}, ORD2[1], { planAt: null })], []);
eq('...and with no planner placing both ends, both orderings of the two ends',
   JSON.stringify([cross.known, cross.runs.map(runSaid)]),
   JSON.stringify([false, ['310 Mill St > 12 Wren St > D1 > D2',
                           '310 Mill St > 12 Wren St > D2 > D1']]));
eq('...two "ends" at one stop of the list, or at a pickup, are no order either',
   [MV.heldRuns(PLAN2, [ORD2[0], Object.assign({}, ORD2[1], { planAt: 3 })], []).known,
    MV.heldRuns(PLAN2, [ORD2[0], Object.assign({}, ORD2[1], { planAt: 0 })], []).known].join(','),
   'false,false');
eq('...each order\'s own run, for the map when the order is not known: its pickups, its end',
   cross.own.map(runSaid).join(' | '), '12 Wren St > D1 | 310 Mill St > D2');
eq('...and an end nobody named is no run at all',
   MV.heldRuns(PLAN2, [ORD2[0], Object.assign({}, ORD2[1], { end: null })], []), null);

/* ...and DRAWN with an approximate end (the owner's snap of 29 Oct: ① no
   pin, its answers one area; ② at its corner — the run went car -> D2 and
   left ① out): each end its pin or its area, faded, in the run's order;
   a place with no point at all left out and said. Drawing only: the figure
   (detourOrders over pins) is not handed these points. Invented places. */
var AREA1 = { lat: 34.01, lon: -44.52, approx: true, n: 4, miles: 0.24 },
    CORNER2 = { lat: 34.03, lon: -44.36 }, MILL = { lat: 34.02, lon: -44.36 },
    WREN = { lat: 33.96, lon: -44.55 };
var atAll = {};
atAll[ORD2[0].end] = AREA1; atAll[ORD2[1].end] = CORNER2;
atAll['310 Mill St, Ruswold, GA 90675'] = MILL; atAll['12 Wren St, Harrowen, GA 90660'] = WREN;
var drawnKnown = MV.heldRunsDrawn(hr, atAll);
eq('[two drawn] the planner\'s order through both ends, ①\'s area in its place',
   JSON.stringify([drawnKnown.lines, drawnKnown.skip]),
   JSON.stringify([[[MILL, CORNER2, WREN, AREA1]], null]));
var atNo1 = Object.assign({}, atAll);
delete atNo1[ORD2[0].end];
var drawnOwn = MV.heldRunsDrawn(cross, atNo1);
eq('[two drawn] ...the order not known: ONE run, the cheaper ordering (the owner, 22 Dec '
   + '2026), not each order\'s own; an end with no point left out and said',
   JSON.stringify([drawnOwn.lines, drawnOwn.skip, drawnOwn.run]),
   JSON.stringify([[[MILL, WREN, CORNER2]], 'route skips 1 dropoff, not found', 0]));
// Both ends found: the ordering whose whole drive is shorter from the car is
// the one drawn — here ②'s corner (east) first is far the longer way round
// from a car in Tellmoor north of ①'s area, so ① first.
var atBoth = Object.assign({}, atAll);
var CAR_N = { lat: 34.06, lon: -44.53 };
var dBoth = MV.heldRunsDrawn(cross, atBoth, CAR_N);
var lenOf = function (pts) {
  var m = 0;
  for (var q = 0; q + 1 < pts.length; q++) m += MV.crowMiles(pts[q], pts[q + 1]);
  return m;
};
eq('[two drawn] ...both ends found: the ordering with the shorter whole drive from the car',
   JSON.stringify([dBoth.run, dBoth.lines.length]),
   JSON.stringify([lenOf([CAR_N, MILL, WREN, AREA1, CORNER2])
                   < lenOf([CAR_N, MILL, WREN, CORNER2, AREA1]) ? 0 : 1, 1]));
eq('[two drawn] ...and the planner\'s order is drawn whatever is shorter',
   MV.heldRunsDrawn(hr, atAll, CAR_N).run, 0);
eq('[two drawn] ...and no runs, nothing', MV.heldRunsDrawn(null, atAll), null);
/* ...and a held DoorDash order with no end read yet (the owner's snaps of 31
   Oct, an Uber and a DoorDash order at once): its hold carries its card's map
   label (server.js, `dropoffGuess` at the Took), which Map view searches and
   draws for ② as it does a card's — the same rule, MV.guessOf, on the hold's
   shape — and nothing once a screen gave it an end, a town only included. */
eq('[two drawn] a held DoorDash order\'s map label is its guessed end until an end is read',
   JSON.stringify([MV.guessOf({ app: 'doordash', dropoff: null,
                                dropoffGuess: { line: '61 Saddle Cv', from: MV.GUESS_FROM } }),
                   MV.guessOf({ app: 'doordash', dropoff: 'Fabletown, GA 90799',
                                dropoffGuess: { line: '61 Saddle Cv', from: MV.GUESS_FROM } }),
                   MV.guessOf({ app: 'doordash', dropoff: null, dropoffGuess: null })]),
   JSON.stringify(['61 Saddle Cv', null, null]));
eq('[two drawn] ...the figure is still refused with an approximate end (no pin in `found`)',
   MV.detourOrders({ lat: 33.95, lon: -44.55 }, { lat: 34.0, lon: -44.56 },
                   [[null, CORNER2]]), null);

// The car at Harrowen Square; ① ends 7 mi north, ② 9 mi east, and the new
// pickup a few blocks off the road north. North first, it is on the way
// (0.09 mi); east first it is 2.27 mi out of the way: two answers.
var SQ2 = { lat: 33.95, lon: -44.55 }, N2 = { lat: 34.05, lon: -44.55 },
    E2 = { lat: 33.95, lon: -44.40 }, P2 = { lat: 34.0, lon: -44.56 };
var both = MV.detourOrders(SQ2, P2, [[N2, E2], [E2, N2]]);
eq('cross-app orderings that disagree give no figure',
   JSON.stringify([both.stated, both.lo.toFixed(2), both.hi.toFixed(2)]),
   JSON.stringify([false, '0.09', '2.27']));
var atCar = MV.detourOrders(SQ2, { lat: 33.9505, lon: -44.5505 }, [[N2, E2], [E2, N2]]);
eq('...and orderings that agree, here both on the way, give one',
   [atCar.stated, atCar.hi < MV.ON_WAY_MI].join(','), 'true,true');
eq('...the order known is one run, its figure detourThrough\'s through both ends',
   MV.detourOrders(SQ2, P2, [[N2, E2]]).lo, MV.detourThrough(SQ2, P2, [N2], E2).miles);
eq('...and a point missing is no figure', MV.detourOrders(SQ2, P2, [[N2, null]]), null);
// The least's gap, not the first's (22 Dec 2026): east first listed first,
// the figure's 0.09 is north first's, and so is the leg drawn.
var dearFirst = MV.detourOrders(SQ2, P2, [[E2, N2], [N2, E2]]);
eq('...the gap and run drawn are the least\'s, not the first ordering\'s',
   JSON.stringify([dearFirst.run, dearFirst.gap.gap, dearFirst.gap.miles.toFixed(2)]),
   JSON.stringify([1, MV.detourThrough(SQ2, P2, [N2], E2).gap,
                   MV.detourThrough(SQ2, P2, [N2], E2).miles.toFixed(2)]));

/* ---- the route as DRAWN (the owner, 22 Dec 2026) --------------------------
 *
 * "The routing should try to make the most efficient path to pickup and drop
 * off the orders." Drawing only: the figure is still detourThrough's. Car at
 * Harrowen Square, the held order ending 7 mi north at N2, the new pickup a
 * few blocks off that road (P2). Invented places. */
var DR_NEAR_END = { lat: 34.03, lon: -44.551 };  // on the way, short of N2
var DR_PAST_END = { lat: 34.09, lon: -44.55 };   // beyond N2, further north
var dNear = MV.drawnRoute(SQ2, P2, [[N2]], DR_NEAR_END);
eq('[drawn route] a drop on the way to the held end comes straight after its pickup',
   JSON.stringify([dNear.gap.gap, dNear.drop.gap, dNear.drop.to === N2]),
   JSON.stringify([0, 0, true]));
var dPast = MV.drawnRoute(SQ2, P2, [[N2]], DR_PAST_END);
eq('[drawn route] ...one past it comes last, after the held end, with no leg on',
   JSON.stringify([dPast.gap.gap, dPast.drop.gap, dPast.drop.from === N2, dPast.drop.to]),
   JSON.stringify([0, 1, true, null]));
eq('[drawn route] ...no drop is the pickup alone, the gap detourThrough\'s',
   JSON.stringify([MV.drawnRoute(SQ2, P2, [[N2]], null).drop,
                   MV.drawnRoute(SQ2, P2, [[N2]], null).gap.gap]),
   JSON.stringify([null, MV.detourThrough(SQ2, P2, [], N2).gap]));
eq('[drawn route] ...the router\'s gap is kept where it gave the figure (force.gap)',
   JSON.stringify([MV.drawnRoute(SQ2, P2, [[E2, N2]], null, { gap: 1 }).gap.gap,
                   MV.drawnRoute(SQ2, P2, [[E2, N2]], null, { gap: 5 }).gap.gap]),
   JSON.stringify([1, MV.detourThrough(SQ2, P2, [E2], N2).gap]));
eq('[drawn route] ...with two orderings, the cheaper WHOLE drive; one pinned by force.run',
   JSON.stringify([MV.drawnRoute(SQ2, P2, [[E2, N2], [N2, E2]], null).run,
                   MV.drawnRoute(SQ2, P2, [[E2, N2], [N2, E2]], null, { run: 0 }).run]),
   JSON.stringify([lenOf([SQ2, N2, E2]) < lenOf([SQ2, E2, N2]) ? 1 : 0, 0]));
eq('[drawn route] ...no car, no pickup or no run is no route',
   [MV.drawnRoute(null, P2, [[N2]]), MV.drawnRoute(SQ2, null, [[N2]]),
    MV.drawnRoute(SQ2, P2, [[]])].join(','), ',,');
eq('[drawn route] cheaperRun: 0 for one run; the shorter from the car for two',
   JSON.stringify([MV.cheaperRun(SQ2, [[N2]]), MV.cheaperRun(SQ2, [[E2, N2], [N2, E2]])]),
   JSON.stringify([0, lenOf([SQ2, N2, E2]) < lenOf([SQ2, E2, N2]) ? 1 : 0]));
eq('[drawn route] the stops numbered with the drop: straight after the pickup, last, '
   + 'between two later stops',
   JSON.stringify([MV.stopOrder(1, 0, 0), MV.stopOrder(1, 0, 1), MV.stopOrder(3, 1, 2)]),
   JSON.stringify([{ pickup: 1, stops: [3], drop: 2 }, { pickup: 1, stops: [2], drop: 3 },
                   { pickup: 2, stops: [1, 3, 5], drop: 4 }]));
eq('[drawn route] ...and nothing for a drop before its pickup or past the last stop',
   JSON.stringify([MV.stopOrder(2, 1, 0), MV.stopOrder(2, 0, 3), MV.stopOrder(2, 0, 0.5)]),
   JSON.stringify([null, null, null]));
eq('[drawn route] the road to a drop straight after the pickup is cut at the pickup',
   JSON.stringify(MV.splitAt([[33.95, -44.55], [33.97, -44.555], [34.0, -44.56],
                              [34.02, -44.555], [34.05, -44.55]], P2)),
   JSON.stringify([[33.95, -44.55], [33.97, -44.555], [34.0, -44.56]]));
eq('[drawn route] ...and no line, or one nearest the pickup at its start, is nothing to draw',
   [MV.splitAt(null, P2), MV.splitAt([[34.0, -44.56], [34.05, -44.55]], P2)].join(','), ',');

/* ---- the card's own disc --------------------------------------------------
 *
 * The design study's wrong-branch case, in invented points round Harrowen
 * Square: a 9.4 mi card, a fix the gate passed, and the map's McDonald's
 * 21.8 mi north of it — the right branch was 2.1 mi away and the map never
 * returned it. With the order in the car ending 20.2 mi east, the panel's old
 * arithmetic printed "+31.3 mi out of your way" off that pin. A straight line
 * cannot beat the road, so a pin 21.8 mi from where the card came up cannot
 * be the pickup of a job the card says is 9.4 mi in all. */
var SQUARE = { lat: 33.9526, lon: -44.5499 };
var WRONG_BRANCH = { lat: 34.2683, lon: -44.5499 };   // 21.8 mi north
var RIGHT_BRANCH = { lat: 33.9830, lon: -44.5499 };   // 2.1 mi north
var HELD_END = { lat: 33.9526, lon: -44.1974 };       // 20.2 mi east
function card(extra) {
  return Object.assign({ lat: SQUARE.lat, lon: SQUARE.lon, gpsAge: 0.6,
                         gpsErr: 27.8, gpsMode: 3, gpsOk: true, gpsWhy: null,
                         miles: 9.4, hasTotal: true, legs: 1, whole: true,
                         milesUncertain: false, milesCorrected: false,
                         earlyLook: false, doubt: null }, extra || {});
}
eq('the wrong-branch case is the one the study measured: +31.3 off the pin',
   MV.detour(SQUARE, WRONG_BRANCH, HELD_END).toFixed(1), '31.3');
eq('a same-brand pin 21.8 mi from a fresh fix on a 9.4 mi card is refused, '
   + 'not printed as "+31.3"',
   MV.againstCard(card(), SQUARE, WRONG_BRANCH, "McDonald's", 'new'),
   "wrong pin for McDonald's — 21.8 mi from you, past the card's 9.4 mi");
eq('...and the right branch, 2.1 mi away, passes',
   MV.againstCard(card(), SQUARE, RIGHT_BRANCH, "McDonald's", 'new'), null);
// The half mile of slack is the edge, both sides of it: 9.4 + 0.5 = 9.9.
var EDGE_IN = { lat: SQUARE.lat + 9.85 / 69.05, lon: SQUARE.lon };
var EDGE_OUT = { lat: SQUARE.lat + 9.95 / 69.05, lon: SQUARE.lon };
eq('a pin just inside the card\'s distance plus half a mile passes',
   MV.againstCard(card(), SQUARE, EDGE_IN, 'X', 'new'), null);
ok_('...and one just past it is refused',
    MV.againstCard(card(), SQUARE, EDGE_OUT, 'X', 'new'));
// The rig's repair is not the screen's figure, as statedBy() says.
eq('a figure the rig put a decimal back in says so',
   MV.againstCard(card({ milesCorrected: true }), SQUARE, WRONG_BRANCH,
                  "McDonald's", 'new'),
   "wrong pin for McDonald's — 21.8 mi from you, past the card's 9.4 mi "
   + '(rig-corrected)');
// Two legs the rig summed are a yardstick as a printed total is; the summed
// figure, never the approach leg (`toPickupMiles`), whose only slack would be
// the half mile against motion nobody has measured.
eq('two legs the rig summed are a yardstick too',
   MV.cardYardstick(card({ hasTotal: false, legs: 2 })).miles, 9.4);
eq('...measured on the summed figure, not the approach leg',
   MV.cardYardstick(card({ toPickupMiles: 1.2 })).miles, 9.4);
// Every reason a card is no yardstick, each reached.
eq('a card that states no distance is no yardstick',
   MV.againstCard(card({ miles: null }), SQUARE, WRONG_BRANCH, 'X', 'new'),
   'this card states no distance to check the pickup pin against');
eq('a card judge() would not trust is no yardstick',
   MV.againstCard(card({ whole: false }), SQUARE, WRONG_BRANCH, 'X', 'new'),
   'the rig does not trust this card\'s distance, so the pickup pin cannot '
   + 'be checked');
eq('...nor one whose distance the rig doubted',
   MV.cardYardstick(card({ milesUncertain: true })).why, 'untrusted');
eq('...nor one rate() doubted a figure of',
   MV.cardYardstick(card({ doubt: 'speed' })).why, 'untrusted');
eq('an Early look card is never a yardstick',
   MV.againstCard(card({ earlyLook: true }), SQUARE, RIGHT_BRANCH, 'X', 'new'),
   'an Early look card may not measure from your car — no yardstick yet');
eq('a one-leg card (DoorDash\'s shape) has no yardstick yet',
   MV.againstCard(card({ hasTotal: false, legs: 1 }), SQUARE, RIGHT_BRANCH,
                  'X', 'new'),
   'this kind of card may not count the drive to the pickup — no yardstick '
   + 'yet');

// The card's own fix, and every reason there is none to measure from.
eq('a card\'s fix the gate passed is where it is measured from',
   JSON.stringify(MV.cardFix(card()).at), JSON.stringify(SQUARE));
eq('a card with no coordinate says it came up without a GPS fix',
   MV.fixLine(MV.cardFix(card({ lat: null, lon: null, gpsOk: null })), 'new'),
   'this card came up without a GPS fix');
eq('a rough fix says it is too rough, with the figure',
   MV.fixLine(MV.cardFix(card({ gpsErr: 129.2, gpsOk: false, gpsWhy: 'rough' })),
              'new'),
   'GPS fix on this card too rough to measure from (±129 m)');
eq('a fix with no accuracy says so',
   MV.fixLine(MV.cardFix(card({ gpsErr: null, gpsOk: false, gpsWhy: 'unrated' })),
              'new'),
   'GPS on this card gave no accuracy to measure from');
eq('a fix with no 2D/3D mode says so',
   MV.fixLine(MV.cardFix(card({ gpsMode: null, gpsOk: false, gpsWhy: 'nomode' })),
              'new'),
   'GPS on this card had no 2D/3D fix to measure from');
// The owner's VK-162 under gpsd's binary mode: one position repeated while
// the car drove. rpi/gps.py refuses it as `frozen`.
eq('a fix the GPS kept repeating while the car moved says it was stuck',
   MV.fixLine(MV.cardFix(card({ gpsOk: false, gpsWhy: 'frozen' })), 'new'),
   'GPS on this card was stuck on one spot, so nothing to measure from');
eq('a coordinate nobody judged is not a fix either',
   MV.fixLine(MV.cardFix(card({ gpsOk: undefined, gpsWhy: undefined })), 'new'),
   'GPS fix on this card was never judged, so nothing to measure from');

// The order in the car, checked against its OWN card the same way.
eq('the held order\'s end is checked against its own card',
   MV.againstCard(card({ miles: 9.4 }), SQUARE, HELD_END, 'Gorrel Springs Rd',
                  'held'),
   "wrong pin for Gorrel Springs Rd — 20.2 mi from your order's card, past "
   + 'its 9.4 mi');
eq('...and passes when its card allows it',
   MV.againstCard(card({ miles: 22.0 }), SQUARE, HELD_END, 'X', 'held'), null);
// A hold with no card is not a card without a fix: a holding.json written
// before the server kept the card has none, and nobody measured its GPS.
eq('a held order with no card says no card was kept, not that it had no fix',
   MV.fixLine(MV.cardFix(undefined), 'held'),
   'the rig kept no card for the order in your car, so its end cannot be '
   + 'checked');
eq('...while a held card that came up with no coordinate says that',
   MV.fixLine(MV.cardFix(card({ lat: null, lon: null, gpsOk: null })), 'held'),
   'the order in your car came up without a GPS fix, so its end cannot be '
   + 'checked');
eq('...and a rough one, with the figure',
   MV.fixLine(MV.cardFix(card({ gpsErr: 88.0, gpsOk: false, gpsWhy: 'rough' })),
              'held'),
   'GPS fix on the order in your car too rough to check its end (±88 m)');
eq('...and a stuck one',
   MV.fixLine(MV.cardFix(card({ gpsOk: false, gpsWhy: 'frozen' })), 'held'),
   'GPS on the order in your car was stuck on one spot, so its end cannot be '
   + 'checked');
eq('a held order on a one-leg card has no yardstick yet for its end',
   MV.againstCard(card({ hasTotal: false }), SQUARE, HELD_END, 'X', 'held'),
   'the order in your car is a kind of card with no yardstick yet for its end');
eq('...nor on an Early look card',
   MV.againstCard(card({ earlyLook: true }), SQUARE, HELD_END, 'X', 'held'),
   'the order in your car was an Early look card — no yardstick yet for its end');
// judge() and the disc share one rule and one slack, so they cannot drift.
// This asserted MV.SLACK_MI === 0.5, which says nothing about judge(): with
// judge's edge moved to 0.7 every check here still passed. So judge() is put
// at the disc's own edge, both sides, on the same 9.4 mi figure.
function judgedAt(pin) {
  return MV.judge([{ pickup: 'a', dropoff: 'b', miles: 9.4, whole: true }],
                  { a: SQUARE, b: pin })[0].impossible;
}
eq('judge() and the card\'s disc share the half mile: both pass just inside',
   JSON.stringify([judgedAt(EDGE_IN), MV.cardRefuses(card(), SQUARE, EDGE_IN)]),
   '[false,null]');
eq('...and both refuse just past it',
   JSON.stringify([judgedAt(EDGE_OUT), !!MV.cardRefuses(card(), SQUARE, EDGE_OUT)]),
   '[true,true]');
// cardRefuses is the fact live.html colours the pin by and words the line
// from: a figure withheld is not a pin refused, so a card with no yardstick
// refuses nothing, however far the pin.
eq('a card that is no yardstick refuses no pin, however far',
   MV.cardRefuses(card({ earlyLook: true }), SQUARE, WRONG_BRANCH), null);
eq('...nor does a card with no fix to measure from',
   MV.cardRefuses(card(), null, WRONG_BRANCH), null);
eq('the wrong branch is refused with the figures the line states',
   JSON.stringify(MV.cardRefuses(card({ milesCorrected: true }), SQUARE,
                                 WRONG_BRANCH),
                  function (k, v) { return k === 'crow' ? v.toFixed(1) : v; }),
   '{"crow":"21.8","miles":9.4,"corrected":true}');

/* ---- the box drawn around where the car was ------------------------------
 *
 * Nominatim wants <left>,<top>,<right>,<bottom> — longitude first, and the
 * top is the HIGHER latitude. Getting that order wrong does not fail: it
 * sends a box that is inside out, and every lookup inside it comes back
 * empty, which reads exactly like a week of bad OCR. */
var box = MV.boxAround({ lat: 33.94, lon: -44.58 }).split(',').map(Number);
ok_('the box is longitude first, and the left is west of the right',
    box[0] < box[2]);
ok_('...and the top is north of the bottom', box[1] > box[3]);
/* Bounded at BOTH ends. The padding means this is no longer exactly sixty, so
   the check became "at least sixty" — and a bound that can only fail downward
   stops being a bound at all: a box a hundred times too wide, which searches
   half a continent and is the thing BOX_MILES exists to prevent, would pass it.
   The ceiling is the padding's own worst case, half a step of latitude, so it
   fails the moment the box grows for any reason other than the one intended. */
var halfLat = (box[1] - box[3]) * 69 / 2;
ok_('...sixty miles of latitude at least', halfLat >= 60);
ok_('...and not appreciably more than that (' + halfLat.toFixed(1) + ' mi)',
    halfLat <= 60 + (MV.ANCHOR_STEP / 2) * 69 + 0.5);
ok_('...and wider than that in longitude, at this latitude',
    (box[2] - box[0]) > (box[1] - box[3]));
eq('no anchor, no box', MV.boxAround(null), null);

/* ---- the same place, asked the same question --------------------------
 *
 * The anchor is a median over whichever rows are loaded, so it moves when a
 * card is added or the day range is changed. The box is part of the cache
 * key, so an anchor that moves is a place asked again — and the places it
 * costs are the ones you go back to.
 *
 * Snapped, an anchor moving within a cell asks the same question. These
 * three points are within a few hundred feet of each other, which is the
 * spread one more card of the same shop actually produces. */
var NEARBY = [{ lat: 34.0300, lon: -44.6000 },
              { lat: 34.0330, lon: -44.6012 },
              { lat: 34.0290, lon: -44.5980 }];
var keys = NEARBY.map(function (at) { return MV.boxAround(at); });
eq('an anchor that drifts a few hundred feet asks the same question',
   keys.filter(function (k) { return k !== keys[0]; }).length, 0);
// ...and not by making every question the same one. A place in the next
// metro is still a different question, or the box has stopped meaning
// anything.
no_('...while somewhere genuinely else is still a different one',
    MV.boxAround({ lat: 33.7490, lon: -44.3880 }) === keys[0]);

/* What the padding is for. Snapping moves the centre by up to half a step,
 * so without padding the snapped box would sit off to one side of the box
 * that was wanted and a place out the other side would fall outside it —
 * a narrower search that quietly misses the long deliveries, which is the
 * one direction BOX_MILES exists to prevent. The box must therefore
 * CONTAIN every point the true box would have. */
var worst = { lat: 34.0000 + MV.ANCHOR_STEP / 2, lon: -44.5000 + MV.ANCHOR_STEP / 2 };
var wb = MV.boxAround(worst).split(',').map(Number);
var reach = [[MV.BOX_MILES / 69, 0], [-MV.BOX_MILES / 69, 0],
             [0, MV.BOX_MILES / (69 * Math.cos(worst.lat * Math.PI / 180))],
             [0, -MV.BOX_MILES / (69 * Math.cos(worst.lat * Math.PI / 180))]];
ok_('...and still reaches sixty miles every way from where the car was',
    reach.every(function (d) {
      var la = worst.lat + d[0], lo = worst.lon + d[1];
      return lo >= wb[0] && lo <= wb[2] && la <= wb[1] && la >= wb[3];
    }));
// The cosine guard. Without the floor, a driver at the pole gets a division by
// something near zero and a box spanning the planet — which is not a box at
// all, and quietly turns the whole feature off while looking like it works.
var polar = MV.boxAround({ lat: 89.9, lon: 0 }).split(',').map(Number);
ok_('a box near the pole stays a box', isFinite(polar[0]) && polar[2] - polar[0] < 360);

/* ---- which place gets searched near where the car actually was ----------- */
var ROWS = [
  { pickup: 'Chipotle', dropoff: 'Toval Ct', lat: 33.90, lon: -44.50, gpsOk: true },
  { pickup: 'Chipotle', dropoff: 'Manchester Ln', lat: 33.92, lon: -44.52, gpsOk: true },
  // A fix rpi/gps.py's gate refused, far off: it must not pull the anchor.
  { pickup: 'Chipotle', dropoff: 'Kestrel Ct', lat: 34.80, lon: -45.40, gpsOk: false,
    gpsWhy: 'rough' },
  // The same shop, from a row that never knew where it was — every row the rig
  // wrote before it had a GPS, and every row whose fix had gone stale.
  { pickup: 'Chipotle', dropoff: 'Holmford Ct' },
  { pickup: 'Panda Express', dropoff: 'Farmington Dr' }
];
var anchor = MV.anchorFor(ROWS, 'Chipotle');
eq('a place named by rows that knew where they were gets an anchor',
   anchor.lat, 33.91);
eq('...at the middle of those rows and not of the whole range', anchor.lon, -44.51);
// A place whose OWN rows are silent gets nothing. The middle of the whole
// range was tried as a fallback and is deliberately not used: on a journal
// where only the last week carries positions it would box a place from eight
// months and two cities ago to last week's metro and refuse it.
eq('a place whose own rows are silent gets no anchor',
   MV.anchorFor(ROWS, 'Panda Express'), null);
eq('...and a place nothing names gets none either',
   MV.anchorFor(ROWS, 'Nowhere'), null);

/* ---- the town to search near, when nothing can be boxed ----------------
 *
 * On the owner's own week not one of 1,166 rows carried a position, so
 * `anchorFor` answered null for every place and every lookup went out as a
 * bare string to a world-wide geocoder. Half of this driver's distinct places
 * have no comma in them at all — "McDonald's", "Burger King", "Papa Johns
 * Pizza" — and handed one of those a geocoder returns a real one, confidently,
 * four thousand miles away. That is where the map's "nowhere near the rest"
 * list comes from.
 *
 * The cards already carry the answer, so this reads it back rather than
 * guessing at geography. */
var TOWNS = [
  { pickup: 'Chipotle (Tallett Pkwy), Harrowen', dropoff: 'Oak Ln, Harrowen' },
  { pickup: 'Zaxbys, Tellmoor', dropoff: 'Ring Rd NW, Harrowen' },
  { pickup: 'McDonalds', dropoff: 'Vosk Pkwy, Harrowen' },
  { pickup: 'Wendys', dropoff: 'Tallett Pkwy, Tellmoor' }
];
eq('the town the cards keep naming is what a bare name is searched near',
   MV.localityOf(TOWNS, ADV.area), 'Harrowen');
// Counted over DISTINCT place strings, not over offers: one restaurant the
// driver is sent to forty times must not decide where the window is searched.
var REPEATED = [
  { pickup: 'Chipotle, Tellmoor' }, { pickup: 'Chipotle, Tellmoor' },
  { pickup: 'Chipotle, Tellmoor' }, { pickup: 'Chipotle, Tellmoor' },
  { pickup: 'A St, Harrowen' }, { pickup: 'B St, Harrowen' }
];
eq('...counted once per distinct place, not once per offer',
   MV.localityOf(REPEATED, ADV.area), 'Harrowen');
// OCR wreckage is not a town. "ies, LAS" is one of the strings that really did
// produce a stray pin, and a hint taken off it would send the whole window to
// Nevada.
eq('a shouted OCR fragment is not taken for a town',
   MV.localityOf([{ pickup: 'ies, LAS' }, { dropoff: 'x, LAS' }], ADV.area), null);
eq('...nor is a number', MV.localityOf([{ pickup: 'Store, 414' }], ADV.area), null);
// A suite number reads as a town to anything that only asks "does it have a
// lowercase letter in it". The driver's own cards carry plenty — "ALDI (860
// Vosk Pl Blvd NW Ste 400)" — and a window searched near "Ste 400" is a window
// searched nowhere.
eq('a suite number is not a town',
   MV.localityOf([{ pickup: 'ALDI, Ste 400' }, { dropoff: 'x, Ste 400' }], ADV.area), null);
eq('...nor is a tail that starts small',
   MV.localityOf([{ pickup: 'x, total House' }, { dropoff: 'y, total House' }], ADV.area), null);
// ...and a real town still wins against a cardful of those, rather than the
// guard quietly rejecting everything.
eq('...while a real town among them still wins',
   MV.localityOf([{ pickup: 'ALDI, Ste 400' }, { dropoff: 'y, Pyrnel' }], ADV.area), 'Pyrnel');
// Nothing to go on is answered as nothing, so the page leaves the box empty
// and says so rather than inventing a metro.
eq('places with no town in them give no hint',
   MV.localityOf([{ pickup: 'McDonalds' }, { dropoff: 'Wendys' }], ADV.area), null);
eq('...and no offers at all give none', MV.localityOf([], ADV.area), null);
eq('...and neither does nothing', MV.localityOf(null, ADV.area), null);

/* ---- a pin that cannot be in this shift --------------------------------- */
var FOUND = {
  'Chipotle': { lat: 33.90, lon: -44.50 },
  'Toval Ct': { lat: 33.95, lon: -44.61 },
  'Manchester Ln': { lat: 33.88, lon: -44.44 },
  // "Daffodll Ln" resolved to a real Daffodil Lane, four states away.
  'Daffodll Ln': { lat: 41.88, lon: -87.63 }
};
var strays = MV.straysAmong(FOUND);
eq('exactly one pin is called a stray', Object.keys(strays).length, 1);
ok_('...and it is the one in another state', strays['Daffodll Ln'] > 500);
// The threshold is deliberately generous: a long ride is forty miles and
// nothing under seventy-five is refused, so what this catches is another
// state rather than a longer trip than usual.
var LONG = { a: { lat: 33.9, lon: -44.5 }, b: { lat: 33.9, lon: -44.4 },
             c: { lat: 34.5, lon: -44.5 } };   // 41 miles out
eq('a forty-mile job is not a stray', Object.keys(MV.straysAmong(LONG)).length, 0);
// A place that could not be found at all is not a stray — it is a different
// failure with a different list, and folding the two together would report
// "the geocoder got it wrong" over "the card never said".
eq('a place with no answer is not a stray',
   Object.keys(MV.straysAmong({ a: { lat: 33.9, lon: -44.5 }, b: null })).length, 0);
eq('nothing found, nothing stray', Object.keys(MV.straysAmong({})).length, 0);

/* ---- the same accusation, against a point that was measured ---------------
 *
 * straysAmong votes among the pins and needs a shift's worth to vote with. The
 * panel's map has two or three places, where the middle IS the midpoint of the
 * pair being judged — so it had no stray test at all, and a misread street
 * answered two states away was drawn, framed, and used as one end of the "out
 * of your way" figure. farFrom asks a different question: how far is this pin
 * from where the car actually WAS, which is measured rather than looked up. */
var CAR = { lat: 33.90, lon: -44.50 };
var FAR = MV.farFrom(CAR, FOUND);
eq('only the pin in another state is called wrong', Object.keys(FAR).length, 1);
ok_('...and it is named, with how far out it is', FAR['Daffodll Ln'] > 500);
// The case straysAmong cannot do at all, and it fails in the worse of the two
// possible ways. With two places its median is their midpoint, so BOTH come out
// equally far and both are accused — the good pin condemned alongside the bad
// one, on a pane that has exactly this many places.
var PAIR = { 'Chipotle': FOUND['Chipotle'], 'Daffodll Ln': FOUND['Daffodll Ln'] };
eq('the vote accuses both ends of a pair when one is wrong',
   Object.keys(MV.straysAmong(PAIR)).length, 2);
eq('...where the measured anchor accuses only the one that is',
   Object.keys(MV.farFrom(CAR, PAIR)).length, 1);
ok_('...and names it', !!MV.farFrom(CAR, PAIR)['Daffodll Ln']);
// A long job is not a bad lookup. The threshold is the same generous one the
// shift map uses, so what this catches is another state and not another county.
eq('a forty-mile job is not called wrong',
   Object.keys(MV.farFrom(CAR, { a: { lat: 34.5, lon: -44.5 } })).length, 0);
// No anchor, no accusation. A rig whose rows carry no position knows nothing
// new about these places, and guessing on thinner evidence is how a right pin
// gets called wrong.
eq('with no position the page accuses nothing',
   Object.keys(MV.farFrom(null, FOUND)).length, 0);
eq('...and a place with no answer is not accused either',
   Object.keys(MV.farFrom(CAR, { a: null })).length, 0);

/* ---- judging a job once both ends are placed -----------------------------
 *
 * The `impossible` test is the one place in this project where a geocoded
 * number meets a number off the card, and the DIRECTION of the conclusion is
 * the whole of why it is allowed. A straight line cannot beat the road, so a
 * straight line longer than the card's own total distance means a PIN is
 * wrong — never the card, never the rate, never the verdict the driver saw. */
var judged = MV.judge(
  [{ pickup: 'Chipotle', dropoff: 'Toval Ct', miles: 12 },
   { pickup: 'Chipotle', dropoff: 'Daffodll Ln', miles: 12 },
   { pickup: 'Chipotle', dropoff: null, miles: 4 },
   { pickup: 'Nowhere At All', dropoff: 'Toval Ct', miles: 9 }],
  FOUND, strays);
no_('a job whose straight line fits inside the card is believed',
    judged[0].impossible);
ok_('...and one whose straight line beats the card is not', judged[1].impossible);
// Which END is in another state is the whole of what a driver needs to judge
// it, so it is kept per end rather than as one flag on the job.
eq('the stray end is named', judged[1].toStray > 500, true);
eq('...and the good end is not', judged[1].fromStray, null);
eq('a job with only one end has no line to measure', judged[2].crow, null);
no_('...and cannot be impossible', judged[2].impossible);
eq('an end the geocoder never found leaves the job unplaced', judged[3].from, null);
// A card that never stated a distance cannot contradict anything, and must not
// be marked wrong for it — that would make "the OCR missed the miles" look
// identical to "the pin is in Illinois".
var noMiles = MV.judge([{ pickup: 'Chipotle', dropoff: 'Daffodll Ln' }], FOUND, {});
no_('a card with no stated distance is never called impossible',
    noMiles[0].impossible);

/* ---- ...and only against a distance the rig itself stands behind ----------
 *
 * The accusation is made of two claims and the argument above carries only
 * one. A straight line cannot beat the ROAD — but where the reading holds a
 * fraction of the journey, the straight line beat a number that was never the
 * road, and the inequality comes out true while meaning nothing. The pins are
 * then blamed for a shortfall the READER produced, in the words "This cannot
 * be right", on the page whose whole job is to say whether the rig is right.
 *
 * Chipotle to Toval Ct is about 7.2 miles here, so a card carrying 3 is
 * accused by the old rule whatever else the row says. */
var SHORT = { pickup: 'Chipotle', dropoff: 'Toval Ct', miles: 3 };
var yard = MV.judge(
  [SHORT,
   // The shape that manufactures this: a leg lost its distance, so the sum is
   // a fraction of the journey and the reader said so by not calling it whole.
   // offer_parser.legs_short_a_distance measured one at 1.1 miles of a card
   // that printed 8.4.
   Object.assign({}, SHORT, { whole: false }),
   // ...and a row the reader would not vouch for at all.
   Object.assign({}, SHORT, { suspect: true }),
   // A row written before `whole` existed carries no such key, and those were
   // only ever written when whole. Same convention as advice.js's trustworthy;
   // without it this change would silently stop checking the older half of the
   // journal.
   Object.assign({}, SHORT, { whole: undefined })],
  FOUND, {});
ok_('a whole reading whose line beats its card is still accused',
    yard[0].impossible);
no_('...but a reading that stopped part-way through the journey is not',
    yard[1].impossible);
ok_('...it is marked unjudged instead, so the pair does not just vanish',
    yard[1].unjudged);
no_('...and a reading the rig called suspect is not accused either',
    yard[2].impossible);
ok_('...and is marked unjudged too', yard[2].unjudged);
ok_('a row too old to carry `whole` is judged, not quietly excused',
    yard[3].impossible);
// The two are exclusive by construction, and a surface that printed both would
// be accusing a pair in the same breath as saying it cannot be checked.
no_('an accused pair is never also unjudged', yard[0].unjudged);
/* ...and the flag the reader raises for the DISTANCE itself, which neither of
   the other two covers. rpi/test_journal.py asserts as a property that every
   route to `milesUncertain` also trips `suspect` or `whole === false` — true
   of the rig, and journal-client.js writes both of those as literals while
   reporting `milesUncertain` honestly off rate(). So this is the shape a card
   read by the PHONE's scanner arrives in: put the corpus's own damaged card
   `$16.05 3 min (1.1 mi) away 20 min (7.3 m1) trip` through the real
   journal-client and the row is 1.1 miles of an 8.4-mile job — the approach
   leg alone — flagged, whole and not suspect. Any two pins more than 1.6
   miles apart are then accused, which is every pair on a real card. */
var PHONE = Object.assign({}, SHORT,
                          { milesUncertain: true, whole: true, suspect: false });
var phoned = MV.judge([PHONE], FOUND, {})[0];
no_('a distance the reader would not trust cannot accuse a pin either',
    phoned.impossible);
ok_('...it is marked unjudged like the other two', phoned.unjudged);
ok_('...and named as the distance rather than the reading (' 
    + MV.unchecked(phoned) + ')',
    MV.unchecked(phoned).indexOf('would not trust') !== -1);
// Two pins and no figure at all is the older, separate case above: there is
// nothing to be unjudged ABOUT, and saying so would put a line on the majority
// of this driver's cards for a distance they never printed.
no_('a card that stated no distance is not reported as unchecked',
    noMiles[0].unjudged);
// One end placed is not a pair. Nothing is drawn between them, so there is no
// comparison to withhold and no sentence to write about withholding it.
no_('a job with one end is neither accused nor unjudged',
    judged[2].impossible || judged[2].unjudged);

/* ---- and what the figure beside the line actually is ---------------------
 *
 * check_distance divides a distance by ten to put back a decimal the read
 * lost: "9.5 mi" read as 95, a speed no car makes, repaired. rate() is right
 * to use the repair — but all three surfaces printed it as "card said 9.5 mi
 * total", and the card said 95. On the owner's week that is 328 of 1,166
 * offers, and 262 of the 579 that name both ends, so nearly half the lines
 * this page can draw attributed the rig's arithmetic to the screen. A driver
 * who goes back to the card to settle which pin is wrong finds 95 and
 * concludes the page is broken. */
var said = MV.judge(
  [{ pickup: 'Chipotle', dropoff: 'Toval Ct', miles: 9.5 },
   { pickup: 'Chipotle', dropoff: 'Toval Ct', miles: 9.5, milesCorrected: true }],
  FOUND, {});
eq('a figure off the card is reported as the card’s', MV.statedBy(said[0]),
   'card said 9.5 mi total');
no_('...and carries no correction', said[0].corrected);
ok_('a figure the rig repaired says so', said[1].corrected);
ok_('...in the words that do not put it in the card’s mouth ('
    + MV.statedBy(said[1]) + ')',
    MV.statedBy(said[1]).indexOf('card said') === -1);
ok_('...naming what was done to it',
    MV.statedBy(said[1]).indexOf('decimal') !== -1);
ok_('...and still giving the figure the line is measured against',
    MV.statedBy(said[1]).indexOf('9.5') !== -1);
// ...but NOT claiming this figure is the repaired one. rpi/accumulate.py ORs
// milesCorrected across the window and calls it advisory in as many words, so
// the flag means "some frame of this card needed a decimal put back", not
// "the card printed ten times this". A sentence that says otherwise sends a
// driver to the screen looking for a number that is not on it.
ok_('...without claiming the card printed ten times it ('
    + MV.statedBy(said[1]) + ')',
    MV.statedBy(said[1]).indexOf('put back') === -1
    || MV.statedBy(said[1]).indexOf('had to be put back') !== -1);
ok_('...and sending the driver to the screen rather than asserting the repair',
    MV.statedBy(said[1]).indexOf('check it against the screen') !== -1);
eq('a card with no distance has nothing to attribute',
   MV.statedBy(noMiles[0]), '');
// The two reasons a pair goes unchecked are different facts about the rig and
// a driver deciding whether to go and look at the crop needs the right one.
ok_('an unfinished reading says it is unfinished (' + MV.unchecked(yard[1]) + ')',
    MV.unchecked(yard[1]).indexOf('only part of this card was read') === 0);
ok_('...a suspect one says that instead',
    MV.unchecked(yard[2]).indexOf('suspect') !== -1);
ok_('...and both name the figure they are declining to use',
    MV.unchecked(yard[1]).indexOf('3 mi') !== -1
    && MV.unchecked(yard[2]).indexOf('3 mi') !== -1);
eq('a pair that WAS checked gets no such sentence', MV.unchecked(yard[0]), '');

/* ---- one pin per place, not one per offer -------------------------------
 *
 * Every job at the same shop resolves to the same coordinate. Keyed on the
 * place as the CARD wrote it rather than on the coordinate: two spellings the
 * geocoder happened to agree on are two things the rig read, and this page
 * exists to check what the rig read. */
var pins = MV.byPlace(MV.judge(
  [{ pickup: 'Chipotle', dropoff: 'Toval Ct' },
   { pickup: 'Chipotle', dropoff: 'Manchester Ln' },
   { pickup: 'Chipotle', dropoff: 'Toval Ct' }], FOUND, {}));
eq('three jobs at one shop make one pin', pins.length, 3);
eq('...carrying the count', pins[0].jobs.length, 3);
eq('...and named as the card named it', pins[0].name, 'Chipotle');
/* ...and what became of the offers at that pin.
   `jobs` counts OFFERS, and most offers are turned down: a pin reading 12 on a
   shop the driver took two jobs from said they had worked there twelve times,
   in the largest glyph on the page. `accepted` is a tri-state and folding it to
   a boolean tells a different lie — a range where nothing was ever ticked would
   report "0 taken" of twelve, which reads as twelve refusals. */
var TALLY = MV.byPlace(MV.judge(
  [{ pickup: 'Chipotle', dropoff: 'Toval Ct', accepted: true },
   { pickup: 'Chipotle', dropoff: 'Manchester Ln', accepted: false },
   { pickup: 'Chipotle', dropoff: 'Toval Ct' }], FOUND, {}))[0];
eq('a pin counts every offer at the place', TALLY.jobs.length, 3);
eq('...the ones that were taken', TALLY.took, 1);
eq('...the ones that were passed on', TALLY.passed, 1);
// The state that matters most, because it is the commonest: a card nobody ever
// ticked either way. Counted as a refusal it would make a driver who does not
// use the tick look like one who turns everything down.
eq('...and the ones nobody marked, kept apart from both', TALLY.unmarked, 1);
eq('a range where nothing was ticked reports none taken and none refused',
   JSON.stringify([TALLY.took, TALLY.passed].length && MV.byPlace(MV.judge(
     [{ pickup: 'Chipotle', dropoff: 'Toval Ct' }], FOUND, {}))[0])
     .indexOf('"took":0,"passed":0,"unmarked":1') !== -1, true);

eq('a place used as both ends is one pin with both roles',
   MV.byPlace(MV.judge([{ pickup: 'Chipotle', dropoff: 'Toval Ct' },
                        { pickup: 'Toval Ct', dropoff: 'Chipotle' }], FOUND, {}))
     .filter(function (p) { return p.roles.pickup && p.roles.dropoff; }).length, 2);

/* ---- the shift in the order it happened ----------------------------------
 *
 * The miles between two jobs are the ones nobody pays for, and they are what
 * decides whether a stack was worth taking. The danger in drawing them is that
 * a journal is mostly offers that were DECLINED: join those in time order and
 * the map shows a route through places the car never went, which looks like
 * evidence and is fiction. So the gate is `accepted`, and it is checked first
 * because everything else here is only worth having if that holds. */
var HOUR = 3600000;
var T0 = 1700000000000;
var SHIFT = MV.chain(MV.judge([
  // Deliberately out of time order in the list: the journal is folded per
  // offer and nothing promises these arrive sorted.
  { pickup: 'Manchester Ln', dropoff: 'Chipotle', at: T0 + HOUR,
    accepted: true, minutes: 20 },
  { pickup: 'Chipotle', dropoff: 'Toval Ct', at: T0, accepted: true, minutes: 20 },
  // Turned down. It sits between the two in neither time nor space, and it
  // must not appear in the chain at all.
  { pickup: 'Chipotle', dropoff: 'Manchester Ln', at: T0 + HOUR / 2, minutes: 20 }
], FOUND, strays));
eq('only the jobs that were ticked count as taken', SHIFT.taken, 2);
eq('...and two of them make one hop', SHIFT.hops.length, 1);
// The hop is the EMPTY run: out of where the last job ended, into where the
// next one began. Drawing pickup-to-pickup or dropoff-to-dropoff would be a
// line the car never drove.
eq('the hop leaves from where the first job ended', SHIFT.hops[0].fromName, 'Toval Ct');
eq('...and arrives where the next one began', SHIFT.hops[0].toName, 'Manchester Ln');
// The COORDINATE as well as the name, because the two are worked out from the
// same end separately. A line drawn between the right pair of points under the
// wrong pair of names, or the reverse, is a popup that lies about a line that
// is fine — and either half on its own cannot catch that.
eq('...from the coordinate that end resolved to',
   SHIFT.hops[0].from.lat, FOUND['Toval Ct'].lat);
eq('...to the coordinate the next one resolved to',
   SHIFT.hops[0].to.lon, FOUND['Manchester Ln'].lon);
ok_('...having sorted them by time and not by list order',
    SHIFT.hops[0].a.offer.at < SHIFT.hops[0].b.offer.at);
ok_('...and it has straight-line miles on it', SHIFT.hops[0].miles > 0);
no_('an hour apart on a twenty-minute job is not a stack', SHIFT.hops[0].stacked);

// A second offer that came up before the first was due to finish is a stack,
// and the line between them is then NOT an empty run — the popup says so, and
// it can only say so if this flag is right.
var STACK = MV.chain(MV.judge([
  { pickup: 'Chipotle', dropoff: 'Toval Ct', at: T0, accepted: true, minutes: 30 },
  { pickup: 'Manchester Ln', dropoff: 'Chipotle', at: T0 + 6 * 60000,
    accepted: true, minutes: 30 }
], FOUND, {}));
ok_('an offer six minutes into a thirty-minute job is a stack', STACK.hops[0].stacked);
// A card that never stated a duration cannot say whether the next offer
// interrupted it — and `false` would read on the map exactly like "we checked,
// and it did not". Null is the third answer and the difference matters: these
// two offers are a minute apart, which under any stated duration at all would
// have come back true.
eq('a job with no stated minutes cannot say whether the next one stacked',
   MV.chain(MV.judge([
     { pickup: 'Chipotle', dropoff: 'Toval Ct', at: T0, accepted: true },
     { pickup: 'Manchester Ln', dropoff: 'Chipotle', at: T0 + 60000, accepted: true }
   ], FOUND, {})).hops[0].stacked, null);
eq('...where a card that did state one answers yes or no',
   MV.chain(MV.judge([
     { pickup: 'Chipotle', dropoff: 'Toval Ct', at: T0, accepted: true, minutes: 20 },
     { pickup: 'Manchester Ln', dropoff: 'Chipotle', at: T0 + HOUR, accepted: true }
   ], FOUND, {})).hops[0].stacked, false);

/* A pin in another state is a bad lookup, not a place. Chaining to one would
   drag the evening's route out to Illinois and back, and the empty miles the
   page quotes would be wrong by the width of four states. The job still
   belongs in the chain — it was taken — so the usable end stands in. */
var STRAYEND = MV.chain(MV.judge([
  { pickup: 'Chipotle', dropoff: 'Daffodll Ln', at: T0, accepted: true },
  { pickup: 'Manchester Ln', dropoff: 'Toval Ct', at: T0 + HOUR, accepted: true }
], FOUND, strays));
eq('a job whose dropoff landed in another state still joins the chain',
   STRAYEND.hops.length, 1);
eq('...leaving from the end that is not a stray', STRAYEND.hops[0].fromName, 'Chipotle');
ok_('...and the miles are a real shift, not four states',
    STRAYEND.hops[0].miles < 75);
// And the same on the way IN, which is a separate line of code reading a
// separate field: a stray PICKUP must not be what the chain arrives at either.
var STRAYSTART = MV.chain(MV.judge([
  { pickup: 'Manchester Ln', dropoff: 'Chipotle', at: T0, accepted: true },
  { pickup: 'Daffodll Ln', dropoff: 'Toval Ct', at: T0 + HOUR, accepted: true }
], FOUND, strays));
eq('a job whose pickup landed in another state still joins the chain',
   STRAYSTART.hops.length, 1);
eq('...arriving at the end that is not a stray', STRAYSTART.hops[0].toName, 'Toval Ct');
ok_('...and the miles are a real shift, not four states',
    STRAYSTART.hops[0].miles < 75);

/* A taken job with nothing placeable does not break the chain and does not
   vanish from it either. It is stepped over, and the hop it fell inside
   carries the count — drawing across a gap without saying it is a gap is the
   same lie the rest of this page exists to refuse. */
var GAP = MV.chain(MV.judge([
  { pickup: 'Chipotle', dropoff: 'Toval Ct', at: T0, accepted: true },
  { pickup: 'Nowhere At All', dropoff: 'Nor Here', at: T0 + HOUR, accepted: true },
  { pickup: 'Manchester Ln', dropoff: 'Chipotle', at: T0 + 2 * HOUR, accepted: true }
], FOUND, strays));
eq('a job that could not be placed does not break the chain', GAP.hops.length, 1);
eq('...and the hop says a job is unaccounted for inside it', GAP.hops[0].skipped, 1);
eq('...and it is still counted as taken', GAP.taken, 3);
eq('...and named as having no pin', GAP.unplaced, 1);
// The count belongs to the hop it fell inside and to no other. Carried
// forward, every later hop in the shift would claim a job went missing inside
// it too, and a driver checking the one real gap would find four.
var GAPTHEN = MV.chain(MV.judge([
  { pickup: 'Chipotle', dropoff: 'Toval Ct', at: T0, accepted: true },
  { pickup: 'Nowhere At All', dropoff: 'Nor Here', at: T0 + HOUR, accepted: true },
  { pickup: 'Manchester Ln', dropoff: 'Chipotle', at: T0 + 2 * HOUR, accepted: true },
  { pickup: 'Toval Ct', dropoff: 'Manchester Ln', at: T0 + 3 * HOUR, accepted: true }
], FOUND, strays));
eq('the gap is reported once', GAPTHEN.hops[0].skipped, 1);
eq('...and the hop after it is clean', GAPTHEN.hops[1].skipped, 0);
// Counted over the whole list rather than off the running total, which resets
// at every hop — so an unplaceable job that came LAST would otherwise be
// dropped from the reckoning silently.
eq('a taken job with no pin at the end of the shift is still counted',
   MV.chain(MV.judge([
     { pickup: 'Chipotle', dropoff: 'Toval Ct', at: T0, accepted: true },
     { pickup: 'Manchester Ln', dropoff: 'Chipotle', at: T0 + HOUR, accepted: true },
     { pickup: 'Nowhere At All', dropoff: 'Nor Here', at: T0 + 2 * HOUR, accepted: true }
   ], FOUND, strays)).unplaced, 1);

// Without a timestamp there is no order to put it in, and putting it first or
// last would be inventing one.
eq('a taken job with no time cannot be placed in an order',
   MV.chain(MV.judge([{ pickup: 'Chipotle', dropoff: 'Toval Ct', accepted: true }],
                     FOUND, {})).taken, 0);

// The offers page calls this on every draw, before anybody has ticked
// anything. It must answer nothing rather than throw.
eq('an empty range has no hops', MV.chain([]).hops.length, 0);
eq('...and nothing taken', MV.chain([]).taken, 0);
eq('...and no argument at all is the same', MV.chain().hops.length, 0);
eq('a range with nothing ticked draws no chain',
   MV.chain(MV.judge([{ pickup: 'Chipotle', dropoff: 'Toval Ct', at: T0 }],
                     FOUND, {})).taken, 0);

/* ---- the rate limit, against a clock that costs nothing -------------------
 *
 * The reason this is worth a fake clock: the rule is one request a second, so
 * every real case costs a second, and the cases that have actually gone wrong
 * here are the ones nobody would pay seconds to check — a second walk starting
 * right after the first ended, and a cache hit in the middle of a walk. Both
 * of those shipped broken. */
function fakeGeo(answers, opts) {
  opts = opts || {};
  var clock = { t: 1000 };
  var sent = [];
  var geo = new MV.Geocoder({
    hint: opts.hint || function () { return ''; },
    store: opts.store || null,
    now: function () { return clock.t; },
    // Sleeping moves the clock and nothing else, so a whole week of lookups
    // runs in a millisecond and the gaps are still exactly what they would be.
    sleep: function (ms) { clock.t += ms; return Promise.resolve(); },
    fetch: function (url) {
      sent.push({ url: url, at: clock.t });
      // Time passes during a request too, or a stub would make every gap look
      // like exactly the sleep and hide a limiter that measures the wrong end.
      clock.t += 40;
      var q = decodeURIComponent((/[?&]q=([^&]*)/.exec(url) || [])[1] || '');
      var hit = answers[q];
      return Promise.resolve({
        ok: true,
        json: function () {
          return Promise.resolve(hit ? [{ lat: hit.lat, lon: hit.lon,
                                          display_name: q, type: 'place' }] : []);
        }
      });
    }
  });
  return { geo: geo, sent: sent, clock: clock };
}

function gaps(sent) {
  return sent.slice(1).map(function (s, i) { return s.at - sent[i].at; });
}

/* ---- the NucBox: searching inside the card's disc, and the road -----------
 *
 * Against the REAL server.js, relaying to tests/fake-nucbox.js — the one fake
 * NucBox the three suites share, in the real install's answer shapes — so
 * what is checked is the page's half and the server's half together, through
 * real HTTP. Every point is invented round Harrowen Square (33.9526,
 * -44.5499) and the public places near it; distances from the Square,
 * measured with crowMiles: the fake's McDonald's are 2.10 mi (north), 5.49
 * (Hollowmere), 10.64 (Tellmoor) and 21.81 (Ivyhame); Gloamwood Parkway's two
 * pieces are 7.27 away and 0.275 apart; 1985 Vosk Parkway is 3.36; the two
 * Church Streets 0.39 (Harrowen) and 5.23 (Pyrnel). */
function startServer(env) {
  var cp = require('child_process'), path = require('path'), os = require('os');
  var fs = require('fs'), net = require('net');
  return new Promise(function (resolve, reject) {
    var probe = net.createServer().listen(0, '127.0.0.1', function () {
      var port = probe.address().port;
      probe.close(function () {
        var dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mvnbx-'));
        var proc = cp.spawn('node', [path.join(__dirname, '..', 'server.js')], {
          env: Object.assign({}, process.env, env, {
            PORT: String(port), HTTPS_PORT: '0', SCANNER: '0',
            JOURNAL: path.join(dir, 'journal.jsonl') }),
          stdio: 'ignore' });
        var base = 'http://127.0.0.1:' + port;
        var tries = 0;
        (function poll() {
          fetch(base + '/api/status').then(function () {
            resolve({ base: base, stop: function () { proc.kill(); } });
          }, function () {
            if (++tries > 100) { proc.kill(); reject(new Error('server never came up')); }
            else setTimeout(poll, 100);
          });
        }());
      });
    });
  });
}

// The street index of tests/fixtures/streets.osm, made by the real exporter
// from osmium's committed OPL into a directory of its own.
function streetIndex() {
  var path = require('path'), fs = require('fs'), os = require('os');
  var dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mvidx-'));
  var file = path.join(dir, 'streets.json');
  require('child_process').execFileSync('python3', [
    path.join(__dirname, '..', 'tools', 'street_index.py'),
    path.join(__dirname, 'fixtures', 'streets.osm'), file,
    '--opl', path.join(__dirname, 'fixtures', 'streets.opl'),
    '--bbox=-45.00,33.50,-43.95,34.40'], { stdio: 'ignore' });
  return { file: file, drop: function () { fs.rmSync(dir, { recursive: true, force: true }); } };
}

async function nucbox() {
  var FAKE = require('./fake-nucbox.js');
  var SQ = { lat: 33.9526, lon: -44.5499 };
  function card(o) {
    return Object.assign({ lat: SQ.lat, lon: SQ.lon, gpsAge: 0.6, gpsErr: 12, gpsMode: 3,
                           gpsOk: true, gpsWhy: null, miles: 9.4, hasTotal: true,
                           legs: 2, whole: true }, o || {});
  }
  function hitsOf(list) {
    return list.map(function (h) {
      // As server.js nbxHits sends them, `kind` and `called` included.
      return { lat: Number(h.lat), lon: Number(h.lon), name: h.display_name,
               kind: h.category, called: h.name };
    });
  }

  /* What is asked, by the shape of the string. */
  eq('a bracket that opens with a house number is asked as that street',
     JSON.stringify(MV.searchPlan("Jimmy John's (1985 Vosk Parkway NW)")),
     JSON.stringify({ kind: 'street', street: '1985 Vosk Parkway NW', door: true,
                      house: '1985' }));
  eq('...and one the card\'s edge cut off is still the street',
     MV.searchPlan("Culver's (1275 Hwy").street, '1275 Hwy');
  eq('"Street, Town" is the street, the town not kept at all',
     JSON.stringify(MV.searchPlan('Gloamwood Pkwy SE, Solvane Pverel')),
     JSON.stringify({ kind: 'street', street: 'Gloamwood Pkwy SE', door: false,
                      house: null }));
  eq('...and the Trip Planner\'s door line the same, a door with its number',
     JSON.stringify(MV.searchPlan('77 Birch Ln NW, Ruswold, GA 90675')),
     JSON.stringify({ kind: 'street', street: '77 Birch Ln NW', door: true,
                      house: '77' }));
  // 19 Oct: a planner pickup's town line lost; the disc bounds the search.
  eq('a door with no town is still asked as its street, door level',
     JSON.stringify(MV.searchPlan('840 Wren W. Larkspur Parkway')),
     JSON.stringify({ kind: 'street', street: '840 Wren W. Larkspur Parkway', door: true,
                      house: '840' }));
  eq('...and with a quadrant after its type',
     MV.searchPlan('1106 Tansy Commons Ln NW').street, '1106 Tansy Commons Ln NW');
  eq('...and with the reader\'s dots after its type, left off',
     MV.searchPlan('1106 Tansy Commons Ln..').street, '1106 Tansy Commons Ln');
  // 22 Oct: "790 <Name> Bivd NW" on an Early look card, no door found. The
  // reader's misreads of the type word are put back before it is asked.
  eq('the type word\'s misreads are put back: Bivd, Tri, PI and Or, before a quadrant or last',
     [MV.searchPlan('Fable Grill (790 Wren Place Bivd NW)').street,
      MV.searchPlan('12 Creek Crossing Tri, Tellmoor').street,
      MV.searchPlan('129 Wren PI, Ivyhame').street,
      MV.searchPlan('412 Brindle Or NW, Tellmoor').street].join(' | '),
     '790 Wren Place Blvd NW | 12 Creek Crossing Trl | 129 Wren Pl | 412 Brindle Dr NW');
  eq('...and Lr for Ln (the owner\'s batch of 23 Oct)',
     MV.searchPlan('1301 Brindle Lr, Marrowick').street, '1301 Brindle Ln');
  eq('...but never a word that is the street\'s name, or one not in the type\'s place',
     [MV.searchPlan('5 Or Rd, Harrowen').street, MV.searchPlan('12 Tri Oak Ct').street,
      MV.searchPlan('9 Or, Harrowen').street].join(' | '),
     '5 Or Rd | 12 Tri Oak Ct | 9 Or');
  eq('...but a number then a name with no street type stays a name',
     [MV.searchPlan('1000 Degrees Pizza').kind, MV.searchPlan('77 Ln').kind,
      MV.searchPlan('Birch Ln').kind].join(','), 'name,name,name');
  // Mutation catch-up (21 Oct): bareDoor's own two word rules.
  eq('...and a name of three words ending in a type but no house number stays a name, as does '
     + 'a number and a road number ("1200 41 Hwy": no name word)',
     [MV.searchPlan('Birch Hollow Ln').kind, MV.searchPlan('1200 41 Hwy').kind].join(','),
     'name,name');
  eq('cross streets are not asked of a search that answers one point a street',
     JSON.stringify(MV.searchPlan('Birch Ln & Kestrel Dr, Ruswold')),
     JSON.stringify({ kind: 'cross', a: 'Birch Ln', b: 'Kestrel Dr' }));
  // 63 of the week's 403 corner dropoffs came off the card with no comma, a
  // town or the OCR's litter run on after the second street: those go to
  // Nominatim as a name, as they always did, never to the street index
  // (README "Corners and streets").
  eq('a corner with no comma before its town is asked as a name, not as a corner',
     JSON.stringify(MV.searchPlan('Birch Ln & Kestrel Dr NE Ruswold')),
     JSON.stringify({ kind: 'name', q: 'Birch Ln & Kestrel Dr NE Ruswold' }));
  eq('...and three names, or an empty one, are not a corner',
     JSON.stringify([MV.searchPlan('Atami Grill & Sushi Elmwhit Dr & Mevora Chase, Pyrnel'),
                     MV.searchPlan(' & Mevora Chase, Pyrnel')]),
     JSON.stringify([{ kind: 'cross', a: null, b: null }, { kind: 'cross', a: null, b: null }]));
  eq('a merchant is asked by name, its "(Plaza)" dropped',
     JSON.stringify(MV.searchPlan("McDonald's (Harrowen Sq)")),
     JSON.stringify({ kind: 'name', q: "McDonald's" }));
  // The shape the rig held as the order in the car's end on shift — OCR
  // litter in front of the door — on a made-up street. Asked as written it
  // was a street called "ss be 4 1610 Pverel Blvd" with no door, which no
  // search holds, and the held end had no pin (see searchText).
  eq('litter before a door ("ss be 4 1610 <Street> Blvd, <Town>, GA <zip>") is not searched',
     JSON.stringify(MV.searchPlan('ss be 4 1610 Pverel Blvd, Kestrelton, GA 90744')),
     JSON.stringify({ kind: 'street', street: '1610 Pverel Blvd', door: true,
                      house: '1610' }));
  eq('...and the public map is asked the same words, by the same rule',
     new MV.Geocoder({ hint: function () { return ''; } })
       .queryFor('ss be 4 1610 Pverel Blvd, Kestrelton, GA 90744', '1,2,3,4'),
     '1610 Pverel Blvd, Kestrelton, GA 90744');
  eq('...while a street with a number in its NAME keeps it (capitalised, nothing in front)',
     JSON.stringify(['Hwy 63 Bypass, Marrowick', 'US 41, Harrowen', 'Old 88 Hwy, Tellmoor',
                     '1610 Pverel Blvd, Kestrelton'].map(MV.searchText)),
     JSON.stringify(['Hwy 63 Bypass, Marrowick', 'US 41, Harrowen', 'Old 88 Hwy, Tellmoor',
                     '1610 Pverel Blvd, Kestrelton']));
  /* A merchant's label for one branch (MV.storeName): its store number is
     no part of the name OSM holds, so the NucBox is asked the name. */
  eq('a merchant\'s store-number tail is not searched: "AtHome - 0020-Tellmoor" is asked '
     + 'as At Home, "Papa John\'s Store 181 4" and "...Store 3317" as Papa John\'s',
     JSON.stringify(['AtHome - 0020-Tellmoor', "Papa John's Store 181 4",
                     "Papa John's Store 3317", 'Papa Johns Store #414']
       .map(function (p) { return MV.searchPlan(p).q; })),
     JSON.stringify(['At Home', "Papa John's", "Papa John's", 'Papa Johns']));
  eq('...a two-letter word run into the next is split only with such a tail, never '
     + '"Mc", never a longer first word, and a name with no tail is asked as it reads',
     JSON.stringify(["McDonald's - 1234-Harrowen", 'PetSmart Store 12', 'AtHome',
                     'Waffle House', 'Shell - 24', 'Kroger (Merlah Square)']
       .map(function (p) { return MV.searchPlan(p).q; })),
     JSON.stringify(["McDonald's", 'PetSmart', 'AtHome', 'Waffle House', 'Shell', 'Kroger']));
  eq('...the NucBox\'s search only: the public map, which pins its one answer with no '
     + 'disc to choose by, is asked the label as read, and the label is kept',
     [new MV.Geocoder({ hint: function () { return ''; } })
        .queryFor('AtHome - 0020-Tellmoor', '1,2,3,4'),
      MV.searchText("Papa John's Store 181 4")].join(' | '),
     "AtHome - 0020-Tellmoor | Papa John's Store 181 4");

  /* The held order's pickups off its Trip Planner (made-up restaurant and
     street, the shape the driver's planner was read as on shift). */
  eq('a planner name loses the icon read as "oe " in front of it, for display',
     JSON.stringify(['oe Fable Crust Pizza - Kestrelton', 'Fable Grill', 'oe fable grill',
                     'oS Fable Grill', 'ab cd Fable'].map(MV.plannerName)),
     JSON.stringify(['Fable Crust Pizza - Kestrelton', 'Fable Grill', 'oe fable grill',
                     'oS Fable Grill', 'ab cd Fable']));
  eq('...and a customer\'s name its litter of marks and stray letters round it (the owner, '
     + '28-29 Oct; invented names), an initial kept, a name with no mark as it was',
     JSON.stringify(['i \u00a9 anise v. .', '7 \u00a9 JesusR. te', 'oe jonathan |.',
                     'y \u00a9 jonathan.', 'Pat Q.', '7 Leaves Cafe', '\u00a9 .'].map(MV.plannerName)),
     JSON.stringify(['anise v.', 'JesusR.', 'jonathan', 'jonathan.', 'Pat Q.', '7 Leaves Cafe',
                     '\u00a9 .']));
  eq('...and one lowercase letter after a capitalised name (the owner\'s planner, 12 Nov; '
     + 'invented names), not after a customer\'s lowercase one nor a capital initial',
     JSON.stringify(['Fable Grill a', 'Fable Crust Pizza e', 'anise v', 'Pat Q', 'Fable Grill ab']
       .map(MV.plannerName)),
     JSON.stringify(['Fable Grill', 'Fable Crust Pizza', 'anise v', 'Pat Q', 'Fable Grill ab']));
  var HELD_STOPS = [
    { kind: 'pickup', name: 'oe Fable Crust Pizza', street: '4410 Fable W Lantern Parkway Northwest',
      city: 'Kestrelton', zip: '90744',
      line: '4410 Fable W Lantern Parkway Northwest, Kestrelton, GA 90744' },
    { kind: 'pickup', name: 'oe Fable Grill', street: '12 Fable St', city: null, zip: null,
      line: '12 Fable St' },
    { kind: 'pickup', name: 'Fable Wok', street: null, city: null, zip: null, line: null },
    { kind: 'dropoff', name: 'Pat Q.', street: '4821 Kestrel Dr', city: 'Kestrelton',
      line: '4821 Kestrel Dr, Kestrelton' }];
  eq('the held order\'s planner pickups with a street are its places to pin, in the '
     + 'planner\'s order, searched with their town when it read and alone when not; '
     + 'never a dropoff, never a name with no street',
     JSON.stringify(MV.heldPickups(HELD_STOPS)),
     JSON.stringify([{ q: '4410 Fable W Lantern Parkway Northwest, Kestrelton, GA 90744',
                       name: 'Fable Crust Pizza' },
                     { q: '12 Fable St,', name: 'Fable Grill' }]));
  eq('...and each is a door, searched by the one rule every place is — the street '
     + 'with no town too, never as a merchant\'s name',
     JSON.stringify(MV.heldPickups(HELD_STOPS).map(function (p) { return MV.searchPlan(p.q); })),
     JSON.stringify([{ kind: 'street', street: '4410 Fable W Lantern Parkway Northwest',
                       door: true, house: '4410' },
                     { kind: 'street', street: '12 Fable St', door: true, house: '12' }]));
  eq('the held order\'s run is the car, its pickups not yet visited, then its end — '
     + 'a pickup with no pin skipped, not a vertex at nowhere',
     JSON.stringify(MV.heldRun({ lat: 1, lon: 2 }, [{ lat: 3, lon: 4 }, null, { lat: 5, lon: 6 }],
                               { lat: 7, lon: 8 })),
     JSON.stringify([[1, 2], [3, 4], [5, 6], [7, 8]]));
  eq('...and nothing to draw with fewer than two points',
     JSON.stringify(MV.heldRun(null, [null], { lat: 7, lon: 8 })), '[]');

  /* The disc: the card's fix, its distance plus the half mile. */
  var d94 = MV.discFor(card());
  eq('a card with a fix and a yardstick is searched in its own distance plus '
     + 'the half mile', d94.miles, 9.9);
  eq('...a card with a fix and no yardstick in the sixty miles the public box '
     + 'stands for', JSON.stringify([MV.discFor(card({ legs: 1, hasTotal: false })).miles,
                                     MV.discFor(card({ legs: 1, hasTotal: false })).card]),
     JSON.stringify([60, null]));
  /* ...and an Uber ADD-ON's card (the owner's 26 Oct shift, order #5: "+0.4
     mi" onto #4, the same door, searched in 0.4 mi and the slack round the
     add-on's fix and 2.3 mi out). Its miles are the increment: no yardstick
     alone, and with the trip's disc for `base`, that disc's centre and its
     miles plus the increment. Synthetic coordinates. */
  var addOnCard = card({ miles: 0.4, addon: true, lat: SQ.lat + 0.03 });
  eq('an add-on\'s card is no yardstick by itself: its miles are what it adds',
     MV.cardYardstick(addOnCard).why, 'addon');
  eq('...so it refuses no pin, however far past its 0.4 mi',
     MV.cardRefuses(addOnCard, MV.cardFix(addOnCard).at, { lat: SQ.lat + 0.1, lon: SQ.lon }),
     null);
  var grown = MV.discFor(addOnCard, d94);
  eq('...and its disc, given the trip\'s, is the trip\'s centre with the trip\'s miles '
     + 'plus the increment, said as an add-on\'s',
     grown && [grown.at.lat, grown.at.lon, grown.miles.toFixed(2), grown.card.toFixed(2),
               grown.addOn].join('|'),
     [SQ.lat, SQ.lon, (9.9 + 0.4).toFixed(2), (9.4 + 0.4).toFixed(2), true].join('|'));
  eq('...a chain adds each increment: an add-on onto that add-on',
     MV.discFor(addOnCard, grown).card.toFixed(2), (9.4 + 0.8).toFixed(2));
  eq('...with no base, its own fix and no yardstick: the sixty miles',
     JSON.stringify([MV.discFor(addOnCard).miles, MV.discFor(addOnCard).card,
                     MV.discFor(addOnCard).at.lat === SQ.lat + 0.03]),
     JSON.stringify([60, null, true]));
  eq('...a base of no yardstick gives its sixty miles round the trip\'s centre',
     JSON.stringify((function (b) { return [b.miles, b.card, b.at.lat, b.addOn]; })(
       MV.discFor(addOnCard, MV.discFor(card({ legs: 1, hasTotal: false }))))),
     JSON.stringify([60, null, SQ.lat, true]));
  eq('...and a card that is no add-on ignores a base',
     MV.discFor(card(), MV.discFor(card({ miles: 20 }))).miles, 9.9);
  eq('...and the held order\'s words say why it has no yardstick',
     MV.againstCard(addOnCard, MV.cardFix(addOnCard).at, { lat: SQ.lat, lon: SQ.lon },
                    'Fable Grill', 'held'),
     'the order in your car is an add-on card — no yardstick yet for its end');
  /* ...and a card TAKEN WITH ANOTHER ORDER IN THE CAR (the owner's 29 Oct
     shift, order #6: not an add-on, no Early look, its 4.3 mi from the held
     order's door to its restaurant to its door, and its door 5.3 mi from the
     card's fix — outside the 4.8 mi disc, "not inside the card's reach").
     The server keeps where the held order ends on the hold (`after`, MV.endAnchor)
     and the card is searched in the fix's disc AND one of the card's miles
     and the slack round that end. Invented coordinates and names. */
  var heldEnd = { lat: SQ.lat + 0.04, lon: SQ.lon };            // 2.76 mi north
  var door6 = { lat: SQ.lat + 0.076, lon: SQ.lon };             // 5.25 mi north
  var c6 = card({ miles: 4.3 });
  var c6after = card({ miles: 4.3, after: [{ of: 'h5', lat: heldEnd.lat, lon: heldEnd.lon,
                                             widen: 0, from: 'pin' }] });
  var hits6 = [{ lat: door6.lat, lon: door6.lon, name: '77, Fable Lane, Kestrelton' }];
  var plan6 = MV.searchPlan('77 Fable Ln, Kestrelton');
  eq('a card taken with no order in the car: the door 5.25 mi out is outside its 4.8 mi',
     MV.pickInDisc(hits6, MV.discFor(c6), plan6).why, 'none');
  var d6 = MV.discFor(c6after);
  eq('...taken with one: its disc is the fix\'s and the reach from that order\'s end, '
     + 'the card\'s miles and the slack round it',
     JSON.stringify([d6.at.lat, d6.miles.toFixed(2), d6.card, d6.also.length,
                     d6.also[0].at.lat, d6.also[0].miles.toFixed(2)]),
     JSON.stringify([SQ.lat, '4.80', 4.3, 1, heldEnd.lat, '4.80']));
  eq('...and the door inside that reach is pinned',
     (MV.pickInDisc(hits6, d6, plan6).at || {}).lat, door6.lat);
  eq('...one outside both is still refused',
     MV.pickInDisc([{ lat: SQ.lat - 0.076, lon: SQ.lon, name: '77, Fable Lane, Kestrelton' }],
                   d6, plan6).why, 'none');
  eq('...the box asked holds both parts',
     Number(MV.discBox(d6).split(',')[1]) >= heldEnd.lat + 4.8 / 69, true);
  eq('...and the card refuses no pin inside the reach it was searched in, as before '
     + 'one past both',
     JSON.stringify([MV.cardRefuses(c6, MV.cardFix(c6).at, door6) !== null,
                     MV.cardRefuses(c6after, MV.cardFix(c6after).at, door6),
                     MV.cardRefuses(c6after, MV.cardFix(c6after).at,
                                    { lat: SQ.lat - 0.076, lon: SQ.lon }) !== null]),
     JSON.stringify([true, null, true]));
  eq('...a street\'s stretch inside only the reach is kept by the clip',
     MV.clipToDisc([[[door6.lat, door6.lon - 0.002], [door6.lat, door6.lon + 0.002]]], d6).length,
     1);
  eq('...a segment crossing only the reach, both ends outside, is kept too',
     MV.clipToDisc([[[door6.lat, door6.lon - 0.2], [door6.lat, door6.lon + 0.2]]], d6).length, 1);
  eq('...the drawn shape carries the reach as its own circle',
     JSON.stringify(MV.discShape(d6).also.map(function (c) { return c.lat; })),
     JSON.stringify([heldEnd.lat]));
  // ...and an OFFER read while that order is in the car (server.js offerCard,
  // 9 Nov): the offer line carries the same `after` beside every field the
  // scanner sends, and Map view's preview (live.html, MV.discFor of the line)
  // searches it in exactly the disc the server's search and its Took use.
  var offerLine6 = Object.assign({ id: 'o6', pay: 9.5, minutes: 21, pickup: 'Fable Grill (77 Fable Ln)',
                                   app: 'uber', screen: 'uber.offer', heldCard: null }, c6after);
  eq('...an offer line carrying `after` is searched in the same disc as the hold taken from it',
     JSON.stringify(MV.discFor(offerLine6)), JSON.stringify(d6));
  eq('...and pins the door inside the reach from the held end, as the hold would',
     (MV.pickInDisc(hits6, MV.discFor(offerLine6), plan6).at || {}).lat, door6.lat);
  eq('...an add-on keeps its own rule (its trip\'s disc grown), never the reach',
     MV.discFor(Object.assign({}, c6after, { addon: true }), d94).also, undefined);
  eq('...a card of no yardstick is the sixty miles, with no reach beside it',
     MV.discFor(Object.assign({}, c6after, { legs: 1, hasTotal: false })).also, undefined);
  eq('...a widen that is no distance is no reach',
     MV.discFor(card({ miles: 4.3, after: [{ lat: 1, lon: 2, widen: -1 }] })).also, undefined);
  eq('where a held order ends: its door pin exactly, its street pin by the stretch\'s '
     + 'length, its area by its spread',
     JSON.stringify([MV.endAnchor({ pin: { lat: 1, lon: 2 }, area: { lat: 3, lon: 4 } }),
                     MV.endAnchor({ pin: { lat: 1, lon: 2, metres: 600 } }).widen,
                     MV.endAnchor({ area: { lat: 3, lon: 4, miles: 0.2 } })]),
     JSON.stringify([{ lat: 1, lon: 2, widen: 0, from: 'pin' }, 0.37,
                     { lat: 3, lon: 4, widen: 0.2, from: 'area' }]));
  eq('...and no point from its disc alone (it would hold nearly any door), nor from nothing',
     JSON.stringify([MV.endAnchor({ disc: d94 }), MV.endAnchor({ pin: { lat: NaN, lon: 2 } }),
                     MV.endAnchor(null)]),
     JSON.stringify([null, null, null]));
  /* ...and a card whose fix the gate refused ONLY as rough (MV.discFix): the
     owner's 17 Oct afternoon, a held card stamped mode 3, 0.2 s, 73 m,
     `rough`, and the held end never searched ("no card fix"). The disc is
     centred on it and widened by ROUGH_WIDEN_K x its error; every other
     refusal is still no disc. Synthetic coordinates (the square fixture). */
  var ROUGH73 = { gpsErr: 73, gpsAge: 0.2, gpsMode: 3, gpsOk: false, gpsWhy: 'rough' };
  var dr = MV.discFor(card(ROUGH73));
  eq('a held card refused only as rough (73 m, mode 3, 0.2 s) still has a disc, '
     + 'centred on it and widened by twice its error',
     dr && [dr.at.lat, dr.at.lon, dr.miles.toFixed(4), dr.card, dr.rough].join('|'),
     [SQ.lat, SQ.lon, (9.4 + 0.5 + 2 * 73 / 1609.344).toFixed(4), 9.4, 73].join('|'));
  eq('...a disc round a fix the gate passed is not widened, and says no rough',
     JSON.stringify([d94.miles, 'rough' in d94]), JSON.stringify([9.9, false]));
  eq('...the no-yardstick sixty miles widened the same way',
     MV.discFor(card(Object.assign({ legs: 1, hasTotal: false }, ROUGH73))).miles.toFixed(4),
     (60 + 2 * 73 / 1609.344).toFixed(4));
  eq('...a 2D rough fix counts too', !!MV.discFor(card(Object.assign({}, ROUGH73, { gpsMode: 2 }))),
     true);
  eq('...exactly at the cap (' + MV.ROUGH_DISC_MAX_M + ' m) still a disc',
     !!MV.discFor(card(Object.assign({}, ROUGH73, { gpsErr: MV.ROUGH_DISC_MAX_M }))), true);
  eq('...over the cap, no disc: an error that large is itself in doubt',
     MV.discFor(card(Object.assign({}, ROUGH73, { gpsErr: MV.ROUGH_DISC_MAX_M + 0.1 }))), null);
  eq('...stale: a rough stamp older than gps.py\'s STALE_AFTER is no disc '
     + '(usable() said rough before it asked the age)',
     MV.discFor(card(Object.assign({}, ROUGH73, { gpsAge: MV.GPS_STALE_AFTER_S + 0.1 }))), null);
  eq('...exactly at STALE_AFTER still fresh, as gps.fresh() says',
     !!MV.discFor(card(Object.assign({}, ROUGH73, { gpsAge: MV.GPS_STALE_AFTER_S }))), true);
  eq('...no age, or a negative one, is not fresh',
     JSON.stringify([MV.discFor(card(Object.assign({}, ROUGH73, { gpsAge: null }))),
                     MV.discFor(card(Object.assign({}, ROUGH73, { gpsAge: -1 })))]),
     '[null,null]');
  eq('...no mode, or mode 1, no disc',
     JSON.stringify([MV.discFor(card(Object.assign({}, ROUGH73, { gpsMode: null }))),
                     MV.discFor(card(Object.assign({}, ROUGH73, { gpsMode: 1 })))]),
     '[null,null]');
  eq('...no error figure, no disc',
     MV.discFor(card(Object.assign({}, ROUGH73, { gpsErr: null }))), null);
  eq('...every other refusal is still no disc: frozen, stale, nomode, unrated, '
     + 'unjudged',
     JSON.stringify(['frozen', 'stale', 'nomode', 'unrated', null].map(function (w) {
       return MV.discFor(card(Object.assign({}, ROUGH73, { gpsWhy: w })));
     })), '[null,null,null,null,null]');
  eq('...a NaN coordinate on a rough stamp, no disc',
     MV.discFor(card(Object.assign({}, ROUGH73, { lat: NaN }))), null);
  /* ...and the fix is still rough for what it says about where the CAR was:
     cardFix refuses it, so the panel's detour start, the pin accusation and
     the caption are unchanged ("ROUGH FIX · on this card ±73 m"). */
  eq('...cardFix still refuses the rough fix: no car position from it',
     JSON.stringify(MV.cardFix(card(ROUGH73))),
     JSON.stringify({ at: null, why: 'rough', err: 73 }));
  eq('...and the caption still says ROUGH FIX with its figure',
     MV.captionChip(MV.fixLine(MV.cardFix(card(ROUGH73)), 'held')),
     'ROUGH FIX · on your order\'s card ±73 m');
  eq('...and a pin past the card cannot be accused off a rough fix',
     MV.cardRefuses(card(ROUGH73), MV.cardFix(card(ROUGH73)).at, WRONG_BRANCH), null);
  var vb = MV.discBox(d94).split(',').map(Number);
  ok_('the box asked for holds the whole disc (' + vb.join(',') + ')',
      [{ lat: SQ.lat + 9.9 / 69, lon: SQ.lon }, { lat: SQ.lat - 9.9 / 69, lon: SQ.lon },
       { lat: SQ.lat, lon: SQ.lon + 9.9 / (69 * Math.cos(SQ.lat * Math.PI / 180)) },
       { lat: SQ.lat, lon: SQ.lon - 9.9 / (69 * Math.cos(SQ.lat * Math.PI / 180)) }]
        .every(function (p) {
          return p.lon >= vb[0] && p.lat <= vb[1] && p.lon <= vb[2] && p.lat >= vb[3];
        }));

  /* Choosing among the candidates — pickInDisc, on all four branches at once,
     so the disc and not the box is what decides. */
  var mcd = hitsOf(FAKE.MCD);
  var one = MV.pickInDisc(mcd, MV.discFor(card({ miles: 3.0 })), MV.searchPlan("McDonald's"));
  eq('the disc keeps the one branch inside a 3.0 mi card\'s distance, of four',
     one.at && [one.at.lat, one.at.lon, one.n].join(','), '33.983,-44.5499,1');
  var two = MV.pickInDisc(mcd, d94, MV.searchPlan("McDonald's"));
  eq('...and refuses two inside a 9.4 mi card that are not one place',
     JSON.stringify([two.at, two.why, two.n]), JSON.stringify([null, 'several', 2]));
  var far = MV.pickInDisc(mcd, MV.discFor(card({ lat: 33.9700, lon: -44.5650, miles: 0.6 })),
                          MV.searchPlan("McDonald's"));
  eq('...and refuses when none is inside, saying how far the nearest was',
     JSON.stringify([far.at, far.why, typeof far.nearest === 'number' ? far.nearest.toFixed(2) : null]),
     JSON.stringify([null, 'none', '1.25']));
  var street = MV.pickInDisc(hitsOf(FAKE.GLOAMWOOD), d94,
                             MV.searchPlan('Gloamwood Pkwy SE, Solvane'));
  ok_('a street answered in two pieces 0.275 mi apart is one street, pinned between them',
      street.at && Math.abs(street.at.lat - 33.8779) < 0.0001);
  var church = hitsOf(FAKE.CHURCH);
  var tie = MV.pickInDisc(church, d94, MV.searchPlan('Church St, Harrowen'));
  eq('two streets of one name in two towns, both inside, are refused whatever '
     + 'the card\'s town says', JSON.stringify([tie.at, tie.why, tie.n]),
     JSON.stringify([null, 'several', 2]));
  /* The verifier's probe: the street in Hollowmere and a namesake 1.35 mi
     off whose OSM address says Solvane, both inside a 3.0 mi card. The
     card's postal "Solvane" pinned the namesake when the town broke ties. */
  var shadow2 = MV.pickInDisc(
    [{ lat: 33.94, lon: -44.52, name: 'Gloamwood Parkway Southeast, Hollowmere, Vosk County, Georgia' },
     { lat: 33.925, lon: -44.505, name: 'Gloamwood Parkway Southeast, Solvane, Wexton County, Georgia' }],
    MV.discFor(card({ miles: 3.0 })), MV.searchPlan('Gloamwood Pkwy SE, Solvane'));
  eq('...so "Gloamwood Pkwy SE, Solvane" with a namesake in OSM\'s Solvane 1.35 mi '
     + 'off is refused, not pinned on the word Solvane',
     JSON.stringify([shadow2.at, shadow2.why]), JSON.stringify([null, 'several']));
  eq('...and the town is never a filter: a lone candidate in another town is used',
     (MV.pickInDisc(church.slice(1), d94, MV.searchPlan('Church St, Harrowen')).at || {}).lat,
     33.883);

  /* The words. The refusal leads, so the clamp keeps "no pin for". */
  eq('none inside, the card\'s words',
     MV.nbxRefusal(far, MV.discFor(card({ lat: 33.97, lon: -44.565, miles: 0.6 })),
                   "McDonald's", 'new'),
     "no pin for McDonald's — none fit the card · within 0.6 mi of you, nearest 1.2 mi");
  eq('several, the card\'s words',
     MV.nbxRefusal(two, d94, "McDonald's", 'new'),
     "no pin for McDonald's — 2 fit the card and disagree · within 9.4 mi of you");
  eq('several, the held card\'s words, with the rig\'s repair named',
     MV.nbxRefusal(two, MV.discFor(card({ miles: 22, milesCorrected: true })), 'Held End',
                   'held'),
     'no pin for Held End — 2 fit its card and disagree · within 22 mi (rig-corrected)');
  eq('several with no fix to choose by',
     MV.nbxRefusal({ at: null, why: 'several', n: 10 }, null, "McDonald's", 'new'),
     "no pin for McDonald's — 10 found · no GPS fix to choose between them");
  eq('none within the sixty miles of a card with no yardstick',
     MV.nbxRefusal({ why: 'none', nearest: null }, MV.discFor(card({ legs: 1, hasTotal: false })),
                   'X', 'held'),
     "no pin for X — none found · within 60 mi of your order's card");
  eq('an answer of no kind this knows is no line at all',
     MV.nbxRefusal({ at: null, why: 'unreachable' }, d94, 'X', 'new'), null);
  eq('a cross street with no street index to ask',
     MV.nbxRefusal({ why: 'cross' }, d94, 'Birch Ln…', 'new'),
     'no pin for Birch Ln… — no street index to ask');
  eq('a pin is no refusal', MV.nbxRefusal(one, d94, "McDonald's", 'new'), null);

  /* A door asked, its street answered: never pinned as the door. */
  var d30 = MV.discFor(card({ miles: 3.0 }));
  var kestrel = MV.pickInDisc(hitsOf(FAKE.KESTREL), d30, MV.searchPlan('4821 Kestrel Dr, Harrowen'));
  eq('a house number answered only by its street is refused, not pinned as the door',
     JSON.stringify([kestrel.at, kestrel.why]), JSON.stringify([null, 'nodoor']));
  eq('...in words that say the street was found and not the door',
     MV.nbxRefusal(kestrel, d30, '4821 Kestrel Dr, Harrowen', 'new'),
     'no pin for 4821 Kestrel Dr, Harrowen — street found, not that door');
  eq('...while the same street asked with no number is pinned as the street',
     (MV.pickInDisc(hitsOf(FAKE.KESTREL), d30, MV.searchPlan('Kestrel Dr, Harrowen')).at || {}).lat,
     33.97);
  /* ---- the general area, for routing only (the owner, 24 Oct): withArea ----
   *
   * The snap: two doors of the asked number inside the held card's disc, a
   * few hundred metres apart, refused 'several' and nothing routed. The
   * refusal now carries their middle as `area` — `approx`, the `why` kept,
   * `at` still null — when every candidate inside is within AREA_MI. */
  var d50 = MV.discFor(card({ miles: 5.0 }));
  var near2 = MV.pickInDisc(hitsOf(FAKE.GORSEBURY_3150), d50,
                            MV.searchPlan('3150 Gorsebury Mill Rd SE, Harrowen'));
  eq('[area] two doors 0.33 mi apart inside the disc: still no pin, still "several", '
     + 'and an approximate area at their middle',
     JSON.stringify([near2.at, near2.why, near2.n, near2.area && near2.area.approx,
                     near2.area && [near2.area.lat, near2.area.lon, near2.area.n,
                                    near2.area.miles.toFixed(2)]]),
     JSON.stringify([null, 'several', 2, true, [33.962, -44.5435, 2, '0.33']]));
  eq('[area] ...the middle is middleOf\'s, the pin rule\'s own',
     JSON.stringify(MV.middleOf(hitsOf(FAKE.GORSEBURY_3150))),
     JSON.stringify({ lat: near2.area.lat, lon: near2.area.lon }));
  eq('[area] ...a mile, chosen: the same as a numberless street\'s pieces',
     JSON.stringify([MV.AREA_MI, MV.AREA_MI === MV.STREET_AGREE_MI]), '[1,true]');
  var far2 = MV.pickInDisc(hitsOf(FAKE.GORSEBURY_3152), d50,
                           MV.searchPlan('3152 Gorsebury Mill Rd SE, Harrowen'));
  eq('[area] two doors 2.5 mi apart are no area: "several" as before, nothing to route to',
     JSON.stringify([far2.at, far2.why, far2.area]), JSON.stringify([null, 'several', null]));
  eq('[area] ...nor three where one of them is past AREA_MI from the others',
     MV.pickInDisc(hitsOf(FAKE.GORSEBURY_3150).concat(hitsOf(FAKE.GORSEBURY_3152).slice(1)
       .map(function (h) { return Object.assign({}, h, { name: h.name.replace('3152', '3150') }); })),
       d50, MV.searchPlan('3150 Gorsebury Mill Rd SE, Harrowen')).area, undefined);
  // (Since the owner's DoorDash snap of 24 Oct a cut list that is one
  // general area carries one: the "capped" here is the spread pair's.)
  eq('[area] never for "none", a spread "capped", a corner, a merchant\'s name, or no disc',
     JSON.stringify([
       MV.pickInDisc(hitsOf(FAKE.GORSEBURY_3150),
                     MV.discFor(card({ lat: 33.90, lon: -44.60, miles: 0.5 })),
                     MV.searchPlan('3150 Gorsebury Mill Rd SE, Harrowen')).why,
       MV.pickInDisc(hitsOf(FAKE.GORSEBURY_3152), d50,
                     MV.searchPlan('3152 Gorsebury Mill Rd SE, Harrowen'), 10).why,
       MV.pickInDisc(hitsOf(FAKE.GORSEBURY_3150), d50,
                     { kind: 'cross', a: 'Gorsebury Mill Rd', b: 'Oak St' }).why,
       MV.pickInDisc(hitsOf(FAKE.MCD), d94, MV.searchPlan("McDonald's")).why,
       MV.pickInDisc(hitsOf(FAKE.GORSEBURY_3150), null,
                     MV.searchPlan('3150 Gorsebury Mill Rd SE, Harrowen')).why]),
     JSON.stringify(['none', 'capped', 'several', 'several', 'several']));
  ok_('[area] ...and none of those carries an area',
      [MV.pickInDisc(hitsOf(FAKE.GORSEBURY_3150),
                     MV.discFor(card({ lat: 33.90, lon: -44.60, miles: 0.5 })),
                     MV.searchPlan('3150 Gorsebury Mill Rd SE, Harrowen')),
       MV.pickInDisc(hitsOf(FAKE.GORSEBURY_3152), d50,
                     MV.searchPlan('3152 Gorsebury Mill Rd SE, Harrowen'), 10),
       MV.pickInDisc(hitsOf(FAKE.GORSEBURY_3150), d50,
                     { kind: 'cross', a: 'Gorsebury Mill Rd', b: 'Oak St' }),
       MV.pickInDisc(hitsOf(FAKE.MCD), d94, MV.searchPlan("McDonald's")),
       MV.pickInDisc(hitsOf(FAKE.GORSEBURY_3150), null,
                     MV.searchPlan('3150 Gorsebury Mill Rd SE, Harrowen'))]
        .every(function (r) { return !r.at && r.area === undefined; }));
  eq('[area] a door answered by its street alone, the street inside the disc: '
     + '"nodoor" kept, the street\'s area beside it',
     JSON.stringify([kestrel.at, kestrel.why, kestrel.area && kestrel.area.approx,
                     kestrel.area && [kestrel.area.lat, kestrel.area.lon]]),
     JSON.stringify([null, 'nodoor', true, [33.97, -44.53]]));
  eq('[area] ...but not its street outside the disc',
     MV.pickInDisc(hitsOf(FAKE.KESTREL), MV.discFor(card({ lat: 33.90, lon: -44.60, miles: 0.5 })),
                   MV.searchPlan('4821 Kestrel Dr, Harrowen')).area, undefined);
  eq('[area] ...and the refusal\'s words are the refusal\'s, unchanged',
     MV.nbxRefusal(near2, MV.discFor(card({ miles: 14.9 })), '3150 Gorsebury…', 'held'),
     'no pin for 3150 Gorsebury… — 2 fit its card and disagree · within 14.9 mi');
  /* The run: the area is its own rung, said "≈", never the door's. */
  eq('[area] the area\'s rung is "area" — before street or door, whatever the text',
     JSON.stringify([MV.routeRung('3150 Gorsebury Mill Rd SE, Harrowen', near2.area),
                     MV.routeRung('3150 Gorsebury Mill Rd SE, Harrowen', near2.area, 'street'),
                     MV.routeRung('3150 Gorsebury Mill Rd SE, Harrowen', { lat: 1, lon: 2 })]),
     JSON.stringify(['area', 'area', 'door']));
  var areaRun = MV.routeLadder({ lat: 33.9526, lon: -44.5499 }, [], near2.area, 'area');
  eq('[area] ...routed car -> area, said with how many answers and how far apart',
     JSON.stringify([areaRun.pts.length, areaRun.note]),
     JSON.stringify([2, '≈ route to area, 2 within 0.3 mi']));
  eq('[area] ...one answer (a street\'s) says no spread',
     MV.routeLadder({ lat: 33.9526, lon: -44.5499 }, [], kestrel.area, 'area').note,
     '≈ route to area');
  var REF2 = 'no pin for 3150 Gorsebury… — 2 fit its card and disagree · within 14.9 mi';
  var areaSaid = MV.routeSaid(REF2, [areaRun.note], '3150 Gorsebury…');
  eq('[area] the caption that is the routed end\'s own refusal carries the area\'s words '
     + 'in place of the disc\'s figures',
     areaSaid, 'no pin for 3150 Gorsebury… — 2 fit its card and disagree · ≈ routed, '
     + '2 within 0.3 mi');
  // Whose place (the owner's snaps of 21 Dec 2026): the order in the car's
  // pickup or drop is named as one (live.html's heldName), and the chip then
  // leaves "its card" out; the new card's own place keeps its bare name.
  eq('[whose] a held pickup\'s refusal: "your pickup", and no "its card" after it',
     MV.captionChip('no pin for your pickup 2795… — none fit its card · within 9.6 mi'),
     'NO PIN · your pickup 2795…, none fit');
  eq('[whose] ...a held drop\'s, the same',
     MV.captionChip('no pin for your drop 425… — 2 fit its card and disagree · within 9.6 mi'),
     'NO PIN · your drop 425…, 2 fit and disagree');
  eq('[whose] ...the new card\'s pickup as it was',
     MV.captionChip("no pin for McDonald's… — none fit the card · within 4 mi of you"),
     "NO PIN · McDonald's…, none fit the card");
  eq('[area] ...and its chip says "≈" as its reason',
     MV.captionChip(areaSaid), 'NO PIN · 3150 Gorsebury…, ≈ routed, 2 within 0.3 mi');
  eq('[area] ...a street\'s one answer, "routed to area"',
     MV.captionChip(MV.routeSaid('no pin for 4821 Kestrel… — street found, not that door',
                                 ['≈ route to area'], '4821 Kestrel…')),
     'NO PIN · 4821 Kestrel…, ≈ routed to area');
  eq('[area] ...a caption about another place keeps the area as a note after its chip',
     MV.captionChip(MV.routeSaid(REF2, [areaRun.note], 'Somewhere Else')),
     'NO PIN · 3150 Gorsebury…, 2 fit its card and disagree · ≈ route to area, 2 within 0.3 mi');
  eq('[area] ...and the offer\'s trip says it as a trip\'s note',
     MV.routeSaid('on your way by road', ['trip: ' + areaRun.note]),
     'on your way by road · trip: ≈ route to area, 2 within 0.3 mi');
  ok_('[area] ...and the candidates drawn say the run went to their area, not a door',
      MV.located(Object.assign({ seen: { hits: hitsOf(FAKE.GORSEBURY_3150), door: '3150' } }, near2),
                 d50, '3150 Gorsebury…', 'held').marks.every(function (m) {
        return m.tip.indexOf(' · ≈ routed to the area, not a door') > 0;
      }));

  /* ---- the owner's DoorDash snap of 24 Oct, 19:23-19:25: "It is better to
   * route something than nothing at all." A list cut at the limit whose
   * answers inside the disc are one area carries it (`cut`); a door nothing
   * answered, its street alone (streetArea, `rough`). Never a pin. */
  var vPlan = MV.searchPlan('10800 Vessington Hwy, Harrowen');
  var capArea = MV.pickInDisc(hitsOf(FAKE.VESSINGTON_10800), d50, vPlan, 10);
  eq('[area more] a list cut at the limit, all ten inside within 0.3 mi: still no pin, still '
     + '"capped", an area at their middle marked cut',
     JSON.stringify([capArea.at, capArea.why, capArea.n, capArea.area && capArea.area.approx,
                     capArea.area && capArea.area.cut, capArea.area && capArea.area.n,
                     capArea.area && capArea.area.miles < MV.AREA_MI]),
     JSON.stringify([null, 'capped', 10, true, true, 10, true]));
  eq('[area more] ...its middle is middleOf\'s',
     JSON.stringify(MV.middleOf(hitsOf(FAKE.VESSINGTON_10800))),
     JSON.stringify({ lat: capArea.area.lat, lon: capArea.area.lon }));
  var capSpread = MV.pickInDisc(hitsOf(FAKE.VESSINGTON_10900), d50,
                                MV.searchPlan('10900 Vessington Hwy, Harrowen'), 10);
  eq('[area more] ...a cut list spread over 3 mi is refused as before, no area',
     JSON.stringify([capSpread.at, capSpread.why, capSpread.area]),
     JSON.stringify([null, 'capped', null]));
  // A cut list holding the asked door twice among houses spread down the
  // street: the area and the band's candidates are those doors', as for
  // 'several' (review, 27 Oct). Invented.
  var qHits = [];
  for (var qi = 0; qi < 10; qi++) {
    var qDoor = qi === 3 || qi === 4;
    qHits.push({ lat: qDoor ? 33.9600 + (qi - 3) * 0.0008 : 33.9300 + qi * 0.0050,
                 lon: qDoor ? -44.5450 : -44.5600 + qi * 0.0030,
                 name: (qDoor ? '512' : String(600 + qi * 10)) + ', Quarrel Lane, Harrowen, Georgia' });
  }
  var qCut = MV.pickInDisc(qHits, d50, MV.searchPlan('512 Quarrel Ln, Harrowen'), 10);
  eq('[area more] a cut list spread over 3 mi holding the asked door twice close together: '
     + 'still "capped", no pin, the area and the band\'s candidates the two doors\'',
     JSON.stringify([qCut.at, qCut.why, qCut.n, qCut.area && qCut.area.n,
                     qCut.area && qCut.area.cut, (qCut.cands || []).length]),
     JSON.stringify([null, 'capped', 10, 2, true, 2]));
  var qNone = MV.pickInDisc(qHits, d50, MV.searchPlan('514 Quarrel Ln, Harrowen'), 10);
  eq('[area more] ...and with no door of that number in it, all ten, as before: spread, so no '
     + 'area, ten candidates',
     JSON.stringify([qNone.why, qNone.area || null, (qNone.cands || []).length]),
     JSON.stringify(['capped', null, 10]));
  eq('[area more] ...nor a cut list with no disc, nor a merchant\'s cut list',
     JSON.stringify([MV.pickInDisc(hitsOf(FAKE.VESSINGTON_10800), null, vPlan, 10).area,
                     MV.pickInDisc(hitsOf(FAKE.STARBUCKS), d50, MV.searchPlan('Starbucks'), 10).area]),
     JSON.stringify([null, null]));
  eq('[area more] ...the refusal\'s words unchanged',
     MV.nbxRefusal(capArea, d50, '10800 Vessington…', 'new'),
     'no pin for 10800 Vessington… — too many to be sure · the NucBox lists 10 at most');
  var capNote = MV.routeLadder({ lat: 33.9526, lon: -44.5499 }, [], capArea.area, 'area').note;
  eq('[area more] ...routed to, said "10+": the list was cut',
     capNote, '≈ route to area, 10+ within 0.3 mi');
  var capSaid = MV.routeSaid('no pin for 10800 Vessington… — too many to be sure · the NucBox '
                             + 'lists 10 at most', ['trip: ' + MV.areaNote(capArea.area, true)],
                             [['10800 Vessington…', 'trip: ' + MV.areaNote(capArea.area, true),
                               capArea.area]]);
  eq('[area more] ...the offer\'s own pickup\'s refusal carries its area\'s words, the cut '
     + 'list\'s tail gone',
     capSaid, 'no pin for 10800 Vessington… — too many to be sure · ≈ routed, 10+ within 0.3 mi');
  eq('[area more] ...and its chip',
     MV.captionChip(capSaid), 'NO PIN · 10800 Vessington…, ≈ routed, 10+ within 0.3 mi');
  eq('[area more] ...another end\'s area is never said in this refusal: a note after the chip',
     MV.captionChip(MV.routeSaid('no pin for 10800 Vessington… — too many to be sure · the '
                                 + 'NucBox lists 10 at most', [capNote],
                                 [['Somewhere Else', capNote]])),
     'NO PIN · 10800 Vessington…, too many to be sure · ≈ route to area, 10+ within 0.3 mi');
  eq('[area more] ...a pickup area is said in its own refusal only: after another\'s, nothing '
     + '(the map\'s ring says it)',
     MV.captionChip(MV.routeSaid(REF2, ['trip: ' + MV.areaNote(capArea.area, true)],
                                 [['10800 Vessington…', 'trip: ' + MV.areaNote(capArea.area, true),
                                   capArea.area]])),
     'NO PIN · 3150 Gorsebury…, 2 fit its card and disagree');

  // The street alone, as the index answers `whole` (streets.js, the fake's).
  var STR = require('../streets.js');
  var box50 = STR.boxOf(MV.discBox(d50));
  function wholeOf(name) {
    var w = STR.whole(FAKE.NAMED_INDEX, name, box50);
    return { ok: true, names: w.names, how: w.how, streets: w.streets.map(function (st) {
      return { metres: st.metres, lines: st.lines };
    }) };
  }
  var pell = MV.streetArea(wholeOf('Pellmore Street'), d50);
  eq('[area more] a door nothing answered, its street short in the index and inside the disc: '
     + 'a rough area ON the street',
     JSON.stringify(pell && [pell.approx, pell.rough, pell.n, +pell.lat.toFixed(6),
                             +pell.lon.toFixed(6), pell.miles < MV.ROUGH_AREA_MI]),
     JSON.stringify([true, true, 1, 33.958, -44.544, true]));
  eq('[area more] ...1.5 mi, chosen: a street the index sends whole always fits',
     JSON.stringify([MV.ROUGH_AREA_MI, 2000 / 1609.344 < MV.ROUGH_AREA_MI]), '[1.5,true]');
  eq('[area more] ...a long street (sent by its length alone) is none',
     MV.streetArea(wholeOf('Dunmere Parkway'), d50), null);
  eq('[area more] ...two streets of the name 2.3 mi apart are none',
     MV.streetArea(wholeOf('Fennick Court'), d50), null);
  eq('[area more] ...a street outside the disc is none, and so is no disc',
     JSON.stringify([MV.streetArea(wholeOf('Pellmore Street'),
                                   MV.discFor(card({ lat: 33.90, lon: -44.60, miles: 0.5 }))),
                     MV.streetArea(wholeOf('Pellmore Street'), null)]),
     JSON.stringify([null, null]));
  eq('[area more] ...and a name the index reads as two names is none',
     MV.streetArea({ ok: true, names: ['Pellmore Street', 'Pellmore Court'], how: 'ocr',
                     streets: wholeOf('Pellmore Street').streets }, d50), null);
  eq('[area more] ...said "street area", no count',
     JSON.stringify([MV.routeLadder({ lat: 33.9526, lon: -44.5499 }, [], pell, 'area').note,
                     MV.areaNote(pell, true),
                     MV.routeRung('10495 Pellmore Street, Harrowen', pell)]),
     JSON.stringify(['≈ route to street area', '≈ pickup area', 'area']));
  var pellSaid = MV.routeSaid('no pin for 10495 Pellmore… — none found · within 5.0 mi of you',
                              ['trip: ' + MV.areaNote(pell, true)],
                              [['10495 Pellmore…', 'trip: ' + MV.areaNote(pell, true), pell]]);
  eq('[area more] ...and in the pickup\'s own refusal, then its chip',
     JSON.stringify([pellSaid, MV.captionChip(pellSaid)]),
     JSON.stringify(['no pin for 10495 Pellmore… — none found · ≈ routed to street area',
                     'NO PIN · 10495 Pellmore…, ≈ routed to street area']));

  /* ---- the distance band (the owner, 25 Oct: "Go ahead with the distance
   * band"): the card's printed miles, BY ROAD, among a refused door's
   * candidates. Off a stub of the relay whose road is a quarter longer than
   * the straight line (tests/fake-nucbox.js's own rule), and its stretch of
   * "Dunmere Parkway" the fake's: 5.4 mi due north of the Square. Invented
   * places throughout. Never a pin: `at` and `why` stay the refusal's. */
  var bandAsked = [];
  function bandNbx(how) {
    return new MV.NbxSearch({ gap: 0, bandWait: how === 'slow' ? 30 : undefined, fetch: function (u) {
      bandAsked.push(u);
      if (how === 'slow') return new Promise(function () {});
      var body;
      if (how === 'down') body = { ok: false, unreachable: true, error: 'down' };
      else if (/\/stretch\?/.test(u)) {
        body = { ok: true, names: ['Dunmere Parkway'], how: 'exact', points: 2, cutAt: null,
                 lines: [[[33.9526, -44.5499], [34.0300, -44.5499]]] };
      } else {
        var pts = decodeURIComponent(u.split('points=')[1]).split(';').map(function (c) {
          var x = c.split(',').map(Number);
          return { lat: x[1], lon: x[0] };
        });
        body = { ok: true, metres: MV.crowMiles(pts[0], pts[1]) * 1.25 * 1609.344, snaps: [3, 3] };
      }
      return Promise.resolve({ ok: !body.unreachable, status: body.unreachable ? 502 : 200,
                               json: function () { return Promise.resolve(body); } });
    } });
  }
  var uber = function (o) { return card(Object.assign({ miles: 5.0, toPickupMiles: 0.7 }, o)); };
  var dash = function (o) {
    return card(Object.assign({ miles: 3.0, stops: 2, hasTotal: false, legs: 1 }, o));
  };
  var tPlan = '3152 Gorsebury Mill Rd SE, Harrowen';
  var tRes = MV.pickInDisc(hitsOf(FAKE.GORSEBURY_3152), d50, MV.searchPlan(tPlan));
  eq('[band] the width: 0.4 mi, or 15% of a long figure — chosen',
     JSON.stringify([MV.bandMiles(1.0), +MV.bandMiles(4.0).toFixed(2), MV.BAND_MIN_MI,
                     MV.BAND_FRAC]), JSON.stringify([0.4, 0.6, 0.4, 0.15]));
  eq('[band] the targets: Uber\'s pickup from the fix at its printed drive there, its dropoff '
     + 'from the pickup at the trip (its own leg, else miles less the drive)',
     JSON.stringify([MV.bandTarget(uber(), 'pickup'),
                     MV.bandTarget(uber({ legDetail: [{ miles: 0.7, isApproach: true },
                                                      { miles: 4.1 }] }), 'dropoff'),
                     MV.bandTarget(uber(), 'dropoff')]),
     JSON.stringify([{ from: SQ, miles: 0.7, said: 0.7 }, { from: 'pickup', miles: 4.1, said: 4.1 },
                     { from: 'pickup', miles: 4.3, said: 4.3 }]));
  eq('[band] ...DoorDash\'s pickup the whole job as a ceiling, its dropoff the job less the '
     + 'road to the pickup; any stop of a batched trip no further than the job',
     JSON.stringify([MV.bandTarget(dash(), 'pickup'), MV.bandTarget(dash(), 'dropoff'),
                     MV.bandTarget(dash(), 'any')]),
     JSON.stringify([{ from: SQ, miles: 3, upper: true, said: 3 },
                     { from: 'pickup', miles: 3, less: SQ, said: 3 },
                     { from: SQ, miles: 3, upper: true, said: 3 }]));
  eq('[band] ...none for a card of one leg (not known to count the drive), a doubted one, an '
     + 'early look, or no fix to measure from',
     JSON.stringify([MV.bandTarget(card({ miles: 5.0, legs: 1, hasTotal: false }), 'pickup'),
                     MV.bandTarget(uber({ doubt: 'miles' }), 'pickup'),
                     MV.bandTarget(uber({ earlyLook: true }), 'pickup'),
                     MV.bandTarget(uber({ gpsOk: false, gpsWhy: 'stale' }), 'pickup')]),
     JSON.stringify([null, null, null, null]));
  eq('[band] two doors 2.5 mi apart refused "several", both kept as the band\'s candidates',
     JSON.stringify([tRes.at, tRes.why, tRes.area, (tRes.cands || []).length]),
     JSON.stringify([null, 'several', null, 2]));
  bandAsked = [];
  var bPick = await bandNbx().band(tPlan, tRes, d50, MV.bandTarget(uber(), 'pickup'), null,
                                   { left: 24 }, true);
  eq('[band] Uber, pickup 0.7 mi: the door 0.73 road mi off is kept, the one 3.9 off thrown '
     + 'out — an area at that door, the band\'s, not a pin',
     JSON.stringify(bPick && [bPick.lat, bPick.lon, bPick.approx, bPick.band, bPick.n,
                              bPick.cardMi, tRes.at, tRes.why]),
     JSON.stringify([33.96, -44.545, true, true, 1, 0.7, null, 'several']));
  eq('[band] ...two road questions, car to each door, through the relay\'s two-point route',
     JSON.stringify([bandAsked.length, bandAsked.every(function (u) {
       return /^\/api\/nbx\/route\?points=-44\.54990,33\.95260;/.test(u); })]),
     JSON.stringify([2, true]));
  eq('[band] ...said by the card\'s figure, in the end\'s own refusal and its chip',
     JSON.stringify([MV.areaNote(bPick), MV.captionChip(MV.routeSaid(
       'no pin for 3152 Gorsebury… — 2 fit its card and disagree · within 5.5 mi',
       ['trip: ' + MV.areaNote(bPick, true)],
       [['3152 Gorsebury…', 'trip: ' + MV.areaNote(bPick, true), bPick]]))]),
     JSON.stringify(['≈ route to area, by card\'s 0.7 mi',
                     'NO PIN · 3152 Gorsebury…, ≈ routed, by card\'s 0.7 mi']));
  var bDrop = await bandNbx().band(tPlan, tRes, d50,
                                   MV.bandTarget(uber({ toPickupMiles: 4.3 }), 'dropoff'),
                                   SQ, { left: 24 }, true);
  eq('[band] Uber, dropoff: from the placed pickup, the trip 0.7 mi keeps the same door',
     JSON.stringify(bDrop && [bDrop.lat, bDrop.n]), JSON.stringify([33.96, 1]));
  eq('[band] ...and with no placed pickup nothing is asked',
     await bandNbx().band(tPlan, tRes, d50, MV.bandTarget(uber(), 'dropoff'), null,
                          { left: 24 }, true), null);
  var bDash = await bandNbx().band(tPlan, tRes, d50, MV.bandTarget(dash(), 'pickup'), null,
                                   { left: 24 }, true);
  eq('[band] DoorDash, pickup, 3.0 mi a ceiling: the door 3.9 road mi off is past it and the '
     + 'other kept',
     JSON.stringify(bDash && [bDash.lat, bDash.n, bDash.cardMi]), JSON.stringify([33.96, 1, 3]));
  eq('[band] ...a ceiling over both throws nothing out, so no band',
     await bandNbx().band(tPlan, tRes, d50, MV.bandTarget(dash({ miles: 5.0 }), 'pickup'), null,
                          { left: 24 }, true), null);
  var ddPick = { lat: 33.9526, lon: -44.54 };
  var bDashDrop = await bandNbx().band(tPlan, tRes, d50, MV.bandTarget(dash({ miles: 1.5 }),
                                                                       'dropoff'),
                                       ddPick, { left: 24 }, true);
  eq('[band] DoorDash, dropoff: 1.5 mi less the 0.68 road mi car to pickup is 0.82, and the '
     + 'door 0.75 from the pickup fits',
     JSON.stringify(bDashDrop && [bDashDrop.lat, bDashDrop.n]), JSON.stringify([33.96, 1]));
  eq('[band] none survive (a 10 mi figure): no band, and the refusal as it was',
     JSON.stringify([await bandNbx().band(tPlan, tRes, d50,
                                          MV.bandTarget(uber({ toPickupMiles: 10 }), 'pickup'),
                                          null, { left: 24 }, true), tRes.area, tRes.why]),
     JSON.stringify([null, null, 'several']));
  var vRes = MV.pickInDisc(hitsOf(FAKE.VESSINGTON_10900), d50,
                           MV.searchPlan('10900 Vessington Hwy, Harrowen'), 10);
  eq('[band] a cut list spread over 3 mi: at 2.1 mi the doors kept are still miles apart, so '
     + 'no band, as before',
     JSON.stringify([(vRes.cands || []).length,
                     await bandNbx().band('10900 Vessington Hwy, Harrowen', vRes, d50,
                                          MV.bandTarget(uber({ toPickupMiles: 2.1 }), 'pickup'),
                                          null, { left: 24 }, true)]),
     JSON.stringify([10, null]));
  var vBand = await bandNbx().band('10900 Vessington Hwy, Harrowen', vRes, d50,
                                   MV.bandTarget(dash({ miles: 0.3 }), 'pickup'), null,
                                   { left: 24 }, true);
  eq('[band] ...and a ceiling of 0.3 mi keeps the three nearest, one area of the cut list',
     JSON.stringify(vBand && [vBand.n, vBand.miles < MV.AREA_MI, vBand.band, vRes.why]),
     JSON.stringify([3, true, true, 'capped']));
  var dunRes = { at: null, why: 'none', nearest: null, n: 0 };
  var dun = await bandNbx().band('10497 Dunmere Parkway, Harrowen', dunRes, d50,
                                 MV.bandTarget(uber({ toPickupMiles: 2.0 }), 'pickup'), null,
                                 { left: 24 }, true);
  eq('[band] a door nothing answered on a long street: its stretch sampled (10 points), and '
     + 'the two whose road miles meet the card\'s 2.0 are an area where the street crosses it',
     JSON.stringify(dun && [+dun.lat.toFixed(4), dun.lon, dun.n, dun.band, dunRes.why, dunRes.at]),
     JSON.stringify([33.9719, -44.5499, 2, true, 'none', null]));
  eq('[band] ...sampled every 150 m or wider, never past BAND_ASKS_MAX points',
     JSON.stringify([MV.bandSamples([[[33.9526, -44.5499], [34.0300, -44.5499]]], d50, 10, '')
                       .length,
                     MV.bandSamples([[[33.9526, -44.5499], [33.9600, -44.5499]]], d50, 10, '')
                       .length, MV.BAND_STEP_M]),
     JSON.stringify([10, 5, 150]));
  eq('[band] ...without the street index the street is not asked',
     await bandNbx().band('10497 Dunmere Parkway, Harrowen', dunRes, d50,
                          MV.bandTarget(uber({ toPickupMiles: 2.0 }), 'pickup'), null,
                          { left: 24 }, false), null);
  eq('[band] router down: no band, silently',
     await bandNbx('down').band(tPlan, tRes, d50, MV.bandTarget(uber(), 'pickup'), null,
                                { left: 24 }, true), null);
  eq('[band] router slow: given up after its wait, no band',
     await bandNbx('slow').band(tPlan, tRes, d50, MV.bandTarget(uber(), 'pickup'), null,
                                { left: 24 }, true), null);
  // ONE WAIT A WALK (review, 27 Oct): a hanging router holds a walk's bands
  // one wait in all, not one each — the walk awaits them one after another.
  bandAsked = [];
  var walkBudget = { left: 24 };
  var hangStart = Date.now();
  var hung = [];
  for (var hb = 0; hb < 4; hb++) {
    hung.push(await bandNbx('slow').band(tPlan, tRes, d50,   // eslint-disable-line no-await-in-loop
                                         MV.bandTarget(uber(), 'pickup'), null, walkBudget, true));
  }
  var hangMs = Date.now() - hangStart;
  eq('[band] a hanging router: four bands of one walk wait one BAND_WAIT_MS between them, '
     + 'not four; the first asks, the rest ask nothing',
     JSON.stringify([hung, hangMs >= 25 && hangMs < 110, bandAsked.length, walkBudget.left]),
     JSON.stringify([[null, null, null, null], true, 2, 22]));
  var after = await bandNbx().band(tPlan, tRes, d50, MV.bandTarget(uber(), 'pickup'), null,
                                   { left: 24, waited: 10 }, true);
  eq('[band] ...a walk whose bands have waited some, not all, still asks (the wait spent is '
     + 'the bands\' own, not the walk\'s)', JSON.stringify(after && after.n), '1');
  bandAsked = [];
  var budget = { left: 1 };
  eq('[band] a walk\'s budget spent: nothing asked, no band',
     JSON.stringify([await bandNbx().band(tPlan, tRes, d50, MV.bandTarget(uber(), 'pickup'), null,
                                          budget, true), bandAsked.length, budget.left,
                     MV.BAND_CARD_ASKS, MV.BAND_ASKS_MAX]),
     JSON.stringify([null, 0, 1, 24, 10]));
  eq('[band] a pinned door, a corner, a merchant\'s name: no band asked',
     JSON.stringify([await bandNbx().band(tPlan, { at: { lat: 1, lon: 2 }, why: null }, d50,
                                          MV.bandTarget(uber(), 'pickup'), null, null, true),
                     await bandNbx().band('Oak St & Elm St', tRes, d50,
                                          MV.bandTarget(uber(), 'pickup'), null, null, true),
                     await bandNbx().band("McDonald's", tRes, d50,
                                          MV.bandTarget(uber(), 'pickup'), null, null, true)]),
     JSON.stringify([null, null, null]));
  /* NO CIRCULARITY: the band chose its point BY the card's miles, so no
     figure may be measured to it. Every figure and judgement reads `at`
     (and live.html's `found`, which only `at` fills); the band never writes
     it, so the card's line refuses as it did, and the dropoff run takes the
     band's point as an approximate one, never a door. */
  eq('[band] no circularity: the refusal keeps no pin, so the card is never held against the '
     + 'band\'s point, and its words are the refusal\'s',
     JSON.stringify([tRes.at, MV.nbxRefusal(tRes, d50, '3152 Gorsebury…', 'new'),
                     MV.dropPoint(Object.assign({}, tRes, { bandArea: bPick }))]),
     JSON.stringify([null, 'no pin for 3152 Gorsebury… — 2 fit the card and disagree · within '
                     + '5 mi of you', { lat: 33.96, lon: -44.545, approx: true, band: true }]));

  /* ---- DoorDash's map label as the trip's end (the owner, 27 Oct) -------
   *
   * "if a best guess can be used for the map": a card printing only
   * "Customer dropoff" carries the street DoorDash's map labelled, as the
   * offer's dropoffGuess (server.js), searched in the card's disc round the
   * PLACED PICKUP and chosen among by DoorDash's dropoff band. Drawing only. */
  eq('[guess] the disc: round the placed pickup, the whole job plus the slack, on a card '
     + 'judge() vouches for',
     JSON.stringify(MV.guessDisc(dash({ miles: 1.5 }), ddPick)),
     JSON.stringify({ at: ddPick, miles: 2, card: 1.5, corrected: false, guess: true }));
  eq('[guess] ...none with no pickup placed, a doubted card, an early look, or no miles',
     JSON.stringify([MV.guessDisc(dash(), null), MV.guessDisc(dash({ doubt: 'miles' }), ddPick),
                     MV.guessDisc(dash({ earlyLook: true }), ddPick),
                     MV.guessDisc(dash({ miles: null }), ddPick)]),
     JSON.stringify([null, null, null, null]));
  eq('[guess] the text searched: DoorDash\'s map label only, on a card that named no dropoff',
     JSON.stringify([MV.guessOf({ dropoffGuess: { line: '418 Fable Ave NE', from: MV.GUESS_FROM } }),
                     MV.guessOf({ dropoff: '7 Wren Ave', dropoffGuess: { line: '418 Fable Ave NE',
                                                                         from: MV.GUESS_FROM } }),
                     MV.guessOf({ dropoffGuess: { line: '418 Fable Ave NE', from: 'popup' } }),
                     MV.guessOf({ dropoffGuess: '418 Fable Ave NE' }), MV.guessOf(null)]),
     JSON.stringify(['418 Fable Ave NE', null, null, null, null]));
  /* ---- DoorDash's stores, every one a pickup (the owner's snaps, 31 Oct) --
   *
   * "It would be great if the pins for the pickup and drop off could be
   * captured and mapped": a card with two stores, each door printed under its
   * name. The card's first store is its pickup as before; the others are
   * searched by their doors (cardStores) and the run goes through them. Store
   * names and streets invented. */
  var twoStores = { app: 'doordash', stores: [
    { name: 'Lark Owl Pizza', door: '4410 Fernhill Road Northwest' },
    { name: 'Maple Run Creamery', door: '2516 Quillon Street, Brookvale' },
    { name: 'Wren Shack', door: null }] };
  eq('[stores] a card\'s stores after its first, each by its printed door, numbered from 2; '
     + 'a store with no door kept with none (never searched by its name)',
     JSON.stringify(MV.cardStores(twoStores)),
     JSON.stringify([{ q: '2516 Quillon Street, Brookvale', name: 'Maple Run Creamery', n: 2 },
                     { q: null, name: 'Wren Shack', n: 3 }]));
  eq('[stores] ...none on a one-store card, a card with no list, or a list of nothing',
     JSON.stringify([MV.cardStores({ stores: [twoStores.stores[0]] }), MV.cardStores({}),
                     MV.cardStores(null), MV.cardStores({ stores: [null, { door: 'x' }] })]),
     JSON.stringify([[], [], [], []]));
  var hs = MV.heldStores([{ name: 'A', door: '1 A Rd', at: { lat: 34.01, lon: -44.6 } },
                          { name: 'B', door: '2 B St', at: null },
                          { name: 'C', door: '3 C Ln', at: { lat: 34.03, lon: -44.62 },
                            visited: true },
                          { name: 'D', door: '4 D Way', at: { lat: 34.04, lon: -44.63 } }]);
  eq('[stores] an order\'s stores as the server gave them: the run through those pinned and '
     + 'not behind the car, in the card\'s order; the one with no pin counted as skipped',
     JSON.stringify([hs.pts, hs.skipped, hs.marks.map(function (m) {
       return m.n + (m.at ? '@' : '-') + (m.visited ? 'v' : ''); })]),
     JSON.stringify([[{ lat: 34.01, lon: -44.6 }, { lat: 34.04, lon: -44.63 }], 1,
                     ['1@', '2-', '3@v', '4@']]));
  eq('[stores] ...none for an order with fewer than two, and the words for the skipped',
     JSON.stringify([MV.heldStores(null), MV.heldStores([{ name: 'A' }]),
                     MV.storesSkipped(0), MV.storesSkipped(1), MV.storesSkipped(2)]),
     JSON.stringify([null, null, null, 'route skips 1 store, not pinned',
                     'route skips 2 stores, not pinned']));
  eq('[stores] a map label on a card for more than one customer says it is one of them; one '
     + 'customer or no count says nothing more',
     JSON.stringify([MV.guessShare(2), MV.guessShare(3), MV.guessShare(1), MV.guessShare(null)]),
     JSON.stringify(['≈ 1 of 2 dropoffs from DoorDash\'s map; the other not known yet',
                     '≈ 1 of 3 dropoffs from DoorDash\'s map; the others not known yet',
                     null, null]));
  eq('[stores] ...and with the other customer\'s street read too (the guess\'s `also`), that '
     + 'street named and said not drawn, never "not known"',
     JSON.stringify([MV.guessShare(2, ['3708 Quillfern Rdg']),
                     MV.guessShare(3, ['3708 Quillfern Rdg']),
                     MV.guessShare(2, []), MV.guessShare(1, ['3708 Quillfern Rdg'])]),
     JSON.stringify(['≈ 1 of 2 dropoffs from DoorDash\'s map; "3708 Quillfern Rdg" labelled '
                     + 'too, not drawn',
                     '≈ 1 of 3 dropoffs from DoorDash\'s map; "3708 Quillfern Rdg" labelled '
                     + 'too, not drawn; 1 more not known yet',
                     '≈ 1 of 2 dropoffs from DoorDash\'s map; the other not known yet', null]));

  eq('[stores] the run through two stores to a guessed end: car -> store 1 -> store 2 -> the '
     + 'label, its rung "≈ from DoorDash\'s map"',
     JSON.stringify(MV.routeLadder({ lat: 34, lon: -44.5 },
                                   [{ lat: 34.01, lon: -44.6 }, { lat: 34.04, lon: -44.63 }],
                                   { lat: 34.05, lon: -44.64, approx: true, guess: true }, 'guess')),
     JSON.stringify({ pts: [{ lat: 34, lon: -44.5 }, { lat: 34.01, lon: -44.6 },
                            { lat: 34.04, lon: -44.63 },
                            { lat: 34.05, lon: -44.64, approx: true, guess: true }],
                      note: '≈ from DoorDash\'s map' }));
  /* ...but on a card for two customers ("Multiple dropoffs (2 stops)") the
     label is ONE of the dropoffs and which comes first is not known, so it
     is not the run's end: cdfe959 ran car -> store 1 -> store 2 -> the label,
     the label drawn as the last stop. The run goes to the stores only, and
     the label hangs off the last of them on a straight leg of its own. */
  eq('[stores] a label on a card for two customers or more is one of that many; one customer '
     + 'or no count, not',
     JSON.stringify([MV.guessOneOf(2), MV.guessOneOf(3), MV.guessOneOf(1), MV.guessOneOf(null),
                     MV.guessOneOf('2')]),
     JSON.stringify([2, 3, 0, 0, 0]));
  eq('[stores] ...its leg from the last store to the label, two points and no more; none with '
     + 'either end missing',
     JSON.stringify([MV.oneOfLeg({ lat: 34.04, lon: -44.63 },
                                 { lat: 34.05, lon: -44.64, approx: true, guess: true }),
                     MV.oneOfLeg(null, { lat: 34.05, lon: -44.64 }),
                     MV.oneOfLeg({ lat: 34.04, lon: -44.63 }, { lat: NaN, lon: -44.64 })]),
     JSON.stringify([[[34.04, -44.63], [34.05, -44.64]], null, null]));
  eq('[stores] ...and the run the road is asked for ends at the last store, the label nowhere '
     + 'on it',
     JSON.stringify(MV.routeLadder({ lat: 34, lon: -44.5 },
                                   [{ lat: 34.01, lon: -44.6 }, { lat: 34.04, lon: -44.63 }],
                                   null, null).pts),
     JSON.stringify([{ lat: 34, lon: -44.5 }, { lat: 34.01, lon: -44.6 },
                     { lat: 34.04, lon: -44.63 }]));

  var gDisc = MV.guessDisc(dash({ miles: 1.5 }), ddPick);
  var gBand = await bandNbx().band(tPlan, tRes, gDisc, MV.bandTarget(dash({ miles: 1.5 }), 'dropoff'),
                                   ddPick, { left: 24 }, true);
  eq('[guess] two doors of the label\'s street in the disc: the band for DoorDash\'s dropoff '
     + 'keeps the one the job\'s miles fit, an area, never a door',
     JSON.stringify(gBand && [gBand.lat, gBand.n, gBand.approx, gBand.band,
                              MV.dropPoint(Object.assign({}, tRes, { bandArea: gBand })).approx]),
     JSON.stringify([33.96, 1, true, true, true]));
  var gLad = MV.routeLadder(SQ, [ddPick], { lat: 33.96, lon: -44.545, approx: true, guess: true },
                            'guess');
  eq('[guess] the run car -> pickup -> the guess, said "≈ from DoorDash\'s map"',
     JSON.stringify([gLad.pts.length, gLad.note, MV.ROUTE_NOTES.guess]),
     JSON.stringify([3, '≈ from DoorDash\'s map', '≈ from DoorDash\'s map']));
  eq('[guess] ...a note after the caption the chip keeps whole',
     MV.routeSaid('this pickup is on your way by road', ['trip: ' + gLad.note]),
     'this pickup is on your way by road · trip: ≈ from DoorDash\'s map');
  eq('[guess] ...not said after a refusal already carrying an area\'s words (two rows at 800x480)',
     MV.routeSaid('no pin for 2471 Fable… — too many to be sure · ≈ routed, 10+ within 1.0 mi',
                  ['trip: ' + gLad.note]),
     'no pin for 2471 Fable… — too many to be sure · ≈ routed, 10+ within 1.0 mi');
  eq('[guess] ...and a tail the caption\'s chip carries after itself (ROUTE_TAIL)',
     MV.captionChip('no pin for 2471 Fable… — too many to be sure · ≈ routed, 10+ within 1.0 mi'
                    + ' · trip: ≈ from DoorDash\'s map'),
     'NO PIN · 2471 Fable…, ≈ routed, 10+ within 1.0 mi · trip: ≈ from DoorDash\'s map');

  /* ---- ...held to the card's own miles (the owner's snap of 20 Nov) -----
   *
   * "2 stops (9.8 mi)", the car beside the store, and the label's street
   * answered as ONE door 2.5 mi the wrong way — another street of that name —
   * drawn as the "≈" where a 9.8 mi job cannot end. Invented throughout: the
   * store a block from the Square, "317 Wrenfold Cir" twice, one 2.5 mi due
   * west of the store and one about 9 mi north-east; a stub router whose
   * road is 8% over the crow line, so the far door's road fits the card. */
  var hStore = { lat: 33.9540, lon: -44.5480 };
  var hWest = { lat: 33.9540, lon: -44.5917, name: '317, Wrenfold Circle, Ostley, Vosk County' };
  var hNorth = { lat: 34.0462, lon: -44.4368, name: '317, Wrenfold Circle, Brookvale, Vosk County' };
  var hLabel = '317 Wrenfold Cir';
  var hAsked = [];
  function holdNbx(o) {
    var st = { hits: o.hits, router: o.router || 'up' };
    var nb = new MV.NbxSearch({ gap: 0, bandWait: o.wait, fetch: function (u) {
      hAsked.push(u);
      var body;
      if (/\/search\?/.test(u)) body = { ok: true, cutAt: null, hits: st.hits };
      else if (st.router === 'slow') return new Promise(function () {});
      else if (st.router === 'down') body = { ok: false, unreachable: true, error: 'down' };
      else {
        var pts = decodeURIComponent(u.split('points=')[1]).split(';').map(function (c) {
          var x = c.split(',').map(Number);
          return { lat: x[1], lon: x[0] };
        });
        body = { ok: true, metres: MV.crowMiles(pts[0], pts[1]) * 1.08 * 1609.344, snaps: [3, 3] };
      }
      return Promise.resolve({ ok: !body.unreachable, status: body.unreachable ? 502 : 200,
                               json: function () { return Promise.resolve(body); } });
    } });
    nb.st = st;
    return nb;
  }
  var hCard = dash({ miles: 9.8 });
  var hDisc = MV.guessDisc(hCard, hStore);
  var hSpec = MV.bandTarget(hCard, 'dropoff');
  var hR = MV.dashReach(9.8, 0.2);
  eq('[guess hold] R is the job less the road to the store, its slack bandMiles(R); none for '
     + 'no miles, a road longer than the job past its slack, or a negative road',
     JSON.stringify([+hR.miles.toFixed(2), +hR.slack.toFixed(3), MV.dashReach(null, 0.2),
                     MV.dashReach(2.0, 3.0), MV.dashReach(2.0, -1)]),
     JSON.stringify([9.6, 1.44, null, null, null]));
  eq('[guess hold] ...the one reading advice.js alongRoute makes of the card\'s miles',
     JSON.stringify(require('../advice.js').alongRoute({ pickMi: 0, approachMi: 0.2, cardMi: 9.8,
                                                         afterMi: 0, slackMi: 1.44 }).reachMi),
     JSON.stringify(Math.ceil(MV.dashReach(9.8, 0.2, 1.44).hi * 10) / 10));

  hAsked = [];
  var hBothNb = holdNbx({ hits: [hWest, hNorth] });
  var hBothRes = await hBothNb.place(hLabel, hDisc, {});
  var hBoth = await hBothNb.guessHold(hLabel, hBothRes, hDisc, hSpec, hStore, { left: 24 });
  eq('[guess hold] two streets of the label\'s name in the disc: the one whose road from the '
     + 'store fits the card\'s miles is the "≈", approximate, never a pin',
     JSON.stringify([hBothRes.why, hBoth && hBoth.at, hBoth && hBoth.kept]),
     JSON.stringify(['several', { lat: hNorth.lat, lon: hNorth.lon, name: hNorth.name,
                                  approx: true, guess: true }, 1]));
  eq('[guess hold] ...asked as two-point roads from the store, one for R first',
     hAsked.filter(function (u) { return /\/route\?/.test(u); }).length, 3);

  var hWestNb = holdNbx({ hits: [hWest] });
  var hWestRes = await hWestNb.place(hLabel, hDisc, {});
  var hWestOnly = await hWestNb.guessHold(hLabel, hWestRes, hDisc, hSpec, hStore, { left: 24 });
  eq('[guess hold] the wrong street alone: the search pins it, the card\'s miles refuse it, and '
     + 'the label is not placed',
     JSON.stringify([!!(hWestRes.at), MV.dropPoint(hWestRes) && MV.dropPoint(hWestRes).lat,
                     hWestOnly && hWestOnly.none, hWestOnly && hWestOnly.at,
                     hWestOnly && +hWestOnly.reach.miles.toFixed(1)]),
     JSON.stringify([true, hWest.lat, true, undefined, 9.6]));
  var hSaid = MV.routeSaid('this pickup is on your way by road',
                           ['trip: ' + MV.guessUnplaced(hWestOnly.reach)]);
  eq('[guess hold] ...said why after the caption, and the chip keeps it whole (ROUTE_TAIL)',
     JSON.stringify([hSaid, MV.captionChip('no pin for 2471 Fable… — too many to be sure'
                                           + ' · trip: ' + MV.guessUnplaced(hWestOnly.reach))]),
     JSON.stringify(['this pickup is on your way by road · trip: ≈ label not placed: none ~9.6 '
                     + 'mi from store',
                     'NO PIN · 2471 Fable…, too many to be sure · trip: ≈ label not placed: none '
                     + '~9.6 mi from store']));

  var hNoMiles = await holdNbx({ hits: [hWest] }).guessHold(
    hLabel, hWestRes, hDisc, MV.bandTarget(dash({ miles: null }), 'dropoff'), hStore, { left: 24 });
  var hOneLeg = await holdNbx({ hits: [hWest] }).guessHold(
    hLabel, hWestRes, hDisc, MV.bandTarget(card({ miles: 9.8, legs: 1, hasTotal: false }),
                                           'dropoff'), hStore, { left: 24 });
  eq('[guess hold] no card miles to hold to (none printed, a card of one leg): nothing held, '
     + 'the old point stands',
     JSON.stringify([hNoMiles, hOneLeg, MV.dropPoint(hWestRes).lat]),
     JSON.stringify([null, null, hWest.lat]));
  var hDown = await holdNbx({ hits: [hWest], router: 'down' })
    .guessHold(hLabel, hWestRes, hDisc, hSpec, hStore, { left: 24 });
  var hSlow = await holdNbx({ hits: [hWest], router: 'slow', wait: 30 })
    .guessHold(hLabel, hWestRes, hDisc, hSpec, hStore, { left: 24 });
  var hSpent = await holdNbx({ hits: [hWest] })
    .guessHold(hLabel, hWestRes, hDisc, hSpec, hStore, { left: 0 });
  eq('[guess hold] ...nor with the router down, slow, or the walk\'s road questions spent',
     JSON.stringify([hDown, hSlow, hSpent]), JSON.stringify([null, null, null]));

  /* The cache keeps the search's raw answer, keyed on its text and the
     disc's box; the choice is made again each walk. So a walk that could
     not hold (router down) leaves nothing behind, and the same question
     answered from the cache is held to whatever card asks it. */
  hAsked = [];
  var hCacheNb = holdNbx({ hits: [hWest, hNorth], router: 'down' });
  var hC1res = await hCacheNb.place(hLabel, hDisc, {});
  var hC1 = await hCacheNb.guessHold(hLabel, hC1res, hDisc, hSpec, hStore, { left: 24 });
  hCacheNb.st.router = 'up';
  hCacheNb.st.hits = [hWest];   // ...a NucBox that would now answer the wrong door alone
  var hC2res = await hCacheNb.place(hLabel, hDisc, {});
  var hC2 = await hCacheNb.guessHold(hLabel, hC2res, hDisc, hSpec, hStore, { left: 24 });
  var hShort = dash({ miles: 3.0 });
  var hSdisc = MV.guessDisc(hShort, hStore);
  var hS = await hCacheNb.guessHold(hLabel, await hCacheNb.place(hLabel, hSdisc, {}), hSdisc,
                                    MV.bandTarget(hShort, 'dropoff'), hStore, { left: 24 });
  var hC3 = await hCacheNb.guessHold(hLabel, await hCacheNb.place(hLabel, hDisc, {}), hDisc,
                                     hSpec, hStore, { left: 24 });
  eq('[guess hold] the cache: the label\'s search asked once per box, the choice made each walk '
     + '(router down: nothing; back: the far door), and a short card\'s near door is not kept '
     + 'for the long card after it',
     JSON.stringify([hAsked.filter(function (u) { return /\/search\?/.test(u); }).length,
                     hC1, hC2 && hC2.at && hC2.at.lat, hS && hS.at && hS.at.lat,
                     hC3 && hC3.at && hC3.at.lat]),
     JSON.stringify([2, null, hNorth.lat, hWest.lat, hNorth.lat]));

  ok_('...and a door is read off the first two parts of the name, so the '
      + 'postcode is never taken for the house number',
      MV.hasDoor({ name: '1985, Vosk Parkway, Tellmoor' }, '1985')
      && MV.hasDoor({ name: "McDonald's, 1155, Ruswold Street Northeast" }, '1155')
      && !MV.hasDoor({ name: 'Kestrel Drive, Harrowen, Vosk County, Georgia, 90660' }, '90660'));

  /* ---- the held end by its PLACE (the owner, 17 Oct): pickPlace ----------
   *
   * Asked only after a door search came back 'nodoor' (above). A candidate is
   * the end when it is a named feature and not a road, its own name is the
   * place as read — close, not loose — and it is inside the disc. */
  var NAMED = [
    ['Wrenfield Parking Deck', 'Wrenfield Parking Deck', true, 'the same name'],
    ['WRENFIELD PARKING DECK.', 'Wrenfield Parking Deck', true, 'case and a mark'],
    ['Wrenfield Parking-Deck', 'Wrenfield Parking Deck', true, 'a hyphen for a space'],
    ["Wren's Deck", 'Wrens Deck', true, 'an apostrophe'],
    ['Fable & Wren Deck', 'Fable and Wren Deck', true, '"&" for "and"'],
    ['Fable Parking Dec', 'Fable Parking Deck', true,
     'the last letter lost to the icons, as the reader read it on 17 Oct'],
    ['Wrenfie1d Parking Deck', 'Wrenfield Parking Deck', true, 'a 1 for an l inside a word'],
    ['Wrenfield Parkinq Deck', 'Wrenfield Parking Deck', true, 'one letter changed'],
    ['Wrenfield Deck', 'Wrenfield Parking Deck', false, 'a word missing'],
    ['Wrenfield Parking Deck North', 'Wrenfield Parking Deck', false, 'a word added'],
    ['Wrenfeld Parkinq Deck', 'Wrenfield Parking Deck', false, 'two words each a letter out'],
    ['Wrnfeld Parking Deck', 'Wrenfield Parking Deck', false, 'one word two letters out'],
    ['Wrenfeild Parking Deck', 'Wrenfield Parking Deck', false, 'two letters swapped'],
    ['Wrnfiedl Parking Deck', 'Wrenfield Parking Deck', false, 'a letter lost and two swapped'],
    ['Wrenfiel Parking Deck', 'Wrenfield Parking Deck', true, 'one letter lost inside a word'],
    ['Parking Deck Wrenfield', 'Wrenfield Parking Deck', false, 'the words in another order'],
    ['Wrenfield Deck 2', 'Wrenfield Deck 3', false, 'another number'],
    ['Lot 1A', 'Lot 1B', false, 'a lot number one letter out'],
    ['Deck 1200', 'Deck 1300', false, 'a long number one digit out'],
    ['Gate 105', 'Gate Los', false, 'a number never read as letters'],
    ['Lot A Deck', 'Lot B Deck', false, 'a one-letter word changed'],
    ['Ab', 'Ab', false, 'under four letters'],
    ['', 'Wrenfield Parking Deck', false, 'nothing read']
  ];
  NAMED.forEach(function (c) {
    eq('placeNamed: ' + c[3] + ' (' + JSON.stringify(c[0]) + ' / ' + JSON.stringify(c[1])
       + ') is ' + (c[2] ? '' : 'not ') + 'the place', MV.placeNamed(c[0], c[1]), c[2]);
  });
  var deck = hitsOf(FAKE.DECK)[0];
  eq('namedFeature: an amenity with a name of its own is a named feature, a road, a bare '
     + 'house number and a building with no name are not',
     JSON.stringify([deck, hitsOf(FAKE.QUARRY)[0], hitsOf(FAKE.VOSK_1985)[2],
                     hitsOf(FAKE.VOSK_1985)[0]].map(MV.namedFeature)),
     JSON.stringify([true, false, false, false]));
  eq('placeQuery: the place as read, its spacing closed up and its edges\' marks off; under '
     + 'four letters is nothing to ask',
     JSON.stringify([MV.placeQuery('  Wrenfield   Parking Deck &'), MV.placeQuery('A &'),
                     MV.placeQuery(null)]),
     JSON.stringify(['Wrenfield Parking Deck', null, null]));
  var byPlace = MV.pickPlace([deck], d30, 'Wrenfield Parking Deck', null);
  eq('pickPlace: the deck of that name inside a 3.0 mi card is the end, by place',
     JSON.stringify([byPlace.at && [byPlace.at.lat, byPlace.at.lon], byPlace.by]),
     JSON.stringify([[33.9712, -44.5288], 'place']));
  eq('...a road of the place\'s name is not, nor is a deck of another name',
     JSON.stringify([MV.pickPlace(hitsOf(FAKE.QUARRY), d30, 'Quarry Hall', null).why,
                     MV.pickPlace([deck], d30, 'Wrenfield Deck', null).why]),
     JSON.stringify(['noplace', 'noplace']));
  eq('...the road beside it in one answer is passed over, and the deck pinned',
     (MV.pickPlace(hitsOf(FAKE.QUARRY).concat([deck]), d30, 'Wrenfield Parking Deck', null).at
      || {}).lat, 33.9712);
  var d50 = MV.discFor(card({ miles: 5.0 }));
  var lantern = MV.pickPlace(hitsOf(FAKE.LANTERN), d50, 'Lantern Parking Deck', null);
  eq('...one outside the disc is refused, and saying how far it was',
     JSON.stringify([lantern.at, lantern.why, (lantern.nearest || 0).toFixed(1)]),
     JSON.stringify([null, 'none', '6.9']));
  var twin = { lat: 33.99, lon: -44.53, name: 'Wrenfield Parking Deck, Harrowen',
               kind: 'amenity', called: 'Wrenfield Parking Deck' };
  eq('...two of that name inside that are not one place are refused',
     MV.pickPlace([deck, twin], d30, 'Wrenfield Parking Deck', null).why, 'several');
  eq('...a list cut at the limit proves nothing, and no disc is no answer',
     JSON.stringify([MV.pickPlace([deck], d30, 'Wrenfield Parking Deck', 10).why,
                     MV.pickPlace([deck], null, 'Wrenfield Parking Deck', null).at]),
     JSON.stringify(['capped', null]));
  eq('...in words that say the street was found and not the door or the place',
     MV.nbxRefusal({ at: null, why: 'noplace', n: 1 }, d30, '4821 Kestrel Dr', 'held'),
     'no pin for 4821 Kestrel Dr — street found, not the door or place');

  /* The door asked again with its type word left out (streetRetry; the
     owner's 17 Oct evening snap, "1830 <Name> Creek Cts SW" answered with
     nothing). Invented streets throughout (tests/fake-nucbox.js, Tansy Creek). */
  var RETRY = [
    ['1830 Tansy Creek Cts SW, Harrowen', '1830 Tansy Creek SW', 'court', 'an unusual plural and a quadrant'],
    ['1830 Tansy Creek Ct, Harrowen', '1830 Tansy Creek', 'court', 'no quadrant'],
    ['12A Birch Hollow Dr. NE, Harrowen', '12A Birch Hollow NE', 'drive', 'a lettered house and a stop after the type'],
    ['100 Court St, Harrowen', '100 Court', 'street', 'a name that is itself a type word'],
    ['100 Main SW, Harrowen', null, null, 'no type word to leave out'],
    ['100 Ct SW, Harrowen', null, null, 'nothing in front of the type but the house'],
    ['Tansy Creek Cts SW, Harrowen', null, null, 'no house number: no door to ask for'],
    ['100 N Ct, Harrowen', null, null, 'only a quadrant letter in front of the type']
  ];
  RETRY.forEach(function (c) {
    var again = MV.streetRetry(MV.searchPlan(c[0]));
    eq('streetRetry: ' + c[3] + ' (' + JSON.stringify(c[0]) + ')',
       JSON.stringify(again ? [again.street, again.retry.type, again.house, again.door] : null),
       JSON.stringify(c[1] ? [c[1], c[2], MV.searchPlan(c[0]).house, true] : null));
  });
  eq('streetType: every spelling of a court is one family, and a name is none',
     JSON.stringify(['Cts', 'ct', 'Court', 'COURTS', 'Crt', 'Ct.', 'Creek'].map(MV.streetType)),
     JSON.stringify(['court', 'court', 'court', 'court', 'court', 'court', null]));
  var tansy = MV.streetRetry(MV.searchPlan('1830 Tansy Creek Cts SW, Harrowen'));
  function fits(name) { return MV.retryFits({ name: name }, tansy); }
  eq('retryFits: the same name with the type in any spelling or none, and a quadrant or none, '
     + 'is the street; another type, another name, another number\'s place in the name is not',
     JSON.stringify([
       fits('1830, Tansy Creek Court Southwest, Harrowen'),
       fits('1830, Tansy Creek Ct SW, Harrowen'),
       fits('1830, Tansy Creek Courts, Harrowen'),
       fits('1830, Tansy Creek Southwest, Harrowen'),
       fits('Clubhouse, 1830, Tansy Creek Court Southwest, Harrowen'),
       fits('1830, Tansy Creek Drive Southwest, Harrowen'),
       fits('1830, Tansy Creek Court Extension, Harrowen'),
       fits('1830, North Tansy Creek Court, Harrowen'),
       fits('1830, Tansy Court, Harrowen'),
       fits('Tansy Creek Court Southwest, Harrowen')]),
     JSON.stringify([true, true, true, true, true, false, false, false, false, true]));
  var d50r = MV.discFor(card({ miles: 5.0 }));
  var both = MV.pickRetry(hitsOf(FAKE.TANSY_1830), d50r, tansy, null);
  eq('pickRetry: of the Court\'s door and the Drive\'s same number, both inside a 5.0 mi card, '
     + 'the Court\'s is the door',
     JSON.stringify([both.at && [both.at.lat, both.at.lon], both.n]),
     JSON.stringify([[33.98, -44.57], 1]));
  eq('...where pickInDisc alone would call the two "several"',
     MV.pickInDisc(hitsOf(FAKE.TANSY_1830), d50r, tansy, null).why, 'several');
  var drive = MV.pickRetry(hitsOf(FAKE.TANSY_2040),
                           d50r, MV.streetRetry(MV.searchPlan('2040 Tansy Creek Cts SW, Harrowen')), null);
  eq('...and the Drive\'s door alone is never the Court\'s',
     JSON.stringify([drive.at, drive.why]), JSON.stringify([null, 'none']));
  eq('...a cut list proves nothing, and the street alone is not the door',
     JSON.stringify([MV.pickRetry(hitsOf(FAKE.TANSY_1830), d50r, tansy, 10).why,
                     MV.pickRetry([{ lat: 33.98, lon: -44.57,
                                     name: 'Tansy Creek Court Southwest, Harrowen' }],
                                  d50r, tansy, null).why]),
     JSON.stringify(['capped', 'nodoor']));
  var far = { lat: 34.3, lon: -44.2, name: 'Tansy Creek Court' };
  var near = { lat: 33.97, lon: -44.53, name: 'Tansy Creek Court' };
  eq('retryWanted: nothing answered, or nothing inside, or the street only outside the disc; '
     + 'never the street inside, several, capped, or a pin',
     JSON.stringify([
       MV.retryWanted({ at: null, why: 'none' }, [], d50r),
       MV.retryWanted({ at: null, why: 'none' }, [far], d50r),
       MV.retryWanted({ at: null, why: 'nodoor' }, [far], d50r),
       MV.retryWanted({ at: null, why: 'nodoor' }, [far, near], d50r),
       MV.retryWanted({ at: null, why: 'several' }, [near, near], d50r),
       MV.retryWanted({ at: null, why: 'capped' }, [], d50r),
       MV.retryWanted({ at: { lat: 1, lon: 1 } }, [near], d50r)]),
     JSON.stringify([true, true, true, false, false, false, false]));
  var first = { at: null, why: 'none' };
  eq('afterRetry: the retry\'s answer when it pinned or found the street, else the first\'s',
     JSON.stringify([MV.afterRetry(first, { at: { lat: 1 } }).at,
                     MV.afterRetry(first, { at: null, why: 'nodoor' }).why,
                     MV.afterRetry(first, { at: null, why: 'none', nearest: 9 }) === first,
                     MV.afterRetry(first, { at: null, why: 'unreachable' }) === first,
                     MV.afterRetry(first, null) === first]),
     JSON.stringify([{ lat: 1 }, 'nodoor', true, true, true]));

  /* The door asked again with a directional inside its name the other way
     (dirRetry; the owner's 20 Oct fault, "810 <A> West <B> Parkway" found as
     the road and not the door). Invented streets (tests/fake-nucbox.js,
     Ardley W Corwin Parkway). */
  var DIRS = [
    ['810 Ardley West Corwin Parkway, Tellmoor, GA 90744', '810 Ardley W Corwin Parkway',
     ['ardley', 'w', 'corwin'], 'a middle initial spelled out'],
    ['810 Ardley W Corwin Pkwy, Tellmoor', '810 Ardley West Corwin Pkwy',
     ['ardley', 'w', 'corwin'], 'a middle initial as its letter'],
    ['Outback Steakhouse (810 Ardley West Corwin Parkway)', '810 Ardley W Corwin Parkway',
     ['ardley', 'w', 'corwin'], 'a store\'s bracketed door'],
    ['810 Ardley Corwin Pkwy Northwest, Tellmoor', '810 Ardley Corwin Pkwy NW',
     ['ardley', 'corwin'], 'a quadrant spelled out last'],
    ['810 Ardley N Corwin Pkwy NW, Tellmoor', '810 Ardley North Corwin Pkwy Northwest',
     ['ardley', 'n', 'corwin'], 'both, each the other way'],
    ['810 West Tolls Ferry Rd, Solvane', null, null, 'only the name\'s opening word'],
    ['810 Ardley West Corwin, Tellmoor', null, null, 'no type word after the name'],
    ['810 N W Pkwy, Tellmoor', null, null, 'no name word that is not a directional'],
    ['Ardley West Corwin Parkway, Tellmoor', null, null, 'no house number'],
    ['4821 Kestrel Dr, Harrowen', null, null, 'no directional anywhere']
  ];
  DIRS.forEach(function (c) {
    var d = MV.dirRetry(MV.searchPlan(c[0]));
    eq('dirRetry: ' + c[3] + ' (' + JSON.stringify(c[0]) + ')',
       JSON.stringify(d ? [d.street, d.retry.name, d.retry.dirs, d.house] : null),
       JSON.stringify(c[1] ? [c[1], c[2], true, '810'] : null));
  });
  eq('dirFlip: every directional both ways, and a name none',
     JSON.stringify(['West', 'w', 'W.', 'NW', 'northwest', 'South', 'e', 'Tilmoore'].map(MV.dirFlip)),
     JSON.stringify(['W', 'West', 'West', 'Northwest', 'NW', 'S', 'East', null]));
  var ard = MV.dirRetry(MV.searchPlan('810 Ardley West Corwin Parkway, Tellmoor'));
  function dfits(name) { return MV.retryFits({ name: name }, ard); }
  eq('retryFits (directional): the name with West or W, the type in any spelling or none, '
     + 'a quadrant or none; another type, a dropped initial, another letter is not',
     JSON.stringify([dfits('810, Ardley W Corwin Parkway Northwest, Tellmoor'),
                     dfits('810, Ardley West Corwin Pkwy, Tellmoor'),
                     dfits('810, Ardley W Corwin NW, Tellmoor'),
                     dfits('810, Ardley W Corwin Circle Northwest, Tellmoor'),
                     dfits('810, Ardley Corwin Parkway, Tellmoor'),
                     dfits('810, Ardley E Corwin Parkway, Tellmoor')]),
     JSON.stringify([true, true, true, false, false, false]));
  var d50d = MV.discFor(card({ miles: 5.0 }));
  var d10d = MV.discFor(card({ miles: 1.0 }));
  var ardDoor = MV.pickRetry(hitsOf(FAKE.ARDLEY_810), d50d, ard, null);
  eq('pickRetry (directional): the door 3.1 mi out inside a 5.0 mi card',
     JSON.stringify(ardDoor.at && [ardDoor.at.lat, ardDoor.at.lon]), JSON.stringify([33.99, -44.58]));
  eq('...outside a 1.0 mi card refused, the Circle\'s 812 never the Parkway\'s, the road alone '
     + 'not the door',
     JSON.stringify([MV.pickRetry(hitsOf(FAKE.ARDLEY_810), d10d, ard, null).why,
                     MV.pickRetry(hitsOf(FAKE.ARDLEY_812), d50d,
                                  MV.dirRetry(MV.searchPlan('812 Ardley West Corwin Parkway, X')),
                                  null).why,
                     MV.pickRetry(hitsOf(FAKE.ARDLEY_ROAD), d50d, ard, null).why]),
     JSON.stringify(['none', 'none', 'nodoor']));
  var roadIn = hitsOf(FAKE.ARDLEY_ROAD);
  eq('dirWanted: only the street found inside the disc and not the door; never outside, none, '
     + 'several, capped, a pin, or no disc',
     JSON.stringify([MV.dirWanted({ at: null, why: 'nodoor' }, roadIn, d50d),
                     MV.dirWanted({ at: null, why: 'nodoor' }, [far], d50d),
                     MV.dirWanted({ at: null, why: 'none' }, roadIn, d50d),
                     MV.dirWanted({ at: null, why: 'several' }, roadIn, d50d),
                     MV.dirWanted({ at: null, why: 'capped' }, roadIn, d50d),
                     MV.dirWanted({ at: { lat: 1, lon: 1 } }, roadIn, d50d),
                     MV.dirWanted({ at: null, why: 'nodoor' }, roadIn, null)]),
     JSON.stringify([true, false, false, false, false, false, false]));
  eq('afterDir: the retry\'s answer only when it pinned; its street alone leaves the first\'s',
     JSON.stringify([MV.afterDir(first, { at: { lat: 1 } }).at,
                     MV.afterDir(first, { at: null, why: 'nodoor' }) === first,
                     MV.afterDir(first, { at: null, why: 'unreachable' }) === first,
                     MV.afterDir(first, null) === first]),
     JSON.stringify([{ lat: 1 }, true, true, true]));

  /* A word after the type that is no quadrant (unknownTail; the owner's snap
     of 30 Oct, "3344 <Name> Brook Way NUP" not inside the card's reach): the
     door is asked once more with that word left out, by the type retry and
     the directional retry alike. Invented streets (Tansy Creek, Ardley). */
  var TAILS = [
    ['1830 Tansy Creek Ct NUP, Harrowen', '1830 Tansy Creek Ct', 'NUP', 'a slipped quadrant after the type'],
    ['1830 Tansy Creek Ct Xq, Harrowen', '1830 Tansy Creek Ct', 'Xq', 'any short word of letters'],
    ['1830 Tansy Creek Ct NW, Harrowen', null, null, 'a quadrant is no unknown word'],
    ['1830 Tansy Creek Ct Dr, Harrowen', null, null, 'nor a type'],
    ['1830 Tansy Creek Ct 12, Harrowen', null, null, 'nor a number'],
    ['1830 Tansy Creek NUP, Harrowen', null, null, 'nor a word after no type'],
    ['1830 Ct NUP, Harrowen', null, null, 'nor a type with no name in front'],
    // A designator is part of the road's name, not a slip (review of 6 Nov;
    // invented): "1450 Tansy Springs Rd Ext" asked as "1450 Tansy Springs Rd"
    // took the base road's 1450 — another road, and the GPS drop armed on it.
    ['1450 Tansy Springs Rd Ext, Belvan', null, null, 'nor a road\'s extension'],
    ['1450 Tansy Springs Rd Conn, Belvan', null, null, 'nor a connector'],
    ['1450 Tansy Springs Rd Spur, Belvan', null, null, 'nor a spur'],
    ['1450 Tansy Springs Hwy Byp, Belvan', null, null, 'nor a bypass'],
    ['1450 Tansy Springs Hwy Alt, Belvan', null, null, 'nor an alternate'],
    ['1450 Tansy Springs Hwy Bus, Belvan', null, null, 'nor a business route']
  ];
  TAILS.forEach(function (c) {
    var again = MV.streetRetry(MV.searchPlan(c[0]));
    var tail = again && again.retry.tail ? [again.street, again.retry.tail] : null;
    eq('streetRetry (a word after the type): ' + c[3] + ' (' + JSON.stringify(c[0]) + ')',
       JSON.stringify(tail), JSON.stringify(c[1] ? [c[1], c[2]] : null));
  });
  eq('streetRetry/dirRetry: no second question at all for a road with a designator after its '
     + 'type (Ext), with a quadrant too, or with a directional in its name',
     JSON.stringify([MV.streetRetry(MV.searchPlan('1450 Tansy Springs Rd Ext, Belvan')),
                     MV.dirRetry(MV.searchPlan('1450 Tansy Springs Rd Ext, Belvan')),
                     MV.streetRetry(MV.searchPlan('1450 Tansy Springs Rd Ext NW, Belvan')),
                     MV.dirRetry(MV.searchPlan('810 Ardley West Corwin Pkwy Ext, X'))]),
     JSON.stringify([null, null, null, null]));
  // ...and retryFits, by itself, never takes a road without the designator
  // the asked line printed (a retry built another way still cannot land on
  // the base road).
  var extPlan = { house: '1450', retry: { name: ['tansy', 'springs'], type: 'road', quadrant: null,
                                          keep: ['ext'] } };
  eq('retryFits: a hit on the base road is not the extension\'s door; the extension\'s is',
     JSON.stringify([MV.retryFits({ name: '1450, Tansy Springs Road, Belvan, GA' }, extPlan),
                     MV.retryFits({ name: '1450, Tansy Springs Road Extension, Belvan, GA' },
                                  extPlan),
                     MV.retryFits({ name: '1450, Tansy Springs Rd Ext, Belvan, GA' }, extPlan)]),
     JSON.stringify([false, true, true]));
  var nup = MV.streetRetry(MV.searchPlan('1830 Tansy Creek Ct NUP, Harrowen'));
  var nupDir = MV.dirRetry(MV.searchPlan('1830 Tansy Creek Ct NUP, Harrowen'));
  eq('dirRetry: a word after the type left out is a second question by itself; with a '
     + 'directional in the name, both',
     JSON.stringify([nupDir && nupDir.street,
                     (MV.dirRetry(MV.searchPlan('810 Ardley West Corwin Parkway NUP, X')) || {}).street]),
     JSON.stringify(['1830 Tansy Creek Ct', '810 Ardley W Corwin Parkway']));
  eq('pickRetry (a word after the type): the Court\'s door is found, the Drive\'s never',
     JSON.stringify([[nup, nupDir].map(function (pl) {
                       var at = MV.pickRetry(hitsOf(FAKE.TANSY_1830), d50r, pl, null).at;
                       return at && [at.lat, at.lon];
                     }), MV.pickRetry(hitsOf(FAKE.TANSY_2040), d50r, nup, null).why]),
     JSON.stringify([[[33.98, -44.57], [33.98, -44.57]], 'none']));

  /* The door by the one street the street index says the name as read is
     (the owner's 19 Oct night fault, "1106 <Name> Ln" read "<Nam..>r").
     Invented streets throughout (tests/fake-nucbox.js, Pelarons Lane). */
  var tam = MV.searchPlan('1106 Pelaror, Harrowen');
  eq('nameAsked: the street less its house number; none for no door or no letters',
     JSON.stringify([MV.nameAsked(tam), MV.nameAsked(MV.searchPlan('12A Birch Hollow Dr NE, X')),
                     MV.nameAsked(MV.searchPlan('Pelaror, Harrowen')),
                     MV.nameAsked(MV.searchPlan('1106 7, Harrowen')), MV.nameAsked(null)]),
     JSON.stringify(['Pelaror', 'Birch Hollow Dr NE', null, null, null]));
  var one = { names: ['Pelarons Lane'], how: 'cut', among: 1 };
  var tr = MV.nameRetry(tam, one);
  eq('nameRetry: the house number and the index\'s one street, held to its name and type',
     JSON.stringify(tr && [tr.street, tr.house, tr.door, tr.retry]),
     JSON.stringify(['1106 Pelarons Lane', '1106', true,
                     { name: ['pelarons'], type: 'lane', quadrant: null }]));
  eq('...and none where the index named no one street, two, a bad answer, or the name asked',
     JSON.stringify([MV.nameRetry(tam, { names: [], among: 0 }),
                     MV.nameRetry(tam, { names: ['Pelarons Lane'], among: 2 }),
                     MV.nameRetry(tam, { names: [7], among: 1 }), MV.nameRetry(tam, null),
                     MV.nameRetry(tam, { names: ['pelaror'], among: 1 }),
                     MV.nameRetry(MV.searchPlan('Pelaror, Harrowen'), one)]),
     JSON.stringify([null, null, null, null, null, null]));
  eq('...and a street with no type word is asked by its name alone, no retry words',
     JSON.stringify(MV.nameRetry(tam, { names: ['Broadway'], among: 1 })),
     JSON.stringify({ kind: 'street', street: '1106 Broadway', door: true, house: '1106' }));
  var d50n = MV.discFor(card({ miles: 5.0 }));
  var tamHits = hitsOf(FAKE.PELARONS_1106);
  var lane = MV.pickNamed(tamHits, d50n, tr, null);
  eq('pickNamed: the door on the one street, inside the disc',
     JSON.stringify(lane.at && [lane.at.lat, lane.at.lon]), JSON.stringify([33.9752, -44.5601]));
  eq('...the same number on a street of a like name is not it, nor a door outside the disc, '
     + 'nor the street alone, nor a cut list',
     JSON.stringify([MV.pickNamed([{ lat: 33.9752, lon: -44.5601,
                                     name: '1106, Pelarons Lane Court, Harrowen' }], d50n, tr, null).why,
                     MV.pickNamed(tamHits, MV.discFor(card({ miles: 1.0 })), tr, null).why,
                     MV.pickNamed([{ lat: 33.9752, lon: -44.5601, name: 'Pelarons Lane, Harrowen' }],
                                  d50n, tr, null).why,
                     MV.pickNamed(tamHits, d50n, tr, 10).why]),
     JSON.stringify(['none', 'none', 'nodoor', 'capped']));
  var none1 = { at: null, why: 'none' };
  eq('nameWanted: the street as printed not inside the reach and the type retry, if any, '
     + 'neither pinned nor found the street; never with no disc, the street inside, or a pin',
     JSON.stringify([MV.nameWanted(none1, [], d50n, null),
                     MV.nameWanted(none1, [], d50n, { at: null, why: 'none' }),
                     MV.nameWanted(none1, [], d50n, { at: null, why: 'nodoor' }),
                     MV.nameWanted(none1, [], d50n, { at: { lat: 1, lon: 1 } }),
                     MV.nameWanted(none1, [], null, null),
                     MV.nameWanted({ at: null, why: 'nodoor' }, [near], d50n, null),
                     MV.nameWanted({ at: null, why: 'several' }, [near, near], d50n, null),
                     MV.nameWanted({ at: { lat: 1, lon: 1 } }, [near], d50n, null)]),
     JSON.stringify([true, true, false, false, false, false, false, false]));

  /* A list cut at the limit proves nothing about what is inside the disc. */
  var sb = hitsOf(FAKE.STARBUCKS.slice(0, 10));
  var sbOne = MV.pickInDisc(sb, d30, MV.searchPlan('Starbucks'), null);
  eq('ten candidates with one inside a 3.0 mi card would pin that one if the '
     + 'list were whole', sbOne.at && sbOne.at.lat, 33.9671);
  var sbCut = MV.pickInDisc(sb, d30, MV.searchPlan('Starbucks'), 10);
  eq('...and cut at the limit, it is refused: "only one fits" is not proven',
     JSON.stringify([sbCut.at, sbCut.why, sbCut.n]), JSON.stringify([null, 'capped', 10]));
  eq('...nor is "none fits" of a cut list',
     MV.pickInDisc(sb.slice(1), d30, MV.searchPlan('Starbucks'), 10).why, 'capped');
  eq('...in words that say there were too many to be sure',
     MV.nbxRefusal(sbCut, d30, 'Starbucks', 'new'),
     'no pin for Starbucks — too many to be sure · the NucBox lists 10 at most');
  eq('a question the rig refused is said as a bug',
     MV.nbxRefusal({ at: null, why: 'refused', error: 'refused: limit' }, d30, 'X', 'new'),
     'no pin for X — a bug: the rig refused the question');

  /* The road figure's two refusals, at their bounds, off a stub of the relay. */
  function stubRoad(by, direct, snapBy, snapDirect) {
    return new MV.NbxSearch({ gap: 0, fetch: function (u) {
      var three = decodeURIComponent(u).split(';').length === 3;
      return Promise.resolve({ ok: true, status: 200, json: function () {
        return Promise.resolve(three ? { ok: true, metres: by, snaps: snapBy || [3, 3, 3] }
                                     : { ok: true, metres: direct, snaps: snapDirect || [3, 3] });
      } });
    } });
  }
  var P1 = { lat: 33.95, lon: -44.55 }, P2 = { lat: 33.96, lon: -44.54 }, P3 = { lat: 33.97, lon: -44.53 };
  eq('a road detour a hair below zero (-0.037 mi) is the panel\'s 0.0 and stands',
     ((await stubRoad(1000, 1060).detour(P1, P2, P3)).miles || 0).toFixed(3), '-0.037');
  eq('...past the rounding (-0.062 mi) the router took different roads, and no '
     + 'figure is stated', JSON.stringify(await stubRoad(1000, 1100).detour(P1, P2, P3)),
     JSON.stringify({ why: 'otherroads' }));
  eq('a point the router moved 321 m (under 0.2 mi) to reach a road leaves the figure',
     typeof (await stubRoad(3000, 2000, [3, 321, 3]).detour(P1, P2, P3)).miles, 'number');
  function stubLine(snaps, line) {
    return new MV.NbxSearch({ gap: 0, fetch: function () {
      return Promise.resolve({ ok: true, status: 200, json: function () {
        return Promise.resolve({ ok: true, metres: 1000, snaps: snaps, line: line });
      } });
    } });
  }
  var L2 = [[33.95, -44.55], [33.95, -44.54], [33.96, -44.54]];
  eq('a run whose road starts 321 m from a pin is drawn along it',
     JSON.stringify(await stubLine([3, 321], L2).runLine([P1, P2])), JSON.stringify(L2));
  eq('...and one 323 m off (past SNAP_MI) is not: that road starts somewhere else',
     await stubLine([3, 323], L2).runLine([P1, P2]), null);
  eq('...nor one from a server that sends no shape (from before it)',
     await stubLine([3, 3]).runLine([P1, P2]), null);
  eq('the road detour carries no line from a server that sends none',
     (await stubRoad(3000, 2000).detour(P1, P2, P3)).line, null);
  eq('...and one moved 323 m (over 0.2 mi) refuses it, on either route',
     JSON.stringify([await stubRoad(3000, 2000, [3, 323, 3]).detour(P1, P2, P3),
                     await stubRoad(3000, 2000, null, [323, 3]).detour(P1, P2, P3)]),
     JSON.stringify([{ why: 'snap' }, { why: 'snap' }]));

  /* The answers kept: at most NBX_KEEP, the least recently asked going
     first. They were kept for the page's life, and the panel's page lives
     for the shift. N + 1 distinct questions, the first asked again before
     the last, off a stub that counts what reaches it. */
  var asked = 0;
  var kept = new MV.NbxSearch({ gap: 0, fetch: function () {
    asked++;
    return Promise.resolve({ ok: true, status: 200, json: function () {
      return Promise.resolve({ ok: true, hits: [] });
    } });
  } });
  ok_('a number of answers to keep is set (%r)'.replace('%r', MV.NBX_KEEP),
      MV.NBX_KEEP > 0 && MV.NBX_KEEP < 1000);
  await kept.get('/search?q=0');
  for (var ki = 1; ki < MV.NBX_KEEP; ki++) await kept.get('/search?q=' + ki);
  await kept.get('/search?q=0');
  await kept.get('/search?q=' + MV.NBX_KEEP);
  eq('N + 1 distinct questions leave at most N answers kept',
     Object.keys(kept.cache).length, MV.NBX_KEEP);
  ok_('...the least recently asked let go, and the one asked again kept',
      !Object.prototype.hasOwnProperty.call(kept.cache, '/search?q=1')
      && Object.prototype.hasOwnProperty.call(kept.cache, '/search?q=0'));
  asked = 0;
  await kept.get('/search?q=0');
  await kept.get('/search?q=1');
  eq('...so the kept one is answered from memory and the dropped one asked again',
     asked, 1);

  /* Two orders in the car by road (NbxSearch.detourOrders), off a stub
     router whose road is the straight line, so the figures are
     MV.detourOrders' and the question is only what is said of them — and
     every question the relay is asked counted by its points. */
  function crowRouter(sizes) {
    return new MV.NbxSearch({ gap: 0, fetch: function (u) {
      var pts = decodeURIComponent(u).split('points=')[1].split(';').map(function (x) {
        var ll = x.split(',');
        return { lat: Number(ll[1]), lon: Number(ll[0]) };
      });
      sizes.push(pts.length);
      var m = 0;
      for (var k = 0; k + 1 < pts.length; k++) m += MV.crowMiles(pts[k], pts[k + 1]) * 1609.344;
      return Promise.resolve({ ok: true, status: 200, json: function () {
        return Promise.resolve({ ok: true, metres: m, snaps: pts.map(function () { return 0; }) });
      } });
    } });
  }
  var SQ2r = { lat: 33.95, lon: -44.55 }, N2r = { lat: 34.05, lon: -44.55 },
      E2r = { lat: 33.95, lon: -44.40 }, P2r = { lat: 34.0, lon: -44.56 };
  var sizes = [];
  var cr = crowRouter(sizes);
  var twoWays = await cr.detourOrders(SQ2r, P2r, [[N2r, E2r], [E2r, N2r]]);
  var oneWay = await cr.detourOrders(SQ2r, P2r, [[N2r, E2r]]);
  eq('cross-app orderings that disagree give no figure by road either; one known order '
     + 'gives one, and every question to the relay is three points at most',
     JSON.stringify([twoWays, (oneWay.miles || 0).toFixed(2), Object.keys(oneWay).join(','),
                     Math.max.apply(null, sizes)]),
     JSON.stringify([{ why: 'order' }, '0.09', 'miles,hi,line,gap,run', 3]));
  // ...and where the orderings agree, the least's leg and run, not the
  // first's (22 Dec 2026), the same as the straight-line figure's.
  var nearCar = { lat: 33.9505, lon: -44.5505 };
  var agreeRoad = await crowRouter([]).detourOrders(SQ2r, nearCar, [[E2r, N2r], [N2r, E2r]]);
  var agreeCrow = MV.detourOrders(SQ2r, nearCar, [[E2r, N2r], [N2r, E2r]]);
  eq('two orderings that agree by road: the run and gap drawn are the least\'s ('
     + agreeCrow.run + ')',
     JSON.stringify([agreeRoad.run, agreeRoad.gap]),
     JSON.stringify([agreeCrow.run, agreeCrow.gap.gap]));

  /* Which gap the road figure put the new pickup in (`gap`), for Map view
     to number the stops by: detourThrough's own answer over the same
     points, off a router whose road is the straight line. */
  var thruRoad = await crowRouter([]).detour(SQ2r, P2r, E2r, [N2r]);
  var thruCrow = MV.detourThrough(SQ2r, P2r, [N2r], E2r);
  eq('the road figure says which gap of the run it chose, the one detourThrough chose '
     + 'over the same points (' + thruCrow.gap + ')',
     JSON.stringify([thruRoad.gap, (await crowRouter([]).detour(SQ2r, P2r, E2r)).gap]),
     JSON.stringify([thruCrow.gap, 0]));
  eq('...and with two orders the first run\'s', oneWay.gap,
     MV.detourOrders(SQ2r, P2r, [[N2r, E2r]]).gap.gap);

  /* Two walks on one NbxSearch: live.html's card line asks the figure's
     questions as a card comes up (wayWalk), and Map view asks the same ones
     in the same words if it is opened while those are out. A question in
     flight is asked once and both askers get its answer; two different
     questions asked at once still go out `gap` apart. */
  var twoAsk = { sent: [], clock: { t: 5000 } };
  var shared = new MV.NbxSearch({ gap: 100,
    now: function () { return twoAsk.clock.t; },
    sleep: function (ms) { twoAsk.clock.t += ms; return Promise.resolve(); },
    fetch: function (u) {
      twoAsk.sent.push({ u: u, at: twoAsk.clock.t });
      return new Promise(function (r) { setTimeout(r, 5); }).then(function () {
        return { ok: true, status: 200, json: function () {
          return Promise.resolve({ ok: true, metres: 1000, snaps: [0, 0] }); } };
      });
    } });
  var both = await Promise.all([shared.road([P1, P2]), shared.road([P1, P2])]);
  eq('one question asked by two walks at once is sent once, and both get its answer',
     JSON.stringify([twoAsk.sent.length, both[0].metres, both[1].metres]),
     JSON.stringify([1, 1000, 1000]));
  twoAsk.sent = [];
  await Promise.all([shared.road([P1, P3]), shared.road([P2, P3])]);
  eq('...and two questions asked at once go out the gap apart, not together',
     twoAsk.sent.length === 2 && twoAsk.sent[1].at - twoAsk.sent[0].at, 100);

  /* The card's line (MV.wayLine): the caption's answer, said in one line. */
  var cantBy = { said: "no pin for McDonald's — none fit the card · within 0.6 mi of you, "
                       + 'nearest 1.2 mi' };
  eq('a figure the caption calls on your way is ON THE WAY, the figure as the caption '
     + 'writes it, and the ends',
     JSON.stringify(MV.wayLine({ said: 'this pickup is on your way by road',
                                 fig: { lo: 0.43, hi: 0.43, road: true, onWay: true } },
                               'same-side')),
     JSON.stringify({ kind: 'on', call: 'ON THE WAY',
                      parts: ['+0.4 road mi', 'same side of town'], keep: 1,
                      said: 'this pickup is on your way by road', lo: 0.43, hi: 0.43 }));
  eq('...past the cut OUT OF THE WAY, in straight-line miles where the caption had them, '
     + 'its range kept and "ends elsewhere" said',
     JSON.stringify(MV.wayLine({ said: '+3.1–3.4 mi out of your way — straight lines, not roads',
                                 fig: { lo: 3.12, hi: 3.37, road: false, onWay: false } },
                               'elsewhere').parts),
     JSON.stringify(['+3.1–3.4 mi', 'ends elsewhere']));
  eq('...the call is the caption\'s own decision, not worked out again: a figure the '
     + 'caption put past the cut is OUT OF THE WAY whatever its number',
     MV.wayLine({ said: 'x', fig: { lo: 0.2, hi: 0.2, road: true, onWay: false } }).call,
     'OUT OF THE WAY');
  eq('...a road figure a hair below zero is +0.0, never "+-0.0"',
     MV.wayLine({ said: 'x', fig: { lo: -0.037, hi: -0.037, road: true, onWay: true } }).parts[0],
     '+0.0 road mi');
  eq('...and no ends said where the pair line has none (its ENDS ? chip says that)',
     MV.wayLine({ said: 'x', fig: { lo: 1, hi: 1, road: true, onWay: false } }, null).parts.length,
     1);
  eq('a refusal is CAN\'T TELL with the caption\'s own chip for its reason, its state '
     + 'kept whole and what it is about the part that may be cut',
     JSON.stringify(MV.wayLine(cantBy, 'same-side')),
     JSON.stringify({ kind: 'cant', call: 'CAN\'T TELL',
                      parts: ['NO PIN', 'McDonald\'s, none fit the card'], keep: 1,
                      said: cantBy.said }));
  eq('...less the "NO FIGURE · " CAN\'T TELL already says',
     JSON.stringify(MV.wayLine({ said: 'order of stops unknown — no figure' }).parts),
     JSON.stringify(['order of stops unknown']));
  eq('...and a refusal only the card makes keeps its own chip',
     JSON.stringify(MV.wayLine({ said: 'whole sentence',
                                 chip: 'NUCBOX DOWN · ⛶ Map looks it up' }).parts),
     JSON.stringify(['NUCBOX DOWN', '⛶ Map looks it up']));
  /* The refusals that still number the stops (the owner, 22 Dec 2026): a
     yardstick's Early look, kind of card and add-on, this card's or the held
     order's, and nothing else — not a wrong pin, a NO PIN, a card with no
     distance. */
  eq('the stops are numbered under the yardstick\'s Early look, kind of card and add-on '
     + 'refusals only, this card\'s or the held order\'s',
     JSON.stringify([
       MV.yardRefusal('this kind of card may not count the drive to the pickup — no yardstick yet'),
       MV.yardRefusal('an Early look card may not measure from your car — no yardstick yet'),
       MV.yardRefusal('an add-on card prints only what it adds — no yardstick yet'),
       MV.yardRefusal('the order in your car is a kind of card with no yardstick yet for its end'),
       MV.yardRefusal('this card states no distance to check the pickup pin against'),
       MV.yardRefusal('wrong pin for Velvet Ovenworks — 9.1 mi from you, past the card\'s 2.0 mi'),
       MV.yardRefusal('no pin for Velvet Ovenworks — none fit the card'),
       MV.yardRefusal(null)]),
     JSON.stringify([true, true, true, true, false, false, false, false]));
  /* The caption with a card up (the owner's snaps of 22 Dec 2026): a leading
     yardstick chip of this card's goes, the card printing it at that moment;
     what follows it stays; kept whole with no card up or nothing after it. */
  var yardCap = MV.captionChip('this kind of card may not count the drive to the pickup — '
                               + 'no yardstick yet · trip: ≈ from DoorDash\'s map');
  eq('a card up drops the caption\'s leading yardstick chip and keeps the run\'s words',
     JSON.stringify([yardCap, MV.chipWithCard(yardCap, true), MV.chipWithCard(yardCap, false)]),
     JSON.stringify(['UNCHECKED · card may not count the drive · trip: ≈ from DoorDash\'s map',
                     'trip: ≈ from DoorDash\'s map',
                     'UNCHECKED · card may not count the drive · trip: ≈ from DoorDash\'s map']));
  eq('...and keeps it with nothing after it, the held order\'s, or another chip',
     JSON.stringify([MV.chipWithCard('UNCHECKED · card may not count the drive', true),
                     MV.chipWithCard('UNCHECKED · your order\'s kind of card · trip: x', true),
                     MV.chipWithCard('NO PIN · Velvet Ovenworks, none fit the card', true),
                     MV.chipWithCard(null, true)]),
     JSON.stringify(['UNCHECKED · card may not count the drive',
                     'UNCHECKED · your order\'s kind of card · trip: x',
                     'NO PIN · Velvet Ovenworks, none fit the card', null]));
  /* The stops in the order the car calls at them (MV.stopOrder), the new
     pickup in the gap the figure chose: what Map view writes on the pins. */
  eq('stops are numbered in visiting order with the new pickup in its slot: before '
     + 'the only stop, between two, before the end of three',
     JSON.stringify([MV.stopOrder(1, 0), MV.stopOrder(2, 1), MV.stopOrder(3, 2)]),
     JSON.stringify([{ pickup: 1, stops: [2] }, { pickup: 2, stops: [1, 3] },
                     { pickup: 3, stops: [1, 2, 4] }]));
  eq('...and nothing is numbered for a gap the run does not have, or none',
     JSON.stringify([MV.stopOrder(2, 2), MV.stopOrder(2, null), MV.stopOrder(2, 0.5),
                     MV.stopOrder(0, 0)]),
     JSON.stringify([null, null, null, null]));
  eq('a card with its walk still out is said to be checking, with nothing to open',
     JSON.stringify(MV.wayLine({ pending: true })),
     JSON.stringify({ kind: 'wait', call: 'CHECKING THE ROUTE', parts: [], keep: 0, said: '' }));

  /* Through the real server.js and the fake NucBox. */
  /* A numberless street's stretch, kept inside the disc (MV.stretchInDisc).
     Lines are [[lat, lon], ...], as the street index sends them. */
  var d1 = MV.discFor(card({ miles: 0.5 }));                  // 1.0 mi round the Square
  var across = [[[SQ.lat, -44.60], [SQ.lat, -44.50]]];         // through it, ends far out
  var runs = MV.clipToDisc(across, d1);
  var ends = runs.length === 1 ? [runs[0][0], runs[0][runs[0].length - 1]] : [];
  ok_('a segment with both ends outside the disc is kept for the part through it, '
      + 'cut at the edge (' + ends.map(function (p) { return MV.crowMiles(SQ, p).toFixed(4); }) + ')',
      ends.length === 2 && ends.every(function (p) {
        var d = MV.crowMiles(SQ, p);
        return d <= 1.0 && d > 0.999;
      }));
  var inOut = [[[SQ.lat, -44.5499], [SQ.lat, -44.53], [SQ.lat + 0.001, -44.53],
                [SQ.lat + 0.001, -44.5499]]];                  // out east and back
  eq('...and a line that leaves the disc and comes back is two runs, never a '
     + 'chord across the outside', MV.clipToDisc(inOut, d1).length, 2);
  var lark = [[[33.948, -44.565], [33.948, -44.56], [33.948, -44.552]],
              [[33.88, -44.47], [33.88, -44.46]]];             // the fixture's Larkspur
  var d3 = MV.discFor(card({ miles: 3.0 }));
  var st3 = MV.stretchInDisc(lark, d3, SQ, 'Larkspur Parkway Southeast');
  eq('a stretch is pinned at its point nearest the car — here its east end',
     st3.at && [st3.at.lat, st3.at.lon, st3.at.nearestOf].join(','), '33.948,-44.552,true');
  eq('...and with the car at its west end, there: the pin is the car\'s, not the street\'s',
     (MV.stretchInDisc(lark, d3, { lat: 33.948, lon: -44.58 }, 'L').at || {}).lon, -44.565);
  eq('...carrying the part of the street inside the disc, for the figure along it',
     JSON.stringify(st3.at && st3.at.stretch), JSON.stringify([lark[0]]));
  var st94 = MV.stretchInDisc(lark, d94, SQ, 'L');
  eq('two stretches of one name 6.4 mi apart, both inside a 9.4 mi card, are two '
     + 'streets, refused', JSON.stringify([st94.at, st94.why, st94.n]),
     JSON.stringify([null, 'several', 2]));
  var stOut = MV.stretchInDisc([lark[1]], d3, SQ, 'L');
  eq('...and a stretch wholly outside the disc is none, with how far it was',
     [stOut.why, stOut.nearest && stOut.nearest.toFixed(1)].join(','), 'none,6.8');

  /* The figure to a numberless street (MV.stretchSpan): the detour at every
     point of its stretch in the disc, stated only where it is one answer.
     The cases are q8v/nearest.js's, where the figure was measured to the
     pin nearest the car: a street running 8 mi north-south a mile east of
     the car, in a 6.5 mi disc, showed true +1.5 as +0.6, true +0.7 as "on
     your way" and true +0.4 as +5.1. */
  var CAR = { lat: 33.95, lon: -44.55 };
  function mi(eastMi, northMi) {
    return { lat: CAR.lat + northMi / 69.0,
             lon: CAR.lon + eastMi / (69.0 * Math.cos(CAR.lat * Math.PI / 180)) };
  }
  function road(x0, y0, x1, y1) {
    var line = [];
    for (var k = 0; k <= 80; k++) {
      var q = mi(x0 + (x1 - x0) * k / 80, y0 + (y1 - y0) * k / 80);
      line.push([q.lat, q.lon]);
    }
    return [line];
  }
  function spanOf(lines, discMi, pickAt, truth) {
    var dsc = { at: CAR, miles: discMi, card: discMi, corrected: false };
    var pin = MV.stretchInDisc(lines, dsc, CAR, 'S').at;
    var sp = MV.stretchSpan(CAR, pickAt, pin);
    return { sp: sp, pinFig: MV.detour(CAR, pickAt, pin), truth: MV.detour(CAR, pickAt, truth) };
  }
  var longRoad = road(1, -4, 1, 4);
  var cases = [spanOf(longRoad, 6.5, mi(1, 0.5), mi(1, -3)),
               spanOf(longRoad, 6.5, mi(1, 0.2), mi(1, 3)),
               spanOf(longRoad, 6.5, mi(0.5, 3), mi(1, 3))];
  eq('a figure to the pin nearest the car was wrong by up to five miles: true '
     + '+1.5, +0.7, +0.4 against the pin\'s',
     cases.map(function (c) { return c.truth.toFixed(1) + '/' + c.pinFig.toFixed(1); }).join(' '),
     '1.5/0.6 0.7/0.2 0.4/5.1');
  eq('...and each is refused now: the figure along the street runs from 0.0 to as '
     + 'much as 5.9, not one answer',
     cases.map(function (c) { return c.sp.stated + ' ' + c.sp.lo.toFixed(1) + '-' + c.sp.hi.toFixed(1); })
       .join(', '), 'false 0.0-1.5, false 0.0-1.1, false 0.0-5.9');
  eq('...in words that lead with the refusal and say how long the street runs in '
     + 'the card', MV.spanRefusal(cases[0].sp, 'Long St', 'held'),
     'no figure for Long St — the street runs 8.0 mi in its card');
  eq('...or this card\'s', MV.spanRefusal(cases[0].sp, 'Long St', 'new'),
     'no figure for Long St — the street runs 8.0 mi in the card');
  var short6 = spanOf(road(-0.3, 2, 0.3, 2), 4, mi(1, 0), mi(-0.2, 2));
  eq('a 0.6 mi street whose figure goes from +1.1 to +1.4 along it is stated, as that '
     + 'range, with the truth (+1.3) inside it',
     [short6.sp.stated, short6.sp.lo.toFixed(1), short6.sp.hi.toFixed(1),
      short6.truth >= short6.sp.lo && short6.truth <= short6.sp.hi].join(','),
     'true,1.1,1.4,true');
  eq('...and no words to refuse it with', MV.spanRefusal(short6.sp, 'S', 'new'), null);
  var wide15 = spanOf(road(-0.75, 2, 0.75, 2), 4, mi(1, 0), mi(0.6, 2));
  eq('the same street 1.5 mi long goes from +0.9 to +1.5: half a mile or more apart '
     + 'is refused', [wide15.sp.stated, wide15.sp.lo.toFixed(1), wide15.sp.hi.toFixed(1)].join(','),
     'false,0.9,1.5');
  var onWay = spanOf(road(-0.15, 3, 0.15, 3), 4, mi(0, 1), mi(0.1, 3));
  eq('a short street straight ahead is "on your way" from every point of it',
     [onWay.sp.stated, onWay.sp.hi < MV.ON_WAY_MI].join(','), 'true,true');
  // A held end on a street 2 mi ahead, the pickup 1 mi ahead: the figure
  // is 0 where the street crosses the way straight on, and grows either side.
  function heldOn(x0, x1) {
    return { lat: 0, lon: 0, stretch: [[[mi(x0, 2).lat, mi(x0, 2).lon],
                                        [mi(x1, 2).lat, mi(x1, 2).lon]]] };
  }
  // The cut "on your way" is said under. A span across it is refused even
  // when it is narrow: "on your way" at one end and not at the other.
  var straddle = MV.stretchSpan(CAR, mi(0, 1), heldOn(2, 3));
  eq('a figure from +0.4 to +0.6 is refused: "on your way" at one end, not the other',
     [straddle.stated, straddle.lo.toFixed(1), straddle.hi.toFixed(1)].join(','),
     'false,0.4,0.6');
  // ...and measured at every point, not at the ends: a street 6 mi long
  // crossing the way has its least, 0, in the middle, where both its ends
  // are +0.6. Measured at its ends it was +0.6 at both, stated as one figure.
  var across = MV.stretchSpan(CAR, mi(0, 1), heldOn(-3, 3));
  eq('...and measured along the street, not at its ends: one crossing the way ahead '
     + 'has its least, 0.0, in the middle, so it is refused',
     [across.stated, across.lo.toFixed(1), across.hi.toFixed(1)].join(','), 'false,0.0,0.6');
  eq('no stretch at either end is no span: the figure is the pins\' own',
     MV.stretchSpan(CAR, mi(0, 1), mi(0, 2)), null);
  // ...and with the held order's restaurant still ahead, the figure at every
  // point of the street is MV.detourThrough's: the run car -> restaurant ->
  // that point, the new pickup in its best gap. Worked out here at a
  // thousand points along the street, not by stretchSpan's own sampling.
  // The restaurant 2 mi west of the car, the new pickup 1 mi east, the end a
  // street 2 mi long 2 mi ahead: before the restaurant is the better gap at
  // the street's east end and after it at the west, so both are in the range.
  var restAt = mi(-2, 0), pickAt = mi(1, 0);
  var heldSt = heldOn(-1, 1);
  var thruSpan = MV.stretchSpan(CAR, pickAt, heldSt, [restAt]);
  var thruLo = Infinity, thruHi = -Infinity, thruGaps = {};
  for (var ti = 0; ti <= 1000; ti++) {
    var tp = mi(-1 + 2 * ti / 1000, 2);
    var tt = MV.detourThrough(CAR, pickAt, [restAt], tp);
    thruLo = Math.min(thruLo, tt.miles); thruHi = Math.max(thruHi, tt.miles);
    thruGaps[tt.gap] = true;
  }
  ok_('a numberless held end with the restaurant ahead: the range along the street is '
      + 'the figure through the restaurant at every point of it, both gaps among them ('
      + Object.keys(thruGaps).join('+') + ': ' + thruSpan.lo.toFixed(3)
      + '-' + thruSpan.hi.toFixed(3) + ' against ' + thruLo.toFixed(3) + '-'
      + thruHi.toFixed(3) + ')',
      Object.keys(thruGaps).length === 2
      && Math.abs(thruSpan.lo - thruLo) < 0.005 && Math.abs(thruSpan.hi - thruHi) < 0.005);
  var noRest = MV.stretchSpan(CAR, pickAt, heldSt);
  ok_('...which is not the range measured to the street alone (' + noRest.lo.toFixed(2)
      + '-' + noRest.hi.toFixed(2) + ')',
      Math.abs(noRest.lo - thruSpan.lo) > 0.1 && Math.abs(noRest.hi - thruSpan.hi) > 0.1);

  /* The words for a corner. */
  eq('a corner whose streets meet twice in the card',
     MV.nbxRefusal({ why: 'corners', n: 2 }, d3, 'Juniper Cir…', 'new'),
     'no pin for Juniper Cir… — 2 corners fit the card · within 3 mi of you');
  eq('...and that do not meet in it, with the nearest meeting',
     MV.nbxRefusal({ why: 'nomeet', nearest: 1.21 }, d3, 'X', 'held'),
     'no pin for X — none fit its card · within 3 mi, nearest 1.2 mi');
  eq('...and with no fix at all', MV.nbxRefusal({ why: 'nomeet', nearest: null }, null, 'X', 'new'),
     'no pin for X — its streets do not meet');
  eq('...and that run together', MV.nbxRefusal({ why: 'together', n: 1 }, d3, 'X', 'new'),
     'no pin for X — its streets run together');
  eq('...and that names a street the NucBox does not hold',
     MV.nbxRefusal({ why: 'nostreet' }, d3, 'X', 'new'),
     'no pin for X — a street name not on the NucBox');
  eq('...and that is not two names', MV.nbxRefusal({ why: 'notwo' }, d3, 'X', 'new'),
     'no pin for X — not two street names');
  eq('a stretch too long to send', MV.nbxRefusal({ why: 'long', n: 8000 }, d3, 'X', 'new'),
     'no pin for X — street too long to be sure · the NucBox sends 8000 points at most');
  // A corner list the index cut at its limit, off a stub of the relay.
  var cutCorner = await new MV.NbxSearch({ gap: 0, fetch: function () {
    return Promise.resolve({ ok: true, status: 200, json: function () {
      return Promise.resolve({ ok: true, a: { names: ['A'] }, b: { names: ['B'] },
                               meets: [], cutAt: 50 });
    } });
  } }).place('A St & B St, Town', d3, { streets: true });
  eq('...and a corner list cut at its limit is too many to be sure, not "none meet"',
     [cutCorner.why, cutCorner.n].join(','), 'capped,50');

  var fake = await new Promise(function (r) { FAKE.start(r); });
  var fb = 'http://127.0.0.1:' + fake.port;
  // The NucBox's own server.js holding the street index of the fixture
  // streets (tests/streets.test.js), made by the real exporter from
  // osmium's OPL.
  var idx = streetIndex();
  var nuc = await startServer({ NUCBOX_STREETS_FILE: idx.file });
  var nucShort = await startServer({ NUCBOX_STREETS_FILE: idx.file,
                                     NUCBOX_STREETS_POINTS_MAX: '5' });
  var on = await startServer({ NUCBOX_SEARCH: fb, NUCBOX_ROUTER: fb, NUCBOX_STREETS: nuc.base });
  var onShort = await startServer({ NUCBOX_SEARCH: fb, NUCBOX_STREETS: nucShort.base });
  var off = await startServer({});
  var down = await startServer({ NUCBOX_SEARCH: 'http://127.0.0.1:9',
                                 NUCBOX_ROUTER: 'http://127.0.0.1:9',
                                 NUCBOX_STREETS: 'http://127.0.0.1:9' });
  try {
    function via(srv) { return function (u) { return fetch(srv.base + u); }; }
    eq('with nothing set the page is told none is, and does what it always did',
       JSON.stringify(await MV.nbxSettings(via(off))),
       JSON.stringify({ search: false, route: false, streets: false }));
    eq('...and set, all three', JSON.stringify(await MV.nbxSettings(via(on))),
       JSON.stringify({ search: true, route: true, streets: true }));
    eq('...and a server that cannot be reached is none, not a page that stops',
       JSON.stringify(await MV.nbxSettings(function () { return Promise.reject(new Error('x')); })),
       JSON.stringify({ search: false, route: false, streets: false }));

    var nbx = new MV.NbxSearch({ base: on.base + '/api/nbx' });
    var got = await nbx.place("McDonald's", MV.discFor(card({ miles: 3.0 })));
    eq('through the server, a 3.0 mi card\'s McDonald\'s is the one 2.1 mi north',
       got.at && [got.at.lat, got.at.lon].join(','), '33.983,-44.5499');
    got = await nbx.place("McDonald's (Harrowen Sq)", d94);
    eq('...and a 9.4 mi card\'s is refused as two that disagree',
       [got.why, got.n].join(','), 'several,2');
    var n0 = fake.asked.length;
    got = await nbx.place('Gloamwood Pkwy SE, Solvane', d94);
    var sent = fake.asked.slice(n0).join(' ');
    ok_('"Gloamwood Pkwy SE, Solvane" is pinned in Hollowmere, where OSM has it',
        got.at && /Hollowmere/.test(got.at.name));
    ok_('...asked as the street alone, the town left at home (' + sent + ')',
        /street=Gloamwood%20Pkwy%20SE&/.test(sent) && !/Solvane/i.test(sent)
        && !/city=/.test(sent));
    got = await nbx.place("Jimmy John's (1985 Vosk Parkway NW)", d94);
    ok_('a bracketed door is pinned at 1985, Vosk Parkway, Tellmoor — the postal '
        + 'town on the card was never asked', got.at && /^1985, Vosk Parkway, Tellmoor/.test(got.at.name));
    got = await nbx.place('4821 Kestrel Dr, Harrowen', d94);
    eq('through the server, a door the NucBox answers with only its street is '
       + 'refused as the street', [got.at, got.why].join(','), ',nodoor');
    // ...and with the place the phone printed for it (the held end's, the
    // owner's rule of 17 Oct): asked by name, alone, inside the disc.
    n0 = fake.asked.length;
    got = await nbx.place('4821 Kestrel Dr, Harrowen', d94, { place: 'Wrenfield Parking Deck' });
    sent = fake.asked.slice(n0).join(' ');
    eq('through the server, the door not held and its place given, the place is pinned',
       JSON.stringify([got.at && got.at.lat, got.by]), JSON.stringify([33.9712, 'place']));
    // (The door's own question was answered from the caches: asked above.)
    ok_('...asked after the door, as the place alone inside the disc\'s box, bounded ('
        + sent + ')',
        /^\/search\?format=jsonv2&limit=10&q=Wrenfield%20Parking%20Deck&viewbox=[-0-9.,%C]+&bounded=1$/
          .test(sent) && !/Harrowen/.test(sent));
    got = await nbx.place('4821 Kestrel Dr, Harrowen', d94, { place: 'Quarry Hall' });
    eq('...a road of that name is refused, in the place\'s words',
       [got.at, got.why].join(','), ',noplace');
    got = await nbx.place('1985 Vosk Parkway, Tellmoor', MV.discFor(card({ miles: 2.0 })),
                          { place: 'Wrenfield Parking Deck' });
    eq('...a door found outside the disc is that refusal, the place not asked in its stead '
       + '(the deck is inside a 2.0 mi card, the door 3.4 mi out)',
       [got.at, got.why, got.by].join(','), ',none,');
    n0 = fake.asked.length;
    got = await nbx.place('1985 Vosk Parkway, Tellmoor', d94, { place: 'Wrenfield Parking Deck' });
    eq('...and a door the NucBox holds is pinned by the door, the place never asked',
       JSON.stringify([!!got.at, got.by || null,
                       fake.asked.slice(n0).filter(function (u) { return /q=/.test(u); }).length]),
       JSON.stringify([true, null, 0]));
    got = await nbx.place('Starbucks', MV.discFor(card({ miles: 3.0 })));
    eq('...and twelve Starbucks cut at ten, one inside a 3.0 mi card, are too many '
       + 'to be sure', [got.at, got.why, got.n].join(','), ',capped,10');
    got = await nbx.place('X'.repeat(121), d94);
    eq('...and a question the relay refuses is a bug said with its reason, not a '
       + 'NucBox that is down', [got.why, got.error].join(' | '),
       'refused | q must be 1 to 120 printable characters');
    n0 = fake.asked.length;
    got = await nbx.place('Birch Ln & Kestrel Dr, Ruswold', d94);
    eq('a cross street is refused without asking anybody',
       [got.why, fake.asked.length - n0].join(','), 'cross,0');

    // The door printed "...Cts SW", answered with nothing; asked once more
    // with the type left out, and the Court's door pinned, not the Drive's.
    var d50t = MV.discFor(card({ miles: 5.0 }));
    n0 = fake.asked.length;
    got = await nbx.place('1830 Tansy Creek Cts SW, Harrowen', d50t);
    sent = fake.asked.slice(n0);
    eq('through the server, a door printed with an unusual type is found with the type left '
       + 'out, at the door on the same street (' + sent.join(' ') + ')',
       JSON.stringify([got.at && [got.at.lat, got.at.lon], sent.map(function (u) {
         return decodeURIComponent(/street=([^&]*)/.exec(u)[1]);
       })]),
       JSON.stringify([[33.98, -44.57], ['1830 Tansy Creek Cts SW', '1830 Tansy Creek SW']]));
    n0 = fake.asked.length;
    got = await new MV.NbxSearch({ base: on.base + '/api/nbx' })
      .place('1830 Tansy Creek Cts SW, Harrowen', d50t);
    eq('...and asked again by another page, both questions come from the server\'s cache',
       JSON.stringify([!!got.at, fake.asked.length - n0]), JSON.stringify([true, 0]));
    got = await nbx.place('2040 Tansy Creek Cts SW, Harrowen', d50t);
    eq('...a door of that number on another type of street is not the door: the first '
       + 'refusal stands', [got.at, got.why].join(','), ',none');
    n0 = fake.asked.length;
    got = await nbx.place('4821 Kestrel Dr, Harrowen', MV.discFor(card({ miles: 4.0 })));
    eq('...and a street the NucBox found inside the disc is never asked again: the type '
       + 'word was not the trouble', [got.why, fake.asked.length - n0].join(','), 'nodoor,1');
    n0 = fake.asked.length;
    got = await nbx.place('1830 Tansy Creek Cts SW, Harrowen', null);
    eq('...and with no disc, no retry', fake.asked.slice(n0).filter(function (u) {
      return /Tansy%20Creek%20SW/.test(u);
    }).length, 0);

    // The 20 Oct fault, invented: "810 <A> West <B> Parkway" answered as the
    // road inside the disc and not the door; asked once more with "W".
    n0 = fake.asked.length;
    got = await nbx.place('810 Ardley West Corwin Parkway, Tellmoor, GA 90744', d50t);
    sent = fake.asked.slice(n0);
    eq('through the server, a door printed with its directional spelled out is found with it '
       + 'as its letter (' + sent.join(' ') + ')',
       JSON.stringify([got.at && [got.at.lat, got.at.lon], sent.map(function (u) {
         return decodeURIComponent(/street=([^&]*)/.exec(u)[1]);
       })]),
       JSON.stringify([[33.99, -44.58], ['810 Ardley West Corwin Parkway',
                                         '810 Ardley W Corwin Parkway']]));
    n0 = fake.asked.length;
    got = await new MV.NbxSearch({ base: on.base + '/api/nbx' })
      .place('Outback Steakhouse (810 Ardley West Corwin Parkway)', d50t);
    eq('...a store\'s bracketed door the same, both questions from the server\'s cache',
       JSON.stringify([got.at && got.at.lat, fake.asked.length - n0]), JSON.stringify([33.99, 0]));
    got = await nbx.place('812 Ardley West Corwin Parkway, Tellmoor', d50t);
    eq('...a house of that number on the Circle is not the Parkway\'s door: the road stands',
       [got.at, got.why].join(','), ',nodoor');
    got = await nbx.place('810 Ardley West Corwin Parkway, Tellmoor', MV.discFor(card({ miles: 1.0 })));
    eq('...nor the door outside a 1.0 mi card, the road inside it',
       [got.at, got.why].join(','), ',nodoor');

    // The 19 Oct night fault, invented: a door filed "1106 Pelaror", which
    // the search answers with nothing; the street index (the fake's, by the
    // real streets.js) says the one street that read is, and the door is
    // asked by its name. Only with the street index set (opts.streets).
    var named = await startServer({ NUCBOX_SEARCH: fb, NUCBOX_STREETS: fb });
    try {
      var nbxN = new MV.NbxSearch({ base: named.base + '/api/nbx' });
      n0 = fake.asked.length;
      got = await nbxN.place('1106 Pelaror, Harrowen', d50t, { streets: true });
      sent = fake.asked.slice(n0).map(decodeURIComponent);
      eq('through the server, a door filed under a name read short is found by the one street '
         + 'the index says it is, and says by which (' + sent.join(' ') + ')',
         JSON.stringify([got.at && [got.at.lat, got.at.lon], got.asked, sent.map(function (u) {
           return /[?&](?:street|name)=([^&]*)/.exec(u)[1];
         })]),
         JSON.stringify([[33.9752, -44.5601], '1106 Pelarons Lane',
                         ['1106 Pelaror', 'Pelaror', '1106 Pelarons Lane']]));
      ok_('...the index asked as /api/streets/named with the disc\'s box, the town left home',
          /^\/api\/streets\/named\?name=Pelaror&box=[-0-9.,]+$/.test(sent[1]));
      n0 = fake.asked.length;
      got = await new MV.NbxSearch({ base: named.base + '/api/nbx' })
        .place('1106 Pelaror, Harrowen', d50t, { streets: true });
      eq('...and asked again by another page, all three come from the server\'s cache',
         JSON.stringify([!!got.at, fake.asked.length - n0]), JSON.stringify([true, 0]));
      n0 = fake.asked.length;
      got = await nbxN.place('1106 Brindler, Harrowen', d50t, { streets: true });
      sent = fake.asked.slice(n0).map(decodeURIComponent);
      eq('...a read two near streets can be is neither: the first refusal stands, and no door '
         + 'is asked by either name', JSON.stringify([got.at, got.why, sent.filter(function (u) {
           return /Brindle(wood|ton)/.test(u);
         })]), JSON.stringify([null, 'none', []]));
      got = await nbxN.place('1106 Pelaror, Harrowen', MV.discFor(card({ miles: 1.0 })),
                             { streets: true });
      eq('...the door found outside a 1.0 mi card is refused as before',
         [got.at, got.why].join(','), ',none');
      n0 = fake.asked.length;
      got = await nbxN.place('1106 Pelaror, Harrowen', d50t);
      eq('...and without the street index set, the index is never asked',
         JSON.stringify([got.why, fake.asked.slice(n0).filter(function (u) {
           return /named/.test(u);
         }).length]), JSON.stringify(['none', 0]));
      got = await nbxN.place('1106 Pelaror, Harrowen', null, { streets: true });
      eq('...nor with no disc', got.asked, undefined);

      // The owner's snap of 2 Nov 16:31, invented, through the server: a
      // DoorDash stops card's store door "164 Wrenley Pkwy" under "Lark Owl
      // Grill", the road "Ossian W Wrenley Parkway Northwest" in the index,
      // no house on it in the search, and two looser answers that disagree.
      // The card is no yardstick ("2 stops (3.0 mi)", one leg, no total), so
      // its disc is the sixty-mile one, as the snap's was.
      var ddDisc = MV.discFor(card({ miles: 3.0, hasTotal: false, legs: 1 }));
      var WR = '164 Wrenley Pkwy, Harrowen, GA 90666';
      var ofSent = function (from) {
        return fake.asked.slice(from).map(decodeURIComponent).map(function (u) {
          var m = /^\/api\/streets\/(\w+)\?name=([^&]*)/.exec(u) || /[?&](q|street)=([^&]*)/.exec(u);
          return m ? m[1] + ' ' + m[2] : u;
        });
      };
      eq('[store] the disc is the card\'s sixty miles', ddDisc && ddDisc.miles, 60);
      // The rule's own parts, off the fake's answers.
      var wrPlan = MV.searchPlan(WR);
      eq('[store] what the index is asked: the street less its number, ending in a type (a '
         + 'quadrant after it allowed), with a name word before it',
         JSON.stringify([MV.tailAsked(wrPlan), MV.tailAsked(MV.searchPlan('9 Wrenley Pkwy NW, X')),
                         MV.tailAsked(MV.searchPlan('1106 Pelaror, X')),
                         MV.tailAsked(MV.searchPlan('Wrenley Pkwy, X'))]),
         JSON.stringify(['Wrenley Pkwy', 'Wrenley Pkwy NW', null, null]));
      eq('[store] the store asked by its name, never a street or a corner',
         JSON.stringify([MV.storeQuery('Lark Owl Grill'), MV.storeQuery('164 Wrenley Pkwy'),
                         MV.storeQuery('Ab'), MV.storeQuery(null)]),
         JSON.stringify(['Lark Owl Grill', null, null, null]));
      eq('[store] asked after any refusal, never after a NucBox down or a refused question',
         JSON.stringify(['several', 'none', 'nodoor', 'capped', 'unreachable', 'refused']
           .map(function (w) { return MV.tailWanted({ at: null, why: w }); })
           .concat([MV.tailWanted({ at: { lat: 1, lon: 1 } })])),
         JSON.stringify([true, true, true, true, false, false, false]));
      var wrAns = { names: ['Ossian W Wrenley Parkway Northwest'], how: 'tail', among: 1,
                    lines: [[[33.96, -44.56], [33.96, -44.53]]], cutAt: null };
      eq('[store] the door by the full name only for ONE street found by the tail',
         JSON.stringify([(MV.tailRetry(wrPlan, wrAns) || {}).street,
                         MV.tailRetry(wrPlan, Object.assign({}, wrAns, { among: 2, names: [] })),
                         MV.tailRetry(wrPlan, Object.assign({}, wrAns, { how: 'exact' }))]),
         JSON.stringify(['164 Ossian W Wrenley Parkway Northwest', null, null]));
      var sa = function (list, ans, cut) {
        var r = MV.pickStoreAlong(hitsOf(list), ddDisc, list[0].name, ans || wrAns, cut);
        return r.at ? r.by : r.why;
      };
      eq('[store] pickStoreAlong: one along, two along, one off, one along and one off, a list '
         + 'cut, no shape sent',
         JSON.stringify([sa(FAKE.LARK_GRILL), sa(FAKE.FABLE_PIZZA), sa(FAKE.KESTREL_TACOS),
                         sa(FAKE.WREN_DELI), sa(FAKE.LARK_GRILL, null, 10),
                         sa(FAKE.LARK_GRILL, Object.assign({}, wrAns, { lines: [], cutAt: 8000 }))]),
         JSON.stringify(['store', 'several', 'offstreet', 'store', 'capped', 'offstreet']));
      var twice = FAKE.LARK_GRILL.concat([Object.assign({}, FAKE.LARK_GRILL[0],
                                                        { lat: '33.9613000', category: 'building' })]);
      eq('[store] ...a restaurant mapped twice, its node and its building 11 m apart, is one place',
         sa(twice), 'store');
      eq('[store] ...and not inside the reach is not along the street that is',
         MV.pickStoreAlong(hitsOf(FAKE.LARK_GRILL), MV.discFor(card({ lat: 33.92, miles: 1.0 })),
                           'Lark Owl Grill', wrAns, null).why, 'offstreet');
      eq('[store] the box the name is asked in: the street\'s shape, ALONG_M (' + MV.ALONG_M
         + ' m, chosen) wider, inside the disc\'s box, to the hundredth; none with no shape',
         JSON.stringify([MV.alongBox(wrAns, ddDisc), MV.alongBox({ lines: [] }, ddDisc)]),
         JSON.stringify(['-44.57,33.97,-44.52,33.95', null]));
      n0 = fake.asked.length;
      got = await nbxN.place(WR, ddDisc, { streets: true });
      eq('[store] with no store\'s name (a dropoff, or a card with none) the refusal is as today: '
         + '"2 found and they disagree", and nothing more is asked',
         JSON.stringify([got.at, got.why, ofSent(n0)]),
         JSON.stringify([null, 'several', ['street 164 Wrenley Pkwy']]));
      n0 = fake.asked.length;
      got = await nbxN.place(WR, ddDisc, { streets: true, store: 'Lark Owl Grill' });
      eq('[store] with the store\'s name, the street printed short is asked of the index (the '
         + 'door asked again by the one full name it knows by the tail, and not there), and the '
         + 'one place of that name along its street is the pin, by the store',
         JSON.stringify([got.at && [got.at.lat, got.at.lon], got.by, ofSent(n0)]),
         JSON.stringify([[33.9612, -44.545], 'store',
                         ['tail Wrenley Pkwy', 'street 164 Ossian W Wrenley Parkway Northwest',
                          'q Lark Owl Grill']]));
      ok_('...the name asked in the box round the street\'s own shape, not the disc\'s (' +
          fake.asked[fake.asked.length - 1] + ')',
          /viewbox=-44\.57%2C33\.97%2C-44\.52%2C33\.95&bounded=1$/.test(
            fake.asked[fake.asked.length - 1]));
      n0 = fake.asked.length;
      got = await new MV.NbxSearch({ base: named.base + '/api/nbx' })
        .place(WR, ddDisc, { streets: true, store: 'Lark Owl Grill' });
      eq('[store] ...and another page\'s same question is the server\'s cache',
         JSON.stringify([!!got.at, fake.asked.length - n0]), JSON.stringify([true, 0]));
      got = await nbxN.place(WR, ddDisc, { store: 'Lark Owl Grill' });
      eq('[store] ...without the street index set, never asked', got.why, 'several');
      // Two branches along the street; one off it; one along and one off.
      var pz = await nbxN.place('180 Wrenley Pkwy, Harrowen', ddDisc,
                                { streets: true, store: 'Fable Pizza' });
      var tc = await nbxN.place('190 Wrenley Pkwy, Harrowen', ddDisc,
                                { streets: true, store: 'Kestrel Tacos' });
      var dl = await nbxN.place('200 Wrenley Pkwy, Harrowen', ddDisc,
                                { streets: true, store: 'Wren Hollow Deli' });
      eq('[store] two places of the name along the street are none, one off the street is none '
         + '(the door search\'s refusal stands), and one along it beside one off it is the pin',
         JSON.stringify([[pz.at, pz.why], [tc.at, tc.why], dl.at && [dl.at.lat, dl.at.lon]]),
         JSON.stringify([[null, 'none'], [null, 'none'], [33.9603, -44.548]]));
      n0 = fake.asked.length;
      got = await nbxN.place('212 Wrenley Pkwy, Harrowen', ddDisc,
                             { streets: true, store: 'Lark Owl Grill' });
      sent = ofSent(n0);
      eq('[store] where the index knows ONE street by the tail, the door is asked by its full '
         + 'name, and found there it is the door — the store never asked by name ('
         + sent.join(' | ') + ')',
         JSON.stringify([got.at && [got.at.lat, got.at.lon], got.asked, got.by || null,
                         sent.indexOf('street 212 Ossian W Wrenley Parkway Northwest') >= 0,
                         sent.filter(function (u) { return /^q /.test(u); })]),
         JSON.stringify([[33.9601, -44.535], '212 Ossian W Wrenley Parkway Northwest', null,
                         true, []]));
      got = await nbxN.place(WR, MV.discFor(card({ lat: 33.92, miles: 1.0 })),
                             { streets: true, store: 'Lark Owl Grill' });
      eq('[store] ...and from a 1.0 mi card 2 mi south, out of its reach, the store is not its '
         + 'pickup',
         [got.at, got.why].join(','), ',none');

      // [store pins] DoorDash's OTHER stores on a card of two or more, for
      // Map view's preview (NbxSearch.storePins; the AUDITS-DONE entry of
      // the pill in the black mount, its last part): each by its door WITH
      // its own name, each on its own. Invented stores on the fake's road.
      var spAt = function (marks) {
        return (marks || []).map(function (m) {
          return m.at ? [m.at.lat, m.at.lon].concat(m.at.approx ? ['≈'] : []) : null;
        });
      };
      var spFetch = function (into) {
        return function (u, init) { into.push(u); return fetch(u, init); };
      };
      var spSent = [];
      var sp = await new MV.NbxSearch({ base: named.base + '/api/nbx', fetch: spFetch(spSent) })
        .storePins([{ n: 2, name: 'Example Wok', q: '77 Nowhere Rd, Harrowen' },
                    { n: 3, name: 'Lark Owl Grill', q: WR }], ddDisc, { streets: true });
      eq('[store pins] a store whose door finds nothing does not stop the next: the one after '
         + 'it, its door printed short, is pinned by its own name along its street',
         JSON.stringify([spAt(sp), sp.map(function (m) { return [m.n, m.name, m.q]; })]),
         JSON.stringify([[null, [33.9612, -44.545]],
                         [[2, 'Example Wok', '77 Nowhere Rd, Harrowen'],
                          [3, 'Lark Owl Grill', WR]]]));
      ok_('...its name asked of the NucBox beside its door (' + spSent.length + ' questions)',
          spSent.some(function (u) { return /[?&]q=Lark%20Owl%20Grill&/.test(u); }));
      sp = await nbxN.storePins([{ n: 2, name: 'Fable Pizza', q: '180 Wrenley Pkwy, Harrowen' },
                                 { n: 3, name: 'Fable Pizza', q: '186 Wrenley Pkwy, Harrowen' }],
                                ddDisc, { streets: true });
      eq('[store pins] two branches of the name along the street: neither store is pinned by '
         + 'its name', JSON.stringify(spAt(sp).map(function (a) { return !!a && a[2] !== '≈'; })),
         JSON.stringify([false, false]));
      sp = await nbxN.storePins([{ n: 2, name: 'Lark Owl Grill', q: WR }], ddDisc, {});
      eq('[store pins] ...and without the street index set, the door\'s own refusal as before',
         JSON.stringify(spAt(sp)), JSON.stringify([null]));
      sp = await nbxN.storePins([{ n: 2, name: 'Lark Owl Grill', q: null },
                                 { n: 3, name: 'Lark Owl Grill', q: WR }], null, { streets: true });
      eq('[store pins] a store with no door read, or no disc, is never asked',
         JSON.stringify(spAt(sp)), JSON.stringify([null, null]));
      // Bounded: no more questions than each store's own search would ask
      // alone, the street they share asked once, and none the second time.
      var two = [{ n: 2, name: 'Lark Owl Grill', q: '170 Wrenley Pkwy, Harrowen' },
                 { n: 3, name: 'Wren Hollow Deli', q: '200 Wrenley Pkwy, Harrowen' }];
      var aloneN = 0;
      for (var ai = 0; ai < two.length; ai++) {
        var aloneSent = [];
        await new MV.NbxSearch({ base: named.base + '/api/nbx', fetch: spFetch(aloneSent) })
          .place(two[ai].q, ddDisc, { streets: true, store: two[ai].name });
        aloneN += aloneSent.length;
      }
      var bothSent = [];
      var spN = new MV.NbxSearch({ base: named.base + '/api/nbx', fetch: spFetch(bothSent) });
      sp = await spN.storePins(two, ddDisc, { streets: true });
      var bothN = bothSent.length;
      await spN.storePins(two, ddDisc, { streets: true });
      eq('[store pins] questions: fewer than the two stores alone (' + aloneN + '), both pinned '
         + 'by name, and nothing asked again for the same card',
         JSON.stringify([bothN > 0 && bothN < aloneN, spAt(sp), bothSent.length - bothN]),
         JSON.stringify([true, [[33.9612, -44.545], [33.9603, -44.548]], 0]));
      var deadSent = [];
      sp = await new MV.NbxSearch({ base: named.base + '/api/nbx', gap: 0,
                                    fetch: function (u) { deadSent.push(u);
                                                          return Promise.reject(new Error('down')); } })
        .storePins(two.concat([{ n: 4, name: 'Fable Pizza', q: '180 Wrenley Pkwy, Harrowen' }]),
                   ddDisc, { streets: true });
      eq('[store pins] a NucBox out of reach is asked once, not once a store',
         JSON.stringify([deadSent.length, spAt(sp)]), JSON.stringify([1, [null, null, null]]));
      var left = 0;
      sp = await nbxN.storePins(two, ddDisc, { streets: true, gone: function () { return ++left > 1; } });
      eq('[store pins] a walk left resolves null', sp, null);

      // ...and UBER's store, whose card prints "<Store> (<n> <street>)" on one
      // line (the owner's Uber offers of 2 Nov, invented here on the fake's
      // road): the name before the bracket is the store, the bracket its door,
      // and the same rule asks the same questions.
      eq('[uber store] bracketStore: the name before Uber\'s bracketed door, closed or cut off '
         + 'by the card\'s edge',
         JSON.stringify([MV.bracketStore('Lark Owl Grill (164 Wrenley Pkwy)'),
                         MV.bracketStore('Lark Owl Grill (164 Wrenley Pkwy'),
                         MV.bracketStore('Lark Owl Grill - (164 Wrenley Pkwy)')]),
         JSON.stringify(['Lark Owl Grill', 'Lark Owl Grill', 'Lark Owl Grill']));
      eq('[uber store] ...and none for a bare door, a name with no bracket, a bracket with no '
         + 'house number, a count, or a name under three letters',
         JSON.stringify([MV.bracketStore(WR), MV.bracketStore('Lark Owl Grill'),
                         MV.bracketStore('Kroger (Merlah Square)'),
                         MV.bracketStore('Wasabi (2 orders)'),
                         MV.bracketStore('Ab (164 Wrenley Pkwy)'), MV.bracketStore(null)]),
         JSON.stringify([null, null, null, null, null, null]));
      eq('[uber store] the slips on those frames put back before any question: a stray "l" or '
         + '"|" before the type word, and "Phy" for Pkwy',
         JSON.stringify(['Lark Owl Grill (164 Wrenley l Pkwy)', 'Lark Owl Grill (164 Wrenley | Pkwy)',
                         'Lark Owl Grill (164 Wrenley Phy)', 'Lark Owl Grill (164 Wrenley l Phy)',
                         '12 Brindle l St NW, X']
           .map(function (s) { return MV.searchPlan(s).street; })),
         JSON.stringify(['164 Wrenley Pkwy', '164 Wrenley Pkwy', '164 Wrenley Pkwy',
                         '164 Wrenley Pkwy', '12 Brindle St NW']));
      eq('[uber store] ...but never a capital initial, a lone l with no name before it, or one '
         + 'not before a type word',
         JSON.stringify(['164 Ossian W Wrenley Pkwy, X', '12 l St, X', '12 Brindle l Oak, X']
           .map(function (s) { return MV.searchPlan(s).street; })),
         JSON.stringify(['164 Ossian W Wrenley Pkwy', '12 l St', '12 Brindle l Oak']));
      // Uber's card is a yardstick ("26 min (5.0 mi) total"), so its disc is
      // the card's own, not the sixty miles: questions the DoorDash case above
      // never asked, so the fake sees them.
      var ubDisc = MV.discFor(card({ miles: 5.0, hasTotal: true, legs: 1 }));
      var UB = 'Lark Owl Grill (164 Wrenley Pkwy)';
      n0 = fake.asked.length;
      got = await nbxN.place(UB, ubDisc, { streets: true });
      eq('[uber store] Uber\'s pickup with no store handed (as a dropoff is always asked): the '
         + 'door\'s own refusal, and nothing more asked',
         JSON.stringify([got.at, got.why, ofSent(n0)]),
         JSON.stringify([null, 'several', ['street 164 Wrenley Pkwy']]));
      n0 = fake.asked.length;
      got = await nbxN.place(UB, ubDisc, { streets: true, store: MV.bracketStore(UB) });
      // (The name's own question is asked in the box round the street's shape,
      // which is the same box from either card's disc: the server's cache
      // answers it from the DoorDash case above, so the fake sees two.)
      eq('[uber store] ...and with the name before its bracket as the store: the street asked of '
         + 'the index, the door by the full name, then the one place of that name along the '
         + 'street, the pin by the store',
         JSON.stringify([got.at && [got.at.lat, got.at.lon], got.by, ofSent(n0)]),
         JSON.stringify([[33.9612, -44.545], 'store',
                         ['tail Wrenley Pkwy', 'street 164 Ossian W Wrenley Parkway Northwest']]));
      n0 = fake.asked.length;
      var slips = [];
      for (var si = 0; si < 2; si++) {
        var slipped = ['Lark Owl Grill (164 Wrenley l Pkwy)', 'Lark Owl Grill (164 Wrenley Phy)'][si];
        var sg = await new MV.NbxSearch({ base: named.base + '/api/nbx' })   // eslint-disable-line no-await-in-loop
          .place(slipped, ubDisc, { streets: true, store: MV.bracketStore(slipped) });
        slips.push(sg.at && [sg.at.lat, sg.at.lon, sg.by]);
      }
      eq('[uber store] ...and its misreads "<B> l Pkwy" and "<B> Phy" are the same questions, the '
         + 'same pin, from the server\'s cache',
         JSON.stringify([slips, fake.asked.length - n0]),
         JSON.stringify([[[33.9612, -44.545, 'store'], [33.9612, -44.545, 'store']], 0]));
      got = await nbxN.place('Fable Pizza (180 Wrenley Pkwy)', ubDisc,
                             { streets: true, store: MV.bracketStore('Fable Pizza (180 Wrenley Pkwy)') });
      eq('[uber store] ...two places of that name along the street are none, as DoorDash\'s',
         [got.at, got.why].join(','), ',none');

      // The owner's DoorDash snap of 24 Oct, invented, through the server: a
      // door NOTHING answered, its street asked alone of the index.
      n0 = fake.asked.length;
      got = await nbxN.place('10495 Pellmore Street, Harrowen', d50t, { streets: true });
      sent = fake.asked.slice(n0).map(decodeURIComponent);
      eq('[area more] through the server: nothing for the door, its short street\'s rough '
         + 'area beside "none", asked as /whole by the name less the number ('
         + sent.join(' ') + ')',
         JSON.stringify([got.at, got.why, !!(got.area && got.area.rough && got.area.approx),
                         sent.filter(function (u) {
                           return /^\/api\/streets\/whole\?name=Pellmore Street&box=/.test(u);
                         }).length]),
         JSON.stringify([null, 'none', true, 1]));
      n0 = fake.asked.length;
      got = await nbxN.place('10497 Dunmere Parkway, Harrowen', d50t, { streets: true });
      eq('[area more] ...a long street: "none", no area', JSON.stringify([got.at, got.why, got.area]),
         JSON.stringify([null, 'none', undefined]));
      n0 = fake.asked.length;
      got = await nbxN.place('10495 Pellmore Street, Harrowen', d50t);
      eq('[area more] ...and without the street index set, the street is never asked',
         JSON.stringify([got.why, got.area, fake.asked.slice(n0).filter(function (u) {
           return /whole/.test(u);
         }).length]), JSON.stringify(['none', undefined, 0]));
      got = await nbxN.place('10800 Vessington Hwy, Harrowen', d50t, { streets: true });
      eq('[area more] ...and a cut list that is one area: "capped", the area marked cut',
         JSON.stringify([got.at, got.why, !!(got.area && got.area.cut)]),
         JSON.stringify([null, 'capped', true]));
    } finally {
      named.stop();
    }

    /* Corners and stretches, through this rig's server to the NucBox's
       street index. The fixture's corners are a few tenths of a mile from
       the Square; its Juniper Circle meets Northgate Drive twice. */
    var ST = { streets: true, car: SQ };
    var nbxS = new MV.NbxSearch({ base: on.base + '/api/nbx' });
    got = await nbxS.place('Foxglove Trl & Northgate Dr, Harrowen', d3, ST);
    eq('a corner the card names is pinned where its two streets meet',
       got.at && [got.at.lat, got.at.lon, got.at.name].join(','),
       '33.96,-44.55,Foxglove Trail & Northgate Drive');
    eq('...as the card\'s reader misread it too ("Foxglove Tri")',
       ((await nbxS.place('Foxglove Tri & Northgate Dr, Harrowen', d3, ST)).at || {}).lat, 33.96);
    var askedS = Object.keys(nbxS.cache).join(' ');
    ok_('...asked as its two streets inside the disc\'s box, the town left at home ('
        + askedS.slice(0, 90) + ')',
        /\/cross\?a=Foxglove%20Trl&b=Northgate%20Dr&box=/.test(askedS) && !/Harrowen/.test(askedS));
    got = await nbxS.place('Wren Rd & Kestrel Pkwy SE, Harrowen', d3, ST);
    eq('a road across a dual carriageway is one corner, between the two',
       got.at && [got.at.lat, got.at.lon].join(','), '33.9451,-44.5455');
    got = await nbxS.place('Juniper Cir & Northgate Dr, Harrowen', d3, ST);
    eq('two streets that meet in two places inside the card are refused, not pinned '
       + 'at one', JSON.stringify([got.at, got.why, got.n]), JSON.stringify([null, 'corners', 2]));
    eq('...their middle kept as the general area, never a pin (cornerArea; the owner, 29 Oct): '
       + 'the run may route there, the refusal stands',
       JSON.stringify([got.at, !!(got.area && got.area.approx), got.area && got.area.n,
                       got.area && got.area.miles <= 1.0]), JSON.stringify([null, true, 2, true]));
    got = await nbxS.place('Juniper Cir & Northgate Dr, Harrowen',
                           MV.discFor(card({ miles: 0.2 })), ST);
    eq('...and where neither is inside the card, none, with the nearest',
       [got.why, got.nearest && got.nearest.toFixed(1), got.area].join(','), 'nomeet,0.9,');
    got = await nbxS.place('Church St SE & Northgate Dr, Harrowen', d3, ST);
    eq('two streets that do not meet at all are said not to meet',
       [got.why, got.nearest].join(','), 'nomeet,');
    got = await nbxS.place('Larkspur Pkwy SE & Old Mill Rd, Solvane', d3, ST);
    eq('two names of one road meet along all of it: refused as no one corner',
       got.why, 'together');
    got = await nbxS.place('Pine St & Wren Rd, Harrowen', d3, ST);
    eq('a street name the index does not hold is said, not matched to Pine Court',
       got.why, 'nostreet');
    got = await nbxS.place('Larkspur Pkwy SE, Solvane', d3, ST);
    eq('a numberless street is its stretch inside the card, pinned nearest the car',
       got.at && [got.at.lat, got.at.lon, got.at.nearestOf, got.at.stretch.length].join(','),
       '33.948,-44.552,true,1');
    ok_('...every point of the stretch inside the disc',
        got.at && got.at.stretch[0].every(function (p) {
          return MV.crowMiles(SQ, { lat: p[0], lon: p[1] }) <= d3.miles;
        }));
    got = await nbxS.place('Larkspur Pkwy SE, Solvane', d94, ST);
    eq('...and its two stretches 6.4 mi apart inside a 9.4 mi card are refused',
       [got.why, got.n].join(','), 'several,2');
    got = await nbxS.place('Gloamwood Pkwy SE, Solvane', d94, ST);
    ok_('a street the index does not hold is asked of the search as before, and '
        + 'pinned by it (' + (got.at && got.at.name) + ')',
        got.at && /Hollowmere/.test(got.at.name) && !got.at.nearestOf
        && Object.keys(nbxS.cache).some(function (u) {
          return /^\/stretch\?name=Gloamwood/.test(u);
        }) && Object.keys(nbxS.cache).some(function (u) {
          return /^\/search\?street=Gloamwood/.test(u);
        }));
    got = await new MV.NbxSearch({ base: onShort.base + '/api/nbx' })
      .place('Larkspur Pkwy SE, Solvane', d3, ST);
    eq('a stretch the NucBox would not send whole is refused as too long',
       [got.why, got.n].join(','), 'long,5');
    got = await new MV.NbxSearch({ base: down.base + '/api/nbx' })
      .place('Foxglove Trl & Northgate Dr, Harrowen', d3, ST);
    eq('a street index that does not answer is unreachable, the page\'s cue for the '
       + 'public map', got.why, 'unreachable');
    var none0 = Object.keys(nbxS.cache).length;
    got = await nbxS.place('Atami Grill & Sushi Elmwhit Dr & Mevora Chase, Pyrnel', d3, ST);
    eq('three names before the comma are not a corner, and nobody is asked',
       [got.why, Object.keys(nbxS.cache).length - none0].join(','), 'notwo,0');

    /* The road. */
    var A = { lat: 33.983, lon: -44.5499 }, S = { lat: 33.8779, lon: -44.46 };
    var road = await nbx.detour(SQ, A, S);
    var by = await nbx.road([SQ, A, S]), direct = await nbx.road([SQ, S]);
    eq('the road detour is road(car, pickup, held end) less road(car, held end), in miles',
       road.miles, (by.metres - direct.metres) / 1609.344);
    ok_('...a real figure off the router (' + (road.miles || 0).toFixed(2) + ' road mi)',
        road.miles > 0.5);
    eq('...and nothing in it but miles, the road to draw and the gap it is: no minutes '
       + 'anywhere', Object.keys(road).join(','), 'miles,line,gap');
    // The fake's road turns east-west first, then north-south, leg by leg
    // (geometryOf), so a line drawn along it has a corner the straight line
    // between the same points does not.
    eq('...and the road to draw is the router\'s own shape, car -> pickup -> held end, '
       + 'with its corners, as [lat, lon]',
       JSON.stringify(road.line),
       JSON.stringify([[SQ.lat, SQ.lon], [SQ.lat, A.lon], [A.lat, A.lon],
                       [A.lat, S.lon], [S.lat, S.lon]]));
    /* The held order's run, along the roads, in pieces the relay will take. */
    var B = { lat: 33.96, lon: -44.52 };
    var before4 = fake.asked.length;
    var run4 = await nbx.runLine([SQ, A, B, S]);
    var asked4 = fake.asked.slice(before4).filter(function (u) { return /^\/route/.test(u); });
    eq('a run of four points is drawn along the road, asked as car-A-B then B-end, '
       + 'joined at B once',
       JSON.stringify(run4),
       JSON.stringify([[SQ.lat, SQ.lon], [SQ.lat, A.lon], [A.lat, A.lon], [A.lat, B.lon],
                       [B.lat, B.lon], [B.lat, S.lon], [S.lat, S.lon]]));
    // Sorted: runLine asks its pieces at once (Promise.all), and which one
    // reaches the fake first is the event loop's to decide — the merged run
    // of wip/verify-exp saw "2,3" once in three.
    eq('...in two questions of at most three points (' + asked4.length + ')',
       asked4.map(function (u) { return u.split('?')[0].split(';').length; })
         .sort().join(','), '2,3');
    eq('a run with a piece the router has no road for is not drawn along roads: '
       + 'the straight run stands',
       await nbx.runLine([SQ, { lat: 34.0010, lon: -44.5560 }, S]), null);
    eq('...nor one the router refuses outright (router down)',
       await nbx.runLine([SQ, { lat: 34.1, lon: -44.6 }]), null);
    eq('...nor a run of one point', await nbx.runLine([SQ]), null);
    /* The held order's run between offers (owner, 19 Oct: a straight
       pickup -> dropoff with the router set): one question per leg, from
       the cache after. */
    var beforeAgain = fake.asked.length;
    var again = await nbx.runLine([SQ, A, B, S]);
    eq('[road run] the same run asked again is answered from the cache: nothing new '
       + 'is asked', fake.asked.length - beforeAgain, 0);
    eq('[road run] ...and is the same road', JSON.stringify(again), JSON.stringify(run4));
    var visitedRun = await nbx.runLine([SQ, S]);
    ok_('[road run] a new leg (the pickup visited) is car -> end along the road',
        JSON.stringify(visitedRun) === JSON.stringify([[SQ.lat, SQ.lon], [SQ.lat, S.lon],
                                                          [S.lat, S.lon]]));
    var asked = fake.asked.filter(function (u) { return /^\/route/.test(u); });
    ok_('...and the router was never asked about any fourth point (' + asked.length + ' routes)',
        asked.every(function (u) { return u.split('?')[0].split(';').length <= 3; }));
    eq('a route the router says has no road is said as no road, not as a figure',
       (await nbx.detour(SQ, { lat: 34.0010, lon: -44.5560 }, S)).why, 'noroute');
    eq('...and one it refuses with any other code is the router down, not "no road"',
       (await nbx.detour(SQ, { lat: 34.1, lon: -44.6 }, S)).why, 'unreachable');
    var W = { lat: Number(FAKE.WAFFLE[0].lat), lon: Number(FAKE.WAFFLE[0].lon) };
    eq('through the server, a pickup the road by is 400 m shorter than the road '
       + 'direct is no figure: the router took different roads',
       JSON.stringify(await nbx.detour(SQ, W, S)), JSON.stringify({ why: 'otherroads' }));
    var Fm = { lat: Number(FAKE.FARM[0].lat), lon: Number(FAKE.FARM[0].lon) };
    eq('...and a pickup the router moved 450 m to reach a road is no figure either',
       JSON.stringify(await nbx.detour(SQ, Fm, S)), JSON.stringify({ why: 'snap' }));
    /* ...and with the held order's restaurant still ahead: the run car ->
       restaurant -> held end, the new pickup before the restaurant or after
       it, by road. Worked out here from the router's own legs, each asked
       alone through the same relay, as the definition says: the best run
       with the pickup less the run without it. */
    var R = { lat: 33.97, lon: -44.53 };
    var beforeR = fake.asked.length;
    var thru = await nbx.detour(SQ, A, S, [R]);
    var askedR = fake.asked.slice(beforeR).filter(function (u) { return /^\/route/.test(u); });
    async function legsOf(pts) {
      var m = 0;
      for (var li = 0; li + 1 < pts.length; li++) m += (await nbx.road([pts[li], pts[li + 1]])).metres;
      return m;
    }
    var viaBy = async function (prev, next) {
      return (await nbx.road([prev, A, next])).metres;
    };
    async function byDefinition(rest) {
      var base = (await legsOf([SQ, rest])) + (await legsOf([rest, S]));
      var before = (await viaBy(SQ, rest)) + (await legsOf([rest, S]));
      var after = (await legsOf([SQ, rest])) + (await viaBy(rest, S));
      return { miles: (Math.min(before, after) - base) / 1609.344, before: before <= after };
    }
    var defR = await byDefinition(R);
    ok_('the road figure with the restaurant ahead is the better of the pickup before it '
        + 'and after it, less road(car, restaurant) + road(restaurant, end), in miles — '
        + 'here before it (' + (thru.miles || 0).toFixed(3) + ', ' + defR.miles.toFixed(3) + ')',
        defR.before && Math.abs(thru.miles - defR.miles) < 1e-9);
    // A restaurant west of the car, a little south: the pickup is better
    // collected after it.
    var R2 = { lat: 33.96, lon: -44.56 };
    var defR2 = await byDefinition(R2);
    var thru2 = await nbx.detour(SQ, A, S, [R2]);
    ok_('...and here after it (' + (thru2.miles || 0).toFixed(3) + ', ' + defR2.miles.toFixed(3) + ')',
        !defR2.before && Math.abs(thru2.miles - defR2.miles) < 1e-9);
    ok_('...not the road figure to the end alone (' + (thru.miles || 0).toFixed(2) + ' against '
        + road.miles.toFixed(2) + ' road mi)', Math.abs(thru.miles - road.miles) > 0.1);
    eq('...every question two or three points, through the relay',
       askedR.length && askedR.every(function (u) {
         var n = u.split('?')[0].split(';').length;
         return n === 2 || n === 3;
       }), true);
    var bestPrev = defR.before ? SQ : R, bestNext = defR.before ? R : S;
    eq('...and the road to draw is the chosen gap\'s, into the pickup and back to the run',
       JSON.stringify(thru.line), JSON.stringify((await nbx.road([bestPrev, A, bestNext])).line));
    // An end the router has no road to (the fake's NoRoute point): the gap
    // before the restaurant answers, the gap after it does not.
    eq('a gap the router has no road for refuses the whole figure, though the other '
       + 'answered: the best of the gaps that answered may not be the best',
       (await nbx.detour(SQ, A, { lat: 34.0010, lon: -44.5560 }, [R])).why, 'noroute');
    eq('the real install\'s own route, Harrowen Square to Nine Rivers: 31307.4 m',
       (await nbx.road([SQ, { lat: 33.7490, lon: -44.3880 }])).metres, 31307.4);

    /* A NucBox that is not there is said, and is the page's cue for the
       public geocoder — never "nothing there". */
    var gone = new MV.NbxSearch({ base: down.base + '/api/nbx' });
    got = await gone.place("McDonald's", d94);
    eq('an unreachable NucBox is said as unreachable, with the server\'s reason',
       [got.why, got.error].join(' | '),
       'unreachable | the NucBox did not answer (ECONNREFUSED)');
    eq('...and its router the same', (await gone.detour(SQ, A, S)).why, 'unreachable');
    got = await new MV.NbxSearch({ base: 'http://127.0.0.1:9/api/nbx' }).place("McDonald's", d94);
    ok_('...and this rig\'s own server not answering is unreachable too (' + got.error + ')',
        got.why === 'unreachable' && /did not answer/.test(got.error));
    var noSet = new MV.NbxSearch({ base: off.base + '/api/nbx' });
    eq('...and a server with no NucBox set is not mistaken for an answer',
       (await noSet.place("McDonald's", d94)).why, 'unreachable');

    /* No minutes anywhere in what the NucBox path can put on the panel. */
    var words = [MV.nbxRefusal(far, d94, 'X', 'new'), MV.nbxRefusal(two, d94, 'X', 'held'),
                 MV.nbxRefusal({ why: 'several', n: 3 }, null, 'X', 'held'),
                 MV.nbxRefusal({ why: 'none', nearest: null }, null, 'X', 'new'),
                 MV.nbxRefusal({ why: 'cross' }, null, 'X', 'new')];
    eq('no NucBox line speaks of minutes', words.filter(function (w) {
      return /\bmin/.test(w);
    }).length, 0);

    /* HOW EACH PLACE WAS FOUND, as Map view draws it (MV.discShape,
       MV.located): what the NucBox sent kept beside what was chosen from it
       (`seen`), so drawing it asks nobody anything. Each kind: a pin and the
       candidates beside it, a refusal, candidates outside the disc, a door
       answered by its street, a cut list, a corner's meetings, a street's
       stretch — and the answers with no list behind them. */
    var dS = MV.discShape(d94);
    eq('the card\'s disc is drawn at its fix, its distance and the half mile, in metres',
       [dS.lat, dS.lon, dS.metres.toFixed(3)].join(','),
       [SQ.lat, SQ.lon, (9.9 * 1609.344).toFixed(3)].join(','));
    eq('...none for a card with no yardstick (its sixty miles are no card\'s reach), '
       + 'and none with no fix', [MV.discShape(MV.discFor(card({ legs: 1, hasTotal: false }))),
                                 MV.discShape(null)].join(','), ',');

    // The relay stubbed with all four McDonald's, unbounded, counting every
    // question it is asked.
    var stubAsked = 0;
    var allMcd = hitsOf(FAKE.MCD);
    var stubbed = new MV.NbxSearch({ gap: 0, fetch: function () {
      stubAsked++;
      return Promise.resolve({ ok: true, status: 200, json: function () {
        return Promise.resolve({ ok: true, hits: allMcd });
      } });
    } });
    var pinned = await stubbed.place("McDonald's", d30);
    eq('the answer carries every candidate the NucBox sent, beside the one chosen',
       JSON.stringify([pinned.at && pinned.at.lat, pinned.seen && pinned.seen.hits.length]),
       JSON.stringify([33.983, 4]));
    var lp = MV.located(pinned, d30, "McDonald's", 'new');
    eq('a pin: the one inside drawn grey under it, the three past the disc hollow',
       lp.marks.map(function (m) { return m.kind; }).join(','),
       'candidate,outside,outside,outside');
    eq('...the one inside saying it was the pin',
       (lp.marks[0] || {}).tip, "McDonald's — the one inside the 3.5 mi searched, pinned");
    eq('...and one outside saying how far out it was, and that it was not used',
       (lp.marks[2] || {}).tip, "McDonald's — 10.6 mi from the card's fix, outside the 3.5 mi "
       + 'searched, not used');
    var refused = await stubbed.place("McDonald's", d94);
    var lr = MV.located(refused, d94, "McDonald's", 'new');
    eq('a refusal: no pin, the two inside drawn grey with the caption\'s own words',
       [refused.at, lr.marks.filter(function (m) {
         return m.kind === 'candidate' && m.tip === MV.nbxRefusal(refused, d94, "McDonald's", 'new');
       }).length].join(','), ',2');
    eq('...and the two past its edge hollow, the refusal and how far out',
       lr.marks.filter(function (m) { return m.kind === 'outside'; })
         .map(function (m) { return m.tip.split(' · this one ')[1]; }).join(' | '),
       "10.6 mi from the card's fix, outside the 9.9 mi searched | 21.8 mi from the "
       + "card's fix, outside the 9.9 mi searched");
    var lnone = MV.located(far, MV.discFor(card({ lat: 33.97, lon: -44.565, miles: 0.6 })),
                           "McDonald's", 'new');
    eq('none inside: nothing drawn for an answer with no list behind it',
       lnone.marks.length + lnone.lines.length, 0);
    var noFix = await stubbed.place("McDonald's", null);
    eq('with no fix to hold them to, all four are candidates: no disc, so none is outside',
       MV.located(noFix, null, "McDonald's", 'new').marks
         .filter(function (m) { return m.kind === 'candidate'; }).length, 4);
    eq('drawing all of it asked the NucBox nothing: one question for each place',
       stubAsked, 3);

    // Through the real server.js and the fake NucBox.
    var door = MV.located(await nbx.place('4821 Kestrel Dr, Harrowen', d94), d94, 'Jimmy', 'new');
    // (...and, since the owner's 24 Oct, that the run goes to the street's
    // general area: the street's one answer is inside the disc, withArea.)
    ok_('a door answered by its street: the street drawn, no pin, saying not that door ('
        + (door.marks[0] || {}).tip + ')',
        door.marks.length >= 1 && door.marks.every(function (m) {
          return new RegExp(' — street found, not that door · ≈ routed to the area, not a door'
                            + ' · this one its street, not door 4821$').test(m.tip);
        }));
    // ...and the owner's 24 Oct snap, invented: two doors of one number a few
    // hundred metres apart are no pin, and their area rides on the refusal.
    var twoDoors = await nbx.place('3150 Gorsebury Mill Rd SE, Harrowen', d94);
    eq('[area] through the server: two doors 0.33 mi apart, no pin, the area beside it',
       JSON.stringify([twoDoors.at, twoDoors.why, !!(twoDoors.area && twoDoors.area.approx)]),
       JSON.stringify([null, 'several', true]));
    // ...and a street's area outlives the place asked after it (pickPlace).
    var noPlace = await nbx.place('4821 Kestrel Dr, Harrowen', d94, { place: 'Nowhere Hall' });
    eq('[area] ...a street found, the place asked after it not: the street\'s area kept',
       JSON.stringify([noPlace.at, noPlace.why, !!(noPlace.area && noPlace.area.approx)]),
       JSON.stringify([null, 'noplace', true]));
    var cutRes = await nbx.place('Starbucks', d30);
    var cut = MV.located(cutRes, d30, 'Starbucks', 'new');
    eq('a list cut at the limit: all ten drawn as sent, one inside, every one too many',
       [cut.marks.length, cut.marks.filter(function (m) { return m.kind === 'candidate'; }).length,
        cut.marks.every(function (m) { return m.tip.indexOf(MV.nbxRefusal(cutRes, d30, 'Starbucks', 'new')) === 0; })]
         .join(','), '10,1,true');
    var two2 = await nbxS.place('Juniper Cir & Northgate Dr, Harrowen', d3, ST);
    var corners = MV.located(two2, d3, 'Juniper', 'held');
    // (29 Oct: the two meetings lie within AREA_MI, so the refusal now
    // carries their general area, cornerArea, and each tip says so.)
    eq('a corner refused for meeting twice: both meetings drawn, each with the refusal and '
       + 'the area it is routed to',
       [corners.marks.length, corners.marks.every(function (m) {
         return m.kind === 'candidate' && m.tip === MV.nbxRefusal(two2, d3, 'Juniper', 'held')
           + ' · ≈ routed to the area, not a door';
       }), two2.at, !!(two2.area && two2.area.approx), two2.area && two2.area.n].join(','),
       '2,true,,true,2');
    var fox = await nbxS.place('Foxglove Trl & Northgate Dr, Harrowen', d3, ST);
    var foxL = MV.located(fox, d3, 'Foxglove', 'held');
    eq('...and a corner pinned: its meeting drawn under the pin, saying so',
       foxL.marks.map(function (m) { return [m.lat, m.lon, m.tip].join(' '); }).join(' | '),
       '33.96 -44.55 Foxglove — the one inside the 3.5 mi searched, pinned');
    var lark3 = await nbxS.place('Larkspur Pkwy SE, Solvane', d3, ST);
    var larkL = MV.located(lark3, d3, 'Larkspur', 'held');
    eq('a numberless street pinned: its stretch inside the disc drawn as the chosen line, '
       + 'the very runs the pin carries, and no marks',
       [larkL.lines.length, (larkL.lines[0] || {}).kind,
        JSON.stringify((larkL.lines[0] || {}).pts) === JSON.stringify(lark3.at.stretch[0]),
        larkL.marks.length].join(','),
       '1,chosen,true,0');
    var lark94 = await nbxS.place('Larkspur Pkwy SE, Solvane', d94, ST);
    var lark94L = MV.located(lark94, d94, 'Larkspur', 'held');
    eq('...refused as two streets: both stretches drawn grey, with the refusal',
       [lark94L.lines.length, lark94L.lines.every(function (l) {
         return l.kind === 'candidate' && l.tip === MV.nbxRefusal(lark94, d94, 'Larkspur', 'held');
       })].join(','), '2,true');
    // A street through a 1.0 mi disc with its ends five miles out, refused:
    // only the part inside is drawn.
    var crossing = MV.located({ at: null, why: 'several', n: 2,
                                seen: { lines: [[[SQ.lat, -44.60], [SQ.lat, -44.50]],
                                                [[SQ.lat + 0.1, -44.6], [SQ.lat + 0.1, -44.5]]] } },
                              d1, 'X', 'new');
    ok_('...and of a street running out of the disc, only the part inside it is drawn',
        crossing.lines.length === 1 && crossing.lines[0].pts.every(function (p) {
          return MV.crowMiles(SQ, { lat: p[0], lon: p[1] }) <= 1.0 + 1e-9;
        }));
    // Not "a stretch too long to send whole": the index sends no lines for
    // one (streets.js stretch empties them past its cap), so with or without
    // NbxSearch.stretch's cutAt return there was nothing to draw, and a check
    // of it could not fail.
    eq('nothing drawn for an answer with no list behind it: no street index to ask, '
       + 'a NucBox down',
       [MV.located({ at: null, why: 'cross' }, d94, 'X', 'new'),
        MV.located(await gone.place("McDonald's", d94), d94, 'X', 'new')]
         .map(function (h) { return h.marks.length + h.lines.length; }).join(','), '0,0');
    eq('...and an answer of a kind with no words is never drawn as a pin',
       MV.located({ at: null, why: 'odd', n: 1, seen: { hits: [SQ] } }, d94, 'X', 'new')
         .marks[0].tip, 'no pin for X');
    var drawnWords = [lp, lr, door, cut, corners, foxL, larkL, lark94L].reduce(function (all, h) {
      return all.concat(h.marks.map(function (m) { return m.tip; }),
                        h.lines.map(function (l) { return l.tip; }));
    }, []);
    eq('...and nothing drawn speaks of minutes',
       drawnWords.filter(function (w) { return /\bmin/.test(w); }).length, 0);
  } finally {
    on.stop(); off.stop(); down.stop(); nuc.stop(); nucShort.stop(); onShort.stop();
    idx.drop();
    fake.server.close();
  }
}

(async function () {
  var A = fakeGeo({ 'one': { lat: 33.9, lon: -44.5 },
                    'two': { lat: 33.91, lon: -44.51 },
                    'three': { lat: 33.92, lon: -44.52 } });
  var into = {};
  await A.geo.walk(['one', 'two', 'three'], function () { return null; }, into);
  eq('three places, three questions', A.sent.length, 3);
  ok_('...every one of them at least a second after the last',
      gaps(A.sent).every(function (g) { return g >= 1000; }));
  eq('...and every answer kept', Object.keys(into).length, 3);

  /* A SECOND walk, starting the instant the first ended. This is the case that
   * shipped broken: the pacing was a sleep at the bottom of one loop, which is
   * correct for one loop and says nothing about the gap between two. Measured
   * against the browser suite's stub at the time: 4ms, under a rule of one a
   * second. */
  var before = A.sent.length;
  await A.geo.walk(['four'], function () { return null; }, into);
  eq('a second walk asks its question', A.sent.length, before + 1);
  ok_('...still a second after the first walk\'s last',
      A.sent[before].at - A.sent[before - 1].at >= 1000);

  /* A place already remembered costs nothing and delays nothing. The waiting
   * lives around the REQUEST, not around the loop, so a cached place in the
   * middle of a walk does not buy a second of silence that was never owed. */
  var B = fakeGeo({ 'a': { lat: 33.9, lon: -44.5 }, 'b': { lat: 33.91, lon: -44.51 } });
  await B.geo.walk(['a'], function () { return null; }, {});
  var t0 = B.clock.t;
  await B.geo.walk(['a', 'a', 'a'], function () { return null; }, {});
  eq('a remembered place asks nothing', B.sent.length, 1);
  eq('...and waits for nothing', B.clock.t, t0);

  /* The cache key carries the box. The same place asked inside a box and asked
   * without one are two different questions with two different right answers,
   * and storing the second under the first's key is how a good answer gets
   * overwritten by a worse one. */
  var C = fakeGeo({ 'Toval Ct': { lat: 33.9, lon: -44.5 } });
  var aBox = MV.boxAround({ lat: 33.9, lon: -44.5 });
  await C.geo.lookup('Toval Ct', aBox);
  no_('a place answered inside a box is not thereby known without one',
      C.geo.knows('Toval Ct', null));
  ok_('...but is known inside that box', C.geo.knows('Toval Ct', aBox));
  await C.geo.lookup('Toval Ct', null);
  eq('...so asking it wide is a second question', C.sent.length, 2);
  ok_('...and the boxed question carried the box',
      C.sent[0].url.indexOf('viewbox=') !== -1 && C.sent[0].url.indexOf('bounded=1') !== -1);
  no_('...where the wide one did not', C.sent[1].url.indexOf('viewbox=') !== -1);

  /* ...and the "near" box does not fork the cache for a place that HAS one.
   *
   * The map page passes whatever the driver typed into "near"; the offers page
   * passes nothing. Both build a Geocoder over the same store. Applied to
   * every lookup, one word typed on one page made every key there different
   * from the same place asked on the other — so the two stopped sharing, and
   * the one-a-second limit was paid twice for places already found.
   *
   * The hint is for a row whose car position was never recorded: no box, so
   * nothing stops the geocoder answering with a same-named street in another
   * state. A boxed place does not need it, and the box says where to look more
   * precisely than a town name does. */
  var typed = 'Georgia';
  var hinted = fakeGeo({}, { hint: function () { return typed; } });
  var plain = fakeGeo({});
  var someBox = MV.boxAround({ lat: 33.9, lon: -44.5 });
  eq('a boxed place is asked the same way whether or not a town was typed',
     hinted.geo.keyFor('Toval Ct', someBox), plain.geo.keyFor('Toval Ct', someBox));
  // ...and the hint still does its job where there is no box, which is the
  // only case it was ever for.
  no_('an unboxed place still takes the hint',
      hinted.geo.keyFor('Toval Ct', null) === plain.geo.keyFor('Toval Ct', null));
  ok_('...and the hint is what makes the difference',
      hinted.geo.keyFor('Toval Ct', null).indexOf('Georgia') !== -1);

  /* The hint is part of the question, so it has to be part of the key too. A
   * driver who types a town after a blank run must not get the answers from
   * the blank run handed back. */
  var hint = '';
  var D = fakeGeo({ 'Toval Ct': { lat: 33.9, lon: -44.5 },
                    'Toval Ct, Georgia': { lat: 33.91, lon: -44.51 } },
                  { hint: function () { return hint; } });
  await D.geo.lookup('Toval Ct', null);
  hint = 'Georgia';
  no_('typing a hint makes it a different question', D.geo.knows('Toval Ct', null));
  await D.geo.lookup('Toval Ct', null);
  eq('...which is asked', D.sent.length, 2);
  ok_('...with the hint in it', D.sent[1].url.indexOf('Georgia') !== -1);

  /* TWO PAGES, ONE DEVICE.
   *
   * The map page and the offers page both build a Geocoder over the same
   * localStorage key, and a PWA keeps both alive — opening the map from a row
   * on the offers page leaves two of these in existence. Each reads the store
   * ONCE, when it is constructed. Writing the whole in-memory copy back on
   * every answer then means whichever page answers last writes its own
   * snapshot over everything the other learned in between.
   *
   * What that costs is work, not correctness: the addresses are gone, nothing
   * says so, and the next press pays the one-a-second rate limit again for
   * places already found — the exact cost the anchor snapping exists to
   * remove, reintroduced by the page next to it.
   *
   * Staged as it really happens: both built while the store is empty, which is
   * what makes both snapshots stale. */
  var device = { blob: '{}' };
  var shared = { get: function () { return device.blob; },
                 set: function (v) { device.blob = v; },
                 clear: function () { device.blob = '{}'; } };
  var P1 = fakeGeo({ 'Kroger': { lat: 33.9, lon: -44.5 } }, { store: shared });
  var P2 = fakeGeo({ 'Zaxbys': { lat: 33.8, lon: -44.4 } }, { store: shared });
  await P1.geo.lookup('Kroger', null);
  await P2.geo.lookup('Zaxbys', null);
  var onDevice = JSON.parse(device.blob);
  ok_('the first page answer is still on the device after the second writes',
      Object.prototype.hasOwnProperty.call(onDevice, 'Kroger'));
  ok_('...alongside the second page own answer',
      Object.prototype.hasOwnProperty.call(onDevice, 'Zaxbys'));
  // ...and the page that wrote last has the other's work in memory too, so it
  // does not ask again for something already on the device.
  ok_('...and the second page need not ask about the first page place',
      P2.geo.knows('Kroger', null));

  /* ...and a page still open does not put back what Forget threw away.
   *
   * The same two-page fact from the other side, and the one that cost the
   * driver something rather than costing work. `map.html`'s "Forget lookups"
   * is the only control that can throw away a bad geocode — a misread street
   * answered in Idaho, which the map page lists as a stray and which nothing
   * else can correct. Writing the whole in-memory copy back meant the panel in
   * the car, still open, restored its entire history on the next place it
   * looked up. The button emptied the device and the next answer undid it.
   *
   * Staged in that order deliberately: the panel is built and fills up first,
   * the desk page presses Forget after, and then the panel answers one more
   * place, because that is the sequence a driver produces. */
  var P3 = fakeGeo({ 'Chipotle': { lat: 33.7, lon: -44.3 },
                     'Wingstop': { lat: 33.6, lon: -44.2 } }, { store: shared });
  await P3.geo.lookup('Chipotle', null);
  // P3 was built after the other two answered, so it holds their places in
  // memory as well as its own — which is exactly the page that did the damage.
  ok_('the still-open page holds the earlier places in memory',
      P3.geo.knows('Kroger', null) && P3.geo.knows('Zaxbys', null));
  P2.geo.forget();
  ok_('Forget empties the device',
      Object.keys(JSON.parse(device.blob)).length === 0);
  await P3.geo.lookup('Wingstop', null);
  var after = JSON.parse(device.blob);
  no_('...and an answer that follows it does not restore the forgotten places',
      Object.prototype.hasOwnProperty.call(after, 'Kroger')
      || Object.prototype.hasOwnProperty.call(after, 'Zaxbys'));
  ok_('...while the answer itself is kept',
      Object.prototype.hasOwnProperty.call(after, 'Wingstop'));
  no_('...so a page opened next does not believe them again',
      new MV.Geocoder({ store: shared }).knows('Kroger', null));

  /* A store that refuses every write still accumulates for the session.
   *
   * Site data blocked, or a full quota. The write throws, and the throw is
   * what stops this page adopting a device snapshot the write never reached —
   * so the answers it has paid for stay in memory. Adopting before writing
   * would drop each one as the next arrived, and a second press would re-ask
   * every place at the one-a-second rate. Nothing else in this file measures
   * the order those two lines are in. */
  var refuses = { get: function () { return '{}'; },
                  set: function () { throw new Error('quota'); },
                  clear: function () {} };
  var stuck = new MV.Geocoder({ store: refuses });
  stuck.remember('A', { lat: 1, lon: 1 });
  stuck.remember('B', { lat: 2, lon: 2 });
  stuck.remember('C', { lat: 3, lon: 3 });
  ok_('a page whose store refuses writes still knows what it asked earlier',
      stuck.knows('A', null) && stuck.knows('B', null));


  /* A dead network does not stop the walk — and is not remembered as an
   * answer about the place.
   *
   * This is the difference between "nobody there" and "nobody answered", and
   * it used to be collapsed: both became null, and null went into the cache,
   * and the cache is localStorage. A hotspot that drops for four seconds part
   * way through a paced walk is the ordinary case in a car, and every place
   * asked inside that gap became a permanent "the geocoder could not find
   * this" — never asked again, listed on the map page as a misread address,
   * with the only recovery being to throw away every good answer too. */
  var dead = new MV.Geocoder({
    now: function () { return 0; }, sleep: function () { return Promise.resolve(); },
    fetch: function () { return Promise.reject(new Error('offline')); }
  });
  eq('a request that never arrives is not an answer about the place',
     await dead.lookup('Anywhere', null), undefined);
  no_('...and is not remembered as one', dead.knows('Anywhere', null));
  var refused = new MV.Geocoder({
    now: function () { return 0; }, sleep: function () { return Promise.resolve(); },
    fetch: function () { return Promise.resolve({ ok: false, status: 429 }); }
  });
  // 429 and 403 are what Nominatim sends a client it is throttling or has
  // blocked. Caching those as "no such place" turns a bad minute into a
  // permanent hole in the map.
  eq('...nor is a refusal', await refused.lookup('Anywhere', null), undefined);
  no_('...which is also not remembered', refused.knows('Anywhere', null));
  // An answer that DID arrive and held nothing is a fact about the place, and
  // is remembered — that is what makes the second run of a week free.
  var nothing = new MV.Geocoder({
    now: function () { return 0; }, sleep: function () { return Promise.resolve(); },
    fetch: function () {
      return Promise.resolve({ ok: true, json: function () { return Promise.resolve([]); } });
    }
  });
  eq('an answer that arrived and held nothing is a null',
     await nothing.lookup('Nowhere At All', null), null);
  ok_('...and that one IS remembered', nothing.knows('Nowhere At All', null));
  // ...and a walk carries on through the dead patch rather than stopping at
  // the first place the hotspot dropped.
  var flaky = 0;
  var patchy = new MV.Geocoder({
    now: function () { return 0; }, sleep: function () { return Promise.resolve(); },
    fetch: function () {
      flaky++;
      if (flaky === 2) return Promise.reject(new Error('offline'));
      return Promise.resolve({ ok: true, json: function () {
        return Promise.resolve([{ lat: '33.9', lon: '-44.5', display_name: 'x', type: 'road' }]);
      } });
    }
  });
  var through = {};
  await patchy.walk(['a', 'b', 'c'], function () { return null; }, through);
  eq('a walk through a dead patch asks for all three', flaky, 3);
  ok_('...keeps the answers either side of it', !!through.a && !!through.c);
  no_('...and leaves the one it could not ask to be asked again',
      patchy.knows('b', null));

  /* --- the whole run ------------------------------------------------------
   *
   * Places a box refused are asked AGAIN, wide, through the same paced walk.
   * A box is a claim that the answer is within sixty miles of where the car
   * was, and losing a genuinely distant pin to a feature meant to gain pins is
   * the wrong trade. */
  var OFFERS = [
    { pickup: 'Chipotle', dropoff: 'Toval Ct', miles: 12,
      lat: 33.90, lon: -44.50, gpsOk: true },
    { pickup: 'Chipotle', dropoff: 'Far Away Rd', miles: 12,
      lat: 33.92, lon: -44.52, gpsOk: true }
  ];
  // "Far Away Rd" is answered only when asked without a box, which is exactly
  // the shape of a genuinely distant dropoff.
  var answered = { 'Chipotle': { lat: 33.90, lon: -44.50 },
                   'Toval Ct': { lat: 33.95, lon: -44.55 },
                   'Far Away Rd': { lat: 41.88, lon: -87.63 } };
  var E = fakeGeo(answered);
  var boxedAway = 0;
  var realFetch = E.geo.fetch;
  E.geo.fetch = function (url, init) {
    if (url.indexOf('viewbox=') !== -1 && url.indexOf(encodeURIComponent('Far Away Rd')) !== -1) {
      boxedAway++;
      E.sent.push({ url: url, at: E.clock.t });
      E.clock.t += 40;
      return Promise.resolve({ ok: true, json: function () { return Promise.resolve([]); } });
    }
    return realFetch(url, init);
  };
  var said = [];
  var run = await MV.placeAll(OFFERS, E.geo, function (s) { said.push(s); });
  eq('the place a box refused was asked again', boxedAway, 1);
  ok_('...and found the second time', !!run.found['Far Away Rd']);
  ok_('...and every question was still a second apart',
      gaps(E.sent).every(function (g) { return g >= 1000; }));
  eq('the far pin is kept out of the view', Object.keys(run.strays).length, 1);
  ok_('...by name', run.strays['Far Away Rd'] > 500);
  eq('both jobs could have been drawn', run.couldDraw, 2);
  // Counted against what could ever be drawn, not against everything loaded:
  // folding "the card never said where this went" into the same figure as
  // "the geocoder got it wrong" reports two different problems as one.
  eq('...and one of them honestly was', run.drawn, 1);
  ok_('the page is told what happened', said.length > 1);
  ok_('...including that some were not found near the driver',
      said.some(function (s) { return s.indexOf('not found near you') !== -1; }));
  ok_('...and the final line counts against what could be drawn',
      /1 of 2 drawn end to end/.test(run.done));
  /* How each place was asked, kept for map.html's pins (MV.howFound): the
     walk's own record, so saying it asks nothing. */
  var sentBefore = E.sent.length;
  eq('the run says which place its box found nothing for, so was asked wide',
     JSON.stringify(Object.keys(run.asked).filter(function (q) { return run.asked[q].wide; })),
     JSON.stringify(['Far Away Rd']));
  ok_('...and the box every place was searched in',
      Object.keys(run.asked).every(function (q) { return /^-?\d/.test(run.asked[q].box || ''); }));
  // The box as searched, its size read off it: boxAround's 60 miles each
  // way, widened by half a 0.25-degree grid step, round the grid point —
  // 137 mi north–south by 134 east–west here, not "the 60 mi box".
  eq('...so the far pin, answered in Chicago, is drawn ringed: found only outside its box',
     JSON.stringify(MV.howFound(run.found['Far Away Rd'], run.asked['Far Away Rd'])),
     JSON.stringify({ outside: true, line: 'nothing inside the box searched round where the '
                      + 'car was, 137 mi north–south by 134 east–west, so asked without it — '
                      + 'and found outside it' }));
  eq('...and a pin its box found is not, and says so, with the box it searched',
     JSON.stringify(MV.howFound(run.found['Chipotle'], run.asked['Chipotle'])),
     JSON.stringify({ outside: false, line: 'found inside the box searched round where the car '
                      + 'was, 137 mi north–south by 134 east–west' }));
  eq('...one asked wide and answered inside its box after all is not called outside',
     MV.howFound({ lat: 33.90, lon: -44.50 },
                 { box: run.asked['Chipotle'].box, wide: true }).outside, false);
  eq('...one with no box says it had none, and why',
     MV.howFound({ lat: 33.9, lon: -44.5 }, { box: null, wide: false }).line,
     'asked with no box — no row naming it knows where the car was');
  eq('...and one the walk never asked, or never placed, has nothing to say',
     [MV.howFound(null, run.asked['Chipotle']), MV.howFound({ lat: 1, lon: 1 }, undefined)]
       .join(','), ',');
  eq('...and saying all of it asked the geocoder nothing', E.sent.length, sentBefore);

  /* A run over nothing must not throw, say something false, or claim a
   * division it did not do. The offers page will call this on every load
   * before anybody has pressed anything. */
  var F = fakeGeo({});
  var empty = await MV.placeAll([], F.geo, function () {});
  eq('an empty range asks nothing', F.sent.length, 0);
  eq('...and draws nothing', empty.drawn, 0);
  eq('...of nothing', empty.couldDraw, 0);
  eq('...with no strays', Object.keys(empty.strays).length, 0);

  /* --- the two ends, in the order the journey runs -----------------------
   *
   * Three surfaces drew them out of `places` joined with an arrow — the
   * driving panel's address row and the offers page's log and detail rows —
   * and `places` is the accumulator's union in the order the FRAMES arrived.
   * The two-ends fix gave `pickup` and `dropoff` that order and deliberately
   * left the list alone, so the arrow went on claiming one the list has not
   * got. Measured over the owner's week: 12 of 1,166 readings drew it
   * backwards, and 182 drew a three- or four-stop chain for a two-ended job.
   *
   * The offers page's own detail SHEET already drew [pickup, dropoff], so one
   * page answered this two ways a few hundred lines apart. */
  eq('the two ends come back in journey order, not arrival order',
     MV.ends({ pickup: 'Happy Hawg BBQ (Telby)', dropoff: 'Wobbetts Rd, Dorvan',
               places: ['Wobbetts Rd, Dorvan', 'Happy Hawg BBQ (Telby)'] }).join(' -> '),
     'Happy Hawg BBQ (Telby) -> Wobbetts Rd, Dorvan');
  eq('...and a union of four readings is still a job with two ends',
     MV.ends({ pickup: 'A', dropoff: 'B', places: ['B', 'A', 'B ', 'A,'] }).length, 2);
  /* It REORDERS what the card printed and never adds to it. A dropoff the
     driver revealed on their phone is not in `places`, and the offers page
     keeps it in a row of its own under its own label for a stated reason —
     folding it into "Where" would hide that a card printing "Customer
     dropoff" now has an address at all. */
  eq('an end the card never printed is not folded into what it printed',
     MV.ends({ pickup: 'A', dropoff: 'read off the phone',
               places: ['A'] }).join('|'), 'A');
  eq('...and a row the card gave no names for draws nothing',
     MV.ends({ pickup: 'A', dropoff: 'B' }).length, 0);
  eq('...and with neither end known the list is all the card gave',
     MV.ends({ places: ['X', 'Y'] }).join('|'), 'X|Y');
  eq('...a row with nothing on it draws nothing', MV.ends({}).length, 0);
  eq('...and neither does no row at all', MV.ends(null).length, 0);

  /* --- one rule for "this cannot be right" -------------------------------
   *
   * map.html draws a pair with a stray end as a RED DASHED line captioned
   * "This cannot be right". Three places decided that separately and two
   * disagreed: render() and the sidebar heading counted `impossible ||
   * fromStray || toStray`, while placeAll's own `drawn` — the figure in the
   * status line under the same map — tested only `impossible`, and so counted
   * an accusation as a success. Same words, one screen, two numbers.
   *
   * `impossible` cannot cover the stray half: it needs a second pin to argue
   * against, and a stray is a pin nowhere near the rest of the shift. */
  ok_('a pair with an impossible distance is an accusation',
      MV.accused({ impossible: true }));
  ok_('...so is one whose pickup is nowhere near the shift',
      MV.accused({ fromStray: true }));
  ok_('...and one whose dropoff is', MV.accused({ toStray: true }));
  ok_('a pair with none of those is a drawing', !MV.accused({}));
  ok_('...and nothing at all accuses nobody', !MV.accused(null));

  /* The figure the status line prints has to count the same thing the map
   * draws. Two pairs, both placed at both ends, one of them with a stray
   * pickup: the line under the map used to say both were drawn end to end
   * while one of them was on screen in red, dashed, saying it cannot be
   * right. */
  var strayed = [{ from: { lat: 34, lon: -84 }, to: { lat: 34.1, lon: -44.1 },
                   impossible: false, fromStray: true },
                 { from: { lat: 34, lon: -84 }, to: { lat: 34.1, lon: -44.1 },
                   impossible: false }];
  eq('the count under the map leaves the accusations out',
     strayed.filter(function (p) { return p.from && p.to && !MV.accused(p); }).length, 1);
  /* ...and placeAll's own figure has to be that figure, through the whole
   * run and not just in a filter written beside it.
   *
   * The card states no distance here, and that is the point: `impossible`
   * needs a stated distance for a yardstick, so without one it cannot fire
   * however far the pin lands. A stray end is then the ONLY thing saying the
   * pair is wrong, and the status line's count was the one reader not asking.
   * 15 of the owner's 579 both-ended pairs sit in exactly this state. */
  var G = fakeGeo({ 'Chipotle': { lat: 33.90, lon: -44.50 },
                    'Toval Ct': { lat: 33.93, lon: -44.55 },
                    'Chicago Ave': { lat: 41.88, lon: -87.63 } });
  var noYardstick = await MV.placeAll(
    [{ pickup: 'Chipotle', dropoff: 'Toval Ct', lat: 33.90, lon: -44.50 },
     { pickup: 'Chipotle', dropoff: 'Chicago Ave', lat: 33.92, lon: -44.52 }],
    G.geo, function () {});
  eq('a pin in another state is still a stray without a distance to check it',
     Object.keys(noYardstick.strays).length, 1);
  ok_('...and nothing calls that pair impossible, having nothing to argue with',
      noYardstick.placed.every(function (p) { return !p.impossible; }));
  eq('...so both pairs were placed at both ends',
     noYardstick.placed.filter(function (p) { return p.from && p.to; }).length, 2);
  eq('...and the status line still counts only the one that is not an accusation',
     noYardstick.drawn, 1);
  ok_('...and says so in words', /1 of 2 drawn end to end/.test(noYardstick.done));


  /* The summary used to be printed HERE, two sections from the end of the
   * file, and everything below it was counted but never announced. On a red run
   * it printed "All 195 map-view checks passed" and then the FAIL lines
   * underneath — the suite's own text making a claim its exit code did not
   * honour. It goes last now, which is the only place it can be true. */
  /* --- which end of a job named the town it is ranked under --------------
   *
   * The map's "Where the money is" groups on MV.townFor, which takes the
   * DROPOFF first and falls back to the pickup. On the owner's real week 86%
   * of the placed rows come off the dropoff — so a town near the top of that
   * list is mostly a town jobs END in, and the panel's note said the opposite
   * ("these are the offers that came to you where you already were") on a
   * page where no row carries a position at all.
   *
   * townFor is derived from townEndFor rather than restating the precedence,
   * so the two cannot disagree. Written the other way round first, which is
   * two copies of one rule and the first edit to either would have made the
   * ranking's rows disagree with the ranking.
   *
   * Checked here because rpi/test_map.py's fixture carries every ranked town
   * on the PICKUP, so the page can prove the silence and not the sentence. */
  var byEnd = { pickup: 'Zaxbys', dropoff: 'Plumleigh St NE, Solvane' };
  eq('a job whose dropoff names a town is ranked under that town',
     MV.townFor(byEnd, ADV.area), 'Solvane');
  eq('...and says the dropoff is where it came from',
     MV.townEndFor(byEnd, ADV.area), 'dropoff');
  // THE DROPOFF WINS when both ends name one, which is the whole reason the
  // panel's note had to change: it is what makes 86% of the placed rows a
  // statement about where jobs END. Without this the order can be swapped and
  // every other case here still passes, because no other fixture has a town
  // at both ends — measured, by swapping it.
  var both = { pickup: 'Tallett Pkwy, Tellmoor', dropoff: 'Oak Ln, Ivyhame' };
  eq('with a town at both ends the dropoff is the one ranked',
     MV.townFor(both, ADV.area), 'Ivyhame');
  eq('...and is named as the end it came from', MV.townEndFor(both, ADV.area), 'dropoff');

  // ONE RULE, HANDED IN. map-view used to carry its own idea of what a town
  // is — a comma, a shape, a lowercase letter — while advice.js carried
  // another, and townOf's own comment said it had been lifted out "rather
  // than written a second time, because two copies of 'what counts as a town'
  // would answer differently the first time either was touched". They already
  // did: on the owner's 1,325 distinct place strings they disagreed on 81.
  //
  // Every disagreement went map-view's way and map-view was wrong on all of
  // them — 69 towns it could not see through OCR damage or a ZIP tail, 7 junk
  // strings it accepted, and 5 where it kept the damage IN the name. Those
  // five mattered most: "F Harrowen" and "Harrowen" ranked as two towns.
  eq('a town damaged by OCR is still read',
     MV.townOf('Tom Hix Rd NW & Pemberley Dr NW, I Harrowen', ADV.area),
     'Harrowen');
  eq('...and one behind a ZIP tail, which is what a scanned address ends in',
     MV.townOf('322 Thompson Dr, Dorvan, GA 90732-3289', ADV.area), 'Dorvan');
  eq('...and a two-word one keeps both words',
     MV.townOf('Waterway Cir, - R Vestia Springs', ADV.area), 'Vestia Springs');
  // The one piece of the old judgement that is still map-view's, and the case
  // it was written for: an all-capitals tail is an abbreviation or a fragment
  // of a road name, not a place anybody lives. The rule reads "LAS" as a town
  // quite happily, so this cannot be delegated with the rest.
  eq('an all-capitals tail is not a town', MV.townOf('ies, LAS', ADV.area), null);
  // Title case, because this is what the ranking prints and the rule
  // lowercases in order to compare.
  eq('a town comes back as it is printed, not as it is compared',
     MV.townOf('Oak Ln, Gorrel Springs', ADV.area), 'Gorrel Springs');
  // WITHOUT the rule there is no answer, rather than a second opinion. That is
  // the whole point: map-view is not allowed to decide this on its own any
  // more, and a quiet fallback would be the duplication growing back.
  eq('with no rule handed in there is no town', MV.townOf('Plumleigh, Solvane'), null);
  eq('...and no end either', MV.townEndFor({ dropoff: 'Plumleigh, Solvane' }), null);

  var byPickup = { pickup: 'Belvan Rd, Harrowen', dropoff: 'Zaxbys' };
  eq('a job whose dropoff names nowhere falls back to the pickup',
     MV.townFor(byPickup, ADV.area), 'Harrowen');
  eq('...and says so', MV.townEndFor(byPickup, ADV.area), 'pickup');
  var neither = { pickup: 'Zaxbys', dropoff: 'Wendys' };
  eq('a job naming no town is under none', MV.townFor(neither, ADV.area), null);
  eq('...and names no end either', MV.townEndFor(neither, ADV.area), null);
  eq('nothing at all is nothing', MV.townEndFor(null, ADV.area), null);
  // The derivation, not a restatement of it: whatever end is named, the town
  // is the town OF that end. A precedence that drifted would break this
  // without breaking any single case above.
  [byEnd, byPickup, neither, { pickup: 'Tallett Pkwy, Tellmoor',
                               dropoff: 'Oak Ln, Ivyhame' }]
    .forEach(function (o, i) {
      var end = MV.townEndFor(o, ADV.area);
      eq('the town is read off the end that named it (' + i + ')',
         MV.townFor(o, ADV.area), end ? MV.townOf(o[end], ADV.area) : null);
    });

  /* ---- the figure that leads a town's row ---- */
  //
  // Three different questions, and the third is the one that needed a function.
  // `Advice.areas` reports `matched: null` for a town whose every hour held no
  // other town: there is nothing it can be said to have paid more or less THAN.
  // `null >= 0` is TRUE in JavaScript, so the obvious formatter prints
  // "+$NaN/hr" — a confidently wrong number arriving through a comparison
  // operator, on the page's most quotable figure.
  eq('a ranking that is not held still leads with what the town paid',
     MV.rankLead({ name: 'Ivyhame', median: 14.01, matched: null }, false).text,
     '$14.01');
  eq('...with a unit, being a rate',
     MV.rankLead({ median: 14.01 }, false).unit, true);
  eq('held still, the lead is what it paid over the same hours elsewhere',
     MV.rankLead({ median: 19.95, matched: 3.28 }, true).text, '+$3.28');
  // A real minus sign, not a hyphen, and before the dollar — the rule this
  // project states for every negative figure on every screen.
  eq('...and a town that paid less says so with a minus, not a hyphen',
     MV.rankLead({ median: 13.62, matched: -1.7 }, true).text, '−$1.70');
  ok_('...never as $-1.70',
      MV.rankLead({ median: 13.62, matched: -1.7 }, true).text.indexOf('$-') < 0);
  eq('a town with nothing to compare against leads with a dash',
     MV.rankLead({ median: 15.8, matched: null }, true).text, '—');
  // ...and no unit on it. "—/hr" reads as a rate that failed to print rather
  // than as a question with no answer.
  eq('...and takes no unit', MV.rankLead({ median: 15.8, matched: null }, true).unit,
     false);
  ok_('...and never prints a number it does not have',
      MV.rankLead({ median: 15.8, matched: null }, true).text.indexOf('NaN') < 0);
  // A missing key is the same absence as an explicit null: a reading from a
  // server one release behind carries no `matched` at all.
  eq('a row with no matched key at all is the same absence',
     MV.rankLead({ median: 15.8 }, true).text, '—');
  // Zero is an ANSWER — "it paid what the others did" — and must not be
  // mistaken for the absence of one.
  eq('a town level with the others is plus nothing, not a dash',
     MV.rankLead({ median: 15.8, matched: 0 }, true).text, '+$0.00');

  /* ---- where a pin's town stands ---- */
  //
  // The popup quoted the POSITION from the hour-held order beside the RAW
  // median, and the two orders are not the same list. These four are the
  // owner's week, "any time", in the order Advice.areas returns them: Tellmoor
  // is 3rd and paid $15.32, Marrowick 4th and paid $15.80. Tapping the two pins
  // read "3 of 9, median $15.32" against "4 of 9, median $15.80" — the better
  // position with the worse number, and nothing saying the hour was held.
  var held = { real: true, matched: true, groups: [
    { name: 'Solvane', median: 19.95, matched: 3.28 },
    { name: 'Gablemor', median: 15.94, matched: 0.13 },
    { name: 'Tellmoor', median: 15.32, matched: 0.13 },
    { name: 'Marrowick', median: 15.8, matched: -0.13 },
  ] };
  var stood = MV.standings(held);
  eq('a pin quotes its town\'s position with the figure it was ranked by',
     stood.Tellmoor, 'Tellmoor is 3 of 4 towns here at +$0.13/hr once the hour '
       + 'is held still; $15.32 median');
  // ...and it is the sidebar's own lead, not a second formatting of it, so the
  // popup and the row it quotes cannot come apart.
  ok_('...the same figure the sidebar\'s row leads with',
      stood.Marrowick.indexOf(MV.rankLead(held.groups[3], true).text + '/hr') >= 0);
  // The whole claim, as a property: down the order, the figure beside the
  // ordinal never goes UP. With the raw median beside it, Marrowick's $15.80
  // under Tellmoor's $15.32 breaks exactly this.
  var quoted = held.groups.map(function (g) {
    var m = /at ([+−])\$([\d.]+)\/hr/.exec(stood[g.name] || '');
    return m ? (m[1] === '−' ? -1 : 1) * Number(m[2]) : NaN;
  });
  ok_('...so a better position never quotes a worse figure (' + quoted.join(', ') + ')',
      quoted.every(function (v, i) { return !isNaN(v) && (i === 0 || v <= quoted[i - 1]); }));
  // A town with no hour-held figure is not IN the order — it is sorted last
  // for having no place — so it gets no ordinal, and the count leaves it out.
  var withLonely = { real: true, matched: true, groups: held.groups.concat(
    [{ name: 'Lonely', median: 22.1, matched: null }]) };
  var lonely = MV.standings(withLonely);
  ok_('a town with nothing to be compared against is given no position (' + lonely.Lonely + ')',
      !/ is \d+ of /.test(lonely.Lonely) && lonely.Lonely.indexOf('$22.10 median') >= 0);
  ok_('...and is not counted among the towns that have one',
      lonely.Solvane.indexOf('1 of 4 towns') >= 0);
  // Not held still, the median IS the figure the order was sorted by, and the
  // plain line is right.
  eq('a ranking not held still quotes the median it was ranked by',
     MV.standings({ real: true, matched: false, groups: [
       { name: 'Here', median: 21.3, matched: null },
       { name: 'There', median: 12.4, matched: null }] }).There,
     'There is 2 of 2 towns here, median $12.40/hr');
  // ...and nothing at all off a ranking the page has called chance.
  eq('a ranking that does not beat chance puts nothing on a pin',
     Object.keys(MV.standings({ real: false, matched: true,
                                groups: held.groups })).length, 0);

  await nucbox();

  /* ---- dusk and dawn at the fix (civilTwilight, nightFor) -----------------
   *
   * At an invented point in open ocean (33.749, -44.388), against NOAA's solar
   * calculator equations (the spreadsheet's: declination, equation of time,
   * the sun's zenith at 96 degrees) worked separately from this file, in UTC.
   * That working was held first against published civil twilight tables for
   * a real city on this latitude and gave all three of its figures to the
   * minute; this check quoted those tables until the suites stopped naming
   * real places (20 Nov 2026). Within two minutes is the same answer; a wrong
   * day, a wrong sign on the longitude or the zenith at 90.833 (sunset, not
   * civil dusk) is half an hour or more out.
   *
   *   21 Jun 2026  civil dusk 22:40 UTC
   *   13 Jun 2026  civil dawn 07:17 UTC
   *    1 Dec 2026  civil dusk 20:16 UTC
   */
  var FIX = { lat: 33.749, lon: -44.388 };
  var atUtc = function (iso) { return Date.parse(iso); };
  var offBy = function (ms, iso) { return Math.abs(ms - Date.parse(iso)) / 60000; };
  var jun21 = MV.civilTwilight(FIX.lat, FIX.lon, atUtc('2026-06-21T15:00:00Z'));
  ok_('21 Jun 2026 at the fix: civil dusk at 22:40 UTC, as worked (' +
      new Date(jun21.dusk).toISOString() + ')',
      offBy(jun21.dusk, '2026-06-21T22:40:00Z') <= 2);
  var jun13 = MV.civilTwilight(FIX.lat, FIX.lon, atUtc('2026-06-13T15:00:00Z'));
  ok_('13 Jun 2026 at the fix: civil dawn at 07:17 UTC, as worked (' +
      new Date(jun13.dawn).toISOString() + ')',
      offBy(jun13.dawn, '2026-06-13T07:17:00Z') <= 2);
  var dec1 = MV.civilTwilight(FIX.lat, FIX.lon, atUtc('2026-12-01T15:00:00Z'));
  ok_('1 Dec 2026 at the fix: civil dusk at 20:16 UTC, as worked (' +
      new Date(dec1.dusk).toISOString() + ')',
      offBy(dec1.dusk, '2026-12-01T20:16:00Z') <= 2);
  // The day is the solar day at the fix, not the UTC date. The fix's clock is
  // about three hours behind UTC, so 01:00 UTC on 22 Jun is still the evening
  // of the 21st there: weighed against that evening's dusk.
  var late = MV.civilTwilight(FIX.lat, FIX.lon, atUtc('2026-06-22T01:00:00Z'));
  ok_('...01:00 UTC on the 22nd is weighed against the 21st\'s dusk, not the UTC day\'s',
      offBy(late.dusk, '2026-06-21T22:40:00Z') <= 2);
  var CLOCK = 1735689600000;
  eq('night at the fix after civil dusk (22:50 UTC, 21 Jun)',
     MV.nightFor([FIX], atUtc('2026-06-21T22:50:00Z'), CLOCK), true);
  eq('...day before it (22:30 UTC)',
     MV.nightFor([FIX], atUtc('2026-06-21T22:30:00Z'), CLOCK), false);
  eq('...night before civil dawn (07:10 UTC, 13 Jun)',
     MV.nightFor([FIX], atUtc('2026-06-13T07:10:00Z'), CLOCK), true);
  eq('...and day after it (07:25 UTC)',
     MV.nightFor([FIX], atUtc('2026-06-13T07:25:00Z'), CLOCK), false);
  eq('...and at 21:50 UTC, still day',
     MV.nightFor([FIX], atUtc('2026-06-21T21:50:00Z'), CLOCK), false);
  // No fix this beat: the last known one decides, in the order given.
  eq('with no fix now, the last known fix decides',
     MV.nightFor([null, FIX], atUtc('2026-12-01T23:30:00Z'), CLOCK), true);
  // A fix half a world away: 23:30 UTC is mid-morning in Sydney.
  eq('...the newest fix ahead of the last known one',
     MV.nightFor([{ lat: -33.87, lon: 151.21 }, FIX], atUtc('2026-12-01T23:30:00Z'), CLOCK),
     false);
  eq('no fix at all is day', MV.nightFor([null, null], atUtc('2026-12-02T04:00:00Z'), CLOCK),
     false);
  eq('...and so is a clock still in 1970, whatever the fix',
     MV.nightFor([FIX], 3 * 3600000, CLOCK), false);
  eq('a position that is not one is no fix (lat 120)',
     MV.civilTwilight(120, -44.388, atUtc('2026-06-21T15:00:00Z')), null);
  // Where the sun does not cross six below that day.
  eq('midsummer in Svalbard (78N) has no civil dusk: day all day',
     JSON.stringify(MV.civilTwilight(78, 15, Date.UTC(2026, 5, 21, 12))), '{"always":"day"}');
  eq('...midwinter has no civil dawn: night all day',
     MV.nightFor([{ lat: 78, lon: 15 }], Date.UTC(2026, 11, 21, 12), CLOCK), true);

  /* ---- a run drawn to whatever can be drawn (routeLadder; the owner, 21 Oct)
   *
   * 15:00, one Uber order held: its end the card's corner "<A> Flat Ct & <B>
   * Rd, Harrowen", the planner's pickup "Tellmoor" alone, and nothing was
   * routed. Door, then a street's point, then the corner (or either of its
   * streets), then the car to the pickups — each rung below the door said
   * after the caption. Invented streets throughout. */
  var CAR = { lat: 33.95, lon: -44.55 }, PK = { lat: 33.96, lon: -44.54 };
  var END = { lat: 33.97, lon: -44.53 };
  var HUB = { lat: 33.9526, lon: -44.5499 }, DISC3 = { at: HUB, miles: 3.0 };
  eq('[ladder] the rungs: a door, a street\'s stretch, a short street the server pinned, a '
     + 'corner\'s meeting, a corner\'s street, nothing',
     JSON.stringify([MV.routeRung('3259 Wrenfield Oaks Dr, Harrowen', END),
      MV.routeRung('Wrenfield Oaks Dr, Harrowen', Object.assign({ stretch: [[1, 2]] }, END)),
      MV.routeRung('3259 Wrenfield Oaks Dr, Harrowen', END, 'street'),
      MV.routeRung('Wren Flat Ct & Oriel Rd, Harrowen', END),
      MV.routeRung('Wren Flat Ct & Oriel Rd, Harrowen', Object.assign({ street: true }, END)),
      MV.routeRung('Wren Flat Ct & Oriel Rd, Harrowen', null)]),
     JSON.stringify(['door', 'street', 'street', 'corner', 'street', null]));
  eq('[ladder] the door: car -> pickup -> end, and nothing said',
     JSON.stringify(MV.routeLadder(CAR, [PK], END, 'door')),
     JSON.stringify({ pts: [CAR, PK, END], note: null }));
  eq('[ladder] ...a street, a corner: the same points, said',
     MV.routeLadder(CAR, [], END, 'street').note + ' / '
       + MV.routeLadder(CAR, [PK], END, 'corner').note,
     'route to street, not door / route to corner');
  eq('[ladder] ...no end: the car to the pickups, "route to pickup only"',
     JSON.stringify(MV.routeLadder(CAR, [PK, null], null, null)),
     JSON.stringify({ pts: [CAR, PK], note: 'route to pickup only' }));
  eq('[ladder] ...nothing to draw: no end and no pickup, or one point alone',
     JSON.stringify([MV.routeLadder(CAR, [], null, null), MV.routeLadder(null, [PK], null, null),
                     MV.routeLadder(CAR, [{ lat: NaN, lon: 1 }], null, null)]),
     JSON.stringify([null, null, null]));
  eq('[ladder] the caption carries each rung once after its sentence',
     JSON.stringify([MV.routeSaid('+1.2 mi out of your way',
                                  ['route to corner', 'route to corner',
                                   'trip: route to pickup only']),
                     MV.routeSaid('+1.2 mi out of your way', [])]),
     JSON.stringify(['+1.2 mi out of your way · route to corner · trip: route to pickup only',
                     '+1.2 mi out of your way']));
  var REFUSED = 'no pin for X — a bug: the rig refused the question';
  eq('[ladder] ...and a chipped sentence keeps its chip, the rung after it',
     JSON.stringify([MV.captionChip(MV.routeSaid(REFUSED, ['route to street, not door'])),
                     MV.captionChip(MV.routeSaid('no chip for this', ['route to corner']))]),
     JSON.stringify([MV.captionChip(REFUSED) + ' · route to street, not door', null]));
  // Either of a corner's streets, off a stub of the relay's /stretch: the
  // first street the index does not hold, the second's stretch inside the
  // disc, its point nearest the car marked `street`.
  var stretchAsked = [];
  var sides = new MV.NbxSearch({ gap: 0, fetch: function (u) {
    var name = decodeURIComponent(/name=([^&]*)/.exec(u)[1]);
    stretchAsked.push(name);
    var body = name === 'Oriel Rd'
      ? { ok: true, names: ['Oriel Road'], lines: [[[HUB.lat + 0.004, HUB.lon - 0.004],
                                         [HUB.lat + 0.004, HUB.lon + 0.004]]] }
      : { ok: true, names: [], lines: [] };
    return Promise.resolve({ ok: true, status: 200,
                             json: function () { return Promise.resolve(body); } });
  } });
  var side = await sides.cornerStreet(MV.searchPlan('Wren Flat Ct & Oriel Rd, Harrowen'),
                                      DISC3, HUB);
  eq('[ladder] a corner with no meeting: either street, the second\'s point, marked a street',
     JSON.stringify([stretchAsked, !!side.at, side.at && side.at.street,
                     MV.routeRung('Wren Flat Ct & Oriel Rd, Harrowen', side.at)]),
     JSON.stringify([['Wren Flat Ct', 'Oriel Rd'], true, true, 'street']));
  eq('[ladder] ...and no corner is asked as one: a door, or no disc',
     JSON.stringify([
       (await sides.cornerStreet(MV.searchPlan('3259 Wrenfield Oaks Dr, Harrowen'), DISC3, HUB)).why,
       (await sides.cornerStreet(MV.searchPlan('Wren Flat Ct & Oriel Rd, Harrowen'), null,
                                 HUB)).why,
       stretchAsked.length]), JSON.stringify(['notwo', 'notwo', 2]));

  /* ---- a batched trip's other doors on the run (heldDrops; the owner's snap,
   * 24 Oct 03:03)
   *
   * One Uber trip: one pickup, two dropoffs (by 3:23, by 3:36), the end
   * pinned at the second's door — and the run went car -> D past the first.
   * Now car -> pickups -> each dropoff the planner lists before the end, in
   * its order -> the end. Drawing only. Invented names and streets. */
  function pstop(kind, name, by, street, city) {
    return { kind: kind, orders: 1, name: name, expectedBy: by, street: street,
             city: city || null, state: null, zip: null,
             line: street ? (city ? street + ', ' + city : street) : null };
  }
  var BP = pstop('pickup', 'oe Example Grill', null, '250 Example Road', 'Tellmoor');
  var BA = pstop('dropoff', 'Pat Q.', 203, '4821 Kestrel Dr', 'Tellmoor');
  var BB = pstop('dropoff', 'Lee R.', 216, '1985 Vosk Parkway', 'Tellmoor');
  var BC = pstop('dropoff', 'Kim T.', 230, '3150 Gorsebury Mill Rd SE', null);
  eq('[batch run] the snap: the dropoff before the end, in the planner\'s order, as D1',
     JSON.stringify(MV.heldDrops([BP, BA, BB], '1985 Vosk Parkway, Tellmoor, GA 90744')),
     JSON.stringify([{ q: '4821 Kestrel Dr, Tellmoor', name: 'Pat Q.', n: 1 }]));
  eq('[batch run] ...two before it, D1 then D2, a street with no town ending in its comma',
     JSON.stringify(MV.heldDrops([BP, BC, BA, BB], '1985 Vosk Parkway, Tellmoor')),
     JSON.stringify([{ q: '3150 Gorsebury Mill Rd SE,', name: 'Kim T.', n: 1 },
                         { q: '4821 Kestrel Dr, Tellmoor', name: 'Pat Q.', n: 2 }]));
  eq('[batch run] ...none: one dropoff, an end on no dropoff\'s street, an end on two, no end, '
     + 'the end listed first (what comes after the end is not on its run)',
     JSON.stringify([MV.heldDrops([BP, BB], '1985 Vosk Parkway, Tellmoor'),
                     MV.heldDrops([BP, BA, BB], 'Wren Flat Ct & Oriel Rd, Harrowen'),
                     MV.heldDrops([BA, BB, pstop('dropoff', 'Ann V.', 240, '1985 Vosk Parkway',
                                                 'Tellmoor')], '1985 Vosk Parkway'),
                     MV.heldDrops([BA, BB], null),
                     MV.heldDrops([BB, BA], '1985 Vosk Parkway, Tellmoor')]),
     JSON.stringify([[], [], [], [], []]));
  eq('[batch run] ...a dropoff before the end with no street is on the run with no place to '
     + 'search (q null): never its name',
     JSON.stringify(MV.heldDrops([BP, pstop('dropoff', 'Pat Q.', 203, null, null), BB],
                                 '1985 Vosk Parkway')),
     JSON.stringify([{ q: null, name: 'Pat Q.', n: 1 }]));
  // heldDrops' street rule is restated here (the page does not load
  // assemble.js): held to Assemble.sameStreet's answers over invented lines,
  // so the two cannot drift (review, 27 Oct). A stop is on the end's street
  // for heldDrops exactly when it is for Assemble.
  var Asm = require('../assemble.js');
  var SLINES = ['4821 Kestrel Dr, Tellmoor', '4821 KESTREL DR', '4821  Kestrel   Dr., Tellmoor',
                '4821 Kestrel Dr.', ' 4821 Kestrel Dr , Tellmoor, GA', '4821 Kestrel Drive',
                '4822 Kestrel Dr', 'Kestrel Dr', '4821 Kestrel Dr NW', '4821, Kestrel Dr',
                '12 St. Ann St', '12 St Ann St, Ruswold', '12 St.Ann St', '', ',', ' , Tellmoor',
                '1985 Vosk Pkwy.', '1985 vosk pkwy', 'Wren Flat Ct & Oriel Rd', 'wren flat ct & oriel rd.'];
  var streetDrift = [];
  SLINES.forEach(function (a) {
    SLINES.forEach(function (b) {
      var other = pstop('dropoff', 'Ann V.', 240, '77 Unrelated Way', 'Nowhere');
      var mv = MV.heldDrops([other, pstop('dropoff', 'Kim T.', 230, b, null)], a).length === 1;
      if (mv !== Asm.sameStreet(a, b)) streetDrift.push([a, b, mv]);
    });
  });
  eq('[batch run] heldDrops\' street rule gives Assemble.sameStreet\'s answer over ' + SLINES.length
     + ' x ' + SLINES.length + ' invented street lines', JSON.stringify(streetDrift), '[]');
  var D1 = { lat: 33.965, lon: -44.535 }, D2 = { lat: 33.968, lon: -44.532 };
  eq('[batch run] the run: car -> pickup -> D1 -> D2 -> the end, nothing said at the door',
     JSON.stringify(MV.routeLadder(CAR, [PK], END, 'door', [D1, D2])),
     JSON.stringify({ pts: [CAR, PK, D1, D2, END], note: null }));
  eq('[batch run] ...a dropoff not found is skipped, and said',
     JSON.stringify(MV.routeLadder(CAR, [PK], END, 'door', [null, D2])),
     JSON.stringify({ pts: [CAR, PK, D2, END], note: null,
                      skip: 'route skips 1 dropoff, not found' }));
  eq('[batch run] ...two not found, and the end\'s own rung said beside it',
     JSON.stringify(MV.routeLadder(CAR, [], END, 'corner', [null, { lat: NaN, lon: 1 }])),
     JSON.stringify({ pts: [CAR, END], note: 'route to corner',
                      skip: 'route skips 2 dropoffs, not found' }));
  eq('[batch run] ...and with no end to draw the dropoffs are not on it (nothing to be on the '
     + 'way to), nor said',
     JSON.stringify(MV.routeLadder(CAR, [PK], null, null, [D1, null])),
     JSON.stringify({ pts: [CAR, PK], note: 'route to pickup only' }));
  eq('[batch run] a dropoff\'s point: its door, else its answers\' general area (approximate), '
     + 'else none',
     JSON.stringify([MV.dropPoint({ at: { lat: 33.97, lon: -44.53, n: 1 } }),
                     MV.dropPoint({ at: null, why: 'nodoor',
                                    area: { lat: 33.97, lon: -44.53, approx: true, n: 1 } }),
                     MV.dropPoint({ at: null, why: 'none' }), MV.dropPoint(null)]),
     JSON.stringify([{ lat: 33.97, lon: -44.53 }, { lat: 33.97, lon: -44.53, approx: true },
                     null, null]));
  eq('[batch run] the skip rides after the caption\'s sentence and its chip, as a rung does',
     JSON.stringify([MV.routeSaid('+1.2 mi out of your way', ['route skips 1 dropoff, not found']),
                     MV.captionChip(MV.routeSaid(REFUSED, ['route skips 1 dropoff, not found']))]),
     JSON.stringify(['+1.2 mi out of your way · route skips 1 dropoff, not found',
                     MV.captionChip(REFUSED) + ' · route skips 1 dropoff, not found']));
  // Searched as the end is: NbxSearch.place in the held card's disc, off a
  // stub relay whose door search answers 4821 Kestrel Dr's street alone.
  var dropAsked = [];
  var dropNbx = new MV.NbxSearch({ gap: 0, fetch: function (u) {
    dropAsked.push(u);
    var body = { ok: true, hits: require('./fake-nucbox.js').KESTREL.map(function (h) {
      return { lat: Number(h.lat), lon: Number(h.lon), name: h.display_name,
               kind: h.category, called: h.name };
    }) };
    return Promise.resolve({ ok: true, status: 200,
                             json: function () { return Promise.resolve(body); } });
  } });
  var dropGot = await dropNbx.place('4821 Kestrel Dr, Tellmoor', DISC3, {});
  eq('[batch run] a dropoff searched on the NucBox as the end is: by its street inside the held '
     + 'card\'s disc, its street alone found, routed to the street\'s area',
     JSON.stringify([dropAsked.length >= 1, /street=4821/.test(decodeURIComponent(dropAsked[0])),
                     /Tellmoor/.test(decodeURIComponent(dropAsked[0])),
                     MV.dropPoint(dropGot) && MV.dropPoint(dropGot).approx]),
     JSON.stringify([true, true, false, true]));

  /* ---- the dashed detour leg through D1, and a door passed (the owner's ask,
   * 24 Oct). Drawing only: the figure is detourThrough's, to the end, as it
   * was; a door the car has been to and left is off the run. Invented
   * points, the metro's as above. */
  var NEW = { lat: 33.967, lon: -44.536 };
  var thru = MV.detourThrough(CAR, NEW, [PK], END);
  eq('[detour via drops] the figure after the held pickup rejoins at the end — measured to '
     + 'the end, no dropoff in it',
     JSON.stringify([thru.to === END, thru.miles === MV.detour(PK, NEW, END)]),
     JSON.stringify([true, true]));
  eq('[detour via drops] ...its dashed leg runs pickup -> D1 -> D2 -> the end, in order',
     JSON.stringify(MV.detourOnward(NEW, thru.to, END, [D1, D2])),
     JSON.stringify([[NEW.lat, NEW.lon], [D1.lat, D1.lon], [D2.lat, D2.lon],
                     [END.lat, END.lon]]));
  eq('[detour via drops] ...the same end by its numbers, an unplaced one left out, and none',
     JSON.stringify([MV.detourOnward(NEW, { lat: END.lat, lon: END.lon }, END, [null, D2]),
                     MV.detourOnward(NEW, END, END, [])]),
     JSON.stringify([[[NEW.lat, NEW.lon], [D2.lat, D2.lon], [END.lat, END.lon]],
                     [[NEW.lat, NEW.lon], [END.lat, END.lon]]]));
  eq('[detour via drops] ...a figure that rejoins at a held restaurant is the one leg it was, '
     + 'and nothing with no pickup',
     JSON.stringify([MV.detourOnward(NEW, PK, END, [D1]), MV.detourOnward(null, END, END, [D1])]),
     JSON.stringify([[[NEW.lat, NEW.lon], [PK.lat, PK.lon]], null]));
  // A door the car has been within DROP_NEAR_MI of and then left by more
  // than DROP_LEFT_MI is passed; anything else is not.
  var fixAt = function (lat, lon, extra) {
    return Object.assign({ lat: lat, lon: lon, err: 25, grey: false, label: '' }, extra || {});
  };
  var near = fixAt(D1.lat + 0.0005, D1.lon);         // ~0.03 mi
  var edge = fixAt(D1.lat + 0.0022, D1.lon);         // ~0.15 mi
  var gone = fixAt(D1.lat + 0.006, D1.lon);          // ~0.41 mi
  var walk = function (fixes) {
    return fixes.reduce(function (st, f) { return MV.dropPassStep(st, D1, f); }, undefined);
  };
  eq('[drop passed] chosen, not measured: near at 0.1 mi, left past 0.2 mi',
     JSON.stringify([MV.DROP_NEAR_MI, MV.DROP_LEFT_MI]), JSON.stringify([0.1, 0.2]));
  eq('[drop passed] near then far is passed; far alone, near alone, and near then the edge '
     + 'are not; once passed it stays',
     JSON.stringify([walk([gone, near, gone]), walk([gone]) || 'none', walk([near]),
                     walk([near, edge]), walk([near, gone, near])]),
     JSON.stringify(['passed', 'none', 'near', 'near', 'passed']));
  eq('[drop passed] ...a grey fix, a refused one, or no point changes nothing',
     JSON.stringify([walk([near, fixAt(gone.lat, gone.lon, { grey: true })]),
                     walk([near, { line: 'GPS fix too rough' }]),
                     MV.dropPassStep('near', null, gone)]),
     JSON.stringify(['near', 'near', 'near']));
  eq('[drop passed] the run leaves a passed door out — not skipped, done — and the dashed leg '
     + 'with it',
     JSON.stringify([MV.routeLadder(CAR, [PK], END, 'door', MV.dropsAhead(
                       [{ n: 1, at: D1, passed: true }, { n: 2, at: D2 }])),
                     MV.dropsAhead([{ n: 1, at: D1, passed: true }, { n: 2, at: null }]),
                     MV.detourOnward(NEW, END, END, MV.dropsAhead(
                       [{ n: 1, at: D1, passed: true }, { n: 2, at: D2 }]))]),
     JSON.stringify([{ pts: [CAR, PK, D2, END], note: null }, [null],
                     [[NEW.lat, NEW.lon], [D2.lat, D2.lon], [END.lat, END.lon]]]));

  /* ---- every planner door mapped, the fastest order through them -----------
   *
   * The owner on the snap of 31 Oct 21:46 (invented here: names, doors and
   * points): "the addresses do not need to be linked to the order, it just
   * needs to be mapped. Though it would be helpful if it optimized the
   * shortest/fastest route". Two pickups (one of "2 orders") and three
   * dropoffs, two orders held, no end guessed. Compared as JSON. */
  function eqJ(name, got, want) { eq(name, JSON.stringify(got), JSON.stringify(want)); }
  (function () {
    var plan = [
      { kind: 'pickup', name: 'oe Fable Pizza', street: '12 Fernhill Pkwy NW', city: 'Brookvale',
        line: '12 Fernhill Pkwy NW, Brookvale', of: 'o-1' },
      { kind: 'pickup', name: 'Wren Wings', street: '780 Tansy Ln', city: null, line: null,
        orders: 2 },
      { kind: 'dropoff', name: 'Kamri S.', street: '2416 Fernhill Ct', city: 'Brookvale',
        line: '2416 Fernhill Ct, Brookvale' },
      { kind: 'dropoff', name: 'Tez L.', street: '2471 Fernhill Ct', city: 'Brookvale',
        line: '2471 Fernhill Ct, Brookvale' },
      { kind: 'dropoff', name: 'Quin C.', street: 'Larkspur Way', city: 'Kestrelton',
        line: 'Larkspur Way, Kestrelton' },
      { kind: 'dropoff', name: 'Quin C.', street: '915 Brookvale Place Blvd', city: 'Kestrelton',
        line: '915 Brookvale Place Blvd, Kestrelton' },
      { kind: 'dropoff', name: null, street: null, city: 'Kestrelton', line: 'Kestrelton, GA' }
    ];
    var doors = MV.plannerDoors(plan, ['780 Tansy Ln,']);
    eqJ('[planner doors] every stop with a door, pickups and dropoffs, whoever\'s, in the app\'s '
       + 'order, lettered by kind as the app lists them; a street with no number, and a town, '
       + 'are not doors',
       doors.map(function (d) { return [d.label, d.q, d.name, d.of || null, d.done]; }),
       [['P1', '12 Fernhill Pkwy NW, Brookvale', 'Fable Pizza', 'o-1', false],
        ['P2', '780 Tansy Ln,', 'Wren Wings', null, true],
        ['D1', '2416 Fernhill Ct, Brookvale', 'Kamri S.', null, false],
        ['D2', '2471 Fernhill Ct, Brookvale', 'Tez L.', null, false],
        ['D3', '915 Brookvale Place Blvd, Kestrelton', 'Quin C.', null, false]]);
    eqJ('[planner doors] ...a pickup\'s key is the one it is visited by (pickupKey), and nothing '
       + 'for no planner',
       [doors[0].q === MV.pickupKey(plan[0]), MV.plannerDoors(null).length,
        MV.plannerDoors(plan.concat([plan[2]])).length], [true, 0, 5]);

    // A dropoff behind the car (the gap of 31 Oct: "dropoffs passed are not
    // taken off the order"): `passed`, by its dropKey, is done like a visited
    // pickup; a pickup is never made done by a dropoff's key, and an unknown
    // key marks nothing.
    var behind = MV.plannerDoors(plan, ['780 Tansy Ln,'],
                                 ['2416 Fernhill Ct, Brookvale', '12 Fernhill Pkwy NW, Brookvale',
                                  '1 Nowhere Rd,']);
    eqJ('[planner doors] a dropoff passed is done, by its key; a pickup\'s key in `passed` marks '
       + 'no pickup, and an unknown key nothing',
       behind.map(function (d) { return [d.label, d.done]; }),
       [['P1', false], ['P2', true], ['D1', true], ['D2', false], ['D3', false]]);
    // ...so the fastest order runs from the car through the stops still
    // ahead only, and its "saves" is measured against the app's order of
    // THOSE: P1 at 1, D2 at 9, D3 at 3 — the passed D1 (at 10) is no stop.
    var aheadDoors = behind.filter(function (d) { return !d.done; });
    var rAhead = MV.fastestOrder(aheadDoors, (function (xs) {
      return xs.map(function (a) { return xs.map(function (b) { return Math.abs(a - b) * 60; }); });
    })([0, 1, 9, 3]));
    eqJ('[fastest order] with D1 passed the order is through P1, D2, D3 only, and the saving is '
       + 'against the app\'s order of those',
       [aheadDoors.map(function (d) { return d.label; }), rAhead.order, rAhead.cost,
        rAhead.appCost, MV.orderWords(aheadDoors, rAhead, 'road')],
       [['P1', 'D2', 'D3'], [0, 2, 1], 540, 900, 'fastest order: P1 D3 D2 · saves 6 min vs the app\'s']);

    // A pickup with no house number (the review's hole): plannerDoors leaves
    // 'Oak Plaza' out, so the order ran through the two dropoffs alone — "D2
    // D1 · saves 14 min" with the Oak Plaza food still in the store.
    // plannerPickupGap is the word plannerRun refuses the order on; this is
    // that refusal walked in node (no order, no words) beside the all-door
    // planner, whose order is said as before.
    var gapPlan = [
      { kind: 'pickup', name: 'Taco Place', street: 'Oak Plaza', city: 'Tellmoor',
        line: 'Oak Plaza, Tellmoor' },
      { kind: 'pickup', name: 'Burger Spot', street: '12 Elm St', city: null, line: null },
      { kind: 'dropoff', name: 'Ash R.', street: '5 Ash Rd', city: null, line: null },
      { kind: 'dropoff', name: 'Fir L.', street: '9 Fir Ln', city: null, line: null }
    ];
    var gapDone = ['12 Elm St,'];
    // The app's order D1 (at 10) then D2 (at 2) from the car at 0: 18 min,
    // against 10 for D2 first.
    var gapCost = (function (xs) {
      return xs.map(function (a) { return xs.map(function (b) { return Math.abs(a - b) * 60; }); });
    })([0, 10, 2]);
    var orderSaid = function (stops, done) {
      var ahead = MV.plannerDoors(stops, done).filter(function (d) { return !d.done; });
      if (ahead.length < 2 || MV.plannerPickupGap(stops, done)) return null;
      var r = MV.fastestOrder(ahead, gapCost);
      return r ? MV.orderWords(ahead, r, 'road') : null;
    };
    eqJ('[fastest order] a pickup still to collect with no house number is a gap, and no order '
       + 'is said through the two dropoffs without it; visited, or a numbered door, it is none',
       [MV.plannerPickupGap(gapPlan, gapDone), orderSaid(gapPlan, gapDone),
        MV.plannerPickupGap(gapPlan, gapDone.concat(['Oak Plaza, Tellmoor'])),
        orderSaid(gapPlan, gapDone.concat(['Oak Plaza, Tellmoor'])),
        MV.plannerPickupGap(plan, ['780 Tansy Ln,']),
        MV.plannerPickupGap(gapPlan.slice(1), gapDone)],
       [true, null, false, 'fastest order: D2 D1 · saves 8 min vs the app\'s', false, false]);
    eqJ('[fastest order] ...a pickup with no street at all is a gap too (nothing says it was '
       + 'visited); a dropoff with none is no pickup, and no planner is no gap',
       [MV.plannerPickupGap([{ kind: 'pickup', name: 'Taco Place', street: null }].concat(
          gapPlan.slice(1)), gapDone),
        MV.plannerPickupGap(gapPlan.slice(1).concat([{ kind: 'dropoff', street: null }]), gapDone),
        MV.plannerPickupGap(null, null)],
       [true, false, false]);

    // A GPS STOP at a door (doorStopStep): the server's arrival rule, not a
    // drive-past. Fixes at the door every 10 s; 0.0009° of latitude is ~100 m.
    var door = { lat: 34.0, lon: -44.5 };
    var fx = function (dLat, err) { return { lat: 34.0 + dLat, lon: -44.5, err: err || 10 }; };
    var walkStop = function (fixes, t0) {
      var st;
      fixes.forEach(function (f, i) { st = MV.doorStopStep(st, door, f, (t0 || 0) + i * 10000); });
      return st;
    };
    var at = [fx(0), fx(0), fx(0), fx(0), fx(0), fx(0), fx(0)];   // 60 s at the door
    var away = [fx(0.004), fx(0.004)];                            // ~440 m, twice
    eqJ('[planner doors] a dropoff is passed after a stop of a minute at its door and two fixes '
       + 'past 300 m; driving by, a short stop, one fix away, or a silence in the stop is not',
       [walkStop(at.concat(away)),
        walkStop([fx(0.004), fx(0), fx(0), fx(0.004), fx(0.004)]),
        walkStop(at.slice(0, 5).concat(away)),
        walkStop(at.concat([fx(0.004)])) === 'passed',
        (function () {
          var st;
          [0, 10, 20, 50, 60, 70, 80].forEach(function (s) {   // a 30 s silence at 20-50
            st = MV.doorStopStep(st, door, fx(0), s * 1000);
          });
          return away.reduce(function (s2, f, i) {
            return MV.doorStopStep(s2, door, f, 90000 + i * 10000); }, st);
        })() === 'passed'],
       ['passed', { lastAt: 40000 }, { lastAt: 60000 }, false, false]);
    eqJ('[planner doors] ...and never off an area, a refused or grey fix; passed stays passed',
       [walkStop(at.concat(away).map(function (f) { return f; }), 0) === 'passed',
        MV.doorStopStep(undefined, { lat: 34.0, lon: -44.5, approx: true }, fx(0), 0),
        MV.doorStopStep(undefined, door, { line: 'GPS fix refused' }, 0),
        MV.doorStopStep(undefined, door, { lat: 34.0, lon: -44.5, err: 10, grey: true }, 0),
        MV.doorStopStep('passed', door, fx(0), 0)],
       [true, undefined, undefined, undefined, 'passed']);

    // A cost matrix off points on a line (row/col 0 the car): |a - b| * 60 s.
    function lineCost(xs) {
      return xs.map(function (a) { return xs.map(function (b) { return Math.abs(a - b) * 60; }); });
    }
    var P = function (of) { return of ? { kind: 'pickup', of: of } : { kind: 'pickup' }; };
    var D = function (of) { return of ? { kind: 'dropoff', of: of } : { kind: 'dropoff' }; };
    // The app's order P1 P2 D1 D2 D3; the car at 0, P1 at 1, P2 at 2, D1 at
    // 10, D2 at 9, D3 at 3: fastest is P1 P2 D3 D2 D1.
    var five = [P(), P(), D(), D(), D()];
    var r = MV.fastestOrder(five, lineCost([0, 1, 2, 10, 9, 3]));
    eqJ('[fastest order] every order tried under the pickups-first rule: P1 P2 D3 D2 D1, against '
       + 'the app\'s P1 P2 D1 D2 D3',
       [r.order, r.cost, r.appCost], [[0, 1, 4, 3, 2], 600, 1020]);
    eqJ('[fastest order] ...said as the app labels them, with the router\'s minutes saved',
       MV.orderWords([{ label: 'P1' }, { label: 'P2' }, { label: 'D1' }, { label: 'D2' },
                      { label: 'D3' }], r, 'road'),
       'fastest order: P1 P2 D3 D2 D1 · saves 7 min vs the app\'s');
    // A dropoff nearer the car than a pickup still waits for every pickup
    // whose order is not known to be another's.
    var near = MV.fastestOrder([P(), D()], lineCost([0, 5, 1]));
    var linked = MV.fastestOrder([P('o-1'), P('o-2'), D('o-1')], lineCost([0, 1, 9, 2]));
    var unknownP = MV.fastestOrder([P('o-1'), P(), D('o-1')], lineCost([0, 1, 9, 2]));
    eqJ('[fastest order] a dropoff never before a pickup it may be for: links unknown, every '
       + 'pickup first; linked (`of`), only its own order\'s and the unknown ones',
       [near.order, linked.order, unknownP.order], [[0, 1], [0, 2, 1], [0, 1, 2]]);
    eqJ('[fastest order] ...the app\'s order already fastest is said so, and a saving under a '
       + 'minute is the app\'s',
       [MV.orderWords([{ label: 'P1' }, { label: 'D1' }], near, 'road'),
        MV.orderWords([{ label: 'A' }, { label: 'B' }],
                      { order: [1, 0], cost: 100, appCost: 159 }, 'road')],
       ['app\'s order is already fastest', 'app\'s order is already fastest']);
    eqJ('[fastest order] ...straight-line metres (the router down) are said in miles and as '
       + 'straight line, never as minutes',
       [MV.orderWords([{ label: 'P1' }, { label: 'D1' }, { label: 'D2' }],
                      { order: [0, 2, 1], cost: 3000, appCost: 3000 + 1931 }, 'line'),
        MV.orderWords([{ label: 'P1' }, { label: 'D1' }], near, 'line')],
       ['shortest order (straight line): P1 D2 D1 · 1.2 mi less than the app\'s',
        'app\'s order is already shortest (straight line)']);
    eqJ('[fastest order] ...nothing for no stops, a matrix of the wrong size, or a hole in it '
       + '(OSRM\'s null for a point it could not reach)',
       [MV.fastestOrder([], [[0]]), MV.fastestOrder([P()], lineCost([0, 1, 2])),
        MV.fastestOrder([P(), D()], [[0, 1, null], [1, 0, 1], [1, 1, 0]])], [null, null, null]);
    // Past FASTEST_EXACT_MAX: nearest legal stop, then 2-opt, still legal.
    var many = [P(), P()].concat([1, 2, 3, 4, 5, 6, 7, 8].map(function () { return D(); }));
    var xs = [0, 20, 21, 30, 3, 25, 6, 28, 9, 27, 12];
    var g = MV.fastestOrder(many, lineCost(xs));
    var at = {};
    g.order.forEach(function (s, k) { at[s] = k; });
    eqJ('[fastest order] ten stops (past the exact search\'s eight): every stop once, both pickups '
       + 'before every dropoff, and no longer than the app\'s',
       [g.order.slice().sort(function (a, b) { return a - b; }).join(','),
        [2, 3, 4, 5, 6, 7, 8, 9].every(function (d) { return at[d] > at[0] && at[d] > at[1]; }),
        g.cost <= g.appCost, MV.FASTEST_EXACT_MAX],
       ['0,1,2,3,4,5,6,7,8,9', true, true, 8]);
    eqJ('[fastest order] straight-line metres between points, and a key to keep an answer by '
       + '(the car to about 100 m, each stop to about a metre)',
       [Math.round(MV.crowMatrix([{ lat: 34, lon: -44.5 }, { lat: 34.01, lon: -44.5 }])[0][1]),
        MV.orderKey({ lat: 34.00012, lon: -44.50049 }, [{ lat: 34.1, lon: -44.2 }]),
        MV.orderKey({ lat: 34.00049, lon: -44.50012 }, [{ lat: 34.1, lon: -44.2 }])
          === MV.orderKey({ lat: 34.00012, lon: -44.50049 }, [{ lat: 34.1, lon: -44.2 }])],
       [1112, '34.000,-44.500>34.10000,-44.20000', true]);
  })();
  // The router's table through the relay, as the walk asks it.
  var tableAsked = [];
  var tabled = new MV.NbxSearch({ gap: 0, fetch: function (u) {
    tableAsked.push(u);
    var down = /34\.10000/.test(u);
    return Promise.resolve({ ok: !down, status: down ? 502 : 200, json: function () {
      return Promise.resolve(down ? { ok: false, unreachable: true, error: 'the NucBox did not answer' }
                                  : { ok: true, seconds: [[0, 60], [60, 0]] });
    } });
  } });
  var tA = await tabled.table([{ lat: 34, lon: -44.5 }, { lat: 34.01, lon: -44.5 }]);
  var tB = await tabled.table([{ lat: 34, lon: -44.5 }, { lat: 34.01, lon: -44.5 }]);
  var tDown = await tabled.table([{ lat: 34.1, lon: -44.5 }, { lat: 34.01, lon: -44.5 }]);
  eqJ('[fastest order] the table asked of the relay with lon,lat points, kept, and a NucBox '
     + 'down said as unreachable (the walk then goes by straight lines)',
     [tA, tB === tA || JSON.stringify(tB) === JSON.stringify(tA), tableAsked.length,
      tableAsked[0].replace(/^.*\/table/, '/table'), tDown.why],
     [{ seconds: [[0, 60], [60, 0]] }, true, 2,
      '/table?points=-44.50000,34.00000;-44.50000,34.01000', 'unreachable']);

  /* ---- Leaflet that will not load (needLeaflet) ----------------------------
   *
   * A document of the page's shape, whose script never arrives: what a failed
   * load leaves in <head>, twice over. It used to leave its <link> and
   * <script> and the next attempt added two more. */
  var head = { kids: [],
               appendChild: function (el) {
                 el.parentNode = this; this.kids.push(el);
                 if (el.tag === 'script') setTimeout(function () { el.onerror(); }, 0);
               },
               removeChild: function (el) {
                 this.kids.splice(this.kids.indexOf(el), 1); el.parentNode = null;
               } };
  var noCdn = { defaultView: {}, head: head,
                createElement: function (tag) { return { tag: tag }; } };
  var urls = { css: 'https://cdn.invalid/l.css', js: 'https://cdn.invalid/l.js' };
  var firstTry = await MV.needLeaflet(noCdn, urls);
  var secondTry = await MV.needLeaflet(noCdn, urls);
  eq('a Leaflet that does not load says so, each time it is asked',
     [firstTry, secondTry].join(','), 'false,false');
  eq('...and leaves nothing of itself in <head>', head.kids.length, 0);

  // ...and a load that never answers at all: the CDN through car wifi that
  // opens and says nothing. Its promise was kept pending for good, every
  // later ask joined it, and live.html's mapBusy never cleared. A short wait
  // stands in for LEAFLET_WAIT_MS.
  var mute = { kids: [],
               appendChild: function (el) { el.parentNode = this; this.kids.push(el); },
               removeChild: function (el) {
                 this.kids.splice(this.kids.indexOf(el), 1); el.parentNode = null;
               } };
  var stalled = { defaultView: {}, head: mute,
                  createElement: function (tag) { return { tag: tag }; } };
  var muteUrls = { css: 'https://cdn.invalid/l.css', js: 'https://cdn.invalid/l.js', wait: 30 };
  var hung = MV.needLeaflet(stalled, muteUrls);
  var hungJoined = MV.needLeaflet(stalled, muteUrls) === hung;
  var orPending = function (p) {
    return Promise.race([p, new Promise(function (r) { setTimeout(function () { r('still pending'); }, 500); })]);
  };
  var hungGot = await orPending(hung);
  var hungNext = MV.needLeaflet(stalled, muteUrls);
  eqJ('a Leaflet that never answers is a failed load once its wait is up, a second ask during '
     + 'the wait joining the first, and the next ask after it a new attempt rather than the '
     + 'dead one kept',
     [hungJoined, hungGot, hungNext !== hung], [true, false, true]);
  await orPending(hungNext);
  eq('...and it too leaves nothing of itself in <head>', mute.kids.length, 0);

  // The pinned version is fetched with its published digests, as a CORS
  // request (an integrity check is made on no other kind); any other URL is
  // fetched as it was, with no digest that is not its own.
  var seen = { kids: [],
               appendChild: function (el) {
                 el.parentNode = this; this.kids.push(el);
                 if (el.tag === 'script') setTimeout(function () { el.onerror(); }, 0);
               },
               removeChild: function (el) { el.parentNode = null; } };
  var watched = { defaultView: {}, head: seen,
                  createElement: function (tag) { return { tag: tag }; } };
  await MV.needLeaflet(watched, { css: 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css',
                                  js: 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js' });
  await MV.needLeaflet(watched, urls);
  eqJ('Leaflet 1.9.4 is asked for with its sha256 digests and crossorigin, another URL without',
     seen.kids.map(function (el) { return [el.tag, el.integrity || null, el.crossOrigin || null]; }),
     [['link', 'sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=', 'anonymous'],
      ['script', 'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=', 'anonymous'],
      ['link', null, null], ['script', null, null]]);

  // A library that landed after its wait was up: L is there, but the failure
  // took its stylesheet out, and a Leaflet map with no stylesheet is tiles
  // scattered down the page. The next ask puts it back, once.
  var late = { kids: [],
               appendChild: function (el) { el.parentNode = this; this.kids.push(el); },
               querySelectorAll: function () {
                 return this.kids.filter(function (el) { return el.tag === 'link'; });
               } };
  var landed = { defaultView: { L: {} }, head: late,
                 createElement: function (tag) { return { tag: tag }; } };
  var lateA = await MV.needLeaflet(landed, urls);
  var lateB = await MV.needLeaflet(landed, urls);
  eqJ('a Leaflet already there is ready, and its stylesheet is put in <head> once',
     [lateA, lateB, late.kids.map(function (el) { return el.tag + ' ' + el.href; })],
     [true, true, ['link https://cdn.invalid/l.css']]);

  /* ---- a refusal in words (refusalWords): the rig's and the report's -------
   *
   * The 7 Nov log and the places report said "not inside the card's reach"
   * of a door the bounded box never answered, of a street found without its
   * number, of a name OSM spells otherwise and of a corner run together. The
   * words now say what was measured, through the real pickInDisc and
   * pickPlace over invented answers round 12.3 N 45.6 E (open water). */
  var rwDisc = MV.discFor({ lat: 12.3, lon: 45.6, gpsOk: true, gpsAge: 1, gpsErr: 5, gpsMode: 3,
                            miles: 3.4, hasTotal: true, whole: true });
  var rwPlan = MV.searchPlan('410 Pellmore Rd');
  var rwOut = { lat: 12.345, lon: 45.645, name: '410, Pellmore Road, Faketown' };   // ~4.4 mi NE
  var rwNone = MV.pickInDisc([rwOut], rwDisc, rwPlan, null);
  eq('[words] a door answered from the box\'s corner, outside the disc, is said with its miles',
     MV.refusalWords(rwNone), 'door found ' + rwNone.nearest.toFixed(1) + ' mi out, past the reach');
  ok_('[words] ...which are past the radius (' + rwNone.nearest + ' > ' + rwDisc.miles + ')',
     rwNone.nearest > rwDisc.miles);
  eq('[words] ...and counted with none, one label for every such door',
     MV.refusalWords(rwNone, { count: true }), 'door found past the reach');
  var rwEmpty = MV.pickInDisc([], rwDisc, rwPlan, null);
  eq('[words] a box that held nothing is no such door in it, never a reach',
     MV.refusalWords(rwEmpty), "no such door in the reach's box");
  eq('[words] ...counted the same', MV.refusalWords(rwEmpty, { count: true }),
     "no such door in the reach's box");
  eq('[words] ...and a \'none\' carrying no distance at all (pickStoreAlong\'s) likewise',
     MV.refusalWords({ at: null, why: 'none', n: 0 }), "no such door in the reach's box");
  var rwStreet = MV.pickInDisc([{ lat: 12.31, lon: 45.6, name: 'Pellmore Road, Faketown' }],
                               rwDisc, rwPlan, null);
  eq('[words] the street found and not its number keeps the rig\'s words',
     MV.refusalWords(rwStreet), 'street found, not that door');
  var rwName = MV.pickPlace([{ lat: 12.31, lon: 45.61, name: 'Utopian Bowl, 3, Ash Row', kind: 'amenity',
                               called: 'Utopian Bowl' }], rwDisc, 'Utopian Bowl Kitchen', null);
  eq('[words] a store asked by name, OSM\'s name a word short, is no place of that exact name',
     rwName.why + ': ' + MV.refusalWords(rwName, { byName: true }),
     "noplace: no place of that exact name in the reach's box");
  eq('[words] ...and the held end\'s place asked after its door keeps its own words',
     MV.refusalWords(rwName), 'no door, place not found');
  eq('[words] a corner run together, several and too many say themselves',
     [MV.refusalWords({ why: 'together' }), MV.refusalWords({ why: 'several', n: 2 }),
      MV.refusalWords({ why: 'capped', n: 10 })].join(' | '),
     'a corner whose streets run together | several answers | too many answers');
  eq('[words] a pin, a `why` it does not word and nothing are no words',
     [MV.refusalWords({ at: { lat: 1, lon: 2 } }), MV.refusalWords({ why: 'cross' }),
      MV.refusalWords(null)].join(','), ',,');
  var rwAll = Object.keys(MV.REFUSAL_WORDS).map(function (k) { return MV.REFUSAL_WORDS[k]; });
  ok_('[words] no word claims the card\'s reach any more',
     rwAll.every(function (w) { return !/card's reach/.test(w); }));

  console.log(fail ? ('\n' + pass + ' passed, ' + fail + ' FAILED')
                   : '\nAll ' + pass + ' map-view checks passed');
  process.exit(fail ? 1 : 0);
})().catch(function (e) {
  console.log('FAIL  the suite itself threw: ' + (e && e.stack || e));
  process.exit(1);
});
