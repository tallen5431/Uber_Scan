"""Lite's card words, both copies asked the same cases: card-words.js with
lite/lite.html's own script under node, and rpi/card_words.py.

    python3 rpi/test_card_words.py

The panel lite draws with no browser (rpi/lite_screen.py) prints the words the
page prints, from a Python copy of them, and a copy is how lite once said
"camera ok · no card" over a card whose pay the box cut off. So one corpus,
tests/fixtures/card-words.json, is run through both, as rpi/test_twin_parity.py
runs the parsers':

  - `words`: card-words.js's functions on one reading each (the raw $/hr and
    $/mi, CHECK THE PHONE's reasons, the boost), seeded from rpi/test_lite.py's
    cases with its answers;
  - `cards`: a stream of messages into the PAGE ITSELF — its own take(),
    statusLine() and render(), lifted out of lite.html and run in node with
    the DOM, the socket and the clock stubbed — and into card_words.take and
    card_view, the card read at the case's `now`.

Each answer is held to the case's `want`, and the two answers to each other in
full, with the first place they part named. A planted drift proves the
comparison can fail, and the page's own constants (the two clocks and the four
label tables) are read out of it and held to the Python's.
"""

import copy
import json
import math
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'rpi'))
import card_words as CW                                       # noqa: E402

FIXTURE = os.path.join(ROOT, 'tests', 'fixtures', 'card-words.json')
ok = bad = 0


def eq(name, got, want):
    global ok, bad
    if got == want:
        ok += 1
    else:
        bad += 1
        print('FAIL  %s: got %r want %r' % (name, got, want))


def ok_(name, cond):
    eq(name, bool(cond), True)


def done():
    print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
          else '\nAll %d card-words twin checks passed' % ok)
    sys.exit(1 if bad else 0)


# The keys the page writes (its element ids, the card's class, the status line
# and its dot), which are what the two copies are compared on. `boost` and
# `mark` are the Python's extras: the boost is compared inside `target`, as the
# page appends it, and the mark is the stylesheet's, not the script's.
KEYS = ('word', 'rate', 'unit', 'target', 'rawhr', 'lRawhr', 'pay', 'min', 'mi', 'pmi',
        'lPay', 'lMin', 'lPmi', 'cardClass', 'status', 'level')

# The page's script, run as it is. Its element lookups get stand-ins whose
# offsetHeight never grows, so showTargetLine always keeps the boost (the
# Python's target_line with a fit that always holds); its socket and status
# request are driven by the case; Date.now is the case's clock; the one-second
# tick is captured and fired once at `now`, as the page's setInterval would.
NODE = r"""
const fs = require('fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const CWJS = require(input.cardWords);
const html = fs.readFileSync(input.page, 'utf8');
const at = html.indexOf('<script>\n(function () {');
const body = html.slice(at + '<script>'.length, html.indexOf('</script>', at));
const IDS = ['card', 'word', 'rate', 'unit', 'target', 'rawhr', 'lRawhr', 'pay', 'min', 'mi',
             'pmi', 'lPay', 'lMin', 'lPmi', 'dot', 'status'];
const realNow = Date.now;
function card(c) {
  let now = input.base;
  Date.now = () => now;
  const els = {};
  const doc = {
    getElementById: (id) => (els[id] = els[id] || { textContent: '', className: '', offsetHeight: 20 }),
    documentElement: { setAttribute() {} },
  };
  let es = null, tick = null;
  function ES() { es = this; }
  ES.prototype.close = function () {};
  function XHR() {}
  XHR.prototype.open = function () {};
  XHR.prototype.send = function () {
    this.status = 200;
    this.responseText = JSON.stringify(c.scanner === undefined ? {} : { scanner: c.scanner });
    if (this.onload) this.onload();
  };
  const win = { CardWords: CWJS, innerWidth: 480, innerHeight: 320 };
  try {
    new Function('window', 'document', 'location', 'EventSource', 'XMLHttpRequest',
                 'setInterval', 'setTimeout', body)(
      win, doc, { search: '' }, ES, XHR, (f) => { tick = f; return 1; }, () => 1);
    es.onopen();
    for (const s of c.steps) {
      now = input.base + s.at;
      if (s.down) es.onerror();
      else if (s.up) es.onopen();
      else es.onmessage({ data: JSON.stringify(s.msg) });
    }
    now = input.base + c.now;
    tick();
  } catch (e) {
    return { threw: String(e && e.stack || e) };
  } finally {
    Date.now = realNow;
  }
  const out = {};
  for (const id of IDS) out[id] = els[id] ? els[id].textContent : null;
  out.cardClass = els.card.className;
  out.level = els.dot.className;
  delete out.card; delete out.dot;
  return out;
}
const words = input.words.map((w) => {
  try { return CWJS[w.fn](w.r); } catch (e) { return '@threw ' + e.message; }
});
const cards = input.cards.map(card);
process.stdout.write(JSON.stringify({ words, cards, consts: input.consts.map((n) => {
  const m = body.match(new RegExp('var ' + n + ' = ([^;]*);'));
  return m ? Function('return (' + m[1] + ')')() : null;
}) }, (k, v) => (v === undefined ? null : v)));
"""

