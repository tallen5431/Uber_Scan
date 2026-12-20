/* Where the restaurants are, end to end. Run with: node tests/foodareas.test.js
 *
 * An invented stretch of OpenStreetMap, written here as osmium's OPL, round
 * the suites' invented coordinates (-44.5, 33.9):
 *
 *   Harrowen Square   six places 60-150 m apart (one a building drawn as a
 *                     way), a commercial area
 *   Kestrel Parkway   five places in a line 180 m apart, 0.7 km long: one
 *                     area, a corridor, matched by its nearest place
 *   a lone cafe       on its own, 1.5 km from either: not an area
 *   not kept          a bank, a relation food court, a pub outside the box,
 *                     and a node inside its own building way (one place)
 *
 * Through the REAL exporter (tools/food_index.py --opl), the real
 * food-areas.js, and the real server.js answering /api/food. And
 * Advice.chainOf, the key the map ranks chains by. */
'use strict';

var cp = require('child_process');
var fs = require('fs');
var os = require('os');
var path = require('path');
var net = require('net');
var F = require('../food-areas.js');
var A = require('../advice.js');

var ROOT = path.join(__dirname, '..');
var pass = 0, fail = 0;
function eq(name, got, want) {
  var g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { pass++; return; }
  fail++;
  console.log('FAIL  ' + name + ': got ' + g + ' want ' + w);
}
function ok_(name, cond) { eq(name, !!cond, true); }

var tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'food-'));
var BBOX = '--bbox=-44.60,33.85,-44.40,33.99';

// 0.001 degree of latitude is 111 m; of longitude here, about 92 m.
function n(id, x, y, tags) {
  return 'n' + id + ' v1 dV c0 t i0 u T' + tags + ' x' + x + ' y' + y;
}
var opl = [
  // Harrowen Square
  n(1, -44.5000, 33.9000, 'amenity=restaurant,name=Pretend%20%Pizza,opening_hours=Mo-Su%20%11%3a%00-22%3a%00,'
    + 'addr:housenumber=12,addr:street=Harrowen%20%Square,addr:city=Harrowen'),
  n(2, -44.5007, 33.9000, 'amenity=fast_food,name=Burger%20%Barn,brand=Burger%20%Barn'),
  n(3, -44.5000, 33.9008, 'amenity=cafe,name=Corner%20%Cafe'),
  n(4, -44.5010, 33.9010, 'shop=convenience,name=Quick%20%Stop'),
  n(5, -44.5015, 33.9005, 'amenity=fast_food,brand=Burger%20%Barn'),
  // a building drawn as a way, its corners carried along untagged
  'n100 v1 dV c0 t i0 u T x-44.5004 y33.8994',
  'n101 v1 dV c0 t i0 u T x-44.5002 y33.8994',
  'n102 v1 dV c0 t i0 u T x-44.5002 y33.8992',
  'w200 v1 dV c0 t i0 u Tamenity=restaurant,name=Noodle%20%Nook Nn100x-44.5004y33.8994,n101x-44.5002y33.8994,n102x-44.5002y33.8992,n100x-44.5004y33.8994',
  // ...and the same restaurant again as a node inside it (one place)
  n(6, -44.50028, 33.89932, 'amenity=restaurant,name=Noodle%20%Nook'),
  // Kestrel Parkway: 0.0019 degrees of longitude apart, about 175 m
  n(10, -44.4800, 33.9300, 'amenity=fast_food,name=Taco%20%Town'),
  n(11, -44.4781, 33.9300, 'amenity=restaurant,name=Fancy%20%Steakhouse,'
    + 'opening_hours=Mo-Sa%20%17%3a%00-23%3a%00%3b%%20%Su%20%off,addr:street=Kestrel%20%Parkway'),
  n(12, -44.4762, 33.9300, 'amenity=pharmacy,name=Pill%20%Place'),
  n(13, -44.4743, 33.9300, 'shop=supermarket,name=Big%20%Grocer'),
  n(14, -44.4724, 33.9300, 'amenity=fast_food,name=Taco%20%Town'),
  // on its own
  n(20, -44.5200, 33.9150, 'amenity=cafe,name=Lonely%20%Beans'),
  // not kept
  n(30, -44.5001, 33.9001, 'amenity=bank,name=Some%20%Bank'),
  'r40 v1 dV c0 t i0 u Tamenity=food_court,name=Food%20%Hall Mw200@',
  n(41, -44.3000, 33.9000, 'amenity=pub,name=Far%20%Pub')
].join('\n') + '\n';
var OPL = path.join(tmp, 'food.opl'), IDX = path.join(tmp, 'food.json');
fs.writeFileSync(OPL, opl);

