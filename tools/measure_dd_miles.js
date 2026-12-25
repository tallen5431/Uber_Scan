/* Where DoorDash's printed miles start: at the car, or at the store.
 *
 *   node tools/measure_dd_miles.js http://localhost:8082 --router http://localhost:5000 \
 *        --nominatim http://localhost:8088 [--gps ~/gpslog] [--since YYYY-MM-DD] [--json]
 *
 * This decides a rule rather than implementing one, as measure_places.js
 * did. Every DoorDash card ("2 stops (5.9 mi) · 28 min", "7.8 mi + 24 min")
 * is one leg with no printed total, so map-view.js cardYardstick calls it
 * 'shape' and the detour figure and the pin refusal are withheld for every
 * one of them: whether the figure counts the drive to the store "is not known
 * until it is seen" (the comment there, and tools/report/place.js). Yet
 * bandTarget already treats a `stops >= 2` card's miles as starting at the car
 * (its pickup target an upper bound from the fix, its dropoff target the
 * miles less the road to the pickup), on the strength of a sentence in
 * AUDITS-DONE.md's distance-band entry that nobody measured. One of the two is
 * wrong, and which one is a fact about these cards, on disk on the NucBox.
 *
 * The decision rules are fixed HERE, before the first run (AUDITS.md, Open,
 * "Where DoorDash's printed miles start"), so the answer cannot be shaped to
 * the data. `verdictOf` is the whole of them; the code change each outcome
 * leads to is in the AUDITS entry, not here: this file changes nothing.
 *
 * Two tests, each from what the record already holds:
 *
 *   U  offers (taken or not) whose store pins at DOOR level inside the card's
 *      sixty-mile box round its fix. One-sided: if the miles start at the car,
 *      the store can be no farther from the fix in a straight line than the
 *      whole card plus SLACK_MI, so a store beyond that is a VIOLATION, and a
 *      few clean ones rule "starts at the car" out. Not a card read with
 *      another order in the car (`heldWhen`), whose miles may start at that
 *      order's end; and a violation is clean only when its door is confirmed
 *      (`confirmed`), not one search's guess in a sixty-mile box. Placed in
 *      the shape disc on purpose: a disc of the card's own miles would refuse
 *      every door that could violate, and the test would pass by construction.
 *   T  orders taken alone (no other order in the car, not an add-on, the
 *      odometer counted from the Took, ended by a delivery: server.js
 *      ORDER_DELIVERY_ENDS): the router's road F -> store(s) -> end
 *      against the card, both ways (rCar = M - (R1 + R2), rStore = M - R2),
 *      and the odometer's own split, which needs no pin at all (oCar = M -
 *      drive.miles, oStore = M - (drive.miles - drive.toPickup)).
 *
 * Only rows whose drive to the store is long enough to tell the two readings
 * apart count towards the verdict (`discriminates`): with the store a few
 * hundred yards from the car both fit inside the slack, and a pile of such
 * rows would make either reading look confirmed.
 *
 * Read-only. It reads /api/journal, asks the NucBox's search and router, and
 * reads the GPS log if named; it writes nothing, and its answers are kept in
 * memory only (no cache file: the places report's holds real places and is
 * refused inside the repository, and this run is a one-off). It prints ids
 * and figures, never a coordinate, an address or a store's name.
 */

'use strict';

var A = require('../advice.js');
var MV = require('../map-view.js');
var OP = require('../offer-parser.js');
var ST = require('./report/stats.js');
var PL = require('./report/place.js');
var TB = require('./report/tables.js');

/* --- the rules, fixed before the first run ------------------------------- */

