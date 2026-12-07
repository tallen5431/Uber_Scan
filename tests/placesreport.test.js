/* The NucBox's offline report of where good offers start.
   Run with: node tests/placesreport.test.js

   tools/places_report.js changes no verdict and never reaches the rig, and
   that is the reason it is held hardest where it could flatter: a ranking
   printed in colour that chance would print as often, an hour of the night
   passed off as a place, a placed third of the record passed off as the
   whole, and a customer's door in a file meant for reading.

   Every name, street and coordinate here is invented: shops that do not
   exist, on streets that do not exist, round a point in open water (12.3 N,
   45.6 E) nowhere near the driver. The geocoder is a fake that answers in
   the relay's shape (server.js nbxHits), so the rig's own map-view.js rules
   decide every pin exactly as they would on the NucBox. */

'use strict';

process.env.TZ = process.env.TZ || 'America/New_York';

var path = require('path');
var fs = require('fs');
var os = require('os');
var P = require('../tools/places_report.js');
var MV = require('../map-view.js');
var A = require('../advice.js');
var TR = require('../trends.js');

var pass = 0, fail = 0;
function eq(name, got, want) {
  if (JSON.stringify(got) === JSON.stringify(want)) { pass += 1; return; }
  fail += 1;
  console.log('FAIL  ' + name + ': got ' + JSON.stringify(got) + ' want ' + JSON.stringify(want));
}
function ok(name, cond) { eq(name, !!cond, true); }

var BASE = { lat: 12.3, lon: 45.6 };
function off(dLat, dLon) { return { lat: BASE.lat + dLat, lon: BASE.lon + dLon }; }

// A card the rig stands behind, its fix good, its distance a yardstick.
function card(extra) {
  var o = { id: 'x', at: at(1, 20), pay: 10, perHour: 20, minutes: 30, miles: 6, hasTotal: true,
            whole: true, state: 'no', lat: BASE.lat, lon: BASE.lon, gpsOk: true, gpsAge: 1,
            gpsErr: 5, gpsMode: 3 };
  Object.keys(extra || {}).forEach(function (k) { o[k] = extra[k]; });
  return o;
}

// Local ms on 2026-03-<day> at <h>:<m>, the driver's clock.
function at(day, h, m) { return new Date(2026, 2, day, h, m || 0).getTime(); }

function rng(seed) {
  var s = seed >>> 0;
  return function () { s = (1664525 * s + 1013904223) >>> 0; return s / 4294967296; };
}

/* --- the fake NucBox ------------------------------------------------------ */

function hit(name, kind, called, pt) {
  return { lat: pt.lat, lon: pt.lon, name: name, kind: kind, called: called };
}
var ANSWERS = {
  'Fernbrook Grill': [hit('Fernbrook Grill, 12, Pell Lane, Faketown', 'amenity', 'Fernbrook Grill', off(0.01, 0.01))],
  // A chain: three branches inside a 6-mile disc.
  'Bramble Burger': [hit('Bramble Burger, 1, Ash Row, Faketown', 'amenity', 'Bramble Burger', off(0.02, 0)),
                     hit('Bramble Burger, 9, Elm Row, Faketown', 'amenity', 'Bramble Burger', off(-0.03, 0.02)),
                     hit('Bramble Burger, 40, Oak Row, Faketown', 'amenity', 'Bramble Burger', off(0, -0.04))],
  'Nowhere Diner': [],
  // One branch inside the disc and one forty miles off: one answers.
  'Quince Tea': [hit('Quince Tea, 3, Pell Lane, Faketown', 'amenity', 'Quince Tea', off(0.005, 0)),
                 hit('Quince Tea, 5, Far Road, Elsewhere', 'amenity', 'Quince Tea', off(0.6, 0))],
};
var STREETS = {
  '77 Quillon Way': [hit('Tallow Noodle, 77, Quillon Way, Faketown, 99999', 'amenity', 'Tallow Noodle', off(-0.01, 0.01))],
  '742 Ombre Avenue': [hit('742, Ombre Avenue, Faketown, 99999', 'building', '', off(0.03, 0.03))],
};
// Ten of a name, as Nominatim's limit cuts a big chain.
ANSWERS['Starling Coffee'] = [];
for (var s = 0; s < 10; s++) {
  ANSWERS['Starling Coffee'].push(hit('Starling Coffee, ' + s + ', Ash Row', 'amenity', 'Starling Coffee', off(0.001 * s, 0)));
}
var asked = [];
function fakeFetch(u) {
  asked.push(u);
  var q = new URLSearchParams(u.split('?')[1] || '');
  var list = q.has('q') ? (ANSWERS[q.get('q')] || []) : (STREETS[q.get('street')] || []);
  var body = { ok: true, cutAt: list.length >= 10 ? 10 : null, hits: list };
  return Promise.resolve({ ok: true, status: 200, json: function () { return Promise.resolve(body); } });
}
function nbx() {
  return new MV.NbxSearch({ gap: 0, fetch: fakeFetch });
}

/* --- the tests ------------------------------------------------------------ */