function offline() {
  var r = cp.spawnSync('python3', [path.join(ROOT, 'tools', 'food_index.py'), 'georgia.osm.pbf', IDX,
                                   BBOX, '--opl', OPL], { encoding: 'utf8' });
  eq('the exporter runs on OPL with no osmium', r.status, 0);
  ok_('...and says what it kept and dropped', /kept 12 places \(0 with no name or brand, 2 with opening hours, 1 with an address\); dropped 1 relation, 0 no location, 1 outside the box, 1 the same place twice/.test(r.stderr));
  var doc = JSON.parse(fs.readFileSync(IDX, 'utf8'));
  eq('the file: its format, and no box or place but the ones given', [doc.format, doc.bbox, doc.places.length],
     ["uberscan-food/1", [-44.6, 33.85, -44.4, 33.99], 12]);
  var nook = doc.places.filter(function (p) { return p[3] === 'Noodle Nook'; });
  eq('a restaurant drawn as its building is kept once, at the middle of its corners',
     [nook.length, nook[0][0], nook[0][1]], [1, 33899333, -44500267]);
  ok_('a bank is not a place a delivery app picks up from',
      !doc.places.some(function (p) { return p[3] === 'Some Bank'; }));
  var unnamed = doc.places.filter(function (p) { return !p[3]; });
  eq('a place with a brand and no name keeps the brand', unnamed.map(function (p) { return p[4]; }), ['Burger Barn']);

  var got = F.read(doc);
  eq('read: every place, with its kind group and the name a driver knows it by',
     [got.places.length, got.error, got.places.filter(function (p) { return p.group === 'store'; }).length,
      got.places.filter(function (p) { return p.name === 'Burger Barn'; }).length], [12, null, 3, 2]);
  eq('read: anything that is not the index is no places, and says so',
     [F.read({ format: 'uberscan-streets/1' }).places.length, !!F.read(null).error], [0, true]);

  var c = F.cluster(got.places);
  eq('two commercial areas, biggest first; the lone cafe in neither',
     [c.areas.map(function (a) { return a.count; }), c.alone], [[6, 5], 1]);
  var sq = c.areas[0], pk = c.areas[1];
  eq('the square: what it holds, and the names a driver knows it by, the repeated chain first',
     [sq.id, sq.groups, sq.names[0], sq.named], [1, { food: 5, drink: 0, store: 1 }, 'Burger Barn', 5]);
  ok_('the parkway is one area though it is 0.7 km end to end (a corridor)', pk.spanM > 300 && pk.count === 5);
  var at = F.locator(got.places, c);
  eq('a pickup at the square\'s door is in the square', at(33.9002, -44.5003).id, 1);
  eq('a pickup by the parkway\'s far END is in the parkway, though its middle is 350 m off',
     at(33.9302, -44.4722).id, 2);
  eq('a pickup by the lone cafe is in no area; one in a field is in nothing',
     [at(33.9150, -44.5200), at(33.9600, -44.4500)], [null, null]);
  eq('...and a position that is not one is in nothing', [at(null, 1), at(NaN, NaN)], [null, null]);
  var tight = F.cluster(got.places, { linkM: 120 });
  ok_('at a tighter link the parkway falls apart and is no area', tight.areas.length === 1 && tight.areas[0].count >= 4);
  eq('clustering is the same twice over one file (the numbering does not move)',
     JSON.stringify(F.cluster(got.places).areas.map(function (a) { return [a.id, a.count, a.lat]; })),
     JSON.stringify(c.areas.map(function (a) { return [a.id, a.count, a.lat]; })));

  // Advice.chainOf, the key the map ranks chains by.
  eq('chainOf: every branch of a chain is one key',
     ['Burger King (1450 Oak St)', 'Burger King - Main', 'BURGER KING #212', 'Burger King, Elmford']
       .map(A.chainOf), ['burger king', 'burger king', 'burger king', 'burger king']);
  eq('chainOf: a curly apostrophe is the straight one', A.chainOf('Steak \u2019n Shake'), "steak 'n shake");
  eq('chainOf: an address, a scrap, or nothing is not a restaurant',
     [A.chainOf('1450 Oak St'), A.chainOf('Ab'), A.chainOf(''), A.chainOf(null)], [null, null, null, null]);

  // Which branch an offer came from, by the car's own fix.
  var P = got.places;
  function idx(name) { return P.map(function (p) { return p.name; }).indexOf(name); }
  var find = F.branchFinder(P, A.chainOf);
  eq('a chain with one branch near the car is that branch (2.4 km off)',
     find('Fancy Steakhouse (Kestrel Pkwy)', 33.95, -44.49), { place: idx('Fancy Steakhouse'), why: null });
  eq('two branches near the car, 0.7 km apart, are left alone rather than the nearer taken',
     find('Taco Town', 33.9300, -44.4799), { place: -1, why: 'two near the car' });
  eq('one branch mapped twice, by its name and by its brand 90 m apart, is one branch',
     find('Burger Barn', 33.95, -44.49).place, idx('Burger Barn'));
  eq('a car past six miles, a name not in the index, no name and no fix: nothing, and why',
     [find('Fancy Steakhouse', 33.93, -44.60).why, find('Mystery Wings', 33.93, -44.48).why,
      find(null, 33.93, -44.48).why, find('Taco Town', null, null).why],
     ['none near the car', 'not in the index', 'no chain name', 'no fix']);

  // Open now, off OpenStreetMap's hours (Dec 13 2026 is a Sunday).
  function on(d, h, m) { return new Date(2026, 11, 13 + d, h, m || 0); }
  eq('opening hours: the common forms, past midnight, a day off, a later rule over an earlier one',
     [F.openAt('24/7', on(0, 3)), F.openAt('Mo-Fr 10:00-22:00; Sa,Su 11:00-23:00', on(1, 23)),
      F.openAt('Mo-Fr 10:00-22:00; Sa,Su 11:00-23:00', on(0, 22, 30)), F.openAt('Mo-Su 10:30-02:00', on(2, 1, 30)),
      F.openAt('Mo-Su 10:30-02:00', on(2, 2, 30)), F.openAt('Mo-Su 11:00-21:00; Fr off', on(5, 12)),
      F.openAt('Mo-Th 11:00-14:00,17:00-21:00', on(1, 15)), F.openAt('Su-Tu 09:00-17:00', on(0, 10)),
      F.openAt('Mo-Fr 06:00-21:00; PH off', on(1, 7))],
     [true, false, true, true, false, false, false, true, true]);
  eq('...and what the reader does not follow is not known, never shut',
     [F.openAt('sunrise-sunset', on(1, 12)), F.openAt('Jan-Mar Mo 10:00-12:00', on(1, 11)),
      F.openAt('10:00+', on(1, 11)), F.openAt(null, on(1, 11))], [null, null, null, null]);
  var gotP = got.places;
  eq('the index keeps a place\'s hours and its address (a number and a street, and the town)',
     [gotP[idx0('Pretend Pizza')].hours, gotP[idx0('Pretend Pizza')].addr, gotP[idx0('Fancy Steakhouse')].addr],
     ['Mo-Su 11:00-22:00', '12 Harrowen Square, Harrowen', null]);
  function idx0(name) { return gotP.map(function (p) { return p.name; }).indexOf(name); }
  var oc = F.openCounts(gotP, c, on(1, 22, 30));
  eq('a Monday at 22:30: the square counts all but its shut pizza; the parkway keeps its steakhouse',
     oc.map(function (o) { return [o.open, o.unknown, o.shown]; }), [[0, 5, 5], [1, 4, 5]]);
  eq('labels: the big one always, a small one on top of it never, one with room kept',
     F.declutter([{ x: 100, y: 100, w: 40, h: 20, rank: 74 }, { x: 110, y: 104, w: 30, h: 20, rank: 12 },
                  { x: 300, y: 100, w: 30, h: 20, rank: 11 }]), [0, 2]);
  eq('badge sizes by how many, and a third the steps counting the cards\' places',
     [F.sizeOf(10), F.sizeOf(20), F.sizeOf(74), F.sizeOf(6, true), F.sizeOf(7, true), F.sizeOf(17, true)],
     ['s', 'm', 'l', 's', 'm', 'l']);
  // The places the cards have named (/api/offered's rows).
  var off = F.offeredPlaces(gotP, A.chainOf, [['Pretend Pizza (Harrowen Sq)', 3], ['Fancy Steakhouse', 2],
    ['Taco Town', 2], ['Nowhere Diner', 2], ['Tallett Pkwy NW', 2], ['Corner Cafe', 1], 'junk']);
  var tacos = gotP.map(function (p, i) { return p.name === 'Taco Town' ? i : -1; }).filter(function (i) { return i >= 0; });
  eq('offered, by name alone: a local name its place, a chain every branch, a name not mapped or a street nothing',
     [off.places, off.only[idx0('Pretend Pizza')], tacos.length, tacos.every(function (i) { return off.only[i] === 2; }),
      off.names, off.of], [4, 3, 2, true, 3, 5]);
  eq('...a name read once is not enough (a misread as often as a place)', [off.once, off.only[idx0('Corner Cafe')]], [1, undefined]);
  var towny = ['Kennet Grill', 'Kennet Pizza', 'Kennet Wok', 'Kennet Bagels', 'Brindle Bread', 'Brindle Bread']
    .map(function (nm, i) { return { name: nm, lat: 33.9 + i / 1000, lon: -44.5 }; });
  var spread = F.offeredPlaces(towny, A.chainOf, [['Kennet', 5], ['Brindle', 5]]);
  eq('...and a card name that starts four restaurants\' names is a town\'s word, left out; one name at two branches stays',
     [spread.spread, Object.keys(spread.only).map(Number)], [1, [4, 5]]);
  eq('...and the counts at six on a Monday hold those only: the square its pizza, the parkway its steakhouse and both tacos',
     F.openCounts(gotP, c, on(1, 18), off.only).map(function (o) { return o.shown; }), [1, 3]);
  eq('...and the next area\'s address is one of them',
     F.nearestBig(gotP, c, F.openCounts(gotP, c, on(1, 12), off.only), 33.9000, -44.5300, on(1, 12), 1, off.only).addr,
     '12 Harrowen Square, Harrowen');
  var nb = F.nearestBig(gotP, c, null, 33.9000, -44.5300, on(1, 12), 5);
  eq('the nearest big area from 2.7 km west: east, its address to type, and how many',
     [nb.area.id, nb.toward, nb.addr, nb.by, nb.shown, nb.inside], [1, 'E', '12 Harrowen Square, Harrowen', 'Pretend Pizza', 6, false]);
  eq('a tap on the parkway\'s badge is the parkway; one a finger off the square\'s edge is the square; one in a field, none',
     [F.areaNear(c, null, 33.9300, -44.4762, 0), F.areaNear(c, null, 33.9026, -44.5005, 120),
      F.areaNear(c, null, 33.9600, -44.4500, 50)], [1, 0, -1]);
  eq('...the same tap with no finger\'s width is outside it', F.areaNear(c, null, 33.9026, -44.5005, 0), -1);
  eq('...and the tapped area is described as the nearest is: which way, its address',
     [F.describeArea(gotP, c, null, 0, 33.9000, -44.5300, on(1, 12)).toward,
      F.describeArea(gotP, c, null, 0, 33.9000, -44.5300, on(1, 12)).addr],
     ['E', '12 Harrowen Square, Harrowen']);
  eq('...inside it, it says so; with no fix, nothing',
     [F.nearestBig(gotP, c, null, 33.9003, -44.5005, on(1, 12), 5).inside, F.nearestBig(gotP, c, null, null, null)],
     [true, null]);

  eq('a dot grows with the offers that named it', [F.dotSize(0, 4), F.dotSize(5, 4), F.dotSize(20, 4)], [4, 5, 6]);
  // By the road: the quickest big area, or a bigger one a little further.
  eq('by road: the quickest; one 1.5x as big within three more minutes instead; one past that, not; none reached, nothing',
     [F.pickByDrive([{ index: 1, shown: 9, sec: 300 }, { index: 2, shown: 20, sec: 420 }, { index: 3, shown: 40, sec: 700 }]).index,
      F.pickByDrive([{ index: 1, shown: 9, sec: 300 }, { index: 2, shown: 12, sec: 360 }]).index,
      F.pickByDrive([{ index: 1, shown: 9, sec: 300 }, { index: 2, shown: 30, sec: 900 }]).index,
      F.pickByDrive([{ index: 1, shown: 9, sec: null }])], [2, 1, 1, null]);
  eq('...asked of the big areas nearest the car, nearest first',
     F.bigNear(c, null, 33.9000, -44.5300, 5).map(function (x) { return x.index; }), [0, 1]);

  // Where offers come while you wait: the square every 5 minutes, the parkway
  // every 15, the same evenings; a trip between them counts nowhere.
  var wo = [];
  for (var d = 0; d < 4; d++) {
    var t0 = new Date(2026, 11, 7 + d, 19, 0).getTime();
    for (var k = 0; k < 12; k++) wo.push({ at: t0 + k * 5 * 60000, lat: 33.9002, lon: -44.5005 });
    var t1 = t0 + 60 * 60000 + 25 * 60000;
    for (var m = 0; m < 6; m++) wo.push({ at: t1 + m * 15 * 60000, lat: 33.9300, lon: -44.4762 });
  }
  var wr = F.waitRates(wo, c, A.blockOf, 3);
  var sqW = wr.areas.filter(function (x) { return x.area === 0; })[0], pkW = wr.areas.filter(function (x) { return x.area === 1; })[0];
  eq('waiting: the square 12 an hour, the parkway 4, against the same evenings\' rate; the square first',
     [Math.round(sqW.rate), Math.round(pkW.rate), sqW.ratio > 1.3, pkW.ratio < 0.7, wr.areas[0].area], [12, 4, true, true, 0]);
  ok_('...and a gap that clear is past chance', sqW.p < 0.05 && pkW.p < 0.05);
  eq('...a trip from one to the other is a pair in neither; two hours a floor',
     [wr.pairs, F.waitRates(wo.slice(0, 8), c, A.blockOf).areas[0].ratio], [64, null]);

  // One restaurant spelt two ways (the owner's thirty commonest misses).
  function same(card, osm) { return F.sameName(F.words(A.chainOf(card)), F.words(A.chainOf(osm))); }
  eq('the card longer, OpenStreetMap longer, an apostrophe, an "&", two words run together: one place',
     [same('Popeyes Louisiana Chicken', 'Popeyes'), same('Panera', 'Panera Bread'),
      same('Papa Johns Pizza', 'Papa John\u2019s'), same('Kennets Cafe and Grill', "Kennet's Cafe & Grill"),
      same('Brindlewood Asian Cuisine', 'Brindle Wood Asian Cuisine')], [true, true, true, true, true]);
  eq('a word every menu has, a few letters, or a different second word: not one place',
     [same('Cafe', 'Cafe Alsace'), same('Pizza', 'Pizza Hut'), same('Bo', 'Bojangles'),
      same('Dollar General', 'Dollar Tree'), same('Taco', 'Taco Town')], [false, false, false, false, false]);
  var Q = [{ name: 'Harrowen Hot Dogs', lat: 33.9000, lon: -44.5000 },
           { name: 'Harrowen Hot Dogs', lat: 33.9000, lon: -44.4500 },
           { name: 'Tallett Pkwy NW', lat: 33.9000, lon: -44.5000 }];
  var findQ = F.branchFinder(Q, A.chainOf);
  eq('the nearer branch, when the next is 3x as far or more, is taken; closer than that it is not',
     [findQ('Harrowen Hot Dogs Kennet', 33.9000, -44.4990).place,
      findQ('Harrowen Hot Dogs', 33.9000, -44.4800).why], [0, 'two near the car']);
  eq('a card whose pickup is a street is no restaurant, even where one is mapped by that name',
     findQ('Tallett Pkwy NW', 33.9000, -44.5000).why, 'a street, not a restaurant');

  // Where the GPS says taken orders really picked up, off the order rows.
  function order(offer, pay, pickups, extra) {
    return Object.assign({ kind: 'order', id: 'h-' + offer, offer: offer, places: true, at: 5,
                           card: { pay: pay, pickup: pickups[0] && pickups[0].name },
                           times: { took: 1 }, pickups: pickups }, extra || {});
  }
  var seen = F.visits([
    // an add-on: the card's own pickup, and a second store on the way
    order('o1', 23.07, [{ name: 'Pretend Pizza', at: { lat: 33.9001, lon: -44.5001 }, visited: true },
                        { name: 'Corner Cafe', at: { lat: 33.9009, lon: -44.5001 }, visited: true }]),
    order('o2', 7.31, [{ name: 'Pretend Pizza', at: { lat: 33.8999, lon: -44.4999 }, visited: true }]),
    order('o3', 9.00, [{ name: 'Taco Town', at: { lat: 33.9300, lon: -44.4800 }, visited: false }]),
    order('o4', 9.00, [{ name: 'Taco Town', at: { lat: 33.9300, lon: -44.4800 }, visited: true }],
          { places: false }),
    order('o5', 12.50, [{ name: 'Mystery Wings', at: { lat: 33.9600, lon: -44.4500 }, visited: true }]),
    { kind: 'drop', offer: 'o6' }, null
  ], P, A.chainOf);
  eq('visits: one spot a restaurant the car reached, the most used first, a pin with no restaurant kept where it is',
     seen.spots.map(function (s) { return [s.name, s.place, s.took.map(function (t) { return t.pay; })]; }),
     [['Pretend Pizza', idx('Pretend Pizza'), [23.07, 7.31]], ['Corner Cafe', idx('Corner Cafe'), [23.07]],
      ['Mystery Wings', -1, [12.5]]]);
  eq('visits: each offer starts at the pickup its card named, not an add-on\'s second store',
     [seen.byOffer.o1.name, seen.byOffer.o2.name, seen.byOffer.o5.lat], ['Pretend Pizza', 'Pretend Pizza', 33.96]);
  ok_('visits: a pickup never reached, or an order kept without places, ties nothing',
      !seen.byOffer.o3 && !seen.byOffer.o4 && !seen.byOffer.o6);
}

