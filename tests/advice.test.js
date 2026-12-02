/* What line to draw. Run with: node tests/advice.test.js
 *
 * This is the one piece of the project that tells a driver what to do rather
 * than what something says, so the bar is different. A wrong verdict costs one
 * offer; a wrong target costs every offer for as long as it stands.
 *
 * The first version of this estimated an arrival rate and did renewal-reward
 * arithmetic on it. It looked entirely reasonable and it was not: estimating a
 * rate means picking a number of minutes that separates "waiting" from "not
 * driving", and on one real recording the answer moved by a factor of three as
 * that constant went from 45 minutes to 5. So a good half of what is checked
 * here is that the answer does not depend on that constant — and that when it
 * does, nothing is claimed.
 */

var A = require('../advice.js');

var pass = 0, fail = 0;

function eq(name, got, want) {
  var ok = got === want
    || (typeof got === 'number' && typeof want === 'number' && Math.abs(got - want) < 1e-6);
  if (ok) pass++;
  else { fail++; console.log('FAIL  ' + name + ': got ' + got + ' want ' + want); }
}

function ok_(name, cond) { eq(name, !!cond, true); }

var MIN = 60000;

/* An offer as the journal stores one. `cost` is what the car took, so
   pay - cost is what the driver keeps. */
function offer(atMinutes, pay, minutes, cost) {
  return { at: 1000000000000 + atMinutes * MIN, pay: pay, minutes: minutes,
           billedMinutes: minutes, cost: cost || 0,
           suspect: 0, whole: 1, hidden: 0 };
}

/* ---- runs, not shifts ---- */
/* The driver's own words: "not all the time here is from one continuous shift".
   A recording is stretches of scanning separated by gaps, and a gap can be a
   break, a trip, or a rig left switched on in a driveway. */
(function () {
  var rows = A.usable([
    offer(0, 10, 20), offer(2, 10, 20), offer(4, 10, 20),
    // ...a two-hour hole...
    offer(124, 10, 20), offer(126, 10, 20)
  ]);
  eq('a gap longer than the threshold starts a new run', A.runs(rows, 30).length, 2);
  eq('...and a shorter one does not', A.runs(rows, 180).length, 1);

  // A run of one offer has no span. Counting it as an instant of driving would
  // divide earnings by nearly zero.
  var lonely = A.usable([offer(0, 10, 20), offer(600, 10, 20)]);
  eq('a single offer on its own is not a run', A.runs(lonely, 30).length, 0);
  eq('nothing at all is no runs', A.runs([], 30).length, 0);
})();

/* ---- a trip is not a break ---- */
/* The silence after an accepted offer is the driver driving it, and counting
   that as time off is what stopped this answering at all. On one real recording
   eight of the fifteen gaps over ten minutes came straight after a take; raw,
   the gaps smeared evenly across 15-38 minutes with no defensible place to cut,
   and the suggested line swung $39 to $19 depending where you cut. */
(function () {
  // Two offers, then a 39-minute silence, then two more. The silence is longer
  // than the 30-minute break threshold either way; what changes is whether the
  // job before it was one the driver drove.
  function around(job) {
    return A.usable([offer(0, 10, 20), job, offer(40, 10, 20), offer(42, 10, 20)]);
  }

  var took = offer(1, 30, 35); took.accepted = true;
  eq('the silence while driving an accepted job is not a break',
     A.runs(around(took), 30).length, 1);

  var passed = offer(1, 30, 35); passed.accepted = false;
  eq('...but the same silence after one that was passed up is',
     A.runs(around(passed), 30).length, 2);

  // A trip excuses its own length and not a minute more: a five-minute job
  // cannot account for a thirty-nine-minute silence.
  var brief = offer(1, 30, 5); brief.accepted = true;
  eq('a trip only excuses its own length', A.runs(around(brief), 30).length, 2);

  // An untagged take reads as a break, and must. Guessing which silences were
  // really trips is the kind of invention this file exists to refuse.
  eq('an untagged take is not guessed at',
     A.runs(around(offer(1, 30, 35)), 30).length, 2);

  // A card scanned DURING a tagged trip does not cancel the rest of it. The
  // phone goes on showing offers while the driver is carrying somebody — that
  // is exactly what the replay models when it skips everything before
  // `busyUntil` — so the trip's length has to be measured from the trip, not
  // from whichever row happened to be last. Measuring from the last row alone
  // split this run at 58, dropped the offer after the trip as a run of one,
  // and counted a silence against the one stretch that was tagged.
  var hour = offer(0, 30, 60); hour.accepted = true;
  var during = A.usable([hour, offer(5, 8, 20), offer(58, 8, 20)]);
  eq('an offer seen mid-trip does not end the trip', A.runs(during, 30).length, 1);
  eq('...and nothing after it is thrown away', A.runs(during, 30)[0].length, 3);
  eq('...nor is a silence counted inside a trip that was tagged',
     A.unexplained(during, 30).silences, 0);
  // The control: without the mid-trip scan the old arithmetic was already
  // right. Seeing a row must not make the record worse.
  eq('...which is the answer it gave when nothing was seen mid-trip',
     A.runs(A.usable([hour, offer(58, 8, 20)]), 30).length, 1);
  // Still a floor, not a licence. The trip ends at 60; a row at 95 is beyond
  // it by more than the threshold and is a break however it is measured.
  eq('a tagged trip still only covers its own length',
     A.runs(A.usable([hour, offer(5, 8, 20), offer(95, 8, 20), offer(97, 8, 20)]),
            30).length, 2);

  // And the replay still ignores what was actually taken. It simulates a
  // policy; what happened is the thing it is being compared against, not an
  // input to it. Here the accepted offer is the one that misses the line and
  // the declined one clears it, so the two answers cannot be confused.
  var meagre = offer(0, 5, 20); meagre.accepted = true;      // $15/hr, taken
  var rich = offer(30, 20, 20); rich.accepted = false;       // $60/hr, passed
  var sim = A.replay(A.runs(A.usable([meagre, rich]), 30), 30);
  eq('the replay takes what clears the line, not what was taken', sim.trips, 1);
  eq('...which is the one that cleared it', sim.earned, 20);
})();

/* ---- saying what would settle it ---- */
/* When the answer swings, "drive more" is often the wrong advice: the swing
   comes from not knowing which silences were breaks and which were trips, and
   the driver is the only one who can say. Counting the silences nothing
   accounts for is what lets the page ask for the one thing that would help. */
(function () {
  var quiet = A.usable([offer(0, 10, 20), offer(1, 10, 20),
                        offer(60, 10, 20), offer(61, 10, 20),
                        offer(200, 10, 20), offer(201, 10, 20)]);
  var bare = A.unexplained(quiet, 30);
  eq('two long silences, nothing to account for either', bare.silences, 2);
  eq('...and nothing marked as taken', bare.tagged, 0);

  var withTag = A.usable([offer(0, 10, 20), (function () {
    var t = offer(1, 10, 45); t.accepted = true; return t;
  })(), offer(60, 10, 20), offer(61, 10, 20),
    offer(200, 10, 20), offer(201, 10, 20)]);
  var some = A.unexplained(withTag, 30);
  eq('a marked trip accounts for the silence after it', some.silences, 1);
  eq('...and is counted as marked', some.tagged, 1);

  // ...for its own length and no more. A five-minute job followed by an hour of
  // quiet is exactly the stretch worth asking about, and skipping the gap
  // outright whenever the previous offer was taken hid it.
  var brief = A.usable([offer(0, 10, 20), (function () {
    var t = offer(1, 10, 5); t.accepted = true; return t;
  })(), offer(60, 10, 20), offer(61, 10, 20)]);
  eq('a short trip does not excuse a long silence',
     A.unexplained(brief, 30).silences, 1);

  // The count is what the shortfall carries, so the page can ask for tags
  // rather than for another shift.
  var thin = A.advise([offer(0, 10, 20), offer(1, 10, 20), offer(90, 10, 20)],
                      { target: 20 });
  eq('the shortfall says how many silences are unaccounted for', thin.silences, 1);
  eq('...and how many trips are marked', thin.tagged, 0);
})();

/* ---- a refusal has to be arithmetic somebody can check ---- */
/* The page prints the range and the swing in one sentence, so they have to be
   the same quantity. They were not: the low came from the bottom of the plateau
   and the high from the *top* of it, while the swing was measured across the
   bottoms alone — "anywhere between $18 and $41, a $21 swing", about three
   numbers that cannot all be true together. */
(function () {
  // Bursts of offers separated by silences at 16, 24, 33 and 47 minutes, which
  // is the shape that makes the answer depend on where the recording is cut —
  // every threshold from 15 to 90 falls somewhere different among them.
  function bursty(burst) {
    var gaps = [16, 24, 33, 47], rows = [], t = 0;
    for (var b = 0; b < 14; b++) {
      for (var i = 0; i < burst; i++) {
        rows.push(offer(t, 4 + ((b * 7 + i * 5) % 11) * 2, 20));
        t += 1 + (i % 3);
      }
      t += gaps[b % gaps.length];
    }
    return rows;
  }

  var out = A.advise(bursty(7), { target: 25 });
  eq('a recording split four ways refuses rather than picking one',
     out.reason, 'unsettled');
  eq('the swing is the distance between the two numbers printed beside it',
     out.high - out.low, out.spread);
  ok_('...and the range is a range', out.high >= out.low);
  ok_('...drawn from the line that would actually be recommended',
      out.checkedAt.every(function (e) {
        return e.low >= out.low && e.low <= out.high;
      }));

  // And the case that reads as a bug if it is squeezed into that sentence: the
  // recommended line does not move at all, and the plateau around it does. The
  // page has to say something other than "anywhere between $43 and $43".
  var steady = A.advise(bursty(3), { target: 25 });
  eq('a plateau that moves under a line that does not still refuses',
     steady.reason, 'unsettled');
  eq('...with no swing in the line itself', steady.spread, 0);
  ok_('...but a real one in the band, which is why', steady.bandSpread > 0);
})();

/* ---- the replay ---- */
(function () {
  // Six offers, ten minutes apart, each a 20-minute trip paying $10. Taking
  // everything: accept at 0, busy until 20, so the offers at 10 are skipped -
  // exactly what happens to an offer that arrives while you are driving.
  var rows = A.usable([offer(0, 10, 20), offer(10, 10, 20), offer(20, 10, 20),
                       offer(30, 10, 20), offer(40, 10, 20), offer(50, 10, 20)]);
  var r = A.replay(A.runs(rows, 30), 0);
  eq('an offer arriving mid-trip is not taken', r.trips, 3);
  eq('...and the ones that are, are', r.earned, 30);
  // Offers span minute 0 to 50, but the trip accepted at 40 runs to minute 60,
  // and those twenty minutes are the driver's. Billing only to the last offer
  // handed every run one free trip: the more a recording was broken up, the
  // higher the apparent rate and the higher the line that won — which is
  // exactly the fragmentation the driver said their record has.
  eq('the clock runs until the last trip ends, not the last offer',
     Math.round(r.hours * 60), 60);

  // A line nothing clears is a shift spent parked.
  eq('a line nothing clears takes nothing', A.replay(A.runs(rows, 30), 99).trips, 0);
  eq('...and earns nothing', A.replay(A.runs(rows, 30), 99).earned, 0);

  // Net, not gross. The target is a figure after running costs and mixing the
  // two is how a comparison stops meaning anything.
  var costly = A.usable([offer(0, 20, 60, 12)]);
  eq('what the car took comes off first', costly[0].net, 8);
  eq('...before the rate is worked out', costly[0].perHour, 8);
})();

/* ---- the whole point: the answer must not depend on the break threshold ---- */
/* A market where cheap offers are constant and good ones are occasional. The
   right line is somewhere above the cheap ones, and which minute-count is used
   to chop the recording into runs must not change that. */
(function () {
  var offers = [];
  for (var m = 0; m < 600; m += 3) {
    // every third offer is a good one; a 25-minute hole every 90 minutes, which
    // is exactly the length that different thresholds disagree about
    if (m % 90 > 64) continue;
    offers.push((m / 3) % 3 === 0 ? offer(m, 18, 30) : offer(m, 5, 30));
  }
  var seen = {};
  [15, 20, 30, 45, 60, 90].forEach(function (b) {
    var r = A.bestAt(A.usable(offers), b);
    seen[b] = r ? r.best.target : null;
  });
  var values = Object.keys(seen).map(function (k) { return seen[k]; });
  var spread = Math.max.apply(null, values) - Math.min.apply(null, values);
  ok_('the recommended line survives every break threshold', spread <= 2);

  var a = A.advise(offers, { target: 30 });
  // Not wrapped in `if (a.ready)`. It was, with `ok_('...gets an answer',
  // a.ready)` INSIDE the branch — true by construction — and an else arm that
  // accepted a refusal, so the whole block could go quiet and take five checks
  // with it and the count would simply drop. This market is built to be
  // answerable, so an answer is the assertion.
  ok_('a market this clear gets an answer (reason: %s)'.replace('%s', String(a.reason)),
      a.ready === true);
  ok_('...only ever when it held at every threshold', a.stable);
  eq('...having been checked at each one', a.checkedAt.length, A.THRESHOLDS.length);
  ok_('...with the line above the cheap tier', a.suggested > 5);
  ok_('...and a plateau around it, not a single point', a.high >= a.low);
  ok_('...pointing at the bottom of that plateau', a.suggested === a.low);
  // This market is the one that earns the strong wording: the recommended line
  // is the same number at every threshold, so the page may say so.
  eq('...and here the line really did not move', a.spread, 0);
})();

/* ---- "held" is not "did not move" ---- */
/* `stable` allows the recommended line to wander by UNSTABLE_SPREAD across the
   thresholds, which is $6. The offers page printed "the same line comes out
   however the recording is split into runs, which is why it is worth acting
   on" over the whole of that allowance — a stronger claim than this file
   makes, in the sentence whose job is to say why the number can be trusted.

   What is checked here is that the case is REACHABLE, because if it were not
   the wording would have been harmless and the fix pointless. It is not
   theoretical: over a thousand synthetic markets, 104 came out answered with a
   line that moved, 49 of them by $3 or more. The page's own version of this,
   measured end to end, is in rpi/test_offerspage.py. */
(function () {
  // The same generator the offers-page fixture uses, so the two are the same
  // market and a change to one is visible in the other.
  // BigInt for the step, because Python's integers are exact and a double is
  // not: s * 1103515245 runs past 2^53 on the second iteration, and the two
  // ports then walk different markets. Found by this check disagreeing with
  // the Python fixture it is supposed to share.
  var rows = [], s = 73n;
  for (var i = 0; i < 120; i++) {
    s = (s * 1103515245n + 12345n) % 2147483648n;
    var r = Number(s) / 2147483648;
    var mins = 10 + Math.floor(r * 30);
    var pay = 4 + Math.floor(r * r * 4000) / 100;
    rows.push({ at: 1700000000000 + Math.floor((i * 8 + r * 16) * MIN),
                pay: pay, minutes: mins, billedMinutes: mins, cost: 0,
                suspect: 0, whole: 1, hidden: 0 });
  }
  var w = A.advise(rows, { target: 25 });
  ok_('a market can be answered with a line that still moves', w.ready);
  ok_('...by as much as the threshold allows', w.spread === 6);
  ok_('...which is the whole allowance, not a rounding',
      w.spread === A.UNSTABLE_SPREAD);
  var lows = w.checkedAt.map(function (e) { return e.low; });
  eq('...and the six cuts do not agree', JSON.stringify(lows),
     JSON.stringify([24, 24, 30, 30, 30, 30]));
  eq('...while the figure shown is the one at the cut the page uses',
     w.suggested, 30);
})();

/* ---- it must refuse, far more often than it answers ---- */
(function () {
  eq('nothing at all is not an answer', A.advise([]).ready, false);
  eq('undefined is not an answer', A.advise(undefined).ready, false);
  eq('null is not an answer', A.advise(null).ready, false);

  var thin = [];
  for (var i = 0; i < 20; i++) thin.push(offer(i * 2, 10, 20));
  eq('one afternoon is not a season', A.advise(thin).ready, false);
  eq('...and it says how far along it is', A.advise(thin).offers, 20);
  ok_('...and what it is waiting for', A.advise(thin).needOffers > 0);

  // Plenty of offers inside twenty minutes: a rig left running against a
  // screenshot, not a shift.
  var burst = [];
  for (var j = 0; j < 100; j++) burst.push(offer(j * 0.2, 10, 20));
  eq('a hundred offers in twenty minutes is not two hours of driving',
     A.advise(burst).ready, false);

  // Enough offers and enough hours, but the line only ever produces two or
  // three trips. That is a recommendation resting on three coincidences.
  var sparse = [];
  for (var k = 0; k < 60; k++) sparse.push(offer(k * 5, 6, 200));
  var s = A.advise(sparse, { target: 25 });
  ok_('a handful of trips is not a finding', !s.ready);

  // Forty-four rows, of which the replay walks thirty-six. The other eight are
  // singles two hours from anything, so runs() drops each with its own
  // one-offer run at every threshold the stability check uses — they are never
  // evidence, at any setting.
  //
  // This is the case that tells the two counts apart. The headline was
  // corrected to report the walked pile and the gate was left on the raw one,
  // so a window could be refused by the number it printed and admitted by a
  // number it did not. Built so the run underneath is a clean, stable,
  // answerable market: with the gate on rows.length this comes out ready with
  // a line of $31 on it.
  var walked = [];
  for (var m = 0; walked.length < 36; m += 4) {
    if (m % 90 > 64) continue;
    walked.push((m / 4) % 3 === 0 ? offer(m, 18, 10) : offer(m, 5, 10));
  }
  var lastAt = (walked[walked.length - 1].at - 1000000000000) / MIN;
  var padded = walked.slice();
  for (var p = 1; p <= 8; p++) padded.push(offer(lastAt + 120 * p, 18, 10));

  eq('rows the replay never walked are not counted toward the threshold',
     A.advise(padded, { target: 30 }).ready, false);
  eq('...and the count it reports is the pile it walked',
     A.advise(padded, { target: 30 }).offers, 36);
  // The run on its own is the same answer, which is the point: the eight
  // stragglers changed nothing except the number the gate used to read.
  eq('...the stragglers having moved neither',
     A.advise(walked, { target: 30 }).offers, 36);
  // And the eight are accounted for rather than quietly missing. A refusal
  // that says "36 offers so far" over a list of 44 is the gap that makes a
  // reader distrust the rest of the page.
  eq('...with the eight it set aside named, not dropped',
     A.advise(padded, { target: 30 }).setAside, 8);
  eq('...and nothing set aside when nothing was',
     A.advise(walked, { target: 30 }).setAside, 0);
})();