// A fix older than this when the card landed is a car that may have moved a
// block or two since the platform measured: the yard plan's figure, the same
// five seconds the stale gate's own margin is drawn round.
var FRESH_S = 5;
// map-view.js's slack, read from there: the motion between the platform's
// measurement and the rig's fix, and a door's distance from the kerb.
var SLACK_MI = MV.SLACK_MI;
// A row tells the readings apart only when its drive to the store is at least
// this long and this share of the card: below either, the two readings differ
// by less than the router's and the slack's own noise.
var SPLIT_MI = 1.5;
var SPLIT_SHARE = 0.2;
// Rows in the discriminating subset before a reading is declared: the
// reports' MIN_N (trends.js FLOOR), the floor under a median worth acting on.
var MIN_ROWS = ST.MIN_N;
// ...and odometer rows before the odometer is said to agree: the reports'
// floor under a descriptive median (trends.js DAY_MIN).
var ODO_MIN = ST.DROP_MIN_N;
// A reading fits when its median miss is within the larger of these: half a
// mile (the slack), or a tenth of the subset's median card.
var FIT_MI = 0.5;
var FIT_SHARE = 0.1;
// "Starts at the store" by the road needs the car reading to OVERSHOOT by at
// least this much: the router's car -> store -> end longer than the card by
// a mile or more, on the median row.
var STORE_SHORT_MI = 1;
// Clean violations before they vote B. One is a single search's word: the
// U doors are looked for in a sixty-mile box on purpose, so a printed door
// with no town that the search matches to the same number and street a
// town over is a door-level pin miles off, and one such miss would outvote
// thirty road rows. Two confirmed ones (see `confirmed`) are two stores the
// cards and the search agree on; one alone holds A back (C) and is printed
// by id to be looked at, as is every unconfirmed one.
var V_MIN = 2;
// How an order's end is the GPS's own (server.js ORDER_RULES' 'gps', and a
// Drop the watch finished at a door or an area): a Drop press can be minutes
// early or late, and the place the car stood then is not the door.
var GPS_ENDS = ['gps'];
/* The ends that mean the food was handed over: server.js ORDER_DELIVERY_ENDS.
 * An expiry's odometer runs to when the clock ran out, a taken-back order may
 * never have been driven; both "measure nothing" there, and here they voted
 * for "from the store" with the miles driven after (or never). */
var DELIVERY_ENDS = ['drop', 'gps', 'chooser'];
var GPS_FINISH = ['door', 'area'];
var SHAPES = ['stops', 'plus', 'deadline', 'other'];

/* --- which rows, and why not --------------------------------------------- */

/* Null for an offer row this measures, else the word it is counted under. */
function whyNot(o) {
  if (!o || typeof o !== 'object') return 'nothing';
  if (o.app !== 'doordash') return 'app';
  if (typeof o.miles !== 'number' || !isFinite(o.miles) || !(o.miles > 0)) return 'miles';
  if (!MV.fixOf(o)) return 'fix';
  if (typeof o.gpsAge !== 'number' || !(o.gpsAge <= FRESH_S)) return 'stale';
  if (o.doubt) return 'doubt';
  if (o.milesUncertain) return 'uncertain';
  if (!A.trustworthy(o)) return 'untrusted';
  // Offered inside a job: nothing says whether it counts from the car or
  // from that job's end (cardYardstick's 'early'), so it measures neither.
  if (o.earlyLook) return 'early';
  return null;
}

/* Every taken order's time in the car, [{id, tookAt, endedAt}]: the
 * journal's `taken` (server.js takenRuns), else the records' own Took and
 * end. The id is the offer's, as place.js heldEndsOf keys them. */
function heldWindows(body) {
  var out = [], seen = Object.create(null);
  function add(id, took, ended) {
    if (typeof id !== 'string' || num(took) === null || num(ended) === null || !(ended > took)) return;
    var k = id + '@' + took;
    if (seen[k]) return;
    seen[k] = true;
    out.push({ id: id, tookAt: took, endedAt: ended });
  }
  (Array.isArray(body && body.taken) ? body.taken : []).forEach(function (t) {
    if (t) add(t.id, t.tookAt, t.endedAt);
  });
  (Array.isArray(body && body.records) ? body.records : []).forEach(function (r) {
    if (r && r.times && (r.kind === undefined || r.kind === 'order')) add(r.offer, r.times.took, r.times.ended);
  });
  return out;
}

/* Whether a card was read with ANOTHER order in the car: place.js afterFor's
 * own test (seenAt strictly inside a window, its own order aside). Such a
 * card may print miles from the held order's END, not the car (AUDITS.md,
 * the Open entry of 7 Nov, (5): the owner's 29 Oct shift, #6, 4.3 mi from
 * #5's door), and not every one is flagged an Early look: its correct store
 * can sit beyond the card's miles from the car and read as a violation, so
 * it measures neither reading. */
