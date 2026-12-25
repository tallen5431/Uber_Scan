/* tools/measure_dd_miles.js: where DoorDash's printed miles start.
   Run with: node tests/ddmiles.test.js

   The tool changes no verdict and never reaches the car, and that is why its
   pure parts are held here: its answer decides whether every DoorDash card's
   detour figure and pin refusal come on (A), its pickup target is withdrawn
   (B) or nothing moves (C), and a rule that quietly leaned one way would ship
   a yardstick the cards never vouched for. Three things are checked hardest:

     - the rules are the ones fixed in AUDITS.md, Open, before the first run:
       V_MIN confirmed violations are B and one is C, an unconfirmed one
       (no town printed, no pin to agree) is listed and never votes, fewer
       than MIN_ROWS telling rows is C, A wants the odometer to agree, and
       shapes that decide differently are C;
     - a card read with another order in the car is left out of both sets,
       since its miles may start at that order's end;
     - rows whose store is a few hundred yards from the car cannot vote, so a
       pile of them can never confirm a reading;
     - the store is placed in the sixty-mile box whatever the card says, so
       the one-sided test cannot pass by construction.

   Every row is invented (the suites' places, coordinates near 33.9, -44.5),
   and none of them is looked for in vain in what the tool prints: it prints
   ids and figures, never a coordinate, a door or a store's name. */

'use strict';

process.env.TZ = process.env.TZ || 'America/New_York';

var MV = require('../map-view.js');
var OP = require('../offer-parser.js');
var D = require('../tools/measure_dd_miles.js');

var pass = 0, fail = 0;
function eq(name, got, want) {
  if (JSON.stringify(got) === JSON.stringify(want)) { pass += 1; return; }
  fail += 1;
  console.log('FAIL  ' + name + ': got ' + JSON.stringify(got) + ' want ' + JSON.stringify(want));
}
function ok(name, cond) { eq(name, !!cond, true); }

var STOPS_TEXT = 'DoorDash\n$9.50\nGuaranteed\n2 stops (5.9 mi) · 28 min\nVelvet Ovenworks\n'
  + '12 Vosk Pkwy, Harrowen\nCustomer dropoff\nAccept';
var PLUS_TEXT = 'DoorDash\n$7.00 Guaranteed\n7.8 mi + 24 min\nAccept';
var DEADLINE_TEXT = '$6.25\nDeliver by 8:10 PM\n4.1 mi\nVelvet Ovenworks\nAccept';

var FIX = { lat: 33.9012, lon: -44.5034 };
function offer(id, extra) {
  return Object.assign({ id: id, at: 1767000000000, app: 'doordash', miles: 5.9, minutes: 28, pay: 9.5,
                         whole: true, lat: FIX.lat, lon: FIX.lon, gpsOk: true, gpsAge: 1.2,
                         pickup: 'Velvet Ovenworks', text: STOPS_TEXT }, extra || {});
}

/* --- which rows ----------------------------------------------------------- */

eq('a clean DoorDash row with a fresh gated fix is measured', D.whyNot(offer('a')), null);
eq('an Uber card is not', D.whyNot(offer('a', { app: 'uber' })), 'app');
eq('no miles is no yardstick to test', D.whyNot(offer('a', { miles: 0 })), 'miles');
eq('a fix the gate refused is no fix', D.whyNot(offer('a', { gpsOk: false, gpsWhy: 'rough' })), 'fix');
eq('a fix older than FRESH_S is stale', D.whyNot(offer('a', { gpsAge: D.FRESH_S + 0.1 })), 'stale');
eq('...and one with no age said is not taken as fresh', D.whyNot(offer('a', { gpsAge: undefined })), 'stale');
eq('a doubted figure is left out', D.whyNot(offer('a', { doubt: 'miles' })), 'doubt');
eq('an uncertain distance is left out', D.whyNot(offer('a', { milesUncertain: true })), 'uncertain');
eq('a row the rig sets aside is left out', D.whyNot(offer('a', { suspect: true })), 'untrusted');
eq('an Early look counts from nobody knows where', D.whyNot(offer('a', { earlyLook: true })), 'early');

eq('"2 stops (5.9 mi) · 28 min" is a stops card', D.shapeOf(OP.parse(STOPS_TEXT)), 'stops');
eq('"7.8 mi + 24 min" is a plus card', D.shapeOf(OP.parse(PLUS_TEXT)), 'plus');
eq('a deadline and miles with no minutes is a deadline card', D.shapeOf(OP.parse(DEADLINE_TEXT)), 'deadline');
eq('no reading is other', D.shapeOf(null), 'other');