CONSTS = ('STALE_MS', 'READ_STALE_MS', 'PHASE_LABEL', 'STATE_LABEL', 'DOUBT_LABEL', 'BLIND_LABEL')


def py_card(c, base):
    """One `cards` case through card_words, as NODE drives the page."""
    st, now = CW.run_case(c, base)
    view = CW.card_view(st, now)
    out = {k: view.get(k) for k in KEYS}
    out['target'] = CW.target_line(view)
    return out


def first_difference(a, b):
    for k in KEYS:
        if a.get(k) != b.get(k):
            return '%s: python %r, js %r' % (k, a.get(k), b.get(k))
    return None


def same_number(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) \
            and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(a - b) < 1e-9
    return a == b


fx = json.load(open(FIXTURE, encoding='utf-8'))
base = fx['base']
ok_('the corpus has its words and its cards (%d, %d)' % (len(fx['words']), len(fx['cards'])),
    len(fx['words']) >= 40 and len(fx['cards']) >= 50)
names = [c['name'] for c in fx['words']] + [c['name'] for c in fx['cards']]
eq('...each case named once', sorted(n for n in set(names) if names.count(n) > 1), [])

# --- the Python against the corpus's answers -------------------------------------
for w in fx['words']:
    got = CW.BY_JS_NAME[w['fn']](copy.deepcopy(w['r']))
    ok_('[py] %s (%s): got %r want %r' % (w['name'], w.get('why', ''), got, w['want']),
        same_number(got, w['want']))
py_cards = [py_card(c, base) for c in fx['cards']]
for c, got in zip(fx['cards'], py_cards):
    for k, want in c['want'].items():
        eq('[py] %s: %s' % (c['name'], k), got.get(k), want)

# --- ...and the page, through node ---------------------------------------------------
if not shutil.which('node'):
    print('no node — skipping the page\'s half of the twin')
    done()
_ran = subprocess.run(
    ['node', '-e', NODE], capture_output=True, text=True, timeout=120,
    input=json.dumps({'page': os.path.join(ROOT, 'lite', 'lite.html'),
                      'cardWords': os.path.join(ROOT, 'card-words.js'),
                      'base': base, 'words': fx['words'], 'cards': fx['cards'],
                      'consts': list(CONSTS)}))
try:
    js = json.loads(_ran.stdout)
except ValueError:
    eq('node answered', _ran.stderr.strip()[-800:], '')
    done()

for w, got in zip(fx['words'], js['words']):
    ok_('[js] %s: got %r want %r' % (w['name'], got, w['want']), same_number(got, w['want']))