function heldWhen(o, windows) {
  var when = ST.seenAt(o);
  if (num(when) === null) return false;
  return (windows || []).some(function (h) { return h.id !== o.id && h.tookAt < when && when < h.endedAt; });
}

/* Whether a violating door is the right door, not a search's guess at a
 * same-named street elsewhere in the box: the card printed its town or ZIP
 * (place.js printedTown on the door line), or the order was taken and the
 * door is within AGREE_MI, the rig's "one place", of where the record pinned
 * its first pickup. */
function confirmed(row, at, pickupAt) {
  if (PL.printedTown(row && row.pickupLine)) return true;
  return !!(at && pickupAt && num(pickupAt.lat) !== null && num(pickupAt.lon) !== null
            && MV.crowMiles(at, pickupAt) <= MV.AGREE_MI);
}

/* The card's shape, off the shared parser's reading of its text. The three
 * may differ — the stops card shows its store, the "+" card often none — so
 * each is judged on its own as well as together. */
function shapeOf(parsed) {
  if (!parsed) return 'other';
  if (typeof parsed.stops === 'number' && parsed.stops >= 1) return 'stops';
  if (parsed.deliverBy && !(parsed.minutes > 0)) return 'deadline';
  if ((parsed.legs || 0) >= 1) return 'plus';
  return 'other';
}

/* The row as the places report places it: the offer line, with the store's
 * door and the list of stores read back off its text by offer-parser.js (the
 * offer line keeps neither), and the yardstick's inputs set so its disc is
 * the sixty-mile box whatever cardYardstick comes to say of DoorDash: a disc
 * of the card's own miles would refuse every door that could violate. */
function rowFor(o) {
  var parsed = typeof o.text === 'string' && o.text ? OP.parse(o.text) : null;
  var row = Object.assign({}, o, { hasTotal: false, legs: 1, toPickupMiles: null, after: null });
  if (parsed) {
    if (!row.pickup && parsed.pickup) row.pickup = parsed.pickup;
    if (parsed.pickupLine) row.pickupLine = parsed.pickupLine;
    if (Array.isArray(parsed.places)) row.places = parsed.places;
    if (Array.isArray(parsed.placeDoors)) row.placeDoors = parsed.placeDoors;
    if (typeof parsed.stops === 'number') row.stops = parsed.stops;
  }
  return { row: row, parsed: parsed, shape: shapeOf(parsed) };
}

/* An order taken alone, whose odometer counts from its Took to a delivery:
 * null, or why not ('end' for an expiry, a take-back or a screen's end). `with` lists the other orders in the car at its Took. */
function soleWhyNot(r) {
  if (!r || r.app !== 'doordash') return 'app';
  if (DELIVERY_ENDS.indexOf(r.how) < 0) return 'end';
  if (Array.isArray(r.with) && r.with.length) return 'with';
  if (r.links && (r.links.addon || r.links.addonTo)) return 'addon';
  if (r.drive && r.drive.from === 'restart') return 'restart';
  return null;
}

function gpsEnded(r) {
  return !!r && (GPS_ENDS.indexOf(r.how) >= 0 || GPS_FINISH.indexOf(r.finish) >= 0);
}

function num(v) { return typeof v === 'number' && isFinite(v) ? v : null; }

/* Whether a row's drive to the store is long enough to tell the readings
 * apart. `split` is the road to the store (R1), else the odometer's. */
function discriminates(split, miles) {
  return num(split) !== null && num(miles) !== null && split >= SPLIT_MI && split >= SPLIT_SHARE * miles;
}

/* The straight line from the fix to a door-level store against the card. */
function violates(crow, miles) {
  return num(crow) !== null && num(miles) !== null && crow > miles + SLACK_MI;
}

/* The four misses, each null where an input is: { rCar, rStore, oCar, oStore }. */
function residualsOf(x) {
  var M = num(x.miles), r1 = num(x.r1), r2 = num(x.r2), odo = num(x.odo), to = num(x.odoToPickup);
  function r(v) { return v === null ? null : Math.round(v * 100) / 100; }
  return {
    rCar: M !== null && r1 !== null && r2 !== null ? r(M - (r1 + r2)) : null,
    rStore: M !== null && r2 !== null ? r(M - r2) : null,
    oCar: M !== null && odo !== null ? r(M - odo) : null,
    oStore: M !== null && odo !== null && to !== null && odo >= to ? r(M - (odo - to)) : null,
  };
}