/* ---- the rows a decision must not be built on ---- */
(function () {
  var good = [];
  for (var i = 0; i < 100; i++) good.push(offer(i * 3, 10, 20));

  // A card read as $1184 for a twenty-minute ride would, left in, drag the
  // recommended line above anything real and empty the shift.
  eq('a misread offer is not evidence about the market',
     A.usable(good.concat([{ at: 1, pay: 1184, minutes: 20, billedMinutes: 20,
                             cost: 0, suspect: 1, whole: 1, hidden: 0 }])).length,
     A.usable(good).length);

  // A card missing its pickup leg is the same pay over less time, so it always
  // reads better than it is.
  eq('a half-read card is not evidence either',
     A.usable(good.concat([{ at: 1, pay: 40, minutes: 10, billedMinutes: 10,
                             cost: 0, suspect: 0, whole: false, hidden: 0 }])).length,
     A.usable(good).length);

  // The test card a driver keeps presenting to check the rig still works.
  eq('a hidden offer stays out',
     A.usable(good.concat([{ at: 1, pay: 99, minutes: 5, billedMinutes: 5,
                             cost: 0, suspect: 0, whole: 1, hidden: 1 }])).length,
     A.usable(good).length);

  /* The legacy shape, and the reason this exclusion exists.
   *
   * Until 19 August the threshold for distrusting a distance (MAX_MPH, 55) and
   * the one for calling a whole reading suspect (SANE_MPH, 75) were different
   * numbers reached by different reasoning in different parts of the parser.
   * A journey computing between the two — a real highway run, or a misread
   * landing in that band — was written distrusted, not suspect, and whole.
   * Nothing above catches any of that, and rate() charges no mileage on a
   * distance it does not trust, so the row's $/hr is a before-costs figure
   * sitting in a list of after-costs ones. They are still in the journal. */
  function legacyUncertain(pay, minutes, costPerMile, atMinutes) {
    return { at: 1000000000000 + (atMinutes || 0) * MIN,
             pay: pay, minutes: minutes, billedMinutes: minutes,
             cost: 0, costPerMile: costPerMile, milesUncertain: true,
             suspect: 0, whole: 1, hidden: 0 };
  }

  eq('a rate with no running cost taken off it is not evidence either',
     A.usable(good.concat([legacyUncertain(40, 20, 0.35)])).length,
     A.usable(good).length);
  ok_('...and the test would pass on the old rule too unless it is this shape',
      !legacyUncertain(40, 20, 0.35).suspect
      && legacyUncertain(40, 20, 0.35).whole === 1);

  // ...but only where a running cost is actually charged. At zero nothing was
  // ever deducted from anything, so this rate is not out of step with its
  // neighbours and dropping it would throw away a good offer for a difference
  // that does not exist.
  eq('a rig that charges no mileage keeps them',
     A.usable(good.concat([legacyUncertain(40, 20, 0)])).length,
     A.usable(good).length + 1);
  eq('...and so does one that never recorded a cost per mile',
     A.usable(good.concat([legacyUncertain(40, 20, undefined)])).length,
     A.usable(good).length + 1);

  /* The whole point, in the figures the page is actually read for.
   *
   * Honest offers: $10 over twenty minutes with $3 of car, so $21/hr net.
   * Legacy rows: $30 over the same twenty minutes with nothing deducted, so
   * $90/hr — the shape a highway run took before 19 August. Excluded, the
   * typical rate is the honest one; left in, the same page reports a market
   * that does not exist. The `before` list is the same rows with the guard
   * defeated, which is what the old code did with them.
   *
   * An even split, and deliberately so. A handful of these among a hundred
   * honest rows moves a median barely at all — that is what a median is for,
   * and it is why this went unnoticed. What is being checked here is that the
   * rows are capable of moving the figures, not a claim about how many of them
   * anybody's journal holds. The quartiles and the recommended line are where
   * even a few of them show up first. */
  var honest = [], legacy = [];
  for (var g = 0; g < 20; g++) honest.push(offer(g * 3, 10, 20, 3));
  // Arriving after the honest ones and at the same spacing, so they form part
  // of the same shift rather than a run the replay would drop for having no
  // length — which is what a shared timestamp would make them.
  for (var t = 0; t < 20; t++) legacy.push(legacyUncertain(30, 20, 0.35, 60 + t * 3));

  function typicalOf(rows) {
    var v = rows.map(function (r) { return r.perHour; })
                .sort(function (x, y) { return x - y; });
    return v.length ? v[Math.floor(v.length / 2)] : null;
  }

  var after = A.usable(honest.concat(legacy));
  // Defeating the guard the only way the module allows: say no cost was ever
  // charged. Same pay, same minutes, same missing deduction.
  var before = A.usable(honest.concat(legacy.map(function (r) {
    var copy = {}; for (var k in r) copy[k] = r[k];
    copy.costPerMile = 0;
    return copy;
  })));

  eq('the honest rows all survive', after.length, honest.length);
  eq('...and the legacy ones are what the difference is', before.length,
     honest.length + legacy.length);
  eq('the typical rate is the after-costs one', Math.round(typicalOf(after)), 21);
  ok_('...where leaving them in reported a market that does not exist ('
      + Math.round(typicalOf(before)) + '/hr)',
      typicalOf(before) > typicalOf(after) + 5);
  // The advice built on the same rows describes a different shift: twice the
  // offers, twice the hours, and a replay earning two and a half times as much
  // per hour from them. The recommended *line* happens not to move on this
  // fixture — the plateau covers the same range either way, which is the point
  // of reporting a plateau rather than a maximum — so the claim made here is
  // the one that is true rather than the one that sounds worst.
  var adviceAfter = A.bestAt(after, 30), adviceBefore = A.bestAt(before, 30);
  eq('the replay walks only the honest rows', adviceAfter.offers, honest.length);
  eq('...where it used to walk all of them', adviceBefore.offers,
     honest.length + legacy.length);
  ok_('...and credited itself two and a half times the hourly rate for it ($'
      + Math.round(adviceBefore.best.perHour) + ' against $'
      + Math.round(adviceAfter.best.perHour) + ')',
      adviceBefore.best.perHour > adviceAfter.best.perHour * 2);

  eq('and so does a row with no pay',
     A.usable([{ at: 1, pay: null, minutes: 20, cost: 0 }]).length, 0);
  eq('or no time', A.usable([{ at: 1, pay: 10, minutes: 0, cost: 0 }]).length, 0);
  eq('or no clock', A.usable([{ pay: 10, minutes: 20, cost: 0 }]).length, 0);
  eq('or a pay that is not a number',
     A.usable([{ at: 1, pay: Infinity, minutes: 20, cost: 0 }]).length, 0);
  eq('or a clock that is not a number',
     A.usable([{ at: NaN, pay: 10, minutes: 20, cost: 0 }]).length, 0);
  eq('or a cost that is not a number',
     A.usable([{ at: 1, pay: 10, minutes: 20, cost: NaN }])[0].net, 10);
  eq('a row that is not a row at all', A.usable([null, 7, 'x']).length, 0);
})();

/* ---- rows out of order ---- */
/* The journal is append-only and the web side appends to it too, so nothing
   guarantees the file is sorted. A replay walked out of order would take an
   offer, then take one that arrived before it finished. */
(function () {
  var forwards = [], backwards = [];
  for (var i = 0; i < 60; i++) forwards.push(offer(i * 3, 10, 20));
  for (var j = 59; j >= 0; j--) backwards.push(offer(j * 3, 10, 20));
  var a = A.replay(A.runs(A.usable(forwards), 30), 0);
  var b = A.replay(A.runs(A.usable(backwards), 30), 0);
  eq('a shuffled journal replays the same way', b.trips, a.trips);
  eq('...and earns the same', b.earned, a.earned);
})();

/* ---- what it claims, and what it declines to claim ---- */
(function () {
  var offers = [];
  for (var m = 0; m < 900; m += 4) {
    if (m % 120 > 90) continue;
    offers.push(m % 12 === 0 ? offer(m, 20, 30) : offer(m, 6, 30));
  }
  var a = A.advise(offers, { target: 10 });
  ok_('an answer knows how many separate runs it is built from', a.runs >= 1);
  ok_('...and over how long', a.hours > 0);
  if (!a.ready) {
    ok_('...or refuses with a reason the page can render', !!a.reason);
  } else {
  ok_('...and how many trips the suggested line would have meant', a.trips > 0);

  // The improvement is a ratio on purpose. A dollar figure per hour would
  // depend on how much of the recorded time was really driving - the one thing
  // this cannot know - and on the recording it was built from that figure
  // ranged from $22 to $78 while the ratio stayed between +19% and +25%.
  ok_('the gain over a too-high target is positive', a.gain > 0);
  eq('nothing claims a dollars-per-hour the driver would earn', a.perHour, undefined);
  eq('nor an earnings figure', a.earned, undefined);

  }
  // No current target given, nothing to compare against, so no claim.
  eq('with no target set there is no comparison',
     A.advise(offers).gain, null);

  // A line nothing clears is a shift spent parked. The ratio is undefined
  // because the denominator is a driver earning nothing, and reporting that as
  // "no comparison available" would bury the one case where the target is
  // doing visible harm.
  var parked = A.advise(offers, { target: 500 });
  eq('a target nothing clears takes nothing', parked.current.trips, 0);
  eq('...which is not a missing comparison', parked.currentTakesNothing, true);
  eq('...and not a ratio either', parked.gain, null);
  eq('a workable target is not flagged that way',
     A.advise(offers, { target: 10 }).currentTakesNothing, false);
})();

/* ---- when the thresholds disagree, say so ---- */
(function () {
  // A recording whose whole character changes with where it is cut: a dense
  // burst of poor offers, then long gaps around a few excellent ones.
  var offers = [];
  for (var i = 0; i < 90; i++) offers.push(offer(i * 1.5, 4, 25));
  for (var j = 0; j < 12; j++) offers.push(offer(200 + j * 37, 40, 25));
  var a = A.advise(offers, { target: 25 });
  // Same shape as above, and the else arm here was `ok_(..., true)` — a check
  // that cannot fail, standing in for three that would not run. Whether this
  // market is answerable or refused, the fields it reports on are the claim:
  // a refusal has to name its reason, and an answer has to carry what it saw.
  if (a.ready) {
    ok_('a disagreement between thresholds is reported, not averaged away',
        typeof a.stable === 'boolean');
    ok_('...with the spread it saw', typeof a.spread === 'number');
    ok_('...and every threshold it asked at', a.checkedAt.length > 1);
  } else {
    ok_('...or it refuses, and names which refusal (reason: %s)'
          .replace('%s', String(a.reason)),
        ['thin', 'trips', 'unsettled', 'nolinehelps'].indexOf(a.reason) >= 0);
  }
})();

/* ---- the same offers, chopped up differently, must not change the answer ---- */
/* The driver's whole point. Their record is fragmented — four runs across ten
   hours with holes of 35 minutes, 39 minutes and nearly three hours — and the
   first version of this replay billed each run only from its first offer to its
   last, while keeping the full fare of a trip accepted near the end. One free
   trip per run: the more a recording was broken up, the higher the apparent
   rate and the higher the line that won. Measured at four runs of ten offers it
   reported $200/hr where the honest figure was $46. */
(function () {
  // Four runs, each nine minutes of cheap offers ending in a 30-minute fare.
  var offers = [];
  for (var r = 0; r < 4; r++) {
    for (var i = 0; i < 10; i++) {
      offers.push(i === 9 ? offer(r * 600 + i, 30, 30) : offer(r * 600 + i, 3, 30));
    }
  }
  var out = A.replay(A.runs(A.usable(offers), 30), 20);
  eq('four end-of-run fares are taken', out.trips, 4);
  eq('...and paid', out.earned, 120);
  // 4 runs x 9 min of offers = 36 min, plus 4 x 30 min of driving = 156 min.
  eq('...with all four trips on the clock', Math.round(out.hours * 60), 156);
  eq('...so the rate is the honest one, not four times it',
     Math.round(out.perHour), 46);

  // The same offers at the same spacing, cut into different numbers of runs.
  // Either the recommendation holds, or it refuses — what it must not do is
  // quietly climb with fragmentation while still reporting itself as stable.
  function chopped(runCount) {
    var out = [], per = Math.floor(200 / runCount), at = 0;
    for (var k = 0; k < runCount; k++) {
      for (var i = 0; i < per; i++) out.push(offer(at + i * 2.5, i % 3 === 0 ? 20 : 6, 25));
      at += per * 2.5 + 120;
    }
    return out;
  }
  var answers = [1, 2, 4, 10].map(function (n) {
    var a = A.advise(chopped(n), { target: 25 });
    return a.ready ? a.suggested : null;
  }).filter(function (v) { return v !== null; });
  if (answers.length > 1) {
    var swing = Math.max.apply(null, answers) - Math.min.apply(null, answers);
    ok_('breaking the same offers into more runs does not raise the line', swing <= 6);
  } else {
    ok_('...or it declines to answer, which is also correct', true);
  }
})();

/* ---- refusing, with a reason the page can act on ---- */
(function () {
  // A market where being selective buys nothing: every offer is the same, so
  // taking everything is exactly as good as any line. The plateau reaches zero,
  // and the bottom of that plateau is $0 — "set your target to nothing".
  var flat = [];
  for (var i = 0; i < 200; i++) flat.push(offer(i * 3, 10, 20));
  var a = A.advise(flat, { target: 25 });
  eq('a market with nothing to choose between offers no line', a.ready, false);
  eq('...and says that is what happened', a.reason, 'nolinehelps');
  eq('...rather than recommending zero', a.suggested, undefined);

  // Not enough yet.
  var thin = [];
  for (var j = 0; j < 20; j++) thin.push(offer(j * 2, 10, 20));
  var t = A.advise(thin, { target: 25 });
  eq('too little is refused', t.ready, false);
  ok_('...with what it is waiting for', t.needOffers > 0 && t.needHours > 0);

  // Every refusal must carry something the page can render, or the panel
  // silently disappears and a driver cannot tell it from a broken feature.
  [flat, thin, [], [offer(0, 10, 20)]].forEach(function (set, i) {
    var r = A.advise(set, { target: 25 });
    if (!r.ready) {
      ok_('refusal ' + i + ' can be explained',
          typeof r.offers === 'number' && typeof r.hours === 'number');
    }
  });
})();


/* --- two orders at once ---------------------------------------------------
 *
 * The arithmetic behind stacking, and — as much the point — the cases where it
 * has to refuse. This rig cannot see a map, so every claim it makes here has to
 * be true whatever the two routes turn out to look like.
 */
(function () {
  var SET = { target: 25, band: 15, costPerMile: 0.3 };
  var T0 = 1700000000000;
  function active(o) {
    return { pay: 12, minutes: 30, miles: 8, cost: 2.4, acceptedAt: T0,
             ...o };
  }
  function newOffer(o) { return { pay: 9, minutes: 20, miles: 6, cost: 1.8, ...o }; }

  // Ten minutes into a thirty-minute job: twenty left, two thirds of the fare
  // still to earn.
  var s = A.stack(active(), newOffer(), SET, T0 + 10 * 60000);
  ok_('a stack is worked out', !!s);
  eq('...with the right time left on the old order', s.leftMinutes, 20);
  // 12 - 2.4 = 9.60 net, two thirds of it = 6.40, plus 9 - 1.8 = 7.20.
  eq('...pro-rating the old order rather than counting it whole', s.pay, 13.6);
  eq('...worst case is the two times added', s.maxMinutes, 40);
  eq('...best case is the longer of the two', s.minMinutes, 20);
  eq('...and the worst rate divides by the worst time', s.worst, 20.4);
  eq('...the best rate by the best', s.best, 40.8);

  // The bound has to be a bound: nothing that could happen on any map may fall
  // outside it, and the order must never invert.
  ok_('the range is the right way round', s.best >= s.worst);
  ok_('...and the honest floor is the no-sharing case', s.worst <= s.best);

  // ACCEPT only when the WHOLE range clears the line. A range straddling the
  // target is a maybe, and a maybe drawn in green is a wrong answer.
  eq('a range straddling the target is not a green light', s.state, 'warn');
  eq('...it is green only when even the worst case clears it',
     A.stack(active(), newOffer({ pay: 30 }), SET, T0 + 10 * 60000).state, 'go');
  eq('...and red when even the best case does not',
     A.stack(active(), newOffer({ pay: 1, cost: 0 }), SET, T0 + 10 * 60000).state, 'no');

  // The claim that does not need the geography: better than just finishing,
  // even with nothing shared.
  // A real running cost on both sides, because `cost: 0` is not a tidier
  // fixture — it is the gross case, and this claim may not be made on it.
  ok_('a better-paying second job beats finishing alone',
      A.stack(active(), newOffer({ pay: 40 }), SET, T0 + 10 * 60000).sure);
  eq('...and a worse-paying one does not',
     A.stack(active(), newOffer({ pay: 1 }), SET, T0 + 10 * 60000).sure, false);

  // ...and it is not made at all when the offer printed no chargeable
  // distance. `sure` is the one clause stated without a hedge — the only one
  // the 3.5" hat has room for — and on a gross offer it is comparing a ceiling
  // with a net rate, which is the mixing of two kinds of money that caps
  // `state` seventeen lines above it. A pay of 40 against a held job of 12
  // clears by any measure; the point is that the rig will not say so.
  //
  // NULL, not false. Withheld and answered-no were the same value here, and a
  // reader cannot undo that: the offers page printed `sure ? yes : 'no — the
  // worst end is below finishing alone'` and so announced the opposite of the
  // truth on every withheld pair. This case is one — pay 40 against a held 12
  // clears comfortably — so `false` here would be a wrong answer, not a
  // missing one.
  eq('the unhedged claim is withheld when the offer has no cost taken off',
     A.stack(active(), newOffer({ pay: 40, cost: 0 }), SET, T0 + 10 * 60000).sure,
     null);
  ok_('...and withheld is a different value from answered-no, or no reader '
      + 'downstream can tell them apart',
      A.stack(active(), newOffer({ pay: 40, cost: 0 }), SET, T0 + 10 * 60000).sure
      !== A.stack(active(), newOffer({ pay: 1 }), SET, T0 + 10 * 60000).sure);
  ok_('...and the pair is still reported, marked as a ceiling',
      A.stack(active(), newOffer({ pay: 40, cost: 0 }), SET, T0 + 10 * 60000).uncosted);
  // The asymmetry is deliberate. A gross HELD job inflates netA, which sits in
  // both sides of the comparison — but `alone` divides it by the time left and
  // `worst` by that plus the new job, so the right-hand side rises faster and
  // the claim gets harder to make. Understating is the safe direction and
  // costs nothing to allow.
  ok_('...while a gross HELD job does not withhold it, because it understates',
      A.stack(active({ cost: 0 }), newOffer({ pay: 40 }), SET, T0 + 10 * 60000).sure);

  // Refusals. Each of these would otherwise put a second job's time against a
  // first job's pay and call it a rate.
  eq('no active order, no stack', A.stack(null, newOffer(), SET, T0), null);
  eq('no offer, no stack', A.stack(active(), null, SET, T0), null);
  eq('an order already over is not stacked onto',
     A.stack(active(), newOffer(), SET, T0 + 31 * 60000), null);
  eq('...nor one that ends exactly now',
     A.stack(active(), newOffer(), SET, T0 + 30 * 60000), null);
  eq('an order with no stated time is not stacked onto',
     A.stack(active({ minutes: null }), newOffer(), SET, T0), null);
  eq('...nor an offer with none', A.stack(active(), newOffer({ minutes: null }), SET, T0), null);
  eq('an offer with no payout is not stacked',
     A.stack(active(), newOffer({ pay: null }), SET, T0), null);
  eq('a zero-length order is refused rather than divided by',
     A.stack(active({ minutes: 0 }), newOffer(), SET, T0), null);
  // ...and so is a zero-length OFFER, which is the same division one field
  // along. `null` was already refused above by the is-it-a-number test, so a
  // guard covering only null looks complete and divides by zero on a real 0.
  eq('a zero-length offer is refused too',
     A.stack(active(), newOffer({ minutes: 0 }), SET, T0), null);
  eq('...and a negative one, which no card states and OCR can still produce',
     A.stack(active(), newOffer({ minutes: -5 }), SET, T0), null);

  // No accept time is not the same as no order. A rig restarted mid-delivery
  // knows the order and not the clock, and the honest reading of that is that
  // none of it has run yet — which is the pessimistic one.
  var noClock = A.stack(active({ acceptedAt: null }), newOffer(), SET, T0 + 99 * 60000);
  ok_('an order with no start time is still stacked, from the top', !!noClock);
  eq('...with all of its minutes still ahead', noClock.leftMinutes, 30);

  // Costs come off both sides, or the stacked figure is gross while every other
  // number on the same screen is net.
  var free = A.stack(active({ cost: 0 }), newOffer({ cost: 0 }), SET, T0 + 10 * 60000);
  ok_('mileage is deducted from the pair', free.pay > s.pay);

  // A figure rate() refused to score may not be re-scored here.
  //
  // rate() keeps `ready: true` and every number on an impossible reading so the
  // row reaches the journal, and withholds only the verdict. This function
  // looked at neither and rebuilt one. The real pair: held $11.84 / 20 min, the
  // next card's pay read as $1184 — headline blanked to "--", CHECK THE PAY,
  // and beneath it in green "$1791–$3580/hr · beats finishing alone".
  eq('an offer the reading doubted gets no pair verdict',
     A.stack(active(), newOffer({ pay: 1184, doubt: 'pay' }), SET, T0 + 10 * 60000),
     null);
  eq('...and neither does a doubted order in the car',
     A.stack(active({ doubt: 'time' }), newOffer(), SET, T0 + 10 * 60000), null);
  // The gate is the flag and not the size of the number: doubt() is where that
  // judgement lives, and a second opinion here is a second thing to drift.
  ok_('...while the same figures without the doubt are still judged',
      !!A.stack(active(), newOffer({ pay: 1184 }), SET, T0 + 10 * 60000));

  // An upper bound may not clear a net target — rate()'s rule, applied to a
  // pair. `target` was drawn against rates with running costs already off; a
  // card that printed no distance leaves nothing to take off, so the money is
  // gross and the comparison is between two different kinds of dollar.
  var noMiles = A.stack(active(), newOffer({ pay: 30, cost: 0 }), SET, T0 + 10 * 60000);
  ok_('a pair with nothing charged for the miles says so', noMiles.uncosted);
  eq('...and is capped at a close call however well it reads',
     noMiles.state, 'warn');
  ok_('...on a range that would otherwise have been green',
      noMiles.worst >= SET.target);
  // The held order counts too: either side being gross makes the pair gross,
  // and this is the case nothing on the driving screen would otherwise explain
  // — the note above the verdict only speaks about the offer.
  eq('an order in the car with no distance caps the pair as well',
     A.stack(active({ cost: 0 }), newOffer({ pay: 30 }), SET, T0 + 10 * 60000).state,
     'warn');
  // ...and the cap only exists because a cost per mile is configured. With
  // none set, `target` is a gross line and nothing is missing.
  eq('with no running cost configured there is nothing to cap',
     A.stack(active({ cost: 0 }), newOffer({ pay: 30, cost: 0 }),
             { target: 25, band: 15, costPerMile: 0 }, T0 + 10 * 60000).state,
     'go');
  // Capped, not demoted: below the floor it is still a PASS, exactly as
  // rate() leaves it.
  eq('...and a bad pair with no distance is still a pass',
     A.stack(active(), newOffer({ pay: 1, cost: 0 }), SET, T0 + 10 * 60000).state,
     'no');
})();

