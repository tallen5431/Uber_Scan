/* The build stamp and the panels' reload on a new build.
   Run with: node tests/buildstamp.test.js

   After tools/autoupdate.sh pulled and restarted the server, an open
   live.html or lite/lite.html went on running the old page's code against the
   new server until somebody reloaded it by hand (the codebase review, Dec
   2026, autoupdate-stale-panel-pages). Now server.js stamps its build at boot
   (BUILD_ID, on /api/status as `build`), and each panel, through
   build-watch.js, loads itself again once per new build, only when nothing is
   on it.

   Three parts. The rules of build-watch.js, asked directly. The stamp, off a
   real server.js. And both panels in a real browser across real restarts of
   that server: the build each restart answers is set by rewriting
   /api/status's `build` on the way to the page, since one checkout has one
   commit. Two stand-in scanners: one that sees no card (a reading with no
   verdict, the rig between offers) and one that holds a card up. The browser
   part is skipped (said, not failed) where playwright or chromium cannot be
   had, as the other browser suites skip. Nothing here is a real place. */
'use strict';
var http = require('http');
var fs = require('fs');
var os = require('os');
var path = require('path');
var net = require('net');
var cp = require('child_process');

var ROOT = path.join(__dirname, '..');
var BW = require('../build-watch.js');
var ok = 0, bad = 0;
function check(name, cond, got) {
  if (cond) { ok++; return; }
  bad++;
  console.log('FAILED: ' + name + (got === undefined ? '' : ' (got ' + JSON.stringify(got) + ')'));
}
function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

// --- build-watch.js ----------------------------------------------------------

function fakeStore(broken) {
  var m = {};
  return {
    getItem: function (k) { return Object.prototype.hasOwnProperty.call(m, k) ? m[k] : null; },
    setItem: function (k, v) { if (broken) throw new Error('quota'); m[k] = String(v); },
    m: m
  };
}

(function rules() {
  var st = fakeStore();
  var w = BW.watch(st);
  w.seen(undefined);
  w.seen(null);
  check('no build said (an old server) is nothing to compare', w.first() === null && !w.behind());
  w.seen('aaa111');
  check('the first build seen is the page\'s own', w.first() === 'aaa111' && !w.behind());
  check('...and a page on its own build never reloads', w.due(true) === false);
  w.seen('aaa111');
  check('the same build again (a restart with no new code) is not behind', !w.behind() && !w.note());
  w.seen('bbb222');
  check('a different build is behind, with the note', w.behind() === 'bbb222' && w.note() === BW.NEW_VERSION_SAID);
  check('...not loaded while the page is busy', w.due(false) === false);
  check('...nor written down as tried', st.getItem(BW.TRIED_KEY) === null);
  check('...loaded once it is idle', w.due(true) === true);
  check('...once: a second ask for the same build is no', w.due(true) === false);
  check('...and the note stays', w.note() === BW.NEW_VERSION_SAID);

  // The page after that reload: the same tab's storage, a fresh watch.
  var w2 = BW.watch(st);
  w2.seen('bbb222');
  check('the reloaded page takes the new build as its own', !w2.behind() && w2.due(true) === false);
  // A rollback (A again), then the update taken again (B): one load of A,
  // then the note, never a loop.
  w2.seen('aaa111');
  check('a rollback is a newer server too: one load of it', w2.due(true) === true);
  var w3 = BW.watch(st);
  w3.seen('aaa111');
  w3.seen('bbb222');
  check('...and B taken again is not loaded twice in one tab: the note instead',
        w3.due(true) === false && w3.note() === BW.NEW_VERSION_SAID);
  w3.seen('aaa111');
  check('the server back on the page\'s own build: not behind, no note', !w3.behind() && !w3.note());

  var bw = BW.watch(fakeStore(true));
  bw.seen('aaa111'); bw.seen('bbb222');
  check('storage that cannot be written: no reload (it could not be remembered), only the note',
        bw.due(true) === false && bw.note() === BW.NEW_VERSION_SAID);
  var nw = BW.watch(null);
  nw.seen('aaa111'); nw.seen('bbb222');
  check('no storage at all: no reload, only the note', nw.due(true) === false && !!nw.note());

  var many = fakeStore();
  for (var i = 0; i < BW.TRIED_MAX + 4; i++) {
    var wm = BW.watch(many);
    wm.seen('x'); wm.seen('id' + i);
    wm.due(true);
  }
  check('the tried list is kept short', JSON.parse(many.getItem(BW.TRIED_KEY)).length === BW.TRIED_MAX);
}());