var rf = D.rowFor(offer('a'));
eq('the store\'s door is read back off the card\'s text', rf.row.pickupLine, '12 Vosk Pkwy, Harrowen');
var disc = MV.discFor(D.rowFor(offer('a', { hasTotal: true, legs: 2 })).row);
// Were the yardstick ever to vouch for the card, its disc would be the card's
// miles and the slack, and every door that could violate would be refused
// before it was measured.
ok('the store is searched in the sixty-mile box, whatever the card claims',
   disc && disc.card === null && disc.miles >= MV.BOX_MILES);

/* Read with another order in the car: place.js afterFor's own test. */
var W = D.heldWindows({ taken: [{ id: 'h1', tookAt: 1000, endedAt: 2000 }],
                        records: [{ kind: 'order', offer: 'h2', times: { took: 3000, ended: 4000 } },
                                  { kind: 'order', offer: 'h1', times: { took: 1000, ended: 2000 } },
                                  { kind: 'order', offer: 'h3', times: { took: 5000 } }] });
eq('the windows, from `taken` and the records, once each', W.map(function (h) { return h.id; }), ['h1', 'h2']);
ok('a card first seen inside another order\'s window was read held', D.heldWhen({ id: 'x', at: 1500 }, W));
ok('...by its first sighting, not its last', D.heldWhen({ id: 'x', firstAt: 3500, at: 9000 }, W));
ok('...but not inside its own order\'s window', !D.heldWhen({ id: 'h1', at: 1500 }, W));
ok('...nor at the Took itself or after the end', !D.heldWhen({ id: 'x', at: 1000 }, W) && !D.heldWhen({ id: 'x', at: 2000 }, W));

/* A violating door is confirmed by its printed town, or by the taken
   order's own pickup pin within AGREE_MI. */
var DOOR = { lat: 33.95, lon: -44.5 };
ok('a door line that printed its town confirms', D.confirmed({ pickupLine: '12 Vosk Pkwy, Harrowen' }, DOOR, null));
ok('...as does its ZIP', D.confirmed({ pickupLine: '12 Vosk Pkwy, 99417' }, DOOR, null));
ok('a bare number and street does not', !D.confirmed({ pickupLine: '12 Vosk Pkwy' }, DOOR, null));
ok('...unless the order\'s pickup pin agrees', D.confirmed({ pickupLine: '12 Vosk Pkwy' }, DOOR,
   { lat: DOOR.lat + 0.001, lon: DOOR.lon }));
ok('...and a pin a mile away does not', !D.confirmed({}, DOOR, { lat: DOOR.lat + 0.015, lon: DOOR.lon }));

eq('a sole order is measured', D.soleWhyNot({ app: 'doordash', how: 'drop', with: null, links: {}, drive: { from: 'took' } }), null);
eq('one taken with another in the car is not', D.soleWhyNot({ app: 'doordash', how: 'drop', with: ['h1'] }), 'with');
eq('an add-on is not', D.soleWhyNot({ app: 'doordash', how: 'drop', links: { addon: true } }), 'addon');
eq('an odometer counted from a restart is not', D.soleWhyNot({ app: 'doordash', how: 'drop', drive: { from: 'restart' } }), 'restart');
['expiry', 'replaced', 'untick', 'boot', 'screen', 'page', undefined].forEach(function (how) {
  eq('an order that ended by ' + how + ' measures nothing (server.js ORDER_DELIVERY_ENDS)',
     D.soleWhyNot({ app: 'doordash', how: how, drive: { from: 'took' } }), 'end');
});
['gps', 'chooser'].forEach(function (how) {
  eq('an order delivered by ' + how + ' is measured', D.soleWhyNot({ app: 'doordash', how: how }), null);
});
ok('the GPS\'s own end is an end', D.gpsEnded({ how: 'gps' }));
ok('...and a Drop the watch finished at the door', D.gpsEnded({ how: 'drop', finish: 'door' }));
ok('...but not a bare press', !D.gpsEnded({ how: 'drop' }));
ok('...nor a watch that saw no end', !D.gpsEnded({ how: 'drop', finish: 'none' }));

/* --- the figures ---------------------------------------------------------- */