/* ---- where the two jobs end ---------------------------------------------
 *
 * Not a distance. The driver's ask was "close enough so that I don't take two
 * orders that end up in completely different places", so the only output that
 * matters is a veto, and it is deliberately asymmetric: a wrong "elsewhere"
 * costs a stack that could have been taken, a wrong "near" costs an hour and a
 * late delivery. All the addresses below are the driver's own, off real cards. */

eq('a town agreeing with only one quadrant known is the weaker claim',
   A.sameArea('Park Pl, Solvane', 'Cobalt Dr NW & Ember Ln NW, Solvane'), 'same-town');
eq('...and a town AND quadrant agreeing is the stronger one',
   A.sameArea('Holby Place Dr NW & Marlestock Pl NW, Ivyhame',
              'Marrowhill Walk NW & Pellsbourn Trl NW, Ivyhame'), 'same-side');
// 354 of the agreeing pairs on file are Solvane NE to Solvane NE, and northeast
// Solvane is not a neighbourhood. Saying "same side of town" is what was
// actually checked; saying "nearby" would be a promise the cards cannot keep.
eq('...which is a side of town, not a neighbourhood',
   A.sameArea('Varmor Cir NE & Varmor Dr NE, Solvane',
              'N Highland Ave NE & Saint Louis Pl NE, Solvane'), 'same-side');
eq('a different town is somewhere else',
   A.sameArea('Holby Place Dr NW & Marlestock Pl NW, Ivyhame',
              'Lakeview Ter & Windmill Dr, Dorvan'), 'elsewhere');
eq('...the twenty-mile pair the driver actually stacked',
   A.sameArea('Pochard Ridge Rd & Pearl Dale Rd, Telby',
              'Morvaine Meadows Pkwy NW, Harrowen'), 'elsewhere');
eq('...and the same town on opposite sides of it is too',
   A.sameArea('Cobalt Dr NW & Ember Ln NW, Solvane',
              'E Twin Oaks Dr SE & Spruce Dr, Pyrnel'), 'elsewhere');

/* --- handing a place to a map --------------------------------------------
 *
 * No coordinates are computed anywhere for this, and none are needed: the card
 * names places in words and a map takes words. The query goes to Google as
 * text and Google resolves it, in the driver's browser, when they press it.
 *
 * That is the safer design and not merely the cheaper one. A geocoder run by
 * the rig turns a misread street into a confident coordinate and then into a
 * distance on the panel - wrong, and silent. Opened as a map, the same
 * misreading is a pin in the wrong place, which a person spots at a glance. */

eq('a cross-street goes to a map as the card wrote it',
   A.mapSearch('Toval Ct & Manchester Ln, Villa Mora'),
   'https://www.google.com/maps/search/?api=1&query='
   + 'Toval%20Ct%20%26%20Manchester%20Ln%2C%20Villa%20Mora');
// The ampersand is the whole point of encoding this rather than pasting it:
// 72% of this driver's distinct dropoffs are cross-streets, so an unencoded
// "&" would truncate the query on nearly three quarters of them.
eq('...with the ampersand encoded, not ending the query',
   A.mapSearch('Oak Ln & Elm St').indexOf('%26') > 0, true);
// ...and a pair of bare initials is not a cross-street. Every real place has a
// word in it, so two letters running is the floor - without it "S & B" from an
// icon row opens a map of somewhere confident and irrelevant.
eq('two initials are not a place', A.mapSearch('A & B'), null);

eq('two ends become a route with driving directions',
   A.mapRoute('Grace St & Hidden Forest Ct, Harrowen', 'Belvan Rd, Harrowen'),
   'https://www.google.com/maps/dir/?api=1'
   + '&origin=Grace%20St%20%26%20Hidden%20Forest%20Ct%2C%20Harrowen'
   + '&destination=Belvan%20Rd%2C%20Harrowen&travelmode=driving');

// The refusals. A link to a map of somewhere irrelevant is worse than no link:
// it costs a press and a moment's belief, and the driver is deciding.
eq('icon-row scrap is not a place', A.mapSearch('} :'), null);
eq('a single letter is not a place', A.mapSearch('j'), null);
eq('nothing is not a place', A.mapSearch(''), null);
eq('and neither is a missing one', A.mapSearch(null), null);
eq('a route needs both ends', A.mapRoute('Belvan Rd, Harrowen', null), null);
eq('...either of them', A.mapRoute(null, 'Belvan Rd, Harrowen'), null);

// The route rides on the stack advice, because that is where the question is
// asked: both ends are DROPOFFS, which is how far apart the two jobs finish.
(function () {
  var now = 1700000000000;
  var held = { pay: 16.05, minutes: 36, acceptedAt: now - 5 * 60000,
               dropoff: 'Grace St & Hidden Forest Ct, Harrowen' };
  var offer = { pay: 12.0, minutes: 24, miles: 6.6, ready: true,
                dropoff: 'Toval Ct & Manchester Ln, Villa Mora' };
  var cfg = { target: 25, band: 15, costPerMile: 0.3 };
  var s = A.stack(held, offer, cfg, now);
  eq('the stack line carries a route between the two ends',
     typeof s.route === 'string' && s.route.indexOf('Villa%20Mora') > 0, true);
  eq('...and still says what it checked in the card\'s own words',
     s.ends, 'elsewhere');

  // Half of real pairs name only one end, and a route to nowhere is not an
  // answer - it is a control that opens a map of the wrong thing.
  var blind = A.stack({ pay: 16.05, minutes: 36, acceptedAt: now - 5 * 60000,
                        dropoff: null }, offer, cfg, now);
  eq('no route when the order in the car ends nowhere named',
     blind.route, null);
}());

/* --- the address scanned off the screen after the accept ------------------
 *
 * An offer card carries no ZIP - Uber prints "Customer dropoff" and no address
 * until the job is taken - so everything below is reachable only once the
 * driver has pressed the button and the rig has read the screen that follows.
 * It is the finest key available and it changes the answer where the answer was
 * weakest: 44% of this driver's placed dropoffs are in Solvane, which is 135
 * square miles, and a metro ZIP is a few. */

// The integration that had to land with the parser or the feature would have
// gone backwards. PLACE_TOWN anchors on the END of the string and a full
// address ends in a ZIP, so before PLACE_ZIP was stripped first, area() of a
// scanned address was null - and the geography went SILENT on exactly the
// orders the scan was added to rescue.
eq('an address is a place, not a null',
   JSON.stringify(A.area('1234 Daffodil Ln, Gorrel Springs, GA 90727')),
   JSON.stringify({ town: 'gorrel springs', quadrant: null, zip: '90727' }));
eq('...and a card-derived place still is one',
   JSON.stringify(A.area('Morvaine Rd NW, Tellmoor')),
   JSON.stringify({ town: 'tellmoor', quadrant: 'NW', zip: null }));

eq('one ZIP is the strongest thing these two can agree on',
   A.sameArea('1234 Daffodil Ln, Gorrel Springs, GA 90727',
              '88 Lilac Springs Dr, Gorrel Springs, GA 90727'), 'same-zip');
eq('...and it outranks the town, which is the point of scanning at all',
   A.sameArea('55 Plumleigh St NE, Solvane, GA 90803',
              '9 Hedgmont Ave NE, Solvane, GA 90803'), 'same-zip');

// The asymmetry, and the reason it is not symmetric. ZIPs tile finely, so two
// that merely differ are often next door - concluding "elsewhere" from that
// would refuse stacks a mile apart. A fine-grained key is safe for
// STRENGTHENING a near and never for manufacturing a far, because a wrong
// "elsewhere" costs a fare and a wrong "near" costs an hour and a rating.
// Deciding how far apart two different ZIPs are needs their centroids, which
// this rig does not have and will not guess at.
eq('two ZIPs that differ are not evidence of distance',
   A.sameArea('55 Plumleigh St NE, Solvane, GA 90803',
              '9 Boulevard NE, Solvane, GA 90812'), 'same-side');
eq('...and inside one town they are still the same town',
   A.sameArea('1 Oak Ln, Gorrel Springs, GA 90727',
              '2 Elm St, Gorrel Springs, GA 90744'), 'same-town');
// ...but a different TOWN still is, exactly as before. The ZIP adds a stronger
// agreement; it takes nothing away from the veto that was already there.
eq('a different town is still somewhere else, ZIP or no ZIP',
   A.sameArea('1234 Daffodil Ln, Gorrel Springs, GA 90727',
              '12 Oak Ln, Harrowen, GA 90660'), 'elsewhere');

// A scanned address on one side and a card-read cross-street on the other,
// which is the ordinary case: the order in the car was scanned, the offer being
// judged is a card. One being precise says nothing about the other.
eq('a scanned end and a card-read end still compare',
   A.sameArea('1234 Daffodil Ln, Gorrel Springs, GA 90727',
              'Lilac Springs Dr, Gorrel Springs'), 'same-town');
eq('...and disagree when they should',
   A.sameArea('1234 Daffodil Ln, Gorrel Springs, GA 90727',
              'Belvan Rd, Harrowen'), 'elsewhere');
eq('a ZIP on one side alone promises nothing',
   A.sameArea('Morvaine Rd NW, Tellmoor', 'GA 90727'), null);

// Solvane alone covers 250 of the 960 places the parser reads off these cards,
// so the town on its own is far too coarse. The quadrant is what splits it, and
// the split is real: the Solvane dropoffs on file run NE 50, NW 20, SE 10, SW 5.
eq('the same town on opposite quadrants is somewhere else',
   A.sameArea('Cobalt Dr NW & Ember Ln NW, Solvane',
              'Ashewood Ave SE & Woodland Ave SE, Solvane'), 'elsewhere');
// The card's icon row lands between the comma and the town. All four of these
// are real dropoffs off this driver's cards.
eq('a stray glyph before the town does not hide it',
   A.area('Grace St & Hidden Forest Ct, } Harrowen').town, 'harrowen');
eq('...nor do several of them',
   A.area('Tobey Trier Dr & New Hythe Dr, , : Gorrel Springs').town, 'gorrel springs');
eq('...nor a stray capital',
   A.area('Sedgemont Pkwy & Haysmore Dr, E Harrowen').town, 'harrowen');
// ...and the same mark in lower case, which is the same mark. Taking one and
// refusing the other is not a rule about towns, it is an accident of which
// glyph tesseract picked - and it left area() returning null on 25 of the 1528
// places on file, with the town printed perfectly plainly beside the furniture.
// All four of these are real dropoffs off this driver's cards.
eq('...nor a stray letter in lower case, which is the same icon',
   A.area('Daffodil Ln & Lilac Springs Dr, j Gorrel Springs').town,
   'gorrel springs');
eq('...whichever letter the icon came back as',
   A.area('Grant Dr NW & Russell Dr NW, i Tellmoor').town, 'tellmoor');
eq('...including one that is also an English word',
   A.area('Campus Loop Rd NW & Owl Dr, a Tellmoor').town, 'tellmoor');
eq('...and mixed in among the glyphs',
   A.area('Hazel Springs Rd & Moorvel Dr, j 4 Harrowen').town, 'harrowen');
// A whole lower-case WORD is not the icon row, and must not be skipped: it is
// either part of the name or evidence this is not an address at all.
eq('a whole lower-case word before the town is not stray furniture',
   A.area('Cobalt Dr NW, near Harrowen').town, null);
eq('a town after a full stop is still the town',
   A.area('Triple Branches Ln & Tamarack Ct. Dorvan').town, 'dorvan');
// ...but the abbreviation that ate the comma must not become one.
eq('a street abbreviation is not a town', A.area('Vosk Pkwy. NW').town, null);
eq('...and a two-letter state code is not one either',
   A.area('Somewhere, IL'), null);

// A quadrant has to be a word of its own. 28 of the places on file contain an
// ALL-CAPS word - "HOME DEPOT 0156", "GOODFELLAS PIZZA & WINGS", "MIDTOWN" - and
// TELLMOOR has an NE inside it. A town that shouts must not donate a compass
// point it never printed, or two dropoffs in the same town read as opposite
// sides of it.
eq('a capitalised town does not donate a quadrant',
   A.sameArea('HOME DEPOT 0156 I Gorsewick Dr, TELLMOOR',
              'Vosk Place Ln NW, Tellmoor'), 'same-town');

// OCR shouts: this driver's cards carry "VOSK PKWY & MARS" and "shallowford rd".
// A town that came back in capitals is the same town.
eq('a town in capitals is the same town',
   A.sameArea('Vosk Pkwy NW, IVYHAME', 'Main St NW, Ivyhame'), 'same-side');

// --- one town, read two ways ------------------------------------------------
//
// PLACE_TOWN allows a second capitalised word because towns have them, and it
// anchors on the end of the string - so one more capitalised word out of the
// OCR joins the town. 21 of the 73 distinct town readings on file are a real
// town with a junk word stuck to it (`Ivyhame Page`, `Tellmoor State`,
// `Harrowen BORE`), and 96 pairs of real dropoffs were being called `elsewhere`
// on that alone.
eq('a junk word stuck to the town does not make it another town',
   A.sameArea('Vosk Pkwy NW, Ivyhame', 'Main St, Ivyhame Page'), null);
eq('...in either order',
   A.sameArea('Main St, Ivyhame Page', 'Vosk Pkwy NW, Ivyhame'), null);
// The other shape, and the reason dropping the second word is not the fix: the
// regex anchors on the end, so `Loamy Springs` would read as `springs` and the
// two readings would stop relating at all.
eq('...and a town clipped short of its second word is the same town',
   A.sameArea('Ermengar Dr, Loamy Springs',
              'Plumleigh Penwoody Rd, Loamy'), null);
// It withdraws an `elsewhere`; it never manufactures a `near`. Staking the
// expensive mistake - an hour and a rating - on a guess about OCR damage is
// exactly what this rule must not do.
eq('...but two readings that merely COULD be one town are never called near',
   ['same-town', 'same-side', 'same-zip'].indexOf(
     A.sameArea('Vosk Pkwy NW, Ivyhame', 'Main St, Ivyhame Page')), -1);
// The word boundary is what makes it safe. Harlowe and Harloweville are two
// different Georgia towns, 150 miles apart.
eq('a town whose name merely starts the same is still elsewhere',
   A.sameArea('Main St, Harlowe', 'Tarnhead Hwy, Harloweville'), 'elsewhere');
// And getting past the town veto is not a pass on the quadrant one.
eq('two readings that could be one town still disagree about a quadrant',
   A.sameArea('Vosk Pkwy NW, Ivyhame', 'Main St SE, Ivyhame Page'), 'elsewhere');

// Half of real pairs land here, and saying nothing is the answer they get.
eq('a dropoff the card did not name says nothing',
   A.sameArea('Rackie St NW & Spring St NW, Solvane', null), null);
eq('...nor does a place with neither a town nor a quadrant',
   A.sameArea('Somewhere', 'Elsewhere'), null);
eq('a shared quadrant alone is a whole side of the metro, not a promise',
   A.sameArea('George Tuslee Pkwy NW', 'Vosk Place Ln NW, Tellmoor'), null);

