/* Where the restaurants are, grouped into the commercial areas they cluster in.
 *
 * The owner, Dec 2026: "a map of restaurants could be used to visualize where
 * they are clustered, since they're usually concentrated in commercial areas,
 * and it would help me find where those are around me instead of guessing."
 *
 * Read by map.html off /api/food (the NucBox's own server, NUCBOX_FOOD_FILE,
 * written by tools/food_index.py from the OpenStreetMap extract). Pure: no
 * page, no network, the same answer in node and in a browser.
 *
 * WHAT AN AREA IS. Places chained to each other by gaps of at most LINK_M:
 * two restaurants 150 m apart are one area, and so is a third 150 m past the
 * second. A strip mall, a food court and the pads round a shopping centre come
 * out as one; the next shopping centre a mile up the road is another. Under
 * MIN_PLACES chained together is not a commercial area, it is a restaurant on
 * its own, and is kept as a place without an area.
 *
 * The chain can run along a road, and an area can be a corridor rather than a
 * blob. That is deliberate — a commercial strip IS where the pickups come
 * from — and it is why `areaOf` matches a pickup to the area of its nearest
 * PLACE, never to a circle round the area's middle: a corridor's middle can be
 * a mile from either end.
 *
 * WHAT IT DOES NOT SAY. Which area pays more. That is Advice.areas' to say,
 * with the hour held still and a permutation test, over the offers that were
 * placed inside each area (map.html's restaurant ranking); a count of
 * restaurants is where the work CAN come from, not what it pays. AUDITS.md,
 * Settled, "A heat map of $/hr by area", is why no colour here is a rate.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.FoodAreas = factory();
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var FORMAT = 'uberscan-food/1';
  // 200 m: across a car park and over a four-lane road, not across a
  // neighbourhood. Tried on invented layouts: at 300 m two shopping centres
  // half a mile apart along one road already chained into one; at 120 m a
  // strip mall's two ends split where a bank sits between them.
  var LINK_M = 200;
  var MIN_PLACES = 4;
  // How far a pickup may be from an area's nearest place and still be in it:
  // a geocoded pickup lands on the door, the street or the building's middle,
  // and a restaurant's OSM point on one of the others.
  var NEAR_M = 250;
  // The kind groups the page draws, from tools/food_index.py's KINDS by name.
  var GROUP = { 'amenity=restaurant': 'food', 'amenity=fast_food': 'food',
                'amenity=cafe': 'food', 'amenity=food_court': 'food',
                'amenity=ice_cream': 'food', 'amenity=bar': 'drink',
                'amenity=pub': 'drink', 'amenity=pharmacy': 'store',
                'shop=supermarket': 'store', 'shop=convenience': 'store',
                'shop=bakery': 'food', 'shop=deli': 'food', 'shop=alcohol': 'store' };

  function metres(aLat, aLon, bLat, bLon) {
    var k = Math.cos((aLat + bLat) / 2 * Math.PI / 180);
    var dy = (aLat - bLat) * 111320, dx = (aLon - bLon) * 111320 * k;
    return Math.sqrt(dx * dx + dy * dy);
  }

  /* The file, read into places: {lat, lon, kind, group, name}. A file of
     another format, or none, is no places and says so. */
  function read(doc) {
    if (!doc || doc.format !== FORMAT || !Array.isArray(doc.places)) {
      return { places: [], error: 'not a restaurant index (' + FORMAT + ')' };
    }
    var scale = Math.pow(10, doc.e || 6), kinds = doc.kinds || [];
    var places = [];
    doc.places.forEach(function (p) {
      if (!Array.isArray(p) || typeof p[0] !== 'number' || typeof p[1] !== 'number') return;
      var kind = kinds[p[2]] || null;
      places.push({ lat: p[0] / scale, lon: p[1] / scale, kind: kind,
                    group: GROUP[kind] || 'food', name: p[3] || p[4] || null,
                    brand: p[4] || null,
                    hours: typeof p[5] === 'string' && p[5] ? p[5] : null,
                    addr: typeof p[6] === 'string' && p[6] ? p[6] : null });
    });
    return { places: places, error: null };
  }

  // A grid of LINK_M cells: a place's neighbours within LINK_M are in its own
  // cell or the eight round it, so the chaining is linear in the places
  // rather than every place against every other (a metro has thousands).
  function gridOf(places, cellM) {
    var lat0 = places.length ? places[0].lat : 0;
    var k = Math.cos(lat0 * Math.PI / 180);
    var cy = cellM / 111320, cx = cellM / (111320 * (k || 1));
    var cells = {};
    function key(i, j) { return i + ':' + j; }
    places.forEach(function (p, n) {
      var i = Math.floor(p.lon / cx), j = Math.floor(p.lat / cy);
      (cells[key(i, j)] = cells[key(i, j)] || []).push(n);
    });
    return {
      near: function (lat, lon) {
        var i = Math.floor(lon / cx), j = Math.floor(lat / cy), out = [];
        for (var a = -1; a <= 1; a++) {
          for (var b = -1; b <= 1; b++) {
            var c = cells[key(i + a, j + b)];
            if (c) out.push.apply(out, c);
          }
        }
        return out;
      }
    };
  }

  /* The areas, biggest first, each {id, lat, lon, count, groups, names,
     spanM, members}; and which area each place is in (`of`, -1 for none). */
  function cluster(places, opts) {
    opts = opts || {};
    var link = opts.linkM || LINK_M, min = opts.min || MIN_PLACES;
    var grid = gridOf(places, link);
    var comp = new Array(places.length), next = 0;
    for (var s = 0; s < places.length; s++) {
      if (comp[s] !== undefined) continue;
      comp[s] = next;
      var stack = [s];
      while (stack.length) {
        var at = places[stack.pop()];
        var near = grid.near(at.lat, at.lon);
        for (var q = 0; q < near.length; q++) {
          var o = near[q];
          if (comp[o] !== undefined) continue;
          if (metres(at.lat, at.lon, places[o].lat, places[o].lon) <= link) {
            comp[o] = next;
            stack.push(o);
          }
        }
      }
      next++;
    }
    var groups = {};
    places.forEach(function (p, n) { (groups[comp[n]] = groups[comp[n]] || []).push(n); });
    var areas = [];
    Object.keys(groups).forEach(function (c) {
      var m = groups[c];
      if (m.length < min) return;
      var lat = 0, lon = 0, kinds = { food: 0, drink: 0, store: 0 }, names = {};
      m.forEach(function (n) {
        var p = places[n];
        lat += p.lat; lon += p.lon;
        kinds[p.group] = (kinds[p.group] || 0) + 1;
        if (p.name) names[p.name] = (names[p.name] || 0) + 1;
      });
      lat /= m.length; lon /= m.length;
      var span = 0;
      m.forEach(function (n) { span = Math.max(span, metres(lat, lon, places[n].lat, places[n].lon)); });
      // The names a driver knows the area by: the most repeated first (a
      // chain with two branches inside it), then alphabetical so the same
      // file always gives the same line.
      var top = Object.keys(names).sort(function (a, b) {
        return names[b] - names[a] || (a < b ? -1 : a > b ? 1 : 0);
      });
      areas.push({ lat: lat, lon: lon, count: m.length, groups: kinds,
                   names: top.slice(0, 6), named: top.length, spanM: Math.round(span),
                   members: m });
    });
    // Biggest first; ties by position so the numbering does not move between
    // loads of one file.
    areas.sort(function (a, b) { return b.count - a.count || a.lat - b.lat || a.lon - b.lon; });
    var of = places.map(function () { return -1; });
    areas.forEach(function (a, i) {
      a.id = i + 1;
      a.members.forEach(function (n) { of[n] = i; });
    });
    return { areas: areas, of: of, link: link, min: min,
             alone: places.length - areas.reduce(function (t, a) { return t + a.count; }, 0) };
  }

  /* The area a pickup at (lat, lon) is in: the area of the nearest place
     within NEAR_M, or null. Built once per load; each ask looks at the grid
     round the point only. */
  function locator(places, clustered, nearM) {
    var near = nearM || NEAR_M;
    var grid = gridOf(places, near);
    return function areaOf(lat, lon) {
      if (typeof lat !== 'number' || typeof lon !== 'number' || !isFinite(lat) || !isFinite(lon)) return null;
      var best = null, bestM = Infinity;
      grid.near(lat, lon).forEach(function (n) {
        var d = metres(lat, lon, places[n].lat, places[n].lon);
        if (d <= near && d < bestM) { bestM = d; best = n; }
      });
      if (best === null) return null;
      var i = clustered.of[best];
      return i >= 0 ? clustered.areas[i] : null;
    };
  }

  /* WHICH BRANCH AN OFFER CAME FROM. The owner, Dec 2026: "would it be
   * possible to start tying orders to specific locations? ... orders I did do
   * should have GPS information that I actually drove to right?" Two ways, the
   * first one sure and the second one careful; anything else is left unplaced.
   *
   * DROVE THERE (visits). An order row (server.js orderDraft) keeps each
   * pickup's pin and whether the GPS reached it (`visited`: the car stopped
   * at the pin and left again, visitPickups). That pin, matched to the
   * restaurant of the same name within VISIT_M, is where that order started,
   * measured. Only taken orders have one.
   *
   * THE NEAREST BRANCH, WHEN IT IS CLEARLY THE ONE (branchFinder). Every
   * offer carries the car's own fix when it came in. A card naming a chain
   * with one branch within REACH_M of the car is that branch. With two or
   * more, the nearest is taken only when the next is APART times farther —
   * measured on the owner's own 33 taken orders the GPS confirmed (19 Dec
   * 2026): the nearest branch was right 18 times and wrong 6, every wrong one
   * with a second branch under 1.6x as far, every second branch 7x or more
   * farther a right one. Closer than that the card could be either, and it
   * is left alone rather than given the nearer — the geocoder's fault the
   * heat map's entry measured (AUDITS.md, Settled) was exactly a confident
   * answer naming the wrong branch.
   *
   * ONE RESTAURANT, SPELT TWO WAYS (sameName). The card's name goes through
   * the caller's `keyOf` (Advice.chainOf on the map page: "Chick-fil-A
   * (Tallett Pkwy)" is "chickfila"), and so does OpenStreetMap's. On the
   * owner's 5,000 offers 43% of the names were then "not in the index", and
   * the thirty commonest were mostly the same place: the card longer
   * ("popeyes louisiana chicken", OSM "popeyes"; a store with its town after), OSM
   * longer ("panera", OSM "panera bread"), or punctuation ("papa johns" and
   * "papa john's", "&" against "and", a name written as two words on one
   * side and one on the other). So words are compared with apostrophes gone and "&"
   * as "and", run together, and either name may be the other with words
   * added at its end — never when the shorter is one word every menu has
   * ("cafe", "pizza") or a few letters, and never for a card whose name is
   * a street ("tallett pkwy nw", "harrowen road"): an address is no
   * restaurant. "dollar general" and "dollar tree" stay two. */
  // 150 m: the search's pin for a door line against the restaurant's OSM
  // point — the door, the building's middle or the car park's.
  var VISIT_M = 150;
  // Six miles. Car to pickup on the owner's GPS-confirmed orders: median 0.8
  // mi, 90% within 4.0, the longest 5.8.
  var REACH_M = 9656;
  // The next branch this many times as far as the nearest, or more (the
  // measurement above: wrong at 1.6x and under, right at 7x and over), and
  // never less than APART_FLOOR_M of it: a car parked at one branch is 0 m
  // from it, and any second branch is infinitely farther.
  var APART = 3, APART_FLOOR_M = 300;
  var GENERIC = {};
  ('the cafe grill pizza pizzeria restaurant bar pub kitchen deli bakery market mart food bistro tacos '
   + 'taco taqueria wings sushi coffee diner eatery express chicken burger burgers bbq cantina '
   + 'china chinese thai mexican italian indian japanese pho ramen noodle noodles sandwich subs '
   + 'steak steakhouse seafood grille new golden great royal').split(' ')
    .forEach(function (w) { GENERIC[w] = true; });
  var STREET = {};
  'road rd street st avenue ave boulevard blvd parkway pkwy highway hwy drive dr lane ln nw ne sw se'
    .split(' ').forEach(function (w) { STREET[w] = true; });

  function words(s) {
    return String(s).toLowerCase().replace(/[\u2018\u2019'`]/g, '').replace(/&/g, ' and ')
      .split(/[^a-z0-9]+/).filter(Boolean);
  }
  function wordsOf(s, keyOf) {
    var k = typeof s === 'string' && s ? keyOf(s) : null;
    return k ? words(k) : null;
  }
  // The card's words and a place's: one restaurant? (the comment above)
  function sameName(card, osm) {
    if (card.join('') === osm.join('')) return true;
    if (card.length === osm.length) return false;
    var cardShort = card.length < osm.length;
    var short = cardShort ? card : osm, long = cardShort ? osm : card;
    for (var i = 0; i < short.length; i++) if (short[i] !== long[i]) return false;
    if (short.length === 1 && GENERIC[short[0]]) return false;
    return short.join('').length >= (cardShort ? 6 : 4);
  }
  function isStreet(ws) { return ws.length > 1 && !!STREET[ws[ws.length - 1]]; }
  function placeWords(p, keyOf) {
    var out = [];
    [p.name, p.brand].forEach(function (s) {
      var w = wordsOf(s, keyOf);
      if (w && w.length && !out.some(function (o) { return o.join(' ') === w.join(' '); })) out.push(w);
    });
    return out;
  }
  function fixed(lat, lon) {
    return typeof lat === 'number' && typeof lon === 'number' && isFinite(lat) && isFinite(lon);
  }

  /* Every place a card's name may be, by sameName: looked up by its first
     word, and by all its letters run together (the "michi ru" case). */
  function nameIndex(places, keyOf) {
    var byFirst = {}, byRun = {}, pw = places.map(function (p) { return placeWords(p, keyOf); });
    pw.forEach(function (list, n) {
      list.forEach(function (w) {
        (byFirst[w[0]] = byFirst[w[0]] || []).push(n);
        (byRun[w.join('')] = byRun[w.join('')] || []).push(n);
      });
    });
    return function candidates(card) {
      var seen = {}, out = [];
      (byFirst[card[0]] || []).concat(byRun[card.join('')] || []).forEach(function (n) {
        if (seen[n]) return;
        seen[n] = true;
        if (pw[n].some(function (w) { return sameName(card, w); })) out.push(n);
      });
      return out;
    };
  }

  function branchFinder(places, keyOf, reachM) {
    var reach = reachM || REACH_M;
    var candidates = nameIndex(places, keyOf);
    return function find(name, lat, lon) {
      var card = wordsOf(name, keyOf);
      if (!card || !card.length) return { place: -1, why: 'no chain name' };
      if (isStreet(card)) return { place: -1, why: 'a street, not a restaurant' };
      var all = candidates(card);
      if (!all.length) return { place: -1, why: 'not in the index' };
      if (!fixed(lat, lon)) return { place: -1, why: 'no fix' };
      var inside = all.map(function (n) {
        return { n: n, d: metres(lat, lon, places[n].lat, places[n].lon) };
      }).filter(function (c) { return c.d <= reach; })
        .sort(function (a, b) { return a.d - b.d || a.n - b.n; });
      if (!inside.length) return { place: -1, why: 'none near the car' };
      // The next BRANCH: one restaurant mapped twice (its node and its
      // building, a few dozen metres apart) is still one.
      var first = places[inside[0].n], next = null;
      for (var i = 1; i < inside.length && !next; i++) {
        var q = places[inside[i].n];
        if (metres(first.lat, first.lon, q.lat, q.lon) > VISIT_M) next = inside[i];
      }
      if (next && next.d < APART * Math.max(inside[0].d, APART_FLOOR_M)) {
        return { place: -1, why: 'two near the car' };
      }
      // Of one restaurant mapped twice, the first in the file, whichever
      // point the car is nearer: the same answer from anywhere around it.
      var pick = inside[0].n;
      inside.forEach(function (c) {
        var q = places[c.n];
        if (c.n < pick && metres(first.lat, first.lon, q.lat, q.lon) <= VISIT_M) pick = c.n;
      });
      return { place: pick, why: null };
    };
  }

  /* The pickups the car really reached, off the order rows: one spot per
     restaurant, {lat, lon, place, name, took: [{offer, pay, at}]}, biggest
     first; and `byOffer`, the spot each offer id started at. A pin with no
     restaurant of its name within VISIT_M is kept where the pin is (place
     -1): the GPS was there whatever OpenStreetMap calls it. */
  function visits(records, places, keyOf) {
    var grid = gridOf(places, VISIT_M);
    var spots = {}, byOffer = {}, list = [];
    (Array.isArray(records) ? records : []).forEach(function (r) {
      if (!r || r.kind !== 'order' || r.places === false || !Array.isArray(r.pickups)) return;
      var card = r.card || {};
      var cardWords = wordsOf(card.pickup, keyOf);
      var cardKey = cardWords ? cardWords.join('') : null;
      var mine = null;
      r.pickups.forEach(function (p) {
        if (!p || !p.visited || !p.at || !fixed(p.at.lat, p.at.lon)) return;
        var w = wordsOf(p.name, keyOf) || cardWords;
        var k = w ? w.join('') : null;
        var best = -1, bestM = Infinity;
        grid.near(p.at.lat, p.at.lon).forEach(function (n) {
          var d = metres(p.at.lat, p.at.lon, places[n].lat, places[n].lon);
          if (d <= VISIT_M && d < bestM && w && placeWords(places[n], keyOf).some(function (pw) {
            return sameName(w, pw);
          })) {
            best = n; bestM = d;
          }
        });
        var id = best >= 0 ? 'p' + best
          : 'q' + p.at.lat.toFixed(4) + ',' + p.at.lon.toFixed(4) + '|' + (k || '');
        var s = spots[id];
        if (!s) {
          s = spots[id] = { lat: best >= 0 ? places[best].lat : p.at.lat,
                            lon: best >= 0 ? places[best].lon : p.at.lon,
                            place: best, name: p.name || (best >= 0 ? places[best].name : null),
                            took: [] };
          list.push(s);
        }
        if (typeof r.offer === 'string' && !s.took.some(function (t) { return t.offer === r.offer; })) {
          s.took.push({ offer: r.offer, pay: typeof card.pay === 'number' ? card.pay : null,
                        at: r.times && typeof r.times.took === 'number' ? r.times.took : r.at || null });
        }
        // The pickup the card named, when it has two (an add-on's): else the
        // first the car reached.
        if (!mine || (cardWords && w && sameName(cardWords, w))) mine = s;
      });
      if (mine && typeof r.offer === 'string') byOffer[r.offer] = mine;
    });
    list.sort(function (a, b) { return b.took.length - a.took.length || a.lat - b.lat || a.lon - b.lon; });
    return { spots: list, byOffer: byOffer };
  }

  /* --- open now ------------------------------------------------------------
   *
   * OpenStreetMap's opening_hours, the common part of it (the owner, 19 Dec
   * 2026, over the rig's map at night: the counts were every restaurant,
   * open or not, and after ten most of a strip is shut). Rules split on ";",
   * each "[days] [times]" or "[days] off"; a later rule naming a day replaces
   * what an earlier one said of it, as the format has it; "24/7"; times past
   * midnight ("17:00-02:00", "26:00") run into the next morning. Anything
   * else — months, weeks, sunrise, a comment, "10:00+" — is not
   * guessed at: openAt answers null, "the map does not know", and such a
   * place is counted as the places with no hours are, never as closed. */
  var DAYS = { su: 0, mo: 1, tu: 2, we: 3, th: 4, fr: 5, sa: 6 };
  var HOURS_MEMO = {};
  function hm(t) {
    var m = /^(\d{1,2}):(\d{2})$/.exec(t);
    return m && +m[2] < 60 && +m[1] <= 48 ? +m[1] * 60 + +m[2] : null;
  }
  function weekOf(text) {
    if (Object.prototype.hasOwnProperty.call(HOURS_MEMO, text)) return HOURS_MEMO[text];
    var week = null;
    var t = text.trim().toLowerCase();
    if (t === '24/7') {
      week = [0, 1, 2, 3, 4, 5, 6].map(function () { return [[0, 1440]]; });
    } else {
      week = [[], [], [], [], [], [], []];
      var known = [false, false, false, false, false, false, false];
      var rules = t.split(';');
      for (var r = 0; r < rules.length && week; r++) {
        var rule = rules[r].trim();
        // A holiday rule: the map does not know the holidays, so an ordinary
        // day's hours stand.
        if (!rule || /^(ph|sh)\b/.test(rule)) continue;
        var m = /^((?:(?:mo|tu|we|th|fr|sa|su)(?:-(?:mo|tu|we|th|fr|sa|su))?)(?:\s*,\s*(?:mo|tu|we|th|fr|sa|su)(?:-(?:mo|tu|we|th|fr|sa|su))?)*)?\s*(.*)$/.exec(rule);
        var days = [], body = m[2].trim();
        if (m[1]) {
          m[1].split(',').forEach(function (part) {
            var ab = part.trim().split('-'), a = DAYS[ab[0]], b = ab[1] ? DAYS[ab[1]] : a;
            for (var d = a, k = 0; k < 7; d = (d + 1) % 7, k++) { days.push(d); if (d === b) break; }
          });
        } else days = [0, 1, 2, 3, 4, 5, 6];
        var spans = [];
        if (body === 'off' || body === 'closed') {
          spans = [];
        } else if (body === '24/7' || body === '00:00-24:00') {
          spans = [[0, 1440]];
        } else {
          var parts = body.split(/\s*,\s*/);
          for (var i = 0; i < parts.length; i++) {
            var ab2 = parts[i].split('-');
            var s0 = ab2.length === 2 ? hm(ab2[0]) : null, e0 = ab2.length === 2 ? hm(ab2[1]) : null;
            if (s0 === null || e0 === null) { week = null; break; }
            if (e0 <= s0) e0 += 1440;
            spans.push([s0, e0]);
          }
        }
        if (!week) break;
        days.forEach(function (d) { week[d] = spans.slice(); known[d] = true; });
      }
      // A day no rule named, in hours that name some days, is closed — but
      // only once at least one rule was read at all.
      if (week && !known.some(Boolean)) week = null;
    }
    HOURS_MEMO[text] = week;
    return week;
  }
  // true open, false shut, null not known — at `when` (a Date, local time).
  function openAt(hours, when) {
    if (typeof hours !== 'string' || !hours) return null;
    var week = weekOf(hours);
    if (!week) return null;
    var d = when.getDay(), m = when.getHours() * 60 + when.getMinutes();
    var today = week[d], yday = week[(d + 6) % 7];
    for (var i = 0; i < today.length; i++) if (m >= today[i][0] && m < today[i][1]) return true;
    for (var j = 0; j < yday.length; j++) if (m + 1440 >= yday[j][0] && m + 1440 < yday[j][1]) return true;
    return false;
  }
  // Each area's places that are not known to be shut at `when`, and of
  // those how many the map knows are open.
  // With `only` (offeredPlaces' set), only the places the cards have named.
  function openCounts(places, clustered, when, only) {
    return clustered.areas.map(function (a) {
      var open = 0, unknown = 0;
      a.members.forEach(function (n) {
        if (only && !only[n]) return;
        var o = openAt(places[n].hours, when);
        if (o === true) open++; else if (o === null) unknown++;
      });
      return { open: open, unknown: unknown, shown: open + unknown };
    });
  }

  /* --- labels that do not sit on each other --------------------------------
   *
   * At zoom 11 the owner's snap had sixty badges, an area of twelve as loud as
   * one of seventy-four. Each label is {x, y, w, h} in screen pixels with a
   * `rank` (bigger first); a label is kept when its box clears every one
   * already kept, so the big areas always speak and the small ones only
   * where there is room. Returns the kept labels' indices. */
  function declutter(labels, gapPx) {
    var gap = gapPx || 4, kept = [];
    var order = labels.map(function (l, i) { return i; })
      .sort(function (a, b) { return labels[b].rank - labels[a].rank || a - b; });
    order.forEach(function (i) {
      var l = labels[i];
      var clear = kept.every(function (k) {
        var o = labels[k];
        return Math.abs(l.x - o.x) * 2 >= l.w + o.w + gap * 2 || Math.abs(l.y - o.y) * 2 >= l.h + o.h + gap * 2;
      });
      if (clear) kept.push(i);
    });
    return kept;
  }
  // A badge's size from its count: three steps, so the eye finds the big ones.
  // Counting only the places on the cards (`offered`), a third the steps.
  function sizeOf(count, offered) {
    return offered ? (count >= 17 ? 'l' : count >= 7 ? 'm' : 's')
      : (count >= 50 ? 'l' : count >= 20 ? 'm' : 's');
  }

  /* --- where the next big area is -------------------------------------------
   *
   * The owner, 19 Dec 2026: "It would also be good if the map could give me
   * an address to drive to", out of the thin side of town toward the strips.
   * The nearest area with at least BIG_OPEN places not known to be shut, as
   * the crow flies, with a compass point and an address to type into the
   * phone's own navigation: a place in it with a street address, the one
   * nearest its middle; else its best-known name. It says where FOOD is, the
   * same fact the counts say — never that orders or pay are better there
   * (Settled, the heat map; AUDITS.md: "where to sit and wait" is a claim
   * the offers cannot make). Inside such an area already, it says so. */
  var BIG_OPEN = 20;
  // ...and counting only the places the cards have named, which on the
  // invented index were about a third of them.
  var BIG_OFFERED = 8;
  var POINTS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
  function compass(lat1, lon1, lat2, lon2) {
    var y = Math.sin((lon2 - lon1) * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180);
    var x = Math.cos(lat1 * Math.PI / 180) * Math.sin(lat2 * Math.PI / 180)
      - Math.sin(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) * Math.cos((lon2 - lon1) * Math.PI / 180);
    var deg = (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
    return POINTS[Math.round(deg / 45) % 8];
  }
  // One area, as the line under the panel's map says it: how far and which
  // way from (lat, lon), whether the car is in it, and an address in it —
  // a place with a street address, the one nearest the area's middle and
  // not shut at `when`; else the area's best-known name.
  function describeArea(places, clustered, counts, i, lat, lon, when, only) {
    var a = clustered.areas[i];
    if (!a || !fixed(lat, lon)) return null;
    var d = metres(lat, lon, a.lat, a.lon), addr = null, by = null, addrM = Infinity;
    a.members.forEach(function (n) {
      var p = places[n];
      var m = metres(a.lat, a.lon, p.lat, p.lon);
      if (p.addr && m < addrM && (!only || only[n]) && (!when || openAt(p.hours, when) !== false)) {
        addrM = m; addr = p.addr; by = p.name;
      }
    });
    return { area: a, index: i, shown: counts ? counts[i].shown : a.count, metres: d,
             inside: d <= a.spanM, toward: compass(lat, lon, a.lat, a.lon),
             addr: addr, by: by || a.names[0] || null };
  }
  /* AN AREA BY A NAME THE DRIVER KNOWS, AND WHAT IT HAS SENT (the owner, 20
     Dec 2026, over a phone snap of the map page's "Area 27 · 32 places · 27
     to eat · 4 shops" and its alphabetical list of every name in it: "Any
     suggestions to make the map information more useful as well?"). Named by
     its busiest restaurant and that place's street ("Taco Hut · Tallett
     Pkwy"), busiest meaning the most offers tied to that very place by GPS
     (`tied`: {place index: offers}), then the most on the cards by its name
     (`cards`, offeredPlaces' `only`: a chain's count, every branch alike, so
     it orders and is never said as "here"). Places neither has seen are
     counted, not listed. Open is said as the hours say it at `when`: open by
     its hours, and apart, those with no hours on the map — counted as one
     "open now" they made a 3 a.m. tap say thirty of thirty-two (the review
     of 20 Dec 2026). The places counted are the ones the map draws: a shop
     only where the cards named it. Never pay: what an area pays is the map
     page's ranking with the hour held still (Advice.areas), not this. */
  // The street off an OpenStreetMap address: its house number gone, a list
  // of them too ("282, 284 Tallett Pkwy", "282;284 …"), which named an area
  // "Taco Hut · 282" before (the review of 20 Dec 2026).
  var HOUSE = /^\s*\d[\dA-Za-z\/\-]*(\s*[,;]\s*\d[\dA-Za-z\/\-]*)*\s+/;
  function streetOf(addr) {
    if (typeof addr !== 'string') return null;
    var first = addr.replace(HOUSE, '').split(',')[0].trim();
    return first || null;
  }
  function areaSummary(places, clustered, i, tied, cards, when) {
    var a = clustered.areas[i];
    if (!a) return null;
    tied = tied || {};
    var rows = [], byName = {}, offers = 0, open = 0, noHours = 0, drawn = 0, unseen = 0;
    a.members.forEach(function (n) {
      var p = places[n], t = tied[n] || 0, c = cards ? cards[n] || 0 : 0;
      offers += t;
      if (p.group === 'store' && !c) return;
      drawn++;
      var o = when ? openAt(p.hours, when) : null;
      if (o === true) open++; else if (o === null) noHours++;
      var name = p.name || p.brand;
      if (!name || (!t && !c)) { unseen++; return; }
      var k = name.toLowerCase();
      if (byName[k]) { byName[k].tied += t; return; }
      rows.push(byName[k] = { name: name, tied: t, cards: c, place: n });
    });
    rows.sort(function (x, y) {
      return y.tied - x.tied || y.cards - x.cards || (x.name < y.name ? -1 : x.name > y.name ? 1 : 0);
    });
    var street = rows.length ? streetOf(places[rows[0].place].addr) : null;
    if (!street) {
      var best = Infinity;
      a.members.forEach(function (n) {
        var s = streetOf(places[n].addr), m = metres(a.lat, a.lon, places[n].lat, places[n].lon);
        if (s && m < best) { best = m; street = s; }
      });
    }
    var lead = rows.length ? rows[0].name : a.names[0] || null;
    var name = lead && street ? lead + ' · ' + street : lead || street || 'Area ' + a.id;
    return { id: a.id, index: i, name: name, street: street, offers: offers, open: open,
             noHours: noHours, places: drawn, top: rows, unseen: unseen };
  }
  function nearestBig(places, clustered, counts, lat, lon, when, minOpen, only) {
    if (!fixed(lat, lon)) return null;
    var min = minOpen || BIG_OPEN, best = -1, bestEdge = Infinity;
    clustered.areas.forEach(function (a, i) {
      var c = counts ? counts[i].shown : a.count;
      if (c < min) return;
      var edge = Math.max(0, metres(lat, lon, a.lat, a.lon) - a.spanM);
      if (edge < bestEdge) { bestEdge = edge; best = i; }
    });
    return best < 0 ? null : describeArea(places, clustered, counts, best, lat, lon, when, only);
  }
  /* The area a tap at (lat, lon) means (the owner, 19 Dec 2026: "it would be
     good if it also worked by tapping the region so I can see on the map
     roughly where I am going"): the area whose drawn circle the tap is in,
     or within tolM of its edge (a finger's width at the zoom it was made);
     where two overlap, the one whose middle — where its badge is — is
     nearest the finger. -1 for none. */
  function areaNear(clustered, counts, lat, lon, tolM) {
    if (!fixed(lat, lon)) return -1;
    var best = -1, bestM = Infinity;
    clustered.areas.forEach(function (a, i) {
      var n = counts ? counts[i].shown : a.count;
      if (!n) return;
      var d = metres(lat, lon, a.lat, a.lon);
      if (d <= Math.max(150, a.spanM + 80) + (tolM || 0) && d < bestM) { best = i; bestM = d; }
    });
    return best;
  }

  /* --- the places the cards have named -------------------------------------
   *
   * The owner, 19 Dec 2026: "it should be based on scanned offers, and the
   * list of places can be expanded if a new restaurant is scanned from an
   * uber card" — and then: "it doesn't need to have a GPS fix as well, just a
   * record in the offers database that matches a restaurant that uber eats
   * services". OpenStreetMap lists pharmacies, bars and kitchens on no
   * delivery app; a name on a card says the app serves it. So every place
   * whose name is a card's pickup (sameName, the matcher the branches use:
   * punctuation, "&", extra words, never one word every menu has, never a
   * street) is in — every branch of a chain the cards have named, since the
   * app lists a chain at its branches, and the one place a local name means.
   * Which branch a card came from is not asked here: that is branchFinder's
   * question, for the ties, and it needs the car's fix. `rows` are the
   * server's /api/offered: [pickup, offers]. A new restaurant on a card joins
   * at the next ask. Returns { only: {placeIndex: offers naming it}, places:
   * how many, names: card names that matched a place, of: card names }. */
  /* Two guards, from the owner's first evening with it (19 Dec 2026: 3,746
   * of 8,774 places "on your cards", near half the map, off 3,600 names on
   * 120 days of cards). A name read once is as often a misread as a place,
   * so a name counts from OFFERED_REPEAT offers. And a card name that is the
   * start of more than OFFERED_SPREAD different restaurants' names is a word
   * like a town's ("Harrowen" is "Harrowen Grill", "Harrowen Pizza", …), not
   * a restaurant: it is left out. "Panera" is one name, "Panera Bread", at
   * every branch, and stays. */
  var OFFERED_MIN = 30, OFFERED_REPEAT = 2, OFFERED_SPREAD = 3;
  // A restaurant's dot, bigger the more offers named it: base, +1 from 5
  // offers, +2 from 20 (the owner: the busy end of a strip at a glance).
  function dotSize(offers, base) { return base + (offers >= 20 ? 2 : offers >= 5 ? 1 : 0); }
  function offeredPlaces(places, keyOf, rows, index) {
    var candidates = index || nameIndex(places, keyOf), only = {}, count = 0, named = 0, total = 0;
    var spread = 0, once = 0;
    (rows || []).forEach(function (r) {
      if (!Array.isArray(r) || typeof r[0] !== 'string') return;
      var card = wordsOf(r[0], keyOf);
      if (!card || !card.length || isStreet(card)) return;
      total++;
      var n = typeof r[1] === 'number' ? r[1] : 1;
      if (n < OFFERED_REPEAT) { once++; return; }
      var hit = candidates(card), distinct = {};
      hit.forEach(function (i) { distinct[words(places[i].name || '').join('')] = true; });
      if (Object.keys(distinct).length > OFFERED_SPREAD) { spread++; return; }
      if (hit.length) named++;
      hit.forEach(function (i) {
        if (!only[i]) count++;
        only[i] = (only[i] || 0) + n;
      });
    });
    return { only: only, places: count, names: named, of: total, once: once, spread: spread };
  }

  /* --- by the road, not the crow ---------------------------------------------
   *
   * "2.1 mi N" can be four minutes or fifteen across a highway. With the
   * NucBox's router answering (its travel-time table, the same OSRM
   * free-flow seconds the on-time hint uses), the panel asks it the drive
   * from the car to the nearest few big areas and goes to the quickest — or
   * to a bigger one when it is at most DRIVE_SLACK_S further and has
   * DRIVE_BIGGER times the places, so the line does not send the car to the
   * small cluster at a strip's end with the strip two minutes on. `cands`
   * are [{index, shown, sec}] (sec null where the router could not reach).
   * Returns the chosen one, or null when none was reached. */
  var DRIVE_SLACK_S = 180, DRIVE_BIGGER = 1.5, DRIVE_ASK = 9;
  function pickByDrive(cands) {
    var ok = (cands || []).filter(function (c) { return typeof c.sec === 'number' && isFinite(c.sec); });
    if (!ok.length) return null;
    ok.sort(function (a, b) { return a.sec - b.sec || b.shown - a.shown; });
    var best = ok[0];
    ok.forEach(function (c) {
      if (c.sec <= ok[0].sec + DRIVE_SLACK_S && c.shown >= best.shown * DRIVE_BIGGER) best = c;
    });
    return best;
  }
  // The big areas worth asking the router about: the DRIVE_ASK nearest as
  // the crow flies (from their edge), each {index, shown}.
  function bigNear(clustered, counts, lat, lon, minOpen) {
    if (!fixed(lat, lon)) return [];
    var min = minOpen || BIG_OPEN, out = [];
    clustered.areas.forEach(function (a, i) {
      var c = counts ? counts[i].shown : a.count;
      if (c < min) return;
      out.push({ index: i, shown: c, edge: Math.max(0, metres(lat, lon, a.lat, a.lon) - a.spanM) });
    });
    out.sort(function (a, b) { return a.edge - b.edge; });
    return out.slice(0, DRIVE_ASK);
  }

  /* --- the line under the panel's map, read at a glance -----------------------
   *
   * The owner, 20 Dec 2026: "making it easy to read and understand while
   * driving". The line led with what it was ("Big area by road ·") and put
   * the one thing acted on, which way and how long, in the middle of fifteen
   * words. It now leads with an arrow and the minutes ("↗ 7 min"), then the
   * area and the address to type in. Built here, not in live.html, so a node
   * suite can run it (it was held by regexes on the page's source).
   *
   * `o`: places, clustered, counts (openCounts), only (offeredPlaces' or
   * null), lat/lon (the car, or the drop with `after`), when, tapped (an area
   * index, or -1), secs ({area index: seconds by road} or null: the router's
   * answer, which may lack an area, and a missing one is unknown, not far),
   * idleLong (idle past the dead-zone wait), deadM. Returns null with no big
   * area, else { nb, pick, cands, mins, thin, parts }: `parts` is the line,
   * [{ t, b }] with b for the bold lead, plain text for the page to escape.
   * Minutes only from the router: as the crow flies is never written as
   * minutes. Density only: never pay (AUDITS.md, the heat map). */
  var ARROWS = { N: '↑', NE: '↗', E: '→', SE: '↘', S: '↓', SW: '↙', W: '←', NW: '↖' };
  var LINE_MINS = 3;
  function nextLine(o) {
    var min = o.only ? BIG_OFFERED : BIG_OPEN, secs = o.secs || null;
    var tapped = typeof o.tapped === 'number' ? o.tapped : -1;
    var cands = bigNear(o.clustered, o.counts, o.lat, o.lon, min);
    var pick = tapped, byRoad = false;
    if (pick < 0 && secs) {
      var by = pickByDrive(cands.map(function (c) { return { index: c.index, shown: c.shown, sec: secs[c.index] }; }));
      if (by) { pick = by.index; byRoad = true; }
    }
    var nb = pick >= 0
      ? describeArea(o.places, o.clustered, o.counts, pick, o.lat, o.lon, o.when, o.only)
      : nearestBig(o.places, o.clustered, o.counts, o.lat, o.lon, o.when, min, o.only);
    var mins = o.after || !secs ? [] : cands.slice(0, LINE_MINS).filter(function (c) {
      return typeof secs[c.index] === 'number' && isFinite(secs[c.index]);
    }).map(function (c) { return { index: c.index, area: o.clustered.areas[c.index], sec: secs[c.index] }; });
    if (!nb) return null;
    var sec = secs ? secs[nb.index] : undefined;
    var road = typeof sec === 'number' && isFinite(sec);
    var mi = nb.metres / 1609.344;
    var miles = (mi < 10 ? mi.toFixed(1) : String(Math.round(mi))) + ' mi';
    var thin = !o.after && tapped < 0 && !nb.inside && !!o.idleLong
      && (cands.length ? cands[0].edge : Infinity) > (o.deadM || 1609);
    var parts;
    if (nb.inside) {
      parts = [{ b: true, t: '✓ ' + (o.after ? 'The drop is in a busy area' : tapped >= 0 ? 'You are in the tapped area' : 'In a busy area') },
               { t: ' · ' + nb.shown + ' open' }];
    } else {
      var lead = ARROWS[nb.toward] + ' ' + (road ? Math.max(1, Math.round(sec / 60)) + ' min' : miles);
      var head = o.after ? 'After this drop · ' : tapped >= 0 ? 'Tapped · ' : thin ? 'Thin here · ' : '';
      var where = nb.addr ? nb.addr + (nb.by ? ' (' + nb.by + ')' : '') : nb.by ? 'by ' + nb.by : '';
      // Beside the order's card the map is half the panel: the drop line is
      // the lead and the address, no more (it wrapped past the map's foot).
      parts = o.after
        ? [{ b: true, t: head + lead }].concat(where ? [{ t: ' · ' + (nb.addr || where) }] : [])
        : [{ b: true, t: head + lead }, { t: ' busy area · ' + nb.shown + ' open' + (road ? ' · ' + miles + ' ' + nb.toward : '') }]
            .concat(where ? [{ t: ' · ' + where }] : []);
    }
    return { nb: nb, pick: pick, byRoad: byRoad, cands: cands, mins: mins, thin: thin, parts: parts };
  }

  /* --- where offers come while you wait --------------------------------------
   *
   * The owner, 19 Dec 2026, on whether to stay near the dense strips: the
   * restaurant counts say where food is; this says where offers ARRIVE. Every
   * offer carries the car's fix. Two offers in a row with the car in the same
   * area (areaNear, inside its drawn circle) and less than WAIT_GAP_MS apart
   * are WAIT_GAP_MS or less spent there and one offer arriving there: per
   * area, offers over hours. The hour is held still the way the towns' table
   * holds it — a late-night stretch is busy wherever it is — so each area is
   * also given the offers an hour of ITS OWN hours across every place
   * (`expected`), and `ratio` is what it got over that. Whether a ratio is
   * more than chance: its pairs' area labels shuffled among the pairs of the
   * same three-hour block, WAIT_SHUFFLES times, and `p` the share of shuffles
   * as far from 1 (on the log) as it. Below WAIT_FLOOR_OFFERS offers or
   * WAIT_FLOOR_H hours an area is listed with its numbers and no ratio.
   * The pairs are where the car WAS, not where it chose to wait: a stretch
   * on a trip through an area counts there too, which dilutes, never invents,
   * a difference. `offers` sorted by time, each {at, lat, lon} with a fix;
   * `blockOf(at)` the hour block; `seed` makes the shuffle repeatable. */
  var WAIT_GAP_MS = 30 * 60000, WAIT_MIN_MS = 20000, WAIT_FLOOR_OFFERS = 10, WAIT_FLOOR_H = 2;
  var WAIT_SHUFFLES = 1000;
  function waitRates(offers, clustered, blockOf, seed) {
    var pairs = [];
    for (var i = 0; i + 1 < offers.length; i++) {
      var a = offers[i], b = offers[i + 1], gap = b.at - a.at;
      if (!(gap >= WAIT_MIN_MS && gap <= WAIT_GAP_MS)) continue;
      var ia = areaNear(clustered, null, a.lat, a.lon, 0), ib = areaNear(clustered, null, b.lat, b.lon, 0);
      if (ia !== ib) continue;
      var blk = blockOf(a.at);
      if (blk === null || blk === undefined) continue;
      pairs.push({ area: ia, h: gap / 3600000, block: blk });
    }
    var blockRate = {};
    pairs.forEach(function (p) {
      var r = blockRate[p.block] || (blockRate[p.block] = { n: 0, h: 0 });
      r.n++; r.h += p.h;
    });
    function tally(labels) {
      var by = {};
      pairs.forEach(function (p, k) {
        var t = by[labels[k]] || (by[labels[k]] = { offers: 0, hours: 0, expected: 0 });
        t.offers++; t.hours += p.h;
        var br = blockRate[p.block];
        t.expected += p.h * br.n / br.h;
      });
      return by;
    }
    var labels = pairs.map(function (p) { return p.area; });
    var seen = tally(labels), keys = Object.keys(seen);
    var far = {}, rnd = seed || 7;
    function next() { rnd = (rnd * 16807) % 2147483647; return rnd / 2147483647; }
    keys.forEach(function (k) { far[k] = 0; });
    var byBlock = {};
    pairs.forEach(function (p, k) { (byBlock[p.block] = byBlock[p.block] || []).push(k); });
    var gauge = {};
    keys.forEach(function (k) {
      var t = seen[k];
      gauge[k] = t.expected > 0 && t.offers > 0 ? Math.abs(Math.log(t.offers / t.expected)) : 0;
    });
    for (var s = 0; s < WAIT_SHUFFLES; s++) {
      var shuffled = labels.slice();
      Object.keys(byBlock).forEach(function (blk) {
        var ks = byBlock[blk];
        for (var j = ks.length - 1; j > 0; j--) {
          var q = Math.floor(next() * (j + 1)), tmp = shuffled[ks[j]];
          shuffled[ks[j]] = shuffled[ks[q]]; shuffled[ks[q]] = tmp;
        }
      });
      var t2 = tally(shuffled);
      keys.forEach(function (k) {
        var t = t2[k];
        var g = t && t.expected > 0 && t.offers > 0 ? Math.abs(Math.log(t.offers / t.expected)) : Infinity;
        if (g >= gauge[k] - 1e-12) far[k]++;
      });
    }
    var out = keys.map(function (k) {
      var t = seen[k], enough = t.offers >= WAIT_FLOOR_OFFERS && t.hours >= WAIT_FLOOR_H;
      return { area: Number(k), offers: t.offers, hours: t.hours, rate: t.offers / t.hours,
               expected: t.expected, ratio: enough ? t.offers / t.expected : null,
               p: enough ? (far[k] + 1) / (WAIT_SHUFFLES + 1) : null };
    });
    out.sort(function (a, b) {
      return (b.ratio === null ? -1 : b.ratio) - (a.ratio === null ? -1 : a.ratio) || b.offers - a.offers;
    });
    return { areas: out, pairs: pairs.length };
  }

  return { FORMAT: FORMAT, LINK_M: LINK_M, MIN_PLACES: MIN_PLACES, NEAR_M: NEAR_M,
           VISIT_M: VISIT_M, REACH_M: REACH_M, APART: APART, sameName: sameName, words: words,
           GROUP: GROUP, metres: metres, read: read, cluster: cluster, locator: locator,
           branchFinder: branchFinder, visits: visits, openAt: openAt, openCounts: openCounts,
           declutter: declutter, sizeOf: sizeOf, BIG_OPEN: BIG_OPEN, compass: compass,
           nearestBig: nearestBig, describeArea: describeArea, areaNear: areaNear,
           offeredPlaces: offeredPlaces, nameIndex: nameIndex, dotSize: dotSize, OFFERED_MIN: OFFERED_MIN,
           pickByDrive: pickByDrive, bigNear: bigNear, DRIVE_SLACK_S: DRIVE_SLACK_S,
           areaSummary: areaSummary, streetOf: streetOf, nextLine: nextLine, ARROWS: ARROWS, LINE_MINS: LINE_MINS,
           waitRates: waitRates, WAIT_FLOOR_OFFERS: WAIT_FLOOR_OFFERS, WAIT_FLOOR_H: WAIT_FLOOR_H, BIG_OFFERED: BIG_OFFERED };
}));
