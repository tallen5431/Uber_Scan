/* Offline cache.
 *
 * This used to be cache-first with a hand-bumped version, and the version was
 * load-bearing: forget it and a phone that has already installed the app serves
 * the old code forever. The comment said so — "bumped whenever a file in ASSETS
 * changes" — and it still went wrong twice in two commits. `scan.js` was fixed
 * so the phone could read a shop order at all, `offer-parser.js` was fixed so a
 * card with no readable distance stopped feeding a gross rate into the medians,
 * and neither reached a single installed phone, because the constant below did
 * not move. A rule that has to be remembered on every commit is a rule that
 * gets forgotten on some commit.
 *
 * So the shell was made stale-while-revalidate: served from cache at once, then
 * re-fetched in the background and the entry replaced. Forgetting to bump cost
 * one page load instead of costing everything, and the version became a
 * convenience rather than the mechanism. It still is: the shell is now asked
 * of the network first, and kept as one build — see the fetch handler.
 *
 * The two caches are separate for a reason that would have bitten the obvious
 * fix. `vendor/` — the OCR engine and its language data, about 15MB — was never
 * in ASSETS; it only ever landed in the cache opportunistically, in the fetch
 * handler, under the same key. `activate` deletes every cache that is not the
 * current one. So simply bumping the version would have deleted the engine and
 * install would not have put it back: a phone with no signal would have lost
 * the scanner entirely, in the name of shipping a scanner fix.
 */
var SHELL = 'uberscan-shell-v57';   // v57: build-watch.js, both panels' reload on a new build

/* Bumped only when the vendored engine itself changes, which is rare and
 * deliberate. Held apart from the shell so that shipping app code never costs
 * anyone 15MB of re-download, and never leaves an offline phone without a
 * reader. */
var BLOB = 'uberscan-vendor-v1';

var ASSETS = [
  './',
  'index.html',
  'styles.css',
  'ui.js',
  'offer-parser.js',
  'journal-client.js',
  'scan.html',
  'scan.css',
  'scan.js',
  'live.html',
  'journal.html',
  'advice.js',
  // The offers page loads this on every open now, for its map sheet. Leaflet
  // and the tiles are deliberately NOT here: they come from a CDN, they are
  // large, and the sheet says so plainly when there is no signal. What must
  // not happen is the offers page itself failing to open in a car park
  // because one of its scripts was missing from the shell.
  'map-view.js',
  // ...and where the restaurants cluster, for the map's faint overlay
  // (food-areas.js); the map draws nothing without it, and nothing else
  // needs it.
  'food-areas.js',
  'pagebar.js',
  // ...and the words and raw figures the driving panel shares with lite's
  // card. live.html draws "--" without it rather than failing, but a panel
  // that came up from the shell with no signal would show no raw $/hr or
  // $/mi at all.
  'card-words.js',
  // ...and the build watch both panels load (build-watch.js): which build
  // the page came from, and when it may load the new one. A panel up from
  // the shell without it reloads nothing, and says nothing, which is the
  // old behaviour rather than a broken page; listed so it is never that.
  'build-watch.js',
  // ...and the page that file was split out of. It was the only .html this
  // server serves that was not in the shell, and the navigate fallback below
  // used to answer for it with index.html — so offline, "Map check" opened the
  // ride calculator under the map's own URL, which is a page lying about which
  // page it is. The map itself needs the network for tiles and lookups and
  // says so; opening at all is a different question, and the answer to it was
  // the wrong page rather than an honest one.
  'map.html',
  // The list of 📷 Snaps. Nothing to show offline — the pictures are on the
  // rig — but it opens as itself and says it cannot reach the rig, rather
  // than as the offline notice for a page this build has never heard of.
  'snaps.html',
  // ...and the shift so far, for the same reason: it needs the rig for its
  // figures, and offline it opens as itself and says it cannot reach it.
  'shift.html',
  // Two scripts journal.html loads by a tag it writes when it needs them:
  // trends.js for the trend figures and the offers CSV, earnings.js for the
  // paid-range box. They were never listed, so offline those parts had
  // nothing to run, and online the cache could pair a new journal.html with
  // an old trends.js — the very mismatch the shell is kept as one build to
  // prevent. rpi/test_scanjs.py now reads every script
  // each page loads and asks that it is here.
  'trends.js',
  'earnings.js',
  'manifest.webmanifest',
  'icons/icon-192.png',
  'icons/icon-512.png',
  'icons/maskable-512.png',
  'icons/apple-touch-icon.png'
];

function isVendor(pathname) {
  return pathname.indexOf('/vendor/') !== -1;
}

/* How long the network has to answer for a shell file before the cache does.
 * The server is this rig's own, on localhost, where a file comes back in
 * milliseconds; a phone on the hotspot pays a round trip, and a link that
 * opens and never answers — car wifi does exactly that — costs this much
 * before the cached copy is served. Three seconds is chosen, not measured. */
var SHELL_WAIT_MS = 3000;

