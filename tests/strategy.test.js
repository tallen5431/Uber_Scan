/* What $/hr to expect, and what holding out for it was worth.
   Run with: node tests/strategy.test.js

   tools/strategy.js changes no verdict and never reaches the rig, so it is
   held where it could flatter: a curve whose best point is a thin tail, a
   free hour that was really an order in the car, a card read four times
   counted four times, a clock that stepped read as a long delivery, and a
   ratio that leaves the best-looking cards' optimism in. And, for the good
   offers passed on, where it could mislead: a card nobody answered for read
   as taken, a stack read as busy, and a night with the rig off read as
   waiting.

   Every journal here is invented: cards from no real shop, on evenings in
   March 2026 that nobody drove, with no position anywhere. The curve's
   fixtures are built so that its answer is known before it runs; each is
   worked by hand in the comment above it. */

'use strict';

process.env.TZ = process.env.TZ || 'America/New_York';

var S = require('../tools/strategy.js');
var A = require('../advice.js');

var pass = 0, fail = 0;
function eq(name, got, want) {
  if (JSON.stringify(got) === JSON.stringify(want)) { pass += 1; return; }
  fail += 1;
  console.log('FAIL  ' + name + ': got ' + JSON.stringify(got) + ' want ' + JSON.stringify(want));
}
function ok(name, cond) { eq(name, !!cond, true); }
function near(name, got, want, tol) {
  ok(name + ' (got ' + got + ', want ' + want + ')', typeof got === 'number' && Math.abs(got - want) <= (tol || 0.005));
}

// Local ms on 2026-03-<day> at h:m:s, the driver's clock (EST: the clocks
// go forward on the 8th, after every evening here).
function at(day, h, m, s) { return new Date(2026, 2, day, h, m || 0, s || 0).getTime(); }

// A card the rig stands behind. perHour is the panel's: here no running cost,
// so it is pay over the card's minutes.
function card(id, when, pay, minutes, miles, extra) {
  var o = { id: id, at: when, pay: pay, minutes: minutes, miles: miles, perHour: pay / (minutes / 60),
            whole: true, app: 'uber' };
  Object.keys(extra || {}).forEach(function (k) { o[k] = extra[k]; });
  return o;
}

/* One evening, 18:00 to 19:30: fifty cards, evenly spaced, so the run is
 * exactly 1.5 hours and, with no order in the car, all of it free.
 *   30 at $12/hr  ($6.00, 30 min, 3 mi)
 *   15 at $24/hr  ($12.00, 30 min, 6 mi)
 *    5 at $36/hr  ($18.00, 30 min, 6 mi)
 * The kinds interleave so no hour holds one kind only. */
function evening(day, tag, t0h) {
  var out = [], kinds = [];
  for (var i = 0; i < 50; i++) kinds.push(i % 10 === 9 ? 36 : i % 10 >= 6 ? 24 : 12);
  var start = at(day, t0h || 18, 0);
  kinds.forEach(function (k, i) {
    var when = start + Math.round(i * (90 / 49) * 60000);
    if (k === 12) out.push(card(tag + i, when, 6, 30, 3));
    else if (k === 24) out.push(card(tag + i, when, 12, 30, 6));
    else out.push(card(tag + i, when, 18, 30, 6));
  });
  return out;
}

/* --- the curve, cards at their word (no timed orders) --------------------
 *
 * Two evenings: H = 3 free hours, 100 offers.
 *   T <= 12  N=100, P = 2 x (30x6 + 15x12 + 5x18) = 900, C = 3000 min:
 *            900 / (3 + 3000/60)            = 16.98
 *   12 < T <= 24  N=40, P=540, C=1200:  540 / (3 + 20) = 23.48
 *   24 < T <= 36  N=10 (thin, under 30): 180 / (3 + 5) = 22.50
 *   T > 36   none.
 * Best $14 (the first of the equal ones), flat from $14 to $24; $12 is 72%
 * of it, out. Taking everything = the T <= 12 figure. */
var two = evening(2, 'a').concat(evening(3, 'b'));
var r0 = S.analyse({ offers: two, orders: [] });
var P0 = {};
r0.curve.points.forEach(function (p) { P0[p.T] = p; });
eq('every card seen counted once, on two shift days', [r0.counts.offers, r0.counts.outings], [100, 2]);
near('the shift is the two runs, 1.5 h each', r0.counts.shiftHours, 3);
near('...and with no order in the car all of it is free', r0.counts.freeHours, 3);
near('offers per free hour', r0.seen.all.perFreeHour, 33.33);
near('the curve at $10: 900 / (3 + 50)', P0[10].gross, 16.98);
near('...at $12, the same set', P0[12].gross, 16.98);
near('...at $14: 540 / (3 + 20)', P0[14].gross, 23.48);
near('...at $24, still the same 40', P0[24].gross, 23.48);
near('...at $26: 180 / (3 + 5)', P0[26].gross, 22.5);
eq('...and that point is thin (10 offers, under the floor)', [P0[26].n, P0[26].thin], [10, true]);
eq('...past $36 nothing was seen, so no figure', [P0[38].n, P0[38].gross], [0, null]);
eq('the best line is the first of the equal non-thin ones', [r0.curve.best.T, r0.curve.best.value, r0.curve.best.n], [14, 23.48, 40]);
eq('...and the flat region runs from $14 to $24 (not $12, at 72% of it; not the thin $26)',
   [r0.curve.best.from, r0.curve.best.to], [14, 24]);
near('taking everything is the $10 figure', r0.curve.everything.gross, 16.98);
eq('with no timed order the curve takes the cards at their word, and says so',
   [P0[14].ratio, P0[14].ratioFrom, r0.curve.ratioFrom], [1, 'card', 'card']);
eq('two shift days: a curve, but no resampled interval (it needs three)', [r0.curve.drawn, r0.curve.bestCi, r0.curve.boots],
   [true, null, 0]);
eq('...and no held-out check either', r0.heldOut, null);
ok('the summary says how far to trust it', r0.lines.some(function (l) { return /^How far to trust it: thin/.test(l); }));
ok('...and leads with what the offers looked like', /^What offers looked like: 100 offers on 2 shift days/.test(r0.lines[0]));

/* Quartiles: 60 at $12, 30 at $24, 10 at $36, type 7. P25 = P50 = 12;
 * P75 at rank 74.25, inside the $24s; P90 at 89.1: 24 + 0.1 x 12 = 25.2. */
eq('the panel $/hr\'s quartiles and P90 over every card seen', r0.seen.all.ph, { n: 100, p25: 12, p50: 12, p75: 24, p90: 25.2 });
eq('...and $/mi, pay over the card\'s miles: 2.00 for all but the $36s at 3.00 (P90 at rank 89.1: 2.1)',
   [r0.seen.all.pm.p50, r0.seen.all.pm.p90], [2, 2.1]);
eq('by block: every card in 6–9pm', r0.seen.byBlock.map(function (b) { return [b.name, b.n]; }), [['6–9pm', 100]]);
eq('by weekday and weekend: a Monday and a Tuesday', r0.seen.byWeek.map(function (b) { return [b.name, b.n]; }), [['weekday', 100]]);

/* --- the curve with measured time ----------------------------------------
 *
 * The same two evenings, and on each three orders back to back from the
 * last card (19:30, and a millisecond, so that card was seen free):
 * card 20 min, $10 (so $30/hr on the panel), 5 card miles; each really took
 * 30 min and the GPS 6 miles. Holds 19:30-21:00 extend the run and are cut
 * out of it whole, so free stays 3 h; the orders' own
 * cards are not in the offers, so nothing is added to λ.
 *   ratio = 6 x 30 / 6 x 20 = 1.5 for every line up to $30 (six orders at
 *   $30), carried from $30 past it; miles ratio 6/5 = 1.2.
 *   T <= 12        900 / (3 + 1.5 x 50) = 11.54
 *   12 < T <= 24   540 / (3 + 1.5 x 20) = 16.36
 *   24 < T <= 36   180 / (3 + 1.5 x 5)  = 17.14 (thin)
 * Net at $0.30/mi on card miles x 1.2:
 *   T <= 12  M = 420:  (900 - 0.36 x 420) / 78 = 9.60
 *   14..24   M = 240:  (540 - 0.36 x 240) / 33 = 13.75 */
function orders(day, tag) {
  var out = [];
  for (var k = 0; k < 3; k++) {
    var took = at(day, 19, 30) + 1 + k * 30 * 60000;
    out.push({ id: tag + 'o' + k, tookAt: took, endedAt: took + 30 * 60000, app: 'uber', pay: 10,
               cardMinutes: 20, cardMiles: 5, actualMinutes: 30, actualMiles: 6 });
  }
  return out;
}
var ords = orders(2, 'a').concat(orders(3, 'b'));
var r1 = S.analyse({ offers: two, orders: ords, costPerMile: 0.3, target: 25 });
var P1 = {};
r1.curve.points.forEach(function (p) { P1[p.T] = p; });
near('an order held back to back after the run joins it, and is cut out of free time', r1.counts.freeHours, 3);
near('...the shift now runs to the last order\'s end', r1.counts.shiftHours, 6);
eq('six timed orders', [r1.counts.timed, r1.actual.all.ratio, r1.actual.all.mileRatio], [6, 1.5, 1.2]);
near('measured time: $10 = 900 / (3 + 1.5 x 50)', P1[10].gross, 11.54);
near('...$14 = 540 / (3 + 1.5 x 20)', P1[14].gross, 16.36);
near('...$26 = 180 / (3 + 1.5 x 5)', P1[26].gross, 17.14);
eq('the ratio is measured up to the orders\' own $30 and carried past it',
   [P1[30].ratioFrom, P1[32].ratioFrom, P1[32].ratioAt, P1[32].ratio], ['measured', 'carried', 30, 1.5]);