// The veto rides on stack(), which is what the driving screen reads.
var heldFar = { pay: 12, minutes: 30, cost: 1, acceptedAt: 0,
                dropoff: 'Pochard Ridge Rd & Pearl Dale Rd, Telby' };
var offerFar = { pay: 10, minutes: 20, cost: 1,
                 dropoff: 'Morvaine Meadows Pkwy NW, Harrowen' };
var far = A.stack(heldFar, offerFar, { target: 25 }, 0);
eq('stack() reports where the pair ends', far.ends, 'elsewhere');
eq('...and still reports the money, which the geography only qualifies',
   typeof far.worst === 'number' && typeof far.best === 'number', true);
var near = A.stack(heldFar,
   { pay: 10, minutes: 20, cost: 1, dropoff: 'Pearl Dale Rd, Telby' },
   { target: 25 }, 0);
eq('...and says so when they end in the same place', near.ends, 'same-town');
var blind = A.stack(heldFar, { pay: 10, minutes: 20, cost: 1 }, { target: 25 }, 0);
eq('...and says nothing when the second card named nowhere', blind.ends, null);

/* ---- every order in the car at once (stackMany, Stage 6) -----------------
 *
 * With one order in the car stackMany IS stack: the same fields, the same
 * values, the same order, to the byte. Held against stack() AS IT STOOD before
 * there was a stackMany (bf6c403, copied below with its comments taken out and
 * nothing else changed but the one switch said below), over every pair the
 * parser's own corpus makes: each card tests/fixtures/cases.json holds that
 * rate() scores, against every other as the order in the car, at three
 * points into the held job and with and without a running cost. A frozen
 * copy and not the live one, because "stack() equals stackMany([a])" is true
 * by construction once one calls the other — the question is whether either
 * moved.
 *
 * Save one line on one kind of card. An Uber add-on's minutes are what the
 * trip grows by, so with one order in the car its shortest time is the held
 * order's left plus those, which is also the longest: the frozen copy drew
 * it as an ordinary offer that might ride along, with a best end no trip
 * could reach. So the copy takes one switch, `asAddOn`, and that one line
 * (the shortest time) is all it changes: every field after it, `state`
 * included, is worked out by the frozen arithmetic and not copied off the
 * live answer, which an earlier draft did (a live 'go' that should have
 * been 'no' would have passed beside a copy that also said 'go'). Against
 * an add-on the live answer is held to the copy with the switch on; and the
 * switch may only move `minMinutes` and `best` to `maxMinutes` and `worst`,
 * and `state` only DOWN, from a CLOSE CALL the unreachable best end earned
 * to a pass: never up, never off a 'go', a 'warn' left only where the money
 * is a ceiling (the uncosted cap, which is decided on `worst`). How many
 * pairs move is said in the lines' names. */
(function () {
  var P = require('../offer-parser.js');
  var C = require('./fixtures/cases.json');
  function num(v) { return (typeof v === 'number' && isFinite(v)) ? v : null; }
  function stackAsItStood(active, offer, settings, now, asAddOn) {
    if (!active || !offer) return null;
    var target = (settings && typeof settings.target === 'number')
      ? settings.target : 0;
    if (active.doubt || offer.doubt) return null;
    var totalA = num(active.minutes);
    var payA = num(active.pay);
    var minB = num(offer.minutes);
    var payB = num(offer.pay);
    if (totalA === null || payA === null || minB === null || payB === null) return null;
    if (!(totalA > 0) || !(minB > 0)) return null;
    var startedAt = num(active.acceptedAt);
    var elapsed = (startedAt === null || typeof now !== 'number')
      ? 0 : Math.max(0, (now - startedAt) / 60000);
    var left = Math.max(0, totalA - elapsed);
    if (left <= 0) return null;
    var costA = num(active.cost) || 0;
    var costB = num(offer.cost) || 0;
    var netA = (payA - costA) * (left / totalA);
    var netB = payB - costB;
    var money = netA + netB;
    var costPerMile = (settings && typeof settings.costPerMile === 'number')
      ? settings.costPerMile : 0;
    var uncosted = costPerMile > 0 && (costA === 0 || costB === 0);
    var offerGross = costPerMile > 0 && costB === 0;
    var maxMinutes = left + minB;
    var minMinutes = asAddOn ? left + minB : Math.max(left, minB);
    var worst = money / (maxMinutes / 60);
    var best = money / (minMinutes / 60);
    var alone = netA / (left / 60);
    return {
      leftMinutes: Math.round(left * 10) / 10,
      minMinutes: Math.round(minMinutes * 10) / 10,
      maxMinutes: Math.round(maxMinutes * 10) / 10,
      pay: Math.round(money * 100) / 100,
      worst: Math.round(worst * 100) / 100,
      best: Math.round(best * 100) / 100,
      alone: Math.round(alone * 100) / 100,
      sure: offerGross ? null : worst >= alone,
      ends: A.sameArea(active && active.dropoff, offer && offer.dropoff),
      route: A.mapRoute(active && active.dropoff, offer && offer.dropoff),
      uncosted: uncosted,
      state: (uncosted && worst >= target) ? 'warn'
           : worst >= target ? 'go'
           : (best >= target ? 'warn' : 'no')
    };
  }
  // Every card the corpus holds, read and scored as the scanner would, under
  // a running cost and under none, and typed as its screen as the offer line
  // is — an Uber add-on among them.
  var sets = [{ target: 25, band: 15, costPerMile: 0.3 }, { target: 25, band: 15 }];
  var cards = sets.map(function () { return []; });
  Object.keys(C).forEach(function (k) {
    if (!Array.isArray(C[k])) return;
    C[k].forEach(function (c) {
      if (!c || typeof c.text !== 'string') return;
      sets.forEach(function (set, i) {
        var p = P.parse(c.text);
        var r = P.rate(p, set);
        if (!r.ready) return;
        cards[i].push(Object.assign({}, r, {
          pay: p.pay, pickup: p.pickup || null, dropoff: p.dropoff || null,
          screen: P.screenType(c.text).screen }));
      });
    });
  });
  var T0 = 1700000000000;
  var compared = 0, said = 0, differ = [], addOns = 0, moved = 0, stepped = 0, badStep = [];
  // What the switch may move, and how: the two optimistic fields to the
  // pessimistic ones, `state` down only, nothing else at all.
  function stepOk(was, now) {
    if (!was || !now) return was === now;
    var rest = Object.assign({}, now, { minMinutes: was.minMinutes, best: was.best,
                                        state: was.state });
    if (JSON.stringify(rest) !== JSON.stringify(was)) return false;
    if (now.minMinutes !== now.maxMinutes || now.best !== now.worst) return false;
    if (now.state === 'warn' && !now.uncosted) return false;
    return now.state === was.state || (was.state === 'warn' && now.state === 'no');
  }
  cards.forEach(function (some, i) {
    some.forEach(function (h) {
      some.forEach(function (o) {
        if (h === o) return;
        if (o.screen === 'uber.addon') addOns++;
        [0, 7, 25].forEach(function (into) {
          var held = Object.assign({}, h, { acceptedAt: T0 });
          var now = T0 + into * 60000;
          var frozen = stackAsItStood(held, o, sets[i], now);
          var was = JSON.stringify(frozen);
          if (o.screen === 'uber.addon') {
            var carded = stackAsItStood(held, o, sets[i], now, true);
            was = JSON.stringify(carded);
            if (was !== JSON.stringify(frozen)) moved++;
            if (frozen && carded && carded.state !== frozen.state) stepped++;
            if (!stepOk(frozen, carded)) {
              badStep.push(JSON.stringify(frozen) + ' / ' + was);
            }
          }
          var one = JSON.stringify(A.stack(held, o, sets[i], now));
          var many = JSON.stringify(A.stackMany([held], o, sets[i], now));
          compared++;
          if (was !== 'null') said++;
          if (one !== was || many !== was) differ.push(was + ' / ' + many);
        });
      });
    });
  });
  eq('stackMany of one held is stack, every field, over the corpus pairs (' + moved
     + ' against an add-on with best brought down to worst)',
     differ.length + ' of ' + compared + (differ.length ? ': ' + differ[0] : ''),
     '0 of ' + compared);
  eq('...and against an add-on the verdict only ever steps down, warn to no (' + stepped
     + ' stepped)', badStep.length ? badStep[0] : 'none up', 'none up');
  // ...and the corpus is a test of something: tens of thousands of pairs
  // with a range, the add-on card among the offers, and both kinds of money.
  ok_('...over enough pairs that say something (' + said + ' of ' + compared
      + ', ' + addOns + ' against an add-on card)', said > 50000 && addOns > 0 && moved > 0 && stepped > 0);
})();

/* One order in the car and Uber's add-on. Held: $12, 30 min, taken just
   now, so 30 min left and all $12 of it. The popup: "+$8.00, +10 min" —
   the trip grows from 30 to 40 min, stated, and there is no sharing to hope
   for. The money is $20 over 40 min, $30/hr, at both ends; drawn as an
   ordinary offer it was $20 over 30, $40/hr, a best end a third too high
   on the line the add-on is decided on. An ordinary card with the same
   figures keeps its range: it might ride along inside the held trip. */
(function () {
  var SET = { target: 25, band: 15 };
  var T0 = 1700000000000;
  var held = { pay: 12, minutes: 30, acceptedAt: T0 };
  var plain = A.stack(held, { pay: 8, minutes: 10 }, SET, T0);
  var shapes = [{ screen: 'uber.addon' }, { addon: true }, { addOn: true }].map(function (t) {
    var s = A.stack(held, Object.assign({ pay: 8, minutes: 10 }, t), SET, T0);
    return [s.minMinutes, s.maxMinutes, s.worst, s.best];
  });
  eq('one held and an add-on: best is worst, over the trip it grows to, however it is typed',
     JSON.stringify(shapes), JSON.stringify([[40, 40, 30, 30], [40, 40, 30, 30], [40, 40, 30, 30]]));
  eq('...and stackMany of one says the same as stack',
     JSON.stringify(A.stackMany([held], { pay: 8, minutes: 10, screen: 'uber.addon' }, SET, T0)),
     JSON.stringify(A.stack(held, { pay: 8, minutes: 10, screen: 'uber.addon' }, SET, T0)));
  eq('...where an ordinary card with the same figures keeps its range',
     JSON.stringify([plain.minMinutes, plain.maxMinutes, plain.worst, plain.best]),
     JSON.stringify([30, 40, 30, 40]));
})();

/* Two in the car and a third card offered. A taken at T0, 30 min, $12 less
   $2.40; B taken five minutes later, 40 min, $20 less $3; ten minutes in, A
   has 20 min left and B 35. Nothing shared, the car does all of A, all of B
   and the card one after another; the most shared, the longest of the three
   — B's 35, or the card's own when it is longer. */
(function () {
  var SET = { target: 25, band: 15, costPerMile: 0.3 };
  var T0 = 1700000000000;
  var a = { pay: 12, minutes: 30, cost: 2.4, acceptedAt: T0 };
  var b = { pay: 20, minutes: 40, cost: 3, acceptedAt: T0 + 5 * 60000 };
  var now = T0 + 10 * 60000;
  var short = A.stackMany([a, b], { pay: 9, minutes: 20, cost: 1.8 }, SET, now);
  var long = A.stackMany([a, b], { pay: 9, minutes: 50, cost: 1.8 }, SET, now);
  eq('a third offer against two held: the range is the sum and the larger single',
     JSON.stringify([short.minMinutes, short.maxMinutes, long.minMinutes, long.maxMinutes]),
     JSON.stringify([35, 75, 50, 105]));
  // 9.60 x 20/30 = 6.40, 17 x 35/40 = 14.875, and the card's 7.20: 28.475.
  // Alone is the two orders' 21.275 over the LONGER of their times left, 35
  // min — $36.47/hr — not over the 55 they would take one after the other.
  eq('with two held each order\'s money left is its net by its own share of minutes left, '
     + 'and alone is over the longest',
     JSON.stringify([short.pay, short.alone, short.leftMinutes, short.leftEach, short.heldCount]),
     JSON.stringify([28.48, 36.47, 35, [20, 35], 2]));
  // An order past its own minutes is still in the car and adds nothing; the
  // pair is weighed against what is left. Both past theirs: nothing to weigh.
  // Forty minutes in, A has none left and B five: 17 x 5/40 = 2.125 and the
  // card's 7.20, 9.325, which rounds in binary to 9.32.
  var late = A.stackMany([a, b], { pay: 9, minutes: 20, cost: 1.8 }, SET, T0 + 40 * 60000);
  eq('...an order past its own minutes adds no time and no money',
     JSON.stringify([late.minMinutes, late.maxMinutes, late.pay]),
     JSON.stringify([20, 25, 9.32]));
  eq('...and with both past theirs there is nothing to stack onto',
     A.stackMany([a, b], { pay: 9, minutes: 20, cost: 1.8 }, SET, T0 + 50 * 60000), null);
  eq('...a doubted order in the car, either of them, is no pair',
     A.stackMany([a, Object.assign({}, b, { doubt: 'time' })], { pay: 9, minutes: 20 }, SET, now),
     null);
  // One gross order of the two makes the sum gross.
  ok_('...and either order with no cost taken off makes the money a ceiling',
      A.stackMany([a, Object.assign({}, b, { cost: 0 })], { pay: 9, minutes: 20, cost: 1.8 },
                  SET, now).uncosted
      && !A.stackMany([a, b], { pay: 9, minutes: 20, cost: 1.8 }, SET, now).uncosted);
  // ...and no route between two ends: which one the car finishes at is the
  // detour's question.
  eq('...with no route link, which end is last being Map view\'s question',
     A.stackMany([Object.assign({}, a, { dropoff: 'Belvan Rd, Harrowen' }), b],
                 { pay: 9, minutes: 20, cost: 1.8, dropoff: 'Ruswold Rd, Harrowen' },
                 SET, now).route, null);

  /* Uber's add-on: "+15 min (+ 4.1 mi) total" is what the trip grows by,
     stated, so its share of the range is exactly that — the longest order's
     35 and 15 more, not "anywhere from 0 to 15 more". The most it can take
     is unchanged: everything one after another. Typed by the offer line's
     screen, or by the hold's own addOn. */
  var plain = A.stackMany([a, b], { pay: 9, minutes: 15, cost: 1.8 }, SET, now);
  var addOn = A.stackMany([a, b], { pay: 9, minutes: 15, cost: 1.8, screen: 'uber.addon' },
                          SET, now);
  var held = A.stackMany([a, b], { pay: 9, minutes: 15, cost: 1.8, addOn: true }, SET, now);
  eq('an add-on\'s range is its card\'s extension',
     JSON.stringify([addOn.minMinutes, addOn.maxMinutes, held.minMinutes,
                     plain.minMinutes, plain.maxMinutes]),
     JSON.stringify([50, 70, 50, 35, 70]));
  // ...and by the parser's own word (`addon`, offer_parser.is_addon), which
  // also knows the card whose leg lost its plus signs and kept the pay's.
  eq('an add-on typed by the parser\'s `addon` is the same add-on',
     A.stackMany([a, b], { pay: 9, minutes: 15, cost: 1.8, addon: true }, SET, now).minMinutes,
     50);

  /* Where they end. Telby for A, Harrowen for B, a card ending in Telby: the
     car goes to Harrowen whatever A says, so the pair ends elsewhere. */
  var telby = 'Pearl Dale Rd, Telby', harrowen = 'Morvaine Meadows Pkwy NW, Harrowen';
  var to = { pay: 9, minutes: 20, cost: 1.8, dropoff: 'Pochard Ridge Rd & Pearl Dale Rd, Telby' };
  function endsOf(x, y) {
    return A.stackMany([Object.assign({}, a, { dropoff: x }), Object.assign({}, b, { dropoff: y })],
                       to, SET, now).ends;
  }
  eq('ends elsewhere if either held end is elsewhere',
     JSON.stringify([endsOf(telby, harrowen), endsOf(harrowen, telby)]),
     JSON.stringify(['elsewhere', 'elsewhere']));
  eq('...a same-* answer only when both held ends give it, and null otherwise',
     JSON.stringify([endsOf(telby, 'Pearl Dale Rd, Telby'), endsOf(telby, null),
                     endsOf(null, telby)]),
     JSON.stringify(['same-town', null, null]));
})();

/* ---- which offers arrived while a ticked job was running -----------------
 *
 * The one measured piece of occupancy the record holds, as against replay()'s
 * simulated one. What is checked here is mostly what it must REFUSE to say:
 * it can only see jobs that were ticked, so "nothing returned" has to mean
 * "no ticked job was running" and never "the driver was free". */
