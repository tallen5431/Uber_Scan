/* The parked pages' shared bar: what may be on it, where.
 *
 * The owner, 19 Dec 2026: "a review of the layout of the program to make
 * everything more coherent and removing dead ends". The parked pages —
 * Offers, ◷ Shift, 📷 Snaps, the map — carry the same ways in the same order
 * (◂ Live, ▤ Offers, ◷ Shift, ⚑ Map, 📷 Snaps, less the page itself), written
 * in each page's own markup so they work before this runs and with no script
 * at all. This only takes away the ways that lead nowhere on the machine
 * serving the page, the way journal.html already did for itself:
 *
 *   data-needs="scanner"  ◂ Live and ⤳ Route, where /api/status says the
 *                         scanner is off (the NucBox): there they open a
 *                         blank panel.
 *   data-lite="shut"      ◷ Shift and ⚑ Map on a lite rig, which shuts both
 *                         pages (lite/lite.js SHUT_PAGES).
 *
 * No answer, or an older server: nothing changes, which is the page as it
 * was. Two questions to this page's own server, once a load — one, on a page
 * that asks /api/status itself (`data-own-status` on its body, map.html's
 * GPS dot): it hands each answer to PageBar.status, so there is never a
 * second ask of it out at once.
 */
(function () {
  'use strict';
  if (typeof fetch !== 'function' || typeof document === 'undefined') return;
  function hide(sel) {
    [].forEach.call(document.querySelectorAll(sel), function (n) { n.hidden = true; });
  }
  function ask(path) {
    return fetch(path, { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : null; });
  }
  function status(s) {
    if (s && s.scanner && s.scanner.enabled === false) hide('[data-needs="scanner"]');
  }
  self.PageBar = { status: status };
  if (!(document.body && document.body.hasAttribute('data-own-status'))) {
    ask('/api/status').then(status).catch(function () {});
  }
  ask('/api/lite').then(function (a) {
    if (a && a.lite === true) hide('[data-lite="shut"]');
  }).catch(function () {});
}());