// --- the server --------------------------------------------------------------

function freePort() {
  return new Promise(function (resolve) {
    var s = net.createServer();
    s.listen(0, '127.0.0.1', function () { var p = s.address().port; s.close(function () { resolve(p); }); });
  });
}

function getJson(base, p) {
  return new Promise(function (resolve) {
    http.get(base + p, function (res) {
      var b = '';
      res.on('data', function (c) { b += c; });
      res.on('end', function () { try { resolve({ status: res.statusCode, body: JSON.parse(b) }); } catch (e) { resolve({ status: res.statusCode, body: null }); } });
    }).on('error', function () { resolve({ status: 0, body: null }); });
  });
}

var WORK = fs.mkdtempSync(path.join(os.tmpdir(), 'buildstamp-'));
var JOURNAL = path.join(WORK, 'offers.jsonl');
fs.writeFileSync(JOURNAL, '');
var HANDOFF = process.env.UBERSCAN_HANDOFF_DIR || path.join(WORK, 'handoff');
fs.mkdirSync(HANDOFF, { recursive: true });

// The two stand-in scanners, as rpi/scan_pi.py's emit() puts a reading on the
// wire: a verdict already decided (the card), or a reading with none (the rig
// between offers). Invented figures and places.
var NO_CARD = path.join(WORK, 'nocard.py');
fs.writeFileSync(NO_CARD,
  'import json, time\n'
  + 'while True:\n'
  + '    print(json.dumps({"ready": False, "at": int(time.time() * 1000)}), flush=True)\n'
  + '    time.sleep(0.5)\n');
var CARD = path.join(WORK, 'card.py');
fs.writeFileSync(CARD,
  'import json, time\n'
  + 'r = {"ready": True, "locked": True, "whole": True, "state": "go", "perHour": 31.4,\n'
  + '     "pay": 14.25, "minutes": 22, "miles": 6.1, "perMile": 1.98, "target": 25,\n'
  + '     "app": "uber", "pickup": "Example Grill", "dropoff": "250 Example Road"}\n'
  + 'while True:\n'
  + '    r["at"] = int(time.time() * 1000)\n'
  + '    print(json.dumps(r), flush=True)\n'
  + '    time.sleep(0.5)\n');

var server = null;
async function start(port, scanner) {
  var env = Object.assign({}, process.env, {
    PORT: String(port), HTTPS_PORT: '0', JOURNAL: JOURNAL, LITE: '0',
    UBERSCAN_HANDOFF_DIR: HANDOFF
  });
  if (scanner) Object.assign(env, { SCANNER: '1', SCANNER_CMD: 'python3', SCANNER_ARGS: scanner });
  else env.SCANNER = '0';
  server = cp.spawn('node', [path.join(ROOT, 'server.js')], { env: env, stdio: 'ignore' });
  var base = 'http://127.0.0.1:' + port;
  for (var i = 0; i < 100; i++) {
    var r = await getJson(base, '/api/lite');
    if (r.status === 200) return base;
    await sleep(100);
  }
  throw new Error('the server never came up');
}
async function stop() {
  if (!server) return;
  var s = server;
  server = null;
  var gone = new Promise(function (r) { s.on('exit', r); });
  s.kill('SIGTERM');
  await Promise.race([gone, sleep(4000)]);
  try { s.kill('SIGKILL'); } catch (e) { /* gone */ }
}

// How long a tab is given to see a restart. 15 s passed alone and failed once
// in the full gate (2 Dec 2026, lite's "new version" note, the machine busy
// with other suites): the lite page's poll, a server boot and a page load all
// queue behind them. A wait that ends early costs nothing on a pass.
var WAIT_MS = 30000;