ok('1.5 mi to the store on a 7 mi card tells the readings apart', D.discriminates(1.5, 7));
ok('1.4 mi does not', !D.discriminates(1.4, 7));
ok('1.6 mi on a 10 mi card is under a fifth of it', !D.discriminates(1.6, 10));
ok('2 mi on a 10 mi card is a fifth', D.discriminates(2, 10));
ok('no split measured is no vote', !D.discriminates(null, 7));
ok('a store 6.5 mi crow on a 6 mi card is inside the slack', !D.violates(6.5, 6));
ok('...and 6.6 mi is not', D.violates(6.6, 6));
eq('the four misses, by hand', D.residualsOf({ miles: 6, r1: 2, r2: 4, odo: 6.2, odoToPickup: 2.1 }),
   { rCar: 0, rStore: 2, oCar: -0.2, oStore: 1.9 });
eq('no end: neither road miss, the odometer\'s still', D.residualsOf({ miles: 6, r1: 2, odo: 6.2, odoToPickup: 2.1 }),
   { rCar: null, rStore: null, oCar: -0.2, oStore: 1.9 });
eq('an odometer whose split exceeds its whole is no split', D.residualsOf({ miles: 6, odo: 2, odoToPickup: 3 }).oStore, null);
eq('the spread is advice.js\'s quantile', D.spread([1, 2, 3, 4, 5]), { n: 5, median: 3, p10: 1.4, p90: 4.6 });

/* --- the rules, fixed before the run ------------------------------------- */

// A taken order whose card counts from the car: the road car -> store -> end
// is the card's miles, give or take a tenth.
function carRow(i, extra) {
  var r1 = 2.5, r2 = 5.5 + (i % 3 - 1) * 0.1, miles = 8;
  return Object.assign({ id: 't' + i, set: 'T', shape: 'stops', miles: miles, crow: null, violation: false,
                         r1: r1, r2: r2, odoToPickup: 2.4 },
                       D.residualsOf({ miles: miles, r1: r1, r2: r2, odo: 8.1, odoToPickup: 2.4 }), extra || {});
}
// ...and one whose card counts from the store: the card is the store -> end.
function storeRow(i, extra) {
  var r1 = 2.5, r2 = 5.5 + (i % 3 - 1) * 0.1, miles = 5.5;
  return Object.assign({ id: 's' + i, set: 'T', shape: 'plus', miles: miles, crow: null, violation: false,
                         r1: r1, r2: r2, odoToPickup: 2.4 },
                       D.residualsOf({ miles: miles, r1: r1, r2: r2, odo: 8.1, odoToPickup: 2.4 }), extra || {});
}
function many(n, f, extra) { var out = []; for (var i = 0; i < n; i++) out.push(f(i, extra)); return out; }
function verdict(rows) { return D.verdictOf(D.groupOf(rows)).verdict; }

eq('MIN_ROWS telling rows from the car, the odometer agreeing: A', verdict(many(D.MIN_ROWS, carRow)), 'A');
eq('one row fewer: C', verdict(many(D.MIN_ROWS - 1, carRow)), 'C');
eq('the road fits the car but no odometer: C',
   verdict(many(D.MIN_ROWS, carRow, { oCar: null, oStore: null })), 'C');
eq('the road fits the car and the odometer the store: C',
   verdict(many(D.MIN_ROWS, carRow, { oCar: 3, oStore: 0.1 })), 'C');
eq('MIN_ROWS telling rows from the store: B', verdict(many(D.MIN_ROWS, storeRow)), 'B');
// The store a few hundred yards from the car: both readings fit, so the row
// cannot vote, and thirty of them confirm nothing.
eq('rows with the store beside the car do not vote',
   verdict(many(60, carRow, { r1: 0.4 }).map(function (r) {
     return Object.assign(r, { odoToPickup: 0.4 });
   })), 'C');
function uRow(id, sure) {
  return { id: id, set: 'U', shape: 'stops', miles: 4, crow: 7.2, violation: D.violates(7.2, 4), confirmed: sure,
           r1: null, r2: null, odoToPickup: null, rCar: null, rStore: null, oCar: null, oStore: null };
}
// One search's guess at a same-named street a town over must not outvote
// thirty road rows.
eq('one unconfirmed violation beside MIN_ROWS car rows: still A',
   verdict(many(D.MIN_ROWS, carRow).concat([uRow('u0', false)])), 'A');
