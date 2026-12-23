/* Putting the rig's places on a map — the part with no map in it.
 *
 * WHY THIS FILE EXISTS AT ALL
 * `map.html` grew a geocoder, a rate limit, a cache, a box drawn around where
 * the car was, and a test for a pin that cannot be in this shift. All of it
 * was inside one <script> in one page, which was fine while one page wanted
 * it. The offers page now wants the same map beside the log — the driver's
 * own words, "it would be convenient if it could do it in the existing
 * program page" — and copying two hundred lines into a second page is how the
 * same question comes to have two answers that drift apart. So the deciding
 * moved here and the drawing stayed there.
 *
 * The split is by what touches the DOM, not by what feels like a module.
 * Everything here can be run in node with no browser: the geometry, the
 * pacing, the cache, the judging. That is not tidiness — it is what lets
 * rpi/test_mapview.py check the rate limit against a fake clock in
 * milliseconds, where the browser suite has to wait out real seconds and so
 * can only afford to check it once.
 *
 * WHAT THIS FILE IS NOT ALLOWED TO DO
 * advice.js argues at length that this rig must not geocode, and it is right
 * about the thing it is arguing against: a coordinate the rig invented from a
 * misread street, turned into a distance, turned into a number on the panel,
 * is the exact failure this project refuses — confidently wrong, and silent.
 *
 * Nothing computed here reaches the verdict. No rate, no verdict, no billed
 * distance is derived from a lookup; `crowMiles` exists to CONTRADICT the
 * card, never to replace what it said. The one number this file produces that
 * a person acts on is "this pin is 600 miles from the others", which is an
 * accusation against the lookup rather than a claim about the job.
 *
 * ...and the detour, which is the exception and is held to one figure. The
 * driver asked for it on the card (15 Oct 2026: tell at a glance whether a
 * second offer is along the route), so live.html puts Map view's caption
 * figure there too, as one line in neutral colours beside the pair line —
 * the SAME figure under the same refusals, made by the one function that
 * makes the caption (mapLine there, `wayLine` here), never a second number
 * for the driver to act on, never in the verdict, the rate, the pair line's
 * range or a colour. See `detour()`.
 *
 * That asymmetry is the whole safety argument, and it is checked: see
 * `judge()`, where a straight line longer than the reading's own stated
 * distance marks the PIN as wrong and never the card — and only where the
 * reading vouches for that distance. A reading the rig would not finish or
 * would not trust is no yardstick, so the pair is reported as unchecked
 * instead of accused; see the yardstick note at `judge()`.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.MapView = factory();
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  /* --- geometry ----------------------------------------------------------- */

  /* The middle, not the mean, everywhere in this file.
   *
   * Every use of it here is a set that is expected to contain an outlier — a
   * GPS fix that was wrong, a geocode four states away — and the mean is
   * dragged by precisely the thing being looked for. A mean would move the
   * box towards the bad fix and move the centre towards the bad pin, so the
   * two tests that exist to catch outliers would be softened by them. */
  function median(values) {
    var sorted = values.slice().sort(function (a, b) { return a - b; });
    if (!sorted.length) return null;
    var mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  }

  function middleOf(points) {
    if (!points || !points.length) return null;
    return { lat: median(points.map(function (p) { return p.lat; })),
             lon: median(points.map(function (p) { return p.lon; })) };
  }

  /* Straight-line miles, which is the only distance this file can compute. It
     is never the driving distance, and that asymmetry is exactly what makes it
     useful as a check: a straight line between two points CANNOT be longer
     than the road between them. Where it is, one of the two pins is wrong. */
  function crowMiles(a, b) {
    var R = 3958.8, toRad = Math.PI / 180;
    var dLat = (b.lat - a.lat) * toRad, dLon = (b.lon - a.lon) * toRad;
    var la = a.lat * toRad, lb = b.lat * toRad;
    var h = Math.sin(dLat / 2) * Math.sin(dLat / 2)
          + Math.sin(dLon / 2) * Math.sin(dLon / 2) * Math.cos(la) * Math.cos(lb);
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
  }

  /* How far out of the way a stop is — the driver's own question about a
     second offer, in the one form this file is allowed to answer it.
     Their words: "it would be helpful to see how they may chain together and
     if it makes sense to pickup the second offer since it would be mostly
     along the route I am going anyways."

     Going from `from` to `to` by way of `via`, less going straight there. Zero
     means the stop is on the line already; a big number means it is behind
     you.

     READ THE HEADER OF THIS FILE BEFORE USING THIS. It is a number derived
     from three geocoded points, which is the exact kind of number that must
     never reach the panel's verdict, rate or distance. It may be shown beside
     the pins it was computed from, on a map the driver chose to open, where
     they can see for themselves whether the three pins are in sensible places
     — and, the driver's own request, as that same caption figure in one line
     on the card (wayLine), under every refusal the caption makes, labelled
     as the caption labels it, in no verdict colour. It may not be shown
     anywhere it would be read as a fact about the job: not in the verdict,
     the rate, the pair line's range or a billed distance.

     Null when any of the three is missing, because a detour computed off two
     points is not a smaller detour — it is no answer with a number attached,
     and this one would come out as zero, which reads as "right on your way". */
  function detour(from, via, to) {
    if (!from || !via || !to) return null;
    return crowMiles(from, via) + crowMiles(via, to) - crowMiles(from, to);
  }

  /* ...and the same question when the order in the car still has a stop to
     make before its end: its Trip Planner pickups not yet visited (`stops`,
     heldPickups, in the planner's order). Measured to the end alone, the
     figure ignored the held order's restaurant, and a pickup on the far side
     of it read as a detour off a run the car was never going to drive.

     The run already committed to is from -> stops... -> to. The new pickup
     goes in ONE of its gaps — before the first stop, between two, or after
     the last and before the end — and the figure is the best of those runs
     less the run without it. Every leg the two runs share is the same leg in
     both and cancels, so each gap's figure is detour(prev, via, next) and the
     answer is the least of them: with no stops that is detour(from, via, to)
     exactly, the figure this file always gave. The end stays last (Settled:
     never a route through where the new job ends) and the stops keep their
     order: the planner's, not one this file invents.

     { miles, gap, from, to } — `gap` the index of the gap chosen and `from`,
     `to` the two points either side of it, for Map view to draw the detour
     where it is — or null when any point is missing: a stop with no point is
     not a shorter run, it is a run nobody knows. */
  function detourThrough(from, via, stops, to) {
    var run = [from].concat(stops || [], [to]);
    if (!via || run.some(function (p) { return !p; })) return null;
    var best = null;
    for (var i = 0; i + 1 < run.length; i++) {
      var d = detour(run[i], via, run[i + 1]);
      if (best === null || d < best.miles) {
        best = { miles: d, gap: i, from: run[i], to: run[i + 1] };
      }
    }
    return best;
  }

  /* The order the car would call at the stops, with the new pickup in the
     gap the figure chose: what Map view writes on the pins, 1, 2, 3...
     `count` is how many stops the run has after the car (its pickups still
     ahead and its end, or with two orders the run through both), `gap`
     detourThrough's index — 0 before the first stop, count - 1 before the
     last. Returns { pickup, stops } — the new pickup's number and each of
     the run's stops' in the run's order — or null for a gap that is not one
     of the run's: nothing is numbered where the order is not known. The
     new job's own end is not a stop of the run the FIGURE is measured
     through (Settled: never a route through where the new job ends); the
     owner's D2 of 22 Dec 2026 lets the DRAWN run and its numbers go through
     it, below. */
  /* ...and with `dropGap` (the owner's decision of 22 Dec 2026, D2: the
     added route goes on through the new order's own drop where the rig has
     a real pin for it), that drop numbered too, at dropThrough's place:
     `dropGap` from `gap` (straight after the pickup, before the stop the
     pickup came before) to `count` (after the last stop). Returns
     { pickup, stops, drop } then, or null for a place the run does not
     have. Without it, the answer above, unchanged. A ≈ drop (DoorDash's
     map label) is never handed here: it is drawing only (CLAUDE.md,
     Settled), never a numbered stop. */
  function stopOrder(count, gap, dropGap) {
    if (!(count >= 1) || typeof gap !== 'number' || gap % 1 !== 0
        || gap < 0 || gap >= count) return null;
    var stops = [], k;
    if (dropGap === undefined || dropGap === null) {
      for (k = 1; k <= count; k++) stops.push(k <= gap ? k : k + 1);
      return { pickup: gap + 1, stops: stops };
    }
    if (typeof dropGap !== 'number' || dropGap % 1 !== 0 || dropGap < gap
        || dropGap > count) return null;
    var out = { pickup: 0, stops: stops, drop: 0 }, n = 0;
    for (k = 0; k <= count; k++) {
      if (k === gap) out.pickup = ++n;
      if (k === dropGap) out.drop = ++n;
      if (k < count) stops.push(++n);
    }
    return out;
  }

  /* --- the order the map DRAWS: the shortest, in straight lines -----------
   *
   * The owner, 22 Dec 2026: "The routing should try to make the most
   * efficient path to pickup and drop off the orders." What the figure is
   * measured through is detourThrough's and nobody else's; this is the
   * order the LINES and the pin numbers follow, and it decides nothing.
   *
   * `runs` is one run (an order known) or several (two orders both ways
   * round, heldRuns), each [stop, ..., end] as points; a point missing is
   * left out, as the straight run always left it. The new pickup goes in
   * the run's cheapest gap (detourThrough, or `force.gap` — the road's own
   * answer where the router gave the figure, so the numbers are the
   * figure's), and `drop`, the new order's own end where it is a real pin,
   * at its cheapest place after the pickup (dropThrough). With several
   * runs the cheapest WHOLE drive wins — car, every stop, the pickup and
   * the drop — not the least detour, which is the figure's question and
   * can sit on the longer run (`force.run` pins one).
   *
   * { run, miles, stops, gap: { gap, from, to, miles }, drop: { gap, from,
   * to, miles } | null } — `to` null where the drop comes last — or null
   * with no car, no pickup or no run. */
  function runMiles(pts) {
    var m = 0;
    for (var i = 0; i + 1 < pts.length; i++) m += crowMiles(pts[i], pts[i + 1]);
    return m;
  }

  function pointOk(p) { return !!p && isFinite(p.lat) && isFinite(p.lon); }

  // Where the drop goes in run [from, stop, ..., end] with `via` in gap
  // `gap`: right after the pickup, or after any stop past it — the least
  // added, by detour(), or the leg on from the last stop where it comes last.
  function dropThrough(run, gap, via, drop) {
    var n = run.length - 1, best = null;
    for (var h = gap; h <= n; h++) {
      var prev = h === gap ? via : run[h];
      var next = h < n ? run[h + 1] : null;
      var d = next ? detour(prev, drop, next) : crowMiles(prev, drop);
      if (best === null || d < best.miles) best = { miles: d, gap: h, from: prev, to: next };
    }
    return best;
  }

  function drawnRoute(from, via, runs, drop, force) {
    if (!pointOk(from) || !pointOk(via) || !Array.isArray(runs)) return null;
    var f = force || {};
    var end = pointOk(drop) ? drop : null;
    var best = null;
    for (var i = 0; i < runs.length; i++) {
      if (typeof f.run === 'number' && f.run !== i) continue;
      var stops = (runs[i] || []).filter(pointOk);
      if (!stops.length) continue;
      var run = [from].concat(stops);
      var g = typeof f.gap === 'number' && f.gap % 1 === 0 && f.gap >= 0 && f.gap < stops.length
        ? { miles: detour(run[f.gap], via, run[f.gap + 1]), gap: f.gap,
            from: run[f.gap], to: run[f.gap + 1] }
        : detourThrough(from, via, stops.slice(0, -1), stops[stops.length - 1]);
      var dr = end ? dropThrough(run, g.gap, via, end) : null;
      var miles = runMiles(run) + g.miles + (dr ? dr.miles : 0);
      if (best === null || miles < best.miles - 1e-9) {
        best = { run: i, miles: miles, stops: stops, gap: g, drop: dr };
      }
    }
    return best;
  }

  /* Which of several runs to DRAW (heldRunsDrawn): the cheapest whole drive
     in straight lines, with the new pickup and drop in it where there are
     (drawnRoute), else the run alone from the car (or from its first stop
     with no car). 0 with one run or nothing to tell them apart, so a tie
     draws the first, as heldRuns lists them. */
  function cheaperRun(from, runs, via, drop) {
    if (!Array.isArray(runs) || runs.length < 2) return 0;
    var dr = drawnRoute(from, via, runs, drop);
    if (dr) return dr.run;
    var best = 0, least = null;
    runs.forEach(function (r, i) {
      var pts = (pointOk(from) ? [from] : []).concat((r || []).filter(pointOk));
      var m = runMiles(pts);
      if (least === null || m < least - 1e-9) { least = m; best = i; }
    });
    return best;
  }

  /* The router's road along prev -> pickup -> next, cut at the pickup: the
     leg up to it, for a drop that comes straight after the pickup (dropThrough
     gap === the pickup's), where the road on to `next` is a leg the drawn
     route no longer drives. Up to the line's point nearest `at`; null for
     no line. */
  function splitAt(line, at) {
    if (!Array.isArray(line) || line.length < 2 || !pointOk(at)) return null;
    var k = 0, least = null;
    line.forEach(function (p, i) {
      var d = crowMiles({ lat: p[0], lon: p[1] }, at);
      if (least === null || d < least) { least = d; k = i; }
    });
    return k >= 1 ? line.slice(0, k + 1) : null;
  }

  /* Where the car was when a card came up, off the row itself.
   *
   * `isFinite` and not merely `typeof`, because a row whose lat came back as
   * NaN would otherwise be counted as a fix and then poison every median it
   * lands in — one NaN in a sort is enough to make the middle meaningless.
   *
   * And only a fix the gate passed. Whether a position is good enough to show
   * or compare is asked ONCE, by rpi/gps.py's usable(), and its answer is on
   * the row as `gpsOk` — a mode-3 fix gpsd itself put at 129 m and a clear
   * sky's were otherwise the same two numbers here. Read, never worked out
   * again in this file: a second copy of the rule in JavaScript would be a
   * second answer the first time either moved. A row with no answer at all —
   * written before the gate existed, or by anything but the rig — is not a
   * position either; nobody judged it. Every box, accusation, trail dot and
   * the panel's detour anchor asks this function, so all of them refuse
   * together. fixRefused says which rows that was, so it is never silent. */
  function fixOf(o) {
    return (o && o.gpsOk === true && typeof o.lat === 'number'
            && typeof o.lon === 'number' && isFinite(o.lat) && isFinite(o.lon))
      ? { lat: o.lat, lon: o.lon } : null;
  }

  /* Why a row that carries a coordinate is not a position, or null.
   *
   * The gate's own word (`gpsWhy`: unrated, nomode, rough, frozen or stale) or
   * 'unjudged' for a coordinate nobody judged. Null for a row with no
   * coordinate at all, which is the ordinary "did not know" and not a refusal.
   * For the counts beside what fixOf lets through, so a refused fix is a
   * number on the page rather than a dot that quietly is not there. */
  function fixRefused(o) {
    if (!o || typeof o.lat !== 'number' || typeof o.lon !== 'number'
        || !isFinite(o.lat) || !isFinite(o.lon) || o.gpsOk === true) return null;
    return o.gpsWhy || 'unjudged';
  }

  /* --- where a map opens ---------------------------------------------------
   *
   * Leaflet wants a centre the moment a map is made, before a single place is
   * looked up. All three maps used to open on one metro, written into each
   * page: a real place in a public repository, and the wrong place for any
   * driver who is not that one. They open on what the page already holds
   * instead (the owner, 20 Nov 2026): the newest fix the gate passed, or the
   * ends of what it is about to draw. Only with nothing at all, a wide neutral
   * view, the whole of the lower 48: a picture of "nothing here yet" rather
   * than a guess at a city. Every page fits to its pins or its dot right after,
   * as it always did; this is only the frame before that.
   *
   * No home is stored for it. A remembered position would be the same metro
   * again, written into a browser rather than a file. */
  var NEUTRAL_VIEW = { center: [39.8, -98.6], zoom: 4 };

  // The first of `candidates` that is a position, at `zoom`; or the neutral
  // view. A candidate is { lat, lon } (fixOf's shape), [lat, lon] (Leaflet's),
  // or null for "the page has none of this kind".
  function openingView(candidates, zoom) {
    var list = candidates || [];
    for (var i = 0; i < list.length; i++) {
      var c = list[i];
      if (!c) continue;
      var lat = Array.isArray(c) ? c[0] : c.lat;
      var lon = Array.isArray(c) ? c[1] : c.lon;
      if (typeof lat === 'number' && typeof lon === 'number' && isFinite(lat)
          && isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180) {
        return { center: [lat, lon], zoom: zoom || 12 };
      }
    }
    return { center: NEUTRAL_VIEW.center.slice(), zoom: NEUTRAL_VIEW.zoom };
  }

  // The newest row's position, by its `at`, among those fixOf passes; null for
  // none. A row with no `at` loses to one with any.
  function newestFix(rows) {
    var best = null, bestAt = -Infinity;
    (rows || []).forEach(function (o) {
      var at = fixOf(o);
      if (!at) return;
      var t = typeof o.at === 'number' && isFinite(o.at) ? o.at : -Infinity;
      if (best === null || t > bestAt) { best = at; bestAt = t; }
    });
    return best;
  }

  /* --- you are here --------------------------------------------------------
   *
   * The heartbeat's newest fix, drawn as a dot with a circle the size of its
   * own error, on both maps. What this decides and the pages only draw: one
   * rule for the dot, the circle, the label and the refusal, rather than two
   * pages each with their own idea of when a dot is too old.
   *
   * `fix` is the beat's `gps.fix` — the journal's own fields (lat, lon,
   * gpsAge, gpsErr, gpsMode, gpsOk, gpsWhy) and `freshFor`, the seconds
   * rpi/gps.py said this fix had left inside its staleness rule when the beat
   * was sent. `sinceMs` is how long ago, on the page's own clock, the beat
   * carrying it arrived.
   *
   * Three answers:
   *   null                     no fix: nothing drawn, nothing said. A rig run
   *                            without --gps is the driver's choice, and the
   *                            connection row already says a GPS that stopped.
   *   { line }                 the gate refused it for its QUALITY: nothing
   *                            drawn, and the reason said — a dot that quietly
   *                            is not there reads as a car that is nowhere.
   *   { lat, lon, err, grey,   a dot, grey once it is older than the rule: the
   *     label }                gate said `stale`, or the beat stopped coming
   *                            and the time since it outran `freshFor`. Grey
   *                            rather than gone, because "where the car WAS"
   *                            is still worth seeing beside the words saying
   *                            how long ago that was.
   *
   * The age in the label is the fix's age when the beat left plus the time
   * since it arrived — two durations, never two machines' clocks subtracted —
   * so a beat that stopped coming does not leave "2 s old" on the glass. */
  /* One line for each word rpi/gps.py's usable() refuses with except
     `stale`, which is a grey dot rather than none. Short, because they sit in
     the map's corner on a 228px column on the 3.5" hat; rpi/test_layout.py
     measures every one there, and rpi/test_lint.py holds this table to the
     gate's own words. `frozen` is a receiver repeating one position while
     the car moves — the owner's VK-162 under gpsd's binary mode did it for a
     whole shift — and is no dot, because the dot would be where the car was
     minutes ago drawn as where it is. */
  var GPS_REFUSED = {
    unrated: 'GPS gives no accuracy here',
    nomode: 'GPS reports no 2D/3D fix',
    rough: 'GPS too rough here',
    frozen: 'GPS stuck on one spot'
  };

  function spellSeconds(s) {
    if (s < 60) return Math.round(s) + ' s';
    if (s < 3600) return Math.floor(s / 60) + ' min';
    return Math.floor(s / 3600) + ' h';
  }

  /* Whether the live dot and the card's "where you were" ring are one place
     to draw (the owner's snaps of 22 Dec 2026: two blue marks for one car,
     zero apart at "0 s old"): a bright live dot (hereDot's, not grey) within
     CAR_SAME_M of the card's fix. Live.html then draws the dot alone and
     shows the ring again the moment the car moves off it. DRAWING ONLY:
     every figure is still measured from the card's fix. 60 m is chosen, not
     measured: about the two marks' radii together at the zoom a card frames,
     the distance at which they already overlap on the glass. */
  var CAR_SAME_M = 60;
  function oneCarMark(live, fix) {
    if (!live || live.grey || !pointOk(live) || !pointOk(fix)) return false;
    return crowMiles(live, fix) * 1609.344 <= CAR_SAME_M;
  }

  var BRIEF_AGE_S = 5;
  function hereDot(fix, sinceMs) {
    if (!fix || typeof fix.lat !== 'number' || typeof fix.lon !== 'number'
        || !isFinite(fix.lat) || !isFinite(fix.lon)) return null;
    var since = Math.max(0, Number(sinceMs) || 0) / 1000;
    if (fix.gpsOk !== true && fix.gpsWhy !== 'stale') {
      // `stale` is the one refusal that still has a position worth drawing:
      // usable() judges quality before age, so a stale fix was a good one.
      var why = GPS_REFUSED[fix.gpsWhy] || 'GPS fix not judged';
      return { line: fix.gpsWhy === 'rough' && typeof fix.gpsErr === 'number'
        ? why + ' (±' + Math.round(fix.gpsErr) + ' m)' : why };
    }
    // A fix the gate passed always has an error figure — usable() refuses one
    // without — so `err` is the circle's radius and the label's figure.
    var err = fix.gpsErr;
    var age = typeof fix.gpsAge === 'number' ? fix.gpsAge + since : null;
    // No `freshFor` is no time left: a fix that does not say how long it stays
    // inside the rule is grey from the moment it lands, never bright by default.
    var fresh = typeof fix.freshFor === 'number' ? fix.freshFor : 0;
    var grey = fix.gpsOk !== true || since > fresh;
    var label = '±' + Math.round(err) + ' m · '
      + (age === null ? 'age unknown' : spellSeconds(age) + ' old');
    /* `brief`, the rig map's corner (live.html's #hereNote; the owner's
       snaps of 22 Dec 2026): "±5 m · 0 s old" was four words for a fix that
       had just landed. The error alone while the fix is under BRIEF_AGE_S
       old and bright; the age comes back as it grows, and always on a grey
       dot, which is where the age is the news. map.html keeps `label`. */
    return {
      lat: fix.lat, lon: fix.lon, err: err, grey: grey, label: label,
      brief: !grey && age !== null && age < BRIEF_AGE_S ? '±' + Math.round(err) + ' m' : label
    };
  }

  /* --- where the car was, which is the whole of the improvement ------------
   *
   * The driver's own words: "usually the pickup/restaurant is the closest one
   * to me". That is exactly the question a geocoder cannot answer and a
   * coordinate can. Handed "Chipotle" it returns a Chipotle, and handed a
   * misread street it returns a real street somewhere — both with the same
   * confidence, and a hint typed once for a whole week is no help at all to a
   * driver who works more than one side of a metro.
   *
   * Since rpi/gps.py, a row carries the position the car was at when the card
   * came up. So each place can be searched inside a box around where the driver
   * actually was at that moment.
   *
   * Places named only by rows with no position — everything recorded before
   * the rig had a GPS, and every row whose fix had gone stale — get no anchor.
   * The middle of the whole range was tried as a fallback and is deliberately
   * not used: on a journal where only the last week carries positions, it
   * would box a place from eight months and two cities ago to last week's
   * metro and refuse it. A place whose own rows are silent about where they
   * were is a place this page knows nothing new about, and it is asked exactly
   * the way it was asked before any of this existed. */
  /* The town this window's cards keep naming, or null.
   *
   * What a place is asked WITH when nothing can box it. `anchorFor` above
   * answers null for every place on a journal whose rows carry no position —
   * which, measured on the owner's own week, is all 1,166 of them — and a place
   * with no box and no hint is asked of a world-wide geocoder as a bare string.
   * Handed "McDonald's" that way it returns a real McDonald's, confidently,
   * 4,801 miles away. 50.3% of this driver's distinct places have no comma in
   * them at all, so there is nothing in the string itself to locate them by.
   *
   * The cards already know the answer. Across that week the place names carry a
   * trailing town 517 times — Solvane 119, Harrowen 85, Tellmoor 68, Ivyhame
   * 40 — and every one of them is the same metro. So this is not a guess about
   * geography: it is reading back the town the rig already parsed off the
   * driver's own cards.
   *
   * Counted over DISTINCT place strings rather than over offers, so one
   * restaurant the driver is sent to forty times does not decide where the
   * whole window is searched.
   *
   * Requires a lowercase letter in the chunk, which is what keeps OCR wreckage
   * out: "ies, LAS" is one of the strings that actually produced a stray pin,
   * and "LAS" is not a town. */
  /* The town in one place name, or null — the rule above, on its own.
   *
   * Lifted out of localityOf rather than written a second time, because the
   * area ranking needs exactly this judgement and two copies of "what counts
   * as a town" would answer differently the first time either was touched.
   * Every word of the paragraph above applies here: the comma, the shape, and
   * the lowercase letter that keeps "ies, LAS" out.
   *
   * It is the card's own words and nothing else. No lookup, no coordinate, no
   * answer a geocoder gave — see the head of this file for why that line is
   * where it is. */
  function townOf(name, rule) {
    var v = (name == null ? '' : String(name)).trim();
    if (!v || typeof rule !== 'function') return null;
    var got = rule(v);
    var town = got && got.town;
    if (!town) return null;
    // The lowercase test, kept — and moved onto the SOURCE, because the rule
    // hands back a lowercased town and every answer would pass it otherwise.
    // It is what keeps "ies, LAS" out: an all-capitals tail is an abbreviation
    // or a fragment of a road name, not a place anybody lives. `rule` does not
    // make that distinction — it reads `LAS` as a town quite happily — so this
    // is the one piece of the old judgement that is still map-view's.
    var at = v.toLowerCase().lastIndexOf(town);
    if (at < 0) return null;
    var asWritten = v.slice(at, at + town.length);
    if (!/[a-z]/.test(asWritten)) return null;
    // Title case, because this is what the ranking prints and the rule
    // lowercases to compare. "Gorrel Springs", not "gorrel springs".
    return town.replace(/(^|[\s'-])([a-z])/g, function (_, before, c) {
      return before + c.toUpperCase();
    });
  }

  /* Whichever end of this job named a town. The dropoff first: it is a street
   * address on a card that prints one, where the pickup is usually a merchant
   * with no town in it at all. Measured on the owner's week, the dropoff
   * yields a town on 35% of counted offers and the pickup on 12%; taking
   * either reaches 41%, and the ranking is real on all three separately. */
  function townEndFor(offer, rule) {
    if (!offer) return null;
    if (townOf(offer.dropoff, rule)) return 'dropoff';
    if (townOf(offer.pickup, rule)) return 'pickup';
    return null;
  }

  /* ...and townFor is derived from it rather than restating the order.
   *
   * Written the other way round first — `townOf(dropoff) || townOf(pickup)`
   * here and a second function repeating that precedence — which is two
   * copies of one rule, and the first edit to either would have made the
   * ranking's rows disagree with the ranking. Which END a town came off is
   * not a footnote on this page: 86% of the placed rows come off the dropoff,
   * so a panel headed "where the money is" is mostly describing where jobs
   * END. */
  function townFor(offer, rule) {
    var end = townEndFor(offer, rule);
    return end ? townOf(offer[end], rule) : null;
  }

  function localityOf(offers, rule) {
    var seen = {}, tally = {};
    (offers || []).forEach(function (o) {
      ['pickup', 'dropoff'].forEach(function (k) {
        var v = (o && o[k] ? String(o[k]) : '').trim();
        if (!v || seen[v]) return;
        seen[v] = true;
        var tail = townOf(v, rule);
        if (!tail) return;
        tally[tail] = (tally[tail] || 0) + 1;
      });
    });
    var best = null;
    Object.keys(tally).forEach(function (t) {
      if (!best || tally[t] > tally[best]) best = t;
    });
    return best;
  }

  function anchorFor(offers, place) {
    var seen = [];
    (offers || []).forEach(function (o) {
      if (o.pickup !== place && o.dropoff !== place) return;
      var at = fixOf(o);
      if (at) seen.push(at);
    });
    return seen.length ? middleOf(seen) : null;
  }

  /* How wide to draw that box.
   *
   * Generous on purpose. The pickup is minutes away and the dropoff can be
   * forty miles, so a box tight enough to be clever would refuse the long
   * deliveries — and the thing being excluded here is not "a bit further than
   * usual", it is another state. Sixty miles is comfortably outside any real
   * job and comfortably inside the nearest place with the same street name.
   *
   * A degree of latitude is about 69 miles everywhere; a degree of longitude is
   * that times the cosine of the latitude, which at 34°N is about 57. Getting
   * that factor wrong would draw a box a fifth too narrow in the direction this
   * driver's metro is widest. */
  var BOX_MILES = 60;

  /* ...and snapped to a grid before it is drawn, which is what makes a place
   * you go back to stay looked up.
   *
   * The box is part of the cache key — it has to be, since the same place
   * asked inside a box and asked wide are two different questions. But the
   * anchor is the MEDIAN of the fixes on whichever rows are loaded, so one
   * more card from the same shop moves it a few hundred feet, and the journal
   * page's 7-day button against the map page's 30 moves it further. Every one
   * of those writes a new key for a place already answered. Measured on three
   * rows of one shop, taking the newest 3, 2 and 1: three keys, three asks.
   *
   * The places this costs are exactly the ones worth caching — the shops you
   * are sent back to. At one question a second, a page of them is a minute of
   * a driver watching an empty map fill in.
   *
   * A quarter degree is about 17 miles, so an anchor moving within one cell
   * asks the same question. The box is then padded by half a step in each
   * direction so the snapped box still CONTAINS every point the true box
   * would have: the answer stays a superset of the one that was wanted, never
   * a narrower search that quietly misses a long delivery.
   *
   * That is also why the cosine is taken at the cell edge furthest from the
   * equator rather than at the snapped centre. Cosine shrinks away from the
   * equator, so the widest the true box could have been anywhere in this cell
   * is at its outer edge; taking it at the centre would let a box near the top
   * of a cell come out narrower than the one it stands in for, and the
   * superset claim above would be false in exactly the direction that loses
   * places.
   *
   * Changing how the key is built strands what is already stored under the old
   * one, so the first map drawn after this lands asks its places again and is
   * slow once. The cache is not versioned out from under it: the answers taken
   * WITHOUT a box are keyed on the place alone, they are still right, and
   * throwing them away to tidy up would make that first map slower than it
   * needs to be. The stranded boxed entries are a few KB that nothing reads. */
  var ANCHOR_STEP = 0.25;

  function boxAround(at, miles) {
    if (!at) return null;
    var wide = miles || BOX_MILES;
    var half = ANCHOR_STEP / 2;
    var lat = Math.round(at.lat / ANCHOR_STEP) * ANCHOR_STEP;
    var lon = Math.round(at.lon / ANCHOR_STEP) * ANCHOR_STEP;
    var edge = Math.abs(lat) + half;
    var dLat = wide / 69.0 + half;
    var dLon = wide / (69.0 * Math.max(0.2, Math.cos(edge * Math.PI / 180)))
             + half;
    // Nominatim wants <left>,<top>,<right>,<bottom> — longitude first.
    return [(lon - dLon).toFixed(4), (lat + dLat).toFixed(4),
            (lon + dLon).toFixed(4), (lat - dLat).toFixed(4)].join(',');
  }

  /* --- pins that cannot be in the same shift as the rest ------------------
   *
   * A geocoder handed a misread street answers anyway, and the answer is a
   * real place somewhere: "Daffodll Ln" becomes a Daffodil Lane four states
   * away, with the same confidence as the right one. Two things go wrong
   * then, and the second is the worse one.
   *
   * It puts a pin in the wrong place — which is what the map is FOR, since a
   * person spots that instantly where the rig never could.
   *
   * And it silently ruins the view for everything else. Fitting the view over
   * a set containing one point eight hundred miles out is a map of the country
   * with the shift as a single dot, so the one bad lookup hides the ninety
   * good ones the driver came to check.
   *
   * A shift happens in one metro. Distance from the MEDIAN of the pins, and
   * the threshold is deliberately generous: a long ride is forty miles and
   * this refuses nothing under seventy-five, so what it catches is another
   * state rather than a longer trip than usual. */
  var FAR_MILES = 75;

  function straysAmong(found, miles) {
    var far = miles || FAR_MILES;
    var names = Object.keys(found || {});
    var points = [];
    names.forEach(function (q) { if (found[q]) points.push(found[q]); });
    var middle = middleOf(points);
    var strays = {};
    if (!middle) return strays;
    names.forEach(function (q) {
      if (!found[q]) return;
      var out = crowMiles(middle, found[q]);
      if (out > far) strays[q] = out;
    });
    return strays;
  }

  /* The same accusation, made against a point that was MEASURED.
   *
   * straysAmong takes the middle of the pins and asks which are far from it,
   * which works on a whole shift and cannot work on two or three places: with a
   * pickup and a dropoff the middle IS the midpoint, both ends come out equally
   * far, and it accuses whichever it likes. The panel's map has exactly that
   * many places, so it had no stray test at all — a misread street answered by
   * a real one two states away was drawn, framed, and then used as one end of
   * the "out of your way" figure.
   *
   * What the panel has that a whole-shift map does not is an anchor that is not
   * a guess: the GPS fix the scanner put on THIS card's offer line when the
   * card came up (cardFix, below). Distance from THAT is
   * a claim about one lookup rather than a vote among lookups, and it is the
   * same argument map.html already makes for drawing the trail — the measured
   * thing is the only one that can contradict a pin without being the same kind
   * of thing as the pin.
   *
   * No anchor, no accusation. A card that came up with no fix knows nothing
   * new about these places and must not start guessing on thinner evidence. */
  function farFrom(anchor, found, miles) {
    var far = miles || FAR_MILES;
    var out = {};
    if (!anchor) return out;
    Object.keys(found || {}).forEach(function (q) {
      if (!found[q]) return;
      var away = crowMiles(anchor, found[q]);
      if (away > far) out[q] = away;
    });
    return out;
  }

  /* --- the card's own disc -------------------------------------------------
   *
   * live.html's Map view states one figure, "+N mi out of your way", and it
   * was measured from the newest journal row that carried a position — up to
   * twenty minutes old, cached two minutes more — with nothing asking whether
   * the map had found the right branch. A same-brand pin 21.8 miles from the
   * car on a job whose whole trip was 9.4 printed "+31.3 mi out of your way":
   * farFrom's 75 miles cannot see a wrong McDonald's in the next town.
   *
   * The CARD can. Its distance counts the drive from the car to the pickup and
   * on to the end, and a straight line cannot beat the road, so a pin farther
   * from where the car was when the card came up than the card's own distance
   * plus SLACK_MI is a pin the map got wrong. The same argument judge() makes
   * about the two ends of one job, made from the car — so the same rule,
   * `vouches`, decides whether the figure is one the rig stands behind, and the
   * same slack. Nothing here becomes a rate, a verdict or a distance on the
   * panel: it decides only whether the one figure Map view states may be
   * stated, and says why when it may not.
   *
   * The fix is the CARD's: the one the scanner captured once when the card
   * landed and put on the offer line, which is also the point the platform
   * measured the card's distance from (give or take the seconds between). Only
   * one rpi/gps.py's gate passed, through fixOf. A fix the gate refused says
   * why, in words, rather than reading as no fix at all. (The one exception
   * is the SEARCH disc, discFor, which may be centred on a fix refused only
   * as rough and is widened by its error — discFix says why a disc may and a
   * position may not. Nothing here reads it.) */
  var SLACK_MI = 0.5;

  /* judge()'s yardstick rule, stated once for both of its users: a figure the
     reader finished (`whole`), did not doubt (`milesUncertain`) and did not
     set aside (`suspect`). See the long note at judge(). */
  function vouches(o) {
    return !!o && !o.milesUncertain && o.whole !== false && !o.suspect;
  }

  /* Where the car was when this card came up, or why there is nothing to
     measure from. `why` is null for a card that carried no coordinate at all
     (no --gps, no answer, or a fix gone stale before the card landed —
     Phone.fix() hands out none of those), else the gate's own word. */
  function cardFix(o) {
    // No card at all is not a card without a fix: a hold read back from a
    // holding.json written before the server kept the card has none, and
    // "came up without a GPS fix" said of it is a claim nobody measured.
    if (!o) return { at: null, why: 'nocard', err: null };
    var at = fixOf(o);
    if (at) return { at: at };
    return { at: null, why: fixRefused(o),
             err: (o && typeof o.gpsErr === 'number') ? o.gpsErr : null };
  }

  /* Whether this card's distance may be held against a pin measured from the
   * car, and if not, which of four reasons. The verifier's corrections to the
   * design study, each a clause:
   *
   *   none       the card stated no distance.
   *   untrusted  judge()'s rule refuses it, or rate() doubted one of its
   *              figures (`doubt`). The offer line carries no `suspect`;
   *              journal.py sets it whenever `doubt` is set, so `doubt` is the
   *              same refusal read off the line.
   *   early      "Early look - Order in progress": 27 of the week's 1,166
   *              cards. Offered inside a job, and nothing says whether the
   *              figure starts at the car or at that job's end — counted from
   *              the end, a right pin is refused.
   *   shape      neither a printed total (`hasTotal`) nor two legs the rig
   *              summed. 528 of the week's cards stop here, every one a
   *              card of one leg, as in "$7 Guaranteed · 7.8 mi + 24 min" —
   *              DoorDash, by AUDITS.md's own reading — and whether that
   *              figure counts the drive to the restaurant is not known until
   *              it is seen. "No yardstick yet", not a guess.
   *
   * The SUMMED figure, never `toPickupMiles`: the approach leg alone leaves
   * only the half mile to absorb the car moving between the platform's
   * measurement and the rig's fix, and that motion has not been measured.
   * Measured over the week's 1,166 cards in this order: 10 none, 17
   * untrusted, 27 early, 528 shape, and 584 yardsticks — 577 of them naming
   * a pickup, 267 of them carrying a decimal the rig put back. */
  function cardYardstick(o) {
    if (!o || typeof o.miles !== 'number' || !isFinite(o.miles) || o.miles <= 0) {
      return { why: 'none' };
    }
    if (!vouches(o) || o.doubt) return { why: 'untrusted' };
    if (o.earlyLook) return { why: 'early' };
    // An Uber ADD-ON card ("+0.4 mi", "+10 min") prints what it ADDS to the
    // trip in progress, not a trip: the owner's 26 Oct shift, order #5, whose
    // door was #4's own and fell outside a disc of 0.4 mi and the slack round
    // the add-on's fix. Its figure is no yardstick for a pin on its own; the
    // held add-on's search disc is the trip's, grown by it (discFor's `base`).
    // `addon` is server.js's cardOf, set only on an add-on's card.
    if (o.addon === true) return { why: 'addon' };
    if (!(o.hasTotal || (o.legs || 0) >= 2)) return { why: 'shape' };
    return { miles: o.miles, corrected: !!o.milesCorrected };
  }

  /* A pin the card contradicts, or null. `yard` is cardYardstick's answer
     with a figure in it. */
  function outsideCard(fix, pin, yard) {
    var crow = crowMiles(fix, pin);
    return crow > yard.miles + SLACK_MI ? { crow: crow } : null;
  }

  /* Whether this card refuses this pin, as a fact rather than a sentence:
     null for a pin it allows AND for a card that is no yardstick (that is a
     figure withheld, not a pin refused). live.html asks this once per pin and
     uses the one answer twice — the pin's colour and the line under the map —
     so the map and its caption cannot keep two rules for "this pin is
     wrong". */
  function cardRefuses(o, fix, pin) {
    if (!fix || !pin) return null;
    var yard = cardYardstick(o);
    if (!yard.miles) return null;
    var out = outsideCard(fix, pin, yard);
    // ...nor one inside the reach from where an order already in the car
    // ends (afterParts: a card taken with one held), the disc discFor
    // searches it in beside the fix's — one edge for the search and the
    // accusation.
    if (out && afterParts(o, yard.miles).some(function (a) {
      return crowMiles(a.at, pin) <= a.miles;
    })) return null;
    return out ? { crow: out.crow, miles: yard.miles,
                   corrected: yard.corrected } : null;
  }

  /* --- searching inside the disc, on the NucBox ----------------------------
   *
   * The disc above refuses a wrong pin AFTER a geocoder chose it. With the
   * NucBox's own Nominatim there is no rate limit to ration questions by, so
   * the choosing can happen inside the disc instead: ask for several
   * candidates in a box round the card's disc, keep the ones inside it, and
   * use one only when exactly one fits or every one that fits is the same
   * place. Measured on the real install (Georgia, 4.5): McDonald's in a box
   * round Harrowen answered ten branches, every one inside the box with a
   * house number and a street. Handed limit=1, as the public path is, it
   * would have pinned whichever of the ten came first.
   *
   * WHAT IS ASKED, by the shape of the place string (searchPlan):
   *
   *   "Jimmy John's (1985 Vosk Parkway NW)"  a door in the bracket: the
   *        street= search for "1985 Vosk Parkway NW". The name is not asked:
   *        the address is the more exact of the two.
   *   "Gloamwood Pkwy SE, Solvane"            street= "Gloamwood Pkwy SE";
   *   "4821 Kestrel Dr, Harrowen"             the town is NOT sent, and NOT
   *        the Trip Planner's door line too.   used. Measured: q=Gloamwood
   *                                            Pkwy SE, Solvane, GA found 0
   *        and the street alone in the box found 2, in Hollowmere. Uber's
   *        town is the postal town and OSM's is the place (Solvane against
   *        Hollowmere; Harrowen against Tellmoor for 1985 Vosk Parkway). It
   *        was kept as a tie-break among candidates inside the disc, and that
   *        is the same mistake one step later. Probed: Gloamwood Parkway in
   *        Hollowmere and a namesake 1.35 mi off whose OSM address said
   *        Solvane, both inside a 3.0 mi card's disc, and the card's
   *        "Solvane" pinned the namesake — chosen by the one word the real
   *        install showed disagrees with OSM. Two that fit and disagree are
   *        a refusal, whatever the card's town says.
   *        A street with a house number is a door: it is pinned only where
   *        the answer HAS that number (see hasDoor) — Nominatim asked for
   *        a door it does not hold answers the street instead, at the same
   *        confidence, and that was pinned as the door.
   *   "A & B, Town"                           cross streets: a and b, asked of
   *        the NucBox's street index (NbxSearch.corner), never of Nominatim,
   *        which answers ONE point for a whole street (Vosk Parkway NW came
   *        back as one result), so the corner of two cannot be asked of it.
   *        With no street index set this says so rather than pinning one
   *        street; three names, or an empty one, are not a corner.
   *   "Street, Town" with no number, when the street index is set: its
   *        stretch inside the disc (NbxSearch.stretch), not Nominatim's one
   *        point for it.
   *   anything else                           the merchant's name, q=, with
   *        a trailing "(Plaza)" or "(Town)" dropped — "Kroger (Merlah
   *        Square)" is asked as Kroger, and the disc chooses among them.
   *
   * "Uber's abbreviations are fine" is measured too: Pkwy and SE are matched
   * by the real install, so the string goes as the card printed it. */
  /* What is SEARCHED for a place, which is not always what was read.
   *
   * A ⌖ read off a navigation screen can come back with OCR litter in front of
   * the door: the rig held "ss be 4 1610 Hidemoor Blvd, Tellmoor, GA 90744"
   * as the end of the order in the car (the coordinator's /api/status, taken
   * on shift after the pins went). searchPlan cut that at the comma and asked
   * for a street called "ss be 4 1610 Hidemoor Blvd" with no door, which no
   * NucBox holds, and the public map was handed the whole string; either way
   * the held end had no pin, and the next card took off the glass the one
   * pin that had stood for it (see heldForPanel in server.js).
   *
   * The rule is a shape, not a place: a run of short tokens that do not
   * start with a capital ("ss", "be", "4", "•"), at most three characters
   * each, in front of a house number and a capitalised word, is dropped. A
   * street that has a number in its NAME keeps it — "Hwy 63 Bypass", "US 41",
   * "Old 88 Hwy" all start with a capital, so nothing is in front to drop.
   * Applied to the search only: the place keeps its text as read, in the
   * journal, on the hold and in the caption, and every place is searched by
   * this one rule, the card's and the held order's alike. */
  function searchText(place) {
    var s = String(place == null ? '' : place).replace(/\s+/g, ' ').trim();
    var m = /^((?:[^A-Z\s]\S{0,2} )+)(\d+[A-Za-z]? [A-Z])/.exec(s);
    return m ? s.slice(m[1].length) : s;
  }

  /* A Trip Planner stop's name as shown, which is not always what was read.
   *
   * The stop's icon sits in front of the name and the reader makes letters of
   * it: the driver's planner for a restaurant pickup came back as
   * "oe <Restaurant> – <Town>" (holding.planner.stops on shift), the "oe" being
   * the icon. The rule is a shape: ONE token of one or two lowercase letters,
   * then a capitalised word, loses the token. A name that starts lowercase
   * for real keeps it unless a capital follows it — "de Lima" would lose
   * "de"; no such pickup is on file. Display only, as searchText is search
   * only: the stop keeps its text as read on the hold and in the journal. */
  function plannerName(name) {
    var s = String(name == null ? '' : name).replace(/\s+/g, ' ').trim();
    s = nameNoise(s);
    var m = /^[a-z]{1,2} (?=[A-Z])/.exec(s);
    s = m ? s.slice(m[0].length) : s;
    // ...and the scroll bar or the stop's chevron read as ONE lowercase
    // letter after a capitalised name, with no mark beside it for nameNoise
    // to go by: "Teriyaki Madness a" on the owner's planner reads of 12 Nov
    // (the store's own name; the letter on the panel's big title). A
    // customer's lowercase "anise v" has no capitalised word and keeps it.
    return /[A-Z][a-z]{2}/.test(s) ? s.replace(/ [a-z]$/, '') : s;
  }

  /* ...and the litter round a CUSTOMER's name (the owner's snaps of 28-29
     Oct: "i © anise v. .", "7 © JesusR. te", "oe jonathan |."): the screen's
     edge, the icon and the initial's dot read as letters and marks. Only
     where the read carries a mark (a token of no letter or digit, "©",
     "|."), which no name on file does: the tokens of one or two characters
     and marks before the first word of three letters or more go, and the
     marks and one- or two-lowercase-letter tokens after the last. An
     initial ("v.", "Q.") stays. Assemble's nameWords asks the same of a
     name's words. Display only, as above; a read with no word is left be. */
  function nameNoise(s) {
    var ws = s.split(' ').filter(Boolean);
    function mark(w) { return !/[A-Za-z0-9]/.test(w); }
    function word(w) { return /[A-Za-z]{3,}/.test(w); }
    if (!ws.some(mark) || !ws.some(word)) return s;
    var i = 0;
    while (i < ws.length && !word(ws[i]) && (mark(ws[i]) || ws[i].length <= 2)) i += 1;
    ws = ws.slice(i);
    while (ws.length > 1 && (mark(ws[ws.length - 1]) || /^[a-z]{1,2}$/.test(ws[ws.length - 1]))) {
      ws.pop();
    }
    return ws.join(' ');
  }

  /* The held order's pickups off its Trip Planner, in the order the planner
   * lists them, as the places to pin: { q, name } each, `q` the stop's line
   * (the street with its town, state and ZIP when they read), searched by the
   * one rule every place is (searchPlan: a door is pinned only where the
   * answer has its number, the town is never sent to the NucBox), `name` as
   * shown (plannerName).
   *
   * THE STREET ALONE ends in a comma. With no town the planner's line is the
   * bare street, and searchPlan reads a place with no comma as a merchant's
   * NAME: "<n> <Street> Parkway", the driver's own pickup on shift, would
   * have gone to the search as q= with no door rule. The comma is
   * searchPlan's mark for "a street, then its town", and the town is the
   * part it drops anyway. A pickup with no
   * street is not a place and is left out — its name is never searched: a
   * chain's name inside a disc finds whichever branch, and that is the wrong
   * restaurant at the confidence of the right one.
   *
   * EVERY pickup on the newest planner read, visited or not: the planner
   * lists the stops still ahead, and a press after the pickup reads a list
   * without it. The app keeps listing one the car has already called at
   * until the driver swipes it, so the server also marks a pickup visited
   * when the car has stopped there and left (visitPickups in server.js), and
   * the panel takes those out of the run itself, by pickupKey; nothing here
   * follows the car.
   *
   * A dropoff is never one of these, and a pickup is never anything else:
   * the order's end comes from holding.dropoff alone (plannerDestination in
   * assemble.js files dropoffs only). */
  function heldPickups(stops) {
    return (Array.isArray(stops) ? stops : []).filter(function (s) {
      return !!pickupKey(s);
    }).map(function (s) {
      var p = { q: pickupKey(s), name: plannerName(s.name) || null };
      // ...and, with two orders in the car, the one whose card names this
      // store (`of`, server.js ownPickups), for its pin's number. Absent
      // when no one order's does.
      if (s.of) p.of = s.of;
      return p;
    });
  }

  /* One planner stop's `q` as heldPickups gives it, or null for a stop that
     is not a pickup with a street. The name a pickup goes by everywhere it
     is visited: the pin the server keeps (keepPickupPin), its `pickups`,
     the `visited` list the panel is sent, and the panel's next stop, which
     reads the raw stops — so the rule is here once. */
  function pickupKey(s) {
    if (!s || s.kind !== 'pickup' || !s.street) return null;
    return s.city && s.line ? s.line : s.street + ',';
  }

  /* The held order's run as drawn: the car, its pickups not yet visited in
   * the planner's order, then its end — each only where it has a point, so a
   * pickup with no pin is a gap the line goes straight across, not a vertex
   * at nowhere. Straight segments; with the NucBox's router set, Map view
   * draws the same points along the roads instead (NbxSearch.runLine) and
   * falls back to these. Never a figure of its own: one for this run would be
   * a second distance the caption has no room for. The caption's one figure
   * is measured against this same run — the new pickup in the best of its
   * gaps (detourThrough) — and only when every stop on it has a pin. [] when
   * fewer than two points have a place. */
  function heldRun(car, pickups, end) {
    var pts = [car].concat(pickups || [], [end]).filter(function (p) {
      return p && isFinite(p.lat) && isFinite(p.lon);
    }).map(function (p) { return [p.lat, p.lon]; });
    return pts.length >= 2 ? pts : [];
  }

  /* Where the held order's run starts between offers, when no card's fix is
   * there to start it from: the car's live fix, KEPT until the car is more
   * than ROUTE_MOVE_M from it or the leg changes (`leg`, a key of the stops
   * still ahead — a pickup visited, ✓ Took, a new end). So the run is one
   * road question per leg and per ~300 m, answered from NbxSearch's cache in
   * between, and never one per GPS fix. 300 m is chosen, not measured: past a
   * block or two the drawn road plainly starts behind the car; under it the
   * start sits inside the fix's own circle. `kept` is the last answer or
   * null, `fix` { lat, lon } or null. Returns { at, leg } or null — null
   * with no fix, and the straight run from no car as before. */
  var ROUTE_MOVE_M = 300;
  function routeFrom(kept, fix, leg) {
    if (!fix || !isFinite(fix.lat) || !isFinite(fix.lon)) return null;
    if (kept && kept.leg === leg
        && crowMiles(kept.at, fix) * METRES_PER_MILE <= ROUTE_MOVE_M) return kept;
    return { at: { lat: fix.lat, lon: fix.lon }, leg: leg };
  }

  /* --- a run drawn to whatever can be drawn (the owner, 21 Oct) -------------
   *
   * "It would be better if the map tried to route something or anything it
   * can." 15:00 that day, one Uber order held: its end the card's corner
   * "<A> Flat Ct & <B> Rd, Harrowen" (no house number), the planner's pickup
   * read "Tellmoor" alone, and nothing was routed. Map view's run — the held
   * order's, and the offer's own trip — now goes down a ladder and stops at
   * the first rung it can stand on:
   *
   *   'door'    the end pinned at its door: drawn, said nothing, as before;
   *   'street'  a numberless street's point (stretchInDisc), a short street
   *             the server pinned (`by` 'street'), or one of a corner's two
   *             streets where they do not meet in the disc (cornerStreet):
   *             "route to street, not door";
   *   'corner'  where the corner's two streets meet (NbxSearch.corner):
   *             "route to corner";
   *   'pickup'  no end that can be drawn, a pickup pinned: the car to the
   *             pickups, "route to pickup only".
   *   'area'    (the owner, 24 Oct) a door refused as 'several' or 'nodoor'
   *             whose answers in the disc are one general area (withArea,
   *             AREA_MI): their middle, `approx: true`, "≈ route to area,
   *             2 within 0.3 mi". Below the door, above the pickup.
   *
   * DRAWING ONLY. No figure comes of any rung (the detour stays mapLine's,
   * refused or ranged as it was), and nothing here is posted: GPS arrival is
   * armed by the server's door pin and its rules alone (pinHeldEnd sends a
   * door askNucBox found, never a point of this). */
  var ROUTE_NOTES = { street: 'route to street, not door', corner: 'route to corner',
                      pickup: 'route to pickup only', area: '≈ route to area',
                      // ...and an end that is DoorDash's map label (guessDisc).
                      guess: '≈ from DoorDash\'s map' };

  /* The words for an area's rung: how many answers and how far apart, so
     the driver can see how rough the end of the run is — "10+" where the
     list was cut (withArea's `cut`), and a street's area (streetArea,
     `rough`) said as one, "≈ route to street area", with no count: its
     spread is a street's length, not answers that disagree. `pickup` for
     the offer's own pickup or the held order's, routed to as a stop and not
     the end: "≈ pickup area" — said ONLY inside that pickup's own
     refusal, where routeSaid gives the count or the street (its `about`'s
     area), and nowhere else: after another end's refusal and its disc's
     tail, "≈ route to pickup area, 10+ within 1.0 mi", "≈ route to pickup
     street area" and "≈ pickup area" each took the caption past two rows
     at 800x480 and its chip past three on the hat (rpi/test_layout.py).
     Elsewhere the faded "≈" ring on the map says it. */
  function areaNote(at, pickup) {
    if (pickup) return '≈ pickup area';
    var head = '≈ route to ' + (at && at.rough ? 'street ' : '') + 'area';
    // ...and the distance band's (bandPick): the card's figure it was
    // chosen by, "≈ route to area, by card's 1.2 mi" — not how many or how
    // far apart, which the band has already narrowed.
    if (at && at.band && isFinite(at.cardMi)) {
      return '≈ route to area, by card\'s ' + Number(at.cardMi).toFixed(1) + ' mi';
    }
    if (!at || at.rough) return head;
    return head + ((at.n > 1 || at.cut) && isFinite(at.miles)
      ? ', ' + at.n + (at.cut ? '+' : '') + ' within ' + Math.max(0.1, at.miles).toFixed(1) + ' mi'
      : '');
  }

  /* The rung an end's point stands on: `place` the text searched, `at` its
     point, `by` who pinned it where the server did ('street' for a short
     street). Null with no point. An area (`approx`) is said before
     anything else, so it can never be taken for a door. */
  function routeRung(place, at, by) {
    if (!at) return null;
    if (at.approx === true) return 'area';
    if (at.street === true || at.stretch || by === 'street') return 'street';
    var plan = searchPlan(place);
    return plan && plan.kind === 'cross' ? 'corner' : 'door';
  }

  /* The points to route and the words to say: the car, the pickups pinned,
     then the end on `rung` — or, with no end, the car to the pickups, which
     is 'pickup' ("route to pickup only"). { pts, note } with `note` null at
     the door, or null when fewer than two points can be drawn, or with no
     end and no pickup (a car alone goes nowhere). */
  function routeLadder(car, pickups, end, rung, drops) {
    function ok(p) { return !!p && isFinite(p.lat) && isFinite(p.lon); }
    var picks = (pickups || []).filter(ok);
    var e = ok(end) ? end : null;
    if (!e && !picks.length) return null;
    // ...and a batched trip's other doors (heldDrops), between the pickups
    // and the end, only where the end itself is drawn: with no end there is
    // no "on the way to" for them to be on.
    var via = e && Array.isArray(drops) ? drops.filter(ok) : [];
    var pts = [car].concat(picks, via, e ? [e] : []).filter(ok);
    if (pts.length < 2) return null;
    var note = !e ? ROUTE_NOTES.pickup : rung === 'area' ? areaNote(e)
      : rung && rung !== 'door' ? ROUTE_NOTES[rung] || null : null;
    var out = { pts: pts, note: note };
    var skipped = e && Array.isArray(drops) ? drops.length - via.length : 0;
    if (skipped) out.skip = dropsSkipped(skipped);
    return out;
  }

  /* --- a batched trip's other doors (the owner's snap, 24 Oct 03:03) --------
   *
   * One Uber trip: ONE pickup, "Pickup • 2 orders", then two dropoffs, by
   * 3:23 and by 3:36. The panel listed both ("▸ Dropoff by 3:23 · ...",
   * "▸ Dropoff by 3:36 · ...", "2 dropoffs: end not guessed"), the end was
   * pinned at the second customer's door and armed — and the run on the map
   * went car -> D, straight past the first customer's door, which is where
   * the car was actually going first.
   *
   * So with ONE order in the car whose Trip Planner lists more than one
   * dropoff, the run is car -> the pickups not yet visited -> each dropoff
   * the planner lists BEFORE the order's end, in the planner's order -> the
   * end. `stops` is the planner as the hold keeps it (pages merged,
   * Assemble.mergePlanner), `end` holding.dropoff. Returns [{q, name, n}],
   * `q` the stop's line as pickupKey makes one (the street and its town,
   * or the bare street ending in a comma; null for a dropoff with no
   * street, which is counted and skipped, never searched by its name), `n`
   * 1, 2, ... for its mark (D1, D2). [] when the planner lists one dropoff
   * or none, when no planner dropoff or more than one is on the end's
   * street (which of them IS the end is then not known, and a run through
   * "the others" might go through the end twice or leave a door out), and
   * for the dropoffs listed AFTER the end: the run stops at the end, as it
   * does everywhere, and which end the order has is the server's rule
   * (batchPlan, the label, a press), never this.
   *
   * The end is told by its street as Assemble.sameStreet tells it — the part
   * before the first comma, case, commas and spacing ignored — because this
   * file is the page's and assemble.js is not loaded there.
   *
   * DRAWING ONLY, like every rung of the ladder. They are searched by Map
   * view on the NucBox as the end is (NbxSearch.place in the held card's
   * disc, a door by its number; the general area of 'several' or 'nodoor'
   * allowed, dropPoint), and their points are drawn on the run and marked,
   * and that is all: never posted to the server, never a door pin, never
   * what the GPS drop is armed by, never the restaurant guard's, never a
   * stop of the detour's figure (detourThrough is handed the pickups alone,
   * as before). */
  function dropKey(s) {
    if (!s || s.kind !== 'dropoff' || !s.street) return null;
    return s.city && s.line ? s.line : s.street + ',';
  }

  function streetPart(t) {
    return typeof t === 'string'
      ? t.split(',')[0].toLowerCase().replace(/[\s,.]+/g, ' ').trim() : '';
  }

  function heldDrops(stops, end) {
    var list = (Array.isArray(stops) ? stops : []).filter(function (s) {
      return !!s && s.kind === 'dropoff';
    });
    var key = streetPart(end);
    if (list.length < 2 || !key) return [];
    var at = [];
    list.forEach(function (s, i) { if (streetPart(s.line || s.street) === key) at.push(i); });
    if (at.length !== 1) return [];
    return list.slice(0, at[0]).map(function (s, i) {
      return { q: dropKey(s), name: plannerName(s.name) || null, n: i + 1 };
    });
  }

  /* A dropoff's point for the run off NbxSearch.place's answer: the door
     where one was found, else the general area of its answers (withArea,
     `approx: true`), else null — which the run skips and says. ...and the
     distance band's area (`bandArea`, NbxSearch.band; the owner, 25 Oct)
     before the general one where live.html found one: `band: true`, still
     approximate, still no door. */
  function dropPoint(res) {
    if (!res) return null;
    var a = res.at || res.bandArea || res.area;
    if (!a || typeof a.lat !== 'number' || typeof a.lon !== 'number'
        || !isFinite(a.lat) || !isFinite(a.lon)) return null;
    if (res.at) return { lat: a.lat, lon: a.lon };
    return a === res.bandArea ? { lat: a.lat, lon: a.lon, approx: true, band: true }
      : { lat: a.lat, lon: a.lon, approx: true };
  }

  // The words for the dropoffs the run could not place: said after the
  // caption, like a rung's, so the driver knows the line leaves one out.
  function dropsSkipped(n) {
    return 'route skips ' + n + ' dropoff' + (n === 1 ? '' : 's') + ', not found';
  }

  /* --- a batched trip's door the car has been to (the owner's ask, 24 Oct) --
   *
   * A delivered dropoff only left the planner the hold keeps when a read
   * showed the list's top (Assemble.mergePlanner), so after the first door
   * the run went on drawing the car back to it. On the page, DRAWING ONLY:
   * once the car's fix has been within DROP_NEAR_MI of a dropoff the run
   * placed (door or area, dropPoint), and then further than DROP_LEFT_MI
   * from it, that dropoff is PASSED — left off the run, and off the
   * detour's dashed line, and marked done ("D1 ✓", faded). Both distances
   * are chosen, not measured: 0.1 mi is a door and its kerb, the drive of a
   * house or a block of flats' lot, past a fix's ±25 m; 0.2 mi to leave
   * keeps a fix that wanders at the edge of 0.1 from calling it left. A car
   * that only drives past within 0.1 mi counts too — the planner is the
   * app's word, this is a drawing's guess, and a reload forgets it.
   *
   * `state` the stop's last ('near', 'passed' or undefined), `at` its point,
   * `fix` the car's (a hereDot that is neither a refusal nor grey; anything
   * else changes nothing). Returns the new state. NEVER the server's: the
   * GPS drop, its door pin and the hold are not told, and no figure moves —
   * the stated detour is measured as before (detourThrough, no dropoff). */
  var DROP_NEAR_MI = 0.1;
  var DROP_LEFT_MI = 0.2;

  function dropPassStep(state, at, fix) {
    if (state === 'passed') return state;
    if (!at || !fix || fix.line || fix.grey || !isFinite(at.lat) || !isFinite(fix.lat)) {
      return state;
    }
    var mi = crowMiles(fix, at);
    if (mi <= DROP_NEAR_MI) return 'near';
    return state === 'near' && mi > DROP_LEFT_MI ? 'passed' : state;
  }

  /* --- a planner door the car STOPPED at, then left (for the fastest order) --
   *
   * dropPassStep above is a drawing's guess: a car that only drives within
   * 0.1 mi of a door "passes" it. The fastest order is advice the driver acts
   * on, and a stop wrongly taken off it sends the car past a customer still
   * waiting, so it asks more: the server's own arrival rule at a door
   * (server.js stepAt, the 12 Oct replay's numbers), on the page. The car's
   * fix within DOOR_ARRIVE_M plus its error (capped at DOOR_ERR_CAP_M, so
   * 100 m at most) for DOOR_DWELL_MS with no silence over DOOR_GAP_MS is a
   * stop there; after it, DOOR_LEAVE_FIXES fixes in a row past DOOR_LEAVE_M
   * is left: PASSED. Only a point found at its DOOR (never an `approx` area:
   * approximate points are drawing only), and only a fix the gate passed and
   * still fresh (a hereDot that is no refusal and not grey).
   *
   * `state` the stop's last (undefined, an object, or 'passed'), `now` the
   * page's clock at the beat. Returns the new state, a new object, never
   * changing the one given. ADVICE ONLY: the hold, the GPS drop, its door pin,
   * a finish and every figure never hear of it. */
  var DOOR_ARRIVE_M = 75;
  var DOOR_ERR_CAP_M = 25;
  var DOOR_DWELL_MS = 60000;
  var DOOR_GAP_MS = 20000;
  var DOOR_LEAVE_M = 300;
  var DOOR_LEAVE_FIXES = 2;

  function doorStopStep(state, at, fix, now) {
    if (state === 'passed') return state;
    if (!at || at.approx || !fix || fix.line || fix.grey || typeof now !== 'number'
        || !isFinite(at.lat) || !isFinite(at.lon) || !isFinite(fix.lat) || !isFinite(fix.lon)) {
      return state;
    }
    var s = state && typeof state === 'object' ? state : {};
    var m = crowMiles(fix, at) * METRES_PER_MILE;
    if (s.stopped) {
      if (m <= DOOR_LEAVE_M) return { stopped: true, out: 0, lastAt: now };
      var out = (s.out || 0) + 1;
      return out >= DOOR_LEAVE_FIXES ? 'passed' : { stopped: true, out: out, lastAt: now };
    }
    var err = typeof fix.err === 'number' && isFinite(fix.err) ? fix.err : DOOR_ERR_CAP_M;
    if (m > DOOR_ARRIVE_M + Math.min(err, DOOR_ERR_CAP_M)) return { lastAt: now };
    var gap = typeof s.lastAt === 'number' ? now - s.lastAt : Infinity;
    var since = typeof s.inSince === 'number' && gap <= DOOR_GAP_MS ? s.inSince : now;
    return now - since >= DOOR_DWELL_MS ? { stopped: true, out: 0, lastAt: now }
      : { inSince: since, lastAt: now };
  }

  /* The run's dropoffs as routeLadder is handed them: each one's point, null
     for one not found (counted as skipped), and the PASSED left out
     altogether (dropPassStep) — not skipped, done. */
  function dropsAhead(drops) {
    return (Array.isArray(drops) ? drops : []).filter(function (d) {
      return !!d && !d.passed;
    }).map(function (d) { return d.at || null; });
  }

  /* The detour's dashed leg after the new pickup, when the figure put it
     after the held order's last pickup and before its end (detourThrough's
     `to` is the end): pickup -> each dropoff still ahead -> the end, as the
     run goes, not straight past them (the owner's ask of 24 Oct). DRAWING
     ONLY: the figure stays the one measured pickup -> end; no mile is
     measured to a dropoff. Any other `to` (a held restaurant) is the one
     leg it was. [[lat, lon], ...] or null. */
  function detourOnward(pick, to, end, ahead) {
    function ok(p) { return !!p && isFinite(p.lat) && isFinite(p.lon); }
    if (!ok(pick) || !ok(to)) return null;
    var isEnd = ok(end) && (to === end || (to.lat === end.lat && to.lon === end.lon));
    var via = isEnd && Array.isArray(ahead) ? ahead.filter(ok) : [];
    return [pick].concat(via, [to]).map(function (p) { return [p.lat, p.lon]; });
  }

  /* --- every planner door on the map, and the fastest order through them ---
   *
   * The owner, on the snap of 31 Oct 21:46 (an Uber batch and its add-on held,
   * the Trip Planner scrolled, two pickups and three dropoffs on the phone):
   * "the addresses do not need to be linked to the order, it just needs to be
   * mapped. Though it would be helpful if it optimized the shortest/fastest
   * route". Until then a planner dropoff reached the map only as one order's
   * end (holding.dropoff) or, with ONE order in the car, as a door listed
   * before that end (heldDrops); with two in the car, or with no end filed
   * ("3 dropoffs: end not guessed"), the other doors were drawn nowhere.
   *
   * plannerDoors(stops, done): every stop of the held planner that has a door
   * — a street that starts with its house number, so searchPlan asks it as a
   * door, never a chain's name or a town — pickups and dropoffs alike, in the
   * planner's order, whoever's they are: { q, kind, label, name, of, done }.
   * `q` is the line as pickupKey and dropKey make one (the pickups' is
   * exactly pickupKey, so a pickup the server marked visited — `done`, the
   * panel's visitedNow() — is told by the same key); `label` is P1, P2, ...
   * and D1, D2, ... by kind in the APP'S order, which is how the fastest
   * order is said ("P1 P2 D3 D1 D2"). `of` is the order a pickup's card names
   * (server.js ownPickups), absent where none does. DRAWING AND ADVICE ONLY:
   * none of these is posted, `found`, a figure's stop, the GPS drop's door or
   * an order's end.
   *
   * `passed` (the gap of AUDITS' fastest-order entry: "dropoffs passed are
   * not taken off the order"): the DROPOFFS behind the car, by this same key
   * (dropKey), `done` like a visited pickup, so the fastest order and its
   * "saves N min" run from the car through the stops still ahead only. Only
   * on positive evidence, which the caller gathers: the server's word
   * (heldEndState's `dropsPassed` — an order put down at its own door by the
   * GPS or by the app's completion screen, or a Drop's watch finished at its
   * door) and a GPS STOP at the door on the page (doorStopStep), never a car
   * that drove past (dropPassStep's drawing guess). A dropoff the app's own
   * planner no longer lists from its top is already gone from the list the
   * hold keeps (Assemble.mergePlanner's top trim), so it needs no word here. */
  function plannerDoors(stops, done, passed) {
    var seen = {}, n = { pickup: 0, dropoff: 0 };
    var visited = Array.isArray(done) ? done : [];
    var behind = Array.isArray(passed) ? passed : [];
    var out = [];
    (Array.isArray(stops) ? stops : []).forEach(function (s) {
      if (!s || (s.kind !== 'pickup' && s.kind !== 'dropoff')) return;
      if (typeof s.street !== 'string' || !/^\d+[A-Za-z]? \S/.test(s.street.trim())) return;
      var q = s.kind === 'pickup' ? pickupKey(s) : dropKey(s);
      // One stop listed twice (one store, "2 orders" read as two headers) is
      // one door to pin and one place to call at.
      if (!q || seen[s.kind + '|' + q]) return;
      seen[s.kind + '|' + q] = true;
      n[s.kind] += 1;
      var d = { q: q, kind: s.kind, label: (s.kind === 'pickup' ? 'P' : 'D') + n[s.kind],
                name: plannerName(s.name) || null,
                done: visited.indexOf(q) !== -1
                  || (s.kind === 'dropoff' && behind.indexOf(q) !== -1) };
      if (s.of) d.of = s.of;
      out.push(d);
    });
    return out;
  }

  /* plannerPickupGap(stops, done): whether the held planner has a pickup
   * still to collect that plannerDoors left out — a street with no house
   * number ("Oak Plaza", or one the read lost the number of), or no street at
   * all — and that `done` (the panel's visitedNow(), by pickupKey) does not
   * say was visited. fastestOrder's rule (a pickup before every dropoff it
   * may be for) only knows the pickups it is handed, so with one of these
   * left out it offered "D2 D1 · saves 14 min" with that food still in the
   * store, measured against an app path that was missing the stop too
   * (checked on invented stops: '12 Elm St' visited, 'Oak Plaza' not, two
   * numbered dropoffs). plannerRun asks this and says no order while it is
   * true: the doors are still drawn, only the order and its "saves" go. A
   * numberless pickup already visited is no gap — its food is in the car. */
  function plannerPickupGap(stops, done) {
    var visited = Array.isArray(done) ? done : [];
    return (Array.isArray(stops) ? stops : []).some(function (s) {
      if (!s || s.kind !== 'pickup') return false;
      var q = pickupKey(s);
      if (q && visited.indexOf(q) !== -1) return false;
      // A door plannerDoors keeps: in `ahead`, so the every-stop-at-its-door
      // guard already refuses the order while it is unplaced.
      return !(q && typeof s.street === 'string' && /^\d+[A-Za-z]? \S/.test(s.street.trim()));
    });
  }

  /* The fastest order to call at `stops` from the car, under the one rule a
   * delivery cannot break: a pickup before every dropoff it may be for.
   *
   *   - A dropoff whose order is known (`of`) waits for the pickups of that
   *     order AND for every pickup whose order is not known — the unknown one
   *     may be its.
   *   - A dropoff whose order is not known (most of them: the planner does
   *     not say whose a stop is) waits for EVERY pickup not yet done. That is
   *     conservative on purpose: it can only cost the advice a faster order
   *     that is legal, never offer one that delivers food not yet collected.
   *
   * `cost` is a square matrix, row and column 0 the car and i + 1 the stop
   * `stops[i]`: the router's drive seconds (OSRM's table) or, the router
   * down, straight-line metres (crowMatrix) — never minutes made of miles
   * (Settled: no pace). The route is open: it ends at its last stop. Up to
   * FASTEST_EXACT_MAX stops every order is tried (8! is 40,320 paths, a few
   * milliseconds, and the rule cuts most of them early); past that, the
   * nearest legal stop each time, then 2-opt (a stretch reversed wherever
   * that is shorter and still legal) until nothing improves. Returns
   * { order, cost, appCost } — `order` the stops' indexes, `appCost` the
   * planner's own order from the car — or null for no stops or a matrix
   * with a hole in it (OSRM's null for a point it could not reach). */
  var FASTEST_EXACT_MAX = 8;

  function fastestOrder(stops, cost) {
    var n = Array.isArray(stops) ? stops.length : 0;
    if (!n || !Array.isArray(cost) || cost.length !== n + 1) return null;
    for (var r = 0; r <= n; r++) {
      if (!Array.isArray(cost[r]) || cost[r].length !== n + 1) return null;
      for (var c = 0; c <= n; c++) {
        if (typeof cost[r][c] !== 'number' || !isFinite(cost[r][c]) || cost[r][c] < 0) return null;
      }
    }
    // needs[i]: the stops that must come before stop i.
    var needs = stops.map(function (s, i) {
      if (!s || s.kind !== 'dropoff') return [];
      var out = [];
      stops.forEach(function (p, j) {
        if (j === i || !p || p.kind !== 'pickup') return;
        if (s.of && p.of && p.of !== s.of) return;
        out.push(j);
      });
      return out;
    });
    var legal = function (order) {
      var at = [];
      order.forEach(function (s, k) { at[s] = k; });
      return order.every(function (s) {
        return needs[s].every(function (j) { return at[j] < at[s]; });
      });
    };
    var pathCost = function (order) {
      var t = 0, from = 0;
      order.forEach(function (s) { t += cost[from][s + 1]; from = s + 1; });
      return t;
    };
    var app = stops.map(function (s, i) { return i; });
    var best = null, bestCost = Infinity;
    if (n <= FASTEST_EXACT_MAX) {
      var used = [], path = [];
      var walk = function (from, sofar) {
        if (sofar >= bestCost) return;
        if (path.length === n) { best = path.slice(); bestCost = sofar; return; }
        for (var i = 0; i < n; i++) {
          if (used[i]) continue;
          if (!needs[i].every(function (j) { return used[j]; })) continue;
          used[i] = true;
          path.push(i);
          walk(i + 1, sofar + cost[from][i + 1]);
          path.pop();
          used[i] = false;
        }
      };
      walk(0, 0);
    } else {
      // The nearest legal stop each time...
      var left = app.slice(), from = 0, done = [];
      best = [];
      while (left.length) {
        var pick = -1;
        for (var k = 0; k < left.length; k++) {
          var s = left[k];
          if (!needs[s].every(function (j) { return done[j]; })) continue;
          if (pick === -1 || cost[from][s + 1] < cost[from][left[pick] + 1]) pick = k;
        }
        var chosen = left.splice(pick, 1)[0];
        best.push(chosen);
        done[chosen] = true;
        from = chosen + 1;
      }
      bestCost = pathCost(best);
      // ...then 2-opt, a stretch reversed while that is shorter and legal.
      var better = true;
      while (better) {
        better = false;
        for (var a = 0; a < n - 1 && !better; a++) {
          for (var b = a + 1; b < n && !better; b++) {
            var trial = best.slice(0, a).concat(best.slice(a, b + 1).reverse(), best.slice(b + 1));
            var tc = pathCost(trial);
            if (tc < bestCost - 1e-9 && legal(trial)) { best = trial; bestCost = tc; better = true; }
          }
        }
      }
    }
    if (!best) return null;
    return { order: best, cost: bestCost, appCost: pathCost(app) };
  }

  // Straight-line metres between every two points, for fastestOrder with the
  // router down: an order by distance, said in miles, never in minutes.
  function crowMatrix(points) {
    return points.map(function (a) {
      return points.map(function (b) { return crowMiles(a, b) * METRES_PER_MILE; });
    });
  }

  /* Below these the app's order is called fastest: a minute of the router's
     free-flow time, or a tenth of a mile in a straight line, is inside what
     either can tell apart (the road's lights, a pin's ±25 m). Chosen, not
     measured. */
  var ORDER_SAME_S = 60;
  var ORDER_SAME_M = 0.1 * 1609.344;

  /* The words for it, after the map's caption: "fastest order: P1 P2 D3 D1
     D2 · saves 6 min vs the app's", or "app's order is already fastest".
     `by` is 'road' for the router's drive seconds — OSRM's own duration, the
     same free-flow figure the on-time hint stands on (server.js, the owner's
     decision of 20 Oct), not a pace — or 'line' for straight-line metres,
     said in miles and as straight-line: "shortest order (straight line): ...
     · 1.2 mi less than the app's". `stops` are plannerDoors' left ahead, in
     the app's order. Null with nothing to say. */
  function orderWords(stops, res, by) {
    if (!res || !Array.isArray(stops) || !stops.length) return null;
    var road = by === 'road';
    var saves = res.appCost - res.cost;
    var same = res.order.every(function (s, i) { return s === i; });
    if (same || saves < (road ? ORDER_SAME_S : ORDER_SAME_M)) {
      return road ? 'app\'s order is already fastest'
        : 'app\'s order is already shortest (straight line)';
    }
    var labels = res.order.map(function (s) { return stops[s].label; }).join(' ');
    return road
      ? 'fastest order: ' + labels + ' · saves ' + Math.round(saves / 60) + ' min vs the app\'s'
      : 'shortest order (straight line): ' + labels + ' · '
        + (saves / METRES_PER_MILE).toFixed(1) + ' mi less than the app\'s';
  }

  /* A cache key for one set of stops from one car: each point to five
     decimals (about a metre), the car's to three (about 100 m) — a car that
     has moved less than that is asked nothing again. Map view keeps the
     answer under it, so the NucBox is asked once per stop set per move, not
     once per walk. */
  function orderKey(car, pts) {
    var f = function (p, d) { return Number(p.lat).toFixed(d) + ',' + Number(p.lon).toFixed(d); };
    return (car ? f(car, 3) : '-') + '>' + pts.map(function (p) { return f(p, 5); }).join(';');
  }

  /* The caption with the runs' words after it: "<said> · route to corner",
     each note once, `said` alone with none. captionChip reads the sentence
     through them (routeTail).

     ...and where the caption IS the refusal of the end the run was routed
     to its general area (`about`, that end's place as the caption names it
     — live.html's shortPlace), the area's words go INTO the refusal in
     place of the disc's figures: "no pin for X — 2 fit its card and
     disagree · ≈ routed, 2 within 0.3 mi" (" · ≈ routed to area" for one
     answer). Measured by rpi/test_layout.py: the refusal, its disc's tail
     and the rung's words after them ran past two rows at 800x480 and its
     chip past three on the 3.5" hat. The disc's figures are the tail a clamp
     may eat anyway; the refusal's reason stays, and its chip says "≈"
     (LINE_CHIPS). An area note about another place stays a note. */
  /* ...`about` may also be a list of [place, note, area] (the owner's
     DoorDash snap of 24 Oct: the caption was the offer's own PICKUP's
     refusal), each end routed to an area with ITS note: the refusal of
     `place` takes the words of `note` and no other, so one end's area is
     never said in another's refusal — said off `area` where it is given
     (areaNote's count, which a pickup's note leaves out). The pickup's word and a trip's "trip:"
     go, as the refusal names the place: "≈ routed, 10+ within 0.4 mi",
     "≈ routed to street area". The disc's tail goes as above — and a cut
     list's ("· the NucBox lists 10 at most"): the refusal's reason stays. */
  function areaMerged(n) {
    var m = /^(?:trip: )?\u2248 (?:route to |pickup )((?:street )?area)(, .*)?$/.exec(n);
    return m ? ' · \u2248 routed' + (m[2] || ' to ' + m[1]) : null;
  }

  function routeSaid(said, notes, about) {
    var s = String(said || ''), seen = [];
    var pairs = Array.isArray(about) ? about.filter(function (p) { return p && p[0] && p[1]; })
      : about ? [[about, null]] : [];
    (notes || []).forEach(function (n) {
      if (!n || seen.indexOf(n) !== -1) return;
      for (var i = 0; i < pairs.length; i++) {
        var lead = 'no pin for ' + pairs[i][0] + ' — ';
        var mine = pairs[i][1] === null
          ? n.indexOf('\u2248 route to ') === 0 : n === pairs[i][1];
        var words = !mine ? null : pairs[i][2] ? areaMerged(areaNote(pairs[i][2])) : areaMerged(n);
        if (words && s.indexOf(lead) === 0 && s.indexOf(' · \u2248 routed') === -1) {
          s = lead + s.slice(lead.length).split(' · ')[0] + words;
          return;
        }
      }
      // A pickup's area is said in its own refusal or not at all (areaNote).
      if (/^(?:trip: )?\u2248 pickup area$/.test(n)) return;
      // ...and DoorDash's guessed end (ROUTE_NOTES.guess) is not said after a
      // refusal already carrying an area's words: with both the caption ran
      // past two rows at 800x480 (rpi/test_layout.py), and the faded "≈" and
      // the dashed run on the map say it.
      if (n.replace(/^trip: /, '') === ROUTE_NOTES.guess && s.indexOf(' · \u2248 routed') !== -1) return;
      seen.push(n);
    });
    return seen.length ? s + ' · ' + seen.join(' · ') : s;
  }

  // The notes routeSaid put after a sentence, as one tail; captionChip
  // chips the sentence before them and keeps them after the chip.
  var ROUTE_TAIL = /((?: · (?:trip: )?(?:route to (?:street, not door|corner|pickup only)|≈ from DoorDash's map|≈ label not placed: none ~[\d.]+ mi from store|≈ route to (?:street )?area(?:, \d+\+? within [\d.]+ mi|, by card's [\d.]+ mi)?|route skips \d+ dropoffs?, not found))+)$/;
  function routeTail(text) {
    var m = ROUTE_TAIL.exec(String(text || ''));
    return m ? { said: text.slice(0, m.index), tail: m[1] } : { said: text, tail: '' };
  }

  // A bracket that opens with a house number, closed or cut off by the
  // card's edge ("Culver's (1275 Hwy" is how the reader often leaves it):
  // Uber's "<Store> (<n> <street>)", the store's door. searchPlan's and
  // bracketStore's, one rule.
  var BRACKET_DOOR = /\(\s*(\d+[A-Za-z]?\s+[^()]*?)\s*\)?\s*$/;
  function bracketDoor(s) {
    var br = BRACKET_DOOR.exec(s);
    return br && /[A-Za-z]{3}/.test(br[1]) ? br : null;
  }

  /* --- an Uber store's name beside its bracketed door ----------------------
   *
   * Uber's delivery card prints the pickup as ONE line, "<Store> (<n>
   * <street>)" — the owner's Uber offers of 2 Nov, one restaurant's "<Store>
   * (<n> <A> <B> Pkwy)" on card after card — where DoorDash prints the store
   * and its door apart (the parser's `pickup` and `pickupLine`). The parsers
   * keep Uber's whole line as `pickup` (tests/fixtures/cases.json, "Uber's
   * bracketed store keeps its door in `pickup`... and has no pickupLine"),
   * and searchPlan already asks the bracket as the door. But the rule for a
   * store's door that finds no pin (storeTail, server.js pickupTail: the
   * door by the street's one full name, else the store by its NAME along
   * that street) wanted the store's name handed beside the door, and an Uber
   * card had none to hand: its pickup's door, not found, was never asked
   * the store's way, where DoorDash's same door would have been.
   *
   * So this is the name: the text before the bracket searchPlan reads as the
   * door (searchText's leading noise off first, as searchPlan's), or null
   * when the place is no "<Store> (<n> <street>)" — a bare door, a name with
   * no bracket, a bracket with no house number ("Kroger (Merlah Square)",
   * DoorDash's "Wasabi (2 orders)") — or the name before it holds no word of
   * three letters. Handed as `store` by the callers that know the place is
   * the card's PICKUP (live.html's pickupStore, server.js pickupAsks and the
   * card's early search); never for a dropoff, which has no store, even a
   * dropoff printed in the same shape. The name, the door and the stored
   * text are untouched: this is what is asked, not what is kept. */
  // (DoorDash's count in brackets, "Wasabi (2 orders)", is a number and a
  // word too, and no door: the parsers take it off the pickup, and it is
  // refused here all the same, so a count is never a store's door.)
  var BRACKET_COUNT = /^\d+\s+(?:orders?|items?|units?|stops?)\b/i;
  function bracketStore(place) {
    var s = searchText(place);
    var br = s ? bracketDoor(s) : null;
    if (br && BRACKET_COUNT.test(br[1])) br = null;
    var name = br ? s.slice(0, br.index).replace(/[\s,.\-–—]+$/, '').trim() : '';
    return /[A-Za-z]{3}/.test(name) ? name : null;
  }

  function searchPlan(place) {
    var s = searchText(place);
    if (!s) return null;
    // A bracket that opens with a house number (BRACKET_DOOR).
    var br = bracketDoor(s);
    if (br) {
      return streetPlan(br[1].replace(/[\s,.]+$/, ''));
    }
    var comma = s.indexOf(',');
    if (comma > 0 && s.slice(0, comma).indexOf('(') < 0) {
      var street = s.slice(0, comma).trim();
      if (/&/.test(street)) {
        var two = street.split('&').map(function (x) { return x.trim(); });
        return two.length === 2 && two[0] && two[1]
          ? { kind: 'cross', a: two[0], b: two[1] } : { kind: 'cross', a: null, b: null };
      }
      return streetPlan(street);
    }
    // A door with its town line lost (19 Oct: a planner pickup read
    // "840 <Name> W. <Name> Parkway" alone): a house number, a name, and a
    // street type last (a quadrant after it or none) is a street, asked
    // door-level inside the disc like any other — the disc bounds it where
    // the town would have. A merchant's name that opens with a number
    // ("1000 Degrees Pizza") ends in no street type and stays a name.
    if (bareDoor(s)) return streetPlan(s.replace(/[\s,.]+$/, ''));
    return { kind: 'name', q: storeName(s.replace(/\s*\([^()]*\)?\s*$/, '').trim() || s) };
  }

  /* A merchant's name as OSM would hold it, for the NucBox's search: less the
   * store's own number, which no map carries. A card can print the merchant's
   * label for one branch rather than its name — "Papa John's Store 3317" in
   * the parser's corpus (tests/fixtures/cases.json), "Papa John's Store 181
   * 4" with the number read in pieces, "AtHome - 0020-Tellmoor" — and asked
   * for the whole of that, the name OSM holds ("Papa John's", "At Home") is
   * not what was asked. The tail goes: " Store" and its number (in pieces or
   * not, "#" or not), or " - " and a number with a town after it or none.
   *
   * ...and, only in a name that had such a tail, a capitalised two-letter
   * word the label ran into the next ("AtHome") is split, as the shop's own
   * sign writes it ("At Home"). Never "Mc": McDonald's is one word. Only
   * with the tail, and only two letters, so a brand that writes itself as one
   * word ("PetSmart", "QuikTrip") is never split, tail or not.
   *
   * The NucBox's search only (searchPlan's merchant name, which the disc
   * chooses among: one branch inside it is pinned, several are refused). NOT
   * searchText, which the public geocoder is asked by: that asks one answer a
   * place with no disc to choose by, and handed "Papa John's" it pins
   * whichever branch it ranks first — the wrong restaurant at the confidence
   * of the right one — where the whole label is asked as it reads. And
   * never the stored text: the place keeps its label as read, in the journal,
   * on the hold and in the caption. */
  function storeName(name) {
    var s = String(name == null ? '' : name).replace(/\s+/g, ' ').trim();
    var tail = /\s+(?:-\s*#?\d+(?:\s*-\s*[A-Za-z][A-Za-z .']*)?|store\s*#?\s*\d+(?:\s+\d+)*)$/i
      .exec(s);
    if (!tail || !tail.index) return s;
    return s.slice(0, tail.index).replace(/^(?!Mc)([A-Z][a-z])(?=[A-Z][a-z])/, '$1 ');
  }

  /* Whether a text with no comma is "<n> <name> <type>[ <quadrant>]". */
  function bareDoor(s) {
    var w = String(s).replace(/[\s,.]+$/, '').split(' ');
    if (!/^\d+[A-Za-z]?$/.test(w[0])) return false;
    if (QUADRANTS.indexOf(w[w.length - 1].toLowerCase().replace(/\.$/, '')) >= 0) w.pop();
    return w.length >= 3 && /[A-Za-z]{2}/.test(w[1]) && !!streetType(w[w.length - 1]);
  }

  /* The reader's misreads of a street's TYPE word, put back before it is
     asked: "790 <Name> Bivd NW" on the owner's 22 Oct Early look card (l read
     as i), and the NucBox found no door, "not inside the card's reach". The
     same slips streets.js names for its index ("Tri" for Trl, "Bivd" for
     Blvd, "PI" for Pl) and "Or" for Dr. None of them is a street type, so
     only the word in the type's place is touched — the last, or the last
     before a quadrant — after a name of two letters or more; a name that is
     the word itself ("Or Rd") has a type after it and is not touched. */
  // ...and "Lr" for Ln (the owner's batch of 23 Oct, "1301 <Name> Lr").
  // ...and "Phy" for Pkwy (the owner's Uber offers of 2 Nov: one store's
  // "<Store> (<n> <A> <B> Pkwy)" came back across the night's frames as
  // "... <B> | Phy)", the parser keeping "<B> Phy" — "kw" read as one "h",
  // by the look of it). One store's frames, so one slip, and safe for the
  // same reason as the rest: no street type, and no word a card prints in
  // the type's place, is "Phy".
  var TYPE_SLIPS = { bivd: 'Blvd', b1vd: 'Blvd', tri: 'Trl', pi: 'Pl', or: 'Dr', lr: 'Ln',
                     phy: 'Pkwy' };
  /* ...and a STRAY MARK the reader made between the name and its type word,
     left out: the same store's door read "<n> <A> <B> l Pkwy" on those
     frames, the gap before "Pkwy" read as a lowercase l (the parser drops a
     "|" itself; an "l" is a letter and stays). Asked as read, every question
     is about a street called "<B> l Pkwy", which neither the NucBox's search
     nor the street index holds: the door found nowhere, and the store's
     street not found by its tail (tailAsked), so never pinned by its name.
     Only a lone "l" or "|", only right before a type word (or its slip), and
     only after a name word of two letters with the house number in front:
     no street's name holds a lone lowercase l, and a capital initial ("<A> W
     <B> Pkwy") is a name's and stays. */
  var STRAY_MARK = /^[l|]$/;
  function typeSlip(street) {
    var w = String(street).split(' ');
    var at = w.length - 1;
    if (at > 1 && QUADRANTS.indexOf(w[at].toLowerCase().replace(/\.$/, '')) >= 0) at--;
    var typeWord = w[at].toLowerCase().replace(/\.$/, '');
    // (Own keys only: a word such as "constructor" is no slip.)
    var fix = Object.prototype.hasOwnProperty.call(TYPE_SLIPS, typeWord) ? TYPE_SLIPS[typeWord] : null;
    if (at >= 3 && STRAY_MARK.test(w[at - 1]) && /[A-Za-z]{2}/.test(w[at - 2])
        && (streetType(typeWord) || fix)) {
      w.splice(at - 1, 1);
      at--;
    }
    if (at < 2 || !/[A-Za-z]{2}/.test(w[at - 1]) || !fix) return w.join(' ');
    w[at] = fix;
    return w.join(' ');
  }

  // A street, and its house number when it opens with one ("1985", "12A"),
  // its type word's misread put back (typeSlip).
  function streetPlan(street) {
    street = typeSlip(street);
    var no = /^(\d+[A-Za-z]?)\b/.exec(street);
    return { kind: 'street', street: street, door: !!no, house: no ? no[1] : null };
  }

  /* Whether an answer is the door asked for, not just its street. Nominatim
     writes a house number as its own part of display_name, first for a bare
     address ("1985, Vosk Parkway, Tellmoor, ..." — the real install's three
     answers for 1985 Vosk Parkway) and second after a named place
     ("McDonald's, 1155, Ruswold Street Northeast, ..."); a street answered
     for a door it does not hold has no number there ("Kestrel Drive,
     Harrowen, ..."). Only those first two parts are read: the postcode is a
     bare number too, and always after the town and county. */
  function hasDoor(hit, house) {
    var parts = String(hit.name || '').toLowerCase().split(/\s*,\s*/).slice(0, 2);
    return parts.indexOf(String(house).toLowerCase()) >= 0;
  }

  /* The disc a place is searched in: the card's fix, and the card's own
   * distance plus SLACK_MI — the same edge cardRefuses holds a pin to, so a
   * pin chosen here is never then refused there. (A disc round a ROUGH fix
   * is wider, and cardRefuses refuses nothing on one: no fix, no accusation —
   * so that still holds; see discFix below.) A card with a fix and no
   * yardstick is searched in the sixty-mile radius the public path's box
   * stands for (`card` null says so), and a card with no fix in nothing:
   * the NucBox holds Georgia, and a candidate is used only if it is alone or
   * every one agrees. */
  /* ...AND AN ADD-ON'S DISC IS ITS TRIP'S, GROWN BY WHAT IT ADDS. `base` is
   * the disc of the order the add-on was taken onto (server.js, heldDisc: the
   * order taken before it on the same trip, itself grown if it was an add-on
   * too). The owner's 26 Oct shift: order #5, an Uber add-on of "+0.4 mi",
   * went to the same door as #4, the order it joined, and its door search
   * was a disc of 0.4 mi and the slack round where the add-on came up — the
   * increment treated as the whole trip — so the door was outside it and
   * never pinned. The trip as it stood was `base.card` miles from `base`'s
   * centre, and the add-on makes it that and its own miles: every stop of the
   * joined trip, the add-on's door and pickup included, lies on a route no
   * longer than the two together from where the base order was offered, so
   * within that distance as the crow flies (the triangle inequality, as for
   * a rough centre below). So: base's centre, base's miles plus the add-on's
   * own, `addOn` said on it. A base that is no yardstick (`card` null) gives
   * its sixty-mile disc unchanged; an add-on with no base, or no figure of its
   * own, is searched as a card with no yardstick (below, `card` null) — wide,
   * and a candidate still used only alone or when every one agrees. */
  function discFor(card, base) {
    if (card && card.addon === true && base && base.at) {
      var inc = card && typeof card.miles === 'number' && isFinite(card.miles)
        && card.miles > 0 && vouches(card) && !card.doubt ? card.miles : null;
      if (inc !== null && base.card !== null && typeof base.card === 'number') {
        var grown = { at: base.at, miles: base.miles + inc, card: base.card + inc,
                      corrected: !!base.corrected || !!card.milesCorrected, addOn: true };
        if (base.rough !== undefined) grown.rough = base.rough;
        return grown;
      }
      if (base.card === null) return Object.assign({}, base, { addOn: true });
    }
    var fix = discFix(card);
    if (!fix) return null;
    var yard = cardYardstick(card);
    var d = yard.miles
      ? { at: fix.at, miles: yard.miles + SLACK_MI + fix.widen, card: yard.miles,
          corrected: yard.corrected }
      : { at: fix.at, miles: BOX_MILES + fix.widen, card: null, corrected: false };
    // Said on the disc, so a reader can tell a disc grown round a rough
    // centre from one round a fix the gate passed. Absent on the latter, so
    // every disc built before this reads the same.
    if (fix.rough !== undefined) d.rough = fix.rough;
    if (yard.miles) {
      var also = afterParts(card, yard.miles);
      if (also.length) d.also = also;
    }
    return d;
  }

  /* ...AND A CARD TAKEN WITH ANOTHER ORDER IN THE CAR IS SEARCHED FROM THAT
   * ORDER'S END TOO. The owner's 29 Oct shift, order #6: taken while #5 was
   * held — not an Uber add-on, no Early look badge — its card printed 4.3 mi,
   * and that was #5's door to #6's restaurant to #6's door (1.8 + 2.7 road
   * mi), not a trip from the car: the restaurant was 4.19 mi crow from the
   * card's fix and the door 5.32 mi, outside the 4.8 mi disc, and the door was
   * refused "not inside the card's reach" for the whole delivery. Nothing on
   * the card says which of the two places its miles start from, so the disc
   * is BOTH: the fix's, as always, and round each order in the car's end
   * (`card.after`, endAnchor's, kept on the hold at the Took by server.js),
   * the card's miles and SLACK_MI plus how far that end may be from the
   * point kept for it (`widen`: 0 for a door pin, the stretch's length for a
   * street's, an area's spread) — the triangle inequality again. An end with
   * neither pin nor area gives no point: the held card's own disc centre
   * would widen the reach by that whole disc (9.9 mi and the card's 4.8 round
   * a 9.4 mi card's fix), which holds nearly any door either order could
   * name and so undoes the map's tie-break between them (rpi/test_server.py,
   * "a tie is broken only by the card whose reach holds the door"). The
   * server reads the end again once it is pinned (refreshAfter). `also` on
   * the disc is that list, [{at, miles, from}]; inDisc and discBox read every
   * part, and nothing reads `also` for a figure. An add-on keeps its own rule
   * (`base` above). */
  var AFTER_MAX = 3;
  function afterParts(card, miles) {
    var list = card && Array.isArray(card.after) ? card.after.slice(0, AFTER_MAX) : [];
    if (!(typeof miles === 'number' && isFinite(miles) && miles > 0)) return [];
    return list.filter(function (a) {
      return a && typeof a.lat === 'number' && typeof a.lon === 'number'
        && isFinite(a.lat) && isFinite(a.lon)
        && typeof a.widen === 'number' && isFinite(a.widen) && a.widen >= 0;
    }).map(function (a) {
      var part = { at: { lat: a.lat, lon: a.lon }, miles: miles + SLACK_MI + a.widen };
      if (a.from) part.from = a.from;
      return part;
    });
  }

  /* Where an order in the car ends, as a point and how far its end may be
     from it, for afterParts: { lat, lon, widen, from }, or null. `end` is
     { pin, area } of that order — its pin (a street's carries its length,
     `metres`), else the general area kept beside a refusal; neither, null
     (see above: no disc centre). */
  function endAnchor(end) {
    if (!end) return null;
    var ok = function (p) {
      return p && typeof p.lat === 'number' && typeof p.lon === 'number'
        && isFinite(p.lat) && isFinite(p.lon);
    };
    var r2 = function (v) { return Math.round(v * 100) / 100; };
    if (ok(end.pin)) {
      var m = typeof end.pin.metres === 'number' && isFinite(end.pin.metres) && end.pin.metres > 0
        ? end.pin.metres / METRES_PER_MILE : 0;
      return { lat: end.pin.lat, lon: end.pin.lon, widen: r2(m), from: 'pin' };
    }
    if (ok(end.area)) {
      var s = typeof end.area.miles === 'number' && isFinite(end.area.miles) && end.area.miles > 0
        ? end.area.miles : 0;
      return { lat: end.area.lat, lon: end.area.lon, widen: r2(s), from: 'area' };
    }
    return null;
  }

  // Every circle of a disc: its own, then `also`'s.
  function discParts(disc) {
    return [{ at: disc.at, miles: disc.miles }].concat(Array.isArray(disc.also) ? disc.also : []);
  }

  // Whether a point lies in the disc: in any of its parts.
  function inDisc(disc, p) {
    return discParts(disc).some(function (c) { return crowMiles(c.at, p) <= c.miles; });
  }

  /* --- a rough fix as a disc's centre, and as nothing else ------------------
   *
   * THE FAULT (the owner's 17 Oct afternoon shift). An Uber order was taken
   * downtown and its Trip Planner filed the door, and /api/status said
   * `endPinned: false, endWhy: 'no card fix'` for the whole delivery: the
   * server never searched the held end, so GPS arrival never armed. The held
   * card's stamp was mode 3, 0.2 s old, gpsErr 73 m — refused by
   * rpi/gps.py's usable() as `rough`, err over FIX_ERR_MAX (50 m). The
   * receiver ran 69-73 m on cards downtown for a while and 36 m a minute
   * later. And the disc that fix was to anchor was the card's 10.3 miles
   * plus SLACK_MI: 10.8 miles, against which 73 m is 0.045 mi.
   *
   * WHY A DISC MAY USE WHAT A POSITION MAY NOT. The gate answers "may this be
   * shown or compared as where the car IS", and a rough fix may not: a dot,
   * an accusation (cardRefuses), a detour's start, are all claims about one
   * point, and 73 m is a different street. A disc claims only that the place
   * lies within R of the centre — and a centre off by e is honoured by
   * growing R by e: every point within R of the true centre is within R + e
   * of the measured one (the triangle inequality, nothing measured). So the
   * disc stays sound on a rough centre, it is merely a little larger, and
   * pickInDisc's "alone, or every one agrees" is asked over a little more.
   *
   * THE MARGIN: twice the error, ROUGH_WIDEN_K. gpsd's eph is a model whose
   * certainty its own documentation calls unknown, and it cannot see
   * multipath — which is what a downtown error of 70 m is. Doubling it is
   * CHOSEN, not measured, and cheap: at the cap it is 400 m, a quarter of a
   * mile on a disc of miles. A fix the gate passed is not widened at all
   * (`widen` 0): its error (50 m at most) is inside the SLACK_MI the disc
   * already carries, as it always has been.
   *
   * THE CAP: ROUGH_DISC_MAX_M, 200 m — CHOSEN, NOT MEASURED. No journal or
   * fixture in this repository carries a gpsErr from a real shift, so there
   * is nothing to fit it to. What it rests on: the design study's mode-3
   * stream at HDOP 6.8 read 129.2 m (gps.py, FIX_ERR_MAX), so a working but
   * badly placed receiver lands inside it; on gpsd's NMEA path (eph = HDOP x
   * 19 m) 200 m is HDOP 10.5, past which the usual DOP ratings stop calling
   * a fix moderate. Over it the receiver's estimate is itself the thing in
   * doubt, and a disc widened by a number nobody trusts is not a disc — so
   * none, as before.
   *
   * WHAT ELSE MUST HOLD, because usable() stops at its FIRST refusal and
   * `rough` is said before `stale` is asked (quality before age, there):
   *   - `gpsWhy` exactly 'rough'. Frozen is judged before rough (usable()),
   *     so a rough word promises the lat/lon was not stuck; unrated, nomode,
   *     frozen, stale and a fix nobody judged are no disc, as always.
   *   - gpsMode 2 or 3: implied by `rough` (nomode is asked first), asked
   *     again here because it is the line's own figure and costs nothing.
   *   - fresh: gpsAge a number, 0 to GPS_STALE_AFTER_S. The one check usable()
   *     never reached; the figure is gps.py's STALE_AFTER, copied and held to
   *     it by rpi/test_lint.py rather than judged a second way.
   *   - gpsErr a number, under the cap; lat and lon finite.
   *
   * WHAT DOES NOT CHANGE. cardFix still refuses a rough fix, so the panel's
   * detour start, cardRefuses' accusation, againstCard and fixLine — "ROUGH
   * FIX · on this card ±69 m" — say exactly what they said: the fix is still
   * too rough for what it says about where the CAR was. Only the disc reads
   * it, through here. */
  var ROUGH_DISC_MAX_M = 200;
  var ROUGH_WIDEN_K = 2;
  var GPS_STALE_AFTER_S = 20.0;

  /* The disc's centre for this card and how much to widen the disc by, in
     miles, or null for no disc. { at, widen } for a fix the gate passed
     (widen 0); { at, widen, rough: err } for a rough one this allows. */
  function discFix(card) {
    var fix = cardFix(card);
    if (fix.at) return { at: fix.at, widen: 0 };
    if (!roughCentre(card)) return null;
    return { at: { lat: card.lat, lon: card.lon },
             widen: ROUGH_WIDEN_K * card.gpsErr / METRES_PER_MILE, rough: card.gpsErr };
  }

  // The named check: a card fix refused ONLY as rough, fit to centre a disc.
  function roughCentre(o) {
    return !!o && o.gpsOk !== true && o.gpsWhy === 'rough'
      && typeof o.lat === 'number' && typeof o.lon === 'number'
      && isFinite(o.lat) && isFinite(o.lon)
      && typeof o.gpsMode === 'number' && o.gpsMode >= 2
      && typeof o.gpsAge === 'number' && o.gpsAge >= 0 && o.gpsAge <= GPS_STALE_AFTER_S
      && typeof o.gpsErr === 'number' && isFinite(o.gpsErr)
      && o.gpsErr <= ROUGH_DISC_MAX_M;
  }

  /* Nominatim's viewbox round a disc, widened outward to the next hundredth
     of a degree. Widened, never narrowed, so the box still holds the whole
     disc; rounded, so two cards a few hundred feet apart ask the NucBox one
     question and the server's small cache answers the second. */
  function discBox(disc) {
    if (!disc) return null;
    // ...round every part of it (`also`), so the box holds the union.
    var w = Infinity, n = -Infinity, e = -Infinity, s = Infinity;
    discParts(disc).forEach(function (c) {
      var dLat = c.miles / 69.0;
      var dLon = c.miles / (69.0 * Math.max(0.2, Math.cos(
        (Math.abs(c.at.lat) + dLat) * Math.PI / 180)));
      w = Math.min(w, c.at.lon - dLon); e = Math.max(e, c.at.lon + dLon);
      n = Math.max(n, c.at.lat + dLat); s = Math.min(s, c.at.lat - dLat);
    });
    function out(v, up) { return (up ? Math.ceil(v * 100) : Math.floor(v * 100)) / 100; }
    return [out(w, false).toFixed(2), out(n, true).toFixed(2),
            out(e, true).toFixed(2), out(s, false).toFixed(2)]
      .join(',');
  }

  /* When candidates are the same place. A door or a branch is one point, and
     a building and its node can both come back, a few yards apart: a fifth of
     a mile. A street with no number is answered as its pieces — Gloamwood
     Parkway came back twice, both in Hollowmere — and its pin stands for the
     street, not a door: a mile. Both are chosen, not measured; the real
     install's two Gloamwood answers were not recorded with their spacing. */
  var AGREE_MI = 0.2;
  var STREET_AGREE_MI = 1.0;

  function agreeing(list, within) {
    for (var i = 0; i < list.length; i++) {
      for (var j = i + 1; j < list.length; j++) {
        if (crowMiles(list[i], list[j]) > within) return false;
      }
    }
    return true;
  }

  /* --- the general area, for routing and trip planning only ------------------
   *
   * THE OWNER'S DECISION OF 24 OCT 2026: "It is better for the map to route
   * even if it is not exact as long as it gets the general area right for
   * the use case of trip planning." The snap that day: an Uber order held,
   * its card's fix good to ±26 m and its disc 14.9 mi, the Trip Planner's
   * door "<number> <Name> Mill Rd SE, Harrowen". The NucBox answered TWO
   * doors of that number inside the disc a few hundred metres apart — drawn
   * as two orange circles almost touching — and pickInDisc refused them as
   * 'several' (two doors are not one place at AGREE_MI), so nothing was
   * routed, though every answer was in the same few streets.
   *
   * So a door plan's refusal carries an AREA beside it, `area`, when
   * EVERY candidate inside the disc lies within AREA_MI of every other:
   *
   *   'several'  the doors inside the disc (the snap's case);
   *   'nodoor'   the street's own answers inside the disc, the door asked
   *              and not held — the street is where the door is, near
   *              enough to plan a trip by.
   *
   * { lat, lon, name, approx: true, n, miles }: the middle of them
   * (middleOf, as a pin's), how many, and how far apart the two farthest
   * are. Never for 'together', a merchant's name or a place by its name
   * (pickPlace), and never with no disc: a spread is only small against a
   * card's reach. A corner met more than once is cornerArea's, by the same
   * rule (the owner, 29 Oct).
   *
   * ...and (the owner's DoorDash snap of 24 Oct, 19:23: "It is better to
   * route something than nothing at all") two more, for routing still:
   *
   *   'capped'   the list cut at the NucBox's limit, every candidate the cut
   *              list holds inside the disc within AREA_MI: `cut: true` on
   *              the area, said "10+" — the list may have held more, and
   *              the snap's were drawn as one tight cluster in the right
   *              place. The same AREA_MI, not a wider cap: a cut list is
   *              less, not more, to go on, so it earns no looser spread.
   *   'none'     nothing at the door's street as printed or retried: the
   *              STREET asked alone (streetArea, ROUGH_AREA_MI below),
   *              `rough: true`.
   *
   * IT IS NOT A PIN. The refusal stands, `at` stays null and the `why` is
   * the one it was, so every rule that reads `at` — the GPS drop's door
   * level (server.js heldEndPin, pinHeldEnd), the restaurant guard, the
   * page's post (/api/held-end), the figures — reads exactly what it read
   * before. The area is read in two places only: Map view's run, which
   * routes to it and says "≈ route to area" (routeRung, routeLadder), and
   * the server, which keeps it apart from the pin as `endArea` and goes on
   * saying why the GPS drop is not armed.
   *
   * AREA_MI is a mile, CHOSEN, NOT MEASURED, like AGREE_MI: the snap's
   * spacing was seen on a map and not recorded. What it rests on: with two
   * answers the middle is at most half a mile from either, which is
   * ON_WAY_MI, the cut the panel already calls "on your way" — so the
   * route never ends further from the true door than the panel's own
   * tolerance for a stop being along the way. It is STREET_AGREE_MI too,
   * the spread at which a numberless street's pieces are already one pin. */
  var AREA_MI = 1.0;

  // The largest distance between two of `pts`, in miles.
  function spreadOf(pts) {
    var most = 0;
    for (var i = 0; i < pts.length; i++) {
      for (var j = i + 1; j < pts.length; j++) most = Math.max(most, crowMiles(pts[i], pts[j]));
    }
    return most;
  }

  // `res` with its area put on, where the rule above allows one; `pts` the
  // candidates inside the disc.
  function withArea(res, pts, disc, plan, cut) {
    if (!disc || !plan || plan.kind !== 'street' || !plan.door || !pts.length
        || !agreeing(pts, AREA_MI)) return res;
    var mid = middleOf(pts);
    res.area = { lat: mid.lat, lon: mid.lon, name: pts[0].name || '', approx: true,
                 n: pts.length, miles: spreadOf(pts) };
    if (cut) res.area.cut = true;
    return res;
  }

  /* A corner whose streets meet more than once inside the disc ('corners':
     a street that loops, a divided road met twice) where every meeting lies
     within AREA_MI of the others: their middle as the general area, as
     withArea gives a door's (the owner, 29 Oct: an add-on's corner held,
     "it doesnt need to be perfect but close"). Never a pin — `at` stays
     null and the refusal stands — so drawing only (areaEnd, dropPoint). */
  function cornerArea(res, meets, disc) {
    if (!res || res.at || res.why !== 'corners' || !disc || !disc.at) return res;
    var inside = (meets || []).filter(function (m) { return inDisc(disc, m); });
    if (inside.length < 2 || !agreeing(inside, AREA_MI)) return res;
    var mid = middleOf(inside);
    res.area = { lat: mid.lat, lon: mid.lon, name: inside[0].name || '', approx: true,
                 n: inside.length, miles: spreadOf(inside) };
    return res;
  }

  /* --- the street alone, when the door's street found nothing ---------------
   *
   * The owner's DoorDash snap of 24 Oct, 19:23: an offer's pickup "10495
   * <Name> Street, <Town>", and the hat said "NO PIN · 10495…, none found" —
   * the NucBox answered NOTHING for the door, nor for it with the type word
   * left out (streetRetry), and nothing was routed. "It is better to route
   * something than nothing at all."
   *
   * So where a door plan's answer, after every retry, is 'none', the STREET
   * is asked ONCE more, alone: its name as printed less the house number
   * (nameAsked — "<Name> Street"), of the NucBox's street index, `whole`,
   * in the disc's box — the question the server's held end already asks of
   * a court (searchHeldStreet), so the two share its answer. The index
   * matches names its own way (a type word another way, one lost, a letter
   * misread inside the box: streets.js match), which is why it is asked and
   * not the search again: the search just said it holds nothing of that
   * name, and asking it the same street without the number is the same
   * question. No street index, no street asked. The town is never asked.
   *
   * Its answer is a ROUGH area only where ALL of:
   *
   *   1. the index read the name as ONE name (`names` one): two streets the
   *      read could be are none, as nameRetry's rule;
   *   2. no street of that name in the box is too long to have been sent
   *      whole (`lines` null past streets.js WHOLE_LINE_M, 2 km): a long
   *      street is not one area, and which of its pieces is the door's is
   *      the question the card does not answer. Its pieces nearest the disc's
   *      centre were NOT taken: the centre is where the card was read, the
   *      car, not where the door is, so nearest it is a guess about the
   *      driver, not the door;
   *   3. some of its points lie inside the disc, and all the points of the
   *      streets that do lie within ROUGH_AREA_MI of each other.
   *
   * { lat, lon, name, approx: true, rough: true, n, miles }: the point ON
   * the street nearest the middle of its points (so the run ends on the
   * street), how many streets, and the spread. Said "≈ route to street area"
   * — rougher than a door's area, and said so. Not a pin, as above.
   *
   * ROUGH_AREA_MI is 1.5 mi, CHOSEN, NOT MEASURED. What it rests on: one
   * street sent whole is at most WHOLE_LINE_M (1.24 mi) long, so one street
   * always fits; two streets of one name fit only where they are one
   * neighbourhood's, and a run ending up to ~0.75 mi from the door still
   * ends in the right few streets, which is the owner's "generally right". */
  var ROUGH_AREA_MI = 1.5;

  function streetArea(ans, disc) {
    if (!ans || !disc || !Array.isArray(ans.streets) || !Array.isArray(ans.names)
        || ans.names.length !== 1) return null;
    if (ans.streets.some(function (st) { return !st || !Array.isArray(st.lines); })) return null;
    var runs = [], n = 0;
    ans.streets.forEach(function (st) {
      var mine = st.lines.map(function (l) {
        return l.map(function (p) { return { lat: p[0], lon: p[1] }; });
      });
      var inside = mine.some(function (r) {
        return r.some(function (p) { return inDisc(disc, p); });
      });
      if (!inside) return;
      n++;
      runs = runs.concat(mine);
    });
    var pts = [].concat.apply([], runs);
    if (!pts.length || !agreeing(pts, ROUGH_AREA_MI)) return null;
    var on = nearestOn(runs, middleOf(pts));
    if (!on) return null;
    return { lat: on.at.lat, lon: on.at.lon, name: ans.names[0], approx: true, rough: true,
             n: n, miles: spreadOf(pts) };
  }

  /* --- the distance band: the card's own miles, by road ---------------------
   *
   * THE OWNER'S DECISION OF 25 OCT 2026: "Go ahead with the distance band."
   * The disc (discFor) is the one distance rule a search had: a candidate is
   * kept when it is no further from the car, IN A STRAIGHT LINE, than the
   * card's miles and SLACK_MI. That throws out only what is too far. The card
   * says more than that: Uber prints how far the pickup is (`toPickupMiles`)
   * and the trip, DoorDash the whole job, "2 stops (2.5 mi)", car -> store ->
   * customer. A candidate the road puts a mile off the card's figure is not
   * the stop, however well its name matches.
   *
   * So where a door's search ended with several candidates and no pin —
   * 'several', 'capped' (a cut list, with or without its area), or 'none'
   * with its street's pieces in the disc (a street too long to be one area,
   * or a short one: its points every BAND_STEP_M stand in for doors) — the
   * NucBox's router is asked the ROAD miles from the right origin to each
   * candidate (NbxSearch.band; server.js bandHeldEnd for the held end), and
   * the candidates whose road miles sit within bandMiles of the card's are
   * kept. Where those that are kept are one general area (AREA_MI) and some
   * were thrown out, the band's area, `band: true`, said "≈ route to area,
   * by card's 1.2 mi". Nothing thrown out, nothing kept, or what is kept
   * still spread: no band, and what was there before stands (the earlier
   * area, else the refusal).
   *
   * The targets (bandTarget), from the card's printed figures only:
   *
   *   Uber, the pickup     from the card's fix (cardFix: the gate's fix, not a
   *                        disc's rough centre), `toPickupMiles`.
   *   Uber, the dropoff    from the placed pickup (a door, or a band answer of
   *                        one survivor), the trip: its own leg where the
   *                        card printed one (legDetail), else the card's miles
   *                        less `toPickupMiles`.
   *   DoorDash, the pickup from the card's fix, the whole job as an UPPER
   *                        bound only: the road to the store cannot be more
   *                        than the road through it to the customer.
   *   DoorDash, the dropoff from the placed pickup, the whole job less the
   *                        road from the fix to that pickup (`less`).
   *   any stop ('any')     from the card's fix, the whole job as an upper
   *                        bound — for a batched trip's dropoffs between
   *                        (heldDrops): no figure on the card is the road to
   *                        one of them, but none is further than the job.
   *
   * A card of neither shape (one leg, not known to count the drive to the
   * store: cardYardstick's 'shape'), one judge() would not vouch for, an
   * early look, no fix or no placed pickup: no target, no band.
   *
   * IT IS NOT A PIN, as no area is (withArea above): `at` stays null, the
   * `why` stays the refusal's, the band's point is never posted, never
   * endPin or pickupPins, never arms the GPS drop, never the restaurant or
   * customer guard. And NEVER A FIGURE'S POINT: the band chose it BY the
   * card's distance, so measuring the card's distance or the detour to it
   * would be the card agreeing with itself — and nothing does, because every
   * figure reads `found` and `at`, which the band never writes.
   *
   * DISTANCE ONLY. The router's metres, never its minutes: no pace, no drive
   * time, no re-timing (Settled).
   *
   * bandMiles is max(BAND_MIN_MI, BAND_FRAC of the target) — 0.4 mi, or 15%
   * of a long one — CHOSEN, NOT MEASURED. What it rests on: the card prints
   * a tenth of a mile, so its figure is ±0.05 of the app's; the app's road
   * is not OSRM's (the app may route by time or traffic, OSRM the fastest
   * free-flow road, and a few percent apart is ordinary over a few miles);
   * the fix is seconds older or newer than the platform's measurement
   * (cardYardstick: unmeasured), and a placed pickup is a door, not the kerb
   * the app measured to. A quarter mile of those together is easy; 0.4 mi
   * at the short end, 15% at the long, keeps what they could move and still
   * throws out the house of that number in the next town. */
  var BAND_MIN_MI = 0.4;
  var BAND_FRAC = 0.15;

  function bandMiles(target) {
    return Math.max(BAND_MIN_MI, BAND_FRAC * target);
  }

  /* The bounds on asking. BAND_ASKS_MAX road questions a stop (a cut list's
     ten, or a street's samples), BAND_CARD_ASKS a card's walk (live.html
     keeps the count), and BAND_WAIT_MS for a band's answers before it is
     given up as no band at all: a router slow or down is the panel as it was,
     never a panel waiting. A street sampled every BAND_STEP_M along its
     pieces inside the disc, further apart where that would be more than
     BAND_ASKS_MAX points. All chosen: a cut list is ten, ten questions are a
     second at the relay's pace (NBX_GAP_MS), and 150 m is about a block —
     closer than bandMiles can tell apart anyway. */
  var BAND_ASKS_MAX = 10;
  var BAND_CARD_ASKS = 24;
  var BAND_WAIT_MS = 4000;
  var BAND_STEP_M = 150;

  // A figure the card printed, as a number to hold road miles to.
  function printedMi(v) {
    return typeof v === 'number' && isFinite(v) && v > 0 ? v : null;
  }

  /* The trip of an Uber card that split off its drive to the pickup: the one
     leg it printed besides the approach, else the miles less the approach. */
  function tripLeg(card) {
    var legs = Array.isArray(card.legDetail) ? card.legDetail.filter(function (l) {
      return l && !l.isApproach && !l.isTotal && printedMi(l.miles) !== null;
    }) : [];
    if (legs.length === 1) return legs[0].miles;
    return printedMi(Math.round((card.miles - card.toPickupMiles) * 10) / 10);
  }

  /* The band's target for `stop` ('pickup', 'dropoff', 'any') of `card`, or
     null: { from, miles, upper, less, said }. `from` a point (the card's
     fix) or 'pickup' (the caller's placed pickup); `upper` for an upper
     bound only; `less` a point the road from which to the pickup comes off
     the target first (DoorDash's dropoff); `said` the card's printed figure
     the words say. */
  function bandTarget(card, stop) {
    if (!card || printedMi(card.miles) === null || !vouches(card) || card.doubt
        || card.earlyLook) return null;
    var fix = cardFix(card).at;
    var split = typeof card.toPickupMiles === 'number' && isFinite(card.toPickupMiles)
      && card.toPickupMiles >= 0;
    var dash = !split && typeof card.stops === 'number' && card.stops >= 2;
    if (!split && !dash) return null;
    if (stop === 'any') return fix ? { from: fix, miles: card.miles, upper: true, said: card.miles } : null;
    if (stop === 'pickup') {
      if (!fix) return null;
      if (split) return printedMi(card.toPickupMiles) === null ? null
        : { from: fix, miles: card.toPickupMiles, said: card.toPickupMiles };
      return { from: fix, miles: card.miles, upper: true, said: card.miles };
    }
    if (stop === 'dropoff') {
      if (split) {
        var trip = tripLeg(card);
        return trip === null ? null : { from: 'pickup', miles: trip, said: trip };
      }
      return fix ? { from: 'pickup', miles: card.miles, less: fix, said: card.miles } : null;
    }
    return null;
  }

  /* --- DoorDash's map label as the trip's end (the owner, 27 Oct) ---------
   *
   * "reading the doordash icons still doesnt seem to work if a best guess can
   * be used for the map". A DoorDash card that prints only "Customer dropoff"
   * has no end to search; its map, above the card, labels the customer's
   * street ("<n> <Name> Ave NE", no town), and the rig reads that label
   * (scan_pi.read_map_label, OfferParser.mapLabel) onto the offer as
   * `dropoffGuess` {line, from: GUESS_FROM} (server.js).
   *
   * Searched as a door INSIDE guessDisc: round the PLACED PICKUP, as far as
   * the card's whole job (the customer is no further from the store by road
   * than the job, and a straight line is no longer than the road) plus
   * SLACK_MI, on a card judge() vouches for, not doubted, not an early look.
   * Several answers inside it are chosen among by the distance band for
   * DoorDash's dropoff (bandTarget: the job less the road from the card's
   * fix to the pickup, measured from the pickup).
   *
   * DRAWING ONLY, and less than an area: the point is the trip's end on the
   * map, faded "≈", the run car -> pickup -> it, said "trip: ≈ from
   * DoorDash's map". It is never `found`, so never a figure's point (no
   * detour, miles or minutes are measured to it), never posted (pinHeldEnd),
   * never a hold's end (the hold's dropoff comes from the screens after the
   * accept, as before), never what the GPS drop is armed by. */
  var GUESS_FROM = 'dd map label';

  function guessDisc(card, pick) {
    if (!card || printedMi(card.miles) === null || !vouches(card) || card.doubt
        || card.earlyLook || !pick || typeof pick.lat !== 'number'
        || typeof pick.lon !== 'number' || !isFinite(pick.lat) || !isFinite(pick.lon)) return null;
    return { at: { lat: pick.lat, lon: pick.lon }, miles: card.miles + SLACK_MI,
             card: card.miles, corrected: !!card.milesCorrected, guess: true };
  }

  /* The offer's guessed end as text to search, or null: only DoorDash's map
     label's, and only on a card that named no dropoff of its own. */
  function guessOf(o) {
    var g = o && !o.dropoff && o.dropoffGuess;
    return g && typeof g === 'object' && g.from === GUESS_FROM && typeof g.line === 'string'
      && g.line ? g.line : null;
  }

  /* --- ...held to the card's own miles (the owner's snap of 20 Nov) -------
   *
   * "failing to route the doordash icon": "2 stops (9.8 mi)", the car beside
   * the store, DoorDash's map drawing the customer well off to one side, its
   * label read exactly — and the label's street searched in guessDisc (the
   * whole job round the store, ten miles) answered ONE door of that name and
   * number, 2.5 mi the other way: another street of the same name. One
   * answer is a pin to pickInDisc, so no band was ever asked, and the "≈"
   * was drawn where the card's miles say the customer cannot be — the job
   * from the store is nearly all of 9.8 mi.
   *
   * The customer is R road miles from the store, R = the job less the road
   * from the card's fix to the store: dashReach, the reading advice.js
   * alongRoute makes of the same card (one copy, both ask). So every
   * candidate the label's search answered inside the disc (guessCands: the
   * doors of its number, else what of its street came back) is held to R: a
   * straight line no longer than R + bandMiles first (a road is never shorter
   * than the crow), then the road from the store, within bandMiles of R. The
   * one nearest R is the "≈"; one ALONE that does not fit is refused, and
   * where none fits the label is not drawn at all: the ring of R round the
   * store is (guessRing on the page), said guessUnplaced — "none ~9.7 mi
   * from store". Never a wrong place drawn with the label's name.
   *
   * Router down or slow, an origin off the road, the walk's road questions
   * spent, a card no target reads (bandTarget: no figure to hold to), or the
   * card's miles not reaching the store: null, and the guess is as it was —
   * the band's rule for what it cannot measure. Distance only, never
   * minutes. The answer is ≈ drawing as before: never `found`, never a
   * figure's point, never posted, never the GPS drop, never the hold's end;
   * the along-route line reads the card's miles and nothing of this.
   *
   * THE CACHE (NbxSearch's and server.js nbxCache) keeps each question's
   * raw answer, keyed by its text and the disc's box; the choice is made
   * again on every walk, so a wrong door cached for the label's street is
   * held to the card's miles each time it is read and cannot come back as
   * the answer. A route the router did not give is not kept (NbxSearch.ask).
   *
   * dashReach(cardMi, approachMi, slackMi): { miles: R, slack, lo, hi } or
   * null — `slack` bandMiles(R) unless given (alongRoute gives its own). */
  function dashReach(cardMi, approachMi, slackMi) {
    var n = function (v) { return typeof v === 'number' && isFinite(v) ? v : null; };
    var card = n(cardMi), to = n(approachMi);
    if (card === null || to === null || !(card > 0) || to < 0) return null;
    var reach = card - to;
    var slack = slackMi === undefined || slackMi === null ? bandMiles(Math.max(0, reach))
      : n(slackMi);
    if (slack === null || slack < 0 || reach + slack < 0) return null;
    return { miles: reach, slack: slack, lo: Math.max(0, reach - slack),
             hi: Math.max(0, reach + slack) };
  }

  // The label search's candidates inside its disc: the doors with the
  // label's number where any came back, else every point of it (a street
  // answered without the door), else its rough area alone. At most 50.
  function guessCands(res, disc, plan) {
    if (!res || !disc || !plan) return [];
    var hits = res.seen && Array.isArray(res.seen.hits) ? pointsAmong(res.seen.hits) : [];
    var inside = hits.filter(function (h) { return inDisc(disc, h); });
    if (plan.door) {
      var doors = inside.filter(function (h) { return hasDoor(h, plan.house); });
      if (doors.length) inside = doors;
    }
    if (!inside.length && res.area && isFinite(res.area.lat) && isFinite(res.area.lon)) {
      inside = [res.area];
    }
    return inside.slice(0, 50).map(function (h) {
      return { lat: h.lat, lon: h.lon, name: h.name || '' };
    });
  }

  /* The choice: `cands` and their road miles from the store (`roads`, NaN
     for none asked or no road), held to `reach` (dashReach). The candidate
     nearest R inside its slack as an approximate point, or { none } with
     how many were refused. */
  function guessFit(cands, roads, reach) {
    if (!Array.isArray(cands) || !cands.length || !reach) return null;
    var best = -1, off = Infinity, kept = 0;
    cands.forEach(function (c, i) {
      var r = roads[i];
      if (typeof r !== 'number' || !isFinite(r) || Math.abs(r - reach.miles) > reach.slack) return;
      kept++;
      if (Math.abs(r - reach.miles) < off) { off = Math.abs(r - reach.miles); best = i; }
    });
    if (best < 0) return { none: true, reach: reach, n: cands.length };
    var c = cands[best];
    return { at: { lat: c.lat, lon: c.lon, name: c.name || '', approx: true, guess: true },
             reach: reach, road: roads[best], kept: kept, n: cands.length };
  }

  // The words for a label no candidate of fits, after the caption ("trip: ").
  function guessUnplaced(reach) {
    return '≈ label not placed: none ~'
      + (Math.round(reach.miles * 10) / 10).toFixed(1) + ' mi from store';
  }

  /* --- DoorDash's stores, every one a pickup (the owner's snaps, 31 Oct) ---
   *
   * "How could the doordash orders be routed on the map with the given
   * information on the screen? It would be great if the pins for the pickup
   * and drop off could be captured and mapped." The card:
   *
   *     $14.10 incl. tips / 3 stops (8.7 mi) · 33 min
   *     <Store A> / 4410 <Name> Road Northwest, ...
   *     <Store B> / 2516 <Name> Street, <Town>, 301...
   *     Customer dropoff / Drop off 2 orders       (or "Multiple dropoffs
   *                                                  (2 stops)")
   *
   * Two pickups, and the map pinned the first alone (its printed door,
   * `pickupLine`) and ran car -> store A -> the map label, past store B. Now
   * the offer line and the order taken off it carry every store with its
   * door (`stores`, server.js storesOf), and the run goes car -> store A ->
   * store B -> the end: the door when a screen gives it, else DoorDash's map
   * label "≈" (guessOf), searched round the LAST store (guessDisc).
   *
   * Each store is pinned by its printed door, searched as every door is (in
   * the card's disc, a door by its number): a door found is a pin; one whose
   * answers are a general area is "≈", like any refused pickup's area
   * (dropPoint). A store with no door read is never searched by its name (a
   * chain's name in a disc is whichever branch) — the run skips it and says
   * so (storesSkipped). Its name rides BESIDE its door only, for the door
   * printed short (NbxSearch.storePins, storeTail: along that street alone). With two or more stores only: a one-store card's
   * run is exactly what it was.
   *
   * cardStores(o): the stores AFTER the first on an offer (the first is the
   * card's own pickup, `pickupLine` or its name, searched as before), as
   * [{q, name, n}] — `q` the printed door or null, `n` 2, 3, ... for its
   * mark (P2, P3). [] on every other offer. */
  function storesOn(o) {
    var list = o && Array.isArray(o.stores) ? o.stores.filter(function (st) {
      return st && typeof st.name === 'string' && st.name;
    }) : [];
    return list.length >= 2 ? list : null;
  }

  function cardStores(o) {
    var list = storesOn(o);
    if (!list) return [];
    return list.slice(1).map(function (st, i) {
      return { q: typeof st.door === 'string' && st.door ? st.door : null, name: st.name, n: i + 2 };
    });
  }

  /* ...and an order's stores as the server described them (heldEndState's
     `stores`, in the card's order, each with its pickup pin or none), for the
     held run: {pts, marks, skipped} — the points of the stores not behind
     the car that are pinned, in order; every store's mark ({n, name, at,
     visited}); how many not behind the car have no pin. Null for an order
     with no `stores`. A store behind the car is off the run (visitPickups),
     drawn done. */
  function heldStores(stores) {
    if (!Array.isArray(stores) || stores.length < 2) return null;
    var pts = [], marks = [], skipped = 0;
    stores.forEach(function (st, i) {
      var at = st && st.at && typeof st.at.lat === 'number' && typeof st.at.lon === 'number'
        && isFinite(st.at.lat) && isFinite(st.at.lon) ? { lat: st.at.lat, lon: st.at.lon } : null;
      var visited = !!(st && st.visited);
      marks.push({ n: i + 1, name: (st && st.name) || '', at: at, visited: visited });
      if (visited) return;
      if (at) pts.push(at);
      else skipped++;
    });
    return { pts: pts, marks: marks, skipped: skipped };
  }

  // The words for the stores the run could not place, after the caption.
  function storesSkipped(n) {
    return n ? 'route skips ' + n + ' store' + (n === 1 ? '' : 's') + ', not pinned' : null;
  }

  /* The words under a map label on a card for more than one customer
     ("Multiple dropoffs (2 stops)", the card's `dropoffs`): the map labels
     one of them, and which one is not known — "≈ 1 of 2 dropoffs from
     DoorDash's map; the other not known yet". Null for one customer or a
     count the card did not give.

     `also`, the guess's other streets (server.js dropoffGuessOf: DoorDash's
     map labels one customer at a time, and the rig reads each it shows):
     named and said not drawn, so the words never call a street that was
     read "not known". Only the first is drawn, as ever. */
  function guessShare(dropoffs, also) {
    var n = guessOneOf(dropoffs);
    if (!n) return null;
    var named = (Array.isArray(also) ? also : []).filter(function (l) {
      return typeof l === 'string' && l;
    }).slice(0, n - 1);
    var left = n - 1 - named.length;
    if (!named.length) {
      return '\u2248 1 of ' + n + ' dropoffs from DoorDash\'s map; the other'
        + (n > 2 ? 's' : '') + ' not known yet';
    }
    return '\u2248 1 of ' + n + ' dropoffs from DoorDash\'s map; '
      + named.map(function (l) { return '"' + l + '"'; }).join(', ') + ' labelled too, not drawn'
      + (left ? '; ' + left + ' more not known yet' : '');
  }

  /* ...and where that label goes on the run. It is ONE of the card's
   * dropoffs, and which of them the car reaches first is not known \u2014 the
   * card says "Multiple dropoffs (2 stops)" and the map labels one street.
   * Routed as the run's end (cdfe959: car -> store 1 -> store 2 -> the
   * label, the road found through them to it), the label was drawn as the
   * LAST stop, the other customer somewhere before it: an order nobody gave,
   * under a caption saying the other is not known. The same fault the
   * two-orders run refuses ("one line through both would draw an order
   * nobody gave", heldRuns).
   *
   * So on such a card the run, the road asked for, goes to the pickups only,
   * and the label hangs off the last of them on a dashed leg of its own,
   * straight (oneOfLeg): never a road \u2014 a road to it is a route, and a route
   * has an order \u2014 and drawn as "one of the 2 dropoffs". It still starts at
   * the last store because every pickup comes before any dropoff, which the
   * card does say. The caption is guessShare's, as it was.
   *
   * guessOneOf(dropoffs): how many dropoffs the label is one of \u2014 2 or more,
   * the card's `dropoffs` \u2014 or 0 for one customer or no count. */
  function guessOneOf(dropoffs) {
    return typeof dropoffs === 'number' && dropoffs >= 2 ? Math.floor(dropoffs) : 0;
  }

  /* That leg, from the last pickup the run reaches to the label, as two
     [lat, lon] points for the map's line; null with either end missing. */
  function oneOfLeg(from, at) {
    function ok(p) { return !!p && isFinite(p.lat) && isFinite(p.lon); }
    return ok(from) && ok(at) ? [[from.lat, from.lon], [at.lat, at.lon]] : null;
  }

  /* The candidates a band may choose among, from a refusal: a door plan's
     'several' or 'capped' (pickInDisc's `cands`, the ones inside the disc).
     Null for anything else. */
  function withCands(res, pts, disc, plan) {
    if (disc && plan && plan.kind === 'street' && plan.door && pts.length >= 2) {
      res.cands = pts.slice(0, 50).map(function (h) {
        return { lat: h.lat, lon: h.lon, name: h.name || '' };
      });
    }
    return res;
  }

  function bandCands(res) {
    if (!res || res.at || (res.why !== 'several' && res.why !== 'capped')) return null;
    return Array.isArray(res.cands) && res.cands.length >= 2 ? res.cands : null;
  }

  /* Points along a street's pieces ([[lat, lon], ...] each) inside the disc,
     BAND_STEP_M apart (or wider, to stay within `most`), named `name`. */
  function bandSamples(lines, disc, most, name) {
    if (!Array.isArray(lines) || !disc) return [];
    var segs = [], len = 0;
    lines.forEach(function (l) {
      for (var i = 1; l && i < l.length; i++) {
        var a = { lat: l[i - 1][0], lon: l[i - 1][1] }, b = { lat: l[i][0], lon: l[i][1] };
        var m = crowMiles(a, b) * METRES_PER_MILE;
        if (!(m > 0)) continue;
        segs.push({ a: a, b: b, m: m });
        len += m;
      }
    });
    var step = Math.max(BAND_STEP_M, len / Math.max(1, most));
    var out = [], until = step / 2;
    segs.forEach(function (s) {
      while (until <= s.m) {
        var t = until / s.m;
        var p = { lat: s.a.lat + t * (s.b.lat - s.a.lat), lon: s.a.lon + t * (s.b.lon - s.a.lon),
                  name: name || '' };
        if (inDisc(disc, p)) out.push(p);
        until += step;
      }
      until -= s.m;
    });
    return out.slice(0, most);
  }

  /* The band itself: `cands` and their road miles (`roads`, NaN for one with
     no road), held to `target` (an upper bound with `upper`). The area of
     those kept, or null — see the long note above. Its point is the kept
     candidate nearest their middle, so it is a door or a point of the
     street, never between two. */
  function bandPick(cands, roads, target, upper, said) {
    if (!Array.isArray(cands) || !cands.length || !(target > 0)) return null;
    var w = bandMiles(target);
    var keep = cands.filter(function (c, i) {
      var r = roads[i];
      if (typeof r !== 'number' || !isFinite(r)) return false;
      return upper ? r <= target + w : Math.abs(r - target) <= w;
    });
    if (!keep.length || keep.length === cands.length || !agreeing(keep, AREA_MI)) return null;
    var mid = middleOf(keep), at = keep[0];
    keep.forEach(function (k) { if (crowMiles(k, mid) < crowMiles(at, mid)) at = k; });
    return { lat: at.lat, lon: at.lon, name: at.name || '', approx: true, band: true,
             n: keep.length, miles: spreadOf(keep), cardMi: said || target };
  }

  /* Which candidate, if any. `hits` is what the NucBox answered ({lat, lon,
   * name}); `disc` is discFor's answer or null; `plan` is searchPlan's;
   * `cutAt` is the server's limit when the list stopped at it, else null.
   *
   *   { at, n }                    one fits, or every one that fits agrees
   *                                (the middle of them is the pin)
   *   { why: 'capped', n }         the list was cut at n, the limit: neither
   *                                "only one fits" nor "none fits" is proven
   *                                of it, whatever is inside
   *   { why: 'nodoor', n }         a door was asked and only its street came
   *                                back
   *   { why: 'none', nearest, n }  none inside the disc; `nearest` is how
   *                                far the closest one the box held was, or
   *                                null when it held none at all
   *   { why: 'several', n }        n fit and they are not one place
   *   { why: 'together', n }       a corner (`plan.kind` 'cross') whose two
   *                                streets run together inside the disc
   *
   * ...and a door plan's 'nodoor', 'several' or 'capped' with `area` beside
   * it, still no pin, where its candidates inside the disc are one general area
   * (withArea, AREA_MI: for routing and trip planning only).
   *
   * CAPPED, refused outright. The other honest rule was to ask again in a
   * tighter box — but the box asked is already the disc's own (discBox), so
   * there is no tighter box that still holds the whole disc, and asking a
   * smaller one would leave part of the card's distance unsearched. One rule,
   * one question, and the driver is told it was too many. */
  // The candidates that are points at all. pickInDisc chooses among these and
  // Map view draws these (`seen`, below), so the two cannot be two lists.
  function pointsAmong(hits) {
    return (hits || []).filter(function (h) {
      return h && typeof h.lat === 'number' && typeof h.lon === 'number'
        && isFinite(h.lat) && isFinite(h.lon);
    });
  }

  function pickInDisc(hits, disc, plan, cutAt) {
    var all = pointsAmong(hits);
    // ...cut, refused; and where what the cut list holds inside the disc is
    // one general area, that area beside it (withArea, `cut`).
    if (cutAt) {
      var cutIn = disc ? all.filter(function (h) {
        return inDisc(disc, h);
      }) : [];
      // ...of the doors with the asked number where any are there, as
      // 'several' below is: a cut list's other houses are the street, not
      // the door (review, 27 Oct). None: all of them, as before.
      if (plan && plan.door) {
        var cutDoors = cutIn.filter(function (h) { return hasDoor(h, plan.house); });
        if (cutDoors.length) cutIn = cutDoors;
      }
      return withCands(withArea({ at: null, why: 'capped', n: cutAt }, cutIn, disc, plan, true),
                       cutIn, disc, plan);
    }
    if (plan && plan.door && all.length) {
      var doors = all.filter(function (h) { return hasDoor(h, plan.house); });
      if (!doors.length) {
        return withArea({ at: null, why: 'nodoor', n: all.length },
                        disc ? all.filter(function (h) {
                          return inDisc(disc, h);
                        }) : [], disc, plan);
      }
      all = doors;
    }
    var inside = disc ? all.filter(function (h) {
      return inDisc(disc, h);
    }) : all;
    if (!inside.length) {
      var nearest = null;
      if (disc) {
        all.forEach(function (h) {
          var d = crowMiles(disc.at, h);
          if (nearest === null || d < nearest) nearest = d;
        });
      }
      return { at: null, why: 'none', nearest: nearest, n: 0 };
    }
    // A corner is a few tens of metres across. Two names carried by one road
    // share every node of it, and the street index answers that as ONE
    // meeting as long as the road (`spanM`): not a corner anybody can pin,
    // and its middle is somewhere along the road, not where the card meant.
    if (plan && plan.kind === 'cross' && inside.some(function (h) {
      return h.spanM > AGREE_MI * METRES_PER_MILE;
    })) return { at: null, why: 'together', n: inside.length };
    var within = (plan && plan.kind === 'street' && !plan.door) ? STREET_AGREE_MI : AGREE_MI;
    if (agreeing(inside, within)) {
      var mid = middleOf(inside);
      return { at: { lat: mid.lat, lon: mid.lon, name: inside[0].name || '' },
               n: inside.length };
    }
    return withCands(withArea({ at: null, why: 'several', n: inside.length }, inside, disc, plan),
                     inside, disc, plan);
  }

  /* --- a refusal in words: ONE vocabulary for the rig's log and status and
   * the places report ---------------------------------------------------------
   *
   * THE FAULT (the places report and the rig's log, 7 Nov 2026). Over 45 shift
   * days the NucBox report left 1342 of 7984 pickups "not found inside the
   * card's reach", and the rig's log said "not inside the card's reach" of
   * offer pickups at Wingstop (three), CVS (three) and Wendy's. Read against
   * the code (AUDITS.md, Done, "Four refusals were one label"), those words
   * were a claim the search had not made:
   *
   *   - the report printed them for FOUR refusals, pickInDisc's 'none',
   *     'nodoor' and 'together' and pickPlace's 'noplace', where the rig said
   *     them of 'none' alone: a street found without its number, a name OSM
   *     spells with a word fewer, and a corner whose streets run together
   *     were all "outside the reach", and none of them is about the reach;
   *   - and 'none' itself is two things. Every question is `bounded=1` to the
   *     disc's BOX (discBox), so the NucBox returns only what lies in that
   *     square: a 'none' whose box held nothing (`nearest` null — the door is
   *     not on the NucBox under that street, or lies past the box's edge,
   *     which nothing can tell apart) is not a door found too far away. Only
   *     a 'none' with `nearest` — the asked door answered from the box's
   *     corners, outside every circle — says the reach was too small, and by
   *     how much.
   *
   * So the words say what was measured. Keyed on the refusal's own `why`:
   *
   *   none, nearest null    "no such door in the reach's box"
   *   none, nearest N       "door found N mi out, past the reach" (the rig: the
   *                         miles are the card's fix to the nearest such door,
   *                         pickInDisc's `nearest`, to one decimal), or "door
   *                         found past the reach" where refusals are COUNTED
   *                         (`opts.count`, the report), so one label is one
   *                         count and not one per tenth of a mile
   *                         ...and "place" for "door" in both where a place
   *                         was asked by its name (`opts.place`, or
   *                         `opts.byName`): pickPlace's 'none' is the named
   *                         features none of which lies inside, not a door
   *   nodoor                "street found, not that door" (Map view's and the
   *                         rig's words since the 17 Oct fault, unchanged)
   *   noplace               "no door, place not found" — a door refused and
   *                         the place the phone printed asked after it
   *                         (server.js searchHeldPlace), unchanged; or, where
   *                         a store was asked by its NAME alone (`opts.byName`:
   *                         the report's name pickups, a held pickup searched
   *                         by name), "no place of that exact name in the
   *                         reach's box" — pickPlace wants a named feature
   *                         with the same words (placeNamed), one slip, so
   *                         "Utopian Bowl Kitchen" against OSM's "Utopian
   *                         Bowl" is this, not a reach
   *   together              "a corner whose streets run together"
   *   several, capped       "several answers", "too many answers", unchanged
   *
   * and null for anything else (no pin refused, or a `why` this does not word),
   * which each caller says in its own words as before (server.js END_WHY,
   * the report's WHY). Words only: nothing that pins, files or decides reads
   * them. */
  var REFUSAL_WORDS = {
    nobox: 'no such door in the reach\'s box',
    past: 'door found past the reach',
    placeBox: 'no such place in the reach\'s box',
    placePast: 'place found past the reach',
    nodoor: 'street found, not that door',
    noplace: 'no door, place not found',
    noname: 'no place of that exact name in the reach\'s box',
    together: 'a corner whose streets run together',
    several: 'several answers',
    capped: 'too many answers'
  };
  // The `why`s worded as themselves; 'none' and 'noplace' are split above.
  var REFUSAL_SAME = ['nodoor', 'together', 'several', 'capped'];
  function refusalWords(res, opts) {
    opts = opts || {};
    if (!res || res.at || typeof res.why !== 'string') return null;
    if (res.why === 'none') {
      var place = !!(opts.place || opts.byName);
      var mi = res.nearest;
      if (typeof mi !== 'number' || !isFinite(mi)) {
        return place ? REFUSAL_WORDS.placeBox : REFUSAL_WORDS.nobox;
      }
      return opts.count ? (place ? REFUSAL_WORDS.placePast : REFUSAL_WORDS.past)
        : (place ? 'place' : 'door') + ' found ' + mi.toFixed(1) + ' mi out, past the reach';
    }
    if (res.why === 'noplace') return opts.byName ? REFUSAL_WORDS.noname : REFUSAL_WORDS.noplace;
    return REFUSAL_SAME.indexOf(res.why) >= 0 ? REFUSAL_WORDS[res.why] : null;
  }

  /* --- the door asked again, the street's type word left out ------------------
   *
   * The owner's snap of 17 Oct 2026 (evening): an Uber order held, its card's
   * fix good to ±24 m, its disc 12.6 mi, and the Trip Planner's door "1830
   * <Name> Creek Cts SW, <Town>" — the app prints "Cts", and printed it again
   * in the card's cross streets. The NucBox answered nothing for the street as
   * printed (pickInDisc 'none', "not inside the card's reach"): no pin, and
   * GPS arrival never armed. Why is not measured: "Cts" is at best the
   * plural, Courts, to a search that reads "Ct" as Court, and OSM writes a
   * street's type its own way or not at all.
   * So where the street AS PRINTED is not inside the card's reach, the door is
   * asked ONCE more with its trailing type word left out — the house number,
   * the name and the quadrant kept, "1830 <Name> Creek SW" — and an answer is
   * taken only where ALL of:
   *
   *   1. it is the door: its house number is the one asked (hasDoor, inside
   *      pickInDisc, as for the first question);
   *   2. its street is the same street (retryFits): the same name words, then
   *      no type at all or a type of the same family as the printed one
   *      (STREET_TYPES: Cts, Ct, Crt, Court, Courts are one family), then the
   *      quadrant if any. Left out of the QUESTION, the type is still held to
   *      in the ANSWER, so "1830 <Name> Creek Drive" is never the door of
   *      "1830 <Name> Creek Cts" — a wrong door the GPS would end a delivery
   *      at, where none is only the timer and Drop;
   *   3. it is inside the disc, alone or agreeing (pickInDisc), from a list
   *      not cut at the limit.
   *
   * WHEN (retryWanted): the first answer was 'none' — nothing answered, or
   * nothing inside the disc — or 'nodoor' with no answer inside the disc at
   * all, the name living only elsewhere. NOT a 'nodoor' with the street inside
   * the disc: the NucBox knew the street by the name as printed, so the type
   * word was not the trouble, and the door missing is what the place is
   * searched for (pickPlace). Never 'several' (doors inside the disc that do
   * not agree: a question about which, not about the name) or 'capped'.
   *
   * One rule for a street's type, not a list of the owner's streets: every
   * door this rig asks the NucBox for, the server's held end (searchHeldEnd)
   * and Map view's (NbxSearch.place), goes through streetRetry, so the two ask
   * the same second question and share its answer in the server's cache.
   *
   * ...and the one list of street types assemble.js reads too (betterRead,
   * typedOver: review of 6 Nov, its own copy lacked "Pt", "Cv" and the rest
   * here and read a real type as a slipped word). "Row" came over from that
   * copy, so nothing it called a type stopped being one. */
  var STREET_TYPES = {
    alley: ['aly', 'alley'], avenue: ['ave', 'av', 'avenue', 'aves', 'avenues'],
    bend: ['bnd', 'bend'], boulevard: ['blvd', 'boulevard'],
    circle: ['cir', 'circ', 'circle', 'cirs', 'circles'],
    close: ['close'], commons: ['cmns', 'commons', 'common'],
    court: ['ct', 'crt', 'court', 'cts', 'courts'], cove: ['cv', 'cove', 'cvs', 'coves'],
    crossing: ['xing', 'crossing'], drive: ['dr', 'drv', 'drive', 'drs', 'drives'],
    glen: ['gln', 'glen'], highway: ['hwy', 'highway'], lane: ['ln', 'lane'],
    landing: ['lndg', 'landing'], loop: ['loop'], overlook: ['ovlk', 'overlook'],
    parkway: ['pkwy', 'pky', 'parkway'], pass: ['pass'], path: ['path'],
    place: ['pl', 'place'], point: ['pt', 'point'], ridge: ['rdg', 'ridge'],
    road: ['rd', 'road'], row: ['row'], run: ['run'], square: ['sq', 'square'],
    street: ['st', 'str', 'street'], terrace: ['ter', 'terr', 'terrace'],
    trace: ['trce', 'trace'], trail: ['trl', 'trail'], view: ['vw', 'view'],
    walk: ['walk'], way: ['wy', 'way']
  };
  // The quadrants, as the card prints them and as OSM writes them.
  var QUADRANTS = ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw', 'north', 'south', 'east',
                   'west', 'northeast', 'northwest', 'southeast', 'southwest'];

  // The family a street-type word belongs to ("Cts" -> 'court'), or null.
  function streetType(word) {
    var w = String(word || '').toLowerCase().replace(/\.$/, '');
    for (var fam in STREET_TYPES) {
      if (STREET_TYPES[fam].indexOf(w) >= 0) return fam;
    }
    return null;
  }

  /* The second question for a door plan (searchPlan's, a street with a house
     number): { kind, street, door, house, retry: {name, type, quadrant} },
     the street less its trailing type word, or null where it has none to
     leave out — no type word, or no name in front of it ("100 Court" is a
     name, not a type). */
  /* ...AND A WORD AFTER THE TYPE THAT IS NO QUADRANT: the owner's snap of 30
     Oct, 20:21, the planner's "NW" read "NUP" ("3344 <Name> Brook Way NUP"),
     and the NucBox's search found nothing — "not inside the card's reach".
     The parsers mend the slips they know (QUADRANT_SLIP); one they miss is
     a short word of letters after a street type that is neither a type nor
     a quadrant. Such a door is asked ONCE more with that word left out and
     nothing else changed ("3344 <Name> Brook Way"), held to the same street
     as any retry (retryFits: the name, the type's family or none, then a
     quadrant or none). The words and the word left out, or null. */
  /* ...BUT NEVER A DESIGNATOR. "Ext", "Conn", "Spur", "Byp", "Alt", "Bus" are
     short words after a type too, and they are the road's own name: "1450
     <Name> Springs Rd Ext, Belvan" asked as "1450 <Name> Springs Rd" is the
     BASE road, and retryFits took its 1450 (review of 6 Nov, invented) — a
     door pin on another road and the GPS drop armed on it, where none was
     only the timer and Drop. So a recognised designator (DESIGNATORS) is
     never the word left out; the retry stays for junk tails, the 30 Oct
     "NUP" and its kind. Closed list: a slip the readers have not met is
     still a short word of letters, and a designator OSM writes is in this
     list or spelt out past five letters (which unknownTail never takes). */
  var DESIGNATORS = { ext: 'ext', extn: 'ext', extension: 'ext', conn: 'conn', cnctr: 'conn',
                      connector: 'conn', spur: 'spur', byp: 'byp', byps: 'byp', bypass: 'byp',
                      alt: 'alt', alternate: 'alt', bus: 'bus', business: 'bus' };
  // The designator a word is ("Extension" -> 'ext'), or null.
  function designator(word) {
    var w = String(word || '').toLowerCase().replace(/\.$/, '');
    return Object.prototype.hasOwnProperty.call(DESIGNATORS, w) ? DESIGNATORS[w] : null;
  }
  // The designators a door's street prints AFTER its last type word ("Rd Ext
  // NW" -> ['ext']): those are the road's and must be in an answer's road
  // name (retryFits); one inside the name is held as a name word already.
  function keptDesignators(words) {
    var at = -1;
    for (var i = 1; i < words.length; i++) if (streetType(words[i])) at = i;
    if (at < 0) return [];
    return words.slice(at + 1).map(designator).filter(Boolean);
  }

  // A retry's words with the designators it must keep, where it has any (a
  // retry with none is the object it always was).
  function kept(retry, keep) {
    if (keep && keep.length) retry.keep = keep;
    return retry;
  }

  function unknownTail(words) {
    var n = words.length;
    if (n < 4 || !/^\d+[A-Za-z]?$/.test(words[0])) return null;
    var last = words[n - 1];
    if (!/^[A-Za-z]{1,5}\.?$/.test(last) || streetType(last) || designator(last)
        || QUADRANTS.indexOf(last.toLowerCase().replace(/\.$/, '')) >= 0) return null;
    if (!streetType(words[n - 2]) || !/[A-Za-z]{2}/.test(words[n - 3])) return null;
    return { words: words.slice(0, -1), tail: last };
  }

  function streetRetry(plan) {
    if (!plan || plan.kind !== 'street' || !plan.door) return null;
    var words = plan.street.replace(/\s+/g, ' ').trim().split(' ');
    var asked = words.slice();
    var cut = unknownTail(words);
    if (cut) {
      return { kind: 'street', street: cut.words.join(' '), door: true, house: plan.house,
               retry: kept({ name: cut.words.slice(1, -1).map(function (w) { return w.toLowerCase(); }),
                             type: streetType(cut.words[cut.words.length - 1]), quadrant: null,
                             tail: cut.tail }, keptDesignators(words)) };
    }
    var quad = words.length > 2 && QUADRANTS.indexOf(words[words.length - 1].toLowerCase()) >= 0
      ? words.pop() : null;
    var type = words.length > 2 ? streetType(words[words.length - 1]) : null;
    if (!type) return null;
    words.pop();
    var name = words.slice(1);
    if (!name.some(function (w) { return /[A-Za-z]{2}/.test(w); })) return null;
    return { kind: 'street', street: words.concat(quad ? [quad] : []).join(' '),
             door: true, house: plan.house,
             retry: kept({ name: name.map(function (w) { return w.toLowerCase(); }), type: type,
                           quadrant: quad }, keptDesignators(asked)) };
  }

  /* Rule 2: whether an answer's street is the retried plan's street. The
     street is the part after the house number in display_name (hasDoor's
     two parts), else the first part; compared word by word, lower case: the
     name, then no type or one of the family, then a quadrant or none. */
  function retryFits(hit, plan) {
    var parts = String(hit && hit.name || '').toLowerCase().split(/\s*,\s*/);
    var at = parts.slice(0, 2).indexOf(String(plan.house).toLowerCase());
    var words = (at >= 0 ? parts[at + 1] : parts[0] || '').split(/\s+/).filter(Boolean);
    var name = plan.retry.name;
    if (words.length < name.length) return false;
    // A directional retry (dirRetry) holds "West" and "W" to be one word.
    var fold = plan.retry.dirs ? dirFold : function (w) { return w; };
    for (var i = 0; i < name.length; i++) if (fold(words[i]) !== name[i]) return false;
    var rest = words.slice(name.length);
    // A designator the asked line printed after its type ("Rd Ext") is the
    // road's own name: an answer without it is the base road, another road
    // with a 1450 of its own (review of 6 Nov), and is refused. Taken out
    // wherever it stands after the name ("Road Extension Northwest"), then
    // the rest held as before. With none asked, nothing here changes.
    var keep = plan.retry.keep || [];
    if (keep.length) {
      var found = {};
      rest = rest.filter(function (w) {
        var d = designator(w);
        if (d && keep.indexOf(d) >= 0) { found[d] = true; return false; }
        return true;
      });
      if (!keep.every(function (k) { return found[k]; })) return false;
    }
    if (rest.length && streetType(rest[0]) === plan.retry.type) rest.shift();
    if (rest.length && QUADRANTS.indexOf(rest[0]) >= 0) rest.shift();
    return rest.length === 0;
  }

  // Rules 1-3: pickInDisc over the answers whose street is the plan's.
  function pickRetry(hits, disc, plan, cutAt) {
    return pickInDisc((hits || []).filter(function (h) { return h && retryFits(h, plan); }),
                      disc, plan, cutAt);
  }

  // WHEN: the first answer said the street as printed is not inside the disc.
  function retryWanted(res, hits, disc) {
    if (!res || res.at) return false;
    if (res.why === 'none') return true;
    return res.why === 'nodoor' && !!disc && !pointsAmong(hits).some(function (h) {
      return inDisc(disc, h);
    });
  }

  /* Which of the two answers is acted on: the retry's when it pinned, or when
     it found the street and not the door ('nodoor', which the place is asked
     after); else the first, whose refusal is what the driver is told. */
  function afterRetry(first, second) {
    return second && (second.at || second.why === 'nodoor') ? second : first;
  }

  /* --- the door asked again, a directional inside the name the other way -----
   *
   * The owner's fault of 20 Oct 2026, 21:08: an Uber order's pickup "Outback
   * Steakhouse (810 Osbert West Tallett Parkway)" and the Trip Planner's "810
   * Osbert West Tallett Parkway, Tellmoor" were never pinned (pickupsWhy 'no
   * house number'). Uber spells out the road's middle initial; OSM names it
   * "Osbert W Tallett Parkway Northwest", and the NucBox's Nominatim found the
   * road by the spelled-out name and not the door (pickInDisc 'nodoor', the
   * street inside the disc) — the case retryWanted leaves alone, because the
   * type word is not the trouble there.
   *
   * So where the street was found INSIDE the disc and not the door (dirWanted,
   * exactly the 'nodoor' retryWanted refuses), and the street as printed has a
   * directional word inside its name — after its first name word, so never
   * the name's opening word ("West Tolls Ferry Rd" is asked as printed) — or a
   * quadrant last, the door is asked ONCE more with each such word written
   * the other way (dirRetry: West <-> W, North <-> N, East <-> E, South <-> S,
   * Northwest <-> NW and the other three; "810 Osbert W Tallett Parkway"). An
   * answer is taken only at door level, inside the disc, alone or agreeing,
   * on the same street (pickRetry: retryFits with a directional and its letter
   * one word, `retry.dirs`, then the same type family or none, then a quadrant
   * or none). Else the first answer stands (afterDir), and with it what
   * follows a 'nodoor' — the place, the short street — as before.
   *
   * One rule for the held end (server.js searchHeldEnd), the held order's
   * pickups (searchHeldPickup) and Map view (NbxSearch.place), asked in the
   * same words, so the three share the server's cache. */
  var DIR_WORDS = { n: 'north', s: 'south', e: 'east', w: 'west',
                    ne: 'northeast', nw: 'northwest', se: 'southeast', sw: 'southwest' };

  // A directional the other way ("West" -> "W", "nw" -> "Northwest"), or null.
  function dirFlip(word) {
    var w = String(word || '').toLowerCase().replace(/\.$/, '');
    if (DIR_WORDS[w]) {
      var long = DIR_WORDS[w];
      return long.charAt(0).toUpperCase() + long.slice(1);
    }
    for (var k in DIR_WORDS) if (DIR_WORDS[k] === w) return k.toUpperCase();
    return null;
  }

  // One spelling of a word for comparing: a directional as its letters.
  function dirFold(word) {
    var f = dirFlip(word);
    return f && f.length <= 2 ? f.toLowerCase() : String(word || '').toLowerCase().replace(/\.$/, '');
  }

  /* The second question for a door plan with a directional inside its name or
     a quadrant last: { kind, street, door, house, retry: {name, type,
     quadrant, dirs: true} }, or null where there is none to write the other
     way, no type word after the name, or no name word that is not one. */
  function dirRetry(plan) {
    if (!plan || plan.kind !== 'street' || !plan.door) return null;
    var words = plan.street.replace(/\s+/g, ' ').trim().split(' ');
    var keep = keptDesignators(words);
    // A word after the type that is no quadrant (unknownTail) is left out,
    // and that alone is a second question to ask.
    var cut = unknownTail(words);
    if (cut) words = cut.words;
    var house = words.shift();
    var quad = words.length > 2 && QUADRANTS.indexOf(words[words.length - 1].toLowerCase()
      .replace(/\.$/, '')) >= 0 ? words.pop() : null;
    var type = words.length >= 2 ? streetType(words[words.length - 1]) : null;
    if (!type) return null;
    var typeWord = words.pop();
    var flipped = false;
    var name = words.map(function (w, i) {
      var f = i > 0 ? dirFlip(w) : null;
      if (f) flipped = true;
      return f || w;
    });
    if (!name.some(function (w) { return /[A-Za-z]{2}/.test(w) && !dirFlip(w); })) return null;
    var q2 = quad ? dirFlip(quad) : null;
    if (q2) flipped = true;
    if (!flipped && !cut) return null;
    return { kind: 'street', street: [house].concat(name, [typeWord], q2 ? [q2] : []).join(' '),
             door: true, house: plan.house,
             retry: kept({ name: name.map(dirFold), type: type, quadrant: q2, dirs: true }, keep) };
  }

  // WHEN: a door asked, its street found INSIDE the disc and not the door.
  function dirWanted(res, hits, disc) {
    return !!res && !res.at && res.why === 'nodoor' && !!disc
      && pointsAmong(hits).some(function (h) { return inDisc(disc, h); });
  }

  // The retry's answer only when it pinned the door; else the first's.
  function afterDir(first, second) {
    return second && second.at ? second : first;
  }

  /* --- the door by the one street the street index says the name as read is
   *
   * The owner's fault of 19 Oct 2026 (night): the Trip Planner's dropoff
   * "1106 <Name> Ln, Harrowen" read off a dark grayscale frame as "L106
   * <Nam..>" — the type gone, the name's last word cut and the letter at the
   * cut misread — and filed "1106 <Nam..>". The NucBox's search found nothing
   * ('none', "not inside the card's reach"), streetRetry had no type word to
   * leave out, and GPS arrival never armed. The NucBox's street index holds
   * every named street of the metro and already matches names as the reader
   * misreads them without one street becoming another (streets.js).
   *
   * So, LAST, where the street as printed — and without its type word, where
   * one was asked — is not inside the card's reach (nameWanted), and only
   * with the street index set: the index is asked which ONE street inside the
   * disc's box the name as read (nameAsked) can be (streets.js named: its own
   * rules, then a type lost and the last word cut, CUT_KEEP letters kept),
   * and the door is asked ONCE more by that street's own name (nameRetry),
   * taken only at door level inside the disc (pickNamed: pickInDisc, and
   * retryFits to the street's name and type when it has one). Two streets
   * the read could be are none. The server's held end (searchHeldNamed) and
   * Map view's (NbxSearch.place, `named`) ask the same two questions, so
   * they share the server's cache. */

  // WHEN: the street as printed not inside the card's reach (retryWanted),
  // and the type-word retry, where one was asked (`two`), neither pinned nor
  // found the street (afterRetry kept the first's answer). Never with no disc.
  function nameWanted(first, hits, disc, two) {
    return !!disc && retryWanted(first, hits, disc) && afterRetry(first, two) === first;
  }

  // The street's name as read, the house number left off ("1106 <Nam..>" ->
  // "<Nam..>"), for a door plan; null with no letters left to ask by.
  function nameAsked(plan) {
    if (!plan || plan.kind !== 'street' || !plan.door) return null;
    var name = plan.street.replace(/\s+/g, ' ').trim().replace(/^\S+\s*/, '');
    return /[A-Za-z]{2}/.test(name) ? name : null;
  }

  /* The door asked again by the index's street: a door plan, the house
     number and the street's name as OSM spells it, with `retry` (streetRetry's
     words) when that name ends in a type word, so the answer is held to the
     same street (pickNamed). Null unless the index answered exactly ONE
     street (`among` 1, a name given), or when its name is the one already
     asked. */
  function nameRetry(plan, ans) {
    var asked = nameAsked(plan);
    if (!asked || !ans || ans.among !== 1 || !Array.isArray(ans.names)
        || typeof ans.names[0] !== 'string') return null;
    var name = ans.names[0].replace(/\s+/g, ' ').trim();
    if (!name || name.toLowerCase() === asked.toLowerCase()) return null;
    var p = streetPlan(plan.house + ' ' + name);
    var same = streetRetry(p);
    if (same) p.retry = same.retry;
    return p;
  }

  // Door level inside the disc, held to the street's own name where it has a type.
  function pickNamed(hits, disc, plan, cutAt) {
    return (plan && plan.retry ? pickRetry : pickInDisc)(hits, disc, plan, cutAt);
  }

  /* --- the held end by its PLACE, when the NucBox has the street and not the door
   *
   * The owner's decision of 17 Oct 2026. An Uber order's door was "1000 <Road>
   * NW, <Town>" on a university campus; the NucBox's Nominatim holds the road
   * and no house 1000, so the door search answered the street alone
   * (pickInDisc 'nodoor', "no house number"), GPS arrival never armed, and
   * the delivered order stayed held. The phone had printed a place name for
   * that stop ("<Something> Parking Deck"), which the readers carry as the
   * stop's `place` (offer_parser._planner_address, sheet_dropoff), and until
   * then a place was "shown, never searched". Now, ONLY after the door search
   * of the held end came back 'nodoor', the place is searched on the NucBox in
   * the same disc (discBox), and a candidate is the end only when ALL of:
   *
   *   1. it is a NAMED FEATURE (namedFeature): Nominatim's category is one of
   *      PLACE_KINDS — a building, an amenity (a parking deck is
   *      amenity=parking), a shop, an office... — never a road (`highway`),
   *      a town or a house number (`place`), a boundary or land use, and it
   *      carries a name of its own (jsonv2 `name`, nbxHits' `called`);
   *   2. that name is the place as read (placeNamed, below): close, not loose;
   *   3. it is inside the disc, and alone or every such one agrees
   *      (pickInDisc, AGREE_MI), from a list not cut at the limit.
   *
   * The town is NOT sent with it. The real install answered a question with
   * the card's town after a comma with nothing ("Gloamwood Pkwy SE, Solvane":
   * AUDITS.md, the Done entry on the NucBox's arrival; tests/fake-nucbox.js
   * answers any such q with nothing), and a campus's postal town is the
   * likeliest of all not to be OSM's — so the disc does the town's work, as it
   * does for every other place this rig searches. The public geocoder is never asked for a
   * place: it has no disc to choose by. A pin found this way says so
   * (`by: 'place'`, pickPlace), on /api/status and on the panel's in-car line.
   * Used by server.js (searchHeldEnd) and by NbxSearch.place below, so Map view
   * and the server pin the held end by one rule. */
  var PLACE_KINDS = ['amenity', 'building', 'shop', 'tourism', 'leisure', 'office',
                     'healthcare', 'craft', 'historic', 'club'];

  /* A place name as words to compare: lower case, "&" as "and", apostrophes
     gone ("McDonald's" is "mcdonalds"), every other mark a space. Inside a
     word of three letters or more the reader's digit look-alikes are read as
     the letters they stand for — 0 o, 1 l, 5 s ("Wrenfie1d") — and a word
     with fewer letters keeps its digits: "Lot 1A" is a lot's number, and a
     number is never guessed at. */
  function placeWords(s) {
    var t = String(s == null ? '' : s).toLowerCase().replace(/&/g, ' and ')
      .replace(/['’`]/g, '').replace(/[^a-z0-9]+/g, ' ').trim();
    return (t ? t.split(' ') : []).map(function (w) {
      return (w.match(/[a-z]/g) || []).length >= 3
        ? w.replace(/0/g, 'o').replace(/1/g, 'l').replace(/5/g, 's') : w;
    });
  }

  // Whether two words differ by exactly one letter put in, taken out or
  // changed.
  function oneEdit(a, b) {
    if (a === b || Math.abs(a.length - b.length) > 1) return false;
    var i = 0;
    while (i < a.length && i < b.length && a[i] === b[i]) i++;
    if (a.length === b.length) return a.slice(i + 1) === b.slice(i + 1);
    return a.length > b.length ? a.slice(i + 1) === b.slice(i) : a.slice(i) === b.slice(i + 1);
  }

  /* Whether `called` (the feature's own name, as the NucBox holds it) is the
   * place `read` off the phone. OCR-tolerant, not loose:
   *
   *   - case, apostrophes and punctuation do not count (placeWords);
   *   - the read has four letters at least — a stray "A" is no name;
   *   - the same words in the same order and as many of them: a word added
   *     or missing is another place ("Wrenfield Deck" is not "Wrenfield
   *     Parking Deck", nor "North Deck" "Deck");
   *   - at most ONE word may differ, by one letter put in, taken out or
   *     changed, and only where the longer of the two has four letters or
   *     more. The reader's own read of the 17 Oct place lost its last letter
   *     to the icons after it ("Fable Parking Dec"), and that is the slip
   *     this allows;
   *   - a word with a digit left in it (placeWords) differs by nothing:
   *     "Deck 2" is not "Deck 3", nor "Lot 1A" "Lot 1B". */
  function placeNamed(read, called) {
    var a = placeWords(read), b = placeWords(called);
    if (!a.length || a.length !== b.length) return false;
    if ((a.join('').match(/[a-z]/g) || []).length < 4) return false;
    var slips = 0;
    for (var i = 0; i < a.length; i++) {
      if (a[i] === b[i]) continue;
      if (/\d/.test(a[i]) || /\d/.test(b[i])) return false;
      if (Math.max(a[i].length, b[i].length) < 4 || !oneEdit(a[i], b[i])) return false;
      slips += 1;
    }
    return slips <= 1;
  }

  // Rule 1: a candidate that is a named feature and not a road, a town or a
  // bare house number.
  function namedFeature(hit) {
    return !!hit && PLACE_KINDS.indexOf(hit.kind) >= 0 && placeWords(hit.called).length > 0;
  }

  /* What is asked for a place: the text as read, its spacing closed up and
     its edges' marks off, or null when that leaves under four letters. */
  function placeQuery(place) {
    var s = String(place == null ? '' : place).replace(/\s+/g, ' ')
      .replace(/^[^A-Za-z0-9]+|[^A-Za-z0-9]+$/g, '');
    return (s.match(/[A-Za-z]/g) || []).length >= 4 ? s : null;
  }

  /* Which candidate is the held end by its place, if any: pickInDisc's
   * answer over the named features whose name is the place (rules 1-3), with
   * `by: 'place'` on a pin. { why: 'noplace', n } when the NucBox answered
   * nothing that is the place by name (`n` what it did answer), 'capped' for
   * a list cut at the limit, 'none' and 'several' as pickInDisc says them. No
   * disc is no answer: the owner's rule is the card's disc and nowhere wider. */
  function pickPlace(hits, disc, place, cutAt) {
    if (!disc) return { at: null, why: 'none', nearest: null, n: 0 };
    if (cutAt) return { at: null, why: 'capped', n: cutAt };
    var all = pointsAmong(hits);
    var named = all.filter(function (h) { return namedFeature(h) && placeNamed(place, h.called); });
    if (!named.length) return { at: null, why: 'noplace', n: all.length };
    var res = pickInDisc(named, disc, null, null);
    if (res.at) res.by = 'place';
    return res;
  }

  /* --- a STORE's door, its street printed short --------------------------
   *
   * The owner's snap of 2 Nov 16:31: "Here is another door dash page being
   * read and failing to route, why did it not map it?" A DoorDash stops card
   * read perfectly — its one store and the store's door under it, "<Store>
   * / 164 <B> Pkwy, <Town>", and "Customer dropoff" — and Map view said "NO
   * PIN · 164 <B>…, 2 found and they disagree", the pickup drawn as a band
   * "≈". The card prints the end of the road's name; OSM names that road
   * "<A> W <B> Parkway Northwest", the NucBox's Nominatim holds no house
   * number there, and every question the door search asks (as printed,
   * without its type word, by the index's `named`, a directional the other
   * way) is about a street called "<B> Pkwy", which neither the search nor
   * the index's own rules hold. The car's other order's pickup was on the
   * same road under its full name, and got only an area.
   *
   * So, for a PICKUP only — a store's door, with the store's name beside it
   * — where the door search ended with no pin (tailWanted), and only with the
   * NucBox's street index set, the index is asked ONE more question
   * (streets.js tail, by tailAsked's words in the disc's box): which streets
   * inside the box the printed name is — as printed, else the streets whose
   * name ENDS with the printed words at a word boundary ("wrenley pkwy" ends
   * "ossian w wrenley pkwy nw"), with their shapes in the box. Then, in turn:
   *
   *   (b) the door by the full name, where the index knows exactly ONE such
   *       street by the tail (tailRetry, nameRetry's plan: "164 <A> W <B>
   *       Parkway Northwest"), held to that street at door level inside the
   *       disc (pickNamed) — a door, as any other door;
   *   (a) else the STORE BY ITS NAME near the card's street (storeQuery:
   *       Nominatim's free text, the card's store name alone, the town never
   *       sent, in alongBox — the box round the street's own shape, ALONG_M
   *       wider, inside the disc's box), pinned only where pickStoreAlong
   *       says: exactly ONE place of that name lies inside the card's reach
   *       (the disc, `also` and all) AND along the card's street — within
   *       ALONG_M of the shape of a street the printed name is. Several such,
   *       none, a list cut at the limit, or a street the index could not
   *       send whole: no pin, and the door search's own refusal is what the
   *       driver is told, as today.
   *
   * WHY THE STREET'S BOX AND NOT THE DISC'S. The snap's card, "2 stops (3.0
   * mi)" with no total and one leg, is no yardstick (cardYardstick 'shape'),
   * so its disc is the sixty-mile one ("within 60 mi of you" on that very
   * caption). A chain's name in a sixty-mile box is a list cut at ten
   * (NBX_LIMIT), which no rule may choose from; round the street it is the
   * few branches near that road, and only one of them may be on it.
   *
   * NEVER A DROPOFF. A customer's door is a house, not a named place, and a
   * name search of a customer is no question at all; nothing here is asked
   * for one (server.js asks it in pickupTail only, Map view only for the
   * card's own pickup with its store's name, `opts.store`). One rule, here:
   * the server's pickup pins (searchHeldPickup, and the card's search the
   * moment it is read, earlyDoor) and Map view's preview (NbxSearch.place)
   * ask the same questions in the same words and share the server's cache.
   *
   * ...AND UBER'S STORE TOO. Uber prints its pickup as "<Store> (<n>
   * <street>)" on one line, with no store's name apart, so until the owner's
   * Uber offers of 2 Nov ("<Store> (<n> <A> <B> Pkwy)" and its misreads)
   * none of this was asked for an Uber pickup. bracketStore splits that line
   * into the name before the bracket and the door inside it (searchPlan's
   * own bracket rule), and the same callers hand that name as `store` for
   * the card's pickup only; the rule here is the same rule, word for word.
   *
   * ALONG_M is CHOSEN, not measured: no store's footprint is in the
   * repository. A pad restaurant on an arterial has its OSM node or building
   * centre 30-80 m from the road's centre line, a strip mall's shops 100-180
   * m back across the lot; 200 m keeps those and refuses a branch a block
   * off the road. What stands behind it is the rule's other half: one place
   * of that name along the street inside the disc — NOT one in the whole
   * disc, which this comment once said and the code never asked (review of
   * 6 Nov). The name is asked in alongBox only, so a branch elsewhere in the
   * disc is never seen, and a branch off the street beside one on it is
   * pinned on purpose (mapview.test.js '[store]': "one along it beside one
   * off it is the pin"); asked in the disc instead, the snap's sixty-mile
   * disc is a chain's list cut at ten, and nothing is pinned. What it does
   * not catch: the real branch missing from OSM and another of the chain
   * within ALONG_M of the same road, which is pinned (AUDITS.md, Open: "A
   * store pinned along its street"). STORE_ONE_M: a restaurant OSM maps twice
   * (its building and its amenity node, both named) is ONE place; two
   * branches are never within 100 m of each other. */
  var ALONG_M = 200;
  var STORE_ONE_M = 100;

  // The store's street as asked of the index: the street as printed less
  // its number (nameAsked), ending in a type word (a quadrant after it
  // allowed), with a name word of three letters before it; else null.
  function tailAsked(plan) {
    var name = nameAsked(plan);
    if (!name) return null;
    var words = name.split(' ');
    if (words.length > 2 && QUADRANTS.indexOf(words[words.length - 1].toLowerCase()
      .replace(/\.$/, '')) >= 0) words.pop();
    if (words.length < 2 || !streetType(words[words.length - 1])) return null;
    return words.slice(0, -1).some(function (w) { return /[A-Za-z]{3}/.test(w); }) ? name : null;
  }

  // The store's name as asked by name (searchPlan's 'name'), or null: never
  // a street, a corner, or under three letters.
  function storeQuery(store) {
    var plan = typeof store === 'string' && store ? searchPlan(store) : null;
    return plan && plan.kind === 'name' && plan.q && /[A-Za-z]{3}/.test(plan.q)
      ? placeQuery(plan.q) : null;
  }

  // WHEN: the door search answered and pinned nothing — whatever its
  // refusal, but never a NucBox down or a question refused.
  function tailWanted(res) {
    return !!res && !res.at && res.why !== 'unreachable' && res.why !== 'refused';
  }

  // (b): the door by the ONE street the index knows by the tail, or null.
  function tailRetry(plan, ans) {
    return ans && ans.how === 'tail' && ans.among === 1 ? nameRetry(plan, ans) : null;
  }

  // The index's street shapes as runs of {lat, lon}; [] where it sent none.
  function tailRuns(ans) {
    return ans && !ans.cutAt && Array.isArray(ans.lines) ? ans.lines.map(function (l) {
      return l.map(function (p) { return { lat: p[0], lon: p[1] }; });
    }) : [];
  }

  /* The viewbox the store's name is asked in: round every point of the
     index's street shapes, ALONG_M wider each way, inside the disc's box,
     widened outward to the next hundredth of a degree as discBox's is (so
     the server and Map view ask one question); null with no shape. */
  function alongBox(ans, disc) {
    var runs = tailRuns(ans);
    if (!runs.length || !disc) return null;
    var w = Infinity, n = -Infinity, e = -Infinity, s = Infinity;
    runs.forEach(function (r) {
      r.forEach(function (p) {
        w = Math.min(w, p.lon); e = Math.max(e, p.lon);
        s = Math.min(s, p.lat); n = Math.max(n, p.lat);
      });
    });
    var dLat = ALONG_M / METRES_PER_MILE / 69.0;
    var dLon = dLat / Math.max(0.2, Math.cos((Math.abs(n) + dLat) * Math.PI / 180));
    var d = discBox(disc).split(',').map(Number);     // w, n, e, s
    w = Math.max(w - dLon, d[0]); n = Math.min(n + dLat, d[1]);
    e = Math.min(e + dLon, d[2]); s = Math.max(s - dLat, d[3]);
    if (!(w < e && s < n)) return null;
    function out(v, up) { return (up ? Math.ceil(v * 100) : Math.floor(v * 100)) / 100; }
    return [out(w, false).toFixed(2), out(n, true).toFixed(2),
            out(e, true).toFixed(2), out(s, false).toFixed(2)].join(',');
  }

  /* (a): the store by its name, along the card's street. `hits` the name
     search's answers (asked in alongBox), `ans` the index's tail answer. A
     pin `by: 'store'` where exactly ONE place of the store's name (a named
     feature, placeNamed) lies inside the disc and within ALONG_M of the
     street's shape — places within STORE_ONE_M of each other being one —
     or { at: null, why }: 'capped' (a list cut at the limit: a branch not
     sent may be on the street too), 'noplace' (nothing of that name),
     'offstreet' (none of it inside the disc and along the street, or no
     shape sent), 'several' (more than one place so). */
  function pickStoreAlong(hits, disc, store, ans, cutAt) {
    if (!disc || !ans) return { at: null, why: 'none', n: 0 };
    if (cutAt) return { at: null, why: 'capped', n: cutAt };
    var all = pointsAmong(hits);
    var named = all.filter(function (h) { return namedFeature(h) && placeNamed(store, h.called); });
    if (!named.length) return { at: null, why: 'noplace', n: all.length };
    var runs = tailRuns(ans);
    var on = runs.length ? named.filter(function (h) {
      var near = inDisc(disc, h) ? nearestOn(runs, h) : null;
      return !!near && near.miles * METRES_PER_MILE <= ALONG_M;
    }) : [];
    if (!on.length) return { at: null, why: 'offstreet', n: named.length };
    var one = on[0];
    if (!on.every(function (h) {
      return crowMiles(one, h) * METRES_PER_MILE <= STORE_ONE_M;
    })) return { at: null, why: 'several', n: on.length };
    return { at: { lat: one.lat, lon: one.lon, name: one.name || '' }, why: null,
             n: on.length, by: 'store' };
  }

  /* --- the stretch of a street inside the disc ------------------------------
   *
   * The street index answers a numberless street ("Gloamwood Pkwy SE,
   * Solvane") as its polylines inside the disc's box, each [[lat, lon], ...];
   * these keep the parts inside the disc itself and choose a point on them.
   * Flat geometry in miles round one origin for the projections — over a
   * disc a few miles across that is well under a hundredth of a mile from
   * crowMiles — and crowMiles itself for every in-or-out decision, so a point
   * kept here is inside by the same rule pickInDisc holds a pin to. */
  function flat(o) {
    var k = 69.0 * Math.cos(o.lat * Math.PI / 180);
    return function (p) { return { x: (p.lon - o.lon) * k, y: (p.lat - o.lat) * 69.0 }; };
  }

  function lerp(a, b, t) {
    return { lat: a.lat + (b.lat - a.lat) * t, lon: a.lon + (b.lon - a.lon) * t };
  }

  // Where along a-b (0..1) is nearest `o`, flat.
  function nearestT(a, b, o, xy) {
    var A = xy(a), B = xy(b), O = xy(o);
    var dx = B.x - A.x, dy = B.y - A.y, len = dx * dx + dy * dy;
    return len ? Math.max(0, Math.min(1, ((O.x - A.x) * dx + (O.y - A.y) * dy) / len)) : 0;
  }

  // The last point from `inP` towards `outP` that is inside the disc.
  function edgeOf(inP, outP, disc) {
    var lo = 0, hi = 1;
    for (var i = 0; i < 40; i++) {
      var mid = (lo + hi) / 2;
      if (inDisc(disc, lerp(inP, outP, mid))) lo = mid; else hi = mid;
    }
    return lerp(inP, outP, lo);
  }

  /* The parts of `lines` inside the disc, as runs of {lat, lon}: a line that
     leaves the disc and comes back is two runs, each ending at the edge. */
  function clipToDisc(lines, disc) {
    var runs = [];
    (lines || []).forEach(function (line) {
      var run = null;
      for (var i = 0; i + 1 < line.length; i++) {
        var a = { lat: line[i][0], lon: line[i][1] }, b = { lat: line[i + 1][0], lon: line[i + 1][1] };
        var ina = inDisc(disc, a), inb = inDisc(disc, b);
        var from = null, to = null;
        if (ina && inb) { from = a; to = b; }
        else if (ina) { from = a; to = edgeOf(a, b, disc); }
        else if (inb) { from = edgeOf(b, a, disc); to = b; }
        else {
          // Both ends out: the segment may still pass through.
          // (Nearest each part's centre: a disc of two parts, `also`.)
          var m = null;
          discParts(disc).forEach(function (c) {
            var mc = lerp(a, b, nearestT(a, b, c.at, flat(c.at)));
            if (!m && crowMiles(c.at, mc) <= c.miles) m = mc;
          });
          if (m) { from = edgeOf(m, a, disc); to = edgeOf(m, b, disc); }
        }
        if (!from) continue;
        // A run goes on only through a point inside the disc: a segment that
        // starts outside starts a new run, so no run ever bridges the outside.
        if (!ina || !run) { run = [from]; runs.push(run); }
        run.push(to);
      }
    });
    return runs;
  }

  // The nearest point of `runs` to `o`, and how far it is.
  function nearestOn(runs, o) {
    var xy = flat(o), best = null;
    runs.forEach(function (run) {
      for (var i = 0; i + 1 < run.length; i++) {
        var p = lerp(run[i], run[i + 1], nearestT(run[i], run[i + 1], o, xy));
        var d = crowMiles(o, p);
        if (!best || d < best.miles) best = { at: p, miles: d };
      }
    });
    return best;
  }

  /* How many streets the runs are: runs closer than STREET_AGREE_MI, chained,
     are one — the rule that already says when Nominatim's pieces of a street
     are one street. One street split into many ways shares its nodes, so its
     runs touch; a dual carriageway's two are tens of metres apart; two
     Church Streets in two towns are miles apart. */
  function streetsAmong(runs) {
    var group = runs.map(function (r, i) { return i; });
    function root(i) { while (group[i] !== i) i = group[i]; return i; }
    // Each run's box, flat, so two runs whose boxes are farther apart than
    // the rule are told apart without measuring every point of both.
    var xy = flat(runs[0][0]);
    var boxes = runs.map(function (r) {
      var b = { x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity };
      r.forEach(function (p) {
        var q = xy(p);
        b.x0 = Math.min(b.x0, q.x); b.y0 = Math.min(b.y0, q.y);
        b.x1 = Math.max(b.x1, q.x); b.y1 = Math.max(b.y1, q.y);
      });
      return b;
    });
    for (var i = 0; i < runs.length; i++) {
      for (var j = i + 1; j < runs.length; j++) {
        if (root(i) === root(j)) continue;
        var bi = boxes[i], bj = boxes[j];
        var gx = Math.max(0, bi.x0 - bj.x1, bj.x0 - bi.x1);
        var gy = Math.max(0, bi.y0 - bj.y1, bj.y0 - bi.y1);
        // A margin of a hundredth of a mile for the flat measure against
        // crowMiles; past it, no point of one is within the rule of the other.
        if (Math.sqrt(gx * gx + gy * gy) > STREET_AGREE_MI + 0.01) continue;
        var near = runs[i].some(function (p) {
          var hit = nearestOn([runs[j]], p);
          return hit && hit.miles <= STREET_AGREE_MI;
        }) || runs[j].some(function (p) {
          var hit = nearestOn([runs[i]], p);
          return hit && hit.miles <= STREET_AGREE_MI;
        });
        if (near) group[root(i)] = root(j);
      }
    }
    return runs.filter(function (r, i) { return root(i) === i; }).length;
  }

  /* A numberless street's pin from its stretch: pickInDisc's answers, the
   * same refusals in the same words ('none' with how far the nearest part
   * was, 'several' for streets of one name that are not one street).
   *
   * THE PIN IS THE POINT OF THE STRETCH NEAREST THE CAR (`car`, or the
   * disc's own centre when there is none) — a choice, not a finding: the
   * card names the street, not where on it. It is where the map puts the
   * mark, and nothing more: no figure is measured to it (stretchSpan says
   * why, and what the figure is instead). The pin carries the kept stretch
   * as `stretch`, [[lat, lon], ...] per run, and `nearestOf: true`. */
  function stretchInDisc(lines, disc, car, name) {
    var runs = clipToDisc(lines, disc);
    if (!runs.length) {
      var all = (lines || []).map(function (l) {
        return l.map(function (p) { return { lat: p[0], lon: p[1] }; });
      });
      var near = nearestOn(all, disc.at);
      return { at: null, why: 'none', nearest: near ? near.miles : null, n: 0 };
    }
    var streets = streetsAmong(runs);
    if (streets > 1) return { at: null, why: 'several', n: streets };
    var pin = nearestOn(runs, car || disc.at).at;
    return { at: { lat: pin.lat, lon: pin.lon, name: name || '', nearestOf: true,
                   stretch: runs.map(function (r) {
                     return r.map(function (p) { return [p.lat, p.lon]; });
                   }) },
             n: runs.length };
  }

  /* How far out of the way, when an end is a numberless street: the figure
   * at EVERY point of its stretch inside the card's disc, because the card
   * says the street and not where on it. `lo` and `hi` are the least and
   * most of MV.detour over those points (over both stretches when both ends
   * are streets), and the figure is `stated` only when it is ONE answer
   * wherever on the street the stop is: under ON_WAY_MI everywhere ("on
   * your way" is true of all of it), or past it everywhere and less than
   * ON_WAY_MI from least to most, said as the range. Anything else is
   * refused, with how long the street runs in the disc (spanRefusal).
   *
   * Every point means every vertex and a point every SPAN_STEP_MI between
   * (wider on a long street, so no stretch is more than SPAN_POINTS points
   * and its own vertices): along a straight piece the detour is greatest at
   * one of its ends, so `hi` is exact, and `lo` is within a step of the
   * least.
   *
   * It replaced a figure measured to the pin, the point nearest the car,
   * hedged on the line as "street pinned nearest you" — and nearest the car
   * is not even the point that makes the figure smallest. On a street
   * running 8 mi north-south a mile east of the car, in a 6.5 mi disc
   * (tests/mapview.test.js holds these), true +1.5 was shown as +0.6, true
   * +0.7 as "on your way", true +0.4 as +5.1. */
  var ON_WAY_MI = 0.5;
  var SPAN_STEP_MI = 0.02;
  var SPAN_POINTS = 400;

  // A pin as the points it may stand for, and how long its stretch is.
  function spanPoints(pin) {
    if (!pin.stretch) return { points: [pin], miles: 0 };
    var runs = pin.stretch.map(function (r) {
      return r.map(function (p) { return { lat: p[0], lon: p[1] }; });
    });
    var miles = 0;
    runs.forEach(function (r) {
      for (var i = 0; i + 1 < r.length; i++) miles += crowMiles(r[i], r[i + 1]);
    });
    var step = Math.max(SPAN_STEP_MI, miles / SPAN_POINTS), out = [];
    runs.forEach(function (r) {
      out.push(r[0]);
      for (var i = 0; i + 1 < r.length; i++) {
        var k = Math.max(1, Math.ceil(crowMiles(r[i], r[i + 1]) / step));
        for (var j = 1; j <= k; j++) out.push(lerp(r[i], r[i + 1], j / k));
      }
    });
    return { points: out, miles: miles };
  }

  /* `stops` are the held order's pickups still ahead, as detourThrough takes
     them: the figure at every point is detourThrough's, the best gap for the
     new pickup in the run car -> stops -> that point of the end. They are
     POINTS — Map view refuses a stop that is itself a street before asking
     this (three stretches against each other is no figure it can afford).
     Only the last gap touches the end, so the gaps before it are worked out
     once per pickup point rather than once per pair. */
  function stretchSpan(car, pick, held, stops) {
    if (!car || !pick || !held || !(pick.stretch || held.stretch)) return null;
    var ps = spanPoints(pick), hs = spanPoints(held);
    var run = [car].concat(stops || []);
    var last = run[run.length - 1];
    var lo = Infinity, hi = -Infinity;
    ps.points.forEach(function (p) {
      var before = Infinity;
      for (var i = 0; i + 1 < run.length; i++) before = Math.min(before, detour(run[i], p, run[i + 1]));
      hs.points.forEach(function (h) {
        var d = Math.min(before, detour(last, p, h));
        if (d < lo) lo = d;
        if (d > hi) hi = d;
      });
    });
    return { lo: lo, hi: hi, miles: Math.max(ps.miles, hs.miles),
             whose: ps.miles >= hs.miles ? 'new' : 'held',
             stated: oneAnswer(lo, hi) };
  }

  /* --- two orders in the car: the run they commit the car to (Stage 6) ----
   *
   * With one order the run is the car, its pickups not yet visited, its end
   * (heldRun, detourThrough). With two it is the car, every pickup not yet
   * visited, then BOTH ends — and in what order is a fact about the trip
   * this file cannot see. It is taken from one place only: a Trip Planner
   * that lists both orders, which is the app's own plan for the car. Uber's
   * planner prints one list for a trip with both orders on it; server.js
   * says where on it each order's end is (`planAt` on each order, by
   * Assemble.sameStreet against the order's own end — ordersForPanel), and
   * the run is then that list as it reads, pickups and ends in its order.
   *
   * With no such planner — two apps, or a planner that does not list both
   * ends — the run is the pickups as their planner lists them and then the
   * two ends BOTH WAYS ROUND, and the figure is stated only where the two
   * orderings give one answer (ordersAgree). Nothing guesses an order for
   * the FIGURE: not first-taken first, not the end nearer the car. The map
   * DRAWS one all the same (the owner, 22 Dec 2026: "make the most
   * efficient path"): the cheaper of the two in straight lines (cheaperRun,
   * heldRunsDrawn), one run with its letters and no numbers — a drawing of
   * the shortest way round, never a claim about the app's plan.
   *
   * `stops` are the planner's stops as the panel holds them, `orders` the two
   * as [{ n, holdId, end, planAt }] (`end` the place searched for its end),
   * `visited` the pickup keys behind the car (pickupKey). Returns
   *   { known, runs, own }
   * `runs` one list (known) or two (both orderings), each [{ q, n }] — `q`
   * the place, `n` the order's number on an end and absent on a pickup — and
   * `own` each order's own run, its pickups (by `of`) then its end, which
   * Map view drew when the order was not known, before cheaperRun. Null
   * when either end is not a place: a run with an end nobody named is not
   * a run. */
  function heldRuns(stops, orders, visited) {
    var two = (orders || []).filter(Boolean);
    if (two.length !== 2 || !two[0].end || !two[1].end) return null;
    var list = Array.isArray(stops) ? stops : [];
    var done = visited || [];
    var ends = [two[0].end, two[1].end];
    var picks = heldPickups(list).filter(function (p) {
      return done.indexOf(p.q) === -1 && ends.indexOf(p.q) === -1;
    });
    var at = two.map(function (o) { return o.planAt; });
    var known = at.every(function (i) {
      return typeof i === 'number' && i >= 0 && i < list.length
        && list[i] && list[i].kind === 'dropoff';
    }) && at[0] !== at[1];
    var runs;
    if (known) {
      var run = [];
      list.forEach(function (s, i) {
        var k = at.indexOf(i);
        if (k !== -1) { run.push({ q: two[k].end, n: two[k].n }); return; }
        var q = pickupKey(s);
        if (q && picks.some(function (p) { return p.q === q; })) run.push({ q: q });
      });
      runs = [run];
    } else {
      var before = picks.map(function (p) { return { q: p.q }; });
      runs = [before.concat([{ q: ends[0], n: two[0].n }, { q: ends[1], n: two[1].n }]),
              before.concat([{ q: ends[1], n: two[1].n }, { q: ends[0], n: two[0].n }])];
    }
    var own = two.map(function (o) {
      return picks.filter(function (p) { return p.of && p.of === o.holdId; })
        .map(function (p) { return { q: p.q }; }).concat([{ q: o.end, n: o.n }]);
    });
    return { known: known, runs: runs, own: own };
  }

  /* One answer, or none, out of several figures for the same question: the
   * street-stretch rule (stretchSpan), stated once for both of its users.
   * Under ON_WAY_MI everywhere is one answer ("on your way" is true of all
   * of them); past it everywhere and less than ON_WAY_MI from least to most
   * is one answer, said as the range; anything else is two answers, and a
   * figure chosen from two answers is a guess at which is true. */
  function oneAnswer(lo, hi) {
    return hi < ON_WAY_MI || (lo >= ON_WAY_MI && hi - lo < ON_WAY_MI);
  }

  /* The figure through two orders when the order of their ends is not
   * known: detourThrough over each ordering heldRuns gave, as points
   * (`runs`, each [point, ...] ending in the last end), and one answer only
   * where the orderings agree by oneAnswer. { lo, hi, stated, gap, run } —
   * `gap` detourThrough's for the ordering that gave `lo` and `run` that
   * ordering's index, for Map view to draw — or null when any point is
   * missing. With one run (the order known) lo is hi.
   *
   * The least's gap, not the first's (22 Dec 2026): `gap: figs[0]` drew the
   * first ordering's leg under a figure that was the other's, so with two
   * agreeing answers the violet leg could be the dearer one's, a gap the
   * stated "+0.1 mi" never went through. */
  function detourOrders(from, via, runs) {
    if (!runs || !runs.length) return null;
    var figs = [];
    for (var i = 0; i < runs.length; i++) {
      var r = runs[i] || [];
      var d = r.length ? detourThrough(from, via, r.slice(0, -1), r[r.length - 1]) : null;
      if (!d) return null;
      figs.push(d);
    }
    var miles = figs.map(function (f) { return f.miles; });
    var lo = Math.min.apply(null, miles), hi = Math.max.apply(null, miles);
    var least = miles.indexOf(lo);
    return { lo: lo, hi: hi, stated: oneAnswer(lo, hi), gap: figs[least], run: least };
  }

  /* The run through two orders AS DRAWN, approximate ends allowed (the
   * owner's snap of 29 Oct: ① refused "4 fit its card and disagree" with its
   * answers one area, ② at its corner — and the run went car -> D2, straight,
   * ① left out; commit 7972d72's known gap, "with two orders in the car the
   * run through both orders doesn't use an area"). `runs` is heldRuns'
   * answer, `at` every place's point to draw by its key: a pin, or what the
   * single-order ladder would route to (an area, `approx: true`; a corner's
   * meeting or one of its streets). The line drawn — the one run when the
   * planner gave the order, else the cheaper ordering (cheaperRun, from
   * `from` with the new pickup `via` and drop `drop` where they are given)
   * — as points, each place with no point left out, `skip` the words for
   * the ends left out (dropsSkipped's) and `run` the ordering's index.
   * Null with no runs.
   *
   * ONE run, not each order's own (the owner, 22 Dec 2026, and AUDITS.md
   * Open's "route two Tooks under the trip as a whole"): two lines from the
   * car, each to one order's end, drew no route the car can drive, and with
   * one ordering 0.6 mi and the other 2.6 mi the map showed neither. The
   * cheaper is drawn with its letters (D1, D2), never numbers: which end
   * comes first is still not known, and the figure still is stated only
   * where both orderings agree (detourOrders).
   *
   * DRAWING ONLY. The figure is detourOrders' over `found` alone, so an
   * approximate end never reaches it, never a pin, never the GPS drop. */
  function heldRunsDrawn(runs, at, from, via, drop) {
    if (!runs || !Array.isArray(runs.runs)) return null;
    var pts = at || {};
    var ok = pointOk;
    var run = 0;
    if (!runs.known) {
      run = cheaperRun(from, runs.runs.map(function (r) {
        return (r || []).map(function (e) { return e && ok(pts[e.q]) ? pts[e.q] : null; });
      }), via, drop);
    }
    var draws = [runs.runs[run] || []];
    var missed = 0;
    var lines = draws.map(function (r) {
      return (r || []).map(function (e) {
        var p = e && ok(pts[e.q]) ? pts[e.q] : null;
        if (!p && e && e.n) missed += 1;
        return p;
      }).filter(Boolean);
    });
    return { lines: lines, skip: missed ? dropsSkipped(missed) : null, run: run };
  }

  /* --- how each place was found, to draw ------------------------------------
   *
   * The driver's ask: "show on the map how the rig located each place, so I
   * can see at a glance that it is working (or why it refused)". Everything
   * below DRAWS what was already decided and decides nothing: the answers are
   * the ones NbxSearch kept beside its choice (`seen` — the NucBox's own list,
   * the corner's meetings, the street's lines), so drawing them asks nobody
   * anything, and the words are nbxRefusal's, the same the caption says.
   *
   * The card's disc, as Map view draws it: the card's fix and its distance
   * plus SLACK_MI (discFor) — what NbxSearch searches the card's places in,
   * and what cardRefuses holds the pickup pin to. Not every pin: the dropoff
   * is held to none, and with no NucBox the places are asked in the public
   * box (BOX_MILES round the car) and then wide. Null for a card with no fix, and for one with no
   * yardstick — that card's search is the sixty miles the public box stands
   * for, which is not the card's reach, and a sixty-mile circle round the car
   * would say nothing. It is drawn, never fitted to: Map view's view is the car
   * and the pins (see drawHow). */
  function discShape(disc) {
    if (!disc || disc.card === null || disc.card === undefined) return null;
    var shape = { lat: disc.at.lat, lon: disc.at.lon, miles: disc.miles,
                  metres: disc.miles * METRES_PER_MILE };
    // ...and the reach from an order in the car's end (afterParts), drawn
    // as a circle of its own. Absent on every other disc.
    if (Array.isArray(disc.also) && disc.also.length) {
      shape.also = disc.also.map(function (c) {
        return { lat: c.at.lat, lon: c.at.lon, miles: c.miles, metres: c.miles * METRES_PER_MILE };
      });
    }
    return shape;
  }

  /* What to draw of how ONE place was found, as plain data: `res` is what
   * NbxSearch.place answered for it, `disc` the disc it was searched in, `name`
   * the place as the caption shows it, `whose` 'new' or 'held'.
   *
   *   marks  every candidate the NucBox sent (a corner: every meeting), each
   *          { lat, lon, kind, tip }: kind 'outside' past the disc's edge —
   *          crowMiles against disc.miles, pickInDisc's own test — else
   *          'candidate'. The pin itself is not here: the page already draws
   *          it, in colour, and a second copy would be a second rule for
   *          where it is.
   *   lines  a numberless street's stretch INSIDE the disc, { pts, kind,
   *          tip }: kind 'chosen' when it was pinned (the very runs the pin
   *          carries), 'candidate' when it was refused. What lies outside the
   *          disc is not drawn — it is not where the card can mean.
   *
   * `tip` says what the mark is in words: for a refused place, the refusal
   * the caption gives (nbxRefusal), so the mark and the line under the map
   * cannot disagree; for a pinned one, whether the candidate counted.
   *
   * Nothing for an answer with no `seen` — the public geocoder's one answer,
   * a NucBox that could not be asked, a question the relay refused, a cross
   * street with no index, a stretch past the index's cap (which sends no
   * lines for one): there is no list behind those to show, and drawing
   * nothing says no more than that. */
  function located(res, disc, name, whose) {
    var out = { marks: [], lines: [] };
    if (!res || !res.seen) return out;
    // A refusal nbxRefusal has no words for is still no pin, and is never
    // drawn as "pinned".
    var why = res.at ? null : (nbxRefusal(res, disc, name, whose) || 'no pin for ' + name);
    // ...and a refusal whose answers are one general area (withArea) says
    // the run goes to their middle, roughly, and still no door.
    if (why !== null && res.area) why += ' · ≈ routed to the area, not a door';
    var edge = disc ? ' the ' + disc.miles.toFixed(1) + ' mi searched' : '';
    var hits = res.seen.hits || [];
    var door = res.seen.door || null;
    // For a pin, pickInDisc's `n` is how many candidates went into it.
    var counted = res.n || 0;
    hits.forEach(function (h) {
      var away = disc ? crowMiles(disc.at, h) : null;
      var outside = away !== null && !inDisc(disc, h);
      var notDoor = door && !hasDoor(h, door);
      var said = outside ? away.toFixed(1) + ' mi from the card\'s fix, outside' + edge
               : notDoor ? 'its street, not door ' + door
               : null;
      var tip = why !== null ? why + (said ? ' · this one ' + said : '')
              : said ? name + ' — ' + said + ', not used'
              : name + ' — ' + (counted > 1 ? 'one of ' + counted + ' that agree, pinned at their middle'
                                            : disc ? 'the one inside' + edge + ', pinned'
                                                   : 'pinned, with no card fix to hold it to');
      out.marks.push({ lat: h.lat, lon: h.lon, kind: outside ? 'outside' : 'candidate',
                       tip: tip });
    });
    if (res.at && res.at.stretch) {
      res.at.stretch.forEach(function (run) {
        out.lines.push({ pts: run, kind: 'chosen',
                         tip: name + ' — its stretch inside' + edge
                              + '; the pin is its point nearest you' });
      });
    } else if (res.seen.lines && disc && why !== null) {
      clipToDisc(res.seen.lines, disc).forEach(function (run) {
        out.lines.push({ pts: run.map(function (p) { return [p.lat, p.lon]; }),
                         kind: 'candidate', tip: why });
      });
    }
    return out;
  }

  /* The words, for the two cards Map view measures with: this one ('new')
     and the one the order in the car came from ('held'). Each is the reason
     the figure is withheld, said instead of it, and each is reached by a
     fixture in tests/mapview.test.js. Load-bearing end first, because the
     caption is clamped at two rows (three on the 3.5" hat) and the clamp cuts
     the tail. */
  var FIX_WORDS = {
    'new': {
      none: 'this card came up without a GPS fix',
      rough: 'GPS fix on this card too rough to measure from',
      unrated: 'GPS on this card gave no accuracy to measure from',
      nomode: 'GPS on this card had no 2D/3D fix to measure from',
      frozen: 'GPS on this card was stuck on one spot, so nothing to measure '
        + 'from',
      other: 'GPS fix on this card was never judged, so nothing to measure from'
    },
    held: {
      nocard: 'the rig kept no card for the order in your car, so its end '
        + 'cannot be checked',
      none: 'the order in your car came up without a GPS fix, so its end '
        + 'cannot be checked',
      rough: 'GPS fix on the order in your car too rough to check its end',
      unrated: 'GPS on the order in your car gave no accuracy to check its end',
      nomode: 'GPS on the order in your car had no 2D/3D fix to check its end',
      frozen: 'GPS on the order in your car was stuck on one spot, so its end '
        + 'cannot be checked',
      other: 'GPS fix on the order in your car was never judged, so its end '
        + 'cannot be checked'
    }
  };

  function fixLine(fix, whose) {
    var words = FIX_WORDS[whose];
    var line = words[fix.why === null ? 'none' : fix.why] || words.other;
    return fix.why === 'rough' && fix.err !== null
      ? line + ' (±' + Math.round(fix.err) + ' m)' : line;
  }

  var YARD_WORDS = {
    'new': {
      none: 'this card states no distance to check the pickup pin against',
      untrusted: 'the rig does not trust this card\'s distance, so the pickup '
        + 'pin cannot be checked',
      early: 'an Early look card may not measure from your car — no yardstick '
        + 'yet',
      shape: 'this kind of card may not count the drive to the pickup — no '
        + 'yardstick yet',
      addon: 'an add-on card prints only what it adds — no yardstick yet'
    },
    held: {
      none: 'the order in your car stated no distance to check its end against',
      untrusted: 'the rig did not trust the distance on the order in your car, '
        + 'so its end cannot be checked',
      early: 'the order in your car was an Early look card — no yardstick yet '
        + 'for its end',
      shape: 'the order in your car is a kind of card with no yardstick yet '
        + 'for its end',
      addon: 'the order in your car is an add-on card — no yardstick yet for '
        + 'its end'
    }
  };

  /* The line for a pin this card contradicts, or null when it does not —
     and, before that, the line for a card that cannot be held against a pin
     at all. `name` is the place as the panel shows it (live.html cuts it to
     what fits); `fix` is cardFix's `at`.

     The refusal blames the MAP and makes no claim about the world: the
     geocoder is asked for one answer, so "no McDonald's within 9.4 mi of you"
     would be a sentence nobody measured — there may well be one 2 miles away
     that the map did not return. And "(rig-corrected)" where check_distance
     put a decimal back, as statedBy() says on the map pages: the figure is
     the rig's repair, not what the screen printed.

     THE REFUSAL LEADS. This read "the map's McDonald's is 21.8 mi from you,
     so past the card's 9.4 mi", and the 3.5" hat's clamp may eat what follows
     the comma, which left "the map's McDonald's is 21.8 mi from you": a
     distance with nothing saying the pin is refused, read at a glance as a
     pickup 21.8 mi away. "wrong pin" is now the first two words, so whatever
     a clamp keeps says the pin is wrong (rpi/test_layout.py). */
  function againstCard(o, fix, pin, name, whose) {
    var yard = cardYardstick(o);
    if (!yard.miles) return YARD_WORDS[whose][yard.why];
    var out = cardRefuses(o, fix, pin);
    if (!out) return null;
    var said = out.miles + ' mi' + (out.corrected ? ' (rig-corrected)' : '');
    return 'wrong pin for ' + name + ' — ' + out.crow.toFixed(1) + ' mi from '
      + (whose === 'new'
         ? 'you, past the card\'s ' + said
         : 'your order\'s card, past its ' + said);
  }

  /* Why the NucBox gave no pin, in words, or null when it gave one. `res` is
     pickInDisc's answer (or searchPlan's cross-street one), `disc` the disc
     it was searched in, `name` the place cut to fit, `whose` 'new' or 'held'
     as above. Like againstCard, the refusal leads — "no pin for" is the first
     three words, so whatever the hat's clamp keeps says there is no pin, and
     why in a few words ("none fit the card", "2 fit the card and disagree").
     The disc's figures follow as the declared tail, " · within 9.4 mi of
     you, nearest 1.2 mi": measured by rpi/test_layout.py, with the figure
     and the rig's repair inside the sentence six of these ran past the
     hat's three rows at the widest name, so they go together after the
     refusal instead. It blames the search, never the world: "none fit the
     card" is a fact about what the NucBox holds, not a claim that no
     McDonald's exists there. These kinds reach here — none, several (`n`),
     and their two for a corner, `nomeet` and `corners` ("2 corners fit
     the card"; none inside is "none fit the card" as for any candidates, and
     "its streets do not meet" with no card to measure by); a cross street with
     no street index to ask, or that is not two names, or that names a
     street the index does not hold, or two that run together; a list cut
     at the limit, a stretch too long to send, a street answered for a door,
     and the rig's own server refusing the question — and anything else is
     no line at all. The last is a bug in this page, said as one: the server
     refuses only questions shaped wrong, and falling back to the public map
     for it would hide the bug behind an answer. */
  // The refusals that say the same whatever the disc, keyed on
  // pickInDisc's and NbxSearch.place's `why`. The bug's reason (the server's
  // `error`) is not on the panel: with it, the line ran past two rows at
  // 800x480 (rpi/test_layout.py), and a driver cannot act on it.
  var NBX_WORDS = {
    cross: function () { return 'no street index to ask'; },
    notwo: function () { return 'not two street names'; },
    nostreet: function () { return 'a street name not on the NucBox'; },
    together: function () { return 'its streets run together'; },
    capped: function (res) {
      return 'too many to be sure · the NucBox lists ' + res.n + ' at most';
    },
    long: function (res) {
      return 'street too long to be sure · the NucBox sends ' + res.n + ' points at most';
    },
    nodoor: function () { return 'street found, not that door'; },
    // ...and the held end's place asked after it (pickPlace), and nothing of
    // that name answered.
    noplace: function () { return 'street found, not the door or place'; },
    refused: function () { return 'a bug: the rig refused the question'; }
  };

  /* pickInDisc's two answers that are worded against the disc — nothing
     inside it, or several that are not one place — for candidates, and for
     the meetings of a corner's two streets ("2 corners fit the card", "no
     corner fits the card"). Worded "corners" because "its streets meet in 2
     places in the card" ran past two rows at 800x480 (rpi/test_layout.py). */
  var DISC_KINDS = { none: { none: true }, nomeet: { none: true, corner: true },
                     several: {}, corners: { corner: true } };

  function nbxRefusal(res, disc, name, whose) {
    if (!res || res.at) return null;
    var lead = 'no pin for ' + name + ' — ';
    if (Object.prototype.hasOwnProperty.call(NBX_WORDS, res.why)) {
      return lead + NBX_WORDS[res.why](res);
    }
    var kind = Object.prototype.hasOwnProperty.call(DISC_KINDS, res.why)
      ? DISC_KINDS[res.why] : null;
    if (!kind || (!kind.none && !res.n)) return null;
    var none = !!kind.none, corner = !!kind.corner;
    var mine = whose === 'new';
    if (!disc) {
      return none ? lead + (corner ? 'its streets do not meet' : 'the NucBox found nothing for it')
        : lead + res.n + (corner ? ' corners' : '') + ' found · no GPS fix '
          + (mine ? '' : 'on your order\'s card ') + 'to choose between them';
    }
    var where = mine ? ' of you' : ' of your order\'s card';
    var near = (none && res.nearest !== null && res.nearest !== undefined)
      ? ', nearest ' + res.nearest.toFixed(1) + ' mi' : '';
    if (disc.card === null) {
      return lead + (none ? (corner ? 'its streets do not meet' : 'none found')
                          : res.n + (corner ? ' corners found' : ' found and they disagree'))
        + ' · within ' + BOX_MILES + ' mi' + where + near;
    }
    // "its card" is the order in the car's, and says whose distance it is;
    // " of your order's card" after it as well ran past two rows at 800x480.
    var card = mine ? 'the card' : 'its card';
    // A corner with no meeting inside the card is said as any candidates
    // are: "no corner in the card" with the disc's tail ran past two rows at
    // 800x480 (rpi/test_layout.py), and "none fit the card" is as true of it.
    return lead + (none ? 'none fit ' + card
                        : res.n + (corner ? ' corners fit ' + card
                                          : ' fit ' + card + ' and disagree'))
      + ' · within ' + disc.card + ' mi' + (disc.corrected ? ' (rig-corrected)' : '')
      + (mine ? where : '') + near;
  }

  /* Why a figure to a numberless street is not stated (stretchSpan): where
     on it the stop is changes the answer, and the card does not say. The
     refusal leads, as the disc's own lines do, and says how much street
     there is to be anywhere on; `name` is the place cut to fit, `whose`
     'new' (this card's disc) or 'held' (the held card's). */
  function spanRefusal(span, name, whose) {
    if (!span || span.stated) return null;
    return 'no figure for ' + name + ' — the street runs ' + span.miles.toFixed(1)
      + ' mi in ' + (whose === 'new' ? 'the card' : 'its card');
  }

  /* Every place the loaded offers name, once each, in the order first seen. */
  function placesIn(offers) {
    var wanted = [];
    (offers || []).forEach(function (o) {
      if (o.pickup) wanted.push(o.pickup);
      if (o.dropoff) wanted.push(o.dropoff);
    });
    return wanted.filter(function (v, i, all) { return all.indexOf(v) === i; });
  }

  function jobsIn(offers) {
    return (offers || []).filter(function (o) { return o.pickup || o.dropoff; });
  }

  /* What each job looks like once both its ends have been looked up.
   *
   * The `impossible` test is the one place in this project where a geocoded
   * number is compared with a number off the card, and the direction of the
   * conclusion is the whole of why it is allowed. The card's distance covers
   * getting to the pickup as well as the job, so the straight line between the
   * two ends must be comfortably under it. Where it is over, the PIN is
   * wrong — never the card, never the rate, never the verdict the driver saw.
   * A version of this that trusted the pins would be the rig quietly
   * overruling what the screen actually said, which is the failure this
   * project exists to refuse.
   *
   * ...but only against a distance the rig itself stands behind. The
   * accusation is made out of two things, and the argument above establishes
   * only one of them: a straight line cannot beat the road, so IF the card's
   * figure is the whole journey, a longer line means a pin is wrong. Where the
   * reading holds a FRACTION of the journey the inequality still comes out
   * true and means nothing at all — the straight line beat a number that was
   * never the road. The pins are then accused of a shortfall the reader
   * produced, in the words "This cannot be right", on the one page whose job
   * is to say whether the rig is right about where the work happened.
   *
   * The row says whether it is a whole journey, in flags every consumer of
   * the journal already reads. `whole === false` is the reader saying it did
   * not finish — a leg that lost its distance leaves the sum short, which is exactly the shape that manufactures this accusation
   * (offer_parser.legs_short_a_distance measured one at 1.1 miles of a card
   * that printed 8.4). `suspect` is the reader saying the row is not to be
   * leaned on at all.
   *
   * ...and `milesUncertain`, which is the flag this was first written against
   * and is NOT covered by the other two. rpi/test_journal.py asserts as a
   * property that every route to it also trips `suspect` or `whole === false`,
   * and that is true of the rig — but journal-client.js writes `whole: true,
   * suspect: false` as literals while reporting `milesUncertain` honestly off
   * rate(). So a card read by the PHONE's scanner can reach here uncertain and
   * otherwise spotless. Put through the real journal-client, the corpus's own
   * damaged card `$16.05 3 min (1.1 mi) away 20 min (7.3 m1) trip` writes a row
   * of 1.1 miles — the approach leg alone, where the card's own trip leg is
   * 7.3 — flagged uncertain, whole and not suspect. Any two pins more than
   * 1.6 miles apart are then accused, which is every pair on a real card.
   *
   * All three clauses are load-bearing and each dies to its own mutation. On
   * the owner's week 14 of the 578 pairs that name both ends and state a
   * distance fail this rule: one on `suspect` alone (56.6 miles over 25
   * minutes), ten on `whole` alone, three on both — and those three say how
   * much is missing, holding 5.6 miles of a card that printed 56, 7.9 of one
   * that printed 24.6, and 3.9 of one that printed 273.
   *
   * `whole !== false` and not `whole === true`: rows written before the flag
   * existed do not carry it, and they were only ever written when whole. Same
   * convention as advice.js's `trustworthy`, for the same reason.
   *
   * The pair is not silently dropped when the yardstick fails. `unjudged` says
   * so, and the three surfaces that draw this say it in words — an accusation
   * withdrawn with nothing in its place is the second fault class wearing the
   * clothes of a fix. */
  function judge(jobs, found, strays) {
    strays = strays || {};
    return (jobs || []).map(function (o) {
      // `|| null` on both, because a place that was never asked about is
      // absent from `found` and comes back undefined, while a place that was
      // asked and not found is stored as null. Those are the same fact to
      // everyone downstream — this end has no pin — and letting one of them
      // be undefined means every caller has to know which is which. The
      // sidebar's "could not find" list was built by testing `!p.from`, which
      // happened to cover both; anything asking `=== null` would not have.
      var a = (o.pickup ? found[o.pickup] : null) || null;
      var b = (o.dropoff ? found[o.dropoff] : null) || null;
      var crow = (a && b) ? crowMiles(a, b) : null;
      var stated = typeof o.miles === 'number' ? o.miles : null;
      // A figure, and whether that figure is a YARDSTICK. See above.
      var yardstick = stated !== null && vouches(o);
      return { offer: o, from: a, to: b, crow: crow, stated: stated,
                        // Whether `stated` is the card's own figure or the rig's
               // repair of it. check_distance divides by ten to put back a
               // decimal the read lost, so on 328 of the owner's 1,166 offers
               // — 262 of the 579 that name both ends — "card said 9.5 mi"
               // was the page attributing the rig's arithmetic to the screen.
               corrected: !!o.milesCorrected,
               impossible: (crow !== null && yardstick
                            && crow > stated + SLACK_MI),
               // Placed at both ends, holding a figure, and that figure is not
               // one a straight line can contradict. Said rather than left
               // out: a pair that quietly stops being checked looks exactly
               // like a pair that passed.
               unjudged: (crow !== null && stated !== null && !yardstick),
               // How far out of the shift each end landed, when it did. Kept
               // per end rather than as one flag, because which of the two is
               // in another state is the whole of what the driver needs to
               // know to judge it.
               fromStray: o.pickup ? (strays[o.pickup] || null) : null,
               toStray: o.dropoff ? (strays[o.dropoff] || null) : null };
    });
  }

  /* Where `stated` came from, in words.
   *
   * Three surfaces print this figure — map.html's line popup, map.html's
   * sidebar, and the offer log's map sheet in journal.html — and all three
   * said "card said N mi". On a corrected row the card said ten times N: the
   * reader lost the decimal in "9.5 mi", read 95, computed a speed no car
   * makes and divided by ten. That is a good repair and rate() is right to use
   * it, but it is the rig's number, not the screen's, and this page exists to
   * let a driver check the rig against the screen. A driver who goes back to
   * the card and finds 95 has been told the page is broken.
   *
   * Written once and asked four times rather than worded four times, which is
   * how one fact comes to have four answers that drift — the line popup, the
   * two sidebar sections that list these pairs, and the offer log's map sheet.
   * The first pass at this reached two of the four; the accusation row and the
   * withheld row still put the rig's repaired figure in the card's mouth. */
  /* The two ends of one offer, in the order the journey runs.

     Three surfaces were drawing them out of `places` joined with an arrow —
     live.html's address row, the offers page's log row, and its detail row —
     and `places` is the accumulator's union in the order the FRAMES arrived,
     which is not journey order. The two-ends fix gave `pickup` and `dropoff`
     that order and deliberately left the list alone, so the arrow kept
     claiming one the list does not have. The offers page's own detail SHEET
     already drew `[pickup, dropoff]`, so that one page answered "which end is
     which" two ways at once, a few hundred lines apart.

     Measured through the real accumulator over the owner's week: 12 of 1,166
     readings drew the arrow backwards — `Happy Hawg BBQ (Telby)` as the
     destination of a delivery that starts there — and 182 drew a three- or
     four-stop chain for a job with two ends, because the union holds every
     reading of every name.

     REORDERS what the card printed; it never adds to it. Both ends have to be
     in `places` for the pair to be used, and where they are not the list comes
     back untouched. That is not fussiness — the offers page keeps a dropoff
     the DRIVER revealed on their phone in a row of its own, under its own
     label, and says why: "folding it into Where would hide that a card
     printing 'Customer dropoff' now has an address at all." A rule that
     returned `[pickup, dropoff]` whatever their source would do exactly that
     folding, and quietly put a phone reading in the card's mouth.

     So the sheet at the bottom of that page does NOT ask this. It wants the
     two points to draw a map between, whichever way each was learned, which
     is a different question with a different right answer. */
  /* Whether this pair is an accusation rather than a drawing.

     map.html draws such a pair as a RED DASHED line captioned "This cannot be
     right". Three places decided that separately and two of them disagreed:
     render() and the sidebar's heading counted `impossible || fromStray ||
     toStray`, while placeAll's own `drawn` — the figure in the status line
     under the map — left the stray ends out of the test and so counted an
     accusation as a success. Same words on one screen, "drawn end to end",
     two different numbers behind them.

     The stray half is not covered by `impossible`, which needs a second pin to
     argue against. A stray is a pin nowhere near the rest of the shift, and
     there are 15 such pairs in the owner's 579 both-ended ones. */
  /* The figure that leads a town's row in "Where the money is", and the one
   * thing it must never be is a number the page invented.
   *
   * Three cases and they are genuinely different questions:
   *
   *   the ranking is not held still  the town's own median, what it PAID
   *   held still, town comparable    what it paid over the same hours elsewhere
   *   held still, nothing to compare a dash, because there is no answer
   *
   * The third exists because `Advice.areas` reports `matched: null` for a town
   * whose every hour held no other town — there is nothing it can be said to
   * have paid more or less THAN. `null >= 0` is true in JavaScript, so the
   * obvious formatter prints "+$NaN/hr" there, which is this project's first
   * fault class arriving through a comparison operator.
   *
   * Here rather than inline in `map.html` so it can be driven without a browser
   * and a server: the dash is unreachable on the owner's week, where the
   * thinnest three-hour block holds six towns, and reachable on the journal a
   * new rig has. `unit` is returned separately because a dash takes none — a
   * bare "—/hr" reads as a rate that failed to print rather than as a question
   * with no answer. */
  function rankLead(group, heldStill) {
    var g = group || {};
    if (!heldStill) {
      return { text: '$' + Number(g.median).toFixed(2), unit: true };
    }
    if (g.matched === null || g.matched === undefined) {
      return { text: '—', unit: false };
    }
    return { text: (g.matched >= 0 ? '+' : '−')
                   + '$' + Math.abs(g.matched).toFixed(2), unit: true };
  }

  /* Where each town stands, as the line a pin's popup quotes, keyed on the
   * town's name. Empty when the ranking did not beat chance: a pin must not
   * quote a position in a list the page has just called a coin toss.
   *
   * It printed "<town> is N of M towns here, median $X/hr" — the POSITION from
   * the hour-held order and the NUMBER from the raw one, in one clause, under
   * a sidebar that spends a paragraph saying those are different questions.
   * On the owner's week, "any time", the default view: Tellmoor is 3rd at
   * $15.32 and Marrowick 4th at $15.80, Ivyhame 5th at $14.01 and Harrowen 6th
   * at $14.62. Two of the 36 pairs read backwards, and a driver tapping two
   * pins to compare towns reads an ordinal and a figure as one fact. (Six of
   * 36 before the ranking's baseline stopped including the town itself; the
   * pairing was wrong either way.)
   *
   * So the position is quoted with the figure it was ranked by — `rankLead`,
   * the same one the sidebar's row leads with, so the popup cannot disagree
   * with the list it is quoting — and the median beside it as what was earned,
   * as the sidebar's row does. A town with no hour-held figure is not in the
   * order at all (`Advice.areas` sorts it last because it has no place, not
   * because it is worst), so it gets no ordinal, and M counts only the towns
   * that have one.
   *
   * Looked up by the PIN's own town, not by the town its offers were counted
   * under (`townFor` takes the dropoff first). Decided, not overlooked: the
   * line is a claim about the town named on the pin, and it is true of that
   * town whichever end put this pin's offers in some other group — which is
   * what "that is the town, not this place" is there to say. */
  function standings(rank) {
    var out = {};
    if (!rank || !rank.real || !rank.groups) return out;
    var held = !!rank.matched;
    var inOrder = rank.groups.filter(function (g) {
      return !held || (g.matched !== null && g.matched !== undefined);
    });
    rank.groups.forEach(function (g) {
      var lead = rankLead(g, held);
      var median = '$' + Number(g.median).toFixed(2);
      var at = inOrder.indexOf(g);
      out[g.name] = at < 0
        ? g.name + ' had no other town in its hours to be ranked against; '
          + median + ' median'
        : held
          ? g.name + ' is ' + (at + 1) + ' of ' + inOrder.length + ' towns here at '
            + lead.text + '/hr once the hour is held still; ' + median + ' median'
          : g.name + ' is ' + (at + 1) + ' of ' + inOrder.length + ' towns here, '
            + 'median ' + median + '/hr';
    });
    return out;
  }

  function accused(p) {
    return !!(p && (p.impossible || p.fromStray || p.toStray));
  }

  function ends(row) {
    if (!row) return [];
    var have = (row.places || []).filter(Boolean);
    var pu = row.pickup, dr = row.dropoff;
    if (pu && dr && pu !== dr
        && have.indexOf(pu) !== -1 && have.indexOf(dr) !== -1) return [pu, dr];
    return have;
  }

  function statedBy(p) {
    if (!p || p.stated === null) return '';
    // "a lost decimal put back" would say THIS figure is the repair, and the
    // flag does not mean that. rpi/accumulate.py ORs milesCorrected across the
    // window and its own comment calls it advisory — "if any frame needed a
    // decimal put back, the distance is worth a glance" — so the published
    // figure may be one no frame ever divided. What is true of both the rig's
    // ORed flag and the phone's exact one is that a decimal had to be put back
    // somewhere while this card was read, which is a reason to check the
    // screen and not a claim about this number.
    return p.corrected
      ? 'read as ' + p.stated + ' mi total — a decimal had to be put back '
        + 'while reading this card, so check it against the screen'
      : 'card said ' + p.stated + ' mi total';
  }

  /* ...and why a pair with two pins and a figure is not being checked against
     it, or '' when it is. The reason matters and the two are different: one is
     a reading that stopped early, the other is a reading the rig refused. */
  function unchecked(p) {
    if (!p || !p.unjudged) return '';
    // Asked first because it is the most specific: the reader is not refusing
    // the reading, it is refusing this one figure.
    if (p.offer.milesUncertain) {
      return 'the rig would not trust the distance on this card, so its '
        + p.stated + ' mi is not something a straight line can be measured '
        + 'against';
    }
    return p.offer.whole === false
      ? 'only part of this card was read, so its ' + p.stated
        + ' mi is a fraction of the journey and nothing here can be measured '
        + 'against it'
      : 'the rig marked this reading suspect, so its ' + p.stated
        + ' mi is not a distance a straight line can contradict';
  }

  /* --- one pin per place, not one per offer --------------------------------
   *
   * Every job at the same shop geocodes to the same coordinate, so the map was
   * stacking a marker per offer on the same pixel. On this driver's real
   * traffic that is a handful of merchants and a hundred offers: the map read
   * as a dozen jobs, the popups were unreachable under each other, and how
   * often a place actually came up — which is most of what makes a map of a
   * shift worth looking at — was invisible.
   *
   * Keyed on the place as the CARD wrote it rather than on the coordinate. Two
   * spellings the geocoder happened to resolve to the same point are two things
   * the rig read, and this exists to check what the rig read. */
  /* ...and a tally of what those offers actually WERE.
   *
   * `jobs` counts offers, and most offers are turned down. A pin reading 12 on
   * a Chipotle the driver took two jobs from says they worked there twelve
   * times, in the largest glyph on the page. That is a fact about the rig's
   * scanning, presented as a fact about the driver's evening.
   *
   * Three states, kept apart, because `accepted` is a tri-state and folding it
   * to a boolean tells a different lie: a range where nothing was ever ticked
   * would report "0 taken" of twelve, which reads as twelve refusals. Not
   * marked is not the same as not taken, and the page has wording for that. */
  function byPlace(placed) {
    var seen = {}, order = [];
    function note(name, point, role, p) {
      if (!name || !point) return;
      if (!seen[name]) {
        seen[name] = { name: name, point: point, roles: {}, jobs: [],
                       took: 0, passed: 0, unmarked: 0 };
        order.push(name);
      }
      seen[name].roles[role] = true;
      seen[name].jobs.push(p);
      if (p.offer.accepted === true) seen[name].took += 1;
      else if (p.offer.accepted === false) seen[name].passed += 1;
      else seen[name].unmarked += 1;
    }
    (placed || []).forEach(function (p) {
      note(p.offer.pickup, p.from, 'pickup', p);
      note(p.offer.dropoff, p.to, 'dropoff', p);
    });
    return order.map(function (k) { return seen[k]; });
  }

  /* --- the shift in the order it happened ----------------------------------
   *
   * Every job already draws its own pickup-to-dropoff line. What nothing drew
   * is the part BETWEEN two jobs: the run from where one ended to where the
   * next began, which no card pays for and no card mentions. That run is the
   * whole of what makes a stack good or bad — two offers can each look fine
   * and still be forty minutes apart in opposite directions — and on a map of
   * unconnected pairs it is invisible.
   *
   * ONLY JOBS THE DRIVER TICKED. A journal is mostly offers that were turned
   * down; joining those in time order would draw a route through places the
   * car never went, which is a picture that looks like evidence and is
   * fiction. So `accepted` is the gate, and a range with nothing ticked gets
   * no chain at all — which the page has to say out loud rather than show as
   * an empty map.
   *
   * A job whose pins are both missing, or both in another state, does not
   * break the chain: it is stepped over and the hop it fell inside carries the
   * count, so the popup can say a job is unaccounted for between these two.
   * Drawing over a gap without saying it is a gap would be the same lie one
   * level down.
   *
   * The times here are when each CARD CAME UP, which is the only clock the rig
   * has. It is not when the job was delivered and must never be worded as
   * though it were. What it does answer exactly is whether the next offer
   * arrived while the last one was still running — `stacked` — and that is the
   * difference between an empty run and a second pickup on the way. */
  function chain(placed) {
    var steps = [];
    (placed || []).forEach(function (p) {
      if (!p.offer.accepted) return;
      if (typeof p.offer.at !== 'number' || !isFinite(p.offer.at)) return;
      // A stray is a bad lookup, not a place. Using one as a chain end would
      // draw the whole evening's route out to it and back, and the deadhead
      // miles quoted in the popup would be off by the width of a state.
      var from = (p.from && !p.fromStray) ? p.from : null;
      var to = (p.to && !p.toStray) ? p.to : null;
      steps.push({
        p: p, at: p.offer.at,
        // Where the chain arrives, and where it leaves. For a job with only
        // one usable end these are the same point, and that is right: the job
        // is one dot on the route rather than a segment of it.
        into: from || to, intoName: from ? p.offer.pickup : p.offer.dropoff,
        outOf: to || from, outName: to ? p.offer.dropoff : p.offer.pickup
      });
    });
    steps.sort(function (a, b) { return a.at - b.at; });

    var hops = [], last = null, missed = 0;
    steps.forEach(function (s) {
      if (!s.into) { missed++; return; }
      if (last) {
        var stated = typeof last.p.offer.minutes === 'number' ? last.p.offer.minutes : null;
        var apart = s.at - last.at;
        hops.push({
          from: last.outOf, to: s.into,
          fromName: last.outName, toName: s.intoName,
          a: last.p, b: s.p,
          miles: crowMiles(last.outOf, s.into),
          ms: apart,
          skipped: missed,
          // Three answers, not two. A card that never stated a duration cannot
          // say whether the next offer interrupted it, and `false` there would
          // read on the map exactly like "we checked, and it did not" — which
          // is the rig claiming to know something it does not. Null is the
          // third answer, and the popup says nothing rather than either.
          stacked: stated === null ? null : apart < stated * 60000
        });
      }
      missed = 0;
      last = s;
    });

    return {
      hops: hops,
      taken: steps.length,
      // Counted over the whole list rather than off `missed`, which resets at
      // every hop and so loses any unplaceable job that came last.
      unplaced: steps.filter(function (s) { return !s.into; }).length
    };
  }

  /* --- the geocoder --------------------------------------------------------
   *
   * Nominatim, which is free, keyless and asks for at most one request a
   * second. That rate is kept deliberately rather than hopefully: a page that
   * hammers it gets the whole project blocked, and there is no hurry here.
   *
   * Answers are cached under the exact string searched, so the second run of a
   * week costs nothing and the driver can re-check a map without asking
   * anybody anything.
   *
   * Everything it needs from the outside is passed in — the clock, the sleep,
   * the fetch, the store. Not for purity: it is what lets the rate limit be
   * checked against a fake clock in a millisecond, and what lets two pages
   * share ONE limiter rather than each keeping its own and between them
   * sending two questions a second under a rule of one. */
  var GAP_MS = 1100;

  function Geocoder(opts) {
    opts = opts || {};
    this.hint = opts.hint || function () { return ''; };
    this.gap = typeof opts.gap === 'number' ? opts.gap : GAP_MS;
    this.now = opts.now || function () { return Date.now(); };
    this.sleep = opts.sleep || function (ms) {
      return new Promise(function (r) { setTimeout(r, ms); });
    };
    this.fetch = opts.fetch || function (url, init) {
      return fetch(url, init);
    };
    this.store = opts.store || null;   // { get(), set(obj) } — localStorage, or nothing
    this.cache = {};
    if (this.store) {
      try { this.cache = JSON.parse(this.store.get() || '{}') || {}; }
      catch (e) { this.cache = {}; }
    }
    // When the last question actually went out, so the rate limit is a
    // property of the GEOCODER rather than of one loop. It was a sleep at the
    // bottom of an asking loop, which is correct for one loop and wrong the
    // moment there are two: the places a box refuses are asked again in a
    // second walk, and the gap between the last question of the first and the
    // first question of the second was nobody's business. Measured against
    // the map suite's stub: 4ms, under a rule of one a second.
    this.lastAsk = 0;
  }

  /* The string actually searched for, in ONE place.
   *
   * It used to be built by hand in three — inside the lookup, in the estimate
   * of how many were left to do, and in the rate limit — and the third copy
   * was consulted at the wrong moment, which is how the rate limit came to
   * apply to nothing at all. A lookup writes its answer into the cache before
   * it returns, so a check made AFTER it always finds the key present and
   * always skipped the wait: six questions went out in 33ms under a rule of
   * one a second. */
  /* The question actually sent, and therefore half the cache key.
   *
   * The hint — the map page's "near" box — applies ONLY to a place with no
   * box around it. That is the case it exists for: a row whose car position
   * was never recorded gets no sixty-mile box, so nothing stops the geocoder
   * answering with a same-named street in another state, and typing "Georgia"
   * is how the driver says which one they meant.
   *
   * Applied to every lookup, as it was, it silently forked the cache. The
   * offers page passes no hint and this page passes whatever is in the box, so
   * one word typed here made every key on this page different from the same
   * place asked there — and both pages share one store. The lookups stopped
   * being shared, and the one-a-second rate limit got paid twice for places
   * already found.
   *
   * A boxed place does not need the hint: the box already says where to look,
   * and it says it more precisely than a town name. */
  Geocoder.prototype.queryFor = function (place, box) {
    // The public map is asked by the same rule as the NucBox: see searchText.
    var q = searchText(place);
    if (box) return q;
    var hint = (this.hint() || '').trim();
    return hint ? q + ', ' + hint : q;
  };

  /* The cache key. It has to carry the box: the same place asked inside a box
     and asked without one are two different questions with two different right
     answers, and storing the second under the first's key is how a good answer
     gets overwritten by a worse one. */
  Geocoder.prototype.keyFor = function (place, box) {
    return this.queryFor(place, box) + (box ? ' @' + box : '');
  };

  Geocoder.prototype.knows = function (place, box) {
    return Object.prototype.hasOwnProperty.call(this.cache,
                                                this.keyFor(place, box));
  };

  /* Kept, and merged into what is on the device NOW rather than over it.
   *
   * The cache is read once, in the constructor, and this used to write the
   * whole in-memory copy back on every answer. One page open, that is the same
   * thing. Two pages open — the map and the offers page, which is an ordinary
   * way to use this, and a PWA keeps them both alive — and it is not: each
   * holds a snapshot from the moment it loaded, and whichever answers last
   * writes its own over everything the other learned in between.
   *
   * What that costs is not a wrong answer, it is work. The addresses are gone,
   * nothing says so, and the next press pays the one-a-second rate limit again
   * for places that had already been found — which is precisely the cost the
   * anchor snapping above exists to remove.
   *
   * Re-read, merge, write. Everything the other page learned survives, and the
   * merged result is kept in memory too, so this page GETS the other's work
   * rather than only preserving it.
   *
   * Which side wins a key both hold is deliberately not a rule, because the
   * two cannot disagree: `lookup` answers from the cache without asking when
   * it already knows a key, so a page never produces a second answer for one.
   * A different box or a typed hint makes a different key, not a conflict. The
   * property that matters, and the one the check holds this to, is that no key
   * is lost — which both directions satisfy. A mutation swapping them survives
   * the suite, and that is honest rather than a gap: there is no input that
   * tells them apart.
   *
   * Not a lock, and it does not need to be: two writes racing still each
   * re-read first, so the loser has already merged the winner's entries or
   * will on its next answer. The failure this removes is systematic — one page
   * reliably clobbering the other — not a rare interleaving. */
  Geocoder.prototype.remember = function (key, value) {
    this.cache[key] = value;
    if (!this.store) return;
    try {
      var onDevice = {};
      try { onDevice = JSON.parse(this.store.get() || '{}') || {}; }
      catch (e) { onDevice = {}; }
      // The ONE key just answered, not every key this page happens to hold.
      //
      // Writing back the whole in-memory cache made any still-open page undo
      // "Forget lookups" on the next place it looked up. Measured: a panel with
      // five answers in memory, the desk page presses Forget and the device
      // empties, the panel answers one more place and all five are back on the
      // device — and a page opened after that believes them again. Which is the
      // one button that can throw away a bad geocode, defeated by the page the
      // driver has open in the car.
      //
      // The merge it was for still happens, because `onDevice` was just re-read
      // and is adopted below: this page still GETS the other page's work. What
      // it no longer does is push its own history back over a device that has
      // deliberately moved on.
      onDevice[key] = value;
      // Written first, adopted second, and the order is the whole of it. If the
      // store refuses — site data blocked, or a full quota — the throw skips
      // the line below and this page keeps the answers it has accumulated in
      // memory for the rest of the session. Adopting first would replace them
      // with a device snapshot that the write then failed to update, so every
      // answer would be dropped as soon as the next one arrived and a second
      // press would re-ask every place at a second apiece.
      this.store.set(JSON.stringify(onDevice));
      this.cache = onDevice;
    } catch (e) { /* full, or private mode */ }
  };

  Geocoder.prototype.forget = function () {
    this.cache = {};
    if (!this.store) return;
    try { this.store.clear(); } catch (e) { /* private mode */ }
  };

  /* Waiting BEFORE the request rather than after it drops the "except the last
     one" special case — there is no trailing wait to skip, because nothing
     waits except immediately before talking.

     ...and each caller waits for the one before it to have TALKED, not only
     for the clock. Asked by one walk at a time that is the same thing. Asked
     by two at once — live.html's card line and Map view share one NbxSearch
     (wayWalk there) — both read the same `lastAsk` before either set it, and
     both went out together. In turn, each goes `gap` after the last one went,
     however many are waiting. */
  Geocoder.prototype.paced = function (fn) {
    var self = this;
    var turn = (this.turn || Promise.resolve()).then(function () {
      var due = self.lastAsk + self.gap - self.now();
      return due > 0 ? self.sleep(due) : null;
    }).then(function () { self.lastAsk = self.now(); });
    this.turn = turn;
    return turn.then(function () { return fn(); });
  };

  /* "Nobody there" and "nobody answered" are different answers.
   *
   * This used to turn both into null, and `lookup` below then remembered that
   * null for ever — in localStorage, so across runs, across days, and on the
   * machine at home too. A hotspot that drops for four seconds part way
   * through a paced walk is the ordinary case in a car, and every place asked
   * inside that gap became a permanent "the geocoder could not find this":
   * never asked again, listed on the map page as a misread address, with the
   * only recovery being "Forget lookups", which throws away every good answer
   * as well.
   *
   * The rule is already written down forty lines below, for the Leaflet
   * loader: "A FAILED load is not kept. Being offline once is the ordinary
   * case here, and a page that remembered the failure would refuse to draw a
   * map for the rest of the session after one dead moment at a red light."
   * The geocoder did the opposite, and durably.
   *
   * So a transport failure THROWS and an empty answer returns null. Only the
   * second is a fact about the place. */
  Geocoder.prototype.ask = function (query, box) {
    var url = 'https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&q='
            + encodeURIComponent(query)
            + (box ? '&viewbox=' + encodeURIComponent(box) + '&bounded=1' : '');
    return this.fetch(url, { headers: { 'Accept': 'application/json' } })
      .then(function (r) {
        // A refusal is not an answer either. 429 and 403 are what Nominatim
        // sends a client it is throttling or has blocked, and caching those as
        // "no such place" would turn a bad minute into a permanent hole.
        if (!r.ok) throw new Error('geocoder said ' + (r.status || '?'));
        return r.json();
      })
      .then(function (hits) {
        var hit = hits && hits[0];
        return hit ? { lat: Number(hit.lat), lon: Number(hit.lon),
                       name: hit.display_name, kind: hit.type || '',
                       bounded: !!box } : null;
      });
  };

  Geocoder.prototype.lookup = function (place, box) {
    var self = this;
    var key = this.keyFor(place, box);
    if (Object.prototype.hasOwnProperty.call(this.cache, key)) {
      return Promise.resolve(this.cache[key]);
    }
    return this.paced(function () {
      return self.ask(self.queryFor(place, box), box);
    }).then(function (found) {
      // Only an answer that actually arrived is remembered. See ask().
      self.remember(key, found);
      return found;
    }, function () {
      // Could not ask. Not stored, so the next run asks again — and answered
      // as `undefined` rather than null, which is what lets a caller tell
      // "asked, nothing there" from "never got to ask". Everything that only
      // wants a pin treats both as falsy and is unaffected.
      return undefined;
    });
  };

  /* One paced walk over a list of places, in ONE place.
   *
   * The pacing used to be inline in the caller, and then a second, unpaced
   * request appeared for the places a box refused — which sent two questions
   * back to back under a rule of one a second. Measured against the map
   * suite's stub: 3ms apart. Being blocked by Nominatim would stop the map
   * working for everyone who pulls the repo, so there is exactly one loop that
   * talks to it and everything goes through this.
   *
   * `onward` is told what is done, what is left and how long that is likely to
   * take, so the page can say it without owning the arithmetic. */
  Geocoder.prototype.walk = async function (list, boxFor, into, onward) {
    var todo = list.filter(function (q) { return !this.knows(q, boxFor(q)); }, this);
    var left = todo.length, done = 0;
    for (var i = 0; i < list.length; i++) {
      var q = list[i];
      // Asked BEFORE the lookup. Afterwards the answer is already in the cache
      // and "did this use the network" can only be answered wrong.
      var wasKnown = this.knows(q, boxFor(q));
      var hit = await this.lookup(q, boxFor(q));          // eslint-disable-line no-await-in-loop
      into[q] = hit;
      done++;
      if (!wasKnown) left--;
      // Every place, not every third. How OFTEN to say something is the
      // caller's business; this loop only knows what happened.
      //
      // The `% 3` was calibrated for placeAll's whole-journal list, where it
      // is a sensible throttle. On the driving panel a decision asks about two
      // or three places, and `done % 3 === 0 || done === list.length` then
      // collapses to "once, at the end" — so a caller that wanted to draw each
      // pin as it landed was handed the whole set at once and could not.
      // Measured on the panel's own shapes: callbacks were [[2701ms, 3]] and
      // [[1602ms, 2]]; without the throttle they are [[502,1],[1603,2],
      // [2704,3],[3805,'wide']].
      //
      // Cost to placeAll, the only other caller: its `say` is one textContent
      // write, now once per second or so of paced waiting instead of once per
      // three, and N writes in one await-chain on a fully cached walk
      // (measured: 3 writes, 0ms, for 3 cached places).
      if (onward) {
        onward({ done: done, total: list.length, left: left,
                 seconds: Math.ceil(left * this.gap / 1000) });
      }
    }
    return into;
  };

  /* --- the NucBox, through this rig's own server ---------------------------
   *
   * server.js relays two questions to the NucBox at home (/api/nbx/search and
   * /api/nbx/route) and says whether either is set (/api/nbx). The browser
   * never talks to the NucBox itself. Nothing here is used unless the server
   * says the search is set, so a rig with neither setting draws exactly what
   * it drew before.
   *
   * No one-a-second rule: that is the public server's, and this one is the
   * driver's own. Still paced, at NBX_GAP_MS, so a page that one day loops by
   * mistake cannot flood a NucBox that is also serving the copy of the
   * journal. Counted off Map view's walk: a card with an order in the car
   * asks six questions — three places, and three routes: the detour's two
   * and the job's own leg (the held run, car -> its end, is the detour's
   * second, from the cache). With the order's restaurant still ahead it is
   * ten — four places, the detour's two a gap of the run (four), the run
   * itself, the job's leg — so the pacing costs that card nine gaps, 0.9 s,
   * and a few more for each further restaurant.
   *
   * Answers are kept in memory, keyed on the question actually sent. Not in
   * the device's store and not in /api/places: those hold the PUBLIC
   * geocoder's one-answer-per-string, and a pin chosen inside one card's disc
   * is a different answer to a different question.
   *
   * ...and a question already out is not sent again: a second asker gets the
   * first one's answer when it comes (`pending`). live.html asks the figure's
   * own questions for the card line as a card comes up (wayWalk) and Map view
   * asks the same ones, in the same words, if the driver opens it while
   * those are in flight. Kept only, the cache would have sent each of them
   * twice in that second; shared, a card costs the NucBox what Map view alone
   * cost it.
   *
   * ...and at most NBX_KEEP of them, the least recently asked going first,
   * as server.js keeps its own copy (nbxRemember, NBX_CACHE_MAX). They were
   * kept for the page's life, and the panel's page lives for the shift: a
   * route answer carries the road's shape, every card's walk asks new ones,
   * and nothing was ever let go. A hundred is the last ten cards' walks or
   * so (six to ten questions each, above), so coming back to a card asks
   * nobody anything, which is what the cache is for. */
  var NBX_GAP_MS = 100;
  var NBX_KEEP = 100;

  function NbxSearch(opts) {
    opts = opts || {};
    this.gap = typeof opts.gap === 'number' ? opts.gap : NBX_GAP_MS;
    this.now = opts.now || function () { return Date.now(); };
    this.sleep = opts.sleep || function (ms) {
      return new Promise(function (r) { setTimeout(r, ms); });
    };
    this.fetch = opts.fetch || function (u, init) { return fetch(u, init); };
    this.base = opts.base || '/api/nbx';
    // How long a distance band waits for its roads (band, BAND_WAIT_MS).
    if (typeof opts.bandWait === 'number') this.bandWait = opts.bandWait;
    this.cache = {};
    this.pending = {};
    this.lastAsk = 0;
  }

  // One limiter, the Geocoder's, at this object's own gap.
  NbxSearch.prototype.paced = Geocoder.prototype.paced;

  /* Ask, or say why not. Never rejects. Resolves:
       the answer        { ok, ... }, kept (the last NBX_KEEP); OSRM's
                         { noRoute } too (an answer about the points)
       { unreachable }   the server's `unreachable: true` (the NucBox did not
                         answer) or `configured: false` (none is set any
                         more), or this rig's server not answering at all —
                         the cases the page falls back to the public map for
       { refused }       anything else: the relay refused the question as
                         this page put it (a 400, a 404 for a path it does
                         not have). That is a bug here, not a NucBox that is
                         down, and is said as one rather than quietly asked
                         of the public map instead. */
  NbxSearch.prototype.get = function (path) {
    var self = this;
    if (Object.prototype.hasOwnProperty.call(this.cache, path)) {
      return Promise.resolve(this.keep(path, this.cache[path]));
    }
    if (Object.prototype.hasOwnProperty.call(this.pending, path)) return this.pending[path];
    var asked = this.ask(path);
    this.pending[path] = asked;
    // Gone once it settles, whatever it said: an answer is in the cache, and
    // a refusal is asked afresh next time, as it always was.
    return asked.then(function (got) {
      delete self.pending[path];
      return got;
    });
  };

  NbxSearch.prototype.ask = function (path) {
    var self = this;
    return this.paced(function () {
      return self.fetch(self.base + path, { headers: { 'Accept': 'application/json' } });
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (body) {
        if (r.ok && body && body.ok !== undefined) return self.keep(path, body);
        var why = (body && body.error) || ('the server said ' + r.status);
        if (body && (body.unreachable === true || body.configured === false)) {
          return { unreachable: why };
        }
        return { refused: why };
      });
    }, function (e) {
      return { unreachable: 'this rig\'s server did not answer (' + ((e && e.message) || e) + ')' };
    });
  };

  /* An answer kept, as the newest: moved to the end of the cache's order
     (a string key keeps its insertion order) and the oldest past NBX_KEEP
     let go. Returns the answer. */
  NbxSearch.prototype.keep = function (path, body) {
    delete this.cache[path];
    this.cache[path] = body;
    var keys = Object.keys(this.cache);
    for (var i = 0; i < keys.length - NBX_KEEP; i++) delete this.cache[keys[i]];
    return body;
  };

  /* One place, inside its disc: pickInDisc's answer, or { why: 'cross' },
     { why: 'unreachable', error } or { why: 'refused', error }.
     `opts.streets` is whether this rig's server has the NucBox's street
     index set (nbxSettings): with it a cross street is asked as a corner
     and a numberless street as its stretch; without it, as before. And
     `opts.car` is where the car is, for the point of a stretch nearest it
     (stretchInDisc). The card's town is never sent and never used. And
     `opts.place`, for the held order's end only, is the place the phone
     printed for its stop: asked by name when the door is not on the NucBox
     (placeSearch, pickPlace). */
  NbxSearch.prototype.place = function (place, disc, opts) {
    opts = opts || {};
    var plan = searchPlan(place);
    if (!plan) return Promise.resolve({ at: null, why: 'none', nearest: null, n: 0 });
    if (plan.kind === 'cross') {
      return opts.streets ? this.corner(plan, disc)
        : Promise.resolve({ at: null, why: 'cross', n: 0 });
    }
    if (plan.kind === 'street' && !plan.door && opts.streets && disc) {
      var self = this;
      // A street the index does not hold — a name outside the metro it was
      // cut to, or one with no drivable way of that name — is asked of the
      // search as it always was, under the same disc.
      return this.stretch(plan, disc, opts.car).then(function (res) {
        return res.why === 'nostreet' ? self.search(plan, disc) : res;
      });
    }
    var me = this;
    // ...and a door whose street as printed is not inside the disc is asked
    // ONCE more with its type word left out (streetRetry, retryWanted,
    // pickRetry): the server's own question for the held end, word for word,
    // so the two share its answer.
    var again = disc ? streetRetry(plan) : null;
    // ...and last, with the street index set, the door by the one street the
    // index says the name as read is (nameWanted, nameRetry; the 19 Oct night
    // fault), as the server asks it (searchHeldNamed).
    var byName = opts.streets && disc && plan.kind === 'street' && plan.door;
    var asked = this.search(plan, disc);
    // ...and a door whose street was found inside the disc and not the door,
    // once more with a directional inside its name written the other way
    // (dirRetry, dirWanted; the 20 Oct "Osbert West Tallett" fault), as the
    // server asks it for the held end and its pickups.
    var dir = disc ? dirRetry(plan) : null;
    if (dir) {
      asked = asked.then(function (res) {
        if (!dirWanted(res, res.seen && res.seen.hits, disc)) return res;
        return me.search(dir, disc).then(function (t) { return afterDir(res, t); });
      });
    }
    if (again || byName) {
      asked = asked.then(function (res) {
        var hits = res.seen && res.seen.hits;
        if (!retryWanted(res, hits, disc)) return res;
        var two = again ? me.search(again, disc) : Promise.resolve(null);
        return two.then(function (t) {
          return byName && nameWanted(res, hits, disc, t) ? me.named(plan, disc, res)
            : afterRetry(res, t);
        });
      });
    }
    // ...and a STORE's door none of those pinned, with the store's name
    // beside it (`opts.store`: the card's own pickup only, live.html) and the
    // street index set: its street printed short asked of the index, then
    // the door by the one full name, else the store by its name along that
    // street (storeTail, tailRetry, pickStoreAlong; the owner's snap of 2
    // Nov). The server's pickup search asks the same (pickupTail). Never a
    // dropoff: no `store` is ever given for one.
    var store = opts.store && opts.streets && disc && plan.kind === 'street' && plan.door
      ? storeQuery(opts.store) : null;
    if (store) {
      asked = asked.then(function (res) {
        return tailWanted(res) ? me.storeTail(plan, disc, store, res) : res;
      });
    }
    // ...and a door whose every question found NOTHING ('none'), with the
    // street index set, its street alone (streetArea; the owner's DoorDash
    // snap of 24 Oct): a rough area beside the refusal, or the refusal as
    // it was. The server asks the held end's the same (searchHeldStreetArea).
    if (opts.streets && disc && plan.kind === 'street' && plan.door) {
      asked = asked.then(function (res) {
        if (res.at || res.why !== 'none' || res.area) return res;
        return me.streetArea(plan, disc).then(function (a) {
          if (a) res.area = a;
          return res;
        });
      });
    }
    // ...and the held end's PLACE, the owner's rule of 17 Oct (pickPlace):
    // `opts.place` is the place the phone printed for the stop, given only
    // for the held order's end (live.html, askNucBox), and it is asked only
    // when the door search found the street and not the door, inside a disc.
    var named = opts.place && plan.kind === 'street' && plan.door && disc ? opts.place : null;
    if (!named) return asked;
    return asked.then(function (res) {
      if (res.why !== 'nodoor') return res;
      // ...the street's general area (withArea) kept beside the place's
      // refusal, as the server keeps it (endArea): the street is still
      // where the door is, near enough to route a trip to.
      return me.placeSearch(named, disc).then(function (p) {
        if (!p.at && !p.area && res.area && p.why !== 'unreachable' && p.why !== 'refused') {
          p.area = res.area;
        }
        return p;
      });
    });
  };

  /* The street of a door plan alone, of the street index (`whole`, the
     server's question for a court, searchHeldStreet), as a rough area
     (streetArea) or null — for any answer that is not one, too. */
  NbxSearch.prototype.streetArea = function (plan, disc) {
    var name = nameAsked(plan);
    if (!name || !disc) return Promise.resolve(null);
    return this.get('/whole?name=' + encodeURIComponent(name) + '&box='
                    + encodeURIComponent(discBox(disc))).then(function (body) {
      return nbxDown(body) ? null : streetArea(body, disc);
    });
  };

  /* The distance band for one stop (bandTarget, bandPick above): `q` the
     text searched, `res` its answer, `disc` its card's disc, `spec`
     bandTarget's, `pick` the placed pickup where `spec.from` is 'pickup',
     `budget` the walk's { left } road questions (BAND_CARD_ASKS), and
     `streets` whether the street index is set (a 'none' door's street is
     sampled only with it). Resolves the band's area or null, NEVER rejects,
     and never waits past BAND_WAIT_MS (`opts.bandWait`). Asks the relay's
     two-point route (road), as the detour does, through the cache: the
     relay has no table service, and ten two-point questions through the
     cache are what a cut list costs once. Router down or refusing, an origin
     moved past SNAP_MI to reach a road, a budget spent: null.
     ONE WAIT A WALK: the budget also keeps the time the walk's bands have
     spent waiting (`waited`, ms), and each waits only what is left of one
     BAND_WAIT_MS; one asked with none left asks nothing. Bands await one
     after another (a dropoff's is measured from the pickup's), so with a
     wait each a hanging router held the settled draw, and the card line's
     figure, several × BAND_WAIT_MS (review, 27 Oct). Only the bands' own
     waits count: a slow search between two bands spends none of it. */
  NbxSearch.prototype.band = function (q, res, disc, spec, pick, budget, streets) {
    var plan = searchPlan(q);
    if (!res || res.at || !disc || !spec || !plan || plan.kind !== 'street' || !plan.door) {
      return Promise.resolve(null);
    }
    var from = spec.from === 'pickup' ? pick : spec.from;
    if (!from || !isFinite(from.lat) || !isFinite(from.lon)) return Promise.resolve(null);
    var wait = typeof this.bandWait === 'number' ? this.bandWait : BAND_WAIT_MS;
    if (budget) {
      wait -= budget.waited > 0 ? budget.waited : 0;
      if (!(wait > 0)) return Promise.resolve(null);
    }
    var began = Date.now();
    var me = this;
    var c = bandCands(res);
    var got = c ? Promise.resolve(c)
      : res.why === 'none' && streets ? this.bandStreet(plan, disc) : Promise.resolve(null);
    var work = got.then(function (cands) {
      if (!cands || cands.length < 2 || cands.length > BAND_ASKS_MAX) return null;
      var asks = cands.length + (spec.less ? 1 : 0);
      if (budget) {
        if (!(budget.left >= asks)) return null;
        budget.left -= asks;
      }
      function mi(a, b) { return bandRoadMi(me, a, b); }
      return (spec.less ? mi(spec.less, from) : Promise.resolve(0)).then(function (before) {
        var target = spec.miles - before;
        if (!isFinite(before) || !(target > 0)) return null;
        return Promise.all(cands.map(function (p) { return mi(from, p); })).then(function (roads) {
          return bandPick(cands, roads, target, spec.upper, spec.said);
        });
      });
    }).catch(function () { return null; });
    return bandWaited(budget, wait, began, work);
  };

  /* A band's answer, or null once `wait` is spent, the time it took kept on
     the walk's `budget` (band above; guessHold below waits the same way). */
  function bandWaited(budget, wait, began, work) {
    return new Promise(function (resolve) {
      var done = false;
      // `atLeast`: a band given up on has spent ALL of its wait. Node's timer
      // can fire a millisecond before Date.now() says the wait is over, and
      // measured that way a hung band left "1 ms" of the walk's wait for the
      // next, which then asked the router too: the gate on 4b6e148 failed
      // mapview's "[band] a hanging router" with two bands asking, not one.
      var spent = function (atLeast) {
        if (budget) {
          budget.waited = (budget.waited > 0 ? budget.waited : 0)
            + Math.max(Date.now() - began, atLeast || 0);
        }
      };
      var t = setTimeout(function () {
        if (!done) { done = true; spent(wait); resolve(null); }
      }, wait);
      work.then(function (a) {
        if (done) return;
        done = true;
        clearTimeout(t);
        spent();
        resolve(a);
      });
    });
  }

  /* Road miles a to b for a band: NaN for no road or a candidate moved far
     to reach one (not kept); a throw for anything that makes it no band
     (the router down or refusing, the origin moved past SNAP_MI). */
  function bandRoadMi(me, a, b) {
    return me.road([a, b]).then(function (r) {
      if (r.why === 'noroute') return NaN;
      if (r.why || !Array.isArray(r.snaps) || r.snaps.length !== 2
          || !(typeof r.metres === 'number' && isFinite(r.metres))) throw r;
      if (!(r.snaps[0] / METRES_PER_MILE <= SNAP_MI)) throw r;
      return r.snaps[1] / METRES_PER_MILE <= SNAP_MI ? r.metres / METRES_PER_MILE : NaN;
    });
  }

  /* DoorDash's map label held to the card's miles (dashReach, guessCands,
     guessFit above): `q` the label, `res` its search's answer in `disc`
     (guessDisc), `spec` bandTarget(card, 'dropoff'), `pick` the placed store
     (from which R is measured), `budget` the walk's road questions and wait,
     shared with the bands. Resolves guessFit's answer — { at } or { none } —
     or null where it cannot measure (above), NEVER rejects, and never waits
     past what is left of BAND_WAIT_MS. */
  NbxSearch.prototype.guessHold = function (q, res, disc, spec, pick, budget) {
    var plan = searchPlan(q);
    var ok = function (p) { return !!p && isFinite(p.lat) && isFinite(p.lon); };
    if (!res || !disc || !spec || !ok(spec.less) || spec.from !== 'pickup' || !ok(pick)
        || !plan || plan.kind !== 'street') return Promise.resolve(null);
    var cands = guessCands(res, disc, plan);
    if (!cands.length) return Promise.resolve(null);
    var wait = typeof this.bandWait === 'number' ? this.bandWait : BAND_WAIT_MS;
    if (budget) {
      wait -= budget.waited > 0 ? budget.waited : 0;
      if (!(wait > 0)) return Promise.resolve(null);
    }
    // ...one road question for R, then one a candidate near enough.
    if (budget) {
      if (!(budget.left >= 1)) return Promise.resolve(null);
      budget.left -= 1;
    }
    var began = Date.now();
    var me = this;
    var work = bandRoadMi(me, spec.less, pick).then(function (before) {
      var reach = dashReach(spec.miles, before);
      if (!reach || !(reach.miles > 0)) return null;
      // ...a straight line past R and its slack is refused unasked.
      var near = cands.map(function (c, i) { return crowMiles(pick, c) <= reach.hi ? i : -1; })
        .filter(function (i) { return i >= 0; }).slice(0, BAND_ASKS_MAX);
      if (budget) {
        if (!(budget.left >= near.length)) return null;
        budget.left -= near.length;
      }
      return Promise.all(near.map(function (i) { return bandRoadMi(me, pick, cands[i]); }))
        .then(function (got) {
          var roads = cands.map(function () { return NaN; });
          near.forEach(function (i, k) { roads[i] = got[k]; });
          return guessFit(cands, roads, reach);
        });
    }).catch(function () { return null; });
    return bandWaited(budget, wait, began, work);
  };

  /* A door plan's street as points along it inside the disc (bandSamples),
     of the street index's stretch in the disc's box (cut at its edge, sent
     whatever its length, unlike `whole`): null where the index reads two
     names, holds none, or cut the stretch at its cap. */
  NbxSearch.prototype.bandStreet = function (plan, disc) {
    var name = nameAsked(plan);
    if (!name || !disc) return Promise.resolve(null);
    return this.get('/stretch?name=' + encodeURIComponent(name) + '&box='
                    + encodeURIComponent(discBox(disc))).then(function (body) {
      if (nbxDown(body) || !Array.isArray(body.names) || body.names.length !== 1 || body.cutAt) {
        return null;
      }
      return bandSamples(body.lines, disc, BAND_ASKS_MAX, body.names[0]);
    });
  };

  /* The door by the ONE street the street index says the name as read is
     (nameRetry), inside the disc (pickNamed); `first` is the door search's
     own answer, which stands when the index names no one street, does not
     answer, or the door is not found — never the public map, whatever the
     index said: a door asked by a guessed name is the NucBox's or none.
     A door found this way carries the street it was found by (`asked`). */
  NbxSearch.prototype.named = function (plan, disc, first) {
    var me = this;
    var path = '/named?name=' + encodeURIComponent(nameAsked(plan) || '')
             + '&box=' + encodeURIComponent(discBox(disc));
    if (!nameAsked(plan)) return Promise.resolve(first);
    return this.get(path).then(function (body) {
      var p2 = nbxDown(body) ? null : nameRetry(plan, body);
      if (!p2) return first;
      return me.search(p2, disc).then(function (two) {
        var res = afterRetry(first, two);
        if (res === two) res.asked = p2.street;
        return res;
      });
    });
  };

  /* A store's door the door search did not pin (`first`, its answer), by its
     street printed short (tailAsked, the index's /tail in the disc's box):
     the door by the ONE full name the index knows by the tail (tailRetry,
     held to that street), else the store `store` (storeQuery's words) by
     its name along the street (pickStoreAlong). `first` stands — its
     refusal, its `seen`, its area — whenever neither pins, or the index or
     the search does not answer: never the public map. A pin found this way
     says how (`by: 'store'`, or `asked` the full name for the door). */
  NbxSearch.prototype.storeTail = function (plan, disc, store, first) {
    var me = this;
    var name = tailAsked(plan);
    if (!name) return Promise.resolve(first);
    var box = encodeURIComponent(discBox(disc));
    return this.get('/tail?name=' + encodeURIComponent(name) + '&box=' + box).then(function (ans) {
      if (nbxDown(ans) || !(ans.among > 0)) return first;
      var p2 = tailRetry(plan, ans);
      var door = p2 ? me.search(p2, disc) : Promise.resolve(null);
      return door.then(function (two) {
        if (two && two.at) {
          two.asked = p2.street;
          return two;
        }
        var near = alongBox(ans, disc);
        if (!near) return first;
        return me.get('/search?q=' + encodeURIComponent(store) + '&viewbox='
                      + encodeURIComponent(near))
          .then(function (body) {
            if (nbxDown(body)) return first;
            var res = pickStoreAlong(body.hits, disc, store, ans, body.cutAt);
            if (!res.at) return first;
            res.seen = { hits: pointsAmong(body.hits), door: null };
            return res;
          });
      });
    });
  };

  /* A DoorDash card's stores AFTER its first (cardStores' [{q, name, n}]),
     for Map view's preview: each by its printed door in the card's disc, AND
     with its own store's name beside the door (`store`), so a door printed
     short gets the same door-then-name-along-its-street questions the card's
     first store gets (storeTail, pickStoreAlong) — the rule word for word,
     its refusals too: two places of the name along the street, or a list cut
     at the limit, are no pin. Each store is asked on its own, whatever the
     one before it came to. Until 2 Dec the preview asked them only once the
     first store was placed and never with a name (the AUDITS-DONE entry of
     the pill in the black mount, its last part: both stores of a real
     two-store card said "street found, not that door" over full doors). The
     server already asked each with its name (pickupAsks, searchCardEarly),
     so these are its questions, answered from its cache.
     Bounded: one place() a store, and nothing more is asked once the NucBox
     is out of reach (one dead NucBox is not a timeout a store, as askNucBox
     has it). Resolves [{n, name, q, at}] in the card's order, `at` the
     door's pin or its answers' area (dropPoint) or null; null once
     `opts.gone()` says the walk was left. Drawing only, as before. */
  NbxSearch.prototype.storePins = function (list, disc, opts) {
    opts = opts || {};
    var me = this, marks = [], down = false;
    var stores = Array.isArray(list) ? list : [];
    var gone = function () { return !!(opts.gone && opts.gone()); };
    var step = function (i) {
      if (gone()) return Promise.resolve(null);
      if (i >= stores.length) return Promise.resolve(marks);
      var st = stores[i] || {};
      var q = typeof st.q === 'string' && st.q ? st.q : null;
      var mark = { n: st.n, name: st.name || null, q: q, at: null };
      marks.push(mark);
      if (!q || !disc || down) return step(i + 1);
      return me.place(q, disc, { streets: !!opts.streets, car: opts.car || null,
                                 store: typeof st.name === 'string' && st.name ? st.name : null })
        .then(function (res) {
          if (res && res.why === 'unreachable') down = true;
          mark.at = dropPoint(res);
          return step(i + 1);
        });
    };
    return step(0);
  };

  /* A place by its name, inside the disc (pickPlace): Nominatim's free-text
     search with the place alone, the town never sent, as the server's own
     search of the held end asks it (searchHeldEnd) — one question, so the two
     share the server's cache. */
  NbxSearch.prototype.placeSearch = function (place, disc) {
    var q = placeQuery(place);
    if (!q) return Promise.resolve({ at: null, why: 'noplace', n: 0 });
    var path = '/search?q=' + encodeURIComponent(q) + '&viewbox='
             + encodeURIComponent(discBox(disc));
    return this.get(path).then(function (body) {
      var down = nbxDown(body);
      if (down) return down;
      var res = pickPlace(body.hits, disc, place, body.cutAt);
      res.seen = { hits: pointsAmong(body.hits), door: null };
      return res;
    });
  };

  // A refusal from the relay, or null when `body` is an answer.
  function nbxDown(body) {
    if (body.unreachable) return { at: null, why: 'unreachable', error: body.unreachable };
    if (body.refused) return { at: null, why: 'refused', error: body.refused };
    return null;
  }

  /* Where the two streets of a corner meet, inside the disc, chosen by
     pickInDisc as any other candidates are: one meeting inside, or several
     that are one place (AGREE_MI — a dual carriageway's corners the index
     did not already join), is the pin; meetings that are not one place are
     `corners`, none inside is `nomeet` with how far the nearest was, and a
     name the index does not hold at all is `nostreet`. */
  NbxSearch.prototype.corner = function (plan, disc) {
    if (!plan.a) return Promise.resolve({ at: null, why: 'notwo', n: 0 });
    var box = discBox(disc);
    var path = '/cross?a=' + encodeURIComponent(plan.a) + '&b=' + encodeURIComponent(plan.b)
             + (box ? '&box=' + encodeURIComponent(box) : '');
    return this.get(path).then(function (body) {
      var down = nbxDown(body);
      if (down) return down;
      if (!body.a.names.length || !body.b.names.length) return { at: null, why: 'nostreet', n: 0 };
      var called = body.a.names[0] + ' & ' + body.b.names[0];
      function meetsOf() {
        return body.meets.map(function (m) {
          return { lat: m.lat, lon: m.lon, spanM: m.spanM, name: called };
        });
      }
      // Every meeting the index sent, kept beside the answer for Map view to
      // draw (`seen`, see located): the same list, never asked for again.
      if (body.cutAt) {
        return { at: null, why: 'capped', n: body.cutAt,
                 seen: { hits: pointsAmong(body.meets ? meetsOf() : []), corner: true } };
      }
      var meets = meetsOf();
      var seen = { hits: pointsAmong(meets), corner: true };
      var res = pickInDisc(meets, disc, plan, null);
      if (res.why === 'several') res.why = 'corners';
      else if (res.why === 'none') res.why = 'nomeet';
      res.seen = seen;
      return cornerArea(res, meets, disc);
    });
  };

  /* A corner whose two streets did not give one meeting in the disc, routed
     to EITHER street (routeLadder's 'street' rung; the owner, 21 Oct): the
     first street's stretch (stretchInDisc, the point nearest the car), else
     the second's. Its point carries `street: true`, so routeRung says
     "route to street, not door". Drawing only: never a pin, never posted. A
     plan that is no corner of two names is { at: null, why: 'notwo' }. */
  NbxSearch.prototype.cornerStreet = function (plan, disc, car) {
    if (!plan || plan.kind !== 'cross' || !plan.a || !plan.b || !disc) {
      return Promise.resolve({ at: null, why: 'notwo', n: 0 });
    }
    var me = this;
    function one(name) {
      return me.stretch({ kind: 'street', street: name, door: false, house: null }, disc, car);
    }
    function marked(res) {
      if (res.at) res.at = Object.assign({}, res.at, { street: true });
      return res;
    }
    return one(plan.a).then(function (a) {
      return a.at ? marked(a) : one(plan.b).then(marked);
    });
  };

  /* A numberless street as its stretch inside the disc (stretchInDisc), or
     `nostreet` for a name the index does not hold, or `long` for a stretch
     the NucBox would not send whole. */
  NbxSearch.prototype.stretch = function (plan, disc, car) {
    var path = '/stretch?name=' + encodeURIComponent(plan.street)
             + '&box=' + encodeURIComponent(discBox(disc));
    return this.get(path).then(function (body) {
      var down = nbxDown(body);
      if (down) return down;
      if (!body.names.length) return { at: null, why: 'nostreet', n: 0 };
      // Refused as too long to judge. Nothing of it to draw: past its cap
      // the index sends no lines at all (streets.js stretch).
      if (body.cutAt) return { at: null, why: 'long', n: body.cutAt };
      var res = stretchInDisc(body.lines, disc, car, body.names[0]);
      res.seen = { lines: body.lines };
      return res;
    });
  };

  // Nominatim, inside the disc: the search this page always made.
  NbxSearch.prototype.search = function (plan, disc) {
    var box = discBox(disc);
    var path = '/search?' + (plan.kind === 'name' ? 'q=' + encodeURIComponent(plan.q)
                                                  : 'street=' + encodeURIComponent(plan.street))
             + (box ? '&viewbox=' + encodeURIComponent(box) : '');
    return this.get(path).then(function (body) {
      var down = nbxDown(body);
      if (down) return down;
      // A retried door (streetRetry) is held to its street (pickRetry).
      var res = (plan.retry ? pickRetry : pickInDisc)(body.hits, disc, plan, body.cutAt);
      // What the NucBox answered, beside what was chosen from it, for Map view
      // to draw — and the door asked for, so a street answered for a door is
      // drawn as what it is (located).
      res.seen = { hits: pointsAmong(body.hits), door: plan.door ? plan.house : null };
      return res;
    });
  };

  /* Road metres along points [{lat, lon}, ...], how far OSRM moved each
     point to reach a road, and the road's shape as [[lat, lon], ...] to draw
     ({ metres, snaps, line }; `line` null from a server from before it, or
     when the router's shape was not one — server.js nbxLine), or { why } —
     never minutes: server.js drops OSRM's duration before it reaches a
     page. */
  NbxSearch.prototype.road = function (points) {
    var path = '/route?points=' + points.map(function (p) {
      return Number(p.lon).toFixed(5) + ',' + Number(p.lat).toFixed(5);
    }).join(';');
    return this.get(path).then(function (body) {
      if (body.unreachable) return { why: 'unreachable', error: body.unreachable };
      if (body.refused) return { why: 'refused', error: body.refused };
      if (body.noRoute) return { why: 'noroute', error: body.error };
      return { metres: body.metres, snaps: body.snaps,
               line: Array.isArray(body.line) && body.line.length >= 2 ? body.line : null };
    });
  };

  /* The road along a run of points to DRAW — the held order's car, its
     pickups, its end — as [[lat, lon], ...], or null, and null is the
     straight line the map always drew. The relay routes two or three points
     a question, so a longer run is asked in pieces of three that share their
     ends (car, A, B, then B, C, end...), every piece asked as the page
     always asks, through the cache. Null when any piece has no road or no
     shape, or moved a point past SNAP_MI to reach one: that road starts
     somewhere else, and a straight line does not pretend to be a road. No
     figure comes of it: the caption's one road figure is detour's. */
  NbxSearch.prototype.runLine = function (points) {
    var pts = (points || []).filter(function (p) {
      return p && isFinite(p.lat) && isFinite(p.lon);
    });
    if (pts.length < 2) return Promise.resolve(null);
    var pieces = [];
    for (var i = 0; i < pts.length - 1; i += 2) pieces.push(pts.slice(i, i + 3));
    var self = this;
    return Promise.all(pieces.map(function (piece) { return self.road(piece); }))
      .then(function (got) {
        var line = [];
        for (var k = 0; k < got.length; k++) {
          var g = got[k];
          if (g.why || !g.line || !Array.isArray(g.snaps)
              || !(Math.max.apply(null, g.snaps) / METRES_PER_MILE <= SNAP_MI)) return null;
          line = line.concat(k ? g.line.slice(1) : g.line);
        }
        return line;
      });
  };

  /* The router's drive seconds between every two of `points` (OSRM's table
     service, relayed by server.js as /api/nbx/table), for the planner's
     fastest order (fastestOrder) and nothing else: { seconds } — a square
     matrix, row i the drive from points[i] — or { why }. The relay checks
     the shape; a hole (OSRM's null for a point it could not reach) is left
     for fastestOrder to refuse. Through the cache like every question. */
  NbxSearch.prototype.table = function (points) {
    var path = '/table?points=' + points.map(function (p) {
      return Number(p.lon).toFixed(5) + ',' + Number(p.lat).toFixed(5);
    }).join(';');
    return this.get(path).then(function (body) {
      if (body.unreachable) return { why: 'unreachable', error: body.unreachable };
      if (body.refused) return { why: 'refused', error: body.refused };
      if (!Array.isArray(body.seconds) || body.seconds.length !== points.length) {
        return { why: 'shape' };
      }
      return { seconds: body.seconds };
    });
  };

  var METRES_PER_MILE = 1609.344;

  /* How far OSRM may move a point to reach a road before the road figure is
     not about that point: a fifth of a mile, AGREE_MI — the distance within
     which this file already calls two answers one place. A pin moved farther
     than that is routed from somewhere else (the far side of a mall, the
     motorway beside a field). Chosen, not measured, the same as AGREE_MI. */
  var SNAP_MI = AGREE_MI;

  /* How far below zero the road detour may come before it is not believed.
     OSRM routes the FASTEST road, not the shortest, so car -> pickup -> end
     can come out shorter in miles than the car -> end it chose: the pickup
     pulled it onto a shorter, slower road, and "on your way" would hide a
     real detour (in time, which this panel may not state). A pickup on the
     very road OSRM chose direct gives the same metres both ways, so the only
     slack needed is the panel's own rounding: anything above -0.05 mi is
     "0.0" to one decimal, which is what the figure is written to. */
  var ROAD_SAME_MI = 0.05;

  /* The detour by road: car -> pickup -> where the order in the car is
     going, less car -> that end. The same three points and the same
     subtraction as detour() above, and nothing else: no minutes (a distance
     turned into time is a pace — Settled), and never a route through where
     the new job ends (Settled). Resolves { miles } or { why }:
       'snap'        a point was moved more than SNAP_MI to reach a road
       'otherroads'  the figure came out below -ROAD_SAME_MI (see above)
     besides the road's own unreachable / refused / noroute.

     With `stops` — the held order's pickups still ahead, detourThrough's —
     it is detourThrough by road: the run car -> stops -> end, the new
     pickup in the best of its gaps, less the run without it. Asked gap by
     gap, as the question above is for the one gap there is with no stops:
     road(prev, pickup, next) less road(prev, next), each a question the
     relay takes (three points at most). So the run without the new pickup is
     road(car, stop) + ... + road(last stop, end), every held stop an END of
     its question, and every run with it is that same sum with one leg
     replaced: the legs the two share are the same questions, asked once and
     answered from the cache, and cancel exactly. Not runLine's pieces of
     three (car, stop, end as one question): OSRM's car profile goes on
     through a point in the middle of a route rather than turning round at it
     (continue_straight, the profile's default — OSRM's documentation, not
     measured on the NucBox), so a held stop in the middle of one question
     and at the end of another can be two different roads, and the
     difference would be partly that. Every gap's figure must stand —
     any refusal in any of them refuses the whole, since the best of the
     ones that answered may not be the best. The line to draw is the chosen
     gap's own road, prev -> pickup -> next, and `gap` which gap it is
     (detourThrough's index), for Map view to number the stops in the order
     the car would call at them (stopOrder). */
  NbxSearch.prototype.detour = function (from, via, to, stops) {
    var run = [from].concat(stops || [], [to]);
    if (!via || run.some(function (p) { return !p; })) return Promise.resolve({ why: 'missing' });
    var self = this;
    var best = null;
    // One gap, its two questions in turn, as this always asked them: a gap
    // whose road through the pickup is refused asks nothing more.
    function gap(i) {
      var prev = run[i], next = run[i + 1];
      return self.road([prev, via, next]).then(function (by) {
        if (by.why) return by;
        return self.road([prev, next]).then(function (direct) {
          if (direct.why) return direct;
          // Five snaps, one per point asked; server.js answers no route
          // without them, so a short list is a server from before this.
          var snaps = (by.snaps || []).concat(direct.snaps || []);
          if (snaps.length !== 5) {
            return { why: 'unreachable', error: 'the router did not say how far it moved each point' };
          }
          if (!(Math.max.apply(null, snaps) / METRES_PER_MILE <= SNAP_MI)) return { why: 'snap' };
          var miles = (by.metres - direct.metres) / METRES_PER_MILE;
          // ...and the road prev -> pickup -> next to draw, when the router
          // sent its shape (null otherwise: drawn straight, as before).
          if (best === null || miles < best.miles) {
            best = { miles: miles, line: by.line || null, gap: i };
          }
          return null;
        });
      });
    }
    var chain = Promise.resolve(null);
    run.slice(1).forEach(function (p, i) {
      chain = chain.then(function (no) { return no || gap(i); });
    });
    return chain.then(function (no) {
      if (no) return no;
      if (best.miles < -ROAD_SAME_MI) return { why: 'otherroads' };
      // Only with a figure: every refusal above is a road the caption does
      // not vouch for, and is drawn as the straight line it always was.
      return best;
    });
  };

  /* The same with TWO orders in the car: detour() by road through each run
     heldRuns gave (`runs`, each [point, ...] ending in its last end, the
     ends before it held stops), one after another, and one answer only
     where the runs agree (oneAnswer, the street-stretch rule). Every
     question is still detour()'s — two or three points through the relay,
     the legs the runs share asked once and answered from the cache. Road
     miles and nothing else. Resolves { miles, hi, line, gap } — `miles` the
     least, `hi` the most, `line` the least's run's chosen gap to draw,
     `gap` which gap of that run it is and `run` which run (not the first
     run's, which drew a leg the figure never went through: detourOrders) — or
     { why }: any run's refusal, which refuses the whole as any gap's does
     in detour(), or 'order' where the runs give two answers, the order of
     the stops deciding which and nobody knowing the order. */
  NbxSearch.prototype.detourOrders = function (from, via, runs) {
    var self = this;
    if (!runs || !runs.length) return Promise.resolve({ why: 'missing' });
    var got = [];
    var chain = Promise.resolve(null);
    runs.forEach(function (r) {
      chain = chain.then(function (no) {
        if (no) return no;
        var pts = r || [];
        return self.detour(from, via, pts[pts.length - 1], pts.slice(0, -1)).then(function (d) {
          if (d.why) return d;
          got.push(d);
          return null;
        });
      });
    });
    return chain.then(function (no) {
      if (no) return no;
      var miles = got.map(function (d) { return d.miles; });
      var lo = Math.min.apply(null, miles), hi = Math.max.apply(null, miles);
      if (!oneAnswer(lo, hi)) return { why: 'order' };
      var least = miles.indexOf(lo);
      return { miles: lo, hi: hi, line: got[least].line || null, gap: got[least].gap,
               run: least };
    });
  };

  /* Whether this rig's server has the NucBox set, as { search, route,
     streets }; all false when it says so, when it is a server from before
     this existed, or when it cannot be reached. Asked once per walk — Map
     view's at the press, the card line's as a card comes up — and once as
     live.html loads. A question to this rig's own server, never the NucBox. */
  function nbxSettings(fetchFn) {
    var f = fetchFn || function (u) { return fetch(u); };
    return Promise.resolve().then(function () { return f('/api/nbx'); })
      .then(function (r) { return r.ok ? r.json() : {}; })
      .then(function (b) {
        return { search: !!(b && b.search), route: !!(b && b.route),
                 streets: !!(b && b.streets) };
      }, function () { return { search: false, route: false, streets: false }; });
  }

  /* How map.html found one place, for its pin: `point` the answer, `how` the
   * walk's `asked` entry for it. map.html asks the PUBLIC geocoder for one
   * answer a place, inside a box round where the car was when the rows naming
   * it came up (boxAround, anchorFor) — never a card's disc, and there is no
   * candidate list behind its pin to draw. So what it can show of how a place
   * was found is that box, and whether the box found it:
   *
   *   { outside: false, line }  found inside its box, or asked with none
   *   { outside: true,  line }  the box found nothing, it was asked wide, and
   *                             the answer is outside the box — the case the
   *                             box exists to refuse, drawn ringed (map.html)
   *
   * The box is said as it was searched: boxAround widens BOX_MILES by half a
   * grid step and centres it on the grid point nearest the car, so "the 60
   * mi box" was not the box. Its size in miles is read off the box itself,
   * north–south and east–west (at its middle latitude).
   *
   * A box found nothing and the wide answer is inside it is possible (a
   * bounded search and an unbounded one rank differently) and is said as
   * asked wide, not as outside. Null for a place this walk did not ask. */
  function howFound(point, how) {
    if (!point || !how) return null;
    if (!how.box) {
      return { outside: false,
               line: 'asked with no box — no row naming it knows where the car was' };
    }
    var b = how.box.split(',').map(Number);   // left, top, right, bottom
    var ns = Math.abs(b[1] - b[3]) * 69.0;
    var ew = Math.abs(b[2] - b[0]) * 69.0 * Math.cos((b[1] + b[3]) / 2 * Math.PI / 180);
    var miles = 'box searched round where the car was, ' + Math.round(ns)
              + ' mi north–south by ' + Math.round(ew) + ' east–west';
    if (!how.wide) return { outside: false, line: 'found inside the ' + miles };
    var outside = !(point.lon >= Math.min(b[0], b[2]) && point.lon <= Math.max(b[0], b[2])
                    && point.lat >= Math.min(b[1], b[3]) && point.lat <= Math.max(b[1], b[3]));
    return { outside: outside,
             line: 'nothing inside the ' + miles + ', so asked without it'
                   + (outside ? ' — and found outside it' : '') };
  }

  /* Every place in one range, looked up near where the car was, judged, and
   * handed back ready to draw. The whole run, with no DOM in it.
   *
   * `say` is handed each step's wording rather than the page polling for it,
   * because the estimates are arithmetic over the rate limit and the cache and
   * belong next to both. */
  async function placeAll(offers, geo, say, opts) {
    opts = opts || {};
    say = say || function () {};
    var jobs = jobsIn(offers);
    var distinct = placesIn(jobs);
    // The box each place will be searched inside, worked out once.
    var boxes = {};
    distinct.forEach(function (q) {
      boxes[q] = boxAround(anchorFor(offers, q), opts.boxMiles);
    });
    var anchored = distinct.filter(function (q) { return !!boxes[q]; }).length;
    var fresh = distinct.filter(function (q) { return !geo.knows(q, boxes[q]); });
    say(distinct.length + ' distinct places, ' + anchored + ' searched near '
        + 'where you were, ' + fresh.length + ' to look up'
        + (fresh.length ? ' (about ' + Math.ceil(fresh.length * geo.gap / 1000) + 's)'
                        : ' — all remembered'));

    var found = {};
    function progress(note) {
      return function (p) {
        say(note + ' ' + p.done + ' of ' + p.total
            + (p.left > 0 ? ' — about ' + p.seconds + 's left' : ''));
      };
    }

    await geo.walk(distinct, function (q) { return boxes[q]; }, found,
                   progress('looked up'));

    /* Places a box refused, asked again without one.
     *
     * A box is a claim that the answer is within sixty miles of where the car
     * was, and almost every empty answer means the address was misread badly
     * enough that nothing near the driver matches — which is worth knowing and
     * is what the "could not find" list is for. But it can also be a genuinely
     * distant one, and a pin LOST to a feature meant to gain pins is the wrong
     * trade. So they are asked wide, through the same paced walk, and what
     * comes back is judged by the stray test like everything else.
     *
     * Only the ones that had a box AND came back empty, so the cost is
     * proportional to the problem rather than to the size of the journal. */
    var refused = distinct.filter(function (q) { return boxes[q] && !found[q]; });
    if (refused.length) {
      say(refused.length + ' were not found near you — asking again without '
          + 'the box (about ' + Math.ceil(refused.length * geo.gap / 1000) + 's)');
      await geo.walk(refused, function () { return null; }, found,
                     progress('asked wide'));
    }

    var strays = straysAmong(found, opts.farMiles);
    var placed = judge(jobs, found, strays);

    // How each place was asked, kept for the drawing (howFound): the box it
    // was searched in and whether that box found nothing so it was asked
    // wide. What this walk already decided, and no question more.
    var asked = {};
    distinct.forEach(function (q) {
      asked[q] = { box: boxes[q], wide: refused.indexOf(q) >= 0 };
    });

    // Out of the offers that named BOTH ends, which are the only ones that
    // could ever be drawn end to end. Counting against everything that named
    // anywhere would fold "the card never said where this went" into the same
    // figure as "the geocoder got it wrong", and those are different problems
    // with different answers.
    var couldDraw = jobs.filter(function (o) { return o.pickup && o.dropoff; }).length;
    var drawn = placed.filter(function (p) {
      return p.from && p.to && !accused(p);
    }).length;
    return { placed: placed, strays: strays, found: found, distinct: distinct,
             asked: asked, couldDraw: couldDraw, drawn: drawn,
             done: drawn + ' of ' + couldDraw + ' drawn end to end' };
  }

  /* --- dusk and dawn at the fix ---------------------------------------------
   *
   * The driving panel dims after civil dusk (live.html, nightFor), because a
   * full-brightness panel in a dark car is a lamp pointed at the driver. When
   * that is decided from the position and the date with no network: NOAA's
   * general solar position (the fractional-year series for the declination
   * and the equation of time), solved for the sun six degrees below the
   * horizon, which is civil twilight. Twice round, so the declination and
   * the equation of time are taken at the moment found rather than at noon.
   *
   * The DAY is the solar day at that longitude, not the UTC date: Solvane's
   * summer dusk is 01:20 UTC, so a UTC date would have called 20:30 EDT
   * night (dawn of the next UTC day still ahead). Measured against the
   * published tables in tests/mapview.test.js: within a minute in Solvane.
   *
   * Not a figure on the panel and not from a lookup — the header's rule is
   * about places; this is the sun at a fix the rig already has.
   *
   * Answers { dawn, dusk } in epoch ms, or { always: 'day' | 'night' } where
   * the sun does not cross six degrees below on that day (far north in June
   * or December); null for a position or a time that is not one. */
  var TWILIGHT_ZENITH = 96;
  var DAY_MS = 86400000;

  function civilTwilight(lat, lon, when) {
    if (typeof lat !== 'number' || typeof lon !== 'number' || !isFinite(lat)
        || !isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180
        || typeof when !== 'number' || !isFinite(when)) return null;
    var rad = Math.PI / 180;
    // Midnight UTC of the solar day `when` falls in, at this longitude.
    var base = Math.floor((when + lon / 15 * 3600000) / DAY_MS) * DAY_MS;
    var year = new Date(base).getUTCFullYear();
    var y0 = Date.UTC(year, 0, 1);
    var days = ((year % 4 === 0 && year % 100 !== 0) || year % 400 === 0) ? 366 : 365;
    var sun = function (ms) {
      var g = 2 * Math.PI / days * ((ms - y0) / DAY_MS);
      return {
        eq: 229.18 * (0.000075 + 0.001868 * Math.cos(g) - 0.032077 * Math.sin(g)
                      - 0.014615 * Math.cos(2 * g) - 0.040849 * Math.sin(2 * g)),
        dec: 0.006918 - 0.399912 * Math.cos(g) + 0.070257 * Math.sin(g)
             - 0.006758 * Math.cos(2 * g) + 0.000907 * Math.sin(2 * g)
             - 0.002697 * Math.cos(3 * g) + 0.00148 * Math.sin(3 * g) };
    };
    var always = null;
    var edge = function (side) {
      // First guess: six hours either side of solar noon.
      var ms = base + (720 - 4 * lon + side * 360) * 60000;
      for (var i = 0; i < 2; i++) {
        var s = sun(ms);
        var c = Math.cos(TWILIGHT_ZENITH * rad) / (Math.cos(lat * rad) * Math.cos(s.dec))
          - Math.tan(lat * rad) * Math.tan(s.dec);
        // Past 1, the sun never climbs to six below: night all day. Past -1,
        // it never sinks to it: day all day.
        if (c > 1) { always = 'night'; return null; }
        if (c < -1) { always = 'day'; return null; }
        ms = base + (720 - 4 * (lon - side * Math.acos(c) / rad) - s.eq) * 60000;
      }
      return ms;
    };
    var dawn = edge(-1), dusk = edge(1);
    return always ? { always: always } : { dawn: dawn, dusk: dusk };
  }

  /* Night or day at `when`, at the first of `fixes` that is a position — the
   * newest fix first, then the last one this page saw — or day when there is
   * none, or when the clock is not a clock (a Pi with no RTC boots in 1970;
   * `clockFrom` is the floor below which a time is not believed). Day is the
   * side that cannot hide anything: a lit panel at night is glare, a dimmed
   * one in sunlight is a panel that cannot be read. */
  function nightFor(fixes, when, clockFrom) {
    if (typeof when !== 'number' || !(when >= (clockFrom || 0))) return false;
    for (var i = 0; i < (fixes || []).length; i++) {
      var f = fixes[i];
      var t = f ? civilTwilight(f.lat, f.lon, when) : null;
      if (!t) continue;
      if (t.always) return t.always === 'night';
      return when < t.dawn || when >= t.dusk;
    }
    return false;
  }

  /* --- the library itself --------------------------------------------------
   *
   * Leaflet is fetched from a CDN, which the offers page must not do on load:
   * the rig runs off a phone hotspot in a car and that page has to open with
   * no network at all. So the map is not part of the page until somebody asks
   * for it, and asking for it twice does not fetch it twice — the promise is
   * kept, not the result of the last attempt, so a second caller during the
   * download joins the first rather than starting another.
   *
   * A FAILED load is not kept. Being offline once is the ordinary case here,
   * and a page that remembered the failure would refuse to draw a map for the
   * rest of the session after one dead moment at a red light.
   *
   * ...and neither is what it put in <head>. A failed load used to leave its
   * <link> and <script> behind, and the next attempt added two more: the
   * driving panel asked on every message, and with the CDN unreachable 60
   * beats made 120 requests and took <head> from 12 nodes to 132 (measured).
   * Taken out again, a failed load leaves the page as it found it; WHEN to
   * try again is the caller's (live.html, showMap).
   *
   * A load that never ANSWERS is a failed load too. One that errored was
   * dropped, but a CDN reached through car wifi that opens and then says
   * nothing — the case sw.js's within() is there for — left the promise
   * pending for good, and kept: every later ask joined it, so live.html's
   * mapBusy never cleared, showMap returned at its first line from then on,
   * the beat's redraw was skipped, and LEAFLET_AGAIN_MS's retry could not
   * run because nothing ever failed. The map page waited behind it the same
   * way. Raced, not aborted, as within() is: a <script> once inserted cannot
   * be called back, and if it lands late, L is defined and the next ask is
   * answered at once — with its stylesheet put back, which the failure took
   * out (keepCss). LEAFLET_WAIT_MS is chosen, not measured: Leaflet is about
   * 150 kB, seconds even on a poor link, and the driver is looking at
   * "loading the map…" for as long as this waits. */
  var loading = null;
  var LEAFLET_WAIT_MS = 15000;

  /* The two files' digests, so a CDN that served anything else — compromised,
     or a man in the middle on a hotel's wifi — gets no script run in a page
     that holds the driver's offers and position. Taken from the published
     package: `npm pack leaflet@1.9.4`, whose tarball matched the registry's
     sha512 integrity and shasum, then dist/leaflet.css and dist/leaflet.js
     hashed; they are also the digests Leaflet's own download page gives for
     1.9.4. Keyed by the URL, so only the pinned version is checked and a
     caller asking for another is loaded as before rather than refused by a
     digest that is not its own. A wrong digest here is no map at all — the
     browser refuses the file — so these are changed only with the version. */
  var LEAFLET_SRI = {
    'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css':
      'sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=',
    'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js':
      'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo='
  };

  function pinned(el, url) {
    var sri = LEAFLET_SRI[url];
    if (!sri) return;
    el.integrity = sri;
    // An integrity check is only made on a CORS fetch; unpkg answers with
    // Access-Control-Allow-Origin: *.
    el.crossOrigin = 'anonymous';
  }

  function keepCss(doc, urls) {
    var links = doc.head.querySelectorAll ? doc.head.querySelectorAll('link[rel="stylesheet"]') : [];
    for (var i = 0; i < links.length; i++) if (links[i].href === urls.css) return;
    var css = doc.createElement('link');
    css.rel = 'stylesheet';
    pinned(css, urls.css);
    css.href = urls.css;
    doc.head.appendChild(css);
  }

  function needLeaflet(doc, urls) {
    if (typeof doc.defaultView.L !== 'undefined') {
      keepCss(doc, urls);
      return Promise.resolve(true);
    }
    if (loading) return loading;
    var css = doc.createElement('link');
    var s = doc.createElement('script');
    var wait = urls.wait || LEAFLET_WAIT_MS;
    var timer = null;
    loading = new Promise(function (done) {
      css.rel = 'stylesheet';
      pinned(css, urls.css);
      css.href = urls.css;
      doc.head.appendChild(css);
      pinned(s, urls.js);
      s.src = urls.js;
      s.onload = function () { done(typeof doc.defaultView.L !== 'undefined'); };
      s.onerror = function () { done(false); };
      doc.head.appendChild(s);
      timer = setTimeout(function () { done(false); }, wait);
    }).then(function (got) {
      clearTimeout(timer);
      if (!got) {
        loading = null;
        [css, s].forEach(function (el) { if (el.parentNode) el.parentNode.removeChild(el); });
      }
      return got;
    });
    return loading;
  }

  /* The map caption's refusals as CHIPS, the way live.html's notices are
     (showNotes there): the state in capitals and the reason after the dot —
     "NO FIGURE · card names no pickup", "NO PIN · McDonald's, none fit the
     card" — with the whole sentence one tap away. The sentences were written
     to be read parked; under a map, at a glance from the seat, a line of
     15px prose saying why there is no figure is not read at all. Every chip
     keeps its reason, and the place it is about where the sentence names one;
     a figure goes on a chip only where it is the reason (a fix's error),
     because a number pulled out of a sentence leaves its hedge behind.

     Read off the sentence, not written beside it at each of the dozen places
     that word one: those are tested where they are (tests/mapview.test.js)
     and return the sentence, and the caption is the one place that shows it.
     A sentence no row below matches is shown whole — never dropped, never
     a chip that says less than it — and rpi/test_layout.py holds every form
     the caption can take to the chip it is expected to make, or to none.
     The figure, and the lines that say a figure is coming, are not refusals
     and stay as they are written. */
  var FIX_CHIPS = {
    'new': { none: 'NO FIX · on this card', rough: 'ROUGH FIX · on this card',
             unrated: 'NO FIX · no accuracy on this card',
             nomode: 'NO FIX · no 2D/3D on this card', frozen: 'STUCK FIX · on this card',
             other: 'NO FIX · never judged on this card' },
    held: { nocard: 'NO CARD KEPT · for your order, end unchecked',
            none: 'NO FIX · on your order\'s card',
            rough: 'ROUGH FIX · on your order\'s card',
            unrated: 'NO FIX · no accuracy on your order\'s card',
            nomode: 'NO FIX · no 2D/3D on your order\'s card',
            frozen: 'STUCK FIX · on your order\'s card',
            other: 'NO FIX · never judged on your order\'s card' }
  };
  var YARD_CHIPS = {
    'new': { none: 'UNCHECKED · card states no distance',
             untrusted: 'UNCHECKED · card\'s distance untrusted',
             early: 'UNCHECKED · Early look card',
             shape: 'UNCHECKED · card may not count the drive' },
    held: { none: 'UNCHECKED · your order\'s card states no distance',
            untrusted: 'UNCHECKED · your order\'s distance untrusted',
            early: 'UNCHECKED · your order\'s Early look card',
            shape: 'UNCHECKED · your order\'s kind of card' }
  };
  var PIN_SHORT = {
    'the NucBox found nothing for it': 'nothing found',
    'no street index to ask': 'no street index',
    'a street name not on the NucBox': 'street not on the NucBox',
    'a bug: the rig refused the question': 'a bug: question refused',
    // The held end's place asked after its door (pickPlace): whole, the chip
    // ran past three rows at 480x320 (rpi/test_layout.py).
    'street found, not the door or place': 'no door or place'
  };
  // The sentences live.html words itself, each with its chip.
  var LINE_CHIPS = [
    [/^this card names nowhere yet — /, function () {
      return 'NO PLACES · ⌖ Scan reads them'; }],
    [/^no card read yet — /, function () { return 'NO CARD YET · showing you'; }],
    [/^no card up — showing where you are$/, function () { return 'NO CARD UP · showing you'; }],
    [/^no card up — only the order in your car$/, function () {
      return 'NO CARD UP · your order only'; }],
    [/^no signal — /, function () { return 'NO SIGNAL · ⛶ Phone for the picture'; }],
    [/^(.+) is \d+ mi away — almost certainly a misread name/, function (m) {
      return 'MISREAD PIN · ' + m[1] + ', far off'; }],
    [/^wrong pin for (.+?) — [\d.]+ mi from you, past /, function (m) {
      return 'WRONG PIN · ' + m[1] + ', past the card\'s distance'; }],
    [/^wrong pin for (.+?) — [\d.]+ mi from your order's card, past /, function (m) {
      return 'WRONG PIN · ' + m[1] + ', past its card\'s distance'; }],
    // The NucBox's refusal and a figure the street withholds: the reason is
    // the words after the dash, to the disc's tail (NBX_WORDS, nbxRefusal),
    // in fewer words where the sentence's own are most of the chip. Not for
    // the one whose reason IS the tail: several found, and no fix to choose
    // between them by, which "10 found" alone would not say. The count goes
    // (it is in the sentence): with it, "50 corners" and "on its card" took
    // the 3.5" hat's caption to a fourth row.
    [/^no pin for (.+?) — \d+(?: corners)? found · no GPS fix (on your order's card )?to /,
     function (m) {
       return 'NO PIN · ' + m[1] + ', no fix ' + (m[2] ? 'on its card' : 'to choose'); }],
    // ...and an end the run went to the general area of (routeSaid's
    // "≈ routed"): the area's words are the chip's reason, as they took the
    // disc's place in the sentence.
    [/^no pin for (.+?) — .+? · (\u2248 routed(?:, \d+\+? within [\d.]+ mi|, by card's [\d.]+ mi| to (?:street )?area))$/,
     function (m) { return 'NO PIN · ' + m[1] + ', ' + m[2]; }],
    // ...and with the place named as the order in the car's ("your pickup
    // 2795…", live.html's heldName), "its card" after it says it twice, and
    // took the 3.5" hat's chip a row longer.
    [/^no pin for (.+?) — (.+?)(?: · .*)?$/, function (m) {
      var why = PIN_SHORT[m[2]] || m[2];
      if (/^(your (pickup|drop)|②'s drop) /.test(m[1])) why = why.replace(/ its card\b/, '');
      return 'NO PIN · ' + m[1] + ', ' + why; }],
    [/^no figure for (.+?) — the street runs ([\d.]+) mi in /, function (m) {
      return 'NO FIGURE · ' + m[1] + ', street runs ' + m[2] + ' mi'; }],
    [/^no figure for (.+?) — your order's pickup is a street$/, function (m) {
      return 'NO FIGURE · ' + m[1] + ', a street pickup'; }],
    [/^no figure for (.+?) — a street, with two orders$/, function (m) {
      return 'NO FIGURE · ' + m[1] + ', a street, 2 orders'; }],
    [/^the order in your car has no address on record — /, function () {
      return 'NO FIGURE · your order\'s end unknown, ⌖ Scan'; }],
    [/^② has no address on record — /, function () {
      return 'NO FIGURE · ②\'s end unknown, ⌖ Scan'; }],
    [/^nothing in the car to compare this against$/, function () {
      return 'NO FIGURE · nothing in the car'; }],
    [/^order of stops unknown — no figure$/, function () {
      return 'NO FIGURE · order of stops unknown'; }],
    [/^this card does not say where to collect it$/, function () {
      return 'NO FIGURE · card names no pickup'; }],
    [/^could not reach the geocoder for the pickup/, function () {
      return 'NOT ASKED · pickup, no network or busy'; }],
    [/^the geocoder found nothing for the pickup/, function () {
      return 'NOT FOUND · pickup, likely misread'; }],
    [/^(could not reach|the geocoder found nothing for) (?:the geocoder for )?where your order is (going|collected)$/,
     function (m) {
       return (m[1] === 'could not reach' ? 'NOT ASKED' : 'NOT FOUND') + ' · your order\'s '
         + (m[2] === 'going' ? 'end' : 'pickup'); }]
  ];

  function captionChip(text) {
    if (typeof text !== 'string' || !text) return null;
    // A run's words after the sentence (routeSaid) ride after its chip.
    var cut = routeTail(text);
    if (cut.tail) {
      var head = captionChip(cut.said);
      return head ? head + cut.tail : null;
    }
    var whose, k, m;
    for (whose in FIX_WORDS) {
      for (k in FIX_WORDS[whose]) {
        var line = FIX_WORDS[whose][k];
        if (text === line) return FIX_CHIPS[whose][k];
        m = k === 'rough' && text.indexOf(line + ' (±') === 0
          ? /\(±(\d+) m\)$/.exec(text) : null;
        if (m) return FIX_CHIPS[whose][k] + ' ±' + m[1] + ' m';
      }
    }
    for (whose in YARD_WORDS) {
      for (k in YARD_WORDS[whose]) {
        if (text === YARD_WORDS[whose][k]) return YARD_CHIPS[whose][k];
      }
    }
    for (var i = 0; i < LINE_CHIPS.length; i++) {
      m = LINE_CHIPS[i][0].exec(text);
      if (m) return LINE_CHIPS[i][1](m);
    }
    return null;
  }

  /* Whether a caption's refusal is one of the yardstick's that still lets
     the map number the stops (the owner, 22 Dec 2026): an Early look card,
     a kind of card that may not count the drive, an add-on — for this card
     or the order in the car. Every pin is in and none is refused by then
     (live.html's mapRefusal asks the yardstick last), so the order the car
     would call at them is known; what is missing is only a card to hold a
     pin against, which is why no FIGURE is stated. Never a wrong pin, a
     NO PIN or a stray: there the pin itself is in doubt, and a number on
     it would say the run goes there. Nor 'none' or 'untrusted', a card
     whose distance is missing or not trusted: the owner's word named the
     three, and those two stay unnumbered, as they were. */
  var YARD_NUMBERED = ['shape', 'early', 'addon'];
  function yardRefusal(said) {
    if (typeof said !== 'string') return false;
    for (var whose in YARD_WORDS) {
      for (var i = 0; i < YARD_NUMBERED.length; i++) {
        if (said === YARD_WORDS[whose][YARD_NUMBERED[i]]) return true;
      }
    }
    return false;
  }

  /* The chip with a card up (the owner's snaps of 22 Dec 2026): a LEADING
     yardstick chip of this card's — "UNCHECKED · card may not count the
     drive" — goes, because the card on the glass prints that same chip
     under its figures at that same moment, and with it the caption wrapped
     to two rows over the map. What follows it (the run's words: "trip: ≈
     from DoorDash's map") stays. Kept whole with no card up (the map alone
     says it, nothing else does), and where nothing follows it: an empty
     caption would read as no refusal at all. */
  function chipWithCard(chip, cardUp) {
    if (!cardUp || typeof chip !== 'string') return chip;
    for (var k in YARD_CHIPS['new']) {
      var lead = YARD_CHIPS['new'][k] + ' · ';
      if (chip.indexOf(lead) === 0 && chip.length > lead.length) return chip.slice(lead.length);
    }
    return chip;
  }

  /* The caption drawn: its chip, or — `open`, or no chip — the sentence. The
     sentence is the element's title either way, for a mouse resting on it.
     Returns the chip, or null. live.html's mapSay is the one caller on the
     panel; rpi/test_layout.py draws every form through it. `cardUp`: a card
     is on the glass (chipWithCard). */
  function sayCaption(el, text, open, cardUp) {
    var chip = chipWithCard(captionChip(text), cardUp);
    el.textContent = '';
    if (chip && !open) {
      var c = el.ownerDocument.createElement('span');
      c.className = 'chip';
      c.textContent = chip;
      el.appendChild(c);
    } else {
      el.textContent = text;
    }
    el.title = chip ? text : '';
    el.classList.toggle('chipped', !!chip);
    el.classList.toggle('open', !!chip && !!open);
    if (chip) {
      el.setAttribute('role', 'button');
      el.setAttribute('aria-expanded', open ? 'true' : 'false');
    } else {
      el.removeAttribute('role');
      el.removeAttribute('aria-expanded');
    }
    return chip;
  }

  /* THE ANSWER ON THE CARD: the caption's one figure, in one line on the card
     while an order is held and an offer is screened (live.html's showWay).
     The driver's question, the one Map view was built for: is this second
     offer along the route I am already taking.

     Not a second number. `ans` is what Map view's caption is made of
     (live.html's mapLine: `said`, the caption's sentence, and `fig`, the
     figure that sentence states, null where it refuses), so the card and the
     caption are one answer said in two places, and nothing here measures:

       ON THE WAY · +0.4 road mi · same side of town
           the caption's "on your way": `fig.onWay`, its own half-mile cut
       OUT OF THE WAY · +3.1 road mi · ends elsewhere
           the caption's "+3.1 road mi out of your way"
       CAN'T TELL · NO PIN · McDonald's, none fit the card
           a refusal, as the caption's own chip (captionChip), less the
           "NO FIGURE · " that CAN'T TELL already says

     The cut is the caption's, decided where the caption decides it, never a
     share of the run (Settled: "on your way" is not proportional). The
     figure is written as the caption writes it, "road mi" or "mi", a range
     where the caption has one, and never below zero: a road figure may come
     out a hair under (ROAD_SAME_MI), which the caption calls on your way.
     No minutes (Settled: a distance turned into time is a pace). `ends` is
     the pair line's own `stack.ends` (Advice.sameArea, off the cards' own
     words), in fewer words; nothing when it is not known, which the pair
     line's ENDS ? chip already says.

     And what only the card can say: `pending`, its walk still out, and a
     refusal Map view never makes — a card nothing was looked up for — as
     `said` with its `chip`. Returns { kind, call, parts, keep, said, lo, hi },
     or null for no line: `keep` is how many of the parts may never be cut —
     the figure, or the refusal's state ("NO PIN"); what follows them (the
     ends, the place a refusal names) is what an ellipsis takes on a narrow
     card, the whole sentence one tap away. A "NO FIGURE" chip's reason is
     all it has, and may be cut like the rest. */
  var WAY_CALL = { on: 'ON THE WAY', out: 'OUT OF THE WAY', cant: 'CAN\'T TELL',
                   wait: 'CHECKING THE ROUTE' };
  var WAY_ENDS = { elsewhere: 'ends elsewhere', 'same-zip': 'same ZIP',
                   'same-side': 'same side of town', 'same-town': 'same town' };

  function wayLine(ans, ends) {
    if (!ans) return null;
    if (ans.pending) return { kind: 'wait', call: WAY_CALL.wait, parts: [], keep: 0, said: '' };
    var fig = ans.fig;
    if (!fig) {
      var chip = ans.chip || captionChip(ans.said);
      var cut = chip ? chip.indexOf(' · ') : -1;
      var parts = !chip ? [ans.said] : cut === -1 ? [chip]
        : chip.slice(0, cut) === 'NO FIGURE' ? [chip.slice(cut + 3)]
        : [chip.slice(0, cut), chip.slice(cut + 3)];
      return { kind: 'cant', call: WAY_CALL.cant, parts: parts,
               keep: parts.length > 1 ? 1 : 0, said: ans.said };
    }
    var lo = Math.max(0, fig.lo);
    var hi = Math.max(lo, isFinite(fig.hi) ? fig.hi : fig.lo);
    var most = hi.toFixed(1) === lo.toFixed(1) ? '' : '–' + hi.toFixed(1);
    var kind = fig.onWay ? 'on' : 'out';
    return { kind: kind, call: WAY_CALL[kind],
             parts: ['+' + lo.toFixed(1) + most + (fig.road ? ' road mi' : ' mi')]
               .concat(WAY_ENDS[ends] ? [WAY_ENDS[ends]] : []),
             keep: 1, said: ans.said, lo: lo, hi: hi };
  }

  /* The card line drawn: the call, then each part after a dot — or, `open`,
     the caption's whole sentence, one tap away as a notice's is. The
     sentence is the element's title either way. Classes say the form
     (`way-on`, `way-out`, `way-cant`, `way-wait`) and nothing else: the
     stylesheet gives all four the same neutral colours (no verdict colour on
     the pair line — Settled), so the form is said by its words. live.html's
     showWay is the one caller on the panel; rpi/test_layout.py draws every
     form through it. */
  function sayWay(el, way, open) {
    var doc = el.ownerDocument;
    el.textContent = '';
    el.className = 'wayline';
    el.title = '';
    el.removeAttribute('role');
    el.removeAttribute('aria-expanded');
    if (!way) return null;
    el.classList.add('way-' + way.kind);
    if (open && way.said) {
      el.classList.add('open');
      el.textContent = way.said;
    } else {
      var call = doc.createElement('b');
      call.className = 'call';
      // "THE" in ON THE WAY and OUT OF THE WAY on its own, for a card too
      // narrow to hold it beside the widest figure (live.html's .the rule).
      way.call.split(/(THE )/).forEach(function (bit) {
        if (bit === 'THE ' && (way.kind === 'on' || way.kind === 'out')) {
          var the = doc.createElement('span');
          the.className = 'the';
          the.textContent = bit;
          call.appendChild(the);
        } else if (bit) {
          call.appendChild(doc.createTextNode(bit));
        }
      });
      el.appendChild(call);
      way.parts.forEach(function (p, i) {
        var s = doc.createElement('span');
        // The figure, or the state of the refusal, whole; then what may be
        // cut — the ends, or what the refusal is about.
        s.className = i >= (way.keep || 0) ? 'more' : way.kind === 'cant' ? 'why' : 'fig';
        s.textContent = ' · ' + p;
        el.appendChild(s);
      });
    }
    if (way.said) {
      el.title = way.said;
      el.setAttribute('role', 'button');
      el.setAttribute('aria-expanded', open ? 'true' : 'false');
    }
    return way;
  }

  return { median: median, middleOf: middleOf, crowMiles: crowMiles,
           captionChip: captionChip, sayCaption: sayCaption, chipWithCard: chipWithCard,
           yardRefusal: yardRefusal, oneCarMark: oneCarMark, CAR_SAME_M: CAR_SAME_M,
           wayLine: wayLine, sayWay: sayWay,
           civilTwilight: civilTwilight, nightFor: nightFor,
           detour: detour, detourThrough: detourThrough, stopOrder: stopOrder,
           fixOf: fixOf, fixRefused: fixRefused,
           NEUTRAL_VIEW: NEUTRAL_VIEW, openingView: openingView, newestFix: newestFix,
           cardFix: cardFix, fixLine: fixLine, cardYardstick: cardYardstick,
           againstCard: againstCard, cardRefuses: cardRefuses,
           SLACK_MI: SLACK_MI, roughCentre: roughCentre,
           ROUGH_DISC_MAX_M: ROUGH_DISC_MAX_M, ROUGH_WIDEN_K: ROUGH_WIDEN_K,
           GPS_STALE_AFTER_S: GPS_STALE_AFTER_S,
           hereDot: hereDot, GPS_REFUSED: GPS_REFUSED,
           anchorFor: anchorFor, boxAround: boxAround,
           localityOf: localityOf, townOf: townOf, townFor: townFor,
    townEndFor: townEndFor,
           straysAmong: straysAmong, farFrom: farFrom, placesIn: placesIn, jobsIn: jobsIn,
           judge: judge, statedBy: statedBy, unchecked: unchecked, ends: ends,
           rankLead: rankLead, standings: standings,
           accused: accused,
           byPlace: byPlace, chain: chain,
           Geocoder: Geocoder, placeAll: placeAll, needLeaflet: needLeaflet, LEAFLET_SRI: LEAFLET_SRI,
           BOX_MILES: BOX_MILES, ANCHOR_STEP: ANCHOR_STEP,
           FAR_MILES: FAR_MILES, GAP_MS: GAP_MS,
           searchPlan: searchPlan, searchText: searchText, storeName: storeName,
           discFor: discFor, discBox: discBox,
           inDisc: inDisc, endAnchor: endAnchor, AFTER_MAX: AFTER_MAX,
           plannerName: plannerName, heldPickups: heldPickups, pickupKey: pickupKey,
           heldRun: heldRun, routeFrom: routeFrom, ROUTE_MOVE_M: ROUTE_MOVE_M,
           ROUTE_NOTES: ROUTE_NOTES, routeRung: routeRung, routeLadder: routeLadder,
           routeSaid: routeSaid, areaNote: areaNote, streetArea: streetArea,
           ROUGH_AREA_MI: ROUGH_AREA_MI,
           // ...and the distance band (the owner, 25 Oct).
           bandMiles: bandMiles, bandTarget: bandTarget, bandPick: bandPick,
           bandCands: bandCands, bandSamples: bandSamples, tripLeg: tripLeg,
           // ...and DoorDash's map label as the trip's end (27 Oct).
           GUESS_FROM: GUESS_FROM, guessDisc: guessDisc, guessOf: guessOf,
           dashReach: dashReach, guessCands: guessCands, guessFit: guessFit,
           guessUnplaced: guessUnplaced,
           // ...and DoorDash's stores, every one a pickup (31 Oct).
           cardStores: cardStores, heldStores: heldStores, storesSkipped: storesSkipped,
           guessShare: guessShare,
           // ...and that label drawn as one of them, not the last (6 Nov).
           guessOneOf: guessOneOf, oneOfLeg: oneOfLeg,
           BAND_MIN_MI: BAND_MIN_MI, BAND_FRAC: BAND_FRAC, BAND_ASKS_MAX: BAND_ASKS_MAX,
           BAND_CARD_ASKS: BAND_CARD_ASKS, BAND_WAIT_MS: BAND_WAIT_MS, BAND_STEP_M: BAND_STEP_M,
           // ...and a batched trip's other doors, drawn on the run (24 Oct).
           heldDrops: heldDrops, dropKey: dropKey, dropPoint: dropPoint,
           dropsSkipped: dropsSkipped,
           // ...the doors passed, and the dashed leg through those ahead.
           DROP_NEAR_MI: DROP_NEAR_MI, DROP_LEFT_MI: DROP_LEFT_MI,
           dropPassStep: dropPassStep, dropsAhead: dropsAhead, detourOnward: detourOnward,
           doorStopStep: doorStopStep,
           // ...and every planner door mapped, the fastest order through
           // them said (the owner, 31 Oct).
           plannerDoors: plannerDoors, fastestOrder: fastestOrder, crowMatrix: crowMatrix,
           plannerPickupGap: plannerPickupGap,
           orderWords: orderWords, orderKey: orderKey, FASTEST_EXACT_MAX: FASTEST_EXACT_MAX,
           ORDER_SAME_S: ORDER_SAME_S, ORDER_SAME_M: ORDER_SAME_M,
           pickInDisc: pickInDisc, nbxRefusal: nbxRefusal,
           // ...and a refusal in words, the rig's and the report's (9 Nov).
           refusalWords: refusalWords, REFUSAL_WORDS: REFUSAL_WORDS,
           placeWords: placeWords, placeNamed: placeNamed, namedFeature: namedFeature,
           placeQuery: placeQuery, pickPlace: pickPlace, PLACE_KINDS: PLACE_KINDS,
           clipToDisc: clipToDisc, stretchInDisc: stretchInDisc, nearestOn: nearestOn,
           stretchSpan: stretchSpan, spanRefusal: spanRefusal, ON_WAY_MI: ON_WAY_MI,
           heldRuns: heldRuns, oneAnswer: oneAnswer, detourOrders: detourOrders,
           heldRunsDrawn: heldRunsDrawn, drawnRoute: drawnRoute, cheaperRun: cheaperRun,
           splitAt: splitAt,
           SPAN_STEP_MI: SPAN_STEP_MI,
           NbxSearch: NbxSearch, nbxSettings: nbxSettings,
           AGREE_MI: AGREE_MI, STREET_AGREE_MI: STREET_AGREE_MI, AREA_MI: AREA_MI,
           NBX_GAP_MS: NBX_GAP_MS, NBX_KEEP: NBX_KEEP, SNAP_MI: SNAP_MI, ROAD_SAME_MI: ROAD_SAME_MI,
           hasDoor: hasDoor, discShape: discShape, located: located,
           STREET_TYPES: STREET_TYPES, streetType: streetType, bareDoor: bareDoor, streetRetry: streetRetry,
           retryFits: retryFits, pickRetry: pickRetry, retryWanted: retryWanted,
           afterRetry: afterRetry, dirFlip: dirFlip, dirRetry: dirRetry, dirWanted: dirWanted,
           unknownTail: unknownTail,
           afterDir: afterDir, nameWanted: nameWanted, nameAsked: nameAsked,
           nameRetry: nameRetry, pickNamed: pickNamed,
           ALONG_M: ALONG_M, STORE_ONE_M: STORE_ONE_M, tailAsked: tailAsked,
           storeQuery: storeQuery, tailWanted: tailWanted, tailRetry: tailRetry,
           pickStoreAlong: pickStoreAlong, alongBox: alongBox,
           // ...and an Uber store's name beside its bracketed door (2 Nov).
           bracketStore: bracketStore,
           howFound: howFound };
}));