async function waitFor(fn, ms) {
  var until = Date.now() + ms;
  while (Date.now() < until) {
    if (await fn()) return true;
    await sleep(200);
  }
  return !!(await fn());
}

(async function main() {
  var port = await freePort();
  try {
    var base = await start(port, null);
    var head = null;
    try { head = cp.execFileSync('git', ['-C', ROOT, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim(); } catch (e) { head = null; }
    var st1 = (await getJson(base, '/api/status')).body || {};
    var st2 = (await getJson(base, '/api/status')).body || {};
    if (head) {
      check('/api/status carries the build: the checkout\'s commit, read without git',
            st1.build === head.slice(0, 12), [st1.build, head]);
    } else {
      check('/api/status carries a build (no git here: the files\' stamp)', /^f[0-9a-f]{11}$/.test(st1.build || ''), st1.build);
    }
    check('...the same on every answer from one process', st1.build === st2.build);
    var bwServed = await new Promise(function (resolve) {
      http.get(base + '/build-watch.js', function (res) { res.resume(); resolve(res.statusCode); })
        .on('error', function () { resolve(0); });
    });
    check('build-watch.js is served for both panels', bwServed === 200, bwServed);
    await stop();
    var stAgain = (await getJson(await start(port, null), '/api/status')).body || {};
    check('...and the same after a restart with no new code', stAgain.build === st1.build, stAgain.build);
    await stop();

    await browser(port);
  } finally {
    await stop();
    try { fs.rmSync(WORK, { recursive: true, force: true }); } catch (e) { /* left */ }
  }
  finish();
})().catch(function (e) { console.log('FAILED: ' + (e && e.stack || e)); bad++; stop().then(finish); });

// --- both panels, in a browser ----------------------------------------------

async function browser(port) {
  var pw = null;
  try { pw = require('playwright'); } catch (e) { pw = null; }
  if (!pw) { console.log('(the panel reload checks skipped: no playwright)'); return; }
  var b = null;
  try { b = await pw.chromium.launch(); } catch (e) { b = null; }
  if (!b) { console.log('(the panel reload checks skipped: no chromium)'); return; }

  var served = 'A';   // the build the next /api/status answers with
  var dropUntil = 0;  // /api/status refused until then: a server still booting
  var PAGES = { live: 'live.html', lite: 'lite/lite.html' };

  // One tab per page, each in a context of its own (its own sessionStorage),
  // counting its main-frame loads. No service worker: the worker's own
  // two-build rules are rpi/test_scanjs.py's and tests/sw.test.js's.
  async function tabs(base) {
    var out = {};
    for (var k of Object.keys(PAGES)) {
      var ctx = await b.newContext({ viewport: { width: 800, height: 480 }, serviceWorkers: 'block' });
      await ctx.route(/^https?:\/\/(?!127\.0\.0\.1)/, function (rt) { rt.abort(); });
      await ctx.route('**/api/status', async function (rt) {
        if (Date.now() < dropUntil) { await rt.abort().catch(function () {}); return; }
        try {
          var res = await rt.fetch();
          var j = await res.json();
          j.build = served;
          await rt.fulfill({ response: res, json: j });
        } catch (e) { await rt.abort().catch(function () {}); }
      });
      var p = await ctx.newPage();
      var t = { ctx: ctx, page: p, loads: 0 };
      p.on('framenavigated', (function (t) { return function (f) { if (f === t.page.mainFrame()) t.loads++; }; }(t)));
      await p.goto(base + '/' + PAGES[k], { waitUntil: 'domcontentloaded' });
      out[k] = t;
    }
    return out;
  }
  async function said(t, k) {
    return t.page.evaluate(function (k) {
      var n = document.getElementById(k === 'lite' ? 'status' : 'health');
      return n ? n.textContent : '';
    }, k).catch(function () { return ''; });
  }
  async function restart(scanner) {
    await stop();
    return start(port, scanner);
  }

  try {
    // 1. The rig between offers: one load per new build, and no loop.
    served = 'A';
    var base = await start(port, NO_CARD);
    var T = await tabs(base);
    await sleep(2500);
    for (var k of Object.keys(T)) check('[' + k + '] opened once', T[k].loads === 1, T[k].loads);
    served = 'B';
    await restart(NO_CARD);
    for (k of Object.keys(T)) {
      var t = T[k];
      check('[' + k + '] idle, a new build: the page loads itself again',
            await waitFor(function () { return t.loads === 2; }, WAIT_MS), t.loads);
    }
    await sleep(4000);
    for (k of Object.keys(T)) {
      check('[' + k + '] ...once, not in a loop', T[k].loads === 2, T[k].loads);
      check('[' + k + '] ...and the new page says nothing of a new version',
            (await said(T[k], k)).indexOf('new version') < 0, await said(T[k], k));
    }
    // The update rolled back (A), then taken again (B): one load of A, and
    // B, already tried in this tab, is the note instead of a third load.
    served = 'A';
    await restart(NO_CARD);
    for (k of Object.keys(T)) {
      t = T[k];
      check('[' + k + '] a rollback loads once too',
            await waitFor(function () { return t.loads === 3; }, WAIT_MS), t.loads);
    }
    // The reloaded pages read their own build before the next one is served:
    // a load counted at navigation and B served at once let a slow page's
    // first status answer B, so it began on B and had nothing to say (the
    // full gate, 3 Dec 2026, three times under load; never alone).
    for (k of Object.keys(T)) await T[k].page.waitForLoadState('load').catch(function () {});
    await sleep(4000);
    served = 'B';
    await restart(NO_CARD);
    for (k of Object.keys(T)) {
      t = T[k];
      check('[' + k + '] B taken again: the note "new version — reload"',
            await waitFor(async function () { return (await said(t, k)).indexOf(BW.NEW_VERSION_SAID) >= 0; }, WAIT_MS),
            await said(t, k));
    }
    await sleep(3000);
    for (k of Object.keys(T)) check('[' + k + '] ...and no load for a build this tab already tried', T[k].loads === 3, T[k].loads);
    for (k of Object.keys(T)) await T[k].ctx.close();

    // 2. A card up: the new build waits, said on the status row.
    served = 'A';
    base = await restart(CARD);
    T = await tabs(base);
    await sleep(2500);
    served = 'B';
    await restart(CARD);
    for (k of Object.keys(T)) {
      t = T[k];
      check('[' + k + '] a card up and a new build: the note, not a load',
            await waitFor(async function () { return (await said(t, k)).indexOf(BW.NEW_VERSION_SAID) >= 0; }, WAIT_MS),
            await said(t, k));
    }
    await sleep(3000);
    for (k of Object.keys(T)) check('[' + k + '] ...never under the card', T[k].loads === 1, T[k].loads);
    // The card gone: still not for BUILD_QUIET_MS after the last one read.
    await restart(NO_CARD);
    await sleep(5000);
    for (k of Object.keys(T)) check('[' + k + '] ...nor in the seconds after it went', T[k].loads === 1, T[k].loads);
    for (k of Object.keys(T)) await T[k].ctx.close();

    // 3. The status lost on the reconnect (a server still booting on a busy
    // machine, the full gate of 3 Dec 2026): asked again, so the new build
    // is still learned and taken once. Every status refused for the first
    // seconds after the stream can come back.
    served = 'A';
    base = await restart(NO_CARD);
    T = await tabs(base);
    await sleep(2500);
    served = 'C';
    await stop();
    dropUntil = Date.now() + 9000;
    await start(port, NO_CARD);
    for (k of Object.keys(T)) {
      t = T[k];
      check('[' + k + '] a status lost on the reconnect is asked again: the new build loads once',
            await waitFor(function () { return t.loads === 2; }, WAIT_MS + 9000), t.loads);
    }
    dropUntil = 0;
    for (k of Object.keys(T)) await T[k].ctx.close();
  } finally {
    await b.close();
  }
}

function finish() {
  console.log(bad ? '\n' + ok + ' passed, ' + bad + ' FAILED'
                  : '\nAll ' + ok + ' build stamp checks passed');
  process.exit(bad ? 1 : 0);
}
