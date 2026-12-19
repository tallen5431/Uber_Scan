/* The parked pages' one bar, held to one order. Run with: node tests/pagebar.test.js
 *
 * Offers, Shift, Snaps and the map carry the same ways in the same order —
 * ◂ Live, ▤ Offers, ◷ Shift, ⚑ Map, 📷 Snaps — less the page itself, each
 * by the same name (the owner, 19 Dec 2026, the layout review: the shift page
 * had three names and could reach neither the map nor the snaps). And the
 * ways that lead nowhere on some machine say so in the markup, for
 * pagebar.js (or journal.html's own check) to take them off: Live and Route
 * where there is no scanner, Shift and Map on lite. Read off the files, so
 * a page that drifts fails here before anyone opens it. */
'use strict';

var fs = require('fs');
var path = require('path');
var ROOT = path.join(__dirname, '..');
var pass = 0, fail = 0;
function eq(name, got, want) {
  var g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { pass++; return; }
  fail++;
  console.log('FAIL  ' + name + ': got ' + g + ' want ' + w);
}
function read(f) { return fs.readFileSync(path.join(ROOT, f), 'utf8'); }

var ORDER = ['live.html', 'journal.html', 'shift.html', 'map.html', 'snaps.html'];
var NAME = { 'live.html': '◂ Live', 'journal.html': '▤ Offers', 'shift.html': '◷ Shift',
             'map.html': '⚑ Map', 'snaps.html': '📷 Snaps' };

// The links of one block of markup, comments taken out: [href, text, attrs].
function links(html) {
  var out = [], re = /<a\b([^>]*)>([\s\S]*?)<\/a>/g, m;
  html = html.replace(/<!--[\s\S]*?-->/g, '');
  while ((m = re.exec(html))) {
    var href = (/href="([^"]*)"/.exec(m[1]) || [])[1] || '';
    out.push({ href: href, text: m[2].replace(/<[^>]+>/g, '').replace(/\s+/g, ' ').trim(), attrs: m[1] });
  }
  return out;
}
function barOf(page) {
  var s = read(page);
  if (page === 'map.html') {
    var h = s.indexOf('<header>'), e = s.indexOf('</header>');
    return links(s.slice(h, e)).filter(function (l) { return l.href; });
  }
  var a = s.indexOf('<nav class="bottombar">'), b = s.indexOf('</nav>', a);
  return links(s.slice(a, b));
}

ORDER.slice(1).forEach(function (page) {
  var bar = barOf(page);
  var shared = bar.filter(function (l) { return ORDER.indexOf(l.href) !== -1; });
  var want = ORDER.filter(function (p) { return p !== page; });
  eq(page + ': the shared ways, in the one order, less itself', shared.map(function (l) { return l.href; }), want);
  if (page !== 'map.html') {
    eq(page + ': ...each by its one name', shared.map(function (l) { return l.text; }),
       want.map(function (p) { return NAME[p]; }));
  }
  bar.forEach(function (l) {
    var scanner = l.href === 'live.html' || l.href === 'live.html?route';
    if (scanner) {
      eq(page + ': ' + l.text + ' can be taken off where there is no scanner',
         /data-needs="scanner"|id="toLive"|id="toRoute"/.test(l.attrs), true);
    }
    if ((l.href === 'shift.html' || l.href === 'map.html') && page !== 'map.html') {
      eq(page + ': ' + l.text + ' can be taken off on lite, which shuts it',
         /data-lite="shut"|id="toMap"|id="toShiftBar"/.test(l.attrs), true);
    }
  });
  if (page !== 'journal.html') {
    eq(page + ': ...and pagebar.js is loaded to do it', /<script src="pagebar\.js"><\/script>/.test(read(page)), true);
  }
});

eq('no page calls the map "Map check" or the shift page "Today\'s shift" on a link any more',
   ['journal.html', 'live.html', 'shift.html', 'snaps.html', 'map.html'].filter(function (p) {
     return links(read(p)).some(function (l) { return /Map check|Today's shift(?!:)/.test(l.text); });
   }), []);
eq('the offline worker keeps pagebar.js', /'pagebar\.js'/.test(read('sw.js')), true);

console.log(fail ? '\n' + pass + ' passed, ' + fail + ' FAILED' : '\nAll ' + pass + ' page bar checks passed');
process.exit(fail ? 1 : 0);