/* { n, median, p10, p90 } of a list, by advice.js's one quantile. */
function spread(xs) {
  var s = xs.filter(function (v) { return num(v) !== null; }).sort(function (a, b) { return a - b; });
  function r(v) { return v === null ? null : Math.round(v * 100) / 100; }
  return { n: s.length, median: r(A.quantile(s, 0.5)), p10: r(A.quantile(s, 0.1)), p90: r(A.quantile(s, 0.9)) };
}

/* One group's figures (all shapes, or one): the rows are the measured ones
 * { id, set: 'U'|'T', shape, miles, crow, violation, r1, r2, ... }. */
function groupOf(rows) {
  var u = rows.filter(function (x) { return x.set === 'U'; });
  var clean = u.filter(function (x) { return x.violation && x.confirmed; });
  var look = u.filter(function (x) { return x.violation && !x.confirmed; });
  function brief(x) { return { id: x.id, miles: x.miles, crow: Math.round(x.crow * 100) / 100 }; }
  var t = rows.filter(function (x) { return x.set === 'T'; });
  var road = t.filter(function (x) { return x.rCar !== null && x.rStore !== null && discriminates(x.r1, x.miles); });
  var odo = t.filter(function (x) {
    return x.oCar !== null && x.oStore !== null && discriminates(x.r1 !== null ? x.r1 : x.odoToPickup, x.miles);
  });
  function abs(list, k) { return list.map(function (x) { return Math.abs(x[k]); }); }
  return {
    U: u.length, T: t.length,
    V: clean.length,
    violations: clean.map(brief),
    unconfirmed: look.map(brief),
    road: road.length,
    miles: spread(road.map(function (x) { return x.miles; })),
    rCar: spread(abs(road, 'rCar')), rStore: spread(abs(road, 'rStore')),
    rCarSigned: spread(road.map(function (x) { return x.rCar; })),
    odo: odo.length,
    oCar: spread(abs(odo, 'oCar')), oStore: spread(abs(odo, 'oStore')),
  };
}

/* The verdict on one group: { verdict: 'A'|'B'|'C', why }. A is "starts at
 * the car", B "starts at the store", C neither shown. In this order:
 *   B  V_MIN clean violations or more (a confirmed door-level store farther
 *      from the fix than the whole card and the slack cannot be on a trip
 *      that starts at the car);
 *   C  one clean violation: not enough for B, and it rules A out until it
 *      is looked at;
 *   C  fewer than MIN_ROWS rows in the discriminating subset;
 *   A  the car reading's median miss within the fit, smaller than the store
 *      reading's, and the odometer (ODO_MIN rows at least) agreeing;
 *   B  the store reading's median miss within the fit while the car reading
 *      overshoots by STORE_SHORT_MI or more;
 *   C  anything else. */
function verdictOf(g) {
  if (g.V >= V_MIN) {
    return { verdict: 'B', why: g.V + ' confirmed door-level stores farther from the fix than the card\'s whole miles' };
  }
  if (g.V > 0) {
    return { verdict: 'C', why: 'one confirmed door-level store farther from the fix than the card\'s whole miles ('
             + V_MIN + ' wanted for B): look at it before anything else' };
  }
  if (g.road < MIN_ROWS) {
    return { verdict: 'C', why: 'too few rows that tell the readings apart: ' + g.road + ' of the ' + MIN_ROWS + ' wanted' };
  }
  var fit = Math.max(FIT_MI, FIT_SHARE * (g.miles.median || 0));
  var car = g.rCar.median, store = g.rStore.median;
  if (car <= fit && car < store) {
    if (g.odo < ODO_MIN) {
      return { verdict: 'C', why: 'the road fits the car reading, but only ' + g.odo + ' odometer rows (' + ODO_MIN
               + ' wanted) to agree' };
    }
    if (!(g.oCar.median < g.oStore.median)) {
      return { verdict: 'C', why: 'the road fits the car reading and the odometer does not' };
    }
    return { verdict: 'A', why: 'median miss ' + car + ' mi from the car against ' + store + ' from the store (fit '
             + Math.round(fit * 100) / 100 + '), the odometer agreeing' };
  }
  if (store <= fit && g.rCarSigned.median <= -STORE_SHORT_MI) {
    return { verdict: 'B', why: 'median miss ' + store + ' mi from the store, the car reading over by '
             + Math.abs(g.rCarSigned.median) + ' mi' };
  }
  return { verdict: 'C', why: 'neither reading fits (median miss ' + car + ' from the car, ' + store
           + ' from the store, fit ' + Math.round(fit * 100) / 100 + ')' };
}