// The network's answer, or a refusal once SHELL_WAIT_MS has passed. Raced
// rather than aborted: a navigation's own Request cannot be re-made with a
// signal on it, and a fetch that lands late is simply not used.
function within(req, ms) {
  return Promise.race([
    fetch(req),
    new Promise(function (_, refuse) {
      setTimeout(function () { refuse(new Error('no answer in ' + ms + 'ms')); }, ms);
    })
  ]);
}

// Whether a path is one of the shell's own files.
function inShell(pathname) {
  return ASSETS.some(function (a) {
    return new URL(a, self.location).pathname === pathname;
  });
}

/* A shell file the network has just answered, kept. The same as the cached
 * copy: nothing to do. Different: a new build is on the server, and the
 * WHOLE shell is fetched into the cache together — Cache.addAll stores all of
 * it or none of it — so the copy an offline load comes up from is one build,
 * never this file new beside the rest old. Not cached yet, or not one of the
 * shell's files: kept on its own, as before. */
function keepShell(req, url, res) {
  // Query strings are cache-busters here, and storing them accumulates
  // entries nothing will ever ask for again.
  if (!res || !res.ok || res.type !== 'basic' || url.search) return null;
  return caches.open(SHELL).then(function (c) {
    return c.match(req).then(function (old) {
      if (!old || !inShell(url.pathname)) return c.put(req, res);
      return Promise.all([old.text(), res.clone().text()]).then(function (both) {
        if (both[0] === both[1]) return null;
        return wholeShell(c, req, both[1]);
      });
    });
  });
}

/* The whole shell, fetched once per build however many of its files notice.
 *
 * Every changed file used to start an addAll of its own, and a deploy changes
 * several files that one page loads: the panel asks for live.html,
 * map-view.js, card-words.js and styles.css, each saw itself differ from the
 * cache before the first refresh had landed, and one reload after a deploy of
 * those four pulled the shell five times over — 92 requests, 9.7 MB, measured
 * with the worker in control. On a phone on the hotspot that is the data plan.
 *
 * So one refresh is in flight at a time, and a file that finds one running
 * waits for it and then asks the cache again: the refresh fetched the server's
 * copy, so normally it now holds what this file saw, and nothing more is done.
 * Still different — a deploy landed while that refresh was half way — and one
 * more refresh is started, or joined. One, not a loop: a server whose answer
 * changed on every request would otherwise refresh the shell forever. */
var refreshing = null;

/* The shell this server can serve. A lite rig shuts map.html and shift.html
 * (lite/lite.js), and Cache.addAll fails whole on one 404, so on a lite rig's
 * Wi-Fi the shell never installed at all. /api/lite names what it shuts; a
 * full rig says lite: false, and no answer (offline, an old server) is the
 * whole list, as it always was. */
function shellList() {
  return fetch('api/lite', { cache: 'no-store' }).then(function (r) {
    return r.ok ? r.json() : null;
  }).then(function (j) {
    var shut = j && j.lite === true && Array.isArray(j.shut) ? j.shut : [];
    return ASSETS.filter(function (a) { return shut.indexOf(a) < 0; });
  }, function () { return ASSETS; });
}

function refreshShell(c) {
  if (!refreshing) {
    refreshing = shellList().then(function (list) { return c.addAll(list); }).then(function () { refreshing = null; },
                                       function (err) { refreshing = null; throw err; });
  }
  return refreshing;
}

function wholeShell(c, req, seen) {
  if (!refreshing) return refreshShell(c);
  return refreshing.catch(function () {}).then(function () {
    return c.match(req);
  }).then(function (now) {
    return now ? now.text() : null;
  }).then(function (now) {
    return now === seen ? null : refreshShell(c);
  });
}

