#!/usr/bin/env node
/* Static file server for Uber Scan.
 *
 * This project is a website, not a Node program — the JavaScript in it runs in
 * a browser. Hosts that look for a Node entry point should land here, which is
 * why package.json points "main" and "start" at this file.
 *
 *   node server.js              # http://localhost:8080
 *   PORT=3000 node server.js
 *
 * No dependencies, so there is nothing to install first.
 */

'use strict';

var http = require('http');
var https = require('https');
var fs = require('fs');
var path = require('path');
var url = require('url');
var zlib = require('zlib');

var os = require('os');
var spawn = require('child_process').spawn;

// The one rule about which offers count towards a figure derived from more than
// one of them. Required rather than restated: advice.js:116 records that this
// test existed in two places once and the copies drifted, and journal.html:480
// records what that cost — a duplicate that never excluded hidden rows, masked
// for as long as nobody asked the server for them.
//
// advice.js is a UMD whose first branch is CommonJS, it touches no browser
// global at load time, and tests/advice.test.js has required it from Node since
// it was written. A relative require resolves against this file's directory,
// not the cwd, so it survives however the server is started.
var Advice = require('./advice.js');
// The NucBox's street index (see "the NucBox's street index" below). Plain
// CommonJS, no browser half: only this server and the suites read it.
var Streets = require('./streets.js');
// Map view's own rules for where a place is, so "door level" means one thing.
// A UMD like advice.js that touches no browser global at load. Used here for
// the GPS drop (see gpsArrival) and the server's own search for its end (see
// searchHeldEnd): searchPlan, hasDoor, discFor, discBox, pickInDisc and
// crowMiles, so a pin is held to exactly the door rule the page chooses by.
var MV = require('./map-view.js');
// The assembler: every decision about where the order in the car ends — an
// address the scanner read, a Trip Planner over one page or several, the
// planner's stops coming off the hold. A UMD like advice.js with no I/O; this
// file keeps the writing and the saying. See assemble.js.
var Assemble = require('./assemble.js');
// ...and its memory: the planner pages seen, the pending pool, what the hold
// was last told. Process memory, like the slot.
var assembly = Assemble.fresh();

var ROOT = __dirname;
var PORT = parseInt(process.env.PORT, 10) || 8080;
var HTTPS_PORT = parseInt(process.env.HTTPS_PORT, 10) || 8443;
var HOST = process.env.HOST || '0.0.0.0';
var SSL_DIR = path.join(ROOT, 'ssl');
// The lite edition (lite/lite.js, CLAUDE.md): the camera, the reader and one
// big card, with the NucBox, the reports and the uploads shut. One bit, read
// once here; asked by name at a few places only — the handler's first line,
// the NucBox's bases (NBX), the startup banner, /api/trends (the offers
// page's Trends tab, refused in lite's own words) and gzip (gzipFor and its
// two callers: none under lite) — so the full rig's code is the lite rig's
// code everywhere else, every money rule included.
var Lite = require('./lite/lite.js');
var LITE = Lite.on(ROOT, process.env);

var TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.webmanifest': 'application/manifest+json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.wasm': 'application/wasm',
  '.txt': 'text/plain; charset=utf-8',
  // Served as an opaque blob on purpose. This is the OCR language model, which
  // the reader inflates itself — labelling it Content-Encoding: gzip would have
  // the browser silently decompress it first and hand the reader garbage.
  '.gz': 'application/octet-stream'
};

/* Things that must never leave the machine, however they are asked for.
 *
 * This server sits on a LAN, on plain http, with no authentication — every
 * file under ROOT is one GET away from anyone on the same wifi. That is fine
 * for a page of HTML and catastrophic for `ssl/ca-key.pem`, which is the
 * private key of the certificate authority `tools/make-cert.sh` asks you to
 * install on your phone as a trust anchor. Anyone who fetches it can mint a
 * certificate your phone will believe, for any site.
 *
 * `rpi/` is denied because nothing there is meant for a browser: the live
 * frame has its own route, and config.json is the rig's calibration.
 */
var PRIVATE = /(^|\/)(ssl|rpi|node_modules|\.git)(\/|$)|(^|\/)\./i;
var SECRET_EXT = /\.(pem|key|crt|cer|p12|pfx|jks)$/i;

function isPrivate(pathname) {
  return PRIVATE.test(pathname) || SECRET_EXT.test(pathname);
}

/* ...and the other way round: only the kinds of file a website is made of.
 *
 * The rule above is a denylist, and a denylist has to be remembered every time
 * something new appears next to server.js. It was not. `rpi/` and `ssl/` are
 * refused by name, so the journal in `rpi/` is safe — and a copy of that same
 * journal anywhere else is not. Verified against the running server: a manual
 * `journal-backup.jsonl` in the root, a `backup/journal.jsonl`, and a
 * `logs/uberscan.log` were all served in full to anyone on the car's wifi,
 * pickup addresses included. Those are the exact files a person makes when they
 * are being careful with their data.
 *
 * So the question is turned around. Every file this site actually ships —
 * checked against sw.js's own precache list and everything under icons/ and
 * vendor/ — already has a type in TYPES, because TYPES is the list of what a
 * page is built from. Anything else is not part of the site and is not served,
 * whatever it is called and wherever it is put. A new directory of data
 * appearing next to the server is then safe by default rather than safe if
 * somebody remembers.
 */
/* ...and a snap's journal tail (`journal-tail.jsonl`, 4c40cbf) is typed here
 * and NOT in TYPES. 4c40cbf put '.jsonl' in TYPES so /api/snaps could name its
 * type, and TYPES is also isServable's allowlist: from then on a
 * `journal-backup.jsonl` in the root and a `backup/journal.jsonl` were served
 * in full again to anyone on the car's wifi — the very leak the paragraph
 * above closed (rpi/test_liveview.py caught it at the gate on 4b6e148). The
 * snap route and the snap bundle ask SNAP_TYPES; the static handler never
 * does. */
var SNAP_TYPES = Object.assign({ '.jsonl': 'application/x-ndjson; charset=utf-8' }, TYPES);

function isServable(pathname) {
  return Object.prototype.hasOwnProperty.call(
    TYPES, path.extname(pathname).toLowerCase());
}

/* ---------- the Pi scanner, as a child of this process ----------
 *
 * Started automatically wherever rpi/autopilot.py exists — that is, on any
 * checkout of this repository that has the rig's code in it. There is no
 * environment variable to set, since a process manager runs `npm start` with no
 * shell to set one in. SCANNER=0 turns it off.
 *
 * NOT gated on rpi/config.json, which is what this said. The autopilot
 * calibrates itself, so waiting for that file would mean waiting for a manual
 * step that no longer exists — see scannerEnabled(), which says so, and
 * calibrated(), which reads config.json for the status field and gates
 * nothing.
 *
 * Worth being exact about because of which way the error points. A driver on a
 * never-calibrated Pi reads this, concludes no camera process has been
 * spawned, and runs `python3 rpi/calibrate.py` or `rpi/preview.py` by hand —
 * against a camera this process is already holding. Both READMEs describe the
 * real behaviour; only this paragraph did not.
 */
var scanner = {
  proc: null,
  last: null,          // most recent read
  phase: null,         // check / aim / calibrated / scanning / error
  status: null,        // most recent non-read message, e.g. aiming progress
  started: null,
  restarts: 0,
  // A lifetime tally, deliberately not cleared when the replacement starts: it
  // is the only trace a wedge leaves. A camera that goes quiet twice a shift is
  // a hardware conversation, and zeroing the count at every restart would mean
  // /api/status always said none.
  wedged: 0,
  wedgedAt: null,      // when the last one happened, for the same reason
  // The scanner's sightings, counted by screen type: see countSighting. A
  // lifetime tally for the same reason as `wedged`.
  screens: {},
  // What went wrong with the scanner process, and nothing else. See `stderr`
  // beside it, and the 'close' handler, which is the one place a process's own
  // words become this.
  error: null,
  // The last few lines the scanner printed to stderr, kept as what they are.
  //
  // They used to be stored straight into `error`, every chunk of them, and a
  // running scanner prints things there that are not errors. The 📷 Snap of
  // 8 Oct 15:45 has `running: true` beside error "Error in boxClipToRectangle:
  // box outside rectangle Error in pixScanForForeground: invalid box", which is
  // leptonica, inside tesseract, narrating a crop it clipped — while the scanner
  // went on reading. The panel prints `error` as the reason when the scanner is
  // NOT running, so a crash with nothing to say for itself (a SIGKILL, a
  // segfault in the camera driver) would have been explained to the driver by
  // whatever the library had muttered last, possibly hours before.
  stderr: null,
  // Set up HERE and never again, which is the difference that matters: these
  // two are facts about the DRIVER'S CAR, not about the scanner process, so
  // startScanner() deliberately leaves them alone. See the note there.
  offer: null,         // the last offer read, so it can still be marked taken
  offerAt: null,
  // ...and when it was last READ, which offerAt is not: offerAt is when the
  // card came onto the slot and does not move while it is re-read. What a
  // customer's place popup is held to (popupArrived).
  offerSeenAt: null,
  // ...and offerAt for the cards on the slot before it, newest last, as
  // {id, at}: what a ✓ Took from a panel that has fallen behind dates its
  // order from (cardArrivedAt). As many as rpi/journal.py keeps ids for
  // (RECENT_CARDS, 8).
  offerAts: [],
  // The orders being carried, first-taken first: a LIST, capped at MAX_HELD.
  // Read through heldOrders() and holding(), never directly. See holding().
  held: [],
  // What the running scanner says it is pricing a mile at — its own word, off
  // the stream, not a file on this machine. A fact about the PROCESS, so
  // startScanner() clears it: the next one reads config.json afresh and says
  // again. See /api/settings.
  costPerMile: null,
  // ...and whether the journal may hold places ("keepPlaces"), as the
  // scanner says on its sighting and planner lines (`keep`); null until it
  // has said. An order's record leaves its places out on `false`
  // (orderKeepsPlaces). Kept across scanner restarts: a later line corrects it.
  keepPlaces: null
};

var listeners = [];    // open server-sent-event responses
// The orders in the car as the last beat said them (holdIds, space-joined), or
// null before the first: the beat carries `holding` when this changes.
var beatHeldSaid = null;

// How long a scanner has to stay up before its next exit counts as a fresh
// problem rather than another rung of the same one. Comfortably longer than the
// camera takes to open and fail, comfortably shorter than a shift.
var HEALTHY_RUN_MS = 60000;

// How long a *running* scanner may say nothing before it is treated as wedged.
//
// Everything below restarts a scanner that exits. Nothing restarted one that
// stayed alive and stopped working — and that is a real state: a CSI camera
// that stops delivering frames leaves capture_request() blocked forever, so the
// process is up, systemd is content, the loop never turns and the driver has a
// rig that looks fine and reads nothing for the rest of the shift.
//
// It became detectable when the scan loop started saying "still here" every
// four seconds whether or not it has read anything. Thirty seconds is seven of
// those beats, which is slack enough for a Pi under load and short enough that
// a wedge costs one offer rather than an evening.
//
// Armed only once that beat has been heard, so it can never fire during aiming
// or calibration: those phases are the autopilot's, they emit on their own
// schedule, and they already give up on a timeout of their own.
var SILENT_MS = Number(process.env.SCANNER_SILENT_MS) || 30000;
// Checked often enough that the deadline means roughly what it says — a fixed
// five-second tick would turn a short SILENT_MS into a much longer one, which
// matters for the test that wedges a scanner on purpose and for anyone who
// tightens the window on a rig that beats faster.
var SILENT_TICK_MS = Math.max(200, Math.min(5000, Math.round(SILENT_MS / 4)));
var silentTimer = null;

// The autopilot calibrates itself, so it runs whenever the Pi scanner code is
// present — waiting for a config file would mean waiting for a manual step that
// no longer exists.
function scannerEnabled() {
  if (process.env.SCANNER === '0') return false;
  try {
    fs.statSync(path.join(ROOT, 'rpi', 'autopilot.py'));
    return true;
  } catch (e) {
    return false;
  }
}

function calibrated() {
  try {
    fs.statSync(path.join(ROOT, 'rpi', 'config.json'));
    return true;
  } catch (e) {
    return false;
  }
}

function startScanner() {
  var cmd = process.env.SCANNER_CMD;
  var args = cmd ? [] : [path.join(ROOT, 'rpi', 'autopilot.py'), '--json'];
  var bin = cmd || 'python3';
  // SCANNER_ARGS is the whole command line under SCANNER_CMD (the tests use
  // it for a stand-in scanner) and extra flags for the autopilot otherwise —
  // --keep-scans, --no-track, --screen-fps — which had no route at all under
  // `npm start` or the service, though the README documents every one.
  var extra = process.env.SCANNER_ARGS
    ? process.env.SCANNER_ARGS.split(' ').filter(function (a) { return a; }) : [];
  if (cmd) args = extra;
  else args = args.concat(extra);
  if (process.env.SCANNER_SPEAK !== '0' && !cmd) args.push('--speak');

  scanner.proc = spawn(bin, args, { cwd: ROOT });
  scanner.started = Date.now();
  scanner.error = null;
  scanner.stderr = null;           // ...and what the last process printed
  scanner.heardAt = null;          // nothing from the scan loop yet
  scanner.costPerMile = null;      // ...and nothing about its settings either
  scanner.beat = null;             // ...nor a heartbeat. See /api/status.
  // What is NOT cleared here, and why.
  //
  // `started`, `error`, `stderr` and `heardAt` are facts about the PROCESS, and
  // a new process makes them false. The order in the car is not one of those.
  // It is a fact about the driver's car, established by their own press of
  // "Took", and a camera that crashed says nothing about whether there is food
  // on the back seat.
  //
  // Clearing it meant a wedge mid-delivery — the watchdog kills a scanner
  // blocked in the camera driver roughly every minute it stays blocked — threw
  // the order away: the stack line went silent for the rest of that delivery,
  // and Drop and the destination scan vanished off the panel with a job still
  // in the car. That is the one time the pairing advice is worth anything.
  //
  // Both of these already end on their own terms: holding() expires an order on
  // the card's stated time, and the offer on record is served with an age the
  // panel judges for itself. Neither needs a process restart to end it, and a
  // restart is the wrong reason. They are set up once, where the object is
  // built, and this function does not mention them.
  console.log('scanner: started ' + bin + ' ' + args.join(' '));

  // Without this, a missing python3 or a bad SCANNER_CMD emits an 'error' with
  // nothing listening, which in Node is an uncaught exception — so the failure
  // to start the scanner takes down the web server that was reporting on it.
  // The site is meant to keep working when the camera side does not.
  scanner.proc.on('error', function (err) {
    scanner.error = 'could not start ' + bin + ': ' + err.message;
    console.error('scanner: ' + scanner.error);
  });

  // What this process last printed to stderr with nothing on stdout since —
  // set by the stderr handler below, emptied by any stdout at all, and read
  // only when it exits. Per process, so a new one starts with none.
  var lastWords = '';

  // 'close', not 'exit'. A process that starts and then dies emits both, but a
  // process that never starts at all — python3 missing, SCANNER_CMD wrong or
  // not executable, EMFILE — emits 'error' and then 'close' and *never* 'exit'.
  // Hanging the retry off 'exit' meant that case scheduled nothing, ever:
  // scanner.proc stayed set so /api/status kept answering running:true, the
  // live page kept its green dot and WAITING FOR AN OFFER, and every offer of
  // the shift was missed with nothing on screen admitting it. The comment above
  // names this exact failure and only half of it was handled.
  scanner.proc.on('close', function (code, signal) {
    console.error('scanner: exited (' + (signal || code) + ')');
    // The reason it is not running, which is now true: it exited. Not over
    // an `error` already set for this process — "could not start" before
    // this, or the watchdog's account of a kill it made — since both are
    // better accounts of this same exit than an exit code.
    //
    // With its last words, and only its last words: stderr this process
    // printed and said nothing on stdout after. A traceback is the last thing
    // a Python crash prints, so it qualifies. A library warning the scan loop
    // carried on reading through has a heartbeat behind it — one every four
    // seconds at most (ALIVE_EVERY in rpi/scan_pi.py) — so it does not, and
    // a SIGKILL or a segfault that said nothing says "exited (SIGKILL)"
    // rather than borrowing the last thing anything muttered. It is still in
    // `stderr`, for whoever opens the status link. The one case this cannot
    // tell apart is a warning in the last four seconds before a death that
    // printed nothing, which then rides along behind an exit it did not cause
    // — and even then the line opens with the exit, which is true.
    if (!scanner.error) {
      scanner.error = 'exited (' + (signal || code) + ')'
                    + (lastWords ? ': ' + lastWords : '');
    }
    var ranFor = Date.now() - scanner.started;
    scanner.proc = null;
    if (shuttingDown) return;
    // Back off so a camera that is missing or busy does not spin the CPU.
    //
    // The count is of *consecutive* failures, which is what a backoff is for,
    // and it used to be a lifetime tally. A rig that had scanned all day and hit
    // four unrelated hiccups was thereafter 48 seconds from restarting after any
    // of them — 48 seconds of a shift with the camera off, because of things
    // that had gone right hours earlier. A child that stayed up long enough to
    // be doing its job did not fail to start, so the ladder resets.
    if (ranFor > HEALTHY_RUN_MS) scanner.restarts = 0;
    scanner.lifetimeRestarts = (scanner.lifetimeRestarts || 0) + 1;
    var delay = Math.min(60000, 3000 * Math.pow(2, Math.min(scanner.restarts, 4)));
    scanner.restarts++;
    console.error('scanner: retrying in ' + Math.round(delay / 1000) + 's');
    setTimeout(startScanner, delay);
  });

  // ...and the pipes are not guaranteed to exist. When the process runs out of
  // file descriptors there are none left to build them from, so spawn returns a
  // child whose `stdout` and `stderr` are undefined, and reading `.on` off that
  // throws a TypeError right here — synchronously, inside the caller, taking
  // down the web server that was about to report the problem.
  //
  // That is not a hypothetical pairing. Until the fix a few hundred lines below
  // this, every download a phone abandoned leaked a descriptor, so a rig that
  // had been up long enough arrived at exactly this state and then died on its
  // next scanner restart. The 'close' handler ABOVE already knows what to do
  // about EMFILE — it names it — and it only ever needed the chance to run.
  //
  // Above, and that word is the whole point. It used to be below, and this
  // early return came first — so the one path that says "retrying" attached no
  // retry. `scanner.proc` stayed set, /api/status kept answering running:true,
  // the panel kept its green dot, and the rig read nothing for the rest of the
  // shift with the log line "Retrying." on screen and nothing retrying. This
  // comment described a fix the code returned past.
  if (!scanner.proc.stdout || !scanner.proc.stderr) {
    scanner.error = 'could not attach to ' + bin + ': no pipes (out of file '
                  + 'descriptors?). Retrying.';
    console.error('scanner: ' + scanner.error);
    return;
  }

  var buffered = '';
  scanner.proc.stdout.on('data', function (chunk) {
    // Anything at all: a reading, a heartbeat, a log line. The process was
    // still going after whatever it last put on stderr.
    lastWords = '';
    buffered += chunk.toString();
    var lines = buffered.split('\n');
    buffered = lines.pop();          // keep the partial line for next time
    lines.forEach(scannerLine);
  });

  // Kept, and not called an error. See `stderr` where `scanner` is built: a
  // running scanner's stderr is mostly libraries talking, and the one time it
  // explains anything is when it is the last thing said before an exit, which
  // the 'close' handler above is the one place that knows.
  scanner.proc.stderr.on('data', function (c) {
    var text = c.toString().trim();
    if (!text) return;
    console.error('scanner: ' + text);
    scanner.stderr = text.split('\n').slice(-3).join(' ');
    lastWords = scanner.stderr;
  });

}

/* One line off the scanner's stdout: a log line, or a message to act on.
 *
 * Out of startScanner, whose closure is the PROCESS — its pipes, its last
 * words, its restart ladder — and nothing below reads any of that: a line
 * means the same from whichever process said it, and what it changes is
 * `scanner`, the orders in the car and the panels, all of them this file's.
 * The data handler still splits the stream into lines; each comes here. */
function scannerLine(line) {
  line = line.trim();
  if (!line) return;
  var read;
  try {
    read = JSON.parse(line);
  } catch (e) {
    console.log('scanner: ' + line);   // not JSON, so it is a log line
    return;
  }
  if (!read || typeof read !== 'object') {
    console.log('scanner: ' + line);   // JSON, but no message: a log line too
    return;
  }
  // ...and a message this process then fails on is ITS fault, said as one
  // with the stack that names where. One try round both used to log a
  // throw anywhere below as `scanner: <the line>`, the shape of a
  // library's chatter on the scanner's stdout: a planner line whose stops
  // held a null was printed as if the scanner had said it, with nothing
  // pointing at this file.
  try {
    read.at = Date.now();
    // Every address this line reports, searched on the NucBox while an
    // order is held, a few a minute at most (warmEarly).
    warmEarly(read, read.at);
    // A sighting (rpi/scan_pi.py, emit_sighting): what a whole-screen or
    // planner read saw, typed by its screen. Counted by that type for
    // /api/status, and — Stage 3 — handed to the assembler, which is now
    // where a Trip Planner's one dropoff comes from: off one page as the
    // scanner used to decide it, or off several pages stitched. What it
    // offers goes through the one dropoff path below (dropoffArrived),
    // exactly as a dropoff line from the scanner does, and is said to the
    // panel as one. The sighting itself is still not broadcast and writes
    // no row: its stops are names and front doors, and the stream is
    // somewhere they have not been before. See countSighting.
    if (read.sighting) {
      countSighting(read.sighting);
      // ...and whether the record may hold places, the scanner's word for
      // keepPlaces (an order's record follows it: orderKeepsPlaces).
      if (typeof read.sighting.keep === 'boolean') scanner.keepPlaces = read.sighting.keep;
      var sightedNow = Date.now();
      // The orders in the car, as the assembler takes them: one is the
      // order (Stage 3, unchanged), two only while carrying two is on.
      var assembled = Assemble.sighting(assembly, assemblerHeld(sightedNow),
                                        read.sighting, sightedNow);
      assembled.candidates.forEach(function (c) {
        var said = { dropoff: c, at: Date.now() };
        dropoffArrived(said);
        if (said.dropoff) broadcast(said);
      });
      // ...and what waited for a cue asked again: this sighting may be it.
      retryPool();
      // ...and, with two Tooks, the time a planner read gave each door,
      // which may now say whose one is (dueFiled).
      if (read.sighting.screen === 'uber.planner') {
        dueFiled(typeof read.sighting.at === 'number' ? read.sighting.at : sightedNow,
                 read.sighting.app || 'uber', Date.now());
      }
      return;
    }
    // DoorDash's place popup (rpi/scan_pi.py, emit_popup): an address the
    // driver tapped a stop on the card being screened to show. Filed onto
    // that card or nowhere, by the assembler; never onto the order in the
    // car. See popupArrived.
    if (read.popup) {
      popupArrived(read.popup, Date.now());
      return;
    }
    // DoorDash's pickup screen (rpi/scan_pi.py, emit_pickup_seen): the
    // store's door, onto the one DoorDash order in the car as its pickup,
    // or nowhere. See pickupSeenArrived.
    if (read.pickupSeen) {
      pickupSeenArrived(read.pickupSeen, Date.now());
      return;
    }
    // The delivery app's own screen from after a delivery (rpi/scan_pi.py,
    // emit_delivered): a put-down, or the Drop chooser, for an order of
    // that app in the car. See deliveredArrived.
    if (read.delivered) {
      deliveredArrived(read.delivered, Date.now());
      return;
    }
    if (read.phase) {
      scanner.phase = read.phase;
      scanner.status = read;
      if (read.message) console.log('scanner[' + read.phase + ']: ' + read.message);
    }
    // Setup messages carry no rate, so they must not overwrite the last read.
    if (read.ready !== undefined) scanner.last = read;
    // The cost per mile the scan loop is using, said when it starts and
    // whenever the driver changes it. See /api/settings.
    if (read.settings && typeof read.settings.costPerMile === 'number') {
      scanner.costPerMile = read.settings.costPerMile;
    }
    // Which offer is on the record, so the driving screen can offer to mark
    // it as taken. Held here as well as pushed, because a tab opened after
    // the card has gone — which is the normal case, the driver accepts on
    // the phone and the card disappears — would otherwise have nothing to
    // mark. Cleared by nothing: the last offer stays markable until the
    // next one replaces it.
    if (read.offer && typeof read.offer.id === 'string') {
      // The same card read again — a fuller reading of it, or the scanner
      // resuming it after a restart — replaces what is on record and
      // keeps the mark; a different card starts afresh, and is the one
      // moment the pairing below is written. Before this every restart
      // mid-card wrote a second pair row for the same id.
      var sameCard = scanner.offer && scanner.offer.id === read.offer.id;
      if (sameCard && scanner.offer.accepted !== undefined) {
        read.offer.accepted = scanner.offer.accepted;
      }
      // ...and the destination read off the PHONE, for the same reason.
      //
      // A later reading is a better reading of the CARD. It says nothing
      // about what the phone answered when the driver asked it, and this
      // assignment replaces the slot object wholesale — so without this the
      // press was thrown away by the next reading of the card it belonged
      // to, which arrives within seconds because every card here is read
      // repeatedly as the reading improves.
      //
      // What made that a wrong ADDRESS rather than a lost one: the guard
      // below is `wasAsked || !scanner.offer.dropoff`, and wiping the field
      // re-opens it. The next unprompted sighting — a navigation screen
      // left up, the previous job's — was then accepted over the press and
      // appended as a second mark. Reproduced end to end: pressed for
      // "123 Oak St", the card read again, and the panel and the journal
      // both ended up saying "999 Wrong Way Dr".
      if (sameCard && scanner.offer.dropoffScanned && scanner.offer.dropoff) {
        read.offer.dropoff = scanner.offer.dropoff;
        read.offer.dropoffScanned = true;
        // ...and whether it was pressed for, which the hold made from this
        // card at ✓ Took takes as its provenance (Assemble.cardFields).
        read.offer.dropoffFrom = scanner.offer.dropoffFrom;
      }
      // ...and the store's door a place popup gave it, for the same
      // reason: the next reading of the card is seconds away and knows
      // nothing of the tap.
      if (sameCard && scanner.offer.pickupAddr) {
        read.offer.pickupAddr = scanner.offer.pickupAddr;
      }
      // ...and whether this is the order already in the car, back on the
      // phone (heldOwnCard). Decided once, on arrival, and carried across
      // re-reads like the mark: the panel shows it as the order taken, and
      // no pairing row is written for it below.
      //
      // Under its OWN id as well as under a new one. The scanner now keeps
      // a card's id when the driver pages away and back (rpi/journal.py,
      // RECENT_CARDS), so the held card returns after another card under
      // the held order's id — which is that order by the journal's own
      // word, however long after the Took. This tested `!==` for as long
      // as a held id could only reappear as the same slot (sameCard), and
      // with `!==` that return was paired with itself.
      //
      // ANY order in the car, first-taken first: with two held, the second
      // one's card back on the phone is that order too.
      var carriedNow = heldOrders(Date.now()).filter(function (h) {
        return read.offer.id === h.id || heldOwnCard(h, read.offer, Date.now(), false);
      })[0] || null;
      if (sameCard && scanner.offer.heldCard) {
        read.offer.heldCard = scanner.offer.heldCard;
      } else if (!sameCard && carriedNow) {
        read.offer.heldCard = holdIdOf(carriedNow);
      }
      // ...and where the orders in the car end (offerAfter): Map view's
      // preview searches this card's places from those ends too, through
      // MV.discFor on the offer line, as searchCardEarly does here. Read
      // afresh at every reading, so a held end pinned since the last one
      // is a circle now. Absent with nothing held, so every other offer
      // line is the shape it was; never on a hold (cardOf's fields).
      var offerEnds = offerAfter(read.offer, Date.now());
      if (offerEnds.length) read.offer.after = offerEnds; else delete read.offer.after;
      // ...and DoorDash's map label for a card that printed only "Customer
      // dropoff" (dropoffGuessOf; the owner, 27 Oct), kept as the offer's
      // `dropoffGuess` and carried across re-reads like the tap above.
      // Never `dropoff`: nothing here or in the hold reads it.
      read.offer.dropoffGuess = dropoffGuessOf(read.offer)
        || (sameCard && !read.offer.dropoff ? scanner.offer.dropoffGuess || null : null);
      delete read.offer.mapLabel;
      delete read.offer.mapLabels;
      // ...and how many times the scanner has read this card on the slot,
      // carried across re-reads like the rest: an order's record says it
      // (offeredOf), a card read once and taken being weaker evidence of
      // what it printed than one read a dozen times alike.
      read.offer.reads = (sameCard && typeof scanner.offer.reads === 'number'
        ? scanner.offer.reads : 0) + 1;
      scanner.offer = read.offer;
      if (!sameCard) {
        scanner.offerAt = Date.now();
        scanner.offerAts = scanner.offerAts.filter(function (c) {
          return c.id !== read.offer.id;
        }).concat([{ id: read.offer.id, at: scanner.offerAt }]).slice(-OFFER_ATS_MAX);
      }
      // ...and its reading, for the offers page's ✓ (offersTickHolds).
      keepOfferCard(scanner.offer, scanner.offerAt);
      // ...and its pickup and dropoff searched on the NucBox now, so a
      // ✓ Took finds them answered (searchCardEarly).
      searchCardEarly(scanner.offer, Date.now());
      scanner.offerSeenAt = Date.now();
      // ...and the Trip Planner the order in the car keeps is NOT forgotten
      // here any more (the owner, 30 Oct: "after getting 3 correct drop
      // off locations the rig dropped it on the map after some time").
      // Offers come up all through a batch, and each one took the held
      // planner off the order: on 26, 28 and 29 Oct 15 of the 21 trips
      // that had a planner lost it this way mid-trip, and no later read
      // put it back — a reload, a restart or the next planner page then
      // had no D1/D2, no planner pickup and no customer names. It goes now
      // when a Took starts a different trip (placeTook) and with the
      // trip itself (setHeld). See forgetPlanner.
      // ...and if there is an order in the car, WRITE THE PAIRING DOWN.
      //
      // Without this a shift produces no evidence about the one feature it
      // was driven to test. The offer rows record what each card said and
      // whether the driver marked it taken; the advice that was on the
      // panel when they decided — the range, the state, whether the two
      // jobs were called near or elsewhere — was computed in this process's
      // memory, shown once, and lost. Afterwards there is no way to ask the
      // only question that matters: when it said take both, was it right?
      //
      // Once per offer, here, because this is the moment an offer goes on
      // the record and it happens exactly once. Doing it in withStack()
      // would write five rows a second for as long as the card is on the
      // phone.
      //
      // Its own row with a `kind`, like a mark or a rule, so every reader
      // that walks this file already knows to skip it — including the
      // scanner's own resume(), which must never mistake an annotation for
      // the last offer.
      //
      // Not for the held order's own card come back, under its own id or
      // a new one: that is one order measured against itself (above).
      if (!sameCard && !scanner.offer.heldCard) {
        recordPairing(scanner.offer, Date.now(), scanner.last);
      }
    }
    // The destination, read off the screen that comes AFTER the accept:
    // see dropoffArrived, which is this branch moved out so an address the
    // assembler made off a planner's sighting takes the same road.
    dropoffArrived(read);
    // ...and, with two orders in the car, what waited for a cue asked
    // again: an address just filed may be the one that eliminates.
    retryPool();
    // Uber's Trip Planner, read off the whole screen because ⌖ was
    // pressed: every stop of the trip in order. See emit_planner.
    //
    // To the panel on the stream — the broadcast below sends it whole, as
    // it sends a dropoff line — and onto the order in the car, so a panel
    // reloaded mid-delivery shows the stops it showed before. Kept there
    // for exactly as long as the panel keeps them, which is not as long as
    // the order: see forgetPlanner. With nothing held there is nothing to
    // attach them to, and like an address read with nothing held they are
    // shown and not kept. Through holding(), for the reason the dropoff
    // branch gives. The stops and the scanner's reason for filing none of
    // them as the order's end travel together, so a reloaded panel says
    // the same thing about the button as the live one did.
    //
    // NOT a destination. The one dropoff of a planner is the assembler's
    // to give, off the `sighting` the scanner sends just before this line
    // for the same read (the two carry the read's `at`), and it is filed by
    // dropoffArrived like every other; nothing here reads an address out
    // of the stops, so there is one rule for where an order ends. The
    // reason none was filed is the assembler's too, and goes onto the line
    // here so the panel says it: a scanner from before the assembler said
    // its own on the line, and that is believed as it was.
    //
    // Into the journal only when the scanner says the record may hold
    // them — `keep`, which is `"keepPlaces"` and --no-journal: the stops
    // are customers' names and front doors.
    if (read.planner && Array.isArray(read.planner.stops)) {
      var plannedAt = Date.now();
      if (typeof read.planner.keep === 'boolean') scanner.keepPlaces = read.planner.keep;
      if (!('unfiled' in read.planner)) {
        var verdict = Assemble.verdictFor(assembly, read.planner.at);
        read.planner.unfiled = verdict === undefined ? null : verdict;
      }
      var heldNow = holding(plannedAt);
      // With two orders in the car, a pickup whose name is ONE of their
      // cards' pickups (Assemble.sameStore) is marked with that order's
      // id, `of`, which Map view numbers its pin by (P1, P2). One that
      // fits both, or neither, is no order's and stays a plain P.
      // The page this read was, off its sighting (same `at`): its app
      // for ownPickups, and whether it shows the top of the list.
      var plannerPage = Assemble.pageOf(assembly, read.planner.at);
      ownPickups(read.planner.stops, plannedAt, plannerPage, read.planner.at);
      if (heldNow) {
        var heldWas = JSON.stringify(scanner.held);
        // MERGED with the pages this hold already keeps, not in place of
        // them (Assemble.mergePlanner; the owner's snap of 24 Oct, 03:03:
        // page 1 read the pickup's door, the scrolled pages after it did
        // not, and each replaced the last, so the restaurant was gone
        // from the hold — and from its pickup search and Map view's run —
        // before anything asked for it). The reason none was filed is
        // this read's. `held` on the line is the merged list, for the
        // panel's heldPlan, so the live page and a reload show the same
        // stops; the line's own `stops` stay the page as read, which is
        // what the journal row and plannerVisits are given.
        //
        // ...and a read that answers a ⌖ press (`asked`) is merged too
        // (the owner, 24 Oct: "Would there be a way to have the scan
        // button also merge?"). It used to be kept as read, because the
        // press forgot the planner first, so a press on page 2 lost the
        // pickup page 1 had read. The press no longer forgets (see
        // /api/dropoff), and its read merges with PRESS PRECEDENCE: for a
        // stop both show, its fields win wherever it read them, its
        // address block included (mergePlanner's `pressed`).
        var passedWas = heldWasPassed(heldNow);
        heldNow.planner = {
          stops: Assemble.mergePlanner(heldNow.planner && heldNow.planner.stops,
                                       read.planner.stops, plannerPage,
                                       read.planner.asked === true),
          unfiled: read.planner.unfiled || null };
        // ...and the doors already behind the car (planPassed) kept with
        // the list they are about: a read does not un-deliver a door.
        if (passedWas) heldNow.planner.passed = passedWas;
        read.planner.held = heldNow.planner.stops;
        // ...and a pickup it lists no longer marked visited, by the
        // planner's word (plannerVisits) — only off a read that shows
        // the list from its top. It writes the orders when this changed
        // them (`heldWas`).
        plannerVisits(heldNow, read.planner.stops, plannedAt,
                      !!(plannerPage && plannerPage.top === true), heldWas);
        // ...and its pickups searched for on the NucBox, for the
        // restaurant guard (searchHeldPickup); a no-op for one already
        // asked about on this hold.
        armHeldPickups(heldNow);
        // ...and, with two orders in the car, the list it keeps asked for
        // an end the screen has not filed, by each card's street alone
        // (heldPlanEnds; the owner's snap of 31 Oct, 21:46).
        heldPlanFiled(heldNow, read.planner, plannerPage, plannedAt);
      }
      if (read.planner.keep === true) recordPlanner(read.planner, plannedAt);
    }
    // The scan loop's own voice — a reading or a heartbeat — as opposed to
    // the autopilot's progress messages. Only this arms the watchdog, and
    // only this feeds it.
    // `reading` counts too: it is sent from inside the loop the moment a
    // read is handed over, so it proves the loop is turning exactly as a
    // heartbeat does — and on a busy screen it is the message that arrives.
    if (read.ready !== undefined || read.alive || read.reading) {
      scanner.heardAt = Date.now();
    }
    // The heartbeat itself, kept for /api/status. It goes to the panel
    // the way it always has — broadcast whole, below, which is how
    // tooBright and notSaving reach it and now the GPS and the Pi's
    // temperature and throttling too — and this is only the copy the raw
    // status link beside the connection dot can show afterwards. The page
    // does not seed itself from it: like tooBright, it waits for the next
    // beat, which is ALIVE_EVERY (four seconds) away at most.
    if (read.alive) {
      scanner.beat = read;
      // ...and the held pickups: one the car has stopped at and left is
      // visited, and off the run (visitPickups). Before the door, so the
      // state the beat carries below has it.
      visitPickups(read, Date.now());
      // ...and the GPS drop's one input: whether this beat's fix puts the
      // car at the held order's door, or takes it away (gpsArrival). The
      // answer rides the beat to the panel, which says "at dropoff".
      read.atDropoff = gpsArrival(read, Date.now());
      // ...and the orders Drop let go of, finished quietly from the same
      // fix (finishStep): nothing on the beat is changed by it.
      finishStep(read, Date.now());
      // ...and each order's record counts the fix, or the silence, or a
      // step of the clock (orderBeat): a few additions, nothing written.
      orderBeat(read, Date.now());
      // ...and the car's stops, for the store waits of pickups the GPS
      // never visited (stopWatchStep): kept in memory, nothing written.
      stopWatchStep(read, Date.now());
      // ...and kept, thinned, for a 📷 Snap's gps.json and health.json.
      snapBeatKeep(read, Date.now());
      // ...and the NucBox services not answering, by name (nbxDown).
      read.nucboxDown = nbxDown();
      // ...and the whole NucBox out of reach for a minute or more, with
      // since when and why (nbxOffOut; the owner's 9 Nov shift): the
      // panel's red line on the status row, null while it answers.
      read.nucboxOff = nbxOffOut(Date.now());
      // ...and the rest of the GPS drop's state, on the same beat. Between
      // offers no reading arrives to carry heldForPanel, and that is when
      // the panel's in-car line is the card's whole message: a pin armed
      // or refused while the driver drives would otherwise reach the glass
      // at the next offer. Null with nothing held. See heldEndState.
      var heldBeat = holding(Date.now());
      read.heldEnd = heldBeat ? heldEndState(heldBeat) : null;
      // ...and every order's, with carrying two on (ordersForPanel).
      if (heldBeat && carryingTwo(Date.now())) read.orders = ordersForPanel(Date.now());
      // ...and the hold itself, heldForPanel's shape as a reading carries
      // it, on the first beat after what is held changed. An order put
      // down on its own clock (heldOrders, holdEnds) was said to no
      // panel: no press made it, and no reading comes between offers to
      // carry `holding` — so Drop and the in-car line stayed up over an
      // empty car until the next card. Only on a change, so a beat is
      // the size it was.
      var heldNowSig = heldOrders(Date.now()).map(holdIdOf).join(' ');
      if (heldNowSig !== beatHeldSaid) {
        beatHeldSaid = heldNowSig;
        read.holding = heldForPanel(heldBeat);
      }
    }
    broadcast(read);
  } catch (e) {
    console.error('server: a scanner line could not be handled: '
                  + (e && e.stack ? e.stack : String(e)));
  }
}

/* Kill a scanner that is running and has stopped saying anything.
 *
 * A kill rather than anything cleverer: there is nothing to negotiate with a
 * process blocked inside a camera driver, and everything needed to bring it
 * back already exists — the 'close' handler above restarts it with the same
 * backoff it uses for a crash, so a camera that is genuinely gone produces a
 * retry every minute rather than a spin.
 *
 * SIGKILL, not SIGTERM. The scan loop handles SIGTERM by unwinding cleanly,
 * which is right when it is able to run; a wedged one cannot, and a signal it
 * never processes would leave this timer firing forever against a process that
 * has already been asked nicely. This is the case where the polite path has
 * been ruled out by the diagnosis.
 */
function watchForSilence() {
  if (shuttingDown || !scanner.proc) return;
  // Never armed before the scan loop has spoken once: aiming and calibration
  // are the autopilot's phases, they keep their own schedule, and they have
  // their own give-up timeout.
  if (!scanner.heardAt) return;
  var quiet = Date.now() - scanner.heardAt;
  if (quiet <= SILENT_MS) return;
  scanner.wedged = (scanner.wedged || 0) + 1;
  scanner.wedgedAt = Date.now();
  scanner.error = 'the scanner stopped reporting for ' + Math.round(quiet / 1000)
                + 's while still running — restarting it';
  console.error('scanner: ' + scanner.error);
  // Cleared first, so a kill that takes a moment to land cannot make this fire
  // again on the next tick against the same process.
  scanner.heardAt = null;
  try {
    scanner.proc.kill('SIGKILL');
  } catch (e) {
    console.error('scanner: could not kill the wedged process: ' + e.message);
  }
}

/* The files this side leaves requests in for the camera side: somebody is
 * watching and which view they want, read this box, read the destination, a
 * cost per mile, what the reader last read.
 * Files, because the scanner is sometimes a child of this process and
 * sometimes a systemd unit that has never heard of it.
 *
 * In RAM where there is any. All of them exist for seconds, none should survive
 * a reboot, and `.viewing` is now rewritten about once a second for as long as
 * a browser is fetching frames — which is a second's worth of card wear for
 * something that is stale a second later. The live frame moved to /dev/shm for
 * exactly this reason and these were left behind.
 *
 * This is `_dir()` in rpi/handoff.py, written again rather than shared,
 * because one side is JavaScript and the other is Python. It has to be a rule
 * both sides evaluate to the same answer rather than a list of candidates:
 * FRAME_CANDIDATES below can take whichever file is freshest and be right
 * either way, because a frame is written by one side and read by the other. A
 * request written where the reader is not looking is not a stale picture, it
 * is a button that does nothing. They agree because they run as the same user
 * — the systemd unit's User= is the account that installed it, and otherwise
 * the scanner is this process's own child. rpi/test_handoff.py holds the two
 * implementations to the same answer.
 *
 * The readers look in the old place too, so a scanner that has not been
 * restarted since the last `git pull` still hears these.
 */
function handoffDir() {
  // One machine, more than one rig. The three filenames are fixed and the
  // directory is shared with everything else on the box, so two copies of this
  // project running at once — a second rig, a development checkout beside the
  // live one, a test suite while the scanner is up — write to and consume each
  // other's requests. A crop drawn on one screen moves the other one's camera.
  // Set UBERSCAN_HANDOFF_DIR and both sides use it. Honoured only when it names
  // a directory this process can write to, so a stale value in a profile cannot
  // quietly disconnect the two halves of the rig. Mirrors _dir() in handoff.py.
  var asked = process.env.UBERSCAN_HANDOFF_DIR;
  if (asked) {
    try {
      fs.accessSync(asked, fs.constants.W_OK);
      if (fs.statSync(asked).isDirectory()) return asked;
    } catch (e) { /* not a directory, or not ours to write in */ }
  }
  try {
    fs.accessSync('/dev/shm', fs.constants.W_OK);
    if (fs.statSync('/dev/shm').isDirectory()) return '/dev/shm';
  } catch (e) { /* no shm, or not ours to write in */ }
  return path.join(ROOT, 'rpi');
}

function handoffPath(base) {
  var dir = handoffDir();
  // Invisible-by-dot is right in a checkout and useless anywhere else, which is
  // where you look to find out what is holding memory. Named so it is obvious
  // whose it is and safe to delete. Mirrors _name() in handoff.py, which asks
  // the same question the same way round: dotted only in the checkout itself.
  return path.join(dir, dir === path.join(ROOT, 'rpi')
    ? base : 'uberscan-' + base.replace(/^\./, ''));
}

var WATCH_PATH = handoffPath('.viewing');
var DROPOFF_PATH = handoffPath('.dropoff');
var CROP_PATH = handoffPath('.cropbox.json');
var SETTINGS_PATH = handoffPath('.settings.json');
var SNAP_ASK_PATH = handoffPath('.snap.json');
var HOLDING_ASK_PATH = handoffPath('.holding.json');
/* One counter for every temporary this process publishes through a rename, so
 * no two of them can pick the same name. It was `cropSeq` and served the one
 * endpoint that had the rule applied; three other sites wrote a fixed
 * `<name>.part` and `rpi/test_lint.py` states the rule those three broke. */
var partSeq = 0;

function partName(base) {
  return base + '.' + process.pid + '.' + (partSeq++) + '.part';
}
var lastTouch = 0;
var lastView = '';

/* Which picture the browser is asking for, carried in the file that already
 * says somebody is asking. Two views: `scene` is the wide shot with the
 * corners drawn on, for aiming the camera; `screen` is the phone's own screen
 * flattened and filling the frame, for reading the phone through the rig's
 * display. See SCREEN_HEIGHT in rpi/scan_pi.py for why it has to be a
 * different picture rather than a bigger one.
 *
 * In the file rather than in a new endpoint because the two facts expire
 * together. A mode set by its own request would outlive the browser that set
 * it — close the tab in phone view and the scanner keeps paying for phone
 * frames nobody is looking at, until something else happens to correct it.
 * Written by the request for a frame, so it lasts exactly as long as someone
 * is fetching frames, and an unknown or missing value is the scene.
 */
function touchWatchFile(view) {
  var want = view === 'screen' ? 'screen' : 'scene';
  var now = Date.now();
  // The mtime only needs to be recent — but a *change* of view has to go
  // through at once, or switching costs the driver up to a second of looking
  // at the wrong picture and wondering whether the button worked.
  if (now - lastTouch < 1000 && want === lastView) return;
  lastTouch = now;
  lastView = want;
  /* Written through a rename, the same way the scanner writes a frame.
   *
   * Once this file had contents worth reading it also had a window in which it
   * had none: writeFile truncates and then writes, and the scanner reads this
   * on its own clock, up to thirty times a second. Catching the gap makes the
   * scanner see an empty file, which it reads — correctly — as "no view named,
   * use the scene", and it then caches that against the mtime. If the mtime of
   * the truncate and of the write land in the same tick, the cache is not
   * invalidated and the driver watches the wrong picture until the next write,
   * up to a second later. A rename has no such window: the scanner sees the
   * old contents or the new ones. */
  /* ...and a name of its own, for the same reason the three other renames in
   * this file now have one. This write is not request-driven, but it is called
   * from more than one place and up to thirty times a second, so two of them
   * interleaving into one fixed `.part` publishes a mixture — and what this
   * file holds is the name of the picture the driver is watching. A torn name
   * reads as "no view named, use the scene", which is the exact wrong answer
   * the rename above was added to prevent. */
  var tmp = partName(WATCH_PATH);
  fs.writeFile(tmp, want + '\n', function (err) {
    if (err) { fs.unlink(tmp, function () {}); return; }
    fs.rename(tmp, WATCH_PATH, function (renameErr) {
      if (renameErr) fs.unlink(tmp, function () {});
    });
  });
}

/* How long a card stays "the one in front of the driver", for the purpose of
 * attaching an address to it.
 *
 * The panel's own verdict goes stale at sixteen seconds of silence, and this is
 * deliberately far longer, because the two are answering different questions. A
 * verdict has to stop being trusted quickly: it is a number the driver acts on
 * and a stale one is a wrong one. Attaching an address is not that — it is a
 * note on a card that was definitely on the screen a moment ago, and the driver
 * has to leave this panel, tap the dropoff on their phone, wait for the map to
 * settle and come back. Sixteen seconds would not survive doing the thing the
 * button asks for.
 *
 * Two minutes, and it is a ceiling rather than a target: what it exists to
 * refuse is an address landing on a card from an hour ago, read while the
 * driver was pointing the camera at something else entirely. Inside two
 * minutes there is no other card it could plausibly belong to — the rig would
 * have read one and replaced the slot.
 *
 * Overridable for the same reason HOLD_GRACE_MS is: a check that has to wait
 * out two minutes of real clock to prove the ceiling exists is a check nobody
 * runs, and a ceiling nothing proves is a ceiling that quietly stops being
 * one. */
var SCREENING_MS = Number(process.env.SCREENING_MS);
if (!isFinite(SCREENING_MS) || SCREENING_MS < 0) SCREENING_MS = 120000;

/* The card being screened, or null — the offer on the slot, while it is still
 * recent enough for an address read now to belong to it.
 *
 * Asked as a function for the same reason holding() is: `scanner.offer` is the
 * raw slot and holds the last card read whenever that was, which on a rig left
 * running overnight is a card from yesterday. */
function screeningCard(now) {
  var o = scanner.offer;
  if (!o || typeof o.id !== 'string' || !o.id) return null;
  if (!scanner.offerAt) return null;
  return (now - scanner.offerAt) <= SCREENING_MS ? o : null;
}

/* How long after its card was last read a CUSTOMER'S place popup may still be
 * about it. A store's popup names its store and is matched to the card's
 * pickup (Assemble.popup); a customer's names nobody, so the only witness is
 * that the card was on the screen around the tap. Sixteen seconds is the
 * panel's own figure for that question — live.html's READ_STALE_MS, past which
 * it stops treating the verdict as the card in front of the driver — and
 * rpi/test_lint.py holds the two equal. Measured on the five store popups on
 * file: read 2.1, 2.8, 3.9, 4.4 and 28.5 s after their card's last row; the
 * last would be refused for a customer, and is filed for a store by its
 * name. */
var POPUP_CARD_MS = 16000;

/* DoorDash's place popup, arrived from the scanner: Assemble.popup decides,
 * and this files, writes and says. A store's door goes onto the card as
 * `pickupAddr`, which Map view searches and ✓ Took carries into the hold; a
 * customer's becomes the card's end, written to the journal as a screening
 * sighting's end is, with `labelled` (the popup's own role label is what lets
 * it past the card's own end in the marks fold, as it was let past it here)
 * and `from: 'popup'`, which nothing folds on and is there to say where it came
 * from. No address in the log: the role and the reason. The card goes back to
 * every panel at once with what it now holds — the card is under the popup,
 * so the reading that would have carried it is not coming. */
function popupArrived(p, now) {
  var card = screeningCard(now);
  var said = Assemble.popup(card, p, { held: heldOrders(now), offerAt: scanner.offerAt,
                                       seenAt: scanner.offerSeenAt, cardMs: POPUP_CARD_MS });
  var whose = p && p.role === 'pickup' ? "store's" : "customer's";
  if (said.to !== 'card') {
    console.log('place popup: the ' + whose + ' address not filed: ' + said.why);
    return;
  }
  Assemble.filePopup(card, p, said);
  console.log('place popup: the ' + whose + ' address filed on the card being screened');
  if (said.field === 'dropoff') {
    appendLines(JSON.stringify({
      v: 1, kind: 'mark', at: Date.now(), id: card.id, dropoff: p.line,
      asked: false, labelled: true, from: 'popup'
    }) + '\n', function (err) {
      if (err) console.error('journal: could not record a popup dropoff: ' + err.message);
    });
  }
  broadcast({ offer: card, popup: { role: p.role, field: said.field, line: p.line } });
}

/* DoorDash's pickup screen while orders are held (the owner's snaps of 31
 * Oct): "Pickup for <name> / <Store> - (<branch>) / <n> <Name> Parkway /
 * Northwest, <Town>". A STORE's door: never anyone's dropoff (the dropoff
 * path refuses the screen, Assemble.storeScreen), and the pickup of the ONE
 * order of its app in the car — by app, as every read with two apps in the
 * car is filed (Assemble.attribute's `app`) — or of nobody: two DoorDash
 * orders, or none, and nothing is filed. Onto `fields.pickupAddr` from
 * 'label' (a role the screen printed, read after the Took) where it outranks
 * what is there, and the NucBox asked for it (pickupAsks, armHeldPickups):
 * the store's pin is the GPS drop's guard and the run's pickup. */
function pickupSeenArrived(p, now) {
  if (!p || typeof p.line !== 'string' || !p.line) return;
  var mine = heldOrders(now).filter(function (o) { return o.app && o.app === p.app; });
  if (mine.length !== 1) {
    console.log('pickup screen read: ' + (mine.length ? 'two orders of its app' : 'no order of its app')
                + ' in the car, not filed');
    return;
  }
  var h = mine[0];
  var since = typeof h.tookAt === 'number' ? h.tookAt : h.acceptedAt;
  if (typeof p.at === 'number' && typeof since === 'number' && p.at < since) {
    console.log('pickup screen read before the order\'s Took: not filed');
    return;
  }
  var f = Assemble.fieldsOf(h);
  var conf = (p.street ? 1 : 0) + (p.city ? 1 : 0) + (p.zip ? 1 : 0);
  var next = { value: p.line, from: 'label', conf: conf, at: typeof p.at === 'number' ? p.at : now,
               screen: p.screen || 'dd.pickup' };
  // ...and a door on a street over one that is no street. A build before
  // offer_parser's _dd_door_shaped sent any number and words as the store's
  // door — "9 min to complete", an item's "2 Chicken Sandwich" — and filed at
  // 'label' it outranked the card's pickup, while the right door read next,
  // at the same rank with no planner key, outranked nothing (review of 6
  // Nov). So a filed pickup off this screen whose line names no street type
  // after its number (typedDoor) gives way to one that does. Only this
  // screen's own: a press or the card is left to outranks.
  var junk = f.pickupAddr && f.pickupAddr.from === 'label' && f.pickupAddr.screen === 'dd.pickup'
    && !typedDoor(f.pickupAddr.value) && typedDoor(next.value);
  if (!junk && !Assemble.outranks(next, f.pickupAddr)) return;
  f.pickupAddr = next;
  console.log('pickup screen read: the store\'s door filed as the ' + (p.app || '') + ' order\'s pickup');
  saveHold(h);
  armHeldPickups(h);
}

// Whether an address line is a door on a typed street: a house number, then
// a word Map view knows as a street type (MV.streetType: "Parkway", "Hwy",
// "Pt"), before the town's comma. "9 min to complete" is not.
function typedDoor(line) {
  var w = String(line || '').split(',')[0].trim().split(/\s+/);
  return w.length > 2 && /^\d+[A-Za-z]?$/.test(w[0])
    && w.slice(2).some(function (x) { return !!MV.streetType(x); });
}

/* The order the driver is currently carrying, or null.
 *
 * Marking an offer taken is already recorded — it is what the shift line counts
 * — but it was only ever a fact about the past. Working two apps at once needs
 * it as a fact about the present: while an order is in the car, the next offer
 * is not a standalone job, it is a second one to fit around the first.
 *
 * It expires on its own clock. A driver who has just accepted on their phone
 * and is pulling into traffic will not reliably press a second button when they
 * drop off, and an order that never ends would put a stale job's minutes
 * against every offer for the rest of the shift — a wrong number that gets more
 * wrong the longer it sits. So the card's own stated duration ends it, with a
 * margin: an order runs long, and finishing a little late is normal.
 *
 * The margin is generous on purpose. Ending it early costs a stacking figure
 * the driver could have used; ending it late costs a wrong one. Neither is
 * free, but the panel only shows this alongside the standalone verdict, which
 * is unaffected either way — so the cheaper mistake is to keep offering it.
 */
var HOLD_OVERRUN = 1.5;      // an order may take half again its stated time
// ...plus ten minutes, before it is forgotten.
//
// Settable, like SCANNER_SILENT_MS and for the same reason. Expiry is the one
// thing about a carried order that no test could reach: ten minutes of grace
// is ten minutes of waiting, so every path that asks "is an order being
// carried" was checked only on orders that were plainly still live, and the
// four places that answered it off the raw slot instead of through holding()
// were indistinguishable from the ones that did it properly.
//
// Written the long way rather than `Number(env) || default`, because the value
// this exists to allow is ZERO and that idiom would throw it away.
var HOLD_GRACE_MS = Number(process.env.HOLD_GRACE_MS);
if (!isFinite(HOLD_GRACE_MS) || HOLD_GRACE_MS < 0) HOLD_GRACE_MS = 10 * 60000;

/* The order in the car, kept where a power cut cannot take it.
 *
 * `scanner.held` is process memory, and this is "a box velcroed into a car
 * where the ignition is the power switch" — rpi/calibrate.py's own words. A
 * driver who presses Took, drives to the restaurant, switches the engine off
 * and walks in comes back to a rig with no order in the car: the stack line
 * goes quiet, Drop and the dropoff scan disappear, and every card for the rest
 * of that delivery is judged standalone, with nothing on the glass saying why.
 * On the owner's week 58% of accepted jobs have a `go`-rated offer arrive while
 * they are still running, so that is a real decision made without the figure it
 * was built for.
 *
 * THE COMMENT AT /api/delivered ARGUED THE OPPOSITE and it is answered rather
 * than ignored. It said the hold "is memory only, and a restarted server simply
 * has no order in hand, which is the safe way to be wrong" — in the present
 * tense, after this file had stopped doing it, and rpi/README.md said the
 * same; both now describe this file instead. Both halves are right about the
 * ERRORS — forgetting an order that is there costs advice,
 * remembering one that is not puts a pair rate on the glass for a job already
 * delivered, and the second is worse. What does not follow is that keeping it
 * causes the second: `holding()` expires an order on its own stated time plus
 * HOLD_OVERRUN plus HOLD_GRACE_MS, and a restored one is read through exactly
 * that. A hold that has outlived its own clock is refused whether it came from
 * memory or from disk.
 *
 * Its own file, not the journal. The journal is the one artefact that cannot be
 * regenerated and its ingest is idempotent over the whole file; this is a
 * scrap of state about right now. Same reasoning, and the same shape, as
 * places.json beside it.
 *
 * Written synchronously, and that is deliberate on a box whose power can go at
 * any moment: the whole point is to survive the instant between the press and
 * the engine stopping, and a queued write does not. It is one small object,
 * once per accept.
 */
function holdPath() {
  return path.join(path.dirname(JOURNAL_PATH), 'holding.json');
}

/* The fields of an offer line that say where the car was when the card came
 * up and how far the card says the job runs — the gate's answer included.
 *
 * Kept with the order in the car, because Map view checks the held order's end
 * against its OWN card: a straight line from where that card came up to where
 * the map put its end cannot be longer than the distance it printed (plus
 * MapView.SLACK_MI), and where it is, the map found the wrong end. The order
 * carried `miles` and nothing else, so its end was a pin with nothing to
 * contradict it. Copied, never judged here: map-view.js decides what each
 * field allows (MapView.cardFix, MapView.cardYardstick). */
var CARD_FIELDS = ['lat', 'lon', 'gpsAge', 'gpsErr', 'gpsMode', 'gpsOk', 'gpsWhy',
                   'miles', 'whole', 'hasTotal', 'legs', 'milesUncertain',
                   'milesCorrected', 'earlyLook', 'doubt', 'multiOrder',
                   // ...and the card's split of its miles, for the distance
                   // band's targets (MapView.bandTarget; the owner, 25 Oct):
                   // Uber's drive to the pickup, DoorDash's count of stops.
                   'toPickupMiles', 'stops'];

/* DoorDash's map label as the offer's guessed end (the owner, 27 Oct: "if a
 * best guess can be used for the map"): { line, from: MV.GUESS_FROM } off the
 * offer line's `mapLabel` (scan_pi.read_map_label, the parser's map_label),
 * or null — only on a DoorDash card that named no dropoff of its own.
 *
 * DRAWING ONLY. Map view searches it in the card's disc round the placed
 * pickup and draws it as an approximate end (live.html, MV.guessDisc). It is
 * not `dropoff`, so no figure, pairing, stacking advice, pin, GPS drop or
 * hold reads it: cardOf's CARD_FIELDS leave it out, Assemble.cardFields
 * takes `dropoff` alone, and a held order's end comes from the screens after
 * the accept as before. */
function dropoffGuessOf(offer) {
  var t = offer && offer.mapLabel;
  if (!offer || offer.app !== 'doordash' || offer.dropoff || typeof t !== 'string') return null;
  t = t.replace(/\s+/g, ' ').trim();
  if (!t || t.length > 60 || !/[A-Za-z]{2}/.test(t)) return null;
  var out = { line: t, from: MV.GUESS_FROM || 'dd map label' };
  // ...and on a card for two customers, the other streets its map labelled
  // (the offer line's `mapLabels`, scan_pi MAP_LABEL_SAME: DoorDash's map
  // labels one customer at a time). Said beside the guess, never drawn as a
  // second end; absent unless there is one, so every other guess is the
  // shape it was.
  var also = (Array.isArray(offer.mapLabels) ? offer.mapLabels : []).filter(function (l) {
    return typeof l === 'string' && l.trim() && l.length <= 60 && l.trim() !== t;
  }).slice(0, 3).map(function (l) { return l.replace(/\s+/g, ' ').trim(); });
  if (also.length) out.also = also;
  return out;
}

/* DoorDash's stores on a stops card, in the card's order, each with the door
 * printed under its name (the offer line's `stores`, scan_pi.stores_of; the
 * parser's `placeDoors`): [{name, door}], `door` a string or null. The owner's
 * snaps of 31 Oct: "It would be great if the pins for the pickup and drop off
 * could be captured and mapped", over a card with two stores and one
 * "Customer dropoff". Only a list of two or more is kept — a one-store card
 * says nothing `pickup` and `pickupLine` did not, and its order's shape stays
 * exactly as it was — and only DoorDash's (no other app prints it). Capped at
 * the parser's own MAX_PLACES (4), names and doors at 120 characters, so a
 * line of another shape is never carried. A STORE's door: a pickup, never a
 * dropoff, and nothing here makes it one. */
var STORES_MAX = 4;
function storesOf(offer) {
  var list = offer && offer.app === 'doordash' && Array.isArray(offer.stores) ? offer.stores : [];
  var out = list.slice(0, STORES_MAX).filter(function (st) {
    return st && typeof st.name === 'string' && st.name && st.name.length <= 120;
  }).map(function (st) {
    return { name: st.name,
             door: typeof st.door === 'string' && st.door && st.door.length <= 120 ? st.door : null };
  });
  return out.length >= 2 ? out : null;
}

/* ...and the card's dropoff shape beside them: how many customers it printed
 * ("Multiple dropoffs (2 stops)" 2, "Customer dropoff" 1) and the orders under
 * a lone one ("Drop off 2 orders"), whole numbers 1-20, else null each. */
function countOf(v, lo) {
  return typeof v === 'number' && v === Math.floor(v) && v >= lo && v <= 20 ? v : null;
}

function cardOf(offer) {
  var out = {};
  CARD_FIELDS.forEach(function (k) {
    if (offer && offer[k] !== undefined) out[k] = offer[k];
  });
  // ...and, on an Uber add-on's card only, that it is one (isAddOnCard): its
  // miles are what it ADDS to the trip, not a trip (MV.cardYardstick, 'addon';
  // heldDisc). Absent on every other card, so their shape is unchanged.
  if (isAddOnCard(offer)) out.addon = true;
  return out;
}

/* The disc a held order's door and pickups are searched in (MV.discFor). For
 * an Uber add-on joined to a trip, the trip's disc grown by the add-on's own
 * miles: the owner's 26 Oct shift, order #5, a "+0.4 mi" add-on onto #4 with
 * #4's own door for its end, searched in 0.4 mi and the slack round where the
 * add-on came up, and the door 2.3 mi from there — outside, never pinned.
 * The base is the order taken just before it on the same trip (tripOf),
 * itself grown when it is an add-on too, so a chain of add-ons adds each
 * one's miles. A hold's `addOn` says it is one even where its card predates
 * cardOf's `addon`. With the trip's other orders put down, no base: the
 * add-on's own fix, no yardstick (MV.discFor says how wide). */
function heldDisc(h, depth) {
  var card = cardForSearch(h);
  if (!h || !h.addOn) return MV.discFor(card);
  card = Object.assign({}, card || {}, { addon: true });
  var trip = typeof h.of === 'string' && h.of ? h.of : null;
  var base = null;
  if (trip && (depth || 0) < MAX_HELD_TRIP_DEPTH) {
    scanner.held.forEach(function (o) {
      if (o === h || tripOf(o) !== trip || !(o.acceptedAt < h.acceptedAt)) return;
      if (!base || o.acceptedAt > base.acceptedAt) base = o;
    });
  }
  return MV.discFor(card, base ? heldDisc(base, (depth || 0) + 1) : null);
}
// (A trip is a handful of orders; the bound is only against a loop in a hand-
// edited holding.json.)
var MAX_HELD_TRIP_DEPTH = 8;

/* An order taken with others in the car — not an add-on — keeps where each of
 * them ended at its Took, `after`: [{of, lat, lon, widen, from}] (MV.endAnchor),
 * and its card is searched from those ends as well as from the car
 * (MV.discFor's `also`; the owner's 29 Oct shift, order #6, whose card's 4.3
 * mi ran from #5's door). Only an end pinned or kept as an area is a place to
 * start from (MV.endAnchor says why not a disc), so `afterOf` names the orders
 * and each end is read again while both are held (saveHold, refreshAfter): a
 * held end pinned after the Took becomes its anchor then. Both absent on
 * every other hold, so their shape is unchanged. */
function afterOf(o) {
  var pin = o && o.endPin && o.endPin.dropoff === o.dropoff ? o.endPin : null;
  var area = o && o.endArea && o.endWhyFor === endTextOf(o) ? o.endArea : null;
  var a = MV.endAnchor({ pin: pin, area: area });
  return a ? Object.assign({ of: holdIdOf(o) }, a) : null;
}

function aftersOf(others) {
  return others.map(afterOf).filter(function (a) { return a; }).slice(0, MV.AFTER_MAX);
}

// The card a held order's places are searched by: its own, with `after`.
function cardForSearch(h) {
  var c = h && h.card || null;
  if (!c || !Array.isArray(h.after) || !h.after.length) return c;
  return Object.assign({}, c, { after: h.after });
}

/* ...AND AN OFFER READ WHILE ORDERS ARE HELD GETS THE SAME CIRCLES (9 Nov
 * 2026; AUDITS.md, Done, "An offer read with an order in the car"). Its card
 * may print miles that start at the held order's end, not at the car — the
 * 29 Oct shift's #6 was such a card, and was cured only once TAKEN, when
 * setAfter gave its hold `after`. Read before the Took, the same card was
 * searched from the car alone (searchCardEarly, offerPin, Map view's
 * preview): 10,000 invented stacked offers (the held door 0.5-8 mi from the
 * car, the new store 0.3-5 road mi past it), 15.2% of their stores outside
 * the disc, and every one inside once the held end's circle is added. So the
 * offer's card carries the `after` its Took would set — afterOf of every
 * order in the car when it is read, the card's own order aside (its card
 * come back, `heldCard`), at most MV.AFTER_MAX — and MV.discFor adds the
 * circles (afterParts). A pin still needs door level, or one place of that
 * name, inside the union: the circles widen where a door may be, never what
 * a pin needs. An order whose end is neither pinned nor kept as an area
 * gives none (MV.endAnchor says why not a disc), and with nothing held the
 * card is exactly cardOf's. */
function offerAfter(offer, now) {
  var inCar;
  try { inCar = heldOrders(typeof now === 'number' ? now : Date.now()); } catch (e) { return []; }
  return aftersOf(inCar.filter(function (h) {
    return h.id !== offer.id && !(offer.heldCard && holdIdOf(h) === offer.heldCard);
  }));
}

function offerCard(offer, now) {
  var card = cardOf(offer);
  var after = offer ? offerAfter(offer, now) : [];
  return after.length ? Object.assign({}, card, { after: after }) : card;
}

// The orders a Took is held beside (`afterOf`, their holdIds, kept whether
// or not their ends are placed yet) and where those ends are (`after`).
function setAfter(took, others) {
  var ids = others.map(holdIdOf);
  var after = aftersOf(others);
  if (ids.length) took.afterOf = ids; else delete took.afterOf;
  if (after.length) took.after = after; else delete took.after;
}

// A hold's end changed: every other hold taken beside it reads it again.
function refreshAfter(h) {
  var id = holdIdOf(h);
  scanner.held.forEach(function (o) {
    if (o === h || !Array.isArray(o.afterOf) || o.afterOf.indexOf(id) === -1) return;
    var now = afterOf(h);
    var after = (Array.isArray(o.after) ? o.after : []).filter(function (a) {
      return a && a.of !== id;
    }).concat(now ? [now] : []).slice(0, MV.AFTER_MAX);
    if (after.length) o.after = after; else delete o.after;
  });
}

/* ---------- the orders in the car: a list ----------------------------------
 *
 * Stage 4 of the multi-order design. The hold was one slot; it is now a list,
 * first-taken first, capped at MAX_HELD — maxHeld(), ONE unless carrying two is
 * on (Stage 5, carryTwo below), so with the flag off every answer this file
 * gives is the one it gave with the slot. What changed is only the
 * shape: holding.json is `{v: 2, orders: [Hold]}`, `.holding.json` names
 * every order (`holds: [ids]`) and is in force until the LATEST of their ends,
 * and the live part of each GPS arrival is kept per hold (`arrivals`).
 *
 * A Hold is the object the slot held, plus:
 *   holdId    its name on the wire (holdIdOf): `<id>@<acceptedAt>`
 *   app       'uber' | 'doordash' | null, off the offer line
 *   tookAt    when ✓ Took was pressed, which is not acceptedAt (the card's
 *             own time: see the mark handler)
 *   deliverBy the card's "Deliver by", minutes since midnight, or null
 *   addOn     whether the card was Uber's offer to add to a trip in progress
 *             (isAddOnCard: the parser's `addon`, or the screen `uber.addon`)
 *   of        for an add-on taken onto a trip, the holdId of that trip's ROOT
 *             order (tripOf); else null — an add-on with no Uber order held
 *   ofEnds    for an add-on, when that trip ended as it stood at the Took
 *             (the holdEnds of its order taken last, which is the latest of
 *             its orders'), which the add-on outlives: see holdEnds
 *   afterOf   for any other order taken with orders staying in the car, their
 *             holdIds; absent otherwise (setAfter)
 *   after     ...and where those orders end, pinned or as an area, for its
 *             card's search (MV.discFor's `also`); absent with none
 *
 * Read through heldOrders(now) and holding(now), never off `scanner.held`:
 * those are the questions "which orders are being carried RIGHT NOW", and an
 * order past its own clock is not one. rpi/test_lint.py holds that nothing
 * reads the slot's old name. */
function maxHeld() {
  return carryTwo() ? 2 : 1;
}

/* ---------- a trip: an order and the Uber add-ons joined to it ---------------
 *
 * The owner's decision of 17 Oct 2026, after the 16 Oct shift: twice the
 * driver ticked an Uber add-on ("+ $9.50 / +8 min (+1.3 mi) total") with an
 * order in the car, and with carrying two off the Took REPLACED that order —
 * a drop row `by: 'replaced'` for the first, whose Trip Planner door was on
 * record, and a hold that knew only the add-on: no end, and its own "+8 min"
 * clock, run out 21 minutes later. Every offer for the next half hour was
 * weighed against the wrong order. Uber paid each original and its add-on as
 * ONE trip ($25.03 + $9.50 card, one $43.42 trip; $22.46 + $9.64, one $36.53),
 * and the owner's trip details for the first show a second add-on on the same
 * trip ($25.03 + $9.50 + $6.89 = $41.42 expected), accepted on the phone with
 * no Took on the rig. An add-on is always joined to the trip in progress, so
 * holding it beside that trip is never a guess.
 *
 * So the list's unit for every CAP is the trip, not the order. A trip is an
 * order and every add-on whose `of` names it (tripOf): an add-on is joined to
 * the ROOT of the trip it was taken onto, so a chain of two add-ons is one
 * trip of three, and stays one trip when the root is put down. maxHeld() is
 * how many trips — one with carrying two off, two with it on — so with no
 * add-on held every answer here is the one it was.
 *
 * And while a trip of two or more is held, the carry-two machinery is in force
 * whatever `carryTwo` says (carryingTwo): an address is filed onto one of its
 * orders on a positive cue or the driver's pick from the chooser, and
 * otherwise nowhere (AUDITS.md, Settled: no cue means no filing, and the
 * chooser never times out into a guess). With carrying two off and no trip
 * joined, nothing changes: a Took on anything but an add-on replaces the order
 * in the car as it always did. */
function isAddOnCard(o) {
  return !!o && (o.addon === true || o.screen === 'uber.addon');
}

// The trip an order is part of, by the holdId of its root: an add-on's `of`,
// else its own name.
function tripOf(h) {
  return h && h.addOn && typeof h.of === 'string' && h.of ? h.of : holdIdOf(h);
}

// The trips among `list`, first-taken first, by tripOf.
function tripsIn(list) {
  var keys = [];
  (list || []).forEach(function (h) {
    var k = tripOf(h);
    if (keys.indexOf(k) === -1) keys.push(k);
  });
  return keys;
}

// Whether two of `list` are one trip: an add-on held with its trip.
function tripJoined(list) {
  return tripsIn(list).length < (list || []).length;
}

/* Whether the carry-two machinery is in force: carrying two is on, or a trip
 * of two or more is in the car (see above). Asked where `carryTwo()` was asked
 * by every path that files, draws or weighs more than one order. */
function carryingTwo(now) {
  return carryTwo() || tripJoined(heldOrders(now));
}

// When the trip `key` ends: the latest of its orders' holdEnds in `list`, or
// null when none of them states a time.
function tripEnds(list, key) {
  var ends = null;
  (list || []).forEach(function (h) {
    if (tripOf(h) !== key) return;
    var e = holdEnds(h);
    if (e !== null && (ends === null || e > ends)) ends = e;
  });
  return ends;
}

/* The order an add-on card is taken onto: the Uber order in the car taken
 * last, add-on or not — its trip is the trip in progress — or null with no
 * Uber order held (nothing held, or only another app's), when the add-on is
 * held as an order of its own on its own clock. */
function addOnBase(inCar) {
  return (inCar || []).filter(function (o) { return o.app === 'uber'; }).pop() || null;
}

/* ---------- carrying two orders: the flag ------------------------------------
 *
 * Stage 5. The driver asked to carry two orders, and AUDITS.md's Settled had
 * refused it (plan 3.1) for one reason: with two in the car, the ⌖ press for
 * the second attached to the first, in an append-only file. The owner's
 * decision overrides that entry with a safeguard in place of the refused
 * rival-card guard: with two held, an address is filed only on a positive cue
 * (Assemble.attribute) or when the driver picks it from a chooser, and is
 * otherwise filed nowhere.
 *
 * Behind `"carryTwo": true` in rpi/config.json's `settings`, false unless it
 * says exactly true. Read where it is asked, not at boot: the scanner rewrites
 * that file whole and keeps keys it does not know, and a restart mid-shift is
 * an aim-and-calibrate cycle. CARRY_TWO=1 or 0 in the environment overrides
 * it, for the suites. With it off, MAX_HELD is one and the server does what
 * Stage 4 did — a second Took replaces — and only says, in a `would` field on
 * rows it already writes, what attribution would have done. */
/* ...and read again only when the file has changed (its mtime, size and
 * inode), not on every call: it is asked on every beat, reading and planner
 * line, and a shift's worth of those read and parsed the file 16,599 times
 * (measured at f80d0c2 over a simulated shift of 5,000 beats, two orders held;
 * once, with this). A stat is all an unchanged file costs now. The scanner
 * replaces the file through a rename, which a new inode says even inside one
 * mtime tick. */
function carryTwo() { return settingOn('carryTwo'); }

/* A switch in rpi/config.json's `settings`: on only where it says exactly
 * true, and its environment name (carryTwo is CARRY_TWO) set to 1 or 0
 * overriding the file, for the suites. carryTwo above and screenDrop below.
 *
 * One reader and one cache for every switch since the server review (Nov
 * 2026): carryTwo and screenDrop were this function written twice, each
 * with its own copy of the file's settings and its own stat, and a third
 * switch would have been a third. The cache holds the whole `settings`
 * object, so whichever switch is asked after the file changes reads it for
 * all of them. */
var settingsSeen = null;    // {mtime, size, ino, settings}

function settingOn(name) {
  var env = process.env[name.replace(/[A-Z]/g, '_$&').toUpperCase()];
  if (env === '1') return true;
  if (env === '0') return false;
  var file = path.join(ROOT, 'rpi', 'config.json');
  var st;
  try { st = fs.statSync(file); } catch (e) { settingsSeen = null; return false; }
  var c = settingsSeen;
  if (!(c && c.mtime === st.mtimeMs && c.size === st.size && c.ino === st.ino)) {
    var settings = {};
    try {
      var cfg = JSON.parse(fs.readFileSync(file, 'utf8'));
      if (cfg && cfg.settings && typeof cfg.settings === 'object') settings = cfg.settings;
    } catch (e) {
      settings = {};
    }
    c = settingsSeen = { mtime: st.mtimeMs, size: st.size, ino: st.ino, settings: settings };
  }
  return c.settings[name] === true;
}

/* The orders in the car as the assembler is handed them: the first-taken
 * alone — exactly what it had before the list — unless carrying two is in
 * force (carryingTwo: on, or an add-on held with its trip) and two or more
 * are held, when it is the list. */
function assemblerHeld(now) {
  var list = heldOrders(now);
  return carryingTwo(now) && list.length >= 2 ? list : (list[0] || null);
}

/* The name a hold goes by on the wire: the card's id and when it was on the
 * screen. The panel has no other handle on "the order in the car", and a pin
 * posted for one hold must never land on the next (see /api/held-end). Kept on
 * the hold as `holdId` since the list, made the same way. */
function holdIdOf(h) {
  if (!h) return null;
  return typeof h.holdId === 'string' && h.holdId
    ? h.holdId : String(h.id) + '@' + String(h.acceptedAt);
}

/* The hold as it is written: the slot's object, its new fields filled in where
 * it came from a file or a caller older than them. Changes nothing a reader of
 * the old fields sees. */
function asHold(h) {
  if (!h.holdId) h.holdId = String(h.id) + '@' + String(h.acceptedAt);
  if (h.app === undefined) h.app = null;
  if (h.tookAt === undefined) {
    h.tookAt = h.seenAs && typeof h.seenAs.tookAt === 'number' ? h.seenAs.tookAt : h.acceptedAt;
  }
  if (h.deliverBy === undefined) h.deliverBy = null;
  if (h.addOn === undefined) h.addOn = false;
  if (h.of === undefined) h.of = null;
  if (h.ofEnds === undefined) h.ofEnds = null;
  return h;
}

/* The whole list, written: memory, holding.json, the scanner's handoff, and
 * the per-hold searches. ONE function for every change — a Took, a Drop, a pin
 * kept on one order — so the copies cannot disagree. */
function setHeld(list) {
  // How each order leaving the list had its end pinned, worked out while its
  // searches are still known (pinOutcome): its drop row says it.
  var was = scanner.held || [];
  var staying = (list || []).filter(Boolean).map(holdIdOf);
  var leaving = was.filter(function (h) { return staying.indexOf(holdIdOf(h)) === -1; });
  leaving.forEach(function (h) {
    goneOutcomes.set(holdIdOf(h), pinOutcome(h, was));
    while (goneOutcomes.size > GONE_KEEP) goneOutcomes.delete(goneOutcomes.keys().next().value);
    // ...and its whole record, from the same moment and for the same reason
    // (orderDraft): its end's row fills in the end.
    goneRecords.set(holdIdOf(h), orderDraft(h, was));
    while (goneRecords.size > GONE_KEEP) goneRecords.delete(goneRecords.keys().next().value);
  });
  scanner.held = (list || []).filter(Boolean);
  // ...and each order remembers the others it was carried with, for its
  // record's `with` (holdIds only), on the hold so a restart keeps it.
  scanner.held.forEach(function (h) {
    var mine = holdIdOf(h);
    var withIds = Array.isArray(h.withIds) ? h.withIds : [];
    scanner.held.forEach(function (o) {
      var id = holdIdOf(o);
      if (id !== mine && withIds.indexOf(id) === -1 && withIds.length < ORDER_LIST_MAX) {
        withIds = withIds.concat([id]);
      }
    });
    if (withIds.length) h.withIds = withIds;
  });
  // ...the Trip Planner kept on the order leaving, onto the order now first
  // when it is on the same trip (plannerStays; see forgetPlanner).
  var was0 = was[0];
  var now0 = scanner.held[0];
  if (was0 && was0.planner && now0 && !now0.planner && scanner.held.indexOf(was0) === -1
      && plannerStays(now0, was0)) {
    now0.planner = was0.planner;
  }
  // ...each order leaving kept a while by its customers and its end, so a
  // door of theirs read later is not filed onto an order still in the car
  // (doorOfDropped); and one back on the list (↶ Undo, a re-Took) is not.
  droppedKeep(leaving, was, scanner.held);
  // ...and each order on a trip with another still in the car outlives it
  // (tripTill; holdEnds), and one whose trip-mate was put down gets its own
  // minutes from then (afterMate).
  tripClock(leaving, was, scanner.held, Date.now());
  var tmp = null;
  try {
    if (scanner.held.length) {
      // Through a temporary and a rename, like every other file this process
      // publishes. Written in place, a power cut mid-write — this box's
      // ordinary way of stopping — left a file cut short, and loadHolding
      // read that as nothing held: the order in the car gone at the next boot
      // with no word said. A rename is all or nothing. No fsync, as the
      // journal's own appends take none (appendLines).
      tmp = partName(holdPath());
      fs.writeFileSync(tmp, JSON.stringify({ v: 2, orders: scanner.held }));
      fs.renameSync(tmp, holdPath());
    } else {
      fs.unlinkSync(holdPath());
    }
  } catch (e) {
    // A hold that could not be written is a hold that will not survive a
    // reboot, which is where this started — said once rather than swallowed,
    // and never fatal: the panel works from memory either way and the driver
    // is mid-shift.
    if (e && e.code !== 'ENOENT') console.error('holding: ' + e.message);
    if (tmp) { try { fs.unlinkSync(tmp); } catch (e2) { /* never written */ } }
  }
  tellScannerHeld(scanner.held);
  forgetHoldsGone(scanner.held);
  // ...and a dropped order back in the car (↶ Undo, a re-Took) is no longer
  // finished in the background (finishWatch).
  finishForget(scanner.held);
  // ...and each order new to the car marks the odometer, for the miles
  // driven since its Took (finishWatch's FINISH_DRIVEN).
  finishTookMark(scanner.held);
  // ...and its record's own memory: the odometer and the fixes from here.
  orderLiveMark(scanner.held, 'took');
  scanner.held.forEach(function (h) {
    armHeldEnd(h);
    armHeldPickups(h);
  });
}

/* One order changed in place — a pin, an arrival, a refusal — written with
 * the rest. A no-op for an order no longer on the list. */
function saveHold(h) {
  if (scanner.held.indexOf(h) === -1) return;
  refreshAfter(h);
  setHeld(scanner.held);
}

/* Until when an order is in the car, for the scanner, which cannot ask.
 *
 * The scanner reads Uber's Trip Planner and navigation screens on its own
 * while an order is held — see `screen_auto` in rpi/scan_pi.py — and "is an
 * order held" is this process's question, answered by holding(). The scanner
 * is sometimes this process's child and sometimes a systemd unit that has
 * never heard of it, so it is told the way every other request is: a handoff
 * file. What goes in it is the moment holding() itself stops answering yes —
 * the LATEST of the orders' holdEnds, the one expression of that — so the
 * scanner needs no word from here when the orders run out, and a server that
 * died mid-delivery leaves a file that goes stale on its own clock rather than
 * one that says "held" for ever.
 *
 * Through a rename, like every other file this process publishes, so the
 * scanner never reads half of one. Gone when nothing is held. */
function tellScannerHeld(list) {
  var ends = null;
  var ids = [];
  (list || []).forEach(function (h) {
    var e = holdEnds(h);
    if (e === null) return;
    ids.push(holdIdOf(h));
    if (ends === null || e > ends) ends = e;
  });
  try {
    if (ends === null) {
      fs.unlinkSync(HOLDING_ASK_PATH);
      return;
    }
    var tmp = partName(HOLDING_ASK_PATH);
    // ...and WHICH orders, as holdIdOf names them: the scanner forgets the
    // last address it volunteered when this changes (`dropoff_said` in
    // rpi/scan_pi.py), so one refused for the order before — a screen read
    // before the Took — is offered again for this one.
    fs.writeFileSync(tmp, JSON.stringify({ until: ends, holds: ids }));
    fs.renameSync(tmp, HOLDING_ASK_PATH);
  } catch (e) {
    // Said, not thrown: the cost of a lost one is the automatic planner read
    // and nothing else — ⌖ reads the planner exactly as before.
    if (e && e.code !== 'ENOENT') console.error('holding handoff: ' + e.message);
  }
}

/* One order off the file, or null: a stamp that is a number and not after the
 * clock reading it. */
function heldFromFile(h) {
  if (!h || typeof h !== 'object' || typeof h.acceptedAt !== 'number'
      || !isFinite(h.acceptedAt)) return null;
  if (h.acceptedAt > Date.now()) return null;
  return asHold(h);
}

// The most TRIPS a file is read with (tripsIn: an order and its add-ons are
// one), whatever MAX_HELD is now: a file holding more is cut to this many,
// first-taken first. Not MAX_HELD itself, so a restart does not throw away an
// order already in the car — a Took is where the cap applies, and it is said
// there. By trips, so a trip of three restored at boot comes back whole.
var MAX_HELD_FILE = 2;

function firstTrips(list, n) {
  var keep = tripsIn(list).slice(0, n);
  return list.filter(function (h) { return keep.indexOf(tripOf(h)) !== -1; });
}

/* ...and read back once, at startup, which is the only moment it means
 * anything.
 *
 * BOTH DIRECTIONS on the clock, for the same reason journal.py's resume() does
 * it: a Pi has no real-time clock, it boots in 1970 and jumps when the network
 * arrives. A hold stamped after the clock now reading it makes `over` in
 * holding() permanently negative, so the order would never expire and the
 * panel would offer a pair line against it for the rest of the shift.
 * Refusing is always available and costs one delivery's advice.
 *
 * TWO SHAPES. `{v: 2, orders: [...]}` is this file's; an object with no `v`
 * is the one-slot file every build before the list wrote, and is WRAPPED as
 * one order, its clock untouched (asHold names it as it was named). The other
 * way round is safe by construction: a v2 file has no `acceptedAt` of its own,
 * so a build from before the list — which asks for exactly that — holds
 * nothing, rather than a list read as one order. A `v` this build does not
 * know is nothing either. Returns the first-taken order still carried, or
 * null, for the boot line. */
function loadHolding() {
  var raw;
  try { raw = fs.readFileSync(holdPath(), 'utf8'); } catch (e) { return null; }
  var f;
  try {
    f = JSON.parse(raw);
  } catch (e) {
    f = null;
    // A file that does not parse — cut short by a power cut when it was
    // written in place, or damaged since — was read as nothing held and said
    // nothing: the order in the car gone at boot, the stack line judging the
    // next card alone, and no line anywhere. Measured at f80d0c2 with the
    // file's last nine bytes cut off: /api/status `holding: null`, and not a
    // word in the log. Said now, and the file kept aside rather than
    // overwritten by the next Took, so what it held can still be read.
    var aside = holdPath() + '.bad';
    var kept = true;
    try { fs.renameSync(holdPath(), aside); } catch (e2) { kept = false; }
    console.error('holding: ' + holdPath() + ' could not be read (' + e.message
                  + '), so no order in the car is restored'
                  + (kept ? '; it is kept as ' + aside : ''));
  }
  var list = [];
  if (f && typeof f === 'object' && f.v === 2 && Array.isArray(f.orders)) {
    list = f.orders.map(heldFromFile).filter(Boolean);
  } else if (f && typeof f === 'object' && f.v === undefined) {
    var one = heldFromFile(f);
    if (one) list = [one];
  }
  // A held planner polluted by slips — written before slipStop, or by a build
  // that kept them — healed now (Assemble.healPlanner, slipStop's pass over
  // the kept stops) rather than at the next planner read: a restart
  // mid-delivery showed the snap's twelve dropoffs on the panel, Map view's
  // doors and the fastest order until the scanner happened to read the
  // planner again (the slip entry's Open, AUDITS.md). In memory only: the
  // file is rewritten by the next write of the list as it always is, and a
  // clean planner is left the object it was.
  list.forEach(function (h) {
    if (!h.planner || !Array.isArray(h.planner.stops)) return;
    var healed = Assemble.healPlanner(h.planner.stops);
    if (healed !== h.planner.stops) h.planner = Object.assign({}, h.planner, { stops: healed });
  });
  scanner.held = firstTrips(list, MAX_HELD_FILE);
  // Each restored order's record says the server restarted while it was
  // carried, and counts its drive from here (orderLiveMark, `restart`): the
  // odometer at its Took was memory. Before heldOrders, so an order found
  // already expired says so too. In memory, written with the next write of
  // the list as the planner healed above is.
  var bootAt = Date.now();
  scanner.held.forEach(function (h) {
    h.restarts = (Array.isArray(h.restarts) ? h.restarts : []).concat([bootAt])
      .slice(-ORDER_LIST_MAX);
  });
  orderLiveMark(scanner.held, 'restart');
  // ...and an order the file held past MAX_HELD_FILE trips ended here, by
  // the boot: it gets its record, which is the only word anywhere that it
  // left (no drop row was ever written for it).
  orderRowsAlone(list.filter(function (h) { return scanner.held.indexOf(h) === -1; }),
                 'boot', bootAt);
  // Through heldOrders(), so an order that has outlived its own clock is put
  // down here rather than waiting to be noticed — and so the answer to "is
  // there an order in the car" is the same function at boot as it is
  // everywhere else.
  var still = heldOrders(Date.now());
  // ...and the scanner told, since a hold restored at boot is a hold.
  if (still.length) tellScannerHeld(still);
  still.forEach(function (h) {
    armHeldEnd(h);
    armHeldPickups(h);
  });
  return still.length ? still[0] : null;
}

/* The moment a hold stops being an order in the car: its stated time, half
 * again, and the grace — or null for a hold with no stated time, which
 * holding() never counts as carried. One expression, for holding() and for the
 * scanner's handoff (tellScannerHeld), so the two cannot disagree about when an
 * order ends. */
function holdEnds(h) {
  var own = ownEnds(h);
  if (own === null) return null;
  // ...and an order of a BATCH (the owner, 30 Oct): while another order of
  // the same trip is in the car — an add-on of it, or an order listed on the
  // same held Trip Planner (sameTrip) — it does not run out before the
  // latest of theirs (`tripTill`), and once one of them is put down it has
  // its own card's minutes from that moment (`afterMate`): both set by
  // setHeld (tripClock), never worked out here, so this stays a function of
  // the hold and every reader of it (holding(), the scanner's handoff, the
  // finishing watch's window, the expiry row's date) agrees.
  [h.tripTill, h.afterMate].forEach(function (t) {
    if (typeof t === 'number' && isFinite(t) && t > own) own = t;
  });
  return own;
}

// The order's own clock, holdEnds before a batch: the card's minutes, half
// again, and the grace — an add-on's no sooner than its trip at the Took.
function ownEnds(h) {
  var stated = (typeof h.minutes === 'number' && isFinite(h.minutes) && h.minutes > 0)
    ? h.minutes : null;
  if (stated === null) return null;
  var own = h.acceptedAt + stated * HOLD_OVERRUN * 60000 + HOLD_GRACE_MS;
  // An add-on (Uber's "+ $", "+N min" card, taken onto a trip in progress) is
  // done no sooner than the trip it joins, and then its own added minutes,
  // half again: the later of that and its own clock. Its card's minutes are
  // the minutes it ADDS, so its own clock alone ends it before the trip — on
  // 16 Oct the "+8 min" add-on's hold ran out 21 minutes after its Took.
  // `ofEnds` is the whole trip's end at the Took (placeTook), so a second
  // add-on outlives the first. The trip's stated minutes and the clock, and
  // nothing worked out from a distance. Frozen at the Took: the root put down
  // early (Drop, the GPS) leaves the add-on held to that end all the same,
  // until its own Drop — an end the rig cannot see coming is not a reason to
  // forget an order the driver still carries.
  if (h.addOn && typeof h.ofEnds === 'number' && isFinite(h.ofEnds)) {
    return Math.max(own, h.ofEnds + stated * HOLD_OVERRUN * 60000);
  }
  return own;
}

/* ---------- a batch's clock (the owner, 30 Oct) ------------------------------
 *
 * An order ran out on its own card's minutes x HOLD_OVERRUN + HOLD_GRACE_MS
 * whatever else was in the car, so on a batch the order with the shorter card
 * left the list — its end pin, its doors, its place in the run — while the
 * driver was still carrying it with the rest of the trip. An add-on already
 * outlived its trip at the Took (ofEnds); this is the same thing both ways
 * and for a planner's batch too.
 *
 * ONE TRIP, by positive evidence only (sameTrip): an add-on and the trip it
 * was taken onto (tripOf), or two orders both on the held Trip Planner
 * (onPlanner: an end's street, a filed customer, or the store, on its stops).
 * Two orders taken side by side with nothing tying them stay on their own
 * clocks: 29 Oct #7 and #9 ran out beside another order with no planner and
 * no add-on between them, and on the GPS #7 had stopped at what was most
 * likely its door (20:15-20:21) before it ran out at 20:26 — a Drop not
 * pressed, which no extension should have kept in the car.
 *
 * `tripTill`: while one or more of its trip-mates are held, the latest of
 * their own clocks (ownEnds), set afresh at every write of the list, so a
 * mate leaving takes it away. `afterMate`: once a mate is put down early (a
 * Drop, the chooser, the GPS, a screen, a Took — anything but running out),
 * the moment it went plus this order's own minutes x HOLD_OVERRUN and the
 * grace, the later kept. holdEnds is the latest of its own clock and these.
 * The finishing watch (finishWatch) reads holdEnds at the press, so its
 * window is the clock the order would have had, and nothing here reads the
 * watch. */
function plannerStopsOf(h) {
  return h && h.planner && Array.isArray(h.planner.stops) ? h.planner.stops : null;
}

function sameTrip(a, b, stops) {
  if (!a || !b || a === b) return false;
  if (tripOf(a) === tripOf(b)) return true;
  return !!stops && onPlanner(a, stops) && onPlanner(b, stops);
}

function tripClock(leaving, was, list, now) {
  var stopsWas = plannerStopsOf(was[0]);
  var stops = plannerStopsOf(list[0]) || stopsWas;
  list.forEach(function (h) {
    if (ownEnds(h) === null) return;
    var till = null;
    list.forEach(function (o) {
      if (!sameTrip(o, h, stops)) return;
      var e = ownEnds(o);
      if (e !== null && (till === null || e > till)) till = e;
    });
    if (till !== null) h.tripTill = till;
    else delete h.tripTill;
    leaving.forEach(function (o) {
      var ends = holdEnds(o);
      if (ends === null || now > ends || !sameTrip(o, h, stopsWas)) return;
      var mine = now + h.minutes * HOLD_OVERRUN * 60000 + HOLD_GRACE_MS;
      if (!(typeof h.afterMate === 'number' && h.afterMate >= mine)) h.afterMate = mine;
    });
  });
}

/* ---------- a dropped order's door, kept off the orders still held -----------
 *
 * The owner's 28 Oct shift, #5: the chooser put #6 down, and a minute later
 * #6's customer's door, read unprompted off a label, was filed onto #5 — the
 * only order left, so the hard rules' "only" cue gave it to #5. With the
 * finishing watch (finishWatch) the driver now puts orders down BEFORE their
 * doors, so a dropped order's door being read after its press is the
 * ordinary case.
 *
 * So each order leaving the car is kept DROPPED_KEEP_MS (60 min, chosen) by
 * the customers it was known to be going to (customersOf, read while its
 * planner was still on record) and its end, and an UNPROMPTED door (a label,
 * a planner stop, a navigation screen: `asked: false`) is that order's, not
 * a held one's, when:
 *   - its customer's name is a dropped order's (Assemble.sameCustomer), or
 *   - that order is still being finished (a watch on `finishing`) and the
 *     door is on its end's street (Assemble.sameStreet);
 * and an order in the car now was in the car with it when it went (`with`:
 * a new order taken after the drop, the same customer ordering again, is
 * filed as ever), and NO order in the car has that name or that street — a name or street
 * both share decides nothing here and the rules as they were go on. A watched
 * order's door goes to its watch (watchDoor): the GPS then finishes it at
 * that door, searched in the order's own disc, where it had no door before.
 * A press is the driver's answer and is never diverted. Memory only: a
 * restart forgets the list (the watches it keeps on file). */
var DROPPED_KEEP_MS = envNumber('DROPPED_KEEP_MS', 60 * 60000);
var DROPPED_MAX = 8;
var droppedLately = [];

function droppedKeep(leaving, was, list) {
  var now = Date.now();
  var ids = list.map(holdIdOf);
  var stops = plannerStopsOf(was[0]) || [];
  droppedLately = droppedLately.filter(function (g) {
    return now - g.at <= DROPPED_KEEP_MS && ids.indexOf(g.holdId) === -1;
  });
  leaving.forEach(function (h) {
    var names = heldNames(h, stops);
    var end = typeof h.dropoff === 'string' && h.dropoff ? h.dropoff : null;
    if (!names.length && !end) return;
    // ...and the orders it was carried with, which stay: only a door read
    // while one of THEM is held is kept off it, so a new order taken after
    // the drop — the same customer ordering again — is filed as ever.
    droppedLately.push({ holdId: holdIdOf(h), id: h.id, at: now, names: names, dropoff: end,
                         with: ids.slice() });
  });
  while (droppedLately.length > DROPPED_MAX) droppedLately.shift();
}

// The names an order in the car is known by, as droppedKeep keeps them.
function heldNames(h, stops) {
  var names = [];
  var filed = h.fields && h.fields.customer;
  if (filed && typeof filed.value === 'string') names.push(filed.value);
  var at = planAtOf(stops, h);
  if (at !== null && stops[at] && stops[at].name) names.push(stops[at].name);
  (Array.isArray(h.drops) ? h.drops : []).forEach(function (x) {
    if (x && typeof x.name === 'string') names.push(x.name);
  });
  return names;
}

/* The dropped order an unprompted door `d` is, {g, watch, by}, or null. */
function doorOfDropped(d, orders, now) {
  if (!d || d.asked !== false || typeof d.line !== 'string' || !droppedLately.length) return null;
  // With nothing in the car there is no order to keep the door off, and
  // orders[0] is no order to read a planner off: a throw here lands in the
  // handler that parses the scanner's stdout and the panel never hears the
  // address (test_stacking, "the panel is still told ... nothing in the car").
  if (!orders || !orders.length) return null;
  var name = d.stop && typeof d.stop.name === 'string' ? d.stop.name : null;
  var stops = plannerStopsOf(orders[0]) || [];
  var held = orders.some(function (h) {
    return (name && heldNames(h, stops).some(function (n) { return Assemble.sameCustomer(n, name); }))
      || (typeof h.dropoff === 'string' && Assemble.sameStreet(h.dropoff, d.line));
  });
  if (held) return null;
  for (var i = droppedLately.length - 1; i >= 0; i--) {
    var g = droppedLately[i];
    if (now - g.at > DROPPED_KEEP_MS) continue;
    if (orders.length && !orders.some(function (h) { return g.with.indexOf(holdIdOf(h)) !== -1; })) {
      continue;
    }
    var watch = finishing.filter(function (w) { return w.holdId === g.holdId; })[0] || null;
    if (name && g.names.some(function (n) { return Assemble.sameCustomer(n, name); })) {
      return { g: g, watch: watch, by: 'name' };
    }
    if (watch && g.dropoff && Assemble.sameStreet(g.dropoff, d.line)) {
      return { g: g, watch: watch, by: 'street' };
    }
  }
  return null;
}

/* A watched order's door, read after its press: kept on the watch (`door`)
 * and, where the watch has no door to finish at, searched in the order's own
 * disc (`disc`, kept at the press) by the held end's chain (earlyDoor); a
 * door found makes it a 'door' watch, finished by the door rule. */
function watchDoor(hit, d) {
  var w = hit && hit.watch;
  if (!w) return;
  w.door = d.line;
  saveFinishing();
  if (w.to.kind === 'door' || !w.disc) return;
  earlyDoor(d.line, w.disc, true, function (r) {
    var now = finishing.filter(function (x) { return x.holdId === w.holdId; })[0];
    if (!now || now.door !== d.line || now.to.kind === 'door' || !r || !r.at) return;
    now.to = { kind: 'door', lat: r.at.lat, lon: r.at.lon, from: 'read' };
    delete finishLive[now.holdId];
    saveFinishing();
  });
}

/* One sighting, counted by its screen type (rpi/scan_pi.py's emit_sighting;
 * the types are offer_parser.SCREENS). A run tally on the scanner's health
 * block of /api/status, `screens`, kept like `fell` and `wedged` for the life
 * of this process: how many of each screen the rig has seen since the server
 * started is the question, and a count that reset with each scanner restart
 * would answer a different one. Nothing else is read off the line — not its
 * stops, not its address, not its app — and nothing is stored. A type that is
 * not a short word is counted as 'unknown', never dropped, so a malformed
 * line still shows as a sighting. */
function countSighting(s) {
  var type = s && typeof s.screen === 'string' && /^[A-Za-z.]{1,40}$/.test(s.screen)
    ? s.screen : 'unknown';
  scanner.screens[type] = (scanner.screens[type] || 0) + 1;
}

/* The orders being carried right now, first-taken first. One past its own
 * clock is put down here (written, and the scanner told, and a drop row
 * journaled: see expiredRows); one with no stated time is kept on the list and
 * never counted, as the slot kept it.
 *
 * Asked on every beat, so the filter is all an ordinary call pays: the write
 * below runs only on the call that finds an order gone, and that call is once
 * per order, because the same call takes the order off the list. */
function heldOrders(now) {
  var gone = scanner.held.filter(function (h) {
    var ends = holdEnds(h);
    return ends !== null && now > ends;
  });
  if (gone.length) {
    setHeld(scanner.held.filter(function (h) { return gone.indexOf(h) === -1; }));
    expiredRows(gone);
  }
  return scanner.held.filter(function (h) { return holdEnds(h) !== null; });
}

/* A journal row about an order in the car — a Took's mark, a drop of any
 * kind — saying so when that order is an Uber add-on: `addon: true`, and
 * `addonTo`, the holdId of the trip's root it was taken onto (tripOf), when
 * there was one. Ids only: the root's own row says the rest. Nothing is added
 * for an ordinary order, so its rows are the shape they always were, and a
 * reader of the journal can tell an add-on's drop from a replaced order's. */
function asAddOnRow(row, h) {
  if (h && h.addOn) {
    row.addon = true;
    if (typeof h.of === 'string' && h.of) row.addonTo = h.of;
  }
  return row;
}

/* A drop row for each order put down by its own clock, `by: 'expiry'`.
 *
 * Before this an expiry wrote nothing, so the shift report (tools/) read an
 * order that ran out exactly as it read one the server lost — "no end" — and
 * the two are different faults. The row is DATED AT holdEnds, the moment the
 * server stopped counting the order, not at the call that noticed: that call
 * is the next beat or request, and after a restart it is the boot, possibly
 * hours later. `seq` is the same moment, so the sync keys one expiry as one
 * row.
 *
 * ONCE PER ORDER, including across a restart, because of the order of the two
 * writes: the list (holding.json) is rewritten first, synchronously, by
 * setHeld in heldOrders, and the row is appended after. An order found
 * already expired at boot is still on the file, so loadHolding's heldOrders
 * finds it gone and this writes its row then; the file it rewrites no longer
 * names it, so the next boot does not write it again. The writes the other way
 * round would write the row twice after a power cut between them; this way
 * round loses it in that window instead, which is the cost appendLines already
 * names for a power cut, and an append that fails is said like any other.
 *
 * `acceptedAt` as the other drop rows carry it. Its `at - acceptedAt` is the
 * card's own minutes, half again, plus the grace — the card again, not a
 * measurement — and the shift report says so rather than timing it. */
function expiredRows(gone) {
  var rows = gone.map(function (h) {
    var ends = holdEnds(h);
    return JSON.stringify(asAddOnRow(withOutcome({ v: 1, kind: 'drop', at: ends, id: h.id,
                                                   seq: ends, acceptedAt: h.acceptedAt,
                                                   by: 'expiry' }, h), h)) + '\n'
      // ...and its record, ended at the same moment (orderRow).
      + orderLine(orderRow(h, 'expiry', ends));
  });
  appendLines(rows.join(''), function (err) {
    if (err) console.error('journal: could not record an expiry: ' + err.message);
  });
}

/* The first-taken order being carried, or null: what every one-order answer
 * on this server is about — the stack line, the pair row's `held`, the panel's
 * in-car line. */
function holding(now) {
  var list = heldOrders(now);
  return list.length ? list[0] : null;
}

/* The order named `id` (holdIdOf) among those carried now, or null. */
function heldById(id, now) {
  var list = heldOrders(now);
  for (var i = 0; i < list.length; i++) if (holdIdOf(list[i]) === id) return list[i];
  return null;
}

/* ---------- two orders in the car: whose address, and the chooser -----------
 *
 * Stage 5, with carrying two on (carryTwo). The safeguard the owner put in
 * place of AUDITS.md's refused rival-card guard: with two orders held, an
 * address read off the screen is filed onto one of them only when a POSITIVE
 * cue says which (Assemble.attribute: the app, the Took, the store, the
 * deadline, the list growing, elimination on a list seen whole). With none:
 *
 *   - a ⌖ press opens the CHOOSER on the panel — a sheet over the verdict pane,
 *     not a control on the bar — and nothing is filed unless the driver picks
 *     a row. It closes after CHOOSER_MS (10 s) with nothing filed;
 *   - an unprompted sighting waits in the assembler's pool (Assemble.park),
 *     unwritten, and the panel says how many are waiting ("2 dropoffs read ·
 *     whose?"), until a later read gives it a cue (retryPool) or one of the
 *     two orders leaves the car and it is dropped. One the hard rules leave
 *     to no order (`nobody`) is not parked: no later cue can give it one.
 *
 * With carrying two off, nothing here changes what is filed between ORDERS:
 * whoseDropoff only works out what attribution WOULD have said, over the order
 * in the car and the one a Took last replaced while its clock still runs
 * (`shadows`), and that goes on the mark or tally row this already writes, as
 * `would`. What it does change, on and off alike, is a ⌖ press with one order
 * in the car and another card being screened: the order against the card,
 * by a cue or the chooser (pressBetween). */
var CHOOSER_MS = envNumber('CHOOSER_MS', 10000);
var choosing = null;
var chooseSeq = 0;
// The orders a Took replaced with carrying two off, while their own clock
// runs: memory only, for `would` and nothing else.
var shadows = [];

function shadowsNow(now) {
  shadows = shadows.filter(function (h) {
    var e = holdEnds(h);
    return e !== null && now <= e;
  });
  return shadows;
}

/* {stop, order, cue, would, store} for one address arriving — `store` when it
 * is a press off Uber's navigation to a store, which nobody is given — and
 * `order` undefined to leave dropoffArrived's own choice (the first-taken)
 * alone, an order to file onto that one, or null for none — and so the card being screened, where
 * Assemble.dropoff gives it one; `stop` when nothing is to be filed at all.
 * `force` is a decision already made — the chooser's row, or the pool's cue —
 * and is taken as it is. */
function whoseDropoff(read, force, now) {
  var d = read.dropoff;
  var out = { stop: false, order: undefined, cue: null, would: null };
  if (force) {
    out.order = force.order || null;
    out.cue = force.cue || null;
    return out;
  }
  if (!d || typeof d.line !== 'string') return out;
  // A PRESS over Uber's navigation to a store (uber.pickupNav) is nobody's
  // dropoff (Assemble.dropoff, rule 5; the owner, 17 Oct): not the order's in
  // the car, not the card's being screened. So no cue is looked for and no
  // chooser opened over it — it opened when a card was on the slot, and
  // "This card" filed the store's address onto the card — and it goes on to
  // Assemble.dropoff, which refuses it for whoever it would have gone to, and
  // the panel is told at once (dropoffArrived). `store` says so there.
  if (d.asked !== false && Assemble.storeScreen(null, d)) {
    out.store = true;
    return out;
  }
  var orders = heldOrders(now);
  // ...and a door of an order already put down is that order's: to its
  // finishing watch, and onto nobody in the car (doorOfDropped).
  var gone = doorOfDropped(d, orders, now);
  if (gone) {
    console.log('dropoff seen is a dropped order\'s door (' + gone.by + '): not filed'
                + (gone.watch ? ', given to its finishing watch' : ''));
    watchDoor(gone, d);
    out.stop = true;
    out.dropped = gone.g.holdId;
    return out;
  }
  if (!carryingTwo(now)) {
    if (!orders.length) return out;
    var w = Assemble.attribute(assembly, shadowsNow(now).concat(orders), d);
    out.would = { cue: w.cue, held: w.order ? holdIdOf(w.order) : null };
    // ...and a press with a card being screened: the order in the car, the
    // first-taken, against that card (pressBetween).
    return pressBetween(out, d, orders[0], now);
  }
  if (orders.length < 2) {
    if (orders.length) {
      out.cue = 'only';
      return pressBetween(out, d, orders[0], now);
    }
    return out;
  }
  // Two orders and a press while a card is being screened that it could
  // belong to (Assemble.cardCandidate): the card's on the card's own place
  // popup, as pressBetween has it with one order; and otherwise no order is
  // given it by the hard rules alone — `only` — but on a cue that names it,
  // or the chooser asks: ①, ②, This card, Neither.
  var screened = d.asked !== false
    && Assemble.cardCandidate(orders, screeningCard(now), d);
  if (screened && Assemble.ownPopup(screeningCard(now), d)) {
    out.order = null;
    out.cue = 'popup';
    return out;
  }
  var a = Assemble.attribute(assembly, orders, d, screened ? { card: true } : null);
  if (a.order) {
    out.order = a.order;
    out.cue = a.cue;
    return out;
  }
  out.stop = true;
  if (d.asked !== false) {
    console.log('dropoff read with two orders in the car, ' + a.why + ': the chooser is open');
    openChooser('scan', d, orders, now);
  } else if (a.why === 'nobody') {
    // ...not one an order in the car can own at all: another app's screen, or
    // a read from before both Tooks. The pool is for an address a LATER cue
    // may decide, and no cue moves the hard rules — retryUnowned asks the
    // same two orders the same question — so parked it said "1 dropoff read ·
    // whose?" until one of them left the car. Measured at f80d0c2: two
    // DoorDash orders held, an Uber navigation screen read unprompted, and
    // `unowned: 1` on /api/status for as long as both were carried.
    console.log('dropoff seen with two orders in the car, nobody\'s: not kept');
  } else {
    console.log('dropoff seen with two orders in the car, ' + a.why + ': waiting for a cue');
    Assemble.park(assembly, d, orders);
    broadcast({ unowned: Assemble.unowned(assembly) });
  }
  // ...and a cue that fitted both may yet be broken on the map.
  if (a.why === 'tie') discBreak(d, orders, a.ties[0]);
  return out;
}

/* A ⌖ press with ONE order in the car and another card being screened
 * (screeningCard): whose it is, the order's or the card's, is decided on a cue
 * the screen gave (Assemble.pressBetween) — the card's own place popup, or
 * the order's navigation or Trip Planner read since its Took — and otherwise
 * by the driver, from the chooser: rows ①, "this card" and Neither, filing
 * nothing unless one is picked, closing after CHOOSER_MS, a late answer
 * refused. With carrying two off as well as on. AUDITS.md's Open entry on
 * the ⌖ button while an order is in the car: measured at b337a44 against
 * this server, a press here replaced the held order's end whatever the
 * screen showed. `out` is whoseDropoff's, given back with the decision on it:
 * `order` null for the card (dropoffArrived then files it there, as a
 * screening press), the order for the order, or `stop` with the chooser
 * open. Nothing changes for a sighting, with no card, or over the order's own
 * card. */
function pressBetween(out, d, held, now) {
  var said = Assemble.pressBetween(held, screeningCard(now), d);
  if (!said) return out;
  if (said.to === 'card') {
    out.order = null;
    out.cue = said.cue;
  } else if (said.to === 'hold') {
    out.order = held;
    out.cue = said.cue;
  } else {
    out.stop = true;
    console.log('dropoff read with an order in the car and a card on the slot, '
                + said.why + ': the chooser is open');
    openChooser('scan', d, [held], now);
  }
  return out;
}

/* The tie-break, and only that (Assemble.attribute): a cue fitted both orders
 * and none fitted one. The address is searched on the NucBox inside each
 * order's card disc, by the rule the held end is pinned by (searchPlan's
 * street, pickInDisc, a door — hasDoor); found at door level inside EXACTLY
 * ONE of them, it is that order's, filed under the cue that tied, and the
 * chooser it was waiting in closes — or it leaves the pool. Found in both,
 * in neither, no NucBox, no door: nothing changes, and the driver's chooser
 * or the pool stand as they were. The public geocoder is never asked. */
function discBreak(d, orders, cue) {
  if (!NBX.search) return;
  var plan = MV.searchPlan(d.line);
  if (!plan || plan.kind !== 'street' || !plan.door) return;
  var term = nbxTerm(plan.street);
  if (!term) return;
  var inside = [];
  var left = orders.length;
  var one = function () {
    left -= 1;
    if (left > 0 || inside.length !== 1) return;
    var o = heldById(holdIdOf(inside[0]), Date.now());
    if (!o) return;
    if (choosing && choosing.d === d) {
      choosing = null;
      broadcast({ chooser: null });
    } else if (!Assemble.unpark(assembly, d.line)) {
      return;
    }
    console.log('dropoff found inside one card\'s reach only: filed by ' + cue);
    var said = { dropoff: d, at: Date.now() };
    dropoffArrived(said, { order: o, cue: cue });
    if (said.dropoff) broadcast(said);
    broadcast({ unowned: Assemble.unowned(assembly) });
  };
  orders.forEach(function (o) {
    var disc = heldDisc(o);
    if (!disc) return one();
    var target = nbxSearchTarget('street', term, MV.discBox(disc));
    var take = function (out) {
      var res = MV.pickInDisc(out.hits, disc, plan, out.cutAt);
      if (res.at && MV.hasDoor(res.at, plan.house)) inside.push(o);
      one();
    };
    if (nbxCache.has(target)) return take(nbxCache.get(target));
    nbxAsk(target, function (err, body) {
      if (err || !Array.isArray(body)) return one();
      var out = nbxHits(body);
      nbxRemember(target, out);
      take(out);
    });
  });
}

/* The chooser, opened over the ⌖ press it answers: a row for each order in
 * the car, and — while a card is being screened (screeningCard) that is not
 * one of them — that card as a row of its own, since the press may have been
 * about it. "Neither" is the panel's own row. One at a time: a second press
 * replaces the first's. Said to every panel on the stream. */
function openChooser(kind, d, orders, now) {
  var card = screeningCard(now);
  choosing = { id: 'choose-' + now + '-' + (++chooseSeq), kind: kind, d: d,
               among: orders.map(holdIdOf),
               // ...not a card that IS one of the orders in the car: the
               // last Took's own card is usually still the one on the slot.
               card: card && !card.heldCard
                 && !orders.some(function (o) { return o.id === card.id; }) ? card.id : null,
               until: now + CHOOSER_MS };
  broadcast({ chooser: chooserForPanel(now) });
}

/* The open chooser as the panel draws it, or null: its rows ① and ② with each
 * order's pay and end (null where none is filed — the panel says "?"), the
 * card row, the address it is about, and how long it has left. */
function chooserForPanel(now) {
  var c = choosing;
  if (!c || now > c.until) return null;
  var rows = [];
  heldOrders(now).forEach(function (o, i) {
    if (c.among.indexOf(holdIdOf(o)) === -1) return;
    rows.push({ pick: holdIdOf(o), n: i + 1, pay: numOrNull(o.pay), end: o.dropoff || null });
  });
  var card = c.card && scanner.offer && scanner.offer.id === c.card
    ? { pick: 'card', pay: numOrNull(scanner.offer.pay) } : null;
  return { id: c.id, kind: c.kind, line: c.d.line, rows: rows, card: card,
           closesInMs: c.until - now };
}

/* The addresses in the pool asked again (Assemble.retryUnowned), and every one
 * a cue now decides filed through the one road, with that cue. Called after a
 * sighting, an address filed, a Took and a Drop. With carrying two off there
 * is no pool. */
function retryPool() {
  if (!carryingTwo(Date.now())) return;
  var before = Assemble.unowned(assembly);
  var found = Assemble.retryUnowned(assembly, heldOrders(Date.now()));
  found.forEach(function (f) {
    var said = { dropoff: f.d, at: Date.now() };
    dropoffArrived(said, { order: f.order, cue: f.cue });
    if (said.dropoff) broadcast(said);
  });
  if (found.length || Assemble.unowned(assembly) !== before) {
    broadcast({ unowned: Assemble.unowned(assembly) });
  }
}

/* The planner the order in the car keeps, asked for the ends the screen has
 * not filed (Assemble.heldPlanEnds: the door on an order's own card street,
 * exactly one, nobody else's), and each one found filed through the one road
 * with cue 'cardStreet', as the pool's are (retryPool). Then, when every order
 * of the planner's app has an end the screen filed, the planner's 'dropoffs'
 * — "N dropoffs: end not guessed" on the panel — is said no longer, on the
 * hold and on the line about to be broadcast: it was true of no order in the
 * car. On 31 Oct, 21:46, it stood beside two ends for a whole delivery, one
 * filed and one that this now files.
 *
 * With two orders or more held, carrying two on or off: an add-on joins its
 * trip both ways (placeTook), and it is an add-on's end this was written
 * for. A forced filing skips whoseDropoff's cues and chooser (force), so it
 * is as strong as the evidence heldPlanEnds asked for and no stronger — and
 * an open chooser over the same door is closed, as discBreak closes it: the
 * question it asked has been answered. `planner` is the line as read,
 * `page` its sighting (Assemble.pageOf), for the app; `now` the line's
 * arrival. */
function heldPlanFiled(held, planner, page, now) {
  if (!held.planner) return;
  var at = typeof planner.at === 'number' ? planner.at : now;
  var app = page && page.app ? page.app : 'uber';
  // ONE Took: the planner the hold keeps is its route, every stop
  // (heldTrip; the owner's decision of Nov 2026), and "end not guessed" —
  // 'dropoffs' or 'list' — is then true of no order in the car.
  if (heldTripFiled(at, app, now) && held.planner
      && (held.planner.unfiled === 'dropoffs' || held.planner.unfiled === 'list')) {
    held.planner.unfiled = null;
    planner.unfiled = null;
  }
  var orders = heldOrders(now);
  if (orders.length < 2 || !held.planner) return;
  // ...and with two Tooks, each order's door by its time first (dueFiled),
  // then by its card's street.
  dueFiled(at, app, now);
  orders = heldOrders(Date.now());
  var ends = Assemble.heldPlanEnds(orders, held.planner.stops, { app: app, at: at });
  ends.files.forEach(function (f) {
    if (choosing && Assemble.sameStreet(choosing.d && choosing.d.line, f.d.line)) {
      choosing = null;
      broadcast({ chooser: null });
    }
    console.log('planner door on one order\'s card street only: filed by ' + f.cue);
    var said = { dropoff: f.d, at: Date.now() };
    dropoffArrived(said, { order: f.order, cue: f.cue });
    if (said.dropoff) broadcast(said);
  });
  // (Asked again, the filings made: one the road refused leaves its order
  // without an end, and the planner's reason stands for it.)
  if (ends.files.length) {
    ends = Assemble.heldPlanEnds(heldOrders(Date.now()), held.planner.stops,
                                 { app: app, at: at });
  }
  if (ends.settled && held.planner && held.planner.unfiled === 'dropoffs') {
    held.planner.unfiled = null;
    planner.unfiled = null;
  }
}

/* ONE Took and its planner: the trip's every door, the last its end
 * (Assemble.heldTrip), filed through the one road as a batch, forced onto
 * that order with cue 'route' — again only when the end or the doors changed,
 * so a stop read on a later page joins the route and a delivered stop the
 * list no longer keeps leaves it. Map view routes car, pickups, every door
 * and the end (MV.heldDrops); the panel says "3 drops". Off under lite,
 * which has no planner flow and no map. True when the order of the app has a
 * batch of doors on it now. `at` the planner read's time, `app` its app. */
function heldTripFiled(at, app, now) {
  if (LITE) return false;
  var held = holding(now);
  if (!held || !held.planner) return false;
  var orders = heldOrders(now);
  var trip = Assemble.heldTrip(orders, held.planner.stops, { app: app, at: at, st: assembly });
  if (trip.d) {
    console.log('trip planner: one Took, ' + trip.d.batch.drops.length
                + ' dropoffs routed as its trip');
    var said = { dropoff: trip.d, at: Date.now() };
    dropoffArrived(said, { order: trip.order, cue: 'route' });
    if (said.dropoff) broadcast(said);
  }
  var mine = heldOrders(Date.now()).filter(function (o) { return !o.app || o.app === app; });
  return mine.length === 1 && batchDrops(mine[0]) !== null;
}

/* Two Tooks or more on one planner: each order's door by its time
 * (Assemble.dueEnds, readings kept off every planner sighting since the
 * Took), filed through the one road with cue 'time', as the card's street
 * files (heldPlanFiled). Asked after a planner line merges and after each
 * planner sighting, which may bring the time that decides. What it said for
 * each order is kept for a snap's searches.json (`drop`). Off under lite. */
function dueFiled(at, app, now) {
  if (LITE) return;
  var held = holding(now);
  if (!held || !held.planner) return;
  var orders = heldOrders(now);
  if (orders.length < 2) return;
  var due = Assemble.dueEnds(assembly, orders, held.planner.stops, { app: app, at: at });
  due.notes.forEach(function (n) {
    memoSafe(function () {
      memoOrder(holdIdOf(n.order)).drop = { at: Date.now(), cue: n.line ? 'time' : null,
                                            line: n.line, why: n.why };
    });
  });
  due.files.forEach(function (f) {
    if (choosing && Assemble.sameStreet(choosing.d && choosing.d.line, f.d.line)) {
      choosing = null;
      broadcast({ chooser: null });
    }
    console.log('planner door due when one order is: filed by ' + f.cue);
    var said = { dropoff: f.d, at: Date.now() };
    dropoffArrived(said, { order: f.order, cue: f.cue });
    if (said.dropoff) broadcast(said);
  });
}

/* A Trip Planner's pickups, each marked with the order it is for (`of`),
 * when the assembler's own cues decide one (Assemble.attribute): the app —
 * Uber's planner is no DoorDash order's — the Took — a read older than an
 * order's Took is not that order's — and the store the stop names against
 * each card's pickup (MV.plannerName, less the icon's letters). Never the
 * deadline, growth or elimination, which are about a dropoff. Map view
 * numbers that pin P1 or P2, and a held pickup is filed, pinned and visited
 * under that order (pickupOwner). Two orders from one store, or no cue,
 * leave it no order's: a plain P, and nothing ever marked of it. With one
 * order there is nothing to decide. `page` is the read's (Assemble.pageOf),
 * for its app; `at` the read's own time. */
function ownPickups(stops, now, page, at) {
  var orders = heldOrders(now);
  stops.forEach(function (st) { if (st) delete st.of; });
  if (!carryingTwo(now) || orders.length < 2) return;
  stops.forEach(function (st) {
    if (!st || st.kind !== 'pickup') return;
    var a = Assemble.attribute(assembly, orders, {
      app: page && page.app ? page.app : null,
      at: typeof at === 'number' ? at : null,
      store: MV.plannerName(st.name) || null });
    if (a.order) st.of = holdIdOf(a.order);
  });
}

/* Where a Took puts its order, and what it puts down. Returns {replaced,
 * added, putDownPay}: `replaced` the orders put down, each to have its drop row
 * `by: 'replaced'` (an empty list for none).
 *
 * Both ways, first:
 *   - the same card id again is a Took pressed twice: replaced in place, no
 *     drop row, as before;
 *   - an ADD-ON card (isAddOnCard: the parser's `addon`, "+ $9.50" over "+8
 *     min (+1.3 mi)", or Uber's screen `uber.addon`) with an Uber order in the
 *     car JOINS that order's trip (addOnBase, tripOf): held beside it, no
 *     drop row, no cap — the trip is one order to every cap — and it runs no
 *     shorter than the trip does (holdEnds). The owner's decision of 17 Oct
 *     2026; see "a trip" above maxHeld. With no Uber order in the car it is
 *     taken as any other card is, below, on its own clock.
 *
 * Carrying two off: the trip in the car, as Stage 4 had the order — the Took
 * replaces it, every order of it (and they are kept as shadows for `would`).
 * With two trips in the car already, it replaces the first-taken, and the
 * other stays until its own end: the flag going off never puts down an order
 * it held.
 *
 * Carrying two on:
 *   - a RE-OFFER of an order in the car — same miles, card minutes and both
 *     ends, a different pay, inside HELD_CARD_MS of that order's Took
 *     (Assemble.reOffer) — replaces it, `by: 'replaced'`;
 *   - anything else is ADDED, and a Took past MAX_HELD trips puts down the
 *     trip whose clock ends soonest (tripEnds), every order of it, `by:
 *     'replaced'`, and the panel says its pay.
 * A DoorDash card for two orders ("Drop off 2 orders") is one card and one
 * Took, so one order here: nothing counts its stops. */
function placeTook(took, marked, inCar, now) {
  // The order keeping the Trip Planner before this Took (holding(): the
  // first-taken), whose planner goes if the new order is another trip.
  var holder = inCar[0] && inCar[0].planner ? inCar[0] : null;
  var out = placeTookIn(took, marked, inCar, now);
  if (!out.replaced.some(function (o) { return o.id === took.id; })) plannerTook(holder, took);
  return out;
}

function placeTookIn(took, marked, inCar, now) {
  // `reoffer`: the order put down because this card is ITS card offered again
  // (Assemble.reOffer), else null. Its drop row says so (markRoute), so the
  // fold can tell one job paid once from two jobs (supersededBy).
  var out = { replaced: [], added: false, putDownPay: null, reoffer: null };
  var same = inCar.filter(function (o) { return o.id === took.id; })[0] || null;
  var base = null;
  if (isAddOnCard(marked)) {
    took.addOn = true;
    // Never onto itself: a Took pressed twice on the add-on is `same`.
    base = addOnBase(inCar.filter(function (o) { return o !== same; }));
    if (base) {
      took.of = tripOf(base);
      // The trip's end: the order taken last on it, as every order of the
      // trip taken after the first outlives the one before it (holdEnds).
      took.ofEnds = holdEnds(base);
    }
  }
  // ...and anything else, where the orders it is held beside end (afterOf),
  // for its card's search — the ones that STAY in the car, never one this
  // Took replaces. `placed` is setHeld for every branch but the add-on's.
  var placed = function (list) {
    if (!took.addOn) setAfter(took, list.filter(function (o) { return o !== took; }));
    setHeld(list);
  };
  if (same) {
    placed(inCar.map(function (o) { return o === same ? took : o; }));
    return out;
  }
  if (base) {
    out.added = true;
    setHeld(inCar.concat([took]));
    return out;
  }
  if (!carryTwo()) {
    // Any other Took replaces the first-taken trip, with a drop row for each
    // of its orders — and every OTHER trip in the car stays, until its own
    // clock or Drop. With two held and the flag read off (turned off
    // mid-shift, or two restored from holding.json) this kept the Took alone:
    // the second order left the car with no row, and nothing said it had.
    // Measured at f80d0c2: two orders restored at boot, carrying two off, one
    // Took — holding.json named only the new order and the journal had a drop
    // row for the first alone.
    var first = inCar.length ? tripOf(inCar[0]) : null;
    var before = inCar.filter(function (o) { return tripOf(o) === first; });
    if (before.length) {
      out.replaced = before;
      shadows = before.slice();
      // The hold is the same either way; only the drop row is told. With
      // carrying two off a replaced trip is ordinarily one that finished
      // without a Drop, and both are counted, rightly. The re-offer rule is
      // strict (both ends read and the same, the same miles and minutes, a
      // new pay, inside HELD_CARD_MS of the Took), so a match here is the
      // same job sent again, not a second job.
      out.reoffer = before.filter(function (o) {
        return Assemble.reOffer(o, marked, now, HELD_CARD_MS);
      })[0] || null;
    }
    placed(inCar.filter(function (o) { return before.indexOf(o) === -1; }).concat([took]));
    return out;
  }
  var again = inCar.filter(function (o) {
    return Assemble.reOffer(o, marked, now, HELD_CARD_MS);
  })[0];
  if (again) {
    out.replaced = [again];
    out.reoffer = again;
    placed(inCar.map(function (o) { return o === again ? took : o; }));
    return out;
  }
  var list = inCar.concat([took]);
  if (tripsIn(list).length > maxHeld()) {
    var soonest = tripsIn(inCar).sort(function (a, b) {
      return tripEnds(inCar, a) - tripEnds(inCar, b);
    })[0];
    var gone = inCar.filter(function (o) { return tripOf(o) === soonest; });
    out.replaced = gone;
    // ...said by its pay: the trip's, every order of it.
    var pays = gone.map(function (o) { return numOrNull(o.pay); })
      .filter(function (p) { return p !== null; });
    out.putDownPay = pays.length
      ? Math.round(pays.reduce(function (a, b) { return a + b; }, 0) * 100) / 100 : null;
    list = list.filter(function (o) { return gone.indexOf(o) === -1; });
  }
  out.added = inCar.length >= 1;
  placed(list);
  return out;
}

/* Which orders one tap of Drop puts down with two in the car, or null for the
 * chooser: the one order whose pinned door the latest good fix is at (the
 * GPS drop's own arrival circle), else the one order the GPS has seen arrive.
 * Nothing else decides — not which was taken first, not which ends sooner. */
function dropDecides(orders, now) {
  var beat = scanner.beat;
  var f = beat && beat.gps && beat.gps.fix;
  if (f && f.gpsOk === true && typeof f.freshFor === 'number' && f.freshFor > 0
      && typeof f.lat === 'number' && typeof f.lon === 'number'
      && typeof f.gpsErr === 'number' && isFinite(f.gpsErr)) {
    var at = orders.filter(function (o) {
      var pin = heldEndPin(o);
      return pin && pinMetres(f, pin)
        <= ARRIVE_M + Math.min(f.gpsErr, ARRIVE_ERR_CAP_M);
    });
    if (at.length === 1) return at;
  }
  var arrived = orders.filter(function (o) { return !!o.arrivedAt; });
  return arrived.length === 1 ? arrived : null;
}

/* An address the scanner read, or one the assembler made off a planner's
 * sighting: decided by Assemble.dropoff, then written and said here. This was
 * the dropoff branch of the scanner's line handler, moved out unchanged in
 * what it writes, so both roads end in one place. `read` is the message the
 * stream will be sent: `read.dropoff` is deleted when nothing should be said,
 * and `read.holding` set when the hold took it. */
function dropoffArrived(read, force) {
  // The destination, read off the screen that comes AFTER the accept.
  //
  // It goes onto the order in the car and nowhere else. An offer card
  // does not name where a delivery ends - 106 of this driver's 604 cards
  // print "Customer dropoff" and no address - so `holding.dropoff` was
  // null on 18% of accepted jobs, which is what makes the stacking advice
  // silent on 39% of the pairs it is asked about.
  //
  // It also goes onto the CARD ON THE PANEL, when there is no order in
  // the car and there is a card.
  //
  // This paragraph used to say the opposite — "only when there IS an
  // order in the car... nothing here touches `scanner.offer`" — and the
  // reasoning behind it was sound for the flow it was written for. Read
  // with nothing held and no card up, this is an address belonging to no
  // job, and storing it would measure the next offer against wherever
  // the driver happened to be pointing the camera.
  //
  // What that missed is the driver's actual habit: "for doordash orders
  // I need to tap the customer drop off location to show the address
  // when screening". They reveal the address BEFORE deciding, because
  // where a job ends is half of whether it is worth taking. In that
  // moment there is no held order — and there is a card, with an id, on
  // the panel, which is not "wherever the camera happened to be
  // pointing". The guard that matters was never "an order is held", it
  // was "this address belongs to something identifiable".
  //
  // So: the held order first, because with one in the car that is the
  // stronger claim — every pair judged against it is nonsense without an
  // end. Otherwise the offer on the slot, and only while it is still the
  // card in front of the driver. With neither, nothing is stored, which
  // is exactly what happened before.
  //
  // ...except a PRESS with both there: an order in the car and another card
  // being screened. "The held order first" gave the press to the order
  // whatever the phone showed, and replaced the end it had — so a press is
  // now the order's or the card's on a cue the screen gave, or the
  // driver's pick from the chooser (whoseDropoff, pressBetween).
  //
  // Asked through holding(), never off `scanner.held` directly. That
  // field is the raw list; holding() is the question "is an order being
  // carried RIGHT NOW", and it is not the same question - an order whose
  // stated time has run out, plus half again, plus ten minutes, is
  // already forgotten by the panel and by the stack line. Reading the
  // slot here would attach the address to a job everything else has
  // given up on.
  // What the assembler decides about it, every rule in one place: whether it
  // goes onto the order in the car, onto the card being screened, or nowhere,
  // and from which rank. See Assemble.dropoff. Below is what is written and
  // said about the answer.
  //
  // A Trip Planner's lone dropoff off a list whose end was below the screen
  // (`singleCardOnly`, Assemble.plannerLoneDropoff) is filed only onto a held
  // order whose card was ONE order on ONE leg, and is otherwise dropped whole,
  // with this line in the log.
  var dNow = Date.now();
  var carrying = holding(dNow);
  // A batched trip's last door (Assemble.batchPlan) is for ONE order in the
  // car and no other shape: with two held — an add-on's trip, carrying two,
  // or two restored with the flag off — the planner's doors are two orders'
  // and are filed on cues (attribute), never as one order's batch. Dropped
  // whole, and not said.
  // ...except beside orders of another app only (the owner's snaps of 31
  // Oct): the batch is then the one order of its app's, as the assembler
  // decided it (Assemble.sameAppOrders), and attribute() files it by `app`.
  var batchMates = read.dropoff && read.dropoff.batch
    ? heldOrders(dNow).filter(function (o) {
      return !read.dropoff.app || !o.app || o.app === read.dropoff.app;
    }) : [];
  if (read.dropoff && read.dropoff.batch && batchMates.length !== 1) {
    delete read.dropoff;
    return;
  }
  // WHOSE IT IS, with two orders in the car (Stage 5): see whoseDropoff. It
  // names the order the rest of this function files onto, in place of the
  // first-taken, or says nothing is to be filed — the chooser is open, or the
  // address waits in the pool — and then nothing below runs. `cue` is how it
  // was decided, for the mark row; `would`, with carrying two off, is what
  // attribution would have decided, for the rows this already writes.
  var who = whoseDropoff(read, force, dNow);
  if (who.stop) {
    delete read.dropoff;
    return;
  }
  if (who.order !== undefined) carrying = who.order;
  var cue = who.cue;
  var would = who.would;
  var said = read.dropoff ? Assemble.dropoff(carrying, read.dropoff, screeningCard(dNow))
    : null;
  if (said && said.drop) {
    console.log('planner dropoff not filed: the list ran off the screen and '
                + 'the held card is not a single trip');
    delete read.dropoff;
  }
  if (read.dropoff && typeof read.dropoff.line === 'string') {
    // Whether the driver ASKED for this one, or the rig simply saw it.
    //
    // The scanner now reports an address off any screen that has one and
    // no payout, not only inside the window a button press opens — the
    // driver taps the dropoff pin on their phone, which is a screen
    // change the motion gate already reads, so the rig was looking
    // straight at it and throwing it away for want of a second action.
    //
    // The two are not the same claim. A press is the driver saying "this
    // screen is the destination", and it overrules what the card said.
    // An unprompted sighting is the rig filling in a blank: it may fill
    // one and may not overwrite one. Otherwise a navigation screen left
    // up between offers would quietly rewrite the destination of a card
    // that had named its own — a confidently wrong answer arrived at
    // without anybody asking a question.
    //
    // Missing means asked, so a scanner older than this field keeps the
    // behaviour it had.
    var wasAsked = said.asked;
    var kept = said.kept;
    // ...and whether an unasked one is LABEL-PROVEN: the screen printed
    // it under "Dropoff" in its own stop block (rpi/scan_pi.py, digest),
    // which the driver asked to be enough, with no ⌖, while their own
    // ✓ Took is in force. It may replace an end the CARD gave
    // (`dropoffScanned` false) — a door beats the card's corner or town
    // — and never one that came off the screen, pressed or seen.
    //
    // Two guards against a planner still up from the trip before. Seen
    // after the Took: `at` is the scanner's clock when it read the
    // screen, and a read older than the hold is not about it. And not
    // one of the hold's own planner pickups: a restaurant's door filed
    // as where the customer lives is the confidently wrong direction,
    // so that one is refused outright, blank or not.
    //
    // In Assemble.dropoff's words now: a press replaces anything; a label- or
    // planner-proven one replaces the card's end; one with no label fills a
    // blank; and nothing unprompted moves what the screen already said.
    // `fields` on the hold says which of them each value is.
    var labelled = said.labelled;
    if (said.to === 'hold') {
      // ...and the hold's `fields`, `dropoff` and `dropoffScanned` together;
      // a planner lone dropoff that files clears the planner's 'list'.
      Assemble.file(carrying, read.dropoff, said, assembly);
      // ...and how the order was chosen for this end, with two in the car
      // (`only`, a cue's name — 'cardStreet', 'elimination', ... — or
      // 'chooser'), for /api/status's `orders[].cue`; null with one.
      carrying.endCue = cue || null;
      // ...and into holding.json, which it reached only by way of the NucBox
      // search (armHeldEnd, searchHeldEnd's save) — so with NUCBOX_SEARCH
      // unset, a ⌖ end the driver pressed for lived in memory alone, and a
      // restart in the driveway brought the order back with the card's end.
      // Measured at f80d0c2: a ⌖ end filed and on the panel, holding.json
      // still holding the card's end, and /api/status saying the card's end
      // (`from: 'card'`) after a restart.
      saveHold(carrying);
      // ...and written down, which it was not.
      //
      // This is the case the button EXISTS for. An offer card does not
      // say where a delivery ends — Uber prints "Customer dropoff" and
      // the address only appears on the screen after the accept — so the
      // whole point is to capture it once the order is in the car. That
      // path updated process memory and nothing else.
      //
      // It reached disk only if another card happened to arrive before
      // the order ended, because the pairing row carries the held job's
      // dropoff. Finish a delivery with no offer in between, or end the
      // shift, or restart the server, and the address the driver had
      // deliberately captured was simply gone — off the offers page, off
      // the map, out of the stack line's reasoning, with nothing saying
      // it had ever been there.
      //
      // Its own mark, the same shape and the same `asked` bit as the
      // screening path writes, so the fold applies both by one rule.
      if (carrying.id) {
        appendLines(JSON.stringify({
          v: 1, kind: 'mark', at: Date.now(),
          id: carrying.id,
          dropoff: read.dropoff.line,
          asked: wasAsked,
          // Only on a label-proven one, so the fold can let it past the
          // card's own end as the live path just did. See the marks fold.
          labelled: labelled || undefined,
          // How the order was chosen, with carrying two on — `only`, a cue's
          // name, or `chooser` — and, with it off, what attribution would
          // have said ({cue, held}). Ids and a word: no address. See
          // whoseDropoff.
          cue: cue || undefined,
          would: would || undefined,
          // ...and a batched trip's (Assemble.batchPlan): that the end is
          // the last of `drops` doors on one card. A flag and a count, no
          // address beyond the end the row already names.
          batch: read.dropoff.batch ? true : undefined,
          drops: read.dropoff.batch ? read.dropoff.batch.drops.length : undefined
        }) + '\n', function (err) {
          // Said out loud for the same reason the screening branch says
          // it: a read-only SD card mid-shift is the classic Pi failure,
          // and the panel would otherwise go on confirming an address
          // that reached nothing.
          if (err) {
            console.error('journal: could not record a held dropoff: '
                          + err.message);
          }
        });
      }
    } else if (carrying) {
      // Held, already knows where it ends, and nobody asked. Nothing to
      // do — and nothing to say either, because the driver did not ask a
      // question to be answered.
    } else if (said.to === 'card') {
      // Onto the card being screened, and onto its journal row.
      //
      // In memory first, because the panel and the stack line read
      // `scanner.offer` and a destination that only reached the file
      // would be invisible until the page was reloaded. `dropoffScanned`
      // travels with it for the same reason it does on a held order: a
      // destination the rig READ off a navigation screen and one the
      // CARD stated are different degrees of evidence, and the row has
      // to be able to say which it is holding.
      Assemble.fileCard(scanner.offer, read.dropoff, said, cue);
      // ...and, decided over an order in the car (`cue`: the card's own
      // popup, or the chooser — pressBetween), the card goes to every panel
      // with the end it now holds, as a popup's does: the panel's chip for
      // an end from a press is the card's, and the card's reading that would
      // carry it is not coming while the phone shows the address. Not with
      // nothing held, where the screening press is answered as it was.
      if (cue) read.offer = scanner.offer;
      // ...and appended, as its own line naming the offer. The same
      // shape as a tick: the journal is append-only, so this is a note
      // ABOUT a row rather than an edit to it, and the copy at home
      // merges it by the same newest-wins rule as everything else.
      appendLines(JSON.stringify({
        v: 1, kind: 'mark', at: Date.now(),
        id: scanner.offer.id,
        dropoff: read.dropoff.line,
        // Whether the driver ASKED, carried onto the row rather than
        // being decided here and forgotten.
        //
        // The guard above is about the card on the slot AT THIS MOMENT;
        // the fold that applies this mark is about the row on disk,
        // which is merged newest-wins from every reading of that offer
        // and can carry a dropoff the in-memory card has since lost —
        // readings of one card differ, and `bestReading` borrows ends
        // from whichever one had them. Without this field the fold has
        // no way to tell a press from a sighting and overwrites either
        // way, which is a wrong destination written into an append-only
        // file that syncs to the NUC.
        //
        // Absent means asked, matching how the reading itself is read
        // above, so rows written before this field existed keep the
        // behaviour they were written under.
        asked: wasAsked,
        // ...and how it was given this card over the order(s) in the car:
        // `chooser` when the driver picked it, `popup` when the press read
        // the card's own place popup (whoseDropoff, pressBetween).
        cue: cue || undefined
      }) + '\n', function (err) {
        // Said out loud, because every other write to this file says so
        // and this one is a deliberate press the driver expects to be
        // kept. An SD card remounted read-only mid-shift is the classic
        // Pi failure — rpi/journal.py names it — and the panel would go
        // on confirming "Dropoff read as ..." off the stream, which is
        // broadcast whether or not the row landed. The address would
        // then be gone at the next restart with nothing anywhere having
        // mentioned it, while the pairing row written seconds earlier
        // logged ITS failure on the same file.
        if (err) {
          console.error('journal: could not record a dropoff: ' + err.message);
        }
      });
    }
    // What was read is said to the panel over the stream, which is
    // where it was always coming from: live.html listens for
    // `msg.dropoff.line` and shows it on the button. A driver who
    // presses this with nothing to attach an address to still sees what
    // was read, and that is what they need.
    //
    // ...but only if they PRESSED, or if it was kept.
    //
    // That distinction did not exist when this was written: every
    // dropoff message followed a press, so "say what was read" was
    // always an answer to a question somebody asked. Unprompted
    // sightings broke it. The branch above refuses to overwrite a
    // destination the card itself stated and says so — "nothing to say
    // either, because the driver did not ask a question to be answered"
    // — and then the stream said it anyway, because the broadcast is
    // outside all of this.
    //
    // What the driver saw: holding an order whose destination came off
    // the card, a navigation screen for somewhere else catches one read,
    // and the panel's ⌖ button turns green reading "Dropoff read as
    // <the other address>". It is not the held job's destination, it is
    // not on the record, and /api/status cannot correct it — the poll
    // only rewrites `destSaid` when the held order is `dropoffScanned`
    // or when there is no held order at all, and this is neither. It
    // stands until the order ends.
    //
    // A press still shows what was read even when nothing could be
    // attached to it, which is the case the paragraph above is about and
    // is deliberately unchanged.
    // One tally row per unprompted address that arrives while an order is
    // in the car. It changes nothing and is here to answer one question.
    //
    // AUDITS.md refuses a guard on this path twice — refusing an
    // unprompted address whenever a rival card had been read recently —
    // because measured, it discards the HELD job's own destination, and
    // permanently: `dropoff_said` in rpi/scan_pi.py is set on emit and
    // never cleared, so an address refused once is never volunteered
    // again for that delivery. The refusal is right, but it was argued
    // from a firing rate nobody has measured, and that is the wrong way
    // to leave it.
    //
    // The counters the reader already keeps cannot answer it.
    // `addressAsOffer` and `streetNoAddress` describe the FRAME — was
    // there a payout on it, was there a street with no address. The
    // question here is about ATTRIBUTION, and only this process knows
    // both halves of it: what is in the car, and what is on the slot.
    //
    // So: whether an order was carried (this row exists at all), which
    // one, which card the driver was actually looking at, and what was
    // done with the address. `slot !== held` on a row whose `kept` is
    // true is a screening tap that may have been filed onto the wrong
    // job — the population the guard would have been for. `kept` false
    // is the other half, the tap that was discarded because the held
    // order already knew where it was going, which is its own Open entry.
    //
    // NO ADDRESS ON THIS ROW, deliberately. It is a tally, not a record
    // of where anybody lives, and the journal syncs to a second machine.
    // Two ids and a boolean answer the question; the street does not.
    //
    // Cheap by construction: the reader emits an address only off a frame
    // with no payout and no merchant on it, and suppresses a repeat of a
    // line it has already said, so this is roughly once per distinct
    // address seen rather than once per frame.
    //
    // `id` is stamped from the clock the way the reader's `seen` rows
    // are, and carries the same caveat: two in one millisecond would be
    // one key to the sync and one of them would be dropped. The reader
    // cannot produce two distinct addresses that close together.
    //
    // A kind this build invented is safe on both the fold and the sync:
    // the fold skips kinds it does not know ("something newer than this
    // reader") and syncKey carries an unknown kind across on its id and
    // seq, which is what the pair rows' own comment there is about.
    if (said.tally) {
      var sightedAt = Date.now();
      var onSlot = screeningCard(sightedAt);
      appendLines(JSON.stringify({
        v: 1, kind: 'sighting', at: sightedAt,
        id: 'sighting-' + sightedAt, seq: 1,
        held: carrying.id || null,
        // Null when the slot holds nothing recent enough to be what the
        // driver is looking at — which is a different answer from "the
        // same card", and the count needs to tell those apart.
        slot: onSlot ? onSlot.id : null,
        kept: !!kept,
        // With carrying two off: what attribution would have said, {cue,
        // held}, ids only. With it on: how this order was chosen.
        would: would || undefined,
        cue: cue || undefined
      }) + '\n', function (err) {
        // Said out loud like every other write on this path. A tally that
        // silently stopped being written would be read months later as a
        // rate of zero, which is the one wrong answer it can give.
        if (err) {
          console.error('journal: could not record a dropoff sighting: '
                        + err.message);
        }
      });
    }
    if (!wasAsked && !kept) { delete read.dropoff; }
    // ...and a PRESS for the order in the car that was not kept, which is a
    // store's screen and nothing else (Assemble.dropoff, rule 5: a press
    // otherwise replaces anything). Said, because the driver asked — but NOT
    // as what was read. The panel turns ⌖ green over any `dropoff.line` and
    // titles it "Dropoff read as <line>", and on 17 Oct that line was the
    // store's town: a green button over an end the order did not have. So
    // the line goes and the refusal comes in its place — why, and the end
    // the order kept — on the shape a press that found nothing already has
    // (`found: false`, `asked`), so a panel from before this says "not read",
    // which is true of the order, and never green. No mark row: nothing was
    // filed.
    //
    // ...and a press off Uber's navigation to a store with NO order in the
    // car (whoseDropoff `store`): refused for the card being screened as for
    // a hold, and said the same way, with no order's end to name as kept.
    if (wasAsked && !kept && (carrying || who.store)) {
      console.log('dropoff press not filed: ' + said.why
                  + (carrying ? ', the order keeps its end' : ', nothing filed'));
      read.dropoff = { line: null, found: false, asked: true, refused: said.why,
                       kept: carrying ? (carrying.dropoff || null) : null, at: read.dropoff.at };
    }
    // ...and an address filed onto the order in the car goes to the
    // panel AS that order's end, not only as the button's words.
    //
    // The driver's report: "I accepted a delivery, it mapped the drop
    // off address but it did not hold those pins when it scanned a
    // doordash card." The page learned where a held order ends only
    // from a READING (withStack), so a ⌖ read after ✓ Took turned the
    // button green and put nothing on Map view; what the map was
    // showing was the accepted CARD's own dropoff, drawn as this card's
    // "and drop it here", and the next card took it off the glass with
    // the card it belonged to. Measured in rpi/test_dashboard.py's
    // stage 'the held end, from the press': after the ⌖ read the map
    // had the car and the pickup and no held pin.
    //
    // Only when it was kept on the HOLD: an address filed onto the card
    // being screened, or read with nothing to file it on, is not where
    // the order in the car is going.
    //
    // `holding` is the first-taken order, as on every message — with two in
    // the car the address may have gone onto the second, which `orders` says.
    if (kept && carrying) {
      read.holding = heldForPanel(holding(Date.now()));
      if (carryingTwo(Date.now())) read.orders = ordersForPanel(Date.now());
    }
    //
    // `scanner.dropoff` and `scanner.dropoffAt` were kept here for that
    // and are gone. They were written on every read and not one line in
    // this repository ever read them back — the comment above them said
    // "so the page can say what was read", which the page does, from the
    // stream, having never asked for these. State nothing consults is
    // not a store, it is a claim in a comment.
    //
    // The reload case they would have covered is covered by the two
    // fields that are real: a held order carries `dropoff` and
    // `dropoffScanned`, and since this change so does the card on the
    // slot, both of which /api/status already sends.
  }
  // A dropoff filed onto the hold above is searched for on the NucBox
  // (searchHeldEnd); a no-op when nothing new was filed.
  if (read.dropoff) heldOrders(Date.now()).forEach(armHeldEnd);
}

/* ---------- the held order's own card, back under a new id -----------------
 *
 * After ✓ Took the same card can come back onto the phone and be logged again
 * under a NEW id. The scanner's OfferLog kept one card's identity, so a card
 * paged away from and back to was a new offer as far as the journal could tell
 * (see the dupe-id note in the commit that added this). It now remembers the
 * last few cards and gives one back its id inside ninety seconds
 * (rpi/journal.py, RECENT_CARDS), which the offer line's own-id test answers;
 * a return it cannot recognise — after a restart, past the ninety seconds, an
 * address read differently — still arrives under a new id, and this is for
 * those. The server then judged it against the held
 * order as a second job: a pair row in the append-only journal and a stack
 * line on the panel, for one order measured against itself. Measured on the
 * 12 Oct shift: 9 cards were logged under two ids each, one of them the card
 * just taken, back 33 s after its last row; its pair row (19 s after the Took)
 * reads stack `warn` under a PASS headline.
 *
 * The same card here is the card the driver pressed Took on, figure for
 * figure: pay to the cent, the same miles and the same card minutes, and the
 * same pickup and dropoff wherever both readings carry one (case, commas and
 * spacing ignored). Uber's own re-offers that differ by a few cents ("Includes
 * expected tip" against "Guaranteed") are different offers and stay paired.
 * And only within HELD_CARD_MS of the press: the order is on its way after
 * that, and a card the same to the cent is a new one.
 *
 * Not an accept detector. Nothing is marked and nothing is put in the car:
 * the driver already said they took THIS card, and this only stops the rig
 * from asking them about it a second time. */
var HELD_CARD_MS = envNumber('HELD_CARD_MS', 3 * 60000);

/* The figures a card is recognised by, and the test itself: moved to the
 * assembler (Assemble.cardSeen, Assemble.heldOwnCard), which is handed the
 * window and what the slot already says. Kept under these names so the call
 * sites read as they did. */
function cardSeen(c, reading) {
  return Assemble.cardSeen(c, reading);
}

function heldOwnCard(held, card, now, reading) {
  return Assemble.heldOwnCard(held, card, now, reading, HELD_CARD_MS,
                              scanner.offer ? scanner.offer.heldCard : null);
}

/* ---------- the GPS drop: at the held order's door, then gone from it -------
 *
 * The driver's words: "It can be safe to assume I have completed the order if
 * I am at the customer's address." So the order in the car is put down, by
 * the same code Drop runs (putDown), once the car has been AT the held
 * order's end and has then LEFT it. Never while it is still there.
 *
 * Not an accept detector, and it presses nothing: it only ends a hold the
 * driver started with ✓ Took. It reads no silence — every step is a GPS fix
 * the gate passed. And it turns no distance into minutes: the hold still
 * expires on its own stated clock, this only ends it sooner, as Drop does.
 *
 * WHERE THE END IS comes from Map view's rule and nowhere else: this server
 * searches the NucBox for it by that rule as soon as the hold names a dropoff
 * (searchHeldEnd), and when the page pins the held end at DOOR level — searchPlan says the dropoff names a house
 * number, and the NucBox answer it chose carries that number (MV.hasDoor),
 * inside the held card's disc — it posts the pin to /api/held-end. The first
 * pin for a dropoff wins. A street or a town is never an end for this: a pin
 * a few hundred metres off is a drop at the wrong house or no drop at all,
 * and refusing is the cheap error — the timer and Drop still apply. With no
 * NucBox set and Map view never opened on that hold, there is no pin and
 * nothing here happens.
 *
 * The numbers, from a replay of the driver's real 12 Oct drive (385 min of
 * fixes, replayed outside the repo). Parked, the car's fixes
 * scattered 3.4 m from where it stood at the median, 22.7 m at p99 and
 * 34.7 m at worst, while the receiver's own error estimate read 27.6 m at the
 * median — about eight times the real scatter — and no parked fix was ever
 * past 75 m from its stop. So ARRIVE_M is 75 m plus the fix's error capped at
 * 25 (ARRIVE_ERR_CAP_M): 100 m at most, where it was 75 + the gate's 50 =
 * 125. What the cap does NOT do is keep the car's wait for the food from
 * arriving at a door near the restaurant. Replayed with a door placed round
 * each of the drive's three restaurant stops, eight directions each: 50 or
 * 75 m away it arrived 24 times of 24 at 125 m AND at 100 m; 100 m away, 1 of
 * 24 at 125 m and 0 at 100 m. A door at the restaurant would have put the
 * order down as the car left with the food, 21 and 43 min early on the two
 * orders whose wait came after the Took. The restaurant guard below
 * (pickupNearEnd) is what stops that, not the radius. (Re-run in the
 * verification pass; the first version of this paragraph had the 1 of 24 as
 * the 50-75 m doors at 100 m.)
 *
 * DWELL_S is 60 s inside. The drive held 53 still stops of 45 s or more; 60 s
 * removes 7 of them, and the real doors held the car inside for 184, 243 and
 * 794 s, so none is lost. Between counted fixes there may be no silence over
 * GAP_S (gps.py's own 20 s staleness line): at 30 mph a car crosses a 200 m
 * circle in 15 s, so driving past does not arrive; a crawl in stopped
 * traffic beside the door can, and is what to watch for. But a run of fixes
 * the GATE refused (err over 50 m, `rough`) is not silence: the replay had
 * runs of 21-45 s of them parked at a door, and resetting the dwell on them
 * delayed one drop. Such a run, up to REJECTED_GAP_S (60 s) and with good
 * fixes inside the circle on both sides of it, keeps the dwell; the time in
 * it does not count toward it. A stretch of no fixes at all still resets
 * after GAP_S.
 *
 * LEAVE_M is 300 m on TWO consecutive good fixes, unchanged: the replay found
 * no false departure with it. Settable for the suite, like HOLD_GRACE_MS. */
function envNumber(name, dflt) {
  var v = Number(process.env[name]);
  return (isFinite(v) && v >= 0 && process.env[name] !== undefined && process.env[name] !== '')
    ? v : dflt;
}
var ARRIVE_M = 75;            // plus the fix's own error, capped below
var ARRIVE_ERR_CAP_M = 25;    // so 100 m at most (the gate itself stops at 50)
var LEAVE_M = 300;
var LEAVE_FIXES = 2;
var DWELL_MS = envNumber('GPS_DWELL_MS', 60000);
var GAP_MS = envNumber('GPS_GAP_MS', 20000);
var REJECTED_GAP_MS = 60000;
// A door this close to one of the held order's pickups is not armed. See
// pickupNearEnd.
var PICKUP_GUARD_M = 150;
var PICKUP_PINS_MAX = 4;
// How long the panel says "dropped · left the dropoff" after one.
var GPS_DROP_SAID_MS = 60000;
// ...and "previous order put down" after a Took that replaced a hold.
var HELD_REPLACED_SAID_MS = 60000;
// ...and how long the panel offers to undo a Took that added a second order.
var UNDO_ADDED_MS = 5000;

// The live part of the arrival, which is not worth an SD write per fix: where
// the dwell started and the last fix counted; `skippedMs`, the time in
// gate-refused runs since then that does not count toward it; and
// `refusedFrom`/`refusedTo`/`silentMs`, the run of refused fixes since the
// last counted one (its first and last, and its longest stretch of nothing at
// all). `arrivedAt` and the pin ARE on the hold, and so in holding.json,
// because those are the facts a restart in the driveway must not forget.
//
// One per order, by holdId (`arrivals`): two orders in the car are two doors,
// and a dwell counted at one is not a dwell at the other. Memory only, as the
// one was; an order put down takes its own with it (forgetHoldsGone).
var arrivals = {};

function resetArrival(id) {
  if (!id) return null;
  arrivals[id] = freshArrival(id);
  return arrivals[id];
}

function arrivalOf(id) {
  return arrivals[id] || resetArrival(id);
}

/* A beat's fix as this file will count it, or null: the gate passed it, it is
 * still inside gps.py's staleness rule (`freshFor`, which a scanner older than
 * that field does not send — refused, not guessed), and it is a fix this file
 * has not already counted. Its time is the server's arrival less its age. */
function countableFix(beat, now, arrival) {
  var g = beat && beat.gps;
  var f = g && g.fix;
  if (!f) return null;
  if (f.gpsOk !== true) { refusedFix(f, now, arrival); return null; }
  if (typeof f.freshFor !== 'number' || !(f.freshFor > 0)) return null;
  if (typeof f.lat !== 'number' || typeof f.lon !== 'number'
      || !isFinite(f.lat) || !isFinite(f.lon)) return null;
  if (typeof f.gpsErr !== 'number' || !isFinite(f.gpsErr)) return null;
  var age = (typeof f.gpsAge === 'number' && isFinite(f.gpsAge) && f.gpsAge >= 0)
    ? f.gpsAge : null;
  if (age === null) return null;
  var at = now - age * 1000;
  if (arrival.lastFixAt !== null && at <= arrival.lastFixAt) return null;
  return { lat: f.lat, lon: f.lon, err: f.gpsErr, at: at };
}

/* A fix the gate refused as `rough` (err over FIX_ERR_MAX), kept only as a
 * time: it proves the receiver was still talking, so a run of them is not the
 * silence GAP_MS resets on. Its position is never used. Only a fresh one, and
 * only after a counted fix (the run is measured from it). */
function refusedFix(f, now, arrival) {
  if (f.gpsWhy !== 'rough' || arrival.lastFixAt === null) return;
  if (typeof f.freshFor !== 'number' || !(f.freshFor > 0)) return;
  if (typeof f.gpsAge !== 'number' || !isFinite(f.gpsAge) || f.gpsAge < 0) return;
  var at = now - f.gpsAge * 1000;
  var last = arrival.refusedTo === null ? arrival.lastFixAt : arrival.refusedTo;
  if (at <= last) return;
  arrival.silentMs = Math.max(arrival.silentMs, at - last);
  if (arrival.refusedFrom === null) arrival.refusedFrom = at;
  arrival.refusedTo = at;
}

/* The held end this file may arrive at, or null: a door-level pin made for
 * this hold and for the dropoff it still names (a ⌖ press can change it). */
function heldEndPin(h) {
  var p = h && h.endPin;
  if (!p || p.doorLevel !== true || p.dropoff !== h.dropoff) return null;
  return p;
}

/* The restaurant guard: whether one of the held orders' pickups, pinned by
 * Map view (/api/held-pickup), is within PICKUP_GUARD_M of its end. The 12 Oct
 * replay: a door 50-75 m from a restaurant the car waited at arrived there 24
 * times of 24, and would have dropped the order on leaving with the food,
 * 19-43 min early. A door that close is not armed at all — the timer and Drop
 * still end the order — and /api/status says why.
 *
 * EVERY order's pickups, not only this one's: with two in the car the car
 * waits at the second order's restaurant too, and a first order's door beside
 * it would arrive there the same way. With one order it is that order's. */
function pickupNearEnd(h, pin, list) {
  var picks = [];
  // `list` is the orders to read, heldOrders' by default; pinOutcome passes
  // the raw list, from inside setHeld, where heldOrders would write it again.
  (list || heldOrders(Date.now())).concat(h && scanner.held.indexOf(h) === -1 ? [h] : [])
    .forEach(function (o) {
      if (Array.isArray(o.pickupPins)) picks = picks.concat(o.pickupPins);
    });
  return picks.some(function (p) {
    return pinMetres(p, pin) <= PICKUP_GUARD_M;
  });
}

/* The customer guard: why an order's card does not let the GPS drop arm on
 * its pinned door, or null when it does. A card for more than one order
 * ("Drop off 2 orders", a batched Uber trip — scan_pi.says_multi_order) is
 * one Took and one hold with TWO customers' doors, and the pin is whichever
 * the ⌖ read: the car stops there and leaves for the second with the order
 * still half in the car. Measured at f80d0c2: a two-customer DoorDash card
 * held, its first customer's door pinned, the car stopped there and left, and
 * a drop row `by: 'gps'` put the order down. Only a card that SAYS one order
 * arms — `multiOrder: false`, as every offer line from a current scanner
 * carries — the rule Assemble.dropoff already keeps for a planner's lone
 * dropoff, and for the reason it gives: a card from a scanner too old to say
 * is no witness that there is one door. The timer and Drop still end it. */
function notOneCustomer(h) {
  var c = h && h.card;
  if (c && c.multiOrder === false) return null;
  return c && c.multiOrder === true ? 'two customers' : 'customer count unread';
}

/* ---------- the held end, searched for by this server --------------------
 *
 * The driver: GPS arrival should arm without opening Map view. So when the
 * hold's dropoff is set or changes (✓ Took with a card dropoff, ⌖ Scan, a
 * sighting filed onto the hold) and NUCBOX_SEARCH is set, this server asks
 * the NucBox the question Map view would — searchPlan's street, in discBox
 * round the HELD card's disc (discFor: its fix, its distance plus SLACK_MI),
 * chosen by pickInDisc (one answer, or every answer one place) — and keeps
 * the pin only when it is DOOR level: the dropoff names a house number and
 * the chosen answer carries it (hasDoor). Map view's own functions, so the
 * page and the server cannot keep two rules for "door level".
 *
 * ...and where the NucBox has the street and not the door ('nodoor') and the
 * phone printed a place for the stop (`dropoffPlace`), the place by its name
 * in the same disc: searchHeldPlace, the owner's decision of 17 Oct 2026, by
 * map-view.js pickPlace's rules, pinned `by: 'place'`.
 *
 * ...and before either, where the street AS PRINTED is not inside the card's
 * reach (MV.retryWanted), the door once more with the street's type word left
 * out (doorChain, MV.streetRetry: "1830 <Name> Creek Cts SW" asked
 * again as "1830 <Name> Creek SW", the 17 Oct evening snap), an answer kept
 * only at the same door on the same street (MV.pickRetry). Map view's
 * NbxSearch.place asks the same second question. And where the street WAS
 * found inside the reach and not the door, once more with a directional
 * inside its name the other way (doorChain, MV.dirRetry: "810 <A> West
 * <B> Parkway" asked as "810 <A> W <B> Parkway", the 20 Oct fault).
 *
 * The public geocoder is never asked: it is the page's fallback, rationed and
 * outside the VPN, and a pin the GPS ends a delivery on is the NucBox's or
 * none. With NUCBOX_SEARCH unset nothing here sends anything.
 *
 * ONE search per hold and dropoff text (`endSearch.key`); a NucBox that did
 * not answer is asked again after END_RETRY_MS and then at longer waits for
 * as long as the order is held (NBX_RETRY_STEPS, below). A refusal is
 * kept on the hold as `endWhy` (with `endWhyFor`, the text it is about, so a
 * changed dropoff does not wear the old reason) and /api/status says it, so
 * the driver can see why the GPS drop is not armed. The first valid pin for a
 * text wins, this one or the page's, and an answer that comes back after the
 * hold or its text changed is dropped. END_RETRY_MS is settable for the suite,
 * like GPS_DWELL_MS; 30 s is chosen, not measured. */
var END_RETRY_MS = envNumber('NUCBOX_RETRY_MS', 30000);
// One per order, by holdId: {key, timer, attempt}.
var endSearch = {};

/* ...and NOT ONLY ONCE when the NucBox did not answer at all (the owner's 9
 * Nov shift: the car's hotspot out of data from 19:12 to 00:27 EST, every
 * end and pickup refused 'NucBox down', asked once more 30 s later and then
 * never again, though most of those orders were held for twenty minutes or
 * more after). A search refused 'NucBox down' is asked again for as long as
 * its order is held, each wait longer than the last: END_RETRY_MS times 1,
 * 2, 4 and then 10 — 30 s, 1 min, 2 min, then every 5 min — so a NucBox back
 * within the minute is used within the minute, and one gone for the evening
 * costs it one search an order every five minutes, not a stream. The steps
 * are chosen, not measured. The NucBox coming back is also heard by the
 * health probe, which asks every refused pin again at once (nbxRecover);
 * these retries are for a rig with the probe off, and between probes.
 *
 * A question asked only to RESCUE a search that had already answered (the
 * street index, endAsk's `unanswered`) is still asked once more and left:
 * the order's refusal there is the search's own answer, not 'NucBox down',
 * and the index being down is its own word on the panel. */
var NBX_RETRY_STEPS = [1, 2, 4, 10];

function nbxRetryDelay(attempt) {
  var i = Math.max(0, Math.min(NBX_RETRY_STEPS.length - 1, (attempt || 1) - 1));
  return END_RETRY_MS * NBX_RETRY_STEPS[i];
}

/* --- the NucBox back: every pin it refused asked again (9 Nov) --------------
 *
 * When the health probe hears a service answer after it was down (nbxNote),
 * or the whole NucBox come back after being out of reach (nbxOffStep), every
 * held order's end and every pickup or store refused 'NucBox down' is asked
 * again from the top, and so is the offer on the slot (screeningCard): its
 * pickup, dropoff and stores, and its on-time hint if the router did not
 * answer it. Nothing else is asked, nothing answered is asked twice (each
 * question goes through nbxCache and nbxAsk's one-request-per-question), and
 * nothing here decides anything a search did not already decide — a pin
 * found is kept by the same road as any other (pinHeldEnd, keepPickupPin),
 * first valid one winning.
 *
 * NOT ALL AT ONCE. A shift's worth of orders refused over an evening would
 * otherwise be one burst at the NucBox the second the hotspot is topped up.
 * Each re-ask takes a slot of the warming budget (earlyRoom:
 * EARLY_WARM_PER_MIN new searches a minute, shared with warmEarly), and what
 * does not fit waits in nbxReaskQueue, looked at again every
 * EARLY_WARM_MS / EARLY_WARM_PER_MIN (10 s), each re-checked when its turn
 * comes so an order delivered or pinned meanwhile is not asked. The offer on
 * the slot is asked as its card always was (searchCardEarly: its own two
 * free, its stores in the budget), because it is the card in front of the
 * driver.
 *
 * Coalesced over NBX_RECOVER_SETTLE_MS: the three services' probes go out
 * together and come back within milliseconds, and three recoveries are one.
 * The log says it once:
 *
 *   nucbox: back after 4 h 12 min; asking again for 3 pins
 *
 * and each pin found then says its own `pin: found ... by server after N
 * asks`, as any later find does (pinSaidFound). */
var NBX_RECOVER_SETTLE_MS = 1000;
var nbxRecoverTimer = null;
var nbxRecoverFrom = null;    // the off state that ended, for the "back" line
var nbxReaskQueue = [];       // [{key, still, run}] waiting for a slot
var nbxReaskTimer = null;

function nbxRecoverSoon(off) {
  if (off) nbxRecoverFrom = { since: off.since, backAt: Date.now() };
  if (nbxRecoverTimer) return;
  nbxRecoverTimer = setTimeout(function () {
    nbxRecoverTimer = null;
    var from = nbxRecoverFrom;
    nbxRecoverFrom = null;
    nbxRecover(Date.now(), from);
  }, NBX_RECOVER_SETTLE_MS);
  if (nbxRecoverTimer.unref) nbxRecoverTimer.unref();
}

function nbxRecover(now, from) {
  // Out of reach again inside the settle: nothing would be answered.
  if (nbxOff) return;
  var n = 0;
  heldOrders(now).forEach(function (h) {
    var id = holdIdOf(h);
    var es = endSearch[id];
    var endStill = function () {
      var hh = es && es.key ? endHold(es.key) : null;
      return !!hh && !heldEndPin(hh) && hh.endWhy === 'NucBox down'
        && hh.endWhyFor === endTextOf(hh);
    };
    if (endStill()) {
      n += 1;
      nbxReask('end\n' + id, endStill, function () {
        // The backoff's timer gives way to this ask, and the next one, if
        // this too goes unanswered, waits one step longer.
        if (es.timer) clearTimeout(es.timer);
        es.timer = null;
        searchHeldEnd(es.key, (es.attempt || 1) + 1);
      });
    }
    if (!pickSearch[id]) return;
    // (A text on record twice — the card's door and its pickup, say — is one
    // pin and one ask, as armHeldPickups asks it.)
    var seen = {};
    pickupAsks(h).forEach(function (a) {
      if (seen[a.q]) return;
      seen[a.q] = true;
      var still = function () {
        var ps = pickSearch[id];
        return !!ps && !!pickHold(id) && ps.why[a.q] === 'NucBox down' && !pickupPinFor(a.q);
      };
      if (!still()) return;
      n += 1;
      nbxReask('pickup\n' + id + '\n' + a.q, still, function () {
        var ps = pickSearch[id];
        var r = ps.retry[a.q];
        if (r) clearTimeout(r.timer);
        delete ps.retry[a.q];
        searchHeldPickup(id, a, (r ? r.attempt : 1) + 1);
      });
    });
  });
  var card = screeningCard(now);
  var offerToo = card ? nbxReaskOffer(card, now) : false;
  if (from) {
    console.log('nucbox: back after ' + spanWords((from.backAt || now) - from.since)
                + '; asking again for ' + n + ' pin' + (n === 1 ? '' : 's')
                + (offerToo ? ' and the offer on the slot' : ''));
  } else if (n || offerToo) {
    console.log('nucbox: answering again; asking again for ' + n + ' pin' + (n === 1 ? '' : 's')
                + (offerToo ? ' and the offer on the slot' : ''));
  }
}

// One re-ask queued, once per key, and the queue drained as far as the
// budget allows (earlyRoom). `still()` is asked before a slot is spent.
function nbxReask(key, still, run) {
  if (nbxReaskQueue.some(function (q) { return q.key === key; })) return;
  nbxReaskQueue.push({ key: key, still: still, run: run });
  nbxReaskDrain();
}

function nbxReaskDrain() {
  while (nbxReaskQueue.length) {
    var q = nbxReaskQueue[0];
    if (!q.still()) { nbxReaskQueue.shift(); continue; }
    if (!earlyRoom(Date.now())) break;
    nbxReaskQueue.shift();
    try { q.run(); } catch (e) {
      console.error('nucbox: a re-ask could not be made: ' + (e && e.stack ? e.stack : e));
    }
  }
  if (nbxReaskQueue.length && !nbxReaskTimer) {
    nbxReaskTimer = setTimeout(function () {
      nbxReaskTimer = null;
      nbxReaskDrain();
    }, Math.ceil(EARLY_WARM_MS / EARLY_WARM_PER_MIN));
    if (nbxReaskTimer.unref) nbxReaskTimer.unref();
  }
}

/* The card on the slot asked again where the NucBox did not answer it: its
 * searches' outcomes kept as "not answered" (earlyDoor keeps those for
 * END_RETRY_MS so every read of a screen does not ask a dead NucBox) let go,
 * its on-time pins and any hint the router did not answer forgotten
 * (offerPin's `Down`, onTimes' `down`), and searchCardEarly run again for it.
 * Answers already in are answered from the cache; nothing is asked of a card
 * the NucBox answered. True when something was let go to be asked. */
function nbxReaskOffer(offer, now) {
  var texts = [offer.pickupLine, offer.pickup, offer.dropoff]
    .concat((storesOf(offer) || []).map(function (st) { return st.door; }))
    .filter(function (t) { return typeof t === 'string' && t; });
  var again = false;
  early.forEach(function (on, key) {
    // Every "not answered" goes, this card's or not: they are all the dead
    // NucBox's, and the next read of their screen should ask.
    if (!on.done || on.res !== null || !on.until) return;
    if (texts.indexOf(key.split('\n')[2]) !== -1) again = true;
    early.delete(key);
  });
  var pins = offerPins[offer.id];
  if (pins) {
    ['pickup', 'dropoff'].forEach(function (s) {
      if (pins[s] === null && pins[s + 'Down']) {
        pins[s] = undefined;
        again = true;
      }
    });
  }
  Object.keys(onTimes).forEach(function (k) {
    if (k.indexOf(offer.id + '\n') === 0 && onTimes[k].down) {
      delete onTimes[k];
      again = true;
    }
  });
  if (!again) return false;
  earlyCards = earlyCards.filter(function (id) { return id !== offer.id; });
  searchCardEarly(offer, now);
  return true;
}

function endKeyOf(h) {
  return h && typeof h.dropoff === 'string' && h.dropoff
    ? holdIdOf(h) + '\n' + endTextOf(h) : null;
}

/* The place the phone printed for the held end's stop (`dropoffPlace`,
 * Assemble.file: off a ⌖ press's dropoff line, a navigation sheet, or a Trip
 * Planner stop), or null. */
function placeOf(h) {
  return h && typeof h.dropoffPlace === 'string' && h.dropoffPlace ? h.dropoffPlace : null;
}

/* What a search of the held end is ABOUT: its dropoff text, and its place
 * after a newline when it has one. The key a search is asked once by, and
 * what a refusal is kept for (`endWhyFor`), so a place learnt for the same
 * dropoff text is searched for — and a refusal said of the text alone is not
 * said of the text and its place. With no place it is the dropoff text,
 * exactly, so a holding.json written before places were kept reads the same. */
function endTextOf(h) {
  var place = placeOf(h);
  return h.dropoff + (place ? '\n' + place : '');
}

/* The hook: called for each order after the list is written (setHeld), after
 * a scanner line may have filed a dropoff onto one, and at boot. A no-op
 * unless the order names a dropoff this server has not yet searched for. */
function armHeldEnd(h) {
  if (!NBX.search || !h) return;
  var id = holdIdOf(h);
  var key = endKeyOf(h);
  var was = endSearch[id];
  if (was && key === was.key) return;
  if (was && was.timer) clearTimeout(was.timer);
  endSearch[id] = { key: key, timer: null };
  // Nothing to search, already pinned, or already refused before a restart
  // for a reason another asking would not change (a NucBox down is asked).
  if (!key || heldEndPin(h)
      || (h.endWhyFor === endTextOf(h) && h.endWhy !== 'NucBox down')) return;
  searchHeldEnd(key, 1);
}

// The order this search is still about, or null.
function endHold(key) {
  var hit = null;
  heldOrders(Date.now()).forEach(function (h) {
    var on = endSearch[holdIdOf(h)];
    if (on && on.key === key && endKeyOf(h) === key) hit = h;
  });
  return hit;
}

/* ...and with the refusal, where pickInDisc found its answers to be one
 * general area (MV's withArea, AREA_MI: the owner, 24 Oct — "route even if
 * it is not exact as long as it gets the general area right"), that area,
 * kept as `endArea` for Map view's run and NOTHING ELSE. It is not `endPin`:
 * heldEndPin reads endPin alone and asks doorLevel, so the GPS drop, the
 * restaurant guard (pickupNearEnd), the customer guard and the drop row's
 * pinOutcome never see it, and `endWhy` goes on saying why the drop is not
 * armed. Read only beside endWhyFor (heldEndState), so a changed dropoff
 * does not wear the old area; any refusal without one takes it off. */
function refuseHeldEnd(h, why, area) {
  // ...and what the search that ended in this refusal measured (reachOf,
  // kept on the end's search by settleHeldEnd and searchHeldPlace), said
  // only beside the refusal it was measured for: a 'NucBox down' or a later
  // step's own word is not that search's answer.
  var on = endSearch[holdIdOf(h)];
  var reach = on && on.reach && on.reach.why === why ? on.reach : null;
  var verdict = { pinned: false, why: why, area: area || null };
  if (reach) verdict.reach = reach;
  memoVerdict(holdIdOf(h), undefined, verdict);
  pinSaidNone(holdIdOf(h), 'end', why, h.dropoff, null, reach);
  h.endWhy = why;
  h.endWhyFor = endTextOf(h);
  if (area && isFinite(area.lat) && isFinite(area.lon)) {
    h.endArea = areaKept(area);
  } else {
    delete h.endArea;
  }
  saveHold(h);
}

/* --- a pin that did not come, said once in the log ----------------------------
 *
 * A shift's misses could not be counted. Map view says "NO PIN · <door>,
 * <why>" and /api/status carries the held end's `endWhy` and the pickups'
 * `pickupsWhy` — but only while it is looked at, and only for now: by the
 * evening, which orders went unpinned, at which end, why, and which of them a
 * later ask or the page pinned after all, was nowhere. searchMemo has some of
 * it for the last SEARCH_MEMO_ORDERS orders, in memory, and only a 📷 Snap
 * writes it down. The log (~/HTTP_Server/logs/uberscan.log, this process's
 * console) is kept for the shift and is local to the owner's machines.
 *
 * So ONE line, the first time a held order's end, pickup or store N is known
 * to be without a pin for a given reason, in the server's own words for it
 * (END_WHY, 'no house number', 'no card fix', 'NucBox down'):
 *
 *   pin: none end #<holdId> "no house number" (<door, short>)
 *   pin: none store 2 #<holdId> "several answers" (<door, short>)
 *
 * and ONE more if that same order's same pin is later found, by this server's
 * own search (a retry after END_RETRY_MS, the band, a place) or by Map view's
 * post, with how many questions the NucBox was asked for it (searchMemo's
 * count, `n`, which is not cut at SEARCH_MEMO_ASKS):
 *
 *   pin: found end #<holdId> by server after 2 asks
 *
 * A pin found with no "none" said before it says nothing: the line is for
 * counting misses and the misses mended, and a pin at the first ask is
 * neither. The same reason again — every beat's armHeldEnd, the band's second
 * refusal in the same words, a retry refused as before — says nothing either:
 * one line per (order, which, reason), and for the end per dropoff text, so a
 * dropoff the order was given later is asked about afresh. Kept in memory,
 * the newest PIN_SAID_MAX, and a restart says each again once.
 *
 * An OFFER's pins (searchCardEarly, at the card's read, before any Took) are
 * said the same way with "offer" after "none", but only where the NucBox was
 * asked and refused: a card read with no house number on it is every Uber
 * offer there is (Uber prints no door until the Took), and a line per card
 * for that would bury the rest. An offer is asked once (EARLY_CARDS), so it
 * has no "found" to say; the order taken off it is asked again under its own
 * holdId, and says its own.
 *
 * Addresses as the scanner's lines already put them in this log ("scanner:
 * destination read: <line>"): the door cut short as the panel cuts it
 * (live.html's shortPlace, PIN_DOOR_SHOWN letters), enough to find the order
 * on the offers page, never the town. */
var PIN_SAID_MAX = 400;
var PIN_DOOR_SHOWN = 20;
var pinSaid = new Map();        // key -> { which, id, whys: [..], found: bool }

function pinDoorShort(text) {
  var s = String(text == null ? '' : text).split('\n')[0].split(',')[0]
    .replace(/[\s,]+$/, '').trim();
  if (s.length <= PIN_DOOR_SHOWN) return s;
  var cut = s.slice(0, PIN_DOOR_SHOWN);
  var space = cut.lastIndexOf(' ');
  if (space >= PIN_DOOR_SHOWN - 8) cut = cut.slice(0, space);
  return cut.replace(/[\s,]+$/, '') + '…';
}

function pinKey(id, which, text) {
  return String(id) + '\n' + which + (which === 'end' ? '\n' + String(text || '') : '');
}

/* What a held order's pickup text is: 'store N' where the hold lists
 * DoorDash's stores (storesOf) and the text is the Nth one's door, else
 * 'pickup'. */
function pinWhichPickup(h, q) {
  var list = h && Array.isArray(h.stores) ? h.stores : [];
  for (var i = 0; i < list.length; i++) {
    if (list[i] && list[i].door === q) return 'store ' + (i + 1);
  }
  return 'pickup';
}

// Never in the way of a search or a pin: a log line that throws costs nothing.
// `reach` (reachOf's, or null) is what the refusal measured, said after the
// door (reachSaid) — the words in quotes stay the server's own.
function pinSaidNone(id, which, why, door, offer, reach) {
  try {
    if (!id || !why) return;
    var key = (offer ? 'offer\n' : '') + pinKey(id, which, door);
    var on = pinSaid.get(key);
    if (on && (on.found || on.whys.indexOf(why) !== -1)) return;
    if (!on) {
      on = { which: which, id: id, whys: [], found: false };
      pinSaid.set(key, on);
      while (pinSaid.size > PIN_SAID_MAX) pinSaid.delete(pinSaid.keys().next().value);
    }
    on.whys.push(why);
    console.log('pin: none ' + (offer ? 'offer ' : '') + which + ' #' + id + ' "' + why + '"'
                + (door ? ' (' + pinDoorShort(door) + ')' : '') + reachSaid(reach));
  } catch (e) { /* the log only */ }
}

/* --- what a refusal measured, said beside it ---------------------------------
 *
 * WHY. The NucBox places report over 45 shift days: "Pickups placed: 1536 of
 * 7984 (19.2%)", and the largest single reason for the rest, "not found
 * inside the card's reach: 1342". The rig's own log said the same of offer
 * pickups on 7 Nov — `pin: none offer pickup #… "not inside the card's
 * reach" (Utopia at the…)`, `(CVS (1554 North…)` — and "too many answers" of
 * a third, and nothing more. Whether such a door lay a hair past the disc's
 * edge, miles off, or was never answered at all could not be told from the
 * line, and those three want three different fixes: a wider disc, a disc
 * centred elsewhere, or a better question. So the measurements go beside the
 * words — and nothing here is read by anything that chooses, pins, files or
 * decides. (The words themselves were END_WHY's, unchanged, when this was
 * added; since 9 Nov they say what was measured too, endWhyOf: "no such door
 * in the reach's box", "door found N mi out, past the reach".)
 *
 * reachOf(res, hits, disc, plan, how): for a refusal pickInDisc or pickPlace made
 * over `hits` (the answers it chose among, which the NucBox sent from inside
 * the disc's BOX: every question this rig asks is `bounded=1`, so `n` is
 * what the box held, not what the NucBox holds), as
 *
 *   why     the refusal's word as the log and the status say it (endWhyOf;
 *           `how` {place} or {byName} for a place asked by its name)
 *   n       answers that are points
 *   doors   of those, at the house number asked (a door plan; else null)
 *   mi      the nearest REFUSED answer's crow miles from the disc's centre
 *           ('none': the doors outside it, or every answer where none is a
 *           door; 'nodoor', 'noplace': every answer), 2 dp; null with none
 *   r       the disc's radius in miles, 2 dp, and `set` how it was set
 *           (discSet: the card's miles and the slack, the default, a rough
 *           fix's widening, an add-on's trip, `also` circles)
 *   alsoMi  where the disc has `also` circles: the same answer's miles from
 *           the nearest of THEIR centres (the radius is each circle's own)
 *   kind    the nearest answer's Nominatim category ('highway' is a road
 *           answered for a door, 'building' or 'shop' a place) and `name`
 *           its display name cut to REACH_NAME_SHOWN, as the panel cuts
 *   inside, spread   'several' and 'capped' ("too many answers"): how many
 *           were inside the disc (the doors among them where any are, as
 *           pickInDisc counts) and the miles between the farthest two of
 *           those, and `cut` the NucBox's limit where the list was cut
 *
 * or null for a pin, a refusal of a kind nothing is measured for ('no house
 * number', 'NucBox down', a corner), or no disc. Never throws on a list it
 * does not like: a measurement that fails is a measurement not said. */
var REACH_NAME_SHOWN = 30;
var REACH_WHYS = ['none', 'nodoor', 'noplace', 'several', 'capped'];

function reachRound(v) { return Math.round(v * 100) / 100; }

function reachOf(res, hits, disc, plan, how) {
  try {
    if (!res || res.at || REACH_WHYS.indexOf(res.why) === -1 || !disc || !disc.at) return null;
    var pts = (Array.isArray(hits) ? hits : []).filter(function (h) {
      return h && typeof h.lat === 'number' && typeof h.lon === 'number'
        && isFinite(h.lat) && isFinite(h.lon);
    });
    var door = !!(plan && plan.door && plan.house);
    var doors = door ? pts.filter(function (h) { return MV.hasDoor(h, plan.house); }) : null;
    var out = { why: endWhyOf(res, null, how), n: pts.length,
                doors: doors ? doors.length : null,
                r: reachRound(disc.miles), set: discSet(disc) };
    if (res.why === 'several' || res.why === 'capped') {
      var among = doors && doors.length ? doors : pts;
      var inside = among.filter(function (h) { return MV.inDisc(disc, h); });
      var most = 0;
      for (var i = 0; i < inside.length; i++) {
        for (var j = i + 1; j < inside.length; j++) most = Math.max(most, MV.crowMiles(inside[i], inside[j]));
      }
      out.inside = inside.length;
      out.spread = reachRound(most);
      if (res.why === 'capped') out.cut = typeof res.n === 'number' ? res.n : null;
      return out;
    }
    // The answers the refusal turned down: for 'none', the doors (all of
    // them outside, or there would have been no refusal), else every answer.
    var refused = res.why === 'none' && doors && doors.length ? doors : pts;
    var near = null, nearMi = null;
    refused.forEach(function (h) {
      var d = MV.crowMiles(disc.at, h);
      if (nearMi === null || d < nearMi) { near = h; nearMi = d; }
    });
    out.mi = nearMi === null ? null : reachRound(nearMi);
    if (near && Array.isArray(disc.also) && disc.also.length) {
      out.alsoMi = reachRound(Math.min.apply(null, disc.also.map(function (c) {
        return MV.crowMiles(c.at, near);
      })));
    }
    if (near) {
      out.kind = near.kind || null;
      out.name = String(near.name || '').slice(0, REACH_NAME_SHOWN);
    }
    return out;
  } catch (e) {
    return null;
  }
}

/* How a disc's radius was set, in words for the log: the card's own miles
 * and SLACK_MI (MV.discFor), an add-on's trip grown by its miles, the
 * sixty-mile default of a card that is no yardstick, the widening round a
 * rough fix (MV.discFix: twice its error), and the `also` circles round the
 * ends of orders already in the car (MV.afterParts). */
function discSet(disc) {
  if (!disc) return null;
  var s = typeof disc.card === 'number'
    ? (disc.addOn ? 'trip and add-on ' : 'card ') + reachRound(disc.card) + ' mi + '
      + MV.SLACK_MI + ' slack'
    : (disc.addOn ? 'add-on, ' : '') + 'no yardstick: the ' + MV.BOX_MILES + ' mi default';
  if (typeof disc.rough === 'number') s += ', widened for a ' + Math.round(disc.rough) + ' m fix';
  var also = Array.isArray(disc.also) ? disc.also.length : 0;
  if (also) {
    s += '; also ' + also + ' circle' + (also === 1 ? '' : 's') + ' round held ends ('
      + disc.also.map(function (c) { return reachRound(c.miles); }).join(', ') + ' mi)';
  }
  return s;
}

/* ...and what the CARD said of its miles, where the caller has the card:
 * Uber's drive to the pickup (`toPickupMiles`, the approach leg the card
 * printed apart) and, for a card that set no radius of its own, why not
 * (MV.cardYardstick: 'shape' a one-leg card, 'early', 'untrusted', 'none',
 * 'addon'). Put on `reach` in place; null in, null out. */
function reachCard(reach, card) {
  if (!reach || !card) return reach;
  if (typeof card.toPickupMiles === 'number' && isFinite(card.toPickupMiles)) {
    reach.toPickup = card.toPickupMiles;
  }
  if (typeof card.miles === 'number' && isFinite(card.miles)) reach.cardMi = card.miles;
  var yard = MV.cardYardstick(card);
  if (!yard.miles && yard.why) reach.yard = yard.why;
  return reach;
}

// The measurements as the log line's tail: '' for none.
function reachSaid(reach) {
  if (!reach || typeof reach !== 'object') return '';
  var radius = 'radius ' + reach.r + ' mi (' + reach.set
    + (reach.yard ? '; yardstick refused: ' + reach.yard : '')
    + (typeof reach.toPickup === 'number' ? '; card says ' + reach.toPickup + ' mi to the pickup' : '')
    + (reach.held ? '; ' + reach.held + ' order' + (reach.held === 1 ? '' : 's') + ' in the car' : '')
    + ')';
  if (typeof reach.inside === 'number') {
    return ' - ' + reach.n + ' answered' + (reach.cut ? ' (cut at ' + reach.cut + ')' : '')
      + (reach.doors !== null ? ', ' + reach.doors + ' at the door' : '')
      + ', ' + reach.inside + ' inside, ' + reach.spread + ' mi apart; ' + radius;
  }
  if (!reach.n) return ' - nothing answered in the disc\'s box; ' + radius;
  return ' - ' + reach.n + ' answered' + (reach.doors !== null ? ', ' + reach.doors + ' at the door' : '')
    + ', the nearest ' + reach.mi + ' mi from the centre'
    + (typeof reach.alsoMi === 'number' ? ' (' + reach.alsoMi + ' from an also circle\'s)' : '')
    + ', ' + radius
    + (reach.kind || reach.name ? '; nearest: ' + (reach.kind || '?') + ' "' + (reach.name || '') + '"' : '');
}

function pinSaidFound(id, which, door, by, asks) {
  try {
    var on = pinSaid.get(pinKey(id, which, door));
    if (!on || on.found) return;
    on.found = true;
    console.log('pin: found ' + which + ' #' + id + ' by ' + (by || 'page')
                + (typeof asks === 'number' && asks > 0
                  ? ' after ' + asks + ' ask' + (asks === 1 ? '' : 's') : ''));
  } catch (e) { /* the log only */ }
}

/* An area as it is kept and said: `approx` always, and (the owner's DoorDash
 * snap of 24 Oct) `cut` where the NucBox's list was cut at its limit and
 * `rough` where it is the street's (MV.streetArea), each only when true. */
function areaKept(a) {
  var out = { lat: a.lat, lon: a.lon, approx: true, n: a.n, miles: a.miles };
  if (a.cut === true) out.cut = true;
  if (a.rough === true) out.rough = true;
  // ...and (the owner, 25 Oct) the distance band's, with the card's figure
  // it was chosen by (bandHeldEnd, MV.bandPick).
  if (a.band === true && typeof a.cardMi === 'number' && isFinite(a.cardMi)) {
    out.band = true;
    out.cardMi = a.cardMi;
  }
  return out;
}

/* --- the distance band, for the held end -------------------------------------
 *
 * THE OWNER'S DECISION OF 25 OCT 2026 ("Go ahead with the distance band"),
 * map-view.js's long note at bandTarget: the held end's door refused with
 * several candidates inside the disc ('several', 'capped', or its street's
 * points for a door NOTHING answered), the router asked the ROAD miles from
 * the order's ONE placed pickup (pickupPins, whoever pinned it) to each, and
 * those within MV.bandMiles of the held card's trip kept — Uber's printed
 * trip, or DoorDash's whole job less the road from the card's fix to that
 * pickup. Where what is kept is one general area and something was thrown
 * out, that area is `endArea` (`band: true`) beside the refusal, which
 * stands: `endWhy` unchanged, NO PIN — refuseHeldEnd's endArea, which the
 * GPS drop (heldEndPin reads endPin alone), the restaurant and customer
 * guards and the drop row never read. Distance only: roadLegs' metres, its
 * seconds never read here (Settled: no re-timing).
 *
 * The candidates are kept on the end's search (endSearch[id].bandCands,
 * memory only) until there is a pickup to measure from: the pickup is
 * often pinned after the end is refused, and keepPickupPin asks again
 * (bandHeldNow). Asked once per candidate list. Bounded as the page's
 * (MV.BAND_ASKS_MAX questions, plus one for DoorDash's lead; given up after
 * MV.BAND_WAIT_MS): a router down or slow answers null to every question,
 * nothing is kept, and the refusal and its earlier area stand. With
 * NUCBOX_ROUTER unset nothing is asked. */
function bandHeldEnd(key, cands) {
  var h = endHold(key);
  var on = h ? endSearch[holdIdOf(h)] : null;
  if (!on) return;
  on.bandCands = Array.isArray(cands) && cands.length >= 2 && cands.length <= MV.BAND_ASKS_MAX
    ? cands : null;
  bandHeldNow(h);
}

// One question for the band, from nbxCache or asked; `done(null)` for any
// answer `read` refuses or a NucBox that does not answer.
function bandAsk(target, read, done) {
  if (nbxCache.has(target)) return done(nbxCache.get(target));
  nbxAsk(target, function (err, body) {
    var out = err ? null : read(body);
    if (out) nbxRemember(target, out);
    done(out);
  });
}

function bandHeldNow(h) {
  var on = h ? endSearch[holdIdOf(h)] : null;
  var cands = on && on.bandCands;
  if (!NBX.route || !cands || heldEndPin(h) || !h.endWhy || h.endWhy === 'NucBox down') return;
  var spec = MV.bandTarget(h.card || null, 'dropoff');
  var pins = Array.isArray(h.pickupPins) ? h.pickupPins : [];
  if (!spec || pins.length !== 1) return;
  on.bandCands = null;
  var from = { lat: pins[0].lat, lon: pins[0].lon };
  var key = on.key, why = h.endWhy, whyFor = h.endWhyFor, finished = false;
  var timer = setTimeout(function () { finish(null); }, MV.BAND_WAIT_MS);
  function finish(area) {
    if (finished) return;
    finished = true;
    clearTimeout(timer);
    memoSafe(function () {
      memoSide(memoId(key), undefined).band = { at: Date.now(), cands: cands.length,
        area: area ? { lat: area.lat, lon: area.lon, cardMi: area.cardMi, n: area.n } : null };
    });
    var now = endHold(key);
    if (!area || !now || heldEndPin(now) || now.endWhy !== why || now.endWhyFor !== whyFor) return;
    refuseHeldEnd(now, why, area);
  }
  function mi(a, b, done) {
    roadLegs([a, b], function (out) { done(out ? out.metres[0] / 1609.344 : NaN); });
  }
  (spec.less ? function (d) { mi(spec.less, from, d); } : function (d) { d(0); })(function (before) {
    var target = spec.miles - before;
    if (!isFinite(before) || !(target > 0)) return finish(null);
    var roads = [], left = cands.length;
    cands.forEach(function (c, i) {
      mi(from, c, function (m) {
        roads[i] = m;
        if (--left === 0) finish(MV.bandPick(cands, roads, target, spec.upper, spec.said));
      });
    });
  });
}

// pickInDisc's refusals, in the panel's words — and pickPlace's one of its
// own, the place asked after the door and nothing of that name answered.
// 'nodoor' is the NucBox finding the street and not the door, in Map view's
// own words for it (map-view.js), never "no house number": that is the text
// with no number printed at all, refused before anything is asked.
//
// ...THE WORDS ARE MAP VIEW'S NOW (MV.refusalWords, MV.REFUSAL_WORDS), the
// places report's too, so the log, /api/status, the drop row and the report
// say one thing of one refusal. 'none' was "not inside the card's reach"
// here, of a door the bounded box never answered as much as of one found
// past the edge (the 7 Nov log: Wingstop, CVS and Wendy's, all three, said
// to be outside a reach nothing had measured). It is said by endWhyOf from
// the answer itself: "no such door in the reach's box" where nothing
// answered, "door found N mi out, past the reach" where the door answered
// outside every circle. END_WHY.none is the first, the words for a 'none'
// that carries no `nearest` (pickStoreAlong's, a hand-built one).
var END_WHY = { nodoor: MV.REFUSAL_WORDS.nodoor, none: MV.REFUSAL_WORDS.nobox,
                several: MV.REFUSAL_WORDS.several, capped: MV.REFUSAL_WORDS.capped,
                noplace: MV.REFUSAL_WORDS.noplace };

/* A refusal in the words the log, /api/status and the drop row say: Map
 * view's (MV.refusalWords: the miles a door was found out for 'none'; `how`
 * {place} for a place asked by its name after the door, {byName} for a
 * store asked by its name alone), else END_WHY's, else `fallback` — 'no
 * house number' at the callers that said it before. */
function endWhyOf(res, fallback, how) {
  var w = MV.refusalWords(res, how || null);
  return w || END_WHY[res && res.why] || fallback || (res && res.why) || null;
}

/* One search question for the held end, answered from nbxCache or asked;
 * `answered(out)` with nbxHits' answer. A NucBox that does not answer is
 * 'NucBox down' on the hold and is asked again, the whole search from the
 * top, after END_RETRY_MS and then at longer waits (nbxRetryDelay), or at
 * once when the health probe hears it back (nbxRecover). The door's question
 * and the place's both come through here — and the street index's
 * (doorChain's byName, searchHeldStreet, searchHeldStreetArea), whose answer `read` turns into what is kept
 * (streetAnswer), or null for one that is not an answer.
 *
 * ...EXCEPT a question asked AFTER the search answered: those pass
 * `unanswered(now)`, and a NucBox that does not answer it gets that instead
 * of 'NucBox down' — the refusal the search's own answer already made (the
 * 26 Oct shift: the street index on 8081 refused every connection all
 * evening while search answered, and three doors were refused 'NucBox down',
 * each after its search had answered, by an index asked only to rescue it).
 * The whole search is still asked once more after END_RETRY_MS (once a
 * search, however many of its questions went unanswered), so an index back
 * by then is asked. That the index is down is the panel's "NucBox: streets
 * down" (nbxHealth), not a word on one order's end. */
function endAsk(key, attempt, target, answered, read, unanswered) {
  read = read || function (body) { return Array.isArray(body) ? nbxHits(body) : null; };
  if (nbxCache.has(target)) {
    memoAsk(memoId(key), undefined, target, nbxCache.get(target));
    return answered(nbxCache.get(target));
  }
  nbxAsk(target, function (err, body) {
    var out = err ? null : read(body);
    if (!err && !out) err = 'not an answer';
    // ...and kept for a 📷 Snap's searches.json (searchMemo).
    memoAsk(memoId(key), undefined, target, out, err);
    if (err) {
      var now = endHold(key);
      if (!now || heldEndPin(now)) return;
      if (!unanswered) refuseHeldEnd(now, 'NucBox down');
      var on = endSearch[holdIdOf(now)];
      // Asked again after nbxRetryDelay: every time for a NucBox that did not
      // answer, once for a rescue question past the search's answer (see
      // NBX_RETRY_STEPS). One timer a search, whatever its questions did.
      if ((attempt === 1 || !unanswered) && on && !on.timer) {
        on.attempt = attempt;
        on.timer = setTimeout(function () {
          on.timer = null;
          searchHeldEnd(key, attempt + 1);
        }, nbxRetryDelay(attempt));
      }
      if (unanswered) unanswered(now);
      return;
    }
    nbxRemember(target, out);
    answered(out);
  });
}

/* The pin, kept on the hold as /api/held-end keeps one, plus who chose it:
 * 'server' for the door, 'place' for the place (searchHeldPlace). Door level
 * either way — the level the GPS drop arms at (heldEndPin) — and the
 * restaurant guard (pickupNearEnd) and the customer guard (notOneCustomer)
 * hold it to the same rules whoever chose it. */
function pinHeldEnd(h, at, by, asked, via) {
  memoVerdict(holdIdOf(h), undefined, { pinned: true, by: by, asked: asked || null,
                                        via: via || null, lat: at.lat, lon: at.lon });
  h.endPin = { dropoff: h.dropoff, lat: at.lat, lon: at.lon,
               doorLevel: true, pinnedAt: Date.now(), by: by };
  pinSaidFound(holdIdOf(h), 'end', h.dropoff, by, memoAsked(holdIdOf(h)));
  // ...and the street the door was found by when it was not the dropoff's
  // own (doorChain: the type word left out; the one street the street index
  // says the name as read is; a directional the other way).
  if (asked) h.endPin.asked = asked;
  // ...and which of those retries it was ('type', 'rescue', 'dir'): a word,
  // for the drop row's account of how the end was pinned (pinOutcome).
  if (via) h.endPin.via = via;
  delete h.arrivedAt;
  delete h.endWhy;
  delete h.endWhyFor;
  delete h.endArea;
  resetArrival(holdIdOf(h));
  saveHold(h);
}

function searchHeldEnd(key, attempt) {
  var h = endHold(key);
  if (!h) return;
  var plan = MV.searchPlan(h.dropoff);
  if (!plan || plan.kind !== 'street' || !plan.door) return refuseHeldEnd(h, 'no house number');
  var disc = heldDisc(h);
  memoStart(holdIdOf(h), undefined, { key: key, attempt: attempt, dropoff: h.dropoff,
                                      place: placeOf(h), plan: plan, disc: disc });
  if (!disc) return refuseHeldEnd(h, 'no card fix');
  if (!nbxTerm(plan.street)) return refuseHeldEnd(h, 'no house number');
  // Every question through endAsk (nbxCache first, a NucBox not answering
  // refused 'NucBox down' and asked once more from the top), and nothing more
  // asked once the hold has moved on or the page pinned first.
  doorChain(plan, disc, true, function (target, read, answered, unanswered) {
    endAsk(key, attempt, target, function (out) {
      var now = endHold(key);
      if (!now || heldEndPin(now)) return;
      answered(out);
    }, read, unanswered);
  }, function (res, asked, via, seen) {
    settleHeldEnd(key, attempt, disc, res, asked, via, seen);
  });
}

/* THE DOOR SEARCH, ONE CHAIN OF QUESTIONS for every caller: the held end
 * (searchHeldEnd), the held order's pickups (searchHeldPickup), and an offer
 * card's pickup and dropoff searched the moment the card is read, or an
 * address a screen showed while an order is held (earlyDoor). One chain, so
 * a search made early asks exactly the questions a later ✓ Took asks, and the
 * Took finds every answer in nbxCache. `plan` is a door plan (searchPlan's
 * street with a house number, its street a valid nbxTerm); `ask(target,
 * read, answered, unanswered)` asks one question (`read` turns a body into
 * what is kept, null for nbxHits) and calls `answered(out)` only with an
 * answer — each caller handles a NucBox not answering its own way, and the
 * held end's (endAsk) calls `unanswered()` where step 3's index does not
 * answer: the chain then ends on the search's own answer, as with no index. `done(res, asked, via)`:
 * pickInDisc's answer (or a retry's, chosen by MV.afterRetry / MV.afterDir),
 * the street the door was found by when it was not the plan's own, and which
 * retry found the door ('type', 'dir', 'rescue'), else null.
 *
 *   1. searchPlan's street in discBox round the disc, chosen by pickInDisc.
 *   2. Where the street as printed is not inside the card's reach
 *      (MV.retryWanted), the door once more with the street's type word left
 *      out (MV.streetRetry: "1830 <Name> Creek Cts SW" asked again as "1830
 *      <Name> Creek SW", the 17 Oct evening snap), an answer kept only at the
 *      same door on the same street (MV.pickRetry).
 *   3. With `named` (an end's search, not a pickup's) and NUCBOX_STREETS
 *      set, where neither found the street (MV.nameWanted), the street index
 *      asked which ONE street inside the disc's box the name as read is,
 *      /api/streets/named (the 19 Oct night fault: "1106 <Name> Ln" read off
 *      a dark frame as "L106 <Nam..>"; two near names are none), then the
 *      door by that street's own name (MV.nameRetry), held to it
 *      (MV.pickNamed).
 *   4. Where the street WAS found inside the reach and not the door
 *      (MV.dirWanted), once more with a directional inside its name the
 *      other way (MV.dirRetry: "810 <A> West <B> Parkway" asked as "810 <A> W
 *      <B> Parkway", the 20 Oct fault), taken only when it pinned
 *      (MV.afterDir).
 *
 * Never the public geocoder. Each question is asked at most once a chain. */
function doorChain(plan, disc, named, ask, done) {
  var box = MV.discBox(disc);
  // ...and, fourth to `done`, what its answer was chosen FROM: {hits, plan},
  // the list and the plan of the question whose answer `res` is (the
  // first's, unless a retry's answer was kept), for reachOf's measurements
  // beside a refusal. Read by the log and the search memo only; nothing
  // chooses by it, and a caller that takes three arguments loses nothing.
  var seen1 = null;
  var seenOf = function (hits, p) { return { hits: hits || [], plan: p }; };
  ask(nbxSearchTarget('street', nbxTerm(plan.street), box), null, function (out) {
    var res = MV.pickInDisc(out.hits, disc, plan, out.cutAt);
    seen1 = seenOf(out.hits, plan);
    var again = MV.streetRetry(plan);
    if (again && MV.retryWanted(res, out.hits, disc)) {
      var said = nbxTerm(again.street);
      if (!said) return done(res, null, null, seen1);
      return ask(nbxSearchTarget('street', said, box), null, function (out2) {
        var two = MV.pickRetry(out2.hits, disc, again, out2.cutAt);
        // Neither the street as printed nor without its type word: the
        // street index asked which street the name as read is.
        if (named && NBX.streets && MV.nameWanted(res, out.hits, disc, two)) return byName(res);
        // A pin here is only ever the retry's own (the first had none), so
        // the street it was found by is the retry's.
        var kept = MV.afterRetry(res, two);
        done(kept, again.street, kept.at ? 'type' : null,
             kept === res ? seen1 : seenOf(out2.hits, again));
      });
    }
    if (named && NBX.streets && MV.nameWanted(res, out.hits, disc, null)) return byName(res);
    var dir = MV.dirRetry(plan);
    if (dir && MV.dirWanted(res, out.hits, disc)) {
      var said3 = nbxTerm(dir.street);
      if (!said3) return done(res, null, null, seen1);
      return ask(nbxSearchTarget('street', said3, box), null, function (out3) {
        var two = MV.afterDir(res, MV.pickRetry(out3.hits, disc, dir, out3.cutAt));
        done(two, two === res ? null : dir.street, two === res ? null : 'dir',
             two === res ? seen1 : seenOf(out3.hits, dir));
      });
    }
    done(res, null, null, seen1);
  });
  function byName(first) {
    var said = nbxTerm(MV.nameAsked(plan) || '');
    if (!said) return done(first, null, null, seen1);
    ask(streetTarget('named', { name: said, box: box }), function (body) {
      var a = streetAnswer('named', body);
      return a.error ? null : a;
    }, function (ans) {
      var p2 = MV.nameRetry(plan, ans);
      var said2 = p2 ? nbxTerm(p2.street) : null;
      if (!said2) return done(first, null, null, seen1);
      ask(nbxSearchTarget('street', said2, box), null, function (out) {
        var kept = MV.afterRetry(first, MV.pickNamed(out.hits, disc, p2, out.cutAt));
        done(kept, p2.street, kept.at ? 'rescue' : null,
             kept === first ? seen1 : seenOf(out.hits, p2));
      });
    }, function () { done(first, null, null, seen1); });
  }
}

/* The door's answer acted on, from the first question or a retry (`asked`,
 * the street the retry found it by, kept on the pin as `asked` and said on
 * /api/status as `endAsked`; null for the street as printed; `via`, which
 * retry, kept on the pin for the drop row's word, pinOutcome). The street and
 * not the door, and the phone printed a place for the stop: the place is
 * asked next, in the same disc (the owner, 17 Oct). */
function settleHeldEnd(key, attempt, disc, res, asked, via, seen) {
  memoPick(memoId(key), undefined, 'door' + (via ? ' (' + via + ')' : ''), res);
  var now = endHold(key);
  if (!now || heldEndPin(now)) return;
  // What the door's refusal measured (reachOf, doorChain's `seen`), kept on
  // the end's search for refuseHeldEnd to say beside the refusal it ends in.
  var on = endSearch[holdIdOf(now)];
  if (on) {
    on.reach = reachCard(reachOf(res, seen && seen.hits, disc, seen && seen.plan),
                         cardForSearch(now));
  }
  // (`res.area`, the street's general area, rides down both to the refusal
  // they may end in: refuseHeldEnd's endArea, never a pin.)
  if (!res.at && res.why === 'nodoor' && placeOf(now)) {
    return searchHeldPlace(key, attempt, disc, asked, res.area);
  }
  // ...and with no place, or none found, the street itself when it is short
  // (searchHeldStreet, the owner's fault of 19 Oct).
  if (!res.at && res.why === 'nodoor') {
    return searchHeldStreet(key, attempt, disc, asked, END_WHY.nodoor, res.area);
  }
  // ...and NOTHING found for the door, however asked: the street alone, as
  // a rough area beside the refusal (searchHeldStreetArea; the owner's
  // DoorDash snap of 24 Oct, "better to route something than nothing").
  if (!res.at && res.why === 'none') {
    return searchHeldStreetArea(key, attempt, disc, endWhyOf(res));
  }
  // ...and 'several' doors that are one general area (the owner, 24 Oct),
  // or a list cut at the limit that is (the DoorDash snap, 19:25), refused
  // as ever, the area kept beside the refusal.
  if (!res.at) {
    refuseHeldEnd(now, endWhyOf(res, 'no house number'), res.area);
    // ...and narrowed by the held card's own miles where they can
    // (bandHeldEnd; the owner, 25 Oct): still the refusal, an area beside it.
    return bandHeldEnd(key, MV.bandCands(res));
  }
  pinHeldEnd(now, res.at, 'server', asked, via);
}

/* ...and the held end by its PLACE, the owner's decision of 17 Oct 2026, asked
 * only after the door search above found the street and not the door: the
 * NucBox's Nominatim, q= the place as read (MV.placeQuery) — the town never
 * sent, as it never is (map-view.js says why) — in the same discBox, and the
 * end only where MV.pickPlace says: a named feature, not a road, whose own
 * name is the place (MV.placeNamed), inside the held card's disc, alone or
 * agreeing. Pinned `by: 'place'`, which /api/status and the panel say. The
 * public geocoder is never asked, and with NUCBOX_SEARCH unset nothing here
 * runs at all (armHeldEnd). The fault it is for: an order's door "1000 <Road>
 * NW, <Town>" on a campus, the road on the NucBox and house 1000 not, the stop
 * named "<Something> Parking Deck" on the phone, and the delivered order held
 * because GPS arrival never armed. */
function searchHeldPlace(key, attempt, disc, asked, area) {
  var h = endHold(key);
  if (!h) return;
  var said = nbxTerm(MV.placeQuery(placeOf(h)) || '');
  if (!said) return searchHeldStreet(key, attempt, disc, asked, END_WHY.noplace, area);
  var target = nbxSearchTarget('q', said, MV.discBox(disc));
  endAsk(key, attempt, target, function (out) {
    var now = endHold(key);
    if (!now || heldEndPin(now)) return;
    var res = MV.pickPlace(out.hits, disc, placeOf(now), out.cutAt);
    memoPick(holdIdOf(now), undefined, 'place', res);
    // ...and the place's refusal measured the same way, for refuseHeldEnd.
    var on = endSearch[holdIdOf(now)];
    if (on && !res.at) {
      on.reach = reachCard(reachOf(res, out.hits, disc, null, { place: true }), cardForSearch(now));
    }
    if (!res.at) {
      return searchHeldStreet(key, attempt, disc, asked, endWhyOf(res, END_WHY.noplace, { place: true }),
                              area);
    }
    pinHeldEnd(now, res.at, 'place');
  });
}

/* ...and last, the held end by its STREET, when the street is short: the
 * owner's fault of 19 Oct 2026. The Trip Planner gave "306 <Name> Ct, <Town>"
 * right; the NucBox's Nominatim holds the court and not house 306 (OSM maps a
 * subdivision's streets long before anyone adds its house numbers), so the
 * door search ended 'no house number', there was no place, and GPS arrival
 * never armed on an order delivered to that court.
 *
 * Asked only after the door search found the street and not the door
 * ('nodoor') and the place fallback found nothing or had nothing to ask, and
 * only with NUCBOX_STREETS set — never the public geocoder. ONE question,
 * through endAsk (nbxCache first, a NucBox not answering handled as the
 * first's): the street index's /api/streets/whole, the street's name as
 * printed (MV.nameAsked) inside the disc's box, which answers every street of
 * that name reaching into the box WHOLE, by its own matcher (streets.js
 * match: case, USPS abbreviations, a directional on one side) — a read that
 * needed the ocr rule is not the same name and is not used. A street is its
 * ways joined at shared nodes, so two courts of one name in two subdivisions
 * are two.
 *
 * Armed only when exactly ONE such street touches the held card's disc (a
 * street too long to send its shape counts as one: unknown is not none) and
 * its whole length is at most SHORT_STREET_M. Then the GPS arrives when a
 * usable fix is within the arrive radius of ANY point of the street's
 * polyline (pinMetres, MV.nearestOn: distance to the segment), with the same
 * DWELL, LEAVE and restaurant guard as a door (a pickup within
 * PICKUP_GUARD_M of any point of it disarms it). The pin is `by: 'street'`
 * (the panel's "● armed by street"), still door level, because a court of a
 * few hundred metres is where the car stops for that door and nowhere else.
 * Otherwise the earlier refusal (`why`) stands, unchanged.
 *
 * SHORT_STREET_M is 600 m, CHOSEN, not measured: no subdivision's geometry
 * is in the repository to fit it to. What it rests on: a cul-de-sac or court
 * is typically 100-400 m; at 600 m the farthest the car can be from the true
 * door and still be "on the street" is about 600 m + the arrive radius, and
 * LEAVE_M (300 m) is measured from the street too, so leaving means leaving
 * the street. A through road of a mile is an arterial and never arms so. */
var SHORT_STREET_M = 600;

function searchHeldStreet(key, attempt, disc, asked, why, area) {
  var h = endHold(key);
  if (!h) return;
  var plan = [asked, h.dropoff].map(function (t) {
    return typeof t === 'string' && t ? MV.searchPlan(t) : null;
  }).filter(function (pl) { return pl && MV.streetRetry(pl); })[0];
  var said = NBX.streets && plan ? nbxTerm(MV.nameAsked(plan) || '') : null;
  if (!said) return refuseHeldEnd(h, why, area);
  var target = streetTarget('whole', { name: said, box: MV.discBox(disc) });
  endAsk(key, attempt, target, function (ans) {
    var now = endHold(key);
    if (!now || heldEndPin(now)) return;
    var one = shortStreetIn(ans, disc);
    if (!one) return refuseHeldEnd(now, why, area);
    pinHeldEnd(now, one.at, 'street', asked);
    now.endPin.lines = one.lines;
    now.endPin.metres = one.metres;
    saveHold(now);
  }, function (body) {
    var a = streetAnswer('whole', body);
    return a.error ? null : a;
  }, function (now) { refuseHeldEnd(now, why, area); });
}

/* ...and a door that NOTHING answered (doorChain's 'none', after its
 * retries): the street alone, asked of the street index as searchHeldStreet
 * asks a court (`whole`, its name as printed less the number, MV.nameAsked),
 * so Map view's question (NbxSearch.streetArea) is answered from nbxCache.
 * Its answer is never a pin: MV.streetArea's rough area, kept as endArea
 * beside the refusal `why`, or the refusal alone. No street index, nothing
 * asked. */
function searchHeldStreetArea(key, attempt, disc, why) {
  var h = endHold(key);
  if (!h) return;
  var plan = typeof h.dropoff === 'string' && h.dropoff ? MV.searchPlan(h.dropoff) : null;
  var said = NBX.streets && plan ? nbxTerm(MV.nameAsked(plan) || '') : null;
  if (!said) return refuseHeldEnd(h, why);
  endAsk(key, attempt, streetTarget('whole', { name: said, box: MV.discBox(disc) }),
    function (ans) {
      var now = endHold(key);
      if (!now || heldEndPin(now)) return;
      refuseHeldEnd(now, why, MV.streetArea(ans, disc));
      // ...and the street's points held to the card's miles (bandHeldEnd;
      // the owner, 25 Oct), a long street's above all, which is no area by
      // itself: its stretch in the disc's box, one name, not cut at its cap.
      if (!NBX.route || !ans || !Array.isArray(ans.names) || ans.names.length !== 1) return;
      // Not through endAsk: an index that does not answer this is no band,
      // never "NucBox down" over a refusal already made.
      bandAsk(streetTarget('stretch', { name: said, box: MV.discBox(disc) }), function (body) {
        var a = streetAnswer('stretch', body);
        return a.error ? null : a;
      }, function (st) {
        if (!st || st.cutAt || st.names.length !== 1) return;
        bandHeldEnd(key, MV.bandSamples(st.lines, disc, MV.BAND_ASKS_MAX, st.names[0]));
      });
    }, function (body) {
      var a = streetAnswer('whole', body);
      return a.error ? null : a;
    }, function (now) { refuseHeldEnd(now, why); });
}

/* The one short street of the index's answer that touches the disc, as
 * {at, lines, metres}, or null: the named check searchHeldStreet arms by. */
function shortStreetIn(ans, disc) {
  if (!ans || ['exact', 'dir', 'junk'].indexOf(ans.how) < 0) return null;
  var touching = ans.streets.filter(function (st) {
    return st.lines === null || st.lines.some(function (l) {
      return l.some(function (pt) {
        return MV.inDisc(disc, { lat: pt[0], lon: pt[1] });
      });
    });
  });
  if (touching.length !== 1) return null;
  var st = touching[0];
  if (!st.lines || st.metres > SHORT_STREET_M) return null;
  return { at: { lat: st.lines[0][0][0], lon: st.lines[0][0][1] },
           lines: st.lines, metres: st.metres };
}

/* How far `p` is from a pin, in metres: from its point, or for a street pin
 * (`lines`, searchHeldStreet) from the nearest point of the street. */
function pinMetres(p, pin) {
  if (pin && Array.isArray(pin.lines)) {
    var near = MV.nearestOn(pin.lines.map(function (l) {
      return l.map(function (pt) { return { lat: pt[0], lon: pt[1] }; });
    }), p);
    if (near) return near.miles * 1609.344;
  }
  return MV.crowMiles(p, pin) * 1609.344;
}

/* ---------- the held order's pickups, searched for by this server ----------
 *
 * The restaurant guard (pickupNearEnd) is only as good as the pickups it is
 * given, and until 3ca870a only Map view gave them (/api/held-pickup): with
 * Map view never opened on a hold the guard held nothing, and searchHeldEnd
 * armed a door next to the restaurant all the same — the case the guard is
 * there for (the 12 Oct replay, at PICKUP_GUARD_M). 3ca870a searched the Trip
 * Planner's pickups, so an order with no planner read — every DoorDash order,
 * and an Uber one whose planner the rig never saw — still left the guard
 * empty. THE OWNER'S DECISION, 18 Oct 2026: the server pins the held order's
 * restaurant itself, so the guard is always on.
 *
 * So when an order is held and NUCBOX_SEARCH is set, this server asks the
 * NucBox for each pickup address on record for it (pickupAsks): the Trip
 * Planner's pickups (MV.heldPickups: street with its town), the store's door
 * a planner or DoorDash's place popup filed on the hold (`fields.pickupAddr`),
 * the door DoorDash's stops card printed under the store's name (`pickupLine`,
 * carried onto the hold at ✓ Took), and an Uber card's "Store (<n> <street>)"
 * (searchPlan's bracket). Each exactly as the held end is asked
 * (searchHeldEnd): searchPlan's street in discBox round the HELD card's disc
 * (MV.discFor — a rough fix widened), chosen by pickInDisc, and the street
 * less its type word once more where the street as printed is not inside the
 * card's reach (MV.streetRetry, retryWanted, pickRetry, afterRetry), and
 * with a directional inside its name the other way where the street was found
 * inside and not the door (MV.dirRetry, dirWanted, afterDir). Map
 * view's own functions, so the page and the server keep one rule.
 *
 * DOOR LEVEL ONLY (pickupDoorPlan): an address with a house number, kept only
 * where pickInDisc finds that number (hasDoor, its own rule). Until the
 * owner's decision a planner pickup with no number was asked for its street
 * and any agreeing answer kept; a street is a mile of road, and a pin kept
 * along it withholds the GPS drop from whatever door happens to be within
 * PICKUP_GUARD_M of it — and is the circle visitPickups marks the restaurant
 * visited by. A pickup with no house number anywhere on record is not asked,
 * and /api/status says so (`pickupsWhy: 'no house number'`); Map view still
 * pins it as it always has, and posts it. A corner ("A & B") is the street
 * index's question, which this server does not ask. The store's NAME is never
 * asked: a chain's name inside a disc is whichever branch, the wrong
 * restaurant at the confidence of the right one.
 *
 * The position is kept as /api/held-pickup keeps one (keepPickupPin), `by:
 * 'server'` with the source it came from (`from`) and, when the type-word
 * retry found it, the street asked (`asked`): one path, so the two cannot
 * keep pickups two ways, and the newest PICKUP_PINS_MAX kept as before. The
 * FIRST valid pin for a pickup text wins, this server's or Map view's
 * (pickupPinFor): a text already pinned is not asked, and an answer that
 * lands after the page pinned it is dropped, as the end's is.
 *
 * The public geocoder is never asked; with NUCBOX_SEARCH unset nothing here
 * sends anything. ONE search per hold and pickup text (`pickSearch.asked`); a
 * NucBox that did not answer is asked again after END_RETRY_MS and at longer
 * waits after, as the end's is (NBX_RETRY_STEPS), and an answer that comes
 * back after the hold changed is dropped. A
 * refusal is kept in memory by text (`pickSearch.why`) — a restart asks again
 * — and /api/status says how many pickups the guard holds and how each was
 * pinned (pickupState). With two orders in the car, or a trip and its Uber
 * add-ons, each order's own card is asked under that order, and the
 * planner's pickups (kept on the first-taken) land on the order whose card
 * names the store (keepPickupPin, pickupOwner). */
// One per order, by holdId: {asked, why, retry} (retry: by text, {a, attempt,
// timer}, a pickup's next ask after 'NucBox down').
var pickSearch = {};

/* The named check: a pickup text's search plan when it is a street with a
 * house number (searchPlan's door), else null. The one rule for "this pickup
 * may be asked", for the asking and for /api/status's reason. */
function pickupDoorPlan(q) {
  var plan = typeof q === 'string' && q ? MV.searchPlan(q) : null;
  return plan && plan.kind === 'street' && plan.door ? plan : null;
}

/* Every pickup address on record for this order that may be asked, as
 * [{q, from}], first source first: 'planner' (its Trip Planner's stops,
 * MV.heldPickups' `q`, the name visitPickups marks it by), the source a filed
 * `fields.pickupAddr` says ('planner', 'popup'; its 'card' is the card's
 * pickup below), and 'card' (DoorDash's printed door `pickupLine`, then the
 * card's pickup itself, which searchPlan reads as a door only in an Uber
 * "Store (<n> <street>)"). A text on it twice is asked once
 * (armHeldPickups' `asked`), under the first source. */
function pickupAsks(h) {
  var out = [];
  // ...each with the STORE's name beside its door where the order says which
  // store that door is (`store`): the planner stop's own name, the card's
  // store for its printed door or a tap's, each listed store for its own.
  // Asked by name along the street only where the door is not found
  // (pickupTail; the owner's snap of 2 Nov), and never for a dropoff.
  // (An Uber card's pickup is "<Store> (<n> <street>)" on one line, its
  // store's name the part before the bracket: MV.bracketStore, the owner's
  // Uber offers of 2 Nov. That name is the card's store, for its own
  // bracketed door below and for a tap's.)
  var cardStore = cardPickupStore(h);
  function add(q, from, store) {
    if (!pickupDoorPlan(q)) return;
    var a = { q: q, from: from };
    if (typeof store === 'string' && store && store !== q) a.store = store;
    out.push(a);
  }
  if (h.planner) {
    MV.heldPickups(h.planner.stops).forEach(function (p) { add(p.q, 'planner', p.name); });
  }
  var f = Assemble.fieldsOf(h).pickupAddr;
  // (A field 'card' is the card's own pickup, Assemble.cardFields: on an Uber
  // order the "<Store> (<n> <street>)" line itself, asked here first, so it
  // takes the name before its bracket here, or the card's own text below
  // would be the same question already asked without it.)
  if (f) {
    add(f.value, f.from, f.from === 'popup' ? cardStore
      : f.from === 'card' ? MV.bracketStore(f.value) : null);
  }
  add(h.pickupLine, 'card', cardStore);
  // ...and every OTHER store's printed door on a DoorDash card with two or
  // more (the hold's `stores`, storesOf; the owner's snaps of 31 Oct): each a
  // pickup of this order, asked exactly as `pickupLine` is (door level only,
  // in the held card's disc), so each store gets its pin, the GPS drop's
  // guard holds every restaurant of the order, and visitPickups marks each
  // behind the car on its own. The first store's door IS `pickupLine`, and a
  // text on the list twice is asked once.
  (Array.isArray(h.stores) ? h.stores : []).forEach(function (st) {
    if (st && typeof st.door === 'string') add(st.door, 'card', st.name);
  });
  add(h.pickup, 'card', MV.bracketStore(h.pickup));
  // ...and, with no door on record at all, the card's STORE by its name (the
  // owner's 23 Oct ride: "Momoyama Ramen & Hawaiian BBQ" on the card and no
  // planner pickup, so the run had no pickup and the guard nothing). Asked
  // inside the held card's disc and pinned only where one place of that name
  // answers (searchHeldPickup, MV.pickPlace): a chain's several branches are
  // still a refusal, 'several answers'.
  if (!out.length && pickupNamePlan(h.pickup)) out.push({ q: h.pickup, from: 'card', name: true });
  return out;
}

/* The STORE's name an order or offer gives beside its pickup's door, or
 * null: Uber's name before its bracketed door ("<Store> (<n> <street>)",
 * MV.bracketStore; the owner's Uber offers of 2 Nov), else the card's pickup
 * as printed (DoorDash's store, its door apart in `pickupLine`). For a
 * pickup's door only (pickupTail): a dropoff is never handed one. */
function cardPickupStore(o) {
  var p = o && typeof o.pickup === 'string' && o.pickup ? o.pickup : null;
  return p ? MV.bracketStore(p) || p : null;
}

/* The card's pickup as a store's name to search (searchPlan's 'name'), or
 * null: never a corner or a street, which are not a store. */
function pickupNamePlan(q) {
  var plan = typeof q === 'string' && q ? MV.searchPlan(q) : null;
  return plan && plan.kind === 'name' && plan.q && /[A-Za-z]{3}/.test(plan.q) ? plan : null;
}

/* The pin kept for this pickup text on any order in the car, or null: the
 * first valid one wins (keepPickupPin), and a text pinned is not asked. */
function pickupPinFor(q) {
  var hit = null;
  heldOrders(Date.now()).forEach(function (o) {
    (Array.isArray(o.pickupPins) ? o.pickupPins : []).forEach(function (p) {
      if (!hit && p.q === q) hit = p;
    });
  });
  return hit;
}

/* The hook, beside armHeldEnd: for each order after the list is written
 * (a ✓ Took among them, with its card's door), when a Trip Planner read lands
 * on one, and at boot. A no-op for a pickup text already asked about on that
 * order, or already pinned. */
function armHeldPickups(h) {
  if (!NBX.search || !h) return;
  var id = holdIdOf(h);
  var on = pickSearch[id] || (pickSearch[id] = { asked: {}, why: {}, retry: {} });
  var asks = pickupAsks(h);
  // Nothing on record this server may ask — /api/status's `pickupsWhy: 'no
  // house number'` — said once in the log (pinSaidNone), unless the page has
  // pinned a pickup of this order already. Only for an order whose card NAMES
  // a pickup: a card that names none (an order taken off the offers page with
  // nothing read) has no pickup to be missing, and said "pickup 'no house
  // number'" with no door for every such order in the suite's first run.
  var named = h.pickupLine || h.pickup || null;
  if (named && !asks.length && !(Array.isArray(h.pickupPins) && h.pickupPins.length)) {
    pinSaidNone(id, 'pickup', 'no house number', named, null);
  }
  asks.forEach(function (a) {
    if (on.asked[a.q] || pickupPinFor(a.q)) return;
    on.asked[a.q] = true;
    searchHeldPickup(id, a, 1);
  });
}

// The order this search is still about, or null.
function pickHold(id) {
  return pickSearch[id] ? heldById(id, Date.now()) : null;
}

/* The per-order state of an order no longer on the list goes with it: its
 * end search and its timer, its pickup searches and theirs, and its arrival.
 * Called by setHeld, so every way an order leaves takes them. */
function forgetHoldsGone(list) {
  var ids = (list || []).map(holdIdOf);
  Object.keys(endSearch).forEach(function (id) {
    if (ids.indexOf(id) !== -1) return;
    if (endSearch[id].timer) clearTimeout(endSearch[id].timer);
    delete endSearch[id];
  });
  Object.keys(pickSearch).forEach(function (id) {
    if (ids.indexOf(id) !== -1) return;
    // Its pickups' retries (NBX_RETRY_STEPS), which run for as long
    // as the order is held and not a moment past it.
    Object.keys(pickSearch[id].retry || {}).forEach(function (q) {
      clearTimeout(pickSearch[id].retry[q].timer);
    });
    delete pickSearch[id];
  });
  Object.keys(arrivals).forEach(function (id) {
    if (ids.indexOf(id) === -1) delete arrivals[id];
  });
  // ...and the arrivals at its pickups (visitPickups).
  Object.keys(pickArrivals).forEach(function (k) {
    if (ids.indexOf(pickArrivals[k].holdId) === -1) delete pickArrivals[k];
  });
}

/* One pickup asked: `a` is pickupAsks' {q, from}. Nothing with no disc
 * round the held card (MV.discFor), which /api/status says (pickupsWhyOf).
 * By doorChain, as the end is asked, less the street index's step (`named`
 * false: searchHeldPickup never asked it), every question through
 * pickupAsk. */
function searchHeldPickup(id, a, attempt) {
  var h = pickHold(id);
  if (!h) return;
  if (a.name) return searchHeldPickupName(id, a, attempt, h);
  var plan = pickupDoorPlan(a.q);
  var disc = heldDisc(h);
  var said = plan ? nbxTerm(plan.street) : null;
  memoStart(id, a.q, { from: a.from, attempt: attempt, plan: plan, disc: disc,
                       skipped: !said ? 'no street to ask' : !disc ? 'no disc' : null });
  // (No disc is /api/status's 'no card fix' (pickupsWhyOf), said once.)
  if (said && !disc) pinSaidNone(id, pinWhichPickup(h, a.q), 'no card fix', a.q, null);
  if (!said || !disc) return;
  var ask = function (target, read, answered, unanswered) {
    pickupAsk(id, a, attempt, target, answered, read, unanswered);
  };
  doorChain(plan, disc, false, ask, function (res, asked, via0, seen) {
    // ...and, no pin, the store's street printed short (pickupTail).
    pickupTail(plan, a.store, disc, res, ask, function (res2, asked2, via) {
      if (via) memoPick(id, a.q, via, res2);
      // (The door's refusal stands whenever pickupTail pinned nothing, so
      // what it measured is the door search's: reachOf over doorChain's.)
      settleHeldPickup(id, a, res2, via ? asked2 : asked,
                       res2 === res ? reachCard(reachOf(res, seen && seen.hits, disc,
                                                        seen && seen.plan), h.card) : null);
    });
  });
}

/* ...AND A STORE'S DOOR WHOSE STREET THE CARD PRINTED SHORT: the owner's snap
 * of 2 Nov 16:31, a DoorDash card's "164 <B> Pkwy, <Town>" under its store's
 * name, OSM's "<A> W <B> Parkway Northwest" with no house number on the
 * NucBox, and the door search's two looser answers disagreeing — no pin for
 * the restaurant, on the offer or the hold. Map view's rule (map-view.js,
 * "a STORE's door, its street printed short"), asked in its words so the two
 * share nbxCache: where `first`, doorChain's answer, pinned nothing
 * (MV.tailWanted) and the pickup has a store's name (`store`) and the street
 * index is set, the index's /tail by MV.tailAsked in the disc's box; then
 * the door by the ONE full name it knows by the tail (MV.tailRetry, held to
 * that street, MV.pickNamed: via 'tail', the full name kept as `asked`),
 * else the store by its name along the street (MV.storeQuery,
 * MV.pickStoreAlong: one place of that name in the disc, within MV.ALONG_M
 * of the street; via 'store'). Otherwise, or with no answer from the NucBox,
 * `first` stands — its refusal is what /api/status says, as before.
 * `ask(target, read, answered, unanswered)` is the caller's, as doorChain's;
 * `done(res, asked, via)` likewise. A pickup's only: no caller hands a
 * dropoff here. ...and an Uber card's pickup the same, its store's name
 * the part before "(<n> <street>)" (MV.bracketStore, cardPickupStore; the
 * owner's Uber offers of 2 Nov), where until then no name was handed and
 * the door's refusal always stood. */
function pickupTail(plan, store, disc, first, ask, done) {
  var name = NBX.streets && disc ? MV.tailAsked(plan) : null;
  var q = store ? MV.storeQuery(store) : null;
  var said = name ? nbxTerm(name) : null;
  if (!said || !q || !nbxTerm(q) || !MV.tailWanted(first)) return done(first, null, null);
  var box = MV.discBox(disc);
  var stand = function () { done(first, null, null); };
  // Marked, so a caller whose own questions end a search as "none" when not
  // answered (earlyDoor) ends these on `first` instead.
  stand.tail = true;
  ask(streetTarget('tail', { name: said, box: box }), function (body) {
    var t = streetAnswer('tail', body);
    return t.error ? null : t;
  }, function (ans) {
    if (!(ans.among > 0)) return stand();
    var byName = function () {
      var near = MV.alongBox(ans, disc);
      if (!near) return stand();
      ask(nbxSearchTarget('q', nbxTerm(q), near), null, function (out) {
        var res = MV.pickStoreAlong(out.hits, disc, q, ans, out.cutAt);
        if (!res.at) return stand();
        done(res, null, 'store');
      }, stand);
    };
    var p2 = MV.tailRetry(plan, ans);
    var said2 = p2 ? nbxTerm(p2.street) : null;
    if (!said2) return byName();
    ask(nbxSearchTarget('street', said2, box), null, function (out) {
      var two = MV.pickNamed(out.hits, disc, p2, out.cutAt);
      if (two.at) return done(two, p2.street, 'tail');
      byName();
    }, stand);
  }, stand);
}

/* ...the store by its name (pickupAsks' `name`): ONE question, the name as
 * searchPlan writes it (storeName) inside the disc's box, the place chosen by
 * the end's own rule for a place (MV.pickPlace: one answer inside the disc,
 * or every one the same place). */
function searchHeldPickupName(id, a, attempt, h) {
  var plan = pickupNamePlan(a.q);
  var disc = heldDisc(h);
  var said = plan ? nbxTerm(plan.q) : null;
  memoStart(id, a.q, { from: a.from, byName: true, attempt: attempt, plan: plan, disc: disc,
                       skipped: !said ? 'no name to ask' : !disc ? 'no disc' : null });
  if (said && !disc) pinSaidNone(id, 'pickup', 'no card fix', a.q, null);
  if (!said || !disc) return;
  var target = nbxSearchTarget('q', said, MV.discBox(disc));
  pickupAsk(id, a, attempt, target, function (out) {
    var res = MV.pickPlace(out.hits, disc, plan.q, out.cutAt);
    // (A refusal keeps how far out the nearest place of that name was, its
    // words' miles: endWhyOf, "place found N mi out, past the reach".)
    settleHeldPickup(id, a, res.at ? res : { why: res.why || 'none', nearest: res.nearest }, null,
                     reachCard(reachOf(res, out.hits, disc, null, { byName: true }), h.card));
  });
}

/* One question for a pickup, answered from nbxCache or asked; `answered(out)`
 * only while the order is still held. A NucBox that does not answer is
 * 'NucBox down' for that text, and the whole search is asked again, from the
 * top, after nbxRetryDelay (or at once on recovery, nbxRecover). A text the
 * page pinned while this was out is not asked about here a second time:
 * keepPickupPin keeps the first, the one place that rule is. */
function pickupAsk(id, a, attempt, target, answered, read, unanswered) {
  function go(out) {
    memoAsk(id, a.q, target, out);
    if (pickHold(id)) answered(out);
  }
  if (nbxCache.has(target)) return go(nbxCache.get(target));
  nbxAsk(target, function (err, body) {
    // `read` turns a street index's answer into what is kept (pickupTail's
    // /tail); a search's is a list, as ever.
    var got = err ? null : read ? read(body) : Array.isArray(body) ? nbxHits(body) : null;
    if (!err && !got) err = read ? 'not an answer' : 'not a list';
    if (err) {
      memoAsk(id, a.q, target, null, err);
      if (!pickHold(id)) return;
      // ...and a question past the door's own (pickupTail's) that is not
      // answered ends the search on the door's answer: the pickup is not
      // said to be "NucBox down" for a question asked after its refusal,
      // and a NucBox on a server from before /tail (a 404) is that.
      if (unanswered) return unanswered();
      pickSearch[id].why[a.q] = 'NucBox down';
      pinSaidNone(id, pinWhichPickup(pickHold(id), a.q), 'NucBox down', a.q, null);
      // Asked again after nbxRetryDelay, every time, for as long as the order
      // is held (NBX_RETRY_STEPS; it was once, after END_RETRY_MS) — one
      // timer per text, kept by text so the NucBox coming back can ask it at
      // once instead (nbxRecover) — and not at all once the text is pinned,
      // by Map view's post or another order's search.
      var retry = pickSearch[id].retry;
      if (!retry[a.q]) {
        retry[a.q] = { a: a, attempt: attempt, timer: setTimeout(function () {
          delete retry[a.q];
          if (pickupPinFor(a.q)) return;
          searchHeldPickup(id, a, attempt + 1);
        }, nbxRetryDelay(attempt)) };
      }
      return;
    }
    nbxRemember(target, got);
    go(got);
  });
}

/* The answer acted on: a door kept `by: 'server'`, or the refusal kept for
 * /api/status in pickInDisc's words (END_WHY, the end's). `asked` is the
 * street the type-word retry found it by, else null. */
function settleHeldPickup(id, a, res, asked, reach) {
  memoPick(id, a.q, a.name ? 'name' : 'door', res);
  // ...and `reach`, what the refusal measured (reachOf), on the memo's
  // verdict and the log line, nowhere that decides.
  var verdict = res && res.at ? { pinned: true, asked: asked || null, lat: res.at.lat, lon: res.at.lon }
                              : { pinned: false, why: endWhyOf(res, 'no house number', { byName: !!a.name }) };
  if (reach && !(res && res.at)) verdict.reach = reach;
  memoVerdict(id, a.q, verdict);
  var now = pickHold(id);
  if (!now) return;
  if (!res.at) {
    pickSearch[id].why[a.q] = endWhyOf(res, 'no house number', { byName: !!a.name });
    pinSaidNone(id, pinWhichPickup(now, a.q), pickSearch[id].why[a.q], a.q, null,
                reach || null);
    return;
  }
  keepPickupPin(now, res.at, a.q, { by: 'server', from: a.from, asked: asked });
}

/* What /api/status says of one order's pickups: how many the guard holds
 * (`pickupsPinned`), how each was pinned (`pickupsHow`, oldest first: `by`
 * 'server' or null for Map view's post, `from` the source this server asked,
 * `asked` the street when the type-word retry found it), and, with none
 * pinned, why (`pickupsWhy`): 'no house number' when no pickup on record has
 * one, 'no card fix' when the held card has no disc, else the last refusal
 * of the first text asked (END_WHY's words, or 'NucBox down'); null while
 * one is still being asked, or with NUCBOX_SEARCH unset, when this server
 * asks nothing and says nothing. */
function pickupState(h) {
  var pins = Array.isArray(h.pickupPins) ? h.pickupPins : [];
  return { pickupsPinned: pins.length,
           pickupsHow: pins.map(function (p) {
             return { by: p.by || null, from: p.from || null, asked: p.asked || null };
           }),
           pickupsWhy: pins.length ? null : pickupsWhyOf(h) };
}

function pickupsWhyOf(h) {
  if (!NBX.search) return null;
  var asks = pickupAsks(h);
  if (!asks.length) return 'no house number';
  if (!heldDisc(h)) return 'no card fix';
  var on = pickSearch[holdIdOf(h)];
  var said = asks.map(function (a) { return on ? on.why[a.q] : null; }).filter(Boolean);
  return said.length ? said[0] : null;
}

/* Keep one of the held order's pickups, from Map view (/api/held-pickup) or
 * this server's own search: at most PICKUP_PINS_MAX, the newest, one per
 * position. `how` is this server's {by, from, asked}, or null for the page.
 *
 * ...ONE per pickup text: the first valid pin for a text wins (the end's
 * rule, /api/held-end), so a pin already kept for it — this server's door or
 * the page's — is not moved by a second opinion, and an arrival or a visit
 * already counted at it stands.
 *
 * ...and the guard asked again there and then. A door armed before its
 * restaurant was known may already have counted the car waiting at the
 * restaurant as an arrival — in the 12 Oct replay a door 50-75 m from the
 * restaurant "arrived" 1 time in 24 at today's 100 m, and 24 in 24 at the
 * 125 m before it — and gpsArrival only stops counting from the next beat. Left on the hold, that arrival is "arrived" on
 * /api/status for a door that is not armed, and should the guard stop holding
 * (a newer pickup pushing this one out of the PICKUP_PINS_MAX kept) the next
 * departure puts the order down on it. So a pickup that puts the armed door
 * inside the guard takes the arrival and the dwell with it. */
function keepPickupPin(h, at, q, how) {
  if (typeof q === 'string' && q && pickupPinFor(q)) return;
  // With two orders in the car, onto the order the pickup is (pickupOwner);
  // one that is nobody's stays where it was asked for, for the guard, which
  // reads every order's pins.
  if (typeof q === 'string' && q && heldOrders(Date.now()).length >= 2) {
    var own = entryOf(q, Date.now());
    if (own) h = own.h;
  }
  var was = null;
  var picks = (Array.isArray(h.pickupPins) ? h.pickupPins : []).filter(function (p) {
    if (p.lat === at.lat && p.lon === at.lon) { was = p; return false; }
    return true;
  });
  // ...named by the text it was searched for (`q`: MV.heldPickups' planner
  // line, or the card's door), which is what the GPS marks visited
  // (visitPickups). A pin with no name — a page from before the field — still
  // guards the door, and is never visited: there is no pickup to say it of. A
  // second opinion at the same position without a name keeps the name it had,
  // and who pinned it.
  var pin = { lat: at.lat, lon: at.lon };
  if (typeof q === 'string' && q) pin.q = q;
  else if (was && was.q) pin.q = was.q;
  var by = how || (was && was.by ? was : null);
  if (by) {
    pin.by = by.by;
    if (by.from) pin.from = by.from;
    if (by.asked) pin.asked = by.asked;
  }
  picks.push(pin);
  h.pickupPins = picks.slice(-PICKUP_PINS_MAX);
  // ...said in the log when this pickup was said unpinned (pinSaidFound):
  // `by` 'server' for this server's search, 'page' for Map view's post.
  if (typeof q === 'string' && q) {
    pinSaidFound(holdIdOf(h), pinWhichPickup(h, q), q, how && how.by ? how.by : 'page',
                 memoAsked(holdIdOf(h), q));
  }
  // Every order's door, since the guard is every order's pickups (see
  // pickupNearEnd): a second order's restaurant can sit beside the first's.
  heldOrders(Date.now()).forEach(function (o) {
    var pin = heldEndPin(o);
    if (pin && pickupNearEnd(o, pin)) {
      delete o.arrivedAt;
      resetArrival(holdIdOf(o));
    }
  });
  saveHold(h);
  // ...and an end refused with candidates waiting for a pickup to measure
  // the distance band from (bandHeldNow; the owner, 25 Oct).
  heldOrders(Date.now()).forEach(bandHeldNow);
}

/* ---------- the held order's pickups, visited -------------------------------
 *
 * The driver: stopping at the held order's restaurant should mark that pickup
 * done, and the panel's next stop, Map view's run and the "on your way" figure
 * move on to the dropoff by themselves. Until this the only way a pickup left
 * them was a planner read that no longer listed it, and Uber's planner keeps
 * a pickup until the driver swipes it in the app.
 *
 * So each held pickup pin that names its pickup (`q`, keepPickupPin) runs the
 * door's own rule (stepAt): inside ARRIVE_M + min(err, 25) for DWELL_MS, then
 * past LEAVE_M on LEAVE_FIXES good fixes. The pickup is marked on LEAVING,
 * not when the dwell is met, and the 12 Oct replay is why (385 min of fixes,
 * the stand-in for each order's restaurant being the longest still stop of
 * 45 s or more between its Took and its door; replayed outside the repo). Of
 * the three orders the drive can replay, two had their stand-in inside the
 * hold: order 1's Took was pressed while the car waited there, order 2's
 * stop was 6.2 min after its Took. Marked on leaving, they were marked 96 s
 * and 56 s after the car left (on 4 s beats; 90 s and 50 s on every fix).
 * Marked at the dwell, it would have been 20 s and 332 s BEFORE it left — the
 * panel saying "Dropoff" for five and a half minutes over a car still waiting
 * for the food. A stop late is the cheap error: the restaurant stays the next
 * stop for a minute or so of driving away from it. Order 3's Took came 7.5
 * min after the car left the longest stop before it, so the GPS has nothing
 * to mark there; that is what the planner's own word is for (plannerVisits).
 * A pin 50 or 75 m off the stand-in still visited in all 8 directions on both
 * orders; 100 m off, in 3 of 8 and 0 of 8. Every other still stop in those
 * holds was 1,987 m or more from the stand-in.
 *
 * Two pickups within SAME_SPOT_M of each other are visited together: two
 * stores in one plaza are one stop for the car, and parked at one it may be
 * outside the other's radius for the whole wait. 150 m is the owner's
 * figure, the guard's (PICKUP_GUARD_M), chosen and not measured.
 *
 * Visited is for good: a later planner read that still lists the pickup does
 * not take it back — the app keeps listing it until the swipe — and the
 * order's end is still the order's end. The result is on the order, and so
 * in holding.json (`pickups`); the dwell's live part is memory, as the
 * door's is, and an arrival is kept on the pickup like the door's so a
 * restart while waiting at the restaurant leaves with it. A journal row
 * (`kind: 'visit'`) says which, never where. Nothing is turned into minutes:
 * a visit moves a stop off the run and changes no time anywhere. */
var SAME_SPOT_M = 150;
// One per pin, by holdId and position: two pins are two circles.
var pickArrivals = {};

function freshArrival(id) {
  return { holdId: id, insideSince: null, lastFixAt: null, outCount: 0,
           skippedMs: 0, refusedFrom: null, refusedTo: null, silentMs: 0, nearAt: null };
}

function pickArrivalOf(h, pin) {
  var key = holdIdOf(h) + '\n' + pin.lat + ',' + pin.lon;
  return pickArrivals[key] || (pickArrivals[key] = freshArrival(holdIdOf(h)));
}

/* The order's own record of one pickup, by its planner line, made the first
 * time either a planner read or a pin names it: `{q}`, and once visited
 * `visited`, `visitedAt` and `by`. Its place in `h.pickups` is the index the
 * journal row gives, so it is never reordered. */
function pickupEntry(h, q) {
  if (!Array.isArray(h.pickups)) h.pickups = [];
  for (var i = 0; i < h.pickups.length; i++) if (h.pickups[i].q === q) return h.pickups[i];
  var e = { q: q };
  h.pickups.push(e);
  return e;
}

/* The one order in the car already holding a record of this pickup, as
 * {h, e}, or null — none, or (never made, but never guessed between) two. */
function entryOf(q, now) {
  var hit = null;
  var many = false;
  heldOrders(now).forEach(function (o) {
    (Array.isArray(o.pickups) ? o.pickups : []).forEach(function (e) {
      if (e.q !== q) return;
      if (hit) many = true;
      hit = { h: o, e: e };
    });
  });
  return many ? null : hit;
}

/* Whose pickup this is, by its planner line: {h, e}, or null for nobody's.
 * With one order in the car, that order's, its record made if it is new.
 * With two, the order that holds a record of it — made when it was the only
 * order, or by a planner read whose cues gave the stop to one order
 * (ownPickups' `of`, in plannerVisits) — and otherwise NOBODY's: a pickup no
 * cue gave an order is never filed under the first one, so its pin guards a
 * door and nothing is ever marked of it. */
function pickupOwner(q, now) {
  var orders = heldOrders(now);
  if (orders.length === 1) return { h: orders[0], e: pickupEntry(orders[0], q) };
  return entryOf(q, now);
}

/* Mark these pickups visited — [{h, e}] — write a row for each and save. The
 * row: {v, kind: 'visit', at, id, seq, holdId, pickup, by}, `pickup` the
 * index in that order's `pickups`. No address and no coordinate: what was
 * visited is in holding.json for as long as the order is, and the journal
 * holds only that one was and when. `id` is the order and the index, which
 * can be visited once, so syncKey's [kind, id, seq] is one row's. */
function markVisited(list, now, by) {
  var rows = [];
  var saved = [];
  list.forEach(function (x) {
    if (x.e.visited) return;
    x.e.visited = true;
    x.e.visitedAt = now;
    x.e.by = by;
    // ...and, for the order's record, when the car's stop there began (the
    // dwell's start, else the arrival) and the odometer since the Took then
    // (orderDriven): the two lines below take them off the pickup, and the
    // record is written after they have gone.
    var cameAt = typeof x.e.dwellFrom === 'number' ? x.e.dwellFrom
      : typeof x.e.arrivedAt === 'number' ? x.e.arrivedAt : null;
    if (cameAt !== null) x.e.reachedAt = cameAt;
    var milesAt = orderDriven(holdIdOf(x.h));
    if (milesAt !== null) x.e.milesAt = Math.round(milesAt * 100) / 100;
    delete x.e.arrivedAt;
    delete x.e.dwellFrom;
    delete x.e.after;
    var id = holdIdOf(x.h);
    var i = x.h.pickups.indexOf(x.e);
    rows.push(JSON.stringify({ v: 1, kind: 'visit', at: now, id: id + '#' + i, seq: now,
                               holdId: id, pickup: i, by: by }) + '\n');
    if (saved.indexOf(x.h) === -1) saved.push(x.h);
  });
  saved.forEach(saveHold);
  if (!rows.length) return;
  appendLines(rows.join(''), function (err) {
    if (err) console.error('journal: could not record a pickup visit: ' + err.message);
  });
}

/* ---------- restaurant waits: the owner's request of 22 Oct 2026 ----------
 *
 * "Make the tool more hands-free and better for optimizing deliveries": how
 * long the car has stood at a store before, measured by the GPS, said on the
 * card that names the store again. A MEASUREMENT, NOT A RULE: it moves no
 * verdict, no state, no rate and no range (AUDITS.md, Settled: no payout
 * floor, no $/mile rule, no re-timing at a pace, no minutes from distance).
 * Two places read it. The card's place line says "usually ~12 min wait
 * (n=5)" (live.html showPlaces; storeWaitNote, the waits at similar hours,
 * since the 7 Nov shift — it said "waited ~4 min avg (3)" over every hour
 * from two), and the on-time hint, the one place the owner's
 * 20 Oct decision lets times be added up, allows that store's MEDIAN wait at
 * its pickup in place of PICKUP_ALLOW_S (onTimeInputs).
 *
 * ONE WAIT is one held order's pickup pinned and visited BY THE GPS
 * (visitPickups, a `visit` row by 'gps'): from the start of the dwell that
 * arrived (`dwellFrom`, the first fix of it inside the arrive radius) to the
 * last counted fix inside that radius before the car left (stepAt's
 * `nearAt`). Not to the visit itself, which is written after the car is
 * LEAVE_M away on LEAVE_FIXES fixes — a minute of driving on 12 Oct (96 s and
 * 56 s), which is not waiting. A pickup the planner marked visited has no
 * dwell and no wait; two stores visited together at one stop (SAME_SPOT_M)
 * are one wait, filed under the pin the car stood at; a restart while
 * waiting keeps `dwellFrom` (on the hold) and measures to the next fix
 * inside, or not at all if the car has left by then.
 *
 * KEYED by the store's pinned position rounded to STORE_GRID_DEG (about 55 m
 * of latitude and 46 m of longitude here) and its name as Assemble.storeKey
 * writes it, so two branches of a chain are two stores. The name is the
 * order's card's pickup less Uber's bracketed street (Assemble.storeOf), else
 * the Trip Planner's name for that stop (MV.heldPickups), and never a door: a
 * "name" that starts with a house number, or a corner, is no name, and the
 * wait is not kept (the end-of-shift report prints these names, and no address).
 *
 * KEPT in store-waits.json beside the journal, like holding.json: the newest
 * STORE_WAITS_KEEP waits of each store, the STORE_WAITS_MAX stores waited at
 * most recently, the position as the rounded cell and nothing finer. Written
 * through a temporary and a rename. Not in the journal: its rows carry no
 * coordinate (Settled), and a wait without its store's place is a wait at
 * every branch of the chain.
 *
 * NOT BACKFILLED. A `visit` row says which order's pickup and when the car
 * had left, and nothing else: no position (the pins live in holding.json only
 * while the order is held) and no dwell start. So the history begins with
 * this build. The end-of-shift report in tools/ measures a past day's waits
 * off the GPS log by name, and prints them; nothing on the rig reads that. */
var STORE_WAITS_KEEP = 10;
var STORE_WAITS_MAX = 500;
// Measured visits a store needs before the card says anything of it, or the
// hint uses it. Two, the owner's figure: one wait is an anecdote.
var STORE_WAITS_MIN = 2;
// The cell a store's position is kept in, in degrees.
var STORE_GRID_DEG = 0.0005;
// An offer's pickup pin is that store's within this of the cell's centre: the
// cell's half-diagonal and a pin's own slack, chosen as SAME_SPOT_M is.
var STORE_NEAR_M = SAME_SPOT_M;
var storeWaitList = null;     // [{key, name, lat, lon, waits: [{at, s}]}], newest last

function storeWaitsPath() {
  return path.join(path.dirname(JOURNAL_PATH), 'store-waits.json');
}

// The list, read once: what the file holds that is well formed, else none.
/* --- what the orders taken really took (the owner, 23 Oct: "make better use
 * of the data to optimize what orders I should take") ----------------------
 *
 * For the offers page's "Card against what it took": each order put down in
 * the window, by its drop row (which carries its Took, `acceptedAt`), with
 * its card's figures off the offer it was taken on. `by` is how it was put
 * down: 'gps' and 'screen' at the door, 'drop' the driver's press (which can
 * be early), 'chooser', and 'replaced' / 'expiry', which measure nothing and
 * the page leaves out. Descriptive only: nothing here moves a verdict, and
 * the time is a clock reading less another, never minutes from distance.
 *
 * ...and a press the GPS went on to finish (finishWatch, the owner's 29 Oct
 * "let me drop it so the computing is treated normally but track the GPS
 * points"): a Drop or chooser row with a `finished` row naming it (same id,
 * `dropAt` its `at`) ends at the finished row's `at`, `by: 'finished-door'`,
 * 'finished-area' or 'finished-stop' (the weakest: the first stop after
 * the car moved off), the press kept as `pressedAt` / `pressedBy`.
 *
 * NOT EVERY DROP ROW IS AN ORDER ENDED. Three kinds are left out, as the
 * order records and the end-of-shift report (its _undone and the
 * final-mark rule) already leave them out:
 *   - a press ↶ Undo took back: restoreDrop's undo row names it (its id and
 *     `dropAt`), as orderRecords reads it;
 *   - `by: 'offers'`, the offers page's ✓ taken back on an order still in
 *     the car (markRoute): a withdrawal of the Took, not a delivery. The
 *     panel's own untick writes no drop row at all;
 *   - any order whose newest word on `accepted` is not a tick — the ✓ taken
 *     back after the order had already left the car, or Passed. Read off the
 *     marks themselves, not the folded offer: an offer nobody marked and one
 *     whose mark was withdrawn fold to the same row.
 * Each became a run of a minute or two, and the order's real end a second
 * run for the same id: a Drop pressed by mistake at 90 s on a $15 card and
 * undone read as $600/hr real at 0.05 of its card, in medians the offers
 * page draws over a few dozen timed orders, in cardVsReal and in the Gold
 * card's orders taken (goldOrders). */
function finishedBy(by) {
  return by === 'finished-door' || by === 'finished-area' || by === 'finished-stop';
}

function takenRuns(rows, floor, offers) {
  var byId = {};
  (offers || []).forEach(function (o) { if (o && typeof o.id === 'string') byId[o.id] = o; });
  var finished = {};
  var undone = {};
  // The newest word on `accepted` per offer id, folded as latestPerOffer
  // folds it (by `at`, the later row winning a tie): taken only if a tick.
  var said = {};
  // Offer ids whose order record names another order carried with it.
  var withOthers = {};
  (rows || []).forEach(function (r) {
    if (r && r.kind === 'undo' && r.undoes === 'drop' && typeof r.id === 'string'
        && typeof r.dropAt === 'number') undone[JSON.stringify([r.id, r.dropAt])] = true;
    if (r && r.kind === 'mark' && typeof r.id === 'string' && r.accepted !== undefined) {
      var when = typeof r.at === 'number' && isFinite(r.at) ? r.at : 0;
      if (!said[r.id] || when >= said[r.id].at) said[r.id] = { at: when, took: r.accepted === true };
    }
    if (r && r.kind === 'finished' && typeof r.id === 'string' && typeof r.at === 'number'
        && typeof r.dropAt === 'number' && r.at >= r.dropAt
        && (r.how === 'door' || r.how === 'area' || r.how === 'stop')) {
      finished[JSON.stringify([r.id, r.dropAt])] = r;
    }
    if (r && r.kind === 'order' && typeof r.offer === 'string'
        && Array.isArray(r['with']) && r['with'].length) withOthers[r.offer] = true;
  });
  var out = [];
  (rows || []).forEach(function (r) {
    if (!r || r.kind !== 'drop' || typeof r.id !== 'string' || typeof r.at !== 'number'
        || typeof r.acceptedAt !== 'number' || r.at < r.acceptedAt) return;
    if (floor && r.acceptedAt < floor) return;
    if (r.by === 'offers' || undone[JSON.stringify([r.id, r.at])]) return;
    if (said[r.id] && !said[r.id].took) return;
    var o = byId[r.id];
    if (!o) return;
    var run = { id: r.id, app: o.app || null, pay: o.pay, minutes: o.minutes, miles: o.miles,
                tookAt: r.acceptedAt, endedAt: r.at, by: r.by || 'drop',
                addon: r.addon === true,
                // How many orders were in the car when it was put down (the
                // drop row's `carried`, written only for two or more).
                carried: typeof r.carried === 'number' && r.carried >= 2 ? r.carried : 1 };
    var f = (run.by === 'drop' || run.by === 'chooser')
      ? finished[JSON.stringify([r.id, r.at])] : null;
    if (f) {
      run.pressedAt = r.at;
      run.pressedBy = run.by;
      run.endedAt = f.at;
      run.by = 'finished-' + f.how;
    }
    if (r.reoffer === true) run.reoffer = true;
    run.together = run.carried >= 2 || withOthers[r.id] === true;
    out.push(run);
  });
  // ...and BOTH orders of a pair are together, not only the one put down
  // first. `carried` is how many were in the car at the moment of the drop
  // (putDown), so of A taken, B taken ten minutes later, A put down, B put
  // down, only A's row says 2. B is the order whose clock ran across A's
  // delivery, and it read as driven alone: on four such pairs of 20-minute
  // cards on 30-minute clocks, the four Bs still read 1.5x where the pairs
  // were 1.0x. So, as the end-of-shift report's _alongside reads it: an
  // order is together when its Took-to-end overlaps another order's, or
  // when its record names another carried with it (`with`, for a partner
  // whose Took fell before the window). Not against an expiry (its end is
  // the card's clock run out, a bound and not a measurement: _alongside's
  // '?') nor a re-offer put down by its own card sent again (the same job,
  // its end that Took).
  var ends = out.filter(function (p) { return p.by !== 'expiry' && p.reoffer !== true; });
  out.forEach(function (run) {
    if (run.together) return;
    run.together = ends.some(function (p) {
      return p !== run && p.id !== run.id && run.tookAt < p.endedAt && p.tookAt < run.endedAt;
    });
  });
  return out;
}

/* The order records in a window, for the offers page (/api/journal's
 * `records`): every `order` row (orderRow) whose Took is at or after
 * `floor`, the NEWEST per order by `at` — an order taken back by ↶ Undo and
 * ended again has two, and the second is its end — less any whose press an
 * undo row names (its offer id and `times.pressed`, the undo row's id and
 * dropAt), as the report leaves that press's drop row out. Oldest Took
 * first, at most ORDER_RECORDS_MAX, the newest kept. Rows as written: the
 * page reads them, nothing here re-derives a figure. */
var ORDER_RECORDS_MAX = 2000;

function orderRecords(rows, floor) {
  var undone = {};
  (rows || []).forEach(function (r) {
    if (r && r.kind === 'undo' && r.undoes === 'drop' && typeof r.id === 'string'
        && typeof r.dropAt === 'number') undone[JSON.stringify([r.id, r.dropAt])] = true;
  });
  var byId = {};
  (rows || []).forEach(function (r) {
    if (!r || r.kind !== 'order' || typeof r.id !== 'string' || typeof r.at !== 'number'
        || r.at < CLOCK_BELIEVABLE_AFTER) return;
    var t = r.times || {};
    if (typeof t.pressed === 'number' && undone[JSON.stringify([r.offer, t.pressed])]) return;
    var took = typeof t.took === 'number' ? t.took : r.at;
    if (floor && took < floor) return;
    if (!byId[r.id] || r.at >= byId[r.id].at) byId[r.id] = r;
  });
  var out = Object.keys(byId).map(function (k) { return byId[k]; });
  out.sort(function (a, b) {
    return ((a.times || {}).took || a.at) - ((b.times || {}).took || b.at);
  });
  return out.slice(-ORDER_RECORDS_MAX);
}

/* The restaurants' waits for the offers page: each store with STORE_WAITS_MIN
 * or more on record, its name, how many and the median in minutes, longest
 * first. The name and nothing of where: no coordinate leaves the rig. */
function storeWaitsOut() {
  return storeWaits().map(function (st) {
    var s = st.waits.map(function (w) { return w.s; }).sort(function (a, b) { return a - b; });
    var mid = percentileOf(s, 0.5);
    // ...and how many were found from the stop pattern (stopWaitsOf, the
    // owner's 7 Nov night: most pickups never pinned), and the worst: what
    // the places report's Store waits tab shows beside the median.
    return { name: st.name, n: s.length, medianMin: Math.round(mid / 6) / 10,
             stops: st.waits.filter(function (w) { return w.how === 'stop'; }).length,
             worstMin: Math.round(s[s.length - 1] / 6) / 10 };
  }).filter(function (w) { return w.n >= STORE_WAITS_MIN; })
    .sort(function (a, b) { return b.medianMin - a.medianMin; });
}

/* --- what $/mile to accept, read off the record (the owner, 24 Oct: "What
 * kind of analysis can be built into the offers page to help me decide what
 * $/mi I should accept? The $/time can have error in it ... but $/mi is
 * always correct", and then "optimize for the best value from real scanned
 * data so I don't sit idle and take what is reasonably the best") ---------
 *
 * Four tables for the offers page, each a DESCRIPTION of the window and
 * nothing else. Nothing here moves a verdict, a state, the target, the
 * advice or the panel; the panel never sees these fields. AUDITS.md,
 * Settled: no $/mile acceptance rule and no payout floor (a $/mile rule
 * replayed 24% below $/hr), no re-timing at a pace, no minutes from
 * distance. So:
 *
 *   perMileSeen  where an offer's raw $/mi (pay over the card's miles,
 *                journal.html's payPerMile, nothing taken off) sits among
 *                the offers SEEN in the window: p25/p50/p75/p90 by app and
 *                trip length, and by app and time of day. A cell of fewer
 *                than PER_MILE_MIN offers carries its count and no figures.
 *   cardVsReal   per app, how the card's minutes compare with the real
 *                ones, Took to put-down, over orders put down AT THE DOOR
 *                (by 'gps' or 'screen', or a press the GPS finished,
 *                'finished-*': takenRuns; a Drop pressed early shortens a
 *                run). Median real/card ratio, its p25-p75, the median
 *                minutes over. An Uber add-on is left out and counted
 *                (`addons`): its card's minutes are only what it adds to the
 *                trip ("+8 min"), and its real time is the trip's. An order
 *                carried with another is left out too and counted beside
 *                (`together`: takenRuns, both orders of a pair, by its drop
 *                row's `carried`, its record's `with` or a Took-to-end that
 *                overlaps another order's). Its clock was
 *                once called its own, and it is not: an order taken while
 *                another was in the car runs Took to put-down across the
 *                other's delivery as well, so two clocks that overlap count
 *                the shared stretch twice. Worked by hand from tools/strategy
 *                .js, which made the same choice: four invented pairs of
 *                20-minute $15 cards on 30-minute clocks, the second taken 10
 *                minutes after the first, read 1.5x the card and $30/hr,
 *                where each pair's 40 minutes against its 40 card minutes was
 *                1.0x and $45/hr. Real MILES are not here: the per-order GPS
 *                miles are worked out by the end-of-shift report off the
 *                GPS logs, one day per run, and nothing on this route has
 *                them; `miles` says so rather than inventing a figure.
 *   realByPerMile  for the same door-measured orders (carried together left
 *                out and counted, those with a $/mi, as above), pay over the real
 *                hours (gross, as takenRuns carries the pay) grouped by the
 *                card's $/mi band, with n and the median.
 *   refigured    each counted offer's $/hr with its card minutes scaled by
 *                its app's MEASURED median real/card ratio (cardVsReal), the
 *                driver's own pad and shopping allowance left as they were:
 *                billed + minutes x (ratio - 1). A clock measurement per
 *                app, never minutes from miles and never a speed: the ratio
 *                multiplies the card's own minutes, so this is not the pace
 *                re-timing refused in Settled. Counted against each row's
 *                own target (the line the panel judged it on; 25 for a row
 *                written without one, as the page assumes): how many cross
 *                it each way. Only for an app with REFIGURED_MIN_RUNS or
 *                more door-measured orders. A REPORT: it is computed here
 *                and printed there and feeds no rule.
 *
 * Aggregates only: counts, ratios and dollars. No id, place or coordinate. */
var PER_MILE_MIN = 8;
var REFIGURED_MIN_RUNS = 5;
var PER_MILE_LENGTHS = [[0, 4, 'under 4 mi'], [4, 8, '4-8 mi'], [8, 12, '8-12 mi'],
                        [12, Infinity, '12+ mi']];
var PER_MILE_RATES = [[0, 1, 'under $1/mi'], [1, 1.5, '$1-1.50/mi'], [1.5, 2, '$1.50-2/mi'],
                      [2, Infinity, '$2+/mi']];

function ppmOf(o) {
  return o && typeof o.pay === 'number' && isFinite(o.pay)
    && typeof o.miles === 'number' && isFinite(o.miles) && o.miles >= 0.1
    ? o.pay / o.miles : null;
}

function rounded(v, dp) {
  return typeof v === 'number' && isFinite(v) ? +v.toFixed(dp) : null;
}

// p25/p50/p75/p90 of `xs`, or only the count under `min`.
function spreadOf(xs, min, dp) {
  var s = xs.slice().sort(function (a, b) { return a - b; });
  var out = { n: s.length, p25: null, p50: null, p75: null, p90: null };
  if (s.length < min) return out;
  out.p25 = rounded(percentileOf(s, 0.25), dp);
  out.p50 = rounded(percentileOf(s, 0.50), dp);
  out.p75 = rounded(percentileOf(s, 0.75), dp);
  out.p90 = rounded(percentileOf(s, 0.90), dp);
  return out;
}

function appsOf(list) {
  var seen = {};
  list.forEach(function (x) { seen[x.app] = true; });
  return Object.keys(seen).sort();
}

function perMileSeen(offers) {
  var rows = (offers || []).filter(function (o) {
    return Advice.trustworthy(o) && ppmOf(o) !== null;
  }).map(function (o) {
    return { app: o.app || 'other', ppm: ppmOf(o), miles: o.miles,
             block: Advice.blockOf(typeof o.firstAt === 'number' ? o.firstAt : o.at) };
  });
  var out = { min: PER_MILE_MIN, n: rows.length, apps: [] };
  appsOf(rows).forEach(function (app) {
    var mine = rows.filter(function (r) { return r.app === app; });
    var all = mine.map(function (r) { return r.ppm; });
    out.apps.push({
      app: app,
      all: spreadOf(all, PER_MILE_MIN, 2),
      lengths: PER_MILE_LENGTHS.map(function (b) {
        return Object.assign({ band: b[2] }, spreadOf(mine.filter(function (r) {
          return r.miles >= b[0] && r.miles < b[1];
        }).map(function (r) { return r.ppm; }), PER_MILE_MIN, 2));
      }),
      // Only the blocks the app was seen in: eight rows of "0" say nothing.
      blocks: Advice.BLOCK_NAMES.map(function (name, i) {
        return Object.assign({ block: name }, spreadOf(mine.filter(function (r) {
          return r.block === i;
        }).map(function (r) { return r.ppm; }), PER_MILE_MIN, 2));
      }).filter(function (b) { return b.n > 0; })
    });
  });
  return out;
}

// The orders put down at the door, with a real time and a card time. Not an
// add-on: its card's minutes are an increment, not the order's own.
function atDoor(t) {
  return !!t && (t.by === 'gps' || t.by === 'screen' || finishedBy(t.by));
}

function doorRuns(taken) {
  return (taken || []).filter(function (t) {
    return atDoor(t) && t.addon !== true && typeof t.pay === 'number'
      && typeof t.minutes === 'number' && t.minutes > 0 && t.endedAt > t.tookAt;
  }).map(function (t) {
    var real = (t.endedAt - t.tookAt) / 60000;
    return { app: t.app || 'other', card: t.minutes, real: real, pay: t.pay,
             ppm: ppmOf(t), ratio: real / t.minutes,
             together: t.together === true || t.carried >= 2 };
  });
}

// The door runs a ratio or a rate may be taken from: not one carried with
// another order, whose clock overlaps the other's (see above).
function aloneRuns(taken) {
  return doorRuns(taken).filter(function (r) { return !r.together; });
}

// How many door runs were left out for that: of those with a $/mi when
// `perMile`, so realByPerMile's count is over the same orders as its `n`.
function togetherRuns(taken, perMile) {
  return doorRuns(taken).filter(function (r) {
    return r.together && (!perMile || r.ppm !== null);
  }).length;
}

function cardVsReal(taken) {
  var runs = aloneRuns(taken);
  var list = taken || [];
  return {
    n: runs.length,
    // Put down some other way (a Drop press, the chooser): not measured here.
    notAtDoor: list.filter(function (t) {
      return t && !atDoor(t) && t.by !== 'replaced' && t.by !== 'expiry';
    }).length,
    // Add-ons put down at the door, left out (see above).
    addons: list.filter(function (t) { return atDoor(t) && t.addon === true; }).length,
    // Put down at the door while another order was in the car: left out of
    // the ratios, and counted here (see above).
    together: togetherRuns(taken),
    // No per-order driven miles reach this route; see above.
    miles: null,
    apps: appsOf(runs).map(function (app) {
      var mine = runs.filter(function (r) { return r.app === app; });
      var ratios = mine.map(function (r) { return r.ratio; }).sort(function (a, b) { return a - b; });
      var over = mine.map(function (r) { return r.real - r.card; }).sort(function (a, b) { return a - b; });
      return { app: app, n: mine.length,
               ratio: rounded(percentileOf(ratios, 0.5), 2),
               ratioP25: rounded(percentileOf(ratios, 0.25), 2),
               ratioP75: rounded(percentileOf(ratios, 0.75), 2),
               overMin: rounded(percentileOf(over, 0.5), 1) };
    })
  };
}

function realByPerMile(taken) {
  var runs = aloneRuns(taken).filter(function (r) { return r.ppm !== null; });
  return {
    n: runs.length,
    together: togetherRuns(taken, true),
    bands: PER_MILE_RATES.map(function (b) {
      var rates = runs.filter(function (r) { return r.ppm >= b[0] && r.ppm < b[1]; })
        .map(function (r) { return r.pay / (r.real / 60); }).sort(function (a, b2) { return a - b2; });
      return { band: b[2], n: rates.length, median: rounded(percentileOf(rates, 0.5), 2) };
    })
  };
}

function refigured(offers, taken) {
  var measured = {};
  cardVsReal(taken).apps.forEach(function (a) { measured[a.app] = a; });
  var rows = (offers || []).filter(Advice.trustworthy);
  var targets = {};
  var apps = appsOf(rows.map(function (o) { return { app: o.app || 'other' }; }));
  return {
    minRuns: REFIGURED_MIN_RUNS,
    apps: apps.map(function (app) {
      var mine = rows.filter(function (o) { return (o.app || 'other') === app; });
      var runs = measured[app];
      var m = runs && runs.n >= REFIGURED_MIN_RUNS && runs.ratio > 0 ? runs : null;
      var out = { app: app, offers: mine.length, runs: runs ? runs.n : 0,
                  ratio: m ? m.ratio : null, n: 0, toPass: 0, toAccept: 0 };
      if (!m) return out;
      mine.forEach(function (o) {
        var billed = typeof o.billedMinutes === 'number' ? o.billedMinutes : o.minutes;
        if (typeof o.perHour !== 'number' || !isFinite(o.perHour)
            || typeof o.minutes !== 'number' || !(o.minutes > 0)
            || typeof billed !== 'number' || !(billed > 0)) return;
        var net = o.perHour * billed / 60;
        var mins = billed + o.minutes * (m.ratio - 1);
        if (!(mins > 0)) return;
        var line = typeof o.target === 'number' ? o.target : 25;
        targets[line] = true;
        var was = o.perHour >= line, now = net / (mins / 60) >= line;
        out.n += 1;
        if (was && !now) out.toPass += 1;
        if (!was && now) out.toAccept += 1;
      });
      return out;
    }),
    // The line, when every row re-figured was judged on the same one.
    target: Object.keys(targets).length === 1 ? +Object.keys(targets)[0] : null
  };
}

/* --- what to aim for (the owner, 30 Oct: "the best areas to work in and
 * realistic $/hr and $/mile to target based on the data") ----------------
 *
 * For the offers page's Targets box: Advice.targets over the window, with the
 * line the page itself judges against (the newest counted row's own target
 * that is not in the future, else 25, journal.html render's rule) and towns
 * off the card (MV.townFor with Advice.area, the map's and the places
 * report's rule; no geocoding). Descriptive: no verdict, state, target or
 * panel reads it. See Advice.targets for the floors and what each part
 * reuses. Aggregates and town names only. */
function targetsOut(offers, taken, rows) {
  var now = Date.now(), line = null;
  for (var i = (offers || []).length - 1; i >= 0; i--) {
    var o = offers[i];
    if (Advice.trustworthy(o) && typeof o.perHour === 'number' && (o.at || 0) <= now) {
      line = typeof o.target === 'number' ? o.target : 25;
      break;
    }
  }
  var target = line === null ? 25 : line;
  // The line is worked out above on every request and is part of the key, so
  // the one way the clock reaches this answer — a row stamped ahead of it
  // coming due — is a different key, not a stale answer (keptAnswer).
  return keptAnswer(targetsKept, rows, offers, JSON.stringify([target, taken]), function () {
    try {
      return Advice.targets(offers, taken, { target: target, key: townOfCard });
    } catch (e) {
      console.error('targets: ' + e.message);
      return null;
    }
  });
}

/* An answer over the journal's rows, kept until the journal changes.
 *
 * targetsOut and goldAnswer were worked out afresh on every request, and they
 * were most of their requests (the server review's second round, Nov 2026):
 * on an invented 15,000-offer journal, /api/journal?days=30 spent 218 ms of
 * 270-370 in Advice.targets, and /api/gold 160 ms of 130-220 in
 * strategy.analyse — identical answers, load after load, while the file did
 * not change. Kept as latestCache keeps the fold: thrown away whole when
 * readJournal hands back another array.
 *
 * KEYED ON WHAT THE ANSWER IS WORKED OUT FROM, not on the request that asked.
 * `offers` is compared row object by row object — latestPerOffer hands back
 * the same objects while the file and the day floor stand, and the window,
 * `until`, `limit` and `hidden` only choose among them — so two requests share
 * an answer exactly when they hand the same rows in the same order, and a
 * `days=30` floor that moves by the millisecond is a new key the moment an
 * offer falls out of it. `also` is everything else the answer reads, as JSON:
 * the orders taken (takenRuns, which has a floor of its own), the line, the
 * Gold settings. Neither Advice.targets nor strategy.analyse reads the clock;
 * the one place `now` reaches either is in what is handed in, and so in the
 * key. A null — a throw, logged — is not kept, so it is logged again.
 *
 * ANSWERS_KEPT per store: the offers page's ranges and the Gold card's 90
 * days, without growing past a handful however many windows are asked. */
var ANSWERS_KEPT = 4;
var targetsKept = { rows: null, n: 0, list: [] };
var goldKept = { rows: null, n: 0, list: [] };

function sameRows(a, b) {
  if (a === b) return true;
  if (!a || !b || a.length !== b.length) return false;
  for (var i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
}

function keptAnswer(store, rows, offers, also, work) {
  if (store.rows !== rows || store.n !== (rows ? rows.length : 0)) {
    store.rows = rows;
    store.n = rows ? rows.length : 0;
    store.list = [];
  }
  for (var i = 0; i < store.list.length; i++) {
    var e = store.list[i];
    if (e.also === also && sameRows(e.offers, offers)) return e.answer;
  }
  var answer = work();
  if (answer === null) return null;
  store.list.push({ offers: offers, also: also, answer: answer });
  if (store.list.length > ANSWERS_KEPT) store.list.shift();
  return answer;
}

/* MV.townFor with Advice.area, remembered by its input: the card's dropoff and
 * pickup, as townFor reads them (String() of each, null and undefined as '').
 *
 * targetsOut was most of /api/journal (the server review, Nov 2026: 81 ms of
 * a 150 ms warm answer for 30 days of an invented 12,000-offer journal, and
 * the All answer in proportion), and most of that was townFor: asked once
 * per row for the hour blocks and again for All hours, and inside it the
 * dropoff's town is worked out twice (townEndFor, then townOf). A busy
 * record has a few hundred distinct dropoffs and pickups, so the same
 * strings were read again and again. Exact: the answer is a function of
 * those two strings and nothing else (Advice.area keeps no state), and the
 * map is keyed on each whole, one inside the other, so no two pairs can
 * share a key. Cleared whole past TOWN_SEEN_MAX pairs. */
var TOWN_SEEN_MAX = 20000;
var townSeen = new Map();       // dropoff -> Map(pickup -> town)
var townSeenN = 0;
function townOfCard(r) {
  var d = r.dropoff == null ? '' : String(r.dropoff);
  var p = r.pickup == null ? '' : String(r.pickup);
  var byPickup = townSeen.get(d);
  if (byPickup && byPickup.has(p)) return byPickup.get(p);
  var town = MV.townFor({ dropoff: d, pickup: p }, Advice.area);
  if (townSeenN >= TOWN_SEEN_MAX) { townSeen.clear(); townSeenN = 0; byPickup = null; }
  if (!byPickup) { byPickup = new Map(); townSeen.set(d, byPickup); }
  byPickup.set(p, town);
  townSeenN += 1;
  return town;
}

function storeWaits() {
  if (storeWaitList) return storeWaitList;
  storeWaitList = [];
  var f = null;
  try {
    f = JSON.parse(fs.readFileSync(storeWaitsPath(), 'utf8'));
  } catch (e) {
    // None yet is the ordinary case; anything else is said, and the file is
    // rewritten by the next wait, as a history it is cheap to lose.
    if (e.code !== 'ENOENT') console.error('store waits: ' + storeWaitsPath() + ': ' + e.message);
  }
  if (f && f.v === 1 && Array.isArray(f.stores)) {
    storeWaitList = f.stores.filter(function (st) {
      return st && typeof st.key === 'string' && typeof st.name === 'string'
        && typeof st.lat === 'number' && typeof st.lon === 'number' && Array.isArray(st.waits);
    }).map(function (st) {
      return { key: st.key, name: st.name, lat: st.lat, lon: st.lon,
               waits: st.waits.filter(function (w) {
                 return w && typeof w.s === 'number' && isFinite(w.s) && w.s >= 0
                   && typeof w.at === 'number';
               }).slice(-STORE_WAITS_KEEP) };
    }).slice(-STORE_WAITS_MAX);
  }
  return storeWaitList;
}

function saveStoreWaits() {
  var tmp = partName(storeWaitsPath());
  try {
    fs.writeFileSync(tmp, JSON.stringify({ v: 1, stores: storeWaits() }));
    fs.renameSync(tmp, storeWaitsPath());
  } catch (e) {
    console.error('store waits: ' + e.message);
    try { fs.unlinkSync(tmp); } catch (e2) { /* never written */ }
  }
}

// A store's name as said, or null for none or for a door, a corner or a
// street. The end-of-shift report's store_name is the same rule, so Restaurant
// waits and the card's "usually" name the same stores; its docstring has the
// fault and the cost. The corner was ' & ', which DoorDash's "Wren Hollow Cir
// NW &, Faketown" slipped past, and an UberX ride's pickup (the rider's street,
// "Jamboreeton Blvd, Faketown") passed whole. Now an '&' anywhere, or a part
// before the comma ending on a street's type (a quadrant after it allowed),
// is no store: Assemble.STREET_SUFFIX, the list offer_parser's STREET_SUFFIX
// is, never a third. The cost: "Market Square, Faketown" and "Ash&Oak Grill"
// get no name and their waits are not kept; "Gateway Center" keeps its own.
var STORE_STREET_HEAD = new RegExp('\\S\\s+' + Assemble.STREET_SUFFIX.source.replace(/^\^|\$$/g, '')
                                   + '\\.?(?:\\s+(?:nw|ne|sw|se|n|s|e|w))?$', 'i');
function storeNameSaid(t) {
  var s = MV.plannerName(Assemble.storeOf(typeof t === 'string' ? t : ''));
  if (!Assemble.storeKey(s) || /^\d/.test(s) || /&/.test(s)
      || STORE_STREET_HEAD.test(s.split(',')[0].trim())) return null;
  return s;
}

// The store a held order's pickup `q` is: its card's, else its planner's.
function storeNameOf(h, q) {
  var card = storeNameSaid(h && h.pickup);
  if (card) return card;
  var stops = h && h.planner && Array.isArray(h.planner.stops) ? h.planner.stops : [];
  var hit = MV.heldPickups(stops).filter(function (p) { return p.q === q; })[0];
  return hit ? storeNameSaid(hit.name) : null;
}

function gridOf(at) {
  return { lat: Math.round(at.lat / STORE_GRID_DEG) * STORE_GRID_DEG,
           lon: Math.round(at.lon / STORE_GRID_DEG) * STORE_GRID_DEG };
}

/* A pickup left by the GPS: its wait kept, if there is one to measure. */
function storeWaitHeard(h, pin, e, nearAt) {
  var from = e && e.dwellFrom;
  if (typeof from !== 'number' || typeof nearAt !== 'number' || nearAt < from) return;
  var name = storeNameOf(h, pin.q);
  if (!name) return;
  var cell = gridOf(pin);
  var key = Assemble.storeKey(name) + '@' + Math.round(cell.lat / STORE_GRID_DEG)
    + ',' + Math.round(cell.lon / STORE_GRID_DEG);
  var list = storeWaits();
  var st = null;
  for (var i = 0; i < list.length; i++) {
    if (list[i].key === key) { st = list.splice(i, 1)[0]; break; }
  }
  st = st || { key: key, name: name, lat: +cell.lat.toFixed(6), lon: +cell.lon.toFixed(6),
               waits: [] };
  st.name = name;
  st.waits = st.waits.concat([{ at: nearAt, s: Math.round((nearAt - from) / 1000) }])
    .slice(-STORE_WAITS_KEEP);
  list.push(st);
  if (list.length > STORE_WAITS_MAX) list.splice(0, list.length - STORE_WAITS_MAX);
  saveStoreWaits();
}

/* What is on record for the store `name`, at `pin` when its pickup is
 * pinned: {n, avgMin, medianS}, or null under STORE_WAITS_MIN visits. Every
 * store of that name (Assemble.sameStore, one i/l slip) within STORE_NEAR_M
 * of the pin; with no pin, only a name that is not a chain's
 * (Assemble.chainName) and whose stores on record are all one place —
 * otherwise which branch is a guess, and a guess is not said. */
function storeWaitFor(name, pin) {
  var hits = storeHits(name, pin);
  var waits = hits ? newestWaits(hits) : [];
  if (waits.length < STORE_WAITS_MIN) return null;
  var sorted = waits.slice().sort(function (a, b) { return a - b; });
  return { n: waits.length, avgMin: Math.max(1, Math.round(sumOf(waits) / waits.length / 60)),
           medianS: Math.round(percentileOf(sorted, 0.5)) };
}

/* The stores on record that `name` at `pin` can be, by storeWaitFor's rule
 * above, or null where which one is a guess. One copy, since the server
 * review (Nov 2026): storeWaitNote had rebuilt this filter for itself, and
 * the next change to the rule would have reached one of them. */
function storeHits(name, pin) {
  var said = storeNameSaid(name);
  if (!said) return null;
  var near = function (a, b) { return MV.crowMiles(a, b) * 1609.344 <= STORE_NEAR_M; };
  var hits = storeWaits().filter(function (st) { return Assemble.sameStore(st.name, said); });
  if (pin && typeof pin.lat === 'number' && typeof pin.lon === 'number') {
    return hits.filter(function (st) { return near(st, pin); });
  }
  if (Assemble.chainName(said) || !hits.every(function (st) { return near(st, hits[0]); })) return null;
  return hits;
}

// ...their newest STORE_WAITS_KEEP waits, in seconds, oldest first.
function newestWaits(hits) {
  var waits = [];
  hits.forEach(function (st) { waits = waits.concat(st.waits); });
  return waits.sort(function (a, b) { return a.at - b.at; }).slice(-STORE_WAITS_KEEP)
    .map(function (w) { return w.s; });
}

// A held order's usual wait at similar hours, for the card (storeWaitNote),
// at its first pin that names a pickup. (A storeWaitOfHold beside it, the
// same pin for storeWaitFor, had no caller anywhere and is gone.)
function storeWaitNoteOfHold(h, now) {
  var pin = (Array.isArray(h && h.pickupPins) ? h.pickupPins : []).filter(function (p) {
    return typeof p.q === 'string';
  })[0] || null;
  return storeWaitNote(storeNameOf(h, pin ? pin.q : null), pin, now);
}

/* ---------- store waits from the stop pattern (the owner, 7 Nov 2026) ------
 *
 * "tonight seemed worse than usual with long wait times for many
 * restaurants ... I seemed to spend too long waiting for orders that reduced
 * how much I could make substantially." The end-of-shift report for that
 * night measured ONE store's wait: a wait was kept only for a pickup pinned
 * and visited by the GPS (storeWaitHeard, above), and 6 of the night's 9
 * pickups were never pinned ("not inside the card's reach", "no door, place
 * not found", "no house number"). The car stood at those stores all the same,
 * and the GPS saw it stand.
 *
 * So every beat's fix also keeps the car's STOPS (stopWatchStep): a run of
 * fixes all within STOP_WAIT_M of the first, no silence over GAP_MS, of
 * STOP_WAIT_MIN_MS or more, kept as {from, to, lat, lon} in memory
 * (stopLog), the newest STOP_LOG_MAX. And when an order leaves the car by a
 * delivery's end (orderRow: Drop, the GPS drop, the chooser), each of its
 * pickups the GPS did not visit is given the first such stop after its Took
 * (stopWaitsOf) that is
 *   - over before its end, by more than STOP_NEAR_MS: a stop running into
 *     the end is the door (and one still going is no stop yet);
 *   - not another order's: not during another order's end (stopEnds: its
 *     door, an order carried alongside), and not within SAME_SPOT_M of a
 *     pickup pin of another order in the car, or of one of this order's own
 *     pickups the GPS visited (that pickup's wait is its visit's);
 * one stop per pickup, in the card's order of its stores (the order the
 * app sends the car in). The record's pickup carries `stop: {from, s}`, two
 * times — no position: journal rows carry none (Settled) — and the wait is
 * kept with the rest (storeStopHeard): in store-waits.json, `how: 'stop'`,
 * under the card's store name and the cell of the CAR'S stop, the measured
 * place, never a pin or an area. A stop two orders shared is one wait.
 *
 * A MEASUREMENT: the stop's last fix less its first, off fixes the gate
 * passed. No pace, no minutes from distance, no approximate point. It moves
 * no verdict, state, rate or range (AUDITS.md, Settled). What it can get
 * wrong is said beside the end-of-shift report's STOP_WAIT_MIN_S, the same
 * rule over the GPS log after the shift: a two-minute stop on the way (a
 * long light, a drive-through queue) is taken for the store, and a store
 * waited at under two minutes is left unmeasured. CHOSEN, NOT MEASURED:
 * 120 s and the gate's FIX_ERR_MAX (50 m) for the stop's reach, the
 * report's own STOP_M; 120 s for STOP_NEAR_MS, the report's NEAR_S. */
// (Both settable from the environment for rpi/test_server.py alone, as
// GPS_GAP_MS is: its fake scanner speaks in seconds, not minutes.)
var STOP_WAIT_MIN_MS = envNumber('STOP_WAIT_MIN_MS', 120000);
var STOP_WAIT_M = 50;
var STOP_NEAR_MS = envNumber('STOP_NEAR_MS', 120000);
var STOP_LOG_MAX = 60;
var stopLog = [];             // [{from, to, lat, lon}], oldest first
var stopStand = null;         // the run of fixes under way: {lat, lon, from, to}
var stopEnds = [];            // [{at, id}]: the newest orders' ends, for stopWaitsOf

/* One beat's fix, for the stops: the run under way grows, or ends (a fix
 * past STOP_WAIT_M of its first, or after a silence over GAP_MS) and is kept
 * when it lasted STOP_WAIT_MIN_MS. The fix as finishStep reads it: the gate
 * passed it and it is inside gps.py's staleness rule. */
function stopWatchStep(beat, now) {
  var f = beat && beat.gps && beat.gps.fix;
  if (!f || f.gpsOk !== true || typeof f.freshFor !== 'number' || !(f.freshFor > 0)
      || typeof f.lat !== 'number' || typeof f.lon !== 'number' || !isFinite(f.lat)
      || !isFinite(f.lon) || typeof f.gpsAge !== 'number' || !isFinite(f.gpsAge)
      || f.gpsAge < 0) return;
  var at = now - f.gpsAge * 1000;
  var s = stopStand;
  if (s && at <= s.to) return;                              // a fix already counted
  if (s && at - s.to <= GAP_MS && MV.crowMiles(s, f) * 1609.344 <= STOP_WAIT_M) {
    s.to = at;
    return;
  }
  if (s && s.to - s.from >= STOP_WAIT_MIN_MS) {
    stopLog.push({ from: s.from, to: s.to, lat: s.lat, lon: s.lon });
    if (stopLog.length > STOP_LOG_MAX) stopLog.splice(0, stopLog.length - STOP_LOG_MAX);
  }
  stopStand = { lat: f.lat, lon: f.lon, from: at, to: at };
}

/* The pickups of `h` the stop pattern times, in place on `row.pickups`
 * (orderPickups' list): see the section's head. `ended` is the order's end,
 * `list` the car as it stood (scanner.held). Returns the waits filed. */
function stopWaitsOf(row, h, ended, list) {
  var took = row && row.times ? row.times.took : null;
  if (typeof took !== 'number' || typeof ended !== 'number' || !Array.isArray(row.pickups)) return [];
  var id = holdIdOf(h);
  // The card's stores, in its order: a batch's two or more, else its one.
  var count = Array.isArray(h.stores) && h.stores.length >= 2 ? h.stores.length : 1;
  var picks = row.pickups.slice(0, count);
  var entries = Array.isArray(h.pickups) ? h.pickups : [];
  var ownPins = Array.isArray(h.pickupPins) ? h.pickupPins : [];
  var visitedPins = ownPins.filter(function (p) {
    return entries.some(function (e) { return e && e.q === p.q && e.visited && e.by === 'gps'; });
  });
  var otherPins = [];
  (list || []).forEach(function (o) {
    if (o === h || holdIdOf(o) === id) return;
    otherPins = otherPins.concat(Array.isArray(o.pickupPins) ? o.pickupPins : []);
  });
  var near = function (st, pins) {
    return pins.some(function (p) {
      return p && typeof p.lat === 'number' && typeof p.lon === 'number'
        && MV.crowMiles(st, p) * 1609.344 <= SAME_SPOT_M;
    });
  };
  // A stop under way at the Took counts from the Took (the driver took the
  // order standing at its store), as the report slices its log at the Took;
  // one at another order's door is refused just below, by that order's end.
  var free = stopLog.map(function (st) {
    return { from: Math.max(st.from, took), to: st.to, lat: st.lat, lon: st.lon };
  }).filter(function (st) {
    if (st.to - st.from < STOP_WAIT_MIN_MS || st.to >= ended - STOP_NEAR_MS) return false;
    if (stopEnds.some(function (e) {
      return e.id !== id && e.at >= st.from && e.at <= st.to + STOP_NEAR_MS;
    })) return false;
    return !near(st, otherPins) && !near(st, visitedPins);
  });
  var filed = [];
  picks.forEach(function (p) {
    if (!p || (p.visited && p.by === 'gps') || !free.length) return;
    var st = free.shift();
    p.stop = { from: Math.round(st.from), s: Math.round((st.to - st.from) / 1000) };
    var name = storeNameSaid(Array.isArray(h.stores) && h.stores.length >= 2
      ? (h.stores[picks.indexOf(p)] || {}).name : h.pickup);
    if (name) filed.push({ name: name, stop: st });
  });
  filed.forEach(function (x) { storeStopHeard(x.name, x.stop); });
  return filed;
}

/* A stop-pattern wait kept with the rest (storeWaits), `how: 'stop'`, under
 * the cell of the car's stop. One stop is one wait however many orders it
 * served: a wait of the same store ending at the same moment is not added
 * twice. */
function storeStopHeard(name, st) {
  var cell = gridOf(st);
  var key = Assemble.storeKey(name) + '@' + Math.round(cell.lat / STORE_GRID_DEG)
    + ',' + Math.round(cell.lon / STORE_GRID_DEG);
  var at = Math.round(st.to);
  var list = storeWaits();
  if (list.some(function (x) {
    return Assemble.sameStore(x.name, name) && x.waits.some(function (w) { return w.at === at; });
  })) return;
  var found = null;
  for (var i = 0; i < list.length; i++) {
    if (list[i].key === key) { found = list.splice(i, 1)[0]; break; }
  }
  found = found || { key: key, name: name, lat: +cell.lat.toFixed(6), lon: +cell.lon.toFixed(6),
                     waits: [] };
  found.waits = found.waits.concat([{ at: at, s: Math.round((st.to - st.from) / 1000), how: 'stop' }])
    .slice(-STORE_WAITS_KEEP);
  list.push(found);
  if (list.length > STORE_WAITS_MAX) list.splice(0, list.length - STORE_WAITS_MAX);
  saveStoreWaits();
}

/* ---------- a store's usual wait, on the offer card (the owner, 7 Nov) -----
 *
 * The note on the card's address line: "usually ~12 min wait (n=5)", the
 * MEDIAN of the measured waits at this card's store — at its GPS visits and
 * from the stop pattern alike, both clock readings less clock readings — at
 * SIMILAR HOURS: those whose time of day is within STORE_WAIT_HOURS_MS of
 * now, either way round the clock, since "tonight seemed worse than usual"
 * is about the evening's waits, not the lunch hour's. Said only with
 * STORE_WAIT_NOTE_MIN of them, which replaces the old note's two: one wait
 * is an anecdote, and two at the same hour are not yet "usually". The
 * stores are storeWaitFor's (the same name near the pin, or a name that is
 * not a chain's with one place on record); a chain's branch with no pin is
 * still a guess, and says nothing.
 *
 * DESCRIPTIVE ONLY. It does not move the $/hr, the verdict, the target, the
 * state or the range — no pace re-timing (AUDITS.md, Settled: "Do not re-time
 * an offer at a pace"). The on-time hint goes on reading storeWaitFor's
 * median, as the owner's decision of 20 Oct allows, and nothing else does.
 * CHOSEN, NOT MEASURED: two hours either way, three waits. */
var STORE_WAIT_HOURS_MS = 2 * 3600000;
var STORE_WAIT_NOTE_MIN = 3;

function storeWaitNote(name, pin, now) {
  // storeWaitFor's rule of which stores (null for a chain with no pin, or a
  // name on record at more than one place) and its floor of visits first.
  var hits = storeHits(name, pin);
  if (!hits || newestWaits(hits).length < STORE_WAITS_MIN) return null;
  var day = 86400000;
  var clock = function (t) {
    var d = new Date(t);
    return ((d.getHours() * 60 + d.getMinutes()) * 60 + d.getSeconds()) * 1000;
  };
  var here = clock(now);
  var s = [];
  hits.forEach(function (st) {
    st.waits.forEach(function (w) {
      var apart = Math.abs(clock(w.at) - here);
      if (Math.min(apart, day - apart) <= STORE_WAIT_HOURS_MS) s.push(w.s);
    });
  });
  if (s.length < STORE_WAIT_NOTE_MIN) return null;
  s.sort(function (a, b) { return a - b; });
  return { n: s.length, usualMin: Math.max(1, Math.round(percentileOf(s, 0.5) / 60)) };
}

/* One heartbeat, for the pickups: each named pin of each order in the car,
 * stepped by stepAt, and on leaving one, every pickup pinned within
 * SAME_SPOT_M of it marked visited with it — each under the order it is
 * (pickupOwner), and one that is nobody's not at all. */
function visitPickups(beat, now) {
  var orders = heldOrders(now);
  orders.forEach(function (h) {
    (Array.isArray(h.pickupPins) ? h.pickupPins : []).forEach(function (pin) {
      if (typeof pin.q !== 'string') return;
      var own = pickupOwner(pin.q, now);
      if (!own || own.e.visited) return;
      var arr = pickArrivalOf(h, pin);
      var step = stepAt(arr, beat, now, pin, !!own.e.arrivedAt);
      if (step === 'arrive') {
        own.e.arrivedAt = now;
        // ...and when the dwell that arrived began, the start of the wait
        // (storeWaitHeard): on the hold, so a restart while waiting keeps it.
        own.e.dwellFrom = arr.insideSince;
        saveHold(own.h);
      }
      if (step !== 'left') return;
      storeWaitHeard(own.h, pin, own.e, arr.nearAt);
      var here = [];
      orders.forEach(function (o) {
        (Array.isArray(o.pickupPins) ? o.pickupPins : []).forEach(function (p) {
          if (typeof p.q !== 'string') return;
          if (MV.crowMiles(p, pin) * 1609.344 > SAME_SPOT_M) return;
          var other = pickupOwner(p.q, now);
          if (other) here.push(other);
        });
      });
      markVisited(here, now, 'gps');
    });
  });
}

/* A Trip Planner read landing on the order: its pickups recorded, and one it
 * listed before and lists no longer marked visited, `by: 'planner'` — the
 * app's own word that the stop is behind the car.
 *
 * "No longer lists" means the list has MOVED PAST it: this read shows a stop
 * a read that listed the pickup showed after it (`after`). A read cut
 * short above the pickup — the screen's foot, a stop block that grew — does
 * not list it either, and that is not a visit; a pickup marked by that would
 * put the dropoff next with the restaurant still ahead, and visited is for
 * good. A read that lists the pickup leaves a visited one visited.
 *
 * ...and only off a read that shows the list from its TOP (`top`: the
 * sighting's page.top, planner_ends' title-over-the-first-stop, found by the
 * read's `at`, Assemble.pageOf). A read scrolled down shows the stops after
 * the first pickup without it, which is the shape of "moved past" exactly;
 * it marks nothing. A planner line with no sighting of its read is not
 * known to show the top, and marks nothing either.
 *
 * With two orders in the car each pickup is recorded under the order its
 * cues give it (ownPickups' `of`), and one they give neither is recorded
 * under nobody (pickupOwner). */
function stopKey(s) {
  if (!s || !s.kind) return null;
  var k = s.kind === 'pickup' ? MV.pickupKey(s) : (s.line || s.street || s.name || null);
  return k ? s.kind + '\n' + k : null;
}

function plannerVisits(h, stops, now, top, heldWas) {
  var keys = stops.map(stopKey);
  var listed = [];
  var orders = heldOrders(now);
  stops.forEach(function (s, i) {
    var q = s && s.kind === 'pickup' ? MV.pickupKey(s) : null;
    if (!q) return;
    listed.push(q);
    var own = orders.length < 2 ? h : (s.of ? heldById(s.of, now) : null);
    var had = entryOf(q, now);
    var e = had ? had.e : own ? pickupEntry(own, q) : null;
    if (!e || e.visited) return;
    // Added to, never cut: a read showing less after the pickup is a read
    // cut shorter, not evidence that what it no longer shows is gone.
    e.after = (e.after || []).concat(keys.slice(i + 1).filter(function (k) {
      return k && (e.after || []).indexOf(k) === -1;
    }));
  });
  // Written when this read changed the orders — its stops, a pickup's record,
  // the stops seen after one — and not otherwise. `heldWas` is the list as
  // text before the caller put this read's stops on the order. It wrote
  // holding.json on every planner line, and the scanner reads the planner on
  // its own as often as SCREEN_AUTO_EVERY (rpi/scan_pi.py, 10 s) while an
  // order is held: the same bytes onto the SD card, over and over.
  if (JSON.stringify(scanner.held) !== heldWas) saveHold(h);
  if (!top) return;
  var gone = [];
  orders.forEach(function (o) {
    (Array.isArray(o.pickups) ? o.pickups : []).forEach(function (e) {
      if (!e.visited && listed.indexOf(e.q) === -1
          && (e.after || []).some(function (k) { return keys.indexOf(k) !== -1; })) {
        gone.push({ h: o, e: e });
      }
    });
  });
  markVisited(gone, now, 'planner');
}

/* One heartbeat. Returns what the panel is told on that beat: whether the car
 * is at a held order's dropoff now. Puts an order down on the departure from
 * its own door — each order by its own pin and its own arrival, so leaving
 * one door puts down that order and no other. */
function gpsArrival(beat, now) {
  var at = false;
  heldOrders(now).slice().forEach(function (h) {
    if (arriveOne(h, beat, now)) at = true;
  });
  return at;
}

/* One beat's step at one pin, for whatever stands there — a held order's door
 * (arriveOne) or one of its pickups (visitOne): ONE rule for "the car stopped
 * here, then left", so a door and a restaurant cannot come to mean two things
 * by it. `arrived` is whether that place's arrival is already counted.
 * Returns null when the beat brings no fix to count, else what this fix did:
 *   'out'    outside the arrive radius (the dwell, if any, is reset)
 *   'in'     inside it, the dwell not yet met
 *   'arrive' inside it, and the dwell met on this fix
 *   'at'     arrived before, and still within LEAVE_M
 *   'going'  arrived before, and past LEAVE_M on fewer than LEAVE_FIXES
 *   'left'   arrived before, and past LEAVE_M on LEAVE_FIXES in a row
 * The numbers are the 12 Oct replay's, at the head of this section. */
function stepAt(arrival, beat, now, pin, arrived) {
  var fix = countableFix(beat, now, arrival);
  if (!fix) return null;
  var gap = arrival.lastFixAt === null ? Infinity : fix.at - arrival.lastFixAt;
  // A gap the gate's refusals filled: no silence in it over GAP_MS, from the
  // last counted fix through the run to this one, and no longer than
  // REJECTED_GAP_MS in all.
  var refused = arrival.refusedTo !== null && gap <= REJECTED_GAP_MS
    && Math.max(arrival.silentMs, fix.at - arrival.refusedTo) <= GAP_MS;
  arrival.lastFixAt = fix.at;
  arrival.refusedFrom = arrival.refusedTo = null;
  arrival.silentMs = 0;
  var metres = pinMetres(fix, pin);
  var within = ARRIVE_M + Math.min(fix.err, ARRIVE_ERR_CAP_M);
  // The last counted fix inside the arrive radius: when the car was last AT
  // the place, which a restaurant's wait is measured to (visitPickups,
  // storeWaitHeard). It changes no answer this function gives.
  if (metres <= within) arrival.nearAt = fix.at;
  if (!arrived) {
    if (metres > within) { arrival.insideSince = null; return 'out'; }
    if (arrival.insideSince === null || (gap > GAP_MS && !refused)) {
      arrival.insideSince = fix.at;
      arrival.skippedMs = 0;
    } else if (gap > GAP_MS) {
      arrival.skippedMs += gap;       // inside on both sides; not counted
    }
    return fix.at - arrival.insideSince - arrival.skippedMs < DWELL_MS ? 'in' : 'arrive';
  }
  if (metres <= LEAVE_M) { arrival.outCount = 0; return 'at'; }
  arrival.outCount += 1;
  return arrival.outCount < LEAVE_FIXES ? 'going' : 'left';
}

function arriveOne(h, beat, now) {
  var arrival = arrivalOf(holdIdOf(h));
  var pin = heldEndPin(h);
  if (!pin || pickupNearEnd(h, pin) || notOneCustomer(h)) return false;
  var step = stepAt(arrival, beat, now, pin, !!h.arrivedAt);
  if (step === 'arrive') {
    h.arrivedAt = now;
    saveHold(h);   // the arrival survives a restart in the driveway
    return true;
  }
  if (step === 'at') return true;
  if (step !== 'left') return false;
  putDown(now, 'gps', function () {
    var left = holding(now);
    var said = { gpsDrop: { at: now, saidForMs: GPS_DROP_SAID_MS } };
    // With an order left in the car the panel is told which one went and what
    // is left, on the same message: a gpsDrop alone means "nothing held".
    if (left) {
      said.gpsDrop.holdId = holdIdOf(h);
      said.gpsDrop.pay = numOrNull(h.pay);
      said.holding = heldForPanel(left);
      said.orders = ordersForPanel(now);
    }
    broadcast(said);
  }, [h]);
  return false;
}

/* Put orders in the car down, and write a drop row for each: the one path both
 * Drop (/api/delivered) and the GPS take. `by` is 'gps' for the second and
 * absent from the row for a press, so rows written before this are the shape
 * they always were. `which` is the orders to put down, as heldOrders gave
 * them; absent, the first-taken — the only one there is while one is all the
 * car carries. `done(wasHolding)`. See /api/delivered for the row. */
function putDown(now, by, done, which) {
  // heldOrders(), not the raw list, and asked BEFORE the list is rewritten.
  var live = heldOrders(now);
  // How many orders were in the car at the moment: a drop row written with
  // two held says so (`carried: 2`), because its `at - acceptedAt` is then an
  // elapsed time for the named order only if the press named the right one.
  var carried = live.length;
  var dropped = (which || live.slice(0, 1)).filter(function (h) {
    return live.indexOf(h) !== -1;
  });
  // ...and, asked for no order in particular, one with no stated time goes as
  // well: it is never counted as carried, and Drop always cleared the slot.
  var cleared = which ? [] : scanner.held.filter(function (h) {
    return dropped.indexOf(h) === -1 && holdEnds(h) === null;
  });
  setHeld(scanner.held.filter(function (h) {
    return dropped.indexOf(h) === -1 && (which || holdEnds(h) !== null);
  }));
  // ...and that order's record, which is the only row it gets (no drop row:
  // nothing ever counted it), so the record of what left the car is whole.
  orderRowsAlone(cleared, 'drop', now, { pressed: now });
  if (!dropped.length) return done(false);
  var rows = dropped.map(function (d) {
    var row = { v: 1, kind: 'drop', at: now, id: d.id, seq: now,
                acceptedAt: d.acceptedAt };
    if (by) row.by = by;
    if (carried >= 2) row.carried = carried;
    // ...and how its end was pinned, or why not (pinOutcome).
    return JSON.stringify(asAddOnRow(withOutcome(row, d), d)) + '\n';
  });
  // ...and an order the DRIVER put down (a press of Drop, or the chooser's
  // pick) is finished quietly in the background (finishWatch): the computing
  // has already let it go, above; the GPS goes on looking for its door.
  // Before the append, so each order's record below knows whether a watch
  // opened for it (the append is the only wait here, and nothing in the
  // watch reads the row).
  if (by === null || by === 'chooser') {
    dropped.forEach(function (d) { finishWatch(d, now, by, live, dropped.length > 1); });
  }
  // ...and each order's record (orderRow): in this append, or — for an order
  // the GPS is now watching — kept on its watch until the watch ends, so the
  // one row has the end the GPS saw (orderWatchLine).
  var waited = false;
  dropped.forEach(function (d) {
    // A press (Drop, the chooser, the offers page) is the driver's moment
    // and is kept as `pressed`; the GPS and a screen are no press.
    var rec = orderRow(d, by || 'drop', now, {
      pressed: !by || by === 'chooser' || by === 'offers' ? now : null, carried: carried });
    var w = finishing.filter(function (x) { return x.holdId === holdIdOf(d) && x.dropAt === now; })[0];
    if (w) {
      w.record = rec;
      waited = true;
    } else {
      rows.push(orderLine(rec));
    }
  });
  if (waited) saveFinishing();
  appendLines(rows.join(''), function (err) {
    if (err) console.error('journal: could not record a drop: ' + err.message);
    done(true);
  });
  // ...and an address waiting to be someone's is dropped if one of the orders
  // it was waiting between has gone (Assemble.retryUnowned).
  retryPool();
  // ...and an order put down AT its door — the GPS (the car stopped at its
  // pinned door and left) or the app's own completion screen — is a planner
  // door behind the car (planPassed). Not a press: the owner drops orders
  // early on purpose (finishWatch, 29 Oct), so Drop says nothing about where
  // the car has been; its watch says it later, if it finishes at the door.
  if (by === 'gps' || by === 'screen') {
    planPassed(dropped.map(function (d) { return d.dropoff; }), by, now);
  }
}

/* ---------- finishing a dropped order: the GPS goes on watching -------------
 *
 * The owner, 29 Oct 2026: "I do drop deliveries early to avoid it computing
 * the value for incoming deliveries that won't be stacked onto the order I am
 * running, could it let me drop it so the computing is treated normally but
 * track the GPS points?" — and then "Go ahead and build it, fast track to
 * experimental."
 *
 * So a press of Drop (and the chooser's put-down) is EXACTLY what it was for
 * everything that computes: the order leaves the list, the stack line and the
 * advice weigh the next card alone, the drop row is putDown's as it always
 * was. What is added is a WATCH, kept beside the list and never in it: for
 * that order, where it ends, and until when, and the GPS fixes the GPS drop
 * already counts (the beat, gpsArrival) are put against it. When the car gets
 * there, one journal row says so, and that is all:
 *
 *   {v: 1, kind: 'finished', at, id, seq, holdId, how, dropAt}
 *
 * `at` the start of the stop that finished it (the car's arrival, not its
 * departure: a stop's start is the one moment all three rules below agree
 * on), `seq` the same moment so the sync keys it as one row (syncKey's
 * [kind, id, seq]), `dropAt` the drop row's own `at`, which names the press
 * it finishes as the undo row names the drop it takes back, and `how`:
 *
 *   'door'  the order had a door-level end pin (heldEndPin) the GPS drop
 *           would have armed on (not beside a pickup: pickupNearEnd; one
 *           customer: notOneCustomer), and the car arrived there by THE SAME
 *           rule the GPS drop arrives by (stepAt: ARRIVE_M plus the fix's
 *           error, capped, for DWELL_MS, no silence over GAP_MS).
 *   'area'  no such pin, but its end was refused with an approximate area
 *           (refuseHeldEnd's endArea, `approx`): the first stop — every fix
 *           within the arrive radius of the stop's first, for DWELL_MS, no
 *           silence over GAP_MS — whose first fix is within FINISH_AREA_M of
 *           the area, or half the area's spread where that is more, capped at
 *           FINISH_AREA_CAP_M.
 *   'stop'  no end at all: the first such stop, anywhere, but only once the
 *           car has been FINISH_MOVE_MI from where it stood at the press (the
 *           last good fix, or the first after it), so the restaurant, or the
 *           kerb the press was made at, is not taken for the door. WEAKER
 *           than the other two: a stop for fuel or a red light held a minute
 *           finishes it as well as the customer's door does, and every reader
 *           (the end-of-shift report, the places report) prints the word.
 *
 * NO FIX SPEED: the receiver's speed is not on the beat, so "stopped" is the
 * shift report's own definition of a stop (STOP_M there), with this file's
 * arrive radius and dwell. A run of fixes the gate refused does not bridge a
 * silence here as it does for the door (stepAt): a refused run resets the
 * stop, which can only make a finish later, never earlier.
 *
 * THE WINDOW is the order's own clock, holdEnds — its card's minutes x
 * HOLD_OVERRUN plus HOLD_GRACE_MS from the Took, the moment the server would
 * have stopped counting it had it been carried, and the shift report's rule
 * for an expiry. A stop that begins after it finishes nothing, and the watch
 * is forgotten with no row: the press then stands as the end, which is what
 * it was before this existed. A new Took does NOT end a watch: the driver may
 * well finish the old order first. At most FINISH_MAX at once, the oldest
 * forgotten first.
 *
 * NO WATCH is kept for an order with no stated minutes (no window, and no
 * drop row either), for an order the GPS had already seen arrive at its door
 * when Drop was pressed (`arrivedAt`: the press was made at the door, and is
 * the end), or for an order back on the list (setHeld forgets it: that is
 * how ↶ Undo cancels the watch its Drop opened, and how a re-Took does).
 *
 * DRIVEN MILES (FINISH_DRIVEN). The owner presses Drop early, often while
 * still waiting at the restaurant (whose pickup is seldom pinned: 7 of 10 on
 * 29 Oct), and wants the GPS to finish it; but a press is also made AT the
 * door, and then the stop rule finished the order at the first stop after
 * the car LEFT. The 29 Oct shift, replayed through these rules on its GPS
 * log (it ran an older build until 19:01; the two `finished` rows after it
 * matched the replay to 8 s and 26 s): order #8's chooser was pressed in a
 * 5.6 min stop at its door, and the rule finished it 4.3 min later at a stop
 * of 1.1 min 0.42 mi on (a traffic light, by its length). What tells the two
 * presses apart is how far the order has been driven: the shift report's
 * SHORT_MILES evidence, delivered orders at 0.64 of their card's miles and
 * up, early presses at 0.00-0.30. So the GPS miles since the order's Took
 * (finishOdo, the shift report's own measure: a step counted once the car
 * is FINISH_JITTER_M from the last one counted, a silence bridged in a
 * straight line, which can only undercount) are put against FINISH_DRIVEN
 * of the card's miles (`need`; an add-on's are what it adds, so its trip's
 * card miles plus them, `of` still held, else none):
 *   - A press made STANDING STILL (the car within the arrive radius of where
 *     it stood for DWELL_MS: finishStand) with the miles already driven is
 *     the end, as `arrivedAt`'s is: no watch. On 29 Oct #5, #8 and #10 were
 *     pressed standing in stops of 4.0-5.6 min at their doors, driven 1.7-2.5
 *     times their `need`; #2 (a 0.5 mi card, 0.24 of 0.30 mi driven) stays
 *     a door watch, or none once the GPS has seen it arrive.
 *   - Otherwise the watch opens, and a stop ('stop', or 'area') finishes it
 *     only once the miles are driven. A door's arrival needs no miles. With
 *     no `need` (no card miles, an add-on whose trip is gone) no 'stop'
 *     watch is opened, and a door or an area is watched without the test.
 * Replayed, #3 and #4, put down together at a light 18 min after the Took
 * with 2.06 of 5.76 and 7.26 mi driven, do not finish at the 1.0 min stop
 * 0.49 mi on (#3 is an area watch, #4 has no watch: below), and #6 (pressed driving away from its restaurant, 7.35 of 2.58
 * mi) still finishes at its 2.6 min stop. #1, put down standing at the
 * restaurant 2 min after its Took for an order its trip no longer held, is
 * still finished by the weakest rule at the first stop past its miles (a 1.0
 * min stop at 18:04): no GPS rule tells a cancelled order from a carried one.
 *
 * ...AND NO 'stop' WATCH when ONE PRESS PUT DOWN MORE THAN ONE ORDER (the
 * chooser's "both"): the stop rule asks no place, so both watches would end
 * at the same first stop, though the two orders have two doors. The shift's
 * 18:02 chooser put down a trip and its add-on, two customers; the stop rule
 * finished the add-on at a 1.0 min stop 2 min later, 0.49 mi on, and the
 * trip's next stops of two minutes or more (2.4 and 8.0 min, its doors by
 * every sign the log gives) came 19 and 34 min after the press. A watch with
 * a door or an area of its own is still kept for each.
 *
 * NOTHING ELSE. No panel word, no control (Settled: no seventh bar control),
 * no verdict, advice or stack line, no GPS drop of any order in the car, and
 * nothing is pressed on the phone (Settled). The row carries ids and times
 * only: no coordinate goes in the journal, as no drop row carries one.
 *
 * KEPT like the list: finishing.json beside the journal (holding.json's
 * reasoning, through a temporary and a rename, written synchronously at the
 * moments it changes — a watch opened, moved, finished, forgotten — never per
 * fix), so a restart mid-delivery keeps the watch. Its coordinates (the end,
 * where the press was made) stay in that file, as the pins stay in
 * holding.json. The dwell under way is memory, as the GPS drop's is: a restart
 * starts it again. */
var FINISH_MAX = 3;
var FINISH_AREA_M = 150;        // chosen, not measured: a block either way
var FINISH_AREA_CAP_M = 400;    // ...and no wider than this, however spread
var FINISH_MOVE_MI = 0.2;       // chosen: past a restaurant's car park
// The share of the card's miles driven since the Took that makes a stop a
// delivery's (see DRIVEN MILES above). CHOSEN, NOT MEASURED: under the 0.64
// the lowest delivered order on file reached (the end-of-shift report's SHORT_MILES
// note), well over the 0.30 the highest early press did.
var FINISH_DRIVEN = 0.6;
// A step of the odometer: the shift report's JITTER_M (the GPS gate's own
// FIX_ERR_MAX), so a car parked does not drive by its fixes' wander.
var FINISH_JITTER_M = 50;
// How old the last good fix may be and still say where the press was made.
var FINISH_PRESS_FIX_MS = 120000;
var finishing = [];             // the watches, oldest first
var finishLive = {};            // holdId -> the dwell under way (memory)
var finishLastFix = null;       // {lat, lon, at}: the newest good fix seen
// ...and where the car stands, and since when: {lat, lon, from, to}, the
// first and newest good fix of the run within the arrive radius of its first
// (ARRIVE_M plus the fix's error, capped, no silence over GAP_MS: stepAt's
// circle). Memory only: after a restart a press is watched as before it.
var finishStand = null;
// ...and the odometer: {miles, at: {lat, lon}} the GPS miles counted since
// this process started, and the last fix a step was counted to; and each
// order in the car's reading at its Took (holdId -> miles), memory only, so
// an order carried over a restart counts from the restart (fewer miles: a
// press more often watched, a stop later accepted, never earlier).
var finishOdo = { miles: 0, at: null };
var finishTookOdo = {};

function finishPath() {
  return path.join(path.dirname(JOURNAL_PATH), 'finishing.json');
}

function saveFinishing() {
  var tmp = null;
  try {
    if (finishing.length) {
      tmp = partName(finishPath());
      fs.writeFileSync(tmp, JSON.stringify({ v: 1, watches: finishing }));
      fs.renameSync(tmp, finishPath());
    } else {
      fs.unlinkSync(finishPath());
    }
  } catch (e) {
    if (e && e.code !== 'ENOENT') console.error('finishing: ' + e.message);
    if (tmp) { try { fs.unlinkSync(tmp); } catch (e2) { /* never written */ } }
  }
}

// One watch off the file, or null.
function finishFromFile(w) {
  if (!w || typeof w !== 'object' || typeof w.id !== 'string' || typeof w.holdId !== 'string'
      || typeof w.dropAt !== 'number' || typeof w.ends !== 'number' || !w.to
      || ['door', 'area', 'none'].indexOf(w.to.kind) === -1) return null;
  if (w.to.kind !== 'none' && !(isFinite(w.to.lat) && isFinite(w.to.lon))) return null;
  if (w.from !== null && !(w.from && isFinite(w.from.lat) && isFinite(w.from.lon))) w.from = null;
  if (typeof w.movedAt !== 'number') w.movedAt = null;
  if (typeof w.need !== 'number' || !isFinite(w.need)) w.need = null;
  if (typeof w.driven !== 'number' || !isFinite(w.driven)) w.driven = 0;
  return w;
}

/* Read back once, at boot, after loadHolding: a watch past its window, or for
 * an order the list holds again, is forgotten. Returns how many are kept. */
function loadFinishing() {
  var f = null;
  var raw = null;
  try { raw = fs.readFileSync(finishPath(), 'utf8'); } catch (e) { raw = null; }
  if (raw !== null) {
    try {
      f = JSON.parse(raw);
    } catch (e) {
      // loadHolding's rule, for the same reason. A file that does not parse
      // was read as no watches and said nothing, and saveFinishing below then
      // removed it: every order a watch was keeping lost its order row, with
      // no line anywhere (the server review, Nov 2026, measured with the
      // file's last nine bytes cut off). Said now, and kept aside.
      f = null;
      var aside = finishPath() + '.bad';
      var kept = true;
      try { fs.renameSync(finishPath(), aside); } catch (e2) { kept = false; }
      console.error('finishing: ' + finishPath() + ' could not be read (' + e.message
                    + '), so no watch on an order put down is restored'
                    + (kept ? '; it is kept as ' + aside : ''));
    }
  }
  var now = Date.now();
  var held = (scanner.held || []).map(holdIdOf);
  var all = (f && f.v === 1 && Array.isArray(f.watches) ? f.watches : []).map(finishFromFile)
    .filter(Boolean);
  finishing = all.filter(function (w) {
    return w.ends > now && w.dropAt <= now && held.indexOf(w.holdId) === -1;
  }).slice(-FINISH_MAX);
  // ...and the order record each forgotten watch was keeping (orderWatchLine):
  // one whose window ran out while the server was down, or one past
  // FINISH_MAX, ended at its press, as the report reads it; one for an order
  // back in the car is not an end, and its next end writes the row.
  var lines = all.filter(function (w) {
    return finishing.indexOf(w) === -1 && held.indexOf(w.holdId) === -1;
  }).map(function (w) { return orderWatchLine(w, 'none', w.dropAt); }).join('');
  if (lines) {
    appendLines(lines, function (err) {
      if (err) console.error('journal: could not record an order: ' + err.message);
    });
  }
  saveFinishing();
  return finishing.length;
}

// Forget the watches for the orders on `list` (setHeld): one back in the car.
function finishForget(list) {
  if (!finishing.length) return;
  var ids = (list || []).map(holdIdOf);
  var kept = finishing.filter(function (w) { return ids.indexOf(w.holdId) === -1; });
  if (kept.length === finishing.length) return;
  finishing.forEach(function (w) { if (ids.indexOf(w.holdId) !== -1) delete finishLive[w.holdId]; });
  finishing = kept;
  saveFinishing();
}

/* Open the watch for `d`, put down at `now` by a press (`by` null) or the
 * chooser. `list` is the car as it stood before the press, whose pickups the
 * restaurant guard reads; `many`, whether the same press put down another
 * order too. */
function finishWatch(d, now, by, list, many) {
  var ends = holdEnds(d);
  if (ends === null || now >= ends || d.arrivedAt) return;
  var pin = heldEndPin(d);
  var to = { kind: 'none' };
  if (pin && !pickupNearEnd(d, pin, list) && !notOneCustomer(d)) {
    to = { kind: 'door', lat: pin.lat, lon: pin.lon };
    // (The door's line rides on the watch, `end`, for planPassed when it
    // finishes there: the order itself is gone from the list by then.)
    if (Array.isArray(pin.lines)) to.lines = pin.lines;
  } else if (!pin && d.endArea && d.endWhyFor === endTextOf(d)
             && isFinite(d.endArea.lat) && isFinite(d.endArea.lon)) {
    var spread = typeof d.endArea.miles === 'number' && isFinite(d.endArea.miles)
      ? d.endArea.miles * 1609.344 / 2 : 0;
    to = { kind: 'area', lat: d.endArea.lat, lon: d.endArea.lon,
           m: Math.min(FINISH_AREA_CAP_M, Math.max(FINISH_AREA_M, spread)) };
  }
  // The miles a stop needs driven since the Took, and those driven so far
  // (DRIVEN MILES, above). Pressed standing with them driven: the end.
  var need = finishNeed(d, list);
  var took = finishTookOdo[holdIdOf(d)];
  var driven = typeof took === 'number' ? finishOdo.miles - took : 0;
  if (need !== null && driven >= need && finishStood(now)) return;
  // No end at all, and the stop rule could not tell this order's door from
  // the other order's (one press, two orders), or has no miles to go by.
  if (to.kind === 'none' && (many || need === null)) return;
  var from = finishLastFix && now - finishLastFix.at <= FINISH_PRESS_FIX_MS
    ? { lat: finishLastFix.lat, lon: finishLastFix.lon } : null;
  finishing = finishing.filter(function (w) { return w.holdId !== holdIdOf(d); });
  finishing.push({ id: d.id, holdId: holdIdOf(d), dropAt: now, by: by || 'drop', ends: ends,
                   to: to, from: from, movedAt: null, need: need, driven: driven,
                   end: to.kind === 'door' && typeof d.dropoff === 'string' ? d.dropoff : null,
                   // ...and the disc its door is searched in, should one be
                   // read after the press (watchDoor).
                   disc: heldDisc(d) || null });
  var pushed = '';
  while (finishing.length > FINISH_MAX) {
    var out = finishing.shift();
    delete finishLive[out.holdId];
    // ...its waiting order record written as it is, the press its end.
    pushed += orderWatchLine(out, 'none', out.dropAt);
  }
  if (pushed) {
    appendLines(pushed, function (err) {
      if (err) console.error('journal: could not record an order: ' + err.message);
    });
  }
  delete finishLive[holdIdOf(d)];
  saveFinishing();
}

// FINISH_DRIVEN of the card's miles for `d` (its `card`, cardOf), or null with
// no figure to go by.
// An add-on's card says what it ADDS to its trip (holdEnds says the same of
// its minutes), so its trip's card miles go with it, the trip read off the
// car as it stood (`list`); no trip there, no figure.
function finishNeed(d, list) {
  var cardMiles = function (h) {
    var m = h && h.card && h.card.miles;
    return typeof m === 'number' && isFinite(m) && m > 0 ? m : null;
  };
  var own = cardMiles(d);
  if (own === null) return null;
  if (d.addOn) {
    var base = cardMiles((list || []).filter(function (o) { return o && holdIdOf(o) === d.of; })[0]);
    if (base === null) return null;
    own += base;
  }
  return FINISH_DRIVEN * own;
}

// Mark the odometer for each order new to the car. Kept through the press
// that puts it down (putDown rewrites the list before finishWatch reads the
// mark); an order no longer in the car is forgotten on the next beat
// (finishStep), a watch keeping its own count.
function finishTookMark(list) {
  (list || []).map(holdIdOf).forEach(function (id) {
    if (id && typeof finishTookOdo[id] !== 'number') finishTookOdo[id] = finishOdo.miles;
  });
}

// Whether the car stood DWELL_MS where the newest good fix has it, that fix
// still fresh by GAP_MS (finishStand).
function finishStood(now) {
  return !!finishStand && now - finishStand.to <= GAP_MS
    && finishStand.to - finishStand.from >= DWELL_MS;
}

/* One watch's step on one beat: {at, how} when this fix finishes it, else
 * null. `dirty` is set when what is kept on file changed (`from`, `movedAt`). */
function finishOne(w, beat, now) {
  var live = finishLive[w.holdId]
    || (finishLive[w.holdId] = { arrival: freshArrival(w.holdId), anchor: null, spent: false });
  if (w.to.kind === 'door') {
    var step = stepAt(live.arrival, beat, now, w.to, false);
    if (step !== 'arrive' || live.arrival.insideSince > w.ends) return null;
    return { at: live.arrival.insideSince, how: 'door' };
  }
  var fix = countableFix(beat, now, live.arrival);
  if (!fix) return null;
  var gap = live.arrival.lastFixAt === null ? Infinity : fix.at - live.arrival.lastFixAt;
  live.arrival.lastFixAt = fix.at;
  live.arrival.refusedFrom = live.arrival.refusedTo = null;
  live.arrival.silentMs = 0;
  if (w.to.kind === 'none') {
    if (!w.from) { w.from = { lat: fix.lat, lon: fix.lon }; w.dirty = true; }
    if (w.movedAt === null) {
      if (MV.crowMiles(fix, w.from) < FINISH_MOVE_MI) return null;
      w.movedAt = fix.at;
      w.dirty = true;
      live.anchor = null;
    }
  }
  var within = ARRIVE_M + Math.min(fix.err, ARRIVE_ERR_CAP_M);
  if (!live.anchor || gap > GAP_MS || MV.crowMiles(fix, live.anchor) * 1609.344 > within) {
    live.anchor = { lat: fix.lat, lon: fix.lon, at: fix.at };
    live.spent = false;
    return null;
  }
  if (live.spent || fix.at - live.anchor.at < DWELL_MS) return null;
  live.spent = true;                // one stop is asked once
  if (live.anchor.at > w.ends) return null;
  if (w.to.kind === 'area' && pinMetres(live.anchor, w.to) > w.to.m) return null;
  // ...and only once the order has been driven its miles (DRIVEN MILES).
  if (w.need !== null && w.driven < w.need) return null;
  return { at: live.anchor.at, how: w.to.kind === 'area' ? 'area' : 'stop' };
}

/* Every beat: the newest good fix kept (where a press is made), and each
 * watch stepped. Says nothing to the panel and changes nothing it reads. */
function finishStep(beat, now) {
  var f = beat && beat.gps && beat.gps.fix;
  if (f && f.gpsOk === true && typeof f.freshFor === 'number' && f.freshFor > 0
      && typeof f.lat === 'number' && typeof f.lon === 'number' && isFinite(f.lat)
      && isFinite(f.lon) && typeof f.gpsAge === 'number' && isFinite(f.gpsAge) && f.gpsAge >= 0) {
    var fresh = !finishLastFix || now - f.gpsAge * 1000 > finishLastFix.at;
    finishLastFix = { lat: f.lat, lon: f.lon, at: now - f.gpsAge * 1000 };
    // The odometer, on each new fix: a step once FINISH_JITTER_M from the
    // last one counted, onto every watch's own count as well.
    if (fresh && !finishOdo.at) finishOdo.at = { lat: f.lat, lon: f.lon };
    var step = fresh ? MV.crowMiles(finishLastFix, finishOdo.at) : 0;
    if (step * 1609.344 >= FINISH_JITTER_M) {
      finishOdo.miles += step;
      finishOdo.at = { lat: f.lat, lon: f.lon };
      finishing.forEach(function (w) {
        var short = w.need !== null && w.driven < w.need;
        w.driven += step;
        if (short && w.driven >= w.need) w.dirty = true;   // kept on file once met
      });
    }
    var r = ARRIVE_M + Math.min(typeof f.gpsErr === 'number' && isFinite(f.gpsErr)
      ? f.gpsErr : ARRIVE_ERR_CAP_M, ARRIVE_ERR_CAP_M);
    if (!finishStand || finishLastFix.at - finishStand.to > GAP_MS
        || MV.crowMiles(finishLastFix, finishStand) * 1609.344 > r) {
      finishStand = { lat: f.lat, lon: f.lon, from: finishLastFix.at, to: finishLastFix.at };
    } else if (finishLastFix.at > finishStand.to) {
      finishStand.to = finishLastFix.at;
    }
  }
  var held = (scanner.held || []).map(holdIdOf);
  Object.keys(finishTookOdo).forEach(function (id) {
    if (held.indexOf(id) === -1) delete finishTookOdo[id];
  });
  if (!finishing.length) return;
  var changed = false;
  var rows = [];
  finishing = finishing.filter(function (w) {
    if (now >= w.ends) {
      changed = true;
      delete finishLive[w.holdId];
      // ...and its order record, with the press as its end: no stop in the
      // window, as the report reads it.
      var none = orderWatchLine(w, 'none', w.dropAt);
      if (none) rows.push(none);
      return false;
    }
    var hit = finishOne(w, beat, now);
    if (w.dirty) { delete w.dirty; changed = true; }
    if (!hit) return true;
    // ...never before the press it finishes. A fix is dated by its own age
    // (countableFix: the beat's arrival less gpsAge), so the first fix of a
    // stop under way at the press can date from before it, by up to its age;
    // a row with `at` before `dropAt` is one every reader refuses (takenRuns
    // here, and the end-of-shift report: `at >= dropAt`), kept in the journal
    // and read by nobody.
    var at = Math.max(Math.round(hit.at), w.dropAt);
    // ...and a watch finished at its DOOR (not an area, not 'stop', which a
    // red light can make) puts that door behind the car on the planner the
    // car still drives by (planPassed): the door the GPS drop would have
    // armed on, or the one read after the press and found (watchDoor).
    if (hit.how === 'door') {
      planPassed([w.to && w.to.from === 'read' ? w.door : w.end], 'finished', at);
    }
    rows.push(JSON.stringify({ v: 1, kind: 'finished', at: at, id: w.id, seq: at,
                               holdId: w.holdId, how: hit.how, dropAt: w.dropAt }) + '\n');
    // ...and the order record the watch was keeping, ended at the same stop.
    var done = orderWatchLine(w, hit.how, at);
    if (done) rows.push(done);
    delete finishLive[w.holdId];
    changed = true;
    return false;
  });
  if (changed) saveFinishing();
  if (rows.length) {
    appendLines(rows.join(''), function (err) {
      if (err) console.error('journal: could not record a finished order: ' + err.message);
    });
  }
}

/* ---------- ↶ Undo: a Drop taken back --------------------------------------
 *
 * The owner, 22 Oct 2026: "fewer hands, less friction". A Drop pressed on the
 * wrong order, or a moment early, was for good: the order was off the list,
 * its pins and searches forgotten, its planner gone, and the only way back
 * was a fresh ✓ Took on a card long gone from the phone. Now, for
 * UNDO_DROP_MS after the panel's Drop (or the offers page's In car Drop, the
 * same POST) puts something down, that button reads "↶ Undo" — the same
 * button, no new control (Settled: no seventh bar control) — and a press puts
 * back EXACTLY what the press took: the list as it stood before it, every
 * order of it as it was (its fields, pins, planner, batch and add-on links,
 * acceptedAt and so its clock), and the addresses waiting between them that
 * the drop threw out (Assemble's pool).
 *
 * FROM A SNAPSHOT IN MEMORY, taken at the press (undoBefore): the holds are
 * cloned through JSON, which is the shape holding.json already keeps them in
 * and so the shape a restart restores, and restored through setHeld, the one
 * writer — so holding.json, the scanner's handoff and the GPS drop's arming
 * come back the way a restart would bring them. Process memory: a restart
 * forgets it, and the Undo with it.
 *
 * ONLY A PRESS. The GPS drop, an expiry, a Took that replaced the order and
 * the offers page's untick are not taken back here: none of them is the
 * driver's Drop, and none of them is offered an Undo. And only while the car
 * is exactly as that Drop left it: a Took, the GPS or a second Drop since
 * makes the snapshot about a car that is no longer there, and the Undo is
 * refused ('the car changed') rather than putting two lists together.
 *
 * WRITTEN FIRST. An `undo` row per drop row the press wrote — {v, kind:
 * 'undo', at, id, seq, undoes: 'drop', dropAt, holdId}, ids and times only —
 * and the orders are put back only once it is on disk, so the journal never
 * says an order was down while the car holds it. The shift report (tools/)
 * reads the drop row that row names as never written; the fold and journal.py skip
 * a kind they do not read, as for every other row with a kind. A row that
 * could not be written puts nothing back and the Undo stays open to try again
 * (the panel says "↶ Undo · failed"). */
var UNDO_DROP_MS = envNumber('UNDO_DROP_MS', 10000);
var dropUndo = null;
var dropUndoSeq = 0;

function cloneHold(h) {
  return JSON.parse(JSON.stringify(h));
}

function heldKey(list) {
  return (list || []).map(holdIdOf).join('\n');
}

// The car as it stands, just before a Drop's putDown.
function undoBefore() {
  return { held: scanner.held.map(cloneHold), unowned: (assembly.unowned || []).slice() };
}

/* ...kept once putDown has put something down, and the reply's `undo`
 * ({id, forMs}); null when it put nothing down. Asked straight after putDown
 * returns, which has rewritten the list by then (setHeld is synchronous). */
function offerDropUndo(before, now) {
  var after = scanner.held.map(holdIdOf);
  var gone = before.held.filter(function (h) { return after.indexOf(holdIdOf(h)) === -1; });
  if (!gone.length) return null;
  dropUndoSeq += 1;
  dropUndo = { id: 'drop-' + now + '-' + dropUndoSeq, at: now, until: now + UNDO_DROP_MS,
               before: before.held, unowned: before.unowned, after: heldKey(scanner.held),
               // ...and which of them had a drop row: an order with no stated
               // time leaves with a Drop and writes none (putDown).
               gone: gone.map(function (h) {
                 return { id: h.id, holdId: holdIdOf(h), rowed: holdEnds(h) !== null };
               }) };
  return { id: dropUndo.id, forMs: UNDO_DROP_MS };
}

/* Put back what the Undo `u` names. `done(err)`: err when the undo rows could
 * not be written, and then nothing was put back. */
function restoreDrop(u, now, done) {
  var rows = u.gone.filter(function (g) { return g.rowed; }).map(function (g) {
    return JSON.stringify({ v: 1, kind: 'undo', at: now, id: g.id, seq: now, undoes: 'drop',
                            dropAt: u.at, holdId: g.holdId }) + '\n';
  });
  var restore = function () {
    // Its drop row's outcome was kept as it left (goneOutcomes); the order is
    // back, and its next drop works its outcome out afresh.
    u.gone.forEach(function (g) { goneOutcomes.delete(g.holdId); goneRecords.delete(g.holdId); });
    setHeld(u.before.map(cloneHold));
    var waiting = (assembly.unowned || []).map(function (x) { return x.d.line; });
    assembly.unowned = u.unowned.filter(function (x) {
      return waiting.indexOf(x.d.line) === -1;
    }).concat(assembly.unowned || []);
    retryPool();
    done(null);
  };
  if (!rows.length) return restore();
  appendLines(rows.join(''), function (err) {
    if (err) {
      console.error('journal: could not record an undo, so nothing was put back: '
                    + err.message);
      return done(err);
    }
    // The append is the one wait in this, a few milliseconds; a Took landing
    // inside it would make the snapshot about another car. Said, not merged.
    if (heldKey(scanner.held) !== u.after) {
      console.error('undo: the car changed while the undo was written; nothing put back');
      return done(new Error('the car changed'));
    }
    restore();
  });
}

/* The offer as Advice.stack has to see it: timed the way the HELD job is timed.
 *
 * `stack` reads `offer.minutes`, and the two sides of the comparison were not
 * the same quantity. The held job is stored with `billedMinutes` where it has
 * one — the driver's own pad and shopping allowance included — and the new
 * offer arrived as the reading, whose `minutes` is what the CARD printed. So a
 * shop order was compared against a ride's worth of clock.
 *
 * Measured on a real pair: a $22.00 shop order billed at 95 minutes, an
 * identical card offered against it. Timed off the card the panel draws a
 * worst case of $18.86/hr over 95-140 minutes; timed the way the held job is
 * timed it is $13.89/hr over 95-190. The floor was overstated by 36% on the
 * one line that exists to say whether a second job is worth taking.
 *
 * And on a delivery card it was not overstated, it was absent. Uber and
 * DoorDash state a deadline and no duration, so `minutes` is null there,
 * `stack` returns null at its own guard, and the line said nothing at all —
 * on the whole of that half of a shift, with nothing on the screen to say a
 * question had been asked and not answered.
 *
 * `billedMinutes` and nothing else. A fallback to `cardMinutes` was written
 * here and taken out again: rate() sets both from the same computation, so
 * whenever the first is absent the second is too — measured on a card with no
 * pay and on one with no time, where `ready` is false and both come back null.
 * A second source that can never answer when the first could not is a branch
 * no input reaches, and this project deletes those rather than leaving them to
 * look like they are protecting something.
 *
 * A reading with neither is left exactly as it arrived, which is what it was
 * before this function existed: `stack` has its own guard and returns null. */
function timedLikeTheHeldJob(read) {
  if (!read) return read;
  var billed = read.billedMinutes;
  if (typeof billed !== 'number' || !isFinite(billed)) return read;
  if (billed === read.minutes) return read;
  return Object.assign({}, read, { minutes: billed });
}

/* What the pair would pay, when there is a pair.
 *
 * Worked out here rather than on the page because the order being carried is
 * this process's knowledge — several panels may be open and a figure computed
 * in each of them is a figure that can disagree with itself.
 *
 * Applied to the replay a new listener gets as well as to live readings, and
 * that is not a tidiness point: a panel opened in the middle of a delivery is
 * precisely when a second app's offer is on the phone, and a replay without
 * this shows the driver a standalone verdict for a job they cannot do alone.
 * Computed against the clock at the moment it is sent, so a reading replayed
 * ten minutes later is stacked against ten fewer minutes.
 */
/* The order in the car as the stream describes it to the panel: what Map view
 * pins and the stack line weighs. One shape, said from three places — a
 * reading (withStack), the mark reply that put the order in the car, and an
 * address the ⌖ press filed onto it — because the page's map draws the held
 * end from whichever of them spoke last, and two of them used not to say it at
 * all: see the dropoff branch in startScanner and /api/offers/mark. */
/* The GPS drop's state for the order in the car, in the three fields the
 * panel's in-car line says it from (live.html, gpsDropSaid): whether a
 * door-level pin is on it, whether the GPS has seen the car arrive there, and,
 * when it is not armed, why — a pin next to one of its pickups (pickupNearEnd),
 * a card that does not say one customer (notOneCustomer), or this server's
 * refusal of the dropoff text it still names (searchHeldEnd). And a fourth,
 * `visited`, the pickups behind the car.
 * ONE function, for /api/status, heldForPanel and the beat, so the status link
 * and the panel cannot give two answers about one pin. */
function heldEndState(h) {
  var pin = heldEndPin(h);
  var gone = (Array.isArray(h.pickups) ? h.pickups : []).filter(function (e) {
    return e.visited;
  }).map(function (e) { return e.q; });
  // The first pickup pinned and not behind the car: Map view's run goes to
  // it when no end can be drawn (MV.routeLadder, "route to pickup only"; the
  // owner, 21 Oct). Drawing only, as endAt is.
  var pick = (Array.isArray(h.pickupPins) ? h.pickupPins : []).filter(function (p) {
    return p && typeof p.lat === 'number' && typeof p.lon === 'number'
      && gone.indexOf(p.q) === -1;
  })[0] || null;
  var out = { endPinned: !!pin, arrived: !!h.arrivedAt,
           pickAt: pick ? { lat: pick.lat, lon: pick.lon } : null,
           // ...who pinned it: 'server' (the door, searchHeldEnd), 'place'
           // (its place, searchHeldPlace), 'street' (a short street,
           // searchHeldStreet), or null for Map view's post. Here and not on
           // /api/status alone, so the panel's in-car line can say an end
           // pinned by its place is ("● armed by place").
           endBy: pin ? (pin.by || null) : null,
           // ...and where, so Map view draws the server's pin as D in place
           // of its own search's refusal (a street pin's point is its first
           // node). Null with no pin.
           endAt: pin ? { lat: pin.lat, lon: pin.lon } : null,
           endWhy: pin
             ? (pickupNearEnd(h, pin) ? 'door next to the pickup' : notOneCustomer(h))
             : h.endWhyFor === endTextOf(h) ? (h.endWhy || null) : null,
           // ...and, with no pin, the general area the refusal kept
           // (refuseHeldEnd, the owner's 24 Oct): `approx` always, for Map
           // view's run ("≈ route to area") and never the GPS drop — endWhy
           // beside it still says why that is not armed. Null otherwise.
           endArea: !pin && h.endArea && h.endWhyFor === endTextOf(h)
             ? areaKept(h.endArea) : null,
           // ...and its pickups the car has called at (visitPickups,
           // plannerVisits), by planner line (MV.pickupKey): the panel's next
           // stop, Map view's run and the figure's stops leave them out. On
           // the same three messages, for the same reason: a visit happens
           // between offers.
           visited: gone,
           // ...and every pickup pinned and not behind the car, by the text
           // it was asked as: Map view's pin for a planner line the NucBox
           // cannot find, where it is the same store (serverPick in
           // live.html). The owner's snaps of 21 Dec: the Trip Planner read
           // the store's street as "<n> <street> kwy NV t", which
           // nothing matches, while this server had the same store pinned
           // by its card's name; the map drew no pickup, and every DoorDash
           // offer screened against that order said CAN'T TELL. Drawing and
           // the figure only, as pickAt is; a few, never the whole list.
           picks: (Array.isArray(h.pickupPins) ? h.pickupPins : []).filter(function (p) {
             return p && typeof p.q === 'string' && typeof p.lat === 'number'
               && typeof p.lon === 'number' && gone.indexOf(p.q) === -1;
           }).slice(0, 6).map(function (p) { return { q: p.q.slice(0, 120), lat: p.lat, lon: p.lon }; }) };
  // ...and, on a DoorDash order taken off a card with two stores or more (the
  // hold's `stores`), each store in the CARD'S order with its pin, or none
  // yet (heldStoresOf). Absent on every other order, so their beat is the
  // shape it was.
  var stores = heldStoresOf(h, gone);
  if (stores) out.stores = stores;
  // ...and the held planner's dropoffs behind the car (planPassed), by Map
  // view's key for a dropoff (MV.dropKey): its fastest order leaves them
  // out. Advice only; absent with none, so every other beat is the shape it
  // was.
  var passed = plannerPassedKeys(h);
  if (passed.length) out.dropsPassed = passed;
  return out;
}

/* Each store of a multi-store DoorDash order in the card's order, for Map
 * view's run car -> store 1 -> store 2 -> the end (the owner's snaps of 31
 * Oct): [{name, door, at, visited}], `at` this order's pickup pin for that
 * store's printed door ({lat, lon}, keepPickupPin's — this server's search,
 * or Map view's post), null while it is not pinned; `visited` whether the car
 * has been there and left (visitPickups). Null with no `stores` on the hold.
 * The pins are in the order they landed, which is not the card's; this puts
 * them back in the card's. A store with no door is listed with no pin: the
 * run skips it and says so, it never searches its name. */
function heldStoresOf(h, gone) {
  if (!h || !Array.isArray(h.stores) || h.stores.length < 2) return null;
  var pins = Array.isArray(h.pickupPins) ? h.pickupPins : [];
  return h.stores.map(function (st) {
    var pin = st.door ? pins.filter(function (p) {
      return p && p.q === st.door && typeof p.lat === 'number' && typeof p.lon === 'number';
    })[0] : null;
    return { name: st.name, door: st.door || null,
             at: pin ? { lat: pin.lat, lon: pin.lon } : null,
             visited: !!(st.door && (gone || []).indexOf(st.door) !== -1) };
  });
}

/* ---------- how the order's end was pinned, journaled when it goes ---------
 *
 * The owner, 21 Oct 2026: "measure how often pinning works". Every drop row
 * (Drop, the GPS, the chooser, a Took that replaced it, the offers page's
 * untick, its own clock) now says how this order's end was pinned for the GPS
 * drop, or why not, and how many of its pickups the restaurant guard held:
 *
 *   end: { by, why, asked }
 *     by     who pinned the end: 'server' (the door as printed), 'type' /
 *            'dir' / 'rescue' (the door found by doorChain's type-word,
 *            directional or street-index retry), 'place', 'street', 'page'
 *            (Map view's post), or null for no pin.
 *     why    heldEndState's endWhy: with a pin, why it did not arm ('door
 *            next to the pickup', 'two customers', 'customer count unread')
 *            or null; with none, the refusal ('no house number', 'no such
 *            door in the reach's box', 'door found 4.4 mi out, past the
 *            reach', 'NucBox down', ...; endWhyOf), 'no dropoff', 'no NucBox
 *            search' (NUCBOX_SEARCH unset) or 'still asking'.
 *     asked  what the server asked the NucBox for: 'door' (the door as
 *            printed), 'street' (the door found under another spelling of its
 *            street), or null (nothing asked: no house number, no card fix,
 *            no NucBox search, or the pin was the page's).
 *   pickups: { pinned, why }  pickupState's count and reason.
 *
 * WORDS AND COUNTS ONLY. No coordinate, no address, no street asked — the
 * Settled rule for this journal: a row carries ids and words, and no address
 * it did not already carry. The shift report (tools/) prints it, in its
 * "Pinning" section. Computed by setHeld for every order as it leaves the list (goneOutcome),
 * before its searches are forgotten, so a row written after the list changed
 * still has them. */
var GONE_KEEP = 16;
var goneOutcomes = new Map();     // holdId -> pinOutcome, the last GONE_KEEP

function pinOutcome(h, list) {
  var pin = heldEndPin(h);
  var by = pin ? (pin.by === 'server' && pin.via ? pin.via : (pin.by || 'page')) : null;
  var why;
  if (pin) {
    why = pickupNearEnd(h, pin, list) ? 'door next to the pickup' : notOneCustomer(h);
  } else if (typeof h.dropoff !== 'string' || !h.dropoff) {
    why = 'no dropoff';
  } else if (!NBX.search) {
    why = 'no NucBox search';
  } else {
    why = (h.endWhyFor === endTextOf(h) ? h.endWhy : null) || 'still asking';
  }
  var plan = typeof h.dropoff === 'string' && h.dropoff ? pickupDoorPlan(h.dropoff) : null;
  var asked = pin && pin.asked ? 'street'
    : pin && !pin.by ? null
    : NBX.search && plan && heldDisc(h) ? 'door' : null;
  var picks = pickupState(h);
  return { end: { by: by, why: why || null, asked: asked },
           pickups: { pinned: picks.pickupsPinned, why: picks.pickupsWhy } };
}

/* The outcome a drop row carries for `h`: the one kept as it left the list,
 * else worked out now. */
function outcomeFor(h) {
  return goneOutcomes.get(holdIdOf(h)) || pinOutcome(h);
}

// ...and the row given it.
function withOutcome(row, h) {
  var o = outcomeFor(h);
  row.end = o.end;
  row.pickups = o.pickups;
  return row;
}

// A batched trip's door count (Assemble.batchPlan, file), or null for an
// order of one door. Two at least, or it is no batch.
function batchDrops(h) {
  return h && h.batch === true && Array.isArray(h.drops) && h.drops.length >= 2
    ? h.drops.length : null;
}

/* ---------- the order's record: one row when it leaves the car -------------
 *
 * The owner, 7 Nov 2026: "Can you improve the logging to also document as
 * much as possible about an order? It is helpful for records later."
 *
 * An order's story was in a dozen places and most of them did not last. The
 * card was an offer row; the Took a mark; its end a drop row, a finished row
 * or an undo row; each pickup visited a visit row with an index and no name.
 * Everything else the server knew — which store each pickup was and where it
 * was pinned, when the car stood at it, the end as filed and who pinned it,
 * the miles the odometer counted since the Took, the snaps taken while it was
 * carried, the other orders beside it — lived in holding.json and in this
 * process's memory, and went when the order did. The end-of-shift report
 * (tools/) rebuilt what it could the next morning from the journal and the GPS logs;
 * what had only ever been in memory it could not rebuild at all.
 *
 * So when an order leaves the car, ONE row says everything the server knew
 * about it (orderRow writes it; the field list is there):
 *
 *   {v: 1, kind: 'order', at, id: holdId, seq: at, offer, app, how, ...}
 *
 * EVERY WAY AN ORDER ENDS writes it: Drop, the chooser, the GPS leaving its
 * pinned door, the app's completion screen, the offers page's untick, a Took
 * that replaced it, its own clock (expiry), the panel's ✓ taken back, a
 * boot that could not bring it back (MAX_HELD_FILE), and a bare Drop's
 * clearing of an order with no stated minutes. Beside the drop row of
 * the same end and in the same append, so it costs no write of its own and
 * the beat never waits on it.
 *
 * ...EXCEPT A DROP THE GPS GOES ON FINISHING (finishWatch). Written at the
 * press, its row would say the press was the end, and the owner presses Drop
 * early on purpose (29 Oct). So its row waits on the watch, kept in
 * finishing.json beside it so a restart keeps it too, and is written when the
 * watch ends: finished at a door, an area or a stop (its `ended` the stop's
 * start, as the finished row's `at`), its window out with no stop (the press
 * stands as the end, as it does for the report), or pushed out by FINISH_MAX
 * newer watches. One row either way. An ↶ Undo inside the watch takes the
 * order back into the car and the waiting row goes with the watch
 * (finishForget): the order's next end writes it.
 *
 * AN UNDO OF A PRESS WITH NO WATCH comes after its row is on disk, since an
 * order put down at its door (`arrivedAt`, or standing there with its miles
 * driven) is the end and nothing waits. The order's next end writes a second
 * row with the same id; a reader takes the newest by `at`, and leaves out a
 * row whose press an undo row names (`offer` and `times.pressed`, the undo
 * row's id and dropAt), as the report already does for the drop row.
 *
 * BUILT AS IT LEAVES (orderDraft, called by setHeld for each order leaving
 * the list, beside pinOutcome and for the same reason): the order's searches,
 * pins and arrivals are forgotten by the next write of the list, so a row
 * built afterwards from what is left would say "not pinned" of an order that
 * was. Kept GONE_KEEP deep (goneRecords) until its end's row claims it.
 *
 * WHAT THE SERVER DID NOT KNOW IS SAID, NOT GUESSED. A hold restored from
 * holding.json after a restart has its pins, pickups, fields and planner; it
 * does not have this process's memory of it — the odometer's reading at its
 * Took and the GPS fixes counted since. Its drive counts from the restart
 * (`drive.from: 'restart'`) and `missing` says so in words; the restarts
 * themselves are on the hold (`restarts`, the boot times, loadHolding). A
 * hold taken by a build before this one has no card as offered, and says
 * that. A reader never has to tell "none" from "not known" by a blank alone.
 *
 * BOUNDED. Text cut at ORDER_TEXT_MAX, every list at ORDER_LIST_MAX, null
 * fields left out (orderCompact), no image and no OCR text: about a
 * kilobyte, against 5.7MB a week of offers (rpi/journal.py's WEEK_BYTES).
 *
 * PLACES FOLLOW keepPlaces. The row restates the places the journal already
 * holds — the card's pickup and dropoff, the end the mark rows filed — and it
 * adds one thing no row carried before: the coordinates of the pins this
 * server and Map view found for the pickups and the end, and the approximate
 * area a refused end kept. That is the Settled rule ("a row carries ids and
 * words, and no address it did not already carry") narrowed for this row at
 * the owner's request, the way rpi/journal.py's `places` narrowed the rule
 * before it. So it obeys the switch that rule's docstring names: with
 * `"keepPlaces": false` (the scanner says `keep` on every sighting and
 * planner line; scanner.keepPlaces), the row carries no store, no door, no
 * dropoff text, no pin and no area — counts, words and times only — and
 * says `places: false`. Never heard (a server started with no scanner line
 * yet), it is keepPlaces' own default, kept. The row goes nowhere new: the
 * journal is the rig's file, the NucBox's copy is the owner's, and the
 * offers page reads it through /api/journal like every other row.
 *
 * APPROXIMATE IS DRAWING, NEVER A FIGURE. DoorDash's map label (`guess`) and
 * a refused end's area (`dropoff.area`) are kept marked `approx: true`, for
 * a person reading the record later; nothing here measures from them, and
 * `money` is the card's pay over the clock and the odometer alone.
 *
 * NOTHING DECIDES ON IT. It is written after the order has gone; no verdict,
 * advice, stack line, pin or drop reads it, on this server or the panel. The
 * shift report prefers it to its own reconstruction, the offers page shows
 * it under the order's offer row, and both export it as CSV. */
var ORDER_ROW_V = 1;
var ORDER_TEXT_MAX = 120;
var ORDER_LIST_MAX = 8;
// The fewest miles a $/mi is worked out over, the report's own figure
// (its PER_MILE_MIN_MILES, tools/; its suite holds the two equal):
// a pay over a few hundred feet of odometer is a number, not a rate.
var ORDER_PER_MILE_MIN = 0.1;
// How the report's $/hr and $/mi are worked out, and which ends they are
// worked out for — the report's `HOW` (tools/): a press of Drop, the GPS,
// the chooser, and a press the GPS went on to finish. An order replaced,
// expired, taken back or put down by a screen or a page is given no rate, as
// the report gives it none.
var ORDER_DELIVERY_ENDS = ['drop', 'gps', 'chooser'];
var goneRecords = new Map();      // holdId -> orderDraft, the last GONE_KEEP

// The record's memory of each order while it is carried or watched: the
// odometer's reading at its Took and the GPS fixes counted since. Memory
// only, which is the whole reason the row says where it counts from.
var orderLive = {};               // holdId -> {odo, from, fixes, refused, gaps, gapMs, lastFixAt, steps}
var orderClockAt = null;          // {wall, mono}: the last beat's clocks, for a step
// How long that memory outlives its order (orderBeat): past an Undo's window.
var ORDER_LIVE_KEEP_MS = 60000;

function orderText(v, max) {
  if (typeof v !== 'string') return null;
  var t = v.replace(/\s+/g, ' ').trim();
  return t ? t.slice(0, max || ORDER_TEXT_MAX) : null;
}

function orderNum(v) {
  return typeof v === 'number' && isFinite(v) ? v : null;
}

function orderRound(v, dp) {
  if (typeof v !== 'number' || !isFinite(v)) return null;
  var f = Math.pow(10, dp);
  return Math.round(v * f) / f;
}

// A pin as the row keeps it: five places (about a metre), and only where
// places are kept.
function orderAt(p) {
  if (!p || typeof p.lat !== 'number' || typeof p.lon !== 'number'
      || !isFinite(p.lat) || !isFinite(p.lon)) return null;
  return { lat: orderRound(p.lat, 5), lon: orderRound(p.lon, 5) };
}

// Null and undefined left out, all the way down, so the row says what was
// known and is no longer than that. `false` and 0 are answers and stay.
function orderCompact(v) {
  if (Array.isArray(v)) {
    return v.map(orderCompact).filter(function (x) { return x !== null && x !== undefined; });
  }
  if (v && typeof v === 'object') {
    var out = {};
    Object.keys(v).forEach(function (k) {
      var x = orderCompact(v[k]);
      if (x === null || x === undefined) return;
      if (Array.isArray(x) && !x.length) return;
      if (typeof x === 'object' && !Array.isArray(x) && !Object.keys(x).length) return;
      out[k] = x;
    });
    return out;
  }
  return v;
}

// Whether the record may hold places: the scanner's own word (`keep`), else
// keepPlaces' default, which is yes.
function orderKeepsPlaces() {
  return scanner.keepPlaces !== false;
}

/* The card as it was offered, kept on the hold at its Took (`offered`): what
 * the order in the car does not otherwise keep — the card's own minutes
 * beside the billed ones, the verdict and the $/hr the panel showed, the
 * card's pickup and dropoff as printed, and how many times the scanner read
 * it (`reads`, counted on the slot as it was re-read). Figures as the offer
 * line gave them; nothing is worked out again here. */
function offeredOf(marked) {
  var m = marked || {};
  return {
    minutes: orderNum(m.minutes),
    billedMinutes: orderNum(m.billedMinutes),
    perHour: orderNum(m.perHour),
    state: typeof m.state === 'string' ? m.state.slice(0, 12) : null,
    reads: typeof m.reads === 'number' && m.reads >= 1 ? Math.floor(m.reads) : null,
    pickup: orderText(m.pickup),
    dropoff: orderText(m.dropoff),
    screen: typeof m.screen === 'string' ? m.screen.slice(0, 40) : null
  };
}

// The record's memory, begun for each order new to the car (setHeld) and for
// each one a boot restores (loadHolding, `restart`).
function orderLiveMark(list, from) {
  (list || []).forEach(function (h) {
    var id = holdIdOf(h);
    if (!id || orderLive[id]) return;
    orderLive[id] = { odo: finishOdo.miles, from: from || 'took', fixes: 0, refused: 0,
                      gaps: 0, gapMs: 0, lastFixAt: null, steps: 0 };
  });
}

/* Every beat: each order carried or watched counts this beat's fix (a new
 * good one, a refused one, or the silence before it), and a step of the wall
 * clock against the monotonic one — the Pi's NTP arriving mid-order, which
 * makes every time on the row before it suspect — is counted on each. A few
 * additions per order; nothing is written. */
function orderBeat(beat, now) {
  var ids = (scanner.held || []).map(holdIdOf).concat(finishing.map(function (w) {
    return w.holdId;
  }));
  // ...and forgotten a while after its order is neither, not at once: an
  // order put down is put back by ↶ Undo for UNDO_DROP_MS, and its record's
  // odometer should still count from its Took, not from the Undo.
  Object.keys(orderLive).forEach(function (id) {
    var o = orderLive[id];
    if (ids.indexOf(id) !== -1) { o.goneAt = null; return; }
    if (typeof o.goneAt !== 'number') o.goneAt = now;
    else if (now - o.goneAt > ORDER_LIVE_KEEP_MS) delete orderLive[id];
  });
  var hr = process.hrtime();
  var mono = hr[0] * 1000 + hr[1] / 1e6;
  var step = orderClockAt ? (now - orderClockAt.wall) - (mono - orderClockAt.mono) : 0;
  orderClockAt = { wall: now, mono: mono };
  var stepped = Math.abs(step) > NBX_CLOCK_STEP_MS;
  var f = beat && beat.gps && beat.gps.fix;
  var fixAt = f && typeof f.gpsAge === 'number' && isFinite(f.gpsAge) ? now - f.gpsAge * 1000 : null;
  ids.forEach(function (id) {
    var o = orderLive[id];
    if (!o) return;
    if (stepped) o.steps += 1;
    if (!f || fixAt === null || (o.lastFixAt !== null && fixAt <= o.lastFixAt)) return;
    if (f.gpsOk !== true) { o.refused += 1; return; }
    if (o.lastFixAt !== null && fixAt - o.lastFixAt > GAP_MS) {
      o.gaps += 1;
      o.gapMs += fixAt - o.lastFixAt;
    }
    o.lastFixAt = fixAt;
    o.fixes += 1;
  });
}

// The odometer since the order's Took (or the restart), miles, or null with
// no reading kept for it.
function orderDriven(id) {
  var o = orderLive[id];
  return o ? Math.max(0, finishOdo.miles - o.odo) : null;
}

/* Each pickup of the order, in the card's order where the card listed its
 * stores, else the card's one store, then any pickup the planner or a pin
 * named that the card did not: name, door, where it was pinned and by whom
 * or why not, whether the car has been and how it was known, when the car's
 * dwell there began (`arrived`) and when it was marked (`left`), and the
 * odometer then (`miles`). */
function orderPickups(h, places, why) {
  var pins = Array.isArray(h.pickupPins) ? h.pickupPins : [];
  var entries = Array.isArray(h.pickups) ? h.pickups : [];
  var list = Array.isArray(h.stores) && h.stores.length >= 2
    ? h.stores.map(function (st) { return { name: st.name, q: st.door || null }; })
    : [{ name: h.pickup || null,
         q: h.pickupLine || (h.fields && h.fields.pickupAddr && h.fields.pickupAddr.from === 'popup'
           ? h.fields.pickupAddr.value : null) }];
  var named = list.map(function (p) { return p.q; });
  entries.concat(pins).forEach(function (e) {
    if (e && typeof e.q === 'string' && e.q && named.indexOf(e.q) === -1) {
      named.push(e.q);
      list.push({ name: null, q: e.q });
    }
  });
  return list.slice(0, ORDER_LIST_MAX).map(function (p) {
    var pin = p.q ? pins.filter(function (x) { return x && x.q === p.q; })[0] : null;
    var e = p.q ? entries.filter(function (x) { return x && x.q === p.q; })[0] : null;
    return {
      name: places ? orderText(p.name) : null,
      door: places ? orderText(p.q) : null,
      at: places && pin ? orderAt(pin) : null,
      pinned: pin ? (pin.by || 'page') : null,
      why: pin ? null : (why || null),
      visited: !!(e && e.visited),
      by: e && e.visited ? (e.by || null) : null,
      arrived: e ? orderNum(e.reachedAt || e.dwellFrom || e.arrivedAt) : null,
      left: e && e.visited ? orderNum(e.visitedAt) : null,
      miles: e ? orderRound(e.milesAt, 2) : null
    };
  });
}

/* The record of `h` as it leaves the list (setHeld, beside pinOutcome), all
 * but its end: the end is the caller's (orderRow). `list` is the car as it
 * stood, which pinOutcome's restaurant guard reads. */
function orderDraft(h, list) {
  var id = holdIdOf(h);
  var places = orderKeepsPlaces();
  var card = h.card || {};
  var off = h.offered || null;
  var outcome = goneOutcomes.get(id) || pinOutcome(h, list);
  var pin = heldEndPin(h);
  var field = h.fields && h.fields.dropoff ? h.fields.dropoff : null;
  var live = orderLive[id] || null;
  var picks = orderPickups(h, places, outcome.pickups && outcome.pickups.why);
  var visited = picks.filter(function (p) { return p.visited && typeof p.miles === 'number'; });
  var stops = plannerStopsOf(h);
  var area = !pin && h.endArea && h.endWhyFor === endTextOf(h) ? h.endArea : null;
  var missing = [];
  if (!off) missing.push('the card as offered: taken by a build before the order record');
  if (!live) missing.push('drive: no odometer reading kept for this order');
  else if (live.from === 'restart') {
    missing.push('drive: counted from the restart, not the Took; the miles and fixes before it are lost');
  }
  // ...and no fix at all while it was carried is no miles, not "0 miles": the
  // odometer only moves on a fix, so its standing still says nothing.
  var noFix = !!live && !live.fixes;
  if (noFix) missing.push('drive: no good GPS fix while it was carried, so no miles');
  var flags = [];
  if (card.doubt || h.doubt) flags.push('doubt: ' + String(card.doubt || h.doubt).slice(0, 24));
  if (card.milesUncertain) flags.push('the card\'s miles were not trusted');
  if (card.milesCorrected) flags.push('a decimal was put back in the card\'s miles');
  if (h.uncosted) flags.push('no running cost on the card');
  if (card.earlyLook) flags.push('an Early look card');
  if (live && live.steps) flags.push('the clock stepped ' + live.steps + 'x while it was carried');
  if (Array.isArray(h.restarts) && h.restarts.length) {
    flags.push('the server restarted ' + h.restarts.length + 'x while it was carried');
  }
  return {
    v: ORDER_ROW_V, kind: 'order', id: id, offer: h.id,
    app: typeof h.app === 'string' ? h.app : null,
    places: places,
    links: { addon: !!h.addOn, addonTo: typeof h.of === 'string' && h.of ? h.of : null,
             batch: batchDrops(h), tookOn: h.tookOn || 'panel' },
    card: {
      pay: orderNum(h.pay),
      minutes: off ? off.minutes : null,
      billedMinutes: orderNum(h.minutes),
      miles: orderNum(h.miles),
      deliverBy: orderNum(h.deliverBy),
      stops: orderNum(card.stops),
      dropoffs: orderNum(h.dropoffs),
      dropoffOrders: orderNum(h.dropoffOrders),
      multiOrder: card.multiOrder === true ? true : null,
      addon: card.addon === true ? true : null,
      verdict: off ? off.state : null,
      perHour: off ? off.perHour : null,
      reads: off ? off.reads : null,
      screen: off ? off.screen : null,
      pickup: places && off ? off.pickup : null,
      dropoff: places && off ? off.dropoff : null,
      stores: places && Array.isArray(h.stores)
        ? h.stores.slice(0, ORDER_LIST_MAX).map(function (st) { return orderText(st.name, 60); })
        : null
    },
    times: { offered: orderNum(h.acceptedAt), took: orderNum(h.tookAt),
             atDropoff: orderNum(h.arrivedAt),
             restarts: Array.isArray(h.restarts) ? h.restarts.slice(-ORDER_LIST_MAX) : null },
    pickups: picks,
    dropoff: {
      text: places ? orderText(h.dropoff) : null,
      from: field ? field.from || null : null,
      filedAt: field ? orderNum(field.at) : null,
      screen: field && typeof field.screen === 'string' ? field.screen.slice(0, 40) : null,
      cue: typeof h.endCue === 'string' ? h.endCue.slice(0, 24) : null,
      scanned: h.dropoffScanned === true ? true : null,
      at: places && pin ? orderAt(pin) : null,
      pinned: outcome.end.by,
      asked: outcome.end.asked,
      why: outcome.end.why,
      armed: !!(pin && !outcome.end.why),
      area: places && area && orderAt(area)
        ? Object.assign(orderAt(area), { miles: orderRound(area.miles, 2), approx: true }) : null
    },
    // DRAWING ONLY, kept so: DoorDash's map label for an end no screen gave.
    guess: places && h.dropoffGuess && typeof h.dropoffGuess.line === 'string'
      ? { line: orderText(h.dropoffGuess.line, 60), from: h.dropoffGuess.from || null, approx: true }
      : null,
    planner: stops ? { stops: stops.length } : null,
    drive: {
      miles: live && !noFix ? orderRound(orderDriven(id), 2) : null,
      from: live ? live.from : null,
      toPickup: visited.length ? visited[0].miles : null,
      fixes: live ? live.fixes : null,
      refused: live ? live.refused : null,
      gaps: live ? live.gaps : null,
      gapMinutes: live ? orderRound(live.gapMs / 60000, 1) : null
    },
    pinning: outcome,
    with: Array.isArray(h.withIds) ? h.withIds.slice(0, ORDER_LIST_MAX) : null,
    snaps: Array.isArray(h.snaps) ? h.snaps.slice(-ORDER_LIST_MAX) : null,
    flags: flags,
    missing: missing
  };
}

/* The pay over the clock and over the odometer, as the report works them
 * out (the end-of-shift report's `rates`, tools/, the one formula; its suite holds the
 * two to the same answer): $/hr = pay / (minutes / 60), $/mi = pay / miles
 * with ORDER_PER_MILE_MIN miles or more, both only for a delivery's end.
 * The report may still call the order unreliable — put down too soon, never
 * driven — and print no rate; that is its judgement, made over the whole
 * day, and this row does not pre-empt it. A RECORD, NOT A RULE: nothing
 * decides on either figure (AUDITS.md, Settled: no $/mile rule). */
function orderMoney(pay, minutes, miles, delivery) {
  var out = { pay: pay, minutes: orderRound(minutes, 2), miles: orderRound(miles, 2),
              perHour: null, perMile: null, delivery: delivery };
  if (!delivery || typeof pay !== 'number') return out;
  if (typeof minutes === 'number' && minutes > 0) out.perHour = orderRound(pay / (minutes / 60), 2);
  if (typeof miles === 'number' && miles >= ORDER_PER_MILE_MIN) out.perMile = orderRound(pay / miles, 2);
  return out;
}

/* The row for `h`, ended now by `how` at `ended` (ms): the draft kept as it
 * left (orderDraft), its end filled in. `extra` is {pressed, rule, carried}:
 * a press's own moment, a rule's words in place of ORDER_RULES', and how many
 * orders were in the car. Returns the row object; orderLine makes it a
 * journal line, and a watch keeps it as an object until it ends
 * (orderWatchLine fills in how the GPS finished it). */
function orderRow(h, how, ended, extra) {
  var id = holdIdOf(h);
  var row = goneRecords.get(id) || orderDraft(h, scanner.held);
  goneRecords.delete(id);
  var x = extra || {};
  // Stamped when it is written, not when the order ended: rpi/doctor.py reads
  // a row stamped before the one written ahead of it as NTP stepping the
  // clock back, and a watch's row is written minutes after its end.
  // `times.ended` is the end. `seq` the same moment, so the sync keys one
  // row as one (syncKey's fallback, [kind, id, seq]).
  var at = Date.now();
  row.at = at;
  row.seq = at;
  row.how = how;
  row.rule = x.rule || ORDER_RULES[how] || null;
  if (typeof x.carried === 'number' && x.carried >= 2) row.carried = x.carried;
  row.times.pressed = typeof x.pressed === 'number' ? x.pressed : null;
  row.times.ended = ended;
  var took = row.times.took;
  var minutes = typeof took === 'number' && typeof ended === 'number' && ended >= took
    ? (ended - took) / 60000 : null;
  row.money = orderMoney(row.card.pay, minutes, row.drive.miles,
                         ORDER_DELIVERY_ENDS.indexOf(how) !== -1);
  // ...and, at a delivery's end, the pickups the GPS never visited timed off
  // the car's stops (stopWaitsOf), each kept with the store waits. Every end
  // is remembered first, so a stop at this order's door is no other order's.
  if (typeof ended === 'number') {
    stopEnds.push({ at: ended, id: id });
    if (stopEnds.length > STOP_LOG_MAX) stopEnds.splice(0, stopEnds.length - STOP_LOG_MAX);
  }
  if (ORDER_DELIVERY_ENDS.indexOf(how) !== -1) stopWaitsOf(row, h, ended, scanner.held);
  return row;
}

// A short sentence for each way an order ends, so a reader of the row needs
// no copy of this file to know what `how` means.
var ORDER_RULES = {
  drop: 'Drop pressed',
  gps: 'the GPS saw the car at its pinned door and then leave it',
  chooser: 'Drop with two in the car, the driver picking which',
  screen: 'the app\'s completion screen',
  offers: 'the offers page\'s tick taken back',
  replaced: 'a later Took put it down',
  expiry: 'its own clock ran out (card minutes x HOLD_OVERRUN + HOLD_GRACE_MS)',
  untick: 'the panel\'s Took taken back',
  boot: 'not restored at boot: more trips on file than MAX_HELD_FILE'
};

function orderLine(row) {
  return JSON.stringify(orderCompact(row)) + '\n';
}

/* A watch's waiting row, written: the watch ended `finish` ('door', 'area',
 * 'stop', or 'none' — its window out, or pushed out) at `ended`. Returns the
 * journal line, or '' for a watch with no row waiting (one opened by a build
 * before the record). */
function orderWatchLine(w, finish, ended) {
  var r = w && w.record;
  if (!r || typeof r !== 'object') return '';
  delete w.record;
  // Off a file a hand may have edited: the three parts written to here are
  // made whole rather than trusted.
  ['times', 'drive', 'card'].forEach(function (k) {
    if (!r[k] || typeof r[k] !== 'object') r[k] = {};
  });
  r.at = r.seq = Date.now();
  r.finish = finish;
  r.times.ended = ended;
  r.rule = finish === 'none'
    ? (r.rule || 'Drop pressed') + '; the GPS watched for its end and saw none, so the press stands'
    : (r.rule || 'Drop pressed') + '; then the GPS finished it (' + finish + ')';
  // ...the watch's own count to its end, and the fixes counted meanwhile
  // (orderBeat counts a watched order's too), where any fix was seen.
  var live = orderLive[w.holdId];
  if (live) {
    r.drive.fixes = live.fixes;
    r.drive.refused = live.refused;
    r.drive.gaps = live.gaps;
    r.drive.gapMinutes = orderRound(live.gapMs / 60000, 1);
  }
  if (typeof w.driven === 'number' && isFinite(w.driven) && (r.drive.fixes || 0) > 0) {
    r.drive.miles = orderRound(w.driven, 2);
    if (Array.isArray(r.missing)) {
      r.missing = r.missing.filter(function (m) { return m.indexOf('drive: no good GPS fix') !== 0; });
    }
  }
  var took = r.times.took;
  var minutes = typeof took === 'number' && ended >= took ? (ended - took) / 60000 : null;
  // A press the GPS finished is a delivery's end, as the report reads it
  // (its "Drop -> GPS 'door'"), and so is a press it watched and did not:
  // the press then stands as the end, the report's rule for a press.
  var delivery = ORDER_DELIVERY_ENDS.indexOf(r.how) !== -1;
  r.money = orderMoney(orderNum(r.card.pay), minutes, orderNum(r.drive.miles), delivery);
  return orderLine(r);
}

/* The rows for orders that ended with no drop row to ride with — the panel's
 * ✓ taken back, a boot that could not restore them, an order with no stated
 * minutes a bare Drop cleared — appended on their own. */
function orderRowsAlone(list, how, ended, extra) {
  if (!list || !list.length) return;
  appendLines(list.map(function (h) { return orderLine(orderRow(h, how, ended, extra)); }).join(''),
    function (err) {
      if (err) console.error('journal: could not record an order: ' + err.message);
    });
}

function heldForPanel(held) {
  return held
    ? Object.assign({ pay: held.pay, minutes: held.minutes, dropoff: held.dropoff || null,
        // ...and the place the phone printed for that stop, which Map view
        // asks for when the door is not on the NucBox (map-view.js pickPlace).
        place: placeOf(held),
        // What /api/held-end is told the pin is for. See holdIdOf.
        holdId: holdIdOf(held),
        // Its card's fix and size, so Map view can check this order's end
        // against them — see cardOf — and where the orders in the car at
        // its Took end (`after`, cardForSearch), searched from as well.
        card: cardForSearch(held),
        // ...and, on a batched trip (Assemble.batchPlan), how many doors it
        // has: the panel's "2 drops" beside the pay. Null otherwise.
        drops: batchDrops(held),
        // ...and whether the Trip Planner is kept on it (forgetPlanner): the
        // panel's own copy of the stops (live.html heldPlan) follows the
        // planner onto the order now first when the first is put down and
        // the trip goes on (setHeld), and goes when this says it went.
        plannerHeld: !!held.planner },
        // ...and DoorDash's map label for its end while no screen has given
        // one (the hold's `dropoffGuess`): Map view draws it, faded, "≈".
        // Only where there is one, so every other order's shape is as it was.
        !held.dropoff && held.dropoffGuess ? { dropoffGuess: held.dropoffGuess } : null,
        // ...and the card's dropoff shape off a multi-store DoorDash card
        // (the hold's `dropoffs`, `dropoffOrders`): Map view says "1 of 2
        // dropoffs" under a lone map label. Only where the hold has stores.
        Array.isArray(held.stores) && held.stores.length >= 2
          ? { dropoffs: held.dropoffs || null, dropoffOrders: held.dropoffOrders || null } : null,
        // ...and the GPS drop's state, which the in-car line on the panel
        // says. It was on /api/status alone — fetched once, at load — so a
        // panel left open never learned that a pin had armed or been refused.
        heldEndState(held))
    : null;
}

function withStack(read, now) {
  if (!read || !read.ready) return read;
  var held = holding(now);
  read.holding = heldForPanel(held);
  // The order in the car, on the phone again: no pair to weigh, and the panel
  // says what it is. See heldOwnCard. Any order in the car, first-taken first.
  var own = heldOrders(now).filter(function (h) {
    return heldOwnCard(h, read, now, true);
  })[0];
  read.heldCard = own ? holdIdOf(own) : null;
  // ...and what is on record of the card's store (restaurant waits,
  // storeWaitFor): the held order's own, or the offer's, at its pickup's pin
  // where the offer line on record is this card and that pin is in (and its
  // pickup, where the reading names none). Said on the place line; nothing
  // is judged by it.
  var onRecord = offerIsReading(scanner.offer, read) ? scanner.offer : null;
  // ...as the store's usual wait at this hour of the day (storeWaitNote: the
  // median of three or more measured waits within two hours of now's time of
  // day), "usually ~12 min wait (n=5)" on the card. Said, never weighed.
  var waited = own ? storeWaitNoteOfHold(own, now)
    : storeWaitNote(read.pickup || (onRecord && onRecord.pickup),
                    onRecord && offerPins[onRecord.id] ? offerPins[onRecord.id].pickup : null, now);
  if (waited) read.storeWait = { n: waited.n, usualMin: waited.usualMin };
  else delete read.storeWait;
  // Against every order in the car while carrying two is on (Stage 6,
  // Advice.stackMany), and the panel says which: "with ① + ②". With one
  // order that is stack() to the byte.
  read.stack = held && !read.heldCard
    ? Advice.stackMany(pairedWith(now, held), addOnAsCarded(timedLikeTheHeldJob(read)),
                       { target: read.target, band: read.band,
                         costPerMile: read.costPerMile }, now)
    : null;
  // Carrying two OFF with two in the car — a holding.json written while it
  // was on, read back at boot (MAX_HELD_FILE) — is weighed against the first
  // alone, as before Stage 6, and the line still says so ("vs ① only").
  if (read.stack && !carryingTwo(now) && heldOrders(now).length >= 2) read.stack.vsFirst = true;
  // ...and whether the offer's pickup is the store of one of those orders
  // (sameStoreOf): its holdId and its number on the line. Off the offer LINE,
  // which carries the doors and the fix a reading does not, and only while
  // that line is this reading's card (offerIsReading): a new card's reading
  // arrives before its line, and the store of the card before is not said
  // under it. On the stack, so it goes when the pair line goes.
  if (read.stack && offerIsReading(scanner.offer, read)) {
    var same = sameStoreOf(pairedWith(now, held), scanner.offer);
    if (same) {
      read.stack.sameStore = same.holdId;
      read.stack.sameStoreN = same.n;
    }
    // ...and the on-time hint, said beside the pair line (onTimeHint): asked
    // here, answered on a later reading of the same card once it is in.
    var ot = onTimeHint(scanner.offer, now);
    if (ot && ot.onTime) {
      read.stack.onTime = ot.onTime;
      if (ot.lateMin) read.stack.lateMin = ot.lateMin;
    } else if (ot && typeof ot.offWayMi === 'number') {
      read.stack.offWayMi = ot.offWayMi;
    }
    // ...and, for a DoorDash card that printed its store and not its
    // customer, the road miles the store adds and the range the card's
    // miles allow the customer (alongHint, Advice.alongRoute): asked here,
    // said on a later reading of the same card, as the hint is.
    var al = alongHint(scanner.offer, now);
    if (al) {
      read.stack.along = { pickMi: al.pickMi, dropLo: al.dropLo, dropHi: al.dropHi,
                           along: al.along };
    }
    // ...and what accepting adds to the run in the car by road, miles and
    // the router's minutes (addedHint, the owner's decisions of 22 Dec
    // 2026): put on after stackMany has weighed the pair, so nothing above
    // reads it, and said beside the pair line only.
    var ad = addedHint(scanner.offer, now);
    if (ad) {
      read.stack.added = { addMi: ad.addMi, addSec: ad.addSec, incl: ad.incl,
                           order: ad.order };
    }
  }
  if (carryingTwo(now)) {
    read.orders = ordersForPanel(now);
    read.unowned = Assemble.unowned(assembly);
  }
  return read;
}

/* The orders an offer is weighed against, first-taken first: every one in
 * the car while carrying two is on, and otherwise the first-taken alone, as
 * it was before the list — so with the flag off the pair line and the pair
 * row are what they were, whatever holding.json brought back. `held` is
 * holding(now), which the callers have already asked. */
function pairedWith(now, held) {
  return carryingTwo(now) ? heldOrders(now) : (held ? [held] : []);
}

/* A reading of an Uber add-on card, typed as one for Advice.stackMany.
 * The screen is on the OFFER LINE (scan_pi.emit_offer, OP.screen_type off the
 * card's whole text) and not on the reading, whose text is cut to 200
 * characters; so it is taken from the card on record, and only when this
 * reading IS that card — the same pay to the cent, card minutes and miles
 * (Assemble.cardSeen, the figures heldOwnCard recognises a card by). A
 * reading not proven to be that card is weighed as an ordinary offer, which
 * is the WIDER range: an add-on's shortest time is the longer one. Asked
 * with one order in the car as with two, since stackMany reads an add-on
 * the same way for both (best is worst with one: 2 Dec 2026). It was asked
 * only while carrying two, and with one order held the panel then typed the
 * card off the reading's own `screen` alone: two of the corpus's six add-on
 * texts lose their leg's plus signs and screen_type calls them 'uber.offer',
 * so for those the pair row (off the offer line's `addon`) recorded $30/hr
 * at both ends while the panel still drew "$30–40/hr". */
function addOnAsCarded(read) {
  var o = scanner.offer;
  if (!read || !o || !isAddOnCard(o)) return read;
  var c = Assemble.cardSeen(o, false), r = Assemble.cardSeen(read, true);
  if (!c || !r || c.pay === null || r.pay === null
      || Math.round(c.pay * 100) !== Math.round(r.pay * 100)
      || c.minutes !== r.minutes || c.miles !== r.miles) return read;
  return Object.assign({}, read, { screen: 'uber.addon' });
}

/* ---------- the same store as an order in the car --------------------------
 *
 * The owner's decision of 18 Oct 2026: an offer whose pickup is the same
 * restaurant as an order in the car is SAID so on the pair line — "same store
 * as ①", "same store as in car" with one — and nothing else changes: not the
 * verdict, not the state, not the range, not the pair row's arithmetic. The
 * rule is Assemble.samePickup (the door when both sides have one, quadrant
 * and type and one OCR look-alike tolerated; the name only when it is
 * distinctive and the two pickups are proven within half a mile).
 *
 * WHY HERE AND NOT ON THE PANEL. Three of the doors the rule reads live on
 * this side only — a hold's tapped `fields.pickupAddr`, its Trip Planner's
 * pickups (kept on the first order) and the pins this server keeps for them
 * — and the pair row is written here, so the record says which order the
 * offer shared a store with (`sameStore: <holdId>`, ids only, never the
 * store) under the same rule the glass used. The panel draws what it is
 * sent, as it draws the range.
 *
 * Against the orders the pair line weighs the offer against (pairedWith):
 * the note sits on that line and names one of ITS orders. `orders` is that
 * list, first-taken first; the first that shares the store is named. Never
 * the offer against its own hold (the held card come back is not paired). */
function sameStoreOf(orders, offer) {
  if (!offer || !orders || !orders.length) return null;
  var stops = orders[0] && orders[0].planner && Array.isArray(orders[0].planner.stops)
    ? orders[0].planner.stops : [];
  var mine = Assemble.pickupSide(offer, null, null);
  for (var i = 0; i < orders.length; i++) {
    var h = orders[i];
    if (!h || h.id === offer.id) continue;
    var side = Assemble.pickupSide(h, stops, holdIdOf(h));
    var by = Assemble.samePickup(side, mine, pickupsApartFn(side, offer));
    if (by) return { holdId: holdIdOf(h), n: i + 1, by: by };
  }
  return null;
}

/* Whether the offer on record is the card this reading is of: the pay to the
 * cent and the miles, which emit and emit_offer take off the same figures —
 * the rule live.html's onRecordIs holds the map's answer to. Not minutes: a
 * delivery card's count down between the two. */
function offerIsReading(o, read) {
  return !!o && !!read && typeof o.pay === 'number' && typeof read.pay === 'number'
    && Math.round(o.pay * 100) === Math.round(read.pay * 100)
    && (o.miles === undefined ? null : o.miles) === (read.miles === undefined ? null : read.miles);
}

/* The name rule's bound: how far apart the held store and the offer's pickup
 * can be, in miles, by what is PROVEN — or null. The held store's position is
 * a pin this server keeps for one of its own planner pickups (pickupPins, by
 * MV.pickupKey; any order's list, since with one order a pin stays where it
 * was asked); the offer's is its card's fix, which the gate passed
 * (MV.cardFix), and the drive to the pickup the card printed
 * (`toPickupMiles`) plus the fix's own error. A road is never shorter than
 * the straight line, so the pickup is inside that circle, and the sum is an
 * upper bound by the triangle inequality. Not slack for the car's motion
 * between the platform's figure and the fix: seconds, at most a few hundred
 * feet, and unmeasured (as MV.cardYardstick says). No pin, no fix or no
 * approach leg: null, and the name decides nothing. A function, so it is
 * worked out only when the names have already matched. */
function pickupsApartFn(side, offer) {
  return function () {
    var fix = MV.cardFix(offer).at;
    var leg = offer && offer.toPickupMiles;
    if (!fix || typeof leg !== 'number' || !isFinite(leg) || leg < 0) return null;
    var keys = (side.stops || []).map(MV.pickupKey).filter(Boolean);
    var err = typeof offer.gpsErr === 'number' && isFinite(offer.gpsErr) ? offer.gpsErr : 0;
    var best = null;
    heldOrders(Date.now()).forEach(function (o) {
      (Array.isArray(o.pickupPins) ? o.pickupPins : []).forEach(function (p) {
        if (keys.indexOf(p.q) === -1) return;
        var d = MV.crowMiles(fix, p) + leg + err / 1609.344;
        if (best === null || d < best) best = d;
      });
    });
    return best;
  };
}

/* Every order in the car as the panel draws it: heldForPanel's shape, with its
 * number (① first-taken), its app, and whether it is an add-on and to which.
 * Said beside `holding` (the first) only while carrying two is on. */
function ordersForPanel(now) {
  var list = heldOrders(now);
  // The Trip Planner's stops are kept on the first-taken order (the planner
  // branch in startScanner files them through holding()), and are the
  // panel's `heldPlan`.
  var stops = list[0] && list[0].planner && Array.isArray(list[0].planner.stops)
    ? list[0].planner.stops : [];
  return list.map(function (h, i) {
    var o = Object.assign(heldForPanel(h), { n: i + 1, app: h.app || null,
                                             addOn: !!h.addOn, of: h.of || null,
                                             // ...and the cue its end was
                                             // filed on (dropoffArrived).
                                             cue: h.endCue || null },
                          // ...and its pickups as the guard holds them, each
                          // order its own (pickupState).
                          pickupState(h));
    // With two in the car, where on that planner this order's end is
    // (planAt): Map view runs the car through both orders in the planner's
    // order only when it places both ends (MV.heldRuns). Absent with one,
    // whose shape is unchanged.
    if (list.length >= 2) o.planAt = planAtOf(stops, h);
    return o;
  });
}

/* The one dropoff stop of a Trip Planner that is this order's end, by its
 * index, or null: the stop on the same street as the order's end as it
 * stands (Assemble.sameStreet — the street before the first comma, case,
 * commas and spacing ignored, the rule plannerPickup and elimination stand
 * on), and only when exactly one stop is. Asked when the orders are sent,
 * against the end as it stands then, so an end filed after the planner was
 * read is asked again rather than remembered from before it. */
function planAtOf(stops, h) {
  if (!h || !h.dropoff) return null;
  var at = [];
  stops.forEach(function (s, i) {
    if (s && s.kind === 'dropoff' && Assemble.sameStreet(s.line || s.street, h.dropoff)) {
      at.push(i);
    }
  });
  return at.length === 1 ? at[0] : null;
}

/* ---------- a planner door behind the car (the fastest order's gap) --------
 *
 * Map view's fastest order (MV.fastestOrder, the owner's ask of 31 Oct) ran
 * from the car through EVERY door on the held planner, so on a batch whose
 * first order was delivered — its door still on the list the hold keeps
 * until a read shows the list's top, which a phone left on the map never
 * gives — the advice routed the car back to a customer already served, and
 * its "saves N min" was measured through that door too (AUDITS: "dropoffs
 * passed are not taken off the order").
 *
 * A door is behind the car only on POSITIVE evidence that the car finished
 * there:
 *   - an order the GPS put down (putDown 'gps': stopped at its pinned door,
 *     then left), or the delivery app's own completion screen put down
 *     (putDown 'screen');
 *   - a Drop's watch finished at its door (finishStep, how 'door').
 * Never a press of Drop (the owner drops early, before the door, on
 * purpose), the chooser, a watch finished by 'area' or 'stop', or an order
 * running out. Kept on the planner the car still drives by (the first-
 * taken's, which setHeld moves onto the trip's next order) as `passed`:
 * [{line, by, at}], the door as the order's end said it, matched to a stop
 * as planAtOf matches an end (the street with its number, one stop only),
 * so a door that is on the list twice, or not at all, marks nothing. At most
 * PLAN_PASSED_MAX, the newest kept. Goes with the planner (forgetPlanner).
 *
 * ADVICE ONLY: read by heldEndState's `dropsPassed` and nothing else — not
 * the armed end, not the GPS drop, not a finish, not a figure, not
 * attribution (planAtOf itself is untouched). */
var PLAN_PASSED_MAX = 12;

function planPassed(lines, by, now) {
  var h = scanner.held && scanner.held[0];
  var stops = plannerStopsOf(h);
  if (!stops) return;
  var was = Array.isArray(h.planner.passed) ? h.planner.passed : [];
  var add = [];
  (lines || []).forEach(function (line) {
    // A door: a street that starts with its house number (a town or a bare
    // street is no stop's door), on the list once.
    if (typeof line !== 'string' || !/^\s*\d+[A-Za-z]? +\S/.test(line.split(',')[0])) return;
    if (planAtOf(stops, { dropoff: line }) === null) return;
    if (was.concat(add).some(function (x) { return Assemble.sameStreet(x.line, line); })) return;
    add.push({ line: line, by: by, at: now });
  });
  if (!add.length) return;
  h.planner = Object.assign({}, h.planner, { passed: was.concat(add).slice(-PLAN_PASSED_MAX) });
  saveHold(h);
}

// The doors a hold's planner has behind the car, as kept (planPassed), or
// null with none: carried over a planner read onto the merged list.
function heldWasPassed(h) {
  var p = h && h.planner && Array.isArray(h.planner.passed) ? h.planner.passed : null;
  return p && p.length ? p : null;
}

// ...as the stops they are on the planner now, by MV.dropKey: matched
// afresh each time, so a door read fuller since is still the stop it was.
function plannerPassedKeys(h) {
  var stops = plannerStopsOf(h);
  var passed = heldWasPassed(h);
  if (!stops || !passed) return [];
  var out = [];
  passed.forEach(function (x) {
    var i = planAtOf(stops, { dropoff: x.line });
    var k = i === null ? null : MV.dropKey(stops[i]);
    if (k && out.indexOf(k) === -1) out.push(k);
  });
  return out;
}

/* ---------- put down by the delivery app's own screen ----------------------
 *
 * The owner, 22 Oct 2026: make it more hands-free. An order goes by the GPS
 * (stopped at the door, then gone) or by Drop, and many doors never arm (no
 * house number), so Drop is pressed at the door. This is a second positive
 * put-down: the app's own screen from AFTER the delivery was completed
 * (offer_parser.delivered_screen, sent once while it stays up by
 * rpi/scan_pi.py's emit_delivered). Never an accept, and nothing at all with
 * no order of that app in the car.
 *
 * Behind `"screenDrop": true` in rpi/config.json's settings, false unless it
 * says exactly true; SCREEN_DROP=1 or 0 overrides it, for the suites. OFF by
 * default because of what is on record: one DoorDash completion screen (30
 * Aug, four reads of one delivery) and no Uber one at all, the Uber shape
 * being public knowledge only. A snap of each app's real screen is what turns
 * it on. Off, every screen still writes its `delivered` row, saying what it
 * WOULD have done, so a shift can be held against the driver's own Drops.
 *
 * WHICH ORDER, by positive cues only, as with an address (Assemble.attribute):
 *   - the app must match — an order whose app is unknown is no match;
 *   - a screen whose frame was taken before an order's Took is not that
 *     order's (the assembler's own rule);
 *   - with two or more of that app, the customer the screen names
 *     ("Delivered to <name>") against each order's own (customersOf): exactly
 *     one match is the cue;
 *   - otherwise the one order of that app it can be about — the only one, or
 *     the only one taken before its frame (cue 'only', 'took') — unless the
 *     screen names a customer and that order's known customer is someone else.
 * With two or more and no cue, the Drop chooser opens on the panel — the one
 * Drop's own press opens (live.html openChooser, kind 'drop'), whose answer
 * comes back through /api/delivered as `by: 'chooser'` — and nothing is put
 * down unless the driver picks; left alone it closes and nothing goes.
 *
 * ONE PUT-DOWN PER SCREEN: an app's screen said again within
 * SCREEN_DROP_QUIET_MS of the last one taken up is the same screen lingering,
 * and does nothing, not even a row — otherwise, with two of an app held, the
 * first put down would leave the second "the only order of that app" for the
 * same screen, and an order taken while it is up would go by it.
 * Chosen, not measured, like the scanner's own DELIVERED_GAP_S.
 *
 * The drop row is putDown's, `by: 'screen'`. The `delivered` row: {v, kind,
 * at, id, seq, app, pay, held, would, cue, holdId, acted}, `pay` the figure
 * the screen printed (null for none), `held` how many orders of that app were
 * in the car, `would` 'put down', 'chooser', 'nothing held', 'before the
 * Took' or 'another customer'. No name: the customer stays off the journal. */
var SCREEN_DROP_QUIET_MS = envNumber('SCREEN_DROP_QUIET_MS', 120000);
var screenDropQuiet = {};
// Read as carryTwo is (settingOn): `"screenDrop": true`, SCREEN_DROP=1/0.
function screenDrop() { return settingOn('screenDrop'); }

// A customer's name as two readings of it can agree: its letters, lower case,
// at least three of them. "Pat Q." and "PatQ" are one name.
function customerKey(name) {
  var k = String(name || '').toLowerCase().replace(/[^a-z]/g, '');
  return k.length >= 3 ? k : null;
}

/* The customers an order in the car is known to be going to, as customerKey
 * gives them: the customer its end was filed with (Assemble.file keeps the
 * planner stop's name on the hold's fields, so it outlives the planner, which
 * the next offer card forgets), its own dropoff stop on the Trip Planner still
 * on record (planAtOf, the stop on its end's street), and each door of a
 * batched trip. */
function customersOf(h, stops) {
  var names = [];
  var filed = h.fields && h.fields.customer;
  if (filed && typeof filed === 'object') names.push(filed.value);
  var at = planAtOf(stops, h);
  if (at !== null && stops[at]) names.push(stops[at].name);
  (Array.isArray(h.drops) ? h.drops : []).forEach(function (d) {
    if (d) names.push(d.name);
  });
  return names.map(customerKey).filter(Boolean);
}

/* Whose delivery a completion screen of `app` is, among `orders` (heldOrders):
 * {would, pick, cue, mine, among}, `pick` the orders to put down, `mine` that
 * app's, and for the chooser `among`, those of them taken before the frame. */
function screenPick(app, name, at, orders) {
  var mine = orders.filter(function (o) { return o.app === app; });
  if (!mine.length) return { would: 'nothing held', pick: null, cue: null, mine: mine };
  var after = mine.filter(function (o) { return typeof o.tookAt !== 'number' || at >= o.tookAt; });
  if (!after.length) return { would: 'before the Took', pick: null, cue: null, mine: mine };
  var stops = orders[0] && orders[0].planner && Array.isArray(orders[0].planner.stops)
    ? orders[0].planner.stops : [];
  var key = customerKey(name);
  var named = key ? after.filter(function (o) {
    return customersOf(o, stops).indexOf(key) !== -1;
  }) : [];
  if (named.length === 1) return { would: 'put down', pick: named, cue: 'name', mine: mine };
  // ...the one order of that app the screen can be about: the only one, or
  // the only one taken before its frame.
  if (after.length === 1) {
    if (key && customersOf(after[0], stops).length) {
      return { would: 'another customer', pick: null, cue: null, mine: mine };
    }
    return { would: 'put down', pick: after, cue: mine.length === 1 ? 'only' : 'took',
             mine: mine };
  }
  return { would: 'chooser', pick: null, cue: null, mine: mine, among: after };
}

function deliveredArrived(said, now) {
  var app = said && (said.app === 'uber' || said.app === 'doordash') ? said.app : null;
  if (!app) return;
  if (screenDropQuiet[app] !== undefined && now < screenDropQuiet[app]) return;
  screenDropQuiet[app] = now + SCREEN_DROP_QUIET_MS;
  var at = typeof said.at === 'number' && isFinite(said.at) ? said.at : now;
  var orders = heldOrders(now);
  var p = screenPick(app, typeof said.name === 'string' ? said.name : null, at, orders);
  var on = screenDrop();
  appendLines(JSON.stringify({
    v: 1, kind: 'delivered', at: now, id: 'delivered-' + now, seq: 1, app: app,
    pay: numOrNull(said.pay), held: p.mine.length, would: p.would, cue: p.cue,
    holdId: p.pick && p.pick.length === 1 ? holdIdOf(p.pick[0]) : null,
    acted: on && (p.would === 'put down' || p.would === 'chooser')
  }) + '\n', function (err) {
    if (err) console.error('journal: could not record a completion screen: ' + err.message);
  });
  if (!on) return;
  if (p.would === 'chooser') {
    broadcast({ chooser: { kind: 'drop', closesInMs: CHOOSER_MS, by: 'screen',
                           rows: p.among.map(function (o) {
                             return { pick: holdIdOf(o), n: orders.indexOf(o) + 1,
                                      pay: numOrNull(o.pay), end: o.dropoff || null };
                           }) } });
    return;
  }
  if (p.would !== 'put down') return;
  var gone = p.pick[0];
  putDown(now, 'screen', function () {
    var left = holding(Date.now());
    // The panel takes the hold off this message as it takes an expiry off a
    // beat (live.html, a message carrying `holding` and no `ready`).
    var out = { screenDrop: { at: now, app: app, holdId: holdIdOf(gone), pay: numOrNull(gone.pay) },
                holding: heldForPanel(left) };
    if (left && carryingTwo(Date.now())) out.orders = ordersForPanel(Date.now());
    broadcast(out);
  }, p.pick);
}

/* ---------- on time for both: the owner's decision of 20 Oct 2026 ----------
 *
 * "Could the NucBox give an idea of the time? If time can't be determined,
 * distance out of the way is a reasonable place to start as well" — a simple
 * call on the card, when it can be worked out, that taking the second order
 * still delivers both on time. AUDITS.md records the decision: the NucBox
 * router's (OSRM's) own DRIVE TIMES are allowed for this one hint, narrowing
 * the Settled refusal of minutes for this use only. Still no pace, no minutes
 * from distance, and nothing here moves the verdict, the state or the range.
 *
 * Asked only with ONE order in the car and one offer on the glass, and only
 * when every point is pinned: the car (the offer card's own fix, as the
 * detour starts from it), the held order's pickup while the car has not
 * called there (one, from its kept pins; a pickup on record with no pin is
 * no answer), its end (the door-level pin GPS arrival arms on), and the
 * offer's pickup and dropoff, each searched here on the NucBox at door
 * level inside the offer card's disc (offerPin). And both deadlines: the
 * held order's Trip Planner "Expected by" for its dropoff stop (planAtOf),
 * else its card's deliverBy; the offer's deliverBy, else its own card
 * minutes from now, which is Uber's promise for it.
 *
 * Then at most three orders of the stops are asked of the router, the
 * sensible ones and no others:
 *   pickup still ahead   A-pick A-drop B-pick B-drop | A-pick B-pick A-drop
 *                        B-drop | B-pick A-pick A-drop B-drop
 *   food in the car      A-drop B-pick B-drop | B-pick A-drop B-drop |
 *                        B-pick B-drop A-drop
 * each arrival the sum of the router's leg times plus, for every pickup stop
 * before it, that store's median measured wait (storeWaitFor, the owner's
 * request of 22 Oct 2026) or, with fewer than two on record, PICKUP_ALLOW_S. 'both' when some order reaches each drop by
 * its deadline; otherwise the order least late in all, said by whichever of
 * the two is later ('late1' the held order, 'late2' the offer) and by how
 * many whole minutes, rounded up. Null when anything cannot be had.
 *
 * With every pin the extra road distance needs and no deadline (or a router
 * that gave no times), `offWayMi`: road(car → B-pick → A-drop) less
 * road(car → A-drop), with the held pickup in front when it is still ahead
 * and the new pickup either side of it, the shorter. NEVER through where the
 * new job ends (Settled: "Do not widen the detour"). The card's own way line
 * (live.html showWay) already says this figure from the same roads, so the
 * panel draws this one only where that line is not up. */

// The time allowed at each pickup for the food, in seconds. CHOSEN, NOT
// MEASURED: the fallback for a store with fewer than STORE_WAITS_MIN waits
// measured (restaurant waits, storeWaitFor), whose median is allowed instead.
var PICKUP_ALLOW_S = 5 * 60;
// How long a pair row waits for a hint still being asked, then is written
// with `onTime: null` (ms).
var ONTIME_WAIT_MS = envNumber('ONTIME_WAIT_MS', 4000);
// A road figure this far below zero is the router choosing different roads
// (the detour figure's own bound, map-view.js).
var ONTIME_NEG_MI = 0.05;

var offerPins = {};   // offer id -> { pickup: pin|null|undefined, dropoff: ... }
var onTimes = {};     // inputs key -> { hint, waiters } (hint undefined while asked)
var ONTIME_KEEP = 32;

function onTimeKeep(map, key, val) {
  map[key] = val;
  var keys = Object.keys(map);
  if (keys.length > ONTIME_KEEP) delete map[keys[0]];
}

/* One side of the offer pinned at door level inside its card's disc, or null
 * where it cannot be; undefined while asked. Asked once per offer and side,
 * by earlyDoor — so with the retries the held end is asked with, and from
 * the search made the moment the card was read (searchCardEarly). */
function offerPin(offer, side) {
  var on = offerPins[offer.id];
  if (!on) {
    on = { pickup: undefined, dropoff: undefined };
    onTimeKeep(offerPins, offer.id, on);
  }
  if (on[side] !== undefined || on[side + 'Asking']) return on[side];
  var text = side === 'pickup' ? (offer.pickupLine || offer.pickup) : offer.dropoff;
  on[side + 'Asking'] = true;
  var how = earlyDoor(text, MV.discFor(offerCard(offer, Date.now())), side === 'dropoff', function (r) {
    on[side + 'Asking'] = false;
    on[side] = r && r.at ? { lat: r.at.lat, lon: r.at.lon } : null;
    // ...and whether that null is the NucBox not answering (earlyDoor's
    // null from a search it asked), which the NucBox coming back lets go to
    // be asked again (nbxReaskOffer); a refusal is an answer and stands, and
    // a side that cannot be asked at all (no house number, no disc) is put
    // right below.
    on[side + 'Down'] = !r;
    onTimeAgain(offer);
  }, null, side !== 'pickup' ? null
    : offer.pickupLine ? offer.pickup : MV.bracketStore(offer.pickup));
  if (how === 'no') on[side + 'Down'] = false;
  return on[side + 'Asking'] ? undefined : on[side];
}

/* ---------- searched early: the owner's request of 21 Oct 2026 ------------
 *
 * "Search as soon as a card appears, cheaply — the NucBox does the work" and
 * "try to capture that information from every page scanned". Until this, an
 * offer's pickup and dropoff were asked of the NucBox only at ✓ Took (the
 * held end and its pickups), on the on-time hint's reading, or when Map view
 * opened, so the first door the GPS drop could arm on was a round trip to the
 * NucBox after the press, with the phone already showing the next screen.
 *
 * So, with NUCBOX_SEARCH set:
 *
 *   A CARD (the scanner's offer line): its pickup (DoorDash's printed door
 *   `pickupLine`, an Uber card's "Store (<n> <street>)") and its dropoff are
 *   searched the moment the card is read, inside THAT card's disc, by
 *   doorChain — the door-level search and the retries the held end is asked
 *   with, so a later ✓ Took (the panel's or the offers page's) asks exactly
 *   the same questions and finds every answer in nbxCache: no request, the pin
 *   at once. Map view's own questions (/api/nbx/search) and the on-time hint
 *   (offerPin) are answered from the same cache. Once per card (EARLY_CARDS).
 *
 *   ANY OTHER SCREEN, while an order is held: every address the scanner
 *   reports with a house number — a sighting's stops (navigation screens,
 *   Uber's customer sheet, a Trip Planner page), the planner line's stops, a
 *   dropoff line, DoorDash's place popup — is searched the same way inside
 *   each held order's disc, to warm the cache for the Took, the pin or the
 *   page that may want it. BOUNDED: at most EARLY_WARM_PER_MIN new searches in
 *   any minute, the rest dropped, not queued (a planner page re-read every
 *   second is the same texts, and a text already searched in that disc is
 *   skipped before it is counted).
 *
 * A search is a door's only: a text with no house number is not asked (a
 * street or a store's name inside a disc is any point on a mile of road, or
 * whichever branch). Never the public geocoder, and nothing is written to the
 * journal: the answers live in nbxCache (NBX_CACHE_MAX / NBX_CACHE_BYTES) and
 * the outcomes in `early` (EARLY_MAX), oldest out first. The rig sends a few
 * small HTTP questions; the NucBox does the searching. */

// How many searches' outcomes are kept, by text, side and disc. The answers
// themselves are nbxCache's, which has its own bounds. Chosen: a shift reads
// a few hundred cards, and an outcome is a few dozen bytes.
var EARLY_MAX = 200;
// The most NEW warming searches (another screen's address, an order held) in
// any 60 s. CHOSEN, NOT MEASURED: each is one to three questions to the
// NucBox, and six a minute is a planner page of stops and a sheet or two,
// while the NucBox's Nominatim answers a bounded search in well under a
// second. A card's own pickup and dropoff are not counted: two per card.
var EARLY_WARM_PER_MIN = 6;
// ...the "minute" itself, settable for the suite only (ms).
var EARLY_WARM_MS = envNumber('EARLY_WARM_MS', 60000);
// Card ids already searched (once a card, however often it is re-read).
var EARLY_CARDS = 32;
var early = new Map();          // key -> { done, res, waiters }
var earlyWarmAts = [];          // when each warming search of the last minute began
var earlyCards = [];

function earlyKeep(key, on) {
  early.set(key, on);
  while (early.size > EARLY_MAX) early.delete(early.keys().next().value);
}

/* The door for `text` inside `disc`, by doorChain, through `done(r)`: r is
 * {at, asked, via} for a door, {at: null, why} for doorChain's refusal, or
 * null when it cannot be asked (no NUCBOX_SEARCH, no house number, no disc)
 * or the NucBox did not answer (kept as null for END_RETRY_MS, so a NucBox
 * that is down is not asked again by every read of a screen; the held end's
 * and pickups' own retry still runs).
 * `named` is an end's search (doorChain's street-index step), not a
 * pickup's. Returns what it did: 'no', 'cached', 'asking' (joined a search
 * already out) or 'asked'. Callers that must not ask pass `onlyIf` and get
 * 'skip' when it says no. `store`, a pickup's only, is the store's name
 * beside its door: where the door chain pins nothing, the store's street
 * printed short is asked as the Took's search will ask it (pickupTail). */
function earlyDoor(text, disc, named, done, onlyIf, store) {
  var plan = pickupDoorPlan(text);
  if (!NBX.search || !plan || !disc || !nbxTerm(plan.street)) {
    done(null);
    return 'no';
  }
  store = !named && typeof store === 'string' && store && store !== text ? store : null;
  var key = (named ? 'end' : 'pickup') + '\n' + MV.discBox(disc) + '\n' + text
          + (store ? '\n' + store : '');
  var on = early.get(key);
  if (on && on.done && on.until && Date.now() > on.until) {
    early.delete(key);
    on = null;
  }
  if (on && on.done) {
    done(on.res);
    return 'cached';
  }
  if (on) {
    on.waiters.push(done);
    return 'asking';
  }
  if (onlyIf && !onlyIf()) return 'skip';
  on = { done: false, res: null, waiters: [done] };
  earlyKeep(key, on);
  var finish = function (r, keep) {
    on.done = true;
    on.res = r;
    if (!keep) on.until = Date.now() + END_RETRY_MS;
    var w = on.waiters;
    on.waiters = [];
    w.forEach(function (f) { f(r); });
  };
  var ask = function (target, read, answered, unanswered) {
    if (nbxCache.has(target)) return answered(nbxCache.get(target));
    nbxAsk(target, function (err, body) {
      var out = err ? null
        : read ? read(body) : Array.isArray(body) ? nbxHits(body) : null;
      // (pickupTail's questions, past the door's own answer, end on that
      // answer when not answered; doorChain's own end the search as none.)
      if (!out) return unanswered && unanswered.tail ? unanswered() : finish(null, false);
      nbxRemember(target, out);
      answered(out);
    });
  };
  // A refusal carries what it measured (`reach`, reachOf over the answers
  // doorChain chose among): the log's, through searchCardEarly. Nothing that
  // reads the outcome to pin or decide (offerPin, warmEarly) reads it.
  var settle = function (res, asked, via, seen) {
    if (res.at) return finish({ at: { lat: res.at.lat, lon: res.at.lon }, asked: asked, via: via }, true);
    var out = { at: null, why: res.why };
    // ...and how far out the nearest such door was ('none': pickInDisc's
    // `nearest`, null where the box held nothing), for the words the log
    // says it in (endWhyOf): without it every 'none' read as nothing answered.
    if (res.why === 'none' && res.nearest !== undefined) out.nearest = res.nearest;
    var reach = seen ? reachOf(res, seen.hits, disc, seen.plan) : null;
    if (reach) out.reach = reach;
    finish(out, true);
  };
  doorChain(plan, disc, named, ask, function (res, asked, via, seen) {
    if (!store) return settle(res, asked, via, seen);
    pickupTail(plan, store, disc, res, ask, function (res2, asked2, via2) {
      settle(res2, via2 ? asked2 : asked, via2 || via, res2 === res ? seen : null);
    });
  });
  return 'asked';
}

/* The hook for a card: its pickup and dropoff searched once, inside its own
 * disc. A card read before its fix is asked again on the next reading. */
function searchCardEarly(offer, now) {
  if (!NBX.search || !offer || typeof offer.id !== 'string') return;
  if (earlyCards.indexOf(offer.id) !== -1) return;
  // (Its card with the held orders' ends, offerCard: searched from them too.)
  var card = offerCard(offer, now);
  var disc = MV.discFor(card);
  if (!disc) return;
  earlyCards = earlyCards.concat([offer.id]).slice(-EARLY_CARDS);
  // What each search found, said in the log when the NucBox was asked and
  // refused (pinSaidNone's "offer" line; never for a text it could not ask:
  // no house number, no NucBox, a NucBox not answering). Which pin it is in
  // the hold's words: 'store N' on a DoorDash card listing its stores, else
  // 'pickup', and 'end' for the dropoff.
  var stores = storesOf(offer) || [];
  var whichOf = function (t) {
    for (var i = 0; i < stores.length; i++) if (stores[i].door === t) return 'store ' + (i + 1);
    return 'pickup';
  };
  // ...with what the refusal measured (r.reach, earlyDoor's) and what THIS
  // card said of its miles beside it (reachCard): a copy, as the outcome is
  // shared by every card that asks the same text in the same box.
  // ...and how many orders were in the car when the card was read: an offer
  // shown while one is held may print miles that start at THAT order's end
  // (the 29 Oct shift's #6, MV.afterParts) — the one case where the reach
  // itself was too small, and since 9 Nov the disc has an `also` circle
  // round each such end that is placed (offerCard); the radius says them.
  var inCar = 0;
  try { inCar = heldOrders(typeof now === 'number' ? now : Date.now()).length; } catch (e) { inCar = 0; }
  var said = function (which, door) {
    return function (r) {
      if (r && !r.at && r.why) {
        var reach = r.reach ? reachCard(Object.assign({}, r.reach), card) : null;
        if (reach && inCar) reach.held = inCar;
        pinSaidNone(offer.id, which, endWhyOf(r), door, true, reach);
      }
    };
  };
  // (The printed door with its store's name beside it, for the store's
  // street printed short: pickupTail, as the Took's pickupAsks has it. And
  // Uber's "<Store> (<n> <street>)" with the name before its bracket,
  // MV.bracketStore, the owner's Uber offers of 2 Nov: pickupAsks hands the
  // same name for the same text, so the Took's questions are these.)
  [offer.pickupLine, offer.pickup].forEach(function (t) {
    if (typeof t === 'string') {
      earlyDoor(t, disc, false, said(whichOf(t), t), null,
                t === offer.pickupLine ? offer.pickup : MV.bracketStore(t));
    }
  });
  if (typeof offer.dropoff === 'string') {
    earlyDoor(offer.dropoff, disc, true, said('end', offer.dropoff));
  }
  // ...and every OTHER store's printed door on a DoorDash stops card
  // (storesOf: two stores or more, DoorDash's only; the dd stores entry's
  // Open in AUDITS.md). Map view searched the second store by its door for
  // the preview, while this server asked only after ✓ Took (pickupAsks), so
  // its pin — the restaurant guard's, visitPickups', the run's — landed a
  // round trip after the press. Asked here as pickupAsks will ask it at the
  // Took: a pickup's door (earlyDoor `named` false), door level, in THIS
  // card's disc, so the Took's questions are answered from nbxCache and the
  // status carries every store's pin at once. A store, never a dropoff (the
  // card's customers are `dropoff` above, a store's door never one). The
  // first store's door is `pickupLine`, asked above, and earlyDoor skips a
  // text already searched in this disc. The others are counted against the
  // warming budget (EARLY_WARM_PER_MIN): the card's own two stay free as
  // they were, and a third or fourth store past the minute's budget is
  // simply left to the Took, as every store was before.
  (storesOf(offer) || []).forEach(function (st) {
    if (!st.door || st.door === offer.pickupLine) return;
    earlyDoor(st.door, disc, false, said(whichOf(st.door), st.door),
              function () { return earlyRoom(now); }, st.name);
  });
}

// One more warming search allowed this minute (EARLY_WARM_PER_MIN), counted
// when it is: warmEarly's budget, shared.
function earlyRoom(now) {
  earlyWarmAts = earlyWarmAts.filter(function (t) { return now - t < EARLY_WARM_MS; });
  if (earlyWarmAts.length >= EARLY_WARM_PER_MIN) return false;
  earlyWarmAts.push(now);
  return true;
}

/* Every address with a house number a scanner line reports, as [{text,
 * pickup}]: a sighting's stops, a planner line's stops, a
 * dropoff line, a place popup. Words in, words out: nothing is kept. */
function addressesOf(read) {
  var out = [];
  function add(a, pickup) {
    if (!a || typeof a !== 'object') return;
    var t = typeof a.line === 'string' && a.line ? a.line
      : typeof a.street === 'string' ? a.street : null;
    if (t && pickupDoorPlan(t)) out.push({ text: t, pickup: !!pickup });
  }
  var stops = function (list) {
    (Array.isArray(list) ? list : []).forEach(function (s) {
      add(s, s && s.kind === 'pickup');
    });
  };
  // A sighting carries every address it saw as a stop: a planner page's,
  // a customer sheet's, a navigation screen's one (scan_pi.sighting_stops).
  if (read.sighting) stops(read.sighting.stops);
  if (read.planner) stops(read.planner.stops);
  if (read.dropoff) add(read.dropoff, false);
  if (read.popup) add(read.popup, read.popup.role === 'pickup');
  return out;
}

/* The hook for every other screen: while an order is held, each address
 * searched inside each held order's disc, EARLY_WARM_PER_MIN new searches a
 * minute at most. */
function warmEarly(read, now) {
  if (!NBX.search) return;
  var said = addressesOf(read);
  if (!said.length) return;
  var orders = heldOrders(now);
  earlyWarmAts = earlyWarmAts.filter(function (t) { return now - t < EARLY_WARM_MS; });
  var room = function () {
    if (earlyWarmAts.length >= EARLY_WARM_PER_MIN) return false;
    earlyWarmAts.push(now);
    return true;
  };
  orders.forEach(function (h) {
    var disc = heldDisc(h);
    if (!disc) return;
    said.forEach(function (a) {
      earlyDoor(a.text, disc, !a.pickup, function () {}, room);
    });
  });
}

// Minutes since midnight as the nearest such moment to `now` (ms).
//
// Set as the WALL CLOCK's hour and minute on that day, and moved by a calendar
// day, never as midnight plus so many minutes. On a day the clocks change the
// two differ by an hour all day: on 1 Nov 2026 (US Eastern falls back) a
// "Deliver by" due this minute came out 60 minutes past, and test_server's
// on-time checks said "late 66" for an order due now, all of that day — the
// release gate's run on 4b6e148 was made on it. Measured: the six on-time and
// store-wait checks failed at 01:23 and 02:36 EST and pass with this.
function dueAt(minOfDay, now) {
  if (typeof minOfDay !== 'number' || !isFinite(minOfDay)) return null;
  var at = function (dayShift) {
    var d = new Date(now);
    d.setDate(d.getDate() + dayShift);
    d.setHours(Math.floor(minOfDay / 60), Math.round(minOfDay % 60), 0, 0);
    return d.getTime();
  };
  var t = at(0);
  if (t < now - 12 * 3600000) t = at(1);
  else if (t > now + 12 * 3600000) t = at(-1);
  return t;
}

/* What the hint is worked out from, or { none: true } when it cannot be, or
 * { pending: true } while the offer's pins are still being asked. */
function onTimeInputs(offer, now) {
  var orders = heldOrders(now);
  if (orders.length !== 1 || !offer || typeof offer.id !== 'string') return { none: true };
  var h = orders[0];
  if (h.id === offer.id) return { none: true };
  var car = MV.cardFix(offer).at;
  var aDrop = heldEndPin(h);
  if (!car || !aDrop) return { none: true };
  var listed = Array.isArray(h.pickups) ? h.pickups : [];
  var visited = listed.filter(function (e) { return e.visited; }).map(function (e) { return e.q; });
  var ahead = listed.filter(function (e) { return !e.visited; }).map(function (e) { return e.q; });
  var pins = (Array.isArray(h.pickupPins) ? h.pickupPins : []).filter(function (p) {
    return p.q && visited.indexOf(p.q) === -1;
  });
  // A pickup ahead with no pin, or more than one ahead: not a run to time.
  if (pins.length > 1 || ahead.some(function (q) {
    return !pins.some(function (p) { return p.q === q; });
  })) return { none: true };
  var bPick = offerPin(offer, 'pickup');
  var bDrop = offerPin(offer, 'dropoff');
  if (bPick === undefined || bDrop === undefined) return { pending: true };
  var stops = h.planner && Array.isArray(h.planner.stops) ? h.planner.stops : [];
  var at = planAtOf(stops, h);
  var aDue = dueAt(at !== null && stops[at] ? stops[at].expectedBy : null, now);
  // ...else the Expected by filed on the hold with its end (Assemble.file):
  // a new card forgets the planner (forgetPlanner), and the field stays.
  var filed = h.fields && h.fields.expectedBy;
  if (aDue === null && filed) aDue = dueAt(filed.value, now);
  if (aDue === null) aDue = dueAt(h.deliverBy, now);
  var bDue = dueAt(offer.deliverBy, now);
  if (bDue === null && typeof offer.minutes === 'number' && isFinite(offer.minutes)
      && offer.minutes > 0) bDue = now + offer.minutes * 60000;
  var pt = function (p) { return p ? { lat: p.lat, lon: p.lon } : null; };
  // The time allowed at each pickup: that store's median measured wait where
  // it has STORE_WAITS_MIN of them (storeWaitFor), else PICKUP_ALLOW_S.
  var aWait = pins.length ? storeWaitFor(storeNameOf(h, pins[0].q), pins[0]) : null;
  var bWait = storeWaitFor(offer.pickup, bPick);
  return { car: pt(car), aPick: pins.length ? pt(pins[0]) : null, aDrop: pt(aDrop),
           bPick: pt(bPick), bDrop: pt(bDrop), aDue: aDue, bDue: bDue,
           aWaitS: aWait ? aWait.medianS : PICKUP_ALLOW_S,
           bWaitS: bWait ? bWait.medianS : PICKUP_ALLOW_S };
}

/* One route question of the router, ours alone: the leg times and metres
 * (no shape), or null for any answer that is not a route, a refusal, or a
 * point moved past the detour's SNAP_MI to reach a road. */
function roadLegs(pts, done) {
  var target = NBX.route + '/route/v1/driving/' + pts.map(function (p) {
    return p.lon.toFixed(6) + ',' + p.lat.toFixed(6);
  }).join(';') + '?overview=false';
  if (nbxCache.has(target)) return done(nbxCache.get(target));
  nbxAsk(target, function (err, body) {
    var r0 = !err && body && body.code === 'Ok' && Array.isArray(body.routes) && body.routes[0];
    var wps = body && Array.isArray(body.waypoints) ? body.waypoints : [];
    var legs = r0 && Array.isArray(r0.legs) ? r0.legs : [];
    var num = function (x) { return typeof x === 'number' && isFinite(x) && x >= 0; };
    var out = null;
    if (r0 && legs.length === pts.length - 1 && wps.length === pts.length
        && wps.every(function (w) {
          return w && num(w.distance) && w.distance / 1609.344 <= MV.SNAP_MI;
        })
        && legs.every(function (l) { return l && num(l.distance); })) {
      out = { metres: legs.map(function (l) { return l.distance; }),
              seconds: legs.every(function (l) { return num(l.duration); })
                ? legs.map(function (l) { return l.duration; }) : null };
    }
    if (out) nbxRemember(target, out);
    // ...and, second, whether the router did not answer at all (onTimeWork's
    // `down`): a hint worked out without it is asked again when the NucBox
    // is back (nbxReaskOffer), where a refusal about the points is not.
    done(out, !!err);
  });
}

function sumOf(xs) {
  return xs.reduce(function (a, b) { return a + b; }, 0);
}

/* The hint from the inputs: { onTime, lateMin, offWayMi }, through done(). */
function onTimeWork(inp, done) {
  // Whether any road question went unanswered (roadLegs' second argument),
  // handed on beside the hint so onTimeHint can mark it to ask again.
  var down = false;
  var said = done;
  done = function (hint) { said(hint, down); };
  var legs = function (pts, then) {
    roadLegs(pts, function (r, failed) {
      if (failed) down = true;
      then(r);
    });
  };
  var P = 'P', D = 'D';
  var seqs = inp.aPick
    ? [[[inp.aPick, P, 1], [inp.aDrop, D, 1], [inp.bPick, P, 2], [inp.bDrop, D, 2]],
       [[inp.aPick, P, 1], [inp.bPick, P, 2], [inp.aDrop, D, 1], [inp.bDrop, D, 2]],
       [[inp.bPick, P, 2], [inp.aPick, P, 1], [inp.aDrop, D, 1], [inp.bDrop, D, 2]]]
    : [[[inp.aDrop, D, 1], [inp.bPick, P, 2], [inp.bDrop, D, 2]],
       [[inp.bPick, P, 2], [inp.aDrop, D, 1], [inp.bDrop, D, 2]],
       [[inp.bPick, P, 2], [inp.bDrop, D, 2], [inp.aDrop, D, 1]]];
  var none = { onTime: null, lateMin: null, offWayMi: null };
  // The detour, never through the new job's end: car (→ A-pick) → A-drop
  // against the same with B-pick put in, either side of A-pick.
  var distance = function () {
    if (!inp.bPick) return done(none);
    var asks = [[inp.car].concat(inp.aPick ? [inp.aPick] : [], [inp.aDrop])].concat(inp.aPick
      ? [[inp.car, inp.bPick, inp.aPick, inp.aDrop], [inp.car, inp.aPick, inp.bPick, inp.aDrop]]
      : [[inp.car, inp.bPick, inp.aDrop]]);
    var got = [], left = asks.length;
    asks.forEach(function (pts, i) {
      legs(pts, function (r) {
        got[i] = r;
        if (--left) return;
        if (got.some(function (g) { return !g; })) return done(none);
        var miles = got.map(function (g) { return sumOf(g.metres) / 1609.344; });
        var extra = Math.min.apply(null, miles.slice(1)) - miles[0];
        done({ onTime: null, lateMin: null,
               offWayMi: extra < -ONTIME_NEG_MI ? null : Math.round(Math.max(0, extra) * 10) / 10 });
      });
    });
  };
  if (inp.aDue === null || inp.bDue === null || !inp.bPick || !inp.bDrop) return distance();
  var left = seqs.length, best = null;
  seqs.forEach(function (seq) {
    legs([inp.car].concat(seq.map(function (s) { return s[0]; })), function (r) {
      if (r && r.seconds) {
        var t = inp.now, late = { 1: 0, 2: 0 };
        seq.forEach(function (s, i) {
          t += r.seconds[i] * 1000;
          if (s[1] === D) late[s[2]] = Math.max(0, t - (s[2] === 1 ? inp.aDue : inp.bDue));
          else t += (s[2] === 1 ? inp.aWaitS : inp.bWaitS) * 1000;
        });
        if (!best || late[1] + late[2] < best[1] + best[2]) best = late;
      }
      if (--left) return;
      if (!best) return distance();
      if (!best[1] && !best[2]) return done({ onTime: 'both', lateMin: null, offWayMi: null });
      var who = best[1] >= best[2] ? 1 : 2;
      done({ onTime: 'late' + who, lateMin: Math.ceil(best[who] / 60000), offWayMi: null });
    });
  });
}

/* The hint for this offer now: the answer, null for none, or undefined while
 * it is being asked (then `waiter`, if given, is called with it once it is
 * in). Nothing at all without NUCBOX_ROUTER. */
function onTimeHint(offer, now, waiter) {
  if (!NBX.route) return null;
  var inp = onTimeInputs(offer, now);
  if (inp.none) return null;
  if (inp.pending) {
    var pk = offer.id + '\npending';
    if (waiter) {
      var pw = onTimes[pk] || { hint: undefined, waiters: [] };
      onTimeKeep(onTimes, pk, pw);
      pw.waiters.push(waiter);
    }
    return undefined;
  }
  // Pins and deadlines, never `now`: a card's hint is worked out once.
  var key = offer.id + '\n' + JSON.stringify(inp);
  var on = onTimes[key];
  if (on) {
    if (on.hint === undefined && waiter) on.waiters.push(waiter);
    return on.hint;
  }
  on = { hint: undefined, waiters: [] };
  onTimeKeep(onTimes, key, on);
  inp.now = now;
  onTimeWork(inp, function (hint, down) {
    on.hint = hint;
    // (The router not answering, for nbxReaskOffer to let it go.)
    on.down = !!down;
    var w = on.waiters;
    on.waiters = [];
    w.forEach(function (f) { f(hint); });
  });
  // The waiter is called only when the answer is not returned here.
  if (on.hint === undefined && waiter) on.waiters.push(waiter);
  return on.hint;
}

/* ---------- along the route: a DoorDash card with no dropoff ---------------
 *
 * The owner's snap of 20 Nov: an Uber order in the car, its door pinned, and
 * a DoorDash card up that printed its store's door and "Customer dropoff".
 * "I just need to see and know it is along the current route I am working to
 * not add too much time." The on-time hint needs both of the offer's ends;
 * this card has one, so the pair line said nothing about the route.
 *
 * The figures are Advice.alongRoute's (the geometry and why each bound
 * holds); this asks the roads they are worked from, of the NucBox's router,
 * from the pins the on-time hint already has (onTimeInputs: the card's fix,
 * the held order's pickup ahead and its door-level end, the offer's store
 * searched at door level in its card's disc by offerPin, through the search
 * plans and nbxCache):
 *
 *   base     car (-> held pickup) -> held end
 *   runs     the same with the store put in, either side of the held pickup;
 *            the shorter is the pickup's figure, and the road left from the
 *            store to the held end on it is `afterMi`
 *   to       car -> store, the road the card's miles start with
 *
 * Only for: a DoorDash card whose store's door is printed (`pickupLine`) and
 * whose customer is not (no `dropoff`; a card that names it is the on-time
 * hint's), whose miles MV.bandTarget reads as the whole job from the car (a
 * stops card, vouched for, not doubted, not an early look), with ONE order in
 * the car whose run onTimeInputs can measure. Anything else, a NucBox down or
 * a road it would not give: nothing, and the pair line is as it was. Never
 * under lite, whose NucBox bases are empty. Distances only, said beside the
 * pair line; nothing here reaches the verdict, the state, the range, the rate
 * or the pair row (AUDITS.md, Settled). */
function alongInputs(offer, now) {
  if (!offer || offer.app !== 'doordash' || typeof offer.pickupLine !== 'string'
      || !offer.pickupLine || offer.dropoff) return { none: true };
  var target = MV.bandTarget(offerCard(offer, now), 'dropoff');
  if (!target || !target.less) return { none: true };
  var inp = onTimeInputs(offer, now);
  if (inp.none || inp.pending) return inp;
  if (!inp.bPick) return { none: true };
  return { car: inp.car, aPick: inp.aPick, aDrop: inp.aDrop, bPick: inp.bPick,
           cardMi: target.miles };
}

function alongWork(inp, done) {
  var down = false;
  var base = [inp.car].concat(inp.aPick ? [inp.aPick] : [], [inp.aDrop]);
  var runs = inp.aPick
    ? [[inp.car, inp.bPick, inp.aPick, inp.aDrop], [inp.car, inp.aPick, inp.bPick, inp.aDrop]]
    : [[inp.car, inp.bPick, inp.aDrop]];
  var asks = [base, [inp.car, inp.bPick]].concat(runs);
  var got = [], left = asks.length;
  var mi = function (metres) { return sumOf(metres) / 1609.344; };
  asks.forEach(function (pts, i) {
    roadLegs(pts, function (r, failed) {
      if (failed) down = true;
      got[i] = r;
      if (--left) return;
      if (got.some(function (g) { return !g; })) return done(null, down);
      var best = null;
      runs.forEach(function (pts2, k) {
        var g = got[k + 2], total = mi(g.metres);
        if (best === null || total < best.total) {
          best = { total: total, after: mi(g.metres.slice(pts2.indexOf(inp.bPick))) };
        }
      });
      var pick = best.total - mi(got[0].metres);
      if (pick < -ONTIME_NEG_MI) return done(null, down);
      done(Advice.alongRoute({ pickMi: pick, approachMi: mi(got[1].metres),
                               cardMi: inp.cardMi, afterMi: best.after,
                               slackMi: MV.bandMiles(inp.cardMi) }), down);
    });
  });
}

/* The along-route figures for this offer now, null for none, undefined while
 * asked. Kept beside the on-time hint's answers (onTimes), so a NucBox that
 * comes back asks them again with it (nbxReaskOffer). */
function alongHint(offer, now) {
  if (!NBX.route || !NBX.search || LITE) return null;
  var inp = alongInputs(offer, now);
  if (inp.none) return null;
  if (inp.pending) return undefined;
  var key = offer.id + '\nalong\n' + JSON.stringify(inp);
  var on = onTimes[key];
  if (on) return on.hint;
  on = { hint: undefined, waiters: [] };
  onTimeKeep(onTimes, key, on);
  alongWork(inp, function (hint, down) {
    on.hint = hint;
    on.down = !!down;
  });
  return on.hint;
}

/* ---------- what accepting adds: the owner's request of 22 Dec 2026 --------
 *
 * "Calculate the distance and time that accepting the extra order would add
 * to the route I am already working on, which would give me a better idea of
 * what that order is worth." His snaps that day: an order in the car, a
 * DoorDash card up, and the pair line saying the range and nothing about the
 * road, the way line refusing ("card may not count the drive") while this
 * server had "+0.5 road mi" and the along range on the stack all along.
 *
 * His decisions of the same day, which narrow two Settled entries (AUDITS.md,
 * "The router's drive times" and "Do not widen the detour"):
 *   (D1) the router's drive time for the extra stops may be SHOWN, "+9 min by
 *        road (no traffic)", display only — never into the verdict, the
 *        state, the rate, the range, the pair row or speech that decides;
 *   (D2) the added miles include the new order's drop where the rig has a
 *        real pin for it (an Uber card's searched door; a DoorDash card's
 *        only once a door is found, never its ≈ map label), the stops in the
 *        shortest order; otherwise to its pickup only.
 *
 * So, for one or two orders in the car whose remaining run can be measured
 * (each one's end pinned at door level, at most one pickup still ahead and
 * that one pinned, as onTimeInputs asks of one), and the offer's store
 * searched at door level (offerPin):
 *
 *   without  car -> the held stops left, pickups before their own drops, in
 *            the order of least router time;
 *   with     the same with the new pickup, and its drop where it is a pin,
 *            in any legal order. With no drop pin the new pickup is put in
 *            before the run's last stop, never after it: after the held end
 *            it is the next trip, not the detour, and "to its pickup" is
 *            what the driver is told it measures.
 *
 * THREE router questions at most, whatever the number of orders: one table
 * (the drive seconds between every two of the points, the relay's own
 * /table/v1 question, as the planner's fastest order asks it) to choose both
 * orders — two held orders with a pickup each and the new pickup and drop is
 * six stops, 90 legal orders, which asked one route each would be 90
 * questions — then one route question for each chosen order (roadLegs, the
 * on-time hint's own, cached in nbxCache with its point-snapped-too-far
 * refusal), whose metres and seconds the figures are the difference of.
 * Chosen by time, not miles: the driver's question is what the extra stops
 * cost him, and a route the router would not drive is no measure of it.
 *
 * Returns { addMi, addSec, incl: 'drop'|'pickup', order } — `order` the
 * stops of the chosen run, 'P1' 'D1' 'P2' 'D2' for the held orders and 'PN'
 * 'DN' for the new one — or null where anything cannot be had: a NucBox down,
 * a road it would not give, a figure below zero past the detour's own bound
 * (the router choosing different roads). Never under lite, whose NucBox
 * bases are empty. Said beside the pair line and nowhere else: the stack
 * carries it and the panel draws it; withStack puts it on after stackMany
 * has decided, and the pair row (writePairing) has its own stack and never
 * sees it. rpi/test_server.py holds the verdict, the state and the range
 * byte-identical with the router and without. */
var ADDED_TABLE_MAX = 7;   // the car and six stops: two held orders and the new one

function addedInputs(offer, now) {
  var orders = heldOrders(now);
  if (!orders.length || orders.length > 2 || !offer || typeof offer.id !== 'string') {
    return { none: true };
  }
  if (orders.some(function (h) { return h.id === offer.id; })) return { none: true };
  var car = MV.cardFix(offer).at;
  if (!car) return { none: true };
  var pt = function (p) { return { lat: p.lat, lon: p.lon }; };
  var held = [];
  for (var i = 0; i < orders.length; i++) {
    var h = orders[i];
    var end = heldEndPin(h);
    if (!end) return { none: true };
    // The held pickups as onTimeInputs reads them: one still ahead, pinned,
    // or none; anything else is not a run to measure.
    var listed = Array.isArray(h.pickups) ? h.pickups : [];
    var visited = listed.filter(function (e) { return e.visited; }).map(function (e) { return e.q; });
    var ahead = listed.filter(function (e) { return !e.visited; }).map(function (e) { return e.q; });
    var pins = (Array.isArray(h.pickupPins) ? h.pickupPins : []).filter(function (p) {
      return p.q && visited.indexOf(p.q) === -1;
    });
    if (pins.length > 1 || ahead.some(function (q) {
      return !pins.some(function (p) { return p.q === q; });
    })) return { none: true };
    held.push({ pick: pins.length ? pt(pins[0]) : null, drop: pt(end) });
  }
  var bPick = offerPin(offer, 'pickup');
  // (D2) the new drop only where the card printed a door to search and the
  // search found it: a DoorDash "Customer dropoff" prints none, and its map
  // label is never asked here.
  var bDrop = offer.dropoff ? offerPin(offer, 'dropoff') : null;
  if (bPick === undefined || bDrop === undefined) return { pending: true };
  if (!bPick) return { none: true };
  return { car: pt(car), held: held, bPick: pt(bPick), bDrop: bDrop ? pt(bDrop) : null };
}

/* The drive seconds between every two of `pts`, the router's table, or null
 * for any answer that is not a square of seconds. Cached as the relay's. */
function roadTable(pts, done) {
  var target = NBX.route + '/table/v1/driving/' + pts.map(function (p) {
    return p.lon.toFixed(6) + ',' + p.lat.toFixed(6);
  }).join(';') + '?annotations=duration';
  if (nbxCache.has(target)) return done(nbxCache.get(target));
  nbxAsk(target, function (err, body) {
    var rows = !err && body && body.code === 'Ok' && Array.isArray(body.durations)
      ? body.durations : null;
    var out = rows && rows.length === pts.length && rows.every(function (r) {
      return Array.isArray(r) && r.length === pts.length && r.every(function (x) {
        return x === null || (typeof x === 'number' && isFinite(x) && x >= 0);
      });
    }) ? rows : null;
    if (out) nbxRemember(target, out);
    done(out, !!err);
  });
}

/* The legal order of `stops` (indices into the table, the car at 0) with the
 * least time, or null where every order meets a cell the router could not
 * reach. A stop's `after` is the index of the stop it must follow (its own
 * pickup); `notLast` a stop that may not end the run. */
function quickestOrder(secs, stops) {
  var best = null;
  var walk = function (at, left, seq, t) {
    if (best && t >= best.t) return;
    if (!left.length) {
      if (seq.length && seq[seq.length - 1].notLast) return;
      best = { t: t, seq: seq };
      return;
    }
    left.forEach(function (s, k) {
      if (s.after !== undefined && seq.every(function (q) { return q.ix !== s.after; })) return;
      var leg = secs[at][s.ix];
      if (leg === null) return;
      walk(s.ix, left.slice(0, k).concat(left.slice(k + 1)), seq.concat([s]), t + leg);
    });
  };
  walk(0, stops, [], 0);
  return best ? best.seq : null;
}

function addedWork(inp, done) {
  var down = false;
  var pts = [inp.car];
  var stops = [];
  var put = function (at, label, after) {
    pts.push(at);
    var s = { ix: pts.length - 1, label: label };
    if (after !== undefined) s.after = after;
    stops.push(s);
    return s.ix;
  };
  inp.held.forEach(function (h, k) {
    var p = h.pick ? put(h.pick, 'P' + (k + 1)) : undefined;
    put(h.drop, 'D' + (k + 1), p);
  });
  var without = stops.slice();
  var np = put(inp.bPick, 'PN');
  if (inp.bDrop) put(inp.bDrop, 'DN', np);
  else stops[stops.length - 1].notLast = true;
  if (pts.length > ADDED_TABLE_MAX) return done(null, false);
  roadTable(pts, function (secs, failed) {
    if (failed) down = true;
    if (!secs) return done(null, down);
    var w = quickestOrder(secs, stops), wo = quickestOrder(secs, without);
    if (!w || !wo) return done(null, down);
    var got = [], left = 2;
    [w, wo].forEach(function (seq, i) {
      roadLegs([inp.car].concat(seq.map(function (s) { return pts[s.ix]; })), function (r, f) {
        if (f) down = true;
        got[i] = r;
        if (--left) return;
        if (!got[0] || !got[1]) return done(null, down);
        var mi = (sumOf(got[0].metres) - sumOf(got[1].metres)) / 1609.344;
        if (mi < -ONTIME_NEG_MI) return done(null, down);
        var sec = got[0].seconds && got[1].seconds
          ? sumOf(got[0].seconds) - sumOf(got[1].seconds) : null;
        done({ addMi: Math.round(Math.max(0, mi) * 10) / 10,
               addSec: sec === null ? null : Math.round(Math.max(0, sec)),
               incl: inp.bDrop ? 'drop' : 'pickup',
               order: w.map(function (s) { return s.label; }) }, down);
      });
    });
  });
}

/* The added miles and minutes for this offer now, null for none, undefined
 * while asked. Kept beside the on-time hint's answers (onTimes), so a NucBox
 * that comes back asks them again (nbxReaskOffer). */
function addedHint(offer, now) {
  if (!NBX.route || !NBX.search || LITE) return null;
  var inp = addedInputs(offer, now);
  if (inp.none) return null;
  if (inp.pending) return undefined;
  var key = offer.id + '\nadded\n' + JSON.stringify(inp);
  var on = onTimes[key];
  if (on) return on.hint;
  on = { hint: undefined, waiters: [] };
  onTimeKeep(onTimes, key, on);
  addedWork(inp, function (hint, down) {
    on.hint = hint;
    on.down = !!down;
  });
  return on.hint;
}

// An offer pin answered: whoever waited on the pins asks again.
function onTimeAgain(offer) {
  var pw = onTimes[offer.id + '\npending'];
  if (!pw || !pw.waiters.length) return;
  var w = pw.waiters;
  pw.waiters = [];
  w.forEach(function (f) {
    var h = onTimeHint(offer, Date.now(), f);
    if (h !== undefined) f(h);
  });
}

/* The pairing, written down at the moment it is made.
 *
 * The stack line is the newest and least-proven thing on this rig, and until
 * this it left no trace: a shift driven to test it came back with the offers
 * and the marks, and nothing at all about what the panel had ADVISED. "When it
 * said take both, was it right?" was unanswerable from the file the shift
 * produced, which makes the shift a test of nothing.
 *
 * What is recorded is what a person would need to grade one decision without
 * having been there: both ends, both payouts, the range the panel drew, the
 * colour it drew it in, and the geography verdict — including the ones where
 * the geography said nothing, because "how often can it say anything" is the
 * question this feature lives or dies by.
 *
 * `held.dropoff` and `held.dropoffScanned` together are the other half of it:
 * whether the destination came off the card or off a scan of the screen after
 * the accept, which is the difference the ⌖ Dropoff button exists to make.
 *
 * Best-effort. A journal that cannot be written must never stop the panel from
 * answering — the advice is the product, this is the notebook.
 *
 * ONE ROW PER PAIRING: the same card against the same order(s) in the car is
 * one decision, however often it comes back. The scanner keeps a card's id
 * when the driver pages away from it and back (rpi/journal.py, RECENT_CARDS),
 * and its return is a new card on the slot here (not `sameCard`), so it was
 * written again. Measured at f80d0c2: an order held, card A, card B, A paged
 * back to — pair rows A, B, A, and the offers page listed three pairings for
 * two. Kept in memory for the last PAIRED_MAX pairings, as process memory
 * like the slot: a restart may write one twice.
 */
var PAIRED_MAX = 32;
var paired = [];

function recordPairing(offer, now, reading) {
  var held = holding(now);
  if (!held || !offer || typeof offer.id !== 'string') return;
  // The car as it stood when the card arrived, taken NOW and handed to
  // writePairing, so that only the on-time hint can arrive late. The row
  // used to read the car again when it was finally written, up to
  // ONTIME_WAIT_MS later, and a ✓ Took on this same card inside that wait
  // had put the card in the car by then: with carrying two on it was a
  // second order, and an Uber add-on joined the trip, which made
  // carryingTwo true with the flag off. Reproduced through this server
  // with the router slow: the pair row said heldCount 2 and stack.over 2,
  // heldAlso held the offer itself, and the range counted the offer's money
  // and minutes twice. The journal is append-only, and the rows it spoils
  // are exactly the taken pairs the offers page grades. The panel never
  // had this fault (heldOwnCard); the row had no such check. The offer's own
  // id is struck out as well, as sameStoreOf always has, in case a card
  // ever arrives already in the car.
  var notOffer = function (h) { return h && h.id !== offer.id; };
  var car = {
    orders: pairedWith(now, held).filter(notOffer),
    all: heldOrders(now).filter(notOffer),
    two: carryingTwo(now)
  };
  car.same = sameStoreOf(car.orders, offer);
  var pairKey = car.orders.map(holdIdOf).join(' ') + '\n' + offer.id;
  if (paired.indexOf(pairKey) !== -1) return;
  paired = paired.concat([pairKey]).slice(-PAIRED_MAX);
  // With the on-time hint still being asked of the NucBox (onTimeHint), the
  // row waits for it, ONTIME_WAIT_MS at most, and is written as it stood at
  // `now` (`car`, above). With no router set it is written here and now, as
  // it always was.
  var wrote = false;
  var go = function (hint) {
    if (wrote) return;
    wrote = true;
    writePairing(offer, now, reading, held, hint || null, car);
  };
  var hint = onTimeHint(offer, now, go);
  if (hint !== undefined) return go(hint);
  setTimeout(function () { go(null); }, ONTIME_WAIT_MS);
}

// 'uber' or 'doordash' as a card's app, else null: the offer line's `app`
// and a hold's, which a scanner older than either leaves out.
function appOrNull(a) {
  return a === 'uber' || a === 'doordash' ? a : null;
}

// `car` is recordPairing's snapshot of the car at `now`: the orders the offer
// is weighed against, every order in it, whether carrying two was in force,
// and the store it shares. Never read here again (recordPairing says why).
function writePairing(offer, now, reading, held, hint, car) {
  // The driver's money, off the READING — not off the offer line.
  //
  // The offer line is what scan_pi.emit_offer() prints, and it has never
  // carried target, band or costPerMile: they are the driver's settings, not
  // properties of a card, and they ride the reading beside it. Taking them
  // from `offer` handed Advice.stack three undefineds, which default to zero —
  // a target of $0/hr that every rate on earth clears.
  //
  // So every pair row ever written said the panel had advised TAKE IT. The
  // range and the geography in the row were right; the one field the row
  // exists for was a constant. Measured on a real pair — $12.45 over 30 min in
  // the car, a $3.00 over 40 min card offered against it, target 25: the panel
  // showed 'no' and the row recorded 'go'.
  //
  // That is worse than not recording it. The comment above says this file is
  // here to answer "when it said take both, was it right?", and a notebook in
  // which it always said take both cannot be graded — it can only mislead
  // whoever grades it.
  //
  // `withStack` two functions up has always read them off the reading. This is
  // the same three values from the same place.
  var money = reading || {};
  // Against what the pair line weighed it against (pairedWith): every order
  // in the car while carrying two is on. The offer line carries its own
  // screen, so an add-on is typed here without addOnAsCarded.
  var s = Advice.stackMany(car.orders, timedLikeTheHeldJob(offer),
                           { target: money.target, band: money.band,
                             costPerMile: money.costPerMile }, now);
  // ...and if there is no reading to take them from, the honest row says the
  // panel's verdict is unknown rather than inventing one. `stack: null`
  // already means "it said nothing", which is a different claim, so this is
  // said in its own field.
  var judged = typeof money.target === 'number';
  var all = car.all;
  var row = {
    v: 1, kind: 'pair', at: now, id: offer.id,
    // The order already in the car.
    held: {
      pay: numOrNull(held.pay), minutes: numOrNull(held.minutes),
      dropoff: held.dropoff || null,
      scanned: !!held.dropoffScanned,
      heldMs: Math.max(0, now - held.acceptedAt),
      // Which app each card was (appOrNull): the hold's, kept off its offer
      // line at the Took, and the offer line's own. A pair of two apps' orders
      // and a pair of one app's are not the same question (attribution files
      // a read by app first), and the row could not say which it had been.
      app: appOrNull(held.app)
    },
    // ...and the one being judged against it.
    offer: {
      pay: numOrNull(offer.pay), minutes: numOrNull(offer.minutes),
      dropoff: offer.dropoff || null, pickup: offer.pickup || null,
      app: appOrNull(offer.app)
    },
    // What the pair line showed: the range, the span, the geography. Null
    // when it said nothing, which is a measurement in its own right and must
    // not be dropped as "no data".
    //
    // `state` inside it is the pair's arithmetic against the target, and it
    // is NOT what the panel said. It was drawn as the pair line's colour until
    // the colour came off, because it painted "take both" green under a PASS
    // headline 45 times in the real week, off money the held job had already
    // earned. It is still written, so a row keeps its shape and the offers
    // page's buckets keep working over every row on disk; `said` below is the
    // verdict the driver was shown.
    stack: s ? { pay: s.pay, worst: s.worst, best: s.best,
                 minMinutes: s.minMinutes, maxMinutes: s.maxMinutes,
                 leftMinutes: s.leftMinutes,
                 // Whether that money is the pair or a ceiling on it. Without
                 // it a capped CLOSE CALL and a genuine one are the same row
                 // in the record, and they are not the same call.
                 uncosted: !!s.uncosted,
                 // Three-valued, and `!!` flattened it to two. `null` is the
                 // claim WITHHELD — the offer card printed no distance, so
                 // the pair's rate is a ceiling and cannot be held against
                 // the job in the car — and `false` is the claim made and
                 // answered no. Coerced together, the record could not tell
                 // the offers page which it was, and the page printed the no.
                 state: s.state,
                 sure: s.sure === null ? null : !!s.sure,
                 ends: s.ends || null } : null,
    // False when this row was written with no reading to take the driver's
    // target from, so the state above is not the pair's arithmetic against
    // the target in force. Absent from rows written before this existed,
    // which is the same unknown.
    judged: judged,
    // The one verdict on the glass when this card arrived: its headline, off
    // the offer line, which carries its own card's state. Not off `reading`,
    // which is whatever reading came last and names no card; the offer line
    // does. Null from a scanner that does not send the state with the offer.
    said: typeof offer.state === 'string' ? offer.state : null,
    // ...and the stamp that tells this row from the ones before it. The
    // journal is append-only, and every pair row written while the colour was
    // drawn has `stack.state` as a verdict the driver saw; every row from here
    // on has it as one they did not. Absent means the colour was on the panel.
    stackShown: false
  };
  // ...and with carrying two on, every order in the car: `held` stays the
  // first-taken and `heldAlso` the others in the same shape. `heldCount` is
  // how many there were.
  //
  // `stack.over`, with two or more, is how many orders the range was
  // measured over — all of them, since Stage 6 (Advice.stackMany). A row
  // with heldCount 2 and no `over` was written before that, when the range
  // was the card against the first order alone ("vs ① only" on the panel);
  // the journal is append-only, so the two kinds of row are told apart by
  // this and nothing else. Absent with one order, whose row is unchanged.
  if (car.two) {
    row.heldAlso = all.slice(1).map(function (o) {
      return { pay: numOrNull(o.pay), minutes: numOrNull(o.minutes),
               dropoff: o.dropoff || null, scanned: !!o.dropoffScanned,
               heldMs: Math.max(0, now - o.acceptedAt), app: appOrNull(o.app) };
    });
    row.heldCount = all.length;
    if (row.stack && all.length > 1) row.stack.over = all.length;
  }
  // ...and the order in the car whose store this offer's pickup is, by its
  // holdId (sameStoreOf, the rule the pair line says it by): ids only, the
  // store's name and door are on the rows they came from. Absent when none
  // is, or when nothing could tell, so a row written before it reads the
  // same as one with no shared store — which is what the glass said then.
  var same = car.same;
  if (same) row.sameStore = same.holdId;
  // ...and the on-time hint the card showed beside the pair line: 'both',
  // 'late1' (the order in the car), 'late2' (this offer) or null for none,
  // with the whole minutes late, or the road miles out of the way it fell
  // back to. Numbers only: no point, no stop, no time of day.
  row.onTime = hint ? hint.onTime : null;
  if (hint && typeof hint.lateMin === 'number') row.lateMin = hint.lateMin;
  if (hint && typeof hint.offWayMi === 'number') row.offWayMi = hint.offWayMi;
  appendLines(JSON.stringify(row) + '\n', function (err) {
    if (err) console.error('journal: could not record a pairing: ' + err.message);
  });
}

/* The Trip Planner's stops come off the order in the car at the moment the
 * driving screen forgets them — live.html's forgetDest — so a panel reloaded
 * mid-delivery shows what the live one showed, and not stops it had already
 * dropped.
 *
 * NO LONGER at a different offer on the record (30 Oct, below): the
 * planner now goes at a Took of another trip and with the trip, and this is
 * what plannerTook asks. What follows is the history. It was ONE moment
 * then: a different offer on the record. A ⌖ press was the other
 * until the owner asked, on 24 Oct, for the press to merge ("Would there be
 * a way to have the scan button also merge?"): /api/dropoff no longer calls
 * this, its planner read merges into the kept stops with its own fields
 * winning (Assemble.mergePlanner's `pressed`), and the panel keeps the held
 * stops through the press. What follows is why it was written, and holds
 * for the moment it still has.
 *
 * They were kept until the order went or another planner replaced them, which
 * is longer than the panel keeps them, and the difference was on the glass: a
 * two-dropoff planner, then ⌖ over the navigation screen, which read the
 * order's end — and a reload brought back "2 dropoffs: end not guessed" beside
 * a green button reading that very end (reproduced through this server). The
 * panel forgets them at a press, when the order goes, and when a different
 * offer goes on the record; the order going takes them with it here, and this
 * is the other two. The read destination beside them is the order's end and
 * goes on being used by the stack line whatever the panel shows, so it is not
 * dropped here: only the answer to the press is. */
function forgetPlanner(now) {
  Assemble.forgetPlanner(holding(now));
}

/* ...and since 30 Oct, NOT at a different offer on the record (the owner:
 * "after getting 3 correct drop off locations the rig dropped it on the map
 * after some time"). Replayed over the 26, 28 and 29 Oct journals, an offer
 * card took the planner off the order mid-trip on 15 of the 21 trips that
 * had one (26 Oct 8 of 8), and no later planner read on the same trip put it
 * back. The order's filed end (fields.dropoff) survived, so the END pin did
 * not go; what went was every reader of the stops: a reload or restart of
 * the panel (no D1/D2, no planner pickups — /api/status sent `planner:
 * null`), the next planner page (merged from nothing, so a page showing one
 * door replaced the panel's whole list and MV.heldDrops, which needs two,
 * drew none), the completion screen's customer names (screenPick) and the
 * held pickups asked off the planner (pickupAsks). The planner now goes:
 *   - at a ✓ Took that starts a different trip (placeTook, plannerTook): not
 *     an add-on joined to the trip, and not on the planner's stops by its
 *     store, its end's street or its customer (onPlanner);
 *   - with the trip: when the order keeping it leaves the car and the order
 *     that is now first is not on the same trip, it goes with it; when that
 *     order IS on the trip (an add-on of it, or on its stops), the planner
 *     moves onto it (setHeld, plannerStays) — it went with the first order
 *     before, which was the other way the map lost the trip's doors after
 *     the first delivery (28 Oct 20:34, 29 Oct 17:29 and 19:20).
 * The panel's own copy (live.html heldPlan) follows: `plannerHeld` on the
 * order the server sends says the planner is still kept on it. */

/* Whether order `h` is one of the Trip Planner `stops`: its end's street is
 * one dropoff stop's (planAtOf), its filed customer is a dropoff stop's name
 * (Assemble.sameCustomer, the planner's own name rule), or its card's store
 * is a pickup stop's (Assemble.sameStore). Positive evidence only: a stop
 * with no name and no street matches nothing. */
function onPlanner(h, stops) {
  if (!h || !Array.isArray(stops) || !stops.length) return false;
  if (planAtOf(stops, h) !== null) return true;
  var cust = h.fields && h.fields.customer && h.fields.customer.value;
  var store = typeof h.pickup === 'string' ? h.pickup : '';
  return stops.some(function (s) {
    if (!s || !s.name) return false;
    if (s.kind === 'dropoff') return !!cust && Assemble.sameCustomer(cust, s.name);
    if (s.kind !== 'pickup' || !store) return false;
    var name = MV.plannerName(s.name);
    return Assemble.sameStore(store, name) || Assemble.sameStore(Assemble.storeOf(store), name);
  });
}

// Whether `n`, staying in the car, is on the trip of `o`, leaving it with the
// planner: one trip by its add-ons (tripOf), or one of its stops (onPlanner).
function plannerStays(n, o) {
  return !!n && !!o && !!o.planner
    && (tripOf(n) === tripOf(o) || onPlanner(n, o.planner.stops));
}

/* At a ✓ Took (placeTook): the planner the first order kept goes when the new
 * order is a different trip. `holder` is the order that kept it before the
 * Took, `took` the new order, both as placed. */
function plannerTook(holder, took) {
  if (!holder || !holder.planner || holder === took || holder.id === took.id) return;
  if (scanner.held.indexOf(holder) === -1 || scanner.held.indexOf(took) === -1) return;
  if (took.addOn && took.of) return;
  if (onPlanner(took, holder.planner.stops)) return;
  Assemble.forgetPlanner(holder);
  saveHold(holder);
}

/* The Trip Planner, written down: collection only. Nothing reads these rows
 * back — the fold skips a kind it has no use for ("something newer than this
 * reader") and resume() in rpi/journal.py skips every kind — so they change no
 * figure on any page. What they are for is the question no file on this rig can
 * answer yet: how a stacked trip actually ran, stop by stop, against the times
 * the app said to expect.
 *
 * `id` and `seq` because syncKey drops a kind row without them, and the copy at
 * home would then hold none. Stamped from the clock like a sighting, with the
 * same caveat, which cannot bite here: two planners in one millisecond would
 * need two ⌖ presses answered in it.
 *
 * ONE ROW FOR ONE PLANNER. A driver checking an answer presses again, and the
 * screen has not changed: the same stops read twice inside PLANNER_SAME_MS are
 * one row, not a row per press. Kept on the stops exactly as read, so a stop
 * finished, an order added or a name read differently is a new row — a second
 * reading that disagrees is evidence, and only a repeat is noise. Timed from
 * the row last written, so a planner unchanged for longer than that is written
 * again: "still these stops at this time" is a fact the first row did not
 * hold. Process memory, so a restart may write one planner twice; that is a
 * duplicate a reader can see, where a lost row is not.
 *
 * Settable for the reason SCREENING_MS is: a check that has to wait out five
 * minutes of real clock to prove the window ends is a check nobody runs.
 *
 * ONLY WHEN THE SCANNER SAYS `keep`. These rows hold customers' names and
 * front doors, and `"keepPlaces": false` is documented as keeping addresses
 * out of the journal; this server does not read the scanner's settings, so the
 * scanner says it on the line. It was written regardless at first, which made
 * the setting a claim this file did not honour for the most personal rows it
 * writes. The ⌖ mark rows and the pairing rows beside it still carry a read
 * destination whatever the setting says — that is older than this, and named
 * as open in README.md rather than fixed in passing. */
var PLANNER_SAME_MS = Number(process.env.PLANNER_SAME_MS);
if (!isFinite(PLANNER_SAME_MS) || PLANNER_SAME_MS < 0) PLANNER_SAME_MS = 5 * 60000;
var plannerWritten = null;

function recordPlanner(planner, now) {
  // Whether a row is due is Assemble.plannerRowDue's rule; the row is this.
  var due = Assemble.plannerRowDue(plannerWritten, planner.stops, now, PLANNER_SAME_MS);
  if (!due) return;
  plannerWritten = due;
  appendLines(JSON.stringify({
    v: 1, kind: 'planner', id: 'planner-' + now, seq: 1, at: now,
    stops: planner.stops,
    // Always true from this scanner, which reads a planner only under a press;
    // written so the row says on its face what it answered, as a mark does.
    asked: planner.asked === true
  }) + '\n', function (err) {
    // Said out loud, like every other write on this path: a tally that stopped
    // being written would be read later as a rig that never saw a planner.
    if (err) console.error('journal: could not record a trip planner: ' + err.message);
  });
}

function broadcast(read) {
  withStack(read, Date.now());
  var payload = 'data: ' + JSON.stringify(read) + '\n\n';
  listeners = listeners.filter(function (res) {
    try {
      res.write(payload);
      return true;
    } catch (e) {
      return false;
    }
  });
}

// A throw nobody caught costs one request, not the shift.
//
// Node's advice is to let the process die here, and for a server behind a
// supervisor with load balanced away from it that is right. This is not that.
// This is a single box velcroed into a car with no supervisor above it, and the
// thing it is doing at the moment it dies is the reason the driver is looking
// at it. Coming back up wrong is better than not coming back.
//
// It also cannot be replaced by wrapping the handlers, and that is the point:
// most of this server's work happens in fs callbacks, and by the time one of
// those runs the request's stack — and any try/catch on it — is long gone. One
// journal row stamped 1e20 took the whole server down from inside readFile,
// with the request-level try/catch two frames too far away to see it.
//
// Deliberately not a recovery mechanism. It logs loudly and carries on so the
// fault is findable, rather than swallowing it into a shrug.
process.on('uncaughtException', function (err) {
  console.error('uncaught: ' + ((err && err.stack) || err));
  console.error('  the request that caused it is lost; the server is still up.');
});
process.on('unhandledRejection', function (reason) {
  console.error('unhandled rejection: ' + ((reason && reason.stack) || reason));
});

var shuttingDown = false;
['SIGTERM', 'SIGINT'].forEach(function (sig) {
  process.on(sig, function () {
    shuttingDown = true;
    if (scanner.proc) scanner.proc.kill('SIGTERM');
    // ...and the run marked as one that stopped when it was told to
    // (runStateStopped): the next start can then tell a shutdown from a
    // power cut. Synchronous, before the exit, or it is never written.
    runStateStopped();
    process.exit(0);
  });
});

/* ---------- did the last run end with a shutdown? (the 7 Nov 2026 shift) -----
 *
 * That night the rig rebooted uncleanly: `last -x` shows a boot with no
 * shutdown before it, this server's "Uber Scan serving" came at 04:09Z right
 * after an order taken at 23:02 EST, and no software crash message was
 * anywhere — the Pi lost its power in the car, or browned out. Nothing the
 * rig itself prints said so; it took `last -x` by hand to see it.
 *
 * So the server keeps run-state.json beside the journal: at start it writes
 * {v, boot, startedAt, clean: false} — `boot` the kernel's own boot id
 * (/proc/sys/kernel/random/boot_id, new on every boot, null where there is
 * none) — and on SIGTERM or SIGINT, which systemd sends on a shutdown or a
 * stop, {v, boot, stoppedAt, clean: true}. A start that finds `clean: false`
 * left behind knows the last run never got that signal, and says which:
 *   - another boot: "previous boot ended without a shutdown (power?)" — the
 *     Pi went down under a running server, which is a power loss, a brownout,
 *     or a hard reset, and nothing else;
 *   - this boot: the server's own previous run was killed or crashed;
 *   - no boot id to compare: the run ended without a clean stop, cause unknown.
 * Said once, in the log the driver pastes back; nothing reads it but a
 * person, and nothing on the panel moves. The scanner's own `up` rows say
 * the same from its side (a start with no stop before it); this says it for
 * the whole Pi, in words, at the top of the log. No first-run message: with
 * no file there is nothing to compare. Kept to two times and an id: no
 * place, nothing about an order. */
function runStatePath() {
  return path.join(path.dirname(JOURNAL_PATH), 'run-state.json');
}

// The kernel's boot id, or null on a machine that has none (not Linux).
function bootId() {
  try {
    return fs.readFileSync(process.env.BOOT_ID_FILE || '/proc/sys/kernel/random/boot_id',
                           'utf8').trim() || null;
  } catch (e) {
    return null;
  }
}

function writeRunState(state) {
  var tmp = partName(runStatePath());
  try {
    fs.writeFileSync(tmp, JSON.stringify(state));
    fs.renameSync(tmp, runStatePath());
  } catch (e) {
    console.error('run state: ' + e.message);
    try { fs.unlinkSync(tmp); } catch (e2) { /* never written */ }
  }
}

/* What the last run's end was, as a sentence for the start's log, or null
 * when there is nothing to say (a clean stop, or no file); this run is then
 * marked as started and not yet stopped. */
function runStateStarted(now) {
  var prev = null;
  try {
    prev = JSON.parse(fs.readFileSync(runStatePath(), 'utf8'));
  } catch (e) {
    if (e.code !== 'ENOENT') console.error('run state: ' + runStatePath() + ': ' + e.message);
  }
  var boot = bootId();
  var said = null;
  if (prev && typeof prev === 'object' && prev.clean === false) {
    var since = typeof prev.startedAt === 'number'
      ? ' (it was started ' + new Date(prev.startedAt).toISOString() + ')' : '';
    if (typeof prev.boot === 'string' && boot && prev.boot !== boot) {
      said = 'previous boot ended without a shutdown (power?): the server was running'
        + since + ' and was never told to stop';
    } else if (typeof prev.boot === 'string' && boot) {
      said = 'the server\'s previous run, this boot, ended without a clean stop (killed or crashed)'
        + since;
    } else {
      said = 'the server\'s previous run ended without a clean stop' + since;
    }
  }
  writeRunState({ v: 1, boot: boot, startedAt: now, clean: false });
  return said;
}

function runStateStopped() {
  writeRunState({ v: 1, boot: bootId(), stoppedAt: Date.now(), clean: true });
}

// Where the scanner keeps its offers. Overridable for the same reason the
// scanner's --journal is: the two have to name the same file, and a mismatch is
// silent — the page just says "no offers recorded yet" while the scanner
// happily writes somewhere else.
var JOURNAL_PATH = process.env.JOURNAL || path.join(ROOT, 'rpi', 'journal.jsonl');

/* Where the scanner leaves the live view.
 *
 * It belongs in RAM, not on the card. The view refreshes about fourteen times a
 * second while someone is watching, at ~50kB a frame — roughly 2.5GB an hour
 * written to the SD card, against 5.7MB a *week* for the journal (measured in
 * rpi/journal.py's WEEK_BYTES). Every byte of it is stale two frames later and
 * none of it needs to survive a reboot, so writing it to the one part of this
 * system that wears out was
 * paying a real cost for nothing. pipeline.py already stages its OCR images in
 * /dev/shm for exactly this reason; the live frame simply never got the same
 * treatment.
 *
 * Resolved per request rather than once, and by mtime rather than existence,
 * because the two sides pick their path independently — this file is JavaScript
 * and the scanner is Python, and nothing detects a mismatch: the page would
 * simply say "no camera view yet" while the scanner wrote happily somewhere
 * else. Taking whichever candidate is freshest means the view keeps working
 * whichever the scanner chose, including on a rig running an old scanner
 * against a new server. Two stats per request, at fourteen requests a second,
 * against reading a 50kB JPEG — not worth caching.
 */
var FRAME_CANDIDATES = [
  process.env.FRAME,
  '/dev/shm/uberscan-live.jpg',
  path.join(ROOT, 'rpi', 'live-frame.jpg')
].filter(Boolean);

// How often to look for a newer frame, and how many viewers may stream at once.
// The poll is a stat() on a file in RAM — microseconds — and the cap is a
// backstop against a page left open in twenty tabs rather than an expected
// limit: a car has one screen and maybe a phone.
var MJPEG_POLL = 12;
var MAX_MJPEG = 6;
var MJPEG_BOUNDARY = 'uberscanframe';
var mjpegClients = 0;

function framePath() {
  if (process.env.FRAME) return process.env.FRAME;
  var best = null;
  var newest = -1;
  FRAME_CANDIDATES.forEach(function (candidate) {
    try {
      var stat = fs.statSync(candidate);
      if (stat.mtimeMs > newest) { newest = stat.mtimeMs; best = candidate; }
    } catch (e) { /* not there; try the next */ }
  });
  return best || FRAME_CANDIDATES[FRAME_CANDIDATES.length - 1];
}

// Columns worth putting in a spreadsheet, in the order a person reads them.
// Not every field in the row: `content` is an internal fingerprint and `v`,
// `seq` and `id` only matter to whatever is collapsing the rows, which has
// already happened by the time anything gets here.
var CSV_COLUMNS = ['at',
                   // Which app's card: uber, doordash, or empty where the
                   // read could not tell (rowApp). Beside the time, because
                   // the two apps' offers are not one population and a sheet
                   // that cannot split them averages one into the other.
                   'app',
                   'pay', 'minutes', 'billedMinutes', 'miles',
                   // How much of `minutes` and `miles` was the drive to the
                   // pickup rather than the job. Empty on a card that stated
                   // one total and never split it, which is most deliveries.
                   // Subtract them and what is left is the job itself, which is
                   // the only form of these figures that says anything about
                   // the distance between two places.
                   'toPickupMinutes', 'toPickupMiles', 'items',
                   'perHour', 'grossPerHour', 'perMile', 'cost', 'state',
                   'target', 'band', 'costPerMile', 'legs', 'mergedFrom', 'hasTotal', 'shop',
                   'milesCorrected', 'milesUncertain', 'whole', 'settled',
                   // `suspect` says not to trust a row; `doubt` says which
                   // figure to go and look at. A spreadsheet full of rows
                   // flagged 1 with nothing saying why is a column people learn
                   // to ignore.
                   // `hidden` only ever appears with ?hidden=1, and without it
                   // that export is a spreadsheet with the driver's own test
                   // card silently mixed into it and no way to tell which row
                   // it is — which is the entire reason they hid it.
                   // ...and for the one doubt that names a leg rather than a
                   // figure, how far that leg was. "leg" on its own cannot tell
                   // a missing walk to the door from a missing trip, which is
                   // the difference between a reading that was nearly right and
                   // one out by a factor of eight. Empty on every other row.
                   'suspect', 'doubt', 'untimedMiles', 'accepted', 'hidden',
                   // Which end is which. `places` below is what the card
                   // printed; these say which of them is the shop and which is
                   // somebody's front door, so an export can be replayed
                   // through Advice.sameArea to see what the rig would have
                   // said about stacking any two of these offers.
                   'pickup', 'dropoff',
                   // Where it went, joined with a semicolon so one cell holds
                   // both ends of a ride without breaking the comma-separated
                   // file it sits in.
                   'places', 'deliverBy', 'fromDeadline', 'ms',
                   // Every OTHER frame's reading of the same card, joined with
                   // a pipe. The row's `text` is the one that won; a card is
                   // read four to eight times and where those readings DIFFER
                   // is the only record of what this camera does to a real
                   // screen at night. Pipes because the separator here is a
                   // comma and a mangled card is full of them.
                   'scans',
                   // At the end, deliberately — toCsv appends `when` after
                   // it, so this is the second-to-last column and the
                   // human-readable timestamp keeps the edge it has always had.
                   //
                   // The only column that is not a figure: it is what the
                   // reader read, kept so a question about the parser can be
                   // answered against this driver's own cards instead of
                   // against rendered replicas. A spreadsheet puts it out to
                   // the right where it is out of the way until it is wanted,
                   // and every column before it keeps its position.
                   'text'];

function numOrNull(v) {
  return (typeof v === 'number' && isFinite(v)) ? v : null;
}

// Smaller than this either way and it is a mis-tap, not a box: at 5% of a
// 2328px frame the card would be 116px tall against a 380px floor, so there is
// nothing readable inside it. Kept in step with rpi/cropbox.py, which checks
// the same thing again on the way in — this side is here so a bad drag comes
// back as a 400 rather than sitting in a file the scanner then ignores.
var MIN_CROP_SIDE = 0.05;

function fractionOrNull(v) {
  if (typeof v !== 'number' || !isFinite(v)) return null;
  return Math.min(1, Math.max(0, v));
}

// The card box drawn INSIDE the screen box, as [x, y, w, h] fractions of the
// screen box — null when none was drawn — or a string saying what was wrong.
// The same rule as rpi/cropbox.py's parse_card, which checks it again on the
// way in: offers are read in this box, and a ⌖ press reads the whole screen
// box, because a trip planner's addresses sit outside where the cards land.
function cropCard(body) {
  if (body.card === undefined || body.card === null) return null;
  if (!Array.isArray(body.card) || body.card.length !== 4) {
    return 'a card box needs x, y, w, h';
  }
  var c = body.card.map(fractionOrNull);
  if (c.indexOf(null) !== -1) return 'card box corners must be numbers';
  c[2] = Math.min(c[2], 1 - c[0]);
  c[3] = Math.min(c[3], 1 - c[1]);
  if (c[2] < MIN_CROP_SIDE || c[3] < MIN_CROP_SIDE) {
    return 'that card box is too small to read anything from — drag a bigger one';
  }
  return c;
}

// A crop request as four corners in fractions of the frame, ordered top-left,
// top-right, bottom-right, bottom-left — or a string saying what was wrong
// with it. Takes a dragged rectangle (`box`) or four corners (`quad`), for a
// box that has to be skewed onto an off-axis screen.
function cropQuad(body) {
  var points;
  if (Array.isArray(body.quad)) {
    if (body.quad.length !== 4) return 'a quad needs four corners';
    points = [];
    for (var i = 0; i < 4; i++) {
      var p = body.quad[i];
      if (!Array.isArray(p) || p.length !== 2) return 'each corner is an [x, y] pair';
      var x = fractionOrNull(p[0]), y = fractionOrNull(p[1]);
      if (x === null || y === null) return 'corners must be numbers';
      points.push([x, y]);
    }
  } else if (Array.isArray(body.box)) {
    if (body.box.length !== 4) return 'a box needs x, y, w, h';
    var b = body.box.map(fractionOrNull);
    if (b.indexOf(null) !== -1) return 'corners must be numbers';
    points = [[b[0], b[1]], [Math.min(1, b[0] + b[2]), b[1]],
              [Math.min(1, b[0] + b[2]), Math.min(1, b[1] + b[3])],
              [b[0], Math.min(1, b[1] + b[3])]];
  } else {
    return 'expected a box or a quad';
  }

  var xs = points.map(function (p) { return p[0]; });
  var ys = points.map(function (p) { return p[1]; });
  if (Math.max.apply(null, xs) - Math.min.apply(null, xs) < MIN_CROP_SIDE ||
      Math.max.apply(null, ys) - Math.min.apply(null, ys) < MIN_CROP_SIDE) {
    return 'that box is too small to read anything from — drag a bigger one';
  }
  // Ordered here rather than trusted: the same drag started from the bottom
  // right is the same box, and the scanner warps whatever order it is given.
  var by = function (score, pick) {
    return points.reduce(function (best, p) {
      return pick(score(p), score(best)) ? p : best;
    });
  };
  var sum = function (p) { return p[0] + p[1]; };
  var diff = function (p) { return p[1] - p[0]; };
  var lower = function (a, b) { return a < b; };
  var higher = function (a, b) { return a > b; };
  return [by(sum, lower), by(diff, lower), by(sum, higher), by(diff, higher)];
}

// Small on purpose. Nothing this server accepts is bigger than a couple of
// numbers, so a body that keeps arriving is not a large request, it is a client
// that should be hung up on.
var MAX_BODY = 4096;

// ...except a journal upload, which is a batch of rows rather than a couple of
// numbers. A week of driving is about 400KB; this is the ceiling that stops a
// mistake filling the disk, not a target.
var MAX_SYNC_BODY = 8 * 1024 * 1024;

// Unset by default: the rig this was written for keeps the whole machine behind
// a VPN, so the upload has no secret to carry. Set it and the ingest endpoint
// starts requiring an X-Sync-Token header that matches.
var SYNC_TOKEN = process.env.SYNC_TOKEN || '';

// Decoded by Node's own StringDecoder rather than chunk by chunk. `text +=
// chunk` on a Buffer stringifies each TCP segment on its own, so a two-byte
// character split across two segments — an 'é' in a place name, sent over car
// wifi in more than one packet — arrived as two replacement characters and
// was stored that way for good, because the row's identity is its id and the
// browser's next re-send of the correct bytes was refused as a duplicate.
//
// Over the cap, the buffer is dropped and the rest of the body is read and
// thrown away rather than the socket being destroyed. Destroying it is what this
// did, and it meant the refusal could not be read: Node resets the connection
// when a response ends with the request still arriving, so the 400 explaining
// what was wrong never reached the sender. sync.py cannot tell a reset from
// being out of range — a car is offline most of the time, so out of range exits
// 0 and says "will try again next time" — and a rig whose uploads had grown too
// big would have reported success and backed up nothing, permanently. Measured:
// a 9MB upload came back as `ConnectionResetError`, and now comes back as a
// readable 400 that sync.py exits non-zero on.
//
// This is a near-miss cure and not a guarantee, which is worth being exact
// about. Node stops feeding the request once the response is finished, so past
// roughly twice the cap the sender's remaining write still fails — measured:
// 9MB readable, 16MB a broken pipe. There is no way to fix that from here; a
// server cannot make a client read an answer it is not looking at yet, short of
// `Expect: 100-continue`, which urllib does not send. What it does cover is the
// case that actually happens: a body a little over the limit, from a sender
// whose idea of the limit has drifted. The guarantee lives at the other end,
// where sync.py now measures its chunks in the same unit as this cap.
function readBody(req, cap, done) {
  var text = '';
  var over = false;
  req.setEncoding('utf8');
  req.on('data', function (chunk) {
    if (over) return;
    text += chunk;
    if (text.length > cap) { over = true; text = ''; done(new Error('too big')); }
  });
  req.on('error', function () { if (!over) { over = true; done(new Error('aborted')); } });
  req.on('end', function () { if (!over) { over = true; done(null, text); } });
}

function readJsonBody(req, done) {
  var text = '';
  var over = false;
  req.setEncoding('utf8');
  req.on('data', function (chunk) {
    if (over) return;
    text += chunk;
    // Drained rather than destroyed, for the reason in readBody above.
    if (text.length > MAX_BODY) { over = true; text = ''; done(new Error('too big')); }
  });
  req.on('error', function () { if (!over) { over = true; done(new Error('aborted')); } });
  req.on('end', function () {
    if (over) return;
    over = true;
    try {
      var parsed = JSON.parse(text || '{}');
      done(null, (parsed && typeof parsed === 'object') ? parsed : null);
    } catch (e) {
      done(e);
    }
  });
}

function clampNumber(raw, low, high, fallback) {
  var n = parseInt(raw, 10);
  if (!isFinite(n)) return fallback;
  return Math.max(low, Math.min(high, n));
}

// The scanner appends a further row for the same offer every time it looks
// again, so an id arrives as several readings and one of them has to be picked
// — see bestReading. Rows written before ids existed, or by something else,
// keep their own identity.
//
// Annotations live in the same file and are told apart by carrying a `kind`,
// which an offer never does. They are applied over the offers here rather than
// stored on them, because the file is append-only in both directions: the
// scanner adds offers while this adds notes, and neither can safely rewrite a
// line the other might be reading.
// What makes a row the same row, so sending it twice changes nothing.
//
// A reading of an offer carries an `id` and a `seq`, and that pair is its
// identity: a better read of a card already seen is the same id at a higher
// seq. That was once the only shape a row came in, so the sync simply demanded
// both — and threw away, quietly and under a `malformed` count nobody reads,
// the one kind of row a driver produces by hand. A mark ("I took this one") has
// an id but no seq. A rule ("stop showing me my own test card") has neither,
// because on the machine that wrote it there is one journal and nothing to
// de-duplicate against.
//
// So a note is identified by when it was written and what it said. Both are
// fixed the moment it lands on disk and neither is rewritten, which makes it
// survive being sent again exactly as cleanly as a reading does — and means
// notes already sitting in a journal sync across without being touched.
function syncKey(row) {
  if (!row || typeof row !== 'object') return null;
  // JSON, not concatenation with a separator.
  //
  // Joining the parts with '/' meant a key could be forged by a value that
  // contained one: id 'a/1' at seq 2 and id 'a' at seq '1/2' produced the
  // identical string 'o/a/1/2', and the second row was then discarded as a
  // duplicate of the first. Nothing this project writes contains a slash, but
  // this endpoint takes rows from off the machine, and "our own writer happens
  // not to do that" is not a property the receiver can rely on when what is at
  // stake is silently dropping an offer.
  var key = function (parts) { return JSON.stringify(parts); };
  if (row.kind === 'mark') {
    if (typeof row.id !== 'string' || !row.id) return null;
    return key(['m', row.id, row.at, row.accepted, row.hidden]);
  }
  if (row.kind === 'rule') {
    var m = row.match || {};
    return key(['r', row.at, m.pay, m.minutes, m.miles, row.accepted, row.hidden]);
  }
  // A pairing has an id and no seq, which is the shape the fallback below
  // rejects — so without this branch every one of them would be dropped by the
  // sync, quietly, under a `malformed` count nobody reads. That is the same
  // failure this comment block already describes for marks, and it would land
  // on exactly the rows a shift is driven to collect: the copy on the box at
  // home would have the offers and none of the advice.
  //
  // Identified like a mark: which offer, and when it was written. Both are
  // fixed the moment it lands on disk and neither is rewritten.
  if (row.kind === 'pair') {
    if (typeof row.id !== 'string' || !row.id) return null;
    return key(['p', row.id, row.at]);
  }
  // Anything else needs the pair. A kind this build has never heard of is
  // carried across rather than dropped, as long as it can say which row it is:
  // the copy is meant to outlive the build that filled it.
  //
  // `undefined` was the only thing rejected, so `id: null` sailed through and
  // every id-less row in a batch collapsed onto the one key "o/null/1" — the
  // first was stored and the rest thrown away as duplicates of it. null is not
  // an identity.
  if (row.id === null || row.id === undefined || row.id === '') return null;
  if (row.seq === null || row.seq === undefined) return null;
  return key([row.kind ? 'k' + row.kind : 'o', row.id, row.seq]);
}

/* Which reading of one card to believe, out of the several the rig took.
 *
 * It used to be simply the last: a later row about the same id supersedes the
 * earlier one, on the reasoning that a reading improves as the accumulator
 * collects the legs a single frame missed. That is usually true and it is not
 * always true — the scanner also re-reads a card every few seconds for as long
 * as it is on the screen, and any one of those can be the bad one. Being last
 * is not evidence of being right.
 *
 * So they vote. One real card read four times gave 31min/15.1mi, then a lost
 * decimal point in the payout, then a bad merge at 40min/23.6mi, then
 * 31min/15.1mi again — and the majority is the right answer, whichever order
 * they arrived in.
 *
 * A whole row is chosen rather than a field-by-field composite. A row is
 * internally consistent — its $/hr was worked out from its own pay, minutes and
 * miles — and stitching the best of each together would produce a row whose
 * headline does not follow from the figures printed beside it, which is exactly
 * the kind of number this project refuses to show.
 */
function bestReading(rows) {
  if (rows.length === 1) return rows[0];
  var has = function (v) { return v !== null && v !== undefined; };
  var best = null, bestScore = -Infinity;
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    var score = 0;
    for (var j = 0; j < rows.length; j++) {
      if (i === j) continue;
      var o = rows[j];
      if (o.pay === r.pay) score += 3;          // the field the card leads with
      if (o.minutes === r.minutes) score += 2;
      // Two readings that both lost the distance are not agreeing about it.
      // `null === null` said they were, so a pair of readings that missed the
      // miles out-voted the one reading that saw them.
      if (has(o.miles) && o.miles === r.miles) score += 2;
    }
    // A reading that cannot be true never wins, however many times the same
    // misreading happened to repeat.
    if (r.suspect) score -= 1000;
    // Nor does half a card: a fragment is the same pay over less time, which
    // always reads better than the offer was.
    if (r.whole === false) score -= 100;
    // Nor does a reading with no distance, when another reading of the same
    // card has one. rate() charges no mileage cost for a distance it does not
    // have, so such a row's $/hr is gross wearing net's clothes — $26.68
    // against a true $20.51 on one real card — and unlike an uncertain
    // distance it carries no flag to say so. Small enough that `whole` and
    // `suspect` still outrank it; big enough to beat the later-row tie-break,
    // which is what actually decided this before.
    if (!has(r.miles) && rows.some(function (o) { return has(o.miles); })) {
      score -= 3;
    }
    // Ties go to the later row, which is the old behaviour and the right one
    // when there is nothing to choose between them.
    //
    // The starting score is -Infinity and not -1 for the reason the penalties
    // above are large: two suspect readings of one card both score about -993,
    // nothing cleared -1, and this returned null. That null went into the offer
    // list, the annotation pass dereferenced it, and /api/journal answered 500
    // — the whole offers page blank because one card was misread twice. Pay-
    // based matching made it likelier, by filing a repeated misreading under
    // one id instead of two.
    if (score >= bestScore) { bestScore = score; best = r; }
  }
  // The winner is taken whole, and an address is not one of the fields the vote
  // is about — so a reading that scored best on pay, minutes and miles took its
  // empty `places` with it and the offers page showed no address for a card
  // another reading of the same card had read the map off perfectly well.
  //
  // Only ever filled in, never overruled: where the winner has an address that
  // is the one to show, because it is the reading the numbers came from.
  //
  // And borrowed from a reading that agrees about the card before any other.
  // "The first row with an address" is not a rule, it is an accident of order:
  // on a card read three times where the outvoted reading had one address and
  // an agreeing reading had another, it showed the outvoted one's.
  if (!(best && best.places && best.places.length)) {
    var lends = rows.filter(function (r) {
      return r !== best && r.places && r.places.length && !r.suspect
        && r.whole !== false;
    });
    var agrees = lends.filter(function (r) {
      return r.pay === best.pay && r.minutes === best.minutes
        && r.miles === best.miles;
    });
    var lender = (agrees.length ? agrees : lends)[0];
    // Copied rather than assigned into. These row objects come straight off the
    // journal and are read again by the next request.
    //
    // All three fields, or the fact is only half repaired. This borrowed
    // `places` alone — the list a reader looks at — and left `pickup` and
    // `dropoff`, which are the two fields everything DOWNSTREAM asks for: the
    // offers page hides a row's map controls without them, map.html's whole
    // working set is `o.pickup || o.dropoff`, and Advice.sameArea compares
    // dropoffs. So a card whose winning reading lost the map to glare came
    // back with "Where: Chick-fil-A → Old Mountain Rd NW" printed on it and no
    // way to put it on a map, which reads as the page contradicting itself
    // about one row.
    //
    // From the SAME lender, not from whichever reading happens to have each
    // one. Two readings of a card can disagree about where it goes, and a
    // pickup off one with a dropoff off another is a journey neither of them
    // read.
    //
    // Unconditionally, because this branch is reached only when the winner has
    // no places — and both ends are derived FROM places in every writer this
    // project has, so a winner with no places has no ends either. A guard
    // asking whether it does was written here and taken out again rather than
    // left to look like it was protecting something.
    if (lender) {
      best = Object.assign({}, best, {
        places: lender.places,
        pickup: lender.pickup || null,
        dropoff: lender.dropoff || null
      });
    }
  }
  return best;
}

// Folded once per change to the journal, not once per request.
//
// readJournal hands back the same array until the file changes and a new one
// after, so the array's identity and length say whether this answer is still
// the answer. Measured on a year's journal after the parse was made free:
// this fold was what remained — ~100ms over 51,000 rows on a desktop, on
// every offers-page load and every /api/today poll after a new offer.
var latestCache = null;

/* The rows that can change an answer about offers at or after `floor`.
 *
 * WHY THIS EXISTS. readJournal is already incremental — it tail-reads and only
 * parses the bytes that arrived — but the FOLD was not. latestCache is keyed on
 * the rows array, and readJournal hands back a new array after every append, so
 * during a shift every scanned offer made the next page load re-fold the whole
 * journal. Measured on a year-sized one: 4 ms idle, 182 ms after a single
 * appended row, and the scanner appends every few seconds. That is the cost the
 * driver actually feels, and asking for "today" did not avoid a line of it.
 *
 * WHAT MAY BE DROPPED, and it is much less than it looks. A card may be dropped
 * only if EVERY reading of it is older than the floor and none of them predates
 * the clock. Everything else stays:
 *
 *   - every `mark` and `rule`, whenever written. A rule written months ago
 *     hides a card scanned today (see the rule fold below); a mark written
 *     today changes a card scanned months ago.
 *   - every `seen` and `pair` at or after the floor. They ride on the folded
 *     array as properties, and both callers count them only at or after their
 *     own floor (/api/journal's `watched` and its pairings; shiftSummary reads
 *     neither). Before, they were kept from the whole file, as was every other
 *     kind — screen, sighting, drop, visit, planner and kinds this build has
 *     never heard of — which the fold skips without reading ("something newer
 *     than this reader"): it reads mark, rule, seen and pair and nothing else,
 *     so a kind row it skips changes no answer. Measured at f80d0c2 on a
 *     synthetic 22 MB journal (rows from rpi/journal.py's own writer over the
 *     corpus texts, kind rows in the shapes this server writes), today's
 *     window kept all 11,404 kind rows in the file; it keeps 489 now, and the
 *     fold answers the same, offer for offer.
 *   - every reading of a card any of whose readings is in the window. Splitting
 *     one card's readings across the floor would change bestReading's vote, and
 *     so the pay, minutes, miles and $/hr reported for it, depending on which
 *     range button was pressed. That is a confidently wrong number, which is
 *     the fault this project exists to refuse.
 *   - every row stamped before the clock was believable. A Pi boots in 1970 and
 *     jumps when NTP arrives; those rows are in no window by construction, and
 *     the page counts them in `beforeClock` and says so.
 *
 * FILE ORDER IS PRESERVED. bestReading breaks a tie by taking the last row it
 * was handed, so a filter that reordered would change which reading wins.
 *
 * A floor of 0 means "All", and then there is nothing to drop.
 *
 * WHERE THIS MAY NOT BE USED, and it has been asked twice: /api/journal/newest,
 * /api/journal/notes and POST /api/journal/ingest must keep reading every row.
 * Ingest is the one that cannot be argued with — its idempotence is a syncKey
 * set built over the whole file, so a windowed set stops recognising rows it
 * has already stored and appends them again on every sync tick. The header of
 * readJournal above records what a short set did last time: 60 duplicate rows,
 * `ok: true`, and a `have` that was wrong. See AUDITS.md.
 *
 * CARRIED FORWARD ACROSS APPENDS. readJournal's new array after an append is
 * the old one's rows, the same objects, with the new ones after; so the window
 * worked out over the first `n` rows stands, and only the rows after it are
 * looked at. Walking the whole file again on each append is what made
 * /api/today's cost grow with the journal: measured at f80d0c2 on synthetic
 * journals, this function alone took a median of 4.5 ms after each append at
 * 22 MB and 10.6 ms at 50 MB (0.01 ms now), and /api/today 4.3 ms and 7.5 ms
 * (1.8 ms and 2.5 ms now).
 * Worked out afresh when the array is not that one grown (the file rewritten,
 * a half-written last line read again, a window not kept) and when an
 * appended reading puts in the window a card whose earlier readings it had
 * left out — those must come back in at their own places in the file. */
var WINDOWS_MAX = 3;
var windows = [];

function inWindow(r, floor) {
  var at = (typeof r.at === 'number' && isFinite(r.at)) ? r.at : 0;
  return at >= floor || at < CLOCK_BELIEVABLE_AFTER;
}

// A kind row the fold reads, for this floor: see above. A re-offer's drop
// row (supersededBy) at any age, as a mark is: it names a card, not a moment.
function foldReads(r, floor) {
  if (r.kind === 'mark' || r.kind === 'rule') return true;
  if (r.kind === 'drop' && r.reoffer === true) return true;
  return (r.kind === 'seen' || r.kind === 'pair') && (r.at || 0) >= floor;
}

/* One row onto a window: kept or not, and false when the window cannot take
 * it without being worked out again. */
function windowTakes(w, r) {
  if (r.kind) {
    if (foldReads(r, w.floor)) w.out.push(r);
    return true;
  }
  if (!r.id) {
    if (inWindow(r, w.floor)) w.out.push(r);
    return true;
  }
  if (w.wanted.has(r.id)) { w.out.push(r); return true; }
  if (!inWindow(r, w.floor)) { w.dropped.add(r.id); return true; }
  if (w.dropped.has(r.id)) return false;
  w.wanted.add(r.id);
  w.out.push(r);
  return true;
}

function windowOver(rows, floor) {
  var w = { floor: floor, rows: rows, n: rows.length, out: [], wanted: new Set(),
            dropped: new Set() };
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    if (!r.kind && r.id && inWindow(r, floor)) w.wanted.add(r.id);
  }
  for (var j = 0; j < rows.length; j++) windowTakes(w, rows[j]);
  return w;
}

function rowsFor(rows, floor) {
  if (!floor) return rows;
  var w = null;
  windows = windows.filter(function (x) {
    if (x.floor === floor) w = x;
    return x.floor !== floor;
  });
  var grown = w && w.n > 0 && rows.length >= w.n && rows[0] === w.rows[0]
    && rows[w.n - 1] === w.rows[w.n - 1];
  if (grown) {
    for (var i = w.n; i < rows.length; i++) {
      if (!windowTakes(w, rows[i])) { grown = false; break; }
    }
  }
  if (grown) {
    w.rows = rows;
    w.n = rows.length;
  } else {
    w = windowOver(rows, floor);
  }
  windows.push(w);
  if (windows.length > WINDOWS_MAX) windows.shift();
  // The window's own array, which the next append grows in place: the fold
  // reads it once, synchronously, and keeps nothing of it.
  return w.out;
}

/* Keyed on the floor as well as the array, because rowsFor builds a new array
   every time and a cache keyed on identity alone would never hit again. All
   thrown away together the moment the file changes.

   THE FLOOR TO THE DAY, AND THREE OF THEM. /api/journal?days= asks from
   `now - days`, a floor that moves every millisecond, so every load folded
   afresh and kept its answer beside the last one's for as long as the file did
   not change: measured at f80d0c2, RSS 181 MB to 393 MB over 31 days=30 loads
   of a synthetic 22 MB journal (172 to 178 MB now). The fold now runs from
   local midnight on or before the floor asked for — a window that holds every
   row the exact one does, and both callers keep only what is at or after
   their own floor (shiftSummary, /api/journal) — and the last WINDOWS_MAX
   answers are kept. */
function dayFloor(floor) {
  if (!floor) return 0;
  var d = new Date(floor);
  d.setHours(0, 0, 0, 0);
  return d.getTime();
}

function latestPerOffer(rows, floor) {
  var key = dayFloor(floor || 0);
  if (!latestCache || latestCache.rows !== rows || latestCache.n !== rows.length) {
    latestCache = { rows: rows, n: rows.length, byFloor: [] };
  }
  var hit = latestCache.byFloor.filter(function (e) { return e.floor === key; })[0];
  if (!hit) {
    hit = { floor: key, offers: latestPerOfferUncached(rowsFor(rows, key)) };
    latestCache.byFloor.push(hit);
    if (latestCache.byFloor.length > WINDOWS_MAX) latestCache.byFloor.shift();
  }
  return hit.offers;
}

/* Which app an offer's card was, on the copy the fold hands out: the row's
 * own `app` where the rig wrote one (rpi/journal.py card_app, from the
 * owner's "take note of it in the logged information", Nov 2026), and for a
 * row written before that, the same reading of the row's own `text`
 * (offer-parser.js screenType, the twin of what card_app asks), which is how
 * tools/places_report.js and tools/strategy.js have read it all along.
 * 'uber', 'doordash' or null: null where the text names neither app, and on
 * a typed row, which has no text. Never off the pay or the figures' shape.
 *
 * A row that SAYS `app: null` keeps it: the rig asked its own reading and
 * the reading could not tell, and the same text will not tell better here.
 *
 * offer-parser.js is asked for only when an old row needs it, so a server
 * whose journal the rig has always written app into (a lite rig's, from its
 * first offer) never loads the parser at all: lite stays lean on a Zero. */
var RowParser = null;
/* ...remembered per row, since the server review (Nov 2026): screenType was
 * asked of every row written before `app` on every fold, and a fold runs
 * again after each append. Measured on an invented 12,000-offer journal, half
 * its rows without `app`, /api/trends?days=0 after an appended mark: 195 ms,
 * 46 of them in rowApp. readJournal's array after an append is the old one's
 * row objects with the new ones after, so a WeakMap on the row keeps each
 * answer exactly as long as the row, and the answer depends on the row's
 * text alone, which is kept beside it and checked. */
var rowAppSeen = new WeakMap();
function rowApp(r) {
  if (r.app === 'uber' || r.app === 'doordash' || r.app === null) return r.app;
  if (typeof r.text !== 'string' || !r.text) return null;
  var hit = rowAppSeen.get(r);
  if (hit && hit.text === r.text) return hit.app;
  if (!RowParser) RowParser = require('./offer-parser.js');
  var a = RowParser.screenType(r.text).app;
  a = a === 'uber' || a === 'doordash' ? a : null;
  rowAppSeen.set(r, { text: r.text, app: a });
  return a;
}
// `o` is the fold's copy; `from` the journal's own row it was copied from,
// which is what the answer is remembered against (a copy is new each fold).
function withApp(o, from) {
  o.app = rowApp(from || o);
  return withProduct(o, from || o);
}

/* Uber's ride product on the fold's copy (rpi/journal.py `product`, the
 * parser's ride_product): the row's own where the rig wrote the field, null
 * included — it asked its reading and found none — and for a row written
 * before it, the same parser asked of the row's kept text, `productFrom:
 * 'text'` beside a name found that way so the offers page can tell the two
 * apart (the owner: "So it should be able to work on previous offer already
 * read?"). Exactly offer-parser.js parse's `product` of that text, or null:
 * nothing off the figures' shape, and a typed row (no text) has none. The
 * cheap test first: a text naming none of the words ride_product can match
 * cannot give one, so most delivery rows never reach the parser, and a lite
 * rig, whose rows all carry the field from now on, never loads it for them.
 * Remembered per row as rowApp's answer is. */
var PRODUCT_WORDS = /uber|black|comfort|share|pet|green|wav|connect|assist|premier|select|reserve|priority|electric/i;
var rowProductSeen = new WeakMap();
function rowProduct(r) {
  if ('product' in r) return { product: typeof r.product === 'string' ? r.product : null, from: null };
  if (typeof r.text !== 'string' || !PRODUCT_WORDS.test(r.text)) return { product: null, from: null };
  var hit = rowProductSeen.get(r);
  if (hit && hit.text === r.text) return hit.answer;
  if (!RowParser) RowParser = require('./offer-parser.js');
  var p = RowParser.parse(r.text).product || null;
  var answer = { product: p, from: p ? 'text' : null };
  rowProductSeen.set(r, { text: r.text, answer: answer });
  return answer;
}
function withProduct(o, from) {
  var got = rowProduct(from);
  o.product = got.product;
  if (got.from) o.productFrom = got.from;
  return o;
}

/* /api/trends: the window's offers for the offers page's Trends tab, as
 * trends.js packs them, and its runs of scanning.
 *
 * The same offers /api/journal lists, chosen the same way — the fold's own
 * reading of each card (so `app` from rowApp and the pay as withPay corrected
 * it), rows from before the clock out, the window at its floor, hidden offers
 * out — and then NONE of /api/journal's `limit`: the tab is about the whole
 * range, and /api/journal's cap exists to protect a list of rows this answer
 * does not carry. No text, no place and no position leave in it: a time, the
 * app, pay, $/hr, minutes, miles and a few flags (trends.js says which) — one
 * of them, since the Trends tab's second round, whether the driver ticked the
 * offer taken (the fold's `accepted === true`, nothing inferred), a bit in
 * the flags column rather than a column of its own.
 *
 * The runs are the offers page's own (showRuns: Advice.runs over
 * Advice.usable, at Advice.SHOWN_AT), first card to last card, in seconds:
 * what "hours online" means on the tab. Over every offer in the window, as the
 * fold hands them, in the fold's order — which is the page's order too. */
var TrendsLib = null;
function trendsOut(rows, floor, days) {
  if (!TrendsLib) TrendsLib = require('./trends.js');
  var offers = shownOffers(windowOffers(latestPerOffer(rows, floor), floor).kept);
  var spans = [];
  try {
    Advice.runs(Advice.usable(offers), Advice.SHOWN_AT).forEach(function (g) {
      spans.push([Math.round(g[0].at / 1000), Math.round(g[g.length - 1].at / 1000)]);
    });
  } catch (e) {
    // The tab draws without its runs (hours online unknown) rather than not
    // at all — but said, since the server review: it was swallowed, and a
    // fault in Advice.runs would have read as a record with no scanning.
    console.error('trends: the runs of scanning could not be worked out: ' + e.message);
    spans = [];
  }
  var newest = null, costed = null;
  for (var i = offers.length - 1; i >= 0 && !(newest && costed); i--) {
    if ((offers[i].at || 0) > Date.now()) continue;
    if (!newest && typeof offers[i].target === 'number') newest = offers[i];
    if (!costed && typeof offers[i].costPerMile === 'number' && isFinite(offers[i].costPerMile)) costed = offers[i];
  }
  // `costPerMile` (the Trends tab's third round, for earned per hour NET):
  // the rig's own setting as its newest offer carries it — the figure every
  // verdict is net of (/api/settings is how the driver changes it; every
  // offer row records the one it was rated with). Off the journal rather
  // than /api/settings so the NucBox's copy, which has no scanner and answers
  // that route with null, still knows it. One number, the driver's own; null
  // where no row carries one, and the page then shows gross only and says why.
  // `costs` (round B): where the cost per mile the rows carry changed in the
  // window, [seconds, cost] at the first offer of each, oldest first. Every
  // offer's $/hr is net of its card miles at the cost set when it was seen,
  // and the tab says so — "$/hr after $0.30/mi (card miles)" — and, where it
  // moved inside the range, when and from what. Numbers only.
  var costs = [], lastCost = null;
  offers.forEach(function (o) {
    var c = o.costPerMile;
    if (typeof c !== 'number' || !isFinite(c) || c === lastCost) return;
    costs.push([Math.round((o.at || 0) / 1000), c]);
    lastCost = c;
  });
  return { ok: true, days: days, floor: floor || 0, total: offers.length,
           target: newest ? newest.target : null,
           costPerMile: costed ? costed.costPerMile : null, costs: costs,
           // The owner's marked special days (dates only; /api/specialdays).
           marked: specialDaysList(),
           rows: TrendsLib.pack(TrendsLib.rowsOf(offers)), runs: spans };
}

/* THE OWNER'S SPECIAL DAYS (round B): days the Trends tab may leave out
 * beside its built-in list (trends.js specialDays: Halloween, Thanksgiving
 * and the rest). Kept here, in a small file beside the journal, rather than
 * in the browser, so every page this server serves reads the same days, and
 * read by /api/trends with the rows. The file holds dates and nothing else
 * ('YYYY-MM-DD', at most SPECIAL_MAX of them): no name, no note, no place.
 * A reading aid: nothing on the rig, no verdict and no target reads it. Not
 * part of lite (lite/lite.js shuts the door). */
var SPECIAL_PATH = path.join(path.dirname(JOURNAL_PATH), 'special-days.json');
var SPECIAL_MAX = 400;
var SPECIAL_DAY = /^(\d{4})-(\d{2})-(\d{2})$/;
var specialCache = null;
// A real calendar date from 2020 to 2099, as written, or null.
function specialDate(v) {
  var m = typeof v === 'string' ? SPECIAL_DAY.exec(v) : null;
  if (!m) return null;
  var y = Number(m[1]), mo = Number(m[2]), d = Number(m[3]);
  if (y < 2020 || y > 2099) return null;
  var t = new Date(Date.UTC(y, mo - 1, d));
  return t.getUTCFullYear() === y && t.getUTCMonth() === mo - 1 && t.getUTCDate() === d ? v : null;
}
function specialDaysList() {
  if (specialCache) return specialCache.slice();
  var days = [];
  try {
    var f = JSON.parse(fs.readFileSync(SPECIAL_PATH, 'utf8'));
    if (f && Array.isArray(f.days)) days = f.days.filter(specialDate);
  } catch (e) {
    if (e.code !== 'ENOENT') console.error('special days: ' + SPECIAL_PATH + ': ' + e.message);
  }
  specialCache = days.filter(function (d, i) { return days.indexOf(d) === i; }).sort().slice(-SPECIAL_MAX);
  return specialCache.slice();
}

/* The payout an offer's stored text gives under the reader as it is now,
 * worked out at read time like rowApp: the journal is never rewritten.
 *
 * The 17 Nov evening (the owner's snaps, build 81244ee): every Uber offer was
 * journalled at its Boost+ amount — $1.33, $1.45, $2.01, $2.42, $2.63, each a
 * PASS near $4/hr — because the reads with the boost alone were the only ones
 * that locked (c05858f, and the label stretch in offer-parser.js). Those rows
 * are still on disk, in every per-hour figure, the strategy tab and the Gold
 * card. So the fold asks the parser again of a row whose text could read
 * differently now and, when it does:
 *
 *   - a payout: the row is shown with it, its rates worked out again over the
 *     row's own billed minutes, running cost and target, and `corrected:
 *     {from, to, why}` on it for the offers page to say ("pay re-read: was
 *     $1.68");
 *   - no payout (the text held only the boost): the payout the SAME offer's
 *     other readings held over the card's label, the commonest, where the
 *     journal has one — their `text` and every frame in `scans`, with the same
 *     minutes — and otherwise `payUnread`: set aside (`suspect`, doubt
 *     'unread', no rate), so no per-hour figure, strategy line or Gold count
 *     takes $1.68 for an offer's pay.
 *
 * Asked only of a text that could have moved: one with "included" in it, or a
 * dollar figure after a headline label — every other card's payout is read by
 * the rules it was read by when written. Remembered per text, so a fold over a
 * year's journal parses each such text once per process. A row the rig itself
 * corrected (`corrected` already on it: journal.py OfferLog._corrects), one
 * written by a rig that reads the label stretch (`payLabelled` on it, whatever
 * its value) and a typed one (no text) are left as they are. As with rowApp, offer-parser.js
 * is loaded only when a row needs it, so lite on a Zero never loads it for
 * the rows it writes. */
var PAY_REREAD = /included\b|(?:guarant|includes?\s*expected|incl[.,:]?\s?tips?)[\s\S]*\$/i;
var PAY_REREAD_MAX = 4096;
var payReread = new Map();
function rereadPay(text) {
  var hit = payReread.get(text);
  if (hit) return hit;
  if (!RowParser) RowParser = require('./offer-parser.js');
  var p = RowParser.parse(text);
  hit = { pay: p.pay, minutes: p.minutes, labelled: !!p.payLabelled };
  if (payReread.size >= PAY_REREAD_MAX) payReread.delete(payReread.keys().next().value);
  payReread.set(text, hit);
  return hit;
}
function withPay(o, readings) {
  // `payLabelled` on the row: written by a rig that reads the label stretch,
  // so its payout is already the one this would find.
  if (o.corrected || o.typed || 'payLabelled' in o || typeof o.pay !== 'number'
      || typeof o.text !== 'string' || !PAY_REREAD.test(o.text)) return o;
  var now = rereadPay(o.text);
  if (now.pay === o.pay) return o;
  var to = now.pay, why = 'the card\'s text read again by the current reader';
  if (to === null) {
    // The same offer's other readings, over the card's label, same minutes.
    var votes = Object.create(null), order = [];
    (readings || []).forEach(function (r) {
      [r.text].concat(Array.isArray(r.scans) ? r.scans : []).forEach(function (t) {
        if (typeof t !== 'string' || t.indexOf('$') === -1) return;
        var got = rereadPay(t);
        if (got.pay === null || !got.labelled || got.minutes !== o.minutes) return;
        if (!(got.pay in votes)) { votes[got.pay] = 0; }
        votes[got.pay] += 1;
        order.push(got.pay);
      });
    });
    order.forEach(function (v) {
      if (to === null || votes[v] >= votes[to]) to = v;
    });
    why = 'another reading of the same offer held its labelled headline';
  }
  if (to === null) {
    o.corrected = { from: o.pay, to: null,
                    why: 'its text held no payout under the current reader, only a part of one' };
    o.payUnread = true;
    o.suspect = true;
    o.doubt = 'unread';
    o.state = 'doubt';
    o.perHour = null; o.grossPerHour = null; o.perMile = null;
    return o;
  }
  o.corrected = { from: o.pay, to: to, why: why };
  o.pay = to;
  // The rates again, over what the row says the verdict was worked out with.
  var mins = typeof o.billedMinutes === 'number' && o.billedMinutes > 0 ? o.billedMinutes : null;
  var cost = typeof o.cost === 'number' ? o.cost : 0;
  if (mins !== null) {
    var net = to - cost;
    o.perHour = Math.round(net / (mins / 60) * 100) / 100;
    o.grossPerHour = Math.round(to / (mins / 60) * 100) / 100;
    o.perMile = typeof o.miles === 'number' && o.miles > 0 && !o.milesUncertain
      ? Math.round(net / o.miles * 100) / 100 : null;
    if (o.state !== 'doubt' && typeof o.target === 'number' && typeof o.band === 'number') {
      var floor = o.target * (1 - o.band / 100);
      var uncosted = typeof o.costPerMile === 'number' && o.costPerMile > 0 && cost === 0;
      o.state = uncosted && o.perHour >= o.target ? 'warn'
        : o.perHour >= o.target ? 'go' : o.perHour >= floor ? 'warn' : 'no';
    }
  }
  return o;
}

/* An offer the rig corrected as it was read (journal.py OfferLog._corrects):
 * its readings from the correction on are the card, and the ones before it
 * held a figure a later read of the same card replaced. Without this the fold
 * voted across both, and a first payout written twice (its row and its
 * settled row) outvoted the correction written once. */
function afterCorrection(rows) {
  for (var i = rows.length - 1; i >= 0; i--) {
    var c = rows[i].corrected;
    if (c && typeof c.to === 'number' && rows[i].pay === c.to) {
      var to = c.to;
      return rows.filter(function (r) { return r.pay === to; });
    }
  }
  return rows;
}

function latestPerOfferUncached(rows) {
  var byId = Object.create(null);
  var out = [];
  var marks = Object.create(null);
  var rules = [];
  // How many cards the rig watched go past, from the scanner's own tally. Kept
  // beside the offers rather than in them: it is a fact about the window, not
  // about any one card, and the page needs both to say what fraction was
  // recorded.
  var seen = [];
  // Every time the panel was asked whether to take a second job with one
  // already in the car, and what it answered. Kept beside the offers for the
  // same reason `seen` is: a pairing is not a card, it is a moment — two cards
  // and a clock — and folding it into either card would lose the other.
  var pairs = [];
  var readings = Object.create(null);
  var superseded = Object.create(null);

  rows.forEach(function (r) {
    if (!r || typeof r !== 'object') return;
    if (r.kind === 'mark') {
      // Folded by WHEN each mark was made, not by where it sits in the file.
      // There are two journals now that can each carry a mark about one
      // offer — the rig's and the copy's, with the copy's coming back over
      // the sync — and a row appended last is not the row made last: a tick
      // in the car at 11:00 must beat an un-tick made at home at 10:00 even
      // when the un-tick arrives afterwards. Per field, because a mark may
      // carry only `accepted` or only `hidden`, and an older row about the
      // other field is still the newest word on that one.
      if (r.id) {
        var m = marks[r.id] || (marks[r.id] = {});
        var when = (typeof r.at === 'number' && isFinite(r.at)) ? r.at : 0;
        // A `false` that names no surface is a TAKE-BACK, folded exactly as a
        // `null` is — not a pass.
        //
        // No press before Passed existed meant "I passed on it": the `false`
        // in every older mark is the ✓ pressed again, the panel's Took pressed
        // again, or the offers page's Undo after a first ✓. And a page loaded
        // before an upgrade goes on writing those after it, with no `via`:
        // live.html never reloads itself and sw.js serves the cached copy
        // first. Read as a pass, one such take-back took the card out of
        // Close the shift's list and out of Advice.ifCleared's mix at once —
        // measured against this server, an old-style ✓ and ✓-again folded to
        // `accepted: false`, and labels then said passed 1, open 0. A pass
        // is now only ever sent with `via` (Passed sends 'review'), so the
        // missing field is exactly what tells the two apart. Newest-wins
        // still applies: it is a withdrawal, and beats an older tick.
        var said = r.accepted === false && r.via === undefined ? null : r.accepted;
        if (said !== undefined && when >= (m.acceptedAt || 0)) {
          m.accepted = said; m.acceptedAt = when;
        }
        if (r.hidden !== undefined && when >= (m.hiddenAt || 0)) {
          m.hidden = r.hidden; m.hiddenAt = when;
        }
        // Where the job went, read off the phone rather than off the card.
        //
        // Folded by `at` like the other two and for the same reason: a
        // destination read in the car at 11:00 must beat one read at home at
        // 10:00 whichever order the two journals merge in. Its own field, not
        // folded in with `accepted`, because a mark may carry only one of them
        // and an older row about the other is still the newest word on it.
        //
        // A PRESS OUTRANKS A SIGHTING, whenever each of them arrived.
        //
        // Newest-wins alone is right between two of a kind and wrong across
        // them: a navigation screen caught at 11:05 is not better evidence
        // than the driver deliberately answering at 11:00, and folding on `at`
        // alone let the later one erase both the address and the fact that a
        // press had ever happened. The comment here used to warn about the
        // opposite — "folding it separately would let a press at 11:00 vouch
        // for a sighting at 11:05" — which is a real hazard and is why the bit
        // still travels with the address rather than on its own. It was
        // guarding the direction that could not happen.
        //
        // Kept even though the live path can no longer produce that pair,
        // because this fold also merges the copy synced from the NUC, where
        // rows arrive in whatever order the two journals are reconciled in.
        var rAsked = r.asked !== false;
        var beatsIt = m.dropoff === undefined
          || (rAsked && !m.dropoffAsked)
          || (rAsked === m.dropoffAsked && when >= (m.dropoffAt || 0));
        if (typeof r.dropoff === 'string' && r.dropoff && beatsIt) {
          m.dropoff = r.dropoff; m.dropoffAt = when;
          // ...and whether anybody ASKED for it, carried with the address
          // rather than folded on its own, because it is a property of THIS
          // address and not of the offer. Folding it separately would let a
          // press at 11:00 vouch for a sighting at 11:05.
          //
          // Absent means asked, matching the reading and the mark, so rows
          // written before the field existed keep the behaviour they were
          // written under. Named `dropoffAsked` rather than `asked` because
          // `marks` is a per-field fold and a bare `asked` reads as a property
          // of the mark as a whole, which is how the first version of this was
          // wrong: the field was simply never copied here, so every sighting
          // arrived at the guard below as `undefined` and was let through as a
          // press.
          m.dropoffAsked = r.asked !== false;
          // ...and whether an unasked one was label-proven, carried the same
          // way and for the same reason: it is what lets this mark past the
          // card's own end below, as the live path let it past the hold's.
          m.dropoffLabelled = r.labelled === true;
        }
      }
      return;
    }
    if (r.kind === 'rule') { rules.push(r); return; }
    if (r.kind === 'seen') { seen.push(r); return; }
    // A copy, for the reason the offers below are copied: `accepted` is
    // written onto it further down and the rows readJournal hands over live
    // across requests. Pushed as itself, the outcome written by one fold was
    // still on the cached row at the next, so an answer taken back left the
    // pairing saying "passed" for as long as the process ran — measured
    // through this server: pass, withdraw, and the pair still read false.
    if (r.kind === 'pair') { pairs.push(Object.assign({}, r)); return; }
    // An order put down because its card was offered again and taken again
    // (markRoute's replaced drop row, `reoffer`): the card that took its
    // place, written onto the first card below as `supersededBy`. Both stay
    // taken, as the driver marked them; a count of what was taken counts
    // the newest card of the chain only (shiftSummary).
    if (r.kind === 'drop') {
      if (r.reoffer === true && r.by === 'replaced' && typeof r.id === 'string'
          && typeof r['for'] === 'string' && r['for'] && r['for'] !== r.id) {
        superseded[r.id] = r['for'];
      }
      return;
    }
    if (r.kind) return;                       // something newer than this reader
    // Copies, because `hidden` and `accepted` are written onto these below
    // and the rows readJournal hands over now live across requests.
    if (!r.id) { out.push(withApp(Object.assign({}, r), r)); return; }
    if (!(r.id in byId)) {
      // The slot is claimed here and filled below, so the order of `out` is
      // still the order the cards were first seen in the file.
      byId[r.id] = out.length; out.push(null); readings[r.id] = [r]; return;
    }
    readings[r.id].push(r);
  });

  /* The vote, once per card rather than once per reading.
     This ran on every reading as it arrived and threw the answer away when the
     next one came: a card read three times was voted on three times and copied
     three times, and two of each were discarded. bestReading is O(k^2) in the
     readings of one card, so doing it per arrival made the whole fold O(k^3)
     for that card, and the copies were the bulk of the garbage — measured at
     87,600 allocations to produce 43,800 offers on a year-sized journal.
     The answer is identical: bestReading([r]) returns r for a single reading,
     and for more it is a pure function of the whole list, which is what it is
     handed here. */
  Object.keys(byId).forEach(function (id) {
    var best = bestReading(afterCorrection(readings[id]));
    out[byId[id]] = withPay(withApp(Object.assign({}, best), best), readings[id]);
  });

  out.forEach(function (o) {
    // A rule hides every reading of one card. The test offer a driver keeps
    // presenting to check the rig still works would otherwise need hiding again
    // after every check.
    //
    // The NEWEST matching rule wins, by `at` — not the last one in the file.
    // That is the same correction the mark fold above carries a paragraph
    // about, and rules travel over the same two-way sync: sync.py pulls both
    // kinds from /api/journal/notes and ingest appends them at the end of the
    // receiving file. So on whichever machine did not make the newer rule, the
    // older one lands last and won.
    //
    // Measured through the real ingest door: a copy holding the driver's 11:00
    // "put this back", sent the rig's 10:00 "hide every card like this", went
    // from 2 offers visible to 0 — and the driving screen's shift line simply
    // read short, because /api/today carries no hidden count at all.
    //
    // The match itself is unchanged, three `===` on the same three fields: a
    // key built by joining them would quietly make null and undefined the same
    // thing, and those are different answers about whether a card had a
    // distance.
    var winner = null;
    rules.forEach(function (rule) {
      var m = rule.match || {};
      if (m.pay === o.pay && m.minutes === o.minutes && m.miles === o.miles
          && rule.hidden !== undefined) {
        var when = (typeof rule.at === 'number' && isFinite(rule.at)) ? rule.at : 0;
        if (!winner || when >= winner.at) winner = { hidden: rule.hidden, at: when };
      }
    });
    if (winner) o.hidden = winner.hidden;
    if (o.id && superseded[o.id]) o.supersededBy = superseded[o.id];
    var mark = o.id && marks[o.id];
    if (mark) {
      // Three answers, and the page needs all three kept apart: `true` taken,
      // `false` passed, and NO FIELD for a card nobody has answered for. A
      // withdrawal (`null`, see the mark handler) takes part in the newest-wins
      // fold above like either answer — a ✓ taken back at 11:00 beats the ✓
      // made at 10:00 — and then copies nothing, so the row comes out exactly
      // as an unmarked one does. Nothing else could have put the field there:
      // rpi/journal.py and journal-client.js never write `accepted` onto a
      // reading.
      if (mark.accepted === true || mark.accepted === false) o.accepted = mark.accepted;
      if (mark.hidden !== undefined) o.hidden = mark.hidden;   // an id beats a rule
      // A destination the driver revealed beats one the card never gave — and
      // beats one it DID give, too, because a card's own dropoff is what the
      // reader made of a line of OCR and this is what the phone actually said
      // when asked. `dropoffScanned` marks the difference so nothing
      // downstream has to guess which kind it is holding.
      //
      // WHEN ASKED. That sentence was the whole justification and it stopped
      // being true when the scanner began reporting addresses nobody pressed
      // for: an unprompted sighting is not the phone answering a question, it
      // is a navigation screen that happened to be in front of the camera, and
      // it may belong to the job before this one. So it may fill a blank and
      // may not overwrite — the same rule the live path already keeps, which
      // this did not, because the guard there tests the card in MEMORY and
      // this tests the row on disk. Those diverge: the row is merged
      // newest-wins across every reading of the offer and `bestReading`
      // borrows ends from whichever reading had them, so a card whose later
      // readings lost the address still has one here.
      //
      // Absent means asked, so the rows already in this journal — and any
      // written by an older rig still reporting only presses — keep the
      // behaviour they were written under.
      // ...and a LABEL-PROVEN sighting may overwrite the card's own end too,
      // the one rule the live path files it by: the marks fold above already
      // keeps a press over it, so what is left to beat here is the card.
      if (mark.dropoff && (mark.dropoffAsked || mark.dropoffLabelled || !o.dropoff)) {
        o.dropoff = mark.dropoff;
        o.dropoffScanned = true;
      }
    }
  });

  out.sort(function (a, b) { return (a.at || 0) - (b.at || 0); });
  markReoffered(out, readings);
  out.seen = seen;
  // Whether the driver went on to take the offer they were being advised
  // about. Joined here rather than on the page, because the mark can be on an
  // offer the window's own filters have already dropped — hidden, or older
  // than the range — and a pairing whose outcome silently became "no" would be
  // worse than one that says nothing. `undefined` means unmarked, which is a
  // third answer and not a "no" — and a withdrawn answer is that third one too,
  // or the offers page counts it as "marked either way".
  pairs.forEach(function (p) {
    var mark = p.id && marks[p.id];
    if (mark && (mark.accepted === true || mark.accepted === false)) {
      p.accepted = mark.accepted;
    }
  });
  out.pairs = pairs;
  return out;
}

/* RE-OFFERED (the reporting work's round B; the owner, Nov 2026: "many very
 * high paying orders to fast food places tend to be undeliverable and the
 * price ends up being very high but is not real"). The record never said
 * which cards were the same order coming round again: report_check found no
 * mark, and DoorDash's "raise" in the shared reader is the crop box raised
 * over a card stacked above it, not a pay rise. What the journal does hold:
 *
 *   - ONE ID COMING BACK. journal.py _returning files a card identical to the
 *     cent (pay, minutes, miles, places) under the id it first had, and
 *     keeps that id's firstAt. So an id whose readings span more than
 *     REOFFER_SPAN_MS, first seen to last seen, left the screen and came back:
 *     an offer card is up for well under a minute.
 *   - THE SAME TRIP UNDER TWO IDS. Uber offers a trip again a few cents
 *     different and DoorDash raises an unclaimed order; journal.py files each
 *     as its own offer, and is right to (_corrects: another card came
 *     between them). The same trip here is the same app, the same pickup and
 *     the same dropoff as printed (lowercased, spaces squeezed), or, where
 *     neither card names a dropoff, the same pickup with the same card
 *     minutes and miles; within REOFFER_WINDOW_MS of each other. Every offer
 *     of such a pair is marked, the first one too: it is the same order.
 *
 * ONE definition, here in the fold, so /api/journal (the offers page, the
 * every-offer CSV) and /api/trends (one flag bit) read the same mark. Set
 * only where true, as `accepted` is, so a row that is not re-offered is
 * byte for byte what it was. A card with no places (keepPlaces off, a typed
 * one) can only be caught the first way. Reading-only: no verdict, target,
 * ruler or count of offers seen reads it, and the Trends tab leaves these
 * out only when its switch is pressed. Two orders from one restaurant to one
 * door inside half an hour would be marked too; the switch is off by
 * default and says how many it takes out. */
var REOFFER_SPAN_MS = 3 * 60 * 1000;
var REOFFER_WINDOW_MS = 30 * 60 * 1000;
var REOFFER_GAP_MS = 60 * 1000;     // a card is up well under a minute (see the pair half below)
function placeKey(v) {
  return typeof v === 'string' ? v.toLowerCase().replace(/\s+/g, ' ').trim() : '';
}
function markReoffered(out, readings) {
  var recent = Object.create(null);
  out.forEach(function (o) {
    if (!o || typeof o !== 'object') return;
    var mine = o.id && readings[o.id];
    if (mine && mine.length > 1) {
      var lo = Infinity, hi = -Infinity;
      mine.forEach(function (r) {
        var a = typeof r.firstAt === 'number' ? r.firstAt : r.at, b = r.at;
        if (typeof a === 'number' && a < lo) lo = a;
        if (typeof b === 'number' && b > hi) hi = b;
      });
      if (hi - lo > REOFFER_SPAN_MS) o.reoffered = true;
    }
    var pick = placeKey(o.pickup), drop = placeKey(o.dropoff);
    if (!pick) return;
    var key = drop ? (o.app || '') + '|' + pick + '|' + drop
      : typeof o.minutes === 'number' && typeof o.miles === 'number'
        ? (o.app || '') + '|' + pick + '||' + o.minutes + '|' + o.miles : null;
    if (key === null) return;
    // By `at`, the order the fold is sorted in, so the oldest falls off first.
    var at = o.at;
    if (typeof at !== 'number') return;
    var list = recent[key] || (recent[key] = []);
    while (list.length && at - list[0].at > REOFFER_WINDOW_MS) list.shift();
    // ...and only once the card had LEFT the screen: the second card first
    // seen more than REOFFER_GAP_MS after the first was last seen. The first
    // run on the owner's journal (report_check's breakdown) found every mark
    // from this half, the median pair 27 s apart, half of them the same pay
    // and two thirds the same route: one card filed under two ids while it
    // was still up, not an order coming round again. An order that comes
    // back has to time out first.
    var seenAt = typeof o.firstAt === 'number' ? o.firstAt : at;
    list.forEach(function (p) {
      if (p.o.id !== o.id && seenAt - p.at > REOFFER_GAP_MS) { p.o.reoffered = true; o.reoffered = true; }
    });
    list.push({ at: at, o: o });
  });
}

// Make sure the directory a file is about to be written into exists.
//
// Cheap enough to do on every write: mkdir with recursive succeeds silently
// when the directory is already there, which it is after the first one.
function withDirectory(file, done) {
  var dir = path.dirname(file);
  fs.mkdir(dir, { recursive: true }, function (err) {
    if (err && err.code !== 'EEXIST') return done(err);
    // EEXIST is fine when what exists is a directory. A file standing where
    // the directory should be also answers EEXIST, and was taken as fine
    // here while every append then failed with ENOTDIR.
    fs.stat(dir, function (statErr, st) {
      if (statErr) return done(statErr);
      if (!st.isDirectory()) {
        var e = new Error(dir + ' is not a directory');
        e.code = 'ENOTDIR';
        return done(e);
      }
      done(null);
    });
  });
}

/* Append lines, starting a fresh one if the last never finished.
 *
 * A power cut mid-write leaves a partial line with no newline on it — one lost
 * row, which readJournal skips and which this file is built to tolerate.
 * Appending straight onto that stub fuses it to the next row and loses that one
 * too, silently and for good. One torn row is the cost of a power cut; two is a
 * missing byte. The same guard is in rpi/journal.py, for the writer at the
 * other end of the sync. */
function appendLines(text, done) {
  fs.stat(JOURNAL_PATH, function (statErr, st) {
    if (statErr || !st.size) return fs.appendFile(JOURNAL_PATH, text, done);
    fs.open(JOURNAL_PATH, 'r', function (openErr, fd) {
      if (openErr) return fs.appendFile(JOURNAL_PATH, text, done);
      var last = Buffer.alloc(1);
      fs.read(fd, last, 0, 1, st.size - 1, function (readErr) {
        fs.close(fd, function () {
          var torn = !readErr && last[0] !== 0x0a;
          fs.appendFile(JOURNAL_PATH, torn ? '\n' + text : text, done);
        });
      });
    });
  });
}

/* The journal, as rows. `done(rows, err)`: rows is [] when there is simply no
 * journal yet, and null when there is one and it could not be read.
 *
 * Those two used to be the same answer, and the comment below said why — a
 * missing file is not an error. It is not; the other thing is. A journal that
 * exists and cannot be read answered [] as well, and [] is not "I do not know",
 * it is "there is nothing", which the sync endpoints believe.
 *
 * Reproduced against the real server, running as a user that could append to
 * the journal but not read it — which is the one shape that reaches this, since
 * every error that also breaks the append is already refused loudly. Twenty
 * rows on disk, then the same twenty POSTed three times:
 *
 *     GET  /api/journal/newest  -> {"ok":true,"newest":0,"have":0,"offers":0}
 *     POST /api/journal/ingest  -> {"ok":true,"added":20,...}   three times
 *     lines on disk: 80
 *
 * The de-duplication that makes ingest idempotent is a set built from the rows
 * already there, so an empty set makes every incoming row look new. Sixty
 * duplicate rows, `ok: true`, and a `have` that is wrong. And `newest: 0` sends
 * the rig back to a thirty-day floor, so it re-sends everything every ten
 * minutes and the far end appends all of it, reporting success each time. The
 * backup quietly fills with copies while both ends say it is working.
 */
/* What this build of the far end understands. Sent whether or not the journal
 * can be read, because it is how a sender tells a current build from an old one
 * — and a rig told nothing about a reachable machine goes on to blame it for
 * being out of date. */
var SYNC_CAN = ['ingest', 'config', 'mkdir', 'count'];

// Returns how many rows were taken, and counts what could not be.
//
// Skipping a line that will not parse is right — the file is append-only, it
// cannot be repaired, and one bad line must not cost the other fifty thousand.
// Saying nothing about it was not. This is the one artefact of this project
// that cannot be regenerated, and a row disappearing out of every figure with
// nothing anywhere saying so is the failure this file keeps writing comments
// about.
//
// One torn row is the accepted cost of a power cut, and journal.py's append
// says so in as many words. A card beginning to fail is not one row, and it is
// the case where knowing early is the difference between a backup that saves
// the shift and one that copies the hole.
//
// `torn` is an OUT parameter rather than a second return, because the caller
// needs both numbers and the count has to accumulate across the incremental
// reads below.
function parseLines(text, rows, torn) {
  var n = 0;
  text.split('\n').forEach(function (line) {
    line = line.trim();
    if (!line) return;
    try {
      var row = JSON.parse(line);
      if (row && typeof row === 'object') { rows.push(row); n++; return; }
    } catch (e) { /* falls through */ }
    if (torn) torn.n++;
  });
  return n;
}

// The journal, parsed once, and after that only the part that grew.
//
// It was read and parsed whole on every call, on the event loop that also
// relays the live picture to the panel. The first timing, 150-265ms on a
// desktop, was of a 20MB file of fifty thousand short rows — about 400 bytes
// a row, where the real week's average 1,752 (rpi/journal.py's WEEK_BYTES,
// 5.7MB a week over 3,265 rows) — so it was not a real journal's shape, and
// calling it three and a half weeks counted its bytes and not its rows.
// Re-timed on real rows: a third of the 64MB roll, 22.4MB and 12,766 rows of
// the replayed week, parses here in 64-223ms over 48 runs (medians 87-93) on
// the development container. Not timed on a Pi 4, which is slower.
//
// Every offers-page load paid it. Worse, every offer the scanner appends
// changes the file, so the driving screen's next /api/today poll paid it
// again: a frozen picture, every few minutes, for the whole shift.
//
// The file is append-only apart from the 64MB roll, so what was parsed last
// time is still true and only the bytes past it are new. Kept: the inode,
// the size, the mtime, where the last complete line ended, and the rows.
// Same inode and size and mtime: the rows as they are. Same inode, larger:
// read from the end of the last complete line, and parse what is whole. A
// different inode — the roll, or a backup restored over the top — or a
// smaller file: start again. The last line may be mid-write when this looks;
// it is parsed if it parses, as before, but the offset stays at its start so
// it is read again, once, when it is finished — and the row it made is taken
// back first, so it is never counted twice.
//
// latestPerOffer copies every row it annotates, because these rows now
// outlive one request.
var journalCache = null;

/* One read at a time, however many callers ask at once.
 *
 * Every reader used to do the whole job for itself: its own whole-file Buffer,
 * its own whole-file string, its own split array of one string per line, and
 * its own parsed rows. Deliberately, and for a real reason — the comment
 * further down explains what two readers sharing one array did to the counts —
 * but it means the cost multiplies by the number of readers rather than being
 * paid once.
 *
 * Measured on a year-sized journal: one cold read peaks at 588 MB of resident
 * memory, three concurrent cold reads at 1414 MB. Three at once is not a
 * hypothetical; rpi/test_server.py fires exactly that and names the callers —
 * the driving screen's poll, the offers page and the sync's /api/journal/newest
 * all land just after the scanner appends. On a Pi sharing its RAM with
 * OpenCV and Tesseract, the difference is whether the rig swaps.
 *
 * So the readers queue instead. The winner does the work and everyone waiting
 * gets its answer, which is the same arrangement a cache hit already has: the
 * hit path hands `c.rows` straight to the caller, so sharing one array between
 * readers is the existing contract, not a new one. What must not be shared is
 * an array still being APPENDED to, and that is exactly what this prevents.
 *
 * A waiter that joined during the read can be one append behind. That is the
 * same staleness as arriving a moment earlier and hitting the cache, and it
 * errs in the safe direction for the one caller where it matters: a sync
 * reconciling against /api/journal/newest that sees fewer rows re-sends, where
 * one that saw more would skip. */
/* One ingest at a time, from the read to the append.
 *
 * readWaiters above serialises the READ and nothing else — and for two
 * overlapping ingests it makes matters worse rather than better, because they
 * SHARE one read and are therefore guaranteed to see the same pre-append
 * journal. Each then builds its own `seen` set from those rows, finds every
 * key in its batch absent, and appends the lot. The append-only file this
 * project calls irreplaceable ends up holding each row twice, both ends reply
 * `ok: true`, and `have` is wrong in the same breath.
 *
 * Measured against a real server: a 400-row journal, two simultaneous POSTs of
 * the same 60 rows. Both answered `added: 60, have: 460`; the file held 520
 * lines, 460 distinct keys, 60 stored twice.
 *
 * The second-order harm is the one that costs offers. sync.py's shortfall
 * check compares ROW counts, not distinct offers, on both sides — so a copy
 * whose rows are doubled reports about twice what it really holds, and the
 * check cannot fire until the copy has lost more than half of everything. A
 * real gap then hides behind the doubling for good.
 *
 * Two reachable routes with no contrivance: sync.py's own stderr tells the
 * operator to run it by hand with --all, and the installed timer keeps ticking
 * every ten minutes while they do; and a retry after a dropped connection can
 * overlap the request it is retrying.
 *
 * A queue rather than a mutex flag, so a caller cannot forget to wait. */
/* ...and the same queue by name, because ingest was not the only endpoint that
 * does a read, then a decision, then a write, on a file two callers can reach
 * at once. `/api/places` and `/api/config/backup` both do, and both were
 * unserialised.
 *
 * Measured on the real server, two concurrent POSTs of 600 places and 1 against
 * a seeded 1,325-place file, ten runs: TWO left `places.json` unparseable and
 * `GET /api/places` answering `stored: 0`, and the other EIGHT lost one
 * writer's batch entirely — while replying `stored: 1925` over a file holding
 * 1,326. None of the ten came out right. The endpoint's own comment ten lines
 * into the handler says what it was meant to do: "MERGED, never written over.
 * Two browsers place different days of the same journal, and a POST that
 * replaced the file would have whichever finished last throw the other's work
 * away." That is precisely what it did.
 *
 * A name per file rather than one global queue, so a slow sync cannot sit in
 * front of a geocode batch that touches nothing it touches. Keyed on the lock's
 * PURPOSE and not on the path, because the path is configurable and two names
 * for one file would be two queues over it.
 */
var lockQueues = Object.create(null);

function fileLock(name, run) {
  var q = lockQueues[name] || (lockQueues[name] = { waiting: [], running: false });
  q.waiting.push(run);
  if (!q.running) nextLocked(name);
}

function ingestLock(run) { return fileLock('ingest', run); }

function nextLocked(name) {
  var q = lockQueues[name];
  var run = q.waiting.shift();
  if (!run) { q.running = false; return; }
  q.running = true;
  var done = false;
  var release = function () {
    // No path in the handler reaches this twice — each exit is a `return` on
    // `fail` or `finish` and there is exactly one of them per request — so
    // this guard does not fire today and no test can make it. It is here
    // because of what a double release WOULD do: shift two runs off the queue
    // and start both, which is the very fault this lock exists to stop, and a
    // future exit path that forgot the `return` would do it silently.
    if (done) return;
    done = true;
    // On its own tick, so this reply is handed to send() before the next
    // ingest's read begins and a slow read cannot sit in front of it.
    // Correctness does not rest on this — the append is already done by the
    // time release is called — so it is latency, not safety.
    setImmediate(function () { nextLocked(name); });
  };
  try {
    run(release);
  } catch (e) {
    // A throw before the handler reached a reply must not strand every later
    // upload behind a lock nobody holds. The rethrow keeps the fault visible.
    release();
    throw e;
  }
}

var readWaiters = null;
/* ...and the callers who may not join the read in flight: they wait for it to
 * end and go together in the next one, which begins after it (readJournal's
 * `fresh`).
 *
 * The ingest lock above serialises two uploads, and it was not enough (the
 * server review's second round, Nov 2026). An upload joined whatever read was
 * already in flight, and that read could have begun BEFORE the previous
 * upload's rows were appended: the offers page's load, or the sync's own
 * /api/journal/newest, landing in the moment between the first upload's read
 * and its append. The second upload then saw none of the first one's rows,
 * took every one of them as new, and appended them again. Measured on a real
 * server over a slow card (journal reads 300 ms late): two posts of the same
 * 60 rows, one after the other, both answered `added: 60`, and the file held
 * 120 copies — the very fault the lock was written for, by a door it did not
 * watch. "A waiter that joined during the read can be one append behind" is
 * safe for a reader; for a caller that decides what to WRITE off the rows it
 * is the duplicate.
 *
 * Fresh costs one stat when nothing changed: readJournalNow's cache answers
 * the same size and mtime with the rows as they are, and only bytes appended
 * since are read. */
var readNext = null;

/* `failed(e)`, where given, is told of a throw in `done` instead of the
 * process. Every request that reads the journal gives one (failedRequest,
 * below), since the server review (Nov 2026): the throw went to
 * uncaughtException, which logs and keeps the server up, and the request
 * that caused it was never answered — the handler's own catch (handler)
 * cannot see into a callback — so the page waited on it until the browser
 * gave up. Measured with an invented fault in Advice.trustworthy: /api/today
 * and /api/journal answered nothing for as long as the client would wait.
 *
 * `opts.fresh`: rows read by a read that BEGAN after this call — never one
 * already in flight — for every caller that appends off what it read (ingest,
 * the Gold card's save, earningsFile). See readNext. */
function readJournal(done, failed, opts) {
  var w = { done: done, failed: failed };
  if (!readWaiters) return startRead([w]);
  if (opts && opts.fresh) {
    (readNext || (readNext = [])).push(w);
    return;
  }
  readWaiters.push(w);
}

function startRead(waiters) {
  readWaiters = waiters;
  readJournalNow(function (rows, err, torn) {
    var waiting = readWaiters;
    readWaiters = null;
    // The next read begins now, before anyone waiting on this one is answered:
    // a caller answered here that reads again (earningsFile after a pick) then
    // joins a read that began after this one ended, which is what fresh asks.
    if (readNext) {
      var next = readNext;
      readNext = null;
      startRead(next);
    }
    waiting.forEach(function (one) {
      // A throw in one caller must not starve the others now that they share a
      // read. Rethrown on its own tick so it still reaches the process the way
      // it did when every caller had a read of its own — swallowed here, a
      // fault in one endpoint would become silence in all of them.
      try { one.done(rows, err, torn); }
      catch (e) {
        if (one.failed) {
          try { one.failed(e); return; } catch (e2) { e = e2; }
        }
        setImmediate(function () { throw e; });
      }
    });
  });
}

/* ...the `failed` for a request: the handler's own words for a throw (a log
 * line naming the request, and a 500), the lock the request holds given
 * back first, so the next upload is not stranded behind it. A reply already
 * begun is ended where it stands. */
function failedRequest(req, res, release) {
  return function (e) {
    console.error('request failed: ' + req.method + ' ' + req.url + ' — ' + ((e && e.stack) || e));
    if (release) release();
    if (res.headersSent) { res.end(); return; }
    send(res, 500, 'server error', { 'Content-Type': 'text/plain' });
  };
}

/* The live file, then the newest archive while it is still in reach.
 *
 * rpi/journal.py moves the live file to `.1` past MAX_BYTES, and this read
 * only the live file. On 18 Dec 2026 the rig's journal rolled at 18:19 in the
 * middle of a shift: the offers page said "3 offers" for a day of driving,
 * Today and every range before it lost everything older than the roll, and
 * nothing was gone — it was all in `.1`, unread (AUDITS.md's "The order
 * record's reach is the journal's"). So `.1` is read in front of the live
 * file until its last row is ARCHIVE_REACH_MS old: the thirty-day window,
 * the busiest range a page asks for by default, crosses a roll for at most
 * that long, and after it the parse is the live file's alone again, as it
 * was. The worst case is the archive plus a month of live file, about
 * 64MB + 25MB, against the 64MB the rig parsed every day before the roll.
 * `.2` and older are not read: a year of driving is the NucBox copy's job,
 * which server.js there appends and never rolls. Lite reads the live file
 * only — a Zero has no offers page and no memory for 64MB it will not show. */
var ARCHIVE_REACH_MS = 31 * 86400000;
var archiveCache = null;
function readArchive(done) {
  if (LITE) return done([], 0);
  var file = JOURNAL_PATH + '.1';
  fs.stat(file, function (statErr, st) {
    // No archive, or one that will not stat: the live file is still the
    // answer. An unreadable archive never takes the offers page down with it.
    if (statErr || Date.now() - st.mtimeMs > ARCHIVE_REACH_MS) { archiveCache = null; return done([], 0); }
    var c = archiveCache;
    if (c && c.ino === st.ino && c.size === st.size && c.mtime === st.mtimeMs) return done(c.rows, c.torn);
    fs.readFile(file, function (readErr, buf) {
      if (readErr) { archiveCache = null; return done([], 0); }
      var rows = [], torn = { n: 0 };
      // An archive is finished: its last line is whole, or it never will be,
      // and either way it is counted as torn rather than held as pending.
      parseLines(buf.toString('utf8'), rows, torn);
      archiveCache = { ino: st.ino, size: st.size, mtime: st.mtimeMs, rows: rows, torn: torn.n };
      done(rows, torn.n);
    });
  });
}

function readJournalNow(done) {
  readLiveNow(function (rows, err, torn) {
    if (!rows) return done(rows, err, torn);
    readArchive(function (older, olderTorn) {
      // A new array: neither cache's own is ever handed out to be pushed on.
      done(older.length ? older.concat(rows) : rows, err, (torn || 0) + olderTorn);
    });
  });
}

function readLiveNow(done) {
  fs.stat(JOURNAL_PATH, function (statErr, st) {
    if (statErr) {
      journalCache = null;
      // Nothing recorded yet is not an error. Anything else is.
      return done(statErr.code === 'ENOENT' ? [] : null, statErr);
    }
    var c = journalCache;
    if (c && c.ino === st.ino && c.size === st.size && c.mtime === st.mtimeMs) {
      return done(c.rows, null, c.torn || 0);
    }
    var grew = c && c.ino === st.ino && st.size > c.size && st.mtimeMs >= c.mtime;
    // Same inode and larger is not proof of an append. `cp backup journal`
    // rewrites the file in place, keeps the inode, and can leave it larger —
    // and a tail read from the old offset would then bolt the middle of one
    // file onto the rows of another. So the last complete line that was
    // parsed is kept, read again first, and if it is no longer there this is
    // not the file that was parsed, and it is read from the start.
    //
    // The whole line, not its last few bytes. The first version kept sixty-
    // four and a rewrite sailed through it: every row this program writes
    // ENDS in the same fixed fields — `"whole": true, "settled": true, ...}`
    // — and differs at its start, where the id and the timestamp are. A test
    // fixture with the same shape produced three offers where there were two.
    var mark = grew ? c.mark : Buffer.alloc(0);
    var from = grew ? c.offset - mark.length : 0;
    fs.open(JOURNAL_PATH, 'r', function (openErr, fd) {
      if (openErr) {
        journalCache = null;
        return done(openErr.code === 'ENOENT' ? [] : null, openErr);
      }
      var want = Math.max(0, st.size - from);
      var buf = Buffer.alloc(want);
      fs.read(fd, buf, 0, want, from, function (readErr, n) {
        fs.close(fd, function () {});
        if (readErr) { journalCache = null; return done(null, readErr); }
        buf = buf.slice(0, n);
        if (grew) {
          if (!buf.slice(0, mark.length).equals(mark)) {
            journalCache = null;
            // ...and not readJournal: this call already owns the queue, so
            // going back through the front door would park it behind itself.
            return readLiveNow(done);
          }
          buf = buf.slice(mark.length);
        }
        // A COPY of the cached rows, never the cached array itself. Two
        // reads in flight after one append both start from the same cache,
        // and pushing onto its array from both left every new row in it
        // twice for the rest of the process: the offers page's tally
        // doubled, a pairing listed twice, /api/journal/newest reporting
        // more rows than the file held — which is the number sync.py
        // reconciles against. Measured: three concurrent reads after two
        // appended rows left `have` at 9 for a file of 5 lines. Each reader
        // builds its own array now and whichever finishes last stores a
        // correct one. The mid-write line is taken back at the same time.
        var rows = grew ? c.rows.slice(0, c.rows.length - (c.pending || 0)) : [];
        var cut = buf.lastIndexOf(10);                      // the last newline
        // Counted on the COMPLETE lines only, and that distinction is the whole
        // of the rule. A line with no newline after it is not torn, it is the
        // row being written right now — the scanner appends while this reads —
        // and counting it would report a fault on every busy shift. It becomes
        // a complete line on the next append either way: journal.py starts a
        // fresh line when the last one never finished, so a stub left by a
        // power cut is terminated before the next row goes on, and it is
        // counted here the moment it is.
        var torn = { n: grew ? (c.torn || 0) : 0 };
        parseLines(buf.slice(0, cut + 1).toString('utf8'), rows, torn);
        var pending = parseLines(buf.slice(cut + 1).toString('utf8'), rows, null);
        // The last complete line, newline included: everything after the
        // newline before it. `mark` is at least the previous last line, so
        // the new one is entirely in hand even when this read added no
        // newline at all.
        var whole = Buffer.concat([mark, buf.slice(0, cut + 1)]);
        var prev = whole.length > 1 ? whole.lastIndexOf(10, whole.length - 2) : -1;
        journalCache = { ino: st.ino, size: st.size, mtime: st.mtimeMs,
                         offset: from + mark.length + cut + 1, pending: pending,
                         mark: whole.slice(prev + 1),
                         torn: torn.n,
                         rows: rows };
        done(rows, null, torn.n);
      });
    });
  });
}

// 1 Jan 2025. Below this a timestamp is not a moment, it is a Pi that has not
// heard from NTP yet: the board has no real-time clock, boots in 1970 and jumps
// when the network arrives, and its systemd unit is ordered After=multi-user
// only — so it genuinely can record offers before its clock is right.
// scan_pi.py holds the same number for the same reason and will not judge a
// delivery deadline below it.
//
// Those rows are stamped 1970 on disk forever. They cannot fall inside any
// day window, so a shift figure has to either lie about them or say how many it
// could not place. It says.
var CLOCK_BELIEVABLE_AFTER = 1735689600000;
/* ...overridable, for one reason: the branch that asks whether THIS machine's
 * clock is set is otherwise unreachable from a test, because a suite cannot
 * move the system clock. That branch is not decoration — without it, a ceiling
 * taken off an unset clock answers `newest: 0` and loses more than the fault it
 * guards. An unreachable guard is how this session found a stuck outline going
 * unreported for a whole shift, so this one gets a seam.
 *
 * Same shape as SCREENING_MS and HOLD_GRACE_MS. Validated, and the default is
 * untouched: a value that is not a positive number is ignored rather than
 * believed, because a typo here would silently move what counts as a moment. */
var _clockAfterEnv = Number(process.env.CLOCK_BELIEVABLE_AFTER);
if (isFinite(_clockAfterEnv) && _clockAfterEnv > 0) {
  CLOCK_BELIEVABLE_AFTER = _clockAfterEnv;
}

/* ...and the other end of believable: 1 Jan 2100.
 *
 * A row can carry a moment that never happened. journal-client.js stamps `at`
 * from the phone's own Date.now(), and a phone with a wrong clock — or a
 * corrupted row — lands whatever it says in the append-only journal, which
 * nothing can go back and edit. This file already knows it: three places clamp
 * an incoming `since` against this exact number and call it "an epoch-ms moment
 * in this century", and one of them was written after a row stamped 1e20 took
 * the whole server down from inside a file callback.
 *
 * Named here because it was written out four times and the place that needed it
 * most did not have it — see /api/journal/newest. ...and then the number went
 * on being written out by hand beside the name: six clamps on `since` and
 * `until` (/api/journal and its CSV, /api/journal/notes, /api/trends,
 * /api/today, /api/earnings) until the server review (Nov 2026). Every one
 * says the name now, and rpi/test_lint.py holds the number to this line. */
var CLOCK_BELIEVABLE_UNTIL = 4102444800000;

/* ...and how far ahead of THIS machine's own clock a row may be stamped.
 *
 * The ceiling above refuses the year 5138, which is what a corrupted row looks
 * like. It does not refuse what a WRONG CLOCK looks like, and that is the
 * common case: journal-client.js stamps `at` from the phone's own Date.now(),
 * so a phone a month fast lands a row a month ahead — comfortably inside this
 * century, comfortably past 1 Jan 2100's reach.
 *
 * That one row stops the backup. /api/journal/newest answers with it, sync.py
 * sets `floor = newest - 1h`, and from that tick no real offer is ever at or
 * above the floor again. Measured against the real server: a rig journal of 40
 * offers plus one row stamped now+45 days, then six ordinary ticks with five
 * offers appended before each — rig 71 rows, copy 41, 30 missing, exit 0,
 * .synced stamp refreshed, doctor green. Every row written after the poison
 * landed, and silent at every step, which is exactly the failure the paragraph
 * at /api/journal/newest already describes for the 1e20 case. The ceiling added
 * for that one was set too far out to catch this one. */
var CLOCK_AHEAD_SLACK = 24 * 60 * 60 * 1000;

/* The newest moment a row may claim, asked of this machine's own clock.
 *
 * Guarded on whether that clock is worth asking. This same file runs on the Pi,
 * which has no RTC and boots in 1970 until NTP arrives — CLOCK_BELIEVABLE_AFTER
 * above exists for exactly that. A ceiling taken off an unset clock would put
 * EVERY row above it and answer `newest: 0`, which loses far more than the
 * fault being fixed: measured on a 1,225-row journal, 606 offers silently
 * dropped in the default configuration with no poison row present at all.
 *
 * So when the clock cannot be trusted, fall back to the fixed ceiling. That is
 * no better than today and no worse, and today does not lose anything here. */
function futureCeiling() {
  return Date.now() >= CLOCK_BELIEVABLE_AFTER
    ? Math.min(CLOCK_BELIEVABLE_UNTIL, Date.now() + CLOCK_AHEAD_SLACK)
    : CLOCK_BELIEVABLE_UNTIL;
}

// The value below which a given share of offers fall, interpolated between the
// two straddling samples. A byte-for-byte port of journal.html's percentile()
// on purpose: the driving screen and the offers page must not be able to print
// different medians for the same day, and two implementations that round
// differently would do exactly that on an even-sized window.
function percentileOf(sorted, share) {
  if (!sorted.length) return null;
  if (sorted.length === 1) return sorted[0];
  var pos = share * (sorted.length - 1);
  var low = Math.floor(pos), high = Math.ceil(pos);
  return sorted[low] + (sorted[high] - sorted[low]) * (pos - low);
}

/* The window over folded offers: one rule for every answer that lists or
 * counts them — /api/journal, /api/today (shiftSummary), /api/trends and
 * the Gold card.
 *
 * It was written out in each, and they had drifted (the server review, Nov
 * 2026). /api/journal took `(r.at || 0)`, so a row with no `at` was a row
 * from before the clock and was counted as one; shiftSummary asked
 * `typeof`/`isFinite` and dropped such a row WITHOUT counting it; trendsOut
 * and goldAnswer kept a third and fourth copy. So the offers page said "1
 * offer from before the clock was set" and the driving screen said nothing,
 * for one row with `at: null` in one file.
 *
 * `kept`: the offers in the window, hidden ones included (/api/journal can
 * list them by name; every other caller drops them, shownOffers). `hidden`:
 * how many of `kept` are. `beforeClock`: offers with no usable moment — no
 * `at`, a null, a non-number, or one before CLOCK_BELIEVABLE_AFTER — in no
 * window by construction, counted so the driver is told they exist, and a
 * hidden one not counted, as both pages already agreed. `floor` 0 is All. */
function windowOffers(offers, floor) {
  var kept = [], beforeClock = 0, hidden = 0;
  (offers || []).forEach(function (o) {
    var at = (typeof o.at === 'number' && isFinite(o.at)) ? o.at : null;
    if (at === null || at < CLOCK_BELIEVABLE_AFTER) {
      if (!o.hidden) beforeClock += 1;
      return;
    }
    if (floor && at < floor) return;
    if (o.hidden) hidden += 1;
    kept.push(o);
  });
  return { kept: kept, beforeClock: beforeClock, hidden: hidden };
}

// ...and the ones the driver has not hidden.
function shownOffers(offers) {
  return offers.filter(function (o) { return !o.hidden; });
}

// What one shift adds up to, over rows the journal has already been read into.
//
// Every figure here comes off ONE filtered set, which is the rule journal.html
// learned the hard way: its median already excluded the rows it set aside and
// the money beside it did not, so a day carrying two misread payouts announced
// two and a half thousand dollars offered next to a median of thirteen.
// Figures on one line that disagree about what they are counting are worse
// than one figure.
//
// `counted` is journal.html's counted() — Advice.trustworthy plus a rate to
// draw — and nothing else. The isFinite is belt over braces: JSON cannot carry
// a NaN, so it can never change the answer for a row that came off disk, and
// it keeps the median's arithmetic from being handed one if a caller ever
// builds rows some other way.
function shiftSummary(rows, since) {
  /* Windowed for the same reason the offers page is, and by the same rule.
     This folded the whole journal and then kept the rows at or after `since` —
     so the driving screen, which asks about the shift in progress and nothing
     else, paid for every offer the rig has ever read, on a poll, on the loop
     that also feeds the camera panel.
     `early` still counts, because rowsFor keeps every pre-clock row on purpose:
     a Pi boots in 1970 and those rows are in no window by construction, and
     this figure is how the driver is told they exist. */
  var w = windowOffers(latestPerOffer(rows, since), since);
  var early = w.beforeClock;
  // A row the driver hid is not an offer they were made — the test card
  // presented to check the rig is not a job. /api/journal drops these before
  // the offers page ever sees them, so a hidden row is in neither its count
  // nor its set-aside figure, and this has to drop them too. Left in, they
  // landed in BOTH: counted as an offer, then rejected by trustworthy and
  // reported as one the scanner had set aside. The driving screen said "6
  // offers · 2 set aside" where the offers page said "5 offers (1 set
  // aside)" for the same day, and blamed the reader for an exclusion the
  // driver had made.
  var window = shownOffers(w.kept);
  var counted = window.filter(function (o) {
    return Advice.trustworthy(o)
      && typeof o.perHour === 'number' && isFinite(o.perHour);
  });
  var rates = counted.map(function (o) { return o.perHour; })
    .sort(function (a, b) { return a - b; });
  // What was taken: each job once. A card offered again at a new pay and
  // ticked again is one job (the fold's supersededBy, off the replaced drop
  // row); only the newest card of the chain is counted, and only while that
  // card is itself still taken, so a ✓ withdrawn from the second card leaves
  // the first counted. Its pay is the pay the job was finally taken at.
  var takenIds = {};
  counted.forEach(function (o) { if (o.accepted === true) takenIds[o.id] = true; });
  var taken = counted.filter(function (o) {
    return o.accepted && !(o.supersededBy && takenIds[o.supersededBy]);
  });
  return {
    // Offers, not readings. latestPerOffer folds the four-to-fourteen readings
    // one card produces down to the one row that card became — counting rows
    // would make a single offer look like a busy afternoon.
    offers: window.length,
    counted: counted.length,
    // Named rather than dropped. A row vanishing from a figure with nothing
    // saying so is the failure this project keeps writing sections about.
    setAside: window.length - counted.length,
    // Counted FIRST, then accepted — the same order journal.html uses. Taking
    // it off the raw window instead would put a bigger number on the driving
    // screen than the offers page shows for the same day. ONE DIFFERENCE
    // until journal.html reads it too: a card superseded by its own re-offer,
    // both ticked, is one take here and still two in the offers page's
    // counted/netTotal (its own package; this one fixed the driving screen).
    took: taken.length,
    // ...and what those were worth, net, off the SAME rows the count comes
    // from. journal.html's netTotal, line for line: pay less the running cost
    // the row itself recorded, and the cost carried separately so the panel
    // can say "after costs" only when something was actually taken off. The
    // driving screen said "took 3" all shift and never what the three were
    // worth, which is the one number a driver wants at nine at night.
    earned: taken
      .reduce(function (t, o) {
        var c = (typeof o.cost === 'number' && isFinite(o.cost)) ? o.cost : 0;
        return t + (o.pay || 0) - c;
      }, 0),
    earnedCost: taken
      .reduce(function (t, o) {
        return t + ((typeof o.cost === 'number' && isFinite(o.cost)) ? o.cost : 0);
      }, 0),
    median: percentileOf(rates, 0.5),
    beforeClock: early
  };
}

// One answer, kept until the journal changes underneath it.
//
// The parse is synchronous once the file is in hand — split, then a JSON.parse
// per line — and it runs on the event loop that also drives the 12ms MJPEG tick
// and touches the file telling the scanner somebody is watching. The live file
// reaches 64MB before it rolls — at most about twelve weeks at the 5.7MB a
// week rpi/journal.py's WEEK_BYTES measures — and a third of that in real
// rows, 22.4MB, parses in 64-223ms on the development container (see
// parseLines' caller above) and more on a Pi 4, so a page that asks
// repeatedly cannot be paying that every time. /api/journal/newest already sets the house budget for a journal-reading
// GET at "every few minutes"; this keeps to it and then some.
//
// Keyed on SIZE as well as mtime because the file is append-only apart from the
// 64MB roll, so size is monotonic where mtime granularity is not guaranteed.
// The cached value is the finished summary. The parsed rows have a cache of
// their own now, in readJournal, and latestPerOffer copies every row it
// writes `hidden` or `accepted` onto — so this one stays a cache of the
// answer, keyed the same way, and does not reach into the other.
var shiftCache = null;

function todaySummary(since, done, failed) {
  // Whether this machine's own clock can be believed at all. The browser cannot
  // check it — the browser's clock is fine, it is the rig's that is not — and
  // every figure below is a window on a timeline the rig may not yet know it is
  // on.
  //
  // Answered fresh on every request and deliberately NOT part of what is
  // cached. It changes on its own, without the journal changing: a rig that
  // boots, is looked at, and only then hears from NTP would otherwise keep
  // serving "waiting for the clock" out of the cache until the next offer was
  // written — through the whole first part of a shift, on a rig that by then
  // knew perfectly well what day it was.
  var clockSet = Date.now() >= CLOCK_BELIEVABLE_AFTER;
  var answered = function (answer) {
    // A shallow copy, because the cached object outlives this request and is
    // handed to the next one. Writing the flag onto it would work today and
    // become a shared-state bug the moment anything else is stamped per
    // request.
    var out = {};
    Object.keys(answer).forEach(function (k) { out[k] = answer[k]; });
    out.clockSet = clockSet;
    // Answered fresh for the same reason, and found by the check that covers
    // it: this depends on the SIBLING's mtime and on `since`, neither of which
    // is the journal file the cache is keyed on. Cached, a roll that happened
    // while journal.jsonl itself did not change was served the previous
    // answer's `false` — the one state it exists to report, reported wrong.
    // The stat only runs when there are no offers to report anyway.
    out.rolled = false;
    if (!out.offers && !out.unreadable) {
      try {
        out.rolled = fs.statSync(JOURNAL_PATH + '.1').mtimeMs >= since;
      } catch (e) { /* no sibling: this journal has never rolled */ }
    }
    done(out);
  };
  fs.stat(JOURNAL_PATH, function (statErr, st) {
    var size = st ? st.size : -1;
    var stamp = st ? st.mtimeMs : -1;
    if (shiftCache && shiftCache.size === size && shiftCache.stamp === stamp
        && shiftCache.since === since) {
      return answered(shiftCache.answer);
    }
    readJournal(function (rows, readErr) {
      // Empty and unreadable are different answers and the page says different
      // things about them. readJournal answers [] for a journal that is not
      // there yet and null for one that is there and could not be read.
      var answer;
      if (!rows) {
        answer = { unreadable: (readErr && readErr.code) || 'unknown' };
      } else {
        answer = shiftSummary(rows, since);
        answer.unreadable = null;
        // A journal that just rolled past 64MB is empty for the same reason a
        // brand new one is, and the difference matters: without this the panel
        // says "no offers yet" at eleven at night. Nothing here reads the .1
        // sibling — that is a bigger change than a status line — but it can at
        // least decline to claim the day was quiet.
        //
        // "A sibling exists" is NOT the test. journal.py rolls with os.replace
        // and nothing ever removes the .1, so one roll makes that true forever
        // and every quiet morning afterwards would announce a roll that
        // happened months ago — which is a worse lie than the one this is here
        // to prevent. What makes it this shift's business is the roll having
        // happened inside this window.

      }
      // An unreadable journal is not cached. It is a transient the next request
      // may not hit, and keying it on a size and mtime that did not change
      // would hold the failure up until the file did.
      //
      // ...and an answer is kept under the size and mtime of the file ITS rows
      // were read from, which is not the stat above (the server review's
      // second round, Nov 2026). readJournal may hand back a read that was
      // already in flight, begun before that stat — an offer appended between
      // the two is in the stat and not in the rows — and keyed on the stat,
      // the answer one offer short was served from the cache until the next
      // append moved the file again. Measured over a slow card: a poll that
      // joined the offers page's read said 2 offers, and the same poll a
      // second later, with nothing appended, still said 2 where an uncached
      // `since` said 3. journalCache records what was read; when these rows
      // are its rows its size and mtime describe them exactly, and anything
      // else (a cache dropped by a failed read) is answered and not kept.
      var c = journalCache;
      if (rows && c && c.rows === rows) {
        shiftCache = { size: c.size, stamp: c.mtime, since: since, answer: answer };
      }
      answered(answer);
    }, failed);
  });
}

function toCsv(offers) {
  var lines = [CSV_COLUMNS.concat(['when']).join(',')];
  offers.forEach(function (r) {
    var cells = CSV_COLUMNS.map(function (k) {
      var v = r[k];
      if (v === null || v === undefined) return '';
      if (typeof v === 'boolean') return v ? '1' : '0';
      if (typeof v === 'number') return String(v);
      // A list — the places an offer went — as one cell. Semicolons, because
      // the separator here is a comma and an address is full of them.
      // A list — the places an offer went, or every frame's reading of it — as
      // one cell. Semicolons for addresses, because the separator here is a
      // comma and an address is full of them; pipes for readings, because a
      // mangled card is full of semicolons too.
      // `scans` as JSON, everything else joined for a spreadsheet to read.
      //
      // The separator used to be " | " and the frames are OCR of a phone
      // screen: this project's own comments record that the card's icon row
      // and its dividers both come back as pipes, and `trim_place` cuts at the
      // first one for exactly that reason. So the column added to make the
      // frames analysable was splitting 19% of its own rows mid-frame -
      // measured on the first export that carried it, 57 of 296.
      //
      // JSON has no such collision: the quoting below already handles commas
      // and quotes, and a reader gets the frames back exactly as the rig saw
      // them. The other list columns keep the readable join - `places` is two
      // or three short strings a person reads in a cell, not something parsed
      // back.
      if (Array.isArray(v)) v = k === 'scans' ? JSON.stringify(v) : v.join('; ');
      // `text` the same way, and for a reason measured on this driver's own
      // export rather than argued about.
      //
      // It is what the reader read, line breaks and all, because the line
      // breaks are the part a later question is most likely to need. Put in a
      // cell raw and quoted, that is legal CSV — a quoted field may contain
      // newlines, every proper reader handles it, and the 104 records in that
      // export all have their 37 cells. It is also 2076 physical lines for 104
      // offers, 103 of the 104 spanning more than one. `wc -l` says 2075
      // offers. head, grep, a five-line script and any importer that splits on
      // newlines all say something different from the truth, and none of them
      // says it is guessing.
      //
      // JSON has the property wanted here: the text round-trips exactly, and
      // one record is one line. `scans` is already encoded this way, two lines
      // up, for the neighbouring version of the same problem.
      if (k === 'text' && typeof v === 'string') v = JSON.stringify(v);
      return '"' + String(v).replace(/"/g, '""') + '"';
    });
    // A second, human-readable stamp. A spreadsheet will not turn epoch
    // milliseconds into a date on its own, and the whole point of exporting is
    // to ask when things happened.
    // Defensively, because `new Date(x).toISOString()` throws rather than
    // returning anything for a value it cannot represent — and `r.at || 0` only
    // catches the falsy ones. A row stamped 1e20 sailed through that guard and
    // through the day filter and then took the whole server down from inside an
    // fs callback, where no request-level try/catch can reach it.
    var when = new Date(r.at || 0);
    cells.push('"' + (isFinite(when.getTime()) ? when.toISOString() : '') + '"');
    lines.push(cells.join(','));
  });
  return lines.join('\n') + '\n';
}

/* The last night's update, as tools/autoupdate.sh left it in
 * rpi/update-status.json (gitignored): the outcome in a few words and how
 * long ago, or null when no update has run here. Display only — no control
 * rides on it (the driving bar keeps its six), and nothing here acts on it.
 * Read again only when the file's mtime moves, and its mtime asked at most
 * every UPDATE_STAT_MS, so a panel polling /api/status costs one stat in ten
 * seconds. Its age, not its time, by this file's rule for every moment it
 * hands out; the time is this machine's own, which the script wrote it on. */
// UPDATE_STATUS moves it, as the script's STATUS_FILE does (the tests).
var UPDATE_STATUS_PATH = process.env.UPDATE_STATUS || path.join(ROOT, 'rpi', 'update-status.json');
var UPDATE_STAT_MS = 10 * 1000;
var updateSeen = { askedAt: 0, mtime: -1, value: null };
function updateStatusOut(now) {
  if (now - updateSeen.askedAt >= UPDATE_STAT_MS || now < updateSeen.askedAt) {
    updateSeen.askedAt = now;
    var mtime = -1;
    try { mtime = fs.statSync(UPDATE_STATUS_PATH).mtimeMs; } catch (e) { mtime = -1; }
    if (mtime !== updateSeen.mtime) {
      updateSeen.mtime = mtime;
      updateSeen.value = null;
      if (mtime >= 0) {
        try {
          var s = JSON.parse(fs.readFileSync(UPDATE_STATUS_PATH, 'utf8'));
          if (s && typeof s === 'object' && typeof s.outcome === 'string') {
            updateSeen.value = { outcome: s.outcome, words: typeof s.words === 'string' ? s.words : s.outcome,
                                 atMs: typeof s.atMs === 'number' ? s.atMs : null,
                                 from: s.from || null, to: s.to || null,
                                 // Installers an update changed and nobody has re-run
                                 // yet (tools/autoupdate.sh keeps them until each
                                 // unit is rewritten): their names, or none.
                                 installers: s.installers && typeof s.installers === 'object'
                                   ? Object.keys(s.installers).sort() : [] };
          }
        } catch (e) { updateSeen.value = null; }
      }
    }
  }
  var v = updateSeen.value;
  if (!v) return null;
  return { outcome: v.outcome, words: v.words, from: v.from, to: v.to, installers: v.installers,
           ageMs: v.atMs === null ? null : Math.max(0, now - v.atMs) };
}

/* What /api/status answers, as an object rather than as a response.
 *
 * Its own function because two things now ask it the same question: the
 * endpoint, and 📷 Snap, which keeps what the endpoint would have said at the
 * moment of the press as status.json beside the picture of the panel. Two
 * copies of this object would be two answers to "what was on the rig when
 * this was taken" free to drift apart, and the whole use of a snap is that
 * it can be held up against the screen it came from. */
function statusNow() {
  return {
    scanner: {
      enabled: scannerEnabled(),
      calibrated: calibrated(),
      phase: scanner.phase,
      running: !!scanner.proc,
      restarts: scanner.restarts,
      // ...and how many times it has fallen over ALL EVENING, which the
      // number above deliberately does not say.
      //
      // `restarts` is a backoff ladder and resets after any run longer than
      // HEALTHY_RUN_MS, which is right for a backoff and wrong for a record:
      // a rig that hit four unrelated hiccups across a shift, each time
      // coming back and running for minutes, answered this endpoint with
      // `restarts: 0`. Nothing anywhere said the camera had gone down at
      // all.
      //
      // This tally was already being kept for exactly that and was read by
      // nothing. Same argument as `wedged` below, which the comment there
      // states: "a lifetime tally, deliberately not cleared when the
      // replacement starts: it is the only trace a wedge leaves".
      fell: scanner.lifetimeRestarts || 0,
      // Times it was killed for going quiet while still running, as opposed
      // to times it fell over on its own. The two have different causes and
      // a count that merges them explains neither.
      wedged: scanner.wedged || 0,
      // The sightings the scanner has sent, by screen type (countSighting),
      // and only the counts: the lines themselves go nowhere.
      screens: Object.assign({}, scanner.screens),
      // A successful restart clears `error`, as it should — there is no
      // current problem. This is what is left to say a camera went quiet at
      // all, which is the difference between "it is fine now" and "it is fine
      // now for the third time this evening".
      wedgedAt: scanner.wedgedAt || null,
      startedAt: scanner.started,
      // What went wrong with this process — it could not start, could not be
      // attached to, went quiet, or exited — and never what a working one
      // printed.
      error: scanner.error,
      // ...and what it has printed: the last lines of its stderr, which on a
      // running rig are libraries talking. See `stderr` where `scanner` is
      // built for why the two are not one field.
      stderr: scanner.stderr
    },
    // A copy re-stacked against the hold as it is NOW, exactly as the
    // event stream's replay does. broadcast() stacks the stored reading
    // itself, so served raw it carried the pair line computed at read
    // time: press Drop and reload, and the panel showed "+ $25–50/hr with
    // the one you have" under the verdict while the Drop button beside it
    // was hidden because nothing was held.
    last: scanner.last ? withStack(Object.assign({}, scanner.last), Date.now()) : null,
    // How old those two are, in milliseconds, measured entirely on this
    // machine's clock.
    //
    // Ages rather than timestamps, and for the reason live.html already
    // documents about `at`: a Pi has no real-time clock, so it boots in 1970
    // and jumps when the network arrives. Handing a browser one machine's
    // absolute time to subtract from another's is how "12 seconds old"
    // became "fifty-six years old", and worse, how a negative age never
    // tripped the stale test at all. A duration has no origin to disagree
    // about.
    //
    // Without these the page seeded a verdict from here and started its own
    // staleness clock at zero, so opening the dashboard against a rig that
    // died an hour ago painted that offer's ACCEPT at full confidence: 12
    // seconds before it dimmed, 20 before anything said "last read ... ago".
    // The last offer written to the journal, and how long ago — the same
    // duration-not-timestamp rule as everything else here.
    offer: scanner.offer || null,
    offerAgeMs: scanner.offerAt ? Math.max(0, Date.now() - scanner.offerAt) : null,
    // The order in the car, so a panel opened or reloaded mid-delivery knows
    // there is one. An age rather than a timestamp, like everything else
    // here: the two machines' clocks are not the same clock.
    holding: (function () {
      var h = holding(Date.now());
      return h ? Object.assign({ pay: h.pay, minutes: h.minutes, holdId: holdIdOf(h),
                   // ...and its app, for the offers page's In car list.
                   app: h.app || null,
                   // ...who pinned it ('server', 'place', or null for Map
                   // view) is heldEndState's `endBy`, merged in below with
                   // the rest of the GPS drop's state — pinned, arrived, and
                   // why not armed.
                   // ...and the place the phone printed for its stop, which
                   // the end is searched by when its door is not on the
                   // NucBox (searchHeldPlace).
                   place: placeOf(h),
                   // ...and, when this server found the door by asking again
                   // with the street's type word left out (doorChain),
                   // the street it asked: "1830 <Name> Creek SW" for a door
                   // printed "...Creek Cts SW". Null otherwise.
                   endAsked: (function () {
                     var pin = heldEndPin(h);
                     return pin && pin.asked ? pin.asked : null;
                   }()),
                   // ...and how many of its pickups the guard holds, from Map
                   // view or this server's search (keepPickupPin), merged
                   // in below: pickupsPinned, pickupsHow, pickupsWhy
                   // (pickupState).
                   // Where it ends, and whether that came off the card or
                   // off a scan of the screen after the accept. The panel
                   // needs the difference: a card-derived dropoff is a
                   // cross-street, a scanned one is a full address, and the
                   // button that asks for one should stop offering itself
                   // once it has been answered.
                   dropoff: h.dropoff || null,
                   dropoffScanned: !!h.dropoffScanned,
                   // ...and where each of its ends came from: the assembler's
                   // `fields`, {value, from, conf, at, screen} each. See
                   // Assemble.fieldsOf, which makes them for a hold restored
                   // from a file written before they existed.
                   fields: Assemble.fieldsOf(h),
                   // ...and the planner pages it is still waiting on.
                   pending: Assemble.pending(assembly),
                   // ...and the Trip Planner's stops, when ⌖ read one while
                   // this order was in the car, with the scanner's reason for
                   // filing none of them as its end: {stops, unfiled}. Kept
                   // as long as the panel keeps them, which is shorter than
                   // the scanned destination beside it — see forgetPlanner.
                   planner: h.planner || null,
                   // ...and a batched trip (Assemble.batchPlan): `batch`, its
                   // doors {line, name, expectedBy, key} in `drops` — the end
                   // above is the last of them — or, with none, why the
                   // planner's dropoffs were not taken for one (`batchWhy`:
                   // 'address', 'an add-on'; null when no list of two
                   // dropoffs was seen).
                   batch: batchDrops(h) !== null,
                   drops: batchDrops(h) !== null ? h.drops : null,
                   batchWhy: batchDrops(h) !== null ? null
                     : Assemble.batchWhy(assembly, h),
                   // ...and its card's fix and size, for Map view's check of
                   // where it ends. See cardOf.
                   card: h.card || null,
                   heldMs: Math.max(0, Date.now() - h.acceptedAt) },
                   // ...and 'offers' when the offers page's ✓ took it
                   // (offersTickHolds); absent for the panel's Took.
                   h.tookOn ? { tookOn: h.tookOn } : {},
                   // endPinned, arrived, endWhy: see heldEndState.
                   heldEndState(h), pickupState(h)) : null;
    }()),
    // Every order in the car and the addresses waiting for an owner, while
    // carrying two is on (ordersForPanel); and whether it is.
    carryTwo: carryTwo(),
    // Whether each NucBox service set is answering (nbxHealthOut).
    nucbox: nbxHealthOut(),
    // ...and the whole of it out of reach for NBX_OFF_MS or more, or null
    // (nbxOffOut): since when, which services, why, and whether the rig
    // itself appears to have no network (`rigOffline`, ENETUNREACH only).
    nucboxOff: nbxOffOut(Date.now()),
    orders: carryingTwo(Date.now()) ? ordersForPanel(Date.now()) : undefined,
    unowned: carryingTwo(Date.now()) ? Assemble.unowned(assembly) : undefined,
    // ...and the chooser, if one is open (openChooser).
    chooser: chooserForPanel(Date.now()),
    lastAgeMs: (scanner.last && typeof scanner.last.at === 'number')
      ? Math.max(0, Date.now() - scanner.last.at) : null,
    heardAgeMs: scanner.heardAt
      ? Math.max(0, Date.now() - scanner.heardAt) : null,
    // The last heartbeat, as the scanner sent it: the GPS's state and the
    // age of its newest fix, the Pi's temperature and throttling with the
    // reason for either one that could not be read, whether the heat guard
    // is putting off the reads nobody pressed for, and the five notices
    // that already rode it. Without this every one of them was on the event
    // stream and nowhere else, so the status link — the one place a person
    // diagnosing a rig is sent — could not say whether the GPS had a fix or
    // the Pi was throttling.
    //
    // Its age rather than the `at` this server stamped it with on arrival:
    // the same duration-not-timestamp rule as everything above, because
    // whatever reads this does not share this machine's clock. Cleared with
    // the process, because every word in it is about that process.
    beat: (function () {
      if (!scanner.beat) return null;
      var b = Object.assign({}, scanner.beat);
      var at = b.at;
      delete b.at;
      delete b.alive;
      b.ageMs = Math.max(0, Date.now() - at);
      return b;
    }()),
    status: scanner.status,
    // How many phone-view streams this server is sending now (mjpegClients):
    // on the car's one display, more than one is a second panel. The owner's
    // rig, 10 Dec 2026: the kiosk and the usual Chromium both showed
    // live.html, both decoded the 30 fps view, and reads slowed from about
    // 1.5 s to about 2.4 s with nothing anywhere saying a second browser was
    // open. lite/kiosk.sh now stays shut when it sees one at boot; this is
    // what shows one opened after it. A count, not who: a phone aiming the
    // camera is one too, and the panel's fallback to single frames is none.
    viewers: mjpegClients,
    // How long this server process has been up. tools/autoupdate.sh holds a
    // restart to it: an answer from a process older than the restart is the
    // old code still answering, not the new code saying it is well, and one
    // younger than the settle is a server that fell over and was restarted.
    upMs: Math.round(process.uptime() * 1000),
    // ...and what the last night's update did (updateStatusOut).
    update: updateStatusOut(Date.now()),
    // ...and which build this process loaded (BUILD_ID), which an open panel
    // compares with the one it came from (build-watch.js). Asked again by
    // each panel whenever its stream comes back, which a restart makes it do.
    build: BUILD_ID
  };
}

/* ---------- 📷 Snap, the richer kind: EXPERIMENTAL ---------------------------
 *
 * The owner, 31 Oct 2026: "Yes add all of them, fast track to experimental."
 * Every snap also keeps, beside the files below, what this server alone
 * knows at the press (SNAP_EXTRAS, written by keepSnapExtras):
 *
 *   build.json         the commit this server runs (short hash and subject,
 *                      read once at start), when it started and how long the
 *                      machine has been up
 *   held.json          the held list as holding.json stores it, each order's
 *                      owners and clocks (of, afterOf, holdEnds, tripTill,
 *                      afterMate, its pickups' owners), the merged planner,
 *                      and finishing.json's watches
 *   searches.json      what the NucBox was asked for each held order and what
 *                      it said: the end's key, plan and disc (with `also`),
 *                      the last SEARCH_MEMO_ASKS questions and their trimmed
 *                      candidates, the verdict and why, the band's answer —
 *                      and the same for each pickup (searchMemo)
 *   mapwalk.json       Map view's latest settled walk as live.html posted it
 *                      (POST /api/mapwalk, memory only, newest only), or why
 *                      there is none
 *   journal-tail.jsonl the last SNAP_JOURNAL_ROWS rows of the journal
 *   gps.json           the beats' fixes over the last SNAP_RING_MS, one per
 *                      SNAP_RING_EVERY_MS (snapBeatKeep)
 *   health.json        the beats' temperature, throttling, heat guard and
 *                      camera word over the same ten minutes, the `seen`
 *                      rows of that window off the journal tail, and the
 *                      scanner's own counters from reader.json
 *
 * ...and the scanner writes two more beside reader.json (answer_snap in
 * rpi/scan_pi.py): frame.jpg, its newest full-resolution frame, and
 * reads.json, its last ten reads.
 *
 * NONE IS A PART. A snap's `contents` and its line (snapSaid) stay the five
 * parts they were; these are collection, kept in snap.json under `extras` as
 * {file: {saved, bytes} | {saved: false, why}}. One that cannot be written is
 * logged once (snapExtraSaid) and the snap goes on with the rest. Each is
 * capped (SNAP_EXTRA_MAX, frame.jpg its own) so a snap grows by well under
 * 1.5 MB. Local like every file in a snap: snaps/ is in .gitignore, served
 * only by /api/snaps and its bundle, and rpi/sync.py carries none of it. */
var SNAP_EXTRAS = ['build.json', 'held.json', 'searches.json', 'mapwalk.json',
                   'journal-tail.jsonl', 'gps.json', 'health.json'];
var SNAP_SCANNER_EXTRAS = ['frame.jpg', 'reads.json'];
var SNAP_EXTRA_MAX = 200 * 1024;
var SNAP_JOURNAL_ROWS = 50;
var SNAP_JOURNAL_READ = 512 * 1024;
var SNAP_RING_MS = 10 * 60000;
// Settable for the suite, like GPS_DWELL_MS.
var SNAP_RING_EVERY_MS = envNumber('SNAP_RING_EVERY_MS', 5000);
var SEARCH_MEMO_ORDERS = 8;
var SEARCH_MEMO_ASKS = 5;
var SEARCH_MEMO_CANDS = 5;
var SEARCH_MEMO_PICKS = 6;
var MAPWALK_MAX = 32 * 1024;

/* The commit, read once, the first time it is asked (lazily, so nothing at
 * load waits on git); null fields and `why` where git or the checkout is not
 * there. */
var serverStartedAt = Date.now();
var buildRead = null;
function buildInfo() {
  if (!buildRead) {
    buildRead = { commit: null, subject: null };
    // On PATH, and where git lives when a service's PATH does not have it.
    var bins = ['git', '/usr/bin/git', '/usr/local/bin/git'];
    for (var i = 0; i < bins.length && !buildRead.commit; i++) {
      try {
        var out = require('child_process').execFileSync(
          bins[i], ['-C', ROOT, 'log', '-1', '--format=%h%n%s'],
          { timeout: 3000, stdio: ['ignore', 'pipe', 'ignore'], encoding: 'utf8' });
        var two = String(out).split('\n');
        buildRead.commit = two[0] || null;
        buildRead.subject = two[1] || null;
        buildRead.why = buildRead.commit ? undefined : 'git said nothing';
      } catch (e) {
        buildRead.why = 'git could not say: ' + (e.code || e.message);
      }
    }
    if (buildRead.commit) delete buildRead.why;
  }
  return buildRead;
}
/* The build this process serves, stamped once at boot, for /api/status's
 * `build` and the two panels' reload (build-watch.js).
 *
 * Not buildInfo above. That one asks git, lazily, the first time a snap
 * wants it, so a checkout pulled under a running server would be stamped
 * with code the process never loaded; and it spawns. This is read at load
 * from the checkout's own files, which is a few small reads: .git (a folder,
 * or a worktree's "gitdir:" file and its commondir), HEAD, and the ref it
 * names, loose or in packed-refs. The first twelve hex of the commit.
 *
 * No git there (a copy, an SD image made without it): the served pages'
 * names, sizes and mtimes, hashed, so a copy of new files still reads as a
 * new build. Neither readable: null, which every page reads as nothing to
 * compare — never a reload. */
function gitCommitAt(root) {
  try {
    var dotgit = path.join(root, '.git');
    var gitdir = dotgit;
    if (fs.statSync(dotgit).isFile()) {
      var gm = /^gitdir:\s*(.+?)\s*$/m.exec(fs.readFileSync(dotgit, 'utf8'));
      if (!gm) return null;
      gitdir = path.resolve(root, gm[1]);
    }
    var common = gitdir;
    try {
      common = path.resolve(gitdir, fs.readFileSync(path.join(gitdir, 'commondir'), 'utf8').trim());
    } catch (e) { /* an ordinary checkout: no commondir */ }
    var head = fs.readFileSync(path.join(gitdir, 'HEAD'), 'utf8').trim();
    var ref = /^ref:\s*(refs\/[^\s]+)$/.exec(head);
    var sha = ref ? null : head;
    if (ref && ref[1].indexOf('..') < 0) {
      [gitdir, common].some(function (dir) {
        try { sha = fs.readFileSync(path.join(dir, ref[1]), 'utf8').trim(); return true; }
        catch (e) { return false; }
      });
      if (!sha) {
        var packed = '';
        try { packed = fs.readFileSync(path.join(common, 'packed-refs'), 'utf8'); } catch (e) { /* none */ }
        packed.split('\n').some(function (line) {
          var two = line.trim().split(/\s+/);
          if (two[1] === ref[1]) { sha = two[0]; return true; }
          return false;
        });
      }
    }
    return /^[0-9a-f]{40}([0-9a-f]{24})?$/.test(sha || '') ? sha.slice(0, 12) : null;
  } catch (e) {
    return null;
  }
}
function filesStampAt(root) {
  try {
    var seen = [];
    ['.', 'lite'].forEach(function (dir) {
      fs.readdirSync(path.join(root, dir)).sort().forEach(function (name) {
        if (!/\.(html|js|css|webmanifest)$/.test(name)) return;
        var st = fs.statSync(path.join(root, dir, name));
        if (st.isFile()) seen.push(dir + '/' + name + ' ' + st.size + ' ' + Math.round(st.mtimeMs));
      });
    });
    if (!seen.length) return null;
    return 'f' + require('crypto').createHash('sha1').update(seen.join('\n')).digest('hex').slice(0, 11);
  } catch (e) {
    return null;
  }
}
var BUILD_ID = gitCommitAt(ROOT) || filesStampAt(ROOT);

function buildNow(now) {
  var b = buildInfo();
  var out = { v: 1, commit: b.commit, subject: b.subject, startedAt: serverStartedAt,
              upMs: now - serverStartedAt, machineUpS: Math.round(os.uptime()),
              node: process.version };
  if (b.why) out.why = b.why;
  return out;
}

/* The beats of the last ten minutes, one per SNAP_RING_EVERY_MS: the fix and
 * the Pi's figures, for gps.json and health.json. Memory only. */
var snapBeats = null;
function snapBeatKeep(beat, now) {
  if (!snapBeats) snapBeats = [];
  var last = snapBeats[snapBeats.length - 1];
  if (last && now - last.at < SNAP_RING_EVERY_MS && now >= last.at) return;
  var g = beat && beat.gps && typeof beat.gps === 'object' ? beat.gps : {};
  var f = g.fix && typeof g.fix === 'object' ? g.fix : null;
  snapBeats.push({
    at: now,
    fix: f ? { lat: f.lat, lon: f.lon, gpsAge: f.gpsAge, gpsErr: f.gpsErr, gpsMode: f.gpsMode,
               gpsOk: f.gpsOk, speed: f.speed, driving: f.driving } : null,
    gpsState: g.state || null,
    cpuC: beat.cpuC === undefined ? null : beat.cpuC,
    throttled: beat.throttled === undefined ? null : beat.throttled,
    heatGuard: !!beat.heatGuard, blind: beat.blind || null,
    tooDim: !!beat.tooDim, tooBright: !!beat.tooBright, notSaving: beat.notSaving || null
  });
  while (snapBeats.length && (now - snapBeats[0].at > SNAP_RING_MS || now < snapBeats[0].at)) {
    snapBeats.shift();
  }
  if (snapBeats.length > SNAP_RING_MS / SNAP_RING_EVERY_MS + 10) snapBeats.shift();
}

/* What the NucBox was asked for each held order, and what it said: one entry
 * per holdId (the last SEARCH_MEMO_ORDERS orders), an `end` and up to
 * SEARCH_MEMO_PICKS `picks` by pickup text, each with its last
 * SEARCH_MEMO_ASKS questions. Memory only, written down by nothing but a
 * snap; nothing reads it back into a search. */
var searchMemo = null;
function memoOrder(id) {
  if (!searchMemo) searchMemo = new Map();
  var m = searchMemo.get(id);
  if (!m) {
    m = { holdId: id, end: null, picks: {} };
    searchMemo.set(id, m);
    while (searchMemo.size > SEARCH_MEMO_ORDERS) searchMemo.delete(searchMemo.keys().next().value);
  }
  return m;
}
function memoSide(id, q) {
  var m = memoOrder(id);
  if (q === undefined) return m.end || (m.end = { asks: [] });
  if (!m.picks[q]) {
    var ks = Object.keys(m.picks);
    if (ks.length >= SEARCH_MEMO_PICKS) delete m.picks[ks[0]];
    m.picks[q] = { asks: [] };
  }
  return m.picks[q];
}
function memoId(key) { return typeof key === 'string' ? key.split('\n')[0] : null; }
function memoDisc(disc) {
  if (!disc || !disc.at) return null;
  var out = { at: { lat: disc.at.lat, lon: disc.at.lon }, miles: disc.miles, card: disc.card };
  if (disc.addOn) out.addOn = true;
  if (Array.isArray(disc.also)) out.also = disc.also.slice(0, 6);
  return out;
}
// Safe for any caller: a memo that throws must never cost a search.
function memoSafe(fn) {
  try { fn(); } catch (e) { /* collection only */ }
}
function memoStart(id, q, info) {
  memoSafe(function () {
    var s = memoSide(id, q);
    s.startedAt = Date.now();
    Object.keys(info).forEach(function (k) { s[k] = info[k]; });
    if (s.disc) s.disc = memoDisc(s.disc);
    delete s.verdict;
  });
}
function memoTarget(target) {
  var t = String(target || '');
  [NBX.search, NBX.streets, NBX.route].forEach(function (base) {
    if (base && t.indexOf(base) === 0) t = t.slice(base.length);
  });
  try { t = decodeURIComponent(t); } catch (e) { /* as it is */ }
  return t.slice(0, 400);
}
function memoAsk(id, q, target, out, err) {
  memoSafe(function () {
    var s = memoSide(id, q);
    var ask = { at: Date.now(), asked: memoTarget(target) };
    if (err) ask.error = String(err).slice(0, 200);
    else if (out && Array.isArray(out.hits)) {
      ask.n = out.hits.length;
      ask.cutAt = out.cutAt || null;
      ask.cands = out.hits.slice(0, SEARCH_MEMO_CANDS).map(function (h) {
        return { lat: h.lat, lon: h.lon, name: String(h.name || '').slice(0, 120),
                 kind: h.kind || null };
      });
    } else if (out && typeof out === 'object') {
      ask.names = Array.isArray(out.names) ? out.names.slice(0, SEARCH_MEMO_CANDS) : null;
      ask.lines = Array.isArray(out.lines) ? out.lines.length : null;
      ask.cutAt = out.cutAt || null;
    }
    s.asks.push(ask);
    if (s.asks.length > SEARCH_MEMO_ASKS) s.asks.splice(0, s.asks.length - SEARCH_MEMO_ASKS);
    // ...and every question counted, not cut at SEARCH_MEMO_ASKS: the log's
    // "found ... after N asks" (pinSaidFound) reads it.
    s.n = (s.n || 0) + 1;
  });
}
// How many questions searchMemo counted for one side of an order, or null
// when it holds none (never asked, or the order fell out of the memo).
// Asks nothing into being: memoSide would make the side it is asked of.
function memoAsked(id, q) {
  var m = searchMemo ? searchMemo.get(id) : null;
  var s = m ? (q === undefined ? m.end : m.picks[q]) : null;
  return s && typeof s.n === 'number' ? s.n : null;
}
function memoVerdict(id, q, verdict) {
  memoSafe(function () {
    var s = memoSide(id, q);
    var v = Object.assign({ at: Date.now() }, verdict);
    if (v.area && typeof v.area === 'object') {
      v.area = { lat: v.area.lat, lon: v.area.lon, n: v.area.n, miles: v.area.miles,
                 band: !!v.area.band, rough: !!v.area.rough, cut: !!v.area.cut };
    }
    s.verdict = v;
  });
}
// The pick's own answer (pickInDisc, pickPlace), as kept: where, why, area.
function memoPick(id, q, step, res) {
  memoSafe(function () {
    var s = memoSide(id, q);
    var r = res || {};
    (s.picks || (s.picks = [])).push({
      step: step, at: r.at ? { lat: r.at.lat, lon: r.at.lon, name: String(r.at.name || '').slice(0, 120) } : null,
      why: r.why || null, area: r.area ? { lat: r.area.lat, lon: r.area.lon, n: r.area.n } : null
    });
    if (s.picks.length > SEARCH_MEMO_ASKS) s.picks.splice(0, s.picks.length - SEARCH_MEMO_ASKS);
  });
}
function searchesNow(now) {
  var held = (scanner.held || []).map(holdIdOf);
  var orders = [];
  if (searchMemo) searchMemo.forEach(function (m) {
    orders.push(Object.assign({ held: held.indexOf(m.holdId) !== -1 }, m));
  });
  return { v: 1, at: now, nucbox: { search: !!NBX.search, streets: !!NBX.streets, route: !!NBX.route },
           keep: { orders: SEARCH_MEMO_ORDERS, asks: SEARCH_MEMO_ASKS }, orders: orders };
}

/* Map view's latest settled walk, as live.html posts it: memory only, the
 * newest replacing the last. */
var mapWalk = null;
function keepMapWalk(text, now) {
  var body = null;
  try { body = JSON.parse(text); } catch (e) { body = null; }
  if (!body || typeof body !== 'object' || Array.isArray(body)) return 'not JSON';
  mapWalk = { receivedAt: now, walk: body };
  return null;
}
function mapWalkNow(now) {
  if (!mapWalk) {
    return { v: 1, walk: null,
             why: 'no Map view walk since this server started: the driving page is not open, '
                + 'or has not been on Map view' + (listeners.length ? '' : ' (no page is listening now)') };
  }
  return { v: 1, ageMs: now - mapWalk.receivedAt, pagesOpen: listeners.length,
           walk: mapWalk.walk };
}

/* held.json: the list as holding.json has it, and what each order's clocks
 * and owners are as this server works them out now. */
function heldNow(now) {
  var file = null;
  try { file = JSON.parse(fs.readFileSync(holdPath(), 'utf8')); } catch (e) {
    file = e.code === 'ENOENT' ? null : { unreadable: e.code || e.message };
  }
  var orders = (scanner.held || []).map(function (h) {
    return { holdId: holdIdOf(h), trip: tripOf(h), of: h.of || null, addOn: !!h.addOn,
             afterOf: Array.isArray(h.after) ? h.after.map(function (a) { return a && a.of; }) : null,
             holdEnds: holdEnds(h), ownEnds: ownEnds(h),
             tripTill: typeof h.tripTill === 'number' ? h.tripTill : null,
             afterMate: typeof h.afterMate === 'number' ? h.afterMate : null,
             pickups: Array.isArray(h.pickups) ? h.pickups.map(function (p) {
               return { q: p && p.q, of: p && p.of, visited: !!(p && p.visited) };
             }) : null };
  });
  return { v: 1, at: now, holding: file, orders: orders,
           planner: scanner.held && scanner.held[0] ? scanner.held[0].planner || null : null,
           finishing: finishing };
}

// Logged once per file and reason; the snap goes on without that file.
var snapExtraTold = {};
function snapExtraSaid(file, why) {
  var k = file + '\n' + why;
  if (snapExtraTold[k]) return;
  snapExtraTold[k] = true;
  console.error('snap: could not keep ' + file + ' (' + why + '); snaps go on without it, said once');
}

// Text for a file, held to SNAP_EXTRA_MAX: past it, its head and that it was cut.
function cappedJson(obj) {
  var text = JSON.stringify(obj, null, 1) + '\n';
  if (Buffer.byteLength(text) <= SNAP_EXTRA_MAX) return text;
  return JSON.stringify({ v: 1, cut: true, bytes: Buffer.byteLength(text),
                          head: text.slice(0, SNAP_EXTRA_MAX - 1024) }) + '\n';
}

/* The last SNAP_JOURNAL_ROWS rows, off the last SNAP_JOURNAL_READ bytes of the
 * journal, read without blocking: `done(text, rows, why)`. */
function journalTail(done) {
  fs.open(JOURNAL_PATH, 'r', function (err, fd) {
    if (err) return done(null, [], err.code === 'ENOENT' ? 'no journal yet' : err.code || err.message);
    fs.fstat(fd, function (stErr, st) {
      if (stErr) return fs.close(fd, function () { done(null, [], stErr.code || stErr.message); });
      var len = Math.min(st.size, SNAP_JOURNAL_READ);
      var buf = Buffer.alloc(len);
      fs.read(fd, buf, 0, len, st.size - len, function (rErr, got) {
        fs.close(fd, function () {
          if (rErr) return done(null, [], rErr.code || rErr.message);
          var lines = buf.slice(0, got).toString('utf8').split('\n');
          if (len < st.size) lines.shift();       // the first is cut
          lines = lines.filter(function (l) { return l.trim(); }).slice(-SNAP_JOURNAL_ROWS);
          // Every one of the fifty read for health.json's `seen` rows; the file
          // itself held to its cap, oldest rows first out.
          var rows = [];
          lines.forEach(function (l) { try { rows.push(JSON.parse(l)); } catch (e) { /* torn */ } });
          while (lines.length && Buffer.byteLength(lines.join('\n')) > SNAP_EXTRA_MAX) lines.shift();
          done(lines.length ? lines.join('\n') + '\n' : '', rows, null);
        });
      });
    });
  });
}

/* The server's extras, written into `dir`: `done(parts)` once each has landed
 * or given its reason, never later than SNAP_EXTRAS_MS. `pressed` is the
 * moment of the press; what is in memory is taken now, synchronously. The
 * reader's answer is waited for (`reader`, a function given the callback) for
 * health.json's counters. */
var SNAP_EXTRAS_MS = envNumber('SNAP_EXTRAS_MS', 6000);
function keepSnapExtras(dir, pressed, readerDone, done) {
  var out = {};
  var finished = false;
  var left = SNAP_EXTRAS.length;
  var timer = setTimeout(function () {
    SNAP_EXTRAS.forEach(function (f) {
      if (!out[f]) out[f] = { saved: false, why: 'not written in ' + spellAge(SNAP_EXTRAS_MS) };
    });
    finish();
  }, SNAP_EXTRAS_MS);
  function finish() {
    if (finished) return;
    finished = true;
    clearTimeout(timer);
    done(out);
  }
  function write(file, make, note) {
    var text;
    try { text = make(); } catch (e) { text = null; out[file] = { saved: false, why: 'could not make it: ' + e.message }; }
    if (text === null) {
      snapExtraSaid(file, out[file] ? out[file].why : 'nothing to write');
      if (!out[file]) out[file] = { saved: false, why: 'nothing to write' };
      if (--left === 0) finish();
      return;
    }
    var at = path.join(dir, file);
    fs.writeFile(at, text, function (err) {
      if (finished) return;
      if (err) {
        out[file] = { saved: false, why: 'could not write it: ' + (err.code || err.message) };
        snapExtraSaid(file, err.code || err.message);
        return fs.unlink(at, function () { if (--left === 0) finish(); });
      }
      out[file] = { saved: true, bytes: Buffer.byteLength(text) };
      if (note) out[file].note = note;
      if (--left === 0) finish();
    });
  }
  // In memory at the press: taken now.
  var mem = {};
  [['build.json', function () { return buildNow(pressed); }],
   ['held.json', function () { return heldNow(pressed); }],
   ['searches.json', function () { return searchesNow(pressed); }],
   ['mapwalk.json', function () { return mapWalkNow(pressed); }],
   ['gps.json', function () {
     return { v: 1, at: pressed, everyMs: SNAP_RING_EVERY_MS, overMs: SNAP_RING_MS,
              fixes: (snapBeats || []).filter(function (b) { return b.fix; })
                .map(function (b) { return Object.assign({ at: b.at, gpsState: b.gpsState }, b.fix); }) };
   }]].forEach(function (pair) {
    try { mem[pair[0]] = cappedJson(pair[1]()); } catch (e) {
      mem[pair[0]] = null;
      out[pair[0]] = { saved: false, why: 'could not make it: ' + e.message };
    }
  });
  var beats = (snapBeats || []).map(function (b) {
    var c = Object.assign({}, b);
    delete c.fix;
    return c;
  });
  Object.keys(mem).forEach(function (f) { write(f, function () { return mem[f]; }); });
  journalTail(function (text, rows, why) {
    // Always written, empty where the journal has no rows (or none can be
    // read, said beside it), so every snap holds the same files.
    write('journal-tail.jsonl', function () { return text || ''; },
          why || (text ? null : 'the journal has no rows yet'));
    var seen = rows.filter(function (r) {
      return r && r.kind === 'seen' && typeof r.at === 'number' && pressed - r.at <= SNAP_RING_MS;
    });
    readerDone(function (counters) {
      write('health.json', function () {
        return cappedJson({ v: 1, at: pressed, everyMs: SNAP_RING_EVERY_MS, overMs: SNAP_RING_MS,
                            scanner: scannerAbsent() ? scannerAbsent().why : 'running',
                            counters: counters, beats: beats, seen: seen });
      });
    });
  });
}

/* The server's extras, and the scanner's two beside them: each there, or
 * why not — the scanner's reason off reader.json where it gave one. */
function scannerExtras(dir, extras) {
  var out = Object.assign({}, extras);
  var said = null;
  try { said = JSON.parse(fs.readFileSync(path.join(dir, 'reader.json'), 'utf8')); } catch (e) { said = null; }
  var absent = scannerAbsent();
  SNAP_SCANNER_EXTRAS.forEach(function (file) {
    var st = null;
    try { st = fs.lstatSync(path.join(dir, file)); } catch (e) { st = null; }
    if (st && st.isFile()) { out[file] = { saved: true, bytes: st.size }; return; }
    var why = said && typeof said[file === 'frame.jpg' ? 'frame' : 'reads'] === 'string'
      ? said[file === 'frame.jpg' ? 'frame' : 'reads']
      : absent ? absent.why : said ? 'the scanner kept none and did not say why'
      : 'the scanner did not answer';
    out[file] = { saved: false, why: why };
  });
  return out;
}

/* ---------- 📷 Snap: the panel as it looked, kept to be shown to someone ----
 *
 * Asked for in the driver's own words: "a button to take a screenshot on the
 * Pi rig so I can easily capture screen shots of the program, and what it
 * looks like to share with you". The panel is a browser on the Pi's own
 * display, driven with a bluetooth mouse, so there is no Print Screen key in
 * reach and nothing on the glass that can take a picture of itself. Showing
 * anybody what it looked like meant a phone held up to the windscreen.
 *
 * One press keeps a folder, named for the moment on this machine's clock,
 * holding the things that between them answer "what was it doing":
 *
 *   panel.png    the Pi's display, taken by the desktop's own tool — the page
 *                as the rig painted it, which no other browser reproduces
 *   camera.jpg   the live picture the scanner last wrote, and how old it was
 *   status.json  what /api/status would have answered at the press: the
 *                reading on the panel, the reader's text when the reading
 *                carries it, the offer on record and the order in the car
 *   reader.jpg   the card the scanner last read, as it came off the warp —
 *                the picture tesseract's input was made from — which nothing
 *                else keeps: the camera picture is the whole scene, and a
 *                misread is a question about the few hundred pixels read
 *   reader.json  the scanner's own account of that read — its time, text,
 *                parse and rate, the offer it has on record, its health
 *                counters, its last heartbeat and the phone's GPS — written
 *                by the scanner into this folder when asked (see askReader)
 *   map.jpg      EXPERIMENTAL, and only when the scanner kept one in the last
 *   map.json     two minutes: the newest offer's map band at full resolution
 *                and its sidecar (MAP_BANDS_DIR in rpi/scan_pi.py), copied in
 *                by the scanner with reader.json. Collection for an offline
 *                study; never missing, only absent, so it is never on the
 *                panel's line. The rig's own rpi/mapbands/ is served by
 *                nothing — a snap is the one way a band leaves the rig.
 *
 * ...and snap.json, which says which of those it has and, for each one it has
 * not, why. A folder with no panel.png and nothing saying why is the second
 * fault class in the shape of a directory: "no screenshot tool", "no desktop
 * to take it from" and "the press never arrived" look identical, and they want
 * three different fixes.
 *
 * Beside the journal, like holding.json and places.json, so a machine that
 * moves its data with JOURNAL moves these with it. On the rig that is rpi/,
 * inside the checkout, which .gitignore covers and rpi/test_lint.py holds it
 * to: a picture of a phone with a customer's address on it does not belong in
 * a public remote. None of it goes out through the static handler — rpi/ is
 * refused there by name — only through /api/snaps below, which takes a folder
 * and a file from two short lists and never a path, and through the bundle
 * beside it (sendSnapBundle), which takes folders from the first of those
 * lists and files from the second.
 */
var SNAPS_DIR = path.join(path.dirname(JOURNAL_PATH), 'snaps');

/* How many to keep. The oldest go first, and the reply and the log name them.
 *
 * A count rather than a size, because a count is what a driver can hold in
 * their head — "the newest hundred are there" — and the size of one is
 * measured rather than unknown. The rig's three real snaps of 8 October, all
 * six files each, are 276kB (the Jimmy John's card), 323kB (the Est. delivery
 * card) and 246kB (a Trip Planner): panel.png is 180–214kB of each (scrot,
 * X11, the 1024x600 panel), the camera picture 18–58kB, reader.jpg 24–45kB and
 * the three records 5–8kB together. A note adds 14 bytes and its own length
 * to snap.json. So a hundred is about 28MB on the one part of the rig that
 * wears out — more than the 16MB the kept card pictures are allowed
 * (SCANS_KEEP, 400 at ~40kB), and asked for: the driver snaps a series per
 * offer — waiting for offers, the card, after the accept, the Trip Planner —
 * and forty was ten offers' worth.
 *
 * Overridable for the reason HOLD_GRACE_MS is: a check that has to press a
 * hundred times to watch the hundred-and-first arrive is a check nobody
 * runs. */
var SNAPS_KEEP = Math.floor(Number(process.env.SNAPS_KEEP));
if (!isFinite(SNAPS_KEEP) || SNAPS_KEEP < 1) SNAPS_KEEP = 100;

/* How long the screenshot tool may take before it is killed and the snap is
 * kept without it. Well inside the twenty seconds the panel itself waits for
 * any answer (POST_TIMEOUT_MS in live.html, ASK_MS in snaps.html), so a tool
 * that hangs comes back as a reason on the control rather than as the panel
 * giving up on the press and the driver left not knowing whether anything was
 * kept. rpi/test_server.py hangs a tool against this default and holds the
 * answer inside the pages' own deadline, read out of the pages. Overridable so
 * the other hang checks need not wait it out. */
var SNAP_TOOL_MS = Number(process.env.SNAP_TOOL_MS);
if (!isFinite(SNAP_TOOL_MS) || SNAP_TOOL_MS <= 0) SNAP_TOOL_MS = 8000;

/* Past this the camera picture is still kept — it is evidence of what the
 * scanner last saw — but it is never presented as what was in front of the
 * camera at the press.
 *
 * The picture's own age, from the file's mtime: the question is whether THIS
 * picture is the one at the press, and only the picture can answer it. A
 * running scan loop rewrites it every SNAPSHOT_IDLE = 3.0s with nobody
 * watching (rpi/scan_pi.py) and thirty times a second with somebody watching,
 * so twelve seconds is four idle rewrites missed. rpi/test_server.py reads
 * SNAPSHOT_IDLE out of scan_pi.py and holds a picture two rewrites old as
 * current and one six rewrites old as old.
 *
 * It is not the panel's rule, and the two can disagree. live.html dims its
 * picture on silence from the scanner (STALE_MS, timed from the last message
 * the page heard), which asks how long since the scanner said anything; this
 * asks how old the picture is. The same twelve seconds, two different clocks.
 * panel.png beside it shows what the panel said. */
var SNAP_FRAME_STALE_MS = 12000;

// The folder names this server makes, and the files it puts in them. The only
// two things /api/snaps/<name>/<file> will accept, so nothing typed into that
// URL is ever a path.
var SNAP_NAME = /^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}(-\d{2})?$/;
var SNAP_FILES = ['panel.png', 'camera.jpg', 'status.json', 'snap.json',
                  'reader.jpg', 'reader.json', 'map.jpg', 'map.json',
                  // ...and the richer snap's (EXPERIMENTAL; see SNAP_EXTRAS).
                  'frame.jpg', 'build.json', 'reads.json', 'searches.json',
                  'mapwalk.json', 'held.json', 'journal-tail.jsonl', 'gps.json',
                  'health.json'];
// How every PNG opens — its signature, then its image header, which the format
// requires first — and how every PNG ends: the empty IEND chunk and its CRC.
// The tail is what a tool cut off part way, or a card that filled under it,
// does not have.
var PNG_HEAD = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a,
                            0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52]);
var PNG_TAIL = Buffer.from([0, 0, 0, 0, 0x49, 0x45, 0x4e, 0x44, 0xae, 0x42, 0x60, 0x82]);

// Sortable as text, in local time, because the name is what a person reads in
// a file listing: 2026-10-07_21-14-03. It sorts by the clock it was stamped
// on, which repeats one hour a year when the clocks go back; inside that hour
// two snaps can list out of order, and nothing is lost by it.
function snapStamp(when) {
  var two = function (n) { return (n < 10 ? '0' : '') + n; };
  return when.getFullYear() + '-' + two(when.getMonth() + 1) + '-'
       + two(when.getDate()) + '_' + two(when.getHours()) + '-'
       + two(when.getMinutes()) + '-' + two(when.getSeconds());
}

function spellAge(ms) {
  var s = Math.round(ms / 1000);
  if (s < 90) return s + 's';
  if (s < 90 * 60) return Math.round(s / 60) + ' min';
  return (s / 3600).toFixed(1) + 'h';
}

/* How long before `now` a stamp this machine wrote was, or null when that
 * cannot be known.
 *
 * Both are this machine's clock, so the subtraction looks safe, and it is not:
 * the Pi boots in 1970 and jumps when the network arrives, so a stamp written
 * before the jump and a `now` read after it are two different clocks. A snap
 * taken in the minute after boot and listed once the clock was set came out
 * 20,732 days old; one taken yesterday and listed on a rig that has just
 * rebooted came out 0s old, because the negative was clamped. A stamp or a now
 * below CLOCK_BELIEVABLE_AFTER is a clock nobody had set, and an age with one
 * of those on either side is not an age. Both below is no better: two unset
 * clocks can be two boots, each starting from 1970. */
function clockAge(stamp, now) {
  if (typeof stamp !== 'number' || !isFinite(stamp)) return null;
  if (stamp < CLOCK_BELIEVABLE_AFTER || now < CLOCK_BELIEVABLE_AFTER) return null;
  return Math.max(0, now - stamp);
}

/* Where the desktop is, for a server that was not started from it.
 *
 * Under the service this process has no session at all: systemd hands it no
 * XDG_RUNTIME_DIR, no WAYLAND_DISPLAY and no DISPLAY, so a screenshot tool run
 * with this process's environment finds nothing to photograph. It runs as the
 * account that installed it (User= in rpi/install-service.sh), which is the
 * account the Pi logs into the desktop as — so the session is this uid's, and
 * can be found where that uid's sessions always are.
 *
 * Wayland first. Raspberry Pi OS on a Pi 4 has run a Wayland compositor since
 * Bookworm — wayfire, and labwc on newer images — and both still give X
 * programs an X display, so a DISPLAY is usually there as well. An X tool
 * pointed at it photographs only the X windows on a Wayland desktop, which is
 * a picture that looks like an answer and is not one. */
function displaySession() {
  var runtime = process.env.XDG_RUNTIME_DIR
    || (typeof process.getuid === 'function' ? '/run/user/' + process.getuid() : '');
  var looked = [];
  if (runtime) {
    var names = [];
    if (process.env.WAYLAND_DISPLAY) names.push(process.env.WAYLAND_DISPLAY);
    try {
      // `wayland-1`, never `wayland-1.lock`, which sits beside every socket.
      fs.readdirSync(runtime).sort().forEach(function (n) {
        if (/^wayland-\d+$/.test(n) && names.indexOf(n) === -1) names.push(n);
      });
    } catch (e) { /* no runtime directory: nobody is logged in to a desktop */ }
    for (var i = 0; i < names.length; i++) {
      try {
        if (fs.statSync(path.resolve(runtime, names[i])).isSocket()) {
          return { kind: 'wayland',
                   env: { XDG_RUNTIME_DIR: runtime, WAYLAND_DISPLAY: names[i] } };
        }
      } catch (e) { /* named but not there; try the next */ }
    }
    looked.push('no wayland-* socket in ' + runtime);
  }
  var display = process.env.DISPLAY;
  if (!display) {
    try {
      if (fs.statSync('/tmp/.X11-unix/X0').isSocket()) display = ':0';
    } catch (e) { /* no X server either */ }
  }
  if (display) {
    var env = { DISPLAY: display };
    // An X server refuses a client that cannot show it the cookie, and the
    // service has no XAUTHORITY of its own. The desktop account's is where
    // the display manager left it.
    if (!process.env.XAUTHORITY) {
      var cookie = path.join(os.homedir(), '.Xauthority');
      try { fs.accessSync(cookie, fs.constants.R_OK); env.XAUTHORITY = cookie; } catch (e) { /* none */ }
    }
    return { kind: 'x11', env: env };
  }
  looked.push('no X display');
  return { kind: null, why: 'no display session found', detail: looked.join(', ') };
}

// The tool each kind of desktop takes a picture with, best first, and the
// argv each wants. An argv, never a command line: nothing here goes through a
// shell, so a path with a space or a quote in it is just a path.
var SNAP_TOOLS = {
  wayland: [{ bin: 'grim', argv: function (out) { return [out]; } }],
  x11: [{ bin: 'scrot', argv: function (out) { return [out]; } },
        { bin: 'import', argv: function (out) { return ['-window', 'root', out]; } }]
};
var SNAP_INSTALL = {
  wayland: { why: 'grim is not installed', fix: 'sudo apt install grim' },
  x11: { why: 'no screenshot tool is installed (scrot or import)',
         fix: 'sudo apt install scrot' }
};

// Found on PATH the way a shell would, without asking one.
function onPath(bin) {
  var dirs = (process.env.PATH || '').split(path.delimiter);
  for (var i = 0; i < dirs.length; i++) {
    if (!dirs[i]) continue;
    var full = path.join(dirs[i], bin);
    try {
      fs.accessSync(full, fs.constants.X_OK);
      if (fs.statSync(full).isFile()) return full;
    } catch (e) { /* not here */ }
  }
  return null;
}

/* panel.png, or the reason there is none. `done` is called exactly once. */
function takePanel(out, done) {
  var part = { what: 'panel', file: 'panel.png', saved: false };
  var session = displaySession();
  if (!session.kind) {
    return done(Object.assign(part, { why: session.why, detail: session.detail }));
  }
  var tool = null;
  var bin = null;
  for (var i = 0; i < SNAP_TOOLS[session.kind].length && !bin; i++) {
    tool = SNAP_TOOLS[session.kind][i];
    bin = onPath(tool.bin);
  }
  if (!bin) {
    return done(Object.assign(part, SNAP_INSTALL[session.kind],
                              { session: session.kind }));
  }
  part.tool = tool.bin;
  part.session = session.kind;
  var settled = false;
  var said = '';
  var timer = null;
  var finish = function (why) {
    if (settled) return;
    settled = true;
    clearTimeout(timer);
    if (why) {
      // Whatever a killed or failed tool left behind is not a picture of the
      // panel, and a half-written PNG beside a reason would be two answers.
      fs.unlink(out, function () {});
      part.why = why;
      return done(part);
    }
    // Exit 0 is the tool's word; the file is the evidence. A tool that
    // reports success over an empty, foreign or half-written file is a
    // picture nobody could open, kept under a name that promises one. So the
    // file has to open the way a PNG opens and end the way one ends; eight
    // bytes of signature alone was believed as a screenshot.
    fs.open(out, 'r', function (openErr, fd) {
      if (openErr) {
        part.why = tool.bin + ' finished without writing a picture';
        return done(part);
      }
      var head = Buffer.alloc(PNG_HEAD.length);
      var tail = Buffer.alloc(PNG_TAIL.length);
      fs.fstat(fd, function (statErr, st) {
        var size = statErr ? 0 : st.size;
        fs.read(fd, head, 0, head.length, 0, function (headErr, gotHead) {
          var whole = size >= head.length + tail.length;
          var tailAt = whole ? size - tail.length : 0;
          fs.read(fd, tail, 0, tail.length, tailAt, function (tailErr, gotTail) {
            fs.close(fd, function () {
              var bad = null;
              if (statErr || headErr || gotHead !== head.length || !head.equals(PNG_HEAD)) {
                bad = 'wrote something that is not a PNG';
              } else if (!whole || tailErr || gotTail !== tail.length || !tail.equals(PNG_TAIL)) {
                bad = 'wrote a PNG that stops before its end';
              }
              if (bad) {
                return fs.unlink(out, function () {
                  part.why = tool.bin + ' ' + bad;
                  done(part);
                });
              }
              part.saved = true;
              part.bytes = size;
              done(part);
            });
          });
        });
      });
    });
  };
  var child;
  try {
    child = spawn(bin, tool.argv(out), {
      env: Object.assign({}, process.env, session.env),
      stdio: ['ignore', 'ignore', 'pipe']
    });
  } catch (e) {
    return finish('could not start ' + tool.bin + ': ' + (e.code || e.message));
  }
  timer = setTimeout(function () {
    try { child.kill('SIGKILL'); } catch (e) { /* already gone */ }
    finish(tool.bin + ' did not finish in ' + spellAge(SNAP_TOOL_MS));
  }, SNAP_TOOL_MS);
  child.on('error', function (err) {
    finish('could not start ' + tool.bin + ': ' + (err.code || err.message));
  });
  // Absent when the process is out of descriptors — see startScanner, where
  // reading `.on` off a missing pipe took the whole server down.
  if (child.stderr) {
    child.stderr.on('data', function (c) { said = (said + c).slice(-400); });
  }
  child.on('close', function (code, signal) {
    if (code === 0) return finish(null);
    var last = said.trim().split('\n').pop() || '';
    finish(tool.bin + ' failed (' + (signal || 'exit ' + code) + ')'
           + (last ? ': ' + last.slice(0, 120) : ''));
  });
}

/* Why no scanner can have anything for a snap, or null when one is running.
 * One answer for the camera picture and the reader's crop alike, which were
 * two questions asked of the same two facts — and one answer to whether that
 * is a part missing or a part that does not apply here. A scanner that is not
 * running is a part missing. A machine that runs none, the copy at home, has
 * no camera picture to keep any more than a reader to ask, and the camera was
 * filed as missing there while the reader's two were filed as not applying:
 * one reason, two classes, in the journal row, the panel's line and the
 * problems snaps.html lists. Given as the fields a part takes, so the reason
 * and its class cannot travel apart. */
function scannerAbsent() {
  if (!scannerEnabled()) return { why: 'no scanner runs on this machine', applies: false };
  if (!scanner.proc) return { why: 'the scanner is not running' };
  return null;
}

/* camera.jpg — the picture /api/frame.jpg would have served at the press —
 * with its age, or the reason there is none.
 *
 * One picture, not every candidate: framePath() already takes the freshest of
 * them, and the others are by construction older copies of the same view.
 *
 * Opened once and both dated and copied through that one descriptor. The
 * scanner renames a new frame into place up to thirty times a second, so a
 * stat by name and a copy by name can be two different frames, and the age
 * written down would belong to the other one. */
function keepCamera(out, done) {
  var part = { what: 'camera', file: 'camera.jpg', saved: false };
  var none = function () { return scannerAbsent() || { why: 'no camera picture yet' }; };
  fs.open(framePath(), 'r', function (openErr, fd) {
    if (openErr) return done(Object.assign(part, none()));
    fs.fstat(fd, function (statErr, st) {
      if (statErr || !st.isFile() || !st.size) {
        return fs.close(fd, function () { done(Object.assign(part, none())); });
      }
      fs.readFile(fd, function (readErr, data) {
        fs.close(fd, function () {
          if (readErr) {
            return done(Object.assign(part, {
              why: 'could not read the camera picture: ' + (readErr.code || readErr.message) }));
          }
          fs.writeFile(out, data, function (writeErr) {
            if (writeErr) {
              // A card that fills part way through leaves the file made and
              // torn, under a name the list would then show as a picture
              // beside a reply that said none was kept. It goes first.
              return fs.unlink(out, function () {
                done(Object.assign(part, {
                  why: 'could not keep the camera picture: ' + (writeErr.code || writeErr.message) }));
              });
            }
            part.saved = true;
            part.bytes = data.length;
            var now = Date.now();
            part.ageMs = clockAge(st.mtimeMs, now);
            if (part.ageMs === null) {
              // Neither current nor old: nothing can say which.
              part.stale = null;
              part.why = 'camera picture of unknown age: ' + (now < CLOCK_BELIEVABLE_AFTER
                ? 'the rig\'s clock is not set'
                : 'it was written before the rig\'s clock was set');
              return done(part);
            }
            part.stale = part.ageMs > SNAP_FRAME_STALE_MS;
            // Kept, and said to be old in the same breath. The reason the
            // scanner is not refreshing it goes with it where there is one,
            // because "old" alone does not say whether to wait or to look.
            if (part.stale) {
              var absent = scannerAbsent();
              part.why = 'camera picture ' + spellAge(part.ageMs) + ' old'
                       + (absent ? ', ' + absent.why : '');
            }
            done(part);
          });
        });
      });
    });
  });
}

/* reader.jpg and reader.json: what only the scanner has, asked of it.
 *
 * status.json says what the panel showed; it cannot say what the reader was
 * looking at. The card cropped off the warp — what preprocess() turns into
 * tesseract's input — is made, read and dropped inside the scan loop, the
 * health counters reach a log line every two minutes, and
 * the phone's GPS is reported nowhere — so the one process holding them is
 * asked. A press writes a request into the handoff directory naming its
 * folder, through a temporary of its own and a rename like every request
 * here, and the scan loop answers into the folder once: snap_requested and
 * answer_snap in rpi/scan_pi.py.
 *
 * Waited for, never blocked on: the folder is looked in every
 * SNAP_READER_POLL_MS on a timer, for SNAP_READER_MS, and then the part is
 * said to be missing. The scanner refuses a request older than its
 * SNAP_ANSWER_WINDOW, a second inside this, so no answer can land in a folder
 * after its snap.json has said there was none.
 *
 * One press at a time. The request is one file, so a second press written
 * before the loop took the first would replace it, and the first would wait
 * out four seconds for an answer that went to the other: "the scanner did not
 * answer" said of a scanner that did. The second waits its turn instead.
 *
 * Where no scanner runs — the copy at home — neither part applies, and they
 * are recorded as that, with the reason, rather than as parts that failed:
 * scannerAbsent's answer, the camera's too. */
var SNAP_READER_MS = 4000;
var SNAP_READER_POLL_MS = 100;
var readerAsks = [];

/* Both reader parts, missing for one reason: `{why}`, or scannerAbsent()'s
 * answer, which says whether they apply here at all. */
function readerMissing(absent) {
  return [Object.assign({ what: 'crop', file: 'reader.jpg', saved: false }, absent),
          Object.assign({ what: 'reader', file: 'reader.json', saved: false }, absent)];
}

/* `done([crop, reader])`, once. `panelOffer` is the offer id /api/status had
 * at the press, which the reader's own is held against. */
function askReader(dir, panelOffer, done) {
  if (!scannerEnabled()) return done(readerMissing(scannerAbsent()));
  readerAsks.push({ dir: dir, panelOffer: panelOffer, done: done });
  if (readerAsks.length === 1) askNextReader();
}

function askNextReader() {
  var ask = readerAsks[0];
  if (!ask) return;
  var finish = function (parts) {
    readerAsks.shift();
    ask.done(parts);
    askNextReader();
  };
  // At its turn rather than at its press: a scanner that fell over while the
  // press before this one waited is not running now.
  var absent = scannerAbsent();
  if (absent) return finish(readerMissing(absent));
  var tmp = partName(SNAP_ASK_PATH);
  var failed = function (err) {
    fs.unlink(tmp, function () {});
    finish(readerMissing({ why: 'could not ask the scanner: ' + (err.code || err.message) }));
  };
  fs.writeFile(tmp, JSON.stringify({ folder: ask.dir }), function (writeErr) {
    if (writeErr) return failed(writeErr);
    fs.rename(tmp, SNAP_ASK_PATH, function (renameErr) {
      if (renameErr) return failed(renameErr);
      // A timer for the deadline, not a clock: the Pi's clock jumps when the
      // network sets it, and a wait measured across that is not four seconds.
      var gaveUp = false;
      var deadline = setTimeout(function () { gaveUp = true; }, SNAP_READER_MS);
      (function look() {
        fs.readFile(path.join(ask.dir, 'reader.json'), 'utf8', function (err, text) {
          if (!err) {
            clearTimeout(deadline);
            return readerAnswered(ask, text, finish);
          }
          if (gaveUp) {
            return finish(readerMissing({ why: 'the scanner did not answer in '
                                               + spellAge(SNAP_READER_MS) }));
          }
          setTimeout(look, SNAP_READER_POLL_MS);
        });
      }());
    });
  });
}

/* The answer, as two parts. reader.json arrives last (answer_snap writes the
 * crop first), so by the time it is here reader.jpg is there or it is not. */
function readerAnswered(ask, text, finish) {
  var said = null;
  try { said = JSON.parse(text); } catch (e) { said = null; }
  if (!said || typeof said !== 'object') said = null;
  var reader = { what: 'reader', file: 'reader.json', saved: true,
                 bytes: Buffer.byteLength(text) };
  if (!said) {
    reader.why = 'reader.json cannot be read';
  } else {
    // Which card the reader has on record, against the one the panel had at
    // the press. Both are the scanner's record of the last card that landed —
    // this server's copy, off the scanner's offer line, as it stood at the
    // press, and the scanner's own as it stands at its answer — so they name
    // two cards when one landed in between, and reader.jpg and reader.json
    // are then a read made after the press, not the one status.json's offer
    // came from; or when the scanner was restarted and resumed another than
    // the one this server kept. Either way the snap's own two accounts are of
    // different cards, and that is said first (see snapSaid). Not a card that
    // has not landed: a verdict for one leaves both on the card before it.
    //
    // Both, or nothing is said. A side with no card on record is not a second
    // card: a scanner restarted after its last card was too old to resume
    // (RESUME_WINDOW_MS in rpi/journal.py) has none while this server keeps
    // the one it was told about, and a server started under a scanner that
    // resumed one has none of its own. Each was said as "reader none, panel
    // o-1" on every press until the next card landed. The two ids are in
    // snap.json either way.
    reader.offer = said.offer && typeof said.offer === 'object' ? said.offer.id || null : null;
    reader.panelOffer = ask.panelOffer;
    if (reader.offer && reader.panelOffer && reader.offer !== reader.panelOffer) {
      reader.warn = 'reader and panel on different cards: reader '
                  + (reader.offer || 'none') + ', panel ' + (reader.panelOffer || 'none');
    }
  }
  fs.lstat(path.join(ask.dir, 'reader.jpg'), function (err, st) {
    var crop = { what: 'crop', file: 'reader.jpg', saved: false };
    if (!err && st.isFile()) {
      crop.saved = true;
      crop.bytes = st.size;
    } else {
      crop.why = said && typeof said.noCrop === 'string' ? said.noCrop
        : 'the scanner kept no reader.jpg and did not say why';
    }
    // ...and the map band, when the scanner copied one in. A part only when
    // it is there: it is collection for a study, not something a snap lacks.
    fs.lstat(path.join(ask.dir, 'map.jpg'), function (mapErr, mapSt) {
      if (mapErr || !mapSt.isFile()) return finish([crop, reader]);
      var band = { what: 'map', file: 'map.jpg', saved: true, bytes: mapSt.size };
      if (said && said.mapBand && typeof said.mapBand === 'object') {
        band.offer = said.mapBand.offerId || null;
      }
      finish([crop, reader, band]);
    });
  });
}

// What a part that is missing is called, in the line the panel shows.
var SNAP_NOUN = { panel: 'screenshot', camera: 'camera picture', status: 'status',
                  crop: 'reader crop', reader: 'reader record', map: 'map band' };

/* The one line that says what a snap holds: the panel's message, the log
 * line, and the summary the snaps page shows under each one. Written once so
 * the three cannot word the same snap three ways. The screenshot first,
 * because it is what the press was for and the line is cut from the end —
 * after one thing only: the reader and the panel on different cards (see
 * readerAnswered), which says the snap's own pictures and records do not
 * belong together, and anybody laying reader.jpg beside status.json's number
 * would be laying two cards side by side.
 *
 * Parts missing for one reason are said once, so a scanner that is down is
 * "no camera picture, reader crop or reader record: the scanner is not
 * running" rather than the same reason three times on a line that is cut.
 * A part that does not apply on this machine is not missing, and is not said. */
function snapSaid(parts, notes) {
  var warns = [];
  var bits = [];
  var missing = Object.create(null);
  parts.forEach(function (p) {
    if (p.warn) warns.push(p.warn);
    if (p.applies === false) return;
    if (p.saved) {
      if (p.why) bits.push(p.why);
      return;
    }
    if (!missing[p.why]) {
      missing[p.why] = [];
      bits.push({ why: p.why, nouns: missing[p.why] });
    }
    missing[p.why].push(SNAP_NOUN[p.what]);
  });
  var said = warns.concat(bits.map(function (b) {
    if (typeof b === 'string') return b;
    var n = b.nouns;
    return 'no ' + (n.length === 1 ? n[0] : n.slice(0, -1).join(', ') + ' or ' + n[n.length - 1])
         + ': ' + b.why;
  }), notes);
  return 'saved' + (said.length ? ' — ' + said.join('; ') : '');
}

/* The snap folders on disk, oldest first, and whether the directory could be
 * read at all. Synchronous, like the hold file: a hundred folders are a
 * hundred directory entries, this is asked for by a press rather than on a
 * timer (once per name in a request: a bundle of a hundred is a hundred
 * reads, 5ms on the development box), and
 * a callback ladder here would be the most intricate code in the feature for
 * no gain. Real directories only — a link dropped in among them is listed by
 * nothing and served by nothing.
 *
 * This and snapFiles below are the whole of what counts as a snap, and both
 * the list and /api/snaps/<folder>/<file> ask them. Serving used to have a
 * rule of its own — a name the right shape, then realpath inside snaps/ — so
 * a link named like a snap, pointing at a folder in snaps/ that is not one,
 * was served while the list never showed it. */
function snapNames() {
  try {
    return {
      names: fs.readdirSync(SNAPS_DIR, { withFileTypes: true })
        .filter(function (d) { return d.isDirectory() && SNAP_NAME.test(d.name); })
        .map(function (d) { return d.name; })
        .sort(),
      unreadable: null
    };
  } catch (e) {
    // Missing is an empty list. Anything else is a list that cannot be
    // read, which is a different answer and is given as one.
    return { names: [], unreadable: e.code === 'ENOENT' ? null : (e.code || 'unknown') };
  }
}

/* ...and the files in one: the ones a press writes (SNAP_FILES), each a real
 * file. A link is not one, whatever it is named and wherever it points. */
function snapFiles(name) {
  var files = [];
  SNAP_FILES.forEach(function (file) {
    try {
      var st = fs.lstatSync(path.join(SNAPS_DIR, name, file));
      if (st.isFile()) files.push({ file: file, bytes: st.size });
    } catch (e) { /* not in this one */ }
  });
  return files;
}

/* The folders a press has made and not yet finished: claimed, being filled,
 * and not yet sealed with its snap.json or removed for holding nothing. */
var snapsFilling = {};

/* Whether a snap is still being kept, which is one question with one answer
 * for everything that asks it: pruning, which never removes one; the list,
 * which says so in place of its line; a note, which is refused until it is
 * kept; and a bundle, which is refused too. Until seal() the folder can hold a
 * screenshot the tool is part way through writing and no snap.json, and a
 * bundle used to be built of it anyway: a screenshot tool that wrote half of
 * the rig's real 180,177-byte Trip Planner panel.png and took three seconds
 * over the rest, bundled in between, was handed on with 90,088 bytes of it
 * inline as "the rig's screen", under "no snap.json in this folder, so
 * nothing says what is missing" — while a note on the same snap was refused
 * as still being kept. The window is the press itself: the screenshot's up
 * to SNAP_TOOL_MS, and SNAP_READER_MS for the reader. */
function stillKeeping(name) {
  return Object.prototype.hasOwnProperty.call(snapsFilling, name);
}

/* Down to SNAPS_KEEP, oldest first, never one that is still being filled.
 *
 * Not a nicety. A Pi has no real-time clock and boots in 1970; a snap taken
 * before the network sets the clock is named for 1970, sorts as the oldest
 * folder there is, and would otherwise be deleted by the very press that made
 * it — a reply saying "saved" over a folder that is already gone. Sparing only
 * the press's own folder was not enough: two presses at once on an unset
 * clock and a full shelf are two 1970 folders, the oldest two there are, and
 * the first to finish removed the other while its screenshot was still being
 * taken. That one was answered "saved", with "could not write snap.json:
 * ENOENT" on the end, over a folder that no longer existed, and the log named
 * the newest snap on the rig as the oldest one removed. */
function pruneSnaps() {
  var names = snapNames().names;
  var over = names.length - SNAPS_KEEP;
  if (over <= 0) return [];
  var gone = [];
  names.filter(function (n) { return !stillKeeping(n); }).slice(0, over)
    .forEach(function (name) {
      try {
        fs.rmSync(path.join(SNAPS_DIR, name), { recursive: true, force: true });
        gone.push(name);
      } catch (e) {
        console.error('snap: could not remove ' + name + ': ' + e.message);
      }
    });
  return gone;
}

/* Make the folder, keep what can be kept, and say what could not.
 *
 * `done(err, record)`: err only when there is nowhere to put anything, which
 * is the one failure that keeps nothing at all. Every other failure is a part
 * missing with its reason, inside a reply that is ok. */
function takeSnap(done) {
  // Both taken NOW, at the press, before the screenshot is waited on. The tool
  // can take seconds and the rig goes on reading through them; status.json is
  // a record of what was on the panel when the driver pressed, not of whatever
  // had arrived by the time the slowest part finished.
  var at = Date.now();
  var pressed = statusNow();
  var status = JSON.stringify(pressed, null, 2) + '\n';
  fs.mkdir(SNAPS_DIR, { recursive: true }, function (dirErr) {
    if (dirErr) return done(dirErr);
    var stamp = snapStamp(new Date(at));
    var n = 1;
    // Two presses in one second are two snaps, not one overwritten. Two
    // digits, so `-10` cannot sort before `-9`.
    (function claim() {
      var name = n === 1 ? stamp : stamp + '-' + (n < 10 ? '0' : '') + n;
      fs.mkdir(path.join(SNAPS_DIR, name), function (mkErr) {
        if (mkErr && mkErr.code === 'EEXIST' && n < 99) { n++; return claim(); }
        if (mkErr) return done(mkErr);
        snapsFilling[name] = true;
        fill(name);
      });
    }());
  });

  function fill(name) {
    var dir = path.join(SNAPS_DIR, name);
    // The pictures first, then the records, which is the order the line the
    // panel shows takes them in.
    var parts = [null, null, null, null, null];
    // ...and the map band, after them, when the scanner answered with one.
    var extra = [];
    // ...and the richer snap's extras (EXPERIMENTAL), which are no part:
    // see keepSnapExtras. Waited for like one, so snap.json can say them.
    var extras = null;
    var waiting = parts.length + 1;
    var sealIfDone = function () {
      if (--waiting === 0) seal(name, dir, parts.concat(extra), extras);
    };
    var landed = function (i) {
      return function (part) {
        parts[i] = part;
        sealIfDone();
      };
    };
    // What the scanner said in reader.json, once it has answered (or not),
    // for health.json's counters and the scanner's own extras.
    var readerSaid;
    var readerWaits = [];
    var readerDone = function (cb) {
      if (readerSaid !== undefined) return cb(readerSaid && readerSaid.health || null);
      readerWaits.push(cb);
    };
    takePanel(path.join(dir, 'panel.png'), landed(0));
    keepCamera(path.join(dir, 'camera.jpg'), landed(1));
    keepSnapExtras(dir, at, readerDone, function (got) {
      extras = got;
      sealIfDone();
    });
    // Resolved, because the scanner is handed this path and its working
    // directory is not necessarily this one's.
    askReader(path.resolve(dir), pressed.offer ? pressed.offer.id || null : null,
              function (two) {
                if (two[2]) extra.push(two[2]);
                fs.readFile(path.join(dir, 'reader.json'), 'utf8', function (rErr, text) {
                  var said = null;
                  try { said = rErr ? null : JSON.parse(text); } catch (e) { said = null; }
                  readerSaid = said && typeof said === 'object' ? said : null;
                  readerWaits.splice(0).forEach(function (cb) {
                    cb(readerSaid && readerSaid.health || null);
                  });
                  landed(2)(two[0]);
                  landed(4)(two[1]);
                });
              });
    var statusAt = path.join(dir, 'status.json');
    fs.writeFile(statusAt, status, function (err) {
      if (!err) {
        return landed(3)({ what: 'status', file: 'status.json', saved: true,
                           bytes: Buffer.byteLength(status) });
      }
      // Torn, like a camera picture that could not be written — see keepCamera.
      fs.unlink(statusAt, function () {
        landed(3)({ what: 'status', file: 'status.json', saved: false,
                    why: 'could not write it: ' + (err.code || err.message) });
      });
    });
  }

  function seal(name, dir, parts, extras) {
    // The one way out, so the folder stops being one in progress — open to
    // pruning — however the press ends.
    var answer = function (err, record) {
      delete snapsFilling[name];
      done(err, record);
    };
    if (!parts.some(function (p) { return p.saved; })) {
      // Not one part landed — a full card, a read-only card. An empty folder
      // would list as a snap with a reason for every part and no picture, so it goes,
      // and the press is answered as the failure it was — once it is gone,
      // so a list asked for straight after the answer cannot still show it.
      // The reasons of the parts that apply here: "no scanner runs on this
      // machine" is not why nothing could be kept, three times over. And no
      // journal row, there being no folder left for one to name.
      var e = new Error(parts.filter(function (p) { return p.applies !== false; })
        .map(function (p) { return p.why; }).join('; '));
      e.code = 'NOTHING';
      return fs.rm(dir, { recursive: true, force: true }, function () { answer(e); });
    }
    var notes = [];
    // Said rather than discovered. See pruneSnaps for what a 1970 name costs.
    if (at < CLOCK_BELIEVABLE_AFTER) {
      notes.push('the rig\'s clock is not set, so it is filed under ' + name.slice(0, 4));
    }
    var pruned = pruneSnaps();
    // ...and what made room for it, in the line the control shows. The
    // hundred-and-first press removes the first, and a control that says only
    // "saved" over that is a snap gone with nothing on the panel saying so.
    if (pruned.length) {
      notes.push('removed the oldest to keep ' + SNAPS_KEEP + ': ' + pruned.join(', '));
    }
    var record = {
      v: 1, name: name, at: at,
      contents: parts, notes: notes,
      said: snapSaid(parts, notes),
      pruned: pruned, keep: SNAPS_KEEP,
      extras: scannerExtras(dir, extras || {})
    };
    var sealed = path.join(dir, 'snap.json');
    fs.writeFile(sealed, JSON.stringify(record, null, 2) + '\n', function (err) {
      // The parts are on disk either way; what is lost is the note saying
      // what is missing, so that is what the log and the reply say — and the
      // torn file goes, so the list says there is no snap.json rather than
      // reading half of one.
      var then = function () {
        console.log('snap: ' + name + ' ' + record.said);
        // ...and named on each order in the car, for its record (`snaps`):
        // which snaps were taken while it was carried is the first thing to
        // look for when a record is checked later. The name only, the last
        // ORDER_LIST_MAX, on the hold so a restart keeps them.
        heldOrders(Date.now()).forEach(function (h) {
          h.snaps = (Array.isArray(h.snaps) ? h.snaps : []).concat([name]).slice(-ORDER_LIST_MAX);
        });
        if (scanner.held.length) setHeld(scanner.held);
        // Answered once the row is down, so a journal read straight after the
        // reply finds it.
        appendLines(JSON.stringify(snapRow(record, err)) + '\n', function (rowErr) {
          // Said out loud like every other append here, and not on the panel:
          // the snap is on disk whether or not its index row is.
          if (rowErr) console.error('journal: could not record snap ' + name + ': ' + rowErr.message);
          answer(null, record);
        });
      };
      if (!err) return then();
      console.error('snap: could not write snap.json for ' + name + ': ' + err.message);
      record.notes.push('could not write snap.json: ' + (err.code || err.message));
      record.said = snapSaid(parts, record.notes);
      fs.unlink(sealed, then);
    });
  }
}

/* The journal's note of a snap, so one can be found from the record of the
 * shift it was taken in — the folders are pruned to a hundred and named by a clock
 * that can read 1970; the journal is kept and synced.
 *
 * A `kind` row, collection only: nothing reads it into a rate. The readers of
 * the journal pass over a kind they do not use — the fold behind the offers
 * page and the CSV, /api/journal/newest's offer count, /api/journal/notes, and
 * journal.py's last(), which the scanner resumes from — and rpi/test_server.py
 * asks each of them. syncKey carries it to the copy at home on its id and seq,
 * which is why both are here: a kind row without them is dropped by the sync.
 *
 * Stamped when it is written, like a mark, a pair or a sighting, and not at
 * the press. It is written once the slowest part has landed — up to
 * SNAP_TOOL_MS for the screenshot — and the scan loop goes on appending
 * offers meanwhile, so a row stamped at the press landed behind the one
 * before it: the backwards step rpi/doctor.py reads as NTP correcting the
 * clock mid-shift, and tells the driver to give the Pi a network. The press's
 * own moment is the folder's name, and `at` in its snap.json. `snap-<at>`,
 * with the caveat the sighting rows carry: two rows written in one
 * millisecond would be one key to the sync.
 *
 * Files rather than parts, because a file is what somebody goes looking for:
 * which were kept, which are missing and why, and which do not apply on this
 * machine — so the copy at home's own snaps are not read as failures. */
function snapRow(record, sealErr) {
  var kept = [];
  var missing = {};
  var notHere = {};
  record.contents.forEach(function (p) {
    if (p.saved) kept.push(p.file);
    else if (p.applies === false) notHere[p.file] = p.why;
    else missing[p.file] = p.why;
  });
  if (sealErr) missing['snap.json'] = 'could not write it: ' + (sealErr.code || sealErr.message);
  else kept.push('snap.json');
  var at = Date.now();
  return { v: 1, kind: 'snap', id: 'snap-' + at, seq: 1, at: at,
           folder: record.name, parts: kept, missing: missing, notApplicable: notHere };
}

/* Whether a name is one of the snaps the list shows. The one question every
 * request that names a snap asks — a file out of one, a note on one, a bundle
 * of several — so there is no second rule for what a snap is to drift from
 * snapNames. Anything that is not a string the list holds is not a snap:
 * `..`, a path, a folder made by hand, a link named like one. */
function isSnap(name) {
  return typeof name === 'string' && snapNames().names.indexOf(name) !== -1;
}

/* A snap's own record, snap.json, as everything that reads one reads it:
 * {record}, or no record and whether the file is missing rather than
 * unreadable. A snap.json is one by snapFiles' rule — a real file, never a
 * link wherever it points — and that is asked here, once, for the list, for a
 * bundle and for a note written into it. It used to be asked by the note
 * alone: a snap.json that was a link to a file outside snaps/ had its said,
 * its note and its whys listed, and carried into a bundle that leaves the rig,
 * while a note on the same folder was refused as having no snap.json. Now all
 * three say there is none, which is also what the folder's file list says. */
function snapRecord(name) {
  if (!snapFiles(name).some(function (f) { return f.file === 'snap.json'; })) {
    return { record: null, missing: true };
  }
  try {
    var record = JSON.parse(fs.readFileSync(path.join(SNAPS_DIR, name, 'snap.json'), 'utf8'));
    if (!record || typeof record.said !== 'string') throw new Error('no line in it');
    return { record: record, missing: false };
  } catch (e) {
    return { record: null, missing: e.code === 'ENOENT' };
  }
}

/* One snap: what it holds, what it is missing, and its note. The list's entry
 * for it, and the head of its section in a bundle — one description of a
 * folder, so the page and the file handed on cannot say two things about it.
 *
 * An age rather than a time, measured on this machine's clock, for the reason
 * /api/status gives: the phone reading this is not the machine that wrote it,
 * and the name already says the local time to anybody who wants it — and no
 * age at all where the stamp or the clock reading it was never set (clockAge),
 * which snaps.html says as "age unknown". */
function describeSnap(name, now) {
  var dir = path.join(SNAPS_DIR, name);
  var read = snapRecord(name);
  var record = read.record;
  var at = record && typeof record.at === 'number' ? record.at : null;
  if (at === null) {
    try { at = fs.statSync(dir).mtimeMs; } catch (e) { at = null; }
  }
  return {
    name: name,
    ageMs: clockAge(at, now),
    files: snapFiles(name),
    // Each part that is missing, and each kept with something to say about
    // it — a camera picture too old to be the one at the press. Not a part
    // that does not apply on this machine: the reader's, on the copy at home.
    problems: record && Array.isArray(record.contents)
      ? record.contents.filter(function (p) {
        return p && p.applies !== false && (!p.saved || p.why);
      })
      : [],
    // A folder with no record of its own — made by hand, by a build before
    // this one, or by a press whose snap.json could not be written — says
    // so instead of claiming a clean bill. A record that is there and
    // cannot be read — torn by a full card or a power cut mid-write — is
    // not the same answer, and is not given as if it were. And a press still
    // under way has none yet, which is not having none (stillKeeping).
    said: stillKeeping(name) ? 'still being kept, so nothing says yet what is missing'
      : record ? record.said
      : read.missing ? 'no snap.json in this folder, so nothing says what is missing'
      : 'snap.json in this folder cannot be read, so nothing says what is missing',
    // What the driver called it, if anything — see keepSnapNote.
    note: record && typeof record.note === 'string' ? record.note : null
  };
}

/* Every snap, newest first. */
function describeSnaps() {
  var found = snapNames();
  var now = Date.now();
  var snaps = found.names.slice().reverse().map(function (name) {
    return describeSnap(name, now);
  });
  return { snaps: snaps, unreadable: found.unreadable };
}

/* ---------- a note on a snap: "trip planner", "after accept" -----------------
 *
 * The driver snaps a series per offer — waiting for offers, the card, after
 * the accept, the Trip Planner — and a folder name says when each was taken,
 * not which of the four it is. So a snap can carry a few words, set on
 * snaps.html from a phone or the copy at home, and never asked for at the
 * press: 📷 on the driving screen stays one click.
 *
 * Kept in the snap's own snap.json, under `note`, so it goes where the snap
 * goes — listed with it, carried into a bundle of it, and pruned with it.
 * Rewritten through a temporary of its own and a rename, like every file this
 * server rewrites, so a list read during the write sees the record before or
 * after the note and never half of one.
 *
 * Refused, with the reason, rather than tidied: a name the list does not show
 * (isSnap); a note that is not text, is longer than SNAP_NOTE_MAX, or holds a
 * control character — a line break among them, because the note is a label
 * on one line wherever it is shown; a snap still being kept (stillKeeping);
 * and a folder with no snap.json the list can read, because writing one there
 * would make a record that says nothing about what the folder holds.
 *
 * The still-being-kept refusal is for the reason it gives, not a guard against
 * seal() writing over a note: seal() writes snap.json once, and a note is only
 * ever written into a snap.json that is there, so neither can write over the
 * other. Without it a note sent during the press is refused all the same, as
 * "this snap has no snap.json to keep a note in" (measured, with the refusal
 * taken out) — true of the folder that second and wrong about the snap, which
 * will have one in a moment. Blank, after trimming, takes the note away. */
var SNAP_NOTE_MAX = 80;

/* `done(status, reply)`, once. */
function keepSnapNote(body, done) {
  var name = body.snap;
  if (!isSnap(name)) return done(404, { ok: false, error: 'no snap by that name' });
  if (typeof body.note !== 'string') return done(400, { ok: false, error: 'a note is text' });
  var note = body.note.trim();
  // Counted the way a browser's maxlength counts, in UTF-16 units, so the box
  // on snaps.html (which is handed this limit) and this agree on every note.
  if (note.length > SNAP_NOTE_MAX) {
    return done(400, { ok: false, error: 'a note is at most ' + SNAP_NOTE_MAX
                                         + ' characters, and this one is ' + note.length });
  }
  if (/[\u0000-\u001f\u007f]/.test(note)) {
    return done(400, { ok: false, error: 'a note is one line of text' });
  }
  if (stillKeeping(name)) {
    return done(409, { ok: false, error: 'this snap is still being kept; try again in a moment' });
  }
  // The record as the list reads it — a link named snap.json is not one, and
  // nothing is read or written through it (snapRecord).
  var read = snapRecord(name);
  if (!read.record) {
    return done(409, { ok: false, error: read.missing
      ? 'this snap has no snap.json to keep a note in'
      : 'this snap\'s snap.json cannot be read, so there is nowhere to keep a note' });
  }
  var record = read.record;
  if (note) record.note = note;
  else delete record.note;
  var file = path.join(SNAPS_DIR, name, 'snap.json');
  var tmp = partName(file);
  var failed = function (err) {
    fs.unlink(tmp, function () {});
    console.error('snap: could not keep a note on ' + name + ': ' + err.message);
    done(500, { ok: false, error: 'could not keep the note: ' + (err.code || err.message) });
  };
  fs.writeFile(tmp, JSON.stringify(record, null, 2) + '\n', function (writeErr) {
    if (writeErr) return failed(writeErr);
    fs.rename(tmp, file, function (renameErr) {
      if (renameErr) return failed(renameErr);
      done(200, { ok: true, snap: name, note: note || null });
    });
  });
}

/* ---------- a snap, or a series of them, as one file to hand on -------------
 *
 * The driver shares snaps with their assistant, and a snap is six files: a
 * series of four is twenty-four, named alike in a Downloads folder. So one
 * .html instead, built when it is asked for and never kept: each picture
 * inside it as a data: URI, byte for byte; each record shown as its text and
 * carried again, byte for byte, as a data: URI behind a link that saves it.
 * Nothing in it reaches for the network and nothing in it runs — there is no
 * script — so it opens on a phone in a car park: rpi/test_dashboard.py opens
 * one off the disk in a browser at a phone's size with the network off.
 *
 * Not a <script type="application/json"> block for the records: one ends at
 * the first `</script` inside it and parses differently after a `<!--`, and
 * reader.json carries tesseract's text, which is whatever the camera saw.
 * Escaping either makes it not the file any more; a data: URI cannot be ended
 * by what is in it. The <pre> beside it is the same text, for reading: escaped
 * for HTML, and opened with a newline, which the parser drops, so a record
 * that begins with one keeps it.
 *
 * Which snaps: every name asked for has to be one the list shows (isSnap's
 * rule, snapNames), and one that is not refuses the whole request rather than
 * being left out of it — a file of three handed over as the four that were
 * chosen is a snap gone with nothing saying so. Asked twice is once. In time
 * order whatever order they were asked in, oldest first, because a series
 * reads in the order it was taken: the list's own order, which is the folder
 * names' (and so files a 1970 snap first, as the list does last). The files
 * in each are snapFiles' — real files the press writes, never a link — and
 * its line and note are snapRecord's, by the same rule.
 *
 * And finished: a snap still being kept refuses the request, 409, as a note
 * on it is refused (stillKeeping). Its screenshot can be part way written,
 * and a file that leaves the rig would carry half a picture as the rig's
 * screen. Refused rather than left out, for the reason a name the rig does
 * not have is.
 *
 * Streamed a snap at a time, each file read without blocking, so a long
 * series neither holds the event loop — the driving screen's event stream
 * rides it — nor every picture in memory at once. The next snap is not read
 * until the one before it has gone out to the phone: res.write said "full"
 * otherwise, and a phone on a slow link was still taking the first snap of a
 * hundred while the rest were read in behind it, all held in the Pi's memory
 * (rpi/test_server.py stops reading a bundle part way and measures this). A
 * file that cannot be read by the time its turn comes, a snap pruned while
 * the bundle was being built among them, is said in its place: the reply was
 * sent as 200 before it was read, so the file has to say it. */
function snapBundle(asked) {
  var want = asked === undefined ? [] : [].concat(asked);
  if (!want.length) return { status: 400, error: 'name a snap to bundle: ?snap=<folder>' };
  for (var i = 0; i < want.length; i++) {
    if (!isSnap(want[i])) return { status: 404, error: 'no snap named ' + JSON.stringify(want[i]) };
    if (stillKeeping(want[i])) {
      return { status: 409, error: 'snap ' + JSON.stringify(want[i])
                                   + ' is still being kept; try again in a moment' };
    }
  }
  return { names: snapNames().names.filter(function (n) { return want.indexOf(n) !== -1; }) };
}

// What each file a press writes is, in a few words, for the two places that
// have to say: snaps.html, as each picture's alt text, and a bundle, which is
// opened with no rig to ask — under each picture and above each record. Plain
// words, written into a bundle as they are, so no markup character and no
// double quote.
var SNAP_ABOUT = {
  'panel.png': 'the rig\'s screen',
  'camera.jpg': 'the camera\'s last picture',
  'reader.jpg': 'the crop the reader last read',
  'status.json': 'what /api/status said at the press',
  'reader.json': 'the scanner\'s account of its last read',
  'snap.json': 'what the press kept, and why anything is missing',
  'map.jpg': 'the newest offer\'s map band, kept for a study',
  'map.json': 'where that map band came from',
  'frame.jpg': 'the camera\'s newest full-resolution frame',
  'build.json': 'the commit the rig runs, and how long it has been up',
  'reads.json': 'the scanner\'s last ten reads',
  'searches.json': 'what the NucBox was asked for each held order, and said',
  'mapwalk.json': 'what Map view last drew',
  'held.json': 'the held orders as stored, their owners and clocks, and the finishing watches',
  'journal-tail.jsonl': 'the last fifty rows of the journal',
  'gps.json': 'the last ten minutes of GPS fixes',
  'health.json': 'the last ten minutes of the Pi\'s health'
};
// Which of them are pictures, in the order they are laid side by side — on
// snaps.html, which is handed this list, and at the head of a bundle's
// section, before the records.
function isPicture(file) {
  return /^image\//.test(TYPES[path.extname(file)] || '');
}
var SNAP_PICTURES = SNAP_FILES.filter(isPicture);
var BUNDLE_ORDER = SNAP_PICTURES.concat(SNAP_FILES.filter(function (f) { return !isPicture(f); }));

// Text, never an attribute: the three characters markup can start with, and
// not a quote, which status.json is full of. A bundle is read as text by
// somebody's assistant as often as it is opened in a browser, and every key
// written as &quot;scanner&quot; made the records unreadable that way. The
// attributes a bundle writes are folder names and SNAP_ABOUT, and neither can
// hold a quote.
function escapeHtml(text) {
  return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

// Its own colours, not styles.css: nothing outside the file can be reached.
var BUNDLE_CSS = [
  ':root { color-scheme: light dark; }',
  'body { margin: 0 auto; max-width: 900px; padding: 12px 16px 40px;',
  '       font: 15px/1.45 system-ui, sans-serif; }',
  'h1 { font-size: 19px; margin: 0 0 6px; }',
  'h2 { font-size: 17px; margin: 0; font-variant-numeric: tabular-nums; }',
  // A note is any 80 characters, and 80 with no space in them ran a heading
  // off the side of every screen rpi/test_layout.py opens this on.
  'h1, h2, .toc { overflow-wrap: anywhere; }',
  'h2 .note { font-weight: 400; }',
  'section { border-top: 1px solid #8886; padding: 14px 0 6px; }',
  '.said { margin: 4px 0 10px; }',
  '.lost { color: #c33; }',
  'figure { margin: 0 0 12px; }',
  'img { display: block; max-width: 100%; height: auto; border: 1px solid #8886;',
  '      border-radius: 6px; }',
  'figcaption, summary, .lead, .toc { font-size: 14px; }',
  'summary { padding: 10px 0; cursor: pointer; }',
  'pre { margin: 0 0 6px; padding: 8px; border-radius: 6px; background: #8882;',
  '      font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; }',
  'details a { display: inline-block; padding: 10px 0; }'
].join('\n');

function bundleHead(snaps) {
  var one = snaps.length === 1;
  var title = one
    ? '📷 Snap ' + snaps[0].name + (snaps[0].note ? ' — ' + snaps[0].note : '')
    : '📷 ' + snaps.length + ' snaps, ' + snaps[0].name + ' to ' + snaps[snaps.length - 1].name;
  var head = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
    + '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
    + '<title>' + escapeHtml(title) + '</title>\n<style>\n' + BUNDLE_CSS + '\n</style>\n'
    + '</head>\n<body>\n<h1>' + escapeHtml(title) + '</h1>\n'
    + '<p class="lead">' + (one ? 'Every file kept for this snap'
                                : 'Every file kept for each of these snaps, oldest first')
    + ': the pictures as they are, and each record as its text, with the file itself'
    + ' behind the link under it.</p>\n';
  // ...and the build the newest of them was taken on (one snap's is at the
  // top of its own section).
  if (!one) head += bundleBuild(snaps[snaps.length - 1].name);
  if (!one) {
    head += '<ol class="toc">\n' + snaps.map(function (s) {
      return '<li><a href="#' + s.name + '">' + s.name
           + (s.note ? ' — ' + escapeHtml(s.note) : '') + '</a></li>\n';
    }).join('') + '</ol>\n';
  }
  return head;
}

/* The build the snap was taken on (build.json), one line at the top of its
 * section, or nothing for a snap from before it was kept. */
function bundleBuild(name) {
  if (!snapFiles(name).some(function (f) { return f.file === 'build.json'; })) return '';
  try {
    var b = JSON.parse(fs.readFileSync(path.join(SNAPS_DIR, name, 'build.json'), 'utf8'));
    return '<p class="build">Build: ' + escapeHtml(b.commit || 'unknown')
      + (b.subject ? ' — ' + escapeHtml(b.subject) : '') + (b.why ? ' (' + escapeHtml(b.why) + ')' : '')
      + '; server up ' + escapeHtml(spellAge(b.upMs || 0))
      + (typeof b.machineUpS === 'number' ? ', machine up ' + escapeHtml(spellAge(b.machineUpS * 1000)) : '')
      + '</p>\n';
  } catch (e) {
    return '<p class="build lost">build.json could not be read</p>\n';
  }
}

/* One snap's section, `done(html)` once its files have been read in turn. */
function bundleSection(snap, done) {
  var have = snap.files.map(function (f) { return f.file; });
  var files = BUNDLE_ORDER.filter(function (f) { return have.indexOf(f) !== -1; });
  var html = '<section id="' + snap.name + '">\n<h2>' + snap.name
    + (snap.note ? ' <span class="note">— ' + escapeHtml(snap.note) + '</span>' : '')
    + '</h2>\n<p class="said">' + escapeHtml(snap.said) + '</p>\n'
    + bundleBuild(snap.name);
  var i = 0;
  (function next() {
    if (i === files.length) return done(html + '</section>\n');
    var file = files[i++];
    var about = file + ' — ' + SNAP_ABOUT[file];
    fs.readFile(path.join(SNAPS_DIR, snap.name, file), function (err, data) {
      if (err) {
        html += '<p class="lost">' + about + ': could not be read when this file was made ('
              + escapeHtml(err.code || err.message) + ')</p>\n';
        return next();
      }
      // Each file's size is in snap.json, which is in here too; said again
      // beside each picture it would be a second formatter of a size to keep
      // in step with snaps.html's.
      var uri = 'data:' + SNAP_TYPES[path.extname(file)].split(';')[0] + ';base64,'
              + data.toString('base64');
      if (isPicture(file)) {
        html += '<figure><img src="' + uri + '" alt="' + SNAP_ABOUT[file]
              + '"><figcaption>' + about + '</figcaption></figure>\n';
      } else {
        html += '<details><summary>' + about + '</summary>\n<pre>\n'
              + escapeHtml(data.toString('utf8')) + '</pre>\n<a download="' + snap.name + '-'
              + file + '" href="' + uri + '">save ' + file + ' as it is on the rig</a>'
              + '</details>\n';
      }
      next();
    });
  }());
}

/* The bundle, answered. `names` are snapBundle's: checked, and in time order. */
function sendSnapBundle(res, names) {
  var now = Date.now();
  var snaps = names.map(function (name) { return describeSnap(name, now); });
  // The snap's own name, which is what it is called everywhere else: on the
  // list, in the journal row, and in the per-file downloads on snaps.html.
  var file = (names.length === 1 ? names[0] : names[0] + '_to_' + names[names.length - 1])
           + '.html';
  res.writeHead(200, {
    'Content-Type': 'text/html; charset=utf-8',
    'Content-Disposition': 'attachment; filename="' + file + '"',
    'Cache-Control': 'no-store'
  });
  res.write(bundleHead(snaps));
  var i = 0;
  (function next() {
    if (i === snaps.length) return res.end('</body>\n</html>\n');
    bundleSection(snaps[i++], function (html) {
      // The next snap once this one is on its way, and not before: see
      // "Streamed a snap at a time" above. A phone that gives up on the
      // download stops the reading with it, there being no drain after that.
      if (res.write(html)) return next();
      res.once('drain', next);
    });
  }());
}

function send(res, status, body, headers) {
  res.writeHead(status, Object.assign({ 'Cache-Control': 'no-cache' }, headers || {}));
  res.end(body);
}

// Every JSON answer, said once. Fifty-five answers spelled this out whole —
// the stringify and the same Content-Type literal — and a copy that dropped the
// charset, or put a header before it, would have been one route answering
// differently from its neighbours with nothing to say so. `extra` rides after
// the type, as the copies that added a Cache-Control had it. (EARNINGS_JSON's
// two keep their named set: it is one set, not a copy.)
function sendJson(res, status, obj, extra) {
  send(res, status, JSON.stringify(obj),
       Object.assign({ 'Content-Type': 'application/json; charset=utf-8' }, extra || {}));
}

// Anything thrown while routing becomes a 500 for that one request instead of
// the end of the process. This server is the scanner's parent — when it dies
// the child's next stdout write gets EPIPE and the camera side goes down with
// it, so a single malformed URL took out the whole rig and nothing restarted
// it: install-service.sh supervises scan_pi.py, and the documented way to run
// the site is a bare `npm start`. rpi/README.md promises the site keeps serving
// while the scanner comes and goes; that promise cannot survive the web server
// being the fragile half.
/* A request that changes something, sent by a page on ANOTHER site.
 *
 * Nothing here has a password: the rig is reached over the car's own wifi
 * and the tailnet, and that is the whole of its access control. But a browser
 * on that network will carry out a form or a fetch any web page tells it to,
 * and a plain POST needs no CORS permission to be SENT — only to read the
 * answer. So any page open on the driver's phone or the desktop could press
 * Took, Drop, a restart or a settings change on the rig without the driver
 * knowing (the code review of 20 Dec 2026).
 *
 * The browser says where a request came from. Sec-Fetch-Site (every current
 * browser) is "same-origin" for this server's own pages and "none" for one a
 * person started; anything else is another site, refused. A browser too old
 * to send it still sends Origin on a POST, so then a foreign Origin is
 * refused instead: compared with Host, or X-Forwarded-Host where a proxy put
 * the server behind another name. A request with neither is not from a
 * browser page at all — the sync, the NucBox's tools, curl — and is let
 * through as before, which is why this is a check on the browser's word and
 * not a token: a token would need every one of those changed with it. GET and
 * HEAD change nothing and are never refused. */
var CROSS_SITE_OK = ['same-origin', 'none'];
function crossSite(req) {
  var m = req.method;
  if (m === 'GET' || m === 'HEAD' || m === 'OPTIONS') return false;
  var h = req.headers || {};
  var site = h['sec-fetch-site'];
  if (site) return CROSS_SITE_OK.indexOf(String(site).toLowerCase()) < 0;
  var origin = h.origin;
  if (!origin) return false;
  if (origin === 'null') return true;
  var host;
  try { host = new URL(origin).host.toLowerCase(); } catch (e) { return true; }
  var mine = [h.host, h['x-forwarded-host']].filter(Boolean)
    .map(function (v) { return String(v).split(',')[0].trim().toLowerCase(); });
  return mine.indexOf(host) < 0;
}

function handler(req, res) {
  try {
    if (crossSite(req)) {
      console.error('refused a ' + req.method + ' ' + String(req.url).split('?')[0]
                    + ' sent by another site (' + (req.headers.origin || req.headers['sec-fetch-site']) + ')');
      return sendJson(res, 403, { ok: false, error: 'refused: sent by another site' });
    }
    // The lite edition's shut doors, `/` to its panel, and /api/lite (which
    // answers in either mode). Nothing here when it is not lite but that one.
    if (Lite.answer(LITE, req, res, send)) return;
    route(req, res);
  } catch (e) {
    console.error('request failed: ' + req.method + ' ' + req.url + ' — ' + e.message);
    try {
      send(res, 500, 'server error', { 'Content-Type': 'text/plain' });
    } catch (ignored) {
      // Headers already went out. Nothing to say; just do not take the process
      // down over it.
    }
  }
}

/* Where a mark was pressed: the only three places one can be.
 *
 *   panel   the driving screen's Took, pressed in the car, about the last
 *           offer on record;
 *   offers  the ✓ and the hide buttons on the offers page, pressed parked, on
 *           whichever row the driver went looking for;
 *   review  "Close the shift" on the same page, which asks about every card
 *           the panel cleared on the newest day that nobody has answered for.
 *
 * Kept because the ticks are a sample and HOW it was chosen is where it
 * leans. On the owner's week 31 of 1,166 offers carry a tick, and the advice
 * rests every figure about the driver's own decisions on those 31: 24 ACCEPT,
 * 5 CLOSE CALL, 2 PASS — whichever cards the driver remembered to tick, and
 * nothing on file says where each press was made. The review asks about all
 * of a day's cleared cards instead, so the two kinds of answer will not be the
 * same population, and a row that cannot say which it is cannot be counted
 * apart from the other later.
 *
 * Nothing folds `via` onto an offer and no figure reads which surface it
 * names. The fold reads one thing about it, its ABSENCE: a `false` with no
 * `via` was written by a page from before Passed existed, and is a take-back
 * (see latestPerOfferUncached).
 *
 * A fixed set, and anything else is REFUSED before a byte is written, never
 * stored and never dropped. Stored, it would be the free-text field the
 * handler below promises this unauthenticated endpoint does not have. Dropped
 * quietly, a page that misspelt its own name would go on writing marks with
 * no provenance and look as though it worked. Absent stays legal, because
 * every mark already in a journal was written without it. */
var MARK_VIA = ['panel', 'offers', 'review'];

/* ...and which of them may put an order in the car or take one out: the
 * driving panel's Took, and a page old enough to send no `via`. The offers
 * page's ✓ and Close the shift's Took and Passed are answers about a card for
 * the record — a REVIEW of the shift, made parked or at home — and the mark
 * row is all they write. Before this either of them, ticking the card still on
 * the slot, put it in the car: measured at f80d0c2, an order delivered and
 * Drop pressed, then Close the shift's Took on the next card, and /api/status
 * held it; and an offers-page ✓ on the card of the order already in the car
 * rebuilt that order from its card, its ⌖ end gone back to the card's.
 *
 * Since the owner's decision of 19 Oct 2026 the offers page's ✓ on a RECENT
 * card is a ✓ Took on that card, and its take-back on an order in the car is
 * Drop: see offersTickHolds. Not through here — that is a question about one
 * card and the clock, not about the surface — and an offers-page ✓ on the
 * order already in the car still rebuilds nothing ('inCar'). */
function marksTheHold(via) {
  return via === undefined || via === 'panel';
}

/* When the card a Took names came onto the slot: offerAt while it is still
 * the card there, else the time kept for it in scanner.offerAts, else null.
 * A ✓ Took from a panel that has fallen behind names the card BEFORE the one
 * on the slot (the mark handler's `offered` copy), and was dated from the
 * newer card's offerAt — so its clock (holdEnds) started at a card it was not.
 * Measured at f80d0c2: a card up for 3.0 s before the next, then Took on it,
 * and the order said it had been held 11 ms. */
var OFFER_ATS_MAX = 8;

function cardArrivedAt(id) {
  if (scanner.offer && scanner.offer.id === id && scanner.offerAt) return scanner.offerAt;
  var hit = scanner.offerAts.filter(function (c) { return c.id === id; })[0];
  return hit ? hit.at : null;
}

/* --- the offers page's ✓ on a RECENT card puts that order in the car --------
 *
 * The owner's decision of 19 Oct 2026: "It will only map an order of the last
 * card it scanned; offer cards can move very fast, making it easy to miss.
 * Make it so I can map and scan from the offers page where the information is
 * recorded, when I press the green check box that is already there." The
 * panel's ✓ Took names the card on the slot (or the panel's copy of the one
 * before it), and the driver paging fast past a card they accepted on the
 * phone has nothing left on the panel to press for it.
 *
 * So the offers page's ✓ (via 'offers') on a card that is RECENT is a ✓ Took
 * on that card: the same path below the mark handler's `marked` — the hold
 * from the card's reading as the slot had it (pay, minutes, miles, pickup,
 * dropoff, pickupLine, the add-on flag, the card's fix and disc: cardOf),
 * placeTook's replacement and add-on rules, the assembler told, the GPS drop
 * and pickup searches armed by setHeld. It is a press on one named card, so it
 * is not a silence read as an accept (AUDITS.md, Settled), and it names the
 * card itself, so it is not Plan 2.1's hold on the previous card by timing.
 *
 * RECENT, both of these (offersTickHolds, the named checks):
 *   heldStillInForce  the card's own hold would still be in force now had it
 *                     been Took'd the moment it arrived: holdEnds from its
 *                     arrival (the time cardArrivedAt keeps for it), its own
 *                     clock — no stated time is never in force;
 *   noLaterTook       no ✓ Took of another card was pressed after it arrived
 *                     (tookPresses, the last TOOK_PRESSES_MAX; a restart
 *                     forgets the cards as well): the driver went on to take a later
 *                     job, and putting this one in the car now would replace
 *                     or stack onto that one on a review's word.
 * And the server must still have the card's reading (offerCards, process
 * memory like the slot and offerAts): the offers page's row is the journal's
 * vote over every reading (bestReading), which carries no pickupLine, app,
 * screen or multiOrder, so a hold built from it would arm what a Took on the
 * same card would not. After a restart the tick records only, and says so.
 *
 * Anything else is today's behaviour: the mark row and nothing more, and the
 * reply says why (`car.why`: 'unseen', 'untimed', 'old', 'later', 'inCar')
 * for the page to say. The mark row of one that held says `inCar: true`, and
 * the order says `tookOn: 'offers'`, so a reader can tell it from a review
 * label (the shift report in tools/ times it as a Took). Close the shift's Took and
 * Passed (via 'review') are unchanged: they answer for a whole day's cards.
 *
 * Taking it back is Drop: the ✓ pressed again (or the page's Undo of a ✓) on
 * an order in the car puts that order down with a drop row `by: 'offers'`
 * (putDown), whichever surface put it there. */
var OFFER_CARDS_MAX = 120;
var offerCards = [];
var TOOK_PRESSES_MAX = 16;
var tookPresses = [];

// The latest reading of a card the slot held, against when it last came up
// (the slot's offerAt, as offerAts keeps it). Newest last.
function keepOfferCard(card, at) {
  offerCards = offerCards.filter(function (c) { return c.id !== card.id; })
    .concat([{ id: card.id, at: at, card: card }]).slice(-OFFER_CARDS_MAX);
}

// Every ✓ Took that put an order in the car, the panel's or this page's.
function keepTookPress(id, at) {
  tookPresses = tookPresses.concat([{ id: id, at: at }]).slice(-TOOK_PRESSES_MAX);
}

// (offersTickHolds asks this only of a card with minutes, so holdEnds has an end.)
function heldStillInForce(card, at, now) {
  return now <= holdEnds({ minutes: typeof card.billedMinutes === 'number'
                             ? card.billedMinutes : card.minutes,
                           acceptedAt: at });
}

// Every Took is in tookPresses (keepTookPress). The orders held are not asked
// as well: after a restart offerCards is empty, so no card this asks about
// can have come up before a Took that tookPresses has forgotten.
function noLaterTook(id, at) {
  return !tookPresses.some(function (t) {
    return t.id !== id && typeof t.at === 'number' && t.at > at;
  });
}

// {card, at} for a tick that puts the order in the car, else {why}.
function offersTickHolds(id, now) {
  var kept = offerCards.filter(function (c) { return c.id === id; })[0];
  if (!kept) return { why: 'unseen' };
  var card = kept.card;
  var inCar = heldOrders(now).some(function (h) {
    return h.id === id || (card.heldCard && holdIdOf(h) === card.heldCard);
  });
  if (inCar) return { why: 'inCar' };
  var minutes = typeof card.billedMinutes === 'number' ? card.billedMinutes : card.minutes;
  if (!(typeof minutes === 'number' && minutes > 0)) return { why: 'untimed' };
  if (!heldStillInForce(card, kept.at, now)) return { why: 'old' };
  if (!noLaterTook(id, kept.at)) return { why: 'later' };
  return { card: card, at: kept.at };
}

/* --- the NucBox's map services: a search and a router, at home -------------
 *
 * The NucBox runs Nominatim (Georgia) and OSRM (car profile, Georgia) behind
 * Tailscale. Two settings name them, and they are this server's settings the
 * way PORT, JOURNAL and SYNC_TOKEN are: its environment, set where the server
 * is started (the unit's `Environment=` lines, or Start.sh on the owner's
 * rig). Empty by default, and empty is today: GET /api/nbx answers both false,
 * the two endpoints below answer "not set here", and no page asks either.
 *
 *   NUCBOX_SEARCH   Nominatim's base, e.g. http://100.x.y.z:8088
 *   NUCBOX_ROUTER   OSRM's base,      e.g. http://100.x.y.z:5000
 *   NUCBOX_STREETS  the NucBox's own server.js, which answers where two
 *                   streets meet and the stretch of one from its street
 *                   index (NUCBOX_STREETS_FILE there), e.g.
 *                   http://100.x.y.z:8080
 *                   (the NucBox's Tailscale address)
 *
 * On the NucBox itself the same endpoints work against its own copy
 * (http://127.0.0.1:8088, :5000 and :8080), because nothing here knows which
 * machine it is on.
 *
 * WHY THROUGH HERE AND NOT FROM THE BROWSER. The panel is served from this
 * machine and is all that talks to it; a browser asking the NucBox directly
 * would need the NucBox's address in the page, Tailscale on whatever opened
 * the page, and CORS on two servers nobody configured for it. And this is
 * the one place that can say plainly when the NucBox did not answer, with
 * the reason, rather than a page seeing a failed fetch.
 *
 * NOT AN OPEN PROXY. Two fixed paths upstream, with only the parameters they
 * need, each checked for shape; anything else is refused by name before a
 * byte leaves. The browser cannot choose the host, the path, the format or
 * the limit. Security is out of scope on this rig (it is all behind a VPN),
 * but a relay that forwards whatever it is handed is a different thing from
 * an endpoint that answers one question, and it costs nothing to be the
 * second. */
function nbxBase(name) {
  var v = String(process.env[name] || '').trim();
  if (!v) return null;
  var u;
  try { u = new URL(v); } catch (e) { u = null; }
  if (!u || (u.protocol !== 'http:' && u.protocol !== 'https:')) {
    // Said at startup and treated as unset, so a typo is not a silent
    // "unreachable" on every press of the map.
    console.error(name + ' is not an http(s) URL (' + v + '), so it is ignored');
    return null;
  }
  return v.replace(/\/+$/, '');
}
var NBX = { search: nbxBase('NUCBOX_SEARCH'), route: nbxBase('NUCBOX_ROUTER'),
            streets: nbxBase('NUCBOX_STREETS') };
// Lite: no NucBox, whatever the environment names — "not set here" is the
// state every NucBox path below already handles (lite/lite.js noNucbox).
if (LITE) Lite.noNucbox(NBX);
// Which setting names each relayed question's service, for the words.
var NBX_SETTING = { search: 'NUCBOX_SEARCH', route: 'NUCBOX_ROUTER', table: 'NUCBOX_ROUTER',
                    cross: 'NUCBOX_STREETS',
                    stretch: 'NUCBOX_STREETS', named: 'NUCBOX_STREETS',
                    whole: 'NUCBOX_STREETS', tail: 'NUCBOX_STREETS' };
// The questions the NucBox's street index answers (streetsRoute there, the
// relay and doorChain and searchHeldStreet here). 'tail' is a store's street
// printed short (streets.js tail, pickupTail; the owner's snap of 2 Nov): a
// NucBox still on an older copy of this server answers it 404, which the rig
// takes as no answer, and the pickup is refused as it was before.
var STREET_ASKS = ['cross', 'stretch', 'named', 'whole', 'tail'];
/* Short, because the one caller is a panel read while driving and the
 * alternative it falls back to is already there. Three seconds is chosen,
 * not measured: nobody has timed the real install over Tailscale, and a
 * NucBox that takes longer than this to name ten branches is one the driver
 * is better off not waiting for. NUCBOX_TIMEOUT_MS moves it (the suites use
 * it). */
var NBX_TIMEOUT_MS = Number(process.env.NUCBOX_TIMEOUT_MS) > 0
  ? Number(process.env.NUCBOX_TIMEOUT_MS) : 3000;
/* A small cache of answers, in memory only. The NucBox's data changes when
 * the driver re-imports Georgia, not between two presses, and a card re-read
 * forty times a second must not ask forty times. Only answers are kept — a
 * NucBox that did not answer is asked again next time. Oldest out first. */
var NBX_CACHE_MAX = 500;
var nbxCache = new Map();
/* The most an answer may be. Ten search results in jsonv2's shape, each with
 * the real install's "McDonald's, 2700, Gusty Hill Road Southeast, ..." name,
 * are 4,891 bytes (measured on tests/fake-nucbox.js); a three-point route
 * with overview=false and 84-character waypoint hints is 786. With the road's
 * shape asked for too (overview=simplified, nbxRoute) a route carries one
 * point per bend OSRM kept, about 23 bytes each as GeoJSON — an estimate,
 * not measured on the real install — so NBX_LINE_MAX's 5,000 points is
 * about 115 kB, inside this. Anything near this is not one. */
var NBX_BODY_MAX = 256 * 1024;

/* --- whether each NucBox service is answering (the owner, 22 Oct) ----------
 *
 * The 22 Oct snap: an order held on a card's corner, and the map drew
 * nothing — with no word anywhere on the panel about whether the NucBox's
 * street index (its own server.js on 8081, which a reboot does not restart),
 * its Nominatim or its router was answering. Each set service now has a
 * state: up or down, why, and since when. Two ways in:
 *   - every real question's outcome (nbxAskOnce): an answer is up; a failure
 *     counts, and TWO in a row are down — one slow search past the timeout
 *     is a question's trouble, not the service's;
 *   - a probe every NBX_PROBE_MS (60 s, chosen; NUCBOX_PROBE_MS moves it, 0
 *     stops it) of a path that answers JSON whenever the service runs and
 *     costs it nothing: Nominatim's /status, the street index's /api/streets
 *     (which also says whether an index is LOADED: a server up with none is
 *     down for this), and the router's /health (no such route on OSRM: its
 *     JSON refusal is the answer). A probe's failure counts the same as a
 *     question's: two in a row, whichever asked, are down (10 Dec 2026).
 * Said on the heartbeat (`nucboxDown`, the services down by name) and in
 * /api/status (`nucbox`, the whole state). Nothing about any address. */
var NBX_PROBE_MS = process.env.NUCBOX_PROBE_MS !== undefined
  && isFinite(Number(process.env.NUCBOX_PROBE_MS))
  ? Math.max(0, Number(process.env.NUCBOX_PROBE_MS)) : 60000;
var NBX_PROBE_PATH = { search: '/status?format=json', route: '/health',
                       streets: '/api/streets' };
var nbxHealth = {};

// The service a question goes to, by the base it was built on, or null.
function nbxServiceOf(target) {
  var names = ['search', 'route', 'streets'];
  for (var i = 0; i < names.length; i++) {
    var base = NBX[names[i]];
    if (base && (target === base || target.indexOf(base + '/') === 0)) return names[i];
  }
  return null;
}

/* THE WALL CLOCK STEPPED since the last note, in ms (+ forward), or 0. The Pi
 * has no real-time clock: after a reboot it runs from the time saved at the
 * last shutdown and steps when NTP answers — after the owner's 26 Oct shift
 * the reboot's GPS log shows the step, 3,285 s forward, twelve seconds after
 * gpspipe started — and every `since` noted before it is on the old clock: a
 * service up since before the step said so as "up since" nearly an hour
 * before the server started. A step is the wall clock's move against the monotonic one between
 * two notes, past NBX_CLOCK_STEP_MS (60 s: more than a probe's own delay, far
 * less than any step worth naming). */
var NBX_CLOCK_STEP_MS = 60000;
var nbxClockAt = null;

function nbxClockStep(now) {
  var hr = process.hrtime();
  var mono = hr[0] * 1000 + hr[1] / 1e6;
  var was = nbxClockAt;
  nbxClockAt = { wall: now, mono: mono };
  if (!was) return 0;
  var step = (now - was.wall) - (mono - was.mono);
  return Math.abs(step) > NBX_CLOCK_STEP_MS ? Math.round(step) : 0;
}

function nbxNote(service, err, probe) {
  if (!service) return;
  var now = Date.now();
  // ...and on a step, every service's `since` is moved by it, onto the clock
  // the server now has, rather than reported from the clock it had (the
  // owner, after 26 Oct). Small and here alone: nothing else in /api/status
  // is re-stamped.
  var step = nbxClockStep(now);
  if (step) {
    Object.keys(nbxHealth).forEach(function (s) {
      if (typeof nbxHealth[s].since === 'number') nbxHealth[s].since += step;
      if (typeof nbxHealth[s].at === 'number') nbxHealth[s].at += step;
      // ...and when its run of failures began (nbxOffStep), the same way.
      if (typeof nbxHealth[s].failSince === 'number') nbxHealth[s].failSince += step;
    });
    if (nbxOff) nbxOff.since += step;
    console.log('nucbox health: the clock stepped ' + Math.round(step / 1000)
                + ' s; each service\'s "since" moved with it');
  }
  var h = nbxHealth[service] || (nbxHealth[service] = { up: null, why: null, since: now,
                                                        at: now, fails: 0 });
  h.at = now;
  h.fails = err ? h.fails + 1 : 0;
  /* Two failures in a row, probe or question alike, before a service reads
   * down. A probe's one failure used to be down at once, and the owner's snap
   * of 10 Dec 2026 is what that cost: search and streets each missed one 3 s
   * timeout while route had answered three seconds before, and the panel
   * said "NucBox: search, streets down" until the next probe a minute later,
   * about services that were up. The second failure comes from whichever
   * asks next, a question or the probe; one answer between the two starts
   * the count again. (`probe` is kept in the signature for the callers; it
   * no longer changes how many failures make down.) */
  var up = err ? (h.fails >= 2 ? false : h.up) : true;
  var was = h.up;
  if (up !== h.up) h.since = now;
  h.up = up;
  // Why the LAST failure failed, kept from the first one on rather than only
  // once down: /api/status says what the first slow answer was while the
  // service still reads up, so a second one that makes it down is not the
  // only trace (`fails` and `failSince` beside it, nbxHealthOut).
  h.why = err ? String(err) : null;
  // ...and, for the whole NucBox out of reach (nbxOffStep), when this run of
  // failures began and what kind each was. Kept apart from `since` and
  // `up`: one failed question is not "down" (two in a row are), but it IS
  // the first second of an outage, and the 9 Nov line says the time the
  // NucBox stopped answering, not the time the second probe agreed.
  if (err) {
    if (h.failSince === undefined || h.failSince === null) h.failSince = now;
    h.kind = nbxWhyKind(err);
  } else {
    h.failSince = null;
    h.kind = null;
  }
  nbxOffStep(now);
  // A service answering again after it was down: the pins it refused are
  // asked again (nbxRecoverSoon), not left to their next retry.
  if (!err && was === false) nbxRecoverSoon();
}

/* --- the NucBox out of reach altogether (the owner's 9 Nov shift) -----------
 *
 * Every pin of that evening failed — the rig's log has `pin: none pickup …
 * "NucBox down"` and `pin: none end … "NucBox down"` for every order from
 * 19:12 to 00:27 EST — while the NucBox itself was up all night (17 days of
 * uptime, its streets relay active since 7 Nov). The car's hotspot had run out
 * of data: the rig was on Wi-Fi with no internet behind it, so Tailscale could
 * not reach home. The panel's only word for it was healthNote's "NucBox:
 * down", grey, in the status row's small type beside the takings, and the
 * owner's account is that nothing on the panel said so; the scanner went on
 * reading offers, and each order's end was asked once more after 30 s and
 * then never again.
 *
 * So the state "OFF": EVERY service that is set (search, route, streets) has
 * failed every question and probe since some moment, and that moment is at
 * least NBX_OFF_MS ago. One service down while the others answer is that
 * service (the 26 Oct street index on 8081) and stays the existing "NucBox:
 * streets down"; all of them at once for a minute is the road to the NucBox,
 * and that is what the panel's line and the log's say. `since` is the LAST of
 * the services' first failures — the moment all of them were failing — so a
 * street index dead since the afternoon does not date an evening's outage.
 *
 * 60 s is chosen, not measured: the probe runs every NBX_PROBE_MS (60 s), so
 * it is the second probe failing that says it, never one slow answer; and a
 * minute without pins is not yet worth a line on a panel read while driving.
 * NUCBOX_OFF_MS moves it (the suite's minute is shorter). */
var NBX_OFF_MS = envNumber('NUCBOX_OFF_MS', 60000);
var nbxOff = null;           // {since, services, why, kind, rigOffline} while off
var nbxOffTimer = null;

/* What a failed question's sentence says went wrong, as {kind, words}: the
 * kinds the 9 Nov question needs told apart. Read off nbxAskOnce's own
 * sentences, which carry the request error's code in brackets:
 *   'timeout'      nothing came back inside NBX_TIMEOUT_MS: a Tailscale peer
 *                  that cannot be reached drops the packets, so this is the
 *                  hotspot-out-of-data case (the connection never answers);
 *   'dns'          ENOTFOUND / EAI_AGAIN: the NucBox's NAME could not be
 *                  looked up (a MagicDNS name with no tailnet behind it);
 *   'refused'      ECONNREFUSED: something answered at that address and
 *                  refused — the NucBox is reached, its service is not
 *                  running;
 *   'unreachable'  ENETUNREACH / EHOSTUNREACH: the kernel has no route to it
 *                  at all; `net` is ENETUNREACH, no route to the network;
 *   'answered'     anything else (an HTTP 503, not JSON...): the NucBox
 *                  reached and saying no. */
function nbxWhyKind(err) {
  var s = String(err || '');
  if (/did not answer within/.test(s)) {
    return { kind: 'timeout', words: 'timed out after ' + (NBX_TIMEOUT_MS / 1000) + ' s' };
  }
  if (/\b(ENOTFOUND|EAI_AGAIN|EAI_NONAME|EAI_FAIL)\b/.test(s)) {
    return { kind: 'dns', words: 'name lookup failed' };
  }
  if (/\bECONNREFUSED\b/.test(s)) return { kind: 'refused', words: 'refused' };
  if (/\b(ENETUNREACH|EHOSTUNREACH)\b/.test(s)) {
    return { kind: 'unreachable', words: 'network unreachable', net: /\bENETUNREACH\b/.test(s) };
  }
  return { kind: 'answered', words: s.replace(/^the NucBox /, '') };
}

// The set services, in the order the log and the panel name them.
function nbxSetServices() {
  return ['search', 'route', 'streets'].filter(function (s) { return !!NBX[s]; });
}

/* Whether the whole NucBox is out of reach NOW, and the line in the log on
 * each change. Asked on every question's outcome (nbxNote), by a timer for
 * the minute's end, and by the beat and /api/status, so the state is right
 * whoever looks first. */
function nbxOffStep(now) {
  var set = nbxSetServices();
  var failing = set.length > 0 && set.every(function (s) {
    var h = nbxHealth[s];
    return h && typeof h.failSince === 'number';
  });
  var since = failing
    ? Math.max.apply(null, set.map(function (s) { return nbxHealth[s].failSince; })) : null;
  var off = failing && now - since >= NBX_OFF_MS;
  if (failing && !off && !nbxOffTimer) {
    // ...and the minute's end looked at even if nothing is asked by then
    // (NUCBOX_PROBE_MS 0, a quiet panel).
    nbxOffTimer = setTimeout(function () {
      nbxOffTimer = null;
      nbxOffStep(Date.now());
    }, Math.max(0, since + NBX_OFF_MS - now) + 5);
    if (nbxOffTimer.unref) nbxOffTimer.unref();
  }
  if (off && !nbxOff) {
    var kinds = set.map(function (s) {
      return nbxHealth[s].kind || { kind: 'answered', words: '?' };
    });
    var words = kinds.map(function (k) { return k.words; })
      .filter(function (w, i, all) { return all.indexOf(w) === i; });
    nbxOff = { since: since, services: set, why: words.join('; '),
               kind: kinds.every(function (k) { return k.kind === kinds[0].kind; })
                 ? kinds[0].kind : 'mixed',
               // Item 4 of the 9 Nov brief, "the rig offline, or only the
               // NucBox?", answered only where it is cheap AND reliable:
               // ENETUNREACH on every service is the kernel saying it has no
               // route to that network at all, which is no network on the
               // rig. The 9 Nov case itself is not that: with Tailscale up
               // its route to the tailnet exists and the packets are dropped
               // beyond it, a timeout, indistinguishable from the NucBox
               // being off without asking some host on the public internet
               // — which this rig does not do on its own (the public map is
               // asked only under a ⛶ Map press). So false there, and the
               // panel's words say "usually no internet", not "no internet".
               rigOffline: kinds.every(function (k) {
                 return k.kind === 'unreachable' && k.net;
               }) };
    console.log('nucbox: unreachable (' + set.join(', ') + ') — ' + nbxOff.why
                + ', failing since ' + clock12(since)
                + (nbxOff.rigOffline ? ' (the rig has no network)' : ''));
  } else if (!off && nbxOff) {
    // Back: said with how many pins are asked again, by the recovery run
    // that counts them (nbxRecover), once they are counted.
    nbxRecoverSoon(nbxOff);
    nbxOff = null;
  }
}

// "7:12:04 PM" on this machine's clock, for the log.
function clock12(ms) {
  var d = new Date(ms);
  var h = d.getHours() % 12 || 12;
  var two = function (n) { return (n < 10 ? '0' : '') + n; };
  return h + ':' + two(d.getMinutes()) + ':' + two(d.getSeconds())
    + (d.getHours() < 12 ? ' AM' : ' PM');
}

// "4 h 12 min", "38 min": how long an outage was, whole minutes, rounded down.
function spanWords(ms) {
  var min = Math.max(0, Math.floor(ms / 60000));
  if (min < 60) return min + ' min';
  return Math.floor(min / 60) + ' h ' + (min % 60) + ' min';
}

/* The off state for the beat and /api/status: null while the NucBox is in
 * reach (or none is set), else {since, services, why, kind, rigOffline}. The
 * panel draws its line off this (live.html nbxOffNote). */
function nbxOffOut(now) {
  nbxOffStep(now);
  return nbxOff ? { since: nbxOff.since, services: nbxOff.services.slice(), why: nbxOff.why,
                    kind: nbxOff.kind, rigOffline: nbxOff.rigOffline } : null;
}

function nbxProbe() {
  Object.keys(NBX_PROBE_PATH).forEach(function (service) {
    if (!NBX[service]) return;
    nbxAskOnce(NBX[service] + NBX_PROBE_PATH[service], function (err, body) {
      if (!err && service === 'streets' && body && body.loaded === false) {
        err = 'no street index is loaded there' + (body.error ? ' (' + body.error + ')' : '');
      }
      nbxNote(service, err, true);
    }, true);
  });
}

// The services down, by name, for the beat; [] with all up or none set.
function nbxDown() {
  return Object.keys(nbxHealth).filter(function (s) {
    return NBX[s] && nbxHealth[s].up === false;
  });
}

function nbxHealthOut() {
  var out = {};
  ['search', 'route', 'streets'].forEach(function (s) {
    var h = nbxHealth[s];
    out[s] = !NBX[s] ? null
      : h ? { up: h.up, why: h.why, since: h.since, at: h.at,
              // ...and the run of failures it is in: how many (two is down)
              // and since when, null with none (nbxNote).
              fails: h.fails, failSince: typeof h.failSince === 'number' ? h.failSince : null }
        : { up: null };
  });
  return out;
}
/* How many candidates a search asks for. Ten: enough for every branch of a
 * chain inside a disc the size of a card's distance, mostly — the real
 * install answered ten McDonald's in a 0.2-degree box round Harrowen, which
 * is exactly this many, so a list that comes back this long is said to be
 * cut (`cutAt`) and the page will not claim "only one fits" from it. */
var NBX_LIMIT = 10;
// How long a search term may be: the parser's MAX_PLACE is 60, so 120 is
// room for a whole bracketed address and nothing a page of this rig sends.
var NBX_TERM_MAX = 120;

/* ...and by SIZE as well as by count. A route with the road's shape is up to
 * NBX_LINE_MAX points, and 500 of those are not a small cache: measured at
 * f80d0c2, 500 routes of 5,000 points each (103,959 bytes an answer) through
 * /api/nbx/route left 185.5 MB of heap in use after a full collection, from
 * 6.6 MB, on a Pi that shares its memory with the camera, OpenCV and
 * Tesseract. NBX_CACHE_BYTES bounds the answers' size as JSON (what each is
 * sent as), oldest out first; an answer bigger than all of it is sent and not
 * kept. 8 MB is chosen, not measured against a need: 80 of the largest
 * routes, or every search a shift asks; the same 500 routes leave 35.8 MB
 * (the objects weigh more than their JSON). NUCBOX_CACHE_BYTES moves it (the
 * suite does). */
var NBX_CACHE_BYTES = envNumber('NUCBOX_CACHE_BYTES', 8 * 1024 * 1024);
var nbxCacheBytes = 0;
var nbxSizes = new Map();

function nbxRemember(key, value) {
  var size = Buffer.byteLength(JSON.stringify(value));
  if (nbxCache.has(key)) {
    nbxCacheBytes -= nbxSizes.get(key) || 0;
    nbxCache.delete(key);
    nbxSizes.delete(key);
  }
  if (size > NBX_CACHE_BYTES) return;
  nbxCache.set(key, value);
  nbxSizes.set(key, size);
  nbxCacheBytes += size;
  while (nbxCache.size > NBX_CACHE_MAX || nbxCacheBytes > NBX_CACHE_BYTES) {
    var oldest = nbxCache.keys().next().value;
    nbxCacheBytes -= nbxSizes.get(oldest) || 0;
    nbxCache.delete(oldest);
    nbxSizes.delete(oldest);
  }
}

/* One question to the NucBox. `done(err, parsedJson)`; `err` is always a
 * sentence about the NucBox, never about the place.
 *
 * THE TIMEOUT IS A WALL CLOCK over the whole question, connecting included.
 * It used to be req.setTimeout, which is a socket's IDLE timer and is only
 * armed on a socket that exists: against a host that never accepts (a
 * listener with its backlog full, or an address nothing routes to) it did
 * not fire at 0.5 s. Measured: on Node 22 the global agent's own 5 s socket
 * timeout ended it at 5009 ms, still saying "did not answer within 0.5 s";
 * with an Agent of Node 18's kind (no socket timeout of its own) it was still
 * waiting at 15021 ms, and the verifier saw ~127 s against 10.255.255.1 —
 * the kernel's SYN retries — the whole of it holding live.html's mapBusy, so
 * every Map press in that time returned without doing anything. A timer
 * started here, before the connect, cleared by the first ending of any kind,
 * and destroying the request when it fires, is the one thing that means
 * what the sentence says.
 *
 * ...and ONE request for one question at a time: a question asked again while
 * the first asking is still out waits for that answer (nbxAsking) instead of
 * sending a second. A card's pickup searched the moment it is read
 * (earlyDoor) and the same text asked by a ✓ Took a second later are one
 * request to the NucBox, as are Map view's question and the server's own.
 * Every waiter is answered when the one request ends, which the wall clock
 * below bounds, so the map holds nothing for longer than that. */
var nbxAsking = new Map();

function nbxAsk(target, done) {
  var waiting = nbxAsking.get(target);
  if (waiting) return waiting.push(done);
  nbxAsking.set(target, [done]);
  nbxAskOnce(target, function (err, body) {
    var all = nbxAsking.get(target) || [];
    nbxAsking.delete(target);
    // One waiter that throws must not leave the others unanswered.
    all.forEach(function (f) {
      try { f(err, body); } catch (e) {
        console.error('nucbox: an answer could not be handled: ' + (e && e.stack ? e.stack : e));
      }
    });
  });
}

function nbxAskOnce(target, done, probe) {
  var u;
  try { u = new URL(target); } catch (e) { return done('the NucBox address is not a URL'); }
  var lib = u.protocol === 'https:' ? https : http;
  var finished = false;
  var req = null;
  var timer = setTimeout(function () {
    end('the NucBox did not answer within ' + (NBX_TIMEOUT_MS / 1000) + ' s');
    if (req) req.destroy();
  }, NBX_TIMEOUT_MS);
  function end(err, body) {
    if (finished) return;
    finished = true;
    clearTimeout(timer);
    // Every real question says whether its service answered (nbxNote); a
    // probe says it itself, after reading what came back.
    if (!probe) nbxNote(nbxServiceOf(target), err, false);
    done(err, body);
  }
  req = lib.get(target, { headers: { 'Accept': 'application/json' } }, function (up) {
    var chunks = [], size = 0;
    up.on('data', function (c) {
      size += c.length;
      if (size > NBX_BODY_MAX) {
        end('the NucBox answered with more than ' + NBX_BODY_MAX + ' bytes');
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    up.on('end', function () {
      var parsed;
      try { parsed = JSON.parse(Buffer.concat(chunks).toString('utf8')); }
      catch (e) { parsed = undefined; }
      // OSRM answers its refusals as HTTP 400 with its own string `code`,
      // and they are handed on for the route reply to tell apart — there,
      // and only there (nbxRoute): "NoRoute" is an answer about the points;
      // every other code (InvalidQuery, InvalidValue, NoSegment, TooBig...)
      // is the router not answering. Any other status is the NucBox not
      // answering the question.
      if (up.statusCode !== 200
          && !(up.statusCode === 400 && parsed && typeof parsed.code === 'string')) {
        return end('the NucBox answered ' + up.statusCode);
      }
      if (parsed === undefined) return end('the NucBox answered something that is not JSON');
      end(null, parsed);
    });
    up.on('error', function (e) { end('the NucBox stopped answering (' + (e.code || e.message) + ')'); });
  });
  req.on('error', function (e) {
    end('the NucBox did not answer (' + (e.code || e.message) + ')');
  });
}

/* The one search question this rig asks the NucBox's Nominatim: `term` is
 * 'q' or 'street', `said` the checked text, `vb` a checked viewbox or null.
 * The relay below and the server's own held-end search (searchHeldEnd) both
 * build it here, so the two cannot ask differently — or miss each other in
 * nbxCache. */
function nbxSearchTarget(term, said, vb) {
  return NBX.search + '/search?format=jsonv2&limit=' + NBX_LIMIT + '&' + term + '='
       + encodeURIComponent(said)
       + (vb ? '&viewbox=' + encodeURIComponent(vb) + '&bounded=1' : '');
}

/* A Nominatim list as the page reads it: where, and what it is called (the
 * name is where a house number shows, map-view.js hasDoor) — and, for the
 * held end's place (map-view.js pickPlace, the owner's rule of 17 Oct), what
 * KIND of thing it is (jsonv2 `category`: a road is 'highway', a parking deck
 * 'amenity') and the feature's OWN name (`called`, jsonv2 `name`, '' for an
 * address with none) — and the limit,
 * as `cutAt`, when the list stopped at it (null when it did not). A full list
 * is not "every one in the box": Nominatim ranks by importance, not by
 * distance, so an eleventh inside the card's disc may be the one that was not
 * sent, and "only one fits" cannot be said of a list that was cut. */
function nbxHits(body) {
  return { ok: true, cutAt: body.length >= NBX_LIMIT ? NBX_LIMIT : null,
           hits: body.map(function (h) {
             return { lat: Number(h.lat), lon: Number(h.lon),
                      name: String(h.display_name || ''),
                      kind: typeof h.category === 'string' ? h.category : null,
                      called: typeof h.name === 'string' ? h.name : '' };
           }).filter(function (h) { return isFinite(h.lat) && isFinite(h.lon); }) };
}

/* The query, or the reason it is refused. `allowed` is every key this
 * endpoint reads; a key outside it, or one given twice, refuses the request
 * whole rather than being dropped — a page that sent it is not this one. */
function nbxQuery(req, allowed) {
  var q = url.parse(req.url, true).query;
  var others = Object.keys(q).filter(function (k) { return allowed.indexOf(k) < 0; });
  if (others.length) return { error: 'refused: ' + others.join(', ') };
  var twice = Object.keys(q).filter(function (k) { return typeof q[k] !== 'string'; });
  if (twice.length) return { error: 'given more than once: ' + twice.join(', ') };
  return { q: q };
}

// "lon,lat" — finite, and on the planet — handed on exactly as written, so
// the NucBox's cache and this one see the same question the page asked.
function nbxPoint(s) {
  var m = /^(-?\d{1,3}(?:\.\d{1,7})?),(-?\d{1,2}(?:\.\d{1,7})?)$/.exec(String(s));
  if (!m) return null;
  return (Math.abs(Number(m[1])) <= 180 && Math.abs(Number(m[2])) <= 90)
    ? m[1] + ',' + m[2] : null;
}

// "left,top,right,bottom" — two nbxPoints — as written, or null.
function nbxBox(s) {
  var corners = String(s).split(',');
  var a = corners.length === 4 && nbxPoint(corners[0] + ',' + corners[1]);
  var b = corners.length === 4 && nbxPoint(corners[2] + ',' + corners[3]);
  return a && b ? a + ',' + b : null;
}

// A name as a page may send one: 1 to NBX_TERM_MAX printable characters.
function nbxTerm(v) {
  var said = String(v).trim();
  return said && said.length <= NBX_TERM_MAX && !/[\u0000-\u001f]/.test(said) ? said : null;
}

/* A question about streets — `which` is 'cross' (a, b, box), 'stretch'
 * (name, box) or 'named' (name, box: the one street the name as read can be
 * inside the box, streets.js named) — checked for shape, or { error }. ONE check for both ends:
 * the rig's relay below and the NucBox's own /api/streets answer the same
 * question, so they refuse the same things for the same reasons, and a
 * question the relay passed is one the NucBox will take. The box is
 * optional, as the search's viewbox is: without one the whole index is
 * asked. */
function streetQuestion(req, which) {
  var names = which === 'cross' ? ['a', 'b'] : ['name'];
  var sq = nbxQuery(req, names.concat(['box']));
  if (sq.error) return sq;
  var out = {};
  for (var i = 0; i < names.length; i++) {
    out[names[i]] = sq.q[names[i]] === undefined ? null : nbxTerm(sq.q[names[i]]);
    if (!out[names[i]]) {
      return { error: names.join(' and ') + ' must each be 1 to ' + NBX_TERM_MAX
                      + ' printable characters' };
    }
  }
  out.box = null;
  if (sq.q.box !== undefined) {
    out.box = nbxBox(sq.q.box);
    if (!out.box) return { error: 'box is left,top,right,bottom' };
  }
  // ...except 'named', which is a guess between streets and is only ever
  // asked inside a card's box (streets.js named answers nothing without one),
  // and 'whole', the streets of a name that reach into a card's box, and
  // 'tail', the streets a store's door printed short can be inside one.
  if ((which === 'named' || which === 'whole' || which === 'tail') && !out.box) {
    return { error: which + ' needs a box' };
  }
  return out;
}

/* The NucBox street index's own URL for a checked question (streetQuestion's
 * `st`): the rig's relay and the server's own held-end search (doorChain)
 * both build it here, so the two ask in the same words and share nbxCache. */
function streetTarget(which, st) {
  return NBX.streets + '/api/streets/' + which + '?'
       + (which === 'cross'
          ? 'a=' + encodeURIComponent(st.a) + '&b=' + encodeURIComponent(st.b)
          : 'name=' + encodeURIComponent(st.name))
       + (st.box ? '&box=' + encodeURIComponent(st.box) : '');
}

/* What the NucBox's street index answered, as the fields the page reads, or
 * { error } for an answer that is not one. Strict, all or nothing: a meeting
 * or a point that is not two finite numbers refuses the whole answer rather
 * than being dropped from it, because a corner list with one corner quietly
 * missing is "only one fits" said of a list that was not whole. */
function streetAnswer(which, body) {
  var fin = function (v) { return typeof v === 'number' && isFinite(v); };
  var names = function (side) {
    return side && Array.isArray(side.names) && side.names.every(function (n) {
      return typeof n === 'string';
    }) ? { names: side.names, how: typeof side.how === 'string' ? side.how : null } : null;
  };
  var cut = body && fin(body.cutAt) ? body.cutAt : null;
  if (which === 'named') {
    var one = names(body);
    // `among` a count, and names given only with exactly one street: a list
    // of names beside two streets is not "the one street".
    if (!body || body.ok !== true || !one || !fin(body.among) || body.among < 0
        || (one.names.length > 0 && body.among !== 1)) {
      return { error: 'the NucBox street index answered something that is not one street' };
    }
    return { ok: true, names: one.names, how: one.how, among: body.among };
  }
  if (which === 'tail') {
    // The streets a store's door printed short can be (streets.js tail):
    // `among` a count, names only with exactly one, and every street's
    // polylines in the box, all or nothing — a line quietly missing is a
    // store said to be off a street it is on, or the other way about.
    var tl = names(body);
    if (!body || body.ok !== true || !tl || !fin(body.among) || body.among < 0
        || (tl.names.length > 0 && body.among !== 1) || !Array.isArray(body.lines)
        || !body.lines.every(function (l) {
          return Array.isArray(l) && l.length >= 2 && l.every(function (pt) {
            return Array.isArray(pt) && pt.length === 2 && fin(pt[0]) && fin(pt[1]);
          });
        })) {
      return { error: 'the NucBox street index answered something that is not the streets '
                      + 'a name can end' };
    }
    return { ok: true, names: tl.names, how: tl.how, among: body.among, cutAt: cut,
             lines: body.lines };
  }
  if (which === 'whole') {
    var w = names(body);
    // Each street a length and its ways' polylines, or null for one too long
    // to have been sent: all or nothing, as the rest.
    if (!body || body.ok !== true || !w || !Array.isArray(body.streets)
        || !body.streets.every(function (st) {
          return st && fin(st.metres) && st.metres >= 0 && (st.lines === null
            || (Array.isArray(st.lines) && st.lines.every(function (l) {
              return Array.isArray(l) && l.length >= 2 && l.every(function (pt) {
                return Array.isArray(pt) && pt.length === 2 && fin(pt[0]) && fin(pt[1]);
              });
            })));
        })) {
      return { error: 'the NucBox street index answered something that is not a street\'s '
                      + 'length' };
    }
    return { ok: true, names: w.names, how: w.how, streets: body.streets.map(function (st) {
      return { metres: st.metres, lines: st.lines };
    }) };
  }
  if (which === 'cross') {
    var a = names(body && body.a), b = names(body && body.b);
    if (!body || body.ok !== true || !a || !b || !Array.isArray(body.meets)
        || !body.meets.every(function (m) {
          return m && fin(m.lat) && fin(m.lon) && fin(m.n) && fin(m.spanM);
        })) {
      return { error: 'the NucBox street index answered something that is not where two '
                      + 'streets meet' };
    }
    return { ok: true, a: a, b: b, cutAt: cut, meets: body.meets.map(function (m) {
      return { lat: m.lat, lon: m.lon, n: m.n, spanM: m.spanM, shared: !!m.shared };
    }) };
  }
  var s = names(body);
  if (!body || body.ok !== true || !s || !Array.isArray(body.lines)
      || !body.lines.every(function (l) {
        return Array.isArray(l) && l.every(function (pt) {
          return Array.isArray(pt) && pt.length === 2 && fin(pt[0]) && fin(pt[1]);
        });
      })) {
    return { error: 'the NucBox street index answered something that is not a street' };
  }
  return { ok: true, names: s.names, how: s.how, cutAt: cut, lines: body.lines };
}

/* OSRM's GeoJSON route geometry as the page draws it, [[lat, lon], ...], or
 * null for anything that is not one. Null and not a refusal of the whole
 * answer: the metres are the figure the caption states and they stand on
 * their own; without a shape the page draws the straight line it always
 * drew, which is a line that looks like what it is. All or nothing, because a
 * road with one point quietly missing is a line drawn through a field. */
var NBX_LINE_MAX = 5000;
// The most points one route question carries: the car and two orders' four
// stops (onTimeHint).
var NBX_ROUTE_POINTS_MAX = 5;
// ...and one table question (/api/nbx/table, the planner's fastest order;
// the owner, 31 Oct): the car and up to nine planner doors. OSRM's own
// default limit is 100 (--max-table-size); nine is past the most stops a
// trip on file has listed (two pickups and three dropoffs), and keeps the
// question one the NucBox answers at once.
var NBX_TABLE_POINTS_MAX = 10;
function nbxLine(g) {
  var c = g && g.type === 'LineString' && Array.isArray(g.coordinates) ? g.coordinates : null;
  if (!c || c.length < 2 || c.length > NBX_LINE_MAX) return null;
  var out = [];
  for (var i = 0; i < c.length; i++) {
    var p = c[i];
    if (!Array.isArray(p) || p.length < 2 || typeof p[0] !== 'number' || typeof p[1] !== 'number'
        || !isFinite(p[0]) || !isFinite(p[1]) || Math.abs(p[0]) > 180 || Math.abs(p[1]) > 90) {
      return null;
    }
    out.push([p[1], p[0]]);
  }
  return out;
}

function nbxRoute(req, res, p) {
  var reply = function (code, body) {
    sendJson(res, code, body);
  };
  if (p === '/api/nbx') {
    // What the page asks first, so with nothing set it does what it always
    // did. Whether, not where: the addresses stay on this machine.
    return reply(200, { ok: true, search: !!NBX.search, route: !!NBX.route,
                        streets: !!NBX.streets });
  }
  var which = { '/api/nbx/search': 'search', '/api/nbx/route': 'route',
                '/api/nbx/cross': 'cross', '/api/nbx/stretch': 'stretch',
                '/api/nbx/named': 'named', '/api/nbx/whole': 'whole',
                '/api/nbx/tail': 'tail', '/api/nbx/table': 'table' }[p] || null;
  if (!which) return reply(404, { ok: false, error: 'no such NucBox endpoint' });
  var streetish = STREET_ASKS.indexOf(which) >= 0;
  // (The table is the router's other service, on the same OSRM.)
  var base = NBX[streetish ? 'streets' : which === 'table' ? 'route' : which];
  if (!base) {
    return reply(404, { ok: false, configured: false,
                        error: 'no NucBox ' + (streetish ? 'street index' : which)
                               + ' is set on this machine (' + NBX_SETTING[which] + ')' });
  }
  var target;
  if (streetish) {
    var st = streetQuestion(req, which);
    if (st.error) return reply(400, { ok: false, error: st.error });
    // The NucBox's own server answers these, at the same path with the same
    // parameters, checked by the same function; nothing else is sent.
    target = streetTarget(which, st);
  } else if (which === 'search') {
    var sq = nbxQuery(req, ['q', 'street', 'viewbox']);
    if (sq.error) return reply(400, { ok: false, error: sq.error });
    var term = sq.q.q !== undefined ? 'q' : sq.q.street !== undefined ? 'street' : null;
    if (!term || (sq.q.q !== undefined && sq.q.street !== undefined)) {
      return reply(400, { ok: false, error: 'one of q or street, not both and not neither' });
    }
    var said = nbxTerm(sq.q[term]);
    if (!said) {
      return reply(400, { ok: false, error: term + ' must be 1 to ' + NBX_TERM_MAX
                                            + ' printable characters' });
    }
    // NBX_LIMIT, fixed here, and the page decides among them — told
    // whether the list stopped at it (`cutAt` below).
    var vb = null;
    if (sq.q.viewbox !== undefined) {
      vb = nbxBox(sq.q.viewbox);
      if (!vb) return reply(400, { ok: false, error: 'viewbox is left,top,right,bottom' });
    }
    target = nbxSearchTarget(term, said, vb);
  } else if (which === 'table') {
    /* The drive seconds between every two of the points, OSRM's table
     * service (/table/v1/driving, annotations=duration), for Map view's
     * fastest order through the held planner's doors (MV.fastestOrder; the
     * owner, 31 Oct: "it would be helpful if it optimized the
     * shortest/fastest route"). The router's own free-flow time, as the
     * on-time hint's (the owner's decision of 20 Oct): not a pace, not
     * minutes made of miles. ADVICE ONLY: the page says which order is
     * fastest and draws it; no figure, end, GPS drop or finish reads it. */
    var tq = nbxQuery(req, ['points']);
    if (tq.error) return reply(400, { ok: false, error: tq.error });
    var tpts = String(tq.q.points || '').split(';').map(nbxPoint);
    if (tpts.length < 2 || tpts.length > NBX_TABLE_POINTS_MAX
        || tpts.some(function (x) { return !x; })) {
      return reply(400, { ok: false, error: 'points is two to ' + NBX_TABLE_POINTS_MAX
                                            + ' lon,lat pairs, ;-separated' });
    }
    target = NBX.route + '/table/v1/driving/' + tpts.join(';') + '?annotations=duration';
    if (nbxCache.has(target)) return reply(200, nbxCache.get(target));
    return nbxAsk(target, function (err, body) {
      if (err) return reply(502, { ok: false, unreachable: true, error: err });
      var rows = body && body.code === 'Ok' && Array.isArray(body.durations) ? body.durations : null;
      // Square, one row per point asked, each cell a number of seconds or
      // null (OSRM's word for a point it could not reach, which the page's
      // fastestOrder refuses). Anything else is not a table.
      if (!rows || rows.length !== tpts.length || !rows.every(function (r) {
        return Array.isArray(r) && r.length === tpts.length && r.every(function (x) {
          return x === null || (typeof x === 'number' && isFinite(x) && x >= 0);
        });
      })) {
        return reply(502, { ok: false, unreachable: true,
                            error: 'the NucBox router answered '
                                   + String((body && body.code) || '?').slice(0, 40) + ', not a table' });
      }
      var tout = { ok: true, seconds: rows };
      nbxRemember(target, tout);
      reply(200, tout);
    });
  } else {
    var rq = nbxQuery(req, ['points']);
    if (rq.error) return reply(400, { ok: false, error: rq.error });
    var pts = String(rq.q.points || '').split(';').map(nbxPoint);
    // Up to five since the on-time hint (onTimeHint): the car and the four
    // stops of two orders. Map view still asks two or three.
    if (pts.length < 2 || pts.length > NBX_ROUTE_POINTS_MAX || pts.some(function (x) { return !x; })) {
      return reply(400, { ok: false, error: 'points is two to five lon,lat pairs, ;-separated' });
    }
    // The shape of the road as well as its length: simplified (OSRM thins
    // it to the zoom that frames the whole route, which is the zoom Map view
    // fits to) and as GeoJSON, so the page draws the route along the roads
    // rather than as a straight line across them. Fixed here like the rest;
    // the page still sends nothing but its points.
    target = NBX.route + '/route/v1/driving/'
           + pts.join(';') + '?overview=simplified&geometries=geojson';
  }
  if (nbxCache.has(target)) return reply(200, nbxCache.get(target));
  nbxAsk(target, function (err, body) {
    // `unreachable: true` is the field a page falls back to the public map
    // on (map-view.js NbxSearch.get), as is `configured: false` above: both
    // say there is no NucBox to ask. Every other refusal here — a 400 for a
    // question this relay will not pass on, a 404 for a path it does not
    // have — is the page asking wrongly, a bug, and the page says so rather
    // than quietly asking somebody else.
    var down = function (why) {
      reply(502, { ok: false, unreachable: true, error: why });
    };
    if (err) return down(err);
    var out;
    if (which === 'search') {
      if (!Array.isArray(body)) {
        return down('the NucBox search answered something that is not a list');
      }
      // What the page reads and nothing else: see nbxHits.
      out = nbxHits(body);
    } else if (streetish) {
      out = streetAnswer(which, body);
      if (out.error) return down(out.error);
    } else if (body && body.code === 'NoRoute') {
      // An answer, and kept: the router saying there is no road between
      // these points will say it again. ONLY this code. Every other one OSRM
      // sends with its 400 used to be relayed as "no road" too, and cached,
      // so a router refusing the question read as a fact about the map until
      // this server restarted; those fall to `down` below — never cached,
      // and the page says "NucBox router down".
      out = { ok: false, noRoute: true,
              error: 'the router found no road between these points (NoRoute)' };
    } else {
      var r0 = body && body.code === 'Ok' && Array.isArray(body.routes) && body.routes[0];
      // How far OSRM moved each point to reach a road (its waypoints[].
      // distance, metres), one per point asked, in order. A pin snapped a
      // long way is a route from somewhere else; the page refuses the road
      // figure past its bound and says so (map-view.js SNAP_MI).
      var wps = body && Array.isArray(body.waypoints) ? body.waypoints : [];
      var snaps = wps.map(function (w) { return w && w.distance; });
      if (!r0 || typeof r0.distance !== 'number' || !isFinite(r0.distance)) {
        return down('the NucBox router answered ' + String((body && body.code) || '?').slice(0, 40)
                    + ', not a route');
      }
      if (snaps.length !== pts.length || !snaps.every(function (d) {
        return typeof d === 'number' && isFinite(d) && d >= 0;
      })) {
        return down('the NucBox router answered without how far it moved each point');
      }
      // The distance, the road's shape and, since the owner's decision of
      // 20 Oct 2026 (AUDITS.md, Done, "On time for both"), OSRM's own
      // `duration` in seconds, or null when it sent none. It is the ROUTER's
      // drive time over the road it chose, free-flow with no traffic in it —
      // not a pace and not minutes from distance, both still refused
      // (Settled: "Do not re-time an offer at a pace"). One use is allowed:
      // the on-time hint beside the pair line (onTimeHint). Map view does
      // not read it. (The planner's fastest order reads the router's time
      // off the TABLE relay above, and says only which order is faster and
      // by how many of the router's minutes — the owner, 31 Oct.)
      out = { ok: true, metres: r0.distance, snaps: snaps, line: nbxLine(r0.geometry),
              duration: typeof r0.duration === 'number' && isFinite(r0.duration) && r0.duration >= 0
                ? r0.duration : null };
    }
    nbxRemember(target, out);
    reply(200, out);
  });
}

/* --- the NucBox's street index ---------------------------------------------
 *
 * Where two named streets meet, and the stretch of one, answered from the
 * file tools/street_index.py made from the Georgia extract (streets.js does
 * the answering; README, "The NucBox at home"). It runs HERE, in the
 * NucBox's own copy of this server, because that server already runs there
 * and is already reached over Tailscale: one setting on each machine and no
 * third service to install, start and keep up.
 *
 *   NUCBOX_STREETS_FILE   the index, on the NucBox (e.g. ~/streets.json)
 *
 * Read once, at start, whole into memory; the server prints how long that
 * took and what it holds. A file that is set and cannot be read is said at
 * start and answered as such on every question — never as "no such street",
 * which would be a fact about Georgia made up from a bad file. Unset is the
 * ordinary install: /api/streets says nothing is loaded. */
var STREETS_FILE = String(process.env.NUCBOX_STREETS_FILE || '').trim();
var STREETS = { ix: null, why: null, ms: null, heapMb: null };
// The most points a stretch answer carries (streets.js POINTS_MAX); the
// suites move it.
var STREETS_POINTS_MAX = Number(process.env.NUCBOX_STREETS_POINTS_MAX) > 0
  ? Number(process.env.NUCBOX_STREETS_POINTS_MAX) : Streets.POINTS_MAX;
if (STREETS_FILE) {
  var streetsT0 = Date.now();
  try {
    STREETS.ix = Streets.load(STREETS_FILE);
    STREETS.ms = Date.now() - streetsT0;
    STREETS.heapMb = Math.round(process.memoryUsage().heapUsed / 1048576);
  } catch (e) {
    STREETS.why = 'the street index at ' + STREETS_FILE + ' could not be read ('
                + String((e && (e.code || e.message)) || e).slice(0, 120) + ')';
  }
}

/* The NucBox's restaurant index: every place a delivery app picks up from in
 * the driver's area, off the OpenStreetMap extract (tools/food_index.py), for
 * the map page's restaurants layer and its commercial areas (food-areas.js).
 * The owner, Dec 2026: "it would help me find where those are around me
 * instead of guessing."
 *
 *   NUCBOX_FOOD_FILE   the index, on the NucBox (e.g. ~/food.json)
 *
 * Read at start and served whole: a metro's few thousand places are a few
 * hundred kB, gzipped to a fraction, and the page clusters them itself.
 * READ AGAIN WHEN THE FILE CHANGES (the review of 20 Dec 2026): it was read
 * once, so the monthly rebuild (tools/food-refresh.sh) reached a server only
 * by restarting it, and only the one unit it restarted; one that held the
 * file itself kept the old index, while the status said "rebuilt". The file
 * is now looked at at most every FOOD_STAT_MS on an ask and read again when
 * its time moves. The rebuild writes it by a rename, so a half-written file
 * is never seen; one that will not read keeps the index already served, and
 * says why in the log.
 * Set on the NucBox only. Unset with NUCBOX_STREETS set — the rig — it is
 * the NucBox's copy, relayed (below); unset with neither, 404, and no map
 * draws a layer. Never in lite: no
 * map page, no memory for it. A file that is set and cannot be read is said,
 * at start and on every ask, not answered as an area with no restaurants. */
var FOOD_FILE = LITE ? '' : String(process.env.NUCBOX_FOOD_FILE || '').trim();
var FOOD = { body: null, count: 0, why: null, mtime: 0, statAt: 0 };
var FOOD_STAT_MS = Number(process.env.FOOD_STAT_MS) || 60000;   // a suite's knob
function foodLoad() {
  var st = null;
  try {
    st = fs.statSync(FOOD_FILE);
    var foodDoc = JSON.parse(fs.readFileSync(FOOD_FILE, 'utf8'));
    if (!foodDoc || foodDoc.format !== 'uberscan-food/1' || !Array.isArray(foodDoc.places)) {
      throw new Error('not a restaurant index (uberscan-food/1)');
    }
    FOOD.count = foodDoc.places.length;
    FOOD.body = Buffer.from(JSON.stringify(foodDoc));
    FOOD.why = null;
    FOOD.mtime = st.mtimeMs;
    return true;
  } catch (e) {
    var why = 'the restaurant index at ' + FOOD_FILE + ' could not be read ('
            + String((e && (e.code || e.message)) || e).slice(0, 120) + ')';
    if (st) FOOD.mtime = st.mtimeMs;   // not read again until it changes again
    if (FOOD.body) { console.error(why + ' — the index read before is still served.'); return false; }
    FOOD.why = why;
    return false;
  }
}
function foodFresh() {
  if (!FOOD_FILE || Date.now() - FOOD.statAt < FOOD_STAT_MS) return;
  FOOD.statAt = Date.now();
  var m = 0;
  try { m = fs.statSync(FOOD_FILE).mtimeMs; } catch (e) { return; }   // gone: keep what is served
  if (m !== FOOD.mtime && foodLoad()) {
    console.log('Restaurant index read again: ' + FOOD.count + ' places from ' + FOOD_FILE);
  }
}
if (FOOD_FILE) { foodLoad(); FOOD.statAt = Date.now(); }

/* ...and on the rig, the NucBox's copy, relayed (the owner, Dec 2026: "put
 * most of the work on the nucbox server, but it would be convenient to have
 * this map overlay on the map view of the rig for when I am working"). The
 * index is built and held on the NucBox; the rig asks NUCBOX_STREETS (the
 * NucBox's own server, the one that already answers its street questions)
 * for /api/food, keeps the answer in memory for FOOD_RELAY_MS, and keeps the
 * last good copy through a NucBox that has gone away — restaurants do not
 * move during a shift. Its own fetch, not nbxAsk: that is a lookup's 256 kB
 * and 3 s, and a metro's index is several hundred kB. Never in lite. */
var FOOD_RELAY_MS = Number(process.env.FOOD_RELAY_MS) || 6 * 3600000, FOOD_RELAY_MAX = 8 * 1024 * 1024, FOOD_RELAY_TIMEOUT_MS = 20000;
var foodRelay = { body: null, at: 0, asking: null, why: null };
function foodFromNucbox(done) {
  if (foodRelay.asking) return foodRelay.asking.push(done);
  foodRelay.asking = [done];
  var finish = function (why) {
    if (why) foodRelay.why = why;
    foodRelay.failedAt = why ? Date.now() : 0;
    var all = foodRelay.asking; foodRelay.asking = null;
    all.forEach(function (f) { try { f(); } catch (e) { /* one waiter must not starve the rest */ } });
  };
  var u;
  try { u = new URL(NBX.streets.replace(/\/+$/, '') + '/api/food'); } catch (e) { return finish('the NucBox address is not a URL'); }
  var lib = u.protocol === 'https:' ? https : http, ended = false, req = null;
  var timer = setTimeout(function () { if (req) req.destroy(); end('the NucBox did not answer within 20 s'); }, FOOD_RELAY_TIMEOUT_MS);
  function end(why, body) {
    if (ended) return;
    ended = true;
    clearTimeout(timer);
    if (body) { foodRelay.body = body; foodRelay.at = Date.now(); foodRelay.why = null; }
    finish(why);
  }
  req = lib.get(u, { headers: { 'Accept': 'application/json', 'Accept-Encoding': 'gzip' } }, function (up) {
    if (up.statusCode !== 200) { up.resume(); return end(up.statusCode === 404
      ? 'the NucBox has no restaurant index (NUCBOX_FOOD_FILE there)' : 'the NucBox answered ' + up.statusCode); }
    // The response's own errors too: pipe() does not pass them on, so a
    // gzipped answer cut off mid-body (the NucBox restarting, the link
    // dropping) was an uncaught exception and a 20 s wait for every waiter
    // (the review of 20 Dec 2026). nbxAsk listens the same way.
    up.on('error', function (e) { end('the NucBox stopped answering (' + ((e && (e.code || e.message)) || e) + ')'); });
    var stream = up.headers['content-encoding'] === 'gzip' ? up.pipe(zlib.createGunzip()) : up;
    var chunks = [], size = 0;
    stream.on('data', function (c) {
      size += c.length;
      if (size > FOOD_RELAY_MAX) { req.destroy(); return end('the NucBox\'s restaurant index is over 8 MB'); }
      chunks.push(c);
    });
    stream.on('error', function () { end('the NucBox\'s answer could not be read'); });
    stream.on('end', function () {
      var buf = Buffer.concat(chunks), doc = null;
      try { doc = JSON.parse(buf.toString('utf8')); } catch (e) { doc = null; }
      if (!doc || doc.format !== 'uberscan-food/1' || !Array.isArray(doc.places)) {
        return end('the NucBox answered something that is not a restaurant index');
      }
      end(null, buf);
    });
  });
  req.on('error', function () { end('the NucBox did not answer'); });
}

var FOOD_FAILED_MS = Number(process.env.FOOD_FAILED_MS) || 60000;
function foodRoute(req, res) {
  var head = { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-cache' };
  foodFresh();
  if (FOOD.body) return sendGzipped(req, res, 200, FOOD.body, head, 6);
  if (FOOD.why) return sendJson(res, 503, { ok: false, error: FOOD.why });
  if (!LITE && NBX.streets) {
    var fresh = foodRelay.body && Date.now() - foodRelay.at < FOOD_RELAY_MS;
    if (fresh) return sendGzipped(req, res, 200, foodRelay.body, head, 6);
    /* A stale copy is answered at once and refreshed behind it: with the
       NucBox away, every ask waited its 20 s before getting the old copy
       anyway (the review of 20 Dec 2026). Restaurants do not move in six
       hours. With no copy, a failure is kept for FOOD_FAILED_MS, so the
       panel's asks again do not each start a 20 s wait. */
    if (foodRelay.body) {
      if (!foodRelay.asking && Date.now() - (foodRelay.failedAt || 0) >= FOOD_FAILED_MS) {
        foodFromNucbox(function () {});
      }
      return sendGzipped(req, res, 200, foodRelay.body, head, 6);
    }
    if (Date.now() - (foodRelay.failedAt || 0) < FOOD_FAILED_MS) {
      return sendJson(res, 502, { ok: false, error: foodRelay.why || 'the NucBox did not answer' });
    }
    return foodFromNucbox(function () {
      if (foodRelay.body) return sendGzipped(req, res, 200, foodRelay.body, head, 6);
      sendJson(res, 502, { ok: false, error: foodRelay.why || 'the NucBox did not answer' });
    });
  }
  return sendJson(res, 404, { ok: false, configured: false,
                              error: 'no restaurant index is loaded here (NUCBOX_FOOD_FILE), '
                                     + 'and no NucBox to ask (NUCBOX_STREETS)' });
}

/* The pickups the GPS says the car reached, for the panel's map (the owner,
 * 19 Dec 2026: the ✓ the map page draws, on the rig's map too, to see where
 * work has really started). Off the order rows this machine wrote
 * (orderRecords): each pickup with a pin and `visited`, grouped where the
 * same name sits within a few metres, with how many orders started there.
 * Pins only — no pay, no times — so the panel draws a mark and nothing it
 * could read as a rate (Settled, the heat map). Lite has no map: 404. */
var PICKUPS_DAYS = 120;
function pickupsRoute(req, res) {
  if (LITE) return sendJson(res, 404, { ok: false, error: 'not in lite' });
  readJournal(function (rows) {
    var floor = Date.now() - PICKUPS_DAYS * 86400000, spots = {}, list = [];
    orderRecords(rows || [], floor).forEach(function (r) {
      if (r.places === false || !Array.isArray(r.pickups)) return;
      r.pickups.forEach(function (p) {
        if (!p || !p.visited || !p.at || typeof p.at.lat !== 'number' || typeof p.at.lon !== 'number') return;
        // ~40 m cells: one restaurant's pins, the door or the car park, as one.
        var key = Math.round(p.at.lat * 2500) + ':' + Math.round(p.at.lon * 2500) + ':'
          + (typeof p.name === 'string' ? p.name.toLowerCase() : '');
        var s = spots[key];
        if (!s) {
          s = spots[key] = { lat: +p.at.lat.toFixed(5), lon: +p.at.lon.toFixed(5),
                             name: typeof p.name === 'string' ? p.name : null, n: 0 };
          list.push(s);
        }
        s.n++;
      });
    });
    list.sort(function (a, b) { return b.n - a.n || a.lat - b.lat; });
    sendJson(res, 200, { ok: true, days: PICKUPS_DAYS, spots: list });
  }, function () { sendJson(res, 200, { ok: true, days: PICKUPS_DAYS, spots: [] }); });
}

/* The restaurants the scanned cards have named, for both maps (the owner,
 * 19 Dec 2026: "it should be based on scanned offers, and the list of places
 * can be expanded if a new restaurant is scanned from an uber card", and
 * then that it "doesn't need to have a GPS fix as well"). Every offer in
 * OFFERED_DAYS with a pickup name, as [pickup, offers], one row per chain
 * key (Advice.chainOf) — the name as first seen. The page matches the names
 * to places with FoodAreas.offeredPlaces; this server keeps no index on the
 * rig, so the matching stays in the one file that does it. Read fresh from
 * the journal each ask: a card scanned a minute ago is in. Hidden rows (a
 * test card) are not offers. Lite has no map: 404. */
var OFFERED_DAYS = 120;
function offeredRoute(req, res) {
  if (LITE) return sendJson(res, 404, { ok: false, error: 'not in lite' });
  readJournal(function (rows) {
    var floor = Date.now() - OFFERED_DAYS * 86400000, by = {}, list = [];
    shownOffers(latestPerOffer(rows || [], floor)).forEach(function (o) {
      if (!o || typeof o.at !== 'number' || o.at < floor || typeof o.pickup !== 'string') return;
      var k = Advice.chainOf(o.pickup);
      if (!k) return;
      if (!by[k]) { by[k] = [o.pickup, 0]; list.push(by[k]); }
      by[k][1]++;
    });
    sendJson(res, 200, { ok: true, days: OFFERED_DAYS, rows: list });
  }, function () { sendJson(res, 200, { ok: true, days: OFFERED_DAYS, rows: [] }); });
}

function streetsRoute(req, res, p) {
  var reply = function (code, body) {
    sendJson(res, code, body);
  };
  if (p === '/api/streets') {
    return reply(200, STREETS.ix
      ? { ok: true, loaded: true, counts: STREETS.ix.counts, bbox: STREETS.ix.bbox,
          loadMs: STREETS.ms, heapMb: STREETS.heapMb }
      : { ok: true, loaded: false, error: STREETS.why });
  }
  var which = /^\/api\/streets\/([a-z]+)$/.exec(p);
  which = which && STREET_ASKS.indexOf(which[1]) >= 0 ? which[1] : null;
  if (!which) return reply(404, { ok: false, error: 'no such street endpoint' });
  if (!STREETS.ix) {
    return STREETS.why ? reply(503, { ok: false, error: STREETS.why })
      : reply(404, { ok: false, configured: false,
                     error: 'no street index is loaded here (NUCBOX_STREETS_FILE)' });
  }
  var st = streetQuestion(req, which);
  if (st.error) return reply(400, { ok: false, error: st.error });
  var box = Streets.boxOf(st.box);
  var out = which === 'cross' ? Streets.cross(STREETS.ix, st.a, st.b, box)
    : which === 'named' ? Streets.named(STREETS.ix, st.name, box)
    : which === 'whole' ? Streets.whole(STREETS.ix, st.name, box)
    : which === 'tail' ? Streets.tail(STREETS.ix, st.name, box, STREETS_POINTS_MAX)
    : Streets.stretch(STREETS.ix, st.name, box, STREETS_POINTS_MAX);
  out.ok = true;
  return reply(200, out);
}

// Noting what happened to an offer: which ones were taken, and which to hide.
//
// It appends a line and can do nothing else. There is no field here for free
// text and no way to reach an existing row, because this server has no
// authentication and sits on whatever wifi the car is near — so the worst a
// stranger can do with it is add a note to a journal they cannot read the
// addresses out of, and nothing they add can destroy a reading.
//
// Hiding is a note too, for the same reason. A mis-tap on a phone in a moving
// car should cost an entry in a list, not a row of data that took a shift to
// collect.
function markRoute(req, res) {
  return readJsonBody(req, function (err, body) {
    if (err || !body) return sendJson(res, 400, { ok: false, error: 'bad body' });
    var note = { v: 1, at: Date.now() };
    if (typeof body.id === 'string' && body.id.length && body.id.length < 80) {
      note.kind = 'mark';
      note.id = body.id;
    } else if (body.match && typeof body.match === 'object') {
      note.kind = 'rule';
      note.match = {
        pay: numOrNull(body.match.pay),
        minutes: numOrNull(body.match.minutes),
        miles: numOrNull(body.match.miles)
      };
      if (note.match.pay === null || note.match.minutes === null) {
        return sendJson(res, 400, { ok: false, error: 'a rule needs a pay and a time' });
      }
    } else {
      return sendJson(res, 400, { ok: false, error: 'no offer named' });
    }
    // Two answers and a way of taking either back.
    //
    // `true` is "I took this" and `false` is "I passed on this" — a KNOWN
    // pass, which Advice.ifCleared stops counting as a card that might have
    // been taken. `null` is neither: it withdraws whatever was said, and the
    // fold below leaves the offer with no `accepted` at all, which is what
    // an offer nobody marked carries.
    //
    // The third one is needed because there are presses that undo an
    // answer rather than give the opposite one: the ✓ pressed again, the
    // panel's Took pressed again ("Press again if that was wrong"), and the
    // offers page's Undo. Before a pass meant anything those wrote `false`,
    // and false and absent were read alike everywhere, so it did not matter.
    // It matters now: a ✓ mis-tapped onto the wrong row and undone at once
    // would have been filed as a pass the driver never made, and the review
    // would have stopped asking about that card. A page still running the
    // old code sends that `false` with no `via`, and the fold reads it as
    // the take-back it is.
    if (typeof body.accepted === 'boolean' || body.accepted === null) {
      note.accepted = body.accepted;
    }
    if (typeof body.hidden === 'boolean') note.hidden = body.hidden;
    if (note.accepted === undefined && note.hidden === undefined) {
      return sendJson(res, 400, { ok: false, error: 'nothing to note' });
    }
    // Which surface the press came from: one of MARK_VIA or absent, and
    // anything else refused here, before the append.
    if (body.via !== undefined) {
      if (MARK_VIA.indexOf(body.via) === -1) {
        return sendJson(res, 400, { ok: false, error: 'unknown via' });
      }
      note.via = body.via;
    }
    // The offers page's ✓ on a RECENT card is a ✓ Took on it (offersTickHolds);
    // asked before the row is written, so the row can say it held.
    var fromOffers = note.kind === 'mark' && note.via === 'offers' && note.accepted === true
      ? offersTickHolds(note.id, Date.now()) : null;
    var offersHolds = !!(fromOffers && fromOffers.card);
    if (offersHolds) note.inCar = true;
    // A ✓ Took on an Uber add-on says so on its own mark row: `addon: true`
    // and, when an Uber order is in the car, `addonTo` — the root of the
    // trip it joins (addOnBase, tripOf), ids only. Asked here, before the
    // row is written, of the card the handler below will take the order
    // from (the slot's, or the panel's copy when the slot holds none or is
    // behind) and of the car as it stands — the same question placeTook
    // asks of the same two a moment later. On 16 Oct no row said a ticked
    // card was an add-on at all.
    if (note.kind === 'mark' && note.accepted === true && (marksTheHold(note.via) || offersHolds)) {
      var aboutCard = offersHolds ? fromOffers.card
        : scanner.offer && scanner.offer.id === note.id ? scanner.offer
        : body.offer && typeof body.offer === 'object' && body.offer.id === note.id
          ? body.offer : null;
      if (isAddOnCard(aboutCard) && !aboutCard.heldCard) {
        note.addon = true;
        var addOnto = addOnBase(heldOrders(Date.now()).filter(function (o) {
          return o.id !== note.id;
        }));
        if (addOnto) note.addonTo = tripOf(addOnto);
      }
    }
    appendLines(JSON.stringify(note) + '\n', function (writeErr) {
      if (writeErr) return sendJson(res, 500, { ok: false, error: writeErr.message });
      // Remember it against the offer the driving screen is holding, so a
      // reload does not forget. The button's state was page-local: mark an
      // offer, reload the panel, and it offered to mark it again — while the
      // shift line beside it had already counted it. Two figures forty pixels
      // apart disagreeing about the same thing the driver just did.
      //
      // Only when it names that offer. A mark for anything else is about a
      // row on the offers page and says nothing about what is on this screen.
      //
      // Or the offer the panel sends with the mark. After a server restart
      // mid-shift the offer on record is gone — it is process memory — but
      // the panel still shows "Took $10.00?" for it and the driver presses
      // it. The mark was written and no order went in the car: Drop and
      // Dropoff never appeared and the next card was judged alone, on the
      // one path this feature exists for. The panel knows the offer it is
      // marking, so it says, and that stands in when nothing is on record.
      //
      // ...ONLY when nothing is on record. It used to stand in whenever the
      // mark named a different card, which is also the case where the panel
      // is simply BEHIND: the socket dropped, /api/events replays the last
      // reading and never the offer, and the driver ticks the card they
      // took while the server has already moved on to the next one. The
      // older card then replaced the newer one on the slot, /api/status said
      // 'a' with 'b' on the phone, and b's next re-read was no longer the
      // same card — so recordPairing wrote b's pair row a second time, into
      // a file that cannot be corrected. Reproduced against this server:
      // pair rows ['a', 'b'] became ['a', 'b', 'b'].
      //
      // The order still goes in the car — that is what the driver said —
      // from the panel's copy of it, and the card on the slot is left alone.
      var marked = null;
      var offered = body.offer && typeof body.offer === 'object'
          && body.offer.id === note.id && typeof note.id === 'string';
      // ...from the driving panel only (marksTheHold): a review tick is the
      // mark row above and nothing else — the slot and the car untouched.
      if (note.kind === 'mark' && note.accepted !== undefined && marksTheHold(note.via)) {
        if (scanner.offer && scanner.offer.id === note.id) {
          marked = scanner.offer;
        } else if (offered && !scanner.offer) {
          scanner.offer = Object.assign({}, body.offer);
          scanner.offerAt = scanner.offerAt || Date.now();
          marked = scanner.offer;
        } else if (offered) {
          marked = Object.assign({}, body.offer);
        }
      } else if (offersHolds) {
        // ...or the offers page's ✓ on a recent card: that card's reading as
        // the slot had it, and the slot left alone.
        marked = fromOffers.card;
      }
      // The order a Took is about to put down, if it replaces one: see the
      // drop row below.
      var replacedHold = null;
      // ...and, with carrying two on, whether this Took ADDED an order
      // beside one already in the car (the panel offers to undo that), and
      // the pay of an order a Took past MAX_HELD put down (said).
      var addedHold = null;
      var putDownPay = null;
      // ...and the order of those put down whose card this Took's card is,
      // offered again (placeTook's `reoffer`), and the id it was taken under.
      var reofferHold = null, reofferFor = null;
      var carriedAtTook = 0;
      var joinedAtTook = false;
      if (marked) {
        marked.accepted = note.accepted;
        var before = holding(Date.now());
        // ...and it becomes the order in the car, which is what the next
        // offer gets measured against. Taking the mark back puts it down
        // again: the driver pressed it twice because they did not take it,
        // and stacking onto a job they refused is the same wrong number as
        // stacking onto one they already delivered.
        //
        // Except a Took on the held order's own card come back under a new
        // id (heldOwnCard): the order in the car is the one the driver took
        // already, and replacing it would restart its clock and write a
        // drop for an order that is still in the car.
        //
        // ANY order in the car's own card: with two carried, a Took on the
        // second's card come back is that order too.
        var inCar = heldOrders(Date.now());
        carriedAtTook = inCar.length;
        joinedAtTook = tripJoined(inCar);
        if (note.accepted && before && marked.heldCard
            && inCar.some(function (h) { return holdIdOf(h) === marked.heldCard; })) {
          // the mark is written; the hold stands as it is
        } else if (note.accepted) {
          // A second ✓ Took while an order is still held used to replace
          // it in silence: the first order left the car with no drop row,
          // and the journal could not say how it ended. With carrying two
          // off the first is put down — and SAID: a drop row `by:
          // 'replaced'`, and a note on the panel. With it on, the second is
          // ADDED, and only a re-offer or a Took past MAX_HELD puts one
          // down, said the same way (placeTook).
          var tookAt = Date.now();
          // When its card came onto the slot — this card's, not the slot's
          // (cardArrivedAt): see `acceptedAt` below. One no longer kept
          // came before the card on the slot, so that card's offerAt is the
          // nearest bound on it, as it was before.
          // The offers page's tick: when that card arrived, as offersTickHolds
          // judged it recent by.
          var cardAt = (offersHolds ? fromOffers.at : null)
            || cardArrivedAt(marked.id) || scanner.offerAt || tookAt;
          var took = asHold({
            id: marked.id,
            pay: marked.pay,
            minutes: typeof marked.billedMinutes === 'number'
              ? marked.billedMinutes : marked.minutes,
            miles: marked.miles,
            cost: marked.cost,
            // Where this one ENDS, so the next offer can be judged on more
            // than the clock. See Advice.sameArea: two pickups on the same
            // block are ordinary, two dropoffs twenty miles apart is the
            // trap, and only the second is worth refusing over.
            dropoff: marked.dropoff || null,
            // ...and whether that destination came off the CARD or off a scan
            // of the driver's screen. Carried, because it was being dropped
            // here and the loss was permanent.
            //
            // The ⌖ Dropoff button works before the accept as well as after:
            // an offer card usually prints "Customer dropoff" and no address
            // — 129 of this driver's 272 cards name no destination at all —
            // so tapping the address open while SCREENING is the ordinary
            // way to find out where a job goes before taking it. That path
            // sets `dropoffScanned` on the card (see the screening branch
            // above); this object copied `dropoff` and left the flag behind,
            // so the order went into the car with a scanned address wearing
            // a card-read label.
            //
            // It is not a display detail. recordPairing writes
            // `scanned: !!held.dropoffScanned` into the append-only journal,
            // and the header above it says that field IS the difference the
            // button exists to make — "whether the destination came off the
            // card or off a scan of the screen after the accept". Every pair
            // judged against an order screened this way recorded the wrong
            // answer to the one question it was there to answer, and a
            // journal row cannot be corrected later.
            //
            // Measured against the real server, screening press then accept:
            // the card reads `dropoffScanned: true` and the held order read
            // `false`, with the address itself identical.
            dropoffScanned: !!marked.dropoffScanned,
            pickup: marked.pickup || null,
            // ...and the store's door DoorDash's stops card printed under
            // that name (the parser's `pickupLine`, "<n> <street>, <town>"),
            // a non-empty string or null: what this server searches the
            // restaurant by for the GPS drop's guard (pickupAsks), what a
            // navigation screen's address is refused as the store's by
            // (Assemble.heldPickup), and what the same-store note reads as
            // this order's pickup (sameStoreOf). The hold kept the name
            // alone, and a chain's name is no place.
            pickupLine: typeof marked.pickupLine === 'string' && marked.pickupLine
              ? marked.pickupLine : null,
            // ...and DoorDash's map label for a card that named no dropoff
            // (`dropoffGuess`, dropoffGuessOf), so the run with two orders
            // in the car can draw this order's end as "≈ from DoorDash's
            // map" until a screen gives it one (the owner, 31 Oct). Drawing
            // only: never `dropoff`, never searched for a pin, never armed.
            dropoffGuess: !marked.dropoff && marked.dropoffGuess
              && typeof marked.dropoffGuess.line === 'string' && marked.dropoffGuess.line
              ? { line: marked.dropoffGuess.line, from: marked.dropoffGuess.from || null } : null,
            // Whether this reading was one the rig would state a verdict
            // about. A doubted order in the car makes every pair judged
            // against it nonsense, and an uncosted one makes the pair's
            // money gross — and Advice.stack can only apply either rule to
            // what it is handed. Carried rather than recomputed: rate()
            // decided both, and a second derivation is a second thing to
            // drift.
            doubt: marked.doubt || null,
            uncosted: !!marked.uncosted,
            // From when the card was on the screen, not from the press.
            // The panel keeps "Took?" for the last offer however old it
            // is, so a mark can be hours late — the driver ticking last
            // night's job the next morning — and a hold dated from the
            // press would then stack the morning's first offer onto a
            // job finished at midnight. Dated from the card, holding()
            // expires it on the card's own clock, which for a prompt
            // press is the same moment. THIS card's: a Took from a panel
            // behind the slot names the card before it (cardArrivedAt).
            acceptedAt: cardAt,
            // ...and where the car was when its card came up, with the
            // card's own size: what live.html's Map view checks this
            // order's end against. See cardOf.
            card: cardOf(marked),
            // The card as the driver took it, and when they pressed: what
            // recognises it if it comes back under a new id. See
            // heldOwnCard. Not `dropoff` above, which a ⌖ press rewrites.
            seenAs: Object.assign(cardSeen(marked, false), { tookAt: tookAt }),
            // Where each of its ends came from, and when: the assembler's
            // record (Assemble.cardFields), kept beside `dropoff` and
            // `dropoffScanned` above, which it keeps in step.
            fields: Assemble.cardFields(marked, cardAt),
            // ...and the list's own fields (see MAX_HELD): which app, the
            // press, the card's deadline. A scanner older than the offer
            // line's `app` and `deliverBy` leaves them null.
            app: typeof marked.app === 'string' ? marked.app : null,
            tookAt: tookAt,
            deliverBy: typeof marked.deliverBy === 'number' ? marked.deliverBy : null,
            addOn: false,
            of: null,
            // ...and the card as it was offered, for the order's record
            // when it leaves (offeredOf, orderDraft): the verdict and $/hr
            // the panel showed, the card's own minutes, its places as
            // printed and how often it was read. Nothing computes off it.
            offered: offeredOf(marked)
          });
          // ...and, off DoorDash's card with two stores or more, every
          // store in the card's order with its printed door (storesOf; the
          // owner, 31 Oct: "the pins for the pickup and drop off could be
          // captured and mapped"): each door asked for its pin as
          // `pickupLine` is (pickupAsks), and the run drawn car -> each
          // store -> the end (heldStoresOf, live.html), with the card's
          // dropoff shape — how many customers, and the orders under one.
          // Set only on such an order, so every other hold is the shape it
          // was, key for key.
          var tookStores = storesOf(marked);
          if (tookStores) {
            took.stores = tookStores;
            took.dropoffs = countOf(marked.dropoffs, 1);
            took.dropoffOrders = countOf(marked.dropoffOrders, 1);
          }
          // ...and which surface took it, for the offers page's alone.
          if (offersHolds) took.tookOn = 'offers';
          keepTookPress(took.id, tookAt);
          // Placed by placeTook: replacing the order in the car, as the
          // slot did, with carrying two off; added beside it with it on.
          var placed = placeTook(took, marked, inCar, tookAt);
          replacedHold = placed.replaced;
          putDownPay = placed.putDownPay;
          reofferHold = placed.reoffer;
          reofferFor = took.id;
          if (placed.added) addedHold = took;
          // ...and the assembler told: its pool of planner pages is retried
          // against this hold, where everything read before the Took is
          // about the order before and is refused.
          Assemble.took(assembly, assemblerHeld(Date.now()));
          retryPool();
        } else {
          // Through holding() as well: taking the mark back off an order the
          // rest of the rig has already forgotten should not depend on which
          // of the two ways of asking this line happens to use.
          var carried = heldOrders(Date.now()).filter(function (h) {
            return h.id === note.id;
          });
          if (carried.length) {
            setHeld(scanner.held.filter(function (h) { return carried.indexOf(h) === -1; }));
            // No drop row is written for a Took taken back (it was not
            // delivered, and AUDITS.md's pin log names it open), but the
            // order did leave the car, and its record says how. The
            // offers page's untick is putDown's `offers` instead, below.
            if (note.via !== 'offers') orderRowsAlone(carried, 'untick', Date.now());
          }
        }
      }
      // ...and whether there is now an order in the car, because marking is
      // the ONLY moment the panel can learn it in time to matter.
      //
      // The driver accepts on their phone, the card vanishes from the mount,
      // they press "Took" here - and the destination is on the phone RIGHT
      // NOW. But the panel only heard about a held order through a reading
      // (see withStack, which attaches `holding` when `read.ready`), and
      // there is no reading: the card is gone. So the two buttons that exist
      // for this exact moment, Drop and the destination scan, stayed hidden
      // until the NEXT offer card arrived - by which time the phone is
      // showing that card and not the address.
      //
      // Answered off the same question as everywhere else, so a hold the
      // server has already expired does not put a button back on the panel.
      //
      // ...and, beside the yes or no, the order as the stream describes it
      // (heldForPanel), so Map view has the held end from this moment and
      // not from the next reading. Until one arrived the page drew the
      // accepted card's dropoff as that CARD's, and lost it with the card.
      // The offers page's ✓ taken back (or a pass) on an order in the car is
      // Drop for that order, `by: 'offers'` (offersTickHolds' header).
      var offersPutDown = [];
      if (note.kind === 'mark' && note.via === 'offers'
          && (note.accepted === null || note.accepted === false)) {
        offersPutDown = heldOrders(Date.now()).filter(function (h) { return h.id === note.id; });
        if (offersPutDown.length) putDown(Date.now(), 'offers', function () {}, offersPutDown);
      }
      var heldAfter = holding(Date.now());
      // The replaced order's drop row, the same shape putDown writes, and
      // the panel told — every panel, through the stream, and this one in
      // the reply too in case its stream is down. Best-effort like every
      // annotation: the mark is already on disk and is the driver's fact.
      // A row for EACH order put down: a trip replaced is every order of it
      // (placeTook), an add-on's row saying so (asAddOnRow).
      if (replacedHold && replacedHold.length) {
        var dropNow = Date.now();
        var dropRows = replacedHold.map(function (r) {
          var dropRow = { v: 1, kind: 'drop', at: dropNow, id: r.id,
                          seq: dropNow, acceptedAt: r.acceptedAt,
                          by: 'replaced' };
          // ...with two in the car at the press, as putDown says it.
          if (carriedAtTook >= 2) dropRow.carried = carriedAtTook;
          // ...and, when this Took's card is the order's own card sent again
          // at a new pay, which card took its place. Nothing withdrew the
          // first card's ✓, so the fold kept both taken and the driving
          // screen's shift line added both payouts into `earned`: one $14.90
          // delivery, re-sent from $12.40 and ticked twice, read took 2 and
          // $27.30. The row now says it was a re-offer (the fold's
          // supersededBy), and no mark is ever written for the first card:
          // the driver's ✓ stands as they made it.
          if (r === reofferHold && reofferFor) {
            dropRow.reoffer = true;
            dropRow['for'] = reofferFor;
          }
          return JSON.stringify(asAddOnRow(withOutcome(dropRow, r), r)) + '\n'
            // ...and its record (orderRow), ended by this Took.
            + orderLine(orderRow(r, 'replaced', dropNow, { carried: carriedAtTook }));
        });
        appendLines(dropRows.join(''), function (dropErr) {
          if (dropErr) console.error('journal: could not record a replaced hold: '
                                     + dropErr.message);
        });
        var replacedSaid = { at: dropNow, saidForMs: HELD_REPLACED_SAID_MS };
        // A Took past MAX_HELD says WHICH order it put down, by its pay.
        if (putDownPay !== null) replacedSaid.pay = putDownPay;
        broadcast({ heldReplaced: replacedSaid });
      }
      var tookReply = { ok: true, note: note,
                        replaced: replacedHold && replacedHold.length
                          ? Object.assign({ at: Date.now(), saidForMs: HELD_REPLACED_SAID_MS },
                                          putDownPay !== null ? { pay: putDownPay } : {})
                          : null,
                        holding: !!heldAfter,
                        held: heldForPanel(heldAfter) };
      // With carrying two on: every order, and the one this Took ADDED —
      // the panel's Undo for it sends the untick this handler already
      // takes (accepted: null), which puts that order down and no other.
      // ...and with it in force by a trip (carryingTwo) — joined by this
      // Took, or before it: the panel's list is then the one in the car,
      // not the trip this Took replaced.
      if (carryTwo() || joinedAtTook || carryingTwo(Date.now())) {
        tookReply.orders = ordersForPanel(Date.now());
        tookReply.added = addedHold && heldById(holdIdOf(addedHold), Date.now())
          ? { holdId: holdIdOf(addedHold), id: addedHold.id,
              pay: numOrNull(addedHold.pay), undoForMs: UNDO_ADDED_MS }
          : null;
      }
      // The offers page is told what its press did to the car: put the order
      // in it, recorded only (and why), or put it down. And every panel is
      // told on the stream, as a reading tells it (`holding` with no
      // `ready`): no panel made this press, so no reply reaches one.
      if (note.kind === 'mark' && note.via === 'offers') {
        var nowHeld = heldOrders(Date.now()).filter(function (h) {
          return h.id === note.id;
        })[0] || null;
        tookReply.car = offersHolds ? { held: !!nowHeld, holdId: holdIdOf(nowHeld) }
          : offersPutDown.length ? { putDown: true }
          : fromOffers ? { held: false, why: fromOffers.why }
          : null;
        if (offersHolds || offersPutDown.length) {
          var carSaid = { holding: heldForPanel(heldAfter), heldBy: 'offers' };
          if (carryingTwo(Date.now())) carSaid.orders = ordersForPanel(Date.now());
          broadcast(carSaid);
        }
      }
      sendJson(res, 200, tookReply);
    });
  });
}

/* The journal's doors, every one of which answers off the rows readJournal
 * gives: the sync's three (ingest, notes, newest) and the pages' five (the
 * journal and its CSV, the Trends tab, today's line, the shift).
 *
 * route() asks it from two places, and the two are not one by accident. The
 * sync's doors are asked by the raw path, ingest a POST, ahead of the gate
 * that refuses every method but GET and HEAD; the pages' are asked after it,
 * by the path decoded, so /api/%6Aournal is the journal and
 * /api/journal/%6Eewest is no door at all. Folding them into one call would
 * move one set across that gate or that decode. `p` is whichever path the
 * caller asked by. */
function journalRoute(req, res, p) {
  // Rows arriving from a scanner that is not this machine.
  //
  // The rig lives in a car behind cellular NAT, so nothing here can reach it —
  // it has to push, and it pushes to whatever host is running this file with
  // SCANNER=0 and JOURNAL pointed at the copy. That copy is the reason this
  // exists: the journal is the one irreplaceable thing the rig produces, 5.7MB
  // a week of driving (rpi/journal.py's WEEK_BYTES, where that is measured),
  // and until now there was exactly one of it, on an SD card, in a car.
  //
  // Idempotent on purpose, and that is the whole design. Every row can say what
  // makes it itself (see syncKey), so the same batch can arrive twice — or ten
  // times — and only what this file has never seen gets appended. That removes
  // the bookkeeping that normally breaks a sync: there is no stored offset to
  // drift out of step, no resume logic, nothing to repair after a connection
  // drops mid-upload. The sender can be crude and still be correct.
  //
  // Deliberately unauthenticated by default, because the deployment this was
  // written for keeps the whole machine behind a VPN. SYNC_TOKEN turns on a
  // check if that ever stops being true; unset, this costs one comparison.
  if (req.method === 'POST' && p === '/api/journal/ingest') {
    if (SYNC_TOKEN && req.headers['x-sync-token'] !== SYNC_TOKEN) {
      return sendJson(res, 403, { ok: false, error: 'bad token' });
    }
    return readBody(req, MAX_SYNC_BODY, function (err, text) {
      // Held from here, not from readJournal: the body is already in hand by
      // now, so the lock covers the read-modify-write and nothing slower.
      // Every path out of the handler below goes through `fail` or `finish`,
      // and both release.
      ingestLock(function (release) {
      var fail = function (why, code) {
        release();
        sendJson(res, code || 400, { ok: false, error: why });
      };
      var finish = function (body) {
        release();
        sendJson(res, 200, body);
      };
      if (err) return fail(err.message);
      // Fresh: a read that began after the last upload's append, never one
      // already in flight (readNext says what joining one did).
      readJournal(function (existing, readErr) {
        // Without the rows already here there is no de-duplication, and
        // appending anyway turns every re-send into a copy. Refusing is the
        // only honest answer: the sender retries, and nothing is lost.
        if (!existing) {
          return fail('cannot read the journal to merge into it ('
                      + (readErr && readErr.code || 'unknown') + ')', 500);
        }
        var seen = {};
        existing.forEach(function (r) {
          var k = syncKey(r);
          if (k) seen[k] = true;
        });
        var fresh = [];
        var malformed = 0;
        text.split('\n').forEach(function (line) {
          line = line.trim();
          if (!line) return;
          var row;
          try { row = JSON.parse(line); } catch (e) { malformed++; return; }
          var key = syncKey(row);
          // Nothing that can be sent twice without being recognised can be
          // stored, because there would be no way to avoid writing it again on
          // the next upload.
          if (!key) { malformed++; return; }
          if (seen[key]) return;
          seen[key] = true;
          fresh.push(JSON.stringify(row));
        });
        if (!fresh.length) {
          return finish({ ok: true, added: 0,
                          malformed: malformed,
                          have: existing.length });
        }
        // Appended, like the scanner does it: O_APPEND, one write, so a reader
        // part way through never sees half a row.
        //
        // The directory is made first, because the commonest way this fails is
        // that nobody made it. JOURNAL is usually pointed somewhere outside the
        // checkout — /var/lib/uberscan is the obvious choice — and setting the
        // variable is the memorable half of that; mkdir is the half that gets
        // forgotten, and the rig then gets HTTP 500 with the reason sitting in
        // a log it cannot see.
        withDirectory(JOURNAL_PATH, function (dirErr) {
          if (dirErr) {
            console.error('journal ingest: ' + dirErr.message);
            return fail('could not create ' + path.dirname(JOURNAL_PATH)
                        + ' (' + dirErr.code + ')', 500);
          }
          appendLines(fresh.join('\n') + '\n', function (writeErr) {
          if (writeErr) {
            console.error('journal ingest: ' + writeErr.message);
            // The errno, because 'could not append' is not something anyone can
            // act on and this is the only message that reaches the machine that
            // needs to act. ENOENT is a directory nobody made; EACCES is a
            // process that cannot write where it was pointed.
            return fail('could not append (' + writeErr.code + ')', 500);
          }
          console.log('journal ingest: +' + fresh.length + ' row(s), '
                      + (existing.length + fresh.length) + ' total');
          finish({ ok: true, added: fresh.length,
                   malformed: malformed,
                   have: existing.length + fresh.length });
          });
        });
      }, failedRequest(req, res, release), { fresh: true });
      });
    });
  }

  // What the far end already has, so a sender knows where to start. Cheap
  // enough to call every few minutes and the only thing the rig needs to ask.
  // The driver's own tags, verbatim, for the rig to pull back from the copy.
  //
  // The sync ran one way. A tick made on the copy at home — the likelier
  // place to review a week, on a monitor rather than an 800x480 panel — was
  // written to the copy's journal and stayed there: the rig's offers page
  // showed that week untagged and its advice ran without the ticks, and
  // advise() says itself that tagging a handful of trips is worth more than
  // another shift of scanning. This is the other direction. Raw rows, not
  // the folded view /api/journal gives, because what is being copied is the
  // record of what the driver did, and the rig folds it itself. Unauthenticated
  // like /api/journal/newest: the same VPN, the same driver's own data.
  if (req.method === 'GET' && p === '/api/journal/notes') {
    var sinceNotes = clampNumber((url.parse(req.url, true).query || {}).since,
                                 0, CLOCK_BELIEVABLE_UNTIL, 0);
    return readJournal(function (rows, readErr) {
      if (!rows) {
        return sendJson(res, 200, {
          ok: false, readable: false,
          error: 'cannot read the journal (' + (readErr && readErr.code || 'unknown') + ')'
        });
      }
      // The driver's tags, and the offers the driver made — typed on the
      // keypad or read by the phone's own scanner — which are rows nothing
      // but a browser wrote and so exist only where that browser was pointed.
      // Made on the copy at home, they would otherwise stay there like a mark
      // did.
      var notes = rows.filter(function (r) {
        return r && (r.kind === 'mark' || r.kind === 'rule'
                     || r.typed === true || r.browser === true)
          && (r.at || 0) >= sinceNotes;
      });
      sendJson(res, 200, { ok: true, notes: notes });
    }, failedRequest(req, res));
  }

  if (req.method === 'GET' && p === '/api/journal/newest') {
    return readJournal(function (rows, readErr) {
      // Answering 0 here is not a small error: the sender treats it as "the
      // far end has nothing", falls back to a thirty-day floor and re-sends a
      // month of offers, every ten minutes, for as long as the fault lasts.
      //
      // But not a 500 either, because this endpoint is also how the sender
      // works out what the far end can do — whether it understands `mkdir`,
      // whether it is an old build at all — and a rig told nothing about a
      // reachable machine goes on to blame it for being out of date. So it
      // answers, says it cannot read, and simply does not offer a number.
      if (!rows) {
        return sendJson(res, 200, {
          ok: false, readable: false,
          error: 'cannot read the journal (' + (readErr && readErr.code || 'unknown') + ')',
          can: SYNC_CAN
        });
      }
      // The newest *offer*, not the newest row.
      //
      // The sender resumes from an hour before this, so whatever it means has
      // to be "how far through the offers I am". Every row counted equally,
      // and the driver's own tags are rows: ticking "I took this" on the copy
      // machine stamped a row with the current time, the rig then resumed from
      // an hour before *that*, and every offer older than an hour that had not
      // yet been sent was skipped — permanently, because nothing ever looks
      // further back. Tagging one offer here could quietly cost a day of them.
      // ...and the same count over a window the sender names, which is what
      // makes the reconciliation below an apples-to-apples one.
      //
      // The sender only ever ships the last `--days`, so the offers it holds
      // from before that window are not a gap and must not be counted as one.
      // It windows its own side; if this side answers with an all-time total,
      // the comparison is a windowed count against an unwindowed one and the
      // shortfall can never be seen. `since` is the sender's window, anchored
      // to this copy's own newest row so both edges are the same instant.
      var since = Number((url.parse(req.url, true).query || {}).since);
      var wantWindow = isFinite(since) && since > 0;
      // Worked out once per request rather than per row: it is a fact about
      // this machine's clock, not about the row, and asking Date.now() forty
      // thousand times inside a fold would also let the ceiling drift while
      // the fold is running.
      var ceiling = futureCeiling();
      var newest = 0, offers = 0, offersSince = 0;
      rows.forEach(function (r) {
        if (r.kind) return;                       // a tag, not an offer
        offers++;
        /* A moment that never happened is not a position in the offers.
         *
         * This line compared `(r.at || 0)` and then assigned the RAW `r.at`,
         * with no ceiling at either end. One row stamped 1e20 — a phone with a
         * wrong clock, and journal-client.js takes `at` from the phone's own
         * Date.now() — made this answer `newest: 1e20`. sync.py sets
         * `floor = newest - 1h` from that, rows_since then keeps only rows
         * below CLOCK_BELIEVABLE_AFTER, and every real offer from that moment
         * on is skipped. For ever: nothing ever looks further back.
         *
         * And it is silent at every step. The shortfall check cannot see it —
         * its own window is anchored to the same poisoned `newest`, so both
         * sides count the one bad row and agree. The run exits 0, says
         * "nothing new" (suppressed by --quiet in the installed unit) and
         * refreshes the .synced stamp, so doctor.py reports a backup made
         * minutes ago. The only copy of the one file that cannot be
         * regenerated stops growing while both ends report success.
         *
         * Sanitised once and used for both answers, because a row that is not
         * a moment is not inside the sender's window either — and counting it
         * there would be the same disagreement one line down. Erring this way
         * makes the far end look short and the sender re-send, which is the
         * safe direction; the other way round is the one that loses rows. */
        var at = (typeof r.at === 'number' && isFinite(r.at)
                  && r.at <= ceiling) ? r.at : 0;
        if (wantWindow && at >= since) offersSince++;
        if (at > newest) newest = at;
      });
      // What this build can do, so the sender can tell "I am misconfigured"
      // from "the far end is old" without a human having to compare error
      // strings. A rig spent two rounds on that: the copy machine had not been
      // updated, the only symptom was an error message missing a detail the new
      // build adds, and nothing said so.
      sendJson(res, 200, { ok: true, newest: newest, have: rows.length,
                           // So the sender can notice it holds more
                           // than this copy does and repair the gap
                           // itself, rather than needing somebody to
                           // think of running --all.
                           offers: offers,
                           // ...counted over the window the sender
                           // asked about, when it asked. Absent
                           // when it did not, and absent from older
                           // builds, which is how the sender knows
                           // to fall back to the whole-file
                           // comparison rather than reading a
                           // missing key as a copy holding nothing.
                           offersSince: wantWindow ? offersSince : undefined,
                           can: SYNC_CAN });
    }, failedRequest(req, res));
  }

  // Everything the scanner has kept. The file itself is inside rpi/, which the
  // static handler refuses to serve, and it stays that way — this returns the
  // rows and nothing else, so the path is never taken from the request.
  if (p === '/api/journal' || p === '/api/journal.csv') {
    var q = url.parse(req.url, true).query || {};
    var days = clampNumber(q.days, 0, 3650, 30);
    var limit = clampNumber(q.limit, 0, 20000, 5000);
    // The page can name an exact start instead of a span. It has to, for
    // "today": a trailing 24 hours folds last night's shift into this morning's
    // figures, and only the browser knows where the driver is and therefore
    // when their day began.
    var since = clampNumber(q.since, 0, CLOCK_BELIEVABLE_UNTIL, 0);
    // ...and an end, for a reader that must page past `limit` (the places
    // report, the reporting review's R2): only the offers LISTED stop before
    // `until`; the window, its takes, records and every figure over it are
    // the same as without it, so a second page is only older offers.
    var until = clampNumber(q.until, 0, CLOCK_BELIEVABLE_UNTIL, 0);
    var withHidden = q.hidden === '1';
    return readJournal(function (rows, readErr, torn) {
      // This one may degrade — a driver looking at the offers page is better
      // served by the page than by a 500 — but not silently. An empty history
      // and an unreadable one look identical otherwise, and the second is the
      // one worth acting on.
      var unreadable = rows ? null : (readErr && readErr.code || 'unknown');
      rows = rows || [];
      /* The window, worked out before the fold rather than after it.
         It was computed forty lines below and used only to filter the fold's
         OUTPUT, so a request for today folded the whole year and then threw
         nearly all of it away. The figure is identical either way — rowsFor
         keeps every row that can change an answer inside the window — but the
         work is now proportional to the window the driver asked for. */
      var floor = since || (days > 0 ? Date.now() - days * 86400000 : 0);
      var offers = latestPerOffer(rows, floor);
      // Both taken off the array before anything filters it. `filter` returns a
      // new array and these ride on the old one as properties, so a line moved
      // below the first filter would quietly become an empty list — which reads
      // on the page as a shift where the rig was never asked, rather than as a
      // reader that dropped them.
      var seen = offers.seen || [];
      var pairs = offers.pairs || [];
      // The window first, then the count of what is hidden inside it.
      //
      // Counting before the filter meant the page said "3 offers are hidden and
      // left out of everything here" while looking at today, where "here" is
      // the window and the 3 were every hidden offer the journal has ever held.
      // A number that does not describe what is on screen is worse than no
      // number, because it is the one a driver checks their arithmetic against.
      // Rows stamped before the rig had a clock, taken out of EVERY window and
      // counted, rather than out of three windows and left in the fourth.
      //
      // A Pi has no real-time clock. It boots in 1970 and jumps when NTP
      // arrives, and anything it read before then is on disk with a date in
      // 1970. Those rows fell outside Today, 7 days and 30 days without a word
      // said — and on All, where `floor` is zero, they came BACK: a phantom
      // day headed "Thu, Jan 1" at the far end of the list, its offers counted
      // in every figure on the page under a date nobody drove. shiftSummary
      // already counts these for the driving screen; this is the same rule for
      // the same rows, and the page says how many there are.
      //
      // Hidden ones are not counted, because shiftSummary does not count them
      // either, and the two pages printed different figures for the same
      // file: 2 here, 1 on the driving screen, over one hidden test card read
      // before NTP arrived. windowOffers is that one rule now, for both.
      var win = windowOffers(offers, floor);
      var beforeClock = win.beforeClock;
      var hidden = win.hidden;
      offers = win.kept;
      // Hidden rows are still on disk — nothing here deletes — but they are out
      // of every figure and every export unless asked for by name. The test card
      // a driver presents to check the rig is not an offer they were made, and
      // leaving it in quietly drags the median toward whatever that card says.
      if (!withHidden) offers = shownOffers(offers);
      // The whole window, before the cap: the per-mile tables and the orders
      // taken describe every offer in it, not the newest `limit` of them, and
      // an order whose card fell under the cap was missing from `taken`.
      var windowed = offers;
      if (until) offers = offers.filter(function (r) { return (r.at || 0) < until; });
      // How many there really are in this window, kept before the cap. Without
      // it the page cannot tell a window of 5000 offers from a window of
      // 60000 truncated to 5000 — and it was labelling the second one "All",
      // computing the median and the $/hr ladder over an unannounced subset.
      var total = offers.length;
      if (limit && offers.length > limit) offers = offers.slice(-limit);
      if (p === '/api/journal.csv') {
        // A journal that could not be READ is refused here rather than
        // downloaded as an empty spreadsheet.
        //
        // The branch above it exists for exactly this — "an empty history and
        // an unreadable one look identical otherwise, and the second is the
        // one worth acting on" — and the JSON reply carries `unreadable`,
        // `torn` and `truncated` further down so the offers page can say all
        // three. This branch returned before any of them, and toCsv([]) is a
        // header line and nothing else: 200 OK, Content-Disposition,
        // `uber-scan-offers.csv`, no rows. Indistinguishable from a quiet
        // week, on the one artefact a driver saves and a backup script
        // collects. README.md calls this "a CSV of everything".
        //
        // The state is not hypothetical: readJournal's own comment records a
        // server running as a user that could append to the journal and not
        // read it.
        if (unreadable) {
          return send(res, 503, 'the journal could not be read (' + unreadable
                      + ')\n', { 'Content-Type': 'text/plain; charset=utf-8' });
        }
        // Lines that WERE written and are now unreadable, and rows the cap
        // dropped. Neither can be a row in the file — a spreadsheet with an
        // extra row in it is a spreadsheet with a wrong total — so they go in
        // the headers, where curl -i and every HTTP client can see them and
        // nothing that parses the CSV has to change.
        var head = {
          'Content-Type': 'text/csv; charset=utf-8',
          'Content-Disposition': 'attachment; filename="uber-scan-offers.csv"'
        };
        if (torn) head['X-Uber-Scan-Torn'] = String(torn);
        if (total > offers.length) {
          head['X-Uber-Scan-Truncated'] = offers.length + ' of ' + total;
        }
        // Gzipped for a browser off this machine that takes it (gzipFor):
        // 8.6 MB of CSV for an invented 12,000-offer record is 1.1 MB at
        // level 1, 38 ms of CPU on the container the suites run on.
        return sendGzipped(req, res, 200, toCsv(offers), head, 1);
      }
      // What the rig watched go past, over the same window. Summed here rather
      // than shipped row by row: there is one of these every couple of minutes
      // of scanning and the page wants the total, not the series.
      var watched = { saw: 0, kept: 0 };
      seen.forEach(function (r) {
        // The same clock rule as the offers, or on All — where `floor` is
        // zero — the cards tallied before NTP set the clock were counted as
        // watched while every offer from that stretch was set aside, and the
        // fraction recorded read lower than it was.
        if ((r.at || 0) < CLOCK_BELIEVABLE_AFTER) return;
        if (floor && (r.at || 0) < floor) return;
        watched.saw += r.saw || 0;
        watched.kept += r.kept || 0;
      });
      // Row by row, unlike `seen`, and not capped by `limit`.
      //
      // There is one of these per offer read with a job already in the car —
      // a handful in a shift, not the thousands the offer log holds — and each
      // one is a decision the driver may want to check against what happened.
      // A total would answer none of the questions worth asking of them.
      //
      // Newest first, because a shift is read from its end: the pairing a
      // driver wants is nearly always the one they just made.
      var taken = takenRuns(rows, floor, windowed);
      // ...and each order's own record, for the offers page's "Order record"
      // under its offer row and its CSV (orderRecords).
      var records = orderRecords(rows, floor);
      var window = pairs.filter(function (r) { return !floor || (r.at || 0) >= floor; })
                        .sort(function (a, b) { return (b.at || 0) - (a.at || 0); });
      // Gzipped at level 1 for a browser off this machine (gzipFor), as
      // /api/trends is: 4.7 MB for 30 days of an invented 12,000-offer
      // record is 0.58 MB, 19 ms of CPU (11.3 MB for All: 1.37 MB, 43 ms).
      sendGzipped(req, res, 200, JSON.stringify({ count: offers.length, total: total,
                                      truncated: total > offers.length,
                                      days: days, hidden: hidden,
                                      watched: watched,
                                      // Null unless the journal is there and
                                      // could not be read, in which case the
                                      // emptiness below is not a record of a
                                      // quiet week.
                                      unreadable: unreadable,
                                      // Not a window figure: these rows have
                                      // no date, so they are in no window,
                                      // and the count is the same whichever
                                      // range is asked for.
                                      beforeClock: beforeClock,
                                      // Lines in the file that would not parse
                                      // at all. Different from `unreadable`,
                                      // which is the whole file being
                                      // unavailable: these are rows that were
                                      // written and are now gone, and they
                                      // cannot be got back. Reported for the
                                      // same reason `beforeClock` is — a row
                                      // missing from every figure with nothing
                                      // saying so is the one failure this
                                      // project keeps writing sections about.
                                      torn: torn || 0,
                                      pairs: window,
                                      // What each order taken in the window
                                      // really took, and the restaurants'
                                      // waits (takenRuns, storeWaitsOut).
                                      taken: taken,
                                      // The order rows themselves, newest
                                      // per order (orderRecords): the same
                                      // rows this journal holds, through
                                      // the same door and nothing else.
                                      records: records,
                                      waits: storeWaitsOut(),
                                      // What $/mi to accept, read off the
                                      // window: four descriptions, no rule
                                      // (perMileSeen and its neighbours).
                                      perMileSeen: perMileSeen(windowed),
                                      cardVsReal: cardVsReal(taken),
                                      realByPerMile: realByPerMile(taken),
                                      refigured: refigured(windowed, taken),
                                      // What to aim for: $/hr and $/mi by
                                      // time of day, the replay's line, the
                                      // towns (targetsOut). Over the offers
                                      // listed, as the page's own replay is.
                                      targets: targetsOut(offers, taken, rows),
                                      // The rig's "keepPlaces" as the
                                      // scanner last said it (null where it
                                      // has not: the copy at home), for the
                                      // every-offer CSV, which leaves its
                                      // GPS and place columns empty while it
                                      // is off (trends.js offersCsv). A
                                      // setting, not a place.
                                      keepPlaces: typeof scanner.keepPlaces === 'boolean'
                                        ? scanner.keepPlaces : null,
                                      offers: offers }),
                  { 'Content-Type': 'application/json; charset=utf-8' }, 1);
    }, failedRequest(req, res));
  }

  // The offers page's Trends tab (trends.js; the owner, Nov 2026): every offer
  // in the window as a few short columns, and the runs of scanning. See
  // trendsOut for what is sent and why the cap is not applied.
  if (p === '/api/trends') {
    // Shut under lite by lite/lite.js's list, which handler() asks before
    // route(); rpi/test_lite.py holds the 404 (`lite: true`) the tab hides on.
    var tq2 = url.parse(req.url, true).query || {};
    var tdays = clampNumber(tq2.days, 0, 3650, 30);
    var tsince = clampNumber(tq2.since, 0, CLOCK_BELIEVABLE_UNTIL, 0);
    return readJournal(function (rows, readErr) {
      if (!rows) {
        return sendJson(res, 503, { ok: false, unreadable: readErr && readErr.code || 'unknown' });
      }
      var tfloor = tsince || (tdays > 0 ? Date.now() - tdays * 86400000 : 0);
      var tbody = JSON.stringify(trendsOut(rows, tfloor, tdays));
      // Gzipped where the browser says it can take it (the reporting
      // review's T9): the answer is seven columns of digits, 1.3 MB for a 3x
      // record, and the phone on the rig's Wi-Fi or a VPN waited on it.
      // Level 1: the columns compress about fivefold at the fastest level,
      // and the Pi's CPU is the scarcer thing (lite never reaches here). Not
      // for the Pi's own browser since the server review (gzipFor).
      sendGzipped(req, res, 200, tbody, { 'Content-Type': 'application/json; charset=utf-8',
                                          'Cache-Control': 'no-store' }, 1);
    }, failedRequest(req, res));
  }

  // What the shift adds up to so far, for the one line of it the driving screen
  // shows. The offers page works this out for itself from the rows it already
  // has; the driving screen has no rows and must not grow a second copy of the
  // rule for deciding which ones count, so the arithmetic happens here.
  if (p === '/api/today') {
    var tq = url.parse(req.url, true).query || {};
    var sinceMs = parseInt(tq.since, 10);
    // Required, and required to be believable. /api/journal can afford
    // clampNumber's zero fallback because `days` independently defaults to 30;
    // alone, a zero floor means the entire journal, which the caller would then
    // put on a panel under the word "today". A window this endpoint cannot
    // believe is an error, never a silent all-time figure.
    //
    // The browser names it, for the reason /api/journal takes it from the
    // browser too: only the page knows where the driver is, and therefore when
    // their day began. 4am, in their timezone, is journal.html's boundary and
    // the one the page sends.
    if (!isFinite(sinceMs) || sinceMs < CLOCK_BELIEVABLE_AFTER
        || sinceMs > CLOCK_BELIEVABLE_UNTIL) {
      return sendJson(res, 400, {
        ok: false,
        error: 'since must be an epoch-ms moment in this century'
      });
    }
    return todaySummary(sinceMs, function (answer) {
      sendJson(res, 200, answer);
    }, failedRequest(req, res));
  }

  // Today's shift as the end-of-shift report has it, for shift.html: see
  // shiftReported. Read-only, as the page is.
  if (p === '/api/shift') {
    var sq = url.parse(req.url, true).query || {};
    var sday = typeof sq.day === 'string' && sq.day ? sq.day : driverDay(Date.now());
    if (!/^\d{4}-\d\d-\d\d$/.test(sday)) {
      return sendJson(res, 400, { ok: false, error: 'day must be YYYY-MM-DD' });
    }
    return shiftReported(sday, function (code, answer) {
      sendJson(res, code, answer, { 'Cache-Control': 'no-store' });
    });
  }
}

function route(req, res) {
  // The path as asked, worked out once for every door below that is asked
  // by it; the GET doors after the gate ask the decoded `pathname`.
  var p = Lite.askedPath(req.url);
  // Noting what happened to an offer, which ones were taken and which to
  // hide: see markRoute.
  if (req.method === 'POST' && p === '/api/offers/mark') return markRoute(req, res);

  /* Put the order down. The driver has dropped it off and the next offer is a
   * standalone job again.
   *
   * Separate from the mark, and deliberately: the mark is a permanent fact
   * about the journal — this offer was taken — and dropping it off does not
   * make that untrue, so the mark is never touched here. The hold itself is
   * not in the journal either: it lives in holding.json beside it, written by
   * setHeld() and read back by loadHolding() — see the comment above
   * those, which answers what this one used to say ("memory only").
   *
   * WHAT IS APPENDED is a second fact, not an edit of the first: a `kind:
   * 'drop'` row saying that at this moment the driver pressed Drop on this
   * offer. It is the one quantity the ledger says the rig lacks — the re-timing
   * entry in AUDITS.md's Settled closes on "the honest route to the driver's
   * actual question needs elapsed times, not a model of them ... That is a data
   * problem" — and it costs the driver nothing, because they already press
   * Drop and the hold already knows when the card was on the screen.
   *
   * COLLECTION ONLY. Nothing in this repository reads a drop row, and nothing
   * may divide by `at - acceptedAt`: an observed elapsed time turned into a
   * rate on the glass is the re-timing Settled refuses, arriving by a new door.
   * It is data to be held against the card's own stated minutes, by hand, once
   * a week of it exists. And it is censored: a row exists only for a press
   * made while holding() still held the job, so a delivery that ran past its
   * stated time × HOLD_OVERRUN + HOLD_GRACE_MS leaves no press row. It leaves
   * a `by: 'expiry'` row instead (expiredRows), dated when that clock ran out:
   * when the rig stopped counting the job, not when the job ended. Absence of
   * a press is not "never delivered".
   *
   * And it names the order the RIG was holding, which is not always the one
   * just delivered. The hold is one slot and the last tick takes it, so with
   * two jobs in the car a Drop pressed at the first delivery puts down — and
   * writes a row naming — the second, which is still in the car; the press at
   * the second delivery then finds nothing held and writes nothing. On the
   * week of 1,166 offers, 7 of the 31 ticks landed while an earlier tick was
   * still inside its own stated minutes, and in 6 of those the earlier job was
   * stated to end first. So `at - acceptedAt` on a drop row is an elapsed time
   * for the named job only when no other tick overlaps it; whoever reads these
   * rows checks the marks either side before trusting one.
   *
   * The tick that takes the slot now says so: it writes a drop row for the
   * order it put down, `by: 'replaced'` (see the mark handler), so a first job
   * no longer leaves the record with nothing saying how its hold ended. Its
   * `at - acceptedAt` is the time to the second tick, not to a delivery, and
   * is never an elapsed time for anything.
   *
   * `seq` is the press time, NOT 1. syncKey carries an unknown kind across on
   * `[kind, id, seq]`, so with a constant seq every drop row for one offer
   * collapses onto one key and the second is thrown away on the copy at home
   * as a duplicate of the first — the same collapse the `id: null` paragraph
   * in syncKey records. Re-ticking the same card and dropping it again is two
   * presses and two rows. Keyed by the fallback rather than by a branch of its
   * own, so a NucBox one build behind still stores it.
   *
   * It answers the same either way. Pressing "delivered" with nothing in the
   * car is not an error a driver needs told about; it is the state they wanted,
   * and there is no offer to name, so nothing is written. */
  if (req.method === 'POST' && p === '/api/delivered') {
    // holding(), not the raw slot: "there was an order to put down" has to mean
    // the same thing here as it does on the panel, or the driver is told they
    // put down a job the rig stopped counting an hour ago.
    //
    // Asked BEFORE the list is rewritten, and kept: after it, holding()
    // answers null and the row would have no offer to name (putDown).
    //
    // The row: {v, kind: 'drop', at, id, seq, acceptedAt}, `acceptedAt` dated
    // from the card as the hold is — see acceptedAt in the mark handler — so
    // this is the same clock holding() expires the job on. putDown() writes
    // it, for this press and for the GPS drop alike (which adds `by: 'gps'`);
    // a Took that replaces a hold writes the same row with `by: 'replaced'`,
    // and an order that outlives its own clock `by: 'expiry'`, dated when the
    // clock ran out (expiredRows). Every one of them also says, in words, how
    // the order's end was pinned or why not (`end`, `pickups`: pinOutcome).
    //
    // The order is down whether or not the row landed, so the answer is
    // still ok: the panel believes this reply about the HOLD (see the Drop
    // handler in live.html) and the hold is gone. The lost row is said out
    // loud like every other append on this server, because a collection
    // that silently stopped would be read in a week as a driver who never
    // pressed Drop.
    //
    // WITH TWO ORDERS IN THE CAR (carrying two on, or an add-on held with its
    // trip: carryingTwo) a press names one of them,
    // and the server does not guess which. One tap puts down the order the
    // latest good fix is at the pinned door of, or the one the GPS has seen
    // arrive (dropDecides); otherwise nothing is put down and the reply is a
    // chooser for the panel — ①, ② or both — whose answer comes back as
    // `holdIds`, and those rows say `by: 'chooser'`. Every row written with
    // two in the car says `carried: 2` (putDown).
    return readJsonBody(req, function (bodyErr, body) {
      var asked = (!bodyErr && body) || {};
      var now = Date.now();
      var orders = heldOrders(now);
      // ...and whether two were carried by a trip (carryingTwo) at the press:
      // the reply then says what is left, though one add-on left alone is no
      // longer a trip of two.
      var twoAtPress = carryingTwo(now);
      var answer = function (was, extra) {
        var reply = { ok: true, wasHolding: was };
        if (carryTwo() || twoAtPress) {
          var left = holding(Date.now());
          reply.holding = !!left;
          reply.held = heldForPanel(left);
          reply.orders = ordersForPanel(Date.now());
        }
        sendJson(res, 200, Object.assign(reply, extra || {}));
      };
      // Every press that puts something down offers to take it back (↶ Undo,
      // offerDropUndo): the car as it was just before, and `undo` on the
      // reply once putDown has rewritten the list — which it has by the time
      // it returns, while its `done` waits on the row's append.
      var dropping = function (by, which) {
        var before = undoBefore();
        var undo;
        var was = null;
        var reply = function () {
          // Nothing put down (an order with no stated time is cleared by a
          // bare Drop and counted by nothing): nothing to take back.
          if (!was && undo && dropUndo && dropUndo.id === undo.id) dropUndo = null;
          answer(was, was && undo ? { undo: undo } : null);
        };
        putDown(now, by, function (w) {
          was = w;
          if (undo !== undefined) reply();
        }, which);
        undo = offerDropUndo(before, now);
        if (was !== null) reply();
      };
      if (Array.isArray(asked.holdIds)) {
        var picked = orders.filter(function (o) {
          return asked.holdIds.indexOf(holdIdOf(o)) !== -1;
        });
        if (!picked.length) return answer(false);
        return dropping('chooser', picked);
      }
      if (twoAtPress && orders.length >= 2) {
        var one = dropDecides(orders, now);
        if (!one) {
          return answer(true, { choose: {
            kind: 'drop', closesInMs: CHOOSER_MS,
            rows: orders.map(function (o, i) {
              return { pick: holdIdOf(o), n: i + 1, pay: numOrNull(o.pay),
                       end: o.dropoff || null };
            }) } });
        }
        return dropping(null, one);
      }
      return dropping(null);
    });
  }

  /* ↶ Undo of the Drop just pressed: {id}, the reply's `undo.id`. See
   * offerDropUndo. 409 with nothing changed when there is no such Undo
   * ('nothing to undo'), its UNDO_DROP_MS are up ('too late'), or the car is
   * no longer as that Drop left it ('the car changed'); 503 when the undo row
   * could not be written, the Undo still open. Answered as Drop is, with the
   * order in the car (`holding`, `held`, and `orders` with two), and every
   * panel told on the stream, `heldBy: 'undo'`. */
  if (req.method === 'POST' && p === '/api/drop-undo') {
    return readJsonBody(req, function (err, body) {
      var now = Date.now();
      var u = dropUndo;
      var refuse = function (code, why) {
        sendJson(res, code, { ok: false, error: why });
      };
      if (err || !body || !u || body.id !== u.id) return refuse(409, 'nothing to undo');
      if (now >= u.until) { dropUndo = null; return refuse(409, 'too late'); }
      if (heldKey(scanner.held) !== u.after) {
        dropUndo = null;
        return refuse(409, 'the car changed');
      }
      dropUndo = null;
      restoreDrop(u, now, function (rowErr) {
        if (rowErr) {
          if (rowErr.message === 'the car changed') return refuse(409, 'the car changed');
          dropUndo = u;
          return refuse(503, 'not saved');
        }
        var back = holding(Date.now());
        var reply = { ok: true, restored: u.gone.map(function (g) { return g.holdId; }),
                      holding: !!back, held: heldForPanel(back) };
        var said = { holding: heldForPanel(back), heldBy: 'undo' };
        if (carryingTwo(Date.now())) {
          reply.orders = said.orders = ordersForPanel(Date.now());
        }
        broadcast(said);
        sendJson(res, 200, reply);
      });
    });
  }

  /* The chooser's answer (openChooser): {id, pick}, `pick` one of its rows —
   * an order's holdId, 'card', or 'neither'. Filed by the one road
   * (dropoffArrived) with `cue: 'chooser'`, onto the order or the card picked,
   * and said on the stream as any filed address is. Refused, filing nothing,
   * when the chooser it names has closed (CHOOSER_MS) or been replaced, or the
   * row is not one of its own. 'neither' files nothing and closes it. */
  if (req.method === 'POST' && p === '/api/choose') {
    return readJsonBody(req, function (err, body) {
      var now = Date.now();
      var c = choosing;
      if (err || !body || !c || body.id !== c.id || now > c.until) {
        return sendJson(res, 409, { ok: false, error: 'closed' });
      }
      var said = { dropoff: c.d, at: now };
      if (body.pick === 'neither') {
        choosing = null;
        broadcast({ chooser: null });
        return sendJson(res, 200, { ok: true, filed: null });
      }
      if (body.pick === 'card') {
        if (!c.card || !scanner.offer || scanner.offer.id !== c.card) {
          return sendJson(res, 409, { ok: false, error: 'not one of its rows' });
        }
        choosing = null;
        dropoffArrived(said, { order: null, cue: 'chooser' });
      } else {
        var order = c.among.indexOf(body.pick) !== -1 ? heldById(body.pick, now) : null;
        if (!order) {
          return sendJson(res, 409, { ok: false, error: 'not one of its rows' });
        }
        choosing = null;
        dropoffArrived(said, { order: order, cue: 'chooser' });
      }
      broadcast({ chooser: null });
      if (said.dropoff) broadcast(said);
      retryPool();
      // ...a row whose order refused the press (a store's screen: Assemble.
      // dropoff, rule 5) filed nothing, and the reply says so; the stream has
      // just said why.
      var filed = said.dropoff && !said.dropoff.refused ? body.pick : null;
      sendJson(res, 200, { ok: true, filed: filed });
    });
  }

  /* The held order's end, pinned at door level by Map view (live.html).
   *
   * Body: {holdId, dropoff, lat, lon, name, doorLevel: true}. Kept on the hold
   * — and so in holding.json — only when every part of it is THIS hold's: the
   * hold it names is the one in the car, the dropoff it was pinned for is the
   * one the hold still names, and the door rule holds here too, asked of the
   * same functions the page chose it by (MV.searchPlan's house number, found
   * in the answer's name by MV.hasDoor). Anything else is refused with a
   * reason and changes nothing: a pin for a previous order, a street, a town.
   * See gpsArrival for what the pin is used for. */
  if (req.method === 'POST' && p === '/api/held-end') {
    return readBody(req, 4096, function (err, text) {
      var body = null;
      try { body = err ? null : JSON.parse(text); } catch (e) { body = null; }
      if (!body || typeof body !== 'object') {
        return sendJson(res, 400, { ok: false, error: 'not JSON' });
      }
      // The order the pin names, among those in the car: with more than one,
      // a pin for one is not refused for not being the first.
      var h = heldById(body.holdId, Date.now());
      var why = null;
      var plan = h && typeof h.dropoff === 'string' ? MV.searchPlan(h.dropoff) : null;
      if (!holding(Date.now())) why = 'nothing held';
      else if (!h) why = 'not the order in the car';
      else if (body.dropoff !== h.dropoff) why = 'not where that order ends';
      else if (body.doorLevel !== true || !plan || plan.kind !== 'street' || !plan.door
               || !MV.hasDoor({ name: body.name }, plan.house)) why = 'not door level';
      else if (typeof body.lat !== 'number' || typeof body.lon !== 'number'
               || !isFinite(body.lat) || !isFinite(body.lon)
               || Math.abs(body.lat) > 90 || Math.abs(body.lon) > 180) why = 'no position';
      if (why) return sendJson(res, 409, { ok: false, error: why });
      // The first valid pin for this dropoff wins — the server's own search
      // (searchHeldEnd) or an earlier post — and a later one is a no-op, so an
      // arrival already counted is never reset by a second opinion.
      if (!heldEndPin(h)) {
        h.endPin = { dropoff: h.dropoff, lat: body.lat, lon: body.lon,
                     doorLevel: true, pinnedAt: Date.now() };
        // ...said in the log when this end was said unpinned (pinSaidFound).
        pinSaidFound(holdIdOf(h), 'end', h.dropoff, 'page', memoAsked(holdIdOf(h)));
        // A new end: whatever was learnt about being at an old one (for a
        // dropoff the hold no longer names) is not about this one.
        delete h.arrivedAt;
        delete h.endWhy;
        delete h.endWhyFor;
        delete h.endArea;
        resetArrival(holdIdOf(h));
        saveHold(h);
      }
      sendJson(res, 200, { ok: true });
    });
  }

  /* One of the held order's pickups, pinned by Map view (live.html) inside
   * the held card's disc. Body: {holdId, lat, lon, q}. Kept on the hold (at
   * most PICKUP_PINS_MAX, the newest) for the restaurant guard (pickupNearEnd):
   * a door within PICKUP_GUARD_M of one is not armed; and, named by `q` — the
   * planner line it was searched for — for the GPS to mark that pickup
   * visited (visitPickups). A `q` that is not a string is no name. A pin
   * for another hold, or with no position, is refused and changes nothing.
   * This server searches for the same pickups itself (searchHeldPickup), so
   * Map view need not be opened for the guard to hold; the first valid pin
   * for a text wins, the page's or the server's (keepPickupPin), and the
   * page's says no `by`. */
  if (req.method === 'POST' && p === '/api/held-pickup') {
    return readBody(req, 1024, function (err, text) {
      var body = null;
      try { body = err ? null : JSON.parse(text); } catch (e) { body = null; }
      if (!body || typeof body !== 'object') {
        return sendJson(res, 400, { ok: false, error: 'not JSON' });
      }
      var h = heldById(body.holdId, Date.now());
      var why = null;
      if (!holding(Date.now())) why = 'nothing held';
      else if (!h) why = 'not the order in the car';
      else if (typeof body.lat !== 'number' || typeof body.lon !== 'number'
               || !isFinite(body.lat) || !isFinite(body.lon)
               || Math.abs(body.lat) > 90 || Math.abs(body.lon) > 180) why = 'no position';
      if (why) return sendJson(res, 409, { ok: false, error: why });
      // The one path this server's own search keeps a pickup by too, guard
      // and all (keepPickupPin).
      keepPickupPin(h, { lat: body.lat, lon: body.lon },
                    typeof body.q === 'string' ? body.q : null, null);
      sendJson(res, 200, { ok: true });
    });
  }

  // The one thing on this server that is not a read. It asks the scanner to
  // forget where it thinks the phone is; POST because it changes something, and
  // because a GET would be followed by anything that prefetches links.
  // "Read the screen in front of you as a destination."
  //
  // A request file rather than a reply, like every other thing the web side
  // asks the camera side for: the scanner is sometimes a child of this process
  // and sometimes a systemd unit that has never heard of it, and a file works
  // identically either way. The answer comes back up the scanner's own stdout
  // as a `dropoff` line, which is why this returns as soon as the ask is
  // written rather than waiting for one.
  if (req.method === 'POST' && p === '/api/dropoff') {
    // A press asks the question again — and no longer forgets the planner
    // the order in the car keeps (the owner, 24 Oct: "Would there be a way to
    // have the scan button also merge?"). It did (forgetPlanner), so the
    // press's planner read replaced the pages before it and a press on page 2
    // lost page 1's pickup. Its read now MERGES into them, its own fields
    // winning (Assemble.mergePlanner's `pressed`, at the planner branch), and
    // the panel keeps the held stops through the press too (live.html's
    // dest button), so a reload and the live panel show the same stops.
    return fs.writeFile(DROPOFF_PATH, '', function (err) {
      if (err) return sendJson(res, 500, { ok: false, error: err.message });
      // ...and the same question the same way. This is what the page uses to
      // tell the driver whether the address it is about to read has a job to go
      // onto; answered off the raw slot it would promise one that no longer
      // exists, and the address would land somewhere nothing reads.
      sendJson(res, 200, { ok: true, holding: !!holding(Date.now()) });
    });
  }

  // The journal's sync doors, ingest and what the far end has, ahead of the
  // GET-only gate below as they always were: see journalRoute.
  if ((req.method === 'POST' && p === '/api/journal/ingest')
      || (req.method === 'GET' && (p === '/api/journal/notes' || p === '/api/journal/newest'))) {
    return journalRoute(req, res, p);
  }

  // The rig's calibration, kept beside the offers.
  //
  // 400 bytes, and it is the corners, the lens, the flicker-safe exposure and
  // the driver's own target and running costs. None of it is irreplaceable the
  // way the journal is — it can all be measured again — but re-aiming a camera
  // and re-deriving an exposure at the roadside is an afternoon nobody wants,
  /* Places the BROWSER has looked up, kept where they outlive the browser.
   *
   * The map page's geocode cache lived in localStorage and nowhere else, so it
   * belonged to whichever browser did the placing. Check the map on the laptop
   * and again on the phone and that is two full runs; clear site data and it is
   * gone. Measured on the owner's own week: 1,325 distinct places at the
   * one-a-second rate limit is about 24 minutes to rebuild. "It can always be
   * looked up again" is true and is not the same as cheap.
   *
   * THE RIG STILL NEVER GEOCODES. This stores an answer the browser already
   * has; nothing here asks anybody anything. That rule is about who talks to
   * the geocoder, and it is unchanged.
   *
   * Kept in its own file and deliberately NOT in the journal. Ingest's
   * idempotence is a syncKey set built over the whole journal, and the journal
   * is the one artefact that cannot be regenerated — a cache that can be
   * regenerated has no business sharing a file with it.
   *
   * The place NAMES are already on any machine running this: they are the
   * `pickup` and `dropoff` on every journal row, and the journal already syncs.
   * What this adds is a latitude and a longitude for a string that is here
   * anyway, which is why it is stored beside the journal on whichever host the
   * driver points the page at — the NUC, if that is where they do map checks.
   */
  // The NucBox's search and router, relayed — see nbxRoute.
  if (req.method === 'GET' && /^\/api\/nbx(\/|$)/.test(p)) {
    return nbxRoute(req, res, p);
  }
  // ...and the street index, on the machine that has it — see streetsRoute.
  if (req.method === 'GET' && /^\/api\/streets(\/|$)/.test(p)) {
    return streetsRoute(req, res, p);
  }
  // ...and the restaurant index, likewise — see foodRoute.
  if ((req.method === 'GET' || req.method === 'HEAD') && p === '/api/food') {
    return foodRoute(req, res);
  }
  // ...and where the car really picked up, for the panel's map — see pickupsRoute.
  if (req.method === 'GET' && p === '/api/pickups') {
    return pickupsRoute(req, res);
  }
  // ...and the restaurants the cards have named, for both maps — see offeredRoute.
  if (req.method === 'GET' && p === '/api/offered') {
    return offeredRoute(req, res);
  }

  if (p === '/api/places') {
    var placesPath = path.join(path.dirname(JOURNAL_PATH), 'places.json');
    var placesReply = function (code, body) {
      sendJson(res, code, body);
    };
    if (req.method === 'GET') {
      return fs.readFile(placesPath, 'utf8', function (readErr, text) {
        // A file that is not there yet is an empty cache, not a fault: the
        // first map check on a fresh box is the ordinary way this starts.
        if (readErr && readErr.code === 'ENOENT') {
          return placesReply(200, { ok: true, places: {}, stored: 0 });
        }
        // ...and a file that IS there and cannot be read is the same lost 24
        // minutes as one that will not parse, so it says so the same way. It
        // answered `stored: null` and nothing else, which no page reads as
        // anything: were places.json's permissions to change on the NUC, or
        // a directory to take its name, the map would simply be slow again
        // for those 24 minutes with no word about why.
        if (readErr) {
          return placesReply(200, { ok: true, places: {}, stored: null,
                                    unreadable: 'places.json could not be read ('
                                                + (readErr.code || readErr.message) + ')' });
        }
        var held;
        try { held = JSON.parse(text); } catch (e) { held = null; }
        if (!held || typeof held !== 'object' || Array.isArray(held)) {
          // Said rather than swallowed. A cache file that will not parse is a
          // silent re-run of all 24 minutes, and the driver would be told
          // nothing about why.
          return placesReply(200, { ok: true, places: {}, stored: 0,
                                    unreadable: 'places.json did not parse' });
        }
        placesReply(200, { ok: true, places: held,
                           stored: Object.keys(held).length });
      });
    }
    // ...and thrown away, which is the one control that can remove a bad
    // answer from this rig at all.
    //
    // Without this, map.html's "Forget lookups" cleared the BROWSER's copy and
    // said "remembered lookups thrown away" — and the next press of Load
    // copied every one of them back off this server, because loadPlaces() GETs
    // the whole set and load() is also what runs when the page opens. The
    // button undid itself, silently, on the first thing anyone presses after
    // it.
    //
    // Whole-file and not per key. Correcting ONE place was proposed twice and
    // refused twice — see AUDITS — and this is not that: it is the wholesale
    // wipe the page already offered and could not deliver.
    //
    // Under the same lock as the save (the server review's second round, Nov
    // 2026). Outside it, a POST already holding the lock had read the file,
    // and the rename that ended it put back every place this had just
    // removed, the new one added: "Forget lookups" pressed while map.html was
    // saving a batch was undone, and said `removed: 3000` over a file that
    // held 3,001 a moment later. Ten runs of the two at once: ten undone.
    if (req.method === 'DELETE') {
      return fileLock('places', function (release) {
      var forgot = function (code, body) { release(); placesReply(code, body); };
      fs.readFile(placesPath, 'utf8', function (readErr, text) {
        var had = 0;
        if (!readErr) {
          try {
            var held = JSON.parse(text);
            if (held && typeof held === 'object' && !Array.isArray(held)) {
              had = Object.keys(held).length;
            }
          } catch (e) { had = 0; }
        }
        fs.unlink(placesPath, function (rmErr) {
          // Already absent is the state this asks for, not a failure to reach
          // it. Anything else is said rather than swallowed: a button that
          // reports success over a file it could not remove is the fault this
          // endpoint exists to end.
          if (rmErr && rmErr.code !== 'ENOENT') {
            console.error('places: ' + rmErr.message);
            return forgot(500, { ok: false, error: rmErr.code });
          }
          forgot(200, { ok: true, removed: had });
        });
      });
      });
    }
    if (req.method === 'POST') {
      return readBody(req, MAX_SYNC_BODY, function (err, text) {
        if (err) return placesReply(400, { ok: false, error: err.message });
        var sent;
        try { sent = JSON.parse(text); } catch (e) { sent = null; }
        if (!sent || typeof sent !== 'object' || Array.isArray(sent)) {
          return placesReply(400, { ok: false, error: 'not a set of places' });
        }
        // MERGED, never written over. Two browsers place different days of the
        // same journal, and a POST that replaced the file would have whichever
        // finished last throw the other's work away — the same fault the map
        // page's own remember() was fixed for.
        // Serialised, because what follows is a read, a merge and a write on a
        // file two browsers reach at once.
        //
        // THE QUEUE IS THE CURE HERE, not the unique temporary below. Measured
        // on the real server, two concurrent POSTs of 600 places and 1 against
        // a seeded 1,325-place file, ten runs: two left the file unparseable
        // and the other eight lost one writer's batch entirely, replying
        // `stored: 1925` over a file holding 1,326. Zero of ten came out right;
        // with the queue, ten of ten do. The unique name cannot be tested at
        // this site at all — the queue means two writes never hold the
        // temporary at once — so it is here as the uniform rule
        // `rpi/test_lint.py` now enforces across all four renames in this
        // repository, and not as a claim about this endpoint. What the queue
        // buys that a name cannot is the lost update: the second read must not
        // happen before the first write lands, and that is the eight.
        fileLock('places', function (release) {
        // Every exit from here goes through `done`, so the queue cannot be left
        // held by a path that forgot. `release` is idempotent — it guards a
        // double shift — but a MISSED release strands every later batch behind
        // a lock nobody holds, and that is the failure this shape removes
        // rather than documents. There are five exits below and all five are a
        // `return done(...)`.
        var done = function (code, body) { release(); placesReply(code, body); };
        fs.readFile(placesPath, 'utf8', function (readErr, before) {
          var held = {};
          if (!readErr) {
            try { held = JSON.parse(before) || {}; } catch (e) { held = {}; }
            if (typeof held !== 'object' || Array.isArray(held)) held = {};
          }
          var added = 0, filled = 0;
          Object.keys(sent).forEach(function (k) {
            var v = sent[k];
            // A coordinate, or null for "asked, nothing there" — which is worth
            // keeping, because it is what stops the next run asking again. What
            // is NOT kept is undefined, "could not ask": storing that would
            // turn one dead spot on I-98 into a permanent answer.
            var ok = v === null
              || (v && typeof v === 'object'
                  && typeof v.lat === 'number' && isFinite(v.lat)
                  && typeof v.lon === 'number' && isFinite(v.lon));
            if (!ok) return;
            // THE FIRST ANSWER STANDS (AUDITS.md, Settled: the geocode cache):
            // a key already held is left as it is. This assigned every key it
            // was sent and wrote whenever one of them was new, and map.html
            // sends its whole local cache on its first write after opening
            // (onServer is {} until loadPlaces answers) — so whichever browser
            // opened the map last replaced the other's answers, and a phone's
            // null for a street the laptop had placed took that pin off every
            // browser until Forget lookups. The one exception: a coordinate
            // may fill a stored null. "Asked, nothing there" is a place not
            // found, not a rival answer, and a coordinate is the more that
            // was learnt; never the other way, a null over a coordinate.
            if (Object.prototype.hasOwnProperty.call(held, k)) {
              if (held[k] !== null || v === null) return;
              filled++;
            } else {
              added++;
            }
            held[k] = v;
          });
          if (!added && !filled) {
            return done(200, { ok: true, added: 0, filled: 0,
                                stored: Object.keys(held).length });
          }
          var body = JSON.stringify(held) + '\n';
          var tmp = partName(placesPath);
          withDirectory(placesPath, function (dirErr) {
            if (dirErr) {
              console.error('places: ' + dirErr.message);
              return done(500, { ok: false, error: dirErr.message });
            }
            fs.writeFile(tmp, body, function (writeErr) {
              if (writeErr) {
                fs.unlink(tmp, function () {});
                console.error('places: ' + writeErr.message);
                return done(500, { ok: false, error: writeErr.message });
              }
              // Renamed rather than written in place, the same way the config
              // backup is: a half-written cache that will not parse costs the
              // whole 24 minutes back.
              fs.rename(tmp, placesPath, function (renameErr) {
                if (renameErr) {
                  fs.unlink(tmp, function () {});
                  console.error('places: ' + renameErr.message);
                  return done(500, { ok: false, error: 'could not save' });
                }
                done(200, { ok: true, added: added, filled: filled,
                             stored: Object.keys(held).length });
              });
            });
          });
        });
        });
      });
    }
  }

  // and it is small enough that there is no reason not to keep a copy.
  //
  // Stored beside the journal rather than over this machine's own config: the
  // host keeping the copy is not a scanner and must not be turned into one by a
  // backup landing on it.
  if (req.method === 'POST' && p === '/api/config/backup') {
    if (SYNC_TOKEN && req.headers['x-sync-token'] !== SYNC_TOKEN) {
      return sendJson(res, 403, { ok: false, error: 'bad token' });
    }
    return readBody(req, MAX_BODY * 16, function (err, text) {
      var reply = function (code, body) {
        sendJson(res, code, body);
      };
      if (err) return reply(400, { ok: false, error: err.message });
      var parsed;
      try { parsed = JSON.parse(text); } catch (e) { parsed = null; }
      // Refused rather than stored if it is not a config: a backup that cannot
      // be restored is worse than none, because it is believed.
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)
          || !parsed.quad) {
        return reply(400, { ok: false, error: 'not a calibration' });
      }
      var dest = path.join(path.dirname(JOURNAL_PATH), 'config-backup.json');
      var body = JSON.stringify(parsed, null, 2) + '\n';
      // Only when it changed. This arrives on every sync tick and a calibration
      // changes a handful of times in a rig's life.
      //
      // The overlap here needs no imagining: sync.py's own stderr tells the
      // operator to run `--all` by hand while the installed ten-minute timer
      // keeps ticking. Two of those at once left `config-backup.json`
      // unparseable at 60,168 bytes — one body's JSON followed by part of the
      // other's — and what is lost is the copy of the calibration on the one
      // machine that is NOT in the car. Re-aiming a camera at the roadside is
      // an afternoon, and the loss is believed until somebody tries to restore.
      //
      // The unique `.part` name below is the whole cure, and deliberately the
      // ONLY one. A queue was written here too and then taken out: unlike the
      // places batch there is nothing to lose to a lost update — the read is
      // only a "has it changed" test, so last-writer-wins is the right answer
      // and a redundant write is the worst a race can cost. With both in place
      // neither could be tested, because each hid the other; the suite passed
      // with the temporary's name reverted. One cure, one check.
      var fin = function (code, b) { reply(code, b); };
      fs.readFile(dest, 'utf8', function (readErr, before) {
        if (!readErr && before === body) return fin(200, { ok: true, changed: false });
        var tmp = partName(dest);
        withDirectory(dest, function (dirErr) {
          if (dirErr) {
            console.error('config backup: ' + dirErr.message);
            return fin(500, { ok: false,
                                error: 'could not create ' + path.dirname(dest)
                                       + ' (' + dirErr.code + ')' });
          }
          fs.writeFile(tmp, body, function (writeErr) {
          if (writeErr) {
            fs.unlink(tmp, function () {});
            console.error('config backup: ' + writeErr.message);
            return fin(500, { ok: false,
                                error: 'could not save (' + writeErr.code + ')' });
          }
          fs.rename(tmp, dest, function (renameErr) {
            if (renameErr) {
              fs.unlink(tmp, function () {});
              console.error('config backup: ' + renameErr.message);
              return fin(500, { ok: false, error: 'could not save' });
            }
            console.log('config backup: updated ' + dest);
            fin(200, { ok: true, changed: true });
          });
          });
        });
      });
    });
  }

  /* The driver's cost per mile — ONE key, and deliberately not "the settings".
   *
   * Every verdict the rig prints is net of it, and it was the one number in
   * them nobody had chosen: `costPerMile` is 0.3 on all 1,166 rows of the real
   * week, the factory seed, because the rig's copy lives in a JSON file edited
   * over SSH and read once at startup. It moves the answer a lot. Re-scored at
   * $0.00 / $0.15 / $0.30 / $0.45 / $0.70 a mile — rate()'s own arithmetic,
   * which reproduces the rig's 106 recorded greens exactly at $0.30 — the same
   * week has 290 / 181 / 106 / 78 / 52 green cards and 146.6 / 88.7 / 46.0 /
   * 31.4 / 21.5 green job-hours: 89 hours or 31 between two defensible
   * figures. The rig cannot work it out (31 of those 1,166 offers are ticked
   * taken, so its miles are offered miles, not driven ones); it has to be told.
   *
   * WHY ONE KEY. The `settings` block is not a list of preferences. It also
   * holds `keepPlaces`, which decides whether addresses are written into the
   * append-only journal at all, and `pad` and `secondsPerItem`, which move
   * `billedMinutes` and so every rate the rig prints and stores. A route
   * scoped to "the block" could switch off place recording, or shift the money
   * on every row that follows, from a screen, with nothing on any page saying
   * so. So a body naming anything but `costPerMile` is refused whole, and the
   * scan loop reads nothing but `costPerMile` out of the file either.
   *
   * WHY IT SAYS WHICH MACHINE. The copy at home runs this same server, with
   * SCANNER=0 and an rpi/config.json of its own. A POST there would write a
   * file no scanner ever reads and answer ok — the driver would believe the
   * rig had it. So `scanner` is in every answer, and a machine with none
   * refuses the write rather than performing it.
   *
   * Through the handoff directory rather than into rpi/config.json. The scan
   * loop writes that file from its own memory, whole — save_config, at four
   * call sites before this one — so a value this process wrote there could be
   * written back
   * over by the scanner's next save before it had read it — an ok answered for
   * a change that silently un-happens. The scanner takes the request, applies
   * it in the loop, saves it itself, and says what it is now using; GET answers
   * from that, not from a file.
   *
   * Nothing is restarted for it: a restart is an aim-and-calibrate cycle mid-
   * shift. The panel's existing "after $0.30/mi costs" on every reading is how
   * the driver sees it take effect.
   */
  if (p === '/api/settings'
      && (req.method === 'GET' || req.method === 'POST')) {
    var settingsReply = function (code, body) {
      sendJson(res, code, body);
    };
    // A request written and not yet taken, so a panel opened in between can
    // say the change is on its way rather than that it did not happen.
    var pendingCost = function (then) {
      fs.readFile(SETTINGS_PATH, 'utf8', function (err, text) {
        var sent = null;
        if (!err) {
          try { sent = JSON.parse(text).costPerMile; } catch (e) { sent = null; }
        }
        then(typeof sent === 'number' ? sent : null);
      });
    };
    if (req.method === 'GET') {
      if (!scannerEnabled()) {
        return settingsReply(200, { ok: true, scanner: false, costPerMile: null,
                                    pending: null });
      }
      return pendingCost(function (pending) {
        settingsReply(200, { ok: true, scanner: true, running: !!scanner.proc,
                             // null until the scan loop has said: aiming and
                             // calibrating come first, and a figure read off a
                             // file here would be a guess about the process.
                             costPerMile: scanner.costPerMile,
                             pending: pending });
      });
    }
    return readJsonBody(req, function (err, body) {
      if (err || !body || Array.isArray(body)) {
        return settingsReply(400, { ok: false, error: 'not a JSON object' });
      }
      var others = Object.keys(body).filter(function (k) { return k !== 'costPerMile'; });
      if (others.length) {
        return settingsReply(400, {
          ok: false,
          error: 'only costPerMile can be set here; refused: ' + others.join(', ') });
      }
      var cost = body.costPerMile;
      // A number, not something that reads as one. The config file is lenient
      // because a person hand-edits it (see OP.setting); a screen sends JSON,
      // and "0.45" arriving as a string is a client that is not this one.
      //
      // And no more than the keypad's own box allows (ui.js bindSetting clamps
      // setCost to 0..10). Without it the two doors answered the same question
      // two ways: the keypad would never send 45, but a slip on any other
      // client would have the rig price every mile at $45, and every reading
      // after it would print a confident PASS under "after $45.00/mi costs".
      if (typeof cost !== 'number' || !isFinite(cost) || cost < 0 || cost > 10) {
        return settingsReply(400, { ok: false,
                                    error: 'costPerMile must be a number from 0 to 10' });
      }
      if (!scannerEnabled()) {
        return settingsReply(409, {
          ok: false, scanner: false,
          error: 'no scanner runs on this machine, so nothing here would use '
                 + 'it — set it on the rig' });
      }
      // A name per request, for the reason /api/crop gives: two presses landing
      // together would interleave into one shared `.part` and the rename would
      // publish the mixture. No queue as well — there is nothing to merge, the
      // last figure typed is the right one, and a second cure would hide
      // whether the first one works (see /api/config/backup).
      var tmp = partName(SETTINGS_PATH);
      fs.writeFile(tmp, JSON.stringify({ costPerMile: cost }), function (writeErr) {
        var failed = function (e) {
          fs.unlink(tmp, function () {});
          console.error('settings: ' + e.message);
          settingsReply(500, { ok: false, scanner: true, error: 'could not save' });
        };
        if (writeErr) return failed(writeErr);
        fs.rename(tmp, SETTINGS_PATH, function (renameErr) {
          if (renameErr) return failed(renameErr);
          settingsReply(200, { ok: true, scanner: true, running: !!scanner.proc,
                               costPerMile: scanner.costPerMile, pending: cost });
        });
      });
    });
  }

  // The box to read, drawn by hand on the live view.
  //
  // The scanner finds the phone by looking for it, which is right almost always
  // and useless in the cases where it is wrong: a windscreen reflection, a
  // second lit screen, a phone with nothing darker around it to be told apart
  // from. There is no aiming your way out of those — the rig reads a strip of
  // the car forever — and the only fix used to be ssh and eight pixel
  // coordinates guessed off a photograph. So the person looking at the picture
  // can draw the answer instead.
  //
  // Fractions of the frame, never pixels: what they drew on is a 480px JPEG of
  // a 2328px sensor frame, and corners measured against one size and read
  // against another are refused on every check forever, silently.
  if (req.method === 'POST' && p === '/api/crop') {
    return readJsonBody(req, function (err, body) {
      var bad = function (why) {
        sendJson(res, 400, { ok: false, error: why });
      };
      if (err || !body) return bad('bad body');
      var quad = cropQuad(body);
      if (typeof quad === 'string') return bad(quad);
      var card = cropCard(body);
      if (typeof card === 'string') return bad(card);
      // Written to a temporary name and renamed, because the scanner may be
      // reading this exact path at this exact moment and half a JSON object
      // parses as nothing at all.
      //
      // A name of its own per request, because one shared `.part` defeats the
      // very thing the rename is for: two drags landing together — a double tap
      // on a laggy link is all it takes — have both writes interleaving into one
      // file, and the rename then publishes whichever mixture won. Unique names
      // make each rename genuinely atomic with respect to the other.
      var tmp = partName(CROP_PATH);
      var failed = function (err) {
        fs.unlink(tmp, function () {});     // never leave a .part behind
        sendJson(res, 500, { ok: false, error: 'could not save the box' });
        console.error('crop box: ' + err.message);
      };
      fs.writeFile(tmp, JSON.stringify({ quad: quad, card: card }), function (writeErr) {
        if (writeErr) return failed(writeErr);
        fs.rename(tmp, CROP_PATH, function (renameErr) {
          if (renameErr) return failed(renameErr);
          sendJson(res, 200, { ok: true, quad: quad, card: card });
        });
      });
    });
  }

  // Map view's latest settled walk, from live.html, for a 📷 Snap's
  // mapwalk.json (EXPERIMENTAL; see keepMapWalk). Memory only, newest only,
  // no file written; at most MAPWALK_MAX bytes.
  if (req.method === 'POST' && p === '/api/mapwalk') {
    return readBody(req, MAPWALK_MAX, function (err, text) {
      if (err) return sendJson(res, err.message === 'too big' ? 413 : 400,
                               { ok: false, error: err.message });
      var why = keepMapWalk(text, Date.now());
      if (why) return sendJson(res, 400, { ok: false, error: why });
      sendJson(res, 200, { ok: true });
    });
  }

  // 📷 Snap — see takeSnap. POST because it writes, and because a GET would be
  // taken by anything that prefetches links. Answers once every part has
  // either landed or given its reason, so the reply is the whole account of
  // the press rather than a promise about it.
  if (req.method === 'POST' && p === '/api/snap') {
    return takeSnap(function (err, record) {
      if (err) {
        var why = err.code === 'NOTHING'
          ? 'nothing could be kept: ' + err.message
          : 'could not make a folder for it in ' + SNAPS_DIR + ': ' + (err.code || err.message);
        console.error('snap: ' + why);
        return sendJson(res, 500, { ok: false, error: why });
      }
      sendJson(res, 200, Object.assign({ ok: true }, record));
    });
  }

  // ...and a note on one, from snaps.html: {snap: <folder>, note: <text>}.
  // See keepSnapNote.
  if (req.method === 'POST' && p === '/api/snap/note') {
    return readJsonBody(req, function (err, body) {
      var answer = function (status, reply) {
        sendJson(res, status, reply);
      };
      if (err || !body) return answer(400, { ok: false, error: 'bad body' });
      keepSnapNote(body, answer);
    });
  }

  // The owner's special days (round B; specialDaysList says what and why).
  // GET lists them; POST takes ONE of { add: 'YYYY-MM-DD' } or { remove: ... }
  // and nothing else — the /api/settings pattern: a body naming any other
  // key is refused whole, a date that is not a real one from 2020 to 2099 is
  // refused, and the file is written to a part name and renamed. Here, among
  // the doors that take a POST, ahead of the GET-only gate below. Lite shuts
  // this door in lite/lite.js before it is reached.
  if (p === '/api/specialdays' && (req.method === 'GET' || req.method === 'POST')) {
    var spReply = function (code, body) {
      sendJson(res, code, body, { 'Cache-Control': 'no-store' });
    };
    if (req.method === 'GET') return spReply(200, { ok: true, days: specialDaysList() });
    return readJsonBody(req, function (err, body) {
      if (err || !body || typeof body !== 'object' || Array.isArray(body)) {
        return spReply(400, { ok: false, error: 'not a JSON object' });
      }
      var keys = Object.keys(body);
      var others = keys.filter(function (k) { return k !== 'add' && k !== 'remove'; });
      if (others.length) return spReply(400, { ok: false, error: 'only add or remove; refused: ' + others.join(', ') });
      if (keys.length !== 1) return spReply(400, { ok: false, error: 'one of add or remove, with one date' });
      var day = specialDate(body[keys[0]]);
      if (!day) return spReply(400, { ok: false, error: 'a date as YYYY-MM-DD, a real one from 2020 to 2099' });
      // From the list to the rename, one at a time (the server review's second
      // round, Nov 2026). Each POST took the list as it stood, added its day
      // and wrote the lot; two adds at once both started from the list before
      // either was saved, and whichever renamed last threw the other's day
      // away while both answered `ok: true`. Every exit below is a `done`.
      return fileLock('specialdays', function (release) {
      var done = function (code, b) { release(); spReply(code, b); };
      var list = specialDaysList().filter(function (d) { return d !== day; });
      if (keys[0] === 'add') {
        if (list.length >= SPECIAL_MAX) return done(400, { ok: false, error: 'at most ' + SPECIAL_MAX + ' days' });
        list.push(day);
      }
      list.sort();
      var tmp = partName(SPECIAL_PATH);
      withDirectory(SPECIAL_PATH, function (dirErr) {
        if (dirErr) return done(500, { ok: false, error: 'could not save' });
        fs.writeFile(tmp, JSON.stringify({ v: 1, days: list }), function (writeErr) {
          var failed = function (e) {
            fs.unlink(tmp, function () {});
            console.error('special days: ' + e.message);
            done(500, { ok: false, error: 'could not save' });
          };
          if (writeErr) return failed(writeErr);
          fs.rename(tmp, SPECIAL_PATH, function (renameErr) {
            if (renameErr) return failed(renameErr);
            specialCache = list;
            done(200, { ok: true, days: list.slice() });
          });
        });
      });
      });
    });
  }

  // Earnings screenshots, every method: see earningsRoute (the owner, 7 Nov:
  // "compare what uber actually paid compared to the expected pay").
  if (/^\/api\/earnings(\/|$)/.test(p)) return earningsRoute(req, res, p);
  // Uber's acceptance rate and the line that keeps the goal, for the offers
  // page's Gold card: see goldRoute (the owner, 15 Nov 2026).
  if (/^\/api\/gold(\/|$)/.test(p)) return goldRoute(req, res, p);

  if (req.method !== 'GET' && req.method !== 'HEAD') {
    return send(res, 405, 'method not allowed', { 'Content-Type': 'text/plain' });
  }

  var pathname;
  var wantView = '';
  try {
    var parsed = url.parse(req.url, true);
    // The one rule lite/lite.js shuts its doors by (Lite.decodedPath).
    pathname = Lite.decodedPath(req.url);
    // Node hands back an array for a repeated key. Only the frame endpoints
    // look at this, and only ever for one of two known words, so anything
    // else — an array, a number, a novel — falls through to the scene.
    wantView = typeof parsed.query.view === 'string' ? parsed.query.view : '';
  } catch (e) {
    return send(res, 400, 'bad request', { 'Content-Type': 'text/plain' });
  }

  // A percent-encoded NUL survives decodeURIComponent as a real \0, and every
  // check below it is string work that lets it through: path.resolve keeps it,
  // ROOT-containment still matches, and PRIVATE wants `rpi` followed by `/` or
  // end-of-string, which \0 is neither — so /rpi%00/config.json walked straight
  // past the guard on the private directory. It then reached fs.realpath, which
  // validates its argument synchronously and throws, and `GET /%00` killed the
  // server outright. No file has a NUL in its name, so there is nothing here to
  // serve and nothing to be lost by refusing early.
  if (pathname.indexOf('\0') !== -1) {
    return send(res, 400, 'bad request', { 'Content-Type': 'text/plain' });
  }

  if (pathname === '/api/status') {
    return sendJson(res, 200, statusNow());
  }

  // The snaps, for snaps.html and for anybody fetching them off the rig.
  if (pathname === '/api/snaps') {
    var shelf = describeSnaps();
    return sendJson(res, 200, {
      ok: true,
      // Where they are on the rig, so they can be copied off it some other way.
      where: SNAPS_DIR,
      keep: SNAPS_KEEP,
      // Which files are pictures, in the order snaps.html lays them out; what
      // each file is, which it gives each picture as its alt text; and how
      // long a note may be, which its note box is held to. A bundle says the
      // same.
      pictures: SNAP_PICTURES,
      about: SNAP_ABOUT,
      noteMax: SNAP_NOTE_MAX,
      unreadable: shelf.unreadable,
      snaps: shelf.snaps
    });
  }

  // One or several snaps as one .html: /api/snaps/bundle?snap=<folder>&snap=…
  // Under /api/snaps/ with the rest, and before the route below that answers
  // everything else there; `bundle` is no name a press makes. See
  // sendSnapBundle.
  if (pathname === '/api/snaps/bundle') {
    var bundle = snapBundle(parsed.query.snap);
    if (bundle.error) {
      return send(res, bundle.status, bundle.error + '\n', { 'Content-Type': 'text/plain; charset=utf-8' });
    }
    return sendSnapBundle(res, bundle.names);
  }

  /* ...and one file out of one of them: a folder the list names, and a file
   * the list says that folder holds — snapNames (by way of isSnap) and
   * snapFiles, the list's own two questions, so nothing is served that the
   * list does not show.
   *
   * Nothing typed into the URL becomes a path until both have said yes, so
   * `..`, an encoded `..`, an absolute path and a name with a slash in it are
   * never looked up at all — and everything under /api/snaps/ is answered
   * here, so none of them falls through to the static handler to be judged by
   * a different rule. Neither answer follows a link, so a name that is right
   * and a link that points at rpi/config.json is not a snap file. That is
   * also why there is no realpath recheck here any more: a folder and a file
   * that are both real, inside snaps/, cannot resolve anywhere else, and the
   * recheck it would have been could not fail. */
  if (pathname.indexOf('/api/snaps/') === 0) {
    var snapAsk = /^\/api\/snaps\/([^/]+)\/([^/]+)$/.exec(pathname);
    var snapHeld = snapAsk && isSnap(snapAsk[1])
      && snapFiles(snapAsk[1]).some(function (f) { return f.file === snapAsk[2]; });
    if (!snapHeld) return send(res, 404, 'not found', { 'Content-Type': 'text/plain' });
    return serveFile(req, res, path.join(SNAPS_DIR, snapAsk[1], snapAsk[2]),
                     SNAP_TYPES[path.extname(snapAsk[2]).toLowerCase()]);
  }

  // The scanner writes this every couple of seconds while it runs. Serving it
  // from here means the live view needs no second server and no camera of its
  // own — the one process holding the camera is the one producing the picture.
  /* The live view as a stream rather than a thousand little requests.
   *
   * The polling loop this replaces asks for a whole new frame over HTTP, waits
   * for it, then waits a floor of 60ms and asks again — about 17 a second at
   * best, and every one of those is a request, a file read, a response and an
   * image decode whether or not the picture has changed since the last one.
   * The driver watches this screen to decide whether to press Accept, so the
   * lag between the phone changing and the panel showing it is the whole
   * quality of the thing.
   *
   * Here the server holds the connection open and writes a part whenever the
   * frame on disk is actually new. No request per frame, no cache-busting
   * query, no floor — the rate becomes whatever the scanner is writing, which
   * is the honest ceiling. Unchanged frames cost one stat() and nothing else.
   */
  if (pathname === '/api/frame.mjpeg') {
    if (mjpegClients >= MAX_MJPEG) {
      return send(res, 503, 'too many viewers', { 'Content-Type': 'text/plain' });
    }
    mjpegClients++;
    touchWatchFile(wantView);
    res.writeHead(200, {
      'Content-Type': 'multipart/x-mixed-replace; boundary=' + MJPEG_BOUNDARY,
      'Cache-Control': 'no-store, no-cache, must-revalidate',
      'Pragma': 'no-cache',
      'Connection': 'close'
    });
    // Send the head now rather than letting it wait behind the first frame.
    // Before the scanner has written anything there is no first frame, so the
    // viewer sat looking at a connection it could not distinguish from a
    // stalled one — and the page's fallback waits on exactly that signal.
    if (res.flushHeaders) res.flushHeaders();

    var lastSent = -1;
    var closed = false;
    var timer = null;

    var stop = function () {
      if (closed) return;
      closed = true;
      mjpegClients--;
      clearTimeout(timer);
      try { res.end(); } catch (e) { /* already gone */ }
    };
    res.on('close', stop);
    res.on('error', stop);

    var tick = function () {
      if (closed) return;
      var file = framePath();
      fs.stat(file, function (statErr, st) {
        if (closed) return;
        if (statErr || st.mtimeMs === lastSent) {
          timer = setTimeout(tick, MJPEG_POLL);
          return;
        }
        fs.readFile(file, function (readErr, data) {
          if (closed) return;
          if (readErr || !data.length) {
            timer = setTimeout(tick, MJPEG_POLL);
            return;
          }
          lastSent = st.mtimeMs;
          // Someone is watching, so the scanner should keep composing at its
          // fast rate. Cheap and throttled inside touchWatchFile.
          touchWatchFile(wantView);
          var head = '--' + MJPEG_BOUNDARY + '\r\n'
                   + 'Content-Type: image/jpeg\r\n'
                   + 'Content-Length: ' + data.length + '\r\n\r\n';
          // Respect back-pressure: if the socket is full, wait for it to drain
          // rather than queueing frames the viewer will never catch up with.
          var more = res.write(head + '');
          res.write(data);
          more = res.write('\r\n') && more;
          if (more) timer = setTimeout(tick, MJPEG_POLL);
          else res.once('drain', function () { if (!closed) tick(); });
        });
      });
    };
    return tick();
  }

  if (pathname === '/api/frame.jpg') {
    // Tell the scanner someone is looking, so it refreshes the view quickly
    // instead of on its idle tick. Throttled: this fires twice a second.
    touchWatchFile(wantView);
    return fs.readFile(framePath(), function (err, data) {
      if (err) {
        return send(res, 404, 'no frame yet', { 'Content-Type': 'text/plain' });
      }
      send(res, 200, data, {
        'Content-Type': 'image/jpeg',
        'Content-Length': data.length,
        'Cache-Control': 'no-store'
      });
    });
  }

  if (pathname === '/api/events') {
    res.writeHead(200, {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      'Connection': 'keep-alive'
    });
    res.write('retry: 2000\n\n');
    // The last reading, so a tab that has just connected is not blank until the
    // next one. Marked as the replay it is, and carrying its own age: the page
    // stamps every message bearing `ready` as freshly read, so without this a
    // dropped socket coming back re-aged a dead rig's verdict to zero — once
    // per reconnect, for as long as the tab stayed open.
    if (scanner.last) {
      // A copy, and `withStack` writes onto the copy. Stacking the stored
      // reading itself would leave a figure on it that goes stale the moment
      // the order is put down, and every later replay would carry it.
      res.write('data: ' + JSON.stringify(withStack(Object.assign({}, scanner.last, {
        replay: true,
        ageMs: (typeof scanner.last.at === 'number')
          ? Math.max(0, Date.now() - scanner.last.at) : null
      }), Date.now())) + '\n\n');
    }
    listeners.push(res);
    req.on('close', function () {
      listeners = listeners.filter(function (r) { return r !== res; });
    });
    return;
  }

  // The journal, its CSV, the Trends tab, today's line and the shift: see
  // journalRoute. Off the decoded path, after the gate, as they always were.
  if (pathname === '/api/journal' || pathname === '/api/journal.csv' || pathname === '/api/trends'
      || pathname === '/api/today' || pathname === '/api/shift') {
    return journalRoute(req, res, pathname);
  }

  // The places report (tools/places_report.js), the owner's of 25 Oct: "make
  // the report accessible from the uber scan website". Written OUTSIDE the
  // repo on purpose — it names real places — so it is served from its own
  // folder, PLACES_DIR, and nothing else: confined to it as ROOT's files are
  // (resolved, then the real path checked), the report's own kinds of file
  // only, read-only. A server with no report (the rig, as a rule) answers 404.
  if (pathname === '/places') {
    res.writeHead(302, { Location: '/places/' });
    return res.end();
  }
  if (pathname.indexOf('/places/') === 0) return servePlaces(req, res, pathname);
  // Where the offers page's "Strategy & places report" link goes: see placesLink.
  if (pathname === '/api/placeslink') return placesLink(res);

  if (pathname.endsWith('/')) pathname += 'index.html';

  // Resolve first, then confirm the result is still inside ROOT, so "..", an
  // encoded traversal and an absolute path all fail the same way.
  var file = path.resolve(ROOT, '.' + pathname);
  if ((file !== ROOT && !file.startsWith(ROOT + path.sep)) || isPrivate(pathname)) {
    return send(res, 403, 'forbidden', { 'Content-Type': 'text/plain' });
  }
  // Not 403: whether a file of that kind exists here is not this server's
  // business to confirm, and a directory request has already been turned into
  // index.html by the time it reaches here.
  if (!isServable(pathname)) {
    return send(res, 404, 'not found', { 'Content-Type': 'text/plain' });
  }

  // ...and again after following links. Resolving the *path* proves nothing
  // about where a symlink inside ROOT actually points, and a lexical check
  // alone would happily serve whatever it aims at.
  fs.realpath(file, function (linkErr, real) {
    if (linkErr) return send(res, 404, 'not found', { 'Content-Type': 'text/plain' });
    if (real !== ROOT && !real.startsWith(ROOT + path.sep)) {
      return send(res, 403, 'forbidden', { 'Content-Type': 'text/plain' });
    }
    serveFile(req, res, real);
  });
}

/* The places report's folder, and the kinds of file the report writes: its
 * page and its tables. PLACES_REPORT_DIR moves it; places_report.js's
 * `--out` is the other half of the same setting. */
var PLACES_DIR = path.resolve(process.env.PLACES_REPORT_DIR
                              || path.join(os.homedir(), 'places-report'));
var PLACES_TYPES = { '.html': TYPES['.html'], '.csv': 'text/csv; charset=utf-8' };

function servePlaces(req, res, pathname) {
  var rest = pathname.slice('/places'.length);
  if (rest.endsWith('/')) rest += 'index.html';
  var type = PLACES_TYPES[path.extname(rest).toLowerCase()];
  var file = path.resolve(PLACES_DIR, '.' + rest);
  if (file === PLACES_DIR || !file.startsWith(PLACES_DIR + path.sep)) {
    return send(res, 403, 'forbidden', { 'Content-Type': 'text/plain' });
  }
  if (!type) return send(res, 404, 'not found', { 'Content-Type': 'text/plain' });
  fs.realpath(PLACES_DIR, function (dirErr, realDir) {
    if (dirErr) return send(res, 404, 'not found', { 'Content-Type': 'text/plain' });
    fs.realpath(file, function (linkErr, real) {
      if (linkErr) return send(res, 404, 'not found', { 'Content-Type': 'text/plain' });
      if (!real.startsWith(realDir + path.sep)) {
        return send(res, 403, 'forbidden', { 'Content-Type': 'text/plain' });
      }
      serveFile(req, res, real, type);
    });
  });
}

/* Where the offers page's "Strategy & places report" link goes (the owner,
 * 7 Nov 2026: "How can I get to the strategy tab from the offers page?" ...
 * "Yes add that"). The report is built on the NucBox (tools/places_nightly.sh)
 * and served there at /places/; the rig keeps none, so until now its offers
 * page hid the link and the driver had no way across from the panel's Offers
 * button. Three answers, in this order:
 *
 *   'here'     this server has a report in PLACES_DIR: the page's own
 *              places/ (the NucBox, and any machine the report was copied to).
 *   'setting'  NUCBOX_SITE, the NucBox's own server as a browser reaches it,
 *              e.g. http://<the NucBox's address>:8082 — for a rig whose sync
 *              goes somewhere other than the server that serves the report,
 *              or that has never synced.
 *   'sync'     the address rpi/sync.py last reached, from the `.synced` stamp
 *              it leaves beside the journal (its `to`: tools/install-sync.sh's
 *              SYNC_TO). The machine that keeps the copy is the machine that
 *              builds and serves the report — places_nightly.sh reads its
 *              journal from that same server — so the rig already knows the
 *              address and nobody has to type it twice. The stamp is written
 *              only by a sync that got through, so an address that never
 *              answered is never offered.
 *
 * None of them: `href` null, and the page keeps the link hidden, as before.
 *
 * WHAT LEAVES. A URL's scheme, host, port and path, and nothing else: a
 * user:password in the address, a query or a fragment is dropped, and
 * SYNC_TOKEN is never read here (it lives in the sync unit, not in this
 * server's environment, and it is not in the stamp). The address itself is
 * no secret from this page's readers: anyone who can open the offers page
 * already reads every offer the rig holds, which is more than where its copy
 * goes. Read-only, asks nothing of the NucBox, and changes nothing anywhere: a link
 * is a link. Kept to this one function so it touches no other route. */
function placesLink(res) {
  function answer(href, from) {
    sendJson(res, 200, { ok: true, href: href, from: from }, { 'Cache-Control': 'no-store' });
  }
  // The report's own page on another machine: its base made safe, then
  // /places/ and the tab the link is for. null for anything that is not an
  // http(s) URL, so a typo is no link rather than a broken one.
  function site(v) {
    var u;
    try { u = new URL(String(v || '').trim()); } catch (e) { return null; }
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return null;
    return u.origin + u.pathname.replace(/\/+$/, '') + '/places/#strategy';
  }
  fs.stat(path.join(PLACES_DIR, 'index.html'), function (err, st) {
    if (!err && st.isFile()) return answer('places/#strategy', 'here');
    var set = site(process.env.NUCBOX_SITE);
    if (set) return answer(set, 'setting');
    fs.readFile(JOURNAL_PATH + '.synced', 'utf8', function (e2, text) {
      var row = null;
      try { row = e2 ? null : JSON.parse(text); } catch (e3) { row = null; }
      var synced = row && typeof row === 'object' ? site(row.to) : null;
      answer(synced, synced ? 'sync' : null);
    });
  });
}

/* ---------- earnings screenshots: what the app actually paid ----------
 *
 * The owner, 7 Nov 2026: "For future work it would be a good idea to compare
 * what uber actually paid compared to the expected pay of the order, here is
 * a screen shot of the daily summary page." ... "That is a good idea to upload
 * screenshots as it takes time for it to settle. Can it automatically figure
 * out which order it belongs to in the journal?"
 *
 * The offers page's "Add earnings screenshots" posts each picture here
 * (POST /api/earnings/shot, the image itself as the body). It is kept in
 * EARNINGS_DIR, read with the `tesseract` command, parsed by earnings.js
 * (Uber's Earnings Activity; DoorDash's has a place there and no reader yet),
 * and each trip on it is matched to an order on file and written to the
 * journal as a `kind: 'earning'` row (earningRow) — so it keeps and syncs with
 * the journal, and the NucBox's copy is the long-term one, as for every row.
 *
 * EVERYTHING IN THIS SECTION, AND ONE LINE IN route(). Another hand is working
 * on the pin logging further up, and nothing here reads or changes the hold,
 * the scanner, the pins or any other endpoint: the journal is read through
 * readJournal and appended through appendLines like every writer, and the
 * order records and runs are read through orderRecords and takenRuns as they
 * stand.
 *
 * WHAT STAYS ON THIS MACHINE. The screenshots are a picture of the driver's
 * pay and the streets they drove to. They are kept in `earnings/` beside the
 * journal — rpi/ by default, which the static handler refuses by name — and
 * named `<id>.shot` and `<id>.ocr`: extensions TYPES does not have, so
 * isServable answers 404 for them wherever JOURNAL moves the folder, even
 * inside ROOT (the allowlist that closed the journal-backup leak; AUDITS.md).
 * No route here serves a file: GET /api/earnings answers with the parsed rows
 * the offers page shows, never a picture, and nothing takes a path from the
 * request — a shot is named by an id this server made, checked against
 * EARNINGS_ID. Mode 0600 in a 0700 folder. "Delete the screenshots" removes
 * the pictures and keeps what was read off them (the rows, and the `.ocr`).
 *
 * THE SAME GUARDS AS THE OTHER WRITE ENDPOINTS: POST only; a body capped and
 * refused past it (EARNINGS_SHOT_MAX, and a Content-Length past it before a
 * byte is read); nothing free-text from the request is stored — the rows are
 * what tesseract read off a picture, as a card's rows are what it read off a
 * phone; and a fixed set of fields on each JSON request. Two more, because a
 * picture is bigger than a mark: the image must say it is one on its first
 * bytes (PNG, JPEG or WebP — not only on its Content-Type), and at most
 * EARNINGS_SHOTS_MAX are kept at once. A cross-site page cannot send one
 * either: an image/* body is not a type a browser sends across origins without
 * asking first, and this server answers no such asking; the JSON requests
 * below insist on application/json for the same reason.
 *
 * DESCRIPTIVE. A row of what was paid; nothing the rig decides reads it. */
var Earnings = require('./earnings.js');
var earningsCrypto = require('crypto');
var EARNINGS_DIR = path.join(path.dirname(JOURNAL_PATH), 'earnings');
// A phone screenshot is 0.3-2MB as PNG; twelve is room for a tall one from a
// phone with a big screen, and short of what a day of them should cost.
var EARNINGS_SHOT_MAX = envNumber('EARNINGS_SHOT_MAX', 12 * 1024 * 1024);
// A day is three to six screenshots; sixty is a fortnight of not deleting
// them, and the page offers to as soon as they are read.
var EARNINGS_SHOTS_MAX = envNumber('EARNINGS_SHOTS_MAX', 60);
// One read of a 756x2000 screenshot took 0.5 s on the development box; a Pi
// or a NucBox under load, several. Past this it is stopped and said.
var EARNINGS_OCR_MS = envNumber('EARNINGS_OCR_MS', 90000);
var EARNINGS_TEXT_MAX = 65536;         // what is kept of tesseract's text per shot
var EARNINGS_ROW_V = 1;
var EARNINGS_SHOTS_PER_ROW = 8;        // shot ids an entry's row names
var EARNINGS_DAYS_DEFAULT = 30;        // what GET /api/earnings answers with, unasked
var EARNINGS_REMATCH_DAYS = 60;        // how far back "Read again" matches again
var EARNINGS_ID = /^\d{8}-\d{6}-[0-9a-f]{6}$/;
var EARNINGS_BATCH = /^[A-Za-z0-9_-]{1,32}$/;
var EARNINGS_DAY = /^\d{4}-\d\d-\d\d$/;      // a day named by the page: ?day=, a picked day
var EARNINGS_DAYS_LISTED = 120;       // days with earnings GET /api/earnings lists
var EARNINGS_INSTALL = 'sudo apt install tesseract-ocr';
var EARNINGS_JSON = { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' };

// Which tesseract: TESSERACT names one (a path, or a name looked for on PATH;
// the suites point it at nothing to see the page say how to install it), else
// `tesseract` on PATH. Asked every time, not once at boot: the point of saying
// "sudo apt install tesseract-ocr" on the page is that it works as soon as the
// owner has, with no restart.
function earningsTesseract() {
  var want = process.env.TESSERACT || 'tesseract';
  if (want.indexOf('/') === -1) return onPath(want);
  try {
    fs.accessSync(want, fs.constants.X_OK);
    return fs.statSync(want).isFile() ? want : null;
  } catch (e) {
    return null;
  }
}

// What kind of picture the first bytes say it is, or null.
function earningsImageKind(buf) {
  if (!buf || buf.length < 12) return null;
  if (buf[0] === 0x89 && buf.toString('latin1', 1, 4) === 'PNG') return 'png';
  if (buf[0] === 0xff && buf[1] === 0xd8 && buf[2] === 0xff) return 'jpeg';
  if (buf.toString('latin1', 0, 4) === 'RIFF' && buf.toString('latin1', 8, 12) === 'WEBP') return 'webp';
  return null;
}

// The body as bytes. readBody reads text, and a picture is not text; capped
// the same way, drained rather than destroyed (readBody says why).
function earningsBody(req, cap, done) {
  var chunks = [], size = 0, over = false;
  req.on('data', function (c) {
    if (over) return;
    size += c.length;
    if (size > cap) { over = true; chunks = []; done(new Error('too big')); return; }
    chunks.push(c);
  });
  req.on('error', function () { if (!over) { over = true; done(new Error('aborted')); } });
  req.on('end', function () { if (!over) { over = true; done(null, Buffer.concat(chunks)); } });
}

function earningsId(now) {
  var d = new Date(now);
  var p = function (n) { return (n < 10 ? '0' : '') + n; };
  return d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + '-' + p(d.getHours())
    + p(d.getMinutes()) + p(d.getSeconds()) + '-' + earningsCrypto.randomBytes(3).toString('hex');
}

function earningsPath(id, ext) { return path.join(EARNINGS_DIR, id + ext); }

// The shots kept, and which have been read: {id: {shot, ocr, bytes}}.
function earningsShots(done) {
  fs.readdir(EARNINGS_DIR, function (err, names) {
    var out = {};
    if (err) return done(out);
    names.forEach(function (n) {
      var m = /^(.+)\.(shot|ocr)$/.exec(n);
      if (!m || !EARNINGS_ID.test(m[1])) return;
      var o = out[m[1]] || (out[m[1]] = { shot: false, ocr: false, bytes: 0 });
      o[m[2]] = true;
      if (m[2] === 'shot') {
        try { o.bytes = fs.statSync(path.join(EARNINGS_DIR, n)).size; } catch (e) { /* gone */ }
      }
    });
    done(out);
  });
}

// Published through a temporary with this process's own name (partName), as
// every file this server writes beside the journal is.
function earningsWrite(file, data, done) {
  fs.mkdir(EARNINGS_DIR, { recursive: true, mode: 0o700 }, function (dirErr) {
    if (dirErr && dirErr.code !== 'EEXIST') return done(dirErr);
    var tmp = partName(file);
    fs.writeFile(tmp, data, { mode: 0o600 }, function (err) {
      if (err) { fs.unlink(tmp, function () {}); return done(err); }
      fs.rename(tmp, file, function (renameErr) {
        if (renameErr) fs.unlink(tmp, function () {});
        done(renameErr || null);
      });
    });
  });
}

/* tesseract over one shot: `done(err, text)`. `--psm 4` (a single column of
 * text of variable sizes) keeps each trip's right-hand time on its own line's
 * row, where the default page segmentation can file it as a column of its
 * own; one OpenMP thread, as tools/test.sh and scan_pi set, so a read on the
 * rig cannot take the scanner's cores. */
// `psm`, where given, is another page segmentation mode (the Gold card's
// reader asks '6' again when '4' left a figure of its box out: goldShot).
function earningsOcr(file, done, psm) {
  var bin = earningsTesseract();
  if (!bin) { var e = new Error('tesseract is not installed'); e.code = 'NOTESS'; return done(e); }
  var out = [], size = 0, finished = false;
  var child;
  try {
    child = spawn(bin, [file, 'stdout', '--psm', psm === '6' ? '6' : '4', '-l', 'eng'],
                  { env: Object.assign({}, process.env, { OMP_THREAD_LIMIT: '1' }),
                    stdio: ['ignore', 'pipe', 'ignore'] });
  } catch (spawnErr) {
    return done(spawnErr);
  }
  var timer = setTimeout(function () {
    if (finished) return;
    finished = true;
    try { child.kill('SIGKILL'); } catch (e2) { /* gone */ }
    done(new Error('tesseract took longer than ' + Math.round(EARNINGS_OCR_MS / 1000) + ' s'));
  }, EARNINGS_OCR_MS);
  child.stdout.on('data', function (c) {
    if (size < EARNINGS_TEXT_MAX) { out.push(c); size += c.length; }
  });
  child.on('error', function (err) {
    if (finished) return;
    finished = true;
    clearTimeout(timer);
    done(err);
  });
  child.on('close', function (code) {
    if (finished) return;
    finished = true;
    clearTimeout(timer);
    if (code !== 0) return done(new Error('tesseract exited ' + code));
    done(null, Buffer.concat(out).toString('utf8').slice(0, EARNINGS_TEXT_MAX));
  });
}

/* A day the screenshots of one upload agree on. The page names its upload
 * (`batch`): the first screenshot of a day shows its heading, and the ones
 * scrolled below it do not, so a shot that says no day takes its batch's.
 * Memory only, and forgotten after EARNINGS_BATCH_MS: a batch is one go at
 * the file picker. */
var EARNINGS_BATCH_MS = 30 * 60000;
var earningsBatches = new Map();         // batch -> {day, at, undated: [ids]}

function earningsBatch(name, now) {
  earningsBatches.forEach(function (b, k) {
    if (now - b.at > EARNINGS_BATCH_MS) earningsBatches.delete(k);
  });
  if (!name || !EARNINGS_BATCH.test(name)) return null;
  var b = earningsBatches.get(name);
  if (!b) { b = { day: null, at: now, undated: [] }; earningsBatches.set(name, b); }
  b.at = now;
  return b;
}

/* Read one shot: its `.ocr` if it has one (and `again` is not asked), else
 * tesseract and earnings.js, kept as `.ocr`. `done(err, parsed)`; parsed is
 * {shot, at, app, day, entries, others, notes}. */
function earningsRead(id, again, now, done0) {
  var ocrFile = earningsPath(id, '.ocr');
  // ...with the day picked for it on the page, if one was (`<id>.day`).
  var done = function (err, rec) {
    if (err || !rec) return done0(err, rec);
    fs.readFile(earningsPath(id, '.day'), 'utf8', function (dayErr, day) {
      var d = dayErr ? '' : String(day).trim();
      if (EARNINGS_DAY.test(d)) rec.picked = d;
      done0(null, rec);
    });
  };
  fs.readFile(ocrFile, 'utf8', function (readErr, text) {
    var kept = null;
    if (!readErr && !again) {
      try { kept = JSON.parse(text); } catch (e) { kept = null; }
    }
    if (kept && kept.v === EARNINGS_ROW_V) return done(null, kept);
    earningsOcr(earningsPath(id, '.shot'), function (err, said) {
      if (err) return done(err);
      var p = Earnings.parse(said, { now: now });
      var rec = { v: EARNINGS_ROW_V, shot: id, at: now, app: p.app, day: p.day ? p.day.iso : null,
                  dayFrom: p.day ? p.day.from : null, entries: p.entries, others: p.others,
                  notes: p.notes, tally: p.tally || null, text: said };
      earningsWrite(ocrFile, JSON.stringify(rec), function (writeErr) {
        if (writeErr) console.error('earnings: could not keep what was read off ' + id + ': ' + writeErr.message);
        done(null, rec);
      });
    });
  });
}

/* A kept reading parsed again from its own text by earnings.js as it stands
 * now, and kept so: `done(rec)`, or `done(null)` for one with no text (an
 * older form) or that will not parse. Its day: the text's own, else the one
 * it was filed under before (a batch's, which the text cannot say again),
 * and the day picked on the page still wins (`<id>.day`, as earningsRead). */
function earningsReparse(id, done) {
  var ocrFile = earningsPath(id, '.ocr');
  fs.readFile(ocrFile, 'utf8', function (readErr, text) {
    var old = null;
    try { old = readErr ? null : JSON.parse(text); } catch (e) { old = null; }
    if (!old || typeof old.text !== 'string') return done(null);
    var p;
    try { p = Earnings.parse(old.text, { now: old.at }); } catch (e) { return done(null); }
    var rec = { v: EARNINGS_ROW_V, shot: id, at: old.at, app: p.app || old.app,
                day: p.day ? p.day.iso : old.day || null,
                dayFrom: p.day ? p.day.from : old.dayFrom || null,
                entries: p.entries, others: p.others, notes: p.notes, tally: p.tally || null,
                text: old.text };
    earningsWrite(ocrFile, JSON.stringify(rec), function (writeErr) {
      if (writeErr) console.error('earnings: could not keep the new reading of ' + id + ': ' + writeErr.message);
      fs.readFile(earningsPath(id, '.day'), 'utf8', function (dayErr, day) {
        var d = dayErr ? '' : String(day).trim();
        if (EARNINGS_DAY.test(d)) rec.picked = d;
        done(rec);
      });
    });
  });
}

/* WAS A SCREENSHOT READ WHOLE (the owner's 17 Nov screenshot: seven
 * entries, four read, one of them wrong, and nothing said so). A reading's
 * tally (earnings.js parseUber) in a form the page shows: what was seen and
 * what became of it, and `short` where anything seen was not read. A
 * reading kept before the tally existed has its text: it is tallied again
 * from that, by the parser as it stands now. */
function earningsTally(rec) {
  if (!rec) return null;
  var t = rec.tally;
  if (!t && typeof rec.text === 'string') {
    try { t = Earnings.parse(rec.text, { now: rec.at }).tally || null; } catch (e) { t = null; }
  }
  if (!t) return null;
  return { seen: t.seen, read: t.read, skipped: t.skipped || [], unread: t.unread || [], cut: t.cut || 0,
           short: t.read < t.seen, words: Earnings.tallyWords(t) };
}

/* A day's screenshots, oldest first, each with its tally: every kept reading
 * (`.ocr`) filed under that day — its picked day, else its own — or named by
 * one of the day's trips (a screenshot that took its batch's day). Readings
 * only: no picture is opened, and none is served. `done([{shot, app,
 * tally}])`. */
function earningsDayShots(day, entries, done) {
  var named = {};
  (entries || []).forEach(function (e) {
    (Array.isArray(e.shots) ? e.shots : []).forEach(function (id) { named[id] = true; });
  });
  fs.readdir(EARNINGS_DIR, function (err, names) {
    var ids = (err ? [] : names).map(function (n) {
      var m = /^(.+)\.ocr$/.exec(n);
      return m && EARNINGS_ID.test(m[1]) ? m[1] : null;
    }).filter(Boolean).sort();
    var out = [];
    var next = function (k) {
      if (k >= ids.length) return done(out);
      // The kept reading and the day picked for it, read as files: never
      // earningsRead, which would run tesseract on a reading it cannot use.
      fs.readFile(earningsPath(ids[k], '.ocr'), 'utf8', function (readErr, text) {
        var rec = null;
        try { rec = readErr ? null : JSON.parse(text); } catch (e) { rec = null; }
        fs.readFile(earningsPath(ids[k], '.day'), 'utf8', function (dayErr, picked) {
          var pd = dayErr ? '' : String(picked).trim();
          var on = rec && ((EARNINGS_DAY.test(pd) ? pd : rec.day) === day || named[ids[k]]);
          if (on) out.push({ shot: ids[k], app: rec.app || null, tally: earningsTally(rec) });
          next(k + 1);
        });
      });
    };
    next(0);
  });
}

/* The orders on file around a day, in earnings.js's one shape (ordersFrom):
 * every order record, and the runs takenRuns rebuilds from took/drop rows for
 * days before the records, each with its offer's own pickup and dropoff as
 * printed (the offer rows carry them; takenRuns does not). From the day
 * before to the day after, so a trip near midnight finds its order. */
function earningsOrders(rows, days) {
  var lo = Infinity, hi = -Infinity;
  days.forEach(function (d) {
    var at = Earnings.startMs({ date: d, startedAt: '12:00' });
    if (at === null) return;
    lo = Math.min(lo, at - 36 * 3600000);
    hi = Math.max(hi, at + 36 * 3600000);
  });
  if (!isFinite(lo)) return [];
  var offers = latestPerOffer(rows, lo);
  var byId = {};
  offers.forEach(function (o) { if (o && typeof o.id === 'string') byId[o.id] = o; });
  var runs = takenRuns(rows, lo, offers).map(function (u) {
    var o = byId[u.id] || {};
    return Object.assign({}, u, { pickup: typeof o.pickup === 'string' ? o.pickup : null,
                                  dropoff: typeof o.dropoff === 'string' ? o.dropoff : null,
                                  // ...and when the card first came up: Uber's
                                  // time is the trip's start (earnings.js).
                                  offeredAt: typeof o.firstAt === 'number' ? o.firstAt
                                    : typeof o.at === 'number' ? o.at : null });
  });
  // ...and every offer the rig showed in the window, for a trip the phone
  // accepted with no Took (earnings.js keeps those no record or run covers).
  return Earnings.ordersFrom(orderRecords(rows, lo), runs, offers).filter(function (c) {
    var t = c.tookAt !== null ? c.tookAt : c.offeredAt !== null ? c.offeredAt : c.endedAt;
    return t !== null && t >= lo && t <= hi;
  });
}

/* An entry as the journal keeps it: one row, the whole of it, so the newest
 * row of a key is the answer (Earnings.fold) and the sync carries it on
 * syncKey's fallback ([kind, id, seq]) with no change there. Bounded: names
 * cut at earnings.js's TEXT_MAX, a few candidates, the last few changes of
 * amount, the last few shots — well under a kilobyte. With keepPlaces off
 * (the scanner's `keep`), no pickup and no dropoff, as an order record keeps
 * none: the match was made with them in memory and is kept. */
function earningsClock(ms) {
  if (typeof ms !== 'number' || !isFinite(ms)) return null;
  var d = new Date(ms);
  return (d.getHours() < 10 ? '0' : '') + d.getHours() + ':' + (d.getMinutes() < 10 ? '0' : '') + d.getMinutes();
}

function earningRow(e, at) {
  var places = orderKeepsPlaces();
  var paid = Earnings.paidOf(e) || {};
  var m = e.match || { status: 'none', by: 'auto' };
  var match = { status: m.status, by: m.by, offer: m.offer, order: m.order, offeredAt: m.offeredAt,
                tookAt: m.tookAt, endedAt: m.endedAt, how: m.how, cardPay: m.cardPay, source: m.source,
                score: m.score, startBy: m.startBy, said: m.said, margin: m.margin, offsetS: m.offsetS, pickedAt: m.pickedAt,
                // The card as read, beside Uber's figures and never written
                // over by them (earnings.js compareOf); its places only with
                // keepPlaces on.
                cardMinutes: m.cardMinutes, cardMiles: m.cardMiles, rigMinutes: m.rigMinutes, rigMiles: m.rigMiles,
                cardPickup: places ? m.cardPickup : null, cardDropoff: places ? m.cardDropoff : null };
  if (m.status === 'needs') {
    match.candidates = (m.candidates || []).slice(0, Earnings.CANDIDATES_SHOWN).map(function (c) {
      return { offer: c.offer, order: c.order, offeredAt: c.offeredAt, tookAt: c.tookAt, endedAt: c.endedAt, pay: c.pay,
               pickup: places ? c.pickup : null, source: c.source, score: c.score };
    });
  }
  return orderCompact({
    v: EARNINGS_ROW_V, kind: 'earning', id: 'earn:' + e.key, seq: at, at: at,
    key: e.key, app: e.app, date: e.date, startedAt: Earnings.clockField(e),
    // ...and the finish Uber's own minutes imply (start + duration), 'HH:MM'.
    finish: earningsClock(Earnings.endMs(e)),
    amount: e.amount, tip: e.tip === undefined ? null : e.tip, tipStatus: paid.tipStatus, base: paid.base,
    // ...the pay's other parts as Uber named them ({surge: 1.00}), and a
    // canceled trip said so, with who canceled where Uber said.
    extras: paid.extras || null, status: e.status === 'canceled' ? 'canceled' : 'completed',
    canceledBy: e.status === 'canceled' && typeof e.canceledBy === 'string' ? e.canceledBy : null,
    type: e.type, minutes: e.minutes, seconds: e.seconds, miles: e.miles,
    pickup: places ? e.pickup : null, dropoff: places ? e.dropoff : null, places: places,
    // An amount guessed past a lost decimal point (the page says "check
    // this"), a ride, the chips on its row, and WHAT WAS READ: the raw lines
    // of its block, so a doubtful row can be checked by eye with no picture
    // served — names and streets among them, so only with keepPlaces on.
    amountGuessed: e.amountGuessed ? true : null, ride: e.ride ? true : null,
    chips: Array.isArray(e.chips) ? e.chips.slice(0, 4) : null,
    lines: places && Array.isArray(e.lines) ? e.lines.slice(0, Earnings.LINES_MAX) : null,
    match: match,
    history: Array.isArray(e.history) ? e.history.slice(-Earnings.HISTORY_MAX) : null,
    shots: Array.isArray(e.shots) ? e.shots.slice(-EARNINGS_SHOTS_PER_ROW) : null,
    firstSeen: e.firstSeen
  });
}

// What about a match is worth a new row: not its score moving a point.
function earningsMatchSays(m) {
  if (!m) return 'none';
  return JSON.stringify([m.status, m.by, m.offer || null, m.tookAt || null,
                         (m.candidates || []).map(function (c) { return c.offer + '@' + c.tookAt; })]);
}

/* File what was read: merge each trip into the entries on file (one entry
 * however often it is seen; a tip settling kept with when), match every
 * entry of each day touched — or of `alsoDays` — again, and append a row for
 * each entry that is new or changed. Under the earnings lock (earningsRoute),
 * so two uploads cannot both decide a trip is new — and off a fresh read
 * (readNext), since the lock alone let the second join a read begun before
 * the first one's rows were on disk. `done(err, summary)`. */
function earningsFile(parses, alsoDays, pick, now, done) {
  readJournal(function (rows, readErr) {
    if (!rows) return done(new Error('the journal could not be read (' + (readErr && readErr.code || 'unknown') + ')'));
    var byKey = {};
    Earnings.fold(rows).forEach(function (r) {
      var e = JSON.parse(JSON.stringify(r));
      byKey[e.key] = e;
    });
    var changed = {}, fresh = {}, days = {};
    (alsoDays || []).forEach(function (d) { days[d] = true; });
    parses.forEach(function (p) {
      // The day picked on the page wins over the screenshot's own.
      var pday = p.picked || p.day;
      if (!pday || !p.app) return;
      (p.entries || []).forEach(function (raw) {
        var e = Object.assign({ app: p.app, date: pday }, raw);
        var same = null, best = -1;
        Object.keys(byKey).forEach(function (k) {
          var x = byKey[k];
          if (!Earnings.sameEntry(x, e)) return;
          var s = x.pickup && e.pickup ? Earnings.similar(x.pickup.name, e.pickup.name) : 0;
          if (s > best) { best = s; same = x; }
        });
        days[e.date] = true;
        if (same) {
          var m = Earnings.mergeEntry(same, e, now);
          var shots = Array.isArray(same.shots) ? same.shots : [];
          if (p.shot && shots.indexOf(p.shot) === -1) {
            m.entry.shots = shots.concat([p.shot]).slice(-EARNINGS_SHOTS_PER_ROW);
          }
          byKey[same.key] = m.entry;
          if (m.changed) changed[same.key] = true;
          return;
        }
        // A second trip of the same minute and name that is not the same trip
        // (sameEntry said no: another amount, no tip pending between them)
        // gets a key of its own.
        var base = Earnings.keyOf(e), key = base, n = 2;
        while (byKey[key]) key = base + ' #' + (n++);
        e.key = key;
        e.history = [{ at: now, amount: e.amount, tip: e.tip }];
        e.firstSeen = now;
        e.shots = p.shot ? [p.shot] : [];
        e.match = null;
        byKey[key] = e;
        changed[key] = fresh[key] = true;
      });
    });
    if (pick) {
      var pe = byKey[pick.key];
      if (pe) {
        pe.match = pick.match;
        days[pe.date] = true;
        changed[pe.key] = true;
      }
    }
    var dayList = Object.keys(days).sort();
    var orders = earningsOrders(rows, dayList);
    dayList.forEach(function (d) {
      var list = Object.keys(byKey).map(function (k) { return byKey[k]; })
        .filter(function (e) { return e.date === d; });
      var res = Earnings.matchDay(list, orders);
      list.forEach(function (e) {
        var m = res[e.key];
        if (!m) return;
        if (earningsMatchSays(m) !== earningsMatchSays(e.match)) changed[e.key] = true;
        e.match = m;
      });
    });
    var keys = Object.keys(changed);
    var text = keys.map(function (k) { return JSON.stringify(earningRow(byKey[k], now)) + '\n'; }).join('');
    var summary = { days: dayList, added: Object.keys(fresh).length, changed: keys.length - Object.keys(fresh).length,
                    entries: dayList.length ? Object.keys(byKey).map(function (k) { return byKey[k]; })
                      .filter(function (e) { return days[e.date]; })
                      .map(function (e) { return earningRow(e, now); }) : [] };
    if (!text) return done(null, summary);
    withDirectory(JOURNAL_PATH, function (dirErr) {
      if (dirErr) return done(dirErr);
      appendLines(text, function (err) { done(err || null, summary); });
    });
  }, function (e) {
    // A throw in the filing (readJournal's `failed`): said, and handed to the
    // caller as an error, which answers it and gives back the earnings lock.
    console.error('earnings: ' + ((e && e.stack) || e));
    done(e);
  }, { fresh: true });
}

/* The earnings route, every method. One lock over all of it ('earnings'):
 * a read of a picture, the filing after it, a pick, a delete — each sees the
 * last one finished. */
function earningsRoute(req, res, pathname) {
  var q = url.parse(req.url, true).query || {};
  var answer = function (code, body) { send(res, code, JSON.stringify(body), EARNINGS_JSON); };

  if (pathname === '/api/earnings' && (req.method === 'GET' || req.method === 'HEAD')) {
    var days = clampNumber(q.days, 0, 3650, EARNINGS_DAYS_DEFAULT);
    var since = clampNumber(q.since, 0, CLOCK_BELIEVABLE_UNTIL, 0);
    var floor = since || (days > 0 ? Date.now() - days * 86400000 : 0);
    return readJournal(function (rows, readErr) {
      earningsShots(function (shots) {
        var ids = Object.keys(shots);
        var bin = earningsTesseract();
        var all = rows ? Earnings.fold(rows) : [];
        // ?day=YYYY-MM-DD: that day's trips alone, whenever it was, with its
        // card-against-actual summary (the owner, 13 Nov: a past day's
        // screenshots uploaded and compared).
        var oneDay = typeof q.day === 'string' && EARNINGS_DAY.test(q.day) ? q.day : null;
        var entries = all.filter(function (r) {
          if (oneDay) return r.date === oneDay;
          var at = Earnings.startMs(r);
          return !floor || (at !== null && at >= floor);
        });
        // Every day with earnings on file, newest first, each with what was
        // matched, what needs the driver and what has no order, and the
        // card against what was paid (earnings.js daySummary). No place.
        var byDate = {};
        all.forEach(function (r) { (byDate[r.date] = byDate[r.date] || []).push(r); });
        var dayList = Object.keys(byDate).sort().reverse().slice(0, EARNINGS_DAYS_LISTED).map(function (d) {
          return Object.assign({ date: d }, Earnings.daySummary(byDate[d]));
        });
        // A day asked for: each of its screenshots' tallies (earningsDayShots),
        // so the page can say whether each was read whole.
        (oneDay ? function (then) { earningsDayShots(oneDay, entries, then); }
                : function (then) { then(null); })(function (tallied) { answer(200, {
          ok: true, unreadable: rows ? null : (readErr && readErr.code || 'unknown'),
          tesseract: { found: !!bin, install: bin ? null : EARNINGS_INSTALL },
          shots: { kept: ids.filter(function (i) { return shots[i].shot; }).length,
                   unread: ids.filter(function (i) { return shots[i].shot && !shots[i].ocr; }).length,
                   bytes: ids.reduce(function (s, i) { return s + shots[i].bytes; }, 0) },
          limits: { bytes: EARNINGS_SHOT_MAX, shots: EARNINGS_SHOTS_MAX, types: ['image/png', 'image/jpeg', 'image/webp'] },
          apps: Object.keys(Earnings.PARSERS).map(function (a) {
            return { app: a, reads: a !== 'doordash' };
          }),
          places: orderKeepsPlaces(),
          day: oneDay,
          summary: oneDay ? Earnings.daySummary(entries) : null,
          shotsRead: tallied,
          days: dayList,
          entries: entries
        }); });
      });
    }, failedRequest(req, res));
  }

  if (req.method !== 'POST') {
    return answer(405, { ok: false, error: 'method not allowed' });
  }

  // A screenshot: the picture is the body.
  if (pathname === '/api/earnings/shot') {
    var type = String(req.headers['content-type'] || '').split(';')[0].trim().toLowerCase();
    var refuse = function (code, why) {
      // Read and dropped, so the sender is not cut off mid-write (readBody).
      req.resume();
      answer(code, { ok: false, error: why });
    };
    if (type.indexOf('image/') !== 0) {
      return refuse(415, 'send the screenshot itself, as a PNG, JPEG or WebP image');
    }
    if (type === 'image/heic' || type === 'image/heif') {
      return refuse(415, 'an iPhone\'s HEIC picture cannot be read here; send the screenshot as PNG or JPEG');
    }
    var said = parseInt(req.headers['content-length'], 10);
    if (isFinite(said) && said > EARNINGS_SHOT_MAX) {
      return refuse(413, 'a screenshot is at most ' + Math.round(EARNINGS_SHOT_MAX / 1048576) + ' MB');
    }
    return earningsBody(req, EARNINGS_SHOT_MAX, function (err, buf) {
      if (err) {
        return answer(err.message === 'too big' ? 413 : 400,
                      { ok: false, error: err.message === 'too big'
                        ? 'a screenshot is at most ' + Math.round(EARNINGS_SHOT_MAX / 1048576) + ' MB' : err.message });
      }
      if (!earningsImageKind(buf)) {
        return answer(415, { ok: false, error: 'that is not a PNG, JPEG or WebP picture' });
      }
      fileLock('earnings', function (release) {
        var reply = function (code, body) { release(); answer(code, body); };
        earningsShots(function (shots) {
          var kept = Object.keys(shots).filter(function (i) { return shots[i].shot; });
          // ROOM MADE, NOT A REFUSAL (the owner, Dec 2026: uploads at the end
          // of a shift must be easy). The cap used to refuse the 61st picture
          // until the driver found "Delete the screenshots", tired, on a phone.
          // A picture already read is only its pixels now: its rows and its
          // `.ocr` text stay, the same as that button leaves them. So the
          // oldest read pictures go to make room, and a refusal is left only
          // for a folder that is all unread (tesseract missing), where
          // deleting would lose what has not been read.
          var room = function (then) {
            var over = kept.length - EARNINGS_SHOTS_MAX + 1;
            if (over <= 0) return then();
            var read = kept.filter(function (i) { return shots[i].ocr; }).sort().slice(0, over);
            if (read.length < over) {
              return reply(429, { ok: false, error: kept.length + ' screenshots are kept and not yet read, the most '
                                  + 'this keeps; install tesseract and press Read again first' });
            }
            var left = read.length;
            read.forEach(function (i) {
              fs.unlink(earningsPath(i, '.shot'), function (e) {
                if (e) console.error('earnings: could not make room, ' + i + ': ' + e.message);
                if (--left === 0) then();
              });
            });
          };
          room(function () {
          var now = Date.now();
          var id = earningsId(now);
          earningsWrite(earningsPath(id, '.shot'), buf, function (writeErr) {
            if (writeErr) {
              console.error('earnings: could not keep a screenshot: ' + writeErr.message);
              return reply(500, { ok: false, error: 'could not keep the screenshot in ' + EARNINGS_DIR });
            }
            var batch = earningsBatch(typeof q.batch === 'string' ? q.batch : null, now);
            // The day picked on the page, kept beside the picture as
            // `<id>.day` before it is read, so a picture read later (Read
            // again, once tesseract is installed) is filed under the same day
            // and never becomes a second trip on the day its heading says
            // (earningsRead puts it on the reading as `picked`).
            var pickedDay = typeof q.day === 'string' && EARNINGS_DAY.test(q.day) ? q.day : null;
            var keepDay = function (then) {
              if (!pickedDay) return then();
              earningsWrite(earningsPath(id, '.day'), pickedDay, function (dayErr) {
                if (dayErr) console.error('earnings: could not keep the day picked for ' + id + ': ' + dayErr.message);
                then();
              });
            };
            keepDay(function () { earningsRead(id, false, now, function (readErr, parsed) {
              if (readErr) {
                var none = readErr.code === 'NOTESS';
                return reply(200, { ok: true, shot: id, read: false,
                                    why: none ? 'tesseract is not installed on this machine' : readErr.message,
                                    install: none ? EARNINGS_INSTALL : null });
              }
              var parses = [parsed];
              // A PAST DAY PICKED on the page (the owner, 13 Nov: pick a
              // previous day and upload its screenshots): the picked day wins,
              // and a screenshot whose own heading says another day is filed
              // under the picked one WITH A WARNING in the answer, never
              // silently. With no day picked, the screenshot's own (its end
              // line, heading or chip), else its batch's, as before.
              var picked = pickedDay;
              var warning = null;
              if (picked) {
                if (parsed.day && parsed.day !== picked) {
                  warning = 'this screenshot says ' + parsed.day + ' (' + (parsed.dayFrom || 'read') + '), and was '
                    + 'filed under the day picked, ' + picked + '; pick its own day and upload it again if that '
                    + 'was wrong';
                }
                parsed.shownDay = parsed.day || null;
                parsed.day = picked;
                parsed.dayFrom = 'picked';
              }
              if (batch) {
                if (parsed.day) {
                  batch.day = parsed.day;
                } else if (batch.day) {
                  parsed.day = batch.day;
                  parsed.dayFrom = 'batch';
                } else {
                  batch.undated.push(id);
                }
              }
              // Shots of this batch read before its day was known: their
              // `.ocr`, filed now under it.
              var late = batch && batch.day && batch.undated.length ? batch.undated.splice(0) : [];
              var readLate = function (k) {
                if (k >= late.length) return file();
                earningsRead(late[k], false, now, function (e2, p2) {
                  if (!e2 && p2) { p2.day = batch.day; p2.dayFrom = 'batch'; parses.push(p2); }
                  readLate(k + 1);
                });
              };
              var file = function () {
                earningsFile(parses, [], null, now, function (fileErr, summary) {
                  if (fileErr) return reply(500, { ok: false, shot: id, read: true, error: fileErr.message });
                  reply(200, { ok: true, shot: id, read: true, app: parsed.app, day: parsed.day,
                               dayFrom: parsed.dayFrom || null, shownDay: picked ? parsed.shownDay : undefined,
                               warning: warning, trips: (parsed.entries || []).length,
                               tally: earningsTally(parsed),
                               others: (parsed.others || []).length, notes: parsed.notes || [],
                               added: summary.added, changed: summary.changed, entries: summary.entries });
                });
              };
              readLate(0);
            }); });
          });
          });
        });
      });
    });
  }

  // The rest are JSON, and insist on saying so (a cross-site form cannot).
  var jsonType = String(req.headers['content-type'] || '').split(';')[0].trim().toLowerCase();
  if (jsonType !== 'application/json') {
    req.resume();
    return answer(415, { ok: false, error: 'send JSON' });
  }

  // The driver's pick for an entry that needs one: {key, offer, tookAt} for
  // an order among the day's, {key, none: true} for "no order of mine", or
  // {key, auto: true} to hand it back to the matcher.
  if (pathname === '/api/earnings/pick') {
    return readJsonBody(req, function (err, body) {
      if (err || !body || typeof body.key !== 'string' || body.key.length > 200) {
        return answer(400, { ok: false, error: 'name the entry' });
      }
      fileLock('earnings', function (release) {
        var reply = function (code, b) { release(); answer(code, b); };
        // Fresh (readNext), as earningsFile's: a trip the upload before this
        // one filed, under this same lock, is on disk and must be found, not
        // answered "no such entry" off a read begun before it was written.
        readJournal(function (rows) {
          var e = rows ? Earnings.fold(rows).filter(function (r) { return r.key === body.key; })[0] : null;
          if (!e) return reply(404, { ok: false, error: 'no such entry' });
          var now = Date.now();
          var match;
          if (body.none === true) {
            match = { status: 'none', by: 'you', pickedAt: now };
          } else if (body.auto === true) {
            match = null;
          } else if (typeof body.offer === 'string' && (typeof body.tookAt === 'number' || body.tookAt === null)) {
            // Only an order of that day, of that app or an unread one: the
            // page offers the candidates, and a pick is one of the day's
            // orders or nothing. A Took of null is an order or offer the rig
            // never Took'd.
            var c = earningsOrders(rows, [e.date]).filter(function (o) {
              return o.offer === body.offer && o.tookAt === body.tookAt && (!o.app || o.app === e.app);
            })[0];
            if (!c) return reply(400, { ok: false, error: 'no such order on that day' });
            match = { status: 'picked', by: 'you', offer: c.offer, order: c.order, offeredAt: c.offeredAt,
                      tookAt: c.tookAt, endedAt: c.endedAt, how: c.how, cardPay: Earnings.cardPayOf(c), source: c.source,
                      said: c.source === 'offer' ? Earnings.SAID_PHONE : null,
                      cardMinutes: c.cardMinutes, cardMiles: c.cardMiles,
                      rigMinutes: typeof c.minutes === 'number' ? Math.round(c.minutes * 100) / 100 : null,
                      rigMiles: c.miles, cardPickup: c.names.length ? c.names[0] : null, cardDropoff: c.dropoff,
                      pickedAt: now };
          } else {
            return reply(400, { ok: false, error: 'pick an order, none or auto' });
          }
          earningsFile([], [], { key: e.key, match: match }, now, function (fileErr, summary) {
            if (fileErr) return reply(500, { ok: false, error: fileErr.message });
            reply(200, { ok: true, entries: summary.entries });
          });
        }, failedRequest(req, res, release), { fresh: true });
      });
    });
  }

  // Read again: every kept shot not read yet (tesseract installed since, or
  // a read that failed), and every day of the last EARNINGS_REMATCH_DAYS
  // matched again — the records the rig synced since the upload are then
  // found.
  // Match one day again (the owner, 13 Nov): its trips as kept, against that
  // day's records, runs and offers as they stand now — after a matcher fix,
  // or once the rig's records have synced — with no screenshot sent again.
  // {day: 'YYYY-MM-DD'}. The driver's picks are kept; a row is written only
  // for a trip whose match changed, so asking twice changes nothing.
  if (pathname === '/api/earnings/rematch') {
    return readJsonBody(req, function (err, body) {
      if (err || !body || typeof body.day !== 'string' || !EARNINGS_DAY.test(body.day)) {
        return answer(400, { ok: false, error: 'name the day, YYYY-MM-DD' });
      }
      fileLock('earnings', function (release) {
        var reply = function (code, b) { release(); answer(code, b); };
        earningsFile([], [body.day], null, Date.now(), function (fileErr, summary) {
          if (fileErr) return reply(500, { ok: false, error: fileErr.message });
          var mine = summary.entries.filter(function (e) { return e.date === body.day; });
          if (!mine.length) return reply(404, { ok: false, error: 'no earnings on file for ' + body.day });
          reply(200, { ok: true, day: body.day, changed: summary.changed, summary: Earnings.daySummary(mine),
                       entries: mine });
        });
      });
    });
  }

  if (pathname === '/api/earnings/reread') {
    return readJsonBody(req, function (err) {
      if (err) return answer(400, { ok: false, error: 'bad body' });
      fileLock('earnings', function (release) {
        var reply = function (code, b) { release(); answer(code, b); };
        earningsShots(function (shots) {
          var ids = Object.keys(shots).filter(function (i) { return shots[i].shot && !shots[i].ocr; }).sort();
          // ...and every reading already kept, parsed again from its own text
          // by the reader as it stands now (earningsReparse): a fix to the
          // reader reached only screenshots uploaded after it (the owner's
          // 3 Dec long screenshot: read again after the Courier and
          // time-unread fixes, still five trips of seven), since this asked
          // tesseract only of pictures never read. No picture is opened.
          var kept = Object.keys(shots).filter(function (i) { return shots[i].ocr; }).sort();
          var now = Date.now();
          var parses = [], failed = [], reparsed = 0;
          var again = function (k) {
            if (k >= kept.length) return next(0);
            earningsReparse(kept[k], function (rec) {
              if (rec) { parses.push(rec); reparsed += 1; }
              again(k + 1);
            });
          };
          var next = function (k) {
            if (k >= ids.length) return filed();
            earningsRead(ids[k], false, now, function (e2, p) {
              if (e2) failed.push({ shot: ids[k], why: e2.code === 'NOTESS' ? 'tesseract is not installed' : e2.message });
              else parses.push(p);
              next(k + 1);
            });
          };
          var filed = function () {
            // Fresh, for the days of a trip just filed (see the pick above).
            readJournal(function (rows) {
              var floor = now - EARNINGS_REMATCH_DAYS * 86400000;
              var days = {};
              (rows ? Earnings.fold(rows) : []).forEach(function (r) {
                var at = Earnings.startMs(r);
                if (at !== null && at >= floor) days[r.date] = true;
              });
              earningsFile(parses, Object.keys(days), null, now, function (fileErr, summary) {
                if (fileErr) return reply(500, { ok: false, error: fileErr.message });
                reply(200, { ok: true, read: parses.length - reparsed, reparsed: reparsed, failed: failed,
                             install: earningsTesseract() ? null : EARNINGS_INSTALL,
                             undated: parses.filter(function (p) { return !(p.picked || p.day); }).length,
                             added: summary.added, changed: summary.changed });
              });
            }, failedRequest(req, res, release), { fresh: true });
          };
          again(0);
        });
      });
    });
  }

  // Delete the screenshots that have been read: the pictures go, what was
  // read off them stays (the rows, and each `.ocr`). One not read yet is
  // kept, said, and can be read later.
  if (pathname === '/api/earnings/forget') {
    return readJsonBody(req, function (err) {
      if (err) return answer(400, { ok: false, error: 'bad body' });
      fileLock('earnings', function (release) {
        earningsShots(function (shots) {
          var gone = Object.keys(shots).filter(function (i) { return shots[i].shot && shots[i].ocr; });
          var left = gone.length;
          var deleted = 0;
          var unread = Object.keys(shots).filter(function (i) { return shots[i].shot && !shots[i].ocr; }).length;
          if (!left) { release(); return answer(200, { ok: true, deleted: 0, unread: unread }); }
          gone.forEach(function (i) {
            fs.unlink(earningsPath(i, '.shot'), function (e2) {
              if (!e2) deleted += 1;
              if (--left === 0) { release(); answer(200, { ok: true, deleted: deleted, unread: unread }); }
            });
          });
        });
      });
    });
  }

  req.resume();
  return answer(404, { ok: false, error: 'no such earnings endpoint' });
}

/* --- Uber's acceptance rate: the offers page's Gold card (15 Nov 2026) -----
 *
 * The owner: "To get the gold tier status for Uber I need to have a 25%
 * acceptance rate, in the offers area where the data is stored could you
 * make it so I can see the optimal threshold of offers to accept that would
 * make the most money and help me reach the 25% acceptance rating." Then
 * Uber's own screen: the share of the last 100 EXCLUSIVE requests accepted,
 * Trip Radar left out.
 *
 * Worked out by tools/strategy.js section 6 — the module the places report's
 * Strategy tab and the end-of-shift report's strategy section print it through —
 * with `light` (no resampling, no held-out check, no $/mi curve), over the
 * last GOLD_DAYS of the journal: the rig's last 100 Uber requests are a few
 * shifts, and the curve wants more than they are. Asked on each load of the
 * offers page, never by the scanner, the panel or a verdict. DESCRIPTIVE.
 *
 *   GET  /api/gold         {ok, settings, gold, lines, days}
 *   POST /api/gold         {goal?, uber?} -> a `kind: 'gold'` row: the goal
 *                          (a percent, 1-99) and Uber's own figures
 *                          (strategy.js uberFigures: requests <= 100,
 *                          accepted, declined, last10), or uber: null to
 *                          forget them. The newest row is the setting. In
 *                          the journal so the places report reads it too and
 *                          the sync carries it home (rig -> NucBox only, as
 *                          every row: one typed on the NucBox stays there).
 *   POST /api/gold/shot    a screenshot of Uber's Acceptance rate screen
 *                          (image/png, jpeg or webp, the earnings guards):
 *                          read with tesseract (--psm 4, then --psm 6 where
 *                          that left a figure of the box out) by
 *                          earnings.js acceptanceScreen, answered, and
 *                          deleted. Nothing is kept: the page shows what was
 *                          read and the driver saves it with POST /api/gold.
 *
 * Shut under lite (lite/lite.js). Strategy is required here, on first use,
 * so a server that never shows the card never loads it. */
var GOLD_DAYS = 90;
var GOLD_ROW_V = 1;
var GoldStrategy = null;

function goldStrategy() {
  if (!GoldStrategy) GoldStrategy = require('./tools/strategy.js');
  return GoldStrategy;
}

// The newest `gold` row's setting: {goal, uber, at}.
function goldSettings(rows) {
  var best = null;
  (rows || []).forEach(function (r) {
    if (r && r.kind === 'gold' && typeof r.at === 'number' && (!best || r.at >= best.at)) best = r;
  });
  var S = goldStrategy();
  return { goal: best ? S.goalOf(best.goal) : S.GOLD_GOAL, uber: best ? S.uberFigures(best.uber) : null,
           at: best ? best.at : null };
}

// takenRuns' runs in strategy.js's order shape: a real minute count only for
// one put down at the door (atDoor), as cardVsReal measures.
function goldOrders(runs) {
  return runs.map(function (t) {
    return { id: t.id, tookAt: t.tookAt, endedAt: t.endedAt, app: t.app, pay: t.pay, cardMinutes: t.minutes,
             cardMiles: t.miles, addon: t.addon === true, carried: t.carried,
             actualMinutes: atDoor(t) && t.endedAt > t.tookAt ? (t.endedAt - t.tookAt) / 60000 : null };
  });
}

// Kept until the journal changes (keptAnswer): the offers and orders of the
// 90 days and the settings are the key; whether tesseract is installed is
// asked on every request, outside it, since it changes without the journal.
function goldAnswer(rows, now) {
  var S = goldStrategy();
  var floor = now - GOLD_DAYS * 86400000;
  var offers = shownOffers(windowOffers(latestPerOffer(rows, floor), floor).kept);
  var settings = goldSettings(rows);
  var orders = goldOrders(takenRuns(rows, floor, offers));
  var kept = keptAnswer(goldKept, rows, offers, JSON.stringify([orders, settings]), function () {
    var res = S.analyse({ offers: offers, orders: orders, earnings: Earnings.fold(rows), light: true,
                          gold: { goal: settings.goal, uber: settings.uber } });
    return { ok: true, days: GOLD_DAYS, settings: settings, gold: res.gold,
             lines: S.goldLines(res.gold, res.floors), floors: { curveOffers: res.floors.curveOffers } };
  });
  var out = {};
  Object.keys(kept).forEach(function (k) { out[k] = kept[k]; });
  out.tesseract = !!earningsTesseract();
  return out;
}

function goldRoute(req, res, pathname) {
  var answer = function (code, body) { send(res, code, JSON.stringify(body), EARNINGS_JSON); };

  if (pathname === '/api/gold' && (req.method === 'GET' || req.method === 'HEAD')) {
    return readJournal(function (rows, readErr) {
      if (!rows) return answer(503, { ok: false, error: 'the journal could not be read (' + (readErr && readErr.code || 'unknown') + ')' });
      answer(200, goldAnswer(rows, Date.now()));
    }, failedRequest(req, res));
  }
  if (req.method !== 'POST') {
    req.resume();
    return answer(405, { ok: false, error: 'GET or POST' });
  }

  if (pathname === '/api/gold/shot') {
    var type = String(req.headers['content-type'] || '').split(';')[0].trim().toLowerCase();
    if (['image/png', 'image/jpeg', 'image/webp'].indexOf(type) === -1) {
      req.resume();
      return answer(415, { ok: false, error: 'send the screenshot itself: image/png, image/jpeg or image/webp' });
    }
    var declared = parseInt(req.headers['content-length'], 10);
    if (isFinite(declared) && declared > EARNINGS_SHOT_MAX) {
      req.resume();
      return answer(413, { ok: false, error: 'too big' });
    }
    return earningsBody(req, EARNINGS_SHOT_MAX, function (err, buf) {
      if (err) return answer(err.message === 'too big' ? 413 : 400, { ok: false, error: err.message });
      var kind = earningsImageKind(buf);
      if (!kind) return answer(415, { ok: false, error: 'that is not a PNG, JPEG or WebP picture' });
      if (!earningsTesseract()) {
        return answer(200, { ok: true, read: false, why: 'tesseract is not installed on this machine', install: EARNINGS_INSTALL });
      }
      var file = path.join(os.tmpdir(), 'uberscan-gold-' + earningsCrypto.randomBytes(6).toString('hex') + '.' + kind);
      fs.writeFile(file, buf, { mode: 384 }, function (writeErr) {
        if (writeErr) return answer(500, { ok: false, error: 'could not read the screenshot' });
        var done = function (code, body) { fs.unlink(file, function () {}); answer(code, body); };
        earningsOcr(file, function (e1, first) {
          if (e1) return done(200, { ok: true, read: false, why: e1.message });
          var got = Earnings.acceptanceScreen([first]);
          // Asked again for anything left out, the k/10 and the percentage too.
          if (got.ok && got.last10 !== null && got.rate !== null) return done(200, { ok: true, read: true, figures: got });
          earningsOcr(file, function (e2, second) {
            done(200, { ok: true, read: true, figures: Earnings.acceptanceScreen(e2 ? [first] : [first, second]) });
          }, '6');
        });
      });
    });
  }

  var jsonType = String(req.headers['content-type'] || '').split(';')[0].trim().toLowerCase();
  if (jsonType !== 'application/json') {
    req.resume();
    return answer(415, { ok: false, error: 'send JSON' });
  }
  if (pathname === '/api/gold') {
    return readJsonBody(req, function (err, body) {
      if (err || !body || Array.isArray(body)) return answer(400, { ok: false, error: 'not a JSON object' });
      var others = Object.keys(body).filter(function (k) { return k !== 'goal' && k !== 'uber'; });
      if (others.length) return answer(400, { ok: false, error: 'only goal and uber can be set here; refused: ' + others.join(', ') });
      var S = goldStrategy();
      if (body.goal !== undefined && (typeof body.goal !== 'number' || !(body.goal >= 1 && body.goal <= 99))) {
        return answer(400, { ok: false, error: 'goal must be a percent from 1 to 99' });
      }
      var uber;
      if (body.uber === null) uber = null;
      else if (body.uber !== undefined) {
        var u = body.uber;
        if (!u || typeof u !== 'object' || Array.isArray(u)) return answer(400, { ok: false, error: 'uber must be an object or null' });
        uber = S.uberFigures({ requests: u.requests, accepted: u.accepted, declined: u.declined, last10: u.last10,
                               read: u.read });
        if (!uber) {
          return answer(400, { ok: false, error: 'Uber\'s figures: requests 1 to 100, accepted and declined adding up to them, '
                                                 + 'last 10 from 0 to 10' });
        }
      }
      fileLock('gold', function (release) {
        // Fresh (readNext): the setting kept is the newest `gold` row plus
        // what this POST changes, so a read begun before the last save landed
        // would put that save's goal or figures back as they were.
        readJournal(function (rows) {
          var now = Date.now();
          var was = goldSettings(rows || []);
          var row = { v: GOLD_ROW_V, kind: 'gold', id: 'gold', seq: now, at: now,
                      goal: body.goal !== undefined ? Math.round(body.goal) : Math.round(was.goal * 100),
                      uber: uber === undefined ? was.uber : uber };
          if (row.uber) {
            row.uber = { requests: row.uber.requests, accepted: row.uber.accepted, declined: row.uber.declined,
                         last10: row.uber.last10, read: row.uber.read, at: uber === undefined ? row.uber.at : now };
          }
          appendLines(JSON.stringify(row) + '\n', function (appendErr) {
            release();
            if (appendErr) return answer(500, { ok: false, error: 'could not save' });
            answer(200, { ok: true, settings: goldSettings([row]) });
          });
        }, failedRequest(req, res, release), { fresh: true });
      });
    });
  }
  req.resume();
  return answer(404, { ok: false, error: 'no such gold endpoint' });
}

/* A file's validator, off the stat serveFile already takes: its size and its
 * modification time to the microsecond.
 *
 * Every static file went out whole on every load. `no-cache` with nothing to
 * revalidate against means the browser must ask and the server can only
 * answer with the body, so each page opened downloaded live.html, map-view.js
 * and the rest again. Measured (the server review, Nov 2026), bytes on the
 * wire for a reload: the panel's four files 976 kB before, 0.7 kB of 304s
 * after; the offers page's five 1,167 kB, 0.9 kB. sw.js makes it every load:
 * it asks the network first for every shell file ("the cost is a round trip
 * per file"), which is how the server's build wins over the cache.
 *
 * `no-cache` stays, and is what keeps that rule: the browser still asks every
 * time; it is only spared the body when the file has not changed. A deploy
 * rewrites the file, which moves its mtime, so the next ask is a 200 with the
 * new build. Not a hash of the content: that would read every file on every
 * request to save reading it. */
function fileTag(stat) {
  return '"' + stat.size.toString(36) + '-' + Math.round(stat.mtimeMs * 1000).toString(36) + '"';
}

// Whether the request already holds `tag`: If-None-Match is a list, may say
// `*`, and a weak W/ copy of a tag is the same file for a GET.
function holdsTag(req, tag) {
  var have = req.headers['if-none-match'];
  if (!have) return false;
  return String(have).split(',').some(function (t) {
    t = t.trim();
    return t === '*' || t.replace(/^W\//, '') === tag;
  });
}

/* ---------- gzip, for a browser that is not this machine (the server review)
 *
 * The offers page's /api/journal is 4.7 MB of JSON for 30 days of a busy
 * record (11.3 MB for All), its CSV 8.6 MB, and the shell files are text
 * that gzips to about a third; all of it went out as it was, to a phone on the
 * car's Wi-Fi or the copy at home over a VPN. /api/trends was gzipped by the
 * reporting review (T9) and nothing else was. Now: the static text files,
 * compressed once per file version and kept, and /api/journal and its CSV at
 * level 1 per answer, as /api/trends is.
 *
 * NOT FOR LOOPBACK. The Pi's own panel and the lite kiosk are a browser on the
 * same machine: no wire to save, and the Pi's CPU is the thing the camera
 * needs. Measured on the container the suites run on, /api/journal?days=30
 * at level 1 is 19 ms of CPU for each answer, All 43 ms; on a Pi it is
 * several times that, for nothing. GZIP_LOOPBACK=1 compresses there too, for the suites, which can
 * only reach the server on loopback.
 *
 * NOT UNDER LITE, at all: lite is a kiosk on the Pi with a phone on the same
 * Wi-Fi for its settings, and has nothing large to send — /api/trends is
 * shut, the offers page is a reading aid lite never needs to be quick at —
 * so the CPU and the memory of the kept copies buy nothing on a Zero 2 W. */
var GZIP_LOOPBACK = process.env.GZIP_LOOPBACK === '1';
// The types worth compressing: text, and the JSON and SVG shapes of it. Not
// the pictures, which are compressed already, nor `.gz` (TYPES, above).
var GZIP_TYPES = /^(?:text\/|application\/(?:javascript|json|manifest\+json|x-ndjson)|image\/svg\+xml)/;

function fromLoopback(req) {
  var a = (req.socket && req.socket.remoteAddress) || '';
  return a === '::1' || /^(?:::ffff:)?127\./.test(a);
}

// Whether this answer may go gzipped: the browser takes it (and has not said
// q=0), the caller is not this machine, and this is not lite.
function gzipFor(req) {
  if (LITE) return false;
  var took = String(req.headers['accept-encoding'] || '');
  if (!/(?:^|,)\s*gzip\s*(?:;|,|$)/i.test(took) || /(?:^|,)\s*gzip\s*;\s*q\s*=\s*0(?:\.0*)?\s*(?:,|$)/i.test(took)) {
    return false;
  }
  return GZIP_LOOPBACK || !fromLoopback(req);
}

/* An answer worked out per request (/api/journal, its CSV, /api/trends),
 * gzipped where gzipFor says, on the thread pool rather than this thread:
 * 11 MB at level 1 is tens of milliseconds the event stream to the panel
 * would otherwise wait behind. Vary on every one of them but lite's, so no
 * cache between the two hands a gzipped answer to a browser that did not ask. */
function sendGzipped(req, res, status, body, headers, level) {
  headers = Object.assign({}, headers);
  if (!LITE) headers.Vary = 'Accept-Encoding';
  if (body.length <= 1024 || !gzipFor(req)) return send(res, status, body, headers);
  zlib.gzip(body, { level: level || 1 }, function (err, buf) {
    if (err) return send(res, status, body, headers);
    headers['Content-Encoding'] = 'gzip';
    send(res, status, buf, headers);
  });
}

/* The static files, compressed once per version (the ETag: size and mtime)
 * and kept, so a reload asks zlib nothing. Bounded twice: a file over
 * STATIC_GZ_FILE_MAX is streamed as it is (the OCR engine's 3.9 MB scripts,
 * which sw.js keeps cache-first and a phone fetches once), and the copies
 * kept together stay under STATIC_GZ_KEEP, the oldest dropped first. The
 * shell's text files are 2.7 MB and 0.88 MB gzipped, so the bound is a
 * ceiling, not a working size. Level 6, zlib's default: 97 ms for all of
 * them, once a deploy. */
var STATIC_GZ_FILE_MAX = 1024 * 1024;
var STATIC_GZ_KEEP = 4 * 1024 * 1024;
var staticGz = new Map();          // file -> {tag, buf}, oldest first
var staticGzBytes = 0;

function staticGzip(file, tag, done) {
  var hit = staticGz.get(file);
  if (hit && hit.tag === tag) return done(null, hit.buf);
  fs.readFile(file, function (readErr, raw) {
    if (readErr) return done(readErr);
    zlib.gzip(raw, function (err, buf) {
      if (err) return done(err);
      var was = staticGz.get(file);
      if (was) { staticGzBytes -= was.buf.length; staticGz.delete(file); }
      staticGz.set(file, { tag: tag, buf: buf });
      staticGzBytes += buf.length;
      while (staticGzBytes > STATIC_GZ_KEEP && staticGz.size > 1) {
        var oldest = staticGz.keys().next().value;
        staticGzBytes -= staticGz.get(oldest).buf.length;
        staticGz.delete(oldest);
      }
      done(null, buf);
    });
  });
}

function serveFile(req, res, file, type) {
  fs.stat(file, function (err, stat) {
    if (err || !stat.isFile()) {
      return send(res, 404, 'not found', { 'Content-Type': 'text/plain' });
    }
    var tag = fileTag(stat);
    var headers = {
      'Content-Type': type || TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream',
      'Cache-Control': 'no-cache',
      'ETag': tag
    };
    // The gzipped copy is another representation, so it has a tag of its own:
    // a browser that kept one and asks for the other must not get a 304.
    var squeezable = !LITE && GZIP_TYPES.test(headers['Content-Type']);
    if (squeezable) headers.Vary = 'Accept-Encoding';
    var gz = squeezable && stat.size > 1024 && stat.size <= STATIC_GZ_FILE_MAX && gzipFor(req);
    if (gz) headers.ETag = tag = tag.slice(0, -1) + '-gz"';
    if (holdsTag(req, tag)) return send(res, 304, '', headers);
    if (gz) {
      return staticGzip(file, tag, function (gzErr, buf) {
        if (gzErr) return send(res, 404, 'not found', { 'Content-Type': 'text/plain' });
        headers['Content-Encoding'] = 'gzip';
        headers['Content-Length'] = buf.length;
        send(res, 200, req.method === 'HEAD' ? '' : buf, headers);
      });
    }
    headers['Content-Length'] = stat.size;
    if (req.method === 'HEAD') return send(res, 200, '', headers);

    res.writeHead(200, headers);
    var stream = fs.createReadStream(file);
    stream.on('error', function () { res.destroy(); });
    // The client going away has to close the file, and pipe() will not do it.
    // `Readable.pipe` unpipes when the destination errors but never destroys
    // the source, and an fs.ReadStream only tidies itself up on its own 'end'
    // or 'error' — so a half-read file paused by a vanished socket keeps its
    // descriptor for the life of the process. Measured: 25 aborted downloads,
    // 25 descriptors, never returned.
    //
    // That is the ordinary case here, not an edge one. This is served over a
    // car's wifi to a phone: /scan.html pulls a 3.9MB wasm reader and a 2.9MB
    // language model on a cold load, and the screen locking or the driver
    // walking out of range part way through is a Tuesday. The failure at the
    // far end is worse than a crash because nothing announces it — /api/status
    // keeps answering `running: true`, so the page keeps its green dot while
    // every new request fails to open anything.
    res.on('close', function () { stream.destroy(); });
    stream.pipe(res);
  });
}

// Browsers gate the camera, home-screen install and service workers behind a
// secure context, so over plain http on a LAN address the scanner cannot open a
// camera at all.
//
// Certificates are found on disk rather than configured, because the usual way
// this runs is a process manager invoking `npm start` — there is no shell in
// which to set an environment variable. Drop a pair in ./ssl (npm run cert) and
// https starts appearing on the next restart, alongside http rather than
// instead of it, so nothing that already points at the http port breaks.
function findCert() {
  var cert = process.env.SSL_CERT || path.join(SSL_DIR, 'cert.pem');
  var key = process.env.SSL_KEY || path.join(SSL_DIR, 'key.pem');
  try {
    return { cert: fs.readFileSync(cert), key: fs.readFileSync(key), certPath: cert };
  } catch (e) {
    return null;
  }
}

function lanAddresses() {
  var out = [];
  var ifaces = os.networkInterfaces();
  Object.keys(ifaces).forEach(function (name) {
    (ifaces[name] || []).forEach(function (nic) {
      if (nic.family === 'IPv4' && !nic.internal) out.push(nic.address);
    });
  });
  return out;
}

// A listener that cannot bind must not take the other one down with it. The
// https port failing is an inconvenience; the process dying under a supervisor
// that restarts it is a loop.
function listen(server, port, label, fatal, onReady) {
  server.on('error', function (err) {
    var why = err.code === 'EADDRINUSE' ? 'port ' + port + ' is already in use' : err.message;
    console.error('\ncould not start ' + label + ': ' + why);
    if (fatal) process.exit(1);
    console.error(label + ' is off; the rest of the server is still running.');
  });
  server.listen(port, HOST, onReady);
}

var tls = findCert();

listen(http.createServer(handler), PORT, 'http', true, function () {
  console.log('Uber Scan serving ' + ROOT);
  if (LITE) console.log('  lite edition: the card at ' + Lite.PAGE + '; no NucBox, reports or uploads');
  // ...and how the last run ended, when it did not end with a shutdown
  // (runStateStarted): the first thing after the banner, as the 7 Nov
  // power loss would have wanted it.
  var lastRun = runStateStarted(Date.now());
  if (lastRun) console.log('  ' + lastRun);
  console.log('  http://localhost:' + PORT + '/');
  lanAddresses().forEach(function (ip) {
    console.log('  http://' + ip + ':' + PORT + '/   (keypad only — see below)');
  });
  // The order in the car, if the last run of this server left one behind.
  //
  // Said out loud, because it is state the driver did not press anything for
  // on THIS run and the panel will start offering pair lines against it. The
  // silent version of this would be a rig that quietly believes something
  // about the car that nobody told it.
  var back = loadHolding();
  // ...and the dropped orders still being finished in the background
  // (finishWatch), after the list so one back in it is forgotten.
  var finishingBack = loadFinishing();
  if (finishingBack) {
    console.log('finishing ' + finishingBack + ' dropped order' + (finishingBack === 1 ? '' : 's')
                + ' from before the restart (GPS only)');
  }
  if (back) {
    console.log('\ncarrying an order from before the restart: $'
                + (typeof back.pay === 'number' ? back.pay.toFixed(2) : '?')
                + ', ' + back.minutes + ' min'
                + (back.dropoff ? ' to ' + back.dropoff : '')
                + '\n  press Drop on the panel if it has already been delivered');
  }
  // ...and the restaurant waits on record (storeWaits), read now so a bad
  // file is said at boot rather than at the first card. Nothing backfilled:
  // see "restaurant waits" for why the journal cannot be.
  var waits = storeWaits();
  if (waits.length) {
    console.log('restaurant waits on record: ' + waits.length + ' store'
                + (waits.length === 1 ? '' : 's'));
  }
  tidyGpsLogs();
});

/* The GPS logs, tidied once each time the server starts.
 *
 * tools/gpslog_tidy.py was a line the driver had to add to an untracked
 * Start.sh by hand, so a `git pull` never brought it; the logs went on filling
 * the card (5.4-9.0 MB an hour while driving). Run from here it arrives with
 * the pull. The tool's own rules decide everything: it skips the newest log
 * and anything written in the last ten minutes (gpspipe may be writing either),
 * does nothing on a clock that is not yet set, and never leaves the directory
 * it is given. A second run from a Start.sh that still has the line is the
 * same run again and finds nothing to do.
 *
 * GPSLOG_DIR names the directory (default ~/gpslog, where the README's gpspipe
 * line writes); GPSLOG_DIR= with nothing turns it off. A missing directory is
 * a rig without GPS logging and says nothing. The tidy runs beside the server,
 * never in its way: a failure is said once and the server carries on. */
var GPSLOG_DIR = process.env.GPSLOG_DIR !== undefined
  ? process.env.GPSLOG_DIR : path.join(os.homedir(), 'gpslog');

function tidyGpsLogs() {
  if (!GPSLOG_DIR) return;
  var st;
  try { st = fs.statSync(GPSLOG_DIR); } catch (e) { return; }
  if (!st.isDirectory()) return;
  var said = '';
  var child = spawn('python3',
                    [path.join(ROOT, 'tools', 'gpslog_tidy.py'), '--apply', GPSLOG_DIR],
                    { cwd: ROOT, stdio: ['ignore', 'pipe', 'pipe'] });
  function keep(d) { said = (said + d).slice(-4096); }
  child.stdout.on('data', keep);
  child.stderr.on('data', keep);
  child.on('error', function (e) {
    console.error('gps logs: the tidy could not run: ' + e.message);
  });
  child.on('close', function (code) {
    var last = said.trim().split('\n').pop() || '';
    if (code) console.error('gps logs: the tidy failed (exit ' + code + '): ' + last);
    else if (last) console.log('gps logs: ' + last);
  });
}

/* ---------- the shift, on the phone: GET /api/shift ------------------------
 *
 * The owner, 22 Oct 2026: today's shift on the phone, as the end-of-shift
 * report computes it — the totals (rig on and off, left and back, miles,
 * moving and stopped), the orders (card against actual, how each ended) and
 * the Pinning section. shift.html draws it; this answers it.
 *
 * BY RUNNING THE REPORT, not a port of it. tools/shift_report.py is about a
 * thousand lines, and the parts the page shows lean on two things that are
 * Python on this rig and nowhere else: gps.Phone.take, the one gate every fix
 * passes (frozen fixes, error, mode, the parked receiver), and
 * offer_parser.screen_type, which names an order's app off its card. A port
 * would be second copies of both, plus of the report's own gap, stop and
 * start rules — the rules the 16 Oct summary got wrong by hand, and which a
 * second copy would drift from without anything saying so. So once per
 * request, `shift_report.py --json` (its as_json: built field by field, no
 * address, no coordinate, no offer id), and the answer handed on untouched.
 * Measured on the real 12 Oct shift at 1.32 s on the development machine; the
 * Pi is slower, so the answer is kept SHIFT_CACHE_MS (30 s) per day, a second
 * request while one runs waits for that run rather than starting another,
 * the child runs at a lower priority than the scanner, and it is killed
 * after SHIFT_TIMEOUT_MS. Nothing here keeps or weighs what it says: the
 * report stays a report (its own header, and tools/test_shift_report.py,
 * which holds this section to being the one place on the server that names
 * it).
 *
 * The day is the driver's (advice.js's DAY_STARTS_AT), today unless `day`
 * names another as YYYY-MM-DD. The GPS logs are GPSLOG_DIR's, as the tidy's;
 * set empty, the report's GPS half says it has no log. */
var SHIFT_CACHE_MS = envNumber('SHIFT_CACHE_MS', 30000);
var SHIFT_TIMEOUT_MS = envNumber('SHIFT_TIMEOUT_MS', 60000);
var SHIFT_OUT_MAX = 4 * 1024 * 1024;
var shiftKept = {};      // day -> {at, answer}
var shiftWaiting = {};   // day -> [done, ...] while a run is under way

function driverDay(ms) {
  var d = new Date(ms);
  d.setHours(d.getHours() - Advice.DAY_STARTS_AT);
  var two = function (n) { return (n < 10 ? '0' : '') + n; };
  return d.getFullYear() + '-' + two(d.getMonth() + 1) + '-' + two(d.getDate());
}

/* `done(code, answer)`: 200 and {ok, day, at, report}, or 503 and {ok: false,
 * day, error}. */
function shiftReported(day, done) {
  var kept = shiftKept[day];
  if (kept && Date.now() - kept.at < SHIFT_CACHE_MS) return done(200, kept.answer);
  if (shiftWaiting[day]) return shiftWaiting[day].push(done);
  shiftWaiting[day] = [done];
  var finish = function (code, answer) {
    var waiting = shiftWaiting[day] || [];
    delete shiftWaiting[day];
    // Past SHIFT_CACHE_MS an answer is never handed out again, only replaced
    // by its day's next run, so it is dropped here rather than kept for the
    // life of the process: shift.html can ask for any day, each answer is up
    // to SHIFT_OUT_MAX of report, and nothing removed one (the server review,
    // Nov 2026).
    Object.keys(shiftKept).forEach(function (d) {
      if (!(Date.now() - shiftKept[d].at < SHIFT_CACHE_MS)) delete shiftKept[d];
    });
    if (code === 200) shiftKept[day] = { at: answer.at, answer: answer };
    waiting.forEach(function (d) { d(code, answer); });
  };
  var fail = function (why) { finish(503, { ok: false, day: day, error: why }); };
  // A rig with no journal yet has no orders: an empty file, not a failure.
  var journal = fs.existsSync(JOURNAL_PATH) ? JOURNAL_PATH : os.devNull;
  var argv = [path.join(ROOT, 'tools', 'shift_report.py'),
              '--journal', journal, '--day', day, '--json'];
  if (GPSLOG_DIR) argv.push('--gps', GPSLOG_DIR);
  var child;
  try {
    child = spawn(process.env.PYTHON || 'python3', argv,
                  { cwd: ROOT, stdio: ['ignore', 'pipe', 'pipe'] });
  } catch (e) {
    return fail('the shift report could not run: ' + e.message);
  }
  try { os.setPriority(child.pid, 10); } catch (e) { /* not allowed here: as it is */ }
  var out = [], size = 0, said = '', over = false;
  var timer = setTimeout(function () { over = true; child.kill('SIGKILL'); }, SHIFT_TIMEOUT_MS);
  child.stdout.on('data', function (d) {
    size += d.length;
    if (size > SHIFT_OUT_MAX) { over = true; child.kill('SIGKILL'); return; }
    out.push(d);
  });
  child.stderr.on('data', function (d) { said = (said + d).slice(-2048); });
  child.on('error', function (e) {
    clearTimeout(timer);
    fail('the shift report could not run: ' + e.message);
  });
  child.on('close', function (code) {
    clearTimeout(timer);
    if (!shiftWaiting[day]) return;          // answered by 'error' already
    if (over) return fail('the shift report took too long or said too much');
    if (code) {
      return fail('the shift report failed (exit ' + code + '): '
                  + (said.trim().split('\n').pop() || '').slice(0, 200));
    }
    var report;
    try { report = JSON.parse(Buffer.concat(out).toString('utf8')); } catch (e) {
      return fail('the shift report said something that is not JSON');
    }
    finish(200, { ok: true, day: day, at: Date.now(), report: report });
  });
}
/* ---------- the shift ends here ------------------------------------------ */

if (tls) {
  listen(https.createServer({ cert: tls.cert, key: tls.key }, handler),
         HTTPS_PORT, 'https', false, function () {
    console.log('\nhttps using ' + tls.certPath);
    lanAddresses().forEach(function (ip) {
      console.log('  https://' + ip + ':' + HTTPS_PORT + '/   <- open this on the phone');
    });
    console.log('A self-signed certificate warns once; accepting it makes the');
    console.log('origin secure, which is what the camera and install need.');
  });
} else {
  console.log('\nNo certificate in ./ssl, so http only. The browser camera page and');
  console.log('home-screen install need a secure context: they work on localhost,');
  console.log('but not over a LAN address. Run `npm run cert` and restart to fix.');
  console.log('(The Pi scanner below does not care — it never touches a browser.)');
}

// Say now if the journal cannot be written where JOURNAL points, rather than
// on the first upload. On a fresh copy machine, `JOURNAL=/var/lib/uberscan/…`
// as a normal user started cleanly, answered /api/journal/newest with nothing,
// passed the rig's install gate, and only the first ingest failed with EACCES.
// The directory is made here if it can be, and the fix is printed if not.
if (process.env.JOURNAL) {
  withDirectory(JOURNAL_PATH, function (err) {
    if (!err) return;
    var dir = path.dirname(JOURNAL_PATH);
    console.error('\nJOURNAL points at ' + dir + ', which this user cannot create (' + err.code + ').');
    console.error('  sudo mkdir -p ' + dir + ' && sudo chown $USER ' + dir);
    console.error('  or point JOURNAL somewhere under your home directory.');
  });
}

// The NucBox's services, when set, so a map that falls back to the public one
// can be traced to a setting rather than guessed at. Nothing is said when
// neither is set: that is the ordinary install and today's behaviour.
if (NBX.search || NBX.route || NBX.streets) {
  console.log('\nNucBox search: ' + (NBX.search || 'not set (NUCBOX_SEARCH)')
              + '\nNucBox router: ' + (NBX.route || 'not set (NUCBOX_ROUTER)')
              + '\nNucBox streets: ' + (NBX.streets || 'not set (NUCBOX_STREETS)'));
}
// ...and whether each answers, asked now and every NBX_PROBE_MS (nbxProbe).
if ((NBX.search || NBX.route || NBX.streets) && NBX_PROBE_MS > 0) {
  setTimeout(nbxProbe, 1000).unref();
  setInterval(nbxProbe, NBX_PROBE_MS).unref();
}
// The street index this machine holds, when it holds one: what is in it and
// what it cost to load, measured here, so the driver reads the real figures
// off the NucBox rather than the estimate in the README.
if (STREETS.ix) {
  var sc = STREETS.ix.counts;
  console.log('\nStreet index: ' + sc.names + ' names, ' + sc.ways + ' ways, ' + sc.nodes
              + ' nodes from ' + STREETS_FILE + ', loaded in ' + STREETS.ms + ' ms, heap '
              + STREETS.heapMb + ' MB');
} else if (STREETS.why) {
  console.error('\n' + STREETS.why + ' — /api/streets answers that, not "no such street".');
}
if (FOOD.body) {
  console.log('Restaurant index: ' + FOOD.count + ' places from ' + FOOD_FILE
              + ' (' + Math.round(FOOD.body.length / 1024) + ' kB) — the map page draws them');
} else if (FOOD.why) {
  console.error(FOOD.why + ' — /api/food answers that.');
}

if (scannerEnabled()) {
  console.log('\nPi scanner running here too' +
    (calibrated() ? '.' : ' — not calibrated yet, so it starts by aiming.'));
  if (!calibrated()) {
    // Deliberately not "localhost": the phone you are holding while you move
    // the mount is not this machine, and localhost there is the phone.
    console.log('  aim the camera: open /live.html — the camera view is live while aiming');
    console.log('  (or http://<this-pi>:8081/ for a full-size stream)');
  }
  console.log('  live verdict: /live.html      state: /api/status');
  startScanner();
  // Checked often enough that the reported silence is roughly true, cheaply
  // enough that it is not worth thinking about: one comparison a few times a
  // window. unref so it can never be the thing keeping the process alive.
  silentTimer = setInterval(watchForSilence, SILENT_TICK_MS);
  if (silentTimer.unref) silentTimer.unref();
} else if (process.env.SCANNER === '0') {
  console.log('\nPi scanner disabled (SCANNER=0).');
}