near('net at $10: (900 - 0.30 x 1.2 x 420) / 78', P1[10].net, 9.6);
near('net at $14: (540 - 0.30 x 1.2 x 240) / 33', P1[14].net, 13.75, 0.006);
eq('the net curve\'s best is the same line here', [r1.curve.bestNet.T], [14]);
eq('the driver\'s $25 line is outside the flat region, above it', r1.curve.target, { T: 25, side: 'above' });
eq('a card\'s $/hr reads as card ÷ ratio: $30 cards made $20 actual', [r1.actual.all.cardPH, r1.actual.all.actualPH], [30, 20]);
var band30 = r1.actual.byRate.filter(function (g) { return g.name === '$30–40/hr'; })[0];
eq('...the $30-40 band says so: card ÷ ratio = 30 / 1.5', [band30.timed, band30.expected], [6, 20]);
eq('an order\'s card $/hr with no offer row to join is worked from its pay, and counted', r1.counts.rateFromPay, 6);
ok('the summary names the ratio and what a $25 card turns into',
   r1.lines.some(function (l) { return /ran 1\.50x the card's/.test(l) && /a \$25\/hr card about \$16\.67\/hr actual/.test(l); }));
ok('...the best line, its value and the flat region',
   r1.lines.some(function (l) { return /^Holding out for cards at \$14\+\/hr gave the best shift rate in your record: about \$16\.36\/hr/.test(l)
     && /Anything from \$14 to \$24 gives about the same/.test(l); }));
ok('...the net figure, labelled with the rate and the miles ratio',
   r1.lines.some(function (l) { return /^Net of running cost \(\$0\.30\/mi.*x 1\.20, your GPS ÷ card miles\): best at \$14\+/.test(l); }));
ok('...the driver\'s line', r1.lines.indexOf('Your line, $25, is above that range.') >= 0);
ok('...and that it changes nothing on the rig', /^Descriptive/.test(r1.lines[r1.lines.length - 1]));
ok('no line of it tells anyone what to do', r1.lines.every(function (l) { return !/\byou should\b|\bset your\b|\btake only\b/i.test(l); }));
// Two of the six timed by Uber's earnings screen, the rig not having timed
// them (the caller's timedBy, earnings.js uberTimingFor): counted as timed,
// and said so beside the figure.
var ordsU = ords.map(function (o, i) { return i < 2 ? Object.assign({}, o, { timedBy: 'uber' }) : o; });
var rU = S.analyse({ offers: two, orders: ordsU, costPerMile: 0.3, target: 25 });
eq('orders timed by Uber count as timed, labelled', [rU.counts.timed, rU.counts.timedByUber, rU.actual.all.byUber],
   [6, 2, 2]);
ok('...and the summary says how many were Uber\'s',
   rU.lines.some(function (l) { return /2 of them were timed by Uber's earnings screen/.test(l); })
   && !r1.lines.some(function (l) { return /timed by Uber/.test(l); }));

// A taken card whose pay the rig never read cleanly (withPay's payUnread: a
// Boost+-only card read as $1.68, set aside as suspect, its perHour nulled)
// is no evidence of what a card turned into: left out of the timed figures
// and counted, while its hold still makes the car busy. Before, panelRate
// rebuilt a $5.04 card $/hr off the misread, and it sat in a $0-15 band of
// its own at $3.36 actual.
var ordsX = ords.map(function (o, i) { return i === 0 ? Object.assign({}, o, { pay: 1.68 }) : o; });
var unread = card(ords[0].id, ords[0].tookAt - 60000, 1.68, 20, 5,
                  { suspect: true, payUnread: true, doubt: 'unread', perHour: null });
var rX = S.analyse({ offers: two.concat([unread]), orders: ordsX, costPerMile: 0.3, target: 25 });
eq('a taken card whose pay was never read cleanly is out of the timed figures and counted, its hold kept',
   [rX.counts.timed, rX.counts.untrustedPay, rX.counts.untrusted, rX.actual.all.ratio, rX.actual.all.actualPH,
    rX.counts.freeHours],
   [5, 1, 1, 1.5, 20, 3]);
eq('...no band is made of the misread', rX.actual.byRate.map(function (g) { return g.name; }), ['$30–40/hr']);
ok('...and the summary says so beside the figure',
   rX.lines.some(function (l) { return /1 more order timed but left out: the card's pay was never read cleanly\./.test(l); })
   && !r1.lines.some(function (l) { return /never read cleanly/.test(l); }));

/* Orders carried together. Four invented pairs, two each evening after the
 * run: each order a 20-minute $15 card on a 30-minute clock, the second
 * taken 10 minutes after the first, so each pair took 40 minutes for 40
 * card minutes. Timed one by one, the shared 20 minutes count twice: ratio
 * 240 / 160 = 1.5 and $30/hr, where the pair ran 1.0 and $45/hr. The first
 * of each pair was dropped with the second in the car (carried 2); the
 * second, dropped last, says carried 1, and only the caller's overlap check
 * marks it: here the places report's own (tools/report/tables.js
 * strategyOrders), off takenRuns-shaped runs put down by the GPS. */
var TB = require('../tools/report/tables.js');
function pairs(day, tag, h, m) {
  var out = [];
  for (var k = 0; k < 2; k++) {
    var t0 = at(day, h, m || 0) + 1 + k * 40 * 60000;
    out.push({ id: tag + 'p' + k + 'a', tookAt: t0, endedAt: t0 + 30 * 60000, by: 'gps', app: 'uber', pay: 15,
               minutes: 20, miles: 5, carried: 2 });
    out.push({ id: tag + 'p' + k + 'b', tookAt: t0 + 10 * 60000, endedAt: t0 + 40 * 60000, by: 'gps', app: 'uber', pay: 15,
               minutes: 20, miles: 5, carried: 1 });
  }
  return out;
}
var stackRuns = pairs(2, 's', 19, 30).concat(pairs(3, 't', 19, 30));
var stacked = TB.strategyOrders(stackRuns, [], null);
eq('carried together: the places report marks both orders of every pair, the one dropped last by its overlap',
   stacked.map(function (o) { return [o.carried, o.together, o.actualMinutes]; }),
   [[2, true, 30], [1, true, 30], [2, true, 30], [1, true, 30], [2, true, 30], [1, true, 30], [2, true, 30], [1, true, 30]]);
eq('...an end that only touches the next Took is no overlap, nor the same offer handed in twice',
   [TB.strategyOrders([{ id: 'x1', tookAt: 0, endedAt: 600000, by: 'gps' }, { id: 'x2', tookAt: 600000, endedAt: 900000, by: 'gps' }], [], null)
     .map(function (o) { return o.together; }),
    TB.strategyOrders([{ id: 'x1', tookAt: 0, endedAt: 600000, by: 'gps' }, { id: 'x1', tookAt: 0, endedAt: 600000, by: 'gps' }], [], null)
     .map(function (o) { return o.together; })], [[false, false], [false, false]]);
var rS = S.analyse({ offers: two, orders: stacked, costPerMile: 0.3 });
eq('...all eight are out of the ratio and the medians, counted beside, the curve on the cards\' word',
   [rS.counts.timed, rS.counts.together, rS.actual.all.timed, rS.actual.all.together, rS.actual.all.ratio,
    rS.actual.all.actualPH, rS.curve.ratioFrom, rS.curve.points[0].ratioFrom],
   [0, 8, 0, 8, null, null, 'card', 'card']);
near('...while their holds still keep the car busy', rS.counts.freeHours, 3);
ok('...and the summary says why they are left out',
   rS.lines.some(function (l) { return /8 more timed orders were carried together with another and left out/.test(l); }));
// Beside six orders carried alone ($10, 20 card min, 30 min: $20/hr), the
// eight after them, back to back, leave the figures as the six had them
// alone: the median actual stays $20/hr (with the eight in it was $30), and
// the curve is r1's.
var mixed6 = ords.concat(TB.strategyOrders(pairs(2, 'u', 21).concat(pairs(3, 'v', 21)), [], null));
var rM = S.analyse({ offers: two, orders: mixed6, costPerMile: 0.3, target: 25 });
eq('...beside orders carried alone, the figures are theirs alone',
   [rM.counts.timed, rM.counts.together, rM.actual.all.ratio, rM.actual.all.actualPH, rM.curve.best],
   [6, 8, 1.5, 20, r1.curve.best]);
eq('...each row of section 2 counts its own carried together', rM.actual.byApp.map(function (g) { return [g.name, g.timed, g.together]; }),
   [['Uber', 6, 8]]);
// The shift report's mark (its alongside check) is taken the same way.
var marked = ords.map(function (o, i) { return i === 0 ? Object.assign({}, o, { together: true }) : o; });
var rK = S.analyse({ offers: two, orders: marked });
eq('...an order the caller marks together is left out, whatever its carried', [rK.counts.timed, rK.counts.together], [5, 1]);

/* --- what is not counted --------------------------------------------------- */

// A card read four times is one card, seen at its first reading.
var reads = [card('r1', at(4, 18, 0), 9, 30, 3), card('r1', at(4, 18, 0, 20), 10, 30, 3),
             card('r1', at(4, 18, 1), 10, 30, 3, { suspect: true }), card('r1', at(4, 18, 2), 10, 30, 3)];
var dd = S.dedupe(reads);
eq('four readings of one card are one, three folded', [dd.list.length, dd.duplicates], [1, 3]);
eq('...the newest reading the rig stands behind speaks for it, seen at the first',
   [dd.list[0].row.at, dd.list[0].seen], [at(4, 18, 2), at(4, 18, 0)]);
ok('...and a suspect reading never does', !dd.list[0].row.suspect);
eq('marks, drops and records are not offers', S.dedupe([{ kind: 'mark', id: 'x', at: 1 }, { kind: 'order', id: 'x', at: 2 }]).list.length, 0);

// An untrusted card is no evidence about pay, but says the rig was on.
var mixed = evening(5, 'm');
mixed[10] = Object.assign({}, mixed[10], { suspect: true });
mixed[20] = Object.assign({}, mixed[20], { whole: false });
mixed[30] = Object.assign({}, mixed[30], { hidden: true });
var rm = S.analyse({ offers: mixed, orders: [] });
eq('suspect, partial and hidden cards are left out of every figure', [rm.counts.offers, rm.counts.untrusted], [47, 3]);
near('...but the shift still runs from the first card to the last', rm.counts.shiftHours, 1.5);

// Offers seen with an order in the car, and add-on cards, are not a free
// driver's choices.
var busy = evening(6, 'h');
var hold = [{ id: 'held', tookAt: at(6, 18, 30), endedAt: at(6, 19, 0), pay: 8, cardMinutes: 25, cardMiles: 4 }];
busy.push(card('addon1', at(6, 18, 10), 4, 8, 1, { addon: true }));
var rb = S.analyse({ offers: busy, orders: hold });
near('half an hour held is cut out of the free time', rb.counts.freeHours, 1);
eq('...the cards seen during it are not in λ, nor the add-on card',
   [rb.counts.held, rb.counts.addOnCards, rb.counts.free, rb.counts.free + rb.counts.held + 1], [16, 1, 34, 51]);
eq('...and an order with no time measured is counted, not timed', [rb.counts.orders, rb.counts.unmeasured, rb.counts.timed], [1, 1, 0]);

// An order with no end is held for its card's minutes (the floor
// advice.js freeAgain calls a floor); one whose clock ran over four hours is
// held the same way and not timed.
eq('a Took with no end holds the car for the card\'s minutes', S.holdOf({ tookAt: 1000, cardMinutes: 20 }), [1000, 1000 + 20 * 60000]);
eq('...and a hold over HOLD_MAX_MIN is a clock that stepped: the card\'s minutes again',
   S.holdOf({ tookAt: 1000, endedAt: 1000 + 600 * 60000, cardMinutes: 20 }), [1000, 1000 + 20 * 60000]);
var odd = [
  { id: 'c1', tookAt: at(2, 19, 31), endedAt: at(2, 19, 31) + 600 * 60000, pay: 10, cardMinutes: 20, actualMinutes: 600 },
  { id: 'c2', tookAt: at(2, 19, 31), endedAt: at(2, 19, 35), pay: 10, cardMinutes: 20, actualMinutes: 4 },
  { id: 'c3', tookAt: at(2, 19, 31), endedAt: at(2, 20, 0), pay: 10, cardMinutes: 20, actualMinutes: 29, addon: true },
  { id: 'c4', tookAt: at(2, 19, 31), endedAt: at(2, 20, 0), pay: 10, cardMinutes: 20, actualMinutes: 29, clockStepped: true }];
var ro = S.analyse({ offers: two, orders: odd });
eq('a clock that stepped, a put-down at the pickup and an add-on are not timed, and each is counted',
   [ro.counts.timed, ro.counts.clock, ro.counts.tooSoon, ro.counts.addons], [0, 2, 1, 1]);

// A card alone in a silence has no shift around it.
var lonely = evening(7, 'l').concat([card('alone', at(7, 23, 0), 20, 30, 5)]);
var rl = S.analyse({ offers: lonely, orders: [] });
eq('a card alone in an hour\'s silence is no part of a shift and not in λ', [rl.counts.alone, rl.counts.free], [1, 50]);
near('...and adds no hours', rl.counts.shiftHours, 1.5);

// A clock stepping forward leaves a silence: two runs, no idle hours across it.
var stepped = evening(9, 's');
stepped = stepped.slice(0, 25).concat(stepped.slice(25).map(function (o) { return Object.assign({}, o, { at: o.at + 3 * 3600000 }); }));
var rs = S.analyse({ offers: stepped, orders: [] });
ok('a clock that steps forward splits the run: the step is not free time (' + rs.counts.shiftHours + ' h)',
   rs.counts.shiftHours < 1.5);

/* --- free time by the hour -------------------------------------------------- */

var pcs = S.hourPieces([[at(2, 20, 30), at(2, 22, 15)]]);
eq('free time is cut at each local hour, each piece to its block',
   pcs.map(function (p) { return [new Date(p.from).getHours(), (p.to - p.from) / 60000, p.block]; }),
   [[20, 30, 6], [21, 60, 7], [22, 15, 7]]);
var late = S.hourPieces([[at(3, 3, 30), at(3, 4, 30)]]);
eq('...and to its shift day: 3:30am is the day before\'s, 4:00 the new day\'s',
   late.map(function (p) { return p.outing; }), ['2026-03-02', '2026-03-03']);
eq('weekend is a Saturday or Sunday shift day; 1am Saturday is still Friday\'s',
   [S.weekOf(at(6, 23, 0)), S.weekOf(at(7, 1, 0)), S.weekOf(at(7, 18, 0)), S.weekOf(at(9, 2, 0))],
   ['weekday', 'weekday', 'weekend', 'weekend']);
eq('runs join across a silence up to the break, not past it',
   S.mergeRuns([[0, 0], [S.BREAK_MIN * 60000, S.BREAK_MIN * 60000], [3 * S.BREAK_MIN * 60000, 3 * S.BREAK_MIN * 60000]],
               S.BREAK_MIN * 60000).length, 2);
eq('free is the runs less the holds', S.subtract([[0, 100]], [[10, 20], [50, 60]]), [[0, 10], [20, 50], [60, 100]]);

/* --- resampling and the held-out check -------------------------------------
 *
 * Three identical evenings: every resample is the same three, so the
 * interval is the point itself.
 *
 * Then two blocks a night, on three identical nights, the held-out check by
 * hand (fitted on two nights, scored on the third; every night the same):
 *   block A, 18:00-19:30: the evening above. Its own best on two nights is
 *   $14 (23.48); $26 there is thin (10 offers).
 *   block B, 21:00-22:30: 30 at $12 ($6, 30 min) and 30 at $30 ($15, 30 min).
 *   Best $14 (900 / 33 = 27.27 on two nights).
 *   One line for both on two nights: $14 -> 1440 / 56 = 25.71; $26 -> 70
 *   offers, 1080 / 41 = 26.34: best $26.
 *   Scored on the night left out:
 *     one line ($26): A 90 / (1.5 + 2.5) and B 450 / (1.5 + 15): 540 / 20.5 = 26.34
 *     per block ($14, $14): A 270 / 11.5 and B 450 / 16.5: 720 / 28 = 25.71
 *     everything: (450 + 630) / (3 + 55) = 18.62 */
var three = evening(2, 'a').concat(evening(3, 'b'), evening(4, 'c'));
var r3 = S.analyse({ offers: three, orders: [], boots: 50 });
eq('three identical evenings: every resample is the same, so the interval is the point',
   [r3.curve.bestCi, r3.curve.bestRange, r3.curve.boots], [[23.48, 23.48], [14, 14], 50]);
function nightB(day, tag) {
  var out = [], start = at(day, 21, 0);
  for (var i = 0; i < 60; i++) {
    var when = start + Math.round(i * (90 / 59) * 60000);
    out.push(i % 2 ? card(tag + i, when, 15, 30, 5) : card(tag + i, when, 6, 30, 3));
  }
  return out;
}
var nights = [];
[2, 3, 4].forEach(function (d) { nights = nights.concat(evening(d, 'A' + d), nightB(d, 'B' + d)); });
var rh = S.analyse({ offers: nights, orders: [], boots: 20 });
eq('held out a night at a time: one line $26.34, a line per block $25.71, everything $18.62',
   rh.heldOut, { days: 3, flat: 26.34, perBlock: 25.71, everything: 18.62 });
ok('...and the summary says a line per block did not beat one line out of sample',
   rh.lines.some(function (l) { return /a line per block made \$25\.71\/hr, one line for all hours \$26\.34\/hr/.test(l)
     && /did not beat one line out of sample/.test(l); }));
var blk = {};
rh.slices.block.forEach(function (b) { blk[b.name] = b; });
eq('each block\'s own curve: 6–9pm best $14, 9pm–12 best $14',
   [blk['6–9pm'].best.T, blk['6–9pm'].best.value, blk['9pm–12'].best.T, blk['9pm–12'].best.value], [14, 23.48, 14, 27.27]);
ok('...and each has its line in the summary', rh.lines.some(function (l) { return /^9pm–12: holding out for cards at \$14\+\/hr gave about \$27\.27\/hr on shift/.test(l); }));

/* --- by area and app --------------------------------------------------------- */

var towns = two.map(function (o, i) { return Object.assign({}, o, { app: i % 2 ? 'doordash' : 'uber' }); });
var ra = S.analyse({ offers: towns, orders: [], areaOf: function (o) { return /^a/.test(o.id) ? 'Faketown' : 'Nowhereville'; } });
eq('by town: each card\'s area, as the caller gives it, most offers first',
   ra.seen.byArea.map(function (x) { return [x.name, x.n]; }), [['Faketown', 50], ['Nowhereville', 50]]);
eq('...with no free hours of its own (nothing reads where the car stood)', ra.seen.byArea[0].perFreeHour, null);
eq('by app: the two share the free hours', ra.seen.byApp.map(function (x) { return [x.name, x.n, x.freeHours]; }),
   [['Uber', 50, 3], ['DoorDash', 50, 3]]);
eq('without an area function there is no area table', r0.seen.byArea, null);

// An empty window says one thing, not twenty.
eq('no offers: one line', S.analyse({ offers: [], orders: [] }).lines.length, 1);

/* --- the shared numbers -------------------------------------------------------- */

eq('the flat region is advice.js\'s plateau, read, not copied', S.PLATEAU, A.PLATEAU);
eq('a curve point\'s floor is advice.js\'s TARGET_OFFERS', S.CURVE_MIN_OFFERS, A.TARGET_OFFERS);
eq('a ratio\'s floor is advice.js\'s TARGET_TIMED', S.RATIO_MIN_N, A.TARGET_TIMED);
eq('the break that ends a run is advice.js\'s SHOWN_AT', S.BREAK_MIN, A.SHOWN_AT);
eq('the lines run $10 to $40 in $2 steps', [S.GRID[0], S.GRID[S.GRID.length - 1], S.GRID.length], [10, 40, 16]);

/* --- 5. card against what the app paid (8 Nov 2026) ------------------------------
 *
 * The owner: "compare what uber actually paid compared to the expected pay of
 * the order". /api/earnings' entries, in the writer's shape: six Uber trips
 * matched to orders, each card $7.00 and paid $9.00 (a $2.00 tip settled),
 * four from Pretend Pizza at 6:30 PM and two from Make-Believe Burgers at 1 PM;
 * one DoorDash trip matched, card $10.00, paid $8.00; one Uber trip matched
 * with its tip still processing; one waiting for the driver; one with no
 * order on file. Worked by hand: seven counted, cards $52.00, paid $62.00,
 * +$10.00 in all, the typical order +$2.00, $12.00 of settled tips. */
function earned(key, app, h, card, paid, tip, status, name) {
  return { kind: 'earning', key: key, at: 1, app: app, date: '2026-03-16',
           startedAt: (h < 10 ? '0' : '') + h + ':30', amount: paid, tip: tip,
           tipStatus: tip === 'processing' ? 'pending' : typeof tip === 'number' ? 'settled' : 'none',
           pickup: name ? { name: name } : null,
           match: status === 'matched' || status === 'picked'
             ? { status: status, offer: key, tookAt: 1, cardPay: card } : { status: status } };
}
var paidIn = [
  earned('p1', 'uber', 18, 7, 9, 2, 'matched', 'Pretend Pizza'),
  earned('p2', 'uber', 18, 7, 9, 2, 'matched', 'Pretend Pizza'),
  earned('p3', 'uber', 18, 7, 9, 2, 'picked', 'Pretend Pizza'),
  earned('p4', 'uber', 18, 7, 9, 2, 'matched', 'Pretend  pizza'),
  earned('b1', 'uber', 13, 7, 9, 2, 'matched', 'Make-Believe Burgers'),
  earned('b2', 'uber', 13, 7, 9, 2, 'matched', 'Make Believe Burgers'),
  earned('d1', 'doordash', 13, 10, 8, null, 'matched', 'Nowhere Noodles'),
  earned('w1', 'uber', 19, 6, 6, 'processing', 'matched', 'Pretend Pizza'),
  earned('n1', 'uber', 19, null, 5, null, 'needs', 'Imaginary Bistro'),
  earned('z1', 'uber', 20, null, 4, null, 'none', 'Imaginary Bistro')
];
var pv = S.cardVsPaid(paidIn);
var withCanceled = paidIn.concat([Object.assign(earned('c1', 'uber', 18, 9.5, 0, null, 'matched', 'Sample Sushi'),
                                                { status: 'canceled', canceledBy: 'you' })]);
var pvc = S.cardVsPaid(withCanceled);
eq('card vs paid: a trip canceled on the phone, matched to the order taken back, is counted and in no figure',
   [pvc.counts.canceled, pvc.all.n, pvc.all.card, pvc.all.paid], [1, 7, 52, 62]);
// An amount read past a lost decimal point ("S2210" taken as $22.10, its
// real line $2.10 behind a stray glyph) is shown on the Money tab and never
// compared: earnings.js rangeSummary leaves it out, and so must this half,
// or a restaurant's row reads +$12 "paid more than the card" here alone.
var E = require('../earnings.js');
var guessedIn = [earned('g1', 'uber', 18, 7, 9, 2, 'matched', 'Pretend Pizza'),
                 Object.assign(earned('g2', 'uber', 18, 10.1, 22.1, null, 'matched', 'Sample Sushi'),
                               { amountGuessed: true })];
var pvg = S.cardVsPaid(guessedIn), rsg = E.rangeSummary(guessedIn, [], {});
eq('card vs paid: an amount guessed past a lost decimal point is counted and in no figure, as rangeSummary has it',
   [pvg.all.n, pvg.counts.guessed, pvg.all.paid, pvg.byRestaurant.length], [rsg.all.compared, rsg.all.guessed, 9, 1]);
eq('...one compared, one guessed', [pvg.all.n, pvg.counts.guessed], [1, 1]);
eq('...and the line names it beside the figure',
   S.paidLines(pvg)[0].indexOf('over 1 matched order (1 amount read without the decimal point, left out), ') > 0, true);
eq('card vs paid: the matched and settled are counted, the tip still processing left out and counted, '
   + 'the unmatched counted', [pv.all.n, pv.counts.pending, pv.counts.unmatched, pv.counts.entries], [7, 1, 2, 10]);
eq('...cards, paid, the difference in all and the typical order\'s, the settled tips, more and less',
   [pv.all.card, pv.all.paid, pv.all.diff, pv.all.medianDiff, pv.all.tips, pv.all.over, pv.all.under],
   [52, 62, 10, 2, 12, 6, 1]);
eq('...by app, each with its n, a group under the floor thin',
   pv.byApp.map(function (g) { return [g.name, g.n, g.diff, g.thin]; }),
   [['Uber', 6, 12, false], ['DoorDash', 1, -2, true]]);
eq('...by restaurant, named as first printed, grouped on its words, most orders first',
   pv.byRestaurant.map(function (g) { return [g.name, g.n, g.thin]; }),
   [['Pretend Pizza', 4, true], ['Make-Believe Burgers', 2, true], ['Nowhere Noodles', 1, true]]);
eq('...by three-hour block of the trip\'s end', pv.byBlock.map(function (g) { return [g.name, g.n]; }),
   [[A.BLOCK_NAMES[4], 3], [A.BLOCK_NAMES[6], 4]]);
eq('...the floor for a group', [pv.floor, S.PAID_MIN_N], [5, 5]);
var rp = S.analyse({ offers: two, orders: ords, costPerMile: 0.3, target: 25, earnings: paidIn });
var paidLine = rp.lines.filter(function (l) { return l.indexOf('Card against what the app paid') === 0; });
eq('the lines say it once, with n, the pending left out, each app\'s, and that no verdict reads it',
   paidLine, ['Card against what the app paid: over 7 matched orders (1 more with a tip still processing, left out), '
              + 'the app paid $62.00 against cards of $52.00 (+$10.00 in all, the typical order +$2.00; $12.00 of it '
              + 'settled tips; 6 paid more than the card, 1 less). By app: Uber +$12.00 over 6, DoorDash -$2.00 over 1 '
              + '(thin). Descriptive: no verdict reads it.']);
eq('...and name no restaurant (the end-of-shift report prints these lines, and names no place)',
   rp.lines.filter(function (l) { return /Pizza|Burgers|Noodles|Bistro/.test(l); }), []);
// ...less the acceptance lines, which a matched trip moves on purpose: a
// trip the earnings screen matched to a card is an accept (section 6), and
// so a take or the phone's own accept in section 7's passed-on lines.
function noGold(r) {
  var g = S.goldLines(r.gold, r.floors).concat(r.passed ? S.passedLines(r.passed) : []);
  return r.lines.filter(function (l) { return g.indexOf(l) === -1; });
}
eq('...the rest of the answer as it was without earnings; and with none handed, no paid half and no line',
   [rp.curve.best, noGold(rp).filter(function (l) { return paidLine.indexOf(l) === -1; }),
    S.analyse({ offers: two, orders: ords, costPerMile: 0.3, target: 25 }).paid],
   [r1.curve.best, noGold(r1), undefined]);
eq('...and with earnings handed but no trip uploaded yet, no line',
   S.paidLines(S.cardVsPaid([])), []);

/* --- 6. Uber's acceptance rate, and the line that keeps the goal ----------
 *
 * The owner: "the optimal threshold of offers to accept that would make the
 * most money and help me reach the 25% acceptance rating", and Uber's own
 * screen: the last 100 exclusive requests, Trip Radar left out.
 *
 * Record G: four evenings, each 50 cards over 1.5 h, all 30 min, no order in
 * the car (H = 6 free hours), every card tagged Exclusive:
 *   34 at $10/hr ($5), 8 at $20/hr ($10), 8 at $40/hr ($20).
 * Over the four: 136 / 32 / 32.
 *   T in (20, 40]: 32 x $20 / (6 + 32 x 0.5)          = 640 / 22  = 29.09
 *   T in (10, 20]: (640 + 320) / (6 + 64 x 0.5)        = 960 / 38  = 25.26
 *   T <= 10:       (960 + 680) / (6 + 200 x 0.5)       = 1640 / 106 = 15.47
 * Shares of the 200 requests: 16% at $22+, 32% at $12-$20, 100% at $10.
 * So the best line ($22, n=32, not thin) keeps 16%, under 25%; the best line
 * keeping 25% is $20 (the highest of the equal $12-$20 points, 32%), and
 * keeping it costs 29.09 - 25.26 = $3.83/hr. */
function goldEvening(day, tag) {
  var out = [];
  var start = at(day, 18, 0);
  for (var i = 0; i < 50; i++) {
    var k = i % 25;
    var rate = k < 17 ? 10 : k < 21 ? 20 : 40;
    var when = start + Math.round(i * (90 / 49) * 60000);
    out.push(card(tag + i, when, rate / 2, 30, 4, { exclusive: true }));
  }
  return out;
}
var G = goldEvening(9, 'g').concat(goldEvening(10, 'h'), goldEvening(11, 'i'), goldEvening(12, 'j'));
var rg = S.analyse({ offers: G, orders: [] });
var gl = rg.gold.line;
eq('gold: the best Uber line, its n and the share of requests at it', [gl.best.T, gl.best.n, gl.best.share], [22, 32, 0.16]);
near('...paying what the hand-worked curve says', gl.best.value, 29.09, 0.01);
eq('...the best line that keeps 25% is lower, the highest of the equal points', [gl.kept.T, gl.kept.share, gl.highest], [20, 0.32, 20]);
near('...and keeping 25% costs about $3.83/hr on this record', gl.gap, 3.83, 0.01);
eq('...not already at the goal', gl.already, false);
ok('...worded "the line that would have", with the gap, and never as advice',
   rg.lines.some(function (l) {
     return /line that would have paid most on this record: \$22\+\/hr/.test(l) && /keeping 25% costs about \$3\.83\/hr/.test(l)
       && /Not a rule/.test(l);
   }) && !rg.lines.some(function (l) { return /\b(accept|decline) (this|it)\b/i.test(l); }));
eq('...the rig\'s window is the last 100 of the 200, none accepted', [rg.gold.rig.n, rg.gold.rig.accepted, rg.gold.rig.full],
   [100, 0, true]);

// Already above: the two plain evenings at the top (60/30/10 at $12/$24/$36):
// the best line, $14, has 40% of the requests at it.
var ra = S.analyse({ offers: two, orders: [] });
eq('gold: a best line that already keeps 25% says so, with no gap', [ra.gold.line.best.T, ra.gold.line.best.share,
   ra.gold.line.already, ra.gold.line.gap], [14, 0.4, true, 0]);
ok('...in words', ra.lines.some(function (l) { return /That line already keeps 25% or more/.test(l); }));

/* Accepts: on the newest evening of G, one card Took'd (an order handed in),
 * one with a folded `accepted: true`, one known only from an earnings trip
 * matched to it ("accepted on the phone, no Took"), and an add-on, taken.
 * Plus, among the newest 100, what is left out: a Trip Radar card, an Early
 * look card, a DoorDash offer, a reservation, and a card with no tag read
 * (counted). Every one of them is newer than G, so the window is the last
 * 100 Uber requests the rule counts. */
var late = at(12, 20, 0);
var extra = [
  card('radar1', late + 60000, 6, 20, 3, { text: 'Trip Radar\n$6.00\n20 min (3.0 mi) total' }),
  card('early1', late + 120000, 9, 25, 5, { exclusive: 'early', text: 'Early look - Order in progress\n$9.00' }),
  card('dd1', late + 180000, 7, 20, 3, { app: 'doordash' }),
  card('res1', late + 240000, 30, 60, 20, { text: 'Uber Reserve\nBe online by 6:30 PM\n$30.00' }),
  card('plain1', late + 300000, 8, 24, 4, {}),
  card('add1', late + 360000, 4, 10, 1, { addon: true, exclusive: true }),
  card('acc1', late + 420000, 10, 30, 4, { exclusive: true, accepted: true })
];
var tookOrder = { id: 'j49', tookAt: at(12, 19, 31), app: 'uber', pay: 20, cardMinutes: 30 };
var addOrder = { id: 'add1', tookAt: late + 400000, app: 'uber', pay: 4, cardMinutes: 10, addon: true };
var phoneTrip = { key: 'tz1', app: 'uber', date: '2026-03-12', startedAt: '19:20', amount: 12,
                  match: { status: 'matched', offer: 'j40', source: 'offer', said: 'accepted on the phone, no Took' } };
var rx = S.analyse({ offers: G.concat(extra), orders: [tookOrder, addOrder], earnings: [phoneTrip] });
var gx = rx.gold;
// The orders-paid-per-hour figure beside the kept line sums only cards the
// rig priced: with the folded accept's card read as suspect (its pay a
// misread), it is counted beside and not summed as if paid.
var extraX = extra.map(function (o) { return o.id === 'acc1' ? Object.assign({}, o, { suspect: true, pay: 1.68 }) : o; });
var gxe = S.analyse({ offers: G.concat(extraX), orders: [tookOrder, addOrder], earnings: [phoneTrip] }).gold.line.earned;
eq('gold: a taken card the rig could not price is left out of what the orders paid, and counted',
   [gxe.orders, gxe.unpriced, gx.line.earned.orders, gx.line.earned.unpriced], [gx.line.earned.orders - 1, 1, gx.line.earned.orders, 0]);
// ...but a clean pay with no $/hr (no perHour, no card minutes) is a pay
// all the same: what the orders paid divides by shift hours, not card
// minutes, so it stays summed.
var extraN = extra.map(function (o) {
  if (o.id !== 'acc1') return o;
  var c = Object.assign({}, o); delete c.perHour; delete c.minutes; return c;
});
var gxn = S.analyse({ offers: G.concat(extraN), orders: [tookOrder, addOrder], earnings: [phoneTrip] }).gold;
eq('gold: a taken card read cleanly but with no $/hr stays in what the orders paid',
   [gxn.counts.unpriced, gxn.line.earned.orders, gxn.line.earned.unpriced, gxn.line.earned.perShiftHour],
   [gx.counts.unpriced + 1, gx.line.earned.orders, 0, gx.line.earned.perShiftHour]);
eq('gold: left out and counted — Trip Radar, Early look, DoorDash, a reservation',
   [gx.counts.radar, gx.counts.early, gx.counts.doordash, gx.counts.reserve], [1, 1, 1, 1]);
eq('...a card with no tag read is counted, as unknown; add-ons counted by the same rule',
   [gx.counts.untagged, gx.counts.addons, gx.rig.tagged], [1, 1, 99]);
eq('...accepted: a Took, a folded accept, a trip accepted on the phone, and the add-on taken',
   [gx.rig.n, gx.rig.accepted, gx.rig.phone, gx.rig.addonsTaken], [100, 4, 1, 1]);
eq('...its last ten: 3 of 10', [gx.rig.last10.n, gx.rig.last10.accepted], [10, 3]);
ok('...the lines give the split and say what was left out and why',
   rx.lines.some(function (l) {
     return /accepted 4 of the last 100 exclusive requests \(4%\)/.test(l) && /99 tagged Exclusive and 1 with the tag not read/.test(l)
       && /1 Early look card \(Uber's screen does not say whether it counts them\)/.test(l) && /1 Trip Radar card/.test(l)
       && /1 was accepted on the phone with no Took/.test(l) && /1 add-on in it, counted as requests \(1 taken\)/.test(l);
   }));

/* The rolling window. 100 requests with 5 accepted: each new request pushes
 * the oldest out. Worst case, the 5 old accepts drop out first:
 *   next 10:  window 100, 5 old accepts gone after 5 drops -> 25 needed of 10: not possible
 *   next 25:  25 needed of 25; next 50: 25; next 100: 25.
 * With the five accepts the NEWEST five (the rig knows the order), the next
 * 25 drop only declines: 25 - 5 = 20 needed. */
eq('rolling: 100 with 5 accepted, worst case, needs 25 — twenty more and then some — at every K it can be done',
   S.pathAhead(0.25, 100, 5, null).map(function (p) { return [p.K, p.need, p.possible]; }),
   [[10, 25, false], [25, 25, true], [50, 25, true], [100, 25, true]]);
var seq = []; for (var si = 0; si < 100; si++) seq.push(si >= 95);
eq('...from the rig\'s own order, the old accepts stay in for a while: 20 of the next 25',
   S.pathAhead(0.25, 100, 5, seq).map(function (p) { return p.need; }), [20, 20, 20, 25]);
eq('...a window still under 100 grows instead of rolling: 40 with 8 accepted needs 5 of the next 10',
   S.pathAhead(0.25, 40, 8, null).slice(0, 1).map(function (p) { return [p.size, p.drops, p.need]; }), [[50, 0, 5]]);

// Uber's own figures, typed (or read off its screen), beside the rig's.
var ru = S.analyse({ offers: G.concat(extra), orders: [tookOrder, addOrder], earnings: [phoneTrip],
                     gold: { goal: 25, uber: { requests: 100, accepted: 5, declined: 95, last10: 1 } } });
eq('typed: Uber\'s three numbers and its last ten, beside the rig\'s', [ru.gold.uber.rate, ru.gold.uber.last10, ru.gold.rig.rate],
   [0.05, 1, 0.04]);
eq('...the path starts from Uber\'s window, worst case', [ru.gold.path.from, ru.gold.path.rigOrder,
   ru.gold.path.worst[1].need], ['uber', null, 25]);
ok('...and says so in words, with the 1-in-4 rule',
   ru.lines.some(function (l) { return /Uber's own screen \(typed\): 5 of 100 exclusive requests \(5%\), 95 declined; 1\/10/.test(l); })
   && ru.lines.some(function (l) {
     return /not within the next 10 \(25 needed\), 25 of the next 25/.test(l) && /oldest accepts drop out of the window first/.test(l)
       && /at least 1 in 4 from here would be at 25% after 100 more requests/.test(l);
   }));
eq('...figures that do not add up are refused, not mended', [S.uberFigures({ requests: 100, accepted: 30, declined: 60 }),
   S.uberFigures({ requests: 140, accepted: 30 })], [null, null]);
eq('...a goal typed as 30 means 30%', S.goalOf(30), 0.3);
ok('...below the goal, what the Uber orders paid an hour beside the kept line',
   ru.lines.some(function (l) { return /^Your Uber orders paid about \$[0-9.]+\/hr on shift .* against about \$[0-9.]+\/hr for the \$20\+ line\.$/.test(l); }));

// Thin: one evening of 20 cards. No line, and the window is under 100.
var thinG = goldEvening(9, 't').slice(0, 20);
var rt = S.analyse({ offers: thinG, orders: [] });
eq('thin: under 100 requests the rate is over all of them; no line drawn', [rt.gold.rig.n, rt.gold.rig.full, rt.gold.line.best],
   [20, false, null]);
ok('...said so', rt.lines.some(function (l) { return /fewer than 100 seen so the rate is over all of them/.test(l); })
   && rt.lines.some(function (l) { return /not enough on record for a line yet \(20 exclusive requests\)/.test(l); }));

/* --- 7. the good offers passed on -----------------------------------------
 *
 * Record P, worked by hand. Two runs: Tuesday night into Wednesday, 2am to
 * 5am on 17 March (across the 4am turn of the driver's day), and Wednesday
 * 6pm to 6:56pm; between them the rig was off for thirteen hours. Forty
 * filler cards at $10/hr keep each run joined (every 6 min in the first, 7 in
 * the second); ten cards at $30/hr are the good ones. Sorted, 40 x $10 then
 * 10 x $30: the top 20% falls at 0.8 x 49 = 39.2, $10 + 0.2 x $20 = $14.
 *
 *   G1  02:10  no answer, free                     let go (unanswered)
 *   G2  02:30  ✓, Took 02:31, put down 03:00       taken
 *   G3  02:45  inside G2's hold                    busy
 *   G4  03:50  marked passed                       let go (declined)
 *   G5  04:20  no answer (the next driver day)     let go
 *   G6  04:58  no answer                           let go
 *   G7  18:10  ✓, Took 18:11, put down 18:40       taken
 *   G8  18:20  inside G7's hold                    busy
 *   G9  18:50  no answer                           let go
 *   G10 18:55  an Uber add-on, no hold on file     busy
 *
 * Ten good: 2 taken, 3 busy, 5 let go (1 marked, 4 no answer); of the 7 with
 * nothing in the car, 2 of 7 taken-or-let-go = 29%. Blocks: 12–3am G1-G3
 * (1 / 1 busy / 1), 3–6am G4-G6 (3 let go), 6–9pm G7-G10 (1 / 2 busy / 1).
 *
 * Waits from each let go to the next good card that was not busy (G1, G2,
 * G4, G5, G6, G7, G9 are the ones a free driver could have had):
 *   G1 -> G2  20 min
 *   G4 -> G5  30 min, straight across 4am (one run, one sitting)
 *   G5 -> G6  38 min
 *   G6 -> G7  2 min to the run's end at 5:00, the 13 h off not counted, 10
 *             min into the evening run: 12 min, and it ran across an off stretch
 *   G9        none after it: still open, in no figure
 * ...and to the next take (02:30, 18:10): 20, 70 + 10 = 80, 40 + 10 = 50, 12;
 * G9 open. Four waits each, under the ten a median needs. */
function recP() {
  var offs = [], ords = [];
  function at17(h, m) { return new Date(2026, 2, 17, h, m || 0).getTime(); }
  for (var f = 0; f <= 30; f++) offs.push(card('pf' + f, at17(2, 0) + f * 6 * 60000, 5, 30, 3));
  for (var g = 0; g <= 8; g++) offs.push(card('pg' + g, at17(18, 0) + g * 7 * 60000, 5, 30, 3));
  function good(id, h, m, extra) { offs.push(card(id, at17(h, m), 15, 30, 6, extra)); }
  good('G1', 2, 10); good('G2', 2, 30, { accepted: true }); good('G3', 2, 45);
  good('G4', 3, 50, { accepted: false }); good('G5', 4, 20); good('G6', 4, 58);
  good('G7', 18, 10, { accepted: true }); good('G8', 18, 20); good('G9', 18, 50); good('G10', 18, 55, { addon: true });
  ords.push({ id: 'G2', tookAt: at17(2, 31), endedAt: at17(3, 0), cardMinutes: 30, app: 'uber', pay: 15 });
  ords.push({ id: 'G7', tookAt: at17(18, 11), endedAt: at17(18, 40), cardMinutes: 30, app: 'uber', pay: 15 });
  return { offers: offs, orders: ords };
}
var rP = S.analyse(Object.assign(recP(), { boots: 20 }));
var pp = rP.passed;
eq('passed on: the ruler is the Trends ruler, the top 20% of every rated card at $14 (40 x $10, 10 x $30)',
   [pp.top, pp.cut, pp.n, pp.over], [20, 14, 50, 10]);
eq('...taken is a ✓ or a Took; busy is inside a hold or an add-on; the rest let go, marked or with no answer',
   [pp.all.good, pp.all.taken, pp.all.busy, pp.all.passed, pp.all.declined, pp.all.unanswered, pp.all.phone, pp.all.free,
    pp.all.shareTaken], [10, 2, 3, 5, 1, 4, 0, 7, 0.29]);
eq('...by block, as worked',
   pp.byBlock.map(function (g) { return [g.name, g.good, g.taken, g.busy, g.passed, g.declined]; }),
   [['12–3am', 3, 1, 1, 1, 0], ['3–6am', 3, 0, 0, 3, 1], ['6–9pm', 4, 1, 2, 1, 0]]);
eq('...the minutes online to the next good one: 20, 30 across 4am, 38, and 12 across the rig-off night (2 + 10, '
   + 'not 13 h); the last let go still open',
   [pp.waits.minutes.good, pp.waits.counts.acrossOff, pp.waits.counts.openGood, pp.waits.counts.origins],
   [[20, 30, 38, 12], 1, 1, 5]);
eq('...and to the next take: 20, 80, 50, 12 (the night off left out of each), one open',
   [pp.waits.minutes.take, pp.waits.counts.openTake], [[20, 80, 50, 12], 1]);
eq('...four waits are under the ten a median needs: the n alone', [pp.waits.good, pp.waits.take],
   [{ n: 4, p50: null, p75: null, open: 1 }, { n: 4, p50: null, p75: null, open: 1 }]);
var clk = S.onlineClock([[0, 10 * 60000], [60 * 60000, 70 * 60000]]);
eq('the online clock: across an hour off only the 10 minutes on count, and it says it crossed', [
  clk(5 * 60000, 65 * 60000), clk(1 * 60000, 4 * 60000), clk(20 * 60000, 30 * 60000)],
   [{ min: 10, acrossOff: true }, { min: 3, acrossOff: false }, { min: 0, acrossOff: true }]);
// Silence is never an accept: with the ✓ on G2 and its Took both gone, G2
// is let go, and G3, no longer in any hold, is let go too.
var noTake = recP();
noTake.offers.forEach(function (o) { if (o.id === 'G2') delete o.accepted; });
noTake.orders = noTake.orders.filter(function (o) { return o.id !== 'G2'; });
var pn = S.analyse(Object.assign(noTake, { boots: 20 })).passed;
eq('...a card nobody answered for is never taken: without G2\'s ✓ and Took, it and G3 are let go',
   [pn.all.taken, pn.all.busy, pn.all.passed, pn.all.unanswered], [1, 2, 7, 6]);
// A card taken while another order was in the car is a stack the driver
// made: taken, not busy.
var stack = recP();
stack.offers.forEach(function (o) { if (o.id === 'G3') o.accepted = true; });
eq('...a card taken inside another\'s hold is taken (a stack), not busy',
   [S.analyse(Object.assign(stack, { boots: 20 })).passed.all.taken, S.analyse(Object.assign(recP(), { boots: 20 })).passed.all.taken],
   [3, 2]);
// The phone's own accept (an earnings trip matched to the card, no Took).
var ph = S.analyse(Object.assign(recP(), { boots: 20, earnings: [
  { key: 'e1', app: 'uber', amount: 15, match: { status: 'matched', offer: 'G1', source: 'offer', cardPay: 15 } }] })).passed;
eq('...a card Uber\'s earnings screen matched with no Took is counted apart, neither taken nor let go',
   [ph.all.phone, ph.all.taken, ph.all.passed, ph.all.free], [1, 2, 4, 7]);
// A trip accepted on the phone with no Took, and paid on Uber's earnings
// screen: the app's own record says the car was out, from Uber's start for
// its minutes, moved onto the rig's clock by the match's offset (rig = Uber
// + offset, as score() matches). Uber says 1:58 for 10 min, the match says
// the rig's clock ran 10 min ahead: 2:08 to 2:18 on the rig's, over G1 at
// 2:10, which turns from let go to busy, and 10 min leave the free hours.
// Without the offset the trip would end at 2:08, before G1. Left out: one
// matched to G2, which has a Took (its own hold), and a canceled trip.
var phoneHold = { key: 'e9', app: 'uber', date: '2026-03-16', startedAt: '01:58', minutes: 10, amount: 5,
                  match: { status: 'matched', offer: 'pf1', source: 'offer', cardPay: 5, offsetS: 600 } };
var phH = S.analyse(Object.assign(recP(), { boots: 20, earnings: [phoneHold,
  { key: 'e8', app: 'uber', date: '2026-03-16', startedAt: '02:30', minutes: 30, amount: 15,
    match: { status: 'matched', offer: 'G2', source: 'offer', cardPay: 15 } },
  { key: 'e7', app: 'uber', date: '2026-03-16', startedAt: '04:20', minutes: 20, amount: 0, status: 'canceled',
    match: { status: 'matched', offer: 'pf30', source: 'offer', cardPay: 5 } }] }));
eq('a trip accepted on the phone holds the car for Uber\'s minutes: G1 in it is busy, not let go',
   [phH.counts.heldByUber, phH.passed.all.busy, phH.passed.all.passed, phH.passed.all.unanswered, phH.passed.all.taken],
   [1, 4, 4, 3, 2]);
near('...and its minutes leave the free hours', phH.counts.freeHours, rP.counts.freeHours - 10 / 60, 0.011);
eq('...the offset taken with score()\'s sign: without it the trip ends before G1',
   [S.uberHolds([phoneHold], {}), S.uberHolds([Object.assign({}, phoneHold, { match: Object.assign({}, phoneHold.match, { offsetS: 0 }) })], {})],
   [[[at(17, 2, 8), at(17, 2, 18)]], [[at(17, 1, 58), at(17, 2, 8)]]]);
ok('...and section 7 says so, beside the busy count',
   S.passedLines(phH.passed)[0].indexOf('4 came with an order already in the car (1 trip accepted on the phone with no Took held '
     + 'the car for Uber\'s own start and minutes, which end a little before the rig\'s would)') > 0
   && S.passedLines(rP.passed)[0].indexOf('accepted on the phone') < 0);
eq('...and with no earnings handed, nothing is held by Uber', rP.counts.heldByUber, 0);
// The places report's held time (its Busy tables' spells, its waiting line)
// holds the same trip by the same rule; one with a Took run is its run's.
var heldRun = { id: 'G2', tookAt: at(17, 2, 31), endedAt: at(17, 3, 0) };
eq('...the places report\'s held time takes the phone trip too, by the same rule, and only where earnings are handed',
   [TB.heldOf([heldRun], [phoneHold, Object.assign({}, phoneHold, { key: 'e6', match: Object.assign({}, phoneHold.match, { offer: 'G2' }) })]),
    TB.heldOf([heldRun])],
   [[[at(17, 2, 31), at(17, 3, 0)], [at(17, 2, 8), at(17, 2, 18)]], [[at(17, 2, 31), at(17, 3, 0)]]]);
// The card that began a phone trip is not inside its own hold. Uber's start
// is whole minutes (truncated) and score() takes a sighting up to 10 min
// after it, so the hold starts just after the card's own sighting (the
// match's offeredAt). Twenty cards three minutes apart, oc7 seen 19:21:20
// and accepted on the phone; Uber says 19:21 for 25 min. Held from Uber's
// minute, oc7 sat in its own hold: free 20 to 11, held 0 to 9.
var phoneEve = [];
for (var pe = 0; pe < 20; pe++) phoneEve.push(card('oc' + pe, at(18, 19, 0, 20) + pe * 180000, 5, 30, 3));
function phoneTripAt(startedAt, minutes) {
  return { key: 'eo', app: 'uber', date: '2026-03-18', startedAt: startedAt, minutes: minutes, amount: 5,
           match: { status: 'matched', offer: 'oc7', source: 'offer', cardPay: 5, offsetS: 0,
                    offeredAt: at(18, 19, 21, 20) } };
}
var peBare = S.analyse({ offers: phoneEve, orders: [], boots: 20 });
var peOwn = S.analyse({ offers: phoneEve, orders: [], boots: 20, earnings: [phoneTripAt('19:21', 25)] });
eq('a phone trip\'s hold starts after the card that began it: that card stays free, the 8 after it in the trip are held',
   [peBare.counts.free, peBare.counts.held, peOwn.counts.free, peOwn.counts.held, peOwn.passed.all.phone],
   [20, 0, 12, 8, 1]);
// Uber's start three minutes before the phone card: oc6 at 19:18:20 came
// before the trip was taken, and is not busy.
var peEarly = S.analyse({ offers: phoneEve, orders: [], boots: 20, earnings: [phoneTripAt('19:18', 28)] });
eq('...a card between Uber\'s start and the phone card is not busy (free, not held)',
   [peEarly.counts.free, peEarly.counts.held], [12, 8]);
eq('...the hold itself: just after the sighting to Uber\'s finish; none where the sighting is past the finish',
   [S.uberHolds([phoneTripAt('19:18', 28)], {}),
    S.uberHolds([phoneTripAt('19:00', 20)], {})],
   [[[at(18, 19, 21, 20) + 1, at(18, 19, 46)]], []]);
eq('...and the places report\'s held time starts there too',
   TB.heldOf([], [phoneTripAt('19:21', 25)]), [[at(18, 19, 21, 20) + 1, at(18, 19, 46)]]);
eq('...the other rulers beside it, each worked by the same function (at 50%, the cut is $10 and every card is good)',
   pp.tops.map(function (t) { return [t.top, t.cut, t.good]; }), [[10, 30, 10], [20, 14, 10], [30, 10, 50], [50, 10, 50]]);
var pLines = S.passedLines(pp);
eq('...in words, in the past tense, with each n',
   pLines, ['Good offers not taken on the record (the top 20% of this record\'s offers, $14.00/hr or more on the panel): '
            + '10 seen; 3 came with an order already in the car; of the 7 with none, you took 2 (29% of those taken or let go), '
            + '4 had no answer (which is not a take) and 1 you marked passed: 5 let go.',
            'When you let one go with nothing in the car, the next good one came: too few to give a median (n=4, 1 still open), '
            + 'and your next take came: too few to give a median (n=4, 1 still open). Minutes the rig was off are not counted '
            + '(1 wait ran across a stretch it was off). History, not advice: nothing on the rig reads it.']);
ok('...are in the summary, and none of it says which card to take or let go',
   pLines.every(function (l) { return rP.lines.indexOf(l) >= 0; })
   && rP.lines.every(function (l) { return !/\byou should\b|\btake (this|it|only)\b|\bdecline (this|it)\b|\bnext time\b/i.test(l); }));
// F5 (the reporting review): a Took taken back on the offers page (its drop
// row `by: 'offers'`, the fold's accepted null) is not taken, as earnings.js
// TAKEN_BACK and the Trends tab have it; its hold still makes G3 busy.
var back = recP();
back.offers.forEach(function (o) { if (o.id === 'G2') delete o.accepted; });
back.orders.forEach(function (o) { if (o.id === 'G2') o.by = 'offers'; });
var pb = S.analyse(Object.assign(back, { boots: 20 })).passed;
eq('F5: a Took taken back on the offers page is let go, not taken, and the card in its hold stays busy',
   [pb.all.taken, pb.all.busy, pb.all.passed, pb.all.unanswered], [1, 3, 6, 5]);
var backPanel = recP();
backPanel.offers.forEach(function (o) { if (o.id === 'G2') delete o.accepted; });
backPanel.orders.forEach(function (o) { if (o.id === 'G2') o.by = 'untick'; });
eq('...and so is one the panel took back', S.analyse(Object.assign(backPanel, { boots: 20 })).passed.all.taken, 1);
eq('...while a ✓ standing on the row still makes it taken whatever the drop says',
   S.analyse(Object.assign((function () { var r = recP(); r.orders.forEach(function (o) { if (o.id === 'G2') o.by = 'offers'; });
     return r; }()), { boots: 20 })).passed.all.taken, 2);
// S6: a wait that ran through a trip the driver took counts only the free
// minutes. g1 let go at 7pm; an ordinary card Took at 7:02, on the trip to
// 7:40; g2 good but inside that hold; g3 the next free good card at 7:41.
(function () {
  var t0 = new Date(2026, 9, 14, 19, 0).getTime(), M = 60000, offs = [];
  // Eleven fillers and an ordinary take under three good cards: the top 20% of 15 falls between the take ($12) and the $40s, at $17.60.
  for (var i = 0; i < 11; i++) offs.push({ id: 'f' + i, at: t0 - 60 * M + i * M, ph: 5 + i * 0.25, block: 6 });
  offs.push({ id: 'g1', at: t0, ph: 40, block: 6 }, { id: 'tk', at: t0 + 2 * M, ph: 12, block: 6 },
            { id: 'g2', at: t0 + 20 * M, ph: 40, block: 6 }, { id: 'g3', at: t0 + 41 * M, ph: 40, block: 6 });
  offs.sort(function (a, b) { return a.at - b.at; });
  var byId = {}; offs.forEach(function (o) { byId[o.id] = { id: o.id }; });
  var p = S.passedOf(offs, byId, { tk: 'took' }, offs.map(function (o) { return { id: o.id, seen: o.at }; }),
                     [[t0 - 60 * M, t0 + 60 * M]], [[t0 + 2 * M, t0 + 40 * M]], 20);
  eq('S6: from g1 to the next free good card is 3 free minutes (2 before the Took, 1 after the drop), not 41; '
     + 'the open wait (g3, none after it) said beside the n',
     [p.cut, p.waits.minutes.good, p.waits.counts.throughHold, p.waits.good.open, p.waits.minutes.take], [17.6, [3], 1, 1, [2]]);
  // F4: a ruler handed in (the places report's, over its own offers) is the line used, with its n and days.
  var pg = S.passedOf(offs, byId, { tk: 'took' }, offs.map(function (o) { return { id: o.id, seen: o.at }; }),
                      [[t0 - 60 * M, t0 + 60 * M]], [[t0 + 2 * M, t0 + 40 * M]], 20, { cut: 39, n: 500, over: 100, days: 12 });
  eq('F4: a ruler handed in is the one used, said over the report\'s offers and days',
     [pg.cut, pg.n, pg.over, pg.days, pg.report, pg.all.good, /report's 500 offers over its 12 days/.test(S.passedLines(pg)[0])],
     [39, 500, 100, 12, true, 3, true]);
}());
eq('...and the offers page\'s light answer (/api/gold) works none of it out',
   S.analyse(Object.assign(recP(), { light: true })).passed, undefined);

/* --- 8. rush against quiet hours: a $/hr line against a $/mi line --------
 *
 * Invented journals in February 2026 (no clock change), eight shift days
 * (the 2nd-5th and 9th-12th). Each driver day has a busy stretch, a card
 * every 3 minutes from 18:00 to 19:57 (40 cards), and a quiet one after
 * midnight, a card every 10 minutes from 00:00 to 02:50 (18 cards), the same
 * driver day (before 4am). Timed orders are taken just after each stretch's
 * last card (19:58, 02:58, a second apart), so their holds cut no card out of
 * free time and their Took's clock hour is the stretch's own.
 *
 *   kind  pay  card min  card mi  card $/hr  $/mi  real min
 *    A    $20     20       10        60      2.00     80    long, the card 4x optimistic
 *    B    $12     15        2        48      6.00     15    short, honest
 *    C     $5     30        5        10      1.00     30
 *    D    $30     30       15        60      2.00     30    honest
 *    E     $6     20      1.5        18      4.00     20
 *    F     $8     30        8        16      1.00     30
 *    G    $10     30        2        20      5.00     10    the card 3x pessimistic
 *
 * The split: hours 0 and 1 hold 6 cards in 1 free hour a day, hour 2 6 in
 * 58 min (6.21 an hour); 18 and 19 hold 20 and 20 (20.69 an hour). Ranked
 * from the quietest, 0, 1 and 2 together hold 23.73 of 39.47 free hours by
 * the time 18 comes, past half, so quiet is 12am-2am and busy 6-7pm. */
(function () {
  function atF(day, h, m, s) { return new Date(2026, 1, day, h, m || 0, s || 0).getTime(); }
  var KINDS = { A: [20, 20, 10, 80], B: [12, 15, 2, 15], C: [5, 30, 5, 30], D: [30, 30, 15, 30],
                E: [6, 20, 1.5, 20], F: [8, 30, 8, 30], G: [10, 30, 2, 10] };
  function kindOf(k, slow) {
    var x = KINDS[k];
    return { pay: x[0], min: x[1], mi: x[2], act: slow ? x[1] * slow : x[3] };
  }
  var DAYS = [2, 3, 4, 5, 9, 10, 11, 12];
  // o: { quiet, busy: cycles of kinds; quietTimed, busyTimed: kinds timed
  // each day (or a function of the day's index); quietSlow: every quiet
  // order's real minutes = card x this, in place of the table's; only: the
  // day indexes to build }.
  function journal(o) {
    var offers = [], orders = [];
    DAYS.forEach(function (d, di) {
      var k, i;
      for (i = 0; i < 40; i++) {
        k = kindOf(o.busy[i % o.busy.length]);
        offers.push(card('qb' + d + '-' + i, atF(d, 18, 3 * i), k.pay, k.min, k.mi));
      }
      var qpat = typeof o.quiet === 'function' ? o.quiet(di) : o.quiet;
      for (i = 0; i < 18; i++) {
        k = kindOf(qpat[i % qpat.length], o.quietSlow);
        offers.push(card('qq' + d + '-' + i, atF(d + 1, 0, 10 * i), k.pay, k.min, k.mi));
      }
      function timedAt(list, when, tag, slow) {
        (list || []).forEach(function (t, j) {
          var kk = kindOf(t, slow), took = when + j * 1000;
          orders.push({ id: tag + d + '-' + j, tookAt: took, endedAt: took + kk.act * 60000, app: 'uber', pay: kk.pay,
                        cardMinutes: kk.min, cardMiles: kk.mi, actualMinutes: kk.act });
        });
      }
      timedAt(typeof o.busyTimed === 'function' ? o.busyTimed(di) : o.busyTimed, atF(d, 19, 58), 'qbo', null);
      timedAt(typeof o.quietTimed === 'function' ? o.quietTimed(di) : o.quietTimed, atF(d + 1, 2, 58), 'qqo', o.quietSlow);
    });
    return { offers: offers, orders: orders };
  }
  var BUSY = ['D', 'E', 'F', 'E'], BUSY_T = ['D', 'E', 'E', 'F'];

  /* 1. Quiet hours genuinely favour a $/mi line. Each quiet night: 6 A, 9 B,
   * 3 C (A B C B A B, three times); 2 A, 3 B and a C timed, the cards' own
   * mix. Free H = 2 h 58 min = 2.9667 h a night.
   *   $/hr line $12-$48: A and B. Pay 6x20 + 9x12 = 228; card 6x20 + 9x15 =
   *     255 min x the ratio of the A and B timed, (160 + 45) / (40 + 45) =
   *     2.41, = 615 min. 228 / (2.9667 + 10.25) = $17.25/hr.
   *   $/mi line $2.25+: B alone (A is $2.00/mi). Pay 108, card 135 min x
   *     B's ratio 1 = 2.25 h: 108 / 5.2167 = $20.70/hr.
   *   No $/hr line can keep B without A (B $48/hr, A $60/hr).
   * Every night is the same, so out of sample is in sample: +$3.45, and the
   * interval is that one figure. Busy hours, D E F E: the $/hr line at
   * $20-$60 keeps D alone: 10 x 30 = 300 over 1.9667 + 5 = $43.06/hr; the
   * best $/mi line ($1.25-$2.00) keeps D and E: 420 / (1.9667 + 11.6667) =
   * $30.81/hr. So the busy half favours the $/hr line by $12.26. */
  var j1 = journal({ quiet: ['A', 'B', 'C', 'B', 'A', 'B'], busy: BUSY,
                     quietTimed: ['A', 'A', 'B', 'B', 'B', 'C'], busyTimed: BUSY_T });
  var q1 = S.analyse({ offers: j1.offers, orders: j1.orders }).quiet;
  var Q1 = q1.parts[0], B1 = q1.parts[1];
  eq('8: the split is read off the record: hours 0-2 quiet, 18-19 busy',
     [q1.split.ok, q1.split.quiet.hours, q1.split.busy.hours], [true, [0, 1, 2], [18, 19]]);
  eq('...each clock hour\'s offers per free hour, and its half',
     q1.split.byHour.map(function (h) { return [h.hour, h.perFreeHour, h.part]; }),
     [[0, 6, 'quiet'], [1, 6, 'quiet'], [2, 6.21, 'quiet'], [18, 20, 'busy'], [19, 20.69, 'busy']]);
  eq('...and each half\'s pooled figures', [q1.split.quiet.perFreeHour, q1.split.quiet.freeHours,
     q1.split.busy.perFreeHour, q1.split.busy.freeHours], [6.07, 23.73, 20.34, 15.73]);
  eq('quiet: 8 shift days, 144 offers seen free, 48 timed of its own, gross (no running cost on the rows)',
     [Q1.days, Q1.offers, Q1.timed, Q1.ratioOwn, Q1.basis], [8, 144, 48, true, 'gross']);
  eq('...the best $/hr line in sample: $12+, 228 / (2.9667 + 10.25) a night', [Q1.bestHour.T, Q1.bestHour.value], [12, 17.25]);
  eq('...the best $/mi line: $2.25+/mi, B alone, 108 / 5.2167', [Q1.bestMile.T, Q1.bestMile.value], [2.25, 20.7]);
  eq('...out of sample, day by day, the same lines and figures, and the difference +$3.45',
     [Q1.heldOut.days, Q1.heldOut.hr, Q1.heldOut.mi, Q1.heldOut.diff, Q1.heldOut.diffCi, Q1.heldOut.linesPicked],
     [8, 17.25, 20.7, 3.45, [3.45, 3.45], { hr: [12, 12], mi: [2.25, 2.25] }]);
  eq('...so the quiet half favours the $/mi line', Q1.verdict, 'mile');
  eq('busy: D alone at $20+ against D and E at $1.25+/mi, $43.06 against $30.81: the $/hr line',
     [B1.bestHour.T, B1.bestHour.value, B1.bestMile.T, B1.bestMile.value, B1.heldOut.diff, B1.verdict],
     [20, 43.06, 1.25, 30.81, -12.26, 'hour']);
  ok('the plain words say quiet hours do favour a $/mi line, by how much and how sure',
     q1.lines.indexOf('On your record, quiet hours do favour a $/mi line: out of sample it beat the $/hr line by '
                      + '$3.45/hr, and the 95% interval stays above zero.') >= 0);
  ok('...name the split\'s hours', /quiet is the clock hours with the fewest offers per free hour that together hold 50% of your free time — 12am, 1am, 2am \(6\.07 offers an hour free/.test(q1.lines[0]));
  /* Card against real: quiet (160 + 45 + 30) / (40 + 45 + 30) = 2.04, busy 1.00. */
  eq('card against real by the split: quiet 2.04x, busy 1.00x, the card understating the quiet trips',
     [q1.cardVsReal.quiet, q1.cardVsReal.busy, q1.cardVsReal.diff, q1.cardVsReal.verdict], [2.04, 1, 1.04, 'longer']);
  ok('every line ends on reading only, the Settled refusals standing',
     /^Reading only: nothing on the rig reads this.*stay refused \(AUDITS\.md, Settled\) unless you revisit them with this evidence\.$/
       .test(q1.lines[q1.lines.length - 1]));
  ok('...and no line tells anyone what to do', q1.lines.every(function (l) { return !/\byou should\b|\bset your\b|\btake only\b|\bswitch to\b/i.test(l); }));
  // Net where the rows carry a running cost: the $/mi line's short trips
  // drive fewer miles, so its lead widens and the figure says net.
  var q1n = S.analyse({ offers: j1.offers, orders: j1.orders, costPerMile: 0.5 }).quiet;
  ok('with a running cost the figures are net, and the $/mi line\'s lead grows',
     q1n.parts[0].basis === 'net' && q1n.parts[0].heldOut.diff > Q1.heldOut.diff && /\(\$[\d.]+\/hr net\)/.test(q1n.lines[1]));

  /* 2. Quiet hours do not favour a $/mi line. Quiet nights carry the busy
   * mix, D E F E, at 6 an hour, and every quiet order runs 0.8 of its card.
   * Of a night's 18 cards 5 are D, 9 E and 4 F. $/hr $20+ keeps D: 150 /
   * (2.9667 + 0.8 x 150 / 60) = $30.20/hr; the best $/mi line keeps D and E:
   * 204 / (2.9667 + 0.8 x 330 / 60) = $27.69/hr. The $/hr line by $2.51. */
  var j2 = journal({ quiet: BUSY, busy: BUSY, quietSlow: 0.8, quietTimed: BUSY_T, busyTimed: BUSY_T });
  var q2 = S.analyse({ offers: j2.offers, orders: j2.orders }).quiet;
  var Q2 = q2.parts[0];
  eq('quiet hours with the busy mix: $20+ $30.20 against $1.25+/mi $27.69, out of sample too',
     [Q2.bestHour.T, Q2.bestHour.value, Q2.bestMile.T, Q2.bestMile.value, Q2.heldOut.diff, Q2.verdict],
     [20, 30.2, 1.25, 27.69, -2.51, 'hour']);
  ok('...and the words say quiet hours do not favour a $/mi line',
     q2.lines.some(function (l) { return /^On your record, quiet hours do not favour a \$\/mi line: out of sample the \$\/hr line beat it by \$2\.51\/hr/.test(l); }));
  eq('...while the card overstated the quiet trips: 0.80x against 1.00x, beyond chance',
     [q2.cardVsReal.quiet, q2.cardVsReal.busy, q2.cardVsReal.verdict], [0.8, 1, 'shorter']);
  ok('...said so', q2.lines.some(function (l) { return /^Card against real: real minutes ran 0\.80x the card's in quiet hours \(32 timed\).*the card overstated the trip time more, beyond chance/.test(l); }));

  /* 3. Too few timed trips: record 1's cards, the quiet orders on one night
   * only (6, under the floor of 10). No verdict for quiet, said; busy still
   * has one; card against real gives the ratios but no verdict (quiet timed
   * on one day of the five needed). */
  var j3 = journal({ quiet: ['A', 'B', 'C', 'B', 'A', 'B'], busy: BUSY, busyTimed: BUSY_T,
                     quietTimed: function (i) { return i === 0 ? ['A', 'A', 'B', 'B', 'B', 'C'] : []; } });
  var q3 = S.analyse({ offers: j3.offers, orders: j3.orders }).quiet;
  eq('the floor is stated: 5 shift days and 10 timed orders of the half\'s own', [q3.floors.days, q3.floors.timed], [5, 10]);
  eq('six quiet orders: no verdict, no held-out figure, the reason kept',
     [q3.parts[0].timed, q3.parts[0].verdict, q3.parts[0].heldOut, q3.parts[0].thin], [6, 'thin', null, ['timed']]);
  eq('...the busy half still judged', q3.parts[1].verdict, 'hour');
  ok('...and the words say not enough timed trips yet, with the counts',
     q3.lines.indexOf('On your record, quiet hours cannot be said to favour either line yet: not enough timed trips yet (6 of 10).') >= 0
     && q3.lines.some(function (l) { return /^Quiet hours: .*No verdict — not enough timed trips yet: 6 timed in quiet hours, 10 needed\.$/.test(l); }));
  eq('...card against real: ratios, but a half timed on one night is no verdict', [q3.cardVsReal.quietDays, q3.cardVsReal.verdict,
     q3.cardVsReal.diffCi], [1, 'thin', null]);

  /* 4. What the held-out figure takes out. Record 2's busy mix in both
   * halves at the card's word (D E F E, ratio 1), but one quiet night is all
   * G ($10, 30 card min, really 10: $20/hr on the card) with four G orders
   * timed. In sample, $20+ keeps 35 D and 18 G: pay 1,230, card 1,590 min x
   * (7 x 30 + 4 x 10) / (7 x 30 + 4 x 30) = 0.758, so 1,230 / (23.73 +
   * 20.08) = $28.08/hr, the G night's own minutes flattering its own score.
   * Held out, that night is scored with the ratio the other seven measured
   * (1.00): 180 / (2.9667 + 9) = $15.04 for the night; each other night with
   * the G night in its fit, 0.733: 150 / (2.9667 + 1.8333). Summed, 1,230 /
   * 45.567 = $26.99/hr: a dollar the in-sample best had and did not earn. */
  var j4 = journal({ quiet: function (i) { return i === 0 ? ['G'] : BUSY; }, busy: BUSY, busyTimed: BUSY_T,
                     quietTimed: function (i) { return i === 0 ? ['G', 'G', 'G', 'G'] : BUSY_T; } });
  var Q4 = S.analyse({ offers: j4.offers, orders: j4.orders }).quiet.parts[0];
  eq('one lucky night: in sample the $/hr line is $20+ at $28.08', [Q4.bestHour.T, Q4.bestHour.value], [20, 28.08]);
  eq('...out of sample the same line, scored on each night with the other nights\' ratio: $26.99',
     [Q4.heldOut.linesPicked.hr, Q4.heldOut.hr], [[20, 20], 26.99]);
  ok('...so the held-out figure sits under the in-sample best', Q4.heldOut.hr < Q4.bestHour.value - 1);
  ok('...and its interval is drawn over nights that differ', Q4.heldOut.hrCi[1] - Q4.heldOut.hrCi[0] > 1);

  /* 5. Nights that disagree. Every other quiet night is record 1's (where
   * the $/mi line wins by $3.45), the rest record 2's mix at the card's word
   * (where the $/hr line wins). Pooled, the $/hr line is ahead by 82 cents
   * out of sample, and the nights resampled put the difference anywhere from
   * -$2.41 to +$1.49: neither beyond chance, and the words say so rather
   * than crowning the point estimate. */
  var j5 = journal({ quiet: function (i) { return i % 2 ? ['A', 'B', 'C', 'B', 'A', 'B'] : BUSY; }, busy: BUSY,
                     busyTimed: BUSY_T, quietTimed: function (i) { return i % 2 ? ['A', 'A', 'B', 'B', 'B', 'C'] : BUSY_T; } });
  var q5 = S.analyse({ offers: j5.offers, orders: j5.orders }).quiet, Q5 = q5.parts[0];
  eq('nights that disagree: $/hr ahead by $0.82 out of sample, the interval across zero, no verdict either way',
     [Q5.heldOut.diff, Q5.heldOut.diffCi, Q5.verdict], [-0.82, [-2.41, 1.49], 'even']);
  ok('...said as neither, not as the point estimate',
     q5.lines.some(function (l) { return /^On your record, quiet hours do not clearly favour a \$\/mi line: the difference out of sample could be either way/.test(l); }));

  /* 6. A lead on the point estimate only. Record 1, but on two nights of
   * eight (the 2nd and the 9th) the quiet cards come A A A C A B: mostly
   * long A, one B in six, and the timed orders that night A A A B C. On
   * those nights the $/mi line has one B an hour to wait for and the $/hr
   * line keeps the A's; on the other six it wins as in record 1. Pooled, the
   * $/mi line is $2.03 ahead out of sample, but resampled nights put the
   * difference from -$2.76 to +$4.77: a lead, not one beyond chance. */
  var j6 = journal({ quiet: function (i) { return i % 4 === 0 ? ['A', 'A', 'A', 'C', 'A', 'B'] : ['A', 'B', 'C', 'B', 'A', 'B']; },
                     busy: BUSY, busyTimed: BUSY_T,
                     quietTimed: function (i) { return i % 4 === 0 ? ['A', 'A', 'A', 'B', 'C'] : ['A', 'A', 'B', 'B', 'B', 'C']; } });
  var Q6 = S.analyse({ offers: j6.offers, orders: j6.orders }).quiet.parts[0];
  eq('a $/mi lead of $2.03 out of sample whose interval crosses zero is no verdict',
     [Q6.heldOut.diff, Q6.heldOut.diffCi, Q6.verdict], [2.03, [-2.76, 4.77], 'even']);
  /* No split: every free minute in one clock hour. */
  var one = [];
  for (var i = 0; i < 20; i++) one.push(card('qx' + i, atF(16, 18, 2 * i), 10, 20, 4));
  var qx = S.analyse({ offers: one, orders: [] }).quiet;
  eq('free time in one clock hour: no split, said', [qx.split.ok, qx.parts.length,
     /^Rush against quiet hours: not enough yet — free time in 1 clock hour, and a split needs two\.$/.test(qx.lines[0])], [false, 0, true]);
  eq('...and the offers page\'s light answer works none of it out',
     S.analyse({ offers: j1.offers, orders: j1.orders, light: true }).quiet, undefined);
}());

/* --- 9. how taken stacks really paid ---------------------------------------
 *
 * Invented evenings, 10 to 16 March, every order timed at the door by the
 * rig, no running cost (no offer row carries one), so each $/hr is pay over
 * the clock. Five stacks, each first Took to last end:
 *   10th 19:00  A $15 30 min, B $12 at 19:10 35 min    45 min $27  $36/hr
 *   11th 19:00  A $10 30, B $8 at 19:20 25, C $9 at 19:40 20: A and C never
 *               share a minute, but B shares with both, so one stack of
 *               three, 60 min $27                           $27/hr (15 shared)
 *   12th 19:00  A $14 30, B $13 at 19:15 30               45 min $27  $36/hr
 *   12th 21:00  A $9 20, B $12 at 21:05 25 (9pm–12)        30 min $21  $42/hr
 *   13th 19:00  A $20 40, B $10 at 19:10 35               45 min $30  $40/hr
 * Type 7 over 27, 36, 36, 40, 42: P25 36, median 36, P75 40; five stacks on
 * four shift days, at the floor. Timed one by one, section 2 would have read
 * the 10th's pair at $30 and $20.57: the shared minutes twice.
 * Left out, one each:
 *   14th  an undone Drop: A's Drop at 19:05 was taken back and A was never
 *         put down again, so it has no end and is held for its card's 25
 *         minutes; B at 19:10 shares them. Not timed at the door, and B is
 *         no single. Believed, the undone Drop would have made B one.
 *   15th  B's card ($1.68, suspect) never read cleanly.
 *   16th  an order the drop row says was carried with another (carried 2)
 *         whose partner is on no row here.
 * Singles, 20 card minutes each: in 6–9pm $10, $11, $12, $9 on 30-min
 * clocks, $13 on 30 and $10 on 25 = 20, 22, 24, 18, 26, 24 $/hr: median
 * 23, P25 20.5, P75 24, six on six days. One more at 4pm ($20 on 30, $40/hr)
 * is in 3–6pm, where no stack began: in the all-blocks count, not the
 * comparison. */
(function () {
  function ord(id, day, h, m, pay, act, extra) {
    var took = at(day, h, m);
    var o = { id: id, tookAt: took, endedAt: act === null ? null : took + act * 60000, app: 'uber', pay: pay,
              cardMinutes: 20, actualMinutes: act };
    Object.keys(extra || {}).forEach(function (k) { o[k] = extra[k]; });
    return o;
  }
  var stacksOnly = [
    ord('k1a', 10, 19, 0, 15, 30), ord('k1b', 10, 19, 10, 12, 35),
    ord('k2a', 11, 19, 0, 10, 30), ord('k2b', 11, 19, 20, 8, 25), ord('k2c', 11, 19, 40, 9, 20),
    ord('k3a', 12, 19, 0, 14, 30), ord('k3b', 12, 19, 15, 13, 30),
    ord('k4a', 12, 21, 0, 9, 20), ord('k4b', 12, 21, 5, 12, 25),
    ord('k5a', 13, 19, 0, 20, 40), ord('k5b', 13, 19, 10, 10, 35)
  ];
  var undone = [ord('u1a', 14, 19, 0, 11, null, { cardMinutes: 25 }), ord('u1b', 14, 19, 10, 12, 30)];
  var doubted = [ord('d1a', 15, 19, 0, 15, 30), ord('d1b', 15, 19, 10, 1.68, 30)];
  var lone = [ord('p1', 16, 19, 0, 14, 30, { carried: 2 })];
  var singles = [ord('s10', 10, 18, 0, 10, 30), ord('s11', 11, 18, 0, 11, 30), ord('s12', 12, 18, 0, 12, 30),
                 ord('s13', 13, 18, 0, 9, 30), ord('s14', 14, 20, 30, 13, 30), ord('s15', 15, 20, 30, 10, 25),
                 ord('s16', 10, 16, 0, 20, 30)];
  // The cards: k1b's own, seen while k1a was in the car and taken; one let
  // go meanwhile; an Uber add-on during the 11th's stack; and one free card
  // at 17:30 each evening. d1b's suspect card is no offer section 1 counts.
  var offs = [card('k1b', at(10, 19, 9, 30), 12, 15, 3), card('h1', at(10, 19, 20), 7, 20, 4),
              card('h2', at(11, 19, 25), 4, 8, 1, { addon: true }),
              card('d1b', at(15, 19, 9), 1.68, 20, 4, { suspect: true })];
  for (var d = 10; d <= 16; d++) offs.push(card('f' + d, at(d, 17, 30), 8, 20, 4));
  var all = stacksOnly.concat(undone, doubted, lone, singles);
  var r9 = S.analyse({ offers: offs, orders: all });
  var k = r9.stacks;
  eq('stacks: five timed at the door on four shift days, eleven orders, one of three',
     [k.stacks.n, k.stacks.days, k.orders, k.sizes], [5, 4, 11, { two: 4, more: 1 }]);
  eq('...each one\'s $/hr is its pay over the first Took to the last end, the three-order one included',
     k.list.map(function (s) { return [s.size, s.minutes, s.net, s.ph]; }),
     [[2, 45, 27, 36], [3, 60, 27, 27], [2, 45, 27, 36], [2, 30, 21, 42], [2, 45, 30, 40]]);
  eq('...the three-order stack\'s own clocks shared 15 minutes, counted once here', k.list[1].shared, 15);
  eq('...median and quartiles over the five', [k.stacks.p25, k.stacks.p50, k.stacks.p75], [36, 36, 40]);
  eq('singles in the blocks the stacks began in: six, median 23, the 4pm one out of the comparison',
     [k.blocks, k.singles.n, k.singles.days, k.singles.p25, k.singles.p50, k.singles.p75, k.singlesAll.n],
     [['6–9pm', '9pm–12'], 6, 6, 20.5, 23, 24, 7]);
  eq('...an undone Drop (no end) keeps its partner out of the singles; a doubted card and a partner off the record are left out',
     k.leftOut, { door: 1, clock: 0, pay: 1, partner: 1 });
  eq('...by block, each half with its n',
     k.byBlock.map(function (b) { return [b.name, b.stacks.n, b.singles.n]; }),
     [['3–6pm', 0, 1], ['6–9pm', 4, 6], ['9pm–12', 1, 0]]);
  // Believed, the undone Drop's moment (19:05) would end A before B's Took:
  // B a single at $24/hr and the stack gone.
  var believed = S.analyse({ offers: offs, orders: stacksOnly.concat(
    [ord('u1a', 14, 19, 0, 11, null, { cardMinutes: 25, endedAt: at(14, 19, 5) }), undone[1]], doubted, lone, singles) }).stacks;
  eq('...the undone Drop believed would have made its partner a single: why the end is the one after the undo',
     [believed.leftOut.door, believed.singles.n], [0, 7]);
  // The doubted card's pay is the one to fear: $1.68 in a stack would have
  // read $16.68 over 40 min, $25.02/hr, and moved the median.
  eq('...the doubted card is in no stack', k.list.some(function (s) { return s.ids.indexOf('d1b') >= 0; }), false);
  eq('arrivals: three of ten offers came with an order in the car, one an add-on, one taken',
     k.arrivals, { offers: 10, held: 3, share: 0.3, addons: 1, took: 1, phone: 0 });
  var said = r9.lines.filter(function (l) { return /^Stacks you took/.test(l); });
  eq('the words: both medians with their n and spread, and what was left out',
     said, ['Stacks you took (two or more orders in the car at once): 5 stacks timed at the door on 4 shift days '
            + '(11 orders, 1 of three or more), from the first Took to the last order\'s end: a median $36.00/hr (half '
            + 'between $36.00 and $40.00). Single orders taken in the same three-hour blocks (6–9pm, 9pm–12): a median '
            + '$23.00/hr (half between $20.50 and $24.00), n=6 on 6 shift days. Left out: 1 stack with an order not timed '
            + 'at the door by the rig; 1 stack with a card whose pay was never read cleanly; 1 order marked carried with '
            + 'another that is not on this record. Each is the cards\' pay less the running cost the rig took off, over '
            + 'the real clock, as the actual $/hr above. Descriptive: no verdict, line or target reads it.']);
  ok('...and the share of offers that came with the car held',
     r9.lines.indexOf('Offers that came while an order was already in the car: 3 of 10 (30%), 1 of them an Uber add-on; '
                      + 'you took 1 of them.') >= 0);
  ok('...no line tells the driver to stack or not',
     !r9.lines.some(function (l) { return /^Stacks/.test(l) && /\b(should|better|worse|worth)\b/.test(l); }));

  // Too few: the first three stacks alone, and five on one evening.
  var few = S.analyse({ offers: offs, orders: stacksOnly.slice(0, 7).concat(singles) });
  eq('three stacks: the n, no figure, and said plainly',
     [few.stacks.stacks.n, few.stacks.stacks.p50,
      few.lines.filter(function (l) { return /^Stacks you took/.test(l); })[0].indexOf('only 3 stacks timed at the door on '
        + '3 shift days (7 orders, 1 of three or more), too few to give a figure yet (a figure needs 5 on 2 shift days)') > 0],
     [3, null, true]);
  var oneNight = [];
  for (var i = 0; i < 5; i++) {
    oneNight.push(ord('n' + i + 'a', 10, 18 + i, 0, 10, 30), ord('n' + i + 'b', 10, 18 + i, 10, 10, 30));
  }
  var night = S.analyse({ offers: offs, orders: oneNight }).stacks.stacks;
  eq('five stacks on one shift day: still no figure (two days needed)', [night.n, night.days, night.p50], [5, 1, null]);
  // An Uber-timed member: Uber's minutes are no door timing for a stack.
  var ub = stacksOnly.map(function (o) { return o.id === 'k1b' ? Object.assign({}, o, { timedBy: 'uber' }) : o; });
  eq('an order timed by Uber\'s minutes leaves its stack out, counted', S.analyse({ offers: offs, orders: ub }).stacks.leftOut.door, 1);
  // A Took taken back on the offers page was never carried: its partner is
  // a single, not a stack.
  var back = [ord('b1a', 10, 19, 0, 10, 30, { by: 'offers' }), ord('b1b', 10, 19, 10, 10, 30)];
  var rb = S.analyse({ offers: offs, orders: back }).stacks;
  eq('a Took taken back makes no stack', [rb.stacks.n, rb.singlesAll.n], [0, 1]);
  // A trip accepted on the phone with no Took held the car too: the order
  // beside it is no single, and the pair has no door time.
  var phoneE = [{ key: 'e1', app: 'uber', date: '2026-03-10', startedAt: '19:00', minutes: 30, amount: 9, status: 'completed',
                  match: { status: 'matched', source: 'offer', offer: 'h1', offsetS: 0, offeredAt: at(10, 18, 59) } }];
  var rp9 = S.analyse({ offers: offs, orders: [ord('q1', 10, 19, 10, 10, 30)], earnings: phoneE });
  eq('beside a trip accepted on the phone, an order is no single (the pair has no door time)',
     [rp9.counts.heldByUber, rp9.stacks.singlesAll.n, rp9.stacks.leftOut.door], [1, 0, 1]);
  eq('the offers page\'s light answer works none of it out', S.analyse({ offers: offs, orders: all, light: true }).stacks, undefined);
  // A stack found but not timed whole says so, and gives no figure.
  ok('a stack with no door time: found, not timed whole, no figure',
     S.analyse({ offers: offs, orders: undone }).lines.indexOf('Stacks you took (two or more orders in the car at once): '
       + '1 stack found, not timed whole yet. Left out: 1 stack with an order not timed at the door by the rig. '
       + 'Descriptive: no verdict, line or target reads it.') >= 0);
  // Nothing taken: no stacks line at all.
  ok('no orders: no stacks line', !S.analyse({ offers: offs, orders: [] }).lines.some(function (l) { return /^Stacks/.test(l); }));
  // The order record's `with` reaches strategy.js through the places
  // report: takenRuns' `together` (the drop row's carried 2 or the record's
  // `with`) was dropped by strategyOrders, which kept its own overlap only.
  eq('the places report keeps takenRuns\' together (the record\'s `with`) beside its own overlap',
     TB.strategyOrders([{ id: 'w1', tookAt: at(10, 19, 0), endedAt: at(10, 19, 30), by: 'gps', together: true, carried: 1 }], [], null)
       .map(function (o) { return o.together; }), [true]);
}());

// Run as a child, it answers one JSON request with the same analysis.
var cp = require('child_process'), path = require('path');
var child = cp.spawnSync(process.execPath, [path.join(__dirname, '..', 'tools', 'strategy.js')],
                         { input: JSON.stringify({ offers: two, orders: ords, costPerMile: 0.3, target: 25 }), encoding: 'utf8' });
var got = null;
try { got = JSON.parse(child.stdout); } catch (e) { got = null; }
eq('run as a child, it gives the same answer as required', got && [got.curve.best, got.lines], [r1.curve.best, r1.lines]);
var bad = cp.spawnSync(process.execPath, [path.join(__dirname, '..', 'tools', 'strategy.js')], { input: 'not json', encoding: 'utf8' });
eq('...and refuses a request that is not JSON', [bad.status, /not JSON/.test(bad.stderr)], [2, true]);

console.log(fail ? '\n' + pass + ' passed, ' + fail + ' FAILED' : '\nAll ' + pass + ' strategy checks passed');
process.exitCode = fail ? 1 : 0;