(function () {
  var MIN = 60000;
  //  a: ticked, 20 min          b: 5 min in, not ticked     c: 8 min in, ticked
  //  d: half an hour later, free                            e: never ticked
  var rows = [
    { at: 0,        net: 16, mins: 20, id: 'a', took: true },
    { at: 5 * MIN,  net: 9,  mins: 15, id: 'b', took: false },
    { at: 8 * MIN,  net: 12, mins: 10, id: 'c', took: true },
    { at: 30 * MIN, net: 7,  mins: 12, id: 'd', took: false },
  ];
  var b = A.busy(rows);
  eq('an offer inside a ticked job is marked', !!b.b, true);
  eq('...naming the job it arrived into', b.b.into[0].id, 'a');
  eq('...and it was not itself taken', b.b.stacked, false);
  // The strongest thing to get wrong: the driver demonstrably took this one.
  eq('an offer inside a window that was ITSELF ticked is marked as a stack',
     b.c.stacked, true);
  eq('an offer after the job ended is not marked', b.d, undefined);
  // The job that defines a window is not inside its own window.
  eq('a ticked job is not counted as busy against itself', b.a, undefined);

  // The boundaries. An offer at the exact moment a job starts or ends is not
  // inside it — measured on the real record, strict and inclusive bounds give
  // the identical 333, so the rule is chosen for being defensible rather than
  // for changing an answer.
  var edge = A.busy([
    { at: 0,       net: 16, mins: 20, id: 'a', took: true },
    { at: 0,       net: 9,  mins: 5,  id: 'start', took: false },
    { at: 20 * MIN, net: 9, mins: 5,  id: 'end', took: false },
  ]);
  eq('an offer at the very start of a job is not inside it', edge.start, undefined);
  eq('...nor one at the very moment it ends', edge.end, undefined);

  // Nothing ticked is not the same as nothing busy, and it must produce no
  // claim at all rather than a claim that everything was free.
  eq('with no ticks at all, nothing is marked',
     Object.keys(A.busy([{ at: 0, net: 9, mins: 10, id: 'x', took: false },
                          { at: MIN, net: 9, mins: 10, id: 'y', took: false }])).length,
     0);
  // A row with no id cannot be joined back to anything, so it is skipped
  // rather than keyed on undefined.
  eq('a row with no id is skipped',
     Object.keys(A.busy([{ at: 0, net: 16, mins: 20, took: true },
                          { at: MIN, net: 9, mins: 5, took: false }])).length, 0);

  // freeAgain is the shared definition runs() and unexplained() both use, and
  // busy() is the third caller. It is a floor on occupancy, not a measurement.
  eq('an untaken offer frees the driver the moment it appears',
     A.freeAgain({ at: 100, mins: 20, took: false }), 100);
  eq('...and a taken one for the minutes it stated',
     A.freeAgain({ at: 100, mins: 20, took: true }), 100 + 20 * MIN);

  // usable() has to carry the id or none of this can be joined to a row.
  var carried = A.usable([{ at: 1, id: 'keepme', pay: 10, minutes: 20,
                            perHour: 30, whole: true }]);
  eq('usable carries the id through', carried.length && carried[0].id, 'keepme');

  /* The join's speed, and nothing else about it. busy() walked every other row
     for every row, the unticked ones skipped inside the loop: rows² for a
     question only the ticked rows can answer, 519 ms over 15,000 rows in node
     and 2,059 ms over 30,000, on every range press of the offers page. It now
     finds the ticked rows once. AUDITS.md's Settled forbids narrowing WHICH
     rows it joins over, so the answer is held against the whole join written
     out here, on journals with no ticks, every row ticked, long jobs
     overlapping, rows sharing a stamp, rows with no id, and truthy ticks that
     are not `true`; and the work against the rows, by counting how often a
     row's tick is asked. */
  function wholeJoin(rs) {
    var out = {};
    for (var i = 0; i < rs.length; i++) {
      if (rs[i].id === undefined || rs[i].id === null) continue;
      var into = [];
      for (var j = 0; j < rs.length; j++) {
        var w = rs[j];
        if (j === i || !w.took) continue;
        if (w.at < rs[i].at && rs[i].at < A.freeAgain(w)) {
          into.push({ at: w.at, net: w.net, mins: w.mins, id: w.id });
        }
      }
      if (into.length) out[rs[i].id] = { into: into, stacked: rs[i].took === true };
    }
    return out;
  }
  var seed = 11;
  function rnd() { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; }
  function journal(n, share, gap, oddIds) {
    var rs = [], at = 1790000000000;
    for (var i = 0; i < n; i++) {
      at += Math.floor(rnd() * gap);
      var r = { at: at, net: Math.round(rnd() * 3000) / 100, mins: Math.floor(rnd() * 60),
                took: rnd() < share };
      if (!oddIds || rnd() > 0.25) r.id = 'o' + i;
      rs.push(r);
    }
    return rs;
  }
  var shapes = {
    'no ticks': journal(300, 0, 300000),
    'every row ticked': journal(300, 1, 300000),
    'every row ticked, long jobs overlapping': journal(300, 1, 40000),
    'a third ticked, rows with no id': journal(300, 0.33, 200000, true),
    'stamps shared, out of order': journal(200, 0.4, 0).concat(journal(200, 0.4, 90000)).reverse(),
    'truthy ticks that are not true': [
      { at: 0, net: 9, mins: 30, id: 'one', took: 1 }, { at: MIN, net: 9, mins: 5, id: 'yes', took: 'yes' },
      { at: 2 * MIN, net: 9, mins: 5, id: 'zero', took: 0 }, { at: 3 * MIN, net: 9, mins: 5, id: 'plain', took: true },
      { at: 4 * MIN, net: 9, mins: 5, took: true }, { at: 5 * MIN, net: 9, mins: 5, id: null, took: false }]
  };
  Object.keys(shapes).forEach(function (k) {
    eq('busy() is the whole join, row for row: ' + k,
       JSON.stringify(A.busy(shapes[k])), JSON.stringify(wholeJoin(shapes[k])));
  });
  // 400 rows, 10 of them ticked: each row's tick is asked once to find the
  // ticked ones, and then only by freeAgain for the ticked rows it tries. The
  // walk over every pair asked it 160,000 times.
  var asked = 0;
  var counted = [];
  for (var c = 0; c < 400; c++) {
    (function (c) {
      var r = { at: c * 2 * MIN, net: 9, mins: 25, id: 'c' + c };
      Object.defineProperty(r, 'took', { enumerable: true,
        get: function () { asked++; return c % 40 === 3; } });
      counted.push(r);
    })(c);
  }
  var heard = A.busy(counted);
  ok_('busy() asks each row\'s tick about once a row, not once a pair (' + asked + ' for 400 rows)',
      asked < 400 * 12);
  eq('...and still finds the rows inside those ten jobs', Object.keys(heard).length, 120);
})();

/* ---- the figures beside the recommendation belong to the recommendation ---- */
/* `suggested` is the BOTTOM of the plateau and `shown.best` is the argmax.
   Usually those are the same number — the replay curve climbs to its peak and
   the 95% band spreads upward from there — which is why this went unnoticed and
   why the shape below had to be hunted for. The page prints them in one
   sentence: "taking the first one at or above $12 whenever free gives 173
   trips." At $12 it gives 187.

   The existing check asked only `a.trips > 0`, which both lines satisfy: it
   named the right property and could not tell them apart.

   The shape is a two-population market — a bulk of cheap offers around $10/hr
   and a dense cluster between $38 and $52 — which is what puts a shallow
   shoulder under the argmax and pulls the plateau's bottom a long way below it.
   It is contrived, and it has to be: a check built on a recording where the two
   lines coincide cannot fail whatever the code does. The guard below says so
   out loud rather than letting that happen quietly. */
(function () {
  // Built from a rate rather than a payout, because the ladder this walks is
  // in dollars per hour — a fact worth stating here, since every other fixture
  // in this file names a payout and a duration and leaves it implied.
  function rate(min, r, dur) {
    var row = offer(min, r * dur / 60, dur);
    row.perHour = r;
    return row;
  }
  var rows = [];
  for (var m = 0, i = 0; m < 60 * 160; m += 6, i++) {
    if (m % 180 > 150) continue;
    rows.push(rate(m, (i % 4 === 0) ? 38 + ((i * 7) % 56) / 4
                                    : 9 + ((i * 5) % 12) / 4, 30));
  }
  var a = A.advise(rows, { target: 10 });
  ok_('the two-line shape produces an answer at all', a.ready);
  if (a.ready) {
    var steps = A.runs(A.usable(rows), 30);
    var at = A.replay(steps, a.suggested);
    // The recommendation is well below the best-scoring line here, which is
    // the only condition under which the three checks after it mean anything.
    ok_('...whose recommendation ($' + a.suggested + ') is below the '
        + 'best-scoring line ($' + a.high + '), or nothing below could fail',
        a.suggested < a.high);
    // And it is the bottom of the plateau that is recommended, not the peak.
    // Deliberately: a lower line takes more work for the same money and leaves
    // less riding on the recording being representative, and being too picky is
    // the failure that hides itself. Pinned here because this is the one
    // fixture where the two are far enough apart to tell.
    eq('...and it is the bottom of the plateau that is recommended',
       a.suggested, a.low);
    eq('the trips quoted are the ones the suggested line takes',
       a.trips, at.trips);
    eq('...and the takes', a.takes, at.takes);
    eq('...and the hours the money is divided by',
       Math.round(a.hours * 100), Math.round(at.hours * 100));
  }
})();

/* --- which part of the day a row belongs to -------------------------------
 *
 * The offer log's "By time of day" chart and map.html's `when` box are cut on
 * these, and they are here rather than in either page because two copies of
 * eight edges is two answers to one question. Everything below is about the
 * two ways that goes wrong: an edge that moves, and a stamp no clock can read.
 */
(function () {
  eq('the day is cut into eight blocks', A.BLOCK_NAMES.length, 8);
  // Every name pinned, because these are read by a driver off a chart and off
  // a select, and a block called "3–6pm" that holds 6pm is a chart that lies
  // quietly. A length check alone would pass with all eight named "night".
  eq('...and they are named for the hours they hold',
     A.BLOCK_NAMES.join('|'),
     '12–3am|3–6am|6–9am|9am–12|12–3pm|3–6pm|6–9pm|9pm–12');

  // Local hours, off the reading device's own clock — the same rule the offer
  // log's dayOf uses, and the only rule available, since no journal row
  // carries a timezone. Built with the local Date constructor deliberately:
  // an ISO string with a Z would test UTC and pass wherever this ran.
  function at(h, m) { var d = new Date(2026, 8, 18, h, m || 0, 0); return d.getTime(); }

  eq('midnight opens the first block', A.blockOf(at(0, 0)), 0);
  // Both sides of one edge, which is the only way an off-by-one is visible:
  // a rule shifted by an hour puts 14:59 and 15:00 in the same block.
  eq('...and 2:59pm is still the afternoon block', A.blockOf(at(14, 59)), 4);
  eq('...and 3:00pm opens the next one', A.blockOf(at(15, 0)), 5);
  eq('...and 11:59pm is still the last one', A.blockOf(at(23, 59)), 7);

  // The branch the offer log used to die on. `new Date(1e20).getHours()` is
  // NaN, `Math.floor(NaN / 3)` is NaN, and indexing an eight-element array
  // with NaN gives undefined — so the push threw inside the chart pass and
  // took the charts below it down with it. The journal has held such a row:
  // CLOCK_BELIEVABLE_UNTIL in server.js exists because one arrived stamped
  // 1e20, and the server filters the LOW end of that range, not the high one.
  eq('a stamp past the end of time has no block rather than a NaN one',
     A.blockOf(1e20), null);
  eq('...and so does the largest date there is, plus one',
     A.blockOf(8.64e15 + 1), null);
  eq('...and so does something that is not a time at all',
     A.blockOf('a Tuesday'), null);
  /* ...and the guard has not swallowed the ordinary case with them.
   *
   * Asserted as "it has a block", not as "its block is 0". Zero was UTC's
   * answer: `blockOf` is `floor(getHours() / 3)` on the LOCAL clock, and the
   * largest representable instant is 20:00 in America/New_York, which is block
   * 6. So this line passed in the container and failed on the clock the rig
   * actually runs on — `409 passed, 1 FAILED` under TZ=America/New_York — and
   * `tools/test.sh` set no TZ at all, so every "the suite is green" claim this
   * project has made was made in a zone the driver does not live in.
   *
   * NOT written as `A.blockOf(8.64e15) === Math.floor(new Date(8.64e15).getHours() / 3)`,
   * which is the obvious repair and is a tautology: that is the function's own
   * body, so the check could not fail. What the comment above claims, and the
   * only thing worth asserting here, is that the guard let this one through. */
  eq('...while the largest date there IS still has one',
     A.blockOf(8.64e15) === null, false);

  /* How many separate days a pile of rows came off.
   *
   * The whole hazard of a by-the-hour view: "9pm–12 pays $14.43" reads as a
   * habit and may be one evening. On the owner's real week the three busiest
   * blocks rest on three separate evenings each and 3–6am rests on one, and
   * nothing but this count tells those two apart. */
  eq('three rows in one evening are one day',
     A.daysIn([{ at: at(20, 0) }, { at: at(21, 0) }, { at: at(23, 30) }]), 1);
  // Forty minutes apart and a different day, which is the case a duration
  // would get wrong and a calendar date gets right.
  eq('...and either side of midnight is two',
     A.daysIn([{ at: at(23, 40) }, { at: at(24, 20) }]), 2);
  // A week later is the same weekday and the same hour, and it is not the
  // same day — the case a key built from the hour alone would fold into one.
  eq('...and the same hour a week later is two',
     A.daysIn([{ at: at(20, 0) }, { at: at(20, 0) + 7 * 24 * 60 * MIN }]), 2);
  eq('nothing came off no days', A.daysIn([]), 0);
  eq('...and so does nothing at all', A.daysIn(null), 0);
  eq('a row no clock can read is not a day',
     A.daysIn([{ at: 1e20 }, { at: at(20, 0) }]), 1);
})();


/* ---- what holding a line is like ---- */
/*
 * `bestAt` says which line earns most; these say what holding it COSTS. The
 * fact that makes them worth having is that offers are not scarce — 43 an hour
 * reached this rig over the owner's week, 81% of them less than a minute after
 * the one before — so the line is the whole game and the price of it is time.
 */