// The restaurant layer draws on ONE canvas a page (the owner, 19 Dec 2026:
// "The map can run a bit rough"). Leaflet keeps a renderer on the map after
// its shapes are gone, so a canvas made each draw was a canvas more after
// every zoom: twenty zooms left twenty-four in the panel's pane. Measured in
// a browser when fixed; held here by the source, as the suite has no browser.
{
  ['live.html', 'map.html'].forEach(function (f) {
    var src = fs.readFileSync(path.join(ROOT, f), 'utf8');
    var made = src.match(/L\.canvas\(/g) || [];
    var kept = src.match(/(liveFoodCanvas|foodCanvas) \|\| \(\1 = L\.canvas\(/g) || [];
    eq(f + ' makes its restaurant canvas once and keeps it', made.length, kept.length);
    ok_(f + ' draws the dots near the view only, and again on a pan past them',
        /DotBounds = near/.test(src) && /DotBounds\.contains\(/.test(src));
  });
}

// AN AREA BY A NAME THE DRIVER KNOWS (F.areaSummary; the owner's
// phone snap of 20 Dec 2026). Invented places: named by its busiest
// restaurant and that one's street, offers tied here before card counts,
// one row a name however many branches, the unseen counted, never listed.
{
  var sp = [
    { lat: 33.900, lon: -44.500, name: 'Taco Hut', group: 'food', addr: '12 Tallett Pkwy, Harrowen', hours: 'Mo-Su 10:00-22:00' },
    { lat: 33.9005, lon: -44.5005, name: 'Bagel Bay', group: 'food', addr: '40 Belvan Rd, Harrowen' },
    { lat: 33.9008, lon: -44.5002, name: 'Taco Hut', group: 'food', addr: '90 Tallett Pkwy, Harrowen' },
    { lat: 33.9002, lon: -44.5009, name: 'Quiet Diner', group: 'food', addr: '7 Belvan Rd, Harrowen', hours: 'Mo-Su 06:00-09:00' },
    { lat: 33.9001, lon: -44.5001, group: 'store' }
  ];
  var sc = { areas: [{ id: 4, lat: 33.9004, lon: -44.5004, spanM: 120, count: 5, members: [0, 1, 2, 3, 4], names: ['Bagel Bay'] }] };
  var noon = new Date(2026, 11, 16, 12, 0);
  var su = F.areaSummary(sp, sc, 0, { 0: 2, 2: 1 }, { 0: 9, 1: 14, 2: 9 }, noon);
  eq('an area is named by its busiest restaurant and that one\'s street', su.name, 'Taco Hut · Tallett Pkwy');
  eq('...the offers tied to its places by GPS, summed', su.offers, 3);
  eq('...its branches one row, offers here before the cards\' count',
     su.top.map(function (r) { return [r.name, r.tied, r.cards]; }), [['Taco Hut', 3, 9], ['Bagel Bay', 0, 14]]);
  eq('...the places no card has named counted, not listed', su.unseen, 1);
  eq('...open by their hours apart from those with none, over the places the map draws (a shop off the cards is not one)',
     [su.open, su.noHours, su.places], [1, 2, 4]);
  var none = F.areaSummary(sp, sc, 0, null, null, null);
  eq('nothing tied and no cards: the area by the street nearest its middle, and nothing listed',
     [none.top.length, none.offers, /^Bagel Bay · /.test(none.name)], [0, 0, true]);
  eq('no area there: null', F.areaSummary(sp, sc, 3, {}, null, null), null);
  eq('a street off an address, its number gone', F.streetOf('12B Tallett Pkwy, Harrowen'), 'Tallett Pkwy');
  eq('...and none off no address', F.streetOf(undefined), null);
  eq('a list of house numbers is a house number', [F.streetOf('282, 284 Tallett Pkwy, Harrowen'), F.streetOf('282;284 Tallett Pkwy')],
     ['Tallett Pkwy', 'Tallett Pkwy']);
  eq('...and a street with no number is kept whole', F.streetOf('Tallett Pkwy, Harrowen'), 'Tallett Pkwy');
}

// THE LINE UNDER THE PANEL'S MAP (F.nextLine; the owner, 20 Dec 2026: "easy
// to read and understand while driving"). Two invented areas: a big one
// north-east of the car and a bigger one farther east. Leads with an arrow
// and the minutes; minutes only from the router; an area missing from the
// router's answer is unknown, not far; the drop line is the lead and the
// address; inside an area it says so; idle long and far, "Thin here".
{
  var lp = [], k;
  for (k = 0; k < 24; k++) lp.push({ lat: 33.900 + (k % 5) * 0.0004, lon: -44.500 + Math.floor(k / 5) * 0.0004,
    name: 'Near ' + k, group: 'food', addr: (100 + k) + ' Tallett Pkwy, Harrowen' });
  for (k = 0; k < 40; k++) lp.push({ lat: 33.905 + (k % 6) * 0.0004, lon: -44.440 + Math.floor(k / 6) * 0.0004,
    name: 'Far ' + k, group: 'food', addr: (200 + k) + ' Belvan Rd, Harrowen' });
  var lc = F.cluster(lp);
  var near = lc.areas.findIndex(function (a) { return a.lon < -44.47; });
  var far = lc.areas.findIndex(function (a) { return a.lon > -44.47; });
  var car = { lat: 33.890, lon: -44.510 };
  var base = { places: lp, clustered: lc, counts: null, only: null, lat: car.lat, lon: car.lon, when: null, tapped: -1 };
  var txt = function (r) { return r ? r.parts.map(function (q) { return q.t; }).join('') : null; };
  var lead = function (r) { return r ? r.parts.filter(function (q) { return q.b; }).map(function (q) { return q.t; }).join('') : null; };
  eq('two big areas in the invented town', [near >= 0, far >= 0], [true, true]);
  var crow = F.nextLine(base);
  eq('no router: miles as the crow flies, never minutes, to the nearest', [lead(crow), crow.pick < 0 ? 'nearest' : crow.pick, crow.mins.length],
     ['↗ ' + (F.metres(car.lat, car.lon, lc.areas[near].lat, lc.areas[near].lon) / 1609.344).toFixed(1) + ' mi', 'nearest', 0]);
  var road = F.nextLine(Object.assign({}, base, { secs: (function () { var o = {}; o[near] = 420; o[far] = 720; return o; })() }));
  eq('by road: the arrow and the minutes lead, then the area and the address', [lead(road), /^ busy area · 24 open · /.test(txt(road).slice(lead(road).length))],
     ['↗ 7 min', true]);
  eq('...the minutes under the nearest areas from the same answer', road.mins.map(function (m) { return Math.round(m.sec / 60); }), [7, 12]);
  var slow = F.nextLine(Object.assign({}, base, { secs: (function () { var o = {}; o[near] = 1500; o[far] = 1560; return o; })() }));
  eq('a bigger area within three minutes by road is chosen over the nearer', slow.pick, far);
  var half = F.nextLine(Object.assign({}, base, { secs: (function () { var o = {}; o[far] = 900; return o; })() }));
  eq('an area missing from the answer is unknown, not far: the one answered is chosen, and only it gets minutes',
     [half.pick, half.mins.length], [far, 1]);
  var drop = F.nextLine(Object.assign({}, base, { after: true, secs: (function () { var o = {}; o[near] = 420; return o; })() }));
  eq('the drop line: the lead and the address, no more', txt(drop), 'After this drop · ↗ 7 min · ' + drop.nb.addr);
  eq('...and no minutes on the map from the drop', drop.mins.length, 0);
  var inside = F.nextLine(Object.assign({}, base, { lat: lc.areas[near].lat, lon: lc.areas[near].lon }));
  eq('inside a big area it says so', txt(inside), '✓ In a busy area · 24 open');
  var lone = Object.assign({}, base, { lat: 33.850, lon: -44.560, idleLong: true, deadM: 1609 });
  eq('idle long and far from every big area: Thin here', [F.nextLine(lone).thin, /^Thin here · /.test(lead(F.nextLine(lone)))], [true, true]);
  eq('...not before the wait', F.nextLine(Object.assign({}, lone, { idleLong: false })).thin, false);
  eq('...and a tapped area is the tapped one, not thin', lead(F.nextLine(Object.assign({}, lone, { tapped: far }))).indexOf('Tapped · '), 0);
  eq('an arrow for every compass point', Object.keys(F.ARROWS).length, 8);
}

// The map page opens the area's sheet on a tap, its key folded, shops only
// where the cards named them, and the nearest-branch rings only zoomed in
// close; the panel's minutes are by road only and the drop line comes off
// the server's pin. Held by the source, as the suite has no browser (each
// was tried in one when made).
{
  var mp = fs.readFileSync(path.join(ROOT, 'map.html'), 'utf8');
  ok_('map.html: a tapped area opens its sheet, and the tap stops there',
      /bubblingMouseEvents: false/.test(mp) && /\.on\('click', function \(\) \{ areaSheet\(i\); \}\)/.test(mp));
  ok_('map.html: the key starts folded', /id="foodKeyBody" hidden/.test(mp) && /id="foodKeyBtn" aria-expanded="false"/.test(mp));
  ok_('map.html: a shop dot only where the cards named it', /p\.group === 'store' && !\(offered && offered\.only\[n\]\)/.test(mp));
  ok_('map.html: the nearest-branch rings only from FOOD_RINGS_AT', /if \(z >= FOOD_RINGS_AT\)/.test(mp) && /FOOD_RINGS_AT = 15/.test(mp));
  ok_('map.html: the privacy notice still says where the names go', /OpenStreetMap’s public\s+geocoder/.test(mp));
  var lv = fs.readFileSync(path.join(ROOT, 'live.html'), 'utf8');
  ok_('live.html: the drop line reads the server\'s pin, live, only with one order held',
      /foodAfter && holdingNow && heldSaid && !twoHeld\(\) \? heldSaid\.endAt : null/.test(lv));
  ok_('live.html: the router\'s answer kept by where it was asked from, not a 300 m cell',
      /FOOD_DRIVE_NEAR_M = 800/.test(lv) && !/foodDrive\.key/.test(lv));
  ok_('live.html: the overlay asked again after a failure', /\.catch\(function \(\) \{ liveFoodAgain\(\); \}\)/.test(lv));
  ok_('live.html: the car dot moved, not rebuilt, on a new fix', /hereCircle\.setLatLng\(\[d\.lat, d\.lon\]\)\.setRadius\(d\.err\)/.test(lv));
  ok_('live.html: no drop line while a card is up', /foodAfter = !want\.card;/.test(lv) && /foodIdle = !want\.card;\s*foodAfter = false;/.test(lv));
}

function freePort() {
  return new Promise(function (resolve) {
    var s = net.createServer().listen(0, '127.0.0.1', function () {
      var p = s.address().port;
      s.close(function () { resolve(p); });
    });
  });
}
async function serve(env) {
  var port = await freePort();
  var out = '';
  var proc = cp.spawn('node', [path.join(ROOT, 'server.js')], {
    env: Object.assign({}, process.env, { NUCBOX_FOOD_FILE: '', NUCBOX_STREETS: '', LITE: '' }, env,
      { PORT: String(port), HTTPS_PORT: '0', SCANNER: '0', JOURNAL: env.JOURNAL || path.join(tmp, 'j' + port + '.jsonl') }) });
  proc.stdout.on('data', function (d) { out += d; });
  proc.stderr.on('data', function (d) { out += d; });
  var base = 'http://127.0.0.1:' + port;
  for (var i = 0; i < 100; i++) {
    try { await fetch(base + '/api/status'); break; } catch (e) {
      await new Promise(function (r2) { setTimeout(r2, 100); });
    }
  }
  var gone = new Promise(function (r3) { proc.on('exit', r3); });
  return { base: base, said: function () { return out; },
           stop: function () { proc.kill(); return gone; } };
}
async function get(srv, u) {
  var res = await fetch(srv.base + u);
  var body = await res.json().catch(function () { return null; });
  return { status: res.status, body: body };
}

(async function () {
  try { offline(); } catch (e) {
    fail++;
    console.log('FAIL  the checks before the server threw: ' + (e && e.stack || e));
  }
  var bad = path.join(tmp, 'bad.json');
  fs.writeFileSync(bad, '{"format":"uberscan-streets/1"}');
  var nuc = await serve({ NUCBOX_FOOD_FILE: IDX });
  var none = await serve({});
  var broken = await serve({ NUCBOX_FOOD_FILE: bad });
  var lite = await serve({ NUCBOX_FOOD_FILE: IDX, LITE: '1' });
  try {
    var g = await get(nuc, '/api/food');
    eq('/api/food on the NucBox: the whole index', [g.status, g.body && g.body.format, g.body && g.body.places.length],
       [200, "uberscan-food/1", 12]);
    ok_('...and it says what it loaded at start', /Restaurant index: 12 places/.test(nuc.said()));
    var gz = await fetch(nuc.base + '/api/food', { headers: { 'Accept-Encoding': 'gzip' } });
    eq('...a HEAD or GET answers 200, a POST is not this endpoint',
       [gz.status, (await fetch(nuc.base + '/api/food', { method: 'HEAD' })).status,
        (await fetch(nuc.base + '/api/food', { method: 'POST' })).status !== 200], [200, 200, true]);
    g = await get(none, '/api/food');
    eq('unset (the rig): 404, configured false, and the map draws no layer',
       [g.status, g.body && g.body.configured], [404, false]);
    g = await get(broken, '/api/food');
    ok_('a file that is not an index: 503 and why, never an area with no restaurants',
        g.status === 503 && /not a restaurant index/.test(g.body && g.body.error));
    g = await get(lite, '/api/food');
    eq('lite never loads it, whatever is set', g.status, 404);

    // Where the car really picked up, for the panel's ✓ (pickupsRoute).
    var J = path.join(tmp, 'orders.jsonl'), now = Date.now();
    function row(id, took, pickups, extra) {
      return JSON.stringify(Object.assign({ kind: 'order', id: id, offer: 'o' + id, at: took + 60000,
        places: true, times: { took: took }, card: { pay: 9 }, pickups: pickups }, extra || {}));
    }
    fs.writeFileSync(J, [
      row('a', now - 3600000, [{ name: 'Pretend Pizza', at: { lat: 33.90001, lon: -44.50001 }, visited: true },
                               { name: 'Corner Cafe', at: { lat: 33.9008, lon: -44.5 }, visited: false }]),
      row('b', now - 7200000, [{ name: 'Pretend Pizza', at: { lat: 33.90003, lon: -44.49999 }, visited: true }]),
      row('c', now - 7200000, [{ name: 'Taco Town', at: { lat: 33.93, lon: -44.48 }, visited: true }], { places: false }),
      row('d', now - 200 * 86400000, [{ name: 'Taco Town', at: { lat: 33.93, lon: -44.48 }, visited: true }])
      , JSON.stringify({ id: 'x1', at: now - 3000000, pay: 9, pickup: 'Pretend Pizza', lat: 33.9001, lon: -44.5002, gpsOk: true })
      , JSON.stringify({ id: 'x2', at: now - 2900000, pay: 7, pickup: 'Pretend Pizza #2', lat: 33.9012, lon: -44.4991, gpsOk: true })
      , JSON.stringify({ id: 'x3', at: now - 2800000, pay: 7, pickup: 'Taco Town', lat: 33.93, lon: -44.48, gpsOk: false })
      , JSON.stringify({ id: 'x4', at: now - 2700000, pay: 7, pickup: 'Burger Barn', lat: 33.9, lon: -44.5, gpsOk: true })
      , JSON.stringify({ kind: 'mark', id: 'x4', hidden: true, at: now - 2600000 })
    ].join('\n') + '\n');
    var orders = await serve({ JOURNAL: J });
    var orderLite = await serve({ JOURNAL: J, LITE: '1' });
    try {
      g = await get(orders, '/api/pickups');
      eq('/api/pickups: one spot where two orders started (at the first pin), no unreached, placeless or old pickup, and no pay',
         g.body && g.body.spots, [{ lat: 33.90003, lon: -44.49999, name: 'Pretend Pizza', n: 2 }]);
      eq('...and lite has no map to mark', (await get(orderLite, '/api/pickups')).status, 404);
      g = await get(orders, '/api/offered');
      eq('/api/offered: each pickup name once with its offers, fix or none, no hidden row',
         g.body && g.body.rows, [['Pretend Pizza', 2], ['Taco Town', 1]]);
      eq('...and lite has none', (await get(orderLite, '/api/offered')).status, 404);
    } finally {
      await Promise.all([orders.stop(), orderLite.stop()]);
    }

    // The rig: no index of its own, the NucBox's relayed (foodRoute).
    var rig = await serve({ NUCBOX_STREETS: nuc.base });
    var rigLite = await serve({ NUCBOX_STREETS: nuc.base, LITE: '1' });
    var dead = await serve({ NUCBOX_STREETS: 'http://127.0.0.1:' + (await freePort()) });
    try {
      g = await get(rig, '/api/food');
      eq('the rig relays the NucBox\'s index, whole', [g.status, g.body && g.body.places.length], [200, 12]);
      await nuc.stop();
      g = await get(rig, '/api/food');
      eq('...and keeps its copy through a NucBox that has gone away', [g.status, g.body && g.body.places.length], [200, 12]);
      g = await get(rigLite, '/api/food');
      eq('a lite rig asks nothing', g.status, 404);
      g = await get(dead, '/api/food');
      ok_('a rig whose NucBox never answered: 502 and why, and no layer', g.status === 502 && /did not answer/.test(g.body && g.body.error));
    } finally {
      await Promise.all([rig.stop(), rigLite.stop(), dead.stop()]);
    }

    // The index read again when its file changes, with no restart (the
    // monthly rebuild renames a new one in); one that will not read keeps
    // the index already served (the review of 20 Dec 2026).
    var live = path.join(tmp, 'live.json');
    fs.copyFileSync(IDX, live);
    var moved = await serve({ NUCBOX_FOOD_FILE: live, FOOD_STAT_MS: '50' });
    try {
      var doc = JSON.parse(fs.readFileSync(IDX, 'utf8'));
      doc.places = doc.places.slice(0, 7);
      fs.writeFileSync(live + '.new', JSON.stringify(doc));
      fs.renameSync(live + '.new', live);
      fs.utimesSync(live, new Date(), new Date(Date.now() + 5000));
      await new Promise(function (r) { setTimeout(r, 120); });
      g = await get(moved, '/api/food');
      eq('a rebuilt index is served on the next ask, no restart', g.body && g.body.places.length, 7);
      fs.writeFileSync(live, '{"format":');
      fs.utimesSync(live, new Date(), new Date(Date.now() + 10000));
      await new Promise(function (r) { setTimeout(r, 120); });
      g = await get(moved, '/api/food');
      eq('...and one that will not read keeps the index already served', [g.status, g.body && g.body.places.length], [200, 7]);
      ok_('...and says so in the log', /still served/.test(moved.said()));
    } finally {
      await moved.stop();
    }

    // A stale relayed copy is answered at once, not after the NucBox's 20 s;
    // with no copy a failure is answered at once for a minute.
    var nuc2 = await serve({ NUCBOX_FOOD_FILE: IDX });
    var stale = await serve({ NUCBOX_STREETS: nuc2.base, FOOD_RELAY_MS: '1' });
    var dead2 = await serve({ NUCBOX_STREETS: 'http://127.0.0.1:' + (await freePort()) });
    try {
      g = await get(stale, '/api/food');
      eq('a rig with a copy', g.body && g.body.places.length, 12);
      await nuc2.stop();
      var t0 = Date.now();
      g = await get(stale, '/api/food');
      ok_('...past its age with the NucBox gone, the copy at once', g.status === 200 && Date.now() - t0 < 3000);
      await get(dead2, '/api/food');
      t0 = Date.now();
      g = await get(dead2, '/api/food');
      ok_('a rig whose NucBox just failed answers the next ask at once', g.status === 502 && Date.now() - t0 < 1000);
    } finally {
      await Promise.all([stale.stop(), dead2.stop()]);
    }
  } catch (e) {
    fail++;
    console.log('FAIL  the server checks threw: ' + (e && e.stack || e));
  } finally {
    await Promise.all([nuc.stop(), none.stop(), broken.stop(), lite.stop()]);
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(fail ? '\n' + pass + ' passed, ' + fail + ' FAILED'
                   : '\nAll ' + pass + ' restaurant map checks passed');
  process.exit(fail ? 1 : 0);
})().catch(function (e) {
  console.log('FAIL  the suite itself threw: ' + (e && e.stack || e));
  process.exit(1);
});