/* The whole answer over every measured row: every shape's figures and
 * verdict, and the overall one, which is C when two shapes that each decide
 * decide differently. */
function decide(rows) {
  var all = groupOf(rows);
  all.verdict = verdictOf(all);
  var shapes = {};
  SHAPES.forEach(function (s) {
    var g = groupOf(rows.filter(function (x) { return x.shape === s; }));
    if (!g.U && !g.T) return;
    g.verdict = verdictOf(g);
    shapes[s] = g;
  });
  var overall = all.verdict;
  var deciding = Object.keys(shapes).filter(function (s) { return shapes[s].verdict.verdict !== 'C'; });
  var differ = deciding.filter(function (s) { return shapes[s].verdict.verdict !== overall.verdict; });
  if (overall.verdict !== 'C' && differ.length) {
    overall = { verdict: 'C', why: 'the shapes disagree: ' + deciding.map(function (s) {
      return s + ' ' + shapes[s].verdict.verdict;
    }).join(', ') + ' (all together ' + all.verdict.verdict + ')' };
  }
  return { all: all, shapes: shapes, verdict: overall };
}

/* --- the measurement ----------------------------------------------------- */

/* Every row measured, off the journal's reply and four questions asked of
 * the outside world, each a function so the checks can stand in for it:
 *   place(row)     a store placed as the places report places it:
 *                  { at, level } or { at: null, why };
 *   road(points)   the router's miles along points in order, or null;
 *   endAt(record)  where a taken order ended by the GPS log, or null;
 *   driven(record) the GPS log's miles from its Took to its end, or null.
 * Returns { rows, counts, decision }. */