(function () {
  var T0 = new Date(2026, 8, 18, 18, 0, 0).getTime();
  /* A row as `usable` hands it on. Minutes and pay are chosen so perHour is
     exactly what is asked for, because every check below is about a threshold
     and a fixture that lands a cent under one tests the cent. */
  function at(minsIn, rate, mins, took) {
    var m = mins || 30;
    return { at: T0 + minsIn * 60000, mins: m, net: rate * (m / 60),
             perHour: rate, took: !!took, id: 'o' + minsIn };
  }

  /* --- how long until one clears the line --- */
  //
  // Four offers a minute apart: $10, $40, $10, $10. From the first, the next
  // one at or above $30 is a minute away; from the second there is none ahead
  // of it at all and it contributes no wait, which is the case a naive
  // implementation counts as a zero and drags the median to nothing.
  var run = [at(0, 10), at(1, 40), at(2, 10), at(3, 10)];
  var w30 = A.waitFor([run], [30], run)[0];
  eq('one offer in four clears $30', Math.round(w30.share * 100), 25);
  eq('...and only the offers with one ahead of them count as a wait', w30.n, 1);
  eq('...which is a minute', w30.median, 60000);
  // Below every offer: every one has a next, so every one waits.
  var w5 = A.waitFor([run], [5], run)[0];
  eq('a line under everything clears everything', w5.share, 1);
  eq('...and every offer but the last has a wait', w5.n, 3);
  eq('...of a minute', w5.median, 60000);
  // Above everything: nothing clears it, and the page must get null rather
  // than a zero that would print as "under a minute".
  var w99 = A.waitFor([run], [99], run)[0];
  eq('a line over everything clears nothing', w99.share, 0);
  eq('...and there is no wait to report', w99.median, null);
  eq('...nor a slowest one', w99.p90, null);

  // THE CURVE, which is the whole point: a higher line waits longer. Ten
  // offers, one in five of them good.
  var many = [];
  for (var i = 0; i < 20; i++) many.push(at(i, i % 5 === 0 ? 40 : 10));
  var curve = A.waitFor([many], [5, 40], many);
  ok_('a pickier line takes a smaller share',
      curve[1].share < curve[0].share);
  ok_('...and waits longer for it', curve[1].median > curve[0].median);

  // A gap that spans a break is not a wait. Two runs, and the long silence
  // between them must not be counted — which is what runs() is for and what a
  // single flat list would get wrong.
  var early = [at(0, 10), at(1, 40)], late = [at(600, 10), at(601, 40)];
  var split = A.waitFor([early, late], [30], early.concat(late))[0];
  eq('a wait is measured inside a run, never across the gap between two',
     split.median, 60000);
  eq('...over both runs', split.n, 2);

  /* --- the line set against the line kept --- */
  //
  // Different numbers, and only one of them is in the settings. Three ticked
  // at $40 against a pile that is mostly $10: the median of what was taken is
  // $40 and it is the top quarter of what came past.
  var mixed = [];
  for (var j = 0; j < 12; j++) mixed.push(at(j, j % 4 === 0 ? 40 : 10, 30, j % 4 === 0));
  var kept = A.keptLine(mixed);
  eq('the line kept is the median of what was ticked', kept.median, 40);
  eq('...over the count that was ticked', kept.n, 3);
  eq('...and says what share of the window clears it',
     Math.round(kept.share * 100), 25);
  // Nothing ticked is no record of a decision, and the market is not one.
  // Reporting the median of what merely ARRIVED as "the line you keep" would
  // be the page inventing a choice nobody made.
  var none = A.keptLine(mixed.map(function (o) {
    return Object.assign({}, o, { took: false });
  }));
  eq('nothing ticked is no line kept', none.median, null);
  eq('...and says so as a count', none.n, 0);
  eq('...with no share either', none.share, null);

  /* --- where the clock went --- */
  //
  // One run, an hour long, with a single half-hour job ticked in it.
  var hour = [at(0, 20, 30, true), at(30, 20, 30, false), at(60, 20, 30, false)];
  var idle = A.idleIn([hour], 30, hour);
  eq('an hour of scanning is an hour', Math.round(idle.hours * 10), 10);
  eq('...with half of it on a job', Math.round(idle.busyHours * 10), 5);
  eq('...so half of it idle', Math.round(idle.share * 100), 50);

  // A STACK must not be counted twice. Two ticked half-hour jobs starting ten
  // minutes apart occupy forty minutes of clock, not sixty — adding their
  // durations reports a driver as busier than the clock allows, and on a good
  // stacking night that is how a page tells somebody they were 110% occupied.
  var stacked = [at(0, 20, 30, true), at(10, 20, 30, true), at(60, 20, 30, false)];
  var st = A.idleIn([stacked], 30, stacked);
  eq('a stacked pair occupies the clock once, not twice',
     Math.round(st.busyHours * 60), 40);
  ok_('...which is less than the two trips add up to', st.busyHours < 1);

  // The clock runs to the end of the last trip, not to the last offer — the
  // rule replay() states in as many words. Clipping there instead charges the
  // driver for a trip that ran past the last scan and then calls that time
  // idle.
  var tail = [at(0, 20), at(10, 20, 30, true)];
  var tl = A.idleIn([tail], 30, tail);
  eq('the clock runs on to the end of the last trip taken',
     Math.round(tl.hours * 60), 40);
  eq('...all of which after the tick is on that job',
     Math.round(tl.busyHours * 60), 30);

  // And it is a CEILING on idleness, not a measurement, so the count that says
  // how far it could be wrong comes back with it. A silence nothing accounts
  // for is either a break or a trip nobody ticked, and from here those are the
  // same thing.
  var quiet = [at(0, 20), at(200, 20)];
  var q = A.idleIn([quiet], 30, quiet);
  eq('a long silence nothing accounts for is counted', q.silences, 1);
  eq('...and a window with nothing ticked says so', q.tagged, 0);
  eq('...while a silence a ticked trip explains is not counted',
     A.idleIn([[at(0, 20, 120, true), at(100, 20)]], 30,
              [at(0, 20, 120, true), at(100, 20)]).silences, 0);

  /* --- and all three reach advise(), which is what the page asks --- */
  var week = [];
  for (var d = 0; d < 3; d++) {
    for (var k = 0; k < 60; k++) {
      var when = d * 1440 + k * 3;
      week.push(at(when, k % 6 === 0 ? 40 : 12, 20, k % 20 === 0));
    }
  }
  // advise() takes journal rows, not the shape above, so they are rebuilt.
  var asJournal = week.map(function (o) {
    return { at: o.at, pay: o.perHour * (o.mins / 60), minutes: o.mins,
             billedMinutes: o.mins, cost: 0, whole: 1, suspect: 0, hidden: 0,
             accepted: o.took, id: o.id };
  });
  var a = A.advise(asJournal, { target: 25 });
  ok_('advise answers at all on this fixture', a.ready);
  ok_('...and carries what each line costs in waiting', (a.waits || []).length > 1);
  eq('...with the driver\'s own line among them, not a fixed ladder',
     a.waits.filter(function (x) { return x.line === 25; }).length, 1);
  ok_('...and lines either side of it',
      a.waits.some(function (x) { return x.line < 25; })
      && a.waits.some(function (x) { return x.line > 25; }));
  ok_('...the line actually kept', a.kept && a.kept.n > 0);
  ok_('...and where the clock went', a.idle && a.idle.hours > 0);
  ok_('...with the count that says how far that could be wrong',
      typeof a.idle.silences === 'number');

  /* --- the other end of what the ticks allow --- */
  //
  // Both figures above rest on the ticks alone, and a card passed on is the
  // same row as a job taken and never ticked. ifCleared re-asks them with
  // every card the panel cleared counted as taken, which is how the page
  // knows whether the answer could reverse. Six rows: one ticked ACCEPT at
  // $40, two unticked ACCEPTs at $26 and $27, a CLOSE CALL at $23, a PASS at
  // $10, and a row whose verdict the panel withheld.
  function said(minsIn, rate, state, took) {
    var o = at(minsIn, rate, 30, took);
    o.said = state;
    return o;
  }
  var six = [said(0, 40, 'go', true), said(40, 26, 'go'), said(80, 27, 'go'),
             said(120, 23, 'warn'), said(160, 10, 'no'), said(200, 12, 'doubt')];
  var ic = A.ifCleared(six, 30);
  eq('the other end adds the unticked cards the panel cleared, and only those',
     ic.added, 3);
  // The driver took the tick and SOME of the three, so the line kept is the
  // lowest and highest median over every mix — not the tick and all four,
  // $40 and $26.50. The $40 tick with only the two cheapest ($23, $26) is
  // $26, under the all-cleared figure; on the real week that gap is $24.90
  // printed against $21.79 possible, and $21.79 is the other side of the $2
  // rule.
  eq('the line kept runs from the cheapest mix of the cleared cards to the '
     + 'dearest, not between the two ends',
     JSON.stringify([ic.kept.lo, ic.kept.hi]), '[26,40]');
  eq('...while the ticked end is left as it was', A.keptLine(six).median, 40);
  // ...and exactly those edges on any small market, against every subset
  // taken by brute force. Seeded, so a failure is the same failure twice.
  (function () {
    var seed = 7, wrong = [];
    var rnd = function () {
      seed = (seed * 1103515245 + 12345) % 2147483648;
      return seed / 2147483648;
    };
    var mid = function (v) {
      var s = v.slice().sort(function (p, q) { return p - q; });
      var h = Math.floor(s.length / 2);
      return s.length % 2 ? s[h] : (s[h - 1] + s[h]) / 2;
    };
    for (var trial = 0; trial < 400; trial++) {
      var rows = [], nt = 1 + Math.floor(rnd() * 5), nx = 1 + Math.floor(rnd() * 7);
      for (var t = 0; t < nt + nx; t++) {
        rows.push({ at: T0 + t * 60000, mins: 10, took: t < nt,
                    said: t < nt ? 'go' : 'warn',
                    perHour: Math.round(rnd() * 6000) / 100 });
      }
      var tk = rows.slice(0, nt).map(function (r) { return r.perHour; });
      var xs = rows.slice(nt).map(function (r) { return r.perHour; });
      var lo = Infinity, hi = -Infinity;
      for (var m = 0; m < (1 << nx); m++) {
        var v = mid(tk.concat(xs.filter(function (_, j) { return m & (1 << j); })));
        lo = Math.min(lo, v); hi = Math.max(hi, v);
      }
      var got = A.ifCleared(rows, 30).kept;
      if (got.lo !== Math.round(lo * 100) / 100 || got.hi !== Math.round(hi * 100) / 100) {
        wrong.push([tk, xs, got]);
      }
    }
    eq('...and those are exactly the lowest and highest median any subset '
       + 'gives, on 400 small markets', JSON.stringify(wrong.slice(0, 2)), '[]');
  })();
  eq('...and none of the three was a row with no verdict', ic.unjudged, 0);
  // Every cleared card already ticked: the two ends are one row set, which is
  // what lets the page print the ticked figures as the answer.
  var all = six.map(function (o) {
    return Object.assign({}, o, { took: o.said === 'go' || o.said === 'warn' });
  });
  eq('with every cleared card ticked there is nothing to add', A.ifCleared(all, 30).added, 0);
  eq('...and no second figure to print', A.ifCleared(all, 30).kept, null);
  // A row written before `state` existed counts as one the panel may have
  // cleared: leaving it out would make a window of old rows look settled
  // precisely because nothing in it could be checked.
  var old = [said(0, 40, 'go', true), said(40, 15, null)];
  eq('a row with no verdict on record counts at the other end',
     A.ifCleared(old, 30).added, 1);
  eq('...and is named as such', A.ifCleared(old, 30).unjudged, 1);
  // usable() carries the verdict through from the journal row, or ifCleared
  // has nothing to ask.
  eq('the verdict the panel gave reaches the rows advise() works on',
     A.usable([{ at: T0, pay: 10, minutes: 20, billedMinutes: 20, cost: 0,
                 whole: 1, suspect: 0, hidden: 0, state: 'warn' }])[0].said, 'warn');
  eq('...and advise() asks it', a.ifCleared && typeof a.ifCleared.added, 'number');

  /* --- a card the driver says they passed on --- */
  //
  // "Close the shift" asks Took or Passed about every card the panel cleared,
  // and Passed is the one thing about an unticked row the record could not say
  // before. A known pass is never mixed in as a take. Asked as a pair against
  // the SAME two cards left unanswered, so the check can fail: whatever the
  // unanswered pair moves, the passed pair may not.
  var cheap = said(240, 5, 'warn'), dear = said(250, 90, 'go');
  var asPassed = function (o) { return Object.assign({}, o, { passed: true }); };
  var asPass = function (o) { return Object.assign({}, o, { said: 'no' }); };
  var base = A.ifCleared(six, 30);
  var open2 = A.ifCleared(six.concat([cheap, dear]), 30);
  var passed2 = A.ifCleared(six.concat([asPassed(cheap), asPassed(dear)]), 30);
  eq('two cleared cards nobody answered for are mixed in (the control)',
     open2.added, base.added + 2);
  ok_('...and move both edges of the line kept (the control: '
      + JSON.stringify(base.kept) + ' -> ' + JSON.stringify(open2.kept) + ')',
      open2.kept.lo < base.kept.lo && open2.kept.hi > base.kept.hi);
  eq('the same two marked Passed leave `added` where it was',
     passed2.added, base.added);
  eq('...and move neither edge of the line kept',
     JSON.stringify(passed2.kept), JSON.stringify(base.kept));
  // Not "leave the empty clock where it was": a passed card was still on the
  // screen, so the rig was scanning then and the clock runs through it. What
  // it may not be is a JOB. So the clock has to come out exactly as it does
  // for the same two cards the panel had turned down itself.
  eq('...and count on the clock exactly as two cards the panel said PASS to',
     passed2.idle.share,
     A.ifCleared(six.concat([asPass(cheap), asPass(dear)]), 30).idle.share);

  /* --- what "Close the shift" asks about --- */
  //
  // The same pile, from the journal's own rows: usable, cleared by the panel
  // (or with no verdict on record, named as such), split by the driver's word.
  function journalRow(m, pay, state, accepted, extra) {
    var o = Object.assign(offer(m, pay, 30), { id: 'c' + m }, extra || {});
    if (state !== undefined) o.state = state;
    if (accepted !== undefined) o.accepted = accepted;
    return o;
  }
  var dayRows = [journalRow(0, 20, 'go', true), journalRow(5, 15, 'go', false),
                 journalRow(10, 14, 'warn'), journalRow(15, 13, 'go'),
                 journalRow(20, 4, 'no'), journalRow(22, 3, 'no', false),
                 journalRow(25, 30, 'doubt', undefined, { suspect: 1 }),
                 journalRow(30, 6)];
  eq('a row marked Passed reaches advise() as a pass',
     A.usable(dayRows).filter(function (r) { return r.passed; })
       .map(function (r) { return r.id; }).join(','), 'c5,c22');
  eq('...and a row nobody answered for does not',
     A.usable([journalRow(40, 9, 'go')])[0].passed, false);
  var lb = A.labels(dayRows);
  var ids = function (rs) { return rs.map(function (r) { return r.id; }).join(','); };
  eq('the review counts the cleared cards the driver ticked', ids(lb.took), 'c0');
  eq('...and the ones they passed, not a PASS card they passed as well',
     ids(lb.passed), 'c5');
  eq('...and asks about the rest, in the order they came, and nothing the '
     + 'panel turned down or doubted', ids(lb.open), 'c10,c15,c30');
  // The journal's own rows, not usable()'s digest: the page shows the payout
  // and the distance off them and posts the mark by the row's id.
  ok_('...handing back the rows themselves, payout and all',
      lb.open[0] === dayRows[2] && lb.open[0].pay === 14);
  eq('...naming the one it asks about with no verdict on record', lb.unjudged, 1);
  eq('...and asks about exactly the cards the advice note counts as unanswered',
     lb.open.length, A.ifCleared(A.usable(dayRows), 30).added);
})();

/* ---- which areas paid, and whether that may be said at all ---- */
/*
 * The feature this guards is a ranking a driver would act on by DRIVING
 * somewhere, so the thing most worth checking is not that it ranks — anything
 * ranks — but that it REFUSES. The obvious version of this feature, a league
 * table of the places the cards named, is noise on the owner's own week at
 * p = 0.21, and a page printing it would have sent them across town on a coin
 * toss. So every check below comes in a pair: a fixture with a real difference
 * in it, and one with the same group sizes, the same rates and no difference,
 * which has to come back refused.
 */