(async function () {

  /* --- placing a pickup, by the rig's own rules --- */

  var n = nbx();
  var one = await P.placePickup(n, 'Fernbrook Grill', card(), false);
  ok('a store\'s name that one place answers inside the disc is pinned', one.at);
  eq('...at that place', one.at && [one.at.lat, one.at.lon], [12.31, 45.61]);
  eq('...as a name', one.kind, 'name');
  var chain = await P.placePickup(n, 'Bramble Burger', card(), false);
  eq('a chain with several branches inside the disc is not placed', chain.at, null);
  eq('...and says so', chain.why, 'several');
  var cut = await P.placePickup(n, 'Starling Coffee', card(), false);
  eq('a list cut at the limit is not placed, however close its answers', [cut.at, cut.why], [null, 'capped']);
  var lone = await P.placePickup(n, 'Quince Tea', card(), false);
  ok('a name with one branch inside the disc and one far outside is pinned', lone.at && Math.abs(lone.at.lat - 12.305) < 1e-9);
  var none = await P.placePickup(n, 'Nowhere Diner', card(), false);
  eq('a name the map does not hold is not placed', [none.at, none.why], [null, 'noplace']);
  var door = await P.placePickup(n, 'Tallow Noodle (77 Quillon Way)', card(), false);
  ok('Uber\'s bracketed door is placed by the door', door.at && door.kind === 'door');
  ok('...and the street question went out without the store\'s name',
     asked.some(function (u) { return /street=77%20Quillon%20Way/.test(u); }));
  var noFix = await P.placePickup(n, 'Fernbrook Grill', card({ gpsOk: false, gpsWhy: 'stale' }), false);
  eq('a card with no usable fix is not placed (no disc, no answer)', [noFix.at, noFix.why], [null, 'nofix']);
  var before = asked.length;
  await P.placePickup(n, 'Fernbrook Grill', card({ gpsOk: undefined, lat: undefined, lon: undefined }), false);
  eq('...and nothing is asked for it', asked.length, before);
  var corner = await P.placePickup(n, 'Larkspur Ct & Ombre Rd, Faketown', card(), false);
  eq('a corner with no street index is not placed', [corner.at, corner.why], [null, 'cross']);
  var street = await P.placePickup(n, 'Quillon Way, Faketown', card(), false);
  eq('a street with no number is not a place', [street.at, street.why], [null, 'street']);
  ok('no question carried a town after a comma', !asked.some(function (u) { return /Faketown/.test(u); }));
  ok('every question was bounded by a viewbox', asked.every(function (u) { return /viewbox=/.test(u); }));

  // A pin far outside a short card's reach is refused by the disc.
  var near = await P.placePickup(n, 'Fernbrook Grill', card({ miles: 0.2 }), false);
  eq('a place outside the card\'s own distance plus slack is not placed', near.at, null);

  /* --- the words an unplaced pickup is counted under (wordsOf) ---
   *
   * The 45-day report's "not found inside the card's reach: 1342" was four
   * refusals under one label, and three of them not about the reach (AUDITS,
   * Done, "Four refusals were one label"). Four invented pickups, one each:
   * a door answered from the box's corner 4.4 mi out of a 3.9 mi disc, a door
   * the box held nothing for, a store OSM names a word shorter (a DoorDash
   * one-leg card, so the 60 mi default disc: nothing is outside that), and a
   * corner whose two streets run together. */
  var wordsAnswers = {
    '410 Pellmore Rd': [hit('410, Pellmore Road, Faketown', 'building', '', off(0.045, 0.045))],
    'Utopian Bowl Kitchen': [hit('Utopian Bowl, 3, Ash Row, Faketown', 'amenity', 'Utopian Bowl', off(0.01, 0.01))],
  };
  var wordsNbx = new MV.NbxSearch({ gap: 0, fetch: function (u) {
    var q = new URLSearchParams(u.split('?')[1] || '');
    var list = (q.has('q') ? wordsAnswers[q.get('q')] : wordsAnswers[q.get('street')]) || [];
    // ...the relay's bounded box: only what lies inside viewbox comes back.
    var b = (q.get('viewbox') || '').split(',').map(Number);
    if (b.length === 4) {
      list = list.filter(function (h) { return h.lon >= b[0] && h.lon <= b[2] && h.lat <= b[1] && h.lat >= b[3]; });
    }
    return Promise.resolve({ ok: true, status: 200, json: function () {
      return Promise.resolve({ ok: true, cutAt: null, hits: list });
    } });
  } });
  var wRows = [card({ id: 'w-past', pickup: 'Fernbrook Grill (410 Pellmore Rd)', miles: 3.4 }),
               card({ id: 'w-box', pickup: 'Larkspur Pharmacy (1554 N Ombre Hls Rd)' }),
               card({ id: 'w-name', pickup: 'Utopian Bowl Kitchen', app: 'doordash', hasTotal: false, legs: 1 })];
  var wPlaced = [];
  for (var wi = 0; wi < wRows.length; wi++) {
    wPlaced.push(await P.placePickup(wordsNbx, wRows[wi].pickup, wRows[wi], false));
  }
  eq('[words] each refusal keeps the search\'s own key',
     wPlaced.map(function (r) { return r.why; }), ['none', 'none', 'noplace']);
  eq('[words] ...and is counted in words that say what was measured',
     wPlaced.map(function (r) { return r.said; }),
     ['door found past the reach', "no such door in the reach's box",
      "no place of that exact name in the reach's box"]);
  var wCov = P.coverage(wRows, function (o) { return wPlaced[wRows.indexOf(o)] || { at: null }; });
  eq('[words] the Coverage tab and the summary count them apart, one label each',
     wCov.why.map(function (w) { return w.why + ' ' + w.n; }).sort(),
     ['door found past the reach 1', "no place of that exact name in the reach's box 1",
      "no such door in the reach's box 1"]);
  eq('[words] a corner run together and a street found without its number say so',
     [P.wordsOf({ why: 'together' }, 'together', 'cross'), P.wordsOf({ why: 'nodoor' }, 'nodoor', 'door')],
     ['a corner whose streets run together', 'street found, not that door']);
  eq('[words] ...a chain keeps the report\'s own words',
     P.wordsOf({ why: 'several' }, 'several', 'name'), 'several places answer (a chain, or branches)');
  ok('[words] and no label the report counts under claims the card\'s reach for a door, a name or a corner '
     + 'run together',
     ['none', 'noplace', 'nodoor', 'together'].every(function (k) { return !/card's reach/.test(P.WHY[k]); }));
  // ...and an area that stood in for a refusal says which, in the same words.
  var wArea = P.coverage([card({ id: 'w-a', pickup: 'x' })], function () {
    return { at: { lat: 12.3, lon: 45.6 }, level: 'area', kind: 'door', spread: 0.1,
             refused: 'nodoor', refusedSaid: 'street found, not that door' };
  });
  eq('[words] ...the level\'s "stood in for" says the refusal\'s words', wArea.levels[0].refused,
     'street found, not that door 1');

  /* --- a DoorDash pickup by the door its card printed (printedDoor, placeRow) ---
   *
   * The report read `row.pickup` alone, a DoorDash store's NAME, where the rig
   * asks the door printed under it first (server.js searchCardEarly,
   * pickupAsks). Invented stores round the open-water point: one whose door
   * the NucBox holds and whose name OSM spells a word shorter, one whose door
   * it does not hold and whose name is one place, one of neither, and a chain
   * whose door is held. */
  var ddAnswers = {
    '164 Ash Row': [hit('Utopian Bowl, 164, Ash Row, Faketown', 'amenity', 'Utopian Bowl', off(0.012, 0.01))],
    'Utopian Bowl Kitchen': [hit('Utopian Bowl, 164, Ash Row, Faketown', 'amenity', 'Utopian Bowl', off(0.012, 0.01))],
    '12 Pell Lane': [hit('Pell Lane, Faketown', 'highway', 'Pell Lane', off(0.01, 0.012))],
    'Fernbrook Grill': [hit('Fernbrook Grill, Pell Lane, Faketown', 'amenity', 'Fernbrook Grill', off(0.01, 0.01))],
    '88 Quillon Way': [],
    'Tallow Noodle House': [],
    '9 Elm Row': [hit('Bramble Burger, 9, Elm Row, Faketown', 'amenity', 'Bramble Burger', off(-0.03, 0.02))],
    'Bramble Burger': ANSWERS['Bramble Burger'],
  };
  var ddOpts = [];
  var ddBase = new MV.NbxSearch({ gap: 0, fetch: function (u) {
    var q = new URLSearchParams(u.split('?')[1] || '');
    var list = (q.has('q') ? ddAnswers[q.get('q')] : ddAnswers[q.get('street')]) || [];
    return Promise.resolve({ ok: true, status: 200, json: function () {
      return Promise.resolve({ ok: true, cutAt: null, hits: list });
    } });
  } });
  var ddNbx = Object.create(ddBase);
  ddNbx.place = function (t, d, o) { ddOpts.push([t, o && o.store]); return ddBase.place(t, d, o); };
  function ddRow(x) { return card(Object.assign({ app: 'doordash', hasTotal: false, legs: 1 }, x)); }

  eq('[dd door] the door a DoorDash card printed under its store is the one asked',
     P.printedDoor(ddRow({ pickup: 'Utopian Bowl Kitchen', pickupLine: '164 Ash Row, Faketown' })), '164 Ash Row, Faketown');
  eq('[dd door] ...else the door its stores list beside that store',
     P.printedDoor(ddRow({ pickup: 'Utopian Bowl Kitchen',
                           stores: [{ name: 'Tallow Noodle House', door: '88 Quillon Way, Faketown' },
                                    { name: 'Utopian Bowl Kitchen', door: '164 Ash Row, Faketown' }] })),
     '164 Ash Row, Faketown');
  eq('[dd door] ...or the parser\'s two lists side by side',
     P.printedDoor(ddRow({ pickup: 'Utopian Bowl Kitchen', places: ['Utopian Bowl Kitchen'],
                           placeDoors: ['164 Ash Row, Faketown'] })), '164 Ash Row, Faketown');
  eq('[dd door] ...and none for a card that printed no door, nor for a line that is no door',
     [P.printedDoor(ddRow({ pickup: 'Utopian Bowl Kitchen' })),
      P.printedDoor(ddRow({ pickup: 'Utopian Bowl Kitchen', pickupLine: 'Ash Row, Faketown' })),
      P.printedDoor(card({ pickup: 'Tallow Noodle (77 Quillon Way)' }))], [null, null, null]);

  var ddDoor = ddRow({ pickup: 'Utopian Bowl Kitchen', pickupLine: '164 Ash Row, Faketown' });
  var ddWas = await P.placePickup(ddNbx, ddDoor.pickup, ddDoor, false);
  var ddNow = await P.placeRow(ddNbx, ddDoor, false);
  eq('[dd door] by its name alone it was refused: OSM spells it a word shorter, sixty miles round',
     [ddWas.at, ddWas.why], [null, 'noplace']);
  eq('[dd door] by its printed door it is placed, at door level, the door asked',
     [!!ddNow.at, ddNow.level, ddNow.asked, ddNow.kind], [true, 'door', 'door', 'door']);
  eq('[dd door] ...asked with the store\'s name beside it, for the street printed short only after',
     ddOpts[ddOpts.length - 1], ['164 Ash Row, Faketown', 'Utopian Bowl Kitchen']);

  var ddName = await P.placeRow(ddNbx, ddRow({ pickup: 'Fernbrook Grill', pickupLine: '12 Pell Lane, Faketown' }), false);
  eq('[dd door] a door the NucBox does not hold, a name that is one place: placed by the name, as before',
     [!!ddName.at, ddName.level, ddName.asked, ddName.doorWhy], [true, 'name', 'name', 'nodoor']);
  var ddNeither = await P.placeRow(ddNbx, ddRow({ pickup: 'Tallow Noodle House', pickupLine: '88 Quillon Way, Faketown' }), false);
  eq('[dd door] neither: the DOOR\'s refusal is what is counted, in its words',
     [ddNeither.at, ddNeither.why, ddNeither.said, ddNeither.asked],
     [null, 'none', "no such door in the reach's box", 'door']);
  var ddChain = await P.placeRow(ddNbx, ddRow({ pickup: 'Bramble Burger', pickupLine: '9 Elm Row, Faketown' }), false);
  var ddChainWas = await P.placePickup(ddNbx, 'Bramble Burger', ddRow({ pickup: 'Bramble Burger' }), false);
  eq('[dd door] a chain: its name is every branch, its printed door is one place',
     [ddChainWas.at, ddChainWas.why, !!ddChain.at, ddChain.level], [null, 'several', true, 'door']);
  ok('[dd door] ...the branch at that door', ddChain.at && MV.crowMiles(ddChain.at, off(-0.03, 0.02)) < 0.01);
  /* --- a card read with an order in the car (heldEndsOf, afterFor) ---
   *
   * Its miles may start at that order's end (the 29 Oct shift's #6). The
   * report rebuilds the `also` circles the rig gives it from the orders taken
   * and not yet put down when the card was first seen. Invented: an order
   * held from 20:00 to 20:40 ending ~5 mi north of the fix, a card at 20:10
   * whose store is 0.7 mi past that end, its own miles 2.8 (a 3.3 mi disc). */
  var stEnd = off(0.072, 0);                       // ~5 mi north
  var stStore = off(0.072 + 0.01, 0);              // ~0.7 mi past it
  var stAnswers = {
    '410 Pellmore Rd': [hit('410, Pellmore Road, Faketown', 'building', '', stStore)],
    // ...and a door of the same number on a street of the same name, 9 mi
    // the other way: inside neither circle, never pinned.
    '18 Larch Row': [hit('18, Larch Row, Faketown', 'building', '', off(-0.13, 0))],
    '7 Held Way': [hit('7, Held Way, Faketown', 'building', '', stEnd)],
  };
  var stNbx = new MV.NbxSearch({ gap: 0, fetch: function (u) {
    var q = new URLSearchParams(u.split('?')[1] || '');
    var list = (q.has('q') ? stAnswers[q.get('q')] : stAnswers[q.get('street')]) || [];
    var b = (q.get('viewbox') || '').split(',').map(Number);
    if (b.length === 4) {
      list = list.filter(function (h) { return h.lon >= b[0] && h.lon <= b[2] && h.lat <= b[1] && h.lat >= b[3]; });
    }
    return Promise.resolve({ ok: true, status: 200, json: function () {
      return Promise.resolve({ ok: true, cutAt: null, hits: list });
    } });
  } });
  var heldRow = card({ id: 'st-held', at: at(1, 20), firstAt: at(1, 20), dropoff: '7 Held Way, Faketown', miles: 6 });
  var stTaken = [{ id: 'st-held', tookAt: at(1, 20), endedAt: at(1, 20, 40), by: 'gps' },
               { id: 'st-gone', tookAt: at(1, 18), endedAt: at(1, 19), by: 'gps' }];
  var stById = { 'st-held': heldRow };
  // The GPS at the drop for the order put down by the GPS...
  var stGps = {};
  stGps['st-held@' + at(1, 20, 40)] = stEnd;
  var ends = await P.heldEndsOf(stNbx, stTaken, stById, stGps, false, null);
  eq('[stacked] an order put down by the GPS ends where the GPS was at its drop, within the rig\'s one place',
     ends[0].anchor, { lat: stEnd.lat, lon: stEnd.lon, widen: P.AFTER_GPS_WIDEN_MI, from: 'gps' });
  eq('[stacked] ...and one with no position and no dropoff on record gives no circle', ends[1].anchor, null);
  // ...else its dropoff placed at door level (an untimed Drop press is no position).
  var stGps2 = {};
  stGps2['st-held@' + at(1, 20, 40)] = off(0.2, 0.2);
  var ends2 = await P.heldEndsOf(stNbx, [Object.assign({}, stTaken[0], { by: 'drop' })], stById, stGps2, false, null);
  eq('[stacked] an untimed Drop press is no position: the dropoff\'s door is the end, widened by nothing',
     ends2[0].anchor, { lat: stEnd.lat, lon: stEnd.lon, widen: 0, from: 'pin' });
  var stRow = card({ id: 'st-offer', at: at(1, 20, 10), firstAt: at(1, 20, 10), miles: 2.8,
                     pickup: 'Fernbrook Grill (410 Pellmore Rd)' });
  var stAfter = P.afterFor(stRow, ends);
  eq('[stacked] a card first seen while that order was in the car gets its end as a circle',
     stAfter, [{ of: 'st-held', lat: stEnd.lat, lon: stEnd.lon, widen: P.AFTER_GPS_WIDEN_MI, from: 'gps' }]);
  eq('[stacked] ...and none for a card seen before its Took, after its drop, or the order\'s own',
     [P.afterFor(Object.assign({}, stRow, { firstAt: at(1, 19, 50) }), ends).length,
      P.afterFor(Object.assign({}, stRow, { firstAt: at(1, 20, 50) }), ends).length,
      P.afterFor(Object.assign({}, stRow, { id: 'st-held' }), ends).length], [0, 0, 0]);
  var stWas = await P.placeRow(stNbx, stRow, false);
  var stNow = await P.placeRow(stNbx, Object.assign({}, stRow, { after: stAfter }), false);
  eq('[stacked] from the car alone the store was outside the box: no such door in it',
     [stWas.at, stWas.said], [null, "no such door in the reach's box"]);
  eq('[stacked] from the held order\'s end too, the door is placed, at door level',
     [!!stNow.at, stNow.level], [true, 'door']);
  ok('[stacked] ...at the store', stNow.at && MV.crowMiles(stNow.at, stStore) < 0.01);
  var stDecoy = await P.placeRow(stNbx, Object.assign({}, stRow, { pickup: 'Larch Deli (18 Larch Row)',
                                                                    after: stAfter }), false);
  eq('[stacked] a door inside neither circle is still no pin: the circles widen where a door may be, not '
     + 'what a pin needs', stDecoy.at, null);

  var ddUber = await P.placeRow(ddNbx, card({ pickup: 'Fernbrook Grill' }), false);
  eq('[dd door] a row with no printed door is placed exactly as before',
     JSON.stringify(ddUber), JSON.stringify(await P.placePickup(ddNbx, 'Fernbrook Grill', card({ pickup: 'Fernbrook Grill' }), false)));

  eq('the store label drops Uber\'s bracket', P.storeLabel('Tallow Noodle (77 Quillon Way)'), 'Tallow Noodle');
  eq('...and a printed door keeps the line before its comma',
     P.storeLabel('77 Quillon Way, Faketown, ZZ 99999'), '77 Quillon Way');

  /* --- the direct path asks what the relay asks, and keeps the answer --- */

  var realFetch = global.fetch;
  var seen = [];
  global.fetch = function (u) {
    seen.push(u);
    var list = [{ lat: '12.31', lon: '45.61', display_name: 'Fernbrook Grill, 12, Pell Lane',
                  category: 'amenity', name: 'Fernbrook Grill', place_id: 1 }];
    return Promise.resolve({ ok: true, status: 200, json: function () { return Promise.resolve(list); } });
  };
  var cache = { answers: {}, hits: 0, fresh: 0 };
  var f = P.nbxFetch({ cache: cache, server: 'http://nucbox.invalid:8081', nominatim: 'http://nucbox.invalid:8088' });
  var r1 = await (await f('/api/nbx/search?q=Fernbrook%20Grill&viewbox=45.5%2C12.4%2C45.7%2C12.2')).json();
  eq('the direct search is Nominatim\'s jsonv2, ten, bounded', seen[0],
     'http://nucbox.invalid:8088/search?format=jsonv2&limit=10&q=Fernbrook%20Grill&viewbox=45.5%2C12.4%2C45.7%2C12.2&bounded=1');
  eq('...answered in the relay\'s shape', r1.hits[0], { lat: 12.31, lon: 45.61, name: 'Fernbrook Grill, 12, Pell Lane',
                                                        kind: 'amenity', called: 'Fernbrook Grill' });
  await f('/search?q=Fernbrook%20Grill&viewbox=45.5%2C12.4%2C45.7%2C12.2');
  eq('...and asked once: the second comes from the cache', [seen.length, cache.hits, cache.fresh], [1, 1, 1]);
  await f('/api/nbx/cross?a=X&b=Y&box=1');
  eq('a street-index question goes through the relay', seen[1], 'http://nucbox.invalid:8081/api/nbx/cross?a=X&b=Y&box=1');
  // ...and through an NbxSearch, as the command builds it: its default base
  // in front of every question.
  var through = await P.placePickup(new MV.NbxSearch({ gap: 0, fetch: f }), 'Fernbrook Grill', card(), false);
  ok('an NbxSearch over the adapter pins the place', through.at && seen.length === 3);
  global.fetch = function () { return Promise.reject(new Error('ECONNREFUSED')); };
  var down = await f('/search?q=Other&viewbox=1');
  eq('a NucBox that does not answer is "unreachable", and not kept', [down.ok, Object.keys(cache.answers).length], [false, 2]);
  // ...nor a Nominatim answering 503, nor a relay's 502 "unreachable"; each
  // fresh question counted, the ones not answered apart (review, 27 Oct).
  global.fetch = function () {
    return Promise.resolve({ ok: false, status: 503, json: function () { return Promise.resolve({}); } });
  };
  var d503 = await f('/search?q=Third&viewbox=1');
  global.fetch = function () {
    return Promise.resolve({ ok: false, status: 502, json: function () {
      return Promise.resolve({ ok: false, unreachable: true, error: 'down' }); } });
  };
  var d502 = await f('/api/nbx/cross?a=P&b=Q&box=1');
  eq('...nor a Nominatim\'s 503 or a relay\'s 502 "unreachable": asked again next time',
     [d503.status, d502.status, Object.keys(cache.answers).length], [502, 502, 2]);
  eq('...and the fresh questions are counted, the unanswered apart (the cached one not at all)',
     [cache.asked, cache.unreachable], [6, 3]);
  eq('DEGRADED: more than ' + P.DEGRADED_SHARE * 100 + '% and more than ' + P.DEGRADED_MIN
     + ' fresh questions unanswered; either alone is not',
     [P.degraded({ asked: 200, unreachable: 51 }), P.degraded({ asked: 300, unreachable: 51 }),
      P.degraded({ asked: 60, unreachable: 50 }), P.degraded({ answers: {} })],
     [{ asked: 200, unreachable: 51 }, null, null, null]);
  global.fetch = realFetch;
  eq('hitsOf says a full list is cut', P.hitsOf(new Array(10).fill({ lat: 1, lon: 1 })).cutAt, 10);

  /* --- places and cells --- */

  var grouped = P.placesOf([
    { row: 0, label: 'Fernbrook Grill', at: off(0, 0) },
    { row: 1, label: 'Fernbrook grill', at: off(0.001, 0) },
    { row: 2, label: 'Fernbrook Grill', at: off(0.05, 0) },
  ]);
  eq('one store at one spot is one place, its label case aside', grouped.byRow[0], grouped.byRow[1]);
  ok('...and the same store 3 miles off is another', grouped.byRow[2] !== grouped.byRow[0]);
  var c1 = P.cellOf(off(0, 0)), c2 = P.cellOf(off(0.0005, 0.0005));
  eq('two points a few yards apart share a cell', c1.id, c2.id);
  var wide = MV.crowMiles({ lat: c1.lat, lon: c1.w }, { lat: c1.lat, lon: c1.e });
  var tall = MV.crowMiles({ lat: c1.s, lon: c1.lon }, { lat: c1.n, lon: c1.lon });
  ok('a cell is about ' + P.GRID_MI + ' miles a side (' + wide.toFixed(2) + ' x ' + tall.toFixed(2) + ')',
     Math.abs(wide - P.GRID_MI) < 0.05 && Math.abs(tall - P.GRID_MI) < 0.05);

  /* --- the statistics, on rows placed by hand --- */

  // n offers at one place, spread over `days` shift days and the given blocks,
  // rates from `rate(r, block)`.
  var R = rng(7);
  function rowsAt(place, count, opts) {
    var out = [];
    for (var i = 0; i < count; i++) {
      var block = opts.blocks[i % opts.blocks.length];
      var day = 2 + (i % (opts.days || 3));
      var o = card({ id: place + i, at: at(day, block * 3 + 1, i % 60), pickup: place,
                     dropoff: opts.dropoff || null,
                     perHour: Math.round(opts.rate(R, block) * 100) / 100,
                     pay: opts.pay ? opts.pay(R) : 10 });
      o.state = o.perHour >= 25 ? 'go' : 'no';
      o.place = place;
      o.pin = opts.pin || off(0, 0);
      out.push(o);
    }
    return out;
  }
  function byHand(rows) {
    return rows.map(function (o) { return o.pin ? { at: o.pin, why: null, kind: 'name' } : undefined; });
  }
  function noise(r) { return 12 + r() * 12 + (r() < 0.1 ? r() * 30 : 0); }

  // No effect: four places, one distribution.
  var flat = [];
  ['Ash Cafe', 'Birch Deli', 'Cedar Wok', 'Damson Pie'].forEach(function (p, i) {
    flat = flat.concat(rowsAt(p, 60, { blocks: [5, 6, 7], rate: noise, pin: off(0.05 * i, 0) }));
  });
  var rep0 = P.analyse(flat, [], byHand(flat), function () { return null; }, { now: 0 });
  var pl0 = rep0.views.all.place;
  eq('no effect: all four places are ranked', pl0.groups.length, 4);
  ok('no effect: the test does not call it significant (p = ' + pl0.p + ')', pl0.p >= 0.05 && !pl0.significant);
  ok('no effect: no place is coloured', pl0.groups.every(function (g) { return !g.beats; }));
  // ...and over many no-effect worlds, it says "significant" about as often as alpha.
  var falsePos = 0, worlds = 40;
  for (var w = 0; w < worlds; w++) {
    var Rw = rng(1000 + w), rows = [];
    ['Ash Cafe', 'Birch Deli', 'Cedar Wok'].forEach(function (p, i) {
      for (var k = 0; k < 40; k++) {
        var o = card({ id: p + w + '-' + k, at: at(2 + k % 3, 19 + k % 4, k % 60), pickup: p,
                       perHour: 12 + Rw() * 12 });
        o.pin = off(0.05 * i, 0);
        rows.push(o);
      }
    });
    var cw = P.cells(rows, function (o) { return o.pickup; }, { hold: true, shuffles: 200 });
    if (cw.significant && cw.groups.some(function (g) { return g.beats; })) falsePos += 1;
  }
  ok('no effect, ' + worlds + ' worlds: a coloured cell in at most 5 of them (' + falsePos + ')', falsePos <= 5);

  // A strong effect: one place pays $8 more in the same hours.
  var strong = flat.filter(function (o) { return o.place !== 'Ash Cafe'; })
    .concat(rowsAt('Ash Cafe', 60, { blocks: [5, 6, 7], rate: function (r) { return noise(r) + 8; } }));
  var rep1 = P.analyse(strong, [], byHand(strong), function () { return null; }, { now: 0 });
  var pl1 = rep1.views.all.place;
  ok('strong effect: significant (p = ' + pl1.p + ')', pl1.significant);
  var ash = pl1.groups.filter(function (g) { return rep1.places[g.name].label === 'Ash Cafe'; })[0];
  ok('strong effect: the paying place is ranked first', pl1.groups[0] === ash);
  // ...and the others, each against the rest in the same hours, are below:
  // "the rest" holds the paying place. True, and smaller by about a third.
  eq('strong effect: it alone is coloured above the rest',
     pl1.groups.filter(function (g) { return g.clear === 'above'; }).map(function (g) { return rep1.places[g.name].label; }),
     ['Ash Cafe']);
  ok('...and every other place sits nearer zero than it does',
     pl1.groups.every(function (g) { return g === ash || Math.abs(g.score) < ash.score / 2; }));
  ok('...its interval is clear of zero and holds its score', ash.sci[0] > 0 && ash.sci[0] <= ash.score && ash.score <= ash.sci[1]);
  ok('...and its median\'s interval holds the median', ash.ci[0] <= ash.median && ash.median <= ash.ci[1]);
  eq('the score is advice.js\'s own `matched`, recomputed with its intervals',
     pl1.groups.map(function (g) { return g.score; }), pl1.groups.map(function (g) { return g.matched; }));
  eq('the take share is the rig\'s own verdict on the rows',
     ash.take, Math.round(strong.filter(function (o) { return o.place === 'Ash Cafe' && o.state === 'go'; }).length / 60 * 100) / 100);

  // The hour wearing a place's clothes: late night pays more, and one place
  // is mostly seen late. Inside each block the two pay the same.
  function byBlock(r, block) { return (block === 0 ? 24 : 14) + r() * 6; }
  var hourly = rowsAt('Night Owl Bar', 80, { blocks: [0, 0, 0, 5], rate: byBlock, pin: off(0, 0) })
    .concat(rowsAt('Day Lark Cafe', 80, { blocks: [5, 5, 5, 0], rate: byBlock, pin: off(0.05, 0) }))
    .concat(rowsAt('Even Keel Deli', 80, { blocks: [0, 5], rate: byBlock, pin: off(0.1, 0) }));
  var rep2 = P.analyse(hourly, [], byHand(hourly), function () { return null; }, { now: 0 });
  var pl2 = rep2.views.all.place;
  var owl = pl2.groups.filter(function (g) { return rep2.places[g.name].label === 'Night Owl Bar'; })[0];
  var lark = pl2.groups.filter(function (g) { return rep2.places[g.name].label === 'Day Lark Cafe'; })[0];
  ok('the hour: raw medians are far apart (' + owl.median + ' vs ' + lark.median + ')', owl.median - lark.median > 5);
  ok('...and the raw test calls it real (p = ' + pl2.rawP + ')', pl2.rawP < 0.05);
  ok('...but held to the hour the test does not (p = ' + pl2.p + ')', pl2.p >= 0.05 && pl2.held);
  ok('...and the scores are small (' + owl.score + ', ' + lark.score + ')',
     Math.abs(owl.score) < 2.5 && Math.abs(lark.score) < 2.5);
  ok('...so nothing is coloured', pl2.groups.every(function (g) { return !g.beats; }));
  var blk = rep2.views[0].place;
  eq('a picked block holds nothing still', blk.held, false);
  ok('...and is filtered to its own hours', rep2.views[0].offers === hourly.filter(function (o) { return A.blockOf(o.at) === 0; }).length);

  // The floor: 29 offers is too few, 30 on one shift day is too few, 30 on two ranks.
  var floorRows = rowsAt('Twenty Nine', 29, { blocks: [5], rate: noise, pin: off(0.2, 0) })
    .concat(rowsAt('Thirty One Day', 30, { blocks: [5], rate: noise, days: 1, pin: off(0.25, 0) }))
    .concat(rowsAt('Thirty Two Days', 30, { blocks: [5], rate: noise, days: 2, pin: off(0.3, 0) }))
    .concat(rowsAt('Forty Two Days', 40, { blocks: [5], rate: noise, days: 2, pin: off(0.35, 0) }));
  var rep3 = P.analyse(floorRows, [], byHand(floorRows), function () { return null; }, { now: 0 });
  var pl3 = rep3.views.all.place;
  eq('the floor is ' + P.MIN_N + ' offers on two shift days',
     pl3.groups.map(function (g) { return rep3.places[g.name].label; }).sort(), ['Forty Two Days', 'Thirty Two Days']);
  eq('...and the rest are listed as too few, with their n',
     pl3.thin.map(function (t) { return [rep3.places[t.name].label, t.n, t.outings]; }),
     [['Thirty One Day', 30, 1], ['Twenty Nine', 29, 3]]);
  var html3 = P.html(rep3);
  ok('...and the page names them as too few', /Too few to rank/.test(html3));

  /* --- coverage: what was placed, and what the rest paid --- */

  var cov = [];
  for (var c = 0; c < 20; c++) {
    cov.push(card({ id: 'p' + c, at: at(2 + c % 2, 20, c), pickup: 'Fernbrook Grill', perHour: 20, pay: 12 }));
    cov.push(card({ id: 'u' + c, at: at(2 + c % 2, 21, c), pickup: 'Bramble Burger', perHour: 15, pay: 9 }));
  }
  cov.push(card({ id: 'np', at: at(2, 22), pickup: null }));
  var covPlaced = cov.map(function (o) {
    if (!o.pickup) return undefined;
    return o.pickup === 'Fernbrook Grill' ? { at: off(0, 0), why: null, kind: 'name' }
      : { at: null, why: 'several', kind: 'name' };
  });
  var rep4 = P.analyse(cov, [], covPlaced, function () { return null; }, { now: 0 });
  var cv = rep4.coverage;
  eq('coverage counts placed and unplaced pickups', [cv.all.placed.n, cv.all.unplaced.n, cv.noPickup], [20, 20, 1]);
  eq('...the gap in $/hr and in pay', [cv.all.gapPerHour, cv.all.gapPay], [5, 3]);
  ok('...tested (p = ' + cv.all.p + ')', cv.all.p < 0.05);
  eq('...why the unplaced were not placed', cv.why, [{ why: 'several places answer (a chain, or branches)', n: 20 }]);
  eq('...and shift day by shift day', cv.days.map(function (d) { return [d.day, d.placed.n, d.unplaced.n, d.gapPerHour]; }),
     [['2026-03-02', 10, 10, 5], ['2026-03-03', 10, 10, 5]]);
  ok('the banner says how many could not be placed and what they paid',
     /50\.0% of pickups could not be placed/.test(P.html(rep4)) && /\$15\.00\/hr against \$20\.00\/hr/.test(P.html(rep4)));
  ok('the summary says it too', /unplaced, several places answer[^\n]*: 20/.test(P.summary(rep4)));

  /* --- where trips leave you --- */

  var T = at(3, 19, 0);
  function o2(id, mins, state, ph) {
    return card({ id: id, at: T + mins * 60000, state: state, perHour: ph || 20, pay: 11 });
  }
  var line = P.timelineOf([o2('a', -5, 'go'), o2('b', 2, 'no'), o2('c', 7, 'go', 31), o2('d', 9, 'go')]);
  eq('the next take after a drop is the first go after it', P.nextTake(line, T),
     { censored: false, wait: 7, perHour: 31, pay: 11 });
  eq('a silence longer than the rig\'s break ends the wait unmeasured',
     P.nextTake(P.timelineOf([o2('b', 2, 'no'), o2('c', 2 + P.NEXT_GAP_MIN + 1, 'go')]), T), { censored: true });
  eq('...as does the first offer coming that late', P.nextTake(P.timelineOf([o2('c', P.NEXT_GAP_MIN + 1, 'go')]), T),
     { censored: true });
  eq('...and no offer at all', P.nextTake([], T), { censored: true });
  var suspectGo = card({ id: 's', at: T + 60000, state: 'go', suspect: true });
  eq('a go the rig does not stand behind is not a take', P.nextTake(P.timelineOf([suspectGo, o2('c', 4, 'go')]), T).wait, 4);

  // Trips: twelve ending in Faketown (the GPS at each drop), three in
  // Otherville; one replaced, which measures nothing.
  var DOOR = '742 Ombre Avenue, Faketown';
  var tripsRows = [], taken = [];
  for (var k = 0; k < 15; k++) {
    var tAt = at(2 + k % 3, 19, 0) + k * 3600000 / 4;
    var town = k < 12 ? 'Faketown' : 'Otherville';
    var tr = card({ id: 't' + k, at: tAt - 1800000, state: 'go', pickup: 'Fernbrook Grill',
                    dropoff: '742 Ombre Avenue, ' + town });
    tripsRows.push(tr);
    tripsRows.push(card({ id: 'n' + k, at: tAt + (3 + k % 5) * 60000, state: 'go', perHour: 26 }));
    taken.push({ id: 't' + k, tookAt: tAt - 1800000, endedAt: tAt, by: k === 14 ? 'replaced' : 'gps' });
  }
  var dropFix = off(0.03317, 0.03291);
  var rep5 = P.analyse(tripsRows, taken, [], function (t) {
    return { at: t.id === 't13' ? off(0.4123, 0.4123) : dropFix, how: 'gps' };
  }, { now: 0 });
  var dt = rep5.views.all.dropTown;
  eq('trips put down at the door are counted, a replaced one not', rep5.trips.n, 14);
  eq('the town table ranks the town over its floor', dt.groups.map(function (g) { return [g.name, g.trips, g.n]; }),
     [['Faketown', 12, 12]]);
  eq('...with its median wait', dt.groups[0].median, 4.5);
  eq('...and the town under the floor is listed with its n', dt.thin.map(function (t) { return [t.name, t.n]; }),
     [['Otherville', 2]]);
  var dg = rep5.views.all.dropGrid;
  eq('the grid table ranks the one cell over its floor', dg.groups.length, 1);
  eq('...and a cell under the floor is not named, only counted', [dg.thin, dg.thinCount, dg.thinTrips], [[], 1, 1]);
  eq('the next take\'s pay and rate are on the row', [dt.groups[0].nextPerHour, dt.groups[0].nextPay], [26, 10]);

  /* --- the page, and what it must not hold --- */

  var page = P.html(rep5);
  ok('the page builds, with its banner', /Offered, not earned/.test(page)
     && /ranks only places near where you already wait/.test(page));
  ok('...Leaflet pinned at map.html\'s version', /unpkg\.com\/leaflet@1\.9\.4\/dist\/leaflet\.js/.test(page));
  // ...and by its digests, map-view.js's own (needLeaflet's): loaded bare, a
  // CDN serving anything else ran its script in a page holding the record.
  var MVd = require('../map-view.js').LEAFLET_SRI;
  eq('...its stylesheet and script carry map-view.js\'s digests, as CORS fetches',
     [(page.match(/<link rel="stylesheet" href="https:\/\/unpkg\.com\/leaflet[^>]*>/) || [''])[0],
      (page.match(/<script src="https:\/\/unpkg\.com\/leaflet[^>]*>/) || [''])[0]],
     ['<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" integrity="'
        + MVd['https://unpkg.com/leaflet@1.9.4/dist/leaflet.css'] + '" crossorigin="anonymous">',
      '<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" integrity="'
        + MVd['https://unpkg.com/leaflet@1.9.4/dist/leaflet.js'] + '" crossorigin="anonymous">']);
  ok('...which are sha256 digests, not empty', /^sha256-[A-Za-z0-9+\/]{43}=$/.test(MVd['https://unpkg.com/leaflet@1.9.4/dist/leaflet.css'])
     && /^sha256-[A-Za-z0-9+\/]{43}=$/.test(MVd['https://unpkg.com/leaflet@1.9.4/dist/leaflet.js']));
  ok('...OSM\'s tiles, as map.html draws them', /tile\.openstreetmap\.org\/\{z\}\/\{x\}\/\{y\}\.png/.test(page));
  ok('...and the hour filter', /id="when"/.test(page));
  ok('no dropoff text is on the page', page.indexOf('Ombre') < 0 && page.indexOf('742') < 0);
  ok('no drop position is on the page', page.indexOf(String(dropFix.lat).slice(0, 7)) < 0 && page.indexOf('12.712') < 0);
  var embedded = JSON.parse(page.split('<script type="application/json" id="data">')[1].split('</script>')[0]);
  ok('the embedded data parses', embedded.views && embedded.views.all);
  ok('...and holds no field named dropoff anywhere', !/"dropoff"/.test(JSON.stringify(embedded)));
  ok('...and no list of trips, only their counts', typeof embedded.trips.n === 'number' && !Array.isArray(embedded.trips));
  var csvs = P.dropCsv(rep5, 'dropTown') + P.dropCsv(rep5, 'dropGrid') + P.csvOf(rep5, 'place')
           + P.coverageCsv(rep5);
  ok('no dropoff text or drop position in the CSVs', csvs.indexOf('Ombre') < 0 && csvs.indexOf(String(dropFix.lat).slice(0, 7)) < 0);
  ok('the drop cell is named by its 2-mile cell, not a door', /cell near/.test(P.dropCsv(rep5, 'dropGrid')));
  // Card text in a cell is defused as the offers page's CSVs defuse it
  // (trends.js safeCell): a pickup opening = @ - + went out raw and ran as a
  // formula in Excel. A figure keeps its sign, and a \r is quoted.
  var CSVM = require('../tools/report/csv.js');
  eq('[csv] a pickup a spreadsheet would run is led with an apostrophe; a figure keeps its sign',
     ['=HYPERLINK("x")', '@Home Kitchen', '-', '+ 1 order', '\tTab Inn', -3.5, '-3.50', 'Utopian Bowl', 'Ash\rRow']
       .map(CSVM.csvCell),
     ['"\'=HYPERLINK(""x"")"', "'@Home Kitchen", "'-", "'+ 1 order", "'\tTab Inn", '-3.5', '-3.50', 'Utopian Bowl',
      '"Ash\rRow"']);
  ok('[csv] ...and the BOM put on each file is the offers page\'s', CSVM.BOM === '﻿');
  // The page's range is in driver days, as every tab counts: 9:30pm on the
  // 5th and 2am on the 7th (EST, before the change) were 2026-03-06 to
  // 2026-03-07 in UTC, a day past the shifts they were.
  var spanPage = P.html(Object.assign({}, rep5, { span: [at(5, 21, 30), at(7, 2, 0)] }));
  ok('[span] the page\'s date range is the 4am driver day at both ends, not the UTC date',
     spanPage.indexOf('2026-03-05 to 2026-03-06') >= 0 && spanPage.indexOf('2026-03-07') < 0);
  ok('the page\'s script parses', (function () {
    var js = page.split('<script>\n')[1].split('\n</script>')[0];
    try { new Function(js); return true; } catch (e) { console.log(e); return false; }
  }()));
  ok('the page is not coloured by any band: no rank colour or ramp',
     page.indexOf('rankColour') < 0 && page.indexOf('#17c964') < 0);
  eq('the dropoff test uses its own floor', dt.floor, P.DROP_MIN_N);

  /* --- the GPS log, read by tools/shift_report.py through rpi/gps.py's gate --- */

  var logDir = fs.mkdtempSync(path.join(os.tmpdir(), 'places-gps-'));
  var lines = [], here = off(0.0123, 0.0456);
  function tpv(t, lat, lon, eph) {
    var iso = new Date(t * 1000).toISOString().replace(/\.\d+Z$/, '.000Z');
    return (t.toFixed(6)) + ': ' + JSON.stringify({ class: 'TPV', device: '/dev/ttyACM0', mode: 3, time: iso,
                                                  lat: lat, lon: lon, eph: eph, speed: 0 });
  }
  var t0 = at(3, 19, 0) / 1000;
  for (var sec = 0; sec < 300; sec++) lines.push(tpv(t0 + sec, here.lat + (sec % 2 ? 1e-5 : -1e-5), here.lon, 8));
  // Half an hour on, one fix the gate refuses (eph 80 m, over FIX_ERR_MAX).
  lines.push(tpv(t0 + 1800, here.lat + 0.1, here.lon, 80));
  fs.writeFileSync(path.join(logDir, '2026-03-03_1900.jsonl'), lines.join('\n') + '\n');
  var g = P.gpsAt(logDir, [at(3, 19, 2), at(3, 19, 30), at(3, 19, 10)]);
  ok('the car at a drop is the usable fix nearest it', g.at[0] && Math.abs(g.at[0][0] - here.lat) < 1e-4
     && Math.abs(g.at[0][1] - here.lon) < 1e-6);
  eq('...a moment with only a refused fix near it has none', g.at[1], null);
  eq('...nor one more than shift_report\'s NEAR_S from any fix', g.at[2], null);
  ok('...and the gate passed the good fixes', g.passed >= 290 && g.files === 1);
  eq('no log directory is no positions', P.gpsAt(path.join(logDir, 'none'), [at(3, 19, 2)]).at, [null]);

  /* --- the second pass: takes, real time, waits, strand, apps, $/mi --- */

  // Forty offers at Fernbrook Grill over four shift days, pay $10 for 30 card
  // minutes and 5 card miles; fourteen taken: twelve put down by the GPS 40
  // minutes after the Took, two by a Drop press 20 minutes after. Twenty at
  // Quince Tea, never taken, $8 for 2 miles. Each GPS trip is followed five
  // minutes after its drop by an offer the rig said take.
  var FERN = off(0, 0), QUINCE = off(0.05, 0);
  var mRows = [], mTaken = [];
  for (var q = 0; q < 40; q++) {
    var qAt = at(2 + q % 4, 18 + Math.floor(q / 4) % 3, (q * 7) % 60);
    var row = card({ id: 'f' + q, at: qAt, pickup: 'Fernbrook Grill', pay: 10, minutes: 30, miles: 5,
                     perHour: 18, app: q % 2 ? 'doordash' : 'uber',
                     dropoff: q < 14 ? '742 Ombre Avenue, ' + (q < 10 ? 'Faketown' : 'Otherville') : null });
    row.pin = FERN;
    mRows.push(row);
    if (q < 14) {
      var by = q < 12 ? 'gps' : 'drop';
      var ends = qAt + (by === 'gps' ? 40 : 20) * 60000;
      mTaken.push({ id: row.id, app: row.app, pay: 10, minutes: 30, miles: 5, tookAt: qAt, endedAt: ends, by: by });
      var nx = card({ id: 'go' + q, at: ends + 5 * 60000, state: 'go', perHour: 30, pickup: null });
      mRows.push(nx);
    }
  }
  for (q = 0; q < 20; q++) {
    var qr = card({ id: 'q' + q, at: at(2 + q % 3, 19, q), pickup: 'Quince Tea', pay: 8, miles: 2, perHour: 16,
                    text: q < 5 ? 'Uber Eats $8.00 incl. expected tip 20 min (2.0 mi) total' : null });
    qr.pin = QUINCE;
    mRows.push(qr);
  }
  var mWaits = [{ name: 'Fernbrook Grill', n: 4, medianMin: 6.5, worstMin: 16.8, stops: 3 },
                { name: 'Quince Tea', n: 2, medianMin: 3 }, { name: 'Quince Tea', n: 3, medianMin: 9 }];
  var otherFix = off(0.4123, 0.4123);
  var rep6 = P.analyse(mRows, mTaken, byHand(mRows), function (t, o) {
    return { at: /Otherville/.test(o.dropoff || '') ? otherFix : dropFix, how: 'gps' };
  }, { now: 0, waits: mWaits });
  var more = rep6.views.all.more;
  function rowOf(t, name) { return t.rows.filter(function (r) { return r.name === name; })[0]; }
  var fern = rowOf(more.takesPlace, 'Fernbrook Grill');
  eq('takes: offered and taken per place, off takenRuns\' ids', [fern.offered, fern.taken, fern.take], [40, 14, 0.35]);
  ok('...with a Wilson interval round the rate (' + fern.takeCi + ')', fern.takeCi[0] < 0.35 && fern.takeCi[1] > 0.35);
  eq('...and only the put-downs at the door are timed (gps/screen, not a Drop press)', fern.timed, 12);
  eq('real $/hr is pay over Took-to-put-down', fern.realPerHour, 15);
  eq('card vs real: real minutes less card minutes, and their ratio', [fern.cardVsReal, fern.ratio], [10, 1.33]);
  ok('...with an interval at ' + P.DESC_MIN_N + ' timed trips or more', fern.realCi && fern.cardVsRealCi);
  eq('a place never taken is listed with its offers and no take', [rowOf(more.takesPlace, 'Quince Tea').taken,
     rowOf(more.takesPlace, 'Quince Tea').realPerHour], [0, null]);
  eq('realOf: a Drop press measures nothing', P.realOf({ by: 'drop', tookAt: 0, endedAt: 60000, pay: 5 }), null);
  eq('...nor a put-down before its Took', P.realOf({ by: 'gps', tookAt: 5, endedAt: 5, pay: 5 }), null);
  var few = P.takesTable(mRows.slice(0, 8), P.runsOf(mTaken.slice(0, 2)), function (o) { return o.pickup; },
                         function (k) { return k; }, 'place');
  eq('under ' + P.REAL_MED_N + ' timed trips the medians are not printed, only the n',
     [few.rows[0].timed, few.rows[0].realPerHour, few.rows[0].realCi], [2, null, null]);

  // Restaurant waits, joined by name only where it cannot be a guess.
  var wt = more.waits;
  eq('waits: one store of the name, one place of it here: joined', [rowOf(wt, 'Fernbrook Grill').wait,
     rowOf(wt, 'Fernbrook Grill').waitN], [6.5, 4]);
  // ...and the worst of them, and how many the rig found from the stop
  // pattern (server.js storeWaitsOut since the 7 Nov shift); none said for a
  // rig that sends neither.
  eq('waits: the worst wait and the stop pattern\'s count beside the median, as the rig sends them',
     [rowOf(wt, 'Fernbrook Grill').waitWorst, rowOf(wt, 'Fernbrook Grill').waitStops], [16.8, 3]);
  ok('...as columns of the Store waits tab', wt.cols.some(function (c) { return c.k === 'waitWorst'; })
     && wt.cols.some(function (c) { return c.k === 'waitStops' && /stop pattern/.test(c.h); }));
  eq('...and the Restaurants tab says the worst after the median',
     (rep6.views.all.rest.groups.concat(rep6.views.all.rest.thin).filter(function (g) {
       return g.label === 'Fernbrook Grill';
     })[0] || {}).waitWorst, 16.8);
  eq('...two stores of a name on record: not joined, and says why', [rowOf(wt, 'Quince Tea').wait,
     rowOf(wt, 'Quince Tea').why], [null, 'several stores of this name on record']);
  var chainRows = [];
  for (q = 0; q < 12; q++) {
    var cr = card({ id: 'mc' + q, at: at(2 + q % 2, 19, q), pickup: 'McDonald\'s' });
    cr.pin = off(0.1, 0);
    chainRows.push(cr);
  }
  var repC = P.analyse(chainRows, [], byHand(chainRows), function () { return null; },
                       { now: 0, waits: [{ name: 'McDonalds', n: 5, medianMin: 4 }] });
  eq('...a chain\'s name is never joined (which branch is a guess)', rowOf(repC.views.all.more.waits, 'McDonald\'s').why,
     'a chain: which branch, a guess');

  // Strand risk per store.
  var st6 = rowOf(more.strand, 'Fernbrook Grill');
  eq('strand: median card miles and the trips taken there', [st6.miles, st6.trips], [5, 14]);
  eq('...where they ended, by town, counts only', st6.towns, 'Faketown 10 · Otherville 4');
  ok('...the cell the floor names, named by its cell; the thin one counted, not named (' + st6.cells + ')',
     /^cell near [\d.]+, [\d.]+ 10 · cells too thin to name 4$/.test(st6.cells));
  eq('...its own measured wait after, and the wait its towns predict', [st6.ownWait, st6.expectWait, st6.covered],
     [5, 5, 10]);

  // Uber against DoorDash.
  var ap = rowOf(more.appsPlace, 'Fernbrook Grill');
  eq('apps: each app\'s n, $/hr, $/mi and take share', [ap.uberN, ap.doordashN, ap.uberPerHour, ap.uberPpm, ap.uberTake,
     ap.doordashTake], [20, 20, 18, 2, 0.35, 0.35]);
  eq('...an app read off the row\'s text where the row has none', P.appOf({ text: 'DoorDash $7.50 Guaranteed (incl. tips) 4.2 mi 30 min Deliver by 8:15 PM Accept' }),
     'doordash');
  eq('...and none where neither says', P.appOf({}), null);
  eq('...the first row is every area together', more.appsPlace.rows[0].name, 'every place');

  // $/mi: the offers page's payPerMile, a column and its own view.
  eq('$/mi is pay over card miles', P.payPerMile({ pay: 10, miles: 4 }), 2.5);
  eq('...null under a tenth of a mile, or without both', [P.payPerMile({ pay: 10, miles: 0.05 }), P.payPerMile({ pay: 10 })],
     [null, null]);
  var pp = rowOf(more.ppmPlace, 'Fernbrook Grill');
  eq('...per place with its interval', [pp.n, pp.ppm, pp.ppmCi], [40, 2, [2, 2]]);
  eq('...and Quince Tea at $4/mi sorts first', more.ppmPlace.rows[0].name, 'Quince Tea');
  var rankedFern = rep6.views.all.place.groups.filter(function (g) { return rep6.places[g.name].label === 'Fernbrook Grill'; })[0];
  eq('...and the ranked table carries it as a column', [rankedFern.ppm, rankedFern.ppmN], [2, 40]);
  var page6 = P.html(rep6);
  ok('...said on the page to be for reading, not an accept rule', /\$\/mi is shown for reading, not as an accept rule/.test(page6));

  // The page and its CSVs hold no dropoff. The page's "made" was the clock
  // while now: 0 read as no time given, and one run in about ninety its
  // milliseconds held "742" and failed this check with no dropoff anywhere:
  // left out still, though now: 0 is the epoch now.
  eq('now: 0 is a time given, not the clock', rep6.made, 0);
  var page6Held = page6.replace(/"made":\d+/g, '"made":0');
  ok('the second pass\'s page holds no dropoff text', page6Held.indexOf('Ombre') < 0 && page6Held.indexOf('742') < 0);
  ok('...nor a drop position', page6.indexOf(String(dropFix.lat).slice(0, 7)) < 0 && page6.indexOf('12.712') < 0);
  var csv6 = Object.keys(P.MORE_CSVS).map(function (k) {
    return P.tableCsv(rep6, P.MORE_CSVS[k][0], P.MORE_CSVS[k][1]);
  }).join('');
  ok('...nor do its CSVs', csv6.indexOf('Ombre') < 0 && csv6.indexOf(String(dropFix.lat).slice(0, 7)) < 0
     && csv6.indexOf('12.712') < 0);
  ok('...and no trip list is embedded', !/"offer"/.test(page6.split('id="data">')[1]));
  ok('every new tab is on the page', ['takes', 'apps', 'ppm', 'waits', 'strand', 'busy', 'stack', 'quiet', 'trend']
     .every(function (t) { return page6.indexOf('data-tab="' + t + '"') >= 0; }));
  ok('...and the page\'s script still parses', (function () {
    try { new Function(page6.split('<script>\n')[1].split('\n</script>')[0]); return true; } catch (e) { return false; }
  }()));
  ok('a CSV splits an interval into two columns', /takeCi_lo,takeCi_hi/.test(P.tableCsv(rep6, P.MORE_CSVS['takes_places.csv'][0], true)));

  /* --- add-on and stacking chance --- */

  // scan_pi's own patterns, held equal to the copies here.
  var scanPi = fs.readFileSync(path.join(__dirname, '..', 'rpi', 'scan_pi.py'), 'utf8');
  [['EARLY_LOOK', P.EARLY_LOOK], ['MULTI_ORDER', P.MULTI_ORDER], ['MANY_DROPOFFS', P.MANY_DROPOFFS]].forEach(function (p) {
    var m = new RegExp('^' + p[0] + " = re\\.compile\\(r'(.*)', re\\.I\\)$", 'm').exec(scanPi);
    eq('the ' + p[0] + ' pattern is scan_pi\'s', m && m[1], p[1].source);
  });
  var sRows = [];
  for (q = 0; q < 20; q++) {
    var sr = card({ id: 's' + q, at: at(2 + q % 2, 20, q), pickup: 'Stack Shop',
                    text: q < 9 ? (q < 5 ? 'plain' : 'Pickup (2 orders) Stack Shop') : q === 9 ? 'Early look $8' : 'plain' });
    if (q < 5) sr.addon = true;
    if (q === 10) sr.manyDropoffs = true;
    if (q === 11) { sr.multiOrder = false; sr.text = 'Pickup (2 orders)'; }
    sr.pin = off(0.2, 0);
    sRows.push(sr);
  }
  var bare = card({ id: 'bare' });
  delete bare.text;
  eq('a row with neither field nor text is unread, not "no"', P.flagsOf(bare).multiOrder, null);
  var repS = P.analyse(sRows, [], byHand(sRows), function () { return null; }, { now: 0 });
  var sk = rowOf(repS.views.all.more.stack, 'Stack Shop');
  eq('stacking: add-on, more than one order, more than one dropoff, early look, any',
     [sk.n, sk.addon, sk.multiOrder, sk.manyDropoffs, sk.earlyLook, sk.any], [20, 0.25, 0.2, 0.05, 0.05, 0.55]);
  ok('...a row\'s own field wins over its text', P.flagsOf(sRows[11]).multiOrder === false);

  /* --- gone quiet, and the trend by week --- */

  function day(d, h, mm) { return new Date(2026, 2, d, h, mm || 0).getTime(); }   // March; d > 31 runs into April
  var qRows = [];
  for (var d = 1; d <= 41; d++) {
    [19, 20].forEach(function (h, j) {
      var t0 = day(d, h, 10 * j);
      var s1 = card({ id: 'st' + d + h, at: t0, pickup: 'Steady Spot', perHour: 20 });
      s1.pin = off(0, 0.1);
      qRows.push(s1);
      if (d <= 25) {
        var s2 = card({ id: 'oh' + d + h, at: t0 + 60000, pickup: 'Old Haunt', perHour: 20 });
        s2.pin = off(0, 0.2);
        qRows.push(s2);
      }
      var s3 = card({ id: 'fs' + d + h, at: t0 + 120000, pickup: 'Falling Star', perHour: d <= 26 ? 30 : 12 });
      s3.pin = off(0, 0.3);
      qRows.push(s3);
    });
  }
  var repQ = P.analyse(qRows, [], byHand(qRows), function () { return null; }, { now: 0 });
  var qp = repQ.quiet.place;
  var oh = rowOf(qp, 'Old Haunt'), sts = rowOf(qp, 'Steady Spot'), fsr = rowOf(qp, 'Falling Star');
  eq('gone quiet: split ' + P.QUIET_DAYS + ' days before the record\'s newest offer', qp.cut, '2026-03-27');
  eq('...a place that stopped sending: its last day, and flagged fewer offers', [oh.last, oh.recent, oh.flag],
     ['2026-03-25', 0, 'fewer offers']);
  ok('...on a Poisson p (' + oh.countP + ') against what its rate per shift day predicts (' + oh.expected + ')',
     oh.countP < 0.05 && oh.expected > 20);
  eq('...a place that kept its rate is not flagged', sts.flag, '');
  eq('...a place whose hour-held score fell is flagged lower score', fsr.flag, 'lower score');
  ok('...its two sides\' scores say so (' + fsr.scoreBefore + ' then ' + fsr.scoreRecent + ')',
     fsr.scoreBefore > 0 && fsr.scoreRecent < 0 && fsr.scoreP < 0.05);
  var thinQ = P.quietTable(qRows.filter(function (o) { return o.pickup === 'Old Haunt' && o.at < day(10, 0); })
    .concat(qRows.filter(function (o) { return o.pickup === 'Steady Spot'; })), function (o) { return o.pickup; },
    function (k) { return k; }, {}, 'place');
  eq('...and too few offers before is never flagged, whatever the silence', [rowOf(thinQ, 'Old Haunt').countP,
     rowOf(thinQ, 'Old Haunt').flag], [null, '']);
  // The second review: exp(-lam) is 0 over lam ~745, and the plain sum read
  // every busy area's count as impossible. Tables: P(X<=2; 3) = 0.42319;
  // P(X<=800; 800) = 0.5094 and P(X<=1138; 1141.96) = 0.4612 (each term
  // from lgamma, summed in Python: a second way to the same figures).
  eq('poissonLE: a small count by the table, and counts of hundreds do not underflow',
     [P.poissonLE(2, 3), P.poissonLE(800, 800), P.poissonLE(1138, 1141.96), P.poissonLE(-1, 4), P.poissonLE(3, 0)]
       .map(function (v) { return Math.round(v * 1e4) / 1e4; }),
     [0.4232, 0.5094, 0.4612, 0, 1]);
  var busyQ = [];
  for (var bq = 1; bq <= 41; bq++) {
    for (var bm = 0; bm < 60; bm++) busyQ.push(card({ id: 'bq' + bq + '-' + bm, at: day(bq, 18, 0) + bm * 120000, town: 'Brimhaven' }));
  }
  // One late card, so the cut falls after the 27th's evening and no day is on both sides.
  busyQ.push(card({ id: 'bq-late', at: day(41, 23, 0), town: 'Brimhaven' }));
  var busyRow = rowOf(P.quietTable(busyQ, function (o) { return o.town; }, function (k) { return k; }, {}, 'town'), 'Brimhaven');
  eq('...so a town sending its 60 a day all along is not gone quiet (expected ' + busyRow.expected + ', got '
     + busyRow.recent + ', p ' + busyRow.countP + ')', [busyRow.flag, busyRow.countP > 0.4], ['', true]);
  // The second review: Math.max.apply over every offer passes them all as
  // arguments, and past ~125,000 the stack overflows; the span, Gone quiet
  // and --gps each took one. 130,000 cards in one town, a record that size.
  var hugeQ = [];
  for (var hq = 0; hq < 130000; hq++) hugeQ.push(card({ id: 'hq' + hq, at: day(1 + Math.floor(hq / 3200), 18) + (hq % 3200) * 1000, town: 'Brimhaven' }));
  var hugeRow = null, hugeErr = null;
  try { hugeRow = rowOf(P.quietTable(hugeQ, function (o) { return o.town; }, function (k) { return k; }, {}, 'town'), 'Brimhaven'); }
  catch (e) { hugeErr = e.message; }
  eq('...and 130,000 offers do not overflow the stack (' + (hugeErr || 'read') + ')', [hugeErr, hugeRow && hugeRow.last,
     hugeRow && hugeRow.before + hugeRow.recent], [null, '2026-04-10', 130000]);
  var spread = []; for (var sp = 0; sp < 200000; sp++) spread.push((sp * 7919) % 200003);
  eq('...minOf and maxOf, the loop that replaces Math.min/max.apply: 200,000 values, none, and a NaN as Math gives',
     [P.minOf(spread), P.maxOf(spread), P.minOf([]), P.maxOf([]), isNaN(P.minOf([3, NaN, 1])), isNaN(P.maxOf([NaN, 3]))],
     [0, 200002, Infinity, -Infinity, true, true]);

  eq('ISO weeks: 1 Jan 2026 is in its first', P.isoWeek('2026-01-01'), '2026-W01');
  eq('...and 1 Jan 2027 in 2026\'s fifty-third', P.isoWeek('2027-01-01'), '2026-W53');
  var tr = rowOf(repQ.trend.place, 'Falling Star');
  ok('trend: every week shown holds ' + P.DESC_MIN_N + ' or more', tr.spark.every(function (w) { return w.n >= P.DESC_MIN_N; }));
  ok('...the lone Sunday that opens the record is not shown', tr.spark[0].w === '2026-W10' && tr.spark.length === 6);
  ok('...the score is up then down (' + tr.first + ', ' + tr.last + ')', tr.first > 0 && tr.last < 0);
  var pageQ = P.html(repQ);
  var embQ = JSON.parse(pageQ.split('<script type="application/json" id="data">')[1].split('</script>')[0]);
  ok('...and the page carries its weeks for the line it draws', rowOf(embQ.trend.place, 'Falling Star').spark.length === 6
     && /class="spark"/.test(pageQ));
  ok('the trend CSV has a line per week', P.tableCsv(repQ, P.MORE_CSVS['trend_places.csv'][0], false)
     .split('\n').filter(function (l) { return /^Falling Star,/.test(l); }).length === 6);

  /* --- how busy each area is: spells parked, no order in the car --- */

  function fixesAt(t0s, secs, pt, step, wobble) {
    var out = [];
    for (var k2 = 0; k2 <= secs; k2 += step) out.push([t0s + k2, pt.lat + (k2 % 20 ? wobble : -wobble), pt.lon]);
    return out;
  }
  var sp0 = at(3, 18, 0) / 1000;
  var parked = fixesAt(sp0, 1200, off(0.01, 0.01), 10, 0.0002);    // 20 min, wandering ~22 m
  eq('a car parked 20 minutes is one spell', P.spellsOf(parked, []).map(function (x) { return (x.to - x.from) / 60000; }), [20]);
  eq('...an order in the car cuts its time out (5 + 8 minutes left)', P.spellsOf(parked, [[(sp0 + 300) * 1000, (sp0 + 720) * 1000]])
     .map(function (x) { return (x.to - x.from) / 60000; }), [5, 8]);
  eq('...and a piece shorter than ' + P.SPELL_MIN_S / 60 + ' minutes is no spell',
     P.spellsOf(parked, [[(sp0 + 60) * 1000, (sp0 + 1140) * 1000]]), []);
  var driving = [];
  for (var k3 = 0; k3 < 120; k3++) driving.push([sp0 + k3 * 10, BASE.lat + k3 * 0.0005, BASE.lon]);   // ~55 m a fix
  eq('a car moving is never parked', P.spellsOf(driving, []), []);
  var gapped = fixesAt(sp0, 150, off(0.01, 0.01), 10, 0).concat(fixesAt(sp0 + 150 + P.SPELL_GAP_S + 10, 150, off(0.01, 0.01), 10, 0));
  eq('a gap with no fix (the rig off) ends a spell', P.spellsOf(gapped, []), []);
  var drift = fixesAt(sp0, 600, off(0.01, 0.01), 10, 0).concat([[sp0 + 610, BASE.lat + 0.01 + 0.002, BASE.lon + 0.01]])
    .concat(fixesAt(sp0 + 620, 300, { lat: BASE.lat + 0.012, lon: BASE.lon + 0.01 }, 10, 0));
  eq('...and moving more than ' + P.SPELL_M + ' m starts another', P.spellsOf(drift, []).length, 2);
  eq('held time is every taken run, Took to put-down', P.heldOf([{ tookAt: 1, endedAt: 9, by: 'replaced' }, { tookAt: 5 }]),
     [[1, 9]]);

  // Ten spells at one cell on five shift days, 6-9pm, half an hour each,
  // three offers counted in each and the first take 12 minutes in; one spell
  // at another cell, under the floor.
  var bRows = [], bSpells = [];
  for (var b2 = 0; b2 < 10; b2++) {
    var from = at(2 + b2 % 5, 18 + Math.floor(b2 / 5), 0);
    bSpells.push({ from: from, to: from + 30 * 60000, lat: BASE.lat + 0.01, lon: BASE.lon + 0.01 });
    [[4, 'no'], [12, 'go'], [20, 'go']].forEach(function (x) {
      bRows.push(card({ id: 'b' + b2 + x[0], at: from + x[0] * 60000, state: x[1], pickup: null }));
    });
  }
  bSpells.push({ from: at(4, 18, 0), to: at(4, 18, 40), lat: BASE.lat + 0.2, lon: BASE.lon });
  var busyCell = P.cellOf({ lat: BASE.lat + 0.01, lon: BASE.lon + 0.01 }).id;
  var cellTown = {}; cellTown[busyCell] = 'Faketown';
  var repB = P.analyse(bRows, [], [], function () { return null; }, { now: 0, spells: bSpells, cellTown: cellTown });
  var bt = rowOf(repB.views.all.more.busyTown, 'Faketown');
  eq('busy: spells, days, hours waited, offers an hour, share that saw a take, minutes to it',
     [bt.n, bt.days, bt.hours, bt.perHour, bt.goShare, bt.goMin, bt.block], [10, 5, 5, 6, 1, 12, '6–9pm']);
  var thinB = repB.views.all.more.busyGrid.rows.filter(function (r) { return r.n === 1; })[0];
  eq('...under the floor a row says its n and nothing else', [thinB.n, thinB.perHour, thinB.goMin], [1, null, null]);
  eq('...and a picked block holds only its own spells', repB.views[5].more.busyTown.rows.length, 0);
  ok('...and the page says what a spell is', /no order in the car/.test(P.html(repB)));

  // The GPS log read for spells by load_fixes, thinned (the log above: 300
  // seconds parked, so one spell of five minutes).
  var gf = P.gpsFixes(logDir, at(3, 18, 0), at(3, 21, 0), 10);
  ok('the GPS log thinned to one fix per 10 s through the gate (' + gf.fixes.length + ')', gf.fixes.length >= 28 && gf.fixes.length <= 31);
  eq('...and the five minutes parked in it are one spell', P.spellsOf(gf.fixes, []).length, 1);
  // ...and the report's two questions of the log off ONE read (io.js gpsLog):
  // one helper for both, the log moved away between them and the second
  // still answered from what the first read, as gpsFixes and gpsAt answer
  // alone. Each was its own read of every log: 24 s and 23.7 s of 80.
  var CP = require('child_process'), spawned = 0, spawn0 = CP.spawn, both = null;
  var logFile = path.join(logDir, '2026-03-03_1900.jsonl');
  CP.spawn = function () { spawned += 1; return spawn0.apply(CP, arguments); };
  try {
    var gl = P.gpsLog(logDir);
    both = [await gl.fixes(at(3, 18, 0), at(3, 21, 0), 10)];
    fs.renameSync(logFile, logFile + '.away');
    both.push(await gl.at([at(3, 19, 2), at(3, 19, 30), at(3, 19, 10)]));
    gl.close();
  } finally {
    CP.spawn = spawn0;
    if (fs.existsSync(logFile + '.away')) fs.renameSync(logFile + '.away', logFile);
  }
  eq('[gps] both questions of the log from one helper and one read, answered as gpsFixes and gpsAt answer',
     [spawned, both], [1, [gf, g]]);

  // The town of a spell's cell: the NucBox's reverse answer for the cell's
  // centre, asked once and kept.
  var revAsked = [];
  var revFetch = function (u) {
    revAsked.push(u);
    return Promise.resolve({ ok: true, json: function () { return Promise.resolve({ address: { town: 'Faketown' } }); } });
  };
  var revCache = { answers: {}, hits: 0, fresh: 0 };
  var cc = P.cellOf(off(0.01, 0.01));
  var tn = await P.cellTownOf(revFetch, 'http://nucbox.invalid:8088', revCache, cc);
  await P.cellTownOf(revFetch, 'http://nucbox.invalid:8088', revCache, cc);
  eq('a cell\'s town is the reverse answer for its centre, asked once', [tn, revAsked.length], ['Faketown', 1]);
  ok('...at the cell\'s centre, not a spell\'s own fix', revAsked[0].indexOf('lat=' + cc.lat.toFixed(5)) >= 0);

  /* --- restaurants: by the name on the card, placed or not --- */

  // Name merging: the rig's storeKey and sameStore, nothing new.
  var nm = P.restaurantNames(['Fernbrook Grill', 'fernbrook grill', 'Fernbrook GrilI', 'Fernbrook Grill (12 Pell Lane)',
                              'Fernbrook Grill – Faketown', 'b Fernbrook Grill', 'Fernbrook Grille', 'Fernbrook Cafe',
                              '77 Quillon Way, Faketown, ZZ 99999', 'Larkspur Ct & Ombre Rd, Faketown', 'Quillon Way, Faketown']
    .map(function (p, i) { return card({ id: 'nm' + i, pickup: p }); }));
  function nk(p) { return nm.of({ pickup: p }); }
  eq('names: case, a bracketed street, a " – Town" tail, a planner icon and one i/l slip merge',
     ['fernbrook grill', 'Fernbrook GrilI', 'Fernbrook Grill (12 Pell Lane)', 'Fernbrook Grill – Faketown', 'b Fernbrook Grill']
       .map(nk), ['fernbrookgrill', 'fernbrookgrill', 'fernbrookgrill', 'fernbrookgrill', 'fernbrookgrill']);
  ok('...a different name does not (Grille, Cafe)', nk('Fernbrook Grille') !== nk('Fernbrook Grill')
     && nk('Fernbrook Cafe') !== nk('Fernbrook Grill') && nk('Fernbrook Grille') && nk('Fernbrook Cafe'));
  eq('...the label is the spelling printed most', nm.labels.fernbrookgrill, 'Fernbrook Grill');
  eq('...a door, a corner or a street is no restaurant\'s name',
     [nk('77 Quillon Way, Faketown, ZZ 99999'), nk('Larkspur Ct & Ombre Rd, Faketown'), nk('Quillon Way, Faketown')],
     [null, null, null]);
  eq('...two slips are two names (Assemble.sameStore allows one)', P.restaurantNames([card({ pickup: 'Fernbrook Grill' }),
     card({ pickup: 'Fernbrook GriII' })]).of({ pickup: 'Fernbrook GriII' }), 'fernbrookgriii');

  // Bare names the map cannot place are counted here and not in Places (rep4:
  // 20 placed Fernbrook Grill, 20 unplaced Bramble Burger, one with no pickup).
  var r4 = rep4.views.all.rest;
  var bram = r4.thin.filter(function (g) { return g.label === 'Bramble Burger'; })[0];
  eq('a bare name the map could not place is in Restaurants, with all its offers', [bram && bram.n, bram && bram.placedN],
     [20, 0]);
  ok('...and in no Places row', Object.keys(rep4.places).every(function (id) { return rep4.places[id].label !== 'Bramble Burger'; }));
  eq('...the tab says how many carry a name and how many of those were placed', [r4.named, r4.placed, r4.noPickup], [40, 20, 1]);

  // The floor is the other tables' floor (rep3).
  eq('restaurants: the floor is ' + P.MIN_N + ' offers on two shift days',
     rep3.views.all.rest.groups.map(function (g) { return g.label; }).sort(), ['Forty Two Days', 'Thirty Two Days']);
  eq('...the rest are "too few", unranked and uncoloured, with their n',
     rep3.views.all.rest.thin.map(function (g) { return [g.label, g.n, g.outings, g.score, g.beats]; }),
     [['Thirty One Day', 30, 1, null, false], ['Twenty Nine', 29, 3, null, false]]);

  // No effect, and a strong one (rep0 and rep1, as the Places checks above).
  var re0 = rep0.views.all.rest;
  ok('restaurants, no effect: not significant (p = ' + re0.p + '), nothing coloured', re0.p >= 0.05 && !re0.significant
     && re0.groups.length === 4 && re0.groups.every(function (g) { return !g.beats; }));
  var re1 = rep1.views.all.rest;
  ok('restaurants, strong effect: significant (p = ' + re1.p + ')', re1.significant && re1.held);
  eq('...the paying one alone is coloured above, ranked first', re1.groups.filter(function (g) { return g.beats && g.clear === 'above'; })
     .map(function (g) { return g.label; }).concat([re1.groups[0].label]), ['Ash Cafe', 'Ash Cafe']);
  eq('...the score is advice.js\'s `matched`', re1.groups.map(function (g) { return g.score; }),
     re1.groups.map(function (g) { return g.matched; }));
  ok('...the summary gives the count, the test and who beat chance', /Restaurants, by the name on the card[^\n]*4 ranked of 4 names/
     .test(P.summary(rep1)) && /Restaurants: 4 cells[^\n]*beats chance/.test(P.summary(rep1))
     && /Clear of the rest \(restaurant\):\n  Ash Cafe  \+/.test(P.summary(rep1)));

  // A chain: three placed branches and bare-name offers; a non-chain at two
  // places; a non-chain at one place and some unplaced. Taken trips at one
  // branch and unplaced, timed by the GPS, one by a press.
  var cRows = [], cTaken = [];
  var McPins = [off(0.1, 0), off(0.15, 0), off(0.2, 0), null];
  function cRow(id, pickup, i, pin, extra) {
    var o = card(Object.assign({ id: id, at: at(2 + i % 3, 19 + i % 3, i % 60), pickup: pickup, perHour: 18 + (i % 5),
                                 pay: 9, miles: 3, app: i % 3 ? 'uber' : 'doordash' }, extra || {}));
    o.pin = pin;
    cRows.push(o);
    return o;
  }
  for (var ci = 0; ci < 56; ci++) {
    var br = ci < 36 ? Math.floor(ci / 12) : 3;
    var mo = cRow('mcd' + ci, br === 1 ? 'McDonald\'s (40 Oak Row)' : 'McDonald\'s', ci, McPins[br],
                  ci < 6 || (ci >= 36 && ci < 38) || ci === 12 ? { dropoff: '742 Ombre Avenue, Faketown' } : null);
    if (ci < 4) cTaken.push({ id: mo.id, pay: 10, minutes: 25, tookAt: mo.at, endedAt: mo.at + 30 * 60000, by: 'gps' });
    if (ci === 36 || ci === 37) cTaken.push({ id: mo.id, pay: 10, minutes: 25, tookAt: mo.at, endedAt: mo.at + 20 * 60000, by: 'gps' });
    if (ci === 12) cTaken.push({ id: mo.id, pay: 10, minutes: 25, tookAt: mo.at, endedAt: mo.at + 5 * 60000, by: 'drop' });
  }
  for (ci = 0; ci < 40; ci++) cRow('hod' + ci, 'Hollow Oak Deli', ci, ci % 2 ? off(0.3, 0) : off(0.35, 0));
  for (ci = 0; ci < 15; ci++) cRow('lpp' + ci, 'Lone Pine Pho', ci, ci < 10 ? off(0.4, 0) : null);
  var cWaits = [{ name: 'McDonalds', n: 5, medianMin: 4 }, { name: 'Hollow Oak Deli', n: 3, medianMin: 7 },
                { name: 'Lone Pine Pho', n: 4, medianMin: 11.5 }];
  var repR = P.analyse(cRows, cTaken, byHand(cRows), function () { return { at: dropFix, how: 'gps' }; },
                       { now: 0, waits: cWaits });
  var rr = repR.views.all.rest;
  function restOf(c, label) { return c.groups.concat(c.thin).filter(function (g) { return g.label === 'McDonald\'s' ? label === g.label : g.label === label; })[0]; }
  var mcd = restOf(rr, 'McDonald\'s');
  eq('a chain is one row, every branch and every bare name together', [mcd.n, mcd.placedN, mcd.branchN, mcd.chain, mcd.ranked],
     [56, 36, 3, true, true]);
  eq('...its placed branches listed under it, most offers first, the unplaced last',
     mcd.branches.map(function (b) { return [b.unplaced ? 'not placed' : b.name, b.n]; }),
     [['McDonald\'s', 12], ['McDonald\'s', 12], ['McDonald\'s', 12], ['not placed', 20]]);
  ok('...each placed branch with its position (a pickup, a business)', mcd.branches.slice(0, 3).every(function (b) { return typeof b.lat === 'number'; }));
  eq('...while Places sees the three branches only, each under its floor',
     repR.views.all.place.thin.filter(function (t) { return repR.places[t.name].label === 'McDonald\'s'; }).map(function (t) { return t.n; }),
     [12, 12, 12]);
  eq('the chain\'s real $/hr: every timed take, any branch or none; the press left out',
     [mcd.taken, mcd.timed, mcd.realPerHour, mcd.cardVsReal], [7, 6, 20, 5]);
  var b0 = mcd.branches.filter(function (b) { return b.timed === 4; })[0];
  var bUn = mcd.branches.filter(function (b) { return b.unplaced; })[0];
  eq('...a branch\'s own, at ' + P.REAL_MED_N + ' timed trips or more', [b0 && b0.realPerHour, b0 && b0.taken], [20, 4]);
  eq('...and the unplaced two give their n and no median', [bUn.timed, bUn.realPerHour], [2, null]);
  eq('the chain\'s wait: not joined, for the chain nor for any branch (the waits carry no place)',
     [mcd.wait, mcd.waitWhy].concat(mcd.branches.filter(function (b) { return !b.unplaced; }).map(function (b) { return b.wait; })),
     [null, 'a chain: which branch, a guess', null, null, null]);
  var hod = restOf(rr, 'Hollow Oak Deli'), lpp = restOf(rr, 'Lone Pine Pho');
  eq('a distinctive name at two places: not joined', [hod.wait, hod.waitWhy], [null, 'this name is at more than one place here']);
  eq('a distinctive name at one place, the rest unplaced: joined', [lpp.wait, lpp.waitN, lpp.ranked], [11.5, 4, false]);
  eq('the app split and the $/mi, as the other tabs read them', [mcd.uberN, mcd.doordashN, mcd.ppm], [37, 19, 3]);
  ok('the hour filter picks its own restaurants', repR.views[6].rest.groups.concat(repR.views[6].rest.thin)
     .every(function (g) { return g.n <= restOf(rr, g.label).n; }) && repR.views[6].rest.named < rr.named);

  var pageR = P.html(repR);
  ok('the Restaurants tab is on the page, with its plot, table and test', /data-tab="restaurants"/.test(pageR)
     && /id="restPlot"/.test(pageR) && /id="restTable"/.test(pageR) && /restaurants: /.test(pageR));
  ok('...and the page\'s script still parses', (function () {
    try { new Function(pageR.split('<script>\n')[1].split('\n</script>')[0]); return true; } catch (e) { return false; }
  }()));
  var restCsvs = P.restCsv(repR) + P.restBranchCsv(repR);
  ok('restaurants.csv: a line per restaurant per hours view', P.restCsv(repR).split('\n').filter(function (l) {
    return /^all hours,McDonald's,yes,yes,36,3,56,/.test(l); }).length === 1);
  ok('restaurant_branches.csv: its branches with their positions, and the unplaced', P.restBranchCsv(repR).split('\n')
    .filter(function (l) { return /^all hours,McDonald's,/.test(l); }).length === 4
    && /^all hours,McDonald's,not placed,,,/m.test(P.restBranchCsv(repR)));
  ok('no dropoff text or drop position on the page or in the CSVs',
     [pageR, restCsvs].every(function (t) { return t.indexOf('Ombre') < 0 && t.indexOf('742 ') < 0
       && t.indexOf(String(dropFix.lat).slice(0, 7)) < 0; }));
  ok('...nor a field named dropoff in the embedded data', !/"dropoff"/.test(pageR.split('id="data">')[1].split('</script>')[0]));

  /* --- the third pass: the rig's whole search chain, and its levels --- */

  // A fake NucBox with a street index and a router: the relay's shapes
  // (server.js nbxHits, streetAnswer, nbxRoute), invented streets.
  var CHAIN = {
    // Printed with a type word the map does not hold: found without it.
    '1830 Fennel Creek Cts SW': [],
    '1830 Fennel Creek SW': [hit('1830, Fennel Creek Southwest, Faketown, 99999', 'building', '', off(0.01, 0))],
    // Two doors of one number 1.4 and 2.5 mi from the fix: several, too far apart for an area.
    '55 Garnet Road': [hit('55, Garnet Road, Faketown, 99999', 'building', '', off(0.02, 0)),
                       hit('55, Garnet Road, Faketown, 99999', 'building', '', off(-0.03, 0.02))],
    // Two doors a few hundred yards apart: several, one general area.
    '8 Hazel Row': [hit('8, Hazel Row, Faketown, 99999', 'building', '', off(0.004, 0)),
                    hit('8, Hazel Row, Faketown, 99999', 'building', '', off(0.012, 0.004))],
    // Far from any fix, inside the driver's region: for a card with no fix.
    '9 Tansy Lane': [hit('9, Tansy Lane, Otherville, 99998', 'building', '', off(0.12, 0.1))],
  };
  var chainAsked = [];
  function chainFetch(u) {
    chainAsked.push(u);
    var p2 = u.replace(/^\/api\/nbx/, ''), q2 = new URLSearchParams(u.split('?')[1] || ''), body;
    if (/^\/search/.test(p2)) {
      var list = q2.has('q') ? (ANSWERS[q2.get('q')] || []) : (CHAIN[q2.get('street')] || STREETS[q2.get('street')] || []);
      body = { ok: true, cutAt: null, hits: list };
    } else if (/^\/cross/.test(p2)) {
      body = { ok: true, a: { names: ['Larkspur Ct'] }, b: { names: ['Ombre Rd'] },
               meets: [{ lat: BASE.lat + 0.01, lon: BASE.lon + 0.01, n: 1, spanM: 20 }], cutAt: null };
    } else if (/^\/whole/.test(p2)) {
      body = { ok: true, names: ['Quillon Way'], streets: [{ metres: 800, lines: [[[BASE.lat + 0.005, BASE.lon + 0.005],
                                                                                    [BASE.lat + 0.009, BASE.lon + 0.006]]] }] };
    } else if (/^\/named/.test(p2)) {
      body = { ok: true, names: [], among: 0 };
    } else if (/^\/route/.test(p2)) {
      var pts = q2.get('points').split(';').map(function (x) { var a2 = x.split(','); return { lon: +a2[0], lat: +a2[1] }; });
      body = { ok: true, metres: MV.crowMiles(pts[0], pts[1]) * 1609.344 * 1.2, snaps: [1, 1], line: null };
    } else body = { ok: false, error: 'no such' };
    return Promise.resolve({ ok: true, status: 200, json: function () { return Promise.resolve(body); } });
  }
  var cn = new MV.NbxSearch({ gap: 0, fetch: chainFetch });
  var retried = await P.placePickup(cn, '1830 Fennel Creek Cts SW, Faketown', card(), true);
  eq('chain: a door the type word hid is found by the retry, at door level', [retried.level, retried.at && retried.at.lat],
     ['door', 12.31]);
  ok('...asked again without the type word (MV.streetRetry)', chainAsked.some(function (u) { return /street=1830%20Fennel%20Creek%20SW/.test(u); }));
  var cornered = await P.placePickup(cn, 'Larkspur Ct & Ombre Rd, Faketown', card(), true);
  eq('chain: a corner, with the street index, is where the streets meet (corner level)', [cornered.level, cornered.kind],
     ['corner', 'cross']);
  var bareSt = await P.placePickup(cn, 'Quillon Way, Faketown', card(), true);
  ok('chain: a street with no number is its street index area (street level, with its spread)', bareSt.level === 'street'
     && bareSt.spread > 0 && bareSt.spread <= MV.ROUGH_AREA_MI && chainAsked.some(function (u) { return /\/whole\?name=Quillon%20Way/.test(u); }));
  var d55 = MV.crowMiles(BASE, off(0.02, 0));
  var banded = await P.placePickup(cn, 'Garnet Gyro (55 Garnet Road)', card({ toPickupMiles: Math.round(d55 * 1.2 * 10) / 10 }),
                                   true, { road: true, budget: { left: 100 } });
  eq('chain: several doors, the card\'s own to-pickup miles by road keep one: band level', [banded.level, banded.refused,
     banded.at && banded.at.lat], ['band', 'several', 12.32]);
  ok('...asked of the router, two-point routes from the fix', chainAsked.filter(function (u) { return /^\/api\/nbx\/route/.test(u); }).length === 2);
  var noRoad = await P.placePickup(cn, 'Garnet Gyro (55 Garnet Road)', card({ toPickupMiles: 1.7 }), true, {});
  eq('...with no router, several stays several, unplaced', [noRoad.at, noRoad.why], [null, 'several']);
  var spent = await P.placePickup(cn, 'Garnet Gyro (55 Garnet Road)', card({ toPickupMiles: 1.7 }), true,
                                  { road: true, budget: { left: 1 } });
  eq('...nor with its road questions spent', spent.at, null);
  var areaOf = await P.placePickup(cn, 'Hazel Bakes (8 Hazel Row)', card(), true, {});
  ok('chain: several doors that are one general area: area level, with its spread', areaOf.level === 'area'
     && areaOf.spread > 0 && areaOf.spread <= MV.AREA_MI && areaOf.refused === 'several');
  var region = P.regionOf([card(), card({ lat: BASE.lat + 0.1, lon: BASE.lon + 0.1 }), card({ gpsOk: false, lat: 40, lon: 40 })]);
  ok('the region is the box round the good card fixes, ' + P.REGION_MARGIN_MI + ' mi wider (' + JSON.stringify(region.box) + ')',
     region.fixes === 2 && region.box.s < BASE.lat - 0.07 && region.box.n > BASE.lat + 0.17 && region.box.n < BASE.lat + 0.18);
  var noFixCard = card({ gpsOk: false, gpsWhy: 'stale' });
  var fixless = await P.placePickup(cn, '9 Tansy Lane, Otherville', noFixCard, true, { region: region });
  ok('a card with no fix: a printed door with its town, searched in the region, is placed at door level',
     fixless.at && fixless.level === 'door' && fixless.region === true);
  var wrongTown = await P.placePickup(cn, '9 Tansy Lane, Faketown', noFixCard, true, { region: region });
  eq('...but not where the answer is in another town', [wrongTown.at, wrongTown.why], [null, 'regiontown']);
  var noTown = await P.placePickup(cn, '9 Tansy Lane', noFixCard, true, { region: region });
  eq('...nor a door with no town printed', [noTown.at, noTown.why], [null, 'nofixdoor']);
  var fixlessName = await P.placePickup(cn, 'Fernbrook Grill', noFixCard, true, { region: region });
  eq('...and a store name with no fix stays unplaced (a chain is everywhere)', [fixlessName.at, fixlessName.why], [null, 'nofix']);
  eq('printedTown reads the town, or a ZIP after a comma', [P.printedTown('9 Tansy Lane, Otherville').town,
     P.printedTown('9 Tansy Lane, ZZ 99998').zip, P.printedTown('10495 Tansy Lane')], ['Otherville', '99998', null]);

  // The street index EVEN WITH --nominatim: a corner's question goes to it.
  var seenSt = [];
  global.fetch = function (u) {
    seenSt.push(u);
    return Promise.resolve({ ok: true, status: 200, json: function () { return Promise.resolve({ ok: true, a: { names: [] }, b: { names: [] }, meets: [] }); } });
  };
  var fSt = P.nbxFetch({ cache: { answers: {}, hits: 0, fresh: 0 }, server: 'http://nucbox.invalid:8082',
                         nominatim: 'http://nucbox.invalid:8088', streets: 'http://nucbox.invalid:8081/api/streets' });
  await fSt('/api/nbx/cross?a=X&b=Y&box=1');
  await fSt('/api/nbx/route?points=1,2;3,4');
  global.fetch = realFetch;
  eq('with --nominatim, the street index is still asked, at --streets', seenSt[0], 'http://nucbox.invalid:8081/api/streets/cross?a=X&b=Y&box=1');
  eq('...and a road through the server\'s relay', seenSt[1], 'http://nucbox.invalid:8082/api/nbx/route?points=1,2;3,4');

  /* --- Places vs the grid: which levels each takes --- */

  var adm = [], admPlaced = [];
  function admRows(label, count, pin, answer) {
    for (var i2 = 0; i2 < count; i2++) {
      adm.push(card({ id: label + i2, at: at(2 + i2 % 3, 19, i2), pickup: label, perHour: 15 + (i2 % 7) }));
      admPlaced.push(Object.assign({ at: pin, why: null, kind: 'name' }, answer));
    }
  }
  admRows('Alder Grill', 30, off(0, 0), { level: 'name', spread: 0 });
  admRows('Alder Grill', 30, off(0.001, 0), { level: 'area', spread: 0.8, kind: 'door' });     // 0.07 mi from the name pin
  admRows('Birch Bowl', 30, off(0.1, 0), { level: 'band', spread: 0.25, kind: 'door' });
  admRows('Cedar Cup', 30, off(0.2, 0), { level: 'area', spread: 0.6, kind: 'door' });
  admRows('Dune Deli', 30, off(0.3, 0.3), { level: 'street', spread: 1.3, kind: 'street' });
  var repA = P.analyse(adm, [], admPlaced, function () { return null; }, { now: 0 });
  var admLabels = Object.keys(repA.places).map(function (id) { return [repA.places[id].label, repA.places[id].pins]; }).sort();
  eq('Places: a point; an area within ' + MV.AGREE_MI + ' mi of that store\'s point joins it; a tight area (<= '
     + P.PLACE_APPROX_MI + ' mi) is its own place; a wider one is not a place', admLabels,
     [['Alder Grill', 60], ['Birch Bowl', 30]]);
  var gridCells = repA.views.all.grid.groups.map(function (g) { return g.name; });
  ok('the grid takes every level within AREA_MI (Cedar Cup\'s 0.6 mi area), not the 1.3 mi street',
     gridCells.indexOf(P.cellOf(off(0.2, 0)).id) >= 0 && gridCells.indexOf(P.cellOf(off(0.3, 0.3)).id) < 0
     && repA.views.all.grid.thin.every(function (t) { return t.name !== P.cellOf(off(0.3, 0.3)).id; }));
  eq('coverage counts every level, points first', repA.coverage.levels.map(function (l) { return [l.level, l.n, l.point]; }),
     [['name', 30, true], ['band', 30, false], ['area', 60, false], ['street', 30, false]]);
  eq('...placed is every level; the gap is re-measured on points alone too', [repA.coverage.all.placed.n,
     repA.coverage.points.placed.n, repA.coverage.points.unplaced.n], [150, 30, 0]);
  ok('...and the page and CSV say the levels', /id="levels"/.test(P.html(repA)) && /^area,no,60,/m.test(P.levelsCsv(repA)));

  /* --- pressed drops timed by the GPS --- */

  var PT = at(4, 19, 0) / 1000, pfix = [];
  function moveTo(t0s, t1s, from, to) {
    for (var ts = t0s; ts < t1s; ts += 10) {
      var f2 = (ts - t0s) / (t1s - t0s);
      pfix.push([ts, from.lat + f2 * (to.lat - from.lat), from.lon + f2 * (to.lon - from.lon)]);
    }
  }
  var door2 = off(0.05, 0);
  pfix.push([PT - 600, BASE.lat, BASE.lon]);
  for (var w0 = PT - 590; w0 < PT; w0 += 10) pfix.push([w0, BASE.lat, BASE.lon]);   // parked before the Took: not the drop
  moveTo(PT, PT + 1200, BASE, door2);                                                    // 20 min driving
  for (var w1 = PT + 1200; w1 <= PT + 1440; w1 += 10) pfix.push([w1, door2.lat, door2.lon]);  // 4 min at the door
  moveTo(PT + 1450, PT + 2000, off(0.06, 0), off(0.3, 0.1));
  function press(id, minutes) { return { id: id, tookAt: PT * 1000, endedAt: (PT + minutes * 60) * 1000, by: 'drop', pay: 12, minutes: 25 }; }
  var tp = P.timePresses([press('in', 22), press('early', 12), press('late', 27), press('none', 40),
                          { id: 'g', tookAt: PT * 1000, endedAt: (PT + 1440) * 1000, by: 'gps' }], pfix);
  var tpBy = {}; tp.taken.forEach(function (t2) { tpBy[t2.id] = t2; });
  eq('a press inside the stop at the door: the stop\'s end is the real end', [tpBy['in'].by, tpBy['in'].timedHow,
     (tpBy['in'].endedAt / 1000 - PT) / 60], [P.GPS_TIMED, 'inside', 24]);
  eq('...a press on the way, the stop starting within ' + P.PRESS_AFTER_MIN + ' min after it', [tpBy.early.timedHow,
     (tpBy.early.endedAt / 1000 - PT) / 60], ['early', 24]);
  eq('...a press late, the stop ending within ' + P.PRESS_BEFORE_MIN + ' min before it', [tpBy.late.timedHow,
     (tpBy.late.endedAt / 1000 - PT) / 60], ['late', 24]);
  eq('...and no stop near it: still a press, still left out', [tpBy.none.by, P.realOf(tpBy.none)], ['drop', null]);
  eq('...the counts', tp.stats, { pressed: 4, timed: 3, inside: 1, early: 1, late: 1, none: 1, short: 0 });
  eq('...the press is kept beside it, and a GPS put-down is untouched', [tpBy['in'].pressedAt, tpBy['in'].pressedBy, tpBy.g.by],
     [(PT + 22 * 60) * 1000, 'drop', 'gps']);
  eq('...and real $/hr counts a timed press (24 minutes, $12)', P.realOf(tpBy.early).perHour, 30);
  var stopBefore = P.timePresses([{ id: 'b', tookAt: (PT + 30) * 1000, endedAt: (PT - 60) * 1000, by: 'chooser' }], pfix);
  eq('...a stop that began before the Took is never the drop', stopBefore.taken[0].by, 'chooser');
  // A Drop the GPS went on to finish (server.js finishWatch, the owner's 29
  // Oct): takenRuns already ended it at the finish, so the GPS press-timing
  // leaves it alone and its real time counts, at the door.
  var fin = P.timePresses([{ id: 'f', tookAt: PT * 1000, endedAt: (PT + 1200) * 1000, by: 'finished-area',
                             pressedAt: (PT + 300) * 1000, pressedBy: 'drop', pay: 12, minutes: 25 }], pfix);
  eq('a press the server finished by the GPS is not re-timed, and counts as a real time ($12 over 20 min)',
     [fin.taken[0].by, fin.taken[0].endedAt, fin.stats.pressed, P.realOf(fin.taken[0]).perHour,
      P.REAL_BY.indexOf('finished-stop') >= 0 && P.FINISHED.length === 3],
     ['finished-area', (PT + 1200) * 1000, 0, 36, true]);
  var tpRows = ['in', 'early', 'late', 'none', 'g'].map(function (id) { return card({ id: id, at: PT * 1000, pickup: 'Fernbrook Grill' }); });
  var tpTake = P.takesTable(tpRows, P.runsOf(tp.taken), function (o) { return o.pickup; }, function (k) { return k; }, 'place');
  eq('...the takes table counts them, and says how many were GPS-timed', [tpTake.rows[0].timed, tpTake.rows[0].gpsTimed], [4, 3]);
  // The 28 Oct shift: Drops pressed at the pickup, "timed" at its stop. The
  // fixture drives 0.05 degrees north (3.45 mi) from the Took to the door.
  function pressMi(id, miles, addon) {
    return Object.assign(press(id, 22), { miles: miles, addon: !!addon });
  }
  var tpShort = P.timePresses([pressMi('far', 12), pressMi('fair', 9), pressMi('add', 12, true)], pfix);
  var tsBy = {}; tpShort.taken.forEach(function (t2) { tsBy[t2.id] = t2; });
  eq('a press at a stop the car reached having driven 3.45 of the card\'s 12 mi (under ' + P.SHORT_MILES
     + ') is not timed: left out, and counted short', [tsBy.far.by, P.realOf(tsBy.far), tpShort.stats.short, tpShort.stats.timed],
     ['drop', null, 1, 2]);
  eq('...while 3.45 of 9 (0.38) is the door, timed as before', [tsBy.fair.by, (tsBy.fair.endedAt / 1000 - PT) / 60],
     [P.GPS_TIMED, 24]);
  eq('...and an add-on, whose card miles are only what it added, is not held to it', tsBy.add.by, P.GPS_TIMED);
  var pfixGap = pfix.filter(function (f) { return f[0] < PT + 300 || f[0] > PT + 420; });
  eq('...nor miles over a log with a gap in them (two minutes unlogged on the way): the least it drove',
     P.timePresses([pressMi('far', 12)], pfixGap).taken[0].by, P.GPS_TIMED);
  eq('...nor over a log that begins two minutes after the Took',
     P.timePresses([pressMi('far', 12)], pfix.filter(function (f) { return f[0] >= PT + 120; })).taken[0].by, P.GPS_TIMED);
  ok('...and the Method says the rule and the count', /under 0\.35 of the card[^<]*left out too\. 1 of 2 presses timed[^<]*1 at a stop not driven to/
     .test(P.html(P.analyse(adm, [], admPlaced, function () { return null; },
                             { now: 0, presses: P.timePresses([pressMi('fair', 9), pressMi('far', 12)], pfix).stats }))));

  /* --- top tiers, hour-held --- */

  var tRows = [];
  for (var ti = 0; ti < 40; ti++) {
    tRows.push(card({ id: 'te' + ti, at: at(2 + ti % 3, 19, ti), perHour: 10 + ti }));      // 6-9pm: $10..$49
    tRows.push(card({ id: 'tn' + ti, at: at(2 + ti % 3, 1, ti), perHour: 30 + ti }));       // 12-3am: $30..$69
  }
  for (ti = 0; ti < 5; ti++) tRows.push(card({ id: 'tm' + ti, at: at(2, 10, ti), perHour: 99 }));
  var tiers = P.tiersOf(tRows);
  eq('thresholds per block, off every offer in it', [tiers.th[String(A.blockOf(at(2, 19)))], tiers.th[String(A.blockOf(at(2, 1)))]],
     [{ n: 40, p75: 39.25, p90: 45.1 }, { n: 40, p75: 59.25, p90: 65.1 }]);
  eq('...a block under ' + P.TIER_MIN_N + ' offers has none, and its offers no tier',
     [tiers.th[String(A.blockOf(at(2, 10)))], tiers.of(tRows[80])], [undefined, null]);
  var hiEve = card({ id: 'x1', at: at(3, 19, 59), perHour: 46 }), hiNight = card({ id: 'x2', at: at(3, 1, 59), perHour: 46 });
  var tiers2 = P.tiersOf(tRows.concat([hiEve, hiNight]));
  eq('$46 is top 10% at 7pm and not at 1am: each hour held to itself', [tiers2.of(hiEve).top10, tiers2.of(hiNight).top10,
     tiers2.of(hiNight).top25], [true, false, false]);
  eq('quantile is linear between order statistics', [P.quantile([1, 2, 3, 4], 0.5), P.quantile([5], 0.9)], [2.5, 5]);
  ok('...and the in-place one the bootstrap uses agrees with it', [0.5, 0.75, 0.9].every(function (q3) {
    var xs = []; for (var i3 = 0; i3 < 57; i3++) xs.push((i3 * 37) % 23 + i3 / 100);
    return Math.abs(P.qOf(q3)(xs.slice()) - P.quantile(xs, q3)) < 1e-9;
  }));

  /* --- good offers per hour of waiting, and the expected $/hr of working an area --- */

  var wRows = [], wSpells = [], wTaken = [];
  for (var wb = 0; wb < 40; wb++) wRows.push(card({ id: 'wb' + wb, at: at(2 + wb % 5, 18, wb), perHour: 10 + wb % 20, state: 'no' }));
  for (var ws = 0; ws < 10; ws++) {
    var wFrom = at(2 + ws % 5, 19 + Math.floor(ws / 5) % 2, 0);
    wSpells.push({ from: wFrom, to: wFrom + 30 * 60000, lat: BASE.lat + 0.01, lon: BASE.lon + 0.01 });
    wRows.push(card({ id: 'wt' + ws, at: wFrom + 5 * 60000, perHour: 60, pay: 20, minutes: 30, state: 'go' }));
    wRows.push(card({ id: 'wl' + ws, at: wFrom + 10 * 60000, perHour: 11, state: 'no' }));
    if (ws < 5) wTaken.push({ id: 'wl' + ws, tookAt: wFrom + 30 * 60000, endedAt: wFrom + 60 * 60000, by: 'gps', pay: 15, minutes: 25 });
  }
  var wCell = P.cellOf({ lat: BASE.lat + 0.01, lon: BASE.lon + 0.01 }).id;
  var wTown = {}; wTown[wCell] = 'Faketown';
  var repW = P.analyse(wRows, wTaken, [], function () { return null; }, { now: 0, spells: wSpells, cellTown: wTown });
  var wt = repW.views.all.best.waitTown.rows[0];
  eq('waiting: spells, hours, top-10% and take offers per hour of waiting there', [wt.name, wt.block, wt.n, wt.hours,
     wt.top10PerHour, wt.goPerHour], ['Faketown', '6–9pm', 10, 5, 2, 2]);
  eq('expected $/hr working it: takes\' pay over (hours waited + their real hours)', [wt.trips, wt.timed, wt.expected],
     [5, 5, 10]);
  eq('...and the counterfactual, every top 10% taken at its card minutes (offered, not earned)', wt.ifTop10, 20);
  var thinW = P.waitTable(wSpells.slice(0, 3).map(function (s2) { return Object.assign({ town: 'Faketown' }, s2); }),
                          'town', function (k) { return k; }, 'town').rows[0];
  eq('...under ' + P.SPELL_MIN_N + ' spells a row gives its n only', [thinW.n, thinW.top10PerHour, thinW.expected], [3, null, null]);
  // The second review: these tiers are per three-hour block, and the
  // report's other "top 10%" is of the whole range; each column says which.
  var tierCols = [];
  ['goodTown', 'goodApp', 'waitTown', 'sizeTown'].forEach(function (t) {
    (repW.views.all.best[t] ? repW.views.all.best[t].cols : []).forEach(function (c) { if (/top/.test(c.h)) tierCols.push(c.h); });
  });
  var pageW = P.html(repW);
  ok('the Best tab\'s top-tier columns each say "(for its hours)" (' + tierCols.length + ': ' + tierCols.join(' | ') + ')',
     tierCols.length >= 7 && tierCols.every(function (h) { return /top (10|25)% \(for its hours\)/.test(h); })
     && (pageW.match(/top 10% \(for its hours\)/g) || []).length >= 3
     && !/<th>top 10%<\/th>|'top 10%'/.test(pageW));
  var gT = repW.views.all.best.goodApp.rows[0];
  ok('good offers by area: the rig\'s take and the top tiers, counted and shared (' + gT.top10N + ' of ' + gT.n + ')',
     gT.name === 'every app' && gT.go === 10 && gT.top10N >= 10 && gT.top10 === Math.round(gT.top10N / gT.tiered * 100) / 100);
  // The Best tab led the page until the layout of 7 Nov 2026 grouped the
  // tabs by question; it heads the Record group now, its lines unchanged.
  ok('the Best tab heads the Record group, with its plain lines', /<section data-tab="best">/.test(P.html(repW))
     && /<span class="tg" data-group="record"><button type="button" data-tab="best">Best offers<\/button>/.test(P.html(repW))
     && /Waiting in Faketown \(6–9pm\): 2\.00 top-10% offers/.test(P.html(repW)));
  ok('...and it keeps the caveats: offered not earned, only near where you wait, coverage',
     /Offered, not earned; only near where you wait/.test(P.html(repW)));

  /* --- the Targets tab (30 Oct 2026): advice.js targets, then the richer areas --- */

  var pageW = P.html(repW);
  ok('the Targets tab is in What to take, after Holding out and ahead of Best offers (the Overview opens by default now)',
     pageW.indexOf('data-tab="targets"') >= 0
     && pageW.indexOf('<section data-tab="targets">') < pageW.indexOf('<section data-tab="best">')
     && pageW.indexOf('<button type="button" data-tab="targets">') < pageW.indexOf('<button type="button" data-tab="best">')
     && /data-group="take"><button type="button" data-tab="strategy">Holding out<\/button><button type="button" data-tab="targets">/.test(pageW));
  var tgt = A.targets(wRows, wTaken, { target: 25, key: function (o) { return MV.townFor(o, A.area); },
                                      shuffles: 2000, townFloor: P.MIN_N,
                                      isTimed: function (t) { return P.realOf(t) !== null; },
                                      timedSaid: 'x' });
  eq('...its figures are advice.js targets\' over the report\'s offers and takes (one computation)',
     [repW.targets.overall, repW.targets.blocks, repW.targets.replay],
     [tgt.overall, tgt.blocks, tgt.replay]);
  function esc0(l) { return l.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/'/g, '&#39;'); }
  ok('...and its lines are on the page word for word', repW.targets.lines.rate.concat(repW.targets.lines.areas)
     .every(function (l) { return pageW.indexOf(esc0(l)) >= 0; }));
  var wBlock = repW.targets.blocks.filter(function (b) { return b.name === '6–9pm'; })[0];
  eq('...the block\'s takes timed by the report\'s own rule (realOf), its median net $/hr',
     [wBlock.timed, wBlock.real], [5, 30]);
  ok('...its floors said, and the replay\'s line for all hours',
     /Floors: 30 offers in a block for its percentiles, 5 timed takes/.test(pageW)
     && pageW.indexOf(esc0(repW.targets.lines.rate[1])) >= 0 && /^The replay/.test(repW.targets.lines.rate[1]));
  ok('...$/mi read, not a rule, with the AUDITS one-liner', /earned 24% less on a replayed shift/.test(pageW));
  var areaW = P.targetAreaLines(repW);
  ok('...the richer areas: waiting from the GPS spells, per block (' + areaW[1] + ')',
     areaW.length === 1 + repW.targets.blocks.length
     && /^6–9pm — .*waiting: Faketown 2\.00 top-10% offers an hour waiting, working it paid \$10\.00\/hr \(10 spells\)\.$/
       .test(areaW.filter(function (l) { return l.indexOf('6–9pm') === 0; })[0]));
  ok('...and without a GPS log it says so', /waiting: no GPS log reached this report/.test(P.targetAreaLines(
    P.analyse(wRows, wTaken, [], function () { return null; }, { now: 0 })).join(' ')));
  eq('the line is the newest counted row\'s own target, not one stamped later than now',
     [P.targetLine([card({ at: 5, target: 22 }), card({ at: 9, target: 30 })], 7),
      P.targetLine([card({ at: 5 })], 7), P.targetLine([], 7)], [22, 25, 25]);

  /* --- the Strategy tab (7 Nov 2026): tools/strategy.js, drawn here --- */

  var S = require('../tools/strategy.js');
  ok('the Strategy tab opens What to take, ahead of Targets and Best offers',
     pageW.indexOf('<section data-tab="overview">') < pageW.indexOf('<section data-tab="strategy">')
     && pageW.indexOf('<section data-tab="strategy">') < pageW.indexOf('<section data-tab="targets">')
     && pageW.indexOf('<section data-tab="strategy">') < pageW.indexOf('<section data-tab="best">')
     && pageW.indexOf('<button type="button" data-tab="strategy">Holding out</button>') >= 0
     && pageW.indexOf('<button type="button" data-tab="strategy">Holding out</button>')
        < pageW.indexOf('<button type="button" data-tab="targets">'));
  var sOrders = P.strategyOrders(wTaken, [], null);
  // The report hands strategy.js its rulers, worked out once (the reporting
  // review's F4); the same call here, so the one computation is the same.
  var sOwn = S.analyse({ offers: wRows, orders: sOrders, areaOf: function (o) { return MV.townFor(o, A.area); },
                         appOf: P.appOf, target: 25, rulers: P.reportRulers(wRows).byTop });
  eq('...its figures are strategy.js\'s over the report\'s offers and takes (one computation)',
     [repW.strategy.curve, repW.strategy.seen, repW.strategy.actual, repW.strategy.lines],
     [sOwn.curve, sOwn.seen, sOwn.actual, sOwn.lines]);
  ok('...its lines are on the page word for word', repW.strategy.lines.every(function (l) { return pageW.indexOf(esc0(l)) >= 0; }));
  eq('...and the takes are timed by the report\'s own rule: the five GPS drops, 30 minutes each',
     [repW.strategy.counts.timed, sOrders.map(function (o) { return o.actualMinutes; })], [5, [30, 30, 30, 30, 30]]);
  ok('...a curve is drawn, with its flat region, and the table beside it',
     /<section data-tab="strategy">[\s\S]*<svg viewBox="0 0 640 260"[\s\S]*Within 5% of the best/.test(pageW)
     && /gross \$\/hr on shift/.test(pageW));
  ok('...$/mi is labelled for reading only, with the AUDITS one-liner',
     /The curve on \$\/mi — for reading only/.test(pageW) && /a \$\/mile rule replayed 24% below \$\/hr/.test(pageW));
  ok('...and it says it is descriptive and changes no verdict',
     /<section data-tab="strategy"><h2>[^<]*<\/h2><p class="exp">Descriptive\.[^<]*changes a verdict/.test(pageW));
  ok('the report\'s stdout carries the same lines', P.summary(repW).indexOf('Holding out (descriptive; the Holding out tab):\n  '
     + repW.strategy.lines[0]) >= 0);
  var sCsv = P.strategyCsv(repW).split('\n');
  eq('strategy_curve.csv: a line per threshold, $/hr then $/mi (for reading only)',
     [sCsv[0].split(',').slice(0, 3), sCsv.filter(function (l) { return /^per_hour,/.test(l); }).length,
      sCsv.filter(function (l) { return /^per_mile_reading_only,/.test(l); }).length],
     [['on', 'line', 'offers_seen_free'], S.GRID.length, S.MILE_GRID.length]);

  // An order's miles: its record's odometer, else the GPS log, and only where
  // its minutes are a delivery's. A record joins by offer and a Took within a
  // minute; a press is not timed; a record whose clock stepped is no timing;
  // and nothing the record says of a place — its `approx` area, its pins —
  // moves a figure.
  var tRun = { id: 'q1', tookAt: at(3, 18, 0), endedAt: at(3, 18, 40), by: 'gps', pay: 14, minutes: 30, miles: 6, app: 'uber' };
  var tPress = { id: 'q2', tookAt: at(3, 19, 0), endedAt: at(3, 19, 30), by: 'drop', pay: 9, minutes: 20, miles: 3 };
  var rec1 = { kind: 'order', id: 'q1@1', offer: 'q1', times: { took: at(3, 18, 0) + 40, ended: at(3, 18, 40) },
               drive: { miles: 6.6 }, flags: [] };
  var recFar = { kind: 'order', id: 'q1@2', offer: 'q1', times: { took: at(3, 18, 0) + 61000 }, drive: { miles: 99 } };
  eq('a record is the order\'s by offer and a Took within a minute, the nearest', P.recordFor([recFar, rec1], 'q1', tRun.tookAt), rec1);
  eq('...and not past a minute', P.recordFor([recFar], 'q1', tRun.tookAt), null);
  var sq = P.strategyOrders([tRun, tPress], [rec1, recFar], null);
  eq('a GPS drop is timed, with the record\'s odometer for its miles; a press is neither',
     sq.map(function (o) { return [o.actualMinutes, o.actualMiles, o.milesFrom]; }), [[40, 6.6, 'odometer'], [null, null, null]]);
  // ...and the press, untimed here, timed by Uber where its trip was matched
  // (earnings.js uberTimingFor), labelled; the GPS drop keeps its own timing.
  var eTimed = [{ kind: 'earning', key: 'eq2', at: 5, app: 'uber', date: '2026-03-03', startedAt: '19:00', amount: 9,
                  minutes: 24, seconds: 30, miles: 3.3, status: 'completed',
                  match: { status: 'matched', offer: 'q2', tookAt: tPress.tookAt } },
                { kind: 'earning', key: 'eq1', at: 5, app: 'uber', date: '2026-03-03', startedAt: '18:00', amount: 14,
                  minutes: 31, seconds: 0, miles: 6.1, status: 'completed',
                  match: { status: 'matched', offer: 'q1', tookAt: tRun.tookAt } }];
  eq('a press the report did not time, timed by Uber where its trip was matched, and said so; the GPS drop\'s own kept',
     P.strategyOrders([tRun, tPress], [rec1, recFar], null, eTimed).map(function (o) {
       return [o.actualMinutes, o.actualMiles, o.milesFrom, o.timedBy || null];
     }), [[40, 6.6, 'odometer', null], [24.5, 3.3, 'uber', 'uber']]);
  var recStep = Object.assign({}, rec1, { flags: ['the clock stepped 2x while it was carried'] });
  eq('a record that says the clock stepped makes the order no timing', P.strategyOrders([tRun], [recStep], null)[0].clockStepped, true);
  var recApprox = Object.assign({}, rec1, { dropoff: { area: { lat: 1, lon: 2, miles: 3, approx: true } },
                                            guess: { line: 'Somewhere', approx: true },
                                            pickups: [{ at: { lat: 9, lon: 9 }, approx: true }] });
  eq('...and an approximate point in a record changes nothing',
     P.strategyOrders([tRun], [recApprox], null), P.strategyOrders([tRun], [rec1], null));
  // Fixes along a line of latitude, ten seconds apart, 150 m a step: 1.5 km
  // from the Took to the end. A gap past SPELL_GAP_S in the log is no figure.
  var fx0 = [], tk = tRun.tookAt / 1000;
  for (var fi = 0; fi <= 10; fi++) fx0.push([tk + fi * 10, BASE.lat, BASE.lon + fi * 150 / (111320 * Math.cos(BASE.lat * Math.PI / 180))]);
  var mb = P.milesBetween(fx0, tRun.tookAt, tRun.tookAt + 100000);
  ok('the GPS log\'s miles from Took to end, a step at a time (' + mb + ')', Math.abs(mb - 1500 / 1609.344) < 0.01);
  var fxGap = fx0.slice(0, 2).concat(fx0.slice(9).map(function (f) { return [f[0] + P.SPELL_GAP_S, f[1], f[2]]; }));
  eq('...none where the log has a gap', P.milesBetween(fxGap, tRun.tookAt, tRun.tookAt + (100 + P.SPELL_GAP_S) * 1000), null);
  eq('...and with no record, the log gives a timed order its miles',
     P.strategyOrders([Object.assign({}, tRun, { endedAt: tRun.tookAt + 100000 })], [], fx0)[0].milesFrom, 'log');
  eq('no dropoff text reaches the Strategy tab', /742 Ombre|Larkspur/.test(STRATEGY_OF(pageW)), false);

  // Card vs paid (8 Nov 2026; the owner: "compare what uber actually paid
  // compared to the expected pay of the order"): /api/earnings' trips, read
  // off uploaded screenshots and matched to orders, through strategy.js's
  // cardVsPaid and drawn under the Strategy tab's actuals. Invented trips:
  // two matched and settled at Pretend Pizza, one with its tip processing.
  function earnedE(key, card, paid, tip, h) {
    return { kind: 'earning', key: key, at: 1, app: 'uber', date: '2026-03-03', finishedAt: h + ':30',
             amount: paid, tip: tip, tipStatus: tip === 'processing' ? 'pending' : 'settled',
             pickup: { name: 'Pretend Pizza' }, match: { status: 'matched', offer: key, tookAt: 1, cardPay: card } };
  }
  var eIn = [earnedE('e1', 7, 9, 2, 19), earnedE('e2', 8, 11, 3, 20), earnedE('e3', 6, 6, 'processing', 20)];
  var repE = P.analyse(wRows, wTaken, [], function () { return null; },
                       { now: 0, spells: wSpells, cellTown: wTown, earnings: eIn });
  var pageE = P.html(repE);
  eq('card vs paid: the report\'s is strategy.js\'s cardVsPaid over the trips the server matched (one computation)',
     repE.strategy.paid, S.cardVsPaid(eIn));
  ok('...drawn in the Strategy tab under the actuals, by app, block and restaurant, with n and thin marked',
     /<h3 id="s-paid">Card vs paid<\/h3>/.test(STRATEGY_OF(pageE))
     && STRATEGY_OF(pageE).indexOf('id="s-actual"') < STRATEGY_OF(pageE).indexOf('id="s-paid"')
     && /By restaurant \(as the app names it\)/.test(pageE) && /<tr class="thinrow"><td>Pretend Pizza<\/td><td>2<\/td>/.test(pageE));
  ok('...the tip still processing left out and said', /<b>1<\/b> with a tip still processing are left out/.test(pageE));
  ok('...its line among the tab\'s lines, on the page', repE.strategy.lines.some(function (l) {
    return l.indexOf('Card against what the app paid: over 2 matched orders (1 more with a tip still processing') === 0
      && pageE.indexOf(esc0(l)) >= 0; }));
  ok('...with no trips uploaded, one sentence', /No earnings screenshots have been uploaded yet/.test(
    P.html(P.analyse(wRows, wTaken, [], function () { return null; }, { now: 0, earnings: [] }))));
  eq('...and a report with no earnings handed (an older server) has no such part', /id="s-paid"/.test(pageW), false);

  // Uber's acceptance rate (15 Nov 2026; the owner: Gold needs 25%):
  // strategy.js section 6 through the Strategy tab, with the goal and Uber's
  // own figures the offers page saved (/api/gold). Every card here made
  // Uber's, tagged Exclusive; one computation, so the report's gold is the
  // module's over the same rows and takes.
  var uRows = wRows.map(function (o) { return Object.assign({}, o, { app: 'uber', exclusive: true }); });
  var goldSet = { goal: 0.3, uber: { requests: 100, accepted: 22, declined: 78, last10: 3, read: 'typed' } };
  var repG = P.analyse(uRows, wTaken, [], function () { return null; }, { now: 0, gold: goldSet });
  var pageG = P.html(repG);
  eq('gold: the report\'s acceptance figures are strategy.js\'s (one computation)',
     [repG.strategy.gold.rig, repG.strategy.gold.uber, repG.strategy.gold.goal],
     (function (g) { return [g.rig, g.uber, g.goal]; }(S.analyse({ offers: uRows, orders: P.strategyOrders(wTaken, [], null),
                                                              gold: goldSet }).gold)));
  ok('...its lines on the Strategy tab: as the rig saw it, Uber\'s typed figures, the goal set, Uber Pro\'s own terms',
     /Uber acceptance, as the rig saw it: accepted/.test(STRATEGY_OF(pageG))
     && STRATEGY_OF(pageG).indexOf(esc0("Uber's own screen (typed): 22 of 100 exclusive requests (22%), 78 declined")) >= 0
     && /The goal is 30%/.test(STRATEGY_OF(pageG)) && STRATEGY_OF(pageG).indexOf(esc0("Check Uber Pro's own terms")) >= 0);
  ok('...and Uber\'s curve with the share each line kept, under the curve\'s own points',
     /<h3 id="s-gold">Uber acceptance — the line that keeps 30%<\/h3>/.test(STRATEGY_OF(pageG))
     && STRATEGY_OF(pageG).indexOf('id="s-points"') < STRATEGY_OF(pageG).indexOf('id="s-gold"')
     && /requests at or above it/.test(STRATEGY_OF(pageG)) && /Not a rule/.test(STRATEGY_OF(pageG)));
  function STRATEGY_OF(page) {
    var a = page.indexOf('<section data-tab="strategy">');
    return a < 0 ? '' : page.slice(a, page.indexOf('</section>', a));
  }

  /* --- the layout of 7 Nov 2026: an Overview, the tabs grouped by question --- */
  //
  // The owner: "consider how the page and tabs are laid out, is there a
  // better format for all this information?" Reorganised, not cut: every tab
  // and every hash the page had is still there, the Overview only picks
  // figures out of the report object (never works one out), and the Targets
  // text stays advice.js's word for word.

  function SECTION_OF(page, id) {
    var a = page.indexOf('<section data-tab="' + id + '"');
    return a < 0 ? '' : page.slice(a, page.indexOf('</section>', a));
  }
  var OLD_TABS = ['targets', 'strategy', 'best', 'places', 'restaurants', 'map', 'towns', 'grid', 'after', 'takes', 'apps',
                  'ppm', 'waits', 'strand', 'busy', 'stack', 'quiet', 'trend', 'coverage', 'method'];
  ok('every tab the page ever had is still a button and a section, so every old #hash still opens one',
     OLD_TABS.every(function (t) {
       return pageW.split('<button type="button" data-tab="' + t + '">').length === 2
         && pageW.split('<section data-tab="' + t + '"').length === 2;
     }));
  eq('the groups, in order, each tab in exactly one', [P.GROUPS.map(function (g) { return g[1]; }),
     P.TABS.map(function (t) { return t[0]; }).sort()],
     // ...and the Waited tab (the Trends round, Nov 2026), When & where (18 Nov) and Offers
     // around you (19 Nov), in Where & when.
     [['Overview', 'What to take', 'Where & when', 'Record'],
      ['overview', 'waited', 'whenwhere', 'around'].concat(OLD_TABS).sort()]);
  ok('...What to take holds Strategy and Targets; Where & when the places, map, towns, grid and restaurants; Record Best offers',
     ['strategy', 'targets'].every(function (t) { return groupOfTab(t) === 'take'; })
     && ['places', 'map', 'towns', 'grid', 'restaurants'].every(function (t) { return groupOfTab(t) === 'where'; })
     && groupOfTab('best') === 'record');
  function groupOfTab(t) {
    return P.GROUPS.filter(function (g) { return g[2].some(function (x) { return x[0] === t; }); }).map(function (g) { return g[0]; })[0];
  }
  var secOrder = [];
  pageW.replace(/<section data-tab="([a-z]+)"/g, function (m0, id) { secOrder.push(id); return m0; });
  eq('the sections are written in the nav\'s order, the Overview first', secOrder, P.TABS.map(function (t) { return t[0]; }));
  ok('a bare address opens the Overview: the script\'s fallback is overview, and targets is nobody\'s default now',
     /if \(!groupOf\(id\)\) id = 'overview';/.test(pageW) && /showTab\('overview'\)/.test(pageW) && !/\|\| 'targets'\)/.test(pageW));
  ok('...and the address is read on every change, not only at load, so a link inside the page opens its tab',
     /addEventListener\('hashchange', route\)/.test(pageW));

  var ov = SECTION_OF(pageW, 'overview'), sW = repW.strategy;
  ok('the Overview leads with the Strategy tab\'s own sentence on the best line, word for word',
     sW.lines.filter(function (l) { return /^Holding out for/.test(l); }).every(function (l) { return ov.indexOf(esc0(l)) >= 0; }));
  var cvW = sW.curve;
  ok('...its tiles carry the best line, the flat range round it and the $/hr on shift, each with its n (' + (cvW.best && cvW.best.T) + ')',
     cvW.best && ov.indexOf('$' + cvW.best.T + '+<small>/hr</small>') >= 0
     && ov.indexOf('flat from $' + cvW.best.from + ' to $' + cvW.best.to) >= 0
     && ov.indexOf('$' + cvW.best.value.toFixed(2)) >= 0 && ov.indexOf('n=' + cvW.best.n + ' offers at $' + cvW.best.T + '+') >= 0);
  ok('...offers per free hour, card against actual and the typical offer, from strategy.js\'s own rows',
     ov.indexOf('>' + sW.seen.all.perFreeHour.toFixed(1) + '<') >= 0
     && ov.indexOf('>' + sW.actual.all.ratio.toFixed(2) + '×<') >= 0
     && ov.indexOf('n=' + sW.actual.all.timed + ' timed orders') >= 0
     && ov.indexOf('$' + sW.seen.all.ph.p50.toFixed(2)) >= 0);
  ok('...the record\'s thin warning in the Strategy tab\'s words, and when the report was made',
     /class="tile warn"/.test(ov) && ov.indexOf('How far to trust it') >= 0 && /made \d{4}-\d\d-\d\d \d\d:\d\d UTC/.test(ov));
  ok('...the Targets tab\'s town lines, word for word', repW.targets.lines.areas.every(function (l) { return ov.indexOf(esc0(l)) >= 0; }));
  ok('...and the banner, whole, under "Read before the numbers" — said once on the page, not on every tab',
     /Read before the numbers<\/h3><\/summary><div class="banner"><p><b>Offered, not earned\.<\/b>/.test(ov)
     && pageW.split('It ranks only places near where you already wait.').length === 2
     && /<p class="strip" id="strip"><b>Offered, not earned<\/b>; only places near where you wait;/.test(pageW));
  var hrefs = [];
  ov.replace(/href="#([^"]+)"/g, function (m0, h) { hrefs.push(h); return m0; });
  var idsInSections = [];
  pageW.replace(/<section data-tab="[a-z]+"[\s\S]*?<\/section>/g, function (sec) {
    sec.replace(/ id="([^"]+)"/g, function (m0, id) { idsInSections.push(id); return m0; });
    return sec;
  });
  var tabIds = P.TABS.map(function (t) { return t[0]; });
  ok('every link on the Overview opens a tab, or a part inside one (' + hrefs.length + ' links)', hrefs.length > 20
     && hrefs.every(function (h) { return tabIds.indexOf(h) >= 0 || idsInSections.indexOf(h) >= 0; }));
  var foldIds = [];
  pageW.replace(/<details class="fold" id="([^"]+)" open>/g, function (m0, id) { foldIds.push(id); return m0; });
  ok('the long tables sit in folds, open as written (a laptop, or no script), each id once (' + foldIds.length + ')',
     foldIds.length > 30 && foldIds.every(function (id, i) { return foldIds.indexOf(id) === i; })
     && !/<details class="fold"(?! id="[^"]+" open>)/.test(pageW));
  var stratW = STRATEGY_OF(pageW);
  // Sixteen tables as before, each a table or, with no rows, "None.", the
  // two the good offers passed on added under the curve, and the three of
  // rush against quiet hours after the $/mi curve (twenty-one).
  eq('...not one of the Strategy tab\'s sixteen tables is gone, and the passed-on two and the quiet-hours three are there',
     (stratW.split('<table>').length - 1) + (stratW.split('<p class="note">None.</p>').length - 1), 21);
  // Rush against quiet hours (strategy.js section 8): worked there over the
  // report's offers and takes, only drawn here, straight after the $/mi
  // curve it reads against, saying it is reading only.
  var qW = repW.strategy.quiet;
  eq('rush against quiet hours: strategy.js\'s, over the report\'s offers and takes (one computation)',
     [qW.split, qW.parts, qW.lines], [sOwn.quiet.split, sOwn.quiet.parts, sOwn.quiet.lines]);
  ok('...drawn after the $/mi curve and before what offers look like, its lines word for word',
     /<h3 id="s-quiet">Rush vs quiet hours: \$\/hr line against \$\/mi line<\/h3>/.test(stratW)
     && stratW.indexOf('id="s-mile"') < stratW.indexOf('id="s-quiet"') && stratW.indexOf('id="s-quiet"') < stratW.indexOf('id="s-seen"')
     && qW.lines.length > 1 && qW.lines.every(function (l) { return stratW.indexOf(esc0(l)) >= 0; }));
  ok('...saying it is reading only and that the Settled refusals stand',
     /<b>Reading only\.<\/b>/.test(stratW) && /stay refused \(AUDITS\.md, Settled\) unless you revisit them with this evidence/.test(stratW));
  ok('...with the split hour by hour and card against real folded under it',
     stratW.indexOf('id="s-quiet-hours"') > stratW.indexOf('id="s-quiet"') && stratW.indexOf('id="s-quiet-card"') > 0
     && qW.split.byHour.every(function (h) { return stratW.indexOf('<td>' + h.part + '</td>') >= 0; }));
  // The good offers passed on (strategy.js section 7): under the curve's
  // points, ahead of Gold and the slices, worked by strategy.js and only
  // drawn here — every block's bar line says its counts as strategy.js has them.
  var pW = repW.strategy.passed;
  eq('the good offers passed on: strategy.js\'s, over the report\'s offers and takes (one computation)',
     [pW.cut, pW.all, pW.waits], [sOwn.passed.cut, sOwn.passed.all, sOwn.passed.waits]);
  eq('F4: section 7 and When & where read one ruler, worked out once over the report\'s offers, said over its days',
     [repW.strategy.passed.tops.map(function (t) { return t.cut; }), repW.whenwhere.cuts, pW.report, pW.n, pW.days,
      repW.whenwhere.offers], [repW.whenwhere.cuts, P.reportRulers(wRows).cuts, true, P.reportRulers(wRows).n, repW.outings,
      P.reportRulers(wRows).n]);
  ok('P1: the heading is "Good offers not taken on the record", and no answer is its own count ahead of let go',
     /<h3 id="s-passed">Good offers not taken on the record<\/h3>/.test(stratW)
     && pW.byBlock.every(function (g) { return stratW.indexOf(' · no answer ' + g.unanswered + ' · let go ' + g.passed) >= 0; })
     && stratW.indexOf('<th>no answer</th><th>let go</th>') >= 0);
  eq('F5: strategyOrders carries the drop row\'s `by`, so section 7 can leave a Took taken back out of what was taken',
     P.strategyOrders([{ id: 'tb', tookAt: at(3, 18), endedAt: at(3, 18, 5), by: 'offers' }], [], null).map(function (o) {
       return o.by; }), ['offers']);
  ok('R3: the page\'s data carries no list of every wait (nothing reads it), the analysis still does',
     Array.isArray(pW.waits.minutes.good) && pageW.indexOf('"minutes":{"good"') < 0);
  ok('...drawn under the curve\'s points and ahead of the slices, a bar line per block with its counts',
     stratW.indexOf('id="s-points"') < stratW.indexOf('id="s-passed"')
     && stratW.indexOf('id="s-passed"') < stratW.indexOf('id="s-slices"')
     && pW.byBlock.length > 0 && pW.byBlock.every(function (g) {
       return stratW.indexOf('<div class="pname">' + esc0(g.name) + '</div>') >= 0
         && stratW.indexOf(g.good + ' good · took ' + g.taken) >= 0;
     }));
  ok('...saying what taken and busy mean, that silence is never an accept, and that it is history, not advice',
     /silence is never an accept/.test(stratW) && /History, not advice/.test(stratW)
     && /<b>Busy<\/b>: it came\s+inside an order/.test(stratW.replace(/\s+/g, ' ')));
  ok('the curve is drawn twice: wide for a laptop, small for a phone and the Overview',
     /<div class="plot wide"><svg viewBox="0 0 640 260"/.test(stratW) && /<div class="plot small"><svg viewBox="0 0 360 220"/.test(stratW)
     && /<svg viewBox="0 0 360 220"/.test(ov));
  var blk = P.blockChart(sW.slices.block);
  eq('time of day: a bar per block with a curve, labelled with its line and n, and a tick for taking everything',
     [(blk.match(/<rect /g) || []).length, (blk.match(/<line /g) || []).length,
      sW.slices.block.filter(function (b) { return b.drawn && b.best; }).every(function (b) {
        return blk.indexOf('$' + b.best.value.toFixed(2) + '/hr at $' + b.best.T + '+ · n=' + b.offers) >= 0; })],
     [sW.slices.block.length, sW.slices.block.filter(function (b) { return typeof b.everything.gross === 'number'; }).length, true]);
  var thinBlock = P.blockChart([{ name: '6–9am', drawn: false, best: null, offers: 3, days: 1, everything: { gross: null } }]);
  ok('...a block under its floors gets a dashed outline and its counts, never a bar', /stroke-dasharray="3 3"/.test(thinBlock)
     && /too few for a curve · n=3 seen free · 1 days/.test(thinBlock) && !/fill="var\(--up\)"/.test(thinBlock));
  ok('...and is drawn on the Overview and the Strategy tab alike', ov.indexOf(blk) >= 0 && stratW.indexOf(blk) >= 0);
  ok('a row under its floor is muted in the Strategy tables (thin points, slices with no curve)',
     /<tr class="thinrow"><td>\$\d+\.00<\/td>/.test(stratW));
  var repEmpty = P.analyse([], [], [], function () { return null; }, { now: 0 });
  var pageEmpty = P.html(repEmpty);
  ok('an empty record still builds an Overview, saying there is nothing yet rather than throwing',
     /<section data-tab="overview">/.test(pageEmpty) && /not enough record for a curve yet/.test(pageEmpty));
  ok('...and its script still parses', (function () {
    try { new Function(pageEmpty.split('<script>\n')[1].split('\n</script>')[0]); return true; } catch (e) { return false; }
  }()));
  ok('no dropoff text reaches the Overview', !/742 Ombre|Larkspur/.test(ov));

  /* ...and in a real browser, where it is wanted most: the hashes, the
   * groups, the Hours picker, the folds at phone width. Skipped (said, not
   * failed) where playwright cannot be had, as the browser suites skip. */
  await (async function browser() {
    var pw = null;
    try { pw = require('playwright'); } catch (e) { pw = null; }
    if (!pw) { console.log('(the browser checks of the layout skipped: no playwright)'); return; }
    var b = null;
    try { b = await pw.chromium.launch(); } catch (e) { b = null; }
    if (!b) { console.log('(the browser checks of the layout skipped: no chromium)'); return; }
    var dir = fs.mkdtempSync(path.join(os.tmpdir(), 'places-layout-'));
    var file = path.join(dir, 'index.html');
    fs.writeFileSync(file, pageW);
    var errors = [];
    async function look(width, hash) {
      var pg = await b.newPage({ viewport: { width: width, height: 800 } });
      pg.on('pageerror', function (e) { errors.push(String(e)); });
      // Offline: Leaflet's CDN is refused, as on a NucBox with no internet.
      await pg.route(/^https?:\/\//, function (rt) { rt.abort(); });
      await pg.goto('file://' + file + hash);
      var got = await pg.evaluate(function () {
        function shown() {
          return Array.prototype.filter.call(document.querySelectorAll('section[data-tab]'), function (s) { return !s.hidden; })
            .map(function (s) { return s.getAttribute('data-tab'); });
        }
        var de = document.documentElement;
        var g = document.querySelector('#groups button[aria-selected="true"]');
        return { shown: shown(), group: g && g.getAttribute('data-group'), hours: !document.getElementById('hoursBar').hidden,
                 tabsRow: !document.getElementById('tabs').hidden, sideways: de.scrollWidth > de.clientWidth,
                 groupsFit: document.getElementById('groups').scrollWidth <= document.getElementById('groups').clientWidth,
                 blocksOpen: document.getElementById('s-blocks').open, pointsOpen: document.getElementById('s-points').open };
      });
      // A link inside the page: the hash changes and its tab opens in place.
      await pg.evaluate(function () { location.hash = '#best'; });
      await pg.waitForTimeout(50);
      got.afterLink = await pg.evaluate(function () {
        return Array.prototype.filter.call(document.querySelectorAll('section[data-tab]'), function (s) { return !s.hidden; })
          .map(function (s) { return s.getAttribute('data-tab'); });
      });
      await pg.close();
      return got;
    }
    try {
      var bare = await look(375, ''), tgt = await look(375, '#targets'), str = await look(1280, '#strategy');
      var deep = await look(375, '#s-blocks'), junk = await look(375, '#no-such-tab'), plc = await look(375, '#places');
      eq('[browser] a bare address opens the Overview, its group chosen, no tab row and no Hours picker',
         [bare.shown, bare.group, bare.tabsRow, bare.hours], [['overview'], 'overview', false, false]);
      eq('[browser] #targets and #strategy still open their tabs, in What to take', [tgt.shown, tgt.group, str.shown, str.group],
         [['targets'], 'take', ['strategy'], 'take']);
      eq('[browser] #places opens Places with the Hours picker, which reaches it', [plc.shown, plc.group, plc.hours],
         [['places'], 'where', true]);
      eq('[browser] #s-blocks opens the Strategy tab with that fold opened, even on a phone where the folds start shut',
         [deep.shown, deep.blocksOpen, deep.pointsOpen], [['strategy'], true, false]);
      eq('[browser] ...on a laptop the folds are open as written', [str.blocksOpen, str.pointsOpen], [true, true]);
      eq('[browser] an unknown hash is the Overview', junk.shown, ['overview']);
      eq('[browser] a hash changed after load opens its tab in place (the Overview\'s links)', bare.afterLink, ['best']);
      ok('[browser] at 375px no page-wide sideways scroll, and the four groups fit the row whole',
         [bare, tgt, deep, plc].every(function (x) { return !x.sideways && x.groupsFit; }) && !str.sideways);
      eq('[browser] ...and no script error, offline', errors, []);
    } finally {
      await b.close();
      fs.rmSync(dir, { recursive: true, force: true });
    }
  }());

  /* --- does top-10% share differ by area? --- */

  function shareWorld(seed, boost) {
    var Rs = rng(seed), rows2 = [];
    ['Aster', 'Briar', 'Clove'].forEach(function (town, ti2) {
      for (var k5 = 0; k5 < 80; k5++) {
        var o5 = card({ id: town + k5, at: at(2 + k5 % 3, [16, 19, 22][k5 % 3], k5 % 60),
                        perHour: 12 + Rs() * 20 + (ti2 === 0 && Rs() < boost ? 25 : 0) });
        o5.town = town;
        rows2.push(o5);
      }
    });
    return rows2;
  }
  var flatS = shareWorld(11, 0), tf = P.tiersOf(flatS).of;
  var st0 = P.shareTest(flatS, function (o) { return o.town; }, tf);
  ok('top-10% share, no effect: not significant (p = ' + st0.p + '), nothing coloured', st0.p >= 0.05 && !st0.significant
     && st0.groups.every(function (g) { return !g.beats; }));
  var boosted = shareWorld(11, 0.3), tb = P.tiersOf(boosted).of;
  var st1 = P.shareTest(boosted, function (o) { return o.town; }, tb);
  ok('...strong effect: significant (p = ' + st1.p + ')', st1.significant);
  eq('...the one with more top offers alone is coloured, above', st1.groups.filter(function (g) { return g.beats; })
     .map(function (g) { return [g.name, g.clear]; }).filter(function (x) { return x[1] === 'above'; }), [['Aster', 'above']]);
  ok('...its score is its share less the others\' in the same hours, interval clear of zero',
     st1.groups[0].name === 'Aster' && st1.groups[0].sci[0] > 0 && Math.abs(st1.groups[0].top10 - st1.groups[0].expect - st1.groups[0].score) < 0.011);
  // The hour in a place's clothes: late pays more, one town only late. Tiers
  // are per block, so the shares are the same.
  var hourS = [];
  for (var k6 = 0; k6 < 60; k6++) {
    var oN = card({ id: 'hn' + k6, at: at(2 + k6 % 3, 1, k6), perHour: 30 + (k6 * 7) % 20 }); oN.town = 'Owl';
    var oD = card({ id: 'hd' + k6, at: at(2 + k6 % 3, 16, k6), perHour: 10 + (k6 * 7) % 20 }); oD.town = 'Lark';
    var oM = card({ id: 'hm' + k6, at: at(2 + k6 % 3, k6 % 2 ? 1 : 16, k6), perHour: (k6 % 2 ? 30 : 10) + (k6 * 3) % 20 }); oM.town = 'Even';
    hourS.push(oN, oD, oM);
  }
  var stH = P.shareTest(hourS, function (o) { return o.town; }, P.tiersOf(hourS).of);
  ok('...the hour held: a town seen only late is not "more top offers" (p = ' + stH.p + ')', !stH.significant);

  /* --- dead miles after a drop --- */

  var DT = at(5, 20, 0), dFix = [], dTrips = [], dTaken = [], dById = {};
  for (var dd = 0; dd < 12; dd++) {
    var t0d = DT + dd * 3 * 3600000;
    for (var sx = 0; sx <= 600; sx += 10) dFix.push([t0d / 1000 + sx, BASE.lat + 0.01 * sx / 600, BASE.lon]);
    dTrips.push({ at: t0d, town: 'Faketown', cell: 'c1', cellBox: P.cellOf(BASE), offer: { miles: 5 } });
    dTaken.push({ id: 'nx' + dd, tookAt: t0d + 600000 });
    dById['nx' + dd] = { toPickupMiles: dd % 2 ? 1.5 : undefined };
  }
  dTrips.push({ at: DT + 40 * 3600000, town: 'Faketown', cell: 'c1', offer: { miles: 5 } });   // no next Took: censored
  P.deadOf(dTrips, dTaken, dById, dFix);
  var dRow = P.deadTable(dTrips, 'town', function (k) { return k; }, 'town').rows[0];
  var leg = MV.crowMiles(BASE, off(0.01, 0));
  eq('dead miles: trips, measured, GPS miles to the next Took, the printed to-pickup', [dRow.trips, dRow.measured,
     Math.abs(dRow.gpsMi - leg) < 0.01, dRow.toPickup, dRow.toPickupN], [13, 12, true, 1.5, 6]);
  ok('...unpaid share is dead over dead plus the delivered trips\' card miles (' + dRow.unpaid + ')',
     Math.abs(dRow.unpaid - (12 * leg + 9) / (12 * leg + 9 + 60)) < 0.01);
  ok('...the 40-minute silence and the run past ' + P.DEAD_MAX_MIN + ' min are not counted', dTrips[12].dead.censored);
  var dCell = P.deadTable(dTrips.slice(0, 5).concat(dTrips.slice(12)), 'cell', function (k) { return k; }, 'cell');
  eq('...a dropoff cell under ' + P.DROP_MIN_N + ' measured trips is not named, only counted', [dCell.rows.length, dCell.thinCount],
     [0, 1]);

  /* --- offer size bands --- */

  var zRows = [];
  [2, 6, 10, 14].forEach(function (mi2, bi) {
    for (var zz = 0; zz < 12; zz++) {
      var oz = card({ id: 'z' + bi + '-' + zz, at: at(2 + zz % 3, 19, zz), miles: mi2, pay: 4 * mi2, perHour: 10 + 5 * bi + zz % 3 });
      oz.town = 'Faketown';
      zRows.push(oz);
    }
  });
  var zt = P.sizeTable(zRows, function (o) { return o.town; }, function (k) { return k; }, 'town', P.tiersOf(zRows).of);
  eq('size bands by card miles: every row per band, its n, median $/hr and $/mi', zt.rows.filter(function (r2) {
    return r2.name === 'every town'; }).map(function (r2) { return [r2.band, r2.n, r2.median, r2.ppm]; }),
     [['short, under 4 mi', 12, 11, 4], ['medium, 4–8 mi', 12, 16, 4], ['long, 8–12 mi', 12, 21, 4], ['12 mi and over', 12, 26, 4]]);
  ok('...and per town, with a P90 and a top-10% share', zt.rows.filter(function (r2) { return r2.name === 'Faketown'; }).length === 4
     && zt.rows.every(function (r2) { return typeof r2.p90 === 'number'; }));

  /* --- the command, end to end: --streets, --waits, the stdout --- */

  await (async function endToEnd() {
    var http2 = require('http');
    var jrows = [];
    for (var e = 0; e < 40; e++) jrows.push(card({ id: 'e' + e, at: at(2 + e % 3, 19, e), pickup: 'Larkspur Ct & Ombre Rd, Faketown', perHour: 10 + e }));
    var mainJ = { count: 40, total: 40, truncated: false, waits: [], taken: [], offers: jrows };
    var rigJ = { count: 0, total: 0, truncated: false, waits: [{ name: 'Fernbrook Grill', n: 4, medianMin: 6.5 }], taken: [], offers: [] };
    // ...and the trips read off its uploaded earnings screenshots (server.js
    // /api/earnings): two, both matched.
    var mainE = [{ kind: 'earning', key: 'm1', at: 1, app: 'uber', date: '2026-03-02', finishedAt: '19:30', amount: 9,
                   tip: 2, tipStatus: 'settled', match: { status: 'matched', offer: 'e0', tookAt: 1, cardPay: 7 } },
                 { kind: 'earning', key: 'm2', at: 1, app: 'uber', date: '2026-03-03', finishedAt: '19:30', amount: 5,
                   tipStatus: 'none', match: { status: 'none' } }];
    function server(handler) {
      return new Promise(function (ok3) {
        var sv = http2.createServer(handler);
        sv.listen(0, '127.0.0.1', function () { ok3(sv); });
      });
    }
    var srvM = await server(function (req, res) {
      if (/^\/api\/journal/.test(req.url)) { res.writeHead(200); res.end(JSON.stringify(mainJ)); return; }
      if (/^\/api\/earnings\?/.test(req.url)) { res.writeHead(200); res.end(JSON.stringify({ ok: true, entries: mainE })); return; }
      if (/^\/api\/gold$/.test(req.url)) {
        res.writeHead(200);
        res.end(JSON.stringify({ ok: true, settings: { goal: 0.3, uber: { requests: 100, accepted: 22, declined: 78, last10: 3,
                                                                          read: 'screenshot' } } }));
        return;
      }
      if (/^\/api\/nbx$/.test(req.url)) { res.writeHead(200); res.end(JSON.stringify({ ok: true, search: false, streets: false, route: false })); return; }
      if (/^\/api\/streets$/.test(req.url)) { res.writeHead(200); res.end(JSON.stringify({ ok: true, loaded: true })); return; }
      if (/^\/api\/streets\/cross/.test(req.url)) {
        res.writeHead(200);
        res.end(JSON.stringify({ ok: true, a: { names: ['Larkspur Ct'] }, b: { names: ['Ombre Rd'] }, cutAt: null,
                                 meets: [{ lat: BASE.lat + 0.01, lon: BASE.lon + 0.01, n: 1, spanM: 20 }] }));
        return;
      }
      if (/^\/search/.test(req.url)) { res.writeHead(200); res.end('[]'); return; }
      res.writeHead(404); res.end('{}');
    });
    var srvR = await server(function (req, res) {
      if (/^\/api\/journal/.test(req.url)) { res.writeHead(200); res.end(JSON.stringify(rigJ)); return; }
      res.writeHead(404); res.end('{}');
    });
    var bM = 'http://127.0.0.1:' + srvM.address().port, bR = 'http://127.0.0.1:' + srvR.address().port;
    var tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'places-e2e-'));
    var outs = [], logA = console.log, errA = console.error;
    console.log = function (x) { outs.push(String(x)); };
    console.error = function () {};
    try {
      await P.main([bM, '--out', path.join(tmp, 'out'), '--cache', path.join(tmp, 'cache.json'), '--nominatim', bM,
                    '--waits', bR, '--gap', '0']);
    } finally { console.log = logA; console.error = errA; }
    var said = outs.join('\n');
    ok('end to end: the street index is found and said, even with --nominatim', /street index: http:\/\/127\.0\.0\.1:\d+\/api\/streets \(the server's own index\)/.test(said));
    ok('...the corners are placed at corner level', /placed at corner level: 40/.test(said));
    ok('...the store waits came from --waits, the main source having none', new RegExp('store waits: 1 from ' + bR.replace(/\./g, '\\.')).test(said));
    ok('...the thresholds are printed', /Top-tier thresholds[^\n]*\n  6–9pm: top 25% >= \$\d/.test(said));
    ok('...and the share tests', /Top-10% share, Towns: /.test(said));
    ok('...the earnings uploaded to the source are read and counted', /earnings: 2 trips read off uploaded screenshots/.test(said));
    var page2 = fs.readFileSync(path.join(tmp, 'out', 'index.html'), 'utf8');
    ok('...the page\'s script parses, and the new CSVs are written', (function () {
      try { new Function(page2.split('<script>\n')[1].split('\n</script>')[0]); } catch (e2) { return false; }
      return ['top_share_tests.csv', 'coverage_levels.csv', 'good_towns.csv', 'waiting_towns.csv', 'dead_miles_towns.csv',
              'size_restaurants.csv', 'strategy_curve.csv'].every(function (f3) { return fs.existsSync(path.join(tmp, 'out', f3)); });
    }()));
    var noBom = fs.readdirSync(path.join(tmp, 'out')).filter(function (f3) {
      return /\.csv$/.test(f3) && fs.readFileSync(path.join(tmp, 'out', f3), 'utf8').charAt(0) !== '﻿';
    });
    eq('[csv] ...every CSV written starts with the BOM, so Excel reads "6–9pm" as written', noBom, []);
    ok('...and drawn as the Strategy tab\'s card vs paid', /<h3 id="s-paid">Card vs paid<\/h3>/.test(page2)
       && /over 1 matched order/.test(page2));
    ok('...the Gold card\'s goal and Uber\'s figures are read from the source (/api/gold) for the acceptance lines',
       page2.indexOf(esc0("Uber's own screen (screenshot): 22 of 100")) >= 0 && /The goal is 30%/.test(page2));
    ok('...the cache holds the street index\'s answer', /\/cross\?/.test(fs.readFileSync(path.join(tmp, 'cache.json'), 'utf8')));
    // A Nominatim down for the whole run (review, 27 Oct): every pickup
    // unplaced for it, not for where it is. Nothing is written and the run
    // exits 1, so the nightly keeps the old report; --allow-degraded writes.
    var drows = [];
    for (var de = 0; de < 60; de++) {
      drows.push(card({ id: 'd' + de, at: at(2 + de % 3, 19, de), pickup: 'Fernbrook Grill ' + de, perHour: 10 + de }));
    }
    var srvD = await server(function (req, res) {
      if (/^\/api\/journal/.test(req.url)) {
        res.writeHead(200);
        res.end(JSON.stringify({ count: 60, total: 60, truncated: false, waits: [], taken: [], offers: drows }));
        return;
      }
      if (/^\/search/.test(req.url)) { res.writeHead(503); res.end('busy'); return; }
      res.writeHead(404); res.end('{}');
    });
    var bD = 'http://127.0.0.1:' + srvD.address().port;
    async function mainD(extra) {
      var outsD = [];
      console.log = function (x) { outsD.push(String(x)); };
      console.error = function () {};
      process.exitCode = 0;
      var code;
      try {
        await P.main([bD, '--out', path.join(tmp, 'outD'), '--cache', path.join(tmp, 'cacheD.json'), '--nominatim', bD,
                      '--gap', '0'].concat(extra || []));
      } finally { console.log = logA; console.error = errA; code = process.exitCode; process.exitCode = 0; }
      return { code: code, said: outsD.join('\n') };
    }
    var dRun = await mainD();
    ok('a Nominatim down for the run: nothing written, exit 1, and stdout says why (' + dRun.code + ')',
       dRun.code === 1 && !fs.existsSync(path.join(tmp, 'outD', 'index.html'))
       && /NOT WRITTEN: \d+ of \d+ fresh NucBox questions went unanswered/.test(dRun.said)
       && /--allow-degraded/.test(dRun.said));
    ok('...nor its failures cached', !/Fernbrook/.test(fs.existsSync(path.join(tmp, 'cacheD.json'))
       ? fs.readFileSync(path.join(tmp, 'cacheD.json'), 'utf8') : ''));
    var dAllow = await mainD(['--allow-degraded']);
    ok('...and with --allow-degraded it is written, said degraded',
       !dAllow.code && fs.existsSync(path.join(tmp, 'outD', 'index.html'))
       && /DEGRADED, written anyway \(--allow-degraded\)/.test(dAllow.said));
    ok('--allow-degraded parses', P.parseArgs(['--allow-degraded']).allowDegraded === true
       && P.parseArgs([]).allowDegraded === false);
    srvD.close();
    srvM.close(); srvR.close();
  }());

  /* --- the nightly refresh --- */

  await (async function nightly() {
    var http = require('http');
    var cpN = require('child_process');
    var tmpHome = fs.mkdtempSync(path.join(os.tmpdir(), 'places-nightly-'));
    var bin = path.join(tmpHome, 'bin');
    fs.mkdirSync(bin);
    var calls = path.join(tmpHome, 'calls.log');
    // Fake ssh and rsync: they say what they were asked, and "copy" one log.
    // (...and each word apart, in <>, to tell a path with a space from two words.)
    var sshArgs = path.join(tmpHome, 'ssh-args.log');
    fs.writeFileSync(path.join(bin, 'ssh'), '#!/bin/sh\necho "ssh $*" >> "' + calls + '"\n'
                     + 'printf "<%s>" "$@" >> "' + sshArgs + '"\necho >> "' + sshArgs + '"\n'
                     + 'exit ${FAKE_SSH_STATUS:-0}\n');
    fs.writeFileSync(path.join(bin, 'rsync'), '#!/bin/sh\necho "rsync $*" >> "' + calls + '"\n'
                     + 'for a; do last="$a"; done\ntouch "$last/2026-03-03_1900.jsonl"\nexit 0\n');
    // A node that writes half a page and fails.
    fs.writeFileSync(path.join(bin, 'halfnode'), '#!/bin/sh\nwhile [ "$1" != "--out" ]; do shift; done\n'
                     + 'mkdir -p "$2"; printf "<!doctype html><html><body>half" > "$2/index.html"; exit 1\n');
    ['ssh', 'rsync', 'halfnode'].forEach(function (f) { fs.chmodSync(path.join(bin, f), 0o755); });
    var journal = { count: 1, total: 1, truncated: false, waits: [], taken: [],
                    offers: [card({ id: 'only', pickup: 'Nowhere Diner' })] };
    var down = false;
    var srv = http.createServer(function (req, res) {
      if (down) { res.writeHead(500); res.end('{}'); return; }
      if (/^\/api\/journal/.test(req.url)) { res.writeHead(200); res.end(JSON.stringify(journal)); return; }
      if (/^\/api\/nbx$/.test(req.url)) { res.writeHead(200); res.end(JSON.stringify({ search: false, streets: false })); return; }
      if (/^\/search/.test(req.url)) { res.writeHead(200); res.end('[]'); return; }
      res.writeHead(404); res.end('{}');
    });
    await new Promise(function (ok2) { srv.listen(0, '127.0.0.1', ok2); });
    var base = 'http://127.0.0.1:' + srv.address().port;
    var out = path.join(tmpHome, 'places-report');
    function run(extra) {
      var env = Object.assign({}, process.env, { HOME: tmpHome, PATH: bin + ':' + process.env.PATH,
        PLACES_SERVER: base, PLACES_NOMINATIM: base, PLACES_ENV: path.join(tmpHome, 'places.env') }, extra || {});
      return new Promise(function (done) {
        var ch = cpN.spawn('bash', [path.join(__dirname, '..', 'tools', 'places_nightly.sh')], { env: env });
        ch.on('close', function (code) { done(code); });
      });
    }
    // The rig's address only in the config file, as the README says to keep it.
    fs.writeFileSync(path.join(tmpHome, 'places.env'), '# this NucBox only\nRIG_HOST=driver@rig.invalid\n');
    var code1 = await run();
    var log1 = fs.readFileSync(path.join(tmpHome, 'places-report.log'), 'utf8');
    eq('nightly: a good run exits 0', code1, 0);
    ok('...the report is a symlink to its build, with its page and CSVs', fs.lstatSync(out).isSymbolicLink()
       && /Where the good offers start/.test(fs.readFileSync(path.join(out, 'index.html'), 'utf8'))
       && fs.existsSync(path.join(out, 'takes_places.csv')) && fs.existsSync(path.join(out, 'restaurants.csv'))
       && fs.existsSync(path.join(out, 'restaurant_branches.csv')));
    var callsTxt = fs.readFileSync(calls, 'utf8');
    ok('...RIG_HOST came from the config file and was asked first, in batch mode',
       /^ssh -o BatchMode=yes -o ConnectTimeout=10 driver@rig\.invalid true$/m.test(callsTxt));
    ok('...the logs were copied with rsync -a, a timeout and no delete',
       /^rsync -a --timeout=300 -e ssh -o BatchMode=yes -o ConnectTimeout=10 driver@rig\.invalid:gpslog\/ .*\/gpslog\/$/m.test(callsTxt)
       && !/--delete/.test(callsTxt));
    ok('...and the run is logged', /done: /.test(log1));
    // A key of its own for cron (RIG_SSH_KEY), passed to ssh and to rsync's ssh alike.
    fs.writeFileSync(calls, '');
    var servedPage = fs.readFileSync(path.join(out, 'index.html'), 'utf8');
    ok('...and the page it serves links back to the offers page (--back /journal.html)',
       /<header class="head"><p class="back"><a id="toOffers" href="\/journal\.html">◂ Offers<\/a>/.test(servedPage));
    await run({ RIG_SSH_KEY: '/keys/id_nightly', PLACES_BACK: '0' });
    var keyed = fs.readFileSync(calls, 'utf8');
    ok('...PLACES_BACK=0: a build with no link, for a copy to be opened as a file',
       fs.readFileSync(path.join(out, 'index.html'), 'utf8').indexOf('id="toOffers"') < 0);
    ok('...RIG_SSH_KEY is the key ssh and rsync use, and the only one',
       /^ssh -o BatchMode=yes -o ConnectTimeout=10 -i \/keys\/id_nightly -o IdentitiesOnly=yes driver@rig\.invalid true$/m.test(keyed)
       && /^rsync .* -e ssh -o BatchMode=yes -o ConnectTimeout=10 -i \/keys\/id_nightly -o IdentitiesOnly=yes driver@rig/m.test(keyed));
    var first = fs.realpathSync(out);
    var firstPage = fs.readFileSync(path.join(out, 'index.html'), 'utf8');

    // The server down: the run fails, the old report stays, nothing is left behind.
    var builds = fs.readdirSync(out + '.d').length;
    down = true;
    var code2 = await run({ FAKE_SSH_STATUS: '255' });
    eq('a failed run exits non-zero', code2 !== 0, true);
    eq('...and leaves the old report where it was, untouched', [fs.realpathSync(out),
       fs.readFileSync(path.join(out, 'index.html'), 'utf8') === firstPage], [first, true]);
    ok('...says so in the log, and that the rig did not answer', /FAILED: the report did not build/.test(
      fs.readFileSync(path.join(tmpHome, 'places-report.log'), 'utf8'))
       && /the rig did not answer ssh/.test(fs.readFileSync(path.join(tmpHome, 'places-report.log'), 'utf8')));
    eq('...and no half-built folder is kept', fs.readdirSync(out + '.d').length, builds);
    down = false;
    var code3 = await run({ PLACES_NODE: path.join(bin, 'halfnode') });
    ok('a run that wrote half a page and failed is never swapped in', code3 !== 0
       && fs.readFileSync(path.join(out, 'index.html'), 'utf8') === firstPage);
    // A plain folder from before the script is kept aside once, then replaced.
    fs.unlinkSync(out);
    fs.mkdirSync(out);
    fs.writeFileSync(path.join(out, 'index.html'), 'old');
    var code4 = await run({ RIG_HOST: '' });
    ok('a report folder from before the script is moved aside and replaced by the link', code4 === 0
       && fs.lstatSync(out).isSymbolicLink()
       && fs.readdirSync(out + '.d').some(function (n) { return /^before-nightly-/.test(n); }));
    ok('...RIG_HOST set empty in the environment wins over the file', /RIG_HOST not set/.test(
      fs.readFileSync(path.join(tmpHome, 'places-report.log'), 'utf8')));
    await run({ RIG_HOST: '' });
    await run({ RIG_HOST: '' });
    ok('...and only the live build and ' + 2 + ' more are kept', fs.readdirSync(out + '.d').length <= 3);
    // RIG_URL: passed as --waits only when set and the rig answers.
    fs.writeFileSync(path.join(bin, 'argnode'), '#!/bin/sh\necho "node $*" >> "' + calls + '"\nexec node "$@"\n');
    fs.chmodSync(path.join(bin, 'argnode'), 0o755);
    fs.writeFileSync(calls, '');
    await run({ RIG_HOST: '', PLACES_NODE: path.join(bin, 'argnode') });
    var noUrl = fs.readFileSync(calls, 'utf8');
    ok('RIG_URL unset: no --waits', /^node .*places_report\.js/m.test(noUrl) && !/--waits/.test(noUrl));
    fs.writeFileSync(calls, '');
    fs.writeFileSync(path.join(tmpHome, 'places.env'), 'RIG_URL=' + base + '\n');
    await run({ PLACES_NODE: path.join(bin, 'argnode') });
    ok('RIG_URL set in the config file and the rig answering: passed as --waits', new RegExp('--waits ' + base.replace(/\./g, '\\.') + '( |$)', 'm')
       .test(fs.readFileSync(calls, 'utf8')) && /store waits from the rig/.test(fs.readFileSync(path.join(tmpHome, 'places-report.log'), 'utf8')));
    fs.writeFileSync(calls, '');
    await run({ PLACES_NODE: path.join(bin, 'argnode'), RIG_URL: 'http://127.0.0.1:9' });
    ok('...a rig that does not answer: not passed, and said', !/--waits/.test(fs.readFileSync(calls, 'utf8'))
       && /the rig's server did not answer/.test(fs.readFileSync(path.join(tmpHome, 'places-report.log'), 'utf8')));
    // PLACES_RELAY: the NucBox relay the report asks, apart from the journal's server.
    fs.writeFileSync(calls, '');
    await run({ RIG_HOST: '', PLACES_NODE: path.join(bin, 'argnode'), PLACES_RELAY: 'http://127.0.0.1:9' });
    ok('PLACES_RELAY is passed as --relay', /--relay http:\/\/127\.0\.0\.1:9( |$)/m.test(fs.readFileSync(calls, 'utf8')));
    // (review, 27 Oct) A key path with a space is one word to ssh, and quoted
    // for rsync's ssh; a RIG_GPSLOG with no trailing slash copies the folder's
    // logs, not the folder; a RIG_HOST starting with '-' is never handed to ssh.
    fs.writeFileSync(path.join(tmpHome, 'places.env'), 'RIG_HOST=driver@rig.invalid\n');
    fs.writeFileSync(calls, '');
    fs.writeFileSync(sshArgs, '');
    await run({ RIG_SSH_KEY: '/keys/my key', RIG_GPSLOG: 'logs/gps' });
    var spaced = fs.readFileSync(calls, 'utf8');
    ok('a RIG_SSH_KEY with a space is one word to ssh, and quoted for rsync\'s',
       fs.readFileSync(sshArgs, 'utf8').indexOf('<-i></keys/my key><-o><IdentitiesOnly=yes>') >= 0
       && /^rsync .* -e ssh -o BatchMode=yes -o ConnectTimeout=10 -i \/keys\/my\\ key -o IdentitiesOnly=yes driver@rig/m
         .test(spaced));
    ok('...a RIG_GPSLOG with no trailing slash is copied as its logs (logs/gps/)',
       /^rsync .* driver@rig\.invalid:logs\/gps\/ .*\/gpslog\/$/m.test(spaced));
    fs.writeFileSync(calls, '');
    var dashed = await run({ RIG_HOST: '-oProxyCommand=touch /tmp/never' });
    ok('...and a RIG_HOST starting with "-" is refused: no ssh, no rsync, said, the report built',
       dashed === 0 && !/^(ssh|rsync) /m.test(fs.readFileSync(calls, 'utf8'))
       && /RIG_HOST starts with '-'/.test(fs.readFileSync(path.join(tmpHome, 'places-report.log'), 'utf8')));
    // PLACES_TIMEOUT: a run past it is stopped and fails, the old report kept.
    fs.writeFileSync(path.join(bin, 'sleepnode'), '#!/bin/sh\nsleep 20\n');
    fs.chmodSync(path.join(bin, 'sleepnode'), 0o755);
    var before = [fs.realpathSync(out), fs.readFileSync(path.join(out, 'index.html'), 'utf8')];
    var t0 = Date.now();
    var slow = await run({ RIG_HOST: '', PLACES_NODE: path.join(bin, 'sleepnode'), PLACES_TIMEOUT: '1' });
    var tookMs = Date.now() - t0;
    ok('a run past PLACES_TIMEOUT is stopped and fails (' + tookMs + ' ms), the old report untouched',
       slow !== 0 && tookMs < 10000
       && JSON.stringify([fs.realpathSync(out), fs.readFileSync(path.join(out, 'index.html'), 'utf8')])
         === JSON.stringify(before)
       && /ran past PLACES_TIMEOUT \(1s\)/.test(fs.readFileSync(path.join(tmpHome, 'places-report.log'), 'utf8')));
    // The lock: held by a run, the next leaves (0); held past PLACES_TIMEOUT,
    // it says the run is stuck and exits non-zero (it used to leave, 0, for ever).
    var lockFile = out + '.lock';
    var holder = cpN.spawn('flock', [lockFile, 'sleep', '30'], { stdio: 'ignore' });
    // Until the lock is held (flock -n refused it), ten seconds at most, not a
    // flat 300 ms: on a loaded machine the holder was not yet started by then,
    // the run below took the lock itself, and "the next run leaves" failed on
    // a script doing what it should.
    for (var lk = 0; lk < 100; lk++) {
      if (cpN.spawnSync('flock', ['-n', lockFile, 'true']).status !== 0) break;
      await new Promise(function (ok2) { setTimeout(ok2, 100); });
    }
    var heldFresh = await run({ RIG_HOST: '' });
    var logNow = fs.readFileSync(path.join(tmpHome, 'places-report.log'), 'utf8');
    ok('a lock held by a run still within PLACES_TIMEOUT: the next run leaves, exit 0',
       heldFresh === 0 && /another run holds .*places-report\.lock; leaving\n$/.test(logNow));
    var old = (Date.now() - 4 * 3600 * 1000) / 1000;
    fs.utimesSync(lockFile, old, old);
    var heldStuck = await run({ RIG_HOST: '' });
    ok('...held past it: said stuck, non-zero, the old report untouched', heldStuck !== 0
       && /FAILED: a run has held .*places-report\.lock for \d+s, past PLACES_TIMEOUT \(10800s\): it is stuck/
         .test(fs.readFileSync(path.join(tmpHome, 'places-report.log'), 'utf8'))
       && fs.realpathSync(out) === before[0]);
    holder.kill();
    srv.close();
  }());

  /* --- the command line, and where it may write --- */

  var ROOT = path.resolve(__dirname, '..');
  ok('a path inside the repository is inside it', P.inside(path.join(ROOT, 'out'), ROOT));
  ok('...and the home directory is not', !P.inside(os.homedir() + '/places-report', ROOT) || ROOT === os.homedir());
  var refused = path.join(ROOT, 'tmp-places-report-should-not-exist');
  var logs = [], errs = [];
  var log = console.log, err = console.error;
  console.log = function (x) { logs.push(x); };
  console.error = function (x) { errs.push(x); };
  await P.main(['http://127.0.0.1:9', '--out', refused]);
  console.log = log; console.error = err;
  ok('the report is refused inside the repository', /must not be written inside the/.test(errs.join('\n')));
  ok('...and nothing was written', !fs.existsSync(refused));
  process.exitCode = 0;
  eq('options parse', (function () {
    var a = P.parseArgs(['http://h:8081', '--out', '/x', '--gps', '/g', '--since', '2026-09-01',
                         '--nominatim', 'http://h:8088']);
    return [a.server, a.out, a.gps, a.since, a.nominatim, a.minN];
  }()), ['http://h:8081', '/x', '/g', '2026-09-01', 'http://h:8088', P.MIN_N]);
  eq('--relay is its own server, apart from the journal\'s', P.parseArgs(['http://h:8082', '--relay', 'http://h:8081']).relay,
     'http://h:8081');
  ok('...and an http(s) URL', (function () { try { P.parseArgs(['--relay', 'h:8081']); } catch (e) { return true; } return false; }()));
  ok('a bad date is refused', (function () { try { P.parseArgs(['--since', '9/1']); } catch (e) { return true; } return false; }()));

  /* --- where you waited, by the car's own fix (the Trends round) ---
   *
   * Invented: on four shift days the car sits 40 minutes in one 2-mile cell
   * round the open-water point (cards every two minutes, $/hr about 30 on a
   * $25 target) and then 40 minutes in a cell ~5 mi north (about 15), all
   * inside 6-9pm, so the hour is held by construction. A third cell gets five
   * cards, and a taken order's run covers cards that must not count. */
  var wr = rng(9101), wRowsA = [], wTakenA = [];
  var cellX = off(0, 0), cellY = off(0.072, 0), cellZ = off(-0.15, 0);
  function waitCard(id, t, where, rate) {
    return card({ id: id, at: t, firstAt: t, lat: where.lat, lon: where.lon, perHour: rate, target: 25,
                  pay: Math.round(rate * 0.5 * 100) / 100, pickup: null });
  }
  for (var wd = 0; wd < 4; wd++) {
    for (var wk = 0; wk < 20; wk++) {
      wRowsA.push(waitCard('wx' + wd + '-' + wk, at(10 + wd, 18, wk * 2), cellX, 28 + wr() * 6));
      wRowsA.push(waitCard('wy' + wd + '-' + wk, at(10 + wd, 19, wk * 2), cellY, 13 + wr() * 6));
    }
  }
  for (var wz = 0; wz < 5; wz++) wRowsA.push(waitCard('wz' + wz, at(10, 20, 10 + wz), cellZ, 20));
  // Cards seen while an order was in the car: a 20:30-20:50 run on day one.
  wTakenA.push({ id: 'wz0', tookAt: at(10, 20, 30), endedAt: at(10, 20, 50), by: 'gps' });
  for (var wc = 0; wc < 6; wc++) wRowsA.push(waitCard('wcar' + wc, at(10, 20, 31 + wc * 3), cellX, 90));
  var wTown = {};
  wTown[P.cellOf(cellX).id] = 'Northfen'; wTown[P.cellOf(cellY).id] = 'Saltmere';
  var repWA = P.analyse(wRowsA, wTakenA, [], function () { return null; }, { now: 0, cellTown: wTown });
  var wg = repWA.views.all.waitedGrid, wt = repWA.views.all.waitedTown;
  eq('[waited] the cells where the car was are ranked through the same test, and the grouping beats chance',
     [wg.groups.length, wg.significant], [2, true]);
  eq('[waited] ...the cell where offers paid more is coloured above, the other below',
     wg.groups.map(function (g) { return [g.n, g.clear, g.beats]; }), [[80, 'above', true], [80, 'below', true]]);
  eq('[waited] ...the cards that came with an order in the car are not counted (80, not 86)', wg.groups[0].n, 80);
  eq('[waited] ...five cards in a third cell are too few, listed with their n',
     wg.thin.map(function (t) { return t.n; }), [5]);
  eq('[waited] towns by the cell\'s name, ranked the same way', wt.groups.map(function (g) { return g.name; }),
     ['Northfen', 'Saltmere']);
  var wa = repWA.views.all.more.waitedAreaTown.rows;
  var wn = wa.filter(function (r) { return r.name === 'Northfen'; })[0];
  var ws = wa.filter(function (r) { return r.name === 'Saltmere'; })[0];
  // Northfen: 19 gaps of 2 min, then 20 min to Saltmere capped at 10, a day: 48 min x 4.
  // Saltmere: 19 gaps of 2 min a day; the next card is the next day, a break.
  eq('[waited] hours there are inferred from card to card, capped at ' + P.CREDIT_MAX_MIN + ' min, none across a break',
     [wn.hours, ws.hours], [3.2, 2.5]);
  eq('[waited] ...offers an hour there, the share that cleared the target, stays and minutes to the first good',
     [wn.perHour, wn.good, wn.stays, wn.staysGood, wn.toGood, ws.good, ws.staysGood, ws.toGood],
     [25, 1, 4, 1, 0, 0, 0, null]);
  ok('[waited] ...each with its median $/hr and an interval', wn.median > 28 && wn.medianCi && ws.median < 19);
  // R1: the median bootstrap's typed-array path gives what the plain one gave, seed for seed.
  (function () {
    var r9 = (function (seed) { var x = seed >>> 0; return function () { x = (Math.imul(1664525, x) + 1013904223) >>> 0; return x / 4294967296; }; }(41));
    var same = true;
    [2, 3, 10, 11, 57, 400].forEach(function (n) {
      var v = []; for (var i = 0; i < n; i++) v.push(Math.round(r9() * 4000) / 100 + (i % 7 === 0 ? 0 : 0.005));
      [1, 77, 123456].forEach(function (sd) {
        if (JSON.stringify(P.bootCI(v, sd)) !== JSON.stringify(P.bootCIPlain(v, sd))) same = false;
      });
    });
    ok('[R1] the median bootstrap\'s typed-array path gives the plain path\'s interval for the same seed (6 sizes x 3 seeds)', same);
    // The second review: the rank walk, against the statistic called on every
    // resample (a function with no q takes the general path), ties and all.
    var qSame = true;
    [2, 3, 10, 11, 57, 400].forEach(function (n) {
      var v = []; for (var i = 0; i < n; i++) v.push(i % 3 === 0 ? 12 : Math.round(r9() * 4000) / 100);
      [0.25, 0.75, 0.9].forEach(function (q) {
        var plain = function (xs) { return P.quantile(xs, q); };
        [5, 99].forEach(function (sd) {
          if (JSON.stringify(P.bootCI(v, sd, 1000, P.qOf(q))) !== JSON.stringify(P.bootCI(v, sd, 1000, plain))) qSame = false;
        });
      });
    });
    ok('[R1] ...and a quantile\'s rank walk gives the interval its statistic called on every resample gives (6 sizes x 3 q x 2 seeds)', qSame);
    // Sorting every resample read every value once a draw: 1000 x n reads.
    // The walk reads them for its one sort and draws ranks after that.
    var reads = 0, base = []; for (var i2 = 0; i2 < 200; i2++) base.push(Math.round(r9() * 4000) / 100);
    var watched = new Proxy(base, { get: function (t, p) { if (typeof p === 'string' && /^\d+$/.test(p)) reads++; return t[p]; } });
    var ciW = P.bootCI(watched, 3);
    ok('[R1] ...and the median\'s interval comes off one sort, not a sort a resample (' + reads + ' reads of 200 values, '
       + 'not 200,000), the same interval', reads < 20000 && JSON.stringify(ciW) === JSON.stringify(P.bootCIPlain(base, 3)));
  }());
  ok('[waited] F8: the stays\' columns say "at target" (the card\'s own target), not "good", which is When & where\'s cut',
     (function (t) {
       var names = t.cols.map(function (c) { return c.h; }).join('|');
       return /min to first card at target/.test(names) && /stays with a card at target/.test(names) && !/first good/.test(names);
     }(P.waitedTable(P.waitingLine(wRowsA, wTakenA, wTown, {}), 'town', function (x) { return x; }, 'town'))));
  var wPage = P.html(repWA);
  ok('[waited] the page has the tab and says it is offered, not earned, and dispatched near the car',
     /<section data-tab="waited">/.test(wPage) && /Offered, not earned/.test(wPage)
     && /dispatched near the car/.test(wPage) && /inferred/.test(wPage));

  // No effect: both cells drawn from one distribution.
  var nr = rng(4242), nRows = [];
  for (var nd = 0; nd < 4; nd++) {
    for (var nk = 0; nk < 20; nk++) {
      nRows.push(waitCard('nx' + nd + '-' + nk, at(10 + nd, 18, nk * 2), cellX, 15 + nr() * 12));
      nRows.push(waitCard('ny' + nd + '-' + nk, at(10 + nd, 19, nk * 2), cellY, 15 + nr() * 12));
    }
  }
  var repWN = P.analyse(nRows, [], [], function () { return null; }, { now: 0, cellTown: wTown });
  eq('[waited] with no effect nothing is coloured', repWN.views.all.waitedGrid.groups.map(function (g) { return g.beats; }),
     [false, false]);
  // A good card fix only: a fix the gate refused places nothing.
  var refusedRows = nRows.map(function (o) { return Object.assign({}, o, { gpsOk: false, gpsWhy: 'rough' }); });
  var repWR = P.analyse(refusedRows, [], [], function () { return null; }, { now: 0, cellTown: wTown });
  eq('[waited] ...and a fix the gate refused is no position', [repWR.views.all.waitedGrid.groups.length,
     repWR.views.all.waitedGrid.thin.length, repWR.waited.fixed, repWR.waited.density.refused], [0, 0, 0, 160]);

  /* --- after a drop: the next offer of any kind, and where the car was --- */
  var tl = [{ at: 1000, counted: false, perHour: 99, o: {} },
            { at: 2000, counted: true, perHour: 18, o: card({ perHour: 18, target: 25 }) },
            { at: 3000, counted: true, perHour: 40, o: card({ perHour: 40, target: 25 }) }];
  eq('[after] the next offer the rig stands behind, its minutes and whether it cleared the target',
     P.nextOffer(tl, 500), { censored: false, wait: 1500 / 60000, perHour: 18, good: false });
  eq('[after] ...a silence longer than the rig\'s break ends the wait unmeasured',
     P.nextOffer([{ at: P.NEXT_GAP_MIN * 60000 + 2, counted: true, perHour: 1, o: {} }], 0), { censored: true });
  var dropT = at(12, 21, 0);
  var cf = [card({ id: 'cf1', at: dropT + 2 * 60000, firstAt: dropT + 2 * 60000, lat: 12.4, lon: 45.6 }),
            card({ id: 'cf0', at: dropT + 60000, firstAt: dropT + 60000, gpsOk: false, gpsWhy: 'stale' })];
  eq('[after] a drop with no GPS log and no door is placed by the first card fix within ' + P.CARD_FIX_AFTER_MIN
     + ' min, a refused fix skipped', P.cardFixAfter(cf, dropT), { at: { lat: 12.4, lon: 45.6 }, how: 'card fix' });
  eq('[after] ...and none past it', P.cardFixAfter(cf, dropT - 2 * 60000), null);
  var rd = repWA.views.all.dropTown;
  ok('[after] the town table carries the next offer\'s columns', rd && Array.isArray(rd.groups));

  /* --- empty driving: from a put-down to the next Took --- */
  var eTrips = [], eTaken = [], eById = {}, eOffers = [];
  for (var ei = 0; ei < 12; ei++) {
    var eAt = at(14 + (ei % 4), 18 + Math.floor(ei / 4), 0);
    var far = ei % 2 === 0;
    var endAt = far ? off(0.03, 0) : off(0.001, 0);              // ~2.1 mi north, or ~0.07 mi
    eTrips.push({ at: eAt, pos: off(0, 0), town: 'Northfen' });
    eTaken.push({ id: 'e' + ei, tookAt: eAt + 12 * 60000, endedAt: eAt + 40 * 60000, by: 'gps' });
    eById['e' + ei] = card({ id: 'e' + ei, lat: endAt.lat, lon: endAt.lon, perHour: far ? 30 : 20 });
    // A card between, off to one side: the path through the cards is longer than the straight line.
    eOffers.push(card({ id: 'em' + ei, at: eAt + 6 * 60000, firstAt: eAt + 6 * 60000,
                        lat: BASE.lat + 0.015, lon: BASE.lon + 0.01 }));
  }
  eTrips.push({ at: at(20, 18), pos: off(0, 0), town: 'Northfen' });   // no Took after it
  eTrips.push({ at: at(20, 19), pos: null, town: 'Northfen' });        // nowhere known
  P.emptyOf(eTrips, eTaken, eById, eOffers);
  eq('[empty] the two ends: minutes to the next Took, straight-line miles, moved over ' + P.MOVED_MI + ' mi',
     [eTrips[0].empty.minutes, Math.round(eTrips[0].empty.crow * 10) / 10, eTrips[0].empty.moved, eTrips[1].empty.moved,
      eTrips[0].empty.cards], [12, 2.1, true, false, 1]);
  ok('[empty] ...the path through the cards is at least the straight line', eTrips[0].empty.path > eTrips[0].empty.crow);
  eq('[empty] ...no Took within ' + 90 + ' min is not measured, and no position is no row',
     [eTrips[12].empty, eTrips[13].empty], [{ censored: true }, null]);
  var et = P.emptyTable(eTrips, 'town', function (k) { return k; }, 'dropoff town');
  eq('[empty] moved against stayed, every trip, and the dropoff town over its floor',
     et.rows.map(function (r) { return [r.name, r.measured, r.moved]; }),
     [['every trip', 12, 0.5], ['moved over 1 mi', 6, null], ['stayed within 1 mi', 6, null], ['Northfen', 12, 0.5]]);
  eq('[empty] ...the next take paid more after moving here, as built', [et.rows[0].nextPerHour], [25]);
  var dens = P.fixDensity([card({ at: at(1, 18, 0) }), card({ at: at(1, 18, 2) }), card({ at: at(1, 18, 4) }),
                           card({ at: at(1, 19, 30) }), card({ at: at(1, 19, 31), gpsOk: undefined, lat: undefined })]);
  eq('[empty] fix density: fixed cards, the gaps within a run (a silence over the break left out)',
     [dens.offers, dens.fixed, dens.gapMedian, dens.gapP90, dens.over5], [5, 4, 2, 2, 0]);
  ok('[privacy] the waited and empty tables name no dropoff and hold no coordinate of one',
     !/"pos"/.test(JSON.stringify(repWA.views)) && !/"empty"/.test(JSON.stringify(repWA.views)));

  /* --- when & where: which area, on the weekday and hours picked (18 Nov 2026) ---
   *
   * The slot is the driver's weekday on the 4am day, crossed with six blocks;
   * good is one fixed top-share cutoff over every offer in the range; an area
   * is ranked at 2 h on 2 shift days in the slot and marked only where its
   * 99% Poisson interval clears the slot's own rate. March 2026: the 13th is
   * a Friday, the 10th and 17th Tuesdays, the 11th, 18th and 25th Wednesdays;
   * the clocks change on the 8th, which nothing here touches. */
  function slotAt(day, h, mi) { var s0 = P.wwSlotOf(at(day, h, mi)); return s0 && [s0.day, s0.block]; }
  eq('[whenwhere] the slot: 10:59pm Friday is 8–11pm, 11pm Friday starts the night block',
     [slotAt(13, 22, 59), slotAt(13, 23, 0)], [[5, 4], [5, 5]]);
  eq('[whenwhere] ...midnight and 3:59am Saturday are still Friday night; 4am is Saturday morning',
     [slotAt(14, 0, 0), slotAt(14, 3, 59), slotAt(14, 4, 0)], [[5, 5], [5, 5], [6, 0]]);
  eq('[whenwhere] ...the day\'s other lines: 9:59am, 10am, 2pm, 5pm, 8pm',
     [slotAt(14, 9, 59), slotAt(14, 10, 0), slotAt(14, 14, 0), slotAt(14, 17, 0), slotAt(14, 20, 0)],
     [[6, 0], [6, 1], [6, 2], [6, 3], [6, 4]]);
  eq('[whenwhere] ...and a stamp no clock can read has no slot', P.wwSlotOf(8.64e15 * 2), null);
  eq('[whenwhere] the exact 99% Poisson interval: none seen, 3 and 45 (chi-square tables)',
     [0, 3, 45].map(function (k) { return P.poissonCI(k, 0.99).map(function (v) { return Math.round(v * 1000) / 1000; }); }),
     [[0, 5.298], [0.338, 10.977], [29.598, 65.341]]);
  ok('[whenwhere] ...and a count of thousands does not underflow',
     (function (b) { return b[0] > 1880 && b[0] < 1895 && b[1] > 2110 && b[1] < 2125; }(P.poissonCI(2000, 0.99))));
  // The second review: wideCI hands it k / phi, and a sum over whole terms
  // ran to floor(k), so 6.67 drew 6's interval (1.54-15.66).
  eq('[whenwhere] ...and an effective count k / phi is not rounded down: 6.67 lies between 6 and 7, at trends.js poisCI\'s',
     [6, 6.67, 7].map(function (k) { return P.poissonCI(k, 0.99).map(function (v) { return Math.round(v * 100) / 100; }); })
       .concat([TR.poisCI(6.67, 0.01).map(function (v) { return Math.round(v * 100) / 100; })]),
     [[1.54, 15.66], [1.87, 16.65], [2.04, 17.13], [1.87, 16.65]]);

  /* Three Fridays 8–11pm: an hour a night in Northfen's cell (half the cards
   * at $40), an hour in Saltmere's (one a night at $40), an hour in a cell
   * with no town (seven a night at $40); the rest $15. Two Tuesday mornings
   * in Northfen's cell, every card $25 — the best of its own slot and still
   * under the range's top 20%. Ten $90 cards with an order in the car: in the
   * range, so in the cutoff, but no waiting. */
  var wwRows = [], wwTaken = [];
  var wwFri = [13, 20, 27];
  wwFri.forEach(function (dd) {
    for (var q = 0; q < 30; q++) {
      var cx = waitCard('ex' + dd + '-' + q, at(dd, 20, q * 2), cellX, q < 15 ? 40 : 15);
      cx.app = q % 3 === 0 ? 'doordash' : 'uber';
      wwRows.push(cx);
      wwRows.push(waitCard('ey' + dd + '-' + q, at(dd, 21, q * 2), cellY, q < 1 ? 40 : 15));
      wwRows.push(waitCard('ez' + dd + '-' + q, at(dd, 22, q * 2), cellZ, q < 7 ? 40 : 15));
    }
  });
  [10, 17].forEach(function (dd) {
    for (var q = 0; q < 20; q++) wwRows.push(waitCard('et' + dd + '-' + q, at(dd, 7, q * 6), cellX, 25));
  });
  for (var hq = 0; hq < 10; hq++) wwRows.push(waitCard('eh' + hq, at(13, 18, 1 + hq * 3), cellY, 90));
  wwTaken.push({ id: 'eh0', tookAt: at(13, 18, 0), endedAt: at(13, 18, 30), by: 'gps' });
  var repWW = P.analyse(wwRows, wwTaken, [], function () { return null; }, { now: 0, cellTown: wTown });
  var WW = repWW.whenwhere;
  // 320 offers: 201 at $15, 40 at $25, 69 at $40, 10 at $90. The 80th
  // percentile (type 7) sits at rank 255.2 of 0..319, inside the $40s.
  eq('[whenwhere] the cutoffs are worked out once over every offer in the range (' + WW.offers + '), waiting or not',
     [WW.offers, WW.cards, WW.tops, WW.cuts, WW.top], [320, 310, [10, 20, 30, 50], [40, 40, 25, 15], 20]);
  var fri = WW.slots['5|4'], tue = WW.slots['2|0'];
  var fx = fri.cell.ranked.filter(function (s0) { return s0.a === P.cellOf(cellX).id; })[0];
  var fy = fri.cell.ranked.filter(function (s0) { return s0.a === P.cellOf(cellY).id; })[0];
  var fz = fri.cell.ranked.filter(function (s0) { return s0.a === P.cellOf(cellZ).id; })[0];
  // X: 30 gaps of 2 min a night (its last card's next is Y's first); Y the
  // same into Z; Z's last card's next is a week away, a break: 29 gaps.
  eq('[whenwhere] Friday 8–11pm: the slot\'s line — hours, shift days, offers, good at top 20%, good/hr',
     [fri.all.h, fri.all.d, fri.all.n, fri.all.g[1], fri.all.r[1]], [8.9, 3, 270, 69, 7.75]);
  eq('[whenwhere] ...each area by good offers per hour waited, hours from the Waited tab\'s credit',
     [fx.h, fx.g[1], fx.r[1], fy.h, fy.g[1], fy.r[1], fz.h, fz.g[1], fz.r[1]],
     [3, 45, 15, 3, 3, 1, 2.9, 21, 7.24]);
  eq('[whenwhere] ...ranked best first, with P90, median and the Uber share as read',
     [fri.cell.ranked.map(function (s0) { return s0.a; }), fx.p90, fx.p50, fy.p50, fx.u, fx.dd, fy.u + fy.dd],
     [[fx.a, fz.a, fy.a], 40, 27.5, 15, 60, 30, 0]);
  eq('[whenwhere] the 99% interval on good/hr: 45 over 3 h, 3 over 3 h',
     [fx.lo[1], fx.hi[1], fy.lo[1], fy.hi[1]], [9.87, 21.78, 0.11, 3.66]);
  eq('[whenwhere] marked only where the interval is clear of the slot\'s 7.75/hr: above, below, and none for 3.82–12.40',
     [fx.mk[1], fy.mk[1], fz.mk[1], fz.lo[1], fz.hi[1]], ['above', 'below', null, 3.82, 12.4]);
  eq('[whenwhere] the cutoff is held fixed: Tuesday\'s $25 cards, the best of their own slot, are not top 20%',
     [tue.all.g[1], tue.all.r[1], tue.town.ranked[0].a, tue.town.ranked[0].g[1], tue.town.ranked[0].mk[1]],
     [0, 0, 'Northfen', 0, null]);
  eq('[whenwhere] ...and at top 30% (≥ $25) they all are', [tue.all.g[2], tue.all.h, tue.all.r[2]], [40, 3.8, 10.53]);
  eq('[whenwhere] ...so a slot\'s good offers add up across slots: any day, any time = Friday + Tuesday',
     [WW.slots['any|any'].all.g[1], WW.slots['wkday|any'].all.g[1], WW.slots['wkend|any']], [69, 69, undefined]);
  eq('[whenwhere] by town, the cell with no town is left out of the areas but not of the slot\'s line',
     [fri.town.ranked.map(function (s0) { return s0.a; }), fri.all.n], [['Northfen', 'Saltmere'], 270]);

  /* Widened by the nights (the reporting review's S2). Four Fridays, an hour
   * a night in Northfen's cell (28, 2, 28 and 2 of its 30 cards at $40) and
   * an hour in Saltmere's (3 of 30 each night; its last card a break): 60
   * good in 4 h is 15/hr against the slot's 9.15, and the plain 99% interval (10.4-20.8) would mark
   * it above; the nights swing far past chance (phi 7.5 over the two areas'
   * nights), so the widened one does not. */
  var swRows = [];
  [6, 13, 20, 27].forEach(function (dd, ni) {
    for (var q = 0; q < 30; q++) {
      swRows.push(waitCard('sx' + dd + '-' + q, at(dd, 20, q * 2), cellX, q < (ni % 2 ? 2 : 28) ? 40 : 15));
      swRows.push(waitCard('sy' + dd + '-' + q, at(dd, 21, q * 2), cellY, q < 3 ? 40 : 15));
    }
  });
  var repSW = P.analyse(swRows, [], [], function () { return null; }, { now: 0, cellTown: wTown });
  var swFri = repSW.whenwhere.slots['5|4'];
  var swx = swFri.cell.ranked.filter(function (s0) { return s0.a === P.cellOf(cellX).id; })[0];
  eq('[whenwhere] S2: 60 good in 4 h against the slot\'s 9.15/hr, plainly above (99% from 10.4), is not marked once the '
     + 'nights\' swing is in (phi ' + repSW.whenwhere.phi.cell[1] + ')',
     [swx.g[1], swx.h, swx.r[1], swFri.all.r[1], P.poissonCI(60, 0.99)[0] / 4 > swFri.all.r[1],
      repSW.whenwhere.phi.cell[1] > 5, swx.mk[1], swx.lo[1] < swFri.all.r[1]], [60, 4, 15, 9.15, true, true, null, true]);

  var swPage = P.html(repSW);
  ok('[whenwhere] F3/S7: the page names its rate good per hour waited (gaps capped, none while carrying), says it is not '
     + 'Trends\' good per hour online, says the interval is widened, and that 1 coloured square in 100 can be chance',
     /good per hour waited \(each gap capped at \d+ min, none while carrying\)/.test(swPage)
     && /Trends "good per hour online"/.test(swPage) && /widened by how much more an area/.test(swPage)
     && /About 1 coloured square in 100 can be chance/.test(swPage));

  /* The floor, over Wednesday nights. Northfen's cell one night only, 11pm to
   * 1:30am: 2.5 h, but ONE shift day (two calendar dates). Saltmere's cell
   * on two nights, 11 to 11:55pm: 1.83 h. The town-less cell on two nights,
   * 12:30 to 1:30am: exactly 2.0 h on 2 shift days, ranked. */
  var flRows = [];
  for (var fa = 0; fa <= 30; fa++) flRows.push(waitCard('fa' + fa, at(11, 23, fa * 5), cellX, 15));
  [18, 25].forEach(function (dd) {
    for (var fb = 0; fb < 12; fb++) flRows.push(waitCard('fb' + dd + '-' + fb, at(dd, 23, fb * 5), cellY, 15));
    for (var fc = 0; fc <= 12; fc++) flRows.push(waitCard('fc' + dd + '-' + fc, at(dd + 1, 0, 30 + fc * 5), cellZ, 20));
  });
  var repFL = P.analyse(flRows, [], [], function () { return null; }, { now: 0, cellTown: wTown });
  var wed = repFL.whenwhere.slots['3|5'];
  eq('[whenwhere] the floor: exactly ' + P.WW_MIN_HOURS + ' h on ' + P.WW_MIN_DAYS + ' shift days is ranked',
     wed.cell.ranked.map(function (s0) { return [s0.a, s0.h, s0.d]; }), [[P.cellOf(cellZ).id, 2, 2]]);
  eq('[whenwhere] ...2.5 h past midnight on one night is one shift day, and 1.83 h on two is too little: listed with their hours',
     wed.town.thin.map(function (t) { return [t.a, t.h, t.d]; }), [['Northfen', 2.5, 1], ['Saltmere', 1.83, 2]]);
  ok('[whenwhere] ...an area under the floor carries no rate, interval or mark',
     wed.town.thin.every(function (t) { return !('r' in t) && !('lo' in t) && !('mk' in t) && !('p90' in t); }));

  /* --- ...and one clock hour at a time, with the hour strip (the owner's follow-up, 18 Nov) --- */
  function hourAt(day, h, mi) { var s0 = P.wwSlotOf(at(day, h, mi)); return s0 && [s0.day, s0.hour]; }
  eq('[whenwhere] the hour: 3am and 3:59am Saturday are Friday\'s last hour; 4am is Saturday\'s first; 8:30pm is the 17th',
     [hourAt(14, 3, 0), hourAt(14, 3, 59), hourAt(14, 4, 0), hourAt(13, 20, 30), hourAt(14, 0, 0)],
     [[5, 23], [5, 23], [6, 0], [5, 16], [5, 20]]);
  eq('[whenwhere] F7: on the spring-forward Sunday (14 Mar 2027) 5:30, 6:30 and 7:30am are the 5, 6 and 7am hours, '
     + 'as Trends has them, and Sunday\'s',
     [5, 6, 7].map(function (h) { var s0 = P.wwSlotOf(new Date(2027, 2, 14, h, 30).getTime()); return [s0.day, s0.hour]; }),
     [[0, 1], [0, 2], [0, 3]]);
  eq('[whenwhere] ...named in the driver day\'s order, 4am first and 3am last',
     [WW.hourOpts.length, WW.hours[0], WW.hours[7], WW.hours[19], WW.hours[20], WW.hours[23]],
     [24, '4–5am', '11am–12pm', '11pm–12am', '12–1am', '3–4am']);
  // Every slot together: 69 good (top 20%) over 8.9 h of Fridays and 3.8 h
  // of Tuesdays, 5.43 an hour; the Friday block alone was 7.75.
  var h16 = WW.slots['5|h16'].all, h17 = WW.slots['5|h17'].all, h18 = WW.slots['5|h18'].all;
  eq('[whenwhere] the strip: each Friday hour\'s line, held to the floor and marked against every slot together (5.43/hr)',
     [[h16.h, h16.r[1], h16.ok, h16.mk[1]], [h17.r[1], h17.mk[1]], [h18.r[1], h18.mk[1]]],
     [[3, 15, true, 'above'], [1, 'below'], [7.24, null]]);
  var t3 = WW.slots['2|h3'].all, t4 = WW.slots['2|h4'].all;
  // The 7am hour: ten cards 6 min apart on two Tuesdays, 2.0 h. The 8am
  // hour: its last card each morning is a break, so nine gaps, 1.8 h.
  eq('[whenwhere] ...Tuesday 7am, exactly at the floor with no good offer, is below every slot (not its own day\'s 0/hr)',
     [t3.h, t3.d, t3.ok, t3.r[1], t3.hi[1], t3.mk[1]], [2, 2, true, 0, 2.65, 'below']);
  eq('[whenwhere] ...Tuesday 8am, 1.8 h, is under the floor: no mark, the page draws it grey with its n',
     [t4.h, t4.n, t4.ok, t4.mk], [1.8, 20, false, null]);
  eq('[whenwhere] ...an hour with no waiting has no line at all', WW.slots['5|h0'], undefined);
  eq('[whenwhere] the floor holds for an area in one hour too: Northfen at 7am ranked at 2.0 h, at 8am listed',
     [WW.slots['2|h3'].town.ranked.map(function (s0) { return [s0.a, s0.h]; }),
      WW.slots['2|h4'].town.thin.map(function (t) { return [t.a, t.h]; })],
     [[['Northfen', 2]], [['Northfen', 1.8]]]);
  eq('[whenwhere] the block lines are held to the floor and marked the same way (Friday 8–11pm: 7.75 against 5.43)',
     [fri.all.ok, fri.all.mk[1], WW.slots['any|any'].all.mk[1]], [true, 'above', null]);

  // The hours, trimmed: an area that clears the floor in no single hour is
  // left out hour by hour (and counted), never out of the blocks or the line.
  var fl20 = repFL.whenwhere.slots['3|h20'];
  eq('[whenwhere] an area under the floor in every hour is left out at hour level and counted; the block keeps it',
     [fl20.town.thin.length, fl20.town.left, fl20.cell.thin.length, fl20.cell.left, fl20.all.n > 0,
      wed.town.thin.length], [0, 1, 0, 2, true, 2]);
  eq('[whenwhere] ...and an area that clears it in one hour is kept in every hour it was waited in',
     [WW.slots['2|h4'].town.thin.length, WW.slots['2|h4'].town.left], [1, undefined]);

  var wwPage = P.html(repWW), wwSec = SECTION_OF(wwPage, 'whenwhere');
  ok('[whenwhere] the Hours picker lists the blocks, then the 24 hours under "One hour", and the strip has its place',
     /<optgroup label="One hour"><option value="h0" data-name="4–5am">4–5am · /.test(wwSec)
     && (wwSec.match(/<option value="h\d+"/g) || []).length === 24 && /value="h23" data-name="3–4am"/.test(wwSec)
     && /id="wwStrip"/.test(wwSec));
  ok('[whenwhere] the Method tab says how a single hour and the strip are measured',
     /one clock hour of it \(4am first, 3am last/.test(SECTION_OF(wwPage, 'method'))
     && /<b>hour strip<\/b>/.test(SECTION_OF(wwPage, 'method')));
  ok('[whenwhere] the tab opens the Where & when group, and the Hours picker is not offered on it',
     P.GROUPS[2][2][0][0] === 'whenwhere' && P.GROUPS[2][2][0][3] === false && /id="wwDay"/.test(wwSec)
     && /id="wwBlock"/.test(wwSec) && /id="wwTop"/.test(wwSec));
  ok('[whenwhere] the page prints the cutoff, says offered not earned, and the day runs 4am to 4am',
     wwSec.indexOf('good = top 20%: ≥ $40.00/hr') >= 0 && /Offered, not earned/.test(wwSec) && /4am to 4am/.test(wwSec)
     && /99%/.test(wwSec));
  ok('[whenwhere] the Overview points at it, and the Method tab says how it was measured and that it feeds nothing',
     /href="#whenwhere">When &amp; where ›<\/a>/.test(SECTION_OF(wwPage, 'overview'))
     && /<b>When &amp; where<\/b>: the Waited tab/.test(SECTION_OF(wwPage, 'method'))
     && /it never feeds the rig/.test(SECTION_OF(wwPage, 'method')));
  // Privacy: its areas are the Waited tab's keys — a town the report already
  // names, a cell id the report already holds — and nothing else.
  var wwKeys = [], wwJson = JSON.stringify(WW);
  Object.keys(WW.slots).forEach(function (k) {
    ['town', 'cell'].forEach(function (u) {
      WW.slots[k][u].ranked.concat(WW.slots[k][u].thin).forEach(function (s0) { wwKeys.push([u, s0.a]); });
    });
  });
  var knownTowns = repWW.views.all.waitedTown.groups.concat(repWW.views.all.waitedTown.thin)
    .map(function (g) { return g.name; });
  ok('[privacy] the When & where table names only towns and cells the report already shows (' + wwKeys.length + ' rows)',
     wwKeys.length > 20 && wwKeys.every(function (x) {
       return x[0] === 'town' ? knownTowns.indexOf(x[1]) >= 0 : Object.prototype.hasOwnProperty.call(repWW.cells, x[1]);
     }));
  // (every figure in it is rounded to the cent or the hundredth of an hour;
  // a coordinate would carry five places)
  ok('[privacy] ...and holds no coordinate, pickup, dropoff or id of a card',
     !/"(lat|lon|pickup|dropoff|id|at|text)"/.test(wwJson) && !/\d\.\d{3,}/.test(wwJson) && !/"e[xyzth]\d/.test(wwJson));

  /* --- the whole journal, page by page (the reporting review's R2) --- */
  // A fake server listing at most 20, the newest, before `until`; two offers
  // share the moment the first page is cut at. And one from before `until`,
  // which sends the same page whatever it is asked.
  var jr = [];
  for (var ji = 1; ji <= 45; ji++) jr.push({ id: 'j' + ji, at: 1000 * (ji === 26 ? 25 : ji) });
  function fakeServer(knowsUntil) {
    return async function (u) {
      var m = /[?&]until=(\d+)/.exec(u), until = knowsUntil && m ? Number(m[1]) : 0;
      var win = jr.filter(function (o) { return !until || o.at < until; });
      return { ok: true, status: 200, body: { offers: win.slice(-20), total: win.length, count: Math.min(20, win.length),
                                              truncated: win.length > 20, taken: [{ id: 'first page only' }] } };
    };
  }
  var jAll = await P.loadJournal('http://fake', null, fakeServer(true));
  eq('[R2] past the server\'s limit the report pages back with `until` and reads every offer once, oldest first',
     [jAll.offers.length, jAll.pages, jAll.truncated, jAll.offers[0].id, jAll.offers[44].id,
      jAll.offers.filter(function (o, i, a) { return a.indexOf(o) !== i; }).length, jAll.taken.length],
     [45, 3, false, 'j1', 'j45', 0, 1]);
  var jOld = await P.loadJournal('http://fake', null, fakeServer(false));
  eq('[R2] ...a server that cannot page sends the same page again: it stops, and says the read is cut',
     [jOld.offers.length, jOld.pages, jOld.truncated, jOld.total], [20, 2, true, 45]);
  var capRep = Object.assign({}, repSW, { source: { truncated: true, count: 20, total: 45 } });
  ok('[R2] ...and the page says so at its head, not only on stdout',
     /id="capped"><b>Not the whole journal:<\/b> the server sent 20 of 45 offers/.test(P.html(capRep))
     && P.html(repSW).indexOf('id="capped"') < 0);
  // The nightly's diagnostics page (places_nightly.sh --checks checks.html):
  // linked from the header when asked for, and a name beside the page only.
  var chkRep = Object.assign({}, repSW, { source: { checks: 'checks.html' } });
  ok('--checks: the header links the nightly checks page, and only when asked',
     /<header class="head">[\s\S]*<a href="checks\.html">nightly checks<\/a>[\s\S]*<\/header>/.test(P.html(chkRep))
     && P.html(repSW).indexOf('nightly checks') < 0
     && P.parseArgs(['--checks', 'checks.html']).checks === 'checks.html' && P.parseArgs([]).checks === null
     && ['../x.html', 'http://h/x.html', 'x.txt', 'a"b.html'].every(function (bad) {
       try { P.parseArgs(['--checks', bad]); return false; } catch (e) { return /--checks/.test(e.message); }
     }));
  // The way back (the navigation round, Dec 2026): the report was a dead end,
  // the browser's Back the only way out. A "◂ Offers" link at the top of the
  // header, in the served build only (--back, which places_nightly.sh passes);
  // a report opened off the disk has no offers page beside it.
  var backRep = Object.assign({}, repSW, { source: { back: '/journal.html' } });
  var backPage = P.html(backRep), plainPage = P.html(repSW);
  ok('--back: the header opens with a "◂ Offers" link to the offers page, above the heading',
     /<header class="head"><p class="back"><a id="toOffers" href="\/journal\.html">◂ Offers<\/a><\/p><h1>/.test(backPage));
  ok('...and a report built without it (the copy opened as a file) has no link that would go nowhere',
     plainPage.indexOf('id="toOffers"') < 0 && plainPage.indexOf('journal.html') < 0 && plainPage.indexOf('◂ Offers') < 0);
  ok('...a finger\'s height on a phone, not a hint', /\.back a\{display:inline-block;min-height:44px;/.test(backPage));
  eq('--back takes a path on the serving server or an http(s) address, and is off by default',
     [P.parseArgs(['--back', '/journal.html']).back, P.parseArgs(['--back', 'https://h.invalid/journal.html']).back,
      P.parseArgs([]).back], ['/journal.html', 'https://h.invalid/journal.html', null]);
  ok('...and refuses what is not one, or could end the attribute',
     ['journal.html', '//h.invalid/x', 'javascript:alert(1)', '/a"b', '/a b', "/a'b", '/a<b'].every(function (bad) {
       try { P.parseArgs(['--back', bad]); return false; } catch (e) { return /--back/.test(e.message); }
     }));
  // One name (the same round): the report's title and heading say what it is,
  // and "Strategy" is the offers page's tab alone; the report's tab of that
  // name is "Holding out", its id unchanged, so every old link still lands.
  ok('the page is "Places report (NucBox)" in its heading and "Uber Scan — Places report" in its title, in both builds',
     [backPage, plainPage].every(function (pg) {
       return pg.indexOf('<title>Uber Scan — Places report</title>') >= 0 && pg.indexOf('<h1>Places report (NucBox)</h1>') >= 0;
     }));
  var shown = plainPage.replace(/<script[\s\S]*?<\/script>/g, '');
  eq('...and "Strategy" is not a word the reader sees anywhere on it', shown.match(/Strategy/g), null);
  ok('...the tab is "Holding out", and #strategy, #s-curve and #s-blocks still land on it',
     /<button type="button" data-tab="strategy">Holding out<\/button>/.test(plainPage)
     && /<section data-tab="strategy"><h2>Holding out — /.test(plainPage)
     && /<section data-tab="strategy">[\s\S]*id="s-curve"[\s\S]*id="s-blocks"[\s\S]*?<\/section>/.test(plainPage)
     && /href="#strategy">Holding out ›<\/a>/.test(plainPage));

  /* --- offers around you: dots where the car was, home left out (19 Nov 2026) ---
   *
   * Invented, round the open-water point. Three Fridays (13, 20, 27 March)
   * each begin with twenty minutes at HOME (ten cards), then an hour in area
   * A (the centre of a 2-mile cell; half the cards at $40, half at $15),
   * then half an hour in B, about five miles north (all $15). On the 20th
   * the car goes home again at 9pm for five cards. Saturday the 14th begins
   * in A itself (its starting stay, so left out too) and ends with five
   * cards at C, a spot seen that one day only. No order is ever in the car. */
  var aCellBox = P.cellOf(off(0, 0));
  var AA = { lat: aCellBox.lat, lon: aCellBox.lon }, BB = off(0.072, 0), CC = off(0.03, -0.03);
  var HOME = off(-0.05, -0.05);
  var aRows = [];
  function aCard(id, t, where, rate, extra) {
    var o = waitCard(id, t, where, rate);
    Object.keys(extra || {}).forEach(function (k) { o[k] = extra[k]; });
    return o;
  }
  [13, 20, 27].forEach(function (dd) {
    for (var q = 0; q < 10; q++) aRows.push(aCard('ah' + dd + '-' + q, at(dd, 18, q * 2), HOME, 15));
    for (var q2 = 0; q2 < 30; q2++) {
      aRows.push(aCard('aa' + dd + '-' + q2, at(dd, 18, 30 + q2 * 2), AA, q2 % 2 ? 40 : 15,
                       { toPickupMiles: q2 % 2 ? 0.6 : 4.2 }));
    }
    for (var q3 = 0; q3 < 15; q3++) aRows.push(aCard('ab' + dd + '-' + q3, at(dd, 19, 30 + q3 * 2), BB, 15));
  });
  for (var q4 = 0; q4 < 5; q4++) aRows.push(aCard('ahh' + q4, at(20, 21, q4 * 2), HOME, 15));
  for (var q5 = 0; q5 < 10; q5++) aRows.push(aCard('as' + q5, at(14, 12, q5 * 2), AA, 40));
  for (var q6 = 0; q6 < 5; q6++) aRows.push(aCard('ac' + q6, at(14, 12, 40 + q6 * 2), CC, 40));
  var homeA = P.homeOf(aRows);
  function whyOf(prefix) {
    var out = {};
    aRows.forEach(function (o) { if (o.id.indexOf(prefix) === 0) { var w = homeA.why.get(o) || 'kept'; out[w] = (out[w] || 0) + 1; } });
    return out;
  }
  eq('[around] home: each day\'s starting stay is left out until the car first moves over ' + P.HOME_MI + ' mi',
     [whyOf('ah1'), whyOf('ah2'), whyOf('aa'), whyOf('ab')], [{ start: 10 }, { start: 20 }, { kept: 90 }, { kept: 45 }]);
  eq('[around] ...a day begun in A loses that first stay too (said on the page), and the place it moved on to is kept here',
     [whyOf('as'), whyOf('ac')], [{ start: 10 }, { kept: 5 }]);
  eq('[around] ...and a usual start (three days began within ' + P.HOME_MI + ' mi of each other) is left out on any day, '
     + 'so a break at home mid-shift is not drawn', [whyOf('ahh'), homeA.days, homeA.usualDays], [{ usual: 5 }, 4, 3]);
  var repA = P.analyse(aRows, [], [], function () { return null; }, { now: 0, cellTown: wTown });
  var AR = repA.around;
  eq('[around] left out: 40 in a starting stay, 5 near a usual start, 5 in a square seen one day only; 135 dots drawn',
     [AR.left.start, AR.left.usual, AR.left.oneDay, AR.left.noFix, AR.dots.b.length, AR.cards], [40, 5, 5, 0, 135, 185]);
  var nearHome = AR.bins.filter(function (bn) { return MV.crowMiles({ lat: bn[0], lon: bn[1] }, HOME) < 1; });
  eq('[around] going online at home never draws home: no square within a mile of it', nearHome.length, 0);
  eq('[around] the dots keep only their quarter-mile square, to four places, never the fix',
     [AR.bins.length, AR.bins.every(function (bn) { return bn.every(function (v) { return Math.round(v * 1e4) / 1e4 === v; }); }),
      AR.bins.some(function (bn) { return bn[0] === AA.lat || bn[0] === BB.lat; })], [2, true, false]);
  eq('[around] the most-used waiting area is A\'s cell (most credited hours among the dots), never home\'s',
     [AR.centre.cell, AR.centre.cell === P.cellOf(HOME).id], [aCellBox.id, false]);
  var ringsOf = {};
  AR.dots.b.forEach(function (bi, i) { ringsOf[bi] = AR.dots.g[i]; });
  var bRing = Math.floor(MV.crowMiles({ lat: AR.bins[AR.dots.b[AR.dots.b.length - 1]][0],
                                       lon: AR.bins[AR.dots.b[AR.dots.b.length - 1]][1] }, AR.centre));
  eq('[around] rings: A\'s dots in the first mile, B\'s in whole miles from A\'s centre (' + bRing + ')',
     Object.keys(ringsOf).map(function (k) { return ringsOf[k]; }).sort(), [0, bRing].sort());
  // Banding: the dots carry their own $/hr; the page colours each against
  // When & where's cutoff, the same dollars as that tab.
  var cut20 = repA.whenwhere.cuts[1];
  var goodDots = AR.dots.r.filter(function (v) { return v >= cut20; }).length;
  eq('[around] banding: When & where\'s fixed cutoff (top 20% ≥ $' + cut20 + '), and 45 of the 135 dots over it '
     + '(A\'s $40 cards; B\'s $15 are not)', [cut20, goodDots], [40, 45]);
  eq('[around] ...each dot\'s slot is When & where\'s: the driver weekday (5 Friday) and the driver-day hour',
     [AR.dots.d.every(function (v) { return v === 5; }), AR.dots.h.slice(0, 1), AR.blockHours.length], [true, [14], 6]);
  eq('[around] the drive to the pickup, the card\'s own figure, every counted offer (no GPS needed): under 1 mi and 3–5 mi',
     [AR.pickup.b.filter(function (v) { return v === 0; }).length, AR.pickup.b.filter(function (v) { return v === 3; }).length,
      AR.pickup.bands.length], [45, 45, 5]);
  // Round B: the front page's when and where (glanceOf), on the same days.
  var GL = repA.glance, glW = GL.windows.best.length ? GL.windows.best : GL.windows.leading;
  var glAreas = [].concat.apply([], glW.map(function (w) { return w.areas || []; }));
  var homeCell = P.cellOf(HOME).id;
  // A record whose evenings sit two hours in A, each begun at home: the
  // window's waiting area is A, and home's twenty minutes are left out.
  var gRows = [];
  [13, 20, 27].forEach(function (dd) {
    for (var g0 = 0; g0 < 10; g0++) gRows.push(aCard('gh' + dd + '-' + g0, at(dd, 18, g0 * 2), HOME, 15));
    for (var g1 = 0; g1 < 60; g1++) gRows.push(aCard('ga' + dd + '-' + g1, at(dd, 18, 20 + g1 * 2), AA, g1 % 3 ? 15 : 40));
  });
  var gWait = P.waitingLine(gRows, [], {}, {});
  var GG = P.glanceOf(gRows, gWait, P.reportRulers(gRows));
  var ggW = GG.windows.best.length ? GG.windows.best : GG.windows.leading;
  var ggAreas = [].concat.apply([], ggW.map(function (w) { return w.areas || []; }));
  eq('[glance] two hours a Friday evening in A, begun at home: A is the window\'s waiting area, home\'s cards left out',
     [ggAreas.length > 0, ggAreas.every(function (e) { return e.a === aCellBox.id; }), GG.homeLeft >= 20,
      ggAreas.some(function (e) { return e.a === homeCell; })], [true, true, true, false]);
  eq('[glance] the windows are trends.js findWindows over When & where\'s line: Fridays in the evening, good per hour '
     + 'waited, at When & where\'s cut and floor (2 h on 2 days)',
     [glW.length > 0, glW[0].dows, glW[0].hours.every(function (h) { return h >= 18 && h <= 19; }), GL.cut, GL.windows.floorHours,
      GL.windows.floorDays], [true, [5], true, cut20, 2, 2]);
  eq('[glance] the waiting areas in a window leave home out (Offers around you\'s rule), a new view: When & where\'s own '
     + 'slot table still holds home\'s cell', [glAreas.some(function (e) { return e.a === homeCell; }),
       GL.homeLeft > 0, JSON.stringify(repA.whenwhere.slots['5|any'].cell).indexOf(homeCell) >= 0], [false, true, true]);
  var glSec = P.glanceSection(repA), glPage = P.html(repA);
  ok('[glance] the Overview opens on When and Where, each linking to its tab, Read before the numbers still reachable, '
     + 'and words of what paid, never take or decline',
     glPage.indexOf('<h3>When <a class="more" href="#whenwhere">') > 0
     && glPage.indexOf('<h3>When <a') < glPage.indexOf('<div class="tiles">') && /href="#around">Offers around you/.test(glSec)
     && /href="#caveats">Read before the numbers/.test(glPage) && /id="caveats"/.test(glPage)
     && !/\b(take|takes|decline|accept)\b/i.test(glSec.replace(/<[^>]+>/g, ' ')));
  var aJson = JSON.stringify(AR);
  ok('[privacy] the tab\'s data hold no id, time, text, door, pickup or dropoff of a card',
     !/"(id|at|text|dropoff|firstAt)"/.test(aJson) && !/"pickup":"/.test(aJson) && !/"a[hbcs]\d/.test(aJson));
  var aPage = P.html(repA), aSec = SECTION_OF(aPage, 'around');
  ok('[around] the tab sits after When & where in Where & when, with When & where\'s Day, Hours (blocks and single '
     + 'hours) and Good pickers', P.GROUPS[2][2][1][0] === 'around' && P.GROUPS[2][2][1][3] === false
     && /id="aDay"/.test(aSec) && /id="aTop"/.test(aSec) && /<optgroup label="One hour">/.test(aSec)
     && (aSec.match(/<option value="h\d+"/g) || []).length === 24);
  ok('[around] the page says home is left out, offered not earned, dots not a coloured grid, and what was left out',
     /Home is left out/.test(aSec) && /never draws home/.test(aSec) && /Offered, not earned/.test(aSec)
     && /40 cards in a starting stay, 5 near a usual start/.test(aSec) && /never an area\\'s average|never an area's average/.test(aSec));
  ok('[around] the Method tab says how the dots, home, rings and the pickup chart are measured',
     /<b>Offers around you<\/b>/.test(SECTION_OF(aPage, 'method')) && /starting stay/.test(SECTION_OF(aPage, 'method')));

  // ...and drawn, offline: no Leaflet, so the dots on a blank square, coloured
  // by the cutoff picked; the charts beside them need no map.
  await (async function aroundBrowser() {
    var pw = null;
    try { pw = require('playwright'); } catch (e) { pw = null; }
    if (!pw) { console.log('(the Offers around you browser checks skipped: no playwright)'); return; }
    var b = null;
    try { b = await pw.chromium.launch(); } catch (e) { b = null; }
    if (!b) { console.log('(the Offers around you browser checks skipped: no chromium)'); return; }
    var dir = fs.mkdtempSync(path.join(os.tmpdir(), 'places-around-'));
    var file = path.join(dir, 'index.html');
    fs.writeFileSync(file, aPage);
    var errs = [];
    try {
      var pg = await b.newPage({ viewport: { width: 390, height: 900 } });
      pg.on('pageerror', function (e) { errs.push(String(e)); });
      await pg.route(/^https?:\/\//, function (rt) { rt.abort(); });
      await pg.goto('file://' + file + '#around');
      function look() {
        return pg.evaluate(function () {
          var de = document.documentElement;
          var dots = Array.prototype.slice.call(document.querySelectorAll('#aMap svg circle[r="2.6"]'));
          var up = getComputedStyle(de).getPropertyValue('--up').trim();
          return { n: dots.length, up: dots.filter(function (c) { return c.getAttribute('fill') === up; }).length,
                   rings: Array.prototype.map.call(document.querySelectorAll('#aRings .hb .nm'), function (x) { return x.textContent; }),
                   pickup: document.querySelectorAll('#aPickup .hb').length,
                   note: document.getElementById('aMapNote').textContent,
                   sideways: de.scrollWidth > de.clientWidth };
        });
      }
      var g20 = await look();
      await pg.selectOption('#aTop', '3');
      var g50 = await look();
      await pg.selectOption('#aDay', '6');
      var sat = await look();
      eq('[around browser] offline: 135 dots on a blank square, 45 coloured good at top 20% ($40)',
         [g20.n, g20.up, /blank/.test(g20.note)], [135, 45, true]);
      eq('[around browser] ...at top 50% ($15 is the cutoff) every dot is good', [g50.n, g50.up], [135, 135]);
      eq('[around browser] ...a Saturday has nothing drawn: its one day\'s cards were its starting stay and a one-day square',
         sat.n, 0);
      ok('[around browser] the rings chart and the pickup chart are drawn, with no page-wide sideways scroll at 390px',
         g20.rings.length === 2 && g20.pickup === 2 && !g20.sideways);
      eq('[around browser] ...and no script error', errs, []);
    } finally {
      await b.close();
      fs.rmSync(dir, { recursive: true, force: true });
    }
  }());

  /* --- one copy of each shared piece (the reporting code's second review) --- */
  (function () {
    var S1 = require('../tools/strategy.js'), E1 = require('../earnings.js');
    function src(f) { return fs.readFileSync(path.join(__dirname, '..', f), 'utf8').replace(/\/\/[^\n]*/g, ''); }
    eq('[one copy] the 4am day and week keys are advice.js\'s in trends, earnings, strategy and the report',
       [TR.dayKeyOf === A.dayKeyOf, TR.weekKeyOf === A.weekKeyOf, E1.driverDayOf === A.dayKeyOf,
        E1.weekOfDay === A.weekKeyOf, S1.outingOf === A.dayKeyOf, P.outingOf === A.dayKeyOf],
       [true, true, true, true, true, true]);
    // 11:30pm on the 7th and 3:59am on the 8th are the 7th; 4am the 8th; a Saturday's week is Monday the 2nd.
    eq('[one copy] ...which keep the 4am cut, the Monday and a stamp no clock reads',
       [A.dayKeyOf(at(7, 23, 30)), A.dayKeyOf(at(8, 3, 59)), A.dayKeyOf(at(8, 4)), A.weekKeyOf('2026-03-07'),
        A.weekKeyOf('2026-03-09'), A.dayKeyOf(8.64e15 * 2)], ['2026-03-07', '2026-03-07', '2026-03-08', '2026-03-02', '2026-03-09', null]);
    eq('[one copy] the type-7 quantile is advice.js\'s in strategy, and the report\'s sorts then asks it',
       [S1.quantile === A.quantile, A.quantile([1, 2, 3, 4], 0.5), A.quantile([5], 0.9), A.quantile([], 0.5),
        P.quantile([4, 1, 3, 2], 0.25), A.median([4, 1, 3, 2]), A.median([])], [true, 2.5, 5, null, 1.75, 2.5, null]);
    eq('[one copy] a Took taken back is earnings.js\'s list, which strategy reads; the 4am, the 10 and the 30 have one source',
       [S1.TAKEN_BACK === E1.TAKEN_BACK, E1.DAY_STARTS_AT === A.DAY_STARTS_AT, S1.DIST_MIN_N === TR.DAY_MIN,
        P.DESC_MIN_N === TR.DAY_MIN, P.MIN_N === TR.FLOOR],
       [true, true, true, true, true]);
    var dup = [];
    // The report's own files since it was cut into tools/report/ (19 Nov 2026),
    // or this would ask the one that keeps only analyse.
    var cut = fs.readdirSync(path.join(__dirname, '..', 'tools', 'report'))
      .filter(function (f) { return /\.js$/.test(f); }).map(function (f) { return 'tools/report/' + f; });
    ok('[one copy] the report\'s cut files are all asked (' + cut.length + ')', cut.length >= 8);
    ['trends.js', 'earnings.js', 'tools/strategy.js', 'tools/places_report.js', 'journal.html'].concat(cut).forEach(function (f) {
      var t = src(f);
      // A sorted list read between two indices; the bootstrap's in-place qOf
      // (two selections on a resample, then a + (h - lo) * (b - a)) is not one.
      if (/\[lo\] \+ \(h - lo\) \*|\(pos - lo\)/.test(t)) dup.push(f + ' interpolates its own quantile');
      if (/var DAY_STARTS_AT = \d/.test(t)) dup.push(f + ' writes its own 4');
      if (/TAKEN_BACK = \{/.test(t) && f !== 'earnings.js') dup.push(f + ' lists its own taken-back');
      if (/var (DIST_MIN_N|DROP_MIN_N|MIN_N) = \d/.test(t)) dup.push(f + ' writes its own floor');
    });
    eq('[one copy] ...and no file carries its own copy of them', dup, []);
    // The last two copies of advice.js's median, identical to it line for line.
    ok('[one copy] the offers page\'s medianOf and tools/measure_places.js\'s median are advice.js\'s',
       /var medianOf = Advice\.median;/.test(src('journal.html')) && !/function medianOf\b/.test(src('journal.html'))
       && /var median = A\.median;/.test(src('tools/measure_places.js'))
       && !/function median\b/.test(src('tools/measure_places.js')));
    // The offers page adds earnings.js only when the Money tab asks, and it
    // now reads root.Advice: advice.js must be a plain script in the head.
    var jh = fs.readFileSync(path.join(__dirname, '..', 'journal.html'), 'utf8');
    ok('[one copy] earnings.js takes Advice, and the offers page loads advice.js before it adds earnings.js',
       /factory\(require\('\.\/advice\.js'\)\)/.test(src('earnings.js')) && /factory\(root\.Advice\)/.test(src('earnings.js'))
       && jh.indexOf('<script src="advice.js"></script>') >= 0
       && jh.indexOf('<script src="advice.js"></script>') < jh.indexOf("s.src = 'earnings.js'"));
  }());

  console.log(fail ? '\n' + pass + ' passed, ' + fail + ' FAILED'
                   : '\nAll ' + pass + ' places-report checks passed');
  process.exitCode = fail ? 1 : 0;
}()).catch(function (e) {
  console.log('FAIL  the suite threw: ' + (e && e.stack || e));
  process.exitCode = 1;
});