self.addEventListener('install', function (e) {
  e.waitUntil(
    caches.open(SHELL)
      .then(function (c) { return shellList().then(function (list) { return c.addAll(list); }); })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (e) {
  e.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.map(function (k) {
        // Both survive. Deleting BLOB here is what would cost an offline phone
        // its reader; deleting neither is what would leave old shells around.
        return (k === SHELL || k === BLOB) ? null : caches.delete(k);
      }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener('fetch', function (e) {
  if (e.request.method !== 'GET') return;

  var url = new URL(e.request.url);
  if (url.origin !== self.location.origin) return;

  /* The live endpoints must never touch the cache, and a cache-first worker
   * gets all three of them wrong in a different way:
   *
   *   /api/status    answers once and is then frozen at that answer forever,
   *                  because Cache.match happily satisfies a request that
   *                  asked for `cache: 'no-store'`. The page would seed
   *                  itself from a snapshot of whatever the scanner was
   *                  doing the first time it was ever opened.
   *   /api/frame.jpg is fetched with a cache-busting `?t=<ms>` twice a
   *                  second, and every distinct URL is a distinct cache
   *                  entry — a few hours of watching fills the quota with
   *                  stale JPEGs.
   *   /api/events    is server-sent events: a response body that never ends.
   *                  Cloning it into cache.put() buffers a stream with no
   *                  last byte.
   *
   * None of it is any use offline either — it is all live state from a
   * scanner that is, by definition, not running.
   */
  if (url.pathname.indexOf('/api/') === 0) return;

  /* The engine and its language data: many megabytes, and they only change
   * when someone re-vendors them. Cache-first and left alone, so a page load
   * never re-fetches them and a bump of the app shell never evicts them. */
  if (isVendor(url.pathname)) {
    e.respondWith(
      caches.match(e.request).then(function (hit) {
        if (hit) return hit;
        return fetch(e.request).then(function (res) {
          if (res && res.ok && res.type === 'basic' && !url.search) {
            var copy = res.clone();
            // Waited for, so the browser does not stop the worker before
            // the engine is stored (see the shell's below).
            e.waitUntil(caches.open(BLOB).then(function (c) { return c.put(e.request, copy); }));
          }
          return res;
        });
      })
    );
    return;
  }

  /* Everything else: the NETWORK first, inside SHELL_WAIT_MS, and the cache
   * when it does not answer in time or at all.
   *
   * This was stale-while-revalidate — the cached copy at once, and each file
   * refreshed in the background on its own — and "on its own" is what went
   * wrong. live.html and map-view.js are one program in two files, and the
   * offers page and the map page load map-view.js without live.html, so after
   * a deploy the panel ran one build's live.html against the other's
   * map-view.js: rpi/test_scanjs.py serves two builds one after the other
   * and measured it. Every `MV && MV.x` guard in live.html is there because
   * of that pairing, and the one that was missing (nightFor) stopped the
   * panel's clock. Asked of the server first, the pair is whatever the
   * server has; the cache, which is what an offline load comes up from, is
   * kept as one build (keepShell). The cost is a round trip per file, which
   * on localhost is the milliseconds the Pi's own panel pays.
   *
   * Every write to the cache is inside e.waitUntil. They were fired and
   * forgotten, so the worker could be stopped with a write half done — the
   * three-line fix AUDITS.md recorded under Done ("The background refresh is
   * fired and forgotten") and that was never applied.
   *
   * A fetch that fails or is late leaves the cache alone: offline is the case
   * this file exists for. */
  var fresh = within(e.request, SHELL_WAIT_MS);
  e.waitUntil(fresh.then(function (res) {
    return keepShell(e.request, url, res.clone());
  }).catch(function () {}));
  e.respondWith(
    fresh.catch(function () {
      /* A page is looked up without its query; nothing else is.
       *
       * keepShell stores no query, so the cache holds `live.html` and never
       * `live.html?route` — and a plain match compares the whole URL, query
       * and all. `?route` is the phone's way into the panel (README, and the
       * ⤳ Route links on index.html and the offers page), so the
       * one address a phone uses offline was the one answered "No network,
       * and this page is not saved" while the page sat in the cache: the
       * reviewer's script, offline with the worker in control, had
       * live.html 200 and live.html?route 503. The same miss came online
       * whenever the rig took longer than SHELL_WAIT_MS. A page reads its
       * own query (live.html's ROUTE_VIEW reads location.search), so the
       * cached document opened under that address is the page asked for,
       * route view and all. A script or a
       * picture keeps the exact match: a query there is a cache-buster, and
       * an answer for a different one is a stranger failure than none. */
      var page = e.request.mode === 'navigate';
      return caches.match(e.request, { ignoreSearch: page }).then(function (hit) {
        // Nothing cached and no network. A navigation can still be answered
        // with the app shell; anything else has to fail as itself, because
        // handing back index.html in place of a script is a stranger failure
        // than not answering at all.
        if (hit) return hit;
        if (e.request.mode !== 'navigate') return Response.error();
        /* The app shell answers for the app's own entry, and for nothing else.
           This used to hand index.html to ANY uncached navigation, so a page
           this build had never heard of — or one simply missing from the list
           above, which map.html was — opened as the ride calculator under
           somebody else's URL, with the address bar and the content disagreeing
           and nothing saying which was right.
           The line above refuses the identical substitution for scripts, in as
           many words: "handing back index.html in place of a script is a
           stranger failure than not answering at all". A document is no
           different; it is only easier to mistake for the real thing. */
        var path = new URL(e.request.url).pathname.replace(/^\/+/, '');
        if (path === '' || path === 'index.html') return caches.match('index.html');
        return new Response(
          '<!doctype html><meta charset="utf-8">'
          + '<meta name="viewport" content="width=device-width,initial-scale=1">'
          + '<title>Offline</title>'
          + '<body style="font:16px/1.5 system-ui;margin:2rem;background:#0b0f14;color:#e6edf3">'
          + '<h1 style="font-size:20px">No network, and this page is not saved</h1>'
          + '<p>' + path.replace(/[&<>"]/g, '') + ' is not in the offline copy, '
          + 'so there is nothing to show you rather than something wrong.</p>'
          + '<p><a style="color:#7aa2f7" href="./">Open the app</a></p>',
          { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
      });
    })
  );
});