(function () {
  function day(n, h, m) {
    return new Date(2026, 8, 14 + n, h, m || 0, 0).getTime();
  }
  /* A counted offer in a town. `whole` and the two flags are what
     Advice.trustworthy looks at; a row it would not stand behind is not
     evidence about a town and must not reach the ranking. */
  function inTown(town, rate, when) {
    return { at: when, perHour: rate, dropoff: 'Some St & Other St, ' + town,
             pay: 10, minutes: 20, whole: 1, suspect: 0, hidden: 0 };
  }
  var KEY = function (o) {
    var p = String(o.dropoff || '').split(',');
    return p.length > 1 ? p[p.length - 1].trim() : null;
  };

  // Two towns, ten offers each, over two evenings, and one really does pay
  // more than the other. No overlap at all, which is the clearest signal the
  // data could carry — and the point of starting here is that if THIS comes
  // back "chance" the test is broken rather than strict.
  var clear = [];
  for (var i = 0; i < 10; i++) {
    clear.push(inTown('Rich', 24 + i * 0.1, day(i % 2, 19, i)));
    clear.push(inTown('Poor', 9 + i * 0.1, day(i % 2, 20, i)));
  }
  var sharp = A.areas(clear, { key: KEY });
  eq('two towns are ranked', sharp.groups.length, 2);
  eq('...the better-paying one first', sharp.groups[0].name, 'Rich');
  ok_('...at its own median', sharp.groups[0].median > 24);
  eq('...with the offers behind it counted', sharp.groups[0].n, 10);
  eq('...and the separate days behind it', sharp.groups[0].days, 2);
  ok_('...and a difference this clean is not called chance', sharp.real);
  eq('...with the odds said as a number the page can print', sharp.p, 0);

  // The SAME twenty rates, the same two towns, the same ten-and-ten split —
  // dealt out so neither town has an edge. Everything above still holds and
  // the verdict has to flip, or the test above passed on a function that
  // always says yes.
  var muddled = [];
  for (var j = 0; j < 20; j++) {
    var rate = (j < 10 ? 24 + j * 0.1 : 9 + (j - 10) * 0.1);
    // The day varies independently of the town, or each town lands on one
    // evening and the day floor drops it before the test is even reached.
    muddled.push(inTown(j % 2 ? 'Rich' : 'Poor', rate,
                        day(Math.floor(j / 2) % 2, 19, j)));
  }
  var noise = A.areas(muddled, { key: KEY });
  eq('...the same rates dealt evenly still make two towns', noise.groups.length, 2);
  eq('...over the same number of offers', noise.groups[0].n, 10);
  ok_('...but that ranking is refused', !noise.real);
  ok_('...on odds the page can quote back', noise.p > A.AREA_ALPHA);

  // The same window twice must not answer differently. A page that says
  // "act on this" on one press and "this is chance" on the next, over the
  // same rows, has told the driver nothing twice.
  eq('the same window gets the same verdict twice',
     A.areas(clear, { key: KEY }).p, sharp.p);
  // ...and the exact odds, not merely the same odds. `p` equal to itself
  // passes under Math.random() too, and under any other deterministic
  // sequence — it is only the VALUE that pins the seeded shuffle this file
  // promises. 0.68 is what 500 seeded shuffles make of a fixture with no
  // difference in it; if the shuffling changes, this is the check that says
  // so rather than a verdict quietly moving across the line somewhere else.
  eq('...on the exact odds a seeded shuffle gives', noise.p, 0.68);
  eq('...from the statistic behind them', noise.h, 0.14);

  // Ties, which real rates are full of — a shift of $12.00 twenty-minute
  // deliveries is a pile of identical $/hr. Ranks have to be AVERAGED across
  // them, or a tied run is ranked in whatever order the rows happened to
  // arrive in and the same window answers differently depending on how the
  // server sorted it. Held by giving the same offers in the opposite order.
  // Every offer the same to the cent, which is the case that makes the
  // difference visible: averaged, the two towns tie exactly and the ranking is
  // refused. Ranked by position instead, whichever town's rows the server
  // happened to send first takes the whole bottom half of the ranks and the
  // page reports one town as paying better than another when not one offer
  // between them differed.
  var tied = [];
  for (var y = 0; y < 8; y++) tied.push(inTown('Flat', 15, day(y % 2, 19, y)));
  for (var z = 0; z < 8; z++) tied.push(inTown('Same', 15, day(z % 2, 20, z)));
  var forward = A.areas(tied, { key: KEY });
  var backward = A.areas(tied.slice().reverse(), { key: KEY });
  eq('a window full of tied rates is ranked at all', forward.groups.length, 2);
  eq('...and reversing the rows does not change the odds', backward.p, forward.p);
  eq('...nor the statistic behind them', backward.h, forward.h);
  ok_('...and two towns paying identically are not told apart', !forward.real);
  eq('...with nothing at all between them', forward.h, 0);

  // The floor. Seven offers is not a median to read, and a town dropped for
  // that has to be COUNTED rather than quietly missing — the second fault
  // class, one level down.
  var thin = clear.slice();
  for (var k = 0; k < 7; k++) thin.push(inTown('Tiny', 30, day(k % 2, 21, k)));
  var withThin = A.areas(thin, { key: KEY });
  eq('a town under the floor is not ranked', withThin.groups.length, 2);
  eq('...it is counted as left out', withThin.thin, 1);
  eq('...with its offers', withThin.thinOffers, 7);
  ok_('...and it is not the one that would have led the list',
      withThin.groups[0].name === 'Rich');

  // ...and the day floor, which is the one that keeps a single evening from
  // wearing a habit's clothes. Ten offers is plenty; one outing is not.
  var oneNight = clear.slice();
  for (var n = 0; n < 10; n++) oneNight.push(inTown('Once', 30, day(0, 19, n)));
  eq('ten offers from one evening are not a town that pays',
     A.areas(oneNight, { key: KEY }).groups.length, 2);

  // The case calendar dates get wrong, and the whole reason outingsIn exists.
  // One shift, 10pm to 1am, is ONE outing — and two calendar dates. Counted
  // the old way this town clears a floor of two days on a single night out.
  var overnight = clear.slice();
  for (var m = 0; m < 5; m++) overnight.push(inTown('Late', 30, day(0, 22, m)));
  for (var q = 0; q < 5; q++) overnight.push(inTown('Late', 30, day(1, 1, q)));
  var spanning = A.areas(overnight, { key: KEY });
  eq('one shift across midnight is one outing, not two days',
     spanning.groups.length, 2);
  eq('...and it is counted as left out like any other thin town',
     spanning.thin, 1);
  // The control for that: the same ten offers, the same hours, two nights
  // apart, really are two outings and really do get ranked.
  var twoNights = clear.slice();
  for (var t = 0; t < 5; t++) twoNights.push(inTown('Late', 30, day(0, 22, t)));
  for (var u = 0; u < 5; u++) twoNights.push(inTown('Late', 30, day(2, 1, u)));
  eq('...while the same offers on two separate nights are ranked',
     A.areas(twoNights, { key: KEY }).groups.length, 3);

  // A row the rig would not stand behind is not evidence about a town. Asked
  // of trustworthy rather than of a fourth copy of the rule.
  var doubted = clear.slice();
  for (var v = 0; v < 12; v++) {
    doubted.push(Object.assign(inTown('Doubt', 900, day(v % 2, 22, v)), { suspect: 1 }));
  }
  eq('a town made of suspect rows is not a town that pays',
     A.areas(doubted, { key: KEY }).groups.length, 2);

  // What the key could not name. Silence here would report the window as
  // tidier than it is.
  var nameless = clear.concat([
    { at: day(0, 19), perHour: 40, dropoff: 'Nowhere', whole: 1, suspect: 0, hidden: 0 }
  ]);
  eq('an offer whose card named no town is counted, not dropped',
     A.areas(nameless, { key: KEY }).unnamed, 1);
  eq('...and the ones that did are counted too',
     A.areas(nameless, { key: KEY }).named, 20);

  // Refusals. Each of these would otherwise rank something against nothing.
  eq('one town alone is not a ranking', A.areas(clear.filter(function (o) {
    return KEY(o) === 'Rich';
  }), { key: KEY }).real, false);
  eq('...and says so rather than quoting odds', A.areas(clear.filter(function (o) {
    return KEY(o) === 'Rich';
  }), { key: KEY }).p, null);
  eq('no offers, no ranking', A.areas([], { key: KEY }).groups.length, 0);
  eq('...nor from nothing at all', A.areas(null, { key: KEY }).groups.length, 0);
  // Without a key this file would have to know how to read a place name, and
  // it deliberately does not. See the header: the grouping comes from the card.
  eq('no key, no ranking', A.areas(clear, {}).groups.length, 0);

  /* ---- holding the hour still ---- */
  //
  // The correction that makes this feature honest rather than flattering. A
  // town's rate is tangled with WHEN the driver is in it: on the 13-20 Sep
  // week 12-3am paid $20.94 and 3-6pm paid $13.99, and 65 of Solvane's 113
  // offers are in the first while 43 of Harrowen's 101 are in the second. Raw,
  // Solvane leads Harrowen by $5.33; with the hours held still it is $4.26,
  // the best-to-worst gap drops from $6.33 to $4.98, and four towns change
  // places. How much of a lead is the hour changes from week to week (on an
  // earlier export it was more than half), which is why it is held still and
  // not assumed.
  //
  // The fixture is that failure in its purest form: the two towns pay
  // IDENTICALLY at any given hour, and one of them is only ever visited during
  // the good hour. Raw it is a landslide. Held still there is nothing there at
  // all, and nothing can move between the towns under a within-hour shuffle,
  // so the page must refuse it.
  var GOOD = 21, POOR = 11;
  function atHour(town, h, rate, n2) {
    return inTown(town, rate, new Date(2026, 8, 14 + n2, h, 0, 0).getTime());
  }
  var clockOnly = [];
  for (var w = 0; w < 10; w++) {
    clockOnly.push(atHour('Late', 1, GOOD + (w % 3) * 0.5, w % 2));
    clockOnly.push(atHour('Early', 16, POOR + (w % 3) * 0.5, w % 2));
  }
  var HOUR = function (o) { return new Date(o.at).getHours() < 12 ? 'late' : 'early'; };
  var unheld = A.areas(clockOnly, { key: KEY });
  ok_('a town seen only during the good hour looks like a landslide', unheld.real);
  ok_('...by a wide margin', unheld.spread > 9);
  var held = A.areas(clockOnly, { key: KEY, strata: HOUR });
  ok_('...and with the hour held still there is nothing there', !held.real);
  eq('...nothing at all', held.p, 1);
  /* ...and NEITHER TOWN GETS A FIGURE, where both used to get a zero.
   *
   * The zero was a tautology and this fixture is the proof. `Late` is only ever
   * out at 1am, so the 1am baseline was built from `Late`'s own offers and it
   * came out level with itself by construction — the comment further down this
   * file said as much in as many words. The answer happened to be the right one
   * here; the same tautology shrank Solvane's real lead on the owner's week
   * from $3.28 to $1.47, because a town that owns most of an hour has most of
   * its advantage subtracted from itself.
   *
   * The baseline is now what the OTHER towns paid in the same hour, and these
   * two share no hour at all, so there is no comparison to make and `matched`
   * is null rather than zero. Null and not zero because zero is an answer —
   * "it paid the same" — and this is the absence of one.
   */
  eq('neither town can be compared at its own hour', held.groups[0].matched, null);
  eq('...nor the other, because they share no hour', held.groups[1].matched, null);
  ok_('...while the raw medians are still reported, being what was earned',
      held.groups[0].median > 20 || held.groups[1].median > 20);
  /* With nothing to rank, the hour-held ranking is not offered: one town's
   * figure is not an order, so the page falls back to the medians exactly as it
   * does when there is only one pen. */
  eq('...so no hour-held ranking is offered at all', held.matched, false);
  /* And THAT is only safe because the fallback is still labelled as chance.
   * The medians it falls back to are the $21-against-$11 landslide this whole
   * section exists to refuse, so if it could be shown with coloured pips and no
   * caveat the cure would be worse than the bug. It cannot: `real` comes from
   * the Kruskal-Wallis on ranks shuffled WITHIN each hour, and an hour holding
   * one town has nothing to permute, so a fixture that reaches this reaches it
   * with a degenerate shuffle and p at its ceiling. Asserted rather than
   * argued, because the argument is the kind that stops being true quietly. */
  eq('...and the medians it falls back to are still called chance', held.real, false);
  eq('...at the ceiling, nothing having been able to move', held.p, 1);

  // The control, and the half that says this does not simply refuse
  // everything: a town that pays better AT THE SAME HOURS still comes through.
  var reallyBetter = [];
  for (var x = 0; x < 10; x++) {
    reallyBetter.push(atHour('Rich', 1, GOOD + 6 + (x % 3) * 0.5, x % 2));
    reallyBetter.push(atHour('Rich', 16, POOR + 6 + (x % 3) * 0.5, x % 2));
    reallyBetter.push(atHour('Poor', 1, GOOD + (x % 3) * 0.5, x % 2));
    reallyBetter.push(atHour('Poor', 16, POOR + (x % 3) * 0.5, x % 2));
  }
  var stillReal = A.areas(reallyBetter, { key: KEY, strata: HOUR });
  ok_('a town that pays more at the same hours survives holding them still',
      stillReal.real);
  eq('...and is named first', stillReal.groups[0].name, 'Rich');
  ok_('...by what is left once the hour is out of it',
      stillReal.groups[0].matched > stillReal.groups[1].matched);

  // The two orders are NOT the same list, which is the only reason the
  // distinction is worth making on screen. `Flash` earns more per hour than
  // `Steady` — it is almost always out during the good hour — and `Steady` is
  // the better town to be in, because at any given hour it pays more. On the
  // owner's own week this is Solvane against Gablemor: Solvane leads by
  // median and Gablemor by what is left.
  //
  // A third town carries the fixture, and it has to. What an hour pays is
  // taken from the offers in it, so with only the two towns being compared the
  // one that dominates an hour IS that hour's baseline and comes out level
  // with itself by construction. A metro is not two towns, and neither is this
  // — `Middle` works both hours evenly at the going rate and is what the other
  // two are measured against.
  var crossed = [];
  for (var c = 0; c < 12; c++) {
    crossed.push(atHour('Middle', c < 6 ? 1 : 16,
                        (c < 6 ? GOOD : POOR) + (c % 3) * 0.2, c % 2));
    // Flash is out during the good hour and paid the going rate for it.
    crossed.push(atHour('Flash', c < 9 ? 1 : 16,
                        (c < 9 ? GOOD : POOR) + (c % 3) * 0.2, c % 2));
    // Steady works the poor hour and beats the going rate wherever it is.
    crossed.push(atHour('Steady', c < 3 ? 1 : 16,
                        (c < 3 ? GOOD : POOR) + 4 + (c % 3) * 0.2, c % 2));
  }
  var byPaid = A.areas(crossed, { key: KEY });
  var byLeft = A.areas(crossed, { key: KEY, strata: HOUR });
  eq('the town that earned most is the one out at the best hour',
     byPaid.groups[0].name, 'Flash');
  eq('...and the town worth being in is the other one',
     byLeft.groups[0].name, 'Steady');
  ok_('...which is why the ranking is ordered by what is left',
      byLeft.groups[0].matched > byLeft.groups[1].matched);
  ok_('...even though it is not the one with the bigger median',
      byLeft.groups[0].median < byLeft.groups[1].median);
  /* ...and how far apart the HOURS are, which is the page's reason for holding
   * them still and was printed off `rawSpread`, the spread of the TOWNS. The
   * two are different quantities and this fixture pulls them apart: worked out
   * here from the rows, by definition, and not from anything areas returns. */
  var hourOf = { late: [], early: [] };
  crossed.forEach(function (o) { hourOf[HOUR(o)].push(o.perHour); });
  var mid = function (xs) {
    xs = xs.slice().sort(function (a, b) { return a - b; });
    var n = xs.length;
    return n % 2 ? xs[(n - 1) / 2] : (xs[n / 2 - 1] + xs[n / 2]) / 2;
  };
  var blocksApart = Math.round((mid(hourOf.late) - mid(hourOf.early)) * 100) / 100;
  eq('the spread of the hours is the best hour against the worst (' + blocksApart + ')',
     byLeft.hourSpread, blocksApart);
  ok_('...which is not the towns\' spread (' + byLeft.rawSpread + ')',
      Math.abs(byLeft.hourSpread - byLeft.rawSpread) > 1);
  eq('...and nothing is said about hours that were not held still',
     byPaid.hourSpread, null);

  // One hour is no hours to hold still. Once the driver has picked a block the
  // filter has already done it, every offer is measured against the same
  // baseline, and `matched` would be the median shifted by a constant — the
  // same order, reported as though something had been controlled for.
  var oneHour = [];
  for (var e = 0; e < 10; e++) {
    oneHour.push(atHour('Here', 1, GOOD + (e % 3) * 0.5, e % 2));
    oneHour.push(atHour('There', 1, POOR + (e % 3) * 0.5, e % 2));
  }
  var single = A.areas(oneHour, { key: KEY, strata: HOUR });
  eq('two towns inside one hour are still ranked', single.groups.length, 2);
  eq('...but nothing is held still, because nothing varies',
     single.matched, false);
  eq('...so the figure on the row is what the town paid',
     single.groups[0].median > 20, true);

  /* ---- a town does not get to be its own baseline ---- */
  //
  // The bias this is about, in the shape that makes it measurable. `Big` and
  // `Small` both pay exactly the going rate PLUS FOUR at the good hour, and the
  // going rate at the poor one. They are identical towns. The only difference
  // is how much of the good hour each owns: `Big` has nine tenths of it.
  //
  // With the town inside its own baseline, `Big` is measured against a median
  // it mostly wrote, so nearly all of its four dollars is subtracted from
  // itself and it reports far less than `Small` does for the identical
  // behaviour — the figure a driver reads becomes a fact about how often they
  // happened to be somewhere rather than about what it paid. On the owner's own
  // week this is why Solvane, which owns 65 of the 81 kept offers in the
  // best-paying block, reported $1.47 where the comparison the page promises is
  // $3.28.
  var LIFT = 4;
  var lopsided = [];
  for (var b = 0; b < 18; b++) {
    // Big owns the good hour: sixteen of its eighteen offers are in it.
    lopsided.push(atHour('Big', b < 16 ? 1 : 16,
                         (b < 16 ? GOOD : POOR) + LIFT + (b % 3) * 0.1, b % 2));
    // Small is in it twice, and is otherwise the same town.
    lopsided.push(atHour('Small', b < 2 ? 1 : 16,
                         (b < 2 ? GOOD : POOR) + LIFT + (b % 3) * 0.1, b % 2));
    // ...and a third town at the going rate, so each hour has an elsewhere
    // that is not just the other one of the pair.
    lopsided.push(atHour('Plain', b < 9 ? 1 : 16,
                         (b < 9 ? GOOD : POOR) + (b % 3) * 0.1, b % 2));
  }
  var lop = A.areas(lopsided, { key: KEY, strata: HOUR });
  ok_('the lopsided fixture is held still at all', lop.matched === true);
  var bigOf = function (r) {
    var g = r.groups.filter(function (x) { return x.name === 'Big'; })[0];
    return g ? g.matched : null;
  };
  var smallOf = function (r) {
    var g = r.groups.filter(function (x) { return x.name === 'Small'; })[0];
    return g ? g.matched : null;
  };
  // Both are lifted, because both really are better than the hour they are in.
  ok_('the town that owns the hour is credited for beating it (' + bigOf(lop) + ')',
      bigOf(lop) > LIFT * 0.6);
  ok_('...and so is the one that barely appears in it (' + smallOf(lop) + ')',
      smallOf(lop) > LIFT * 0.6);
  /* Both figures are the LIFT itself, 4.0 against 4.0, where the old baseline
   * reported 0.1 and 0.1: a town that owns sixteen of an hour's eighteen good
   * offers wrote that hour's median, so the whole of its advantage came back off
   * itself and the identical town beside it lost the same. That the two agree is
   * NOT asserted — they agree under both baselines, so the equality was a check
   * that could not fail, and it went. What discriminates is the SIZE. */
  eq('...and the figure is the lift, not a fraction of it', bigOf(lop), LIFT);

  /* ---- some towns comparable, one not ---- */
  //
  // The mixed case, which is the only one that can say what the spread is taken
  // over. `Pair1` and `Pair2` are both out at 1am, so each is the other's
  // elsewhere. `Lonely` is only ever out at 4pm and is the only town there, so
  // it has no elsewhere at all and gets no figure — while the other two still
  // do, and the hour-held ranking is still offered.
  var mixed = [];
  for (var m = 0; m < 10; m++) {
    mixed.push(atHour('Pair1', 1, GOOD + 3 + (m % 3) * 0.1, m % 2));
    mixed.push(atHour('Pair2', 1, GOOD - 3 + (m % 3) * 0.1, m % 2));
    mixed.push(atHour('Lonely', 16, POOR + (m % 3) * 0.1, m % 2));
  }
  var mix = A.areas(mixed, { key: KEY, strata: HOUR });
  var byName = function (r, n3) {
    return r.groups.filter(function (x) { return x.name === n3; })[0];
  };
  eq('a town alone in its hour gets no figure', byName(mix, 'Lonely').matched, null);
  ok_('...while the two that share an hour do',
      byName(mix, 'Pair1').matched !== null && byName(mix, 'Pair2').matched !== null);
  eq('...so the ranking is still held still', mix.matched, true);
  /* The one that has no figure sorts to the END — it is not the worst town, it
   * is not in the order at all — and the spread is taken over the towns that
   * HAVE figures. Taken over `kept` instead, the null coerces to zero and the
   * span silently becomes the leader's own figure: 6 where the truth is 12. */
  eq('...with the town that has no figure last',
     mix.groups[mix.groups.length - 1].name, 'Lonely');
  eq('...and the spread measured between the two that do',
     mix.spread,
     Math.round((byName(mix, 'Pair1').matched
                 - byName(mix, 'Pair2').matched) * 100) / 100);
  ok_('...which is the whole span, not the leader\'s figure (' + mix.spread + ')',
      mix.spread > Math.abs(byName(mix, 'Pair1').matched) + 1);

  /* ---- outings against calendar days ---- */
  // Two questions, not two answers to one. daysIn is right for a BLOCK, which
  // lies inside one calendar date by construction; outingsIn is right for
  // anything that does not.
  var nightOut = [{ at: day(0, 22, 0) }, { at: day(1, 1, 0) }];
  eq('a shift across midnight is two calendar days', A.daysIn(nightOut), 2);
  eq('...and one outing', A.outingsIn(nightOut), 1);
  eq('...while two evenings are two of both',
     A.outingsIn([{ at: day(0, 22, 0) }, { at: day(1, 22, 0) }]), 2);
  // 4am is the edge, so both sides of it are the check that says where it is.
  eq('3:59am still belongs to the night before',
     A.outingsIn([{ at: day(0, 22, 0) }, { at: day(1, 3, 59) }]), 1);
  eq('...and 4:00am opens a new one',
     A.outingsIn([{ at: day(0, 22, 0) }, { at: day(1, 4, 0) }]), 2);
  eq('a row no clock can read is not an outing',
     A.outingsIn([{ at: 1e20 }, { at: day(0, 22, 0) }]), 1);
  eq('nothing came off no outings', A.outingsIn([]), 0);
  eq('...and so does nothing at all', A.outingsIn(null), 0);
})();

/* ---- what the answer rests on, which is not the line ---- */
/* Every verdict is (pay - miles x costPerMile) over hours. This file has an
   apparatus for checking the LINE and none for the other number: it is a SEED,
   set to 30c by rpi/calibrate.py, whose own comment calls it "a petrol midsize
   with some depreciation in it" and expects the driver to edit it. On the
   owner's week it is 30c on all 1,166 rows, which is what never editing looks
   like — and the recommended line is $24 at 15c, $20 at 30c and $18 at 45c. */