async function measure(body, ask) {
  var offers = Array.isArray(body && body.offers) ? body.offers : [];
  var records = Array.isArray(body && body.records) ? body.records : [];
  var windows = heldWindows(body);
  var counts = { offers: offers.length, refused: {}, used: 0, taken: 0, sole: {}, pins: {},
                 placed: 0, door: 0, roadless: 0, ends: { pin: 0, gps: 0, none: 0 }, logChecked: 0,
                 logDiff: null };
  function tally(where, k) { where[k] = (where[k] || 0) + 1; }
  var kept = Object.create(null);
  offers.forEach(function (o) {
    var why = whyNot(o);
    if (why) { tally(counts.refused, why); return; }
    if (typeof o.id !== 'string') { tally(counts.refused, 'id'); return; }
    // Out of both sets: a T row read while held is 'with' anyway, or taken
    // after the held order ended on a card that may still count from its end.
    if (heldWhen(o, windows)) { tally(counts.refused, 'held'); return; }
    counts.used += 1;
    kept[o.id] = o;
  });

  var rows = [];
  var takenIds = Object.create(null);
  var pickedAt = Object.create(null);
  var logDiffs = [];
  for (var i = 0; i < records.length; i++) {
    var r = records[i];
    if (!r || r.kind !== undefined && r.kind !== 'order') continue;
    var o = kept[r.offer];
    if (!o) continue;
    counts.taken += 1;
    takenIds[o.id] = true;
    var p0 = Array.isArray(r.pickups) && r.pickups[0] && r.pickups[0].at;
    if (p0 && !pickedAt[o.id]) pickedAt[o.id] = p0;
    var why = soleWhyNot(r);
    if (why) { tally(counts.sole, why); continue; }
    var c = rowFor(o);
    var fix = MV.fixOf(o);
    var drive = r.drive || {};
    var picks = Array.isArray(r.pickups) ? r.pickups : [];
    var stores = picks.map(function (p) { return p && p.at && num(p.at.lat) !== null ? p.at : null; });
    var end = null;
    if (r.dropoff && r.dropoff.armed && r.dropoff.at) { end = r.dropoff.at; counts.ends.pin += 1; }
    else if (gpsEnded(r)) {
      end = await ask.endAt(r);
      counts.ends[end ? 'gps' : 'none'] += 1;
    } else counts.ends.none += 1;
    var r1 = null, r2 = null;
    if (stores.length && stores.every(Boolean)) {
      r1 = await ask.road([fix, stores[0]]);
      if (end) r2 = await ask.road(stores.concat([end]));
      if (r1 === null || (end && r2 === null)) counts.roadless += 1;
    } else tally(counts.pins, stores.length ? 'some' : 'none');
    var odo = num(drive.miles);
    var log = ask.driven ? await ask.driven(r) : null;
    if (odo !== null && num(log) !== null) logDiffs.push(Math.abs(odo - log));
    var res = residualsOf({ miles: o.miles, r1: r1, r2: r2, odo: odo, odoToPickup: num(drive.toPickup) });
    rows.push(Object.assign({ id: o.id, set: 'T', shape: c.shape, miles: o.miles, crow: null, violation: false,
                              r1: r1, r2: r2, odoToPickup: num(drive.toPickup) }, res));
  }
  counts.logChecked = logDiffs.length;
  counts.logDiff = logDiffs.length ? spread(logDiffs) : null;

  // Every kept offer, taken or not, for the one-sided test: the store as the
  // places report places it, a door-level point only.
  var ids = Object.keys(kept);
  for (var j = 0; j < ids.length; j++) {
    var off = kept[ids[j]];
    var cc = rowFor(off);
    if (!cc.row.pickup) { tally(counts.pins, 'nopickup'); continue; }
    var placed = await ask.place(cc.row);
    if (!placed || !placed.at) continue;
    counts.placed += 1;
    if (placed.level !== 'door') continue;
    counts.door += 1;
    var crow = MV.crowMiles(MV.fixOf(off), placed.at);
    var bad = violates(crow, off.miles);
    rows.push({ id: off.id, set: 'U', shape: cc.shape, miles: off.miles, crow: crow,
                violation: bad, confirmed: bad && confirmed(cc.row, placed.at, pickedAt[off.id]),
                taken: !!takenIds[off.id],
                r1: null, r2: null, odoToPickup: null, rCar: null, rStore: null, oCar: null, oStore: null });
  }
  return { rows: rows, counts: counts, decision: decide(rows) };
}

/* --- the words ----------------------------------------------------------- */

function render(m) {
  var out = [];
  function line(s) { out.push(s === undefined ? '' : s); }
  function sp(s) {
    return s.n ? 'median ' + s.median + '  p10 ' + s.p10 + '  p90 ' + s.p90 + '  (n ' + s.n + ')' : 'none';
  }
  var c = m.counts;
  line('Offers read: ' + c.offers + ';  DoorDash rows measured: ' + c.used);
  Object.keys(c.refused).sort(function (a, b) { return c.refused[b] - c.refused[a]; }).forEach(function (k) {
    line('  left out, ' + k.padEnd(10) + String(c.refused[k]).padStart(6));
  });
  line('Taken of them: ' + c.taken + ';  left out of T (not alone, or not delivered): '
       + JSON.stringify(c.sole));
  line('  ends: pinned door ' + c.ends.pin + ', GPS log ' + c.ends.gps + ', none ' + c.ends.none
       + ';  stores unpinned: ' + JSON.stringify(c.pins) + ';  router silent: ' + c.roadless);
  if (c.logChecked) line('  odometer against the GPS log, |difference| mi: ' + sp(c.logDiff));
  line('Stores placed: ' + c.placed + ', at door level: ' + c.door);
  function group(name, g) {
    line();
    line('=== ' + name + ' ===');
    line('  U (door-level stores)  ' + g.U + ';  violations, confirmed ' + g.V + ' (' + V_MIN
         + ' wanted for B), to look at ' + g.unconfirmed.length);
    g.violations.slice(0, 20).forEach(function (v) {
      line('    ' + v.id + '  card ' + v.miles + ' mi, store ' + v.crow + ' mi crow from the fix');
    });
    g.unconfirmed.slice(0, 20).forEach(function (v) {
      line('    to look at, no town printed or pin to agree: ' + v.id + '  card ' + v.miles + ' mi, store '
           + v.crow + ' mi crow');
    });
    line('  T (taken alone)        ' + g.T + ';  telling the readings apart: road ' + g.road + ', odometer ' + g.odo);
    line('  card miles             ' + sp(g.miles));
    line('  |miss| from the car    ' + sp(g.rCar));
    line('  |miss| from the store  ' + sp(g.rStore));
    line('  miss from the car, signed ' + sp(g.rCarSigned));
    line('  odometer |miss|, car   ' + sp(g.oCar));
    line('  odometer |miss|, store ' + sp(g.oStore));
    line('  verdict ' + g.verdict.verdict + ': ' + g.verdict.why);
  }
  group('every shape', m.decision.all);
  Object.keys(m.decision.shapes).forEach(function (s) { group('"' + s + '" cards', m.decision.shapes[s]); });
  line();
  var v = m.decision.verdict;
  line('VERDICT ' + v.verdict + ' — ' + ({ A: 'DoorDash\'s miles start at the car',
                                          B: 'DoorDash\'s miles start at the store',
                                          C: 'not shown either way' })[v.verdict] + ': ' + v.why);
  line('What each verdict changes: AUDITS.md, Open, "Where DoorDash\'s printed miles start".');
  return out.join('\n');
}