for c, got in zip(fx['cards'], js['cards']):
    eq('[js] %s: the page ran' % c['name'], got.get('threw'), None)
    for k, want in c['want'].items():
        eq('[js] %s: %s' % (c['name'], k), got.get(k), want)

# --- the two copies, held equal in full ---------------------------------------------
_parted = 0
for w, got in zip(fx['words'], js['words']):
    py = CW.BY_JS_NAME[w['fn']](copy.deepcopy(w['r']))
    if not same_number(py, got):
        _parted += 1
        print('FAIL  [twin] %s: python %r, js %r' % (w['name'], py, got))
for c, py, got in zip(fx['cards'], py_cards, js['cards']):
    d = first_difference(py, got)
    if d:
        _parted += 1
        print('FAIL  [twin] %s: %s' % (c['name'], d))
eq('[twin] every case says the same in both copies (%d words, %d cards)'
   % (len(fx['words']), len(fx['cards'])), _parted, 0)

# The page's own constants, read out of its script: the clocks and the label
# tables the Python keeps a copy of.
for name, got in zip(CONSTS, js['consts']):
    eq('[twin] lite.html\'s %s is card_words.%s' % (name, name), getattr(CW, name), got)
eq('[twin] ...and card-words.js\'s constants are card_words\'s',
   [CW.NO_OFFER_SAID, CW.CHECK_THE_PHONE, CW.UNSETTLED, CW.RAW_HOUR_LABEL, CW.PER_MILE_LABEL],
   json.loads(subprocess.run(
       ['node', '-e', 'const C = require(process.argv[1]); console.log(JSON.stringify('
        '[C.NO_OFFER_SAID, C.CHECK_THE_PHONE, C.UNSETTLED, C.RAW_HOUR_LABEL, C.PER_MILE_LABEL]))',
        os.path.join(ROOT, 'card-words.js')], capture_output=True, text=True).stdout or 'null'))
eq('[twin] ...and its taken screens', list(CW.TAKEN_SCREENS), json.loads(subprocess.run(
    ['node', '-e', 'console.log(JSON.stringify(require(process.argv[1]).TAKEN_SCREENS))',
     os.path.join(ROOT, 'card-words.js')], capture_output=True, text=True).stdout or 'null'))

# --- the comparison can fail -------------------------------------------------------------
#
# A drift planted in the Python's words is found by the comparison above: the
# unsettled mark put back to the " ?" it once was, and Math.round's halves
# turned into Python's own (banker's) rounding. Each must part at least one
# case from the page, or the corpus does not hold that rule.
def parted_with(patch):
    saved = {k: getattr(CW, k) for k in patch}
    try:
        for k, v in patch.items():
            setattr(CW, k, v)
        return [c['name'] for c, got in zip(fx['cards'], js['cards'])
                if first_difference(py_card(c, base), got)]
    finally:
        for k, v in saved.items():
            setattr(CW, k, v)


_unsettled = parted_with({'UNSETTLED': ' ?'})
ok_('[self-check] an unsettled mark planted as " ?" parts the copies (%r)' % _unsettled[:3],
    'close' in _unsettled and 'half-whole' in _unsettled)
# Infinity passed through as the real one does, so only the halves differ.
_rounding = parted_with({'js_round': lambda x: round(x) if math.isfinite(x) else x})
ok_('[self-check] Python\'s even halves in place of Math.round\'s part the copies (%r)'
    % _rounding[:3], 'rounding' in _rounding)
_fixed = parted_with({'to_fixed': lambda x, d: '%.*f' % (d, x)})
ok_('[self-check] "%%.*f" in place of toFixed parts the copies (%r)' % _fixed[:3],
    'rounding' in _fixed)
ok_('[self-check] ...and a planted difference is named by key',
    first_difference(dict(py_cards[0], word='PASS'), js['cards'][0]) == "word: python 'PASS', js 'ACCEPT'")

done()