(function () {
  // Read off the rows, because the rate is already in them: every row carries
  // the deduction and the distance it was applied to.
  var priced = [offer(0, 20, 30, 3.0), offer(5, 20, 30, 3.0),
                offer(10, 20, 30, 3.0)];
  priced.forEach(function (o) { o.miles = 10; });
  eq('the running cost is read off the rows rather than asked for',
     A.costPerMileIn(priced), 0.3);
  var withJunk = priced.concat([(function () {
    var o = offer(15, 20, 30, 3.0); o.miles = 0.01; return o;
  }())]);
  eq('...by the median, so a misread distance cannot move it',
     A.costPerMileIn(withJunk), 0.3);
  eq('a week with no distances has no running cost to read',
     A.costPerMileIn([offer(0, 20, 30, 0)]), null);
  eq('...and neither has nothing at all', A.costPerMileIn([]), null);
  var free = [offer(0, 20, 30, 0)];
  free.forEach(function (o) { o.miles = 10; });
  eq('a car that costs nothing to drive has no sweep', A.costLadder(free), null);

  // The sweep itself, on a market built so the answer MOVES: jobs with real
  // distance on them, where charging more a mile eats the ones that only just
  // clear the line.
  var market = [];
  for (var i = 0; i < 80; i++) {
    var o = offer(i * 3, 14 + (i % 7) * 3, 30, 0);
    o.miles = 12 + (i % 5) * 4;
    o.cost = o.miles * 0.30;
    market.push(o);
  }
  var lad = A.costLadder(market, { target: 25 });
  ok_('a sweep comes back', lad && lad.length > 1);
  if (lad) {
    // Anchored on the driver's OWN rate, not a fixed list: a table that did
    // not contain their number would be answering somebody else's question.
    var mine = lad.filter(function (r) { return r.mine; });
    eq('...with exactly one row marked as the driver own', mine.length, 1);
    eq('...and that row is the rate their journal actually used',
       mine[0].perMile, 0.3);
    eq('...swept from half their rate', lad[0].perMile, 0.15);
    eq('...to double it', lad[lad.length - 1].perMile, 0.6);
    // The rates climb, and each row's recommendation sits inside its own
    // range. Those are the structural claims; MONOTONICITY IS NOT ONE.
    //
    // "A dearer mile can never ask for a higher line" was asserted here first
    // and is false: the replay picks the best of a discrete ladder of whole
    // dollars, and lowering every offer's net rate can move which rung wins
    // either way. It held on the owner's real week — $24, $21, $20, $18, $16
    // — and that is a fact about that week, not about the arithmetic. This
    // check failed on the first synthetic market it was run against, which is
    // the only reason it is not in the file as a comment claiming otherwise.
    for (var j = 1; j < lad.length; j++) {
      ok_('the rates climb (' + lad[j].perMile + ')',
          lad[j].perMile > lad[j - 1].perMile);
    }
    lad.forEach(function (r) {
      ok_('the line it suggests at ' + r.perMile + ' is inside its own range',
          r.suggested >= r.low && r.suggested <= r.high);
    });
    lad.forEach(function (r) {
      eq('$25 is inside the range at ' + r.perMile + ' exactly when it is',
         r.holds, 25 >= r.low && 25 <= r.high);
    });
  }
  // THE ANSWER ACTUALLY MOVES, which is the entire claim the table makes.
  // Without this the sweep could stop re-scoring altogether — hand usable()
  // each row's original deduction back — and every check above would still
  // pass, because they are all about the shape of the table and not about the
  // figures in it. Measured: that mutation survived until this line existed.
  if (lad) {
    var lines = lad.map(function (r) { return r.suggested; });
    ok_('...and the line it recommends is not the same at every rate (' + lines + ')',
        lines.some(function (v) { return v !== lines[0]; }));
  }

  // Anchored on THEIR rate, not on a number written into this file. A market
  // priced at 20c must produce a table containing 20c, which a hardcoded 30c
  // would not — and the fixture above is at 30c, so it cannot tell.
  var cheap = market.map(function (o) {
    var c = {}, k;
    for (k in o) { if (Object.prototype.hasOwnProperty.call(o, k)) c[k] = o[k]; }
    c.cost = c.miles * 0.20;
    return c;
  });
  var cheapLad = A.costLadder(cheap, { target: 25 });
  ok_('a journal priced at 20c is swept around 20c, not around a constant',
      cheapLad && cheapLad.filter(function (r) { return r.mine; })
        .every(function (r) { return r.perMile === 0.2; }));

  eq('nothing at all has no rate to sweep around', A.costLadder([]), null);

  // A JOURNAL WITH NO DISTANCES AT ALL, which is the case the guard is really
  // for and the empty one cannot show. With pay and minutes but no miles there
  // is no rate to read, so every multiple of it is NaN — and without the guard
  // the dedup never fires (NaN never equals NaN), five identical rows come
  // back, and the table prints "a mile costs $NaN" five times. Measured: that
  // is what removing the guard actually does.
  var noMiles = [];
  for (var m = 0; m < 40; m++) noMiles.push(offer(m * 3, 14 + (m % 7) * 3, 30, 0));
  eq('a journal with no distances has no rate to sweep around',
     A.costLadder(noMiles, { target: 25 }), null);

  // ...and a row with no distance is charged NOTHING at each rate, not left
  // holding whatever deduction it arrived with. Its old cost was computed
  // against a distance this sweep is replacing; keeping it would price one row
  // at the driver's rate while every other row moved.
  var mixed = market.map(function (o) {
    var c = {}, k;
    for (k in o) { if (Object.prototype.hasOwnProperty.call(o, k)) c[k] = o[k]; }
    return c;
  });
  mixed.slice(0, 12).forEach(function (o) { o.miles = null; o.cost = 9.99; });
  var mixedLad = A.costLadder(mixed, { target: 25 });
  ok_('a sweep still comes back with some rows lacking a distance',
      mixedLad && mixedLad.length > 1);
  if (mixedLad) {
    ok_('...and the sweep did not mutate the rows it was given',
        mixed.slice(0, 12).every(function (o) { return o.cost === 9.99; }));
    // A row with no distance is charged NOTHING at each rate, not left holding
    // the deduction it arrived with — that deduction was computed against a
    // distance this sweep is replacing. Checked by building the same journal
    // with those rows already at zero: if the sweep charges them right, the
    // two tables are the same table.
    var zeroed = mixed.map(function (o) {
      var c = {}, k;
      for (k in o) { if (Object.prototype.hasOwnProperty.call(o, k)) c[k] = o[k]; }
      if (c.miles === null) c.cost = 0;
      return c;
    });
    eq('a row with no distance is charged nothing, not its old deduction',
       JSON.stringify(A.costLadder(zeroed, { target: 25 })),
       JSON.stringify(mixedLad));
  }

  // The offers copied once for the whole sweep, not once a rung. Each of the
  // five passes copied every field of every offer, the OCR text and all, to
  // change one — 223 ms of a 15,000-offer sweep against 96 copied once — so
  // a field the sweep never changes is read here to count the copies. The
  // answer is the table above, and the offers handed in stay as they were.
  var reads = 0;
  var watched = market.map(function (o) {
    var c = {}, k;
    for (k in o) { if (Object.prototype.hasOwnProperty.call(o, k)) c[k] = o[k]; }
    Object.defineProperty(c, 'text', { enumerable: true,
      get: function () { reads++; return 'Delivery\n$' + o.pay; } });
    return c;
  });
  var asHanded = JSON.stringify(market);
  eq('the sweep over offers that count their copies is the same table',
     JSON.stringify(A.costLadder(watched, { target: 25 })), JSON.stringify(lad));
  eq('...each offer copied once for all ' + (lad ? lad.length : 0) + ' rungs, not once a rung',
     reads, market.length);
  eq('...and the offers it was handed are as they were', JSON.stringify(market), asHanded);

  var noTarget = A.costLadder(market, {});
  ok_('with no line set, the sweep says nothing about one',
      noTarget && noTarget.every(function (r) { return r.holds === null; }));

  /* ---- which rungs the line survives, as a list and not a cut-off ---- */
  //
  // The offers page printed the FIRST failing rung as an upper bound: "your line
  // is only inside the range while a mile costs under about $0.15". That reading
  // needs `holds` to go false-then-true and never back, and `holds` is
  // two-sided — `target >= low && target <= high` — so a line can be too high
  // for a cheap mile and land inside once the mile gets dearer. Swept over the
  // owner's 1,166-offer week at every whole-dollar target from $5 to $45, that
  // sentence contradicted the table four lines above it at 34 of the 41 targets
  // that render the block.
  //
  // Hand-built ladders, because the point is the SHAPE of `holds` and a replay
  // cannot be asked for a shape on demand.
  var rung = function (perMile, holds, isMine) {
    return { perMile: perMile, holds: holds, mine: !!isMine };
  };
  // The shape at the driver's own $25: cheap rates hold, dear ones do not. The
  // one case the old sentence got right, which is why nobody saw the rest.
  var falling = A.costHolds([rung(0.15, true), rung(0.22, true),
                             rung(0.30, true, true), rung(0.45, false),
                             rung(0.60, false)]);
  eq('the rates a line survives are listed', JSON.stringify(falling.holds),
     '[0.15,0.22,0.3]');
  eq('...and the rates it does not', JSON.stringify(falling.fails), '[0.45,0.6]');
  eq('...and whether the driver\'s own rate is one of them', falling.mineHolds, true);

  /* The shape at $20, which is the line the page ITSELF recommends on the
   * owner's week: the cheap rungs fail and the dear ones hold, so the old
   * sentence named $0.15 as a ceiling while the row marked "(yours)" at $0.30
   * read "inside" four lines above it. */
  var rising = A.costHolds([rung(0.15, false), rung(0.22, false),
                            rung(0.30, true, true), rung(0.45, true),
                            rung(0.60, true)]);
  eq('a line too high for a cheap mile holds once the mile gets dearer',
     JSON.stringify(rising.holds), '[0.3,0.45,0.6]');
  eq('...and the cheap rungs are the ones that fail',
     JSON.stringify(rising.fails), '[0.15,0.22]');
  ok_('...so there is no single cut-off to name, and none is', rising.any);

  /* And the shape no inequality can express at all, which the owner's week
   * really produces at a $21 target: the line fails at the CHEAPEST rung and at
   * the DEAREST, and holds in between. */
  var middle = A.costHolds([rung(0.15, false), rung(0.22, true),
                            rung(0.30, true, true), rung(0.45, true),
                            rung(0.60, false)]);
  eq('a line can fail at both ends and hold in the middle',
     JSON.stringify(middle.holds), '[0.22,0.3,0.45]');
  eq('...with both ends named as failures',
     JSON.stringify(middle.fails), '[0.15,0.6]');
  eq('...and it is not "all of them"', middle.all, false);

  // Nothing holds anywhere, which is 27 of the 41 targets on the owner's week.
  // The old sentence still named a cut-off there — the cheapest rung, whose own
  // row reads "outside".
  var none = A.costHolds([rung(0.15, false), rung(0.30, false, true),
                          rung(0.60, false)]);
  eq('a line no cost can rescue holds nowhere', none.any, false);
  eq('...and lists no rate as holding', JSON.stringify(none.holds), '[]');
  eq('...while saying the driver\'s own rate is not one', none.mineHolds, false);

  var every = A.costHolds([rung(0.15, true), rung(0.30, true, true),
                           rung(0.60, true)]);
  ok_('a line that survives the whole sweep says so', every.all && every.any);

  // No target set: `holds` is null on every rung, and null is neither a hold nor
  // a failure. "It holds everywhere" would be a claim about a comparison that
  // was never made.
  var untested = A.costHolds([rung(0.15, null), rung(0.30, null, true),
                              rung(0.60, null)]);
  eq('an untested ladder holds nothing', untested.any, false);
  eq('...and fails nothing either', JSON.stringify(untested.fails), '[]');
  eq('...and is not "all of them"', untested.all, false);
  eq('...and says nothing about the driver\'s own rate', untested.mineHolds, null);

  /* The invariant, asked of every shape above rather than of one: the two lists
   * together are exactly the rungs that were tested, and no rate is in both. A
   * sentence built from these cannot describe a rung it did not read. */
  [[falling, 5], [rising, 5], [middle, 5], [none, 3], [every, 3]]
    .forEach(function (pairArg, i) {
      var h = pairArg[0], n = pairArg[1];
      eq('every tested rung is accounted for (' + i + ')',
         h.holds.length + h.fails.length, n);
      eq('...and none is in both lists (' + i + ')',
         h.holds.filter(function (v) { return h.fails.indexOf(v) >= 0; }).length, 0);
    });
})();

/* ---- targets: what to aim for, described (the owner, 30 Oct 2026) ---- */
/* Advice.targets: realistic $/hr per three-hour block and overall, the $/mi
   of the offers that cleared the line, advise's own line reused, and the
   towns that beat chance. Every fixture invented. Descriptive: nothing it
   returns may change an offer. */
(function () {
  function at(day, h, m) { return new Date(2026, 2, day, h, m || 0).getTime(); }
  var TOWN = function (o) { return o.town || null; };
  function row(id, when, perHour, extra) {
    var o = { id: id, at: when, perHour: perHour, pay: perHour * 30 / 60, minutes: 30,
              billedMinutes: 30, miles: 5, cost: 0, whole: true, target: 25, state: 'no' };
    Object.keys(extra || {}).forEach(function (k) { o[k] = extra[k]; });
    return o;
  }
  // 6-9pm: 40 offers on two evenings at $10..$49; 9pm-12: 29 offers.
  var rows = [];
  for (var i = 0; i < 40; i++) rows.push(row('e' + i, at(2 + i % 2, 19, i), 10 + i));
  for (i = 0; i < 29; i++) rows.push(row('n' + i, at(2 + i % 2, 22, i), 10 + i));
  var before = JSON.stringify(rows);
  var eve = A.blockOf(at(2, 19)), late = A.blockOf(at(2, 22));
  var t = A.targets(rows, [], { target: 25 });
  var bE = t.blocks.filter(function (b) { return b.block === eve; })[0];
  var bL = t.blocks.filter(function (b) { return b.block === late; })[0];
  eq('targets: a block at the floor of ' + A.TARGET_OFFERS + ' offers has its P90 (type 7, the places report\'s)',
     bE.p90, 45.1);
  eq('...and its P50 and P75', [bE.p50, bE.p75].join(), [29.5, 39.25].join());
  eq('...a block one under it has none', bL.p90, null);
  ok_('...and says "not enough" with its count', /9pm–12: not enough offers yet for percentiles \(29 of 30\)/
     .test(t.lines.rate.join('\n')));
  eq('...the top-10% line names the block\'s threshold',
     t.lines.rate.filter(function (l) { return l.indexOf('6–9pm:') === 0; })[0]
       .indexOf('6–9pm: offers worth $45.10/hr or more are your top 10%'), 0);
  // $/mi: pay over the card's miles of offers that cleared the line. 6-9pm
  // has 25 at or over $25 ($25..$49), each 5 miles at 30 min.
  eq('$/mi of the offers that cleared the line: their median and P75 (pay / miles)',
     [bE.cleared, bE.ppm50, bE.ppm75].join(), [25, 3.7, 4.3].join());
  var t7 = A.targets(rows.filter(function (o) { return !(o.at >= at(2, 19) && o.at < at(4, 0) && o.perHour >= 25)
    || o.perHour < 32; }), [], { target: 25 });
  var b7 = t7.blocks.filter(function (b) { return b.block === eve; })[0];
  eq('...under ' + A.TARGET_CLEARED + ' cleared, no $/mi, its count kept', [b7.cleared, b7.ppm50].join(), [7, null].join());
  ok_('...and no $/mi line is ever a rule: the note says it earned less', /24% less/.test(t.lines.notes.join(' ')));
  eq('nothing the targets read is changed', JSON.stringify(rows), before);

  // Timed takes: real $/hr = (pay - the card's cost) / (Took to put-down).
  function take(id, by, mins, extra) {
    var o = rows.filter(function (r) { return r.id === id; })[0];
    var x = { id: id, pay: 20, tookAt: o.at, endedAt: o.at + mins * 60000, by: by };
    Object.keys(extra || {}).forEach(function (k) { x[k] = extra[k]; });
    return x;
  }
  rows[0].cost = 2;
  var four = [take('e0', 'gps', 60), take('e1', 'screen', 60), take('e2', 'finished-door', 30),
              take('e3', 'finished-stop', 40)];
  var noise = [take('e4', 'drop', 10), take('e5', 'chooser', 10), take('e6', 'replaced', 1),
               take('e7', 'gps', 60, { addon: true })];
  var tt = A.targets(rows, four.concat(noise), { target: 25 });
  var b4 = tt.blocks.filter(function (b) { return b.block === eve; })[0];
  eq('timed takes: GPS, screen and finished-*; a Drop press, chooser, replaced and an add-on left out',
     b4.timed, 4);
  eq('...under ' + A.TARGET_TIMED + ' timed, no median', b4.real, null);
  var five = four.concat([take('e8', 'gps', 30)]);
  var b5 = A.targets(rows, five, { target: 25 }).blocks.filter(function (b) { return b.block === eve; })[0];
  // $18 (e0: 20-2 over 1 h), $20, $40, $30, $40 -> median $30.
  eq('...at ' + A.TARGET_TIMED + ', the median, net of the card\'s cost', [b5.timed, b5.real].join(), [5, 30].join());
  eq('...a caller\'s own rule of what is timed is used', A.targets(rows, noise, {
    target: 25, isTimed: function (x) { return x.by === 'drop' || x.by === 'chooser'; } }).overall.timed, 2);
  rows[0].cost = 0;

  // The replay is advise's, reused: its plateau, and where the line sits.
  var shift = [];
  for (var k = 0; k < 400; k++) {
    var r = (k * 37) % 41;
    shift.push(row('s' + k, at(2 + Math.floor(k / 100), 18) + (k % 100) * 3 * 60000, r < 30 ? 8 + r / 3 : 30 + r,
                   { minutes: 20, billedMinutes: 20 }));
    shift[k].pay = shift[k].perHour * 20 / 60;
  }
  var adv = A.advise(shift, { target: 25 });
  var ts = A.targets(shift, [], { target: 25 });
  ok_('the replay answer is advise\'s: ready, the same plateau', adv.ready && ts.replay.ready
     && ts.replay.low === adv.low && ts.replay.high === adv.high && ts.replay.suggested === adv.suggested);
  eq('...and says where the driver\'s line sits in it', ts.replay.side,
     25 < adv.low ? 'below' : 25 > adv.high ? 'above' : 'inside');
  ok_('...in one line, over all hours', ts.lines.rate.filter(function (l) {
    return l.indexOf('The replay\'s best $/hr line, over all hours: $' + adv.low + '–$' + adv.high + '/hr (yours: $25') === 0;
  }).length === 1);
  ok_('...and no block carries a line of its own (AUDITS: a line per block earned less)',
     !ts.blocks.some(function (b) { return 'low' in b || 'suggested' in b; })
     && /not one per block/.test(ts.lines.notes.join(' ')));
  var thin = A.targets(rows.slice(0, 10), [], { target: 25 });
  eq('...a refusal is advise\'s refusal, said as not enough yet', [thin.replay.ready, thin.replay.reason].join(),
     [false, 'thin'].join());
  ok_('...with its counts', /not enough yet \(\d+ of 40 offers/.test(thin.lines.rate.join(' ')));

  // Towns: no effect -> indistinguishable; a real effect -> named.
  function world(boost) {
    var out = [];
    ['Aster', 'Briar', 'Clove'].forEach(function (town, ti) {
      for (var j = 0; j < 60; j++) {
        var base = 10 + ((j * 7 + ti * 3) % 20);
        out.push(row(town + j, at(2 + j % 3, 19, j % 60), base + (ti === 0 ? boost : 0), { town: town }));
      }
    });
    return out;
  }
  var flat = A.targets(world(0), [], { target: 25, key: TOWN });
  ok_('towns with no effect: no town named, "indistinguishable" (' + flat.lines.areas[0] + ')',
     !flat.overall.towns.real && /indistinguishable/.test(flat.lines.areas[0])
     && !/Aster \(/.test(flat.lines.areas.join(' ')));
  var sharp = A.targets(world(12), [], { target: 25, key: TOWN });
  var top = sharp.overall.towns.groups[0];
  ok_('a town that pays more in the same hours is named first, with its score and top-10% share ('
     + sharp.lines.areas[0] + ')',
     sharp.overall.towns.real && top.name === 'Aster' && top.beats && top.score > 0
     && /^All hours \(hours held\): Aster \(\+\$\d+\.\d\d\/hr vs the other towns in the same hours, \d+% top-10% against their \d+%\)/
       .test(sharp.lines.areas[0]));
  var few = A.targets(world(12).filter(function (o) { return o.town === 'Aster' || /^Briar[0-6]$/.test(o.id); }),
                      [], { target: 25, key: TOWN });
  ok_('...under the floor a town is not ranked, and two are needed to test', !few.overall.towns.tested
     && /not enough yet — fewer than two towns have 8 offers on 2 shift days/.test(few.lines.areas[0]));
  eq('...the caller\'s floor is used and said', A.targets(world(12), [], { target: 25, key: TOWN, townFloor: 61 })
    .overall.towns.tested, false);
  eq('no key, no town lines', A.targets(rows, [], { target: 25 }).lines.areas.length, 0);
  eq('an empty window: no blocks, nothing to say about towns, the replay not ready',
     (function () { var e = A.targets([], [], { target: 25, key: TOWN }); return [e.blocks.length, e.overall.offers,
       e.overall.towns.tested, e.replay.ready, e.lines.rate.length, e.lines.areas.length].join(); }()),
     [0, 0, false, false, 0, 0].join());
})();

// --- along the route: a DoorDash card with its store and no customer ----------
// Advice.alongRoute, road miles in, road miles out (server.js alongHint asks the
// roads). Invented figures.
(function () {
  var J = function (v) { return JSON.stringify(v); };
  var f = function (o) {
    return A.alongRoute(Object.assign({ pickMi: 0, approachMi: 0.6, cardMi: 2.0, afterMi: 0.6,
                                        slackMi: 0.4 }, o));
  };
  // R = 2.0 - 0.6 = 1.4, ±0.4: the least 1.0 - 0.6, the most 1.8 + min(1.8, 0.6).
  eq('the store on the run: it adds its own road, and the customer from R - L to R + min(R, L)',
     J(f({})), J({ pickMi: 0, dropLo: 0.4, dropHi: 2.4, reachMi: 1.8, along: false }));
  eq('...a held end further than the customer can be: the least is nothing',
     f({ afterMi: 5 }).dropLo, 0);
  eq('...and the most is the out-and-back, 2R, not R + L',
     f({ afterMi: 5 }).dropHi, 3.6);
  eq('...a customer further than the held end: the least is the difference',
     f({ cardMi: 6.6, afterMi: 1.0 }).dropLo, 4.6);
  eq('the store far off the run: its road, and a range as wide as the card allows',
     J(f({ pickMi: 6.87, approachMi: 3.47, cardMi: 6.0, afterMi: 4.68, slackMi: 0.9 })),
     J({ pickMi: 6.9, dropLo: 0, dropHi: 6.9, reachMi: 3.5, along: false }));
  eq('the customer\'s whole area within the slack of the store, on the run: along your route',
     f({ cardMi: 0.7 }).along, true);
  eq('...not with a store that adds a mile', f({ cardMi: 0.7, pickMi: 1.0 }).along, false);
  eq('rounded outward: the low end down and the high end up, so it stays a bound',
     J([f({ cardMi: 2.07 }).dropLo, f({ cardMi: 2.07 }).dropHi]), J([0.4, 2.5]));
  eq('the card\'s miles do not reach the store (a wrong pin, or miles from elsewhere): nothing',
     f({ approachMi: 3.0 }), null);
  eq('...a figure missing: nothing', f({ afterMi: null }), null);
  eq('a store the road puts a hair off: never a negative figure', f({ pickMi: -0.03 }).pickMi, 0);
})();

console.log(fail ? '\n' + pass + ' passed, ' + fail + ' FAILED'
                 : '\nAll ' + pass + ' target-advice checks passed');
process.exit(fail ? 1 : 0);