/* --- the outside world --------------------------------------------------- */

function home(p) {
  var os = require('os'), path = require('path');
  return p && p[0] === '~' ? path.join(os.homedir(), p.slice(1)) : p;
}

function parseArgs(argv) {
  var o = { server: null, router: 'http://localhost:5000', nominatim: 'http://localhost:8088', gps: null,
            since: null, json: false, streets: null };
  for (var i = 0; i < argv.length; i++) {
    var a = argv[i];
    var val = function () { if (i + 1 >= argv.length) throw new Error(a + ' wants a value'); return argv[++i]; };
    if (a === '--router') o.router = val();
    else if (a === '--nominatim') o.nominatim = val();
    else if (a === '--streets') o.streets = val();
    else if (a === '--gps') o.gps = home(val());
    else if (a === '--since') o.since = val();
    else if (a === '--json') o.json = true;
    else if (a === '-h' || a === '--help') o.help = true;
    else if (/^--/.test(a)) throw new Error('unknown option ' + a);
    else if (!o.server) o.server = a;
    else throw new Error('one server address, not two');
  }
  if (!o.server) o.server = 'http://localhost:8082';
  if (o.since && !/^\d{4}-\d\d-\d\d$/.test(o.since)) throw new Error('--since is YYYY-MM-DD');
  [['server', o.server], ['--router', o.router], ['--nominatim', o.nominatim], ['--streets', o.streets]]
    .forEach(function (x) { if (x[1] && !/^https?:\/\//.test(x[1])) throw new Error(x[0] + ' is an http(s) URL'); });
  return o;
}

var USAGE = [
  'usage: node tools/measure_dd_miles.js [http://localhost:8082] [--router http://localhost:5000]',
  '         [--nominatim http://localhost:8088] [--streets URL] [--gps ~/gpslog] [--since YYYY-MM-DD] [--json]',
  '',
  'Run on the NucBox. Reads the copy at home (its /api/journal), places DoorDash stores with the',
  'NucBox\'s own search, asks its router for the road, and prints whether DoorDash\'s printed',
  'miles start at the car (A), at the store (B), or neither is shown (C), by the rules fixed in',
  'AUDITS.md, Open. Writes nothing; prints ids and figures, never a place.',
].join('\n');

/* The router's miles along `points` (OSRM's route service, as server.js asks
 * it), or null. Kept in memory by the question. */
function roadAsker(router, memo) {
  return async function (points) {
    if (!points.every(function (p) { return p && num(p.lat) !== null && num(p.lon) !== null; })) return null;
    var key = points.map(function (p) { return p.lon.toFixed(5) + ',' + p.lat.toFixed(5); }).join(';');
    if (memo.has(key)) return memo.get(key);
    var miles = null;
    try {
      var res = await fetch(router.replace(/\/+$/, '') + '/route/v1/driving/' + key + '?overview=false');
      var body = res.ok ? await res.json() : null;
      var d = body && body.code === 'Ok' && body.routes && body.routes[0] ? num(body.routes[0].distance) : null;
      miles = d === null ? null : d / 1609.344;
    } catch (e) { miles = null; }
    memo.set(key, miles);
    return miles;
  };
}

async function main(argv) {
  var o;
  try { o = parseArgs(argv); } catch (e) {
    console.error(e.message + '\n\n' + USAGE);
    process.exitCode = 2;
    return;
  }
  if (o.help) { console.log(USAGE); return; }
  // Required here, not at the top: io.js pulls in the whole places report,
  // which the checks of the pure parts above have no use for.
  var IO = require('./report/io.js');
  var sinceMs = null;
  if (o.since) {
    var ymd = o.since.split('-').map(Number);
    sinceMs = new Date(ymd[0], ymd[1] - 1, ymd[2], A.DAY_STARTS_AT).getTime();
  }
  var body;
  try { body = await IO.loadJournal(o.server, sinceMs); } catch (e) {
    console.error('could not read ' + o.server + ': ' + (e && e.message || e));
    process.exitCode = 1;
    return;
  }
  var cache = { answers: {}, hits: 0, fresh: 0, asked: 0, unreachable: 0 };
  var st = await IO.streetsBase(o.server, o.streets);
  var nbx = new MV.NbxSearch({ base: '/api/nbx', gap: MV.NBX_GAP_MS, bandWait: PL.BAND_WAIT_OFFLINE_MS,
    fetch: IO.nbxFetch({ cache: cache, server: o.server, nominatim: o.nominatim, streets: st.base }) });
  var gps = o.gps ? IO.gpsLog(o.gps) : null;
  var ask = {
    place: function (row) { return PL.placeRow(nbx, row, !!st.base, { road: false }); },
    road: roadAsker(o.router, new Map()),
    endAt: async function (r) {
      if (!gps || !r.times || num(r.times.ended) === null) return null;
      var g = await gps.at([r.times.ended]);
      return g && g.at && g.at[0] ? { lat: g.at[0][0], lon: g.at[0][1] } : null;
    },
    driven: async function (r) {
      if (!gps || !r.times || num(r.times.took) === null || num(r.times.ended) === null) return null;
      var f = await gps.fixes(r.times.took, r.times.ended);
      return TB.milesBetween(f && f.fixes, r.times.took, r.times.ended);
    },
  };
  var m;
  try { m = await measure(body, ask); } finally { if (gps) gps.close(); }
  var down = IO.degraded(cache);
  if (down) {
    console.error('warning: ' + down.unreachable + ' of ' + down.asked + ' search questions went unanswered; '
                  + 'the door-level count is short by them');
  }
  if (o.json) {
    // Ids and figures only: the rows' crow miles, never a point.
    console.log(JSON.stringify({ counts: m.counts, decision: m.decision,
                                 rows: m.rows.map(function (x) {
                                   return { id: x.id, set: x.set, shape: x.shape, miles: x.miles,
                                            crow: x.crow === null ? null : Math.round(x.crow * 100) / 100,
                                            violation: x.violation, confirmed: !!x.confirmed, r1: x.r1, r2: x.r2, rCar: x.rCar,
                                            rStore: x.rStore, oCar: x.oCar, oStore: x.oStore };
                                 }) }, null, 1));
  } else {
    console.log(render(m));
  }
}

module.exports = {
  FRESH_S: FRESH_S, SPLIT_MI: SPLIT_MI, SPLIT_SHARE: SPLIT_SHARE, MIN_ROWS: MIN_ROWS, ODO_MIN: ODO_MIN,
  FIT_MI: FIT_MI, FIT_SHARE: FIT_SHARE, STORE_SHORT_MI: STORE_SHORT_MI, V_MIN: V_MIN,
  whyNot: whyNot, heldWindows: heldWindows, heldWhen: heldWhen, confirmed: confirmed, shapeOf: shapeOf, rowFor: rowFor, soleWhyNot: soleWhyNot, gpsEnded: gpsEnded,
  discriminates: discriminates, violates: violates, residualsOf: residualsOf, spread: spread,
  groupOf: groupOf, verdictOf: verdictOf, decide: decide, measure: measure, render: render,
  parseArgs: parseArgs,
};

if (require.main === module) main(process.argv.slice(2));