eq('one confirmed violation: C, not B, and not A', verdict(many(D.MIN_ROWS, carRow).concat([uRow('u1', true)])), 'C');
eq('V_MIN confirmed violations are B, whatever the road says',
   verdict(many(D.MIN_ROWS, carRow).concat([uRow('u1', true), uRow('u2', true)])), 'B');
var g = D.groupOf([uRow('u1', true), uRow('u0', false)]);
eq('...listed by id and figures alone', g.violations, [{ id: 'u1', miles: 4, crow: 7.2 }]);
eq('...the unconfirmed apart, to look at', g.unconfirmed, [{ id: 'u0', miles: 4, crow: 7.2 }]);
eq('neither fits: the card half way between: C',
   verdict(many(D.MIN_ROWS, carRow).map(function (r) {
     return Object.assign(r, D.residualsOf({ miles: 6.8, r1: r.r1, r2: r.r2, odo: 8.1, odoToPickup: 2.4 }), { miles: 6.8 });
   })), 'C');

var split = D.decide(many(D.MIN_ROWS, carRow).concat(many(D.MIN_ROWS, storeRow)));
eq('stops cards from the car', split.shapes.stops.verdict.verdict, 'A');
eq('plus cards from the store', split.shapes.plus.verdict.verdict, 'B');
eq('shapes that decide differently: C overall', split.verdict.verdict, 'C');
var same = D.decide(many(D.MIN_ROWS, carRow));
eq('one shape, deciding: its verdict overall', same.verdict.verdict, 'A');

/* --- the measurement, its questions stood in for -------------------------- */

