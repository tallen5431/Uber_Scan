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
                    group: GROUP[kind] || 'food', name: p[3] || p[4] || null });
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

  return { FORMAT: FORMAT, LINK_M: LINK_M, MIN_PLACES: MIN_PLACES, NEAR_M: NEAR_M,
           GROUP: GROUP, metres: metres, read: read, cluster: cluster, locator: locator };
}));