(async function () {
  // The store 0.03 deg north of the fix: 2.07 mi crow.
  var STORE = { lat: FIX.lat + 0.03, lon: FIX.lon };
  var END = { lat: FIX.lat + 0.03, lon: FIX.lon + 0.06 };
  var far = { lat: FIX.lat + 0.12, lon: FIX.lon };            // 8.3 mi crow
  var offers = [
    offer('o-sole', { miles: 8 }),
    offer('o-with', { miles: 8 }),
    offer('o-addon', { miles: 8 }),
    // Its door line printed its town: confirmed.
    offer('o-far', { miles: 4 }),
    // No door printed, but taken, and its pickup pinned at the door found.
    offer('o-far2', { miles: 4, pickup: 'Tellmoor Noodle Bar', text: PLUS_TEXT.replace('7.8 mi', '4 mi')
                      + '\nTellmoor Noodle Bar' }),
    // No door printed and never taken: the search's word alone.
    offer('o-guess', { miles: 4, pickup: 'Tellmoor Noodle Bar', text: PLUS_TEXT.replace('7.8 mi', '4 mi')
                       + '\nTellmoor Noodle Bar' }),
    // Read ten minutes into o-sole, a town printed, its store far: the card
    // may count from o-sole's end, so it is no violation at all.
    offer('o-stacked', { miles: 4, at: 1767000600000 }),
    offer('o-early', { earlyLook: true }),
    offer('o-uber', { app: 'uber' }),
  ];
  var records = [
    { kind: 'order', offer: 'o-sole', app: 'doordash', with: null, links: { addon: false },
      pickups: [{ at: STORE }], dropoff: { at: END, armed: true }, how: 'gps',
      drive: { miles: 8.1, toPickup: 2.4, from: 'took' }, times: { took: 1767000060000, ended: 1767001800000 } },
    { kind: 'order', offer: 'o-with', app: 'doordash', with: ['h0'], links: {}, how: 'drop', pickups: [{ at: STORE }],
      drive: { miles: 8, toPickup: 2, from: 'took' } },
    { kind: 'order', offer: 'o-addon', app: 'doordash', with: null, links: { addon: true }, how: 'drop', pickups: [{ at: STORE }],
      drive: { miles: 8, toPickup: 2, from: 'took' } },
    { kind: 'order', offer: 'o-far2', app: 'doordash', with: ['h9'], links: {}, how: 'drop', pickups: [{ at: far }],
      drive: { miles: 9, toPickup: 8, from: 'took' } },
  ];
  var asked = { place: [], road: [] };
  var ask = {
    place: async function (row) {
      asked.place.push(row.id);
      return /^o-(far|guess|stacked)/.test(row.id) ? { at: far, level: 'door' }
        : row.id === 'o-with' ? { at: STORE, level: 'name' } : { at: STORE, level: 'door' };
    },
    road: async function (pts) {
      asked.road.push(pts.length);
      var mi = 0;
      for (var i = 1; i < pts.length; i++) mi += MV.crowMiles(pts[i - 1], pts[i]) * 1.2;
      return mi;
    },
    endAt: async function () { return null; },
    driven: async function () { return 8.0; },
  };
  var m = await D.measure({ offers: offers, records: records }, ask);
  eq('rows left out, by why', m.counts.refused, { held: 1, early: 1, app: 1 });
  eq('the taken ones, and why three are not alone', [m.counts.taken, m.counts.sole], [4, { with: 2, addon: 1 }]);
  var t = m.rows.filter(function (r) { return r.set === 'T'; });
  eq('one taken alone is measured on the road', t.map(function (r) { return r.id; }), ['o-sole']);
  ok('...its road from the car and on to the end', t[0].r1 > 2 && t[0].r2 > 4 && t[0].rCar !== null);
  eq('...and its odometer', [t[0].oCar, t[0].oStore], [-0.1, 2.3]);
  eq('the odometer against the GPS log', m.counts.logChecked, 1);
  var u = m.rows.filter(function (r) { return r.set === 'U'; });
  eq('door-level stores only, taken or not', u.map(function (r) { return r.id; }).sort(),
     ['o-addon', 'o-far', 'o-far2', 'o-guess', 'o-sole']);
  eq('stores 8.3 mi crow from 4 mi cards are violations', u.filter(function (r) { return r.violation; })
     .map(function (r) { return r.id; }).sort(), ['o-far', 'o-far2', 'o-guess']);
  eq('...confirmed by the printed town and by the pickup pin', u.filter(function (r) { return r.confirmed; })
     .map(function (r) { return r.id; }).sort(), ['o-far', 'o-far2']);
  eq('...the search\'s word alone set apart', m.decision.all.unconfirmed.map(function (v) { return v.id; }), ['o-guess']);
  eq('two confirmed are B', m.decision.verdict.verdict, 'B');
  eq('...one a stops card, one a plus card, each C alone',
     [m.decision.shapes.stops.V, m.decision.shapes.stops.verdict.verdict,
      m.decision.shapes.plus.V, m.decision.shapes.plus.verdict.verdict], [1, 'C', 1, 'C']);

  // The stacked card alone beside the sole order: 8 mi crow on a 4 mi card,
  // its town printed, and still no violation, so no B.
  var m2 = await D.measure({ offers: [offers[0], offers[6]], records: [records[0]] }, ask);
  eq('a card read with an order held is left out', m2.counts.refused, { held: 1 });
  ok('...is no row in U', !m2.rows.some(function (r) { return r.id === 'o-stacked'; }));
  ok('...and the verdict is not B', m2.decision.verdict.verdict !== 'B');

  var words = D.render(m);
  ok('the words name the verdict', /VERDICT B/.test(words));
  ok('...and the violating card by its id', /o-far/.test(words));
  ok('...and the one to look at', /to look at.*o-guess/.test(words));
  var json = JSON.stringify({ counts: m.counts, decision: m.decision });
  [String(FIX.lat).slice(0, 5), String(FIX.lon).slice(0, 5), 'Velvet', 'Vosk', 'Tellmoor', 'Harrowen']
    .forEach(function (s) {
      ok('no "' + s + '" in what it prints', words.indexOf(s) === -1 && json.indexOf(s) === -1);
    });

  eq('the server defaults to the NucBox\'s copy', D.parseArgs([]).server, 'http://localhost:8082');
  eq('--json and --gps are read', [D.parseArgs(['--json']).json, !!D.parseArgs(['--gps', '/x']).gps], [true, true]);
  var threw = null;
  try { D.parseArgs(['--router', 'localhost:5000']); } catch (e) { threw = e.message; }
  eq('a router that is no URL is refused', threw, '--router is an http(s) URL');

  // Read-only: nothing in it opens a file to write.
  var src = require('fs').readFileSync(require('path').join(__dirname, '..', 'tools', 'measure_dd_miles.js'), 'utf8');
  ok('nothing is written', !/writeFile|createWriteStream|appendFile|renameSync|mkdirSync/.test(src));

  console.log(fail ? '\n' + pass + ' passed, ' + fail + ' FAILED' : '\nAll ' + pass + ' DoorDash-miles checks passed');
  process.exitCode = fail ? 1 : 0;
}()).catch(function (e) {
  console.log('FAIL  the suite threw: ' + (e && e.stack || e));
  process.exitCode = 1;
});
